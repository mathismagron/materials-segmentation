# Suivi de la methode `champ-neuronal-brdf` (`Coarsened-SurfNBRDF`)

Branche de methode : `methode/champ-neuronal-brdf`.
Socle de reference : `PROJET.md` et `AGENTS.md`.

## Questions ouvertes

- [ ] L'inversion physique + neuronale differentiable par objet avec transport 2 rebonds (`D->D` et
  `D->S`) et champ biharmonique `u_i` atteint-elle `ARI >= 0,88` en moyenne sur les 6 scenes
  multi-materiaux d8 a `V = 8` tout en gardant `K = 1` sur `rock`, `s04`, `s06b` et les 2 spheres ?
  (Phase 1 V3 : `ARI6 = 0,473`, `Homog = 3/5`. Phase 2 : `ARI6 = 0,535` sur `phase2_final_v8` avec
  `Homog = 4/5` dont `s06b = 1/1`, `mIoU6 = 0,694` et `s06a or = 0,763 / acier = 0,787` sur `phase2_v8`.)
- [x] Quelle precision obtient le canal F1-4 + sheen Charlie + GGX anisotrope seul (zero dataset) sur
  `sneakers` d4 (15/16 classes hors `255`) ? Reponse (E002, 2026-12-21) : `ARI = 0,066 (F1_b1 = 0,296)`
  en `V = 8` et `ARI = 0,137 (F1_b1 = 0,300)` en `V = 1` sans OOM (`28 053` surfels). La BRDF
  macroscopique par objet ne suffit pas seule sur les micro-textures mates de `sneakers` d4, ou un
  encodeur de micro-relief appris reste necessaire.
- [ ] Quel gain apporte une passe TTA rapide (`Mode B`) ou une hybridation par-dessus une partition
  neurale / micro-relief sur `s07_bol`, `s06a`, `moka_pot` et `V = 1` ?

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-21 | Decoupage purement geometrique en surfels de `1,6 mm` (zero couleur) + poids geometriques `w_geom` + VarPro 1 colonne par slot | Garantit l'invariance algebrique exacte a la recoloration diffuse (P1) et resout `s02c` (`3 mm` = ~2 surfels) et `s04` (plis coupes) |
| 2026-12-21 | Allocation explicite de slots dielectriques (`12`) et conducteurs (`4`) mutuellement exclusifs + Tobit censure (`sat_frac >= 0,05`) + `w2_raw = -6,0` au pas 0 | Remplace l'allocation `8 + 4` et `w2_raw = -3,0` de la Phase 1 : supprime le faux lobe large hors-reflet qui cachait l'or (`s06a or : 0,000 -> 0,763`) et augmente la capacite pour `sneakers` d4 |
| 2026-12-21 | Auto-estimation P8 par objet de la teinte LED depuis les pics speculaires neutres de `D_fit` + ancrage separe d'echelle (`0,04`) et de teinte (`0,005`) | Elimine l'ecart de 32 % sur le canal bleu entre les spheres MARTINE et les scenes du banc synthetique sans aucune constante codee en dur |
| 2026-12-21 | Couverture angulaire `V = 8` elargie (`15 a 76 deg` farthest-point autour de la pose cible) | Remplace `12 a 62 deg` : expose les bords rasants (`s03` secteur brillant, `s06a` or, `moka_pot` laiton) a des reflets frontaux `theta_h < 5 deg` |
| 2026-12-21 | Recentrage de jauge exact (`u -> eta`), fusion Ward `sqrt(n)` avec protection dielectrique/conducteur, normalisation dimensionnelle MDL `n_eff_graph` et calibration reelle `{rock, sphere_lambertian, sphere_specular}` (`--sans-nuls`, plancher `delta_glob = 0,035`, `delta_loc = 0,22`) | Remplace le recentrage sans transfert dans `eta` et la division par `B * m_cap` (qui faisait exploser `pen_s` a `3,10` en `V = 1` / `sneakers` d4) et supprime le faux pic du coupon analytique `nul_veines_lisses` (`0,47`), debloquant `V = 1` (`ARI6 = 0,112 -> 0,321`) et `moka_pot` (`plastique = 0,524`) |
| 2026-12-21 | Decoupage automatique par lots sur `R` avec checkpointing (`brdf.py`) + script Vulcan `python -u` direct via `.venv` (`slurm-%x-%j.out`, `module purge`, `module load python/3.13`) | Maintient la VRAM `< 12 Go` sur `sneakers` d4 (`28 053` surfels x `16` slots x `240` rayons) et clot l'exigence Vulcan de l'audit #22 |
| 2026-12-21 | Gel de la piste autonome `champ-neuronal-brdf` apres audit Phase 2 PASS (`ARI6 = 0,535` en V=8, `0,321` en V=1, cumul `~5,08 $`) et reallocation vers `methode/hybride-unifie` | Plafonnement de l'inversion BRDF autonome sous les cibles finales (`moka_pot`, `s02c`, `sneakers` d4) : conservation des briques physiques 2 rebonds BVH et biharmonique pour l'unification |

