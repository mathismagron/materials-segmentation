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
- **Phase 2 terminee (E002)** :
  - Duel controle sur simulateur GPU 2,5D (`sim_microrelief.py`, `models.py`, `train_duel.py`, 16 familles de micro-relief,
    amortissement multi-rebonds 1,9x noir/blanc, silhouettes elliptiques, negatifs durs imprimes plats brillants) :
    `SpecFreeDINOv2DoRA` (`2,39 M` entrainables) ecrase `ScratchMicroReliefCNN` (`2,23 M`) sur D2 (`AUC = 0,9926` contre
    `0,9766`, derive homogene courbe 4x plus faible) et sur `sneakers` d4 reel (`kNN = 93,0 %` contre `75,9 %`,
    `rock K = 1/1` partout, purement aveugle a la couleur et sans speculaire) :
    - `dora_dino` `V = 8` : `K = 19/15`, `ARI = 0,383`, `mIoU = 0,365`, `mSym = 0,289`, `F1_b1 = 0,343`, `F1_b2 = 0,485`
      (contre CNN `ARI = 0,250`, `mIoU = 0,130`).
    - `dora_dino + WPHC` `V = 1` : `K = 15/15`, `ARI = 0,404`, `mIoU = 0,316`, `mSym = 0,316`.
- **Phase 3 (en cours)** : chaine multi-materiaux complete d8 + d4 (`V = 8` et `V = 1`) combinant photometrie 2 plis +
  chromaticite Q14 + `SpecFreeDINOv2DoRA`, plus scripts Vulcan `cluster/*.sbatch`.

## Lancement

Depuis `methode-dino-microrelief/`, avec `MATERIALS_SEG_DATA` defini :

```powershell
uv sync
uv run pytest
uv run python -m dino_relief.cli extract-phase1 --out-dir runs/phase1/packs --n-views 8
```
