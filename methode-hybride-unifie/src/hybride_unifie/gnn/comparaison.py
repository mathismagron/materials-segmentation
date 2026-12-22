"""Réentraînement de la seule tête qui compare deux groupes (`nonlocal_head`), sur des groupes imparfaits (E019).

L'entraînement d'origine ne montre que des groupes purs. En pratique, un groupe contient des régions d'une autre matière et
n'est parfois vu près du reflet que sur une petite part de sa surface. On fabrique ces défauts sur le simulateur, puis on
réapprend la tête en gelant l'encodeur et le reste du réseau. Aucune scène du banc n'est lue ici.

`python -m hybride_unifie.gnn.comparaison generer --sortie D --graine G --graphes N`, puis `entrainer --donnees D --sortie S`.
"""

import argparse
import json
import math
from pathlib import Path
import time

import numpy as np
import torch
import torch.nn.functional as F

from hybride_unifie.gnn.modele import RegionPhysGNN, calculer_features_paires, donnees_vers_entrees_torch
from hybride_unifie.gnn.simulateur import generer_graphe_entrainement
from hybride_unifie.gnn.solveur import _construire_sommes_clusters, _sommes_vers_donnees_regions
from hybride_unifie.gnn.types import DonneesRegions

DERIVE_CONTINUE = 1  # scénario exclu, ses deux extrémités n'ont pas à être fusionnées sans contexte spatial


def _donnees(raw: dict) -> DonneesRegions:
    a = {k: (v.cpu().numpy() if isinstance(v, torch.Tensor) else v) for k, v in raw.items()}
    n, b = a["poids_ang"].shape[0], a["poids_ang"].shape[2]
    centres = np.asarray(a["tranches_centres_deg"], dtype=float)
    return DonneesRegions(
        n_regions=n, n_tranches=b, tranches_centres_deg=centres, tranches_bornes_deg=np.stack([centres, centres], 1),
        poids_px=a["poids_px"], centres_3d=a["centres_3d"], normales_moy=a["normales_moy"],
        courbure_locale=a["courbure_locale"], aretes=np.zeros((0, 2), np.int32), longueurs_aretes=np.zeros(0),
        exces_rvb=a["exces_rvb"], exces_brut_rvb=a["exces_brut_rvb"], poids_ang=a["poids_ang"], compte_ang=a["compte_ang"],
        compte_sature=a["compte_sature"], taux_sature=a["taux_sature"], chi_spec=a["chi_spec"], poids_chi=a["poids_chi"],
        albedo_rvb=np.full((n, 3), np.nan), albedo_lab=np.full((n, 3), np.nan), gains_led=np.ones(1),
        sigma_diffus=float(a["sigma_diffus"]), micro_relief=a["micro_relief"],
        meta={"seuil_sature_brut": float(a["seuil_sature_brut"])},
    )


