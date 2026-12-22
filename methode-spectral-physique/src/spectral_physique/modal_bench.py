"""Orchestrateur Modal CPU (`--profile xelema` uniquement) pour Fast Dev Gate et Full Gate.

Regles strictes :
- CPU uniquement (4 a 8 vCPU, 16 a 32 GiB RAM, 0 GPU).
- Profil Modal autorise : `xelema` exclusivement (`xelemasmurf` et `xelemasmurf2` interdits).
- Plafond dur : 27,00 $ consommes sur `xelema` (verification `modal billing summary` avant/apres).
- Objets strictement fermes (`plate`, `straw_hat`, lot `S30`) refuses.
- ZERO `verite/` envoye ou lu sur Modal : les cartes `.npy`/`.npz` sont rapatriees et notees localement.
- Verification `modal container list --profile xelema` = 0 conteneur residuel apres chaque batch.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal
import io
import json
from pathlib import Path
import subprocess
import time
from typing import Any

import numpy as np

from spectral_physique import eval_runner
from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee

MODAL_PROFILE_AUTORISE = "xelema"
PROFILS_MODAL_INTERDITS = frozenset({"xelemasmurf", "xelemasmurf2"})
VOLUME_NAME = "matseg-spectral-cpu"
BUDGET_PLAFOND_USD = 27.00
DEFAULT_CPU = 4.0
DEFAULT_MEMORY_MIB = 16384
HEAVY_CPU = 8.0
HEAVY_MEMORY_MIB = 32768

SCENES_BANC_POSES_7: tuple[str, ...] = (
    "s01_sphere_coupee",
    "s02a_tache_3",
    "s02b_tache_10",
    "s02c_bande",
    "s03_croisement",
    "s04_facettes",
    "s05_rock",
    "s06b_rugosite_variable",
    "s07_bol",
)
POSES_BANC_POSES: tuple[int, ...] = (0, 10, 20, 30, 40, 50, 60)

SCENES_REALISTES_D4: tuple[str, ...] = (
    "s09_relief",
    "s10_sneaker",
    "s11_camera_cinema",
    "s12_montre",
    "s13_moulin_cafe",
    "s14_polaroid",
    "s15_tore_croisement",
)

SCENES_LOURDES: frozenset[str] = frozenset(
    {"s09_relief", "s10_sneaker", "s15_tore_croisement", "sneakers", "moka_pot", "lego"}
)

ABLATION_SCENES: tuple[tuple[str, str, str], ...] = (
    ("synthetic-cluster", "s09_relief", "d4"),
    ("synthetic-cluster", "s12_montre", "d4"),
    ("synthetic-cluster", "s13_moulin_cafe", "d4"),
    ("synthetic-cluster", "s15_tore_croisement", "d4"),
    ("synthetic", "s03_croisement", "d8"),
    ("synthetic", "s06b_rugosite_variable", "d8"),
    ("martine", "moka_pot", "d8"),
)

ABLATION_VARIANTES: dict[str, dict[str, Any]] = {
    "sans_relief": {
        "n_vues": 8,
        "config_descripteurs": None,
        "config_solveur": {"activer_relief": False},
    },
    "sans_q15_1b": {
        "n_vues": 8,
        "config_descripteurs": None,
        "config_solveur": {"activer_q15_1b": False},
    },
    "sans_dirichlet_v1": {
        "n_vues": 1,
        "config_descripteurs": None,
        "config_solveur": {"activer_dirichlet": False},
    },
}


@dataclass(frozen=True)
class TacheBench:
    """Description d'une execution de segmentation CPU a lancer sur Modal."""

    cle: str
    jeu: str
    objet: str
    tier: str
    pose_cible: int = 0
    n_vues: int = 8
    recoloration_exr: str | None = None
    cpu: float = DEFAULT_CPU
    memory_mib: int = DEFAULT_MEMORY_MIB
    groupe: str = "principal"
    sous_verre: bool = False
    ablation: str | None = None
    config_solveur: dict[str, Any] | None = None
    config_descripteurs: dict[str, Any] | None = None

    def verifier(self) -> None:
        verifier_scene_autorisee(self.jeu)
        verifier_scene_autorisee(self.objet)
        if self.recoloration_exr is not None and self.recoloration_exr not in eval_runner.MODES_EXR_V1:
            raise ValueError(f"Mode recoloration invalide : {self.recoloration_exr!r}")
        if self.ablation is not None and self.ablation not in ABLATION_VARIANTES:
            raise ValueError(f"Variante ablation invalide : {self.ablation!r}")
        if not (4.0 <= self.cpu <= 8.0):
            raise ValueError(f"CPU hors plage autorisee [4, 8] : {self.cpu}")
        if not (16384 <= self.memory_mib <= 32768):
            raise ValueError(f"RAM hors plage autorisee [16384, 32768] MiB : {self.memory_mib}")

    def vers_dict(self) -> dict[str, Any]:
        return {
            "cle": self.cle,
            "jeu": self.jeu,
            "objet": self.objet,
            "tier": self.tier,
            "pose_cible": self.pose_cible,
            "n_vues": self.n_vues,
            "recoloration_exr": self.recoloration_exr,
            "cpu": self.cpu,
            "memory_mib": self.memory_mib,
            "groupe": self.groupe,
            "sous_verre": self.sous_verre,
            "ablation": self.ablation,
            "config_solveur": self.config_solveur,
            "config_descripteurs": self.config_descripteurs,
        }


def _ressources(objet: str, tier: str) -> tuple[float, int]:
    if objet in SCENES_LOURDES and tier == "d4":
        return HEAVY_CPU, HEAVY_MEMORY_MIB
    if objet in ("s10_sneaker", "sneakers", "lego"):
        return HEAVY_CPU, HEAVY_MEMORY_MIB
    return DEFAULT_CPU, DEFAULT_MEMORY_MIB


