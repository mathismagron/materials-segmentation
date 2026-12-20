"""Garde d'albedo certifiee en 2 temps, solveur Multicut et fusion non locale (Blueprint 1, sections 2.4 et 2.5).

Convention de signe du Multicut : le cout d'une partition est la somme des couts c_e des aretes coupees.
Une arete de cout negatif veut etre coupee, une arete de cout positif veut etre fusionnee.

Garanties verifiees par les tests :
- Theoreme 1 : hors certification, c_e(a) >= l_e * m0 > 0 pour tout a in [0, 1].
- Theoreme 2 : apres la passe de stabilite, aucune paire de regions voisines n'a une frontiere de somme positive.
  Toute frontiere porte donc au moins une arete certifiee.
- Theoreme 3 : le soutien replie a longue portee est nul hors des aretes certifiees.
- Theoreme 4 : l'etape 2 (corridor, marcheur aleatoire) garde exactement le nombre de regions de l'etape 1.
"""

from __future__ import annotations

import heapq
from collections import defaultdict
from typing import Any, Sequence

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

from .types import LABEL_C, LABEL_J, LABEL_U, GuardConfig, SegmentationResult


def _as1d(x: Any, n: int, fill: float = 0.0) -> np.ndarray:
    if x is None:
        return np.full(n, fill, dtype=np.float64)
    a = np.asarray(x, dtype=np.float64).reshape(-1)
    if a.size == 1 and n != 1:
        return np.full(n, float(a[0]), dtype=np.float64)
    return a


def _probs(probs_jcu: Any) -> np.ndarray:
    p = np.asarray(probs_jcu, dtype=np.float64).reshape(-1, 3)
    return np.nan_to_num(p, nan=0.0)


def certify_edges(
    probs_jcu: np.ndarray,
    delta_e: np.ndarray | float | None,
    albedo_contrast_local: np.ndarray | float | None,
    sigma_e: np.ndarray | float | None,
    eps_tot: np.ndarray | float,
    cfg: GuardConfig | None = None,
) -> np.ndarray:
    """chi_e = (p_J >= tau_j) & (p_U <= tau_u) & (delta_e > eps_tot * contraste_albedo + z_alpha * sigma_e)."""
    cfg = cfg or GuardConfig()
    p = _probs(probs_jcu)
    e = p.shape[0]
    delta = _as1d(delta_e, e, np.inf)
    contrast = np.abs(_as1d(albedo_contrast_local, e, 0.0))
    sigma = np.abs(_as1d(sigma_e, e, 0.0))
    eps = _as1d(eps_tot, e, 0.0)
    budget = eps * contrast + cfg.z_alpha * sigma
    return (p[:, LABEL_J] >= cfg.tau_j) & (p[:, LABEL_U] <= cfg.tau_u) & (delta > budget)


def compute_folded_long_range_support(
    descriptors: np.ndarray,
    edges_uv: np.ndarray,
    certified_edges: np.ndarray,
    probs_jcu: np.ndarray,
    long_pairs: np.ndarray | None,
    pair_paths: Sequence[Sequence[int]] | None,
    l_hat: float = 0.0,
    cfg: GuardConfig | None = None,
) -> np.ndarray:
    """Soutien replie S_e des paires longues sur l'arete certifiee de plus grand p_J de leur chemin.

    La distance d_ij est la longueur du chemin en nombre d'aretes. Une paire dont le chemin ne traverse
    aucune arete certifiee est abandonnee. S_e = min(s_max, sum s_f), nul hors des aretes certifiees.
    """
    cfg = cfg or GuardConfig()
    e = len(edges_uv)
    support = np.zeros(e, dtype=np.float64)
    if long_pairs is None or pair_paths is None or len(long_pairs) == 0:
        return support
    cert = np.asarray(certified_edges, dtype=bool).reshape(-1)
    p = _probs(probs_jcu)
    z = np.asarray(descriptors, dtype=np.float64)
    pairs = np.asarray(long_pairs, dtype=np.int64).reshape(-1, 2)
    for (i, j), path in zip(pairs, pair_paths):
        path = np.asarray(list(path), dtype=np.int64)
        if path.size == 0:
            continue
        on = path[cert[path]]
        if on.size == 0:
            continue
        target = int(on[np.argmax(p[on, LABEL_J])])
        dist = float(np.linalg.norm(z[i] - z[j]))
        s_f = cfg.kappa_f * max(0.0, dist - cfg.tau_0 - l_hat * float(path.size))
        support[target] += s_f
    support = np.minimum(support, cfg.s_max)
    support[~cert] = 0.0
    return support


