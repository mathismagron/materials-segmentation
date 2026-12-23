"""E008 et E009, poids des mesures et tranches angulaires à plusieurs vues."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path
from statistics import mean
from time import perf_counter

import numpy as np
import torch

from reseau_regions.contraste import (
    SEUILS, SHA256, bilan, charger_modele, dispositif, mesurer, profil, simuler,
)
from reseau_regions.garde import GARDE_VERITE
from reseau_regions.modele import RegionPhysGNN
from reseau_regions.solveur import inferer_reseau
from reseau_regions.types import ConfigSolveur, DonneesRegions


def effectif(d: DonneesRegions) -> float:
    return float(d.compte_ang.sum(dtype=np.float64) + d.compte_sature.sum(dtype=np.float64))


def ponderer(d: DonneesRegions, facteur: float) -> DonneesRegions:
    """Modifie seulement les statistiques additives liées au nombre d'observations."""
    if not np.isfinite(facteur) or facteur <= 0:
        raise ValueError("Le facteur doit être fini et strictement positif")
    return replace(
        d, compte_ang=d.compte_ang * facteur, compte_sature=d.compte_sature * facteur,
        poids_ang=d.poids_ang * facteur, poids_chi=d.poids_chi * facteur,
    )


def variantes(face: DonneesRegions, vues: DonneesRegions, repetitions: DonneesRegions):
    """Chaque triplet sépare le graphe original de la copie destinée au réseau local."""
    f, v, r = map(effectif, (face, vues, repetitions))
    if min(f, v, r) <= 0:
        raise ValueError("Comparaison impossible sans observation")
    yield "F", face, face
    yield "V", vues, vues
    yield "R", repetitions, repetitions
    yield "V_vers_F", vues, ponderer(vues, f / v)
    yield "R_vers_F", repetitions, ponderer(repetitions, f / r)
    yield "F_vers_V", face, ponderer(face, v / f)


def masquer_tranches(d: DonneesRegions, garder: np.ndarray) -> DonneesRegions:
    """Masque [région, tranche] identique pour les deux plis de l'inférence locale."""
    if garder.shape != (d.n_regions, d.n_tranches) or garder.dtype != np.bool_:
        raise ValueError("Masque booléen par région et par tranche attendu")
    ok = garder[:, None, :]
    return replace(
        d, compte_ang=np.where(ok, d.compte_ang, 0), compte_sature=np.where(ok, d.compte_sature, 0),
        taux_sature=np.where(ok, d.taux_sature, 0), poids_ang=np.where(ok, d.poids_ang, 0),
        exces_rvb=np.where(ok[..., None], d.exces_rvb, 0),
        exces_brut_rvb=np.where(ok[..., None], d.exces_brut_rvb, 0),
    )


def sous_angle(vues: DonneesRegions, borne: float) -> DonneesRegions:
    """Conserve les tranches entièrement contenues sous la borne en degrés."""
    garder = vues.tranches_bornes_deg[:, 1] <= borne
    return masquer_tranches(vues, np.broadcast_to(garder, (vues.n_regions, vues.n_tranches)))


def variantes_angulaires(face: DonneesRegions, vues: DonneesRegions):
    yield "V", vues, vues
    for borne in (44, 29):
        yield f"sous_{borne}", vues, sous_angle(vues, borne)
    observe = ((face.poids_ang > 0) | (face.compte_sature > 0)).any(axis=1)
    yield "support_F", vues, masquer_tranches(vues, observe)


def par_tranche(d: DonneesRegions, verite: np.ndarray) -> dict:
    """Diagnostic après prédiction sur les seules arêtes de la frontière réelle."""
    u, v = d.aretes.T
    bord = verite[u] != verite[v]
    u, v = u[bord], v[bord]
    w = d.poids_ang.sum(axis=1)
    sommes = (d.exces_brut_rvb.mean(axis=-1) * d.poids_ang).sum(axis=1)
    signal = np.divide(sommes, w, out=np.zeros_like(sommes), where=w > 0)
    commun = (w[u] > 0) & (w[v] > 0)
    ecarts = np.abs(signal[u] - signal[v])
    return {
        "centres_deg": d.tranches_centres_deg.tolist(),
        "effectifs": (d.compte_ang + d.compte_sature).sum(axis=(0, 1)).tolist(),
        "aretes_communes": commun.sum(axis=0).tolist(),
        "ecarts_cumules": (ecarts * commun).sum(axis=0).tolist(),
    }


