"""E050. Deux hypothèses connues à une vue, intensités simulées uniquement."""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import torch
from torch import nn

from matseg.ajustement import angles, ggx
from matseg.hors_famille import beckmann
from matseg.mesures import charger_scene, normer, racine

ALPHA = np.array([.07, .30])
SORTIE = Path("runs/E050")


def directions(rng, n, k):
    """Éclairages lointains aléatoires autour de la caméra, normale variable."""
    v = np.tile([0., 0., 1.], (n, 1))
    z = rng.uniform(.25, 1, (n, 1))
    normales = np.hstack([np.sqrt(1 - z*z), z*0, z])
    t = rng.uniform(.1, 1.25, (n, k))
    p = rng.uniform(0, 2*np.pi, (n, k))
    l = np.stack([np.sin(t)*np.cos(p), np.sin(t)*np.sin(p), np.cos(t)], -1)
    return normales, l, v, np.ones_like(t, bool)


def observations(objet, rng):
    table = racine() / "derived/mesures" / (objet + "_d8_50000")

    def lire(nom, i):
        return np.load(table / (nom + ".npy"), mmap_mode="r")[i]

    # Reprendre la calibration sans charger le maillage ni les photos.
    scene = charger_scene(objet, base=SimpleNamespace(maillage=None, rayons=None))
    n = json.loads((table / "meta.json").read_text())["n_obs"]
    j = np.sort(rng.choice(n, 4096, replace=False))
    i = lire("obs_point", j)
    v = normer(scene.C[lire("obs_pose", j)] - lire("points", i))
    normales = lire("normales", i)
    assert np.allclose((normales * v).sum(-1), lire("nv", j), atol=1e-5)
    return normales, lire("l", j), v, (lire("drapeaux", j) & 11) == 0  # ignorer la saturation des photos


def simuler(geo, rng, famille, inverse=False):
    """Chaque géométrie donne les deux matériaux avec les mêmes nuisances."""
    normales, l, v, ok = geo
    d = dict(i=np.arange(len(v)), l=l, v=v)
    p, q, h = angles(d, normales)
    ok = ok & (p > .2) & (q > .15)
    garder = ok.sum(1) >= 6
    bruit = rng.standard_normal(normales.shape) * np.tan(np.deg2rad(1.5)) / 1.177
    nl, nv, nh = angles(d, normer(normales + bruit))
    vh = np.sqrt(np.clip((1 + (l * v[:, None]).sum(-1)) / 2, 0, 1))
    a = rng.uniform(.05, .85, q.shape)
    diffus = (.9 - a if inverse else a) * nl.clip(0) / np.pi
    gain = 1 + .03 * rng.standard_normal(p.shape)
    noir = .0004 * rng.standard_normal(p.shape)
    residus, couts = [], []
    denom = (ok*p*p).sum(1, keepdims=True).clip(1e-6)
    for alpha in ALPHA:
        spec = ggx(nl, nv, nh, alpha) if famille == "ggx" else beckmann(nl, nv, nh, vh, alpha)
        m = (diffus + .04 * spec) * gain + noir
        r = m - p * ((ok*p*m).sum(1, keepdims=True) / denom)
        residus.append(r)
        couts.append(.04 * ggx(p, q, h, alpha))
    # Même retrait du diffus libre dans les deux prédictions.
    lobes = np.stack(couts)
    lobes = lobes - p * ((ok*p*lobes).sum(-1, keepdims=True) / denom)
    ref = np.stack([(((r - lobes)**2 * ok).sum(-1)).argmin(0) for r in residus])
    x = np.stack([np.stack([p, np.broadcast_to(q, p.shape), np.sqrt(np.maximum(0, 1-h)),
                            np.arcsinh(r / .005)], -1) for r in residus])
    return (torch.tensor(x[:, garder], dtype=torch.float32), torch.tensor(ok[garder]),
            ref[:, garder], (ok & (h >= np.cos(np.deg2rad(10)))).any(1)[garder])


class Sonde(nn.Module):
    def __init__(self):
        super().__init__()
        self.led = nn.Sequential(nn.Linear(4, 32), nn.SiLU(), nn.Linear(32, 32), nn.SiLU())
        self.tete = nn.Sequential(nn.Linear(64, 32), nn.SiLU(), nn.Linear(32, 1))

    def forward(self, x, ok):
        f = self.led(x)
        masque = ok[..., None]
        moyenne = (f * masque).sum(-2) / masque.sum(-2)
        maxi = f.masked_fill(~masque, -torch.inf).amax(-2)
        return self.tete(torch.cat([moyenne, maxi], -1)).squeeze(-1)


def entrainer(graine):
    torch.manual_seed(graine)
    rng = np.random.default_rng(graine)
    modele = Sonde()
    optim = torch.optim.AdamW(modele.parameters(), lr=.003)
    for _ in range(600):
        geo = directions(rng, 128, rng.integers(12, 37))
        x, ok, _, _ = simuler(geo, rng, "ggx")
        pred = modele(x, ok)
        y = torch.arange(2, dtype=x.dtype)[:, None].expand_as(pred)
        perte = nn.functional.binary_cross_entropy_with_logits(pred, y)
        optim.zero_grad()
        perte.backward()
        optim.step()
    return modele.eval()


@torch.no_grad()
def evaluer(modeles, geo, famille):
    essais = []
    for inverse in (False, True):
        x, ok, ref, expose = simuler(geo, np.random.default_rng(42), famille, inverse)
        essais.append([ref] + [(modele(x, ok).numpy() > 0) for modele in modeles])
    bilan = {}
    for nom, z in (("tous", np.ones_like(expose)), ("pres", expose), ("loin", ~expose)):
        if not z.any():
            continue
        a, b = [np.stack(e)[:, :, z] for e in essais]
        juste = a == np.arange(2)[None, :, None]
        bilan[nom] = dict(n=int(z.sum()), exactitude=juste.mean((1, 2)).tolist(),
                          changements=(a != b).mean((1, 2)).tolist())
    return bilan


if __name__ == "__main__":
    torch.set_num_threads(2)
    SORTIE.mkdir(parents=True, exist_ok=True)
    modeles = [entrainer(i) for i in range(3)]
    resultats = {}
    for i, modele in enumerate(modeles):
        torch.save(modele.state_dict(), SORTIE / f"sonde_{i}.pt")
    for objet in ("lego", "moka_pot", "rock"):
        geo = observations(objet, np.random.default_rng(17))
        resultats[objet] = {f: evaluer(modeles, geo, f) for f in ("ggx", "beckmann")}
    (SORTIE / "bilan.json").write_text(json.dumps(resultats, indent=2), encoding="utf-8")
    print("Résultats dans", SORTIE)
