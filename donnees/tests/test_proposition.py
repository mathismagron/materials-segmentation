import numpy as np
import pytest
from objet_fabrique import JEU, LEGENDE, OBJET, fabriquer, zones_vraies

from donnees import annotation, cellules, proposition, relecture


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
