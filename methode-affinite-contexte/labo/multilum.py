"""E240 : de vraies scènes sous vingt-cinq éclairages, avec leurs matières par pixel (Murmann et al., ICCV 2019), au format des lectures de `labo.lampes`.

    python -m labo.multilum preparer <archive.zip> <sortie> [--fils 12]
        Une lecture `<sortie>/lampes/<scene>.npz` par scène : `i0` l'image de base (quantile bas des vingt-cinq photos, sans reflet), `i1` à `i25` les photos telles quelles, `m` les morceaux d'un seul tenant,
        `classes` la classe de chaque morceau. Puis `<sortie>/liste.json`. Reprenable.
    python -m labo.multilum planche <sortie> <planche.jpg> [--n 6]

Données : https://projects.csail.mit.edu/illumination/, CC BY 4.0. Un millier de pièces de maisons, photographiées avec un flash tourné vers vingt-cinq directions. Les étiquettes sont des classes dessinées par des annotateurs
(tissu, bois, métal...), pas des matières au sens de P1. On n'en tire donc que deux faits : un morceau d'un seul tenant est une même matière, deux morceaux de classes différentes en sont deux. Deux morceaux de
la même classe ne disent rien. Les bords dessinés sont larges : ils sont rognés de quelques pixels.

Pourquoi : nos têtes n'ont vu plusieurs lampes que sur des scènes simulées et des tissus à plat, et elles rapprochent deux à quatre fois trop les vraies matières (E237). Ici les lampes, les reflets, la poussière et l'usure sont vrais.
"""

import argparse
import io
import json
import urllib.request
import zipfile
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from PIL import Image

from labo.robocloth import LINEAIRE

URL = "http://data.csail.mit.edu/multilum"
SOURCES = 25
INCONNUES = (0,)  # rien de dessiné
ROGNE = 3         # pixels retirés de chaque côté d'un bord dessiné
PART = 0.002      # un morceau plus petit que cette part de l'image est ignoré


def morceaux(carte):
    """(numéro de morceau par pixel, classe de chaque morceau) : des régions d'un seul tenant et d'une seule classe, bords rognés."""
    from scipy import ndimage

    m, classes = np.zeros(carte.shape, np.uint16), [0]
    n = 2 * ROGNE + 1
    uni = ndimage.minimum_filter(carte, n) == ndimage.maximum_filter(carte, n)
    for c in np.unique(carte):
        if c in INCONNUES:
            continue
        r, k = ndimage.label((carte == c) & uni)
        t = np.bincount(r.ravel(), minlength=k + 1)
        for j in np.flatnonzero(t >= PART * carte.size):
            if j:
                m[r == j] = len(classes)
                classes.append(3000 + int(c))
    return m, classes


def base(photos):
    """Une image sans reflet ni ombre forte : chaque photo ramenée à la même clarté médiane, puis le quantile 0,4 par pixel. `photos` [L, H, W, 3] uint8."""
    x = LINEAIRE[photos]
    x = x * (np.median(x.mean(-1)) / np.maximum(np.median(x.mean(-1), axis=(1, 2)), 1e-4))[:, None, None, None].clip(0.3, 3)
    ordre = np.argsort(x.mean(-1), 0)[round(0.4 * (len(x) - 1))]
    b = np.take_along_axis(x, ordre[None, ..., None], 0)[0]
    b = np.clip(b * 0.9 / max(float(np.quantile(b, 0.99)), 1e-3), 0, 1)
    return np.round(255 * np.where(b <= 0.0031308, 12.92 * b, 1.055 * b ** (1 / 2.4) - 0.055)).astype(np.uint8)


