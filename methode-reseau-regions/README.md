# Methode reseau-regions

Segmentation de materiaux sous eclairages multiples par **encodeur neuronal physique sur graphe de regions de 2 mm** (`RegionPhysGNN`).

Cette methode repond au probleme defini dans [`PROJET.md`](../PROJET.md) (P1 a P8, Q14 a Q16). Elle s'appuie sur deux briques :

1. **Substrat photometrique dense de 2 mm** (`geo` et `geo_albedo`) avec lancer de rayons d'ombres portees (`embreex` localement, repli Moller-Trumbore par paquets sur Vulcan sans `rtree`), calibration globale robuste des gains LED (P8), profils angulaires a deux plis de LED sans diffus, comptage des pics satures, chromaticite speculaire Q14 et micro-pentes F1-4 aveugles a la couleur (palier `d4`).
2. **Reseau neuronal physique sur graphe d'adjacence (`RegionPhysGNN`)**, entraine sur un simulateur GPU a la volee de graphes complets de regions 3D (dielectriques GGX/Beckmann/Oren-Nayar/Charlie/clearcoat, conducteurs colores Q14, derives continues de rugosite et veines du bois, frontieres franches et bandes fines, cavites a inter-reflexions, micro-relief 2,5D avec amortissement noir/blanc, dispositifs aleatoires P8 et jumeaux recolores P1), sans aucun rendu EXR Blender d'entrainement et sans jamais lire `banc-synthese/` ni `verite/`.
3. **Solveur hierarchique sans mur Multicut** : agglomeration locale RAG-1 ponderee par la confiance hors bande aveugle et sensible a la derive continue, absorption bornee des micro-eclats d'arete, fusion non locale RAG-2 sur statistiques et plongements regroupes, et couverture garantie a 100 % (Q16). Les seuils sont calibres uniquement hors banc (`rock`, spheres de calibration et graphes homogenes synthetiques).

## Etat

- 2026-12-21 : initialisation du dossier `methode-reseau-regions/` sur la branche `methode/reseau-regions` (tache `feat/v1-neural-regions`). Construction de la chaine V1 (substrat, simulateur GPU, modele, solveur, evaluation et tests).

## Installation et commandes

Toutes les commandes se lancent depuis `methode-reseau-regions/` avec `MATERIALS_SEG_DATA` defini.

```powershell
$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
uv sync
uv run pytest
```

L'extraction des caches compacts `.npz`, l'entrainement GPU, la calibration hors banc, l'inference et la notation seront documentes ici des la fin de la phase 1 (voir `TRACKER.md`).
