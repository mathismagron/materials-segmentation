"""E085 : le niveau de décision peut-il se lire sur l'objet, sans vérité ?

python -m labo.surface2_niveau lire <rasters> <sortie> --poids n.pt,n2.pt --t13 t13.pt [--objets a,b]      # machine
python -m labo.surface2_niveau juger <dossier>... [--lu <dossier de `surface2_mel lire` des réels>]     # PC, vérité en images

`lire` écrit `<sortie>/<objet>.pt` : pour chaque ensemble, les partitions à tous les niveaux, avec toutes les poses et avec des moitiés (`etudier`).
`juger` règle les règles sur les scènes simulées (`9xxxx`) et `dev2`, puis les juge sur les objets réels. Note d'un objet : ARI sur les points de la
surface, une seule matière vaut 1 si K = 1, 0 sinon.
"""

import argparse
import itertools
import json
import multiprocessing
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from labo.surface2 import NIVEAUX_AUTO, Objet, a1, au_niveau, charger, cotes_points, cotes_seules, etudier, genre_de, mourir_avec_le_parent, objets_de, regle, stabilite
from labo.pyramide import lectures

REELS = ("moka_pot", "minotaur", "buddha")
RESEAUX = ("nn2", "t13")


def lire(a):
    from affinite_contexte.garde import GARDE_VERITE

    dev = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    ensembles = {"nn2": [charger(p, dev) for p in a.poids.split(",")], "t13": [charger(a.t13, dev)]}
    a.sortie.mkdir(parents=True, exist_ok=True)
    objets = objets_de(a.rasters, a.objets and a.objets.split(","))
    with ProcessPoolExecutor(a.fils, mp_context=multiprocessing.get_context("spawn"), initializer=mourir_avec_le_parent) as ex, GARDE_VERITE, torch.no_grad():
        for objet, cas in objets.items():
            f = a.sortie / f"{objet}.pt"
            if f.exists() or len(cas) < 4:
                continue
            t = time.time()
            vrais = [torch.load(x, weights_only=False).get("e") for _, x in cas] if objet.isdigit() else None  # simulé seulement
            o = Objet([c for c, _ in cas], [x for _, x in cas], dev)
            r = {"cas": o.cas, "place": o.place, "pose": o.pose, "cel": o.cel, "vrai": None if vrais is None else np.array([int(vrais[k][c]) for k, c in zip(o.pose, o.cel)])}
            for nom, reseaux in ensembles.items():
                if genre_de(reseaux[0]) == "cadres":
                    cotes_seules(o, reseaux, 8, paquet=6)
                else:
                    o.sv = torch.zeros(o.K, o.L, o.L, dtype=torch.float16, device=dev)
                    for j, c in enumerate(o.cs):
                        cotes_points(o, j, [x for res in reseaux for x in lectures(res, c.r, 0, ("entier",))])
                r[nom] = etudier(o, a1, ex, a.tirages)
            torch.save(r, f)
            print(objet, o.K, "poses", f"{time.time() - t:.0f} s, mémoire GPU au plus {torch.cuda.max_memory_allocated() / 2**30 if dev.type == 'cuda' else 0:.1f} Go", flush=True)
    assert GARDE_VERITE.verite_open_count == 0


# ------------------------------------------------------------------------------------------------ jugement, sur le PC

def genre(objet):
    return "sim" if objet.isdigit() else "dev2" if objet.startswith("d0") or objet.startswith("d1") else "rock" if objet.startswith("rock") else "reel"


def verite(objet, d):
    """Étiquette de chaque point de la surface, -1 sans annotation : celle de sa cellule dans sa pose d'origine."""
    if d["vrai"] is not None:
        return d["vrai"]
    if genre(objet) == "rock":
        return np.zeros(len(d["pose"]), int)
    from labo.surface2_noter import cellules_vraies, verite_pc

    cartes = []
    if genre(objet) == "dev2":
        for c, place in zip(d["cas"], d["place"]):
            cartes.append(verite_pc("dev2-affinite", c, place)[0])
    else:
        from donnees import notation

        nom, tier = objet.rsplit("_", 1)
        for c, place in zip(d["cas"], d["place"]):
            cartes.append(cellules_vraies(np.asarray(notation.verite("martine" if nom == "moka_pot" else "bonn2011", nom, tier, int(c.rsplit("_", 2)[1][1:]))[1]), place))
    return np.array([cartes[k][c] for k, c in zip(d["pose"], d["cel"])])


