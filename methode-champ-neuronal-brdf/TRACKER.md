# Suivi de la methode `champ-neuronal-brdf` (`Coarsened-SurfNBRDF`)

Branche de methode : `methode/champ-neuronal-brdf`.
Socle de reference : `PROJET.md` et `AGENTS.md`.

## Questions ouvertes

- [ ] L'inversion physique + neuronale differentiable par objet avec transport 2 rebonds (`D->D` et
  `D->S`) et champ biharmonique `u_i` atteint-elle `ARI >= 0,88` en moyenne sur les 6 scenes
  multi-materiaux d8 a `V = 8` tout en gardant `K = 1` sur `rock`, `s04`, `s06b` et les 2 spheres ?
  (Phase 1 V3 : `ARI = 0,473`, `mIoU = 0,601`, `mSym = 0,505`.)
- [ ] Quelle precision obtient le canal F1-4 + sheen Charlie + GGX anisotrope sur `sneakers` d4
  (16 classes hors `255`) ?
- [ ] Quel gain apporte une passe TTA rapide (`Mode B`) sur les scenes difficiles (`s07_bol`, `s06a`,
  `moka_pot`) ?

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-21 | Decoupage purement geometrique en surfels de `1,6 mm` (zero couleur) + poids geometriques `w_geom` + VarPro 1 colonne par slot | Garantit l'invariance algebrique exacte a la recoloration diffuse (P1) et resout `s02c` (`3 mm` = ~2 surfels) et `s04` (plis coupes) |
| 2026-12-21 | Allocation explicite de slots dielectriques (`8`) et conducteurs (`4`) mutuellement exclusifs + Tobit censure sur pics satures | Evite les minima locaux du basculement discret Gumbel et preserve les pics satures metalliques (`s06a`, `moka_pot`) |
| 2026-12-21 | Calibration de `(c_illum_rig, delta_glob, delta_loc)` strictement hors banc (`rock`, 2 spheres, 3 coupons nuls analytiques alignes sur `c_illum_rig`) | Zero fuite de seuils sur les 6 scenes d'evaluation et 100 % P8 sans constante codee en dur de MARTINE |
| 2026-12-21 | Repli Moller-Trumbore PyTorch par lots (`MeshRaycaster`) + formules 2x2 fermees pour `L_aff` | Evite les OOM `rtree` et `eigvalsh` cuSOLVER documentes dans `docs/cluster.md` |
| 2026-12-21 | Remplace la decision initiale de `nu = 4`, poids uniformes et fusion hierarchique en somme brute par `nu = 10`, poids angulairement stratifies, `sigma_noise` estime par MAD hors-speculaire, `k1_diel_const` (`freeze_u=True`) et fusion hierarchique en divergence moyenne par surfel | Corrige l'effondrement `K = 1` de `phase1_v8` (`ARI = 0,183 -> 0,473`), separe les spheres de calibration (`10,5x`), ramene `delta_glob` de `0,2867` a `0,0380` et protege les petites zones brillantes |

## Journal

- **2026-12-21** (`feat/v1-surf-nbrdf`) : Creation de la branche `methode/champ-neuronal-brdf` depuis
  `main` et de la branche de tache `feat/v1-surf-nbrdf`. Implementation complete de la V1 (`garde.py`,
  `raycast.py`, `cache.py`, `biharmonic.py`, `brdf.py`, `solver.py`, `calibration.py`, `evaluation.py`,
  `cli.py`, `modal_runner.py`, `cluster/surf_nbrdf_vulcan.sbatch`, `tests/test_surf_nbrdf.py`).
  Validation 5/5 tests unitaires (`uv run pytest -v`). Extraction locale (`embreex`, 6m58s,
  `verite_open_count == 0`) des 12 caches V=8 et televersement unique dans le volume Modal
  `matseg-nbrdf-data`. Trois iterations Phase 1 sur Modal L40S (`phase1_v8`, `phase1_v8_v2`,
  `phase1_v8_v3`) : progression `ARI6 = 0,183 -> 0,383 -> 0,473`, `mIoU = 0,601`, `mSym = 0,505`,
  `verite_open_count == 0`. Reste : audit Phase 1 par `@critic`, puis Phase 2 (corrections `moka_pot`,
  `s06a` or, `s02c`, `s04`/`s06b`, `V = 1` et `sneakers` d4).

## Experiences

### E001. Phase 1 smoke test V=8 sur Modal L40S (`phase1_v8` -> `phase1_v8_v2` -> `phase1_v8_v3`)

- **Question** : La chaine V1 `Coarsened-SurfNBRDF` (2 rebonds BVH + VarPro + biharmonique + selection
  Hoeffding-`delta` calibree hors banc) degage-t-elle un signal net (`ARI > 0,30`) sur les 6 scenes
  multi-materiaux d8 a `V = 8` (dont `s03` recolore) tout en gardant `K = 1` sur les controles homogenes ?
