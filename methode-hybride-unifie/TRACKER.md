# Suivi de la methode `hybride-unifie`

Branche de methode : `methode/hybride-unifie`.
Socle de reference : `PROJET.md` et `AGENTS.md`.

## Questions ouvertes

- [x] La diffusion harmonique certifiee en deux etapes debloque-t-elle la bande aveugle `[25 deg, 46 deg]`
  en vue unique `V = 1` (`ARI6 >= 0,65`, `moka_pot K = 3/3 ARI >= 0,82`, `s01 ARI >= 0,85`) tout en
  maintenant `5/5` homogenes `K = 1/1` et `|Delta ARI| <= 0,02` sur `s03` recolore ?
  Tranchee par E001 (2026-12-21) : **OUI** (`V = 1` `ARI6 = 0,665`, `moka_pot K = 3/3 ARI = 0,967`,
  `s01 K = 2/2 ARI = 0,934`, `s07_bol K = 2/2 ARI = 0,919`, `5/5` homogenes `K = 1/1`,
  `s03 |Delta ARI| = 0,0000`).
- [ ] Quel gain apporte la Partie B (fusion modulaire avec `RegionPhysGNN` et `dino_relief.api`) sur
  `s07_bol` (`V = 8`), `s02c_bande`, `s06a`, `s03` (`K = 3/3`) et `sneakers` d4 ?

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-21 | Creation de `methode/hybride-unifie` apres gel de `methode/champ-neuronal-brdf` (#49) | Cible conjointement le verrou `V = 1` (bande aveugle) et l'unification modulaire des meilleures briques du groupe |
| 2026-12-21 | Abandon du modele parametrique GGX mono-lobe VarPro (remplace la decision initiale du 2026-12-21) au profit de profils d'exces speculaire non parametriques par tranches angulaires `theta_h` appariees + RAG + consolidation rigide 1D (`+-1,9 deg`) + continuite de frontiere gardee par `b_star` | Le modele GGX mono-lobe souffrait d'un ecart de modele sur l'aluminium brosse (`moka_pot`) et le Multiscatter GGX Blender (`ARI6 = 0,246` en `V = 8`, `0,082` en `V = 1`). Les tranches appariees sans modele font bondir `V = 1` a `ARI6 = 0,665` et `V = 8` a `ARI6 = 0,703` avec `5/5` homogenes `K = 1/1` |
| 2026-12-21 | Diffusion harmonique de Dirichlet avec `gamma == 0` strict (`+ 1e-7`) dans la bande aveugle et `gamma = 40` sur les coeurs certifies | Meme un petit `gamma = 0,15` creait une longueur d'ecran de Yukawa de 4 mm bloquant la diffusion (`s01` en anneaux). Le regime Dirichlet exact propage proprement a travers toute la bande aveugle |
| 2026-12-21 | Chromaticite speculaire Q14 non saturee (`I_max < 0,80`, `sat_frac <= 0,001`, `exc < 0,75`), norme `||chroma||_2` symetrique RVB (100 % P1) et garde de coherence multi-LED (`cc / n >= 1,30`) | Elimine les faux reflets bleus dus a l'ecretage rouge ou a une aberration mono-LED sur l'aluminium de `moka_pot` tout en preservant la valve en laiton (`IoU = 0,986` en `V = 8`, `0,645` en `V = 1`) et l'or de `s06a` (`IoU = 0,745`) |
| 2026-12-21 | Calibration d'echelle Spectralon par moyenne RVB `pi * mean(rho_l) / 0,92` (au lieu de `max(rho_l) / 0,70`) et calibration unique de `tau_merge = max(1,45 * d_null, 0,16 * sep_spheres)` exclusivement sur `{rock, sphere_lambertian, sphere_specular}` | Corrige le facteur `1,68x` sur `c_illum_rig` (`[4,70, 3,86, 2,94]` en `V = 8`), garantit l'exacte symetrie P1 et verifie la separation des spheres directement par la distance du solveur (`2,77x` en `V = 8`, `4,28x` en `V = 1`) |

## Journal

- **2026-12-21** (`feat/v1-hybride-unifie`) : Creation de `methode/hybride-unifie` et de la branche de
  tache `feat/v1-hybride-unifie`. Diagnostic complet de l'echec du VarPro GGX mono-lobe (`runs/m1` et
  `runs/m1_v11`) puis conception, implementation et validation du solveur non parametrique par tranches
  angulaires appariees + Q14 multi-LED P1 + consolidation rigide 1D + test de continuite de frontiere
  `b_star` + diffusion harmonique de Dirichlet exacte. Tous les 7 tests unitaires passent (`2,28 s`),
  smoke test `extraire` sur `rock` (`V = 1`, `verite_open_count = 0`) valide, banc complet E001
  (`V = 8` et `V = 1`, 13 scenes dont `sneakers` d4 et `s03` recolore) execute sur CPU (`$0,00` Modal).
  Reste : audit Jalon 1 par `@critic`, puis integration Partie B (`RegionPhysGNN` + `dino_relief.api`).

