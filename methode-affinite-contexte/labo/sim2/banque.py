"""Banque de tuiles prêtes à tracer : les canaux que lit le traceur, et ce que l'image en montre à chaque taille de pixel.

python -m labo.sim2.banque <racine> [--coeurs 14]
Écrit `<racine>/banque/<origine>-<nom>-<graine>.npy` (float16 [n, n, 8]) et `<racine>/banque/fiches.json`. Tout se refait à l'identique depuis le code et les textures : ce n'est qu'un cache.
"""

import argparse
import json
import os
import zlib
from collections import OrderedDict
from pathlib import Path

import numpy as np

VARIANTES = 16          # tirages par famille fabriquée. Un zoom, une rotation et un décalage continus s'y ajoutent dans chaque scène
PAS = (0.1, 0.15, 0.22, 0.32, 0.47, 0.7)  # mm par pixel
RACINE = Path(os.environ.get("SIM2", Path.home() / "s"))


def nom(ref):
    return f"{ref[0]}-{ref[1]}-{ref[2]}"


def paquet(t):
    """[n, n, 8] : pente en u, pente en v, log de la rugosité, log de F0, log de la couleur (creux compris), log du poids du halo. Pentes d'une spline cubique, comme l'interpolation de Blender."""
    n = next(x for x in (t.h, t.r, t.c, t.s, t.w) if x is not None).shape[0]
    x = np.zeros((n, n, 8), np.float32)
    if t.h is not None:
        p = t.cote / n
        lisse = lambda y, a: (np.roll(y, 1, a) + 4 * y + np.roll(y, -1, a)) / 6
        x[..., 0] = lisse((np.roll(t.h, -1, 1) - np.roll(t.h, 1, 1)) / (2 * p), 0)
        x[..., 1] = lisse((np.roll(t.h, -1, 0) - np.roll(t.h, 1, 0)) / (2 * p), 1)
        if t.creux and t.genre == "relief":
            x[..., 4:7] += creuser(t)
    if t.r is not None:
        x[..., 2] = t.r
    if t.s is not None:
        x[..., 3] = t.s
    if t.c is not None:
        x[..., 4:7] += t.c
    if t.w is not None:
        x[..., 7] = t.w
    return x


def creuser(t):
    """Creux de la trame plus sombres, en logarithme de couleur [n, n, 1]."""
    a, b = np.quantile(t.h[::2, ::2], [0.02, 0.98])
    return np.log(1 - t.creux * (1 - np.clip((t.h - a) / max(b - a, 1e-9), 0, 1)))[..., None].astype(np.float32)


def references():
    from labo.sim2.etats import NOMS as ETATS
    from labo.sim2.etats import NOMS as ETATS
    from labo.sim2.reliefs import NOMS
    from labo.sim2.textures import noms

    return [("relief", k, g) for k in NOMS for g in range(VARIANTES)] + [("etat", k, g) for k in ETATS for g in range(VARIANTES)] + [("etat", k, g) for k in ETATS for g in range(VARIANTES)] + [("texture", k, 0) for k in noms()]


def _un(ref):
    from labo.sim2.matieres import _tuile
    from labo.sim2.tuile import fiche

    f = RACINE / "banque" / f"{nom(ref)}.npy"
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        t = _tuile.__wrapped__(*ref)
        if not f.exists():
            np.save(f.with_suffix(".tmp.npy"), paquet(t).astype(np.float16))
            os.replace(f.with_suffix(".tmp.npy"), f)
        d = {"cote": t.cote, "famille": t.famille, "genre": t.genre, "periode": t.periode, "vue": [], "fin": [], "couleur": [], "brillance": [],
             "r_moyen": float(t.r.mean()) if t.r is not None else 0.0, "s_moyen": float(t.s.mean()) if t.s is not None else 0.0}
        for p in PAS:
            q = fiche(t, p)
            d["vue"].append(q.get("pente_vue", 0.0)), d["fin"].append(max(0.0, q.get("pente", 0.0) ** 2 - q.get("pente_vue", 0.0) ** 2))
            d["couleur"].append(q.get("couleur_vue", 0.0)), d["brillance"].append(q.get("brillance_vue", 0.0))
        return nom(ref), d
    except Exception as e:
        return nom(ref), {"echec": repr(e)}


def _images(chemin):
    """Images de couleur d'un modèle GLB."""
    import io
    import struct

    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    with open(chemin, "rb") as f:
        f.read(12)
        n, _ = struct.unpack("<II", f.read(8))
        j = json.loads(f.read(n))
        f.read(8)
        d = f.tell()
        for m in j.get("materials", []):
            t = m.get("pbrMetallicRoughness", {}).get("baseColorTexture")
            if t is None or m.get("alphaMode") == "BLEND":
                continue
            i = j["images"][j["textures"][t["index"]].get("source", 0)]
            if "bufferView" in i:
                b = j["bufferViews"][i["bufferView"]]
                f.seek(d + b.get("byteOffset", 0))
                yield Image.open(io.BytesIO(f.read(b["byteLength"])))


