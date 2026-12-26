"""Vraies pièces de la loi v2 : la lecture d'un .glb par emplacement de matière, et des matières qui respectent la règle de vérité. Sans GPU ni données."""

import random
import zlib

import numpy as np
import pytest

pytest.importorskip("cv2")  # groupe de dépendances `simulateur`
trimesh = pytest.importorskip("trimesh")

from labo.sim2 import habillage as H
from labo.sim2 import matieres as M
from labo.sim2.banque import Fiches
from labo.sim2.pieces import lire_pieces, visibles
from labo.sim2.usine import couleur

PAS = 0.3


@pytest.fixture(autouse=True)
def tuiles_factices(monkeypatch):
    """La règle ne lit que des mesures de tuiles : une valeur tirée du nom suffit."""
    def lire(cls, ref, quoi, pas=None):
        k = zlib.crc32(repr(tuple(ref)).encode())
        return {"vue": 0.02 + (k % 100) / 400, "fin": 0.01, "famille": ref[1], "cote": 40.0, "r_moyen": 0.0, "s_moyen": 0.0}[quoi]

    monkeypatch.setattr(Fiches, "lire", classmethod(lire))
    monkeypatch.setattr(M, "_textures", lambda s, g: ("x",) if g == "relief" else ())


def boite(nom, x, matiere):
    m = trimesh.creation.box((1, 1, 1), trimesh.transformations.translation_matrix((x, 0, 0)))
    m.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(name=matiere, metallicFactor=0.0, roughnessFactor=0.5))
    return m, nom


def test_une_piece_par_noeud_et_un_emplacement_par_matiere(tmp_path):
    s = trimesh.Scene()
    for m, nom in (boite("corps", 0, "steel"), boite("pied1", 2, "rubber"), boite("pied2", 4, "rubber")):
        s.add_geometry(m, node_name=nom, geom_name=nom)
    s.export(tmp_path / "a.glb")
    v, f, n, piece, slot, infos = lire_pieces(tmp_path / "a.glb")
    noms = [e["nom"] for e in infos]
    assert sorted(noms) == ["rubber", "steel"]
    assert piece.max() + 1 == 3 and dict(zip(noms, np.bincount(slot).tolist())) == {"steel": 12, "rubber": 24}
    assert visibles(v, f, slot, 2).min() > 0.2


def test_le_nom_suggere_sans_fixer():
    assert H.indice({"nom": "Black_Rubber.001"})[0] == ["caoutchouc"] and 0.5 < H.indice({"nom": "Black_Rubber.001"})[1] < 1
    assert H.indice({"nom": "Material", "metal": 1.0, "rugosite": 1.0}) == (None, 0.0)  # le réglage par défaut d'un export ne dit rien
    assert H.racine("Plastic_Red.002") == H.racine("plastic blue")


@pytest.mark.parametrize("recette", [None, "poignee", "laiton", "bronze_peint", "plastiques", "blancs"])
def test_les_matieres_respectent_la_regle(recette):
    infos = [{"nom": n, "metal": None, "rugosite": None, "couleur": [0.5, 0.1, 0.1]} for n in ("steel", "plastic_red", "plastic_blue", "rubber", "glass", "Material")]
    aires = np.array([0.5, 0.2, 0.1, 0.1, 0.06, 0.04])
    for graine in range(40):
        mats, affecte, palette, teinte, _ = H.habiller(random.Random(graine), infos, aires, "usage", PAS, recette, couleur)
        assert affecte.min() >= 0 and affecte.max() < len(mats) and teinte.max() < len(palette) and len(teinte) == len(infos)
        utiles = [mats[k] for k in np.unique(affecte)]
        assert not M.verifier_scene(utiles, PAS), (recette, graine, [m["nom"] for m in utiles])


def test_la_couleur_suit_la_matiere_le_plus_souvent():
    """Deux couleurs font deux matières environ sept fois sur dix, et deux matières ont parfois la même couleur."""
    infos = [{"nom": f"Material.{k}", "couleur": [1.0, 1.0, 1.0]} for k in range(5)]
    aires = np.array([0.4, 0.25, 0.15, 0.12, 0.08])
    autres, meme_matiere, matieres, meme_teinte = 0, 0, 0, 0
    for graine in range(300):
        mats, affecte, palette, teinte, _ = H.habiller(random.Random(graine), infos, aires, "usage", PAS, None, couleur)
        for i in range(5):
            for j in range(i):
                pareil = H.meme_couleur(palette, teinte, i, j)
                autres, meme_matiere = autres + (not pareil), meme_matiere + (not pareil and affecte[i] == affecte[j])
                matieres, meme_teinte = matieres + (affecte[i] != affecte[j]), meme_teinte + (pareil and affecte[i] != affecte[j])
    assert 0.2 < meme_matiere / autres < 0.4 and 0.1 < meme_teinte / matieres < 0.25, (meme_matiere / autres, meme_teinte / matieres)


def test_la_statuette_a_un_metal_une_couche_et_un_socle():
    for graine in range(60):
        mats, affecte, palette, teinte, nu = H.statuette(random.Random(graine), 3, PAS, couleur)
        assert not M.verifier_scene(mats, PAS) and mats[0]["metal"] and len(mats) <= 3 and teinte.max() < len(palette)
        assert affecte[-1] != affecte[0] and (nu is None or mats[affecte[0]]["metal"] == 0)
