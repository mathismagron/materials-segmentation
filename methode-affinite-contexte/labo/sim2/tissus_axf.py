"""E113 : 377 vrais tissus mesurés à Bonn (UBOFAB19, format AxF), posés sur les scènes simulées comme les BTF de `mesurees.py`.

    python -m labo.sim2.tissus_axf telecharger [--dossier ~/s/btf] [--fils 4]      les .axf deviennent des .npz compacts, puis s'effacent
    python -m labo.sim2.tissus_axf nettoyer --brut <dossier des .npz> [--dossier ~/s/btf]     le cadre sans bord d'échantillon, la couleur ramenée à un contraste
    python -m labo.sim2.tissus_axf fiches [--dossier ~/s/btf]                      ajoute les tissus à `fiches.json`, avec leurs voisins trop proches

Chaque tissu est une plaque de quelques centimètres : couleur diffuse, normale, reflet de Ward (deux rugosités, un angle), couleur du reflet et réflectance de face, à environ 0,07 mm par point.
Variante du modèle : Geisler-Moroder et Dür 2010, avec Fresnel de Schlick. Contrairement à une BTF, on peut changer la couleur diffuse sans toucher au reflet.
Base : Merzbach, Hermann, Rump et Klein, « Learned Fitting of Spatially Varying BRDFs », https://cg.cs.uni-bonn.de/data/bonn-svbrdf-database. Recherche seulement : rien ne se republie.

Vu en grand avant de s'en servir : les bords crantés des échantillons sont dans l'image, et recolorer canal par canal un tissu foncé amplifie son bruit. `cadrer` garde le plus grand rectangle
qui ressemble au centre, et la couleur devient un contraste autour de 1, borné pour les canaux sombres. Les tissus à grands motifs en relief (dentelles, appliqués) sont écartés : ils ne disent pas
ce qu'est « une seule matière ».

Les 66 tissus de la liste de validation des auteurs ne servent qu'aux scènes de contrôle. Deux tissus de la base peuvent être le même en deux couleurs : `proches` les repère
sur le relief et le reflet, sans la couleur, et l'usine ne les met jamais dans la même scène.
"""

import argparse
import json
import math
import urllib.request
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch

RACINE = "https://cg.cs.uni-bonn.de/btf/UBOFAB19/"
LISTES = {"train": RACINE + "train/UBOFAB19_train_axf_svfresnel.txt", "val": RACINE + "val/UBOFAB19_val_axf_svfresnel.txt"}
COTE_MAX = 768      # points gardés par côté : une fenêtre au centre
SEUIL_PROCHE = 0.38  # distance entre signatures sous laquelle deux tissus sont tenus pour le même. Choisi à l'œil : à 0,2 ce sont des doublons, à 0,35 on hésite
CARTES = ("rho", "ks", "n", "a", "angle", "f0")


def convertir(chemin):
    """Les cartes d'un fichier .axf, première ligne en haut, et sa taille en mm par point."""
    import h5py

    with h5py.File(chemin, "r") as f:
        m = next(iter(f["com.xrite.Materials"].values()))["com.xrite.Resources"]
        D, S = m["DiffuseModel"], m["SpecularModel"]
        lire = lambda g: np.asarray(g["Data"], np.float32)[::-1]  # l'origine est en bas à gauche
        c = {"rho": lire(D["Color"])}
        H, W = c["rho"].shape[:2]
        # une carte peut manquer (reflet sans direction) ou se réduire à une seule valeur
        carte = lambda x, k: np.array(np.broadcast_to(x if x.ndim == 3 else x.reshape(1, 1, -1), (H, W, k)))
        c |= {"ks": carte(lire(S["Color"]), 3), "n": lire(D["Normal"]), "a": carte(lire(S["Lobes"]), 2)}
        for nom, cle, defaut in (("angle", "AnisotropicRotation", 0.0), ("f0", "Fresnel", 1.0)):
            c[nom] = carte(lire(S[cle]) if cle in S else np.full(1, defaut, np.float32), 1)[..., 0]
        pas = float(D["Color/WidthMM"][()]) / c["rho"].shape[1]
    h, w = min(H, COTE_MAX), min(W, COTE_MAX)
    y, x = (H - h) // 2, (W - w) // 2
    c = {k: v[y:y + h, x:x + w] for k, v in c.items()}
    c["rho"], c["ks"], c["f0"], c["a"] = c["rho"].clip(0, 4), c["ks"].clip(0, 50), c["f0"].clip(0, 1), c["a"].clip(0.02, 1.0)
    c["n"] = c["n"] / np.linalg.norm(c["n"], axis=-1, keepdims=True).clip(1e-6)
    return {k: v.astype(np.float16) for k, v in c.items()} | {"pas": np.float32(pas)}


