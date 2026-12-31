"""Rugosité et métal par pièce : choix des lampes, exposition, cadrage, silence, cote et porte. Le réseau des auteurs n'est pas nécessaire."""

import json

import numpy as np
import pytest
import torch

from labo import pbr_lampes as p
from labo.trame import empreinte
from test_lampes import plan


def test_angles_au_miroir():
    P, N = np.zeros((2, 3)), np.array([[0, 0, 1.0], [0, 0, 1.0]])
    S = np.array([[0, 0, 5.0], [3.0, 0, 3.0]])
    A = p.angles(P, N, np.array([0, 0, 10.0]), S, np.array([[True, True], [True, False]]))
    assert A[0, 0] < 1e-3 and abs(A[0, 1] - 22.5) < 1e-3 and A[1, 1] == 180


def test_les_lampes_couvrent_ce_qui_n_a_pas_ete_vu():
    """Huit lampes, deux éloignées et deux au miroir : la seconde moitié prend celle qui montre une surface neuve, jamais une lampe éteinte."""
    d = np.array([[1, 0, 1], [-1, 0, 1], [0, 1, 1], [0, -1, 1], [0.2, 0, 1], [0, 0.2, 1]], float)
    A = np.full((90, 6), 60.0)
    A[:30, 0], A[:40, 4], A[60:, 5] = 1, 1, 1
    pris, (avant, apres) = p.lampes_a_lire(d, A, np.ones(90), 4)
    assert len(set(pris)) == 4 and 5 in pris[2:] and apres >= avant and apres >= 0.33
    A[:, 3] = 180
    pris, _ = p.lampes_a_lire(d, A, np.ones(90), 6)
    assert 3 not in pris and len(pris) == len(set(pris))


def test_l_exposition_ne_change_rien_et_le_reflet_reste_entier():
    x, m = torch.full((2, 3, 8, 8), 0.2), torch.ones(8, 8)
    x[0, :, 0, 0] = 60.0  # un reflet trois cents fois plus clair que la surface
    e = p.exposer(x, m)
    assert torch.allclose(p.exposer(x * torch.tensor([7.0, 0.1])[:, None, None, None], m), e, rtol=1e-3)
    assert e[0].max() > 5 and abs(float(e[0].max() / e[0].min()) - 300) < 1 and abs(float(e[1].mean()) - 1) < 1e-3


class Faux:
    """Un modèle qui rend la couleur moyenne des lampes à la place de l'albédo, et 0,3 de rugosité."""

    def tuile(self, x, masque, **_):
        s = torch.zeros(9, p.TUILE, p.TUILE)
        s[3:6], s[6] = x.mean(0), 0.3
        return s * masque


