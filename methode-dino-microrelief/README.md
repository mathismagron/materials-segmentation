# Methode `dino-microrelief` (`SpecFree-DINOv2` + micro-pentes F1-4)

Segmentation de materiaux sous eclairages multiples par micro-relief aveugle a la couleur (`M_micro` via lemme F1-4),
encodeur `dinov2_vitb14_reg` (Apache 2.0) oppose a un CNN temoin entraine depuis zero, puis fusion RAG avec
reflectance angulaire calibree et chromaticite speculaire Q14.

Voir `PROJET.md` (socle, P1 a P8 et Q14 a Q16) et `TRACKER.md` (journal, decisions, experiences).

## Etat actuel (2026-12-21)

- **Phase 1 terminee (E001)** :
  - Garde anti-fuite (`guard.py`) bloquant `/verite/` (calibration et inference) et bloquant en permanence `plate`,
    `straw_hat` et les graines S30 `30001..30999`. `verite_open_count = 0` verifie sur toute la chaine.
  - Extracteur F1-4 lineaire hors-speculaire (`f14_microslope.py`) a poids geometriques lisses $C^2$, gains LED Huber
    P8 (`erreur max = 0,002 %` sur 24 LED), ombres portees exactes `t < d_led` + plateau tournant, soustraction affine
    `[1, rho]` a 2 mm avant division par l'albedo : faux relief sur imprimes plats 10:1 = `0,002 %` (brillant) et
    `0,023 %` (satine) d'un tissage 10 deg (seuil D0 `< 5 %`).
  - Signal zero-shot sur `sneakers` d4 (`15` classes annotees en pose 0, hors label `255`) : `dinov2_vitb14_reg` sur
    `M_micro` atteint `96,1 %` en sonde kNN (`KM15 ARI = 0,434`, `mIoU = 0,317`, contre `68,1 % / 0,237` pour la
    couleur diffuse et `60,5 % / 0,042` pour le speculaire), mais sa derive positionnelle zero-shot sur `rock`
    (`macro_cos = 0,18..0,29`) empeche un seuil nul de separer `sneakers` sans adaptation. En parallele, `WPHC`
    (0 parametre, invariant en rotation a `0,0002`) atteint deja `K = 1/1` sur `rock` et `K = 11/15, ARI = 0,188`
    (ou `0,350` centre sur calibration) sur `sneakers` d4.
- **Phase 2 terminee (E002 et E002b)** :
  - Duel controle sur simulateur GPU 2,5D (`sim_microrelief.py`, `models.py`, `train_duel.py`, 16 familles de micro-relief,
    amortissement multi-rebonds 1,9x noir/blanc, silhouettes elliptiques, raccourcissement perspectif 3D + courbure
    spherique + TTA 2 echelles, negatifs durs imprimes plats brillants) :
    `SpecFreeDINOv2DoRA` (`2,39 M` entrainables) ecrase `ScratchMicroReliefCNN` (`2,23 M`) sur D2 (`AUC = 0,9927` contre
    `0,9745`) et sur `sneakers` d4 reel (`rock K = 1/1` partout, purement aveugle a la couleur et sans speculaire) :
    - `duel_v2` `dora_dino` `V = 8` : `K = 19/15`, `ARI = 0,383`, `mIoU = 0,365`, `mSym = 0,289`, `F1_b1 = 0,343`.
    - `duel_v2` `dora_dino + WPHC` `V = 1` : `K = 15/15`, `ARI = 0,404`, `mIoU = 0,316`, `mSym = 0,316`.
    - `duel_v3` `dora_dino` `V = 8` : `kNN = 93,5 %`, derive `rock = 0,0062` (`38x` sous zero-shot), `K = 18/15`,
      `ARI = 0,413`, `mIoU = 0,328` (contre CNN `ARI = 0,173`, `mIoU = 0,103`, soit `+0,240` ARI).
