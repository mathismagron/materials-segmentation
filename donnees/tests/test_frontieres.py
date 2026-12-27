import json

import numpy as np
import trimesh
from PIL import Image
from scipy import ndimage

from donnees import cellules, frontieres

COTE, PIXEL = 40.0, 0.2


def plaque(racine, monkeypatch, vert, hauteur=lambda x, y: 0 * x):
    """Plaque vue de face par une photo floue : verte là où `vert(x, y)`, orange ailleurs. Une cellule fait 0,4, un pixel 0,2."""
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(racine))
    monkeypatch.setattr(cellules, "FINESSE", 10_000)
    base = racine / "essai" / "plaque"
    base.mkdir(parents=True)
    g = np.arange(0, COTE + 0.01, 0.1)
    x, y = np.meshgrid(g, g, indexing="ij")
    n = len(g)
    i = np.arange(n * n).reshape(n, n)
    a, b, c, d = i[:-1, :-1].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel(), i[:-1, 1:].ravel()
    trimesh.Trimesh(np.stack([x.ravel(), y.ravel(), hauteur(x, y).ravel()], 1),
                    np.concatenate([np.stack([a, b, c], 1), np.stack([a, c, d], 1)]), process=False).export(base / "m.ply")
    loin, h = 400.0, 240
    pose = {"K": [[loin / PIXEL, 0, h / 2], [0, loin / PIXEL, h / 2], [0, 0, 1]], "R": np.diag([1.0, -1, -1]).tolist(), "C": [20, 20, loin],
            "masque": "m.png", "images": ["a.png"]}
    u, v = np.meshgrid((np.arange(h) - h / 2) * PIXEL + 20, 20 - (np.arange(h) - h / 2) * PIXEL)
    image = np.where(vert(u, v)[..., None], [0.1, 0.4, 0.2], [0.45, 0.4, 0.2])
    image = ndimage.gaussian_filter(image, (1.2, 1.2, 0))
    Image.fromarray((image * 255).astype(np.uint8)).save(base / "a.png")
    Image.fromarray(((u > 0.3) & (u < COTE - 0.3) & (v > 0.3) & (v < COTE - 0.3)).astype(np.uint8) * 255).save(base / "m.png")
    (base / "objet.json").write_text(json.dumps({"maillage": "m.ply", "poses": [pose]}))
    return cellules.ouvrir("essai", "plaque")


def ecart(points, zone, bord):
    """Décalage moyen de la limite entre les zones 1 et 2, de part et d'autre de la droite `bord` (positif côté 2)."""
    dedans = (points[:, 0] > 4) & (points[:, 0] < COTE - 4)
    d = bord(points[dedans])
    return np.abs(d[(d > 0) != (zone[dedans] == 2)])


def test_limite_recalee_et_lissee(tmp_path, monkeypatch):
    """Une limite dessinée 0,5 trop haut, en dents de scie, revient sur le bord de la photo. Loin d'elle, rien ne change."""
    s = plaque(tmp_path, monkeypatch, lambda x, y: y > 20 + 0.2 * (x - 20))

    def bord(p):
        return (p[:, 1] - 20 - 0.2 * (p[:, 0] - 20)) / np.hypot(1, 0.2)

    dents = np.random.default_rng(0).uniform(-0.3, 0.3, len(s))
    depart = np.where(bord(s.position) > 0.5 + dents, 2, 1).astype(np.uint8)
    avant = ecart(s.position, depart, bord)
    grains, zone = frontieres.affiner(s, depart, portee=1.0, lissage=0.5)
    zone = frontieres.nettoyer(grains, zone)
    apres = ecart(grains.position, zone, bord)
    assert avant.max() > 0.6 and np.sort(apres)[-1] < 0.3 and len(apres) < 0.15 * len(grains)
    faces = frontieres.vers_faces(s, depart, grains, zone)
    centres = np.asarray(s.obj.maillage.triangles_center)
    assert np.mean((faces == 2) != (bord(centres) > 0)) * COTE < 0.15  # écart moyen, pour des pixels et des grains de 0,2
    cellule = frontieres.vers_cellules(s, depart, grains, zone)
    loin = np.abs(bord(s.position)) > 2
    assert (cellule[loin] == depart[loin]).all()
    # La carte montrée par l'atelier est deux fois plus fine que la photo, et suit le même bord. Une cellule repeinte garde sa nouvelle zone.
    np.savez(tmp_path / "limites.npz", position=grains.position, cellule=grains.cellule, zone=zone)
    fines = frontieres.Fines(s, tmp_path / "limites.npz")
    carte = fines.carte(0, cellule, np.zeros(len(s), bool))
    v, u = np.nonzero(carte)
    points = np.stack([(u / 2 - 0.25 + s.zone(0)[1].start - 120) * PIXEL + 20, 20 - (v / 2 - 0.25 + s.zone(0)[0].start - 120) * PIXEL], 1)
    assert carte.shape == tuple(2 * c for c in s.carte(0).shape) and np.abs(bord(points)[(bord(points) > 0) != (carte[v, u] == 2)]).max() < 0.3
    assert set(np.unique(fines.carte(0, np.full(len(s), 7), np.ones(len(s), bool)))) == {0, 7}


