"""Lanceur Modal GPU dedie a `methode-reseau-regions/` (`matseg-neural-regions`).

Respecte strictement l'hygiene Modal :
- Toujours executer avec `$env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"` et `--profile xelemasmurf`.
- Volumes persistants : `matseg-regions-data` (caches `.npz` compacts) et `matseg-regions-out` (checkpoints/sorties).
- Debug rapide sur T4 (`0,54 $/h`), entrainement sur L40S (`1,99 $/h`).
"""

from __future__ import annotations

import os
from pathlib import Path

import modal

APP_NAME = "matseg-neural-regions"
VOL_DATA_NAME = "matseg-regions-data"
VOL_OUT_NAME = "matseg-regions-out"

app = modal.App(APP_NAME)
vol_data = modal.Volume.from_name(VOL_DATA_NAME, create_if_missing=True)
vol_out = modal.Volume.from_name(VOL_OUT_NAME, create_if_missing=True)

_HERE = Path(__file__).resolve().parent

image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("torch", "numpy", "scipy", "pillow")
    .add_local_dir(str(_HERE / "src" / "reseau_regions"), remote_path="/app/src/reseau_regions")
)


def _run_train(run_name: str, steps: int, graphs_per_step: int, lr: float, seed: int, max_minutes: float, eval_every: int, resume: bool, init_ckpt: str = "") -> dict:
    import sys

    sys.path.insert(0, "/app/src")
    import torch
    from reseau_regions.entrainement import entrainer_modele

    print(f"[modal] GPU={torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu'} run={run_name} init_ckpt={init_ckpt or 'none'}", flush=True)
    out_dir = Path("/out") / run_name
    init_p = (Path("/out") / init_ckpt) if init_ckpt else None
    res = entrainer_modele(
        out_dir=out_dir,
        steps=steps,
        graphs_per_step=graphs_per_step,
        lr=lr,
        seed=seed,
        device_str="cuda",
        amp=True,
        max_minutes=max_minutes,
        eval_every=eval_every,
        resume=resume,
        init_ckpt=init_p,
    )
    vol_out.commit()
    return res


@app.function(
    image=image,
    gpu="T4",
    timeout=1800,
    volumes={"/data": vol_data, "/out": vol_out},
    env={"PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"},
)
def train_t4(
    run_name: str = "debug_t4",
    steps: int = 120,
    graphs_per_step: int = 4,
    lr: float = 4e-4,
    seed: int = 42,
    max_minutes: float = 8.0,
    eval_every: int = 60,
    resume: bool = False,
) -> dict:
    return _run_train(run_name, steps, graphs_per_step, lr, seed, max_minutes, eval_every, resume)


@app.function(
    image=image,
    gpu="L40S",
    timeout=3600,
    volumes={"/data": vol_data, "/out": vol_out},
    env={"PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"},
)
def train_l40s(
    run_name: str = "phase1_l40s",
    steps: int = 2500,
    graphs_per_step: int = 4,
    lr: float = 4e-4,
    seed: int = 42,
    max_minutes: float = 20.0,
    eval_every: int = 250,
    resume: bool = True,
    init_ckpt: str = "",
) -> dict:
    return _run_train(run_name, steps, graphs_per_step, lr, seed, max_minutes, eval_every, resume, init_ckpt=init_ckpt)


@app.local_entrypoint()
def main(
    gpu: str = "T4",
    run_name: str = "debug_t4",
    steps: int = 120,
    graphs_per_step: int = 4,
    lr: float = 4e-4,
    seed: int = 42,
    max_minutes: float = 8.0,
    eval_every: int = 60,
    resume: bool = False,
    init_ckpt: str = "",
) -> None:
    if gpu.upper() == "L40S":
        res = train_l40s.remote(
            run_name=run_name, steps=steps, graphs_per_step=graphs_per_step,
            lr=lr, seed=seed, max_minutes=max_minutes, eval_every=eval_every, resume=resume, init_ckpt=init_ckpt,
        )
    else:
        res = train_t4.remote(
            run_name=run_name, steps=steps, graphs_per_step=graphs_per_step,
            lr=lr, seed=seed, max_minutes=max_minutes, eval_every=eval_every, resume=resume,
        )
    print("TERMINE:", res)
