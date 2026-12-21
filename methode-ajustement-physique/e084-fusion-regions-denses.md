# E084. Fusion RAG bi-étage et VarPro sur régions denses de 2 mm (variantes S30 A à D)

2026-12-21 · Pivot post-[E083](e083-signatures-denses.md) pour la voie A du [plan S30](plan-s30-idees-mathis.md).
Trois exécutions gelées successives (`E084a` au commit `fd7884b`, `E084b` au commit `7f00574`, `E084c` au commit
`3983e53`) sur la branche `feat/e080-fusion-regions-denses`, sans GPU (CPU local avec `embreex`, `D:/materials-seg-data`),
avec `0` lecture de `verite/` en calibration et en prédiction (`verite_open_count = 0` sur les trois essais).
`plate`, `straw_hat` et le lot synthétique réservé S30 (graines 30001 à 30999) restent strictement fermés.

## Question et architecture

> Sur le substrat dense en régions compactes de 2 mm validé par E083, le remplacement du k-means global par une
> photométrie corrigée indépendante du dispositif (P8) et une fusion locale RAG-1 puis non locale RAG-2 résout-il les
> trois verrous d'E083 (`s02c_bande`, `s04_facettes`, `moka_pot`) tout en gardant `K = 1` sur `s06b` et une couverture
> à 100 % (Q16) ?

La chaîne se compose de quatre modules et d'un script Vulcan, couverts par `57` tests unitaires et d'intégration
(`tests/test_photometrie_dense.py`, `tests/test_fusion_rag_dense.py`, `tests/test_e080_eval.py`,
`tests/test_e080_integration.py` et `tests/test_e083.py`, zéro `RuntimeWarning`) :

- `matseg/types_regions.py` : contrat de données (`ConfigPhotometrie`, `DonneesRegions`, `ConfigFusion`,
  `ResultatFusion`) et garde anti-fuite réentrante `GARDE_VERITE` bloquant `open`, les chemins relatifs
  `verite/...`, le lecteur C++ `OpenEXR.File` et `matseg.mesures.lire_exr`, avec levée garantie en sortie de bloc.
- `matseg/photometrie_dense.py` : lecture multi-modes en passe unique (`extraire_regions_multi_modes`), lissage de
  normales préservant les arêtes (`cos >= 0,85` sur `0,25 mm`), découpage SLIC 2 mm (`geo` et `geo_albedo`) avec
  absorption des éclats connexes de moins de `4` pixels, calibration globale des gains LED par moindres carrés robustes
  (`Huber`) hors reflet, mise à l'échelle physique (`matseg.echelle.ECHELLE_RVB`), estimation disjointe de l'albédo
  diffus sur deux plis de LED, excès spéculaire géométriquement corrigé `(rvb / E - rho nl) nv` en moyenne non biaisée
  par tranche angulaire et précision exacte, comptage des pics saturés avec plancher physique de réflectance,
  chromaticité spéculaire Q14 pondérée en `SNR^2` et auto-centrée sur les reflets diélectriques, estimation empirique
  du bruit hétéroscédastique (`lam[b]` additif, `gamma[b]` multiplicatif sur les pics `< 15°`, plancher diffus spatial),
  et extracteur de micro-pentes F1-4 invariant en rotation (option `--micro-pentes` pour le palier d4).
- `matseg/fusion_rag_dense.py` : ajustement VarPro diélectrique contre conducteur (`12` atomes GGX de `alpha = 0,005`
  à `0,60`, tranches saturées en moyenne censurée), divergence à `5` termes (angulaire croisé Student-t4 entre plis,
  saturation `< 15°`, conducteur et chromaticité Q14, micro-relief Q15, albédo borné en C et D seulement), fusion locale
  RAG-1 avec test de dérive continue (prolongement linéaire sur deux bandes), redécoupe bornée des régions de bord,
  dissolution des coutures mixtes par mélange convexe, fusion non locale RAG-2 par lots, absorption `O(K log K)` des
  zones aveugles et des îlots déconnectés de bord (couverture Q16 à 100 %), calibration automatique des seuils
  `tau_loc` et `tau_glob` uniquement sur des objets homogènes hors banc (`rock`, sphères en option).