def composer_groupes(d: DonneesRegions, matiere: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Découpe, contamine et prive d'angles. Modifie `d`. Renvoie étiquettes `[R]` (-1 = ignorée), matière et impureté par groupe."""
    libres = np.ones(d.n_regions, dtype=bool)
    seuls = rng.permutation(d.n_regions)[:2]
    libres[seuls] = False
    groupes, mats, impur = [], [], []
    for m in np.unique(matiere):
        q = np.flatnonzero(libres & (matiere == m))
        if len(q) < 4:
            continue
        n = int(rng.integers(1, 4))
        coupes = np.sort(rng.uniform(0.1, 0.9, n - 1))
        pos = d.centres_3d[q] @ rng.normal(size=3)
        for part in np.split(q[np.argsort(pos)], (coupes * len(q)).astype(int)):
            if len(part) >= 4:
                groupes.append(part)
                mats.append(m)
    etiquettes = np.full(d.n_regions, -1, dtype=np.int64)
    for g, part in enumerate(groupes):
        etiquettes[part] = g
    etroit = np.asarray(d.tranches_centres_deg) < 15.0
    for g, part in enumerate(groupes):
        principales = part[etiquettes[part] == g]
        impur.append(0.0)
        if len(principales) < 4:
            continue
        # Couverture : des régions voisines en orientation perdent leurs tranches proches du reflet.
        if rng.random() < 0.65:
            garde = rng.uniform(0.0, 0.15) if rng.random() < 0.5 else rng.uniform(0.15, 1.0)
            tri = np.argsort(d.normales_moy[principales] @ rng.normal(size=3) + 0.05 * rng.normal(size=len(principales)))
            prive = principales[tri[int(round(garde * len(principales))):]]
            n_b = int(rng.integers(1, int(etroit.sum()) + 1))
            for stat in (d.poids_ang, d.compte_ang, d.compte_sature, d.taux_sature):
                stat[prive[:, None], :, np.arange(n_b)] = 0
            if n_b == int(etroit.sum()):
                d.poids_chi[prive] = 0
        # Mélange : des régions d'une autre matière sont prises à leurs groupes, avec tous leurs angles.
        if rng.random() < 0.55:
            autres = np.flatnonzero((etiquettes >= 0) & (matiere != mats[g]))
            if len(autres):
                m2 = matiere[rng.choice(autres)]
                autres = autres[matiere[autres] == m2]
                part_im = math.exp(rng.uniform(math.log(0.01), math.log(0.35)))
                n_im = max(1, int(round(part_im / (1 - part_im) * len(principales))))
                centre = d.centres_3d[rng.choice(principales)]
                pris = autres[np.argsort(np.linalg.norm(d.centres_3d[autres] - centre, axis=1))[: min(n_im, len(autres) // 3)]]
                etiquettes[pris] = g
    for i, r in enumerate(seuls):
        etiquettes[r] = len(groupes) + i
        mats.append(matiere[r])
    # La matière d'un groupe est sa matière principale en surface, une fois les échanges faits.
    K = len(groupes) + len(seuls)
    ok = etiquettes >= 0
    aire = np.zeros((K, int(matiere.max()) + 1))
    np.add.at(aire, (etiquettes[ok], matiere[ok]), d.poids_px[ok])
    total = np.maximum(aire.sum(1), 1e-9)
    return etiquettes, aire.argmax(1), np.where(aire.sum(1) > 0, 1 - aire.max(1) / total, 1.0)


def qualite_groupes(d: DonneesRegions, etiquettes: np.ndarray, K: int) -> np.ndarray:
    """Par groupe et par tranche : part de la surface vue, puis dispersion du reflet entre régions `[K, 2 B]`."""
    w = np.nan_to_num(d.poids_ang)
    s = w.sum(1)
    x = (np.nan_to_num(d.exces_brut_rvb).mean(-1) * w).sum(1) / np.maximum(s, 1e-12)
    y = np.sign(x) * np.log1p(np.abs(x) / 0.03)
    vue = (s > 0) | (d.compte_sature.sum(1) > 0)
    p = d.poids_px[:, None] * (s > 0)
    S = [np.zeros((K, d.n_tranches)) for _ in range(4)]
    for tab, val in zip(S, (d.poids_px[:, None] * vue, p, p * y, p * y * y)):
        np.add.at(tab, etiquettes, val)
    aire = np.bincount(etiquettes, d.poids_px, K)[:, None]
    m = S[2] / np.maximum(S[1], 1e-9)
    ecart = np.sqrt(np.maximum(S[3] / np.maximum(S[1], 1e-9) - m * m, 0.0))
    return np.concatenate([S[0] / np.maximum(aire, 1e-9), ecart], 1).astype(np.float32)


def paires(modele: RegionPhysGNN, d: DonneesRegions, etiquettes: np.ndarray, K: int, ia: np.ndarray, ib: np.ndarray) -> np.ndarray:
    """Entrées de la tête pour chaque paire : celles d'aujourd'hui, puis les 4 B entrées de qualité de la variante B."""
    d_k, _ = _sommes_vers_donnees_regions(
        _construire_sommes_clusters(d, etiquettes, K, np.zeros((d.n_regions, 1))), np.arange(K), d, cap_px=30.0)
    e = donnees_vers_entrees_torch(d_k)
    h, z = modele.encoder_local(e["bin_feat"], e["bin_obs"], e["reg_feat"])
    a, b = torch.from_numpy(ia), torch.from_numpy(ib)
    phys = calculer_features_paires(e["stats"], a, b, inclure_geo=False)
    q = torch.from_numpy(qualite_groupes(d, etiquettes, K))
    x = torch.cat([h[a] + h[b], (h[a] - h[b]).abs(), phys, (z[a] * z[b]).sum(-1, keepdim=True), q[a] + q[b], (q[a] - q[b]).abs()], -1)
    return x.numpy()


@torch.no_grad()
def generer(poids: Path, sortie: Path, graine: int, graphes: int) -> None:
    torch.set_num_threads(1)
    modele = RegionPhysGNN()
    modele.load_state_dict(torch.load(poids, map_location="cpu", weights_only=True)["model"])
    modele.eval()
    gen, rng = torch.Generator().manual_seed(graine), np.random.default_rng(graine)
    X, Y, I = [], [], []
    t0 = time.perf_counter()
    for _ in range(graphes):
        g = generer_graphe_entrainement(torch.device("cpu"), R=int(rng.integers(256, 1000)), avec_recoloration=False, gen=gen)
        if g["scenario"] == DERIVE_CONTINUE:
            continue
        d = _donnees(g["entrees"]["raw_pool"])
        lab, mats, impur = composer_groupes(d, g["mat_id"].numpy(), rng)
        # Les groupes vidés par un échange sont écartés avec les régions ignorées.
        K = len(mats)
        n = np.bincount(lab[lab >= 0], minlength=K)
        ia, ib = np.triu_indices(K, 1)
        ok = (n[ia] > 0) & (n[ib] > 0) & (impur[ia] < 0.45) & (impur[ib] < 0.45)
        ia, ib = ia[ok], ib[ok]
        diff = mats[ia] != mats[ib]
        # Au plus autant de paires différentes que de paires identiques, plus six.
        d_i = rng.permutation(np.flatnonzero(diff))[: int((~diff).sum()) + 6]
        s_i = rng.permutation(np.flatnonzero(~diff))[:24]
        choix = np.concatenate([d_i[:30], s_i])
        if len(choix) == 0:
            continue
        reste = np.where(lab < 0, K, lab)
        X.append(paires(modele, d, reste, K + 1, ia[choix], ib[choix]).astype(np.float16))
        Y.append(diff[choix])
        I.append(np.stack([np.maximum(impur[ia], impur[ib]), np.minimum(n[ia], n[ib])], 1)[choix])
    sortie.mkdir(parents=True, exist_ok=True)
    np.savez(sortie / f"paires_{graine}.npz", x=np.concatenate(X), y=np.concatenate(Y), info=np.concatenate(I).astype(np.float32))
    print(f"graine {graine} paires {sum(map(len, Y))} {time.perf_counter() - t0:.0f}s", flush=True)


class TeteQualite(torch.nn.Module):
    """Variante B : la tête actuelle, plus la couverture et la dispersion, dont les poids partent de zéro."""

    def __init__(self, tete: torch.nn.Sequential, n_plus: int) -> None:
        super().__init__()
        self.norme, premiere, *suite = tete
        self.premiere = torch.nn.Linear(premiere.in_features + n_plus, premiere.out_features)
        with torch.no_grad():
            self.premiere.weight.zero_()
            self.premiere.weight[:, : premiere.in_features] = premiere.weight
            self.premiere.bias.copy_(premiere.bias)
        self.suite = torch.nn.Sequential(*suite)
        self.n = premiere.in_features

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.suite(self.premiere(torch.cat([self.norme(x[:, : self.n]), x[:, self.n:]], -1)))


def _charger(dossier: Path) -> tuple[torch.Tensor, torch.Tensor, np.ndarray]:
    z = [np.load(f) for f in sorted(dossier.glob("paires_*.npz"))]
    return (torch.from_numpy(np.concatenate([a["x"] for a in z])).float(),
            torch.from_numpy(np.concatenate([a["y"] for a in z])).float(), np.concatenate([a["info"] for a in z]))


def mesurer(score: np.ndarray, y: np.ndarray, info: np.ndarray) -> dict[str, float]:
    """AUC par sorte de paires. `info` donne l'impureté la plus forte et la taille du plus petit groupe."""
    from hybride_unifie.gnn.entrainement import _auc_rapide

    groupes = info[:, 1] > 1
    lots = {"purs": groupes & (info[:, 0] == 0), "imparfaits": groupes & (info[:, 0] > 0), "seules": ~groupes}
    return {nom: round(_auc_rapide(score[q], y[q]), 4) for nom, q in lots.items()}


def entrainer(poids: Path, donnees: Path, sortie: Path, variante: str, graine: int, epoques: int, fils: int) -> None:
    torch.set_num_threads(fils)
    torch.manual_seed(graine)
    etat = torch.load(poids, map_location="cpu", weights_only=True)
    modele = RegionPhysGNN()
    modele.load_state_dict(etat["model"])
    tete = modele.nonlocal_head
    (x, y, _), (xv, yv, iv) = _charger(donnees / "appr"), _charger(donnees / "val")
    n = tete[1].in_features
    if variante == "B":
        tete = TeteQualite(tete, x.shape[1] - n)
    else:
        x, xv = x[:, :n], xv[:, :n]

    def valider() -> tuple[float, dict]:
        tete.eval()
        with torch.no_grad():
            s = tete(xv).squeeze(-1)
        pertes = F.binary_cross_entropy_with_logits(s, yv, reduction="none")
        return float(0.5 * (pertes[yv > 0.5].mean() + pertes[yv < 0.5].mean())), mesurer(s.numpy(), yv.numpy(), iv)

    poids_classe = torch.where(y > 0.5, 0.5 / y.mean(), 0.5 / (1 - y.mean()))
    optim = torch.optim.AdamW(tete.parameters(), lr=1e-3, weight_decay=1e-3)
    lot, pas = 1024, epoques * (len(x) // 1024)
    plan = torch.optim.lr_scheduler.OneCycleLR(optim, 1e-3, total_steps=pas, pct_start=0.05)
    meilleure, a = valider()
    print(variante, "départ", round(meilleure, 4), a, flush=True)
    garde, suivi = None, [{"epoque": 0, "perte": meilleure, **a}]
    for e in range(1, epoques + 1):
        tete.train()
        ordre = torch.randperm(len(x))
        for i in range(len(x) // lot):
            q = ordre[i * lot: (i + 1) * lot]
            perte = (F.binary_cross_entropy_with_logits(tete(x[q]).squeeze(-1), y[q], reduction="none") * poids_classe[q]).mean()
            optim.zero_grad()
            perte.backward()
            torch.nn.utils.clip_grad_norm_(tete.parameters(), 1.0)
            optim.step()
            plan.step()
        v, a = valider()
        suivi.append({"epoque": e, "perte": v, **a})
        print(variante, e, round(v, 4), a, flush=True)
        if v < meilleure:
            meilleure, garde = v, {k: t.detach().clone() for k, t in tete.state_dict().items()}
    if garde is None:
        raise RuntimeError("Aucune époque ne fait mieux que la tête de départ")
    sortie.mkdir(parents=True, exist_ok=True)
    if variante == "A":
        for k, t in garde.items():
            etat["model"][f"nonlocal_head.{k}"] = t
        torch.save({"model": etat["model"], "origine": str(poids), "e019": suivi}, sortie / "best.pt")
    else:
        torch.save({"tete": garde, "origine": str(poids), "e019": suivi}, sortie / "tete.pt")
    (sortie / "suivi.json").write_text(json.dumps(suivi, indent=1), encoding="utf-8")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("etape", choices=("generer", "entrainer"))
    p.add_argument("--poids", type=Path, default=Path("runs/gnn_v45/best.pt"))
    p.add_argument("--sortie", type=Path, required=True)
    p.add_argument("--graine", type=int, default=0)
    p.add_argument("--graphes", type=int, default=200)
    p.add_argument("--donnees", type=Path)
    p.add_argument("--variante", choices=("A", "B"), default="A")
    p.add_argument("--epoques", type=int, default=12)
    p.add_argument("--fils", type=int, default=6)
    a = p.parse_args()
    if a.etape == "entrainer":
        entrainer(a.poids, a.donnees, a.sortie, a.variante, a.graine, a.epoques, a.fils)
        return
    generer(a.poids, a.sortie, a.graine, a.graphes)


if __name__ == "__main__":
    main()
