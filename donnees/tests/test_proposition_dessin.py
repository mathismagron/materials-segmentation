"""Du dessin sur les photos à la proposition, sur la boîte fabriquée."""

import json

import numpy as np
import pytest
from objet_fabrique import JEU, OBJET, fabriquer

from donnees import annotation, bandes, cellules, contours, dessiner, frontieres, geometrie, proposition_dessin as pd, regarder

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


def test_une_bande_fine_se_trace_par_la_couleur_et_par_les_dessins(objet, monkeypatch):
    surface = cellules.ouvrir(JEU, OBJET)
    z = surface.position[:, 2]
    flanc = np.abs(surface.normale[:, 2]) < 0.1
    vraie = flanc & (np.abs(z - 10) < 2)
    hasard = np.random.default_rng(0)
    valeur = vraie + hasard.normal(0, 0.5, len(surface)).astype(np.float32)  # une cellule seule se trompe une fois sur six
    monkeypatch.setattr(bandes, "RAYON", 8.0)
    oui = bandes.tracer(surface, valeur, 0.5, flanc, surface.position, surface.normale, pres=5)
    seule = ((valeur > 0.5) == vraie)[flanc & (np.abs(z - 10) < 8)].mean()
    lisse = (bandes.moyenner(surface, valeur, surface.position[flanc], surface.normale[flanc], long=5, travers=0.7, rayon=9) > 0.5) == vraie[flanc]
    assert lisse[np.abs(z[flanc] - 10) < 8].mean() > seule + 0.08 and oui[vraie].mean() > 0.8

    v, u, _ = objet.projeter(0, np.array([[30 * np.cos(0.4) * 1.2, 30 * np.sin(0.4) * 1.2, h] for h in (12.0, 20.0)]))
    v, u = v - surface.zone(0)[0].start, u - surface.zone(0)[1].start
    fond = {"zone": "fond", "reste": True}
    traits = [{"zone": f"trait_{i}", "ligne": [[u[i] - 15, v[i]], [u[i] + 15, v[i]]], "largeur": 3} for i in (0, 1)]
    part = bandes.part_dessinee(surface, [{"0": [fond, *traits]}, {"0": [fond, traits[0]]}], "trait")
    carte = regarder.carte_cellules(surface, 0, np.nan_to_num(part))
    assert carte[round(v[0]), round(u[0])] == 1 and abs(carte[round(v[1]), round(u[1])] - 0.5) < 0.01


def test_les_bandes_fines_se_posent_sur_la_proposition(objet):
    base = pd.dossier_objet(JEU, OBJET)
    surface = cellules.ouvrir(JEU, OBJET)
    v, u, _ = objet.projeter(0, np.array([[30 * np.cos(0.4) * 1.2, 30 * np.sin(0.4) * 1.2, 15.0]]))
    v, u = v[0] - surface.zone(0)[0].start, u[0] - surface.zone(0)[1].start
    trait = [{"zone": "fond", "reste": True}, {"zone": "trait_1", "ligne": [[u - 15, v], [u + 15, v]], "largeur": 5}]
    legende = {**LEGENDE, "pieces": {**LEGENDE["pieces"], "trait": 0.2},
               "zones": [*LEGENDE["zones"], {"nom": "traits", "pieces": ["trait"], "matiere": "plastique"}],
               "bandes_fines": [{"dans": ["rouge"], "auteurs": ["S1"], "prefixe": "trait", "seuil": 0.5, "vers": "trait"}]}
    dessins = json.loads((base / "dessins.json").read_text(encoding="utf-8"))
    (base / "legende.json").write_text(json.dumps(legende), encoding="utf-8")
    (base / "dessins.json").write_text(json.dumps({**dessins, "S1": {"0": trait}}), encoding="utf-8")
    r = pd.generer(JEU, OBJET)
    carte = regarder.carte_cellules(surface, 0, r["piece"])
    assert carte[round(v), round(u)] == r["numero"]["trait"] and carte[round(v) - 6, round(u)] == r["numero"]["rouge"]
    faces = np.load(annotation.dossier(JEU, OBJET, "claude") / "zone_faces.npy")
    assert 0.002 < (faces == 4).mean() < 0.05


def test_un_point_de_deux_couleurs_selon_la_photo_est_conteste(objet, monkeypatch):
    surface = cellules.ouvrir(JEU, OBJET)
    numero = {"rouge": 1, "bleu": 2, "doute": 3}
    piece = np.where(surface.position[:, 2] > 0, 1, 2)
    regle = {"haut": "rouge", "bas": ["bleu"], "trait": "rouge_vert", "seuil": 0.0, "part": 0.25, "pres": 8, "vers": "doute"}
    vues = np.zeros(len(surface), bool)
    for k in range(4):
        vues[surface.visibles(k)[0]] = True
    flanc = vues & (np.abs(surface.normale[:, 2]) < 0.1) & (np.abs(surface.position[:, 2]) > 2)
    assert pd.contester(surface, piece, numero, regle)[flanc].mean() < 0.02
    piece = np.where(surface.position[:, 2] > 6, 1, 2)  # du rouge rangé en bleu, entre 0 et 6 mm
    faux = flanc & (surface.position[:, 2] > 2) & (surface.position[:, 2] < 5)
    assert pd.contester(surface, piece, numero, regle)[faux].mean() > 0.9


def test_une_retouche_vue_de_biais_n_a_pas_de_trous(objet, monkeypatch):
    surface = cellules.ouvrir(JEU, OBJET)
    ids, v, u = surface.visibles(0)
    monkeypatch.setattr(surface, "visibles", lambda k: (ids[::2], v[::2], u[::2]))
    retouche = {"pose": 0, "contour": [[0, 0], [400, 0], [400, 400], [0, 400]], "vers": "b", "depuis": ["a"]}
    numero, piece = {"a": 1, "b": 2}, np.ones(len(surface), np.uint8)
    trouee = pd.appliquer(surface, piece, [retouche], numero)[0]
    pleine = pd.appliquer(surface, piece, [{**retouche, "boucher": 6 * surface.taille}], numero)[0]
    assert (trouee[ids] == 2).mean() < 0.55 and (pleine[ids] == 2).mean() > 0.95
    assert (pleine == 2).sum() < 1.6 * len(ids)
