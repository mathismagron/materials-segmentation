"""Application Modal GPU (`matseg-dino-relief`) pour inference DINOv2 zero-shot + WPHC GPU (Phase 1) et duel DoRA vs CNN (Phase 2).

REGLES MODAL STRICTES :
- Toujours lancer avec :
  `$env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"; modal run --profile xelemasmurf ...`
- INTERDICTION STRICTE d'utiliser le profil `xelema`.
- Volumes persistants : `matseg-dino-data` (packs compacts F1-4 + cache HF `/vol/data/hf_cache`)
  et `matseg-dino-out` (descripteurs, checkpoints, resultats).
"""

from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import modal

APP_NAME = "matseg-dino-relief"
VOL_DATA_NAME = "matseg-dino-data"
VOL_OUT_NAME = "matseg-dino-out"

app = modal.App(APP_NAME)

vol_data = modal.Volume.from_name(VOL_DATA_NAME, create_if_missing=True)
vol_out = modal.Volume.from_name(VOL_OUT_NAME, create_if_missing=True)

dino_image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install(
        "torch>=2.5.0",
        "torchvision>=0.20.0",
        "timm>=1.0.9",
        "numpy>=2.1.0",
        "scipy>=1.14.0",
        "scikit-learn>=1.5.0",
        "pillow>=10.4.0",
        "huggingface_hub>=0.25.0",
    )
    .env({
        "HF_HOME": "/vol/data/hf_cache",
        "TORCH_HOME": "/vol/data/torch_cache",
        "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
    })
    .add_local_python_source("dino_relief")
)


def _rotate_micro_90(m_u8: Any) -> Any:
    """Rotation 90 deg anti-horaire coherente avec le vecteur pente `(g1, g2) -> (g2, -g1)`.

    Note physique : une rotation 180 deg inverse `(g1, g2) -> (-g1, -g2)` et melange bosses convexes (galets cuir)
    et pores concaves (mailles ajourees) dans DINOv2 pre-entraine ; `0 + 90 deg` preserve la polarite convexe/concave.
    """
    import numpy as np

    arr = m_u8.astype(np.float32) / 255.0
    rot = np.rot90(arr, k=1, axes=(0, 1)).copy()
    g1 = 2.0 * rot[..., 0] - 1.0
    g2 = 2.0 * rot[..., 1] - 1.0
    out = np.empty_like(rot)
    out[..., 0] = 0.5 + 0.5 * g2
    out[..., 1] = 0.5 - 0.5 * g1
    out[..., 2] = rot[..., 2]
    return out


