"""Note la carte 3D d'un objet mesuré de Bonn rendu par `btf2012`, contre la vérité par face.

    python -m labo.reel.noter_mesure <objet_rendu> <verite> <cartes> [--decalage d] [--obj fichier.obj] [--json sortie.json]

`<objet_rendu>` : le dossier de `btf2012` (`objet.json`, `maillage.ply`, masques).
`<verite>` : le dossier avec `materiau_faces.npy` (une étiquette par face de l'OBJ, -1 pour incertain) et `materiaux.json`.
`<cartes>` : une carte `.npz` par vue, au format de `labo.reel.noter.carte_pleine`, avec les mêmes numéros dans toutes les vues.
Le numéro de la vue se lit dans le nom (`..._p03...` ou `vue_003`).

La note porte sur des points tirés sur la surface en proportion de l'aire. Chacun prend l'étiquette la plus lue sur les vues qui le voient.
Les points de faces incertaines et ceux qu'aucune vue ne voit sont hors de la note.
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from affinite_contexte.lecture import lire_ply
from labo.reel.btf2012 import lanceur, lire_obj
from labo.reel.noter import POINTS, carte_pleine, points_surface, voter_points


class ObjetRendu:
    """Ce que `points_surface` demande à une scène, lu dans le dossier de `btf2012`."""

    def __init__(self, dossier):
        self.dossier = Path(dossier)
        contenu = json.loads((self.dossier / "objet.json").read_text(encoding="utf-8"))
        self.poses = contenu["poses"]
        self.K, self.R, self.C = (np.array([p[c] for p in self.poses], float) for c in ("K", "R", "C"))
        sommets, faces = lire_ply(self.dossier / contenu["maillage"])
        self.rayons = lanceur(sommets, faces)

    def masque(self, k):
        return np.asarray(Image.open(self.dossier / self.poses[k]["masque"])) > 127

    def projeter(self, k, points):
        c = (points - self.C[k]) @ self.R[k]
        p = c @ self.K[k].T
        return p[:, 0] / p[:, 2], p[:, 1] / p[:, 2], c[:, 2]


def verifier_ordre(scene, obj):
    """Les faces du PLY doivent être celles de l'OBJ, dans le même ordre."""
    m = lire_obj(obj)
    s, f = scene.rayons.sommets, scene.rayons.faces
    if len(m.faces) != len(f) or not np.allclose(m.sommets[m.faces], s[f], atol=1e-3):
        raise ValueError(f"le maillage rendu n'a pas les faces de {obj} dans le même ordre")


def lire_cartes(dossier, scene, decalage):
    """{vue: carte pleine à la taille de l'image}, étiquettes à partir de 1."""
    cartes = {}
    for f in sorted(Path(dossier).glob("*.npz")):
        trouve = re.search(r"(?:_p|vue_)(\d+)", f.stem)
        if not trouve or f.stem.endswith("_surface"):
            continue
        k = int(trouve.group(1))
        if k in cartes:
            raise ValueError(f"deux cartes pour la vue {k} dans {dossier}")
        cartes[k] = carte_pleine(f, scene.masque(k).shape, decalage)[0]
    if not cartes:
        raise ValueError(f"aucune carte par vue dans {dossier}")
    return cartes


def ari(a, b):
    """Indice de Rand ajusté de deux étiquetages des mêmes points."""
    _, ia = np.unique(a, return_inverse=True)
    _, ib = np.unique(b, return_inverse=True)
    t = np.zeros((ia.max() + 1, ib.max() + 1))
    np.add.at(t, (ia, ib), 1)
    paires = lambda x: (x * (x - 1) / 2).sum()
    ensemble, lignes, colonnes = paires(t), paires(t.sum(1)), paires(t.sum(0))
    attendu = lignes * colonnes / paires(np.array([len(ia)]))
    maximum = (lignes + colonnes) / 2
    return 1.0 if maximum == attendu else float((ensemble - attendu) / (maximum - attendu))


def noter(scene, materiau_faces, noms, cartes, n=POINTS):
    """Notes sur la surface. `materiau_faces` : -1 pour incertain. `noms` : {numéro: nom de la matière}."""
    vues = sorted(cartes)
    surface = points_surface(scene, vues, n)
    e = voter_points([cartes[k] for k in vues], surface["lignes"], surface["colonnes"])
    vrai = materiau_faces[surface["faces"]]
    g = (vrai > 0) & (e > 0)
    confusions = {}
    for m in np.unique(vrai[g]):
        groupes, compte = np.unique(e[g & (vrai == m)], return_counts=True)
        ordre = np.argsort(-compte)
        confusions[noms.get(int(m), str(m))] = {int(groupes[i]): round(float(compte[i] / compte.sum()), 3) for i in ordre}
    groupes = np.unique(e[g])
    return {"ari": ari(vrai[g], e[g]), "k_predit": int(len(groupes)), "k_vrai": int(len(np.unique(vrai[g]))),
            "vues": len(vues), "points_notes": int(g.sum()), "part_surface_vue": float((e > 0).mean()), "confusions": confusions}


def principal(arguments=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("objet", type=Path)
    p.add_argument("verite", type=Path)
    p.add_argument("cartes", type=Path)
    p.add_argument("--decalage", type=float)
    p.add_argument("--obj", type=Path, help="OBJ d'origine, par défaut celui que nomme materiaux.json à côté de verite/")
    p.add_argument("--json", type=Path)
    a = p.parse_args(arguments)
    legende = json.loads((a.verite / "materiaux.json").read_text(encoding="utf-8"))
    materiau = np.load(a.verite / "materiau_faces.npy")
    scene = ObjetRendu(a.objet)
    if len(materiau) != len(scene.rayons.faces):
        raise ValueError(f"{len(materiau)} étiquettes pour {len(scene.rayons.faces)} faces")
    obj = a.obj or a.verite.resolve().parent.parent / legende["maillage"]
    if obj.exists():
        verifier_ordre(scene, obj)
    else:
        print(f"attention : {obj} introuvable, ordre des faces non vérifié")
    r = noter(scene, materiau, {m["id"]: m["nom"] for m in legende["materiaux"]}, lire_cartes(a.cartes, scene, a.decalage))
    print(f"ARI {r['ari']:.3f}, matières {r['k_predit']} trouvées pour {r['k_vrai']} vraies, {r['vues']} vues, "
          f"{r['part_surface_vue']:.1%} de la surface vue")
    for nom, parts in r["confusions"].items():
        print(f"  {nom:22s}", "  ".join(f"groupe {g} : {v:.0%}" for g, v in list(parts.items())[:4] if v >= 0.01))
    if a.json:
        a.json.write_text(json.dumps(r, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
