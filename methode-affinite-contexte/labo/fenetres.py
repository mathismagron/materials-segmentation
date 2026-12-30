"""E179 : des fenêtres de vraies photos au pixel, sous toutes leurs lampes, matière par matière. Le banc où se juge une mesure avant tout entraînement.

    python -m labo.fenetres extraire <sortie> --objets a,b [--poses 24] [--par 60] [--fils 6]
    python -m labo.fenetres pieces <sortie> --pieces <pièces de labo.pieces3d decouper> --objets a,b [--par 8] [--fils 4]

Un fichier par objet et par pose : `<sortie>/<objet>_p<pose>.npz`, chaque fenêtre de COTE x COTE pixels d'une seule matière.
- `I` [n, L, 3, C, C] : photo de chaque lampe, linéaire, noir retiré, divisée par l'éclairement calculé de la lampe (distance, axe), pas par l'inclinaison. Un mat idéal vaut albédo x cosinus.
- `ok` [n, L, C, C] : pixel éclairé, ni à l'ombre portée ni saturé. `pur` [n, C, C] : pixel de la matière de la fenêtre.
- `l` [n, L, 3], `v` [n, 3] : lampe et caméra vues du centre, dans le repère tangent (e1 suit les lignes de l'image, e2, normale). `J` [n, 2, 2] : mm du plan tangent par pixel, en x puis en y.
- `m` : matière, `noms` : leur nom, `P`, `N` : centre et normale en mm, `yx` : place dans la photo, `mm` : taille d'un pixel.

`pieces` fait la même chose sur les pièces d'une carte, sans vérité : `<sortie>/<objet>.npz`, une seule clarté par pixel (`I` [n, L, C, C]), la couleur moyenne (`clarte` [n, 3], log de l'albédo), la vue, et `m` : la pièce.
Toutes les mesures au pixel se lisent là, sans rouvrir les photos.

La vérité sert ici à choisir où regarder, jamais à calculer une mesure. `sneakers` : zone de réglage seule. Voir `labo.examen` pour juger une mesure.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import torch
from scipy import ndimage

COTE, SAUT, BORD = 24, 8, 2  # pixels d'une fenêtre, entre deux fenêtres possibles, retirés le long d'une limite de matière
PUR, FACE = 0.7, 0.5  # part de la fenêtre dans la matière, cosinus de l'inclinaison au centre


def verite(objet, pose, tier, forme, origine):
    from labo.reel.frontieres import verite_pixels

    h, w = forme
    v = verite_pixels(f"{objet}_{tier}_p{pose:02d}_v8")
    m = np.zeros((h, w), np.int64)
    p = v[origine[0]:origine[0] + h, origine[1]:origine[1] + w]
    m[: p.shape[0], : p.shape[1]] = p
    return np.where(m == 255, 0, m)


def noms_de(objet, tier, pose):
    """Le nom de chaque matière, par numéro, vide pour 0."""
    from labo.reel.avis import DEV2, MESURES

    if objet in (*DEV2, *MESURES):
        f = Path.home() / "donnees" / ("dev2-affinite" if objet in DEV2 else "bonn2012") / objet / "verite/materiaux.json"
        noms = {m.get("id", i): m["nom"] for i, m in enumerate(json.loads(f.read_text(encoding="utf-8"))["materiaux"], 1)}
    else:
        from donnees import notation

        jeu = json.loads((Path(__file__).parent / "reel/poses.json").read_text(encoding="utf-8"))["objets"][objet]["jeu"]
        noms = {i: m["nom"] for i, m in enumerate(notation.verite(jeu, objet, tier, pose)[0]["materiaux"], 1)}
    return [noms.get(i, "") for i in range(max(noms) + 1)]


@torch.no_grad()
def fenetres(lot, m, par, rng, pur=(PUR, PUR / 2), bord=BORD):
    """Fenêtres d'une vue. `m` : matière de chaque pixel de la grille [H, W], 0 pour rien. `pur` : part de la fenêtre dans sa matière, puis part acceptée pour une matière étroite qui en aurait moins de cinq."""
    from affinite_contexte.descripteurs import eclairement

    H, W, n, L = lot.H * lot.q, lot.W * lot.q, len(lot.px), len(lot.mu)
    y, x = (lot.px // W).numpy(), (lot.px % W).numpy()
    place = np.full((H, W), -1)
    place[y, x] = np.arange(n)
    touche = (lot.Ng.abs().sum(1) > 0).numpy()
    m = np.where(place >= 0, m, 0)
    m[y[~touche], x[~touche]] = 0
    coeur = np.zeros_like(m)
    for k in np.unique(m[m > 0]):
        coeur[ndimage.binary_erosion(m == k, iterations=bord)] = k
    c = COTE // 2
    yy, xx = np.mgrid[c:H - c:SAUT, c:W - c:SAUT]
    yy, xx = yy.ravel(), xx.ravel()
    bon = coeur[yy, xx] > 0
    yy, xx = yy[bon], xx[bon]
    i = place[yy, xx]
    vers = lot.C[0].numpy() - lot.P.numpy()[i]
    vers /= np.linalg.norm(vers, axis=1, keepdims=True)
    N = lot.Ng.numpy()[i]
    garde = (vers * N).sum(1) > FACE
    yy, xx, i, vers, N = yy[garde], xx[garde], i[garde], vers[garde], N[garde]
    part = np.array([(coeur[a - c:a + c, b - c:b + c] == coeur[a, b]).mean() for a, b in zip(yy, xx)])
    pris = []
    for k in np.unique(coeur[yy, xx]) if len(yy) else ():
        j = np.flatnonzero((coeur[yy, xx] == k) & (part >= pur[0]))
        if len(j) < 5:  # une matière étroite, un lacet, un liseré : moins de pixels purs, mais elle compte
            j = np.flatnonzero((coeur[yy, xx] == k) & (part >= pur[1]))
        pris += list(rng.permutation(j)[:par])
    if not pris:
        return None
    yy, xx, i, vers, N, m_ = yy[pris], xx[pris], i[pris], vers[pris], N[pris], coeur[yy[pris], xx[pris]]
    d = np.arange(-c, c)
    G = place[yy[:, None, None] + d[:, None], xx[:, None, None] + d[None]]  # [n, C, C] rang du pixel, -1 hors de l'objet
    g = torch.as_tensor(np.where(G >= 0, G, 0))
    plat = g.reshape(-1)
    _, e = eclairement(lot.P[plat], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
    I = (np.pi * lot.Y[plat] / e[..., None]).view(*g.shape, L, 3).permute(0, 3, 4, 1, 2).numpy()
    ok = (lot.ok[plat].view(*g.shape, L).permute(0, 3, 1, 2).numpy()) & (G >= 0)[:, None]
    l, _ = eclairement(lot.P[i], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
    axe = lot.axes[:, 0].numpy()
    e1 = axe - (N @ axe)[:, None] * N
    e1 /= np.linalg.norm(e1, axis=1, keepdims=True)
    R = np.stack([e1, np.cross(N, e1), N], 1)  # [n, 3, 3] : lignes e1, e2, normale
    P = lot.P.numpy()
    voisin = lambda dy, dx: np.where(place[yy + dy, xx + dx] >= 0, place[yy + dy, xx + dx], i)
    J = np.stack([np.einsum("nij,nj->ni", R[:, :2], P[voisin(0, 4)] - P[voisin(0, -4)]), np.einsum("nij,nj->ni", R[:, :2], P[voisin(4, 0)] - P[voisin(-4, 0)])], -1) / 8
    return {"I": np.nan_to_num(np.clip(I, -1, 60)).astype(np.float16), "ok": np.packbits(ok.reshape(len(yy), -1), axis=1), "pur": coeur[yy[:, None, None] + d[:, None], xx[:, None, None] + d[None]] == m_[:, None, None],
            "l": np.einsum("nij,nlj->nli", R, l.numpy()).astype(np.float32), "v": np.einsum("nij,nj->ni", R, vers).astype(np.float32), "J": J.astype(np.float32), "m": m_.astype(np.int16),
            "P": P[i].astype(np.float32), "N": N.astype(np.float32), "yx": np.stack([yy, xx], 1).astype(np.int32), "mm": np.float32(lot.pas)}


def une(tache):
    from affinite_contexte.descripteurs import depuis_cache
    from affinite_contexte.extraction import extraire
    from affinite_contexte.lecture import charger_scene
    from labo.envers import de_dos, scene_de
    from labo.reel.avis import MESURES
    from labo.reel.zones import cote
    from labo.visuel import permettre

    objet, tier, pose, par, sortie = tache
    but = sortie / f"{objet}_p{pose:02d}.npz"
    if but.exists():
        return but.name, "déjà fait"
    torch.set_num_threads(1), permettre(objet, False)
    scene = charger_scene("bonn2012", objet, "d8") if objet in MESURES else scene_de(objet)
    c = extraire(scene, pose, 1)
    lot = depuis_cache(c, None, "cpu")
    m = verite(objet, pose, tier, (lot.H * lot.q, lot.W * lot.q), [int(v) for v in c["origine"]])
    if objet == "sneakers":  # jamais la zone de contrôle, ni l'envers d'une paroi (E161) : l'intérieur vu par l'ouverture porte l'étiquette de la coque
        W = lot.W * lot.q
        hors = (cote(lot.P.numpy()) != -1) | de_dos(scene, pose, lot.P.numpy(), (lot.Ng.abs().sum(1) > 0).numpy())
        m[(lot.px // W).numpy()[hors], (lot.px % W).numpy()[hors]] = 0
    F = fenetres(lot, m, par, np.random.default_rng(pose))
    if F is None:
        return but.name, "rien"
    np.savez(but.with_suffix(".tmp.npz"), **F, noms=np.array(noms_de(objet, tier, pose)))
    but.with_suffix(".tmp.npz").replace(but)
    return but.name, {int(k): int((F["m"] == k).sum()) for k in np.unique(F["m"])}


_SCENE = {}


def scene(objet):
    """Une scène par processus : relire un maillage de 28 millions de faces à chaque vue coûterait plus que la mesure."""
    from affinite_contexte.lecture import charger_scene
    from labo.envers import scene_de
    from labo.reel.avis import MESURES

    if objet not in _SCENE:
        _SCENE.clear()
        _SCENE[objet] = charger_scene("bonn2012", objet, "d8") if objet in MESURES else scene_de(objet)
    return _SCENE[objet]


def sans_rebond(scene_, vues, points, normales, grille, h, w, *_, **k):
    """`affinite_contexte.extraction` calcule aussi la lumière renvoyée par l'objet, la moitié du temps. Rien ici ne la lit."""
    n = len(scene_.leds["I0"])
    return np.zeros(1, int), np.zeros(1), np.zeros((1, len(vues), n), np.float32), np.full((1, 1), -1, np.int32)


def fenetres_de_pieces(tache):
    """Les fenêtres des pièces d'une vue, en couleur, comme les rend `fenetres` (`m` : pièce + 1), et la pose."""
    from affinite_contexte import extraction
    from affinite_contexte.descripteurs import depuis_cache
    from labo.envers import de_dos

    objet, fichier, par = tache
    torch.set_num_threads(1)
    extraction._indirect = sans_rebond
    pose = int(fichier.stem.rsplit("_p", 1)[1][:2])
    with np.load(fichier) as z:
        e, cellules, (h, w, q), origine = z["e"].astype(np.int64), z["cellules"], (int(v) for v in z["forme"]), z["origine"]
    s = scene(objet)
    c = extraction.extraire(s, pose, 1)
    assert [int(v) for v in c["forme"]] == [h, w, q] and (np.asarray(c["origine"]) == origine).all(), f"{fichier.stem} : cadre différent"
    lot = depuis_cache(c, None, "cpu")
    m = np.zeros(h * w, np.int64)
    m[cellules] = e + 1  # 0 : rien
    m = m.reshape(h, w).repeat(q, 0).repeat(q, 1)
    dos = de_dos(s, pose, lot.P.numpy(), (lot.Ng.abs().sum(1) > 0).numpy())  # l'intérieur vu par une ouverture n'est pas la pièce qui l'entoure dans l'image (E161)
    m[(lot.px // (w * q)).numpy()[dos], (lot.px % (w * q)).numpy()[dos]] = 0
    return fenetres(lot, m, par, np.random.default_rng(pose), (0.6, 0.2), 1), pose  # une pièce est plus petite et plus tordue qu'une matière


def une_vue(tache):
    """Les fenêtres des pièces d'une vue, en clarté seule."""
    F, pose = fenetres_de_pieces(tache)
    if F is None:
        return None
    I = F["I"].astype(np.float32)
    ok = np.unpackbits(F["ok"], axis=1, count=I.shape[1] * COTE**2).reshape(len(I), I.shape[1], COTE, COTE).astype(bool)
    vu = (ok & F["pur"][:, None])[:, :, None]
    clair = (I * vu).sum((1, 3, 4)) / (vu * F["l"][:, :, 2, None, None, None].clip(0.05)).sum((1, 3, 4)).clip(1e-6)
    return {k: F[k] for k in ("ok", "pur", "l", "v", "J")} | {"I": I.mean(2).astype(np.float16), "clarte": np.log(clair.clip(1e-4)).astype(np.float32), "m": F["m"] - 1, "vue": np.full(len(I), pose)}


def des_pieces(objet, a):
    d, but = a.pieces / objet / "3d", a.sortie / f"{objet}.npz"
    if but.exists():
        return
    with ProcessPoolExecutor(a.fils) as ex:  # neuf à chaque objet : la mémoire d'un gros maillage se libère
        L = [r for r in ex.map(une_vue, [(objet, f, a.par) for f in sorted(d.glob(f"{objet}_*_v8.npz"))]) if r is not None]
    with np.load(d / f"{objet}_surface.npz") as z:
        l = z["matiere"].astype(np.int64)
    from labo.trame import empreinte

    Z = {k: np.concatenate([r[k] for r in L]) for k in L[0]}
    np.savez(but.with_suffix(".tmp.npz"), **Z, pieces=empreinte(l), combien=int(l.max()) + 1)
    but.with_suffix(".tmp.npz").replace(but)
    n = np.bincount(Z["m"], minlength=int(l.max()) + 1)
    print(f"{objet:18s} {len(n):4d} pièces, {len(Z['m'])} fenêtres, {np.bincount(l, minlength=len(n))[n >= 5].sum() / len(l):.0%} de la surface dans une pièce à cinq fenêtres", flush=True)


class Pieces:
    """Les fenêtres des pièces d'un objet, lues par paquets."""

    def __init__(self, fichier):
        self.z = np.load(fichier)
        self.m, self.vue, self.clarte, self.v = (self.z[k] for k in ("m", "vue", "clarte", "v"))
        self.combien, self.pieces = int(self.z["combien"]), str(self.z["pieces"])

    def __len__(self):
        return len(self.m)

    def blocs(self, taille=400):
        """(I [n, L, C, C], ok, pur, l, v, J), prêts à mesurer."""
        Z = {k: self.z[k] for k in ("I", "ok", "pur", "l", "v", "J")}
        plat = np.abs(np.linalg.det(Z["J"])) < 1e-4  # au bord de l'objet, faute de voisins, le plan tangent ne se mesure pas : la fenêtre ne compte plus
        Z["J"][plat], Z["pur"][plat] = np.eye(2), False
        for a in range(0, len(self), taille):
            s = slice(a, a + taille)
            I = Z["I"][s].astype(np.float32)
            yield I, np.unpackbits(Z["ok"][s], axis=1, count=I.shape[1] * COTE**2).reshape(I.shape).astype(bool), Z["pur"][s], Z["l"][s], Z["v"][s], Z["J"][s]


def poses_de(objet, n):
    from labo.reel.avis import DEV2, MESURES

    if objet in DEV2:
        return "d8", [0, 8, 10, 13, 24, 73, 77, 83][:n]
    if objet in MESURES:
        return "d8", list(range(24))[:n]
    t = json.loads((Path(__file__).parent / "reel/poses.json").read_text(encoding="utf-8"))["objets"][objet]
    return t["tier"], t["poses"][:n]


class Banc:
    """Toutes les fenêtres d'un objet, mises bout à bout. `ok` est déplié en booléens à la demande (`valides`)."""

    def __init__(self, dossier, objet, poses=None):
        F = sorted(Path(dossier).glob(f"{objet}_p*.npz"))
        F = F if poses is None else F[:poses]
        assert F, f"aucune fenêtre de {objet} dans {dossier}"
        Z = [dict(np.load(f)) for f in F]
        self.objet, self.mm = objet, float(np.median([z["mm"] for z in Z]))
        self.pose = np.concatenate([np.full(len(z["m"]), int(f.stem.rsplit("_p", 1)[1])) for f, z in zip(F, Z)])
        for k in ("I", "ok", "pur", "l", "v", "J", "m", "P", "N", "yx"):
            setattr(self, k, np.concatenate([z[k] for z in Z]))
        self.noms = [str(x) for x in Z[0]["noms"]]

    def __len__(self):
        return len(self.m)

    def valides(self, i=slice(None)):
        n, L, _, C, _ = self.I.shape
        return np.unpackbits(self.ok[i], axis=1, count=L * C * C).reshape(-1, L, C, C).astype(bool)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("commande", choices=("extraire", "pieces"))
    p.add_argument("sortie", type=Path)
    p.add_argument("--objets", type=lambda x: x.split(","), required=True)
    p.add_argument("--poses", type=int, default=24)
    p.add_argument("--par", type=int, default=0, help="fenêtres par matière et par pose, au plus : 60, ou 8 par pièce")
    p.add_argument("--pieces", type=Path)
    p.add_argument("--fils", type=int, default=6)
    a = p.parse_args(argv)
    a.sortie.mkdir(parents=True, exist_ok=True)
    assert "straw_hat" not in a.objets, "straw_hat ne se lit pas ici"
    a.par = a.par or (8 if a.commande == "pieces" else 60)
    if a.commande == "pieces":
        return [des_pieces(o, a) for o in a.objets] and None
    T = [(o, tier, k, a.par, a.sortie) for o in a.objets for tier, L in [poses_de(o, a.poses)] for k in L]
    with ProcessPoolExecutor(a.fils) as ex:
        for nom, r in ex.map(une, T):
            print(nom, r, flush=True)


if __name__ == "__main__":
    principal()