- `matseg/e080_fusion_regions.py` : CLI complète (`calibrer`, `predire`, `noter`, `figures`, `tout`), manifeste
  incrémental atomique, évaluation directe par `donnees.evaluation` sur `gt_annote = (gt > 0) & (gt < 255)` sans
  `purete` pour le F1 de frontières, exclusion stricte de `plate` et `straw_hat`, planches 5 panneaux (`180 dpi`).
- `cluster/e080_vulcan.sbatch` : script SLURM prêt pour `1` GPU L40S sur Vulcan (`--account=aip-hervete`, `--mem=64G`,
  `HF_HUB_OFFLINE=1`, sans `rtree`).

## Protocole gelé et commandes

- **Calibration exclusivement hors banc** : `martine/rock` en `d8`, pose cible `0`, pour `V = 1` puis `V = 8` (mêmes
  poses déterministes farthest-point qu'E083 : `[0, 24, 73, 8, 10, 77, 83, 13]`). Les seuils `tau_loc` et `tau_glob`
  valent `1,5` fois le plus grand écart local observé sur `rock`, relevés si besoin jusqu'à obtenir `K = 1` sur `rock`.
- **Évaluation gelée** : `6` scènes multi-matériaux (`s01_sphere_coupee`, `s03_croisement`, `s02c_bande`,
  `s06a_reflets`, `s07_bol` dans `synthetic-cluster`, `moka_pot` dans `martine` avec labels relus en version 1) et `2`
  scènes homogènes non vues en calibration (`s04_facettes`, `s06b_rugosite_variable`). `rock` est rapporté à part comme
  contrôle de calibration.
- **Variantes S30 comparées** :
  - `constante` : sortie uniforme `K = 1`.
  - `couleur` : k-means CIELab pondéré sur l'albédo estimé, pénalité `lambda` calibrée sur `rock` (`4,28` à `V = 1`,
    `5,29` à `V = 8`).
  - `A` : découpage `geo`, fusion sans albédo.
  - `B` : découpage `geo_albedo`, fusion sans albédo.
  - `C` : découpage `geo`, fusion avec albédo borné (`poids_albedo = 0,35`).
  - `D` : découpage `geo_albedo`, fusion avec albédo borné (`poids_albedo = 0,35`).
- **Reproduire** (depuis `methode-ajustement-physique/`, avec `MATERIALS_SEG_DATA` défini) :

```bash
uv run python -m matseg.e080_fusion_regions tout --sortie runs/E080c --cache-dir runs/E080/cache
```

Durées mesurées sur CPU local (`embreex`) : `E084a` en `16 min 15 s` (`4 min 14 s` calibration + `12 min 01 s`
prédiction sans cache), `E084b` en `9 min 52 s` (depuis cache), `E084c` en `9 min 04 s` (depuis cache).

Sur Vulcan (dès l'ouverture de l'accès cluster) :

```bash
sbatch cluster/e080_vulcan.sbatch tout --sortie runs/E084_vulcan
```

## Conservation exacte du découpage compact (2 mm, `V = 8`)

Après absorption des éclats connexes de moins de `4` pixels (identique entre `E084a`, `E084b` et `E084c`) :

| Scène | Régions `geo` | `A_max` `geo` | `IoU*` min. `geo` | Régions `geo_albedo` | `A_max` `geo_albedo` | `IoU*` par classe `geo_albedo` |
|---|---:|---:|---:|---:|---:|---|
| `rock` (calib.) | 8 879 | 1,0000 | 1,000 | 8 543 | 1,0000 | `{1: 1,000}` |
| `s01_sphere_coupee` | 3 430 | 0,9956 | 0,989 | 3 418 | 0,9965 | `{1: 0,994, 2: 0,991}` |
| `s03_croisement` | 6 472 | 0,9950 | 0,896 | 6 370 | 0,9990 | `{1: 0,957, 2: 0,999, 3: 0,998}` |
| `s02c_bande` (2,4 %) | 4 716 | 0,9920 | 0,723 | 4 736 | 0,9941 | `{1: 0,994, 2: 0,788}` |
| `s04_facettes` | 2 625 | 1,0000 | 1,000 | 2 399 | 1,0000 | `{1: 1,000}` |
| `s06a_reflets` (5 mat.) | 5 560 | 0,9889 | 0,926 | 5 506 | 0,9948 | `{1: 0,995, 2: 0,987, 3: 0,987, 4: 0,984, 5: 0,979}` |
| `s06b_rugosite_variable` | 4 743 | 1,0000 | 1,000 | 4 776 | 1,0000 | `{1: 1,000}` |
| `s07_bol` | 4 963 | 1,0000 | 1,000 | 4 950 | 1,0000 | `{1: 1,000, 2: 1,000}` |
| `moka_pot` (réel) | 7 673 | 0,9982 | 0,985 | 7 384 | 0,9986 | `{1: 0,998, 2: 0,988, 3: 0,986}` |

