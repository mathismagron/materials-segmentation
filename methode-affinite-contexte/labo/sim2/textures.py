"""Textures réelles libres (ambientCG et Poly Haven, CC0) ramenées au format Tuile, à l'échelle vraie en millimètres.

La table `textures.json` dit tout ce qui a été choisi à la main (famille, côté). Son champ `echelle` dit ce que vaut le côté : « api » (donné par la source),
« motif répété » (période mesurée en texels, mise en mm par une taille de fil supposée, champ `motif_suppose`), ou « jugement » (rien ne permet de le vérifier, côté
choisi pour la famille : à faire varier d'un facteur 1,5). Le champ `souche` nomme la texture dont une autre reprend le relief. Les images brutes sont téléchargées dans ~/s/textures/brut et les
tuiles prêtes dans ~/s/textures/tuiles, en float16. `python -m labo.sim2.textures cataloguer` refait le cache, `planche <motif>` le montre.
"""

import argparse
import functools
import json
import os
import time
import unicodedata
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy import fft, ndimage

from labo.sim2.tuile import Tuile, apercu, fiche, pentes

TABLE = Path(__file__).with_name("textures.json")
RACINE = Path(os.environ.get("TEXTURES", Path.home() / "s" / "textures"))
AGENT = {"User-Agent": "outil-textures/1.0"}
EXCLUES = {"Leather026", "leather_white", "waffle_pique_cotton", "cotton_jersey", "hessian_230", "scuba_suede", "bi_stretch"}  # utilisées par nos juges
CARTES_PH = {"nor_gl": "NormalGL", "Displacement": "Displacement", "Rough": "Roughness", "Metal": "Metalness"}


# Téléchargement et lecture

def _lire_url(url, essais=4):
    for e in range(essais):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=180) as r:
                return r.read()
        except OSError as x:
            erreur = x
            time.sleep(2 + 4 * e)
    raise RuntimeError(f"{url} : {erreur}")


def telecharger(ident, source, res="1K"):
    """Images brutes d'une texture. Rend le ZIP (ambientCG) ou le dossier (Poly Haven)."""
    assert ident not in EXCLUES, ident
    if source == "ambientcg":
        f = RACINE / "brut" / "acg" / f"{ident}_{res}-PNG.zip"
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            t = f.with_suffix(".part")
            t.write_bytes(_lire_url(f"https://ambientcg.com/get?file={ident}_{res}-PNG.zip"))
            zipfile.ZipFile(t).namelist()
            t.rename(f)
        return f
    d = RACINE / "brut" / "ph" / ident
    if not (d / "fini").exists():
        d.mkdir(parents=True, exist_ok=True)
        for carte, v in json.loads(_lire_url(f"https://api.polyhaven.com/files/{ident}")).items():
            if (carte in CARTES_PH or carte in ("Diffuse", "col1", "col_1", "coll1")) and not (d / f"{carte}.png").exists():
                (d / f"{carte}.png").write_bytes(_lire_url(v[res.lower()]["png"]["url"]))
        (d / "fini").touch()
    return d


def _image(octets):
    import cv2
    cv2.setNumThreads(1)
    x = cv2.imdecode(np.frombuffer(octets, np.uint8), cv2.IMREAD_UNCHANGED)
    x = x.astype(np.float32) / np.iinfo(x.dtype).max
    return x[..., 0] if x.ndim == 3 and x.shape[2] == 2 else x[..., 2::-1] if x.ndim == 3 else x


