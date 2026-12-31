"""`minotaur` et `buddha` sous des flashs tout autour : ce qui est partagé, ce qui change, sans réseau ni maillage."""

import json

import numpy as np
import pytest
from donnees import bonn2011 as B
from PIL import Image

from labo.reel import bonn_loin as L
from test_lampes_angle import triangle

VUES = [7, 3, 12]
FLASHS = {k: a for k, a in enumerate(np.linspace(5, 179, 40), 1)}  # numéro du flash : angle à la caméra


def cam(k):
    a = np.radians(FLASHS.get(k, 0))
    return {"K": np.eye(3), "R": np.eye(3), "C": np.array([0, 0, 600.0]), "flash": 600 * np.array([np.sin(a), 0, np.cos(a)])}


@pytest.fixture
def racines(tmp_path, monkeypatch):
    """L'objet ordinaire, déjà recalé et annoté, et un téléchargeur qui n'écrit que ce que le vrai écrirait."""
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path / "donnees")), monkeypatch.delenv("DONNEES_LOIN", raising=False)
    d = tmp_path / "donnees/bonn2011/buddha"
    triangle(d / "maillage.ply")
    for x in ("masques", "verite/d8/pose_00"):
        (d / x).mkdir(parents=True)
    (d / "verite/materiaux.json").write_text("{}")
    poses = []
    for v in VUES:
        noms = [f"images/vue_{v:03d}/flash_{f:03d}.exr" for f in (1, 2, 3)]
        for n in noms:
            B.ecrire_exr(d / n, np.full((6, 8, 3), 0.5, np.float32))
        Image.new("L", (8, 6), 255).save(d / f"masques/vue_{v:03d}.png")
        poses.append({"K": (2 * np.eye(3)).tolist(), "R": np.eye(3).tolist(), "C": [0, 0, 600.0], "images": noms, "masque": f"masques/vue_{v:03d}.png", "lumieres": [cam(f)["flash"].tolist() for f in (1, 2, 3)], "recalage": [0.1, 0.2]})
    (d / "objet.json").write_text(json.dumps({"maillage": "maillage.ply", "poses": poses}))
    pris = []

    def preparer(objet, n_vues, n_flashs, plan=False, fils=4):
        base = B.commun.racine() / B.JEU / objet.lower()
        vues, _ = B.choisir_vues(None, None, n_vues)
        choix = {k: B.choisir_flashs(cam(0), {f: cam(f) for f in FLASHS}, list(FLASHS), np.zeros(3), n_flashs) for k in vues}
        if plan:
            return choix
        ancien = {p["masque"]: p for p in json.loads((base / "objet.json").read_text())["poses"]}
        P = []
        for k in vues:
            noms = [f"images/vue_{k:03d}/flash_{f:03d}.exr" for f in choix[k]]
            for n in (n for n in noms if not (base / n).exists()):
                pris.append(n), B.ecrire_exr(base / n, np.zeros((6, 8, 3), np.float32))
            m = f"masques/vue_{k:03d}.png"
            P.append({"K": ancien[m]["K"], "recalage": ancien[m]["recalage"], "R": np.eye(3).tolist(), "C": [0, 0, 600.0], "images": noms, "masque": m, "lumieres": [cam(f)["flash"].tolist() for f in choix[k]]})
        (base / "objet.json").write_text(json.dumps({"maillage": "maillage.ply", "poses": P}))
        return choix

    monkeypatch.setattr(B, "preparer", preparer)
    return d, tmp_path / "donnees_loin/bonn2011/buddha", pris


def test_flashs_tout_autour_memes_vues_sans_toucher_a_l_existant(racines, capsys):
    source, but, pris = racines
    avant = {f: f.read_bytes() for f in source.rglob("*") if f.is_file()}
    fonctions = B.choisir_vues, B.choisir_flashs
    L.principal(["Buddha", "--flashs", "12"])
    assert avant == {f: f.read_bytes() for f in source.rglob("*") if f.is_file()} and (B.choisir_vues, B.choisir_flashs) == fonctions
    b = json.loads((but / "objet.json").read_text())
    assert L.vues_de(b) == VUES and all(p["K"][0][0] == 2 and p["recalage"] for p in b["poses"])  # vues recalées, même ordre
    A = L.angles(b, np.zeros(3))
    assert A.shape == (3, 12) and A.min() < 6 and 165 < A.max() <= 175 and (A > 90).mean() > 0.3
    assert (but / "verite/materiaux.json").exists() and (but / "masques/vue_007.png").exists()
    assert not any("flash_001" in x for x in pris) and (but / "images/vue_007/flash_001.exr").exists()  # déjà prise à l'ordinaire : reprise
    assert "175 au plus" in capsys.readouterr().out or A.max() < 174.5
    pris.clear()
    L.principal(["Buddha", "--flashs", "12"])
    assert not pris  # une seconde fois ne télécharge rien


def test_verifier_dit_ce_qui_manque(racines):
    source, but, _ = racines
    L.preparer("Buddha", 12)
    next((but / "images").rglob("flash_0[12]*.exr")).unlink()
    with pytest.raises(AssertionError, match="photos manquent"):
        L.principal(["Buddha", "--verifier"])


def test_jamais_dans_la_racine_ordinaire(racines, monkeypatch, tmp_path):
    monkeypatch.setenv("DONNEES_LOIN", str(tmp_path / "donnees"))
    with pytest.raises(AssertionError, match="même"):
        L.principal(["Buddha", "--plan"])
