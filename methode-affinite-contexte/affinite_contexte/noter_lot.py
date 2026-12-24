"""Note un lot à part (`validation` ou `verdict` de `plan.py`) à partir des cartes d'une porte GPU, à côté de deux références.

Un cas à une seule matière vaut 1 si K = 1, 0 sinon. Références : la constante (un seul groupe partout) et la couleur seule,
c'est-à-dire la même partition sur la couleur diffuse de chaque cellule, avec un seuil calé comme les réseaux, sur `rock` et les
deux sphères. On donne aussi son meilleur seuil commun, choisi avec la vérité, comme borne haute. Le lot `verdict` ne se note qu'une fois, à la fin : le module l'exige par `--une-seule-fois`.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from donnees.evaluation import ari, miou_symetrique
from PIL import Image

from . import plan
from .garde import scene_fermee
from .lecture import racine
from .prediction import image_entiere


def verite_et_masque(nom, lot):
    objet, reste = nom.rsplit("_p", 1)
    objet, tier = objet.rsplit("_", 1)
    pose = int(reste[:2])
    assert not scene_fermee(objet)
    base = racine() / ("verdict-affinite" if lot == "verdict" else "synthetic-cluster") / objet
    dossiers = (base / "verite" / tier / f"pose_{pose:02d}", base / "verite" / f"pose_{pose:02d}")
    t = np.asarray(Image.open(next(d for d in dossiers if (d / "materiau.png").exists()) / "materiau.png"))
    m = np.asarray(Image.open(base / "mvps" / tier / f"masks/pose_{pose:02d}.png").convert("L")) > 127
    return t, m


def noter_carte(p, t, dedans):
    m = (t > 0) & (t < 255) & dedans
    k, kt = len(np.unique(p[p > 0])), len(np.unique(t[m]))
    homogene = kt == 1
    return {"K": k, "Kt": kt, "ari": float(k == 1) if homogene else float(ari(p[m], t[m])),
            "msym": float(k == 1) if homogene else float(miou_symetrique(p[m], t[m]))}


def couleur(cache):
    """Logarithme de la couleur diffuse par cellule : médiane des LED rapportée à l'éclairement, sans aucun réseau."""
    import torch

    from .descripteurs import depuis_cache, eclairement

    lot = depuis_cache(cache, 1)
    r = lot.rep
    l, e = eclairement(lot.P[r], lot.Lp[0], lot.La[0], lot.mu, lot.I0)
    nl = (l * lot.Ng[r][:, None]).sum(-1)
    q = torch.where((lot.ok[r] & (nl > 0.2))[..., None], lot.Y[r] / (e * nl.clamp_min(0.2))[..., None], torch.nan)
    c = torch.log(q.nanmedian(1).values.clamp_min(1e-3))
    return torch.where(c.isnan(), c.nanmedian(0).values, c)  # une cellule sans mesure prend la couleur médiane de l'objet


def carte_couleur(cache, seuil):
    """Partition sur la couleur : log-cote = 8 (1 - (écart de couleur / seuil)^2), bornée comme celles des réseaux, puis la même
    recherche que la méthode."""
    import torch

    from .partition import partitionner

    with np.load(cache) as z:
        h, w = int(z["forme"][0]), int(z["forme"][1])
        masque = np.zeros(h * w)
        masque[z["cellules"]] = 1
    z = couleur(cache) / seuil * 8**0.5
    e, _ = partitionner([(z, torch.tensor(8.0))], torch.as_tensor(masque.reshape(h, w)), 0.0, deux_temps=True)
    return e


def caler_couleur(caches):
    """Plus petit seuil qui laisse `rock` (pose 0) et les deux sphères entiers, cherché depuis les grands seuils.

    On s'arrête au premier échec : à un seuil minuscule, toutes les paires se repoussent, aucun groupe ne tient et la recherche rend
    un seul groupe, ce qui passerait à tort pour un objet entier.
    """
    entiers = lambda s: all(carte_couleur(Path(caches) / f"{n}.npz", s).max() == 0
                            for n in ("rock_d8_p00_v8", "lambertian_d4_p00_v8", "specular_d4_p00_v8"))
    bon = None
    for s in np.geomspace(3, 0.05, 25):
        if not entiers(s):
            break
        bon = float(s)
    if bon is None:
        raise RuntimeError("aucun seuil de couleur ne garde les objets de calibration entiers")
    return bon


VERDICT_NOTE = Path(__file__).resolve().parents[1] / "resultats/verdict.json"
SEUILS_COULEUR = (0.3, 0.6, 1.0, 1.5, 2.2, 3.2, 4.5)