def lire_brut(ident, source, res="1K"):
    """Cartes brutes en float32 : Color (linéaire), pentes `su` et `sv` de la normale, Displacement, Roughness, Metalness, Opacity."""
    f, d = telecharger(ident, source, res), {}
    if source == "ambientcg":
        with zipfile.ZipFile(f) as z:
            for n in z.namelist():
                k = n.rsplit("_", 1)[-1][:-4]
                if n.endswith(".png") and k in ("Color", "NormalGL", "Displacement", "Roughness", "Metalness", "Opacity"):
                    d[k] = _image(z.read(n))
    else:
        for g in f.glob("*.png"):
            k = "Color" if g.stem in ("Diffuse", "col1", "col_1", "coll1") else CARTES_PH.get(g.stem)
            if k:
                d[k] = _image(g.read_bytes())
    for k in ("Displacement", "Roughness", "Metalness", "Opacity"):
        if k in d and d[k].ndim == 3:
            d[k] = d[k][..., 0]
    if "Color" in d:
        x = d["Color"] if d["Color"].ndim == 3 else np.repeat(d["Color"][..., None], 3, 2)
        d["Color"] = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)
    if "NormalGL" in d:
        n = d.pop("NormalGL") * 2 - 1
        z = np.maximum(n[..., 2], 0.08)
        d["su"], d["sv"] = -n[..., 0] / z, n[..., 1] / z      # y de la normale vers le haut, ligne i vers le bas
        d["su"] -= d["su"].mean()
        d["sv"] -= d["sv"].mean()
    return d


# Mesures

def _k(n):
    k = fft.fftfreq(n)
    return k[:, None], k[None]


