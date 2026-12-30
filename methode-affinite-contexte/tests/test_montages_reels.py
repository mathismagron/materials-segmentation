"""Montages en vraies photos, sans réseau : paires sûres, lecture d'un bout d'archive, base sans reflet, recoloration, morceaux tenus dans la zone sûre, fichiers relus par la tête fine."""

import io
import json
import math
import tarfile

import cv2
import numpy as np
import pytest

from labo import montages_reels as mr
from labo.lampes import lister


def lampes(k=9):
    az, z = 2 * math.pi * np.arange(k) / k, np.where(np.arange(k) % 2, 0.9, 0.6)
    return np.stack([np.sqrt(1 - z**2) * np.cos(az), np.sqrt(1 - z**2) * np.sin(az), z], 1)


def vue(chemin, objet, albedo, reflet=0.0, bosses=0.0, cote=520, mm=0.2):
    """Un objet inventé vu de face : un disque plat, avec des bosses, éclairé par neuf lampes."""
    h = np.random.default_rng(len(objet))
    pente = [bosses * mr.flou(h.standard_normal((cote, cote)).astype(np.float32), 4) * 8 for _ in range(2)]
    N = mr.unite(np.stack([*pente, np.ones((cote, cote))], -1))
    L = np.broadcast_to(lampes()[:, None, None], (9, cote, cote, 3)).astype(np.float32)
    cos = np.clip((L * N).sum(-1), 0, None)[..., None]
    r = np.float32(albedo) * cos + reflet * np.clip((mr.unite(L + [0, 0, 1]) * N).sum(-1), 0, None)[..., None] ** 200
    y, x = np.mgrid[:cote, :cote] - cote / 2
    chemin.parent.mkdir(parents=True, exist_ok=True)
    return mr.ecrire_vue(chemin, objet, r.astype(np.float32), L, list(range(10, 19)), mm, np.hypot(x, y) < 0.48 * cote)


@pytest.fixture(scope="module")
def dossier(tmp_path_factory):
    d = tmp_path_factory.mktemp("reel")
    for v in ("A1", "B3"):
        assert vue(d / "openillum" / f"obj_02_sculpture__{v}.npz", "obj_02_sculpture", [0.06, 0.06, 0.07], 0.3, 0.05) > 0
        assert vue(d / "openillum" / f"obj_10_pumpkin3__{v}.npz", "obj_10_pumpkin3", [0.8, 0.7, 0.6], 0.0, 0.1) > 0
    return d


def test_objets_interdits_et_listes_disjointes():
    assert not mr.INTERDITS & set(mr.OBJETS) and not set(mr.ECARTES) & set(mr.OBJETS)
    for o in ("obj_13_mushroom", "straw_hat", "sneakers", "rock"):
        with pytest.raises(ValueError):
            mr.permis([o])


def test_paires_sures():
    assert mr.douteux("obj_02_sculpture", "obj_06_chicken") and mr.douteux("petanque_ball", "bowl")  # deux matières voisines
    assert mr.douteux("obj_10_pumpkin3", "vase")  # deux jeux : ni la même caméra ni les mêmes lampes
    assert not mr.douteux("obj_10_pumpkin3", "obj_14_basketball") and not mr.douteux("vase", "bowl")
    noms, rng = [o for o in mr.OBJETS if mr.OBJETS[o].jeu == "openillum"], np.random.default_rng(0)
    vus = set()
    for _ in range(200):
        pris = mr.choisir_objets(rng, noms, 5)
        assert len(pris) >= 2 and not any(mr.douteux(a, b) for a in pris for b in pris if a != b)
        vus |= set(pris)
    assert vus == set(noms)


def test_fichiers_entiers_d_un_bout_d_archive():
    h, t = np.random.default_rng(0), io.BytesIO()
    contenus = {f"o/mvps/d4/images/pose_{p:02d}/lighting_{j:02d}.exr": h.bytes(int(h.integers(1500, 3000))) for p in range(4) for j in range(30)}
    with tarfile.open(fileobj=t, mode="w", format=tarfile.PAX_FORMAT) as f:
        for nom, c in contenus.items():
            info = tarfile.TarInfo(nom)
            info.size, info.mtime = len(c), 1.5
            f.addfile(info, io.BytesIO(c))
    bloc = t.getvalue()[70_001:250_000]
    lus = mr.membres(bloc, 70_001)
    assert 40 < len(lus) < 90 and all(contenus[n] == c for n, c in lus.items())
    poses = mr.poses_du_bloc(lus, 20)
    assert poses and all(len(v) >= 20 and not {24, 25} & set(v) for v in poses.values())


def test_zone_sure_retire_le_blanc_de_l_oeuf():
    """Bande jaune, bande blanche, bande bleue : le blanc porte un fil brillant, il ne doit entrer dans aucun morceau."""
    base = np.repeat(np.repeat(np.float32([[[0.6, 0.6, 0.37]], [[0.6, 0.57, 0.47]], [[0.4, 0.55, 0.57]]]), 40, 0), 90, 1)
    z = mr.zone_sure("obj_01_egg", base, np.ones((120, 90)), np.full((120, 90), 9), np.ones((120, 90), bool))
    assert z[10:30, 10:-10].all() and z[90:110, 10:-10].all() and not z[42:78].any()


