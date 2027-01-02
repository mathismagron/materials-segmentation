"""Entraînement du labo : scènes tracées par Cycles et scènes du simulateur, avec un ou plusieurs cadres par scène (`multi.py`).

python -m labo.apprendre <sortie> --depart poids.pt --minutes 45 --traces dossier --part_trace 0.7 [--globales 8] [--plan 0.3,0.35,0.2,0.15]
Reprend son état s'il existe. Les scènes tracées de numéro 90000 à 99999 servent au contrôle, jamais à l'entraînement.
`--plus [noms] --p_sans_plus 0.25` : lit aussi les mesures de `mesures2` écrites dans les fichiers de scènes.
`--faces <dossiers>` : lit aussi le relief de face de `labo.face` (E101), un dossier par dossier de `--traces`, dans le même ordre.
"""

import argparse
import copy
import json
import math
import os
import random
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.descripteurs import N_CANAUX
from affinite_contexte.entrainement import VUES, creer_decor, habiller
from affinite_contexte.maillages import Banque
from affinite_contexte.modele import I_NORMALE, I_POSITION, I_TEINTE, Rasters, rasteriser
from labo.face import N_FACE, verifier
from labo.face import charger as charger_faces
from labo import yeux
from labo.mesures2 import K as K_PLUS, RETENUES, depuis_fichier
from labo.sim2.stockage import lire_lecture
from labo.multi import COTE, Cadre, aveugler, decouper, depuis, geo_de, perte_cadres, perte_physique, reduire_cadre, tourner_cadre

CONTROLE = 90000


def deplier(d, dev):
    """Raster complet à partir d'un fichier de `labo.trace.extraire`."""
    m, mp = d["masque"].to(dev), d["masque_px"].to(dev)
    x = torch.zeros(d["x"].shape[0], *m.shape, device=dev)
    x[:, m] = d["x"].to(dev).float()
    rel = torch.zeros(d["relief"].shape[0], *mp.shape, device=dev)
    rel[:, mp] = d["relief"].to(dev).float()
    return Rasters(x, rel, m.float(), mp.float(), d["q"])


