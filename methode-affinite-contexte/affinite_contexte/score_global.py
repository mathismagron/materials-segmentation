"""Score global S de la mission du 2026-12-24 : moyenne de sept termes, un seul réseau, une seule lecture, un seul calage.

Définition fixée avant tout essai et recopiée dans le tracker. Elle ne change plus.
Entrée : le `scores.json` écrit par `notation.py`, ou un fichier de `resultats/`.
"""

import argparse
import json
from pathlib import Path

CIBLES = {"realistes": 0.90, "banc_sans_bol": 0.96, "bol": 0.95, "moka": 0.92, "sneakers": 0.65, "lego": 0.93,
          "temoins": 1.00}


def _moyenne(lignes, champ="ari"):
    lignes = list(lignes)
    if not lignes or not all(lignes):
        return None  # un cas manquant ne se remplace pas : le score n'existe pas
    return sum(l[champ] for l in lignes) / len(lignes)


def termes(s):
    banc, temoins = s["banc_poses"], list(s["temoins"].values())
    return {
        "realistes": _moyenne(s["realistes_v8"].values()),
        "banc_sans_bol": _moyenne(v for k, v in banc.items() if not k.startswith("s07")),
        "bol": _moyenne(v for k, v in banc.items() if k.startswith("s07")),
        "moka": _moyenne(s["moka"].values()),
        "sneakers": _moyenne(s["sneakers"].values()),
        "lego": _moyenne(s["lego"].values()),
        "temoins": sum(v["K"] == 1 for v in temoins) / len(temoins) if temoins and all(temoins) else None,
    }


def score(s):
    """S, ou None s'il manque un cas."""
    t = termes(s)
    return None if any(v is None for v in t.values()) else sum(t.values()) / len(t)


def a_cote(s):
    """Mesures suivies à côté de S : elles n'y entrent pas, mais font partie des cibles."""
    banc, lego = list(s["banc_poses"].values()), s["lego"]["lego"]
    forte = {k: (round(v["delta"], 3), v["K"]) for k, v in s["recoloration"].items() if k.endswith("noniso3x")}
    return {"msym_realistes": _moyenne(s["realistes_v8"].values(), "msym"), "ari_banc_43": _moyenne(banc),
            "k_exacts_43": sum(v["K"] == v["Kt"] for v in banc if v),
            "ari_realistes_v1": _moyenne(s["realistes_v1"].values()), "k_lego": lego["K"] if lego else None,
            "recoloration_forte": forte}


def lire(chemin):
    chemin = Path(chemin)
    return json.loads((chemin / "scores.json" if chemin.is_dir() else chemin).read_text(encoding="utf-8"))


def ligne(nom, s):
    f = lambda v: "  --  " if v is None else f"{v:6.3f}"
    return f"{nom:28s} S={f(score(s))} | " + "  ".join(f"{k} {f(v)}" for k, v in termes(s).items())


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("fichiers", nargs="+", help="dossiers de prédictions notés, ou fichiers de scores")
    p.add_argument("--cote", action="store_true", help="affiche aussi les mesures suivies à côté de S")
    a = p.parse_args()
    for c in a.fichiers:
        s = lire(c)
        print(ligne(Path(c).stem if Path(c).suffix else "/".join(Path(c).parts[-2:]), s))
        if a.cote:
            print("   ", {k: round(v, 3) if isinstance(v, float) else v for k, v in a_cote(s).items()})
