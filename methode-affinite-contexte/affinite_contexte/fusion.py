"""Partition commune à plusieurs poses d'un même objet : une étiquette par point de surface, la même dans chaque vue.

Le réseau lit chaque pose séparément. Un point de surface vu par plusieurs poses a donc plusieurs vecteurs `z`. La
log-cote de deux points est la moyenne de celles des poses qui les voient tous les deux. Deux points jamais vus ensemble
n'apportent rien : ils se rejoignent par les points qui les relient.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import torch
from scipy.spatial import cKDTree

from .descripteurs import depuis_cache
from .entrainement import charger_reseau
from .garde import GARDE_VERITE
from .modele import CELLULES_MIN
from .partition import APPUIS, _affinite, _appartenance, nettoyer, optimiser
from .reglage import CALIBRATION, ecrire, lire


def correspondances(lots):
    """`c[k][j]` : pour chaque cellule de la pose `k`, sa cellule dans la pose `j`, ou -1 si elle n'y est pas vue."""
    P = [lot.P[lot.rep].cpu().numpy() for lot in lots]
    N = [lot.Ng[lot.rep].cpu().numpy() for lot in lots]
    arbres = [cKDTree(p) for p in P]
    c = []
    for k, lot in enumerate(lots):
        ligne = []
        for j, autre in enumerate(lots):
            if j == k:
                ligne.append(np.arange(len(P[k])))
                continue
            rayon = 1.5 * max(lot.pas * lot.q, autre.pas * autre.q)
            d, i = arbres[j].query(P[k], distance_upper_bound=rayon)
            i = np.where(np.isfinite(d), i, 0)
            ligne.append(np.where(np.isfinite(d) & ((N[k] * N[j][i]).sum(1) > 0.7), i, -1))
        c.append(ligne)
    return c


class Scene:
    """Toutes les poses d'un objet, prêtes à être partitionnées avec différents décalages."""

    @torch.no_grad()
    def __init__(self, reseau, lots, essais=8, graine=0):
        lus = [lire(reseau, lot, reseau.regle, essais) for lot in lots]
        self.zs, self.masques = [z for z, _ in lus], [m for _, m in lus]
        self.c = correspondances(lots)
        dev = self.zs[0][0][0].device
        # Appuis répartis sur la surface : une cellule vue par trois poses compte trois fois moins
        poids = [1 / np.sum([x >= 0 for x in ligne], 0) for ligne in self.c]
        self.n = float(sum(p.sum() for p in poids))
        tous = np.concatenate(poids)
        tire = np.sort(np.random.default_rng(graine).choice(len(tous), min(APPUIS, len(tous)), False, tous / tous.sum()))
        pose = np.repeat(np.arange(len(lots)), [len(p) for p in poids])[tire]
        rang = np.concatenate([np.arange(len(p)) for p in poids])[tire]
        self.appuis = np.stack([[self.c[k][j][i] for k, i in zip(pose, rang)] for j in range(len(lots))])
        S = torch.zeros(len(tire), len(tire), device=dev)
        self.vues = torch.zeros_like(S)
        for z, a in zip(self.zs, self.appuis):
            v = np.flatnonzero(a >= 0)
            tv, ta = torch.as_tensor(v, device=dev), torch.as_tensor(a[v], device=dev)
            S[tv[:, None], tv] += _affinite(z, ta, ta)
            self.vues[tv[:, None], tv] += 1
        S = S / self.vues.clamp_min(1)
        self.S = (S + S.T) / 2

    @torch.no_grad()
    def partitionner(self, decalage):
        """Étiquettes des cellules de chaque pose, communes à toutes, et marge entre les deux meilleurs matériaux."""
        S = torch.where(self.vues > 0, self.S + decalage, 0.0)
        e = optimiser(S, max(3, round(CELLULES_MIN * len(S) / self.n)))
        u, dev = _appartenance(e, S.device), S.device
        sommes, comptes = [], []
        for z, a in zip(self.zs, self.appuis):
            v = np.flatnonzero(a >= 0)
            ia, uv = torch.as_tensor(a[v], device=dev), u[torch.as_tensor(v, device=dev)]
            toutes = torch.arange(len(z[0][0]), device=dev)
            sommes.append(torch.cat([_affinite(z, toutes[d:d + 8192], ia) @ uv for d in range(0, len(toutes), 8192)]))
            comptes.append(uv.sum(0))
        sorties = []
        for ligne, masque in zip(self.c, self.masques):
            s, n = torch.zeros(len(ligne[0]), u.shape[1], device=dev), torch.zeros(len(ligne[0]), u.shape[1], device=dev)
            for j, i in enumerate(ligne):
                v = torch.as_tensor(np.flatnonzero(i >= 0), device=dev)
                s[v] += sommes[j][torch.as_tensor(i[i >= 0], device=dev)]
                n[v] += comptes[j]
            m = torch.where(n > 0, s / n.clamp_min(1), -torch.inf)
            haut = m.topk(min(2, m.shape[1]), dim=1).values
            marge = (haut[:, 0] - haut[:, -1]).clamp(max=16) if m.shape[1] > 1 else torch.full((len(m),), 16.0)
            e_k = m.argmax(1).cpu().numpy()
            presents = np.unique(e_k)
            sorties.append((presents[nettoyer(e_k, masque)], marge.cpu().numpy()))
        return sorties
