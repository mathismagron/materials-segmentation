# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
"""Duel Phase 2 controle : `SpecFreeDINOv2DoRA` vs `ScratchMicroReliefCNN` (2 M params) sur simulateur GPU 2,5D.

Utilisable a la fois sur Modal L40S (`modal_app.py`) et sur Vulcan (`cluster/train_duel_vulcan.sbatch`).
Entraine les DEUX modeles sur le MEME flux de chartes procedurales jumelees (0 Go d'EXR, zero `banc-synthese/`),
evalue le benchmark D2 (ROC-AUC tissage/grain/nervure/imprime, invariance noir/blanc x1.9, derive K=1) et extrait
les descripteurs 128-D sur les packs reels (`rock` d8, `sneakers` d4) + temoins nuls externes.
"""

from __future__ import annotations

import argparse
import json
import math
import random
import signal
import time
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn.functional as F
from scipy.sparse import csr_matrix
from sklearn.metrics import roc_auc_score

from hybride_unifie.microrelief.models import (
    ScratchMicroReliefCNN,
    SpecFreeDINOv2DoRA,
    dense_contrastive_material_loss,
)
from hybride_unifie.microrelief.sim_microrelief import _render_chart_from_specs, sample_twin_procedural_batch


def _rotate_micro_01_ccw90(arr_01: np.ndarray) -> np.ndarray:
    """Rotation exacte 90 deg anti-horaire d'une carte `M_micro` dans [0, 1] avec rotation du vecteur tangent (g1, g2)."""
    rot = np.rot90(arr_01, k=1, axes=(0, 1)).copy()
    g1 = 2.0 * rot[..., 0] - 1.0
    g2 = 2.0 * rot[..., 1] - 1.0
    out = np.empty_like(rot)
    out[..., 0] = 0.5 + 0.5 * g2
    out[..., 1] = 0.5 - 0.5 * g1
    out[..., 2] = rot[..., 2]
    return out


def _rotate_micro_90(m_u8: np.ndarray) -> np.ndarray:
    return _rotate_micro_01_ccw90(m_u8.astype(np.float32) / 255.0)


def _infer_model_stride4_gpu(
    model: torch.nn.Module,
    img_01: np.ndarray,
    device: torch.device,
    *,
    tile_size: int = 448,
    stride: int = 224,
) -> torch.Tensor:
    """Inference par fenetre glissante avec fenetre de Hann, sortie GPU `[1, D, ceil(H/4), ceil(W/4)]`."""
    h, w, _ = img_01.shape
    oh = max(1, int(math.ceil(h / 4)))
    ow = max(1, int(math.ceil(w / 4)))

    if h <= tile_size and w <= tile_size:
        ph = max(112, int(math.ceil(h / 28) * 28))
        pw = max(112, int(math.ceil(w / 28) * 28))
        x = torch.from_numpy(img_01.transpose(2, 0, 1)).unsqueeze(0).to(device=device, dtype=torch.float32)
        if ph > h or pw > w:
            x = F.pad(x, (0, pw - w, 0, ph - h), mode="replicate")
        with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.bfloat16):
            feat = model(x).float()
        return feat[:, :, :oh, :ow]

    pad_h = max(0, tile_size - h)
    pad_w = max(0, tile_size - w)
    x_full = torch.from_numpy(img_01.transpose(2, 0, 1)).unsqueeze(0).to(device=device, dtype=torch.float32)
    if pad_h > 0 or pad_w > 0:
        x_full = F.pad(x_full, (0, pad_w, 0, pad_h), mode="replicate")
    _, _, hp, wp = x_full.shape

    ys = list(range(0, max(hp - tile_size, 0) + 1, stride))
    if ys[-1] != hp - tile_size:
        ys.append(hp - tile_size)
    xs = list(range(0, max(wp - tile_size, 0) + 1, stride))
    if xs[-1] != wp - tile_size:
        xs.append(wp - tile_size)

    ts_s = tile_size // 4
    hp_s = int(math.ceil(hp / 4))
    wp_s = int(math.ceil(wp / 4))
    win_1d = torch.hann_window(ts_s, periodic=False, device=device, dtype=torch.float32).clamp(min=0.05)
    win_2d = (win_1d[:, None] * win_1d[None, :]).view(1, 1, ts_s, ts_s)

    acc: torch.Tensor | None = None
    w_acc = torch.zeros((1, 1, hp_s, wp_s), device=device, dtype=torch.float32)
    coords = [(yy, xx) for yy in ys for xx in xs]

    for b0 in range(0, len(coords), 12):
        bc = coords[b0 : b0 + 12]
        tiles = torch.cat([x_full[:, :, yy : yy + tile_size, xx : xx + tile_size] for yy, xx in bc], dim=0)
        with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.bfloat16):
            feat = model(tiles).float()
        if acc is None:
            acc = torch.zeros((1, feat.shape[1], hp_s, wp_s), device=device, dtype=torch.float32)
        for bi, (yy, xx) in enumerate(bc):
            ys0, xs0 = yy // 4, xx // 4
            ye0, xe0 = min(ys0 + ts_s, hp_s), min(xs0 + ts_s, wp_s)
            acc[:, :, ys0:ye0, xs0:xe0] += feat[bi : bi + 1, :, : ye0 - ys0, : xe0 - xs0] * win_2d[:, :, : ye0 - ys0, : xe0 - xs0]
            w_acc[:, :, ys0:ye0, xs0:xe0] += win_2d[:, :, : ye0 - ys0, : xe0 - xs0]

    assert acc is not None
    out = F.normalize(acc / w_acc.clamp(min=1e-6), dim=1)
    return out[:, :, :oh, :ow]


