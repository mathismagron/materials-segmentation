"""E056. Partitionner un nuage de points par modes de la signature E055. Aucun K en entrée."""
import argparse
import colorsys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
import torch

from matseg.apprendre import charger
from matseg.materiaux_continus import profil


def unitaire(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-8)


def modes(z, seuil=.72, *, fraction=.015):
    """Modes denses sur la sphère, puis fusion des centres trop proches."""
    # Sous-échantillon uniquement pour chercher les modes. Les votes utilisent tous les points.
    if len(z) > 4000:
        z = z[np.random.default_rng(56).choice(len(z), 4000, replace=False)]
    proches = z @ z.T >= .90
    ordre = np.argsort(-proches.sum(1), kind="stable")
    minimum = max(4, int(np.ceil(fraction*len(z))))
    centres = []
    pris = np.zeros(len(z), bool)
    for i in ordre:
        if pris[i]:
            continue
        voisins = proches[i] & ~pris
        if voisins.sum() < minimum:
            continue
        centre = unitaire(z[voisins].mean(0))
        pris |= (z @ centre) >= seuil
        pris[i] = True
        if all(c @ centre < seuil for c in centres):
            centres.append(centre)
    if not centres:
        return unitaire(z.mean(0, keepdims=True))
    c = np.stack(centres)
    for _ in range(4):
        groupe = (z @ c.T).argmax(1)
        c = np.stack([unitaire(z[groupe == i].mean(0)) for i in np.unique(groupe)])
        if len(c) == 1:
            break
        a, b = np.unravel_index(np.argmax(c @ c.T - 2*np.eye(len(c))), (len(c), len(c)))
        if c[a] @ c[b] >= seuil:
            c = np.delete(c, b, axis=0)
    return c


def appuis(nb):
    """Masques des points mesurés, exposés et retenus pour le vote."""
    vu = nb.sum(1) > 0
    expose = (nb[:, :3].sum(1) >= 1) | (nb[:, :5].sum(1) >= 4)
    return vu, expose, expose if expose.sum() >= 5 else vu


def voisinage(points, normales, z, appui):
    """Lissage spatial d'E056, indépendant des centres."""
    xyz, n, s = points[appui], normales[appui], z[appui]
    d, j = cKDTree(xyz).query(points, k=list(range(1, min(len(xyz), 12)+1)))
    cos = (normales[:, None]*n[j]).sum(-1).clip(0, 1)
    w = (.1+.9*cos**2) / (1 + (d / np.maximum(d[:, -1:], 1e-6)*3)**2)
    w /= w.sum(1, keepdims=True)
    contexte = unitaire(np.einsum("nk,nkd->nd", w, s[j]))
    return contexte, unitaire(.55*contexte[appui] + .45*s)


def votes(z, vu, appui, contexte, proposition, c):
    """Scores de chaque point pour des centres donnés. Aucun réajustement."""
    scores = contexte @ c.T
    scores[appui] = proposition @ c.T
    faible = vu & ~appui
    scores[faible] = .8*scores[faible] + .2*(z[faible] @ c.T)
    return scores


def partition(points, normales, z, nb, seuil=.72, *, candidats=None):
    """Appui local pour les modes, interpolation par les points exposés pour le reste."""
    if not len(points):
        raise ValueError("Surface vide")
    vu, expose, appui = appuis(nb)
    if not appui.any():
        return np.zeros(len(points), int), np.zeros(len(points)), expose
    contexte, proposition = voisinage(points, normales, z, appui)
    # E059 ne filtre que la recherche des centres. Tous les appuis continuent de voter.
    recherche = proposition
    if candidats is not None:
        selection = np.asarray(candidats, dtype=bool)[appui]
        if selection.sum() >= 5:
            recherche = proposition[selection]
    c = modes(recherche, seuil)
    scores = votes(z, vu, appui, contexte, proposition, c)
    labels = scores.argmax(1)
    marge = scores.max(1)
    if len(c) > 1:
        marge -= np.partition(scores, -2, axis=1)[:, -2]
    return np.unique(labels, return_inverse=True)[1].ravel(), marge, expose


def lots_mesures(table, ids, poses=None, *, avec_poses=False):
    """Observations par lots de points, avec les mêmes masques pour E056 et E059."""
    from matseg.echelle import ECHELLE_RVB

    debut = table["debut"]
    for a in range(0, len(ids), 128):
        i = ids[a:a+128]
        offsets = np.arange(max(1, int((debut[i+1]-debut[i]).max())))
        rangs = debut[i, None] + offsets
        existe = rangs < debut[i+1, None]
        rangs[~existe] = 0

        def lire(cle):
            return torch.from_numpy(np.asarray(table[cle][rangs], np.float32))

        if poses is not None:
            existe &= np.isin(table["obs_pose"][rangs], poses)
        ok = torch.from_numpy(existe[..., None] & (table["drapeaux"][rangs] == 0))
        m = lire("rvb_E")*torch.tensor(ECHELLE_RVB, dtype=torch.float32)
        nl = (lire("l")*torch.as_tensor(table["normales"][i], dtype=torch.float32)[:, None, None]).sum(-1)
        nh = lire("nh")
        nv = 2*nh*torch.deg2rad(lire("angle_lh")).cos()-nl
        lot = m, nl, nv, nh, ok
        yield (*lot, table["obs_pose"][rangs]) if avec_poses else lot


