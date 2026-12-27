"""Planche de scènes de l'usine tirées au hasard : python -m labo.sim2.planche <image.jpg> --graines 0-23 [--famille x] [--racine ~/s]

Pour chaque scène : la photo sous toutes les LED, sous deux LED seules, et la vérité."""

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image, ImageDraw

TEINTES = np.array([[230, 60, 60], [60, 130, 230], [80, 190, 80], [240, 170, 40], [160, 80, 200], [60, 200, 200], [240, 120, 180], [130, 90, 50], [170, 200, 60], [120, 120, 120], [250, 230, 110], [30, 80, 90], [200, 160, 220],
                    [90, 40, 40]], np.uint8)


def vignettes(desc, geo, spp=48, cote=230, expo=1.0):
    from labo.sim2 import traceur as T
    from labo.sim2.voir import tons

    sc = T.Scene(desc, geo)
    n, k = desc["cote"], max(1, desc["cote"] // cote)
    m = n // k
    R, C = np.array(desc["R"])[:1], np.array(desc["C"])[:1]
    P, A = np.einsum("vij,lj->vli", R, np.array(desc["led_pos"])) + C[:, None], np.einsum("vij,lj->vli", R, np.array(desc["led_axe"]))
    y, x = np.mgrid[0:m, 0:m] * k + (k - 1) / 2
    pix = np.stack([x.ravel(), y.ravel()], 1).astype(np.float32)
    I, vu = T.tracer(sc, R, C, desc["focale"], ((n - 1) / 2,) * 2, P, A, desc["mu"], desc["I0"], pix, torch.zeros(len(pix), dtype=torch.long), spp=spp)
    I = I.permute(1, 0, 2).reshape(-1, m, m, 3).cpu().numpy()
    d = np.concatenate([(pix - (n - 1) / 2) / desc["focale"], np.ones((len(pix), 1), np.float32)], 1) @ R[0].T
    d = torch.as_tensor(d / np.linalg.norm(d, axis=1, keepdims=True), device="cuda", dtype=torch.float32)
    f, _ = sc.maillage.premier(torch.as_tensor(C[0], device="cuda", dtype=torch.float32).expand_as(d), d)
    e = torch.where((f >= 0) & (f < sc.n_objet), sc.etiquettes[f.clamp(0, sc.n_objet - 1)], -1).view(m, m).cpu().numpy()
    v = np.full((m, m, 3), 25, np.uint8)
    v[e >= 0] = TEINTES[e[e >= 0] % len(TEINTES)]
    objet = vu.view(m, m).cpu().numpy() > 0.5
    ref = I.mean(0)
    blanc = max(1e-6, float(np.quantile(ref[objet].max(-1), 0.98))) if objet.any() else None
    L = len(I)
    seules = [I[j] for j in (1, (2 * L) // 3)]
    return [tons(ref, blanc and blanc / expo), *(tons(s, max(1e-6, float(np.quantile(s[objet].max(-1), 0.985))) / expo) for s in seules), v]


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sortie")
    p.add_argument("--graines", default="0-23")
    p.add_argument("--famille")
    p.add_argument("--loi", default="v2")
    p.add_argument("--expo", type=float, default=1.0, help="éclaircit les photos, pour les scènes sombres")
    p.add_argument("--liste", help="graines à montrer, séparées par des virgules, à la place de l'intervalle")
    p.add_argument("--racine", default="~/s")
    p.add_argument("--colonnes", type=int, default=3)
    p.add_argument("--fils", type=int, default=6)
    p.add_argument("--separer", type=Path, help="dossier où écrire aussi chaque vignette seule, pour une page")
    a = p.parse_args()
    from concurrent.futures import ProcessPoolExecutor
    from multiprocessing import get_context

    lo, hi = map(int, a.graines.split("-"))
    cote, lignes = 230, []
    graines = [int(x) for x in a.liste.split(",")] if a.liste else list(range(lo, hi + 1))
    with ProcessPoolExecutor(a.fils, mp_context=get_context("spawn")) as ex:
        for g, r in zip(graines, ex.map(_fabriquer, [(g, a.racine, a.famille, a.loi) for g in graines])):
            if isinstance(r, str):
                print(g, r, flush=True)
                continue
            desc, geo, t = r
            t1 = time.time()
            v = vignettes(desc, geo, cote=cote, expo=a.expo)
            print(g, desc["famille"], desc["source"][:30], "faces", len(geo["f"]), "K", len(desc["mats"]), "vues", len(desc["C"]), "pas", round(desc["pas"], 2), f"usine {t:.1f} s, tracé {time.time() - t1:.1f} s |",
                  ", ".join(m["nom"] + (":" + m["A"][1] if m.get("A") else "") + ("+" + m["etat"]["tuile"][1] if m.get("etat", {}).get("tuile") else "") for m in desc["mats"]), flush=True)
            if a.separer:
                a.separer.mkdir(parents=True, exist_ok=True)
                for x, quoi in zip(v, ("tout", "une", "autre", "verite")):
                    Image.fromarray(x).save(a.separer / f"{g}_{quoi}.jpg", quality=86)
                with open(a.separer / "fiches.jsonl", "a", encoding="utf-8") as j:
                    j.write(json.dumps({"g": g, "famille": desc["famille"], "K": len(desc["mats"]), "vues": len(desc["C"]), "couleurs": desc["couleurs"], "mats": [m["nom"] for m in desc["mats"]]}, ensure_ascii=False) + "\n")
            t = Image.new("RGB", (4 * cote, cote + 26), (15, 15, 15))
            for i, x in enumerate(v):
                im = Image.fromarray(x)
                im.thumbnail((cote - 3, cote - 3), Image.LANCZOS)
                t.paste(im, (i * cote, 26))
            d = ImageDraw.Draw(t)
            d.text((3, 1), f"{g} {desc['famille']} K{len(desc['mats'])} {desc['couleurs']} {desc['pas']:.2f} mm {len(desc['C'])} vues", fill=(255, 255, 120))
            d.text((3, 13), ", ".join(m["nom"] + ("/" + m["A"][1] if m.get("A") else "") + ("+" + m["etat"]["tuile"][1] if m.get("etat", {}).get("tuile") else "") for m in desc["mats"])[:150], fill=(200, 200, 200))
            lignes.append(t)
    c = a.colonnes
    toile = Image.new("RGB", (c * 4 * cote, -(-len(lignes) // c) * (cote + 26)), (15, 15, 15))
    for i, t in enumerate(lignes):
        toile.paste(t, ((i % c) * 4 * cote, (i // c) * (cote + 26)))
    toile.save(Path(a.sortie).expanduser(), quality=88)


def _fabriquer(x):
    import traceback

    torch.set_num_threads(1)
    from labo.sim2.usine import Ressources, fabriquer

    t = time.time()
    try:
        d, g = fabriquer(x[0], Ressources(x[1]), x[2], loi=x[3])
        return d, g, time.time() - t
    except Exception:
        return traceback.format_exc()[-900:]


if __name__ == "__main__":
    principal()
