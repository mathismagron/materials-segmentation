"""Relief de face (E101), sur une plaque tissée dont la bonne réponse est connue. Ni image, ni étiquette, ni carte graphique."""

import argparse
import json
import math
import random
from dataclasses import replace

import numpy as np
import pytest
import torch
import trimesh

from affinite_contexte.descripteurs import N_CANAUX, descripteurs
from affinite_contexte.lecture import Rayons, Scene
from affinite_contexte.modele import N_ENTREE
from labo import face
from labo.apprendre import Traces, cadres_de, entrainer, melanger_scene, options
from labo.mesures2 import RETENUES, mesures2
from labo.multi import Cadre, ReseauCadres, aveugler, decouper, reduire_cadre, remplir, tourner_cadre
from labo.sim2.stockage import lire_lecture
from test_cadres import _quelconque


def vue(incl, pas=0.24, cote=30.0, periode=2.0, q=2, vues=8, graine=0):
    """Une plaque de `cote` mm, tissée, vue sous `incl` degrés. Même format que `labo.sim2.produire`. À gauche et à droite, deux matières."""
    c = math.cos(math.radians(incl))
    H, W = (4 * math.ceil(x / pas / q / 4) + 4 for x in (cote, cote * c))
    y, x = np.meshgrid((np.arange(H * q) - H * q / 2 + 0.5) * pas, (np.arange(W * q) - W * q / 2 + 0.5) * pas / c, indexing="ij")
    mp = (np.abs(x) < cote / 2) & (np.abs(y) < cote / 2)
    m = mp.reshape(H, q, W, q).all((1, 3))
    mp = m.repeat(q, 0).repeat(q, 1)
    a, b = 2 * math.pi * x / periode, 2 * math.pi * y / periode
    rel = np.zeros((6, *mp.shape), np.float32)
    rel[0], rel[1], rel[5] = -0.1 * np.sin(a) * np.cos(b), -0.1 * np.cos(a) * np.sin(b), 1
    rel[:2] += np.random.default_rng(graine).normal(0, 0.003, (2, *mp.shape))
    moyen = lambda v: v.reshape(H, q, W, q).mean((1, 3))[m]
    P = np.stack([moyen(x), moyen(y), 0 * moyen(x)], 1)
    k = torch.randn(N_ENTREE, len(P), generator=torch.Generator().manual_seed(graine)) * 0.1
    k[face.I_COS], k[face.I_TAILLE] = c, max(-1, min(1, math.log(pas * q / 0.5)))
    t = lambda v, d=torch.float16: torch.as_tensor(v).to(d)
    return {"x": k.half(), "relief": t(rel[:, mp]), "q": q, "masque": t(m, torch.bool), "masque_px": t(mp, torch.bool), "e": t(P[:, 0] > 0, torch.int8), "P": t(P),
            "N": t(np.tile([0, 0, 1.0], (len(P), 1))), "ref": 0, "vues": vues}


def test_la_vue_penchee_lit_le_relief_de_face():
    penchee, droite = vue(60), vue(5, graine=1)
    z = face.preparer([penchee, droite], ["0", "1"])
    bord = np.abs(penchee["P"].numpy()).max(1) < 11
    seule, aidee, vraie = face.composer(z, 0, [])[:, bord], face.composer(z, 0, [1])[:, bord], face.composer(z, 1, [0])
    vraie = vraie[:, np.abs(droite["P"].numpy()).max(1) < 11]
    ecart = lambda v: float((v[:8].median(1).values - vraie[:8].median(1).values).abs().max())
    assert ecart(seule) > 0.3 and ecart(aidee) < 0.05
    assert abs(float(aidee[9].median()) - math.cos(math.radians(5))) < 0.01 and float(aidee[10].median()) > 0.45
    assert torch.equal(face.composer(z, 1, [0]), face.composer(z, 1, []))  # la vue de face garde la sienne


