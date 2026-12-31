"""E129 : moyenner la description d'un point sur ses vues avant de comparer, au lieu de moyenner les comparaisons.

    python -m labo.reel.moyenner <sortie.json> --tetes L1=<avis> [...] --essais "t13+L1~" ["t13+M1+L1~" ...] [--reseaux t13 M1] [--fils 4]

`L1~` : la tête L1, descriptions moyennées. `L1#` : la même, au même zéro quel que soit le nombre de vues (E161). `L1^` : comparée à angle de vue égal (E158, `--angle`). `L1` : comparaisons moyennées, comme avant. La sortie se donne à `labo.reel.pile` telle quelle.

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


def cellules_de(d):
    """Toutes les cellules d'un raster : où elles sont, d'où elles regardent. Une description de tête existe pour chacune, pas seulement pour les appuis des réseaux."""
    P = d["P"].float().numpy()
    return {"P": P, "N": d["N"].float().numpy(), "cos": d["x"][110].float().numpy()}


def vus_par(V, P, N, cle, rasant=0.25, dev="cpu"):
    """Par vue, les points qu'elle voit : (numéros, cosinus de l'inclinaison, description). Le même point dans une autre vue est sa cellule la plus proche, à 1,5 cellule au plus.

    Chercher parmi les 3 000 appuis des réseaux allait jusqu'à 4,5 mm plus loin, donc chez la matière voisine pour une pièce étroite (critique du 2026-12-30)."""
    from scipy.spatial import cKDTree

    L = []
    for v in V:
        t = v["cellules"]
        a = cKDTree(t["P"])
        tir = np.random.default_rng(0).choice(len(t["P"]), min(4000, len(t["P"])), replace=False)
        pas = np.median(a.query(t["P"][tir], k=2)[0][:, 1])
        d, i = a.query(P)
        ok = np.flatnonzero((d < 1.5 * pas) & ((t["N"][i] * N).sum(1) > 0.7) & (t["cos"][i] > rasant))
        L.append((torch.as_tensor(ok, device=dev), torch.as_tensor(t["cos"][i[ok]], dtype=torch.float32, device=dev), v[cle][torch.as_tensor(i[ok])].float().to(dev)))
    return L


def resumer(vus, L):
    """Par point : description moyenne pesée par le cosinus au carré, nombre effectif de vues. Et la dispersion d'un point d'une vue à l'autre, une pour l'objet : du bruit de lecture, sans vérité."""
    D, dev = vus[0][2].shape[1], vus[0][2].device
    somme, carre, w1, w2 = torch.zeros(L, D, device=dev), torch.zeros(L, device=dev), torch.zeros(L, device=dev), torch.zeros(L, device=dev)
    for i, c, z in vus:
        w = c**2
        somme.index_add_(0, i, z * w[:, None]), carre.index_add_(0, i, (z**2).sum(1) * w), w1.index_add_(0, i, w), w2.index_add_(0, i, w**2)
    m = somme / w1.clamp_min(1e-9)[:, None]
    n = w1**2 / w2.clamp_min(1e-12)
    libre = w1 - w2 / w1.clamp_min(1e-9)
    s2 = ((carre - w1 * (m**2).sum(1)) / libre.clamp_min(1e-9))[n > 2.5]
    return m, n.clamp_min(1), float(s2.mean()) if len(s2) else 0.0


def sans_bruit_des_vues(V, P, N, cle, biais, moyenne=None):
    """E161 : la cote entre deux points, au même zéro quel que soit leur nombre de vues.

    Le biais d'une tête est appris entre deux descriptions d'une seule vue. Une moyenne de vues perd du bruit, donc la distance baisse et la cote monte, sans que la matière ait changé : +0,7 à +1,0 de une à quatre vues.
    On rend ce bruit à chaque couple : cote = biais - |zi - zj|² - s² (2 - 1/mi - 1/mj), où s² est la dispersion d'un point entre ses vues et m son nombre effectif de vues.

    Un point qu'aucune vue ne voit d'assez près n'a pas de description ici. Deux tels points se ressemblaient parfaitement, donc obtenaient la cote la plus haute. Ils gardent leur description d'avant (`moyenne`), comme vue une fois, ou à défaut se taisent."""
    vus = vus_par(V, P, N, cle)
    m, n, s2 = resumer(vus, len(P))
    seuls = torch.ones(len(P), dtype=torch.bool)
    for i, _, _ in vus:
        seuls[i.cpu()] = False
    if moyenne is not None:
        m[seuls] = moyenne.to(m)[seuls]
    S = (biais - torch.cdist(m, m) ** 2 - s2 * (2 - 1 / n[:, None] - 1 / n[None])).clamp(-6, 6)
    return S if moyenne is not None else S.masked_fill(seuls[:, None] | seuls[None], 0.0)