- **Phase 3 terminee (E003)** :
  - Chaine multi-materiaux unifiee (`photometry.py`, `rag_multimaterial.py`, `pipeline_full.py`, `api.py`) combinant
    photometrie 2 plis log-speculaire (methode delta), calibration dynamique P8 sur spheres MARTINE, chromaticite Q14 a
    plancher scalaire anti-fuite diffuse, RAG-1 a stencil 4 points (dissout les gradients continus `s06b` -> `K = 1/1`)
    et `SpecFreeDINOv2DoRA`. `verite_open_count = 0` sur toute la chaine, 12/12 tests unitaires verts.
  - Resultats `V = 8` (`geo_albedo`, `runs/phase3/eval_final/phase3_benchmark.json`) : `5/5` homogenes `K = 1/1`
    (`rock`, `s04`, `s06b`, 2 spheres, egalement `5/5` en `V = 1`), `ARI6 = 0,522`, `mIoU6 = 0,637`, `mSym6 = 0,637`,
    `F1_b1 = 0,541` (`s01 = 0,985 / 0,993`, `s02c = 0,597 / 0,715`, `s03 = 0,729 / 0,815`, `s06a = 0,453 / 0,603`,
    `moka_pot = 0,371 / 0,418`, `s07_bol = -0,002`), `s03` recolore `K = 3/3` avec `|Delta ARI| = 0,0199 <= 0,02`
    (`geo` : `0,0130`), `sneakers` d4 `F1_b1 = 0,404`, `ARI = 0,380`, `mIoU = 0,365`.
  - Interface reutilisable `dino_relief.api` (export de descripteurs micro-relief `[R, D]` pour hybridation) et scripts
    Vulcan prets dans `cluster/` (`download_weights_login.sh`, `eval_vulcan.sbatch`, `train_duel_vulcan.sbatch`,
    `eval_phase3_vulcan.sbatch`).
