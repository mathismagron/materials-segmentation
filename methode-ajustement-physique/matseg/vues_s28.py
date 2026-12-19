"""E063. Entrées sans étiquettes, deux moitiés de poses et tous les éclairages."""
import argparse
from pathlib import Path

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.apprendre import charger
from matseg.materiaux_continus import profil
from matseg.partition_ouverte import lots_mesures, ouvrir

SORTIE = Path("runs/E063")
OBJETS = ("moka_pot_d8", "rock_d8", "lego_d8", "sneakers_d4")
SERIES = ("developpement", "reserve", "densite", "banc", "couleur")


def tirage(taille, serie):
    def indices(n):
        return np.sort(np.random.default_rng(0).choice(taille, min(n, taille), replace=False))

    if serie == "reserve":
        autres = np.setdiff1d(np.arange(taille), np.union1d(indices(6000), indices(20000)))
        return np.sort(np.random.default_rng(6301).choice(autres, 6000, replace=False))
    return indices(20000 if serie == "densite" else 6000)


def moities(poses, graine):
    ordre = np.random.default_rng(graine).permutation(np.unique(poses))
    return np.sort(ordre[::2]), np.sort(ordre[1::2])


def variation(m, nl, nv, nh, ok):
    """Dispersion relative par pose après correction du cosinus, hors reflet."""
    bon = ok & (nl > .4) & (nv > .4) & (nh < .9)
    gris = m.mean(-1) / nl.clamp_min(.4)
    nb = bon.sum(-1)
    moy = (gris*bon).sum(-1) / nb.clamp_min(1)
    ecart = ((gris-moy[..., None]).abs()*bon).sum(-1) / nb.clamp_min(1)
    signal = (ecart/moy.clamp_min(1e-8)).clamp(0, 1)
    return torch.stack([signal, ((nb >= 5) & (moy > 0)).float()], -1)


@torch.no_grad()
def extraire(t, ids, net, graine, *, partage=None):
    poses = moities(t["obs_pose"], graine) if partage is None else partage
    if partage is not None:
        if len(poses) != 2 or not np.array_equal(np.sort(np.concatenate(poses)), np.unique(t["obs_pose"])):
            raise ValueError("Partage de poses non exhaustif ou non disjoint")
    sorties = []
    for m, nl, nv, nh, ok, vues in lots_mesures(t, ids, avec_poses=True):
        dispersion = variation(m, nl, nv, nh, ok)
        blocs = []
        for choix in (None, *poses):
            masque = torch.ones_like(ok[..., 0]) if choix is None else torch.from_numpy(np.isin(vues, choix))
            x, nb = profil(m, nl, nv, nh, ok & masque[..., None])
            poids = dispersion[..., 1]*masque
            texture = torch.stack([(dispersion[..., 0]*poids).sum(1)/poids.sum(1).clamp_min(1),
                                   poids.sum(1)], -1)
            blocs.append(torch.cat([nb, texture, net(x)], -1))
        sorties.append(torch.stack(blocs))
    valeurs = torch.cat(sorties, 1).numpy()
    from matseg.materiaux_continus import BANDES
    nb = valeurs[:, :, :BANDES]
    np.testing.assert_array_equal(nb[0], nb[1]+nb[2])
    return dict(points=t["points"][ids], normales=t["normales"][ids], ids=ids, poses_a=poses[0],
                poses_b=poses[1], comptes=nb, variation=valeurs[:, :, BANDES:BANDES+2],
                signatures=valeurs[:, :, BANDES+2:])


def pics(t, ids):
    from matseg.diffus import charger as lire
    from matseg.echelle import ECHELLE_RVB
    from matseg.pics_angles import segmenter
    d = lire(t, len(ids), indices=ids)
    vus = np.isin(ids, d["obs_point"])
    return segmenter(d, (d["m"]*ECHELLE_RVB).astype(np.float32), t["points"][ids], vus)[0]


def tables(serie):
    from matseg.mesures import racine
    base = racine()/"derived/mesures"
    if serie == "banc":
        from matseg.couverture_ouverte import scenes
        for nom in scenes():
            yield nom, ouvrir(base/"synthetic-cluster"/nom)
    elif serie == "couleur":
        from matseg import controle_couleur as cc
        from matseg.couleur_ouverte import table_simulee
        from matseg.acquisitions_s27 import DEVELOPPEMENT, PEINTURES
        for objet, scene in DEVELOPPEMENT:
            d, p, n, vus = cc.donnees(objet)
            for peinture in PEINTURES:
                simulation, _, _ = cc.simuler(d, p, vus, scene, peinture)
                t = table_simulee(simulation, p, n)
                t.update(obs_pose=d["obs_pose"], obs_point=d["local"])
                yield f"{objet}-{scene}-{peinture}", t
    else:
        for nom in OBJETS:
            if serie != "densite" or nom in ("moka_pot_d8", "sneakers_d4"):
                yield nom, ouvrir(base/(nom+"_50000"))


def preparer(serie):
    torch.set_num_threads(4)
    net = charger(POIDS)
    dossier = SORTIE/serie
    dossier.mkdir(parents=True, exist_ok=True)
    for nom, t in tables(serie):
        fichier = dossier/(nom+".npz")
        if fichier.exists():
            raise FileExistsError(fichier)
        ids = tirage(len(t["points"]), serie)
        entrees = extraire(t, ids, net, 6301 if serie == "reserve" else 63)
        if serie not in ("couleur", "banc"):
            entrees["pics"] = pics(t, ids)
        np.savez_compressed(fichier, **entrees)
        print(fichier, flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("serie", choices=SERIES)
    preparer(ap.parse_args().serie)
