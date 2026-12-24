"""Audit exécutable : vérifie par des commandes les garanties annoncées, sur le code et sur un dossier de prédictions.

Relit la vérité pour renoter les cartes. Il ne fait donc pas partie de la méthode.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

from .garde import scene_fermee
from .notation import tableau
from .plan import MODES, OBJETS

RACINE = Path(__file__).resolve().parents[1]
METHODE = ("descripteurs", "modele", "partition", "prediction", "simulateur", "geometrie_sim", "entrainement", "reglage", "extraction",
           "lecture", "calibration", "recoloration", "fusion", "maillages", "melange", "echelle", "porte")


def _memes(a, b):
    """Égalité de deux tableaux de scores, NaN compris, à la précision d'un fichier JSON."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_memes(a[k], b[k]) for k in a)
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and bool(np.isclose(a, b, atol=1e-9, equal_nan=True))
    return a == b


def _git(*commande):
    r = subprocess.run(["git", *commande], cwd=RACINE, capture_output=True, text=True)
    return r.stdout.split() if r.returncode == 0 else None


def _recoloration_reelle(caches, nom, mode):
    """Vrai si les images recolorées diffèrent des originales dans la référence et dans chaque autre vue."""
    with np.load(caches / f"{nom}.npz") as a, np.load(caches / f"{nom}_{mode}.npz") as b:
        x, y = a["mesures"].astype(np.float32), b["mesures"].astype(np.float32)
        vues = [np.abs(a["autres"][:, v].astype(np.float32) - b["autres"][:, v]).max() for v in range(a["autres"].shape[1])]
    return bool(np.abs(x - y).max() > 0.1 and min(vues) > 0.1)


def controles(dossier=None, caches=RACINE / "runs/caches", fusion=None):
    codes = {n: (RACINE / "affinite_contexte" / f"{n}.py").read_text(encoding="utf-8") for n in METHODE}
    tout = "\n".join(codes.values())
    noms = [o for o in OBJETS if o not in ("lambertian", "specular", "rock")]
    yield "aucun objet du banc nommé dans la méthode, hors objets de calibration", not [o for o in noms if o in tout]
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
    suivis = _git("ls-files", ".")
    yield "aucun objet fermé dans les fichiers suivis", bool(suivis) and not [f for f in suivis if scene_fermee(Path(f).stem)]
    autres = _git("diff", "--name-only", "origin/main...HEAD")
    yield "rien de modifié hors du dossier de la méthode", bool(autres) and all(
        f.startswith("methode-affinite-contexte/") for f in autres)
    if dossier is None:
        return
    dossiers = [Path(d) for d in (dossier, fusion) if d]
    bilans = [json.loads(p.read_text()) for d in dossiers for p in d.glob("bilan_*.json")]
    lignes = {k: v for b in bilans for k, v in b.items() if k != "paire_spheres"}
    yield f"aucune tentative de lecture de la vérité sur {len(lignes)} prédictions", bool(lignes) and all(
        v["verite_open_count"] == 0 for v in lignes.values())
    cartes = sorted(c for d in dossiers for c in d.glob("*__v*.npz"))
    yield "aucune prédiction sur un objet fermé", bool(cartes) and not [c for c in cartes if scene_fermee(c.stem)]
    trous, vues = [], 0
    for c in cartes:  # le cache donne tous les pixels du masque d'entrée
        cache = caches / (c.name.split("__v")[0] + ".npz")
        if cache.exists():
            with np.load(c) as p, np.load(cache) as z:
                y, x = z["px"][:, 0] + z["origine"][0], z["px"][:, 1] + z["origine"][1]
                vues += 1
                if not (p["carte"][y, x] > 0).all():
                    trous.append(c.stem)
    yield f"tout pixel du masque a une étiquette, sur {vues} cartes parmi {len(cartes)}", vues == len(cartes) and not trous
    s = json.loads((dossiers[-1] / "scores.json").read_text(encoding="utf-8"))
    refait = json.loads(json.dumps(tableau(*dossiers), default=float))
    yield "scores.json refait à l'identique depuis les cartes", all(_memes(refait[k], s[k]) for k in refait)
    yield "homogènes à K = 1 à la pose 0", all(v and v["K"] == 1 for v in s["homogenes"].values())
    paires = [b["paire_spheres"] for b in bilans if "paire_spheres" in b]
    yield "deux sphères séparées, K = 2", bool(paires) and all(p["separees"] and p["K"] == 2 for p in paires)
    for nom, o in (("s03_croisement_d8_p00_v8", "s03_croisement"), ("s15_tore_croisement_d4_p00_v8", "s15_tore_croisement")):
        for m in MODES:
            yield f"{o} {m} : images recolorées différentes dans chaque vue", _recoloration_reelle(caches, nom, m)
            x = s["recoloration"].get(f"{o}/{m}")
            yield f"exr_v1 {o} {m} : écart {x['delta']:.3f}, K = {x['K']}" if x else f"exr_v1 {o} {m}", bool(
                x) and x["delta"] <= 0.03 and x["K"] == 3


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path, nargs="?", help="dossier de prédictions déjà noté")
    p.add_argument("--fusion", type=Path, help="cartes à plusieurs poses, auditées avec les autres")
    a = p.parse_args()
    echecs = 0
    for nom, ok in controles(a.dossier, fusion=a.fusion):
        print(("OK    " if ok else "ÉCHEC ") + nom)
        echecs += not ok
    print(f"{echecs} échec(s)")
    return echecs


if __name__ == "__main__":
    sys.exit(min(principal(), 1))
