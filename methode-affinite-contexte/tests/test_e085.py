"""La porte et le jugement d'E085, sur des cartes fabriquées dont la réponse est connue."""

import numpy as np
import pytest
import torch

from affinite_contexte.modele import N_ENTREE
from labo import comparer_bras as cb
from labo import inclinaison


def objet(dossier, rasters, nom, poses, fautes, graine=0, colonne=None):
    """Une plaque de 100 x 60 points vue par `poses` poses, à deux matières. `fautes(cos)` : probabilité qu'un point change de matière."""
    h = np.random.default_rng(graine)
    y, x = np.mgrid[:60, :100]
    P = np.stack([x.ravel(), y.ravel(), 0 * x.ravel()], 1).astype(np.float32)
    for lot in (dossier, rasters):
        lot.mkdir(parents=True, exist_ok=True)
    for p in range(poses):
        cos = np.clip(0.3 + 0.7 * np.abs(np.sin(P[:, 0] / 100 * 3 + p)), 0, 1)
        e = (P[:, 0] > 50).astype(int) ^ (h.random(len(P)) < fautes(cos))
        e = 1 - e if p % 2 else e  # les numéros n'ont pas de sens commun d'une pose à l'autre
        k = torch.as_tensor(h.normal(size=(N_ENTREE, len(P)))).float()
        k[inclinaison.I_COS] = torch.as_tensor(cos)
        if colonne is not None:
            k[colonne] = torch.as_tensor(3 * cos)
        torch.save({"x": k, "P": torch.as_tensor(P), "N": torch.tensor([[0, 0, 1.0]]).expand(len(P), 3)}, rasters / f"{nom}_p{p:02d}_v8__0.pt")
        np.savez(dossier / f"{nom}_p{p:02d}_v8.npz", tous=np.stack([e, e, 0 * e, 0 * e]).astype(np.uint8), decalages=np.array([0.0, 0.5, 1.0, 1.5]))


def test_la_porte_voit_un_desaccord_lie_a_l_inclinaison(tmp_path):
    cas = [f"x_d8_p{p:02d}_v8" for p in range(4)]
    objet(tmp_path / "a", tmp_path / "r", "x_d8", 4, lambda c: 0.4 * (c < 0.5))
    m = inclinaison.mesurer(inclinaison.couples([inclinaison.lire(tmp_path / "a", tmp_path / "r", c, 0.0) for c in cas]))
    assert m[0, 2] > 1.5 * m[0, 0]
    objet(tmp_path / "b", tmp_path / "r", "x_d8", 4, lambda c: 0.1 + 0 * c)
    m = inclinaison.mesurer(inclinaison.couples([inclinaison.lire(tmp_path / "b", tmp_path / "r", c, 0.0) for c in cas]))
    assert m[0, 2] < 1.25 * m[0, 0]


def test_un_changement_de_numeros_n_est_pas_un_desaccord():
    a = np.array([0, 0, 1, 1, 2])
    assert (inclinaison.renommer(a, np.array([2, 2, 0, 0, 1])) == a).all()
    assert (inclinaison.renommer(np.zeros(5, int), a) == [0, 0, -1, -1, -1]).sum() >= 4  # une matière en trop est un désaccord


def test_les_accords_et_l_ecart_apparie(tmp_path):
    objet(tmp_path / "t", tmp_path / "r", "sneakers_d4", 3, lambda c: 0.2 + 0 * c)
    objet(tmp_path / "b", tmp_path / "r", "sneakers_d4", 3, lambda c: 0.02 + 0 * c)
    t, b = (cb.accords(cb.cartes(tmp_path / x, 0), tmp_path / "r")["sneakers"] for x in "tb")
    assert b[0] > t[0] + 0.3 and b[1] == t[1] == 2
    assert np.allclose(cb.ecart({"a": [0.1, 0.3], "b": [0.2]}), (0.2, 0.2, 0.2))
    with pytest.raises(AssertionError):
        cb.grouper([({"a": 1.0}, {"b": 1.0})], str)


def test_le_decalage_suit_la_regle_de_la_branche():
    dec = [0.0, 0.5, 1.0, 1.5]
    assert cb.choisir({"a": [0.7, 0.796, 0.8, 0.6]}, dec) == 1 and cb.choisir({"a": [0.7, 0.79, 0.8, 0.6]}, dec) == 2


