"""Entrées communes d'E023. Lit les EXR bruts du banc Blender, sans les passes de vérité."""
import argparse
import io
import json
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import OpenEXR
import trimesh
from trimesh.ray.ray_pyembree import RayMeshIntersector

from matseg.mesures import bilineaire, normer, racine, DECALAGE_RAYON, OMBRE, LED_EXCLUE
from matseg.verification import HORS_REFLET

DOSSIER = Path("runs/E023")
CORRIGE = Path("runs/E024")
PERTURBE = Path("runs/E025")
NOMS = ("s01_sphere_coupee", "s02a_tache_3", "s00_sphere_mate", "s00_sphere_brillante",
        "s02b_tache_10", "s03_croisement")
GEOMETRIES_CONTROLE = ("s04_facettes", "s05_rock")


def ombres_plateau(p, l, sources, plateau):
    """Intersection du segment point-LED avec le disque du plateau, en mm."""
    axe = np.asarray(plateau["axe"])
    relatif = p - plateau["centre"]
    h = relatif @ axe
    fin = (sources - plateau["centre"]) @ axe
    i, j = np.nonzero(h[:, None] * fin[None] < 0)
    ombre = np.zeros(l.shape[:2], dtype=bool)
    t = -h[i] / (l[i, j] @ axe)
    intersection = relatif[i] + t[:, None] * l[i, j]
    ombre[i, j] = np.linalg.norm(intersection, axis=1) <= plateau["rayon"]
    return ombre


def perturber(d):
    n = d["n"]
    t = normer(np.cross(n, np.random.default_rng(21).standard_normal(n.shape)))
    angle = np.radians(2.)
    d["n"] = np.cos(angle)*n + np.sin(angle)*t
    d["n0"] = d["n"][d["vus"]]
    h = normer(d["l"] + d["v"][:, None])
    nh = np.einsum("njk,nk->nj", h, d["n"][d["point"]])
    d["ok"] = (d["drapeaux"] == 0) & (nh < np.cos(np.radians(HORS_REFLET)))


def charger(nom, plateau=True):
    with np.load(DOSSIER / nom / "mesures.npz") as f:
        d = dict(f)
    if plateau:
        with tarfile.open(racine() / "cluster/banc.tar") as archive:
            s = json.load(archive.extractfile(f"banc/{nom}/verite/scene.json"))
        avant = int((d["drapeaux"] == 0).sum())
        for k, pose in enumerate(s["poses"]):
            i = np.flatnonzero(d["pose"] == k)
            sources = pose["C"] + np.array(s["leds"]["position_cam"]) @ np.array(pose["R"]).T
            occ = ombres_plateau(d["p"][d["point"][i]], d["l"][i], sources, s["plateau"])
            d["drapeaux"][i] |= occ.astype(np.uint8)*OMBRE
        d["ok"] &= d["drapeaux"] == 0
        print(nom, "mesures écartées par le plateau", avant - int((d["drapeaux"] == 0).sum()))
    return d


def entrees(nom):
    with tarfile.open(racine() / "cluster/banc.tar") as archive:
        chemin = f"banc/{nom}/verite/"
        scene = json.load(archive.extractfile(chemin + "scene.json"))
        # Seuls les attributs géométriques du modèle fourni sont utilisés.
        with np.load(io.BytesIO(archive.extractfile(chemin + "geometrie.npz").read())) as g:
            mesh = trimesh.Trimesh(g["sommets"], g["faces"], process=False)
            normales = g["normales_sommets"]
    p, face = trimesh.sample.sample_surface(mesh, 6000, seed=19)
    ng = mesh.face_normals[face]
    b = trimesh.triangles.points_to_barycentric(mesh.triangles[face], p)
    n = normer(np.einsum("ni,nij->nj", b, normales[mesh.faces[face]])) if len(normales) else ng
    return p, n, ng, face, RayMeshIntersector(mesh), scene["camera"], scene["poses"], scene["leds"]


def pixels(fichiers, xy):
    a = []
    for contenu in fichiers:
        with OpenEXR.File(io.BytesIO(contenu)) as exr:
            im = exr.channels()["RGB"].pixels
            a.append(bilineaire(im, xy)[0])
    return (a[0] + a[1]) / 2


