"""E129 : moyenner la description d'un point sur ses vues avant de comparer, au lieu de moyenner les comparaisons.

    python -m labo.reel.moyenner <sortie.json> --tetes L1=<avis> [...] --essais "t13+L1~" ["t13+M1+L1~" ...] [--reseaux t13 M1] [--fils 4]

`L1~` : la tête L1, descriptions moyennées. `L1^` : comparée à angle de vue égal (E158). `L1` : comparaisons moyennées, comme avant. La sortie se donne à `labo.reel.pile` telle quelle.

Une tête sans contexte décrit chaque pixel par 32 nombres comparables d'une vue à l'autre. Avec m vues, le bruit de la moyenne baisse, et deux points jamais vus ensemble se comparent directement au lieu d'être
devinés par des intermédiaires (`affinite_contexte.fusion.completer`). Lit, par objet, la perte et l'aire des paires de points de surface, chaque sorte de paire pesant pareil, avec une échelle et un zéro réglés sur les autres objets.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

from labo.reel.avis import ANNOTES, DEV2, MESURES, S
from labo.reel.empiler import HORS_REGLE, apprendre, cote_reseau, lecture_de, perte, tableau


def vecteurs(dossiers, cas, ia):
    """Les descriptions d'une tête aux appuis, et son biais. Plusieurs graines (`a+b`) : bout à bout, divisées par racine de leur nombre, ce qui donne la moyenne de leurs cotes."""
    from labo.bords import avis_cellules

    r = avis_cellules(dossiers, cas)
    return torch.cat([z[torch.as_tensor(ia)] * p**0.5 for p, z, _ in r], 1), sum(p * b for p, _, b in r)


def cote_moyenne(z, biais):
    return (biais - torch.cdist(z, z) ** 2).clamp(-6, 6)


def a_angle_egal(V, P, N, cle, biais, largeur=0.07, rasant=0.25):
    """E158 : cote entre points quand chaque vue de l'un se compare aux vues de l'autre prises sous la même inclinaison (cosinus à `largeur` près), au lieu de comparer les deux moyennes.

    Une description change avec l'angle, la taille du pixel et le flou. Deux points d'une même matière, l'un vu de face et l'autre de biais, ont des moyennes différentes. `V` : vues avec `P`, `N`, `F` (cosinus au carré) et `cle`.
    Rend [L, L], et retombe sur la comparaison des moyennes pour deux points jamais vus sous un même angle."""
    from scipy.spatial import cKDTree

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    L = len(P)
    num, den, vus = torch.zeros(L * L, device=dev), torch.zeros(L * L, device=dev), []
    for v in V:
        a = cKDTree(v["P"])
        pas = np.median(a.query(v["P"], k=2)[0][:, 1])
        d, i = a.query(P)
        c = np.sqrt(v["F"][i])
        ok = np.flatnonzero((d < 2.5 * pas) & ((v["N"][i] * N).sum(1) > 0.7) & (c > rasant))
        vus.append((torch.as_tensor(ok, device=dev), torch.as_tensor(c[ok], dtype=torch.float32, device=dev), v[cle][torch.as_tensor(i[ok])].float().to(dev)))
    somme, poids = torch.zeros(L, V[0][cle].shape[1], device=dev), torch.zeros(L, device=dev)
    for ia, ca, za in vus:
        somme.index_add_(0, ia, za * ca[:, None] ** 2), poids.index_add_(0, ia, ca**2)
        for ib, cb, zb in vus:
            if len(ia) and len(ib):
                w = torch.exp(-0.5 * ((ca[:, None] - cb[None]) / largeur) ** 2) * ca[:, None] * cb[None]
                ou = (ia[:, None] * L + ib).view(-1)
                num.index_add_(0, ou, (w * (biais - torch.cdist(za, zb) ** 2)).view(-1)), den.index_add_(0, ou, w.view(-1))
    moyenne = biais - torch.cdist(m := somme / poids.clamp_min(1e-9)[:, None], m) ** 2
    num, den = num.view(L, L), den.view(L, L)
    return torch.where(den > 1e-3, num / den.clamp_min(1e-9), moyenne).clamp(-6, 6).cpu()


