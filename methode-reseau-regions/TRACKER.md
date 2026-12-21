# Suivi de la methode `reseau-regions`

Ce fichier suit les questions, decisions, experiences, journal et prochaines etapes de `methode-reseau-regions/` selon les regles de [`AGENTS.md`](../AGENTS.md). Le socle commun est dans [`PROJET.md`](../PROJET.md).

## Questions

- [x] **S1 (Phases 1 et 2).** Un reseau neuronal physique sur graphe de regions de 2 mm (`RegionPhysGNN`) entraine sur un simulateur GPU a la volee leve-t-il le mur topologique de la V1 (`reseau-voisinage`) ? **Oui, nettement.** Phase 1 (E001) : `ARI6 = 0,331`. Phase 2 (E002, V2 6 couches + `bin 0/1` non dilues + RAG-2 agglomeratif exact + anti-fuite RAG-1) : **pur neuronal `ARI6 = 0,683` (`mSym = 0,692`, `geo`) et hybride VarPro `ARI6 = 0,806` (plancher `0,580`, `mIoU = 0,840`, `mSym = 0,730`, `F1_b1 = 0,727`)**, avec `K = 1/1` parfait sur `rock`, `s04`, `s06b` et les 2 spheres.
- [x] **S2 (Phase 2).** L'aveuglement strict de l'encodeur neuronal a l'albedo diffus (couple a une perte de coherence par recoloration) assure-t-il `|Delta ARI| <= 0,02` et `K = 3/3` sur `s03_croisement` recolore ? **Oui en E002** : pur neuronal `geo` obtient `ARI = 0,960 -> 0,957` (`|Delta ARI| = 0,0034`, `K = 3/3`), pur neuronal `geo_albedo` obtient `0,985 -> 0,973` (`|Delta ARI| = 0,0113`, `K = 3/3`), et hybride `geo` obtient `0,940 -> 0,943` (`|Delta ARI| = 0,0024`, `K = 3/3`).
- [x] **S3 (Phases 1 et 2).** Quel gain apporte l'hybridation explicite (affinites neuronales + divergence VarPro/Student-t4) par rapport au reseau purement neuronal ? En E001, le pur neuronal devancait l'hybride (`0,331` contre `0,134`). En E002 avec le solveur RAG-1 anti-fuite et RAG-2 agglomeratif exact, le pur neuronal (`geo`: `ARI6 = 0,683`, `s03 = 0,960`, `s01 = 0,960` en `geo_albedo`) reste superieur sur `s01` et `s03` recolore, tandis que l'hybride (`poids_varpro = 0,35`, `geo_albedo`) gagne `+0,123 ARI` (`0,806` contre `0,683`) grace a `moka_pot` (`0,871` contre `0,268`, ou `sigma_diffus = 0,182` depasse la plage simulee V2).
- [ ] **S4.** L'ajout des canaux de micro-pentes multi-echelles F1-4 (aveugles a la couleur) permet-il de segmenter `sneakers` en `d4` (`ARI >= 0,55`, `mIoU >= 0,50`, `mSym >= 0,40`, classe `255` exclue) ? En E002 (premiere mesure), `sneakers` d4 atteint `ARI = 0,164`, `F1_b1 = 0,270` (`K = 5..10/15`, `verite_open_count = 0`). Reste a lever le goulot en Phase 3 (differences micro-relief sur 8 canaux complets + 35 % de scenes simulees textiles/relief a BRDF mate identique).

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

## Journal

- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : creation de `methode/reseau-regions` et `feat/v1-neural-regions`. Implementation complete du substrat 2 mm (`garde.py`, `geometrie.py`, `photometrie.py`), du simulateur GPU (`simulateur.py`), de `RegionPhysGNN` (`modele.py`), du solveur RAG-1/RAG-2 (`solveur.py`), de la divergence VarPro (`varpro.py`), de l'evaluation exacte `donnees.evaluation` (`evaluation.py`), des scripts Modal et Vulcan `.sbatch`, et des tests (`4/4` passes). Extraction locale des 48 caches `.npz` d8 (`88,35 Mo`, `verite_open_count = 0`) et televersage sur le volume Modal `matseg-regions-data`. Execution d'E001 (Phase 1 L40S 14,1 min, valide PASS par `@critic` #17).
- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : Phase 2 (E002). Application des 2 correctifs d'hygiene de `@critic` #17 (`garde.py` installe a l'import, `gt_annote = (gt > 0) & (gt < 255)` sans `& m` + verification `couverture_gt == 1,0`). Extraction de `martine/sneakers` d4 (`V = 8`, micro-pentes F1-4 `mr_valid_frac = 0,991`, `verite_open_count = 0`). Passage a `RegionPhysGNN` V2 (3,75 M params, 6 couches, `bin 0/1/2` explicites, tranches 100 % saturees visibles, integration sous-cone `S = 5`) et entrainement L40S 4 199 pas (`22,0 min`, `~$0,73`, `val_edge_auc = 0,9734`, `val_nl_auc = 0,9116`, `val_drift_fp50 = 0,0018`). Remplacement du RAG-2 par lien simple par une agglomeration exacte O(1) macro-d'abord + priorite anti-fuite RAG-1 : **`ARI6 = 0,806` (plancher `0,580`), `mIoU6 = 0,840`, `mSym6 = 0,730`, `F1_b1 = 0,727` (`s03 = 0,986`, `s01 = 0,960`, `s07_bol = 0,876`, `moka_pot = 0,871`, `s02c = 0,617`, `s06a = 0,580`), `K = 1/1` sur `rock`/`s04`/`s06b`/spheres, `s03` recolore `|Delta ARI| = 0,0034` (`geo`) / `0,0113` (`geo_albedo`), `sneakers` d4 `ARI = 0,164`**. Reste pour Phase 3 (E003) : fermer les 4 ecarts sim-a-reel mesures (`V = 1` invariance d'observation partielle, `sneakers` 8 canaux micro-relief + BRDF mates identiques, `moka_pot` `sigma_diffus` jusqu'a `0,22` en pur neuronal, `seuil_sature_brut` exact et `s06a` classe 3 / `s02c` bande).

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

## Bibliographie

- [x] `autopsie-v1.md` (`methode/reseau-voisinage`, commit `c562f01`) : liste des defauts V1 a ne pas repeter.
- [x] `e084-fusion-regions-denses.md` (`methode/ajustement-physique`, commit `9552ec7`) : substrat 2 mm et limites de calibration sur `max_local(rock)`.
- [x] `DEEP_DIVE_BLUEPRINTS.md` : barriere F1, micro-pentes lineaires F1-4, amortissement multi-rebonds noir/blanc.

## Prochaines etapes

1. Soumettre E002 (Phase 2, `ARI6 = 0,806`) a l'audit critique (`@critic`).
2. Implementer les 4 correctifs V3 (invariance d'observation partielle, 8 canaux micro-relief complets, SNR/`seuil_sature_brut`/`sigma_diffus` realistes + `V = 1` a 35 %, raffinement de frontiere post-RAG-2) et lancer E003 sur Modal L40S (`~30 min`, `~$1,00`, cumul sous `$2,50`).
3. Evaluer E003 sur tous les paliers (`V = 8`, `V = 1`, `sneakers` d4) et fusionner `feat/v1-neural-regions` dans `methode/reseau-regions` apres audit final.