def a_angle_egal(V, P, N, cle, biais, largeur=0.07):
    """E158 : cote entre points quand chaque vue de l'un se compare aux vues de l'autre prises sous la même inclinaison (cosinus à `largeur` près), au lieu de comparer les deux moyennes.

    Une description change avec l'angle, la taille du pixel et le flou. Deux points d'une même matière, l'un vu de face et l'autre de biais, ont des moyennes différentes.
    Deux points jamais vus sous un même angle retombent sur `sans_bruit_des_vues`, qui a le même zéro. Le premier essai les comparait par leurs moyennes, avec un zéro trop haut de 0,7 à 1,0."""
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    L, vus = len(P), vus_par(V, P, N, cle, dev=dev)
    num, den = torch.zeros(L * L, device=dev), torch.zeros(L * L, device=dev)
    for ia, ca, za in vus:
        for ib, cb, zb in vus:
            if len(ia) and len(ib):
                w = torch.exp(-0.5 * ((ca[:, None] - cb[None]) / largeur) ** 2) * ca[:, None] * cb[None]
                ou = (ia[:, None] * L + ib).view(-1)
                num.index_add_(0, ou, (w * (biais - torch.cdist(za, zb) ** 2)).view(-1)), den.index_add_(0, ou, w.view(-1))
    m, n, s2 = resumer(vus, L)
    moyenne = biais - torch.cdist(m, m) ** 2 - s2 * (2 - 1 / n[:, None] - 1 / n[None])
    num, den = num.view(L, L), den.view(L, L)
    return torch.where(den > 1e-3, num / den.clamp_min(1e-9), moyenne).clamp(-6, 6).cpu()


FACONS = {"~": "moyenne", "^": "angle", "#": "corrigee"}


def cote_selon(facon, V, P, N, nom, biais, moyenne=None):
    """Cote [L, L] d'une tête entre points de surface. `moyenne` : descriptions déjà moyennées par `labo.surface.nappe`, pour `~`."""
    if facon == "~":
        return cote_moyenne(moyenne, biais)
    return a_angle_egal(V, P, N, nom, biais) if facon == "^" else sans_bruit_des_vues(V, P, N, nom, biais, moyenne)


def preparer(tache):
    from labo.reel.cotes import verite_de
    from labo.reel.pile import refs_de
    from labo.reel.zones import cote
    from labo.surface import nappe, second_avis, vue

    objet, reseaux, tetes, n, angle = tache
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
        d = torch.load(S / "e102/refs" / f"{c}__0.pt", weights_only=False)
        v["cellules"] = cellules_de(d)
        for t, x in tetes.items():
            v[f"C|{t}"] = vecteurs(x, c, np.arange(len(d["P"])))[0]
        e, noms = verite_de(c, d)
        V.append(v), E.append(np.where(e > 0, e, -1)[v["ia"]])
    P, N, _, pool, s = nappe(V, [f"S|{t}" for t in (*reseaux, *tetes)], valeurs=[f"Z|{t}" for t in tetes])
    e = np.array([E[k][i] for k, i in pool])
    if objet == "sneakers":
        e = np.where(cote(P) == -1, e, -1)
    A = [*(s[f"S|{t}"] for t in (*reseaux, *tetes)), *(cote_moyenne(s[f"Z|{t}"], biais[t]) for t in tetes), *(cote_selon("#", V, P, N, f"C|{t}", biais[t], s[f"Z|{t}"]) for t in tetes), *((cote_selon("^", V, P, N, f"C|{t}", biais[t]) for t in tetes) if angle else ())]
    h, T = np.random.default_rng(0), {}
    ms = [m for m in np.unique(e[e > 0]) if (e == m).sum() >= 8]
    for a, m in enumerate(ms):
        for k in ms[a:]:
            i, j = h.choice(np.flatnonzero(e == m), n), h.choice(np.flatnonzero(e == k), n)
            T[noms[m], noms[k]] = torch.stack([x[i, j] for x in A])[:, torch.as_tensor(i != j)]
    return objet, T


def par_famille(objets, col, reseaux):
    """Poids d'un essai quand chaque famille n'en a qu'un, partagé à parts égales (E173) : `reseaux` compte les avis physiques parmi `col`, le reste vient des têtes visuelles. Deux poids au lieu de cinq ou six : ils se trompent moins sur un objet neuf."""
    parts = [np.arange(len(col)) < reseaux, np.arange(len(col)) >= reseaux]
    parts = [p for p in parts if p.any()]
    reduits = [(torch.stack([X[:, [c for c, dedans in zip(col, p) if dedans]].mean(1) for p in parts], 1), y, w) for X, y, w in objets]
    r, c = apprendre(reduits, list(range(len(parts))))
    return sum(torch.as_tensor(p / p.sum()) * r[k] for k, p in enumerate(parts)), c


