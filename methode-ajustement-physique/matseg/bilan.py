"""E015 à E017 : le bilan pour la présentation. Écrit `runs/E015_bilan/bilan.json` et ses figures.

Ne calcule rien de lourd : il relit les sorties du banc (`runs/E015_banc/`), des chronométrages
(`runs/E015_vitesse/` pour ce PC, `runs/gpu/` pour les sorties rapatriées de Modal) et des coûts des objets réels
(`runs/gpu/E016_gpu/`). Seul l'étiquetage des objets réels est refait ici, puis gardé en cache.

    uv run python -m matseg.bilan
"""

import json
import pickle
import re
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from matseg import ajustement as aj
from matseg import chaine
from matseg import etape_c
from matseg.etape_c import image_pose, table
from matseg.mesures import charger_table

SORTIE = Path("runs/E015_bilan")
GPU = Path("runs/gpu")
SERIE = np.array(["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"])  # palette validée (skill dataviz)
ENCRE, ENCRE_2, GRILLE, NEUTRE = "#191919", "#666666", "#e7e7e7", "#9c9c9c"
PRIX_HEURE = {"Tesla T4": 0.54, "NVIDIA L40S": 1.99, "NVIDIA A100-SXM4-80GB": 2.19}  # tarifs Modal du GPU seul, dollars
# secondes de conteneur de chaque lancement de la séance du 2026-12-12 (lignes « temps dans le conteneur » des journaux)
LANCEMENTS_GPU = [("Tesla T4", "essai", 51.7), ("Tesla T4", "mesures", 200.7), ("NVIDIA L40S", "mesures", 59.8), ("NVIDIA A100-SXM4-80GB", "mesures", 61.3), ("NVIDIA L40S", "banc robuste, 35 scènes", 209.8), ("NVIDIA L40S", "objets réels, chaîne révisée", 89.8)]
REELS = {"rock_d8": ["rock_d8"], "moka_pot_d8": ["moka_pot_d8"], "sphere_lambertian+sphere_specular": ["sphere_lambertian", "sphere_specular"]}

REVUE = [
    ("Rugosité du diffus de l'objet", "optimal", "Sur le contrôle hors famille, la rugosité retenue par le résidu est celle qui donne les meilleures normales : 2,6° d'erreur médiane, contre 5,3° à 10,5° pour les trois autres valeurs."),
    ("Normale de chaque point", "amélioré", "Fixée avant de connaître le matériau, elle laissait 15 % des points des métaux à 5° d'erreur. Affinée par matériau : aluminium seul de 3 matériaux à 1, cuivre contre or de 0,02 à 1,00 d'ARI."),
    ("Grille et coût des candidats", "amélioré", "Le poids 1 / (mesure + 0,02)² faisait tomber l'ARI de 0,96 à 0 avec 1 % d'ombres manquées, et les mesures saturées étaient jetées. Poids symétrique robuste et saturation en borne basse : 0,97 avec les mêmes ombres manquées, contrôle hors famille de 0,19 à 0,56 d'ARI moyen. Les reflets nets du réel ne sont pas réglés."),
    ("Couleur éliminée par le calcul", "optimal", "ARI des étiquettes contre les bandes de couleur égal à celui de la vérité contre la couleur à 0,03 près sur les 33 scènes réalistes. Réserve : écart de 0,34 sous le diffus sévère d'Ashikhmin et Shirley."),
    ("Regroupement glouton avec alternance", "optimal", "Garde son rôle de générateur de 6 matériaux candidats. Avec le bon nombre de matériaux, les étiquettes qui en sortent donnent 0,93 à 1,00 d'ARI sur les 22 scènes à plusieurs matériaux de la famille, minoritaires compris. Hors famille, 0,42 à 0,99 : la limite y vient des coûts."),
    ("Critère du nombre de matériaux", "à revoir", "Aucun seuil de gain ne convenait partout. Remplacé par l'énergie de l'étiquetage : bon nombre sur 23 scènes sur 35 (22 avant), mais ni la règle A ni la règle B n'est juste partout."),
    ("Terme unaire en vraisemblance profilée", "à revoir", "Bien ordonné dans la famille (points faux à 0,2 nat de marge). Sur-confiant dès que le modèle est faux (points faux à 230 nats), et sur le réel la différence entre deux matières ne change le résidu que de 4 à 10 %."),
    ("Coupe de graphe", "optimal", "Vérifiée par force brute sur de petits graphes. Plateau de lam de 1 à 10 confirmé sur 24 scènes."),
    ("Graphe de voisins", "à revoir", "11 % des arêtes de `lego` relient deux faces opposées. Les retirer ne change pas l'ARI (−0,002 en moyenne sur 35 scènes), mais la vérité simulée est plantée dans l'espace, ce qui ne permet pas d'en juger. Filtre laissé en option."),
    ("Élagage à 1 %", "amélioré", "Supprimé : le retrait d'un matériau se décide par la même énergie que l'étiquetage. Les matériaux en trop de l'aluminium, qui couvraient 2 à 12 % des points, sont retirés."),
]


