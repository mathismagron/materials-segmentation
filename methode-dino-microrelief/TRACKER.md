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

## Questions ouvertes

- [x] Q1 : Quel est le signal zero-shot de `dinov2_vitb14_reg` sur `M_micro` F1-4 pour `sneakers` d4 (`V = 1` et `V = 8`) en gardant `K = 1` sur `rock` ? Tranchee par E001 : fort signal intrinseque (`96,1 %` kNN, `KM15 ARI = 0,434`, `WPHC` zero-param `ARI = 0,188..0,350`), mais derive positionnelle zero-shot sur `rock` (`0,18..0,29`) imposant l'adaptation Phase 2.
- [ ] Q2 : Sur le simulateur procedural 2,5D (Phase 2), `DINOv2-DoRA` bat-il le CNN temoin 2 M params d'au moins `+0,02` ?
- [ ] Q3 : L'ajout de statistiques de phase multi-orientations (WPHC) ameliore-t-il `sneakers` d4 en complement de Phase 2 ?
- [ ] Q4 : La fusion complete micro-relief + reflectance angulaire + chromaticite Q14 atteint-elle les objectifs sur les 6 scenes d8 (`V = 8` et `V = 1`), les homogenes (`K = 1`), `s03` recolore et `sneakers` d4 ?

## Journal

- **2026-12-21** (`dino-relief`, `feat/v1-dino-relief`) : initialisation du dossier `methode-dino-microrelief/`, implementation complete de la chaine Phase 1 (`guard.py`, `io_scene.py`, `f14_microslope.py`, `regions.py`, `wphc.py`, `clustering.py`, `eval_metrics.py`, `modal_app.py`, `cli.py`), tests unitaires (9/9 verts), validation D0 (`0,002 %` brillant, `0,023 %` satine), extraction F1-4 streaming `rock` d8 + `sneakers` d4 (`V = 8`), execution Modal L40S zero-shot `dinov2_vitb14_reg` + `WPHC` GPU (69,4 s), diagnostic complet E001 et preparation des modules Phase 2 (`sim_microrelief.py`, `models.py`, scripts Vulcan `cluster/`).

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

## Prochaines etapes

1. Verifier les resultats Phase 1 avec `@critic` apres commit propre sur `feat/v1-dino-relief`.
2. Lancer le duel Phase 2 (`SpecFreeDINOv2DoRA` vs `ScratchMicroReliefCNN`) sur Modal L40S (~15-20 min, budget ~0,50-0,70 $) et mesurer `rock` (`K = 1/1`) et `sneakers` d4 (`ARI >= 0,55`, `mIoU >= 0,50`, `mSym >= 0,40`).
3. Integrer la meilleure branche micro-relief dans le pipeline multi-materiaux complet Phase 3 (6 scenes d8 `V = 8` et `V = 1`, `rock`/`s04`/`s06b`/spheres, `s03` recolore, `sneakers` d4) + finaliser les scripts Vulcan `.sbatch`.
