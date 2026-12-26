"""E085, le grain du traceur trompe-t-il le réseau ?

python -m labo.sim2.grain scenes <dossier> --n 60                      les scènes de contrôle, à partir de 95000, toutes familles
python -m labo.sim2.grain tracer <dossier> nom:ref,autres[:fois[:remede]]...   chaque niveau avec deux graines de rayons. Le premier est la référence
python -m labo.sim2.grain lire <dossier> --poids N.pt,N2.pt            les cartes de chaque niveau et graine
python -m labo.sim2.grain bilan <dossier>                              accords, ARI, mesures, contraste fin et raccourci « métal »

Seul le tirage des rayons change entre les deux graines : la scène et les défauts de prise de vue sont les mêmes.
"""

import argparse
import json
import random
import subprocess
import sys
import time
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import torch

GRAINE = 95000
ECHELLES = (1, 2, 4)
def _groupes():
    """Place de chaque groupe de mesures dans une cellule : les canaux de `descripteurs`, la couleur, puis le relief moyen."""
    from affinite_contexte.descripteurs import N_CANAUX, N_RELIEF, N_TEXTURE, TRANCHES

    g, debut = {}, 0
    b = len(TRANCHES)
    for nom, n in (("cavité", 2), ("fins", 2 * b), ("texture", N_TEXTURE), ("allure", b), ("profil", 2 * b), ("profil_ref", 2 * b), ("teinte", 4), ("stats", 9), ("forme", 7), ("couleur", 3), ("relief", N_RELIEF)):
        g[nom], debut = (debut, debut + n), debut + n
    assert g["forme"][1] == N_CANAUX
    return g


def scenes(a):
    from labo.sim2.produire import _ouvrier
    from labo.sim2.usine import FAMILLES

    d = a.dossier / "scenes"
    d.mkdir(parents=True, exist_ok=True)
    noms = list(FAMILLES)
    ctx = get_context("spawn")
    entree, sortie = ctx.Queue(), ctx.Queue()
    for i in range(a.n):
        entree.put((GRAINE + i, noms[i % len(noms)], None))
    for _ in range(a.coeurs):
        entree.put(None)
    ouvriers = [ctx.Process(target=_ouvrier, args=(entree, sortie, a.racine), daemon=True) for _ in range(a.coeurs)]
    [o.start() for o in ouvriers]
    for _ in range(a.n):
        n, desc, geo, _dt = sortie.get()
        if desc is None:
            print("ECHEC", n, geo.strip().splitlines()[-1], flush=True)
            continue
        torch.save({"desc": desc, "geo": geo}, d / f"{n}.pt")
    print(len(list(d.glob("*.pt"))), "scènes", flush=True)


def passe_haut(lot):
    """Luminance de chaque LED sur la grille des pixels, puis son passe-haut masqué à chaque échelle : [3, L, H q, W q], et le niveau local."""
    from affinite_contexte.descripteurs import _flou, luminance

    h, w = lot.H * lot.q, lot.W * lot.q
    y = luminance(lot.Y)
    im = y.new_zeros(y.shape[1], h * w)
    im[:, lot.px] = y.T
    m = y.new_zeros(1, h * w)
    m[0, lot.px[lot.Ng.abs().sum(-1) > 0]] = 1
    im, m = im.view(-1, h, w), m.view(1, h, w)
    flous = [_flou(im * m, s) / _flou(m, s).clamp_min(1e-3) for s in ECHELLES]
    return torch.stack([(im - f) * m for f in flous]), flous[-1]


