"""Modeles Phase 2 : `SpecFree-DINOv2` (DoRA r=8 sur les 6 derniers blocs) vs `Scratch-CNN` temoin (~2 M params).

Strictement aveugles a la couleur : entree = `M_micro [B, 3, H, W]` dans `[0, 1]`.
Sortie = carte dense de descripteurs L2-normalises `[B, D=128, H/4, W/4]`.
"""

from __future__ import annotations

import math
from typing import Any

import torch
import torch.nn as nn
import torch.nn.functional as F


class DoRALinear(nn.Module):
    """Weight-Decomposed Low-Rank Adaptation (DoRA, ICML 2024) sur une couche Linear figee."""

    def __init__(self, base: nn.Linear, rank: int = 8, alpha: float = 16.0) -> None:
        super().__init__()
        self.base = base
        for p in self.base.parameters():
            p.requires_grad = False
        in_f, out_f = base.in_features, base.out_features
        self.rank = int(rank)
        self.scaling = float(alpha) / max(self.rank, 1)
        self.lora_A = nn.Parameter(torch.empty(self.rank, in_f))
        self.lora_B = nn.Parameter(torch.zeros(out_f, self.rank))
        nn.init.kaiming_uniform_(self.lora_A, a=math.sqrt(5))
        with torch.no_grad():
            m_init = base.weight.detach().norm(dim=1)  # [out_f]
        self.magnitude = nn.Parameter(m_init.clone())

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        w = self.base.weight + self.scaling * (self.lora_B @ self.lora_A)
        w_norm = w.norm(dim=1, keepdim=True).clamp(min=1e-6)
        w_eff = (self.magnitude.unsqueeze(1) / w_norm) * w
        return F.linear(x, w_eff, self.base.bias)


class SpecFreeDINOv2DoRA(nn.Module):
    """`dinov2_vitb14_reg` (Apache 2.0) fige + DoRA r=8 sur les 6 derniers blocs + tete multi-echelles dilatée."""

    def __init__(
        self,
        model_name: str = "vit_base_patch14_reg4_dinov2.lvd142m",
        *,
        out_dim: int = 128,
        dora_blocks: int = 6,
        rank: int = 8,
        layers: tuple[int, ...] = (5, 8, 11),
    ) -> None:
        super().__init__()
        import timm

        self.layers = tuple(layers)
        self.backbone = timm.create_model(model_name, pretrained=True, dynamic_img_size=True)
        for p in self.backbone.parameters():
            p.requires_grad = False

        # Injection DoRA sur les `dora_blocks` derniers blocs ViT (qkv + proj + fc1 + fc2)
        blocks = list(self.backbone.blocks)
        for blk in blocks[-dora_blocks:]:
            blk.attn.qkv = DoRALinear(blk.attn.qkv, rank=rank)
            blk.attn.proj = DoRALinear(blk.attn.proj, rank=rank)
            blk.mlp.fc1 = DoRALinear(blk.mlp.fc1, rank=rank)
            blk.mlp.fc2 = DoRALinear(blk.mlp.fc2, rank=rank)

        c_in = 768 * len(self.layers)
        # Tete multi-echelles legerement dilatee + branche haute resolution sur M_micro pour affiner les frontieres !
        self.dino_proj = nn.Sequential(
            nn.Conv2d(c_in, 256, kernel_size=1, bias=False),
            nn.GroupNorm(16, 256),
            nn.GELU(),
            nn.Conv2d(256, 192, kernel_size=3, padding=1, bias=False),
            nn.GroupNorm(16, 192),
            nn.GELU(),
        )
        # Petite branche locale haute frequence (stride 4) qui conserve la nettete des frontieres sous 14 px
        self.local_stem = nn.Sequential(
            nn.Conv2d(3, 32, kernel_size=5, stride=2, padding=2, bias=False),
            nn.GroupNorm(8, 32),
            nn.GELU(),
            nn.Conv2d(32, 64, kernel_size=3, stride=2, padding=1, bias=False),
            nn.GroupNorm(8, 64),
            nn.GELU(),
            nn.Conv2d(64, 64, kernel_size=3, padding=2, dilation=2, bias=False),
            nn.GroupNorm(8, 64),
            nn.GELU(),
        )
        self.fuse_head = nn.Sequential(
            nn.Conv2d(192 + 64, 192, kernel_size=3, padding=1, bias=False),
            nn.GroupNorm(16, 192),
            nn.GELU(),
            nn.Conv2d(192, out_dim, kernel_size=1),
        )
        self.register_buffer("mean", torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1))

    def forward(self, m_micro: torch.Tensor) -> torch.Tensor:
        _, _, h, w = m_micro.shape
        # Pad au multiple de 14 si besoin pour ViT-B/14
        ph = int(math.ceil(h / 14) * 14)
        pw = int(math.ceil(w / 14) * 14)
        x_vit = F.pad(m_micro, (0, pw - w, 0, ph - h), mode="replicate") if (ph > h or pw > w) else m_micro
        x_vit = (x_vit - self.mean) / self.std

        inter = self.backbone.forward_intermediates(
            x_vit, indices=list(self.layers), norm=True, output_fmt="NCHW", intermediates_only=True
        )
        cat = torch.cat([F.normalize(f, dim=1) for f in inter], dim=1)
        f_dino = self.dino_proj(cat)

        f_loc = self.local_stem(m_micro)  # [B, 64, H/4, W/4]
        f_dino_up = F.interpolate(f_dino, size=f_loc.shape[-2:], mode="bilinear", align_corners=False)
        out = self.fuse_head(torch.cat([f_dino_up, f_loc], dim=1))
        return F.normalize(out, dim=1)


