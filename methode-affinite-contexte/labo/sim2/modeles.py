"""Modèles 3D libres d'Objaverse pour l'entraînement : licence relue pour chacun, modèles d'évaluation exclus.

python -m labo.sim2.modeles <dossier> --n 3000 [--graine 2]
Écrit `<dossier>/glbs/...` et `<dossier>/modeles.json` : catégorie LVIS, titre, auteur, page et licence de chaque modèle. Seules les licences qui permettent la
republication d'une œuvre dérivée avec attribution sont gardées (CC BY et CC0).
"""

import argparse
import gzip
import json
import random
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

DEPOT = "allenai/objaverse"
LIBRES = {"by", "cc0"}
RACINE = Path(__file__).resolve().parents[3]
# Plus de poids à ce que MARTINE et nos usages montrent : contenants, outils, jouets, chaussures, petits appareils
CHAUSSURES = ("shoe", "boot", "sandal_(type_of_shoe)", "flip-flop_(sandal)", "slipper_(footwear)", "ski_boot", "legging_(clothing)")


def exclus():
    """Tout identifiant cité par le banc, `dev2` et les verdicts : ces modèles jugent, ils n'entraînent pas."""
    s = set()
    for d in ("methode-affinite-contexte/verdict", "methode-affinite-contexte/verdict2", "methode-affinite-contexte/dev2",
              "methode-affinite-contexte/affinite_contexte", "banc-synthese", "docs"):
        for f in (RACINE / d).rglob("*"):
            if f.suffix in (".py", ".json", ".md"):
                s |= set(re.findall(r"\b[0-9a-f]{32}\b", f.read_text(encoding="utf-8", errors="ignore")))
    return s


def principal(a):
    from huggingface_hub import hf_hub_download, snapshot_download

    lire = lambda f: json.load(gzip.open(hf_hub_download(DEPOT, f, repo_type="dataset")))
    lvis, chemins = lire("lvis-annotations.json.gz"), lire("object-paths.json.gz")
    hors = exclus()
    print(len(hors), "modèles d'évaluation exclus", flush=True)
    meta = Path(snapshot_download(DEPOT, repo_type="dataset", allow_patterns="metadata/*.json.gz", max_workers=16)) / "metadata"
    du_lvis = {u: c for c, l in lvis.items() for u in l}

    def un(f):
        with gzip.open(f) as h:
            return {u: {"licence": m.get("license"), "titre": m.get("name"), "auteur": (m.get("user") or {}).get("displayName") or (m.get("user") or {}).get("username"),
                        "page": m.get("viewerUrl"), "categorie": du_lvis[u], "faces": m.get("faceCount")} for u, m in json.load(h).items() if u in du_lvis}

    fiches = {}
    with ThreadPoolExecutor(4) as ex:
        for d in ex.map(un, sorted(meta.glob("*.json.gz"))):
            fiches.update(d)
    libres = {u: m for u, m in fiches.items() if m["licence"] in LIBRES and u not in hors and 300 <= (m["faces"] or 0) <= 600_000}
    par = {}
    for u, m in sorted(libres.items()):
        par.setdefault(m["categorie"], []).append(u)
    print(len(fiches), "fiches", len(libres), "libres", len(par), "catégories", {c: len(par.get(c, [])) for c in CHAUSSURES}, flush=True)
    alea, pris = random.Random(a.graine), {}
    for c in CHAUSSURES:  # toutes les chaussures
        for u in par.get(c, []):
            pris[u] = libres[u]
    cats = sorted(par)
    while len(pris) < a.n:
        u = alea.choice(par[alea.choice(cats)])
        pris[u] = libres[u]

    def copier(u):
        try:
            hf_hub_download(DEPOT, chemins[u], repo_type="dataset", local_dir=a.dossier)
            return u
        except Exception as e:
            print(u, type(e).__name__, flush=True)

    with ThreadPoolExecutor(24) as ex:
        bons = [u for u in ex.map(copier, sorted(pris)) if u]
    (a.dossier / "modeles.json").write_text(json.dumps({u: {**pris[u], "chemin": chemins[u]} for u in bons}, ensure_ascii=False, indent=0), encoding="utf-8")
    print(len(bons), "modèles copiés", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dossier", type=Path)
    p.add_argument("--n", type=int, default=3000)
    p.add_argument("--graine", type=int, default=2)
    principal(p.parse_args())
