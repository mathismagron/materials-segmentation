"""Prépare les archives du lot dev2 à 24 poses pour le dépôt de données, sans rien envoyer.

Même rangement que `verdict-affinite/` : `<scene>/d8.tar`, `<scene>/verite.tar`, `commun.tar`, `README.md`, et la liste
`empreintes.sha256`. Les chemins dans les archives partent du dossier du jeu, comme `donnees/donnees/paquets.py`. Ni les
rendus bruts, ni la version 1 n'y entrent. Lancer depuis `banc-synthese/`, avec MATERIALS_SEG_DATA posée :
    uv run python ../methode-affinite-contexte/dev2/archiver.py <dossier de sortie> <scenes>
`--a-part` range une scène dans `a_decider/`, hors du dossier à envoyer : `d11_bougeoir`, voir sa licence.
"""

import argparse
import hashlib
import os
import sys
import tarfile
from pathlib import Path

ICI = Path(__file__).resolve().parent
RACINE = Path(os.environ["MATERIALS_SEG_DATA"])
LOT, PLUS = RACINE / "dev2-affinite", RACINE / "dev2-affinite-24"
POSES = sorted([0, 8, 10, 13, 24, 73, 77, 83] + [2, 20, 26, 28, 35, 38, 42, 43, 52, 55, 58, 60, 61, 67, 69, 76])
CARTES = {"albedo.exr", "materiau.png", "normale.exr", "profondeur.exr", "purete.png", "rugosite.exr"}


def liste(*dossiers):
    """Fichiers de plusieurs dossiers, par chemin relatif au jeu. Un fichier présent deux fois est une erreur."""
    sortie = {}
    for base, dossier in dossiers:
        for f in sorted((base / dossier).rglob("*")):
            if f.is_file() and "brut" not in f.parts:
                assert sortie.setdefault(f.relative_to(base).as_posix(), f) == f, f
    return dict(sorted(sortie.items()))


def images(nom):
    m = f"{nom}/mvps/d8"
    f = liste((LOT, m), (LOT, f"{nom}/gt"), (PLUS, f"{m}/images"), (PLUS, f"{m}/dark"))
    attendus = {f"{m}/images/pose_{k:02d}/lighting_{j:02d}.exr" for k in POSES for j in range(30)}
    attendus |= {f"{m}/dark/pose_{k:02d}.exr" for k in POSES} | {f"{m}/masks/pose_{k:02d}.png" for k in POSES}
    attendus |= {f"{m}/sfm.json", f"{nom}/gt/gt.ply", f"{nom}/gt/gt_pcd.npy"}
    if set(f) != attendus:
        raise SystemExit(f"{nom} : {len(attendus - set(f))} fichiers manquants, {len(set(f) - attendus)} en trop")
    return f


def verite(nom):
    f = liste((LOT, f"{nom}/verite"))
    manque = {f"{nom}/verite/d8/pose_{k:02d}/{c}" for k in POSES for c in CARTES} - set(f)
    if manque:
        raise SystemExit(f"{nom} : vérité incomplète, {len(manque)} cartes manquantes")
    return f


def commun():
    return {**liste((LOT, "calibration"), (PLUS, "docs")),
            **{f"sources/{f}": LOT / "sources" / f for f in ("reglages_martine.json", "rock_albedo.json", "rock_albedo.npy",
                                                             "rock_decime.ply")}}


def archiver(fichiers, chemin):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(chemin, "w", format=tarfile.PAX_FORMAT) as t:
        for nom, source in fichiers.items():
            t.add(source, arcname=nom, recursive=False, filter=anonyme)
    print(f"{chemin} : {len(fichiers)} fichiers, {chemin.stat().st_size / 1e6:.0f} Mo", flush=True)


def anonyme(fiche):
    fiche.uid = fiche.gid = 0
    fiche.uname = fiche.gname = ""
    return fiche


def empreintes(dossier):
    lignes = []
    for f in sorted(x for x in dossier.rglob("*") if x.is_file() and x.name != "empreintes.sha256"):
        with open(f, "rb") as flux:
            lignes.append(f"{hashlib.file_digest(flux, 'sha256').hexdigest()}  {f.relative_to(dossier).as_posix()}\n")
    (dossier / "empreintes.sha256").write_text("".join(lignes), encoding="utf-8", newline="\n")
    print(f"{len(lignes)} empreintes dans {dossier / 'empreintes.sha256'}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sortie", type=Path)
    ap.add_argument("scenes", nargs="*")
    ap.add_argument("--a-part", action="store_true")
    ap.add_argument("--clore", action="store_true", help="à la fin : commun.tar, README.md et empreintes")
    a = ap.parse_args()
    dossier = a.sortie / ("a_decider" if a.a_part else "dev2-affinite")
    for scene in a.scenes:
        archiver(images(scene), dossier / scene / "d8.tar")
        archiver(verite(scene), dossier / scene / "verite.tar")
    if a.clore:
        archiver(commun(), dossier / "commun.tar")
        (dossier / "README.md").write_bytes((ICI / "README_donnees.md").read_bytes())
        empreintes(dossier)
