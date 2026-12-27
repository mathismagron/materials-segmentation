"""Les pièces Python de `evaluer.sh`.

Sur la machine : `choisir <lectures de contrôle>` (décalage), `extraire <surface2> <sortie> <décalage>`, `comparer <rasters neufs> <anciens>`.
Sur le PC : `resumer <dossier de l'évaluation>`, avec le paquet `donnees` à jour dans PYTHONPATH.
"""

import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

DEV2 = "dev2-affinite"
REELS = {"dev": ("moka_pot", "minotaur", "buddha"), "sneakers": ("sneakers",)}.get(os.environ.get("OBJETS_REELS"), ("moka_pot", "minotaur", "buddha", "sneakers"))


def choisir(dossier):
    """Règle d'E084 : le décalage de la meilleure note moyenne sur les scènes simulées, une scène à une matière valant 1 si elle reste entière."""
    from donnees.evaluation import ari

    R, d = [], None
    for f in sorted(dossier.glob("9*.npz")):
        with np.load(f) as z:
            v, tous, d = z["vrai"], z["tous"], z["decalages"]
        m = v >= 0
        K = len(np.unique(v[m]))
        R.append([float(ari(e[m], v[m])) if K > 1 else float(len(np.unique(e)) == 1) for e in tous])
    assert R, f"aucune lecture de contrôle dans {dossier}"
    notes = np.mean(R, 0)
    print(json.dumps({"decalage": float(d[int(notes.argmax())]), "lectures": len(R), "ari": {f"{x:g}": round(float(n), 4) for x, n in zip(d, notes)}}))


def extraire(brut, sortie, decalage):
    """Cartes de `labo.surface2` au décalage retenu, au format de `labo.surface`. « auto » : la carte au niveau que `surface2` a lu sur l'objet."""
    sortie.mkdir(parents=True, exist_ok=True)
    for f in sorted(brut.glob("*_p*_v8.npz")):
        with np.load(f) as z:
            d = [round(float(x), 3) for x in z["decalages"]]
            i = d.index(99.0 if decalage == "auto" else round(float(decalage), 3))
            t = z["tous"][i]
            np.savez_compressed(sortie / f.name, e=t, tous=t[None], decalages=np.array([d[i]]), **{k: z[k] for k in ("forme", "origine", "cellules")})


def comparer(neufs, anciens):
    """Les rasters refaits avec les mesures en plus contiennent-ils les mêmes 119 mesures qu'avant ? Deux extractions sur GPU diffèrent déjà d'arrondis."""
    import torch

    n, total, loin, pire, formes = 0, 0, 0, 0.0, set()
    for f in sorted(anciens.glob("*.pt")):
        a, b = (torch.load(d / f.name, weights_only=False) for d in (anciens, neufs))
        n += 1
        for c in ("x", "relief", "q", "masque", "P", "N"):
            u, v = torch.as_tensor(a[c]).float(), torch.as_tensor(b[c]).float()
            if u.shape != v.shape:
                formes.add(c)
                continue
            e = (u - v).abs().nan_to_num()
            total, loin, pire = total + e.numel(), loin + int((e > 0.01).sum()), max(pire, float(e.max()))
    print(f"{n} rasters comparés aux anciens : {loin} valeurs sur {total} à plus de 0,01 ({loin / max(total, 1):.1e}), écart au plus {pire:.2f}"
          + (f", formes différentes : {sorted(formes)}" if formes else ""))


def note_dev2(dossier):
    """`dev2` au protocole E084 : moyenne par objet puis des objets, part de lectures au bon nombre de matières."""
    from labo.noter_lot2 import noter

    R, decalages = {}, None
    for f in sorted((dossier / "dev2").glob("*.npz")):
        K, s, decalages = noter(f, DEV2)
        R[f.stem] = (K, s)
    assert len(R) == 96, f"{len(R)} lectures de dev2 au lieu de 96"
    objets = sorted({n.rsplit("_", 3)[0] for n in R})
    sortie = {}
    for j, d in enumerate(decalages):
        par = {o: float(np.mean([s[j][0] for n, (_, s) in R.items() if n.rsplit("_", 3)[0] == o])) for o in objets}
        sortie[f"{d:g}"] = {"ari": float(np.mean(list(par.values()))), "sans_d02": float(np.mean([v for o, v in par.items() if not o.startswith("d02")])),
                           "k_juste": float(np.mean([s[j][1] == K for K, s in R.values()])), "objets": par}
    return sortie


def note_reel(dossier, decalage, points):
    from labo.reel.noter import ICI, noter_objet

    table = json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"]
    with ProcessPoolExecutor(len(REELS)) as ex:
        f = {o: ex.submit(noter_objet, o, table[o]["jeu"], table[o]["tier"], table[o]["poses"], dossier, decalage, points) for o in REELS}
    return {o: x.result() for o, x in f.items()}