def _extract_dino_stride4_gpu(
    model: Any,
    img_01: Any,
    device: Any,
    *,
    tile_size: int = 518,
    stride: int = 252,
    layers: tuple[int, ...] = (5, 8, 11),
    out_scale: int = 4,
) -> Any:
    """Extrait la carte multi-couches `dinov2_vitb14_reg` directement sur GPU au pas `out_scale` (~1/16 RAM!).

    Retourne un tenseur GPU `[1, C, ceil(H/4), ceil(W/4)]` float16 pret pour `F.grid_sample` ultra-rapide !
    """
    import torch
    import torch.nn.functional as F

    h, w, _ = img_01.shape
    mean = torch.tensor([0.485, 0.456, 0.406], device=device, dtype=torch.float32).view(1, 3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225], device=device, dtype=torch.float32).view(1, 3, 1, 1)
    oh = max(1, int(math.ceil(h / out_scale)))
    ow = max(1, int(math.ceil(w / out_scale)))

    if h <= tile_size and w <= tile_size:
        ph = max(224, int(math.ceil(h / 14) * 14))
        pw = max(224, int(math.ceil(w / 14) * 14))
        x = torch.from_numpy(img_01.transpose(2, 0, 1)).unsqueeze(0).to(device=device, dtype=torch.float32)
        if ph > h or pw > w:
            x = F.pad(x, (0, pw - w, 0, ph - h), mode="replicate")
        x = (x - mean) / std
        with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.bfloat16):
            inter = model.forward_intermediates(
                x, indices=list(layers), norm=True, output_fmt="NCHW", intermediates_only=True
            )
            feat = torch.cat([F.normalize(f.float(), dim=1) for f in inter], dim=1)
            # Recadrer la portion valide [0:h, 0:w] dans la grille de tokens puis upsampler a (oh, ow) sur GPU
            feat_up = F.interpolate(feat, size=(ph // out_scale, pw // out_scale), mode="bilinear", align_corners=False)
        return feat_up[:, :, :oh, :ow].to(torch.float16)

    # Fenetre glissante sur grandes vues d4, accumulation directe au pas `out_scale` sur GPU (< 150 Mo VRAM!)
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

    ts_s = tile_size // out_scale
    hp_s = int(math.ceil(hp / out_scale))
    wp_s = int(math.ceil(wp / out_scale))

    win_1d = torch.hann_window(ts_s, periodic=False, device=device, dtype=torch.float32).clamp(min=0.05)
    win_2d = (win_1d[:, None] * win_1d[None, :]).view(1, 1, ts_s, ts_s)

    acc: Any = None
    w_acc = torch.zeros((1, 1, hp_s, wp_s), device=device, dtype=torch.float32)
    coords = [(yy, xx) for yy in ys for xx in xs]

    for b0 in range(0, len(coords), 12):
        batch_coords = coords[b0 : b0 + 12]
        tiles = torch.cat(
            [x_full[:, :, yy : yy + tile_size, xx : xx + tile_size] for yy, xx in batch_coords],
            dim=0,
        )
        tiles = (tiles - mean) / std
        with torch.no_grad(), torch.amp.autocast("cuda", dtype=torch.bfloat16):
            inter = model.forward_intermediates(
                tiles, indices=list(layers), norm=True, output_fmt="NCHW", intermediates_only=True
            )
            feat = torch.cat([F.normalize(f.float(), dim=1) for f in inter], dim=1)
            feat_up = F.interpolate(feat, size=(ts_s, ts_s), mode="bilinear", align_corners=False)
        if acc is None:
            acc = torch.zeros((1, feat_up.shape[1], hp_s, wp_s), device=device, dtype=torch.float32)
        for bi, (yy, xx) in enumerate(batch_coords):
            y_s = yy // out_scale
            x_s = xx // out_scale
            y_e = min(y_s + ts_s, hp_s)
            x_e = min(x_s + ts_s, wp_s)
            acc[:, :, y_s:y_e, x_s:x_e] += feat_up[bi : bi + 1, :, : y_e - y_s, : x_e - x_s] * win_2d[:, :, : y_e - y_s, : x_e - x_s]
            w_acc[:, :, y_s:y_e, x_s:x_e] += win_2d[:, :, : y_e - y_s, : x_e - x_s]

    out = acc / w_acc.clamp(min=1e-6)
    return out[:, :, :oh, :ow].to(torch.float16)


def _wphc_gpu(
    g1_np: Any,
    g2_np: Any,
    sh_np: Any,
    mask_np: Any,
    pas_mm: float,
    device: Any,
    *,
    scales_mm: tuple[float, ...] = (0.45, 0.90, 1.80, 3.60),
    n_orient: int = 12,
    pool_sigma_mm: float = 2.0,
) -> Any:
    """Version PyTorch GPU ultra-rapide (< 0.2 s/vue en d4) de `extract_wphc_descriptors` (invariante en rotation)."""
    import numpy as np
    import torch
    import torch.nn.functional as F

    h, w = mask_np.shape
    mask_t = torch.from_numpy(mask_np.astype(np.float32)).to(device)
    g1 = torch.from_numpy(g1_np.astype(np.float32)).to(device) * mask_t
    g2 = torch.from_numpy(g2_np.astype(np.float32)).to(device) * mask_t
    sh = torch.from_numpy(sh_np.astype(np.float32)).to(device) * mask_t
    g_mag = torch.hypot(g1, g2)

    def _gblur(x: Any, sig: float) -> Any:
        rad = int(max(1, math.ceil(2.5 * sig)))
        coords = torch.arange(-rad, rad + 1, device=device, dtype=torch.float32)
        k1 = torch.exp(-0.5 * (coords / sig) ** 2)
        k1 = k1 / k1.sum()
        c = x.shape[1]
        kh = k1.view(1, 1, 1, -1).expand(c, 1, 1, -1)
        kv = k1.view(1, 1, -1, 1).expand(c, 1, -1, 1)
        y = F.pad(x, (rad, rad, rad, rad), mode="constant", value=0.0)
        return F.conv2d(F.conv2d(y, kh, groups=c), kv, groups=c)

    pool_sig = max(2.0, float(pool_sigma_mm) / max(float(pas_mm), 1e-4))
    den_pool = _gblur(mask_t.view(1, 1, h, w), pool_sig).clamp(min=1e-6)

    def _smooth(x: Any) -> Any:
        # x: [1, C, H, W]
        return _gblur(x * mask_t.view(1, 1, h, w), pool_sig) / den_pool

    thetas = torch.linspace(0.0, math.pi, n_orient + 1, device=device)[:-1]
    e2i = torch.exp(2j * thetas).view(1, n_orient, 1, 1)
    e4i = torch.exp(4j * thetas).view(1, n_orient, 1, 1)

    feats: list[Any] = []
    prev_mod: Any = None

    for smm in scales_mm:
        sig_px = max(1.2, float(smm) / max(float(pas_mm), 1e-4))
        freq = 0.35 / sig_px
        rad = int(max(3, math.ceil(3.0 * sig_px)))
        kh = 2 * rad + 1
        ph = 1 << (h + kh - 1).bit_length()
        pw = 1 << (w + kh - 1).bit_length()
        F_g1 = torch.fft.fft2(g1, s=(ph, pw))
        F_g2 = torch.fft.fft2(g2, s=(ph, pw))
        F_sh = torch.fft.fft2(sh, s=(ph, pw))

        yy, xx = torch.meshgrid(
            torch.arange(-rad, rad + 1, device=device, dtype=torch.float32),
            torch.arange(-rad, rad + 1, device=device, dtype=torch.float32),
            indexing="ij",
        )
        mod_list, mod_sh_list, wav_re_list = [], [], []
        for th_t in thetas:
            th = float(th_t.item())
            ct, st = math.cos(th), math.sin(th)
            xr = xx * ct + yy * st
            yr = -xx * st + yy * ct
            env = torch.exp(-0.5 * (xr * xr + (0.75 * yr) ** 2) / max(sig_px * sig_px, 1e-6))
            wave = torch.exp(1j * 2.0 * math.pi * freq * xr)
            psi = env * (wave - (env * wave).sum() / env.sum().clamp(min=1e-9))
            psi = psi / psi.abs().sum().clamp(min=1e-9)
            F_psi = torch.fft.fft2(psi, s=(ph, pw))
            w_gt = torch.fft.ifft2((ct * F_g1 + st * F_g2) * F_psi)[rad : rad + h, rad : rad + w]
            w_sh = torch.fft.ifft2(F_sh * F_psi)[rad : rad + h, rad : rad + w]
            mod_list.append(w_gt.abs())
            mod_sh_list.append(w_sh.abs())
            wav_re_list.append(w_gt.real)

        mod_o = torch.stack(mod_list, dim=0).unsqueeze(0)        # [1, L, H, W]
        mod_sh_o = torch.stack(mod_sh_list, dim=0).unsqueeze(0)
        wav_re_o = torch.stack(wav_re_list, dim=0).unsqueeze(0)

        e_o = _smooth(mod_o)
        e2_o = _smooth(mod_o * mod_o)
        esh_o = _smooth(mod_sh_o)

        c0 = e_o.mean(dim=1, keepdim=True)
        c0_sq = torch.sqrt(e2_o.mean(dim=1, keepdim=True).clamp(min=0.0))
        ang_m2 = (e_o.to(torch.complex64) * e2i).mean(dim=1, keepdim=True).abs()
        ang_m4 = (e_o.to(torch.complex64) * e4i).mean(dim=1, keepdim=True).abs()
        sh_m0 = esh_o.mean(dim=1, keepdim=True)
        sh_m2 = (esh_o.to(torch.complex64) * e2i).mean(dim=1, keepdim=True).abs() / (sh_m0 + 0.02)

        feats.extend([
            torch.log1p(20.0 * c0),
            torch.log1p(20.0 * c0_sq),
            ang_m2 / (c0 + 0.02),
            ang_m4 / (c0 + 0.02),
            torch.log1p(20.0 * sh_m0),
            sh_m2,
            (c0_sq / (c0 + 0.02)).clamp(0.0, 4.0) / 4.0,
        ])

        if prev_mod is not None:
            m_prev = _smooth(prev_mod)
            cov_m = _smooth((prev_mod - m_prev) * (mod_o - e_o))
            s_prev = torch.sqrt(_smooth((prev_mod - m_prev) ** 2).clamp(min=1e-10))
            s_cur = torch.sqrt(_smooth((mod_o - e_o) ** 2).clamp(min=1e-10))
            cross_mod = cov_m / (s_prev * s_cur + 2e-3)
            ph_cov = _smooth(prev_mod * wav_re_o) / (s_prev * s_cur + 2e-3)
            feats.extend([
                cross_mod.mean(dim=1, keepdim=True),
                (cross_mod.to(torch.complex64) * e2i).mean(dim=1, keepdim=True).abs(),
                ph_cov.abs().mean(dim=1, keepdim=True),
            ])
        prev_mod = mod_o

    feats.extend([
        torch.log1p(10.0 * _smooth(g_mag.view(1, 1, h, w))),
        torch.log1p(15.0 * _smooth(sh.view(1, 1, h, w))),
    ])
    return torch.cat(feats, dim=1)  # [1, D_wphc, H, W]


def _sample_gpu_map_at_points(feat_map: Any, py: Any, px: Any, orig_h: int, orig_w: int) -> Any:
    """Echantillonne `feat_map [1, C, Hf, Wf]` aux coordonnees pixel `(py, px)` dans `[0..orig_h-1, 0..orig_w-1]` sur GPU."""
    import torch
    import torch.nn.functional as F

    # Normalisation dans [-1, 1] pour grid_sample(align_corners=False)
    gx = (torch.from_numpy(px).to(feat_map.device, dtype=torch.float32) + 0.5) * (2.0 / max(orig_w, 1)) - 1.0
    gy = (torch.from_numpy(py).to(feat_map.device, dtype=torch.float32) + 0.5) * (2.0 / max(orig_h, 1)) - 1.0
    grid = torch.stack([gx, gy], dim=-1).view(1, -1, 1, 2)  # [1, N, 1, 2]
    sampled = F.grid_sample(feat_map.float(), grid, mode="bilinear", padding_mode="border", align_corners=False)
    return sampled[0, :, :, 0].transpose(0, 1)  # [N, C] sur GPU


@app.function(
    image=dino_image,
    gpu="L40S",
    timeout=900,
    volumes={"/vol/data": vol_data, "/vol/out": vol_out},
)
def run_zeroshot_dinov2_packs(
    pack_names: list[str],
    *,
    model_name: str = "vit_base_patch14_reg4_dinov2.lvd142m",
    layers: tuple[int, ...] = (5, 8, 11),
    use_coarse_scale: bool = True,
    use_rot90_tta: bool = True,
    out_subdir: str = "zeroshot_feats",
    max_views_eval: tuple[int, ...] = (1, 8),
) -> dict[str, Any]:
    """Extrait en streaming GPU (< 30 s total!) les descripteurs DINOv2 zero-shot + WPHC GPU sur tous les packs."""
    import numpy as np
    import timm
    import torch
    import torch.nn.functional as F
    from scipy.sparse import csr_matrix

    t_start = time.perf_counter()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"[modal] device={device} gpu={torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'cpu'}", flush=True)

    t_load = time.perf_counter()
    model = timm.create_model(model_name, pretrained=True, dynamic_img_size=True).to(device).eval()
    vol_data.commit()
    print(f"[modal] loaded {model_name} in {time.perf_counter() - t_load:.1f} s", flush=True)

    out_dir = Path("/vol/out") / out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {"model_name": model_name, "layers": list(layers), "packs": {}}

    for pname in pack_names:
        t_p = time.perf_counter()
        pack_path = Path("/vol/data/packs") / f"{pname}.npz"
        if not pack_path.exists():
            raise FileNotFoundError(f"Pack introuvable sur le volume : {pack_path}")

        with np.load(pack_path) as data:
            n_views_pack = int(len(data["poses"]))
            n_hit = int(len(data["hit_y_0"]))
            reg_modes = {
                rm: (int(data[f"reg_{rm}_n"]), data[f"reg_{rm}_comp_hit"].astype(np.int64))
                for rm in ("geo", "geomicro")
                if f"reg_{rm}_comp_hit" in data
            }

            # Accumulateurs GPU en flux 1 vue a la fois (pic RAM < 1 Go meme sur sneakers d4!)
            c_dino = 768 * len(layers)
            dino_sum_v1 = None
            dino_w_v1 = None
            dino_sum_all = torch.zeros((n_hit, c_dino), device=device, dtype=torch.float32)
            dino_w_all = torch.zeros((n_hit,), device=device, dtype=torch.float32)

            wphc_sum_v1 = None
            wphc_sum_all = None
            wphc_w_all = torch.zeros((n_hit,), device=device, dtype=torch.float32)

            for rank in range(n_views_pack):
                m_u8 = data[f"v{rank}_m_micro_pad"]
                h_k, w_k = m_u8.shape[:2]
                img_01 = m_u8.astype(np.float32) / 255.0

                # 1. DINOv2 au pas 4 sur GPU (+ TTA 90 deg preservant la polarite convexe/concave + echelle 0.5x)
                f_fine = _extract_dino_stride4_gpu(model, img_01, device, layers=layers, out_scale=4)
                if use_rot90_tta:
                    img_rot = _rotate_micro_90(m_u8)
                    f_rot = _extract_dino_stride4_gpu(model, img_rot, device, layers=layers, out_scale=4)
                    f_rot_back = torch.rot90(f_rot, k=-1, dims=(2, 3))
                    if f_rot_back.shape[-2:] != f_fine.shape[-2:]:
                        f_rot_back = F.interpolate(f_rot_back.float(), size=f_fine.shape[-2:], mode="bilinear", align_corners=False).to(torch.float16)
                    f_fine = (0.5 * (f_fine.float() + f_rot_back.float())).to(torch.float16)

                if use_coarse_scale and min(h_k, w_k) >= 256:
                    x_small = F.interpolate(
                        torch.from_numpy(img_01.transpose(2, 0, 1)).unsqueeze(0).to(device),
                        size=(max(112, h_k // 2), max(112, w_k // 2)),
                        mode="area",
                    )[0].cpu().numpy().transpose(1, 2, 0)
                    f_coarse = _extract_dino_stride4_gpu(model, x_small, device, layers=layers, out_scale=4)
                    f_coarse_up = F.interpolate(f_coarse.float(), size=f_fine.shape[-2:], mode="bilinear", align_corners=False)
                    f_fine = (0.65 * f_fine.float() + 0.35 * f_coarse_up).to(torch.float16)

                # 2. WPHC GPU (0 parametre, 100 % aveugle couleur)
                g1_k = data[f"v{rank}_g1"].astype(np.float32)
                g2_k = data[f"v{rank}_g2"].astype(np.float32)
                sh_k = data[f"v{rank}_shadow"].astype(np.float32)
                mk_k = data[f"v{rank}_mask"].astype(bool)
                pas_k = float(data[f"v{rank}_pas_mm"])
                wmap = _wphc_gpu(g1_k, g2_k, sh_k, mk_k, pas_k, device)  # [1, D_wphc, H, W]
                if wphc_sum_all is None:
                    wphc_sum_all = torch.zeros((n_hit, wmap.shape[1]), device=device, dtype=torch.float32)

                # 3. Projection directe sur les points 3D de la vue cible (pose 0) sur GPU
                vis = data[f"v{rank}_vis"].astype(bool)
                py = data[f"v{rank}_py"].astype(np.float32)
                px = data[f"v{rank}_px"].astype(np.float32)
                pw = data[f"v{rank}_pw"].astype(np.float32)

                if rank == 0:
                    pw_t = torch.from_numpy(pw).to(device=device, dtype=torch.float32).clamp(min=1e-4)
                    d_vals = _sample_gpu_map_at_points(f_fine, py, px, h_k, w_k)
                    w_vals = _sample_gpu_map_at_points(wmap, py, px, h_k, w_k)
                    dino_sum_v1 = d_vals.clone()
                    dino_w_v1 = torch.ones_like(pw_t)
                    wphc_sum_v1 = w_vals.clone()
                    dino_sum_all += d_vals * pw_t[:, None]
                    dino_w_all += pw_t
                    wphc_sum_all += w_vals * pw_t[:, None]
                    wphc_w_all += pw_t
                else:
                    idx_v = np.flatnonzero(vis)
                    if len(idx_v) > 0:
                        idx_t = torch.from_numpy(idx_v).to(device=device, dtype=torch.long)
                        pw_t = torch.from_numpy(pw).to(device=device, dtype=torch.float32).clamp(min=1e-4)
                        d_vals = _sample_gpu_map_at_points(f_fine, py, px, h_k, w_k)
                        w_vals = _sample_gpu_map_at_points(wmap, py, px, h_k, w_k)
                        dino_sum_all[idx_t] += d_vals * pw_t[:, None]
                        dino_w_all[idx_t] += pw_t
                        wphc_sum_all[idx_t] += w_vals * pw_t[:, None]
                        wphc_w_all[idx_t] += pw_t

                del f_fine, wmap
                torch.cuda.empty_cache()

            # Agregation exacte par super-region (2 mm) pour V=1 et V=n_views_pack
            dino_arrays: dict[str, np.ndarray] = {}
            wphc_arrays: dict[str, np.ndarray] = {}

            pts_dino_v1 = dino_sum_v1.cpu().numpy()
            pts_wphc_v1 = wphc_sum_v1.cpu().numpy()
            pts_dino_all = (dino_sum_all / dino_w_all.clamp(min=1e-6)[:, None]).cpu().numpy()
            pts_wphc_all = (wphc_sum_all / wphc_w_all.clamp(min=1e-6)[:, None]).cpu().numpy()

            views_map = [("v1", pts_dino_v1, pts_wphc_v1)]
            if n_views_pack > 1:
                views_map.append((f"v{n_views_pack}", pts_dino_all, pts_wphc_all))

            for v_tag, pd, pw_arr in views_map:
                for rm, (n_r, comp_hit) in reg_modes.items():
                    S = csr_matrix(
                        (np.ones(n_hit, dtype=np.float32), (comp_hit, np.arange(n_hit))),
                        shape=(n_r, n_hit),
                    )
                    cnt = np.maximum(np.asarray(S.sum(axis=1)).ravel(), 1.0).astype(np.float32)
                    rf_d = (S @ pd) / cnt[:, None]
                    rf_w = (S @ pw_arr) / cnt[:, None]
                    dino_arrays[f"{v_tag}_{rm}_multi"] = rf_d.astype(np.float16)
                    dino_arrays[f"{v_tag}_{rm}_last"] = rf_d[:, -768:].astype(np.float16)
                    wphc_arrays[f"{v_tag}_{rm}_wphc"] = rf_w.astype(np.float32)

        np.savez_compressed(out_dir / f"{pname}_dino.npz", **dino_arrays)
        np.savez_compressed(out_dir / f"{pname}_wphc.npz", **wphc_arrays)
        dt = time.perf_counter() - t_p
        summary["packs"][pname] = {
            "n_views": n_views_pack,
            "c_dino": int(c_dino),
            "c_wphc": int(pts_wphc_v1.shape[1]),
            "duration_s": round(dt, 2),
        }
        print(f"[modal] {pname}: {n_views_pack} views, C_dino={c_dino}, C_wphc={pts_wphc_v1.shape[1]}, {dt:.1f} s", flush=True)

    vol_out.commit()
    summary["total_duration_s"] = round(time.perf_counter() - t_start, 2)
    return summary


@app.function(
    image=dino_image,
    gpu="L40S",
    timeout=1800,
    volumes={"/vol/data": vol_data, "/vol/out": vol_out},
)
def run_phase2_duel_modal(
    pack_names: list[str],
    *,
    steps: int = 1200,
    n_pairs: int = 4,
    img_size: int = 224,
    seed: int = 42,
    run_tag: str = "duel_v1",
) -> dict[str, Any]:
    """Lance le duel controle Phase 2 (`SpecFreeDINOv2DoRA` vs `ScratchMicroReliefCNN`) sur Modal L40S."""
    from dino_relief.train_duel import run_duel_training

    res = run_duel_training(
        packs_dir=Path("/vol/data/packs"),
        out_dir=Path("/vol/out") / run_tag,
        pack_names=pack_names,
        steps=steps,
        n_pairs=n_pairs,
        img_size=img_size,
        seed=seed,
    )
    vol_data.commit()
    vol_out.commit()
    return res


@app.function(
    image=dino_image,
    gpu="L40S",
    timeout=900,
    volumes={"/vol/data": vol_data, "/vol/out": vol_out},
)
def run_phase2_duel_infer_modal(
    pack_names: list[str],
    *,
    run_tag: str = "duel_v4",
    out_subdir: str = "feats_v16",
) -> dict[str, Any]:
    """Inference rapide (rot4 + 2-scale TTA + nv^4) depuis des poids sauvegardes dans `/vol/out/<run_tag>`."""
    from dino_relief.train_duel import run_duel_infer_only

    base = Path("/vol/out") / run_tag
    res = run_duel_infer_only(
        ckpt_dir=base,
        packs_dir=Path("/vol/data/packs"),
        out_dir=base / out_subdir,
        pack_names=pack_names,
    )
    vol_out.commit()
    return res


@app.local_entrypoint()
def main(
    mode: str = "zeroshot",
    packs: str = "rock_d8,sneakers_d4,null_flat_glossy_print,null_uniform_weave",
    steps: int = 1200,
    n_pairs: int = 4,
    img_size: int = 224,
    run_tag: str = "duel_v1",
    out_subdir: str = "zeroshot_feats",
) -> None:
    pack_list = [p.strip() for p in packs.split(",") if p.strip()]
    if mode == "zeroshot":
        res = run_zeroshot_dinov2_packs.remote(pack_list, out_subdir=out_subdir)
    elif mode == "duel":
        res = run_phase2_duel_modal.remote(
            pack_list, steps=steps, n_pairs=n_pairs, img_size=img_size, run_tag=run_tag
        )
    elif mode == "duel-infer":
        res = run_phase2_duel_infer_modal.remote(pack_list, run_tag=run_tag, out_subdir=out_subdir)
    else:
        raise ValueError(f"Mode inconnu : {mode}")
    print(json.dumps(res, indent=2))