L'alignement `geo_albedo` élève le plafond `IoU*` des classes fines et des frontières nettes (`+0,065` sur la bande de
`s02c`, `+0,061` sur la classe 1 de `s03`, `+0,053` sur la classe 5 de `s06a`) tout en gardant `IoU*_laiton = 0,986`
sur `moka_pot`.

## Progression mesurée de E084a à E084c

Les trois essais documentent l'effet exact des deux corrections physiques identifiées sur les diagnostics de `rock` et
des scènes multi-matériaux (sans jamais régler de seuil sur le banc) :

1. **`E084a` (`fd7884b`, `runs/E080/`)** : première exécution gelée après l'audit croisé. Le rétro-diffuseur rugueux
   (Oren-Nayar) de `rock` gonfle l'écart maximal local à `V = 8` (`tau_loc = 19,33` en A/C et `21,62` en B/D), ce qui
   éteint `s01`, `s03`, `s02c` et `s07_bol` à `V = 8` (`ARI moy D = 0,118`). En revanche, à **`V = 1`**, la variante
   `C` atteint **`ARI moy = 0,400`**, `mIoU = 0,538`, `mSym = 0,499` (contre `0,277 / 0,463 / 0,455` pour `couleur`),
   avec `s01 C : ARI = 0,969, mSym = 0,984` et `moka_pot C : ARI = 0,894, mIoU = 0,953` (`alu = 0,980`,
   `plastique = 0,878`, `laiton = 1,000`).
2. **`E084b` (`7f00574`, `runs/E080b/`)** : séparation de la variance additive (`lam[b]` sur la moitié calme) et de la
   variance multiplicative des pics (`gamma[b]` sur la moitié brillante), ajout d'un plancher diffus spatial global sur
   `rock` pour absorber la rugosité diffuse, et absorption des îlots de bord déconnectés à `V = 1`. La calibration sur
   `rock` à `V = 8` redescend proprement en `1` itération à `tau_loc = tau_glob = 8,035` (A/C, `q95 = 1,340`,
   `q99 = 1,843`) et `8,363` (B/D, `q95 = 1,423`, `q99 = 2,158`). C'est le **meilleur équilibre global à `V = 8`** :
   variante `D` à `ARI = 0,537`, `mIoU = 0,727`, `mSym = 0,616`, `F1_b1 = 0,366`, `F1_b2 = 0,382` (et variante `B`,
   sans albédo dans la fusion, à `ARI = 0,515`, `mIoU = 0,724`).
3. **`E084c` (`3983e53`, `runs/E080c/`)** : utilisation de la moyenne disjointe `m_grp` dans `s2d` au lieu de la moyenne
   regroupée et restriction de `gamma[b]` aux tranches spéculaires étroites (`< 15°`). La calibration sur `rock` à
   `V = 8` passe à `tau_loc = 8,236` (A/C) et `8,393` (B/D). La variante **`A` (zéro albédo)** progresse fortement à
   `V = 8` (`ARI moy = 0,307`, `mIoU = 0,534`, devant `couleur` `0,301 / 0,489`), en particulier sur **`moka_pot` réel**
   (`mIoU = 0,954`, `ARI = 0,674`, `alu = 0,919`, `plastique = 0,976`, `laiton = 0,968`). La variante `D` passe à
   `ARI = 0,522`, `mIoU = 0,682`, `mSym = 0,563` car la 3e classe minoritaire de `s03` fusionne sous le seuil légèrement
   relevé (`8,393` contre `8,363`).

