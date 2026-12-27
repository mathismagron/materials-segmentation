import copy
import json

import numpy as np
import pytest
from objet_fabrique import JEU, LEGENDE, OBJET, fabriquer, proposer, zones_vraies

from donnees import annotation, evaluation, geometrie, notation, relecture, zones


def test_table_principale_et_variante():
    etiquettes, noms = zones.table(zones.verifier(LEGENDE))
    assert noms == ["rouge", "bleu"]
    # Le bandeau poli reste du bleu, le dessus incertain sort de la note, un numéro inconnu aussi.
    assert etiquettes[[1, 2, 3, 4, 0, 9]].tolist() == [1, 2, 2, 255, 255, 255]
    etiquettes, noms = zones.table(LEGENDE, zones.FINITIONS_SEPAREES)
    assert noms == ["rouge", "bleu", "bleu_polie"] and etiquettes[[1, 2, 3, 4]].tolist() == [1, 2, 3, 255]
    legende = copy.deepcopy(LEGENDE)
    legende["variantes"].append({"nom": "dessus_rouge", "zones": {"dessus": "rouge"}})
    assert zones.table(zones.verifier(legende), "dessus_rouge")[0][4] == 1


@pytest.mark.parametrize("changement", [
    {"statut": "peut-etre"}, {"matiere": "inconnue"}, {"id": 255}, {"nom": "bas"}, {"statut": "incertain", "raison": ""}])
def test_legende_fausse_refusee(changement):
    legende = copy.deepcopy(LEGENDE)
    legende["zones"][0].update(changement)
    with pytest.raises(ValueError):
        zones.verifier(legende)


def test_couleur_d_une_matiere():
    legende = copy.deepcopy(LEGENDE)
    legende["materiaux"][0]["couleur"] = [200, 30, 0]
    assert zones.verifier(legende)
    for fausse in ("rouge", [200, 30], [200, 30, 300], [0.5, 0, 0]):
        legende["materiaux"][0]["couleur"] = fausse
        with pytest.raises(ValueError, match="couleur"):
            zones.verifier(legende)


def test_evaluation_ne_compte_jamais_255():
    vrai = np.array([[1, 1, 2, 2, 255, 255], [1, 1, 2, 2, 255, 255]])
    pred = np.array([[5, 5, 6, 6, 5, 7], [5, 5, 6, 6, 8, 6]])
    r = evaluation.comparer(pred, vrai)
    assert r["miou"] == 1 and r["ari"] == 1 and r["groupes_b"] == 2 and r["n"] == 8
    assert evaluation.ari(pred, vrai) == 1 and evaluation.miou_symetrique(pred, vrai) == 1
    f = evaluation.f1_frontieres(pred, vrai)
    assert f["f1"] == 1 and f["n_vrai"] == 2


def test_paires_notees():
    # Zones 2 et 3 : bas et bandeau, même bleu, l'un poli.
    paires = [{"reponse": r, "a": {"zone": 2}, "b": {"zone": 3}} for r in zones.REPONSES_PAIRE]
    # Une sortie constante réunit tout : juste sur « pareil », fausse sur « différent », 0,5 en tout.
    constante = zones.noter_paires(paires, [1, 1, 1, 1], [1, 1, 1, 1])
    assert constante["score"] == 0.5 and constante["n_a_reunir"] == 2 and constante["n_a_separer"] == 1
    variante = zones.noter_paires(paires, [1, 1, 1, 1], [1, 2, 2, 1], LEGENDE, zones.FINITIONS_SEPAREES)
    assert variante["score"] == 1 and variante["n_a_separer"] == 2
    # Une variante qui ne sépare pas ces deux zones garde la paire à réunir.
    autre = [{"reponse": "meme_finition_differente", "a": {"zone": 1}, "b": {"zone": 1}}]
    assert zones.noter_paires(autre, [1], [1], LEGENDE, zones.FINITIONS_SEPAREES)["reunies"] == 1
    assert np.isnan(zones.noter_paires(paires, [-1] * 4, [1] * 4)["score"])


def test_variante_qui_nomme_une_zone():
    legende = copy.deepcopy(LEGENDE)
    legende["variantes"].append({"nom": "bandeau_a_part", "zones": {"bandeau": "bleu_du_bandeau"}})
    paire = {"reponse": "meme", "a": {"zone": 2}, "b": {"zone": 3}}
    assert zones.attendu(paire, legende) is True and zones.attendu(paire, legende, "bandeau_a_part") is False
    assert zones.attendu({**paire, "b": {"zone": 1}, "reponse": "differente"}, legende, "bandeau_a_part") is False