def tracer(a):
    from affinite_contexte.modele import rasteriser
    from labo.sim2 import traceur as T
    from labo.sim2.mesurer import mesurer, prise_de
    from labo.trace.extraire import compacter

    niveaux = []
    for x in a.niveaux:
        nom, spp, *reste = x.split(":")
        niveaux.append((nom, tuple(map(int, spp.split(","))), int(reste[0]) if reste and reste[0] else 3, reste[1] if len(reste) > 1 else ""))
    fichiers = sorted((a.dossier / "scenes").glob("*.pt"))[: a.n]
    if all(x[0] != "ref" for x in niveaux):  # essais ajoutés après coup : les scènes dont la référence est là, et qui ne sont pas déjà faites
        fichiers = [f for f in fichiers if (a.dossier / "cibles" / f"{f.stem}.pt").exists() and not (a.dossier / "r" / f"{niveaux[-1][0]}_b" / f"{f.stem}_0.pt").exists()]
    if not fichiers:
        return
    base = T.tracer_net
    cibles = a.dossier / "cibles"  # le contraste de la référence, gardé pour les essais suivants
    cibles.mkdir(exist_ok=True)
    for rang, f in enumerate([fichiers[0], *fichiers]):  # la première passe, jetée, compile les noyaux
        n = int(f.stem)
        x = torch.load(f, weights_only=False)
        desc, geo = x["desc"], x["geo"]
        sc = T.Scene(desc, geo)
        prise = prise_de(desc, sc, geo)
        V = len(desc["C"])
        vues = [0, *sorted(random.Random(n).sample(range(1, V), min(7, V - 1)))]
        metal_face = torch.tensor([float(m["metal"]) for m in desc["mats"]], device="cuda")[sc.matiere]
        ref, bilan = [], {}
        for nom, spp, fois, remede in niveaux:
            T.tracer_net = lambda s, fois=fois, **k: base(s, fois=fois, **k)
            for g in "ab":
                torch.cuda.synchronize()
                t = time.time()
                r = mesurer(sc, 0, vues, spp, prise, graine=n + (g == "b") * 500_000, remede=remede)
                if r is None:
                    break
                lot, e, face, place = r
                torch.cuda.synchronize()
                t_trace = time.time() - t
                q = rasteriser(lot)
                torch.cuda.synchronize()
                t_tout = time.time() - t
                carte = torch.full(q.masque.shape, -1, dtype=torch.long, device="cuda")
                carte[lot.grille // lot.W, lot.grille % lot.W] = torch.arange(len(lot.grille), device="cuda")
                o = carte[q.masque > 0]
                h, loin = passe_haut(lot)
                niveau = float(loin[loin > 0].mean())
                h = h / niveau
                if nom == "ref":
                    ref.append(h)
                # Contraste fin par cellule, et part de métal de sa matière
                c = (h.abs() / (loin / niveau + 0.05)).clamp(max=2).mean(1).flatten(1)[:, lot.px].T
                nc = len(lot.grille)
                compte = torch.bincount(lot.cellule, minlength=nc).clamp_min(1)
                cf = c.new_zeros(nc, 3).index_add_(0, lot.cellule, c) / compte[:, None]
                metal = torch.where(face >= 0, metal_face[face.clamp_min(0)], 0.0)  # `face` est celle de chaque cellule
                d = {**compacter(q), "e": e[o].to(torch.int8).cpu(), "P": lot.P[lot.rep][o].half().cpu(), "N": lot.Ng[lot.rep][o].half().cpu(), "ref": 0, "vues": 8,
                     "contraste": torch.log(cf[o] + 1e-4).half().cpu(), "metal": metal[o].cpu() > 0.5, "famille": desc["famille"]}
                dossier = a.dossier / "r" / f"{nom}_{g}"
                dossier.mkdir(parents=True, exist_ok=True)
                torch.save(d, dossier / f"{n}_0.pt")
                bilan[f"{nom}_{g}"] = {"trace": t_trace, "tout": t_tout, "h": h}
            else:
                continue
            break
        T.tracer_net = base
        if rang == 0 or not bilan:
            continue
        # Gain de contraste : projection sur la référence, débarrassée de son bruit par le produit de ses deux graines
        if ref:
            cible, denom = (ref[0] + ref[1]) / 2, (ref[0] * ref[1]).sum((1, 2, 3)).clamp_min(1e-12)
            torch.save({"cible": cible.half(), "denom": denom}, cibles / f"{n}.pt")
        else:
            x = torch.load(cibles / f"{n}.pt", map_location="cuda", weights_only=False)
            cible, denom = x["cible"].float(), x["denom"]
        sortie = {k: {"trace": v["trace"], "tout": v["tout"], "gain": ((v["h"] * cible).sum((1, 2, 3)) / denom).tolist(), "rms": ((v["h"] ** 2).sum((1, 2, 3)) / denom).sqrt().tolist()}
                  for k, v in bilan.items()}
        for k in ("ref_a", "ref_b"):  # la référence ne se projette pas sur elle-même : son gain vaut 1, son rapport quadratique montre son propre grain
            if k in sortie:
                sortie[k]["gain"] = [1.0] * 3
        j = a.dossier / "temps.jsonl"
        with open(j, "a") as h_:
            h_.write(json.dumps({"n": n, "famille": desc["famille"], "niveaux": sortie}) + "\n")
        del ref, bilan, sc
        print(n, desc["famille"], len(lot.grille), " ".join(f"{k} {v['tout']:.2f}" for k, v in sortie.items() if k.endswith("_a")), flush=True)


def sources(a):
    """D'où vient le grain de la vue de référence : lumière directe, indirecte, indirecte filtrée, en métal et ailleurs. Écart des deux graines, rapporté à l'intensité."""
    from labo.sim2 import debruit
    from labo.sim2 import traceur as T
    from labo.sim2.mesurer import mesurer, prise_de

    base, filtre, lu, attend = T.tracer_net, debruit.indirect, [], [False]

    def tracer_net(sc, **k):
        r = base(sc, **k)
        if attend[0]:  # le premier appel de `mesurer` est la vue de référence
            attend[0] = False
            lu.append([x.clone() for x in r[:3]])
        return r

    def indirect(*x, **k):
        r = filtre(*x, **k)
        if x[0].shape[1] == 1:
            lu[-1] += [r[:, 0].clone(), x[3], x[4], x[7]]  # indirect filtré, place, forme, matière
        return r

    T.tracer_net, debruit.indirect = tracer_net, indirect
    somme = {}
    for f in sorted((a.dossier / "scenes").glob("*.pt"))[: a.n]:
        x = torch.load(f, weights_only=False)
        sc = T.Scene(x["desc"], x["geo"])
        prise, n, lu = prise_de(x["desc"], sc, x["geo"]), int(f.stem), []
        V = len(x["desc"]["C"])
        for g in (n, n + 500_000):
            attend[0] = True
            mesurer(sc, 0, [0, *range(1, min(V, 2))], (64, 48), prise, graine=g, remede="+".join(["debruit", *a.niveaux]))
        (Da, Aa, Ba, Fa, place, forme, mat), (Db, Ab, Bb, Fb, *_) = lu
        metal = torch.tensor([bool(m["metal"]) for m in x["desc"]["mats"]], device="cuda")[mat.clamp_min(0)]
        total = (Da + (Aa + Ba) / 2).mean(-1)
        H, W = forme

        def fin(v):  # la part à l'échelle du pixel : écart au voisin de droite
            g = v.new_zeros(H * W, v.shape[1])
            g[place] = v
            return (g[place] - g[(place + 1).clamp_max(H * W - 1)]) / 2**0.5

        for nom, m in (("métal", (mat >= 0) & metal), ("autre", (mat >= 0) & ~metal)):
            if m.sum() < 500:
                continue
            I = float(total[m].mean()) ** 2
            for quoi, u, v in (("direct", Da, Db), ("indirect", (Aa + Ba) / 2, (Ab + Bb) / 2), ("indirect filtré", Fa, Fb), ("tout", Da + (Aa + Ba) / 2, Db + (Ab + Bb) / 2),
                               ("tout filtré", Da + Fa, Db + Fb)):
                d = u.mean(-1) - v.mean(-1)
                somme.setdefault((nom, quoi), []).append((float((d[m] ** 2).mean()) / 2 / I, float((fin(d)[m] ** 2).mean()) / 2 / I, float(u.mean(-1)[m].mean() / total[m].mean())))
    print("grain relatif (écart type / intensité moyenne) | à l'échelle du pixel | part de la lumière, médiane des scènes")
    for (nom, quoi), l in somme.items():
        v = np.array(l)
        print(f"  {nom:6s} {quoi:16s} {np.median(v[:, 0]) ** 0.5:.4f}  {np.median(v[:, 1]) ** 0.5:.4f}  {np.median(v[:, 2]):.2f}  ({len(l)} scènes)")


def lire(a):
    for d in sorted((a.dossier / "r").iterdir()):
        if a.seulement and d.name.rsplit("_", 1)[0] not in a.seulement.split(","):
            continue
        subprocess.run([sys.executable, "-m", "labo.gpu", str(a.dossier / "cartes" / d.name), "--traces", str(d), "--poids", a.poids, "--lecture", "cadres", "--decalages", "0", "--fils", "6"],
                       check=True, stdout=subprocess.DEVNULL)
        print(d.name, "lu", flush=True)


def _ari(x, y):
    from donnees.evaluation import ari

    return 1.0 if x.max() == x.min() and y.max() == y.min() else float(ari(x, y))


def _auc(s, y):
    r = s.argsort().argsort().float() + 1
    n1 = int(y.sum())
    n0 = len(y) - n1
    return float((r[y].sum() - n1 * (n1 + 1) / 2) / max(1, n1 * n0))


def _apprendre(X, y):
    """Régression logistique, classes pesées à égalité."""
    mu, s = X.mean(0), X.std(0).clamp_min(1e-4)
    Z = torch.cat([(X - mu) / s, torch.ones_like(X[:, :1])], 1)
    w = torch.zeros(Z.shape[1], requires_grad=True)
    poids = torch.where(y, 0.5 / y.float().mean(), 0.5 / (1 - y.float().mean()))
    opt = torch.optim.LBFGS([w], max_iter=100, line_search_fn="strong_wolfe")

    def pas():
        opt.zero_grad()
        p = torch.nn.functional.binary_cross_entropy_with_logits(Z @ w, y.float(), poids) + 1e-3 * (w[:-1] ** 2).sum()
        p.backward()
        return p

    opt.step(pas)
    w = w.detach()
    return lambda A: torch.cat([(A - mu) / s, torch.ones_like(A[:, :1])], 1) @ w


def _mesures(d):
    """Les mesures d'une cellule : les canaux, puis le relief moyen de ses pixels."""
    x, rel, m, mp = d["x"].float(), d["relief"].float(), d["masque"], d["masque_px"]
    q = d["q"]
    num = torch.full(mp.shape, -1, dtype=torch.long)
    carte = torch.full(m.shape, -1, dtype=torch.long)
    carte[m] = torch.arange(int(m.sum()))
    num = carte.repeat_interleave(q, 0).repeat_interleave(q, 1)[mp]
    r = torch.zeros(x.shape[1], rel.shape[0]).index_add_(0, num, rel.T)
    return torch.cat([x.T, r / torch.bincount(num, minlength=x.shape[1]).clamp_min(1)[:, None]], 1)


def bilan(a):
    GROUPES = _groupes()
    T = {}
    for l in (a.dossier / "temps.jsonl").read_text().splitlines():  # plusieurs passes s'ajoutent
        t = json.loads(l)
        T.setdefault(t["n"], {"niveaux": {}})["niveaux"].update(t["niveaux"])
    niveaux = list(dict.fromkeys(k.rsplit("_", 1)[0] for t in T.values() for k in t["niveaux"]))
    if a.seulement:
        niveaux = ["ref", *(v for v in a.seulement.split(",") if v != "ref")]
    ref = "ref"
    noms = sorted(n for n in T if all((a.dossier / "cartes" / f"{v}_{g}" / f"{n}_0.npz").exists() and f"{v}_{g}" in T[n]["niveaux"] for v in niveaux for g in "ab"))
    carte = lambda v, g, n: np.load(a.dossier / "cartes" / f"{v}_{g}" / f"{n}_0.npz")
    brut = {}

    def lu(v, g, n):
        if (v, g, n) not in brut:
            brut[v, g, n] = torch.load(a.dossier / "r" / f"{v}_{g}" / f"{n}_0.pt", weights_only=False)
        return brut[v, g, n]

    # Échelle de chaque mesure et distance entre deux matières, sur la référence
    X, M = {}, []
    for n in noms:
        X[n] = _mesures(lu(ref, "a", n))
    tout = torch.cat([x[:: max(1, len(x) // 2000)] for x in X.values()])
    s = (tout.quantile(0.84, 0) - tout.quantile(0.16, 0)) / 2
    s = torch.maximum(s, 0.25 * tout.std(0)).clamp_min(1e-3)
    for n in noms:
        e = lu(ref, "a", n)["e"].long()
        m = [X[n][e == k].mean(0) / s for k in e.unique() if k >= 0 and (e == k).sum() >= 150]
        M += [float((x - y).norm() / len(s) ** 0.5) for i, x in enumerate(m) for y in m[:i]]
    sep = float(np.median(M))

    res = {}
    for v in niveaux:
        R = {k: [] for k in ("accord", "ref", "ari", "K", "trace", "tout", "gain", "rms", "ecart", "groupes", "biais")}
        for n in noms:
            e = {g: carte(v, g, n)["e"].astype(int) for g in "ab"}
            vrai = carte(v, "a", n)["vrai"]
            m = vrai >= 0
            R["accord"].append(_ari(e["a"], e["b"]))
            paires = [(x, y) for x in "ab" for y in "ab" if v != ref or x != y]
            R["ref"].append(np.mean([_ari(e[x], carte(ref, y, n)["e"].astype(int)) for x, y in paires]))
            un = len(np.unique(vrai[m])) == 1
            R["ari"].append(np.mean([float(len(np.unique(e[g][m])) == 1) if un else _ari(e[g][m], vrai[m]) for g in "ab"]))
            R["K"].append(np.mean([len(np.unique(e[g][m])) == len(np.unique(vrai[m])) for g in "ab"]))
            for k in ("trace", "tout", "gain", "rms"):
                R[k].append(np.mean([T[n]["niveaux"][f"{v}_{g}"][k] for g in "ab"], 0))
            # Écart des mesures à la référence (moyenne des deux graines de chaque côté), en distances entre matières
            y, yr = ((_mesures(lu(v, g, n)) for g in "ab"), (_mesures(lu(ref, g, n)) for g in "ab"))
            y, yr = list(y), list(yr)
            d = (((y[0] - yr[0]) / s).clamp(-10, 10) ** 2 + ((y[1] - yr[1]) / s).clamp(-10, 10) ** 2) / 2
            R["groupes"].append([float(d[:, i:j].mean()) ** 0.5 / sep for i, j in GROUPES.values()])
            R["ecart"].append(float(d.mean()) ** 0.5 / sep)
            R["biais"].append(float(((((y[0] - y[1]) / s).clamp(-10, 10)) ** 2).mean() / 2) ** 0.5 / sep)
        res[v] = {k: np.mean(x, 0) for k, x in R.items()}
        res[v]["par_scene"] = {k: [float(x) for x in R[k]] for k in ("accord", "ref", "ari")}

    base = res.get("prod", res[ref])["tout"]
    print(f"{len(noms)} scènes, référence {ref}, distance entre matières {sep:.3f}")
    print(f"{'niveau':22s} accord  à_réf    ARI  K_juste  grain  écart   s/scène  x_prod  gain 1/2/4 px      rms 1/2/4 px")
    for v, r in res.items():
        print(f"{v:22s} {r['accord']:.3f}  {r['ref']:.3f}  {r['ari']:.3f}  {r['K']:.2f}   {r['biais']:.3f}  {r['ecart']:.3f}  {r['tout']:6.2f}  {r['tout'] / base:5.2f}   "
              + " ".join(f"{x:.2f}" for x in r["gain"]) + "    " + " ".join(f"{x:.2f}" for x in r["rms"]))
    print("écart à la référence par groupe de mesures (en distances entre matières)")
    print(" " * 22 + " ".join(f"{g[:8]:>8s}" for g in GROUPES))
    for v, r in res.items():
        print(f"{v:22s}" + " ".join(f"{x:8.3f}" for x in r["groupes"]))
    # Écarts appariés par scène, contre la production
    if "prod" in res:
        for v in res:
            if v in ("prod", ref):
                continue
            for k in ("accord", "ref", "ari"):
                d = np.array(res[v]["par_scene"][k]) - np.array(res["prod"]["par_scene"][k])
                print(f"  {v} - prod, {k:6s} {d.mean():+.3f} (erreur type {d.std() / len(d) ** 0.5:.3f})")

    # Raccourci « métal » : contraste fin seul, validé sur des scènes jamais vues
    print("raccourci métal (AUC sur des scènes mises de côté) : même niveau | appris à ce niveau, lu sur la référence")
    traits = {}
    for v in niveaux:
        l = []
        for i, n in enumerate(noms):
            xs, ys = [], []
            for g in "ab":
                d = lu(v, g, n)
                x = d["x"].float().T
                xs.append(torch.cat([d["contraste"].float(), x[:, slice(*GROUPES["texture"])], x[:, GROUPES["stats"][0]][:, None]], 1))  # le premier chiffre des stats : le résidu
                ys.append(d["metal"])
            p = torch.randperm(len(ys[0]), generator=torch.Generator().manual_seed(n))[:500]
            l.append((torch.cat([xs[0][p], xs[1][p]]), torch.cat([ys[0][p], ys[1][p]])))
        traits[v] = l
    for v in niveaux:
        meme, croise = [], []
        for pli in range(5):
            app = [traits[v][i] for i in range(len(noms)) if i % 5 != pli]
            f = _apprendre(torch.cat([x for x, _ in app]), torch.cat([y for _, y in app]))
            for cible, sortie in ((v, meme), (ref, croise)):
                te = [traits[cible][i] for i in range(len(noms)) if i % 5 == pli]
                y = torch.cat([y for _, y in te])
                if 0 < y.sum() < len(y):
                    sortie.append(_auc(f(torch.cat([x for x, _ in te])), y))
        print(f"  {v:22s} {np.mean(meme):.3f} | {np.mean(croise):.3f}")
    (a.dossier / "bilan.json").write_text(json.dumps({v: {k: (x.tolist() if hasattr(x, "tolist") else x) for k, x in r.items()} for v, r in res.items()}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=["scenes", "tracer", "sources", "lire", "bilan"])
    p.add_argument("dossier", type=Path)
    p.add_argument("niveaux", nargs="*")
    p.add_argument("--n", type=int, default=60)
    p.add_argument("--coeurs", type=int, default=10)
    p.add_argument("--racine", default="~/s")
    p.add_argument("--poids")
    p.add_argument("--seulement")
    a = p.parse_args()
    {"scenes": scenes, "tracer": tracer, "sources": sources, "lire": lire, "bilan": bilan}[a.action](a)
