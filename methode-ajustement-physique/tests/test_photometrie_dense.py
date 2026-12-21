"""Tests synthetiques de `matseg.photometrie_dense` : autonomes, sans donnees MARTINE (`MATERIALS_SEG_DATA`)."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from matseg import photometrie_dense as pd_
from matseg.mesures import LED_EXCLUE, OMBRE, SATURE
from matseg.photometrie_dense import (
    calibrer_gains_led,
    construire_regions_depuis_table,
    extraire_micro_pentes_f14,
    hash_config_photometrie,
    rgb_vers_cielab,
)
from matseg.types_regions import ConfigPhotometrie


def dome(m, polar_min=6.0, polar_max=72.0):
    """`m` directions de lumiere (z vers la camera et la normale), polaires etalees, azimuts en spirale doree."""
    polar = np.radians(np.linspace(polar_min, polar_max, m))
    az = np.arange(m) * 2.399963
    return np.stack([np.sin(polar) * np.cos(az), np.sin(polar) * np.sin(az), np.cos(polar)], axis=1)


def obs_plan(rvb, ld, idx=None, drapeaux=None, pose=0):
    """Observation d'une vue pour des sites plats (normale et direction de vue egales a z)."""
    n, m = rvb.shape[:2]
    h = ld + np.array([0.0, 0.0, 1.0])
    h /= np.linalg.norm(h, axis=1, keepdims=True)
    theta = np.degrees(np.arccos(h[:, 2]))
    return {
        "pose": pose,
        "idx": np.arange(n) if idx is None else idx,
        "rvb": rvb,
        "E": np.ones((n, m)),
        "nl": np.broadcast_to(ld[:, 2], (n, m)).copy(),
        "nv": np.ones(n),
        "theta_h": np.broadcast_to(theta, (n, m)).copy(),
        "drapeaux": np.zeros((n, m), np.uint8) if drapeaux is None else drapeaux,
        "led_ids": np.arange(m),
        "l": np.broadcast_to(ld, (n, m, 3)).copy(),
    }


def points_isoles(n, ecart=20.0):
    p = np.zeros((n, 3))
    p[:, 0] = np.arange(n) * ecart
    nrm = np.zeros((n, 3))
    nrm[:, 2] = 1.0
    return p, nrm


SANS_ARETES = np.zeros((0, 2), np.int64)


def test_distance_rvb_symetrique_et_mesures_absentes():
    rho = np.array([[0.3, 0.1, 0.7], [0.0, 0.0, 0.0], [1.0, 0.4, 0.1], [np.nan, 0.1, 0.2]])
    brut = pd_._couleur_rvb_symetrique(rho)
    assert np.isnan(brut[-1]).all()
    assert np.all(brut[1] == 0)
    ref = pd_._normaliser_robuste(brut, pd_.SIGMA_MIN_LAB)
    assert np.all(ref[-1] == 0)
    assert np.linalg.norm(ref[0] - ref[2]) > 0
    for perm in ([1, 2, 0], [2, 0, 1], [1, 0, 2]):
        recol = pd_._couleur_rvb_symetrique(rho[:, perm])
        np.testing.assert_allclose(pd_._normaliser_robuste(recol, pd_.SIGMA_MIN_LAB), ref[:, perm])


