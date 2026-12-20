# E083. Signatures angulaires denses par petites régions compactes

2026-12-20 · Test falsifiable #1 (voie A du [plan S30](plan-s30-idees-mathis.md)), exécuté au commit gelé `a40d40d` sur
la branche `exp/e083-signatures-angulaires-denses`, sans GPU (`7 min 54 s` sur CPU local avec `embreex`, `0` lecture
de `verite/` en calibration et en prédiction).

## Question et protocole

> La mutualisation des observations angulaires dans de petites régions compactes (2 mm) améliore-t-elle une
> segmentation à `K` inconnu, comparée au point seul et à la couleur, sans découper les matériaux uniformes ni effacer
> les petites régions ?

- **Calibration exclusivement hors banc** : `martine/rock` d8 (pose 0, `V = 1` puis `V = 8` poses farthest-point
  `[0, 24, 73, 8, 10, 77, 83, 13]`). Échelle robuste des résidus diffus : `s = 0,0416` (`V = 1`) et `s = 0,0448`
  (`V = 8`). Pénalité `lambda` sur `regional_2mm` : `0,1554` (`V = 1`) et `0,0475` (`V = 8`).
- **Évaluation gelée en une passe** : 6 scènes d8 (`s01_sphere_coupee`, `s03_croisement`, `s02c_bande`, `s04_facettes`,
  `s06b_rugosite_variable` dans `synthetic-cluster`, et `moka_pot` dans `martine`). `plate` et `straw_hat` restent
  fermés (réservés à E082).
- **Reproduire** (depuis `methode-ajustement-physique/`, avec `MATERIALS_SEG_DATA` défini) :

```bash
uv run python -m matseg.e083_signatures_denses calibrer --sortie runs/E083
uv run python -m matseg.e083_signatures_denses predire --sortie runs/E083
uv run python -m matseg.e083_signatures_denses noter --sortie runs/E083
```

## Résultats mesurés (`V = 8`, pose 0, d8)

| Scène | Constante ARI | Couleur ARI (`K`) | Ponctuel ARI (`K`, `F1_b1`) | **Régional 2 mm ARI (`K`, `mSym`, `F1_b1`)** | Couv. `< 7°` px -> rég |
|---|---:|---:|---:|---:|---:|
| `rock` (calib.) | 1,000 | 1,000 (1) | 1,000 (1, n/a) | **1,000** (1/1, 1,000, n/a) | 79,9 % -> 92,0 % |
| `s01_sphere_coupee` | 0,000 | 0,000 (1) | 0,294 (2, 0,107) | **0,312** (2/2, 0,638, **0,213**) | 60,9 % -> 63,7 % |
| `s03_croisement` | 0,000 | 0,464 (3) | 0,528 (2, 0,273) | **0,495** (2/3, 0,482, **0,496**) | 72,2 % -> 74,2 % |
| `s02c_bande` | 0,000 | 0,000 (1) | 0,000 (1, 0,000) | **0,000** (1/2, 0,496, 0,000) | 74,8 % -> 78,8 % |
| `s04_facettes` | 1,000 | 0,000 (5) | 0,000 (2, n/a) | **0,000** (3/1, 0,187, n/a) | 84,7 % -> 86,5 % |
| `s06b_rugosite_variable` | 1,000 | 1,000 (1) | 1,000 (1, n/a) | **1,000** (1/1, 1,000, n/a) | 65,2 % -> 68,2 % |
| `moka_pot` (réel) | 0,000 | -0,046 (2) | -0,004 (2, 0,012) | **-0,015** (2/3, 0,213, 0,028) | **55,7 % -> 88,9 %** |

En vue unique (`V = 1`), `NoSig` reste entre `43 %` et `50 %` sur les scènes synthétiques (`s01`, `s03`, `s02c`,
`s06b`), ce qui mène `ponctuel` et `regional_2mm` à `K = 1` sur `s01`, `s03`, `s02c` et `s06b` (et `K = 2` sur
`s04_facettes` et `moka_pot`, avec couverture `< 7°` qui passe déjà de `22,8 %` à `42,8 %` sur `moka_pot`).

