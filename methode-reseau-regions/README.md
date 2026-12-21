# Methode reseau-regions

Segmentation de materiaux sous eclairages multiples par **encodeur neuronal physique sur graphe de super-regions compactes** (`RegionPhysGNN`, `1,4 mm` en `d8` et `2,0 mm` en `d4`).

Cette methode repond au probleme defini dans [`PROJET.md`](../PROJET.md) (P1 a P8, Q14 a Q16). Elle s'appuie sur trois briques :

1. **Substrat photometrique dense** (`geo` et `geo_albedo`, decoupage speculaire double-bande `< 8 deg` et `< 15 deg`) avec lancer de rayons d'ombres portees borne `t < d_led` + plan plateau (`embreex` localement, repli Moller-Trumbore par paquets sur Vulcan sans `rtree`), calibration globale IRLS Huber des gains LED (P8), echelle physique mesuree dynamiquement sur les spheres de calibration, profils angulaires a deux plis de LED sans diffus (`B = 7` tranches), comptage des pics satures, chromaticite speculaire Q14 et micro-pentes multi-echelles F1-4 aveugles a la couleur (palier `d4`).
2. **Reseau neuronal physique sur graphe d'adjacence (`RegionPhysGNN`)**, strictement aveugle a l'albedo diffus, entraine sur un simulateur GPU a la volee a lois physiques continues larges (`0 Go` d'EXR Blender, aucune lecture de `banc-synthese/` ni `verite/`, 6 geometries generales dont plat/assiette et calotte+bord evase, conducteurs et micro-relief continus sans palettes ni archetypes).
3. **Solveur hierarchique sans mur Multicut** : agglomeration locale RAG-1 ponderee par confiance hors bande aveugle et sensible a la derive continue (`s06b`), absorption bornee des micro-eclats d'arete (`s04`), fusion non locale RAG-2 agglomerative exacte O(1) et idempotente, diffusion harmonique certifiee en bande aveugle (albedo bloque en `geo`), raffinement post-RAG-2 et couverture Q16 a 100 %. Seuils calibres exclusivement hors banc (`rock` ou `rock_mr` + 2 spheres de calibration).

## Etat

- **2026-12-21 (E004c, Phase 4)** : `RegionPhysGNN` V4.5 (8 couches GAT, 4,73 M params, simulateur a lois continues larges, `1,4 mm` d8, calibration appariee `rock_mr`, diffusion aveugle certifiee, RAG-2 idempotent, `verite_open_count = 0`, couverture Q16 `= 1,000`, `couverture_gt = 1,000`, `n_gt_hors_masque = 0`, `5/5` tests passes) :
  - **Pur neuronal sans VarPro (`1,4 mm v8_geo_albedo_vp00`, record de la methode)** : **`ARI6 = 0,859` (plancher `0,611`), `mIoU6 = 0,875`, `mSym6 = 0,824`, `F1_b1 = 0,778`** (`s01 = 0,975 [K = 2/2]`, `s02c = 0,782 [F1_b1 = 0,939, IoU_bande = 0,659]`, `s03 = 0,985 -> recol 0,970 [|dARI| = 0,0147, K = 3/3]`, `s06a = 0,611 [acier = 0,877, or = 0,894]`, `s07_bol = 0,876 [mIoU = 0,904]`, **`moka_pot = 0,926 [K = 3/3, mSym = 0,953, alu = 0,986, plast = 0,900, laiton = 0,972]`**). En `geo` pur sans albedo : `s03 recol |dARI| = 0,0005 (K = 3/3)`.
  - **Homogenes (`44/44` parfaits a `1,4 mm`, reserve A fermee)** : `rock`, **`rock_mr` (`min_k1 = 0,050`, `tau = 0,248` identique a `rock`)**, `s04_facettes`, `s06b_rugosite_variable` et les 2 spheres de calibration (`sep = 0,843..0,846`) tous a `K = 1/1` sur les 8 variantes (`V = 8` et `V = 1`).
  - **Palier `V = 1`** : en `2,0 mm` (`eval_phase4c_v45_2mm`, meilleur SNR par region en vue unique), `ARI6 = 0,318`, `mIoU = 0,504`, `mSym = 0,470` (`s01 = 0,808`, `s07_bol = 0,689`, et `0,899 / mSym = 0,949` en `1,4 mm vp35`).
  - **`sneakers` d4 sous calibration appariee `rock_mr K = 1/1`** : `ARI = 0,133` (`1,4 mm`) et `0,229` (`2,0 mm`) sans modele vision pre-entraine (`0` DINOv2).
- **2026-12-21 (E003 et E003b, Phase 3, valide PASS #51)** : `RegionPhysGNN` V3/V3.5 (`2,0 mm`) : pur neuronal 100 % sans albedo ni VarPro `v8_geo_vp00` **`ARI6 = 0,784`, `mIoU6 = 0,861`, `mSym6 = 0,742`** (`s06a = 0,796 [K = 5/5]` et `0,904` en hybride, `s01 V = 1 = 0,961`, `V = 1 ARI6 = 0,359`, `sneakers` d4 `0,328` avant fermeture de la reserve `rock_mr`).
- **2026-12-21 (E002, Phase 2, valide PASS #26)** : `RegionPhysGNN` V2 6 couches hybride `v8_geo_albedo_vp35` : `ARI6 = 0,806`, `mIoU6 = 0,840`, `mSym6 = 0,730`, `100 % K = 1/1` sur tous les homogenes.
- **2026-12-21 (E001, Phase 1, valide PASS #17)** : V1 4 couches (`ARI6 = 0,331`, `K = 1/1` sur `rock`/`s04`/`s06b`/spheres). Voir `TRACKER.md`.

## Installation et commandes

Toutes les commandes se lancent depuis `methode-reseau-regions/` avec `MATERIALS_SEG_DATA` defini.

```powershell
$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
uv sync
uv run pytest -v

# 1. Extraction des caches compacts (1,4 mm d8 + rock_mr + 2,0 mm d4 spheres/sneakers, verite_open_count == 0)
uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8_v4 --vues 8 1 --modes geo geo_albedo --taille-mm-d8 1.4 --sneakers

# 2. Entrainement V4.5 sur Modal L40S (profil xelemasmurf obligatoire)
$env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"
modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase4b_l40s_v45 --steps 8500 --graphs-per-step 4 --lr 0.0003 --seed 205 --max-minutes 50 --eval-every 500 --no-resume

# 3. Calibration hors banc (rock + rock_mr + spheres), prediction gelee et notation exacte (donnees.evaluation)
uv run python -m reseau_regions evaluer --ckpt runs/phase4b_l40s_v45/best.pt --cache-dir runs/caches_d8_v4 --out-dir runs/eval_phase4c_v45 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
```

Scripts Vulcan prets (fins de ligne LF garanties par `cluster/.gitattributes`) : `sbatch cluster/train_vulcan.sbatch` et `CKPT=... sbatch cluster/eval_vulcan.sbatch`.
