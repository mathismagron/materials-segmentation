# Methode reseau-voisinage (`Shared-PyrStencil-Multicut` V1, arretee le 2026-12-20)

**Etat : V1 arretee.** La V1 `Shared-PyrStencil-Multicut` (methode neuronale par voisinage multi-echelles entrainee sur
micro-simulateur GPU 2,5D sans EXR Blender) ne separe pas les materiaux sur les donnees reelles MARTINE ni sur le banc
de synthese Cycles. En evaluation gelee sur 16 scenes (E004 a `V = 3` et E005 a `V = 8`), l'ARI reste inferieur ou egal
a `0,014` sur les 12 scenes multi-materiaux (`K = 1` sur 10 scenes sur 16 en E005). Le detail des mesures vit dans
`TRACKER.md` et l'analyse des causes par niveau de preuve dans `autopsie-v1.md`.

Le probleme, les entrees, la sortie et la definition d'un materiau vivent dans le socle `PROJET.md` a la racine du
depot. Les regles de travail sont dans `AGENTS.md`. La suite des travaux se reoriente vers une approche par petites
regions compactes et signatures angulaires denses, en coordination avec le plan S30 de `methode/ajustement-physique`.

## Ce qui marche (mesure)

- **Suite CPU et controles unitaires (E001)** : `88/88` tests `pytest` verts, T0 et T4 valides, overfit CPU sans NaN,
  lecture MARTINE et banc sans fuite `verite/` (`verite_open_count = 0`).
- **Lancer de rayons stenope exact** (`_cast_pinhole_roi` dans `src/reseau_voisinage/donnees_io.py`) : Moller-Trumbore
  en NumPy pur, memoire bornee sur Vulcan sans `rtree` ni `embreex` (`4,5 s` et `578 Mo` sur `s03`, `10,6 s` et
  `1,91 Go` sur `rock`).
- **Calibration des gains LED** (`calibrate_led_gains` dans `src/reseau_voisinage/barrier.py`) : erreur relative max
  `0,27 %` sur test synthetique multi-vues (E001).
- **Extracteur de micro-pentes (Lemme F1-4)** (`extract_micro_slope` dans `src/reseau_voisinage/barrier.py`) : rapport
  de faux relief `1,23 %` sur imprime verni contre tissage 10 degres (E001).
- **Pile GPU Vulcan stable (E002, E003, E004)** : debit du micro-simulateur F2 de `722,2 chartes/s` (`1,00 Gio` VRAM
  apres suppression des appels cuSOLVER), entrainement AMP bf16 sans NaN (`12,0 Gio` VRAM sur L40S), `T1 AUC = 0,9966`,
  `T2 = 3,4 %` (`cert 1,9 %`) et `T3 = 0,00 %` sur F2 au pas 20 000.

## Ce qui echoue (mesure)

- **Segmentation sur les 16 scenes gelees (E004, E005)** : sur les 12 scenes multi-materiaux (MARTINE et banc Cycles),
  E004 (`V = 3`) donne `|ARI| <= 0,007` sauf `moka_pot = -0,101`, et E005 (`V = 8`) donne `ARI <= 0,014` (`s02c`).
  Les 4 scenes homogenes a `1,000` (`plate`, `rock`, `s00_sphere_mate`, `s06b_rugosite_variable`) sont atteintes aussi
  par une sortie constante `K = 1` et ne valident pas la separation.
- **Transfert F2 vers reel et verrou `p_J`** : malgre `T1 = 0,9966` sur F2, la fraction de vraies aretes passant
  `p_J >= 0,6` reste inferieure ou egale a `0,31` (sous `0,09` sur 10 des 12 scenes multi-materiaux en E005). Sous
  environ 50 % de frontiere certifiee continue, le Multicut a garde positive (Theoreme 1) fusionne vers `K = 1` ou
  detache des eclats (`autopsie-v1.md`).
- **Passage a `V = 8` sans reentrainement (E005)** : n'ameliore pas la segmentation finale et ne sauve aucune scene
  multi-materiaux. La metrique `boundary` des JSON d'evaluation est invalide (`n_true = 0` sur 100 % des scenes).

## Briques reutilisables et archives

- Les artefacts complets d'E004 (`eval-3133444`) et E005 (`eval-3133622`, 16 JSON et 16 figures PNG chacun) sont
  archives sur Hugging Face :
  `https://huggingface.co/datasets/Xelema/materials-segmentation/tree/main/runs/reseau-voisinage/`
- L'inventaire des fonctions saines a reprendre ponctuellement (et des bugs d'inference verifies a ne pas recopier) est
  detaille dans `autopsie-v1.md`.

## Lancement (a titre de reproduction, archive V1)

Depuis `methode-reseau-voisinage/` avec la variable d'environnement `MATERIALS_SEG_DATA` definie :

```bash
uv sync
uv run pytest -v
uv run reseau-voisinage smoke-t0 --out runs/e001/t0.json
uv run reseau-voisinage smoke-t4 --out runs/e001/t4.json
uv run reseau-voisinage dry-run --jeu martine --objet rock --tier d8
```

Pour activer le test reel sur `rock` dans `pytest`, definir `RESEAU_REAL_DATA_TESTS=1`.

Sur Vulcan (`aip-hervete`, scripts conserves pour reproduction uniquement, aucun nouvel entrainement prevu) :

```bash
bash methode-reseau-voisinage/cluster/prepare_vulcan.sh
CHECKPOINT=$SCRATCH/reseau-voisinage-runs/v1-seed42-60k/checkpoint_best.pt sbatch methode-reseau-voisinage/cluster/eval_benchmark.sbatch
```
