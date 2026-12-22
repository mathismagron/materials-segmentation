"""Second étage : décide la fusion de régions sur-découpées à partir de preuves cumulées sur chaque région.

Le premier réseau note des paires de cellules. Une différence faible mais répétée sur des milliers de cellules lui
échappe. Ici, chaque région est résumée par ses moyennes et leurs erreurs types, et un petit transformeur corrige la
log-cote moyenne entre régions. Sans correction, on retrouve la décision du premier étage.
"""

import argparse
import random
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from torch import nn

from .descripteurs import N_CANAUX, N_TEXTURE, TRANCHES
from .modele import CELLULES_MIN
from .partition import _affinite, _appartenance, affinites, partitionner

SURDECOUPE = -2.0
REGIONS_MAX = 60
B = len(TRANCHES)
DEBUT = 2 + 2 * B + N_TEXTURE
PROFILS = ((DEBUT, DEBUT + 2 * B), (DEBUT + B, DEBUT + 2 * B), (DEBUT + 3 * B, DEBUT + 4 * B))  # valeurs, couverture
SIMPLES = [0, 1, *range(2 + 2 * B, DEBUT), *range(DEBUT + 5 * B, N_CANAUX + 3)]
N_STATS = 3 * 3 * B + 2 * len(SIMPLES) + 1


def resumer(x, regions, k):
    """Moyenne, erreur type et couverture de chaque canal par région : [k, N_STATS]. `x` : canaux [C, Nc]."""
    u = torch.zeros(k, x.shape[1])
    u[regions, torch.arange(x.shape[1])] = 1
    taille = u.sum(1, keepdim=True)
    sorties = []
    for v, c in PROFILS:
        val, w = x[v:v + B], torch.expm1(x[c:c + B]).clamp(0, 20)
        w = w * (w > 0.05)
        n = u @ w.T
        m = (u @ (w * val).T) / n.clamp_min(1e-3)
        var = (u @ (w * val**2).T) / n.clamp_min(1e-3) - m**2
        vues = u @ (w > 0.05).float().T
        # Les cellules voisines se répètent : on compte une mesure indépendante pour 25 cellules
        se = (var.clamp_min(1e-4) / (vues / 25).clamp_min(1)).sqrt()
        vide = vues < 3
        sorties += [m.masked_fill(vide, 0), se.masked_fill(vide, 3.0).log(), torch.log1p(vues)]
    val = x[SIMPLES]
    m = (u @ val.T) / taille
    var = (u @ (val**2).T) / taille - m**2
    se = (var.clamp_min(1e-4) / (taille / 25).clamp_min(1)).sqrt()
    return torch.cat(sorties + [m, se.log(), taille.log()], 1)


def paires(stats):
    """Écarts entre régions en nombre d'erreurs types, par tranche d'angle et par canal : [k, k, 3 B + len(SIMPLES)]."""
    morceaux = []
    for j in range(3):
        m, ls, n = (stats[:, (3 * j + i) * B:(3 * j + i + 1) * B] for i in range(3))
        d = (m[:, None] - m[None]) / (torch.exp(2 * ls)[:, None] + torch.exp(2 * ls)[None] + 0.03**2).sqrt()
        morceaux.append(d.abs().clamp(max=30).log1p() * ((n[:, None] > 1.3) & (n[None] > 1.3)))
    a, s = 9 * B, len(SIMPLES)
    m, ls = stats[:, a:a + s], stats[:, a + s:a + 2 * s]
    d = (m[:, None] - m[None]) / (torch.exp(2 * ls)[:, None] + torch.exp(2 * ls)[None] + 0.03**2).sqrt()
    return torch.cat(morceaux + [d.abs().clamp(max=30).log1p()], -1)