def test_decoupage_rvb_plan_sans_reflet():
    # La permutation du diffus brut conserve les régions malgré une balance des blancs non neutre.
    ld = dome(30)
    n = 48
    points, normales = points_isoles(n, ecart=0.15)
    aretes = np.column_stack((np.arange(n - 1), np.arange(1, n)))
    rho = np.repeat([[0.25, 0.1, 0.6], [0.45, 0.35, 0.15]], n // 2, axis=0)
    cfg = ConfigPhotometrie(mode_decoupage="geo_rvb", calibrer_gains=False, echelle_rvb=(0.8, 1.0, 1.3))

    def regions(diffus, fixes=None):
        rvb = diffus[:, None, :] * ld[None, :, 2:3]
        return construire_regions_depuis_table(
            points, normales, aretes, [obs_plan(rvb, ld)], len(ld), 0.15, cfg,
            hit_y=np.zeros(n, dtype=int), hit_x=np.arange(n), masque_2d=np.ones((1, n), dtype=bool),
            regions_fixes=fixes,
        )

    a, b = regions(rho), regions(rho[:, [1, 2, 0]])
    assert a.n_regions > 1
    np.testing.assert_array_equal(a.carte_regions, b.carte_regions)
    assert not np.allclose(a.albedo_lab, b.albedo_lab)
    fixe = regions(rho, np.repeat([7, 9], n // 2))
    np.testing.assert_array_equal(fixe.carte_regions[0], np.repeat([0, 1], n // 2))
    with pytest.raises(ValueError, match="regions_fixes"):
        regions(rho, np.full(n, -1))
    assert hash_config_photometrie(cfg, "j", "o", "d8", [0]) != hash_config_photometrie(
        replace(cfg, mode_decoupage="geo_albedo"), "j", "o", "d8", [0])


# ---------------------------------------------------------------- 1. gains LED (P8)

def scene_gains(m, graine, n_sites=500, n_vues=4):
    """Sites a normales variees (sans quoi une LED proche de l'axe n'est jamais hors reflet), reflets, ombres, biais."""
    rng = np.random.default_rng(graine)
    ld = dome(m)
    u_vrai = rng.uniform(-0.2, 0.2, m)
    u_vrai -= u_vrai.mean()
    gains_vrais = np.exp(u_vrai)
    n = n_sites * n_vues
    inclin = np.radians(rng.uniform(0.0, 55.0, n))
    az = rng.uniform(0.0, 2 * np.pi, n)
    normale = np.stack([np.sin(inclin) * np.cos(az), np.sin(inclin) * np.sin(az), np.cos(inclin)], axis=1)
    nl = normale @ ld.T
    h = ld + np.array([0.0, 0.0, 1.0])
    h /= np.linalg.norm(h, axis=1, keepdims=True)
    th = np.degrees(np.arccos(np.clip(normale @ h.T, -1.0, 1.0)))
    albedo = np.exp(rng.uniform(np.log(0.05), np.log(0.9), n))
    fresnel = rng.uniform(0.8, 1.2, n)
    rad = (albedo * fresnel)[:, None] * np.clip(nl, 0.0, None) * gains_vrais[None]
    rad = rad + np.where(th < 32.0, 0.8 * np.exp(-(((th - 5.0) / 8.0) ** 2)), 0.0) * np.clip(nl, 0.0, None)
    rad = rad * (1.0 + 0.005 * rng.standard_normal((n, m)))
    queue = rng.random((n, m)) < 0.10
    rad = np.where(queue, rad * 1.3, rad)
    valide = (rng.random((n, m)) > 0.2) & (nl >= 0.25) & (normale[:, 2:3] >= 0.2)
    return gains_vrais, rad, np.ones((n, m)), nl, th, valide, np.repeat(np.arange(n_vues), n_sites)


@pytest.mark.parametrize("m", [12, 45])
def test_calibration_gains_p8_nombre_de_led_arbitraire(m):
    vrais, rad, E, nl, th, valide, vues = scene_gains(m, graine=m)
    est = calibrer_gains_led(rad, E, nl, th, valide, vues, np.arange(m), m)
    assert est.shape == (m,) and est.dtype == np.float64 and (est > 0).all()
    erreur = np.abs(est / vrais - 1.0).max()
    assert erreur <= 0.02, erreur


def test_calibration_gains_accepte_ids_led_par_ligne_et_rvb():
    vrais, rad, E, nl, th, valide, vues = scene_gains(12, graine=3, n_sites=200)
    rvb = np.repeat(rad[..., None], 3, axis=-1)
    ids = np.broadcast_to(np.arange(12), rad.shape)
    est = calibrer_gains_led(rvb, E, nl, th, valide, vues, ids, 12)
    assert np.abs(est / vrais - 1.0).max() <= 0.02


def test_calibration_gains_repli_metal_pur():
    m, n = 20, 300
    ld = dome(m)
    h = ld + np.array([0.0, 0.0, 1.0])
    th = np.degrees(np.arccos((h / np.linalg.norm(h, axis=1, keepdims=True))[:, 2]))
    th = np.broadcast_to(th, (n, m)).copy()
    nl = np.broadcast_to(ld[:, 2], (n, m)).copy()
    rad = np.where(th < 12.0, 0.5 * np.exp(-((th / 6.0) ** 2)), 0.0) * nl
    gains = calibrer_gains_led(rad, np.ones((n, m)), nl, th, np.ones((n, m), bool), np.zeros(n, int), np.arange(m), m)
    np.testing.assert_array_equal(gains, np.ones(m))


# ---------------------------------------------------------------- 2. bruit normalise a l'albedo

def test_exces_normalise_invariant_a_l_albedo():
    rng = np.random.default_rng(1)
    m, n = 45, 400
    cfg = ConfigPhotometrie(calibrer_gains=False)
    ld = dome(m)
    nl = ld[:, 2]
    sorties = {}
    for albedo in (0.1, 0.8):
        vrai = albedo * nl[None, :, None] * np.ones((n, m, 3))
        sigma = np.sqrt(cfg.bruit_a + cfg.bruit_b * vrai)
        rvb = vrai + sigma * rng.standard_normal(vrai.shape)
        p, nrm = points_isoles(n)
        d = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb, ld)], m, 0.5, cfg)
        z = d.exces_rvb * np.sqrt(d.poids_ang)[..., None]
        tranche_pure = d.tranches_centres_deg < 14.0
        vals = z[:, :, tranche_pure][np.isfinite(z[:, :, tranche_pure])]
        sorties[albedo] = vals
        assert vals.size > 1000
        assert abs(vals.mean()) < 0.08
    v_sombre, v_clair = sorties[0.1].var(), sorties[0.8].var()
    assert 0.8 < v_sombre < 2.2 and 0.8 < v_clair < 2.2
    assert 0.85 < v_sombre / v_clair < 1.18
    # les exces bruts, eux, gardent l'echelle de chaque albedo
    assert d.sigma_diffus > 0


# ---------------------------------------------------------------- 3. pics satures

def test_pics_satures_comptes_sans_polluer_l_exces():
    m, n = 45, 50
    ld = dome(m)
    cfg = ConfigPhotometrie(calibrer_gains=False)
    nl = ld[:, 2]
    rvb = 0.5 * nl[None, :, None] * np.ones((n, m, 3))
    drap = np.zeros((n, m), np.uint8)
    h = ld + np.array([0.0, 0.0, 1.0])
    th = np.degrees(np.arccos((h / np.linalg.norm(h, axis=1, keepdims=True))[:, 2]))
    sat = np.flatnonzero(th < 4.0)
    assert len(sat) >= 2
    rvb[:, sat] = 5.0
    drap[:, sat] |= SATURE
    ombre = np.flatnonzero((th > 4.0) & (th < 8.0))[:1]
    rvb[:, ombre] = 9.0
    drap[:, ombre] |= OMBRE | SATURE
    p, nrm = points_isoles(n)
    d = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb, ld, drapeaux=drap)], m, 0.5, cfg)
    assert d.compte_sature.sum() == n * len(sat)
    assert (d.taux_sature[:, :, 0] > 0).all()
    assert d.taux_sature.max() == 1.0
    assert d.meta["taux_sature_global"] > 0
    assert d.meta["taux_couverture_0_8_px"] == 1.0
    cellule_saturee = d.compte_ang[:, :, 0] == 0
    assert cellule_saturee.all()
    assert np.isnan(d.exces_brut_rvb[:, :, 0]).all()
    assert np.nanmax(np.abs(d.exces_brut_rvb)) < 1e-6
    assert d.compte_ang.sum() > 0


