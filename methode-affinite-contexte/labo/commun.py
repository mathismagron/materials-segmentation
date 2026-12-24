"""Outils du labo sans GPU : cas de S, plongements gardés aux cellules d'appui, décision actuelle et note aux appuis.

La vérité (`V`) ne sert qu'à noter et à comprendre. Chaque note complète du banc s'inscrit dans `runs/lectures_notees.jsonl`.
Variables : `W` et `M`, les dossiers `runs/` des deux dépôts précédents, en lecture seule (voir `runs/verrou.sh`).
"""

import json
import os
import pickle
import time
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from donnees.evaluation import ari

from affinite_contexte.partition import BORNE, _arbre, appuis_min, en_deux_temps
from affinite_contexte.plan import BANC_POSES, POSES, REALISTES, cas

W, M = Path(os.environ["W"]), Path(os.environ["M"])
RUNS = Path(__file__).resolve().parents[1] / "runs"
JEUX = {"t13": ["e030/t13_dt", "e036/t13_1", "e036/t13_2"]}
GROUPES = {
    "realistes": [(o, 0) for o in REALISTES],
    "banc_sans_bol": [(o, p) for o, p in BANC_POSES if o != "s07_bol"],
    "bol": [("s07_bol", p) for p in POSES],
    "moka": [("moka_pot", p) for p in POSES],
    "sneakers": [("sneakers", 0)],
    "lego": [("lego", 0)],
    "temoins": [(o, p) for o in ("s04_facettes", "s05_rock", "s06b_rugosite_variable") for p in POSES]
    + [("s02a_tache_3", 0)] + [("rock", p) for p in (0, 24, 40, 60)],
}
NOMS = {g: [cas(o, p)[0] for o, p in l] for g, l in GROUPES.items()}
TOUS = list(dict.fromkeys(n for l in NOMS.values() for n in l))
CALAGE = ["rock_d8_p00_v8", "rock_d8_p24_v8", "rock_d8_p40_v8", "rock_d8_p60_v8", "lambertian_d4_p00_v8", "specular_d4_p00_v8"]


@lru_cache(1)
def verites():
    with open(W / "essais/verites.pkl", "rb") as f:
        return pickle.load(f)


def charger(dossier, nom):
    """`z` [essais, appuis, D], biais, cellules d'appui, nombre de cellules de l'objet."""
    d = Path(dossier) if Path(dossier).is_absolute() else W / "portes" / dossier
    with np.load(d / f"{nom}__v8.npz") as f:
        return f["z"].astype(np.float32), f["biais"], f["appuis"], f["e"].shape[1]


def cotes_par_essai(z, biais):
    """Log-cotes bornées de chaque essai [essais, n, n]."""
    z = torch.as_tensor(z)
    return torch.stack([(float(b) - torch.cdist(x, x).pow(2)).clamp(-BORNE, BORNE) for x, b in zip(z, biais)])


def cotes(z, biais):
    s = None
    for x, b in zip(torch.as_tensor(z), biais):
        c = (float(b) - torch.cdist(x, x).pow(2)).clamp(-BORNE, BORNE)
        s = c if s is None else s + c
    s /= len(z)
    return (s + s.T) / 2


def actuelle(S, cellules, decalages=(0.5,)):
    """Décision de la version actuelle, aux appuis."""
    r, g = en_deux_temps(S, appuis_min(len(S), cellules), list(decalages), _arbre(S.numpy()))
    return [x[r] for x in g]


def noter(e, t):
    """ARI aux appuis, ou 1 si K = 1 pour un objet homogène. `t` : vérité aux appuis, 0 = sans étiquette."""
    m = t > 0 if (t > 0).any() else t >= 0
    return float(ari(e[m], t[m])) if len(np.unique(t[m])) > 1 else float(len(np.unique(e)) == 1)


def termes(notes):
    """Sept termes de S à partir de {nom: note}."""
    return {g: float(np.mean([notes[n] for n in l])) for g, l in NOMS.items()}


def resume(t):
    s = lambda sauf: float(np.mean([v for g, v in t.items() if g not in sauf]))
    return {"S_synth": s(("moka", "sneakers", "lego")), "S": s(()), "sans_bol": s(("bol",)), "sans_lego": s(("lego",)), "sans_les_deux": s(("bol", "lego"))}


def ligne(nom, t):
    r = resume(t)
    return (f"{nom:34s} S_synth {r['S_synth']:.3f} S {r['S']:.3f} sans bol {r['sans_bol']:.3f} sans lego {r['sans_lego']:.3f} | "
            + " ".join(f"{g[:6]} {v:.3f}" for g, v in t.items()))


def inscrire(fiche, nom, t, ou="appuis"):
    """Compte cette lecture notée sur le banc. Rend le total."""
    f = RUNS / "lectures_notees.jsonl"
    with open(f, "a", encoding="utf-8") as h:
        h.write(json.dumps({"quand": time.strftime("%Y-%m-%d %H:%M:%S"), "fiche": fiche, "nom": nom, "ou": ou, **resume(t), "termes": t}) + "\n")
    return sum(1 for _ in open(f, encoding="utf-8"))


def _tache(a):
    f, args = a
    torch.set_num_threads(1)
    return f(*args)


def paralleles(f, taches, fils=7):
    """`f(*t)` pour chaque tâche, sur plusieurs processus, dans l'ordre."""
    with ProcessPoolExecutor(fils) as ex:
        return list(ex.map(_tache, [(f, t) for t in taches], chunksize=1))
