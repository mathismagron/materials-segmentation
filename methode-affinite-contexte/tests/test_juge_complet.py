"""La commande qui lit et note toutes les versions : lots, ordre des lectures, reprise, note sur les pixels, tableau. Sans carte ni données, `chaine.sh` tourne avec un faux python."""

import json
import sys
from pathlib import Path

import numpy as np
import pytest
import torch
from PIL import Image

from labo.reel import juge_complet as J

ICI = Path(__file__).resolve().parent
T13, P9ZQ = "labo/reel/chaine_t13.env", "labo/reel/chaine_p9zq.env"


def test_chaque_objet_est_dans_un_seul_lot_et_aucun_ferme():
    from labo.visuel import BANC, DEV2, DEV3, PERMIS

    ordinaires = [c.objet for l in J.LOTS.values() for c in l.cas if not c.part and c.objet != "c*"]
    assert len(ordinaires) == len(set(ordinaires))
    assert set(ordinaires) == {*(o for o in PERMIS if not o.startswith("c")), *BANC, *DEV3, "obj_13_mushroom", "obj_05_hedgehog", "obj_04_dolphin", *J.PREUVES} and set(J.DEV2) == set(DEV2)
    assert "straw_hat" not in ordinaires and all(l.genre in ("photo", "synthese") for l in J.LOTS.values())
    with pytest.raises(SystemExit):
        J.principal(["tableau", "--version", T13, "--lots", "chaussures"])


def objet(racine, jeu, nom, poses=2, photos=True):
    d = racine / jeu / nom
    (d / "images").mkdir(parents=True)
    P = [{"images": [f"images/{k}_{j}.exr" for j in range(3)], "masque": f"{k}.png"} for k in range(poses)]
    for x in (x for p in P for x in p["images"] if photos):
        (d / x).write_text("x")
    (d / "objet.json").write_text(json.dumps({"poses": P}))
    return d


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """Une fausse machine : son dossier personnel, ses données, son faux python."""
    for k in ("A_PART", "GARDER", "ENVERS", "JETONS", "LAMPES_ANGLE", "LAMPES_MIN", "NOMMER", "CARTE", "FILS", "PREUVES_OUVERTES", "DONNEES_LOIN", "CASSER"):
        monkeypatch.delenv(k, raising=False)
    faux = tmp_path / "python"
    faux.write_text(f'#!/bin/bash\nl=("$@"); for ((i = 0; i < $#; i++)); do [ "${{l[$i]}}" != --lot ] || [ "${{l[$((i + 1))]}}" = tout ] || echo "${{l[$((i + 1))]}}" > "$S/lot"; done\n'
                    f'x=$(cat "$S/lot"); OBJET=${{x##*:}} POSES=$(echo "$x" | cut -d: -f3) exec "{sys.executable}" -S -E "{ICI / "faux_python.py"}" "$@"\n')
    faux.chmod(0o755)
    (tmp_path / "s").mkdir()
    for k, v in {"HOME": tmp_path, "S": tmp_path / "s", "W": tmp_path / "w", "M": tmp_path, "P": faux, "NOTE": tmp_path / "note", "MATERIALS_SEG_DATA": tmp_path / "donnees"}.items():
        monkeypatch.setenv(k, str(v))
    return tmp_path


def commandes(machine):
    f = machine / "note"
    L = [json.loads(x)["args"] for x in f.read_text().splitlines()] if f.exists() else []
    f.unlink(missing_ok=True)
    return [a[a.index("-m") + 1] for a in L]


def test_les_deux_appareils_du_juge_ne_se_melangent_pas_et_les_scellees_restent_dehors(machine, capsys):
    for x in "ab":
        for nom in ("c01", "c12", "c13", "c20"):
            objet(machine / "donnees", f"juge230{x}", nom + x)
    J.principal(["lire", "--version", T13, "--lots", "chaussures_juge_a,chaussures_juge_b"])
    for x in "ab":
        assert all((machine / f"s/finale_brut/{nom}{x}/t13/carte.txt").exists() for nom in ("c01", "c12"))
    assert not list((machine / "s").rglob("*c13*")) and not list((machine / "s").rglob("*c20*"))
    commandes(machine), capsys.readouterr()
    J.principal(["lire", "--version", T13, "--lots", "chaussures_juge_a,chaussures_juge_b"])
    assert commandes(machine) == [] and capsys.readouterr().out.count("déjà lue") == 4