def test_variante_qui_renomme_une_matiere():
    """La variante suit la matière d'une zone, même si la relecture l'a changée, et ne touche pas aux zones incertaines."""
    legende = copy.deepcopy(LEGENDE)
    legende["variantes"].append({"nom": "tout_rouge", "matieres": {"bleu": "rouge"}})
    assert zones.table(zones.verifier(legende), "tout_rouge")[0][[1, 2, 3, 4]].tolist() == [1, 1, 1, 255]
    paire = {"reponse": "differente", "a": {"zone": 1}, "b": {"zone": 2}}
    assert zones.attendu(paire, legende) is False and zones.attendu(paire, legende, "tout_rouge") is True
    legende["zones"][3].update(statut="sur", matiere="bleu")
    assert zones.table(legende, "tout_rouge")[0][4] == 1
    legende["variantes"][-1]["matieres"] = {"mauve": "rouge"}
    with pytest.raises(ValueError, match="matières inconnues"):
        zones.verifier(legende)


def test_finaliser_et_noter(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    obj = fabriquer(tmp_path)
    faces = proposer(obj)
    with pytest.raises(ValueError, match="validée"):
        annotation.finaliser(JEU, OBJET, "claude", ["d8"])
    r = relecture.Relecture(JEU, OBJET, "d8", "claude", "alice")
    r.valider()
    controles = annotation.finaliser(JEU, OBJET, "claude_relu_alice", ["d8"])["d8"]
    base = annotation.dossier_verite(JEU, OBJET)
    assert np.array_equal(np.load(base / "zone_faces.npy"), faces)
    assert set(np.unique(np.load(base / "materiau_faces.npy"))) == {1, 2, 255}
    carte, zone = (annotation.lire_carte(base / "d8/pose_00" / n) for n in ("materiau.png", "zone.png"))
    assert set(np.unique(carte[zone == 4])) == {255} and set(np.unique(carte[zone == 3])) == {2}
    assert controles["part_masque_incertaine"] > 0.1 and controles["part_masque_non_couverte"] < 0.01
    # Prédictions : la vérité avec, puis sans, les finitions séparées.
    vraies = {k: annotation.lire_carte(base / f"d8/pose_{k:02d}/zone.png").astype(int) for k in range(obj.n_poses)}
    reunies = {k: np.array([0, 1, 2, 2, 1])[z] for k, z in vraies.items()}
    note = notation.noter(JEU, OBJET, "d8", reunies, coherentes=True)
    assert note["moyenne"]["principale"]["ari"] == 1 and note["moyenne"]["finitions_separees"]["ari"] < 1
    assert note["paires"]["principale"]["score"] == 1 and note["paires"]["finitions_separees"]["separees"] == 0.5
    note = notation.noter(JEU, OBJET, "d8", vraies)
    assert note["moyenne"]["finitions_separees"]["ari"] == 1 and note["moyenne"]["principale"]["ari"] < 1
    assert json.loads((base / "materiaux.json").read_text(encoding="utf-8"))["relecteur"] == "alice"
    assert json.loads((base / "materiaux.json").read_text(encoding="utf-8"))["statut"] == "relu et validé par alice"
    # Des étiquettes numérotées à partir de 0 seraient lues comme « sans avis » par les paires : refusées.
    with pytest.raises(ValueError, match="à partir de 1"):
        notation.noter(JEU, OBJET, "d8", {k: carte - 1 for k, carte in reunies.items()})


def test_objet_libre(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    obj = fabriquer(tmp_path)
    assert obj.n_led == 5 and obj.n_poses == 4 and geometrie.charger(JEU, OBJET, "d4").image(0, 1).dtype == np.float32
    v, u = obj.pixels_masque(0, 7)
    faces, lieux = obj.lancer(0, v, u, points=True)
    assert (faces >= 0).all()
    v2, u2, z = obj.projeter(0, lieux)
    assert np.allclose(v2, v, atol=1e-3) and np.allclose(u2, u, atol=1e-3) and (z > 0).all()
    assert set(np.unique(zones_vraies(obj))) == {1, 2, 3, 4}
