"""E186 : de vraies photos où une même matière est entourée à la main, pour juger nos têtes sur deux matières de même couleur. RealMat, publié avec MAOAM (Park et al., SIGGRAPH 2026, arXiv:2606.04880).

    python -m labo.realmat telecharger <dossier> [--fils 6]          # photos et masques ramenés à 1 024 pixels, moins de 1 Go
    python -m labo.realmat juger <dossier> --tetes P5=<tete.pt> ...  [--json r.json]

Un masque prend toutes les zones d'une matière dans la photo. « Même » : deux points du masque. « Autre » : un point dedans, un point dehors. Seules comptent les paires de couleur voisine (écart Lab sous 8) : une tête qui ne lirait que
la couleur y serait au hasard, et la règle d'Adobe (deux couleurs, deux matières) n'y contredit presque plus la nôtre. Aucun de nos réseaux n'a appris sur ces photos. 250 d'entre elles (`garde.json`) ne serviront jamais à apprendre.

Licence : « other » sur la fiche, Adobe Research License (recherche non commerciale) sur le dépôt des auteurs. Usage interne, rien de brut n'est republié.
"""

import argparse
import io
import json
import re
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

DEPOT, COTE, PROCHE, BORD = "jpark677/maoam_data", 1024, 8.0, 3
SOUPLES = re.compile(r"\b(fabric|cloth|textile|leather|suede|plastic|rubber|foam|vinyl|knit|wool|cotton|denim|linen|canvas|velvet|nylon|polyester|felt|mesh|silicone|upholster\w*)\b", re.I)


def lire_url(chemin, essais=8):
    import os
    import time
    import urllib.error
    import urllib.request

    jeton = os.environ.get("HF_TOKEN", "").strip()
    q = urllib.request.Request(f"https://huggingface.co/datasets/{DEPOT}/resolve/main/{chemin}", headers={"Authorization": f"Bearer {jeton}"} if jeton else {})
    for k in range(essais):
        try:
            with urllib.request.urlopen(q, timeout=120) as r:
                return r.read()
        except OSError as e:
            if k == essais - 1:
                raise
            time.sleep(75 if isinstance(e, urllib.error.HTTPError) and e.code == 429 else 2 * 2**k)  # 429 : trop de demandes, le compte repart après quelques minutes


def telecharger(a):
    from huggingface_hub import HfApi

    Image.MAX_IMAGE_PIXELS = None
    masques = defaultdict(list)
    for f in HfApi().list_repo_tree(DEPOT, "realmat/masks", repo_type="dataset"):
        nom, _, k = Path(f.path).stem.rpartition("_mat")
        masques[nom].append((int(k), f.path))
    mots = {k.rsplit(".", 1)[0].replace("/", "__"): v for k, v in json.loads(lire_url("realmat_descriptions.json")).items()}
    (a.dossier / "photos").mkdir(parents=True, exist_ok=True), (a.dossier / "masques").mkdir(exist_ok=True)

    def une(nom):
        but = a.dossier / "masques" / f"{nom}.npz"
        if not but.exists():
            x = Image.open(io.BytesIO(lire_url(f"realmat/images/{nom}.png"))).convert("RGB")
            s = min(1, COTE / max(x.size))
            t = tuple(max(1, round(v * s)) for v in x.size)
            x.resize(t, Image.LANCZOS).save(a.dossier / "photos" / f"{nom}.jpg", quality=95, subsampling=0)
            M = [np.asarray(Image.open(io.BytesIO(lire_url(f))).convert("L").resize(t, Image.BOX)) >= 128 for _, f in sorted(masques[nom])]
            np.savez_compressed(but, masques=np.packbits(np.stack(M), axis=None), forme=(len(M), t[1], t[0]), numeros=[k for k, _ in sorted(masques[nom])])
        d = mots.get(nom, {})
        dits = {str(k): d.get(str(k), {}).get("descriptions", [""]) for k, _ in masques[nom]}
        return {"id": nom, "matieres": {k: v[0] for k, v in dits.items()}, "souple": any(SOUPLES.search(" ".join(v)) for v in dits.values())}

    with ThreadPoolExecutor(a.fils) as ex:
        L = []
        for i, x in enumerate(ex.map(une, sorted(masques))):
            L.append(x)
            if i % 200 == 0:
                print(i, "photos", flush=True)
    (a.dossier / "liste.json").write_text(json.dumps(L, ensure_ascii=False), encoding="utf-8")
    garde = sorted(np.random.default_rng(0).permutation([x["id"] for x in L if x["souple"]])[:250].tolist())
    (a.dossier / "garde.json").write_text(json.dumps(garde), encoding="utf-8")
    print(len(L), "photos,", sum(len(x["matieres"]) for x in L), "masques,", sum(x["souple"] for x in L), "avec un tissu, un cuir, un plastique, un caoutchouc ou une mousse", flush=True)