def compute_edge_costs(
    probs_jcu: np.ndarray,
    certified_edges: np.ndarray,
    edge_lengths: np.ndarray | float,
    albedo_contrast: np.ndarray | float | None,
    folded_support: np.ndarray | None = None,
    cfg: GuardConfig | None = None,
) -> np.ndarray:
    """Couts d'aretes du Multicut.

    Certifiee : -l_e (min(c_max, log(p_J / (1 - p_J))) + S_e).
    Non certifiee : +l_e (m0 + (1 - p_U) clip(log(p_C / p_J), 0, c_max) + p_U nu0 (1 - eta_a clip(a_e, 0, 1))).
    """
    cfg = cfg or GuardConfig()
    p = _probs(probs_jcu)
    e = p.shape[0]
    cert = np.asarray(certified_edges, dtype=bool).reshape(-1)
    length = _as1d(edge_lengths, e, 1.0)
    a = np.clip(_as1d(albedo_contrast, e, 0.0), 0.0, 1.0)
    s = _as1d(folded_support, e, 0.0)
    pj, pc, pu = p[:, LABEL_J], p[:, LABEL_C], p[:, LABEL_U]
    logit = np.log(np.maximum(pj, 1e-12) / np.maximum(1.0 - pj, 1e-6))
    cert_cost = -length * (np.minimum(cfg.c_max, logit) + s)
    lr = np.clip(np.log(np.maximum(pc, 1e-6) / np.maximum(pj, 1e-6)), 0.0, cfg.c_max)
    eta = min(max(cfg.eta_a, 0.0), 1.0)
    non_cost = length * (cfg.m0 + (1.0 - pu) * lr + pu * cfg.nu0 * (1.0 - eta * a))
    return np.where(cert, cert_cost, non_cost)


def _renumber(labels: np.ndarray) -> np.ndarray:
    _, first = np.unique(labels, return_index=True)
    order = np.argsort(first)
    remap = np.empty(len(first), dtype=np.int64)
    remap[order] = np.arange(len(first))
    _, inv = np.unique(labels, return_inverse=True)
    return remap[inv].astype(np.int64)


def _gaec(n: int, uv: np.ndarray, c: np.ndarray, init: np.ndarray | None = None) -> np.ndarray:
    """Contraction gloutonne additive : fusionne tant qu'une paire de clusters voisins a une somme positive."""
    lab = np.arange(n, dtype=np.int64) if init is None else np.asarray(init, dtype=np.int64).copy()
    adj: dict[int, dict[int, float]] = defaultdict(dict)
    for (u, v), w in zip(uv, c):
        a, b = int(lab[u]), int(lab[v])
        if a == b:
            continue
        adj[a][b] = adj[a].get(b, 0.0) + float(w)
        adj[b][a] = adj[a][b]
    heap = [(-w, a, b) for a in sorted(adj) for b, w in adj[a].items() if a < b and w > 0]
    heapq.heapify(heap)
    parent: dict[int, int] = {}
    alive = set(adj.keys())
    while heap:
        negw, a, b = heapq.heappop(heap)
        if a not in alive or b not in alive:
            continue
        w = adj[a].get(b)
        if w is None or w != -negw or w <= 0:
            continue
        if len(adj[a]) < len(adj[b]):
            a, b = b, a
        for nb, wn in list(adj[b].items()):
            if nb == a:
                continue
            nw = adj[a].get(nb, 0.0) + wn
            adj[a][nb] = nw
            adj[nb][a] = nw
            del adj[nb][b]
            if nw > 0:
                x, y = (a, nb) if a < nb else (nb, a)
                heapq.heappush(heap, (-nw, x, y))
        adj[a].pop(b, None)
        adj[b] = {}
        alive.discard(b)
        parent[b] = a

    def find(x: int) -> int:
        root = x
        while root in parent:
            root = parent[root]
        while x in parent and parent[x] != root:
            parent[x], x = root, parent[x]
        return root

    return np.array([find(int(x)) for x in lab], dtype=np.int64)


