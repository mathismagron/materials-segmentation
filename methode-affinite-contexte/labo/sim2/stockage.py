"""Garder les mesures brutes d'une scène, avant tout descripteur, pour pouvoir changer de mesures ou de réseau sans refaire la lumière.

Une mesure du capteur a un bruit connu, de variance a + b I. On la garde donc sur l'échelle où ce bruit vaut toujours 1 (racine carrée), arrondie au bruit près, puis sans perte (zstd) :
l'arrondi ajoute 4 % au bruit, et la place tombe à environ un octet par nombre. Ce que l'extraction calcule (points, normales, ombres, rebonds) est gardé aussi.
"""

import io
import json

import numpy as np
import torch

from affinite_contexte.calibration import echelle_rvb
from affinite_contexte.descripteurs import Lot

A, B = 1e-8, 2e-5  # bruit de référence du capteur de MARTINE, en unités de l'image


def coder(x, pas=0.5):
    """Racine stabilisée : un pas vaut `pas` écart-type du bruit."""
    y = 2 / B * (torch.sqrt((B * x.clamp_min(0) + A)) - A**0.5)
    return torch.round(y / pas).clamp(0, 65535).to(torch.int32).cpu().numpy().astype(np.uint16)


def decoder(y, pas=0.5):
    z = torch.as_tensor(y.astype(np.float32)) * pas * B / 2 + A**0.5
    return ((z * z - A) / B).clamp_min(0)


def _bits(x):
    return np.packbits(x.cpu().numpy().reshape(-1))


def _emballer(d, niveau=6):
    import zstandard

    t = io.BytesIO()
    np.savez(t, **d)
    return zstandard.ZstdCompressor(level=niveau, threads=4).compress(t.getvalue())


def _delta(x):
    """Octets forts et faibles séparés, après différence le long des pixels : se comprime mieux."""
    d = np.diff(x.astype(np.int32), axis=0, prepend=0)
    z = ((d << 1) ^ (d >> 31)).astype(np.uint16)
    return np.stack([z >> 8, z & 255]).astype(np.uint8)


def _entier(z):
    z = (z[0].astype(np.int64) << 8) | z[1]
    d = (z >> 1) ^ -(z & 1)
    return (np.cumsum(d, 0) & 0xFFFF).astype(np.uint16)


def ecrire(chemin, lot, e, desc):
    """Un lot et ses étiquettes. Rend le nombre d'octets."""
    k = np.asarray(echelle_rvb(), np.float32)  # des unités de l'image à celles du capteur, où le bruit est connu
    vu = lot.oka.any(-1)
    d = {"forme": np.array([lot.H, lot.W, lot.q, len(lot.mu), len(lot.C)]), "pas": np.array(lot.pas), "px": lot.px.cpu().numpy().astype(np.int32), "Y": _delta(coder(lot.Y * torch.as_tensor(k, device=lot.Y.device))),
         "ok": _bits(lot.ok), "vu": _bits(vu), "Ya": _delta(coder(lot.Ya[vu] * torch.as_tensor(k, device=lot.Y.device))), "oka": _bits(lot.oka[vu]), "P": (lot.P * 100).round().cpu().numpy().astype(np.int16),
         "N": (lot.Ng * 32000).round().cpu().numpy().astype(np.int16), "rep": lot.rep.cpu().numpy().astype(np.int32), "cases": lot.cases.cpu().numpy().astype(np.int32), "recu": lot.recu.half().cpu().numpy(),
         "ferme": lot.ferme.half().cpu().numpy(), "touchees": lot.touchees.cpu().numpy().astype(np.int32), "e": e.cpu().numpy().astype(np.int8),
         **{c: getattr(lot, c).cpu().numpy() for c in ("C", "Lp", "La", "mu", "I0", "axes")}, "desc": np.array(json.dumps({c: desc[c] for c in ("graine_usine", "famille", "source") if c in desc}))}
    b = _emballer(d)
    with open(chemin, "wb") as f:
        f.write(b)
    return len(b)


