"""E268 : un juge simulé aussi difficile que le réel, et sans fin. Des chaussures de l'usine, habillées de vraies matières mesurées, photographiées comme MARTINE, et lues par la chaîne comme de vraies photos.

    python -m labo.jumeaux.banc fabriquer <racine> --graines 95800-95809 [--famille chaussure_vraie] [--loi v4+vrais] [--mini 8] [--poses 24] [--mesuree] [--voisine]
    puis    JUMEAU=<racine>/copies MATERIALS_SEG_DATA=<racine> bash labo/reel/chaine.sh b95800 labo/reel/chaine_G.env banc258:d8:0,1,...:b95800
    python -m labo.jumeaux.banc noter <chaîne, ex G_j60> <objets> [--racine ~/s]

Chaque objet est au format libre (`labo/reel/bonn.py`) : caméras tout autour, les 30 lampes de MARTINE fixées à la caméra, maillage un peu faux comme un scan. Ses photos sont des copies (`lire.py`), jamais des fichiers EXR.
Les graines de contrôle (90000 et plus) prennent des matières mesurées et des formes que l'apprentissage n'a pas vues. `--mini` : pas moins de tant de matières, sinon la graine est sautée.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from labo.reel.bonn import I0_MARTINE

JEU, REFERENCE, DEV = "banc258", 650.0, "cuda"


def ecrire_ply(chemin, v, f):
    with open(chemin, "wb") as s:
        s.write(f"ply\nformat binary_little_endian 1.0\nelement vertex {len(v)}\nproperty float x\nproperty float y\nproperty float z\nelement face {len(f)}\nproperty list uchar int vertex_indices\nend_header\n".encode())
        s.write(np.asarray(v, "<f4").tobytes())
        t = np.zeros(len(f), np.dtype([("n", "u1"), ("i", "<i4", 3)]))
        t["n"], t["i"] = 3, f
        s.write(t.tobytes())


def lampes_martine(dist):
    """Les 30 lampes de MARTINE dans le repère de la caméra, le dôme recentré sur la distance de l'objet."""
    from affinite_contexte.lecture import lire_leds, racine

    p = lire_leds(racine() / "martine/calibration/lights/anisotropic.json")["pos"]
    return p + np.array([0, 0, dist - 700.0])


