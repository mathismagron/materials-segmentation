"""E015 : lance une commande de `matseg` sur un GPU Modal (https://modal.com), pour les mesures de vitesse.

N'envoie que le dossier `matseg/`. Les extraits de MARTINE (CC BY 4.0) sont dans le Volume `matseg-extraits`, les
sorties reviennent par le Volume `matseg-sorties`. Depuis ce dossier :

    modal volume put matseg-extraits $MATERIALS_SEG_DATA/derived/extraits/rock_d8.npz /rock_d8.npz
    GPU=L4 modal run modal_vitesse.py python -m matseg.vitesse mesurer rock_d8 --moteur torch --suffixe _gpu
    modal volume get matseg-sorties E015_vitesse runs/E015_gpu
"""

import os
import shlex
import subprocess
import time

import modal

GPU = os.environ.get("GPU", "T4")
PAQUETS = ["torch", "numpy", "scipy", "matplotlib", "trimesh", "openexr", "embreex"]
image = modal.Image.debian_slim(python_version="3.13").uv_pip_install(*PAQUETS).add_local_dir("matseg", "/root/work/matseg", ignore=["**/__pycache__"])
app = modal.App("matseg-vitesse", image=image)
extraits = modal.Volume.from_name("matseg-extraits", create_if_missing=True)
sorties = modal.Volume.from_name("matseg-sorties", create_if_missing=True)


@app.function(gpu=GPU, cpu=8, memory=32768, timeout=3600, volumes={"/extraits": extraits, "/root/work/runs": sorties})
def run(cmd: str):
    debut = time.time()
    subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"])
    code = subprocess.run(shlex.split(cmd), cwd="/root/work", env={**os.environ, "MATSEG_EXTRAITS": "/extraits"}).returncode
    sorties.commit()
    print(f"temps dans le conteneur : {time.time() - debut:.1f} s", flush=True)
    if code:
        raise SystemExit(code)


@app.local_entrypoint()
def main(*args):
    debut = time.time()
    run.remote(shlex.join(args))
    print(f"temps total vu du PC : {time.time() - debut:.1f} s", flush=True)