def _sample_gpu_map(feat_map: torch.Tensor, py: np.ndarray, px: np.ndarray, orig_h: int, orig_w: int) -> torch.Tensor:
    gx = (torch.from_numpy(px).to(feat_map.device, dtype=torch.float32) + 0.5) * (2.0 / max(orig_w, 1)) - 1.0
    gy = (torch.from_numpy(py).to(feat_map.device, dtype=torch.float32) + 0.5) * (2.0 / max(orig_h, 1)) - 1.0
    grid = torch.stack([gx, gy], dim=-1).view(1, -1, 1, 2)
    s = F.grid_sample(feat_map.float(), grid, mode="bilinear", padding_mode="border", align_corners=False)
    return s[0, :, :, 0].transpose(0, 1)


@torch.no_grad()
def evaluate_d2_procedural_duel(
    models: dict[str, torch.nn.Module],
    device: torch.device,
    *,
    n_eval_batches: int = 16,
    seed: int = 9999,
) -> dict[str, dict[str, float]]:
    """Benchmark D2 hors entrainement : ROC-AUC paires materiaux, noir vs blanc, imprime plat et K=1 courbe."""
    random.seed(seed)
    torch.manual_seed(seed)
    np.random.seed(seed)

    # Pre-generer un jeu de validation fixe identique pour les deux modeles
    val_batches = [sample_twin_procedural_batch(n_pairs=4, img_size=224, n_leds=24, device=device) for _ in range(n_eval_batches)]

    # Paires ciblees D2 : (weave vs leather_pebble), (weave vs ribbed_rubber), (same weave black vs white), (flat glossy print)
    H = W = 224
    pas_mm = 0.23
    yy, xx = torch.meshgrid(
        torch.arange(H, device=device, dtype=torch.float32) * pas_mm,
        torch.arange(W, device=device, dtype=torch.float32) * pas_mm,
        indexing="ij",
    )
    mat_one = torch.zeros((H, W), device=device, dtype=torch.long)
    spec_weave = [(1, {"theta": 0.4, "period_mm": 1.1, "amp_mm": 0.12, "asym": 1.0, "sharp": 2.0}, 0.65)]
    spec_pebble = [(4, {"theta": 0.2, "period_mm": 1.3, "amp_mm": 0.12, "asym": 1.0, "sharp": 2.0}, 0.45)]
    spec_rib = [(5, {"theta": 0.7, "period_mm": 1.4, "amp_mm": 0.13, "asym": 1.0, "sharp": 3.0}, 0.50)]
    spec_flat_glossy = [(0, {"theta": 0.0, "period_mm": 1.0, "amp_mm": 0.0, "asym": 1.0, "sharp": 1.0}, 0.14)]

    targeted: dict[str, list[torch.Tensor]] = {k: [] for k in ("weave_white", "weave_black", "pebble", "rib", "flat_glossy")}
    for rep in range(8):
        th = rep * 0.4
        targeted["weave_white"].append(_render_chart_from_specs(spec_weave, mat_one, xx, yy, pas_mm, 24, device, force_albedo_range=(0.85, 0.90), extra_theta=th)[0])
        targeted["weave_black"].append(_render_chart_from_specs(spec_weave, mat_one, xx, yy, pas_mm, 24, device, force_albedo_range=(0.09, 0.13), extra_theta=th + 0.5)[0])
        targeted["pebble"].append(_render_chart_from_specs(spec_pebble, mat_one, xx, yy, pas_mm, 24, device, extra_theta=th)[0])
        targeted["rib"].append(_render_chart_from_specs(spec_rib, mat_one, xx, yy, pas_mm, 24, device, extra_theta=th)[0])
        targeted["flat_glossy"].append(_render_chart_from_specs(spec_flat_glossy, mat_one, xx, yy, pas_mm, 24, device)[0])

    out: dict[str, dict[str, float]] = {}
    for mname, model in models.items():
        model.eval()
        y_true_all, y_score_all = [], []
        hom_drifts = []
        for m_in, gids, is_hom in val_batches:
            with torch.amp.autocast("cuda", dtype=torch.bfloat16):
                f = model(m_in).float()  # [B, D, Hf, Wf]
            lab_ds = F.interpolate(gids.unsqueeze(1).float(), size=f.shape[-2:], mode="nearest").squeeze(1).long()
            # Mesurer la derive interne sur chartes homogenes (K=1)
            for b in range(f.shape[0]):
                fb = f[b].permute(1, 2, 0).reshape(-1, f.shape[1])
                lb = lab_ds[b].reshape(-1)
                vm = lb >= 0
                if bool(is_hom[b].item()) and vm.sum() >= 8:
                    fb_v = fb[vm]
                    proto = F.normalize(fb_v.mean(dim=0, keepdim=True), dim=-1)
                    d_hom = 1.0 - (fb_v @ proto.T).squeeze(-1)
                    hom_drifts.append(float(torch.quantile(d_hom, 0.95).item()))
            # ROC-AUC global sur 512 paires valides par lot
            F_flat = f.permute(0, 2, 3, 1).reshape(-1, f.shape[1])
            L_flat = lab_ds.reshape(-1)
            vm_all = L_flat >= 0
            F_flat = F_flat[vm_all]
            L_flat = L_flat[vm_all]
            idx1 = torch.randint(0, len(L_flat), (512,), device=device)
            idx2 = torch.randint(0, len(L_flat), (512,), device=device)
            cos_d = (1.0 - (F_flat[idx1] * F_flat[idx2]).sum(dim=-1)).cpu().numpy()
            diff_lbl = (L_flat[idx1] != L_flat[idx2]).cpu().numpy().astype(np.int32)
            y_true_all.append(diff_lbl)
            y_score_all.append(cos_d)

        auc_global = float(roc_auc_score(np.concatenate(y_true_all), np.concatenate(y_score_all)))

        # Statistiques ciblees D2
        def _embed_stack(imgs: list[torch.Tensor]) -> torch.Tensor:
            x = torch.stack(imgs, dim=0)
            with torch.amp.autocast("cuda", dtype=torch.bfloat16):
                f = model(x).float()
            # Coeur interieur (marge 4 pas = 16 px)
            f_c = f[:, :, 4:-4, 4:-4]
            return F.normalize(f_c.mean(dim=(2, 3)), dim=-1), f_c

        e_ww, _ = _embed_stack(targeted["weave_white"])
        e_wb, _ = _embed_stack(targeted["weave_black"])
        e_pb, _ = _embed_stack(targeted["pebble"])
        e_rb, _ = _embed_stack(targeted["rib"])
        e_fg, f_fg = _embed_stack(targeted["flat_glossy"])

        d_bw = float((1.0 - (e_ww * e_wb).sum(dim=-1)).mean().item())
        d_wp = float((1.0 - (e_ww * e_pb).sum(dim=-1)).mean().item())
        d_wr = float((1.0 - (e_ww * e_rb).sum(dim=-1)).mean().item())
        d_wf = float((1.0 - (e_ww * e_fg).sum(dim=-1)).mean().item())

        # Derive interne sur imprime plat brillant 10:1
        fg_flat = f_fg.permute(0, 2, 3, 1).reshape(len(targeted["flat_glossy"]), -1, f_fg.shape[1])
        fg_proto = F.normalize(fg_flat.mean(dim=1, keepdim=True), dim=-1)
        fg_drift_q95 = float(torch.quantile(1.0 - (fg_flat * fg_proto).sum(dim=-1), 0.95).item())

        # AUC specifique weave vs pebble (critere Blueprint 3 : gain >= +0.02 pour garder DINOv2)
        n_w = len(e_ww)
        same_w = (1.0 - (e_ww @ e_wb.T)).cpu().numpy().ravel()
        diff_wp = (1.0 - (e_ww @ e_pb.T)).cpu().numpy().ravel()
        auc_wp = float(roc_auc_score(
            np.concatenate([np.zeros_like(same_w), np.ones_like(diff_wp)]),
            np.concatenate([same_w, diff_wp]),
        ))

        out[mname] = {
            "auc_global_d2": round(auc_global, 5),
            "auc_weave_vs_pebble": round(auc_wp, 5),
            "dist_same_weave_black_vs_white": round(d_bw, 5),
            "dist_weave_vs_pebble": round(d_wp, 5),
            "dist_weave_vs_rib": round(d_wr, 5),
            "dist_weave_vs_flat_glossy": round(d_wf, 5),
            "homog_curved_drift_q95": round(float(np.mean(hom_drifts)), 5) if hom_drifts else 0.0,
            "flat_glossy_print_drift_q95": round(fg_drift_q95, 5),
        }
    return out


