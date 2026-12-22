# Suivi de la methode spectral-physique

Conformement a `AGENTS.md`, ce fichier suit les decisions, questions, sources bibliographiques, experiences, journal et prochaines etapes de `methode/spectral-physique`.

## Objectifs et invariants

- Methode 100 % CPU, 0 GPU, 0 reseau neuronal entraine, 0 VFM (pas de DINOv2 ni SAM).
- Conformite stricte au socle (`PROJET.md`) : P1, P4, P8, Q14, Q15, Q16 (100 % des pixels etiquetes).
- Zero routeur par nom de scene, zero constante liee au nombre ou a la position des 30 LED.
- Calibration hors banc uniquement sur `rock` et les deux spheres de calibration (`lambertian`, `specular`).
- Objets strictement fermes : `plate`, `straw_hat` et le lot `S30` (`30001..30999`).
- Anti-triche : `verite_open_count == 0` pendant la calibration et la prediction (`GARDE_VERITE`).
- Evaluation via `donnees.evaluation` (`gt_annote = (gt > 0) & (gt < 255)`, `f1_frontieres` sans filtre `purete.png`, `miou_symetrique`, `ari`).
- Modal CPU uniquement sur le profil `xelema` (plafond dur : 27,00 $ consommes, jamais `xelemasmurf2` ni `xelemasmurf`, jamais de GPU).

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-22 | Creation de la branche `methode/spectral-physique` depuis `main` (`1c22e9c`) avec trois briques decouplees (`decoupage`, `descripteurs`, `solveur`) | Garantir la modularite, la testabilite independante et la reutilisation du module de decoupage invariant `exr_v1` |
| 2026-12-22 | Lancer de rayons CPU via `embreex` uniquement et normales float32 par blocs | Eviter les OOM de `rtree` sur les maillages denses (8M a 28M de faces) |
| 2026-12-22 | Projection orthogonale Frisch-Waugh-Lovell par pixel/canal contre `span(E*n.l, 1)` sans jamais diviser par `||a_d||` | Le controle `exr_v1` (`noniso3x`) transforme l'albedo diffus de facon non isometrique et plafonne `poids` a `1.25` : soustraire `span(E*n.l, 1)` elimine l'albedo diffus et les decalages constants |
| 2026-12-22 | Seuil de bruit `SEUIL_LUM_BRUIT = 5e-4` et estimation des gains sur le regime non ecrete (`lum/med < 1.23`) dans `decoupage.py` | Suite au test reel `s15_tore_croisement` d4 : apres soustraction du noir, les valeurs negatives clampes a 0 par `exr_v1` fausserent les gains de 0,58 |
| 2026-12-22 | Volume Modal CPU persistant `matseg-spectral-cpu` sur `--profile xelema` (`s00..s07` d8 + MARTINE depuis HF, `s09..s15` d4 uploades sans `verite/`) | Cout mesure : `0,11 $` (`14,08 $ -> 14,19 $`), 0 objet ferme, 0 `verite/` dans `synthetic-cluster` |

## Questions

- [x] Definition exacte de la transformation `exr_v1` sur `origin/fix/hybride-controle-permutation` (`recoloration.py`, modes `iso`, `gains`, `noniso3x`, formule exacte verifiee par `scout-biblio`).
- [x] Format et poses exactes de `banc_poses` (7 poses `0 10 20 30 40 50 60`, 43 cas multi-materiaux + temoins K=1, sur `origin/exp/E010-vues-informatives`).
- [ ] Compatibilite reelle entre la chromaticite speculaire Q14 et `exr_v1` (`noniso3x`) sur `s03_croisement` d8 et `s15_tore_croisement` d4 (mesure en E001).
- [ ] Meilleur compromis entre sensibilite au micro-relief (`s09`, `s10`, `s12`, `sneakers`) et invariance sur les surfaces homogenes/usees (`rock`, `s04`, `s06b`, `s11`, `s12`).
- [ ] Calibration hors banc de la selection de K (P4) pour eliminer l'eclatement `K = 35..62` observe sur `ajustement-physique` (`s11`, `s12`, `s13`).

## Bibliographie

