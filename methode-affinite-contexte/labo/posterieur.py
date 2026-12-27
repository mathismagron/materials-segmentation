"""Ce que la loi des scènes simulées dit d'une paire de cellules, sans contexte : un petit classifieur « même matière » appris sur des différences de mesures.

python -m labo.posterieur apprendre <sortie.pt> --scenes <dossiers> [--sans couleur|reflet|forme] [--max 500]
python -m labo.posterieur lire <classifieur.pt>... --rasters <dossier de labo.refs> --sortie <json> [--z nom=<dossier de labo.exporter_z>...]
Une probabilité haute sur une paire de matières différentes veut dire que nos scènes elles-mêmes apprennent à les réunir (E096).
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from affinite_contexte.descripteurs import N_CANAUX, N_TEXTURE, TRANCHES
from labo.mesures2 import RETENUES
from labo.sim2.stockage import lire_lecture

B = len(TRANCHES)
DEBUT = 2 + 2 * B + N_TEXTURE  # allure (B), profil de toutes les vues (2 B), profil de la vue de référence (2 B), teinte du reflet et force (4)
COULEUR = [N_CANAUX - 14, N_CANAUX - 12, *range(N_CANAUX, N_CANAUX + 3)]
FORME = [0, 1, *range(N_CANAUX - 9, N_CANAUX)]
REFLET = [*range(2, 2 + 2 * B), *range(DEBUT, DEBUT + 5 * B + 4), N_CANAUX - 16, N_CANAUX - 13, N_CANAUX - 11]
GROUPES = {"couleur": COULEUR, "forme": FORME, "reflet": REFLET}


def cellules(d, dev, e=None):
    """Mesures lissées sur 5 x 5 cellules de l'objet, points et étiquettes, aux cellules dont tout le voisinage porte la même étiquette."""
    m, x = d["masque"].to(dev), d["x"].to(dev).float()
    if "plus" in d:
        x = torch.cat([x, d["plus"].to(dev).float()])
    e = (d["e"] if e is None else torch.as_tensor(e)).to(dev).long()
    carte = torch.zeros(len(x) + 1, *m.shape, device=dev)
    carte[:-1, m], carte[-1, m] = x, 1.0
    s = F.avg_pool2d(carte[None], 5, 1, 2)[0]
    x = (s[:-1] / s[-1:].clamp_min(1e-3))[:, m]
    pleine = torch.full(m.shape, -5.0, device=dev)
    pleine[m] = e.float()
    haut = F.max_pool2d(torch.where(m, pleine, -9.0)[None, None], 5, 1, 2)[0, 0][m]
    bas = -F.max_pool2d(torch.where(m, -pleine, -9.0)[None, None], 5, 1, 2)[0, 0][m]
    pur = (haut == e) & (bas == e) & (e >= 0)
    return x[:, pur].T, d["P"].to(dev).float()[pur], e[pur], pur


def verite(nom, d):
    """Matière de chaque cellule d'une vraie photo, 0 si elle est mêlée ou incertaine, et le nom des matières."""
    from donnees import notation

    from labo.visuel import verite_cellules

    objet, tier, pose, _ = nom.rsplit("_", 3)
    jeu = json.loads((Path(__file__).parent / "reel/poses.json").read_text(encoding="utf-8"))["objets"][objet]["jeu"]
    legende, materiau, _ = notation.verite(jeu, objet, tier, int(pose[1:]))
    e = verite_cellules(materiau, d["place"]["forme"], d["place"]["origine"], np.sort(d["place"]["cellules"]))
    return np.where(e > 0, e, -1), ["", *(m["nom"] for m in legende["materiaux"])]


