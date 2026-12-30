"""La tête à plusieurs lampes : ordre des lampes indifférent, apprentissage et lecture de bout en bout avec un faux modèle visuel."""

import io
import json
import math

import numpy as np
import pytest
import torch
from PIL import Image

import labo.tete_lampes as tl
from labo import visuel
from tests.test_tete_visuelle import Faux


def test_l_ordre_et_le_nombre_de_lampes():
    torch.manual_seed(0)
    t = tl.TeteLampes([3, 3])
    c = [torch.randn(4, 10, 3) for _ in range(2)]
    base = torch.tensor([True, False, False, False])
    i = torch.tensor([0, 3, 1, 2])
    assert torch.allclose(t(c, base), t([x[i] for x in c], base[i]), atol=1e-5)
    double = [torch.cat([x, x]) for x in c]
    assert torch.allclose(t(c, base), t(double, torch.cat([base, base])), atol=1e-5)
    assert t([x[:1] for x in c], base[:1]).shape == (10, 32)


def scene(chemin, graine, n_lampes=3, cote=160):
    """Deux matières que seule la lampe distingue : même base, éclat différent."""
    h = np.random.default_rng(graine)
    m = np.zeros((cote, cote), np.uint8)
    m[8:-8, 8:-8] = 1
    m[8:-8, int(h.integers(50, 110)):-8] = 2
    p = {}
    for j in range(n_lampes + 1):
        im = np.full((cote, cote, 3), 128, np.uint8)
        im[m > 0] = 150
        if j:
            im[m == 2] = (230, 150, 90)  # le faux modèle normalise chaque jeton : il ne voit que la teinte
        t = io.BytesIO()
        Image.fromarray(im).save(t, "JPEG", quality=95)
        p[f"i{j}"] = np.frombuffer(t.getvalue(), np.uint8)
    np.savez(chemin, m=m, pas=0.5, lampes=np.arange(n_lampes), **p)
    return {"id": chemin.stem, "fichier": str(chemin), "matieres": 2, "pixels": int((m > 0).sum())}


def test_apprend_ce_que_la_base_ne_montre_pas(tmp_path, monkeypatch):
    monkeypatch.setattr(tl, "charger_modele", lambda nom, dev: Faux())
    liste = [scene(tmp_path / f"{i:05d}_0.npz", i) for i in range(6)]
    (tmp_path / "liste.json").write_text(json.dumps(liste))
    monkeypatch.setattr(tl, "varier", lambda v, c, cote, rng, **k: (np.asarray(v)[:cote, :cote], c[:cote, :cote].astype(np.int32)))
    tl.principal(["apprendre", str(tmp_path / "t.pt"), "--simulees", str(tmp_path / "liste.json"), "--part", "1", "--pas", "120", "--lot", "2", "--cote", "160", "--ouvriers", "0", "--dev", "cpu", "--images", "3", "--tous_les", "40", "--taux", "3e-3", "--contexte", "1"])
    j = json.loads((tmp_path / "t.json").read_text())
    assert j[-1]["simulee"] < 0.35 * j[0]["simulee"] or j[-1]["simulee"] < 0.1

    tl.principal(["juger", str(tmp_path / "liste.json"), "--tetes", f"t={tmp_path / 't.pt'}", "--cote", "160", "--dev", "cpu", "--ouvriers", "0", "--sortie", str(tmp_path / "j.json")])
    v = json.loads((tmp_path / "j.json").read_text())["t|liste"]
    assert v[1] > 0.9 and v[3] > v[5]

    # la lecture : mêmes images en PNG, au format de `labo.lampes reel`
    P = tmp_path / "photos"
    P.mkdir()
    with np.load(tmp_path / "00001_0.npz") as z:
        m = z["m"]
        for j_, n in enumerate(["base", "l0", "l1", "l2"]):
            Image.open(io.BytesIO(z[f"i{j_}"].tobytes())).save(P / f"moka_pot_d8_p00_v8__0_{n}.png")
    q = 4
    cel = np.flatnonzero(m[::q, ::q].ravel() > 0)
    np.savez(P / "moka_pot_d8_p00_v8__0.npz", masque=m > 0, forme=np.array([40, 40, q]), origine=np.zeros(2), cellules=cel)
    tl.principal(["decrire", str(P), str(tmp_path / "avis"), "--tete", str(tmp_path / "t.pt"), "--cote", "144", "--dev", "cpu"])
    with np.load(tmp_path / "avis/moka_pot_d8_p00_v8__0.npz") as f:
        z_, b = torch.from_numpy(f["tete"].astype(np.float32)), float(f["biais"])
    e = m[::q, ::q].ravel()[cel]
    s = b - torch.cdist(z_, z_) ** 2
    assert z_.shape == (len(cel), 32) and s[e == 1][:, e == 1].mean() > s[e == 1][:, e == 2].mean() + 2


