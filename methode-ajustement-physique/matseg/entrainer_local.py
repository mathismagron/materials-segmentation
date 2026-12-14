"""E051. Entraînement reproductible sans fichier de données et sans accès réseau."""
import argparse
import json
import random
import time
from pathlib import Path

import torch
from torch.nn import functional as F

from matseg.encodeur_local import Encodeur, decrire
from matseg.simulation_locale import hasard, nuisances, partition, rendre


def entrainer(device, graine, pas, lot, penalite, sortie, corrige=False):
    torch.manual_seed(graine)
    rng = random.Random(graine)
    modele = Encodeur().to(device)
    optim = torch.optim.AdamW(modele.parameters(), lr=.003)
    debut = time.monotonic()
    pertes = []
    for i in range(pas):
        zone = hasard(lot, rng.randint(16, 36), device)
        autres, _ = partition(zone)
        y = torch.rand(lot, device=device) > .5
        defauts = nuisances(zone, deg=rng.uniform(.5, 3),
                            gain=rng.uniform(.001, .009) if corrige else rng.uniform(.01, .05))
        rvb = rendre(zone, y[:, None] ^ autres, defauts, variantes=2)
        f, valide, _, _, _ = decrire(zone, rvb)
        logits = modele(zone, f, valide)
        bce = F.binary_cross_entropy_with_logits(logits, y.float().expand_as(logits), reduction="none")
        ecart = (logits[:, 0].sigmoid() - logits[:, 1].sigmoid()).square()
        poids = valide[:, 0].float()
        perte = ((bce.mean(1) + penalite*ecart)*poids).sum() / (2*poids.sum().clamp_min(1))
        optim.zero_grad(set_to_none=True)
        perte.backward()
        optim.step()
        if i % 100 == 0 or i == pas-1:
            if not torch.isfinite(perte):
                raise ArithmeticError("Perte non finie")
            pertes.append((i+1, perte.item()))
            print(graine, penalite, pertes[-1], round(time.monotonic()-debut, 1), flush=True)
    sortie.mkdir(parents=True, exist_ok=True)
    nom = sortie / f"g{graine}_p{penalite:g}"
    meta = dict(graine=graine, penalite=penalite, lot=lot, pas=pas, pertes=pertes, torch=str(torch.__version__),
                appareil=str(device), secondes=time.monotonic()-debut, corrige=corrige)
    torch.save(modele.state_dict(), str(nom)+".pt")
    Path(str(nom)+".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return modele.eval()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--pas", type=int, default=600)
    ap.add_argument("--lot", type=int, default=48)
    ap.add_argument("--graines", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--penalites", type=float, nargs="+", default=[2., 0.])
    ap.add_argument("--corrige", action="store_true", help="Simuler les erreurs résiduelles après correction des LED")
    ap.add_argument("--sortie", type=Path)
    args = ap.parse_args()
    if args.sortie is None:
        args.sortie = Path("runs/E052" if args.corrige else "runs/E051")
    torch.set_num_threads(2)
    if args.device == "cuda":
        print(torch.cuda.get_device_name(0))
    for penalite in args.penalites:
        for graine in args.graines:
            entrainer(args.device, graine, args.pas, args.lot, penalite, args.sortie, args.corrige)

