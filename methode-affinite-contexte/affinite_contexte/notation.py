"""Notation des cartes prédites contre la vérité, avec `donnees.evaluation` seulement. Seul module qui lit `verite/`."""

import argparse
import json
from pathlib import Path

import numpy as np
from donnees.evaluation import ari, f1_frontieres, miou_hongrois, miou_symetrique
from PIL import Image

from .garde import scene_fermee
from .lecture import racine
from .plan import BANC_POSES, HOMOGENES, MODES, OBJETS, POSES, REALISTES, SIX_D8, cas

DOSSIER = {"synthetic": "synthetic-cluster", "martine": "martine"}


def verite(objet, pose, sous_verre=False):
    jeu, tier, *_ = OBJETS[objet]
    assert not scene_fermee(objet)
    if jeu == "sphere":
        return None
    base = racine() / DOSSIER[jeu] / objet / "verite"
    nom = "materiau_sous_verre.png" if sous_verre else "materiau.png"
    for d in (base / tier / f"pose_{pose:02d}", base / f"pose_{pose:02d}"):
        if (d / nom).exists():
            return np.asarray(Image.open(d / nom))
    return None


def noter(dossier, objet, pose=0, vues=8, recoloration=None, sous_verre=False, fusion=None):
    """`fusion` : dossier de cartes tirées de plusieurs poses, préférées à celles du premier dossier quand elles existent."""
    nom, v = cas(objet, pose, vues, recoloration)
    chemin = Path(dossier) / f"{nom}__v{v}.npz"
    if fusion and (Path(fusion) / chemin.name).exists():
        chemin = Path(fusion) / chemin.name
    if not chemin.exists():
        return None
    with np.load(chemin) as z:
        p = z["carte"]
    k = len(np.unique(p[p > 0]))
    t = verite(objet, pose, sous_verre)
    if t is None:
        return {"K": k, "Kt": 1, "ari": float(k == 1), "msym": float("nan"), "couverture": 1.0}
    jeu, tier, *_ = OBJETS[objet]
    dedans = np.asarray(Image.open(racine() / DOSSIER[jeu] / objet / "mvps" / tier / f"masks/pose_{pose:02d}.png").convert("L")) > 127
    m = (t > 0) & (t < 255) & dedans  # quelques pixels de vérité débordent du masque fourni en entrée
    a, b = p[m], t[m]
    f = f1_frontieres(p, t, m)
    return {"K": k, "Kt": len(np.unique(b)), "ari": ari(a, b), "msym": miou_symetrique(a, b),
            "miou": miou_hongrois(a, b)[0], "f1": f["f1"], "couverture": float((p[dedans] > 0).mean())}


def tableau(dossier, fusion=None):
    """Tous les critères du projet, calculés sur les cartes présentes."""
    s = {}
    lire = lambda *a, **k: noter(dossier, *a, fusion=fusion, **k)
    moy = lambda x, c: float(np.mean([l[c] for l in x])) if x and all(x) else None
    s["homogenes"] = {o: lire(o) for o in HOMOGENES}
    s["recoloration"] = {}
    for o in ("s03_croisement", "s15_tore_croisement"):
        ref = lire(o)
        for r in MODES:
            x = lire(o, recoloration=r)
            if ref and x:
                s["recoloration"][f"{o}/{r}"] = {"K": x["K"], "ari": x["ari"], "delta": abs(x["ari"] - ref["ari"])}
    s["moka"] = {p: lire("moka_pot", p) for p in POSES}
    s["realistes_v8"] = {o: lire(o) for o in REALISTES}
    s["realistes_v1"] = {o: lire(o, vues=1) for o in REALISTES}
    s["d8_v1"] = {o: lire(o, vues=1) for o in SIX_D8}
    s["banc_poses"] = {f"{o}/{p}": lire(o, p) for o, p in BANC_POSES}
    s["temoins"] = {f"{o}/{p}": lire(o, p) for o in ("s04_facettes", "s05_rock", "s06b_rugosite_variable") for p in POSES}
    s["temoins"]["s02a_tache_3/0"] = lire("s02a_tache_3", 0)
    s["temoins"].update({f"rock/{p}": lire("rock", p) for p in OBJETS["rock"][2]})
    s["sneakers"] = {"sneakers": lire("sneakers")}
    s["lego"] = {"lego": lire("lego")}
    s["verre"] = {}
    for o in ("s11_camera_cinema", "s12_montre", "s14_polaroid"):
        s["verre"][o + "/surface"] = lire(o, 24)
        s["verre"][o + "/sous_verre"] = lire(o, 24, sous_verre=True)
    s["moyennes"] = {}
    for c in ("moka", "realistes_v8", "realistes_v1", "d8_v1", "banc_poses"):
        x = [v for v in s[c].values()]
        s["moyennes"][c] = {"ari": moy(x, "ari"), "msym": moy(x, "msym"),
                            "K_exacts": f"{sum(l['K'] == l['Kt'] for l in x if l)}/{len(x)}", "notes": sum(l is not None for l in x)}
    return s


def verifier_origine(dossier):
    """Toutes les cartes d'un dossier doivent venir des mêmes poids et de la même règle de lecture."""
    origines = set()
    for c in Path(dossier).glob("*__v*.npz"):
        with np.load(c) as z:
            origines.add(str(z["origine"]) if "origine" in z.files else "inconnue")
    if len(origines) != 1:
        raise RuntimeError(f"cartes d'origines différentes dans {dossier} : {origines}")
    return origines.pop()


def imprimer(s):
    for groupe, lignes in s.items():
        if groupe == "moyennes":
            continue
        presents = {k: v for k, v in lignes.items() if v}
        if presents:
            print(f"== {groupe}")
        for k, v in presents.items():
            print(f"  {str(k):32s} " + "  ".join(f"{c}={x:.3f}" if isinstance(x, float) else f"{c}={x}" for c, x in v.items()
                                                 if c != "couverture" or x < 1))
    print("== moyennes")
    for k, v in s["moyennes"].items():
        print(f"  {k:14s} {v}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path)
    p.add_argument("--fusion", type=Path, help="cartes à plusieurs poses, prises à la place des autres là où elles existent")
    a = p.parse_args()
    origine = verifier_origine(a.dossier)
    if a.fusion:
        autre = verifier_origine(a.fusion)
        if json.loads(autre)["poids"] != json.loads(origine)["poids"]:
            raise RuntimeError(f"poids différents : {origine} et {autre}")
        origine += " + " + autre
    print(origine)
    s = tableau(a.dossier, a.fusion)
    s["origine"] = origine
    imprimer({k: v for k, v in s.items() if k != "origine"})
    ((a.fusion or a.dossier) / "scores.json").write_text(json.dumps(s, indent=1, default=float), encoding="utf-8")
