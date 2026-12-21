"""Contrat de donnees partage pour le pivot E080 (regions denses, photometrie corrigee et fusion RAG).

Ce module ne contient que les dataclasses d'interface entre :
- `matseg.photometrie_dense` (extraction physique, gains LED P8, regions compactes 2D/3D)
- `matseg.fusion_rag_dense` (VarPro dielectrique/conducteur, fusion locale RAG-1 et non locale RAG-2)
- `matseg.e080_fusion_regions` (CLI calibrer/predire/noter/figures, garde verite/, SLURM Vulcan)
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any

import numpy as np

_MOTIF_S30 = re.compile(r"(^|[_/\-])(30\d{3}|reserve_s30|lot_reserve)([_/\-.]|$)")
_SEGMENTS_FERMES = frozenset({"plate", "straw_hat"})


class _GardeVerite:
    """Interdit toute ouverture de chemin `verite/` hors notation et bloque en permanence les lots fermes (re-entrant).

    Couvre `sys.addaudithook` (installe des l'import du module), ainsi que les lecteurs C++/externes
    `OpenEXR.File`, `OpenEXR.InputFile`, `PIL.Image.open`, `matseg.mesures.lire_exr`, `cv2.imread` et `imageio`.
    Releve une erreur dans `__exit__` si une ouverture a ete enregistree malgre un bloc `except` avalant l'exception.
    """

    def __init__(self) -> None:
        self.actif = False
        self.ouvertures: list[str] = []
        self._installe = False
        self._profondeur = 0
        self._orig_openexr_file: Any = None
        self._orig_openexr_inputfile: Any = None
        self._orig_lire_exr: Any = None
        self._orig_pil_open: Any = None
        self._orig_cv2_imread: Any = None
        self._orig_imageio: list[tuple[Any, str, Any]] = []
        self._assurer_hook()

    def _assurer_hook(self) -> None:
        if not self._installe:
            sys.addaudithook(self._hook)
            self._installe = True

    def _verifier_chemin(self, brut: Any, *, verifier_verite: bool = True) -> None:
        if brut is None or isinstance(brut, (int, float)):
            return
        try:
            texte = os.fsdecode(brut)
        except TypeError:
            texte = str(brut)
        absolu = os.path.abspath(texte).replace("\\", "/").lower()
        relatif = texte.replace("\\", "/").lower()
        segments_abs = [s for s in absolu.split("/") if s]
        segments_rel = [s for s in relatif.split("/") if s]
        interdit_ferme = any(
            (seg in _SEGMENTS_FERMES)
            or seg.startswith("plate_")
            or seg.startswith("straw_hat_")
            or bool(_MOTIF_S30.search(seg))
            for seg in (*segments_abs, *segments_rel)
        )
        if interdit_ferme:
            if self.actif:
                self.ouvertures.append(absolu)
            raise RuntimeError(f"Fuite lot ferme (plate/straw_hat/S30) detectee : {absolu}")
        if not (verifier_verite and self.actif):
            return
        interdit_verite = (
            "/verite/" in absolu
            or absolu.endswith("/verite")
            or "/verite/" in relatif
            or relatif.startswith("verite/")
            or relatif == "verite"
        )
        if interdit_verite:
            self.ouvertures.append(absolu)
            raise RuntimeError(f"Fuite verite/ detectee hors notation : {absolu}")

    def _hook(self, event: str, args: tuple[Any, ...]) -> None:
        if event in ("open", "os.listdir", "os.scandir") and args:
            self._verifier_chemin(args[0], verifier_verite=self.actif)

    def _installer_enveloppes_exr(self) -> None:
        garde = self
        try:
            import OpenEXR  # type: ignore

            orig_file = OpenEXR.File
            self._orig_openexr_file = orig_file

            def _file_protege(chemin: Any, *args: Any, **kwargs: Any) -> Any:
                garde._verifier_chemin(chemin)
                return orig_file(chemin, *args, **kwargs)

            OpenEXR.File = _file_protege

            if hasattr(OpenEXR, "InputFile"):
                orig_in = OpenEXR.InputFile
                self._orig_openexr_inputfile = orig_in

                def _inputfile_protege(chemin: Any, *args: Any, **kwargs: Any) -> Any:
                    garde._verifier_chemin(chemin)
                    return orig_in(chemin, *args, **kwargs)

                OpenEXR.InputFile = _inputfile_protege
        except Exception:
            self._orig_openexr_file = None
            self._orig_openexr_inputfile = None

        mesures_mod = sys.modules.get("matseg.mesures")
        if mesures_mod is not None and hasattr(mesures_mod, "lire_exr"):
            orig_lire = mesures_mod.lire_exr
            self._orig_lire_exr = orig_lire

            def _lire_exr_protege(chemin: Any) -> Any:
                garde._verifier_chemin(chemin)
                return orig_lire(chemin)

            mesures_mod.lire_exr = _lire_exr_protege
        else:
            self._orig_lire_exr = None

        try:
            from PIL import Image as _PilImage  # type: ignore

            orig_pil = _PilImage.open
            self._orig_pil_open = orig_pil

            def _pil_protege(chemin: Any, *args: Any, **kwargs: Any) -> Any:
                garde._verifier_chemin(chemin)
                return orig_pil(chemin, *args, **kwargs)

            _PilImage.open = _pil_protege
        except Exception:
            self._orig_pil_open = None

        cv2_mod = sys.modules.get("cv2")
        if cv2_mod is not None and hasattr(cv2_mod, "imread"):
            orig_cv2 = cv2_mod.imread
            self._orig_cv2_imread = orig_cv2

            def _cv2_protege(chemin: Any, *args: Any, **kwargs: Any) -> Any:
                garde._verifier_chemin(chemin)
                return orig_cv2(chemin, *args, **kwargs)

            cv2_mod.imread = _cv2_protege
        else:
            self._orig_cv2_imread = None

        self._orig_imageio = []
        for mod_name in ("imageio", "imageio.v2", "imageio.v3"):
            mod = sys.modules.get(mod_name)
            if mod is not None and hasattr(mod, "imread"):
                orig_im = mod.imread
                self._orig_imageio.append((mod, "imread", orig_im))

                def _im_protege(chemin: Any, *args: Any, _orig: Any = orig_im, **kwargs: Any) -> Any:
                    garde._verifier_chemin(chemin)
                    return _orig(chemin, *args, **kwargs)

                mod.imread = _im_protege

    def _restaurer_enveloppes_exr(self) -> None:
        if self._orig_openexr_file is not None or self._orig_openexr_inputfile is not None:
            try:
                import OpenEXR  # type: ignore

                if self._orig_openexr_file is not None:
                    OpenEXR.File = self._orig_openexr_file
                if self._orig_openexr_inputfile is not None:
                    OpenEXR.InputFile = self._orig_openexr_inputfile
            except Exception:
                pass
            self._orig_openexr_file = None
            self._orig_openexr_inputfile = None
        if self._orig_lire_exr is not None:
            mesures_mod = sys.modules.get("matseg.mesures")
            if mesures_mod is not None:
                mesures_mod.lire_exr = self._orig_lire_exr
            self._orig_lire_exr = None
        if self._orig_pil_open is not None:
            try:
                from PIL import Image as _PilImage  # type: ignore

                _PilImage.open = self._orig_pil_open
            except Exception:
                pass
            self._orig_pil_open = None
        if self._orig_cv2_imread is not None:
            cv2_mod = sys.modules.get("cv2")
            if cv2_mod is not None:
                cv2_mod.imread = self._orig_cv2_imread
            self._orig_cv2_imread = None
        for mod, attr, orig_im in self._orig_imageio:
            setattr(mod, attr, orig_im)
        self._orig_imageio = []

    def __enter__(self) -> "_GardeVerite":
        self._assurer_hook()
        if self._profondeur == 0:
            self.ouvertures.clear()
            self.actif = True
            self._installer_enveloppes_exr()
        self._profondeur += 1
        return self

    def __exit__(self, exc_type: Any, *_: Any) -> None:
        self._profondeur = max(0, self._profondeur - 1)
        if self._profondeur == 0:
            self.actif = False
            self._restaurer_enveloppes_exr()
            if self.ouvertures and exc_type is None:
                raise RuntimeError(f"Fuite verite/ detectee pendant la garde : {self.ouvertures[0]}")


GARDE_VERITE = _GardeVerite()

TRANCHES_DEFAUT: tuple[tuple[float, float], ...] = (
    (0.0, 4.0),
    (4.0, 8.0),
    (8.0, 14.0),
    (14.0, 22.0),
    (22.0, 35.0),
    (35.0, 60.0),
)

# Tranches angulaires fines pres du pic speculaire (P8, independantes des LED) pour limiter la dispersion intra-tranche des miroirs
TRANCHES_FINES: tuple[tuple[float, float], ...] = (
    (0.0, 2.0),
    (2.0, 4.5),
    (4.5, 8.0),
    (8.0, 13.0),
    (13.0, 20.0),
    (20.0, 30.0),
    (30.0, 45.0),
    (45.0, 60.0),
)


@dataclass(frozen=True)
class ConfigPhotometrie:
    """Reglages d'extraction photometrique et de decoupage en petites regions compactes."""

    taille_region_mm: float = 2.0
    mode_decoupage: str = "geo"  # "geo" (variantes A, C) ou "geo_albedo" (variantes B, D)
    tranches_theta_h: tuple[tuple[float, float], ...] = TRANCHES_DEFAUT
    seuil_diffus_deg: float = 25.0
    min_led_diffus: int = 4
    seuil_nl: float = 0.25
    seuil_nv: float = 0.20
    seuil_saturation: float = 0.90
    bruit_a: float = 5e-9
    bruit_b: float = 2.4e-5
    calibrer_gains: bool = True
    calculer_micro_pentes: bool = False
    poids_albedo_decoupage: float = 1.0
    poids_spec_decoupage: float = 1.0
    cos_discontinuite: float = 0.8191520442889918  # cos(35 deg)
    echelle_rvb: tuple[float, float, float] | None = None
    corriger_rebond_cavite: bool = False
    calibrer_gains_couleur: bool = False
    version_schema: str = "e085-v3"


@dataclass
class DonneesRegions:
    """Statistiques suffisantes a 2 plis par region compacte et graphe d'adjacence."""

    n_regions: int
    n_tranches: int
    tranches_centres_deg: np.ndarray   # [B], float64
    poids_px: np.ndarray               # [R], float64 (aire / nombre de pixels)
    centres_3d: np.ndarray             # [R, 3], float64 (mm)
    normales_moy: np.ndarray           # [R, 3], float64 (unitaires)
    aretes: np.ndarray                 # [E, 2], int32 (u < v)
    longueurs_aretes: np.ndarray       # [E], float64 (pixels de frontiere commune)
    # Statistiques a 2 plis disjoints (pli 0 et pli 1)
    exces_rvb: np.ndarray              # [R, 2, B, 3], float64 (reflectance speculaire normalisee en bruit de scene, NaN si vide)
    exces_brut_rvb: np.ndarray         # [R, 2, B, 3], float64 (en unites (I/E - rho*nl)*nv*echelle, NaN si vide)
    poids_ang: np.ndarray              # [R, 2, B], float64 (somme des poids effectifs, 0 si vide)
    compte_ang: np.ndarray             # [R, 2, B], int32 (observations valides non saturees)
    compte_sature: np.ndarray          # [R, 2, B], int32 (pics satures non ombres)
    taux_sature: np.ndarray            # [R, 2, B], float64 in [0, 1]
    chi_spec: np.ndarray               # [R, 2, 2], float64 (log(R/G), log(B/G) speculaire non sature, NaN si vide)
    poids_chi: np.ndarray              # [R, 2], float64
    albedo_rvb: np.ndarray             # [R, 3], float64 (diffus hors reflet, NaN si vide)
    albedo_lab: np.ndarray             # [R, 3], float64 (CIELab, NaN si vide)
    gains_led: np.ndarray              # [M], float64 (P8, M arbitraire)
    sigma_diffus: float
    micro_relief: np.ndarray | None = None    # [R, 4], float64 optionnel (gx_rms, gy_rms, aniso, shadow_mad)
    carte_regions: np.ndarray | None = None   # [H, W], int32 (-1 hors masque, 0..R-1 sur 100 % du masque)
    masque: np.ndarray | None = None          # [H, W], bool
    rgb_moy: np.ndarray | None = None         # [H, W, 3], float32 optionnel (image moyenne pose cible)
    # Resume compact par pixel touche pour affinage de frontieres post-fusion (optionnel, zero effet si K == 1)
    px_hit_y: np.ndarray | None = None        # [N_hit], int32
    px_hit_x: np.ndarray | None = None        # [N_hit], int32
    px_spec_etroit: np.ndarray | None = None  # [N_hit, 3], float32 (exces moyen normalise sur tranches < 15 deg)
    px_w_etroit: np.ndarray | None = None     # [N_hit], float32 (poids total sur tranches < 15 deg)
    px_taux_sat: np.ndarray | None = None     # [N_hit], float32 (taux saturation sur tranches < 15 deg)
    px_lab: np.ndarray | None = None          # [N_hit, 3], float32 (albedo CIELab par pixel)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConfigFusion:
    """Hyperparametres du moteur de fusion RAG-1 (local) + RAG-2 (non local) + K (P4)."""

    variante_albedo: str = "A"  # "A", "B", "C" ou "D" (plan S30)
    tau_loc: float = 2.5
    tau_glob: float = 3.0
    poids_albedo: float = 0.35
    poids_metal: float = 1.5
    poids_sature: float = 1.5
    poids_relief: float = 1.0
    facteur_derive_locale: float = 1.25
    min_obs_region: int = 8
    min_poids_veto: float = 2.0
    seuil_veto_fraction: float = 0.50
    min_pixels_composante: int = 12
    nu_student: float = 4.0
    n_atomes_ggx: int = 12
    device: str = "cpu"


@dataclass
class ResultatFusion:
    """Sortie complete de la fusion RAG (couverture 100 % Q16 et K estime P4)."""

    labels_regions: np.ndarray                # [R], int32 in 0..K-1
    k_rag1: int
    k_final: int
    confiance_regions: np.ndarray             # [R], float64 in [0, 1]
    est_conducteur: np.ndarray                # [R], bool
    n_fusions_rag1: int
    n_fusions_rag2: int
    n_vetos: int
    carte_labels: np.ndarray | None = None    # [H, W], int32 (0..K-1 sur masque, -1 hors masque)
    diagnostics: dict[str, Any] = field(default_factory=dict)
