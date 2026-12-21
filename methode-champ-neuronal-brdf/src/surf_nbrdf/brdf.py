"""Modele BRDF physique + neuronal differentiable sur GPU (VarPro exact + multi-lobes + 2 rebonds).

Coeur mathematique :
1. **Projection Variable exacte de Golub-Pereyra (1 DDL par canal)** pour les slots dielectriques :
   - `phi_{i,t}^{(k)} = w_{i,t} * [ nl * (1 - c_fresnel_k * F_avg + sigma_ON_k * f_ON) + beta_DD * e_dd_rel ]`
   - Poids `w_{i,t}` strictement geometriques (independants de `I`) et identiques sur R, V, B.
   - `rho_hat_{i,c}^{(k)} = relu( sum(phi * (y - s)) / (sum(phi^2) + eps) )` calcule analytiquement
     dans chaque passe avant -> invariance algebrique exacte a la recoloration diffuse (P1) !
2. **Competition mutuellement exclusive Dielectrique vs Conducteur** :
   - Slots dielectriques (`is_metal == False`) : `rho_d >= 0` libre par surfel (VarPro), Fresnel
     achromatique `F0_k * c_illum` (`F0_k in [0.015, 0.11]`).
   - Slots conducteurs (`is_metal == True`) : `rho_d == 0` strict, Fresnel chromatique RVB
     `F0_{k,c} * c_illum` (`F0_{k,c} in [0.12, 1.5]`) -> separation exacte or / acier / laiton / alu (Q14) !
3. **BRDF multi-lobes anisotrope + Sheen Charlie + MLP residuel borne de Rusinkiewicz** :
   - GGX anisotrope aligne sur le tenseur de micro-pentes + 2e lobe large (metaux brosses / clearcoat)
     + sheen textile de Charlie (Estevez & Kulla 2017) + petit MLP residuel initialise a zero avec
     penalite L2 renforcee sur `theta_d` (anti-surajustement des 3 anneaux MARTINE, P8).
4. **Transport 2 rebonds `D->D` & `D->S`** pre-trace (`s07_bol`) avec gain positif borne `beta_DD, beta_DS`.
5. **Perte robuste Student-t (`nu = 4`) sur mesures non saturees + perte censuree Tobit (hinge)** sur pics satures.
"""

from __future__ import annotations

import math
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.checkpoint import checkpoint as _torch_checkpoint


def _ggx_d_aniso(
    cos_th: torch.Tensor,
    h_t1: torch.Tensor,
    h_t2: torch.Tensor,
    alpha_x: torch.Tensor,
    alpha_y: torch.Tensor,
) -> torch.Tensor:
    """Distribution microfacettes GGX anisotrope normalisee `D(h)` (exacte, stable en fp32)."""
    ax2 = (alpha_x * alpha_x).clamp_min(1e-7)
    ay2 = (alpha_y * alpha_y).clamp_min(1e-7)
    c2 = (cos_th * cos_th).clamp(1e-7, 1.0)
    # Sur les surfaces isotropes (h_t1=h_t2=0), on retrouve exactement sin^2(th)/ax2 + cos^2(th)
    sin2_aniso = (h_t1 * h_t1) / ax2 + (h_t2 * h_t2) / ay2
    # Securite : sin2_aniso doit etre >= 0, et si h_t1==h_t2==0 utiliser (1 - c2)/ax2
    is_iso = ((h_t1 * h_t1 + h_t2 * h_t2) < 1e-10)
    term = torch.where(is_iso, (1.0 - c2) / ax2 + c2, sin2_aniso + c2)
    denom = math.pi * alpha_x * alpha_y * term * term
    return 1.0 / denom.clamp_min(1e-12)


def _smith_g1_ggx(cos_t: torch.Tensor, alpha: torch.Tensor) -> torch.Tensor:
    c = cos_t.clamp(1e-4, 1.0)
    a2 = (alpha * alpha).clamp_min(1e-7)
    tan2 = (1.0 - c * c) / (c * c)
    return 2.0 / (1.0 + torch.sqrt(1.0 + a2 * tan2))


def _charlie_d(cos_th: torch.Tensor, alpha_sh: torch.Tensor) -> torch.Tensor:
    """Lobe de sheen textile Charlie (Estevez & Kulla, SIGGRAPH 2017)."""
    inv_a = 1.0 / alpha_sh.clamp(0.05, 1.0)
    sin_th = torch.sqrt((1.0 - cos_th * cos_th).clamp_min(1e-6))
    return ((2.0 + inv_a) * (sin_th ** inv_a)) / (2.0 * math.pi)


def _schlick(f0: torch.Tensor, cos_td: torch.Tensor) -> torch.Tensor:
    om = (1.0 - cos_td.clamp(0.0, 1.0))
    om5 = om * om * om * om * om
    return f0 + (1.0 - f0) * om5