def principal():
    from labo.visuel import aire

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--tetes", nargs="+", required=True)
    p.add_argument("--reseaux", nargs="+", default=["t13", "M1"])
    p.add_argument("--essais", nargs="+", required=True)
    p.add_argument("--n", type=int, default=3000)
    p.add_argument("--fils", type=int, default=4)
    p.add_argument("--angle", action="store_true", help="lit aussi `<tête>^`, plus long")
    p.add_argument("--familles", action="store_true", help="un seul poids pour les réseaux et un seul pour les têtes, partagés à parts égales (E173)")
    p.add_argument("--domaine", action="store_true", help="photos et rendus gardent chacun leurs poids, appris sur les seuls objets du même domaine (E203) : les réseaux y séparent deux matières deux fois mieux dans un rendu")
    a = p.parse_args()
    tetes = dict(x.split("=", 1) for x in a.tetes)
    objets = [*ANNOTES, *MESURES, *DEV2, "sneakers"]
    cache, cle = a.sortie.with_suffix(".pt"), {"tetes": tetes, "reseaux": a.reseaux, "n": a.n, "facons": 2 + a.angle}
    garde = torch.load(cache, weights_only=False) if cache.exists() else {}
    if garde.get("cle") == cle:
        T = garde["T"]
    else:
        with ProcessPoolExecutor(a.fils) as ex:
            T = dict(ex.map(preparer, [(o, a.reseaux, tetes, a.n, a.angle) for o in objets]))
        torch.save({"cle": cle, "T": T}, cache)
    noms = [*a.reseaux, *tetes, *(f"{t}~" for t in tetes), *(f"{t}#" for t in tetes), *((f"{t}^" for t in tetes) if a.angle else ())]
    B, R = {o: tableau(T[o]) for o in objets}, {}
    appris = [o for o in objets if o not in ("minotaur", "sneakers", *HORS_REGLE)]
    deux = [o for o in objets if B[o][1].min() != B[o][1].max()]
    for essai in a.essais:
        col = [noms.index(x) for x in essai.split("+")]
        poids_de = (lambda l: par_famille(l, col, sum(x in a.reseaux for x in essai.split("+")))) if a.familles else (lambda l: apprendre(l, col))
        assert not a.familles or [x in a.reseaux for x in essai.split("+")] == sorted((x in a.reseaux for x in essai.split("+")), reverse=True), "les réseaux d'abord"
        r, c = poids_de([B[o] for o in appris])
        pareils = lambda o: [x for x in appris if x != o and (not a.domaine or (x in DEV2) == (o in DEV2))]
        sans = {o: poids_de([B[x] for x in pareils(o)]) if o in appris or a.domaine else (r, c) for o in objets}  # l'aire et les cartes lisent les mêmes poids que la perte
        par = {o: perte(B[o], col, *sans[o]) for o in objets}
        airs = {o: aire(-(x := (B[o][0][:, col].double() @ sans[o][0]).numpy())[(y := B[o][1].numpy() > 0)], -x[~y]) for o in deux}
        R[essai] = {"poids": dict(zip(essai.split("+"), r.tolist())), "zero": c, "sans": {o: {"poids": dict(zip(essai.split("+"), sans[o][0].tolist())), "zero": sans[o][1]} for o in (objets if a.domaine else appris)}, "perte_hors": float(np.mean([par[o] for o in appris])), "par_objet": par, "aire": airs}
        if a.domaine:
            for nom, l in (("photos", [x for x in appris if x not in DEV2]), ("rendus", [x for x in appris if x in DEV2])):
                u, v = poids_de([B[x] for x in l])
                R[essai][nom] = {"poids": dict(zip(essai.split("+"), u.tolist())), "zero": v, "perte_hors": float(np.mean([par[o] for o in objets if (o in DEV2) == (nom == "rendus")]))}
                print(f"  {nom} : perte sans l'objet {R[essai][nom]['perte_hors']:.4f}, " + " ".join(f"{n} {x:.2f}" for n, x in R[essai][nom]["poids"].items()) + f" zéro {v:+.2f}")
        print(f"{essai:24s} hors objet {R[essai]['perte_hors']:.4f}  aire {np.mean([airs[o] for o in appris if o in airs]):.4f} | minotaur {par['minotaur']:.3f} {airs['minotaur']:.3f} | sneakers {par['sneakers']:.3f} {airs['sneakers']:.3f} | "
              + " ".join(f"{n} {x:.2f}" for n, x in R[essai]["poids"].items()) + f" zéro {c:+.2f}", flush=True)
    a.sortie.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
