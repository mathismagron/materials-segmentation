"""E147 : découper la surface d'un objet en pièces d'une seule matière, sans étiquette. Quelles pièces sont la même matière se décide après.

    python -m labo.pieces3d masques <masques> --photos <photos de labo.lampes> [--images base,l0,l1]
    python -m labo.pieces3d preparer <dossier> --tetes q=<avis>+<avis> --reseaux t13=<labo.exporter_z> M1=<labo.exporter_z> --photos <photos> --masques <masques> [--images base,l0,l1]
    python -m labo.pieces3d apprendre <dossier> <regles.json>
    python -m labo.pieces3d decouper <dossier> <regles.json> <sortie> [--planches <photos>]
    python -m labo.pieces3d noter <dossier> <regles.json> --reglages <json de labo.reel.moyenner> --essai "t13+M1+N115+q~" --tetes q=<avis>+<avis> --nappes <cache>

1. Toutes les vues se rangent dans une seule grille de nœuds de surface, de la taille d'une cellule. Deux nœuds sont voisins s'ils se touchent, dans une vue ou dans l'espace.
2. Les nœuds se réunissent en atomes de quelques millimètres, qui suivent les bords de la description, de la couleur et du relief.
3. Les atomes se réunissent en pièces, toujours entre voisins. Une frontière est jugée sur ce qui change d'un côté à l'autre : la description de chaque avis, la couleur, la trame, le pli et la marche du maillage,
   les masques de SAM 2.1. La cote et les écarts se lisent entre les deux pièces entières et le long de leur frontière seule, le relief et les masques le long de la frontière.
4. La fusion s'arrête à `VOULU` pièces, puis réunit encore les voisines que tout dit pareilles (`SUR`).

La règle qui pèse ces indices est apprise sur les objets annotés, l'objet noté laissé de côté. L'objet découpé n'apporte aucune étiquette. Depuis un autre programme : `pieces(charger(dossier, objet), regles)`.
"""

import argparse
import json
from pathlib import Path

import numpy as np
import torch

COMPOSANTES = 48   # d'un avis : garde presque toute sa variance
NOEUDS_PAR_ATOME = 14
PART_COMPTEE = 0.001
TAILLE, VOULU, SUR = 0.5, 200, 4.0  # réglage commun à tous les objets (E147)


# ------------------------------------------------------------------------------------------------ fusion entre voisins


def unir(aretes, choisies, n):
    """Numéro neuf de chaque élément une fois les arêtes choisies réunies. Les arêtes choisies ne partagent aucun élément."""
    vers = torch.arange(n, device=aretes.device)
    vers[aretes[1, choisies]] = aretes[0, choisies]
    return vers.unique(return_inverse=True)[1]


def ajouter(x, vers, n):
    """Somme des lignes de `x` par nouveau numéro."""
    return x.new_zeros(n, *x.shape[1:]).index_add_(0, vers, x)


def refaire_aretes(aretes, bord, vers):
    """Arêtes entre nouveaux éléments, sans boucle ni double, et sommes de frontière cumulées."""
    a = vers[aretes].sort(0).values
    vif = a[0] != a[1]
    u, i = a[:, vif].unique(dim=1, return_inverse=True)
    return u, ajouter(bord[vif], i, u.shape[1])


def meilleures(aretes, cout, n, part=0.5):
    """Arêtes qui sont la moins chère de leurs deux bouts, et parmi elles la moitié la moins chère : proche de l'ordre strict, en peu de tours."""
    mini = cout.new_full((n,), torch.inf).scatter_reduce_(0, aretes.flatten(), cout.repeat(2), "amin")
    bonne = (cout == mini[aretes[0]]) & (cout == mini[aretes[1]]) & torch.isfinite(cout)
    if not bonne.any():
        return bonne
    bonne &= cout <= cout[bonne].quantile(part)
    i = bonne.nonzero()[:, 0]  # coûts égaux : une seule arête par élément
    premier = torch.full((n,), len(cout), device=cout.device).scatter_reduce_(0, aretes[:, i].flatten(), i.repeat(2), "amin")
    return bonne & (premier[aretes[0]] == torch.arange(len(cout), device=cout.device)) & (premier[aretes[1]] == torch.arange(len(cout), device=cout.device))


def fusionner(aretes, bord, S, cout, voulu, limite=torch.inf, garder=()):
    """Fusion ascendante. `S` : dict de sommes par élément (leur première dimension), dont `n`. `cout(S, aretes, bord)` : prix de chaque réunion. S'arrête à `voulu` éléments, ou quand plus rien ne coûte moins que `limite`.

    `garder` : nombres d'éléments où photographier la partition. Rend l'étiquette finale, et {nombre: étiquette}."""
    n = len(S["n"])
    ou, photos, reste = torch.arange(n, device=aretes.device), {}, sorted(garder, reverse=True)
    while n > voulu and aretes.shape[1]:
        c = cout(S, aretes, bord)
        choix = meilleures(aretes, torch.where(c < limite, c, torch.inf), n)
        if not choix.any():
            break
        trop = int(choix.sum()) - (n - max([voulu, *[k for k in reste if k < n][:1]]))
        if trop > 0:
            i = choix.nonzero()[:, 0]
            choix[i[c[i].argsort(descending=True)[:trop]]] = False
        vers = unir(aretes, choix, n)
        n = int(vers.max()) + 1
        ou, S = vers[ou], {k: ajouter(x, vers, n) for k, x in S.items()}
        aretes, bord = refaire_aretes(aretes, bord, vers)
        while reste and n <= reste[0]:
            photos[reste.pop(0)] = ou.clone()
    for k in reste:
        photos[k] = ou.clone()
    return ou, photos


# ------------------------------------------------------------------------------------------------ des vues aux nœuds


def reduire(z, d=COMPOSANTES):
    """Mêmes distances, moins de nombres : les premières composantes."""
    if z.shape[1] <= d:
        return z
    c = z - z.mean(0)
    return c @ torch.linalg.eigh(c.T @ c)[1][:, -d:]