class _ResDilatedBlock(nn.Module):
    def __init__(self, ch: int, dilation: int = 1) -> None:
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(ch, ch, kernel_size=3, padding=dilation, dilation=dilation, bias=False),
            nn.GroupNorm(16, ch),
            nn.GELU(),
            nn.Conv2d(ch, ch, kernel_size=3, padding=1, bias=False),
            nn.GroupNorm(16, ch),
        )
        self.act = nn.GELU()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.act(x + self.net(x))


class ScratchMicroReliefCNN(nn.Module):
    """Temoin scientifique strict (~2.1 M params entraines depuis zero sur les MEMES cartes `M_micro`).

    Architecture multi-echelles a pyramide dilatee (champ recepteur ~64 px = ~15 mm en d4)
    pour verifier honnetement si `dinov2_vitb14_reg` apporte >= +0,02 sur un CNN leger sans poids pre-entraines.
    """

    def __init__(self, out_dim: int = 128) -> None:
        super().__init__()
        self.stem = nn.Sequential(
            nn.Conv2d(3, 64, kernel_size=5, stride=2, padding=2, bias=False),
            nn.GroupNorm(8, 64),
            nn.GELU(),
            nn.Conv2d(64, 128, kernel_size=3, stride=2, padding=1, bias=False),
            nn.GroupNorm(16, 128),
            nn.GELU(),
        )
        self.stage1 = nn.Sequential(_ResDilatedBlock(128, 1), _ResDilatedBlock(128, 2))
        self.down2 = nn.Sequential(
            nn.Conv2d(128, 192, kernel_size=3, stride=2, padding=1, bias=False),
            nn.GroupNorm(16, 192),
            nn.GELU(),
            _ResDilatedBlock(192, 1),
            _ResDilatedBlock(192, 2),
            _ResDilatedBlock(192, 4),
        )
        self.down3 = nn.Sequential(
            nn.Conv2d(192, 192, kernel_size=3, stride=2, padding=1, bias=False),
            nn.GroupNorm(16, 192),
            nn.GELU(),
            _ResDilatedBlock(192, 1),
            _ResDilatedBlock(192, 2),
        )
        self.head = nn.Sequential(
            nn.Conv2d(128 + 192 + 192, 192, kernel_size=3, padding=1, bias=False),
            nn.GroupNorm(16, 192),
            nn.GELU(),
            nn.Conv2d(192, out_dim, kernel_size=1),
        )

    def forward(self, m_micro: torch.Tensor) -> torch.Tensor:
        f1 = self.stage1(self.stem(m_micro))  # [B, 128, H/4, W/4]
        f2 = self.down2(f1)                   # [B, 192, H/8, W/8]
        f3 = self.down3(f2)                   # [B, 192, H/16, W/16]
        f2_up = F.interpolate(f2, size=f1.shape[-2:], mode="bilinear", align_corners=False)
        f3_up = F.interpolate(f3, size=f1.shape[-2:], mode="bilinear", align_corners=False)
        out = self.head(torch.cat([f1, f2_up, f3_up], dim=1))
        return F.normalize(out, dim=1)