def _verifier_profil_modal(profile: str) -> None:
    p = profile.strip().lower()
    if p in PROFILS_MODAL_INTERDITS or p != MODAL_PROFILE_AUTORISE:
        raise PermissionError(
            f"Profil Modal interdit : {profile!r}. Seul {MODAL_PROFILE_AUTORISE!r} est autorise."
        )


def construire_specs_calibration() -> list[dict[str, Any]]:
    """Specs strictement autorisees pour la calibration hors banc (rock + 2 spheres)."""
    from spectral_physique.calibration import verifier_scene_calibration

    specs = [
        {"nom": "rock", "jeu": "martine", "objet": "rock", "tier": "d8", "pose_cible": 0},
        {"nom": "sphere_lambertian", "jeu": "martine", "objet": "sphere_lambertian", "tier": "d4", "pose_cible": 0},
        {"nom": "sphere_specular", "jeu": "martine", "objet": "sphere_specular", "tier": "d4", "pose_cible": 0},
    ]
    for s in specs:
        verifier_scene_calibration(s["nom"])
        verifier_scene_autorisee(s["jeu"])
        verifier_scene_autorisee(s["objet"])
    return specs


def _ajouter_taches_exr_v1(taches: list[TacheBench], jeu: str, objet: str, tier: str) -> None:
    cpu, mem = _ressources(objet, tier)
    for mode in eval_runner.MODES_EXR_V1:
        t = TacheBench(
            cle=f"{objet}_{tier}_v8_p0_exrv1_{mode}",
            jeu=jeu,
            objet=objet,
            tier=tier,
            pose_cible=0,
            n_vues=8,
            recoloration_exr=mode,
            cpu=cpu,
            memory_mib=mem,
            groupe=f"exr_v1_{objet}",
        )
        t.verifier()
        taches.append(t)


def construire_taches_fast_dev_gate() -> list[TacheBench]:
    """Fast Dev Gate : temoins hors banc + pieges Tier 0 (`exr_v1` s03/s15) + scenes cles."""
    base: list[tuple[str, str, str, str]] = [
        ("martine", "rock", "d8", "homogene"),
        ("martine", "sphere_lambertian", "d4", "sphere"),
        ("martine", "sphere_specular", "d4", "sphere"),
        ("synthetic", "s04_facettes", "d8", "homogene"),
        ("synthetic", "s06b_rugosite_variable", "d8", "homogene"),
        ("synthetic", "s03_croisement", "d8", "fast_dev"),
        ("martine", "moka_pot", "d8", "fast_dev"),
        ("synthetic-cluster", "s09_relief", "d4", "fast_dev"),
        ("synthetic-cluster", "s12_montre", "d4", "fast_dev"),
        ("synthetic-cluster", "s15_tore_croisement", "d4", "fast_dev"),
    ]
    taches: list[TacheBench] = []
    for jeu, objet, tier, groupe in base:
        cpu, mem = _ressources(objet, tier)
        t = TacheBench(
            cle=f"{objet}_{tier}_v8_p0",
            jeu=jeu,
            objet=objet,
            tier=tier,
            pose_cible=0,
            n_vues=8,
            cpu=cpu,
            memory_mib=mem,
            groupe=groupe,
        )
        t.verifier()
        taches.append(t)
    _ajouter_taches_exr_v1(taches, "synthetic", "s03_croisement", "d8")
    _ajouter_taches_exr_v1(taches, "synthetic-cluster", "s15_tore_croisement", "d4")
    return taches


def construire_taches_ablation() -> list[TacheBench]:
    """Taches d'ablation (7 scenes x 3 variantes : `sans_relief`, `sans_q15_1b`, `sans_dirichlet_v1`)."""
    taches: list[TacheBench] = []
    for variante, cfg in ABLATION_VARIANTES.items():
        n_vues = int(cfg["n_vues"])
        cfg_solv = cfg["config_solveur"]
        cfg_desc = cfg["config_descripteurs"]
        for jeu, objet, tier in ABLATION_SCENES:
            cpu, mem = _ressources(objet, tier)
            t = TacheBench(
                cle=f"{objet}_{tier}_v{n_vues}_p0_abl_{variante}",
                jeu=jeu,
                objet=objet,
                tier=tier,
                pose_cible=0,
                n_vues=n_vues,
                cpu=cpu,
                memory_mib=mem,
                groupe=f"ablation_{variante}",
                ablation=variante,
                config_solveur=dict(cfg_solv) if cfg_solv is not None else None,
                config_descripteurs=dict(cfg_desc) if cfg_desc is not None else None,
            )
            t.verifier()
            taches.append(t)
    return taches


def _construire_taches_mode(mode: str) -> list[TacheBench]:
    if mode == "fast-dev":
        return construire_taches_fast_dev_gate()
    if mode == "full":
        return construire_taches_full_gate()
    if mode == "ablation":
        return construire_taches_ablation()
    raise ValueError(f"Mode inconnu : {mode!r} (attendu 'fast-dev', 'full' ou 'ablation')")