def test_anciennes_tetes_moyenne_des_log_cotes():
    torch.manual_seed(1)
    from labo.tete_visuelle import Tete

    t = Tete([3, 3])
    c = [torch.randn(4, 10, 3) for _ in range(2)]
    z = t(c)
    bout = torch.cat(list(z), -1) / math.sqrt(4)
    moyenne = torch.stack([torch.cdist(x, x) ** 2 for x in z]).mean(0)
    assert torch.allclose(torch.cdist(bout, bout) ** 2, moyenne, atol=1e-3)


def test_choix_des_images(tmp_path):
    for n in ("base", "l0", "l1", "l10"):
        Image.new("RGB", (4, 4), (ord(n[-1]), 0, 0)).save(tmp_path / f"x__0_{n}.png")
    f = tmp_path / "x__0.npz"
    vues, base = tl.choisir_images(f, "tout")
    assert base.tolist() == [True, False, False, False] and vues[3][0, 0, 0] == ord("0")
    assert len(tl.choisir_images(f, "0-1")[0]) == 2 and tl.choisir_images(f, "base")[1].tolist() == [True]
    with pytest.raises(SystemExit):
        visuel.permettre("straw_hat")


def test_affiner_les_derniers_blocs(tmp_path, monkeypatch):
    transformers = pytest.importorskip("transformers")
    from types import SimpleNamespace

    def petit(nom, dev):
        torch.manual_seed(0)
        m = transformers.DINOv3ViTModel(transformers.DINOv3ViTConfig(hidden_size=32, num_hidden_layers=4, num_attention_heads=2, intermediate_size=64, image_size=64, num_register_tokens=0))
        d = visuel.Dino.__new__(visuel.Dino)
        d.m, d.pas, d.norme, d.couches, d.noms = m.eval(), 16, m.norm, (2, 3, 4), ["a", "b", "c"]
        d.moyenne, d.ecart = torch.zeros(1, 3, 1, 1), torch.ones(1, 3, 1, 1)
        return d

    monkeypatch.setattr(tl, "charger_modele", petit)
    d = petit("", "cpu")
    libres = tl.degeler(d, 2)
    assert {k.split(".")[1] for k in libres if k.startswith("layer.")} == {"2", "3"}
    avant = {k: v.clone() for k, v in d.m.state_dict().items()}
    liste = [scene(tmp_path / f"{i:05d}_0.npz", i) for i in range(3)]
    (tmp_path / "liste.json").write_text(json.dumps(liste))
    monkeypatch.setattr(tl, "varier", lambda v, c, cote, rng, **k: (np.asarray(v)[:cote, :cote], c[:cote, :cote].astype(np.int32)))
    tl.principal(["apprendre", str(tmp_path / "t.pt"), "--simulees", str(tmp_path / "liste.json"), "--part", "1", "--pas", "3", "--lot", "2", "--cote", "160", "--ouvriers", "0", "--dev", "cpu", "--images", "2", "--affiner", "2", "--taux_corps", "1e-3"])
    tete, modele = tl.charger_etat(tmp_path / "t.pt", "cpu")
    apres = modele.m.state_dict()
    change = {k for k in avant if not torch.allclose(avant[k].float(), apres[k].float(), atol=1e-3)}
    assert change and all(k.startswith(("layer.2", "layer.3", "norm")) for k in change)


