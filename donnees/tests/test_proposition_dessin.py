"""Du dessin sur les photos à la proposition, sur la boîte fabriquée."""

import json

import numpy as np
import pytest
from objet_fabrique import JEU, OBJET, fabriquer

from donnees import annotation, cellules, contours, dessiner, frontieres, geometrie, proposition_dessin as pd, regarder

LEGENDE = {
    "date": "2026-12-30", "cache": "cache", "pieces": {"rouge": 2.0, "bleu": 2.0, "cache": 0.5}, "ilots": {"rouge": 5, "bleu": 5},
    "noms": {"A": {"haut": "rouge", "bas": "bleu"}, "B": {"h": "rouge", "b": "bleu"}},
    "materiaux": [{"nom": "peinture", "description": ""}, {"nom": "plastique", "description": ""}],
    "zones": [{"nom": "dessus", "pieces": ["rouge"], "matiere": "peinture", "raison": "@P:dessus@ %"},
              {"nom": "dessous", "pieces": ["bleu"], "matiere": "plastique"},
              {"nom": "recoins", "pieces": ["cache"], "statut": "incertain", "matiere": None, "raison": "jamais vu"}],
}


@pytest.fixture
def objet(tmp_path, monkeypatch):
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path))
    monkeypatch.setattr(cellules, "FINESSE", 12_000)
    monkeypatch.setattr(frontieres, "SAUT", 10)  # un pixel fait ici plus d'un millimètre
    obj = fabriquer(tmp_path)
    surface = cellules.ouvrir(JEU, OBJET)
    base = tmp_path / JEU / "preuves" / OBJET
    base.mkdir(parents=True)

    def dessin(noms, decalage):
        """Le haut de la boîte dans chaque pose : ce qui se projette au-dessus de z = 0, à `decalage` mm près."""
        sortie = {}
        for k in range(obj.n_poses):
            cadre = surface.zone(k)
            coins = np.array([[x, y, z] for z in (decalage, 90) for x, y in ((-30, -30), (-30, 30), (30, 30), (30, -30))], float)
            v, u, _ = obj.projeter(k, coins)
            from scipy.spatial import ConvexHull

            points = np.column_stack([u - cadre[1].start, v - cadre[0].start])
            sortie[str(k)] = [{"zone": noms[1], "reste": True}, {"zone": noms[0], "points": points[ConvexHull(points).vertices].tolist()}]
        return sortie

    (base / "legende.json").write_text(json.dumps(LEGENDE), encoding="utf-8")
    (base / "dessins.json").write_text(json.dumps({"A": dessin(("haut", "bas"), 1.0), "B": dessin(("h", "b"), -1.5)}), encoding="utf-8")
    (base / "fiche.md").write_text("# Fiche\n\nAccord : @ACCORD@ %.\n", encoding="utf-8")
    return obj


def test_deux_dessins_approches_donnent_la_bonne_limite(objet):
    r = pd.generer(JEU, OBJET)
    zone = np.load(annotation.dossier(JEU, OBJET, "claude") / "zone_faces.npy")
    obj = geometrie.charger(JEU, OBJET)
    centres, normales = np.asarray(obj.maillage.triangles_center), np.asarray(obj.maillage.face_normals)
    flanc = (np.abs(normales[:, 2]) < 0.1) & (np.abs(centres[:, 2]) > 2.5) & (np.abs(centres[:, 2]) < 27)
    vraie = np.where(centres[:, 2] > 0, 1, 2)
    assert (zone[flanc] == vraie[flanc]).mean() > 0.97
    assert (zone[normales[:, 2] < -0.9] == 3).mean() > 0.9  # le dessous, que personne ne voit
    fiche = (annotation.dossier(JEU, OBJET, "claude") / "fiche.md").read_text(encoding="utf-8")
    assert "@" not in fiche and float(r["valeurs"]["ACCORD"].replace(",", ".")) > 85


def test_une_retouche_apres_le_recalage_reste(objet):
    base = pd.dossier_objet(JEU, OBJET)
    contour = [[0, 0], [400, 0], [400, 400], [0, 400]]
    (base / "legende.json").write_text(json.dumps({**LEGENDE, "retouches": [
        {"pose": 0, "contour": contour, "vers": "cache", "depuis": ["rouge"], "apres": True}]}), encoding="utf-8")
    r = pd.generer(JEU, OBJET, ecrire=False)
    ids = cellules.ouvrir(JEU, OBJET).visibles(0)[0]
    assert not (r["piece"][ids] == r["numero"]["rouge"]).any() and (r["piece"][ids] == r["numero"]["bleu"]).any()


def test_desaccord_entre_deux_poses_trouve_le_bon_endroit(objet):
    surface = cellules.ouvrir(JEU, OBJET)
    dessin = {"0": [{"zone": "a", "reste": True}], "1": [{"zone": "b", "reste": True}]}
    liste, part = dessiner.desaccords(surface, dessin, dessiner.noms_zones(dessin))
    assert part > 0.9 and liste[0][1] == (0, 1) and liste[0][2] == ("a", "b")
    assert dessiner.desaccords(surface, {"0": dessin["0"], "1": dessin["0"]}, ["a"]) == ([], 0.0)
    zone = contours.poser(surface, dessin, ["a", "b"])
    image = regarder.pose(surface, 0, ("mediane", "maximum"), (0, 0, 40, 40), 400, regarder.carte_cellules(surface, 0, zone))
    assert image.width > 800 and regarder.planche(surface, etiquettes={k: regarder.carte_cellules(surface, k, zone) for k in range(4)}).width


def test_couleur_au_lieu_du_dessin(objet):
    base = pd.dossier_objet(JEU, OBJET)
    dessins = {"A": {str(k): [{"zone": "tout", "reste": True}] for k in range(4)}}
    legende = {**LEGENDE, "pieces": {"tout": 1.0, **LEGENDE["pieces"]}, "noms": {"A": {"tout": "tout"}},
               "couleurs": [{"dans": ["tout"], "trait": "rouge_vert", "seuil": 0.0, "haut": "rouge", "bas": "bleu"}]}
    (base / "legende.json").write_text(json.dumps(legende), encoding="utf-8")
    (base / "dessins.json").write_text(json.dumps(dessins), encoding="utf-8")
    (base / "fiche.md").write_text("# Fiche\n", encoding="utf-8")
    r = pd.generer(JEU, OBJET, ecrire=False)
    s = cellules.ouvrir(JEU, OBJET)
    flanc = (np.abs(s.normale[:, 2]) < 0.1) & (np.abs(s.position[:, 2]) > 3) & (np.abs(s.position[:, 2]) < 26)
    assert (r["piece"][flanc] == np.where(s.position[flanc, 2] > 0, r["numero"]["rouge"], r["numero"]["bleu"])).mean() > 0.95


def test_vue_sans_reflets_au_centile_demande():
    images = np.arange(10, dtype=np.float32)[:, None, None, None] * np.ones((1, 2, 2, 3), np.float32)
    obj = geometrie.ObjetLibre.__new__(geometrie.ObjetLibre)
    obj.contenu = {}
    assert obj.sans_reflets(images)[0, 0, 0] == 4.5
    obj.contenu = {"centile_sans_reflets": 80}
    assert obj.sans_reflets(images)[0, 0, 0] == 7