def lire(chemin):
    return json.loads(Path(chemin).read_text(encoding="utf-8"))


def virgule(x, n=2):
    return "" if x is None else f"{x:.{n}f}".replace(".", ",")


# ----------------------------------------------------------------------------------------------------------- réel


def etiquettes_reel(nom):
    """Étiquettes des objets réels : chaîne d'origine, chaîne révisée (règle A), et la coupe à 3 matériaux pour voir."""
    cache = SORTIE / f"reel_{nom}.npz"
    if cache.exists():
        return dict(np.load(cache, allow_pickle=True))
    s = pickle.loads((GPU / "E016_gpu" / f"{nom}_revisee.pkl").read_bytes())
    dossier = GPU / ("E016_gpu" if "sphere" in nom else "E015_vitesse")
    avant = np.load(dossier / f"{nom}_{len(s['tous'])}_torch_gpu_l40s.npz")["etiquettes"]
    t0 = time.perf_counter()
    C, nm = np.maximum(s["cout_materiaux"], 1e-300), s["n_mesures"]
    u = np.zeros((len(s["tous"]), C.shape[1]))
    u[s["vus"]] = 0.5 * nm[:, None] * np.log(C / C.min(1, keepdims=True))
    chemin = chaine.chemin_d_elagage(u, aj.graphe_voisins(s["tous"], chaine.VOISINS), chaine.LAM, 0.5 * np.median(nm))
    duree = time.perf_counter() - t0
    retraits = [c[2] for c in chemin[1:]]
    trop_chers = [j for j, x in enumerate(retraits) if x >= chaine.SEUIL_MATERIAU]
    gardes, apres, _ = chemin[trop_chers[0] if trop_chers else len(chemin) - 1]
    trois = next(c for c in chemin if len(c[0]) == 3)
    r = {
        "avant": avant,
        "apres": apres,
        "trois": trois[1],
        "retraits": np.array(retraits),
        "materiaux": np.array([s["materiaux"][j] for j in gardes]),
        "materiaux_trois": np.array([s["materiaux"][j] for j in trois[0]]),
        "etiquetage_s": duree,
        "preparation_gpu_s": s["preparer_robuste_s"],
        "points": len(s["tous"]),
    }
    np.savez(cache, **r)
    return r


