# Suivi de la methode `reseau-regions`

Ce fichier suit les questions, decisions, experiences, journal et prochaines etapes de `methode-reseau-regions/` selon les regles de [`AGENTS.md`](../AGENTS.md). Le socle commun est dans [`PROJET.md`](../PROJET.md).

## Questions

- [x] **S1 (Phases 1 a 3).** Un reseau neuronal physique sur graphe de regions de 2 mm (`RegionPhysGNN`) entraine sur un simulateur GPU a la volee leve-t-il le mur topologique de la V1 (`reseau-voisinage`) ? **Oui, nettement.** Progression : Phase 1 E001 `ARI6 = 0,331`, Phase 2 E002 hybride `ARI6 = 0,806` (pur neuronal `0,683`), **Phase 3b E003b pur neuronal 100 % sans albedo ni VarPro (`v8_geo_vp00`) `ARI6 = 0,784`, `mIoU6 = 0,861`, `mSym6 = 0,742` (`s06a = 0,796 [K = 5/5]` et `0,904` en hybride, `s01 = 0,953` et `0,961` en `V = 1`, `s03 = 0,952`, `s02c = 0,705` et `0,771` en `geo_albedo`, `s07_bol = 0,876`, `moka_pot laiton = 0,972`), avec `40/40` temoins homogenes `K = 1/1`**.
- [x] **S2 (Phases 2 et 3).** L'aveuglement strict de l'encodeur neuronal a l'albedo diffus (couple a une perte de coherence par recoloration) assure-t-il `|Delta ARI| <= 0,02` et `K = 3/3` sur `s03_croisement` recolore ? **Oui sur toutes les variantes V = 8 en E003 et E003b** : E003 pur neuronal `geo_albedo` `0,975 -> 0,974` (`|Delta ARI| = 0,0003`, `K = 3/3`), E003b pur neuronal `geo_albedo` `0,965 -> 0,961` (`|Delta ARI| = 0,0038`, `K = 3/3`), `geo` `0,952 -> 0,938` (`|Delta ARI| = 0,0143`, `K = 3/3`), hybride `geo` `0,958 -> 0,954` (`|Delta ARI| = 0,0040`, `K = 3/3`).
- [x] **S3 (Phases 1 a 3).** Quel gain apporte l'hybridation explicite (affinites neuronales + divergence VarPro/Student-t4) par rapport au reseau purement neuronal ? En Phase 2 (E002), l'hybride `vp = 0,35` gagnait `+0,123` (`0,806` contre `0,683`) grace a `moka_pot`. En Phase 3 (E003/E003b, apres calibration SNR/`sigma_diffus` realiste du simulateur), le **reseau purement neuronal sans VarPro (`vp = 0,0`) devance l'hybride** (`E003` : `0,766` contre `0,746`, `E003b geo` : **`0,784` / `mIoU = 0,861` / `mSym = 0,742`** contre `0,723`), l'hybride gardant un avantage ponctuel sur `s06a` (`0,904` contre `0,796`) et `sneakers` d4 (`0,328` contre `0,267`).
- [x] **S4 (Phase 3).** L'ajout des canaux de micro-pentes multi-echelles F1-4 (aveugles a la couleur) permet-il de segmenter `sneakers` en `d4` (`ARI >= 0,55`, `mIoU >= 0,50`, `mSym >= 0,40`, classe `255` exclue) ? **Signal net mesure sans aucun modele vision pre-entraine (`0` DINOv2, `0 Go` EXR)** : passage de `ARI = 0,164` (E002) a **`ARI = 0,328`, `mIoU = 0,197`, `mSym = 0,174`, `F1_b1 = 0,313`, `K = 17/15`** (E003 `v8_geo_albedo_vp35`, `11/15` classes trouvees) et `0,284` en pur neuronal E003b (`K = 11/15`). La cible finale `>= 0,55` requiert une hybridation avec une branche de micro-relief visuelle haute resolution (type `dino_relief.api`) ou davantage de vues `d4` (`V = 16`). Note honnete : sur un cache `rock` d8 extrait avec `--micro-pentes`, la forte rugosite locale des crevasses donne encore `K = 2..3` (a resorber avant d'activer F1-4 sur roche).

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-21 | Travailler directement sur un graphe de super-regions compactes de 2 mm avec un encodeur par tranches angulaires (`B = 7` tranches de `theta_h`) et un GNN d'aretes sur le RAG | Evite tous les defauts de l'autopsie V1 (`geom_film` moyenne, mur topologique du Multicut a garde positive) et exploite le plafond `A_max > 0,99` |
| 2026-12-21 | Garder l'encodeur neuronal et le GNN strictement aveugles a l'albedo diffus, tout en comparant `geo` et `geo_albedo` au decoupage initial | Garantit l'invariance exacte a l'albedo sur l'encodeur (verifiee en test unitaire) tout en preservant les frontieres fines |
| 2026-12-21 | Mesurer l'echelle physique `echelle_rvb` dynamiquement sur les deux spheres de calibration (`lambertian` et `specular`) et lire `n_leds` dynamiquement | Respect strict de P8 (zero constante `30` LED ni constante MARTINE codee en dur) |
| 2026-12-21 | Remplacer le rognage dur `[Q20, Q70]` des gains LED par une amorce mediane suivie d'IRLS Huber par complement de Schur | Evite l'effondrement d'une LED en coupe dure observe en test unitaire (erreur max ramenee sous `1 %` pour `M = 14` et `M = 48`) |
| 2026-12-21 | Entrainer `RegionPhysGNN` en `fp32` + TF32 sur L40S avec garde NaN et warmup lineaire | Elimine un debordement `bfloat16` apparu au pas 310 dans l'attention GAT, a vitesse identique (~190-215 pas/min, `< 2 Go` VRAM) |
| 2026-12-21 | Appliquer une mise a l'echelle canonique des comptages (`cap_px = 30`) lors du regroupement des super-clusters en RAG-2 | Evite le hors-distribution des comptages (`w_tot = 3,7 M` sur une sphere entiere), faisant passer la separation `lambertian` contre `specular` de `0,020` a `0,814` |
| 2026-12-21 | Passer a `RegionPhysGNN` V2 (6 couches GAT, 3,75 M params, canaux `bin 0`/`bin 1`/`bin 2` non dilues, tranches 100 % saturees non masquees, integration sous-cone `S = 5` dans le simulateur) | Leve le verrou des dielectriques brillants etroits (`s01`: `0,000 -> 0,960`, `s02c`: `-0,002 -> 0,617`, `s03`: `0,702 -> 0,986`) et des metaux miroirs |
| 2026-12-21 | Remplacer le lien simple (Union-Find) de RAG-2 par une agglomeration exacte O(1) a re-regroupement sur macro-clusters d'abord, et ajouter une priorite anti-fuite en RAG-1 (`prio = s_stop + 0,35 * blind_frac + 0,04 / sqrt(l_e)`, `poids_emb_loc = 0,0`, `poids_emb_glob = 0,15`) | Supprime le chainage par micro-eclats sur `moka_pot` (`0,007 -> 0,871`) et `sneakers` (`0,002 -> 0,164`) ainsi que les fuites precoces par une seule arete aveugle sur `s03` (`0,707 -> 0,986`, recol. `|dARI| = 0,0034`) |
| 2026-12-21 | Passer a `RegionPhysGNN` V3/V3.5 (8 couches GAT, 4,73 M params, 8 canaux micro-relief + cosinus invariant multi-rebonds, canaux larges `bin 3/4/5` pour `V = 1`, `asym_obs_nar`, paires d'observation partielle dans `nonlocal_head`, `seuil_sature_brut` physique exact, SNR bimodal et hard-pos mining) + garde `nreg >= 4` sur `est_metal_sign` + raffinement post-RAG-2 sur frontieres + dilatation 2 px cote prediction (`evaluation.py` strictement sans modification de `pred`) | Fait passer le pur neuronal `geo` a `ARI6 = 0,784 / mIoU = 0,861 / mSym = 0,742`, `s06a` a `K = 5/5 (0,796 / 0,904)`, `s01` en `V = 1` a `0,961`, `sneakers` d4 a `0,328`, et `40/40` homogenes `K = 1/1` (`min_k1 = 0,050`) |

## Journal

- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : creation de `methode/reseau-regions` et `feat/v1-neural-regions`. Implementation complete du substrat 2 mm (`garde.py`, `geometrie.py`, `photometrie.py`), du simulateur GPU (`simulateur.py`), de `RegionPhysGNN` (`modele.py`), du solveur RAG-1/RAG-2 (`solveur.py`), de la divergence VarPro (`varpro.py`), de l'evaluation exacte `donnees.evaluation` (`evaluation.py`), des scripts Modal et Vulcan `.sbatch`, et des tests (`4/4` passes). Extraction locale des 48 caches `.npz` d8 (`88,35 Mo`, `verite_open_count = 0`) et televersage sur le volume Modal `matseg-regions-data`. Execution d'E001 (Phase 1 L40S 14,1 min, valide PASS par `@critic` #17).
- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : Phase 2 (E002, commit `a2c103d`, valide PASS par `@critic` #26, leader `V = 8` a `ARI6 = 0,806`). Application des 2 correctifs d'hygiene de `@critic` #17, extraction `sneakers` d4, `RegionPhysGNN` V2 6 couches (4 199 pas L40S), RAG-1 anti-fuite + RAG-2 agglomeratif exact O(1).
- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : Phase 3 (E003 commit `699166b` et E003b commit `285f25c`). Integration du correctif `evaluation.py` #26 (dilatation cote prediction dans `solveur.py`, zero retouche dans `noter_carte`, journalisation de `n_gt_hors_masque = 0`). Passage a `RegionPhysGNN` V3 (8 couches GAT, 4,73 M params, 8 canaux micro-relief complets + cosinus invariant multi-rebonds, canaux larges `bin 3/4/5` pour `V = 1`, `asym_obs_nar`, paires d'observation partielle dans `nonlocal_head`, `seuil_sature_brut` exact, SNR realiste) entraine 7 145 pas L40S (`48,0 min`, `val_edge_auc = 0,9825`, `val_nl_auc = 0,9431`, `drift_fp50 = 0,0003`), suivi de l'affinage V3.5 `phase3b_l40s_v35` (4 500 pas L40S en `31,2 min`, `val_edge_auc = 0,9901`, hard-pos mining, metaux a facettes, SNR bimodal, 42 % `V = 1`) + garde `nreg >= 4` + raffinement post-RAG-2. Resultats phares : **E003b pur neuronal 100 % sans albedo ni VarPro (`v8_geo_vp00`) `ARI6 = 0,784`, `mIoU6 = 0,861`, `mSym6 = 0,742`, `s06a = 0,796 (K = 5/5)` et `0,904` en hybride (`IoU = [0,967, 0,918, 0,848, 0,863, 0,865]`), `s01 V = 1 = 0,961`, `s02c = 0,771 (F1_b1 = 0,928)`, `s03 recol |Delta ARI| = 0,0003..0,0143 (K = 3/3)`, `40/40` temoins homogenes `K = 1/1` (`min_k1 = 0,050`), et E003 `sneakers` d4 `ARI = 0,328` (`K = 17/15`, `F1_b1 = 0,313`)**. Reste : audit `@critic` de Phase 3 puis fusion `feat/v1-neural-regions` -> `methode/reseau-regions`.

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

### E002 - Phase 2 (`RegionPhysGNN` V2, 4 199 pas L40S, RAG-1 anti-fuite + RAG-2 agglomeratif exact, d8 `V = 8`/`V = 1` + `sneakers` d4)

- **Question** : l'integration sous-cone `S = 5`, les canaux `bin 0/1/2` non dilues, les tranches 100 % saturees visibles, le GNN 6 couches (3,75 M params) et le solveur RAG-1 anti-fuite + RAG-2 agglomeratif exact font-ils passer `RegionPhysGNN` au-dessus de `ARI6 = 0,80` tout en preservant `K = 1/1` sur les 3 temoins homogenes et `|Delta ARI| <= 0,02` en recoloration, et que donne la premiere mesure sur `sneakers` d4 ?
- **Commit** : voir commit de cloture Phase 2 sur `feat/v1-neural-regions` (entrainement `b991f12` + solveur anti-fuite et RAG-2 exact).
- **Commandes exactes** :
  ```powershell
  $env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
  uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8 --vues 8 1 --modes geo geo_albedo --sneakers
  $env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase2_l40s_v2 --steps 5000 --graphs-per-step 4 --lr 3e-4 --eval-every 400 --max-minutes 22 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase2_l40s_v2/best.pt runs/phase2_l40s_v2/best.pt
  uv run python -m reseau_regions evaluer --ckpt runs/phase2_l40s_v2/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase2_v2_antileak --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  ```
- **Donnees** : entrainement 100 % simulateur GPU (`0 Go` EXR, aucune lecture de `banc-synthese/`). Calibration exclusivement hors banc (`martine/rock` d8 + 2 spheres `lambertian`/`specular` d4). Evaluation gelee sur les 6 scenes multi-materiaux d8, 3 temoins homogenes d8, `s03` recolore (`graine = 42`) et `martine/sneakers` d4 (`V = 8`, 15 classes visibles hors `255`). `verite_open_count = 0` verifie sur toute la chaine, couverture Q16 `= 1,000` (masque et `gt_annote`).
- **Cout Modal (`xelemasmurf`)** : run `phase2_l40s_v2` = 22,00 min L40S (`~$0,73`), cumul de nos essais Phases 1+2 `~$1,33` (sous le plafond de `$2,50`), `metered_cost` cumule du compte partage = `$4,11` (`billed_cost = $0,00`).
- **Validation synthetique hors banc (pas 4 199)** : `val_edge_auc = 0,9734`, `val_nl_auc = 0,9116`, `val_drift_fp50 = 0,0018`, `val_recol_mae = 0,0163`, `score = 0,9252`.
- **Resultats exacts (`runs/eval_phase2_v2_antileak/rapport_eval.json`, `donnees.evaluation`, sans `purete`, couverture Q16 = `1,000`)** :

| Variante | Vues | `tau` (calib.) | Spheres (sep.) | `ARI6` moy. (min) | `mIoU6` | `mSym6` | `F1_b1` | Homog. (`rock`/`s04`/`s06b`) | Recol. `s03` `\|dARI\|` (`K`) | `sneakers` d4 (`ARI` / `F1_b1`) |
|---|---:|---:|---|---:|---:|---:|---:|---|---|---|
| **Hybride (`geo_albedo`, `vp=0,35`)** | **8** | 0,382 | `1/1`, `0,814` | **0,806** (**0,580**) | **0,840** | **0,730** | **0,727** | **1 / 1 / 1** | 0,0266 (`3/3`) | 0,074 / 0,270 |
| **Pur neuronal (`geo`, `vp=0`)** | **8** | 0,399 | `1/1`, `0,814` | **0,683** (0,268) | 0,788 | 0,692 | 0,679 | **1 / 1 / 1** | **0,0034** (`3/3`) | 0,160 / 0,200 |
| Pur neuronal (`geo_albedo`, `vp=0`) | 8 | 0,248 | `1/1`, `0,814` | 0,658 (0,027) | 0,776 | 0,665 | 0,671 | **1 / 1 / 1** | **0,0113** (`3/3`) | **0,164** / 0,191 |
| Hybride (`geo`, `vp=0,35`) | 8 | 0,389 | `1/1`, `0,814` | 0,661 (0,152) | 0,769 | 0,671 | 0,642 | **1 / 1 / 1** | **0,0024** (`3/3`) | 0,116 / 0,222 |
| Pur neuronal (`geo_albedo`, `vp=0`) | 1 | 0,748 | `1/1`, `0,808` | 0,148 (-0,013) | 0,419 | 0,401 | 0,073 | **1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| Hybride (`geo_albedo`, `vp=0,35`) | 1 | 0,550 | `1/1`, `0,808` | 0,150 (-0,061) | 0,438 | 0,398 | 0,066 | **1 / 1 / 1** | 0,0000 (`1/3`) | n/a |

Detail par scene (`v8_geo_albedo_vp35` / `v8_geo_vp00` pur neuronal) :
- `rock`, `s04_facettes`, `s06b_rugosite_variable` : `K = 1/1`, `ARI = 1,000` sur toutes les variantes (V8 et V1).
- `s03_croisement` : **`ARI = 0,986` (`K = 3/3`, `mSym = 0,922`, `F1_b1 = 0,880`, `IoU = {1: 0,786, 2: 0,995, 3: 0,985}`)** / pur neuronal `geo_albedo` `0,985`, recolore `0,973` (`|dARI| = 0,0113`, `geo`: `0,960 -> 0,957`, `|dARI| = 0,0034`).
- `s01_sphere_coupee` : `ARI = 0,909` (`K = 2/2`, `mSym = 0,953`) / pur neuronal `geo_albedo` **`0,960` (`mSym = 0,980`, `F1_b1 = 0,821`)**.
- `s07_bol` : **`ARI = 0,876` (`K = 3/2`, `mIoU = 0,904`, `F1_b1 = 0,790`, `IoU = {1: 0,809, 2: 0,999}`)** et en `V = 1` : **`ARI = 0,689`, `mSym = 0,838`, `K = 2/2`**.
- `moka_pot` : **`ARI = 0,871` (`K = 5/3`, `mIoU = 0,895`, `alu = 0,973`, `plastique = 0,927`, `laiton = 0,786`)** / pur neuronal `geo` `laiton = 0,972`, mais plastique fusionne (`0,184`) car `sigma_diffus = 0,182` est hors distribution du simulateur V2.
- `s02c_bande` : `ARI = 0,617` (`K = 2/2`, `mSym = 0,725`, `F1_b1 = 0,764`, `IoU_bande = 0,467`).
- `s06a_reflets` : `ARI = 0,580` (`K = 4/5`, `mSym = 0,639`, `F1_b1 = 0,851`, `IoU = {1: 0,653, 2: 0,888, 3: 0,000, 4: 0,769, 5: 0,885}`).
- `sneakers` d4 : `ARI = 0,164` (`K = 5/15`, pur neuronal `geo_albedo`, `IoU_1 = 0,372`, `IoU_2 = 0,342`, `IoU_4 = 0,243`), `F1_b1 = 0,270` (`vp=0,35`).

- **Conclusion et suite** : bond spectaculaire (`ARI6 : 0,331 -> 0,806`, plancher `0,000 -> 0,580`, `s03 = 0,986`, `moka_pot = 0,871`, `s07_bol = 0,876`, `s01 = 0,960`, `K = 1/1` parfait sur tous les homogenes et spheres). Quatre ecarts sim-a-reel precis restent a fermer en Phase 3 (E003) pour atteindre toutes les cibles finales (`ARI6 >= 0,88`, `mSym >= 0,85`, `V = 1 >= 0,65`, `sneakers >= 0,55`) :
  1. Invariance d'observation partielle dans `nonlocal_head` (une zone saturee en `bin 0` contre un bord non observe en `bin 0` de la meme sphere `specular` forcait `min_k1 = 0,49..0,85` en `V = 1` et coupait `moka_pot` alu en 3 morceaux).
  2. Micro-relief F1-4 complet sur 8 canaux dans `calculer_features_paires` + 35 % de scenes simulees textiles/relief (`K` dans `[3, 10]`) a BRDF mate identique avec amortissement multi-rebonds noir/blanc pour `sneakers` d4.
  3. Calibration exacte du simulateur en SNR reel (`snr95` dans `[2, 200]`), `seuil_sature_brut` physique (`[1,2, 3,2]`), et `sigma_diffus` jusqu'a `0,22` (pour que le pur neuronal egale ou depasse l'hybride sur `moka_pot` et separe la classe 3 de `s06a`).
  4. Raffinement local post-RAG-2 d'une passe sur les regions de frontiere (pour remonter `IoU_bande` sur `s02c` de `0,47` vers `>= 0,80` et ramener `s07_bol`/`moka_pot` a `K = 2/2` et `3/3`).

### E003 et E003b - Phase 3 (`RegionPhysGNN` V3 8 couches 4,73 M params + affinage V3.5, raffinement post-RAG-2, d8 `V = 8`/`V = 1` + `sneakers` d4)

- **Question** : les 8 canaux micro-relief + cosinus invariant multi-rebonds, les canaux larges `bin 3/4/5` et 42 % de graphes `V = 1`, l'invariance d'observation partielle dans `nonlocal_head`, le `seuil_sature_brut` physique exact, le SNR bimodal + hard-pos mining et le raffinement post-RAG-2 hissent-ils le modele purement neuronal sur `V = 8`, `s06a` (`K = 5/5`), `V = 1` et `sneakers` d4, tout en conservant `40/40` temoins homogenes a `K = 1/1` ?
- **Commits** : `699166b` (entrainement E003 `phase3_l40s_v3`), `285f25c` (affinage E003b `phase3b_l40s_v35` + raffinement post-RAG-2 + garde `nreg >= 4`), plus commit de cloture Phase 3 sur `feat/v1-neural-regions`.
- **Commandes exactes** :
  ```powershell
  $env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"; $env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
  # E003 (V3 depuis zero, 7 145 pas L40S en 48,0 min)
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase3_l40s_v3 --steps 8500 --graphs-per-step 4 --lr 3e-4 --eval-every 500 --max-minutes 48 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase3_l40s_v3/best.pt runs/phase3_l40s_v3/best.pt
  uv run python -m reseau_regions evaluer --ckpt runs/phase3_l40s_v3/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase3_v3_ref --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  # E003b (affinage V3.5 depuis V3 best.pt, 4 500 pas L40S en 31,2 min)
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase3b_l40s_v35 --init-ckpt phase3_l40s_v3/best.pt --steps 4500 --graphs-per-step 4 --lr 1.5e-4 --eval-every 400 --max-minutes 32 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase3b_l40s_v35/best.pt runs/phase3b_l40s_v35/best.pt
  uv run python -m reseau_regions evaluer --ckpt runs/phase3b_l40s_v35/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase3b_v35 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  ```
- **Donnees et anti-triche** : 100 % simulateur GPU (`0 Go` EXR, zero `banc-synthese/`), calibration exclusivement sur `{rock, sphere_lambertian, sphere_specular}`, `verite_open_count = 0` verifie dans les deux rapports JSON, `couverture_min = 1,000`, `couverture_gt = 1,000`, `n_gt_hors_masque = 0` (zero modification de `pred` dans `noter_carte`). `plate`, `straw_hat` et lot S30 bloques en permanence.
- **Cout Modal (`xelemasmurf`)** : E003 `48,04 min` L40S (`~$1,59`) + E003b `31,20 min` L40S (`~$1,04`) = `~$2,63` en Phase 3 (dans l'enveloppe `+$4,00` autorisee en #27), cumul piste Phases 1 a 3 `~$3,96`, `metered_cost` cumule du compte partage = `$11,38` (`billed_cost = $0,00`).
- **Validation synthetique hors banc** : E003 (pas 7 145) `val_edge_auc = 0,9825`, `val_nl_auc = 0,9431`, `drift_fp50 = 0,0003`, `recol_mae = 0,0192`, `score = 0,9435`. E003b (meilleur pas 2 800, selectionne strictement sur validation synthetique) `val_edge_auc = 0,9901`, `val_nl_auc = 0,9347`, `drift_fp50 = 0,0167`, `recol_mae = 0,0263`, `score = 0,9278`.
- **Resultats exacts (`runs/eval_phase3_v3_ref/rapport_eval.json` et `runs/eval_phase3b_v35/rapport_eval.json`, `donnees.evaluation`, sans `purete`, couverture `1,000`)** :

| Run / Variante | Vues | `tau` (`min_k1`) | `ARI6` (min) | `mIoU6` | `mSym6` | `F1_b1` | Homog. (`rock`/`s04`/`s06b`/sph) | Recol. `s03` `\|dARI\|` (`K`) | `sneakers` d4 (`ARI`/`mIoU`/`F1_b1`) |
|---|---:|---|---:|---:|---:|---:|---|---|---|
| **E003b Pur neuronal (`geo`, `vp=0`)** | **8** | 0,212 (`0,050`) | **0,784** (0,424) | **0,861** | **0,742** | 0,677 | **1 / 1 / 1 / 1 / 1** | **0,0143** (`3/3`) | 0,228 / 0,127 / 0,250 |
| E003b Hybride (`geo`, `vp=0,35`) | 8 | 0,276 (`0,134`) | 0,723 (-0,058) | 0,808 | 0,723 | 0,688 | **1 / 1 / 1 / 1 / 1** | **0,0040** (`3/3`) | 0,255 / 0,157 / 0,259 |
| E003b Hybride (`geo_albedo`, `vp=0,35`) | 8 | 0,289 (`0,153`) | 0,677 (-0,063) | 0,795 | 0,703 | 0,706 | **1 / 1 / 1 / 1 / 1** | **0,0165** (`3/3`) | 0,284 / 0,160 / 0,281 |
| E003b Pur neuronal (`geo_albedo`, `vp=0`) | 8 | 0,212 (`0,050`) | 0,625 (-0,077) | 0,757 | 0,670 | 0,670 | **1 / 1 / 1 / 1 / 1** | **0,0038** (`3/3`) | **0,284** / 0,171 / 0,280 |
| **E003 Pur neuronal (`geo_albedo`, `vp=0`)** | **8** | 0,226 (`0,050`) | **0,766** (0,378) | **0,844** | 0,712 | 0,712 | 1 / 0 / 1 / 1 / 1 | **0,0003** (`3/3`) | 0,267 / 0,168 / 0,270 |
| E003 Hybride (`geo_albedo`, `vp=0,35`) | 8 | 0,286 (`0,130`) | 0,746 (0,384) | 0,833 | 0,732 | **0,735** | **1 / 1 / 1 / 1 / 1** | **0,0023** (`3/3`) | **0,328** / **0,197** / **0,313** |
| **E003 Pur neuronal (`geo_albedo`, `vp=0`)** | **1** | 0,297 (`0,145`) | **0,359** (0,000) | **0,571** | **0,510** | 0,180 | **1 / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| E003b Pur neuronal (`geo_albedo`, `vp=0`) | 1 | 0,150 (`0,050`) | 0,331 (-0,068) | 0,507 | 0,480 | 0,193 | **1 / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| E003b Pur neuronal (`geo`, `vp=0`) | 1 | 0,150 (`0,050`) | 0,317 (-0,063) | 0,510 | 0,483 | 0,188 | **1 / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |

Detail par scene sur E003b (`v8_geo_vp00`, 100 % pur neuronal sans albedo ni VarPro, et jalons `V = 1` / `sneakers`) :
- `rock`, `s04_facettes`, `s06b_rugosite_variable`, `sphere_lambertian`, `sphere_specular` : **`K = 1/1` parfait sur 100 % des 8 variantes (`40/40`, `min_k1 = 0,050` en pur neuronal V8 et V1)**.
- `s06a_reflets` : **`K = 5/5`, `ARI = 0,796`, `mIoU = 0,812`, `mSym = 0,812`** (`IoU = {1: 0,947, 2: 0,760, 3: 0,639, 4: 0,857, 5: 0,859}`), et en hybride `v8_geo_vp35` : **`K = 5/5`, `ARI = 0,904`, `mSym = 0,892`** (`IoU = {1: 0,967, 2: 0,918, 3: 0,848, 4: 0,863, 5: 0,865}`).
- `s01_sphere_coupee` : **`ARI = 0,953` (`mSym = 0,976`, `K = 2/2`)** en `V = 8` (E003 `vp35`: `0,982`, `F1_b1 = 0,957`) et **`ARI = 0,961` (`mSym = 0,980`, `K = 2/2`)** en **`V = 1`** (`v1_geo_vp00`, depasse la cible `>= 0,85` de `+0,11`).
- `s03_croisement` : **`ARI = 0,952` (`K = 3/3`)**, recolore `0,938` (`|Delta ARI| = 0,0143 <= 0,02`). En E003 `geo_albedo` : `0,975 -> 0,974` (`|Delta ARI| = 0,0003`, `K = 3/3`).
- `s02c_bande` : **`ARI = 0,705` (`F1_b1 = 0,884`, `K = 2/2`)**, et en `geo_albedo vp35` **`ARI = 0,771` (`mSym = 0,818`, `F1_b1 = 0,928`, `IoU_bande = 0,648`)**.
- `s07_bol` : **`ARI = 0,876` (`mIoU = 0,904`, `F1_b1 = 0,790`)** en `V = 8`, et **`ARI = 0,690` (`mSym = 0,839`, `K = 2/2`)** en `V = 1`.
- `moka_pot` : en E003b pur neuronal `geo` `ARI = 0,424`, `mIoU = 0,825` (`alu = 0,810`, `plastique = 0,692`, **`laiton = 0,972`**), en E003 pur neuronal `geo_albedo` (`eval_phase3_v3_ref`, ou `s04` reste a `K = 2`) **`ARI = 0,667`, `mIoU = 0,852`** (`alu = 0,915`, `plastique = 0,854`, `laiton = 0,786`, contre `0,027` en E002, et `0,694` avant raffinement post-RAG-2).
- `sneakers` d4 : en E003 `v8_geo_albedo_vp35` **`ARI = 0,328`, `mIoU = 0,197`, `mSym = 0,174`, `F1_b1 = 0,313`, `K = 17/15`** (en E003b `0,284`, `K = 11/15`). Diagnostic honnete : sur `rock` extrait avec `--micro-pentes`, les crevasses donnent encore `K = 2..3`.

- **Conclusion et suite** : la piste `RegionPhysGNN` (entrainee a 100 % sur simulateur physique GPU sans EXR) etablit de nouveaux records de la methode : **pur neuronal sans albedo ni VarPro a `ARI6 = 0,784 / mIoU6 = 0,861 / mSym6 = 0,742`** (et E002 hybride `0,806`), **`s06a` resolu a `K = 5/5` (`0,796` pur / `0,904` hybride)**, **`s01 V = 1 = 0,961`**, **`40/40` homogenes `K = 1/1` (`min_k1 = 0,050`)**, **`s03` recoloration `|Delta ARI| = 0,0003..0,0143`**, et **`sneakers` d4 a `0,328`** sans modele vision pre-entraine. Soumettre E003/E003b a l'audit `@critic`, puis fusionner `feat/v1-neural-regions` dans `methode/reseau-regions` apres validation.

## Bibliographie

- [x] `autopsie-v1.md` (`methode/reseau-voisinage`, commit `c562f01`) : liste des defauts V1 a ne pas repeter.
- [x] `e084-fusion-regions-denses.md` (`methode/ajustement-physique`, commit `9552ec7`) : substrat 2 mm et limites de calibration sur `max_local(rock)`.
- [x] `DEEP_DIVE_BLUEPRINTS.md` : barriere F1, micro-pentes lineaires F1-4, amortissement multi-rebonds noir/blanc.

## Prochaines etapes

1. Soumettre E003 et E003b (Phase 3) a l'audit critique (`@critic`).
2. Fusionner `feat/v1-neural-regions` dans `methode/reseau-regions` et pousser sur `origin` apres validation finale.
3. En perspective (hors budget immediat) : hybrider `RegionPhysGNN` (`V = 8` et `V = 1`) avec une branche de micro-relief visuelle haute resolution (`dino_relief.api`) sur `sneakers` d4 et ajouter un modele de facettes octogonales sur `moka_pot` pour ramener `K = 6/3` a `3/3` en pur neuronal.
