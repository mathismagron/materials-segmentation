"""E254 : la chaîne entière étiquette de vrais objets sans annotation, et la tête visuelle apprend dessus.

    python -m labo.eleve preparer <sortie> --objets a,b --travail <finale_j60> --mesures "<cartes/Gm_j60_{objet}/mesures/D1c+q~/{objet}.pt>" [--sur 2]
        Une lecture par photo, au format de `labo.lampes` : `<sortie>/lampes/<objet>_<pose>.npz` et `<sortie>/rasters/`, puis `<sortie>/liste.json`. À donner à `labo.tete_fine apprendre --simulees`.

Professeur : la somme de D1 et de P9 sur toutes les vues et toutes les lampes, avec le doute d'E251, moins le niveau relatif de l'objet. Élève : P9, qui ne lit qu'une ou deux photos.
Une étiquette porte sur un **couple de pièces** : « même » au-dessus de `--sur`, « autre » en dessous de moins `--sur`, rien entre les deux. Sur nos vrais objets annotés pris comme MARTINE, le professeur sûr à 2 a raison
94 fois sur 100, et corrige deux fois et demie plus de fautes de la tête qu'il n'en confirme (E253). Sur des peluches il se trompe plus qu'il ne corrige : ne pas s'en servir là sans le mesurer.
Aucune vérité n'est lue. Les objets annotés, ceux qui jugent et ceux qui sont fermés sont refusés.
"""

import argparse
import io
import json
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from labo.montages_reels import INTERDITS
from labo.sim2.texverse import INTERDIT

SUR = 2.0


def permis(objet):
    """Un objet que l'on peut apprendre : ni annoté, ni juge, ni fermé, ni chaussure de la marque de `sneakers`."""
    if objet in INTERDITS or objet in ("lego", "rock") or objet[:1] in "cde" and objet[1:3].isdigit() or INTERDIT.search(objet):
        raise ValueError(f"{objet} : objet annoté, juge ou fermé, jamais appris")
    return objet


def relation(M, trame=None, sur=SUR):
    """[K, K] : 1 même matière, 0 autre, -1 le professeur n'est pas sûr. `M` : mesures de `labo.reunir`, `trame` : celle des mêmes pièces."""
    from labo import reunir as R

    M = R.avec_doute(M, 0.5)
    M = R.avec_trame(M, trame, 1) if trame else M
    n = M["n"].astype(float)
    T = np.asarray(M["T"], float) / np.maximum(n[:, None] * n, 1e-9) + R.niveau_relatif(M)
    r = np.where(T > sur, 1, np.where(T < -sur, 0, -1)).astype(np.int8)
    r[(n <= 0), :] = r[:, (n <= 0)] = -1
    np.fill_diagonal(r, 1)
    return r


def agrandie(r):
    """La même avec une ligne et une colonne 0, pour les pixels sans pièce : ils ne disent rien."""
    g = np.full((len(r) + 1, len(r) + 1), -1, np.int8)
    g[1:, 1:] = r
    return g


def une_vue(cas, piece, place, photos, raster, r, sortie, numero):
    """Une photo et ses lampes, rognées à l'objet, la pièce de chaque pixel (1 à K) et la relation entre pièces."""
    with np.load(photos / f"{cas}__0.npz") as z:
        masque = z["masque"]
    H, W, q = (int(x) for x in place["forme"][:3])
    m = np.zeros(H * W, np.int32)
    m[np.sort(place["cellules"])] = piece + 1
    m = m.reshape(H, W).repeat(q, 0).repeat(q, 1)[: masque.shape[0], : masque.shape[1]] * masque
    d = torch.load(raster, weights_only=False)
    mp = d["masque_px"].numpy() > 0  # le cadre que `labo.tete_fine.relief_de` rogne
    y, x = np.nonzero(mp)
    s = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
    paquet = {}
    for j, nom in enumerate(["base", *(f"l{k}" for k in range(6))]):
        f = photos / f"{cas}__0_{nom}.png"
        if f.exists():
            t = io.BytesIO()
            Image.fromarray(np.asarray(Image.open(f).convert("RGB"))[s]).save(t, "JPEG", quality=95, subsampling=0)
            paquet[f"i{j}"] = np.frombuffer(t.getvalue(), np.uint8)
    from labo.reel.frontieres import pas_mm

    pas = pas_mm(d["P"].float().numpy(), np.sort(place["cellules"]).astype(np.int64), place["forme"]) / q
    nom = f"{numero}_{cas.rsplit('_p', 1)[1].split('_')[0]}"
    np.savez(sortie / "lampes" / f"{nom}.npz", m=m[s], relation=agrandie(r), pas=np.float32(pas), objet=np.array(cas), **paquet)
    lien = sortie / "rasters" / f"{nom}.pt"
    lien.unlink(missing_ok=True)
    lien.symlink_to(Path(raster).resolve())


def preparer(a):
    (a.sortie / "lampes").mkdir(parents=True, exist_ok=True)
    (a.sortie / "rasters").mkdir(exist_ok=True)
    L = []
    for i, o in enumerate(a.objets.split(",")):
        permis(o)
        T = a.travail / o
        M = torch.load(a.mesures.format(objet=o), weights_only=False)
        trame = next((d for d in sorted(T.glob("*/trame")) if (d / f"{o}.npz").exists()), None)
        r = relation(M, trame, a.sur)
        haut = r[np.triu_indices(len(r), 1)]
        for cas, (piece, place) in M["vues"].items():
            une_vue(cas, piece, place, T / "photos", T / "refs" / f"{cas}__0.pt", r, a.sortie, 80_000 + i)
        print(f"{o} : {len(M['vues'])} photos, {len(r)} pièces, couples « même » {(haut == 1).mean():.2f}, « autre » {(haut == 0).mean():.2f}, tus {(haut < 0).mean():.2f}", flush=True)
    for f in sorted((a.sortie / "lampes").glob("*.npz")):
        with np.load(f) as z:
            r, n = z["relation"], int((z["m"] > 0).sum())
        L.append({"id": f.stem, "fichier": str(f), "matieres": 2 if (r == 0).any() else 1, "pixels": n, "metaux": []})
    (a.sortie / "liste.json").write_text(json.dumps(L), encoding="utf-8")
    print(len(L), "photos,", sum(x["matieres"] > 1 for x in L), "où le professeur voit deux matières", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="faire", required=True)
    q = s.add_parser("preparer")
    q.add_argument("sortie", type=Path)
    q.add_argument("--objets", required=True)
    q.add_argument("--travail", type=Path, required=True)
    q.add_argument("--mesures", required=True)
    q.add_argument("--sur", type=float, default=SUR)
    preparer(p.parse_args())
