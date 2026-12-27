"""`labo.surface2` sur un objet fabriqué (une sphère à deux matières, six poses) et un petit réseau tiré au hasard : les formes et les calculs."""

from concurrent.futures import Future

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from labo import surface2 as S2
from labo.multi import ReseauCadres
from labo.surface2_apprendre import tirer_paires
from labo.surface2_noter import majorite, noter_cas
from affinite_contexte.modele import N_ENTREE


def _pose(k, K=6, cote=64):
    """Sphère de rayon 50 vue en projection orthogonale depuis l'azimut `k`."""
    a = 2 * np.pi * k / K
    avant = np.array([np.cos(a), np.sin(a), 0.0])
    droite, haut = np.array([-np.sin(a), np.cos(a), 0.0]), np.array([0.0, 0.0, 1.0])
    u = (np.arange(cote) + 0.5) / cote * 2 - 1
    x, y = np.meshgrid(u, -u)
    m = x**2 + y**2 < 0.95
    z = np.sqrt(1 - x[m] ** 2 - y[m] ** 2)
    N = x[m][:, None] * droite + y[m][:, None] * haut + z[:, None] * avant
    masque = torch.as_tensor(m)
    g = torch.Generator().manual_seed(k)
    canaux = torch.rand(N_ENTREE, int(m.sum()), generator=g)
    canaux[110] = torch.as_tensor(z, dtype=torch.float32)
    return {"x": canaux.half(), "relief": torch.rand(6, int(m.sum()), generator=g).half(), "q": 1, "masque": masque, "masque_px": masque.clone(),
            "P": torch.as_tensor(50 * N, dtype=torch.float32), "N": torch.as_tensor(N, dtype=torch.float32), "e": torch.as_tensor((N[:, 2] > 0).astype(np.int8))}


class Ici:
    def submit(self, f, *a):
        r = Future()
        r.set_result(f(*a))
        return r


@pytest.fixture(scope="module")
def objet(tmp_path_factory):
    d = tmp_path_factory.mktemp("rasters")
    for k in range(6):
        torch.save(_pose(k), d / f"96000_{k}.pt")
    torch.manual_seed(0)
    res = ReseauCadres(c1=16, c2=24, d=48, couches=2, tetes=2, dim_z=8, c_relief=8, globales=1).eval()
    cas = S2.objets_de(d)["96000"]
    o = S2.Objet([c for c, _ in cas], [f for _, f in cas], torch.device("cpu"), points=600)
    o.nom = "96000"
    with torch.no_grad():
        S2.lire_vues(o, [res], 2, Ici())
    return d, o, res


def test_points_et_correspondances(objet):
    _, o, _ = objet
    assert o.K == 6 and 500 < o.L <= 600 and o.idx.shape == (o.L, 6)
    assert (o.idx[np.arange(o.L), o.pose] == o.cel).all()
    for j in range(6):
        v = np.flatnonzero(o.idx[:, j] >= 0)
        assert np.linalg.norm(o.P[j][o.idx[v, j]] - o.pP[v], axis=1).max() < 2.5 * o.pas[j]
    assert (o.idx >= 0).sum(1).mean() > 1.5  # les poses voisines se recouvrent
    assert o.sv.shape == (6, o.L, o.L) and torch.equal(o.sv[0], o.sv[0].T)


def test_reductions_contre_numpy():
    g = torch.Generator().manual_seed(0)
    T = torch.randn(9, 4, 5, generator=g)
    T[torch.rand(9, 4, 5, generator=g) < 0.3] = torch.nan
    T[:, 0, 0] = torch.nan
    for quoi in ("med", "bas", "tronq"):
        s = S2.ordonner(T, quoi)
        for i in range(4):
            for j in range(5):
                v = np.sort(T[:, i, j][~T[:, i, j].isnan()].numpy())
                if not len(v):
                    assert s[i, j] == 0
                    continue
                b = int(0.2 * len(v))
                attendu = {"med": np.median(v), "bas": np.quantile(v, 0.25), "tronq": v[b:len(v) - b].mean()}[quoi]
                assert float(s[i, j]) == pytest.approx(attendu, abs=1e-5), (quoi, len(v))


def test_paquets_couvrent_et_se_recouvrent():
    h = np.random.default_rng(0).random((24, 24))
    p = S2.paquets(h + h.T, 8)
    compte = np.bincount(np.concatenate(p), minlength=24)
    assert all(len(set(x)) == 8 for x in p) and (compte == 2).all()
    assert S2.paquets(h, 30) == [list(range(24))]


