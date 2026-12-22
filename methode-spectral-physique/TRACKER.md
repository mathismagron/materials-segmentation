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
| 2026-12-22 | Rejet des 3 variantes E006 (`NV_RIM_MIN`, `spec_damp`, renforcement `d_rsp`) et conservation d'E005 (`d958630`) pour E007 | Chacune des 3 pistes a degrade un temoin cle ou echoue par fast-fail (`s03 gains`, `s14`/`s15`, `s09 cls4` fusionne en Etape 1B) |
| 2026-12-22 | Ajout de sous-agregats Tier 1 filtres par `(tier, n_vues, objet, pose_cible)`, reprise `--reprendre`, dashboard compact et vrais drapeaux d'ablation (`activer_relief`, `activer_q15_1b`, `activer_dirichlet`) | Evaluer proprement le Full Gate E007 (168 taches) sans depassement de budget ni erreur de deduplication de groupes, et mesurer la contribution reelle de chaque pilier |

## Questions

- [x] Definition exacte de la transformation `exr_v1` sur `origin/fix/hybride-controle-permutation` (`recoloration.py`, modes `iso`, `gains`, `noniso3x`, formule exacte verifiee par `scout-biblio`).
- [x] Format et poses exactes de `banc_poses` (7 poses `0 10 20 30 40 50 60`, 43 cas multi-materiaux + temoins K=1, sur `origin/exp/E010-vues-informatives`).
- [x] Compatibilite reelle entre la chromaticite speculaire Q14 et `exr_v1` (`noniso3x`) sur `s03_croisement` d8 et `s15_tore_croisement` d4 (tranche en E003-E007 : `c_tint_scene` `S_3`-equivariant corrige Q14, `s15 iso/gains` passent `<= 0,015`, mais `s03` reste a `0,032..0,041` et `s15 noniso3x` a `K=4/3`).
- [x] Meilleur compromis mesure entre sensibilite au micro-relief (`s09`, `s10`, `s12`, `sneakers`) et invariance sur les surfaces homogenes/usees (`rock`, `s04`, `s06b`, `s11`, `s12`) : E005 atteint `5/5` homogenes `K=1/1` et `ARI=0,565 / mSym=0,465` sur `s09..s15`, confirme par l'ablation `sans_relief` (`-0,183` ARI).
- [x] Calibration hors banc de la selection de K (P4) pour eliminer l'eclatement `K = 35..62` observe sur `ajustement-physique` (`s11`, `s12`, `s13`) : resolu en E005/E007 (`s11 K=3/4`, `s12 K=7/4`, `s13 K=4/3`, `K exact=2/7` sur `s09..s15`, `25/42` multi sur `banc_poses V=8`).
- [ ] Reduire les ecarts residuels de Tier 0/1 sans casser `5/5 K=1/1` ni `s14`/`s15` : `s03 exr_v1 |dARI| <= 0,015`, `s15 noniso3x` (`K=4/3` arc sombre de GT2), `moka_pot` (`K=4/3` couvercle/creux sombre fusionnes avec la poignee), et `s09 cls4` (fusionne en Etape 1B).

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
- **Commit** : `15e21ab` (E001 initial sur `5b64fa3` arrete apres blocage `O(R*E)` dans `solveur.py`, `+0,77 $`, `14,19 $ -> 14,96 $` ; relance E001b apres passage `heapq` `O(E log E)` `14767ff`, `+0,77 $`, `14,93 $ -> 15,70 $`).
- **Commande E001b** : `uv run --directory methode-spectral-physique --with modal python -u -m spectral_physique.modal_bench --mode fast-dev --run-id E001b --profile xelema --plafond-usd 27.0 --cal-vues 8`
- **Hypothese falsifiable** : La chaine complete 100 % CPU (`decoupage` log-residu centre + `descripteurs` Frisch-Waugh-Lovell/GGX NNLS/Q14/F1-4 + `solveur` graphe dual self-tuning/UCM/MDL) calibree uniquement sur `rock` + 2 spheres satisfait le Tier 0 sans aucun NN ni VFM.
- **Resultats E001b** (`verite_open_count == 0`, `Q16 == 1.0000`, `0` conteneur actif, `15m32s`) :
  - Multi (5) : `ARI = 0.238`, `mIoU = 0.354`, `mSym = 0.198`, `F1@1 = 0.225`, `K exact = 0/5`.
  - Homogenes `K=1` : `1/5` (`sphere_lamb=1/1`, `sphere_spec=3/1`, `rock=4/1 mIoU=0.987`, `s04=11/1`, `s06b=7/1`).
  - `s09_relief` d4 : `K=3/4`, `ARI=0.491`, **`relief_iso IoU=0.953`** (le micro-relief O(2) fonctionne des le premier essai).
  - `s15_tore_croisement` d4 : `K=6/3`, `ARI=0.525`, `cls3=0.937`, `iso |dARI|=0.0003`, `gains K=7/3 |dARI|=0.0155`, `noniso3x K=8/3 |dARI|=0.0128 |dmSym|=0.0780`.
  - `s03_croisement` d8 : `K=4/3`, `ARI=0.046`, `iso |dARI|=0.0000`, `gains |dARI|=0.0418` (`ari_vs_orig=0.0019`), `noniso3x |dARI|=0.0437` (`ari_vs_orig=0.0034`).
  - `moka_pot` d8 : `K=24/3`, `ARI=0.013`, `mSym=0.033`. `s12_montre` d4 : `K=24/4`, `ARI=0.116`, `mSym=0.036`.
