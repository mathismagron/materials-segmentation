"""Reproduit la réduction d4 de matseg.spheres sans dépendre de l'autre branche Git."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import OpenEXR
from PIL import Image
from huggingface_hub import hf_hub_download

from donnees import commun
from recuperer_poids import DEPOT, verifier

REVISION = "f992e9943dc04357f55fa4117e4117cb4c908a3f"
SPHERES = {
    "lambertian": "3fa7da8079dbf7954b3d634364a8c2295e0b86c886faa090a0f8c2d438e66d40",
    "specular": "91f76b9c2699f5f2abe137b8bedcbdebecf10ef0453c6cb334a033739c610596",
}


def reduire(x):
    h, w = x.shape[0] // 4, x.shape[1] // 4
    blocs = x[:4*h, :4*w].astype(np.float32).reshape(h, 4, w, 4, *x.shape[2:])
    return blocs.mean(axis=(1, 3))


def preparer_vue(d1: Path, vue: int, cible: Path):
    nom = f"view_{vue:02d}"
    with Image.open(d1 / "masks" / f"{nom}.png") as im:
        masque = np.asarray(im.convert("L")) > 127
    y, x = np.nonzero(masque)
    x0, y0 = (max(int(c.min()) - 64, 0) // 4 * 4 for c in (x, y))
    cadre = np.s_[y0:int(y.max())+65, x0:int(x.max())+65]

    def lire(chemin):
        with OpenEXR.File(str(chemin)) as f:
            return reduire(f.channels()["RGB"].pixels[cadre])

    with ThreadPoolExecutor(4) as pool:
        images = np.stack(list(pool.map(lire, (d1 / "images" / nom / f"lighting_{i:02d}.exr" for i in range(30)))))
    noire = lire(d1 / "dark" / f"{nom}.exr")
    tmp = cible.with_suffix(".tmp.npz")
    np.savez(tmp, images=images.astype(np.float16), noire=noire.astype(np.float16),
             masque=reduire(masque[cadre]) > 0.5, origine=np.array([x0, y0]) // 4)
    tmp.replace(cible)


def main():
    racine = commun.racine()
    for cas, sha in SPHERES.items():
        cle = f"martine/calibration/spheres/{cas}"
        if not commun.present(cle, racine / cle / "sphere.json"):
            archive = Path(hf_hub_download(DEPOT, cle + ".tar", repo_type="dataset", revision=REVISION,
                                           local_dir=racine / ".donnees" / "hybride"))
            verifier(archive, sha)
            commun.extraire(archive, racine / "martine", cle, dict(
                type="huggingface", depot=DEPOT, commit=REVISION, chemin=cle + ".tar", sha256=sha))
        dossier = racine / "derived" / "spheres" / f"{cas}_d4"
        dossier.mkdir(parents=True, exist_ok=True)
        for vue in range(20):
            cible = dossier / f"vue_{vue:02d}.npz"
            if not cible.exists():
                preparer_vue(racine / cle / "d1", vue, cible)
            with np.load(cible) as z:
                if z["images"].shape != (30, *z["masque"].shape, 3) or not z["masque"].any():
                    raise ValueError(f"Vue incomplète {cible}")
        print(f"{cas} — 20 vues prêtes")


if __name__ == "__main__":
    main()
