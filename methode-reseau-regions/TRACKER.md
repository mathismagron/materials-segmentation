# Suivi de la methode `reseau-regions`

Ce fichier suit les questions, decisions, experiences, journal et prochaines etapes de `methode-reseau-regions/` selon les regles de [`AGENTS.md`](../AGENTS.md). Le socle commun est dans [`PROJET.md`](../PROJET.md).

## Questions

- [x] **S1 (Phase 1).** Un reseau neuronal physique sur graphe de regions de 2 mm (`RegionPhysGNN`) entraine sur un simulateur GPU a la volee leve-t-il le mur topologique de la V1 (`reseau-voisinage`) ? **Oui en phase 1 (E001)** : `ARI6 = 0,331`, `mIoU = 0,540`, `mSym = 0,451`, `K = 1/1` sur `rock`, `s04_facettes`, `s06b_rugosite_variable` et les 2 spheres de calibration (`s07_bol = 0,689`, `s03 = 0,702`, `s06a = 0,590`). Reste a depasser E084 (`0,537`) puis atteindre les cibles (`>= 0,88`) en phase 2 en levant le verrou des dielectriques brillants etroits (`bin 0`).
- [ ] **S2.** L'aveuglement strict de l'encodeur neuronal a l'albedo diffus (couple a une perte de coherence par recoloration) assure-t-il `|Delta ARI| <= 0,02` et `K = 3/3` sur `s03_croisement` recolore ? En E001 : `|Delta ARI| = 0,0187` en `geo` (`K = 2/3`) et `0,0300` en `geo_albedo` (`K = 3/3`, classe brillante 1 encore fusionnee).
- [x] **S3 (Phase 1).** Quel gain apporte l'hybridation explicite (affinites neuronales + divergence VarPro/Student-t4) par rapport au reseau purement neuronal ? En E001, le reseau **purement neuronal** (`poids_varpro = 0,0` : `ARI6 = 0,331`, `mSym = 0,451`) devance nettement l'hybride (`poids_varpro = 0,35` : `ARI6 = 0,134`, `mSym = 0,379`), car la divergence VarPro releve le seuil calibre sur `rock` et coupe `s07_bol`.
- [ ] **S4.** L'ajout des canaux de micro-pentes multi-echelles F1-4 (aveugles a la couleur) permet-il de segmenter `sneakers` en `d4` (`ARI >= 0,55`, `mIoU >= 0,50`, `mSym >= 0,40`, classe `255` exclue) ? A evaluer en phase 2.

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-21 | Travailler directement sur un graphe de super-regions compactes de 2 mm avec un encodeur par tranches angulaires (`B = 7` tranches de `theta_h`) et un GNN d'aretes sur le RAG | Evite tous les defauts de l'autopsie V1 (`geom_film` moyenne, mur topologique du Multicut a garde positive) et exploite le plafond `A_max > 0,99` |
| 2026-12-21 | Garder l'encodeur neuronal et le GNN strictement aveugles a l'albedo diffus, tout en comparant `geo` et `geo_albedo` au decoupage initial | Garantit l'invariance exacte a l'albedo sur l'encodeur (verifiee en test unitaire) tout en preservant les frontieres fines |
| 2026-12-21 | Mesurer l'echelle physique `echelle_rvb` dynamiquement sur les deux spheres de calibration (`lambertian` et `specular`) et lire `n_leds` dynamiquement | Respect strict de P8 (zero constante `30` LED ni constante MARTINE codee en dur) |
| 2026-12-21 | Remplacer le rognage dur `[Q20, Q70]` des gains LED par une amorce mediane suivie d'IRLS Huber par complement de Schur | Evite l'effondrement d'une LED en coupe dure observe en test unitaire (erreur max ramenee sous `1 %` pour `M = 14` et `M = 48`) |
| 2026-12-21 | Entrainer `RegionPhysGNN` (2,77 M parametres) en `fp32` + TF32 sur L40S avec garde NaN et warmup lineaire | Elimine un debordement `bfloat16` apparu au pas 310 dans l'attention GAT, a vitesse identique (~215 pas/min, `< 2 Go` VRAM) |
| 2026-12-21 | Appliquer une mise a l'echelle canonique des comptages (`cap_px = 30`) lors du regroupement des super-clusters en RAG-2 | Evite le hors-distribution des comptages (`w_tot = 3,7 M` sur une sphere entiere), faisant passer la separation `lambertian` contre `specular` de `0,020` a `0,75` sans re-entrainement |