def une(scene, archive, sortie):
    f = sortie / "lampes" / f"{scene.replace('_', '-')}_0.npz"  # avant le dernier « _ » : la scène, comme dans les lots simulés
    if f.exists():
        return scene, None
    try:
        with urllib.request.urlopen(f"{URL}/{scene}/materials_mip2.png", timeout=60) as r:
            carte = np.asarray(Image.open(io.BytesIO(r.read()))).astype(np.int32)
        with zipfile.ZipFile(archive) as z:
            octets = [z.read(f"{scene}/dir_{j}_mip2.jpg") for j in range(SOURCES)]
        photos = np.stack([np.asarray(Image.open(io.BytesIO(o)).convert("RGB")) for o in octets])
        if carte.shape != photos.shape[1:3]:
            carte = np.asarray(Image.fromarray(carte.astype(np.uint8)).resize(photos.shape[2:0:-1], Image.NEAREST)).astype(np.int32)
        m, classes = morceaux(carte)
        b = io.BytesIO()
        Image.fromarray(base(photos)).save(b, "JPEG", quality=95, subsampling=0)
        p = f.with_suffix(".tmp.npz")
        np.savez(p, i0=np.frombuffer(b.getvalue(), np.uint8), m=m, classes=np.array(classes), pas=np.float32(0), **{f"i{j + 1}": np.frombuffer(o, np.uint8) for j, o in enumerate(octets)})
        p.replace(f)
        return scene, None
    except Exception as e:  # une scène de moins ne bloque pas les autres
        return scene, f"{type(e).__name__} {e}"


def lister(sortie):
    L = []
    for f in sorted((sortie / "lampes").glob("*.npz")):
        if f.name.endswith(".tmp.npz"):
            continue
        with np.load(f) as z:
            n, c = np.bincount(z["m"].ravel())[1:], z["classes"]
        L.append({"id": f.stem, "fichier": str(f), "matieres": len(set(c[1:].tolist())), "pixels": int(n.sum()), "metaux": []})
    (sortie / "liste.json").write_text(json.dumps(L), encoding="utf-8")
    print(len(L), "scènes,", sum(x["matieres"] > 1 for x in L), "à plusieurs classes", flush=True)


def planche(sortie, image, n=6):
    L, lignes = sorted((sortie / "lampes").glob("*.npz")), []
    alea = np.random.default_rng(0)
    teintes = alea.integers(40, 255, (4000, 3)).astype(np.uint8)
    for f in [L[i] for i in alea.choice(len(L), min(n, len(L)), replace=False)]:
        with np.load(f) as z:
            ims = [np.asarray(Image.open(io.BytesIO(z[k].tobytes())).resize((450, 300))) for k in ("i0", "i3", "i9", "i20")]
            c = np.where(z["m"] > 0, z["classes"][z["m"]], 0)
        ims.append(np.asarray(Image.fromarray(np.where(c[..., None] > 0, teintes[c % 4000], 0).astype(np.uint8)).resize((450, 300), Image.NEAREST)))
        lignes.append(np.concatenate(ims, 1))
    Image.fromarray(np.concatenate(lignes)).save(image, quality=88)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="faire", required=True)
    a = s.add_parser("preparer")
    a.add_argument("archive", type=Path)
    a.add_argument("sortie", type=Path)
    a.add_argument("--fils", type=int, default=12)
    b = s.add_parser("planche")
    b.add_argument("sortie", type=Path)
    b.add_argument("image", type=Path)
    b.add_argument("--n", type=int, default=6)
    a = p.parse_args()
    if a.faire == "planche":
        return planche(a.sortie, a.image, a.n)
    (a.sortie / "lampes").mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(a.archive) as z:
        scenes = sorted({n.split("/")[0] for n in z.namelist() if n.endswith("_mip2.jpg")})
    with ProcessPoolExecutor(a.fils) as ex:
        for i, (nom, erreur) in enumerate(ex.map(partial(une, archive=a.archive, sortie=a.sortie), scenes), 1):
            if erreur or i % 50 == 0:
                print(i, "sur", len(scenes), nom, erreur or "", flush=True)
    lister(a.sortie)


if __name__ == "__main__":
    main()