class Tissu:
    """Une plaque sur la carte, avec l'interface de `mesurees.Matiere` : `largeur`, `hauteur`, `cote_mm` et `rapport`."""

    def __init__(self, cartes, dev="cpu"):
        t = lambda k: torch.as_tensor(np.ascontiguousarray(cartes[k]), device=dev).reshape(-1, *([cartes[k].shape[2]] if cartes[k].ndim == 3 else [])).half()
        self.hauteur, self.largeur = cartes["rho"].shape[:2]
        self.pas, self.dev = float(cartes["pas"]), dev
        self.cote_mm = self.pas * np.array([self.largeur, self.hauteur])
        for k in CARTES:
            setattr(self, k, t(k))

    def rapport(self, texels, vues, lumieres, gain=1.0, rho0=1.0):
        """Facteur [N, L, 3] : `pi * BRDF * cos(normale fine) / cos(normale du maillage) / rho0`. `gain` ne touche que la couleur diffuse."""
        v, l = vues[:, None], lumieres
        n = self.n[texels].float()[:, None]
        ang = self.angle[texels].float()[:, None]
        # repère de la normale fine : x de la plaque projeté, tourné de l'angle d'anisotropie
        x = torch.stack([1 - n[..., 0] ** 2, -n[..., 0] * n[..., 1], -n[..., 0] * n[..., 2]], -1)
        x = x / x.norm(dim=-1, keepdim=True).clamp_min(1e-6)
        y = torch.linalg.cross(n, x)
        c, s = ang.cos()[..., None], ang.sin()[..., None]
        x, y = c * x + s * y, c * y - s * x
        h = v + l
        hn = (h * n).sum(-1).clamp_min(1e-3)
        a = self.a[texels].float()[:, None]
        hh = (h * h).sum(-1)
        expo = -(((h * x).sum(-1) / a[..., 0]) ** 2 + ((h * y).sum(-1) / a[..., 1]) ** 2) / hn**2
        lobe = expo.exp() * hh / (math.pi * a[..., 0] * a[..., 1] * hn**4)
        f0 = self.f0[texels].float()[:, None]
        hv = ((h * v).sum(-1) / hh.sqrt().clamp_min(1e-6)).clamp(0, 1)
        fresnel = f0 + (1 - f0) * (1 - hv) ** 5
        t = lambda z: torch.as_tensor(z, dtype=torch.float32, device=l.device)
        diffus = self.rho[texels].float() * t(gain) / math.pi
        f = diffus[:, None] + self.ks[texels].float()[:, None] * (lobe * fresnel)[..., None]
        cos_fin, cos_plat = (l * n).sum(-1).clamp_min(0), l[..., 2].clamp_min(0.05)
        vu = (v * n).sum(-1) > 0
        return math.pi * f * (cos_fin / cos_plat * vu)[..., None] / t(rho0)


BLOC, MIN_MM, PLANCHER = 24, 14.0, 0.04  # points par bloc, plus petit côté gardé, albédo sous lequel un canal ne porte plus de contraste
HETEROGENE = 0.45                       # écart entre blocs du relief et du reflet au-delà duquel un tissu est écarté