- **Conclusion / Fast-Fail** : Tier 0 **refute**. Cinq causes racines identifiees : (1) GGX-NNLS mal conditionne (`70 000x` sur `diag(A^T A)`) et extrapolation hors angles `theta_h` observes, (2) fuite `exr_v1` dans `score_metal` (usage de `a_lum_r` qui varie 3x en `noniso3x`) et dans `decoupage.py` (log-residu centre sensible au plafond `poids=1.25`), (3) absence d'exclusion des plis geometriques (`is_crease`), (4) absence de test de continuite de bande frontiere Q15, (5) coupe `if K <= 250_000:` desactivant le micro-relief sur grands masques `d4` (`s10`, `sneakers`).

### E002 - Pivot tranches `theta_h` appariees, decalage rigide, Q15 continuite et diffusion harmonique unifiee

- **Date** : 2026-12-22
- **Commit** : `285f669` (`778e81c` decoupage E002 + `dee9aec` solveur E002)
- **Commande** : `uv run --directory methode-spectral-physique --with modal python -u -m spectral_physique.modal_bench --mode fast-dev --run-id E002 --profile xelema --plafond-usd 27.0 --cal-vues 8`
- **Cout Modal `xelema`** : `15.49 $ -> 15.93 $` (`+0.44 $`, relecture `15.84 $`, `9m02s`, `0` conteneur actif).
- **Resultats E002 vs E001b** (`verite_open_count == 0`, `Q16 == 1.0000`) :
  - Multi (5) : **`ARI 0.238 -> 0.485`**, **`mIoU 0.354 -> 0.580`**, **`mSym 0.198 -> 0.422`**, **`F1@1 0.225 -> 0.353`**, `K exact = 1/5` (`0/5`).
  - `s03_croisement` d8 : **`K=3/3`**, **`ARI=0.839`**, **`mSym=0.793`**, **`F1@1=0.626`** (vs `0.046`). `exr_v1` : `iso K=6/3 |dARI|=0.0599`, `gains K=6/3 |dARI|=0.0436`, `noniso3x K=7/3 |dARI|=0.1833`.
  - `s09_relief` d4 : **`K=3/4`**, **`ARI=0.538`** (bat GNN V4.5 `0.502` sans NN ni VFM), `cls3=0.955`, `cls4=0.200`.
  - `s15_tore_croisement` d4 : `K=4/3`, **`ARI=0.692`**, **`mIoU=0.811`**, `cls3=0.987`. `exr_v1` : `iso K=7/3 |dARI|=0.0296`, `gains K=5/3 ARI=0.842 |dARI|=0.1503`, `noniso3x K=5/3 ARI=0.746 |dARI|=0.0542`.
  - `moka_pot` d8 : `K 24->10`, `ARI=0.196`, `mIoU=0.526` (`alu=0.869`, `laiton=0.544`, `plast=0.166`).
  - `s12_montre` d4 : `K 24->14`, `ARI=0.161`, `F1@1=0.412`.
  - Homogenes `K=1` : `1/5` (`sphere_lamb=1/1`, `sphere_spec=2/1`, `s06b=2/1 mIoU=0.809`, `s04=3/1 mIoU=0.891`, `rock=4/1 mIoU=0.976`).
  - Decoupage reel `s15_tore_croisement` d4 : `iso ARI=1.0000`, `gains ARI=0.9858`, `noniso3x ARI=0.9710` (vs `0.935 / 0.800 / 0.657`).
