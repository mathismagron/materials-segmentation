"""E152 : la trame comme avis. Deux pièces mates ont-elles le même relief fin, quelle que soit leur couleur ?

    python -m labo.trame tissus <sortie> [--robocloth <dossier>] [--controle <dossier>] [--axf <dossier>] [--banque <racine>] [--fils 3]
    python -m labo.trame apprendre <sortie.pt> --tissus <dossier de tissus> [--lot vrais] [--graine 1] [--pas 2000]
    python -m labo.trame juger <dossier de tissus> <tete.pt> [<tete.pt> ...] [--silence]
    python -m labo.trame decrire <pièces de labo.pieces3d decouper> <sortie> --rasters <dossier> --tetes <tete.pt> [<tete.pt> ...] [--melange]

Nos têtes lisent des photos. Sur `sneakers`, elles disent toutes que la tige et le talon sont la même matière, alors que les normales tirées des 30 photos montrent deux trames sans rapport. Cet avis ne lit que ces normales :
les pentes du relief fin, déjà dans les rasters (`relief`, `affinite_contexte.descripteurs`), sans couleur ni reflet.

1. Une fenêtre de 3,5 ou 6 mm est posée dans le plan tangent, un point tous les 0,25 mm. L'inclinaison et la distance ne changent donc plus la taille d'un motif. Le plan moyen des pentes est retiré.
2. Un petit réseau à convolutions décrit la fenêtre, et la description d'une pièce est la moyenne de ses fenêtres. Même formule que partout : cote = biais - distance au carré.
3. Il apprend sur des tissus à plat, en comparant des paquets de huit fenêtres. Un paquet partage ses défauts (échelle, force du relief, flou, bruit), comme une pièce. Son zéro vient donc des tissus, jamais d'un objet annoté.
4. Il se tait quand la trame ne se lit pas : pixel trop gros, relief trop faible, ou bruit. Une fenêtre illisible ne compte pas, une pièce sans fenêtre lisible n'a pas d'avis. Les seuils sont ceux où deux tissus de contrôle
   différents passent pour les mêmes plus d'une fois sur dix.
5. Il ne sait que séparer. Deux trames semblables peuvent être deux matières, et un avis positif ne vaut donc rien (`BORNES`).

`labo.reunir` ajoute cette cote à celle de la chaîne, entre pièces mates seulement (`--trame`).

Sources des tissus :
- RoboCloth (Li et al., arXiv:2610.21090, https://huggingface.co/datasets/theialab/RoboCloth), CC BY 4.0. Le relief vient des photos sous 14 lampes, par la même stéréophotométrie que nos objets.
- UBOFAB19 (Merzbach et al., https://cg.cs.uni-bonn.de/data/bonn-svbrdf-database), normales mesurées. Recherche seulement : ni ces cartes ni une tête apprise dessus ne se republient sans le dire.
- Les tuiles de tissu et de cuir de notre simulateur (`labo.sim2.reliefs`), à nous.
Les tissus de contrôle des deux bases (listes de leurs auteurs) ne servent jamais à apprendre : ils choisissent le lot et mesurent le silence.
"""

import argparse
import hashlib
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

MM = 0.25                   # mm entre deux points d'une fenêtre
TAILLES = (24, 14)          # points de côté : 6 mm, puis 3,5 mm pour les pièces étroites
CARTE = 200                 # points de côté gardés d'un tissu : 50 mm au plus
OPTIQUE = 0.16              # flou d'une photo de MARTINE sur l'objet, écart-type en mm (diffraction à f/20)
PAQUET, PAR_PAS = 8, 40     # fenêtres réunies à l'apprentissage, comme dans une pièce, et tissus par pas
TUILES = ("toile serge denim chevron_tisse deux_couleurs natte ripstop cordura nid_abeille sangle gros_grain galon_tresse jersey maille_envers cote_1x1 cote_2x2 torsade mesh_trous mesh_losange knit_jacquard maille_chaine resille "
          "matelasse broderie treillis corde vannerie velours velours_cotele feutre polaire eponge bouillonne satin_tisse daim nubuck cuir_lisse cuir_grain_fin simili").split()
PURE, FACE = 0.8, 0.5       # part de la fenêtre dans sa pièce, cosinus de l'inclinaison
PIXEL, LISSE, RELIEF = 0.7, (0.016, 0.03), (1.5, 3.0)  # silence : mm par pixel au plus, puis par taille la pente fine et l'énergie du relief sur celle du bruit au moins (`juger --silence`, 2026-12-29)
SURES = 30                  # fenêtres lisibles à partir desquelles l'avis pèse tout son poids
BORNES = (-4.0, 0.0)        # une trame différente sépare, une trame semblable ne prouve rien : fourrure et tissu ras y passent pour les mêmes


# ------------------------------------------------------------------------------------------------ le relief des tissus


