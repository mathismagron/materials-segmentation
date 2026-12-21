"""Tests du moteur de fusion E080 (RAG-1, RAG-2, VarPro) sur des grilles de regions synthetiques.

Les profils de reflet sont calcules ici de facon independante du module (GGX echantillonne finement sur les vraies
bornes des tranches), puis bruites pli par pli avec la variance 1 / poids_ang attendue par le contrat.
"""

from dataclasses import replace

import numpy as np
import pytest

from matseg.fusion_rag_dense import ajuster_varpro_region, calibrer_seuils_hors_banc, fusionner_regions
from matseg.types_regions import TRANCHES_DEFAUT, ConfigFusion, DonneesRegions

TRANCHES = {
    4: ((0.0, 5.0), (5.0, 12.0), (12.0, 25.0), (25.0, 60.0)),
    6: TRANCHES_DEFAUT,
    8: ((0.0, 3.0), (3.0, 6.0), (6.0, 10.0), (10.0, 15.0), (15.0, 22.0), (22.0, 32.0), (32.0, 45.0), (45.0, 60.0)),
}
SIGMA_BRUT = 0.01
PAS_MM = 2.0
DIELECTRIQUE = np.full(3, 0.04)
OR = np.array([1.0, 0.78, 0.35])
ACIER = np.array([0.56, 0.57, 0.58])


def profil_ggx(alpha, f0, bornes):
    out = np.zeros((len(bornes), 3))
    for b, (lo, hi) in enumerate(bornes):
        t = np.radians(np.linspace(lo, hi, 257)[:-1] + 0.5 * (hi - lo) / 256)
        a2 = alpha * alpha
        d = a2 / (np.pi * (np.cos(t) ** 2 * (a2 - 1) + 1) ** 2)
        out[b] = (d * np.sin(t)).sum() / np.sin(t).sum() / 4.0 * np.asarray(f0)
    return out


def ari(a, b):
    a = np.unique(np.asarray(a), return_inverse=True)[1]
    b = np.unique(np.asarray(b), return_inverse=True)[1]
    table = np.zeros((a.max() + 1, b.max() + 1))
    np.add.at(table, (a, b), 1)
    comb = lambda x: x * (x - 1) / 2.0
    s_ij = comb(table).sum()
    s_a = comb(table.sum(1)).sum()
    s_b = comb(table.sum(0)).sum()
    attendu = s_a * s_b / comb(a.size)
    maxi = 0.5 * (s_a + s_b)
    return 1.0 if maxi == attendu else float((s_ij - attendu) / (maxi - attendu))


