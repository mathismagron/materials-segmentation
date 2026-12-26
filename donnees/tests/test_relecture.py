import json
import threading
import urllib.error
import urllib.request

import numpy as np
import pytest
from objet_fabrique import JEU, OBJET, fabriquer, proposer

from donnees import annotation, atelier, atelier_relecture, cellules, commun, paquets, photos, relecture
from donnees.__main__ import nom_simple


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
        entetes = {"X-Relecture": "essai/boite/claude/alice", **entetes}
        requete = urllib.request.Request(base + chemin, data=corps, headers=entetes)
        with urllib.request.urlopen(requete) as reponse:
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
                                             ("/api/geste/valider", b"{}", {"Origin": "http://ailleurs.example"}, 403),
                                             ("/api/geste/valider", b"{}", {"X-Relecture": "essai/autre/claude/alice"}, 409)):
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


def test_journal_repare(boite):
    r = ouvrir()
    r.repondre_paire(1, "meme", commentaire="vu de très près")
    chemin = r.dossier / "journal.jsonl"
    entier = chemin.read_bytes()
    # Coupure juste avant le retour à la ligne : le geste compte, et le suivant ne se colle pas derrière.
    chemin.write_bytes(entier[:-1])
    ouvrir().repondre_paire(2, "meme")
    assert [g["n"] for g in ouvrir().journal] == [1, 2]
    # Coupure au milieu d'un accent.
    chemin.write_bytes(entier + entier[: entier.index("è".encode()) + 1])
    assert len(ouvrir().journal) == 1 and chemin.read_bytes() == entier


def test_ecriture_ratee_ne_salit_pas_le_journal(boite, monkeypatch):
    r = ouvrir()
    r.repondre_paire(1, "meme")
    avant = (r.dossier / "journal.jsonl").read_bytes()
    with monkeypatch.context() as m:
        m.setattr(relecture.os, "fsync", lambda f: (_ for _ in ()).throw(OSError("disque plein")))
        for action in (lambda: r.repondre_paire(2, "meme"), lambda: r.peindre(0, 4, carre(r, 0))):
            with pytest.raises(OSError):
                action()
    assert (r.dossier / "journal.jsonl").read_bytes() == avant and len(r.journal) == 1
    r.peindre(0, 4, carre(r, 0))
    assert np.array_equal(ouvrir().zone, r.zone)


def test_meme_reponse_une_seule_fois(boite):
    r = ouvrir()
    assert r.repondre_paire(1, "meme") and r.repondre_paire(1, "meme") is None
    assert r.repondre_paire(1, "meme", "moyenne")
    assert r.repondre_doute(4, "sur", "vert") and r.repondre_doute(4, "sur", "vert") is None
    assert len(r.journal) == 3


def test_changer_d_avis_ne_laisse_pas_de_trace(boite):
    r = ouvrir()
    r.repondre_doute(4, "sur", "vrt", commentaire="faute")
    r.repondre_doute(4, "sur", "vert")
    r.repondre_doute(4, "incertain")
    zone = r.zone_nommee(4)
    assert zone["matiere"] == "rouge" and zone["raison"] == "trop sombre" and "commentaire" not in zone
    # Une zone proposée sûre et rendue incertaine prend la raison du relecteur, pas celle qui la disait sûre.
    r.repondre_doute(3, "incertain", commentaire="trait net")
    assert r.zone_nommee(3)["raison"] == "trait net"
    r.modifier_zone(1, statut="incertain")
    assert r.zone_nommee(1)["raison"] == relecture.RAISON_PAR_DEFAUT
    r.repondre_paire(1, "ne_sait_pas")
    r.valider()
    legende = json.loads((r.dossier / "materiaux.json").read_text(encoding="utf-8"))
    assert [m["nom"] for m in legende["materiaux"]] == ["rouge", "bleu"]
    paire = r.paires_finales()[0]
    assert paire["raison"] == "" and paire["proposition"]["raison"] == "couleur"


def test_finaliser_refuse_une_validation_depassee(boite):
    (annotation.dossier(JEU, OBJET, "claude") / "fiche.md").write_text("fiche", encoding="utf-8")
    r = ouvrir()
    r.repondre_doute(4, "sur", "vert")
    r.valider()
    assert r.valide and annotation.finaliser(JEU, OBJET, "claude_relu_alice", ["d8"])
    fiche = (annotation.dossier_verite(JEU, OBJET) / "fiche.md").read_text(encoding="utf-8")
    assert fiche.startswith("fiche\n\n**Version 1, relue et validée par alice") and "laissé incertain" not in fiche
    r.annuler()
    assert r.valide is None and r.doutes == {}
    with pytest.raises(ValueError, match="changé depuis"):
        annotation.finaliser(JEU, OBJET, "claude_relu_alice", ["d8"])
    # Une vérité à l'ancien format ne garde rien de la version à zones.
    base = annotation.dossier(JEU, OBJET, "bob")
    base.mkdir()
    np.save(base / "materiau_faces.npy", np.ones(len(boite.maillage.faces), np.uint8))
    annotation.materiaux(JEU, OBJET, "bob", ["carton"])
    annotation.finaliser(JEU, OBJET, "bob", ["d8"])
    verite = annotation.dossier_verite(JEU, OBJET)
    assert not [p for p in verite.rglob("zone*") if "annotation" not in p.parts] and not (verite / "paires.json").exists()