def construire(nom):
    p, n, ng, face, rayons, cam, poses, leds = entrees(nom)
    dossier = DOSSIER / nom
    dossier.mkdir(parents=True, exist_ok=True)
    np.save(dossier / "faces_evaluation.npy", face)
    w, h = cam["largeur"], cam["hauteur"]
    centre = [(w-1)/2 - w*cam["shift_x"], (h-1)/2 + w*cam["shift_y"]]
    focale = w * cam["focale_mm"] / cam["capteur_mm"]
    origin = p + DECALAGE_RAYON * ng
    lignes = {}
    puissance = np.array(leds["puissance"])
    with tarfile.open(racine() / "synthetic/cluster" / (nom + ".tar")) as ar, ThreadPoolExecutor(5) as pool:
        membres = {m.name: m for m in ar}
        for k, pose in enumerate(poses):
            C, R = np.array(pose["C"]), np.array(pose["R"])
            local = (p-C) @ R
            xy = centre + focale * local[:, :2] / local[:, 2:]
            vue = normer(C-p)
            # Se tenir à distance du contour et des incidences rasantes.
            ok = ((vue*ng).sum(1) > .2) & ((vue*n).sum(1) > .2) & (local[:, 2] > 0)
            ok &= ((xy >= 0) & (xy < [w-1, h-1])).all(1)
            i = np.flatnonzero(ok)
            i = i[~rayons.intersects_any(origin[i], vue[i])]
            v = vue[i]
            dl = C + np.array(leds["position_cam"]) @ R.T - p[i, None]
            dist = np.linalg.norm(dl, axis=2)
            l = dl / dist[..., None]
            emission = np.maximum(0, -(l * (np.array(leds["axe_cam"]) @ R.T)).sum(2))
            E = puissance * emission**leds["mu"] / (4*np.pi*dist**2)
            nl = (n[i, None]*l).sum(2)
            direct = (nl > 0) & ((ng[i, None]*l).sum(2) > 0) & (E > 0)
            ii, jj = np.nonzero(direct)
            direct[ii, jj] &= ~rayons.intersects_any(origin[i[ii]], l[ii, jj])
            base = f"brut/pose_{k:02d}/"
            graines = [json.load(ar.extractfile(membres[base+t+"fait"]))["graine"] for t in ("", "b/")]
            if graines[0] == graines[1]:
                raise ValueError("Demi-rendus identiques")
            futures = []
            for j in range(len(puissance)):
                fichiers = [ar.extractfile(membres[f"{base}{t}led_{j:02d}.exr"]).read() for t in ("", "b/")]
                futures.append(pool.submit(pixels, fichiers, xy[i]))
            rgb = np.stack([future.result() for future in futures], axis=1)
            flags = np.where(direct, 0, OMBRE).astype(np.uint8)
            flags[:, rgb.max((0, 2)) == 0] |= LED_EXCLUE
            # Rendu linéaire sans écrêtage. Pas de seuil capteur à 0,9.
            m = rgb / (np.maximum(E, 1e-12)[..., None] * leds["couleur"])
            nh = (n[i, None] * normer(l + v[:, None])).sum(2)
            if not np.isfinite(m).all():
                raise ValueError(f"Mesure non finie à la pose {k}")
            for cle, valeur in dict(point=i, pose=np.full(len(i), k), m=m.astype("f"), l=l.astype("f"),
                                    v=v, lv=(l*v[:, None]).sum(2).astype("f"), drapeaux=flags,
                                    ok=(flags == 0) & (nh < np.cos(np.radians(HORS_REFLET)))).items():
                lignes.setdefault(cle, []).append(valeur)
            if k % 14 == 0:
                print(nom, "pose", k, flush=True)
    ordre = np.argsort(np.concatenate(lignes["point"]), kind="stable")
    d = {cle: np.concatenate(vals)[ordre] for cle, vals in lignes.items()}
    vus, d["i"] = np.unique(d["point"], return_inverse=True)
    d.update(p=p, n=n, n0=n[vus], vus=np.isin(np.arange(len(p)), vus))
    np.savez(dossier / "mesures.npz", **d)
    print(nom, "points vus", len(vus), "mesures valides", (d["drapeaux"] == 0).sum(), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scenes", choices=NOMS + GEOMETRIES_CONTROLE, nargs="+")
    for nom in ap.parse_args().scenes:
        construire(nom)