def _grad(h):
    return (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2, (np.roll(h, -1, 0) - np.roll(h, 1, 0)) / 2


def integrer(su, sv):
    """Hauteur (en texels) dont les pentes sont les plus proches de (su, sv), périodique (Frankot et Chellappa, différences centrées)."""
    ky, kx = _k(su.shape[0])
    dx, dy = 1j * np.sin(2 * np.pi * kx), 1j * np.sin(2 * np.pi * ky)
    q = np.abs(dx) ** 2 + np.abs(dy) ** 2
    q[q < 1e-9] = np.inf
    return fft.ifft2((np.conj(dx) * fft.fft2(su) + np.conj(dy) * fft.fft2(sv)) / q).real.astype(np.float32)


def integrable(su, sv):
    """Part de l'énergie des pentes qu'une surface peut expliquer : 1 pour une vraie normale, nettement moins si l'axe y est retourné."""
    ky, kx = _k(su.shape[0])
    dx, dy = np.sin(2 * np.pi * kx), np.sin(2 * np.pi * ky)
    q = dx**2 + dy**2
    q[q < 1e-9] = np.inf
    U, V = fft.fft2(su), fft.fft2(sv)
    return float((np.abs(dx * U + dy * V) ** 2 / q).sum() / ((np.abs(U) ** 2 + np.abs(V) ** 2).sum() + 1e-20))


def caler(disp, su, sv):
    """Amplitude a = somme g.s / somme |g|^2 et corrélation entre la carte de hauteur et la normale."""
    gu, gv = _grad(disp)
    gs, gg, ss = (gu * su + gv * sv).sum(), (gu**2 + gv**2).sum(), (su**2 + sv**2).sum()
    return float(gs / max(gg, 1e-12)), float(gs / np.sqrt(max(gg * ss, 1e-20)))


def periode_texels(su, sv):
    """(période répétée ou 0, taille dominante) du relief, en texels : premier pic d'autocorrélation, et maximum du spectre des pentes par octave."""
    n = su.shape[0]
    P = np.abs(fft.fft2(su)) ** 2 + np.abs(fft.fft2(sv)) ** 2
    P[0, 0] = 0
    ky, kx = _k(n)
    f = np.hypot(kx, ky) * n
    bacs = np.geomspace(3, n / 2, 40)
    e = ndimage.gaussian_filter1d(np.histogram(f, bacs, weights=P)[0], 1.0)
    taille = n / np.sqrt(bacs[:-1] * bacs[1:])[int(e.argmax())]
    ac = fft.ifft2(P).real
    ac = ndimage.gaussian_filter(ac / max(ac[0, 0], 1e-12), 0.7, mode="wrap")
    m = min(n // 2, 260)
    fen = np.concatenate([ac[-m:], ac[: m + 1]])[:, np.r_[n - m:n, 0:m + 1]]
    pic = (fen == ndimage.maximum_filter(fen, 5)) & (fen > 0.22)
    y, x = np.nonzero(pic)
    d = np.hypot(y - m, x - m)
    d = d[d > 3]
    return float(d.min()) if len(d) else 0.0, float(taille)


# Conversion. Par groupe : bornes de la pente rms (au texel), assombrissement des creux, et ce que l'on garde.

GROUPES = {
    "tricot": (0.25, 0.60, 0.20), "toile": (0.15, 0.45, 0.15), "serge": (0.15, 0.40, 0.10), "satin": (0.05, 0.15, 0.0), "poil": (0.25, 0.70, 0.25),
    "feutre": (0.15, 0.35, 0.10), "matelasse": (0.12, 0.40, 0.10), "cuir": (0.06, 0.25, 0.10), "daim": (0.08, 0.25, 0.05), "caoutchouc": (0.10, 0.30, 0.10),
    "pastille": (0.15, 0.50, 0.0), "mousse": (0.30, 0.70, 0.30), "polystyrene": (0.06, 0.25, 0.05), "grain": (0.03, 0.15, 0.0), "raye": (0.02, 0.06, 0.0),
    "carbone": (0.05, 0.15, 0.0), "tresse": (0.25, 0.50, 0.25), "brosse": (0.02, 0.07, 0.0), "metal": (0.02, 0.07, 0.0), "martele": (0.04, 0.20, 0.0),
    "rouille": (0.08, 0.30, 0.10), "froisse": (0.12, 0.40, 0.0), "maille": (0.30, 0.60, 0.40), "poudre": (0.04, 0.10, 0.0), "peinture": (0.05, 0.17, 0.0),
    "ecaille": (0.06, 0.20, 0.0), "boisv": (0.02, 0.06, 0.0), "boisb": (0.04, 0.18, 0.05), "boisvieux": (0.12, 0.35, 0.15), "argile": (0.05, 0.25, 0.05),
    "email": (0.02, 0.05, 0.0), "ivoire": (0.02, 0.05, 0.0), "polie": (0.0, 0.0, 0.0), "pierre": (0.05, 0.20, 0.0), "platre": (0.08, 0.30, 0.05),
    "papier": (0.03, 0.12, 0.0), "carton": (0.05, 0.20, 0.05), "liege": (0.08, 0.30, 0.10), "osier": (0.35, 0.70, 0.30), "corde": (0.35, 0.60, 0.30),
    "ecorce": (0.25, 0.65, 0.30), "terre": (0.25, 0.60, 0.25),
}
# Couche d'état : le masque M (0 à 1) de la photo donne le relief (signe), la rugosité, le voile sur F0 et l'éclaircissement du diffus.
ETATS = {"rayures": dict(h=-1, pente=0.05, r=0.55, s=0.0, c=0.0), "doigts": dict(h=0, r=0.65, s=-0.15, c=0.0), "essuye": dict(h=0, r=0.55, s=-0.15, c=0.0),
         "gouttes": dict(h=0, r=0.50, s=-0.25, c=0.10), "poussiere": dict(h=0, r=0.55, s=-0.60, c=0.45)}
METAUX = {"brosse", "metal", "martele", "maille"}
ONDULE = {"matelasse", "mousse", "martele", "froisse", "email", "osier", "tresse", "maille", "corde", "ecorce", "terre"}     # les grandes ondulations y sont le matériau
# Un écart de teinte mesuré autour d'une couleur saturée serait faux sur une autre (écaille grise sur peinture rouge : cyan). On ne garde donc la teinte qu'à mesure que la
# couleur médiane est neutre. Exceptions : tissus de plusieurs fils, et rouille, dont la couleur de fond est toujours la même
FILS = {"tricot", "toile", "serge", "satin", "poil", "feutre", "tresse"}
SANS_COULEUR = METAUX | {"froisse", "poudre", "pastille", "carbone"}


def _carre(x):
    h, w = x.shape[:2]
    m = max(h, w)
    return x if h == w or m / min(h, w) < 1.05 else np.tile(x, (m // h, m // w) + (1,) * (x.ndim - 2))


def redimensionner(x, n):
    """Carte périodique ramenée à n x n : spectre tronqué ou complété, puis moyenne par blocs quand on divise par deux ou plus."""
    if x.ndim == 3:
        return np.stack([redimensionner(x[..., k], n) for k in range(x.shape[2])], 2)
    m = n
    while 2 * m <= min(x.shape) * 1.05:
        m *= 2
    if x.shape != (m, m):
        lo, hi = float(x.min()), float(x.max())
        for axe in (0, 1):
            q = x.shape[axe]
            X, k = fft.rfft(x, axis=axe), min(q, m) // 2 + 1
            Y = np.zeros([m // 2 + 1 if a == axe else s for a, s in enumerate(X.shape)], X.dtype)
            coupe = tuple(slice(0, k) if a == axe else slice(None) for a in range(2))
            Y[coupe] = X[coupe]
            x = fft.irfft(Y, m, axis=axe) * (m / q)
        x = np.clip(x, lo, hi)
    f = m // n
    return (x.reshape(n, f, n, f).mean((1, 3)) if f > 1 else x).astype(np.float32)


def passe_haut(x, periodes):
    """Retire les composantes qui font moins de `periodes` cycles sur le côté."""
    k = fft.fftfreq(x.shape[0]) * x.shape[0]
    f = np.hypot(k[:, None], k[None])
    return fft.ifft2(fft.fft2(x) * (1 - np.exp(-((f / periodes) ** 6)))).real.astype(np.float32)


def recoller(cartes):
    """Décale (en boucle) toutes les cartes pour que le bord ne tombe pas sur une arête du motif. Rend aussi le saut au bord rapporté au 99e centile des sauts
    intérieurs : au-delà de 1,5 environ, regarder la couture de l'image d'origine."""
    xs, saut, dec = [x for x in cartes.values() if x is not None], 0.0, []
    for a in (0, 1):
        D = []
        for x in xs:
            v = np.abs(np.roll(x, -1, a) - x)
            v = v.mean(tuple(b for b in range(v.ndim) if b != a))
            saut = max(saut, float(v[-1] / (np.percentile(v[:-1], 99) + 1e-9)))
            D.append(v / (v.mean() + 1e-9))
        dec.append(-(int(np.sum(D, 0).argmin()) + 1))
    return {k: None if x is None else np.roll(x, dec, (0, 1)) for k, x in cartes.items()}, saut


def _centrer(x, borne):
    """Moyenne nulle et valeurs bornées."""
    for _ in range(3):
        x = np.clip(x - x.mean(), -borne, borne)
    return (x - x.mean()).astype(np.float32)


def convertir(e):
    """Enregistrement de la table vers (Tuile, mesures)."""
    g, cote = e["groupe"], float(e["cote"])
    d = {k: _carre(v) for k, v in lire_brut(e["id"], e["source"], e["res"]).items()}
    n = 1024 if cote / 1024 <= 0.2 else 2048
    for k in d:
        d[k] = redimensionner(d[k], n)
    pas, mes = cote / n, {"n": n}
    if g in ETATS:
        t = _etat(d, ETATS[g], pas)
    else:
        lo, hi, creux = GROUPES[g]
        t = dict(h=None, r=None, c=None, s=None, creux=creux)
        if "su" in d:
            t["h"] = _relief(d, e, lo, hi, pas, mes)
        if "Roughness" in d:
            r = _centrer(np.log((d["Roughness"] + 0.03) / (np.median(d["Roughness"]) + 0.03)), 0.7)
            t["r"] = r if r.std() > 0.02 else None
        C = d["Color"]
        if g in METAUX:
            m = d.get("Metalness", 1.0)
            f0 = m * C.mean(2) + (1 - m) * 0.04
            s = np.clip(np.log((f0 + 0.01) / (np.percentile(f0, 90) + 0.01)), -1.8, 0).astype(np.float32)
            t["s"] = s if s.std() > 0.03 else None
        elif g not in SANS_COULEUR and e.get("couleur", True):
            med = np.median(C, (0, 1))
            sol = 0.01 + 0.15 * med.mean()
            c = [np.log((C[..., k] + sol) / (med[k] + sol)) for k in range(3)]
            w = 1 - (med.max() - med.min()) / (med.max() + 1e-3)
            if g in FILS or g == "rouille":
                w = float(g == "rouille" or np.corrcoef([x[::4, ::4].ravel() for x in c]).min() < 0.8)
            gris = np.log((C.mean(2) + sol) / (med.mean() + sol))
            c = [gris + w * (x - gris) for x in c]
            t["c"] = np.stack([_centrer(x, 1.2) for x in c], 2)
            if t["c"].std() < 0.025:
                t["c"] = None
    base = t["h"] if t["h"] is not None else t["r"] if t["r"] is not None else t["c"].mean(2)
    rep, taille = periode_texels(*_grad(base)) if n == 1024 else [2 * v for v in periode_texels(*_grad(redimensionner(base, 1024)))]
    mes |= {"periode_repetee": round(rep * pas, 3), "taille_dominante": round(taille * pas, 3)}
    cartes, couture = recoller({k: None if t[k] is None else t[k].astype(np.float32) for k in "hrcs"})
    t |= cartes
    mes["couture"] = round(couture, 2)
    T = Tuile(e["id"], e["famille"], cote, periode=mes["periode_repetee"] or mes["taille_dominante"], genre=e["genre"], sur=tuple(e["sur"]),
              source=e["source"], licence=e["licence"], page=e["page"], **t)
    mes["cartes"] = [k for k in "hrcs" if t[k] is not None]
    return T.verifier(), mes


def _relief(d, e, lo, hi, pas, mes):
    su, sv = d["su"], d["sv"]
    q, q_ = integrable(su, sv), integrable(su, -sv)
    a, rho = caler(d["Displacement"], su, sv) if "Displacement" in d else (0.0, 0.0)
    if q_ > q + 0.05:                   # normale de convention DirectX malgré son nom ? Il faut que la hauteur le confirme (les tressages peints trompent `integrable`)
        a_, rho_ = caler(d["Displacement"], su, -sv) if "Displacement" in d else (0.0, 1.0)
        if rho_ > rho + 0.1:
            sv, q, a, rho, mes["y_retourne"] = -sv, q_, a_, rho_, True
    # Hauteur donnée si elle suit la normale, ou si la normale n'est pas celle d'une surface. Sinon, hauteur déduite de la normale
    donnee = "Displacement" in d and (rho > 0.8 or q < 0.6)
    if donnee and rho < 0.5:
        a = float(np.sqrt((su**2 + sv**2).sum() / sum((v**2).sum() for v in _grad(d["Displacement"]))))
    h = d["Displacement"] * a if donnee else integrer(su, sv)
    h = h - h.mean() if e["groupe"] in ONDULE or e.get("ondule") else passe_haut(h, 3.0)
    p = float(np.sqrt(sum(v.var() for v in _grad(h))))
    cible = float(e.get("pente_voulue") or np.clip(p, lo, hi))
    mes |= {"rho": round(rho, 3), "integrable": round(q, 3), "relief_de": "displacement" if donnee else "normale", "pente_normale": round(p, 4), "pente": round(cible, 4)}
    return (h * (cible / p) * pas).astype(np.float32) if hi > 0 and p > 1e-5 else None


def _etat(d, q, pas):
    """Masque d'imperfection : clarté de la photo, étirée entre ses centiles 2 et 99,7."""
    v = np.clip(d["Color"].mean(2), 0, 1) ** (1 / 2.2)
    if "Opacity" in d and d["Opacity"].std() > 0.01:
        v = v * d["Opacity"]
    a, b = np.percentile(v, (2, 99.7))
    M = np.clip((v - a) / max(b - a, 1e-3), 0, 1)
    t = dict(h=None, r=_centrer(q["r"] * 1.6 * M, 0.7), s=(q["s"] * M).astype(np.float32) if q["s"] else None, creux=0.0,
             c=np.repeat(_centrer(q["c"] * M, 1.2)[..., None], 3, 2) if q["c"] else None)
    if q["h"]:
        h = passe_haut(q["h"] * M, 3.0)
        t["h"] = h * q["pente"] / float(np.sqrt(sum(x.var() for x in _grad(h)))) * pas
    return t


# Cache et accès

@functools.cache
def table():
    return {e["id"]: e for e in json.loads(TABLE.read_text(encoding="utf-8"))}


def _chemin(ident):
    return RACINE / "tuiles" / f"{ident}.npz"


def _arrondir(x, pas):
    return (np.round(x / pas) * pas).astype(np.float16)


def ecrire(t, mes, chemin):
    """float16 arrondi (h au 40e de la pente par texel, le reste au 1/128), couleur à 1024 au plus, puis compression."""
    d = {k: getattr(t, k) for k in "hrcs" if getattr(t, k) is not None}
    if "h" in d:
        d["h"] = _arrondir(d["h"], max(mes.get("pente", 0.05), 0.02) * t.cote / t.h.shape[0] / 40)
    for k in "rcs":
        if k in d:
            d[k] = _arrondir(redimensionner(d[k], 1024) if d[k].shape[0] > 1024 and k != "r" else d[k], 1 / 128)
    infos = {k: getattr(t, k) for k in ("nom", "famille", "cote", "periode", "creux", "genre", "sur", "source", "licence", "page")} | {"mesures": mes}
    chemin.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(chemin.with_suffix(".tmp.npz"), infos=json.dumps(infos), **d)
    chemin.with_suffix(".tmp.npz").rename(chemin)


def _agrandir(x):
    """Doublement bilinéaire périodique, centres de texels alignés."""
    for a in (0, 1):
        av, ap = np.roll(x, 1, a), np.roll(x, -1, a)
        x = np.stack([0.75 * x + 0.25 * av, 0.75 * x + 0.25 * ap], a + 1).reshape([2 * s if i == a else s for i, s in enumerate(x.shape)])
    return x


def charger(ident, n=None):
    """Tuile depuis le cache, float32. `n` (256, 512, 1024) la réduit par moyenne de blocs."""
    with np.load(_chemin(ident)) as z:
        infos, d = json.loads(str(z["infos"])), {k: z[k].astype(np.float32) for k in z.files if k != "infos"}
    m = max(x.shape[0] for x in d.values())
    n = min(n or m, m)
    for k, x in d.items():
        while x.shape[0] < n:
            x = _agrandir(x)
        d[k] = redimensionner(x, n) if x.shape[0] > n else x
    infos["sur"] = tuple(infos["sur"])
    del infos["mesures"]
    return Tuile(**infos, **d)


def noms(substance=None, famille=None, genre=None):
    """Identifiants de la table, filtrés par substance admise, par morceau du nom de famille et par genre (« relief » ou « etat »)."""
    return [i for i, e in table().items() if (substance is None or substance in e["sur"]) and (famille is None or famille in e["famille"]) and genre in (None, e["genre"])]


def _un(ident, refaire):
    e, f = table()[ident], _chemin(ident)
    try:
        if refaire or not f.exists():
            ecrire(*convertir(e), f)
        with np.load(f) as z:
            return ident, json.loads(str(z["infos"]))["mesures"] | {"octets": f.stat().st_size}
    except Exception as x:
        return ident, {"echec": repr(x)}


def cataloguer(ids=None, refaire=False, coeurs=5):
    """Télécharge et convertit ce qui manque, puis range les mesures dans la table. Rend les échecs."""
    ids, T = list(ids or table()), table()
    with ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda i: (refaire or not _chemin(i).exists()) and telecharger(i, T[i]["source"], T[i]["res"]), ids))
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    with ProcessPoolExecutor(coeurs) as ex:
        faits = dict(ex.map(_un, ids, [refaire] * len(ids), chunksize=2))
    for i, m in faits.items():
        if "echec" not in m:
            T[i]["cartes"], T[i]["mesures"] = m.pop("cartes"), m
            if T[i]["echelle"] != "api":
                T[i]["echelle"] = "motif répété" if m["periode_repetee"] and T[i]["genre"] == "relief" else "jugement"
    TABLE.write_text("[\n" + ",\n".join(json.dumps(e, ensure_ascii=False) for e in T.values()) + "\n]\n", encoding="utf-8")
    return {i: m["echec"] for i, m in faits.items() if "echec" in m}


def emballer():
    """Archive redistribuable ~/s/textures/tuiles.tar.zst : les tuiles, la table et LICENCES.md."""
    import subprocess
    T, sources = table(), {"ambientcg": ("ambientCG", "https://docs.ambientcg.com/license/"), "polyhaven": ("Poly Haven", "https://polyhaven.com/license")}
    l = ["# Licences des textures", "", "Toutes les tuiles sont dérivées de textures publiées en CC0 1.0 (https://creativecommons.org/publicdomain/zero/1.0/). Aucune attribution n'est",
         "exigée, les sources sont citées par correction. Modifications : mise à l'échelle en millimètres, relief recalé, rugosité et couleur en écarts à la médiane.", ""]
    for k, (nom, url) in sources.items():
        E = [e for e in T.values() if e["source"] == k]
        l += [f"## {nom} ({len(E)} textures, licence : {url})", "", "| identifiant | famille | auteurs | page |", "|---|---|---|---|"]
        l += [f"| {e['id']} | {e['famille']} | {e['auteur']} | {e['page']} |" for e in E] + [""]
    (RACINE / "LICENCES.md").write_text("\n".join(l), encoding="utf-8")
    (RACINE / "textures.json").write_bytes(TABLE.read_bytes())
    for f in (RACINE / "tuiles").glob("*.npz"):
        if f.stem not in T:
            f.unlink()
    subprocess.run(["tar", "--zstd", "-cf", "tuiles.tar.zst", "LICENCES.md", "textures.json", "tuiles"], cwd=RACINE, check=True)
    return RACINE / "tuiles.tar.zst"


# Planches

ASPECT = {"metal": dict(metal=True, f0=0.35, rugosite=0.38), "cuir": dict(rugosite=0.45, albedo=0.2), "tissu": dict(rugosite=0.8), "plastique": dict(rugosite=0.35, albedo=0.25),
          "ceramique": dict(rugosite=0.3), "peinture": dict(rugosite=0.35), "pierre": dict(rugosite=0.35), "bois": dict(rugosite=0.45, albedo=0.3), "rouille": dict(rugosite=0.8, albedo=0.15)}


def _vignette(ident, pas=0.3, cote_px=160):
    from PIL import Image, ImageDraw
    t = charger(ident)
    f = fiche(t, pas)
    im = np.concatenate(apercu(t, pas, cote_px, **ASPECT.get(t.sur[0], {"rugosite": 0.6})), 1)
    p = Image.new("RGB", (im.shape[1] + 6, cote_px + 28), (25, 25, 25))
    p.paste(Image.fromarray((im * 255).astype(np.uint8)), (0, 26))
    ImageDraw.Draw(p).text((2, 1), f"{t.nom}  {unicodedata.normalize('NFD', t.famille).encode('ascii', 'ignore').decode()}  {t.cote:.0f} mm, periode {t.periode:.2f}\npente {f.get('pente', 0):.3f} vue {f.get('pente_vue', 0):.3f}  r {f.get('brillance_vue', 0):.2f}"
                           f"  c {f.get('couleur_vue', 0):.2f}  s {f.get('voile_vu', 0):.2f}", fill=(255, 235, 120))
    return p


def planche(ids, chemin, colonnes=4, pas=0.3, cote_px=160):
    """Vignettes de `cote_px` pixels de `pas` mm sous trois LED, avec le nom et ce que l'image en garde."""
    from PIL import Image
    with ProcessPoolExecutor(5) as ex:
        v = list(ex.map(functools.partial(_vignette, pas=pas, cote_px=cote_px), ids))
    w, h = v[0].size
    im = Image.new("RGB", (colonnes * w, -(-len(v) // colonnes) * h))
    for i, p in enumerate(v):
        im.paste(p, (i % colonnes * w, i // colonnes * h))
    Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    im.save(chemin)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("action", choices=("cataloguer", "planche", "noms", "emballer"))
    a.add_argument("motif", nargs="?", default="")
    a.add_argument("--refaire", action="store_true")
    a = a.parse_args()
    choisis = [i for i, e in table().items() if a.motif.lower() in f"{i} {e['famille']} {e['groupe']}".lower()]
    if a.action == "cataloguer":
        t0 = time.time()
        echecs = cataloguer(choisis, a.refaire)
        print(len(choisis), "textures,", round(time.time() - t0), "s, échecs :", echecs)
    elif a.action == "planche":
        for k in range(0, len(choisis), 32):
            planche(choisis[k:k + 32], RACINE / "planches" / f"{a.motif or 'tout'}_{k // 32:02d}.png")
        print(len(choisis))
    elif a.action == "emballer":
        f = emballer()
        print(f, round(f.stat().st_size / 1e6), "Mo")
    else:
        print(len(choisis), *choisis)
