# Methode spectral-physique

Segmentation de materiaux multi-vues et multi-eclairages conforme au socle (`PROJET.md`), 100 % CPU, sans reseau neuronal entraine, sans modele de fondation visuel (VFM) et independante du dispositif (P8).

## Principe

La chaine repose sur trois briques mathematiques autonomes et interpretables :

1. Decoupage en superpixels guide par des invariants photometriques multi-LED sans albedo diffus (invariance stricte `exr_v1`).
2. Representation unifiee par region : decomposition BRDF non parametrique (elimination de l'albedo au pixel par projection orthogonale au cosinus lambertien, base de lobes angulaires dans les coordonnees physiques), chromaticite speculaire metallique (Q14), descripteurs spectraux et anisotropes du micro-relief 2,5D (F1-4 sans albedo) et garde d'ombres/cavites.
3. Regroupement sur graphe geodesique et de variete tolerant l'usure spatiale (Q15), plongement spectral, selection automatique du nombre de materiaux K calibree hors banc (rock et deux spheres de calibration, P4), et diffusion harmonique de Dirichlet en vue unique (V = 1, Q16 = 100 %).

## Installation

Depuis ce dossier (`methode-spectral-physique/`) :

```bash
uv sync --extra dev
```

Les donnees se trouvent sous la variable d'environnement `MATERIALS_SEG_DATA`.

## Utilisation

Depuis ce dossier (`methode-spectral-physique/`) avec `MATERIALS_SEG_DATA` defini :

```bash
uv run python -m spectral_physique.cli calibrer --sortie runs/cal/calibration.json
uv run python -m spectral_physique.cli segmenter --jeu synthetic-cluster --objet s15_tore_croisement --tier d4 --pose 0 --vues 8 --calibration runs/cal/calibration.json --sortie runs/cal/s15.npz
```

Orchestration CPU sur Modal (`--profile xelema` uniquement, sans GPU) :

```bash
uv run --with modal python -m spectral_physique.modal_bench --mode full --run-id E007 --profile xelema --plafond-usd 27.0 --calibration runs/E007/calibration.json --reprendre --sortie runs
uv run --with modal python -m spectral_physique.modal_bench --mode ablation --run-id E007_ablation --profile xelema --plafond-usd 27.0 --calibration runs/E007/calibration.json --reprendre --sortie runs
```

Execution CPU sur le cluster Vulcan (`docs/cluster.md`, zero GPU, sans `uv` ni `modal` ni `rtree`, fins de ligne LF verifiees) :

```bash
sbatch --array=0-6 cluster/spectral_physique_vulcan.sbatch
```

## Tests

```bash
uv run --extra dev pytest
```

## Etat

Au 2026-12-22 (Full Gate E007 + ablation `E007_ablation`, commit code `e8b7f48` sur algorithme E005 `d958630`, 100 % CPU, 0 NN, 0 VFM, 100 % P8, `verite_open_count == 0`, `Q16 = 100 %`, cout total Modal `xelema` `19,54 $ / 27,00 $`, `0` conteneur actif) :
- Homogenes Tier 0 (`rock`, `sphere_lambertian`, `sphere_specular`, `s04_facettes`, `s06b_rugosite_variable`) : `5/5 K=1/1` (`ARI = 1,0000`, `mSym = 1,0000`). Homogenes globaux (`V=8` et `V=1`) : `45/50 K=1/1`.
- `s09..s15` (`d4`, `V = 8`, pose `0`) : `ARI = 0,5655` (`min = 0,2255`), `mIoU = 0,5195`, `mSym = 0,4649`, `F1@1 = 0,3972`, `F1@2 = 0,5057`, `K exact = 2/7`. Bat `ajustement-physique` (`0,496 / 0,171 / K=0/7`).
- `s09..s15` (`d4`, `V = 1`, pose `0`) : `ARI = 0,3246`, `mIoU = 0,3803`, `mSym = 0,3586`, `K exact = 3/7`.
- `banc_poses` `d8` (`7` poses, `43` cas) : `V=8` `ARI = 0,5785`, `mSym = 0,7056`, `K exact = 25/42` multi (`22/24` temoins `K=1/1`). `V=1` `ARI = 0,1165`, `mSym = 0,4503`, `K exact = 8/42`.
- `moka_pot` `d8` (`7` poses, `V=8`) : `ARI = 0,1218`, `mIoU = 0,4774`, `mSym = 0,3030`, `K exact = 0/7` (`p0 : K=4/3, ARI=0,1383`).
- `sneakers` `d4` (`V=8`, pose `0`) : `K = 9/15`, `ARI = 0,2355`, `mIoU = 0,1300`, `F1@1 = 0,3227`.
- `exr_v1` : `s03_croisement` `d8` `4/4 K=3/3` (`|dARI| = 0,0322..0,0408`), `s15_tore_croisement` `d4` `iso |dARI|=0,0000 [OK]`, `gains |dARI|=0,0042 [OK]`, `noniso3x K=4/3 ARI=0,6913`.
- Tier 2 (`lego` `d8/d4` PNG) : mur opaque multicolore vertical fusionne en un seul groupe rouge (P1). Verre pose `24` (`s11/s12/s14`) : double notation `materiau.png` vs `materiau_sous_verre.png` en place.
- Ablations (`E007_ablation`, 6 scenes multi) : complet `ARI=0,6099 / mSym=0,5781` vs `sans_relief` `0,4270 / 0,4644` (`-0,1829`), `sans_q15_1b` `0,5590 / 0,4911` (`-0,0509`, `s06b` casse `K=2/1`), `V1 dirichlet` `0,2638 / 0,3442` vs `V1 nn3d` `0,2580 / 0,3386`.
- Tests : `donnees` `38/38` verts, `methode-spectral-physique` `49/49` verts (`test_performance_solveur_e002_3000_regions` relance au calme apres un depassement `3,25 s` vs `3,0 s` sous charge CPU), `BAD_IMPORTS: []`.

Voir `TRACKER.md` pour le suivi detaille des experiences, decisions, ablations et limites restantes.
