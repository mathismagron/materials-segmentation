# Methode reseau-voisinage (`Shared-PyrStencil-Multicut` V1)

Methode neuronale de segmentation de materiaux par voisinage multi-echelles sans jeu massif d'images EXR Blender, sur
la branche `methode/reseau-voisinage`. Le probleme, les entrees, la sortie et la definition d'un materiau vivent dans
le socle `PROJET.md` a la racine du depot. Les regles de travail sont dans `AGENTS.md`.

## Principe (V1 epuree du Blueprint 1)

1. **Barriere physique F1** (`src/reseau_voisinage/barrier.py`) : calibration globale des gains LED par objet (5 passes
   medianes avec base diffuse estimee par vue), raffinement de la normale par 3 pas de Gauss-Newton partages RVB (derive
   lisse uniquement pour preserver les trames fines), base diffuse compacte adaptee au rang (1 colonne en vue unique,
   3 colonnes en multi-vues avec repli a 4 colonnes, poids geometriques independants de l'intensite, solveurs fermes sans
   workspace cuSOLVER), et extracteur lineaire hors-speculaire de micro-pentes a compensation affine locale (Lemme F1-4,
   annulant les faux reliefs sur imprimes vernis).
2. **Micro-simulateur GPU a la volee F2** (`src/reseau_voisinage/simulator.py`, `merl.py`) : generation PyTorch directe
   de chartes `64 x 64` au pas de 0,25 mm (`0 Go` d'EXR sur disque), champs de hauteur 2,5D avec amortissement
   multi-rebonds intra-trame et paires noir/blanc, GGX/Oren-Nayar/Principled/Charlie sheen et chargeur MERL `fp16` avec
   repli analytique propre, dispositifs aleatoires P8 (`M` variable), gains LED et normales `s08`, oracle unifie `D^2`
   sans chevauchement de classes.
3. **Reseau V1 + Garde d'albedo certifiee + Multicut** (`src/reseau_voisinage/model.py`, `multicut.py`) : 1 membre
   `SetConv2D` multi-echelles (4, 8, 16 mm) avec gradient checkpointing CUDA, tete d'arete Transformer 1D symetrisee
   `(J, C, U)` et correction exacte d'a priori bayesien a l'evaluation, descripteur de voisinage `z_x`, tete predictive
   Student-t4, garde d'albedo certifiee en 2 temps (structure a `a = 0` puis localisation en corridor par marcheur
   aleatoire), solveur Multicut (`nifty` ou repli CPU GAEC + Kernighan-Lin + passe de stabilite) et fusion non locale
   avec veto des frontieres certifiees.
4. **Entrees/sorties et evaluation** (`src/reseau_voisinage/donnees_io.py`, `evaluation.py`, `cli.py`) : lecture des
   scenes MARTINE et du banc de synthese dans le repere `W = diag(1, -1, -1)` avec garde anti-fuite `verite/` et
   reutilisation directe de `donnees.evaluation` pour le mIoU hongrois et l'ARI.

## Etat au 2026-12-20

Ce qui marche et est verifie (voir les chiffres exacts dans `TRACKER.md`, fiches E001, E002 et E003) :

- **Suite CPU complete** : 88/88 tests `pytest` verts (incluant `rock` d8 reel, `load_view_roi` mono/multi-vues et
  telemetrie d'entrainement), T0 et T4 valides, overfit CPU sans NaN, `dry-run` et `eval-scene` sur `rock` et
  `s03_croisement` avec 0 lecture de `verite/` en inference.
- **Smoke test Vulcan 1 L40S (E003, 4 000 pas = 64 000 chartes en 38 min)** : debit F2 `722,2 chartes/s` (`1 031 MiB`
  VRAM), entrainement AMP bf16 `28,1 chartes/s` (`12,0 Gio` VRAM, 0 NaN), `T1 AUC = 0,9325` (`ECE = 0,042`),
  `T3 = 0,00 %`, `T2` faux certifie `6,93 %` (argmax `10,60 %`). Correctifs integres avant le run long : alignement
  holdout de `L_inv` + priorite `ARCH_BW`/`ARCH_PRINT`, exposition recentree sur l'eclairement reel MARTINE/banc
  (`0,084`), courbure macroscopique 3D lisse dans `mixed` et `eval-scene` multi-vues avec figures diagnostiques.

Ce qui reste a lancer sur le cluster Vulcan (L40S) :

- Entrainement V1 complet (60 000 pas = 960 000 chartes, ~9 a 10 h sur 1 L40S) via `cluster/train_v1.sbatch`.
- Evaluation gelee via `cluster/eval_benchmark.sbatch` sur MARTINE (`rock`, `plate`), le banc `d8` (`s00` a `s07`) et
  les nouvelles scenes realistes `d4` (`s09_relief` a `s15_tore_croisement`).
- Extensions V2 ulterieures : telechargement des BRDF mesurees MERL `fp16`, ensemble de 3 membres et etude d'ablation.

## Lancement local (CPU)

Depuis `methode-reseau-voisinage/` avec la variable d'environnement `MATERIALS_SEG_DATA` definie :

```bash
uv sync
uv run pytest -v
uv run reseau-voisinage smoke-t0 --out runs/e001/t0.json
uv run reseau-voisinage smoke-t4 --out runs/e001/t4.json
uv run reseau-voisinage overfit --steps 15 --batch-size 2 --k-obs 8 --lr 3e-3 --out runs/e001/overfit.json
uv run reseau-voisinage dry-run --jeu martine --objet rock --tier d8
uv run reseau-voisinage dry-run --jeu synthetic --objet s03_croisement --tier d8
```

Pour activer le test reel sur `rock` dans `pytest`, definir `RESEAU_REAL_DATA_TESTS=1`.

## Lancement sur Vulcan (1 L40S, allocation `aip-hervete`)

1. Sur le **noeud de connexion** (seul noeud avec Internet, voir `docs/cluster.md`), installer le virtualenv dans
   `$HOME/venvs/reseau-voisinage` et telecharger les objets de controle MARTINE vers `$SCRATCH/materials-seg-data` :

```bash
bash methode-reseau-voisinage/cluster/prepare_vulcan.sh
```

2. Lancer le smoke test complet `T0` a `T6` (1 L40S, 4 000 pas = 64 000 chartes, < 2 h 30) :

```bash
sbatch methode-reseau-voisinage/cluster/smoke_t0_t6.sbatch
```

3. Lancer l'entrainement V1 complet (1 L40S, 60 000 pas = 960 000 chartes, ~9 a 10 h, telemetrie en direct
   `metrics_history.jsonl`, checkpoints atomiques et reprise automatique sur `SIGUSR1`/`SIGTERM`) :

```bash
sbatch methode-reseau-voisinage/cluster/train_v1.sbatch
```

4. Evaluer le checkpoint gele sur MARTINE et sur les scenes du banc presentes dans `$MATERIALS_SEG_DATA` (genere un
   tableau recapitulatif JSON et des figures PNG 5 panneaux) :

```bash
CHECKPOINT=$SCRATCH/reseau-voisinage-runs/v1-seed42-60k/checkpoint_best.pt sbatch methode-reseau-voisinage/cluster/eval_benchmark.sbatch
```

Variables surchargables a la soumission : `SEED=42`, `RUN_NAME=v1-seed42-60k`, `TOTAL_STEPS=60000`, `BATCH_SIZE=16`,
`LR=3e-4`, `N_VIEWS=3`. Les sorties vont dans `$SCRATCH/reseau-voisinage-runs/`.
