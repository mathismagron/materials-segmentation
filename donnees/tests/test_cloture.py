import json

import numpy as np
import pytest
from objet_fabrique import JEU, OBJET, fabriquer, proposer

from donnees import annotation, cloture, commun, relecture, zones


@pytest.fixture
def relue(tmp_path, monkeypatch):
    """Une relecture validée : la zone 4 reste incertaine, et le relecteur laisse une note."""
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    proposer(fabriquer(tmp_path))
    (annotation.dossier(JEU, OBJET, "claude") / "fiche.md").write_text("# Fiche : boîte\n\n## Sûr\n\nindices", encoding="utf-8")
    r = relecture.Relecture(JEU, OBJET, "d8", "claude", "alice")
    r.repondre_doute(4, "incertain", commentaire="note pour toi seul")
    r.repondre_paire(1, "meme", commentaire="note pour toi seul")
    r.valider()
    return r


def complement(**ajouts):
    return {"validation": 3, "date": "2026-12-26", "pourquoi": "réponse par message", **ajouts}


def test_complement_ecrit_dans_la_verite_seulement(relue):
    avant = {p.name: p.read_bytes() for p in relue.dossier.iterdir() if p.is_file()}
    matieres = [m["nom"] for m in relue.legende["materiaux"]]
    ajout = complement(paires=[{"id": 1, "reponse": "ne_sait_pas", "confiance": "sure", "raison": "le relecteur hésite"}],
                       raisons={relue.zone_nommee(4)["nom"]: "raison réécrite"}, descriptions={matieres[0]: "précisée"},
                       variantes=[{"nom": "tout_reuni", "fixee_le": "2026-12-26", "description": "une seule matière",
                                   "matieres": dict.fromkeys(matieres, "tout")}])
    annotation.finaliser(JEU, OBJET, "claude_relu_alice", ["d8"], version=2, complement=ajout)
    assert {p.name: p.read_bytes() for p in relue.dossier.iterdir() if p.is_file()} == avant
    verite = annotation.dossier_verite(JEU, OBJET)
    legende = json.loads((verite / "materiaux.json").read_text(encoding="utf-8"))
    paires = zones.lire_paires(verite / "paires.json")["paires"]
    assert zones.variantes(legende)[-1] == "tout_reuni" and legende["complement"]["pourquoi"] == "réponse par message"
    assert legende["materiaux"][0]["description"] == "précisée"
    assert zones.attendu(paires[0]) is None and paires[0]["premiere_reponse"]["reponse"] == "meme"
    assert paires[0]["proposition"]["reponse"] == "differente"
    fiche = (verite / "fiche.md").read_text(encoding="utf-8")
    assert fiche.startswith("# Fiche : boîte\n\n**Version 2, relue et validée par alice")
    assert "raison réécrite" in fiche and "« je ne sais pas » au lieu de « matières différentes ». le relecteur hésite" in fiche
    assert fiche.rstrip().endswith("indices") and "`tout_reuni`" in fiche
    for chemin in verite.glob("*.*"):
        assert b"pour toi seul" not in chemin.read_bytes()


def test_complement_perime_ou_faux_refuse(relue):
    contenu = json.loads((relue.dossier / "materiaux.json").read_text(encoding="utf-8"))
    paires = relue.paires_finales()
    for faux, message in [({"validation": 2}, "le revoir"), ({"zones": []}, "clés inconnues"),
                          ({"paires": [{"id": 1, "reponse": "peut-être", "confiance": "sure"}]}, "réponse inconnue"),
                          ({"variantes": [contenu["variantes"][0]]}, "existe déjà")]:
        with pytest.raises(ValueError, match=message):
            cloture.completer(contenu, paires, complement(**faux))


def test_parts_de_la_fiche(relue):
    contenu = json.loads((relue.dossier / "materiaux.json").read_text(encoding="utf-8"))
    faces = np.array([z["id"] for z in contenu["zones"]])
    sures = sum(z["statut"] == "sur" for z in contenu["zones"])
    texte = cloture.fiche("# Titre\nsuite", contenu, [], faces, np.ones(len(faces)), 1)
    assert f"{cloture.nombre(100 * sures / len(faces))} % de la surface compte dans la note" in texte
    assert "## Paires de points" not in texte


def test_complement_de_sneakers():
    from donnees import proposition_sneakers as ps

    contenu = json.loads((commun.Path(cloture.__file__).parent / "complements/sneakers.json").read_text(encoding="utf-8"))
    assert set(contenu["raisons"]) <= {z["nom"] for z in ps.ZONES} and not set(contenu) - cloture.CLES