# ---------------------------------------------------------------- 4. log-chromaticite Q14

def test_chi_spec_separe_or_et_acier_sur_les_deux_plis():
    m, n = 45, 20
    cfg = ConfigPhotometrie(calibrer_gains=False)
    ld = dome(m)
    h = ld + np.array([0.0, 0.0, 1.0])
    th = np.degrees(np.arccos((h / np.linalg.norm(h, axis=1, keepdims=True))[:, 2]))
    lobe = np.exp(-((th / 6.0) ** 2)) * ld[:, 2]
    or_ = np.array([1.0, 0.72, 0.30])
    acier = np.array([0.85, 0.85, 0.85])
    rvb = np.concatenate([lobe[None, :, None] * or_ * np.ones((n, 1, 1)), lobe[None, :, None] * acier * np.ones((n, 1, 1))])
    p, nrm = points_isoles(2 * n)
    d = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb, ld)], m, 0.5, cfg)
    chi_or, chi_acier = d.chi_spec[:n], d.chi_spec[n:]
    assert np.isfinite(d.chi_spec).all() and (d.poids_chi > 0).all()
    attendu_or = np.array([np.log(1.0 / 0.72), np.log(0.30 / 0.72)])
    for pli in (0, 1):
        np.testing.assert_allclose(chi_or[:, pli], np.tile(attendu_or, (n, 1)), atol=0.05)
        np.testing.assert_allclose(chi_acier[:, pli], 0.0, atol=0.05)
        ecart = np.linalg.norm(chi_or[:, pli] - chi_acier[:, pli], axis=1)
        assert ecart.min() > 0.8


# ---------------------------------------------------------------- 5. lemme F1-4