def lire_masques(fichier):
    with np.load(fichier) as z:
        n, h, w = (int(v) for v in z["forme"])
        return np.unpackbits(z["masques"], count=n * h * w).reshape(n, h, w).astype(bool), [int(k) for k in z["numeros"]]


def paires(masque, lab, rng, n=1500, proche=PROCHE, bord=BORD):
    """(dedans i, dedans j), (dedans i, dehors j) : rangs de pixels de couleur voisine, loin du trait dessiné. None s'il y en a trop peu.

    Les paires « même » se tirent à la même distance de couleur que les paires « autre », et à la même distance dans l'image : ni la teinte ni l'éloignement ne disent la réponse."""
    from scipy import ndimage
    from scipy.spatial import cKDTree

    plein = np.pad(masque, 1, constant_values=False)
    d, h = ndimage.distance_transform_edt(plein)[1:-1, 1:-1] > bord, ndimage.distance_transform_edt(~masque) > bord if masque.any() else masque
    I, J = np.flatnonzero(d), np.flatnonzero(h)
    if min(len(I), len(J)) < 400:
        return None
    I, J = rng.choice(I, min(6000, len(I)), False), rng.choice(J, min(6000, len(J)), False)
    C, w = lab.reshape(-1, 3), masque.shape[1]
    lieu = lambda k: np.stack([k // w, k % w], 1).astype(float)
    def tirer(B):
        L = cKDTree(C[B]).query_ball_point(C[I], proche)
        ici = np.repeat(np.arange(len(I)), [min(len(l), 20) for l in L])
        la = np.concatenate([rng.choice(l, min(len(l), 20), False) for l in L if l] or [np.zeros(0, int)]).astype(int)
        i, j = I[ici], B[la]
        e = np.linalg.norm(lieu(i) - lieu(j), axis=1)
        ok = e > 8
        return i[ok], j[ok], np.digitize(np.log2(e[ok]), [4, 5, 6, 7, 8]) * 4 + np.digitize(np.linalg.norm(C[i[ok]] - C[j[ok]], axis=1), [2, 4, 6])
    m, o = tirer(I), tirer(J)
    pris_m, pris_o = [], []
    for k in np.intersect1d(m[2], o[2]):  # autant de paires des deux sortes dans chaque case (distance dans l'image, distance de couleur)
        a, b = np.flatnonzero(m[2] == k), np.flatnonzero(o[2] == k)
        t = min(len(a), len(b))
        pris_m.append(rng.choice(a, t, False)), pris_o.append(rng.choice(b, t, False))
    if not pris_m or sum(map(len, pris_m)) < 200:
        return None
    pris_m, pris_o = np.concatenate(pris_m), np.concatenate(pris_o)
    q = rng.choice(len(pris_m), min(n, len(pris_m)), False)
    return (m[0][pris_m[q]], m[1][pris_m[q]]), (o[0][pris_o[q]], o[1][pris_o[q]])


def morceaux(M, bord=BORD):
    """Carte [h, w] : 0 sans avis (le trait dessiné, large de `bord` pixels de chaque côté), 1 à n pour les masques, n + 1 pour tout le reste de la photo, qui n'est aucune de ces matières mais n'est pas une matière."""
    from scipy import ndimage

    m, libre = np.zeros(M.shape[1:], np.int32), ~M.any(0)
    for i, x in enumerate(M, 1):
        m[ndimage.binary_erosion(x, iterations=bord, border_value=1)] = i
    m[ndimage.binary_erosion(libre, iterations=bord, border_value=1)] = len(M) + 1
    return m


def en_lab(rgb):
    from skimage.color import rgb2lab

    return rgb2lab(rgb)


def paires_de(tache):
    """Les paires de tous les masques d'une photo : {numéro du masque: paires}."""
    dossier, i, nom = tache
    lab = en_lab(np.asarray(Image.open(dossier / "photos" / f"{nom}.jpg").convert("RGB")))
    return nom, {k: p for m, k in zip(*lire_masques(dossier / "masques" / f"{nom}.npz")) if (p := paires(m, lab, np.random.default_rng((i, k)))) is not None}


def juger(a):
    import torch

    from labo.tete_fine import charger_etat, lire_image
    from labo.visuel import aire

    L = [x["id"] for x in json.loads((a.dossier / "liste.json").read_text(encoding="utf-8")) if x["souple"]]
    if a.garde:
        L = json.loads((a.dossier / "garde.json").read_text(encoding="utf-8"))
    L = L[: a.n]
    with ProcessPoolExecutor(a.fils) as ex:
        P = dict(ex.map(paires_de, [(a.dossier, i, nom) for i, nom in enumerate(L)]))
    print(sum(map(bool, P.values())), "photos,", sum(map(len, P.values())), "masques avec des paires de couleur voisine", flush=True)
    T = {}
    for t in a.tetes:
        nom_t, _, chemin = t.partition("=")
        tete, modele = charger_etat(chemin, a.dev)
        R = {}
        for nom, p in P.items():
            if not p:
                continue
            rgb = np.asarray(Image.open(a.dossier / "photos" / f"{nom}.jpg").convert("RGB"))
            with torch.no_grad():
                Z = lire_image(modele, tete, [rgb], torch.tensor([False]), np.ones(rgb.shape[:2], bool), COTE, a.dev, 2)[0]
                Z = torch.nn.functional.interpolate(Z[None], rgb.shape[:2], mode="bilinear", align_corners=False)[0].flatten(1).T
            b = float(tete.biais)
            for k, (m, o) in p.items():
                s = [(b - ((Z[torch.as_tensor(u[0], device=Z.device)] - Z[torch.as_tensor(u[1], device=Z.device)]) ** 2).sum(1)).clamp(-6, 6).cpu().numpy() for u in (m, o)]
                R[f"{nom}|{k}"] = {"aire": aire(-s[0], -s[1]), "meme": float(np.median(s[0])), "autre": float(np.median(s[1])), "perte": float(0.5 * (np.logaddexp(0, -s[0]).mean() + np.logaddexp(0, s[1]).mean()))}
        T[nom_t] = R
        v = {c: np.array([x[c] for x in R.values()]) for c in ("aire", "meme", "autre", "perte")}
        print(f"{nom_t:8s} {len(R)} masques  aire {v['aire'].mean():.3f}, médiane {np.median(v['aire']):.3f}, sous 0,7 : {(v['aire'] < 0.7).mean():.0%}  | cote médiane même matière {np.median(v['meme']):+.2f}, autre de même couleur {np.median(v['autre']):+.2f}, "
              f"positive dans {(v['autre'] > 0).mean():.0%}  | perte {v['perte'].mean():.3f}", flush=True)
    if a.json:
        a.json.write_text(json.dumps(T, indent=1), encoding="utf-8")


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    q = s.add_parser("telecharger")
    q.add_argument("dossier", type=Path)
    q.add_argument("--fils", type=int, default=6)
    q.set_defaults(faire=telecharger)
    q = s.add_parser("juger")
    q.add_argument("dossier", type=Path)
    q.add_argument("--tetes", nargs="+", required=True)
    q.add_argument("--garde", action="store_true", help="les 250 photos mises de côté")
    q.add_argument("--n", type=int, default=10_000)
    q.add_argument("--fils", type=int, default=6)
    q.add_argument("--json", type=Path)
    q.add_argument("--dev", default="cuda")
    q.set_defaults(faire=juger)
    a = p.parse_args(argv)
    a.faire(a)


if __name__ == "__main__":
    principal()
