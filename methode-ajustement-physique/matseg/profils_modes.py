"""E060b. Couverture et sorties auxiliaires par mode, sans accès aux vérités."""
import json

import numpy as np
import torch

from matseg.acquisitions_s27 import DEVELOPPEMENT, PEINTURES, POIDS, RACINE, chemin
from matseg.apprendre import charger
from matseg.couverture_ouverte import archive_banc, scenes
from matseg.partition_ouverte import appuis, modes, voisinage


def relever(r, net):
    p, n, z, nb = (r[k] for k in ("points", "normales", "signatures", "comptes"))
    _, _, a = appuis(nb)
    _, prop = voisinage(p, n, z, a)
    c = modes(prop)
    groupe = (prop @ c.T).argmax(1)
    aux = net.aux(torch.tensor(z[a])).detach().numpy()
    diagnostics = []
    for i in range(len(c)):
        masque = groupe == i
        comptes = nb[a][masque, :5].cumsum(1)
        alpha, intensite = np.exp(np.median(aux[masque, :2], axis=0)-2)
        diagnostics.append(dict(n=int(masque.sum()), mesures=(comptes > 0).sum(0).tolist(),
                                alpha=float(alpha), f0=float(intensite**(1/.7)),
                                concentration=float(np.linalg.norm(z[a][masque].mean(0))),
                                similarites=(c[i] @ c.T).tolist()))
    return diagnostics


if __name__ == "__main__":
    torch.set_num_threads(2)
    net = charger(POIDS)
    chemins = {s: archive_banc(s) for s in scenes()}
    chemins.update({f"{o}/{s}/{k}": chemin(o, s, k) for o, s in DEVELOPPEMENT for k in PEINTURES})
    resultats = {}
    for nom, fichier in chemins.items():
        with np.load(fichier) as r:
            resultats[nom] = relever(r, net)
    (RACINE/"modes.json").write_text(json.dumps(resultats, indent=2, allow_nan=False), encoding="utf-8")
