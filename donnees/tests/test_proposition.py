import json
import re
from importlib.resources import files

import numpy as np
import pytest
from objet_fabrique import JEU, LEGENDE, OBJET, fabriquer, zones_vraies

from donnees import (
    annotation,
    cellules,
    proposition,
    proposition_buddha,
    proposition_minotaur,
    proposition_sneakers,
    relecture,
)


@pytest.fixture
def surface(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    fabriquer(tmp_path)
    return cellules.ouvrir(JEU, OBJET, "d8")


def test_ecrire_tout_ou_rien(surface):
    faces = zones_vraies(surface.obj)
    base, ecrits = proposition.ecrire(JEU, OBJET, "auto", LEGENDE, faces, [], "# fiche\n")
    assert set(ecrits) == {"zone_faces.npy", "materiau_faces.npy", "materiaux.json", "paires.json", "fiche.md"}
    assert proposition.ecrire(JEU, OBJET, "auto", LEGENDE, faces, [], "# fiche\n")[1] == []
    with pytest.raises(ValueError, match="jamais remplis"):
        proposition.ecrire(JEU, OBJET, "auto", LEGENDE, faces, [{"id": 1, "raison": "dépasse de @H:a/b@"}], "# fiche\n")
    r = relecture.Relecture(JEU, OBJET, "d8", "auto", "moi")
    r.peindre(0, LEGENDE["zones"][0]["id"], np.ones(surface.carte(0).shape, bool))
    autre = faces.copy()
    autre[:10] = LEGENDE["zones"][1]["id"]
    avant = (base / "zone_faces.npy").read_bytes()
    with pytest.raises(ValueError, match="en cours de relecture"):
        proposition.ecrire(JEU, OBJET, "auto", LEGENDE, autre, [], "# fiche\n")
    assert (base / "zone_faces.npy").read_bytes() == avant
    # Corriger une phrase de la fiche ne gêne pas la relecture. Un autre nom est toujours possible.
    assert proposition.ecrire(JEU, OBJET, "auto", LEGENDE, faces, [], "# fiche corrigée\n")[1] == ["fiche.md"]
    assert proposition.ecrire(JEU, OBJET, "auto_v2", LEGENDE, autre, [], "")[0] == annotation.dossier(JEU, OBJET, "auto_v2")


def test_paires_mal_visees_refusees(surface):
    zone = surface.depuis_faces(zones_vraies(surface.obj))
    numeros = {z["nom"]: z["id"] for z in LEGENDE["zones"]}
    noms = {v: n for n, v in numeros.items()}
    ids, v, u = surface.visibles(0)
    cadre = surface.zone(0)
    milieu = len(ids) // 2
    bon = (noms[int(zone[ids[milieu]])], 0, int(u[milieu]) + cadre[1].start, int(v[milieu]) + cadre[0].start)
    paire, = proposition.paires(surface, zone, numeros, [(bon, bon, "meme", "sure", "essai")], "auto", marges=(0.0,), ecart=5.0)
    assert paire["a"]["zone"] == numeros[bon[0]] and 0 in paire["a"]["poses"] and paire["pose"] == 0
    with pytest.raises(ValueError, match="n'est pas sur l'objet"):
        proposition.paires(surface, zone, numeros, [(bon, (bon[0], 0, 0, 0), "meme", "sure", "")], "auto")
    ailleurs = next(n for n in numeros if not (zone[ids] == numeros[n]).any() or n != bon[0])
    with pytest.raises(ValueError, match="est loin du pixel"):
        proposition.paires(surface, zone, numeros, [(bon, (ailleurs, *bon[1:]), "meme", "sure", "")], "auto", ecart=1e-3)


def test_taches(surface):
    """Deux moitiés d'une boîte : deux taches en tout, chacune de l'aire de sa moitié."""
    genre = np.where(surface.position[:, 2] > 0, 1, 2)
    aire = proposition.ilots(surface, genre)
    # Les faces de la boîte ne se touchent que par leurs arêtes vives : une tache par face au moins, jamais mêlée à l'autre genre.
    for g in (1, 2):
        assert aire[genre == g].max() <= surface.aire[genre == g].sum() * 1.001
    tache = proposition.taches(surface, genre)
    assert not set(tache[genre == 1]) & set(tache[genre == 2])


def test_remplir():
    zones = [{"id": 1, "raison": "reflet de @R:or@", "vues": [{"pose": 2}]}]
    assert proposition.remplir(zones, {"R:or": "1,3 et 0,5"})[0] == {"id": 1, "raison": "reflet de 1,3 et 0,5", "vues": [{"pose": 2}]}
    assert zones[0]["raison"].endswith("@R:or@")
    with pytest.raises(ValueError, match="pas mesurés"):
        proposition.remplir("@R:bois@", {})
    assert proposition.remplir("marche de @H:a/b_c@, 3 % (@P:a@)", {"H:a/b_c": "0,2 mm", "P:a": "5"}) == "marche de 0,2 mm, 3 % (5)"
    with pytest.raises(ValueError, match="pas mesurés"):
        proposition.remplir("marche de @H:a/b@", {})


@pytest.mark.parametrize("module", [proposition_minotaur, proposition_buddha, proposition_sneakers])
def test_textes_coherents(module):
    """Paires et variantes citent des zones qui existent, et chaque matière proposée est dans la légende."""
    zones_connues, materiaux = {z["nom"] for z in module.ZONES}, {m["nom"] for m in module.MATERIAUX}
    assert {bout[0] for p in module.PAIRES for bout in p[:2]} <= zones_connues
    variantes = getattr(module, "VARIANTES", [])
    assert {n for v in variantes for n in v.get("zones", {})} <= zones_connues
    proposees = {r["matiere"] for z in module.ZONES for r in z.get("reponses", []) if isinstance(r, dict)}
    assert {n for v in variantes for n in v.get("matieres", {})} <= materiaux | proposees
    assert {z["matiere"] for z in module.ZONES if z["statut"] == "sur"} <= materiaux
    ordres = [z["ordre"] for z in module.ZONES if "ordre" in z]
    assert len(ordres) == len(set(ordres))
    assert all(p[2] in {"meme", "meme_finition_differente", "differente", "ne_sait_pas"} and p[3] in {"sure", "moyenne"} for p in module.PAIRES)


def test_pieces_de_sneakers():
    """Chaque pièce dessinée va dans une zone et une seule, et chaque chiffre cité porte sur une pièce connue."""
    module = proposition_sneakers
    assert sorted(p for liste in module.PIECES_DE.values() for p in liste) == sorted(module.NOMS)
    textes = json.dumps([module.ZONES, module.PAIRES], ensure_ascii=False) + module.FICHE
    assert {n for bloc in re.findall(r"@[SGH]:([^@\s]+)@", textes) for n in bloc.split("/")} <= set(module.NOMS)
    dessins = json.loads(files("donnees").joinpath("dessins/sneakers.json").read_text(encoding="utf-8"))["dessins"]
    assert len(dessins) == 3


def test_corrections_de_limites_de_sneakers():
    """Chaque correction cite des pièces connues, et deux relecteurs qui se contredisent donnent un recoin."""
    module = proposition_sneakers
    contenu = json.loads(files("donnees").joinpath("dessins/sneakers_limites.json").read_text(encoding="utf-8"))
    corrections = [*contenu["preliminaires"], *module.FENTES, *(c for liste in contenu["relectures"].values() for c in liste)]
    assert {c["vers"] for c in corrections} | {x for c in corrections for x in c["depuis"]} <= set(module.NOMS)
    assert all(len(c["contour"]) >= 3 for c in corrections)
    assert {d[4] for d in module.DESACCORDS} <= set(module.NOMS)


def test_reunir_les_relecteurs(surface, monkeypatch):
    module = proposition_sneakers
    monkeypatch.setattr(module, "DESACCORDS", [])
    h, w = surface.carte(0).shape
    tout, gauche = [[-1, -1], [w, -1], [w, h], [-1, h]], [[-1, -1], [w // 2, -1], [w // 2, h], [-1, h]]
    piece = np.full(len(surface), module.P["film"], np.uint8)

    def correction(contour, vers):
        return [{"pose": 0, "contour": contour, "vers": vers, "depuis": ["film"]}]

    sortie = module.reunir(surface, piece, {"a": correction(tout, "lacets"), "b": correction(gauche, "mousse")}, {})
    ids, _, u = surface.visibles(0)
    assert (sortie[ids[u < w // 2 - 1]] == module.P["recoins"]).all() and (sortie[ids[u > w // 2 + 1]] == module.P["lacets"]).all()
    assert (sortie[np.setdiff1d(np.arange(len(surface)), ids)] == module.P["film"]).all()