def _oren_nayar_kernel(nl: torch.Tensor, nv: torch.Tensor, l_dir: torch.Tensor, v_dir: torch.Tensor, nrm: torch.Tensor) -> torch.Tensor:
    """Noyau angulaire `f_ON` (Oren-Nayar 1994) precalculable une fois depuis la geometrie pure."""
    c_i = nl.clamp(1e-4, 1.0)
    c_o = nv.clamp(1e-4, 1.0)
    s_i = torch.sqrt((1.0 - c_i * c_i).clamp_min(0.0))
    s_o = torch.sqrt((1.0 - c_o * c_o).clamp_min(0.0))
    # Projections tangentes pour cos(phi_i - phi_o)
    l_t = l_dir - nl.unsqueeze(-1) * nrm.unsqueeze(1)
    v_t = v_dir - nv.unsqueeze(-1) * nrm.unsqueeze(1)
    l_n = torch.linalg.norm(l_t, dim=-1).clamp_min(1e-6)
    v_n = torch.linalg.norm(v_t, dim=-1).clamp_min(1e-6)
    cos_dphi = ((l_t * v_t).sum(dim=-1) / (l_n * v_n)).clamp(-1.0, 1.0)
    sin_alpha = torch.maximum(s_i, s_o)
    tan_beta = torch.minimum(s_i, s_o) / torch.maximum(c_i, c_o)
    return torch.relu(cos_dphi) * sin_alpha * tan_beta


class RusinkiewiczResidualMLP(nn.Module):
    """MLP residuel partage sur les angles de Rusinkiewicz (4 -> 16 -> 16 -> K), VRAM < 200 Mo."""

    def __init__(self, n_slots: int, hidden: int = 16) -> None:
        super().__init__()
        self.n_slots = n_slots
        self.fc1 = nn.Linear(4, hidden)
        self.fc2 = nn.Linear(hidden, hidden)
        self.fc_out = nn.Linear(hidden, n_slots)
        # Initialisation a zero de la derniere couche -> demarrage exact sur le modele analytique GGX !
        nn.init.zeros_(self.fc_out.weight)
        nn.init.zeros_(self.fc_out.bias)

    def forward(
        self,
        log_th: torch.Tensor,
        cos_2th: torch.Tensor,
        om_td2: torch.Tensor,
        nl_nv: torch.Tensor,
    ) -> torch.Tensor:
        """Renvoie `0.35 * tanh(mlp)` de forme `[R, K, T]` sans dupliquer les activations selon `K`."""
        g = torch.stack([log_th, cos_2th, om_td2, nl_nv], dim=-1)  # [R, T, 4]
        h = F.silu(self.fc1(g))
        h = F.silu(self.fc2(h))
        raw = self.fc_out(h).permute(0, 2, 1)  # [R, K, T]
        return 0.35 * torch.tanh(raw)

    def l2_penalty(self) -> torch.Tensor:
        # Penalite renforcee (x5) sur la colonne `om_td2` (index 2) contre surajustement 3 anneaux MARTINE
        w1 = self.fc1.weight
        pen_td = 5.0 * (w1[:, 2] ** 2).sum()
        pen_all = (w1 ** 2).sum() + (self.fc2.weight ** 2).sum() + (self.fc_out.weight ** 2).sum()
        return 1e-3 * (pen_all + pen_td)