def _imprime(x):
    """Le morceau le plus varié des images d'un modèle, rendu périodique par symétrie. Rien si elles sont unies ou trop sombres."""
    from PIL import Image

    uid, chemin = x
    f, h = RACINE / "banque" / f"imprime-{uid}-0.npy", np.random.default_rng(zlib.crc32(uid.encode()))
    try:
        mieux = (0.6, None)
        for im in _images(chemin):
            if min(im.size) < 256:
                continue
            im = im.convert("RGB")
            im.thumbnail((2048, 2048))
            y = (np.asarray(im, np.float32) / 255) ** 2.2
            c = min(512, *y.shape[:2])
            for _ in range(12):
                a, b = h.integers(0, y.shape[0] - c + 1), h.integers(0, y.shape[1] - c + 1)
                z = y[a:a + c, b:b + c].clip(0.012, 0.92)
                l = np.log(z[::4, ::4]).reshape(-1, 3)
                lum = l.mean(1)
                plat = (np.abs(np.diff(lum.reshape(-(-c // 4), -1), axis=0)) < 1e-3).mean()
                note = min(lum.std(), 0.8) + 1.5 * min((l - lum[:, None]).std(), 0.6) - 0.5 * (lum < np.log(0.02)).mean() - 0.5 * (plat > 0.6)
                if note > mieux[0]:
                    mieux = (note, z)
        if mieux[1] is None:
            return None
        z = np.concatenate([mieux[1], mieux[1][::-1]])
        z = np.concatenate([z, z[:, ::-1]], 1)
        z = np.log(np.stack([np.asarray(Image.fromarray(z[..., k]).resize((512, 512), Image.BOX)) for k in range(3)], -1))
        m = z.reshape(-1, 3).mean(0)
        p = np.zeros((512, 512, 8), np.float16)
        p[..., 4:7] = z - m
        np.save(f, p)
        return nom(("imprime", uid, 0)), {"cote": 100.0, "famille": "imprimé", "genre": "imprime", "moyenne": np.exp(m).tolist()}
    except Exception:
        return None


def imprimes():
    """Références des motifs de couleur disponibles, triées."""
    if Fiches.table is None:
        Fiches.table = json.loads((RACINE / "banque" / "fiches.json").read_text(encoding="utf-8"))
    if Fiches.motifs is None:
        Fiches.motifs = sorted(("imprime", k.split("-")[1], 0) for k, d in Fiches.table.items() if d.get("genre") == "imprime")
    return Fiches.motifs


class Fiches:
    """Mesures des tuiles, lues une fois."""

    table = motifs = None

    @classmethod
    def lire(cls, ref, quoi, pas=None):
        if cls.table is None:
            f = RACINE / "banque" / "fiches.json"
            cls.table = json.loads(f.read_text(encoding="utf-8")) if f.exists() or not os.environ.get("BANQUE_PARESSEUSE") else {}
        if nom(ref) not in cls.table and os.environ.get("BANQUE_PARESSEUSE"):  # une tuile à la fois, quand la banque entière n'est pas utile (jumeaux)
            cls.table[nom(ref)] = _un(tuple(ref))[1]
            assert "echec" not in cls.table[nom(ref)], cls.table[nom(ref)]
        d = cls.table[nom(ref)]
        return d[quoi] if pas is None else float(np.interp(np.log(pas), np.log(PAS), d[quoi]))


class SurGPU:
    """Tuiles gardées en mémoire du GPU, les plus anciennes sorties d'abord."""

    def __init__(self, octets=9e9):
        self.d, self.max, self.total = OrderedDict(), octets, 0

    def __call__(self, ref):
        import torch

        k = nom(ref)
        if os.environ.get("BANQUE_PARESSEUSE") and not (RACINE / "banque" / f"{k}.npy").exists():
            _un(tuple(ref))
        if k in self.d:
            self.d.move_to_end(k)
            return self.d[k]
        x = torch.as_tensor(np.load(RACINE / "banque" / f"{k}.npy")).to("cuda")
        self.d[k], self.total = x, self.total + x.numel() * 2
        while self.total > self.max:
            _, y = self.d.popitem(last=False)
            self.total -= y.numel() * 2
        return x


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--coeurs", type=int, default=14)
    p.add_argument("--imprimes", type=int, default=0, help="ajoute seulement des motifs tirés des images des modèles libres")
    a = p.parse_args()
    from concurrent.futures import ProcessPoolExecutor

    (RACINE / "banque").mkdir(parents=True, exist_ok=True)
    if a.imprimes:
        T = json.loads((RACINE / "banque" / "fiches.json").read_text(encoding="utf-8"))
        g = json.loads((RACINE / "glb/modeles.json").read_text(encoding="utf-8"))
        with ProcessPoolExecutor(a.coeurs) as ex:
            r = [x for x in ex.map(_imprime, [(u, RACINE / "glb" / m["chemin"]) for u, m in sorted(g.items()) if not u.startswith("f")][: 4 * a.imprimes], chunksize=8) if x][: a.imprimes]
        T.update(r)
        (RACINE / "banque" / "fiches.json").write_text(json.dumps(T), encoding="utf-8")
        raise SystemExit(f"{len(r)} motifs")
    f = RACINE / "banque" / "fiches.json"
    avant = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    with ProcessPoolExecutor(a.coeurs) as ex:
        T = avant | dict(ex.map(_un, [r for r in references() if nom(r) not in avant], chunksize=4))
    rates = {k: v for k, v in T.items() if "echec" in v}
    (RACINE / "banque" / "fiches.json").write_text(json.dumps({k: v for k, v in T.items() if k not in rates}), encoding="utf-8")
    print(len(T) - len(rates), "tuiles", len(rates), "échecs", list(rates.items())[:3])
