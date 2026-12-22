"""Sur une sphère simulée au matériau connu, les descripteurs doivent retrouver l'albédo, la normale et le reflet."""

import math

import numpy as np
import pytest
import torch

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.descripteurs import N_TEXTURE, TRANCHES, Lot, descripteurs, eclairement, normer
from affinite_contexte.recoloration import MODES, recolorer_exr
from affinite_contexte.simulateur import _brdf, _regard


def _sphere(alpha, albedo=0.3, n=64):
    C = torch.tensor([[0.0, -500.0, 500.0]])
    axes = _regard(C[0])
    u = (torch.arange(n) + 0.5) / n * 2 - 1
    yy, xx = torch.meshgrid(u, u, indexing="ij")
    ok = (xx**2 + yy**2 < 0.8).flatten()
    z = -(1 - xx**2 - yy**2).clamp_min(0).sqrt()
    N = (torch.stack([xx, yy, z], -1).reshape(-1, 3) @ axes.T)[ok]
    P = 50 * N
    phi = torch.arange(24) * 2 * math.pi / 24
    r = torch.tensor([150.0, 300.0, 450.0]).repeat(8)
    Lp = (C[0] + torch.stack([r * phi.cos(), r * phi.sin(), torch.zeros(24)], 1) @ axes.T)[None]
    La = normer(-Lp)
    mu, I0 = torch.ones(24), torch.full((24,), 5e4)
    l, e = eclairement(P, Lp[0], La[0], mu, I0)
    un = lambda v: torch.full((len(P),), float(v))
    mat = {"alpha": un(alpha), "alpha2": un(alpha), "w2": un(0), "sigma": un(0), "sheen": un(0), "vernis": un(0),
           "aniso": un(0), "enveloppe": un(0)}
    tangente = normer(torch.linalg.cross(N, axes[:, 1].expand_as(N)))
    f = _brdf(N, normer(C[0] - P), l, mat, torch.full((len(P), 3), albedo), torch.full((len(P), 3), 0.04), tangente)
    px = torch.nonzero(ok)[:, 0]
    i = torch.arange(len(px))
    nl = (l * N[:, None]).sum(-1)
    return Lot(H=n, W=n, q=1, pas=1.5, px=px, cellule=i, grille=px, rep=i, P=P, Ng=N, Y=f * e[..., None], ok=nl > 0,
               Ya=torch.zeros(len(px), 0, 24, 3), oka=torch.zeros(len(px), 0, 24, dtype=torch.bool), C=C, Lp=Lp, La=La,
               mu=mu, I0=I0, axes=axes, cases=torch.arange(4),
               recu=torch.zeros(4, 1, 24), ferme=torch.zeros(4), touchees=torch.full((4, 2), -1))


def test_mat_et_brillant():
    mat, _, base = descripteurs(_sphere(0.9))
    vernis, _, base_v = descripteurs(_sphere(0.02))
    frontal = mat[:, -9] > 0.8
    assert abs(math.pi * base[frontal].exp().mean() - 0.3) < 0.05
    assert abs(math.pi * base_v[frontal].exp().mean() - 0.3) < 0.05
    B = 2 + N_TEXTURE + 3 * len(TRANCHES)
    vus = vernis[:, B + len(TRANCHES) + 1] > 0.4
    assert vus.sum() > 10
    c2 = math.cos(math.radians(2.5)) ** 2
    attendu = math.log1p(0.02**2 / (math.pi * (c2 * (0.02**2 - 1) + 1) ** 2))  # lobe GGX à 2,5 degrés, F0 = 0,04
    assert vernis[vus, B + 1].median() > 0.7 * attendu
    assert mat[vus, B + 1].median() < 1.0


@pytest.mark.parametrize("mode", MODES)
def test_la_peinture_grise_efface_exr_v1(mode):
    """Après repeinture, tous les canaux sont identiques avec ou sans recoloration, couleur comprise."""
    for alpha in (0.02, 0.4):
        a, b = _sphere(alpha), _sphere(alpha)
        k = torch.tensor(echelle_rvb(), dtype=torch.float32)
        a.Y = a.Y * torch.tensor([1.3, 0.8, 0.5])  # objet coloré
        images = np.zeros((a.Y.shape[1], a.H, a.W, 3), np.float32)
        masque = np.zeros((a.H, a.W), bool)
        masque.reshape(-1)[a.px.numpy()] = True
        images[:, masque] = (a.Y * k).permute(1, 0, 2).numpy()
        recolore = recolorer_exr(images, masque, mode)
        b.Y = torch.from_numpy(recolore[:, masque]).permute(1, 0, 2).float() / k
        sain = ((a.Y * k).amax(-1) < 0.9) & ((b.Y * k).amax(-1) < 0.9)  # la recoloration laisse les pixels saturés
        a.ok, b.ok = a.ok & sain, b.ok & sain
        ca, ra, la = descripteurs(a, gris=0.3)
        cb, rb, lb = descripteurs(b, gris=0.3)
        assert (la - lb).abs().max() < 2e-2
        assert (descripteurs(a)[2] - descripteurs(b)[2]).abs().max() > 0.3
        assert (ca - cb).abs().max() < 2e-2
        assert (ra - rb).abs().max() < 1e-3
