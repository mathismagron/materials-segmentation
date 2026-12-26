import json
import threading
import urllib.error
import urllib.request

import numpy as np
import pytest
from objet_fabrique import JEU, OBJET, fabriquer, proposer

from donnees import annotation, atelier, atelier_relecture, cellules, relecture


@pytest.fixture
def boite(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    obj = fabriquer(tmp_path)
    proposer(obj)
    return obj


def ouvrir():
    return relecture.Relecture(JEU, OBJET, "d8", "claude", "alice")


def carre(r, k, taille=8):
    """Petit carré au milieu de la plus grande zone vue en pose `k`, et le masque qui le peint."""
    carte = r.carte(k)
    v, u = np.nonzero(carte == np.bincount(carte[(carte > 0) & (carte < 255)]).argmax())
    masque = np.zeros(carte.shape, bool)
    i, j = int(np.median(v)), int(np.median(u))
    masque[i:i + taille, j:j + taille] = True
    return masque


def test_cellules(boite):
    s = cellules.ouvrir(JEU, OBJET, "d8")
    assert np.isclose(s.aire.sum(), 6 * 60 * 60) and len(s.face_cellule) == len(boite.maillage.faces)
    for k in range(4):
        ids, v, u = s.visibles(k)
        # Les faces visibles d'une boîte sont exactement celles qui regardent la caméra.
        attendues = np.flatnonzero(((boite.C[k] - s.position) * s.normale).sum(1) > 0)
        assert np.isin(attendues, ids).mean() > 0.97 and np.isin(ids, attendues).all()
        vues = s.carte(k)[v, u]
        assert np.linalg.norm(s.position[vues] - s.position[ids], axis=1).max() < 12 * s.pixel


def test_peindre_se_voit_dans_les_autres_poses(boite):
    r = ouvrir()
    masque = carre(r, 0)
    geste = r.peindre(0, 4, masque)
    assert geste["peintes"] > 0 and (r.carte(0)[masque] == 4).mean() > 0.95
    dehors = ~masque & (r.carte(0) > 0)
    avant = relecture.Relecture(JEU, OBJET, "d8", "claude", "bob").carte(0)
    assert (r.carte(0)[dehors] == avant[dehors]).mean() > 0.97
    assert r.peindre(0, 4, masque) is None
    # La gomme (zone 0) remet la proposition.
    r.peindre(0, 0, masque)
    assert np.array_equal(r.zone, r.zone_depart)


def test_annuler_retablir_et_reprendre(boite):
    r = ouvrir()
    assert [z["nom"] for z in r.questions()] == ["dessus", "bandeau"]
    r.repondre_doute(4, "sur", "vert", commentaire="vu en pose 1")
    r.repondre_paire(1, "ne_sait_pas", "moyenne")
    r.peindre(0, 4, carre(r, 0))
    peinte = r.zone.copy()
    assert r.annuler()["action"] == "peindre" and np.array_equal(r.zone, r.zone_depart)
    assert r.retablir()["action"] == "peindre" and np.array_equal(r.zone, peinte)
    r.annuler()
    r.annuler()
    assert r.reponses == {} and r.doutes[4]["matiere"] == "vert"
    r.repondre_paire(1, "meme")
    assert r.retablir() is None
    # Reprise dans un autre processus : même état, rien de perdu.
    s = ouvrir()
    assert s.reponses[1]["reponse"] == "meme" and s.zone_nommee(4)["statut"] == "sur"
    assert s.zone_nommee(4)["decide_par"] == "alice" and "vert" in [m["nom"] for m in s.legende["materiaux"]]
    assert np.array_equal(s.zone, r.zone)


def test_journal_coupe_en_pleine_ecriture(boite):
    r = ouvrir()
    r.repondre_paire(1, "meme")
    chemin = r.dossier / "journal.jsonl"
    entier = chemin.read_bytes()
    chemin.write_bytes(entier + b'{"n": 2, "action": "pai')
    s = ouvrir()
    assert len(s.journal) == 1 and chemin.read_bytes() == entier
    s.repondre_paire(2, "differente")
    assert len(ouvrir().journal) == 2
    chemin.write_bytes(b"abime\n" + entier)
    with pytest.raises(ValueError, match="illisible"):
        ouvrir()


def test_valider_garde_la_proposition_intacte(boite):
    source = annotation.dossier(JEU, OBJET, "claude")
    avant = {p.name: p.read_bytes() for p in source.iterdir()}
    r = ouvrir()
    r.repondre_doute(4, "sur", "rouge")
    r.repondre_paire(1, "ne_sait_pas")
    nouvelle = r.nouvelle_zone("rayure", "incertain", raison="à préciser")
    r.peindre(0, nouvelle["id"], carre(r, 0))
    bilan = r.valider()
    assert bilan["doutes"] == 1 and bilan["paires"] == 1 and 0 < bilan["part_repeinte"] < 0.2
    assert {p.name: p.read_bytes() for p in source.iterdir()} == avant
    faces, matieres = (np.load(r.dossier / f"{n}.npy") for n in ("zone_faces", "materiau_faces"))
    depart, changees = np.load(source / "zone_faces.npy"), np.load(r.dossier / "modifiees_faces.npy")
    assert np.array_equal(faces[~changees], depart[~changees]) and (faces[changees] == nouvelle["id"]).all()
    assert set(np.unique(matieres[faces == 4])) == {1} and set(np.unique(matieres[changees])) == {255}
    legende = json.loads((r.dossier / "materiaux.json").read_text(encoding="utf-8"))
    decide = {z["nom"]: z["decide_par"] for z in legende["zones"]}
    assert decide == {"haut": "claude", "bas": "claude", "bandeau": "claude", "dessus": "alice", "rayure": "alice"}
    paires = json.loads((r.dossier / "paires.json").read_text(encoding="utf-8"))["paires"]
    assert paires[0]["auteur"] == "alice" and paires[0]["proposition"]["reponse"] == "differente"
    assert ouvrir().valide and not r.repondre_paire(2, "meme") is None and r.valide is None


def test_refus(boite):
    r = ouvrir()
    for action in (lambda: r.repondre_doute(4, "sur"), lambda: r.repondre_doute(99, "incertain"),
                   lambda: r.repondre_paire(1, "peut-etre"), lambda: r.repondre_paire(77, "meme"),
                   lambda: r.nouvelle_zone("haut", "incertain"), lambda: r.modifier_zone(1, id=3)):
        with pytest.raises((ValueError, StopIteration)):
            action()
    assert r.journal == []


def test_serveur(boite):
    atelier, serveur = atelier_relecture.creer(JEU, OBJET, "claude", "alice", port=0)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{serveur.server_address[1]}"

    def lire(chemin, corps=None, **entetes):
        with urllib.request.urlopen(urllib.request.Request(base + chemin, data=corps, headers=entetes)) as reponse:
            return reponse.read()

    try:
        assert b"Atelier" in lire("/") and b"demarrerRelecture" in lire("/relecture.js")
        session = json.loads(lire("/api/session"))
        assert session["n_led"] == 5 and [z["nom"] for z in session["questions"]] == ["dessus", "bandeau"]
        assert [len(p["choix"]) > 0 for p in session["paires"]] == [True] * 3
        # Les deux premières paires ont une pose commune, la troisième relie deux faces opposées.
        memes = [p["choix"][0]["a"]["pose"] == p["choix"][0]["b"]["pose"] for p in session["paires"]]
        assert memes == [True, True, False]
        info = json.loads(lire("/api/pose/0/info"))
        zones = np.frombuffer(lire("/api/pose/0/zones"), np.uint8).reshape(info["hauteur"], info["largeur"])
        assert set(np.unique(zones)) <= {0, 1, 2, 3, 4, 255}
        assert lire("/api/pose/0/vue/led4.jpg")[:2] == b"\xff\xd8" and lire("/api/pose/0/vue/mediane.jpg")
        v, u = np.nonzero(zones == 1)
        boite_uv = [int(np.median(v)), int(np.median(u)), 5, 5]
        r = json.loads(lire(f"/api/pose/0/peindre?zone=2&boite={','.join(map(str, boite_uv))}", b"\x01" * 25))
        assert r["peintes"] > 0 and r["etat"]["annulable"] == "peindre"
        assert json.loads(lire("/api/geste/annuler", b"{}"))["geste"]["pose"] == 0
        # Un geste renvoyé après une coupure (même clé) rend la même réponse sans compter deux fois.
        coup, cle = f"/api/pose/0/peindre?zone=2&boite={','.join(map(str, boite_uv))}", {"X-Geste": "abc"}
        premier, second = (json.loads(lire(coup, b"\x01" * 25, **cle)) for _ in range(2))
        assert premier["peintes"] == second["peintes"] > 0 and premier["etat"]["gestes"] == second["etat"]["gestes"] == 1
        premier, second = (json.loads(lire("/api/geste/annuler", b"{}", **{"X-Geste": "def"})) for _ in range(2))
        assert premier["geste"]["n"] == second["geste"]["n"] and second["etat"]["gestes"] == 0
        poses = json.loads(lire("/api/zone/4"))
        assert len(poses) == 4 and poses[0]["pixels"] >= poses[-1]["pixels"]
        assert set(json.loads(lire("/api/suivre?pose=0&v=40&u=60&vers=1"))) == {"v", "u"}
        for chemin, corps, entetes, code in (("/api/pose/9/info", None, {}, 400), ("/api/pose/0/vue/../x.jpg", None, {}, 400),
                                             ("/rien", None, {}, 404), ("/api/geste/paire", b'{"paire": 9, "reponse": "meme"}', {}, 400),
                                             ("/api/geste/valider", b"{}", {"Origin": "http://ailleurs.example"}, 403)):
            with pytest.raises(urllib.error.HTTPError) as erreur:
                lire(chemin, corps, **entetes)
            assert erreur.value.code == code
        assert json.loads(lire("/api/geste/valider", b"{}"))["bilan"]["paires_total"] == 3
    finally:
        atelier.photos.arret.set()
        serveur.shutdown()
        serveur.server_close()


def test_ancien_atelier_au_bord_de_la_photo(boite):
    # La marge autour de l'objet dépasse ici de la photo : l'atelier de peinture doit quand même enregistrer.
    a = atelier.Atelier(JEU, OBJET, "bob", "d8", [0], "claude")
    info = a.info(0)
    etiquettes, touche = a.depart(0)
    assert etiquettes.shape == (info["hauteur"], info["largeur"])
    # La zone incertaine de la proposition arrive sans avis, jamais comme une matière.
    assert set(np.unique(etiquettes)) == {0, 1, 2}
    assert a.enregistrer(0, etiquettes.tobytes() + touche.tobytes())["enregistre"]