def lire(chemin, dev="cpu"):
    """Le lot tel que `descripteurs` l'attend, et les étiquettes."""
    import zstandard

    with open(chemin, "rb") as f, np.load(io.BytesIO(zstandard.ZstdDecompressor().decompress(f.read())), allow_pickle=False) as z:
        d = {k: z[k] for k in z.files}
    H, W, q, L, V = (int(x) for x in d["forme"])
    t = lambda x, g=torch.float32: torch.as_tensor(x, device=dev).to(g)
    k = t(np.asarray(echelle_rvb(), np.float32))
    px = d["px"].astype(np.int64)
    code = (px // (W * q) // q) * W + px % (W * q) // q
    grille, cellule = np.unique(code, return_inverse=True)
    Nc = len(grille)
    deplier = lambda x, forme: torch.as_tensor(np.unpackbits(x, count=int(np.prod(forme))).reshape(forme).astype(bool), device=dev)
    vu = deplier(d["vu"], (Nc, V - 1))
    Ya, oka = torch.zeros(Nc, V - 1, L, 3, device=dev), torch.zeros(Nc, V - 1, L, dtype=torch.bool, device=dev)
    n = int(vu.sum())
    if n:
        Ya[vu], oka[vu] = decoder(_entier(d["Ya"])).to(dev) / k, deplier(d["oka"], (n, L))
    return Lot(H=H, W=W, q=q, pas=float(d["pas"]), px=t(px, torch.long), cellule=t(cellule.reshape(-1), torch.long), grille=t(grille, torch.long), rep=t(d["rep"], torch.long), P=t(d["P"]) / 100, Ng=t(d["N"]) / 32000,
               Y=decoder(_entier(d["Y"])).to(dev) / k, ok=deplier(d["ok"], (len(px), L)), Ya=Ya, oka=oka, cases=t(d["cases"], torch.long), recu=t(d["recu"]), ferme=t(d["ferme"]),
               touchees=t(d["touchees"], torch.long), **{c: t(d[c]) for c in ("C", "Lp", "La", "mu", "I0", "axes")}), t(d["e"], torch.long)


# ------------------------------------------------------------------------------------------------ lectures d'entraînement tassées

ARRONDIS = ("x", "plus", "relief")  # descripteurs : 7 bits de mantisse suffisent (écart relatif sous 0,4 %). Les points et les normales restent exacts


def tasser(d):
    """Une lecture dont les tableaux float16 sont rangés octet par octet puis passés à zstd : environ 39 % de la place."""
    import zstandard

    z, s = zstandard.ZstdCompressor(level=1), dict(d)
    for c, v in d.items():
        if torch.is_tensor(v) and v.dtype == torch.float16:
            u = np.ascontiguousarray(v.numpy()).reshape(-1).view(np.uint16)
            if c in ARRONDIS:
                u = np.where((u & 0x7FFF) < 0x7BF8, (u + np.uint16(4)) & np.uint16(0xFFF8), u)
            octets = np.ascontiguousarray(u.view(np.uint8).reshape(-1, 2).T)
            paquet = torch.frombuffer(bytearray(z.compress(octets.tobytes())), dtype=torch.uint8)  # un `bytes` serait gonflé de moitié par `torch.save`
            s[c] = {"zstd16": paquet, "forme": tuple(v.shape)}
        elif c == "jet":
            s[c] = {"zstd8": torch.frombuffer(bytearray(z.compress(np.ascontiguousarray(v.numpy()).tobytes())), dtype=torch.uint8), "forme": tuple(v.shape)}
    return s


def lire_lecture(chemin):
    """Une lecture, tassée ou non."""
    d = torch.load(chemin, weights_only=False)
    for c, v in d.items():
        if isinstance(v, dict) and "zstd16" in v:
            import zstandard

            o = np.frombuffer(zstandard.ZstdDecompressor().decompress(v["zstd16"].numpy()), np.uint8).reshape(2, -1)
            d[c] = torch.from_numpy(np.ascontiguousarray(o.T).view(np.float16).reshape(v["forme"]))
        elif isinstance(v, dict) and "zstd8" in v:
            import zstandard

            d[c] = torch.from_numpy(np.frombuffer(zstandard.ZstdDecompressor().decompress(v["zstd8"].numpy()), np.int8).reshape(v["forme"]).copy())
    return d
