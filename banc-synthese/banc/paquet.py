"""Archive à envoyer sur Vulcan : tout ce qu'il faut pour rendre, finaliser, vérifier et publier sur place.

Contenu de `synthetic/cluster/banc.tar` (chemins relatifs au dossier où on l'extrait, qui sert de
`MATERIALS_SEG_DATA` sur le cluster) :
- `code/` (banc-synthese sans environnement) et `donnees_code/` (paquet donnees, pour publier)
- `rendre.sbatch` (une tâche GPU par morceau de poses), `finaliser.sbatch` (une tâche processeur par scène),
  `tester_blender.sbatch`, `taches.txt`, `scenes.txt`. `code/cluster/installer.sh` puis `code/cluster/lancer.sh`
  enchaînent tout, publication sur Hugging Face comprise
- `synthetic/<scene>/verite/` : scene.json, geometrie.npz, maillage_donne.npz s'il existe
- `synthetic/sources/`, `synthetic/docs/mvps_led_exclusions.json` (pour garder les scènes déjà publiées)
- de MARTINE, ce que lit `banc.finaliser` : le sfm.json de rock en d8, la calibration des LED, les exclusions

    uv run python -m banc.paquet s09_relief s10_sneaker [--morceaux 4]
"""

import argparse
import io
import json
import tarfile
from pathlib import Path

from banc.commun import OBJET_MODELE, martine, synthetique
from banc.scenes import SCENES

ICI = Path(__file__).resolve().parents[1]
EXCLUS = {".venv", "__pycache__", ".pytest_cache"}


def ajouter_dossier(archive, dossier, nom):
    """Ajoute un dossier, avec des fins de ligne Unix pour les scripts (une copie Windows peut les avoir en CRLF)."""
    for chemin in sorted(dossier.rglob("*")):
        if not chemin.is_file() or EXCLUS & set(chemin.relative_to(dossier).parts):
            continue
        arcname = f"{nom}/{chemin.relative_to(dossier).as_posix()}"
        if chemin.suffix in (".sh", ".sbatch", ".py", ".txt", ".toml"):
            contenu = chemin.read_bytes().replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(arcname)
            info.size, info.mode = len(contenu), 0o755 if chemin.suffix == ".sh" else 0o644
            archive.addfile(info, io.BytesIO(contenu))
        else:
            archive.add(chemin, arcname)


def taches(scenes, morceaux):
    """Lignes de taches.txt : scène, première pose, dernière pose, version de Blender. Les scènes réalistes sont
    coupées en `morceaux` tâches pour aller plus vite en parallèle."""
    lignes = []
    for s in scenes:
        desc = json.loads((synthetique() / s / "verite" / "scene.json").read_text(encoding="utf-8"))
        n = len(desc["poses"])
        k = morceaux if desc.get("verite_par_tier") else 1
        bornes = [round(i * n / k) for i in range(k + 1)]
        lignes += [f"{s} {a} {b - 1} {desc.get('blender', '4.2')}" for a, b in zip(bornes, bornes[1:])]
    return lignes


def script(nom, n_taches, dossier):
    texte = (ICI / "cluster" / nom).read_text(encoding="utf-8").replace("--array=0-0", f"--array=0-{n_taches - 1}")
    chemin = dossier / nom
    chemin.write_text(texte, encoding="utf-8", newline="\n")
    return chemin


def principal():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenes", nargs="*", default=list(SCENES))
    ap.add_argument("--morceaux", type=int, default=4, help="tâches GPU par scène réaliste")
    a = ap.parse_args()
    dossier = synthetique() / "cluster"
    dossier.mkdir(parents=True, exist_ok=True)
    sortie = dossier / "banc.tar"
    lignes = taches(a.scenes, a.morceaux)
    (dossier / "taches.txt").write_text("".join(f"{x}\n" for x in lignes), encoding="utf-8", newline="\n")
    (dossier / "scenes.txt").write_text("".join(f"{s}\n" for s in a.scenes), encoding="utf-8", newline="\n")
    with tarfile.open(sortie, "w") as archive:
        ajouter_dossier(archive, ICI, "code")
        ajouter_dossier(archive, ICI.parent / "donnees", "donnees_code")
        archive.add(script("rendre.sbatch", len(lignes), dossier), "rendre.sbatch")
        archive.add(script("finaliser.sbatch", len(a.scenes), dossier), "finaliser.sbatch")
        archive.add(script("tester_blender.sbatch", 1, dossier), "tester_blender.sbatch")
        archive.add(dossier / "taches.txt", "taches.txt")
        archive.add(dossier / "scenes.txt", "scenes.txt")
        for s in a.scenes:
            verite = synthetique() / s / "verite"
            for nom in ("scene.json", "geometrie.npz", "maillage_donne.npz"):
                if (verite / nom).exists():
                    archive.add(verite / nom, f"synthetic/{s}/verite/{nom}")
            if (verite / "textures").exists():
                ajouter_dossier(archive, verite / "textures", f"synthetic/{s}/verite/textures")
        ajouter_dossier(archive, synthetique() / "sources", "synthetic/sources")
        exclusions = synthetique() / "docs" / "mvps_led_exclusions.json"
        if exclusions.exists():
            archive.add(exclusions, "synthetic/docs/mvps_led_exclusions.json")
        archive.add(martine() / OBJET_MODELE / "mvps" / "d8" / "sfm.json", f"martine/{OBJET_MODELE}/mvps/d8/sfm.json")
        for f in ("anisotropic.json", "isotropic.json", "README.md"):
            archive.add(martine() / "calibration" / "lights" / f, f"martine/calibration/lights/{f}")
        archive.add(martine() / "docs" / "mvps_led_exclusions.json", "martine/docs/mvps_led_exclusions.json")
    print(f"{sortie} : {len(a.scenes)} scènes, {len(lignes)} tâches GPU, {sortie.stat().st_size / 1e6:.0f} Mo")


if __name__ == "__main__":
    principal()
