"""Partition commune à plusieurs poses d'un même objet : les mêmes matériaux, avec les mêmes numéros, dans chaque vue.

L'étiquette est décidée cellule par cellule, donc deux poses peuvent différer de quelques pour cent près des frontières.

Le réseau lit chaque pose séparément. Un point de surface vu par plusieurs poses a donc plusieurs vecteurs `z`. La
log-cote de deux points est la moyenne de celles des poses qui les voient tous les deux, et une vue de face y pèse plus
qu'une vue rasante. Deux points jamais vus ensemble se
comparent à travers les autres : ce que `b` vaut face aux points qui ressemblent à `a`, et réciproquement.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from scipy.spatial import cKDTree

from .descripteurs import depuis_cache, normer
from .entrainement import charger_reseau, empreinte
from .garde import GARDE_VERITE
from .modele import CELLULES_MIN
from .partition import APPUIS, _affinite, _appartenance, absorber, optimiser
from .reglage import CALIBRATION, ecrire, lire

APPUIS_MAX = 5000
RASANT = 0.2  # cosinus en dessous duquel une vue est rasante, soit plus de 78 degrés


def correspondances(lots):
    """`c[k][j]` : pour chaque cellule de la pose `k`, sa cellule dans la pose `j`, ou -1 si elle n'y est pas vue."""
    P = [lot.P[lot.rep].cpu().numpy() for lot in lots]
    N = [lot.Ng[lot.rep].cpu().numpy() for lot in lots]
    arbres = [cKDTree(p) for p in P]
    c = []
    for k, lot in enumerate(lots):
        ligne = []
        for j, autre in enumerate(lots):
            if j == k:
                ligne.append(np.arange(len(P[k])))
                continue
            rayon = 1.5 * max(lot.pas * lot.q, autre.pas * autre.q)
            d, i = arbres[j].query(P[k], distance_upper_bound=rayon)
            i = np.where(np.isfinite(d), i, 0)
            ligne.append(np.where(np.isfinite(d) & ((N[k] * N[j][i]).sum(1) > 0.7), i, -1))
        c.append(ligne)
    return c


def completer(S, connue):
    """Remplit les log-cotes inconnues par propagation depuis les points semblables. Rend aussi ce qui est connu."""
    for _ in range(10):
        if bool(connue.all()):
            break
        c = connue.float()
        w = S.clamp_min(0) * c
        num, den = w @ (S * c), w @ c
        num, den = num + num.T, den + den.T
        neuve = ~connue & (den > 0)
        if not bool(neuve.any()):
            break
        S = torch.where(neuve, num / den.clamp_min(1e-9), S)
        connue = connue | neuve
    return S, connue


class Scene:
    """Toutes les poses d'un objet, prêtes à être partitionnées avec différents décalages."""

    @torch.no_grad()
    def __init__(self, reseau, lots, essais=8, graine=0):
        lus = [lire(reseau, lot, reseau.regle, essais) for lot in lots]
        self.zs, self.masques = [z for z, _ in lus], [m for _, m in lus]
        self.c = correspondances(lots)
        dev = self.zs[0][0][0].device
        # Poids d'une cellule dans sa pose : carré du cosinus entre la normale et la direction de la caméra
        self.faces = [((lot.Ng[lot.rep] * normer(lot.C[0] - lot.P[lot.rep])).sum(-1).clamp_min(0.05) ** 2).float() for lot in lots]
        # Appuis répartis sur la surface : une cellule vue de face par trois poses compte trois fois moins. Une cellule que
        # toutes les poses voient en biais recevra une étiquette, mais ne peut pas fonder un matériau
        bonnes = [f.cpu().numpy() > RASANT**2 for f in self.faces]
        poids = [np.where(b, 1 / np.maximum(sum((x >= 0) & bonnes[j][x] for j, x in enumerate(ligne)), 1), 0.0)
                 for ligne, b in zip(self.c, bonnes)]
        self.n = float(sum(p.sum() for p in poids))
        tous = np.concatenate(poids)
        # Même densité d'appuis qu'à une pose, pour ne pas perdre les petits matériaux
        taille = round(APPUIS * self.n / np.mean([len(p) for p in poids]))
        taille = min(max(taille, APPUIS), APPUIS_MAX, int((tous > 0).sum()))
        tire = np.sort(np.random.default_rng(graine).choice(len(tous), taille, False, tous / tous.sum()))
        pose = np.repeat(np.arange(len(lots)), [len(p) for p in poids])[tire]
        rang = np.concatenate([np.arange(len(p)) for p in poids])[tire]
        self.appuis = np.stack([[self.c[k][j][i] for k, i in zip(pose, rang)] for j in range(len(lots))])
        S = torch.zeros(len(tire), len(tire), device=dev)
        self.vues = torch.zeros_like(S)
        for z, a, f in zip(self.zs, self.appuis, self.faces):
            v = np.flatnonzero(a >= 0)
            tv, ta = torch.as_tensor(v, device=dev), torch.as_tensor(a[v], device=dev)
            w = f[ta][:, None] * f[ta]
            S[tv[:, None], tv] += _affinite(z, ta, ta) * w
            self.vues[tv[:, None], tv] += w
        S = S / self.vues.clamp_min(1e-9)
        self.S, self.connue = completer((S + S.T) / 2, self.vues > 0)

    @torch.no_grad()
    def partitionner(self, decalage):
        """Étiquettes des cellules de chaque pose, communes à toutes, et marge entre les deux meilleurs matériaux."""
        S = torch.where(self.connue, self.S + decalage, 0.0)
        e = optimiser(S, max(3, round(CELLULES_MIN * len(S) / self.n)))
        u, dev = _appartenance(e, S.device), S.device
        sommes, comptes = [], []
        for z, a, f in zip(self.zs, self.appuis, self.faces):
            v = np.flatnonzero(a >= 0)
            ia = torch.as_tensor(a[v], device=dev)
            uv = u[torch.as_tensor(v, device=dev)] * f[ia][:, None]
            toutes = torch.arange(len(z[0][0]), device=dev)
            sommes.append(torch.cat([_affinite(z, toutes[d:d + 8192], ia) @ uv for d in range(0, len(toutes), 8192)]))
            comptes.append(uv.sum(0))
        sorties = []
        for ligne, masque in zip(self.c, self.masques):
            s, n = torch.zeros(len(ligne[0]), u.shape[1], device=dev), torch.zeros(len(ligne[0]), u.shape[1], device=dev)
            for j, i in enumerate(ligne):
                v, ici = torch.as_tensor(np.flatnonzero(i >= 0), device=dev), torch.as_tensor(i[i >= 0], device=dev)
                w = self.faces[j][ici][:, None]
                s[v] += sommes[j][ici] * w
                n[v] += comptes[j] * w
            m = torch.where(n > 0, s / n.clamp_min(1e-9), -torch.inf)
            haut = m.topk(min(2, m.shape[1]), dim=1).values
            marge = (haut[:, 0] - haut[:, -1]).clamp(max=16) if m.shape[1] > 1 else torch.full((len(m),), 16.0)
            e_k = m.argmax(1).cpu().numpy()
            sorties.append((absorber(e_k, masque), marge.cpu().numpy()))
        return sorties


