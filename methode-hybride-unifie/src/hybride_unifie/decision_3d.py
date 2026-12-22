"""Une seule décision par objet, prise sur la surface à partir des cartes de plusieurs poses (E015).

Chaque pose donne un vote par paire de points de surface qu'elle voit ensemble, pour s'ils ont la même étiquette dans
sa carte, contre sinon. Le partage retenu maximise la somme des votes. Il se reprojette ensuite dans chaque vue.
Aucune vérité n'est lue ici, la notation reste dans `banc_poses noter`.
Dans les sorties, `gnn` et `physique` portent la carte de la pose seule, `fusion` la décision avant l'affinage des bords.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree

from hybride_unifie.banc_poses import _jeu_tier
from hybride_unifie.garde import GARDE_VERITE, verifier_scene_autorisee

MAX_ATOMES = 1500


def coordonnees(points: np.ndarray, normales: np.ndarray, pas: float) -> np.ndarray:
    """Position en unités de `pas` et normale, pour ne pas confondre les deux faces d'une paroi mince."""
    return np.concatenate([points / pas, 1.5 * normales], axis=1)


def points_de_surface(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Centres espacés d'environ une unité et centre le plus proche de chaque point."""
    _, premier = np.unique(np.round(x).astype(np.int64), axis=0, return_index=True)
    centres = x[premier]
    _, proche = cKDTree(centres).query(x, workers=-1)
    utiles, proche = np.unique(proche, return_inverse=True)
    return centres[utiles], proche.astype(np.int64)


def etiquettes_par_pose(surfel: np.ndarray, pose: np.ndarray, label: np.ndarray, n: int, n_poses: int) -> np.ndarray:
    """Étiquette majoritaire de chaque point de surface dans chaque pose, -1 s'il n'y est pas vu."""
    sortie = np.full((n, n_poses), -1, dtype=np.int32)
    for p in range(n_poses):
        m = pose == p
        if not m.any():
            continue
        k = int(label[m].max()) + 1
        compte = np.bincount(surfel[m] * k + label[m], minlength=n * k).reshape(n, k)
        vu = compte.sum(axis=1) > 0
        sortie[vu, p] = compte[vu].argmax(axis=1)
    return sortie


def votes(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Votes pour moins votes contre, entre les lignes de `a` et celles de `b`."""
    w = np.zeros((len(a), len(b)), dtype=np.float32)
    for p in range(a.shape[1]):
        vus = (a[:, p, None] >= 0) & (b[None, :, p] >= 0)
        w += np.where(vus, np.where(a[:, p, None] == b[None, :, p], 1.0, -1.0), 0.0)
    return w


def regrouper(w: np.ndarray, aire: np.ndarray, n_passes: int = 20) -> np.ndarray:
    """Regroupement par corrélation. Fusions gloutonnes par gain moyen, puis déplacements un à un."""
    n = len(aire)
    s = w * aire[:, None] * aire[None, :]
    np.fill_diagonal(s, 0.0)
    g = s.astype(np.float64).copy()
    taille = aire.astype(np.float64).copy()
    lab = np.arange(n)
    np.fill_diagonal(g, -np.inf)
    for _ in range(n - 1):
        moyen = g / (taille[:, None] * taille[None, :])
        i, j = divmod(int(moyen.argmax()), n)
        if not moyen[i, j] > 0:
            break
        i, j = min(i, j), max(i, j)
        g[i] += g[j]
        g[:, i] += g[:, j]
        g[i, i] = -np.inf
        g[j] = -np.inf
        g[:, j] = -np.inf
        taille[i] += taille[j]
        lab[lab == j] = i
    _, lab = np.unique(lab, return_inverse=True)
    for _ in range(n_passes):
        change = 0
        k = lab.max() + 1
        gain = s @ np.eye(k)[lab]
        for a in np.argsort(-aire):
            c = int(gain[a].argmax())
            if c != lab[a] and gain[a, c] > gain[a, lab[a]] + 1e-6:
                gain[:, lab[a]] -= s[:, a]
                gain[:, c] += s[:, a]
                lab[a] = c
                change += 1
        _, lab = np.unique(lab, return_inverse=True)
        if not change:
            break
    return lab


def retirer_groupes_sans_appui(lab: np.ndarray, e: np.ndarray) -> np.ndarray:
    """Un groupe doit être distinct de chaque autre pour la majorité des poses, et de tous à la fois pour deux poses.

    Sans cela, une zone étiquetée A par une pose et B par l'autre forme un troisième groupe que personne n'a vu.
    Une seule pose suffit pour un groupe qu'une seule pose voit.
    """
    lab = lab.copy()
    while True:
        ids, n = np.unique(lab, return_counts=True)
        if len(ids) < 2:
            return lab
        dominante = np.full((len(ids), e.shape[1]), -1)
        for i, c in enumerate(ids):
            for p in range(e.shape[1]):
                v = e[lab == c, p]
                v = v[v >= 0]
                if len(v):
                    dominante[i, p] = np.bincount(v).argmax()
        for i in np.argsort(n):
            vus = (dominante[i] >= 0) & (dominante >= 0)
            vus[i] = False
            nv = vus.sum(axis=1)
            separe = np.where(nv > 0, ((dominante != dominante[i]) & vus).sum(axis=1) / np.maximum(nv, 1), 1.0)
            separe[i] = np.inf
            j = int(np.lexsort((-n, separe))[0])
            autres = np.delete(dominante, i, axis=0)
            vu = dominante[i] >= 0
            seul = int((vu & (autres != dominante[i]).all(axis=0)).sum())
            if separe[j] <= 0.5 or seul < min(2, int(vu.sum())):
                lab[lab == ids[i]] = ids[j]
                break
        else:
            return np.unique(lab, return_inverse=True)[1]


def decider(e: np.ndarray) -> np.ndarray:
    """Un groupe par point de surface à partir de ses étiquettes `[n, poses]`."""
    atomes, inverse, aire = np.unique(e, axis=0, return_inverse=True, return_counts=True)
    inverse = inverse.reshape(-1)
    gros = np.argsort(-aire)[:MAX_ATOMES]
    lab = np.zeros(len(atomes), dtype=np.int64)
    lab[gros] = regrouper(votes(atomes[gros], atomes[gros]), aire[gros].astype(np.float64))
    reste = np.setdiff1d(np.arange(len(atomes)), gros)
    if len(reste):
        pour = votes(atomes[reste], atomes[gros]) * aire[gros]
        lab[reste] = (pour @ np.eye(lab[gros].max() + 1)[lab[gros]]).argmax(axis=1)
    return retirer_groupes_sans_appui(lab[inverse], e)


def affiner_bords(x: list[np.ndarray], label: list[np.ndarray], groupe: list[np.ndarray], centres: np.ndarray,
                  lab: np.ndarray) -> list[np.ndarray]:
    """Vote des poses à la résolution du pixel, seulement près d'une frontière de l'objet.

    `x` donne les points de chaque pose dans l'espace de `points_de_surface`, où la distance 1 vaut un point de surface.
    Une pose ne vote entre deux groupes que si sa propre carte les sépare. Une égalité garde le groupe du point.
    """
    k = int(lab.max()) + 1
    if k < 2:
        return groupe
    traduit, connus = [], []
    for c, g in zip(label, groupe):
        compte = np.bincount(c.astype(np.int64) * k + g, minlength=(int(c.max()) + 1) * k).reshape(-1, k)
        vers = compte.argmax(axis=1)
        traduit.append(vers[c])
        connus.append(np.isin(np.arange(k), vers[compte.sum(axis=1) > 0]))
    arbres = [cKDTree(v) for v in x]
    par_groupe = [cKDTree(centres[lab == g]) for g in range(k)]
    sortie = []
    for xi, gi in zip(x, groupe):
        d = np.stack([t.query(xi, distance_upper_bound=2.0, workers=-1)[0] for t in par_groupe], axis=1)
        d[np.arange(len(gi)), gi] = np.inf
        autre = d.argmin(axis=1)
        bord = np.flatnonzero(np.isfinite(d.min(axis=1)))
        g, h = gi[bord], autre[bord]
        solde = np.zeros(len(bord), dtype=np.int64)
        for t, arbre, su in zip(traduit, arbres, connus):
            dist, j = arbre.query(xi[bord], distance_upper_bound=0.7, workers=-1)
            ok = np.isfinite(dist) & su[g] & su[h]
            v = t[np.where(ok, j, 0)]
            solde += np.where(ok, (v == h).astype(np.int64) - (v == g), 0)
        fin = gi.copy()
        fin[bord[solde > 0]] = h[solde > 0]
        sortie.append(fin)
    return sortie


def _pixels(jeu: str, objet: str, tier: str, poses: list[int]) -> dict[int, dict]:
    from hybride_unifie.gnn.geometrie import charger_scene, lancer_pixels_pose

    with GARDE_VERITE:
        scene = charger_scene(objet, tier=tier, jeu=jeu)
        return {p: lancer_pixels_pose(scene, pose=p) for p in poses}


def _en_image(valeurs: np.ndarray, pix: dict, masque: np.ndarray) -> np.ndarray:
    """Carte 2D, les pixels du masque sans point de surface prennent la valeur du plus proche."""
    image = np.full(masque.shape, -1, dtype=np.int32)
    image[pix["hit_y"], pix["hit_x"]] = valeurs
    trous = masque & (image < 0)
    if trous.any():
        iy, ix = distance_transform_edt(image < 0, return_distances=False, return_indices=True)
        image[trous] = image[iy[trous], ix[trous]]
    return image


def reunir(entree: Path, objet: str, etage: str = "carte", poses: list[int] | None = None) -> tuple[dict, dict]:
    """Cartes reprojetées par pose et diagnostic, à partir des prédictions de `banc_poses predire`."""
    verifier_scene_autorisee(objet)
    fichiers = {int(f.stem.split("__p")[1]): f for f in entree.glob(f"{objet}__p*.npz")}
    poses = sorted(fichiers) if poses is None else [p for p in poses if p in fichiers]
    cartes, sources = {}, None
    for p in poses:
        with np.load(fichiers[p]) as z:
            cartes[p] = z[etage].astype(np.int32)
            sources = [str(x) for x in z["source"]] if "source" in z else list(_jeu_tier(objet))
    jeu, tier = sources
    pix = _pixels(jeu, objet, tier, poses)
    pas = 1.4 if tier == "d8" else 2.0
    label = [cartes[p][pix[p]["hit_y"], pix[p]["hit_x"]] for p in poses]
    numero = np.concatenate([np.full(len(v), i) for i, v in enumerate(label)])
    x = [coordonnees(pix[p]["points"], pix[p]["normales"], pas) for p in poses]
    centres, surfel = points_de_surface(np.concatenate(x))
    e = etiquettes_par_pose(surfel, numero, np.concatenate(label), len(centres), len(poses))
    lab = decider(e)
    groupe = [lab[surfel[numero == i]] for i in range(len(poses))]
    fins = affiner_bords(x, label, groupe, centres, lab)
    sortie = {}
    for i, p in enumerate(poses):
        masque = pix[p]["masque"].astype(bool)
        brut, fin = (_en_image(v[i], pix[p], masque) for v in (groupe, fins))
        sortie[p] = {"carte": fin, "fusion": brut, "gnn": cartes[p], "physique": cartes[p], "masque": masque,
                     "source": np.array(sources)}
    vu = (e >= 0).sum(axis=1)
    return sortie, {"objet": objet, "poses": poses, "points": len(centres), "k": int(lab.max() + 1),
                    "k_par_pose": [int(np.unique(c[c >= 0]).size) for c in cartes.values()],
                    "vues_par_point": round(float(vu.mean()), 2)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--entree", type=Path, required=True, help="Dossier de `banc_poses predire`")
    p.add_argument("--sortie", type=Path, required=True, help="Se note ensuite avec `banc_poses noter`")
    p.add_argument("--etage", choices=("carte", "fusion", "gnn", "physique"), default="carte")
    p.add_argument("--scenes", nargs="+")
    args = p.parse_args()
    args.sortie.mkdir(parents=True, exist_ok=True)
    comptes: dict[str, int] = {}
    for f in args.entree.glob("*__p*.npz"):
        objet = f.stem.split("__p")[0]
        comptes[objet] = comptes.get(objet, 0) + 1
    # Avec deux poses, un désaccord n'a pas de majorité.
    scenes = args.scenes or sorted(o for o, n in comptes.items() if n > 2 and not o.startswith("sphere_"))
    diagnostics = []
    for objet in scenes:
        cartes, d = reunir(args.entree, objet, args.etage)
        for pose, c in cartes.items():
            np.savez_compressed(args.sortie / f"{objet}__p{pose}.npz", **c)
        diagnostics.append(d)
        print(json.dumps(d, ensure_ascii=False), flush=True)
    if GARDE_VERITE.verite_open_count:
        raise RuntimeError("Lecture de vérité pendant la décision")
    (args.sortie / "diagnostic.json").write_text(json.dumps(diagnostics, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