def test_base_sans_reflet_ni_ombre():
    L = np.repeat(lampes()[:, None], 50, 1).astype(np.float32)
    n = mr.unite(np.array([0.2, -0.1, 1.0]))
    r = (L @ n)[..., None] * np.float32([0.5, 0.3, 0.2])
    r[0] += 0.8  # un reflet
    r[3] = 0  # une ombre
    base, N, _ = mr.base_sans_reflet(r, L)
    assert np.allclose(base, [0.5, 0.3, 0.2], atol=0.02) and (N @ n).min() > 0.99


def test_repeindre_ne_laisse_pas_lire_l_ancienne_couleur():
    base = np.tile(np.float32([0.02, 0.4, 0.3]), (3, 1))
    ombre = base[1] * 0.1 + [0.004, 0, 0]  # l'ombre d'un objet vert, avec un reste de noir dans le rouge
    x = np.stack([base[0], ombre, base[2] + 0.5]).astype(np.float32)
    y = mr.repeindre(x, base, base.mean(0), np.array([0.6, 0.6, 0.6]))
    assert np.allclose(y[0], 0.6, atol=0.01) and np.allclose(y[1], 0.06, atol=0.01)
    assert np.allclose(y[2], 0.618 + 0.49, atol=0.02)  # le reflet garde sa force : il n'est pas multiplié par la nouvelle clarté


def test_le_grain_ne_dit_pas_quel_objet_etait_sombre():
    """Un objet sombre et un objet clair, au grain de la caméra, repeints du même blanc : même grain au soleil comme à l'ombre."""
    h, bruit, blanc, n = np.random.default_rng(0), mr.BRUIT["openillum"], np.full(3, 0.6), 60_000
    gains = {a: 0.6 / a for a in (0.15, 0.6)}
    pire = max(g**2 for g in gains.values()), max(gains.values())
    for part in (0.15, 0.8):  # part de lumière reçue
        grains = []
        for a, g in gains.items():
            x = (a * part + h.standard_normal(n) * math.sqrt(bruit[0] + bruit[1] * a * part))[:, None] * np.ones(3)
            y = mr.repeindre(x, np.full((n, 3), a), np.full(3, a), blanc, bruit).mean(-1)
            grains.append((y + mr.bruit_ajoute(y, g, 1.0, pire, bruit) * h.standard_normal(n)).std())
        assert abs(math.log(grains[0] / grains[1])) < 0.05


def test_le_grain_d_un_objet_clair_ne_devient_pas_des_reflets():
    h, bruit, n = np.random.default_rng(0), mr.BRUIT["openillum"], 60_000
    x = (0.6 + h.standard_normal(n) * math.sqrt(bruit[0] + bruit[1] * 0.6))[:, None] * np.ones(3)
    y = mr.repeindre(x, np.full((n, 3), 0.6), np.full(3, 0.6), np.full(3, 0.06), bruit).mean(-1)
    assert (y > 1.2 * 0.06).mean() < 0.005


def test_les_lampes_de_force_changeante_sont_ecartees(dossier):
    h = np.random.default_rng(0)
    assert not set(mr.INSTABLES) & set(mr.lampes_oi(mr.unite(h.standard_normal((142, 3))), np.eye(3), 60))
    fichiers = [str(dossier / f"openillum/{o}__A1.npz") for o in ("obj_02_sculpture", "obj_10_pumpkin3")]
    V = [mr.ouvrir(f) for f in fichiers]
    for v in V:  # un fichier d'avant cette règle : ses lampes 0 et 1 sont là, le montage ne les prend pas
        v.numeros = list(range(9))
    p = next(q for q in (mr.montage(np.random.default_rng(k), [(1, fichiers[0]), (2, fichiers[1])], 9, np.random.default_rng(0)) for k in range(20)) if q is not None)
    mr.ouvrir.cache_clear()
    assert not any(np.allclose(l, v, atol=1e-3) for l in p["lampes"] for v in lampes()[:2])


def test_un_morceau_tient_dans_la_zone():
    rng, bon = np.random.default_rng(0), np.zeros((200, 240), bool)
    bon[40:160, 60:200] = True
    piece = np.ones((60, 50), bool)
    for _ in range(20):
        dy, dx = mr.placer(rng, piece, bon)
        assert mr.prendre(bon, dy, dx, 60, 50).mean() > 0.95
    assert mr.placer(rng, np.ones((130, 50), bool), bon) is None


