"""E152 : la trame comme avis, sur des reliefs fabriqués dont on connaît la période, la force et la direction."""

import json
import math
from types import SimpleNamespace

import numpy as np
import pytest
import torch
import torch.nn.functional as F

from labo import reunir as R
from labo import trame as T

PLUS_FIN, PLUS_GROS = 1.2, 2.4  # périodes en mm


def toile(u, v, periode, force=0.3):
    """Pentes d'un relief en damier de hauteur sin(u) sin(v) : (pente en u, pente en v), la normale penche du côté qui descend."""
    k = 2 * math.pi / periode
    return -force * torch.cos(k * u) * torch.sin(k * v), -force * torch.sin(k * u) * torch.cos(k * v)


def fenetre(periode, angle=0.0, n=24, force=0.3, m=1, decalage=0.0):
    s = (torch.arange(n) - (n - 1) / 2) * T.MM
    v, u = torch.meshgrid(s, s, indexing="ij")
    c, d = math.cos(angle), math.sin(angle)
    a, b = toile(c * u + d * v + decalage, -d * u + c * v, periode, force)
    return torch.stack([c * a - d * b, d * a + c * b])[None].repeat(m, 1, 1, 1)


def vue(periode=1.5, incline=0.0, mm=0.25, q=3, h=30, w=36, force=0.3, axes=True):
    """Raster d'un plan qui porte une toile, vu de loin par une caméra d'aplomb. Le plan tourne de `incline` radians autour de l'axe des lignes."""
    H, W = h * q, w * q
    y, x = torch.meshgrid(torch.arange(H) - H / 2 + 0.5, torch.arange(W) - W / 2 + 0.5, indexing="ij")
    c = math.cos(incline)
    u, v = x * mm, -y * mm / c  # mm sur le plan, v vers le haut de l'image
    P = torch.stack([u, v * c, -v * math.sin(incline)], -1)
    relief = torch.zeros(6, H * W)
    relief[0], relief[1] = (t.flatten() for t in toile(u, v, periode, force))
    N = torch.tensor([0.0, math.sin(incline), c]).expand(h * w, 3)
    milieu = P[q // 2::q, q // 2::q].reshape(-1, 3)
    if not axes:  # une caméra à 600 mm : l'axe se retrouve d'après les points
        z = 600 - P[..., 2]
        P = torch.stack([x * mm * z / 600, -y * mm * z / 600, P[..., 2]], -1)
        P[..., 2] += 8 * torch.sin(P[..., 0] / 7)
        z = 600 - P[..., 2]
        P = torch.stack([x * mm * z / 600, -y * mm * z / 600, P[..., 2]], -1)
        milieu = P[q // 2::q, q // 2::q].reshape(-1, 3)
    X = torch.zeros(122, h * w)
    X[110] = c
    d = {"x": X, "relief": relief, "q": q, "masque": torch.ones(h, w, dtype=torch.bool), "masque_px": torch.ones(H, W, dtype=torch.bool), "P": milieu, "N": N}
    return d | ({"axes": np.eye(3)} if axes else {})


def periode_lue(t):
    """Période dominante de fenêtres [m, 2, n, n], en mm : la plus forte raie, transformée fine pour ne pas tomber entre deux."""
    n = 256
    Z = torch.fft.fft2(T.nettoyer(t), (n, n)).abs().square().sum(1).mean(0)
    f = torch.fft.fftfreq(n, T.MM)
    i = int(Z.argmax())
    return 1 / math.hypot(float(f[i // n]), float(f[i % n]))


@pytest.mark.parametrize("incline", [0.0, 0.6])
@pytest.mark.parametrize("n", T.TAILLES)
def test_un_motif_garde_sa_taille_quand_la_surface_penche(incline, n):
    L = [f for f in T.fenetres(vue(incline=incline), np.zeros(30 * 36, int), n) if len(f[0])]
    t, k, w, mm = (torch.cat(x) for x in zip(*L))
    assert periode_lue(t) == pytest.approx(1.5 / math.sqrt(2), rel=0.06), "la diagonale du damier"
    assert float(mm.median()) == pytest.approx(0.25 / math.cos(incline), rel=0.02) and (k == 0).all() and (w <= math.cos(incline) + 1e-6).all()
    fin, relief = T.mesurer(T.nettoyer(t))
    assert float(relief.median()) > 5, "un relief mal orienté aurait autant de rotationnel que de divergence"


def test_l_axe_des_lignes_se_retrouve_sans_la_camera():
    d = vue(axes=False)
    y, x = torch.meshgrid(torch.arange(30), torch.arange(36), indexing="ij")
    a = T.axe_des_lignes(d["P"].numpy(), x.flatten().numpy(), y.flatten().numpy())
    assert float(a[0]) > 0.999


def test_une_fenetre_a_cheval_sur_deux_pieces_ne_compte_pas():
    d, piece = vue(h=40, w=40), np.where(np.arange(1600) % 40 < 20, 0, 1)
    L = list(T.fenetres(d, piece, 24))
    seule = sum(len(f[0]) for f in T.fenetres(d, piece * 0, 24))
    assert 0 < sum(len(f[0]) for f in L) < seule
    assert not any(len(f[0]) for f in T.fenetres(d, np.full(1600, -1), 24)), "hors de toute pièce, rien ne se lit"


def test_nettoyer_retire_la_courbure_et_garde_la_trame():
    t, plan = fenetre(1.5), torch.linspace(-0.4, 0.6, 24)[None, None, None].expand(1, 2, 24, 24)
    assert torch.allclose(T.nettoyer(t + plan), T.nettoyer(t), atol=1e-5) and float(T.nettoyer(plan).abs().max()) < 1e-5


def test_le_bruit_et_le_lisse_ne_se_lisent_pas():
    torch.manual_seed(0)
    bruit, mm = 0.1 * torch.randn(50, 2, 24, 24), torch.full((50,), 0.3)
    lit = lambda t, mm=mm: float(T.lisible(T.nettoyer(t), mm).float().mean())
    assert lit(fenetre(1.5, m=50)) == 1 and lit(bruit) < 0.1 and lit(fenetre(1.5, m=50, force=0.01)) == 0
    assert lit(fenetre(1.5, m=50), torch.full((50,), 1.2)) == 0, "un pixel de plus d'un millimètre ne montre pas une trame"


def test_grossir_efface_un_motif_plus_petit_que_le_pixel():
    force = lambda t, p: float(T.grossir(t, (p, p)).square().mean().sqrt() / t.square().mean().sqrt())
    assert force(fenetre(PLUS_FIN), 0.25) == 1 and force(fenetre(PLUS_GROS), 0.4) > 0.6 and force(fenetre(PLUS_FIN), 1.2) < 0.2


def dossier_de_tissus(tmp_path, periodes, lot="vrais", copies=()):
    """Des tissus fabriqués : une toile par période, la seconde pente le long des lignes."""
    s = torch.arange(120) * T.MM
    v, u = torch.meshgrid(s, s, indexing="ij")
    np.savez(tmp_path / f"{lot}.npz", **{f"t{i}": torch.stack(toile(u, v, p)).numpy().astype(np.float16) for i, p in enumerate(periodes)})
    (tmp_path / "jumeaux.json").write_text(json.dumps(copies))
    return tmp_path


def test_tirer_tourne_les_pentes_avec_la_fenetre(tmp_path):
    C, cote, J, _ = T.charger(dossier_de_tissus(tmp_path, [1.5, 2.5]), ["vrais"], "cpu")
    assert C.shape == (2, 2, T.CARTE, T.CARTE) and cote.tolist() == [120, 120] and not J.any()
    torch.manual_seed(0)
    t = T.tirer(C, cote, torch.tensor([0, 1]).repeat_interleave(8 * T.PAQUET), 24, pixels=T.MM, bruit=0)
    assert (T.mesurer(t)[1].view(2, -1).median(1).values > 5).all(), "une rotation des seules places donnerait un champ impossible"
    assert t.view(2, -1, 2, 24, 24)[0, 0].sub(t[8 * T.PAQUET]).abs().max() > 0.05


def test_l_epreuve_compte_les_couples_et_leur_relief(tmp_path):
    C, cote, J, _ = T.charger(dossier_de_tissus(tmp_path, [1.5, 2.5, 3.5]), ["vrais"], "cpu")
    E = T.epreuve([T.Trame().eval()], C, cote, J, 1, 2, pixels=0.3, bruit=0.01)
    assert E.shape == (4, 2 * 66) and int(E[0].sum()) == 2 * 3 * 6 and (E[2] > 0.02).all() and (E[3] > 1.5).all()
    parfait = torch.tensor([[1.0, 1, 0, 0], [3, 2, -1, 1]])
    assert T.erreurs(parfait)[1:] == [1.0, 0.5, 0.0]


def test_les_jumeaux_ne_sont_ni_memes_ni_autres(tmp_path):
    _, _, J, _ = T.charger(dossier_de_tissus(tmp_path, [1.5, 1.5, 2.5], copies=[["t0", "t1"], ["t0", "absent"]]), ["vrais"], "cpu")
    i = torch.tensor([0, 0, 1, 2]).repeat_interleave(T.PAQUET)
    _, meme, autre = T.couples(torch.zeros(len(i), 3), i, J, torch.arange(3))
    assert meme.nonzero().tolist() == [[0, 1]] and autre.nonzero().tolist() == [[0, 3], [1, 3], [2, 3]]


def test_il_apprend_a_separer_deux_trames_jamais_vues(tmp_path, monkeypatch):
    """Un apprentissage minuscule : deux périodes qui n'étaient pas dans le lot se séparent, une même période tournée reste une."""
    monkeypatch.setattr(T, "PAQUET", 2), monkeypatch.setattr(T, "PAR_PAS", 12)
    a = SimpleNamespace(tissus=dossier_de_tissus(tmp_path, np.geomspace(0.9, 4, 44)), lot="vrais", graine=0, pas=40, dev="cpu", sortie=tmp_path / "t.pt")
    torch.set_num_threads(2)
    T.apprendre(a)
    m = T.lire_tete(a.sortie)
    z = lambda p, angle: m(T.nettoyer(torch.cat([fenetre(p, angle, decalage=float(x)) for x in torch.linspace(0, p, 6)]))).mean(0, keepdim=True)
    with torch.no_grad():
        S = T.cotes(torch.cat([z(PLUS_FIN, 0.2), z(PLUS_FIN, 1.1), z(PLUS_GROS, 0.2)]), m.biais[0])
    assert float(S[0, 1]) > float(S[0, 2]) + 1


def test_le_relief_d_une_tuile_descend_du_bon_cote(tmp_path):
    n = 256
    v, u = np.mgrid[:n, :n] / n
    h = lambda f: np.stack([2 * np.pi * np.cos(2 * np.pi * u * f) * np.sin(2 * np.pi * v * f), 2 * np.pi * np.sin(2 * np.pi * u * f) * np.cos(2 * np.pi * v * f)], -1) * 0.02
    np.save(tmp_path / "r.npy", np.concatenate([h(8), np.zeros((n, n, 6))], -1).astype(np.float16))
    t = torch.from_numpy(T.relief_tuile(tmp_path / "r.npy", 16.0).astype(np.float32))
    assert t.shape == (2, T.CARTE, T.CARTE)
    assert float(T.mesurer(T.nettoyer(t[None, :, 50:74, 60:84]))[1]) > 5
    assert periode_lue(t[None, :, 50:74, 60:84]) == pytest.approx(2 / math.sqrt(2), rel=0.06)


def test_le_relief_d_un_tissu_sort_de_ses_photos(tmp_path):
    """Un tissu mat et plat, photographié sous huit lampes : ses pentes se retrouvent, y compris le sens de la seconde."""
    import cv2

    n, fin = 500, 0.12
    y, x = np.mgrid[:n, :n] * fin
    a, b = (t.numpy() for t in toile(torch.tensor(x), torch.tensor(-y), 2.5, 0.25))  # v monte, les lignes descendent
    N = np.stack([a, b, np.ones_like(a)], -1)
    N /= np.linalg.norm(N, axis=-1, keepdims=True)
    angles = np.arange(8) * math.pi / 4
    L = np.stack([0.6 * np.cos(angles), 0.6 * np.sin(angles), np.full(8, 0.8)], 1).astype(np.float32)
    srgb = lambda z: np.where(z <= 0.0031308, 12.92 * z, 1.055 * np.maximum(z, 1e-9) ** (1 / 2.4) - 0.055)
    photos = {f"i{j + 1}": cv2.imencode(".png", np.repeat(np.round(255 * srgb(np.clip(0.6 * N @ l, 0, 1)))[..., None], 3, -1).astype(np.uint8))[1].ravel() for j, l in enumerate(L)}
    np.savez(tmp_path / "7.npz", lampes=L, cameras=np.tile([0, 0, 1.0], (8, 1)), correlations=np.ones(8), **photos)
    t = torch.from_numpy(T.relief_robocloth(tmp_path / "7.npz").astype(np.float32))
    fin_, relief = T.mesurer(T.nettoyer(t[None, :, 80:104, 80:104]))
    assert float(relief) > 5 and periode_lue(t[None, :, 80:104, 80:104]) == pytest.approx(2.5 / math.sqrt(2), rel=0.06)
    assert 0.14 < float(t.abs().max()) < 0.25, "un seul flou, celui de l'appareil"


def pieces_et_rasters(tmp_path, periodes, mm=0.25):
    """Un objet de deux pièces, moitié gauche et moitié droite, vu deux fois, au format de `labo.pieces3d` et de `labo.refs`."""
    h, w, but = 60, 80, tmp_path / "pieces" / "essai" / "3d"
    but.mkdir(parents=True)
    a, b = (vue(p, mm=mm, h=h, w=w) for p in periodes)
    droite = (torch.arange(h * w) % w >= w // 2)
    px = droite.view(h, w).repeat_interleave(3, 0).repeat_interleave(3, 1).flatten()
    d = a | {"relief": torch.where(px, b["relief"], a["relief"])}
    ordre = np.random.default_rng(0).permutation(h * w)  # les pièces écrites suivent l'ordre du raster, pas celui de l'image
    (tmp_path / "rasters").mkdir()
    for p in ("p00", "p01"):
        torch.save(d, tmp_path / "rasters" / f"essai_d8_{p}_v8__0.pt")
        np.savez(but / f"essai_d8_{p}_v8.npz", e=droite.numpy().astype(np.uint16)[ordre], cellules=ordre)
    np.savez(but / "essai_surface.npz", matiere=np.array([0, 1, 1], np.uint16))
    for i in range(2):
        torch.manual_seed(i), torch.save({"poids": T.Trame().state_dict()}, tmp_path / f"g{i}.pt")
    return SimpleNamespace(pieces=tmp_path / "pieces", rasters=tmp_path / "rasters", tetes=[tmp_path / "g0.pt", tmp_path / "g1.pt"], sortie=tmp_path / "lu", dev="cpu", melange=False)


def test_decrire_range_chaque_piece_et_se_tait_quand_il_faut(tmp_path):
    a = pieces_et_rasters(tmp_path, (1.5, 3.0))
    _, K, lues, pures = T.decrire_un("essai", a)
    assert K == 2 and (lues == pures).all() and (lues > T.SURES).all()
    c, sure, nom = T.cote_des_pieces(a.sortie / "essai.npz")
    assert nom == T.empreinte([0, 1, 1]) and np.allclose(sure, 1) and np.allclose(c, c.T) and c[0, 1] < c[0, 0]
    seule = T.cote_des_pieces(a.sortie / "essai.npz", [0])[0] + T.cote_des_pieces(a.sortie / "essai.npz", [1])[0]
    assert np.allclose(seule / 2, c)
    b = pieces_et_rasters(tmp_path / "gros", (1.5, 3.0), mm=0.8)
    assert T.decrire_un("essai", b)[2].sum() == 0 and T.cote_des_pieces(b.sortie / "essai.npz")[1].max() == 0


def test_la_petite_fenetre_ne_parle_que_si_la_grande_se_tait(tmp_path):
    Z = np.zeros((3, 2, 1, 2), np.float32)
    Z[1, 0], Z[2, 1] = 1.0, 2.0  # la grande sépare la deuxième pièce de la première, la petite sépare la troisième des deux autres
    lues = np.array([[100, 100], [100, 100], [0, 100]], float)
    np.savez(tmp_path / "essai.npz", z=Z, lues=lues, pures=np.full((3, 2), 100.0), biais=np.full((2, 1), 1.0), pieces="x")
    c, sure, _ = T.cote_des_pieces(tmp_path / "essai.npz")
    assert np.allclose(sure, 1) and c[0, 1] == pytest.approx(-1) and c[0, 2] == c[1, 2] == pytest.approx(-7)


def test_le_temoin_garde_la_force_et_perd_le_motif(tmp_path):
    a = pieces_et_rasters(tmp_path, (1.5, 3.0))
    lues = T.decrire_un("essai", a)[2]
    vrai = T.cote_des_pieces(a.sortie / "essai.npz")[0]
    a.melange, a.sortie = True, tmp_path / "temoin"
    assert (T.decrire_un("essai", a)[2] == lues).all(), "ce qui se lit ne dépend pas du mélange"
    assert vrai[0, 1] < T.cote_des_pieces(a.sortie / "essai.npz")[0][0, 1]


def deux_pieces(tmp_path, cote, trame, lobe, pieces=(0, 1)):
    """Deux pièces au format de `labo.reunir`, et ce que `labo.trame` en dit."""
    from tests.test_reunir import BLANC, objet

    M = objet([lobe, lobe], [BLANC, BLANC], [[4, cote], [cote, 4]])
    Z = np.zeros((2, 2, 1, 3), np.float32)
    Z[1, :, 0, 0] = math.sqrt(2 - trame)
    np.savez(tmp_path / "essai.npz", z=Z, lues=np.full((2, 2), 100.0), pures=np.full((2, 2), 100.0), biais=np.full((2, 1), 2.0), pieces=T.empreinte(np.repeat(pieces, 50)))
    return M


def test_la_trame_separe_deux_tissus_et_ne_juge_pas_ce_qui_brille(tmp_path):
    from tests.test_reunir import LOBE, MAT

    M = deux_pieces(tmp_path, 1.0, -9.0, MAT)
    n = lambda M, p: len(np.unique(R.reunir(R.avec_trame(M, tmp_path, p), 0)))
    assert n(M, 0) == 1 and n(M, 0.5) == 2 and R.avec_trame(M, tmp_path, 0) is M
    assert R.avec_trame(M, tmp_path, 1)["T"][0, 1] == pytest.approx(1e4 * (1 + T.BORNES[0])), "bornée"
    assert R.avec_trame(M, tmp_path, 1)["T"][0, 0] == M["T"][0, 0]
    sans, avec = (R.avec_trame(M, tmp_path, 1, mates=x)["T"] for x in (0, 0.5))
    assert avec[0, 1] == pytest.approx(sans[0, 1] - 0.5 * M["n"][0] * M["n"][1]) and avec[0, 0] == sans[0, 0], "une preuve de plus entre deux pièces, pas dans une pièce"
    assert n(deux_pieces(tmp_path, 1.0, -9.0, LOBE), 1) == 1


def test_une_trame_semblable_ne_reunit_rien(tmp_path):
    from tests.test_reunir import MAT

    M = deux_pieces(tmp_path, -0.5, 2.0, MAT)
    assert T.cote_des_pieces(tmp_path / "essai.npz")[0][0, 1] == pytest.approx(2) and np.allclose(R.avec_trame(M, tmp_path, 1)["T"], M["T"])


def test_la_trame_d_un_autre_decoupage_est_refusee(tmp_path):
    from tests.test_reunir import MAT

    with pytest.raises(AssertionError, match="autres pièces"):
        R.avec_trame(deux_pieces(tmp_path, 1.0, -9.0, MAT, pieces=(1, 0)), tmp_path, 1)


def test_a_egalite_le_poids_le_plus_fort_l_emporte():
    A = np.zeros((2, 5, 3, 1, 4))
    A[..., 1], A[..., 2], A[..., 3] = 0.004, 0.006, 0.0005
    assert R.choisir(A)[3] == 2, "le dernier est trop loin du meilleur"
    A[..., 3] = 0.002
    assert R.choisir(A)[3] == 3
    G = {o: np.random.default_rng(i).random((3, len(R.NIVEAUX), len(R.CONTACTS), len(R.SEUILS), 4)) for i, o in enumerate(("a", "b", "d01_masque", "d02_theiere"))}
    J = R.juger(G)
    assert all(len(c.split()) == 4 for c in J["trame"]["choix"]) and J["contact"] == R.juger({o: x[..., 0] for o, x in G.items()})["contact"]


def test_straw_hat_ne_se_decrit_pas(tmp_path):
    with pytest.raises(AssertionError, match="straw_hat"):
        T.principal(["decrire", str(tmp_path), str(tmp_path), "--rasters", str(tmp_path), "--tetes", "t.pt", "--objets", "straw_hat"])


def test_deux_coloris_font_une_matiere(tmp_path):
    """E165 : t0 et t1 sont la même étoffe en deux couleurs. Leurs paquets font un couple de même matière, et un couple douteux ne compte d'aucun côté."""
    d = dossier_de_tissus(tmp_path, [1.5, 1.5, 2.5, 3.5])
    _, _, J, e = T.charger(d, ["vrais"], "cpu", {"series": [["t0", "t1"]], "douteux": [["t2", "t3"]]})
    assert e[0] == e[1] and len(set(e.tolist())) == 3 and J[2, 3] and not J[0, 1]
    i = torch.arange(4).repeat_interleave(T.PAQUET)
    _, meme, autre = T.couples(torch.zeros(len(i), 3), i, J, e)
    assert meme.sum() == 1 and meme[0, 1] and autre.sum() == 4 and not autre[2, 3]


def test_deux_lectures_se_pesent_par_leur_surete(tmp_path):
    """E182 : une lecture muette laisse parler l'autre, deux lectures sûres se moyennent, chacune bornée d'abord."""
    from tests.test_reunir import MAT

    (tmp_path / "a").mkdir()
    M = deux_pieces(tmp_path / "a", 1.0, -3.0, MAT)
    n = M["n"][0] * M["n"][1]
    seule = R.avec_trame(M, tmp_path / "a", 1)["T"][0, 1] - M["T"][0, 1]
    for nom, cote, sure in (("muette", -9.0, 0.0), ("sure", 5.0, 1.0)):
        (tmp_path / nom).mkdir()
        np.savez(tmp_path / nom / "essai.npz", cote=np.full((2, 2), cote), sure=np.full((2, 2), sure), pieces=T.empreinte(M["l"]))
    deux = lambda nom: R.avec_trame(M, f"{tmp_path / 'a'}+{tmp_path / nom}", 1)["T"][0, 1] - M["T"][0, 1]
    assert deux("muette") == pytest.approx(seule)
    with_, s = T.cote_des_pieces(tmp_path / "a" / "essai.npz")[:2]
    assert deux("sure") == pytest.approx(n * np.clip(with_[0, 1], *T.BORNES) * s[0, 1] / (s[0, 1] + 1) * max(s[0, 1], 1))