def ramener(t, mm):
    """Une carte de pentes [h, w, 2], première ligne en haut et seconde pente vers le haut, ramenée à un point tous les `MM` : [2, h, w], lignes vers le haut."""
    import cv2

    t = np.nan_to_num(t).astype(np.float32)
    if mm != MM:
        t = cv2.resize(cv2.GaussianBlur(t, (0, 0), OPTIQUE / mm), None, fx=mm / MM, fy=mm / MM, interpolation=cv2.INTER_AREA)
    t = t - cv2.GaussianBlur(t, (0, 0), 14)  # la forme lente de l'échantillon n'est pas sa trame
    h, w = t.shape[:2]
    c = min(h, w, CARTE)
    t = t[(h - c) // 2:(h - c) // 2 + c, (w - c) // 2:(w - c) // 2 + c][::-1]
    return np.clip(t, -1.5, 1.5).transpose(2, 0, 1).astype(np.float16)


def relief_robocloth(chemin):
    """Pentes d'un tissu à plat, d'après ses photos prises presque de face, une lampe à la fois."""
    import cv2

    from affinite_contexte.descripteurs import stereophotometrie
    from labo.robocloth import LINEAIRE
    from labo.robocloth import MM as FIN

    with np.load(chemin) as z:
        lampes, face, sure = z["lampes"], z["cameras"][:, 2], z["correlations"]
        pris = np.flatnonzero((face > 0.76) & (sure > 0.3))
        pris = pris if len(pris) >= 6 else np.argsort(-face)[:8]
        Y = [cv2.imdecode(z[f"i{j + 1}"], cv2.IMREAD_COLOR) for j in pris]
    k = FIN / MM  # le flou se pose sur les photos, comme celui d'un appareil : les pentes n'en reçoivent pas un second
    Y = np.stack([cv2.resize(cv2.GaussianBlur(LINEAIRE[y].mean(-1), (0, 0), OPTIQUE / FIN), None, fx=k, fy=k, interpolation=cv2.INTER_AREA) for y in Y], -1)
    y = torch.from_numpy(Y.reshape(-1, len(pris)))
    l = F.normalize(torch.from_numpy(lampes[pris]).float(), dim=1).expand(len(y), -1, -1)
    b = stereophotometrie(y, l, y > 0.12 * (y / l[..., 2].clamp_min(0.2)).median(1, keepdim=True).values * l[..., 2], torch.tensor([[0.0, 0.0, 1.0]]).expand(len(y), 3))[0]
    n = F.normalize(b, dim=1)
    return ramener((n[:, :2] / n[:, 2:].clamp_min(0.25)).reshape(*Y.shape[:2], 2).numpy(), MM)


def relief_axf(chemin):
    """Pentes d'un tissu d'UBOFAB19, d'après ses normales mesurées."""
    with np.load(chemin) as z:
        n, mm = z["n"].astype(np.float32), float(z["pas"])
    return ramener(n[..., :2] / np.maximum(n[..., 2:], 0.25), mm)


def relief_tuile(chemin, cote):
    """Pentes d'une tuile du simulateur de `cote` mm, répétée jusqu'à couvrir une carte."""
    p = -np.load(chemin, mmap_mode="r")[..., :2].astype(np.float32)  # la hauteur monte, la normale penche de l'autre côté
    k = math.ceil(1.1 * CARTE * MM / cote)
    return ramener(np.tile(p[::-1], (k, k, 1)) if k > 1 else p[::-1], cote / len(p))


def _un_tissu(tache):
    nom, genre, args = tache
    torch.set_num_threads(1)
    try:
        return nom, {"robocloth": relief_robocloth, "axf": relief_axf, "tuile": relief_tuile}[genre](*args)
    except Exception as e:  # un tissu de moins ne bloque pas les autres
        print(nom, type(e).__name__, str(e)[:120], flush=True)
        return nom, None


def jumeaux(noms, a):
    """Couples de tissus trop proches pour être dits différents, à la couleur près : {(nom, nom)}."""
    from labo.robocloth import proches

    table = json.loads((a.axf / "fiches.json").read_text(encoding="utf-8"))
    P = {tuple(sorted((x, y))) for x in noms if x in table for y in table[x].get("proches", ()) if y in noms}
    rc = [x for x in noms if x.startswith("rc")]
    if len(rc) > 1:
        S = [np.load((a.controle if (a.controle / f"{x[2:]}.npz").exists() else a.robocloth) / f"{x[2:]}.npz")["signature"] for x in rc]
        P |= {tuple(sorted((rc[i], rc[j]))) for i, j in zip(*np.nonzero(np.triu(proches(S)[0])))}
    return P


def tissus(a):
    """`<sortie>/<lot>.npz` pour les lots « vrais », « controle » et « tuiles » (`--lots`) : cartes [2, h, w] par tissu, et `<sortie>/jumeaux.json`."""
    table = json.loads((a.axf / "fiches.json").read_text(encoding="utf-8"))
    cotes = json.loads((a.banque / "fiches.json").read_text(encoding="utf-8"))
    ids = lambda d: sorted((f for f in d.glob("*.npz") if f.stem.isdigit()), key=lambda f: int(f.stem))
    axf = {x: a.axf / f"{x}.npz" for x in sorted(table) if x.startswith("axf") and (a.axf / f"{x}.npz").exists()}
    L = {"vrais": [(f"rc{f.stem}", "robocloth", (f,)) for f in ids(a.robocloth)] + [(x, "axf", (f,)) for x, f in axf.items() if not table[x]["controle"]],
         "controle": [(f"rc{f.stem}", "robocloth", (f,)) for f in ids(a.controle)] + [(x, "axf", (f,)) for x, f in axf.items() if table[x]["controle"]],
         "tuiles": [(f"{n}-{g}", "tuile", (a.banque / f"relief-{n}-{g}.npy", cotes[f"relief-{n}-{g}"]["cote"])) for n in TUILES for g in range(16) if f"relief-{n}-{g}" in cotes]}
    a.sortie.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(a.fils) as ex:
        for lot, taches in ((x, L[x]) for x in a.lots):
            C = {nom: t for nom, t in ex.map(_un_tissu, taches, chunksize=4) if t is not None and min(t.shape[1:]) >= 2 * TAILLES[0]}
            np.savez(a.sortie / f"{lot}.npz", **C)
            print(lot, len(C), "tissus sur", len(taches), "pente médiane", round(float(np.median([np.sqrt((t.astype(np.float32) ** 2).mean()) for t in C.values()])), 3), flush=True)
    noms = {x[0] for lot in ("vrais", "controle") for x in L[lot]}
    (a.sortie / "jumeaux.json").write_text(json.dumps(sorted(jumeaux(noms, a))), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ la description d'une fenêtre


def nettoyer(t):
    """Pentes [m, 2, n, n] sans leur plan moyen (la courbure de la pièce), bornées, adoucies au bord."""
    n = t.shape[-1]
    x = torch.linspace(-1, 1, n, device=t.device)
    v, u = torch.meshgrid(x, x, indexing="ij")
    A = torch.stack([torch.ones(n * n, device=t.device), u.flatten(), v.flatten()], 1)
    y = t.flatten(2)
    y = y - torch.einsum("mcg,ag,ka->mck", y, torch.linalg.pinv(A), A)
    w = torch.hann_window(n + 2, periodic=False, device=t.device)[1:-1]
    return y.view_as(t).clamp(-1.5, 1.5) * (w[:, None] * w).sqrt()


def mesurer(t):
    """(pente fine, énergie du relief sur celle du bruit) de fenêtres nettoyées, au-delà de 0,35 cycle par mm. Un vrai relief dérive d'une hauteur : ses pentes n'ont pas de rotationnel. Du bruit en a autant que de divergence."""
    n = t.shape[-1]
    f = torch.fft.fftfreq(n, MM, device=t.device)
    v, u = torch.meshgrid(f, f, indexing="ij")
    k = (u**2 + v**2).sqrt()
    fin, k2, Z = k > 0.35, k.clamp_min(1e-6) ** 2, torch.fft.fft2(t)
    haut = lambda x: (x.abs() ** 2 / k2 * fin).sum((1, 2)) / n**4
    droit, tourne = haut(u * Z[:, 0] + v * Z[:, 1]), haut(u * Z[:, 1] - v * Z[:, 0])
    return ((droit + tourne) / 2).sqrt(), droit / tourne.clamp_min(1e-12)


class Trame(nn.Module):
    """Description d'une fenêtre de relief : sa force d'un côté, son motif ramené à la même force de l'autre. Moyenne et maximum sur la fenêtre, donc la place du motif ne compte pas."""

    def __init__(self, c=48, d=24):
        super().__init__()
        bloc = lambda i, o, pas=1: nn.Sequential(nn.Conv2d(i, o, 3, pas, 1), nn.GroupNorm(4, o), nn.GELU())
        self.corps = nn.Sequential(bloc(4, c), bloc(c, c), bloc(c, 2 * c, 2), bloc(2 * c, 2 * c), bloc(2 * c, 3 * c, 2), bloc(3 * c, 3 * c))
        self.tete = nn.Sequential(nn.Linear(6 * c, 128), nn.GELU(), nn.Linear(128, d))
        self.biais = nn.Parameter(torch.full((len(TAILLES),), 2.0))

    def forward(self, t):
        force = t.square().mean((1, 2, 3), keepdim=True).add(1e-5).sqrt()
        x = self.corps(torch.cat([t / 0.2, t / force], 1).clamp(-6, 6))
        return self.tete(torch.cat([x.mean((2, 3)), x.amax((2, 3))], 1))


def cotes(z, biais):
    return biais - torch.cdist(z, z).square()


# ------------------------------------------------------------------------------------------------ apprendre sur des tissus à plat


def etoffes(noms, series):
    """Numéro d'étoffe de chaque tissu : les coloris d'une même étoffe portent le même (E165). Et les couples dont on ne sait pas : les deux annotateurs ne s'accordent pas."""
    serie = {t: i for i, q in enumerate(series["series"]) for t in q}
    rang, douteux = {}, {tuple(x) for x in series["douteux"]}
    e = torch.tensor([rang.setdefault(serie.get(n, n), len(rang)) for n in noms])
    D = torch.zeros(len(noms), len(noms), dtype=torch.bool)
    ou = {x: i for i, x in enumerate(noms)}
    for x, y in douteux:
        if x in ou and y in ou:
            D[ou[x], ou[y]] = D[ou[y], ou[x]] = True
    return e, D


def charger(dossier, lots, dev, series=None):
    """Les cartes des lots en un seul tableau [T, 2, CARTE, CARTE], leur côté, et les couples de jumeaux. `series` : remplace les jumeaux, trouvés par une signature, par des séries de coloris triées à l'oeil."""
    noms, C = [], []
    for lot in lots:
        with np.load(Path(dossier) / f"{lot}.npz") as z:
            for x in z.files:
                noms.append(x), C.append(F.pad(torch.from_numpy(z[x]), (0, CARTE - z[x].shape[2], 0, CARTE - z[x].shape[1])))
    ou = {x: i for i, x in enumerate(noms)}
    J = torch.zeros(len(noms), len(noms), dtype=torch.bool)
    for x, y in json.loads((Path(dossier) / "jumeaux.json").read_text(encoding="utf-8")):
        if x in ou and y in ou:
            J[ou[x], ou[y]] = J[ou[y], ou[x]] = True
    if series is not None:
        etoffe, J = etoffes(noms, series)
    cote = torch.tensor([int((c[0].abs().sum(0) > 0).nonzero().max()) + 1 for c in C])
    return torch.stack(C).to(dev), cote.to(dev), J.to(dev), (torch.arange(len(noms)) if series is None else etoffe).to(dev)


def grossir(t, pixels):
    """Ce qu'une photo aux pixels de `pixels` mm (deux côtés) laisse d'une fenêtre : moyenne dans chaque pixel, puis lecture entre pixels."""
    n = t.shape[-1]
    k = [max(3, min(n, round(n * MM / p))) for p in pixels]
    return t if k == [n, n] else F.interpolate(F.interpolate(t, k, mode="area"), (n, n), mode="bilinear", align_corners=False)


def tirer(C, cote, i, n, pixels=None, bruit=None):
    """Fenêtres [m, 2, n, n] des tissus `i` [m], par paquets de `PAQUET` qui partagent échelle, rotation, force, flou et bruit. `pixels`, `bruit` : imposés pour mesurer, au hasard pour apprendre."""
    m, dev = len(i), C.device
    un = lambda f: f(m // PAQUET, device=dev).repeat_interleave(PAQUET)
    angle, ech = 2 * math.pi * un(torch.rand), torch.exp(0.1 * un(torch.randn))
    R = torch.stack([torch.stack([angle.cos(), -angle.sin()], -1), torch.stack([angle.sin(), angle.cos()], -1)], 1)
    x = torch.arange(n, device=dev) - (n - 1) / 2
    v, u = torch.meshgrid(x, x, indexing="ij")
    r = 0.72 * n * 1.1
    centre = r + torch.rand(m, 2, device=dev) * (cote[i, None] - 2 * r).clamp_min(0)
    p = torch.einsum("mij,gj->mgi", R * ech[:, None, None], torch.stack([u, v], -1).view(-1, 2)) + centre[:, None]
    t = F.grid_sample(C[i].float(), ((2 * p + 1) / C.shape[-1] - 1)[:, None], mode="bilinear", align_corners=False)[:, :, 0]
    t = torch.einsum("mji,mjg->mig", R, t).view(m, 2, n, n)  # les pentes sont un vecteur : elles tournent avec la fenêtre
    if pixels is None:  # quatre flous par lot, chacun plus fort dans une direction : une surface vue de biais
        t = torch.cat([grossir(x, (MM * 2 ** float(a), MM * 2 ** float(b))) for x, (a, b) in zip(t.split(math.ceil(m / PAQUET / 4) * PAQUET), torch.rand(4, 2))])
    else:
        t = grossir(t, (pixels, pixels))
    force = torch.exp(0.35 * un(torch.randn))
    bruit = torch.exp(-3.4 + 0.8 * un(torch.randn)) if bruit is None else torch.full((m,), float(bruit), device=dev)
    return nettoyer(t * force[:, None, None, None] + torch.randn_like(t) * bruit[:, None, None, None])


def couples(z, i, J, etoffe):
    """Moyenne de chaque paquet, couples de la même étoffe et couples de deux étoffes vraiment différentes."""
    z, i = z.view(-1, PAQUET, z.shape[-1]).mean(1), i[::PAQUET]
    haut = torch.triu(torch.ones(len(i), len(i), dtype=torch.bool, device=i.device), 1)
    e = etoffe[i]
    return z, haut & (e[:, None] == e), haut & (e[:, None] != e) & ~J[i][:, i]


def apprendre(a):
    torch.manual_seed(a.graine)
    C, cote, J, etoffe = charger(a.tissus, a.lot.split("+"), a.dev, getattr(a, "series", None))
    m, t0 = Trame().to(a.dev), time.time()
    taille = torch.bincount(etoffe)[etoffe].float()
    o = torch.optim.AdamW(m.parameters(), 2e-3, weight_decay=1e-3)
    s = torch.optim.lr_scheduler.LambdaLR(o, lambda k: min(1, (k + 1) / 100) * (0.5 + 0.5 * math.cos(math.pi * k / a.pas)))
    for k in range(a.pas):
        j = int(torch.randint(len(TAILLES), ()))
        if getattr(a, "series", None) is None:
            i = torch.randperm(len(C), device=a.dev)[:PAR_PAS]
        else:  # chaque étoffe pèse pareil, et un tiers du lot est fait de seconds coloris d'étoffes déjà tirées
            i = torch.multinomial(1 / taille, PAR_PAS * 2 // 3)
            i = torch.cat([i, torch.multinomial(torch.isin(etoffe, etoffe[i]).float() * (taille > 1) + 1e-9, PAR_PAS - len(i))])
        i = i.repeat_interleave(3 * PAQUET)
        z, meme, autre = couples(m(tirer(C, cote, i, TAILLES[j])), i, J, etoffe)
        S = cotes(z, m.biais[j]).clamp(-12, 12)
        p, q = S[meme], F.softplus(S[autre])
        perte = F.softplus(-p).mean() + 0.5 * q.mean() + 0.5 * q.topk(max(8, len(q) // 20)).values.mean()  # les couples les plus trompeurs comptent double
        o.zero_grad(), perte.backward()
        nn.utils.clip_grad_norm_(m.parameters(), 1.0)
        o.step(), s.step()
        if (k + 1) % 500 == 0:
            print(k + 1, f"{time.time() - t0:.0f} s perte {float(perte):.3f}", flush=True)
    a.sortie.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"poids": {k: x.cpu() for k, x in m.state_dict().items()}, "lot": a.lot, "graine": a.graine, "pas": a.pas, "tissus": len(C)}, a.sortie)


def lire_tete(chemin, dev="cpu"):
    m = Trame()
    m.load_state_dict(torch.load(chemin, weights_only=False, map_location="cpu")["poids"])
    return m.eval().to(dev)


@torch.no_grad()
def epreuve(T, C, cote, J, j, tours, etoffe=None, **etat):
    """Couples de paquets de tissus à plat, à la taille `j` : (même tissu ou non, cote moyenne des têtes `T`, pente fine et relief sur bruit du plus fort des deux)."""
    L = []
    for g in range(tours):
        torch.manual_seed(1000 + g)
        i = torch.randperm(len(C), device=C.device)[:60].repeat_interleave(4 * PAQUET)
        t = tirer(C, cote, i, TAILLES[j], **etat)
        S = 0
        for m in T:
            z, meme, autre = couples(m(t), i, J, torch.arange(len(C), device=C.device) if etoffe is None else etoffe)
            S = S + cotes(z, m.biais[j]) / len(T)
        fin, relief = (x.view(-1, PAQUET).median(1).values for x in mesurer(t))
        fort = lambda x: torch.maximum(x[:, None], x)
        L += [torch.stack([meme[k].float(), S[k], fort(fin)[k], fort(relief)[k]]) for k in (meme, autre)]
    return torch.cat(L, 1).cpu()


def erreurs(E):
    """(perte où « même » et « autre » pèsent autant, aire, part réunie à tort, part coupée à tort)."""
    p, q = E[1, E[0] > 0], E[1, E[0] == 0]
    rang = torch.cat([p, q]).argsort().argsort().double()
    aire = (rang[:len(p)].sum() - len(p) * (len(p) - 1) / 2) / max(len(p) * len(q), 1)
    return [float(x) for x in ((F.softplus(-p).mean() + F.softplus(q).mean()) / 2, aire, (q > 0).float().mean(), (p < 0).float().mean())]


def juger(a):
    """Les têtes sur les tissus de contrôle, une par une puis réunies par lot."""
    C, cote, J, etoffe = charger(a.tissus, a.lot.split("+"), a.dev, getattr(a, "series", None))
    if a.neuves:
        serie = {t: i for i, q in enumerate(a.series["series"]) for t in q}
        with np.load(Path(a.tissus) / "vrais.npz") as z:
            apprises = {serie.get(x, x) for x in z.files}
        noms = [x for lot in a.lot.split("+") for x in np.load(Path(a.tissus) / f"{lot}.npz").files]
        g = torch.tensor([i for i, x in enumerate(noms) if serie.get(x, x) not in apprises], device=C.device)
        C, cote, J, etoffe = C[g], cote[g], J[g][:, g], etoffe[g]
    print(len(torch.unique(etoffe)), "étoffes,", len(C), "tissus de contrôle,", int(J.sum()) // 2, "couples de jumeaux écartés. perte, aire, réunis à tort, coupés à tort")
    T = {f.stem: lire_tete(f, a.dev) for f in a.tetes}
    lots = {}
    for nom, m in T.items():
        lots.setdefault(nom.rpartition("_")[0], []).append(m)
    for nom, tetes in [*((n, [m]) for n, m in T.items()), *((f"{n}, réunies", L) for n, L in lots.items() if len(L) > 1)]:
        print(f"{nom:24s}" + "   ".join(f"{n * MM:g} mm : " + " ".join(f"{x:.3f}" for x in erreurs(epreuve(tetes, C, cote, J, j, 12, etoffe))) for j, n in enumerate(TAILLES)), flush=True)
    if a.silence:
        silence(list(T.values()), C, cote, J)


def silence(T, C, cote, J):
    """Où l'avis doit se taire : part des couples de tissus différents que les têtes réunissent à tort, selon la pente fine puis le relief sur bruit du plus fort des deux, et selon la taille du pixel une fois ces seuils tenus.

    Le plus fort, car un tissu plat se distingue bien d'une grosse maille. Deux tissus plats se ressemblent toujours."""
    pentes, reliefs = (0, 0.008, 0.012, 0.016, 0.02, 0.025, 0.03, 0.04, 0.06, 9), (0, 1.25, 1.5, 2, 3, 5, 1e9)
    dire = lambda E: f"{float((E[1, E[0] == 0] > 0).float().mean()):.2f}" if int((E[0] == 0).sum()) >= 60 else "-"
    par = lambda E, k, bornes: ", ".join(f"{x:g} : {dire(E[:, (E[k] >= x) & (E[k] < y)])}" for x, y in zip(bornes, bornes[1:]))
    for j, n in enumerate(TAILLES):
        print(f"\n{n * MM:g} mm, réunis à tort")
        for b in (0.01, 0.02, 0.04):
            E = epreuve(T, C, cote, J, j, 14, pixels=0.3, bruit=b)
            print(f"  bruit {b:g}, par pente fine d'au moins   {par(E, 2, pentes)}\n             par relief sur bruit d'au moins {par(E, 3, reliefs)}")
        lus = lambda E: E[:, (E[2] >= LISSE[j]) & (E[3] >= RELIEF[j])]
        print(f"  pente fine d'au moins {LISSE[j]:g} et relief sur bruit d'au moins {RELIEF[j]:g}, par mm par pixel : " + ", ".join(f"{p:g} : {dire(lus(epreuve(T, C, cote, J, j, 14, pixels=p, bruit=0.02)))}" for p in (0.25, 0.35, 0.5, 0.6, 0.7, 0.85, 1, 1.5)), flush=True)


# ------------------------------------------------------------------------------------------------ des fenêtres sur un objet


def axe_des_lignes(P, x, y):
    """Direction, dans l'espace, des lignes de la photo : la caméra se retrouve d'après des points et leurs pixels (transformation linéaire directe). Les pentes des rasters suivent cet axe."""
    i = np.random.default_rng(0).choice(len(P), min(3000, len(P)), False)
    P, x, y = P[i].astype(float), x[i].astype(float), y[i].astype(float)
    ech = x.std() + y.std()
    X, u, v = np.c_[(P - P.mean(0)) / P.std(), np.ones(len(P))], (x - x.mean()) / ech, (y - y.mean()) / ech
    A = np.r_[np.c_[X, 0 * X, -u[:, None] * X], np.c_[0 * X, X, -v[:, None] * X]]
    M = np.linalg.svd(A, full_matrices=False)[2][-1].reshape(3, 4)
    a, _, z = M[:, :3] * np.sign((X @ M[2]).mean())
    z = z / np.linalg.norm(z)
    a = a - (a @ z) * z
    return torch.as_tensor(a / np.linalg.norm(a), dtype=torch.float32)


def cadre(d):
    """D'un raster : numéro de cellule par case [h, w] (-1 dehors ou hors du maillage), carte des pentes et de sa présence [3, H, W], axe des lignes."""
    dedans, px = (torch.as_tensor(np.asarray(d[k])).bool() for k in ("masque", "masque_px"))
    P, sur = d["P"].float(), d["N"].float().norm(dim=1) > 0.5
    G = torch.full(dedans.shape, -1)
    G[dedans] = torch.where(sur, torch.arange(len(P)), -1)
    T = torch.zeros(3, *px.shape)
    T[:2, px], T[2, px] = d["relief"].float()[:2], 1.0
    if "axes" in d:
        return G, T, torch.as_tensor(np.asarray(d["axes"]), dtype=torch.float32)[:, 0]
    y, x = (v[sur].numpy() for v in dedans.nonzero(as_tuple=True))
    return G, T, axe_des_lignes(P[sur].numpy(), x, y)


def fenetres(d, piece, n, saut=4, bloc=2000):
    """Fenêtres d'une vue, redressées dans le plan tangent : ([m, 2, n, n] pentes, pièce, poids, mm par pixel). `piece` : numéro de chaque cellule du raster `d`, -1 pour rien."""
    G, T, axe = cadre(d)
    q, k, P, N = int(d["q"]), 3, d["P"].float(), d["N"].float()
    piece = torch.as_tensor(np.asarray(piece)).long()
    L = torch.where(G >= 0, piece[G.clamp_min(0)], -1)
    ici = torch.zeros_like(L, dtype=torch.bool)
    ici[k:-k:saut, k:-k:saut] = True
    y, x = (ici & (L >= 0)).nonzero(as_tuple=True)
    V = torch.stack([G[y, x + k], G[y, x - k], G[y + k, x], G[y - k, x]])
    i = G[y, x]
    garde = (V >= 0).all(0) & (d["x"][110].float()[i] > FACE)  # 110 : cosinus de l'inclinaison
    y, x, i, V = y[garde], x[garde], i[garde], V[:, garde]
    normale = F.normalize(N[i] + N[V].sum(0) / 2, dim=1)
    e1 = F.normalize(axe - (normale @ axe)[:, None] * normale, dim=1)
    E = torch.stack([e1, torch.linalg.cross(normale, e1)], 1)
    A = E @ torch.stack([P[V[0]] - P[V[1]], P[V[2]] - P[V[3]]], -1) / (2 * k * q)  # mm dans le plan tangent par pixel
    mm = torch.linalg.matrix_norm(A, 2) if len(A) else torch.zeros(0)
    garde = (torch.linalg.det(A).abs() > 1e-4) & torch.isfinite(mm)
    y, x, i, A, mm = y[garde], x[garde], i[garde], A[garde], mm[garde]
    s = (torch.arange(n) - (n - 1) / 2) * MM
    v, u = torch.meshgrid(s, s, indexing="ij")
    grille, (h, w), (H, W) = torch.stack([u, v], -1).view(-1, 2), L.shape, T.shape[1:]
    for a in range(0, len(y), bloc):
        b = slice(a, a + bloc)
        p = torch.einsum("mij,gj->mgi", torch.linalg.inv(A[b]), grille) + torch.stack([x[b], y[b]], -1)[:, None] * q + (q - 1) / 2
        t = F.grid_sample(T[None], ((2 * p + 1) / p.new_tensor([W, H]) - 1)[None], mode="bilinear", align_corners=False)[0]
        plein = t[2] > 0.5
        t = torch.where(plein, t[:2] / t[2].clamp_min(0.5), torch.nan)
        t = torch.where(plein, t, t.nanmean(-1, keepdim=True)).nan_to_num(0)
        c = (p / q).round().long()
        pure = ((L[c[..., 1].clamp(0, h - 1), c[..., 0].clamp(0, w - 1)] == piece[i[b], None]) & plein).float().mean(1)
        bon = pure > PURE
        yield t.transpose(0, 1).reshape(-1, 2, n, n)[bon], piece[i[b]][bon], (pure**3 * d["x"][110].float()[i[b]])[bon], mm[b][bon]


def lisible(t, mm):
    """Les fenêtres nettoyées où une trame peut se lire : pixel assez fin, assez de relief, plus de relief que de bruit."""
    j = TAILLES.index(t.shape[-1])
    fin, relief = mesurer(t)
    return (mm <= PIXEL) & (fin >= LISSE[j]) & (relief >= RELIEF[j])


# ------------------------------------------------------------------------------------------------ décrire les pièces d'un objet


def empreinte(l):
    """Dit si deux découpages en pièces sont les mêmes, numéros compris."""
    return hashlib.sha256(np.asarray(l, np.int32).tobytes()).hexdigest()[:16]


@torch.no_grad()
def decrire_un(objet, a):
    """Description moyenne de chaque pièce [K, tailles, têtes, D], et ses fenêtres lisibles et pures [K, tailles]."""
    from labo.sim2.stockage import lire_lecture

    torch.set_num_threads(1), limiter(a)
    T, dossier = [lire_tete(f, a.dev) for f in a.tetes], a.pieces / objet / "3d"
    with np.load(dossier / f"{objet}_surface.npz") as z:
        l = z["matiere"].astype(np.int64)
    K, h = int(l.max()) + 1, torch.Generator().manual_seed(0)
    D = T[0].tete[-1].out_features
    Z, poids, lues, pures = torch.zeros(K, len(TAILLES), len(T), D), torch.zeros(K, len(TAILLES)), torch.zeros(K, len(TAILLES)), torch.zeros(K, len(TAILLES))
    for f in sorted(dossier.glob(f"{objet}_*_v8.npz")):
        d = lire_lecture(a.rasters / f"{f.stem}__0.pt")
        with np.load(f) as z:
            piece = z["e"].astype(np.int64)[np.argsort(z["cellules"])]  # un raster range ses cellules dans l'ordre de l'image
        for j, n in enumerate(TAILLES):
            for t, k, w, mm in fenetres(d, piece, n):
                if not len(t):
                    continue
                t = nettoyer(t.to(a.dev))
                vu = lisible(t, mm.to(a.dev))
                pures[:, j].index_add_(0, k, torch.ones(len(k)))
                if a.melange:  # témoin : la même force de relief, sans motif
                    t = t.flatten(2)[..., torch.randperm(n * n, generator=h).to(a.dev)].view_as(t)
                t, k, w = t[vu], k[vu.cpu()], w[vu.cpu()]
                if len(t):
                    z = torch.stack([m(t) for m in T], 1).cpu()
                    Z[:, j].index_add_(0, k, z * w[:, None, None]), poids[:, j].index_add_(0, k, w), lues[:, j].index_add_(0, k, torch.ones(len(k)))
    a.sortie.mkdir(parents=True, exist_ok=True)
    biais = torch.stack([m.biais for m in T], 1).cpu().numpy()
    np.savez(a.sortie / f"{objet}.npz", z=(Z / poids.clamp_min(1e-6)[..., None, None]).numpy(), lues=lues.numpy(), pures=pures.numpy(), biais=biais, pieces=empreinte(l))
    return objet, K, lues.numpy(), pures.numpy()


def cote_des_pieces(fichier, tetes=None):
    """Cote de trame entre pièces et sa sûreté entre 0 et 1, [K, K] toutes deux, et l'empreinte du découpage. Les têtes se moyennent. `tetes` : numéros des têtes à lire.

    La grande fenêtre parle d'abord, la petite n'a que ce qu'elle laisse : sur les tissus de contrôle, leur moyenne fait moins bien que la grande seule (perte de 0,391 contre 0,364)."""
    with np.load(fichier) as z:
        if "cote" in z:  # `labo.lecteur` écrit déjà la cote et sa sûreté
            return z["cote"], z["sure"], str(z["pieces"])
        Z, biais, lues, pures, nom = z["z"], z["biais"], z["lues"], z["pures"], str(z["pieces"])
    tetes = range(Z.shape[2]) if tetes is None else tetes
    sure = np.minimum(1, lues / SURES) * lues / np.maximum(pures, 1)
    S, total = np.zeros((2, len(Z), len(Z)))
    for j in range(Z.shape[1]):
        part = (1 - total) * np.sqrt(sure[:, None, j] * sure[None, :, j])
        S += part * np.mean([biais[j, m] - ((Z[:, None, j, m] - Z[None, :, j, m]) ** 2).sum(-1) for m in tetes], 0)
        total += part
    return S / np.maximum(total, 1e-9), total, nom


def decrire(a):
    objets = a.objets or sorted(p.name for p in a.pieces.iterdir() if (p / "3d" / f"{p.name}_surface.npz").exists())
    assert "straw_hat" not in objets, "straw_hat ne se lit pas ici"
    with ProcessPoolExecutor(a.fils, mp_context=torch.multiprocessing.get_context("spawn")) as ex:
        for o, K, lues, pures in ex.map(partial(decrire_un, a=a), objets):
            print(f"{o:14s} {K:4d} pièces, avec avis : " + ", ".join(f"{int((lues[:, j] >= SURES).sum())} à {n * MM:g} mm" for j, n in enumerate(TAILLES)) + f", fenêtres lisibles {lues.sum() / max(pures.sum(), 1):.0%}", flush=True)


def limiter(a):
    """La part de la mémoire de la carte à ne pas dépasser, dans chaque processus."""
    if getattr(a, "carte", 0):
        torch.cuda.set_per_process_memory_fraction(a.carte)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s, maison = p.add_subparsers(dest="commande", required=True), Path.home()
    q = s.add_parser("tissus")
    q.add_argument("sortie", type=Path)
    q.add_argument("--robocloth", type=Path, default=maison / "donnees/robocloth")
    q.add_argument("--controle", type=Path, default=maison / "donnees/robocloth_controle/controle")
    q.add_argument("--axf", type=Path, default=maison / "s/btf")
    q.add_argument("--banque", type=Path, default=maison / "s/banque")
    q.add_argument("--lots", type=lambda x: x.split(","), default=["vrais", "controle", "tuiles"])
    q = s.add_parser("apprendre")
    q.add_argument("sortie", type=Path)
    q.add_argument("--tissus", type=Path, required=True)
    q.add_argument("--lot", default="vrais", help="« vrais », « tuiles » ou « vrais+tuiles ». Les vrais seuls l'emportent de peu sur les tissus de contrôle (perte de 0,410, contre 0,413 et 0,463 pour les tuiles)")
    q.add_argument("--graine", type=int, default=1)
    q.add_argument("--pas", type=int, default=2000, help="6 000 pas servent mieux les tissus de contrôle (perte de 0,338 au lieu de 0,366 à 6 mm), mais ces têtes abîment un peu `minotaur` (E152)")
    q.add_argument("--series", type=lambda f: json.loads(Path(f).read_text(encoding="utf-8")), help="séries de coloris (`resultats/series_coloris.json`) : deux coloris d'une étoffe sont la même matière (E165)")
    q = s.add_parser("juger")
    q.add_argument("tissus", type=Path)
    q.add_argument("tetes", type=Path, nargs="+")
    q.add_argument("--silence", action="store_true")
    q.add_argument("--lot", default="controle")
    q.add_argument("--series", type=lambda f: json.loads(Path(f).read_text(encoding="utf-8")))
    q.add_argument("--neuves", action="store_true", help="seulement les étoffes dont aucun coloris n'a servi à apprendre")
    q = s.add_parser("decrire")
    q.add_argument("pieces", type=Path, help="le dossier écrit par `labo.pieces3d decouper`")
    q.add_argument("sortie", type=Path)
    q.add_argument("--rasters", type=Path, required=True)
    q.add_argument("--tetes", type=Path, nargs="+", required=True)
    q.add_argument("--objets", type=lambda x: x.split(","))
    q.add_argument("--melange", action="store_true", help="témoin : les points de chaque fenêtre changent de place au hasard")
    for q in s.choices.values():
        q.add_argument("--dev", default="cuda")
        q.add_argument("--fils", type=int, default=3)
        q.add_argument("--carte", type=float, default=0, help="part de la mémoire de la carte à ne pas dépasser")
    a = p.parse_args(argv)
    limiter(a)
    {"tissus": tissus, "apprendre": apprendre, "juger": juger, "decrire": decrire}[a.commande](a)


if __name__ == "__main__":
    principal()
