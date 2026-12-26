"""Note du second verdict gelé (E071) : trois versions en une seule fois, au pixel. Refuse de tourner deux fois.

Depuis `methode-affinite-contexte/`, avec MATERIALS_SEG_DATA posée :
    python -m verdict2.noter_verdict2 verdict2 verdict_t09 verdict_actuelle verdict_finale@1.0
    python -m verdict2.noter_verdict2 dev2 <dossier>...        essai du script, autant de fois qu'on veut
Dossiers sous `runs/`, dans l'ordre : t09, actuelle, finale. Ils viennent de `lire_verdict2` (cartes entières, décalage déjà appliqué) ou de
`labo.gpu`, avec son décalage après `@`, et `p` pour la règle des petits groupes : `@0.5p`.
ARI par cas. Un cas à une seule matière vaut 1 si K = 1, 0 sinon. Moyenne des cas, K exacts, détail par scène. Intervalle à 95 % de l'écart par
tirage de scènes avec remise. Tout est calculé avant le premier affichage, puis écrit dans `verdict2/note.json`.
"""

import argparse
import hashlib
import json
import time
from itertools import combinations
from pathlib import Path

import numpy as np
from donnees.evaluation import ari
from PIL import Image
from scipy.ndimage import distance_transform_edt

from affinite_contexte.garde import scene_fermee
from affinite_contexte.lecture import racine
from verdict2.lire_verdict2 import CAS

ICI = Path(__file__).resolve().parent
RUNS, NOTE = ICI.parent / "runs", ICI / "note.json"
BASE = {"dev2": "dev2-affinite", "verdict2": "verdict2-affinite"}
NOMS = ("t09", "actuelle", "finale")
TIRAGES = 100_000
COUVERTURE = 0.998  # quelques pixels du bord manquent au cache


def fichiers(dossier):
    """Une sortie par cas, et d'où elle vient."""
    d = RUNS / dossier
    fs = {f.stem.removesuffix("__v8"): f for f in sorted(d.glob("*.npz")) if f.stem != "paire"}
    if (d / "lecture.json").exists():
        origine = json.loads((d / "lecture.json").read_text())
    else:
        origines = {str(np.load(f)["origine"]) for f in fs.values()}
        assert len(origines) == 1, f"{dossier} mélange plusieurs réglages"
        origine = json.loads(origines.pop())
    return fs, origine


