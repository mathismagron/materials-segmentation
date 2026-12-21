# Methode reseau-regions

Segmentation de materiaux sous eclairages multiples par **encodeur neuronal physique sur graphe de regions de 2 mm** (`RegionPhysGNN`).

Cette methode repond au probleme defini dans [`PROJET.md`](../PROJET.md) (P1 a P8, Q14 a Q16). Elle s'appuie sur trois briques :

1. **Substrat photometrique dense de 2 mm** (`geo` et `geo_albedo`) avec lancer de rayons d'ombres portees borne `t < d_led` + plan plateau (`embreex` localement, repli Moller-Trumbore par paquets sur Vulcan sans `rtree`), calibration globale IRLS Huber des gains LED (P8), echelle physique mesuree dynamiquement sur les spheres de calibration, profils angulaires a deux plis de LED sans diffus (`B = 7` tranches), comptage des pics satures, chromaticite speculaire Q14 et micro-pentes multi-echelles F1-4 aveugles a la couleur (palier `d4`).
2. **Reseau neuronal physique sur graphe d'adjacence (`RegionPhysGNN`)**, strictement aveugle a l'albedo diffus, entraine sur un simulateur GPU a la volee de graphes complets de regions 3D (`0 Go` d'EXR Blender, aucune lecture de `banc-synthese/` ni `verite/`).
3. **Solveur hierarchique sans mur Multicut** : agglomeration locale RAG-1 ponderee par confiance hors bande aveugle et sensible a la derive continue (`s06b`), absorption bornee des micro-eclats d'arete (`s04`), fusion non locale RAG-2 sur statistiques regroupees a comptages canoniques, couverture Q16 a 100 %. Seuils calibres exclusivement hors banc (`rock` + 2 spheres de calibration).

## Etat

- **2026-12-21 (E001, Phase 1)** : chaine complete implementee, testee (`4/4` tests unitaires) et evaluee en d8 (`verite_open_count = 0`, 14 min L40S) :
  - Pur neuronal (`v8_geo_albedo_vp00`) : `ARI6 = 0,331`, `mIoU6 = 0,540`, `mSym6 = 0,451`, `K = 1/1` sur `rock`, `s04_facettes`, `s06b_rugosite_variable` et les 2 spheres de calibration (separees a `0,515`), `s07_bol = 0,689`, `s03 = 0,702`, `s06a = 0,590`, couverture `1,000`.
  - Pur neuronal (`0,331`) devance nettement l'hybride VarPro (`0,134`).
  - Phase 2 en cours : resolution du verrou des dielectriques brillants etroits (`bin 0`), de `moka_pot` plastique noir contre aluminium brosse, de `V = 1` et de `sneakers` d4 (`--micro-pentes`). Voir `TRACKER.md`.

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