def scene(materiaux, carte_mat, *, couleurs=None, palette=None, px=3, seed=0, n_tranches=6, n_led=30,
          echelle_w=1.0, aveugles=(), relief=False):
    """Grille de regions de 2 mm. `carte_mat` donne le materiau de chaque region, `couleurs` sa couleur diffuse."""
    rng = np.random.default_rng(seed)
    bornes = TRANCHES[n_tranches]
    centres_t = np.array([0.5 * (lo + hi) for lo, hi in bornes])
    w_base = np.interp(centres_t, [2.0, 6.0, 11.0, 18.0, 28.5, 47.5], [3.0, 5.0, 8.0, 12.0, 20.0, 30.0])
    w_base = w_base * echelle_w
    carte_mat = np.asarray(carte_mat)
    h, l = carte_mat.shape
    r = h * l
    couleurs = np.zeros_like(carte_mat) if couleurs is None else np.asarray(couleurs)
    palette = palette or {0: (60.0, 0.0, 0.0), 1: (45.0, 40.0, 30.0), 2: (70.0, -35.0, 20.0), 3: (30.0, 10.0, -40.0)}
    aveugles = set(aveugles)
    etroit = centres_t < 15.0
    ex = np.full((r, 2, n_tranches, 3), np.nan)
    exb = np.full((r, 2, n_tranches, 3), np.nan)
    pa = np.zeros((r, 2, n_tranches))
    ca = np.zeros((r, 2, n_tranches), np.int32)
    cs = np.zeros((r, 2, n_tranches), np.int32)
    taux = np.zeros((r, 2, n_tranches))
    chi = np.full((r, 2, 2), np.nan)
    pchi = np.zeros((r, 2))
    lab = np.zeros((r, 3))
    profils = {}
    for k, m in materiaux.items():
        mu_b = profil_ggx(m["alpha"], m.get("f0", DIELECTRIQUE), bornes)
        mu_n = np.asarray(m["profil_norm"](centres_t)) if "profil_norm" in m else mu_b / SIGMA_BRUT
        profils[k] = (mu_b, mu_n)
    for i in range(r):
        y, x = divmod(i, l)
        lab[i] = palette[int(couleurs[y, x])]
        if i in aveugles:
            continue
        m = materiaux[int(carte_mat[y, x])]
        mu_b, mu_n = profils[int(carte_mat[y, x])]
        if callable(m.get("alpha_xy")):
            al = m["alpha_xy"](x * PAS_MM, y * PAS_MM)
            mu_b = profil_ggx(al, m.get("f0", DIELECTRIQUE), bornes)
            mu_n = mu_b / SIGMA_BRUT
        w = w_base[None, :] * rng.uniform(0.8, 1.2, (2, n_tranches))
        pa[i] = w
        ex[i] = mu_n[None] + rng.normal(0.0, 1.0, (2, n_tranches, 3)) / np.sqrt(w)[..., None]
        exb[i] = mu_b[None] + SIGMA_BRUT * rng.normal(0.0, 1.0, (2, n_tranches, 3)) / np.sqrt(w)[..., None]
        ca[i] = np.round(w).astype(np.int32)
        t = np.asarray(m.get("taux", np.zeros(n_tranches)), dtype=float)
        cs[i] = np.round(ca[i] * t / np.maximum(1.0 - t, 1e-6)).astype(np.int32)
        taux[i] = cs[i] / np.maximum(ca[i] + cs[i], 1)
        if "masquer_sature" in m:
            for b in np.where(t >= m["masquer_sature"])[0]:
                pa[i, :, b] = 0.0
                ex[i, :, b] = np.nan
                exb[i, :, b] = np.nan
                ca[i, :, b] = 0
        cw = w[:, etroit].sum(1)
        pchi[i] = cw
        f0 = np.asarray(m.get("f0", DIELECTRIQUE))
        chi_vrai = np.array([np.log(f0[0] / f0[1]), np.log(f0[2] / f0[1])])
        chi[i] = chi_vrai[None] + rng.normal(0.0, 0.05, (2, 2)) / np.sqrt(cw)[:, None]
    ids = np.arange(r).reshape(h, l)
    aretes, longueurs = [], []
    for y in range(h):
        for x in range(l):
            if x + 1 < l:
                aretes.append((ids[y, x], ids[y, x + 1]))
                longueurs.append(px)
            if y + 1 < h:
                aretes.append((ids[y, x], ids[y + 1, x]))
                longueurs.append(px)
    centres = np.stack([np.tile(np.arange(l), h) * PAS_MM, np.repeat(np.arange(h), l) * PAS_MM, np.zeros(r)], 1)
    carte = np.kron(ids, np.ones((px, px), dtype=np.int32)).astype(np.int32)
    micro = None
    if relief:
        micro = np.stack([np.asarray(materiaux[int(k)].get("relief", np.zeros(4)), float) for k in carte_mat.ravel()])
        micro = micro + rng.normal(0.0, 0.02, micro.shape)
    d = DonneesRegions(
        n_regions=r,
        n_tranches=n_tranches,
        tranches_centres_deg=centres_t,
        poids_px=np.full(r, float(px * px)),
        centres_3d=centres.astype(np.float64),
        normales_moy=np.tile([0.0, 0.0, 1.0], (r, 1)),
        aretes=np.asarray(aretes, dtype=np.int32),
        longueurs_aretes=np.asarray(longueurs, dtype=np.float64),
        exces_rvb=ex,
        exces_brut_rvb=exb,
        poids_ang=pa,
        compte_ang=ca,
        compte_sature=cs,
        taux_sature=taux,
        chi_spec=chi,
        poids_chi=pchi,
        albedo_rvb=np.clip(lab / 100.0, 0, 1),
        albedo_lab=lab,
        gains_led=1.0 + 0.05 * rng.standard_normal(n_led),
        sigma_diffus=SIGMA_BRUT,
        micro_relief=micro,
        carte_regions=carte,
        masque=np.ones(carte.shape, dtype=bool),
    )
    return d, carte_mat.ravel()


def bandes(h, l, n=3, axe=1):
    idx = np.arange(l if axe == 1 else h) * n // (l if axe == 1 else h)
    return np.tile(idx, (h, 1)) if axe == 1 else np.tile(idx[:, None], (1, l))


