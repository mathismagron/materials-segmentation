# Provenance : vendore en autonomie depuis `methode/dino-microrelief` (commit 33f4d16, audit PASS).
# Import interne reecrit vers `hybride_unifie.microrelief`, garde anti-fuite partagee (`hybride_unifie.garde`).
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
        layers: tuple[int, ...] = (3, 6, 9, 11),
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
            nn.Dropout2d(0.10),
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
    """Temoin scientifique strict (~2.0 M params entraines depuis zero sur les MEMES cartes `M_micro`).

    Architecture multi-echelles a pyramide dilatee (champ recepteur ~64 px = ~15 mm en d4)
    a budget de parametres entrainables appaire a `SpecFreeDINOv2DoRA` (~2.1 M params).
    """

    def __init__(self, out_dim: int = 128) -> None:
        super().__init__()
        self.stem = nn.Sequential(
            nn.Conv2d(3, 48, kernel_size=5, stride=2, padding=2, bias=False),
            nn.GroupNorm(8, 48),
            nn.GELU(),
            nn.Conv2d(48, 80, kernel_size=3, stride=2, padding=1, bias=False),
            nn.GroupNorm(16, 80),
            nn.GELU(),
        )
        self.stage1 = nn.Sequential(_ResDilatedBlock(80, 1), _ResDilatedBlock(80, 2))
        self.down2 = nn.Sequential(
            nn.Conv2d(80, 112, kernel_size=3, stride=2, padding=1, bias=False),
            nn.GroupNorm(16, 112),
            nn.GELU(),
            _ResDilatedBlock(112, 1),
            _ResDilatedBlock(112, 2),
            _ResDilatedBlock(112, 4),
        )
        self.down3 = nn.Sequential(
            nn.Conv2d(112, 128, kernel_size=3, stride=2, padding=1, bias=False),
            nn.GroupNorm(16, 128),
            nn.GELU(),
            _ResDilatedBlock(128, 1),
            _ResDilatedBlock(128, 2),
        )
        self.head = nn.Sequential(
            nn.Conv2d(80 + 112 + 128, 160, kernel_size=3, padding=1, bias=False),
            nn.GroupNorm(16, 160),
            nn.GELU(),
            nn.Conv2d(160, out_dim, kernel_size=1),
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
    is_homog: torch.Tensor | None = None,
    temperature: float = 0.10,
    n_samples_per_img: int = 128,
) -> torch.Tensor:
    """Perte contrastive globale inter-vues + intra-charte + effondrement strict sur chartes homogenes (K=1).

    `feats`: `[B, D, Hf, Wf]` L2-normalise, `mat_labels`: `[B, H, W]` int64 (IDs globaux partages entre vues jumelees!).
    Force :
    1. Compacite forte intra-materiau (et penalite x2,5 + quantile 95 % sur les chartes homogenes K=1 pour eliminer
       totalement la derive positionnelle de DINOv2 sur `rock` et les imprimes plats !).
    2. SupCon global sur les `B * n_samples_per_img` pixels du lot : rapproche un meme materiau vu sous deux
       rotations/courbures/rigs P8/albedos noir-blanc differents et repousse tous les autres materiaux du lot !
    """
    feats = feats.float()
    B, D, Hf, Wf = feats.shape
    lab_ds = F.interpolate(mat_labels.unsqueeze(1).float(), size=(Hf, Wf), mode="nearest").squeeze(1).long()

    all_f: list[torch.Tensor] = []
    all_l: list[torch.Tensor] = []
    compact_loss = feats.new_tensor(0.0)
    hom_loss = feats.new_tensor(0.0)
    n_hom = 0

    for b in range(B):
        fb = feats[b].permute(1, 2, 0).reshape(-1, D)
        lb = lab_ds[b].reshape(-1)
        # Ignorer les pixels hors silhouette (-1)
        valid = lb >= 0
        if valid.sum() < 8:
            continue
        fb = fb[valid]
        lb = lb[valid]
        n = fb.shape[0]
        idx = torch.randperm(n, device=feats.device)[: min(n_samples_per_img, n)]
        fs = fb[idx]
        ls = lb[idx]
        all_f.append(fs)
        all_l.append(ls)

        # Compacite intra-charte par classe (y compris pire quantile sur charte homogene K=1)
        uniq_b = torch.unique(ls)
        for u in uniq_b:
            sel = fs[ls == u]
            if sel.shape[0] >= 4:
                proto = F.normalize(sel.mean(dim=0, keepdim=True), dim=-1)
                dists = 1.0 - (sel @ proto.T).squeeze(-1)
                c_l = dists.mean() + 0.5 * torch.quantile(dists, 0.95)
                if is_homog is not None and bool(is_homog[b].item()):
                    hom_loss = hom_loss + c_l
                    n_hom += 1
                else:
                    compact_loss = compact_loss + c_l

    F_all = torch.cat(all_f, dim=0)  # [N_tot, D]
    L_all = torch.cat(all_l, dim=0)  # [N_tot]
    N = F_all.shape[0]

    # SupCon global sur tout le lot (positifs intra-image + positifs inter-vues jumelees !)
    sim = (F_all @ F_all.T) / temperature
    eye = torch.eye(N, device=feats.device, dtype=torch.bool)
    pos_mask = (L_all.unsqueeze(0) == L_all.unsqueeze(1)) & ~eye
    sim_masked = sim.masked_fill(eye, -1e9)
    log_prob = sim_masked - torch.logsumexp(sim_masked, dim=1, keepdim=True)
    pos_cnt = pos_mask.sum(dim=1)
    has_pos = pos_cnt > 0
    supcon = -(log_prob * pos_mask.float()).sum(dim=1)[has_pos] / pos_cnt[has_pos].float()
    loss_supcon = supcon.mean() if has_pos.any() else feats.new_tensor(0.0)

    # Separation orthogonale des prototypes globaux du lot
    uniq_all = torch.unique(L_all)
    protos = []
    for u in uniq_all:
        sel = F_all[L_all == u]
        if sel.shape[0] >= 4:
            protos.append(F.normalize(sel.mean(dim=0, keepdim=True), dim=-1))
    proto_loss = feats.new_tensor(0.0)
    if len(protos) >= 2:
        P = torch.cat(protos, dim=0)
        psim = P @ P.T
        off = ~torch.eye(len(protos), device=feats.device, dtype=torch.bool)
        proto_loss = F.relu(psim[off] - 0.10).mean()

    loss_c = compact_loss / max(len(uniq_all), 1)
    loss_h = (hom_loss / max(n_hom, 1)) if n_hom > 0 else feats.new_tensor(0.0)
    return loss_supcon + 0.6 * proto_loss + 0.8 * loss_c + 2.5 * loss_h
