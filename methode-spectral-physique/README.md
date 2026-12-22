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

## Tests

```bash
uv run pytest
```

## Etat

Au 2026-12-22 (checkpoint E005, commit `d958630`, 100 % CPU, 0 NN, 0 VFM, 100 % P8, `verite_open_count == 0`, `Q16 = 100 %`) :
- Homogenes `K = 1/1` (`ARI = 1.000`, `mSym = 1.000`) : `5/5` (`rock`, `sphere_lambertian`, `sphere_specular`, `s04_facettes`, `s06b_rugosite_variable`).
- `s09..s15` (`d4`, `V = 8`, pose `0`) : `ARI moy = 0.565` (`ARI min = 0.226`, `K exact = 2/7`), `mIoU = 0.520`, `mSym = 0.465`, `F1@1 = 0.397`, `F1@2 = 0.506` (devant `ajustement-physique` `0.496 / 0.171`, `dino-microrelief` `0.515 / 0.253` et `hybride-unifie` `0.526 / 0.476`).
- `s03_croisement` `d8` : `4/4` `K = 3/3` (`orig = 0.913`, `iso = 0.881`, `gains = 0.873`, `noniso3x = 0.954`).
- `s15_tore_croisement` `d4` : `orig = 0.977 K=3/3`, `iso |dARI| = 0.0000`, `gains |dARI| = 0.0042` (reste `noniso3x` a verrouiller).
- Tests : `46/46` pytest verts.

Voir `TRACKER.md` pour le suivi detaille des experiences, decisions et resultats.
