import hashlib
import json
import shutil
import tarfile

import pytest

from donnees import acces, commun, hub, martine, paquets


@pytest.fixture
def racine(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path / "donnees"))
    monkeypatch.setenv("MATSEG_MARTINE_SOURCE", "dataverse")
    (tmp_path / "donnees").mkdir()
    return tmp_path / "donnees"


def ecrire(chemin, texte):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte)


def scene_banc(base):
    ecrire(base / "calibration/lights/anisotropic.json", "{}")
    ecrire(base / "docs/mvps_led_exclusions.json", "{}")
    ecrire(base / "s01/mvps/d8/sfm.json", "{}")
    ecrire(base / "s01/mvps/d8/images/pose_00/lighting_00.exr", "image")
    ecrire(base / "s01/gt/gt.ply", "maillage")
    ecrire(base / "s01/verite/materiaux.json", "{}")
    ecrire(base / "s01/verite/pose_00/materiau.png", "labels")
    ecrire(base / "s01/verite/brut/pose_00/led_00.exr", "brut")


@pytest.fixture
def faux_hub(tmp_path, monkeypatch):
    depot = tmp_path / "hub"
    appels = []

    def envoyer(local, chemin, message):
        (depot / chemin).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(local, depot / chemin)
        return "commit-envoi"

    def telecharger(chemin):
        appels.append(chemin)
        local = commun.interne("tmp", "hub", chemin)
        shutil.copy(depot / chemin, local)
        return local, "commit-1234"

    monkeypatch.setenv("MATSEG_HF_DEPOT", "groupe/essai")
    monkeypatch.setattr(hub, "envoyer", envoyer)
    monkeypatch.setattr(hub, "telecharger", telecharger)
    monkeypatch.setattr(hub, "existe", lambda chemin: (depot / chemin).exists())
    return depot, appels


def test_archive_sans_brut(racine):
    scene_banc(racine / "synthetic")
    noms = [p.as_posix() for p in paquets.fichiers("synthetic", "s01", "verite")]
    assert noms == ["s01/verite/materiaux.json", "s01/verite/pose_00/materiau.png"]
    assert paquets.chemin_hub("synthetic-cluster", "s01", "d8") == "synthetic/s01/d8.tar"
    assert paquets.chemin_hub("martine", "rock", "verite") == "martine/rock/verite.tar"
    assert paquets.chemin_hub("verdict-affinite", "v01_corne", "verite") == "verdict-affinite/v01_corne/verite.tar"
    assert paquets.chemin_hub("verdict-affinite", None, "commun") == "verdict-affinite/commun.tar"
    assert paquets.chemin_hub("bonn2011", "minotaur", "verite") == "bonn2011/minotaur/verite.tar"


def test_publier_puis_assurer_puis_vider(racine, faux_hub):
    depot, appels = faux_hub
    scene_banc(racine / "synthetic")
    for objet, quoi in [(None, "commun"), ("s01", "d8"), ("s01", "verite")]:
        acces.publier("synthetic", objet, quoi)
    shutil.rmtree(racine / "synthetic")

    acces.assurer("synthetic", "s01", "d8")
    assert (racine / "synthetic/s01/mvps/d8/images/pose_00/lighting_00.exr").read_text() == "image"
    assert (racine / "synthetic/s01/verite/pose_00/materiau.png").exists()
    assert not (racine / "synthetic/s01/verite/brut").exists()
    assert len(appels) == 3

    acces.assurer("synthetic", "s01", "d8")
    assert len(appels) == 3
    assert {ligne[0] for ligne in acces.etat()} == {"synthetic/commun", "synthetic/s01/d8", "synthetic/s01/verite"}

    ecrire(racine / "synthetic/s01/verite/notes_locales.txt", "a garder")
    assert acces.vider("synthetic", "s01") == 5
    assert (racine / "synthetic/s01/verite/notes_locales.txt").exists()
    assert not (racine / "synthetic/s01/mvps").exists()
    assert (racine / "synthetic/calibration/lights/anisotropic.json").exists()


def test_objet_de_bonn_sans_ses_photos(racine, faux_hub, capsys):
    """Nos labels et la calibration recalée voyagent, pas les photos ni le maillage des auteurs."""
    base = racine / "bonn2011/statue"
    for nom in ("masques/vue_001.png", "images/vue_001/flash_002.exr", "maillage.ply", "verite/materiaux.json",
                "verite/annotation/claude_relu_alice/materiaux.json", "verite/annotation/claude/fiche.md"):
        (base / nom).parent.mkdir(parents=True, exist_ok=True)
        (base / nom).write_text(nom)
    pose = {"images": ["images/vue_001/flash_002.exr"], "masque": "masques/vue_001.png"}
    (base / "objet.json").write_text(json.dumps({"source": "https://exemple/Statue", "maillage": "maillage.ply", "poses": [pose]}))
    for quoi in ("calibration", "verite"):
        acces.publier("bonn2011", "statue", quoi)
    acces.assurer("bonn2011", "statue")
    assert "absents" not in capsys.readouterr().out
    shutil.rmtree(racine / "bonn2011")
    acces.assurer("bonn2011", "statue", verite=False)
    assert not (base / "verite").exists()
    acces.assurer("bonn2011", "statue")
    assert sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()) == [
        "masques/vue_001.png", "objet.json", "verite/annotation/claude/fiche.md", "verite/materiaux.json"]
    assert "bonn2011 Statue --vues 1 --flashs 1" in capsys.readouterr().out


