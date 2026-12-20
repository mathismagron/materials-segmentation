"""Reseau V1 `SharedPyrStencilNet` et pertes d'entrainement (Blueprint 1 V1).

Le reseau ne voit que les `features` de la barriere F1 (aucune intensite brute ni albedo) et la geometrie
`geom_film`. Toutes les operations sur la dimension des observations K sont des operations d'ensemble
masquees : le meme jeu de poids sert pour tout K et tout nombre de LED M (P8).
"""

from __future__ import annotations

import math

import numpy as np
import torch
from torch import nn
import torch.nn.functional as F
from torch.utils.checkpoint import checkpoint as grad_checkpoint_fn

from .types import (
    LABEL_C,
    LABEL_IGNORE,
    LABEL_J,
    NUM_GROUPS,
    BarrierOutput,
    ChartBatch,
    EdgePrediction,
    ModelConfig,
)

LOSS_WEIGHTS: dict[str, float] = {"jcu": 1.0, "inv": 0.5, "delta": 0.2, "pred": 0.2, "z": 0.1}
TRAIN_CLASS_WEIGHTS: tuple[float, float, float] = (2.5, 1.0, 1.0)
GROUPDRO_ETA: float = 0.01
SUPCON_TEMPERATURE: float = 0.1
SUPCON_SITES_PER_CHART: int = 128


def adjust_logits_for_prior(
    logits: torch.Tensor,
    class_weights: tuple[float, float, float] = TRAIN_CLASS_WEIGHTS,
) -> torch.Tensor:
    """Corrige les logits de la ponderation d'entrainement (ajustement bayesien Blueprint 1 §2.3)."""
    w = torch.tensor(class_weights, dtype=logits.dtype, device=logits.device)
    return logits - torch.log(w.clamp_min(1e-6))


def build_grid_edge_coords(
    h: int, w: int, stride: int = 1, device: torch.device | str | None = None
) -> tuple[torch.Tensor, np.ndarray, np.ndarray]:
    """Aretes 4-voisines d'une grille h x w (sous-echantillonnee par `stride`).

    Les noeuds sont numerotes `iy * nx + ix` sur la grille sous-echantillonnee. Chaque arete relie u a v,
    son point milieu est en coordonnees texel pleine resolution, et sa normale (ny, nx) va de u vers v.
    Retourne (edge_coords [1, E, 4] float32 (y, x, ny, nx), edges_uv [E, 2] int64, edge_lengths [E] float64).
    """
    stride = max(int(stride), 1)
    ys = np.arange(0, h, stride, dtype=np.float64)
    xs = np.arange(0, w, stride, dtype=np.float64)
    ny_, nx_ = len(ys), len(xs)
    idx = np.arange(ny_ * nx_).reshape(ny_, nx_)
    gy, gx = np.meshgrid(ys, xs, indexing="ij")

    hu, hv = idx[:, :-1].ravel(), idx[:, 1:].ravel()
    hy = gy[:, :-1].ravel()
    hx = 0.5 * (gx[:, :-1] + gx[:, 1:]).ravel()
    vu, vv = idx[:-1, :].ravel(), idx[1:, :].ravel()
    vy = 0.5 * (gy[:-1, :] + gy[1:, :]).ravel()
    vx = gx[:-1, :].ravel()

    coords = np.concatenate(
        [
            np.stack([hy, hx, np.zeros_like(hy), np.ones_like(hy)], -1),
            np.stack([vy, vx, np.ones_like(vy), np.zeros_like(vy)], -1),
        ],
        0,
    )
    edges = np.concatenate([np.stack([hu, hv], -1), np.stack([vu, vv], -1)], 0).astype(np.int64)
    lengths = np.full(len(edges), float(stride), dtype=np.float64)
    edge_coords = torch.as_tensor(coords, dtype=torch.float32, device=device).unsqueeze(0)
    return edge_coords, edges, lengths


