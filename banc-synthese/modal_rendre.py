"""Rendu d'une scène du banc sur un GPU Modal, avec le Blender officiel pour Linux de la version prévue par la scène
(`blender` dans `scene.json` : 4.2.8 par défaut, 5.2.6 pour les scènes réalistes).

Lancer depuis `banc-synthese/`, après `banc.preparer` :
    modal run modal_rendre.py --scene s01_sphere_coupee [--poses 0,40] [--echantillons 1024] [--graine 2]
        [--options "--caustiques 0" --essai sans_caustiques]
Envoie `verite/scene.json` et `verite/geometrie.npz` dans le volume, rend sur un seul GPU, puis rapatrie
`verite/brut/` en une archive. Pour les scènes réalistes, ne rendre ici que quelques poses d'essai : les 84 poses se
rendent sur Vulcan (`cluster/rendre.sbatch`).
"""

import json
import os
import subprocess
import tarfile
import time
from pathlib import Path

import modal

VERSIONS = {
    "4.2": ("4.2.8", "238812c5be9ac53e69c833eaf8b6d78990a6d6b1e50a5300db20782581015167"),
    "5.2": ("5.2.6", "cb46b4a3f2cb033e4a1813d024ca5b184bd8738194e5aca8e6d313cd8a4cde4e"),
}
GPU = os.environ.get("GPU_BANC", "L40S")
ENTREES = ("scene.json", "geometrie.npz")


def archive(branche):
    version = VERSIONS[branche][0]
    return f"blender-{version}-linux-x64"


def image_blender(branche):
    version, sha = VERSIONS[branche]
    nom = archive(branche)
    return (
        modal.Image.debian_slim(python_version="3.12")
        .apt_install("wget", "xz-utils", "libxrender1", "libxi6", "libxkbcommon0", "libsm6", "libxxf86vm1",
                     "libxfixes3", "libgl1", "libegl1", "libglib2.0-0", "libx11-6", "libxext6",
                     *(() if branche == "4.2" else ("libwayland-client0", "libwayland-cursor0", "libwayland-egl1")))
        .run_commands(
            f"wget -q https://download.blender.org/release/Blender{branche}/{nom}.tar.xz -O /tmp/b.tar.xz",
            f"echo '{sha}  /tmp/b.tar.xz' | sha256sum -c -",
            "tar -xJf /tmp/b.tar.xz -C /opt && rm /tmp/b.tar.xz",
            f"/opt/{nom}/blender -b --factory-startup --version",
        )
        .add_local_file(Path(__file__).parent / "blender" / "rendre.py", "/root/rendre.py")
    )


app = modal.App("banc-synthese")
volume = modal.Volume.from_name("banc-synthese", create_if_missing=True)


def rendre(branche, nom, poses, echantillons, graine, cle, options):
    verite = Path("/tmp") / nom / "verite"
    verite.mkdir(parents=True, exist_ok=True)
    entree = Path("/vol") / cle / "entree"
    for f in ENTREES:
        (verite / f).write_bytes((entree / f).read_bytes())
    if (entree / "textures").exists():
        (verite / "textures").mkdir(exist_ok=True)
        for t in (entree / "textures").iterdir():
            (verite / "textures" / t.name).write_bytes(t.read_bytes())
    sortie = Path("/vol") / cle / "brut"
    sortie.mkdir(parents=True, exist_ok=True)
    commande = [f"/opt/{archive(branche)}/blender", "-b", "--factory-startup", "--python-exit-code", "1",
                "-P", "/root/rendre.py", "--", str(verite), "--gpu", "--sortie", str(sortie)]
    if poses:
        commande += ["--poses", *map(str, poses)]
    if echantillons:
        commande += ["--echantillons", str(echantillons)]
    if graine:
        commande += ["--graine", str(graine)]
    commande += list(options)
    subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"])
    debut = time.time()
    with subprocess.Popen(commande, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as p:
        for ligne in p.stdout:
            if ligne.startswith(("pose", "GPU", "Error", "Traceback", "RuntimeError")) or "rror" in ligne:
                print(ligne.rstrip(), flush=True)
    if p.returncode:
        volume.commit()
        raise RuntimeError(f"blender a échoué, code {p.returncode}")
    duree = time.time() - debut
    with tarfile.open(Path("/vol") / cle / "brut.tar", "w") as a:
        a.add(sortie, arcname="brut")
    volume.commit()
    return f"{nom} : rendu en {duree:.0f} s sur {GPU} avec Blender {VERSIONS[branche][0]}"


@app.function(image=image_blender("4.2"), gpu=GPU, timeout=6 * 3600, volumes={"/vol": volume}, cpu=8)
def rendre_42(nom: str, poses: list, echantillons: int, graine: int = 0, cle: str = "", options: list = ()) -> str:
    return rendre("4.2", nom, poses, echantillons, graine, cle, options)


@app.function(image=image_blender("5.2"), gpu=GPU, timeout=6 * 3600, volumes={"/vol": volume}, cpu=8,
              memory=65536)
def rendre_52(nom: str, poses: list, echantillons: int, graine: int = 0, cle: str = "", options: list = ()) -> str:
    return rendre("5.2", nom, poses, echantillons, graine, cle, options)


@app.local_entrypoint()
def main(scene: str, poses: str = "", echantillons: int = 0, graine: int = 0, options: str = "", essai: str = "",
         garder_distant: bool = False):
    banc = Path(os.environ["MATERIALS_SEG_DATA"]) / os.environ.get("MATSEG_BANC", "synthetic")
    verite = banc / scene / "verite"
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    branche = desc.get("blender", "4.2")
    liste = [int(x) for x in poses.split(",")] if poses else []
    if desc.get("verite_par_tier") and (not liste or len(liste) > 3):
        raise SystemExit("scène réaliste : 1 à 3 poses d'essai sur Modal, les 84 poses se rendent sur Vulcan")
    cle = f"{scene}_{essai}" if essai else f"{scene}_graine{graine}" if graine else scene
    destination = banc / "essais" / cle if cle != scene else verite
    destination.mkdir(parents=True, exist_ok=True)
    with volume.batch_upload(force=True) as envoi:
        for f in ENTREES:
            envoi.put_file(str(verite / f), f"/{cle}/entree/{f}")
        for t in sorted((verite / "textures").glob("*")) if (verite / "textures").exists() else []:
            envoi.put_file(str(t), f"/{cle}/entree/textures/{t.name}")
    fonction = {"4.2": rendre_42, "5.2": rendre_52}[branche]
    print(fonction.remote(scene, liste, echantillons, graine, cle, options.split()))
    debut = time.time()
    chemin = destination / "brut.tar"
    with open(chemin, "wb") as f:
        for morceau in volume.read_file(f"/{cle}/brut.tar"):
            f.write(morceau)
    with tarfile.open(chemin) as t:
        t.extractall(destination, filter="data")
    chemin.unlink()
    print(f"brut rapatrié dans {destination / 'brut'} en {time.time() - debut:.0f} s")
    if not garder_distant:
        volume.remove_file(f"/{cle}", recursive=True)