## Experiences

### E001. Jalon 1 (Partie A CPU) - Profils angulaires apparies et diffusion harmonique de Dirichlet (`V = 8` et `V = 1`)

- **Question** : Le solveur CPU sans donnees d'entrainement (tranches `theta_h` appariees + Q14
  multi-LED P1 + consolidation rigide 1D + diffusion harmonique de Dirichlet `gamma == 0` en bande
  aveugle) franchit-il les objectifs `V = 1` (`ARI6 >= 0,65`, `moka_pot K = 3/3 ARI >= 0,82`,
  `s01 ARI >= 0,85`) et `5/5` homogenes `K = 1/1` avec `|Delta ARI| <= 0,02` sur `s03` recolore,
  `verite_open_count == 0` et `$0,00` Modal ?
- **Donnees** : 13 scenes (`rock`, `sphere_lambertian`, `sphere_specular`, `s06b_rugosite_variable`,
  `s04_facettes`, `s01_sphere_coupee`, `s02c_bande`, `s03_croisement`, `s03_croisement_recol`,
  `s06a_reflets`, `s07_bol`, `moka_pot`, `sneakers` d4) en `V = 8` et `V = 1` (caches `1,6 mm`
  extraits sous `GARDE_VERITE`, `verite_open_count == 0`, zero acces a `plate`, `straw_hat` ou S30).
- **Commandes exactes** (depuis `methode-hybride-unifie/`, `$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"`) :
  - `uv run pytest -v` (7/7 PASS en `2,28 s`)
  - `uv run python -u -m hybride_unifie.cli extraire --cache-dir runs/cache_smoke --n-vues 1 --scenes rock --force` (`10999` surfels, `38,0 s`, `verite_open_count = 0`)
  - `uv run python -u -m hybride_unifie.cli tout --cache-dir runs/cache --sortie runs/m1_final --vues 8 1`
- **Commit** : voir le commit `feat(hybride)` de cette branche (consigne juste apres le commit).
- **Cout Modal** : `$0,00` (100 % CPU local, compte `xelemasmurf` inchange pour cette methode).
- **Calibration hors banc (`{rock, sphere_lambertian, sphere_specular}`, `verite_open_count == 0`)** :
  - `V = 1` : `c_illum = [4,984, 4,092, 2,545]`, `d_null = 0,349` (`rock = 0,186`, `sl = 0,348`,
    `ss = 0,349`) -> `tau_merge = 0,505`, `sep_spheres = 2,163` (`4,28x tau`, `separees = True`).
  - `V = 8` : `c_illum = [4,703, 3,864, 2,941]`, `d_null = 0,436` (`rock = 0,091`, `sl = 0,268`,
    `ss = 0,436`) -> `tau_merge = 0,633`, `sep_spheres = 1,752` (`2,77x tau`, `separees = True`).
- **Resultats exacts (`runs/m1_final/evaluation_v1.json` et `evaluation_v8.json`, `donnees.evaluation` sans `purete`, couverture Q16 `1,000` partout, `verite_open_count_pred == 0`, etiquette `255` exclue sur `sneakers` avec `501665` pixels annotes)** :