- **Conclusion** : Bond majeur (`2,04x` ARI, `2,13x` mSym, `-48 %` temps), mais 4 defauts residuels bloquent Tier 0 et `moka_pot` : (1) absence de `c_scale_rig` scalaire, (2) brisure de symetrie `S_3` par `c_illum_rig` MARTINE dans Q14 sur Blender, (3) `DG_CREASE=0.045` excluant la poignee courbe de `moka_pot`, (4) micro-relief non lisse 1-anneau + `_elargir_2_anneaux` limite a 1 passe (`range(1)`).

### E003 - Normalisation scalaire `c_scale_rig`, Q14 `S_3`-invariante, plis `0.12`, lissage micro-relief 1-anneau et Q15 2 anneaux

- **Date** : 2026-12-22
- **Commit** : `317679b` (`fdbfca1` integre)
- **Commande** : `uv run --directory methode-spectral-physique --with modal python -u -m spectral_physique.modal_bench --mode fast-dev --run-id E003 --profile xelema --plafond-usd 27.0 --cal-vues 8`
- **Cout Modal `xelema`** : `15.82 $ -> 16.23 $` (`+0.41 $`, relecture `16.33 $`, `10m18s`, `0` conteneur actif).
- **Resultats E003** (`verite_open_count == 0`, `Q16 == 1.0000`) :
  - **Homogenes `K=1/1`, `ARI=1.0000`, `mSym=1.0000` : `5/5`** (`sphere_lamb`, `sphere_spec`, `rock`, `s04_facettes`, `s06b_rugosite_variable`).
  - `s03_croisement` d8 : `orig K=3/3 ARI=0.910 mSym=0.801 F1@1=0.693`, `gains K=3/3 ARI=0.897 |dARI|=0.0134 [OK]`, `noniso3x K=3/3 ARI=0.937 |dARI|=0.0264`, `iso K=2/3 ARI=0.929 |dARI|=0.0186`.
  - `s15_tore_croisement` d4 : `orig K=2/3 ARI=0.707`, `iso K=2/3 ARI=0.707 |dARI|=0.0000 (exact)`, **`gains K=3/3 ARI=0.9818 mSym=0.9851`**, **`noniso3x K=3/3 ARI=0.9851 mSym=0.9886 F1@2=0.830`**.
  - `moka_pot` d8 : `K 10->5`, `ARI 0.196->0.302`, `mIoU=0.571`, `mSym=0.342` (poignee, bouton et valve laiton separes visuellement).
  - `s12_montre` d4 : `K 14->10`, `ARI 0.161->0.270`, `F1@1=0.432`.
  - `s09_relief` d4 : regression `K=3->1`, `ARI 0.538->0.000`.
- **Conclusion** : Jalon Tier 0 homogene atteint (`5/5`). Trois defauts restants : (1) lissage 1-anneau sans terme bilateral `d_rel` + Stage 1B sans ratio `dr_cut/dr_in` ont fusionne `s09_relief`, (2) `ds_cut` mono-arete ecrase par `var_floor=0.55` fusionne `s15 orig/iso cls1/cls3` et `s03 iso cls1`, (3) fausses micro-pentes lambertiennes sur metaux speculaires (`moka_pot` alu `eRel=0.086` vs couvercle/bas `0.000`).

### E004 - Lissage bilateral micro-relief, bande 2-anneaux Q15, attenuation pentes metaux et `recol_delta_rel`

- **Date** : 2026-12-22
- **Commit** : `4ada761` (`b8187fb` integre, reutilisation `--calibration runs/E003/calibration.json`)
- **Cout Modal `xelema`** : `16.24 $ -> 16.59 $` (`+0.35 $` Fast Dev Gate, `6m38s`) + `16.67 $ -> 16.75 $` (`+0.07 $` 4 scenes `s10/s11/s13/s14`, `12m16s`), `0` conteneur actif.
- **Resultats Fast Dev Gate E004** (`verite_open_count == 0`, `Q16 == 1.0000`, `recol_delta_rel` actif) :
  - **Homogenes `K=1/1`, `ARI=1.0000`, `mSym=1.0000` : `5/5`** (`rock`, `sphere_lamb`, `sphere_spec`, `s04`, `s06b`).
  - **`s15_tore_croisement` d4 `exr_v1` : `4/4 [OK]`** (`orig K=3/3 ARI=0.9783 mSym=0.9822`, `iso |dARI|=0.0004`, `gains |dARI|=0.0035`, `noniso3x ARI=0.9848 |dARI|=0.0065`).
  - `s03_croisement` d8 `exr_v1` : `orig/iso K=2/3 ARI=0.9289 (|dARI|=0.0000)`, `gains K=3/3 ARI=0.8969 (|dARI|=0.0320)`, `noniso3x K=3/3 ARI=0.9369 (|dARI|=0.0079)`.
  - Multi (5) : **`ARI 0.438 -> 0.592`**, **`mSym 0.379 -> 0.501`**, `mIoU=0.578`, `F1@2=0.493`.
