"""La règle graduée des quatre objets réels annotés. Sur le PC seulement : la vérité ne va pas sur la machine.

python -m labo.reel.noter noter <nom> <dossier> [--decalage 0.0] [--objets a,b] [--points <dossier>]
python -m labo.reel.noter tableau <nom1> <nom2> ...

`<dossier>/vue` : cartes lues vue par vue (`labo.gpu` ou `labo.reel.couleur`). `<dossier>/3d` : mêmes cartes avec les mêmes numéros dans
toutes les poses (`labo.surface` ou `labo.reel.couleur`). `--decalage` vaut pour `vue` seulement, `3d` n'en garde qu'un.
`--points` : point et normale de chaque cellule (`labo.accord preparer` sur les rasters), pour l'accord entre poses.

Écrit `$MATERIALS_SEG_DATA/e085/reel/notes/<nom>.json`. `tableau` les réunit dans `notes.json` et `tableau.md`.

Par objet : moyenne sur les poses de `poses.json` (ARI, mIoU symétrique, matières vues trouvées et vraies, F-score des frontières),
paires, part notée, variantes. Pour `3d` en plus, l'ARI sur des points tirés sur la surface en proportion de l'aire, contre les faces annotées.
`comblee` : part des pixels annotés que la carte ne couvrait pas et qui prennent l'étiquette du plus proche (Q16).

Il faut le paquet `donnees` à jour (`notation`) : mettre son dossier dans `PYTHONPATH`.
"""

import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy import ndimage
from scipy.spatial import cKDTree

from affinite_contexte.lecture import charger_scene
from labo.accord import accord

ICI = Path(__file__).resolve().parent
POINTS = 20_000


def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"]) / "e085" / "reel"


def carte_pleine(chemin, taille, decalage=None):
    """Étiquettes à partir de 1 sur toute l'image, et pixels que les cellules couvraient."""
    with np.load(chemin) as z:
        if decalage is None:
            e = z["e"]
        else:
            connus = [round(float(x), 3) for x in z["decalages"]]
            if round(decalage, 3) not in connus:
                raise ValueError(f"{chemin.name} : décalage {decalage} absent ({connus})")
            e = z["tous"][connus.index(round(decalage, 3))]
        (h, w, q), (y0, x0), cel = (int(v) for v in z["forme"]), (int(v) for v in z["origine"]), z["cellules"]
        fins = z["pixels"].astype(np.int16) if decalage is None and "pixels" in z.files else None  # bords décidés au pixel (`labo.reel.pixels`)
    g = np.zeros(h * w, np.int16)
    g[cel] = e.astype(np.int16) + 1
    g = g.reshape(h, w).repeat(q, 0).repeat(q, 1) if fins is None else fins
    pleine = np.zeros(taille, np.int16)
    morceau = pleine[y0:y0 + h * q, x0:x0 + w * q]
    morceau[:] = g[: morceau.shape[0], : morceau.shape[1]]
    couvert = pleine > 0
    if not couvert.all():
        i = ndimage.distance_transform_edt(~couvert, return_distances=False, return_indices=True)
        pleine = pleine[tuple(i)]
    return pleine, couvert