def resumer(a):
    d = a.dossier
    decalage = float((d / "decalage").read_text())
    controle = json.loads((d / "controle.json").read_text()) if (d / "controle.json").exists() else None
    dev2 = note_dev2(d) if REELS != ("sneakers",) else None  # la preuve finale se lit seule
    reel = note_reel(d, decalage, d.parent / "points")
    cle = None if dev2 is None else f"{decalage:g}" if f"{decalage:g}" in dev2 else "0.5"
    moyennes = {m: {s: float(np.mean([reel[o][m]["principale"]["ari"] for o in objs])) for s, objs in (("quatre", REELS), ("trois_dev", REELS[:3]))}
                for m in ("vue", "3d")}
    surface = float(np.mean([reel[o]["3d"]["surface"]["principale"]["ari"] for o in REELS]))
    temps = dict(x.split() for x in (d / "temps.txt").read_text().splitlines())
    r = {"nom": d.name, "poids": a.poids, "lecture": a.lecture, "surface": a.surface, "decalage": decalage, "controle": controle,
         "dev2": dev2 and dev2[cle], "dev2_par_decalage": {k: {c: v[c] for c in ("ari", "sans_d02", "k_juste")} for k, v in (dev2 or {}).items()},
         "reel": reel, "moyennes": moyennes, "moyenne_surface": surface, "temps_machine_s": temps, "temps_total_s": a.secondes,
         "rasters": (d.parent / "comparaison.txt").read_text(encoding="utf-8").strip()}
    (d / "resume.json").write_text(json.dumps(r, indent=1), encoding="utf-8")

    D = dev2 and dev2[cle]
    lignes = [
        f"{d.name} : lecture {a.lecture}, surface {a.surface}, décalage {decalage:g} "
        + (f"(contrôle, {controle['lectures']} lectures, ARI " + " ".join(f"{k}:{v:.3f}" for k, v in controle["ari"].items()) + ")" if controle else "(imposé)"),
        *([] if D is None else [f"dev2 {D['ari']:.3f} | sans d02 {D['sans_d02']:.3f} | K juste {D['k_juste']:.2f}" + ("" if cle == f"{decalage:g}" else " (au décalage 0,5)"),
        "dev2 par décalage : " + " ".join(f"{k}:{v['ari']:.3f}" for k, v in dev2.items()),
        "dev2 : " + " ".join(f"{o.split('_')[0]} {v:.2f}" for o, v in D["objets"].items())]),
        "objet     | vue ARI  K/vrai  accord | carte ARI  K surf/vrai  ARI surface",
    ]
    for o in REELS:
        v, t = reel[o]["vue"], reel[o]["3d"]
        V, T, S = v["principale"], t["principale"], t["surface"]["principale"]
        lignes.append(f"{o:9s} | {V['ari']:.3f}  {V['k_predit']:.1f}/{V['k_vrai']:.1f}  {v.get('accord', float('nan')):.2f} | "
                      f"{T['ari']:.3f}  {S['k_predit']}/{S['k_vrai']}  {S['ari']:.3f}")
    m = moyennes
    lignes += [
        f"moyenne {len(REELS)} objets : vue {m['vue']['quatre']:.3f}, carte {m['3d']['quatre']:.3f}, surface {surface:.3f} | 3 de dev : vue {m['vue']['trois_dev']:.3f}, "
        f"carte {m['3d']['trois_dev']:.3f}",
        "repères E085 : réseau dev2 0,913, réel vue 0,435 (N et N2), t13 0,57 vue et 0,60 carte, accord moka 0,75 et sneakers 0,60",
        "rasters : " + r["rasters"][:200],
        "temps machine cumulé (s) : " + ", ".join(f"{k} {v}" for k, v in temps.items()) + f" | total {a.secondes} s",
    ]
    (d / "resume.txt").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    print("\n".join(lignes))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="quoi", required=True)
    s.add_parser("choisir").add_argument("dossier", type=Path)
    q = s.add_parser("extraire")
    q.add_argument("brut", type=Path)
    q.add_argument("sortie", type=Path)
    q.add_argument("decalage", help="un nombre, ou auto")
    q = s.add_parser("comparer")
    q.add_argument("neufs", type=Path)
    q.add_argument("anciens", type=Path)
    q = s.add_parser("resumer")
    q.add_argument("dossier", type=Path)
    q.add_argument("--poids", default="")
    q.add_argument("--lecture", default="cadres")
    q.add_argument("--surface", default="surface")
    q.add_argument("--secondes", type=int, default=0)
    a = p.parse_args()
    if a.quoi == "choisir":
        choisir(a.dossier)
    elif a.quoi == "extraire":
        extraire(a.brut, a.sortie, a.decalage)
    elif a.quoi == "comparer":
        comparer(a.neufs, a.anciens)
    else:
        resumer(a)