def planche(nom, r, chemin, n_vues=3):
    """Quelques poses de chaque objet : la photo, les matériaux avant, après, et la coupe à 3 matériaux non retenue."""
    noms = REELS[nom]
    colonnes = [("photo", None), ("avant : chaîne d'origine", "avant"), ("après : chaîne révisée", "apres"), ("à 3 matériaux, non retenu", "trois")]
    fig, axes = plt.subplots(len(noms) * n_vues, len(colonnes), figsize=(3.4 * len(colonnes), 3.4 * len(noms) * n_vues), squeeze=False)
    debut = 0
    for j, objet in enumerate(noms):
        t = charger_table(table(objet))
        n_points = len(np.asarray(t["debut"])) - 1
        obs_pose, obs_point = np.asarray(t["obs_pose"]), np.asarray(t["obs_point"])
        comptes = np.bincount(obs_pose, minlength=int(obs_pose.max()) + 1)
        bonnes = np.flatnonzero(comptes >= 0.5 * comptes.max())
        for v, k in enumerate(bonnes[np.linspace(0, len(bonnes) - 1, n_vues).astype(int)]):
            lignes = np.flatnonzero(obs_pose == k)
            image, origine = image_pose(objet, t, int(k))
            xy = np.asarray(t["obs_pixel"])[lignes] - origine
            x0, y0 = np.maximum(xy.min(0).astype(int) - 10, 0)
            x1, y1 = xy.max(0).astype(int) + 10
            photo = image[y0:y1, x0:x1]
            photo = np.clip(photo / np.percentile(photo, 99.5), 0, 1) ** (1 / 2.2)
            for ax, (titre, cle) in zip(axes[j * n_vues + v], colonnes):
                ax.imshow(photo)
                if cle is not None:
                    etiq = r[cle][debut + obs_point[lignes]]
                    ax.scatter(xy[:, 0] - x0, xy[:, 1] - y0, c=SERIE[etiq % len(SERIE)], s=1.5, linewidths=0)
                    titre += f"\n{len(np.unique(r[cle]))} matériau(x)"
                ax.set_title(f"{objet}, pose {k}\n{titre}" if cle is None else titre, loc="left", fontsize=9, color=ENCRE)
                ax.axis("off")
        debut += n_points
    fig.tight_layout()
    fig.savefig(chemin, dpi=110)
    plt.close(fig)


def reel():
    lignes, details = [], {}
    for nom in REELS:
        r = etiquettes_reel(nom)
        planche(nom, r, SORTIE / f"planche_{nom.replace('+', '_')}.png")
        k_avant, k_apres = len(np.unique(r["avant"])), len(np.unique(r["apres"]))
        details[nom] = {"points": int(r["points"]), "retraits": np.round(r["retraits"], 4).tolist(), "materiaux_apres": np.round(r["materiaux"], 3).tolist(), "etiquetage_par_energie_s": round(float(r["etiquetage_s"]), 1), "preparation_gpu_l40s_s": float(r["preparation_gpu_s"])}
        if nom == "rock_d8":
            lignes.append({"nom": "rock (réel)", "metrique": "nombre de matériaux", "avant": k_avant, "apres": k_apres, "attendu": 1})
        elif nom == "moka_pot_d8":
            s = pickle.loads((GPU / "E016_gpu" / f"{nom}_revisee.pkl").read_bytes())
            note = etape_c.verite_moka(s["tous"])
            ari = {c: round(aj.ari(r[c][note >= 0], note[note >= 0]), 3) for c in ("avant", "apres", "trois")}
            details[nom]["ari_annotation"] = ari
            details[nom]["verite_moka"] = etape_c.VERITE_MOKA
            lignes.append({"nom": "moka_pot (réel)", "metrique": f"ARI contre la vérité plastique ou métal ({etape_c.VERITE_MOKA})", "avant": ari["avant"], "apres": ari["apres"], "attendu": 1.0, "k_avant": k_avant, "k_apres": k_apres})
        else:
            moitie = r["points"] // 2

            def purete(e):
                table_ = np.stack([np.bincount(e[:moitie], minlength=e.max() + 1), np.bincount(e[moitie:], minlength=e.max() + 1)])
                return round(float(table_.max(0).sum() / table_.sum()) if e.max() > 0 else 0.5, 3)

            details[nom]["purete"] = {c: purete(r[c]) for c in ("avant", "apres", "trois")}
            lignes.append({"nom": "sphère mate + boule vernie (réel)", "metrique": "nombre de matériaux", "avant": k_avant, "apres": k_apres, "attendu": 2})
    return lignes, details


# ------------------------------------------------------------------------------------------------- avant et après


