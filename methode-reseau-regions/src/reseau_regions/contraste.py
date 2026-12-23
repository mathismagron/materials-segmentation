"""E005 à E007, sensibilité du réseau gelé à une rupture de rugosité (Q15)."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import urllib.request
from pathlib import Path
from statistics import mean

import numpy as np
import torch
from donnees.evaluation import ari, miou_symetrique

from reseau_regions.garde import GARDE_VERITE, racine_donnees
from reseau_regions.modele import RegionPhysGNN
from reseau_regions.simulateur import _simuler_observations_et_binner
from reseau_regions.solveur import segmenter_regions
from reseau_regions.types import ConfigSolveur, DonneesRegions, TRANCHES_DEFAUT

POIDS = "poids/hybride-unifie/phase4b_l40s_v45/best.pt"
REVISION = "c7cb5f0845e676456cc5a8903990129c07e4890b"
SHA256 = "a815ccf285f5b71a8a95b70f628c182caf9d30f2abb527cda27a6c791aca1c9e"
SEUILS = {1: 0.250, 8: 0.248}  # E004e, mode geo, sans VarPro
ECARTS = (0.05, 0.10, 0.20, 0.40)
BASES = (0.20, 0.50)
COTE = 16


def charger_modele(telecharger: bool) -> RegionPhysGNN:
    chemin = racine_donnees() / POIDS
    if telecharger and not chemin.exists():
        url = f"https://huggingface.co/datasets/Xelema/materials-segmentation/resolve/{REVISION}/{POIDS}"
        with urllib.request.urlopen(url, timeout=120) as reponse:
            contenu = reponse.read()
        if hashlib.sha256(contenu).hexdigest() != SHA256:
            raise ValueError("Empreinte invalide au téléchargement")
        chemin.parent.mkdir(parents=True, exist_ok=True)
        with chemin.open("xb") as fichier:
            fichier.write(contenu)
    with chemin.open("rb") as fichier:
        if hashlib.file_digest(fichier, "sha256").hexdigest() != SHA256:
            raise ValueError("Le fichier local ne correspond pas au réseau V4.5 publié")
        fichier.seek(0)
        etat = torch.load(fichier, map_location="cpu", weights_only=True)
    modele = RegionPhysGNN()
    modele.load_state_dict(etat["model"])
    return modele.eval()


def profil(nom: str, base: float, ecart: float, angle_deg: float = 0.0) -> tuple[torch.Tensor, np.ndarray]:
    """Renvoie alpha pour le rendu et, séparément, les étiquettes pour la notation."""
    x = torch.linspace(0, 1, COTE).repeat(COTE)
    if angle_deg:
        angle = math.radians(angle_deg)
        y = torch.linspace(0, 1, COTE).repeat_interleave(COTE)
        projection = x * math.cos(angle) + y * math.sin(angle)
        x = (projection - projection.min()) / (projection.max() - projection.min())
    droite = x > 0.5
    fraction = {"constant": torch.zeros_like(x), "marche": droite.float(), "rampe": x}[nom]
    verite = droite.numpy().astype(np.int32) if nom == "marche" else np.zeros(len(x), np.int32)
    return (base + ecart * fraction).square(), verite


def dispositif(graine: int, n_led: int = 24) -> dict:
    """Grille de pas 2 mm sur un paraboloïde convexe, caméras et LED fixes dans le monde."""
    gen = torch.Generator().manual_seed(graine)
    n = COTE**2
    indices = torch.arange(n).reshape(COTE, COTE)
    u = torch.cat((indices[:, :-1].flatten(), indices[:-1, :].flatten()))
    v = torch.cat((indices[:, 1:].flatten(), indices[1:, :].flatten()))
    axe = 2 * torch.arange(COTE) - (COTE - 1)
    y, x = (t.flatten().float() for t in torch.meshgrid(axe, axe, indexing="ij"))
    rayon = 35 + 40 * torch.rand((), generator=gen)
    z = -(x.square() + y.square()) / (2 * rayon)
    normales = torch.nn.functional.normalize(torch.stack((x / rayon, y / rayon, torch.ones(n)), 1))

    def couronne(nombre: int, bas: float, haut: float) -> torch.Tensor:
        az = 2 * math.pi * (torch.arange(nombre) / nombre + torch.rand((), generator=gen))
        angle = torch.deg2rad(torch.empty(nombre).uniform_(bas, haut, generator=gen))
        return 500 * torch.stack((angle.sin() * az.cos(), angle.sin() * az.sin(), angle.cos()), 1)

    cameras = torch.cat((torch.tensor([[0., 0., 500.]]), couronne(7, 20, 55)))
    m = n_led
    return dict(
        pts=torch.stack((x, y, z), 1), normals=normales,
        courbure=torch.full((n,), 0.002), poids_px=torch.full((n,), 25.0),
        aretes=torch.stack((u, v), 1), longueurs=torch.full((len(u),), 5.0),
        ao=torch.ones(n), is_cavity=torch.zeros(n, dtype=torch.bool),
        is_metal_r=torch.zeros(n, dtype=torch.bool), f0_r=torch.full((n, 3), 0.04),
        sigma_on_r=torch.zeros(n), beck_mix_r=torch.zeros(n), clearcoat_r=torch.zeros(n),
        alpha_cc_r=torch.ones(n), sheen_r=torch.zeros(n), rho_d=torch.full((n, 3), 0.35),
        rel_params_r=None, has_relief_scene=False, relief_ridge_aniso=0.0,
        cam_pos=cameras, cam_rot=torch.eye(3).expand(len(cameras), 3, 3),  # ignoré si LED fixes
        led_local=couronne(m, 5, 75), led_world_fixed=True, led_mu=torch.ones(m),
        led_i0=torch.full((m,), 30000.), gain_err=torch.exp(0.025 * torch.randn(m, generator=gen)),
        led_tint=torch.ones(3), exp_scale=4.0, seuil_sat_phys=0.9,
        noise_a=1.5e-6, noise_b=3e-3, scatter_rel=0.0,
        normal_noise_r=math.radians(0.5) * torch.randn((n, 3), generator=gen),
        tranches_bornes=torch.tensor(TRANCHES_DEFAUT),
    )


def simuler(scene: dict, alpha: torch.Tensor, vues: int, graine: int) -> DonneesRegions:
    # Réinitialiser le bruit à chaque profil. La vue frontale reste identique à V=1 et V=8.
    entree = _simuler_observations_et_binner(
        **{**scene, "cam_pos": scene["cam_pos"][:vues], "cam_rot": scene["cam_rot"][:vues]},
        alpha_r=alpha, gen=torch.Generator().manual_seed(graine + 100000),
    )
    brut = dict(entree["raw_pool"])
    seuil = float(brut.pop("seuil_sature_brut"))
    sigma = float(brut.pop("sigma_diffus"))
    n = len(alpha)
    return DonneesRegions(
        **{k: t.numpy() for k, t in brut.items() if t is not None},
        n_regions=n, n_tranches=len(TRANCHES_DEFAUT), tranches_bornes_deg=np.array(TRANCHES_DEFAUT),
        aretes=scene["aretes"].numpy(), longueurs_aretes=scene["longueurs"].numpy(),
        albedo_rvb=np.zeros((n, 3)), albedo_lab=np.zeros((n, 3)), gains_led=np.ones(len(scene["led_i0"])),
        sigma_diffus=sigma, meta={"mode_decoupage": "geo", "seuil_sature_brut": seuil},
    )


def mesurer(
    modele: RegionPhysGNN, donnees: DonneesRegions, cfg: ConfigSolveur, verite: np.ndarray,
    *, preds_cache: dict[str, np.ndarray] | None = None,
) -> dict:
    resultat = segmenter_regions(modele, donnees, cfg, preds_cache=preds_cache)
    labels = resultat.labels_regions
    if labels.shape != verite.shape or (labels < 0).any():
        raise ValueError("Couverture incomplète des régions")
    u, v = donnees.aretes.T
    bord = verite[u] != verite[v]
    coupe = labels[u] != labels[v]
    scores = {
        "k": resultat.n_groupes, "k_local": resultat.meta["k_rag1"],
        "ari": ari(labels, verite), "msym": miou_symetrique(labels, verite),
        "fausses_coupes": float(coupe[~bord].mean()),
    }
    if bord.any():
        etroit = donnees.tranches_centres_deg < 15
        observe = (donnees.poids_ang + donnees.compte_sature)[:, :, etroit].sum(axis=(1, 2)) > 0
        scores.update(
            frontiere_observee=float((observe[u] & observe[v])[bord].mean()),
            rappel=float(coupe[bord].mean()),
            p_bord=float(resultat.p_diff_aretes[bord].mean()),
            p_interieur=float(resultat.p_diff_aretes[~bord].mean()),
        )
    return scores


def bilan(essais: list[dict]) -> dict:
    marches = [e["marche"] for e in essais]
    succes = [m["k"] == 2 and m["ari"] >= 0.80 for m in marches]
    rampes = [e["rampe"]["k"] == 1 for e in essais]
    constants = [e["constant"]["k"] == 1 for e in essais]
    return {
        "n": len(essais), "marche_ok": sum(succes), "rampe_ok": sum(rampes),
        "constant_ok": sum(constants),
        "succes": sum(a and b and c for a, b, c in zip(succes, rampes, constants, strict=True)),
        "fusion_locale": sum(m["k_local"] == 1 for m in marches),
        "fusion_finale": sum(m["k"] == 1 for m in marches),
        "sursegmentation": sum(m["k"] > 2 for m in marches),
        **{cle: mean(m[cle] for m in marches) for cle in
           ("ari", "msym", "rappel", "frontiere_observee", "p_bord", "p_interieur", "fausses_coupes")},
    }


def conditions(oblique: bool):
    if oblique:
        # Vérification sur des graines distinctes, sans explorer de nouveaux seuils.
        return range(41001, 41025), (8,), {0.20: (0.10,), 0.50: (0.20, 0.40)}
    return range(40001, 40025), tuple(SEUILS), {base: ECARTS for base in BASES}


@torch.inference_mode()
def campagne(modele: RegionPhysGNN, file_complete: bool, oblique: bool) -> dict:
    graines, nombres_vues, contrastes = conditions(oblique)
    essais = []
    for graine in graines:
        scene = dispositif(graine)
        angles = {"verticale": 0.0}
        if oblique:
            angles["oblique"] = random.Random(graine + 200000).uniform(20.0, 70.0)
        for vues in nombres_vues:
            tau = SEUILS[vues]
            cfg = ConfigSolveur(tau_loc=tau, tau_glob=tau, file_locale_complete=file_complete)
            for base, ecarts in contrastes.items():
                def noter(nom: str, ecart: float, angle: float = 0.0) -> dict:
                    alpha, verite = profil(nom, base, ecart, angle)
                    donnees = simuler(scene, alpha, vues, graine)
                    return mesurer(modele, donnees, cfg, verite)

                constant = noter("constant", 0.0)
                for ecart in ecarts:
                    for orientation, angle in angles.items():
                        essais.append(dict(
                            graine=graine, vues=vues, base=base, ecart=ecart, constant=constant,
                            orientation=orientation, angle_deg=angle,
                            marche=noter("marche", ecart, angle), rampe=noter("rampe", ecart, angle),
                        ))
        print(f"Graine {graine} terminée", flush=True)

    groupes = {}
    for e in essais:
        cle = (e["vues"], e["base"], e["ecart"], e["orientation"])
        groupes.setdefault(cle, []).append(e)
    resume = [
        dict(vues=v, base=b, ecart=d, orientation=o, **bilan(groupe))
        for (v, b, d, o), groupe in groupes.items()
    ]
    return {"resume": resume, "essais": essais}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--telecharger", action="store_true", help="Récupérer les poids publics si absents.")
    variantes = parser.add_mutually_exclusive_group()
    variantes.add_argument("--file-complete", action="store_true", help="Tester la variante E006 de RAG-1.")
    variantes.add_argument("--oblique", action="store_true", help="Comparer les orientations en E007.")
    args = parser.parse_args()
    torch.set_num_threads(2)
    with GARDE_VERITE:
        modele = charger_modele(args.telecharger)
        rapport = campagne(modele, args.file_complete, args.oblique)
    rapport.update(sha256=SHA256, torch=torch.__version__, seuils=SEUILS,
                   verite_open_count=len(GARDE_VERITE.ouvertures))
    rapport["file_locale_complete"] = args.file_complete
    experience = "E007" if args.oblique else "E006" if args.file_complete else "E005"
    sortie = Path("runs") / experience / "contraste.json"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    sortie.write_text(json.dumps(rapport, indent=2, allow_nan=False), encoding="utf-8")
    print(f"Résultats dans {sortie}")


if __name__ == "__main__":
    main()
