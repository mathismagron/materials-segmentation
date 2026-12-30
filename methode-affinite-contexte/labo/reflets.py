"""E134 : réunir deux groupes qui brillent de la même façon, quelle que soit leur couleur.

    python -m labo.reflets <cartes>:<essai@niveau> <sortie> [--objets ...] [--rasters <dossier de labo.refs>]

Un décor coupe parfois une matière brillante en deux (l'assiette, la théière, le cuir d'un sac). Point par point, le reflet est trop peu vu pour trancher. Un groupe entier a des milliers de cellules sur toutes les vues :
son profil de reflet, c'est-à-dire la force du reflet selon l'angle au miroir une fois la couleur diffuse retirée (`affinite_contexte.descripteurs`), se mesure bien. Deux groupes nettement brillants, au même profil et à la même
teinte de reflet, sont la même matière (P1). Deux groupes mats ne sont jamais réunis ici : leur reflet ne dit rien. Aucune vérité n'est lue.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from affinite_contexte.descripteurs import N_TEXTURE, TRANCHES

B = len(TRANCHES)
PROFIL = 2 + 2 * B + N_TEXTURE + B        # force du reflet par tranche d'angle, échelle logarithmique, toutes les vues
COUVERTURE = PROFIL + B
TEINTE = COUVERTURE + 3 * B               # trois canaux, puis leur sûreté
INCLINAISON = 110
PRES_DU_MIROIR, PIC = 8, 6                # tranches comparées (0 à 25 degrés), tranches où se lit la force du reflet
BRILLANT, ECART, ECART_TEINTE = 1.5, 0.25, 0.25
CELLULES_MIN, VUES_MIN = 150, 3


def lire_vue(x, e):
    """Pour chaque groupe d'une vue : son profil de reflet [PRES_DU_MIROIR] et sa teinte [4]. `x` : canaux du raster, `e` : groupe de chaque cellule."""
    r = {}
    for k in np.unique(e):
        m = e == k
        if m.sum() < CELLULES_MIN:
            continue
        w = np.expm1(x[COUVERTURE:COUVERTURE + PRES_DU_MIROIR][:, m])
        w = w * (w > 0.3)
        s = w.sum(1)
        p = np.where(s > 30, (x[PROFIL:PROFIL + PRES_DU_MIROIR][:, m] * w).sum(1) / np.maximum(s, 1e-6), np.nan)
        r[int(k)] = np.r_[p, x[TEINTE:TEINTE + 4][:, m].mean(1)]
    return r


def resumer(vues):
    """Médiane sur les vues, par groupe vu assez souvent."""
    G = {}
    for r in vues:
        for k, v in r.items():
            G.setdefault(k, []).append(v)
    with np.errstate(all="ignore"):
        return {k: np.nanmedian(np.array(v), 0) for k, v in G.items() if len(v) >= VUES_MIN}


def pareils(a, b):
    """Deux groupes nettement brillants, au même profil et à la même teinte de reflet."""
    rms = lambda u: float(np.sqrt(np.mean(u[np.isfinite(u)] ** 2))) if np.isfinite(u).sum() >= 2 else np.inf
    pic = lambda v: np.nanmax(v[:PIC]) if np.isfinite(v[:PIC]).any() else 0.0
    d, t = rms((a - b)[:PRES_DU_MIROIR]), rms((a - b)[PRES_DU_MIROIR:])
    return min(pic(a), pic(b)) >= BRILLANT and d <= ECART and t <= ECART_TEINTE, d


def reunions(M):
    """{groupe: groupe qui le remplace}. Les couples les plus proches d'abord. Un ensemble ne grandit que si tous ses groupes se ressemblent deux à deux : pas de chaîne."""
    ens = {k: {k} for k in M}
    couples = sorted((d, a, b) for a in M for b in M if a < b for ok, d in [pareils(M[a], M[b])] if ok)
    for _, a, b in couples:
        if ens[a] is not ens[b] and all(pareils(M[i], M[j])[0] for i in ens[a] for j in ens[b]):
            u = ens[a] | ens[b]
            for i in u:
                ens[i] = u
    return {k: min(u) for k, u in ens.items()}


def appliquer(vers, e, K):
    t = np.arange(K)
    for a, b in vers.items():
        t[a] = b
    return np.unique(t, return_inverse=True)[1][e]


def un_objet(tache):
    from labo.reel.avis import noter

    objet, source, sortie, rasters, notee = tache
    fichiers = sorted((source / objet / "3d").glob(f"{objet}_*_v8.npz"))
    R = [dict(np.load(f)) for f in fichiers]
    M = resumer(lire_vue(torch.load(rasters / f"{f.stem}__0.pt", weights_only=False)["x"].float().numpy(), r["e"].astype(int)) for f, r in zip(fichiers, R))
    vers = reunions(M)
    s = dict(np.load(source / objet / "3d" / f"{objet}_surface.npz"))
    K = max(int(r["e"].max()) for r in (*R, {"e": s["matiere"]})) + 1
    but = sortie / objet / "3d"
    but.mkdir(parents=True, exist_ok=True)
    for f, r in zip(fichiers, R):
        r["e"] = appliquer(vers, r["e"].astype(int), K).astype(np.uint8)
        r["tous"] = r["e"][None]
        np.savez_compressed(but / f.name, **r)
    s["matiere"] = appliquer(vers, s["matiere"].astype(int), K).astype(np.uint8)
    np.savez_compressed(but / f"{objet}_surface.npz", **s)
    faites = sorted((a, b) for a, b in vers.items() if a != b)
    if not notee:
        return objet, faites, float("nan"), float("nan")
    if objet in ("sneakers", "plate"):
        from labo.reel import zones

        n = zones.noter(objet, but, "reglage" if objet == "sneakers" else "tout")["principale"]
        note = (n["ari"] if objet == "sneakers" else 1 - n["detachee"], n["groupes"])
    else:
        note = noter(objet, but.parent)
    (but.parent / "note.txt").write_text(f"{note[0]} {note[1]}")
    return objet, faites, float((source / objet / "note.txt").read_text().split()[0]), float(note[0])


def principal():
    from labo.reel.avis import DEV2, S

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("carte")
    p.add_argument("sortie")
    p.add_argument("--objets", default="moka_pot,minotaur,buddha,Shoe,Moulage,sneakers,plate,dev2")
    p.add_argument("--rasters", type=Path, default=S / "e102/refs")
    p.add_argument("--sans_note", action="store_true")
    p.add_argument("--fils", type=int, default=5)
    a = p.parse_args()
    d, _, e = a.carte.partition(":")
    objets = [o for x in a.objets.split(",") for o in (DEV2 if x == "dev2" else (x,))]
    with ProcessPoolExecutor(a.fils) as ex:
        for o, faites, avant, apres in ex.map(un_objet, [(o, S / "cartes" / d / e, S / "cartes" / a.sortie / e, a.rasters, not a.sans_note) for o in objets]):
            print(f"{o:14s} {avant:.3f} -> {apres:.3f}  réunis {json.dumps(faites)}", flush=True)


if __name__ == "__main__":
    principal()