def teinte_et_clarte(lin):
    """Logarithme d'une couleur linéaire [n, 3] : trois écarts à la clarté, puis la clarté."""
    rgb = torch.log(lin.float() + 0.02)
    L = rgb.mean(1, keepdim=True)
    return torch.cat([rgb - L, L], 1)


def lineaire(im):
    return np.where(im <= 0.04045, im / 12.92, ((im + 0.055) / 1.055) ** 2.4).astype(np.float32)


def lire_vue(cas, tetes, reseaux, photos, dev):
    """Cellules d'une vue : place, normale, grille, description des têtes (comparable entre vues), des réseaux (dans la vue seulement), couleur et trame."""
    from PIL import Image

    from labo.bords import avis_cellules
    from labo.reel.frontieres import grille, pas_mm, raster_de

    d = raster_de(cas)
    c, forme = np.sort(d["place"]["cellules"]).astype(np.int64), d["place"]["forme"]
    h, w, q = (int(x) for x in forme)
    P, sur = d["P"].float(), d["N"].float().norm(dim=1) > 0.5  # hors du maillage, le point vaut (0, 0, 0)
    im = np.asarray(Image.open(photos / f"{cas}__0_base.png").convert("RGB"), np.float32)[: h * q, : w * q] / 255
    lin = lineaire(im)
    couleur = teinte_et_clarte(torch.from_numpy(lin.reshape(h, q, w, q, 3).mean((1, 3)).reshape(-1, 3)[c]))
    v = {"P": P, "N": d["N"].float(), "carte": torch.as_tensor(grille(np.arange(len(c)), c, forme, -1)), "pas": pas_mm(P.numpy(), c, forme), "cos": d["x"][110].float().clamp(0.05, 1),
         "couleur": couleur, "trame": d["x"][28:34].float().T.nan_to_num(0)}
    for nom, dossiers in tetes.items():
        r = avis_cellules(dossiers, cas)
        v[nom], v[f"b|{nom}"] = torch.cat([z * p**0.5 for p, z, _ in r], 1), sum(p * b for p, _, b in r)
    for nom, dossier in reseaux.items():
        (_, z, b), = avis_cellules(dossier, cas)
        v[nom], v[f"b|{nom}"] = reduire(z.to(dev)).half().cpu(), b
    numero = torch.where(sur, sur.cumsum(0) - 1, -1)
    v["carte"] = torch.where(v["carte"] >= 0, numero[v["carte"].clamp_min(0)], -1)
    return {k: x[sur] if torch.is_tensor(x) and k != "carte" else x for k, x in v.items()} | {"sur": sur}


def noeuds(V, pas):
    """Un nœud par cube de côté `pas` touché par une cellule : numéro du nœud de chaque cellule de chaque vue, et les cubes, triés."""
    k = [torch.floor(v["P"] / pas).long() + 100_000 for v in V]
    cle = torch.cat([(x[:, 0] << 40) + (x[:, 1] << 20) + x[:, 2] for x in k])
    cubes, i = cle.unique(return_inverse=True)
    return list(i.split([len(x) for x in k])), cubes


def voisins(V, ou, cubes, pas):
    """Arêtes entre nœuds qui se touchent, dans une vue sans saut de profondeur, ou dans l'espace."""
    A = []
    for d in [(x, y, z) for x in (0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1) if (x, y, z) > (0, 0, 0)]:
        autre = cubes + (d[0] << 40) + (d[1] << 20) + d[2]
        j = torch.searchsorted(cubes, autre).clamp_max(len(cubes) - 1)
        m = cubes[j] == autre
        A.append(torch.stack([m.nonzero()[:, 0], j[m]]))
    for v, i in zip(V, ou):
        g = v["carte"]
        for a, b in ((g[:, :-1], g[:, 1:]), (g[:-1], g[1:]), (g[:-1, :-1], g[1:, 1:]), (g[1:, :-1], g[:-1, 1:])):
            m = (a >= 0) & (b >= 0)
            a, b = a[m], b[m]
            m = (v["P"][a] - v["P"][b]).norm(dim=1) < 3 * pas
            A.append(torch.stack([i[a[m]], i[b[m]]]))
    a = torch.cat(A, 1).sort(0).values
    return a[:, a[0] != a[1]].unique(dim=1)


def raccrocher(P, aretes, part=PART_COMPTEE):
    """Arêtes de plus : un éclat isolé, plus petit que la part comptée, se relie à l'atome le plus proche d'un grand morceau."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree

    P, a = P.cpu().numpy(), aretes.cpu().numpy()
    c = connected_components(coo_matrix((np.ones(a.shape[1]), a), (len(P), len(P))), directed=False)[1]
    petit = np.bincount(c)[c] < part * len(P)
    if not petit.any() or petit.all():
        return aretes
    grands, i = np.flatnonzero(~petit), np.flatnonzero(petit)
    j = grands[cKDTree(P[grands]).query(P[i])[1]]
    return torch.cat([aretes, torch.as_tensor(np.sort(np.stack([i, j]), 0), device=aretes.device)], 1)


def moyenner(V, ou, n, cle, dev):
    """Moyenne par nœud d'une mesure comparable entre vues, pesée par l'inclinaison."""
    s, w = 0, torch.zeros(n, device=dev)
    for v, i in zip(V, ou):
        i, c = i.to(dev), (v["cos"] ** 2).to(dev)
        x = v[cle].to(dev).float() * c[:, None]
        s = s + ajouter(x, i, n)
        w += ajouter(c, i, n)
    return s / w[:, None]


def lisser(x, aretes, tours):
    """Moyenne d'un nœud et de ses voisins, plusieurs fois."""
    n = len(x)
    for _ in range(tours):
        s, k = x.clone(), torch.ones(n, device=x.device)
        for a, b in (aretes, aretes.flip(0)):
            s.index_add_(0, a, x[b])
            k.index_add_(0, a, torch.ones_like(k[a]))
        x = s / k[:, None]
    return x