MAT = {"alpha": 0.45}
BRILLANT = {"alpha": 0.2}


def test_varpro_dielectrique_conducteur_et_rugosite():
    cfg = ConfigFusion()
    bornes = TRANCHES[6]
    c = np.array([0.5 * (a + b) for a, b in bornes])
    w = np.tile([3.0, 5.0, 8.0, 12.0, 20.0, 30.0], (2, 1)) * 10
    t0 = np.zeros((2, 6))
    rugueux = ajuster_varpro_region(np.stack([profil_ggx(0.5, DIELECTRIQUE, bornes)] * 2), w, t0,
                                    np.zeros((2, 2)), np.ones(2), c, cfg)
    lisse = ajuster_varpro_region(np.stack([profil_ggx(0.08, DIELECTRIQUE, bornes)] * 2), w, t0,
                                  np.zeros((2, 2)), np.ones(2), c, cfg)
    chi_or = np.log([OR[0] / OR[1], OR[2] / OR[1]])
    metal = ajuster_varpro_region(np.stack([profil_ggx(0.1, OR, bornes)] * 2), w, t0,
                                  np.tile(chi_or, (2, 1)), np.ones(2), c, cfg)
    assert lisse["log_alpha_eff"] < rugueux["log_alpha_eff"] - 0.5
    assert not lisse["est_conducteur"] and not rugueux["est_conducteur"]
    assert metal["est_conducteur"]
    assert metal["erreur_conducteur"] < metal["erreur_dielectrique"]
    assert metal["f0_rvb"][0] > metal["f0_rvb"][2]

    vide = ajuster_varpro_region(np.full((2, 6, 3), np.nan), np.zeros((2, 6)), t0, np.full((2, 2), np.nan),
                                 np.zeros(2), c, cfg)
    assert not vide["valide"] and not vide["est_conducteur"] and np.isnan(vide["log_alpha_eff"])

    e_sat = np.full((2, 6, 3), 0.002)
    e_sat[:, 0] = np.nan
    w_sat = w.copy()
    w_sat[:, 0] = 0.0
    t_sat = np.zeros((2, 6))
    t_sat[:, 0] = 0.8
    sat = ajuster_varpro_region(e_sat, w_sat, t_sat, np.zeros((2, 2)), np.ones(2), c, cfg)
    non_sat = ajuster_varpro_region(e_sat, w_sat, np.zeros((2, 6)), np.zeros((2, 2)), np.ones(2), c, cfg)
    assert sat["valide"] and np.isfinite(sat["erreur"])
    assert non_sat["f0_eff"] < 1e-6
    assert sat["f0_eff"] > 5e-5
    assert (sat["prediction"][0] >= 0.95 * 0.002 * 1.8).all()
    assert np.allclose(sat["prediction"][1:], 0.002, atol=2e-4)


@pytest.mark.parametrize("variante", ["A", "B"])
def test_invariance_recoloration_diffuse_a_b(variante):
    h, l = 15, 15
    mats = {0: {"alpha": 0.15}, 1: {"alpha": 0.45}, 2: {"alpha": 0.3, "f0": np.full(3, 0.6)}}
    carte = bandes(h, l, 3, axe=1)
    d1, vrai = scene(mats, carte, couleurs=bandes(h, l, 3, axe=0), seed=3)
    d2, _ = scene(mats, carte, couleurs=(bandes(h, l, 3, axe=0) + bandes(h, l, 3, axe=1)) % 3 + 1, seed=3)
    assert not np.allclose(d1.albedo_lab, d2.albedo_lab)
    cfg = ConfigFusion(variante_albedo=variante)
    r1 = fusionner_regions(d1, cfg)
    r2 = fusionner_regions(d2, cfg)
    assert r1.k_final == r2.k_final == 3
    assert np.array_equal(r1.labels_regions, r2.labels_regions)
    assert np.array_equal(r1.carte_labels, r2.carte_labels)
    assert ari(r1.labels_regions, r2.labels_regions) == 1.0
    assert ari(r1.labels_regions, vrai) > 0.95