def scene_f14(tissage, graine=0, bruit=5e-4, cote=40, m=24):
    rng = np.random.default_rng(graine)
    n = cote * cote
    ld = dome(m, polar_min=50.0, polar_max=70.0)
    h = ld + np.array([0.0, 0.0, 1.0])
    h /= np.linalg.norm(h, axis=1, keepdims=True)
    theta = np.degrees(np.arccos(h[:, 2]))
    xs = np.tile(np.arange(cote), cote).astype(float)
    ys = np.repeat(np.arange(cote), cote).astype(float)
    normales = np.zeros((n, 3))
    normales[:, 2] = 1.0
    if tissage:
        albedo = np.full(n, 0.5)
        tilt = np.radians(10.0) * np.sin(2 * np.pi * xs / 6.0)
        vraie = np.stack([np.sin(tilt), np.zeros(n), np.cos(tilt)], axis=1)
    else:
        albedo = np.where(((xs // 4) + (ys // 4)) % 2 == 0, 0.15, 0.85)
        vraie = normales
    r = albedo[:, None] * np.clip(vraie @ ld.T, 0.0, None)
    rad = r + bruit * rng.standard_normal(r.shape)
    from scipy import ndimage

    albedo_hat = ndimage.gaussian_filter(albedo.reshape(cote, cote), 2.0).ravel() if not tissage else albedo
    return {
        "radiances": rad,
        "irradiances": np.ones((n, m)),
        "light_dirs": np.broadcast_to(ld, (n, m, 3)).copy(),
        "normals": normales,
        "theta_h": np.broadcast_to(theta, (n, m)).copy(),
        "valide": np.ones((n, m), bool),
        "albedo_hat": albedo_hat,
        "carte_ids": np.arange(n).reshape(cote, cote),
        "pas_mm": 0.5,
    }


def test_f14_imprime_plat_verni_sans_faux_relief():
    pente_t, mad_t = extraire_micro_pentes_f14(**scene_f14(True))
    pente_p, mad_p = extraire_micro_pentes_f14(**scene_f14(False))
    assert pente_t.shape == (1600, 2) and mad_t.shape == (1600,)
    marge = np.zeros((40, 40), bool)
    marge[5:-5, 5:-5] = True
    marge = marge.ravel()
    rms_t = np.sqrt(np.nanmean(pente_t[marge] ** 2))
    rms_p = np.sqrt(np.nanmean(pente_p[marge] ** 2))
    assert rms_t > 0.06
    assert rms_p / rms_t < 0.05, (rms_p, rms_t)
    assert np.isfinite(mad_p[marge]).all()


def test_f14_site_sans_led_valide_donne_nan():
    sc = scene_f14(True)
    sc["valide"][:10] = False
    pente, mad = extraire_micro_pentes_f14(**sc)
    assert np.isnan(pente[:10]).all() and np.isnan(mad[:10]).all()


# ---------------------------------------------------------------- 6. decoupage, couverture Q16, cache

def scene_plan(cote=30, pas=0.5):
    ys, xs = np.mgrid[:cote, :cote]
    hit_y, hit_x = ys.ravel() + 2, xs.ravel() + 2
    n = cote * cote
    points = np.stack([xs.ravel() * pas, ys.ravel() * pas, np.zeros(n)], axis=1)
    nrm = np.zeros((n, 3))
    nrm[:, 2] = 1.0
    ident = np.arange(n).reshape(cote, cote)
    aretes = np.concatenate([
        np.stack([ident[:, :-1].ravel(), ident[:, 1:].ravel()], axis=1),
        np.stack([ident[:-1].ravel(), ident[1:].ravel()], axis=1),
    ])
    masque = np.zeros((cote + 6, cote + 6), bool)
    masque[1:-1, 1:-1] = True
    albedo = np.where(xs.ravel() < cote // 2, 0.15, 0.85)
    m = 30
    ld = dome(m)
    rvb = albedo[:, None, None] * ld[None, :, 2, None] * np.ones((n, m, 3))
    return points, nrm, aretes, masque, hit_y, hit_x, albedo, obs_plan(rvb, ld), m


@pytest.mark.parametrize("mode", ["geo", "geo_albedo"])
def test_decoupage_et_couverture_totale_q16(mode):
    points, nrm, aretes, masque, hit_y, hit_x, albedo, ob, m = scene_plan()
    cfg = ConfigPhotometrie(mode_decoupage=mode, taille_region_mm=4.0, calibrer_gains=False)
    d = construire_regions_depuis_table(points, nrm, aretes, [ob], m, 0.5, cfg, hit_y, hit_x, masque)
    assert d.n_regions > 1 and d.poids_px.sum() == len(points)
    assert d.carte_regions.shape == masque.shape
    assert (d.carte_regions[masque] >= 0).all() and (d.carte_regions[~masque] == -1).all()
    assert d.carte_regions.max() == d.n_regions - 1
    assert d.aretes.shape[1] == 2 and (d.aretes[:, 0] < d.aretes[:, 1]).all()
    assert len(d.longueurs_aretes) == len(d.aretes) and (d.longueurs_aretes > 0).all()
    assert d.exces_rvb.shape == (d.n_regions, 2, d.n_tranches, 3)
    assert d.albedo_lab.shape == (d.n_regions, 3)
    assert d.gains_led.shape == (m,)
    assert d.poids_ang.sum() > 0 and d.meta["taux_couverture_0_8_px"] == 1.0
    # chaque pixel de la vue appartient a la region de la carte
    np.testing.assert_array_equal(d.carte_regions[hit_y, hit_x].max(), d.n_regions - 1)
    albedo_reg = d.albedo_rvb[:, 0]
    deux_albedos = np.isfinite(albedo_reg) & (albedo_reg > 0.05)
    assert deux_albedos.all()
    clair = albedo_reg > 0.5
    if mode == "geo_albedo":
        assert clair.any() and (~clair).any()
        etiq = d.carte_regions[hit_y, hit_x]
        melange = [r for r in range(d.n_regions) if len(np.unique(albedo[etiq == r])) > 1]
        assert melange == []


def test_decoupage_inconnu_refuse():
    points, nrm, aretes, masque, hit_y, hit_x, albedo, ob, m = scene_plan(8)
    with pytest.raises(ValueError):
        construire_regions_depuis_table(points, nrm, aretes, [ob], m, 0.5, ConfigPhotometrie(mode_decoupage="x"))


def test_micro_pentes_integrees_aux_regions():
    points, nrm, aretes, masque, hit_y, hit_x, albedo, ob, m = scene_plan(24)
    cfg = ConfigPhotometrie(calibrer_gains=False, calculer_micro_pentes=True, taille_region_mm=3.0)
    d = construire_regions_depuis_table(points, nrm, aretes, [ob], m, 0.5, cfg, hit_y, hit_x, masque)
    assert d.micro_relief is not None and d.micro_relief.shape == (d.n_regions, 12)
    assert ConfigPhotometrie().calculer_micro_pentes is False


def test_hash_config_change_avec_chaque_champ():
    cfg = ConfigPhotometrie()
    base = hash_config_photometrie(cfg, "martine", "rock", "d8", [0, 5])
    assert len(base) == 16 and int(base, 16) >= 0
    assert base == hash_config_photometrie(ConfigPhotometrie(), "martine", "rock", "d8", [0, 5])
    variantes = [
        replace(cfg, taille_region_mm=1.0),
        replace(cfg, mode_decoupage="geo_albedo"),
        replace(cfg, seuil_saturation=0.8),
        replace(cfg, calibrer_gains=False),
        replace(cfg, version_schema="e080-v99"),
        replace(cfg, tranches_theta_h=((0.0, 5.0),)),
    ]
    assert len({hash_config_photometrie(c, "martine", "rock", "d8", [0, 5]) for c in variantes} | {base}) == 7
    assert hash_config_photometrie(cfg, "synthetic", "rock", "d8", [0, 5]) != base
    assert hash_config_photometrie(cfg, "martine", "lego", "d8", [0, 5]) != base
    assert hash_config_photometrie(cfg, "martine", "rock", "d4", [0, 5]) != base
    assert hash_config_photometrie(cfg, "martine", "rock", "d8", [0, 6]) != base


def test_cache_ne_relit_jamais_un_ancien_etat(tmp_path):
    points, nrm, aretes, masque, hit_y, hit_x, albedo, ob, m = scene_plan(12)
    cfg = ConfigPhotometrie(calibrer_gains=False)
    d = construire_regions_depuis_table(points, nrm, aretes, [ob], m, 0.5, cfg, hit_y, hit_x, masque)
    h1 = hash_config_photometrie(cfg, "j", "o", "d8", [0])
    h2 = hash_config_photometrie(replace(cfg, taille_region_mm=1.0), "j", "o", "d8", [0])
    base = tmp_path / f"regions_j_o_d8_{h1}"
    pd_._ecrire_cache(d, base, h1)
    relu = pd_._lire_cache(base, h1)
    assert relu is not None and relu.n_regions == d.n_regions
    np.testing.assert_allclose(relu.poids_ang, d.poids_ang)
    np.testing.assert_array_equal(relu.carte_regions, d.carte_regions)
    assert relu.micro_relief is None
    assert pd_._lire_cache(base, h2) is None
    assert pd_._lire_cache(tmp_path / f"regions_j_o_d8_{h2}", h2) is None


def test_extraire_regions_scene_cache_par_hash(tmp_path, monkeypatch):
    import contextlib
    import sys

    from matseg import mesures

    appels = []
    m, cote = 12, 10
    ld = dome(m)
    ys, xs = np.mgrid[:cote, :cote]
    n = cote * cote
    points = np.stack([xs.ravel() * 0.5, ys.ravel() * 0.5, np.zeros(n)], axis=1)
    nrm = np.tile([0.0, 0.0, 1.0], (n, 1))
    masque = np.ones((cote, cote), bool)
    ob = obs_plan(0.5 * ld[None, :, 2, None] * np.ones((n, m, 3)), ld)
    tab = {k: ob[k] for k in ("rvb", "E", "nl", "nv", "drapeaux", "l")}
    h = ld + np.array([0.0, 0.0, 1.0])
    tab["nh"] = (h / np.linalg.norm(h, axis=1, keepdims=True))[:, 2][None].repeat(n, 0)

    scene = SimpleNamespace(C=np.zeros((4, 3)), led_pos=np.zeros((m, 3)))
    monkeypatch.setattr(mesures, "charger_scene", lambda *a, **k: scene)
    # E083 charge torch (10 s d'import) : un module de remplacement suffit pour tester l'orchestration
    faux_e083 = SimpleNamespace(
        _GARDE=contextlib.nullcontext(),
        selectionner_poses=lambda s, pose_cible=0, n_vues=8: [0, 1][:n_vues],
        lancer_pixels_pose=lambda s, pose=0: {
            "masque": masque, "hit_y": ys.ravel(), "hit_x": xs.ravel(), "points": points, "normales": nrm,
            "pas_mm": 0.5,
        },
        aretes_pixels_geometriques=lambda hy, hx, p, nn, forme, pas: np.zeros((0, 2), np.int32),
    )
    monkeypatch.setitem(sys.modules, "matseg.e083_signatures_denses", faux_e083)

    def faux_mesures(s, k, *a, **kw):
        appels.append(k)
        return np.arange(n), tab

    monkeypatch.setattr(mesures, "mesures_pose", faux_mesures)
    cfg = ConfigPhotometrie(calibrer_gains=False)
    d1 = pd_.extraire_regions_scene("synthetic", "x", cfg=cfg, n_vues=2, cache_dir=tmp_path)
    assert appels == [0, 1] and d1.meta["objet"] == "x" and d1.meta["poses"] == [0, 1]
    assert d1.meta["n_leds"] == m and len(d1.meta["hash_config"]) == 16 and d1.meta["duree_s"] >= 0
    assert "taux_couverture_0_8_px" in d1.meta and "taux_couverture_0_8_reg" in d1.meta
    d2 = pd_.extraire_regions_scene("synthetic", "x", cfg=cfg, n_vues=2, cache_dir=tmp_path)
    assert appels == [0, 1]
    assert d2.meta["hash_config"] == d1.meta["hash_config"] and d2.n_regions == d1.n_regions
    pd_.extraire_regions_scene("synthetic", "x", cfg=replace(cfg, taille_region_mm=1.0), n_vues=2, cache_dir=tmp_path)
    assert appels == [0, 1, 0, 1]
    assert len(list(tmp_path.glob("*.npz"))) == 2


def test_rgb_vers_cielab():
    lab = rgb_vers_cielab(np.array([[1.0, 1.0, 1.0], [0.0, 0.0, 0.0], [-0.5, 0.2, np.nan], [0.18, 0.18, 0.18]]))
    np.testing.assert_allclose(lab[0], [100.0, 0.0, 0.0], atol=0.05)
    np.testing.assert_allclose(lab[1], [0.0, 0.0, 0.0], atol=1e-9)
    assert np.isnan(lab[2]).all()
    assert 48.0 < lab[3, 0] < 51.0 and abs(lab[3, 1]) < 0.1
    rouge = rgb_vers_cielab(np.array([1.0, 0.0, 0.0]))
    assert rouge[1] > 70.0 and 0 <= rouge[0] <= 100
    assert rgb_vers_cielab(np.array([-1.0, -1.0, -1.0]))[0] == 0.0


def test_led_exclue_ignoree():
    m, n = 20, 30
    ld = dome(m)
    cfg = ConfigPhotometrie(calibrer_gains=False)
    rvb = 0.5 * ld[None, :, 2, None] * np.ones((n, m, 3))
    drap = np.zeros((n, m), np.uint8)
    drap[:, :5] |= LED_EXCLUE
    p, nrm = points_isoles(n)
    d_all = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb, ld)], m, 0.5, cfg)
    d_ex = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb, ld, drapeaux=drap)], m, 0.5, cfg)
    assert d_ex.compte_ang.sum() < d_all.compte_ang.sum()