def noter(e, v):
    from donnees.evaluation import ari

    m = v >= 0
    return float(ari(e[m], v[m])) if len(np.unique(v[m])) > 1 else float(len(np.unique(e)) == 1)


GRILLES = {
    "actuel": [{"niveau": 0.5}],  # le niveau d'aujourd'hui
    "fixe": [{"niveau": x} for x in NIVEAUX_AUTO],
    "stable": [{"tau": t, "rappel": r, "centre": c} for t, r, c in itertools.product((0.0, 0.3, 0.5, 0.6, 0.7, 0.8, 0.9), (0.0, 0.05, 0.1, 0.2), (-0.5, 0.0, 0.5))],
    "separe": [{"tau": t, "part": q} for t, q in itertools.product((0.0, 0.3, 0.5, 0.6, 0.7, 0.8, 0.9), (0.8, 0.9, 0.95, 0.98, 1.0))],
    "plateau": [{"long": x} for x in (1, 2, 3, 4, 5)],
    "ecart": [{"g0": x} for x in (-1e9, -2.0, -1.0, 0.0, 0.5, 1.0, 2.0, 3.0)],
}


def juger(a):
    D = {f.stem: torch.load(f, weights_only=False) for d in a.dossiers for f in sorted(Path(d).glob("*.pt"))}
    V = {o: verite(o, d) for o, d in D.items()}
    S = {(o, r): stabilite(D[o][r]) for o in D for r in RESEAUX}
    notes = {(o, r): np.array([noter(au_niveau(D[o][r], i), V[o]) for i in [*range(len(NIVEAUX_AUTO)), None]]) for o in D for r in RESEAUX}
    groupes = {g: [o for o in D if genre(o) == g] for g in ("sim", "dev2", "reel", "rock")}
    print({g: len(x) for g, x in groupes.items()}, "| une seule matière :", {g: sum(len(np.unique(V[o][V[o] >= 0])) == 1 for o in x) for g, x in groupes.items()})
    indice = lambda o, r, nom, p: (lambda i: len(NIVEAUX_AUTO) if i is None else i)(regle(D[o][r], nom, p, S[o, r]))
    moyenne = lambda r, nom, p, g: float(np.mean([notes[o, r][indice(o, r, nom, p)] for o in groupes[g]])) if groupes[g] else float("nan")
    sortie = {}
    for r in RESEAUX:
        fixe = max(GRILLES["fixe"], key=lambda p: moyenne(r, "fixe", p, "sim") + moyenne(r, "fixe", p, "dev2"))
        for titre, grille in GRILLES.items():
            nom = "fixe" if titre == "actuel" else titre
            p = fixe if titre == "fixe" else max(grille, key=lambda p: moyenne(r, nom, p, "sim") + moyenne(r, nom, p, "dev2"))  # chaque réseau règle le sien
            ligne = {g: round(moyenne(r, nom, p, g), 3) for g in groupes}
            reels = {o.rsplit("_", 1)[0]: (round(float(notes[o, r][indice(o, r, nom, p)]), 3), int(au_niveau(D[o][r], regle(D[o][r], nom, p, S[o, r])).max()) + 1,
                                           None if (i := indice(o, r, nom, p)) == len(NIVEAUX_AUTO) else NIVEAUX_AUTO[i]) for o in groupes["reel"] + groupes["rock"]}
            sortie[f"{r} {titre}"] = {"reglage": p, **ligne, "objets": reels}
            print(f"  {r:4s} {titre:8s} sim {ligne['sim']:.3f} dev2 {ligne['dev2']:.3f} | réels {ligne['reel']:.3f} rock {ligne['rock']:.2f} |",
                  " ".join(f"{o} {x[0]:.3f} K{x[1]} @{x[2]}" for o, x in reels.items()), "|", p)
    (Path(a.dossiers[0]).parent / "juger.json").write_text(json.dumps(sortie, indent=1), encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    q = p.add_subparsers(dest="quoi", required=True)
    c = q.add_parser("lire")
    c.add_argument("rasters", type=Path)
    c.add_argument("sortie", type=Path)
    c.add_argument("--poids", required=True)
    c.add_argument("--t13", required=True)
    c.add_argument("--objets")
    c.add_argument("--fils", type=int, default=6)
    c.add_argument("--tirages", type=int, default=5, help="0 : pas de moitiés, les seules partitions de toutes les poses")
    c.set_defaults(f=lire)
    c = q.add_parser("juger")
    c.add_argument("dossiers", nargs="+", type=Path)
    c.set_defaults(f=juger)
    a = p.parse_args()
    a.f(a)