def preparer(tache):
    from labo.reel.cotes import verite_de
    from labo.reel.pile import refs_de
    from labo.reel.zones import cote
    from labo.surface import nappe, second_avis, vue

    objet, reseaux, tetes, n = tache
    torch.set_num_threads(3)
    lecture = lecture_de(objet, reseaux[0])
    V, E, biais, noms = [], [], {}, None
    for c in sorted(f.stem for f in (lecture / "lectures").glob(f"{objet}_*_v8.pt")):
        v = vue(lecture, refs_de(objet), c)
        for r in reseaux:
            v[f"S|{r}"] = cote_reseau(objet, r, c)[0].float()
        for t, d in tetes.items():
            v[f"S|{t}"] = sum(second_avis(x, c, torch.as_tensor(v["ia"])).float() for x in d.split("+")) / len(d.split("+"))
            v[f"Z|{t}"], biais[t] = vecteurs(d, c, v["ia"])
        e, noms = verite_de(c, torch.load(S / "e102/refs" / f"{c}__0.pt", weights_only=False))
        V.append(v), E.append(np.where(e > 0, e, -1)[v["ia"]])
    P, N, _, pool, s = nappe(V, [f"S|{t}" for t in (*reseaux, *tetes)], valeurs=[f"Z|{t}" for t in tetes])
    e = np.array([E[k][i] for k, i in pool])
    if objet == "sneakers":
        e = np.where(cote(P) == -1, e, -1)
    A = [*(s[f"S|{t}"] for t in (*reseaux, *tetes)), *(cote_moyenne(s[f"Z|{t}"], biais[t]) for t in tetes), *(a_angle_egal(V, P, N, f"Z|{t}", biais[t]) for t in tetes)]
    h, T = np.random.default_rng(0), {}
    ms = [m for m in np.unique(e[e > 0]) if (e == m).sum() >= 8]
    for a, m in enumerate(ms):
        for k in ms[a:]:
            i, j = h.choice(np.flatnonzero(e == m), n), h.choice(np.flatnonzero(e == k), n)
            T[noms[m], noms[k]] = torch.stack([x[i, j] for x in A])[:, torch.as_tensor(i != j)]
    return objet, T


def principal():
    from labo.visuel import aire

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--tetes", nargs="+", required=True)
    p.add_argument("--reseaux", nargs="+", default=["t13", "M1"])
    p.add_argument("--essais", nargs="+", required=True)
    p.add_argument("--n", type=int, default=3000)
    p.add_argument("--fils", type=int, default=4)
    a = p.parse_args()
    tetes = dict(x.split("=", 1) for x in a.tetes)
    objets = [*ANNOTES, *MESURES, *DEV2, "sneakers"]
    cache, cle = a.sortie.with_suffix(".pt"), {"tetes": tetes, "reseaux": a.reseaux, "n": a.n, "angle": 1}
    garde = torch.load(cache, weights_only=False) if cache.exists() else {}
    if garde.get("cle") == cle:
        T = garde["T"]
    else:
        with ProcessPoolExecutor(a.fils) as ex:
            T = dict(ex.map(preparer, [(o, a.reseaux, tetes, a.n) for o in objets]))
        torch.save({"cle": cle, "T": T}, cache)
    noms = [*a.reseaux, *tetes, *(f"{t}~" for t in tetes), *(f"{t}^" for t in tetes)]
    B, R = {o: tableau(T[o]) for o in objets}, {}
    appris = [o for o in objets if o not in ("minotaur", "sneakers", *HORS_REGLE)]
    deux = [o for o in objets if B[o][1].min() != B[o][1].max()]
    for essai in a.essais:
        col = [noms.index(x) for x in essai.split("+")]
        par = {o: perte(B[o], col, *apprendre([B[x] for x in appris if x != o], col)) for o in objets}
        r, c = apprendre([B[o] for o in appris], col)
        airs = {o: aire(-(x := (B[o][0][:, col].double() @ r).numpy())[(y := B[o][1].numpy() > 0)], -x[~y]) for o in deux}
        R[essai] = {"poids": dict(zip(essai.split("+"), r.tolist())), "zero": c, "perte_hors": float(np.mean([par[o] for o in appris])), "par_objet": par, "aire": airs}
        print(f"{essai:24s} hors objet {R[essai]['perte_hors']:.4f}  aire {np.mean([airs[o] for o in appris if o in airs]):.4f} | minotaur {par['minotaur']:.3f} {airs['minotaur']:.3f} | sneakers {par['sneakers']:.3f} {airs['sneakers']:.3f} | "
              + " ".join(f"{n} {x:.2f}" for n, x in R[essai]["poids"].items()) + f" zéro {c:+.2f}", flush=True)
    a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