def _masked_mean_k(x: torch.Tensor, m: torch.Tensor) -> torch.Tensor:
    """Moyenne sur K masquee. x [B, K, C, H, W], m [B, K, 1, H, W] -> [B, C, H, W]."""
    return (x * m).sum(1) / m.sum(1).clamp_min(1.0)


class SetConv2DBlock(nn.Module):
    """H' = ReLU(FiLM(GN(Conv3x3(H) + Conv1x1(moyenne_o(H))))), residuel si les canaux sont egaux."""

    def __init__(self, in_ch: int, out_ch: int, geom_dim: int = 10) -> None:
        super().__init__()
        self.conv3 = nn.Conv2d(in_ch, out_ch, 3, padding=1)
        self.conv1 = nn.Conv2d(in_ch, out_ch, 1)
        groups = math.gcd(8, out_ch) or 1
        self.norm = nn.GroupNorm(groups, out_ch)
        self.film = nn.Linear(geom_dim, 2 * out_ch)
        nn.init.zeros_(self.film.weight)
        nn.init.zeros_(self.film.bias)
        self.residual = in_ch == out_ch

    def forward(self, x: torch.Tensor, mask: torch.Tensor, geom_film: torch.Tensor) -> torch.Tensor:
        b, k, c, h, w = x.shape
        pooled = _masked_mean_k(x, mask)
        y = self.conv3(x.reshape(b * k, c, h, w)).reshape(b, k, -1, h, w)
        y = y + self.conv1(pooled).unsqueeze(1)
        oc = y.shape[2]
        y = self.norm(y.reshape(b * k, oc, h, w)).reshape(b, k, oc, h, w)
        gb = self.film(geom_film).view(b, k, 2, oc, 1, 1)
        y = y * (1.0 + gb[:, :, 0]) + gb[:, :, 1]
        y = F.relu(y)
        if self.residual:
            y = y + x
        return y * mask


