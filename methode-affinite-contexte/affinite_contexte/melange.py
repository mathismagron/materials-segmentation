"""Moyenne des poids de plusieurs réseaux issus du même départ (E032). Usage : melange <sortie> <poids>... [--parts ...]"""

import argparse
from pathlib import Path

import torch


def melanger(chemins, parts=None):
    lus = [torch.load(c, map_location="cpu", weights_only=False) for c in chemins]
    parts = parts or [1 / len(lus)] * len(lus)
    if any(e["config"] != lus[0]["config"] for e in lus) or len(parts) != len(lus) or abs(sum(parts) - 1) > 1e-6:
        raise ValueError("il faut des réseaux de même forme, et des parts dont la somme vaut 1")
    ema = {k: sum(p * e["ema"][k].float() for p, e in zip(parts, lus)) for k in lus[0]["ema"]}
    return {"config": lus[0]["config"], "ema": ema, "pas": lus[-1]["pas"], "regle": "brut",
            "melange": {Path(c).parent.name + "/" + Path(c).name: p for c, p in zip(chemins, parts)}}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie", type=Path)
    p.add_argument("poids", type=Path, nargs="+")
    p.add_argument("--parts", type=float, nargs="+", help="une part par réseau, égales par défaut")
    a = p.parse_args()
    a.sortie.parent.mkdir(parents=True, exist_ok=True)
    torch.save(melanger(a.poids, a.parts), a.sortie)