def test_jointe_par_paires_contre_la_somme_directe(objet):
    _, o, res = objet
    with torch.no_grad():
        S, ok = S2.joint(o, [res], 2, paires=True)
        (z, biais), = S2.lire_paquet(o, [res], 2, list(range(6)))
    i, j = 3, int(torch.nonzero(ok[3])[-1])
    a, b = np.flatnonzero(o.idx[i] >= 0), np.flatnonzero(o.idx[j] >= 0)
    direct = np.mean([np.clip(np.mean([biais[t] - float(((z[x, t, i] - z[y, t, j]) ** 2).sum()) for x in a for y in b]), -8, 8) for t in range(2)])
    assert float(S[i, j]) == pytest.approx(direct, abs=1e-3)


def test_chaque_approche_rend_une_partition_et_des_cartes(objet, tmp_path):
    d, o, res = objet
    torch.manual_seed(1)
    agr = S2.Agregateur(d=16, joint=True).eval()
    tout = S2.approches([res], 2, [("a5", agr)])
    with torch.no_grad():
        for nom, f in tout.items():
            S, ok = f(o)
            assert S.shape == (o.L, o.L) and torch.isfinite(S).all() and torch.allclose(S, S.T, atol=1e-4), nom
        S2.ecrire(tmp_path / "vue", o, [v["cartes"].astype(np.uint8) for v in o.vues])
        for nom in ("a1", "a3g4", "a5"):
            S2.traiter(o, nom, S2.lancer(o, tout[nom], Ici() if nom == "a1" else None)(), tmp_path)
    for c, f in S2.objets_de(d)["96000"]:
        with np.load(tmp_path / "a1" / f"{c}.npz") as z:
            assert z["tous"].shape == (len(S2.DECALAGES), len(torch.load(f, weights_only=False)["P"]))
    with np.load(tmp_path / "a1" / "96000_surface.npz") as z:
        assert z["matiere"].shape == (len(S2.DECALAGES), o.L) and z["idx"].shape == (o.L, 6)
    vrai = np.array([int(torch.load(S2.objets_de(d)["96000"][k][1], weights_only=False)["e"][c]) for k, c in zip(o.pose, o.cel)])
    a, b, meme, faux = majorite(o.cas, tmp_path / "vue", o.idx, vrai, 0.5)
    assert len(a) > 1000 and faux.shape == meme.shape


def test_a1_moyenne_pesee(objet):
    _, o, _ = objet
    S, ok = S2.a1(o)
    i, j = 5, int(torch.nonzero(ok[5])[-1])
    vues = np.flatnonzero((o.idx[i] >= 0) & (o.idx[j] >= 0))
    w = [float(S2.poids_cos(o)[i, k] * S2.poids_cos(o)[j, k]) for k in vues]
    attendu = sum(x * float(o.sv[k, i, j]) for x, k in zip(w, vues)) / sum(w)
    assert float(S[i, j]) == pytest.approx(attendu, abs=1e-4)


def test_agregateur_sans_ordre_entre_les_poses():
    torch.manual_seed(0)
    m = S2.Agregateur(d=16).eval()
    for p in m.psi[-1].parameters():
        torch.nn.init.normal_(p)
    g = torch.Generator().manual_seed(0)
    s, vu = 8 * torch.rand(20, 7, generator=g) - 4, torch.rand(20, 7, generator=g) < 0.7
    ii, ij, geo = torch.rand(20, 7, S2.N_INFO, generator=g), torch.rand(20, 7, S2.N_INFO, generator=g), torch.rand(20, 2, generator=g)
    p = torch.randperm(7, generator=g)
    with torch.no_grad():
        a = m(s * vu, vu, ii, ij, geo)
        assert torch.allclose(a, m((s * vu)[:, p], vu[:, p], ii[:, p], ij[:, p], geo), atol=1e-4)
        assert torch.allclose(a, m(s * vu, vu, ij, ii, geo), atol=1e-4)  # les deux points jouent le même rôle
        assert torch.allclose(a, m(torch.where(vu, s, 3.0) * vu, vu, ii, ij, geo), atol=1e-4)


def test_paires_de_l_agregateur(objet):
    _, o, _ = objet
    e = torch.as_tensor(o.pN[:, 2] > 0).long()
    i, j, meme, pese = tirer_paires(o, e, 400, torch.Generator().manual_seed(0))
    assert len(i) > 300 and 0.4 < float(meme.float().mean()) < 0.6 and bool((o.vu[i] & o.vu[j]).any(1).all())


def test_note_d_un_cas():
    vrai = np.array([0, 0, 1, 1, -1])
    s, K = noter_cas(np.array([[0, 0, 1, 1, 0], [0, 0, 0, 0, 0]]), vrai)
    assert K == 2 and s[0] == (1.0, 2) and s[1] == (0.0, 1)
    assert noter_cas(np.array([[0, 0, 0]]), np.array([3, 3, 3]))[0] == [(1.0, 1)]


