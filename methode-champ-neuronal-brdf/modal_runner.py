"""Lanceur GPU Modal pour `Coarsened-SurfNBRDF` (app `matseg-surf-nbrdf`).

Usage obligatoire (profil `xelemasmurf` UNIQUEMENT, jamais `xelema`) :
    $env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"
    modal run --profile xelemasmurf modal_runner.py --gpu L40S --run-name phase1 --n-vues 8
"""

from __future__ import annotations

import os
from pathlib import Path
import time

import modal

APP_NAME = "matseg-surf-nbrdf"
DATA_VOL_NAME = "matseg-nbrdf-data"
OUT_VOL_NAME = "matseg-nbrdf-out"

app = modal.App(APP_NAME)
data_vol = modal.Volume.from_name(DATA_VOL_NAME, create_if_missing=True)
out_vol = modal.Volume.from_name(OUT_VOL_NAME, create_if_missing=True)

ROOT = Path(__file__).resolve().parent

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install(
        "torch",
        "numpy",
        "scipy",
        "pillow",
        "trimesh",
        "openexr",
        "matplotlib",
    )
    .add_local_dir(str(ROOT / "src" / "surf_nbrdf"), remote_path="/root/src/surf_nbrdf")
)


def _run_pipeline(
    run_name: str,
    n_vues: int,
    steps_stage1: int,
    steps_polish: int,
    scenes_csv: str,
    do_calibrate: bool,
    do_predict: bool,
    sans_nuls: bool,
    cache_subdir: str = "cache",
) -> dict:
    import json
    import sys

    sys.path.insert(0, "/root/src")
    os.environ["PYTORCH_CUDA_ALLOC_CONF"] = "expandable_segments:True"

    import numpy as np
    import torch

    from surf_nbrdf.cache import BANC_DEFAUT, charger_cache_npz
    from surf_nbrdf.calibration import calibrer_hors_banc
    from surf_nbrdf.cli import SCENES_PHASE1, _ecrire_json, _nom_cache
    from surf_nbrdf.garde import GARDE_VERITE, verifier_scene_autorisee
    from surf_nbrdf.solver import ConfigSolveur, resoudre_objet

    print(
        f"[modal] GPU={torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu'} "
        f"run={run_name} V={n_vues} s1={steps_stage1} pol={steps_polish}",
        flush=True,
    )

    cache_dir = Path("/data") / cache_subdir
    out_dir = Path("/out") / run_name
    pred_dir = out_dir / "predictions"
    pred_dir.mkdir(parents=True, exist_ok=True)
    device = "cuda" if torch.cuda.is_available() else "cpu"

    t0 = time.perf_counter()
    cal_path = out_dir / "calibration.json"
    cal: dict = {}

    if do_calibrate or not cal_path.exists():
        with GARDE_VERITE:
            c_rock = charger_cache_npz(cache_dir / _nom_cache("rock", "d8", n_vues))
            p_sl = cache_dir / _nom_cache("sphere_lambertian", "d4", n_vues)
            p_ss = cache_dir / _nom_cache("sphere_specular", "d4", n_vues)
            c_sl = charger_cache_npz(p_sl) if p_sl.exists() else None
            c_ss = charger_cache_npz(p_ss) if p_ss.exists() else None

        cfg0 = ConfigSolveur(steps_stage1=steps_stage1, steps_polish=steps_polish)
        cal = calibrer_hors_banc(
            c_rock,
            cache_sphere_lamb=c_sl,
            cache_sphere_spec=c_ss,
            cfg_base=cfg0,
            device=device,
            inclure_nuls_analytiques=not sans_nuls,
        )
        _ecrire_json(cal_path, cal)
        print(
            f"[calibrer] c_illum={np.round(cal['c_illum_rig'], 3).tolist()}, "
            f"delta_glob={cal['delta_glob']:.4f}, delta_loc={cal['delta_loc']:.4f}, "
            f"verif_k1={cal['verif_k1']}, spheres_sep={cal['spheres_separees']}, "
            f"verite={cal['verite_open_count']}",
            flush=True,
        )
    else:
        cal = json.loads(cal_path.read_text(encoding="utf-8"))

    manifeste: dict = {}
    if do_predict:
        c_illum_rig = np.asarray(cal["c_illum_rig"], dtype=np.float32)
        cfg = ConfigSolveur(
            steps_stage1=steps_stage1,
            steps_polish=steps_polish,
            delta_glob=float(cal["delta_glob"]),
            delta_loc=float(cal["delta_loc"]),
        )
        filtre = set(s.strip() for s in scenes_csv.split(",") if s.strip()) if scenes_csv else None
        cibles: list[tuple[str, str, str, str]] = []
        for jeu, objet, tier in SCENES_PHASE1:
            if filtre and objet not in filtre:
                continue
            cibles.append((jeu, objet, tier, ""))
        if (not filtre and (cache_dir / _nom_cache("sneakers", "d4", n_vues)).exists()) or (
            filtre and "sneakers" in filtre
        ):
            cibles.append(("martine", "sneakers", "d4", ""))
        if (not filtre or "s03_croisement" in filtre) and (
            cache_dir / _nom_cache("s03_croisement", "d8", n_vues, suffixe="recol")
        ).exists():
            cibles.append((BANC_DEFAUT, "s03_croisement", "d8", "recol"))

        manifeste = {
            "run_name": run_name,
            "n_vues": n_vues,
            "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
            "calibration": {
                "c_illum_rig": cal["c_illum_rig"],
                "delta_glob": cal["delta_glob"],
                "delta_loc": cal["delta_loc"],
            },
            "scenes": {},
            "verite_open_count": 0,
        }
        with GARDE_VERITE:
            for jeu, objet, tier, suf in cibles:
                verifier_scene_autorisee(objet)
                cle = f"{objet}_{suf}" if suf else objet
                p_cache = cache_dir / _nom_cache(objet, tier, n_vues, suffixe=suf)
                if not p_cache.exists():
                    print(f"[predire] cache absent : {p_cache.name}", flush=True)
                    continue
                c = charger_cache_npz(p_cache)
                res = resoudre_objet(c, cfg=cfg, c_illum_prior=c_illum_rig, device=device)
                np.savez_compressed(
                    pred_dir / f"{cle}_v{n_vues}.npz",
                    carte_labels=res["carte_labels"],
                    confiance=res["confiance"],
                    masque=c["masque"],
                    labels_surfels=res["labels_surfels"],
                )
                diag = res["diagnostics"]
                manifeste["scenes"][cle] = {
                    "jeu": jeu,
                    "objet": objet,
                    "tier": tier,
                    "suffixe": suf,
                    "k_pred": res["k_pred"],
                    "duree_s": diag["duree_s"],
                    "slots_is_metal": diag["slots_is_metal"],
                    "slots_alpha_base": diag["slots_alpha_base"],
                    "slots_f0_rgb": diag["slots_f0_rgb"],
                    "beta_dd": diag["beta_dd"],
                    "beta_ds": diag["beta_ds"],
                    "selection": diag["selection"],
                }
                print(
                    f"[predire] {cle:26s} K={res['k_pred']} met={diag['slots_is_metal']} "
                    f"alpha={[round(a, 4) for a in diag['slots_alpha_base']]} "
                    f"dd={diag['beta_dd']:.2f} ds={diag['beta_ds']:.2f} ({diag['duree_s']:.1f}s)",
                    flush=True,
                )
            manifeste["verite_open_count"] = GARDE_VERITE.verite_open_count
        manifeste["duree_totale_s"] = float(time.perf_counter() - t0)
        _ecrire_json(out_dir / f"predictions_v{n_vues}.json", manifeste)

    out_vol.commit()
    return {
        "run_name": run_name,
        "duree_totale_s": float(time.perf_counter() - t0),
        "verite_open_count_cal": int(cal.get("verite_open_count", 0)),
        "verite_open_count_pred": int(manifeste.get("verite_open_count", 0)),
        "n_scenes": len(manifeste.get("scenes", {})),
    }