def test_les_bandes_sont_en_millimetres():
    """Une trame de 2 mm a une période radiale de 1,4 mm. Un pixel deux fois plus fin ne la change pas de bande."""
    a, b = (face.bandes(vue(0, p))[0][:, :8] for p in (0.24, 0.13))
    a, b = np.median(a, 0), np.median(b, 0)
    assert a.argmax() == b.argmax() and 1.0 < 1.42 / np.sqrt(face.NIVEAUX[a.argmax()] * face.NIVEAUX[a.argmax() + 1]) < 7
    assert a[0] == 0 and b[0] > 0  # le pixel de 0,24 mm ne voit pas la bande la plus fine, et le dit
    assert np.abs(a - b)[2:].max() < 0.12


def test_la_taille_du_pixel_se_relit_quand_son_canal_est_sature():
    assert abs(face.taille_pixel(vue(0, 0.24)) - 0.24) < 0.002
    assert abs(face.taille_pixel(vue(0, 0.45, cote=60, q=4)) / 0.45 - 1) < 0.08


def test_un_point_cache_ou_retourne_ne_prete_rien():
    a, b = vue(60), vue(5)
    b["N"] = -b["N"]
    assert (face.preparer([a, b], ["0", "1"])["i0_1"] == -1).all()
    b = vue(5)
    b["P"] = b["P"] + 100
    assert (face.preparer([a, b], ["0", "1"])["i0_1"] == -1).all()


def ecrire(dossier, scenes, vues=8):
    (dossier / "rasters").mkdir(parents=True)
    for n in scenes:
        for k, incl in enumerate((55, 5, 30)):
            torch.save(vue(incl, 0.3, 24, 1.5 + n % 3, graine=n, vues=vues), dossier / "rasters" / f"{n:05d}_{k * 4}.pt")
    face.principal(argparse.Namespace(rasters=dossier / "rasters", faces=dossier / "faces", photos=False, fils=2))
    return dossier / "rasters", dossier / "faces"


def test_jamais_plus_de_photos_que_la_lecture(tmp_path):
    r, f = ecrire(tmp_path, [1], vues=1)
    d = face.charger([r / "00001_0.pt"], f)[0]
    assert float(d["face"][10].abs().max()) == 0  # une seule photo lue : aucune autre à consulter
    torch.save(torch.load(r / "00001_0.pt", weights_only=False) | {"vues": 2}, r / "00001_0.pt")
    assert float(face.charger([r / "00001_0.pt"], f)[0]["face"][10].max()) > 0.3
    assert face.verifier(r, f) == []
    (f / "00001.npz").unlink()
    assert face.verifier(r, f) == ["00001"]


def test_les_cadres_portent_le_relief(tmp_path):
    r, f = ecrire(tmp_path, [1])
    c = cadres_de(face.charger([r / "00001_0.pt"], f), "cpu")[0]
    assert c.face.shape == (face.N_FACE, *c.e.shape)
    t = tourner_cadre(c, 5, (0, 1, 2))
    assert torch.equal(t.face, c.face.flip(-1).transpose(-1, -2))
    p = reduire_cadre(c, 2)
    assert p.face.shape[1:] == p.e.shape and abs(float(p.face[9][p.r.masque > 0].mean() - c.face[9][c.r.masque > 0].mean())) < 0.03
    assert torch.equal(decouper(c, 4, 4, 8, 8).face, c.face[:, 4:12, 4:12])
    assert remplir(c, c.e.shape[0] + 4, c.e.shape[1] + 8).face.shape[1:] == (c.e.shape[0] + 4, c.e.shape[1] + 8)
    v = aveugler(c)
    assert float(v.face[9:11].abs().max()) == 0 and torch.equal(v.face[:9], c.face[:9]) and float(c.face[9].max()) > 0


def petit(**k):
    return dict(c1=16, c2=24, d=48, couches=2, tetes=2, dim_z=8, c_relief=8, globales=1) | k