## Conservation exacte du découpage compact (`2 mm` et `1 mm`)

| Scène | Régions 2 mm | `A_max` (2 mm) | **`IoU*` par classe (2 mm)** | `IoU*` classe min. (1 mm) |
|---|---:|---:|---|---:|
| `s01_sphere_coupee` | 5 070 | 0,9959 | `{1: 0,993, 2: 0,990}` | 0,994 |
| `s03_croisement` | 10 773 | 0,9971 | `{1: 0,971, 2: 0,996, 3: 0,991}` | 0,996 |
| `s02c_bande` (bande 3 mm, 2,4 %) | 7 036 | 0,9941 | `{1: 0,994, 2: 0,786}` | **0,900** |
| `moka_pot` (dont laiton classe 3) | 10 654 | 0,9986 | `{1: 0,998, 2: 0,988, 3: 0,986}` | **0,993** |

## Verdict et diagnostic (`PIVOT`)

**Verdict automatique : `PIVOT`.** Deux critères GO passent (`s01`/`s03` à `V = 8` au-dessus de `0,30` d'ARI,
couverture 100 % Q16) et le critère `STOP` est écarté (`regional_2mm` bat `ponctuel` sur `s01` en ARI et double le
F-score de frontière sur `s01` et `s03` : `0,213` contre `0,107`, et `0,496` contre `0,273`).

Les quatre causes d'échec restantes sont localisées sans ambiguïté :

1. **Le découpage 2 mm n'est PAS le goulot d'étranglement.** Il conserve `IoU*_bande = 0,786` sur `s02c` (`0,900` à
   1 mm) et **`IoU*_laiton = 0,986`** sur `moka_pot` (là où l'échantillonnage épars à 6 000 points perdait le laiton).
   En outre, la mise en commun régionale fait passer la couverture `< 7°` sur `moka_pot` de `55,7 %` à **`88,9 %`**.
2. **Effacement de `s02c` et du 3e matériau de `s03` par la pénalité globale de k-means.** Dans `J_K = D_K + lambda(K-1)`,
   `D_K` est moyennée sur l'aire totale de l'objet : une bande de `2,4 %` (`s02c`) ne peut baisser `D_K` que d'au plus
   `0,024 * Delta^2`, ce qui passe sous `lambda = 0,0475`. Il faut remplacer le k-means global par un test de fusion
   **local par paire de régions** (graphe d'adjacence RAG + candidats distants, comme prévu dans E080).
3. **Scission de `s04_facettes` (`K = 3/1`) par fuite d'albédo dans le bruit non normalisé.** L'excès `b - diffus_xv`
   n'est ni divisé par l'albédo diffus (ou pondéré par le bruit `a + b I`) ni corrigé des gains LED : une facette claire
   et une facette sombre d'un même matériau n'ont pas la même variance d'excès face à un `s` constant de `rock`.
4. **Échec sur `moka_pot` réel (`ARI = -0,015`)** : absence de calibration des gains LED (biais 8 à 16 % des LED basses
   MARTINE), écrêtage des pics métalliques au seuil `0,90` (masquant l'aluminium), et absence de chromaticité spéculaire
   RVB (Q14) ainsi que de l'albédo P1.

## Suite recommandée (E080 / S30 et futur passage GPU)

1. **Un seul pivot ciblé (CPU/Modal puis E080)** : garder ce substrat dense de régions de 2 mm (qui résout la
   conservation des petites pièces) et remplacer le k-means global + excès brut par : (a) calibration globale des gains
   LED + normalisation du résidu par le bruit `sqrt(a + b I)` (et chromaticité spéculaire RVB avant écrêtage pour Q14),
   (b) fusion locale par graphe d'adjacence RAG + candidats distants (qui n'écrase plus les régions de 2,4 %) avec les
   4 usages de l'albédo P1 prévus par E080.
2. **Dès l'ouverture de l'accès Vulcan L40S** : exploiter les GPU pour accélérer l'ajustement physique complet par
   région (VarPro Diélectrique contre Conducteur + d4 micro-pentes F1-4 pour `s09_relief`/`sneakers`) et tester
   l'ablation en 3D sur les 84 vues (P7).