def filtrer_taches_reprise(
    taches: list[TacheBench], pred_dir: Path
) -> tuple[list[TacheBench], list[TacheBench]]:
    """Separe les taches a executer de celles deja en cache propre (`verite_open_count == 0`)."""
    a_lancer: list[TacheBench] = []
    ignorees: list[TacheBench] = []
    for t in taches:
        t.verifier()
        npz_path = pred_dir / f"{t.cle}.npz"
        if not npz_path.is_file():
            a_lancer.append(t)
            continue
        try:
            with np.load(npz_path) as z:
                if "carte_labels" not in z or "masque" not in z or "meta_json" not in z:
                    a_lancer.append(t)
                    continue
                meta = json.loads(str(z["meta_json"].item()))
        except Exception:
            a_lancer.append(t)
            continue
        if "verite_open_count" not in meta:
            a_lancer.append(t)
            continue
        if int(meta["verite_open_count"]) != 0:
            raise RuntimeError(
                f"Audit anti-triche echoue dans le cache reprise pour {t.cle} : verite_open_count != 0"
            )
        ignorees.append(t)
    return a_lancer, ignorees


def construire_taches_full_gate() -> list[TacheBench]:
    """Full Gate : Fast Dev Gate + moka_pot multi-poses + banc_poses + s09..s15 V=8/V=1 + sneakers + Tier 2."""
    taches = list(construire_taches_fast_dev_gate())
    cles_vues = {t.cle for t in taches}

    def _ajouter(t: TacheBench) -> None:
        t.verifier()
        if t.cle not in cles_vues:
            cles_vues.add(t.cle)
            taches.append(t)

    # moka_pot multi-poses (d8, V=8)
    for pose in POSES_BANC_POSES:
        cpu, mem = _ressources("moka_pot", "d8")
        _ajouter(
            TacheBench(
                cle=f"moka_pot_d8_v8_p{pose}",
                jeu="martine",
                objet="moka_pot",
                tier="d8",
                pose_cible=pose,
                n_vues=8,
                cpu=cpu,
                memory_mib=mem,
                groupe="moka_multipose",
            )
        )

    # banc_poses (7 poses, 9 scenes d8 + s06a_reflets p0 = 43 cas multi + temoins, V=8 et V=1)
    for n_vues in (8, 1):
        for objet in SCENES_BANC_POSES_7:
            cpu, mem = _ressources(objet, "d8")
            for pose in POSES_BANC_POSES:
                _ajouter(
                    TacheBench(
                        cle=f"{objet}_d8_v{n_vues}_p{pose}",
                        jeu="synthetic",
                        objet=objet,
                        tier="d8",
                        pose_cible=pose,
                        n_vues=n_vues,
                        cpu=cpu,
                        memory_mib=mem,
                        groupe=f"banc_poses_v{n_vues}",
                    )
                )
        for jeu, objet, tier in (
            ("synthetic", "s06a_reflets", "d8"),
            ("martine", "moka_pot", "d8"),
            ("martine", "rock", "d8"),
            ("martine", "sphere_lambertian", "d4"),
            ("martine", "sphere_specular", "d4"),
        ):
            cpu, mem = _ressources(objet, tier)
            _ajouter(
                TacheBench(
                    cle=f"{objet}_{tier}_v{n_vues}_p0",
                    jeu=jeu,
                    objet=objet,
                    tier=tier,
                    pose_cible=0,
                    n_vues=n_vues,
                    cpu=cpu,
                    memory_mib=mem,
                    groupe=f"banc_poses_v{n_vues}",
                )
            )

    # s09..s15 complet (d4, V=8 et V=1, pose 0)
    for n_vues in (8, 1):
        for objet in SCENES_REALISTES_D4:
            cpu, mem = _ressources(objet, "d4")
            _ajouter(
                TacheBench(
                    cle=f"{objet}_d4_v{n_vues}_p0",
                    jeu="synthetic-cluster",
                    objet=objet,
                    tier="d4",
                    pose_cible=0,
                    n_vues=n_vues,
                    cpu=cpu,
                    memory_mib=mem,
                    groupe=f"realistes_v{n_vues}",
                )
            )

    # sneakers d4 V=8
    cpu_sn, mem_sn = _ressources("sneakers", "d4")
    _ajouter(
        TacheBench(
            cle="sneakers_d4_v8_p0",
            jeu="martine",
            objet="sneakers",
            tier="d4",
            pose_cible=0,
            n_vues=8,
            cpu=cpu_sn,
            memory_mib=mem_sn,
            groupe="martine_d4",
        )
    )

    # Diagnostics Tier 2 : lego d8/d4 + verre pose 24 (s11, s12, s14)
    for tier in ("d8", "d4"):
        cpu_l, mem_l = _ressources("lego", tier)
        _ajouter(
            TacheBench(
                cle=f"lego_{tier}_v8_p0",
                jeu="martine",
                objet="lego",
                tier=tier,
                pose_cible=0,
                n_vues=8,
                cpu=cpu_l,
                memory_mib=mem_l,
                groupe="tier2_lego",
            )
        )
    for objet in eval_runner.SCENES_VERRE:
        cpu_v, mem_v = _ressources(objet, "d4")
        _ajouter(
            TacheBench(
                cle=f"{objet}_d4_v8_p{eval_runner.POSE_VERRE}",
                jeu="synthetic-cluster",
                objet=objet,
                tier="d4",
                pose_cible=eval_runner.POSE_VERRE,
                n_vues=8,
                cpu=cpu_v,
                memory_mib=mem_v,
                groupe="tier2_verre_p24",
                sous_verre=True,
            )
        )

    return taches


