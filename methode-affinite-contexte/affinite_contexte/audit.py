"""Audit exécutable : vérifie par des commandes les garanties annoncées, sur le code et sur un dossier de prédictions."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

from .garde import scene_fermee
from .plan import MODES, OBJETS

RACINE = Path(__file__).resolve().parents[1]
METHODE = ("descripteurs", "modele", "partition", "prediction", "simulateur", "geometrie_sim", "entrainement", "reglage", "extraction",
           "lecture", "calibration", "recoloration")


def controles(dossier=None):
    codes = {n: (RACINE / "affinite_contexte" / f"{n}.py").read_text(encoding="utf-8") for n in METHODE}
    tout = "\n".join(codes.values())
    noms = [o for o in OBJETS if o not in ("lambertian", "specular", "rock")]
    yield "aucun nom d'objet du banc dans la méthode", not [o for o in noms if o in tout]
    yield "aucun rtree ni eigvalsh appelé", not re.search(r"import rtree|\.eigvalsh\(|ray_triangle", tout)
    yield "aucun nombre de LED en dur", not re.search(r"\bn_led\w*\s*=\s*\d|range\(30\)|== 30\b", tout)
    yield "verite/ lue par notation.py seulement", not [n for n, c in codes.items() if re.search(r"[\"'/]verite[/\"']", c)]
    scripts = sorted((RACINE / "cluster").glob("*.sbatch"))
    corps = [s.read_bytes() for s in scripts]
    yield "scripts Vulcan présents, en LF", bool(corps) and all(b"\r" not in c for c in corps)
    yield "scripts Vulcan sans uv, modal, rtree ni eigvalsh", all(
        not re.search(rb"(?m)^[^#]*\b(uv|modal|rtree|eigvalsh)\b", c) for c in corps)
    yield "scripts Vulcan : compte, GPU et mémoire précisés", all(
        all(x in c for x in (b"--account=aip-hervete", b"--gres=gpu:l40s:1", b"--mem=")) for c in corps)
    suivis = subprocess.run(["git", "ls-files", "."], cwd=RACINE, capture_output=True, text=True).stdout.split()
    yield "aucun objet fermé dans les fichiers suivis", not [f for f in suivis if scene_fermee(Path(f).stem)]
    autres = subprocess.run(["git", "diff", "--name-only", "origin/main...HEAD"], cwd=RACINE, capture_output=True,
                            text=True).stdout.split()
    yield "rien de modifié hors du dossier de la méthode", all(f.startswith("methode-affinite-contexte/") for f in autres)
    if dossier is None:
        return
    dossier = Path(dossier)
    bilans = [json.loads(p.read_text()) for p in dossier.glob("bilan_*.json")]
    lignes = {k: v for b in bilans for k, v in b.items() if k != "paire_spheres"}
    yield f"verite_open_count = 0 sur {len(lignes)} prédictions", bool(lignes) and all(
        v["verite_open_count"] == 0 for v in lignes.values())
    cartes = sorted(dossier.glob("*__v*.npz"))
    yield "aucune prédiction sur un objet fermé", bool(cartes) and not [c for c in cartes if scene_fermee(c.stem)]
    s = json.loads((dossier / "scores.json").read_text(encoding="utf-8"))
    couverture = [v["couverture"] for g in s.values() if isinstance(g, dict) for v in g.values()
                  if isinstance(v, dict) and "couverture" in v]
    yield f"couverture 100 % sur {len(couverture)} cartes", bool(couverture) and min(couverture) == 1.0
    yield "homogènes à K = 1", all(v and v["K"] == 1 for v in s["homogenes"].values())
    paires = [b["paire_spheres"] for b in bilans if "paire_spheres" in b]
    yield "deux sphères séparées, K = 2", bool(paires) and all(p["separees"] and p["K"] == 2 for p in paires)
    for o in ("s03_croisement", "s15_tore_croisement"):
        for m in MODES:
            x = s["recoloration"].get(f"{o}/{m}")
            yield f"exr_v1 {o} {m} : écart {x['delta']:.3f}, K = {x['K']}" if x else f"exr_v1 {o} {m}", bool(
                x) and x["delta"] <= 0.03 and x["K"] == 3
    for c in cartes:  # les cartes recolorées doivent venir d'images réellement différentes
        if c.stem.endswith("_iso__v8"):
            with np.load(c) as a, np.load(c.with_name(c.name.replace("_iso", ""))) as b:
                yield f"{c.stem} : même masque que l'original", bool(((a["carte"] > 0) == (b["carte"] > 0)).all())


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path, nargs="?", help="dossier de prédictions déjà noté")
    a = p.parse_args()
    echecs = 0
    for nom, ok in controles(a.dossier):
        print(("OK    " if ok else "ÉCHEC ") + nom)
        echecs += not ok
    print(f"{echecs} échec(s)")
    return echecs


if __name__ == "__main__":
    sys.exit(min(principal(), 1))