- [x] Mallick, Zickler, Kriegman, Belhumeur (CVPR 2005), *Beyond Lambert: Reconstructing Specular Surfaces Using Color* : espace SUV / chromaticite invariant a la specularite dichromatique. https://www.ucsd.edu/~kriegman/papers/cvpr05_mallick.pdf
- [x] Hertzmann, Seitz (TPAMI 2005), *Example-Based Photometric Stereo* : appariement de profils d'intensite sans modele rigide. https://doi.org/10.1109/TPAMI.2005.158
- [x] Goldman, Curless, Hertzmann, Seitz (TPAMI 2010), *Shape and Spatially-Varying BRDFs from Photometric Stereo* : segmentation en materiaux fondamentaux et alternance forme-BRDF. https://doi.org/10.1109/TPAMI.2009.102
- [x] Alldrin, Zickler, Kriegman (CVPR 2008), *Photometric Stereo with Non-Parametric and Spatially-Varying Reflectance* : decomposition bivariee non parametrique diffus/speculaire. https://ieeexplore.ieee.org/document/4587428
- [x] Rusinkiewicz (EGWR 1998), *A New Change of Variables for Efficient BRDF Representation* : coordonnees demi-difference `(theta_h, theta_d, phi_d)`. https://www.cs.princeton.edu/~smr/papers/brdf_coords.pdf
- [x] Matusik et al. (SIGGRAPH 2003), *A Data-Driven Reflectance Model* : representation tabulaire / compression non parametrique (MERL). https://doi.org/10.1145/882262.882343
- [x] Lawrence et al. (SIGGRAPH 2006), *Inverse Shade Trees for Non-Parametric Material Representation and Editing* : factorisation NMF positive de SVBRDF. https://www.merl.com/publications/docs/TR2006-104.pdf
- [x] Golub, Pereyra (Inverse Problems 2003), *Separable nonlinear least squares: the variable projection method* : elimination lineaire VarPro. https://doi.org/10.1088/0266-5611/19/2/201
- [x] Bigun, Granlund, Wiklund (TPAMI 1991), *Multidimensional orientation estimation* : tenseur de structure O(2) sur pentes/gradients.
- [x] Zelnik-Manor, Perona (NeurIPS 2004), *Self-Tuning Spectral Clustering* : echelle locale adaptative `sigma_i` et selection de `K`. https://proceedings.neurips.cc/paper/2004/file/40173ea48d9567f1f393b20c855bb40b-Paper.pdf
- [x] Coifman, Lafon (ACHA 2006), *Diffusion Maps* : geometrie intrinseque et distance de diffusion robuste aux derives lisses (Q15). https://doi.org/10.1016/j.acha.2006.04.006
- [x] von Luxburg (2007), *A Tutorial on Spectral Clustering* : Laplacien normalise, eigengap et Cheeger/Fiedler. https://arxiv.org/abs/0711.0189
- [x] Arbelaez, Maire, Fowlkes, Malik (TPAMI 2011), *Contour Detection and Hierarchical Image Segmentation* : carte ultrametrique (UCM) remplacant un seuil local dur. https://www2.eecs.berkeley.edu/Research/Projects/CS/vision/grouping/papers/arbelaez-pami11.pdf
- [x] Grady (TPAMI 2006), *Random Walks for Image Segmentation* : diffusion harmonique de Dirichlet exacte pour V=1. https://doi.org/10.1109/TPAMI.2006.233

## Experiences

### E001 - Calibration hors banc et Fast Dev Gate (Tier 0 prioritaire)

- **Date** : 2026-12-22
- **Hypothese falsifiable** : La chaine complete 100 % CPU (`decoupage` log-residu centre + `descripteurs` Frisch-Waugh-Lovell/GGX NNLS/Q14/F1-4 + `solveur` graphe dual self-tuning/UCM/MDL) calibree uniquement sur `rock` + 2 spheres satisfait le Tier 0 sur donnees reelles et synthetiques sans aucun NN ni VFM.
- **Criteres de reussite / refutation** :
  - `verite_open_count == 0`, couverture Q16 = 100 %, 0 GPU, 0 NN/VFM.
  - Homogenes `K = 1/1` (`ARI = 1,000`) : `rock` d8, `sphere_lambertian` d4, `sphere_specular` d4, `s04_facettes` d8, `s06b_rugosite_variable` d8.
  - Vrai controle `exr_v1` (`iso`, `gains`, `noniso3x`) sur `s03_croisement` d8 et `s15_tore_croisement` d4 : `|Delta ARI| <= 0,015` et `K = 3/3`.
  - Premieres mesures Tier 1 sur `moka_pot` p0, `s09_relief`, `s12_montre`.
- **Budget** : <= `2,00 $` Modal CPU `xelema` (4 a 8 vCPU, 16 a 32 GiB RAM, 16 taches paralleles).
- **Refutation / Fast-Fail** : si un seul critere Tier 0 echoue, arreter l'optimisation Tier 1 et diagnostiquer la fuite exacte (`decoupage` vs `descripteurs` vs `solveur`) avant E002.

## Journal

### 2026-12-22 - coordinateur - `methode/spectral-physique`
- Fait : creation de la branche `methode/spectral-physique` depuis `main` (`1c22e9c`), creation du squelette `methode-spectral-physique/` (`pyproject.toml`, `README.md`, `TRACKER.md`, `src/spectral_physique/{__init__,types,garde}.py`, `tests/test_garde.py`).
- Verification Modal `xelema` : `credits = -14.08`, 0 conteneur actif.
- Reste : veille biblio et synthese des branches `origin/*`, plomberie OpenEXR/`embreex` + Volume Modal CPU `xelema`, implementation des 3 percees mathematiques, tests et Fast Dev Gate E001.

## Prochaines etapes

1. Veille bibliographique et extraction des briques exactes (`exr_v1`, `banc_poses`, plomberie `ajustement-physique`, `GARDE_VERITE`) depuis les branches `origin/*`.
2. Creation du Volume Modal CPU `matseg-spectral-cpu` sur `xelema` (HF `s00..s07` d8 + MARTINE autorises, caches/poses `s09..s15` d4 sans `verite/`).
3. Implementation des 3 percees : `decoupage.py`, `descripteurs.py`, `solveur.py` + `calibration.py` + `pipeline.py`.
4. E001 : Fast Dev Gate (validation Tier 0 prioritaire).