def avant_apres():
    avant = {**lire("runs/E015_banc/reference.json"), **lire("runs/E015_banc/reference_hf.json")}
    apres = lire("runs/E015_banc/robuste.json")
    lignes = []
    for cle, v in apres.items():
        a, b = v["regle_a"], v["regle_b"]
        lignes.append({
            "nom": cle,
            "metrique": "ARI sur tous les points",
            "avant": avant[cle]["ari"],
            "apres": a["ari"],
            "attendu": 1.0,
            "k_avant": avant[cle]["k"],
            "k_apres": a["k"],
            "k_attendu": a["k_vrai"],
            "ari_couleur_mini_avant": avant[cle]["ari_couleur_mini"],
            "ari_couleur_mini_apres": a["ari_couleur_mini"],
            "apres_regle_b": b["ari"],
            "k_apres_regle_b": b["k"],
        })
    return lignes


def tracer_avant_apres(lignes, chemin):
    """Une ligne par scène : l'ARI avant (gris) et après (bleu), et le nombre de matériaux trouvé."""
    noms = {"e011": "Diélectriques simulés (E011)", "e012": "Métaux simulés (E012)", "hf": "Contrôle hors famille", "hfs": "Contrôle sévère"}
    fig, ax = plt.subplots(figsize=(11, 0.3 * len(lignes) + 2.4))
    y, graduations, famille = 0, [], None
    for l in lignes:
        f = l["nom"].split(" | ")[0]
        if f != famille:
            y += 1.4
            ax.text(-0.02, -y + 0.9, noms[f], fontsize=10, color=ENCRE, fontweight="bold", ha="left", va="center")
            famille = f
        ax.plot([l["avant"], l["apres"]], [-y, -y], color=GRILLE, lw=2, zorder=1)
        ax.scatter([l["avant"]], [-y], s=42, color=NEUTRE, zorder=2, edgecolors="white", linewidths=1)
        ax.scatter([l["apres"]], [-y], s=42, color=SERIE[0], zorder=3, edgecolors="white", linewidths=1)
        juste = "" if l["k_apres"] == l["k_attendu"] else "  (faux)"
        ax.text(1.04, -y, f"{l['k_avant']} → {l['k_apres']} pour {l['k_attendu']}{juste}", fontsize=8, color=ENCRE_2, va="center")
        graduations.append((-y, " | ".join(l["nom"].split(" | ")[1:])))
        y += 1
    ax.set_yticks([g[0] for g in graduations], [g[1] for g in graduations], fontsize=8, color=ENCRE_2)
    ax.set_xticks(np.arange(0, 1.01, 0.2), [virgule(x, 1) for x in np.arange(0, 1.01, 0.2)], fontsize=8, color=ENCRE_2)
    ax.set_xlim(-0.03, 1.02)
    ax.set_ylim(-y, 0.2)
    ax.set_xlabel("ARI sur tous les points (1 = segmentation exacte)", fontsize=9, color=ENCRE_2)
    ax.text(1.04, 0.1, "matériaux : avant → après", fontsize=8, color=ENCRE_2, va="bottom")
    ax.xaxis.grid(True, color=GRILLE, lw=0.8)
    ax.set_axisbelow(True)
    for bord in ("top", "right", "left"):
        ax.spines[bord].set_visible(False)
    ax.spines["bottom"].set_color(GRILLE)
    ax.tick_params(length=0)
    poignees = [plt.Line2D([], [], marker="o", ls="", color=NEUTRE, label="avant : chaîne d'origine (E011 à E014)"), plt.Line2D([], [], marker="o", ls="", color=SERIE[0], label="après : chaîne révisée (E016, règle A)")]
    ax.legend(handles=poignees, loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=2, frameon=False, fontsize=9, labelcolor=ENCRE_2)
    fig.suptitle("Avant et après par scène simulée, 5 000 points", x=0.02, ha="left", fontsize=12, color=ENCRE)
    fig.tight_layout(rect=(0, 0, 0.93, 0.97))
    fig.savefig(chemin, dpi=130)
    plt.close(fig)


