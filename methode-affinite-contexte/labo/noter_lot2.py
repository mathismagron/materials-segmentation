"""Note au pixel, sur le PC, des lectures de `labo.gpu` faites sur un lot à part : python -m labo.noter_lot2 dev2|validation <dossier>... [--detail]

Un cas à une seule matière vaut 1 si K = 1, 0 sinon. Le lot `dev2` se note librement. `validation` : quatre candidates au plus, chaque note s'inscrit."""

import argparse
import json
import time
from pathlib import Path

import numpy as np
from donnees.evaluation import ari
from PIL import Image

from affinite_contexte.garde import scene_fermee
from affinite_contexte.lecture import racine

RUNS = Path(__file__).resolve().parents[1] / "runs"
BASE = {"dev2": "dev2-affinite", "validation": "synthetic-cluster", "verdict2": "verdict2-affinite"}


def base_de(lot, objet):
    if lot != "banc":
        return BASE[lot]
    return "martine" if objet in ("moka_pot", "lego", "sneakers", "rock") else "synthetic-cluster"


def noter(f, base, cle="tous"):
    objet, tier, pose, _ = f.stem.rsplit("_", 3)
    base = base_de(base, objet) if base == "banc" else base
    assert not scene_fermee(objet)
    k, d = int(pose[1:]), racine() / base / objet
    v = next(x for x in (d / "verite" / tier / f"pose_{k:02d}", d / "verite" / f"pose_{k:02d}") if (x / "materiau.png").exists())
    t = np.asarray(Image.open(v / "materiau.png"))
    dedans = np.asarray(Image.open(d / "mvps" / tier / f"masks/pose_{k:02d}.png").convert("L")) > 127
    with np.load(f) as z:
        tous, dec, (h, w, q), (y0, x0), cel = z[cle], z["decalages"], z["forme"], z["origine"], z["cellules"]
    y, x = np.nonzero(dedans)
    i = np.searchsorted(cel, ((y - y0) // q) * w + (x - x0) // q)
    vrai = t[y, x]
    m = (vrai > 0) & (vrai < 255)
    K = len(np.unique(vrai[m]))
    s = [(float(ari(e[i[m]], vrai[m])) if K > 1 else float(e.max() == 0), int(e.max() + 1)) for e in tous]
    return K, s, dec


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lot", choices=["dev2", "validation", "verdict2"])
    p.add_argument("dossiers", nargs="+")
    p.add_argument("--detail", action="store_true")
    a = p.parse_args()
    if a.lot == "verdict2":  # une seule note, toutes versions à la fois : le fichier des notes ne se réécrit pas
        assert not (RUNS / "notes_verdict2.jsonl").exists(), "verdict déjà noté"
    for d in a.dossiers:  # un dossier peut porter son décalage, et `p` pour la règle des petits groupes : dev2_L2@0.5p
        nom, _, dec = d.partition("@")
        fs = [f for f in sorted((RUNS / nom).glob("*.npz")) if f.stem != "paire"]
        R = {f.stem: noter(f, BASE[a.lot], "propres" if dec.endswith("p") else "tous") for f in fs}
        j = list(next(iter(R.values()))[2]).index(float(dec.rstrip("p") or 0.5))
        scenes = sorted({n.rsplit("_p", 1)[0] for n in R})
        note = {s: float(np.mean([r[1][j][0] for n, r in R.items() if n.rsplit("_p", 1)[0] == s])) for s in scenes}
        moy, exact = float(np.mean(list(note.values()))), float(np.mean([r[1][j][1] == r[0] for r in R.values()]))
        par = [round(float(np.mean([r[1][i][0] for r in R.values()])), 3) for i in range(len(next(iter(R.values()))[1]))]
        print(f"{d:26s} ARI {moy:.3f} K justes {exact:.2f} | " + " ".join(f"{s.split('_')[0]}{'+' if s.endswith('d4') and a.lot == 'dev2' else ''} {x:.2f}" for s, x in note.items())
              + f" | par décalage {par}")
        if a.detail:
            for n, (K, s, _) in R.items():
                print(f"    {n:30s} K {K} -> {s[j][1]:2d}  " + " ".join(f"{x:.2f}" for x, _ in s))
        with open(RUNS / f"notes_{a.lot}.jsonl", "a", encoding="utf-8") as h:
            h.write(json.dumps({"quand": time.strftime("%Y-%m-%d %H:%M:%S"), "nom": d, "ari": moy, "k": exact, "scenes": note}) + "\n")
