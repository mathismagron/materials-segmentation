"""Evaluation socle (`donnees.evaluation`), controle `exr_v1` exact, double notation verre et planches PNG.

Garanties :
- Metriques calculees uniquement via `donnees.evaluation` sur `gt_annote = (gt > 0) & (gt < 255)`,
  sans filtre `purete.png`.
- Convention de sortie `spectral_physique` : `0` hors masque, `1..K` dans le masque.
  Tout pixel `<= 0` ou non fini dans le masque degrade `couverture_q16`.
- Objets strictement fermes (`plate`, `straw_hat`, lot `S30`) bloques par `verifier_scene_autorisee`.
- Controle `exr_v1` aligne bit-a-bit sur `origin/fix/hybride-controle-permutation`
  (`recoloration.py` + `fusion.appliquer_recoloration_diffuse_non_isometrique`).
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any, Callable

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch
import numpy as np
from PIL import Image

from donnees import evaluation as eval_socle
from spectral_physique.garde import GARDE_VERITE, verifier_scene_autorisee

VERSION_EXR_V1 = "exr_v1"
MODES_EXR_V1: tuple[str, ...] = ("iso", "gains", "noniso3x")
SEUIL_DELTA_ARI_EXR_V1 = 0.015

SCENES_VERRE: tuple[str, ...] = ("s11_camera_cinema", "s12_montre", "s14_polaroid")
POSE_VERRE = 24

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

HOMOGENES_TIER0_SPECS: frozenset[tuple[str, str, int, int]] = frozenset(
    {
        ("d8", "rock", 8, 0),
        ("d4", "sphere_lambertian", 8, 0),
        ("d4", "sphere_specular", 8, 0),
        ("d8", "s04_facettes", 8, 0),
        ("d8", "s06b_rugosite_variable", 8, 0),
    }
)

BANC_POSES_MULTI_7: frozenset[str] = frozenset(
    {
        "s01_sphere_coupee",
        "s02a_tache_3",
        "s02b_tache_10",
        "s02c_bande",
        "s03_croisement",
        "s07_bol",
    }
)

BANC_POSES_TEMOINS_7: frozenset[str] = frozenset(
    {
        "s04_facettes",
        "s05_rock",
        "s06b_rugosite_variable",
    }
)

BANC_POSES_TEMOINS_P0: frozenset[tuple[str, str]] = frozenset(
    {
        ("d8", "moka_pot"),
        ("d8", "rock"),
        ("d4", "sphere_lambertian"),
        ("d4", "sphere_specular"),
    }
)

ORDRE_SOUS_AGREGATS: tuple[str, ...] = (
    "homogenes_tier0",
    "banc_poses_v8",
    "banc_poses_v1",
    "moka_multipose",
    "realistes_v8",
    "realistes_v1",
    "martine_d4",
    "tier2_lego",
)

SCENES_CLES_DASHBOARD: tuple[tuple[str, str, int, int, str], ...] = (
    ("d8", "moka_pot", 8, 0, "moka p0"),
    ("d4", "s09_relief", 8, 0, "s09"),
    ("d4", "s10_sneaker", 8, 0, "s10"),
    ("d4", "s11_camera_cinema", 8, 0, "s11"),
    ("d4", "s12_montre", 8, 0, "s12"),
    ("d4", "s13_moulin_cafe", 8, 0, "s13"),
    ("d4", "s14_polaroid", 8, 0, "s14"),
    ("d4", "s15_tore_croisement", 8, 0, "s15"),
    ("d4", "sneakers", 8, 0, "sneakers"),
    ("d8", "s03_croisement", 8, 0, "s03 p0"),
)

CLASSES_CLES: dict[str, dict[int, str]] = {
    "s02c_bande": {2: "bande"},
    "s06a_reflets": {4: "acier", 5: "or"},
    "moka_pot": {1: "alu", 2: "plastique", 3: "laiton"},
}

# Palette qualitative deterministe et contrastee (fond = 0, labels = 1..K).
_PALETTE_HEX: tuple[str, ...] = (
    "#e6194b",
    "#3cb44b",
    "#ffe119",
    "#4363d8",
    "#f58231",
    "#911eb4",
    "#42d4f4",
    "#f032e6",
    "#bfef45",
    "#fabed4",
    "#469990",
    "#dcbeff",
    "#9a6324",
    "#fffac8",
    "#800000",
    "#aaffc3",
    "#808000",
    "#ffd8b1",
    "#000075",
    "#a9a9a9",
)


def racine_donnees() -> Path:
    """Retourne la racine des donnees depuis `MATERIALS_SEG_DATA`."""
    brute = os.environ.get("MATERIALS_SEG_DATA")
    if not brute:
        raise EnvironmentError(
            "La variable d'environnement MATERIALS_SEG_DATA doit pointer vers la racine des donnees."
        )
    return Path(brute)


def appliquer_recoloration_diffuse_non_isometrique(
    rho_orig: np.ndarray,
    graine: int = 2026,
) -> np.ndarray:
    """Transforme un albedo diffus `[..., 3]` de facon non isometrique (inversion luminance + gains).

    Reproduction exacte de `hybride_unifie.fusion.appliquer_recoloration_diffuse_non_isometrique`
    (`origin/fix/hybride-controle-permutation`). Ne lit jamais `verite/`.
    """
    rho = np.maximum(np.asarray(rho_orig, dtype=np.float64), 0.0)
    lum = rho.mean(axis=-1)
    pos = lum[lum > 1e-4]
    l_med = float(np.median(pos)) if len(pos) else 0.1
    ratio = np.clip(lum / max(l_med, 1e-4), 0.05, 8.0)
    fac_lum = 0.42 + 2.15 * np.exp(-1.65 * ratio)
    if int(graine) % 2 == 0:
        perm = (2, 0, 1)
        gains = np.array([1.75, 0.48, 1.32], dtype=np.float64)
    else:
        perm = (1, 2, 0)
        gains = np.array([0.52, 1.68, 1.28], dtype=np.float64)
    rho_new = rho[..., perm] * gains * fac_lum[..., None]
    return np.where((lum > 1e-4)[..., None], rho_new, rho)


def recolorer_exr_v1(images: np.ndarray, masque: np.ndarray, mode: str) -> np.ndarray:
    """Applique le controle exact `exr_v1` de Mathis sur une pile `[LED, H, W, 3]` apres soustraction du noir.

    Reproduction exacte de `origin/fix/hybride-controle-permutation:recoloration.py` :
    - `iso` : permutation cyclique RGB `[1, 2, 0]` sur le proxy diffus (mediane par pixel).
    - `gains` : permutation `[1, 2, 0]` * gains asymetriques `rng(42).uniform(0.65, 1.35, 3)`.
    - `noniso3x` : transformation non isometrique `graine=2026`.
    - Le supplement au-dessus de `1.25 * niveau_median` n'est pas modifie (preservation relative du speculaire).
    - Les pixels satures (`max >= 0.96`) et hors masque restent strictement inchanges.
    """
    if mode not in MODES_EXR_V1:
        raise ValueError(f"Mode exr_v1 inconnu : {mode!r} (attendu parmi {MODES_EXR_V1})")
    imgs = np.asarray(images)
    if imgs.ndim != 4 or imgs.shape[-1] != 3:
        raise ValueError(f"Attendu une pile (LED, H, W, 3), recu {imgs.shape}")
    m = np.asarray(masque, dtype=bool)
    if m.shape != imgs.shape[1:3]:
        raise ValueError(f"Forme de masque incompatible : {m.shape} vs {imgs.shape[1:3]}")
    sortie = imgs.copy()
    if not m.any():
        return sortie
    px = imgs[:, m, :]
    med = np.median(px, axis=0)
    if mode == "noniso3x":
        cible = appliquer_recoloration_diffuse_non_isometrique(med, graine=2026)
    else:
        cible = med[:, [1, 2, 0]]
        if mode == "gains":
            cible = cible * np.random.default_rng(42).uniform(0.65, 1.35, 3)
    lumiere = np.maximum(px.mean(axis=-1), 0.0)
    niveau = np.maximum(med.mean(axis=-1), 1e-5)
    poids = np.minimum(lumiere / niveau[None, :], 1.25)
    delta = (cible - med)[None, :, :] * poids[..., None]
    sature = px.max(axis=-1, keepdims=True) >= 0.96
    sortie[:, m, :] = np.where(sature, px, np.maximum(px + delta, 0.0)).astype(sortie.dtype, copy=False)
    return sortie


def nmi_score(a: np.ndarray, b: np.ndarray) -> float:
    """Information mutuelle normalisee (NMI) calculee depuis `donnees.evaluation.contingence`."""
    table, _, _ = eval_socle.contingence(a, b)
    n = float(table.sum())
    if n <= 0.0:
        return 0.0
    p_ij = table / n
    p_i = p_ij.sum(axis=1)
    p_j = p_ij.sum(axis=0)
    h_i = float(-np.sum(p_i[p_i > 0] * np.log(p_i[p_i > 0])))
    h_j = float(-np.sum(p_j[p_j > 0] * np.log(p_j[p_j > 0])))
    if h_i <= 1e-12 and h_j <= 1e-12:
        return 1.0
    if h_i <= 1e-12 or h_j <= 1e-12:
        return 0.0
    nz = p_ij > 0
    attendu = np.outer(p_i, p_j)
    mi = float(np.sum(p_ij[nz] * np.log(p_ij[nz] / np.maximum(attendu[nz], 1e-30))))
    return float(np.clip(2.0 * mi / (h_i + h_j), 0.0, 1.0))


def _sanitiser_f1(res: dict[str, Any]) -> dict[str, Any]:
    return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in res.items()}


def _normaliser_carte_prediction(carte_pred: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Convertit la prediction en int32 et marque les pixels finis >= 1 (convention spectral_physique)."""
    brut = np.asarray(carte_pred)
    if brut.ndim != 2:
        raise ValueError(f"Attendu une carte 2D, recu {brut.shape}")
    if np.issubdtype(brut.dtype, np.floating):
        fini = np.isfinite(brut)
        propre = np.where(fini, brut, 0.0).astype(np.int32)
        valide = fini & (propre >= 1)
    else:
        propre = brut.astype(np.int32, copy=False)
        valide = propre >= 1
    return propre, valide