# ----------------------------------------------------------------------------------------------------------- vitesse


def vitesse():
    """Temps par étape, objet et taille : code d'origine et code porté sur ce PC, code porté sur chaque GPU."""
    fichiers = [f for f in Path("runs/E015_vitesse").glob("*_*_*.json") if "essai" not in f.name]
    local = {(r["objet"], r["points"], r["moteur"]): r for r in map(lire, fichiers)}
    gpu = {}
    for f in list((GPU / "E015_vitesse").glob("*gpu*.json")):
        r = lire(f)
        gpu[(r["objet"], r["points"], r["appareil"])] = r
    demarrage = {}
    for f in Path("runs/E015_vitesse").glob("modal_*.txt"):
        texte = f.read_text(encoding="utf-8", errors="replace")
        appareil = re.search(r'"appareil": "([^"]+)"', texte)
        pc, conteneur = re.search(r"temps total vu du PC : ([0-9.]+)", texte), re.search(r"temps dans le conteneur : ([0-9.]+)", texte)
        if appareil and pc and conteneur and "essai" not in f.name:
            calcul = sum(sum(v for e, v in json.loads(l)["etapes_s"].items() if e != "echauffement") for l in texte.splitlines() if l.startswith('{"objet"'))
            demarrage[appareil.group(1)] = {"conteneur_s": float(conteneur.group(1)), "vu_du_pc_s": float(pc.group(1)), "calcul_s": round(calcul, 1)}
    lignes = []
    for (objet, points, moteur), r in sorted(local.items()):
        if moteur != "torch":
            continue
        origine = local.get((objet, points, "numpy"))
        for appareil in sorted({k[2] for k in gpu}):
            g = gpu.get((objet, points, appareil))
            if g is None:
                continue
            d = demarrage.get(appareil, {})
            lignes.append({
                "etape": "préparation : rugosité du diffus, normales, coûts des candidats",
                "objet": objet,
                "points": points,
                "cpu_origine_s": origine["preparation_s"] if origine else None,
                "cpu_porte_s": r["preparation_s"],
                "gpu_s": g["preparation_s"],
                "gpu_type": appareil,
                "demarrage_s": round(d.get("vu_du_pc_s", 0) - d.get("calcul_s", 0), 1) if d else None,
                "cout_usd": round(PRIX_HEURE[appareil] * d["conteneur_s"] / 3600, 3) if d else None,
            })
        lignes.append({
            "etape": "étiquetage d'origine : regroupement, graphe, coupe (même code et processeur dans tous les cas)",
            "objet": objet,
            "points": points,
            "cpu_origine_s": r["etiquetage_s"],
            "cpu_porte_s": r["etiquetage_s"],
            "gpu_s": None,
            "gpu_type": None,
            "demarrage_s": None,
            "cout_usd": None,
        })
    return lignes, demarrage