def test_cotes_seules_comme_pose_par_pose(objet):
    """Les poses lues en un lot, chacune seule, donnent les log-cotes de `lire_vues`."""
    _, o, res = objet
    avant = o.sv.clone()
    with torch.no_grad():
        S2.cotes_seules(o, [res], 2, paquet=4)
    neuf, o.sv = o.sv, avant
    assert torch.allclose(neuf.float(), avant.float(), atol=0.05)


def test_lecture_gardee_et_reprise(objet, tmp_path):
    _, o, res = objet
    with torch.no_grad():
        S, _ = S2.joint(o, [res], 2)
        a, _ = S2.a1(o)
        S2.garder_lecture(tmp_path / "l.pt", o, [res], 2)
        o.joint, o.sv = {}, None
        S2.reprendre_lecture(tmp_path / "l.pt", o, [res], 2)
        assert torch.allclose(S2.a1(o)[0], a) and torch.allclose(S2.joint(o, [res], 2)[0], S, atol=0.1)


def test_lecture_par_un_reseau_ordinaire_et_melange(objet, tmp_path):
    """Un réseau sans couches globales se lit en `e045`, et le mélange de deux ensembles écrit ses cartes."""
    from types import SimpleNamespace

    from affinite_contexte.modele import Reseau
    from labo import surface2_mel as M

    d, o, res = objet
    torch.manual_seed(2)
    seul = Reseau(c1=16, c2=24, d=48, couches=2, tetes=2, dim_z=8, c_relief=8).eval()
    assert S2.genre_de(seul) == "e045" and S2.genre_de(res) == "cadres"
    avant = o.sv, o.vues
    with torch.no_grad():
        S2.lire_vues(o, [seul], 2, Ici())
    S, ok = S2.a1(o)
    assert len(o.vues) == 6 and torch.isfinite(S).all() and len(o.vues[0]["cartes"][0]) == len(o.P[0])
    o.sv, o.vues = avant
    (tmp_path / "lu").mkdir()
    n = {"S": S2.a1(o)[0].half(), "ok": S2.a1(o)[1], "vues": o.vues}
    torch.save({k: getattr(o, k) for k in M.CHAMPS} | {"nn2": n, "t13": {"S": S.half(), "ok": ok, "vues": o.vues}}, tmp_path / "lu" / "96000.pt")
    M.melanger(SimpleNamespace(sortie=tmp_path, cales="0.5,0.0", fils=2))
    assert all((tmp_path / x / "96000_surface.npz").exists() for x in ("a1", "t13", "mel50"))


def test_niveau_lu_sur_l_objet(objet, tmp_path):
    """Les moitiés sont disjointes, la visibilité revient, les règles rendent un niveau ou rien, et la carte auto s'écrit."""
    _, o, _ = objet
    avant = o.vu.clone()
    et = S2.etudier(o, S2.a1, None, tirages=2)
    assert torch.equal(o.vu, avant) and et["plein"].shape == (len(S2.NIVEAUX_AUTO), o.L) and len(et["moities"]) == 2
    s = S2.stabilite(et)
    assert len(s) == len(S2.NIVEAUX_AUTO) and bool((s[~np.isnan(s)] <= 1).all())
    assert S2.NIVEAUX_AUTO[S2.regle(et, "fixe", {"niveau": 0.5})] == 0.5
    faux = {"niveaux": S2.NIVEAUX_AUTO, "plein": np.zeros_like(et["plein"])}
    faux["plein"][3:9, :10] = 1
    s2 = np.where(faux["plein"].max(1) > 0, 0.4, np.nan)
    s2[6] = 0.9
    assert S2.regle(faux, "stable", {"tau": 0.5, "rappel": 0.0, "centre": 0.0}, s2) == 6
    assert S2.regle(faux, "stable", {"tau": 0.95, "rappel": 0.0, "centre": 0.0}, s2) is None
    assert S2.regle(faux, "separe", {"tau": 0.3, "part": 0.4}, s2) == 3
    assert S2.regle(faux, "plateau", {"long": 3}) == 6 and S2.regle(faux, "plateau", {"long": 7}) is None
    assert S2.au_niveau(faux, None).max() == 0
    matiere = np.stack([et["plein"][0], S2.au_niveau(et, None)])
    S2.traiter(o, "a1", matiere, tmp_path, (-2.0, S2.AUTO), 1)
    with np.load(tmp_path / "a1" / f"{o.cas[0]}.npz") as z:
        assert z["e"].max() == 0 and list(z["decalages"]) == [-2.0, S2.AUTO]