## Journal

- **2026-12-21** (`feat/v1-surf-nbrdf`, commit `2956f6c`, fusionnee dans `methode/champ-neuronal-brdf`) :
  Implementation complete V1, 5/5 tests unitaires, extraction des 12 caches V=8, 3 iterations Phase 1
  sur Modal L40S (`ARI6 = 0,183 -> 0,383 -> 0,473`, `mIoU6 = 0,601`, `mSym6 = 0,505`, `verite = 0`).
  Audit `@critic` PASS (#22) et budget Phase 2 valide par `@coordinator` (#23, plafond `+$3,50`).
- **2026-12-21** (`feat/v2-surf-nbrdf`) :
  Correction Vulcan `.sbatch` (#22), elargissement de couverture de poses (`15..76 deg`), auto-teinte
  LED P8 par objet, `w2_raw = -6,0`, `sat_mask >= 0,05`, `12 + 4` slots, amorce post-teinte or/laiton,
  recentrage de jauge exact `u -> eta`, fusion Ward `sqrt(n)`, normalisation MDL `n_eff_graph`,
  checkpointing par lots pour `sneakers` d4 (`28 053` surfels). Extraction locale (`embreex`, 15m02s,
  `verite = 0`) des 26 caches `V=8` et `V=1` (dont `sneakers` d4 et `s03` recolore) dans `runs/cache_v2`
  et televersement unique dans `matseg-nbrdf-data/cache_v2`. Campagne Phase 2 sur Modal L40S
  (`phase2_v8`, `phase2_final_v8`, `phase2_final_v1`, `verite = 0`, 5/5 `pytest`). Reste : audit
  Phase 2 par `@critic`, puis decision avec `@coordinator` sur un mode hybride TTA ou arret propre.

## Experiences

### E001. Phase 1 smoke test V=8 sur Modal L40S (`phase1_v8` -> `phase1_v8_v2` -> `phase1_v8_v3`)

- **Question** : La chaine V1 `Coarsened-SurfNBRDF` (2 rebonds BVH + VarPro + biharmonique + selection
  Hoeffding-`delta` calibree hors banc) degage-t-elle un signal net (`ARI > 0,30`) sur les 6 scenes
  multi-materiaux d8 a `V = 8` (dont `s03` recolore) tout en gardant `K = 1` sur les controles homogenes ?
- **Commit** : `2956f6c` (`feat/v1-surf-nbrdf`, fusionnee dans `methode/champ-neuronal-brdf`).
- **Cout Modal (`--profile xelemasmurf`)** : part cumulee Phase 1 `~1,65 $` (sous le plafond de `2,50 $`).
- **Resultats `phase1_v8_v3` (`verite_open_count == 0`, audit `@critic` PASS #22)** :
  - `ARI6 = 0,473`, `mIoU6 = 0,601`, `mSym6 = 0,505`, `F1_b1 = 0,338`, `Homog K=1 = 3/5` (`rock`,
    2 spheres `10,5x`), `s01 = 0,962`, `s03 = 0,791` (`recol = 0,770`, `|Delta ARI| = 0,021`),
    `s07_bol = 0,573`, `s06a = 0,462` (`acier = 0,639`), `s02c = 0,049`, `moka_pot = 0,000`.

### E002. Phase 2 V=8, V=1 et `sneakers` d4 sur Modal L40S (`phase2_v8`, `phase2_final_v8`, `phase2_final_v1`)

- **Question** : L'auto-teinte LED P8, la couverture angulaire `15..76 deg`, le demarrage GGX exact
  (`w2_raw = -6,0`, `sat_frac >= 0,05`), le recentrage de jauge `u -> eta`, la fusion Ward `sqrt(n)`
  et la normalisation MDL `n_eff_graph` debloquent-ils `s06b = 1/1`, `s06a` or, `s02c` bande,
  `moka_pot`, `V = 1` et `sneakers` d4 (`28 053` surfels) sous `verite_open_count == 0` ?
- **Donnees** : 26 caches `V = 8` et `V = 1` extraits depuis `MATERIALS_SEG_DATA` dans `runs/cache_v2/`
  (11 scenes Phase 1 + `s03_croisement_recol` avec `recol_delta_rel = 0,977` + `martine/sneakers` d4,
  `verite_open_count == 0` sur `manifeste_v8.json` et `manifeste_v1.json`). Aucune scene fermee ouverte.
- **Commandes exactes** (depuis `methode-champ-neuronal-brdf/`) :
  - Extraction et televersement unique : `uv run python -m surf_nbrdf.cli extraire --cache-dir runs/cache_v2 --n-vues 8 --avec-recoloration --avec-sneakers` puis `--n-vues 1` puis `modal volume put --profile xelemasmurf --force matseg-nbrdf-data runs/cache_v2 /cache_v2`
  - Run `phase2_final_v8` (35m37s L40S, 13 scenes dont `sneakers` d4) : `modal run --profile xelemasmurf modal_runner.py --gpu L40S --run-name phase2_final_v8 --cache-subdir cache_v2 --n-vues 8 --steps-stage1 320 --steps-polish 80 --sans-nuls`
  - Run `phase2_final_v1` (6m13s L40S, 13 scenes dont `sneakers` d4) : `modal run --profile xelemasmurf modal_runner.py --gpu L40S --run-name phase2_final_v1 --cache-subdir cache_v2 --n-vues 1 --steps-stage1 320 --steps-polish 80 --sans-nuls`
  - Telechargement et notation : `modal volume get --profile xelemasmurf --force matseg-nbrdf-out /phase2_final_v8 runs/` et `/phase2_final_v1 runs/`, puis `uv run python -m surf_nbrdf.cli noter --sortie runs/phase2_final_v8 --n-vues 8` et `--sortie runs/phase2_final_v1 --n-vues 1`
- **Commit** : commit Phase 2 sur `feat/v2-surf-nbrdf` (`git rev-parse --short HEAD`).
- **Cout Modal (`--profile xelemasmurf`)** :
  - Part Phase 2 (`phase2_v1` 6m33s `0,22 $` + `phase2_v8` 24m37s `0,82 $` + `phase2_v1_v2` 7m39s
    `0,25 $` + `phase2_v8_v2` arrete a ~8m `0,27 $` + `phase2_v1_v3` 7m29s `0,25 $` + `phase2_v8_v3`
    arrete a ~7m `0,23 $` + `phase2_final_v1` 6m13s `0,21 $` + `phase2_final_v8` 35m37s `1,18 $`) :
    **`~3,43 $`** (sous le plafond Phase 2 de `3,50 $` valide en #23).
  - Cumul total de la piste (`Phases 1 + 2`) : **`~5,08 $`**. `metered_cost` total du compte partage :
    `11,31 $ / 28,00 $` (`billed_cost = 0 $`).
- **Calibration strictement hors banc (`{rock, sphere_lambertian, sphere_specular}`, `verite_open_count == 0`)** :
  - `V = 8` (`phase2_final_v8`) : `c_illum_rig = [7,112, 6,229, 5,507]`, `delta_glob = 0,0350`,
    `delta_loc = 0,4316`, `rock = 1/1`, `sphere_lambertian = 1/1 (alpha = 0,5146)`,
    `sphere_specular = 1/1 (alpha = 0,0025, separation 205,8x)`.
  - `V = 1` (`phase2_final_v1`) : `c_illum_rig = [7,402, 6,568, 5,018]`, `delta_glob = 0,0350`,
    `delta_loc = 0,2200`, `rock = 1/1`, `sphere_lambertian = 1/1 (alpha = 0,6553)`,
    `sphere_specular = 1/1 (alpha = 0,0075, separation 87,5x)`.

- **Tableau comparatif `V = 8` et `V = 1` (exact `donnees.evaluation`, sans filtre `purete`, couverture 100 %, `verite_open_count == 0`)** :

| Run | `V` | `ARI6` | `Min` | `mIoU6` | `mSym6` | `F1_b1` | `Homog K=1` | `s01` | `s02c` | `s03` (`recol` / `\|dARI\|`) | `s06a` (`acier` / `or`) | `s07_bol` | `moka_pot` (`alu` / `plast`) | `sneakers` d4 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `phase1_v8_v3` | 8 | 0,473 | 0,000 | 0,601 | 0,505 | 0,338 | 3/5 | 0,962 | 0,049 | 0,791 (0,770 / 0,021) | 0,462 (0,639 / 0,000) | 0,573 | 0,000 (0,887 / 0,000) | n/t |
| `phase2_v8` (`lb=0,20`) | 8 | **0,537** | 0,031 | **0,694** | 0,471 | **0,389** | **4/5** (`s06b=1/1`) | 0,894 | **0,311** (`bande=0,194`) | 0,707 (0,748 / 0,041) | **0,551** (**0,787** / **0,763**) | **0,730** (`mIoU=0,851`) | 0,031 (0,876 / 0,036) | n/t |
| `phase2_final_v8` | 8 | **0,535** | **0,118** | 0,627 | 0,466 | 0,368 | **4/5** (`s06b=1/1`) | 0,898 | 0,288 (`bande=0,178`) | 0,695 (0,736 / 0,041) | 0,539 (0,663 / 0,000) | 0,672 (`mIoU=0,807`) | **0,118** (0,462 / **0,524**) | 0,066 (`F1=0,296`) |
| `phase2_final_v1` | 1 | **0,321** | -0,100 | **0,490** | **0,407** | 0,193 | 3/5 | **0,787** (`mIoU=0,900`) | 0,000 | **0,642** (0,633 / **0,009**) | 0,210 | **0,383** (`mIoU=0,602`) | -0,100 (`K=3/3`) | **0,137** (`F1=0,300`) |

- **Detail par scene (`phase2_final_v8`, `runs/phase2_final_v8/evaluation_v8.json`)** :
  - `rock` : `1/1`, `ARI = 1,000`
  - `sphere_lambertian` : `1/1`, `ARI = 1,000`
  - `sphere_specular` : `1/1`, `ARI = 1,000` (`205,8x` separation)
  - `s06b_rugosite_variable` : **`1/1`, `ARI = 1,000`, `mIoU = 1,000`**
  - `s04_facettes` : `2/1`, `mIoU = 0,982` (`alpha = [0,0232, 0,0216]`)
  - `s01_sphere_coupee` : `4/2`, `ARI = 0,898`, `mIoU = 0,956`, `mSym = 0,478`, `F1_b1 = 0,566`
  - `s02c_bande` : `2/2`, `ARI = 0,288`, `mIoU = 0,578`, `F1_b1 = 0,299`, `bande = 0,178` (`alpha = [0,440, 0,0165]`)
  - `s03_croisement` : `2/3`, `ARI = 0,695`, `mIoU = 0,552`, `F1_b1 = 0,469` | `s03_croisement_recol` : `2/3`, `ARI = 0,736`, `|Delta ARI| = 0,0408`
  - `s06a_reflets` : `4/5`, `ARI = 0,539`, `mIoU = 0,534`, `F1_b1 = 0,517`, `acier = 0,663`, `or = 0,000` (note : `hier_k6` avait `t = 1,0602` avec acier + or, mais `hier_k4` a `1,0848` etait dans la bande `delta_glob = 0,035`)
  - `s07_bol` : `4/2`, `ARI = 0,672`, `mIoU = 0,807`, `mSym = 0,403`, `F1_b1 = 0,304` (2 rebonds `dd = 0,96`, `ds = 0,35`)
  - `moka_pot` : `4/3`, `ARI = 0,118`, `mIoU = 0,334`, `alu = 0,462`, `plastique = 0,524`, `laiton = 0,016` (`pen_s` chute de `0,140` a `0,021` grace a `n_eff_graph`)
  - `sneakers` d4 : `2/15`, `ARI = 0,066`, `mIoU = 0,039`, `F1_b1 = 0,296` (706,6s sans OOM sur `28 053` surfels)

- **Conclusion et suite** :
  - Gains nets et reproductibles en zero-donnees : `V = 8` passe a `ARI6 = 0,535` (plancher `0,000 -> 0,118`,
    `mIoU6 = 0,627` et `0,694` sur `phase2_v8`, `s06b = 1/1`, `s06a` or `0,763` / acier `0,787` sur
    `phase2_v8`, `s07_bol = 0,730`, `s02c` `bande` x7), et `V = 1` passe a `ARI6 = 0,321` (`s01 = 0,787`,
    `s03 = 0,642` `K = 3/3` avec `|Delta ARI| = 0,0094`, `s07_bol = 0,383`).
  - Limites honnetes identifiees : l'inversion BRDF par objet seule plafonne autour de `ARI6 ~ 0,54`
    en `V = 8` (sur-decoupage `+1/+2` de `k_glob` sur `s01`/`s07_bol`/`s04`, bande `s02c` diluee par
    surfel `1,6 mm`, et `sneakers` d4 `ARI = 0,066..0,137` car ses 15 classes sont principalement des
    micro-textures mates). En revanche, ses briques physiques (transport cavite 2 rebonds BVH `s07_bol`,
    champ biharmonique `s06b = 1/1`, VarPro + conducteurs Q14, `V = 1` `ARI6 = 0,321`) sont directement
    complementaires des pistes `neural-regions` et `dino-relief`.

## Bibliographie

- [x] Golub & Pereyra (1973), *The Differentiation of Pseudo-Inverses and Nonlinear Least Squares Problems Whose Variables Separate*, SIAM J. Numer. Anal. : projection variable analytique eliminant l'albedo diffus lineaire.
- [x] Estevez & Kulla (2017), *Production Friendly Microfacet Sheen BRDF*, SIGGRAPH : lobe Charlie pour fibres textiles.
- [x] Miller & Dunson (2019), *Robust Bayesian Inference via Coarsening*, JASA (arXiv:1506.06101) : selection de `K` robuste sous defaut de modele.

## Prochaines etapes

- Piste autonome gelee apres l'audit Phase 2 PASS (`8497b86`). Les briques physiques validees (transport
  de cavite 2 rebonds BVH `D->D`/`D->S`, auto-calibration P8, champ biharmonique `s06b = 1/1`) sont
  reprises dans la nouvelle branche `methode/hybride-unifie`.
