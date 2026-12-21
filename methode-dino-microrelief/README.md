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

## Lancement

Depuis `methode-dino-microrelief/`, avec `MATERIALS_SEG_DATA` defini :

```powershell
uv sync
uv run pytest -v
uv run python -m dino_relief.cli extract-phase1 --out-dir runs/phase1/packs --n-views 8
uv run python -m dino_relief.cli eval-phase3 --out-dir runs/phase3/eval_final --dora-dir runs/phase2/duel_v2/feats --views 8,1
```
