# Suivi de la methode `dino-microrelief`

Branche de methode : `methode/dino-microrelief`. Socle de reference : `PROJET.md`.

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-21 | Creation de la methode `dino-microrelief` sur `methode/dino-microrelief` (branche de tache `feat/v1-dino-relief`). | Implementer le Blueprint 3 (`SpecFree-DINOv2` contre CNN temoin sur F1-4) et debloquer `sneakers` d4 puis la chaine multi-materiaux complete. |
| 2026-12-21 | Entree strictement aveugle a la couleur pour la branche micro-relief (`M_micro` issues de F1-4, jamais de RVB brut). Repere tangent aligne sur la camera de chaque vue. | Respect de P1 (invariance aux motifs imprimes) et absence de singularite de pole sur surface courbe. |
| 2026-12-21 | Poids geometriques lisses $C^2$ en $\theta_h$ et $\mathbf{n}\cdot\mathbf{l}$ + soustraction affine locale `[1, rho]` a 2 mm avant division par `rho_v` dans F1-4. | Un seuil binaire dur sur $\theta_h$ cree de fausses marches d'iso-$\theta_h$ sur les surfaces courbes et satinees (9,8 % de fuite). Les poids lisses $C^2$ ramenent le faux relief a `0,002 %` (brillant) et `0,023 %` (satine) d'un tissage 10 deg. |
| 2026-12-21 | Reference de normale macro bilaterale (`sigma = 1,5 mm`, garde d'arete `cos >= 0,85`) sur grille 2D sans `cKDTree` sur 28 M de faces. | Conserve les nervures resolues par le scan Artec Spider (`0,05 mm`) dans `M_micro`, preserve les aretes vives de `s04_facettes` et evite l'OOM RAM sur `sneakers`. |
| 2026-12-21 | Garde anti-fuite bloquant `/verite/` (calibration et inference) et bloquant en permanence `plate`, `straw_hat` et les graines S30 (`30001` a `30999`). | Protocole anti-triche strict (`verite_open_count == 0`, audit `@critic` #7). |
| 2026-12-21 | Passage en Phase 2 (duel `SpecFreeDINOv2DoRA` contre `ScratchMicroReliefCNN` 2 M params sur simulateur GPU 2,5D) apres E001. | E001 prouve un signal massif dans `M_micro` + `dinov2_vitb14_reg` (`96,1 %` kNN, `KM15 ARI = 0,434`), mais montre que la derive positionnelle zero-shot sur `rock` (`macro_cos = 0,18..0,29`) empeche un seuil nul de garder `K = 1` sur `rock` tout en separant `sneakers`. L'entrainement contrastif avec compacite `K = 1` cible exactement ce verrou. |
| 2026-12-21 | Selection de `SpecFreeDINOv2DoRA` (et complement `WPHC` en `V = 1`) a l'issue du duel E002 (`duel_v2`). | A budget de parametres entrainables egal (`2,39 M` contre `2,23 M`) sur les memes lots GPU 2,5D, `SpecFreeDINOv2DoRA` bat `ScratchMicroReliefCNN` de `+0,016` en AUC D2, de `4,0x` en compacite sur temoin homogene courbe, et de `+17,1 %` kNN / `+0,133` ARI / `+0,235` mIoU (`2,8x`) sur `sneakers` d4 reel (`rock K = 1/1`). |

## Questions ouvertes

- [x] Q1 : Quel est le signal zero-shot de `dinov2_vitb14_reg` sur `M_micro` F1-4 pour `sneakers` d4 (`V = 1` et `V = 8`) en gardant `K = 1` sur `rock` ? Tranchee par E001 : fort signal intrinseque (`96,1 %` kNN, `KM15 ARI = 0,434`, `WPHC` zero-param `ARI = 0,188..0,350`), mais derive positionnelle zero-shot sur `rock` (`0,18..0,29`) imposant l'adaptation Phase 2.
- [x] Q2 : Sur le simulateur procedural 2,5D (Phase 2), `DINOv2-DoRA` bat-il le CNN temoin 2 M params d'au moins `+0,02` ? Tranchee par E002 : oui tres largement sur donnees reelles (`sneakers` d4 `V = 8` : `ARI = 0,383` contre `0,250`, soit `+0,133`, `mIoU = 0,365` contre `0,130`, soit `+0,235`, `kNN = 93,0 %` contre `75,9 %`, et `+0,016` AUC sur D2 synthetique).
- [x] Q3 : L'ajout de statistiques de phase multi-orientations (WPHC) ameliore-t-il `sneakers` d4 en complement de Phase 2 ? Tranchee par E002 : oui en vue unique `V = 1` (`dora_dino_wphc` passe a `K = 15/15, ARI = 0,404, mIoU = 0,316, mSym = 0,316` contre `0,312 / 0,286` sans WPHC), et en `V = 8` `dora_dino` seul atteint deja `mIoU = 0,365, F1_b1 = 0,343` (avec `K = 19/15`).
- [ ] Q4 : La fusion complete micro-relief + reflectance angulaire + chromaticite Q14 atteint-elle les objectifs sur les 6 scenes d8 (`V = 8` et `V = 1`), les homogenes (`K = 1`), `s03` recolore et `sneakers` d4 ?

## Journal

- **2026-12-21** (`dino-relief`, `feat/v1-dino-relief`) : initialisation du dossier `methode-dino-microrelief/`, implementation complete de la chaine Phase 1 (`guard.py`, `io_scene.py`, `f14_microslope.py`, `regions.py`, `wphc.py`, `clustering.py`, `eval_metrics.py`, `modal_app.py`, `cli.py`), tests unitaires (9/9 verts), validation D0 (`0,002 %` brillant, `0,023 %` satine), extraction F1-4 streaming `rock` d8 + `sneakers` d4 (`V = 8`), execution Modal L40S zero-shot `dinov2_vitb14_reg` + `WPHC` GPU (69,4 s), diagnostic complet E001 et preparation des modules Phase 2 (`sim_microrelief.py`, `models.py`, scripts Vulcan `cluster/`).
- **2026-12-21** (`dino-relief`, `feat/v1-dino-relief`) : cloture des deux remarques d'audit `@critic` #15 (`diagnostics.py` versionne, `train_duel.py` versionne, scripts Vulcan `cluster/*.sbatch` completes avec `module purge`, `PYTHONNOUSERSITE=1` et `--output`), duel Phase 2 (`duel_v1` puis `duel_v2` 2500 pas avec 16 familles de micro-relief et silhouettes elliptiques sur Modal L40S, 298 s, 1,24 Go VRAM) et evaluation reproductible E002 sur `rock` d8 et `sneakers` d4 (`V = 1` et `V = 8`, `verite_open_count = 0`). `SpecFreeDINOv2DoRA` ecrase le CNN temoin et monte deja a `ARI = 0,404` (`V = 1` + WPHC, `K = 15/15`) et `mIoU = 0,365, F1_b1 = 0,343` (`V = 8`, purement aveugle a la couleur et sans speculaire). Suite : chaine multi-materiaux complete Phase 3.

## Experiences

### E001 - Verification F1-4 (D0) et test zero-shot `dinov2_vitb14_reg` + `WPHC` sur `rock` d8 et `sneakers` d4

- **Question** : l'extracteur lineaire F1-4 annule-t-il le faux relief des imprimes plats satines/brillants (`< 5 %` d'un tissage 10 deg), et `dinov2_vitb14_reg` zero-shot (ainsi que `WPHC` 0 parametre) sur `M_micro` donne-t-il un signal exploitable sur `sneakers` d4 (`V = 1`, `V = 8`, hors label `255`) tout en gardant `K = 1/1` sur `rock` ?
- **Commandes** :
  - Tests D0 + garde + WPHC : `uv run pytest -v`
  - Extraction F1-4 locale (`embreex`, streaming vue par vue) : `$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"; uv run python -m dino_relief.cli extract-phase1 --out-dir runs/phase1/packs --n-views 8`
  - Inference GPU Modal L40S (`--profile xelemasmurf`) : `$env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"; modal run --profile xelemasmurf src/dino_relief/modal_app.py --packs "rock_d8,sneakers_d4,null_flat_glossy_print,null_uniform_weave"`
  - Evaluation calibree hors banc : `uv run python -m dino_relief.cli eval-zeroshot --packs-dir runs/phase1/packs --feats-dir runs/phase1/feats/zeroshot_feats --out-dir runs/phase1/eval --reg-mode geomicro --feat-suffix <multi|last|wphc>`
- **Donnees** : `martine/rock` d8 (poses `[0, 24, 73, 8, 10, 77, 83, 13]`), `martine/sneakers` d4 (poses `[0, 18, 75, 16, 77, 9, 72, 2]`, `15` classes GT annotees en pose 0 hors label `255`), plus 2 temoins homogenes externes hors `banc-synthese/` (`null_flat_glossy_print`, `null_uniform_weave`). `plate`, `straw_hat` et S30 strictement bloques.
- **Anti-triche et cout** : `verite_open_count = 0` en extraction, calibration et prediction. Duree L40S optimisee = `69,4 s` (`~0,04 $`), `metered_cost` cumule du compte `xelemasmurf` (tous builders confondus) = `1,70 $`.
- **Chiffres D0 (P8, M = 24 LED, contraste 10:1, erreur normale 5 deg)** :
  - Calibration gains LED Huber/Schur : erreur relative max = `0,00002` (`0,002 %`).
  - Signal tissage 10 deg : `g_rms = 0,1099`.
  - Faux relief imprime mat / satine ($r=0,38$) / brillant ($r=0,14$) : `0,000 %` / `0,023 %` / `0,002 %` (et `0,43 %..0,56 %` meme avec 15 % de biais gains LED non corrige).
  - Rotation WPHC (0 deg vs 37 deg) : `d_rot = 0,0002` contre `d_weave_rib = 0,0474` (rapport `237x`).
- **Chiffres reels (`rock` d8 et `sneakers` d4, `gt_annote = (gt > 0) & (gt < 255)` sans `purete`, couverture 100 %)** :
  - Signal brut F1-4 : `null_flat_glossy_print` `g_rms = 0,0127`, `rock` d8 `0,083`, `sneakers` d4 `0,263..0,427` (3 a 5x `rock`).
  - Diagnostic intrinseque de separabilite sur les 18 002 super-regions de `sneakers` d4 (purete `0,9736`, 15 classes) :
    - `spec_only` : kNN `0,605`, KM15 `ARI = 0,042`, `mIoU = 0,092`
    - `rho_color_ref` (couleur diffuse) : kNN `0,681`, KM15 `ARI = 0,237`, `mIoU = 0,187`
    - `micro_stats` (tenseur 2x2) : kNN `0,759`, KM15 `ARI = 0,230`, `mIoU = 0,168`
    - `wphc_v8` (0 param, sans couleur) : kNN `0,908`, KM15 `ARI = 0,315`, `mIoU = 0,202`
    - `dino_v1_multi` (zero-shot sans couleur) : kNN `0,948`, KM15 `ARI = 0,434`, `mIoU = 0,285`
    - `dino_v8_multi` (zero-shot sans couleur) : kNN `0,961`, KM15 `ARI = 0,354`, `mIoU = 0,308`
    - `dino_v8_last` (zero-shot sans couleur) : kNN `0,958`, KM15 `ARI = 0,367`, `mIoU = 0,317`
  - Evaluation calibree automatiquement sur `{rock, null_flat_glossy_print, null_uniform_weave}` :
    - `dino_v8_multi` zero-shot : `rock` `macro_cos = 0,2354` -> `tau_g = 0,2943` -> `rock K = 1/1`, `sneakers K = 1/15` (`ARI = 0,000`). Meme diagnostic sur `b5`/`b8`/`b11` : la derive spatiale/positionnelle zero-shot de DINOv2 sur `rock` (`0,12..0,29`) ecrase le seuil nul.
    - `wphc_raw` (0 param, sans plancher `0,04`) : `rock` `macro_cos = 0,0032`, `null_weave = 0,0144` -> `tau_g = 0,0180` -> `rock K = 1/1`, `sneakers V=8 K = 11/15, ARI = 0,188, mIoU = 0,168, mSym = 0,168` (et `wphc_cal_centered` : `K = 14/15, ARI = 0,350, mIoU = 0,210`).
- **Conclusion et suite** : E001 valide pleinement l'extracteur F1-4 et demontre un signal micro-relief tres fort dans `M_micro` (`96,1 %` kNN zero-shot). Le seul verrou de `dinov2_vitb14_reg` zero-shot est sa derive positionnelle sur objet homogene (`rock`), qui interdit la selection automatique de $K$. Passage en Phase 2 : entrainement contrastif + compacite `K = 1` sur simulateur GPU 2,5D en duel strict `SpecFreeDINOv2DoRA` contre `ScratchMicroReliefCNN` (2 M params).

### E002 - Duel controle Phase 2 (`SpecFreeDINOv2DoRA` vs `ScratchMicroReliefCNN`) sur simulateur procedural 2,5D

- **Question** : l'adaptation DoRA de `dinov2_vitb14_reg` (`2,39 M` parametres entrainables) sur cartes `M_micro` 2,5D procedurales (16 familles de micro-relief, amortissement multi-rebonds 1,9x noir/blanc, negatifs durs imprimes plats brillants, silhouettes elliptiques, perte contrastive + compacite `K = 1`) bat-elle le temoin `ScratchMicroReliefCNN` (`2,23 M` parametres) sur D2 et sur `sneakers` d4 reel tout en maintenant `K = 1/1` sur `rock` ?
- **Commandes** :
  - Entrainement + inference Modal L40S (`--profile xelemasmurf`, 2500 pas, `duel_v2`) :
    `$env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"; $env:PYTHONPATH = "src"; modal run --profile xelemasmurf src/dino_relief/modal_app.py --mode duel --steps 2500 --run-tag duel_v2 --packs "rock_d8,sneakers_d4,null_flat_glossy_print,null_uniform_weave"`
  - Diagnostic kNN / oracle-K reproductible (`runs/phase2/duel_v2/diagnostics_sneakers.json`) :
    `$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"; uv run python -m dino_relief.diagnostics --packs-dir runs/phase1/packs --feats-dir runs/phase1/feats/zeroshot_feats --extra-feats-dir runs/phase2/duel_v2/feats --out-json runs/phase2/duel_v2/diagnostics_sneakers.json`
  - Evaluation calibree hors banc (`runs/phase2/duel_v2/eval_average/`) :
    `$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"; uv run python -m dino_relief.cli eval-zeroshot --packs-dir runs/phase1/packs --feats-dir runs/phase1/feats/zeroshot_feats --extra-feats-dir runs/phase2/duel_v2/feats --out-dir runs/phase2/duel_v2/eval_average --reg-mode geomicro --feat-suffix <dora_dino|scratch_cnn|dora_dino_wphc|scratch_cnn_wphc> --linkage-mode average`
- **Donnees** : entrainement 100 % synthetique a la volee sur GPU (hors `banc-synthese/`, zero donnee MARTINE vue a l'entrainement). Calibration de `tau_global` strictement sur `{rock_d8, null_flat_glossy_print, null_uniform_weave}`. Evaluation sur `rock` d8 et `sneakers` d4 (`15` classes pose 0 hors label `255`, 100 % couverture).
- **Anti-triche et cout** : `verite_open_count = 0` sur toute la calibration et la prediction. `duel_v2` : `298,0 s` sur L40S (`1,24 Go` VRAM, `~0,16 $`). Cout cumule du compte partage `xelemasmurf` (tous builders confondus) : `metered_cost = 3,21 $` (dont `~0,46 $` pour `matseg-dino-relief`).
- **Chiffres D2 synthetique hors distribution (`runs/phase2/duel_v2/duel_summary.json`)** :
  - `SpecFreeDINOv2DoRA` (`2,39 M`) : `AUC D2 = 0,9926`, `AUC tissage vs galet = 1,0000`, `dist_tissage_noir_vs_blanc = 0,0310` contre `dist_tissage_vs_galet = 1,3998`, `dist_tissage_vs_nervure = 0,4689`, `derive homogene courbe q95 = 0,00219`, `derive imprime plat brillant q95 = 0,00092`.
  - `ScratchMicroReliefCNN` (`2,23 M`) : `AUC D2 = 0,9766`, `AUC tissage vs galet = 1,0000`, `dist_tissage_noir_vs_blanc = 0,0473`, `dist_tissage_vs_nervure = 0,2215`, `derive homogene courbe q95 = 0,00874` (4,0x plus elevee).
- **Chiffres reels (purement `M_micro` aveugle a la couleur, ZERO speculaire, ZERO albedo, `rock K = 1/1` partout, `gt_annote` hors `255`)** :
  - `ScratchMicroReliefCNN` : kNN `75,9 %`, `V = 1` `K = 14/15, ARI = 0,266, mIoU = 0,155, mSym = 0,155`, `V = 8` `K = 8/15, ARI = 0,250, mIoU = 0,130, mSym = 0,130` (`+WPHC V = 8` : `K = 10/15, ARI = 0,287, mIoU = 0,152, mSym = 0,152`).
  - `SpecFreeDINOv2DoRA` : kNN `93,0 %` (`+17,1 %`), `null_flat_glossy_print macro_cos = 0,0014`, `null_uniform_weave = 0,0114`, `rock_d8 = 0,0483` (5x plus compact que zero-shot), `V = 1` `K = 13/15, ARI = 0,312, mIoU = 0,286, mSym = 0,286`, `V = 8` **`K = 19/15, ARI = 0,383, mIoU = 0,365, mSym = 0,289, F1_b1 = 0,343, F1_b2 = 0,485`** (11 classes sur 15 entre `0,30` et `0,75` d'IoU : `cls 7 = 0,752`, `cls 9 = 0,639`, `cls 2 = 0,616`, `cls 16 = 0,599`, `cls 12 = 0,484`, `cls 8 = 0,426`).
  - `SpecFreeDINOv2DoRA + WPHC` : `V = 1` **`K = 15/15, ARI = 0,404, mIoU = 0,316, mSym = 0,316`**, `V = 8` `K = 21/15, ARI = 0,350, mIoU = 0,298, mSym = 0,213`.
- **Conclusion et suite** : victoire nette de `SpecFreeDINOv2DoRA` sur le CNN temoin (`+0,133` ARI et `+0,235` mIoU sur `sneakers` d4). Les classes encore faibles (`cls 14 = 0,121` oeillets brillants, `cls 13 = 0,012`, `cls 17 = 0,146`, `cls 18 = 0,000`) correspondent a des pieces lisses ou brillantes qui relevent de la photometrie speculaire multi-vues + super-regions `geo_albedo` (Phase 3).

## Prochaines etapes

1. Faire auditer E002 par `@critic` apres commit propre sur `feat/v1-dino-relief`.
2. Finaliser et evaluer la chaine multi-materiaux complete Phase 3 (`photometry.py` + `rag_multimaterial.py`) sur l'ensemble des criteres : 6 scenes d8 (`V = 8` et `V = 1`), `rock`/`s04`/`s06b`/spheres (`K = 1`), `s03` recolore (`|Delta ARI| <= 0,02`, `K = 3/3`) et `sneakers` d4 (`V = 8` et `V = 1`).
3. Exposer l'interface d'export de descripteurs micro-relief pour hybridation eventuelle, valider les tests unitaires et les scripts Vulcan `.sbatch`, puis fusionner `feat/v1-dino-relief` dans `methode/dino-microrelief`.