- **Resultats `s09..s15` 7/7 `d4 V=8 p0`** (vs baseline CPU `ajustement-physique 0.496 / 0.171 / K=0/7`) :
  - Moyenne : `ARI=0.374`, `mIoU=0.418`, **`mSym=0.332` (1,94x baseline)**, `F1@1=0.395`, `F1@2=0.495`, **`K exact=2/7` (meilleur des 6 methodes)**.
  - Detail : `s09=0.494 (K3/4)`, `s10=0.299 (K8/6, F1@1=0.518)`, `s11=0.081 (K7/4 vs K=62)`, `s12=0.269 (K9/4 vs K=57)`, `s13=0.175 (K8/3 vs K=35)`, `s14=0.320 (K4/4)`, `s15=0.978 (K3/3)`.
- **Conclusion** : La formule `sqrt(va+vb+0.55+0.35*(ma+mb)^2)` + `d_rms` seul sans `se_b` ecrasait `sep_lamb_spec` a `0.3479` (~7x trop faible), fusionnant les deux plastiques noirs de `s14` et `cls1` de `s03`, tandis que le manque de ponderation `cov_w` sur `d_rel` fragmentait `s13` (bois 90 deg) et `moka_pot` (`K=5/3`).

### E005 - Vraie distance Weber-Fechner `min(ma, mb)` + significativite `se_b` + `d_rel` pondere par couverture diffuse

- **Date** : 2026-12-22
- **Commit** : `d958630` (`e00025b` integre)
- **Commande** : `uv run --directory methode-spectral-physique --with modal python -u -m spectral_physique.modal_bench --mode fast-dev --run-id E005 --profile xelema --plafond-usd 27.0 --cal-vues 8` (plus 4 scenes `s10/s11/s13/s14` avec `--calibration runs/E005/calibration.json`)
- **Cout Modal `xelema`** : `16.72 $ -> 17.34 $` (`+0.62 $` Fast Dev Gate, `11m30s`) + `+0.12 $` (`s10/s11/s13/s14`, `9m48s`), `0` conteneur actif, marge restante `9.66 $`.
- **Calibration hors banc E005** : `c_scale_rig=6.4836`, `c_illum_rig=[1.1673, 1.0022, 0.8305]`, `d_null_max=0.1385`, **`sep_lamb_spec=0.7528`** (>2x E003/E004), `tau_merge=0.55`, `sigma_floor=0.1375`.
- **Resultats Fast Dev Gate E005** (`verite_open_count == 0`, `Q16 == 1.0000`) :
  - **Homogenes `K=1/1`, `ARI=1.0000`, `mSym=1.0000` : `5/5`** (`rock`, `sphere_lamb`, `sphere_spec`, `s04`, `s06b`).
  - Multi (5) : `ARI=0.579`, **`mIoU=0.619`**, **`mSym=0.563`**, **`F1@1=0.410`**, `K exact=2/5`.
  - `s03_croisement` d8 `exr_v1` : **4/4 `K=3/3`** (`orig=0.9129`, `iso=0.8807 |dARI|=0.0322`, `gains=0.8731 |dARI|=0.0398`, `noniso3x=0.9537 |dARI|=0.0408`).
  - `s15_tore_croisement` d4 `exr_v1` : `orig K=3/3 ARI=0.9774 mSym=0.9820`, `iso |dARI|=0.0000 [OK]`, `gains |dARI|=0.0042 [OK]`, `noniso3x K=4/3 ARI=0.6913` (1 sous-arc bleu bas).
  - `moka_pot` d8 : `K=4/3`, `ARI=0.138`, `mIoU=0.479`, `mSym=0.359` (`laiton=0.521`, `alu=0.652`, `plast=0.265`).