def _couleurs(cache):
    return [carte_couleur(cache, s) for s in SEUILS_COULEUR]


def plafond_couleur(cas, caches, vrais, fils=5):
    """La couleur seule à son meilleur seuil commun, choisi avec la vérité : une borne haute, pas une méthode."""
    from concurrent.futures import ProcessPoolExecutor

    chemins = [Path(caches) / f"{n}.npz" for n in cas]
    with ProcessPoolExecutor(fils) as ex:
        cartes = list(ex.map(_couleurs, chemins))
    notes = [{n: noter_carte(image_entiere(c, e[i]), *vrais[n]) for n, c, e in zip(cas, chemins, cartes)} for i in range(len(SEUILS_COULEUR))]
    i = int(np.argmax([np.mean([l["ari"] for l in x.values()]) for x in notes]))
    return {"seuil": SEUILS_COULEUR[i], "cas": notes[i]}


def principal(lot, dossiers, caches, calibration, references, cartes=()):
    cas = [n for n, _ in getattr(plan, lot)()]
    vrais = {n: verite_et_masque(n, lot) for n in cas}
    notes = {}
    for d in dossiers:
        b = json.loads((Path(d) / "bilan.json").read_text(encoding="utf-8"))
        dec = b["decalage"]
        lignes = {}
        for n in cas:
            with np.load(Path(d) / f"{n}__v8.npz") as z:
                e = z["e"][int(np.argmin(np.abs(z["decalages"] - dec)))]
            lignes[n] = noter_carte(image_entiere(Path(caches) / f"{n}.npz", e), *vrais[n])
        notes[f"{Path(d).parent.name}/{Path(d).name}"] = {"decalage": dec, "cas": lignes}
    for nom, d in cartes:
        lignes = {}
        for n in cas:
            with np.load(Path(d) / f"{n}__v8.npz") as z:
                lignes[n] = noter_carte(z["carte"], *vrais[n])
        notes[nom] = {"cas": lignes}
    if references:
        notes["constante"] = {"cas": {n: noter_carte(m.astype(np.uint8), t, m) for n, (t, m) in vrais.items()}}
        s = caler_couleur(calibration)
        notes["couleur seule"] = {"seuil": s, "cas": {
            n: noter_carte(image_entiere(Path(caches) / f"{n}.npz", carte_couleur(Path(caches) / f"{n}.npz", s)), *vrais[n]) for n in cas}}
        notes["couleur, seuil oracle"] = plafond_couleur(cas, caches, vrais)
    for k, v in notes.items():
        x = list(v["cas"].values())
        v["ari"], v["msym"] = float(np.mean([l["ari"] for l in x])), float(np.mean([l["msym"] for l in x]))
        v["k_exacts"] = f"{sum(l['K'] == l['Kt'] for l in x)}/{len(x)}"
    return notes


def imprimer(notes):
    scenes = sorted({n.rsplit("_p", 1)[0] for v in notes.values() for n in v["cas"]})
    for k, v in notes.items():
        print(f"{k:26s} ARI {v['ari']:.3f}  mSym {v['msym']:.3f}  K exacts {v['k_exacts']}  | " + "  ".join(
            f"{s.split('_')[0]} {np.mean([l['ari'] for n, l in v['cas'].items() if n.startswith(s + '_p')]):.2f}" for s in scenes))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("lot", choices=["validation", "verdict"])
    p.add_argument("dossiers", nargs="+")
    p.add_argument("--caches", required=True)
    p.add_argument("--calibration", required=True, help="dossier des caches de `rock` et des sphères")
    p.add_argument("--references", action="store_true")
    p.add_argument("--cartes", nargs="*", default=[], help="nom=dossier : cartes entières d'une autre méthode")
    p.add_argument("--une-seule-fois", action="store_true", help="accord explicite pour ouvrir le verdict gelé")
    p.add_argument("--sortie", type=Path, help="fichier de notes du lot de validation")
    a = p.parse_args()
    if a.lot == "verdict":
        a.sortie = VERDICT_NOTE  # un seul endroit possible : changer de nom de fichier ne permet pas de renoter
        if not a.une_seule_fois or a.sortie.exists():
            raise SystemExit(f"verdict gelé : il se note une seule fois, avec --une-seule-fois. Notes : {VERDICT_NOTE}")
    elif a.sortie is None:
        raise SystemExit("--sortie manque")
    n = principal(a.lot, a.dossiers, a.caches, a.calibration, a.references, [x.split("=", 1) for x in a.cartes])
    a.sortie.parent.mkdir(parents=True, exist_ok=True)
    a.sortie.write_text(json.dumps(n, indent=1), encoding="utf-8")
    imprimer(n)