def test_rebond_cavite_supprime_biais_sans_fausser_queue_speculaire():
    m, n = 45, 80
    ld = dome(m)
    nl = ld[:, 2]
    h = ld + np.array([0.0, 0.0, 1.0])
    th = np.degrees(np.arccos((h / np.linalg.norm(h, axis=1, keepdims=True))[:, 2]))
    # 1. Cavite avec rebond additif b0 = 0.12 : le modele affine annule le biais negatif dans les tranches internes
    rvb_cav = (0.4 * nl[None, :, None] + 0.12) * np.ones((n, m, 3))
    p, nrm = points_isoles(n)
    d_on = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb_cav, ld)], m, 0.5,
                                           ConfigPhotometrie(calibrer_gains=False, corriger_rebond_cavite=True))
    d_off = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb_cav, ld)], m, 0.5,
                                            ConfigPhotometrie(calibrer_gains=False, corriger_rebond_cavite=False))
    interne = d_on.tranches_centres_deg < 15.0
    assert np.nanmean(d_off.exces_rvb[:, :, interne]) < -1.0
    assert abs(np.nanmean(d_on.exces_rvb[:, :, interne])) < 0.05

    # 2. Queue speculaire large (plus forte a grand nl) : b0 >= 0 ne doit PAS s'activer ni couper le lobe
    lobe_large = 0.05 * np.exp(-((th / 28.0) ** 2))
    rvb_spec = (0.3 * nl + lobe_large)[None, :, None] * np.ones((n, m, 3))
    d_s_on = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb_spec, ld)], m, 0.5,
                                             ConfigPhotometrie(calibrer_gains=False, corriger_rebond_cavite=True))
    d_s_off = construire_regions_depuis_table(p, nrm, SANS_ARETES, [obs_plan(rvb_spec, ld)], m, 0.5,
                                              ConfigPhotometrie(calibrer_gains=False, corriger_rebond_cavite=False))
    np.testing.assert_allclose(d_s_on.exces_brut_rvb, d_s_off.exces_brut_rvb, rtol=1e-6, atol=1e-9)