def test_sans_couleur_la_limite_reste(tmp_path, monkeypatch):
    """Même couleur des deux côtés : la limite dessinée ne bouge pas, elle se lisse seulement."""
    s = plaque(tmp_path, monkeypatch, lambda x, y: x < -1)
    depart = np.where(s.position[:, 1] > 15.1, 2, 1).astype(np.uint8)
    grains, zone = frontieres.affiner(s, depart, portee=1.0, lissage=0.5)
    assert ecart(grains.position, zone, lambda p: p[:, 1] - 15.1).max(initial=0) < 0.45


def test_flanc_d_une_piece_posee():
    """Trois grains devant une pièce du dessous (plan à 0) et une pièce posée dessus (plan à 1,5) : au pied, à mi-hauteur, en haut."""
    qui, debuts = np.repeat(np.arange(3), 2), np.array([0, 2, 4])
    h = np.array([0.05, 0.9, 1.45])
    cout = frontieres._posee(np.stack([h, h - 1.5], 1).ravel().astype(np.float32), qui, debuts).reshape(3, 2)
    assert (cout.argmin(1) == [0, 1, 1]).all()
    # Deux films presque au même niveau : la hauteur ne dit rien.
    assert (frontieres._posee(np.stack([h, h - 0.3], 1).ravel().astype(np.float32), qui, debuts) == 0).all()


def test_correction_ancree_et_debord_refuse(tmp_path, monkeypatch):
    """Une correction vérifiée coûte cher à défaire. Mais un débord sur une surface claire, donné à une pièce sombre, est refusé."""
    s = plaque(tmp_path, monkeypatch, lambda x, y: y > 20)
    y = s.position[:, 1]
    depart = np.where(y > 20.8, 2, 1).astype(np.uint8)
    corrigee = (y > 20.4) & (y <= 20.8)  # la rangée d'avant touche le bord, elle peut aller des deux côtés

    def rendu(ancre):
        grains, zone = frontieres.affiner(s, depart, portee=1.0, lissage=0.5, ancre=ancre)
        return grains, frontieres.vers_cellules(s, depart, grains, zone)

    grains, libre = rendu(None)
    assert (libre[corrigee] == 2).mean() > 0.8  # sans ancre, la couleur l'emporte
    assert (rendu(np.where(corrigee, 100, 0))[1][corrigee] == 1).mean() > 0.9
    # Zone 1 : orange, claire. Zone 2 : verte, sombre. Trois unités d'orange passent à la verte, puis l'inverse.
    vraie = np.where(y > 20, 2, 1).astype(np.uint8)
    for bande, sens in (((y > 15) & (y < 18), 1.0), ((y > 22) & (y < 25), 0.0)):
        apres = np.where(bande, 3 - vraie, vraie).astype(np.uint8)
        refus = frontieres.trop_clair(s, vraie, apres, grains.couleur_cellules, grains.poids_cellules, exces=1.05)
        assert np.isclose(refus[bande].mean(), sens, atol=0.05) and not refus[~bande].any()
