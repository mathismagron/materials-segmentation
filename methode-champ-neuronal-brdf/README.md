# Methode `champ-neuronal-brdf` (`Coarsened-SurfNBRDF`)

Inversion physique et neuronale differentiable par objet (zero dataset d'entrainement, zero ecart
simulation-vers-reel) sur GPU L40S, basee sur le Blueprint 4 (`Coarsened-SurfNBRDF`) et la Piste 4
(`RT-VarPro-MDL`).

## Principe

1. **Extraction de cache de surfels et de rayons calibres (`src/surf_nbrdf/cache.py`, `raycast.py`)** :
   - Decoupage purement geometrique en surfels compacts (`1,6 mm`, preservant les plis vifs `> 35 deg`),
     zero entree couleur pour une invariance exacte a la recoloration diffuse (P1).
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
   - Competition mutuellement exclusive entre slots **Dielectriques** (`rho_d >= 0` libre, Fresnel
     achromatique `F0 * c_illum`) et **Conducteurs** (`rho_d == 0`, Fresnel RVB chromatique Q14).
   - BRDF multi-lobes (GGX anisotrope + 2e lobe large + sheen textile Charlie + petit MLP residuel
     borne de Rusinkiewicz) + perte robuste Student-t (`nu = 10`) + perte censuree Tobit sur pics satures.
   - Champ de rugosite libre `u_i` regularise par energie **biharmonique plaque mince a noyau affine
     exact** (`L_aff u == 0` sur toute rampe affine, absorbant `s06b` en `K = 1` contre toute coupe
     hierarchique).
   - Validation par blocs tenus a part (`D_val`) + regle temperee a tolerance `delta` + protection
     locale sur support actif `Omega_act` (calibre strictement hors banc sur `rock`, spheres de
     calibration et 3 coupons nuls analytiques).

## Etat

- **2026-12-21** (`feat/v1-surf-nbrdf`) :
  - Ce qui marche : chaine complete implementee, 5/5 tests unitaires passes (`uv run pytest -v`),
    12 caches V=8 extraits (`verite_open_count == 0`), campagne Phase 1 V=8 executee sur Modal L40S
    (`phase1_v8_v3`, 17m41s, `verite_open_count == 0`, `ARI = 0,473`, `mIoU = 0,601`, `mSym = 0,505`,
    `F1_b1 = 0,338` sur les 6 scenes multi-materiaux d8, `s01 = 0,962`, `s03 = 0,791` avec
    `|Delta ARI| = 0,021` en recoloration, `s07_bol = 0,573`, `s06a = 0,462` avec `acier = 0,639`,
    `K = 1/1` sur `rock` et les 2 spheres de calibration separees d'un facteur `10,5x`).
  - Ce qui reste a faire (Phase 2) : reduire la penalite de frontiere `pen_s` qui bloque `moka_pot`
    a `K = 1`, initialiser des conducteurs chromatiques pour l'or (`s06a`) et le laiton (`moka_pot`),
    stabiliser la bande de `s02c` (`ruban_1_k2` detecte deja 134 surfels) et les bords de `s04`/`s06b`,
    evaluer `V = 1` et `sneakers` d4.

## Commandes

Depuis `methode-champ-neuronal-brdf/` (avec `MATERIALS_SEG_DATA` defini) :

```powershell
uv sync --python 3.13
uv run pytest -v
uv run python -m surf_nbrdf.cli extraire --cache-dir runs/cache --n-vues 8 --avec-recoloration
uv run python -m surf_nbrdf.cli calibrer --cache-dir runs/cache --sortie runs/phase1_v8_v3 --n-vues 8
uv run python -m surf_nbrdf.cli predire --cache-dir runs/cache --sortie runs/phase1_v8_v3 --n-vues 8
uv run python -m surf_nbrdf.cli noter --sortie runs/phase1_v8_v3 --n-vues 8
```

Sur Modal L40S (depuis `methode-champ-neuronal-brdf/`, caches deja televerses dans le volume
`matseg-nbrdf-data`) :

```powershell
$env:MODAL_PROFILE = "xelemasmurf"
$env:PYTHONIOENCODING = "utf-8"
modal run --profile xelemasmurf modal_runner.py --gpu L40S --run-name phase1_v8_v3 --n-vues 8 --steps-stage1 320 --steps-polish 80
modal volume get --profile xelemasmurf --force matseg-nbrdf-out /phase1_v8_v3 runs/
```

Sur Vulcan (SLURM, sans `rtree`, sans `eigvalsh` cuSOLVER) :

```bash
mkdir -p runs/logs && sbatch cluster/surf_nbrdf_vulcan.sbatch runs/vulcan_v8 8
```
