"""La reprise des bords : la frontière va au contour de la photo, un décor n'en crée pas, et elle ne va pas loin."""

import numpy as np
import torch
from scipy import ndimage

from labo.reel import frontieres as F

H, W = 60, 90
FORME, CELLULES = np.array([H, W, 1]), np.arange(H * W)
VRAI = np.zeros((H, W), int)
VRAI[:, 45:] = 1


def monde(flou=4.0):
    """Description floue de part et d'autre du vrai bord, photo nette, et un décor loin du bord."""
    x = ndimage.gaussian_filter1d(VRAI.astype(np.float32), flou, axis=1) * 2.5
    z = torch.tensor(np.stack([x, 0 * x], -1).reshape(-1, 2) + np.random.default_rng(0).normal(0, 0.25, (H * W, 2)), dtype=torch.float32)
    photo = np.where(VRAI, 0.6, 0.4).astype(np.float32)
    photo[20:40, 10:20] = 0.9
    return [(1.0, z, 2.0)], torch.tensor(photo)[None]


def test_le_bord_va_au_contour_de_la_photo():
    avis, photo = monde()
    e = np.zeros((H, W), int)
    e[:, 48:] = 1  # trois cellules trop loin
    seul = F.reprendre_vue(e.ravel(), FORME, CELLULES, 1.0, avis)
    guide = F.reprendre_vue(e.ravel(), FORME, CELLULES, 1.0, avis, photo)
    juste = lambda t: (t == VRAI.ravel()).mean()
    assert juste(guide) > 0.995 and juste(guide) >= juste(seul) > juste(e.ravel()) - 0.02
    assert (guide.reshape(H, W)[:, :38] == 0).all()  # le décor n'a rien créé


def test_une_frontiere_ne_va_pas_loin():
    avis, photo = monde()
    e = np.zeros((H, W), int)
    e[:, 70:] = 1  # fausse de 25 mm : la reprise ne doit pas inventer une grande zone
    t = F.reprendre_vue(e.ravel(), FORME, CELLULES, 1.0, avis, photo).reshape(H, W)
    assert (t[:, :64] == 0).all()


def test_f1_en_pixels():
    garder = np.ones((H, W), bool)
    decale = np.roll(VRAI, 3, 1)
    decale[:, :3] = 0
    assert F.f1_une(VRAI, VRAI, garder, 1) == 1 and F.f1_une(decale, VRAI, garder, 1) == 0 and F.f1_une(decale, VRAI, garder, 3) == 1
    assert F.f1_une(VRAI, 0 * VRAI, garder, 1) is None


def test_pas_en_mm():
    y, x = np.mgrid[:H, :W]
    P = np.stack([0.4 * x, 0.4 * y, 0 * x], -1).reshape(-1, 3)
    assert abs(F.pas_mm(P, CELLULES, FORME) - 0.4) < 1e-6


def test_les_vues_s_aident():
    """Une vue sans avis utile près du bord reprend celui des autres."""
    from scipy.spatial import cKDTree

    y, x = np.mgrid[:H, :W]
    P = np.stack([x, y, 0 * x], -1).reshape(-1, 3).astype(np.float32)
    N = np.tile(np.float32([0, 0, 1]), (H * W, 1))
    e = np.zeros((H, W), int)
    e[:, 48:] = 1
    V = []
    for k in range(4):
        z = torch.tensor(VRAI.reshape(-1, 1) * 2.5, dtype=torch.float32)
        if k == 0:  # floue : elle ne sait rien entre 40 et 50
            flou = (P[:, 0] > 40) & (P[:, 0] < 50)
            z[torch.as_tensor(flou)] = 1.25 + 0.2
        V.append(F.preparer_vue(e.ravel(), FORME, CELLULES, 1.0, [(1.0, z, 2.0)]) | {"P": P, "N": N, "F": np.ones(H * W), "arbre": cKDTree(P)})
    juste = lambda t: (t == VRAI.ravel()).mean()
    assert juste(F.decider(V[0], F.fusionner(V, 0))) == 1 > juste(F.decider(V[0], V[0]["U"]))