def test_gains_led_rvb_annule_derive_chromatique_led():
    vrais, rad, E, nl, th, valide, vues = scene_gains(18, graine=7, n_sites=300)
    # LED 5 jaunie (+15 % R, 0 % G, -18 % B) : doit etre compensee canal par canal
    teinte = np.ones((18, 3))
    teinte[5] = [1.15, 1.0, 0.82]
    rvb = rad[..., None] * teinte[None, :, :]
    cal = {"rad": rad, "rad_rvb": rvb, "E": E, "nl": nl, "th": th, "ok": valide, "vue": vues}
    gains_s, gains_c = pd_._calibrer_gains_led_rvb(cal, ConfigPhotometrie(calibrer_gains_couleur=True), 18)
    assert gains_s.shape == (18,) and gains_c.shape == (18, 3)
    ratio_rb = (gains_c[5, 0] / gains_c[5, 2]) / (1.15 / 0.82)
    assert abs(ratio_rb - 1.0) < 0.03


def test_micro_relief_o2_maille_vs_nervure_vs_imprime():
    """Verifie que les 12 descripteurs F1-4 multi-echelles + O(2) (m=0,2,4) distinguent une maille 90 deg,
    une nervure 1D et un imprime plat damier (zero faux relief), et sont invariants par rotation 2D.
    """
    cote = 40
    xs = np.tile(np.arange(cote), cote).astype(float)
    ys = np.repeat(np.arange(cote), cote).astype(float)
    carte = np.arange(cote * cote).reshape(cote, cote)
    marge = np.zeros((cote, cote), bool)
    marge[6:-6, 6:-6] = True
    sel = marge.ravel()

    # 1. Imprime plat damier : aucune fuite dans les 3 bandes ni dans h4/courbure
    p_imp, _ = extraire_micro_pentes_f14(**scene_f14(False))
    d_imp = pd_._descripteurs_micro_relief_vue(p_imp, carte, pas_mm=0.5)

    # 2. Nervure 1D (onde sur x) -> forte anisotropie 2-plis
    p_rib, _ = extraire_micro_pentes_f14(**scene_f14(True))
    d_rib = pd_._descripteurs_micro_relief_vue(p_rib, carte, pas_mm=0.5)

    # 3. Maille orthogonale 90 deg : onde sur x + onde sur y (meme amplitude) -> ordre 2 nul, ordre 4 fort !
    g1_m = 0.20 * np.sin(2.0 * np.pi * xs / 6.0)
    g2_m = 0.20 * np.sin(2.0 * np.pi * ys / 6.0)
    p_mesh = np.stack([g1_m, g2_m], axis=1)
    d_mesh = pd_._descripteurs_micro_relief_vue(p_mesh, carte, pas_mm=0.5)

    # Energie fine+moyenne : imprime << nervure
    e_imp = float(np.sqrt(np.nanmean((d_imp["bandes"][0, sel] + d_imp["bandes"][1, sel]) ** 2)))
    e_rib = float(np.sqrt(np.nanmean((d_rib["bandes"][0, sel] + d_rib["bandes"][1, sel]) ** 2)))
    assert e_imp < 0.05 * e_rib

    # Maille orthogonale : ordre 2 ~ 0, ordre 4 (h4) nettement > 0.3
    gm = d_mesh["bandes"][0, sel] + d_mesh["bandes"][1, sel]
    mxx, myy, mxy = np.mean(gm[:, 0] ** 2), np.mean(gm[:, 1] ** 2), np.mean(gm[:, 0] * gm[:, 1])
    aniso_mesh = np.hypot(mxx - myy, 2.0 * mxy) / (mxx + myy + 1e-12)
    h4_mesh = float(np.hypot(d_mesh["re4"][sel].sum(), d_mesh["im4"][sel].sum()) / (d_mesh["den4"][sel].sum() + 1e-12))
    assert aniso_mesh < 0.10
    assert h4_mesh > 0.30

    # Invariance O(2) exacte de l'harmonique h4 par rotation arbitraire (37 deg) du repere tangent (g1, g2)
    th = np.radians(37.0)
    c, s = np.cos(th), np.sin(th)
    p_rot = np.stack([c * p_mesh[:, 0] - s * p_mesh[:, 1], s * p_mesh[:, 0] + c * p_mesh[:, 1]], axis=1)
    d_rot = pd_._descripteurs_micro_relief_vue(p_rot, carte, pas_mm=0.5)
    h4_rot = float(np.hypot(d_rot["re4"][sel].sum(), d_rot["im4"][sel].sum()) / (d_rot["den4"][sel].sum() + 1e-12))
    assert abs(h4_rot - h4_mesh) < 1e-6