- **Resultats `s09..s15` 7/7 `d4 V=8 p0`** (0 NN, 0 VFM, 0 GPU, 100 % P8) :
  - **Moyenne** : **`ARI=0.565`**, **`ARI min=0.226` (#1 toutes methodes)**, **`mIoU=0.520`**, **`mSym=0.465`**, `F1@1=0.397`, `F1@2=0.506`, **`K exact=2/7` (#1 toutes methodes)**.
  - Bat `ajustement-physique` (`0.496 / 0.171`, `+0.069 / +0.294`), `dino-microrelief` (`0.515 / 0.253`, `+0.050 / +0.212`), `hybride-unifie` (`0.526` ARI, `+0.039`). Seul `reseau-regions` (GNN entraine GPU) est devant en ARI (`0.596`), mais derriere en `mSym` (`0.355` vs `0.465`), `ARI min` (`0.073` vs `0.226`) et `K exact` (`1/7` vs `2/7`).
  - Detail : `s09=0.501 (K2/4)`, **`s10=0.470 (K6/6 exact)`**, **`s11=0.226 (K3/4 vs K=62, #1!)`**, `s12=0.365 (K7/4 vs K=57)`, **`s13=0.765 (K4/3, mIoU=0.875)`**, **`s14=0.654 (K3/4)`**, **`s15=0.977 (K3/3)`**.
- **Conclusion** : Jalon de survie atteint et pousse sur `origin/methode/spectral-physique`. Restent pour E006 + Full Gate : (1) `s15 noniso3x` (1 arc bleu), `s03 exr_v1 |dARI| <= 0.015`, (2) `moka_pot` (`K=4/3 -> 3/3`), (3) booster `s09`/`s10`/`s11`/`s12`/`s13`/`s14` vers Tier 1 (`ARI >= 0.72, mSym >= 0.62`), (4) `banc_poses`, `V=1`, `sneakers`, Tier 2 (`lego` PNG, verre p24) et ablation.

### E006 - Tests A/B cibles sur les ecarts residuels d'E005 (fast-fail)

- **Date** : 2026-12-22
- **Commit de base** : `d958630` (code E005 inchange apres revert propre des 3 pistes).
- **Execution** : locale uniquement (`MATERIALS_SEG_DATA=D:\materials-seg-data`, 4 threads, `GARDE_VERITE` actif, `verite_open_count == 0`, 0 $ Modal).
- **Hypotheses et resultats A/B** :
  1. `NV_RIM_MIN` (`0,28` vs `0,34` vs `0,36`, 15 cas) : **rejete**. Le cluster supplementaire `c4` de `s15 noniso3x` (`337` regions, `GT2=100 %`) est un arc sombre (`nv q10/50/90 = [0,39, 0,47, 0,57]`), pas une couronne rasante. Passer a `0,34` remonte `s15 noniso3x` (`0,691 -> 0,948`) mais casse `s03 gains` (`3/3 -> 2/3, 0,815`) et `s15 orig` (`3/3 -> 4/3, 0,850`).
  2. Amortissement speculaire lisse `spec_damp = 1 / (1 + (g_ref / 0,85)^2)` sur `d_rel` (`min` vs `max`, 9 cas) : **rejete**. `damp=max` fait monter `moka_pot` (`0,138 -> 0,524`, `alu=0,88`, `plast=0,51`) et `s13` (`0,775 -> 0,795`), mais effondre `s14` (`0,653 -> 0,030`) et `s15` (`0,977 -> 0,711`).
  3. Renforcement `d_rsp` O(2) pour `s09_relief` `cls4` : **rejete** (fast-fail). Mesure entre `GT1` et `GT4` : `d_re=0,016`, `d_rsp=0,087`, `d_o2=0,045`, mais `d_spec=0,900 >> tau_merge(0,55)`. La fusion se produit en Etape 1B, pas a cause d'un `d_rsp` trop faible.
- **Conclusion** : Conservation d'E005 (`d958630`) comme champion pour le Full Gate E007 et les ablations.

### E007 - Full Gate complet (168 taches) et diagnostics Tier 2

- **Date** : 2026-12-22
- **Commit** : `e8b7f48` (code algorithme identique a `d958630`, ajout sous-agregats Tier 1, reprise `--reprendre`, dashboard compact et drapeaux d'ablation).
- **Commandes exactes** :
  - Modal CPU `xelema` (140+ taches, 20 caches E005 repris via `--reprendre`) : `uv run --with modal python -m spectral_physique.modal_bench --mode full --run-id E007 --profile xelema --plafond-usd 27.0 --calibration runs/E007/calibration.json --reprendre --sortie runs`
  - Repli local hors ligne apres coupure DNS Windows sur les 8 dernieres taches (`s05_rock p40`, `s09/s10/s15 V=1`, `s14 p24`, `sneakers d4`, `lego d8/d4`, 4 threads, `GARDE_VERITE` actif) via script scratch `run_e007_remaining_local.py`.
  - Notation locale des 168 taches : `uv run python -m spectral_physique.modal_bench --mode full --run-id E007 --noter-seulement --sortie runs`
- **Cout Modal `xelema`** : `17,26 $ -> 19,01 $` (`+1,75 $`, 0 conteneur residuel).
- **Invariants Tier 0** (`verite_open_count_max == 0`, `couverture_q16_min == 1,0000`, 0 objet ferme, 0 NN, 0 VFM, 0 GPU, 100 % P8) :
  - Homogenes Tier 0 (`rock`, `sphere_lambertian`, `sphere_specular`, `s04_facettes`, `s06b_rugosite_variable`) : **`5/5 K=1/1` (`ARI=1,0000`, `mSym=1,0000`)**.
  - Homogenes globaux (`V=8` et `V=1`) : **`45/50 K=1/1`**.
  - `exr_v1` `s03_croisement` (`d8 V=8 p0`) : `4/4 K=3/3` (`orig=0,9129`, `iso=0,8807 |dARI|=0,0322`, `gains=0,8731 |dARI|=0,0398`, `noniso3x=0,9537 |dARI|=0,0408`). Non valide au seuil strict `0,015`.
  - `exr_v1` `s15_tore_croisement` (`d4 V=8 p0`) : `orig=0,9774 K=3/3`, **`iso |dARI|=0,0000 [OK]`**, **`gains |dARI|=0,0042 [OK]`**, `noniso3x K=4/3 ARI=0,6913 |dARI|=0,2861`. Non valide sur `noniso3x`.
- **Resultats Tier 1 (honnetement compares aux cibles)** :
  - `moka_pot` `d8 V=8` (7 poses `0..60`, cible `ARI >= 0,92, mSym >= 0,90, K=3/3`) : `ARI=0,1218`, `mIoU=0,4774`, `mSym=0,3030`, `F1@1=0,1677`, `K exact=0/7` (`p0=0,138 K=4/3`, `p10=-0,019`, `p20=0,083`, `p30=0,187`, `p40=-0,037`, `p50=0,226`, `p60=0,275 K=3/2`). **Non atteint.**
  - `banc_poses` `d8 V=8` (7 poses, 43 cas : 42 multi + `s06a p0`, cible `ARI >= 0,88, mSym >= 0,85, >= 39/43 K exacts`) : `ARI=0,5785`, `mIoU=0,7342`, `mSym=0,7056`, `F1@1=0,5360`, `F1@2=0,5842`, `K exact=25/42` multi. Detail par scene : `s02a=0,824 / mSym=0,891 (K=6/7)`, `s02b=0,675 / 0,804 (K=5/7)`, `s03=0,642 / 0,698 (K=3/7)`, `s02c=0,568 / 0,716 (K=6/7)`, `s01=0,491 / 0,727 (K=4/7)`, `s06a=0,537 / 0,529 (K=0/1)`, `s07=0,339 / 0,465 (K=2/7)`. Temoins homogenes : `22/24 K=1/1`. **Non atteint.**
  - `banc_poses` `d8 V=1` (cible `ARI >= 0,65`) : `ARI=0,1165`, `mSym=0,4503`, `K exact=8/42`, temoins `21/24 K=1/1`. **Non atteint.**
  - `s09..s15` `d4 V=8 p0` (7/7, cible `ARI >= 0,72, mSym >= 0,62`) : **`ARI=0,5655`** (`min=0,2255`), `mIoU=0,5195`, **`mSym=0,4649`**, `F1@1=0,3972`, `F1@2=0,5057`, **`K exact=2/7`**. Bat la baseline CPU `ajustement-physique` (`0,496 / 0,171 / K=0/7`) de `+0,069` ARI et `+0,294` mSym. Detail : `s09=0,501 (K2/4)`, `s10=0,470 (K6/6)`, `s11=0,226 (K3/4)`, `s12=0,365 (K7/4)`, `s13=0,765 (K4/3)`, `s14=0,654 (K3/4)`, `s15=0,977 (K3/3)`. **Plancher `s15 >= 0,92` atteint, cible moyenne non atteinte.**
  - `s09..s15` `d4 V=1 p0` (7/7, cible `ARI >= 0,50`) : `ARI=0,3246`, `mIoU=0,3803`, `mSym=0,3586`, `F1@1=0,3745`, `F1@2=0,4620`, `K exact=3/7` (`s09=0,459 K4/4`, `s10=0,448 K5/6`, `s11=0,169 K4/4`, `s12=0,100 K4/4`, `s13=0,468 K4/3`, `s14=0,064 K2/4`, `s15=0,565 K2/3`). **Non atteint.**
  - `sneakers` `d4 V=8 p0` (cible `ARI >= 0,45`) : `K=9/15`, `ARI=0,2355`, `mIoU=0,1300`, `mSym=0,1300`, `F1@1=0,3227`, `F1@2=0,4288`. **Non atteint.**
- **Diagnostics Tier 2 (inspectes visuellement sur PNG)** :
  - `lego` (`d8` et `d4`, `V=8 p0`) : `d8 K=4/2 ARI=-0,0286 mIoU=0,3112`, `d4 K=7/2 ARI=0,0736 mIoU=0,5649`. Sur les planches PNG (`lego_diagnostic_d8_d4.png`), le mur opaque multicolore vertical fusionne en **un seul groupe rouge** (conforme P1) sur `d8` et `d4`. Les splits residuels viennent des picots/faces horizontales et de la vitre transparente.
  - Verre pose 24 (`materiau.png` vs `materiau_sous_verre.png`) : `s11` `0,313` vs `0,315` (`dARI=+0,0018, dmSym=+0,0674`), `s12` `0,409` vs `0,408` (`dARI=-0,0009, dmSym=+0,0135`), `s14` `0,114` vs `0,096` (`dARI=-0,0181, dmSym=-0,0619`).
- **Conclusion** : Methode unifiee CPU 0-NN 100 % P8 validee bout en bout (`verite_open_count == 0`, `Q16 = 100 %`, `5/5` homogenes Tier 0, nette hausse vs baseline CPU `ajustement-physique` sur `s09..s15`). Les cibles strictes Tier 0 `exr_v1 <= 0,015` (sur `s03` et `s15 noniso3x`) et Tier 1 restent partiellement ouvertes et documentees sans embellissement.

### E007_ablation - Ablations scientifiques des 3 piliers (21 taches Modal CPU)

- **Date** : 2026-12-22
- **Commit** : `e8b7f48`
- **Commande** : `uv run --with modal python -m spectral_physique.modal_bench --mode ablation --run-id E007_ablation --profile xelema --plafond-usd 27.0 --calibration runs/E007/calibration.json --reprendre --sortie runs`
- **Cout Modal `xelema`** : `19,01 $ -> 19,47 $` (`+0,46 $`, relecture finale `19,54 $ / 27,00 $`, `0` conteneur actif, marge restante `7,46 $`).
- **Resultats V=8 (6 scenes multi + temoin `s06b`)** (`verite_open_count == 0`, `Q16 == 1,0000`) :

| Scene | Complet `V=8` | `sans_relief` | `sans_q15_1b` |
|---|---|---|---|
| `s09_relief` | `K=2/4 ARI=0,5012 mSym=0,4010` | `K=1/4 ARI=0,0000 mSym=0,1253` | `K=4/4 ARI=0,6879 mSym=0,5825` |
| `s12_montre` | `K=7/4 ARI=0,3647 mSym=0,2182` | `K=6/4 ARI=0,3102 mSym=0,2477` | `K=8/4 ARI=0,3350 mSym=0,1657` |
| `s13_moulin_cafe` | `K=4/3 ARI=0,7652 mSym=0,6559` | `K=4/3 ARI=0,7619 mSym=0,6697` | `K=4/3 ARI=0,7436 mSym=0,6130` |
| `s15_tore_croisement` | `K=3/3 ARI=0,9774 mSym=0,9820` | `K=2/3 ARI=0,7136 mSym=0,5136` | `K=5/3 ARI=0,8098 mSym=0,5138` |
| `s03_croisement` | `K=3/3 ARI=0,9129 mSym=0,8521` | `K=3/3 ARI=0,8665 mSym=0,8930` | `K=3/3 ARI=0,8601 mSym=0,8353` |
| `s06b_rugosite_variable` | `K=1/1 ARI=1,0000 mSym=1,0000` | `K=1/1 ARI=1,0000 mSym=1,0000` | `K=2/1 ARI=0,0000 mSym=0,4108` |
| `moka_pot` | `K=4/3 ARI=0,1383 mSym=0,3594` | `K=4/3 ARI=-0,0899 mSym=0,3372` | `K=5/3 ARI=-0,0827 mSym=0,2365` |
| **Moyenne 6 multi** | **`ARI=0,6099 mSym=0,5781 K=2/6`** | `ARI=0,4270 mSym=0,4644 K=1/6` | `ARI=0,5590 mSym=0,4911 K=2/6` |

- **Resultats V=1 (Dirichlet harmonique vs plus proche ancre 3D)** :
  - Moyenne 6 multi : `v1_dirichlet` **`ARI=0,2638, mSym=0,3442, K=2/6`** vs `v1_nn3d` `ARI=0,2580, mSym=0,3386, K=2/6` (gain net sur `5/6` scenes : `s09 +0,032`, `s13 +0,042`, `s15 +0,005`, `moka +0,002`, `s03` egal, `s12 -0,046`).
- **Conclusion** : Les trois piliers contribuent positivement en moyenne (`+0,183` ARI pour le micro-relief 2,5D O(2), `+0,051` ARI et `s06b K=1/1` pour Q15 Etape 1B, `+0,006` ARI pour Dirichlet V=1). Le seul contre-exemple `s09` sous `sans_q15_1b` (`0,501 -> 0,688`) confirme le diagnostic d'E006.

## Journal

### 2026-12-22 - coordinateur - `methode/spectral-physique`
- Fait : creation de la branche `methode/spectral-physique` depuis `main` (`1c22e9c`), creation du squelette `methode-spectral-physique/` (`pyproject.toml`, `README.md`, `TRACKER.md`, `src/spectral_physique/{__init__,types,garde}.py`, `tests/test_garde.py`).
- Verification Modal `xelema` : `credits = -14.08`, 0 conteneur actif.
- Reste : veille biblio et synthese des branches `origin/*`, plomberie OpenEXR/`embreex` + Volume Modal CPU `xelema`, implementation des 3 percees mathematiques, tests et Fast Dev Gate E001.

### 2026-12-22 - coordinateur et swarm - `methode/spectral-physique` (cloture E006-E007)
- Fait : executions E001 a E005 puis E006 (3 pistes testees en A/B local et rejetees par fast-fail, conservation d'E005 `d958630`). Integration des sous-agregats Tier 1, reprise `--reprendre`, dashboard compact et drapeaux d'ablation (`61c67d3`, `e8b7f48`). Execution complete d'E007 (168 taches, dont 8 en repli local apres coupure DNS Windows) et `E007_ablation` (21 taches Modal CPU `xelema`). Inspection visuelle de toutes les planches PNG (`DASHBOARD`, `moka_pot p0/p20`, `s09..s15`, `s03`/`s15 exr_v1`, `sneakers`, `lego d8/d4`, verre `p24`). Verification `donnees pytest` (`38/38`), `methode-spectral-physique pytest` (`49/49` avec relance isolee de `test_performance_solveur_e002_3000_regions` au calme), `BAD_IMPORTS: []`, `spectral_physique_vulcan.sbatch` LF strict (`CR=0, LF=73`), `modal container list --profile xelema` (`0` actif), cout final `xelema` **`19,54 $ / 27,00 $`** (cout total mission `5,46 $`).
- Reste : travaux futurs hors mission (verrouiller `s03`/`s15 noniso3x exr_v1 <= 0,015`, separer le couvercle et le creux sombre d'alu de la poignee sur `moka_pot`, et affiner le compromis Etape 1B sur `s09 cls4`).

## Prochaines etapes

1. Ouvrir une pull request de `methode/spectral-physique` vers `main` uniquement apres validation du groupe (ne jamais pousser sur `main` directement).
2. Cibler la garde d'Etape 1B pour eviter la fusion `s09 cls4` sans degrader `s06b K=1/1` ni `s15 K=3/3`.
3. Etudier la separation alu brosse / couvercle brillant / creux sombre / poignee plastique sur `moka_pot` sans degrader `s14` ni `s15`.
4. Investiguer `s15 noniso3x` (arc sombre de GT2) et `s03 exr_v1` pour passer sous `|dARI| <= 0,015`.
5. Lancer un test de bout en bout sur Vulcan CPU via `cluster/spectral_physique_vulcan.sbatch`.
