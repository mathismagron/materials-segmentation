# Methode `champ-neuronal-brdf` (`Coarsened-SurfNBRDF`)

Inversion physique et neuronale differentiable par objet (zero dataset d'entrainement, zero ecart
simulation-vers-reel) sur GPU L40S, basee sur le Blueprint 4 (`Coarsened-SurfNBRDF`) et la Piste 4
(`RT-VarPro-MDL`).

## Principe

1. **Extraction de cache de surfels et de rayons calibres (`src/surf_nbrdf/cache.py`, `raycast.py`)** :
   - Decoupage purement geometrique en surfels compacts (`1,6 mm`, preservant les plis vifs `> 35 deg`),
     zero entree couleur pour une invariance exacte a la recoloration diffuse (P1).
   - Selection de `V` vues farthest-point couvrant `15 a 76 deg` autour de la pose cible (couvre
     l'ensemble des normales visibles jusque sur les bords rasants, 100 % P8).
   - Ombres portees exactes vers les LED (`0 < t < d_led - 0,15 mm`) + occlusion geometrique du plateau
     tournant estimee depuis les poses cameras (100 % P8, `M` LED dynamique).
   - Transport de cavite 2 rebonds BVH pre-trace (`D->D` sur 64 rayons hemispheriques + `D->S` par
     cones miroirs sur 512 macro-facettes) ciblant les cavites concaves (`s07_bol`, `moka_pot`).
   - Calibration globale robuste des `M` gains LED strictement sur `D_fit` (decoupe en carre latin
     `64 paves spatiaux x 4 groupes LED`).
   - Extracteur lineaire hors-speculaire de micro-pentes F1-4 (invariant aux imprimes plats vernis).
2. **Inversion differentiable par objet sur GPU (`src/surf_nbrdf/brdf.py`, `biharmonic.py`, `solver.py`)** :
   - Projection Variable exacte de Golub-Pereyra (1 DDL par canal, poids strictement geometriques
     stratifies angulairement) eliminant analytiquement l'albedo diffus `rho_d` a chaque passe avant.
   - Auto-estimation P8 par objet de la teinte chromatique des LED depuis les pics speculaires neutres
     de `D_fit`, puis amorce post-teinte des conducteurs chromatiques (acier neutre, or chaud, laiton).
   - Competition mutuellement exclusive entre slots **Dielectriques** (`12` slots, `rho_d >= 0` libre,
     Fresnel achromatique `F0 * c_illum`) et **Conducteurs** (`4` slots, `rho_d == 0`, Fresnel RVB
     chromatique Q14).
   - BRDF multi-lobes (GGX anisotrope + 2e lobe large demarre quasi nul + sheen textile Charlie + petit
     MLP residuel borne de Rusinkiewicz) + perte Student-t (`nu = 10`) + perte censuree Tobit (`sat_frac >= 0,05`)
     + decoupage automatique par lots avec checkpointing (`< 12 Go` VRAM sur `sneakers` d4 `28 053` surfels).
   - Champ de rugosite libre `u_i` regularise par energie **biharmonique plaque mince a noyau affine
     exact** avec recentrage de jauge exact (`u -> eta`, absorbant `s06b` en `K = 1`).
   - Fusion hierarchique Ward `sqrt(n)` + protection de famille dielectrique/conducteur, normalisation
     dimensionnelle `n_eff_graph` du code structurel MDL (invariante en `V = 1`, `V = 8` et `d4`),
     validation par blocs tenus a part (`D_val`) et protection locale minoritaire (`Omega_act <= 25 %`)
     calibrees strictement hors banc sur `{rock, sphere_lambertian, sphere_specular}`.

## Etat

- **2026-12-21 (Phase 1, `2956f6c`, fusionnee dans `methode/champ-neuronal-brdf`)** :
  - Audit `@critic` PASS (#22) : `V=8` `ARI6 = 0,473`, `mIoU6 = 0,601`, `mSym6 = 0,505`, `F1_b1 = 0,338`,
    `verite_open_count == 0`, `s01 = 0,962`, `s03 = 0,791` (`|Delta ARI| = 0,021`), `s07_bol = 0,573`,
    `s06a = 0,462` (`acier = 0,639`).
- **2026-12-21 (Phase 2, `feat/v2-surf-nbrdf`)** :
  - Ce qui marche : 5/5 tests unitaires passes (`uv run pytest -v`), script Vulcan corrige (`python -u`
    direct via `.venv`, `module purge`, `module load python/3.13`, `slurm-%x-%j.out`, zero `uv`),
    26 caches `V=8` et `V=1` (dont `sneakers` d4 `28 053` surfels sans OOM) extraits et evalues sur
    Modal L40S (`verite_open_count == 0` partout) :
    - `phase2_final_v8` (`V = 8`, calibration reelle `{rock, sphere_lambertian, sphere_specular}`,
      `spheres_sep = 205,8x`) : **`ARI6 = 0,535` (plancher `0,118`, `mIoU6 = 0,627`, `F1_b1 = 0,368`)**,
      `Homog K=1 = 4/5` (`rock`, 2 spheres, **`s06b = 1/1`**, `s04 mIoU = 0,982`), `s01 = 0,898`,
      `s07_bol = 0,672 (mIoU = 0,807)`, `s03 = 0,695` (`recol = 0,736`), `s06a = 0,539 (acier = 0,663)`,
      `s02c = 0,288 (bande = 0,178)`, `moka_pot = 0,118 (plastique = 0,524, alu = 0,462)`,
      `sneakers` d4 `V=8` `ARI = 0,066 (F1_b1 = 0,296)`.
    - `phase2_v8` (etape intermediaire `lambda_biharm = 0,20`) : **`ARI6 = 0,537`, `mIoU6 = 0,694`,
      `F1_b1 = 0,389`**, **`s06a acier = 0,787` et `or = 0,763`**, **`s07_bol = 0,730 (mIoU = 0,851)`**,
      **`s06b = 1/1`**, **`s02c bande = 0,194 (F1_b1 = 0,380)`**.
    - `phase2_final_v1` (`V = 1`, vue unique, 13 scenes dont `sneakers` d4) : **`ARI6 = 0,321`,
      `mIoU6 = 0,490`, `mSym6 = 0,407`**, `s01 = 0,787 (mIoU = 0,900)`, **`s03 = 0,642 (K = 3/3)`
      avec recoloration `0,633 (K = 3/3, |Delta ARI| = 0,0094)`**, `s07_bol = 0,383 (mIoU = 0,602)`,
      `sneakers` d4 `V=1` `ARI = 0,137 (F1_b1 = 0,300)`.
  - Ce qui reste a ameliorer : sur-decoupage residuel (`+1 a +2` classes sur `s01`, `s07_bol`, `s04`
    du fait d'un `delta_glob` bas par rapport a la fusion Ward), rappel sur `sneakers` d4 (micro-relief
    F1-4 insuffisant seul sans encodeur micro-texture appris, piste complementaire pour hybridation TTA).

## Commandes

Depuis `methode-champ-neuronal-brdf/` (avec `MATERIALS_SEG_DATA` defini) :

```powershell
uv sync --python 3.13
uv run pytest -v
uv run python -m surf_nbrdf.cli extraire --cache-dir runs/cache_v2 --n-vues 8 --avec-recoloration --avec-sneakers
uv run python -m surf_nbrdf.cli calibrer --cache-dir runs/cache_v2 --sortie runs/phase2_final_v8 --n-vues 8 --sans-nuls
uv run python -m surf_nbrdf.cli predire --cache-dir runs/cache_v2 --sortie runs/phase2_final_v8 --n-vues 8
uv run python -m surf_nbrdf.cli noter --sortie runs/phase2_final_v8 --n-vues 8
```

Sur Modal L40S (depuis `methode-champ-neuronal-brdf/`, caches televerses dans `matseg-nbrdf-data/cache_v2`) :

```powershell
$env:MODAL_PROFILE = "xelemasmurf"
$env:PYTHONIOENCODING = "utf-8"
modal run --profile xelemasmurf modal_runner.py --gpu L40S --run-name phase2_final_v8 --cache-subdir cache_v2 --n-vues 8 --steps-stage1 320 --steps-polish 80 --sans-nuls
modal run --profile xelemasmurf modal_runner.py --gpu L40S --run-name phase2_final_v1 --cache-subdir cache_v2 --n-vues 1 --steps-stage1 320 --steps-polish 80 --sans-nuls
modal volume get --profile xelemasmurf --force matseg-nbrdf-out /phase2_final_v8 runs/
modal volume get --profile xelemasmurf --force matseg-nbrdf-out /phase2_final_v1 runs/
```

Sur Vulcan (SLURM hors ligne, sans `uv`, sans `rtree`, sans `eigvalsh` cuSOLVER) :

```bash
sbatch cluster/surf_nbrdf_vulcan.sbatch runs/vulcan_v8 8
```
