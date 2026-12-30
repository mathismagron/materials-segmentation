"""E111 : `sneakers` coupée en deux zones fixées d'avance, une pour régler, une pour contrôler, et ce qui coûte de l'ARI.

    python -m labo.reel.zones <nom> <dossier de cartes 3d> [<nom> <dossier> ...] [--objet sneakers] [--zone reglage] [--detail]
    python -m labo.reel.zones ... --zone controle --raison "pourquoi cette lecture"

La coupe est le plan qui sépare la chaussure en deux côtés, intérieur et extérieur. Il a été cherché sur la seule vérité, avant toute note, pour que chacune des 14 matières ait une
part de 39 à 60 % de sa surface de chaque côté. Une bande de 5 mm autour du plan ne sert à aucune des deux zones. La méthode lit toujours l'objet entier : seule la note se coupe.
Chaque lecture de la zone de contrôle demande une raison et s'inscrit dans `resultats/e111_lectures_controle.jsonl`.

**L'ARI seul ne prouve rien sur cet objet.** Il y a tant de matières que couper au hasard une carte trop grossière la fait monter : la chaîne d'E109 passe de 0,32 à 0,40 en moyenne, et à 0,49 au mieux, quand on la coupe en quatre
bandes sans regarder les matières. Chaque note donne donc aussi (`temoins`) : ce que valent des bandes au hasard aux mêmes tailles de groupes, ce que vaut la carte t13 coupée au hasard en autant de groupes
que la carte notée, et combien de matières restent entières et de couples sont séparés.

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


def separation(C):
    """Matières entières (80 % de leur surface dans un groupe) et couples de matières que leur groupe principal sépare, dont ceux où aucune des deux n'est à plus de 20 % dans le groupe de l'autre.
    `pures` : matières entières dont le groupe est fait d'elles à 80 % au moins. « Entière » seule récompense les fusions : une carte à un seul groupe les garde toutes."""
    F, g = C / C.sum(1, keepdims=True), C.argmax(1)
    pur = (C / C.sum(0, keepdims=True).clip(1e-12))[np.arange(len(C)), g]
    n = len(C)
    nets = sum(g[a] != g[b] and F[a, g[b]] < 0.2 and F[b, g[a]] < 0.2 for a in range(n) for b in range(a))
    return {"entieres": int((F.max(1) >= 0.8).sum()), "pures": int(((F.max(1) >= 0.8) & (pur >= 0.8)).sum()), "separes": int(nets), "couples": n * (n - 1) // 2}


def temoins(vrai, e, P, reference=None, tirages=200, graine=0):
    """Ce que vaut le hasard. `bandes` : mêmes tailles de groupes, posées en bandes le long d'une direction au hasard. `reference` (étiquettes d'une carte connue) : cette carte coupée en bandes jusqu'au même nombre
    de groupes de plus de 1 %. Rend la moyenne et le 95e centile de l'ARI."""
    h, r = np.random.default_rng(graine), {}
    tailles = np.bincount(np.unique(e, return_inverse=True)[1])
    gros = lambda l: int((np.bincount(np.unique(l, return_inverse=True)[1]) > 0.01 * len(l)).sum())
    ari = lambda l: ari_table(table(vrai, l)[0])
    resumer = lambda T: {"moyenne": float(np.mean(T)), "c95": float(np.quantile(T, 0.95))}
    T = []
    for _ in range(tirages):
        l = np.empty(len(e), int)
        l[np.argsort(P @ h.normal(size=3))] = np.concatenate([np.full(tailles[k], k) for k in h.permutation(len(tailles))])
        T.append(ari(l))
    r["bandes"] = resumer(T)
    if reference is not None:
        ref, voulu, T = np.unique(reference, return_inverse=True)[1], gros(e), []
        for _ in range(tirages):
            l, n = ref.copy(), ref.max() + 1
            while gros(l) < voulu:  # couper en deux, à un endroit au hasard, un groupe tiré selon sa taille
                k = l[h.integers(len(l))]
                i = np.flatnonzero(l == k)
                t = P[i] @ h.normal(size=3)
                l[i[t > np.quantile(t, h.uniform(0.2, 0.8))]] = n
                n += 1
            T.append(ari(l))
        r["reference_coupee"] = {**resumer(T), "sans_coupe": ari(ref)}
    return r


def ecarts(vrai, cartes, P, morceaux=40, tirages=2000, graine=0):
    """Intervalles à 95 % : la surface se coupe en morceaux, que l'on retire au hasard avec remise. Rend, par carte, (ARI, bas, haut), puis son écart à la première carte (écart, bas, haut)."""
    from scipy.cluster.vq import kmeans2

    q = kmeans2(np.asarray(P, float), morceaux, minit="++", seed=graine)[1]
    v = np.unique(vrai, return_inverse=True)[1]
    T = {}
    for nom, e in cartes.items():
        k = np.unique(e, return_inverse=True)[1]
        T[nom] = np.zeros((morceaux, v.max() + 1, k.max() + 1))
        np.add.at(T[nom], (q, v, k), 1)
    W = np.random.default_rng(graine).multinomial(morceaux, np.full(morceaux, 1 / morceaux), tirages)
    A = {n: np.array([ari_table(np.tensordot(w, t, 1)) for w in W]) for n, t in T.items()}
    plein, premier = {n: ari_table(t.sum(0)) for n, t in T.items()}, next(iter(T))
    borne = lambda x: (float(np.quantile(x, 0.025)), float(np.quantile(x, 0.975)))
    return {n: {"ari": (plein[n], *borne(A[n])), "ecart": (plein[premier] - plein[n], *borne(A[premier] - A[n]))} for n in T}


def surface(objet):
    """Points de la surface (les mêmes que `labo.reel.noter`), leur face et leur place, gardés sur le disque."""
    from affinite_contexte.lecture import charger_scene
    from labo.reel.noter import points_surface, racine

    r = json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"][objet]
    f = racine() / "cache" / f"{objet}_{len(r['poses'])}_endroit.npz"  # E161 : sans les points vus de dos, d'où un autre nom que l'ancien cache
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


def noter(objet, dossier, zone, detail=False, reference=None):
    """Notes de la surface dans une zone : ARI principal et variantes, nombre de groupes de plus de 1 %, part détachée du plus grand groupe. `reference` : dossier d'une carte connue, pour les témoins."""
    from donnees import annotation, zones

    r, s, P = surface(objet)
    e = etiquettes(objet, Path(dossier), r, s)
    base = annotation.dossier_verite(r["jeu"], objet)
    legende = json.loads((base / "materiaux.json").read_text(encoding="utf-8"))
    lire = lambda n: np.asarray(np.load(base / f"{n}_faces.npy", mmap_mode="r")[s["faces"]]) if (base / f"{n}_faces.npy").exists() else None
    mat, zone_faces = lire("materiau"), lire("zone")
    ici = np.ones(len(e), bool) if zone == "tout" else cote(P) == (1 if zone == "controle" else -1)
    noms = {i: m["nom"] for i, m in enumerate(legende["materiaux"], 1)}
    ref = etiquettes(objet, Path(reference), r, s) if reference else None
    notes = {}
    for v in [None, *(zones.variantes(legende) if zone_faces is not None else ())]:
        vrai = zones.lecture_carte(legende, mat, zone_faces, v) if zone_faces is not None else mat
        g = ici & (vrai > 0) & (vrai != 255) & (e > 0)
        C, m, _ = table(vrai[g], e[g])
        part = C.sum(0) / C.sum()
        notes[v or "principale"] = {"ari": ari_table(C), "groupes": int((part > 0.01).sum()), "matieres": len(m), "detachee": float(1 - part.max()), **separation(C)}
        if v is None and reference is not None:
            g &= ref > 0
            notes["temoins"] = temoins(vrai[g], e[g], P[g], ref[g])
        if v is None and detail:
            o = np.argsort(-C.sum(0))[:9]
            lignes = {noms.get(int(x), str(x)): [round(100 * float(c.sum() / C.sum()), 1), *(int(round(100 * y / c.sum())) for y in c[o])] for x, c in zip(m, C)}
            notes["detail"] = {"groupes": [round(100 * float(x), 1) for x in part[o]], "lignes": lignes, **couts(C, [noms.get(int(x), str(x)) for x in m])}
    return notes


def lire_zone(objet, dossiers, zone):
    """Matière vraie (lecture principale), étiquettes de chaque carte et place des points sûrs d'une zone."""
    from donnees import annotation, zones

    r, s, P = surface(objet)
    base = annotation.dossier_verite(r["jeu"], objet)
    legende = json.loads((base / "materiaux.json").read_text(encoding="utf-8"))
    lire = lambda n: np.asarray(np.load(base / f"{n}_faces.npy", mmap_mode="r")[s["faces"]]) if (base / f"{n}_faces.npy").exists() else None
    mat, zone_faces = lire("materiau"), lire("zone")
    vrai = zones.lecture_carte(legende, mat, zone_faces, None) if zone_faces is not None else mat
    E = [etiquettes(objet, Path(d), r, s) for d in dossiers]
    ici = np.ones(len(vrai), bool) if zone == "tout" else cote(P) == (1 if zone == "controle" else -1)
    g = ici & (vrai > 0) & (vrai != 255) & np.all([e > 0 for e in E], 0)
    return vrai[g], [e[g] for e in E], P[g]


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
    p.add_argument("--reference", type=Path, help="cartes 3d de t13 : donne les témoins au hasard")
    p.add_argument("--ecarts", action="store_true", help="intervalles à 95 % de chaque note et de son écart à la première carte")
    p.add_argument("--json", type=Path)
    a = p.parse_args()
    assert len(a.cartes) % 2 == 0, "un nom et un dossier par carte"
    if a.objet == "sneakers":
        assert a.zone != "tout" or a.raison, "la note de l'objet entier lit aussi la zone de contrôle : donner --raison"
        assert a.zone != "controle" or a.raison, "chaque lecture de la zone de contrôle se justifie : --raison"
        assert not (a.detail and a.zone != "reglage"), "le détail ne se lit que sur la zone de réglage"
    R = {}
    for nom, dossier in zip(a.cartes[::2], a.cartes[1::2]):
        R[nom] = n = noter(a.objet, dossier, a.zone, a.detail, a.reference)
        if a.objet == "sneakers" and a.zone != "reglage":
            inscrire(nom, a.objet, a.raison, n)
        print(f"{nom:32s} {a.objet} {a.zone} " + "  ".join(f"{v} {x['ari']:.3f}" for v, x in n.items() if v not in ("detail", "temoins"))
              + "  groupes {groupes} pour {matieres}, entières {entieres}, couples séparés {separes} sur {couples}, détaché {detachee:.3f}".format(**n["principale"]), flush=True)
        if a.reference:
            b, c = n["temoins"]["bandes"], n["temoins"]["reference_coupee"]
            print(f"{'':32s} hasard : bandes {b['moyenne']:.3f} (95e {b['c95']:.3f}), t13 coupée au hasard en autant de groupes {c['moyenne']:.3f} (95e {c['c95']:.3f}, sans coupe {c['sans_coupe']:.3f})", flush=True)
        if a.detail:
            d = n["detail"]
            print(f"{'groupes, % de la surface':>28s}      " + "".join(f"{x:6.1f}" for x in d["groupes"]))
            for m, l in d["lignes"].items():
                print(f"{m[:28]:>28s} {l[0]:4.1f} " + "".join(f"{x:6d}" for x in l[1:]))
            for c in ("reunies", "coupees", "ari_si_separe"):
                print(c, d[c])
    if a.ecarts:
        noms, dossiers = a.cartes[::2], a.cartes[1::2]
        vrai, E, P = lire_zone(a.objet, dossiers, a.zone)
        print(f"\n{'intervalles à 95 %, 40 morceaux':32s}{'ARI':>8s}{'':16s}{'écart de ' + noms[0]:>24s}")
        R["ecarts"] = ecarts(vrai, dict(zip(noms, E)), P)
        for n, x in R["ecarts"].items():
            print("{:32s}{:8.3f} [{:.3f} ; {:.3f}] {:+12.3f} [{:+.3f} ; {:+.3f}]".format(n, *x["ari"], *x["ecart"]))
    if a.json:
        a.json.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
