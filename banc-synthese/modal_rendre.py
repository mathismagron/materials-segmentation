"""Rendu d'une scène du banc sur un GPU Modal, avec le Blender 4.2.8 officiel pour Linux.

Lancer depuis `banc-synthese/`, après `banc.preparer` :
    modal run modal_rendre.py --scene s01_sphere_coupee [--poses 0,40] [--echantillons 1024] [--graine 2]
        [--options "--caustiques 0" --essai sans_caustiques]
Envoie `verite/scene.json` et `verite/geometrie.npz`, rend sur un seul GPU, puis rapatrie `verite/brut/` en une archive.
"""

import os
import subprocess
import tarfile
import time
from pathlib import Path

import modal

VERSION = "4.2.8"
ARCHIVE = f"blender-{VERSION}-linux-x64"
SHA256 = "238812c5be9ac53e69c833eaf8b6d78990a6d6b1e50a5300db20782581015167"
GPU = os.environ.get("GPU_BANC", "L40S")

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("wget", "xz-utils", "libxrender1", "libxi6", "libxkbcommon0", "libsm6", "libxxf86vm1",
                 "libxfixes3", "libgl1", "libegl1", "libglib2.0-0", "libx11-6", "libxext6")
    .run_commands(
        f"wget -q https://download.blender.org/release/Blender4.2/{ARCHIVE}.tar.xz -O /tmp/b.tar.xz",
        f"echo '{SHA256}  /tmp/b.tar.xz' | sha256sum -c -",
        "tar -xJf /tmp/b.tar.xz -C /opt && rm /tmp/b.tar.xz",
        f"/opt/{ARCHIVE}/blender -b --factory-startup --version",
    )
    .add_local_file(Path(__file__).parent / "blender" / "rendre.py", "/root/rendre.py")
)
app = modal.App("banc-synthese", image=image)
volume = modal.Volume.from_name("banc-synthese", create_if_missing=True)


@app.function(gpu=GPU, timeout=6 * 3600, volumes={"/vol": volume}, cpu=8)
def rendre(nom: str, fichiers: dict, poses: list, echantillons: int, graine: int = 0, cle: str = "",
           options: list = ()) -> str:
    verite = Path("/tmp") / nom / "verite"
    verite.mkdir(parents=True, exist_ok=True)
    for f, contenu in fichiers.items():
        (verite / f).write_bytes(contenu)
    cle = cle or nom
    sortie = Path("/vol") / cle / "brut"
    sortie.mkdir(parents=True, exist_ok=True)
    commande = [f"/opt/{ARCHIVE}/blender", "-b", "--factory-startup", "--python-exit-code", "1",
                "-P", "/root/rendre.py", "--", str(verite), "--gpu", "--sortie", str(sortie)]
    if poses:
        commande += ["--poses", *map(str, poses)]
    if echantillons:
        commande += ["--echantillons", str(echantillons)]
    if graine:
        commande += ["--graine", str(graine)]
    commande += list(options)
    debut = time.time()
    with subprocess.Popen(commande, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as p:
        for ligne in p.stdout:
            if ligne.startswith(("pose", "GPU", "Error", "Traceback", "RuntimeError")) or "rror" in ligne:
                print(ligne.rstrip(), flush=True)
    if p.returncode:
        volume.commit()
        raise RuntimeError(f"blender a échoué, code {p.returncode}")
    duree = time.time() - debut
    with tarfile.open(Path("/vol") / cle / "brut.tar", "w") as archive:
        archive.add(sortie, arcname="brut")
    volume.commit()
    return f"{nom} : rendu en {duree:.0f} s sur {GPU}"


@app.local_entrypoint()
def main(scene: str, poses: str = "", echantillons: int = 0, graine: int = 0, options: str = "", essai: str = "",
         garder_distant: bool = False):
    verite = Path(os.environ["MATERIALS_SEG_DATA"]) / "synthetic" / scene / "verite"
    fichiers = {f: (verite / f).read_bytes() for f in ("scene.json", "geometrie.npz")}
    liste = [int(x) for x in poses.split(",")] if poses else []
    cle = f"{scene}_{essai}" if essai else f"{scene}_graine{graine}" if graine else scene
    destination = verite.parents[1] / "essais" / cle if cle != scene else verite
    destination.mkdir(parents=True, exist_ok=True)
    print(rendre.remote(scene, fichiers, liste, echantillons, graine, cle, options.split()))
    debut = time.time()
    archive = destination / "brut.tar"
    with open(archive, "wb") as f:
        for morceau in volume.read_file(f"/{cle}/brut.tar"):
            f.write(morceau)
    with tarfile.open(archive) as t:
        t.extractall(destination, filter="data")
    archive.unlink()
    print(f"brut rapatrié dans {destination / 'brut'} en {time.time() - debut:.0f} s")
    if not garder_distant:
        volume.remove_file(f"/{cle}", recursive=True)