def charger_gt_pose(
    jeu: str,
    objet: str,
    tier: str = "d8",
    pose: int = 0,
    sous_verre: bool = False,
    data_root: Path | None = None,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Charge `materiau.png` (ou `materiau_sous_verre.png`) uniquement en phase notation."""
    verifier_scene_autorisee(jeu)
    verifier_scene_autorisee(objet)
    racine = data_root if data_root is not None else racine_donnees()

    if objet in ("sphere_lambertian", "sphere_specular"):
        if sous_verre:
            raise FileNotFoundError(f"Pas de carte sous verre pour {objet}")
        cas = objet.split("_", 1)[1]
        z_path = racine / "derived" / "spheres" / f"{cas}_d4" / f"vue_{pose:02d}.npz"
        sfm_path = (
            racine / "martine" / "calibration" / "spheres" / cas / "d1" / "sfm.json"
        )
        with np.load(z_path) as z:
            origine = z["origine"]
            m = z["masque"].astype(bool)
        sfm = json.loads(sfm_path.read_text(encoding="utf-8"))
        intr = sfm["intrinsics"][0]
        h, w = int(intr["height"]) // 4, int(intr["width"]) // 4
        gt = np.zeros((h, w), dtype=np.uint8)
        x0, y0 = int(origine[0]), int(origine[1])
        gt[y0 : y0 + m.shape[0], x0 : x0 + m.shape[1]] = m.astype(np.uint8)
        return gt, {"materiaux_version": "sphere_homogene", "fichier": str(z_path)}

    nom_fichier = "materiau_sous_verre.png" if sous_verre else "materiau.png"
    jeux_candidats = [jeu]
    if jeu == "synthetic":
        jeux_candidats.append("synthetic-cluster")
    elif jeu == "synthetic-cluster":
        jeux_candidats.append("synthetic")
    dossier = None
    base = racine / jeu / objet / "verite"
    for j in jeux_candidats:
        b = racine / j / objet / "verite"
        for c in (b / tier / f"pose_{pose:02d}", b / f"pose_{pose:02d}"):
            if (c / nom_fichier).is_file():
                dossier = c
                base = b
                break
        if dossier is not None:
            break
    if dossier is None:
        raise FileNotFoundError(
            f"Verite introuvable ({nom_fichier}) pour {jeu}/{objet} ({tier}) pose {pose} dans {base}"
        )
    meta: dict[str, Any] = {"materiaux_version": None, "fichier": str(dossier / nom_fichier)}
    mat_json = base / "materiaux.json"
    if mat_json.is_file():
        meta["materiaux_version"] = json.loads(mat_json.read_text(encoding="utf-8")).get("version")
    gt = np.asarray(Image.open(dossier / nom_fichier))
    return gt, meta


def evaluer_carte(
    carte_pred: np.ndarray,
    masque: np.ndarray,
    gt: np.ndarray,
    objet: str = "",
    *,
    verite_open_count: int = 0,
    duree_s: float | None = None,
) -> dict[str, Any]:
    """Calcule toutes les metriques du socle sur `gt_annote = (gt > 0) & (gt < 255)` sans filtre `purete`.

    Convention `spectral_physique` : `0` hors masque, `1..K` dans le masque.
    """
    pred, valide = _normaliser_carte_prediction(carte_pred)
    m = np.asarray(masque, dtype=bool)
    gt_arr = np.asarray(gt)
    if pred.shape != m.shape or pred.shape != gt_arr.shape:
        raise ValueError(
            f"Formes incompatibles : pred={pred.shape}, masque={m.shape}, gt={gt_arr.shape}"
        )

    gt_annote = (gt_arr > 0) & (gt_arr < 255)
    n_annote = int(gt_annote.sum())

    n_masque = int(m.sum())
    n_non_couverts_masque = int((m & ~valide).sum())
    couv_q16 = float((m & valide).sum() / n_masque) if n_masque > 0 else 1.0
    couv_gt = float((gt_annote & valide).sum() / n_annote) if n_annote > 0 else 1.0
    k_pred = int(np.unique(pred[m & valide]).size) if n_masque > 0 else 0

    eval_mask = gt_annote & valide
    a = pred[eval_mask]
    b = gt_arr[eval_mask]
    k_gt = int(np.unique(gt_arr[gt_annote]).size) if n_annote > 0 else 0
    k_pred_gt = int(np.unique(a).size) if a.size > 0 else 0

    if a.size > 0:
        miou, iou_par_groupe, _ = eval_socle.miou_hongrois(a, b)
        msym = eval_socle.miou_symetrique(a, b)
        score_ari = eval_socle.ari(a, b)
        score_nmi = nmi_score(a, b)
    else:
        miou, iou_par_groupe, msym, score_ari, score_nmi = 0.0, {}, 0.0, 0.0, 0.0

    # F1 frontieres strictement SANS filtre purete.png.
    f1_1 = _sanitiser_f1(eval_socle.f1_frontieres(pred, gt_arr, garder=gt_annote, tolerance=1))
    f1_2 = _sanitiser_f1(eval_socle.f1_frontieres(pred, gt_arr, garder=gt_annote, tolerance=2))

    classes_cles: dict[str, float] = {}
    if objet in CLASSES_CLES:
        for cid, nom in CLASSES_CLES[objet].items():
            classes_cles[nom] = float(iou_par_groupe.get(cid, 0.0))

    return {
        "objet": objet,
        "ari": float(score_ari),
        "miou": float(miou),
        "msym": float(msym),
        "nmi": float(score_nmi),
        "f1_b1": f1_1["f1"],
        "f1_b2": f1_2["f1"],
        "densite_fausses_b1": f1_1["densite_fausses"],
        "densite_fausses_b2": f1_2["densite_fausses"],
        "k_pred": k_pred,
        "k_pred_gt": k_pred_gt,
        "k_gt": k_gt,
        "k_ratio": f"{k_pred}/{k_gt}",
        "couverture_q16": couv_q16,
        "couverture_gt": couv_gt,
        "n_non_couverts_masque": n_non_couverts_masque,
        "n_gt_hors_masque": int((gt_annote & ~valide).sum()),
        "n_pixels_annote": n_annote,
        "n_exclus_255": int((gt_arr == 255).sum()),
        "verite_open_count": int(verite_open_count),
        "duree_s": float(duree_s) if duree_s is not None else None,
        "iou_par_groupe": {str(k): float(v) for k, v in iou_par_groupe.items()},
        "classes_cles": classes_cles,
    }


def evaluer_double_notation_verre(
    carte_pred: np.ndarray,
    masque: np.ndarray,
    gt_surface: np.ndarray,
    gt_sous_verre: np.ndarray,
    objet: str = "",
    *,
    verite_open_count: int = 0,
    duree_s: float | None = None,
) -> dict[str, Any]:
    """Double notation verre (`materiau.png` vs `materiau_sous_verre.png`) sur pose 24."""
    res_surf = evaluer_carte(
        carte_pred,
        masque,
        gt_surface,
        objet=objet,
        verite_open_count=verite_open_count,
        duree_s=duree_s,
    )
    res_sv = evaluer_carte(
        carte_pred,
        masque,
        gt_sous_verre,
        objet=objet,
        verite_open_count=verite_open_count,
        duree_s=duree_s,
    )
    m = np.asarray(masque, dtype=bool)
    gs = np.asarray(gt_surface)
    gv = np.asarray(gt_sous_verre)
    gt_union = ((gs > 0) & (gs < 255)) | ((gv > 0) & (gv < 255))
    n_diff = int((gt_union & (gs != gv)).sum())
    pct_diff = float(100.0 * n_diff / max(int(m.sum()), 1))
    return {
        "objet": objet,
        "pose": POSE_VERRE,
        "surface": res_surf,
        "sous_verre": res_sv,
        "n_px_diff_verre": n_diff,
        "pct_diff_verre": pct_diff,
        "delta_ari": float(res_sv["ari"] - res_surf["ari"]),
        "delta_msym": float(res_sv["msym"] - res_surf["msym"]),
    }


def evaluer_comparaison_exr_v1(
    carte_orig: np.ndarray,
    cartes_par_mode: dict[str, np.ndarray],
    masque: np.ndarray,
    gt: np.ndarray,
    objet: str,
    *,
    seuil_delta_ari: float = SEUIL_DELTA_ARI_EXR_V1,
    k_attendu: int = 3,
    verite_open_count_orig: int = 0,
    verite_open_counts: dict[str, int] | None = None,
    recol_deltas_rel: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Compare la prediction originale aux 3 modes `exr_v1` (`iso`, `gains`, `noniso3x`)."""
    orig = evaluer_carte(
        carte_orig, masque, gt, objet=objet, verite_open_count=verite_open_count_orig
    )
    modes_res: dict[str, dict[str, Any]] = {}
    tous_ok = True
    delta_ari_max = 0.0
    delta_msym_max = 0.0
    for mode in MODES_EXR_V1:
        if mode not in cartes_par_mode:
            tous_ok = False
            continue
        voc = int((verite_open_counts or {}).get(mode, 0))
        ev = evaluer_carte(
            cartes_par_mode[mode], masque, gt, objet=objet, verite_open_count=voc
        )
        d_ari = abs(float(ev["ari"]) - float(orig["ari"]))
        d_msym = abs(float(ev["msym"]) - float(orig["msym"]))
        accord_ari = float(
            eval_socle.ari(
                np.asarray(carte_orig)[np.asarray(masque, dtype=bool)],
                np.asarray(cartes_par_mode[mode])[np.asarray(masque, dtype=bool)],
            )
        )
        k_ok = (ev["k_pred"] == k_attendu) and (orig["k_pred"] == k_attendu)
        ok_mode = (d_ari <= seuil_delta_ari) and k_ok and (voc == 0)
        modes_res[mode] = {
            "metriques": ev,
            "delta_ari": float(d_ari),
            "delta_msym": float(d_msym),
            "ari_vs_orig": accord_ari,
            "k_ratio": f"{ev['k_pred']}/{k_attendu}",
            "k_ok": bool(k_ok),
            "recol_delta_rel": (
                float(recol_deltas_rel[mode])
                if recol_deltas_rel and mode in recol_deltas_rel
                else None
            ),
            "ok": bool(ok_mode),
        }
        delta_ari_max = max(delta_ari_max, d_ari)
        delta_msym_max = max(delta_msym_max, d_msym)
        if not ok_mode:
            tous_ok = False
    return {
        "version": VERSION_EXR_V1,
        "objet": objet,
        "seuil_delta_ari": float(seuil_delta_ari),
        "k_attendu": int(k_attendu),
        "orig": orig,
        "modes": modes_res,
        "delta_ari_max": float(delta_ari_max),
        "delta_msym_max": float(delta_msym_max),
        "ok": bool(tous_ok and len(modes_res) == len(MODES_EXR_V1)),
    }


def evaluer_controle_exr_v1(
    objet: str,
    images_brutes: np.ndarray,
    masque: np.ndarray,
    gt: np.ndarray,
    predire_fn: Callable[[np.ndarray, str], np.ndarray],
    *,
    seuil_delta_ari: float = SEUIL_DELTA_ARI_EXR_V1,
    k_attendu: int = 3,
) -> dict[str, Any]:
    """Execute le controle `exr_v1` bout-en-bout sur une pile EXR brute (sous `GARDE_VERITE`)."""
    verifier_scene_autorisee(objet)
    m = np.asarray(masque, dtype=bool)
    with GARDE_VERITE:
        GARDE_VERITE.reset()
        carte_orig = predire_fn(images_brutes, "orig")
        voc_orig = GARDE_VERITE.verite_open_count

    cartes_modes: dict[str, np.ndarray] = {}
    vocs: dict[str, int] = {}
    deltas_rel: dict[str, float] = {}
    denom = max(float(np.linalg.norm(images_brutes[:, m, :])), 1e-8) if m.any() else 1.0
    for mode in MODES_EXR_V1:
        recol = recolorer_exr_v1(images_brutes, m, mode)
        delta_rel = float(np.linalg.norm(recol[:, m, :] - images_brutes[:, m, :]) / denom) if m.any() else 0.0
        deltas_rel[mode] = delta_rel
        with GARDE_VERITE:
            GARDE_VERITE.reset()
            cartes_modes[mode] = predire_fn(recol, mode)
            vocs[mode] = GARDE_VERITE.verite_open_count

    return evaluer_comparaison_exr_v1(
        carte_orig,
        cartes_modes,
        m,
        gt,
        objet,
        seuil_delta_ari=seuil_delta_ari,
        k_attendu=k_attendu,
        verite_open_count_orig=voc_orig,
        verite_open_counts=vocs,
        recol_deltas_rel=deltas_rel,
    )


def aggreger_resultats(resultats_scenes: list[dict[str, Any]]) -> dict[str, Any]:
    """Agrege une liste de fiches `evaluer_carte` (multi-materiaux vs homogenes)."""
    multi = [r for r in resultats_scenes if r.get("k_gt", 0) > 1]
    homog = [r for r in resultats_scenes if r.get("k_gt", 0) == 1]

    def _moy(items: list[dict[str, Any]], cle: str) -> float | None:
        vals = [float(x[cle]) for x in items if x.get(cle) is not None]
        return float(np.mean(vals)) if vals else None

    def _min(items: list[dict[str, Any]], cle: str) -> float | None:
        vals = [float(x[cle]) for x in items if x.get(cle) is not None]
        return float(np.min(vals)) if vals else None

    return {
        "n_total": len(resultats_scenes),
        "n_multi": len(multi),
        "n_homog": len(homog),
        "ari_mean": _moy(multi, "ari"),
        "ari_min": _min(multi, "ari"),
        "miou_mean": _moy(multi, "miou"),
        "msym_mean": _moy(multi, "msym"),
        "nmi_mean": _moy(multi, "nmi"),
        "f1_b1_mean": _moy(multi, "f1_b1"),
        "f1_b2_mean": _moy(multi, "f1_b2"),
        "k_exacts_multi": sum(1 for r in multi if r.get("k_pred") == r.get("k_gt")),
        "homog_k1": sum(1 for r in homog if r.get("k_pred") == 1),
        "homog_k1_ratio": f"{sum(1 for r in homog if r.get('k_pred') == 1)}/{len(homog)}",
        "couverture_q16_min": _min(resultats_scenes, "couverture_q16"),
        "verite_open_count_max": max((int(r.get("verite_open_count", 0)) for r in resultats_scenes), default=0),
        "duree_totale_s": float(sum(float(r.get("duree_s") or 0.0) for r in resultats_scenes)),
    }


def _identite_score(r: dict[str, Any]) -> tuple[str, str, int, int]:
    """Tuple canonique `(tier, objet, n_vues, pose_cible)` independant de `groupe`."""
    return (
        str(r.get("tier") or ""),
        str(r.get("objet") or ""),
        int(r.get("n_vues") if r.get("n_vues") is not None else -1),
        int(r.get("pose_cible") if r.get("pose_cible") is not None else -1),
    )


def calculer_sous_agregats(resultats_scenes: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Calcule les sous-agregats Tier 1/Tier 2 en filtrant par `(tier, n_vues, objet, pose_cible)`.

    N'utilise jamais `groupe`, car la deduplication par `cle` conserve le premier groupe assigne.
    """
    propres = [
        r
        for r in resultats_scenes
        if r.get("recoloration_exr") is None
        and not r.get("sous_verre", False)
        and r.get("ablation") is None
    ]
    poses_bp = set(POSES_BANC_POSES)
    realistes = set(SCENES_REALISTES_D4)

    def _banc_poses(n_vues: int) -> dict[str, Any]:
        multi: list[dict[str, Any]] = []
        temoins: list[dict[str, Any]] = []
        for r in propres:
            tier, objet, nv, pose = _identite_score(r)
            if nv != n_vues:
                continue
            if tier == "d8" and (
                (objet in BANC_POSES_MULTI_7 and pose in poses_bp)
                or (objet == "s06a_reflets" and pose == 0)
            ):
                multi.append(r)
            elif (tier == "d8" and objet in BANC_POSES_TEMOINS_7 and pose in poses_bp) or (
                pose == 0 and (tier, objet) in BANC_POSES_TEMOINS_P0
            ):
                temoins.append(r)
        agg = aggreger_resultats(multi)
        agg["temoins"] = aggreger_resultats(temoins)
        agg["n_temoins"] = len(temoins)
        return agg

    homogenes = [r for r in propres if _identite_score(r) in HOMOGENES_TIER0_SPECS]
    moka_multi = [
        r
        for r in propres
        if _identite_score(r)[0] == "d8"
        and _identite_score(r)[1] == "moka_pot"
        and _identite_score(r)[2] == 8
        and _identite_score(r)[3] in poses_bp
    ]
    real_v8 = [
        r
        for r in propres
        if _identite_score(r)[0] == "d4"
        and _identite_score(r)[1] in realistes
        and _identite_score(r)[2] == 8
        and _identite_score(r)[3] == 0
    ]
    real_v1 = [
        r
        for r in propres
        if _identite_score(r)[0] == "d4"
        and _identite_score(r)[1] in realistes
        and _identite_score(r)[2] == 1
        and _identite_score(r)[3] == 0
    ]
    martine_d4 = [r for r in propres if _identite_score(r) == ("d4", "sneakers", 8, 0)]
    tier2_lego = [
        r
        for r in propres
        if _identite_score(r)[0] in ("d8", "d4")
        and _identite_score(r)[1] == "lego"
        and _identite_score(r)[2] == 8
        and _identite_score(r)[3] == 0
    ]

    return {
        "homogenes_tier0": aggreger_resultats(homogenes),
        "banc_poses_v8": _banc_poses(8),
        "banc_poses_v1": _banc_poses(1),
        "moka_multipose": aggreger_resultats(moka_multi),
        "realistes_v8": aggreger_resultats(real_v8),
        "realistes_v1": aggreger_resultats(real_v1),
        "martine_d4": aggreger_resultats(martine_d4),
        "tier2_lego": aggreger_resultats(tier2_lego),
    }


def _palette_labels(k_max: int) -> ListedColormap:
    couleurs = ["#1b1f26"]
    for i in range(max(k_max, 1)):
        couleurs.append(_PALETTE_HEX[i % len(_PALETTE_HEX)])
    return ListedColormap(couleurs)


def _colorier_carte(carte: np.ndarray, masque: np.ndarray | None = None, k_ref: int | None = None) -> np.ndarray:
    """Transforme une carte d'etiquettes (0 = fond, 1..K = classes) en image RGB uint8."""
    arr = np.asarray(carte, dtype=np.int32)
    h, w = arr.shape
    vmax = max(int(arr.max()), int(k_ref or 1), 1)
    cmap = _palette_labels(vmax)
    idx = np.clip(arr, 0, vmax)
    rgb = (cmap(idx / max(vmax, 1))[..., :3] * 255.0).astype(np.uint8)
    # Mettre en magenta vif les pixels non couverts (<= 0) a l'interieur du masque (audit Q16).
    if masque is not None:
        non_couv = np.asarray(masque, dtype=bool) & (arr < 1)
        if non_couv.any():
            rgb[non_couv] = np.array([255, 0, 255], dtype=np.uint8)
    return rgb


def _normaliser_rgb_affichage(rgb: np.ndarray) -> np.ndarray:
    arr = np.asarray(rgb, dtype=np.float32)
    if arr.ndim == 2:
        arr = np.repeat(arr[..., None], 3, axis=-1)
    if arr.max() <= 1.0 + 1e-6:
        arr = np.clip(arr, 0.0, 1.0)
        arr = np.power(arr, 1.0 / 2.2)
        return (arr * 255.0).astype(np.uint8)
    return np.clip(arr, 0.0, 255.0).astype(np.uint8)


def _format_metriques_sous_titre(m: dict[str, Any] | None) -> str:
    if not m:
        return ""
    f1_1 = "n/a" if m.get("f1_b1") is None else f"{m['f1_b1']:.3f}"
    f1_2 = "n/a" if m.get("f1_b2") is None else f"{m['f1_b2']:.3f}"
    return (
        f"K={m.get('k_ratio', '?')}  ARI={m.get('ari', 0.0):.3f}  "
        f"mIoU={m.get('miou', 0.0):.3f}  mSym={m.get('msym', 0.0):.3f}  "
        f"F1@1={f1_1}  F1@2={f1_2}  Q16={m.get('couverture_q16', 1.0):.4f}"
    )


def generer_planche_scene(
    sortie_png: Path,
    titre: str,
    rgb_ref: np.ndarray | None,
    gt_surface: np.ndarray | None,
    pred: np.ndarray,
    masque: np.ndarray,
    *,
    metriques: dict[str, Any] | None = None,
    gt_sous_verre: np.ndarray | None = None,
    pred_exr_v1: np.ndarray | None = None,
    dpi: int = 180,
) -> Path:
    """Genere une planche PNG propre et lisible pour une scene (`moka_pot`, `s09..s15`, etc.)."""
    panneaux: list[tuple[str, np.ndarray]] = []
    if rgb_ref is not None:
        panneaux.append(("Image ref.", _normaliser_rgb_affichage(rgb_ref)))
    if gt_surface is not None:
        gt_disp = np.where((gt_surface > 0) & (gt_surface < 255), gt_surface, 0)
        panneaux.append(("GT materiau", _colorier_carte(gt_disp)))
    if gt_sous_verre is not None:
        gv_disp = np.where((gt_sous_verre > 0) & (gt_sous_verre < 255), gt_sous_verre, 0)
        panneaux.append(("GT sous verre", _colorier_carte(gv_disp)))
    panneaux.append(("Prediction", _colorier_carte(pred, masque)))
    if pred_exr_v1 is not None:
        panneaux.append(("Pred. exr_v1", _colorier_carte(pred_exr_v1, masque)))

    n_cols = len(panneaux)
    fig, axes = plt.subplots(1, n_cols, figsize=(3.6 * n_cols, 4.1), squeeze=False)
    for ax, (nom, img) in zip(axes[0], panneaux):
        ax.imshow(img)
        ax.set_title(nom, fontsize=10, fontweight="bold")
        ax.axis("off")

    sous_titre = _format_metriques_sous_titre(metriques)
    texte_titre = f"{titre}\n{sous_titre}" if sous_titre else titre
    fig.suptitle(texte_titre, fontsize=10.5, fontweight="bold", y=0.98)
    fig.tight_layout(rect=(0, 0, 1, 0.90))
    sortie_png = Path(sortie_png)
    sortie_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(sortie_png, dpi=dpi, facecolor="white")
    plt.close(fig)
    return sortie_png


def generer_planche_exr_v1(
    sortie_png: Path,
    titre: str,
    rgb_orig: np.ndarray | None,
    gt: np.ndarray | None,
    pred_orig: np.ndarray,
    preds_modes: dict[str, np.ndarray],
    masque: np.ndarray,
    bilan: dict[str, Any],
    *,
    dpi: int = 180,
) -> Path:
    """Planche dediee au controle Tier 0 `exr_v1` (`orig`, `iso`, `gains`, `noniso3x`)."""
    panneaux: list[tuple[str, np.ndarray]] = []
    if rgb_orig is not None:
        panneaux.append(("RGB orig.", _normaliser_rgb_affichage(rgb_orig)))
    if gt is not None:
        gt_disp = np.where((gt > 0) & (gt < 255), gt, 0)
        panneaux.append(("GT", _colorier_carte(gt_disp)))
    o_m = bilan.get("orig", {})
    panneaux.append(
        (
            f"orig\nK={o_m.get('k_ratio', '?')} ARI={o_m.get('ari', 0.0):.3f}",
            _colorier_carte(pred_orig, masque),
        )
    )
    for mode in MODES_EXR_V1:
        if mode not in preds_modes:
            continue
        info = bilan.get("modes", {}).get(mode, {})
        statut = "OK" if info.get("ok") else "ECHEC"
        lbl = (
            f"{mode} [{statut}]\n"
            f"K={info.get('k_ratio', '?')} |dARI|={info.get('delta_ari', 0.0):.4f} "
            f"|dmSym|={info.get('delta_msym', 0.0):.4f}"
        )
        panneaux.append((lbl, _colorier_carte(preds_modes[mode], masque)))

    n_cols = len(panneaux)
    fig, axes = plt.subplots(1, n_cols, figsize=(3.4 * n_cols, 4.3), squeeze=False)
    for ax, (nom, img) in zip(axes[0], panneaux):
        ax.imshow(img)
        ax.set_title(nom, fontsize=8.8, fontweight="bold")
        ax.axis("off")

    glob = "OK" if bilan.get("ok") else "ECHEC"
    fig.suptitle(
        f"{titre} [{glob}] (max |dARI|={bilan.get('delta_ari_max', 0.0):.4f}, "
        f"seuil={bilan.get('seuil_delta_ari', SEUIL_DELTA_ARI_EXR_V1):.3f})",
        fontsize=10.5,
        fontweight="bold",
        y=0.98,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.90))
    sortie_png = Path(sortie_png)
    sortie_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(sortie_png, dpi=dpi, facecolor="white")
    plt.close(fig)
    return sortie_png


def generer_planche_lego(
    sortie_png: Path,
    titre: str,
    rgb_ref: np.ndarray | None,
    gt: np.ndarray | None,
    pred_d8: np.ndarray | None,
    pred_d4: np.ndarray | None,
    masque_d8: np.ndarray | None = None,
    masque_d4: np.ndarray | None = None,
    metriques_d8: dict[str, Any] | None = None,
    metriques_d4: dict[str, Any] | None = None,
    *,
    dpi: int = 180,
) -> Path:
    """Planche diagnostic Tier 2 pour `lego` (comparaison d8 vs d4)."""
    panneaux: list[tuple[str, np.ndarray]] = []
    if rgb_ref is not None:
        panneaux.append(("Lego ref.", _normaliser_rgb_affichage(rgb_ref)))
    if gt is not None:
        gt_disp = np.where((gt > 0) & (gt < 255), gt, 0)
        panneaux.append(("GT", _colorier_carte(gt_disp)))
    if pred_d8 is not None:
        sub = f"\nK={metriques_d8['k_ratio']} ARI={metriques_d8['ari']:.3f}" if metriques_d8 else ""
        panneaux.append((f"Pred. d8{sub}", _colorier_carte(pred_d8, masque_d8)))
    if pred_d4 is not None:
        sub = f"\nK={metriques_d4['k_ratio']} ARI={metriques_d4['ari']:.3f}" if metriques_d4 else ""
        panneaux.append((f"Pred. d4{sub}", _colorier_carte(pred_d4, masque_d4)))

    n_cols = max(len(panneaux), 1)
    fig, axes = plt.subplots(1, n_cols, figsize=(3.6 * n_cols, 4.1), squeeze=False)
    for ax, (nom, img) in zip(axes[0], panneaux):
        ax.imshow(img)
        ax.set_title(nom, fontsize=9.5, fontweight="bold")
        ax.axis("off")

    fig.suptitle(titre, fontsize=10.5, fontweight="bold", y=0.98)
    fig.tight_layout(rect=(0, 0, 1, 0.90))
    sortie_png = Path(sortie_png)
    sortie_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(sortie_png, dpi=dpi, facecolor="white")
    plt.close(fig)
    return sortie_png


def generer_dashboard(
    sortie_png: Path,
    titre: str,
    resultats_scenes: list[dict[str, Any]],
    *,
    synthese: dict[str, Any] | None = None,
    sous_agregats: dict[str, dict[str, Any]] | None = None,
    controles_exr_v1: dict[str, dict[str, Any]] | None = None,
    dpi: int = 180,
) -> Path:
    """Tableau de bord recapitulatif PNG (compact <= 2400 px si `len(resultats_scenes) > 20`)."""
    syn = synthese if synthese is not None else aggreger_resultats(resultats_scenes)
    mode_compact = len(resultats_scenes) > 20

    exr_txt = ""
    if controles_exr_v1:
        parts = [
            f"{k}: {'OK' if v.get('ok') else 'ECHEC'} (max={v.get('delta_ari_max', 0.0):.4f})"
            for k, v in controles_exr_v1.items()
        ]
        exr_txt = " | exr_v1 " + ", ".join(parts)

    ari_m = syn.get("ari_mean")
    msym_m = syn.get("msym_mean")
    f1_m = syn.get("f1_b1_mean")
    q16_m = syn.get("couverture_q16_min")
    resume_l1 = (
        f"Multi ({syn.get('n_multi', 0)}) : ARI={0.0 if ari_m is None else ari_m:.3f}  "
        f"mSym={0.0 if msym_m is None else msym_m:.3f}  "
        f"F1@1={0.0 if f1_m is None else f1_m:.3f}  "
        f"K exact={syn.get('k_exacts_multi', 0)}/{syn.get('n_multi', 0)} | "
        f"Homog K=1 : {syn.get('homog_k1_ratio', '0/0')} | "
        f"Q16 min={1.0 if q16_m is None else q16_m:.4f} | "
        f"verite_open={syn.get('verite_open_count_max', 0)}"
    )
    titre_complet = f"{titre}\n{resume_l1}{chr(10) + exr_txt.lstrip(' |') if exr_txt else ''}"

    if mode_compact:
        sa = sous_agregats if sous_agregats is not None else calculer_sous_agregats(resultats_scenes)
        dpi_eff = min(int(dpi), 180)
        fig, (ax1, ax2) = plt.subplots(
            2, 1, figsize=(13.0, 7.6), gridspec_kw={"height_ratios": [1.05, 1.15]}
        )

        labels_courts = {
            "homogenes_tier0": "homog T0",
            "banc_poses_v8": "banc V8",
            "banc_poses_v1": "banc V1",
            "moka_multipose": "moka 7p",
            "realistes_v8": "real V8",
            "realistes_v1": "real V1",
            "martine_d4": "sneakers",
            "tier2_lego": "lego",
        }
        ag_items = [
            (k, sa[k]) for k in ORDRE_SOUS_AGREGATS if k in sa and int(sa[k].get("n_total", 0)) > 0
        ]
        if ag_items:
            x1 = np.arange(len(ag_items))
            w1 = 0.26
            aris1 = [
                (
                    float(v["homog_k1"]) / max(int(v.get("n_homog", 0)), 1)
                    if k == "homogenes_tier0"
                    else float(v["ari_mean"] or 0.0)
                )
                for k, v in ag_items
            ]
            msyms1 = [
                0.0 if k == "homogenes_tier0" else float(v["msym_mean"] or 0.0)
                for k, v in ag_items
            ]
            f1s1 = [
                0.0 if k == "homogenes_tier0" else float(v["f1_b1_mean"] or 0.0)
                for k, v in ag_items
            ]
            ax1.bar(x1 - w1, aris1, w1, label="ARI / K=1 homog.", color="#2b6cb0")
            ax1.bar(x1, msyms1, w1, label="mSym", color="#2f855a")
            ax1.bar(x1 + w1, f1s1, w1, label="F1@1", color="#dd6b20")
            for i, (k, v) in enumerate(ag_items):
                if k == "homogenes_tier0":
                    txt = f"K=1:{v.get('homog_k1_ratio', '0/0')}"
                else:
                    txt = f"{aris1[i]:.2f}"
                ax1.text(i - w1, min(aris1[i] + 0.02, 1.03), txt, ha="center", va="bottom", fontsize=7.0)
            noms1 = [
                (
                    f"{labels_courts.get(k, k)}\n(n={v.get('n_total', 0)})"
                    if k == "homogenes_tier0"
                    else f"{labels_courts.get(k, k)}\n(n={v.get('n_multi', 0)}, K={v.get('k_exacts_multi', 0)}/{v.get('n_multi', 0)})"
                )
                for k, v in ag_items
            ]
            ax1.set_xticks(x1)
            ax1.set_xticklabels(noms1, fontsize=8.0)
            ax1.legend(loc="upper right", ncol=3, frameon=False, fontsize=8.5)
        else:
            ax1.text(0.5, 0.5, "Aucun sous-agregat Tier 1/2 disponible", ha="center", va="center")
            ax1.set_xticks([])
        ax1.set_ylim(0.0, 1.12)
        ax1.set_ylabel("Score")
        ax1.grid(axis="y", linestyle="--", alpha=0.35)
        ax1.set_title(
            f"Sous-agregats (total N={len(resultats_scenes)}, sans filtre purete)",
            fontsize=10.0,
            fontweight="bold",
        )

        par_id = {
            _identite_score(r): r
            for r in resultats_scenes
            if r.get("recoloration_exr") is None and not r.get("sous_verre", False)
        }
        cles_presentes = [
            (lbl, par_id[(t, o, nv, p)])
            for t, o, nv, p, lbl in SCENES_CLES_DASHBOARD
            if (t, o, nv, p) in par_id
        ]
        if not cles_presentes:
            cles_presentes = [
                (str(r.get("cle") or r.get("objet", "?"))[:16], r) for r in resultats_scenes[:12]
            ]
        x2 = np.arange(len(cles_presentes))
        w2 = 0.26
        aris2 = [float(r.get("ari", 0.0)) for _, r in cles_presentes]
        msyms2 = [float(r.get("msym", 0.0)) for _, r in cles_presentes]
        f1s2 = [float(r["f1_b1"]) if r.get("f1_b1") is not None else 0.0 for _, r in cles_presentes]
        ax2.bar(x2 - w2, aris2, w2, label="ARI", color="#2b6cb0")
        ax2.bar(x2, msyms2, w2, label="mSym", color="#2f855a")
        ax2.bar(x2 + w2, f1s2, w2, label="F1@1", color="#dd6b20")
        for i, (_, r) in enumerate(cles_presentes):
            kp = int(r.get("k_pred", 0))
            kg = int(r.get("k_gt", 0))
            col = "#2f855a" if kp == kg else "#c53030"
            h = max(aris2[i], msyms2[i], f1s2[i])
            ax2.text(i, min(h + 0.03, 1.03), f"K={kp}/{kg}", ha="center", va="bottom", fontsize=7.0, color=col, fontweight="bold")
        ax2.set_ylim(0.0, 1.14)
        ax2.set_xticks(x2)
        ax2.set_xticklabels([lbl for lbl, _ in cles_presentes], rotation=15, ha="right", fontsize=8.2)
        ax2.set_ylabel("Score")
        ax2.grid(axis="y", linestyle="--", alpha=0.35)
        ax2.legend(loc="upper right", ncol=3, frameon=False, fontsize=8.5)
        ax2.set_title("Scenes cles (moka_pot p0, s09..s15 p0, sneakers, s03 p0)", fontsize=10.0, fontweight="bold")

        fig.suptitle(titre_complet, fontsize=9.2, fontweight="bold", y=0.985)
        fig.tight_layout(rect=(0, 0, 1, 0.89))
        sortie_png = Path(sortie_png)
        sortie_png.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(sortie_png, dpi=dpi_eff, facecolor="white")
        plt.close(fig)
        return sortie_png

    noms = [r.get("cle") or r.get("objet", "?") for r in resultats_scenes]
    aris = [float(r.get("ari", 0.0)) for r in resultats_scenes]
    msyms = [float(r.get("msym", 0.0)) for r in resultats_scenes]
    f1s = [float(r["f1_b1"]) if r.get("f1_b1") is not None else 0.0 for r in resultats_scenes]
    k_preds = [int(r.get("k_pred", 0)) for r in resultats_scenes]
    k_gts = [int(r.get("k_gt", 0)) for r in resultats_scenes]

    x = np.arange(len(noms))
    w = 0.27
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(max(9.5, 0.95 * len(noms) + 2.5), 7.2), gridspec_kw={"height_ratios": [1.5, 1.0]})

    ax1.bar(x - w, aris, w, label="ARI", color="#2b6cb0")
    ax1.bar(x, msyms, w, label="mSym", color="#2f855a")
    ax1.bar(x + w, f1s, w, label="F1@1", color="#dd6b20")
    ax1.set_ylim(0.0, 1.08)
    ax1.set_xticks(x)
    ax1.set_xticklabels(noms, rotation=28, ha="right", fontsize=8.5)
    ax1.set_ylabel("Score")
    ax1.grid(axis="y", linestyle="--", alpha=0.35)
    ax1.legend(loc="upper right", ncol=3, frameon=False)
    ax1.set_title("Scores par scene (donnees.evaluation, sans filtre purete)", fontsize=10, fontweight="bold")

    couleurs_k = ["#2f855a" if kp == kg else "#c53030" for kp, kg in zip(k_preds, k_gts)]
    ax2.bar(x - 0.18, k_gts, 0.34, label="K_gt", color="#718096")
    ax2.bar(x + 0.18, k_preds, 0.34, label="K_pred", color=couleurs_k)
    for i, (kp, kg) in enumerate(zip(k_preds, k_gts)):
        ax2.text(i + 0.18, kp + 0.1, str(kp), ha="center", va="bottom", fontsize=7.5)
    ax2.set_xticks(x)
    ax2.set_xticklabels(noms, rotation=28, ha="right", fontsize=8.5)
    ax2.set_ylabel("Nombre de materiaux K")
    ax2.grid(axis="y", linestyle="--", alpha=0.35)
    ax2.legend(
        handles=[
            Patch(color="#718096", label="K_gt"),
            Patch(color="#2f855a", label="K_pred exact"),
            Patch(color="#c53030", label="K_pred ecart"),
        ],
        loc="upper right",
        ncol=3,
        frameon=False,
    )

    fig.suptitle(titre_complet, fontsize=9.2, fontweight="bold", y=0.985)
    fig.tight_layout(rect=(0, 0, 1, 0.89))
    sortie_png = Path(sortie_png)
    sortie_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(sortie_png, dpi=dpi, facecolor="white")
    plt.close(fig)
    return sortie_png


def ecrire_json(chemin: Path, contenu: Any) -> Path:
    """Ecrit un JSON UTF-8 propre et cree les dossiers parents si besoin."""
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(contenu, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return chemin