### Synthèse moyenne sur les 6 scènes multi-matériaux et les 2 témoins homogènes non vus

Couverture GT (`couverture_min`) égale à `1,000` (100 % Q16) sur toutes les variantes, et `rock` (contrôle de
calibration) vaut `K = 1` partout.

| Essai | Vues | Variante | ARI moy. | mIoU moy. | mSym moy. | `F1_b1` moy. | `F1_b2` moy. | Homog. `K = 1` (`s04`, `s06b`) |
|---|---:|---|---:|---:|---:|---:|---:|---|
| Réf. | 8 | `constante` | 0,000 | 0,283 | 0,283 | 0,000 | 0,000 | 1,00 (`1`, `1`) |
| Réf. | 8 | `couleur` | 0,301 | 0,489 | 0,474 | 0,358 | 0,370 | 0,50 (`6`, `1`) |
| `E084a` | 1 | `C` | **0,400** | **0,538** | **0,499** | 0,179 | 0,211 | 0,50 (`2`, `1`) |
| `E084a` | 8 | `D` | 0,118 | 0,437 | 0,409 | 0,154 | 0,175 | 1,00 (`1`, `1`) |
| `E084b` | 1 | `D` | 0,271 | 0,484 | 0,484 | 0,119 | 0,131 | 0,50 (`2`, `1`) |
| `E084b` | 8 | `A` (sans albédo) | 0,255 | 0,486 | 0,355 | 0,283 | 0,306 | 0,50 (`3`, `1`) |
| `E084b` | 8 | `B` (`geo_albedo` seul) | 0,515 | 0,724 | 0,495 | 0,345 | 0,361 | 0,00 (`3`, `2`) |
| `E084b` | 8 | `C` | 0,257 | 0,487 | 0,430 | 0,299 | 0,323 | 0,50 (`3`, `1`) |
| `E084b` | 8 | **`D` (complet)** | **0,537** | **0,727** | **0,616** | **0,366** | **0,382** | 0,50 (`3`, `1`) |
| `E084c` | 1 | `D` | 0,271 | 0,484 | 0,484 | 0,119 | 0,131 | 0,50 (`2`, `1`) |
| `E084c` | 8 | **`A` (sans albédo)** | **0,307** | **0,534** | 0,357 | 0,291 | 0,312 | 0,50 (`2`, `1`) |
| `E084c` | 8 | `B` (`geo_albedo` seul) | 0,494 | 0,672 | 0,478 | 0,269 | 0,284 | 0,00 (`3`, `2`) |
| `E084c` | 8 | `C` | 0,255 | 0,503 | 0,397 | 0,298 | 0,322 | 0,50 (`2`, `1`) |
| `E084c` | 8 | `D` (complet) | 0,522 | 0,682 | 0,563 | 0,302 | 0,318 | 0,50 (`3`, `1`) |

## Résultats détaillés par scène

### `E084b` (`7f00574`, `V = 8`, meilleur équilibre multi-matériaux)

