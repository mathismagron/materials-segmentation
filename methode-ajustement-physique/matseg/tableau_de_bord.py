"""Tableau de bord des méthodes : une note par capacité et par jeu de données, à côté de références triviales.

Lit seulement les `scores.json` déjà calculés : banc du cluster (E026), géométrie dégradée (E028, rendu local), réel
(E029). Écrit `tableau-de-bord.md` (pour les humains) et `tableau-de-bord.json` (pour un agent) dans le dossier de
la méthode. Définitions des notes dans `catalogue-des-methodes.md`, section « Lire le tableau de bord ».

    uv run python -m matseg.tableau_de_bord
"""

import json
from pathlib import Path

import numpy as np

JEUX = {
    "banc": {"dossier": Path("runs/E026"), "titre": "Banc du cluster (E026)",
             "note": "données de développement pour E027, réglée en les regardant"},
    "geometrie": {"dossier": Path("runs/E028_synthetic"), "titre": "Géométrie dégradée, rendu local (E028)",
                  "note": "aucune méthode réglée dessus. `s01` et `s03` exacts puis bruités (5°) ou décimés et lissés"},
    "reel": {"dossier": Path("runs/E029_reel"), "titre": "Réel MARTINE (E029)",
             "note": "vérité faible : objet d'origine, annotation approximative de `moka_pot`, objets d'une matière"},
}
METHODES = {
    "e016": ("E016", "chaîne révisée : ajustement physique, coûts robustes, nombre par l'énergie"),
    "e018": ("E018", "taux de pics de reflet par morceaux de surface"),
    "e020_modes": ("E020 F", "taux de pics par fenêtres glissantes, groupes par modes"),
    "e020_melange": ("E020 P", "taux de pics par fenêtres glissantes, groupes par mélange de binomiales"),
    "e023_pics_locaux": ("E023", "profils de pics locaux, scissions validées sur des poses réservées (Mathis)"),
    "e024_pics_verifies": ("E024", "profils locaux vérifiés par un lobe GGX à F0 de 4 % (Mathis)"),
    "e027_lobes": ("E027", "lobe GGX par point à amplitude libre, nombre par les ancres, propagation"),
    "e030_placebo": ("E030", "E027 dont le nombre de matériaux est décidé contre des frontières placebo de l'objet"),
    "e031_regions": ("E031", "fusion de petites régions par la statistique placebo d'E030, puis étiquetage d'E027"),
    "e033_lobes": ("E033 L", "E027 avec diffus retiré sans couleur et lobe gris"),
    "e033_regions": ("E033 R", "E031 avec diffus retiré sans couleur et lobe gris"),
    "e034_lobes": ("E034 L", "E027 avec diffus de Lambert à normale libre par vue et lobe gris"),
    "e034_regions": ("E034 R", "E031 avec diffus de Lambert à normale libre par vue et lobe gris"),
    "e035_lobes": ("E035 L", "E034 L avec gains des LED estimés sur l'objet et mesures trop sombres écartées"),
    "e035_regions": ("E035 R", "E034 R avec gains des LED estimés sur l'objet et mesures trop sombres écartées"),
    "e037_angles": ("E037", "pics par fenêtre avec exposition corrigée par classe d'angle"),
    "couleur": ("couleur*", "référence : k-moyennes sur l'albédo, reçoit le vrai nombre de matériaux"),
}
DENSITE = {"e016": 6000, "e018": 20000, "e020_modes": 20000, "e020_melange": 20000, "e023_pics_locaux": 6000,
           "e024_pics_verifies": 6000, "e027_lobes": 6000, "e030_placebo": 6000, "e031_regions": 6000, "e033_lobes": 6000, "e033_regions": 6000, "e034_lobes": 6000, "e034_regions": 6000, "e035_lobes": 6000, "e035_regions": 6000, "couleur": 20000,
           "e037_angles": 6000}
GEOMETRIE_DEGRADEE = {"s01_sphere_coupee": ("s08_s01_bruite", "s08_s01_lisse"),
                      "s03_croisement": ("s08_s03_bruite", "s08_s03_lisse")}


