"""E015 : temps de la chaîne par étape, code d'origine (numpy) contre code porté (PyTorch), sur processeur ou sur GPU.

Un extrait est un fichier .npz qui contient les mesures de tous les points d'une table, déjà mises en réflectance
absolue. Les essais à 5 000 et 20 000 points en sont des sous-ensembles tirés avec une graine fixe : le PC et le GPU
traitent donc exactement les mêmes entrées. L'extrait ne contient que des mesures de MARTINE (CC BY 4.0).

    uv run python -m matseg.vitesse extraire rock_d8 moka_pot_d8
    uv run python -m matseg.vitesse mesurer rock_d8 --moteur numpy --points 5000 20000 50000
    uv run python -m matseg.vitesse mesurer rock_d8 --moteur torch --points 5000 20000 50000
"""

import argparse
import json
import os
import time
from pathlib import Path

import numpy as np

from matseg import ajustement as aj
from matseg import chaine

COLONNES = ("i", "l", "m", "lv", "v", "n0")
DOSSIER = Path("runs/E015_vitesse")


def dossier_extraits():
    return Path(os.environ.get("MATSEG_EXTRAITS", "") or Path(os.environ["MATERIALS_SEG_DATA"]) / "derived" / "extraits")


def extraire(nom):
    """Écrit l'extrait de tous les points de la table d'un objet. Renvoie son chemin."""
    from matseg.echelle import ECHELLE_RVB
    from matseg.etape_c import charger_noms

    d, tous, vus, _ = charger_noms([nom], 50000)
    d["m"] = (d["m"] * ECHELLE_RVB).astype(np.float32)
    chemin = dossier_extraits() / f"{nom}.npz"
    chemin.parent.mkdir(parents=True, exist_ok=True)
    bits = {c: np.packbits(x) for c, x in (("ok", d["ok"]), ("valide", d["drapeaux"] == 0))}
    np.savez(chemin, tous=tous, vus=vus, **{c: d[c] for c in COLONNES}, **bits)
    return chemin


def charger_extrait(nom, n_points=None, graine=0):
    """Mesures d'un extrait, ou d'un sous-ensemble de `n_points` de ses points (vus ou non), tirés avec `graine`."""
    z = np.load(dossier_extraits() / f"{nom}.npz")
    d = {c: z[c] for c in COLONNES}
    forme = d["lv"].shape
    d["ok"] = np.unpackbits(z["ok"], count=forme[0] * forme[1]).reshape(forme).astype(bool)
    d["drapeaux"] = (~np.unpackbits(z["valide"], count=forme[0] * forme[1]).reshape(forme).astype(bool)).astype(np.uint8)
    tous, vus = z["tous"], z["vus"]
    if n_points is None or n_points >= len(tous):
        return d, tous, vus
    garde = np.zeros(len(tous), bool)
    garde[np.random.default_rng(graine).choice(len(tous), n_points, replace=False)] = True
    garde_vus = garde[vus]
    lignes = garde_vus[d["i"]]
    d = {c: (x[lignes] if c != "n0" else x[garde_vus]) for c, x in d.items()}
    d["i"] = np.cumsum(garde_vus)[d["i"]] - 1
    return d, tous[garde], vus[garde]


class Chrono:
    def __init__(self, cuda=False):
        self.temps, self.cuda = {}, cuda

    def __call__(self, nom, f, *args, **kwargs):
        if self.cuda:
            import torch

            torch.cuda.synchronize()
        t = time.perf_counter()
        r = f(*args, **kwargs)
        if self.cuda:
            torch.cuda.synchronize()
        self.temps[nom] = round(self.temps.get(nom, 0.0) + time.perf_counter() - t, 3)
        return r