def blocs(c):
    """Quatre mesures par bloc, sans la couleur : relief, brillance, rugosité, et clarté."""
    H, W = (x // BLOC for x in c["rho"].shape[:2])
    m = lambda x: x[:H * BLOC, :W * BLOC].astype(np.float32).reshape(H, BLOC, W, BLOC, -1).transpose(0, 2, 1, 3, 4).reshape(H, W, BLOC * BLOC, -1)
    n = m(c["n"])
    return np.stack([np.log(0.03 + n[..., :2].std(2).mean(-1)), np.log(0.01 + (m(c["ks"]).mean(-1) * (m(c["f0"])[..., 0] + 0.05)).mean(-1)), np.log(m(c["a"]).mean((2, 3))), np.log(0.02 + m(c["rho"]).mean((2, 3)))], -1)


def cadrer(c):
    """Le plus grand rectangle autour du centre sans bloc étranger, et l'écart entre ses blocs. Un bloc est étranger s'il s'éloigne trop de ceux du centre."""
    B = blocs(c)
    H, W = B.shape[:2]
    h, w = max(2, round(0.36 * H)), max(2, round(0.36 * W))
    y, x = (H - h) // 2, (W - w) // 2
    centre = B[y:y + h, x:x + w].reshape(-1, B.shape[-1])
    med = np.median(centre, 0)
    ecart = np.maximum(1.5 * np.median(np.abs(centre - med), 0), [0.10, 0.18, 0.08, 0.15])
    mauvais = (np.abs(B - med) / ecart).max(-1) > 5
    I = np.zeros((H + 1, W + 1))
    I[1:, 1:] = mauvais.cumsum(0).cumsum(1)
    meilleur = (0, y, y + h, x, x + w)
    for a in range(y + 1):
        for b in range(y + h, H + 1):
            for l in range(x + 1):
                for r in range(x + w, W + 1):
                    aire = (b - a) * (r - l)
                    if aire > meilleur[0] and I[b, r] - I[a, r] - I[b, l] + I[a, l] <= 0.01 * aire:
                        meilleur = (aire, a, b, l, r)
    _, a, b, l, r = meilleur
    return tuple(BLOC * v for v in (a, b, l, r)), float(B[a:b, l:r, :3].reshape(-1, 3).std(0).max())


def aplanir(n, pas, mm=5.0):
    """Retire la pente lente d'une plaque mal posée : sinon chaque répétition en miroir change de clarté d'un coup."""
    from scipy import ndimage

    p = n[..., :2].astype(np.float32) / n[..., 2:].astype(np.float32).clip(0.2)
    k = max(1, round(1.0 / pas))  # l'essentiel du flou se fait sur une image réduite à un point par mm
    h, w = (x // k for x in p.shape[:2])
    petit = p[:h * k, :w * k].reshape(h, k, w, k, 2).mean((1, 3))
    lent = np.stack([ndimage.gaussian_filter(petit[..., j], mm / (k * pas), mode="nearest") for j in (0, 1)], -1)
    y, x = ((np.arange(m) + 0.5) / k - 0.5 for m in p.shape[:2])
    grille = np.meshgrid(y, x, indexing="ij")
    p -= np.stack([ndimage.map_coordinates(lent[..., j], grille, order=1, mode="nearest") for j in (0, 1)], -1)
    q = np.concatenate([p, np.ones_like(p[..., :1])], -1)
    return (q / np.linalg.norm(q, axis=-1, keepdims=True)).astype(np.float16)


def _nettoyer_un(tache):
    f, dossier = tache
    with np.load(f) as z:
        c = {k: z[k] for k in z.files}
    (a, b, l, r), hetero = cadrer(c)
    a, b, l, r = a + BLOC, b - BLOC, l + BLOC, r - BLOC  # le bord lui-même est souvent abîmé
    if min(b - a, r - l) * float(c["pas"]) < MIN_MM or hetero > HETEROGENE:
        return f.stem, round(hetero, 2)
    c = {k: v[a:b, l:r] if v.ndim else v for k, v in c.items()}
    rho = c["rho"].astype(np.float32)
    moyen = rho.mean((0, 1))
    c["couleur"], c["n"] = moyen.astype(np.float32), aplanir(c["n"], float(c["pas"]))
    c["rho"] = ((rho + PLANCHER) / (moyen + PLANCHER)).clip(0, 6).astype(np.float16)
    np.savez(dossier / f.name, **c)
    return f.stem, None


def nettoyer(brut, dossier):
    dossier.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(2) as ex:
        ecartes = {n: h for n, h in ex.map(_nettoyer_un, [(f, dossier) for f in sorted(brut.glob("axf*.npz"))]) if h is not None}
    (dossier / "axf_parts.json").write_text((brut / "axf_parts.json").read_text())
    print(len(list(dossier.glob("axf*.npz"))), "gardés,", len(ecartes), "écartés :", ecartes)


def lire(chemin, dev="cpu"):
    with np.load(chemin) as z:
        return Tissu({k: z[k] for k in z.files}, dev)


def signature(c):
    """Ce qui distingue un tissu sans sa couleur : pentes du relief par bande de taille, brillance, rugosités, contraste relatif de la couleur."""
    from scipy import ndimage

    n, pas = c["n"].astype(np.float32), float(c["pas"])
    p = n[..., :2] / n[..., 2:].clip(0.2)
    lum = c["rho"].astype(np.float32).mean(-1)
    lum = lum / max(float(lum.mean()), 1e-3)
    s, avant = [], (p, lum)
    for mm in (0.15, 0.3, 0.6, 1.2, 2.4):
        flou = (np.stack([ndimage.gaussian_filter(p[..., k], mm / pas, mode="reflect") for k in (0, 1)], -1), ndimage.gaussian_filter(lum, mm / pas, mode="reflect"))
        s += [np.log(0.02 + (avant[0] - flou[0])[..., k].std()) for k in (0, 1)] + [np.log(0.02 + (avant[1] - flou[1]).std())]
        avant = flou
    e = c["ks"].astype(np.float32).mean(-1)
    a = c["a"].astype(np.float32)
    s += [np.log(0.01 + float((e * (c["f0"].astype(np.float32) + 0.05)).mean())), np.log(float(np.sqrt(a[..., 0] * a[..., 1]).mean())), np.log(float((a.max(-1) / a.min(-1)).mean()))]
    return np.array(s, np.float32)


def fiche(chemin, controle):
    with np.load(chemin) as z:
        c = {k: z[k] for k in z.files}
    h, w = c["rho"].shape[:2]
    rho = c["rho"].astype(np.float32)
    return {"classe": "axf", "famille": "tissu", "albedo": [round(float(x), 4) for x in rho.mean((0, 1)).clip(1e-3)], "couleur": [round(float(x), 4) for x in c["couleur"].clip(1e-3)], "cote_mm": round(float(c["pas"]) * min(h, w), 2), "controle": controle,
            "relief": round(float(np.arccos(c["n"].astype(np.float32)[..., 2].clip(-1, 1)).mean()), 3), "signature": [round(float(x), 3) for x in signature(c)]}


def voisins(table, seuil=SEUIL_PROCHE):
    """Pour chaque tissu AxF, les noms de ceux qui lui ressemblent trop, couleur mise à part. Distances en écarts-types de la base."""
    noms = [k for k, x in sorted(table.items()) if "signature" in x]
    S = np.array([table[k]["signature"] for k in noms])
    S = (S - S.mean(0)) / S.std(0).clip(1e-3)
    D = np.sqrt(((S[:, None] - S[None]) ** 2).mean(-1))
    return {a: [noms[j] for j in np.flatnonzero(D[i] < seuil) if j != i] for i, a in enumerate(noms)}, noms, D


def telecharger(dossier, fils):
    from labo.sim2.mesurees import _un_fichier

    dossier.mkdir(parents=True, exist_ok=True)
    noms = [(url.strip(), part) for part, liste in LISTES.items() for url in urllib.request.urlopen(liste, timeout=60).read().decode().split() if url.strip()]
    (dossier / "axf_parts.json").write_text(json.dumps({"axf" + u.rsplit("mat", 1)[1][:4]: p for u, p in noms}), encoding="utf-8")

    def un(x):
        nom = "axf" + x[0].rsplit("mat", 1)[1][:4]
        sortie, brut = dossier / f"{nom}.npz", dossier / f"{nom}.axf"
        if sortie.exists():
            return
        try:
            _un_fichier(x[0], brut)
            np.savez_compressed(sortie.with_suffix(".tmp.npz"), **convertir(brut))
            sortie.with_suffix(".tmp.npz").replace(sortie)
            brut.unlink()
        except Exception as e:  # un tissu de moins ne bloque pas les autres
            print("ECHEC", nom, type(e).__name__, str(e)[:200], flush=True)

    with ThreadPoolExecutor(fils) as ex:
        for i, _ in enumerate(ex.map(un, noms), 1):
            if i % 20 == 0:
                print(i, "sur", len(noms), flush=True)


def ecrire_fiches(dossier):
    f, parts = dossier / "fiches.json", json.loads((dossier / "axf_parts.json").read_text(encoding="utf-8"))
    table = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    for c in sorted(dossier.glob("axf*.npz")):
        table[c.stem] = fiche(c, parts[c.stem] == "val")
    v, noms, _ = voisins(table)
    for k in noms:
        table[k]["proches"] = v[k]
    f.write_text(json.dumps(table, indent=0), encoding="utf-8")
    print(len(noms), "tissus AxF,", sum(bool(x) for x in v.values()), "avec au moins un voisin trop proche")


if __name__ == "__main__":
    from labo.sim2.mesurees import dossier as par_defaut

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("action", choices=("telecharger", "nettoyer", "fiches"))
    p.add_argument("--brut", type=Path)
    p.add_argument("--dossier", type=Path, default=par_defaut())
    p.add_argument("--fils", type=int, default=4)
    a = p.parse_args()
    d = a.dossier.expanduser()
    {"telecharger": lambda: telecharger(d, a.fils), "nettoyer": lambda: nettoyer(a.brut, d), "fiches": lambda: ecrire_fiches(d)}[a.action]()