def test_donnees_locales_reconnues(racine, faux_hub):
    _, appels = faux_hub
    scene_banc(racine / "synthetic")
    acces.assurer("synthetic", "s01", "d8")
    assert appels == []
    assert acces.vider("synthetic") == 0
    assert (racine / "synthetic/s01/mvps/d8/sfm.json").exists()


def test_extraction_interrompue_refaite(racine, faux_hub):
    depot, appels = faux_hub
    scene_banc(racine / "synthetic")
    acces.publier("synthetic", "s01", "d8")
    shutil.rmtree(racine / "synthetic/s01")
    commun._fichier_marqueur("synthetic/s01/d8", ".en_cours").touch()
    ecrire(racine / "synthetic/s01/mvps/d8/sfm.json", "{}")
    acces._assurer_hub("synthetic", "s01", "d8", racine / "synthetic/s01/mvps/d8/sfm.json")
    assert appels == ["synthetic/s01/d8.tar"]
    assert commun.present("synthetic/s01/d8", racine / "rien")


def faux_dataverse(tmp_path, monkeypatch, element, parties):
    serveur = tmp_path / "serveur"
    entrees = []
    for i, contenu in enumerate(parties):
        archive = tmp_path / f"partie{i}.tar"
        with tarfile.open(archive, "w") as tar:
            for nom, texte in contenu.items():
                fichier = tmp_path / "src" / nom
                ecrire(fichier, texte)
                tar.add(fichier, arcname=nom)
        cible = serveur / "api/access/datafile" / str(100 + i)
        cible.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(archive, cible)
        octets = archive.read_bytes()
        entrees.append({"element": element, "nom": f"x_part{i + 1:04d}.tar", "taille": len(octets), "id": 100 + i,
                        "md5": hashlib.md5(octets).hexdigest()})
    commun.interne(f"martine-dataverse-{martine.VERSION}.json").write_text(json.dumps(entrees))
    monkeypatch.setattr(martine, "SERVEUR", serveur.as_uri())
    return entrees


def test_martine_en_plusieurs_parties(racine, tmp_path, monkeypatch):
    faux_dataverse(tmp_path, monkeypatch, "rock/mvps/d2", [
        {"rock/mvps/d2/sfm.json": "{}", "rock/mvps/d2/images/pose_00/lighting_00.exr": "a"},
        {"rock/mvps/d2/images/pose_01/lighting_00.exr": "b"},
    ])
    assert martine.assurer_element("rock/mvps/d2")
    assert (racine / "martine/rock/mvps/d2/images/pose_01/lighting_00.exr").read_text() == "b"
    contenu = commun.marqueur("martine/rock/mvps/d2")
    assert contenu["source"]["complet"] and len(contenu["fichiers"]) == 3
    assert not list(commun.interne("tmp", "x").parent.glob("*.tar"))


def test_martine_md5_faux(racine, tmp_path, monkeypatch):
    entrees = faux_dataverse(tmp_path, monkeypatch, "rock/gt", [{"rock/gt/gt.ply": "m"}])
    entrees[0]["md5"] = "0" * 32
    commun.interne(f"martine-dataverse-{martine.VERSION}.json").write_text(json.dumps(entrees))
    monkeypatch.setattr(martine.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError):
        martine.assurer_element("rock/gt")
    assert not (racine / "martine/rock/gt/gt.ply").exists()


def test_copie_martine_sur_hub(racine, tmp_path, monkeypatch, faux_hub):
    depot, appels = faux_hub
    monkeypatch.setenv("MATSEG_MARTINE_SOURCE", "auto")
    ecrire(racine / "martine/rock/mvps/d8/sfm.json", "{}")
    ecrire(racine / "martine/rock/mvps/d8/images/pose_00/lighting_00.exr", "image")
    ecrire(racine / "martine/rock/mvps/d8/verite/annotation/x.png", "a exclure")
    assert paquets.chemin_hub("martine", None, "rock/mvps/d8") == "martine/rock/mvps/d8.tar"
    acces.publier("martine", None, "rock/mvps/d8")
    shutil.rmtree(racine / "martine")
    faux_dataverse(tmp_path, monkeypatch, "rock/gt", [{"rock/gt/gt.ply": "m"}])
    assert martine.assurer_element("rock/mvps/d8")
    assert appels == ["martine/rock/mvps/d8.tar"]
    assert (racine / "martine/rock/mvps/d8/images/pose_00/lighting_00.exr").read_text() == "image"
    assert not (racine / "martine/rock/mvps/d8/verite").exists()
    assert commun.marqueur("martine/rock/mvps/d8")["source"]["type"] == "huggingface"
    assert martine.assurer_element("rock/gt")
    assert commun.marqueur("martine/rock/gt")["source"]["type"] == "dataverse"
    monkeypatch.setenv("MATSEG_MARTINE_SOURCE", "dataverse")
    assert not martine.depuis_hub("rock/mvps/d8")


def test_element_absent(racine, tmp_path, monkeypatch):
    faux_dataverse(tmp_path, monkeypatch, "rock/gt", [{"rock/gt/gt.ply": "m"}])
    assert not martine.assurer_element("coin/gt", obligatoire=False)
    with pytest.raises(ValueError):
        martine.assurer_element("coin/mvps/d8")


def test_transferts_xet_rapides_par_defaut():
    import os
    import subprocess
    import sys
    code = "import donnees, huggingface_hub.constants as c; print(c.HF_XET_HIGH_PERFORMANCE)"
    env = {k: v for k, v in os.environ.items() if k != "HF_XET_HIGH_PERFORMANCE"}
    sortie = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert sortie.stdout.strip() == "True"
    env["HF_XET_HIGH_PERFORMANCE"] = "0"
    sortie = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert sortie.stdout.strip() == "False"
