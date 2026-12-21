# Methode reseau-regions

Segmentation de materiaux sous eclairages multiples par **encodeur neuronal physique sur graphe de regions de 2 mm** (`RegionPhysGNN`).

Cette methode repond au probleme defini dans [`PROJET.md`](../PROJET.md) (P1 a P8, Q14 a Q16). Elle s'appuie sur trois briques :

1. **Substrat photometrique dense de 2 mm** (`geo` et `geo_albedo`) avec lancer de rayons d'ombres portees borne `t < d_led` + plan plateau (`embreex` localement, repli Moller-Trumbore par paquets sur Vulcan sans `rtree`), calibration globale IRLS Huber des gains LED (P8), echelle physique mesuree dynamiquement sur les spheres de calibration, profils angulaires a deux plis de LED sans diffus (`B = 7` tranches), comptage des pics satures, chromaticite speculaire Q14 et micro-pentes multi-echelles F1-4 aveugles a la couleur (palier `d4`).
2. **Reseau neuronal physique sur graphe d'adjacence (`RegionPhysGNN`)**, strictement aveugle a l'albedo diffus, entraine sur un simulateur GPU a la volee de graphes complets de regions 3D (`0 Go` d'EXR Blender, aucune lecture de `banc-synthese/` ni `verite/`).
3. **Solveur hierarchique sans mur Multicut** : agglomeration locale RAG-1 ponderee par confiance hors bande aveugle et sensible a la derive continue (`s06b`), absorption bornee des micro-eclats d'arete (`s04`), fusion non locale RAG-2 sur statistiques regroupees a comptages canoniques, couverture Q16 a 100 %. Seuils calibres exclusivement hors banc (`rock` + 2 spheres de calibration).

## Etat

- **2026-12-21 (E002, Phase 2)** : `RegionPhysGNN` V2 (6 couches GAT, 3,75 M params, canaux `bin 0/1/2` non dilues, tranches 100 % saturees visibles, 4 199 pas L40S en 22 min) + solveur RAG-1 anti-fuite + RAG-2 agglomeratif exact O(1) (`verite_open_count = 0`, couverture Q16 `= 1,000`, `4/4` tests passes) :
  - **Hybride (`v8_geo_albedo_vp35`)** : **`ARI6 = 0,806` (plancher `0,580`), `mIoU6 = 0,840`, `mSym6 = 0,730`, `F1_b1 = 0,727`** (`s03 = 0,986`, `s01 = 0,909`, `s07_bol = 0,876`, `moka_pot = 0,871` [`alu = 0,973`, `plastique = 0,927`, `laiton = 0,786`], `s02c = 0,617`, `s06a = 0,580`).
  - **Pur neuronal (`v8_geo_vp00` / `v8_geo_albedo_vp00`)** : **`ARI6 = 0,683` (`mSym = 0,692`) / `0,658`** (`s03 = 0,985`, recolore `|Delta ARI| = 0,0034` en `geo` et `0,0113` en `geo_albedo` avec `K = 3/3`, `s01 = 0,960`, `s07_bol = 0,876`).
  - **Homogenes (`100 % K = 1/1`)** : `rock`, `s04_facettes`, `s06b_rugosite_variable` et les 2 spheres de calibration (separees a `0,814`) en `V = 8` et `V = 1`.
  - **`V = 1` et `sneakers` d4** : `s07_bol` atteint deja `ARI = 0,689` (`mSym = 0,838`, `K = 2/2`) en `V = 1` et `sneakers` d4 atteint `ARI = 0,164` (`F1_b1 = 0,270`). Phase 3 (E003) en cours pour fermer les 4 ecarts sim-a-reel sur `V = 1`, `sneakers` d4, `moka_pot` pur neuronal et `s06a`/`s02c`. Voir `TRACKER.md`.
- **2026-12-21 (E001, Phase 1, valide PASS)** : premiere version 4 couches (`ARI6 = 0,331`, `mSym = 0,451`, `K = 1/1` sur `rock`/`s04`/`s06b`/spheres).

## Installation et commandes

Toutes les commandes se lancent depuis `methode-reseau-regions/` avec `MATERIALS_SEG_DATA` defini.

```powershell
$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
uv sync
uv run pytest -v

# 1. Extraction des caches compacts 2 mm (verite_open_count == 0)
uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8 --vues 8 1 --modes geo geo_albedo

# 2. Entrainement sur Modal L40S (profil xelemasmurf obligatoire)
$env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"
modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase1_l40s_v2 --steps 3000 --graphs-per-step 4 --lr 3e-4 --eval-every 300 --max-minutes 16 --no-resume

# 3. Calibration hors banc, prediction gelee et notation exacte (donnees.evaluation)
uv run python -m reseau_regions evaluer --ckpt runs/phase1_l40s_v2/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase1_v1 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu
```

Scripts Vulcan prets : `cluster/train_vulcan.sbatch` et `cluster/eval_vulcan.sbatch`.