def test_au_depart_le_reseau_rend_la_meme_chose(tmp_path):
    """À graine égale, seules les couches du relief de face diffèrent, et elles partent de zéro : le bras et son témoin partent du même point."""
    r, f = ecrire(tmp_path, [1])
    cs = cadres_de(face.charger([r / "00001_0.pt"], f), "cpu")
    torch.manual_seed(3)
    a = ReseauCadres(**petit()).eval()
    torch.manual_seed(3)
    b = ReseauCadres(**petit(face=face.N_FACE)).eval()
    assert all(torch.equal(v, b.state_dict()[k]) for k, v in a.state_dict().items())
    assert {k.split(".")[0] for k in b.state_dict()} - {k.split(".")[0] for k in a.state_dict()} == {"face"}
    with torch.no_grad():
        assert torch.equal(a(cs)[0], b(cs)[0])
    with pytest.raises(ValueError, match="relief de face"):
        b([Cadre(cs[0].r, cs[0].geo, cs[0].e)])
    assert "face" not in a.config and b.config["face"] == face.N_FACE


def test_les_memes_scenes_que_le_temoin(tmp_path):
    r, f = ecrire(tmp_path, range(1, 7))
    tirages = []
    for faces in (None, f):
        t = Traces([r], random.Random(41), [0.2, 0.45, 0.2, 0.15], faces=faces and [faces], graine=41, avance=3)
        tirages.append([[(tuple(c.e.shape), float(c.geo.sum())) for c in t.tirer("cpu")] for _ in range(12)])
    assert tirages[0] == tirages[1]


def test_chaque_dossier_de_scenes_a_son_relief(tmp_path):
    """Deux lots peuvent porter les mêmes numéros de scènes : chacun lit son propre relief."""
    lots = [ecrire(tmp_path / x, [1]) for x in "ab"]
    for k in range(3):  # même numéro, autre taille : le relief de l'autre lot ne peut pas convenir
        torch.save(vue(30 + k, 0.3, 36, 2.0), lots[1][0] / f"00001_{k * 4}.pt")
    (lots[1][1] / "00001.npz").unlink()
    face.principal(argparse.Namespace(rasters=lots[1][0], faces=lots[1][1], photos=False, fils=1))
    t = Traces([r for r, _ in lots], random.Random(1), [0, 0, 1, 0], faces=[f for _, f in lots], avance=2)
    for _ in range(8):
        assert all(c.face is not None for c in t.tirer("cpu"))
    with pytest.raises(AssertionError, match="autre lecture"):
        face.charger([lots[1][0] / "00001_0.pt"], lots[0][1])


def test_les_lectures_tassees(tmp_path):
    pytest.importorskip("zstandard")
    from labo.sim2.stockage import tasser

    r, f = ecrire(tmp_path, [1])
    avant = face.charger([r / "00001_0.pt"], f)[0]["face"]
    for x in r.glob("*.pt"):
        torch.save(tasser(torch.load(x, weights_only=False)), x)
    (f / "00001.npz").unlink()
    face.principal(argparse.Namespace(rasters=r, faces=f, photos=False, fils=1))
    assert torch.allclose(face.charger([r / "00001_0.pt"], f)[0]["face"], avant, atol=0.03)


def test_les_photos_reelles(tmp_path):
    """Rasters de `labo.refs` : le rang 0 est lu, les autres ne servent qu'à lui. Un fichier fait sans eux se refait, et la lecture les exige."""
    r, f = tmp_path / "refs", tmp_path / "faces"
    r.mkdir()
    torch.save(vue(55, vues=3), r / "x_d8_p00_v8__0.pt")
    a = argparse.Namespace(rasters=r, faces=f, photos=True, fils=1)
    face.principal(a)
    with pytest.raises(AssertionError, match="autres photos"):
        face.charger([r / "x_d8_p00_v8__0.pt"], f)
    for k, incl in ((1, 5), (2, 30)):
        torch.save(vue(incl, graine=k, vues=1), r / f"x_d8_p00_v8__{k}.pt")
    assert face.verifier(r, f, True) == ["x_d8_p00_v8"]
    face.principal(a)
    d = face.charger([r / "x_d8_p00_v8__0.pt"], f)[0]
    assert float(d["face"][10].max()) > 0.3 and "i1_0" not in np.load(f / "x_d8_p00_v8.npz").files