def tracer_vitesse(lignes, chemin, pleine_densite=300_000):
    """Temps de préparation selon le nombre de points, pour chaque machine. La dernière valeur est extrapolée."""
    objets = sorted({l["objet"] for l in lignes})
    fig, axes = plt.subplots(1, len(objets), figsize=(6.4 * len(objets), 5.2), squeeze=False, sharey=True)
    for ax, objet in zip(axes[0], objets):
        prep = [l for l in lignes if l["objet"] == objet and l["gpu_type"]]
        series = {"ce PC, code d'origine (numpy)": {}, "ce PC, code porté (PyTorch)": {}}
        for l in prep:
            if l["cpu_origine_s"] is not None:
                series["ce PC, code d'origine (numpy)"][l["points"]] = l["cpu_origine_s"]
            series["ce PC, code porté (PyTorch)"][l["points"]] = l["cpu_porte_s"]
            series.setdefault("GPU " + l["gpu_type"].replace("NVIDIA ", "").replace("Tesla ", "").replace("-SXM4-80GB", ""), {})[l["points"]] = l["gpu_s"]
        fins = []
        for couleur, (nom, valeurs) in zip(SERIE, series.items()):
            x = np.array(sorted(valeurs))
            y = np.array([valeurs[p] for p in x])
            ax.plot(x, y, color=couleur, lw=2, marker="o", ms=6, label=nom)
            extrapole = y[-1] * pleine_densite / x[-1]
            ax.plot([x[-1], pleine_densite], [y[-1], extrapole], color=couleur, lw=2, ls=(0, (2, 2)))
            ax.scatter([pleine_densite], [extrapole], s=36, facecolors="white", edgecolors=couleur, linewidths=2, zorder=3)
            fins.append((extrapole, nom))
        hauteur = 0.0
        for extrapole, nom in sorted(fins):
            hauteur = max(extrapole, hauteur * 1.9)
            duree = f"{extrapole / 60:.0f} min" if extrapole >= 120 else f"{virgule(extrapole, 0)} s"
            ax.text(pleine_densite * 1.15, hauteur, f"{nom.split(' (')[0]} : {duree}", fontsize=8, color=ENCRE_2, va="center")
        ax.set_xscale("log")
        ax.set_yscale("log")
        ax.set_xticks([5000, 20000, 50000, pleine_densite], ["5 000", "20 000", "50 000", "300 000\n(extrapolé)"], fontsize=8, color=ENCRE_2)
        ax.set_xlim(4000, pleine_densite * 12)
        ax.set_yticks([0.1, 1, 10, 100, 1000], ["0,1", "1", "10", "100", "1 000"])
        ax.set_title(objet.replace("_d8", " (d8)"), loc="left", fontsize=10, color=ENCRE)
        ax.set_xlabel("points de surface", fontsize=9, color=ENCRE_2)
        ax.grid(True, which="major", color=GRILLE, lw=0.8)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, labelsize=8, labelcolor=ENCRE_2)
        for bord in ("top", "right"):
            ax.spines[bord].set_visible(False)
        for bord in ("left", "bottom"):
            ax.spines[bord].set_color(GRILLE)
    axes[0, 0].set_ylabel("secondes (échelle logarithmique)", fontsize=9, color=ENCRE_2)
    axes[0, 0].legend(loc="upper left", frameon=False, fontsize=8, labelcolor=ENCRE_2)
    fig.suptitle("Préparation (rugosité du diffus, normales, coûts) : processeur contre GPU, mêmes entrées. Tirets : extrapolation à la pleine densité", x=0.02, ha="left", fontsize=11, color=ENCRE)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(chemin, dpi=130)
    plt.close(fig)


if __name__ == "__main__":
    SORTIE.mkdir(parents=True, exist_ok=True)
    scenes = avant_apres()
    tracer_avant_apres(scenes, SORTIE / "avant_apres.png")
    reels, details = reel()
    lignes, demarrage = vitesse()
    tracer_vitesse(lignes, SORTIE / "vitesse.png")
    bilan = {
        "revue": [{"maillon": m, "verdict": v, "preuve": p} for m, v, p in REVUE],
        "avant_apres": reels + scenes,
        "vitesse": lignes,
        "reel": details,
        "gpu": {
            "demarrage_et_calcul_par_lancement": demarrage,
            "tarifs_usd_par_heure": PRIX_HEURE,
            "lancements": [{"gpu_type": g, "objet": o, "conteneur_s": t} for g, o, t in LANCEMENTS_GPU],
            "temps_consomme_s": round(sum(t for _, _, t in LANCEMENTS_GPU), 1),
            "cout_gpu_usd": round(sum(PRIX_HEURE[g] * t / 3600 for g, _, t in LANCEMENTS_GPU), 3),
            "transfert_des_extraits_s": {"moka_pot_d8, 1,6 Go": 37, "rock_d8, 2,4 Go": 52},
        },
    }
    (SORTIE / "bilan.json").write_text(json.dumps(bilan, indent=1, ensure_ascii=False), encoding="utf-8")
    print(SORTIE / "bilan.json")