def etiquettes(f, dedans, decalage):
    """Étiquette de chaque pixel de l'objet, puis nombre de groupes."""
    y, x = np.nonzero(dedans)
    with np.load(f) as z:
        if "carte" in z.files:
            assert not decalage, f"{f} : carte déjà décidée, pas de décalage à choisir"
            c = z["carte"]
            assert (c[dedans] > 0).mean() > COUVERTURE and not c[~dedans].any(), f"{f} : lecture d'autres images que celles de la vérité"
            if not (c[dedans] > 0).all():  # quelques pixels du bord hors du cache : le pixel étiqueté le plus proche
                c = c[tuple(distance_transform_edt(c == 0, return_distances=False, return_indices=True))]
            return c[y, x], int(z["carte"].max())
        e = z["propres" if decalage.endswith("p") else "tous"][list(z["decalages"]).index(float(decalage.rstrip("p")))]
        (_, w, q), (y0, x0), cellules = z["forme"], z["origine"], z["cellules"]
    cible = ((y - y0) // q) * w + (x - x0) // q
    i = np.searchsorted(cellules, cible).clip(max=len(cellules) - 1)
    assert (cellules[i] == cible).mean() > COUVERTURE, f"{f} : lecture d'autres images que celles de la vérité"
    return e[i], int(e.max() + 1)


def noter(lot, cas, f, decalage):
    """ARI, nombre de groupes, nombre de matières vues."""
    objet, tier, pose, _ = cas.rsplit("_", 3)
    assert not scene_fermee(objet)
    k, d = int(pose[1:]), racine() / BASE[lot] / objet
    dedans = np.asarray(Image.open(d / "mvps" / tier / f"masks/pose_{k:02d}.png").convert("L")) > 127
    e, K = etiquettes(f, dedans, decalage)
    v = next(x for x in (d / "verite" / tier, d / "verite") if (x / f"pose_{k:02d}/materiau.png").exists())
    t = np.asarray(Image.open(v / f"pose_{k:02d}/materiau.png"))[dedans]
    m = (t > 0) & (t < 255)
    vraies = len(np.unique(t[m]))
    return (float(ari(e[m], t[m])) if vraies > 1 else float(K == 1)), K, vraies


def intervalle(ecarts):
    """Écart moyen entre deux versions et intervalle à 95 %, les scènes tirées avec remise."""
    x = np.array(ecarts)
    t = x[np.random.default_rng(0).integers(0, len(x), (TIRAGES, len(x)))].mean(1)
    return float(x.mean()), *(float(v) for v in np.percentile(t, [2.5, 97.5]))


def verifier_verites():
    scelles = json.loads((ICI / "empreintes.json").read_text(encoding="utf-8"))["sha256"]
    for c, e in scelles.items():
        assert hashlib.sha256((racine() / BASE["verdict2"] / c).read_bytes()).hexdigest() == e, "une vérité scellée a changé"
    print(len(scelles), "vérités conformes")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("lot", choices=list(BASE))
    p.add_argument("dossiers", nargs="+")
    a = p.parse_args()
    lus = {}
    for d in a.dossiers:
        nom, _, decalage = d.partition("@")
        lus[d] = (*fichiers(nom), decalage)
    cas = sorted(next(iter(lus.values()))[0])
    assert all(sorted(fs) == cas for fs, *_ in lus.values()), "les dossiers n'ont pas les mêmes cas"
    noms = list(lus)
    if a.lot == "verdict2":
        assert not NOTE.exists() and not (RUNS / "notes_verdict2.jsonl").exists(), "verdict déjà noté"
        assert len(lus) == 3 and cas == sorted(CAS), "il faut les trois versions, chacune avec ses 24 cas"
        verifier_verites()
        noms = list(NOMS)
    R = {n: {c: noter(a.lot, c, fs[c], dec) for c in cas} for n, (fs, _, dec) in zip(noms, lus.values())}
    scenes = sorted({c.rsplit("_p", 1)[0] for c in cas})
    par_scene = {n: [float(np.mean([r[c][0] for c in cas if c.rsplit("_p", 1)[0] == s])) for s in scenes] for n, r in R.items()}
    ecarts = {f"{y} - {x}": intervalle(np.subtract(par_scene[y], par_scene[x])) for x, y in combinations(noms, 2)}
    bilan = {
        "quand": time.strftime("%Y-%m-%d %H:%M:%S"),
        "versions": {n: {"dossier": d, "origine": o} for n, (d, (_, o, _)) in zip(noms, lus.items())},
        "ari": {n: float(np.mean([x[0] for x in r.values()])) for n, r in R.items()},
        "k_exacts": {n: sum(x[1] == x[2] for x in r.values()) for n, r in R.items()},
        "scenes": {n: dict(zip(scenes, v)) for n, v in par_scene.items()},
        "ecarts": ecarts,
        "cas": R,
    }
    if a.lot == "verdict2":
        with open(NOTE, "x", encoding="utf-8") as h:
            json.dump(bilan, h, indent=1, ensure_ascii=False)
    for n in noms:
        print(f"{n:28s} ARI {bilan['ari'][n]:.3f}  K exacts {bilan['k_exacts'][n]}/{len(cas)}  "
              + " ".join(f"{s.split('_')[0]} {x:.2f}" for s, x in bilan["scenes"][n].items()))
    for n, (m, bas, haut) in ecarts.items():
        print(f"{n:28s} {m:+.3f}  [{bas:+.3f}, {haut:+.3f}]  {'avance' if bas > 0 else 'recul' if haut < 0 else 'égalité'}")