def dense_contrastive_material_loss(
    feats: torch.Tensor,
    mat_labels: torch.Tensor,
    *,
    temperature: float = 0.12,
    n_samples: int = 256,
) -> torch.Tensor:
    """Perte contrastive dense supervisee + compacite intra-materiau (favorise un effondrement net sur K=1 homogene).

    `feats`: `[B, D, Hf, Wf]` L2-normalise, `mat_labels`: `[B, H, W]` int64.
    """
    B, D, Hf, Wf = feats.shape
    lab_ds = F.interpolate(mat_labels.unsqueeze(1).float(), size=(Hf, Wf), mode="nearest").squeeze(1).long()
    tot_loss = feats.new_tensor(0.0)
    n_valid = 0

    for b in range(B):
        fb = feats[b].permute(1, 2, 0).reshape(-1, D)  # [N, D]
        lb = lab_ds[b].reshape(-1)
        n = fb.shape[0]
        idx = torch.randperm(n, device=feats.device)[: min(n_samples, n)]
        fs = fb[idx]
        ls = lb[idx]

        # Compacite intra-classe explicite (y compris sur les images homogenes K=1!)
        uniq = torch.unique(ls)
        compact_loss = feats.new_tensor(0.0)
        protos = []
        for u in uniq:
            sel = fs[ls == u]
            if sel.shape[0] >= 2:
                proto = F.normalize(sel.mean(dim=0, keepdim=True), dim=-1)
                protos.append(proto)
                compact_loss = compact_loss + (1.0 - (sel @ proto.T)).mean()
        compact_loss = compact_loss / max(len(uniq), 1)

        if len(uniq) == 1:
            # Image homogene (K=1) : minimiser strictement la dispersion interne (y compris imprime 10:1 et noir/blanc!)
            tot_loss = tot_loss + 1.5 * compact_loss
            n_valid += 1
            continue

        # SupCon par paires + separation de prototypes
        sim = (fs @ fs.T) / temperature
        eye = torch.eye(fs.shape[0], device=feats.device, dtype=torch.bool)
        pos_mask = (ls.unsqueeze(0) == ls.unsqueeze(1)) & ~eye
        # Stabilite numerique log-softmax hors diagonale
        sim_masked = sim.masked_fill(eye, -1e9)
        log_prob = sim_masked - torch.logsumexp(sim_masked, dim=1, keepdim=True)
        pos_cnt = pos_mask.sum(dim=1)
        has_pos = pos_cnt > 0
        if has_pos.any():
            supcon = -(log_prob * pos_mask.float()).sum(dim=1)[has_pos] / pos_cnt[has_pos].float()
            loss_b = supcon.mean() + 0.5 * compact_loss
        else:
            loss_b = compact_loss

        if len(protos) >= 2:
            P = torch.cat(protos, dim=0)  # [K, D]
            psim = P @ P.T
            off = ~torch.eye(len(protos), device=feats.device, dtype=torch.bool)
            # Pousse les materiaux differents vers cos_sim <= 0.15
            loss_b = loss_b + 0.5 * F.relu(psim[off] - 0.15).mean()

        tot_loss = tot_loss + loss_b
        n_valid += 1

    return tot_loss / max(n_valid, 1)
