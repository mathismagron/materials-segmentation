"""Moyenne pondérée de poids : python -m labo.meler <sortie.pt> <poids.pt>=<part>... Une clé absente d'un fichier garde la valeur des autres."""

import sys

import torch

if __name__ == "__main__":
    sortie, *entrees = sys.argv[1:]
    lus = []
    for x in entrees:
        f, part = x.rsplit("=", 1)
        d = torch.load(f, map_location="cpu", weights_only=False)
        lus.append((d["membres"][0] if "membres" in d else d, float(part)))
    cles = list(dict.fromkeys(k for d, _ in lus for k in d["ema"]))
    ema = {}
    for k in cles:
        ici = [(d["ema"][k].float(), p) for d, p in lus if k in d["ema"]]
        ema[k] = sum(v * p for v, p in ici) / sum(p for _, p in ici)
    config = max((d["config"] for d, _ in lus), key=len)
    torch.save({"config": config, "ema": ema, "pas": 0, "minutes": 0, "origine": entrees}, sortie)
    print(sortie, len(cles), "tenseurs", config)