@torch.no_grad()
def extract_model_features_on_packs(
    model: torch.nn.Module,
    model_tag: str,
    packs_dir: Path,
    out_dir: Path,
    pack_names: list[str],
    device: torch.device,
    *,
    use_rot90_tta: bool = True,
    rot_tta_k: int = 4,
    fronto_power: float = 2.0,
) -> dict[str, Any]:
    """Extrait les descripteurs `[R, 128]` de `model` sur les packs F1-4 (V=1, V=8 et V=N, strictement sans couleur).

    Utilise TTA par 4 rotations exactes (0/90/180/270 deg) + 2 echelles (1.0x + 0.65x) et ponderation fronto-parallele
    `pw^fronto_power` (avec `pw = nv^2` -> `nv^4` pour eliminer les vues rasantes des panneaux courbes!).
    """
    model.eval()
    out_dir.mkdir(parents=True, exist_ok=True)
    info: dict[str, Any] = {}

    for pname in pack_names:
        t0 = time.perf_counter()
        with np.load(packs_dir / f"{pname}.npz") as data:
            n_views = int(len(data["poses"]))
            n_hit = int(len(data["hit_y_0"]))
            reg_modes = {
                rm: (int(data[f"reg_{rm}_n"]), data[f"reg_{rm}_comp_hit"].astype(np.int64))
                for rm in ("geo", "geomicro")
                if f"reg_{rm}_comp_hit" in data
            }

            f_v1 = None
            f_sum_8 = None
            w_sum_8 = torch.zeros((n_hit,), device=device, dtype=torch.float32)
            f_sum = None
            w_sum = torch.zeros((n_hit,), device=device, dtype=torch.float32)

            for rank in range(n_views):
                m_u8 = data[f"v{rank}_m_micro_pad"]
                h_k, w_k = m_u8.shape[:2]
                img_01 = m_u8.astype(np.float32) / 255.0

                fmap = _infer_model_stride4_gpu(model, img_01, device)
                if use_rot90_tta and rot_tta_k > 1:
                    f_acc = fmap.clone()
                    cur_rot = img_01
                    for k_r in range(1, min(rot_tta_k, 4)):
                        cur_rot = _rotate_micro_01_ccw90(cur_rot)
                        f_rot = _infer_model_stride4_gpu(model, cur_rot, device)
                        f_back = torch.rot90(f_rot, k=-k_r, dims=(2, 3))
                        if f_back.shape[-2:] != fmap.shape[-2:]:
                            f_back = F.interpolate(f_back, size=fmap.shape[-2:], mode="bilinear", align_corners=False)
                        f_acc = f_acc + f_back
                    fmap = F.normalize(f_acc / float(min(rot_tta_k, 4)), dim=1)
                # Fusion multi-echelle (1.0x + 0.65x) si l'image est assez grande (capture nervures semelle + trames fines!)
                if min(h_k, w_k) >= 224:
                    img_t = torch.from_numpy(img_01).permute(2, 0, 1).unsqueeze(0).to(device)
                    h_s = max(112, int(round(h_k * 0.65)))
                    w_s = max(112, int(round(w_k * 0.65)))
                    img_s = F.interpolate(img_t, size=(h_s, w_s), mode="bilinear", align_corners=False)[0].permute(1, 2, 0).cpu().numpy()
                    f_coarse = _infer_model_stride4_gpu(model, img_s, device)
                    f_coarse_up = F.interpolate(f_coarse, size=fmap.shape[-2:], mode="bilinear", align_corners=False)
                    fmap = F.normalize(0.65 * fmap + 0.35 * F.normalize(f_coarse_up, dim=1), dim=1)

                if f_sum is None:
                    f_sum = torch.zeros((n_hit, fmap.shape[1]), device=device, dtype=torch.float32)
                    f_sum_8 = torch.zeros((n_hit, fmap.shape[1]), device=device, dtype=torch.float32)

                vis = data[f"v{rank}_vis"].astype(bool)
                py = data[f"v{rank}_py"].astype(np.float32)
                px = data[f"v{rank}_px"].astype(np.float32)
                pw = data[f"v{rank}_pw"].astype(np.float32)

                if rank == 0:
                    vals = _sample_gpu_map(fmap, py, px, h_k, w_k)
                    pw_t = torch.from_numpy(pw).to(device=device, dtype=torch.float32).clamp(min=1e-4) ** fronto_power
                    f_v1 = vals.clone()
                    f_sum += vals * pw_t[:, None]
                    w_sum += pw_t
                    f_sum_8 += vals * pw_t[:, None]
                    w_sum_8 += pw_t
                else:
                    idx_v = np.flatnonzero(vis)
                    if len(idx_v) > 0:
                        idx_t = torch.from_numpy(idx_v).to(device=device, dtype=torch.long)
                        pw_t = torch.from_numpy(pw).to(device=device, dtype=torch.float32).clamp(min=1e-4) ** fronto_power
                        vals = _sample_gpu_map(fmap, py, px, h_k, w_k)
                        f_sum[idx_t] += vals * pw_t[:, None]
                        w_sum[idx_t] += pw_t
                        if rank < 8:
                            f_sum_8[idx_t] += vals * pw_t[:, None]
                            w_sum_8[idx_t] += pw_t

                del fmap
                torch.cuda.empty_cache()

            assert f_v1 is not None and f_sum is not None and f_sum_8 is not None
            pts_v1 = F.normalize(f_v1, dim=-1).cpu().numpy()
            pts_v8 = F.normalize(f_sum_8 / w_sum_8.clamp(min=1e-6)[:, None], dim=-1).cpu().numpy()
            pts_all = F.normalize(f_sum / w_sum.clamp(min=1e-6)[:, None], dim=-1).cpu().numpy()

            arrays: dict[str, np.ndarray] = {}
            views_map = [("v1", pts_v1)]
            if n_views > 8:
                views_map.append(("v8", pts_v8))
                views_map.append((f"v{n_views}", pts_all))
            elif n_views > 1:
                views_map.append((f"v{n_views}", pts_all))

            for v_tag, pts_f in views_map:
                for rm, (n_r, comp_hit) in reg_modes.items():
                    S = csr_matrix(
                        (np.ones(n_hit, dtype=np.float32), (comp_hit, np.arange(n_hit))),
                        shape=(n_r, n_hit),
                    )
                    cnt = np.maximum(np.asarray(S.sum(axis=1)).ravel(), 1.0).astype(np.float32)
                    rf = (S @ pts_f) / cnt[:, None]
                    nrm = np.linalg.norm(rf, axis=-1, keepdims=True)
                    rf = rf / np.maximum(nrm, 1e-8)
                    arrays[f"{v_tag}_{rm}_{model_tag}"] = rf.astype(np.float16)

        out_f = out_dir / f"{pname}_{model_tag}.npz"
        np.savez_compressed(out_f, **arrays)
        info[pname] = {"n_views": n_views, "duration_s": round(time.perf_counter() - t0, 2)}
        print(f"[infer:{model_tag}] {pname}: {n_views} views in {info[pname]['duration_s']} s", flush=True)
    return info


