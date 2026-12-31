"""`labo/reel/chaine.sh` avec un faux python : la suite exacte des commandes de chaque version, sans carte ni données."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ICI = Path(__file__).resolve().parent
METHODE = ICI.parent
ATTENDUES = json.loads((ICI / "commandes_chaine.json").read_text(encoding="utf-8"))  # écrites par `chaine.sh` tel qu'il était le 2026-12-31 à 16:00 UTC, avant les versions à un seul avis


def lancer(dossier, version, script=METHODE / "labo/reel/chaine.sh", objet="moka_pot", **plus):
    """(code, sortie, commandes) d'une lecture. Les dossiers de travail et des poids s'écrivent `$S` et `$W` dans les commandes rendues."""
    dossier.mkdir(exist_ok=True)
    faux, note = dossier / "python", dossier / f"note_{len(list(dossier.glob('note_*')))}"
    faux.write_text(f'#!/bin/bash\nexec "{sys.executable}" -S -E "{ICI / "faux_python.py"}" "$@"\n'), faux.chmod(0o755)
    propre = {k: v for k, v in os.environ.items() if k not in ("A_PART", "GARDER", "ENVERS", "JETONS", "LAMPES_ANGLE", "LAMPES_MIN", "NOMMER", "FILS", "CARTE")}
    env = propre | {"S": str(dossier / "s"), "W": str(dossier / "w"), "P": str(faux), "NOTE": str(note), "OBJET": objet, "POSES": "0,3"} | plus
    r = subprocess.run(["bash", str(script), objet, str(version), f"martine:d8:0,3:{objet}"], cwd=METHODE, env=env, capture_output=True, text=True)
    L = [json.loads(x) for x in note.read_text().splitlines()] if note.exists() else []
    for x in L:
        x["args"] = [a.replace(str(dossier / "s"), "$S").replace(str(dossier / "w"), "$W") for a in x["args"]]
    note.touch()
    return r.returncode, r.stdout + r.stderr, L


modules = lambda L: [x["args"][x["args"].index("-m") + 1] for x in L]


@pytest.mark.parametrize("nom", sorted(ATTENDUES))
def test_les_versions_figees_gardent_leurs_commandes(tmp_path, nom):
    code, sortie, L = lancer(tmp_path, METHODE / "labo/reel" / nom)
    assert code == 0, sortie
    assert [x["args"] for x in L] == ATTENDUES[nom]
    assert not any(x["env"] for x in L)


def test_t13_seul_suit_la_recette_connue(tmp_path):
    code, sortie, L = lancer(tmp_path, "labo/reel/chaine_t13.env")
    assert code == 0, sortie
    T, C = "$S/finale_brut/moka_pot", "$S/cartes"
    assert [x["args"] for x in L] == [
        ["-m", "labo.refs", f"{T}/brut", "--rangs", "0", "--dev", "cuda", "--lot", "martine:d8:0,3:moka_pot"],
        ["-m", "labo.lampes", "reel", f"{T}/brut", f"{T}/photos", "--lot", "martine:d8:0,3:moka_pot"],
        ["-m", "labo.gpu", f"{T}/lectures/t13", "--vues_de", f"{T}/refs", "--lot", "tout", "--garder", "--poids", "$W/reseaux/t13.pt", "--lecture", "e045", "--fils", "4", "--decalages", "0.0,0.5,1.0,1.5"],
        ["-m", "labo.exporter_z", f"{T}/refs", f"{T}/z/t13", "--poids", "$W/reseaux/t13.pt", "--sauf", "aucun"],
        ["-W", "ignore", "-m", "labo.reel.pile", f"{T}/t13/reglages.json", f"{C}/t13_moka_pot", "--essais", "t13", "--decalages=-0.25", "--tirages", "5", "--objets", "moka_pot", "--lectures", f"{T}/lectures", "--refs", f"{T}/refs", "--sans_note"],
        ["-W", "ignore", "-m", "labo.reel.frontieres", "reprendre", "t13_moka_pot:t13@-0.25", "t13_moka_pot_b", "--avis", f"{T}/z/t13:1.0", "--objets", "moka_pot", "--photos", f"{T}/photos", "--sans_note", "--fils", "1"],
        ["-W", "ignore", "-m", "labo.reflets", "t13_moka_pot_b:t13@-0.25", "t13_moka_pot_f", "--objets", "moka_pot", "--rasters", f"{T}/refs", "--sans_note"],
    ]
    X = tmp_path / "s/finale_brut/moka_pot/t13"
    assert json.loads((X / "reglages.json").read_text()) == {"t13": {"poids": {"t13": 1}, "zero": 0}}
    assert (X / "carte.txt").read_text().strip() == str(tmp_path / "s/cartes/t13_moka_pot_f/t13@-0.25/moka_pot/3d")


def test_t13_apres_p9zq_reprend_ses_mesures_brutes(tmp_path):
    """Les mesures et les photos ne se refont pas, les lectures oui : p9zq lit des mesures sans l'envers des parois."""
    assert lancer(tmp_path, "labo/reel/chaine_p9zq.env")[0] == 0
    code, sortie, L = lancer(tmp_path, "labo/reel/chaine_t13.env")
    assert code == 0, sortie
    assert modules(L) == ["labo.gpu", "labo.exporter_z", "labo.reel.pile", "labo.reel.frontieres", "labo.reflets"]
    assert not (tmp_path / "s/finale/moka_pot/refs").is_symlink()  # les mesures nettoyées de p9zq restent


UN = 'NOM=d1; ESSAI=D1; POIDS="D1:1"; PIECES_DE={de}; RESEAUX=D1; BORDS="D1:1"\n'


