"""Photos sous une seule lampe : choix des lampes, exposition commune, matière par pixel."""

import math

import numpy as np
import torch

from affinite_contexte.descripteurs import Lot
from labo import lampes


def plan(H=20, W=24, q=2, L=8, albedo=0.4):
    """Un plan lambertien face à la caméra, éclairé par une couronne de lampes."""
    y, x = np.mgrid[2:H * q - 2, 2:W * q - 2]
    px = torch.as_tensor(y.ravel() * W * q + x.ravel())
    P = torch.stack([torch.as_tensor(x.ravel() - W * q / 2.0), torch.as_tensor(y.ravel() - H * q / 2.0), torch.zeros(len(px))], 1).float()
    N = torch.zeros_like(P)
    N[:, 2] = 1
    t = torch.arange(L) * 2 * math.pi / L
    Lp = torch.stack([300 * torch.cos(t), 300 * torch.sin(t), torch.full((L,), 300.0)], 1)[None]
    La = -Lp / Lp.norm(dim=-1, keepdim=True)
    mu, I0 = torch.ones(L), torch.full((L,), 1e5)
    l, e = lampes.eclairement(P, Lp[0], La[0], mu, I0)
    Y = albedo / math.pi * (l[..., 2:] * e[..., None]).expand(-1, -1, 3)
    code = (px // (W * q) // q) * W + px % (W * q) // q
    grille, cellule = code.unique(return_inverse=True)
    rep = torch.tensor([int((cellule == i).nonzero()[0]) for i in range(len(grille))])
    vide = torch.zeros(0)
    return Lot(H=H, W=W, q=q, pas=0.5, px=px, cellule=cellule, grille=grille, rep=rep, P=P, Ng=N, Y=Y.clone(), ok=torch.ones(len(px), L, dtype=torch.bool), Ya=vide, oka=vide,
               C=torch.tensor([[0, 0, 600.0]]), Lp=Lp, La=La, mu=mu, I0=I0, axes=torch.eye(3), cases=vide, recu=vide, ferme=vide, touchees=vide)


def test_lampes_eloignees():
    d = np.array([[1, 0, 1], [1, 0.1, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1]], float)
    pris = lampes.choisir(d, np.array([1, 0.99, 0.9, 0.9, 0.01]), 3)
    assert pris[0] == 0 and 1 not in pris and 4 not in pris  # la jumelle de la première et la lampe presque noire restent dehors


def test_images_d_un_plan():
    lot = plan()
    toile, masque, pris = lampes.images(lot, 4)
    assert toile.shape == (5, 40, 48, 3) and masque.sum() == len(lot.px) and len(set(pris)) == 4
    assert (toile[:, ~masque] == round(255 * lampes.GRIS)).all()
    base = toile[0][masque].astype(int)
    assert np.ptp(base) <= 2 and abs(base.mean() - 255 * 0.95) < 6  # l'albédo est uniforme et exposé à 0,9
    une = toile[1][masque].astype(int)
    assert une.max() < base.min()  # l'ombrage reste : le cosinus assombrit


def test_un_trou_prend_le_voisin():
    lot = plan()
    lot.Ng[:30] = 0
    toile, masque, _ = lampes.images(lot, 2)
    assert np.ptp(toile[0][masque].astype(int)) <= 2


def test_lecture_simulee(tmp_path):
    lot = plan()
    e = torch.where(lot.grille % lot.W < 12, 0, 1)
    e[:5] = -1
    lampes.simulee(lot, e, tmp_path / "00012_3.npz", 3, 12)
    with np.load(tmp_path / "00012_3.npz") as z:
        assert {"i0", "i1", "i2", "i3", "m"} <= set(z.files) and set(np.unique(z["m"])) == {0, 1, 2}
    (tmp_path / "lot/lampes").mkdir(parents=True)
    (tmp_path / "00012_3.npz").rename(tmp_path / "lot/lampes/00012_3.npz")
    lampes.lister([tmp_path / "lot"], tmp_path / "liste.json")
    assert '"matieres": 2' in (tmp_path / "liste.json").read_text()


def test_une_seule_exposition_par_objet():
    """Deux vues du même objet, l'une ne montrant que sa partie sombre. Développées ensemble, le sombre y garde la même valeur. Chacune pour soi, la vue sombre s'éclaircit."""
    import torch

    n = 400
    sombre, clair = torch.full((n, 1, 3), 0.05), torch.full((n, 1, 3), 0.5)
    brut = lambda x: {"x": x, "clarte": x[:, 0].mean(-1), "px": torch.arange(n), "forme": (20, 20), "sur": torch.ones(n, dtype=torch.bool)}
    a, b = brut(torch.cat([sombre[:200], clair[:200]])), brut(sombre)
    expo = lampes.exposition(torch.cat([a["clarte"], b["clarte"]]))
    ta, tb = (lampes.developper(v, expo)[0] for v in (a, b))
    assert ta[0, 0, 0, 0] == tb[0, 0, 0, 0] and ta[0, 19, 0, 0] > 200
    assert lampes.developper(b, lampes.exposition(b["clarte"]))[0][0, 0, 0, 0] > 200


def test_une_couleur_vive_n_est_plus_brulee():
    """E195 : un rouge vif réglé sur la moyenne des couleurs dépasse 1 dans le rouge, réglé sur la plus forte il garde son grain."""
    import torch

    from labo.lampes import _srgb, exposition

    grain = 1 + 0.1 * torch.randn(5000, 1, generator=torch.Generator().manual_seed(0))
    rouge = torch.tensor([[0.6, 0.1, 0.1]]) * grain
    brule = lambda clarte: float((_srgb(rouge * exposition(clarte))[:, 0] >= 0.996).float().mean())
    assert brule(rouge.mean(-1)) > 0.95 and brule(rouge.amax(-1)) < 0.05


def test_une_lampe_au_miroir_se_trouve_par_le_maillage():
    """Un plan face à la caméra : la seule lampe qui s'y reflète est près de l'axe de visée. Elle est choisie, puis relue sept fois moins exposée."""
    lot = plan(L=9)
    lot.Lp[0, 5] = torch.tensor([4.0, 3.0, 600.0])
    lot.La[0, 5] = torch.tensor([0.0, 0.0, -1.0])
    vu = lampes.au_miroir(lot.P, lot.Ng, lot.C[0], lot.Lp[0], lot.ok)
    assert vu[:, 5].float().mean() > 0.9 and not vu[:, [0, 1, 2, 3, 4, 6, 7, 8]].any()
    lot.Y[:, 5] = lot.Y[:, 5] * 0 + 0.02
    toile, masque, pris = lampes.images(lot, 6, premiere=0, miroir=True)
    assert len(toile) == 1 + len(pris) == 7 and (pris[2] == 5 or 5 in pris[:2])
    if pris[2] == 5:
        assert pris[4] == 5 and toile[5][masque].mean() < 0.6 * toile[3][masque].mean()
    autre = lampes.images(lot, 6, premiere=0)[0]
    assert (autre[0] == toile[0]).all() and (autre[1] == toile[1]).all()  # l'image de base et la première lampe ne changent pas
