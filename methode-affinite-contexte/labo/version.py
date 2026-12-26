"""Une version complète, à toutes les cellules : lecture à plusieurs tailles, partition en deux temps, rattachement par la même somme.

python -m labo.version <dossier de sortie> <jeu> <version> <décalage> <cas>... Écrit une carte par cas (étiquette de chaque cellule) et les
lectures aux appuis. Aucune vérité n'est lue ici. `version` : `[réseau][+propre]:mélange`, par exemple `t13+propre:fusion2`. `+propre` retire
les mesures à l'ombre (E043). Le cas `paire` pose les deux sphères côte à côte : elles doivent rester deux matières.
"""

import sys
import time

from labo.pyramide import *
from affinite_contexte.partition import SURDECOUPE, _arbre, nettoyer

SEUL, GROS = {"entier": 1}, {"entier": 1, "gros": 1}
MELANGES = {"seul": (SEUL, SEUL), "gros": (GROS, GROS), "tuiles": ({"entier": 1, "tuiles": 1},) * 2,  # (sur-découpe, fusion)
            "trois": ({"entier": 1, "gros": 1, "tuiles": 1},) * 2, "fusion2": (SEUL, GROS)}
PAIRE = ("lambertian_d4_p00_v8", "specular_d4_p00_v8")


@torch.no_grad()
def _sommes(ls, la, t, na, poids, dev):
    """Log-cotes mélangées entre les cellules `t` et tous les appuis."""
    num, den = torch.zeros(len(t), na, device=dev), torch.zeros(len(t), na, device=dev)
    for niv, w in poids.items():
        a, c = torch.zeros_like(num), torch.zeros_like(num)
        for (nv, cel, z, b), (_, v, za, _) in zip(ls, la):
            if nv != niv or not len(v):
                continue
            if cel is None:
                lignes, z1 = np.arange(len(t)), z[:, t]
            else:
                p = np.searchsorted(cel, t).clip(max=len(cel) - 1)
                lignes = np.flatnonzero(cel[p] == t)
                z1 = z[:, p[lignes]]
            if not len(lignes):
                continue
            s = sum((float(x) - torch.cdist(p1, p2).pow(2)).clamp(-BORNE, BORNE) for p1, p2, x in zip(z1, za, b)) / len(b)
            if len(v) == na and len(lignes) == len(t):
                a += s
                c += 1
            else:
                i, j = torch.as_tensor(lignes, device=dev)[:, None], torch.as_tensor(v, device=dev)
                a[i, j] += s
                c[i, j] += 1
        num += w * a / c.clamp_min(1)
        den += w * (c > 0)
    return num / den.clamp_min(1e-9)


def rattacher(ls, la, n, regions, poids, decalage=SURDECOUPE, bloc=6000, double=None):
    """Région de chaque cellule : celle qui augmente le plus la somme des log-cotes mélangées, décalage compris. `double` : lectures et appuis
    d'une seconde lecture. Une paire garde alors la plus petite de ses deux log-cotes."""
    na, k = len(regions), int(regions.max() + 1)
    dev = ls[0][2].device
    u = torch.zeros(na, k, device=dev)
    u[torch.arange(na, device=dev), torch.as_tensor(regions, device=dev)] = 1
    sortie = []
    for t in np.array_split(np.arange(n), max(1, -(-n // bloc))):
        S = _sommes(ls, la, t, na, poids, dev)
        if double:
            S = torch.minimum(S, _sommes(*double, t, na, poids, dev))
        sortie.append(((S + decalage) @ u).argmax(1).cpu().numpy())
    return np.concatenate(sortie)


def segmenter(res, r, jeu, melange, decalage):
    """Étiquette de chaque cellule, puis de quoi rejouer la décision."""
    regions_, fusion_ = melange
    n = int((r.masque > 0).sum())
    ls = lectures(res, r, jeu, sorted(set(regions_) | set(fusion_)))
    ia = appuis(n)
    la = aux_appuis(ls, ia)
    niv = par_niveau(la, len(ia))
    S1, S2 = melanger(niv, regions_), melanger(niv, fusion_)
    regions, (groupe,) = deux_matrices(S1, S2, appuis_min(len(ia), n), [decalage])
    e = groupe[rattacher(ls, la, n, regions, regions_)]
    return nettoyer(e, r.masque), (la, ia, n)


def raster_du_cas(nom, propre):
    from affinite_contexte.porte import raster_de

    from labo.mesures import raster_propre

    chemins = [cache(c) for c in (PAIRE if nom == "paire" else (nom,))]
    if propre:
        return raster_propre(chemins, 8, RUNS / "rasters")
    raster_de(chemins, 8, RUNS / "rasters", "cpu")
    return raster_de(chemins, 8, RUNS / "rasters", "cpu")[:2]  # toujours relu du disque : mêmes arrondis à chaque passage


if __name__ == "__main__":
    dossier, jeu, version, dec, *noms = sys.argv[1:]
    d = RUNS / dossier
    d.mkdir(parents=True, exist_ok=True)
    qui, _, melange = version.rpartition(":")
    nom_poids, _, propre = qui.partition("+")
    reglage = json.dumps({"reseau": nom_poids or "t13", "propre": propre == "propre", "melange": melange, "jeu": int(jeu), "decalage": float(dec)})
    res = reseau(nom_poids or "t13")
    for nom in noms or TOUS + [c for c in CALAGE if c not in TOUS] + ["paire"]:
        f = d / f"{nom}.npz"
        if f.exists():
            with np.load(f) as z:
                assert "reglage" not in z.files or str(z["reglage"]) == reglage, f"{f} vient d'un autre réglage"
            continue
        t = time.time()
        r, objet = raster_du_cas(nom, propre == "propre")
        e, (la, ia, n) = segmenter(res, r, int(jeu), MELANGES[melange], float(dec))
        garder(d / "lectures" / f"{nom}.pt", la, ia, n)
        np.savez_compressed(f, e=e.astype(np.uint8), reglage=reglage, objet=np.zeros(0) if objet is None else objet.numpy())
        print(nom, "K", e.max() + 1, f"{time.time() - t:.0f} s", flush=True)