def run_duel_training(
    packs_dir: Path,
    out_dir: Path,
    pack_names: list[str],
    *,
    steps: int = 1200,
    n_pairs: int = 4,
    img_size: int = 224,
    seed: int = 42,
) -> dict[str, Any]:
    """Entraine en parallele `SpecFreeDINOv2DoRA` et `ScratchMicroReliefCNN` sur le meme flux GPU 2,5D."""
    t_all = time.perf_counter()
    out_dir.mkdir(parents=True, exist_ok=True)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)

    stop_requested = False

    def _on_usr1(*_: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, _on_usr1)

    dino = SpecFreeDINOv2DoRA(out_dim=128, dora_blocks=6, rank=8).to(device)
    cnn = ScratchMicroReliefCNN(out_dim=128).to(device)

    n_dino_train = sum(p.numel() for p in dino.parameters() if p.requires_grad)
    n_dino_tot = sum(p.numel() for p in dino.parameters())
    n_cnn_train = sum(p.numel() for p in cnn.parameters() if p.requires_grad)
    print(
        f"[duel] device={device} | DINOv2-DoRA trainable={n_dino_train/1e6:.2f}M (tot={n_dino_tot/1e6:.1f}M) | "
        f"Scratch-CNN trainable={n_cnn_train/1e6:.2f}M",
        flush=True,
    )

    # Groupes de LR : DoRA doux (7e-5) pour preserver la richesse texture de DINOv2 tout en supprimant sa derive !
    dora_params = [p for n, p in dino.named_parameters() if p.requires_grad and "backbone" in n]
    head_params = [p for n, p in dino.named_parameters() if p.requires_grad and "backbone" not in n]
    opt_dino = torch.optim.AdamW([
        {"params": dora_params, "lr": 7.0e-5, "weight_decay": 1e-2},
        {"params": head_params, "lr": 3.5e-4, "weight_decay": 1e-2},
    ])
    opt_cnn = torch.optim.AdamW(cnn.parameters(), lr=6.0e-4, weight_decay=1e-2)

    warmup = max(20, steps // 15)

    def _lr_lambda(step: int) -> float:
        if step < warmup:
            return float(step + 1) / float(warmup)
        prog = float(step - warmup) / max(float(steps - warmup), 1.0)
        return 0.05 + 0.95 * 0.5 * (1.0 + math.cos(math.pi * prog))

    sch_dino = torch.optim.lr_scheduler.LambdaLR(opt_dino, _lr_lambda)
    sch_cnn = torch.optim.lr_scheduler.LambdaLR(opt_cnn, _lr_lambda)

    dino.train()
    cnn.train()
    hist: list[dict[str, float]] = []
    t_tr = time.perf_counter()

    for step in range(1, steps + 1):
        if stop_requested:
            print(f"[duel] SIGUSR1 recu au pas {step}, arret propre et sauvegarde.", flush=True)
            break

        m_batch, gids, is_hom = sample_twin_procedural_batch(
            n_pairs=n_pairs, img_size=img_size, n_leds=24, device=device
        )

        # 1. Pas SpecFreeDINOv2DoRA (perte calculee en fp32 hors autocast pour quantile/logsumexp exacts)
        opt_dino.zero_grad(set_to_none=True)
        with torch.amp.autocast("cuda", dtype=torch.bfloat16):
            f_d = dino(m_batch)
        loss_d = dense_contrastive_material_loss(f_d.float(), gids, is_homog=is_hom)
        loss_d.backward()
        torch.nn.utils.clip_grad_norm_(dino.parameters(), 1.0)
        opt_dino.step()
        sch_dino.step()

        # 2. Pas ScratchMicroReliefCNN (EXACTEMENT sur le meme lot m_batch !)
        opt_cnn.zero_grad(set_to_none=True)
        with torch.amp.autocast("cuda", dtype=torch.bfloat16):
            f_c = cnn(m_batch)
        loss_c = dense_contrastive_material_loss(f_c.float(), gids, is_homog=is_hom)
        loss_c.backward()
        torch.nn.utils.clip_grad_norm_(cnn.parameters(), 1.0)
        opt_cnn.step()
        sch_cnn.step()

        if step == 1 or step % 100 == 0 or step == steps:
            elapsed = time.perf_counter() - t_tr
            vram_gb = torch.cuda.max_memory_allocated() / (1024 ** 3) if torch.cuda.is_available() else 0.0
            rec = {
                "step": step,
                "loss_dino": round(float(loss_d.item()), 4),
                "loss_cnn": round(float(loss_c.item()), 4),
                "elapsed_s": round(elapsed, 1),
                "vram_gb": round(vram_gb, 2),
            }
            hist.append(rec)
            print(
                f"[duel] step {step:4d}/{steps} | loss_dino={rec['loss_dino']:.4f} | "
                f"loss_cnn={rec['loss_cnn']:.4f} | {elapsed:.1f}s | vram={vram_gb:.2f} GB",
                flush=True,
            )

    train_s = time.perf_counter() - t_tr

    # Sauvegarde des poids entraines (DoRA + tete seulement pour DINOv2 -> compact ~22 Mo!)
    dora_state = {k: v.cpu() for k, v in dino.state_dict().items() if any(t in k for t in ("lora_", "magnitude", "dino_proj", "local_stem", "fuse_head"))}
    torch.save(dora_state, out_dir / "dora_dino_weights.pt")
    torch.save({k: v.cpu() for k, v in cnn.state_dict().items()}, out_dir / "scratch_cnn_weights.pt")

    # Duel D2 hors entrainement
    d2_res = evaluate_d2_procedural_duel({"dora_dino": dino, "scratch_cnn": cnn}, device)
    delta_auc_global = d2_res["dora_dino"]["auc_global_d2"] - d2_res["scratch_cnn"]["auc_global_d2"]
    delta_auc_wp = d2_res["dora_dino"]["auc_weave_vs_pebble"] - d2_res["scratch_cnn"]["auc_weave_vs_pebble"]
    print(f"[duel] D2 benchmark:\n{json.dumps(d2_res, indent=2)}", flush=True)
    print(f"[duel] delta_auc_global={delta_auc_global:+.4f}, delta_auc_weave_vs_pebble={delta_auc_wp:+.4f}", flush=True)

    # Inference immediate sur les packs reels + temoins nuls
    infer_info: dict[str, Any] = {}
    if packs_dir.exists() and pack_names:
        infer_info["dora_dino"] = extract_model_features_on_packs(
            dino, "dora_dino", packs_dir, out_dir / "feats", pack_names, device
        )
        infer_info["scratch_cnn"] = extract_model_features_on_packs(
            cnn, "scratch_cnn", packs_dir, out_dir / "feats", pack_names, device
        )

    summary = {
        "steps": steps,
        "n_pairs": n_pairs,
        "img_size": img_size,
        "seed": seed,
        "params_dino_trainable_m": round(n_dino_train / 1e6, 3),
        "params_cnn_trainable_m": round(n_cnn_train / 1e6, 3),
        "train_duration_s": round(train_s, 1),
        "total_duration_s": round(time.perf_counter() - t_all, 1),
        "vram_peak_gb": round(torch.cuda.max_memory_allocated() / (1024 ** 3), 2) if torch.cuda.is_available() else 0.0,
        "d2_benchmark": d2_res,
        "delta_auc_global": round(delta_auc_global, 5),
        "delta_auc_weave_vs_pebble": round(delta_auc_wp, 5),
        "infer": infer_info,
        "history": hist,
    }
    (out_dir / "duel_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_duel_infer_only(
    ckpt_dir: Path,
    packs_dir: Path,
    out_dir: Path,
    pack_names: list[str],
) -> dict[str, Any]:
    """Charge les poids sauvegardes (`dora_dino_weights.pt`, `scratch_cnn_weights.pt`) et infere sur de nouveaux packs."""
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    feats_dir = out_dir / "feats"
    feats_dir.mkdir(parents=True, exist_ok=True)
    res: dict[str, Any] = {}
    dino = SpecFreeDINOv2DoRA(out_dim=128, dora_blocks=6, rank=8).to(device)
    dino.load_state_dict(torch.load(ckpt_dir / "dora_dino_weights.pt", map_location=device), strict=False)
    res["dora_dino"] = extract_model_features_on_packs(dino, "dora_dino", packs_dir, feats_dir, pack_names, device)
    del dino
    torch.cuda.empty_cache()
    cnn = ScratchMicroReliefCNN(out_dim=128).to(device)
    cnn.load_state_dict(torch.load(ckpt_dir / "scratch_cnn_weights.pt", map_location=device), strict=True)
    res["scratch_cnn"] = extract_model_features_on_packs(cnn, "scratch_cnn", packs_dir, feats_dir, pack_names, device)
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="Duel Phase 2 DINOv2-DoRA vs Scratch-CNN")
    ap.add_argument("--packs-dir", type=Path, default=Path("runs/phase1/packs"))
    ap.add_argument("--out-dir", type=Path, default=Path("runs/phase2/duel"))
    ap.add_argument("--packs", default="rock_d8,sneakers_d4,null_flat_glossy_print,null_uniform_weave")
    ap.add_argument("--steps", type=int, default=1200)
    ap.add_argument("--n-pairs", type=int, default=4)
    ap.add_argument("--img-size", type=int, default=224)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    pack_list = [p.strip() for p in args.packs.split(",") if p.strip()]
    run_duel_training(
        args.packs_dir,
        args.out_dir,
        pack_list,
        steps=args.steps,
        n_pairs=args.n_pairs,
        img_size=args.img_size,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()
