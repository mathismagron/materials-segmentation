"""E149 : un juge qui voit toutes les pièces d'un objet avant de réunir. Il corrige la cote de la chaîne de chaque couple de pièces, et n'apprend que sur des scènes simulées.

    python -m labo.juge yeux <lot> <yeux> --tetes L1=<tete.pt> [L9=<tete.pt>]
    python -m labo.juge fine <lot> <yeux> --nom P1 --tete <tete fine.pt> [--vues 4]
    python -m labo.juge extraire <lot de labo.sim2.produire> <scenes> --regles <regles.json de labo.pieces3d> --yeux L1=<yeux/L1/lot> [...] --reseaux t13=<poids> M1=<poids>
    python -m labo.juge ajouter <scenes> <yeux/P1> --nom P1 --lots <lot> [...]
    python -m labo.juge reels <dossier de labo.pieces3d preparer> <cartes de labo.pieces3d decouper> <reels> --avis t13=<labo.exporter_z> M1=<labo.exporter_z> L1=<avis> [...] --photos <photos>
    python -m labo.juge apprendre <modele.pt> --scenes <scenes>[:<nombre>] [...] --avis t13,M1,L1 [--melange 0.5 | --sans_couleur | --sans_mesures] [--partition 0.5]
    python -m labo.juge noter <modele.pt> [...] --reels <reels> [--scenes <scenes>]

**Piste arrêtée le 2026-12-29 (E149).** Le juge apprend bien sur les scènes simulées, même sans aucune couleur, mais ce qu'il apprend ne passe pas aux vrais objets : aucune recette ne bat la règle de `labo.reunir` sur deux graines.

Une scène et un objet réel s'écrivent au même format : par pièce et par vue, des sommes. On peut donc enlever une vue, réunir deux pièces ou ajouter un avis sans relire une photo.

- `n` [K, V] cellules, `aire` [K] nœuds de surface, `P`, `N` [K, 3] sommes des places et des normales, `e` [K, matières + 1] nœuds de chaque matière (colonne 0 : inconnue)
- `mes` [K, V, M] sommes des mesures physiques de `MESURES`, `mes2` leurs carrés
- `avis` {nom: (somme [K, V, d], somme des carrés [K, V], biais)}
- `aretes` [2, E], `bord` [E, 1 + indices] : la longueur de chaque frontière, puis les indices de `labo.pieces3d` le long d'elle
- `cellules` : la pièce de chaque cellule de chaque vue, pour ajouter un avis (`--ajouter`)
"""

import argparse
import io
import json
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from affinite_contexte.descripteurs import N_TEXTURE, TRANCHES
from labo import pieces3d as p3

B = len(TRANCHES)
PROFIL, COUVERTURE, TEINTE = 2 + 2 * B + N_TEXTURE + B, 2 + 3 * B + N_TEXTURE + B, 2 + 6 * B + N_TEXTURE + B  # comme `labo.reflets`
TRAME, SCALAIRES = slice(28, 34), slice(103, 109)  # résidu, confiance, clarté, écart entre vues, minimum, pente
MESURES = {"profil": 13, "surete": 13, "teinte": 4, "trame": 6, "plus": 10, "scalaires": 6, "couleur": 4}
ESSAIS = 2          # lectures de chaque réseau par vue : sur les vrais objets, deux valent six (E149)
PIECES_MAX = 150
POIDS = {"t13": 0.226, "M1": 0.552, "tetes": 0.565, "zero": 0.324}  # poids de la chaîne d'E140 : M1 porte aussi celui de N115, `tetes` se partage entre les têtes qui n'ont pas le leur
BASE = ("L1", "L9")  # têtes qui servent au découpage des scènes, et aux indices de frontière


# ------------------------------------------------------------------------------------------------ mesures d'une vue


def mesures_de(x, plus, couleur):
    """[cellules, somme de MESURES] : chaque mesure de reflet déjà multipliée par sa sûreté. `x` : canaux du raster [122, Nc]."""
    w = torch.expm1(x[COUVERTURE:COUVERTURE + B])
    w = w * (w > 0.3)
    return torch.cat([x[PROFIL:PROFIL + B] * w, w, x[TEINTE:TEINTE + 4], x[TRAME], plus, x[SCALAIRES], couleur.T]).T.nan_to_num(0)


def sommer(vues, cle, ou, K):
    """[K, V, d] et [K, V] : sommes d'une description par pièce et par vue, et de son carré."""
    s = [p3.ajouter(v[cle].float(), t, K) for v, t in zip(vues, ou)]
    c = [p3.ajouter((v[cle].float() ** 2).sum(1), t, K) for v, t in zip(vues, ou)]
    return torch.stack(s, 1), torch.stack(c, 1)


def resumer(vues, ou, d, l, V, avis):
    """Le format commun d'une scène. `ou` : pièce de chaque cellule du maillage, par vue. `d` : l'objet préparé, `l` : pièce de chaque atome, `V` : matière de chaque atome [atomes, matières + 1]."""
    K = int(l.max()) + 1
    S, a, b = p3.etat(d, l.to(d["aretes"].device))
    mes = [v["mes"].float() for v in vues]
    r = {"n": torch.stack([torch.bincount(t, minlength=K) for t in ou], 1), "aire": S["n"].cpu(), "P": S["P"].cpu(), "N": S["N"].cpu(), "e": p3.ajouter(V, l.cpu(), K), "pas": d["pas"],
         "mes": torch.stack([p3.ajouter(m, t, K) for m, t in zip(mes, ou)], 1), "mes2": torch.stack([p3.ajouter(m**2, t, K) for m, t in zip(mes, ou)], 1), "aretes": a.cpu(), "bord": b.cpu(), "avis": {}}
    for nom in avis:
        r["avis"][nom] = (*sommer(vues, nom, ou, K), torch.tensor([float(v[f"b|{nom}"]) for v in vues]))
    return r


# ------------------------------------------------------------------------------------------------ scènes simulées


def vue_simulee(d, lampes):
    """Une lecture simulée au format de `labo.pieces3d.lire_vue`, sans les avis."""
    from PIL import Image

    from labo.reel.frontieres import grille, pas_mm

    m, q = d["masque"].numpy() > 0, int(d["q"])
    (h, w), c = m.shape, np.flatnonzero(m.ravel())
    P, N = d["P"].float(), d["N"].float()
    sur = N.norm(dim=1) > 0.5
    with np.load(lampes) as z:
        im = np.asarray(Image.open(io.BytesIO(z["i0"].tobytes())).convert("RGB"), np.float32) / 255
    y, x = np.nonzero(d["masque_px"].numpy() > 0)
    plein = np.full((h * q, w * q, 3), 0.5, np.float32)
    plein[y.min():y.max() + 1, x.min():x.max() + 1] = im
    couleur = p3.teinte_et_clarte(torch.from_numpy(p3.lineaire(plein).reshape(h, q, w, q, 3).mean((1, 3)).reshape(-1, 3)[c]))
    numero = torch.where(sur, sur.cumsum(0) - 1, -1)
    carte = torch.as_tensor(grille(np.arange(len(c)), c, (h, w), -1))
    v = {"P": P, "N": N, "cos": d["x"][110].float().clamp(0.05, 1), "couleur": couleur, "trame": d["x"][TRAME].float().T.nan_to_num(0), "mes": mesures_de(d["x"].float(), d["plus"].float(), couleur), "e": d["e"].long()}
    return {k: t[sur] for k, t in v.items()} | {"carte": torch.where(carte >= 0, numero[carte.clamp_min(0)], -1), "pas": pas_mm(P.numpy(), c, (h, w)), "sur": sur}


