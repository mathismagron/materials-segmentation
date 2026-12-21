# E085. Photométrie dense P8, micro-relief O(2) et cohérence 3D multi-vues

2026-12-21. Suite directe d'[E084](e084-fusion-regions-denses.md) sur la branche `feat/e085-phys-dense` (issue de
`methode/ajustement-physique` au commit `9552ec7`), entièrement en physique analytique sans modèle de fondation visuel,
sans poids appris et sans GPU cloud (`0,00` USD consommé, CPU local avec `embreex`, données via `MATERIALS_SEG_DATA`).
Toutes les étapes de calibration, d'extraction, de prédiction, de recoloration et de relevé 3D tournent sous la garde
réentrante `GARDE_VERITE` installée dès l'import (`verite_open_count = 0` vérifié partout). `plate`, `straw_hat` et le
lot synthétique réservé S30 (graines 30001 à 30999) sont bloqués en permanence.

## Question et évolutions par rapport à E084

> Sur le substrat dense à 2 mm d'E084, une photométrie strictement indépendante du dispositif (P8), une divergence
> linéaire symétrique invariante en taille calibrée hors banc sur `rock` et les sphères MARTINE, un descripteur
> analytique de micro-relief multi-échelles `O(2)` (F1-4) et un relevé 3D multi-vues (P7) permettent-ils de lever les
> blocages d'E084 sans aucun réglage sur les scènes d'évaluation ?

Les modifications restent confinées à `methode-ajustement-physique/`, couvertes par `67` tests unitaires et
d'intégration verts (`0` avertissement) :

1. **Garde anti-fuite, P8 et sobriété mémoire** (`matseg/types_regions.py`, `matseg/mesures.py`,
   `matseg/photometrie_dense.py`) :
   - `GARDE_VERITE` actif dès l'import (`sys.addaudithook`, `OpenEXR.File`, `OpenEXR.InputFile`, `PIL.Image.open`,
     `cv2.imread`, `imageio`), bloquant en permanence `plate`, `straw_hat` et S30.
   - Nombre de LED dynamique `len(scene.led_pos)` sans constante 30 LED (vérifié en test sur trois bancs : dôme 16
     LED, dôme 48 LED, 20 sources directionnelles). Borne de distance exacte `t < d_led - 2 * DECALAGE_RAYON` dans
     `occultes`. Intersecteur de rayons par lots sans `rtree`.
   - Échelle RVB calibrée dynamiquement depuis les sphères MARTINE (`calibrer_echelle_spheres` :
     `[0,1722, 0,2008, 0,2881]`).
   - Lecture en flux dans `mesures_pose` (`_echantillonner_led`, `ThreadPoolExecutor(4)`), divisant par huit le pic
     mémoire en d4 (`spheres` et `sneakers` sans débordement RAM).