def _vertex_moves(n: int, uv: np.ndarray, c: np.ndarray, labels: np.ndarray, max_passes: int = 30) -> np.ndarray:
    """Recherche locale de Kernighan-Lin par deplacements de sommets (ou isolement) qui baissent le cout."""
    lab = labels.copy()
    nbrs: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for (u, v), w in zip(uv, c):
        if u == v:
            continue
        nbrs[int(u)].append((int(v), float(w)))
        nbrs[int(v)].append((int(u), float(w)))
    size = defaultdict(int)
    for x in lab:
        size[int(x)] += 1
    next_label = int(lab.max()) + 1 if n else 0
    tol = 1e-12 * (float(np.abs(c).max()) if len(c) else 1.0) + 1e-15
    for _ in range(max_passes):
        moved = False
        for v in range(n):
            own = int(lab[v])
            sums: dict[int, float] = defaultdict(float)
            for u, w in nbrs[v]:
                sums[int(lab[u])] += w
            s_own = sums.get(own, 0.0)
            best_delta, best = -tol, None
            if size[own] > 1 and s_own < best_delta:
                best_delta, best = s_own, -1
            for k in sorted(sums):
                if k == own:
                    continue
                delta = s_own - sums[k]
                if delta < best_delta:
                    best_delta, best = delta, k
            if best is None:
                continue
            if best == -1:
                best = next_label
                next_label += 1
            size[own] -= 1
            size[best] += 1
            lab[v] = best
            moved = True
        if not moved:
            break
    return lab