def surdecouper(zs, x, masque, prepare=None):
    """Régions par cellule, leurs résumés et la log-cote moyenne du premier étage entre régions."""
    ia, S = prepare or affinites(zs)
    regions, _ = partitionner(zs, masque, SURDECOUPE, (ia, S))
    tailles = np.bincount(regions)
    if len(tailles) > REGIONS_MAX:  # les plus petites rejoignent la région la plus ressemblante, plus loin
        garde = np.sort(np.argsort(-tailles)[:REGIONS_MAX])
        vers = np.full(len(tailles), -1)
        vers[garde] = np.arange(REGIONS_MAX)
        orphelins = np.flatnonzero(vers[regions] < 0)
        regions = vers[regions]
        connus = np.flatnonzero(regions >= 0)
        pas = connus[:: max(1, len(connus) // 3000)]
        M = _affinite(zs, torch.as_tensor(orphelins), torch.as_tensor(pas)) @ _moyenne(regions[pas])
        regions[orphelins] = M.argmax(1).numpy()
    k = int(regions.max()) + 1
    r = torch.as_tensor(regions)
    # Au plus 150 cellules par région pour la log-cote moyenne entre régions
    alea = np.random.default_rng(0)
    choix = np.concatenate([alea.permutation(np.flatnonzero(regions == i))[:150] for i in range(k)])
    u = _moyenne(regions[choix], k)
    c = torch.as_tensor(choix)
    L = u.T @ _affinite(zs, c, c) @ u
    return regions, resumer(x, r, k), (L + L.T) / 2


def _moyenne(e, k=None):
    u = _appartenance(np.append(e, (k or int(e.max()) + 1) - 1), torch.device("cpu"))[:-1]
    return u / u.sum(0).clamp_min(1)


class Arbitre(nn.Module):
    """Corrige la log-cote moyenne entre régions. La correction part de zéro."""

    def __init__(self, d=96, couches=3, tetes=4):
        super().__init__()
        self.config = dict(d=d, couches=couches, tetes=tetes)
        n = 3 * B + len(SIMPLES) + 1
        self.register_buffer("moyenne", torch.zeros(N_STATS))
        self.register_buffer("ecart", torch.ones(N_STATS))
        self.entree = nn.Sequential(nn.Linear(N_STATS, 2 * d), nn.GELU(), nn.Dropout(0.1), nn.Linear(2 * d, d))
        self.paire = nn.Sequential(nn.Linear(n, 2 * d), nn.GELU(), nn.Dropout(0.1), nn.Linear(2 * d, d))
        self.biais = nn.ModuleList(nn.Linear(d, tetes) for _ in range(couches))
        self.qkv = nn.ModuleList(nn.Linear(d, 3 * d) for _ in range(couches))
        self.mlp = nn.ModuleList(nn.Sequential(nn.LayerNorm(d), nn.Linear(d, 3 * d), nn.GELU(), nn.Linear(3 * d, d))
                                 for _ in range(couches))
        self.normes = nn.ModuleList(nn.LayerNorm(d) for _ in range(couches))
        self.tetes = tetes
        self.sortie = nn.Sequential(nn.LayerNorm(3 * d), nn.Linear(3 * d, 2 * d), nn.GELU(), nn.Linear(2 * d, 1))
        nn.init.zeros_(self.sortie[-1].weight)
        nn.init.zeros_(self.sortie[-1].bias)

    def forward(self, stats, L, garde):
        """`stats` [N, k, N_STATS], `L` [N, k, k], `garde` [N, k]. Rend les log-cotes corrigées [N, k, k]."""
        N, k, _ = stats.shape
        h = self.entree(((stats - self.moyenne) / self.ecart).clamp(-6, 6))
        e = self.paire(torch.cat([torch.stack([paires(s) for s in stats]), L[..., None] / 4], -1))
        cache = ~garde[:, None, None, :]
        for n, q, b, m in zip(self.normes, self.qkv, self.biais, self.mlp):
            a, c, v = q(n(h)).view(N, k, 3, self.tetes, -1).permute(2, 0, 3, 1, 4)
            att = (a @ c.transpose(-1, -2)) / a.shape[-1] ** 0.5 + b(e).permute(0, 3, 1, 2)
            h = h + (att.masked_fill(cache, -1e4).softmax(-1) @ v).transpose(1, 2).reshape(N, k, -1)
            h = h + m(h)
        d = self.sortie(torch.cat([(h[:, :, None] - h[:, None]).abs(), h[:, :, None] + h[:, None], e], -1))[..., 0]
        return L + (d + d.transpose(1, 2)) / 2


def fusionner(L, tailles, decalage=0.0):
    """Partition des régions qui maximise la somme des log-cotes entre cellules : fusions puis déplacements."""
    w = np.asarray(tailles, np.float64)
    S = (np.asarray(L, np.float64) + decalage) * w[:, None] * w[None]
    np.fill_diagonal(S, 0)
    e = np.arange(len(w))
    for _ in range(10):
        avant = e.copy()
        u = np.eye(e.max() + 1)[e]
        entre = u.T @ S @ u
        np.fill_diagonal(entre, -np.inf)
        while len(entre) > 1:
            i, j = np.unravel_index(entre.argmax(), entre.shape)
            if entre[i, j] <= 0:
                break
            entre[i] += entre[j]
            entre[:, i] += entre[:, j]
            entre[i, i] = -np.inf
            entre = np.delete(np.delete(entre, j, 0), j, 1)
            e = np.where(e == j, i, e)
            e = e - (e > j)
        M = np.stack([S[:, e == k].sum(1) for k in range(len(w))], 1)  # une colonne par groupe, vides comprises
        for i in range(len(e)):
            m = int(M[i].argmax())
            if M[i, m] <= max(M[i, e[i]], 0) + 1e-6:
                if M[i, e[i]] >= 0:
                    continue
                m = int(np.setdiff1d(np.arange(len(w)), e)[0])  # seule dans un groupe neuf
            M[:, e[i]] -= S[:, i]
            M[:, m] += S[:, i]
            e[i] = m
        e = np.unique(e, return_inverse=True)[1]
        if (e == avant).all():
            break
    # Un groupe trop petit pour être compté rejoint le plus proche
    t = np.bincount(e, tailles)
    if (t < CELLULES_MIN).any() and (t >= CELLULES_MIN).any():
        u = np.eye(e.max() + 1)[e]
        M = (S @ u) / (w[:, None] * (w @ u))
        M[:, t < CELLULES_MIN] = -np.inf
        e = np.where(t[e] < CELLULES_MIN, M.argmax(1), e)
    return np.unique(e, return_inverse=True)[1]


# ------------------------------------------------------------------------------------------------ apprentissage

def generer(poids, dossier, depart, n, fils=3, taille=144):
    """Écrit `n` scènes simulées sur-découpées. Se lance en plusieurs processus avec des `depart` différents."""
    from .entrainement import charger_reseau
    from .modele import rasteriser
    from .partition import plongements
    from .simulateur import creer_decor, habiller

    torch.set_num_threads(fils)
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    reseau, t = charger_reseau(poids), time.time()
    for i in range(depart, depart + n):
        chemin = dossier / f"{i}.pt"
        if chemin.exists():
            continue
        lot, _, e = habiller(creer_decor(i, "cpu", taille), i, (8, 8, 1)[i % 3])
        e = torch.where(torch.bincount(e)[e] < CELLULES_MIN, -1, e).numpy()
        r = rasteriser(lot)
        zs = plongements(reseau[0], r, 2, debut=i % 8)
        pret = affinites(zs)
        base, _ = partitionner(zs, r.masque, 1.5, pret)
        regions, stats, L = surdecouper(zs, r.x[:, r.masque > 0], r.masque, pret)
        g = e >= 0
        vrai = np.unique(e[g], return_inverse=True)[1]
        T = np.zeros((regions.max() + 1, vrai.max() + 1), np.int64)
        np.add.at(T, (regions[g], vrai), 1)
        T0 = np.zeros((base.max() + 1, vrai.max() + 1), np.int64)
        np.add.at(T0, (base[g], vrai), 1)
        torch.save({"stats": stats.half(), "L": L.half(), "T": T, "T0": T0, "tailles": np.bincount(regions),
                    "vues": (8, 8, 1)[i % 3]}, chemin)
        if (i - depart) % 20 == 19:
            print(depart, i - depart + 1, round((time.time() - t) / (i - depart + 1), 1), "s par scène", flush=True)


def ari_table(T):
    """ARI à partir d'une table de contingence, comme `donnees.evaluation.ari`."""
    c = lambda x: (x * (x - 1) / 2).sum()
    somme, a, b = c(T.astype(float)), c(T.sum(1).astype(float)), c(T.sum(0).astype(float))
    n = float(T.sum())
    attendu, maximum = a * b / max(n * (n - 1) / 2, 1), (a + b) / 2
    return 1.0 if maximum == attendu else float((somme - attendu) / (maximum - attendu))


def noter(scenes, logs, decalage):
    """ARI moyen des scènes à plusieurs matériaux, taux de K exact et taux d'homogènes entiers."""
    a, k, h = [], [], []
    for d, L in zip(scenes, logs):
        e = fusionner(L, d["tailles"], decalage)
        u = np.zeros((e.max() + 1, len(e)), np.int64)
        u[e, np.arange(len(e))] = 1
        kt = d["T"].shape[1]
        k.append(e.max() + 1 == kt)
        a.append(ari_table(u @ d["T"])) if kt > 1 else h.append(e.max() == 0)
    return {"ari": round(float(np.mean(a)), 4), "k_exact": round(float(np.mean(k)), 3), "homogenes": round(float(np.mean(h)), 3)}


def _lot(scenes):
    k = max(len(d["L"]) for d in scenes)
    s, L = torch.zeros(len(scenes), k, N_STATS), torch.zeros(len(scenes), k, k)
    y, w, garde = torch.zeros(len(scenes), k, k), torch.zeros(len(scenes), k, k), torch.zeros(len(scenes), k, dtype=torch.bool)
    for i, d in enumerate(scenes):
        n = len(d["L"])
        s[i, :n], L[i, :n, :n], garde[i, :n] = d["stats"].float(), d["L"].float(), True
        T = torch.as_tensor(d["T"]).float()
        q = T / T.sum(1, keepdim=True).clamp_min(1)
        t = T.sum(1).sqrt()
        y[i, :n, :n] = q @ q.T
        w[i, :n, :n] = t[:, None] * t[None] / (t.sum() ** 2) * (1 - torch.eye(n))
    return s, L, garde, y, w


def apprendre(dossier, sortie, epoques=60, lr=1e-3, graine=0):
    torch.set_num_threads(4)
    fichiers = sorted(Path(dossier).glob("*.pt"))
    lus = [torch.load(f, weights_only=False) for f in fichiers]
    test = [d for i, d in enumerate(lus) if i % 5 == 0]
    val = [d for i, d in enumerate(lus) if i % 10 == 1]
    train = [d for i, d in enumerate(lus) if i % 5 and i % 10 != 1 and len(d["L"]) > 1]
    print(f"{len(train)} scènes d'apprentissage, {len(val)} de validation, {len(test)} de test", flush=True)
    base = lambda x: {"ari": round(float(np.mean([ari_table(d["T0"]) for d in x if d["T"].shape[1] > 1])), 4),
                      "k_exact": round(float(np.mean([len(d["T0"]) == d["T"].shape[1] for d in x])), 3),
                      "homogenes": round(float(np.mean([len(d["T0"]) == 1 for d in x if d["T"].shape[1] == 1])), 3)}
    torch.manual_seed(graine)
    alea, m = random.Random(graine), Arbitre()
    x = torch.cat([d["stats"].float() for d in train])
    m.moyenne.copy_(x.mean(0))
    m.ecart.copy_(x.std(0).clamp_min(0.05))
    opt = torch.optim.AdamW(m.parameters(), lr=lr, weight_decay=0.05)
    total = epoques * (len(train) // 16)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, lr, total, pct_start=0.1)
    sans = [d["L"].float() for d in val]
    grille = (-1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0)
    print("étage 1, validation", base(val), "| fusion sans correction", {g: noter(val, sans, g)["ari"] for g in grille}, flush=True)
    meilleur = (-1, None, 0)
    for ep in range(epoques):
        alea.shuffle(train)
        m.train()
        pertes = []
        for i in range(0, len(train) - 15, 16):
            st, L, garde, y, w = _lot(train[i:i + 16])
            st = st + 0.03 * torch.randn_like(st)
            o = m(st, L, garde)
            p = (F.binary_cross_entropy_with_logits(o, y, reduction="none") * w).sum() / len(st)
            opt.zero_grad()
            p.backward()
            nn.utils.clip_grad_norm_(m.parameters(), 1.0)
            opt.step()
            plan.step()
            pertes.append(float(p))
        if ep % 5 == 4 or ep == epoques - 1:
            logs = corriger(m, val)
            notes = {g: noter(val, logs, g) for g in grille}
            g = max(notes, key=lambda g: notes[g]["ari"] + 0.5 * notes[g]["k_exact"])
            v = notes[g]["ari"] + 0.5 * notes[g]["k_exact"]
            if v > meilleur[0]:
                meilleur = (v, {k: t.clone() for k, t in m.state_dict().items()}, g)
            print(ep + 1, "perte", round(float(np.mean(pertes)), 4), "décalage", g, notes[g], flush=True)
    m.load_state_dict(meilleur[1])
    g0 = max(grille, key=lambda g: noter(val, sans, g)["ari"] + 0.5 * noter(val, sans, g)["k_exact"])
    print("TEST étage 1        ", base(test))
    print("TEST sans correction", g0, noter(test, [d["L"].float() for d in test], g0))
    print("TEST avec arbitre   ", meilleur[2], noter(test, corriger(m, test), meilleur[2]))
    for v in (8, 1):
        t = [d for d in test if d["vues"] == v]
        print(f"  {v} vue(s) : étage 1", base(t), "arbitre", noter(t, corriger(m, t), meilleur[2]))
    torch.save({"config": m.config, "poids": m.state_dict(), "decalage": meilleur[2]}, sortie)


@torch.no_grad()
def corriger(m, scenes):
    m.eval()
    return [m(d["stats"].float()[None], d["L"].float()[None], torch.ones(1, len(d["L"]), dtype=torch.bool))[0] for d in scenes]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sous = p.add_subparsers(dest="action", required=True)
    g = sous.add_parser("generer")
    g.add_argument("poids")
    g.add_argument("dossier")
    g.add_argument("depart", type=int)
    g.add_argument("n", type=int)
    g.add_argument("--fils", type=int, default=3)
    e = sous.add_parser("apprendre")
    e.add_argument("dossier")
    e.add_argument("sortie")
    e.add_argument("--epoques", type=int, default=60)
    a = p.parse_args()
    if a.action == "generer":
        generer(a.poids, a.dossier, a.depart, a.n, a.fils)
    else:
        apprendre(a.dossier, a.sortie, a.epoques)
