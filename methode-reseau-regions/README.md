# Methode reseau-regions

Segmentation de materiaux sous eclairages multiples par **encodeur neuronal physique sur graphe de regions de 2 mm** (`RegionPhysGNN`).

Cette methode repond au probleme defini dans [`PROJET.md`](../PROJET.md) (P1 a P8, Q14 a Q16). Elle s'appuie sur trois briques :

1. **Substrat photometrique dense de 2 mm** (`geo` et `geo_albedo`) avec lancer de rayons d'ombres portees borne `t < d_led` + plan plateau (`embreex` localement, repli Moller-Trumbore par paquets sur Vulcan sans `rtree`), calibration globale IRLS Huber des gains LED (P8), echelle physique mesuree dynamiquement sur les spheres de calibration, profils angulaires a deux plis de LED sans diffus (`B = 7` tranches), comptage des pics satures, chromaticite speculaire Q14 et micro-pentes multi-echelles F1-4 aveugles a la couleur (palier `d4`).
2. **Reseau neuronal physique sur graphe d'adjacence (`RegionPhysGNN`)**, strictement aveugle a l'albedo diffus, entraine sur un simulateur GPU a la volee de graphes complets de regions 3D (`0 Go` d'EXR Blender, aucune lecture de `banc-synthese/` ni `verite/`).
3. **Solveur hierarchique sans mur Multicut** : agglomeration locale RAG-1 ponderee par confiance hors bande aveugle et sensible a la derive continue (`s06b`), absorption bornee des micro-eclats d'arete (`s04`), fusion non locale RAG-2 sur statistiques regroupees a comptages canoniques, couverture Q16 a 100 %. Seuils calibres exclusivement hors banc (`rock` + 2 spheres de calibration).

## Etat

- **2026-12-21 (E003 et E003b, Phase 3)** : `RegionPhysGNN` V3/V3.5 (8 couches GAT, 4,73 M params, 8 canaux micro-relief complets + cosinus invariant multi-rebonds, tranches larges `bin 3/4/5`, invariance d'observation partielle, SNR bimodal) + solveur RAG-1 anti-fuite + RAG-2 agglomeratif exact O(1) + raffinement post-RAG-2 (`verite_open_count = 0`, couverture Q16 `= 1,000`, `n_gt_hors_masque = 0`, `4/4` tests passes) :
  - **Pur neuronal 100 % sans albedo ni VarPro (E003b `v8_geo_vp00`)** : **`ARI6 = 0,784` (plancher `0,424`), `mIoU6 = 0,861`, `mSym6 = 0,742`** (`s01 = 0,953`, `s02c = 0,705`, `s03 = 0,952 -> recol 0,938` [`|dARI| = 0,0143`], **`s06a = 0,796 [K = 5/5]`** et **`0,904` en hybride `v8_geo_vp35`**, `s07_bol = 0,876`, `moka_pot laiton = 0,972`). En E003 pur neuronal `geo_albedo` (`eval_phase3_v3_ref`, `s04` a `K = 2`) : `ARI6 = 0,766`, `moka_pot = 0,667`, `s03 recol |dARI| = 0,0003`.
  - **Homogenes (`40/40` parfaits sur E003b)** : `rock`, `s04_facettes`, `s06b_rugosite_variable` et les 2 spheres de calibration tous a `K = 1/1` sur les 8 variantes (`V = 8` et `V = 1`, `min_k1 = 0,050` en pur neuronal).
  - **Palier `V = 1`** : `ARI6 = 0,359` (E003 pur neuronal) et **`s01_sphere_coupee` en `V = 1` = `0,961` (`mSym = 0,980`, `K = 2/2`, E003b `v1_geo_vp00`)**, `s07_bol V = 1 = 0,690` (`K = 2/2`).
  - **`sneakers` d4 (sans aucun modele vision pre-entraine)** : **`ARI = 0,328`, `mIoU = 0,197`, `mSym = 0,174`, `F1_b1 = 0,313`, `K = 17/15`** (E003 `v8_geo_albedo_vp35`, `0,284` en pur neuronal E003b).
- **2026-12-21 (E002, Phase 2, valide PASS #26)** : `RegionPhysGNN` V2 6 couches hybride `v8_geo_albedo_vp35` : **`ARI6 = 0,806` (plancher `0,580`), `mIoU6 = 0,840`, `mSym6 = 0,730`, `moka_pot = 0,871`**, `100 % K = 1/1` sur tous les homogenes.
- **2026-12-21 (E001, Phase 1, valide PASS #17)** : V1 4 couches (`ARI6 = 0,331`, `mSym = 0,451`, `K = 1/1` sur `rock`/`s04`/`s06b`/spheres). Voir `TRACKER.md`.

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