- **Phase 4 terminee (E004, criteres North Star `sneakers` d4 atteints)** :
  - Packs multi-vues denses `V = 16` (`rock_d8_v16`, `sneakers_d4_v16`, 3 temoins nuls externes dont
    `null_bicolor_curved_weave` 10:1 avec amortissement multi-rebonds 1,9x).
  - Duel `duel_v4` (4000 pas, `280 px`, `n_pairs = 6`, negatifs durs multi-echelles meme famille, TTA `rot4` + 2 echelles
    + `nv^4`) : `SpecFreeDINOv2DoRA` `AUC D2 = 0,9953` contre `ScratchMicroReliefCNN` `0,9797` (`kNN = 94,8 %`,
    `KM15 mIoU = 0,347` contre `0,222` pour le CNN en `V = 16`).
  - Blanchiment de sous-espace nul hors-echantillon (`fit_null_subspace_whitener`, `lam = 0,01`, estime strictement sur
    les 3 temoins synthetiques externes avec `rock_d8_v16` laisse 100 % hors-echantillon), fusion 1:1 avec
    `SpecFreeDINOv2DoRA`, porte physique speculaire Q14 (`chi_min_spec_peak = 0,03`), co-evidence albedo bornee P1 a zone
    morte d'ombrage (`12 Lab`, strictement nulle sous `D_phys <= 0,45`), et dissolution 4 points des gradients continus
    de micro-relief sur panneaux courbes. `15/15` tests unitaires verts, `verite_open_count = 0`.
  - Resultats `runs/phase4/eval_final/phase3_benchmark.json` (`gt_annote = (gt > 0) & (gt < 255)`, sans `purete`,
    couverture `100 %`, `5 261` pixels `255` exclus) :
    - **`sneakers` d4 `V = 16` (`geo_albedo`)** : **`K = 19/15`, `ARI = 0,636`, `mIoU = 0,527`, `mSym = 0,416`, `F1_b1 = 0,440`**
      (les 3 criteres North Star `>= 0,55 / >= 0,50 / >= 0,40` sont tous depasses, 10 classes sur 15 entre `0,55` et `0,93` d'IoU).
    - **`sneakers` d4 `V = 16` (`geo`, sans albedo SLIC)** : `K = 17/15`, `ARI = 0,567`, `mIoU = 0,433`, `mSym = 0,382`.
    - **`sneakers` d4 vue unique `V = 1` (`geo`)** : **`K = 15/15`, `ARI = 0,555`, `mIoU = 0,424`, `mSym = 0,424`**.
    - **Homogenes (`geo_albedo`, `5/5` `K = 1/1` en `V = 8` et `V = 1`)** : `rock`, `s04_facettes`, `s06b_rugosite_variable`,
      `sphere_lambertian`, `sphere_specular` (plus `3/3` temoins synthetiques P1 `K = 1/1` en LONO).
    - **`d8` `V = 8`** : `geo_albedo` `ARI6 = 0,457, mIoU6 = 0,628, mSym6 = 0,628, F1_b1 = 0,539` (`5/6` K exact, `s01 = 0,985`,
      `s03 = 0,725 -> recol 0,749`, `|Delta ARI| = 0,0233`), `geo` `ARI6 = 0,517, mIoU6 = 0,667` (`s07_bol = 0,520 / 0,751`,
      `s03` recol `|Delta ARI| = 0,0116 <= 0,02, K = 3/3`).
- **Verification P8, coherence 3D P7 et autonomie Vulcan hors-ligne (E005, `21/21` tests unitaires verts)** :
  - **P8 multi-dispositifs** (`tests/test_p8_multirig.py`) : validation complete de `calibrate_led_gains` (`< 2 %`),
    `extract_f14_view` D0 (`< 5 %` sur imprimes plats 10:1 brillant et satine) et photometrie 2 plis + RAG
    (`homog_matte -> K = 1`, `homog_glossy -> K = 1`, `two_mat_matte_gloss` meme albedo `-> K = 2, ARI >= 0,90`) sur
    dome 16 LED, dome 48 LED et 20 sources directionnelles a l'infini (`E = 1,0`, zero chute `1/d^2`).
  - **Coherence 3D multi-vues P7** (`consistency_3d.py`, `runs/phase4/eval_final/consistency_3d_sneakers.json`,
    `verite_open_count_3d_lift = 0`, couverture `100 %`, label `255` exclu) sur 4 poses `sneakers` d4 (`pose_00`,
    `pose_09`, `pose_16`, `pose_75`, ecart camera jusqu'a `58,8 deg`) :
    - Moyenne 4 poses sur surface 3D co-visible (`COVIS3D`) : **`ARI = 0,663` (min `0,613`), `mIoU = 0,526`, `mSym = 0,415`**
      (`pose_16` a `43,6 deg` : `ARI = 0,725`, `mIoU = 0,544`, `mSym = 0,430`, `F1_b1 = 0,493`).
    - Moyenne 4 poses sur masque complet (`FULL`) : **`ARI = 0,645` (min `0,580`), `mIoU = 0,500`, `mSym = 0,400`**.
    - Invariance 3D physique F1-4 entre poses independantes : Pearson `r(|g|) = 0,712..0,749`, `r(s_shadow) = 0,682..0,815`.
    - Stabilite `V = 1 geo` vs `V = 16 geo` : `cross_ARI = 0,798`, `cross_mSym = 0,649`.
  - **Vulcan hors-ligne strict** (`cluster/phase4_vulcan.sbatch`, `src/dino_relief/zeroshot_local.py`,
    `tests/test_vulcan_scripts.py`) : reproduction Phase 4 + E005 de bout en bout sans Modal (`HF_HUB_OFFLINE=1`,
    fins de ligne LF pures, `module purge`, `PYTHONNOUSERSITE=1`, `python -u -m`, zero `uv run`).

## Lancement

Depuis `methode-dino-microrelief/`, avec `MATERIALS_SEG_DATA` defini :

```powershell
uv sync
uv run pytest -v
uv run python -m dino_relief.cli extract-phase4 --out-dir runs/phase4/packs --n-views 16
uv run python -m dino_relief.cli eval-phase3 --out-dir runs/phase4/eval_final --packs-dir runs/phase4/packs --dora-dir runs/phase4/duel_v4/feats_v16/feats --wphc-dir runs/phase4/zeroshot_v16 --zs-dir runs/phase4/zeroshot_v16 --zs-weight 1.0 --null-whiten-lam 0.01 --micro-vtag v16 --views 8,1 --modes geo_albedo,geo
uv run python -u -m dino_relief.cli eval-3d-consistency --pred-pose0 runs/phase4/eval_final/pred_sneakers_d4_v8_geo_albedo.npz --pack-v16 runs/phase4/packs/sneakers_d4_v16.npz --pred-v1 runs/phase4/eval_final/pred_sneakers_d4_v1_geo.npz --pred-v16-geo runs/phase4/eval_final/pred_sneakers_d4_v8_geo.npz --out-json runs/phase4/eval_final/consistency_3d_sneakers.json --poses "0,9,16,75"
```

Sur le cluster Vulcan (hors-ligne, apres `bash cluster/download_weights_login.sh` sur le noeud de connexion) :

```bash
sbatch cluster/phase4_vulcan.sbatch
```