def test_teinter_change_la_couleur_pas_la_trame():
    h = np.random.default_rng(0)
    m = np.zeros((80, 120), np.uint8)
    m[8:-8, 8:56], m[8:-8, 60:112] = 1, 1  # deux pièces d'une même matière
    trame = (150 + 40 * ((np.arange(120) // 3) % 2)).astype(np.uint8)
    base = np.where(m[..., None] > 0, np.broadcast_to(trame[None, :, None], (80, 120, 3)), 128).astype(np.uint8)
    lampe = np.where(m[..., None] > 0, (base * 0.7).astype(np.uint8), 128)
    vus, suivis = [], []
    for g in range(16):
        (b, l), plages = tl.teinter([base, lampe], m, np.random.default_rng(g))
        assert ((plages > 0) == (m > 0)).all()
        assert (b[m == 0] == 128).all() and b.shape == base.shape
        g1, g2 = (b[10:-10, s].reshape(-1, 3).mean(0) for s in (slice(10, 54), slice(62, 110)))
        vus.append(np.abs(g1 / g1.sum() - g2 / g2.sum()).max())
        x = b[20, 10:54].astype(float).mean(-1)
        suivis.append(np.corrcoef(x, trame[10:54])[0, 1])
    assert np.median(suivis) > 0.95  # la trame reste, sauf là où un décor coupe la ligne mesurée
    assert max(vus) > 0.1  # les deux pièces prennent parfois des teintes nettement différentes


def test_teinter_garde_la_force_du_reflet():
    m = np.ones((40, 40), np.uint8)
    m[0] = 0
    base, lampe = np.full((40, 40, 3), 100, np.uint8), np.full((40, 40, 3), 90, np.uint8)
    lampe[15:25, 15:25] = 200  # un reflet
    force = tl.LINEAIRE[200] - 1.03 * tl.LINEAIRE[100]
    for g in range(10):
        (_, l), _ = tl.teinter([base, lampe], m, np.random.default_rng(g))
        x = tl.LINEAIRE[l]
        saut = x[20, 20] - x[20, 20] * 0 - x[5, 5]
        assert (x[20, 20] >= 0.99).any() or saut.min() > 0.9 * force  # il s'ajoute, quelle que soit la teinte tirée


def test_les_plages_de_couleur_suivent_la_scene(tmp_path):
    x = scene(tmp_path / "00003_0.npz", 3)
    for i in range(8):
        toiles, base, ou, e, c, plage = tl.Melange([("simulee", x, (1, 1, i))], 160, 16, 200, 3, teintes=1.0)[0]
        assert set(e.tolist()) <= {1, 2} and set(c.tolist()) <= {1001, 1002} and len(plage) == len(e)


def test_un_metal_garde_sa_teinte():
    m = np.zeros((40, 60), np.uint8)
    m[4:-4, 4:28], m[4:-4, 32:56] = 1, 2
    base = np.where(m[..., None] > 0, np.uint8([200, 150, 60]), 128).astype(np.uint8)
    change = 0
    for g in range(10):
        (b,), plages = tl.teinter([base], m, np.random.default_rng(g), sauf=[2])
        assert (b[m == 2] == base[m == 2]).all() and (plages[m == 2] == 0).all() and (plages[m == 1] > 0).all()
        change += (b[m == 1] != base[m == 1]).any()
    assert change >= 9


def test_le_contexte_part_de_zero_et_voit_la_scene():
    torch.manual_seed(0)
    simple, c = tl.TeteLampes([3, 3]), [torch.randn(3, 50, 3) for _ in range(2)]
    base = torch.tensor([True, False, False])
    t = tl.TeteLampes([3, 3], contexte=2, ancres=20)
    reste = t.load_state_dict(simple.state_dict(), strict=False)
    assert all(k.startswith(("contexte", "zero")) for k in reste.missing_keys)
    z, b = t(c, base)
    assert torch.allclose(z, simple(c, base), atol=1e-5) and float(b) == float(simple.biais)
    for m in (t.contexte[0].sortie, t.zero):
        torch.nn.init.normal_(m.weight)
    autre = [torch.cat([x[:, :25], x[:, 25:] + 3], 1) for x in c]
    assert not torch.allclose(t(c, base)[0][:25], t(autre, base)[0][:25], atol=1e-3)  # un point change quand le reste de l'objet change
    v = tl.lire_tete(t, c, base)
    assert v.shape == (50, 33) and tl.separer(v, 0.0, True)[0].shape == (50, 32)


def test_un_encodeur_neuf_apprend_et_se_relit(tmp_path, monkeypatch):
    """E125 : l'encodeur tiré au hasard apprend avec la tête, et la lecture reprend ses poids."""
    monkeypatch.setattr(visuel.Neuf.__init__, "__defaults__", ((8, 12, 16), (1, 1, 1)))
    torch.manual_seed(0)
    liste = [scene(tmp_path / f"{i:05d}_0.npz", i) for i in range(4)]
    (tmp_path / "liste.json").write_text(json.dumps(liste))
    monkeypatch.setattr(tl, "varier", lambda v, c, cote, rng, **k: (np.asarray(v)[:cote, :cote], c[:cote, :cote].astype(np.int32)))
    tl.principal(["apprendre", str(tmp_path / "t.pt"), "--simulees", str(tmp_path / "liste.json"), "--part", "1", "--pas", "40", "--lot", "2", "--cote", "160", "--ouvriers", "0", "--dev", "cpu", "--images", "3", "--tous_les", "20", "--taux", "3e-3", "--modele", "neuf", "--affiner", "1", "--taux_corps", "3e-3"])
    j = json.loads((tmp_path / "t.json").read_text())
    assert j[-1]["simulee"] < j[0]["simulee"]
    tete, modele = tl.charger_etat(tmp_path / "t.pt", "cpu")
    x = torch.rand(1, 3, 64, 64)
    assert [c.shape[-1] for c in modele.lot(x)] == [4, 4, 4]
    neuf = visuel.Neuf("neuf", "cpu")
    assert not torch.allclose(neuf.lot(x)[0], modele.lot(x)[0])


def test_effacer_enleve_le_decor_et_garde_le_reflet():
    base = np.full((8, 8, 3), 60, np.uint8)
    base[:, 4:] = (200, 60, 40)  # deux couleurs, une seule matière
    ombre = (tl.LINEAIRE[base] * 0.5)
    lampe = np.round(255 * (1.055 * ombre ** (1 / 2.4) - 0.055)).astype(np.uint8)
    lampe[0, 0] = 255  # un reflet
    x, = tl.effacer([base, lampe], np.ones((8, 8), bool))
    assert abs(int(x[4, 1, 0]) - int(x[4, 6, 0])) <= 3 and x[0, 0, 0] == 255 and x[4, 1, 0] < 200
    hors, = tl.effacer([base, lampe], np.zeros((8, 8), bool))
    assert (hors == lampe).all()


def test_les_scenes_nues_se_lisent(tmp_path, monkeypatch):
    x = scene(tmp_path / "00000_0.npz", 0)
    for source in ("simulee", "controle"):
        toiles, base, *_ = tl.Melange([(source, x, 3)], 160, 16, 200, 3, teintes=1.0, nues=1.0)[0]
        assert not base.any() and len(toiles) in (1, 2, 3) and (source == "simulee" or len(toiles) == 3)


def test_une_photo_ordinaire_sous_plusieurs_lumieres(tmp_path):
    rng = np.random.default_rng(0)
    v = np.full((60, 80, 3), 150, np.uint8)
    v[:, 40:] = (90, 150, 60)
    x = tl.relumer(v, 4, rng)
    assert len(x) == 4 and all(i.shape == v.shape and i.dtype == np.uint8 for i in x) and not np.array_equal(x[0], x[1])
    l = tl.LINEAIRE[x[0]][30, 60]
    assert abs(l[0] / l[1] - tl.LINEAIRE[90] / tl.LINEAIRE[150]) < 0.05  # la teinte ne change pas, seule la lumière

    (tmp_path / "photos").mkdir(), (tmp_path / "morceaux").mkdir()
    Image.fromarray(v).save(tmp_path / "photos/7.jpg")
    c = np.ones((60, 80), np.uint16)
    c[:, 40:] = 2
    Image.fromarray(c).save(tmp_path / "morceaux/7.png")
    e = {"id": 7, "classes": [0, 3, 4], "dossier": str(tmp_path)}
    nombres = set()
    for g in range(12):
        toiles, base, *_ = tl.Melange([("dms", e, g)], 96, 16, 50, 5, relues=1.0)[0]
        assert len(toiles) == len(base) and int(base.sum()) <= 1
        nombres.add(len(toiles))
    assert max(nombres) >= 4


def test_lire_par_paquets_rend_la_meme_chose(monkeypatch):
    """La mémoire de la carte ne doit pas changer la description d'une cellule."""
    import types

    import numpy as np
    import torch

    from labo import tete_lampes as T

    monkeypatch.setattr(T, "descripteurs", lambda m, x, dev, paquet: [torch.nn.functional.avg_pool2d(x.float(), 16) / 255])
    masque = np.ones((64, 96), bool)
    vues = [np.random.default_rng(i).integers(0, 255, (64, 96, 3)).astype(np.uint8) for i in range(2)]
    lire = lambda p: T.lire_vue(types.SimpleNamespace(pas=16), vues, masque, (32, 48, 2), np.arange(32 * 48), 192, lambda l: l[0].mean(0), "cpu", 2, p)
    assert torch.allclose(lire(0), lire(100), atol=1e-6) and lire(100).shape == (32 * 48, 3)
