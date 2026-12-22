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

Initialisation du squelette et des contrats entre briques (2026-12-22).
Voir `TRACKER.md` pour le suivi detaille des experiences, decisions et resultats.