def _components_within(n: int, uv: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """Scinde chaque cluster en composantes connexes (cout inchange : aucune arete entre elles)."""
    same = labels[uv[:, 0]] == labels[uv[:, 1]] if len(uv) else np.zeros(0, dtype=bool)
    e = uv[same]
    g = sp.coo_matrix((np.ones(len(e)), (e[:, 0], e[:, 1])), shape=(n, n))
    _, comp = connected_components(g, directed=False)
    return comp.astype(np.int64)


def partition_cost(labels: np.ndarray, edges_uv: np.ndarray, edge_costs: np.ndarray) -> float:
    """Cout d'une partition : somme des couts des aretes coupees."""
    uv = np.asarray(edges_uv, dtype=np.int64)
    cut = labels[uv[:, 0]] != labels[uv[:, 1]]
    return float(np.asarray(edge_costs, dtype=np.float64)[cut].sum())


def _try_nifty(n: int, uv: np.ndarray, c: np.ndarray) -> np.ndarray | None:
    try:
        import nifty  # type: ignore
        import nifty.graph.opt.multicut as nmc  # type: ignore
    except Exception:
        return None
    try:
        g = nifty.graph.UndirectedGraph(n)
        g.insertEdges(uv.astype(np.uint64))
        obj = nmc.multicutObjective(g, c.astype(np.float64))
        solver = obj.kernighanLinFactory(warmStartGreedy=True).create(obj)
        return np.asarray(solver.optimize(), dtype=np.int64)
    except Exception:
        return None


def solve_multicut(n_nodes: int, edges_uv: np.ndarray, edge_costs: np.ndarray) -> tuple[np.ndarray, str]:
    """Multicut : `nifty` si disponible, sinon GAEC + Kernighan-Lin local, puis passe de stabilite obligatoire.

    Sans `nifty`, trois departs deterministes (GAEC, tout fusionne, tout separe) passent chacun par la recherche
    locale, la scission en composantes connexes et la passe de stabilite. Le moins couteux est garde.

    Retourne (etiquettes 0..K-1, nom du solveur).
    """
    n = int(n_nodes)
    if n == 0:
        return np.zeros(0, dtype=np.int64), "empty"
    uv = np.asarray(edges_uv, dtype=np.int64).reshape(-1, 2)
    c = np.nan_to_num(np.asarray(edge_costs, dtype=np.float64).reshape(-1), nan=0.0)
    lab = _try_nifty(n, uv, c)
    if lab is not None:
        starts = [lab]
        name = "nifty-kl+stabilite"
    else:
        starts = [_gaec(n, uv, c), np.zeros(n, dtype=np.int64), np.arange(n, dtype=np.int64)]
        name = "gaec+kl+stabilite"
    best, best_cost = None, np.inf
    for start in starts:
        cand = _vertex_moves(n, uv, c, start)
        cand = _components_within(n, uv, cand)
        cand = _gaec(n, uv, c, init=cand)
        cost = partition_cost(cand, uv, c)
        if cost < best_cost - 1e-12:
            best, best_cost = cand, cost
    return _renumber(best), name


def _laplacian(n: int, uv: np.ndarray, w: np.ndarray) -> sp.csr_matrix:
    a = sp.coo_matrix((np.concatenate([w, w]), (np.concatenate([uv[:, 0], uv[:, 1]]),
                                                np.concatenate([uv[:, 1], uv[:, 0]]))), shape=(n, n)).tocsr()
    deg = np.asarray(a.sum(1)).ravel()
    return (sp.diags(deg) - a).tocsr()


def localize_corridor_random_walker(
    n_nodes: int,
    edges_uv: np.ndarray,
    labels_stage1: np.ndarray,
    certified_edges: np.ndarray,
    edge_costs_albedo: np.ndarray,
    node_coords_mm: np.ndarray,
    cfg: GuardConfig | None = None,
) -> np.ndarray:
    """Etape 2 de la garde : relocalise les frontieres non certifiees dans un corridor par marcheur aleatoire.

    Chaque region garde des graines (ses sites hors corridor, ou son site le plus interieur), donc le nombre
    de regions est exactement celui de l'etape 1 (Theoreme 4).
    """
    cfg = cfg or GuardConfig()
    n = int(n_nodes)
    lab1 = np.asarray(labels_stage1, dtype=np.int64).reshape(-1)
    uv = np.asarray(edges_uv, dtype=np.int64).reshape(-1, 2)
    cert = np.asarray(certified_edges, dtype=bool).reshape(-1)
    cut = lab1[uv[:, 0]] != lab1[uv[:, 1]]
    unc = cut & ~cert
    if n == 0 or not unc.any():
        return lab1.copy()
    coords = np.asarray(node_coords_mm, dtype=np.float64).reshape(n, -1)
    ends = np.unique(uv[unc].ravel())
    dist, _ = cKDTree(coords[ends]).query(coords)
    in_w = dist <= cfg.corridor_radius_mm

    labs = np.unique(lab1)
    seed = ~in_w
    for k in labs:
        nodes = np.nonzero(lab1 == k)[0]
        if not seed[nodes].any():
            seed[nodes[np.argmax(dist[nodes])]] = True
    unknown = np.nonzero(~seed)[0]
    seeds = np.nonzero(seed)[0]
    if unknown.size == 0:
        return lab1.copy()

    w = np.where(cert, 1e-6, np.maximum(np.asarray(edge_costs_albedo, dtype=np.float64), cfg.m0 * 1e-3))
    lap = _laplacian(n, uv, w)
    l_uu = lap[unknown][:, unknown] + sp.identity(unknown.size, format="csr") * 1e-12
    l_us = lap[unknown][:, seeds]
    k_idx = np.searchsorted(labs, lab1[seeds])
    onehot = sp.csr_matrix((np.ones(seeds.size), (np.arange(seeds.size), k_idx)), shape=(seeds.size, labs.size))
    rhs = -(l_us @ onehot)
    x = spsolve(l_uu.tocsc(), rhs.toarray() if sp.issparse(rhs) else rhs)
    x = np.asarray(x, dtype=np.float64).reshape(unknown.size, labs.size)
    lab2 = lab1.copy()
    best = labs[np.argmax(x, axis=1)]
    sure = x.max(axis=1) > 1e-9
    lab2[unknown[sure]] = best[sure]
    return lab2


def _node_pu(n: int, uv: np.ndarray, probs: np.ndarray) -> np.ndarray:
    acc = np.zeros(n)
    cnt = np.zeros(n)
    pu = probs[:, LABEL_U]
    for col in (0, 1):
        np.add.at(acc, uv[:, col], pu)
        np.add.at(cnt, uv[:, col], 1.0)
    return np.where(cnt > 0, acc / np.maximum(cnt, 1.0), 0.0)


def _boundaries(labels: np.ndarray, uv: np.ndarray, cert: np.ndarray) -> dict[tuple[int, int], list[int]]:
    la, lb = labels[uv[:, 0]], labels[uv[:, 1]]
    out: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])
    for a, b, c in zip(la[la != lb], lb[la != lb], cert[la != lb]):
        key = (int(min(a, b)), int(max(a, b)))
        out[key][0] += 1
        out[key][1] += int(c)
    return out


