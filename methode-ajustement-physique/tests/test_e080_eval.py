"""Tests unitaires autonomes pour le harnais E080 (`matseg.e080_fusion_regions`)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
from PIL import Image
import pytest

from donnees import evaluation as eval_socle
from matseg import e080_fusion_regions as e080
from matseg.types_regions import ConfigFusion, ConfigPhotometrie, DonneesRegions, ResultatFusion


def _creer_verite_disque(
    racine_data: Path,
    jeu: str,
    objet: str,
    gt: np.ndarray,
    pure: np.ndarray,
    tier: str = "d8",
    pose: int = 0,
) -> None:
    dossier = racine_data / jeu / objet / "verite" / tier / f"pose_{pose:02d}"
    dossier.mkdir(parents=True, exist_ok=True)
    Image.fromarray(gt.astype(np.uint8)).save(dossier / "materiau.png")
    Image.fromarray((pure.astype(np.uint8) * 255)).save(dossier / "purete.png")


def _creer_donnees_regions_synthetiques(
    objet: str,
    h: int = 24,
    w: int = 24,
    mode_decoupage: str = "geo",
) -> DonneesRegions:
    """Fabrique une mini-scene 24x24 a 4 regions (2 moities gauche/droite, haut/bas)."""
    masque = np.zeros((h, w), dtype=bool)
    masque[2 : h - 2, 2 : w - 2] = True

    carte_reg = np.full((h, w), -1, dtype=np.int32)
    mid_y, mid_x = h // 2, w // 2
    carte_reg[2:mid_y, 2:mid_x] = 0
    carte_reg[mid_y : h - 2, 2:mid_x] = 1
    carte_reg[2:mid_y, mid_x : w - 2] = 2
    carte_reg[mid_y : h - 2, mid_x : w - 2] = 3

    n_reg = 4
    n_tranches = 6
    poids = np.array([float((carte_reg == r).sum()) for r in range(n_reg)], dtype=np.float64)
    centres = np.array(
        [[0.0, 0.0, 0.0], [0.0, 10.0, 0.0], [10.0, 0.0, 0.0], [10.0, 10.0, 0.0]],
        dtype=np.float64,
    )
    normales = np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float64), (n_reg, 1))
    aretes = np.array([[0, 1], [0, 2], [1, 3], [2, 3]], dtype=np.int32)
    longueurs = np.array([10.0, 10.0, 10.0, 10.0], dtype=np.float64)

    exces = np.zeros((n_reg, 2, n_tranches, 3), dtype=np.float64)
    if objet != "rock":
        exces[2:, :, 0, :] = 4.0
    poids_ang = np.full((n_reg, 2, n_tranches), 10.0, dtype=np.float64)
    compte_ang = np.full((n_reg, 2, n_tranches), 10, dtype=np.int32)
    compte_sat = np.zeros((n_reg, 2, n_tranches), dtype=np.int32)
    taux_sat = np.zeros((n_reg, 2, n_tranches), dtype=np.float64)
    chi_spec = np.zeros((n_reg, 2, 2), dtype=np.float64)
    poids_chi = np.full((n_reg, 2), 5.0, dtype=np.float64)

    if objet == "rock":
        albedo_rvb = np.full((n_reg, 3), 0.35, dtype=np.float64)
        albedo_lab = np.array(
            [[50.0, 0.1, -0.1], [50.2, -0.1, 0.1], [49.9, 0.0, 0.1], [50.1, 0.1, 0.0]],
            dtype=np.float64,
        )
    else:
        albedo_rvb = np.array(
            [[0.6, 0.2, 0.2], [0.6, 0.2, 0.2], [0.2, 0.5, 0.7], [0.2, 0.5, 0.7]],
            dtype=np.float64,
        )
        albedo_lab = np.array(
            [[55.0, 35.0, 15.0], [54.5, 34.5, 14.8], [52.0, -10.0, -25.0], [51.8, -9.8, -24.5]],
            dtype=np.float64,
        )

    rgb_moy = np.zeros((h, w, 3), dtype=np.float32)
    for r in range(n_reg):
        rgb_moy[carte_reg == r] = albedo_rvb[r].astype(np.float32)

    return DonneesRegions(
        n_regions=n_reg,
        n_tranches=n_tranches,
        tranches_centres_deg=np.array([2.0, 6.0, 11.0, 18.0, 28.5, 47.5], dtype=np.float64),
        poids_px=poids,
        centres_3d=centres,
        normales_moy=normales,
        aretes=aretes,
        longueurs_aretes=longueurs,
        exces_rvb=exces,
        exces_brut_rvb=exces * 0.05,
        poids_ang=poids_ang,
        compte_ang=compte_ang,
        compte_sature=compte_sat,
        taux_sature=taux_sat,
        chi_spec=chi_spec,
        poids_chi=poids_chi,
        albedo_rvb=albedo_rvb,
        albedo_lab=albedo_lab,
        gains_led=np.ones(30, dtype=np.float64),
        sigma_diffus=0.01,
        carte_regions=carte_reg,
        masque=masque,
        meta={"objet": objet, "mode_decoupage": mode_decoupage, "rgb_moy": rgb_moy},
    )


@pytest.mark.parametrize("mode_couleur", ["geo_albedo", "geo_rvb"])
def test_pipeline_bout_en_bout_calibrer_predire_noter_figures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode_couleur: str
):
    data_root = tmp_path / "data"
    sortie = tmp_path / "run_e080"
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(data_root))

    h, w = 24, 24
    masque = np.zeros((h, w), dtype=bool)
    masque[2 : h - 2, 2 : w - 2] = True

    # Verite rock : homogene (1 seule classe)
    gt_rock = np.where(masque, 1, 0).astype(np.uint8)
    pure_rock = masque.copy()
    _creer_verite_disque(data_root, "martine", "rock", gt_rock, pure_rock)

    # Verite s01_sphere_coupee : 2 classes separees en x = w // 2, purete=False sur la frontiere
    # (verifie que f1_frontieres est bien calcule SANS purete)
    gt_s01 = np.zeros((h, w), dtype=np.uint8)
    gt_s01[2 : h - 2, 2 : w // 2] = 1
    gt_s01[2 : h - 2, w // 2 : w - 2] = 2
    pure_s01 = masque.copy()
    pure_s01[:, w // 2 - 1 : w // 2 + 1] = False
    _creer_verite_disque(data_root, e080.BANC, "s01_sphere_coupee", gt_s01, pure_s01)

    appels_extraire: list[tuple[str, int, str]] = []

    def fake_extraire(
        jeu: str,
        objet: str,
        tier: str = "d8",
        n_vues: int = 8,
        pose_cible: int = 0,
        cfg: ConfigPhotometrie | None = None,
        cache_dir: Path | None = None,
    ) -> DonneesRegions:
        mode = cfg.mode_decoupage if cfg is not None else "geo"
        appels_extraire.append((objet, n_vues, mode))
        return _creer_donnees_regions_synthetiques(objet, h=h, w=w, mode_decoupage=mode)

    def fake_calibrer(
        donnees_rock: DonneesRegions,
        donnees_spheres: list[DonneesRegions] | None = None,
        cfg_base: ConfigFusion | None = None,
    ) -> dict[str, float]:
        return {"tau_loc": 2.4, "tau_glob": 2.9, "poids_albedo": 0.4}

    def fake_fusionner(donnees: DonneesRegions, cfg: ConfigFusion) -> ResultatFusion:
        objet = donnees.meta["objet"]
        if objet == "rock":
            labels = np.zeros(donnees.n_regions, dtype=np.int32)
            k_final = 1
        elif cfg.variante_albedo in ("A", "C"):
            # Variante A/C : petite erreur volontaire sur la region 3 pour differencier A de D
            labels = np.array([0, 0, 1, 0], dtype=np.int32)
            k_final = 2
        else:
            # Variante B/D : partition exacte gauche/droite
            labels = np.array([0, 0, 1, 1], dtype=np.int32)
            k_final = 2
        conf = np.array([0.95, 0.80, 0.90, 0.30], dtype=np.float64)
        return ResultatFusion(
            labels_regions=labels,
            k_rag1=k_final,
            k_final=k_final,
            confiance_regions=conf,
            est_conducteur=np.zeros(donnees.n_regions, dtype=bool),
            n_fusions_rag1=2,
            n_fusions_rag2=0,
            n_vetos=1 if objet != "rock" else 0,
            carte_labels=None,
            diagnostics={"variante": cfg.variante_albedo},
        )

    monkeypatch.setattr(e080, "extraire_regions_scene", fake_extraire)
    monkeypatch.setattr(e080, "calibrer_seuils_hors_banc", fake_calibrer)
    monkeypatch.setattr(e080, "fusionner_regions", fake_fusionner)

    # 1. Calibrer
    cal = e080.calibrer(dossier=sortie, vues=[1, 8], variantes=["A", "B", "C", "D"], device="cpu",
                        decoupage_rvb=mode_couleur == "geo_rvb")
    assert cal["verite_open_count"] == 0
    assert (sortie / "calibration.json").is_file()
    cal_lu = json.loads((sortie / "calibration.json").read_text(encoding="utf-8"))
    assert cal_lu["verite_open_count"] == 0
    assert set(cal["seuils"]["8"].keys()) == {"A", "B", "C", "D"}

    # 2. Predire (dry-run filtre sur rock et s01_sphere_coupee)
    man = e080.predire(
        dossier=sortie,
        vues=[1, 8],
        variantes=["A", "B", "C", "D"],
        scenes=["rock", "s01_sphere_coupee"],
        device="cpu",
    )
    assert man["verite_open_count"] == 0
    assert (sortie / "predictions_manifest.json").is_file()
    man_lu = json.loads((sortie / "predictions_manifest.json").read_text(encoding="utf-8"))
    assert man_lu["verite_open_count"] == 0

    # Verification directe de la couverture 100 % Q16 sur tous les npz
    for obj in ("rock", "s01_sphere_coupee"):
        for sv in ("1", "8"):
            with np.load(sortie / "predictions" / f"{obj}_v{sv}.npz") as z:
                m_z = z["masque"].astype(bool)
                for var in ("constante", "couleur", "A", "B", "C", "D"):
                    carte = z[f"pred_{var}"]
                    assert (carte[m_z] >= 0).all()
                    assert (carte[~m_z] == -1).all()

    # 3. Noter
    notes = e080.noter(dossier=sortie)
    assert (sortie / "notes.json").is_file()

    # Sur rock (homogene) : f1_frontieres vaut None (sanitise depuis NaN), K=1, couverture=1.0
    m_rock_d = notes["scenes"]["rock"]["vues"]["8"]["variantes"]["D"]
    assert m_rock_d["couverture_masque"] == 1.0
    assert m_rock_d["k_pred_total"] == 1
    assert m_rock_d["k_gt"] == 1
    assert m_rock_d["frontieres_tol1"]["f1"] is None
    assert m_rock_d["frontieres_tol1"]["n_vrai"] == 0
    assert m_rock_d["frontieres_tol1"]["densite_fausses"] == 0.0

    # Sur s01_sphere_coupee (multi-materiaux) : D retrouve la frontiere exacte -> F1 == 1.0 et ARI == 1.0
    m_s01_d = notes["scenes"]["s01_sphere_coupee"]["vues"]["8"]["variantes"]["D"]
    assert m_s01_d["couverture_masque"] == 1.0
    assert m_s01_d["ari"] == pytest.approx(1.0)
    assert m_s01_d["miou"] == pytest.approx(1.0)
    assert m_s01_d["miou_sym"] == pytest.approx(1.0)
    assert m_s01_d["frontieres_tol1"]["f1"] == pytest.approx(1.0)
    assert m_s01_d["frontieres_tol2"]["f1"] == pytest.approx(1.0)
    assert m_s01_d["frontieres_tol1"]["n_vrai"] > 0

    # Le mode est fixé par la calibration et doit suivre jusqu'à la notation.
    diag = man["scenes"]["s01_sphere_coupee"]["vues"]["8"]["diag"]
    assert [diag[v]["mode_decoupage"] for v in "ABCD"] == ["geo", mode_couleur, "geo", mode_couleur]
    cons_s01 = notes["scenes"]["s01_sphere_coupee"]["vues"]["8"]["conservation_decoupage"]
    assert cons_s01["geo"]["a_max"] == pytest.approx(1.0)
    assert cons_s01[mode_couleur]["a_max"] == pytest.approx(1.0)

    # Verification directe de donnees.evaluation.f1_frontieres (NaN sur homogene, 1.0 sur exact)
    res_hom = eval_socle.f1_frontieres(np.zeros_like(gt_rock), gt_rock, garder=masque, tolerance=1)
    assert math.isnan(res_hom["f1"])
    res_exact = eval_socle.f1_frontieres(np.where(gt_s01 == 1, 7, 3), gt_s01, garder=masque, tolerance=1)
    assert res_exact["f1"] == pytest.approx(1.0)

    # 4. Figures (generation reelle de PNG 5 panneaux lisibles par PIL)
    pngs = e080.figures(dossier=sortie)
    assert len(pngs) == 4
    attendu_png = sortie / "figures" / "s01_sphere_coupee_v8.png"
    assert attendu_png in pngs
    assert attendu_png.is_file() and attendu_png.stat().st_size > 1024
    with Image.open(attendu_png) as im:
        assert im.format == "PNG"
        assert im.size[0] > im.size[1]
        assert im.size[0] >= 1000

    # Affichage du resume sans erreur
    e080.afficher_resume(notes)


def test_garde_anti_fuite_verite_bloque_en_calibrer_et_predire(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    verite = tmp_path / "verite" / "pose_00"
    verite.mkdir(parents=True)
    fichier = verite / "materiau.png"
    fichier.write_bytes(b"secret")

    def fuite_extraire(*args, **kwargs):
        with open(fichier, "rb") as fh:
            fh.read()
        raise AssertionError("La fuite aurait du etre bloquee avant lecture.")

    monkeypatch.setattr(e080, "extraire_regions_scene", fuite_extraire)
    with pytest.raises(RuntimeError, match="Fuite verite/"):
        e080.calibrer(dossier=tmp_path / "out_cal", vues=[1], variantes=["A"])

    # Teste aussi le blocage dans predire()
    out_pred = tmp_path / "out_pred"
    out_pred.mkdir(parents=True)
    (out_pred / "calibration.json").write_text(
        json.dumps({"vues": [1], "variantes": ["A"], "seuils": {"1": {"A": {}}}, "lambda_couleur": {"1": 1.0}}),
        encoding="utf-8",
    )
    with pytest.raises(RuntimeError, match="Fuite verite/"):
        e080.predire(dossier=out_pred, vues=[1], variantes=["A"], scenes=["rock"])


def test_couverture_q16_et_parseur_cli():
    masque = np.zeros((8, 8), dtype=bool)
    masque[1:7, 1:7] = True
    carte = np.full((8, 8), -1, dtype=np.int32)
    carte[2, 2] = 0
    carte[5, 5] = 1
    rep = e080._assurer_couverture_masque(carte, masque)
    assert (rep[masque] >= 0).all()
    assert (rep[~masque] == -1).all()

    args = e080._construire_parseur().parse_args(
        ["tout", "--sortie", "runs/test", "--vues", "1", "8", "--variantes", "A", "D", "--device", "cuda", "--micro-pentes"]
    )
    assert args.etape == "tout"
    assert args.vues == [1, 8]
    assert args.variantes == ["A", "D"]
    assert args.device == "cuda"
    assert args.micro_pentes is True


def test_scenes_interdites_plate_et_straw_hat_absentes_et_bloquees():
    noms_eval = {obj for _, obj, _ in e080.SCENES_EVAL}
    nom_calib = e080.SCENE_CALIB[1]
    assert "plate" not in noms_eval
    assert "straw_hat" not in noms_eval
    assert nom_calib not in {"plate", "straw_hat"}
    assert len(e080.SCENES_EVAL) == 8

    for interdit in ("plate", "straw_hat"):
        with pytest.raises(ValueError, match="interdite"):
            e080._selectionner_scenes([interdit])
        with pytest.raises(ValueError, match="interdite"):
            e080.charger_verite_pose("martine", interdit)


def test_script_slurm_e080_vulcan():
    script = Path(__file__).resolve().parents[1] / "cluster" / "e080_vulcan.sbatch"
    assert script.is_file()
    texte = script.read_text(encoding="utf-8")

    assert "#SBATCH --account=aip-hervete" in texte
    assert "#SBATCH --gres=gpu:l40s:1" in texte
    assert "#SBATCH --mem=" in texte
    assert "#SBATCH --cpus-per-task=8" in texte
    assert "#SBATCH --time=02:00:00" in texte
    assert "module purge" in texte
    assert "module load python/3.13" in texte
    assert "HF_HUB_OFFLINE=1" in texte
    assert "PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True" in texte
    assert "MATERIALS_SEG_DATA=" in texte
    assert "matseg.e080_fusion_regions tout" in texte
    assert "--device cuda" in texte
    assert "rtree" not in texte.lower()


def test_garde_verite_bloque_lots_fermes_et_pil(tmp_path: Path):
    from matseg.types_regions import GARDE_VERITE

    # Bloque en permanence meme HORS `with GARDE_VERITE:` (plate, straw_hat, S30)
    for nom in ("plate", "straw_hat", "s30_30001_demo"):
        with pytest.raises(RuntimeError, match="lot ferme"):
            open(tmp_path / nom / "materiau.png", "rb")

    # Bloque verite/ via PIL.Image.open et open() a l'interieur de GARDE_VERITE
    ver = tmp_path / "verite" / "pose_00"
    ver.mkdir(parents=True)
    img_path = ver / "materiau.png"
    Image.fromarray(np.ones((4, 4), dtype=np.uint8)).save(img_path)
    with pytest.raises(RuntimeError, match="Fuite verite/"):
        with GARDE_VERITE:
            Image.open(img_path)


def test_noter_evalue_sur_gt_annote_sans_filtre_purete(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    data_root = tmp_path / "data"
    sortie = tmp_path / "run_gt"
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(data_root))

    h, w = 16, 16
    masque = np.ones((h, w), dtype=bool)
    gt = np.ones((h, w), dtype=np.uint8)
    gt[:, 8:] = 2
    gt[0, :] = 255  # non annote -> doit etre exclu
    # Purete masque la moitie droite de la classe 1 : si on filtrait par purete, une erreur sur x=6..7 passerait inapercue
    pure = np.ones((h, w), dtype=bool)
    pure[:, 6:8] = False
    _creer_verite_disque(data_root, e080.BANC, "s01_sphere_coupee", gt, pure)

    pred_ok = np.where(gt == 2, 1, 0).astype(np.int32)
    pred_err_bord = pred_ok.copy()
    pred_err_bord[:, 6:8] = 1  # erreur uniquement la ou purete=False

    (sortie / "predictions").mkdir(parents=True)
    (sortie / "predictions_manifest.json").write_text(
        json.dumps(
            {
                "vues": [8],
                "variantes": ["A"],
                "verite_open_count": 0,
                "scenes": {
                    "s01_sphere_coupee": {
                        "jeu": e080.BANC,
                        "tier": "d8",
                        "vues": {"8": {"fichier": "s01_sphere_coupee_v8.npz"}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    np.savez(
        sortie / "predictions" / "s01_sphere_coupee_v8.npz",
        masque=masque,
        carte_regions_geo=np.zeros((h, w), dtype=np.int32),
        carte_regions_geo_albedo=np.zeros((h, w), dtype=np.int32),
        pred_A=pred_err_bord,
        pred_constante=np.zeros((h, w), dtype=np.int32),
        pred_couleur=pred_ok,
    )
    notes = e080.noter(dossier=sortie)
    m_a = notes["scenes"]["s01_sphere_coupee"]["vues"]["8"]["variantes"]["A"]
    # Sur gt_annote (sans purete), l'erreur sur x=6..7 doit faire chuter ari < 0.85, tandis que ari_pur reste 1.0
    assert m_a["ari"] < 0.85
    assert m_a["ari_pur"] == pytest.approx(1.0)

