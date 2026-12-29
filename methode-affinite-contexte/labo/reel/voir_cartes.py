"""Planche : photo sous une lampe, vérité, puis une carte par essai. Une matière garde la couleur de la vérité qu'elle recouvre le plus, un groupe en trop prend une teinte grise.

    python -m labo.reel.voir_cartes <image.jpg> <objet> <pose,pose,...> <nom>=<dossier 3d> [...] [--photos ~/s/photos] [--largeur 420]

`sneakers` : seules les poses qui montrent surtout la zone de réglage sont permises, et la vérité de l'autre côté est effacée.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from labo.reel.noter import ICI

TEINTES = [(230, 60, 60), (60, 180, 75), (70, 110, 255), (255, 200, 40), (190, 80, 210), (60, 210, 220), (250, 140, 40), (150, 100, 60), (255, 170, 200), (150, 220, 130), (120, 90, 200), (0, 120, 120), (200, 200, 120), (240, 240, 240)]


def peindre(e, vrai):
    """Couleurs [H, W, 3]. `e` : groupes (0 dehors). Chaque groupe prend la teinte de sa matière principale si c'est aussi son plus gros groupe, sinon un gris propre."""
    im, pris = np.full((*e.shape, 3), 30, np.uint8), {}
    ks = sorted(np.unique(e[e > 0]), key=lambda k: -(e == k).sum())
    for n, k in enumerate(ks):
        m = np.bincount(vrai[(e == k) & (vrai > 0) & (vrai < 255)], minlength=2)
        c = int(m.argmax()) if m.sum() else 0
        if c and c not in pris:
            pris[c] = k
            im[e == k] = TEINTES[(c - 1) % len(TEINTES)]
        else:
            im[e == k] = [90 + 23 * (n % 6)] * 3
    return im


def principal():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("image", type=Path)
    p.add_argument("objet")
    p.add_argument("poses")
    p.add_argument("cartes", nargs="+")
    p.add_argument("--photos", type=Path, default=Path.home() / "s/photos")
    p.add_argument("--rasters", type=Path, default=Path.home() / "s/e102/refs")
    p.add_argument("--largeur", type=int, default=420)
    a = p.parse_args()
    import torch

    from labo.reel.cotes import verite_de
    from labo.reel.zones import cote

    r = json.loads((ICI / "poses.json").read_text(encoding="utf-8"))["objets"].get(a.objet, {"tier": "d8"})
    lignes = []
    for k in (int(x) for x in a.poses.split(",")):
        cas = f"{a.objet}_{r['tier']}_p{k:02d}_v8"
        d = torch.load(a.rasters / f"{cas}__0.pt", weights_only=False)
        h, w, q = (int(v) for v in d["place"]["forme"])
        cel = np.sort(np.asarray(d["place"]["cellules"], np.int64))
        e, noms = verite_de(cas, d)
        e = np.where(e > 0, e, 0)
        if a.objet == "sneakers":
            z = cote(d["P"].float().numpy())
            assert (z == -1).mean() > 0.6, f"pose {k} : {100 * (z == -1).mean():.0f} % de zone de réglage seulement"
            e = np.where(z == -1, e, 0)
        g = np.zeros(h * w, int)
        g[cel] = e
        v = g.reshape(h, w)
        dehors = np.ones(h * w, bool)
        dehors[cel] = False
        im = [np.asarray(Image.open(a.photos / f"{cas}__0_l1.png").convert("RGB").resize((w, h), Image.BOX)), peindre(v, v)]
        for x in a.cartes:
            t = np.zeros(h * w, int)
            with np.load(Path(x.split("=", 1)[1]) / f"{cas}.npz") as f:
                t[f["cellules"]] = f["e"].astype(int) + 1
            im.append(peindre(t.reshape(h, w), v))
        im = [np.where(dehors.reshape(h, w)[..., None], 30, x).astype(np.uint8) for x in im]
        H = round(h * a.largeur / w)
        lignes.append(np.concatenate([np.asarray(Image.fromarray(x).resize((a.largeur, H), Image.NEAREST if i else Image.LANCZOS)) for i, x in enumerate(im)], 1))
    t = Image.fromarray(np.concatenate(lignes))
    haut = Image.new("RGB", (t.width, t.height + 38 + 18 * (1 + len(noms) // 8)), (30, 30, 30))
    haut.paste(t, (0, 20))
    des = ImageDraw.Draw(haut)
    for i, n in enumerate(["photo, une lampe", "annotation", *(x.split("=", 1)[0] for x in a.cartes)]):
        des.text((i * a.largeur + 6, 4), n, fill=(255, 255, 255))
    for i, n in enumerate(noms[1:]):
        x, y = 8 + 210 * (i % 8), t.height + 26 + 18 * (i // 8)
        des.rectangle((x, y, x + 10, y + 10), fill=TEINTES[i % len(TEINTES)])
        des.text((x + 15, y), n[:28], fill=(230, 230, 230))
    haut.save(a.image, quality=90)
    print(a.image, haut.size)


if __name__ == "__main__":
    principal()