def points_surface(scene, poses, n=POINTS, graine=0):
    """Points tirés en proportion de l'aire, leur face, et pour chaque pose leur pixel (-1 si caché ou hors du masque)."""
    s, f = scene.rayons.sommets, scene.rayons.faces
    aire = np.concatenate([np.linalg.norm(np.cross(s[t[:, 1]] - s[t[:, 0]], s[t[:, 2]] - s[t[:, 0]]), axis=1)
                           for t in np.array_split(f, max(1, len(f) // 1_000_000))]).astype(np.float64)
    h = np.random.default_rng(graine)
    faces = h.choice(len(f), n, p=aire / aire.sum())
    u, v = h.random((2, n))
    r = np.sqrt(u)
    a, b, c = (s[f[faces, i]].astype(np.float64) for i in range(3))
    P = a * (1 - r)[:, None] + b * (r * (1 - v))[:, None] + c * (r * v)[:, None]
    N = scene.rayons.normales(faces)
    lignes, colonnes = np.full((len(poses), n), -1, np.int32), np.full((len(poses), n), -1, np.int32)
    face = np.zeros((len(poses), n), bool)
    for k, pose in enumerate(poses):
        x, y, z = scene.projeter(pose, P)
        vers = scene.C[pose] - P
        d = np.linalg.norm(vers, axis=1)
        vers /= d[:, None]
        m = scene.masque(pose)
        x, y = np.nan_to_num(np.rint(x), nan=-1).astype(np.int64), np.nan_to_num(np.rint(y), nan=-1).astype(np.int64)
        i = np.flatnonzero((z > 0) & (np.abs((vers * N).sum(1)) > 0.15) & (x >= 0) & (x < m.shape[1]) & (y >= 0) & (y < m.shape[0]))
        i = i[m[y[i], x[i]]]
        i = i[~scene.rayons.occulte(P[i] + 0.2 * vers[i], vers[i], d[i] - 0.5)]
        lignes[k, i], colonnes[k, i] = y[i], x[i]
        face[k] = (vers * N).sum(1) > 0
    dos = vus_de_dos(lignes >= 0, face)
    lignes[dos], colonnes[dos] = -1, -1
    return {"faces": faces, "lignes": lignes, "colonnes": colonnes}


def vus_de_dos(vu, face, rares=0.05):
    """Lectures [poses, points] à ne pas compter (E161) : la pose voit le dos de la face, par l'ouverture d'un scan sans intérieur, et lirait donc l'étiquette de la doublure pour un point de coque.

    Un point vu de face par une autre pose ne garde que ces poses-là. Un point que personne ne voit de face s'écarte aussi, sauf s'il y en a beaucoup : le maillage a alors des panneaux orientés à l'envers, et leur dos est l'endroit."""
    endroit = (vu & face).any(0)
    jamais = vu.any(0) & ~endroit
    ecarter = vu & ~face & endroit
    if jamais.sum() < rares * max(vu.any(0).sum(), 1):
        ecarter |= vu & jamais
    return ecarter


def voter_points(cartes, lignes, colonnes):
    """Étiquette la plus lue de chaque point sur les poses qui le voient, 0 si aucune. `cartes` : dans l'ordre des lignes."""
    K = max(int(c.max()) for c in cartes) + 1
    votes = np.zeros((lignes.shape[1], K), np.int32)
    for c, y, x in zip(cartes, lignes, colonnes, strict=True):
        i = np.flatnonzero(y >= 0)
        np.add.at(votes, (i, c[y[i], x[i]]), 1)
    votes[:, 0] = 0
    return np.where(votes.sum(1) > 0, votes.argmax(1), 0)


def noter_surface(jeu, objet, etiquettes, faces):
    from donnees import annotation, evaluation, zones

    base = annotation.dossier_verite(jeu, objet)
    legende = json.loads((base / "materiaux.json").read_text(encoding="utf-8"))
    mat, zone = (np.load(base / f"{n}_faces.npy", mmap_mode="r")[faces] for n in ("materiau", "zone"))
    notes = {}
    for variante in [None, *zones.variantes(legende)]:
        vrai = zones.lecture_carte(legende, np.asarray(mat), np.asarray(zone), variante)
        g = (vrai > 0) & (vrai != zones.HORS_NOTE) & (etiquettes > 0)
        notes[variante or "principale"] = {"ari": evaluation.ari(etiquettes[g], vrai[g]), "k_predit": int(len(np.unique(etiquettes[g]))),
                                           "k_vrai": int(len(np.unique(vrai[g])))}
    return notes


def noter_cartes(jeu, objet, tier, cartes, couvert, coherentes):
    """Notes de `donnees.notation` sur les cartes {pose: étiquettes pleines}, part notée et part comblée."""
    from donnees import notation

    r = notation.noter(jeu, objet, tier, cartes, coherentes=coherentes)
    note = {**r["moyenne"], "paires": r.get("paires", {}), "part_notee": float(np.mean([p["principale"]["part_notee"] for p in r["poses"].values()]))}
    comble = []
    for k in cartes:
        _, materiau, _ = notation.verite(jeu, objet, tier, k)
        annote = (materiau > 0) & (materiau != 255)
        comble.append((annote & ~couvert[k]).sum() / max(annote.sum(), 1))
    note["part_comblee"] = float(np.mean(comble))
    return note


def noter_objet(objet, jeu, tier, poses, dossier, decalage, points=None):
    from donnees import geometrie

    masques = geometrie.charger(jeu, objet, tier)  # la taille des images, sans construire l'arbre de rayons de la scène
    noms = [f"{objet}_{tier}_p{k:02d}_v8" for k in poses]
    sortie = {"poses": len(poses)}
    surface = None
    for mode in ("vue", "3d"):
        fichiers = [dossier / mode / f"{n}.npz" for n in noms]
        if not all(f.exists() for f in fichiers):
            continue
        lues = [carte_pleine(f, masques.masque(k).shape, decalage if mode == "vue" else None) for f, k in zip(fichiers, poses)]
        cartes = {k: c for k, (c, _) in zip(poses, lues)}
        note = noter_cartes(jeu, objet, tier, cartes, {k: c for k, (_, c) in zip(poses, lues)}, mode == "3d")
        if mode == "3d":
            if surface is None:
                cache = racine() / "cache" / f"{objet}_{len(poses)}_endroit.npz"
                if cache.exists():
                    with np.load(cache) as z:
                        surface = dict(z)
                else:
                    surface = points_surface(charger_scene(jeu, objet, tier), poses)
                    cache.parent.mkdir(parents=True, exist_ok=True)
                    provisoire = cache.with_name(f"{cache.stem}.{os.getpid()}.npz")  # plusieurs notes peuvent tourner à la fois
                    np.savez_compressed(provisoire, **surface)
                    provisoire.replace(cache)
            e = voter_points(list(cartes.values()), surface["lignes"], surface["colonnes"])
            note["surface"] = noter_surface(jeu, objet, e, surface["faces"])
            note["part_surface_vue"] = float((e > 0).mean())
        elif points and all((points / f"{n}.npz").exists() for n in noms):
            P, N, e = [], [], []
            for n, f in zip(noms, fichiers):
                with np.load(points / f"{n}.npz") as z:
                    P.append(z["P"].astype(np.float32)), N.append(z["N"].astype(np.float32))
                with np.load(f) as z:
                    e.append(z["e"] if decalage is None else z["tous"][[round(float(x), 3) for x in z["decalages"]].index(round(decalage, 3))])
                assert len(e[-1]) == len(P[-1]), n
            pas = [np.median(cKDTree(x).query(x[:: max(1, len(x) // 2000)], k=2)[0][:, 1]) for x in P]
            note["accord"] = accord(P, N, e, pas)
        sortie[mode] = note
    return sortie


def tableau(notes):
    """Markdown : une ligne par objet et par lecture, puis les variantes."""
    objets = list(json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"])
    n = lambda x, f=".3f": "" if x is None or x != x else format(x, f)
    lignes = ["| objet | lecture | ARI vue | K vue | mIoU | F front. | paires | accord | ARI 3D | K 3D | paires 3D | ARI surface |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    autres = ["| objet | lecture | variante | ARI vue | ARI 3D | ARI surface |", "|---|---|---|---|---|---|"]
    k = lambda m: "" if not m else f"{n(m['k_predit'], '.1f')} / {n(m['k_vrai'], '.1f')}"
    for o in objets:
        for nom, table in notes.items():
            d = table.get(o)
            if not d:
                continue
            v, t = d.get("vue", {}), d.get("3d", {})
            V, T = v.get("principale", {}), t.get("principale", {})
            S = t.get("surface", {}).get("principale", {})
            paires = lambda x: n(x.get("paires", {}).get("principale", {}).get("score"), ".2f")
            lignes.append(f"| {o} | {nom} | {n(V.get('ari'))} | {k(V)} | {n(V.get('miou_symetrique'))} | {n(V.get('f1_frontieres'))} | {paires(v)} | "
                          f"{n(v.get('accord'), '.2f')} | {n(T.get('ari'))} | {k(S)} | {paires(t)} | {n(S.get('ari'))} |")
            for var in [x for x in v if x not in ("principale", "paires", "part_notee", "part_comblee", "accord")]:
                autres.append(f"| {o} | {nom} | {var} | {n(v[var].get('ari'))} | {n(t.get(var, {}).get('ari'))} | "
                              f"{n(t.get('surface', {}).get(var, {}).get('ari'))} |")
    return "\n".join([*lignes, "", *autres]) + "\n"


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="commande", required=True)
    a = s.add_parser("noter")
    a.add_argument("nom")
    a.add_argument("dossier", type=Path)
    a.add_argument("--decalage", type=float)
    a.add_argument("--objets")
    a.add_argument("--points", type=Path)
    b = s.add_parser("tableau")
    b.add_argument("noms", nargs="+")
    a = p.parse_args()
    sorties = racine() / "notes"
    sorties.mkdir(parents=True, exist_ok=True)
    if a.commande == "tableau":
        notes = {nom: json.loads((sorties / f"{nom}.json").read_text(encoding="utf-8"))["objets"] for nom in a.noms}
        (racine() / "notes.json").write_text(json.dumps(notes, indent=1), encoding="utf-8")
        texte = tableau(notes)
        (racine() / "tableau.md").write_text(texte, encoding="utf-8")
        print(texte)
        return
    table = json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"]
    points = a.points or racine() / "points"
    f = sorties / f"{a.nom}.json"
    contenu = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"objets": {}}
    contenu |= {"dossier": str(a.dossier), "decalage": a.decalage}
    objets = a.objets.split(",") if a.objets else list(table)
    with ProcessPoolExecutor(len(objets)) as ex:  # un objet par processus
        futurs = {o: ex.submit(noter_objet, o, table[o]["jeu"], table[o]["tier"], table[o]["poses"], a.dossier, a.decalage, points) for o in objets}
    for objet, futur in futurs.items():
        r = futur.result()
        if len(r) == 1:
            print(objet, "pas de carte, objet sauté")
            continue
        contenu["objets"][objet] = r
        f.write_text(json.dumps(contenu, indent=1), encoding="utf-8")
        print(objet, {m: round(r[m]["principale"]["ari"], 3) for m in ("vue", "3d") if m in r}, flush=True)


if __name__ == "__main__":
    principal()