def nonlocal_merge_regions(
    labels: np.ndarray,
    descriptors: np.ndarray,
    edges_uv: np.ndarray,
    certified_edges: np.ndarray,
    probs_jcu: np.ndarray,
    node_coords_mm: np.ndarray,
    cfg: GuardConfig | None = None,
) -> np.ndarray:
    """Fusion non locale par test predictif deux prototypes contre un, avec veto des frontieres certifiees.

    Pour deux groupes A et B, g_AB est l'exces moyen de code (bits, loi de Student, borne a [0, h_max]) des
    blocs de B codes avec le prototype de A plutot qu'avec le leur. A et B fusionnent si g_AB et g_BA sont
    <= merge_delta, sauf veto (frontiere commune certifiee a plus de `veto_certified_frac`, herite par les
    fusions). Les ilots indecis rejoignent ensuite le voisin de plus grande frontiere commune, sans veto.
    """
    cfg = cfg or GuardConfig()
    lab = _renumber(np.asarray(labels, dtype=np.int64).reshape(-1))
    n = lab.size
    if n == 0:
        return lab
    uv = np.asarray(edges_uv, dtype=np.int64).reshape(-1, 2)
    cert = np.asarray(certified_edges, dtype=bool).reshape(-1)
    p = _probs(probs_jcu)
    z = np.asarray(descriptors, dtype=np.float64).reshape(n, -1)
    coords = np.asarray(node_coords_mm, dtype=np.float64).reshape(n, -1)
    n_reg = int(lab.max()) + 1

    bnd = _boundaries(lab, uv, cert)
    cannot: list[set[int]] = [set() for _ in range(n_reg)]
    for (a, b), (tot, nc) in bnd.items():
        if tot > 0 and nc / tot > cfg.veto_certified_frac:
            cannot[a].add(b)
            cannot[b].add(a)

    cells = np.floor(coords / max(cfg.block_size_mm, 1e-9)).astype(np.int64)
    _, cell_id = np.unique(cells, axis=0, return_inverse=True)
    cell_id = cell_id.reshape(-1)
    key = lab * (int(cell_id.max()) + 1) + cell_id
    ukey, blk = np.unique(key, return_inverse=True)
    n_blk = ukey.size
    blk_reg = (ukey // (int(cell_id.max()) + 1)).astype(np.int64)
    blk_z = np.zeros((n_blk, z.shape[1]))
    np.add.at(blk_z, blk, z)
    blk_z /= np.bincount(blk, minlength=n_blk)[:, None]

    group = np.arange(n_reg)

    def protos() -> np.ndarray:
        g_of_blk = group[blk_reg]
        mu = np.zeros((n_reg, z.shape[1]))
        np.add.at(mu, g_of_blk, blk_z)
        cnt = np.bincount(g_of_blk, minlength=n_reg)
        return mu / np.maximum(cnt, 1)[:, None]

    mu0 = protos()
    dev = np.linalg.norm(blk_z - mu0[blk_reg], axis=1)
    sigma = max(float(np.median(dev)) if dev.size else 0.0, 0.05)
    nu = cfg.student_df

    def code(dist2: np.ndarray) -> np.ndarray:
        return np.clip(0.5 * (nu + 1.0) * np.log2(1.0 + dist2 / (nu * sigma * sigma)), 0.0, cfg.h_max_bits)

    while True:
        roots = np.unique(group)
        if roots.size < 2:
            break
        mu = protos()
        g_of_blk = group[blk_reg]
        d2 = ((blk_z[:, None, :] - mu[None, roots, :]) ** 2).sum(-1)
        hmat = code(d2)
        pos = np.searchsorted(roots, g_of_blk)
        own = hmat[np.arange(n_blk), pos]
        excess = hmat - own[:, None]
        ind = np.zeros((roots.size, n_blk))
        ind[pos, np.arange(n_blk)] = 1.0
        cnt = ind.sum(1)
        gmat = (ind @ excess) / np.maximum(cnt, 1.0)[:, None]
        best, best_score = None, np.inf
        for i in range(roots.size):
            for j in range(i + 1, roots.size):
                a, b = int(roots[i]), int(roots[j])
                if b in cannot[a]:
                    continue
                score = max(gmat[j, i], gmat[i, j])
                if score <= cfg.merge_delta and score < best_score - 1e-12:
                    best, best_score = (a, b), score
        if best is None:
            break
        _merge(group, cannot, *best)

    node_pu = _node_pu(n, uv, p)
    changed = True
    while changed:
        changed = False
        glab = group[lab]
        roots = np.unique(glab)
        if roots.size < 2:
            break
        blocks_per = {int(r): int(np.unique(cell_id[glab == r]).size) for r in roots}
        pu_per = {int(r): float(node_pu[glab == r].mean()) for r in roots}
        gb = _boundaries(glab, uv, cert)
        for r in sorted(roots, key=lambda x: (blocks_per[int(x)], int(x))):
            r = int(r)
            if blocks_per[r] >= cfg.min_region_blocks and pu_per[r] <= cfg.undecided_pu_thresh:
                continue
            cands = []
            for (a, b), (tot, _) in gb.items():
                if r in (a, b):
                    other = b if a == r else a
                    if other not in cannot[r]:
                        cands.append((tot, other))
            if not cands:
                continue
            _, other = max(cands, key=lambda t: (t[0], -t[1]))
            _merge(group, cannot, other, r)
            changed = True
            break

    # Absorption optionnelle des micro-ilots de bruit isolés (<= min_speck_nodes noeuds)
    if cfg.min_speck_nodes > 0:
        changed_sp = True
        while changed_sp:
            changed_sp = False
            glab = group[lab]
            roots, counts = np.unique(glab, return_counts=True)
            if roots.size < 2:
                break
            gb = _boundaries(glab, uv, cert)
            for r, cnt in sorted(zip(roots.tolist(), counts.tolist()), key=lambda rc: (rc[1], rc[0])):
                if cnt > cfg.min_speck_nodes:
                    continue
                cands = []
                for (a, b), (tot, _) in gb.items():
                    if r in (a, b):
                        other = b if a == r else a
                        cands.append((tot, other))
                if not cands:
                    continue
                _, other = max(cands, key=lambda t: (t[0], -t[1]))
                _merge(group, cannot, other, r)
                changed_sp = True
                break
    return _renumber(group[lab])


def _merge(group: np.ndarray, cannot: list[set[int]], a: int, b: int) -> None:
    """Fusionne le groupe b dans le groupe a et herite des vetos."""
    group[group == b] = a
    cannot[a] |= cannot[b]
    for o in cannot[b]:
        cannot[o].discard(b)
        cannot[o].add(a)
    cannot[a].discard(a)
    cannot[b] = set()


def segment_with_albedo_guard(
    probs_jcu: np.ndarray,
    edges_uv: np.ndarray,
    edge_lengths: np.ndarray | float,
    node_coords_mm: np.ndarray,
    descriptors: np.ndarray,
    delta_e: np.ndarray | float | None = None,
    albedo_contrast: np.ndarray | float | None = None,
    sigma_e: np.ndarray | float | None = None,
    eps_tot: np.ndarray | float = 0.005,
    long_pairs: np.ndarray | None = None,
    pair_paths: Sequence[Sequence[int]] | None = None,
    l_hat: float = 0.0,
    n_nodes: int | None = None,
    grid_shape: tuple[int, int] | None = None,
    cfg: GuardConfig | None = None,
) -> SegmentationResult:
    """Chaine complete : certification, soutien replie, couts c_e(0) et c_e(a), Multicut sur c_e(0) (fixe K_1),
    corridor avec c_e(a), fusion non locale. Tous les sites recoivent une etiquette (Q16).
    """
    cfg = cfg or GuardConfig()
    uv = np.asarray(edges_uv, dtype=np.int64).reshape(-1, 2)
    coords = np.asarray(node_coords_mm, dtype=np.float64)
    n = int(n_nodes) if n_nodes is not None else int(coords.reshape(-1, coords.shape[-1]).shape[0])
    p = _probs(probs_jcu)
    a = np.clip(_as1d(albedo_contrast, len(uv), 0.0), 0.0, 1.0)

    cert = certify_edges(p, delta_e, a, sigma_e, eps_tot, cfg)
    support = compute_folded_long_range_support(descriptors, uv, cert, p, long_pairs, pair_paths, l_hat, cfg)
    c0 = compute_edge_costs(p, cert, edge_lengths, None, support, cfg)
    ca = compute_edge_costs(p, cert, edge_lengths, a, support, cfg)

    lab1, solver = solve_multicut(n, uv, c0)
    lab2 = localize_corridor_random_walker(n, uv, lab1, cert, ca, coords.reshape(n, -1), cfg)
    lab3 = nonlocal_merge_regions(lab2, np.asarray(descriptors).reshape(n, -1), uv, cert, p,
                                  coords.reshape(n, -1), cfg)
    pu = _node_pu(n, uv, p)

    def shape(x: np.ndarray) -> np.ndarray:
        return x.reshape(grid_shape) if grid_shape is not None else x

    k1 = int(np.unique(lab1).size)
    return SegmentationResult(
        labels_stage1=shape(lab1),
        labels_stage2=shape(lab2),
        labels_final=shape(lab3),
        certified_edges=cert,
        edge_costs_zero_albedo=c0,
        edge_costs_with_albedo=ca,
        confidence_pu=shape(pu),
        k_stage1=k1,
        k_final=int(np.unique(lab3).size),
        solver_used=solver,
        diagnostics={
            "k_stage2": int(np.unique(lab2).size),
            "n_certified": int(cert.sum()),
            "cost_stage1": partition_cost(lab1, uv, c0),
            "support_total": float(support.sum()),
        },
    )