def test_la_regle_ecrite_avant_le_calcul():
    bon = {"controle": (0.0, -0.01, 0.01), "accord": (0.05, 0.01, 0.09), "accord_par_graine": [0.04, 0.06], "coupes": 0, "unis_lus": 7, "matieres": 0.2, "dev2_sans_d02": (0.0, -0.02, 0.02)}
    assert cb.juger(bon) == "GARDÉ" and cb.juger(bon | {"unis_lus": 0}).startswith("INCOMPLET")
    assert cb.juger({k: v for k, v in bon.items() if k != "dev2_sans_d02"}).startswith("GARDÉ sous réserve")
    assert cb.juger(bon | {"coupes": 1}).startswith("REJETÉ") and cb.juger(bon | {"controle": (-0.02, -0.03, 0)}).startswith("REJETÉ")
    assert cb.juger(bon | {"dev2_sans_d02": (-0.02, -0.05, 0.01)}).startswith("REJETÉ")
    assert cb.juger(bon | {"accord": (0.05, -0.01, 0.1)}) == "RÉFUTÉ" and cb.juger(bon | {"accord_par_graine": [0.12, -0.02]}) == "RÉFUTÉ"
    assert cb.juger(bon | {"matieres": -1.5}) == "RÉFUTÉ"  # des cartes d'une seule matière sont toujours d'accord entre elles
    assert cb.juger(bon | {"accord": (0.0, -0.1, 0.1), "dev2_sans_d02": (0.03, 0.0, 0.06)}).startswith("À REFAIRE")


def test_le_jugement_en_deux_temps(tmp_path, monkeypatch):
    """La machine de calcul juge sans vérité, le PC ajoute `dev2`. Le bras est meilleur partout ici : il doit être gardé."""
    from PIL import Image

    L, r, base = tmp_path / "lectures", tmp_path / "refs", tmp_path / "donnees/dev2-affinite"
    for nom, faute in (("N", 0.15), ("B41", 0.01)):
        (L / "controle" / nom).mkdir(parents=True)
        h = np.random.default_rng(1)
        for s in range(8):
            vrai = h.integers(0, 2, 500)
            e = vrai ^ (h.random(500) < faute)
            np.savez(L / "controle" / nom / f"9000{s}_0.npz", vrai=vrai, tous=np.stack([e, 0 * e]), decalages=[0.0, 1.0])
        for o in ("sneakers_d4", "moka_pot_d8", "rock_d8"):
            objet(L / "reel" / nom, r, o, 3, lambda c: (0 if o == "rock_d8" else faute) + 0 * c)
        for f in (L / "reel" / nom).glob("rock*"):
            with np.load(f) as z:
                np.savez(f, tous=0 * z["tous"], decalages=z["decalages"])
        for o in ("d02_theiere", "d10_manette"):
            objet(L / "dev2" / nom, r, f"{o}_d8", 3, lambda c: faute + 0 * c)
            vrai = np.tile(np.where(np.arange(100) > 50, 2, 1), (60, 1)).astype(np.uint8)
            for p in range(3):
                f = L / "dev2" / nom / f"{o}_d8_p{p:02d}_v8.npz"
                with np.load(f) as z:
                    np.savez(f, **{k: z[k] for k in z.files}, forme=[60, 100, 1], origine=[0, 0], cellules=np.arange(6000))
                (base / o / f"verite/pose_{p:02d}").mkdir(parents=True, exist_ok=True), (base / o / "mvps/d8/masks").mkdir(parents=True, exist_ok=True)
                Image.fromarray(vrai).save(base / o / f"verite/pose_{p:02d}/materiau.png")
                Image.fromarray(np.full((60, 100), 255, np.uint8)).save(base / o / f"mvps/d8/masks/pose_{p:02d}.png")
    monkeypatch.setenv("MATERIALS_SEG_DATA", str(tmp_path / "donnees"))
    j = cb.sans_verite(L, [["N", "B41"]], r)
    assert j["controle"][0] > 0.2 and j["accord"][0] > 0.2 and j["coupes"] == 0 and set(j["accords"]["N"]) == {"sneakers", "moka_pot", "d02_theiere", "d10_manette"}
    assert cb.juger(j) == "GARDÉ sous réserve de dev2"
    j = cb.avec_dev2(L, j)
    assert j["notes_dev2"]["B41"]["d10_manette"] > 0.9 and j["dev2_sans_d02"][0] > 0.2 and cb.juger(j) == "GARDÉ"