def fabriquer(a):
    from affinite_contexte.calibration import echelle_rvb
    from labo.jumeaux.lire import ecrire
    from labo.sim2 import mesurees as B
    from labo.sim2 import traceur as T
    from labo.sim2.contenu import rapprocher
    from labo.sim2.mesuree_loi import caler
    from labo.sim2.mesurer import couverture, prise_de
    from labo.sim2.usine import Ressources, poses_reparties
    from labo.sim2.usine import fabriquer as usine

    graines = [int(x) for x in a.graines.split(",")] if "," in a.graines else list(range(*(int(x) + i for i, x in enumerate(a.graines.split("-")))))
    res = Ressources(a.sources, controle=graines[0] >= 90000)
    ech = torch.as_tensor(echelle_rvb(), dtype=torch.float32, device=DEV)
    faits = 0
    for n in graines:
        nom = f"b{n:05d}"
        base, copies = a.racine / JEU / nom, a.racine / "copies" / nom
        if (base / "objet.json").exists():
            faits += 1
            continue
        try:
            desc, geo = usine(n, res, famille=a.famille, loi=a.loi, tour=True)
        except AssertionError as x:
            print(nom, "sautée :", str(x)[:80], flush=True)
            continue
        e = np.asarray(geo["e_vrai"] if "e_vrai" in geo else geo["e"]).astype(int)
        if len(np.unique(e[e >= 0])) < a.mini:
            continue
        if a.voisine:
            desc, geo = rapprocher(desc, geo, n)
        if a.mesuree:
            desc, geo = caler(desc, n, geo)
        C = np.array(desc["C"])
        dist = float(np.linalg.norm(C, axis=1).mean())
        pos = lampes_martine(dist)
        desc |= {"led_pos": pos.tolist(), "led_axe": (-pos / np.linalg.norm(pos, axis=1, keepdims=True)).tolist(), "mu": [0.0] * len(pos), "I0": [I0_MARTINE] * len(pos)}
        desc["prise"] = {"graine": n, "maillage_mm": 0.03, "maillage_echelle": 9.0}
        sc = T.Scene(desc, geo)
        donne = prise_de(desc, sc, geo).v
        B.preparer(sc)
        mesuree = any("mesuree" in x for x in desc["mats"])
        refs = poses_reparties(C, a.poses)
        W = H = int(desc["cote"])
        cx = cy = desc["cote"] / 2 - 0.5
        (base / "masques").mkdir(parents=True, exist_ok=True)
        poses = []
        for i, k in enumerate(refs):
            R, c = np.array(desc["R"][k]), C[k]
            Rt, Ct = (torch.as_tensor(x, dtype=torch.float32, device=DEV) for x in (R, c))
            m = couverture(sc, Rt, Ct, desc["focale"], (cx, cy), W, H)
            y, x = torch.nonzero(m, as_tuple=True)
            pix, vue = torch.stack([x, y], 1).float(), torch.zeros(len(x), dtype=torch.long, device=DEV)
            Lp, La = c + pos @ R.T, np.array(desc["led_axe"]) @ R.T
            I = []
            for z in range(0, len(pix), 400_000):
                p, v = pix[z:z + 400_000], vue[z:z + 400_000]
                r = T.tracer_net(sc, pixels=p, vue=v, spp=a.spp, graine=n + k, R=Rt[None], C=Ct[None], focale=desc["focale"], centre=(cx, cy), led_p=torch.as_tensor(Lp, dtype=torch.float32, device=DEV)[None],
                                 led_a=torch.as_tensor(La, dtype=torch.float32, device=DEV)[None], mu=torch.zeros(len(pos), device=DEV), I0=torch.full((len(pos),), I0_MARTINE, device=DEV), flou=0.45)[0]
                if mesuree:
                    r = r * B.facteur(sc, Rt[None], Ct[None], desc["focale"], (cx, cy), torch.as_tensor(Lp, dtype=torch.float32, device=DEV)[None], p, v, flou=0.45, graine=n + k)
                I.append(r)
            I = torch.cat(I) * ech
            g = torch.Generator(DEV).manual_seed(n * 100 + k)
            bruit = (torch.tensor([5e-9, 3e-10, 1.3e-9], device=DEV) + torch.tensor([4e-5, 1.2e-5, 1.85e-5], device=DEV) * I.clamp_min(0)).sqrt()
            I = (I + bruit * torch.randn(I.shape, generator=g, device=DEV)).clamp(max=1.0)
            x0, x1, y0, y1 = (int(q) for q in (x.min(), x.max() + 1, y.min(), y.max() + 1))
            toile = torch.zeros(len(pos), y1 - y0, x1 - x0, 3, device=DEV, dtype=torch.float16)
            toile[:, y - y0, x - x0] = I.transpose(0, 1).half()
            ecrire(copies, i, (y0, y1, x0, x1), toile.cpu().numpy())
            Image.fromarray((255 * m.cpu().numpy()).astype(np.uint8)).save(base / "masques" / f"{i:02d}.png")
            d = torch.cat([(pix - torch.tensor([cx, cy], device=DEV)) / desc["focale"], torch.ones(len(pix), 1, device=DEV)], 1) @ Rt.T
            f, _ = sc.maillage_objet.premier(Ct.expand_as(d), d / d.norm(dim=1, keepdim=True))
            t = np.zeros((H, W), np.uint8)
            et = sc.etiquettes[f.clamp_min(0)]
            t[y.cpu().numpy(), x.cpu().numpy()] = torch.where((f >= 0) & (et >= 0), et + 1, 255).cpu().numpy()
            (v_ := base / "verite/d8" / f"pose_{i:02d}").mkdir(parents=True, exist_ok=True)
            Image.fromarray(t).save(v_ / "materiau.png")
            K = [[desc["focale"], 0, cx], [0, desc["focale"], cy], [0, 0, 1]]
            poses.append({"R": R.tolist(), "C": c.tolist(), "K": K, "lumieres": Lp.tolist(), "images": [f"absent_{j}.exr" for j in range(len(pos))], "masque": f"masques/{i:02d}.png"})
        ecrire_ply(base / "maillage.ply", donne if donne is not None else geo["v"], geo["f"])
        noms = [x.get("mesuree") or x.get("nom") for x in desc["mats"]]
        (base / "verite/materiaux.json").write_text(json.dumps({"materiaux": [{"id": i + 1, "nom": x} for i, x in enumerate(noms)]}))
        (base / "objet.json").write_text(json.dumps({"poses": poses, "maillage": "maillage.ply", "distance_reference": REFERENCE, "haut": [0, 0, 1], "sol": float(np.asarray(geo["v"])[:, 2].min()) - 1, "graine": n, "loi": a.loi}))
        faits += 1
        print(nom, len(np.unique(e[e >= 0])), "matières", noms, f"{W} px, {desc['pas']:.2f} mm", flush=True)
        torch.cuda.empty_cache()
    print("FIN", faits, flush=True)


