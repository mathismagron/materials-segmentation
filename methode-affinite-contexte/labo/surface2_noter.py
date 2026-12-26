"""Notes de `labo.surface2`.

python -m labo.surface2_noter sim <rasters> <sortie> [--choix choix.json]      # scènes simulées, vérité dans les rasters. Sans `--choix`, choisit
                                                                               # le décalage de chaque approche et l'écrit dans `<sortie>/choix.json`
python -m labo.surface2_noter pc <base> <sortie> --choix choix.json            # sur le PC, vérité en images (`dev2-affinite`, `martine`)

Note d'un objet : moyenne sur ses poses de l'ARI au pixel (à la cellule pour le simulé). Une seule matière : 1 si K = 1, 0 sinon.
Majorité fausse : paires de points que plus de la moitié des poses qui voient les deux décident à tort, chacune lue seule (`vue`). On donne la part
que chaque approche en corrige, et la part des autres paires qu'elle casse.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from donnees.evaluation import ari
from PIL import Image

from affinite_contexte.garde import scene_fermee
from affinite_contexte.lecture import racine
from labo.surface2 import objets_de

PAIRES, VUES_MIN = 300_000, 3


def noter_cas(tous, vrai):
    """(ARI, K prédit) à chaque décalage, et K vrai."""
    m = vrai >= 0
    K = len(np.unique(vrai[m]))
    return [(float(ari(e[m], vrai[m])) if K > 1 else float(len(np.unique(e)) == 1), len(np.unique(e))) for e in tous], K


def verite_sim(fichier):
    return np.asarray(torch.load(fichier, weights_only=False)["e"]).astype(np.int64)


def verite_pc(base, cas, npz):
    """Étiquette de chaque cellule d'un cas : la majorité des pixels annotés qu'elle couvre (même correspondance que `labo.noter_lot2`)."""
    objet, tier, pose, _ = cas.rsplit("_", 3)
    assert not scene_fermee(objet)
    k, d = int(pose[1:]), racine() / base / objet
    v = next(x for x in (d / "verite" / tier / f"pose_{k:02d}", d / "verite" / f"pose_{k:02d}") if (x / "materiau.png").exists())
    t = np.asarray(Image.open(v / "materiau.png"))
    masque = f"mvps/{tier}/masks/pose_{k:02d}.png"  # `dev2` à 24 poses : la vérité est dans `dev2-affinite`, 16 masques dans `dev2-affinite-24`
    masque = d / masque if (d / masque).exists() else racine() / f"{base}-24" / objet / masque
    dedans = np.asarray(Image.open(masque).convert("L")) > 127
    (h, w, q), (y0, x0), cel = npz["forme"], npz["origine"], npz["cellules"]
    y, x = np.nonzero(dedans)
    i = np.searchsorted(cel, ((y - y0) // q) * w + (x - x0) // q)
    lab = t[y, x]
    bon = (lab > 0) & (lab < 255) & (i < len(cel))
    votes = np.zeros((len(cel), 256), np.int32)
    np.add.at(votes, (i[bon], lab[bon]), 1)
    return np.where(votes.sum(1) > 0, votes.argmax(1), -1), (t, dedans, y, x, i)


def majorite(cas, vue_dossier, idx, vrai_points, decalage_vue, graine=0):
    """Paires tirées, leur vérité, et lesquelles sont décidées à tort par la majorité des poses."""
    lab = np.full(idx.shape, -1)
    for j, c in enumerate(cas):
        with np.load(vue_dossier / f"{c}.npz") as z:
            carte = z["tous"][list(z["decalages"]).index(decalage_vue)]
        v = idx[:, j] >= 0
        lab[v, j] = carte[idx[v, j]]
    h = np.random.default_rng(graine)
    bons = np.flatnonzero(vrai_points >= 0)
    a, b = h.choice(bons, PAIRES), h.choice(bons, PAIRES)
    vu = (lab[a] >= 0) & (lab[b] >= 0)
    n = vu.sum(1)
    q = (a != b) & (n >= VUES_MIN)
    a, b, vu, n = a[q], b[q], vu[q], n[q]
    meme = vrai_points[a] == vrai_points[b]
    faux = ((((lab[a] == lab[b]) != meme[:, None]) & vu).sum(1)) > n / 2
    return a, b, meme, faux


def resumer(R, decalages):
    """R : {approche: {objet: (notes [D], K prédits [D], K vrai)}}."""
    for n, r in R.items():
        notes = np.array([x[0] for x in r.values()]).mean(0)
        juste = np.array([[abs(k - x[2]) < 0.5 for k in x[1]] for x in r.values()]).mean(0)
        print(f"  {n:14s}", " ".join(f"{d:g}:{v:.3f}" for d, v in zip(decalages, notes)), "| K juste", " ".join(f"{v:.2f}" for v in juste))


def exporter(a):
    """Au format de `labo.reel.noter` : `<dest>/<approche>/vue` (les cartes vue par vue) et `<dest>/<approche>/3d`, `e` au décalage choisi."""
    choix = json.loads(a.choix.read_text())
    for d in sorted(x for x in a.sortie.iterdir() if x.is_dir() and x.name != "vue" and any(x.glob("*.npz"))):
        for mode, source, nom in (("vue", a.sortie / "vue", "vue"), ("3d", d, d.name)):
            (a.dest / d.name / mode).mkdir(parents=True, exist_ok=True)
            dec = choix.get(nom, choix.get(nom.removesuffix("_proche"), 0.5))
            for f in source.glob("*.npz"):
                if f.name.endswith("_surface.npz"):
                    continue
                with np.load(f) as z:
                    c = {k: z[k] for k in z.files}
                c["e"] = c["tous"][list(c["decalages"]).index(dec)]
                np.savez_compressed(a.dest / d.name / mode / f.name, **c)


def principal(a):
    choix = json.loads(a.choix.read_text()) if a.choix else {}
    dossiers = sorted(d for d in a.sortie.iterdir() if d.is_dir() and any(d.glob("*.npz")))
    cas_objets = {}
    for f in sorted((a.sortie / "a1").glob("*_surface.npz")):
        with np.load(f) as z:
            cas_objets[f.name[:-12]] = [str(c) for c in z["cas"]]
    fichiers = {c: f for v in objets_de(a.rasters).values() for c, f in v} if a.quoi == "sim" else {}
    R, verites, decalages = {}, {}, None
    for objet, cas in cas_objets.items():
        if a.objets and not any(objet.startswith(o) for o in a.objets.split(",")):
            continue
        V = {}
        for c in cas:
            with np.load(a.sortie / "a1" / f"{c}.npz") as z:
                V[c] = verite_sim(fichiers[c]) if a.quoi == "sim" else verite_pc(a.base, c, z)
        for d in dossiers:
            if not all((d / f"{c}.npz").exists() for c in cas):
                continue
            notes, ks, kv = [], [], []
            for c in cas:
                with np.load(d / f"{c}.npz") as z:
                    tous, decalages = z["tous"], [float(x) for x in z["decalages"]]
                if a.quoi == "sim":
                    s, K = noter_cas(tous, V[c])
                else:  # au pixel, comme `labo.noter_lot2`
                    t, dedans, y, x, i = V[c][1]
                    vrai = t[y, x].astype(np.int64)
                    s, K = noter_cas(tous[:, i], np.where((vrai > 0) & (vrai < 255), vrai, -1))
                notes.append([v for v, _ in s]), ks.append([k for _, k in s]), kv.append(K)
            R.setdefault(d.name, {})[objet] = (np.mean(notes, 0), np.mean(ks, 0), float(np.mean(kv)))
        verites[objet] = {c: (v if a.quoi == "sim" else v[0]) for c, v in V.items()}
    print(len(verites), "objets, ARI moyen et K juste à chaque décalage")
    resumer(R, decalages)
    if not a.choix:
        choix = {n: decalages[int(np.array([x[0] for x in r.values()]).mean(0).argmax())] for n, r in R.items()}
        (a.sortie / "choix.json").write_text(json.dumps(choix))
    # Au décalage choisi sur le simulé : note par objet, K trouvé / vrai, majorités fausses
    base = lambda n: n.removesuffix("_proche")
    total = {}
    for objet, cas in cas_objets.items():
        if objet not in verites:
            continue
        with np.load(a.sortie / "a1" / f"{objet}_surface.npz") as z:
            idx, pose, cel = z["idx"], z["pose"], z["cellule"]
        vrai = np.array([verites[objet][cas[k]][c] for k, c in zip(pose, cel)])
        ia, ib, meme, faux = majorite(cas, a.sortie / "vue", idx, vrai, choix.get("vue", 0.5))
        for n in R:
            if n.startswith("vue"):
                continue
            with np.load(a.sortie / n / f"{objet}_surface.npz") as z:
                e = z["matiere"][list(z["decalages"]).index(choix.get(n, choix.get(base(n), 0.5)))]
            juste = (e[ia] == e[ib]) == meme
            t = total.setdefault(n, np.zeros(4))
            t += [(juste & faux).sum(), faux.sum(), (~juste & ~faux).sum(), (~faux).sum()]
    print("\n  approche        décalage   ARI    K juste | majorités fausses : part des paires, corrigées | autres cassées | par objet (ARI, K trouvé/vrai)")
    for n, r in R.items():
        d = choix.get(n, choix.get(base(n), 0.5))
        j = decalages.index(d)
        t = total.get(n)
        maj = f"{t[1] / (t[1] + t[3]):.3f}  {t[0] / max(t[1], 1):.3f} | {t[2] / max(t[3], 1):.3f}" if t is not None else "-"
        detail = "" if len(r) > 16 else " ".join(f"{o[:12]} {x[0][j]:.2f} {x[1][j]:.1f}/{x[2]:.0f}" for o, x in r.items())
        print(f"  {n:14s} {d:5g} {np.mean([x[0][j] for x in r.values()]):8.3f} {np.mean([abs(x[1][j] - x[2]) < 0.5 for x in r.values()]):6.2f} | {maj} | {detail}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    q = p.add_subparsers(dest="quoi", required=True)
    for nom, premier in (("sim", "rasters"), ("pc", "base")):
        c = q.add_parser(nom)
        c.add_argument(premier, type=Path if premier == "rasters" else str)
        c.add_argument("sortie", type=Path)
        c.add_argument("--choix", type=Path)
        c.add_argument("--objets")
    c = q.add_parser("exporter")
    c.add_argument("sortie", type=Path)
    c.add_argument("dest", type=Path)
    c.add_argument("--choix", type=Path, required=True)
    a = p.parse_args()
    exporter(a) if a.quoi == "exporter" else principal(a)
