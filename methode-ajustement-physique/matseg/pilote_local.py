"""E053. Vérification du chemin de calcul, puis six entraînements sans données externes."""
import argparse
import copy
import json
from pathlib import Path
import time

import torch

from matseg.encodeur_local import Encodeur, decrire
from matseg.entrainer_local import entrainer
from matseg.simulation_locale import Zone, hasard, nuisances, partition, rendre


def verifier(device):
    torch.manual_seed(53)
    z = hasard(32, 30, "cpu")
    autres, _ = partition(z)
    m = rendre(z, autres, nuisances(z, gain=.005))
    net = Encodeur()

    def calcul(modele, zone, rvb):
        f, ok, *_ = decrire(zone, rvb)
        x = modele(zone, f, ok)
        perte = x.square().mean()
        perte.backward()
        gradient = torch.cat([p.grad.flatten() for p in modele.parameters()])
        return x.detach().cpu(), gradient.cpu()

    cible = copy.deepcopy(net).to(device)
    ref = calcul(net, z, m)
    valeurs = calcul(cible, Zone(*(a.to(device) for a in z)), m.to(device))
    for a, b in zip(valeurs, ref):
        torch.testing.assert_close(a, b, atol=2e-4, rtol=2e-3)
    return [float((a-b).abs().max()) for a, b in zip(valeurs, ref)]


def lancer(sortie, essai_cpu):
    device = "cpu" if essai_cpu else "cuda"
    torch.set_num_threads(2)
    if not essai_cpu:
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA indisponible. Arrêt avant entraînement.")
        torch.backends.cuda.matmul.allow_tf32 = False
        torch.cuda.reset_peak_memory_stats()
    bilan = dict(torch=str(torch.__version__), cuda=torch.version.cuda,
                 appareil="cpu" if essai_cpu else torch.cuda.get_device_name(0),
                 ecarts_logits_gradient=verifier(device))
    print(bilan, flush=True)
    sortie.mkdir(parents=True, exist_ok=False)
    pas, lot = (3, 12) if essai_cpu else (1500, 256)
    debut = time.monotonic()
    for penalite in (2., 0.):
        for graine in range(3):
            entrainer(device, graine, pas, lot, penalite, sortie, corrige=True)
            modele = Encodeur()
            fichier = sortie/f"g{graine}_p{penalite:g}.pt"
            modele.load_state_dict(torch.load(fichier, map_location="cpu", weights_only=True))
            if not all(torch.isfinite(p).all() for p in modele.parameters()):
                raise ArithmeticError("Poids non finis")
    temps = time.monotonic()-debut
    bilan.update(secondes=temps, zones_par_seconde=6*pas*lot/temps,
                 memoire_gpu_octets=0 if essai_cpu else torch.cuda.max_memory_allocated())
    (sortie/"pilote.json").write_text(json.dumps(bilan, indent=2), encoding="utf-8")
    print(bilan, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sortie", required=True, type=Path)
    ap.add_argument("--essai-cpu", action="store_true", help="Trois pas par modèle, aucun GPU")
    args = ap.parse_args()
    lancer(args.sortie, args.essai_cpu)