def mesurer(nom, n_points, moteur, device=None):
    """Temps de chaque étape de la chaîne sur un extrait. Renvoie les temps et les étiquettes."""
    t0 = time.perf_counter()
    d, tous, vus = charger_extrait(nom, n_points)
    m = d["m"]
    lecture = round(time.perf_counter() - t0, 3)
    if moteur == "numpy":
        from matseg.diffus import normales

        c = Chrono()
        ok = d["drapeaux"] == 0
        sigma = c("choisir_sigma", chaine.choisir_sigma, d, m)
        n, info = c("normales", normales, d, m, sigma)
        cout, candidats, _ = c("couts", aj.couts, d, m, n, ok, sigma, True, chaine.PLANCHER, chaine.RASANT, metaux=True)
        n_mesures = c("nombre_de_mesures", aj.nombre_de_mesures, d, n, ok, chaine.RASANT)
        prep = {"cout": cout, "candidats": candidats, "n_mesures": n_mesures, "sigma": sigma, "info_normales": info, "normales": n}
        nom_gpu = memoire = None
    else:
        import torch

        from matseg import calcul

        device = calcul.appareil(device)
        c = Chrono(device.type == "cuda")
        nom_gpu = torch.cuda.get_device_name(0) if device.type == "cuda" else None
        if device.type == "cuda":
            z = d["i"] < 300
            petit = {col: (x[z] if col != "n0" else x[:300]) for col, x in d.items()}
            c("echauffement", calcul.preparer, petit, petit["m"], True, device)
            torch.cuda.reset_peak_memory_stats()
        prep = c("preparer", calcul.preparer, d, m, True, device)
        memoire = round(torch.cuda.max_memory_allocated() / 2**30, 2) if device.type == "cuda" else None
    assez = prep["n_mesures"] >= chaine.MESURES_MINI
    etapes = c("regrouper", aj.regrouper, prep["cout"][assez], chaine.K_MAX)
    k = aj.nombre_de_materiaux(etapes, chaine.GAIN_MINI)
    choisis = etapes[k - 1][1]
    u = np.zeros((len(tous), k))
    u[vus] = c("vraisemblance", aj.vraisemblance, prep["cout"].matrice(choisis), prep["n_mesures"])
    graphe = c("graphe_voisins", aj.graphe_voisins, tous, chaine.VOISINS)
    etiquettes, gardes = c("couper", chaine.couper_et_elaguer, u, graphe, chaine.LAM, choisis)
    temps = dict(c.temps)
    preparation = sum(v for e, v in temps.items() if e in ("choisir_sigma", "normales", "couts", "nombre_de_mesures", "preparer"))
    etiquetage = sum(v for e, v in temps.items() if e in ("regrouper", "vraisemblance", "graphe_voisins", "couper"))
    return {
        "objet": nom,
        "points": int(len(tous)),
        "observations": int(len(d["i"])),
        "moteur": moteur,
        "appareil": nom_gpu or "processeur",
        "memoire_gpu_go": memoire,
        "fils": os.cpu_count(),
        "lecture_s": lecture,
        "etapes_s": temps,
        "preparation_s": round(preparation, 3),
        "etiquetage_s": round(etiquetage, 3),
        "k": len(gardes),
        "sigma": prep["sigma"],
    }, etiquettes, prep


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["extraire", "mesurer"])
    ap.add_argument("noms", nargs="+")
    ap.add_argument("--moteur", default="torch", choices=["numpy", "torch"])
    ap.add_argument("--device", default=None)
    ap.add_argument("--points", type=int, nargs="+", default=[5000, 20000, 50000])
    ap.add_argument("--sortie", type=Path, default=DOSSIER)
    ap.add_argument("--suffixe", default="")
    a = ap.parse_args()
    a.sortie.mkdir(parents=True, exist_ok=True)
    for nom in a.noms:
        if a.action == "extraire":
            print(extraire(nom), flush=True)
            continue
        for n_points in a.points:
            r, etiquettes, prep = mesurer(nom, n_points, a.moteur, a.device)
            cle = f"{nom}_{n_points}_{a.moteur}{a.suffixe}"
            (a.sortie / f"{cle}.json").write_text(json.dumps(r, indent=1), encoding="utf-8")
            np.savez(a.sortie / f"{cle}.npz", etiquettes=etiquettes, gris=prep["cout"].gris.astype(np.float32), n_mesures=prep["n_mesures"])
            print(json.dumps(r), flush=True)