def construire_taches_ablation() -> list[TacheBench]:
    """Taches d'ablation (7 scenes x 3 variantes : `sans_relief`, `sans_q15_1b`, `sans_dirichlet_v1`)."""
    taches: list[TacheBench] = []
    for variante, cfg in ABLATION_VARIANTES.items():
        n_vues = int(cfg["n_vues"])
        cfg_solv = cfg["config_solveur"]
        cfg_desc = cfg["config_descripteurs"]
        for jeu, objet, tier in ABLATION_SCENES:
            cpu, mem = _ressources(objet, tier)
            t = TacheBench(
                cle=f"{objet}_{tier}_v{n_vues}_p0_abl_{variante}",
                jeu=jeu,
                objet=objet,
                tier=tier,
                pose_cible=0,
                n_vues=n_vues,
                cpu=cpu,
                memory_mib=mem,
                groupe=f"ablation_{variante}",
                ablation=variante,
                config_solveur=dict(cfg_solv) if cfg_solv is not None else None,
                config_descripteurs=dict(cfg_desc) if cfg_desc is not None else None,
            )
            t.verifier()
            taches.append(t)
    return taches


def _construire_taches_mode(mode: str) -> list[TacheBench]:
    if mode == "fast-dev":
        return construire_taches_fast_dev_gate()
    if mode == "full":
        return construire_taches_full_gate()
    if mode == "ablation":
        return construire_taches_ablation()
    raise ValueError(f"Mode inconnu : {mode!r} (attendu 'fast-dev', 'full' ou 'ablation')")


def filtrer_taches_reprise(
    taches: list[TacheBench], pred_dir: Path
) -> tuple[list[TacheBench], list[TacheBench]]:
    """Separe les taches a executer de celles deja en cache propre (`verite_open_count == 0`)."""
    a_lancer: list[TacheBench] = []
    ignorees: list[TacheBench] = []
    for t in taches:
        t.verifier()
        npz_path = pred_dir / f"{t.cle}.npz"
        if not npz_path.is_file():
            a_lancer.append(t)
            continue
        try:
            with np.load(npz_path) as z:
                if "carte_labels" not in z or "masque" not in z or "meta_json" not in z:
                    a_lancer.append(t)
                    continue
                meta = json.loads(str(z["meta_json"].item()))
        except Exception:
            a_lancer.append(t)
            continue
        if "verite_open_count" not in meta:
            a_lancer.append(t)
            continue
        if int(meta["verite_open_count"]) != 0:
            raise RuntimeError(
                f"Audit anti-triche echoue dans le cache reprise pour {t.cle} : verite_open_count != 0"
            )
        ignorees.append(t)
    return a_lancer, ignorees