def test_un_seul_avis_sur_les_pieces_d_une_autre_version(tmp_path):
    env = tmp_path / "d1.env"
    env.write_text(UN.format(de="p9zq"))
    code, sortie, L = lancer(tmp_path, env)
    assert code == 1 and "GARDER=pieces" in sortie and not L  # rien ne se lit avant de savoir que les pièces manquent
    assert lancer(tmp_path, "labo/reel/chaine_p9zq.env", GARDER="pieces")[0] == 0
    assert not (tmp_path / "s/finale/moka_pot/z").exists() and (tmp_path / "s/finale/moka_pot/p9zq/moka_pot.pt").exists()
    code, sortie, L = lancer(tmp_path, env)
    assert code == 0, sortie
    assert modules(L) == ["labo.gpu", "labo.exporter_z", "labo.reunir", "labo.reel.frontieres"]
    r = L[2]["args"]
    assert r[4:7] == ["faire", "$S/finale/moka_pot/p9zq", "$S/finale/moka_pot/d1/reglages.json"] and "--trame" not in r and "--pic" not in r
    assert r[r.index("--decoupe") + 1] == "$S/finale/moka_pot/p9zq/sortie"
    assert (tmp_path / "s/finale/moka_pot/p9zq/moka_pot.pt").exists()  # les pièces des autres ne s'effacent pas


def test_un_reseau_a_jetons_lit_ses_mesures_a_part_et_les_pieces_ordinaires(tmp_path):
    env = tmp_path / "d1.env"
    env.write_text("JETONS=60; " + UN.format(de="p9zq"))
    assert lancer(tmp_path, "labo/reel/chaine_p9zq.env", GARDER="pieces")[0] == 0
    code, sortie, L = lancer(tmp_path, env)
    assert code == 0, sortie
    assert modules(L)[:4] == ["labo.refs", "labo.lampes", "labo.envers", "labo.envers"] and all(x["env"] == {"JETONS": "60"} for x in L)
    assert L[0]["args"][2] == "$S/finale_j60/moka_pot/brut" and "$S/finale/moka_pot/p9zq" in L[-2]["args"]


def test_une_tete_seule_avec_la_trame_et_le_pic_de_la_version_d_avant(tmp_path):
    env = tmp_path / "h1.env"
    env.write_text('NOM=h1; ESSAI="h~"; POIDS="h~:1"; NIVEAU=-2; PIECES_DE=p9zq; TRAME=trame:1; PIC=1; LUES="H1:fines/H1.pt"; TETES="h=H1"; BORDS="H1:1"\n')
    assert lancer(tmp_path, "labo/reel/chaine_p9zq.env", GARDER="pieces")[0] == 0
    code, sortie, L = lancer(tmp_path, env)
    assert code == 0, sortie
    assert modules(L) == ["labo.tete_fine", "labo.pic", "labo.reunir", "labo.reel.frontieres"]  # la trame des mêmes pièces ne se relit pas
    r = L[2]["args"]
    assert r[r.index("--trame") + 1] == "$S/finale/moka_pot/p9zq/trame:1" and r[r.index("--tetes") + 1] == "h=$S/finale/moka_pot/avis/H1"
    assert "h1_moka_pot_b/h~_trame1_pic@-2/moka_pot/3d" in sortie


def test_la_regle_d_angle_ecrit_a_part(tmp_path):
    assert lancer(tmp_path, "labo/reel/chaine_p9zq.env")[0] == 0
    code, sortie, L = lancer(tmp_path, "labo/reel/chaine_p9zq_l60.env")
    assert code == 0, sortie
    assert all(x["env"] == {"LAMPES_ANGLE": "60", "LAMPES_MIN": "12"} for x in L)
    assert [[a.replace("finale_l60m12", "finale").replace("p9zq_l60m12", "p9zq") for a in x["args"]] for x in L] == ATTENDUES["chaine_p9zq.env"]  # tout se refait, rien d'autre ne change
    assert "p9zq_l60m12_moka_pot_b/" in sortie
    env = tmp_path / "d1.env"  # les pièces d'une version avec règle se nomment en entier
    env.write_text(UN.format(de="p9zq_l60m12"))
    assert "finale_l60m12/moka_pot/p9zq_l60m12" in lancer(tmp_path, env)[1]


def test_a_part_ne_melange_pas_deux_jeux_de_photos(tmp_path):
    code, sortie, L = lancer(tmp_path, "labo/reel/chaine_p9zq.env", A_PART="loin")
    assert code == 0 and L[0]["args"][2] == "$S/finale_loin/moka_pot/brut" and "p9zq_loin_moka_pot_b/" in sortie


@pytest.mark.parametrize("contenu, mot", [('NOM=x; ESSAI=D1; POIDS="D1:1"; RESEAUX=D1\n', "PIECES_DE ou VOTE"), ('NOM=x; ESSAI=t13; VOTE=5; RESEAUX=t13\n', "REGLAGES ou POIDS")])
def test_une_version_incomplete_dit_ce_qui_manque(tmp_path, contenu, mot):
    env = tmp_path / "x.env"
    env.write_text(contenu)
    code, sortie, L = lancer(tmp_path, env)
    assert code and mot in sortie and not L


def test_une_etape_en_panne_arrete_tout_et_ne_laisse_pas_de_carte(tmp_path):
    assert lancer(tmp_path, "labo/reel/chaine_t13.env")[0] == 0
    code, sortie, L = lancer(tmp_path, "labo/reel/chaine_t13.env", CASSER="labo.reel.frontieres")
    assert code == 1 and "ECHEC moka_pot bords" in sortie and "panne voulue" in sortie
    assert not (tmp_path / "s/finale_brut/moka_pot/t13/carte.txt").exists()