class MultiLobeSurfNBRDF(nn.Module):
    """Banque differentiable de `K` slots BRDF (dielectriques VarPro + conducteurs exclusifs) + champ `u_i`."""

    def __init__(
        self,
        n_surfels: int,
        n_diel: int = 8,
        n_met: int = 4,
        c_illum_init: torch.Tensor | None = None,
        use_mlp: bool = True,
        use_relief: bool = True,
    ) -> None:
        super().__init__()
        self.n_surfels = n_surfels
        self.n_diel = n_diel
        self.n_met = n_met
        self.n_slots = n_diel + n_met
        self.use_mlp = use_mlp
        self.use_relief = use_relief

        is_metal = torch.zeros(self.n_slots, dtype=torch.bool)
        if n_met > 0:
            is_metal[n_diel:] = True
        self.register_buffer("is_metal", is_metal)

        # Echelle et teinte globale partagee de l'eclairage (100 % P8, auto-calibree par objet)
        if c_illum_init is None:
            c_illum_init = torch.ones(3, dtype=torch.float32)
        self.log_c_illum = nn.Parameter(torch.log(c_illum_init.clamp_min(1e-3)))

        # Initialisation propre des rugosites de base (echelle logarithmique en alpha = r^2)
        if n_diel == 12:
            r_diel = torch.tensor(
                [0.04, 0.065, 0.10, 0.14, 0.20, 0.28, 0.38, 0.50, 0.62, 0.74, 0.84, 0.92],
                dtype=torch.float32,
            )
        elif n_diel == 8:
            r_diel = torch.tensor([0.05, 0.09, 0.14, 0.22, 0.34, 0.50, 0.70, 0.88], dtype=torch.float32)
        else:
            r_diel = torch.exp(torch.linspace(math.log(0.04), math.log(0.92), max(1, n_diel)))[:n_diel]
        r_met = torch.tensor([0.08, 0.20, 0.18, 0.26], dtype=torch.float32)
        if n_met != len(r_met):
            r_met = torch.exp(torch.linspace(math.log(0.08), math.log(0.35), max(1, n_met)))[:n_met]
        alpha0 = torch.cat([r_diel * r_diel, r_met * r_met]) if n_met > 0 else (r_diel * r_diel)
        # Parametre de rugosite libre `eta_k` (log alpha)
        self.eta = nn.Parameter(torch.log(alpha0.clamp(1e-4, 0.95)))

        # Fresnel :
        # - Dielectriques : scalaire `f0_diel_logit` -> sigmoid dans [0.015, 0.11] (centre ~0.04)
        # - Conducteurs : RVB `f0_met_logit` -> sigmoid dans [0.12, 1.40] (or, laiton, acier, alu)
        self.f0_diel_raw = nn.Parameter(torch.full((max(1, n_diel),), -1.0))  # ~0.041
        met_init = torch.zeros((max(1, n_met), 3), dtype=torch.float32)
        if n_met >= 1:
            met_init[0] = torch.tensor([0.0, 0.0, 0.0])  # metal neutre poli (~0.76)
        if n_met >= 2:
            met_init[1] = torch.tensor([-0.55, -0.55, -0.55])  # acier / alu brosse (~0.58)
        if n_met >= 3:
            # Or chaud : F0 ~ [1.00, 0.72, 0.30] -> p = [0.69, 0.47, 0.14] -> logit ~ [0.80, -0.12, -1.80]
            met_init[2] = torch.tensor([0.80, -0.12, -1.80])
        if n_met >= 4:
            # Laiton / bronze : F0 ~ [0.90, 0.74, 0.42] -> p = [0.61, 0.48, 0.23] -> logit ~ [0.45, -0.06, -1.18]
            met_init[3] = torch.tensor([0.45, -0.06, -1.18])
        self.f0_met_raw = nn.Parameter(met_init)

        # Deuxieme lobe GGX large (demarre quasi nul pour GGX exact au pas 0; croit si metal brosse / clearcoat)
        self.w2_raw = nn.Parameter(torch.full((self.n_slots,), -6.0))
        self.d_eta2_raw = nn.Parameter(torch.full((self.n_slots,), 1.0))  # plus large que lobe 1

        # Anisotropie GGX (bornee dans [-0.65, 0.65]) et Sheen Charlie textile (quasi nul au pas 0)
        self.aniso_raw = nn.Parameter(torch.zeros(self.n_slots))
        self.w_sheen_raw = nn.Parameter(torch.full((self.n_slots,), -6.0))
        self.a_sheen_raw = nn.Parameter(torch.zeros(self.n_slots))

        # Parametres diffus par slot dielectrique : Oren-Nayar `sigma_ON` et attenuation Principled `c_fresnel`
        self.sigma_on_raw = nn.Parameter(torch.full((self.n_slots,), -2.5))
        self.c_fresnel_raw = nn.Parameter(torch.full((self.n_slots,), -0.5))

        # Gains globaux 2 rebonds BVH (non negatifs, bornes pour securite si maillage imprecis)
        self.beta_dd_raw = nn.Parameter(torch.tensor(0.0))  # sigmoid * 1.5 -> ~0.75
        self.beta_ds_raw = nn.Parameter(torch.tensor(0.0))  # sigmoid * 1.5 -> ~0.75

        # Champ continu de rugosite par surfel `u_i` (NON BORNE, regularise par energie biharmonique!)
        self.u_field = nn.Parameter(torch.zeros(n_surfels, dtype=torch.float32))

        # Prototypes micro-relief F1-4 (6D) par slot
        self.tau_mu = nn.Parameter(torch.zeros(self.n_slots, 6))
        self.tau_log_s = nn.Parameter(torch.full((self.n_slots, 6), math.log(0.5)))

        # MLP residuel de Rusinkiewicz (optionnel)
        self.mlp = RusinkiewiczResidualMLP(self.n_slots) if use_mlp else None

    def get_f0_rgb(self) -> torch.Tensor:
        """Renvoie `F0 [K, 3]` en unites physiques (avant multiplication par `c_illum`)."""
        parts = []
        if self.n_diel > 0:
            f0_d = 0.015 + 0.095 * torch.sigmoid(self.f0_diel_raw[: self.n_diel])  # [Kd]
            parts.append(f0_d.unsqueeze(1).expand(-1, 3))
        if self.n_met > 0:
            f0_m = 0.12 + 1.28 * torch.sigmoid(self.f0_met_raw[: self.n_met])  # [Km, 3]
            parts.append(f0_m)
        return torch.cat(parts, dim=0)

    def get_c_illum(self) -> torch.Tensor:
        return torch.exp(self.log_c_illum.clamp(-4.0, 4.0))

    def predict_slots(
        self,
        geom: dict[str, torch.Tensor],
        slot_indices: torch.Tensor | None = None,
        use_u: bool = True,
        detach_u: bool = False,
        surfel_slice: slice | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        """Predit `(s_spec [R, K_sel, T, 3], phi_diff [R, K_sel, T])` en unites normalisees `I / E`.

        Parametres
        ----------
        geom : dict pre-calcule sur GPU contenant `nl`, `nv`, `cos_th`, `cos_td`, `h_t1`, `h_t2`,
               `f_on`, `e_dd_rel`, `e_ds_narrow_rel`, `e_ds_broad_rel`, `log_th`, `cos_2th`,
               `om_td2`, `nl_nv`, `ao`, `aniso_strength`.
        """
        nl = geom["nl"]  # [R, T]
        nv = geom["nv"]  # [R, T]
        cos_th = geom["cos_th"]  # [R, T]
        cos_td = geom["cos_td"]  # [R, T]
        h_t1 = geom["h_t1"]  # [R, T]
        h_t2 = geom["h_t2"]  # [R, T]
        f_on = geom["f_on"]  # [R, T]
        e_dd_gray = geom["e_dd_gray_rel"]  # [R, T]
        e_ds_n = geom["e_ds_narrow_rel"]  # [R, T, 3]
        e_ds_b = geom["e_ds_broad_rel"]  # [R, T, 3]
        aniso_str = geom["aniso_strength"]  # [R]

        if slot_indices is None:
            idx = torch.arange(self.n_slots, device=nl.device)
        else:
            idx = slot_indices

        eta_k = self.eta[idx]  # [Ks]
        f0_all = self.get_f0_rgb()[idx]  # [Ks, 3]
        c_illum = self.get_c_illum()  # [3]
        w2 = 0.6 * torch.sigmoid(self.w2_raw[idx])  # [Ks]
        d_eta2 = 0.4 + 2.5 * torch.sigmoid(self.d_eta2_raw[idx])  # [Ks]
        e_aniso = 0.65 * torch.tanh(self.aniso_raw[idx])  # [Ks]
        w_sh = 0.25 * torch.sigmoid(self.w_sheen_raw[idx])  # [Ks]
        a_sh = 0.08 + 0.85 * torch.sigmoid(self.a_sheen_raw[idx])  # [Ks]
        sigma_on = 0.65 * torch.sigmoid(self.sigma_on_raw[idx])  # [Ks]
        c_fres = 1.2 * torch.sigmoid(self.c_fresnel_raw[idx])  # [Ks]
        beta_dd = 1.5 * torch.sigmoid(self.beta_dd_raw)
        beta_ds = 1.5 * torch.sigmoid(self.beta_ds_raw)
        is_met = self.is_metal[idx]  # [Ks]

        # Champ de rugosite non borne `u_i` (centre implicitement par regularisation)
        n_r = int(nl.shape[0])
        if use_u:
            u_all = self.u_field if surfel_slice is None else self.u_field[surfel_slice]
            u = u_all.detach() if detach_u else u_all  # [R_chunk]
            log_alpha = eta_k.unsqueeze(0) + u.unsqueeze(1)  # [R_chunk, Ks]
        else:
            log_alpha = eta_k.unsqueeze(0).expand(n_r, -1)
        alpha = torch.exp(log_alpha.clamp(-7.5, -0.02))  # [R, Ks] in [5.5e-4, 0.98]

        # Anisotropie ponderee par la force directionnelle locale (isotrope sur surfaces lisses)
        aniso_eff = e_aniso.unsqueeze(0) * aniso_str.unsqueeze(1)  # [R, Ks]
        ax = (alpha * torch.exp(aniso_eff)).clamp(5e-4, 0.99)
        ay = (alpha * torch.exp(-aniso_eff)).clamp(5e-4, 0.99)

        # Broadcast vers [R, Ks, T]
        c_th = cos_th.unsqueeze(1)
        c_td = cos_td.unsqueeze(1)
        nl_3 = nl.unsqueeze(1)
        nv_3 = nv.unsqueeze(1)
        ax_3 = ax.unsqueeze(2)
        ay_3 = ay.unsqueeze(2)
        a_3 = alpha.unsqueeze(2)

        D1 = _ggx_d_aniso(c_th, h_t1.unsqueeze(1), h_t2.unsqueeze(1), ax_3, ay_3)
        G1 = _smith_g1_ggx(nl_3, a_3) * _smith_g1_ggx(nv_3, a_3)
        lobe1 = D1 * G1 / (4.0 * nv_3.clamp_min(0.15))

        # 2e lobe GGX isotrope large
        a2 = (alpha * torch.exp(d_eta2.unsqueeze(0))).clamp(1e-3, 0.99).unsqueeze(2)
        D2 = _ggx_d_aniso(c_th, torch.zeros_like(c_th), torch.zeros_like(c_th), a2, a2)
        G2 = _smith_g1_ggx(nl_3, a2) * _smith_g1_ggx(nv_3, a2)
        lobe2 = D2 * G2 / (4.0 * nv_3.clamp_min(0.15))

        # Sheen Charlie (pour fibres textiles / paille)
        sheen = _charlie_d(c_th, a_sh.view(1, -1, 1)) * (1.0 / (4.0 * (nl_3 + nv_3 - nl_3 * nv_3).clamp_min(0.25)))

        geom_spec = lobe1 + w2.view(1, -1, 1) * lobe2 + w_sh.view(1, -1, 1) * sheen

        if self.mlp is not None:
            res_log = self.mlp(geom["log_th"], geom["cos_2th"], geom["om_td2"], geom["nl_nv"])[:, idx, :]
            geom_spec = geom_spec * torch.exp(res_log)

        # Fresnel RVB : [1, Ks, 1, 3] avec Schlick en theta_d -> [R, Ks, T, 3]
        f_sch = _schlick(f0_all.view(1, -1, 1, 3), c_td.unsqueeze(-1))
        s_direct = geom_spec.unsqueeze(-1) * f_sch * c_illum.view(1, 1, 1, 3)

        # Rebond 2-bounces D->S (miroir de la paroi opposee en cavite, e.g. `s07_bol`)
        # Note : `e_ds_n` et `e_ds_b` sont deja normalises par `E`, dans les memes unites que `geom_spec` !
        w_n = torch.exp(-alpha / 0.035).unsqueeze(2).unsqueeze(-1)  # [R, Ks, 1, 1]
        w_b = (torch.exp(-alpha / 0.18) - torch.exp(-alpha / 0.035)).clamp_min(0.0).unsqueeze(2).unsqueeze(-1)
        f_v = _schlick(f0_all.view(1, -1, 1, 3), nv_3.unsqueeze(-1))
        s_ds = beta_ds * f_v * c_illum.view(1, 1, 1, 3) * (
            w_n * e_ds_n.unsqueeze(1) + w_b * e_ds_b.unsqueeze(1)
        )

        # Sur un conducteur en cavite (ex. interieur d'un bord de moka_pot), un rebond ambiant colore `F0 * e_dd` existe
        s_met_dd = (
            is_met.to(nl.dtype).view(1, -1, 1, 1)
            * 0.5
            * beta_dd
            * f0_all.view(1, -1, 1, 3)
            * c_illum.view(1, 1, 1, 3)
            * (geom["e_dd_rel"].unsqueeze(1) / math.pi)
        )

        s_spec = s_direct + s_ds + s_met_dd  # [R, Ks, T, 3]

        # Base diffuse 1 colonne `phi_diff [R, Ks, T]` pour Projection Variable exacte (dielectriques seulement)
        # Note : strictement independante de `I` et identique sur R, V, B -> invariance P1 algebrique !
        f0_mean = f0_all.mean(dim=-1).view(1, -1, 1)  # [1, Ks, 1]
        f_nl = _schlick(f0_mean, nl_3)
        f_nv = _schlick(f0_mean, nv_3)
        att_p = (1.0 - c_fres.view(1, -1, 1) * 0.5 * (f_nl + f_nv)).clamp_min(0.2)
        on_mod = 1.0 + sigma_on.view(1, -1, 1) * f_on.unsqueeze(1)
        phi_diff = nl_3 * att_p * on_mod + beta_dd * e_dd_gray.unsqueeze(1)
        return s_spec, phi_diff

    def _compute_slot_nll_chunk(
        self,
        y_obs: torch.Tensor,
        w_geom: torch.Tensor,
        obs_mask: torch.Tensor,
        sat_mask: torch.Tensor,
        sat_floor: torch.Tensor,
        geom: dict[str, torch.Tensor],
        sigma_noise: torch.Tensor,
        micro_feat: torch.Tensor | None,
        micro_gate: torch.Tensor | None,
        slot_indices: torch.Tensor | None,
        use_u: bool,
        detach_u: bool,
        rho_given: torch.Tensor | None,
        nu: float,
        relief_weight: float,
        surfel_slice: slice | None = None,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        s_spec, phi_diff = self.predict_slots(
            geom, slot_indices=slot_indices, use_u=use_u, detach_u=detach_u, surfel_slice=surfel_slice
        )
        idx = torch.arange(self.n_slots, device=y_obs.device) if slot_indices is None else slot_indices
        is_met = self.is_metal[idx]  # [Ks]

        # Masque d'observations non saturees et saturees dans l'ensemble courant (D_fit ou D_val)
        m_unsat = obs_mask & (~sat_mask)  # [R, T]
        m_sat = obs_mask & sat_mask  # [R, T]
        w_u = (w_geom * m_unsat.to(w_geom.dtype)).unsqueeze(1)  # [R, 1, T]
        w_s = (w_geom * m_sat.to(w_geom.dtype)).unsqueeze(1)  # [R, 1, T]

        if rho_given is None:
            # Projection Variable analytique exacte (Golub-Pereyra) :
            # rho_hat_{i,k,c} = relu( sum_t w_u^2 * phi * (y - s) / (sum_t w_u^2 * phi^2 + eps) )
            w2 = w_u * w_u  # [R, 1, T]
            w2_phi = w2 * phi_diff  # [R, Ks, T]
            denom = (w2_phi * phi_diff).sum(dim=2).clamp_min(1e-6)  # [R, Ks]
            diff_ys = y_obs.unsqueeze(1) - s_spec  # [R, Ks, T, 3]
            num = (w2_phi.unsqueeze(-1) * diff_ys).sum(dim=2)  # [R, Ks, 3]
            rho_diel = torch.relu(num / denom.unsqueeze(-1))  # [R, Ks, 3]
            # Zero strict sur conducteurs (`is_metal == True`) !
            rho_hat = torch.where(is_met.view(1, -1, 1), torch.zeros_like(rho_diel), rho_diel)
        else:
            rho_hat = rho_given

        y_pred = s_spec + rho_hat.unsqueeze(2) * phi_diff.unsqueeze(-1)  # [R, Ks, T, 3]

        # Residus ponderes geometriquement sur observations non saturees -> Student-t
        # Note : normalise par sigma_noise scalaire d'objet (STRICTEMENT independant de l'albedo du surfel!)
        inv_sig = 1.0 / sigma_noise.clamp_min(1e-4)
        res_u = (y_obs.unsqueeze(1) - y_pred) * w_u.unsqueeze(-1) * inv_sig  # [R, Ks, T, 3]
        sq_u = (res_u * res_u).mean(dim=-1)  # [R, Ks, T]
        nll_u = 0.5 * (nu + 1.0) * torch.log1p(sq_u / nu) * m_unsat.unsqueeze(1).to(y_obs.dtype)

        # Observations saturees : perte Tobit censuree a un cote (penalise uniquement si y_pred < sat_floor)
        shortfall = torch.relu(sat_floor.unsqueeze(1).unsqueeze(-1) - y_pred) * w_s.unsqueeze(-1) * inv_sig
        sq_s = (shortfall * shortfall).mean(dim=-1)  # [R, Ks, T]
        # Poids x1.5 sur pics satures pour empecher les dielectriques d'effacer les metaux satures
        nll_s = 1.5 * 0.5 * (nu + 1.0) * torch.log1p(sq_s / nu) * m_sat.unsqueeze(1).to(y_obs.dtype)

        nll_per_obs = nll_u + nll_s  # [R, Ks, T]

        # Moyenner par surfel sur le nombre d'observations valides (normalisation propre entre surfels)
        n_obs_surf = obs_mask.to(y_obs.dtype).sum(dim=1).clamp_min(1.0)  # [R]
        nll_surf = nll_per_obs.sum(dim=2) / n_obs_surf.unsqueeze(1)  # [R, Ks]

        # Terme micro-relief F1-4 (actif uniquement ou `micro_gate > 0`, donc ~0 sur surfaces lisses / imprimes plats)
        if self.use_relief and micro_feat is not None and micro_gate is not None and relief_weight > 0.0:
            mu_t = self.tau_mu[idx].unsqueeze(0)  # [1, Ks, 6]
            s_t = torch.exp(self.tau_log_s[idx].clamp(-2.5, 2.0)).unsqueeze(0)  # [1, Ks, 6]
            z_t = (micro_feat.unsqueeze(1) - mu_t) / s_t
            nll_t = (0.5 * (nu + 1.0) * torch.log1p((z_t * z_t) / nu) + self.tau_log_s[idx].clamp(-2.5, 2.0).unsqueeze(0)).mean(dim=-1)
            nll_surf = nll_surf + relief_weight * micro_gate.unsqueeze(1) * nll_t

        return nll_surf, nll_per_obs, rho_hat

    def compute_slot_nll(
        self,
        y_obs: torch.Tensor,
        w_geom: torch.Tensor,
        obs_mask: torch.Tensor,
        sat_mask: torch.Tensor,
        sat_floor: torch.Tensor,
        geom: dict[str, torch.Tensor],
        sigma_noise: torch.Tensor,
        micro_feat: torch.Tensor | None = None,
        micro_gate: torch.Tensor | None = None,
        slot_indices: torch.Tensor | None = None,
        use_u: bool = True,
        detach_u: bool = False,
        rho_given: torch.Tensor | None = None,
        nu: float = 4.0,
        relief_weight: float = 0.25,
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Calcule la NLL robuste Student-t + Tobit par `(surfel, slot)` `[R, Ks]` avec VarPro exact.

        Decoupe automatiquement en lots sur `R` avec checkpointing si `R * Ks * T > 45M` (garantit
        `< 12 Go` VRAM meme sur `sneakers` d4 `28 000` surfels x `16` slots x `240` rayons !).
        """
        n_r = int(y_obs.shape[0])
        n_t = int(y_obs.shape[1])
        n_k = int(len(slot_indices)) if slot_indices is not None else self.n_slots
        if n_r * n_k * n_t <= 45_000_000:
            return self._compute_slot_nll_chunk(
                y_obs, w_geom, obs_mask, sat_mask, sat_floor, geom, sigma_noise,
                micro_feat, micro_gate, slot_indices, use_u, detach_u, rho_given, nu, relief_weight, None,
            )

        chunk_r = max(1024, int(32_000_000 // max(n_k * n_t, 1)))
        surf_list, obs_list, rho_list = [], [], []
        for s0 in range(0, n_r, chunk_r):
            s1 = min(n_r, s0 + chunk_r)
            sl = slice(s0, s1)
            g_sl = {k: v[sl] for k, v in geom.items()}
            mf_sl = micro_feat[sl] if micro_feat is not None else None
            mg_sl = micro_gate[sl] if micro_gate is not None else None
            rg_sl = rho_given[sl] if rho_given is not None else None
            if torch.is_grad_enabled():
                def _run_ck(
                    _eta_req: torch.Tensor,
                    y_c: torch.Tensor,
                    w_c: torch.Tensor,
                    _sl: slice = sl,
                    _g: dict[str, torch.Tensor] = g_sl,
                    _om: torch.Tensor = obs_mask[sl],
                    _sm: torch.Tensor = sat_mask[sl],
                    _sf: torch.Tensor = sat_floor[sl],
                    _mf: torch.Tensor | None = mf_sl,
                    _mg: torch.Tensor | None = mg_sl,
                    _rg: torch.Tensor | None = rg_sl,
                ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
                    return self._compute_slot_nll_chunk(
                        y_c, w_c, _om, _sm, _sf, _g, sigma_noise,
                        _mf, _mg, slot_indices, use_u, detach_u, _rg, nu, relief_weight, _sl,
                    )
                ns, no, rh = _torch_checkpoint(_run_ck, self.eta, y_obs[sl], w_geom[sl], use_reentrant=False)
            else:
                ns, no, rh = self._compute_slot_nll_chunk(
                    y_obs[sl], w_geom[sl], obs_mask[sl], sat_mask[sl], sat_floor[sl], g_sl, sigma_noise,
                    mf_sl, mg_sl, slot_indices, use_u, detach_u, rg_sl, nu, relief_weight, sl,
                )
            surf_list.append(ns)
            obs_list.append(no)
            rho_list.append(rh)
        return torch.cat(surf_list, dim=0), torch.cat(obs_list, dim=0), torch.cat(rho_list, dim=0)


def precalculer_geometrie_gpu(cache: dict, device: torch.device) -> dict[str, torch.Tensor]:
    """Transfere les tenseurs geometriques d'un cache sur GPU et precalcule `f_on`, `h_t1`, `h_t2`, poids `w_geom`."""
    E = torch.from_numpy(cache["E"].astype("float32")).to(device)  # [R, T]
    I_cal = torch.from_numpy(cache["I_cal"].astype("float32")).to(device)  # [R, T, 3]
    nl = torch.from_numpy(cache["nl"].astype("float32")).to(device).clamp(0.0, 1.0)
    nv = torch.from_numpy(cache["nv"].astype("float32")).to(device).clamp(0.0, 1.0)
    cos_th = torch.from_numpy(cache["cos_th"].astype("float32")).to(device).clamp(0.0, 1.0)
    cos_td = torch.from_numpy(cache["cos_td"].astype("float32")).to(device).clamp(0.0, 1.0)
    l_dir = torch.from_numpy(cache["l_dir"].astype("float32")).to(device)
    v_dir = torch.from_numpy(cache["v_dir"].astype("float32")).to(device)
    nrm = torch.from_numpy(cache["normales"].astype("float32")).to(device)
    t_aniso = torch.from_numpy(cache["t_aniso"].astype("float32")).to(device)
    valid = torch.from_numpy(cache["valid"].astype("bool")).to(device)
    sat_frac = torch.from_numpy(cache["sat_frac"].astype("float32")).to(device)
    sat_floor = torch.from_numpy(cache["sat_floor"].astype("float32")).to(device)
    fit_mask = torch.from_numpy(cache["fit_mask"].astype("bool")).to(device)
    val_mask = torch.from_numpy(cache["val_mask"].astype("bool")).to(device)
    ao = torch.from_numpy(cache["ao"].astype("float32")).to(device)
    e_dd = torch.from_numpy(cache["e_dd"].astype("float32")).to(device)
    e_ds_n = torch.from_numpy(cache["e_ds_narrow"].astype("float32")).to(device)
    e_ds_b = torch.from_numpy(cache["e_ds_broad"].astype("float32")).to(device)
    micro_feat = torch.from_numpy(cache["micro_feat"].astype("float32")).to(device)

    E_safe = E.clamp_min(1e-6)
    y_obs = torch.where(valid.unsqueeze(-1), I_cal / E_safe.unsqueeze(-1), torch.zeros_like(I_cal))

    # Poids purement geometriques (STRICTEMENT independants de `I` et identiques sur R, V, B!)
    # Stratification angulaire par cone `theta_h` pour ne pas noyer les pics speculaires (< 14 deg)
    # dans les 85 % d'observations diffuses hors-reflet (100 % P8 et P1 invariant a la recoloration!).
    e_vals = E[valid]
    e_med = torch.median(e_vals).clamp_min(1e-6) if e_vals.numel() > 0 else torch.tensor(1.0, device=device)
    w_e = torch.sqrt((E / e_med).clamp(0.05, 8.0)) * torch.sqrt(nv.clamp(0.15, 1.0))
    c6 = math.cos(math.radians(6.0))
    c14 = math.cos(math.radians(14.0))
    c25 = math.cos(math.radians(25.0))
    w_ang = torch.ones_like(cos_th)
    w_ang = torch.where(cos_th >= c25, torch.full_like(w_ang, 1.5), w_ang)
    w_ang = torch.where(cos_th >= c14, torch.full_like(w_ang, 2.5), w_ang)
    w_ang = torch.where(cos_th >= c6, torch.full_like(w_ang, 4.0), w_ang)
    w_geom = torch.where(valid, (w_e * w_ang).clamp(0.25, 6.0), torch.zeros_like(w_e))

    # Projections tangentes du vecteur median h pour GGX anisotrope
    h_vec = F.normalize(l_dir + v_dir, dim=-1, eps=1e-6)
    t1 = F.normalize(t_aniso - (t_aniso * nrm).sum(dim=-1, keepdim=True) * nrm, dim=-1, eps=1e-6)
    t2 = torch.cross(nrm, t1, dim=-1)
    h_t1 = (h_vec * t1.unsqueeze(1)).sum(dim=-1)
    h_t2 = (h_vec * t2.unsqueeze(1)).sum(dim=-1)

    # Porte lisse d'anisotropie et de micro-relief (vaut ~0 sur surfaces lisses / imprimes plats)
    rms_g = micro_feat[:, 5]  # log1p(rms_g / 0.05)
    aniso_raw = micro_feat[:, 2].clamp(0.0, 1.0)
    # Seuil au-dessus du bruit numerique de pente (~0.06 rad -> log1p(1.2) ~ 0.78)
    micro_gate = torch.sigmoid((rms_g - 0.85) * 4.0)
    aniso_strength = micro_gate * aniso_raw

    f_on = _oren_nayar_kernel(nl, nv, l_dir, v_dir, nrm)

    e_dd_rel = torch.where(valid.unsqueeze(-1), e_dd / E_safe.unsqueeze(-1), torch.zeros_like(e_dd)).clamp(0.0, 4.0)
    e_dd_gray_rel = e_dd_rel.mean(dim=-1)
    e_ds_narrow_rel = torch.where(valid.unsqueeze(-1), e_ds_n / E_safe.unsqueeze(-1), torch.zeros_like(e_ds_n)).clamp(0.0, 4.0)
    e_ds_broad_rel = torch.where(valid.unsqueeze(-1), e_ds_b / E_safe.unsqueeze(-1), torch.zeros_like(e_ds_b)).clamp(0.0, 4.0)

    # Caracteristiques Rusinkiewicz pour le MLP residuel
    th_rad = torch.acos(cos_th.clamp(0.0, 1.0 - 1e-6))
    log_th = torch.log1p(th_rad / 0.05)
    cos_2th = 2.0 * cos_th * cos_th - 1.0
    om_td2 = (1.0 - cos_td) ** 2
    nl_nv = nl * nv

    sat_mask = sat_frac >= 0.05

    return {
        "y_obs": y_obs,
        "w_geom": w_geom,
        "valid": valid,
        "fit_obs": valid & fit_mask,
        "val_obs": valid & val_mask,
        "sat_mask": sat_mask,
        "sat_floor": sat_floor,
        "nl": nl,
        "nv": nv,
        "cos_th": cos_th,
        "cos_td": cos_td,
        "h_t1": h_t1,
        "h_t2": h_t2,
        "f_on": f_on,
        "ao": ao,
        "e_dd_rel": e_dd_rel,
        "e_dd_gray_rel": e_dd_gray_rel,
        "e_ds_narrow_rel": e_ds_narrow_rel,
        "e_ds_broad_rel": e_ds_broad_rel,
        "log_th": log_th,
        "cos_2th": cos_2th,
        "om_td2": om_td2,
        "nl_nv": nl_nv,
        "micro_feat": micro_feat,
        "micro_gate": micro_gate,
        "aniso_strength": aniso_strength,
    }
