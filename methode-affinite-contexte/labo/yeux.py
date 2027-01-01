"""E115 : l'avis visuel lu par le réseau lui-même, au lieu d'être additionné à la fin.

    python -m labo.yeux decrire <lot de labo.sim2.produire --lampes> <yeux> --tete <tete.pt> [--images 4] [--cote 896] [--fils 8]
        Une lecture simulée : les photos sous une lampe de `<lot>/lampes`, lues comme de vraies photos. Écrit `<yeux>/<n>_<ref>.npz` (`tete` [Nc, 32], `biais`), une ligne par cellule du raster.
    Pour de vraies photos, `labo.tete_lampes decrire` écrit déjà le même format (`<cas>__0.npz`).

Le réseau (`labo.multi`) reçoit ces 32 nombres par cellule à côté de ses mesures, par la même porte que le relief de face (E101) : elle part de zéro, donc un réseau déjà appris ne change pas au départ.
`YEUX` dit où les trouver quand `--faces` nomme un dossier de ce module. À l'entraînement, une scène sur quatre se lit sans eux : le réseau doit savoir s'en passer.
La tête qui décrit les scènes ne doit pas avoir appris sur ces mêmes tissus, sinon le réseau lui ferait trop confiance (`--parite` de `labo.tete_lampes`).
"""

import argparse
import io
import random
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from labo.sim2.stockage import lire_lecture

N_YEUX = 35  # les 32 nombres de la tête, deux places vides (`multi.aveugler` les efface), puis 1 si l'avis est là
P_SANS, ECHELLE = 0.25, 0.5


def est_yeux(dossier):
    return (Path(dossier) / "yeux.txt").exists() or (Path(dossier) / "double.txt").exists()


def parts(dossier):
    """Les dossiers d'avis que nomme celui-ci : lui-même, ou les deux de son `double.txt`, un par ligne, en couleur puis sur les pièces repeintes en gris (`labo.gris`, E249)."""
    f = Path(dossier) / "double.txt"
    return [Path(x) for x in f.read_text().split()] if f.exists() else [Path(dossier)]


def nombre(dossier):
    """Combien de canaux un réseau y lit par cellule."""
    return N_YEUX * len(parts(dossier))


def charger(chemins, dossier, graine=None):
    """Lectures d'une scène avec, dans `face`, l'avis visuel de chaque cellule. `graine` : à l'entraînement, une scène sur quatre sans avis. Avec deux avis, chacun manque de son côté."""
    ds = [lire_lecture(f) for f in chemins]
    sort = random.Random(graine)
    vus = [(d, graine is not None and sort.random() < P_SANS) for d in parts(dossier)]
    for f, d in zip(chemins, ds):
        n, X = len(d["P"]), []
        for ou, sans in vus:
            g, x = ou / f"{Path(f).stem}.npz", torch.zeros(N_YEUX, n)
            if not sans and g.exists():
                with np.load(g) as z:
                    t = torch.from_numpy(z["tete"].astype(np.float32))
                assert len(t) == n, f"{g} : {len(t)} cellules pour {n}"
                x[:32], x[-1] = ECHELLE * t.T, 1.0
            elif not sans and graine is None:
                raise FileNotFoundError(f"{g} : avis visuel absent")
            X.append(x)
        d["face"] = torch.cat(X)
    return ds


def verifier(rasters, dossier):
    """Lectures sans avis visuel."""
    faits = set.intersection(*({f.stem for f in d.glob("*.npz")} for d in parts(dossier)))
    return [f.stem for f in sorted(Path(rasters).glob("*_*.pt")) if f.stem not in faits]


def toile_de(lampes, d, images):
    """Les photos d'une lecture simulée remises dans la grille du raster : K images [H q, W q, 3], le rôle de chacune, et le masque des pixels."""
    mp = d["masque_px"].numpy() > 0
    y, x = np.nonzero(mp)
    s = (slice(y.min(), y.max() + 1), slice(x.min(), x.max() + 1))
    vues, base = [], []
    with np.load(lampes) as z:
        noms = sorted((k for k in z.files if k[0] == "i" and k[1:].isdigit()), key=lambda k: int(k[1:]))[:images]
        for k in noms:
            im = np.asarray(Image.open(io.BytesIO(z[k].tobytes())).convert("RGB"))
            assert im.shape[:2] == mp[s].shape, f"{lampes} : cadre {im.shape[:2]} pour {mp[s].shape}"
            plein = np.full((*mp.shape, 3), 128, np.uint8)
            plein[s] = im
            vues.append(plein), base.append(k == "i0")
    return vues, torch.tensor(base), mp


