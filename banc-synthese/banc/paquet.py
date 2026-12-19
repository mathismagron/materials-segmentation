"""Archive à envoyer sur le cluster : script Blender, script SLURM, liste des scènes et leur scene.json et
geometrie.npz (préparés par banc.preparer). Écrit `synthetic/cluster/banc.tar`.

    uv run python -m banc.paquet [scenes...]
"""

import argparse
import tarfile
from pathlib import Path

from banc.commun import synthetique
from banc.scenes import SCENES

ICI = Path(__file__).resolve().parents[1]


def principal():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("scenes", nargs="*", default=list(SCENES))
    a = ap.parse_args()
    sortie = synthetique() / "cluster" / "banc.tar"
    sortie.parent.mkdir(parents=True, exist_ok=True)
    liste = sortie.parent / "scenes.txt"
    liste.write_text("".join(f"{s}\n" for s in a.scenes), encoding="utf-8", newline="\n")
    with tarfile.open(sortie, "w") as archive:
        archive.add(ICI / "blender" / "rendre.py", "banc/rendre.py")
        script = (ICI / "cluster" / "rendre.sbatch").read_text(encoding="utf-8")
        script = script.replace("--array=0-11", f"--array=0-{len(a.scenes) - 1}")
        chemin_script = sortie.parent / "rendre.sbatch"
        chemin_script.write_text(script, encoding="utf-8", newline="\n")
        archive.add(chemin_script, "banc/rendre.sbatch")
        archive.add(liste, "banc/scenes.txt")
        for s in a.scenes:
            verite = synthetique() / s / "verite"
            for nom in ("scene.json", "geometrie.npz"):
                archive.add(verite / nom, f"banc/{s}/verite/{nom}")
    print(f"{sortie} : {len(a.scenes)} scènes, {sortie.stat().st_size / 1e6:.0f} Mo")


if __name__ == "__main__":
    principal()
