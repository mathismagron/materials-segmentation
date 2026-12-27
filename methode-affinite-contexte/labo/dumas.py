"""E107 : DuMaS (Guerrero-Viu et al., SIGGRAPH Asia 2025), images de synthèse réalistes où chaque matière est étiquetée par pixel, au format de `labo.tete_visuelle apprendre --plus`.

    python -m labo.dumas <sortie> [--images 8000] [--validation 400] [--fils 24]

Données : https://github.com/juliagviu/finegrained_mat_selection, licence « Adobe Research » (recherche non commerciale). L'archive fait 62 Go : seules les images tirées sont lues,
par morceaux. Un morceau est une matière de base (`BRDF_ID`), sa classe est la texture (`SVBRDF_ID`) qui la contient : deux points d'une même matière de base disent « même », deux
textures disent « autre », et deux matières de base mêlées dans un même motif ne disent rien. Deux tissus différents d'une image sont donc deux matières, ce que DMS ne dit jamais.
Six des 98 décors sont gardés pour la validation. Reprenable.
"""

import argparse
import io
import json
import random
import re
import struct
import tempfile
import urllib.request
import zipfile
import zlib
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import numpy as np
from PIL import Image

URL = "https://prafulls.s3.us-west-2.amazonaws.com/public_read/DuMaS/DuMaS_train.zip"
DECORS_VALIDATION = 6
PART_MATIERE = 0.004  # une matière plus petite que cette part de l'image est ignorée


def morceau(debut, taille):
    demande = urllib.request.Request(URL, headers={"Range": f"bytes={debut}-{debut + taille - 1}"})
    for essai in range(4):
        try:
            with urllib.request.urlopen(demande, timeout=60) as r:
                return r.read()
        except OSError:
            if essai == 3:
                raise


class Distant(io.RawIOBase):
    """Juste assez d'un fichier pour que `zipfile` lise l'index."""

    def __init__(self):
        with urllib.request.urlopen(urllib.request.Request(URL, method="HEAD"), timeout=60) as r:
            self.n = int(r.headers["Content-Length"])
        self.p, self.lu = 0, (0, b"")

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.p

    def seek(self, o, w=0):
        self.p = {0: o, 1: self.p + o, 2: self.n + o}[w]
        return self.p

    def read(self, n=-1):
        n = self.n - self.p if n < 0 else min(n, self.n - self.p)
        if n <= 0:
            return b""
        a, b = self.lu
        if not a <= self.p <= self.p + n <= a + len(b):
            self.lu = a, b = self.p, morceau(self.p, min(max(n, 1 << 16), self.n - self.p))
        o = b[self.p - a:self.p - a + n]
        self.p += n
        return o


def convertir(rgb, ids, textures):
    """Image linéaire et numéros de matière de base et de texture en photo 8 bits, carte de morceaux 1... (0 : ignoré) et classe de chaque morceau."""
    lum = rgb.mean(-1)
    expo = 0.9 / max(float(np.quantile(lum, 0.97)), 1e-6)
    x = np.clip(rgb * expo, 0, 1)
    x = np.where(x <= 0.0031308, 12.92 * x, 1.055 * x ** (1 / 2.4) - 0.055)
    v, inverse, compte = np.unique(ids, return_inverse=True, return_counts=True)
    inverse, plat = inverse.reshape(-1), textures.reshape(-1)
    premier = np.zeros(len(v), np.int64)
    premier[inverse[::-1]] = np.arange(ids.size)[::-1]
    garde = (compte >= PART_MATIERE * ids.size) & (v > 0) & (plat[premier] > 0)
    carte = np.where(garde, np.cumsum(garde), 0)[inverse].reshape(ids.shape).astype(np.uint16)
    return np.round(x * 255).astype(np.uint8), carte, [0, *(1000 + int(i) for i in plat[premier[garde]])]


def prendre(sortie, entree):
    nom, debut, taille, methode = entree
    court = re.sub(r"_hiermatid\.exr$", "", Path(nom).name)
    photo, carte_f, fiche = sortie / "photos" / f"{court}.jpg", sortie / "morceaux" / f"{court}.png", sortie / "fiches" / f"{court}.json"
    if fiche.exists():
        return json.loads(fiche.read_text())
    import OpenEXR

    octets = morceau(debut, taille + 30 + len(nom) + 200)  # en-tête local, puis données
    n, m = struct.unpack("<HH", octets[26:30])
    corps = octets[30 + n + m:30 + n + m + taille]
    assert len(corps) == taille, nom
    with tempfile.NamedTemporaryFile(suffix=".exr", dir=sortie) as f:
        f.write(corps if methode == 0 else zlib.decompress(corps, -15))
        f.flush()
        c = OpenEXR.File(f.name).channels()
        rgb, ids, textures = np.array(c["RGB"].pixels, np.float32), np.array(c["BRDF_ID"].pixels), np.array(c["SVBRDF_ID"].pixels)
    rgb, carte, classes = convertir(np.nan_to_num(rgb), ids, textures)
    Image.fromarray(rgb).save(photo, quality=95)
    Image.fromarray(carte).save(carte_f)
    x = {"id": court, "classes": classes, "dossier": str(sortie), "matieres": len(set(classes[1:])), "objet": False}
    fiche.write_text(json.dumps(x))
    return x


def choisir(index, images, validation, graine=1):
    """Autant d'images par décor et par graine de matières. Rend (apprentissage, validation), décors séparés."""
    par = {}
    for x in index:
        g, d = re.search(r"seed(\d+)_scene(\d+)_", x[0]).groups()
        par.setdefault(d, []).append(x)
    h = random.Random(f"dumas {graine}")
    decors = sorted(par, key=int)
    h.shuffle(decors)
    sorties = []
    for ds, n in ((decors[DECORS_VALIDATION:], images), (decors[:DECORS_VALIDATION], validation)):
        sorties.append([x for d in ds for x in h.sample(sorted(par[d]), min(len(par[d]), -(-n // len(ds))))][:n])
    return sorties


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sortie", type=Path)
    p.add_argument("--images", type=int, default=8000)
    p.add_argument("--validation", type=int, default=400)
    p.add_argument("--fils", type=int, default=24)
    a = p.parse_args()
    for d in ("photos", "morceaux", "fiches"):
        (a.sortie / d).mkdir(parents=True, exist_ok=True)
    index = [(i.filename, i.header_offset, i.compress_size, i.compress_type) for i in zipfile.ZipFile(Distant()).infolist() if i.filename.endswith(".exr")]
    ecole, controle = choisir(index, a.images, a.validation)
    with ProcessPoolExecutor(a.fils) as ex:
        for nom, liste in (("validation.json", controle), ("liste.json", ecole)):
            L = [x for x in ex.map(partial(prendre, a.sortie), liste, chunksize=4) if x["matieres"]]
            (a.sortie / nom).write_text(json.dumps(L))
            print(nom, len(L), "images,", round(float(np.mean([x["matieres"] for x in L])), 1), "matières en moyenne", flush=True)


if __name__ == "__main__":
    principal()
