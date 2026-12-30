"""E161 : l'envers d'une paroi. Quand le scan d'un objet creux n'a pas d'intérieur, un rayon qui entre par l'ouverture touche le dos de la face extérieure.

    python -m labo.envers mesurer <rasters> <sortie> --objets a,b [--fils 4]
    python -m labo.envers nettoyer <rasters> <sortie de mesurer> <rasters propres> --objets a,b

`affinite_contexte.extraction` garde ce point et retourne sa normale vers la caméra. La semelle intérieure de `sneakers` se retrouvait donc posée sur la coque extérieure : 14 % des points de l'objet.
La chaîne de la preuve compare les normales et n'en souffre presque pas. La chaîne à trame range les nœuds par cube, sans normale : des pièces de coque contenaient de la semelle, et leur cote en sortait fausse
(trouvé par une critique du 2026-12-30).

Écrit `<sortie>/<cas>__0.npy` : vrai pour chaque cellule du raster vue par le dos d'une face. Aucune vérité lue. `cellules_a_l_envers` le relit.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

DOSSIER = Path.home() / "s/envers"


def scene_de(objet):
    from affinite_contexte.lecture import charger_scene
    from labo.reel.avis import DEV2, MESURES
    from labo.reel.noter_mesure import ObjetRendu
    from labo.visuel import BANC, DEV3, OPENILLUM

    if objet in MESURES:
        return ObjetRendu(Path.home() / "donnees/bonn2012" / objet)
    if objet in (*DEV2, *DEV3):
        return charger_scene("dev2-affinite" if objet in DEV2 else "dev3-affinite", objet, "d8")
    if objet in OPENILLUM:
        return charger_scene("openillum_libre", objet, "d8")
    if objet in BANC:
        return charger_scene("synthetic", objet, "d4")
    t = json.loads((Path(__file__).parent / "reel/poses.json").read_text(encoding="utf-8"))["objets"][objet]
    return charger_scene(t["jeu"], objet, t["tier"])


def de_dos(scene, ref, P, touche):
    """Vrai pour les points `P` que la caméra `ref` voit par le dos d'une face."""
    d = P[touche].astype(np.float64) - scene.C[ref]
    d /= np.linalg.norm(d, axis=1, keepdims=True)
    face, _ = scene.rayons.premier(np.broadcast_to(scene.C[ref], d.shape), d)
    dos = np.zeros(len(P), bool)
    dos[np.flatnonzero(touche)] = (face >= 0) & ((scene.rayons.normales(np.maximum(face, 0)) * d).sum(1) > 0)
    return dos


def un(tache):
    from labo.sim2.stockage import lire_lecture

    objet, rasters, sortie = tache
    torch.set_num_threads(1)
    scene, R = scene_de(objet), []
    for f in sorted(rasters.glob(f"{objet}_*__0.pt")):
        d = lire_lecture(f)
        dos = de_dos(scene, int(d["ref"]), d["P"].float().numpy(), np.linalg.norm(d["N"].float().numpy(), axis=1) > 0.5)
        np.save(sortie / f"{f.stem}.npy", dos)
        R.append((dos.mean(), len(dos)))
    return objet, np.array(R)


def cellules_a_l_envers(cas, n, dossier=None):
    """Le masque d'une vue, ou rien si personne ne l'a mesuré."""
    f = Path(dossier or DOSSIER) / f"{cas}__0.npy"
    if not f.exists():
        return np.zeros(n, bool)
    dos = np.load(f)
    assert len(dos) == n, f"{cas} : l'envers a été mesuré sur un autre raster"
    return dos


def conflit(P, N, dos, pas):
    """Les cellules vues de dos dont l'endroit est aussi vu de face, d'une même pose ou d'une autre. Un maillage dont une paroi est seulement orientée à l'envers n'en a pas : tout le monde la voit du même côté.

    `P`, `N`, `dos` : listes par vue. `pas` : distance où deux cellules sont au même endroit, en mm."""
    from scipy.spatial import cKDTree

    face_P, face_N = np.concatenate([p[~d] for p, d in zip(P, dos)]), np.concatenate([n[~d] for n, d in zip(N, dos)])
    bon = np.linalg.norm(face_N, axis=1) > 0.5
    face_P, face_N = face_P[bon], face_N[bon]
    arbre, sortie = cKDTree(face_P), []
    for p, n, d in zip(P, N, dos):
        r, i = np.zeros(len(p), bool), np.flatnonzero(d)
        if len(i) and len(face_P):
            loin, j = arbre.query(p[i], k=8, distance_upper_bound=pas)
            oppose = np.where(np.isfinite(loin), (face_N[np.minimum(j, len(face_P) - 1)] * n[i][:, None]).sum(-1), 1.0)
            r[i] = oppose.min(1) < -0.3
        sortie.append(r)
    return sortie


def nettoyer_un(tache):
    objet, rasters, envers, sortie, pas = tache
    F = sorted(rasters.glob(f"{objet}_*__0.pt"))
    D = [torch.load(f, weights_only=False) for f in F]
    P, N = ([d[k].float().numpy() for d in D] for k in ("P", "N"))
    mauvais = conflit(P, N, [np.load(envers / f"{f.stem}.npy") for f in F], pas)
    # une cellule retournée dont l'endroit n'est jamais vu de face reste, sauf si ses voisines de l'image partent : tout l'intérieur vu par une ouverture part ensemble
    n = 0
    for f, d, m in zip(F, D, mauvais):
        but = sortie / f.name
        but.unlink(missing_ok=True)
        dos = np.load(envers / f"{f.stem}.npy")
        m = dos if m.sum() > 0.3 * max(dos.sum(), 1) else m
        if not m.any():
            but.symlink_to(f.resolve())
            continue
        for k in ("P", "N"):  # le code les traite déjà : une cellule hors du maillage prend la pièce la plus proche dans l'image
            d[k] = d[k].clone()
            d[k][torch.as_tensor(m)] = 0
        torch.save(d, but)
        n += int(m.sum())
    return objet, n, sum(len(p) for p in P)


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=("mesurer", "nettoyer"))
    p.add_argument("dossiers", type=Path, nargs="+")
    p.add_argument("--objets", type=lambda t: t.split(","), required=True)
    p.add_argument("--fils", type=int, default=4)
    p.add_argument("--pas", type=float, default=1.5, help="mm entre deux cellules au même endroit")
    a = p.parse_args()
    assert "straw_hat" not in a.objets, "straw_hat ne se relit pas"
    a.dossiers[-1].mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.fils) as ex:
        if a.action == "mesurer":
            for o, r in ex.map(un, [(o, *a.dossiers) for o in a.objets]):
                print(f"{o:18s} dos de face : {(r[:, 0] * r[:, 1]).sum() / r[:, 1].sum():6.2%} des cellules, pire vue {r[:, 0].max():6.2%}", flush=True)
        else:
            for o, n, total in ex.map(nettoyer_un, [(o, *a.dossiers, a.pas) for o in a.objets]):
                print(f"{o:18s} {n} cellules retirées du maillage, {n / total:.2%}", flush=True)


if __name__ == "__main__":
    principal()