@torch.no_grad()
def lire_reseau(reseau, ds, essais=ESSAIS, dev="cuda", par_lot=8):
    """Descriptions d'un réseau pour plusieurs vues sans lien entre elles, lues ensemble : [(z [Nc, d], biais)]. L'objet entier seul, sans les tuiles fines."""
    from labo.apprendre import bloc, cadres_de, entier
    from labo.multi import tourner_cadre

    res, cs = [[] for _ in ds], []
    for d in ds:
        c, = cadres_de([{**d, "e": torch.full((len(d["P"]),), -1)}], torch.device(dev))
        if not getattr(reseau, "plus", None):
            c.plus = None
        if getattr(reseau, "face", None) is None:
            c.face = None
        cs.append((c, entier(c), bloc(c)))
    faire = [(i, t) for t in range(essais) for i in range(len(ds))]
    perms = [(0, 1, 2), (1, 2, 0), (2, 0, 1), (0, 2, 1), (2, 1, 0), (1, 0, 2)]
    for a in range(0, len(faire), par_lot):
        lot = []
        for i, t in faire[a:a + par_lot]:  # les mêmes tirages que `labo.gpu.lire_cadres`
            c = tourner_cadre(cs[i][1], (t * 3) % 8, perms[t % 6], reseau.config.get("teinte", False))
            Q = torch.linalg.qr(torch.randn(3, 3, generator=torch.Generator(dev).manual_seed(t), device=dev))[0]
            geo = c.geo.clone()
            geo[:3], geo[3:6] = torch.einsum("ij,jhw->ihw", Q, c.geo[:3]), torch.einsum("ij,jhw->ihw", Q, c.geo[3:6])
            c.geo = geo
            lot.append(c)
        with torch.autocast("cuda", torch.bfloat16, enabled=dev.startswith("cuda")):
            z = reseau(lot, list(range(len(lot))))[0].float()
        for j, (i, t) in enumerate(faire[a:a + par_lot]):
            h, w = lot[j].r.masque.shape
            v, k = z[j][:, :h, :w], (t * 3) % 8
            v = v.transpose(-1, -2) if k & 4 else v
            v = v.flip(-2) if k & 2 else v
            v = v.flip(-1) if k & 1 else v
            y, x = torch.nonzero(cs[i][0].r.masque > 0, as_tuple=True)
            res[i].append(v[:, y // cs[i][2], x // cs[i][2]].T / essais**0.5)
    return [(torch.cat(r, 1), float(reseau.biais)) for r in res]


def decouper_scene(tache):
    """Sur le processeur : les pièces d'une scène et leurs sommes. `vues` portent déjà les avis."""
    nom, vues, avis, regle, sortie, infos = tache
    torch.set_num_threads(1)
    tetes = [a for a in avis if a not in ("t13", "M1", "N115")]
    for v in vues:
        v["q"], v["b|q"] = torch.cat([v[a].float() for a in tetes], 1) / len(tetes) ** 0.5, sum(v[f"b|{a}"] for a in tetes) / len(tetes)
    d = p3.assembler(nom, [], vues, ["q"], ["t13", "M1"], "cpu")
    l = p3.decouper(d, regle, voulu=p3.VOULU, garder=[p3.VOULU])[1][p3.VOULU]
    niveaux = p3.reunir_sures(d, l, regle, [4.0, 2.5, 1.5, 0.5])
    e = torch.zeros(len(d["atome"]), max(int(v["e"].max()) for v in vues) + 2)
    for v, i in zip(vues, d["noeud"]):
        e.index_put_((i, v["e"] + 1), torch.ones(len(i)), accumulate=True)
    e = torch.where(e[:, 1:].sum(1) > 0, e[:, 1:].argmax(1) + 1, 0)
    V = torch.zeros(len(d["S"]["n"]), int(e.max()) + 1).index_put_((d["atome"], e), torch.ones(len(e)), accumulate=True)
    ou = [l[d["atome"][i]] for i in d["noeud"]]
    r = resumer(vues, ou, d, l, V, avis) | infos
    vers = lambda c: torch.zeros(int(l.max()) + 1, dtype=torch.long).index_put_((l,), c)  # une pièce fine est dans une seule pièce plus grosse
    r["niveaux"] = {k: vers(c).short() for k, c in niveaux.items()}
    r["cellules"] = [torch.full((len(v["sur"]),), -1, dtype=torch.int16).index_put_((v["sur"].nonzero()[:, 0],), t.short()) for v, t in zip(vues, ou)]
    ecrire(r, sortie / f"{nom}.pt")
    return nom, int(l.max()) + 1


def ecrire(r, chemin):
    """Demi-précision pour les sommes, une fois ramenées à des moyennes par vue."""
    n = r["n"].float().clamp_min(1)
    m = {**r, "mes": (r["mes"] / n[..., None]).half(), "mes2": (r["mes2"] / n[..., None]).clamp_max(6e4).half(), "avis": {k: ((s / n[..., None]).half(), (c / n).half(), b) for k, (s, c, b) in r["avis"].items()}, "moyennes": True}
    tmp = chemin.with_suffix(".tmp")
    torch.save(m, tmp)
    tmp.rename(chemin)


def limiter(r, K):
    """Les `K` plus grandes pièces, dans leur ordre. Un objet fait de milliers d'éclats sans contact ne descend pas à `K` pièces."""
    if len(r["aire"]) <= K:
        return r
    o = r["aire"].argsort(descending=True)[:K].sort().values
    neuf = torch.full((len(r["aire"]),), -1, dtype=torch.long).index_put_((o,), torch.arange(K))
    a = neuf[r["aretes"]]
    ok = (a >= 0).all(0)
    vers = {k: v[o].long().unique(return_inverse=True)[1] for k, v in r["niveaux"].items()}
    return {**r, **{k: r[k][o] for k in ("n", "aire", "P", "N", "e", "mes", "mes2")}, "avis": {k: (s[o], c[o], b) for k, (s, c, b) in r["avis"].items()}, "aretes": a[:, ok], "bord": r["bord"][ok], "niveaux": vers}


def ouvrir(chemin):
    r = limiter(torch.load(chemin, weights_only=False), p3.VOULU)
    n = r["n"].float()
    return {**r, "n": n, "mes": r["mes"].float() * n[..., None], "mes2": r["mes2"].float() * n[..., None], "avis": {k: (s.float() * n[..., None], c.float() * n, b) for k, (s, c, b) in r["avis"].items()}}


@torch.no_grad()
def lire_tetes(modele, tetes, vues, base, masque, forme, cellules, cote=896, decalages=2, dev="cuda", bloc=1500):
    """Plusieurs têtes en une seule lecture du modèle visuel qu'elles partagent. Même calcul que `labo.tete_lampes.lire_vue`, mais les cellules passent par morceaux : 3 Go au lieu de 8 sur une grande vue."""
    from labo.tete_lampes import descripteurs
    from labo.visuel import GRIS
    from PIL import Image

    _, w, q = (int(v) for v in forme)
    y, x = np.nonzero(masque)
    s = cote / max(np.ptp(y) + 1, np.ptp(x) + 1)
    H, W = masque.shape
    h2, w2, p = round(H * s), round(W * s), modele.pas
    grands = torch.from_numpy(np.stack([np.asarray(Image.fromarray(v).resize((w2, h2), Image.BICUBIC)) for v in vues])).permute(0, 3, 1, 2)
    cy, cx = (torch.as_tensor((c + 0.5) * q * t / T, dtype=torch.float32, device=dev) for c, t, T in ((cellules // w, h2, H), (cellules % w, w2, W)))
    th, tw = (-(-(n + p // 2) // p) * p for n in (h2, w2))
    sorties = {k: torch.zeros(len(cellules), 32, device=dev) for k in tetes}
    pas = {1: [(0, 0)], 2: [(0, 0), (p // 2, p // 2)]}[decalages]
    for dy, dx in pas:
        toile = torch.full((len(vues), 3, th, tw), round(255 * GRIS), dtype=torch.uint8)
        toile[:, :, dy:dy + h2, dx:dx + w2] = grands
        cartes = descripteurs(modele, toile, dev, 1)
        grille = torch.stack([2 * (cx + dx) / tw - 1, 2 * (cy + dy) / th - 1], 1)
        for a in range(0, len(cellules), bloc):
            g = grille[a:a + bloc][None, None].expand(len(vues), -1, -1, -1)
            lues = [F.grid_sample(c.float(), g, mode="bilinear", padding_mode="border", align_corners=False)[:, :, 0].transpose(1, 2) for c in cartes]
            for k, t in tetes.items():
                sorties[k][a:a + bloc] += t(lues, base.to(dev)) / len(pas)
    return sorties


def lire_yeux(a):
    """L'avis de plusieurs têtes sur chaque lecture simulée : `<sortie>/<tete>/<lot>/<n>_<ref>.npz`, au format de `labo.yeux`."""
    from labo.sim2.stockage import lire_lecture
    from labo.tete_lampes import charger_etat
    from labo.yeux import toile_de

    if a.memoire:
        torch.cuda.set_per_process_memory_fraction(a.memoire * 1e9 / torch.cuda.get_device_properties(0).total_memory)
    tetes = {}
    for k, f in a.tetes:
        tetes[k], modele = charger_etat(Path(f), "cuda")
        (a.sortie / k / a.lot.name).mkdir(parents=True, exist_ok=True)
        assert not len(tetes[k].contexte), f"{k} : une tête à contexte se lit par `labo.yeux`"
    manque = lambda f: [k for k in tetes if not (a.sortie / k / a.lot.name / f"{f.stem}.npz").exists()]
    tous = sorted((a.lot / "rasters").glob("*_*.pt"))
    if a.max:
        voulues = set(sorted({f.stem.rsplit("_", 1)[0] for f in tous})[: a.max])
        tous = [f for f in tous if f.stem.rsplit("_", 1)[0] in voulues]
    fichiers = [f for f in tous if manque(f) and (a.lot / "lampes" / f"{f.stem}.npz").exists() and time.time() - f.stat().st_mtime > 60]

    def lire(f):
        d = lire_lecture(f)
        return f, d, toile_de(a.lot / "lampes" / f"{f.stem}.npz", d, a.images)

    t0 = time.time()
    with ThreadPoolExecutor(2) as ex:
        for i in range(0, len(fichiers), 16):
            for f, d, (vues, base, mp) in ex.map(lire, fichiers[i:i + 16]):
                r = lire_tetes(modele, tetes, vues, base, mp, (*d["masque"].shape, d["q"]), np.flatnonzero(d["masque"].numpy().ravel() > 0), a.cote)
                for k in manque(f):
                    tmp = a.sortie / k / a.lot.name / f"{f.stem}.tmp"
                    with open(tmp, "wb") as g:
                        np.savez(g, tete=r[k].half().cpu().numpy(), biais=np.float32(tetes[k].biais.item()))
                    tmp.replace(tmp.with_suffix(".npz"))
    print(f"{len(fichiers)} lectures, {len(tetes)} têtes, {time.time() - t0:.0f} s", flush=True)


def lire_fine(a):
    """L'avis d'une tête fine (`labo.tete_fine`) sur quelques vues de chaque scène, réparties sur ses poses : elle coûte dix fois une tête ordinaire. Même format que `lire_yeux`."""
    from labo.sim2.stockage import lire_lecture
    from labo.tete_fine import charger_etat, lire_cellules
    from labo.yeux import toile_de

    torch.cuda.set_per_process_memory_fraction(a.memoire * 1e9 / torch.cuda.get_device_properties(0).total_memory)
    tete, modele = charger_etat(a.tete, "cuda")
    but = a.sortie / a.nom / a.lot.name
    but.mkdir(parents=True, exist_ok=True)
    scenes = {}
    for f in sorted((a.lot / "rasters").glob("*_*.pt")):
        scenes.setdefault(f.stem.rsplit("_", 1)[0], []).append(f)
    fichiers = [f for s in list(scenes.values())[: a.max or None] for f in s[:: max(1, len(s) // a.vues)][: a.vues] if not (but / f"{f.stem}.npz").exists() and (a.lot / "lampes" / f"{f.stem}.npz").exists() and time.time() - f.stat().st_mtime > 60][: a.au_plus or None]

    def lire(f):
        d = lire_lecture(f)
        return f, d, toile_de(a.lot / "lampes" / f"{f.stem}.npz", d, a.images)

    t0 = time.time()
    with ThreadPoolExecutor(2) as ex:
        for i in range(0, len(fichiers), 16):
            for f, d, (vues, base, mp) in ex.map(lire, fichiers[i:i + 16]):
                with torch.no_grad():
                    z = lire_cellules(modele, tete, vues, base, mp, (*d["masque"].shape, d["q"]), np.flatnonzero(d["masque"].numpy().ravel() > 0), a.cote, essais=a.essais)
                tmp = but / f"{f.stem}.tmp"
                with open(tmp, "wb") as g:
                    np.savez(g, tete=z.half().cpu().numpy(), biais=np.float32(tete.biais.item()))
                tmp.replace(tmp.with_suffix(".npz"))
            print(f"{min(i + 16, len(fichiers))} sur {len(fichiers)} en {time.time() - t0:.0f} s, {torch.cuda.max_memory_allocated() / 1e9:.1f} Go", flush=True)


def ajouter(a):
    """Un avis de plus sur des scènes déjà extraites, d'après la pièce gardée de chaque cellule. Une vue que l'avis n'a pas lue compte pour rien : son biais reste à 0."""
    faits = 0
    for lot in a.lots:
        yeux = a.yeux / lot.name
        for f in sorted(a.scenes.glob(f"{lot.name}_*.pt")):
            r = torch.load(f, weights_only=False)
            if a.nom in r["avis"] and not a.refaire:
                continue
            vues = sorted((lot / "rasters").glob(f"{f.stem.removeprefix(lot.name + '_')}_*.pt"))
            assert len(vues) == len(r["cellules"]), f"{f.name} : {len(vues)} vues pour {len(r['cellules'])}"
            lues = [yeux / f"{v.stem}.npz" for v in vues]
            if not any(x.exists() for x in lues):
                continue
            K, V = r["n"].shape
            s, c, b = torch.zeros(K, V, 32), torch.zeros(K, V), torch.zeros(V)
            for j, (x, t) in enumerate(zip(lues, r["cellules"])):
                if x.exists():
                    with np.load(x) as z:
                        q, b[j] = torch.from_numpy(z["tete"].astype(np.float32)), float(z["biais"])
                    assert len(q) == len(t), f"{x} : {len(q)} cellules pour {len(t)}"
                    m, k = t >= 0, t[t >= 0].long()
                    n = r["n"][:, j].float().clamp_min(1)
                    s[:, j], c[:, j] = p3.ajouter(q[m], k, K) / n[:, None], p3.ajouter((q[m] ** 2).sum(1), k, K) / n
            r["avis"][a.nom] = (s.half(), c.half(), b)
            tmp = f.with_suffix(".tmp")
            torch.save(r, tmp)
            tmp.rename(f)
            faits += 1
    print(f"{a.nom} ajouté à {faits} scènes", flush=True)


def extraire(a):
    from labo.multi import depuis
    from labo.sim2.stockage import lire_lecture

    a.sortie.mkdir(parents=True, exist_ok=True)
    regle, yeux = json.loads(a.regles.read_text(encoding="utf-8"))["tous"], dict(a.yeux)
    i, n = map(int, a.part.split("/"))
    scenes, attendre = {}, set()
    for f in sorted((a.lot / "rasters").glob("*_*.pt")):
        s = f.stem.rsplit("_", 1)[0]
        scenes.setdefault(s, []).append(f)
        if time.time() - f.stat().st_mtime < 90 or not (a.lot / "lampes" / f"{f.stem}.npz").exists() or not all((Path(y) / f"{f.stem}.npz").exists() for y in yeux.values()):
            attendre.add(s)  # encore en cours d'écriture, ou un avis manque à l'une de ses vues
    scenes = {s: f for s, f in scenes.items() if s not in attendre}
    noms = [s for s in list(scenes)[: a.max or None][i::n] if not (a.sortie / f"{a.lot.name}_{s}.pt").exists()]
    reseaux = {k: depuis(f, "cuda").eval() for k, f in a.reseaux}

    def lire(s):
        ds, vues = [lire_lecture(f) for f in scenes[s]], []
        for f, d in zip(scenes[s], ds):
            v = vue_simulee(d, a.lot / "lampes" / f"{f.stem}.npz")
            for k, y in yeux.items():
                with np.load(Path(y) / f"{f.stem}.npz") as z:
                    v[k], v[f"b|{k}"] = torch.from_numpy(z["tete"])[v["sur"]], float(z["biais"])
            vues.append(v)
        return s, ds, vues

    t0, faits, attente = time.time(), 0, []
    with ThreadPoolExecutor(2) as lecteurs, ProcessPoolExecutor(a.fils) as ex:
        for debut in range(0, len(noms), 16):
            for s, ds, vues in lecteurs.map(lire, noms[debut:debut + 16]):
                for k, r in reseaux.items():
                    for v, (z, b) in zip(vues, lire_reseau(r, ds, a.essais)):
                        v[k], v[f"b|{k}"] = p3.reduire(z[v["sur"].to(z.device)]).half().cpu().numpy(), b
                infos = {"source": ds[0].get("source"), "famille": ds[0].get("famille"), "lot": a.lot.name}
                vues = [{k: x.numpy() if torch.is_tensor(x) else x for k, x in v.items()} for v in vues]  # un tenseur passé à un autre processus garde un fichier ouvert
                attente.append(ex.submit(depuis_numpy, (f"{a.lot.name}_{s}", vues, [*reseaux, *yeux], regle, a.sortie, infos)))
                while len(attente) > 3 * a.fils or attente and attente[0].done():
                    attente.pop(0).result()
                    faits += 1
                    if faits % 50 == 0:
                        print(f"{faits} scènes sur {len(noms)} en {time.time() - t0:.0f} s", flush=True)
        for f in attente:
            f.result()
    print(f"fini, {len(noms)} scènes en {time.time() - t0:.0f} s", flush=True)


def depuis_numpy(tache):
    nom, vues, *reste = tache
    return decouper_scene((nom, [{k: torch.from_numpy(x) if isinstance(x, np.ndarray) else x for k, x in v.items()} for v in vues], *reste))


# ------------------------------------------------------------------------------------------------ vrais objets


def deux_essais(z, essais=ESSAIS):
    """D'une description de `labo.exporter_z` (six lectures entières puis six à tuiles, bout à bout), les premières lectures entières : ce que lit `lire_reseau`."""
    d = 32  # nombres par lecture
    return z[:, :d * essais] * (z.shape[1] / d / essais) ** 0.5


@torch.no_grad()
def un_reel(tache):
    """Un objet annoté, avec les pièces déjà découpées, au format des scènes. La matière `e` ne sert qu'à noter."""
    objet, prepare, cartes, avis, photos, sortie = tache
    from labo.bords import avis_cellules
    from labo.reel.frontieres import raster_de

    torch.set_num_threads(2)
    d = torch.load(prepare / f"{objet}.pt", weights_only=False, map_location="cpu")
    with np.load(cartes / objet / "3d" / f"{objet}_surface.npz") as z:
        par_noeud = torch.as_tensor(z["matiere"].astype(np.int64))
    m, at = len(d["S"]["n"]), d["atome"]
    l = torch.zeros(m, dtype=torch.long).index_put_((at,), par_noeud)
    vues, ou, sommes = [], [], {k: [] for k in avis}
    for cas, i, sur in zip(d["cas"], d["noeud"], d["sur"]):
        r = raster_de(cas)
        v = p3.lire_vue(cas, {}, {}, photos, "cpu")
        v = {"mes": mesures_de(r["x"].float()[:, sur], r["plus"].float()[:, sur], v["couleur"])}
        for nom, dossier in avis.items():
            (_, z, b), = avis_cellules(dossier, cas)
            v[nom], v[f"b|{nom}"] = p3.reduire(deux_essais(z.float()))[sur] if nom in RESEAUX else z[sur], b
            sommes[nom].append((p3.ajouter(v[nom].float(), at[i], m), p3.ajouter((v[nom].float() ** 2).sum(1), at[i], m), torch.bincount(at[i], minlength=m).float()))
        vues.append(v), ou.append(par_noeud[i])
    # les indices de frontière se relisent avec les mêmes avis que les scènes, sans les masques de SAM
    tetes = [k for k in avis if k in BASE]
    S, n = {k: d["S"][k].float() for k in ("n", "P", "N", "couleur", "couleur²", "trame", "trame²")}, sum(x[2] for x in sommes[tetes[0]]).clamp_min(1)
    S["q"] = torch.cat([sum(x[0] for x in sommes[k]) / n[:, None] * S["n"][:, None] for k in tetes], 1) / len(tetes) ** 0.5
    S["q²"] = sum(sum(x[1] for x in sommes[k]) / n * S["n"] for k in tetes) / len(tetes)
    for k in ("t13", "M1"):
        S[k], S[f"{k}²"], S["vus"] = (torch.stack([x[j] for x in sommes[k]], 1) for j in range(3))
    neuf = {**{k: d[k] for k in ("aretes", "longueur", "pas")}, "S": S, "biais": {"q": float(np.mean([vues[0][f"b|{k}"] for k in tetes])), **{k: float(np.mean([v[f"b|{k}"] for v in vues])) for k in ("t13", "M1")}}}
    V, noms = p3.comptes(d, prepare)
    r = resumer(vues, ou, neuf, l, V, list(avis)) | {"source": objet, "famille": "reel", "lot": "reel", "noms": noms, "niveaux": {}}
    ecrire(r, sortie / f"{objet}.pt")
    return objet, int(l.max()) + 1


def reels(a):
    a.sortie.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.fils) as ex:
        for o, k in ex.map(un_reel, [(o, a.prepare, a.cartes, dict(a.avis), a.photos, a.sortie) for o in a.objets if not (a.sortie / f"{o}.pt").exists()]):
            print(o, k, "pièces", flush=True)


# ------------------------------------------------------------------------------------------------ des sommes aux indices, par lots


NM = sum(MESURES.values())
PLACES = dict(zip(MESURES, np.cumsum([0, *MESURES.values()][:-1]).tolist()))
DE_LA_BASE = [*range(PLACES["couleur"], PLACES["couleur"] + 4), PLACES["scalaires"] + 2, PLACES["scalaires"] + 4, PLACES["plus"] + 1]  # teinte et clarté de la base, et l'écart du reflet à elle
DU_REFLET = [*range(PLACES["teinte"], PLACES["teinte"] + 4), PLACES["plus"], PLACES["plus"] + 5, PLACES["plus"] + 6]
RESEAUX = ("t13", "M1", "N115")
PAS_ZERO = [round(-1 + 0.25 * i, 2) for i in range(13)]  # -1 à 2
BORDS = 8  # le long d'une frontière : cote, écart, teinte, clarté, trame, pli creux, pli bombé, marche
ARETES_MAX = 1400


def empiler(R, avis, dev, matieres=16):
    """Des scènes en un seul lot, complétées de vide."""
    K, V = max(len(r["aire"]) for r in R), max(r["n"].shape[1] for r in R)
    Z = lambda *f, t=torch.float32: torch.zeros(len(R), *f, dtype=t)
    L = {"n": Z(K, V), "aire": Z(K), "P": Z(K, 3), "N": Z(K, 3), "e": Z(K, matieres), "mes": Z(K, V, NM), "mes2": Z(K, V, NM), "aretes": Z(2, ARETES_MAX, t=torch.long), "bord": Z(ARETES_MAX, 1 + BORDS)}
    large = {k: next((r["avis"][k][0].shape[2] for r in R if k in r["avis"]), 32) for k in avis}
    L |= {f"{k}|{x}": Z(K, V, large[k]) if x == "s" else Z(K, V) if x == "c" else Z(V) for k in avis for x in "scb"}
    L["niveaux"], L["la"] = torch.arange(K).expand(len(R), 6, K).clone(), Z(len(avis))
    for i, r in enumerate(R):
        k, v = r["n"].shape
        for c in ("aire", "P", "N"):
            L[c][i, :k] = r[c]
        L["e"][i, :k, :min(matieres, r["e"].shape[1])] = r["e"][:, :matieres]
        for c in ("n", "mes", "mes2"):
            L[c][i, :k, :v] = r[c]
        for j, a in enumerate(avis):  # `la` : un avis jamais lu sur ce lot reste absent, comme un avis éteint
            if a not in r["avis"]:
                continue
            L["la"][i, j], (s, c, b) = 1, r["avis"][a]
            L[f"{a}|s"][i, :k, :v], L[f"{a}|c"][i, :k, :v], L[f"{a}|b"][i, :v] = s, c, b
        o = r["bord"][:, 0].argsort(descending=True)[:ARETES_MAX]
        L["aretes"][i, :, :len(o)], L["bord"][i, :len(o)] = r["aretes"][:, o], r["bord"][o][:, :1 + BORDS]
        for j, c in enumerate(r["niveaux"].values()):
            L["niveaux"][i, j + 1, :k] = c.long()
    return {k: x.to(dev) for k, x in L.items()}  # des sommes : la demi-précision déborderait


def choisir(L, i, dev=None):
    """Quelques scènes du lot, envoyées sur la carte si on la nomme. Le lot entier reste en mémoire ordinaire."""
    return {k: x[i].to(dev or x.device, non_blocking=True) for k, x in L.items()}


def reunir_pieces(L, vers, K):
    """Le même lot avec d'autres pièces : `vers` [B, K] donne la nouvelle pièce de chacune. Les sommes s'ajoutent."""
    def ranger(x):
        return x.new_zeros(x.shape[0], K, *x.shape[2:]).scatter_add_(1, vers.view(*vers.shape, *[1] * (x.dim() - 2)).expand_as(x), x)

    r = {k: ranger(x) if k in ("n", "aire", "P", "N", "e", "mes", "mes2") or k[-2:] in ("|s", "|c") else x for k, x in L.items()}
    r["aretes"] = torch.stack([vers.gather(1, L["aretes"][:, j]) for j in (0, 1)], 1)
    return r


def garder_grandes(L, K=PIECES_MAX):
    """Les `K` plus grandes pièces d'abord. Les autres, minuscules, sortent du lot."""
    o = L["aire"].argsort(1, descending=True)
    rang = torch.empty_like(o).scatter_(1, o, torch.arange(o.shape[1], device=o.device).expand_as(o))
    r = {k: x.gather(1, o[:, :K].view(*o[:, :K].shape, *[1] * (x.dim() - 2)).expand(-1, -1, *x.shape[2:])) if k in ("n", "aire", "P", "N", "e", "mes", "mes2") or k[-2:] in ("|s", "|c") else x for k, x in L.items()}
    r["aretes"], r["ordre"] = torch.stack([rang.gather(1, L["aretes"][:, j]) for j in (0, 1)], 1), o[:, :K]
    return r


def cotes(L, avis, h=None, gain=None):
    """Pour chaque avis : cote moyenne [B, K, K], écart des moyennes, désordre par pièce, et « vus ensemble ». Un réseau se compare vue par vue, une tête sur toutes les vues réunies."""
    r = {}
    for a in avis:
        s, c, n, b = L[f"{a}|s"], L[f"{a}|c"], L["n"], L[f"{a}|b"]
        if a not in RESEAUX:
            n = n * (b != 0)[:, None]  # une tête peut n'avoir lu que quelques vues : son biais vaut 0 ailleurs
            vu = (n.sum(1) > 0).float()
            s, c, n, b = s.sum(2, keepdim=True), c.sum(2, keepdim=True), n.sum(2, keepdim=True), ((b * vu).sum(1) / vu.sum(1).clamp_min(1))[:, None]
        m = (s / n.clamp_min(1)[..., None]).transpose(1, 2)  # [B, V, K, d]
        v = (c / n.clamp_min(1)).transpose(1, 2) - (m**2).sum(-1)
        v, k = v.clamp_min(0), n.transpose(1, 2)
        d = torch.cdist(m, m, compute_mode="donot_use_mm_for_euclid_dist") ** 2
        w = k[..., None] * k[:, :, None] * ((k >= 2)[..., None] & (k >= 2)[:, :, None])
        t = w.sum(1).clamp_min(1e-9)
        r[a] = ((w * (b[:, :, None, None] - d - v[..., None] - v[:, :, None]).clamp(-8, 8)).sum(1) / t, (w * d).sum(1) / t, (k * v).sum(1) / k.sum(1).clamp_min(1), w.sum(1) > 0)
    return r


def eteindre(C, avis, presents):
    """Les cotes, à zéro pour un avis absent [B, avis]."""
    p = lambda j, d: presents[:, j].view(-1, *[1] * d)
    return {a: (c * p(j, 2), d * p(j, 2), v * p(j, 1), vu & (p(j, 2) > 0)) for j, a in enumerate(avis) for c, d, v, vu in [C[a]]}


def chaine(C, avis, presents, poids=POIDS):
    """Cote de la chaîne, d'après les avis présents [B, avis]. Un couple jamais vu ensemble par un réseau prend la cote des têtes."""
    tetes = [a for a in avis if a not in RESEAUX]
    partage = [a for a in tetes if a not in poids]
    w = {a: poids[a] if a in poids else poids["tetes"] / len(partage) for a in avis}
    p = {a: w[a] * presents[:, j, None, None] for j, a in enumerate(avis)}
    q = sum(p[a] * C[a][0] for a in tetes) / sum(p[a] for a in tetes).clamp_min(1e-6)
    total = sum(p[a] * (C[a][0] if a in tetes else torch.where(C[a][3], C[a][0], q)) for a in avis)
    return total * sum(w.values()) / sum(p.values()) - poids["zero"]


def moyennes(L):
    """Par pièce : profil du reflet et sa sûreté, puis moyenne et écart-type de chaque autre mesure."""
    n, m, m2 = L["n"].sum(2).clamp_min(1)[..., None], L["mes"].sum(2), L["mes2"].sum(2)
    w = m[..., PLACES["surete"]:PLACES["surete"] + B]
    f = w / (w + 30)
    aire = L["aire"][..., None] * f
    p = m[..., :B] / w.clamp_min(1e-3)
    moyen = (aire * p).sum(1, keepdim=True) / aire.sum(1, keepdim=True).clamp_min(1e-6)
    p = f * p + (1 - f) * moyen  # un profil peu vu se rapproche de celui de l'objet
    x = m[..., 2 * B:] / n
    return p, f, x, (m2[..., 2 * B:] / n - x**2).clamp_min(0).sqrt()


def indices(L, C, avis, mesures=True, couleur=True, contenu=False):
    """Indices par pièce [B, K, D] et par couple [B, K, K, D'], bruts. `mesures` faux : le témoin, sans rien de ce qui se mesure sur une pièce. `contenu` : la description moyenne de chaque tête, dont l'espace est le même d'une scène à l'autre."""
    vif, aire = L["aire"] > 0, L["aire"] / L["aire"].sum(1, keepdim=True).clamp_min(1e-9)
    K = aire.shape[1]
    la = torch.log(aire.clamp_min(1e-5))
    P, N = L["P"] / L["aire"].clamp_min(1e-9)[..., None], L["N"] / L["aire"].clamp_min(1e-9)[..., None]
    centre = (aire[..., None] * P).sum(1, keepdim=True)
    taille = ((aire * ((P - centre) ** 2).sum(-1)).sum(1).sqrt()).clamp_min(1e-3)
    noeuds, couples = [la[..., None]], []
    for a in avis:
        r, d, v, vu = C[a]
        couples += [r, d.clamp_max(20).sqrt(), torch.minimum(v[:, :, None], v[:, None]), torch.maximum(v[:, :, None], v[:, None]), vu.float()]
        if mesures:
            noeuds.append(v[..., None])
    if contenu:
        noeuds += [L[f"{a}|s"].sum(2) / (L["n"] * (L[f"{a}|b"] != 0)[:, None]).sum(2).clamp_min(1)[..., None] for a in avis if a not in RESEAUX]
    bord = L["bord"].new_zeros(len(aire), K * K, 1 + BORDS)
    i, j = L["aretes"][:, 0], L["aretes"][:, 1]
    ok = (i < K) & (j < K) & (i != j) & (L["bord"][..., 0] > 0)
    for x, y in ((i, j), (j, i)):
        bord.scatter_add_(1, torch.where(ok, x * K + y, 0)[..., None].expand(-1, -1, 1 + BORDS), L["bord"] * ok[..., None])
    bord = bord.view(len(aire), K, K, -1)
    long = bord[..., 0]
    contact = (long > 0).float()
    couples += [contact, torch.log1p(long) * contact, torch.log1p(long / torch.minimum(L["aire"][:, :, None], L["aire"][:, None]).clamp_min(1).sqrt())]
    quels = [0, 1, 5, 6, 7] if not mesures else range(BORDS)
    quels = [k for k in quels if couleur or k not in (2, 3)]
    couples += [bord[..., 1 + k] / long.clamp_min(1e-6) * contact for k in quels]
    couples += [torch.cdist(P, P) / taille[:, None, None], (N[:, :, None] * N[:, None]).sum(-1), torch.minimum(la[:, :, None], la[:, None]), torch.maximum(la[:, :, None], la[:, None])]
    if mesures:
        p, f, x, s = moyennes(L)
        if not couleur:  # ni la base, ni le reflet
            garde = torch.ones(x.shape[-1], device=x.device)
            garde[[k - 2 * B for k in (*DE_LA_BASE, *DU_REFLET)]] = 0
            x, s = x * garde, s * garde
        tout = torch.cat([p, x], -1)
        noeuds += [p, f, x, s, tout - (aire[..., None] * tout).sum(1, keepdim=True), N.norm(dim=-1, keepdim=True)]
        ecart = lambda y: (y[:, :, None] - y[:, None]).abs()
        g = f[:, :, None] * f[:, None]
        dp = ecart(p) * g
        rms = lambda t: ((dp[..., t] ** 2).sum(-1) / g[..., t].sum(-1).clamp_min(1e-3)).sqrt()
        dx = ecart(x)
        q = {k: PLACES[k] - 2 * B for k in MESURES if k not in ("profil", "surete")}
        couples += [rms(slice(0, 8)), rms(slice(0, 3)), rms(slice(3, 6)), rms(slice(6, 9)), rms(slice(9, 13)), g[..., :8].mean(-1), *(dx[..., k] for k in range(x.shape[-1]))]
        couples += [(dx[..., q["trame"]:q["trame"] + 6] / (s[:, :, None, q["trame"]:q["trame"] + 6] + s[:, None, :, q["trame"]:q["trame"] + 6] + 0.1)).mean(-1), dx[..., q["couleur"]:q["couleur"] + 3].norm(dim=-1)]
    return torch.cat(noeuds, -1).nan_to_num(0, 0, 0), torch.stack(couples, -1).nan_to_num(0, 0, 0), vif


# ------------------------------------------------------------------------------------------------ le réseau


def quoi(config):
    return {k: config.get(k, False) for k in ("mesures", "couleur", "contenu")}


class Bloc(nn.Module):
    """Attention entre pièces, biaisée par les couples, puis mise à jour des couples : par leurs deux pièces, et par toutes les pièces tierces (deux pièces proches d'une même troisième se rapprochent)."""

    def __init__(self, d, c, tetes, oubli):
        super().__init__()
        self.tetes, self.n1, self.n2, self.nz, self.nt = tetes, nn.LayerNorm(d), nn.LayerNorm(d), nn.LayerNorm(c), nn.LayerNorm(c)
        self.qkv, self.sortie, self.biais = nn.Linear(d, 3 * d), nn.Linear(d, d), nn.Linear(c, tetes)
        self.mlp = nn.Sequential(nn.Linear(d, 2 * d), nn.GELU(), nn.Dropout(oubli), nn.Linear(2 * d, d))
        self.a, self.b, self.porte, self.tiers = nn.Linear(d, c), nn.Linear(d, c), nn.Linear(c, c), nn.Linear(c, c)
        self.mz = nn.Sequential(nn.Linear(3 * c, 2 * c), nn.GELU(), nn.Linear(2 * c, c))
        self.oubli = nn.Dropout(oubli)

    def forward(self, h, z, vif, aire):
        n, k, d = h.shape
        q, w, v = self.qkv(self.n1(h)).view(n, k, 3, self.tetes, -1).permute(2, 0, 3, 1, 4)
        zn = self.nz(z)
        m = self.biais(zn).permute(0, 3, 1, 2).masked_fill(~vif[:, None, None], -1e4)
        h = h + self.oubli(self.sortie(F.scaled_dot_product_attention(q, w, v, attn_mask=m.to(q.dtype)).transpose(1, 2).reshape(n, k, d)))
        h = h + self.oubli(self.mlp(self.n2(h)))
        x, y = self.a(h), self.b(h)
        t = torch.sigmoid(self.porte(zn)) * self.tiers(zn) * (vif[:, :, None] & vif[:, None])[..., None]
        t, w = t.permute(0, 3, 1, 2), aire.sqrt() / aire.sqrt().sum(1, keepdim=True)
        t = ((t * w[:, None, None]) @ t.transpose(2, 3)).permute(0, 2, 3, 1)  # somme sur les pièces tierces
        return h, z + self.mz(torch.cat([zn + self.nt(t), x[:, :, None] * x[:, None], (y[:, :, None] - y[:, None]).abs()], -1))


class Juge(nn.Module):
    """Sortie : la cote de la chaîne, plus une correction nulle au départ."""

    def __init__(self, avis, dn, dc, mesures=True, couleur=True, contenu=False, poids=POIDS, d=128, c=32, couches=4, tetes=4, oubli=0.1):
        super().__init__()
        self.config = dict(avis=list(avis), dn=dn, dc=dc, mesures=mesures, couleur=couleur, contenu=contenu, poids=dict(poids), d=d, c=c, couches=couches, tetes=tetes, oubli=oubli)
        for k, n in (("mn", dn), ("sn", dn), ("mc", dc), ("sc", dc)):
            self.register_buffer(k, torch.zeros(n) if k[0] == "m" else torch.ones(n))
        self.en, self.ec = nn.Sequential(nn.Linear(dn, d), nn.GELU(), nn.Linear(d, d)), nn.Sequential(nn.Linear(dc + 1, 2 * c), nn.GELU(), nn.Linear(2 * c, c))
        self.blocs = nn.ModuleList(Bloc(d, c, tetes, oubli) for _ in range(couches))
        self.fin = nn.Sequential(nn.LayerNorm(c), nn.Linear(c, c), nn.GELU(), nn.Linear(c, 1))
        nn.init.zeros_(self.fin[-1].weight), nn.init.zeros_(self.fin[-1].bias)

    def forward(self, noeuds, couples, vif, base, aire):
        h = self.en(((noeuds - self.mn) / self.sn).clamp(-5, 5))
        z = self.ec(torch.cat([((couples - self.mc) / self.sc).clamp(-5, 5), base[..., None] / 4], -1))
        a = aire / aire.sum(1, keepdim=True).clamp_min(1e-9)
        for b in self.blocs:
            h, z = b(h, z, vif, a)
        y = self.fin(z)[..., 0].float()
        return base + (y + y.transpose(1, 2)) / 2


# ------------------------------------------------------------------------------------------------ apprendre


def varier(L, avis, g):
    """Augmentations d'un lot : une finesse au hasard, des pièces voisines réunies, des vues enlevées, des pièces peu vues."""
    n, K = L["aire"].shape
    dev, r = L["aire"].device, lambda *f: torch.rand(*f, generator=g, device=L["aire"].device)
    niveau = torch.multinomial(torch.tensor([0.15, 0.35, 0.2, 0.15, 0.15, 0.0], device=dev), n, True, generator=g)
    L = reunir_pieces(L, L["niveaux"][torch.arange(n, device=dev), niveau], K)
    # chaque pièce tirée rejoint une voisine de même matière, ou rarement une voisine quelconque
    mat, i, j = L["e"][..., 1:].argmax(-1), L["aretes"][:, 0], L["aretes"][:, 1]
    vrai = L["bord"][..., 0] > 0
    pareil = vrai & (mat.gather(1, i) == mat.gather(1, j)) & (i != j)
    tire = r(n, K) < 0.6 * r(n, 1) ** 2
    note = r(n, L["aretes"].shape[2])
    ok = tire.gather(1, i) & ~tire.gather(1, j) & (pareil | vrai & (note > 0.985))
    vers = torch.arange(K, device=dev).expand(n, K).clone()
    vers.scatter_(1, torch.where(ok, i, K - 1), torch.where(ok, j, vers[:, -1:].expand_as(j)))
    L = garder_grandes(reunir_pieces(L, vers, K))
    V = L["n"].shape[2]
    if V > 1:  # une à toutes les vues
        garde = r(n, V) < 0.35 + 0.65 * r(n, 1).round()
        garde[torch.arange(n, device=dev), torch.multinomial((L["n"].sum(1) > 0).float(), 1, generator=g)[:, 0]] = True  # au moins une vraie vue
        L["n"], L["mes"], L["mes2"] = L["n"] * garde[:, None], L["mes"] * garde[:, None, :, None], L["mes2"] * garde[:, None, :, None]
        for a in avis:
            L[f"{a}|s"], L[f"{a}|c"] = L[f"{a}|s"] * garde[:, None, :, None], L[f"{a}|c"] * garde[:, None]
        vu = L["n"].sum(2) > 0
        L["aire"], L["P"], L["N"] = L["aire"] * vu, L["P"] * vu[..., None], L["N"] * vu[..., None]
    return L


def brouiller(C, avis, g, la):
    """Chaque avis a son échelle, son décalage et son bruit, tirés par scène, et s'éteint parfois. Rend les cotes et les avis présents."""
    n, K = next(iter(C.values()))[0].shape[:2]
    dev = next(iter(C.values()))[0].device
    h = lambda *f: torch.randn(*f, generator=g, device=dev)
    presents = (torch.rand(n, len(avis), generator=g, device=dev) > 0.12).float() * la
    presents = torch.where(presents.sum(1, keepdim=True) == 0, la, presents)
    r = {}
    for j, a in enumerate(avis):
        c, d, v, vu = C[a]
        e, o = torch.exp(0.25 * h(n, 1, 1)), 0.6 * h(n, 1, 1)
        b = 0.35 * h(n, K, K)
        p = presents[:, j, None, None]
        r[a] = ((c * e + o + (b + b.transpose(1, 2)) / 2) * p, d * e * p, v * e[..., 0] * p[..., 0], vu & (p > 0))
    return r, presents


def couples_bruites(c, s, force, g):
    """Les indices par couple changent d'échelle d'une scène à l'autre, comme du simulé au réel, et reçoivent un peu de bruit symétrique."""
    h = lambda *f: torch.randn(*f, generator=g, device=c.device)
    b = 0.1 * h(*c.shape)
    return c * torch.exp(0.2 * force * h(len(c), 1, 1, c.shape[-1])) + s * force * (b + b.transpose(1, 2)) / 2


def melanger_couleurs(L, g, part=0.5):
    """Dans une scène sur deux, la couleur de la base passe d'une pièce à une autre, tirée au hasard. Deux pièces d'une même matière n'ont alors pas plus souvent la même couleur que deux matières différentes. Les avis, eux, ne changent pas."""
    n, K = L["aire"].shape
    dev = L["aire"].device
    tire = torch.rand(n, generator=g, device=dev) < part
    note = torch.rand(n, K, generator=g, device=dev) + 2 * (L["aire"] <= 0)
    p, q = note.argsort(1), (L["aire"] <= 0).long().argsort(dim=1, stable=True)  # une pièce vide n'échange pas avec une vraie
    vers = torch.empty_like(p).scatter_(1, q, p)
    vers = torch.where(tire[:, None], vers, torch.arange(K, device=dev).expand(n, K))
    N, r = L["n"].sum(2).clamp_min(1), dict(L)
    k = torch.tensor(DE_LA_BASE, device=dev)
    for c in ("mes", "mes2"):  # moyenne sur toutes les vues de l'autre pièce, remise à l'échelle des cellules de celle-ci
        m = (L[c][..., k].sum(2) / N[..., None]).gather(1, vers[..., None].expand(-1, -1, len(k)))
        neuf = L[c].clone()
        neuf[..., k] = torch.where(tire[:, None, None, None], m[:, :, None] * L["n"][..., None], L[c][..., k])
        r[c] = neuf
    x = r["mes"][..., PLACES["couleur"]:].sum(2) / N[..., None]
    i, j = (L["aretes"][:, e].clamp_max(K - 1) for e in (0, 1))
    d = x.gather(1, i[..., None].expand(-1, -1, 4)) - x.gather(1, j[..., None].expand(-1, -1, 4))
    saut = torch.stack([d[..., :3].norm(dim=-1), d[..., 3].abs()], -1) * L["bord"][..., :1]
    r["bord"] = L["bord"].clone()
    r["bord"][..., 3:5] = torch.where(tire[:, None, None], saut, L["bord"][..., 3:5])
    return r


def cibles(L):
    """Même matière [B, K, K] et poids de chaque couple : produit des aires connues et pures, « même » et « autre » à parts égales dans chaque scène."""
    e = L["e"][..., 1:]
    connu, mat = e.sum(-1), e.argmax(-1)
    a = torch.where(L["aire"] > 0, e.amax(-1) ** 2 / connu.clamp_min(1e-9), 0.0)
    a = a / a.sum(1, keepdim=True).clamp_min(1e-9)
    y = mat[:, :, None] == mat[:, None]
    w = a[:, :, None] * a[:, None] * ~torch.eye(a.shape[1], dtype=torch.bool, device=a.device)
    s = lambda m: (w * m).sum((1, 2), keepdim=True)
    p, q = s(y), s(~y)
    return y, w * torch.where(y, 1 / p.clamp_min(1e-9), 1 / q.clamp_min(1e-9)) * torch.where((p > 1e-6) & (q > 1e-6), 0.5, 1.0) * torch.where(y, p > 1e-6, q > 1e-6)


def perte(M, y, w):
    return (w * F.binary_cross_entropy_with_logits(M, y.float(), reduction="none")).sum((1, 2)).mean()


def reunir(M, aire, niveaux):
    """Fusion ascendante par cote moyenne pesée par les aires, comme la chaîne. {niveau: groupe de chaque pièce}."""
    n, vif = np.asarray(aire, np.float64).copy(), np.asarray(aire) > 0
    M = np.asarray(M, np.float64)
    T, ou, r = M * n[:, None] * n, np.arange(len(n)), {}
    R = np.where(vif[:, None] & vif, M, -np.inf)
    np.fill_diagonal(R, -np.inf)
    for x in sorted(niveaux):
        while vif.sum() > 1:
            i, j = np.unravel_index(R.argmax(), R.shape)
            if R[i, j] + x <= 0:
                break
            T[i] += T[j]
            T[:, i] += T[:, j]
            n[i] += n[j]
            vif[j], ou[ou == j] = False, i
            R[j], R[:, j] = -np.inf, -np.inf
            R[i] = R[:, i] = np.where(vif, T[i] / np.maximum(n[i] * n, 1e-12), -np.inf)
            R[i, i] = -np.inf
        r[x] = ou.copy()
    return r


def ari_des_pieces(groupe, e):
    """ARI sur les nœuds de surface connus. `e` [K, matières + 1]."""
    from labo.reel.zones import ari_table

    C = np.zeros((len(groupe), e.shape[1] - 1))
    np.add.at(C, groupe, np.asarray(e, np.float64)[:, 1:])
    return ari_table(C[C.sum(1) > 0].T)


def perte_partition(M, y, w, aire, marge=1.0):
    """Ce que la fusion se trompe à réunir ou à séparer (perceptron structuré). La fusion se fait sur des cotes rendues plus difficiles de `marge`, puis seuls les couples mal rangés poussent, chacun avec le poids `w` de `cibles`."""
    s = 1 - 2 * y.float()
    dur = (M.detach() + marge * s).float().cpu().numpy()
    n, faux = aire.cpu().numpy(), torch.zeros_like(M)
    for k in range(len(M)):
        g = torch.as_tensor(reunir(dur[k], n[k], [0])[0], device=M.device)
        faux[k] = (g[:, None] == g).float() - y[k].float()
    return (w * faux * (M + marge * s)).sum((1, 2)).mean()


def ouvrir_tout(dossiers, fils=3, maximum=0):
    """Les scènes de plusieurs dossiers. `<dossier>:300` : 300 scènes au plus de celui-là, réparties sur tout le lot."""
    F_ = []
    for d in map(str, dossiers):
        d, _, n = d.partition(":")
        f = sorted(Path(d).glob("*.pt"))
        F_ += f if not n or int(n) >= len(f) else [f[i] for i in np.linspace(0, len(f) - 1, int(n)).round().astype(int)]
    F_ = F_[:maximum] if maximum else F_
    with ThreadPoolExecutor(fils) as ex:
        return list(ex.map(ouvrir, F_)), [f.stem for f in F_]


def partager(R, part=0.12):
    """Scènes de contrôle : celles dont l'objet 3D tombe dans une part tirée de son nom. Aucun objet n'est des deux côtés."""
    import hashlib

    c = np.array([int(hashlib.md5(str(r["source"]).encode()).hexdigest(), 16) % 1000 < 1000 * part for r in R])
    return np.flatnonzero(~c), np.flatnonzero(c)


@torch.no_grad()
def predire(modeles, L, avis, essais_vues=0, vues=4, graine=0):
    """Cote de la chaîne et cote jugée d'un lot, moyenne des modèles. `essais_vues` : lire aussi des tirages de `vues` vues, comme les scènes d'entraînement."""
    base, total, g = None, 0.0, np.random.default_rng(graine)
    for t in range(max(essais_vues, 1)):
        X = L
        if essais_vues:
            garde = torch.zeros(L["n"].shape[2], device=L["n"].device)
            garde[g.permutation(len(garde))[:vues]] = 1
            X = {**L, "n": L["n"] * garde, "mes": L["mes"] * garde[:, None], "mes2": L["mes2"] * garde[:, None], **{f"{a}|{k}": L[f"{a}|{k}"] * (garde[:, None] if k == "s" else garde) for a in avis for k in "sc"}}
        C = eteindre(cotes(X, avis), avis, L["la"])
        poids = modeles[0].config["poids"]
        b = chaine(C, avis, L["la"], poids)
        base = chaine(eteindre(cotes(L, avis), avis, L["la"]), avis, L["la"], poids) if base is None else base
        for m in modeles:
            x, c, vif = indices(X, C, avis, **quoi(m.config))
            with torch.autocast("cuda", torch.bfloat16, enabled=L["n"].is_cuda):
                total = total + (m(x, c, vif, b, X["aire"]) - b) / len(modeles) / max(essais_vues, 1)
    return base, base + total


def apprendre(a):
    torch.manual_seed(a.graine)
    torch.cuda.set_per_process_memory_fraction(a.memoire * 1e9 / torch.cuda.mem_get_info()[1])
    R, noms = ouvrir_tout(a.scenes, maximum=a.max)
    app, ctl = partager(R)
    print(f"{len(app)} scènes pour apprendre, {len(ctl)} de contrôle", flush=True)
    avis, poids = a.avis.split(","), POIDS | {k: float(x) for k, x in a.poids}
    L, T = empiler([R[i] for i in app], avis, "cpu"), empiler([R[i] for i in ctl], avis, "cpu")
    print("lot", tuple(L["mes"].shape), flush=True)
    g = torch.Generator("cuda").manual_seed(a.graine)
    tirage, choix = torch.Generator().manual_seed(a.graine), dict(mesures=not a.sans_mesures, couleur=not a.sans_couleur, contenu=a.contenu)
    X = [[], []]
    with torch.no_grad():
        for i in torch.randperm(len(app), generator=torch.Generator().manual_seed(0))[:256].split(8):
            X_ = garder_grandes(choisir(L, i, "cuda"))
            x, c, vif = indices(X_, eteindre(cotes(X_, avis), avis, X_["la"]), avis, **choix)
            X[0].append(x[vif]), X[1].append(c[vif[:, :, None] & vif[:, None]][::37])
    X = [torch.cat(x) for x in X]
    modele = Juge(avis, X[0].shape[1], X[1].shape[1], **choix, poids=poids, d=a.large, couches=a.couches, oubli=a.oubli).cuda()
    for k, x in zip("nc", X):
        bas, haut = x.quantile(0.02, 0) if len(x) < 1e6 else x[:900_000].quantile(0.02, 0), x[:900_000].quantile(0.98, 0)
        y = x.clamp(bas, haut)
        getattr(modele, f"m{k}").copy_(y.mean(0)), getattr(modele, f"s{k}").copy_(y.std(0).clamp_min(1e-3))
    opt = torch.optim.AdamW(modele.parameters(), lr=a.taux, weight_decay=a.retrait)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, a.taux, total_steps=a.pas, pct_start=0.1)
    moyen = Juge(**modele.config).cuda().eval()  # moyenne glissante des poids, rapide au début
    moyen.load_state_dict(modele.state_dict())
    paires = [list(m.parameters()) for m in (moyen, modele)]
    t0, suivi, meilleur = time.time(), [], (float("inf"), None)

    def controle():
        """Perte de la chaîne puis du juge sur les scènes de contrôle, telles quelles. Avec `--melange`, une seconde fois couleurs tirées au hasard : un raccourci par la couleur s'y paie."""
        s, h = [], torch.Generator("cuda").manual_seed(0)
        for i in torch.arange(len(ctl)).split(8):
            X_ = garder_grandes(choisir(T, i, "cuda"))
            y, w = cibles(X_)
            for Y in (X_, *([melanger_couleurs(X_, h, 1.0)] if a.melange else [])):
                b, M = predire([moyen], Y, avis)
                s.append([float(perte(z, y, w)) * len(i) for z in (b, M)])
        s = np.array(s).reshape(-1, 2 if a.melange else 1, 2).sum(0) / len(ctl)
        return s[:, 0].mean(), s[:, 1]

    modele.train()
    for t in range(a.pas):
        i = torch.randint(len(app), (a.lot,), generator=tirage)
        with torch.no_grad():
            X_ = varier(choisir(L, i, "cuda"), avis, g)
            X_ = melanger_couleurs(X_, g, a.melange) if a.melange else X_
            C, presents = brouiller(cotes(X_, avis), avis, g, X_["la"])
            base = chaine(C, avis, presents, poids)
            x, c, vif = indices(X_, C, avis, **choix)
            bruit = lambda y: y + modele.sn * a.bruit * (0.15 * torch.randn(y.shape, generator=g, device="cuda") + 0.2 * torch.randn(len(y), *[1] * (y.dim() - 2), y.shape[-1], generator=g, device="cuda"))
            x, c = bruit(x), couples_bruites(c, modele.sc, a.bruit, g)
            y, w = cibles(X_)
        with torch.autocast("cuda", torch.bfloat16):
            M = modele(x, c, vif, base, X_["aire"])
        p = perte(M, y, w)
        if a.partition:
            p = p + a.partition * perte_partition(M, y, w, X_["aire"])
        opt.zero_grad(set_to_none=True)
        p.backward()
        nn.utils.clip_grad_norm_(modele.parameters(), 1.0)
        opt.step(), plan.step()
        with torch.no_grad():
            torch._foreach_lerp_(*paires, max(0.002, 9 / (10 + t)))
        suivi.append(float(p.detach()) if t % 20 == 0 else None)
        if (t + 1) % a.tous_les == 0:
            b, m = controle()
            par_couleur, m = m, m.mean()
            garde = m < meilleur[0]
            if garde:  # le meilleur point se choisit sur les scènes de contrôle, jamais sur un objet réel
                meilleur = (float(m), {k: x.clone() for k, x in moyen.state_dict().items()})
            print(f"pas {t + 1}  perte {np.mean([s for s in suivi[-a.tous_les:] if s is not None]):.4f}  contrôle {m:.4f}{' *' if garde else ''} ({' et '.join(f'{x:.4f}' for x in par_couleur)}, chaîne {b:.4f})  {time.time() - t0:.0f} s", flush=True)
    moyen.load_state_dict(meilleur[1])
    pas, A, z = caler(moyen, T, avis)
    print("ARI des scènes de contrôle par niveau " + " ".join(f"{x:g}:{y:.3f}" for x, y in zip(pas, A)) + f"  meilleur niveau lissé {z:g}", flush=True)
    torch.save({"config": modele.config, "etat": {k: x.cpu() for k, x in moyen.state_dict().items()}, "graine": a.graine, "scenes": [str(x) for x in a.scenes], "controle": meilleur[0], "chaine": float(b)}, a.sortie)


@torch.no_grad()
def caler(modele, T, avis, lot=8):
    """ARI des scènes de contrôle par niveau, et le meilleur, lissé sur ses voisins. Ne change pas le juge : ce niveau ne se transmet pas aux vrais objets (E149)."""
    A = []
    for i in torch.arange(len(T["aire"])).split(lot):
        L = garder_grandes(choisir(T, i, "cuda"))
        _, M = predire([modele], L, avis)
        M, n, e = (x.float().cpu().numpy() for x in (M, L["aire"], L["e"]))
        for k in range(len(M)):
            g = reunir(M[k], n[k], PAS_ZERO)
            A.append([ari_des_pieces(g[t], e[k]) for t in PAS_ZERO])
    m = np.convolve(np.pad(np.mean(A, 0), 1, mode="edge"), [0.25, 0.5, 0.25], mode="valid")
    return PAS_ZERO, np.mean(A, 0), PAS_ZERO[int(m.argmax())]


def charger_juge(chemin, dev="cuda"):
    d = torch.load(chemin, map_location="cpu", weights_only=True)
    m = Juge(**d["config"])
    m.load_state_dict({k: x for k, x in d["etat"].items() if k != "zero"})
    return m.to(dev).eval()


# ------------------------------------------------------------------------------------------------ noter

NIVEAUX = [-2, -1.5, -1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1, 1.5, 2]
GARDES = ("moka_pot", "minotaur", "buddha")


def lire_cartes(modeles, R, avis, essais_vues=0, vues=4, dev="cuda"):
    """Par scène : (cote de la chaîne, cote jugée, aires, matières), sur toutes ses pièces rangées de la plus grande à la plus petite."""
    r = []
    for x in R:
        L = garder_grandes(choisir(empiler([x], avis, dev, matieres=max(16, x["e"].shape[1])), slice(None)), PIECES_MAX)
        b, M = predire(modeles, L, avis, essais_vues if L["n"].shape[2] > vues else 0, vues)
        y, w = cibles(L)
        r.append((*(t[0].float().cpu().numpy() for t in (b, M, L["aire"], L["e"])), [float(perte(t, y, w)) for t in (b, M)]))
    return r


def grille_de(cartes, laquelle):
    """ARI [objets, niveaux], et part de surface hors du plus grand groupe au niveau zéro."""
    A, D, G = [], [], []
    for x in cartes:
        M, n, e = x[laquelle], x[2], x[3]
        g = reunir(M, n, NIVEAUX)
        A.append([ari_des_pieces(g[t], e) for t in NIVEAUX])
        t = np.bincount(g[0], n, minlength=len(n))
        D.append(1 - t.max() / t.sum()), G.append(int((t > 0.01 * t.sum()).sum()))
    return np.array(A), np.array(D), G


def noter(a):
    modeles = [charger_juge(f) for f in a.modeles]
    avis = modeles[0].config["avis"]
    fichiers = sorted(a.reels.glob("*.pt"))
    noms = [f.stem for f in fichiers]
    R = [ouvrir(f) for f in fichiers]
    cartes = lire_cartes(modeles, R, avis, a.essais_vues)
    z, S = NIVEAUX.index(0), {}
    for nom, k in (("chaîne", 0), ("juge", 1)):
        A, D, G = S[nom] = grille_de(cartes, k)
        print(f"{nom:8s} niveaux  " + " ".join(f"{t:g}:{x:.3f}" for t, x in zip(NIVEAUX, A.mean(0))) + f"   au meilleur de chaque objet {A.max(1).mean():.3f}   perte par couple {np.mean([x[4][k] for x in cartes]):.3f}")
    base = S["chaîne"][0].mean(0).max()
    c = NIVEAUX[int(S["chaîne"][0].mean(0).argmax())]
    print(f"\n{'objet':15s} chaîne à 0  chaîne à {c:g}   juge à 0  meilleur   groupes, détaché (chaîne à 0, juge à 0)")
    for i, o in enumerate(noms):
        (Ac, Dc, Gc), (Aj, Dj, Gj) = S["chaîne"], S["juge"]
        print(f"{o:15s} {Ac[i, z]:8.3f} {Ac[i, NIVEAUX.index(c)]:12.3f} {Aj[i, z]:10.3f} {Aj[i].max():9.3f}   {Gc[i]:2d} {Dc[i]:.3f}   {Gj[i]:2d} {Dj[i]:.3f}")
    Aj = S["juge"][0]
    print(f"\nARI moyen au niveau zéro {Aj[:, z].mean():.3f}, chaîne au meilleur niveau commun {base:.3f}, écart {Aj[:, z].mean() - base:+.3f} (critère +0,03)")
    if a.json:
        a.json.write_text(json.dumps({"niveaux": NIVEAUX, "objets": noms, **{k: {"ari": v[0].tolist(), "detache": v[1].tolist(), "groupes": v[2]} for k, v in S.items()}}, ensure_ascii=False), encoding="utf-8")
    if a.scenes:
        T, _ = ouvrir_tout(a.scenes)
        T = [T[i] for i in partager(T)[1][: a.max_scenes]]
        cartes = lire_cartes(modeles, T, avis)
        for nom, k in (("chaîne", 0), ("juge", 1)):
            A, D, G = grille_de(cartes, k)
            print(f"{len(T)} scènes de contrôle, {nom:7s} " + " ".join(f"{t:g}:{x:.3f}" for t, x in zip(NIVEAUX, A.mean(0))) + f"   au meilleur {A.max(1).mean():.3f}   perte par couple {np.mean([x[4][k] for x in cartes]):.3f}")


# ------------------------------------------------------------------------------------------------ ligne de commande


def principal():
    paire = lambda x: x.split("=", 1)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="faire", required=True)
    x = s.add_parser("extraire")
    x.add_argument("lot", type=Path)
    x.add_argument("sortie", type=Path)
    x.add_argument("--regles", type=Path, required=True)
    x.add_argument("--yeux", type=paire, nargs="+", required=True)
    x.add_argument("--reseaux", type=paire, nargs="+", required=True)
    x.add_argument("--essais", type=int, default=ESSAIS)
    x.add_argument("--part", default="0/1")
    x.add_argument("--max", type=int, default=0)
    x.add_argument("--fils", type=int, default=4)
    x.set_defaults(agir=extraire)
    from labo.reel.couples import TOUS

    x = s.add_parser("yeux")
    x.add_argument("lot", type=Path)
    x.add_argument("sortie", type=Path)
    x.add_argument("--tetes", type=paire, nargs="+", required=True)
    x.add_argument("--images", type=int, default=4)
    x.add_argument("--cote", type=int, default=896)
    x.add_argument("--memoire", type=float, default=0)
    x.add_argument("--max", type=int, default=0, help="scènes au plus")
    x.set_defaults(agir=lire_yeux)
    x = s.add_parser("fine")
    x.add_argument("lot", type=Path)
    x.add_argument("sortie", type=Path)
    x.add_argument("--nom", required=True)
    x.add_argument("--tete", type=Path, required=True)
    x.add_argument("--vues", type=int, default=2, help="vues lues par scène")
    x.add_argument("--images", type=int, default=4)
    x.add_argument("--essais", type=int, default=1)
    x.add_argument("--cote", default="768-1024")
    x.add_argument("--max", type=int, default=0)
    x.add_argument("--memoire", type=float, default=3.4)
    x.add_argument("--au_plus", type=int, default=0, help="lectures au plus par appel")
    x.set_defaults(agir=lire_fine)
    x = s.add_parser("ajouter")
    x.add_argument("scenes", type=Path)
    x.add_argument("yeux", type=Path, help="`<yeux>/<lot>/<n>_<ref>.npz`")
    x.add_argument("--nom", required=True)
    x.add_argument("--lots", type=Path, nargs="+", required=True)
    x.add_argument("--refaire", action="store_true")
    x.set_defaults(agir=ajouter)
    x = s.add_parser("reels")
    x.add_argument("prepare", type=Path)
    x.add_argument("cartes", type=Path)
    x.add_argument("sortie", type=Path)
    x.add_argument("--avis", type=paire, nargs="+", required=True)
    x.add_argument("--photos", type=Path, required=True)
    x.add_argument("--objets", type=lambda t: t.split(","), default=list(TOUS))
    x.add_argument("--fils", type=int, default=2)
    x.set_defaults(agir=reels)
    x = s.add_parser("apprendre")
    x.add_argument("sortie", type=Path)
    x.add_argument("--scenes", type=Path, nargs="+", required=True)
    x.add_argument("--avis", default="t13,M1,L1")
    x.add_argument("--graine", type=int, default=1)
    x.add_argument("--pas", type=int, default=6000)
    x.add_argument("--lot", type=int, default=8)
    x.add_argument("--memoire", type=float, default=4.2, help="Go de mémoire de carte au plus")
    x.add_argument("--taux", type=float, default=1e-3)
    x.add_argument("--large", type=int, default=128)
    x.add_argument("--couches", type=int, default=4)
    x.add_argument("--oubli", type=float, default=0.1)
    x.add_argument("--retrait", type=float, default=0.05)
    x.add_argument("--bruit", type=float, default=1.0, help="bruit et décalage par scène des mesures de pièce")
    x.add_argument("--max", type=int, default=0)
    x.add_argument("--tous_les", type=int, default=500)
    x.add_argument("--partition", type=float, default=0.0, help="poids de la perte sur la partition")
    x.add_argument("--poids", type=paire, nargs="*", default=[], help="poids de la chaîne de départ, par exemple P1=0.3 tetes=0.4 zero=0.2")
    x.add_argument("--melange", type=float, default=0.0, help="part des scènes dont les couleurs de pièce sont tirées au hasard")
    x.add_argument("--sans_mesures", action="store_true", help="le témoin")
    x.add_argument("--sans_couleur", action="store_true")
    x.add_argument("--contenu", action="store_true", help="donne aussi la description moyenne de chaque tête")
    x.set_defaults(agir=apprendre)
    x = s.add_parser("noter")
    x.add_argument("modeles", type=Path, nargs="+", help="plusieurs : leurs corrections se moyennent")
    x.add_argument("--reels", type=Path, required=True)
    x.add_argument("--scenes", type=Path, nargs="*", help="note aussi les scènes simulées de contrôle")
    x.add_argument("--max_scenes", type=int, default=200)
    x.add_argument("--essais_vues", type=int, default=0, help="moyenne de tirages de quatre vues, comme à l'entraînement")
    x.add_argument("--json", type=Path)
    x.set_defaults(agir=noter)
    a = p.parse_args()
    assert "straw_hat" not in getattr(a, "objets", []), "straw_hat ne se lit pas ici"
    a.agir(a)


if __name__ == "__main__":
    principal()
