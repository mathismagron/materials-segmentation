"""La porte d'E101, sur des cartes et des canaux fabriqués dont la réponse est connue. Aucune image."""

import numpy as np
import torch

from affinite_contexte.modele import N_ENTREE
from labo import inclinaison
from test_face import ecrire


def objet(dossier, rasters, nom, poses, fautes, graine=0, trace=False):
    """Une plaque de 100 x 60 points vue par `poses` poses, à deux matières. `fautes(cos)` : probabilité qu'un point change de matière.
    `trace` : les noms d'une scène tracée de contrôle, au lieu de ceux des photos."""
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
        cas = f"{nom}_{p}" if trace else f"{nom}_p{p:02d}_v8"
        torch.save({"x": k, "P": torch.as_tensor(P), "N": torch.tensor([[0, 0, 1.0]]).expand(len(P), 3)}, rasters / (f"{cas}.pt" if trace else f"{cas}__0.pt"))
        np.savez(dossier / f"{cas}.npz", tous=np.stack([e, e, 0 * e, 0 * e]).astype(np.uint8), decalages=np.array([0.0, 0.5, 1.0, 1.5]))
    return [f"{nom}_{p}" if trace else f"{nom}_p{p:02d}_v8" for p in range(poses)]


def test_la_porte_voit_un_desaccord_lie_a_l_inclinaison(tmp_path):
    for nom, trace in (("x_d8", False), ("90001", True)):
        for dossier, fautes in (("a", lambda c: 0.4 * (c < 0.5)), ("b", lambda c: 0.1 + 0 * c)):
            cas = objet(tmp_path / dossier / nom, tmp_path / "r", nom, 4, fautes, trace=trace)
            m = inclinaison.mesurer(inclinaison.couples([inclinaison.lire(tmp_path / dossier / nom, tmp_path / "r", c, 0.0) for c in cas]))
            assert m[0, 2] > 1.5 * m[0, 0] if dossier == "a" else m[0, 2] < 1.25 * m[0, 0]


def test_un_changement_de_numeros_n_est_pas_un_desaccord():
    a = np.array([0, 0, 1, 1, 2])
    assert (inclinaison.renommer(a, np.array([2, 2, 0, 0, 1])) == a).all()
    assert (inclinaison.renommer(np.zeros(5, int), a) == [0, 0, -1, -1, -1]).sum() >= 4  # une matière en trop est un désaccord


def test_deux_tissus():
    """Deux matières sur une plaque, vues sous trois inclinaisons. Le canal de `face` ne dit que la matière, celui de `texture` surtout l'inclinaison."""
    h = np.random.default_rng(0)
    y, x = np.mgrid[:40, :60]
    P = np.stack([x.ravel(), y.ravel(), 0 * x.ravel()], 1).astype(np.float32)
    e = (P[:, 0] > 30).astype(int)
    V = []
    for cos in (1.0, 0.8, 0.4):
        bruit = lambda: h.normal(0, 0.05, (len(P), 2))
        V.append({"P": P, "N": np.tile([0, 0, 1.0], (len(P), 1)), "e": e, "cos": np.full(len(P), cos), "face": e[:, None] + bruit(), "texture": 0.3 * e[:, None] + 3 * cos + bruit()})
    nb, m = inclinaison.tissus([(90000, V), (90001, V)], {90000: [0, 1], 90001: [0]})
    assert nb == 12 and m["face"][0] > 0.99 > m["texture"][0] + 0.2 and m["face"][1][2] < m["texture"][1][2]
    assert inclinaison.tissus([(90001, V)], {90001: [0]}) == (0, {})


def test_les_vues_de_controle(tmp_path):
    r, f = ecrire(tmp_path, [1, 90001])
    (n, V), = inclinaison.vues_de_controle(r, f)
    assert n == 90001 and len(V) == 3 and V[0]["face"].shape == (len(V[0]["P"]), 8) and V[0]["texture"].shape[1] == 6