@pytest.mark.parametrize("n_leds,directionnel", [(16, False), (48, False), (20, True)])
def test_p8_multi_bancs_sans_hypothese_30_led(n_leds, directionnel):
    """P8 : valide extraction, calibration des gains et fusion sur 16 LED, 48 LED et 20 sources paralleles a l'infini."""
    from matseg.fusion_rag_dense import fusionner_regions
    from matseg.types_regions import ConfigFusion

    cote = 20
    ys, xs = np.mgrid[:cote, :cote]
    hit_y, hit_x = ys.ravel() + 1, xs.ravel() + 1
    n = cote * cote
    pts = np.stack([xs.ravel() * 1.0, ys.ravel() * 1.0, np.zeros(n)], axis=1)
    nrm = np.tile([0.0, 0.0, 1.0], (n, 1))
    ident = np.arange(n).reshape(cote, cote)
    aretes = np.concatenate([
        np.stack([ident[:, :-1].ravel(), ident[:, 1:].ravel()], axis=1),
        np.stack([ident[:-1].ravel(), ident[1:].ravel()], axis=1),
    ])
    masque = np.zeros((cote + 2, cote + 2), bool)
    masque[1:-1, 1:-1] = True
    ld = dome(n_leds, polar_min=4.0, polar_max=72.0)
    rng = np.random.default_rng(100 + n_leds)
    gains_vrais = np.exp(rng.uniform(-0.15, 0.15, n_leds))
    gains_vrais /= np.exp(np.mean(np.log(gains_vrais)))
    E = np.ones((n, n_leds)) if directionnel else (1.0 + 0.05 * rng.standard_normal((n, n_leds))).clip(0.5, 1.5)
    h = ld + np.array([0.0, 0.0, 1.0])
    h /= np.linalg.norm(h, axis=1, keepdims=True)
    th = np.degrees(np.arccos(h[:, 2]))

    # 1. Objet homogene mat -> gains retrouves sur toutes les LED hors reflet (theta_h >= 25 deg) et K = 1
    rvb_hom = (0.4 * ld[None, :, 2] * E * gains_vrais[None, :])[..., None] * np.ones((1, 1, 3))
    ob_hom = obs_plan(rvb_hom + 5e-4 * rng.standard_normal(rvb_hom.shape), ld)
    ob_hom["E"] = E
    cfg_p = ConfigPhotometrie(mode_decoupage="geo", taille_region_mm=3.0, calibrer_gains=True)
    d_hom = construire_regions_depuis_table(pts, nrm, aretes, [ob_hom], n_leds, 1.0, cfg_p, hit_y, hit_x, masque)
    assert d_hom.gains_led.shape == (n_leds,)
    diff_leds = th >= cfg_p.seuil_diffus_deg
    assert diff_leds.sum() >= 4
    g_est = d_hom.gains_led[diff_leds] / np.exp(np.mean(np.log(d_hom.gains_led[diff_leds])))
    g_ref = gains_vrais[diff_leds] / np.exp(np.mean(np.log(gains_vrais[diff_leds])))
    assert float(np.max(np.abs(g_est / g_ref - 1.0))) < 0.02
    res_hom = fusionner_regions(d_hom, ConfigFusion(variante_albedo="A"))
    assert res_hom.k_final == 1

    # 2. Deux materiaux de meme albedo (mat vs brillant) -> K = 2, couverture 100 % Q16
    spec_lobe = 0.45 * np.exp(-((th / 10.0) ** 2))
    est_brill = xs.ravel() >= (cote // 2)
    rvb_2 = rvb_hom.copy()
    rvb_2[est_brill] += (spec_lobe[None, :] * E[est_brill] * gains_vrais[None, :])[..., None]
    ob_2 = obs_plan(rvb_2 + 5e-4 * rng.standard_normal(rvb_2.shape), ld)
    ob_2["E"] = E
    d_2 = construire_regions_depuis_table(pts, nrm, aretes, [ob_2], n_leds, 1.0, cfg_p, hit_y, hit_x, masque)
    res_2 = fusionner_regions(d_2, ConfigFusion(variante_albedo="A"))
    assert res_2.k_final == 2
    assert (res_2.carte_labels[masque] >= 0).all()