def charger(dossier):
    return {p.parent.name: json.loads(p.read_text(encoding="utf-8"))["resultats"] for p in sorted(dossier.glob("*/scores.json"))}


def trivial(dossier, scene, n_points):
    """mIoU de « tout en un seul groupe » : la plus grande matière sur K."""
    f = dossier / scene / f"verite_{n_points}.npz"
    if not f.exists():
        f = next(iter(sorted((dossier / scene).glob("verite_*.npz"))), None)
    if f is None:
        return None
    y = np.load(f)["y"]
    y = y[y >= 0]
    return float(np.bincount(y).max() / len(y) / (y.max() + 1))


def notes(jeu):
    R = charger(JEUX[jeu]["dossier"])
    sortie = {"jeu": jeu, "scenes": {}, "methodes": {}}
    for scene, res in R.items():
        une = next(iter(res.values()))
        sortie["scenes"][scene] = {"k_vrai": une["k_vrai"], "trivial_miou": trivial(JEUX[jeu]["dossier"], scene, 6000)}
    for m in METHODES:
        cle = f"{m}_{DENSITE[m]}"
        presentes = {s: r[cle] for s, r in R.items() if cle in r}
        if not presentes:
            continue
        une = [s for s in presentes if presentes[s]["k_vrai"] == 1]
        plus = [s for s in presentes if presentes[s]["k_vrai"] > 1]
        n = {}
        if une:
            n["sobriete"] = float(np.mean([presentes[s]["k"] == 1 for s in une]))
            n["sobriete_part_plus_grand_groupe"] = float(np.mean([presentes[s]["part_du_plus_grand_groupe"] for s in une]))
        if plus:
            gains = []
            for s in plus:
                t = sortie["scenes"][s]["trivial_miou"]
                gains.append((presentes[s]["miou"] - t) / (1 - t) if t is not None else np.nan)
            n["separation_miou"] = float(np.mean([presentes[s]["miou"] for s in plus]))
            n["separation_ari"] = float(np.mean([presentes[s]["ari"] for s in plus]))
            n["separation_gain"] = float(np.nanmean(gains)) if not np.isnan(gains).all() else None
        ecarts = [presentes[s]["k"] - presentes[s]["k_vrai"] for s in presentes]
        n["nombre_juste"] = float(np.mean([e == 0 for e in ecarts]))
        n["nombre_trop"] = int(sum(e > 0 for e in ecarts))
        n["nombre_trop_peu"] = int(sum(e < 0 for e in ecarts))
        n["nombre_ecart_moyen"] = float(np.mean(np.abs(ecarts)))
        couleur = [(presentes[s]["ari"], presentes[s]["ari_contre_couleur"]) for s in plus if presentes[s].get("ari_contre_couleur") is not None]
        if couleur:
            n["couleur_ari_matiere_moins_couleur"] = float(np.mean([a - c for a, c in couleur]))
        if jeu == "geometrie":
            pertes = [presentes[s]["miou"] - presentes[v]["miou"] for s, vs in GEOMETRIE_DEGRADEE.items() if s in presentes
                      for v in vs if v in presentes]
            if pertes:
                n["robustesse_perte_miou"] = float(np.mean(pertes))
        n["secondes_median"] = float(np.median([presentes[s]["secondes"] for s in presentes]))
        parties = [n.get("separation_gain"), n.get("sobriete"), n["nombre_juste"]]
        n["score"] = None if m == "couleur" else float(np.mean([p for p in parties if p is not None and not np.isnan(p)]))
        n["par_scene"] = {s: {"k": presentes[s]["k"], "k_vrai": presentes[s]["k_vrai"], "miou": presentes[s]["miou"],
                              "ari": presentes[s]["ari"]} for s in presentes}
        sortie["methodes"][m] = n
    return sortie


def pourcent(x):
    return "" if x is None else f"{x:.2f}".replace(".", ",")


