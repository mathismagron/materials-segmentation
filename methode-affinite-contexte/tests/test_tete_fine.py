import io

import numpy as np
import torch
from PIL import Image

from labo.tete_fine import PAS, Fine, Octets, Relief, lab, perte_realmat, pertes, poser_decor, tirer, transformer


def _exemple(tmp_path):
    m = np.zeros((200, 260), np.uint8)
    m[20:180, 20:130], m[20:180, 130:240] = 1, 2
    x = np.random.default_rng(0).integers(60, 200, (*m.shape, 3)).astype(np.uint8)
    d = {}
    for i in range(3):
        t = io.BytesIO()
        Image.fromarray(x).save(t, "JPEG", quality=95)
        d[f"i{i}"] = np.frombuffer(t.getvalue(), np.uint8)
    np.savez_compressed(tmp_path / "1_0.npz", m=m, pas=np.float32(0.3), **d)
    (tmp_path / "1_3.npz").write_bytes((tmp_path / "1_0.npz").read_bytes())
    x = {"fichier": str(tmp_path / "1_0.npz"), "metaux": [2], "soeurs": [str(tmp_path / "1_3.npz")]}
    return Octets([("simulee", x, (1, i)) for i in range(4)], 3, 0.5)


def test_transformer_garde_les_matieres_en_place(tmp_path):
    vues = list(_exemple(tmp_path))
    assert {len(v) for v in vues} <= {1, 2}
    for ex in (ex for v in vues for ex in v):
        toile, base, e, q, classes, relief = transformer(ex, 256, "cpu", 1.0, 0.5)
        assert relief[0] is None
        assert toile.shape[1:] == (3, 256, 256) and e.shape == (256 // PAS, 256 // PAS) and len(toile) == len(base)
        assert set(e.unique().tolist()) <= {0, 1, 2} and (e > 0).any()
        assert ((e > 0) == (q > 0)).all() and classes.tolist() == [0, 1001, 1002]


def test_la_tete_apprend_un_bord(tmp_path):
    torch.manual_seed(0)
    source, *x = "simulee", *transformer(_exemple(tmp_path)[0][0], 64, "cpu", 0.0)
    toile, base, e, q, classes, _ = x
    e = torch.ones(32, 32, dtype=torch.long)
    e[:, 16:] = 2
    tete, g = Fine([8]), torch.Generator().manual_seed(0)
    couches = [torch.randn(len(toile), 8, 4, 4)]
    toile = torch.full_like(toile, 100)
    toile[:, :, :, 32:] = 160
    opt, L = torch.optim.Adam(tete.parameters(), 2e-3), []
    for _ in range(25):
        z = tete(couches, toile, base)
        assert z.shape == (32, 32, 32)
        a, b = pertes([(z, e, e), (z, e, e)], classes, tete.biais, True, g, n=200, ancres=100)
        opt.zero_grad(), (a + b).backward(), opt.step()
        L.append(float(b))
    assert L[-1] < 0.6 * L[0]


def test_un_decor_garde_les_reflets():
    """Sous une lampe, un reflet dépasse la base : il reste aussi fort et devient blanc, la surface change de couleur."""
    base = torch.full((3, 40, 40), 0.4)
    lin = torch.stack([base * 0.5, base * 0.5])
    lin[1, :, 10:20, 10:20] += 0.5
    r = poser_decor(lin, base, np.random.default_rng(3), torch.Generator().manual_seed(3), "cpu")
    change = (r[0] - lin[0]).abs().amax(0) > 1e-3
    assert change.any() and not change.all()
    pic = change[10:20, 10:20]
    if pic.any():
        assert (r[1, :, 10:20, 10:20] - r[0, :, 10:20, 10:20])[:, pic].min() > 0.2


def test_le_relief_part_de_zero_puis_suit_la_photo():
    """Une tête à relief reprend les poids d'une tête sans relief et rend la même chose. Dans un miroir, la pente horizontale change de signe et le relief reste calé sur la photo."""
    torch.manual_seed(0)
    a, b = Fine([8]), Fine([8], relief=True)
    torch.nn.init.normal_(a.m2[-1].weight, std=0.1)
    b.reprendre(a.state_dict())
    couches, toile, base = [torch.randn(2, 8, 4, 4)], torch.randint(0, 255, (2, 3, 64, 64), dtype=torch.uint8), torch.tensor([True, False])
    r = torch.randn(6, 64, 64)
    r[5] = 0.5
    assert torch.allclose(a(couches, toile, base), b(couches, toile, base, r), atol=1e-5)
    m = np.zeros((64, 64), np.int32)
    m[8:56, 8:56] = 1
    r = torch.zeros(6, 64, 64)
    r[0, 8:56, 8:32], r[5, 8:56, 8:56] = 0.5, 1.0
    t = io.BytesIO()
    x = np.full((64, 64, 3), 128, np.uint8)
    x[8:56, 8:32] = 220
    Image.fromarray(x).save(t, "JPEG", quality=98)
    o = torch.from_numpy(np.frombuffer(t.getvalue(), np.uint8).copy())
    signes = set()
    for graine in range(12):
        ex = ("simulee", [o, o], torch.tensor([False]), torch.from_numpy(m), torch.from_numpy(m), torch.tensor([0, 1001]), [], graine, r.half(), 0.25)
        toile, _, _, _, _, (rel, mm) = transformer(ex, 64, "cpu", 0.0)
        clair = toile[0].float().mean(0)
        fort = rel[0].abs() > 0.25
        if fort.sum() > 50 and (~fort & (rel[5] > 0.5)).sum() > 50:
            assert clair[fort].mean() > clair[~fort & (rel[5] > 0.5)].mean()
            signes.add(int(torch.sign(rel[0][fort].mean())))
    assert signes == {-1, 1}


def test_la_trame_glissee_vaut_la_fenetre():
    """Au milieu d'une grande zone, deux trames de périodes différentes se décrivent différemment, et la même se décrit pareil ailleurs."""
    torch.manual_seed(0)
    m = Relief()
    y, x = torch.meshgrid(torch.arange(160.0), torch.arange(160.0), indexing="ij")
    r = torch.zeros(6, 160, 160)
    r[5] = 1
    r[0] = torch.where(x < 80, torch.sin(2 * torch.pi * x / 5), torch.sin(2 * torch.pi * x / 9)) * 0.3
    f2, f4 = m(r, 0.25)
    assert f2.shape == (1, 96, 80, 80) and f4.shape == (1, 272, 40, 40)
    d = lambda a, b: float((f4[0, :, a, 8] - f4[0, :, b[0], b[1]]).norm())
    assert d(12, (28, 8)) < 0.2 * d(12, (12, 32))


def test_les_petites_pieces_comptent():
    """Une matière en une grande pièce et une petite : la petite reçoit bien plus que sa part d'aire quand le tirage suit les pièces."""
    e = torch.ones(100, 100, dtype=torch.long)
    e[:, 60:] = 2
    q = e.clone()
    q[:10, :10] = 3
    g = torch.Generator().manual_seed(0)
    part = lambda i: float((q.flatten()[i] == 3).float().mean())
    assert part(tirer(e, 1000, g, q)) > 5 * part(tirer(e, 1000, g)) / 2
    assert part(tirer(e, 200, g, q)) > 0.1


def test_juger_compare_des_tetes_sur_les_memes_vues(tmp_path, monkeypatch, capsys):
    import json

    from labo import tete_fine as T

    _exemple(tmp_path)
    (tmp_path / "liste.json").write_text(json.dumps([{"fichier": str(tmp_path / "1_0.npz"), "matieres": 2, "pixels": 20_000}]))
    torch.manual_seed(0)
    tete = Fine([8]).eval()
    monkeypatch.setattr(T, "charger_etat", lambda c, dev: (tete, None))
    monkeypatch.setattr(T, "descripteurs", lambda m, x, dev: [torch.nn.functional.avg_pool2d(x.float(), 16).repeat(1, 3, 1, 1)[:, :8] / 255])
    T.principal(["juger", str(tmp_path / "liste.json"), "--tetes", "a=x", "b=x", "--cote", "128", "--ouvriers", "0", "--dev", "cpu", "--json", str(tmp_path / "j.json")])
    j = json.loads((tmp_path / "j.json").read_text())
    a, b = j.values()
    assert a == b and 0 <= a["aire"] <= 1 and a["recalee"] <= a["perte"] + 0.5


def test_une_vraie_photo_ne_compare_que_des_couleurs_voisines():
    """Moitié gauche : le masque, blanc en haut et bleu en bas. Moitié droite : le reste, blanc en haut et rouge en bas."""
    e = torch.ones(40, 40, dtype=torch.long)
    e[:, 20:] = 2
    c = torch.zeros(3, 40, 40)
    c[0] = 90
    c[2, 20:, :20], c[1, 20:, 20:] = -60, 60
    g, biais = torch.Generator().manual_seed(0), torch.tensor(3.0)
    z = torch.zeros(4, 40, 40, requires_grad=True)
    z_ = z + 0.01 * torch.randn(4, 40, 40, generator=g)
    perte_realmat(z_, e, c, 2, biais, g).backward()
    bas_droite = z.grad[:, 20:, 20:].abs().sum()
    assert bas_droite == 0 and z.grad[:, :20, 20:].abs().sum() > 0 and z.grad[:, 20:, :20].abs().sum() > 0  # le rouge du reste n'a personne de sa couleur dans le masque
    c[0, :, 20:] = 20
    assert perte_realmat(z_, e, c, 2, biais, g) is None


def test_lab_suit_la_formule_connue():
    x = lab(torch.tensor([[1.0, 1.0, 1.0], [0.2140, 0.2140, 0.2140], [1.0, 0.0, 0.0]]).view(3, 3, 1, 1))[..., 0, 0]
    assert torch.allclose(x, torch.tensor([[100.0, 0.0, 0.0], [53.39, 0.0, 0.0], [53.24, 80.09, 67.20]]), atol=0.1)


def test_une_photo_realmat_passe_de_bout_en_bout(tmp_path):
    (tmp_path / "photos").mkdir(), (tmp_path / "masques").mkdir()
    x = np.random.default_rng(0).integers(100, 160, (300, 400, 3)).astype(np.uint8)
    Image.fromarray(x).save(tmp_path / "photos/a.jpg", quality=95)
    M = np.zeros((1, 300, 400), bool)
    M[0, 50:250, 50:200] = True
    np.savez_compressed(tmp_path / "masques/a.npz", masques=np.packbits(M), forme=M.shape, numeros=[3])
    for i in range(4):
        (ex,) = Octets([("realmat", {"id": "a", "dossier": str(tmp_path)}, (0, i))], 5)[0]
        toile, base, e, q, classes, relief = transformer(ex, 256, "cpu", 0.0)
        assert e.shape == q.shape[1:] and q.shape[0] == 3 and set(e.unique().tolist()) <= {0, 1, 2} and classes.tolist() == [0, 5001, 5002] and relief[0] is None and len(toile) == 1
        assert abs(q[0][e > 0].mean() - 54) < 6  # la clarté de la photo, avant l'exposition tirée au hasard


def test_une_couche_de_couleur_est_une_autre_teinture(tmp_path):
    from labo.tete_fine import en_un_canal

    lin = torch.tensor([0.8, 0.3, 0.05]).view(1, 3, 1, 1).expand(2, 3, 8, 8)
    piece = torch.zeros(8, 8, dtype=torch.long)
    piece[:, 4:] = 1
    g = torch.Generator().manual_seed(0)
    assert torch.allclose(en_un_canal(lin, 3, piece, np.random.default_rng(0), g), torch.tensor(0.05))
    vus = set()
    for i in range(20):
        x = en_un_canal(lin, 2, piece, np.random.default_rng(i), g)
        assert x.shape == lin.shape and (x == x[:, :1]).all() and all(len(x[:, :, :, s].unique()) == 1 for s in (slice(0, 4), slice(4, 8)))
        vus.add((round(float(x[0, 0, 0, 0]), 2), round(float(x[0, 0, 0, 7]), 2)))
    assert len(vus) > 4  # du clair contre du sombre dans la même photo
    d = _exemple(tmp_path)
    vues = Octets(d.ordre, 3, 0.5, False, 1.0)[0]
    assert len(vues) == 2 and len(vues[0]) == 10 and vues[1][-1] in (1, 2, 3)
    toile, _, e, q, _, _ = transformer(vues[1], 256, "cpu", 0.0)
    ici = torch.nn.functional.interpolate((e == 1)[None, None].float(), scale_factor=2)[0, 0] > 0
    assert (toile[:, 0][:, ici] == toile[:, 2][:, ici]).all() and set(e.unique().tolist()) == {0, 1}  # le métal n'a plus de matière connue
    assert len(Octets(d.ordre, 3, 0.0, False, 1.0, True)[0]) == 1
