"""E071. Intervention algébrique sur les tables réelles du développement."""
import argparse
from pathlib import Path
import json

import numpy as np
import torch

from matseg.acquisitions_s27 import POIDS
from matseg.ajustement import ari
from matseg.apprendre import charger
from matseg.confirmation import SORTIE as ARCHIVE
from matseg.echelle import ECHELLE_RVB
from matseg.mesures import racine, normer, SATURE
from matseg.noter_s29 import ecrire, METHODES
from matseg.partition_ouverte import ouvrir
from matseg.stabilite_s29 import calcul, restreindre
from matseg.temoins_s28 import NOMS
from matseg.vues_s28 import extraire, pics, tirage

SORTIE = Path("runs/E071")
REGIMES = ("exact", "decale", "ecrete")
PEINTURES = ("A", "B", "gris")
PAIRES = (("original", "A"), ("original", "B"), ("original", "gris"), ("A", "B"), ("A", "gris"))


def motif(p, nom):
    x, y, z = ((p-np.mean(p, axis=0))/np.std(p, axis=0)).T
    if nom == "gris":
        return np.full_like(p, .16)
    indice = x+.35*y > 0 if nom == "A" else y-.35*x+.3*z > 0
    return np.array([[.09, .03, .06], [.38, .30, .10]], dtype="f")[indice.astype(int)]


def ajouter(t, regime, nom):
    p, n, obs = t["points"], t["normales"], t["obs_point"]
    if regime == "decale":
        # Même décalage indépendant de la couleur. Aucun changement de la normale d'inférence.
        axe = np.eye(3)[np.argmin(np.abs(n), axis=1)]
        tangente = normer(np.cross(n, axe))
        n = normer(n + np.tan(np.radians(1.5))*tangente).astype("f")
    drapeaux = t["drapeaux"].copy()
    m = t["rvb_E"].copy()
    rho = motif(p, nom)/(np.pi*ECHELLE_RVB.astype("f"))
    for i in range(0, len(obs), 8192):
        s = slice(i, i+8192)
        nl = np.einsum("ijk,ik->ij", t["l"][s], n[obs[s]])
        valide = (drapeaux[s] & ~np.uint8(SATURE)) == 0
        m[s] += (valide*nl.clip(0, 1))[..., None]*rho[obs[s], None]
        if regime == "ecrete":
            E = t["E"][s]
            sat = valide & (m[s].max(-1)*E >= .9)
            drapeaux[s][sat] |= SATURE
            m[s][sat] = np.minimum(m[s][sat], .9/E[sat, None])
    return dict(t, drapeaux=drapeaux, rvb_E=m)


def produire(objet, net):
    dossier = racine()/"derived/mesures"/(objet+"_50000")
    table = ouvrir(dossier)
    table["E"] = np.load(dossier/"E.npy", mmap_mode="r")
    ids = tirage(len(table["points"]), "developpement")
    t = restreindre(table, ids, np.unique(table["obs_pose"]))
    index = np.arange(len(ids))
    d = SORTIE/objet
    d.mkdir(exist_ok=True, parents=True)
    for cle in ["original"]+[f"{s}_{n}" for s in REGIMES for n in PEINTURES]:
        f = d/f"{cle}.npz"
        if f.exists():
            continue
        x = t if cle == "original" else ajouter(t, *cle.split("_"))
        r = extraire(x, index, net, 63)
        z, info = calcul(r, pics(x, index))
        if cle == "original":
            with np.load(ARCHIVE/"developpement"/(objet+".npz")) as a:
                np.testing.assert_array_equal(ids, a["ids"])
                np.testing.assert_array_equal(t["points"], a["points"])
                for m in METHODES:
                    np.testing.assert_array_equal(z[m], a[m])
        np.savez(f, ids=ids, info=json.dumps(info, allow_nan=False),
                 delta_masque=np.count_nonzero(t["drapeaux"] != x["drapeaux"]),
                 signatures=r["signatures"][0], comptes=r["comptes"][0], **z)
        print(objet, cle, info["choix"], info["k"], flush=True)


def noter(objet):
    d = SORTIE/objet
    resultat = {}
    for regime in REGIMES:
        obs = {}
        for v in ("original", *PEINTURES):
            cle = v if v == "original" else f"{regime}_{v}"
            with np.load(d/f"{cle}.npz") as r:
                obs[v] = dict(r)
        mesures = {}
        for a, b in PAIRES:
            x, y = obs[a], obs[b]
            np.testing.assert_array_equal(x["ids"], y["ids"])
            dist = .5*np.square(x["signatures"].astype(float)-y["signatures"]).sum(1)
            mesures[f"{a}_{b}"] = dict(ari={m: ari(x[m], y[m]) for m in METHODES},
                                        distance=float(dist.mean()), q95=float(np.quantile(dist, .95)),
                                        changements_comptes=int((x["comptes"] != y["comptes"]).any(1).sum()))
        info = {v: json.loads(str(x["info"])) for v, x in obs.items()}
        succes = {m: len({w["k"][m] for w in info.values()}) == 1 and
                  min(w["ari"][m] for w in mesures.values()) >= .90 for m in METHODES}
        resultat[regime] = dict(mesures=mesures, info=info, succes=succes,
                                masques={v: int(x["delta_masque"]) for v, x in obs.items()})
        print(objet, regime, succes)
    ecrire(d/"bilan.json", resultat)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("predire", "noter"))
    args = ap.parse_args()
    torch.set_num_threads(3)
    if args.action == "predire":
        net = charger(POIDS)
        for obj in NOMS:
            produire(obj, net)
    else:
        for obj in NOMS:
            noter(obj)