def markdown(tout):
    L = ["# Tableau de bord des méthodes", "",
         "Généré par `uv run python -m matseg.tableau_de_bord`, ne pas modifier à la main. Définitions, lecture et",
         "limites dans [le catalogue des méthodes](catalogue-des-methodes.md). Les chiffres viennent des fiches E026,",
         "E028 et E029 du [suivi](TRACKER.md).", ""]
    L += ["## Synthèse", "",
          "Score d'un jeu : moyenne de la séparation (gain sur « un seul groupe »), de la sobriété et du nombre juste. "
          "Convention de lecture rapide, à ne pas lire seule.", "",
          "| Méthode | " + " | ".join(JEUX[j]["titre"] for j in tout) + " | Moyenne des jeux |", "|---|" + "---|" * (len(tout) + 1)]
    for m, (nom, _) in METHODES.items():
        s = [tout[j]["methodes"].get(m, {}).get("score") for j in tout]
        vals = [x for x in s if x is not None]
        L.append(f"| {nom} | " + " | ".join(pourcent(x) for x in s) + f" | {pourcent(np.mean(vals)) if vals else ''} |")
    triv = []
    for j in tout:
        sc = tout[j]["scenes"].values()
        une = sum(s["k_vrai"] == 1 for s in sc)
        triv.append(float(np.mean([0.0, une / len(sc)] + ([1.0] if une else []))))
    L.append("| *tout en un groupe* | " + " | ".join(pourcent(x) for x in triv) + f" | {pourcent(np.mean(triv))} |")
    L += ["", "Références : « un seul groupe » a une séparation nulle, une sobriété de 1 et un nombre juste seulement "
          "sur les scènes d'une matière. `couleur*` reçoit le vrai nombre : son nombre juste ne compte pas.", ""]
    for j, jeu in tout.items():
        L += [f"## {JEUX[j]['titre']}", "", f"{JEUX[j]['note'].capitalize()}.", ""]
        cols = [("sobriete", "Sobriété"), ("separation_gain", "Séparation (gain)"), ("separation_miou", "mIoU multi"),
                ("separation_ari", "ARI multi"), ("nombre_juste", "Nombre juste"), ("nombre_trop", "Trop"),
                ("nombre_trop_peu", "Trop peu"), ("couleur_ari_matiere_moins_couleur", "Matière moins couleur"),
                ("robustesse_perte_miou", "Perte en géométrie dégradée"), ("secondes_median", "Secondes")]
        cols = [c for c in cols if any(c[0] in n for n in jeu["methodes"].values())]
        L += ["| Méthode | " + " | ".join(t for _, t in cols) + " |", "|---|" + "---|" * len(cols)]
        for m, n in jeu["methodes"].items():
            L.append(f"| {METHODES[m][0]} | " + " | ".join(
                (str(n[c]) if isinstance(n.get(c), int) else pourcent(n.get(c))) for c, _ in cols) + " |")
        scenes = list(jeu["scenes"])
        L += ["", "Par scène, mIoU puis nombre trouvé sur nombre vrai. « 1 groupe » : la référence triviale.", "",
              "| Scène | 1 groupe | " + " | ".join(METHODES[m][0] for m in jeu["methodes"]) + " |",
              "|---|---|" + "---|" * len(jeu["methodes"])]
        for s in scenes:
            t = jeu["scenes"][s]["trivial_miou"]
            cases = []
            for m, n in jeu["methodes"].items():
                r = n["par_scene"].get(s)
                cases.append("" if r is None else f"{pourcent(r['miou'])} ({r['k']}/{r['k_vrai']})")
            L.append(f"| `{s}` | {pourcent(1.0 if jeu['scenes'][s]['k_vrai'] == 1 else t)} | " + " | ".join(cases) + " |")
        L.append("")
    return "\n".join(L)


def principal():
    tout = {j: notes(j) for j in JEUX if JEUX[j]["dossier"].exists()}
    Path("tableau-de-bord.json").write_text(json.dumps({"jeux": {j: JEUX[j]["titre"] for j in tout},
                                                        "methodes": {m: {"nom": n, "principe": p} for m, (n, p) in METHODES.items()},
                                                        "notes": tout}, indent=1, ensure_ascii=False), encoding="utf-8")
    Path("tableau-de-bord.md").write_text(markdown(tout), encoding="utf-8")
    print(markdown(tout))


if __name__ == "__main__":
    principal()
