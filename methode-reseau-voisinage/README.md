# Methode reseau-voisinage (`Shared-PyrStencil-Multicut` V1)

Methode neuronale de segmentation de materiaux par voisinage multi-echelles sans jeu massif d'images EXR Blender, sur
la branche `methode/reseau-voisinage`. Le probleme, les entrees, la sortie et la definition d'un materiau vivent dans
le socle `PROJET.md` a la racine du depot. Les regles de travail sont dans `AGENTS.md`.

## Principe (V1 epuree du Blueprint 1)

1. **Barriere physique F1** (`src/reseau_voisinage/barrier.py`) : calibration globale des gains LED par objet (5 passes
   medianes), raffinement de la normale par 3 pas de Gauss-Newton partages RVB (dérive lisse seulement pour preserver
   les trames fines), base diffuse compacte adaptee au rang (1 colonne en vue unique, 3 colonnes en multi-vues avec
   repli a 4 colonnes, poids geometriques independants de l'intensite), et extracteur lineaire hors-speculaire de
   micro-pentes (Lemme F1-4, annulant les faux reliefs sur imprimes vernis).
2. **Micro-simulateur GPU a la volee F2** (`src/reseau_voisinage/simulator.py`, `merl.py`) : generation PyTorch directe
   de chartes `64 x 64` au pas de 0,25 mm (`0 Go` d'EXR sur disque), champs de hauteur 2,5D avec amortissement
   multi-rebonds intra-trame et paires noir/blanc, GGX/Oren-Nayar/Principled/Charlie sheen + chargeur MERL `fp16` avec
   repli analytique, dispositifs aleatoires P8 (`M` variable), gains LED et normales `s08`, oracle unifie `D^2`.
3. **Reseau V1 + Garde d'albedo certifiee + Multicut** (`src/reseau_voisinage/model.py`, `multicut.py`) : 1 membre
   `SetConv2D` multi-echelles (4, 8, 16 mm), tete d'arete Transformer 1D symetrisee `(J, C, U)`, descripteur de
   voisinage `z_x`, tete predictive Student-t4, garde d'albedo certifiee en 2 temps (structure a `a = 0` puis
   localisation en corridor par marcheur aleatoire), solveur Multicut (`nifty` ou repli CPU GAEC + Kernighan-Lin) et
   fusion non locale avec veto des frontieres certifiees.

## Etat

En cours d'initialisation (V1 sur la branche de tache `feat/v1-socle-et-simu`). Voir `TRACKER.md` pour les resultats
mesures et les prochaines etapes.

## Lancement

Depuis `methode-reseau-voisinage/` avec `MATERIALS_SEG_DATA` defini :

```bash
uv sync
uv run pytest
uv run reseau-voisinage smoke-t0
uv run reseau-voisinage smoke-t4
uv run reseau-voisinage overfit
uv run reseau-voisinage dry-run --jeu martine --objet rock --tier d8
```

Scripts cluster Vulcan (L40S, allocation `aip-hervete`) dans `cluster/`.