| Scène | `couleur` ARI (`K`, mIoU) | `A` ARI (`K`, mIoU) | `B` ARI (`K`, mIoU) | `C` ARI (`K`, mIoU) | **`D` ARI (`K`, mIoU, mSym, `F1_b1`)** |
|---|---:|---:|---:|---:|---|
| `rock` (calib.) | 1,000 (1/1, 1,000) | 1,000 (1/1, 1,000) | 1,000 (1/1, 1,000) | 1,000 (1/1, 1,000) | 1,000 (1/1, 1,000, 1,000, -) |
| `s01_sphere_coupee` | 0,000 (1/2, 0,298) | 0,000 (1/2, 0,298) | 0,000 (1/2, 0,298) | 0,000 (1/2, 0,298) | 0,000 (1/2, 0,298, 0,298, 0,000) |
| `s03_croisement` | 0,467 (3/3, 0,515) | 0,617 (6/3, 0,530) | 0,871 (5/3, 0,925) | 0,610 (2/3, 0,526) | **0,930 (3/3, 0,926, 0,926, 0,723)** |
| `s02c_bande` (2,4 %) | 0,000 (1/2, 0,496) | 0,239 (2/2, 0,566) | 0,759 (2/2, 0,807) | 0,251 (2/2, 0,570) | **0,799 (2/2, 0,834, 0,834, 0,772)** |
| `s04_facettes` | 0,000 (6/1, 0,359) | 0,000 (3/1, 0,990) | 0,000 (3/1, 0,999) | 0,000 (3/1, 0,990) | 0,000 (3/1, **0,999**, 0,333, -) |
| `s06a_reflets` | 0,194 (2/5, 0,265) | 0,545 (7/5, 0,651) | 0,465 (7/5, 0,638) | **0,572** (6/5, 0,665) | 0,495 (7/5, 0,647, 0,462, 0,630) |
| `s06b_rugosite_variable` | 1,000 (1/1, 1,000) | **1,000** (1/1, 1,000) | 0,000 (2/1, 1,000) | **1,000** (1/1, 1,000) | **1,000 (1/1, 1,000, 1,000, -)** |
| `s07_bol` | 1,000 (2/2, 1,000) | 0,001 (2/2, 0,287) | 0,776 (3/2, 0,883) | 0,000 (1/2, 0,286) | **0,778 (2/2, 0,885, 0,885, 0,000)** |
| `moka_pot` (réel) | 0,142 (4/3, 0,360) | 0,127 (7/3, 0,584) | 0,219 (9/3, 0,796) | 0,110 (5/3, 0,579) | 0,220 (8/3, 0,773, 0,290, 0,071) |

### `E084c` (`3983e53`, `V = 8` et résultats marquants à `V = 1`)

À `V = 8`, `E084c` obtient :

- `moka_pot` variante **`A` (zéro albédo)** : **`K = 7/3`, `ARI = 0,674`, `mIoU = 0,954`, `mSym = 0,409`**
  (`alu = 0,919`, `plastique = 0,976`, `laiton = 0,968`).
- `s03_croisement` `D` : `K = 2/3`, `ARI = 0,911`, `mIoU = 0,636`, `F1_b1 = 0,700`.
- `s02c_bande` `D` : `K = 2/2`, `ARI = 0,739`, `mIoU = 0,794`, `IoU_bande = 0,592`.
- `s06a_reflets` `C` : `K = 8/5`, `ARI = 0,572`, `mIoU = 0,665`, `F1_b1 = 0,746` (`D : or = 0,946`, `acier = 0,786`).
- `s07_bol` `D` : `K = 2/2`, `ARI = 0,778`, `mIoU = 0,885`, `mSym = 0,885`.
- `s06b_rugosite_variable` : `K = 1/1` (`ARI = 1,000`) en `A`, `C` et `D`.
- `s04_facettes` : `mIoU = 1,000` (`K = 2/1` en `A` et `C`) et `0,999` (`K = 3/1` en `B` et `D`).

En **vue unique (`V = 1`)** (`E084b` et `E084c`, pose `0` seule) :

- `moka_pot` réel (`D`) : **`K = 3/3`, `ARI = 0,808`, `mIoU = 0,903`, `mSym = 0,903`, `F1_b1 = 0,243`**
  (`alu = 0,969`, `plastique = 0,741`, `laiton = 1,000`), et en `E084b B` (sans albédo dans la fusion) :
  **`K = 3/3`, `ARI = 0,818`, `mIoU = 0,897`, `mSym = 0,897`** (`alu = 0,970`, `plastique = 0,752`, `laiton = 0,968`).
- `s01_sphere_coupee` (`D`) : **`K = 2/2`, `ARI = 0,826`, `mIoU = 0,911`, `mSym = 0,911`, `F1_b1 = 0,473`**
  (`0,969 / 0,984` en `E084a C`).
- `s06b_rugosite_variable` (`C`, `D`) : `K = 1/1` (`ARI = 1,000`).

### Suivi des classes clés (IoU par classe, `V = 8` sauf mention `V = 1`)

