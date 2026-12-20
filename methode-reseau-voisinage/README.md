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

Ce qui marche et est verifie (voir les chiffres exacts dans `TRACKER.md`, fiches E001 et E002) :

- **Suite CPU complete** : 86/86 tests `pytest` verts (incluant `rock` d8 reel), T0 valide (fuite diffuse `1,37e-10`,
  erreur max gains LED `0,27 %`, Lemme F1-4 `1,23 %`, zero etiquette double dans l'oracle `D^2`), overfit sur 1 mini-lot
  CPU sans NaN, T4 valide (Theoremes 1 a 4, bois non scinde, bande de 3 mm a IoU 1,000, recoloration invariante a ARI
  1,000), dry-run reel sur `rock` et `s03_croisement` avec 0 lecture de `verite/`.
- **Test GPU borne sur 1 L40S (Modal, < 30 min cumulees)** : debit F2 mesure a `695` a `838 chartes/s` (`177` a
  `186 chartes/s` avec F1, pic VRAM `1,00 Gio`, `0 Go` EXR), entrainement AMP bf16 a `26` a `28 chartes/s` (pic VRAM
  `12,0 Gio`), reprise `--resume auto` verifiee. A 1 718 pas (27 488 chartes, soit 9,2 % du budget cible de 300 000
  chartes) : `T3 = 0,00 %` de faux `J`/`C`, `T2` faux certifie `5,00 %` (argmax `10,82 %`), `T1 AUC = 0,8265` (en
  progression continue `0,612 -> 0,805 -> 0,827`).

Ce qui reste a lancer sur le cluster Vulcan (L40S) :

- Smoke test complet `T0` a `T6` sur Vulcan (4 000 pas = 64 000 chartes, environ 40 min sur 1 L40S) incluant `rock` d8
  et `plate` d8 reels.
- Entrainement complet V1 (20 000 pas = 320 000 chartes, environ 3 h 30 sur 1 L40S) puis evaluation sur le banc de
  synthese et les scenes MARTINE.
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

3. Lancer l'entrainement V1 complet (1 L40S, 20 000 pas = 320 000 chartes, checkpoints atomiques et reprise automatique
   sur `SIGUSR1`/`SIGTERM`) :

```bash
sbatch methode-reseau-voisinage/cluster/train_v1.sbatch
```

Variables surchargables a la soumission : `SEED=42`, `RUN_NAME=v1-seed42`, `TOTAL_STEPS=20000`, `BATCH_SIZE=16`,
`LR=3e-4`. Les sorties vont dans `$SCRATCH/reseau-voisinage-runs/`.
