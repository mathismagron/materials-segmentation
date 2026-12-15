"""E051 et E052. Aucun fichier de mesures requis."""
import pytest
import torch

from matseg.encodeur_local import Encodeur, decrire
from matseg.entrainer_local import entrainer
from matseg.evaluer_local import comparer
from matseg.gains_locaux import corriger
from matseg.pilote_local import verifier
from matseg.simulation_locale import Zone, hasard, nuisances, partition, rendre


def exemple():
    torch.manual_seed(127)
    z = hasard(24, 23, "cpu")
    autres, _ = partition(z)
    assert not autres[:, 0].any()
    return z, autres


@pytest.mark.parametrize("famille", ["ggx", "beckmann"])
def test_diffus_ideal(famille):
    z, y = exemple()
    d = nuisances(z, deg=0, gain=0, bruit=0, saturation=100)
    m = rendre(z, y, d, famille)
    assert torch.equal(m[0], m[2])
    f, ok, _, ref, _ = decrire(z, m)
    # La projection annule un changement du diffus avant bruit et écrêtage.
    assert torch.equal(ref[0, ok[:, 0]], ref[1, ok[:, 0]])
    torch.testing.assert_close(f[0, ok], f[1, ok], atol=.002, rtol=.001)


def test_symetries():
    z, y = exemple()
    m = rendre(z, y, nuisances(z))
    net = Encodeur()

    def sortie(zone, rvb):
        f, ok, *_ = decrire(zone, rvb)
        return net(zone, f, ok)

    a = sortie(z, m)
    j = torch.randperm(m.shape[-2])
    k = torch.cat([torch.zeros(1, dtype=torch.long), 1+torch.randperm(m.shape[2]-1)])
    zk = Zone(*(t[:, k] for t in z))
    perm = zk._replace(l=zk.l[:, :, j], visible=zk.visible[:, :, j])
    b = sortie(perm, m[:, :, k][:, :, :, j])
    torch.testing.assert_close(a, b, atol=2e-4, rtol=2e-4)
    torch.testing.assert_close(a, sortie(z, m.masked_fill(~z.visible[..., None], 42)))


def test_sans_led():
    z, y = exemple()
    m = rendre(z, y, nuisances(z))
    z = z._replace(visible=torch.zeros_like(z.visible))
    corr, gain = corriger(z, m)
    assert torch.equal(corr, m) and torch.all(gain == 1)
    f, ok, *_ = decrire(z, corr)
    assert torch.isfinite(f).all() and not ok.any()


def test_calibration_sans_acces_aux_labels():
    z, y = exemple()
    d = nuisances(z, deg=1.5, gain=.05, bruit=0, saturation=100)
    reel = d[2][:1]
    m = rendre(z, y, (*d[:2], reel, *d[3:]))
    _, g = corriger(z, m)
    cible = reel/reel.median(-1, keepdim=True).values
    assert (g-cible).abs().mean() < (1-cible).abs().mean()*.6


def test_apprentissage_et_comptage(tmp_path):
    z, _ = exemple()
    net = entrainer("cpu", 0, 3, 10, 2., tmp_path, corrige=True)
    autre = Encodeur()
    autre.load_state_dict(torch.load(tmp_path/"g0_p2.pt", weights_only=True))
    for a, b in zip(net.parameters(), autre.parameters()):
        assert torch.equal(a, b)
    noms, stats = comparer({"test": net}, z, "beckmann", "peinture", corrige=True)
    n, s = stats["tous"]
    assert n == stats["pres"][0] + stats["loin"][0] > 0
    assert n == sum(stats[g][0] for g in ("uniforme", "ilot", "bord"))
    assert s.shape == (len(noms), 5) and (s >= 0).all() and (s <= 2*n).all()


def test_pilote_cpu():
    assert verifier("cpu") == [0., 0.]