def test_bande_minoritaire_s02c():
    h, l = 24, 42
    carte = np.zeros((h, l), dtype=int)
    carte[:, 20] = 1
    assert abs(carte.mean() - 0.024) < 0.001
    d, vrai = scene({0: MAT, 1: {"alpha": 0.3}}, carte, seed=11)
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 2
    lab = res.labels_regions.reshape(h, l)
    bande = lab[:, 20]
    classe_bande = np.bincount(bande).argmax()
    pred = lab == classe_bande
    iou = (pred & (carte == 1)).sum() / (pred | (carte == 1)).sum()
    assert iou >= 0.90
    gauche, droite = lab[:, :20], lab[:, 21:]
    assert np.unique(gauche).size == 1 and np.unique(droite).size == 1
    assert gauche[0, 0] == droite[0, 0] != classe_bande
    assert not res.est_conducteur.any()


def test_rag2_reunit_deux_composantes_disjointes():
    h, l = 10, 21
    carte = np.zeros((h, l), dtype=int)
    carte[:, 10] = 1
    d, vrai = scene({0: MAT, 1: {"alpha": 0.08, "f0": np.full(3, 0.05)}}, carte, seed=12)
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert res.k_rag1 >= 3
    assert res.n_vetos >= h
    assert res.n_fusions_rag2 >= 1
    assert res.k_final == 2 and ari(res.labels_regions, vrai) == 1.0


def rampe(x0, longueur, a0=0.25, a1=0.45):
    return lambda x, y: float(np.clip(a0 + (a1 - a0) * (x - x0) / longueur, min(a0, a1), max(a0, a1)))


@pytest.mark.parametrize("longueur", [12.0, 25.0])
def test_rampe_continue_s06b(longueur):
    h, l = 10, 36
    d, _ = scene({0: {"alpha": 0.3, "alpha_xy": rampe(24.0, longueur)}}, np.zeros((h, l), int), seed=5)
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 1


def test_veines_continues_s06b_et_marche_temoin():
    h, l = 10, 36
    veines = lambda x, y: float(np.clip(0.35 + 0.15 * np.sin(2 * np.pi * x / 52.0), 0.25, 0.45))
    d, _ = scene({0: {"alpha": 0.3, "alpha_xy": veines}}, np.zeros((h, l), int), seed=6)
    assert fusionner_regions(d, ConfigFusion(variante_albedo="D")).k_final == 1
    marche = lambda x, y: 0.25 if x < 36.0 else 0.45
    d2, _ = scene({0: {"alpha": 0.3, "alpha_xy": marche}}, np.zeros((h, l), int), seed=6)
    assert fusionner_regions(d2, ConfigFusion(variante_albedo="A")).k_final == 2


def test_derive_forte_absorbee_mais_marche_franche_coupee():
    h, l = 10, 28
    haut = profil_ggx(0.1, DIELECTRIQUE, TRANCHES[6]) / SIGMA_BRUT
    bas = profil_ggx(0.45, DIELECTRIQUE, TRANCHES[6]) / SIGMA_BRUT

    def interp(frac_fn):
        return {k: {"alpha": 0.3, "profil_norm": (lambda c, f=frac: (1 - f) * bas + f * haut)}
                for k, frac in frac_fn.items()}

    fractions = {x: float(np.clip((x - 8) / 6.0, 0.0, 1.0)) for x in range(l)}
    carte = np.tile(np.arange(l), (h, 1))
    d, _ = scene(interp(fractions), carte, seed=8, echelle_w=40.0)
    cfg = ConfigFusion(variante_albedo="A")
    res = fusionner_regions(d, cfg)
    assert res.diagnostics["n_aretes_derive"] >= h
    assert res.diagnostics["n_fusions_derive"] >= 1
    assert res.k_final == 1
    marche = {x: 0.0 if x < 15 else 1.0 for x in range(l)}
    d2, _ = scene(interp(marche), carte, seed=8, echelle_w=40.0)
    res2 = fusionner_regions(d2, cfg)
    assert res2.k_final == 2
    assert res2.n_vetos >= h


def test_or_contre_acier_q14():
    h, l = 12, 16
    carte = np.zeros((h, l), int)
    carte[:, 8:] = 1
    commun = profil_ggx(0.1, np.full(3, 0.6), TRANCHES[6]) / SIGMA_BRUT
    mats = {0: {"alpha": 0.1, "f0": OR, "profil_norm": lambda c: commun},
            1: {"alpha": 0.1, "f0": ACIER, "profil_norm": lambda c: commun}}
    d, vrai = scene(mats, carte, seed=21)
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 2
    assert ari(res.labels_regions, vrai) == 1.0
    assert res.est_conducteur.all()
    mats_meme = {0: mats[0], 1: {**mats[1], "f0": OR}}
    d2, _ = scene(mats_meme, carte, seed=21)
    assert fusionner_regions(d2, ConfigFusion(variante_albedo="A")).k_final == 1


