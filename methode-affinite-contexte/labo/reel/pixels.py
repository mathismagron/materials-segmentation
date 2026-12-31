"""E148 : les bords décidés au pixel de la photo, au lieu d'une cellule de 3 pixels.

    python -m labo.tete_fine decrire <photos> <avis> --tete <tete.pt> --denses <dossier>        les descriptions de tous les pixels
    python -m labo.reel.pixels reprendre <cartes>:<essai@niveau> <sortie> --denses <dossier> --fine <avis>:<poids> --avis <dossier>:<poids> [...]

Les groupes et leur nombre ne changent pas. À moins de `PORTEE_MM` d'une frontière, chaque pixel choisit entre les groupes voisins : la cote de la tête fine à ce pixel avec la moyenne de chaque groupe, plus celle des autres avis
dans sa cellule, toutes vues réunies, puis un champ moyen colle la limite aux contours de la photo sous plusieurs lampes. Aucune vérité n'est lue.
La carte garde ses cellules (`e`) et porte en plus `pixels` [h q, w q] : le groupe plus un de chaque pixel, 0 dehors. `labo.reel.noter` et `labo.reel.frontieres mesurer` la lisent quand elle est là.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from labo.reel.avis import DEV2, S
from labo.reel.frontieres import INCONNU, champ_moyen, coeurs, distances, dossier_de, fusionner, grille, pas_mm, preparer_vue, raster_de

PORTEE_MM = 2.0


def lire_dense(f, forme):
    """[D, h q, w q] : la description de chaque pixel."""
    h, w, q = (int(v) for v in forme)
    with np.load(f) as z:
        x = torch.from_numpy(z["z"].astype(np.float32))[None]
    return F.interpolate(x, (h * q, w * q), mode="bilinear", align_corners=False)[0]


def moyennes(z, biais, sur, e, K):
    """Moyenne et variance de la description des cellules sûres de chaque groupe, et les groupes assez vus."""
    u = torch.zeros(len(z), K)
    u[torch.arange(len(z)), torch.as_tensor(e)] = torch.as_tensor(sur, dtype=torch.float32)
    n = u.sum(0)
    mu = u.T @ z / n.clamp_min(1)[:, None]
    return mu, u.T @ (z**2).sum(1) / n.clamp_min(1) - (mu**2).sum(1), n >= 10


def guide_fin(photos, cas, lampes=3):
    ims = [photos / f"{cas}__0_{n}.png" for n in ("base", *(f"l{j}" for j in range(lampes)))]
    return torch.from_numpy(np.concatenate([np.asarray(Image.open(f).convert("RGB"), np.float32) / 255 for f in ims if f.exists()], -1)).permute(2, 0, 1)


def decider(e, forme, cellules, masque, mm, U, fine, dense, guide, portee=PORTEE_MM, dev="cpu"):
    """Groupe plus un de chaque pixel. `U` [cellules, K] : cote des avis lus par cellule. `fine` : [(poids, moyennes, variances, biais, connus)], une par tête au pixel. `dense` : leurs descriptions."""
    h, w, q = (int(v) for v in forme)
    K = U.shape[1]
    g = grille(e.astype(np.int64) + 1, cellules, forme, 0).repeat(q, 0).repeat(q, 1)
    masque = masque & (np.ones_like(g, bool))
    if (masque & (g == 0)).any() and (g > 0).any():  # pixels de l'objet sans cellule : le groupe le plus proche
        from scipy import ndimage

        i = ndimage.distance_transform_edt(g == 0, return_distances=False, return_indices=True)
        g = np.where(masque, g[tuple(i)], 0)
    g = np.where(masque, g, 0)
    D = distances(g - 1, K, masque) * mm / q
    permis = torch.as_tensor(D <= portee)
    bande = torch.as_tensor(masque) & (permis.sum(0) > 1)
    if not bande.any():
        return g.astype(np.uint8)
    cote = torch.full((K, h * q, w * q), INCONNU)
    s = 0.0
    for (poids, mu, var, biais, connus), carte in zip(fine, dense):
        x = carte[:, bande].T
        s = s + torch.where(connus, poids * (biais - (x.square().sum(1)[:, None] + mu.square().sum(1)[None] - 2 * x @ mu.T) - var).clamp(-20, 6), INCONNU / len(fine))
    cel = torch.zeros(h * w, K)
    cel[torch.as_tensor(cellules)] = U.float()
    gros = F.interpolate(cel.T.view(1, K, h, w), (h * q, w * q), mode="nearest")[0]
    cote[:, bande] = s.T + gros[:, bande]
    dehors = torch.as_tensor(masque) & ~bande
    un = F.one_hot(torch.as_tensor(np.maximum(g - 1, 0)), K).permute(2, 0, 1).float()
    cote = torch.where(dehors, 50 * (un - 1), cote)
    y, xx = np.nonzero(bande.numpy())
    s_ = (slice(max(0, y.min() - 8), y.max() + 9), slice(max(0, xx.min() - 8), xx.max() + 9))
    ici = lambda x: x[(..., *s_)].to(dev)
    t = champ_moyen(ici(cote), ici(permis), ici(guide), ici(torch.as_tensor(masque)).float()).argmax(0).cpu()
    r = torch.as_tensor(g).clone()
    r[s_] = torch.where(bande[s_], t + 1, r[s_])
    return r.numpy().astype(np.uint8)


def reprendre_un(tache):
    from scipy.spatial import cKDTree

    from labo.bords import avis_cellules

    objet, source, sortie, denses, fines, avis, photos, portee, dev = tache
    torch.set_num_threads(2)
    but, V, R = sortie / objet / "3d", [], []
    but.mkdir(parents=True, exist_ok=True)
    fichiers = sorted((source / objet / "3d").glob(f"{objet}_*_v8.npz"))
    for f in fichiers:
        with np.load(f) as z:
            R.append({k: z[k] for k in z.files})
    K = max(int(r["e"].max()) for r in R) + 1
    for f, r in zip(fichiers, R):
        c, d = r["cellules"].astype(np.int64), raster_de(f.stem)
        P = d["P"].float().numpy()
        v = preparer_vue(r["e"].astype(np.int64), r["forme"], c, pas_mm(P, c, r["forme"]), [(p * k, x, b) for a, k in avis for p, x, b in avis_cellules(a, f.stem)], K)
        V.append(v | {"P": P, "N": d["N"].float().numpy(), "F": d["x"][110].float().clamp(0.05, 1).numpy() ** 2, "arbre": cKDTree(P)})
    for i, (f, r, v) in enumerate(zip(fichiers, R, V)):
        autre = np.min(np.where(np.arange(K)[:, None] == v["e"][None], np.inf, v["D"][:, v["dedans"]]), 0)
        sur, fine = coeurs(autre, v["e"], K), []  # un liseré plus étroit que deux fois la marge n'a aucun point loin d'un bord : ses plus profonds le décrivent, sinon il disparaît (E199)
        for a, poids in fines:
            ((_, z, biais),) = avis_cellules(a, f.stem)
            mu, var, connus = moyennes(z, biais, sur, v["e"], K)
            fine.append((poids, mu, var, biais, connus))
        with np.load(photos / f"{f.stem}__0.npz") as p:
            masque = p["masque"]
        r["pixels"] = decider(v["e"], r["forme"], r["cellules"].astype(np.int64), masque, v["mm"], fusionner(V, i, portee + 1), fine, [lire_dense(d / f"{f.stem}__0.npz", r["forme"]) for d in denses], guide_fin(photos, f.stem), portee, dev)
        np.savez_compressed(but / f.name, **r)
    s = source / objet / "3d" / f"{objet}_surface.npz"
    (but / s.name).write_bytes(s.read_bytes())
    return objet


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("commande", choices=("reprendre",))
    p.add_argument("carte")
    p.add_argument("sortie")
    couple = lambda x: (x.rsplit(":", 1)[0], float(x.rsplit(":", 1)[1]))
    p.add_argument("--denses", type=Path, nargs="+", required=True, help="un dossier par tête au pixel")
    p.add_argument("--fine", type=couple, nargs="+", required=True, help="les descriptions par cellule des mêmes têtes, dans le même ordre, et leur poids")
    p.add_argument("--avis", nargs="+", required=True, type=couple)
    p.add_argument("--portee", type=float, default=PORTEE_MM)
    p.add_argument("--photos", type=Path, default=S / "photos2")
    p.add_argument("--objets", type=lambda t: [o for y in t.split(",") for o in (DEV2 if y == "dev2" else (y,))], default=[*"moka_pot minotaur buddha Shoe Moulage sneakers plate".split(), *DEV2])
    p.add_argument("--fils", type=int, default=5)
    p.add_argument("--dev", default="cpu", help="cuda : le champ moyen d'une vue de 1 266 pixels et de 45 groupes prend deux minutes sur processeur")
    a = p.parse_args()
    assert len(a.denses) == len(a.fine), "un dossier de descriptions denses par tête"
    source = dossier_de(a.carte)
    with ProcessPoolExecutor(a.fils, mp_context=get_context("spawn")) as ex:
        for o in ex.map(reprendre_un, [(o, source, S / "cartes" / a.sortie / source.name, a.denses, a.fine, a.avis, a.photos, a.portee, a.dev) for o in a.objets]):
            print(o, flush=True)


if __name__ == "__main__":
    principal()