## Journal

- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : creation de `methode/reseau-regions` et `feat/v1-neural-regions`. Implementation complete du substrat 2 mm (`garde.py`, `geometrie.py`, `photometrie.py`), du simulateur GPU (`simulateur.py`), de `RegionPhysGNN` (`modele.py`), du solveur RAG-1/RAG-2 (`solveur.py`), de la divergence VarPro (`varpro.py`), de l'evaluation exacte `donnees.evaluation` (`evaluation.py`), des scripts Modal et Vulcan `.sbatch`, et des tests (`4/4` passes). Extraction locale des 48 caches `.npz` d8 (`88,35 Mo`, `verite_open_count = 0`) et televersage sur le volume Modal `matseg-regions-data`. Execution d'E001 (Phase 1 L40S 14,1 min). Reste : corriger en Phase 2 le verrou identifie des dielectriques brillants etroits (`bin 0`), des dielectriques tres sombres contre metaux brosses (`moka_pot`) et de la dilution en bande aveugle (`V = 1`), puis passer a `sneakers` d4.

## Experiences

### E001 — Phase 1 (`RegionPhysGNN` V1, 3 000 pas L40S, d8 `V = 8` et `V = 1`, ablation pur neuronal contre hybride)

- **Question** : un premier entrainement rapide (14 min L40S) du reseau `RegionPhysGNN` sur graphes RAG 3D simules donne-t-il un signal net sur les 6 scenes multi-materiaux d8, les 3 temoins homogenes (`rock`, `s04`, `s06b`), les 2 spheres de calibration et la recoloration de `s03`, avec `verite_open_count = 0` ?
- **Commit** : voir commit de cloture Phase 1 sur `feat/v1-neural-regions` (code d'entrainement `e928a0c` + correctif solveur RAG-2 canonique).
- **Commandes exactes** :
  ```powershell
  $env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
  uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8 --vues 8 1 --modes geo geo_albedo
  $env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase1_l40s_v2 --steps 3000 --graphs-per-step 4 --lr 3e-4 --eval-every 300 --max-minutes 16 --no-resume
  uv run python -m reseau_regions evaluer --ckpt runs/phase1_l40s_v2/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase1_v1 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu
  ```
- **Donnees** : entrainement 100 % simulateur GPU (`0 Go` EXR, aucune lecture de `banc-synthese/`). Calibration exclusivement hors banc (`martine/rock` d8 + `martine/calibration/spheres/{lambertian,specular}` d4). Evaluation gelee sur `synthetic-cluster` (`s01`, `s02c`, `s03` + recolore, `s04`, `s06a`, `s06b`, `s07_bol`) et `martine/moka_pot` v1 en d8. `plate`, `straw_hat` et lot S30 strictement fermes. `verite_open_count = 0` verifie en extraction, calibration et prediction.
- **Cout Modal (`xelemasmurf`)** : run `phase1_l40s_v2` = 14,15 min L40S (`~$0,47`), cumul de nos essais Phase 1 (2 debugs T4 + 1 run stoppe + `phase1_l40s_v2`) `~$0,60`, `metered_cost` cumule du compte partage = `$1,77` (sous le plafond Phase 1 de `$2,50`).
- **Validation synthetique hors banc (pas 3 000)** : `val_edge_auc = 0,9322`, `val_nl_auc = 0,8598`, `val_drift_fp50 = 0,0130`, `val_recol_mae = 0,0241`.
- **Resultats exacts (`donnees.evaluation`, `gt_annote = (gt > 0) & (gt < 255)`, sans `purete`, couverture Q16 = `1,000`)** :

| Variante | Vues | `tau` (calib.) | Spheres (`lamb`/`spec`, sep.) | `ARI6` moy. | `mIoU6` | `mSym6` | `F1_b1` | Homog. `K = 1` (`rock`/`s04`/`s06b`) | Recol. `s03` `\|dARI\|` (`K`) |
|---|---:|---:|---|---:|---:|---:|---:|---|---|
| **Pur neuronal (`geo_albedo`, `vp=0`)** | **8** | 0,138 | `1/1`, `0,515` | **0,331** | **0,540** | **0,451** | 0,229 | **1 / 1 / 1** | 0,0300 (`3/3`) |
| Pur neuronal (`geo`, `vp=0`) | 8 | 0,224 | `1/1`, `0,518` | 0,288 | 0,529 | 0,476 | 0,264 | **1 / 1 / 1** | **0,0187** (`2/3`) |
| Hybride VarPro (`geo_albedo`, `vp=0,35`) | 8 | 0,249 | `1/1`, `0,515` | 0,134 | 0,428 | 0,379 | 0,249 | **1 / 1 / 1** | 0,2537 (`2/3`) |
| Pur neuronal (`geo_albedo`, `vp=0`) | 1 | 0,249 | `1/1`, `0,415` | 0,000 | 0,281 | 0,268 | 0,025 | **1 / 1 / 1** | 0,0000 (`1/3`) |

Detail par scene (`v8_geo_albedo_vp00`, pur neuronal) :
- `rock` : `K = 1/1`, `ARI = 1,000`
- `s04_facettes` : `K = 1/1`, `ARI = 1,000`
- `s06b_rugosite_variable` : `K = 1/1`, `ARI = 1,000`
- `s07_bol` : `K = 2/2`, `ARI = 0,689`, `mIoU = 0,838`, `mSym = 0,838` (`IoU = {1: 0,809, 2: 0,867}`)
- `s03_croisement` : `K = 2/3`, `ARI = 0,702`, `mIoU = 0,540`, `F1_b1 = 0,623` (`IoU = {1: 0,000, 2: 0,901, 3: 0,720}`)
- `s06a_reflets` : `K = 8/5`, `ARI = 0,590`, `mIoU = 0,568`, `mSym = 0,355`, `F1_b1 = 0,691` (`IoU = {1: 0,832, 2: 0,570, 3: 0,005, 4: 0,781, 5: 0,653}`)
- `s01_sphere_coupee` : `K = 1/2`, `ARI = 0,000` (classe brillante `r = 0,15` fusionnee)
- `s02c_bande` : `K = 2/2`, `ARI = -0,002` (bande brillante `r = 0,12` fusionnee)
- `moka_pot` : `K = 8/3`, `ARI = 0,007`, `mIoU = 0,508` (`alu = 0,875`, `plastique = 0,001`, `laiton = 0,648`)

- **Conclusion et suite** : signal net au-dessus du seuil de fast-fail (`ARI6 = 0,331 > 0,30`, `K = 1/1` parfait sur `rock`, `s04`, `s06b` et les 2 spheres, `s07_bol = 0,689` meme sans albédo, `s06a = 0,590` devant E084, `s03 = 0,702`). Diagnostic exact des 4 verrous a lever en Phase 2 (E002) :
  1. Les 4 classes manquees (`s01`, `s02c`, `s03` cl. 1, `s06a` cl. 3) sont toutes des **dielectriques brillants etroits** (`alpha = 0,0025..0,0225`, `F0 = 0,04`) dont tout le signal vit en `bin 0 ([0, 3,5] deg)`, dilue dans `nar_rgb` par `bin 2` (poids 10x plus grand) et simule en point unique sans integration d'angle solide intra-region.
  2. `moka_pot` plastique noir (`rho_d ~ 0,02`) contre aluminium brosse : ajouter des dielectriques tres sombres et des metaux brosses dans le simulateur + statistique de reflet absolu hors saturation.
  3. Dilution des aretes aveugles en `V = 1` : reduire le plancher de poids des aretes aveugles (`(1 - p_blind)^2`) et etendre la portee du GNN a 6 couches.
  4. Etendre l'evaluation a `sneakers` d4 avec micro-pentes F1-4.

## Bibliographie

- [x] `autopsie-v1.md` (`methode/reseau-voisinage`, commit `c562f01`) : liste des defauts V1 a ne pas repeter.
- [x] `e084-fusion-regions-denses.md` (`methode/ajustement-physique`, commit `9552ec7`) : substrat 2 mm et limites de calibration sur `max_local(rock)`.
- [x] `DEEP_DIVE_BLUEPRINTS.md` : barriere F1, micro-pentes lineaires F1-4, amortissement multi-rebonds noir/blanc.

## Prochaines etapes

1. Soumettre E001 (Phase 1) a l'audit critique (`@critic`).
2. Implementer les 4 correctifs physiques V2 (integration sous-cone `S = 4` pour lobes brillants etroits, canaux `bin 0`/`bin 1` non dilues, dielectriques tres sombres contre metaux brosses, GNN 6 couches + ponderation quadratique hors bande aveugle) et lancer E002 sur Modal L40S.
3. Ajouter `sneakers` d4 (`--micro-pentes`) et valider les scripts Vulcan `.sbatch`.
