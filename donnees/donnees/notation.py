"""Note une prédiction contre la vérité d'un objet annoté par zones (`zones.py`).

La lecture principale et chaque variante admise sont toujours données ensemble, avec les paires de points. Les zones
incertaines et les pixels sans maillage ne comptent dans aucune. Un objet annoté sans zones n'a que la lecture principale.
"""

import json

import numpy as np

from . import annotation, evaluation, geometrie, zones

PRINCIPALE = "principale"


def verite(jeu, objet, tier, k):
    """Légende, carte des matières et carte des zones (`None` pour une vérité sans zones) de la pose `k`."""
    base = annotation.dossier_verite(jeu, objet)
    legende = json.loads((base / "materiaux.json").read_text(encoding="utf-8"))
    dossier = base / tier / f"pose_{k:02d}"
    dossier = dossier if dossier.exists() else base / f"pose_{k:02d}"
    return legende, annotation.lire_carte(dossier / "materiau.png"), annotation.lire_carte(dossier / "zone.png")


def noter_carte(legende, materiau, zone, prediction):
    """Mesures d'une carte prédite, pour la lecture principale et chaque variante."""
    prediction = np.asarray(prediction)
    if prediction.shape != materiau.shape:
        raise ValueError(f"prédiction {prediction.shape}, vérité {materiau.shape}")
    notes = {}
    for variante in [None, *(zones.variantes(legende) if zone is not None else [])]:
        vraie = zones.lecture_carte(legende, materiau, zone, variante)
        garder = (vraie > 0) & (vraie != zones.HORS_NOTE)
        note = {"n": int(garder.sum()), "part_notee": float(garder.sum() / max((materiau > 0).sum(), 1))}
        if garder.any():
            p, v = prediction[garder], vraie[garder]
            if p.min() <= 0:
                raise ValueError("la prédiction doit donner une étiquette, à partir de 1, à tout pixel de l'objet (Q16)")
            note |= {"ari": evaluation.ari(p, v), "miou_symetrique": evaluation.miou_symetrique(p, v),
                     "k_predit": len(np.unique(p)), "k_vrai": len(np.unique(v)),
                     "f1_frontieres": evaluation.f1_frontieres(prediction, vraie, garder)["f1"]}
        notes[variante or PRINCIPALE] = note
    return notes


def noter_paires(obj, legende, paires, cartes, coherentes=False):
    """Note les paires. `cartes` : {pose: étiquettes prédites, pleine taille, négatives ou 0 sans avis}.

    Sans `coherentes`, les étiquettes de deux poses ne se comparent pas : une paire se juge dans les poses qui montrent
    ses deux points. Avec `coherentes`, chaque point prend son étiquette la plus fréquente dans les poses qui le voient.
    """
    def valeur(point, k):
        v, u, _ = (float(x[0]) for x in obj.projeter(k, np.array([point["point"]])))
        i, j = round(v), round(u)
        carte = cartes[k]
        return int(carte[i, j]) if 0 <= i < carte.shape[0] and 0 <= j < carte.shape[1] and carte[i, j] > 0 else -1

    def frequente(point):
        lues = [x for x in (valeur(point, k) for k in point["poses"] if k in cartes) if x >= 0]
        return max(set(lues), key=lues.count) if lues else -1

    observations = []
    for p in paires:
        if coherentes:
            observations.append((p, frequente(p["a"]), frequente(p["b"])))
        else:
            communes = [k for k in p["a"]["poses"] if k in p["b"]["poses"] and k in cartes]
            observations += [(p, valeur(p["a"], k), valeur(p["b"], k)) for k in communes]
    colonnes = list(zip(*observations, strict=True)) if observations else [[], [], []]
    return {variante or PRINCIPALE: zones.noter_paires(*colonnes, legende, variante)
            for variante in [None, *zones.variantes(legende)]}


def noter(jeu, objet, tier, cartes, coherentes=False):
    """Note `cartes` ({pose: étiquettes prédites}) : chaque pose, leur moyenne, puis les paires si l'objet en a."""
    poses = {}
    for k, carte in cartes.items():
        legende, materiau, zone = verite(jeu, objet, tier, k)
        poses[k] = noter_carte(legende, materiau, zone, carte)
    moyennes = {}
    for lecture in next(iter(poses.values())):
        lignes = [p[lecture] for p in poses.values() if "ari" in p[lecture]]
        moyennes[lecture] = {c: float(np.nanmean([ligne[c] for ligne in lignes])) if any(
            np.isfinite(ligne[c]) for ligne in lignes) else float("nan")
            for c in ("ari", "miou_symetrique", "k_predit", "k_vrai", "f1_frontieres")}
    resultat = {"moyenne": moyennes, "poses": poses}
    chemin = annotation.dossier_verite(jeu, objet) / "paires.json"
    if chemin.exists():
        resultat["paires"] = noter_paires(geometrie.charger(jeu, objet, tier), legende, zones.lire_paires(chemin)["paires"],
                                          cartes, coherentes)
    return resultat