def test_proposition_refaite_refusee(boite):
    r = ouvrir()
    legende = annotation.dossier(JEU, OBJET, "claude") / "materiaux.json"
    legende.write_text(legende.read_text(encoding="utf-8").replace("trop sombre", "trop clair"), encoding="utf-8")
    r = ouvrir()  # aucun geste encore : rien à protéger
    r.repondre_paire(1, "meme")
    legende.write_text(legende.read_text(encoding="utf-8").replace("trop clair", "ombre"), encoding="utf-8")
    with pytest.raises(ValueError, match="a changé"):
        ouvrir()


def test_caches_refaits_quand_les_donnees_changent(boite):
    s = cellules.ouvrir(JEU, OBJET, "d8")
    avant = [s.carte(k) for k in (0, 1)]
    photos.preparer_pose(JEU, OBJET, "d8", 0)
    chemin = photos.dossier(JEU, OBJET, "d8") / "echelle.json"
    reglages = photos.echelle(boite)
    assert 0.5 <= reglages["gain_mediane"] <= 3 and 50 <= reglages["luminosite"] <= 400
    chemin.write_text(json.dumps({"blanc": reglages["blanc"], "luminosite": 100}))  # cache d'avant ce réglage
    assert photos.echelle(boite) == reglages
    photos.verifier_cache(boite)
    assert photos.prete(JEU, OBJET, "d8", 0)
    chemin = boite.dossier / "objet.json"
    contenu = json.loads(chemin.read_text())
    contenu["poses"][0], contenu["poses"][1] = contenu["poses"][1], contenu["poses"][0]
    chemin.write_text(json.dumps(contenu, indent=2))
    neuf = cellules.ouvrir(JEU, OBJET, "d8")
    assert np.array_equal(neuf.carte(0), avant[1]) and not np.array_equal(neuf.carte(0), avant[0])
    photos.verifier_cache(neuf.obj)
    assert not photos.prete(JEU, OBJET, "d8", 0)


def test_zone_plus_fine_qu_une_cellule(boite, monkeypatch):
    monkeypatch.setattr(cellules, "FINESSE", 400)
    base = annotation.dossier(JEU, OBJET, "claude")
    faces, legende = np.load(base / "zone_faces.npy"), json.loads((base / "materiaux.json").read_text(encoding="utf-8"))
    faces[np.flatnonzero(faces == 1)[::40]] = 5
    legende["zones"].append({"id": 5, "nom": "lisere", "statut": "incertain", "matiere": None, "raison": "trop fin"})
    np.save(base / "zone_faces.npy", faces)
    (base / "materiaux.json").write_text(json.dumps(legende), encoding="utf-8")
    r = ouvrir()
    assert not (r.zone_depart == 5).any() and "lisere" in [z["nom"] for z in r.questions()]
    r.valider()
    assert np.array_equal(np.load(r.dossier / "zone_faces.npy"), faces)
    assert "lisere" in [z["nom"] for z in json.loads((r.dossier / "materiaux.json").read_text(encoding="utf-8"))["zones"]]


def test_un_seul_atelier_par_relecture(boite, capsys):
    dossier = annotation.dossier(JEU, OBJET, relecture.nom_dossier("claude", "alice"))
    premier, second = commun.Verrou(dossier / "verrou"), commun.Verrou(dossier / "verrou")
    assert premier.prendre() and not second.prendre()
    atelier_relecture.lancer(JEU, OBJET, "claude", "alice", ouvrir=False)
    assert "se prépare déjà" in capsys.readouterr().out
    premier.rendre()
    assert second.prendre()
    second.rendre()


def test_rien_de_prive_dans_l_archive(boite):
    r = ouvrir()
    r.peindre(0, 4, carre(r, 0))
    r.valider()
    noms = {p.name for p in paquets.fichiers(JEU, OBJET, "verite")}
    assert "zone_faces.npy" in noms and not noms & {"journal.jsonl", "000001.npy", "proposition.json", "verrou"}


def test_nom_du_relecteur():
    assert [nom_simple(n) for n in ("Élodie Martin", "xelema", "Iñigo", "李")] == ["elodie-martin", "xelema", "inigo", ""]


def test_la_meme_matiere_garde_sa_finition(boite):
    r = relecture.Relecture(JEU, OBJET, "d8", "claude", "moi")
    polie = next(z for z in r.legende["zones"] if z.get("finition"))
    r.repondre_doute(polie["id"], "sur", polie["matiere"])
    assert r.zone_nommee(polie["id"])["finition"] == polie["finition"]
    r.repondre_doute(polie["id"], "sur", "autre_chose")
    assert r.zone_nommee(polie["id"])["finition"] is None