def paires(x, e, n, g):
    """`n` paires : la moitié au hasard des cellules, l'autre où chaque matière pèse autant, comme dans la perte du réseau."""
    ks = torch.unique(e)
    i = torch.randint(len(e), (n,), generator=g, device=e.device)
    poids = torch.zeros(len(e), device=e.device)
    for k in ks:
        poids[e == k] = 1 / (e == k).sum()
    j = torch.multinomial(poids, n, True, generator=g)
    i[n // 2:] = torch.multinomial(poids, n - n // 2, True, generator=g)
    return i, j


def entree(a, b, moy, ecart):
    a, b = (a - moy) / ecart, (b - moy) / ecart
    return torch.cat([(a - b).abs(), (a + b) / 2], 1).clamp(-8, 8)


def reseau(d):
    L = torch.nn.Linear
    return torch.nn.Sequential(L(d, 384), torch.nn.GELU(), torch.nn.Dropout(0.1), L(384, 384), torch.nn.GELU(), torch.nn.Dropout(0.1), L(384, 128), torch.nn.GELU(), L(128, 1))


def lire_scene(f, dev):
    try:
        x, _, e, _ = cellules(lire_lecture(f), dev)
    except (RuntimeError, OSError):
        return None
    if len(e) < 500:
        return None
    i = torch.randperm(len(e), device=dev)[:3000]
    return x[i].half().cpu(), e[i].cpu()


def aire(score, meme):
    from scipy.stats import rankdata

    r, n = rankdata(score), int(meme.sum())
    return float((r[meme].sum() - n * (n + 1) / 2) / max(1, n * (len(meme) - n)))


def apprendre(a):
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    g = torch.Generator(dev).manual_seed(a.graine)
    par = {}
    for d in a.scenes:
        for f in sorted(Path(d).glob("*_*.pt")):
            par.setdefault((d, f.stem.split("_")[0]), []).append(f)
    fs = [v[k % len(v)] for v in par.values() for k in range(min(2, len(v)))][: 2 * a.max]
    lues = [(f, lire_scene(f, dev)) for f in fs]
    ecole = [x for f, x in lues if x and int(f.stem.split("_")[0]) < 90000]
    controle = [x for f, x in lues if x and int(f.stem.split("_")[0]) >= 90000]
    if not controle:
        controle, ecole = ecole[-40:], ecole[:-40]
    garde = [i for i in range(ecole[0][0].shape[1]) if i not in {c for s in a.sans for c in GROUPES[s]}]
    if "couleur" in a.sans:  # deux mesures en plus comparent le reflet à la base
        garde = [i for i in garde if i < N_CANAUX + 3 or RETENUES[(i - N_CANAUX - 3) % len(RETENUES)] not in ("ecart_base", "spec_diffus")]
    tout = torch.cat([x[::10].float() for x, _ in ecole])[:, garde]
    moy, ecart = tout.mean(0).to(dev), tout.std(0).clamp_min(0.05).to(dev)
    ecole = [(x[:, garde].float().to(dev), e.to(dev)) for x, e in ecole]
    controle = [(x[:, garde].float().to(dev), e.to(dev)) for x, e in controle]
    r = reseau(2 * len(garde)).to(dev)
    opt = torch.optim.AdamW(r.parameters(), lr=1e-3, weight_decay=0.02)
    for pas in range(a.pas):
        for q in opt.param_groups:
            q["lr"] = 1e-3 * min(1, pas / 200) * (1 - pas / a.pas) + 1e-5
        X, Y = [], []
        for k in torch.randint(len(ecole), (a.lot,)).tolist():
            x, e = ecole[k]
            i, j = paires(x, e, 128, g)
            X.append(entree(x[i], x[j], moy, ecart)), Y.append((e[i] == e[j]).float())
        p = F.binary_cross_entropy_with_logits(r(torch.cat(X))[:, 0], torch.cat(Y))
        opt.zero_grad(), p.backward(), opt.step()
        if pas % 1000 == 0:
            print(pas, round(float(p), 3), flush=True)
    r.eval()
    S, Y = [], []
    with torch.no_grad():
        for x, e in controle:
            i, j = paires(x, e, 2000, g)
            S.append(r(entree(x[i], x[j], moy, ecart))[:, 0].cpu()), Y.append((e[i] == e[j]).cpu())
    dedans = [aire(x.numpy(), y.numpy()) for x, y in zip(S, Y) if y.any() and not y.all()]  # scène par scène, celles à plusieurs matières
    S, Y = torch.cat(S), torch.cat(Y)
    p = S.sigmoid()
    cases = [(round(float(p[m].mean()), 3), round(float(Y[m].float().mean()), 3), int(m.sum())) for b in range(10) if (m := (p >= b / 10) & (p < (b + 1) / 10)).any()]
    print(json.dumps({"scenes": len(ecole), "controle": len(controle), "aire": round(aire(S.numpy(), Y.numpy()), 4), "a_plusieurs": len(dedans),
                      "aire_par_scene": round(float(np.mean(dedans)), 4), "erreur_type": round(float(np.std(dedans) / max(1, len(dedans)) ** 0.5), 4), "calibration": cases}))
    torch.save({"garde": garde, "moy": moy.cpu(), "ecart": ecart.cpu(), "poids": r.cpu().state_dict(), "sans": a.sans}, a.sortie)


def lire(a):
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    sortie = {}
    for chemin in a.classifieurs:
        c = torch.load(chemin, weights_only=False)
        r = reseau(2 * len(c["garde"])).to(dev).eval()
        r.load_state_dict(c["poids"])
        moy, ecart, g = c["moy"].to(dev), c["ecart"].to(dev), torch.Generator(dev).manual_seed(0)
        R, RZ = {}, {}
        for f in sorted(a.rasters.glob("*__0.pt")):
            nom = f.stem[:-3]
            if nom.split("_")[0] not in ("moka", "minotaur", "buddha"):
                continue
            d = lire_lecture(f)
            e, noms = verite(nom, d)
            x, _, e, pur = cellules(d, dev, e)
            x, reseaux = x[:, c["garde"]], {}
            for z_ in a.z:
                cle, _, dossier = z_.partition("=")
                with np.load(Path(dossier) / f"{f.stem}.npz") as z:
                    reseaux[cle] = (torch.as_tensor(z["z"], device=dev).float()[pur], float(z["biais"]))
            ks = [k for k in torch.unique(e).tolist() if int((e == k).sum()) > 60]
            for u, ka in enumerate(ks):
                for kb in ks[u:]:
                    i, j = (torch.nonzero(e == k)[:, 0] for k in (ka, kb))
                    i, j = (t[torch.randint(len(t), (4000,), generator=g, device=dev)] for t in (i, j))
                    with torch.no_grad():
                        s = r(entree(x[i], x[j], moy, ecart))[:, 0]
                    o, paire = nom.rsplit("_", 3)[0], f"{noms[ka]} | {noms[kb]}"
                    resume = lambda s: (float(s.sigmoid().mean()), float((s > 0).float().mean()), float(s.median()))
                    R.setdefault(o, {}).setdefault(paire, []).append(resume(s))
                    for cle, (z, b) in reseaux.items():
                        RZ.setdefault(cle, {}).setdefault(o, {}).setdefault(paire, []).append(resume(b - ((z[i] - z[j]) ** 2).sum(1)))
        for cle, R in ([(Path(chemin).stem, R)] + (list(RZ.items()) if chemin == a.classifieurs[0] else [])):
            sortie[cle] = {o: {k: {"p": round(float(np.mean([x[0] for x in v])), 3), "part_meme": round(float(np.mean([x[1] for x in v])), 3),
                                             "cote": round(float(np.mean([x[2] for x in v])), 2), "poses": len(v)} for k, v in d.items()} for o, d in R.items()}
    a.sortie.write_text(json.dumps(sortie, indent=1, ensure_ascii=False), encoding="utf-8")
    for c, objets in sortie.items():
        for o, d in objets.items():
            for k, v in d.items():
                print(f"{c:22s} {o:10s} {k:50s} p {v['p']:.2f} cote {v['cote']:+.1f} ({v['poses']} poses)")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="quoi", required=True)
    q = s.add_parser("apprendre")
    q.add_argument("sortie", type=Path)
    q.add_argument("--scenes", nargs="+", required=True)
    q.add_argument("--sans", nargs="*", default=[], choices=list(GROUPES))
    q.add_argument("--max", type=int, default=600)
    q.add_argument("--pas", type=int, default=8000)
    q.add_argument("--graine", type=int, default=0)
    q.add_argument("--lot", type=int, default=64)
    q = s.add_parser("lire")
    q.add_argument("classifieurs", nargs="+", type=Path)
    q.add_argument("--rasters", type=Path, required=True)
    q.add_argument("--z", nargs="*", default=[])
    q.add_argument("--sortie", type=Path, required=True)
    a = p.parse_args()
    apprendre(a) if a.quoi == "apprendre" else lire(a)