POSES_SPHERES = (0, 5, 10, 15)


def caler_poses(reseau, caches, dev, grille=np.arange(0.0, 3.01, 0.25), essais=8):
    """Plus petit décalage qui laisse `rock` et chaque sphère en un seul matériau, toutes poses réunies.

    Il doit aussi séparer les deux sphères placées dans une même scène.
    """
    from donnees.evaluation import ari

    from .prediction import predire_paire

    objets = {"rock": [f"rock_d8_p{p:02d}_v8" for p in (0, 24, 40, 60)],
              **{s: [f"{s}_d4_p{p:02d}_v8" for p in POSES_SPHERES] for s in ("lambertian", "specular")}}
    scenes = {o: Scene(reseau, [depuis_cache(Path(caches) / f"{n}.npz", None, dev) for n in noms], essais)
              for o, noms in objets.items()}
    for d in grille:
        k = {o: len(np.unique(np.concatenate([e for e, _ in s.partitionner(float(d))]))) for o, s in scenes.items()}
        ok = all(v == 1 for v in k.values())
        if ok:
            avant, reseau.decalage = reseau.decalage, float(d)
            e, o = predire_paire(reseau, [Path(caches) / f"{n}.npz" for n in CALIBRATION["paire"]], dev)
            reseau.decalage = avant
            ok = e.max() == 1 and ari(e, o) >= 0.99
        print(json.dumps({"calage": "plusieurs poses", "decalage": float(d), "valide": bool(ok), "K": k}), flush=True)
        if ok:
            return float(d)
    return None


def predire_objet(reseau, objet, caches, sortie, decalage, origine, dev, essais=8):
    """Écrit la carte de chaque pose d'un objet, toutes issues de la même partition."""
    from .plan import OBJETS, cas
    from .prediction import image_entiere

    noms = [cas(objet, p)[0] for p in OBJETS[objet][2]]
    with GARDE_VERITE:
        scene = Scene(reseau, [depuis_cache(Path(caches) / f"{n}.npz", None, dev) for n in noms], essais)
        bilan = {}
        for nom, (e, marge) in zip(noms, scene.partitionner(decalage)):
            np.savez_compressed(Path(sortie) / f"{nom}__v8.npz", carte=image_entiere(Path(caches) / f"{nom}.npz", e),
                                confiance=marge.astype(np.float16), origine=json.dumps(origine))
            bilan[f"{nom}__v8"] = {"K": len(np.unique(e)), "verite_open_count": GARDE_VERITE.verite_open_count}
    print(objet, "K par pose", [b["K"] for b in bilan.values()], "| paires jamais vues ensemble", round(float((scene.vues == 0).float().mean()), 3), flush=True)
    return bilan


if __name__ == "__main__":
    from .plan import OBJETS, REALISTES

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("poids", type=Path)
    p.add_argument("--caches", type=Path, default=Path("runs/caches"))
    p.add_argument("--caler", action="store_true", help="cale le décalage à plusieurs poses et l'écrit avec les poids")
    p.add_argument("--sortie", type=Path, help="dossier où écrire les cartes des objets à plusieurs poses")
    p.add_argument("--objets", nargs="+", default=[o for o, v in OBJETS.items() if len(v[2]) > 1 and o not in REALISTES])
    a = p.parse_args()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    reseau = charger_reseau(a.poids, dev)
    if a.caler:
        d = caler_poses(reseau, a.caches, dev)
        print("décalage à plusieurs poses", d)
        if d is None:
            raise SystemExit("aucun décalage ne convient : rien n'est écrit, aucune carte n'est prédite")
        ecrire(a.poids, decalage_poses=d)
    if a.sortie:
        d = torch.load(a.poids, map_location="cpu", weights_only=False).get("decalage_poses")
        if d is None:
            raise SystemExit("poids sans décalage à plusieurs poses : lancer d'abord --caler")
        a.sortie.mkdir(parents=True, exist_ok=True)
        origine = {"poids": empreinte(a.poids), "regle": reseau.regle,
                   "decalage_poses": d, "essais": 8}
        bilan = {}
        for o in a.objets:
            bilan.update(predire_objet(reseau, o, a.caches, a.sortie, d, origine, dev))
        (a.sortie / f"bilan_poses_{len(bilan)}.json").write_text(json.dumps(bilan, indent=1))
