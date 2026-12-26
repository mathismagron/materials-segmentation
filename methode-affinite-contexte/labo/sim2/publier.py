"""Range ce qui mérite d'être gardé d'E076 dans un dossier prêt à publier : python -m labo.sim2.publier <dossier> [--racine ~/s]

Seulement des sources redistribuables : textures CC0, scans CC BY 4.0 de Google, modèles CC BY et CC0 d'Objaverse. `ATTRIBUTIONS.csv` cite chaque modèle, chaque scan et chaque texture."""

import argparse
import csv
import json
import shutil
import subprocess
from pathlib import Path

FICHE = """---
license: cc-by-4.0
---
# Simulateur E076 : scènes, matières, réseaux et point de départ

Produit par `methode-affinite-contexte/labo/sim2/` du dépôt https://github.com/mathismagron/materials-segmentation (fiches E076 à E084 de `TRACKER.md`, résumé dans `SIMULATEUR.md`).

| Élément | Contenu |
|---|---|
| `jumelles/` | 40 scènes identiques dans Blender, l'ancien simulateur et le nouveau : maillage, matières, caméras, LED, rendus de Blender (4 096 et 1 024 échantillons), mesures des deux simulateurs. C'est le « avant » |
| `temoin_corrige/` | **le lot à utiliser** : 998 scènes, graines 2000 à 2999, commit `4e31054`. Une recette par ligne (`recettes.jsonl`), les lectures d'entraînement (`rasters`), quelques scènes avant descripteurs (`brut`) |
| `temoin/` | premier lot témoin de 1 000 scènes, graines 1000 à 1999, commit `5957259`. La règle des métaux y était fausse : une scène touchée (1547) |
| `controle/` | scènes de contrôle, faites sur des modèles 3D absents du lot témoin |
| `textures/` | 476 textures libres à l'échelle, au format `Tuile` |
| `chaussures/` | 162 scans de chaussures de Google, réorientés et découpés |
| `poids/` | réseaux entraînés dessus : `N.pt` sur `temoin/`, `N2.pt` sur `temoin_corrige/` (fiche E084) |
| `ATTRIBUTIONS.csv` | auteur, page et licence de chaque modèle, scan et texture |

Une scène se refait à l'identique depuis sa recette avec `python -m labo.sim2.refaire`. **Ne pas entraîner sur `controle/`.** Aucun objet du banc, de `dev2` ni des verdicts n'y figure.

Licence de l'ensemble : CC BY 4.0. Les textures sont en CC0. Scans de chaussures : Google Scanned Objects, Copyright 2020 Google LLC, CC BY 4.0. Modèles : Objaverse 1.0, licences individuelles CC BY 4.0 ou CC0, modifiés
(échelle, découpe, matières).
"""


def tar(sortie, base, *noms):
    subprocess.run(["tar", "-C", str(base), "-I", "zstd -3 -T8", "-cf", str(sortie), *noms], check=True)
    print(sortie.name, round(sortie.stat().st_size / 1e9, 2), "Go", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path)
    p.add_argument("--racine", type=Path, default=Path.home() / "s")
    p.add_argument("--quoi", default="jumelles,temoin,textures,chaussures,attributions")
    p.add_argument("--lots", help="pour `temoin` : seulement ces dossiers")
    a = p.parse_args()
    r, d, quoi = a.racine, a.dossier, a.quoi.split(",")
    d.mkdir(parents=True, exist_ok=True)
    (d / "README.md").write_text(FICHE, encoding="utf-8")
    if "jumelles" in quoi:
        (d / "jumelles").mkdir(exist_ok=True)
        tar(d / "jumelles/scenes_et_rendus.tar.zst", r / "jum", ".")
        lots = sorted(x.name for x in (r / "cmp/lots").iterdir() if x.suffix in (".cache", ".ancien", ".neuf128"))
        tar(d / "jumelles/mesures.tar.zst", r / "cmp/lots", *lots)
        tar(d / "jumelles/cartes.tar.zst", r / "cmp", "echelle.json", *sorted(x.name for x in (r / "cmp").glob("lu_*")))
    if "temoin" in quoi:
        for nom, src in (("temoin", r / "final"), ("controle", r / "final_controle"), ("temoin_corrige", r / "livre")):
            if not src.exists() or (a.lots and nom not in a.lots.split(",")):
                continue
            (d / nom).mkdir(exist_ok=True)
            for part in sorted(src.iterdir()):
                if not part.is_dir():
                    continue
                shutil.copy(part / "recettes.jsonl", d / nom / f"recettes_{part.name}.jsonl")
                tar(d / nom / f"rasters_{part.name}.tar.zst", part, "rasters")
                if any((part / "brut").iterdir()):
                    tar(d / nom / f"brut_{part.name}.tar.zst", part, "brut")
    if "textures" in quoi:
        (d / "textures").mkdir(exist_ok=True)
        tar(d / "textures/tuiles.tar.zst", r / "textures", "tuiles")
    if "chaussures" in quoi:
        (d / "chaussures").mkdir(exist_ok=True)
        tar(d / "chaussures/cache.tar.zst", r / "chaussures", "cache")
    if "attributions" in quoi:
        from labo.sim2.chaussures import TABLE, scans
        from labo.sim2.textures import table

        with open(d / "ATTRIBUTIONS.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["type", "identifiant", "titre", "auteur", "licence", "page"])
            modeles = {}
            for f_ in (r / "glb/modeles.json", r / "pieces/modeles.json"):
                if f_.exists():
                    modeles |= json.loads(f_.read_text(encoding="utf-8"))
            for u, m in modeles.items():
                w.writerow(["modele", u, m["titre"], m["auteur"], {"by": "CC BY 4.0", "cc0": "CC0 1.0"}[m["licence"]], m["page"]])
            for n in scans(r / "chaussures"):
                w.writerow(["scan", n, n.replace("_", " "), "Google LLC (Google Scanned Objects)", "CC BY 4.0", TABLE["page"]])
            for i, e in table().items():
                w.writerow(["texture", i, e["famille"], e.get("auteur") or e["source"], e["licence"], e["page"]])