def en_gris(vues, base, d, mp, morceaux=80):
    """Les photos d'une lecture simulée, chaque morceau repeint du même gris, reflets gardés (`labo.gris`). Pour de vraies photos les morceaux sont les pièces de la chaîne. Ici, des groupes de cellules voisines et de même couleur de base : aucune étiquette n'est lue."""
    from scipy.cluster.vq import kmeans2, vq

    from affinite_contexte.descripteurs import N_CANAUX
    from labo.gris import CLARTE, gains, repeindre, srgb
    from labo.robocloth import LINEAIRE

    m = d["masque"].numpy() > 0
    y, x = np.nonzero(m)
    f = np.c_[np.c_[y, x] * 2.5 / max(m.shape), d["x"][N_CANAUX:].float().T.numpy()].astype(np.float64)
    h = np.random.default_rng(0)
    centres = kmeans2(f[h.choice(len(f), min(4000, len(f)), replace=False)], min(morceaux, len(f) // 20 + 1), iter=8, minit="points", seed=0)[0]
    carte = np.full(m.shape, -1, np.int64)
    carte[m] = vq(f, centres)[0]
    q = int(d["q"])
    carte = np.where(mp, carte.repeat(q, 0).repeat(q, 1)[: mp.shape[0], : mp.shape[1]], -1)
    lin = [LINEAIRE[v] @ CLARTE for v in vues]
    b = lin[int(np.flatnonzero(base.numpy())[0])]
    g = gains([b], [carte])[carte]
    return [np.where((carte >= 0)[..., None], np.round(255 * srgb(np.clip(repeindre(v, b, g), 0, 1)))[..., None], im).astype(np.uint8) for v, im in zip(lin, vues)]


def decrire(a):
    from labo.tete_lampes import charger_etat, lire_tete, lire_vue, separer

    fine = torch.load(a.tete, map_location="cpu", weights_only=True).get("genre") == "fine"
    if fine:  # E146 : une description tous les deux pixels
        from labo.tete_fine import charger_etat, lire_cellules, pas_mm, relief_plein
    tete, modele = charger_etat(a.tete, a.dev)
    a.yeux.mkdir(parents=True, exist_ok=True)
    (a.yeux / "yeux.txt").write_text(f"{a.tete} {a.images} images, {a.cote} pixels\n")
    faire = [n for n in verifier(a.lot / "rasters", a.yeux) if (a.lot / "lampes" / f"{n}.npz").exists()]
    t0 = time.time()

    def preparer(n):
        d = lire_lecture(a.lot / "rasters" / f"{n}.pt")
        vues, base, mp = toile_de(a.lot / "lampes" / f"{n}.npz", d, a.images)
        return n, d, (en_gris(vues, base, d, mp) if a.gris else vues, base, mp)

    def ecrire(n, v):
        v, biais = separer(v, tete.biais.item(), not fine and len(tete.contexte) > 0)
        tmp = a.yeux / f"{n}.tmp"
        with open(tmp, "wb") as f:
            np.savez(f, tete=v, biais=np.float32(biais))
        tmp.replace(a.yeux / f"{n}.npz")

    with ThreadPoolExecutor(a.fils) as ex, ThreadPoolExecutor(2) as sortie:
        for debut in range(0, len(faire), 64):
            for i, (n, d, (vues, base, mp)) in enumerate(ex.map(preparer, faire[debut:debut + 64]), debut + 1):
                h, w = d["masque"].shape
                cel = np.flatnonzero(d["masque"].numpy().ravel() > 0)
                if fine:
                    r, mm = (relief_plein(d), pas_mm(d["P"].float().numpy(), cel, (h, w, d["q"])) / d["q"]) if tete.relief else (None, 0.0)
                    v = lire_cellules(modele, tete, vues, base, mp, (h, w, d["q"]), cel, a.cote_fine, a.dev, a.decalages, relief=r, mm=mm)
                else:
                    v = lire_vue(modele, vues, mp, (h, w, d["q"]), cel, a.cote, lambda c: lire_tete(tete, c, base.to(a.dev)), a.dev, decalages=a.decalages, paquet=0 if tete.contexte else a.paquet)
                sortie.submit(ecrire, n, v.half().cpu().numpy())
                if i % 200 == 0 or i == len(faire):
                    print(f"{i} sur {len(faire)} en {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="commande", required=True)
    d = s.add_parser("decrire")
    d.add_argument("lot", type=Path)
    d.add_argument("yeux", type=Path)
    d.add_argument("--tete", type=Path, required=True)
    d.add_argument("--images", type=int, default=4, help="la base et les premières lampes, déjà éloignées les unes des autres")
    d.add_argument("--cote", type=int, default=896)
    d.add_argument("--cote_fine", default="768-1280", help="taille de lecture d'une tête fine. `labo.tete_fine decrire` lit les vraies photos en 1024-1536")
    d.add_argument("--decalages", type=int, default=2)
    d.add_argument("--paquet", type=int, default=16_000, help="cellules lues à la fois : la mémoire de carte, pas le résultat")
    d.add_argument("--fils", type=int, default=8)
    d.add_argument("--dev", default="cuda")
    d.add_argument("--gris", action="store_true", help="lit les photos repeintes en gris, morceau par morceau (E249)")
    decrire(p.parse_args())