@pytest.mark.parametrize("h, w, cote_max", [(90, 60, 1024), (1100, 700, 1024)])
def test_les_cartes_reviennent_a_leur_place(h, w, cote_max):
    masque = np.zeros((h, w), bool)
    masque[5:-1, 3:-3] = True  # l'objet touche presque le bord : le carré dépasse de la photo
    im = torch.ones(2, h, w, 3)
    im[:, : h // 2, :, 0] = 3.0
    C = p.cartes(Faux(), im, masque, cote_max)
    m = torch.as_tensor(masque)
    assert C.shape == (9, h, w) and torch.isnan(C[0][~m]).all() and torch.isfinite(C[:, m]).all()
    assert torch.allclose(C[6][m], torch.tensor(0.3), atol=1e-3)
    haut, bas = C[3][10 : h // 2 - 10, 10:-10], C[3][h // 2 + 10 : -10, 10:-10]
    assert abs(float(haut.mean() / bas.mean()) - 3) < 0.01


def test_un_fil_trop_mince_n_est_pas_lisse():
    """Une photo de 1 000 pixels lue dans un carré de 512 : un fil d'un pixel disparaît du masque réduit. Il doit rester sans lecture, pas valoir 0 de rugosité."""
    masque = np.zeros((1000, 1000), bool)
    masque[100:900, 100:600], masque[500, 600:950] = True, True
    C = p.cartes(Faux(), torch.ones(2, 1000, 1000, 3), masque, 512)
    fil, corps = C[6][500, 650:900], C[6][120:880, 120:580]
    assert torch.isnan(fil).all() and torch.allclose(corps, torch.tensor(0.3), atol=1e-3)
    lot = plan()
    D = torch.full((9, 40, 48), 0.5)
    D[:, :, 20:] = float("nan")
    x = p.par_cellule(D, lot)
    assert np.isnan(x).any() and np.allclose(x[np.isfinite(x)], 0.5)


def test_photos_et_cellules_d_un_plan():
    """Un plan mat : photo divisée par l'éclairement, l'ombrage reste, et un trou du maillage prend son voisin."""
    lot = plan()
    lot.Ng[:30] = 0
    lot.Y[:30] = float("nan")
    im, masque = p.photos_de(lot, [1, 4])
    v = im[:, torch.as_tensor(masque)]
    assert im.shape == (2, 40, 48, 3) and masque.sum() == len(lot.px) and torch.isfinite(v).all() and 0.2 < float(v.mean()) < 0.4
    C = torch.full((9, 40, 48), float("nan"))
    C[:, torch.as_tensor(masque)] = 0.5
    x = p.par_cellule(C, lot)
    assert x.shape == (len(lot.grille), 9) and np.allclose(x, 0.5)


def test_une_piece_sans_miroir_se_tait():
    n = 100
    piece, v, aire = np.repeat([0, 1, 2], n), np.zeros((3 * n, 2)), np.ones(3 * n)
    v[:n, 0], v[n : 2 * n, 0] = -1, -2
    miroir = np.repeat([2.0, 30.0, 2.0], n)
    miroir[2 * n + 5 :] = 30  # cinq cellules seulement
    v[:50, 0], miroir[:50] = 9, 30  # ce qui n'est pas au miroir ne compte pas
    R = p.decrire([(piece, v, miroir, aire)])
    assert set(R) == {0} and abs(R[0][0] + 1) < 1e-9 and R[0][1] == pytest.approx(2 * p.PLANCHER[0]) and R[0][6] == 0.5
    D = p.decrire([(piece, v, miroir, aire), (piece, v + 1, miroir, aire)])
    assert abs(D[0][0] + 0.5) < 1e-9 and D[0][1] > p.PLANCHER[0] and D[0][5] == 2


def objets_faux(racine, combien=4, graine=0, bruit=0.1):
    """Des objets à douze pièces et trois matières, écrits comme les vrais : pièces de `labo.pieces3d` (cellules dans le désordre) et lectures de `lire`."""
    h, W = np.random.default_rng(graine), {}
    for o in range(combien):
        nom, d = f"d0{o}_faux", racine / "pieces" / f"d0{o}_faux" / "3d"
        d.mkdir(parents=True)
        (racine / "lectures").mkdir(exist_ok=True)
        np.savez(d / f"{nom}_surface.npz", matiere=np.arange(12))
        W[nom] = {str(k): k % 3 + 1 for k in range(12)}
        for pose in range(3):
            c, e = np.arange(12 * 60), np.repeat(np.arange(12), 60)
            r = np.array([0.08, 0.34, 0.2])[e % 3] * np.exp(h.normal(0, bruit, 12)[e])
            m, forme = np.array([0.02, 0.02, 0.95])[e % 3], np.array([24, 30, 2])
            miroir = np.where(e == 11, 40.0, 2.0)  # la dernière pièce n'est jamais au miroir
            np.savez(racine / "lectures" / f"{nom}_d8_p0{pose}_v8__0.npz", rugosite=r, metal=m, miroir=miroir, aire=np.ones(len(c)), cellules=c, forme=forme)
            q = h.permutation(len(c))
            np.savez(d / f"{nom}_d8_p0{pose}_v8.npz", cellules=c[q], e=e[q], forme=forme)
    (racine / "verites.json").write_text(json.dumps(W), encoding="utf-8")
    return list(W)


def test_de_la_lecture_a_la_porte(tmp_path, capsys):
    noms = objets_faux(tmp_path)
    p.principal(["pieces", str(tmp_path / "pieces"), str(tmp_path / "lectures"), str(tmp_path / "verites.json"), str(tmp_path / "avis"), "--objets", ",".join(noms)])
    with np.load(tmp_path / "avis" / f"{noms[0]}.npz") as z:
        c, sure, b = z["cote"], z["sure"], z["poids"]
        assert str(z["pieces"]) == empreinte(np.arange(12)) and tuple(z["bornes"]) == p.BORNES
    assert c[0, 3] > 0 and c[0, 1] < -1 and c[1, 2] < -1 and not sure[11].any() and np.array_equal(c, c.T) and c.max() <= 1 and c.min() >= -4 and (b[1:] >= 0).all()
    p.principal(["porte", str(tmp_path / "avis"), str(tmp_path / "verites.json"), "--couple", f"{noms[0]}:1:2"])
    assert "PORTE TENUE" in capsys.readouterr().out


def test_la_porte_refuse_une_mesure_qui_ne_voit_rien(tmp_path, capsys):
    noms = objets_faux(tmp_path)
    for f in (tmp_path / "lectures").glob("*.npz"):  # un modèle qui rend partout la même rugosité, à un bruit près
        z = dict(np.load(f))
        np.savez(f, **{**z, "rugosite": 0.1 * np.exp(np.random.default_rng(len(f.name) + int(f.stem[-7])).normal(0, 0.1, 12))[np.repeat(np.arange(12), 60)], "metal": np.zeros(720)})
    p.principal(["pieces", str(tmp_path / "pieces"), str(tmp_path / "lectures"), str(tmp_path / "verites.json"), str(tmp_path / "avis"), "--objets", ",".join(noms)])
    p.principal(["porte", str(tmp_path / "avis"), str(tmp_path / "verites.json"), "--couple", f"{noms[0]}:1:2"])
    assert "PORTE MANQUÉE" in capsys.readouterr().out


def test_minotaure_et_jarre_ne_reglent_rien(tmp_path):
    noms = objets_faux(tmp_path, combien=3)
    W = json.loads((tmp_path / "verites.json").read_text(encoding="utf-8"))
    for faux in ("minotaur", "d12_jarre"):  # la mesure de d00, avec une vérité absurde
        (tmp_path / "pieces" / faux / "3d").mkdir(parents=True)
        for f in [*(tmp_path / "pieces" / noms[0] / "3d").glob("*.npz"), *(tmp_path / "lectures").glob(f"{noms[0]}*.npz")]:
            (f.parent if f.parent.name == "lectures" else tmp_path / "pieces" / faux / "3d").joinpath(f.name.replace(noms[0], faux)).write_bytes(f.read_bytes())
        W[faux] = {str(k): k % 2 + 1 for k in range(12)}
    (tmp_path / "verites.json").write_text(json.dumps(W), encoding="utf-8")
    poids = []
    for i, objets in enumerate((noms, [*noms, "minotaur", "d12_jarre"])):
        p.principal(["pieces", str(tmp_path / "pieces"), str(tmp_path / "lectures"), str(tmp_path / "verites.json"), str(tmp_path / f"avis{i}"), "--objets", ",".join(objets)])
        with np.load(tmp_path / f"avis{i}" / f"{noms[1]}.npz") as z:
            poids.append(z["poids"])
    assert np.allclose(*poids)


def test_l_objet_lu_ne_regle_pas_sa_cote():
    f = lambda r, m: [r, 0.15, m, 0.05]
    V = {"a": [(1, f(0, 0)), (1, f(0.1, 0)), (2, f(1.5, 0)), (2, f(1.6, 0))], "b": [(1, f(0, 0)), (1, f(0, 0.05)), (2, f(0, 0.9)), (2, f(0.05, 0.9))]}
    assert np.allclose(p.regler(V, ("a",)), p.regler({"b": V["b"]})) and not np.allclose(p.regler(V), p.regler(V, ("a",)))
    with pytest.raises(AssertionError):
        p.regler({"a": V["a"]}, ("a",))


@pytest.mark.skipif(not (p.LINO / "poids/lino_pbr.pth").exists(), reason="code et poids des auteurs absents")
def test_un_paquet_ne_change_pas_la_reponse_d_un_autre():
    """L'attention des auteurs mêle les paquets lus ensemble : ils passent un par un. La même entrée rend donc la même sortie, seule ou accompagnée."""
    net = p.Reseau.charger(p.LINO, "cpu")
    h = torch.Generator().manual_seed(0)
    o, g = torch.rand(2, 64, 3, 3, generator=h), torch.randn(2, 64, 3, 256, generator=h)
    with torch.no_grad():
        deux, une = net.decider(o, g), net.decider(o[:1], g[:1])
    assert torch.allclose(deux[:64], une, atol=1e-4)
