"""Les règles de réunion : jamais décroissantes, et l'asymétrie se paie quand les juges se taisent au lieu de se tromper."""

import pytest
import torch

from labo.reel import regle as R


@pytest.mark.parametrize("nom", ["somme", "et", "produit", "monotone"])
def test_un_avis_plus_favorable_ne_fait_jamais_baisser(nom):
    p = R.parametres(nom, 3)
    X = 4 * torch.randn(500, 3, dtype=torch.double, generator=torch.Generator().manual_seed(0))
    s = R.appliquer(nom, p, X)
    for j in range(3):
        Y = X.clone()
        Y[:, j] += 0.5
        assert (R.appliquer(nom, p, Y) >= s - 1e-9).all()


def objet(graine, n=3000):
    """Deux juges. Entre deux matières, un seul des deux voit la différence, au hasard. L'autre dit « même », comme d'habitude."""
    g = torch.Generator().manual_seed(graine)
    y = (torch.rand(n, generator=g) < 0.5).double()
    X = 2 + torch.randn(n, 2, generator=g, dtype=torch.double)
    voit = torch.randint(2, (n,), generator=g)
    X[torch.arange(n), voit] -= 6 * (1 - y)
    return X, y, torch.full((n,), 1 / n, dtype=torch.double)


def test_l_asymetrie_bat_la_somme_quand_un_seul_juge_voit():
    ecole, dehors = [objet(i) for i in range(4)], objet(9)
    v = {r: float(R.perte(r, R.ajuster(r, ecole, 2), dehors)) for r in ("somme", "et", "produit", "monotone")}
    assert v["produit"] < 0.75 * v["somme"] and v["et"] < 0.9 * v["somme"] and v["monotone"] < 0.95 * v["somme"]