def test_micro_relief_q15_tissu_contre_caoutchouc():
    h, l = 12, 16
    carte = np.zeros((h, l), int)
    carte[:, 8:] = 1
    tissu = {"alpha": 0.6, "relief": np.array([0.30, 0.28, 0.10, 0.20])}
    caoutchouc = {"alpha": 0.6, "relief": np.array([0.08, 0.07, 0.02, 0.05])}
    d, vrai = scene({0: tissu, 1: caoutchouc}, carte, seed=23, relief=True)
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 2 and ari(res.labels_regions, vrai) == 1.0
    assert fusionner_regions(replace(d, micro_relief=None), ConfigFusion(variante_albedo="A")).k_final == 1


def test_saturation_moka_pot():
    h, l = 12, 16
    carte = np.zeros((h, l), int)
    carte[:, :8] = 1
    taux = np.array([0.6, 0.6, 0.0, 0.0, 0.0, 0.0])
    plastique = {"alpha": 0.6}
    alu = {"alpha": 0.6, "taux": taux}
    d, vrai = scene({0: plastique, 1: alu}, carte, seed=13)
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 2
    assert ari(res.labels_regions, vrai) == 1.0
    d2, _ = scene({0: plastique, 1: plastique}, carte, seed=13)
    assert fusionner_regions(d2, ConfigFusion(variante_albedo="A")).k_final == 1


@pytest.mark.parametrize("variante", ["A", "C"])
def test_couverture_q16_ilots_aveugles(variante):
    h, l = 14, 16
    carte = np.zeros((h, l), int)
    carte[:, 8:] = 1
    aveugles = {3 * l + 3, 7 * l + 12, 10 * l + 5, 0}
    aveugles |= {y * l + x for y in range(5, 8) for x in range(6, 9)}
    d, vrai = scene({0: MAT, 1: BRILLANT}, carte, seed=17, aveugles=aveugles)
    assert (d.poids_ang[sorted(aveugles)] == 0).all()
    res = fusionner_regions(d, ConfigFusion(variante_albedo=variante))
    assert res.k_final == 2
    assert res.labels_regions.min() >= 0 and res.labels_regions.max() == res.k_final - 1
    assert (res.carte_labels[d.masque] >= 0).all()
    assert (res.carte_labels[d.masque] < res.k_final).all()
    observe = np.array([i not in aveugles for i in range(h * l)])
    assert ari(res.labels_regions[observe], vrai[observe]) == 1.0
    assert res.confiance_regions[sorted(aveugles)].max() < res.confiance_regions[observe].min()
    assert ((res.confiance_regions >= 0) & (res.confiance_regions <= 1)).all()


def _ilot_entre_deux(couleur_ilot):
    h, l = 8, 10
    carte = np.zeros((h, l), int)
    carte[:, 5:] = 1
    d, _ = scene({0: MAT, 1: BRILLANT}, carte, couleurs=carte + 1, seed=19)
    r = d.n_regions
    gauche, droite = 3 * l + 4, 3 * l + 5

    def ajouter(champ, valeur):
        return np.concatenate([np.asarray(champ), np.asarray(valeur)[None]], 0)

    lab_ilot = d.albedo_lab[gauche] if couleur_ilot == "gauche" else d.albedo_lab[droite]
    return replace(
        d,
        n_regions=r + 1,
        poids_px=ajouter(d.poids_px, 9.0),
        centres_3d=ajouter(d.centres_3d, [9.0, 6.0, 1.0]),
        normales_moy=ajouter(d.normales_moy, [0.0, 0.0, 1.0]),
        aretes=np.concatenate([d.aretes, [[gauche, r], [droite, r]]]).astype(np.int32),
        longueurs_aretes=np.concatenate([d.longueurs_aretes, [3.0, 3.0]]),
        exces_rvb=ajouter(d.exces_rvb, np.full((2, 6, 3), np.nan)),
        exces_brut_rvb=ajouter(d.exces_brut_rvb, np.full((2, 6, 3), np.nan)),
        poids_ang=ajouter(d.poids_ang, np.zeros((2, 6))),
        compte_ang=ajouter(d.compte_ang, np.zeros((2, 6), np.int32)),
        compte_sature=ajouter(d.compte_sature, np.zeros((2, 6), np.int32)),
        taux_sature=ajouter(d.taux_sature, np.zeros((2, 6))),
        chi_spec=ajouter(d.chi_spec, np.full((2, 2), np.nan)),
        poids_chi=ajouter(d.poids_chi, np.zeros(2)),
        albedo_rvb=ajouter(d.albedo_rvb, [0.5, 0.5, 0.5]),
        albedo_lab=ajouter(d.albedo_lab, lab_ilot),
        carte_regions=None,
        masque=None,
    ), gauche, droite