def test_vue_du_dome(monkeypatch):
    """Un plan mat de face sous le dôme : on retrouve son albédo, et le masque depuis le fond noirci."""
    monkeypatch.setattr(mr, "D4_TAILLE", (800, 1000))  # la vraie taille demande 2 Go
    az = 2 * math.pi * np.arange(12) / 12
    leds = {"pos": np.stack([350 * np.cos(az), 350 * np.sin(az), np.full(12, 200.0)], 1), "I0": np.linspace(2e4, 4e4, 12), "mu": np.ones(12)}
    leds["axe"] = mr.unite(np.array([0, 0, 700.0]) - leds["pos"])
    l, e = mr.eclairement_dome(leds, (0, mr.D4_TAILLE[0], 0, mr.D4_TAILLE[1]))
    photo = np.zeros((*mr.D4_TAILLE, 3), np.float32)
    albedo = np.float32([0.5, 0.3, 0.2]) * mr.BLANC_MARTINE
    photos = {}
    for j in range(12):
        photo = -(l[j][..., 2:] * e[j][..., None] * albedo / math.pi)
        photo[:100], photo[700:], photo[:, :200], photo[:, 800:] = 0, 0, 0, 0
        photos[j] = photo
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as d:
        assert mr.vue_martine(Path(d) / "vase__p00.npz", "vase", photos, leds) > 0
        v = mr.Vue(Path(d) / "vase__p00.npz")
    assert abs(v.zone.shape[0] - (600 - 74 - 24)) < 12  # le fond noirci commence à 37 pixels du masque, et 3 mm de bord sont laissés
    assert np.allclose(v.image("base", 0.25)[50:-50, 50:-50].mean((0, 1)), [0.5, 0.3, 0.2], atol=0.02)


def test_montages_relus_par_la_tete(dossier, tmp_path, monkeypatch):
    pytest.importorskip("torch")
    from labo.tete_fine import Octets, transformer

    monkeypatch.setattr(mr, "ProcessPoolExecutor", _Ici)
    mr.monter(dossier, tmp_path, n=6, poses=2, lampes=4, fils=1)
    L = json.loads((tmp_path / "liste.json").read_text(encoding="utf-8"))
    assert len(L) >= 6 and any(x["matieres"] == 2 for x in L)
    par_numero = {}
    for x in L:
        assert 70_000 <= int(x["id"].split("_")[0]) < 80_000 and x["metaux"] == []
        with np.load(x["fichier"]) as z:
            par_numero.setdefault(x["id"][:5], []).append(list(z["objets"]))
            assert z["m"].max() == len(z["objets"]) and {f"i{j}" for j in range(5)} <= set(z.files)
            assert all(mr.lire_jpeg(z[f"i{j}"]).shape[:2] == z["m"].shape for j in range(5))
    assert all(len({tuple(o) for o in v}) == 1 for v in par_numero.values())  # une étiquette garde son objet d'une pose à l'autre
    ex = Octets([("simulee", next(x for x in L if x["matieres"] == 2), (1, 0))], 4)[0][0]
    toiles, base, e, *_ = transformer(ex, 256, "cpu", 0.5)
    assert toiles.shape[1:] == (3, 256, 256) and set(e.unique().tolist()) <= {0, 1, 2}
    mr.planche(tmp_path, tmp_path / "p.jpg", 3)
    assert (tmp_path / "p.jpg").stat().st_size > 10_000
    avant = sorted(f.stat().st_mtime_ns for f in (tmp_path / "lampes").glob("*.npz"))
    mr.monter(dossier, tmp_path, n=6, poses=2, lampes=4, fils=1)  # relancé, il ne refait rien
    assert avant == sorted(f.stat().st_mtime_ns for f in (tmp_path / "lampes").glob("*.npz"))


def test_blanc_commun(dossier):
    """Un objet sombre et un objet clair, ramenés au même blanc : la clarté ne les distingue plus."""
    vues = [(1, str(dossier / "openillum/obj_02_sculpture__A1.npz")), (2, str(dossier / "openillum/obj_10_pumpkin3__A1.npz"))]
    for graine in range(60):
        if np.random.default_rng(graine).random() < 0.4 and mr.couleurs(_apres(graine), np.ones((2, 3)), 0.6, 0.12)[1] == "blanc":
            break
    p = next(q for q in (mr.montage(np.random.default_rng(k), vues, 4, np.random.default_rng(graine)) for k in range(20)) if q is not None)
    b, dedans = mr.lire_jpeg(p["i0"]).astype(float), lambda k: cv2.erode((p["m"] == k).astype(np.uint8), np.ones((9, 9))) > 0
    assert abs(b[dedans(1)].mean() - b[dedans(2)].mean()) < 12


def _apres(graine):
    g = np.random.default_rng(graine)
    g.random()
    return g


class _Ici:
    """Un groupe de processus qui reste dans celui du test."""

    def __init__(self, n, mp_context=None, initializer=None, initargs=()):
        initializer(*initargs)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    map = staticmethod(map)


def test_lister_reconnait_les_metaux(tmp_path):
    (tmp_path / "lampes").mkdir()
    np.savez(tmp_path / "lampes" / "70000_0.npz", m=np.ones((200, 200), np.uint8))
    (tmp_path / "recettes.jsonl").write_text(json.dumps({"n": 70000, "mats": [{"sorte": "reel"}, {"sorte": "metal"}]}) + "\n", encoding="utf-8")
    lister([tmp_path], tmp_path / "liste.json")
    assert json.loads((tmp_path / "liste.json").read_text(encoding="utf-8"))[0]["metaux"] == [2]