def _compter(tache):
    from labo.sim2.usine import Ressources
    from labo.sim2.usine import fabriquer as usine

    n, sources, famille, loi = tache
    try:
        desc, geo = usine(n, Ressources(sources, controle=n >= 90000), famille=famille, loi=loi, tour=True)
    except Exception as x:
        return n, 0, type(x).__name__
    e = np.asarray(geo["e_vrai"] if "e_vrai" in geo else geo["e"]).astype(int)
    aire = np.linalg.norm(np.cross(*(geo["v"][geo["f"][:, i]] - geo["v"][geo["f"][:, 0]] for i in (1, 2))), axis=1)
    part = np.bincount(e[e >= 0], aire[e >= 0]) / aire.sum()
    return n, int((part > 0.005).sum()), sum("mesuree" in m for m in desc["mats"])


def trier(a):
    """Compte les matières de chaque graine, sur les cœurs, pour ne photographier que les chaussures riches."""
    from concurrent.futures import ProcessPoolExecutor

    lo, hi = map(int, a.graines.split("-"))
    with ProcessPoolExecutor(a.coeurs) as ex:
        L = [x for x in ex.map(_compter, [(n, a.sources, a.famille, a.loi) for n in range(lo, hi + 1)]) if x[1] >= a.mini]
    a.sortie.write_text(json.dumps(L))
    print(len(L), "graines :", ",".join(str(x[0]) for x in L), "| matières", [x[1] for x in L])


def noter(a):
    import glob

    from labo.reel.bilan_cartes import table
    from labo.reel.zones import ari_table

    R = []
    for o in a.objets.split(","):
        d = glob.glob(f"{a.racine}/cartes/{a.chaine}_{o}_b/*/{o}/3d")
        if not d:
            print(o, "pas de carte")
            continue
        C = np.asarray(table(o, Path(d[0])), float)
        C = C[C.sum(1) > 0][:, C.sum(0) > 0]
        pures = sum(C[m].max() / C[m].sum() >= 0.8 and C[m, C[m].argmax()] / C[:, C[m].argmax()].sum() >= 0.8 for m in range(len(C)))
        R.append((ari_table(C), pures, len(C)))
        print(f"{o} ARI {R[-1][0]:.3f} pures {pures}/{len(C)} groupes {C.shape[1]}", flush=True)
    if R:
        print(f"{a.chaine} : {len(R)} objets, ARI {np.mean([r[0] for r in R]):.3f} (pire {min(r[0] for r in R):.3f}), pures {sum(r[1] for r in R)}/{sum(r[2] for r in R)}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("fabriquer")
    q.add_argument("racine", type=Path), q.add_argument("--graines", required=True), q.add_argument("--famille", default="chaussure_vraie"), q.add_argument("--loi", default="v4+vrais"), q.add_argument("--mini", type=int, default=8)
    q.add_argument("--poses", type=int, default=24), q.add_argument("--spp", type=int, default=48), q.add_argument("--sources", default="~/s"), q.add_argument("--mesuree", action="store_true"), q.add_argument("--voisine", action="store_true")
    q.set_defaults(faire=fabriquer)
    q = s.add_parser("trier")
    q.add_argument("sortie", type=Path), q.add_argument("--graines", required=True), q.add_argument("--famille", default="chaussure_vraie"), q.add_argument("--loi", default="v4+vrais"), q.add_argument("--mini", type=int, default=8)
    q.add_argument("--sources", default="~/s"), q.add_argument("--coeurs", type=int, default=12)
    q.set_defaults(faire=trier)
    q = s.add_parser("noter")
    q.add_argument("chaine"), q.add_argument("objets"), q.add_argument("--racine", type=Path, default=Path.home() / "s")
    q.set_defaults(faire=noter)
    a = p.parse_args()
    a.faire(a)