def depuis_table(table, reseau, n_points=6000, poses=None):
    """Entrées requises pour une nouvelle table, en unités de la méthode. Aucun label."""
    taille = len(table["debut"])-1
    ids = np.sort(np.random.default_rng(0).choice(taille, min(n_points, taille), replace=False))
    xyz, n = table["points"][ids], table["normales"][ids]
    sorties, comptes = [], []
    for lot in lots_mesures(table, ids, poses):
        x, nb = profil(*lot)
        sorties.append(reseau(x).detach().numpy())
        comptes.append(nb.numpy())
    return ids, xyz, n, np.concatenate(sorties), np.concatenate(comptes)


def controle_pics(table, ids, xyz):
    """E056b. Reprendre le test de pics de E037 sur le même tirage et toutes les poses."""
    from matseg.diffus import charger as tirer
    from matseg.echelle import ECHELLE_RVB
    from matseg.pics_angles import segmenter

    d = tirer(table, len(ids))
    vus = np.isin(ids, d["obs_point"])
    if not np.array_equal(table["points"][ids], xyz):
        raise ValueError("Tirages non alignés")
    return segmenter(d, (d["m"]*ECHELLE_RVB).astype(np.float32), xyz, vus)[0]


def exporter(dossier, ids, xyz, n, z, nb, controle=None, *, e061=False):
    import trimesh

    labels, marge, expose = partition(xyz, n, z, nb)
    origine = "signatures"
    if e061:
        from matseg.modes_couverts import E061, predire
        labels = predire(xyz, n, z, nb, **E061)
        origine = "e061"
    if controle is not None and not labels.any() and nb.sum() > 0:
        pics = controle_pics(controle, ids, xyz)
        if pics.any():
            labels, origine = pics, "pics"
    dossier.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(dossier/"partition.npz", ids=ids, points=xyz, normales=n, signatures=z,
                        comptes=nb, labels=labels, marge_signatures=marge, expose=expose, origine=origine)
    palette = np.array([colorsys.hsv_to_rgb((.54+.618*i) % 1, .77, .92)
                        for i in range(labels.max()+1)])
    couleurs = np.round(palette[labels]*255).astype(np.uint8)
    trimesh.PointCloud(xyz, colors=couleurs).export(str(dossier/"materiaux.ply"))
    print(dossier, origine, "effectifs", np.bincount(labels).tolist(), "exposés", int(expose.sum()), flush=True)


def ouvrir(dossier):
    colonnes = ("debut", "points", "normales", "obs_point", "obs_pose", "drapeaux", "rvb_E", "l", "nh", "angle_lh")
    return {k: np.load(dossier/(k+".npy"), mmap_mode="r") for k in colonnes}


@torch.no_grad()
def main():
    from matseg.mesures import racine

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("tables", type=Path, nargs="*")
    ap.add_argument("--banc", action="store_true", help="Tables d8 déjà construites du banc et de MARTINE")
    ap.add_argument("--poses", type=int, nargs="+")
    ap.add_argument("--controle-pics", action="store_true")
    ap.add_argument("--e061", action="store_true", help="Vérification des modes et propagation harmonique")
    ap.add_argument("--sortie", type=Path)
    ap.add_argument("--poids", type=Path, help="Par défaut petit modèle, ou moyen avec --e061")
    ap.add_argument("--points", type=int, default=6000)
    args = ap.parse_args()
    if args.poids is None:
        args.poids = Path("runs/E055")/("moyen-g55" if args.e061 else "local")/"meilleur.pt"
    if args.controle_pics and args.poses:
        ap.error("Le contrôle E037 demande toutes les poses")
    if args.sortie is None:
        racine_sortie = Path("runs/E061" if args.e061 else "runs/E056")
        args.sortie = racine_sortie/("hybride" if args.controle_pics else "predictions")
    if args.banc:
        base = racine()/"derived/mesures"
        args.tables.extend(sorted((base/"synthetic-cluster").glob("*_d8_6000")))
        args.tables.extend(sorted(base.glob("*_d8_50000")))
    if not args.tables or args.points < 1:
        ap.error("Indiquer au moins une table et un nombre de points positif")
    if args.e061 and any((args.sortie/d.name/"partition.npz").exists() for d in args.tables):
        ap.error("Partition déjà présente, choisir un autre dossier avec --sortie")
    torch.set_num_threads(2)
    net = charger(args.poids)
    for dossier in args.tables:
        table = ouvrir(dossier)
        exporter(args.sortie/dossier.name, *depuis_table(table, net, args.points, args.poses),
                 controle=table if args.controle_pics else None, e061=args.e061)


if __name__ == "__main__":
    main()
