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
- **Phase 2 (prochaine etape)** : duel `SpecFreeDINOv2DoRA` vs `ScratchMicroReliefCNN` (2 M params) sur simulateur
  GPU procedural 2,5D (avec perte de compacite `K = 1` pour supprimer la derive positionnelle de DINOv2).
- **Phase 3 (a faire)** : chaine multi-materiaux complete d8 + d4 (`V = 8` et `V = 1`) + scripts Vulcan `.sbatch`.

## Lancement

Depuis `methode-dino-microrelief/`, avec `MATERIALS_SEG_DATA` defini :

```powershell
uv sync
uv run pytest
uv run python -m dino_relief.cli extract-phase1 --out-dir runs/phase1/packs --n-views 8
```