| Scene | `V=1` K | `V=1` ARI | `V=1` mSym | `V=1` F1_b1 | `V=8` K | `V=8` ARI | `V=8` mSym | `V=8` F1_b1 | Classes cles (`V=1` / `V=8`) |
|---|---|---|---|---|---|---|---|---|---|
| `rock` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | homogene |
| `sphere_lambertian` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | homogene |
| `sphere_specular` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | homogene |
| `s06b_rugosite_variable` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | veines lisses `K=1/1` |
| `s04_facettes` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | facettes `K=1/1` |
| `s01_sphere_coupee` | `2/2` | `0,934` | `0,966` | `0,624` | `2/2` | `0,912` | `0,954` | `0,579` | - |
| `s02c_bande` | `1/2` | `0,000` | `0,488` | `0,000` | `2/2` | `0,564` | `0,697` | `0,690` | `bande = 0,000 / 0,410` |
| `s03_croisement` | `2/3` | `0,705` | `0,557` | `0,490` | `2/3` | `0,945` | `0,646` | `0,736` | recolore `|Delta ARI| = 0,0000 / 0,0000` |
| `s06a_reflets` | `4/5` | `0,466` | `0,266` | `0,256` | `5/5` | `0,786` | `0,787` | `0,744` | `acier = 0,000 / 0,726`, `or = 0,000 / 0,745` |
| `s07_bol` | `2/2` | `0,919` | `0,959` | `0,674` | `2/2` | `0,071` | `0,399` | `0,777` | cavite concave |
| `moka_pot` | `3/3` | `0,967` | `0,866` | `0,505` | `3/3` | `0,941` | `0,964` | `0,422` | `alu = 0,994 / 0,989`, `plast = 0,959 / 0,918`, `laiton = 0,645 / 0,986` |
| **Moyenne 6 multi d8** | - | **`0,665`** | **`0,684`** | `0,425` | - | **`0,703`** | **`0,741`** | `0,658` | **Homog `K=1/1` : `5/5` (`V=1`) et `5/5` (`V=8`)** |
| `sneakers` d4 (Partie A seule) | `3/15` | `0,081` | `0,049` | `0,243` | `3/15` | `0,124` | `0,085` | `0,365` | attend fusion Partie B (`dino_relief.api`) |

- **Conclusion et suite** :
  - **Jalon `V = 1` entierement franchi** (`ARI6 = 0,665 >= 0,65`, `moka_pot K = 3/3 ARI = 0,967 >= 0,82`,
    `s01 K = 2/2 ARI = 0,934 >= 0,85`, `5/5` homogenes `K = 1/1`, `s03 |Delta ARI| = 0,0000`).
  - **`moka_pot` `V = 8` franchit les 3 seuils par classe** (`alu = 0,989 >= 0,88`, `plastique = 0,918 >= 0,88`,
    `laiton = 0,986 >= 0,90`) sans aucun jeu d'entrainement, et `s06a` atteint `K = 5/5` (`ARI = 0,786`).
  - **Limites mesurees a traiter en Partie B** :
    1. `s07_bol` en `V = 8` (`ARI = 0,071`, la paroi exterieure `sc = 7` ne disposant que des tranches
       `b3..b5` fusionne avec l'interieur au seuil `tau_merge = 0,633`, alors qu'en `V = 1` a
       `tau_merge = 0,505` elle atteint `ARI = 0,919`).
    2. `s02c_bande` (`bande = 0,410` en `V = 8`, et 100 % hors du cone `< 16 deg` en `V = 1`) et
       bande minoritaire `g1` de `s03` (`K = 2/3`).
    3. `sneakers` d4 (`ARI = 0,124` en photometrie pure) necessite le branchement de `dino_relief.api`
       et `RegionPhysGNN` dans `fusion.py` (Partie B).

## Bibliographie

- [x] Grady (2006), *Random Walks for Image Segmentation*, IEEE TPAMI : diffusion harmonique exacte sur graphe a partir d'ancres certifiees, principe du maximum et solution globale unique.
- [x] Golub et Pereyra (1973), *The Differentiation of Pseudo-Inverses and Nonlinear Least Squares Problems Whose Variables Separate*, SIAM J. Numer. Anal. : projection variable analytique.

## Prochaines etapes

1. Faire auditer le Jalon 1 (E001, `feat/v1-hybride-unifie`) par `@critic`.
2. Une fois le Jalon 1 valide, fusionner `feat/v1-hybride-unifie` dans `methode/hybride-unifie`.
3. Lancer la Partie B sur une nouvelle branche de tache : brancher `dino_relief.api` (#69) pour
   `sneakers` d4 et `RegionPhysGNN` (`methode/reseau-regions`) dans `fusion.py` afin de fermer
   simultanement `V = 8` (`s07_bol`, `s02c_bande`, `s06a`, `s03 K = 3/3`), `V = 1` et `sneakers` d4.