def test_les_transformations_du_lot_gardent_le_relief(tmp_path):
    r, f = ecrire(tmp_path, [1])
    c = cadres_de(face.charger([r / "00001_0.pt"], f), "cpu")[0]
    d = melanger_scene([c], random.Random(0), "cpu", torch.Generator().manual_seed(0), teinte=True, blanc=0.1)[0]
    assert d.face.shape[1:] == d.e.shape and float(d.face.sum()) == pytest.approx(float(c.face.sum()), rel=1e-5)


def test_sans_relief_de_face_rien_n_a_change():
    """Valeurs relevées sur le code d'avant le portage (commit b7704a3) : mêmes poids à graine égale, même hasard consommé, mêmes sorties."""
    torch.manual_seed(3)
    net = ReseauCadres(c1=16, c2=24, d=48, couches=3, tetes=4, dim_z=8, c_relief=8, globales=2).eval()
    assert len(net.state_dict()) == 189 and abs(sum(float(v.double().sum()) for v in net.state_dict().values()) - 915.50427) < 1e-2
    assert abs(float(torch.rand(1)) - 0.717194) < 1e-5
    for c in net.globales:
        torch.nn.init.constant_(c.e1, 0.1), torch.nn.init.constant_(c.e2, 0.1)
    with torch.no_grad():
        z = net([_quelconque(32, 32, 2, 1), _quelconque(16, 24, 2, 2)], [0, 0])[0]
    avant = [-0.075441, -0.136037, 0.169540, 0.009126, -0.052321, -0.146939, -0.009890, 0.039533, 0.060525, -0.019855]
    assert torch.allclose(z.flatten()[::1777], torch.tensor(avant), atol=1e-4)


def test_le_relief_ne_depend_que_de_sa_photo():
    """`labo.refs --seules` lit les rangs 1 et plus sans les autres photos."""
    from affinite_contexte.entrainement import creer_decor, habiller

    lot = habiller(creer_decor(5, "cpu", 48), 3, 4, photo=True)[0]
    seul = replace(lot, Ya=lot.Ya[:, :0], oka=lot.oka[:, :0], C=lot.C[:1], Lp=lot.Lp[:1], La=lot.La[:1], recu=lot.recu[:, :1])
    a, b = descripteurs(lot), descripteurs(seul)
    assert torch.allclose(a[1], b[1], atol=1e-5)
    assert torch.allclose(a[0][:, face.I_COS], b[0][:, face.I_COS], atol=1e-5) and face.I_TAILLE == N_CANAUX - 1
    assert mesures2(seul, RETENUES).shape == mesures2(lot, RETENUES).shape  # `refs` les écrit aussi pour une photo lue seule


class SceneFausse(Scene):
    """Une boule mate bosselée, rendue ici même : images et masques en mémoire, le reste de l'extraction est celui des vraies photos."""

    def masque(self, k):
        return self.vues[k][1]

    def pile(self, k, cadre):
        y0, y1, x0, x1 = cadre
        im = self.vues[k][0][:, y0:y1, x0:x1]
        return im, im.max(-1)


