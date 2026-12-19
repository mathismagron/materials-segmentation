"""E055. Entraînement génératif sans données externes, reprise au dernier pas terminé."""
import argparse
import json
import math
import os
from pathlib import Path
import random
import signal
import time

import torch

from matseg.metrique import FORMATS, Signature, lot, objectif
from matseg.materiaux_continus import materiaux, profil, simuler

ARRET = False


def signaler(*_):
    global ARRET
    ARRET = True


def sauvegarder(chemin, etat):
    tmp = chemin.with_suffix(".tmp")
    torch.save(etat, tmp)
    os.replace(tmp, chemin)


def charger(chemin, device="cpu"):
    etat = torch.load(chemin, weights_only=True, map_location="cpu")
    modele = Signature(etat["config"]["taille"])
    modele.load_state_dict(etat["modele"])
    return modele.to(device).eval()


@torch.no_grad()
def valider(modele, device, n=256, famille="ggx", graine=7142):
    modele.eval()
    torch.manual_seed(graine)
    mat = materiaux(n, device)
    torch.manual_seed(graine+1)
    x, _ = profil(*simuler(mat, 8, 24, famille, albedo=torch.full_like(mat[:, 1:4], .08)))
    torch.manual_seed(graine+1)
    x2, _ = profil(*simuler(mat, 8, 24, famille, albedo=torch.full_like(mat[:, 1:4], .82)))
    x3, _ = profil(*simuler(mat, 8, 24, famille))
    a, b, c = modele(torch.cat([x, x2, x3])).chunk(3)
    meme = (a*c).sum(1)
    autre = (a*c.roll(1, 0)).sum(1)
    couleur = (a*b).sum(1)
    return dict(meme=meme.mean().item(), autre=autre.mean().item(), couleur=couleur.mean().item(),
                ordre=(meme > autre).float().mean().item(), marge=(meme-autre).mean().item())


def entrainer(args, stop=None):
    if min(args.pas, args.lot, args.intervalle) < 1:
        raise ValueError("Nombre de pas, lot et intervalle strictement positifs")
    device = args.device
    torch.set_num_threads(2)
    if device == "cuda":
        print(torch.cuda.get_device_name(0), flush=True)
    config = {k: getattr(args, k) for k in ("taille", "pas", "lot", "graine", "lr", "bf16")}
    if args.bf16 and (device != "cuda" or not torch.cuda.is_bf16_supported()):
        raise ValueError("BF16 nécessite un GPU compatible")
    torch.manual_seed(args.graine)
    net = Signature(args.taille).to(device)
    print(config, sum(p.numel() for p in net.parameters()), "paramètres", flush=True)
    optim = torch.optim.AdamW(net.parameters(), lr=args.lr)
    args.sortie.mkdir(exist_ok=True, parents=True)
    dernier = args.sortie/"dernier.pt"
    debut, record = 0, -math.inf
    if dernier.exists():
        if not args.reprise:
            raise FileExistsError("Dossier déjà utilisé, préciser --reprise ou choisir une autre sortie")
        etat = torch.load(dernier, map_location="cpu", weights_only=True)
        if etat["config"] != config:
            raise ValueError("Configuration incompatible avec le checkpoint")
        net.load_state_dict(etat["modele"])
        optim.load_state_dict(etat["optim"])
        debut, record = etat["pas"], etat["record"]
        del etat
        print("Reprise au pas", debut, flush=True)
    elif args.reprise:
        raise FileNotFoundError(dernier)
    t0 = time.monotonic()
    for i in range(debut, args.pas):
        # Déterminisme par pas, y compris au retour d'une préemption.
        seed = args.graine*10000000+i
        torch.manual_seed(seed)
        rng = random.Random(seed)
        vues, leds = rng.randint(3, 10), rng.randint(16, 36)
        mat, x, nb = lot(args.lot, device, vues, leds)
        net.train()
        lr = args.lr*min(1., (i+1)/min(500, max(1, args.pas//10)))*(.55+.45*math.cos(math.pi*i/args.pas))
        optim.param_groups[0]["lr"] = lr
        optim.zero_grad(set_to_none=True)
        with torch.autocast(device, dtype=torch.bfloat16, enabled=args.bf16):
            perte = objectif(net, mat, x, nb)
        perte.backward()
        torch.nn.utils.clip_grad_norm_(net.parameters(), 1., error_if_nonfinite=True)
        optim.step()
        pas = i+1
        interrompu = ARRET or (stop is not None and pas == stop)
        if pas % args.intervalle == 0 or pas == args.pas or interrompu:
            scores = valider(net, device)
            temps = time.monotonic()-t0
            info = dict(pas=pas, lr=lr, perte=perte.item(), secondes=temps,
                        paires_s=(pas-debut)*args.lot/temps, **scores)
            if device == "cuda":
                info["octets_max"] = torch.cuda.max_memory_allocated()
            print(json.dumps(info), flush=True)
            data = dict(config=config, modele=net.state_dict(), pas=pas)
            if scores["marge"] > record:
                record = scores["marge"]
                sauvegarder(args.sortie/"meilleur.pt", data)
            sauvegarder(dernier, dict(data, optim=optim.state_dict(), record=record))
            with (args.sortie/"journal.jsonl").open("a", encoding="utf-8") as f:
                print(json.dumps(info), file=f)
            if interrompu:
                print("Arrêt après sauvegarde", flush=True)
                return


def options():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--taille", choices=FORMATS, default="cpu")
    ap.add_argument("--pas", type=int, default=1800)
    ap.add_argument("--lot", type=int, default=96)
    ap.add_argument("--intervalle", type=int, default=300)
    ap.add_argument("--graine", type=int, default=55)
    ap.add_argument("--lr", type=float, default=.0015)
    ap.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    ap.add_argument("--bf16", action="store_true")
    ap.add_argument("--sortie", type=Path, default=Path("runs/E055/local"))
    ap.add_argument("--reprise", action="store_true")
    return ap


if __name__ == "__main__":
    for nom in ("SIGTERM", "SIGUSR1", "SIGINT"):
        if hasattr(signal, nom):
            signal.signal(getattr(signal, nom), signaler)
    entrainer(options().parse_args())