def test_albedo_departage_aveugle_seulement_en_c_d():
    for variante in ("C", "D"):
        for cote in ("gauche", "droite"):
            d, g, dr = _ilot_entre_deux(cote)
            res = fusionner_regions(d, ConfigFusion(variante_albedo=variante))
            attendu = res.labels_regions[g] if cote == "gauche" else res.labels_regions[dr]
            assert res.labels_regions[-1] == attendu
    sorties = []
    for cote in ("gauche", "droite"):
        d, _, _ = _ilot_entre_deux(cote)
        sorties.append(fusionner_regions(d, ConfigFusion(variante_albedo="A")).labels_regions)
    assert np.array_equal(sorties[0], sorties[1])


def test_calibration_hors_banc():
    h, l = 10, 10
    rock, _ = scene({0: {"alpha": 0.6}}, np.zeros((h, l), int), couleurs=bandes(h, l, 2, axe=1), seed=31)
    mate, _ = scene({0: {"alpha": 0.7}}, np.zeros((8, 8), int), seed=32)
    brillante, _ = scene({0: {"alpha": 0.08, "f0": np.full(3, 0.05)}}, np.zeros((8, 8), int), seed=33)
    seuils = calibrer_seuils_hors_banc(rock, [mate, brillante])
    for cle in ("tau_loc", "tau_glob", "poids_albedo", "q95_rock", "q99_rock"):
        assert np.isfinite(seuils[cle])
    assert seuils["q95_rock"] <= seuils["q99_rock"] < seuils["tau_loc"] <= seuils["tau_glob"]
    assert seuils["spheres_separees"] == 1.0
    cfg = ConfigFusion(tau_loc=seuils["tau_loc"], tau_glob=seuils["tau_glob"], poids_albedo=seuils["poids_albedo"])
    temoin, _ = scene({0: {"alpha": 0.6}}, np.zeros((12, 12), int), couleurs=bandes(12, 12, 3, axe=0), seed=99)
    for variante in ("A", "D"):
        assert fusionner_regions(temoin, replace(cfg, variante_albedo=variante)).k_final == 1
    carte = np.zeros((12, 12), int)
    carte[:, 6:] = 1
    paire, vrai = scene({0: {"alpha": 0.6}, 1: {"alpha": 0.15}}, carte, seed=98)
    res = fusionner_regions(paire, replace(cfg, variante_albedo="A"))
    assert res.k_final == 2 and ari(res.labels_regions, vrai) == 1.0


@pytest.mark.parametrize("n_tranches,n_led", [(4, 12), (8, 45), (4, 45), (8, 12)])
def test_independance_dispositif_p8(n_tranches, n_led):
    h, l = 12, 14
    carte = np.zeros((h, l), int)
    carte[:, 7:] = 1
    d, vrai = scene({0: MAT, 1: {"alpha": 0.15}}, carte, seed=41, n_tranches=n_tranches, n_led=n_led)
    assert d.gains_led.size == n_led and d.n_tranches == n_tranches
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert res.diagnostics["n_led"] == n_led
    assert res.k_final == 2
    assert ari(res.labels_regions, vrai) >= 0.95


def test_conducteur_porte_par_f0_sans_faux_positif_dielectrique():
    h, l = 10, 12
    carte = np.zeros((h, l), int)
    d, _ = scene({0: {"alpha": 0.5, "f0": np.array([0.045, 0.04, 0.036])}}, carte, seed=51)
    # Bruit de chromaticite speculaire sur un dielectrique mat (f0 ~ 0.04) : jamais classe conducteur
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert not res.est_conducteur.any()
    assert res.k_final == 1


