import io
import json

import numpy as np
import pytest
import torch
from PIL import Image

from labo import confrontation as cf
from labo.tete_fine import Fine, transformer
from labo.visuel import aire


def table(scenes=6, par=60, graine=0):
    """Des scènes à trois matières : la couleur ne dit rien, le reflet dit tout."""
    h, L = np.random.default_rng(graine), []
    for s in range(scenes):
        types = h.permutation(4)[:3]
        for m in range(3):
            n = par
            X = h.normal(0, 0.3, (n, cf.LARGEUR)).astype(np.float32)
            X[:, cf.OU["reflet"]] += np.outer(np.ones(n), np.cos(np.arange(cf.LARGES["reflet"]) * (types[m] + 1))) * 1.5
            X[:, cf.OU["geo"]] = [0.8, 0, 0, 1, 1]
            L.append({"X": X, "z": h.normal(0, 0.4, (n, 32)), "couleur": h.normal(-1, 0.5, (n, 3)), "matiere": np.full(n, m + 1), "morceau": np.repeat([2 * m + 1, 2 * m + 2], n // 2),
                      "lieu": h.normal(0, 10, (n, 3)), "scene": np.full(n, s), "vue": np.tile([2 * s, 2 * s + 1], n // 2)})
    T = {c: np.concatenate([x[c] for x in L]) for c in L[0]}
    return T.pop("X"), T


def test_la_fenetre_de_relief_a_un_pas_fixe_en_mm():
    """Une même trame photographiée deux fois plus fin donne la même fenêtre, et un pixel sans mesure donne zéro."""
    def lire(mm):
        n = int(40 / mm)
        u = (torch.arange(n) + 0.5) * mm
        R = torch.zeros(6, n, n)
        R[0], R[1], R[5] = torch.sin(u)[None], 0.5 * torch.cos(u)[:, None], 1
        R[5, :, : int(5 / mm)] = 0
        p = torch.tensor([20.0, 13.0, 1.0]) / mm
        return cf.fenetres_de_relief(R, mm, torch.full((3,), 20.0) / mm, p)
    a, b = lire(0.1), lire(0.2)
    assert a.shape == (3, cf.LARGES["relief"]) and torch.allclose(a, b, atol=0.03)
    assert a[0].abs().max() > 0.5 and (a[2] == 0).all()
    k = cf.FENETRE // 2
    assert abs(float(a[0, k * cf.FENETRE + k]) - np.sin(20)) < 0.01


def test_chaque_emplacement_sait_de_quel_pixel_il_vient(tmp_path):
    """Après cadrage, miroir et changement d'échelle, le numéro du pixel ramène à la bonne matière."""
    m = np.zeros((200, 260), np.uint8)
    m[20:180, 20:130], m[20:180, 130:240], m[30:60, 40:60] = 1, 2, 3
    d, x = {}, np.random.default_rng(0).integers(60, 200, (*m.shape, 3)).astype(np.uint8)
    for i in range(6):
        t = io.BytesIO()
        Image.fromarray(x).save(t, "JPEG", quality=95)
        d[f"i{i}"] = np.frombuffer(t.getvalue(), np.uint8)
    (tmp_path / "lot/lampes").mkdir(parents=True)
    f = tmp_path / "lot/lampes/00001_0.npz"
    np.savez_compressed(f, m=m, pas=np.float32(0.3), **d)
    for g in range(4):
        i, ex, pieces, plus = cf.Vues([{"fichier": str(f), "metaux": []}], g)[0]
        toile, base, e, q, _, _ = transformer(ex, 256, "cpu", 1.0, 1.0)
        ici = e > 0
        assert plus is None and len(toile) == 5 and base.tolist() == [True] + 4 * [False]
        assert (torch.from_numpy(m.astype(int)).flatten()[q[ici] - 1] == e[ici]).all() and (pieces[q[ici] - 1] > 0).all()
        assert (toile[0][:, ::2, ::2][:, ~ici].float().std() < 40)


def test_l_ecoute_lit_au_bon_endroit():
    torch.manual_seed(0)
    tete = Fine([8]).eval()
    ecoute = cf.Ecoute(tete)
    with torch.no_grad():
        z = tete([torch.randn(2, 8, 4, 4)], torch.randint(0, 255, (2, 3, 64, 64), dtype=torch.uint8), torch.tensor([True, False]))
    y, x = torch.tensor([1.0, 33.0, 63.0]), torch.tensor([1.0, 5.0, 63.0])
    c = ecoute.aux(y, x)
    assert z.shape == (32, 32, 32) and c.shape == (3, 704)
    assert torch.equal(c[1, :64], ecoute.cartes["fin"][:, 16, 2]) and torch.equal(c[1, 64:192], ecoute.cartes["moyen"][:, 8, 1]) and torch.equal(c[1, 192:], ecoute.cartes["large"][:, 2, 0])


def test_les_couples_disent_vrai_et_le_contexte_vient_d_ailleurs():
    _, T = table()
    B = cf.banque(T, 3.5)
    e, s = T["matiere"][B["ou"]], T["scene"][B["ou"]]
    assert B["meme"].mean() == 0.5 and len(B["meme"]) >= 60
    assert (s == s[:, :1, :1]).all()
    assert (np.ptp(e[:, :2], axis=2) == 0).all() and ((e[:, 0, 0] == e[:, 1, 0]) == B["meme"]).all()
    for a, b, c in B["ou"]:
        assert not set(a) & set(b) and not set(c) & (set(a) | set(b))
    w = cf.priorite(B)
    assert abs(w[B["meme"]].sum() - 0.5) < 1e-6


def test_ni_le_contexte_ni_la_couleur_ne_trahissent_la_reponse():
    """Deux couples jumeaux partagent leur premier groupe et leur contexte, et l'écart de couleur, qui sépare franchement les matières ici, ne dit rien une fois pesé."""
    h, (_, T) = np.random.default_rng(1), table(80)
    T["couleur"] = np.c_[T["matiere"], T["matiere"], T["matiere"]] * 0.35 + h.normal(0, 0.3, T["couleur"].shape)
    B = cf.banque(T, 3.5)
    y, ou = B["meme"], B["ou"]
    assert y[::2].all() and not y[1::2].any() and (ou[::2, 2] == ou[1::2, 2]).all()
    m = T["matiere"][ou]
    assert (m[::2, 0, 0] == m[1::2, 0, 0]).all()
    presence = lambda j: (m[:, 2] == m[:, j, :1]).any(1)
    assert abs(presence(0)[y].mean() - presence(0)[~y].mean()) < 0.02 and abs(presence(1)[y].mean() - presence(1)[~y].mean()) < 0.1
    assert cf.aire_pesee(-B["ecart"], y) > 0.6 and abs(cf.aire_pesee(-B["ecart"], y, cf.priorite(B)) - 0.5) < 0.04


def test_les_deux_matieres_d_une_paire_sont_coupees_pareil():
    _, T = table(1, par=60)
    X, Y = (np.flatnonzero(T["matiere"] == m) for m in (1, 2))
    sens = np.array([1.0, 0, 0]), np.array([1, 0])
    for facon in cf.FACONS:
        for a, b, c in (cf.couper(i, T, facon, sens, np.random.default_rng(0)) for i in (X, Y)):
            assert not set(a) & set(b) and not set(c) & (set(a) | set(b)) and len(a) + len(b) + len(c) == 60
            if facon == "vue":
                assert (T["vue"][a] == 1).all() and (T["vue"][b] == 0).all()
            if facon == "lieu":
                assert T["lieu"][a, 0].max() <= T["lieu"][b, 0].min()


def test_le_choix_des_vues_ecarte_la_reserve_avec_ses_poses():
    L = [{"fichier": f"/s/scenes/{l}/lampes/{n:05d}_{p}.npz", "matieres": 1 + (n % 5 > 0), "pixels": 20_000} for l in ("vR3", "vS1", "vA1") for n in range(1, 40) for p in (0, 3, 7)]
    r = cf.choisir_vues(L, ["/s/scenes/vR3/lampes/00007_3.npz"], "vR3:2,vS1:1", 60)
    lus = [cf.cle_de(x["fichier"]) for x in r]
    assert ("vR3", "00007") not in lus and {k[0] for k in lus} == {"vR3", "vS1"} and max(map(lus.count, lus)) == 2
    assert all(int(k[1]) % 5 for k in lus) and 58 <= len(r) <= 62
    for o in ("e03_x", "obj_16_friends_cup", "obj_18_fabric_hat", "straw_hat"):
        with pytest.raises(AssertionError):
            cf.ouvert(o)


def test_la_cote_ne_depend_pas_de_l_ordre():
    torch.manual_seed(0)
    m = cf.Confronter().eval()
    A, B, C = torch.randn(3, 2, 10, cf.LARGEUR)
    assert torch.allclose(m(A, B, C), m(B, A, C), atol=1e-5) and not torch.allclose(m(A, B, C), m(A, A, C), atol=1e-4)
    i = torch.randperm(10)
    assert torch.allclose(m(A, B, C), m(A[:, i], B, C[:, i]), atol=1e-5)


def test_le_modele_apprend_le_reflet_et_le_temoin_n_y_voit_rien(tmp_path):
    for sorte, graine, scenes in (("a", 0, 30), ("c", 9, 12)):
        X, T = table(scenes, graine=graine)
        np.savez(tmp_path / f"{sorte}_000000.npz", X=X.astype(np.float16), biais=np.float32(3.5), **T)
    cf.principal(["apprendre", str(tmp_path), str(tmp_path / "m"), "--bras", "c1,t1", "--pas", "80", "--lot", "24", "--taux", "1e-3", "--tous_les", "80", "--dev", "cpu"])
    R = json.loads((tmp_path / "m/controle.json").read_text())
    assert R["c1"]["aire"] > 0.9 and R["t1"]["aire"] < 0.7
    assert cf.ouvrir(tmp_path / "m/t1.pt", "cpu").temoin


def objet(K=8, graine=0):
    """Huit pièces, deux matières. La somme est sûre dans chaque moitié de matière, et hésite ailleurs."""
    h, l = np.random.default_rng(graine), np.repeat(np.arange(K), 50)
    c = np.full((K, K), 0.7)
    for i in range(K):
        for j in range(K):
            if i // 2 == j // 2:
                c[i, j] = 5
    n = np.full(K, 10.0)
    M = {"objet": "essai", "T": c * 100, "n": n, "bord": np.zeros((K, K)), "l": l}
    p = np.repeat(np.arange(K), 20)
    X = h.normal(size=(len(p), cf.LARGEUR)).astype(np.float16)
    J = {"X": X, "z": np.zeros((len(p), 32), np.float16), "couleur": np.zeros((len(p), 3), np.float16), "piece": p, "vue": np.tile(np.arange(4), len(p) // 4), "biais": 3.5}
    return M, J


def test_la_lecture_se_branche_sur_la_reunion(tmp_path):
    from labo.reunir import avec_plus
    from labo.trame import empreinte

    M, J = objet()
    r = cf.lire_objet(M, J, [cf.Confronter().eval()], tirages=1)
    assert len(r["somme_g"]) == 4 and np.allclose(r["cote"], r["cote"].T)
    dedans = r["groupe"][:, None] == r["groupe"]
    assert (r["sure"][dedans] == 0).all() and (r["sure"][~dedans] == 1).all()
    np.savez(tmp_path / "essai.npz", **r, pieces=empreinte(M["l"]))
    N = avec_plus(M, tmp_path, 0.5)
    assert np.allclose(N["T"] - M["T"], 0.5 * r["cote"] * r["sure"] * 100)
    M["T"] = np.where(M["T"] < 100, -900.0, M["T"])  # loin du seuil : la cote se tait
    assert not cf.lire_objet(M, J, [cf.Confronter().eval()], tirages=1)["sure"].any()


def test_le_juge_choisit_le_poids_sans_l_objet(tmp_path):
    h = np.random.default_rng(0)
    s, y = h.normal(size=300), h.random(300) < 0.4
    assert abs(cf.aire_pesee(s, y) - aire(-s[y], -s[~y])) < 1e-9
    W = {}
    for k in range(5):
        G = 16
        v = np.arange(G) % 3 + 1
        meme = v[:, None] == v
        S = np.where(meme, 0.7, 0.5) + 0.6 * h.normal(size=(G, G))
        c = np.where(meme, 1.0, -1.0) + 0.5 * h.normal(size=(G, G))
        S, c = (S + S.T) / 2, (c + c.T) / 2
        np.savez(tmp_path / f"o{k}.npz", cote_g=c, sure_g=1 - np.eye(G), somme_g=S, p9_g=S - 0.6, groupe=np.arange(G), points=np.full(G, 5.0), seuil=0.6)
        W[f"o{k}"] = {str(i): int(x) for i, x in enumerate(v)}
    (tmp_path / "v.json").write_text(json.dumps(W))
    cf.principal(["juger", str(tmp_path / "v.json"), "--avis", f"bon={tmp_path}", "--json", str(tmp_path / "r.json")])
    r = json.loads((tmp_path / "r.json").read_text())["bon"]
    assert r["somme_avis"] > 0.95 > 0.8 > r["somme"] and r["poids"] > 0 and r["reparees"] > r["abimees"]
    assert abs(r["somme_p9"] - r["somme"]) < 0.02 and r["gains"]["somme et P9"][1] > 0.1


def test_les_places_restent_loin_des_bords():
    cellules = np.arange(20 * 20)
    piece = (cellules % 20 >= 10).astype(int)
    i = cf.places_d_une_vue(piece, cellules, (20, 20, 2), 8, np.random.default_rng(0))
    assert np.bincount(piece[i]).tolist() == [8, 8] and not np.isin(cellules[i] % 20, (0, 9, 10, 19)).any()