class _PMA(nn.Module):
    """Pooling par attention sur K avec `seeds` graines apprises et masque de validite."""

    def __init__(self, dim: int, seeds: int) -> None:
        super().__init__()
        self.seeds = nn.Parameter(torch.randn(seeds, dim) / math.sqrt(dim))
        self.key = nn.Conv2d(dim, dim, 1)
        self.value = nn.Conv2d(dim, dim, 1)
        self.scale = 1.0 / math.sqrt(dim)

    def forward(self, x: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        b, k, c, h, w = x.shape
        flat = x.reshape(b * k, c, h, w)
        kk = self.key(flat).reshape(b, k, c, h, w)
        vv = self.value(flat).reshape(b, k, c, h, w)
        scores = torch.einsum("bkchw,sc->bskhw", kk, self.seeds) * self.scale
        m = mask.squeeze(2).unsqueeze(1) > 0.5
        scores = scores.masked_fill(~m, -1e4)
        attn = torch.softmax(scores, dim=2) * m.to(scores.dtype)
        attn = attn / attn.sum(2, keepdim=True).clamp_min(1e-6)
        out = torch.einsum("bskhw,bkchw->bschw", attn, vv)
        return out.reshape(b, -1, h, w)


class SharedPyrStencilNet(nn.Module):
    """Tronc SetConv2D partage sur 3 echelles, lecture d'arete par stencil et Transformer 1D symetrise."""

    def __init__(self, cfg: ModelConfig | None = None) -> None:
        super().__init__()
        self.cfg = cfg = cfg or ModelConfig()
        chans = (cfg.in_channels,) + tuple(cfg.trunk_channels)
        self.blocks = nn.ModuleList(
            [SetConv2DBlock(chans[i], chans[i + 1], cfg.geom_dim) for i in range(len(cfg.trunk_channels))]
        )
        c_top = cfg.trunk_channels[-1]
        self.feat_dim = c_top
        self.pma = _PMA(c_top, cfg.pma_seeds)
        self.post = nn.Conv2d(c_top * cfg.pma_seeds, c_top, 1)

        prof_dim = c_top * cfg.num_scales
        d = cfg.edge_hidden_dim
        self.edge_in = nn.Linear(prof_dim, d)
        self.edge_pos = nn.Parameter(torch.randn(cfg.stencil_positions, d) * 0.02)
        layer = nn.TransformerEncoderLayer(
            d, cfg.edge_num_heads, dim_feedforward=2 * d, dropout=cfg.dropout, batch_first=True, norm_first=True
        )
        self.edge_tf = nn.TransformerEncoder(layer, cfg.edge_num_layers, enable_nested_tensor=False)
        self.edge_norm = nn.LayerNorm(d)
        self.head_jcu = nn.Linear(d, 3)
        self.head_jump = nn.Linear(d, 1)
        self.head_slope = nn.Linear(d, 1)

        self.desc = nn.Sequential(
            nn.Conv2d(prof_dim, c_top, 1), nn.ReLU(), nn.Conv2d(c_top, cfg.descriptor_dim, 1)
        )

        self.pred_geom = nn.Linear(cfg.geom_dim, c_top)
        self.pred_mean_head = nn.Sequential(nn.Conv2d(2 * c_top, c_top, 1), nn.ReLU(), nn.Conv2d(c_top, 3, 1))
        self.scale_geom = nn.Linear(cfg.geom_dim, c_top)
        self.pred_scale_head = nn.Sequential(nn.Conv2d(2 * c_top, c_top, 1), nn.ReLU(), nn.Conv2d(c_top, 3, 1))
        self.use_grad_checkpoint: bool = False

    def set_grad_checkpointing(self, enabled: bool = True) -> None:
        self.use_grad_checkpoint = bool(enabled)

    def trunk_parameters(self) -> list[nn.Parameter]:
        mods = [self.blocks, self.pma, self.post]
        return [p for m in mods for p in m.parameters()]

    def scale_head_parameters(self) -> list[nn.Parameter]:
        return list(self.scale_geom.parameters()) + list(self.pred_scale_head.parameters())

    def _trunk(self, x: torch.Tensor, mask: torch.Tensor, geom_film: torch.Tensor) -> torch.Tensor:
        for blk in self.blocks:
            if self.use_grad_checkpoint and self.training and torch.is_grad_enabled():
                x = grad_checkpoint_fn(blk, x, mask, geom_film, use_reentrant=False)
            else:
                x = blk(x, mask, geom_film)
        return self.post(self.pma(x, mask))

    def _pyramid(self, feats: torch.Tensor, mask: torch.Tensor, geom_film: torch.Tensor) -> list[torch.Tensor]:
        b, k, c, h, w = feats.shape
        maps = []
        for s in range(self.cfg.num_scales):
            f = 2**s
            if f == 1:
                fs, ms = feats, mask
            else:
                num = F.avg_pool2d((feats * mask).reshape(b * k, c, h, w), f, ceil_mode=True)
                den = F.avg_pool2d(mask.reshape(b * k, 1, h, w), f, ceil_mode=True)
                hs, ws = num.shape[-2:]
                fs = (num / den.clamp_min(1e-6)).reshape(b, k, c, hs, ws)
                ms = (den > 0).to(feats.dtype).reshape(b, k, 1, hs, ws)
                fs = fs * ms
            maps.append(self._trunk(fs, ms, geom_film))
        return maps

    def _stencil(self, maps: list[torch.Tensor], edge_coords: torch.Tensor, h: int, w: int,
                 pixel_size_mm: float) -> torch.Tensor:
        cfg = self.cfg
        b, e, _ = edge_coords.shape
        p = cfg.stencil_positions
        t = cfg.stencil_tangential_offsets
        dev = edge_coords.device
        # Coordonnees de grille toujours en float32 (evite la quantification bf16 a ~0.5 px)
        along = torch.arange(p, device=dev, dtype=torch.float32) - (p - 1) / 2.0
        across = torch.arange(t, device=dev, dtype=torch.float32) - (t - 1) / 2.0
        y0, x0 = edge_coords[..., 0:1].float(), edge_coords[..., 1:2].float()
        ny, nx = edge_coords[..., 2:3].float(), edge_coords[..., 3:4].float()
        nrm = torch.sqrt(ny * ny + nx * nx).clamp_min(1e-6)
        ny, nx = ny / nrm, nx / nrm
        ty, tx = nx, -ny
        profs = []
        for s, fmap in enumerate(maps):
            step = cfg.stencil_step_mm_s0 * (2**s) / max(pixel_size_mm, 1e-9)
            a = (along * step).view(1, 1, p, 1)
            c = (across * step).view(1, 1, 1, t)
            py = y0.unsqueeze(-1) + a * ny.unsqueeze(-1) + c * ty.unsqueeze(-1)
            px = x0.unsqueeze(-1) + a * nx.unsqueeze(-1) + c * tx.unsqueeze(-1)
            gy = 2.0 * (py + 0.5) / h - 1.0
            gx = 2.0 * (px + 0.5) / w - 1.0
            grid = torch.stack([gx, gy], -1).reshape(b, e * p, t, 2)
            smp = F.grid_sample(fmap.float(), grid, mode="bilinear", padding_mode="border", align_corners=False)
            smp = smp.to(fmap.dtype).reshape(b, -1, e, p, t).mean(-1)
            profs.append(smp.permute(0, 2, 3, 1))
        return torch.cat(profs, -1)

    def _edge_encode(self, prof: torch.Tensor) -> torch.Tensor:
        b, e, p, c = prof.shape
        x = self.edge_in(prof.reshape(b * e, p, c)) + self.edge_pos.unsqueeze(0)
        x = self.edge_norm(self.edge_tf(x))
        return x.mean(1).reshape(b, e, -1)

    def forward(
        self,
        features: torch.Tensor,
        valid_mask: torch.Tensor,
        geom_film: torch.Tensor,
        edge_coords: torch.Tensor | None = None,
        pixel_size_mm: float = 0.25,
        compute_predictive: bool = False,
        holdout_seed: int | None = None,
    ) -> EdgePrediction:
        """features [B, K, 8, H, W], valid_mask [B, K, H, W], geom_film [B, K, 10], edge_coords [B, E, 4]."""
        b, k, c, h, w = features.shape
        mask = valid_mask.to(features.dtype).unsqueeze(2)
        geom_film = geom_film.to(features.dtype)
        if edge_coords is None:
            ec, _, _ = build_grid_edge_coords(h, w, 1, features.device)
            edge_coords = ec.expand(b, -1, -1)
        edge_coords = edge_coords.to(features.device)

        hold_idx = None
        if compute_predictive:
            hold_idx = self._choose_holdout(valid_mask, holdout_seed)
            if hold_idx is not None:
                drop = torch.zeros(b, k, device=features.device, dtype=features.dtype)
                drop.scatter_(1, hold_idx, 1.0)
                mask = mask * (1.0 - drop).view(b, k, 1, 1, 1)
        feats = features * mask

        maps = self._pyramid(feats, mask, geom_film)
        prof = self._stencil(maps, edge_coords, h, w, pixel_size_mm)
        z1 = self._edge_encode(prof)
        z2 = self._edge_encode(prof.flip(2))
        logits = 0.5 * (self.head_jcu(z1) + self.head_jcu(z2))
        jump = 0.5 * (self.head_jump(z1) + self.head_jump(z2))
        slope = 0.5 * (self.head_slope(z1) + self.head_slope(z2))

        f0 = maps[0]
        ups = [f0] + [F.interpolate(m, size=(h, w), mode="bilinear", align_corners=False) for m in maps[1:]]
        desc = self.desc(torch.cat(ups, 1))
        desc = desc / desc.norm(dim=1, keepdim=True).clamp_min(1e-6)

        pred_mean = pred_scale = None
        if hold_idx is not None:
            kh = hold_idx.shape[1]
            gsel = torch.gather(geom_film, 1, hold_idx.unsqueeze(-1).expand(-1, -1, geom_film.shape[-1]))
            fm = f0.unsqueeze(1).expand(-1, kh, -1, -1, -1)
            gm = self.pred_geom(gsel).view(b, kh, -1, 1, 1).expand(-1, -1, -1, h, w)
            inp = torch.cat([fm, gm], 2).reshape(b * kh, -1, h, w)
            pred_mean = self.pred_mean_head(inp).reshape(b, kh, 3, h, w)
            fd = f0.detach().unsqueeze(1).expand(-1, kh, -1, -1, -1)
            gs = self.scale_geom(gsel.detach()).view(b, kh, -1, 1, 1).expand(-1, -1, -1, h, w)
            inp_s = torch.cat([fd, gs], 2).reshape(b * kh, -1, h, w)
            pred_scale = (F.softplus(self.pred_scale_head(inp_s)) + 1e-3).reshape(b, kh, 3, h, w)

        return EdgePrediction(
            logits_jcu=logits,
            probs_jcu=torch.softmax(logits, -1),
            jump_pred=jump,
            slope_pred=slope,
            site_descriptors=desc,
            pred_mean=pred_mean,
            pred_scale=pred_scale,
            pred_mask=hold_idx,
        )

    def forward_batch(
        self,
        batch: ChartBatch,
        barrier_out: BarrierOutput,
        compute_predictive: bool = False,
        holdout_seed: int | None = None,
    ) -> EdgePrediction:
        b, k = batch.led_ids.shape
        valid = batch.valid_mask.bool() & (batch.led_ids >= 0).view(b, k, 1, 1)
        return self.forward(
            barrier_out.features,
            valid,
            batch.geom_film,
            batch.edge_coords,
            batch.pixel_size_mm,
            compute_predictive,
            holdout_seed,
        )

    @staticmethod
    def _choose_holdout(valid_mask: torch.Tensor, seed: int | None) -> torch.Tensor | None:
        """Tient a part environ 30 % des observations valides (au moins 1 si K_valide >= 2)."""
        b, k = valid_mask.shape[:2]
        obs_valid = valid_mask.reshape(b, k, -1).any(-1)
        n_valid = obs_valid.sum(1)
        n_min = int(n_valid.min().item()) if b else 0
        if n_min < 2:
            return None
        kh = min(max(1, int(round(0.3 * n_min))), n_min - 1)
        gen = None
        if seed is not None:
            gen = torch.Generator(device="cpu")
            gen.manual_seed(int(seed))
        out = []
        for i in range(b):
            cand = torch.nonzero(obs_valid[i].cpu(), as_tuple=False).squeeze(1)
            perm = cand[torch.randperm(len(cand), generator=gen)[:kh]]
            out.append(perm.sort().values)
        return torch.stack(out).to(valid_mask.device)


def _flat_labels(t: torch.Tensor | None, b: int, e: int, device: torch.device) -> torch.Tensor | None:
    if t is None:
        return None
    t = t.to(device)
    if t.dim() == 3:
        t = t.squeeze(-1)
    return t.reshape(b, e)


def _js_divergence(p: torch.Tensor, q: torch.Tensor) -> torch.Tensor:
    p = p.clamp_min(1e-8)
    q = q.clamp_min(1e-8)
    m = 0.5 * (p + q)
    return 0.5 * ((p * (p.log() - m.log())).sum(-1) + (q * (q.log() - m.log())).sum(-1))


def _student_nll(x: torch.Tensor, mu: torch.Tensor, s: torch.Tensor, nu: float) -> torch.Tensor:
    z = (x - mu) / s
    return torch.log(s) + 0.5 * (nu + 1.0) * torch.log1p(z * z / nu)


def _supcon(desc: torch.Tensor, ids: torch.Tensor, n_sites: int, temp: float) -> torch.Tensor | None:
    d, h, w = desc.shape
    flat_ids = ids.reshape(-1)
    cand = torch.nonzero(flat_ids >= 0, as_tuple=False).squeeze(1)
    if cand.numel() < 2:
        return None
    sel = cand[torch.randperm(cand.numel(), device=cand.device)[:n_sites]]
    lab = flat_ids[sel]
    # Ignorer les chartes homogenes (1 seule classe) : sinon SupCon vaut ln(N-1) constant a gradient nul
    if torch.unique(lab).numel() < 2:
        return None
    z = desc.reshape(d, -1)[:, sel].t()
    z = z / z.norm(dim=-1, keepdim=True).clamp_min(1e-6)
    sim = z @ z.t() / temp
    eye = torch.eye(len(sel), dtype=torch.bool, device=z.device)
    sim = sim.masked_fill(eye, -1e4)
    logp = sim - torch.logsumexp(sim, dim=1, keepdim=True)
    pos = (lab.unsqueeze(0) == lab.unsqueeze(1)) & ~eye
    n_pos = pos.sum(1)
    ok = n_pos > 0
    if not bool(ok.any()):
        return None
    per = -(logp * pos.to(logp.dtype)).sum(1)[ok] / n_pos[ok].to(logp.dtype)
    return per.mean()


def compute_training_loss(
    pred: EdgePrediction,
    batch: ChartBatch,
    barrier_out: BarrierOutput,
    pred_recol: EdgePrediction | None = None,
    group_weights: torch.Tensor | None = None,
    cfg: ModelConfig | None = None,
) -> tuple[torch.Tensor, dict[str, float]]:
    """Perte totale L_JCU (GroupDRO) + 0,5 L_inv + 0,2 L_Delta + 0,2 L_pred + 0,1 L_z.

    `group_weights` [NUM_GROUPS], s'il est fourni, est mis a jour en place (pas exponentiel GroupDRO).
    """
    cfg = cfg or ModelConfig()
    logits = pred.logits_jcu
    b, e, _ = logits.shape
    dev = logits.device
    zero = logits.sum() * 0.0
    metrics: dict[str, float] = {}

    labels = _flat_labels(batch.edge_labels, b, e, dev)
    l_jcu = zero
    if labels is not None:
        labels = labels.long()
        keep = labels != LABEL_IGNORE
        if bool(keep.any()):
            # Ponderation fixe reproductible (inversee exactement par adjust_logits_for_prior a l'evaluation)
            cls_w = torch.tensor(TRAIN_CLASS_WEIGHTS, device=dev, dtype=logits.dtype)
            ce = F.cross_entropy(
                logits.reshape(-1, 3),
                labels.clamp_min(0).reshape(-1),
                weight=cls_w,
                reduction="none",
            ).reshape(b, e)
            if batch.group_ids is not None:
                gid = batch.group_ids.to(dev).long()
                if gid.dim() == 1:
                    gid = gid.view(b, 1).expand(b, e)
                gid = gid.reshape(b, e)
                losses, present = [], []
                for g in range(NUM_GROUPS):
                    m = keep & (gid == g)
                    if bool(m.any()):
                        lg = ce[m].mean()
                        losses.append(lg)
                        present.append(g)
                        metrics[f"loss_jcu_g{g}"] = float(lg.detach())
                if losses:
                    if group_weights is not None:
                        with torch.no_grad():
                            for lg, g in zip(losses, present):
                                step_val = min(max(float(lg.detach()), 0.0), 20.0)
                                group_weights[g] = group_weights[g] * math.exp(GROUPDRO_ETA * step_val)
                            group_weights /= group_weights.sum().clamp_min(1e-12)
                        q = group_weights.to(dev)[present]
                    else:
                        q = torch.ones(len(present), device=dev)
                    q = q / q.sum().clamp_min(1e-12)
                    l_jcu = (torch.stack(losses) * q.detach().to(logits.dtype)).sum()
                else:
                    l_jcu = ce[keep].mean()
            else:
                l_jcu = ce[keep].mean()

    l_inv = zero
    if pred_recol is not None and batch.is_recolor_positive is not None:
        pos = batch.is_recolor_positive.to(dev).bool().reshape(b)
        if bool(pos.any()):
            l_inv = _js_divergence(pred.probs_jcu[pos], pred_recol.probs_jcu[pos]).mean()

    l_delta = zero
    if labels is not None:
        jc = (labels == LABEL_J) | (labels == LABEL_C)
        parts = []
        for target, out, log_compress in (
            (batch.edge_jump_target, pred.jump_pred, False),
            (batch.edge_slope_target, pred.slope_pred, True),
        ):
            t = _flat_labels(target, b, e, dev)
            if t is None:
                continue
            m = jc & torch.isfinite(t)
            if bool(m.any()):
                tgt = torch.log1p(t[m].clamp_min(0.0)) if log_compress else t[m]
                parts.append(F.huber_loss(out.squeeze(-1)[m], tgt.to(out.dtype), delta=1.0))
        if parts:
            l_delta = torch.stack(parts).sum()

    l_pred = zero
    if pred.pred_mean is not None and pred.pred_scale is not None and pred.pred_mask is not None:
        idx = pred.pred_mask.to(dev).long()
        feats = barrier_out.features.to(dev)
        kh = idx.shape[1]
        gidx = idx.view(b, kh, 1, 1, 1).expand(-1, -1, feats.shape[2], feats.shape[3], feats.shape[4])
        held = torch.gather(feats, 1, gidx)
        target = held[:, :, 0:3]
        vm = (held[:, :, 4:5] > 0.5).expand_as(target)
        if bool(vm.any()):
            nll = _student_nll(target, pred.pred_mean, pred.pred_scale, cfg.student_df)
            l_pred = nll[vm].mean()

    l_z = zero
    if batch.site_material_ids is not None:
        ids = batch.site_material_ids.to(dev).long()
        parts = []
        for i in range(b):
            lz = _supcon(pred.site_descriptors[i], ids[i], SUPCON_SITES_PER_CHART, SUPCON_TEMPERATURE)
            if lz is not None:
                parts.append(lz)
        if parts:
            l_z = torch.stack(parts).mean()

    total = (
        LOSS_WEIGHTS["jcu"] * l_jcu
        + LOSS_WEIGHTS["inv"] * l_inv
        + LOSS_WEIGHTS["delta"] * l_delta
        + LOSS_WEIGHTS["pred"] * l_pred
        + LOSS_WEIGHTS["z"] * l_z
    )
    metrics.update(
        {
            "loss_total": float(total.detach()),
            "loss_jcu": float(l_jcu.detach()),
            "loss_inv": float(l_inv.detach()),
            "loss_delta": float(l_delta.detach()),
            "loss_pred": float(l_pred.detach()),
            "loss_z": float(l_z.detach()),
        }
    )
    return total, metrics


def estimate_kappa_obj(
    pred_mean: torch.Tensor,
    pred_scale: torch.Tensor,
    target_residual: torch.Tensor,
    valid_mask: torch.Tensor,
    ref_median_z2: float = 1.0,
) -> float:
    """Facteur d'inflation de bruit par objet : kappa = max(1, sqrt(med(z^2) / ref)), z = (r - mu) / s."""
    m = valid_mask.bool()
    if m.shape != target_residual.shape:
        m = m.expand_as(target_residual)
    z = (target_residual - pred_mean) / pred_scale.clamp_min(1e-6)
    z2 = (z * z)[m & torch.isfinite(z)]
    if z2.numel() == 0:
        return 1.0
    med = float(z2.median().item())
    return float(max(1.0, math.sqrt(max(med, 0.0) / max(ref_median_z2, 1e-12))))