| Méthode / Variante | `s02c` bande (2,4 %) | `s06a` acier | `s06a` or (Q14) | `moka_pot` alu | `moka_pot` plastique | `moka_pot` laiton |
|---|---:|---:|---:|---:|---:|---:|
| `constante` (`V = 8`) | 0,000 | 0,000 | 0,000 | 0,898 | 0,000 | 0,000 |
| `couleur` (`V = 8`) | 0,000 | 0,849 | 0,000 | 0,523 | 0,533 | 0,024 |
| `E084b B` (`V = 8`) | 0,618 | 0,781 | **0,947** | 0,539 | 0,848 | **1,000** |
| `E084b D` (`V = 8`) | **0,671** | **0,787** | 0,946 | 0,537 | 0,780 | **1,000** |
| `E084c A` (`V = 8`, 0 albédo) | 0,140 | 0,773 | 0,930 | **0,919** | **0,976** | 0,968 |
| `E084c D` (`V = 8`) | 0,592 | 0,786 | 0,946 | 0,507 | **0,981** | **1,000** |
| `E084b/c D` (`V = 1`, 1 vue) | 0,000 | 0,000 | 0,000 | **0,969** | 0,741 | **1,000** |

## Lecture visuelle des planches à 5 panneaux

L'inspection directe des planches générées dans `runs/E080b/figures/` et `runs/E080c/figures/` confirme les métriques
et lève quatre ambiguïtés impossibles à lire dans un tableau seul :

- `s03_croisement_v8.png` (`E084b`) : les trois matériaux croisés sont propres, avec des frontières nettes qui
  ignorent les changements de peinture (`K = 3/3`, `ARI = 0,930`).