2. **Photométrie et fusion RAG symétrique (jalons 1 et 1b)** (`matseg/fusion_rag_dense.py`) :
   - Porte conducteur sur `f0` (`SEUIL_F0_CHROMA = 0,12`), `d_chi` conditionné à la conductivité (`PLANCHER_CHI = 0,08`),
     porte de censure physique sur la saturation par tranche étroite (`g_both * g_ceil`) et jitter multiplicatif étendu
     aux métaux brossés.
   - Plafonnement de la surdispersion additive `lam[b]` des tranches étroites à `2,5` fois la médiane des tranches
     larges (`lam[0]` passe de `407,5` à `23,5` sur `sphere_specular`).
   - Divergence conjointe symétrique en espace linéaire BRDF (`m_sym = 0,5 * (|m_0| + |m_1|)`, précision bornée
     `1 / (v_obs + k2_disj)`, somme normalisée `(acc.sum(0) + mono_acc) / sqrt(12 * mut + 3 * mono)`), invariante au
     rapport d'aires `W0 / W1`.
   - RAG-1 anti-fuite priorisant les régions vues sous `8 deg`, absorption des lambeaux rasants de silhouette
     (`< 0,5 %` d'observations `< 8 deg`) et affinage des pixels de bord activé par défaut avec garde d'identifiabilité
     chromatique pour les conducteurs.
   - Calibration hors banc (`calibrer_seuils_hors_banc`) par quantiles sur `rock` et les deux sphères MARTINE
     (`lambertian` et `specular`), avec critère strict `spheres_separees = 1,0` uniquement si
     `sep_glob > max(tau_loc, tau_glob)` (sans repli `ratio_pic`).
3. **Micro-relief analytique multi-échelles `O(2)` (jalon 2)** (`matseg/photometrie_dense.py`,
   `matseg/fusion_rag_dense.py`) :
   - Extension de `--micro-pentes` (F1-4 hors reflet) à `12` descripteurs strictement invariants sous `O(2)` : trois
     bandes spatiales (`0,6 mm`, `0,6..1,8 mm`, `1,8..4,0 mm`) x `[log1p(l_max / 0,05), log1p(l_min / 0,05), aniso]`,
     harmonique d'ordre 4 `h4` des trames orthogonales, courbure moyenne `log1p(rms(div(g)) / 0,1)` et ombrage local
     `log1p(shadow_mad / 0,05)`. Une impression plane sans relief reste nulle.
   - Dans `_divergence`, plancher systématique non décroissant (`PLANCHER_RELIEF_ABS = 0,06`, `FACTEUR_RELIEF_SYS = 0,50`,
     `PLANCHER_RELIEF_REL = 0,15`), porte d'énergie `es / (es + 0,15)` sur les rapports directionnels `[2, 5, 8, 9]`
     pour éviter les rapports `0 / 0` au limbe des surfaces lisses, et normalisation par `sqrt(DOF_RELIEF_MULTI)` avec
     `DOF_RELIEF_MULTI = 5,0` degrés de liberté physiques.
4. **Protocole P1, P7 et scripts Vulcan (jalon 3)** (`matseg/e080_fusion_regions.py`, `cluster/e080_vulcan.sbatch`,
   `cluster/e085_sneakers_vulcan.sbatch`) :
   - Sous-commandes CLI `recoloration` (`s03_croisement`, permutation RVB linéaire avant extraction) et `coherence3d`
     (relevé 3D sur la surface, reprojection sur 4 poses jusqu'à `61 deg` et contrôle par inférence indépendante sur la
     seconde pose, sous `GARDE_VERITE` avec `verite_open_count_3d = 0`).
   - Scripts SLURM hors ligne (`LF` strict via `cluster/.gitattributes`, `--account=aip-hervete`, `--mem=64G`,
     `HF_HUB_OFFLINE=1`, `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True`, `PYTHONNOUSERSITE=1`, `python -u -m`).

## Résultats mesurés

Toutes les métriques principales utilisent exactement `donnees.evaluation` sur `gt_annote = (gt > 0) & (gt < 255)` sans
filtre `purete` pour le F1 de frontières, avec une couverture Q16 de `1,000` sur tout le masque.

### 1. Banc d8 multi-matériaux et témoins homogènes (`E085_m1f`, commit `29c9d90`)

Calibration hors banc (`8/8` `spheres_separees = 1,0` strict, `0` avertissement, `verite_open_count = 0`) :

- `V = 1` : `geo` `tau_loc = 2,546`, `tau_glob = 2,864`, `sep = 5,582` (`ratio_pic = 3,683`), `geo_albedo`
  `tau_loc = 2,709`, `tau_glob = 3,047`, `sep = 5,432` (`ratio_pic = 3,662`).
- `V = 8` : `geo` `tau_loc = 3,772`, `tau_glob = 3,772`, `sep = 4,694` (`ratio_pic = 3,436`), `geo_albedo`
  `tau_loc = 3,694`, `tau_glob = 4,104`, `sep = 4,966` (`ratio_pic = 3,423`).

Synthèse sur les `6` scènes multi-matériaux (`s01`, `s03`, `s02c`, `s06a`, `s07_bol`, `moka_pot` réel v1) et les `5`
témoins homogènes (`rock`, `s04`, `s06b`, deux sphères) :

| Régime | Variante | ARI moy. | Plancher ARI | mIoU moy. | mSym moy. | `F1_b1` moy. | `F1_b2` moy. | Homog. `K = 1` |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `V = 8` | `constante` | 0,000 | 0,000 | 0,278 | 0,278 | 0,000 | 0,000 | `5/5` |
| `V = 8` | `couleur` | 0,302 | 0,000 | 0,486 | 0,471 | 0,358 | 0,370 | `4/5` (`s04 = 6`) |
| `V = 8` | `A` (0 albédo) | 0,661 | 0,256 | 0,811 | 0,644 | 0,484 | 0,527 | `4/5` (`s04 = 2`, `mIoU = 1,000`) |
| `V = 8` | `B` (0 albédo fusion) | 0,708 | 0,142 | 0,796 | **0,646** | 0,502 | 0,532 | **`5/5`** |
| `V = 8` | `C` | 0,704 | 0,273 | 0,819 | 0,625 | 0,506 | 0,548 | `4/5` (`s04 = 2`, `mIoU = 1,000`) |
| `V = 8` | **`D` (complet)** | **0,763** | **0,644** | **0,829** | 0,645 | **0,523** | **0,556** | **`5/5`** |
| `V = 1` | `B` (0 albédo fusion) | 0,383 | 0,000 | 0,571 | 0,464 | 0,224 | 0,264 | **`5/5`** |
| `V = 1` | **`D` (complet)** | **0,480** | 0,000 | **0,617** | **0,520** | **0,284** | **0,324** | **`5/5`** |

Détail par scène à `V = 8` (`E085_m1f D`) :

- `s01_sphere_coupee` : `K = 2/2`, `ARI = 0,972`, `mIoU = 0,986`, `mSym = 0,986`, `F1_b1 = 0,875`, `F1_b2 = 0,936`.
- `s03_croisement` : `K = 3/3`, `ARI = 0,854`, `mIoU = 0,864`, `mSym = 0,864` (`0,935` en `C`, `0,858` en `B`).
- `s02c_bande` (`2,4 %`) : `K = 4/2`, `ARI = 0,682`, `F1_b1 = 0,867`, `IoU_bande = 0,533` (`0,724` et `K = 2/2` en `A`,
  `0,730` et `bande = 0,595` en `B`).
- `s06a_reflets` (`5` mat.) : `K = 8/5`, `ARI = 0,755`, `mIoU = 0,800`, `or = 0,852`, `acier = 0,701` (en `A` sans
  albédo : **`ARI = 0,894`, `mIoU = 0,852`, `F1_b1 = 0,773`**, en `B` : `0,880`).
- `s07_bol` : `K = 2/2`, `ARI = 0,673`, `mIoU = 0,829`, `mSym = 0,829` (débloqué sur `A` à `D`, et `0,964`, `K = 2/2`,
  `mSym = 0,982`, `F1_b1 = 0,796` à `V = 1`).
- `moka_pot` réel (v1, `3` mat.) : `K = 12/3`, `ARI = 0,644`, `alu = 0,909`, `plastique = 0,787`, `laiton = 0,503`
  (en `A` et `C` : `laiton = 0,986`, à `V = 1` : `laiton = 0,972` sur les quatre variantes).

Contrôle de recoloration P1 sur `s03_croisement` (`V = 8`, `verite_open_count = 0`) : non validé sous la borne
`<= 0,02` (`A` : `K = 5/5`, `|Delta ARI| = 0,0332`, `ari_orig_vs_recol = 0,909`, `B` : `K = 3/3`, `0,858 -> 0,580`,
`C` : `0,935 -> 0,758`, `D` : `K = 3/3`, `0,854 -> 0,567`). Cette limite montre l'effet résiduel du découpage initial
`geo_albedo` et de l'ordre glouton de RAG-1 quand la chromaticité diffuse bascule.

### 2. Micro-relief analytique d4 sur `sneakers` (`E085_m2d`, calibration appariée `rock --micro-pentes`)

Calibration hors banc appariée `--micro-pentes` sur `rock` d8 et les deux sphères d4 (`4/4` `spheres_separees = 1,0`
strict, `0` avertissement, `verite_open_count = 0`, `rock K = 1/1` sur `A` à `D`) :

- `geo` (`A`, `C`) : `tau_loc = 3,094`, `tau_glob = 3,867`, `sep = 4,694` (`2` itérations).
- `geo_albedo` (`B`, `D`) : `tau_loc = 3,777`, `tau_glob = 3,777`, `sep = 4,966` (`1` itération).

Scores mesurés sur `martine/sneakers` d4 (pose `0`, `15` classes annotées visibles, `5 261` pixels `255` exclus,
`501 665` pixels notés, plafond superpixels `A_max = 0,9746` en `geo` et `0,9859` en `geo_albedo`, couverture `1,000`) :

| Variante | `K / K_gt` | ARI | `ARI_pur` | NMI | mIoU | mSym | `F1_b1` | `F1_b2` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `constante` | `1/15` | 0,000 | 0,000 | 0,000 | 0,016 | 0,016 | 0,000 | 0,000 |
| `couleur` | `5/15` | 0,190 | 0,202 | 0,441 | 0,145 | 0,145 | 0,433 | 0,560 |
| **`A` (0 albédo)** | **`15/15`** | **0,183** | **0,208** | 0,382 | 0,111 | **0,111** | 0,247 | 0,369 |
| `B` (0 albédo fusion) | `23/15` | 0,081 | 0,088 | 0,337 | **0,117** | 0,080 | 0,273 | 0,372 |
| **`C`** | `18/15` | 0,174 | 0,199 | **0,386** | 0,113 | 0,095 | 0,267 | **0,383** |
| `D` | `21/15` | 0,110 | 0,120 | 0,346 | 0,095 | 0,071 | **0,276** | 0,369 |

La variante `A` sans albédo passe de `0,010` (`E085_m2`, 4 descripteurs) et `0,045` (`E085_m2b`, sans plancher
systématique) à **`ARI = 0,183`, `NMI = 0,382`, `K = 15/15`**, retrouvant les principaux matériaux texturés (`cls 6 =
0,490`, `cls 2 = 0,423`, `cls 1 = 0,371`, `cls 9 = 0,195`, et en `C` `cls 2 = 0,546`, `cls 3 = 0,354`). En revanche, la
physique analytique F1-4 seule en d4 n'atteint pas la cible `ARI >= 0,55` sur les 16 sous-textiles fins de `sneakers`,
qui demandent des descripteurs multi-échelles pré-entraînés (voir `methode/relief-dino`).

### 3. Cohérence 3D multi-vues (P7, `verite_open_count_3d = 0`)

Relevé 3D sur la surface depuis la pose `0` et reprojection sur `4` poses espacées (jusqu'à `61 deg`), complété par une
inférence strictement indépendante sur la deuxième pose (`accord_independant_inter_poses`) :

| Scène (variante) | Poses évaluées (angle max) | COVIS3D ARI moy. (min) | COVIS3D mIoU | COVIS3D mSym | Accord indépendant `cross_ARI` (`N` px) |
|---|---|---:|---:|---:|---|
| `s01_sphere_coupee` (`D`, d8) | `0, 24, 73, 8` (`61,4 deg`) | **0,968** (`0,963`) | **0,981** | **0,981** | **0,893** (`22 053` px, `K = 2` vs `2`) |
| `s03_croisement` (`D`, d8) | `0, 24, 73, 8` (`61,4 deg`) | **0,915** (`0,854`) | **0,880** | **0,880** | **0,912** (`49 096` px, `K = 3` vs `4`) |
| `moka_pot` réel (`D`, d8) | `0, 17, 73, 16` (`61,1 deg`) | 0,549 (`0,251`, pose 17 `0,758`) | 0,692 | 0,181 | **0,810** (`48 837` px, `K = 12` vs `11`) |
| `sneakers` réel (`C`, d4) | `0, 18, 75, 16` (`61,3 deg`) | 0,149 (`0,125`, pose 75 `0,165`) | 0,114 | 0,100 | **0,643** (`337 271` px, `K = 18` vs `21`) |

Sur `moka_pot` et `sneakers`, les pixels `255` sont exclus sur chaque pose (`15..26` px sur `moka_pot`, `1 669..32 220`
px sur `sneakers`). Sur `s01` pose `8` et `s03` poses `8, 24, 73`, `1` à `2` pixels anti-aliasés de bord de vérité
terrain tombent hors du masque lancé (`couverture_gt = 0,99993..0,99999`, rapportée telle quelle sans masquage).

## Commandes de reproduction

Depuis `methode-ajustement-physique/`, avec `MATERIALS_SEG_DATA` défini :

```bash
uv run pytest tests/test_photometrie_dense.py tests/test_fusion_rag_dense.py tests/test_e080_eval.py tests/test_e080_integration.py tests/test_vulcan_scripts.py -q
uv run python -u -m matseg.e080_fusion_regions tout --sortie runs/E085_m1f --cache-dir runs/E085_cache_v3 --vues 1 8 --variantes A B C D
uv run python -u -m matseg.e080_fusion_regions recoloration --sortie runs/E085_m1f --vues 8 --variantes A B C D
uv run python -u -m matseg.e080_fusion_regions coherence3d --sortie runs/E085_m1f --scenes moka_pot --vues 8 --variantes D --cache-dir runs/E085_cache_v3
uv run python -u -m matseg.e080_fusion_regions calibrer --sortie runs/E085_m2d --vues 8 --variantes A B C D --micro-pentes --cache-dir runs/E085_cache_m2
uv run python -u -m matseg.e080_fusion_regions predire --sortie runs/E085_m2d --scenes rock sneakers --vues 8 --variantes A B C D --micro-pentes --cache-dir runs/E085_cache_m2
uv run python -u -m matseg.e080_fusion_regions noter --sortie runs/E085_m2d
uv run python -u -m matseg.e080_fusion_regions coherence3d --sortie runs/E085_m2d --scenes sneakers --vues 8 --variantes C --cache-dir runs/E085_cache_m2
```

Sur Vulcan (depuis `methode-ajustement-physique/`) :

```bash
sbatch cluster/e080_vulcan.sbatch
sbatch cluster/e085_sneakers_vulcan.sbatch
```

## Limites connues

- E016 reste la chaîne par défaut de la branche tant qu'une décision de groupe n'acte pas la promotion d'E085.
- La sur-segmentation fine sur `moka_pot` (`K = 12/3`) et `s06a` (`K = 8/5`) limite `mSym` (`0,645` à `V = 8`).
- Le contrôle de recoloration P1 sur `s03_croisement` reste au-dessus de `0,02` (`|Delta ARI| = 0,033` en `A`,
  `0,278..0,287` en `B`/`D`).
- En micro-relief pur sans VFM sur `sneakers` d4, la physique F1-4 atteint `ARI = 0,183` (`K = 15/15`, `NMI = 0,382`),
  ce qui reste loin des 16 sous-textiles fins captés par une approche avec encodeur pré-entraîné.
