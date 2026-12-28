"""E111 : `sneakers` coupée en deux zones fixées d'avance, une pour régler, une pour contrôler, et ce qui coûte de l'ARI.

    python -m labo.reel.zones <nom> <dossier de cartes 3d> [<nom> <dossier> ...] [--objet sneakers] [--zone reglage] [--detail]
    python -m labo.reel.zones ... --zone controle --raison "pourquoi cette lecture"

La coupe est le plan qui sépare la chaussure en deux côtés, intérieur et extérieur. Il a été cherché sur la seule vérité, avant toute note, pour que chacune des 14 matières ait une
part de 39 à 60 % de sa surface de chaque côté. Une bande de 5 mm autour du plan ne sert à aucune des deux zones. La méthode lit toujours l'objet entier : seule la note se coupe.
Chaque lecture de la zone de contrôle demande une raison et s'inscrit dans `resultats/e111_lectures_controle.jsonl`.

Limite à garder en tête : les deux côtés portent les mêmes matières. La zone de contrôle dit si un réglage tient sur d'autres points, pas s'il tient sur un autre objet.

Pour les autres objets annotés, `--zone tout`. Sur `plate`, une seule matière, on lit la part de surface détachée à tort.
"""

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np

ICI = Path(__file__).resolve().parent
REGISTRE = Path(os.environ.get("REGISTRE_CONTROLE", ICI.parents[1] / "resultats" / "e111_lectures_controle.jsonl"))
NORMALE, DECALAGE, BANDE = np.array([-0.73952619, -0.4705438, 0.48134145]), -6.28001819, 2.5  # repère du maillage, mm


def cote(points):
    """-1 : zone de réglage, +1 : zone de contrôle, 0 : bande du milieu."""
    s = np.asarray(points, np.float64) @ NORMALE - DECALAGE
    return np.where(s > BANDE, 1, np.where(s < -BANDE, -1, 0))


def ari_table(C):
    """ARI d'une table de contingence [matières, groupes]."""
    c2 = lambda x: (x * (x - 1) / 2).sum()
    n = C.sum()
    s, a, b = c2(C), c2(C.sum(1)), c2(C.sum(0))
    e = a * b / (n * (n - 1) / 2)
    return 1.0 if (a + b) / 2 == e else float((s - e) / ((a + b) / 2 - e))


def table(vrai, predit):
    v, i = np.unique(vrai, return_inverse=True)
    p, j = np.unique(predit, return_inverse=True)
    C = np.zeros((len(v), len(p)))
    np.add.at(C, (i, j), 1)
    return C, v, p


def couts(C, noms):
    """Part des paires de points réunies à tort par couple, coupées à tort par matière, et ce que vaudrait l'ARI si un couple était séparé."""
    n, k = C.sum(), len(C)
    reunies = {(a, b): 200 * float((C[a] * C[b]).sum()) / n**2 for a in range(k) for b in range(a)}
    coupees = {a: 100 * float(C[a].sum() ** 2 - (C[a] ** 2).sum()) / n**2 for a in range(k)}
    gains = {}
    for a, b in reunies:
        D = np.c_[C, np.zeros_like(C)]
        petit = np.where(C[a] < C[b], a, b)
        for t in np.flatnonzero((C[a] > 0) & (C[b] > 0)):
            D[petit[t], C.shape[1] + t], D[petit[t], t] = C[petit[t], t], 0
        gains[a, b] = ari_table(D)
    nom = lambda c: " et ".join(noms[x] for x in c)
    trier = lambda d, m: dict(sorted(d.items(), key=lambda x: -x[1])[:m])
    return {"reunies": {nom(c): round(v, 2) for c, v in trier(reunies, 10).items()}, "coupees": {noms[c]: round(v, 2) for c, v in trier(coupees, 6).items()},
            "ari_si_separe": {nom(c): round(v, 3) for c, v in trier(gains, 8).items()}, "total_reunies": round(sum(reunies.values()), 1), "total_coupees": round(sum(coupees.values()), 1)}


def surface(objet):
    """Points de la surface (les mêmes que `labo.reel.noter`), leur face et leur place, gardés sur le disque."""
    from affinite_contexte.lecture import charger_scene
    from labo.reel.noter import points_surface, racine

    r = json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"][objet]
    f = racine() / "cache" / f"{objet}_{len(r['poses'])}.npz"
    lieux = f.with_name(f"{f.stem}_lieux.npy")
    if not (f.exists() and lieux.exists()):
        scene = charger_scene(r["jeu"], objet, r["tier"])
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists():
            np.savez_compressed(f, **points_surface(scene, r["poses"]))
        with np.load(f) as z:
            np.save(lieux, scene.rayons.sommets[scene.rayons.faces[z["faces"]]].mean(1).astype(np.float32))
    with np.load(f) as z:
        return r, dict(z), np.load(lieux)