def test_les_pieces_d_une_version_sont_gardees_pour_celle_qui_les_lit(machine):
    objet(machine / "donnees", "juge230a", "c01a")
    d1 = machine / "d1.env"
    d1.write_text('NOM=d1; ESSAI=D1; POIDS="D1:1"; PIECES_DE=p9zq; RESEAUX=D1; BORDS="D1:1"\n')
    pt = machine / "s/finale/c01a/p9zq/c01a.pt"
    J.principal(["lire", "--version", P9ZQ, "--lots", "chaussures_juge_a"])
    assert not pt.exists() and "labo.pieces3d" in commandes(machine)
    J.principal(["lire", "--version", P9ZQ, "--version", str(d1), "--lots", "chaussures_juge_a", "--ensemble", "2"])
    L = commandes(machine)
    assert pt.exists() and L.index("labo.gpu") > L.index("labo.pieces3d")  # la chaîne repasse d'abord, car ses pièces avaient été effacées
    assert (machine / "s/finale/c01a/d1/carte.txt").exists()


def test_un_echec_n_arrete_pas_les_autres_et_se_dit(machine, capsys, monkeypatch):
    objet(machine / "donnees", "juge230a", "c01a"), objet(machine / "donnees", "juge230a", "c02a", photos=False)
    monkeypatch.setenv("CASSER", "labo.reel.pile")
    with pytest.raises(SystemExit):
        J.principal(["lire", "--version", T13, "--version", P9ZQ, "--lots", "chaussures_juge_a,chaussures_juge_b,appareils_photo,appareils_loin"])
    s = capsys.readouterr().out
    assert "chaussures_juge_a/c02a, 6 photos manquent" in s and "aucune chaussure c01 à c12" in s and "ECHEC c01a reunir" in s and "panne voulue" in s
    assert 'appareils_photo/obj_18_fabric_hat, objet de preuve, fermé' in s and "donnees_loin/bonn2011/buddha" in s
    assert (machine / "s/finale/c01a/p9zq/carte.txt").exists()  # l'autre version a tourné


def test_sec_ne_lance_rien(machine, capsys):
    objet(machine / "donnees", "juge230a", "c01a")
    J.principal(["lire", "--version", T13, "--lots", "chaussures_juge_a", "--sec"])
    assert "ENVERS=0 bash" in capsys.readouterr().out and commandes(machine) == []


H, W = 40, 60


def carte(machine, nom, groupes, version="t13", poses=2):
    """Une carte finie, posée là où `chaine.sh` la mettrait. `groupes` [H, W] : groupe de chaque pixel, à partir de 0."""
    T = machine / f"s/finale_brut/{nom}"
    d = machine / f"s/cartes/{version}_{nom}_f/t13@-0.25/{nom}/3d"
    for x in (T / "brut", T / version, d):
        x.mkdir(parents=True, exist_ok=True)
    (T / f"{version}/carte.txt").write_text(f"{d}\n")
    y, x = np.mgrid[:H, :W]
    c = np.arange(H * W)
    for k in range(poses):
        np.savez(d / f"{nom}_d8_p{k:02d}_v8.npz", e=groupes.ravel().astype(np.uint8), forme=[H, W, 1], origine=[0, 0], cellules=c)
        torch.save({"P": torch.tensor(np.stack([x.ravel(), y.ravel(), 0 * c], 1) * 0.25), "place": {"cellules": c, "forme": [H, W, 1], "origine": [0, 0]}}, T / f"brut/{nom}_d8_p{k:02d}_v8__0.pt")
    np.savez(d / f"{nom}_surface.npz", matiere=np.zeros(3, np.uint8))
    (d.parent / "note.txt").write_text("0.123 4")  # une note d'un autre calcul : jamais lue
    return d


def verite(machine, nom, m, jeu="juge230a", poses=2):
    for k in range(poses):
        d = machine / "donnees" / jeu / nom / f"verite/d8/pose_{k:02d}"
        d.mkdir(parents=True, exist_ok=True)
        Image.fromarray(m.astype(np.uint8)).save(d / "materiau.png")


