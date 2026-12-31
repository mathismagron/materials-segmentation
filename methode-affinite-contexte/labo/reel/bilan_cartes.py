"""Une seule table pour juger des cartes 3D : note, matières restées entières, couples de matières séparés, groupes, frontières.

    python -m labo.reel.bilan_cartes <nom>=<dossier> [<nom>=<dossier> ...] [--objets a,b,dev2] [--json r.json] [--fils 4]

`<dossier>` contient `<objet>/3d/`. Le premier nom sert de référence : les autres se lisent en écart avec lui. `sneakers` se note toujours sur sa zone de réglage.

L'ARI seul cache le sens d'une faute : sur `sneakers`, il est monté de 0,55 à 0,75 pendant que les matières entières tombaient de 12 à 8. D'où cinq nombres de plus :
- entières : matières dont au moins 80 % de la surface vue reste dans un seul groupe, sur le nombre de matières
- pures : matières entières dont le groupe est fait d'elles à 80 % au moins. « Entière » seule récompense les fusions
- séparés : couples de matières que la carte ne confond pas (`labo.reel.zones.separation`), sur le nombre de couples
- précision et rappel des paires de points : 1 moins les réunions fausses, 1 moins les coupes fausses
- F : F-score des frontières à 0,5 et 1 mm
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch

from labo.reel import zones
from labo.reel.avis import DEV2
from labo.reel.frontieres import PELUCHES, PREUVES, mesurer_un, verite_pixels
from labo.visuel import BANC, DEV3

VARIANTES = ("doublures_et_semelle", "plastiques_reunis")  # `sneakers` : données à côté de la note principale, pour toutes les méthodes, qui ne change pas (décision de xelema, 2026-12-30)
TOUS = [*"moka_pot minotaur buddha Shoe Moulage".split(), *DEV2, "sneakers", "plate"]


def table(objet, dossier, avec_lignes=False):
    """Points par (matière vraie, groupe). Pixels jugés de toutes les vues. `sneakers` : cellules de la zone de réglage seule."""
    from labo.reel.frontieres import raster_de

    C = np.zeros((256, 4097))
    for f in sorted(dossier.glob(f"{objet}_*_v8.npz")):
        with np.load(f) as z:
            (h, w, q), (y0, x0) = (int(x) for x in z["forme"]), (int(x) for x in z["origine"])
            c, e = z["cellules"].astype(np.int64), z["e"].astype(np.int64) + 1
        g = np.zeros(h * w, np.int64)
        if objet == "sneakers":
            o = np.argsort(c)
            c, e = c[o], np.where(zones.cote(raster_de(f.stem)["P"].float().numpy()) == -1, e[o], 0)
        g[c] = e
        g = g.reshape(h, w).repeat(q, 0).repeat(q, 1)
        m = verite_pixels(f.stem)[y0:y0 + h * q, x0:x0 + w * q]
        g = g[:m.shape[0], :m.shape[1]]
        ok = (m > 0) & (m < 255) & (g > 0)
        np.add.at(C, (m[ok], g[ok]), 1)
    T = C[C.sum(1) > 0][:, C.sum(0) > 0]
    return (T, np.flatnonzero(C.sum(1) > 0)) if avec_lignes else T  # les numéros des matières, sur demande


def paires(C):
    """(précision, rappel) des paires de points mises ensemble."""
    d = lambda x: float((x * (x - 1) / 2).sum())
    return d(C) / max(d(C.sum(0)), 1), d(C) / max(d(C.sum(1)), 1)


def un(tache):
    objet, nom, dossier = tache
    torch.set_num_threads(1)
    d = Path(dossier) / objet / "3d"
    if not d.exists():
        return objet, nom, None
    C = table(objet, d)
    if objet == "sneakers":  # la note officielle, sur les points de surface
        N = zones.noter(objet, d, "reglage")
        garder = lambda n: {k: n[k] for k in ("ari", "entieres", "pures", "matieres", "separes", "couples", "groupes")}
        r = garder(N["principale"]) | {"variantes": {v: garder(N[v]) for v in VARIANTES}}
    else:
        r = {"ari": zones.ari_table(C), "matieres": len(C), "groupes": int((C.sum(0) / C.sum() > 0.01).sum()), **zones.separation(C)}
        note = d.parent / "note.txt"
        if note.exists() and note.read_text().split()[0] != "nan":
            r["ari"] = float(note.read_text().split()[0])
    r["precision"], r["rappel"] = paires(C)
    if len(C) == 1:
        r["ari"] = float(C.max() / C.sum())  # une seule matière : la part restée entière
    f = mesurer_un((objet, {nom: Path(dossier)}, "reglage"))[1][nom]
    r["f"] = f[:2] if f else None
    return objet, nom, r


def dire(T, noms, objets):
    print(f"{'':15s}" + "".join(f"{n:>54s}" for n in noms) + "\n" + " " * 15 + "      ARI  entières pures  séparés  K   préc  rapp  F0,5   F1 " * len(noms))
    for o in objets:
        L = ""
        for n in noms:
            r = T[o].get(n)
            L += " " * 54 if r is None else "    {:5.3f}   {:3d}/{:<3d} {:3d} {:4d}/{:<3d} {:3d}  {:5.3f} {:5.3f} {}".format(r["ari"], r["entieres"], r["matieres"], r["pures"], r["separes"], r["couples"], r["groupes"], r["precision"], r["rappel"], "{:5.3f} {:5.3f}".format(*r["f"]) if r["f"] else "           ")
        print(f"{o:15s}{L}")
    for v in VARIANTES if "sneakers" in objets else ():  # hors des moyennes et des totaux
        print(f"\nsneakers, variante {v}" + "".join(f"\n  {n:22s} ARI {r['ari']:.3f}  entières {r['entieres']}/{r['matieres']}  pures {r['pures']}  séparés {r['separes']}/{r['couples']}" for n in noms if (x := T["sneakers"].get(n)) for r in [x["variantes"][v]]))
    J = [o for o in objets if all(T[o].get(n) for n in noms)]
    M = {n: {k: np.array([T[o][n][k] for o in J], float) for k in ("ari", "entieres", "pures", "matieres", "separes", "couples", "groupes", "precision", "rappel")} | {"f": np.array([T[o][n]["f"] for o in J if T[o][n]["f"]])} for n in noms}
    print(f"\n{len(J)} objets, moyennes et totaux")
    for n in noms:
        m = M[n]
        print(f"  {n:22s} ARI {m['ari'].mean():.3f}  entières {int(m['entieres'].sum())}/{int(m['matieres'].sum())}  pures {int(m['pures'].sum())}  séparés {int(m['separes'].sum())}/{int(m['couples'].sum())}  groupes {int(m['groupes'].sum())}  "
              f"précision {m['precision'].mean():.3f}  rappel {m['rappel'].mean():.3f}  F à 0,5 mm {m['f'][:, 0].mean():.3f}  à 1 mm {m['f'][:, 1].mean():.3f}")
    a = noms[0]
    for n in noms[1:]:
        d = M[n]["ari"] - M[a]["ari"]
        e = M[n]["pures"] - M[a]["pures"]
        f = M[n]["f"][:, 0] - M[a]["f"][:, 0]
        print(f"  {n} contre {a} : ARI {d.mean():+.4f} ({(d > 0.005).sum()} hausses, {(d < -0.005).sum()} baisses), entières {int((M[n]['entieres'] - M[a]['entieres']).sum()):+d}, pures {int(e.sum()):+d} ({', '.join(f'{o} {int(x):+d}' for o, x in zip(J, e) if x) or 'aucune ne bouge'}), "
              f"séparés {int((M[n]['separes'] - M[a]['separes']).sum()):+d}, F à 0,5 mm {f.mean():+.4f} ({(f > 0.005).sum()} hausses, {(f < -0.005).sum()} baisses)", flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cartes", nargs="+")
    p.add_argument("--objets", type=lambda t: [o for y in t.split(",") for o in (DEV2 if y == "dev2" else (y,))], default=TOUS)
    p.add_argument("--json", type=Path)
    p.add_argument("--fils", type=int, default=4)
    p.add_argument("--preuve", action="store_true", help="lecture unique des deux objets gardés")
    a = p.parse_args(argv)
    assert "straw_hat" not in a.objets, "straw_hat ne se relit pas"
    assert a.preuve or not set(PREUVES) & set(a.objets), "les deux preuves ne se lisent qu'une fois, avec --preuve, chaîne figée"
    for groupe, nom in ((PREUVES, "les deux preuves"), (PELUCHES, "les peluches d'OpenIllumination (E184)"), (BANC, "les quatre scènes du banc (E156)"), (DEV3, "les dix scènes neuves de dev3")):
        assert not set(groupe) & set(a.objets) or set(a.objets) <= set(groupe), f"{nom} se notent à part"
    cartes = dict(x.split("=", 1) for x in a.cartes)
    T = {o: {} for o in a.objets}
    with ProcessPoolExecutor(a.fils) as ex:
        for o, n, r in ex.map(un, [(o, n, d) for o in a.objets for n, d in cartes.items()]):
            T[o][n] = r
    dire(T, list(cartes), a.objets)
    if a.json:
        a.json.write_text(json.dumps(T, indent=1), encoding="utf-8")


if __name__ == "__main__":
    principal()