# ------------------------------------------------------------------------------------------------ préparer un objet


def cas_de(objet, lectures=None):
    """Les vues d'un objet, d'après les lectures de t13. `lectures` : `<dossier>/<réseau>` d'un objet neuf, au lieu des lectures de développement."""
    from labo.reel.empiler import lecture_de

    return sorted(f.stem for f in ((lectures / "t13" if lectures else lecture_de(objet, "t13")) / "lectures").glob(f"{objet}_*_v8.pt"))


def preparer_un(objet, tetes, reseaux, photos, dev, par_atome=NOEUDS_PAR_ATOME, lectures=None):
    """Un objet réel : ses vues lues, puis ses atomes."""
    cas = cas_de(objet, lectures)
    return assembler(objet, cas, [lire_vue(c, tetes, reseaux, photos, dev) for c in cas], tetes, reseaux, dev, par_atome)


@torch.no_grad()
def assembler(objet, cas, V, tetes, reseaux, dev, par_atome=NOEUDS_PAR_ATOME):
    """Tout ce qu'il faut pour fusionner des atomes : leurs sommes, leurs arêtes, et le chemin des cellules aux atomes. `V` : les vues au format de `lire_vue`, d'un objet réel ou d'une scène simulée (`labo.juge`)."""
    pas = float(np.median([v["pas"] for v in V]))
    ou, cubes = noeuds(V, pas)
    n = len(cubes)
    aretes = voisins(V, ou, cubes, pas).to(dev)
    M = {k: moyenner(V, ou, n, k, dev) for k in ("P", "N", "couleur", "trame", *tetes)}
    N = torch.nn.functional.normalize(lisser(M["N"], aretes, 2), dim=1)
    # 2. les atomes : réunion à la Ward sur la description, la couleur et la normale
    tete = next(iter(tetes))
    X = torch.cat([lisser(reduire(M[tete]), aretes, 1), 1.5 * lisser(M["couleur"], aretes, 1), 1.0 * N, 0.12 * M["P"] / pas], 1)
    ward = lambda S, a, b: (S["n"][a[0]] * S["n"][a[1]] / (S["n"][a[0]] + S["n"][a[1]])) * ((S["x"][a[0]] / S["n"][a[0], None] - S["x"][a[1]] / S["n"][a[1], None]) ** 2).sum(1)
    un = torch.ones(n, device=dev)
    at, _ = fusionner(aretes, torch.ones(aretes.shape[1], 1, device=dev), {"n": un, "x": X}, ward, max(200, n // par_atome))
    m = int(at.max()) + 1
    # 3. les sommes des atomes
    S = {"n": ajouter(un, at, m), "P": ajouter(M["P"], at, m), "N": ajouter(N, at, m)}
    for k in ("couleur", "trame", *tetes):
        S[k], S[f"{k}²"] = ajouter(M[k], at, m), ajouter((M[k] ** 2).sum(1), at, m)
    for k in reseaux:
        d = V[0][k].shape[1]
        s, s2, c = torch.zeros(m, len(V), d, device=dev), torch.zeros(m, len(V), device=dev), torch.zeros(m, len(V), device=dev)
        for j, (v, i) in enumerate(zip(V, ou)):
            z, t = v[k].to(dev).float(), at[i.to(dev)]
            s[:, j], s2[:, j], c[:, j] = ajouter(z, t, m), ajouter((z**2).sum(1), t, m), ajouter(torch.ones(len(z), device=dev), t, m)
        S[k], S[f"{k}²"], S["vus"] = s, s2, c
    a, l = refaire_aretes(aretes, torch.ones(aretes.shape[1], 1, device=dev), at)
    b = raccrocher(S["P"] / S["n"][:, None], a)
    a, l = b, torch.cat([l, torch.ones(b.shape[1] - a.shape[1], 1, device=dev)])
    biais = {k: float(np.mean([v[f"b|{k}"] for v in V])) for k in (*tetes, *reseaux)}
    return {"objet": objet, "cas": cas, "pas": pas, "biais": biais, "noeud": ou, "sur": [v["sur"] for v in V], "atome": at.cpu(), "P": M["P"].cpu(), "N": N.cpu(), "S": {k: x.half() if x.dim() == 3 else x for k, x in S.items()}, "aretes": a, "longueur": l[:, 0]}


def verite_des_atomes(d):
    """Matière de chaque nœud, 0 inconnue, et le nom des matières. Ne sert qu'à apprendre la règle sur d'autres objets et à noter. `sneakers` : zone de réglage seule."""
    from labo.reel.cotes import verite_de
    from labo.reel.frontieres import raster_de
    from labo.reel.zones import cote

    n, votes = len(d["atome"]), None
    for cas, i, sur in zip(d["cas"], d["noeud"], d["sur"]):
        r = raster_de(cas)
        e, noms = verite_de(cas, r)
        e = np.where(e > 0, e, 0)
        if d["objet"] == "sneakers":
            e = np.where(cote(r["P"].float().numpy()) == -1, e, 0)
        votes = torch.zeros(n, len(noms) + 1) if votes is None else votes
        votes.index_put_((i, torch.as_tensor(e)[sur].long()), torch.ones(len(i)), accumulate=True)
    e = torch.where(votes[:, 1:].sum(1) > 0, votes[:, 1:].argmax(1) + 1, 0)
    return e, noms


# ------------------------------------------------------------------------------------------------ juger une frontière

CHAINE = {"t13": 0.226, "M1": 0.552, "q": 0.565}  # M1 porte aussi le poids de N115, dont les descriptions n'existent pas
ZERO = 0.324
INDICES = ["cote", "ecart", "teinte", "clarte", "trame", "cote au bord", "ecart au bord", "teinte au bord", "clarte au bord", "trame au bord", "pli creux", "pli bombe", "marche", "masques"]


def ecart_carre(S, cle, a):
    """Écart entre moyennes au carré, et désordres internes des deux éléments."""
    n = S["n"]
    ma, mb = S[cle][a[0]] / n[a[0], None], S[cle][a[1]] / n[a[1], None]
    d = lambda i, m: (S[f"{cle}²"][i] / n[i] - (m**2).sum(1)).clamp_min(0)
    return ((ma - mb) ** 2).sum(1), d(a[0], ma) + d(a[1], mb)


def cote_et_ecart(S, a, biais, bloc=4000):
    """Cote moyenne de la chaîne entre deux éléments et l'écart seul de leurs moyennes. Un réseau se compare vue par vue, là où les deux sont vus."""
    cote, ecart = torch.full((a.shape[1],), -ZERO, device=a.device), torch.zeros(a.shape[1], device=a.device)
    D, V = ecart_carre(S, "q", a)
    cote += CHAINE["q"] * (biais["q"] - D - V).clamp(-6, 6)
    ecart += CHAINE["q"] * D
    for k in ("t13", "M1"):
        for s in range(0, a.shape[1], bloc):
            i, j = a[:, s:s + bloc]
            ca, cb = S["vus"][i], S["vus"][j]
            ma, mb = S[k][i] / ca.clamp_min(1)[..., None], S[k][j] / cb.clamp_min(1)[..., None]
            d = ((ma - mb) ** 2).sum(-1)
            v = (S[f"{k}²"][i] / ca.clamp_min(1) - (ma**2).sum(-1)).clamp_min(0) + (S[f"{k}²"][j] / cb.clamp_min(1) - (mb**2).sum(-1)).clamp_min(0)
            w = ca * cb * ((ca >= 2) & (cb >= 2))
            t = w.sum(1)
            vu = t > 0  # jamais vus ensemble : la description des têtes parle seule, avec le même poids
            r = torch.where(vu, (w * (biais[k] - d - v).clamp(-8, 8)).sum(1) / t.clamp_min(1), (biais["q"] - D[s:s + bloc] - V[s:s + bloc]).clamp(-6, 6))
            cote[s:s + bloc] += CHAINE[k] * r
            ecart[s:s + bloc] += CHAINE[k] * torch.where(vu, (w * d).sum(1) / t.clamp_min(1), D[s:s + bloc])
    return cote, ecart


def simples(S, a):
    """Teinte, clarté et trame : écart entre moyennes."""
    m = lambda k: S[k][a[0]] / S["n"][a[0], None] - S[k][a[1]] / S["n"][a[1], None]
    c = m("couleur")
    return [c[:, :3].norm(dim=1), c[:, 3].abs(), m("trame").norm(dim=1)]


def forme(S, a):
    """Pli creux, pli bombé et marche entre deux atomes : ce que le maillage montre à leur frontière."""
    n = S["n"][:, None]
    P, N = S["P"] / n, torch.nn.functional.normalize(S["N"], dim=1)
    v, c = P[a[1]] - P[a[0]], (N[a[0]] * N[a[1]]).sum(1).clamp(-1, 1)
    creux = (v * (N[a[1]] - N[a[0]])).sum(1) < 0
    angle = torch.acos(c)
    return [torch.where(creux, angle, 0.0), torch.where(creux, 0.0, angle), ((v * (N[a[0]] + N[a[1]])).sum(1).abs() / 2 / v.norm(dim=1).clamp_min(1e-6))]


def desaccord_des_masques(d, dossier, images=("base",), dev="cuda"):
    """Pour chaque arête entre atomes, la part des masques qui prennent l'un sans l'autre, en moyenne sur les photos qui montrent les deux. Jamais vus ensemble : la moyenne de l'objet."""
    a, m = d["aretes"].to(dev), len(d["S"]["n"])
    somme, vues = torch.zeros(a.shape[1], device=dev), torch.zeros(a.shape[1], device=dev)
    for cas, i, sur in zip(d["cas"], d["noeud"], d["sur"]):
        t = d["atome"].to(dev)[i.to(dev)]
        c = ajouter(torch.ones(len(t), device=dev), t, m)
        g = ((c[a[0]] >= 2) & (c[a[1]] >= 2)).nonzero()[:, 0]
        for nom in images:
            with np.load(dossier / f"{cas}_{nom}.npz") as z:
                M = torch.as_tensor(np.unpackbits(z["m"], axis=1, count=int(z["n"])), device=dev).float()[:, sur.to(dev)]
            if not len(M) or not len(g):
                continue
            f = (ajouter(M.T, t, m) / c.clamp_min(1)[:, None]).half()  # part de chaque atome dans chaque masque
            for h in g.split(20_000):
                x, y = f[a[0, h]], f[a[1, h]]
                tous = torch.maximum(x, y).float().sum(1)
                vu = tous > 0.5
                somme[h] += torch.where(vu, 1 - torch.minimum(x, y).float().sum(1) / tous.clamp_min(1e-3), 0.0)
                vues[h] += vu
    r = somme / vues.clamp_min(1)
    return torch.where(vues > 0, r, r[vues > 0].mean() if (vues > 0).any() else 0.0)


def bord_des_atomes(S, a, longueur, biais, masques=None):
    """Sommes le long de la frontière de deux atomes voisins : la longueur, puis chaque indice multiplié par elle."""
    cote, ecart = cote_et_ecart(S, a, biais)
    f = torch.stack([cote, ecart, *simples(S, a), *forme(S, a), torch.zeros_like(cote) if masques is None else masques], 1)
    return torch.cat([torch.ones(len(f), 1, device=f.device), f], 1) * longueur[:, None]


def indices(S, a, bord, biais):
    """[arêtes, INDICES] : entre pièces entières, puis le long de la frontière."""
    cote, ecart = cote_et_ecart(S, a, biais)
    x = torch.stack([cote, ecart, *simples(S, a)], 1)
    return torch.cat([x, bord[:, 1:] / bord[:, :1]], 1)


def logit(regle, X):
    """Log-cote « même matière » d'une règle : les indices bornés et réduits, puis une somme pesée."""
    t = lambda k: torch.as_tensor(regle[k], dtype=torch.float32, device=X.device)
    return ((X.clamp(t("bas"), t("haut")) - t("moyenne")) / t("ecart")) @ t("poids") + regle["zero"]


def etat(d, l=None):
    """Sommes, arêtes et sommes de frontière des atomes, ou des pièces `l` (une étiquette par atome). Quelques centaines de pièces se traitent plus vite sur le processeur."""
    if "bord" not in d:
        d["S"] = {k: x.float() for k, x in d["S"].items()}
        d["bord"] = bord_des_atomes(d["S"], d["aretes"], d["longueur"], d["biais"], d.get("masques"))
    if l is None:
        return d["S"], d["aretes"], d["bord"]
    n = int(l.max()) + 1
    r = {k: ajouter(x, l, n) for k, x in d["S"].items()}, *refaire_aretes(d["aretes"], d["bord"], l)
    return r if n > 2000 else ({k: x.cpu() for k, x in r[0].items()}, r[1].cpu(), r[2].cpu())


def decouper(d, regle, taille=TAILLE, voulu=30, garder=()):
    """Fusionne les atomes d'un objet : d'abord les frontières les moins crédibles, et à crédit égal les plus petites pièces."""
    S, a, b = etat(d)
    total = S["n"].sum()

    def cout(S, a, b):
        petit = torch.minimum(S["n"][a[0]], S["n"][a[1]]) / total
        return -logit(regle, indices(S, a, b, d["biais"])) + taille * torch.log(petit / PART_COMPTEE)

    return fusionner(a, b, S, cout, voulu, garder=garder)


def reunir_sures(d, l, regle, seuils):
    """Réunit encore les pièces `l` dont la frontière est peu crédible, quelle que soit leur taille : tant que la log-cote « même matière » dépasse chaque seuil, du plus haut au plus bas. {seuil: étiquette par atome}."""
    r = {}
    for x in sorted(seuils, reverse=True):
        S, a, b = etat(d, l)
        l = fusionner(a, b, S, lambda S, a, b: -logit(regle, indices(S, a, b, d["biais"])), 1, limite=-x)[0].to(l.device)[l]
        r[x] = l
    return r


MAIN = dict(zip(INDICES, [0.0, -0.8, -3.0, -0.5, -0.3, 0.0, -0.4, -2.0, -0.5, -0.2, -0.8, -0.2, -1.0, 0.0]))  # règle de départ, à la main
DEPART = {"poids": list(MAIN.values()), "zero": 3.0, "moyenne": [0.0] * len(INDICES), "ecart": [1.0] * len(INDICES), "bas": [-10.0] * len(INDICES), "haut": [20.0] * len(INDICES)}


# ------------------------------------------------------------------------------------------------ noter


def plafond(e, l):
    """ARI si chaque pièce prend sa matière majoritaire. `e` : matière vraie, 0 inconnue."""
    from labo.reel.zones import ari_table, table

    g = e > 0
    C, v, p = table(e[g], l[g])
    return ari_table(table(e[g], C.argmax(0)[np.searchsorted(p, l[g])])[0])


def compter(l, n=None):
    """Pièces de plus de 0,1 % de la surface."""
    c = np.bincount(l, n)
    return int((c > PART_COMPTEE * c.sum()).sum())


def charger(dossier, objet, dev="cuda"):
    d = torch.load(dossier / f"{objet}.pt", weights_only=False, map_location="cpu")
    for k in ("aretes", "longueur", "masques"):
        if k in d:
            d[k] = d[k].to(dev)
    d["S"] = {k: x.to(dev) for k, x in d["S"].items()}
    return d


def comptes(d, dossier):
    """[atomes, matières + 1], et le nom des matières."""
    v = torch.load(dossier / f"{d['objet']}_verite.pt", weights_only=False)
    e = v["e"].long()
    return torch.zeros(len(d["S"]["n"]), int(e.max()) + 1).index_put_((d["atome"], e), torch.ones(len(e)), accumulate=True).to(d["aretes"].device), v["noms"]


# ------------------------------------------------------------------------------------------------ apprendre la règle

ECHELLES = (4000, 2000, 1000, 500, 250, 120)


def exemples(d, V, regle, taille=TAILLE, purete=0.9):
    """Frontières d'un objet annoté (`V` : `comptes`), à plusieurs finesses : indices, « même matière », poids. Sans frontière sûre d'un côté ou de l'autre, l'exemple est laissé."""
    _, photos = decouper(d, regle, taille, min(ECHELLES), ECHELLES)
    X, y, w = [], [], []
    for l in photos.values():
        n = int(l.max()) + 1
        S, a, b = etat(d, l)
        v = ajouter(V, l, n).to(a.device)
        sur = v[:, 1:].sum(1)
        ok = (sur > 0.5 * v.sum(1)) & (v[:, 1:].amax(1) > purete * sur)
        g = ok[a[0]] & ok[a[1]]
        X.append(indices(S, a[:, g], b[g], d["biais"]).cpu())
        mat = v[:, 1:].argmax(1)
        y.append((mat[a[0]] == mat[a[1]])[g].cpu())
        w.append(torch.minimum(S["n"][a[0]], S["n"][a[1]])[g].sqrt().cpu())
        w[-1] /= w[-1].sum().clamp_min(1e-9)
    X, y, w = torch.cat(X), torch.cat(y), torch.cat(w)
    for s in (True, False):
        if (y == s).any():
            w[y == s] /= w[y == s].sum()
    return X.nan_to_num(0), y, w


def ajuster(D, retrait=3e-3):
    """Règle logistique apprise sur les exemples de plusieurs objets, à parts égales. Un indice ne peut jouer que dans son sens : une cote réunit, un écart sépare."""
    X, y, w = (torch.cat([t[i] for t in D]) for i in range(3))
    X, y, w = X.double(), y.double(), w.double() / w.sum()
    bas, haut = X.quantile(0.005, 0) if len(X) < 1e6 else X.amin(0), X.quantile(0.995, 0) if len(X) < 1e6 else X.amax(0)
    X = X.clamp(bas, haut)
    m, s = X.mean(0), X.std(0).clamp_min(1e-6)
    Z = (X - m) / s
    sens = torch.tensor([1.0 if n.startswith("cote") else -1.0 for n in INDICES], dtype=torch.double)
    r, c = torch.full((X.shape[1],), 0.3, dtype=torch.double, requires_grad=True), torch.zeros(1, dtype=torch.double, requires_grad=True)
    opt = torch.optim.LBFGS([r, c], max_iter=300, line_search_fn="strong_wolfe")
    poids = lambda: sens * r**2

    def tour():
        opt.zero_grad()
        p = (w * torch.nn.functional.binary_cross_entropy_with_logits(Z @ poids() + c, y, reduction="none")).sum() + retrait * (poids() ** 2).sum()
        p.backward()
        return p

    opt.step(tour)
    return {"poids": poids().tolist(), "zero": float(c), "moyenne": m.tolist(), "ecart": s.tolist(), "bas": bas.tolist(), "haut": haut.tolist()}, float(tour().detach())


# ------------------------------------------------------------------------------------------------ masques d'un segmenteur


@torch.no_grad()
def masques_de_photo(modele, prepare, im, forme, points=32, lot=128, iou=0.75, stable=0.88, double=0.85):
    """Masques [M, h, w] d'une photo, à la finesse des cellules : une grille de points, trois masques par point, les plus sûrs, sans doublon."""
    h, w, q = forme
    dev, g = modele.device, (np.arange(points) + 0.5) / points
    e = prepare(images=im, return_tensors="pt").to(dev)
    vues = modele.get_image_embeddings(e["pixel_values"])
    xy = torch.as_tensor(np.stack(np.meshgrid(g, g), -1).reshape(-1, 2) * 1024, dtype=torch.float32, device=dev)
    M, N = [], []
    for p in xy.split(lot):
        r = modele(image_embeddings=vues, input_points=p[None, :, None], input_labels=torch.ones(1, len(p), 1, dtype=torch.long, device=dev), multimask_output=True)
        m, n = r.pred_masks[0].flatten(0, 1).float(), r.iou_scores[0].flatten().float()
        s = (m > 1).sum((1, 2)) / (m > -1).sum((1, 2)).clamp_min(1)
        ok = (n > iou) & (s > stable)
        if ok.any():  # la photo est étirée en carré par le modèle : la remettre à la taille des cellules suffit
            M.append(torch.nn.functional.interpolate(m[ok][:, None], (h, w), mode="bilinear", antialias=True)[:, 0] > 0), N.append(n[ok])
    if not M:
        return np.zeros((0, h, w), bool), np.zeros(0, np.float32)
    M, N = torch.cat(M), torch.cat(N)
    o = N.argsort(descending=True)
    M, N = M[o], N[o]
    F = M.flatten(1).float()
    c, t = F @ F.T, F.sum(1)
    J = (c / (t[:, None] + t - c).clamp_min(1)).cpu().numpy() > double
    garde = []
    for i in range(len(J)):  # du plus sûr au moins sûr
        if not J[i, garde].any():
            garde.append(i)
    return M[garde].cpu().numpy(), N[garde].cpu().numpy()


def masques_des_photos(objets, sortie, photos, images=("base",), nom_modele="facebook/sam2.1-hiera-large", dev="cuda", points=32, lectures=None):
    """Masques automatiques de SAM 2.1 (Apache 2.0, poids publics) sur chaque photo, ramenés aux cellules : `<sortie>/<cas>_<image>.npz`, `m` [masques, cellules] en bits. Aucune étiquette."""
    from PIL import Image
    from transformers import Sam2Model, Sam2Processor

    from labo.reel.frontieres import raster_de

    modele, prepare = Sam2Model.from_pretrained(nom_modele, dtype=torch.float16).to(dev).eval(), Sam2Processor.from_pretrained(nom_modele)
    sortie.mkdir(parents=True, exist_ok=True)
    for objet in objets:
        for cas in cas_de(objet, lectures):
            faire = [n for n in images if not (sortie / f"{cas}_{n}.npz").exists()]
            place = raster_de(cas)["place"] if faire else None
            for nom in faire:
                c, (h, w, q) = np.sort(place["cellules"]).astype(np.int64), (int(x) for x in place["forme"])
                im = np.zeros((h * q, w * q, 3), np.uint8)
                lu = np.asarray(Image.open(photos / f"{cas}__0_{nom}.png").convert("RGB"))[: h * q, : w * q]
                im[: lu.shape[0], : lu.shape[1]] = lu
                with torch.autocast(dev, torch.float16):
                    M, n = masques_de_photo(modele, prepare, Image.fromarray(im), (h, w, q), points)
                M = M.reshape(len(M), h * w)[:, c]
                gros = M.sum(1) >= 6
                np.savez_compressed(sortie / f"{cas}_{nom}.npz", m=np.packbits(M[gros], 1), n=len(c), score=n[gros])


# ------------------------------------------------------------------------------------------------ s'en servir et regarder


def par_vue(d, par_noeud):
    """{cas: étiquette de chaque cellule}, d'après celle de chaque nœud. Une cellule hors du maillage prend celle de la cellule la plus proche dans l'image."""
    from scipy import ndimage

    from labo.reel.frontieres import grille, raster_de

    vues = {}
    for cas, i, sur in zip(d["cas"], d["noeud"], d["sur"]):
        t = np.full(len(sur), -1, np.int64)
        t[sur.numpy()] = par_noeud[i.numpy()]
        if (t < 0).any():
            p = raster_de(cas)["place"]
            c, (h, w) = np.sort(p["cellules"]).astype(np.int64), (int(x) for x in p["forme"][:2])
            g = grille(t, c, (h, w), -1)
            g = g[tuple(ndimage.distance_transform_edt(g < 0, return_distances=False, return_indices=True))]
            t = g.reshape(-1)[c]
        vues[cas] = t
    return vues


def pieces(d, regle, voulu=VOULU, sur=SUR, taille=TAILLE, vues=True):
    """`d` : un objet préparé. `regle` : une règle, ou {objet: règle apprise sans lui, "tous": règle de tous}. Rend {cas: pièce de chaque cellule de la vue}, puis les points de la surface, leurs normales et leur pièce. Les numéros sont les mêmes partout."""
    r = regle if "poids" in regle else regle.get(d["objet"], regle["tous"])
    with torch.no_grad():
        l = decouper(d, r, taille, voulu, [voulu])[1][voulu]
        l = reunir_sures(d, l, r, [sur])[sur].cpu()
    l = l[d["atome"]].numpy()
    return par_vue(d, l) if vues else None, d["P"].numpy(), d["N"].numpy(), l


def ecrire(d, vues, P, N, l, sortie):
    """Au format des cartes de `labo.surface` : une carte par vue et la surface, dans `<sortie>/<objet>/3d`."""
    from labo.reel.frontieres import raster_de

    but = sortie / d["objet"] / "3d"
    but.mkdir(parents=True, exist_ok=True)
    assert l.max() < 65_535
    for cas, t in vues.items():
        p = raster_de(cas)["place"]
        ordre = np.argsort(np.argsort(p["cellules"]))  # `t` suit les cellules triées
        np.savez_compressed(but / f"{cas}.npz", e=t[ordre].astype(np.uint16), forme=p["forme"], origine=p["origine"], cellules=p["cellules"])
    np.savez_compressed(but / f"{d['objet']}_surface.npz", points=P, normales=N, matiere=l.astype(np.uint16))


def planche(d, vues, sortie, photos, n=2, haut=560):
    """Photo et pièces côte à côte, bords en noir, pour `n` vues éloignées. `sneakers` : seule la zone de réglage se montre."""
    from PIL import Image

    from labo.reel.frontieres import grille, raster_de
    from labo.reel.zones import cote

    h_, bandes = np.random.default_rng(1), []
    teintes = h_.integers(60, 256, (1 + max(int(v.max()) for v in vues.values()), 3)).astype(np.uint8)
    choix = [c for _, c in sorted(((cote(raster_de(c)["P"].float().numpy()) == -1).sum() if d["objet"] == "sneakers" else 0, c) for c in vues)][::-1][:n] if d["objet"] == "sneakers" else list(vues)[:n]
    for cas in choix:
        r = raster_de(cas)
        c, (h, w, q) = np.sort(r["place"]["cellules"]).astype(np.int64), (int(x) for x in r["place"]["forme"])
        voir = cote(r["P"].float().numpy()) == -1 if d["objet"] == "sneakers" else np.ones(len(c), bool)
        l = grille(np.where(voir, vues[cas], -1), c, (h, w), -1)
        im = np.asarray(Image.open(photos / f"{cas}__0_base.png").convert("RGB"))[: h * q, : w * q]
        g = np.where((l >= 0)[..., None], teintes[l], 255).astype(np.uint8)
        bord = np.zeros(l.shape, bool)
        bord[:, 1:] |= l[:, 1:] != l[:, :-1]
        bord[1:] |= l[1:] != l[:-1]
        g[bord & (l >= 0)] = 0
        plein = lambda x: x.repeat(q, 0).repeat(q, 1)
        photo = np.where(plein(grille(voir, c, (h, w), False))[..., None], im, 255).astype(np.uint8)
        y, x = np.nonzero(plein(l) >= 0)
        cadre = np.s_[y.min():y.max() + 1, x.min():x.max() + 1]
        b = np.concatenate([photo[cadre], plein(g)[cadre]], 1)
        bandes.append(np.asarray(Image.fromarray(b).resize((round(b.shape[1] * haut / b.shape[0]), haut))))
    large = max(b.shape[1] for b in bandes)
    Image.fromarray(np.concatenate([np.pad(b, ((0, 6), (0, large - b.shape[1]), (0, 0)), constant_values=255) for b in bandes])).save(sortie, quality=88)


# ------------------------------------------------------------------------------------------------ ligne de commande


def cote_de_la_chaine(objet, a):
    """Cote de la chaîne entre 3 000 points de surface et leur matière, gardées dans `--nappes`."""
    from labo.reel.couples import nappe_de

    f = a.nappes / f"{objet}.pt"
    if not f.exists():
        _, _, P, N, pas, total, _, e, noms = nappe_de(objet, a.essai, json.loads(a.reglages.read_text(encoding="utf-8"))[a.essai], a.tetes)
        a.nappes.mkdir(parents=True, exist_ok=True)
        torch.save({"P": P, "N": N, "pas": float(pas), "total": total.half(), "e": e, "noms": noms}, f)
    return torch.load(f, weights_only=False)


def melanges(e, l, noms, combien=6):
    """Ce que les pièces mêlent encore : (matière noyée, matière majoritaire, part de la surface notée en %)."""
    from labo.reel.zones import table

    g = e > 0
    C, v, _ = table(e[g], l[g])
    m, T = C.argmax(0), {}
    for i, k in zip(*np.nonzero(C)):
        if i != m[k]:
            T[i, m[k]] = T.get((i, m[k]), 0) + 100 * C[i, k] / C.sum()
    return [(noms[v[i]], noms[v[j]], round(float(x), 2)) for (i, j), x in sorted(T.items(), key=lambda t: -t[1])[:combien]]


def noter(objet, a, regles):
    """Pièces comptées, plafond sur toute la surface et sur les 3 000 points, puis ARI de la chaîne qui réunit les pièces, par niveau."""
    from scipy.spatial import cKDTree

    from labo.reel.plafond import NIVEAUX, regrouper
    from labo.reel.zones import ari_table, table

    d = charger(a.dossier, objet, a.dev)
    v, n = torch.load(a.dossier / f"{objet}_verite.pt", weights_only=False), cote_de_la_chaine(objet, a)
    _, P, _, l = pieces(d, regles, vues=False)
    e, g, k = v["e"].numpy(), n["e"] > 0, l[cKDTree(P).query(n["P"])[1]]
    G = regrouper(n["total"].float().numpy(), k, NIVEAUX)
    return {"pieces": compter(l), "plafond": plafond(e, l), "points": plafond(np.maximum(n["e"], 0), k), "chaine": {x: ari_table(table(n["e"][g], G[x][g])[0]) for x in NIVEAUX}, "melanges": melanges(e, l, v["noms"])}


def principal():
    from labo.reel.couples import TOUS

    liste, dossiers = lambda x: x.split(","), lambda x: x.split("=", 1)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="faire", required=True)
    q = {n: s.add_parser(n) for n in ("masques", "preparer", "apprendre", "decouper", "noter")}
    for n, x in q.items():
        x.add_argument("dossier", type=Path)
        if n in ("apprendre", "decouper", "noter"):
            x.add_argument("regles", type=Path)
        if n in ("masques", "preparer"):
            x.add_argument("--photos", type=Path, required=True)
            x.add_argument("--images", type=liste, default=["base"])
            x.add_argument("--lectures", type=Path, help="`<dossier>/<réseau>` d'un objet neuf, au lieu des lectures de développement")
        if n in ("preparer", "noter"):
            x.add_argument("--tetes", type=dossiers, nargs="+", required=True)
        x.add_argument("--objets", type=liste, default=list(TOUS))
        x.add_argument("--dev", default="cuda")
        x.add_argument("--memoire", type=float, default=0, help="Go de mémoire de carte au plus")
    q["preparer"].add_argument("--reseaux", type=dossiers, nargs="+", required=True)
    q["preparer"].add_argument("--masques", type=Path)
    q["preparer"].add_argument("--sans_verite", action="store_true", help="un objet sans annotation : il se découpe, il n'apprend ni ne se note")
    q["decouper"].add_argument("sortie", type=Path)
    q["decouper"].add_argument("--planches", type=Path, help="les photos : dessine aussi une planche par objet")
    q["noter"].add_argument("--reglages", type=Path, required=True)
    q["noter"].add_argument("--essai", required=True)
    q["noter"].add_argument("--nappes", type=Path, required=True)
    q["noter"].add_argument("--json", type=Path)
    a = p.parse_args()
    assert "straw_hat" not in a.objets, "straw_hat ne se lit pas ici"
    if a.memoire:
        torch.cuda.set_per_process_memory_fraction(a.memoire * 1e9 / torch.cuda.mem_get_info()[1])
    a.tetes = dict(getattr(a, "tetes", []))
    {"masques": lambda: masques_des_photos(a.objets, a.dossier, a.photos, a.images, dev=a.dev, lectures=a.lectures), "preparer": lambda: tout_preparer(a), "apprendre": lambda: tout_apprendre(a),
     "decouper": lambda: tout_decouper(a), "noter": lambda: tout_noter(a)}[a.faire]()


def tout_preparer(a):
    a.dossier.mkdir(parents=True, exist_ok=True)
    for o in a.objets:
        if (a.dossier / f"{o}.pt").exists():
            continue
        d = preparer_un(o, a.tetes, dict(a.reseaux), a.photos, a.dev, lectures=a.lectures)
        if a.masques:
            d["masques"] = desaccord_des_masques(d, a.masques, a.images, a.dev)
        if not a.sans_verite:
            e, noms = verite_des_atomes(d)
            torch.save({"e": e, "noms": noms}, a.dossier / f"{o}_verite.pt")
        torch.save(d, a.dossier / f"{o}.pt")
        print(o, len(d["atome"]), "nœuds", len(d["S"]["n"]), "atomes", flush=True)


def tout_apprendre(a):
    D = {}
    for o in a.objets:
        d = charger(a.dossier, o, a.dev)
        with torch.no_grad():
            D[o] = exemples(d, comptes(d, a.dossier)[0], DEPART)
    R = {o: ajuster([D[x] for x in D if x != o])[0] for o in D} | {"tous": ajuster(list(D.values()))[0]}
    a.regles.write_text(json.dumps(R, indent=1), encoding="utf-8")
    print(" ".join(f"{n} {x:+.2f}" for n, x in zip(INDICES, R["tous"]["poids"])))


def tout_decouper(a):
    regles = json.loads(a.regles.read_text(encoding="utf-8"))
    for o in a.objets:
        d = charger(a.dossier, o, a.dev)
        vues, P, N, l = pieces(d, regles)
        ecrire(d, vues, P, N, l, a.sortie)
        if a.planches:
            planche(d, vues, a.sortie / f"{o}.jpg", a.planches)
        print(o, compter(l), "pièces", flush=True)


def tout_noter(a):
    regles, R = json.loads(a.regles.read_text(encoding="utf-8")), {}
    for o in a.objets:
        R[o] = r = noter(o, a, regles)
        c = r["chaine"]
        print(f"{o:14s} {r['pieces']:4d} pièces  plafond {r['plafond']:.3f} (points {r['points']:.3f})  chaîne {c[-0.25]:.3f} à -0,25, {max(c.values()):.3f} au mieux   " + ", ".join(f"{x} dans {y} {z:g} %" for x, y, z in r["melanges"][:4]), flush=True)
    m = lambda f: float(np.mean([f(r) for r in R.values()]))
    niveaux = list(next(iter(R.values()))["chaine"])
    print(f"{'moyenne':14s} {m(lambda r: r['pieces']):4.0f} pièces  plafond {m(lambda r: r['plafond']):.3f} (points {m(lambda r: r['points']):.3f})   chaîne par niveau " + " ".join(f"{x:g}:{m(lambda r: r['chaine'][x]):.3f}" for x in niveaux) + f"   au meilleur de chaque objet {m(lambda r: max(r['chaine'].values())):.3f}")
    if a.json:
        a.json.write_text(json.dumps(R, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    principal()
