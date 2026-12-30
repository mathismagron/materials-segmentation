"""E180 : la lecture apprise au pixel. Conventions des photos fabriquées, cartes, fiabilité, et le chemin des vraies photos."""

import math

import numpy as np
import pytest
import torch

from labo import reflets as R

DEV = "cpu"


def _condition(m=R.PAQUET, graine=0):
    g = torch.Generator().manual_seed(graine)
    v, l, bon = R.dispositif(max(1, m // R.PAQUET), DEV, g)
    rep = lambda x: x.repeat_interleave(R.PAQUET, 0)
    return rep(v), rep(l), rep(bon), g


def _matiere(m, pente=0.0, rugosite=0.1, f0=0.04, sens=0.0, allonge=1.0, graine=0):
    k = R.N * R.FIN
    t = torch.zeros(m, 8, k * k)
    h = torch.Generator().manual_seed(graine)
    t[:, :2] = pente * torch.randn(m, 2, k * k, generator=h)
    t[:, 2], t[:, 3], t[:, 4], t[:, 5], t[:, 6], t[:, 7] = 1, 1, rugosite * allonge, rugosite, sens, f0
    return t


def _cartes(t, rho, graine=0):
    m = len(t)
    v, l, bon, _ = _condition(m, graine)
    I = R.eclairer(t, v, l, torch.full((m,), rho)).view(m, l.shape[1], R.N * R.FIN, -1)
    I = torch.nn.functional.avg_pool2d(I, R.FIN)
    return R.cartes(I, bon, torch.ones(m, R.N, R.N, dtype=torch.bool), v, l)


def test_les_lampes_et_la_camera_sont_devant():
    v, l, bon, _ = _condition(80)
    assert v[:, 2].min() >= 0.5 - 1e-6 and torch.allclose(l.norm(dim=-1), torch.ones(l.shape[:2]), atol=1e-5)
    angle = torch.rad2deg(torch.acos((l * v[:, None]).sum(-1).clamp(-1, 1)))
    assert angle.min() > 3.9 and angle.max() < 62.1 and bon.float().mean() > 0.6


def test_un_mat_plat_ne_laisse_rien_et_un_reflet_se_voit():
    mat, brille = (_cartes(_matiere(80, 0.0, 0.2, f), 0.5) for f in (0.0, 0.05))  # dix conditions : de biais, aucune lampe ne tombe près du miroir
    assert mat[:, 2:16].abs().max() < 0.02
    assert brille[:, 9:16].abs().mean() > 5 * mat[:, 9:16].abs().mean() + 1e-3


def test_un_reflet_ne_depend_pas_de_la_couleur():
    """Le même tissu en noir et en clair : les cartes en valeur vraie se ressemblent, celles rapportées à la clarté non."""
    t = _matiere(80, 0.05, 0.2, 0.05)
    noir, clair = _cartes(t, 0.05), _cartes(t, 0.5)
    vrai, rapporte = ((noir[:, c] - clair[:, c]).abs().mean() / clair[:, c].abs().mean() for c in (slice(9, 16), slice(2, 9)))
    assert vrai < 0.25 < 1 < rapporte


def test_le_sens_des_fils_tourne_avec_la_fenetre():
    """Un reflet allongé : l'image change avec le sens des fils, et tourner matière, lampes et caméra ensemble ne change rien d'autre que le repère."""
    v, l, bon, _ = _condition(80)
    a = 0.7
    Q = torch.tensor([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])
    rho = torch.full((80,), 0.3)
    droit = R.eclairer(_matiere(80, sens=0.2, allonge=3), v, l, rho)
    tourne = R.eclairer(_matiere(80, sens=0.2 + a, allonge=3), v @ Q.T, l @ Q.T, rho)
    travers = R.eclairer(_matiere(80, sens=0.2 + a, allonge=3), v, l, rho)
    assert torch.allclose(droit, tourne, atol=1e-4) and (droit - travers).abs().max() > 0.01


def test_une_piece_illisible_n_a_pas_d_avis():
    z, w = torch.randn(16, R.D), torch.cat([torch.full((8,), 2.0), torch.zeros(8)])
    Z, c = R.reunir(z, w, torch.arange(2).repeat_interleave(8), 2)
    S = R.cote(Z, c, torch.tensor(2.0))
    assert c[0] > 0.9 and c[1] == 0 and S[0, 1] == 0


def test_les_vraies_fenetres_arrivent_au_bon_endroit():
    """Un dégradé connu dans la photo, une surface penchée : la fenêtre redressée lit le plan tangent, vers la droite et vers le haut."""
    C, L = 24, 12
    y, x = np.mgrid[:C, :C] - (C - 1) / 2
    J = np.array([[0.5, 0.0], [0.0, -0.25]])  # une ligne de l'image monte de 0,5 mm par pixel en x, une colonne descend
    mmx, mmy = J[0, 0] * x, J[1, 1] * y
    I = np.stack([1 + 0.1 * mmx + 0.02 * mmy] * L)[None]
    un = np.ones((1, C, C), bool)
    r = R.redresser(*(torch.as_tensor(a) for a in (I.astype(np.float32), np.ones((1, L, C, C), bool), un, np.tile([0, 0, 1.0], (1, L, 1)).astype(np.float32), np.array([[0, 0, 1.0]], np.float32), J[None].astype(np.float32))))
    s = (np.arange(R.N) - (R.N - 1) / 2) * R.MM
    assert np.allclose(r[0][0, 0].numpy()[8:12], 1 + 0.1 * s + 0.02 * s[8:12, None], atol=2e-3)
    assert r[2][0, 10].all()


def test_apprendre_deux_matieres(monkeypatch):
    """Deux rugosités, même couleur, sans relief : en quelques pas, la même matière s'approche et l'autre s'éloigne."""
    torch.manual_seed(0)
    k = R.COTE
    c = torch.zeros(6, 8, k, k)
    c[:, 2], c[:, 3], c[:, 7] = 1, 1, 0.05
    for i in range(6):
        c[i, 4:6] = 0.05 * 1.6**i
        c[i, :2] = 0.03 * torch.randn(2, k, k)
    f = {"douteux": torch.zeros(6, 6, dtype=torch.bool)}
    g = torch.Generator().manual_seed(0)
    tete = R.Lecteur(c=16)
    opt = torch.optim.AdamW(tete.parameters(), 3e-3)
    L = []
    for _ in range(40):
        with torch.no_grad():
            X, num, doute = R.lot(f, c, None, torch.arange(6), torch.zeros(0, dtype=torch.long), DEV, g)
        assert X.shape == (6 * 2 * R.PAQUET, R.CANAUX, R.N, R.N) and torch.isfinite(X).all()
        l, _ = R.perte(tete, X, num, doute)
        opt.zero_grad(), l.backward(), opt.step()
        L.append(float(l))
    assert np.mean(L[-8:]) < 0.8 * np.mean(L[:4])


@pytest.mark.parametrize("reflet", [True, False])
def test_le_temoin_ne_voit_pas_le_reflet(reflet):
    torch.manual_seed(0)
    tete = R.Lecteur(c=8, reflet=reflet).eval()
    X = torch.randn(4, R.CANAUX, R.N, R.N)
    X[:, -1] = 1
    Y = X.clone()
    Y[:, 2:18] += 1
    assert torch.allclose(tete(X)[0], tete(Y)[0]) is not reflet