@app.function(
    image=image,
    gpu="T4",
    timeout=1800,
    volumes={"/data": data_vol, "/out": out_vol},
)
def run_t4(
    run_name: str = "debug_t4",
    n_vues: int = 8,
    steps_stage1: int = 450,
    steps_polish: int = 75,
    scenes_csv: str = "",
    do_calibrate: bool = True,
    do_predict: bool = True,
    sans_nuls: bool = False,
    cache_subdir: str = "cache",
) -> dict:
    return _run_pipeline(run_name, n_vues, steps_stage1, steps_polish, scenes_csv, do_calibrate, do_predict, sans_nuls, cache_subdir)


@app.function(
    image=image,
    gpu="L40S",
    timeout=3600,
    volumes={"/data": data_vol, "/out": out_vol},
)
def run_l40s(
    run_name: str = "phase1",
    n_vues: int = 8,
    steps_stage1: int = 450,
    steps_polish: int = 75,
    scenes_csv: str = "",
    do_calibrate: bool = True,
    do_predict: bool = True,
    sans_nuls: bool = False,
    cache_subdir: str = "cache",
) -> dict:
    return _run_pipeline(run_name, n_vues, steps_stage1, steps_polish, scenes_csv, do_calibrate, do_predict, sans_nuls, cache_subdir)


@app.local_entrypoint()
def main(
    gpu: str = "L40S",
    run_name: str = "phase1",
    n_vues: int = 8,
    steps_stage1: int = 450,
    steps_polish: int = 75,
    scenes: str = "",
    skip_calibrate: bool = False,
    skip_predict: bool = False,
    sans_nuls: bool = False,
    cache_subdir: str = "cache",
) -> None:
    fn = run_t4 if gpu.upper() == "T4" else run_l40s
    res = fn.remote(
        run_name=run_name,
        n_vues=n_vues,
        steps_stage1=steps_stage1,
        steps_polish=steps_polish,
        scenes_csv=scenes,
        do_calibrate=not skip_calibrate,
        do_predict=not skip_predict,
        sans_nuls=sans_nuls,
        cache_subdir=cache_subdir,
    )
    print(f"[modal done] {res}", flush=True)