def essai(modele: RegionPhysGNN, graine: int, angles: bool) -> dict:
    scene = dispositif(graine)
    fixe = dict(scene)
    for cle in ("cam_pos", "cam_rot"):
        fixe[cle] = scene[cle][:1].expand_as(scene[cle])
    cfg = ConfigSolveur(tau_loc=SEUILS[8], tau_glob=SEUILS[8])
    mesures = {}
    for nom in ("marche", "rampe", "constant"):
        alpha, verite = profil(nom, 0.50, 0.20)
        face = simuler(scene, alpha, 1, graine)
        vues = simuler(scene, alpha, 8, graine)
        if angles:
            cas = variantes_angulaires(face, vues)
        else:
            cas = variantes(face, vues, simuler(fixe, alpha, 8, graine))
        for cle, physique, entree in cas:
            preds = inferer_reseau(modele, entree)
            scores = mesurer(modele, physique, cfg, verite, preds_cache=preds)
            scores["effectif"] = effectif(entree)
            if nom == "marche":
                scores["tranches"] = par_tranche(entree, verite)
            mesures.setdefault(cle, {})[nom] = scores
    return mesures


def resumer(essais: list[dict], angles: bool) -> dict:
    resume = {}
    for cle in essais[0]:
        groupe = [e[cle] for e in essais]
        marches = [e["marche"] for e in groupe]
        resume[cle] = dict(bilan(groupe), effectif=mean(m["effectif"] for m in marches))
    if angles:
        ref = resume["V"]
        for cle in ("sous_44", "sous_29", "support_F"):
            ligne = resume[cle]
            ligne["admissible"] = (
                ligne["p_bord"] - ref["p_bord"] >= 0.10
                and ligne["succes"] - ref["succes"] >= 6
                and min(ligne["rampe_ok"], ligne["constant_ok"]) >= len(essais) - 1
            )
        retenue = next((k for k, v in resume.items() if v.get("admissible")), None)
        return dict(resume=resume, retenue=retenue)
    augmentation = resume["V_vers_F"]["p_bord"] - resume["V"]["p_bord"]
    baisse = resume["F"]["p_bord"] - resume["F_vers_V"]["p_bord"]
    candidat = resume["V_vers_F"]
    gain = candidat["succes"] - resume["V"]["succes"]
    return dict(
        resume=resume, augmentation=augmentation, baisse=baisse, gain=gain,
        effet_bilateral=augmentation >= 0.10 and baisse >= 0.10,
        poursuivre=(gain >= 6 and min(candidat["rampe_ok"], candidat["constant_ok"]) >= len(essais) - 1),
    )


@torch.inference_mode()
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--telecharger", action="store_true", help="Récupérer les poids V4.5 si absents.")
    parser.add_argument("--angles", action="store_true", help="Masquer des tranches angulaires (E009).")
    args = parser.parse_args()
    torch.set_num_threads(2)
    debut = perf_counter()
    with GARDE_VERITE:
        modele = charger_modele(args.telecharger)
        mesures = {}
        for graine in range(40001, 40025):
            mesures[graine] = essai(modele, graine, args.angles)
            print(f"Graine {graine} terminée", flush=True)
    rapport = resumer(list(mesures.values()), args.angles)
    rapport.update(essais=mesures, sha256=SHA256, torch=torch.__version__, seuil=SEUILS[8],
                   verite_open_count=len(GARDE_VERITE.ouvertures), secondes=perf_counter() - debut)
    sortie = Path("runs") / ("E009" if args.angles else "E008") / "poids_vues.json"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps(rapport, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Résultats dans {sortie}")


if __name__ == "__main__":
    main()
