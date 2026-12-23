"""E010, confirmation indépendante du masque angulaire choisi en E009."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
from time import perf_counter

import torch

from reseau_regions.contraste import (
    SEUILS, SHA256, bilan, charger_modele, dispositif, mesurer, profil, simuler,
)
from reseau_regions.garde import GARDE_VERITE
from reseau_regions.modele import RegionPhysGNN
from reseau_regions.poids_vues import sous_angle
from reseau_regions.solveur import inferer_reseau
from reseau_regions.types import ConfigSolveur

SERIES = {24: range(43001, 43025), 40: range(44001, 44025)}
COUPLES = ((0.20, 0.10), (0.50, 0.20), (0.50, 0.40))  # départ, écart
CIBLE = (0.50, 0.20)
MODES = ("complet", "sous_29")


def comparer(modele: RegionPhysGNN, graine: int, n_led: int) -> list[dict]:
    scene = dispositif(graine, n_led=n_led)
    cfg = ConfigSolveur(tau_loc=SEUILS[8], tau_glob=SEUILS[8])
    angle = random.Random(graine + 200000).uniform(20.0, 70.0)

    def noter(nom: str, base: float, ecart: float, rotation: float) -> dict:
        alpha, verite = profil(nom, base, ecart, rotation)
        d = simuler(scene, alpha, 8, graine)
        resultats = {}
        for cle, entree in (("complet", d), ("sous_29", sous_angle(d, 29))):
            preds = inferer_reseau(modele, entree)
            resultats[cle] = mesurer(modele, d, cfg, verite, preds_cache=preds)
        return resultats

    constants = {base: noter("constant", base, 0, 0) for base in sorted({b for b, _ in COUPLES})}
    essais = []
    for base, ecart in COUPLES:
        for orientation, rotation in (("verticale", 0.0), ("oblique", angle)):
            marche = noter("marche", base, ecart, rotation)
            rampe = noter("rampe", base, ecart, rotation)
            ligne = dict(graine=graine, n_led=n_led, orientation=orientation,
                         angle_deg=rotation, base=base, ecart=ecart)
            for mode in MODES:
                ligne[mode] = dict(marche=marche[mode], rampe=rampe[mode], constant=constants[base][mode])
            essais.append(ligne)
    return essais


def critere(couple: tuple[float, float], reference: int, masque: int) -> bool:
    if couple == CIBLE:
        return masque >= 20 and masque - reference >= 6
    return masque - reference >= -2


def resumer(essais: list[dict]) -> list[dict]:
    resume = []
    for n_led, graines in SERIES.items():
        for base, ecart in COUPLES:
            for orientation in ("verticale", "oblique"):
                groupe = [e for e in essais if (e["n_led"], e["base"], e["ecart"], e["orientation"])
                          == (n_led, base, ecart, orientation)]
                if sorted(e["graine"] for e in groupe) != list(graines):
                    raise ValueError(f"Série incomplète ou dupliquée pour {n_led} LED et {orientation}")
                stats = {mode: bilan([e[mode] for e in groupe]) for mode in MODES}
                ref, masque = (stats[m]["succes"] for m in MODES)
                resume.append(dict(n_led=n_led, base=base, ecart=ecart, orientation=orientation,
                                   gain=masque - ref, valide=critere((base, ecart), ref, masque), **stats))
    return resume


@torch.inference_mode()
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--telecharger", action="store_true", help="Récupérer les poids V4.5 si absents.")
    args = parser.parse_args()
    torch.set_num_threads(2)
    debut = perf_counter()
    essais = []
    with GARDE_VERITE:
        modele = charger_modele(args.telecharger)
        for n_led, graines in SERIES.items():
            for graine in graines:
                essais.extend(comparer(modele, graine, n_led))
                print(f"Graine {graine} terminée", flush=True)
    resume = resumer(essais)
    rapport = dict(essais=essais, resume=resume, valide=all(s["valide"] for s in resume),
                   verite_open_count=len(GARDE_VERITE.ouvertures), secondes=perf_counter() - debut,
                   sha256=SHA256, torch=torch.__version__, seuil=SEUILS[8])
    sortie = Path("runs/E010/confirmation.json")
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps(rapport, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Résultats dans {sortie}")


if __name__ == "__main__":
    main()