def etiquettes(objet, dossier, r, s):
    from donnees import geometrie

    from labo.reel.noter import carte_pleine, voter_points

    g = geometrie.charger(r["jeu"], objet, r["tier"])
    noms = [f"{objet}_{r['tier']}_p{k:02d}_v8.npz" for k in r["poses"]]
    return voter_points([carte_pleine(dossier / n, g.masque(k).shape)[0] for n, k in zip(noms, r["poses"])], s["lignes"], s["colonnes"])


def noter(objet, dossier, zone, detail=False):
    """Notes de la surface dans une zone : ARI principal et variantes, nombre de groupes de plus de 1 %, part détachée du plus grand groupe."""
    from donnees import annotation, zones

    r, s, P = surface(objet)
    e = etiquettes(objet, Path(dossier), r, s)
    base = annotation.dossier_verite(r["jeu"], objet)
    legende = json.loads((base / "materiaux.json").read_text(encoding="utf-8"))
    lire = lambda n: np.asarray(np.load(base / f"{n}_faces.npy", mmap_mode="r")[s["faces"]]) if (base / f"{n}_faces.npy").exists() else None
    mat, zone_faces = lire("materiau"), lire("zone")
    ici = np.ones(len(e), bool) if zone == "tout" else cote(P) == (1 if zone == "controle" else -1)
    noms = {i: m["nom"] for i, m in enumerate(legende["materiaux"], 1)}
    notes = {}
    for v in [None, *(zones.variantes(legende) if zone_faces is not None else ())]:
        vrai = zones.lecture_carte(legende, mat, zone_faces, v) if zone_faces is not None else mat
        g = ici & (vrai > 0) & (vrai != 255) & (e > 0)
        C, m, _ = table(vrai[g], e[g])
        part = C.sum(0) / C.sum()
        notes[v or "principale"] = {"ari": ari_table(C), "groupes": int((part > 0.01).sum()), "matieres": len(m), "detachee": float(1 - part.max())}
        if v is None and detail:
            o = np.argsort(-C.sum(0))[:9]
            lignes = {noms.get(int(x), str(x)): [round(100 * float(c.sum() / C.sum()), 1), *(int(round(100 * y / c.sum())) for y in c[o])] for x, c in zip(m, C)}
            notes["detail"] = {"groupes": [round(100 * float(x), 1) for x in part[o]], "lignes": lignes, **couts(C, [noms.get(int(x), str(x)) for x in m])}
    return notes


def inscrire(nom, objet, raison, notes):
    REGISTRE.parent.mkdir(parents=True, exist_ok=True)
    with REGISTRE.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"date": time.strftime("%Y-%m-%d %H:%M", time.gmtime()), "nom": nom, "objet": objet, "raison": raison, "ari": round(notes["principale"]["ari"], 4)}, ensure_ascii=False) + "\n")


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cartes", nargs="+", help="nom puis dossier, autant de fois que voulu")
    p.add_argument("--objet", default="sneakers")
    p.add_argument("--zone", default="reglage", choices=("reglage", "controle", "tout"))
    p.add_argument("--raison")
    p.add_argument("--detail", action="store_true")
    p.add_argument("--json", type=Path)
    a = p.parse_args()
    assert len(a.cartes) % 2 == 0, "un nom et un dossier par carte"
    if a.objet == "sneakers":
        assert a.zone != "tout" or a.raison, "la note de l'objet entier lit aussi la zone de contrôle : donner --raison"
        assert a.zone != "controle" or a.raison, "chaque lecture de la zone de contrôle se justifie : --raison"
        assert not (a.detail and a.zone != "reglage"), "le détail ne se lit que sur la zone de réglage"
    R = {}
    for nom, dossier in zip(a.cartes[::2], a.cartes[1::2]):
        R[nom] = n = noter(a.objet, dossier, a.zone, a.detail)
        if a.objet == "sneakers" and a.zone != "reglage":
            inscrire(nom, a.objet, a.raison, n)
        print(f"{nom:32s} {a.objet} {a.zone} " + "  ".join(f"{v} {x['ari']:.3f}" for v, x in n.items() if v != "detail") + f"  groupes {n['principale']['groupes']} pour {n['principale']['matieres']}, détaché {n['principale']['detachee']:.3f}", flush=True)
        if a.detail:
            d = n["detail"]
            print(f"{'groupes, % de la surface':>28s}      " + "".join(f"{x:6.1f}" for x in d["groupes"]))
            for m, l in d["lignes"].items():
                print(f"{m[:28]:>28s} {l[0]:4.1f} " + "".join(f"{x:6d}" for x in l[1:]))
            for c in ("reunies", "coupees", "ari_si_separe"):
                print(c, d[c])
    if a.json:
        a.json.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