def test_la_note_vient_des_pixels_et_jamais_d_un_autre_calcul(machine, capsys):
    m = np.ones((H, W), int)
    m[:, 30:] = 2
    m[:5] = 255  # incertain : hors de la note
    for x, vrai in (("a", m), ("b", np.where(m == 255, 255, 1))):  # la seconde n'a qu'une matière, coupée en deux par la carte
        objet(machine / "donnees", f"juge230{x}", f"c01{x}")
        verite(machine, f"c01{x}", vrai, f"juge230{x}")
        carte(machine, f"c01{x}", m % 2)
    J.principal(["noter", "tableau", "--version", T13, "--lots", "chaussures_juge_a,chaussures_juge_b", "--fils", "1"])
    N = json.loads((machine / "s/juge/t13.json").read_text())
    a, b = (N["objets"][f"chaussures_juge_{x}/c01{x}"] for x in "ab")
    assert a["ari"] == 1 and (a["pures"], a["matieres"], a["pixels"], a["vues"]) == (2, 2, 2 * 35 * 60, 2) and a["f"][0] == 1
    assert b["ari"] == 0.5 and b["matieres"] == 1 and b["f"] is None and a["verite"] != b["verite"]
    assert N["env"] == "chaine_t13.env"
    t = (machine / "s/juge/tableau.md").read_text()
    assert "## Synthèse" in t and "## Vraies photos" not in t and "| t13 | 2 | 0,750 | 0,500 `c01b` | 2 sur 3 |" in t
    capsys.readouterr()
    J.principal(["noter", "--version", T13, "--lots", "chaussures_juge_a,chaussures_juge_b"])
    assert "0 cartes à noter" in capsys.readouterr().out  # une carte déjà notée ne se relit pas


def test_une_verite_absente_ne_cache_pas_les_autres_notes(machine, capsys):
    m = np.ones((H, W), int)
    m[:, 30:] = 2
    for nom in ("c01a", "c02a"):
        objet(machine / "donnees", "juge230a", nom)
        carte(machine, nom, m - 1)
    verite(machine, "c02a", m)
    with pytest.raises(SystemExit):
        J.principal(["noter", "--version", T13, "--lots", "chaussures_juge_a", "--fils", "1"])
    assert "FileNotFoundError" in capsys.readouterr().out
    assert list(json.loads((machine / "s/juge/t13.json").read_text())["objets"]) == ["chaussures_juge_a/c02a"]


def note(ari, pures=1, matieres=2, f=0.5, verite="aa"):
    return {"ari": ari, "pures": pures, "matieres": matieres, "f": [f, f] if f else None, "verite": verite}


def test_le_tableau_compare_les_memes_objets_et_montre_la_pire_note():
    N = {"t13": {"chaussures_photo/sneakers": note(0.5), "autres_photo/plate": note(0.9, 1, 1, None), "autres_photo/moka_pot": note(0.7, f=0.9), "autres_synthese/Moulage": note(0.4)},
         "p9zq": {"chaussures_photo/sneakers": note(0.8, verite="bb"), "autres_photo/plate": note(1.0, 1, 1, None)}, "neuve": {}}
    t = J.tableau(N)
    photos, synthese = t.split("## Vraies photos")[1].split("## Synthèse")
    assert "| t13 | 2 (sur 3 notés) | 0,700 | 0,500 `sneakers` | 2 sur 3 | 0,500 | 0,500 `sneakers` |" in photos  # moka_pot, noté pour une seule version, ne compte pas dans la moyenne
    assert "| p9zq | 2 | 0,900 | 0,800 `sneakers` |" in photos and "| neuve | pas noté |" in photos
    assert "vérités différentes" in photos and "zone de réglage" in photos and "Moulage" in synthese and "Moulage" not in photos
    assert "`moka_pot` | 0,700, 1 sur 2, F 0,900 |  |  |" in photos


def test_un_objet_relu_sous_d_autres_flashs_se_dit_avec_son_lot():
    t = J.tableau({"t13": {"autres_photo/minotaur": note(0.9), "appareils_loin/minotaur": note(0.2)}})
    assert "| t13 | 2 | 0,550 | 0,200 `appareils_loin/minotaur` |" in t and "| t13 | 1 | 0,200 | 0,200 `minotaur` |" in t


def test_les_flashs_lointains_se_lisent_a_part(machine):
    """Même nom d'objet, autres photos : rien de la lecture ordinaire ne se reprend, et la racine des données change."""
    for racine in ("donnees", "donnees_loin"):
        for o in ("minotaur", "buddha"):
            objet(machine / racine, "bonn2011", o)
    J.principal(["lire", "--version", T13, "--lots", "autres_photo,appareils_loin", "--objets", "minotaur"])
    assert (machine / "s/finale_brut/minotaur/t13/carte.txt").exists() and (machine / "s/finale_loin_brut/minotaur/t13_loin/carte.txt").exists()
    assert commandes(machine).count("labo.refs") == 2