def cadres_de(ds, dev, rare=6):
    """Un cadre à pleine grille par vue de référence, dans un repère commun à la scène."""
    P = [d["P"].to(dev).float() for d in ds]
    tout = torch.cat([p[:: max(1, len(p) // 3000)] for p in P])
    centre = tout.mean(0)
    rayon = (tout - centre).norm(dim=1).quantile(0.9)
    s = []
    for d, p in zip(ds, P):
        r = deplier(d, dev)
        e = d["e"].to(dev).long()
        e = torch.where(e < 0, -1, e)
        compte = torch.bincount(e + 1)
        carte = torch.full(r.masque.shape, -1, dtype=torch.long, device=dev)
        carte[r.masque > 0] = torch.where(compte[e + 1] < rare, -1, e)
        vrai = None
        if "vrai" in d:
            vrai = torch.full((13, *r.masque.shape), torch.nan, device=dev)
            vrai[:, r.masque > 0] = d["vrai"].to(dev).float().T
        plus = depuis_fichier(d, r.masque > 0) if "plus" in d else None
        face = None
        if "face" in d:
            face = torch.zeros(len(d["face"]), *r.masque.shape, device=dev)
            face[:, r.masque > 0] = d["face"].to(dev)
        jet = None
        if "jet" in d:
            jet = torch.zeros(len(d["jet"]), *r.masque.shape, device=dev, dtype=torch.int8)
            jet[:, r.masque > 0] = d["jet"].to(dev)
        s.append(Cadre(r, geo_de(r, p, d["N"].to(dev).float(), centre, rayon), carte, vrai, plus, face, jet))
    return s


def bloc(c, cote=COTE):
    return max(1, -(-max(c.r.masque.shape) // cote))


def entier(c, alea=None):
    """L'objet entier ramené à 176 cellules au plus, comme à la lecture. Parfois un cran plus gros à l'entraînement."""
    f = bloc(c)
    if alea is not None and alea.random() < 0.2:
        f += 1
    return reduire_cadre(c, f)


def tuile(c, alea):
    """Fenêtre de 176 cellules à pleine résolution, centrée près d'une cellule de l'objet, plutôt près d'une frontière."""
    H, W = c.r.masque.shape
    y, x = torch.nonzero(c.r.masque > 0, as_tuple=True)
    for _ in range(4):
        i = alea.randrange(len(y))
        a = max(0, min(H - COTE, int(y[i]) - COTE // 2 + alea.randint(-40, 40))) // 4 * 4
        b = max(0, min(W - COTE, int(x[i]) - COTE // 2 + alea.randint(-40, 40))) // 4 * 4
        t = decouper(c, a, b)
        if float(t.r.masque.sum()) > 1500:
            break
    return t


I_MOY, I_MINI = N_CANAUX - 14, N_CANAUX - 12  # niveau de la base diffuse, en logarithme : moyenne des vues, puis vue la plus sombre


def lier_couleur(cs, metaux, alea):
    """Recolorie toute une scène : la couleur de base suit la matière, comme sur la plupart des vrais objets. Reflets, relief et formes ne bougent pas.

    Une fois sur sept, tout l'objet prend une même couleur : elle ne dit alors plus rien. Une matière garde parfois ses variations de couleur d'avant
    (décor, imprimé, pièces de plusieurs couleurs), sinon elles sont presque effacées. `metaux` : étiquettes sans base diffuse, laissées telles quelles."""
    n = 1 + max(int(c.e.max()) for c in cs)
    if n < 1:
        return cs
    niveau = torch.cat([c.r.x[I_MOY][c.r.masque > 0] for c in cs])
    teinte = torch.cat([c.r.x[N_CANAUX:][:, c.r.masque > 0] for c in cs], 1)
    e = torch.cat([c.e[c.r.masque > 0] for c in cs])
    L = teinte.mean(0)
    base_n, base_t = niveau.clone(), teinte - L
    commune = couleur_naturelle(alea) if alea.random() < 1 / 7 else None
    for k in range(n):
        m = e == k
        if k in metaux or not bool(m.any()):
            continue
        l, t = commune or couleur_naturelle(alea)
        a = 1.0 if alea.random() < 0.35 else alea.uniform(0, 0.3)
        base_n[m] = l + a * (niveau[m] - niveau[m].median())
        base_t[:, m] = niveau.new_tensor(t)[:, None] + a * (base_t[:, m] - base_t[:, m].median(1, keepdim=True).values)
    neuf = base_n + base_t
    neuf = (neuf - neuf.median(1, keepdim=True).values).clamp(-4, 4)
    s, i = [], 0
    for c in cs:
        m, x = c.r.masque > 0, c.r.x.clone()
        j = i + int(m.sum())
        ecart = base_n[i:j] - niveau[i:j]
        x[I_MOY, m], x[I_MINI, m], x[N_CANAUX:, m] = base_n[i:j], (x[I_MINI, m] + ecart).clamp(max=1.0), neuf[:, i:j]
        s.append(replace(c, r=replace(c.r, x=x)))
        i = j
    return s


def couleur_naturelle(alea):
    """Niveau log(albédo / pi) et teinte (trois logarithmes de somme nulle). La moitié des matières sont presque grises, comme les vrais objets."""
    a = alea.uniform(0.45, 0.88) if alea.random() < 0.35 else math.exp(alea.uniform(math.log(0.02), math.log(0.6)))
    force = alea.uniform(0, 0.08) if alea.random() < 0.5 else alea.uniform(0.1, 0.7)
    t = [alea.gauss(0, 1) for _ in range(3)]
    m = sum(t) / 3
    n = max(1e-3, math.sqrt(sum((x - m) ** 2 for x in t)))
    return math.log(a / math.pi), [force * (x - m) / n for x in t]


class Traces:
    """Scènes tracées, lues d'avance par quelques fils. Relit le dossier de temps en temps : de nouvelles scènes arrivent pendant le calcul."""

    def __init__(self, dossiers, alea, plan, max_scenes=0, avance=24, poids=None, p_liee=0.0, sans_proches=False, faces=None, graine=0, p_paire=0.0):
        self.p_paire, self.a_part = p_paire, False
        self.p_liee, self.metaux, self.proches, self.compte = p_liee, {}, {}, None
        for d in dossiers if p_liee or sans_proches else ():  # `recettes.jsonl`, dans le dossier des rasters ou au-dessus : quelles étiquettes sont des métaux
            f = next(x for x in (Path(d) / "recettes.jsonl", Path(d).parent / "recettes.jsonl") if x.exists())
            for r in map(json.loads, open(f, encoding="utf-8")):
                self.metaux[(Path(d), r["n"])] = {k for k, m in enumerate(r["mats"]) if m["substance"] in ("metal", "trou")}
                if sans_proches and r.get("proches"):  # paires de matières que seule la loi v3 permet : le bras témoin ne les compte pas (E100)
                    self.proches[(Path(d), r["n"])] = r["proches"]
        self.dossiers, self.alea, self.plan, self.max, self.poids = [Path(d) for d in dossiers], alea, plan, max_scenes, poids
        self.ex, self.attente, self.avance, self.vu = ThreadPoolExecutor(6), [], avance, 0.0
        assert not faces or len(faces) == len(self.dossiers), "un dossier de relief de face par dossier de scènes"
        self.faces = dict(zip(self.dossiers, map(Path, faces))) if faces else None
        self.alea_face = random.Random(f"face {graine}")  # un hasard à part : les scènes tirées restent celles d'un bras sans relief de face
        self.relire()

    def relire(self):
        if time.time() - self.vu < 120:
            return
        s = {}
        for d in self.dossiers:
            for f in d.glob("*_*.pt"):
                n = int(f.stem.split("_")[0])
                if not CONTROLE <= n < CONTROLE + 10_000:  # les scènes de contrôle, jamais apprises
                    s.setdefault((d.name, n, d), []).append(f)  # le nom d'abord : l'ordre des tirages ne change pas. Le dossier : deux lots de même nom ne se mêlent pas
        self.scenes = [sorted(v) for _, v in sorted(s.items())]
        if self.max:
            self.scenes = self.scenes[:self.max]
        if self.poids:  # chaque dossier pèse sa part, quel que soit son nombre de scènes
            self.par_dossier = [[s for s in self.scenes if s[0].parent == d] for d in self.dossiers]
        self.vu = time.time()

    def demander(self):
        genre = self.alea.choices(["seul", "tuiles", "vues", "mixte"], self.plan)[0]
        fs = self.alea.choice(self.alea.choices(self.par_dossier, self.poids)[0] if self.poids else self.scenes)
        k = 1 if genre in ("seul", "tuiles") else min(len(fs), self.alea.randint(2, 4) if genre == "vues" else 2)
        choix = self.alea.sample(fs, k)
        if self.p_paire and self.alea.random() < self.p_paire:  # E231 : la même pose sous les deux appareils, lue à part et comparée par la perte
            par_pose = {f.stem.split("_")[1]: f for f in fs}
            if poses := [p for p in par_pose if str(int(p) + 100) in par_pose]:
                p = self.alea.choice(sorted(poses))
                genre, choix = "appareils", [par_pose[p], par_pose[str(int(p) + 100)]]
        if self.faces:
            f = self.faces[choix[0].parent]
            return genre, choix, self.ex.submit(yeux.charger if yeux.est_yeux(f) else charger_faces, choix, f, self.alea_face.getrandbits(32))
        return genre, choix, self.ex.submit(lambda: [lire_lecture(f) for f in choix])

    def tirer(self, dev):
        self.relire()
        while len(self.attente) < self.avance:
            self.attente.append(self.demander())
        genre, choix, futur = self.attente.pop(0)
        ds = futur.result()
        self.a_part = genre == "appareils"
        cs = cadres_de(ds, dev)
        cle, self.compte = (choix[0].parent, int(choix[0].stem.split("_")[0])), None
        if self.p_liee and self.alea.random() < self.p_liee:
            cs = lier_couleur(cs, self.metaux[cle], self.alea)
        if cle in self.proches:
            n = 1 + max(max(int(c.e.max()) for c in cs), max(map(max, self.proches[cle])))
            self.compte = torch.ones(n, n, device=dev)
            for i, j in self.proches[cle]:
                self.compte[i, j] = self.compte[j, i] = 0
        if genre == "seul":  # une fois sur quatre, une tuile seule ou un objet lu à pleine grille s'il est petit
            c = cs[0]
            return [tuile(c, self.alea) if bloc(c) > 1 and self.alea.random() < 0.25 else entier(c, self.alea)]
        s = [entier(c, self.alea) for c in cs]
        if genre in ("tuiles", "mixte"):
            for _ in range(self.alea.randint(1, 3)):
                c = self.alea.choice(cs)
                if bloc(c) > 1:
                    s.append(tuile(c, self.alea))
        return s


class Simulees:
    """Scènes du simulateur, calculées à la volée. Une seule vue de référence, déjà à 176 cellules."""

    def __init__(self, alea, dev, banque, part_banque, reserve, graine, photo, p_recolore, part_fine=0.0):
        self.alea, self.dev, self.photo, self.p_recolore = alea, dev, photo, p_recolore
        self.fond, self.part = (Banque(banque, dev, "R176"), part_banque) if banque and part_banque else (None, 0.0)
        self.fin, self.part_fine = (Banque(banque, dev, "R176q4"), part_fine) if banque and part_fine else (None, 0.0)
        self.suivant = 2 * 10**6 + graine * 10**5
        self.decors = [creer_decor(self.suivant + i, dev, 176) for i in range(reserve)]
        self.suivant += reserve
        self.n, self.recentes = 0, deque(maxlen=256)

    def lot(self, dev):
        """Une scène habillée : mesures et étiquette par cellule, -1 pour les traces invisibles."""
        a = self.alea
        self.n += 1
        if self.n % 24 == 0:
            self.decors[a.randrange(len(self.decors))] = creer_decor(self.suivant, dev, 176)
            self.suivant += 1
        if self.fin and a.random() < self.part_fine:  # 3 ou 4 pixels de relief par côté de cellule, comme une photo d4 lue par blocs
            decor = self.fin.tirer(a)
        else:
            decor = self.fond.tirer(a) if self.fond and a.random() < self.part else a.choice(self.decors)
        v, avec, g = a.choices(*VUES)[0], a.random() < self.photo, a.randrange(2**31)
        for essai in range(3):
            lot, _, e = habiller(decor, g + 7919 * essai, v, photo=avec, p_recolore=self.p_recolore)
            compte = torch.bincount(e)
            if (compte > 0).sum() > 1 or a.random() < 0.45:
                break
        return lot, torch.where(compte[e] < 6, -1, e)

    def tirer(self, dev):
        if len(self.recentes) >= 64 and self.alea.random() < 0.5:  # une scène récente, sous une autre symétrie : elle ne coûte rien
            return self.recentes[self.alea.randrange(len(self.recentes))]
        self.recentes.append(self.neuve(dev))
        return self.recentes[-1]

    def neuve(self, dev):
        lot, e = self.lot(dev)
        r = rasteriser(lot)
        carte = torch.full(r.masque.shape, -1, dtype=torch.long, device=dev)
        carte[lot.grille // lot.W, lot.grille % lot.W] = e
        geo = torch.cat([r.x[I_POSITION:I_POSITION + 3], r.x[I_NORMALE:I_NORMALE + 3], torch.zeros_like(r.x[:1])])
        geo[6] = (math.log(1 / 80) + 4.5) * r.masque
        vrai = torch.full((13, *r.masque.shape), torch.nan, device=dev)
        vrai[:, lot.grille // lot.W, lot.grille % lot.W] = lot.vrai.T
        return [Cadre(r, geo, carte, vrai)]


def lectures(lus, n, a_part):
    """Numéros que les couches globales lisent pour les `n` cadres d'une scène, à la suite de `lus` : un seul pour tous, ou un chacun avec `a_part`."""
    debut = lus[-1] + 1 if lus else 0
    return [debut + (i if a_part else 0) for i in range(n)]


class Avance:
    """Prépare le lot suivant dans un second fil pendant que la carte fait le retour, sur une file à part.

    Un seul lot d'avance, lancé après la perte : les tirages se suivent dans le même ordre qu'un lot à la fois.
    """

    def __init__(self, preparer, dev):
        self.preparer, self.pret = preparer, None
        self.fil, self.file = (ThreadPoolExecutor(1), torch.cuda.Stream()) if dev == "cuda" else (None, None)

    def _faire(self):
        with torch.cuda.stream(self.file):
            return self.preparer()

    def lancer(self):
        if self.fil and self.pret is None:
            self.pret = self.fil.submit(self._faire)

    def prendre(self):
        if not self.fil:
            return self.preparer()
        self.lancer()
        cadres, *reste = self.pret.result()
        self.pret = None
        ici = torch.cuda.current_stream()
        ici.wait_stream(self.file)
        for c in cadres:  # leur mémoire ne resservira à la préparation qu'une fois lue ici
            for x in (c.r.x, c.r.relief, c.r.masque, c.r.masque_px, c.geo, c.e, c.p, c.plus, c.face, c.jet):
                if x is not None:
                    x.record_stream(ici)
        return cadres, *reste


def melanger_scene(cs, alea, dev, g, teinte=False, blanc=0.0):
    """Symétrie propre à chaque cadre, couleurs permutées et repère 3D tourné en commun. `blanc` : erreur de blanc commune à la scène, sur la teinte des reflets."""
    faute = torch.tensor([alea.gauss(0, blanc) for _ in range(3)], device=dev)
    Q = torch.linalg.qr(torch.randn(3, 3, generator=g, device=dev))[0]
    perm = alea.sample(range(3), 3)
    s = []
    for c in cs:
        geo = c.geo.clone()
        geo[:3], geo[3:6] = torch.einsum("ij,jhw->ihw", Q, c.geo[:3]), torch.einsum("ij,jhw->ihw", Q, c.geo[3:6])
        d = tourner_cadre(replace(c, geo=geo), alea.randrange(8), perm, teinte)
        if blanc:  # `transformer` a déjà copié les canaux
            d.r.x[I_TEINTE:I_TEINTE + 3] += (faute - faute.mean())[:, None, None] * d.r.x[I_TEINTE + 3]
        s.append(d)
    return s


def rapprocher(cs, alea, fort):
    """Les descriptions visuelles d'une scène, ses matières ramenées les unes vers les autres (E237). Sur de vraies photos, P9 voit deux matières 2 à 4 fois plus proches que sur nos scènes, avec le même bruit dans chacune.

    Une seule force par scène et par avis, de 0 à `fort`, et une légère mise à l'échelle commune. Une cellule sans étiquette ne bouge pas avec sa matière."""
    if any(c.face is None for c in cs):
        return cs
    n = 1 + max(int(c.e.max()) for c in cs)
    if n < 1:
        return cs
    for j in range(0, cs[0].face.shape[0], yeux.N_YEUX):
        ou = slice(j, j + 32)
        if not any(bool(c.face[j + yeux.N_YEUX - 1].any()) for c in cs):
            continue
        b, k = alea.uniform(0, fort), math.exp(alea.uniform(math.log(0.75), math.log(1.1)))
        z, e = torch.cat([c.face[ou][:, c.r.masque > 0] for c in cs], 1), torch.cat([c.e[c.r.masque > 0] for c in cs])
        ok = e >= 0
        compte = torch.bincount(e[ok], minlength=n).float()
        m = z.new_zeros(32, n).index_add_(1, e[ok], z[:, ok].float()) / compte.clamp_min(1)
        ecart = torch.cat([m - m[:, compte > 0].mean(1, keepdim=True), m.new_zeros(32, 1)], 1)  # la dernière colonne : sans étiquette
        s = []
        for c in cs:
            f = c.face.clone()
            ici = c.r.masque > 0
            f[ou, ici] = k * (f[ou, ici] - b * ecart[:, torch.where(c.e[ici] >= 0, c.e[ici], n)])
            s.append(replace(c, face=f))
        cs = s
    return cs


def statistiques_plus(reseau, sources, parts, alea, n=48):
    """Moyenne et écart de chaque mesure en plus, sur les cellules qui la voient, lus sur quelques scènes."""
    v, k = [], []
    for _ in range(n):
        for c in alea.choices(sources, parts)[0].tirer(reseau.moyenne.device):
            if c.plus is not None:
                m = c.r.masque > 0
                v.append(c.plus[reseau.plus][:, m][:, ::5]), k.append(c.plus[[K_PLUS + i for i in reseau.plus]][:, m][:, ::5])
    assert v, "--plus : aucune scène lue n'a les mesures en plus"
    v, k = torch.cat(v, 1), (torch.cat(k, 1) > 0.3).float()
    assert bool((k.sum(1) > 0).all()), f"--plus : des mesures ne sont vues nulle part, fichiers sans elles ? {reseau.config['plus']}"
    n_ = k.sum(1).clamp_min(1)
    moy = (v * k).sum(1) / n_
    reseau.moyenne_plus[:], reseau.ecart_plus[:] = moy, (((v - moy[:, None]) ** 2 * k).sum(1) / n_).sqrt().clamp_min(0.03)


def entrainer(a):
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    sortie = Path(a.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    etat = sortie / "etat.pt"
    avant = torch.load(etat, map_location=dev, weights_only=False) if etat.exists() else None
    deja = avant["minutes"] if avant else 0.0
    if not a.pas_total and deja >= a.minutes or a.pas_total and avant and avant["pas"] >= a.pas_total:
        return
    debut = time.time() - 60 * deja
    alea = random.Random(a.graine + int(1000 * deja))
    torch.manual_seed(a.graine + int(1000 * deja))
    g = torch.Generator(dev).manual_seed(a.graine + int(1000 * deja))
    from labo.multi import ReseauCadres
    plus = None if a.plus is None else a.plus or list(RETENUES)
    extra = {} if plus is None else {"plus": plus}
    if a.faces:
        assert a.part_trace == 1, "le relief de face n'existe que pour les scènes tracées"
        assert len(a.faces) == len(a.traces), "un dossier de relief de face par dossier de scènes"
        des_yeux = {yeux.est_yeux(f) for f in a.faces}
        assert len(des_yeux) == 1, "relief de face et avis visuel ne se mêlent pas"
        manque = [n for d, f in zip(a.traces, a.faces) for n in (yeux.verifier if True in des_yeux else verifier)(d, f)]
        total = sum(len(list(Path(d).glob("*_*.pt"))) for d in a.traces)
        assert not manque or True in des_yeux and len(manque) < 0.15 * total, f"{len(manque)} scènes sans relief de face (labo.face), dont {manque[:5]}"
        if manque:  # des scènes arrivent pendant l'apprentissage : elles se lisent sans avis, comme une sur quatre, jusqu'à ce que le leur soit écrit
            print(len(manque), "lectures sans avis pour l'instant, sur", total, flush=True)
        extra["face"] = yeux.nombre(a.faces[0]) if True in des_yeux else N_FACE
    if a.jetons:
        extra["jetons"] = a.jetons
    if a.depart:
        reseau = depuis(a.depart, dev, globales=a.globales, teinte=a.teinte, physique=a.physique > 0, **extra)
    else:
        reseau = ReseauCadres(globales=a.globales, teinte=a.teinte, physique=a.physique > 0, **extra).to(dev)
    journal = open(sortie / "journal.jsonl", "a", encoding="utf-8")

    def noter(**k):
        k["min"] = round((time.time() - debut) / 60, 2)
        print(json.dumps(k), flush=True)
        journal.write(json.dumps(k) + "\n")
        journal.flush()

    noter(options={k: str(v) for k, v in vars(a).items()})
    sources, parts = [], []
    if a.part_trace > 0:
        sources.append(Traces(a.traces, alea, [float(x) for x in a.plan.split(",")], a.max_scenes, poids=a.poids_traces, p_liee=a.p_liee, sans_proches=a.sans_proches, faces=a.faces, p_paire=a.p_paire,
                              graine=a.graine + int(1000 * deja))), parts.append(a.part_trace)
        noter(scenes_tracees=len(sources[0].scenes))
    if a.part_trace < 1:
        sources.append(Simulees(alea, dev, a.banque, a.part_banque, a.reserve, a.graine, a.photo, a.p_recolore, a.part_fine))
        parts.append(1 - a.part_trace - a.part_rejeu)
    if a.part_rejeu > 0:  # la loi que t13 avait apprise : formes simples, photo parfaite, recoloration fréquente
        sources.append(Simulees(alea, dev, None, 0.0, a.reserve, a.graine + 50, 0.0, 0.5)), parts.append(a.part_rejeu)
    if a.part_reel > 0:  # de vraies photos d'objets d'une seule matière (E235)
        from labo.reels_lampes import Reels

        sources.append(Reels(a.reels, alea, bool(a.faces), a.graine)), parts.append(a.part_reel * sum(parts) / (1 - a.part_reel))
    if not a.depart and not avant:  # de zéro : statistiques d'entrée lues sur quelques scènes
        x = torch.cat([c.r.x[:, c.r.masque > 0][:, ::7] for _ in range(48) for c in alea.choices(sources, parts)[0].tirer(dev)], 1)
        reseau.moyenne[:], reseau.ecart[:] = x.mean(1), x.std(1).clamp_min(0.05)
    if reseau.plus and not avant and bool((reseau.moyenne_plus == 0).all()) and bool((reseau.ecart_plus == 1).all()):
        statistiques_plus(reseau, sources, parts, alea)
        noter(plus=plus, moyenne_plus=[round(float(x), 3) for x in reseau.moyenne_plus], ecart_plus=[round(float(x), 3) for x in reseau.ecart_plus])
    ema = copy.deepcopy(reseau).eval()
    neufs = [p for n, p in reseau.named_parameters() if n.startswith(("globales", "place3", "tete", "entree_plus", "face", "ensemble"))]
    ids = {id(p) for p in neufs}
    groupes = []
    for ps, mult in ((neufs, a.lr_neuf), ([p for p in reseau.parameters() if id(p) not in ids], 1.0)):
        groupes += [{"params": [p for p in ps if p.ndim > 1], "weight_decay": 0.05, "mult": mult},
                    {"params": [p for p in ps if p.ndim <= 1], "weight_decay": 0.0, "mult": mult}]
    opt = torch.optim.AdamW([x for x in groupes if x["params"]], lr=a.lr, betas=(0.9, 0.98))
    pas = 0
    if avant:
        reseau.load_state_dict(avant["reseau"]), ema.load_state_dict(avant["ema"]), opt.load_state_dict(avant["opt"])
        pas = avant["pas"]
    pas0, t0, derniere, cumul, suivi = pas, time.time(), time.time(), [], []

    def sauver(fait):
        commun = {"config": ema.config, "ema": ema.state_dict(), "pas": pas, "minutes": fait}
        torch.save(commun, sortie / "dernier.tmp")
        os.replace(sortie / "dernier.tmp", sortie / "dernier.pt")
        torch.save({**commun, "reseau": reseau.state_dict(), "opt": opt.state_dict()}, sortie / "etat.tmp")
        os.replace(sortie / "etat.tmp", etat)

    manques, reseau.sobre = 0, a.sobre

    def preparer():
        cadres, scene, lus, comptes, s = [], [], [], [], 0  # `scene` : ce que la perte compare. `lus` : ce que les couches globales réunissent
        while len(cadres) < a.lot:
            try:
                source = alea.choices(sources, parts)[0]
                cs = melanger_scene(source.tirer(dev), alea, dev, g, a.teinte, a.blanc)
                if a.rapprocher:
                    cs = rapprocher(cs, alea, a.rapprocher)
                if alea.random() < a.p_aveugle:
                    cs = [aveugler(c) for c in cs]
                if plus and alea.random() < a.p_sans_plus:  # leur apport se mesure à la lecture, à réseau égal (`gpu --sans_plus`)
                    cs = [replace(c, plus=None) for c in cs]
            except (RuntimeError, IndexError, OSError) as x:  # une scène illisible ne doit pas arrêter l'entraînement
                noter(rate=f"{type(x).__name__} {str(x)[:100]}")
                continue
            if all(int((c.e >= 0).sum()) > 100 for c in cs):
                cadres += cs
                scene += [s] * len(cs)
                comptes.append(getattr(source, "compte", None))
                a_part = len(cs) > 1 and (alea.random() < a.p_separe or getattr(source, "a_part", False))
                lus += lectures(lus, len(cs), a_part)
                s += 1
        return cadres, scene, lus, comptes

    avance_lot = Avance(preparer, dev)
    while True:
        avance = pas / a.pas_total if a.pas_total else (time.time() - debut) / 60 / a.minutes
        if avance >= 1:
            break
        taux = a.lr * min(1.0, pas / a.chauffe) * (0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * avance)))
        for x in opt.param_groups:
            x["lr"] = taux * x["mult"]
        cadres, scene, lus, comptes = avance_lot.prendre()
        try:
            with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
                sorties = reseau(cadres, lus)
            second = None
            if a.somme:  # la description de P9 telle que le réseau la voit, ramenée à son échelle
                second = ([c.face[:32] / yeux.ECHELLE if c.face is not None and bool(c.face[yeux.N_YEUX - 1].any()) else None for c in cadres], a.somme)
            p = perte_cadres((*sorties[:5], torch.as_tensor(scene, device=dev)), reseau, g, regions=a.regions, comptes=comptes, second=second)
            if a.physique:
                p2, ecart = perte_physique(reseau)
                suivi.append(torch.stack([p.detach(), ecart if ecart is not None else p.new_tensor(torch.nan)]))
                p = p + a.physique * p2
            avance_lot.lancer()  # le lot suivant se prépare pendant le retour
            opt.zero_grad(set_to_none=True)
            p.backward()
        except torch.OutOfMemoryError:  # GPU partagé : ce lot est perdu, pas l'entraînement
            sorties = p = None
            opt.zero_grad(set_to_none=True)
            torch.cuda.empty_cache()
            manques += 1
            if manques % 10 == 1:
                noter(memoire="lot sauté", fois=manques)
            time.sleep(2)
            continue
        for q in reseau.parameters():
            if q.grad is None:
                q.grad = torch.zeros_like(q)
        norme = torch.nn.utils.clip_grad_norm_(reseau.parameters(), 1.0)
        if torch.isfinite(norme):
            opt.step()
        pas += 1
        with torch.no_grad():
            d = min(0.999, (1 + pas) / (10 + pas))
            torch._foreach_lerp_(list(ema.parameters()), list(reseau.parameters()), 1 - d)
        cumul.append(p.detach())
        if pas % 100 == 0:
            if suivi:  # perte des paires seule, puis écart moyen à la réflectance vraie
                q = torch.stack(suivi).nanmean(0)
                noter(paires=round(float(q[0]), 4), reflectance=round(float(q[1]), 3))
                suivi = []
            noter(pas=pas, perte=round(float(torch.stack(cumul).mean()), 4), lr=round(taux, 6), s_par_pas=round((time.time() - t0) / (pas - pas0), 3),
                  go=round(torch.cuda.max_memory_allocated() / 1e9, 1) if dev == "cuda" else 0)
            cumul = []
        if pas in a.instantanes:
            torch.save({"config": ema.config, "ema": ema.state_dict(), "pas": pas, "minutes": 0}, sortie / f"pas{pas}.pt")
        if time.time() - derniere > 60 * a.eval_toutes:
            derniere = time.time()
            sauver((time.time() - debut) / 60)
    sauver((time.time() - debut) / 60 if a.pas_total else a.minutes)
    noter(pas=pas, fin=True)


def options():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie")
    p.add_argument("--depart", type=Path)
    p.add_argument("--minutes", type=float, default=30)
    p.add_argument("--pas_total", type=int, default=0, help="arrêt au nombre de pas et non à la durée : deux bras restent comparables sur un GPU partagé")
    p.add_argument("--graine", type=int, default=1)
    p.add_argument("--lot", type=int, default=16, help="cadres par pas")
    p.add_argument("--lr", type=float, default=3e-4)
    p.add_argument("--lr_neuf", type=float, default=2.0, help="multiplie le taux des couches globales")
    p.add_argument("--chauffe", type=int, default=300)
    p.add_argument("--regions", type=float, default=0.5)
    p.add_argument("--globales", type=int, default=0)
    p.add_argument("--sobre", action="store_true", help="recalcule les blocs les plus lourds au lieu de les garder")
    p.add_argument("--traces", type=Path, nargs="*", default=[])
    p.add_argument("--part_trace", type=float, default=0.0)
    p.add_argument("--faces", type=Path, nargs="*", help="dossiers de `labo.face`, un par dossier de `--traces` : le relief dans la photo la plus de face (E101)")
    p.add_argument("--poids_traces", type=lambda x: [float(y) for y in x.split(",")], help="poids de chaque dossier de scènes tracées. Sans lui, chaque scène compte autant")
    p.add_argument("--plan", default="1,0,0,0", help="parts des scènes seules, avec tuiles, à plusieurs vues, mixtes")
    p.add_argument("--max_scenes", type=int, default=0)
    p.add_argument("--banque", type=Path)
    p.add_argument("--part_banque", type=float, default=0.6)
    p.add_argument("--reserve", type=int, default=200)
    p.add_argument("--part_rejeu", type=float, default=0.0, help="part des scènes tirées de l'ancienne loi, celle de t13")
    p.add_argument("--part_fine", type=float, default=0.0)
    p.add_argument("--physique", type=float, default=0.0, help="poids de la réflectance vraie demandée à chaque cellule (E064)")
    p.add_argument("--teinte", action="store_true", help="la couleur du reflet se permute avec celle de la base")
    p.add_argument("--blanc", type=float, default=0.0, help="écart type d'une erreur de blanc sur la teinte des reflets, par scène")
    p.add_argument("--p_aveugle", type=float, default=0.0, help="part des scènes lues sans la forme : ni cavité, ni normale, ni position")
    p.add_argument("--somme", type=float, default=0.0, help="E269 : biais de P9 (3.5). La perte porte sur la somme des cotes du réseau et de P9, comme dans la chaîne. 0 : le réseau seul, comme avant")
    p.add_argument("--p_separe", type=float, default=0.0, help="part des scènes à plusieurs cadres dont chaque cadre est lu seul, mais comparé aux autres dans la perte : la réponse ne doit pas dépendre de la pose")
    p.add_argument("--instantanes", type=lambda x: [int(y) for y in x.split(",")], default=[])
    p.add_argument("--photo", type=float, default=0.7)
    p.add_argument("--p_liee", type=float, default=0.0, help="part des scènes tracées recoloriées pour que la couleur suive la matière (E097)")
    p.add_argument("--sans_proches", action="store_true", help="la perte ignore les paires de matières que seule la loi v3 permet : le témoin d'E100, sur les mêmes images")
    p.add_argument("--p_recolore", type=float, default=0.25)
    p.add_argument("--eval_toutes", type=float, default=5.0)
    p.add_argument("--plus", nargs="*", help="lit les mesures de `mesures2` dans les fichiers de scènes. Sans noms : celles retenues par le tri")
    p.add_argument("--reels", type=Path, help="lot de `labo.reels_lampes` : de vraies photos d'objets d'une seule matière")
    p.add_argument("--rapprocher", type=float, default=0.0, help="ramène au hasard les descriptions visuelles des matières les unes vers les autres, jusqu'à cette part (E237)")
    p.add_argument("--p_paire", type=float, default=0.0, help="part des scènes lues sous leurs deux appareils, la même pose, chacun à part (E231)")
    p.add_argument("--part_reel", type=float, default=0.0)
    p.add_argument("--jetons", type=int, default=0, metavar="D", help="lit l'ensemble des lampes de chaque cellule (`labo.jetons`, E232), par un étage de largeur D. Zéro : non")
    p.add_argument("--p_sans_plus", type=float, default=0.25, help="part des scènes lues sans ces mesures, avec `--plus`")
    return p


if __name__ == "__main__":
    entrainer(options().parse_args())