def test_un_groupe_a_deux_aspects_garde_son_bord():
    """Le groupe de gauche a deux aspects, une grande zone loin du bord et une bande qui le touche. Sa moyenne entière ressemble moins à la bande que le groupe de droite. Décrit près du bord, il la garde."""
    x = np.where(VRAI, 3.0, np.where(np.mgrid[:H, :W][1] < 28, -3.0, 1.0)).astype(np.float32)
    z = torch.tensor(x.reshape(-1, 1) + np.random.default_rng(0).normal(0, 0.1, (H * W, 1)), dtype=torch.float32)
    faux = {l: float((F.decider(v := F.preparer_vue(VRAI.ravel(), FORME, CELLULES, 1.0, [(1.0, z, 2.0)], locale=l), v["U"]) != VRAI.ravel()).mean()) for l in (False, True)}
    assert faux[False] > 0.03 and faux[True] == 0


def test_locale_et_entiere_sont_d_accord_sur_un_groupe_uni():
    """Même description partout dans un groupe : les deux lectures donnent la même cote à chaque cellule, près des groupes comme loin d'eux."""
    z = torch.tensor(VRAI.reshape(-1, 1) * 2.5, dtype=torch.float32)
    a, b = (F.preparer_vue(VRAI.ravel(), FORME, CELLULES, 1.0, [(1.0, z, 2.0)], locale=l)["U"] for l in (False, True))
    assert torch.allclose(a, b, atol=1e-3)


def test_un_jonc_ne_disparait_plus():
    """Une bande de 4,5 mm bien trouvée, avec un signal juste, garde ses cellules. Avant E161 elle n'avait aucune cellule à plus de 2,5 mm d'une autre matière, donc la cote inconnue, et la reprise l'effaçait."""
    import numpy as np
    import torch

    from labo.reel.frontieres import coeurs, decider, preparer_vue

    h, w, mm = 40, 120, 0.75
    e = np.zeros((h, w), np.int64)
    e[17:23] = 1  # 4,5 mm
    z = torch.zeros(h * w, 2)
    z[:, 0] = torch.as_tensor(e.reshape(-1) * 2.5, dtype=torch.float32)
    v = preparer_vue(e.reshape(-1), (h, w, 3), np.arange(h * w), mm, [(1.0, z, 3.0)])
    t = decider(v, v["U"])
    assert v["connus"].all() and (t.reshape(h, w)[17:23] == 1).mean() > 0.95 and (t.reshape(h, w)[:15] == 0).all()
    s = coeurs(np.where(e.reshape(-1) == 0, 9.0, 1.0), e.reshape(-1), 2)
    assert s[e.reshape(-1) == 0].all() and s[e.reshape(-1) == 1].any()


def test_la_carte_3d_suit_les_vues_reprises(tmp_path):
    import numpy as np
    from scipy.spatial import cKDTree

    from labo.reel.frontieres import revoter

    P = np.c_[np.arange(10.0), np.zeros((10, 2))].astype(np.float32)
    N = np.tile(np.float32([0, 0, 1]), (10, 1))
    np.savez(tmp_path / "o_surface.npz", points=P, normales=N, matiere=np.zeros(10, np.uint8))
    vue = lambda f: {"P": P[:8], "N": N[:8], "F": np.full(8, f, np.float32), "arbre": cKDTree(P[:8]), "mm": 0.5}
    but = tmp_path / "but"
    but.mkdir()
    revoter(tmp_path / "o_surface.npz", but, [vue(1.0), vue(0.2)], [np.r_[np.zeros(4), np.ones(4)].astype(np.uint8), np.ones(8, np.uint8)])
    assert np.load(but / "o_surface.npz")["matiere"].tolist() == [0, 0, 0, 0, 1, 1, 1, 1, 0, 0]