def boule():
    n, f, L, rayon = 200, 1400.0, 8, 22.0
    m = trimesh.creation.icosphere(subdivisions=5, radius=rayon)
    R, C = [], []
    for a in (0.0, 0.5, -0.6, 1.0):
        z = -np.array([math.sin(a) * 0.8, math.cos(a) * 0.8, 0.6])
        x = np.cross(z, [0, 0, 1.0])
        x /= np.linalg.norm(x)
        R.append(np.stack([x, np.cross(z, x), z], 1)), C.append(-450 * z)
    R, C = np.stack(R), np.stack(C)
    t = np.arange(L) * 2 * math.pi / L
    pos = np.stack([200 * np.cos(t), 200 * np.sin(t), 0 * t + 20], 1)
    axe = np.array([0, 0, 450.0]) - pos
    leds = {"pos": pos, "axe": axe / np.linalg.norm(axe, axis=1, keepdims=True), "mu": np.ones(L), "I0": np.full(L, 2.5e4)}
    s = SceneFausse(nom="boule", R=R, C=C, f=f, cx=n / 2 - 0.5, cy=n / 2 - 0.5, largeur=n, hauteur=n, leds=leds, exclues=np.zeros((4, L), bool),
                    rayons=Rayons(m.vertices.astype(np.float32), m.faces.astype(np.int32)), poses=[0, 1, 2, 3], centre=np.zeros(3), haut=np.array([0, 0, 1.0]), sol=-rayon)
    s.vues = []
    y, x = np.mgrid[:n, :n]
    for k in range(4):
        d = np.stack([(x - s.cx) / f, (y - s.cy) / f, np.ones((n, n))], -1).reshape(-1, 3) @ R[k].T
        d /= np.linalg.norm(d, axis=1, keepdims=True)
        face_, t_ = s.rayons.premier(np.broadcast_to(C[k], d.shape), d)
        vu = face_ >= 0
        P = C[k] + d[vu] * t_[vu, None]
        N = P / np.linalg.norm(P, axis=1, keepdims=True) + 0.08 * np.sin(P[:, [1, 2, 0]] * 4)
        N /= np.linalg.norm(N, axis=1, keepdims=True)
        l = (C[k] + pos @ R[k].T)[None] - P[:, None]
        r = np.linalg.norm(l, axis=2)
        im = np.zeros((L, n * n, 3), np.float32)
        im[:, vu] = (0.5 * 2.5e4 / math.pi * np.maximum((l * N[:, None]).sum(2) / r, 0) / r**2).T[..., None]
        s.vues.append((im.reshape(L, n, n, 3), vu.reshape(n, n)))
    return s


def test_une_photo_lue_seule_donne_le_meme_relief():
    """`labo.refs --seules`, par la vraie extraction : assez pour `labo.face`, et tous les canaux d'une vue seule existent."""
    pytest.importorskip("embreex")
    from labo.refs import cadre

    s = boule()
    tout, seule = cadre(s, 1, [1, 0, 2, 3], "cpu"), cadre(s, 1, [1], "cpu")
    assert (tout["vues"], seule["vues"]) == (4, 1) and len(tout["P"]) > 3000
    for c in ("relief", "masque", "masque_px", "P", "N"):
        assert torch.equal(tout[c], seule[c]), c
    (a, p), (b, q) = face.bandes(tout), face.bandes(seule)
    assert np.array_equal(a, b) and p == q and a[:, 2:5].max() > 0.3  # les bosses de 1,6 mm se voient
    assert not torch.equal(tout["x"], seule["x"])  # les autres photos comptent bien ailleurs


def test_un_entrainement_court_va_au_bout(tmp_path):
    r, f = ecrire(tmp_path, range(1, 5))
    torch.manual_seed(0)
    n = ReseauCadres(**petit())
    torch.save({"config": n.config, "ema": n.state_dict()}, tmp_path / "depart.pt")
    a = options().parse_args([str(tmp_path / "bras"), "--depart", str(tmp_path / "depart.pt"), "--globales", "1", "--pas_total", "3", "--lot", "3", "--traces", str(r), "--part_trace", "1", "--faces", str(f),
                              "--plan", "0.2,0.45,0.2,0.15", "--p_liee", "0", "--p_aveugle", "0.3", "--teinte", "--blanc", "0.12", "--sobre", "--chauffe", "1"])
    entrainer(a)
    lignes = [json.loads(x) for x in (tmp_path / "bras/journal.jsonl").read_text().splitlines()]
    assert lignes[-1].get("fin") and not any("rate" in x for x in lignes)
    from labo.gpu import charger

    res = charger(tmp_path / "bras/dernier.pt", "cpu")
    assert res.config["face"] == face.N_FACE and float(res.face[2].weight.detach().abs().max()) > 0  # la couche neuve apprend, et se relit