def test_saturation_par_tranche_etroite_non_diluee():
    h, l = 10, 16
    carte = np.zeros((h, l), int)
    carte[:, 8:] = 1
    # Saturation uniquement sur la tranche 0 [0, 3 deg] (les tranches 1..7 restent a 0)
    taux_miroir = np.array([0.55, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0])
    d, vrai = scene({0: {"alpha": 0.6}, 1: {"alpha": 0.6, "taux": taux_miroir}}, carte, seed=52, n_tranches=8)
    res = fusionner_regions(d, ConfigFusion(variante_albedo="A"))
    assert res.k_final == 2 and ari(res.labels_regions, vrai) == 1.0


def test_affinement_pixels_bord_noop_si_k1_et_sans_albedo_en_ab():
    h, l = 10, 14
    carte = np.zeros((h, l), int)
    d1, _ = scene({0: MAT}, carte, seed=53)
    ys, xs = np.nonzero(d1.masque)
    d1_px = replace(
        d1,
        px_hit_y=ys.astype(np.int32),
        px_hit_x=xs.astype(np.int32),
        px_spec_etroit=np.zeros((len(ys), 3)),
        px_w_etroit=np.ones(len(ys)),
        px_taux_sat=np.zeros(len(ys)),
        px_lab=np.tile([50.0, 30.0, -20.0], (len(ys), 1)),
    )
    res_k1 = fusionner_regions(d1_px, ConfigFusion(variante_albedo="D"), affiner_pixels=True)
    assert res_k1.k_final == 1 and (res_k1.carte_labels[d1.masque] == 0).all()

    carte2 = np.zeros((h, l), int)
    carte2[:, 7:] = 1
    d2, _ = scene({0: MAT, 1: BRILLANT}, carte2, seed=54)
    ys2, xs2 = np.nonzero(d2.masque)
    spec_px = np.where((xs2 < 7 * 3)[:, None], 0.2, 8.0) * np.ones((len(ys2), 3))
    d2_a = replace(
        d2,
        px_hit_y=ys2.astype(np.int32),
        px_hit_x=xs2.astype(np.int32),
        px_spec_etroit=spec_px,
        px_w_etroit=np.full(len(ys2), 10.0),
        px_taux_sat=np.zeros(len(ys2)),
        px_lab=np.where((ys2 < 15)[:, None], [60.0, 40.0, 20.0], [30.0, -30.0, -20.0]),
    )
    d2_b = replace(d2_a, px_lab=np.where((xs2 < 21)[:, None], [20.0, -10.0, 50.0], [80.0, 10.0, -40.0]))
    for var in ("A", "B"):
        r_a = fusionner_regions(d2_a, ConfigFusion(variante_albedo=var), affiner_pixels=True)
        r_b = fusionner_regions(d2_b, ConfigFusion(variante_albedo=var), affiner_pixels=True)
        assert np.array_equal(r_a.carte_labels, r_b.carte_labels)


def test_micro_relief_12d_porte_directionnelle_surface_lisse():
    """Sur surface lisse (faible energie de pente), la derive 0/0 d'anisotropie/h4 ne coupe pas ; un vrai relief separe."""
    h, l = 12, 16
    carte = np.zeros((h, l), int)
    carte[:, 8:] = 1
    # Deux moities lisses avec derive de bruit directionnel [2, 5, 8, 9] au limbe -> K = 1
    lisse_centre = {"alpha": 0.6, "relief": np.array([0.04, 0.03, 0.20, 0.02, 0.01, 0.25, 0.01, 0.005, 0.30, 0.20, 0.05, 0.05])}
    lisse_limbe = {"alpha": 0.6, "relief": np.array([0.07, 0.05, 0.65, 0.04, 0.02, 0.70, 0.02, 0.01, 0.75, 0.60, 0.08, 0.07])}
    d_lisse, _ = scene({0: lisse_centre, 1: lisse_limbe}, carte, seed=61, relief=True)
    res_lisse = fusionner_regions(d_lisse, ConfigFusion(variante_albedo="A"))
    assert res_lisse.k_final == 1

    # Tissu rugueux contre cuir lisse (meme BRDF diffuse) -> K = 2, ARI = 1.0
    tissu = {"alpha": 0.6, "relief": np.array([0.85, 0.60, 0.55, 0.45, 0.25, 0.50, 0.12, 0.05, 0.45, 0.65, 0.75, 0.40])}
    d_sep, vrai = scene({0: lisse_centre, 1: tissu}, carte, seed=62, relief=True)
    res_sep = fusionner_regions(d_sep, ConfigFusion(variante_albedo="A"))
    assert res_sep.k_final == 2 and ari(res_sep.labels_regions, vrai) == 1.0