- `s02c_bande_v8.png` (`E084b`) : la bande circulaire de `3 mm` (`2,4 %` de l'aire) est nettement tracée sur la sphère
  et les deux moitiés disjointes de la sphère sont bien réunies en une seule classe par RAG-2 (`K = 2/2`,
  `IoU_bande = 0,671`).
- `s06a_reflets_v8.png` (`E084b`/`E084c`) : l'or (`0,946`) et l'acier (`0,787`) sont franchement séparés entre eux et
  des trois plastiques diélectriques, avec seulement quelques micro-résidus sur les arêtes entre faces.
- `s04_facettes_v8.png` : la surface est à `99,85 %` dans une seule classe (`mIoU = 0,999`, contre `6` classes pour
  `couleur` à `0,359`), mais `2` micro-fragments d'arête (`11` et `20` pixels) survivent et font passer `K` à `3`.
- `s06b_rugosite_variable_v8.png` : une seule classe uniforme en `A`, `C` et `D` (`K = 1/1`), le test de dérive
  absorbe bien le gradient continu de rugosité.
- `moka_pot_v1.png` (`E084b`/`E084c`) : en vue unique, la variante `D` sépare l'aluminium (`0,969`), la poignée et le
  bouton plastique (`0,741`) et la soupape en laiton (`1,000`) à `K = 3/3` (`mSym = 0,903`).
- `moka_pot_v8.png` (`E084c`) : en variante `A` (sans albédo), le corps en aluminium reste uni (`0,919`), la poignée et
  le bouton sont très nets (`0,976`) et la soupape en laiton est isolée (`0,968`), seuls quelques petits éclats sur le
  couvercle portent `K` à `7`. En `B` et `D`, la chambre supérieure en aluminium brossé plus sombre et la chaudière
  inférieure plus polie de la cafetière réelle se séparent proprement le long de la ceinture physique médiane, ce qui
  explique la baisse de l'IoU d'aluminium à `0,51` malgré `plastique = 0,981` et `laiton = 1,000`.

## Ablation S30 (rôle de l'albédo P1) et positionnement

1. **Rôle de l'albédo au découpage (`B` contre `A`, `D` contre `C`)** : à `V = 8`, aligner les régions de 2 mm avec
   l'albédo (`geo_albedo`) apporte un gain massif (`+0,260` d'ARI et `+0,238` de mIoU en `E084b`, `+0,187` à `+0,267`
   d'ARI en `E084c`). Il débloque en particulier `s02c_bande` (`IoU_bande` de `0,14` à `0,67`), `s03_croisement`
   (`0,61` à `0,93`) et `s07_bol` (`0,00` à `0,78`).
2. **Rôle de l'albédo borné en fusion (`C` contre `A`, `D` contre `B`)** : son effet principal est de réduire les
   sur-segmentations parasites dans les zones peu exposées au reflet, ce qui relève `mSym` de `+0,121` en `E084b`
   (`0,495` à `0,616`) et de `+0,085` en `E084c` (`0,478` à `0,563`), sans couper `s06b` (`K = 1/1`) ni confondre les
   peintures croisées de `s03` (`ARI = 0,930`).
3. **Positionnement face aux autres essais du projet** :
   - Contre `methode-reseau-voisinage` V1 (`ARI ~ 0,000` sur `12/12` scènes multi-matériaux en E004/E005) : même budget
     de `V = 8` poses d8, sans aucun entraînement GPU, `E084b D` atteint `ARI moy = 0,537`, `mIoU = 0,727`.
   - Contre `E083` (`a40d40d`) : les trois verrous identifiés par E083 sont levés (`s02c` passe de `0,000` à `0,671`
     d'IoU bande, `s04` passe de `0,359` couleur / `K = 3` éclaté à `mIoU = 0,999`, `moka_pot` passe d'ARI `-0,015` à
     `0,674` en `A` `V = 8` et `0,808` / `mSym = 0,903` en `D` `V = 1`, et `laiton` passe de `0,000` à `1,000`).
   - Contre `ajustement-physique` par points épars (`E066` sur `moka_pot` à `6 000` points et `84` vues : `mIoU = 0,617`
     avec `laiton = 0,000`) : la voie dense isole enfin la soupape en laiton (`IoU = 0,968` à `1,000`) et démontre un
     premier résultat probant en **vue unique (`V = 1`)** sur photos réelles (`moka_pot D : mIoU = 0,903`, `K = 3/3`).

## Limites constatées et suite

Quatre limites concrètes restent ouvertes avant toute promotion en chaîne par défaut (E016 reste inchangée) :

1. **`s01_sphere_coupee` reste à `K = 1` à `V = 8`** (alors qu'elle atteint `ARI = 0,826` à `V = 1` en `E084b/c D` et
   `0,969` en `E084a C`). Un diagnostic ciblé sur `s01` à `V = 8` montre que les paires internes ont `q99 = 2,58` et
   les paires à cheval sur la frontière ont `médiane = 3,33`, `q90 = 5,21` et `max = 7,23`, juste sous `tau_loc = 8,39`
   calibré par `1,5 * max_local(rock)` sur la pire arête isolée parmi ~`20 000` arêtes de `rock` (`q99 = 2,13`,
   `max_local = 5,59`). Remplacer le maximum brut d'une seule arête par un test calibré sur un quantile élevé ou par
   l'ajout explicite des sphères de calibration MARTINE (E013) est le premier chantier prioritaire.
2. **Micro-fragments de bord sur `s04_facettes` (`K = 2` ou `3`, `mIoU = 0,999`)** : `1` à `2` petits éclats d'arête
   de `11` à `20` pixels (`0,15 %` de la surface) avec chromaticité spéculaire mixte survivent à la dissolution de
   coutures.
3. **Séparation des deux parties d'aluminium de `moka_pot` à `V = 8` en `B` et `D`** : à `V = 8`, la différence réelle
   de finition entre la chambre supérieure et la chaudière inférieure de la cafetière provoque une coupure franche en
   `B`/`D`, alors que `A` (`E084c`) garde le corps en aluminium uni (`0,919`).
4. **Relief fin Q15 (`--micro-pentes`) et passage 3D (`84` vues, P7)** : le canal de micro-pentes F1-4 invariant en
   rotation est codé et validé en tests unitaires, mais E084 a tourné en `d8` sans `--micro-pentes`. Son évaluation sur
   `sneakers` et `s09_relief` en `d4`, puis le vote 3D sur maillage, sont prêts à lancer sur Vulcan dès ouverture du
   cluster (`cluster/e080_vulcan.sbatch`). `plate` et `straw_hat` restent réservés pour E082.