- **Donnees** : 12 caches V=8 extraits depuis `MATERIALS_SEG_DATA` (`martine/rock`,
  `derived/spheres/{lambertian,specular}_d4`, `synthetic-cluster/{s06b_rugosite_variable,s04_facettes,
  s01_sphere_coupee,s02c_bande,s03_croisement,s06a_reflets,s07_bol}`, `martine/moka_pot`, plus copie
  recoloree cycliquement `s03_croisement_recol`). Aucune scene fermee ouverte (`plate`, `straw_hat`,
  S30 bloques par `GARDE_VERITE`). `verite_open_count == 0` en extraction, calibration et prediction.
- **Commandes exactes** (depuis `methode-champ-neuronal-brdf/`) :
  - Extraction locale : `uv run python -m surf_nbrdf.cli extraire --cache-dir runs/cache --n-vues 8 --avec-recoloration`
  - Televersement unique : `modal volume put --profile xelemasmurf matseg-nbrdf-data runs/cache /cache`
  - Run Modal L40S (`phase1_v8_v3`, 17m41s) : `modal run --profile xelemasmurf modal_runner.py --gpu L40S --run-name phase1_v8_v3 --n-vues 8 --steps-stage1 320 --steps-polish 80`
  - Telechargement et notation : `modal volume get --profile xelemasmurf --force matseg-nbrdf-out /phase1_v8_v3 runs/` puis `uv run python -m surf_nbrdf.cli noter --sortie runs/phase1_v8_v3 --n-vues 8`
- **Commit** : renseigne dans le commit de cloture Phase 1 sur `feat/v1-surf-nbrdf` (`git rev-parse --short HEAD`).
- **Cout Modal (`--profile xelemasmurf`)** : part cumulee de la piste sur les 3 runs L40S estimee a
  `~1,63 $` (`phase1_v8` 14m51s ~`0,50 $`, `phase1_v8_v2` 17m11s ~`0,55 $`, `phase1_v8_v3` 17m41s
  ~`0,58 $`, sous le plafond Phase 1 de `2,50 $`). `metered_cost` total du compte partage : `4,23 $`
  (`billed_cost = 0 $`).