def lire_billing_xelema(profile: str = MODAL_PROFILE_AUTORISE) -> dict[str, Any]:
    """Interroge `modal billing summary --profile xelema --json` et extrait le cout consomme."""
    _verifier_profil_modal(profile)
    proc = subprocess.run(
        ["modal", "billing", "summary", "--profile", profile, "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    debut = proc.stdout.find("{")
    fin = proc.stdout.rfind("}")
    if debut < 0 or fin <= debut:
        raise RuntimeError(f"Sortie JSON billing invalide : {proc.stdout!r}")
    data = json.loads(proc.stdout[debut : fin + 1])
    credits_raw = Decimal(str(data.get("adjustments", {}).get("credits", "0")))
    credits_consommes = float(abs(credits_raw))
    metered_cost = float(Decimal(str(data.get("metered_cost", "0"))))
    return {
        "profile": profile,
        "credits_consommes_usd": credits_consommes,
        "metered_cost_usd": metered_cost,
        "raw": data,
    }


def verifier_billing_xelema(
    profile: str = MODAL_PROFILE_AUTORISE,
    plafond_usd: float = BUDGET_PLAFOND_USD,
) -> dict[str, Any]:
    """Verifie que le cout consomme sur `xelema` reste strictement sous `plafond_usd`."""
    etat = lire_billing_xelema(profile)
    if etat["credits_consommes_usd"] >= plafond_usd:
        raise RuntimeError(
            f"Plafond Modal atteint sur {profile} : {etat['credits_consommes_usd']:.2f} $ >= {plafond_usd:.2f} $"
        )
    return etat


def verifier_zero_conteneurs(profile: str = MODAL_PROFILE_AUTORISE) -> int:
    """Verifie `modal container list --profile xelema` et retourne le nombre de conteneurs actifs."""
    _verifier_profil_modal(profile)
    proc = subprocess.run(
        ["modal", "container", "list", "--profile", profile, "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0 and proc.stdout.strip():
        debut = proc.stdout.find("[")
        fin = proc.stdout.rfind("]")
        if debut >= 0 and fin >= debut:
            conteneurs = json.loads(proc.stdout[debut : fin + 1])
            return len(conteneurs)
    proc_txt = subprocess.run(
        ["modal", "container", "list", "--profile", profile],
        capture_output=True,
        text=True,
        check=True,
    )
    lignes = [
        ln
        for ln in proc_txt.stdout.splitlines()
        if ln.strip().startswith("│ ta-") or ln.strip().startswith("| ta-")
    ]
    return len(lignes)


def _sauvegarder_prediction_locale(
    pred_dir: Path,
    cle: str,
    carte_labels: np.ndarray,
    masque: np.ndarray,
    meta: dict[str, Any],
) -> tuple[Path, Path]:
    pred_dir.mkdir(parents=True, exist_ok=True)
    npy_path = pred_dir / f"{cle}.npy"
    npz_path = pred_dir / f"{cle}.npz"
    np.save(npy_path, np.asarray(carte_labels, dtype=np.int32))
    np.savez_compressed(
        npz_path,
        carte_labels=np.asarray(carte_labels, dtype=np.int32),
        masque=np.asarray(masque, dtype=bool),
        meta_json=json.dumps(meta, ensure_ascii=False),
    )
    return npy_path, npz_path


def noter_predictions_locales(
    taches: list[TacheBench],
    pred_dir: Path,
    out_dir: Path,
    *,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """Note localement toutes les cartes `.npz` predites (seule etape lisant `verite/`)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    fig_dir = out_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    scores: list[dict[str, Any]] = []
    double_verre: dict[str, dict[str, Any]] = {}
    par_cle: dict[str, tuple[np.ndarray, np.ndarray, dict[str, Any], np.ndarray | None]] = {}

    for t in taches:
        t.verifier()
        npz_path = pred_dir / f"{t.cle}.npz"
        if not npz_path.is_file():
            continue
        with np.load(npz_path) as z:
            carte = z["carte_labels"].astype(np.int32)
            masque = z["masque"].astype(bool)
            meta = json.loads(str(z["meta_json"].item())) if "meta_json" in z else {}
        if int(meta.get("verite_open_count", 0)) != 0:
            raise RuntimeError(f"Audit anti-triche echoue pour {t.cle} : verite_open_count != 0")

        try:
            gt, gt_meta = eval_runner.charger_gt_pose(
                t.jeu, t.objet, tier=t.tier, pose=t.pose_cible, data_root=data_root
            )
        except FileNotFoundError:
            par_cle[t.cle] = (carte, masque, meta, None)
            continue

        ev = eval_runner.evaluer_carte(
            carte,
            masque,
            gt,
            objet=t.objet,
            verite_open_count=int(meta.get("verite_open_count", 0)),
            duree_s=meta.get("duree_s"),
        )
        ev["cle"] = t.cle
        ev["groupe"] = t.groupe
        ev["tier"] = t.tier
        ev["pose_cible"] = t.pose_cible
        ev["n_vues"] = t.n_vues
        ev["recoloration_exr"] = t.recoloration_exr
        ev["ablation"] = t.ablation
        ev["materiaux_version"] = gt_meta.get("materiaux_version")
        par_cle[t.cle] = (carte, masque, meta, gt)
        if t.recoloration_exr is None and not t.sous_verre:
            scores.append(ev)

        if t.sous_verre and t.objet in eval_runner.SCENES_VERRE:
            try:
                gt_sv, _ = eval_runner.charger_gt_pose(
                    t.jeu,
                    t.objet,
                    tier=t.tier,
                    pose=t.pose_cible,
                    sous_verre=True,
                    data_root=data_root,
                )
                double_verre[t.objet] = eval_runner.evaluer_double_notation_verre(
                    carte,
                    masque,
                    gt,
                    gt_sv,
                    objet=t.objet,
                    verite_open_count=int(meta.get("verite_open_count", 0)),
                    duree_s=meta.get("duree_s"),
                )
                eval_runner.generer_planche_scene(
                    fig_dir / f"{t.objet}_p{t.pose_cible}_verre.png",
                    f"{t.objet} ({t.tier}, V={t.n_vues}, p{t.pose_cible}) - verre",
                    None,
                    gt,
                    carte,
                    masque,
                    metriques=double_verre[t.objet]["surface"],
                    gt_sous_verre=gt_sv,
                )
            except FileNotFoundError:
                pass

    # Controles exr_v1 sur s03_croisement (d8) et s15_tore_croisement (d4).
    controles_exr_v1: dict[str, dict[str, Any]] = {}
    for objet, tier in (("s03_croisement", "d8"), ("s15_tore_croisement", "d4")):
        cle_orig = f"{objet}_{tier}_v8_p0"
        if cle_orig not in par_cle:
            continue
        carte_orig, masque_orig, meta_orig, gt_orig = par_cle[cle_orig]
        if gt_orig is None:
            continue
        cartes_modes: dict[str, np.ndarray] = {}
        vocs: dict[str, int] = {}
        deltas_rel: dict[str, float] = {}
        for mode in eval_runner.MODES_EXR_V1:
            cle_m = f"{objet}_{tier}_v8_p0_exrv1_{mode}"
            if cle_m in par_cle:
                cm, _, mm, _ = par_cle[cle_m]
                cartes_modes[mode] = cm
                vocs[mode] = int(mm.get("verite_open_count", 0))
                if mm.get("recol_delta_rel") is not None:
                    deltas_rel[mode] = float(mm["recol_delta_rel"])
        if len(cartes_modes) == len(eval_runner.MODES_EXR_V1):
            bilan = eval_runner.evaluer_comparaison_exr_v1(
                carte_orig,
                cartes_modes,
                masque_orig,
                gt_orig,
                objet,
                k_attendu=3,
                verite_open_count_orig=int(meta_orig.get("verite_open_count", 0)),
                verite_open_counts=vocs,
                recol_deltas_rel=deltas_rel,
            )
            controles_exr_v1[objet] = bilan
            eval_runner.generer_planche_exr_v1(
                fig_dir / f"{objet}_exr_v1.png",
                f"Controle exr_v1 - {objet} ({tier}, V=8, p0)",
                None,
                gt_orig,
                carte_orig,
                cartes_modes,
                masque_orig,
                bilan,
            )

    # Planches scenes principales + lego diagnostic Tier 2.
    for ev in scores:
        cle = ev["cle"]
        if cle in par_cle and ev["objet"] != "lego":
            carte, masque, _, gt = par_cle[cle]
            eval_runner.generer_planche_scene(
                fig_dir / f"{cle}.png",
                f"{ev['objet']} ({ev['tier']}, V={ev['n_vues']}, p{ev['pose_cible']})",
                None,
                gt,
                carte,
                masque,
                metriques=ev,
            )
    if "lego_d8_v8_p0" in par_cle or "lego_d4_v8_p0" in par_cle:
        c8, m8, _, gt8 = par_cle.get("lego_d8_v8_p0", (None, None, {}, None))
        c4, m4, _, gt4 = par_cle.get("lego_d4_v8_p0", (None, None, {}, None))
        ev8 = next((s for s in scores if s["cle"] == "lego_d8_v8_p0"), None)
        ev4 = next((s for s in scores if s["cle"] == "lego_d4_v8_p0"), None)
        eval_runner.generer_planche_lego(
            fig_dir / "lego_diagnostic_d8_d4.png",
            "Diagnostic Tier 2 - lego (d8 vs d4, V=8, p0)",
            None,
            gt8 if gt8 is not None else gt4,
            c8,
            c4,
            masque_d8=m8,
            masque_d4=m4,
            metriques_d8=ev8,
            metriques_d4=ev4,
        )

    synthese = eval_runner.aggreger_resultats(scores)
    sous_agregats = eval_runner.calculer_sous_agregats(scores)
    ablations: dict[str, dict[str, Any]] = {}
    for var in ABLATION_VARIANTES:
        sous = [s for s in scores if s.get("ablation") == var]
        if sous:
            ablations[var] = eval_runner.aggreger_resultats(sous)
    eval_runner.generer_dashboard(
        fig_dir / "DASHBOARD.png",
        f"spectral-physique - {out_dir.name}",
        scores,
        synthese=synthese,
        sous_agregats=sous_agregats,
        controles_exr_v1=controles_exr_v1,
    )
    rapport: dict[str, Any] = {
        "synthese": synthese,
        "sous_agregats": sous_agregats,
        "controles_exr_v1": controles_exr_v1,
        "double_notation_verre": double_verre,
        "scenes": scores,
    }
    if ablations:
        rapport["ablations"] = ablations
    eval_runner.ecrire_json(out_dir / "resultats.json", rapport)
    return rapport


def lancer_batch_modal(
    mode: str,
    run_id: str,
    *,
    profile: str = MODAL_PROFILE_AUTORISE,
    plafond_usd: float = BUDGET_PLAFOND_USD,
    cal_json: Path | None = None,
    cal_vues: int = 8,
    sortie_racine: Path = Path("runs"),
    reprendre: bool = False,
) -> dict[str, Any]:
    """Execute un batch Modal CPU `xelema` (aucun GPU, aucune `verite/` envoyee)."""
    _verifier_profil_modal(profile)
    taches = _construire_taches_mode(mode)
    out_dir = sortie_racine / run_id
    pred_dir = out_dir / "predictions"
    pred_dir.mkdir(parents=True, exist_ok=True)

    if reprendre:
        taches_a_executer, taches_reprises = filtrer_taches_reprise(taches, pred_dir)
        print(
            f"[bench] Reprise active : {len(taches_reprises)} taches en cache propres ignorees, "
            f"{len(taches_a_executer)} restantes.",
            flush=True,
        )
    else:
        taches_a_executer = list(taches)
        taches_reprises = []

    cal_path_reprise = out_dir / "calibration.json"
    if cal_json is None and reprendre and cal_path_reprise.is_file():
        cal_json = cal_path_reprise
    calibration_cfg = json.loads(cal_json.read_text(encoding="utf-8")) if cal_json else None
    cal_meta: dict[str, Any] = {
        "source": str(cal_json) if cal_json else "modal_hors_banc",
        "verite_open_count": 0,
        "duree_s": None,
    }

    if not taches_a_executer and calibration_cfg is not None:
        billing_avant = verifier_billing_xelema(profile, plafond_usd=plafond_usd)
        n_conteneurs = verifier_zero_conteneurs(profile)
        billing_apres = billing_avant
        rapport = noter_predictions_locales(taches, pred_dir, out_dir)
        rapport["calibration"] = cal_meta
        rapport["modal"] = {
            "profile": profile,
            "volume": VOLUME_NAME,
            "mode": mode,
            "gpu": None,
            "n_taches": len(taches),
            "n_taches_reprises": len(taches_reprises),
            "n_taches_executees": 0,
            "billing_avant": billing_avant,
            "billing_apres": billing_apres,
            "delta_credits_usd": 0.0,
            "conteneurs_residuels": int(n_conteneurs),
        }
        eval_runner.ecrire_json(out_dir / "resultats.json", rapport)
        return rapport

    billing_avant = verifier_billing_xelema(profile, plafond_usd=plafond_usd)

    import modal  # Import paresseux : garde `eval_runner` et les tests 100 % hors Modal.

    racine_methode = Path(__file__).resolve().parents[2]
    racine_depot = racine_methode.parent

    image = (
        modal.Image.debian_slim(python_version="3.13")
        .pip_install(
            "numpy>=1.26",
            "scipy>=1.11",
            "scikit-learn>=1.4",
            "scikit-image>=0.22",
            "trimesh>=4.0",
            "embreex>=2.17",
            "openexr>=3.2",
            "pillow>=10.0",
            "matplotlib>=3.8",
        )
        .add_local_dir(str(racine_methode / "src"), remote_path="/app/src", ignore=["**/__pycache__", "**/*.pyc"])
        .add_local_dir(str(racine_depot / "donnees" / "donnees"), remote_path="/app/donnees", ignore=["**/__pycache__", "**/*.pyc"])
    )
    volume = modal.Volume.from_name(VOLUME_NAME)
    app = modal.App(f"matseg-spectral-bench-{run_id}")

    def _exec_tache_body(tache_dict: dict[str, Any], calibration_cfg: dict[str, Any] | None) -> dict[str, Any]:
        import inspect
        import io as _io
        import os
        import sys
        import time as _time

        import numpy as _np

        sys.path.insert(0, "/app/src")
        sys.path.insert(0, "/app")
        os.environ["MATERIALS_SEG_DATA"] = "/data"
        os.environ["OMP_NUM_THREADS"] = str(int(tache_dict["cpu"]))
        os.environ["OPENBLAS_NUM_THREADS"] = str(int(tache_dict["cpu"]))
        os.environ["MKL_NUM_THREADS"] = str(int(tache_dict["cpu"]))

        from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee
        from spectral_physique import pipeline as sp_pipeline

        verifier_scene_autorisee(tache_dict["jeu"])
        verifier_scene_autorisee(tache_dict["objet"])

        kwargs_seg: dict[str, Any] = {
            "jeu": tache_dict["jeu"],
            "objet": tache_dict["objet"],
            "tier": tache_dict["tier"],
            "pose_cible": int(tache_dict["pose_cible"]),
            "n_vues": int(tache_dict["n_vues"]),
            "recoloration_exr": tache_dict.get("recoloration_exr"),
            "calibration": calibration_cfg,
        }
        sig = inspect.signature(sp_pipeline.segmenter_scene_spec)
        accepte_var_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )
        for nom_kw in ("config_solveur", "config_descripteurs"):
            val_kw = tache_dict.get(nom_kw)
            if val_kw is None:
                continue
            if nom_kw in sig.parameters or accepte_var_kw:
                kwargs_seg[nom_kw] = val_kw
            else:
                raise RuntimeError(
                    f"`pipeline.segmenter_scene_spec` ne supporte pas encore `{nom_kw}` "
                    f"(requis pour l'ablation {tache_dict.get('ablation')!r})."
                )

        t0 = _time.perf_counter()
        with GARDE_VERITE:
            GARDE_VERITE.reset()
            res = sp_pipeline.segmenter_scene_spec(**kwargs_seg)
            voc = GARDE_VERITE.verite_open_count
            if voc != 0:
                raise RuntimeError(f"Lecture de verite interdite sur Modal : {GARDE_VERITE.chemins_bloques}")

        duree_s = _time.perf_counter() - t0
        buf = _io.BytesIO()
        _np.savez_compressed(
            buf,
            carte_labels=_np.asarray(res.carte_labels, dtype=_np.int32),
            masque=_np.asarray(res.masque, dtype=bool),
        )
        meta = {
            "cle": tache_dict["cle"],
            "ablation": tache_dict.get("ablation"),
            "k_pred": int(res.k_pred),
            "couverture_masque": float(res.couverture_masque),
            "verite_open_count": int(voc),
            "duree_s": float(duree_s),
            "recol_delta_rel": res.diagnostics.get("recol_delta_rel"),
        }
        print(
            f"[modal] {meta['cle']} K={meta['k_pred']} Q16={meta['couverture_masque']:.4f} "
            f"verite={meta['verite_open_count']} {meta['duree_s']:.1f}s",
            flush=True,
        )
        return {"npz_bytes": buf.getvalue(), "meta": meta}

    def _exec_calibration_body(specs: list[dict[str, Any]], n_vues: int) -> dict[str, Any]:
        from dataclasses import asdict
        import os
        import sys
        import time as _time

        sys.path.insert(0, "/app/src")
        sys.path.insert(0, "/app")
        os.environ["MATERIALS_SEG_DATA"] = "/data"
        os.environ["OMP_NUM_THREADS"] = "4"
        os.environ["OPENBLAS_NUM_THREADS"] = "4"
        os.environ["MKL_NUM_THREADS"] = "4"

        from spectral_physique import calibration as sp_cal
        from spectral_physique import pipeline as sp_pipeline
        from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee

        for s in specs:
            sp_cal.verifier_scene_calibration(s["nom"])
            verifier_scene_autorisee(s["jeu"])
            verifier_scene_autorisee(s["objet"])

        specs_tuples = [(s["jeu"], s["objet"], s["tier"]) for s in specs]

        t0 = _time.perf_counter()
        with GARDE_VERITE:
            GARDE_VERITE.reset()
            if hasattr(sp_pipeline, "calibrer_depuis_specs"):
                cal_obj = sp_pipeline.calibrer_depuis_specs(specs_tuples, n_vues=int(n_vues))
            elif hasattr(sp_pipeline, "calibrer_hors_banc_spec"):
                cal_obj = sp_pipeline.calibrer_hors_banc_spec(specs_tuples, n_vues=int(n_vues))
            else:
                raise RuntimeError("`calibrer_depuis_specs` absent dans `spectral_physique.pipeline`.")
            voc = GARDE_VERITE.verite_open_count
            if voc != 0:
                raise RuntimeError(
                    f"Lecture de verite interdite pendant la calibration Modal : {GARDE_VERITE.chemins_bloques}"
                )

        cal_dict = cal_obj if isinstance(cal_obj, dict) else asdict(cal_obj)
        print(
            f"[modal] calibration hors banc ok ({len(specs_tuples)} refs, n_vues={n_vues}) "
            f"verite={voc} {float(_time.perf_counter() - t0):.1f}s",
            flush=True,
        )
        return {
            "calibration": cal_dict,
            "verite_open_count": int(voc),
            "duree_s": float(_time.perf_counter() - t0),
        }

    exec_cal = app.function(
        name="exec_cal",
        image=image,
        volumes={"/data": volume},
        cpu=DEFAULT_CPU,
        memory=HEAVY_MEMORY_MIB,
        timeout=3600,
        serialized=True,
    )(_exec_calibration_body)

    exec_std = app.function(
        name="exec_std",
        image=image,
        volumes={"/data": volume},
        cpu=DEFAULT_CPU,
        memory=DEFAULT_MEMORY_MIB,
        timeout=3600,
        serialized=True,
    )(_exec_tache_body)

    exec_heavy = app.function(
        name="exec_heavy",
        image=image,
        volumes={"/data": volume},
        cpu=HEAVY_CPU,
        memory=HEAVY_MEMORY_MIB,
        timeout=5400,
        serialized=True,
    )(_exec_tache_body)

    taches_std = [t for t in taches_a_executer if t.cpu <= DEFAULT_CPU and t.memory_mib <= DEFAULT_MEMORY_MIB]
    taches_heavy = [t for t in taches_a_executer if t not in taches_std]

    try:
        with app.run():
            if calibration_cfg is None:
                print(f"[bench] Lancement calibration hors banc Modal (n_vues={cal_vues})...", flush=True)
                cal_out = exec_cal.remote(construire_specs_calibration(), int(cal_vues))
                calibration_cfg = cal_out["calibration"]
                cal_meta["verite_open_count"] = int(cal_out["verite_open_count"])
                cal_meta["duree_s"] = float(cal_out["duree_s"])
                eval_runner.ecrire_json(out_dir / "calibration.json", calibration_cfg)
                print(
                    f"[bench] Calibration sauvegardee ({cal_meta['duree_s']:.1f}s, "
                    f"verite={cal_meta['verite_open_count']})",
                    flush=True,
                )
                if cal_meta["verite_open_count"] != 0:
                    raise RuntimeError("Audit anti-triche echoue pendant la calibration Modal")
            if taches_std:
                print(f"[bench] Lancement {len(taches_std)} taches std (4 vCPU, 16 GiB)...", flush=True)
                for out in exec_std.map(
                    [t.vers_dict() for t in taches_std],
                    [calibration_cfg] * len(taches_std),
                    order_outputs=False,
                ):
                    meta = out["meta"]
                    with np.load(io.BytesIO(out["npz_bytes"])) as z:
                        _sauvegarder_prediction_locale(
                            pred_dir, meta["cle"], z["carte_labels"], z["masque"], meta
                        )
                    print(
                        f"[bench] recu {meta['cle']} K={meta['k_pred']} "
                        f"Q16={meta['couverture_masque']:.4f} {meta['duree_s']:.1f}s",
                        flush=True,
                    )
            if taches_heavy:
                print(f"[bench] Lancement {len(taches_heavy)} taches heavy (8 vCPU, 32 GiB)...", flush=True)
                for out in exec_heavy.map(
                    [t.vers_dict() for t in taches_heavy],
                    [calibration_cfg] * len(taches_heavy),
                    order_outputs=False,
                ):
                    meta = out["meta"]
                    with np.load(io.BytesIO(out["npz_bytes"])) as z:
                        _sauvegarder_prediction_locale(
                            pred_dir, meta["cle"], z["carte_labels"], z["masque"], meta
                        )
                    print(
                        f"[bench] recu {meta['cle']} K={meta['k_pred']} "
                        f"Q16={meta['couverture_masque']:.4f} {meta['duree_s']:.1f}s",
                        flush=True,
                    )
    finally:
        n_conteneurs = verifier_zero_conteneurs(profile)
        billing_apres = lire_billing_xelema(profile)

    rapport = noter_predictions_locales(taches, pred_dir, out_dir)
    rapport["calibration"] = cal_meta
    rapport["modal"] = {
        "profile": profile,
        "volume": VOLUME_NAME,
        "mode": mode,
        "gpu": None,
        "n_taches": len(taches),
        "n_taches_reprises": len(taches_reprises),
        "n_taches_executees": len(taches_a_executer),
        "billing_avant": billing_avant,
        "billing_apres": billing_apres,
        "delta_credits_usd": float(
            billing_apres["credits_consommes_usd"] - billing_avant["credits_consommes_usd"]
        ),
        "conteneurs_residuels": int(n_conteneurs),
    }
    eval_runner.ecrire_json(out_dir / "resultats.json", rapport)
    if n_conteneurs != 0:
        raise RuntimeError(f"Conteneurs Modal residuels detectes sur {profile} : {n_conteneurs}")
    return rapport


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Orchestrateur Modal CPU xelema (Fast Dev / Full Gate / Ablation)."
    )
    parser.add_argument("--mode", choices=("fast-dev", "full", "ablation"), default="fast-dev")
    parser.add_argument("--run-id", default="E001")
    parser.add_argument("--profile", default=MODAL_PROFILE_AUTORISE)
    parser.add_argument("--plafond-usd", type=float, default=BUDGET_PLAFOND_USD)
    parser.add_argument("--calibration", type=Path, default=None)
    parser.add_argument("--cal-vues", type=int, default=8)
    parser.add_argument("--sortie", type=Path, default=Path("runs"))
    parser.add_argument("--reprendre", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--noter-seulement", action="store_true")
    args = parser.parse_args(argv)

    _verifier_profil_modal(args.profile)
    taches = _construire_taches_mode(args.mode)

    if args.dry_run:
        payload = {
            "mode": args.mode,
            "profile": args.profile,
            "volume": VOLUME_NAME,
            "gpu": None,
            "n_taches": len(taches),
            "taches": [t.vers_dict() for t in taches],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    if args.noter_seulement:
        out_dir = args.sortie / args.run_id
        rapport = noter_predictions_locales(taches, out_dir / "predictions", out_dir)
        print(json.dumps(rapport["synthese"], indent=2, ensure_ascii=False))
        return 0

    rapport = lancer_batch_modal(
        args.mode,
        args.run_id,
        profile=args.profile,
        plafond_usd=args.plafond_usd,
        cal_json=args.calibration,
        cal_vues=args.cal_vues,
        sortie_racine=args.sortie,
        reprendre=args.reprendre,
    )
    print(json.dumps(rapport["synthese"], indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