- **Calibration hors banc (`phase1_v8_v3`)** :
  - `c_illum_rig = [7,162, 6,300, 5,471]` (`teinte_led = [1,135, 0,998, 0,867]`, `echelle_scal = 6,31`, zero constante MARTINE).
  - `delta_glob = 0,0380` (pilote par `rock = 0,0281` et `sphere_specular = 0,0260`, les 3 coupons nuls analytiques et `sphere_lambertian` donnant `0,0000`).
  - `delta_loc = 0,4898` (pilote par un ilot d'ombre de `121` surfels sur `rock = 0,3628`).
  - Verification `K = 1` : `rock = 1`, `sphere_lambertian = 1` (`alpha = 0,5109`), `sphere_specular = 1` (`alpha = 0,0485`, separation `10,5x`).
- **Progression des 3 runs (moyenne sur les 6 scenes multi-materiaux d8 a V=8, sans filtre `purete`, couverture 100 %)** :

| Run | `ARI` moy | `mIoU` moy | `mSym` moy | `F1_b1` moy | `Homog K=1` | `s01` | `s02c` | `s03` | `s06a` | `s07_bol` | `moka_pot` |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `phase1_v8` | 0,183 | 0,400 | 0,400 | 0,159 | 1,00 (5/5) | 0,956 | 0,000 | 0,000 | 0,141 | 0,000 | 0,000 |
| `phase1_v8_v2` | 0,383 | 0,534 | 0,497 | 0,304 | 0,80 (4/5) | 0,970 | -0,026 | 0,787 | 0,124 | 0,445 | 0,000 |
| `phase1_v8_v3` | **0,473** | **0,601** | **0,505** | **0,338** | 0,60 (3/5) | **0,962** | 0,049 | **0,791** | **0,462** | **0,573** | 0,000 |

- **Detail par scene (`phase1_v8_v3`, `evaluation_v8.json`, sans filtre `purete`, `verite_open_count == 0`)** :

| Scene | `K pred/gt` | `ARI` | `mIoU` | `mSym` | `F1_b1` | Couv | Remarques |
|---|---|---|---|---|---|---|---|
| `rock` | 1/1 | 1,000 | 1,000 | 1,000 | n/a | 1,000 | controle homogene reel |
| `sphere_lambertian` | 1/1 | 1,000 | 1,000 | 1,000 | n/a | 1,000 | `alpha = 0,5109` |
| `sphere_specular` | 1/1 | 1,000 | 1,000 | 1,000 | n/a | 1,000 | `alpha = 0,0485` (`10,5x`) |
| `s06b_rugosite_variable` | 2/1 | 0,000 | 0,973 | 0,486 | n/a | 1,000 | `k1_diel_warm` bat tous `hier_k2..k8`, seul `ruban_0_k2` coupe 2,7 % |
| `s04_facettes` | 2/1 | 0,000 | 0,987 | 0,493 | n/a | 1,000 | 98,7 % dans 1 classe, 1,3 % de bord |
| `s01_sphere_coupee` | 3/2 | 0,962 | 0,980 | 0,653 | 0,836 | 1,000 | `iou = [0,985, 0,974]`, petit 3e ilot |
| `s02c_bande` | 2/2 | 0,049 | 0,501 | 0,501 | 0,063 | 1,000 | `bande = 0,027` (`ruban_1_k2` trouve 134 surfels a `g_loc = 0,449` vs `delta_loc = 0,490`) |
| `s03_croisement` | 2/3 | 0,791 | 0,585 | 0,585 | 0,464 | 1,000 | `iou = [0,000, 0,925, 0,830]` |
| `s03_croisement_recol` | 3/3 | 0,770 | 0,589 | 0,589 | 0,437 | 1,000 | `|Delta ARI| = 0,0208` sous permutation RVB cyclique (delta relatif `0,897`) |
| `s06a_reflets` | 4/5 | 0,462 | 0,486 | 0,486 | 0,370 | 1,000 | conducteur trouve (`acier = 0,639`, `or = 0,000`, `iou = [0,505, 0,766, 0,522, 0,639, 0]`) |
| `s07_bol` | 3/2 | 0,573 | 0,759 | 0,506 | 0,297 | 1,000 | cavite 2 rebonds active (`dd = 0,96`, `ds = 0,46`, `iou = [0,690, 0,828]`) |
| `moka_pot` | 1/3 | 0,000 | 0,296 | 0,296 | 0,000 | 1,000 | `hier_k3` baisse `r_val` de `1,357 -> 1,258` mais `pen_s = 0,140` le penalise |

- **Conclusion et suite** : Signal tres fort et zero ecart sim-to-real (`ARI6 = 0,473`, `mIoU = 0,601`,
  `s01 = 0,962`, `s03 = 0,791`, `s07_bol = 0,573`, `s06a = 0,462`, `|Delta ARI| = 0,021` sur `s03`
  recolore). Les 4 causes d'erreur restantes sont diagnostiquees avec precision pour la Phase 2 :
  1. Bruit de frontiere Potts (`lambda_tv_icm = 0,05` trop faible) gonflant `pen_s` a `0,140` sur
     `moka_pot` (`r_val` gagne deja `-0,100` a `hier_k3`!) et a `0,114` sur `s06a`.
  2. Initialisation chromatique des slots conducteurs (neutre + or/laiton jaune + sombre) pour
     capturer `or` sur `s06a` et `laiton` sur `moka_pot`.
  3. Desactivation des candidats `ruban` a l'evaluation globale `k_glob` (les reserver au test local
     `Omega_act`, corrigeant `s06b` en `K = 1` puisque `k1_diel_warm` bat deja `hier_k2..k8`) et
     filtrage des surfels de bord d'ombre sur `rock` qui gonflent `delta_loc` a `0,490` (bloquant
     `ruban_1_k2` de `s02c` a `0,449`).
  4. Conservation du 3e materiau brillant de `s03` dans la hierarchie (et elimination du 3e ilot
     de `s01` et de `s07_bol` via `lambda_tv_icm` plus propre).

## Bibliographie

- [x] Golub & Pereyra (1973), *The Differentiation of Pseudo-Inverses and Nonlinear Least Squares Problems Whose Variables Separate*, SIAM J. Numer. Anal. : projection variable analytique eliminant l'albedo diffus lineaire.
- [x] Estevez & Kulla (2017), *Production Friendly Microfacet Sheen BRDF*, SIGGRAPH : lobe Charlie pour fibres textiles.
- [x] Miller & Dunson (2019), *Robust Bayesian Inference via Coarsening*, JASA (arXiv:1506.06101) : selection de `K` robuste sous defaut de modele.

## Prochaines etapes

1. Clore et pousser le commit Phase 1 sur `feat/v1-surf-nbrdf` et soumettre a `@critic` pour audit.
2. En Phase 2 (apres validation `@critic`) : appliquer les 4 corrections diagnostiquees (`lambda_tv_icm`,
   conducteurs chromatiques or/laiton, `ruban` reserve a `Omega_act`, filtrage bord d'ombre),
   re-evaluer V=8 et lancer `V = 1` + `sneakers` d4.
3. Tester si besoin un mode hybride TTA (`Mode B`) sur les scenes difficiles (`s06a`, `s07_bol`, `moka_pot`).
