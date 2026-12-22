# Evaluation gelee sur les 7 scenes realistes s09-s15 (resolution d4, 2026-12-21)

## 1. Resume executif

Les 7 scenes realistes jamais vues (`s09_relief`, `s10_sneaker`, `s11_camera_cinema`, `s12_montre`, `s13_moulin_cafe`, `s14_polaroid`, `s15_tore_croisement`) ont ete rendues sur Modal L40S sur les 8 poses deterministes d'evaluation en `d4` (`0, 24, 73, 8, 10, 77, 83, 13`), finalisees et verifiees par `banc.verifier` (`somme` et `cameras_et_verite` valides sur 7/7 scenes, presence de `materiau_sous_verre.png` confirmee sur `s11`, `s12` et `s14`).

Les 6 methodes (`constante`, `couleur`, `ajustement-physique`, `reseau-regions`, `dino-microrelief`, `hybride-unifie`) ont ensuite ete evaluees de maniere **100 % gelee** en `V = 8` et `V = 1` (pose cible `0`), sans aucun re-reglage d'hyperparametre sur `s09` a `s15`, avec **`verite_open_count == 0`** verifie sur chaque execution.

Synthese des moyennes sur les 7 scenes realistes en `d4` (`materiau.png`, pose `0`) :

- **Multi-vues `V = 8`** :
  - **`reseau-regions` (GNN V4.5, 0 VFM, avec micro-pentes)** obtient le meilleur **`ARI` moyen (`0,596`)** en combinant un bon niveau sur les objets a micro-relief (`s09 = 0,502`, `s10 = 0,597`) et sur les objets lisses (`s13 = 0,930`, `s14 = 0,852`, `s15 = 0,981`), tout en etant la methode active la plus rapide (`72` a `144 s` par scene).
  - **`hybride-unifie` (Champion GNN+M1 `d4`, `9a251dc`)** obtient les meilleurs **`mSym` (`0,476`)**, **`F1_b1` (`0,532`)** et **`F1_b2` (`0,578`)**, avec des scores quasi parfaits sur les trois scenes lisses ou satinees (`s13 = 0,995`, `s14 = 0,969`, `s15 = 0,991`, moyenne `ARI = 0,985`), mais chute sur `s09_relief` (`0,088`), `s10_sneaker` (`0,211`) et `s12_montre` (`0,239`) parce que sa branche unifiee desactive les micro-pentes et qu'aucun routeur automatique vers sa branche `microrelief` vendoree n'existe dans `9a251dc`.
  - **`dino-microrelief` (SpecFreeDINOv2DoRA + DINOv2 blanchi)** obtient le meilleur **`mIoU` moyen (`0,540`)** en `V = 8`, domine `s12_montre` (`ARI = 0,569`, separation nette fibre de carbone vs caoutchouc) et detecte les 6 classes de `s10_sneaker` (`mIoU = 0,435`), mais sa sur-segmentation (`K = 12` a `20` sur les objets complexes) degrade son `mSym` (`0,253`).
  - **`ajustement-physique` (E085-D analytique CPU `--micro-pentes`)** atteint `ARI = 0,496` mais sur-segmente fortement les maillages realistes a usure spatiale (`K = 62` sur `s11`, `K = 57` sur `s12`, `K = 35` sur `s13`), ce qui ramene son `mSym` moyen a `0,171`.
- **Vue unique `V = 1`** :
  - **`dino-microrelief`** prend la tete sur **`ARI` (`0,414`)**, **`mIoU` (`0,440`)** et **`mSym` (`0,351`)**, devant `reseau-regions` (`ARI = 0,390`) et le temoin `couleur` (`ARI = 0,366`).
- **Verre (`s11`, `s12`, `s14`)** :
  - Sur la **pose cible `0`**, le verre est integralement occulte sur les 3 scenes (`0 px` de difference entre `materiau.png` et `materiau_sous_verre.png`). Les scores surface et sous verre sont donc strictement identiques sur la pose `0`. Le verre apparait sur la pose `24` (`0,62 %` sur `s11`, `10,90 %` sur `s12`, `2,78 %` sur `s14`) et la pose `10`.

---

## 2. Protocole, commits, verifications et garanties anti-triche

### 2.1 Branches et commits geles

| Composant | Branche | Commit | Notes de configuration |
|---|---|---|---|
| Banc realiste | `feat/banc-scenes-realistes` | `da55446` | Rendu 8 poses `d4` (`0, 24, 73, 8, 10, 77, 83, 13`), Blender 5.2.6 CUDA sur Modal L40S |
| `ajustement-physique` | `methode/ajustement-physique` | `455f2b5` | E085 variante D (`geo_albedo` + VarPro) avec `--micro-pentes` (12 descripteurs O(2) F1-4), calibre hors banc (`rock` d8 + 2 spheres `d4`), 100 % CPU |
| `reseau-regions` | `methode/reseau-regions` | `323d036` | `RegionPhysGNN` V4.5 (`0` VFM, `best.pt`), `geo_albedo`, `taille_region_mm = 2,0` en `d4`, `calculer_micro_pentes = True`, `poids_varpro = 0,0`, calibre hors banc (`rock_mr` + 2 spheres `d4`) |
| `dino-microrelief` | `methode/dino-microrelief` | `33f4d16` | Phase 4 E004 : `SpecFreeDINOv2DoRA` (`duel_v4/dora_dino_weights.pt`) + DINOv2 zero-shot blanchi sur 3 temoins synthetiques externes (`zs_weight = 1,0`), photometrie P8 + RAG `geo_albedo` (`safety_factor = 1,35`) |
| `hybride-unifie` | `methode/hybride-unifie` | `9a251dc` | Branche unifiee native en `d4` : `V = 8` (`RegionPhysGNN` `2,0 mm`, `calculer_micro_pentes = False` + `fusionner_gnn_et_physique` M1 + `raffiner_corridor_multivues_p1`), `V = 1` (diffusion harmonique de Dirichlet M1). Aucun routeur automatique vers la branche `microrelief` vendoree dans `9a251dc` |

Transparence sur le comportement `d4` et les objets mixtes :

- Les 4 methodes actives acceptent nativement le niveau `d4` (`2560 x 2048` px, 30 LED, 8 poses exactes). Aucun sous-echantillonnage force vers `d8` n'a ete necessaire.
- Sur `hybride-unifie` (`9a251dc`), la branche `microrelief` vendoree dans `cli.py` n'est declenchee que par le nom de scene `"sneakers"` code en dur, sans detecteur automatique de micro-relief. Pour respecter strictement l'evaluation gelee sans bricolage par nom de scene, `hybride-unifie` a ete evalue sur sa branche unifiee native (`GNN + M1 + corridor` en `V = 8`, `M1` en `V = 1`).
- Les 8 poses d'evaluation ont ete alignees de maniere identique (`[0, 24, 73, 8, 10, 77, 83, 13]` en `V = 8`, `[0]` en `V = 1`) sur toutes les methodes, afin d'eviter les decalages d'indice de pose (`pose 73` vs `74` ou `18`) dus au centrage du barycentre par maillage.

### 2.2 Verification du rendu et de la finalisation (`banc.verifier`)

Toutes les 7 scenes ont passe `banc.finaliser` puis `banc.verifier --controles somme cameras_et_verite` avec `ok = true` :

| Scene | Faces `gt.ply` | Duree rendu L40S | `somme` q99 | `iou_silhouette_min` | `accord_pur_min` | `K_gt` (pose 0 / total) | `materiau_sous_verre.png` |
|---|---|---|---|---|---|---|---|
| `s09_relief` | 8,05 M | 1401 s | `4,3e-4` (ok) | `0,9996` (ok) | `1,0000` | 4 / 4 | non (sans verre) |
| `s10_sneaker` | 18,95 M | 3057 s | `4,3e-4` (ok) | `0,9995` (ok) | `0,9999` | 6 / 6 | non (sans verre) |
| `s11_camera_cinema` | 154 k | 1298 s | `4,3e-4` (ok) | `0,9987` (ok) | `>= 0,999` | 4 / 5 | oui (`0 px` diff pose 0, `1339 px` pose 24) |
| `s12_montre` | 148 k | 978 s | `4,3e-4` (ok) | `>= 0,999` (ok) | `>= 0,999` | 4 / 6 | oui (`0 px` diff pose 0, `24595 px` pose 24) |
| `s13_moulin_cafe` | 76 k | 878 s | `4,3e-4` (ok) | `>= 0,999` (ok) | `>= 0,999` | 3 / 4 | non (sans verre) |
| `s14_polaroid` | 271 k | 1020 s | `4,3e-4` (ok) | `0,9993` (ok) | `>= 0,999` | 4 / 5 | oui (`0 px` diff pose 0, `8780 px` pose 24) |
| `s15_tore_croisement` | 2,16 M | 1435 s | `4,3e-4` (ok) | `0,9993` (ok) | `>= 0,999` | 3 / 3 | non (sans verre) |

### 2.3 Garanties anti-triche et depot Git

- `verite_open_count == 0` verifie pour les 6 methodes et les 7 scenes (`resultats.json` -> `protocole.verite_open_count_par_methode`), et aucun dossier `verite/` n'a ete televersé sur les conteneurs CPU Modal d'evaluation.
- Metriques calculees uniquement via `donnees.evaluation` : `gt_annote = (gt > 0) & (gt < 255)`, `f1_frontieres` sans filtre `purete`, `miou_symetrique`.
- `plate`, `straw_hat` et le lot S30 (`30001..30999`) sont restes strictement fermes.
- Zero fichier suivi modifie sur `main` (`materials-segmentation-socle`), tous les scripts et resultats sont ranges dans `runs/eval-realistes-2026-12-21/`.

---

## 3. Resultats chiffres complets

### 3.1 Synthese globale sur les 7 scenes (`s09` a `s15`, `d4`, pose `0`)

#### Regime multi-vues `V = 8`

| Methode | ARI moy. | ARI min | mIoU moy. | mSym moy. | F1_b1 moy. | F1_b2 moy. | K exact | `verite_open` |
|---|---|---|---|---|---|---|---|---|
| `constante` | 0,000 | 0,000 | 0,171 | 0,171 | 0,001 | 0,003 | 0/7 | 0 |
| `couleur` (Lab) | 0,372 | 0,129 | 0,399 | 0,364 | 0,452 | 0,507 | 1/7 | 0 |
| `ajustement-physique` | 0,496 | 0,141 | 0,490 | 0,171 | 0,424 | 0,515 | 0/7 | 0 |
| **`reseau-regions` (GNN)** | **0,596** | 0,073 | 0,514 | 0,355 | 0,427 | 0,517 | 1/7 | 0 |
| **`dino-microrelief`** | 0,515 | 0,121 | **0,540** | 0,253 | 0,315 | 0,391 | 0/7 | 0 |
| **`hybride-unifie`** | 0,526 | 0,088 | 0,535 | **0,476** | **0,532** | **0,578** | 1/7 | 0 |

#### Regime vue unique `V = 1`

| Methode | ARI moy. | ARI min | mIoU moy. | mSym moy. | F1_b1 moy. | F1_b2 moy. | K exact | `verite_open` |
|---|---|---|---|---|---|---|---|---|
| `constante` | 0,000 | 0,000 | 0,171 | 0,171 | 0,001 | 0,003 | 0/7 | 0 |
| `couleur` (Lab) | 0,366 | 0,133 | 0,381 | 0,338 | **0,439** | **0,493** | 1/7 | 0 |
| `ajustement-physique` | 0,336 | 0,018 | 0,404 | 0,208 | 0,332 | 0,397 | 1/7 | 0 |
| `reseau-regions` (GNN) | 0,390 | 0,047 | 0,420 | 0,282 | 0,323 | 0,397 | 0/7 | 0 |
| **`dino-microrelief`** | **0,414** | 0,065 | **0,440** | **0,351** | 0,237 | 0,285 | 1/7 | 0 |
| `hybride-unifie` | 0,290 | 0,106 | 0,337 | 0,324 | 0,287 | 0,355 | **2/7** | 0 |

### 3.2 Detail par scene en `V = 8` (`d4`, pose `0`, `materiau.png`)

| Scene (`K_gt`) | Methode | `K_pred` | ARI | mIoU | mSym | F1_b1 | F1_b2 | Couv. GT | Duree |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`s09_relief`** (4) | `couleur` | 3/4 | 0,129 | 0,201 | 0,201 | 0,083 | 0,136 | 1,0000 | 262,8 s |
| | `ajustement-physique` | 2/4 | 0,488 | 0,395 | 0,395 | 0,415 | 0,528 | 1,0000 | 276,7 s |
| | **`reseau-regions`** | 2/4 | **0,502** | **0,405** | **0,405** | **0,477** | **0,619** | 1,0000 | 85,4 s |
| | `dino-microrelief` | 3/4 | 0,479 | 0,397 | 0,397 | 0,044 | 0,110 | 1,0000 | 107,0 s |
| | `hybride-unifie` | 2/4 | 0,088 | 0,189 | 0,189 | 0,066 | 0,076 | 1,0000 | 237,1 s |
| **`s10_sneaker`** (6) | `couleur` | 5/6 | 0,144 | 0,281 | 0,281 | **0,608** | **0,665** | 1,0000 | 399,4 s |
| | `ajustement-physique` | 10/6 | 0,269 | 0,215 | 0,129 | 0,555 | 0,660 | 1,0000 | 433,4 s |
| | **`reseau-regions`** | 5/6 | **0,597** | 0,313 | **0,313** | 0,431 | 0,557 | 1,0000 | 143,8 s |
| | `dino-microrelief` | 15/6 | 0,287 | **0,435** | 0,174 | 0,232 | 0,319 | 1,0000 | 230,7 s |
| | `hybride-unifie` | 3/6 | 0,211 | 0,217 | 0,217 | 0,304 | 0,329 | 1,0000 | 388,2 s |
| **`s11_camera_cinema`** (4) | **`couleur`** | 3/4 | **0,362** | **0,289** | **0,289** | 0,599 | 0,708 | 0,9999 | 386,0 s |
| | `ajustement-physique` | 62/4 | 0,141 | 0,246 | 0,016 | 0,629 | **0,722** | 0,9999 | 450,2 s |
| | `reseau-regions` | 10/4 | 0,073 | 0,200 | 0,080 | 0,410 | 0,498 | 1,0000 | 92,9 s |
| | `dino-microrelief` | 16/4 | 0,121 | 0,157 | 0,039 | **0,638** | 0,713 | 0,9999 | 149,8 s |
| | `hybride-unifie` | 6/4 | 0,191 | 0,260 | 0,173 | 0,572 | 0,631 | 1,0000 | 231,7 s |
| **`s12_montre`** (4) | `couleur` | 5/4 | 0,369 | **0,567** | **0,453** | **0,423** | **0,504** | 0,9999 | 277,0 s |
| | `ajustement-physique` | 57/4 | 0,189 | 0,291 | 0,020 | 0,312 | 0,373 | 0,9999 | 316,2 s |
| | `reseau-regions` | 12/4 | 0,236 | 0,462 | 0,154 | 0,356 | 0,408 | 1,0000 | 76,8 s |
| | **`dino-microrelief`** | 20/4 | **0,569** | 0,560 | 0,112 | 0,417 | 0,497 | 0,9999 | 98,3 s |
| | `hybride-unifie` | 5/4 | 0,239 | 0,385 | 0,308 | 0,377 | 0,415 | 1,0000 | 168,2 s |
| **`s13_moulin_cafe`** (3) | `couleur` | 4/3 | 0,237 | 0,534 | 0,400 | 0,098 | 0,107 | 1,0000 | 218,5 s |
| | `ajustement-physique` | 35/3 | 0,524 | 0,581 | 0,050 | 0,123 | 0,171 | 1,0000 | 238,4 s |
| | `reseau-regions` | 7/3 | 0,930 | 0,759 | 0,325 | 0,279 | 0,405 | 1,0000 | 105,2 s |
| | `dino-microrelief` | 12/3 | 0,460 | 0,790 | 0,198 | 0,126 | 0,182 | 1,0000 | 154,4 s |
| | **`hybride-unifie`** | 4/3 | **0,995** | **0,986** | **0,740** | **0,820** | **0,833** | 1,0000 | 197,8 s |
| **`s14_polaroid`** (4) | `couleur` | 3/4 | 0,936 | 0,487 | 0,487 | **0,874** | **0,896** | 1,0000 | 207,1 s |
| | `ajustement-physique` | 13/4 | 0,886 | **0,712** | 0,219 | 0,339 | 0,525 | 1,0000 | 221,4 s |
| | `reseau-regions` | **4/4** | 0,852 | 0,469 | 0,469 | 0,353 | 0,400 | 1,0000 | 93,2 s |
| | `dino-microrelief` | 7/4 | 0,841 | 0,584 | 0,334 | 0,387 | 0,523 | 1,0000 | 118,2 s |
| | **`hybride-unifie`** | 3/4 | **0,969** | **0,712** | **0,712** | 0,696 | 0,841 | 1,0000 | 201,1 s |
| **`s15_tore_croisement`** (3) | `couleur` | **3/3** | 0,424 | 0,436 | 0,436 | 0,476 | 0,532 | 1,0000 | 227,0 s |
| | `ajustement-physique` | 8/3 | 0,975 | 0,987 | 0,370 | 0,595 | 0,628 | 1,0000 | 242,8 s |
| | `reseau-regions` | 4/3 | 0,981 | 0,989 | 0,742 | 0,682 | 0,731 | 1,0000 | 71,9 s |
| | `dino-microrelief` | 5/3 | 0,848 | 0,858 | 0,514 | 0,357 | 0,394 | 1,0000 | 100,3 s |
| | **`hybride-unifie`** | **3/3** | **0,991** | **0,994** | **0,994** | **0,890** | **0,919** | 1,0000 | 180,1 s |

### 3.3 Detail par scene en `V = 1` (`d4`, pose `0`, `materiau.png`)

| Scene (`K_gt`) | `couleur` (K / ARI / mSym) | `ajust.-phys.` (K / ARI / mSym) | `reseau-reg.` (K / ARI / mSym) | `dino-relief` (K / ARI / mSym) | `hybride-unif.` (K / ARI / mSym) |
|---|---|---|---|---|---|
| `s09_relief` (4) | 3/4 / 0,133 / 0,206 | **3/4 / 0,508 / 0,493** | 2/4 / 0,503 / 0,404 | 3/4 / 0,480 / 0,396 | 3/4 / 0,118 / 0,205 |
| `s10_sneaker` (6) | 5/6 / 0,143 / 0,280 | 12/6 / 0,247 / 0,095 | 7/6 / 0,261 / 0,173 | **5/6 / 0,414 / 0,289** | 2/6 / 0,195 / 0,153 |
| `s11_camera_cinema` (4) | **3/4 / 0,387 / 0,296** | 49/4 / 0,122 / 0,023 | 8/4 / 0,125 / 0,106 | 7/4 / 0,360 / 0,140 | 3/4 / 0,230 / 0,253 |
| `s12_montre` (4) | 5/4 / 0,321 / 0,350 | 30/4 / 0,180 / 0,033 | 6/4 / 0,207 / 0,262 | **6/4 / 0,329 / 0,180** | 4/4 / 0,105 / **0,361** |
| `s13_moulin_cafe` (3) | 5/3 / 0,217 / 0,312 | **16/3 / 0,912 / 0,160** | 7/3 / 0,706 / 0,261 | 6/3 / 0,532 / **0,428** | 4/3 / 0,245 / 0,289 |
| `s14_polaroid` (4) | **3/4 / 0,936 / 0,487** | 4/4 / 0,018 / 0,320 | 3/4 / 0,047 / 0,237 | 2/4 / 0,065 / 0,243 | 2/4 / 0,597 / 0,368 |
| `s15_tore_croisement` (3) | 3/3 / 0,425 / 0,436 | 4/3 / 0,364 / 0,335 | **5/3 / 0,878 / 0,527** | 3/3 / 0,721 / **0,784** | 3/3 / 0,537 / 0,635 |

### 3.4 Double notation sur les 3 scenes avec verre (`s11`, `s12`, `s14`)

| Methode (`V = 8`, pose `0`) | `s11` surf. / sous verre | `s12` surf. / sous verre | `s14` surf. / sous verre | Moy. 3 scenes ARI (surf. / s.v.) | Moy. 3 scenes mSym (surf. / s.v.) |
|---|---|---|---|---|---|
| `couleur` | 0,362 / 0,362 | 0,369 / 0,369 | 0,936 / 0,936 | 0,556 / 0,556 | 0,410 / 0,410 |
| `ajustement-physique` | 0,141 / 0,141 | 0,189 / 0,189 | 0,886 / 0,886 | 0,405 / 0,405 | 0,085 / 0,085 |
| `reseau-regions` | 0,073 / 0,073 | 0,236 / 0,236 | 0,852 / 0,852 | 0,387 / 0,387 | 0,234 / 0,234 |
| `dino-microrelief` | 0,121 / 0,121 | 0,569 / 0,569 | 0,841 / 0,841 | 0,510 / 0,510 | 0,162 / 0,162 |
| `hybride-unifie` | 0,191 / 0,191 | 0,239 / 0,239 | 0,969 / 0,969 | 0,466 / 0,466 | 0,398 / 0,398 |

Constat factuel mesure sur `verite/d4/pose_*/materiau*.png` : sur la pose `0`, `materiau.png` et `materiau_sous_verre.png` ne presentent **0 pixel de difference** sur `s11`, `s12` et `s14`, car le verre (objectif de la camera, verre du cadran de la montre, lentille du Polaroid) fait face aux poses opposees. Le verre est visible sur la **pose `24`** (`s11 : 1 339 px`, `s12 : 24 595 px` soit `10,90 %` de l'objet, `s14 : 8 780 px` soit `2,78 %`) et la **pose `10`** (`s11 : 762 px`, `s12 : 8 594 px`, `s14 : 3 145 px`). L'evaluation des methodes avec pose cible `24` (aucun rendu Modal supplementaire requis) est donc la suite directe pour mesurer l'impact reel du verre.

---

## 4. Analyse honnete : generalisation vs ecart hors distribution

### 4.1 Comparaison avec les 6 scenes de la nuit (`d8`)

Sur les 6 scenes du jalon E002 (`s01_sphere_coupee`, `s02c_bande`, `s03_croisement`, `s06a_reflets`, `s07_bol`, `moka_pot`, resolution `d8`, source `methode-hybride-unifie/README.md`), `hybride-unifie` obtenait `ARI6 = 0,9503`, `mSym6 = 0,9475`, `F1_b1 = 0,8397` et `6/6` `K` exacts en `V = 8`, ainsi que `ARI6 = 0,6652` en `V = 1`.

Sur les 7 scenes realistes `s09` a `s15` en `d4`, l'ecart de `-0,424` en `ARI` moyen (`0,950` -> `0,526`) ne provient pas d'un effondrement general des methodes, mais d'une **cassure tres nette entre deux groupes de scenes** :

1. **Scenes lisses / satinees / pieges P1 de couleur (`s13_moulin_cafe`, `s14_polaroid`, `s15_tore_croisement`)** :
   - `hybride-unifie` generalise presque parfaitement : **`ARI = 0,985`, `mIoU = 0,897`, `mSym = 0,815`, `F1_b1 = 0,802`** en moyenne sur ces 3 scenes.
   - Sur `s13_moulin_cafe`, il ignore completement la decalcomanie florale doree sur le bois verni (`bois_verni IoU = 0,999`, `laiton IoU = 0,996`, `plastique_brillant IoU = 0,964`), la ou `couleur` tombe a `0,237` et `dino-microrelief` segmente le motif peint comme un materiau separe (`ARI = 0,460`).
   - Sur `s14_polaroid`, il separe proprement les deux plastiques noirs de meme couleur (`plastique_brillant_noir IoU = 0,888`, `plastique_mat_noir IoU = 0,992`, `plastique_satine IoU = 0,969`), alors que `couleur` obtient `IoU = 0,000` sur `plastique_brillant_noir`.
   - Sur `s15_tore_croisement`, `hybride-unifie` atteint `K = 3/3`, `ARI = 0,991`, `mSym = 0,994`, `F1_b1 = 0,890` (`IoU > 0,991` sur les 3 classes), battant nettement le piege de croisement couleur/materiau (`couleur ARI = 0,424`).

2. **Scenes hors distribution a micro-relief ou a forte usure spatiale (`s09_relief`, `s10_sneaker`, `s11_camera_cinema`, `s12_montre`)** :
   - **Absence de micro-pentes / routage dans `hybride-unifie`** : sur `s09_relief` (`ARI = 0,088`) et `s10_sneaker` (`ARI = 0,211`), sa branche unifiee desactive `calculer_micro_pentes`. Elle ne distingue pas `relief_isotrope_apparie` (`IoU = 0,000` sur `s09`) ni la semelle caoutchouc blanche du cuir blanc (`caoutchouc_semelle IoU = 0,000` sur `s10`).
   - **Interet des micro-pentes F1-4 dans `reseau-regions` (0 VFM)** : en gardant `calculer_micro_pentes = True` dans le meme reseau `RegionPhysGNN`, `reseau-regions` passe de `0,088` a **`0,502`** sur `s09_relief` (`relief_isotrope_apparie IoU = 0,961`) et de `0,211` a **`0,597`** sur `s10_sneaker` (`cuir_lisse IoU = 0,810`, `caoutchouc_semelle IoU = 0,810`), tout en restant tres haut sur `s13` (`0,930`), `s14` (`0,852`) et `s15` (`0,981`). C'est le meilleur compromis generaliste en `ARI` (`0,596`) sans aucun modele de fondation visuel.
   - **Force et fragilite de `dino-microrelief`** : DINOv2+DoRA sur micro-pentes F1-4 excelle sur les textures tissees/fines (`s12_montre` : seul a separer `fibre_carbone` `0,564` et `caoutchouc_noir` `0,870`, `ARI = 0,569` contre `0,236`–`0,239` pour les autres methodes actives, et `s10_sneaker` : seule methode a detecter les 6 classes dont `fil_polyester = 0,587`, `textile_doublure = 0,604`, `plastique_noir = 0,230`, meilleur `mIoU = 0,435`). En contrepartie, ses seuils calibres hors banc sur-segmentent les pieces courbes, l'usure et les motifs peints (`K = 20/4` sur `s12`, `K = 16/4` sur `s11`, `K = 15/6` sur `s10`, `K = 12/3` sur `s13`), ce qui plombe `mSym` (`0,253`) et `F1_b1` (`0,315`).
   - **Limite majeure sur l'usure spatiale et les cavites (`s11_camera_cinema`, `s12_montre`)** : les materiaux de `s11` et `s12` combinent une rugosite variable par piece (`usure = 0,65` a `0,80`), des geometries tres concaves (inter-reflexions, ombres portees) et des classes minoritaires minuscules (`bois_poignee 0,08 %`, `metal_noir 0,06 %` sur `s11`). Les solveurs analytiques (`ajustement-physique` : `K = 62/4` sur `s11`, `K = 57/4` sur `s12`) et les RAG non regularises fragmentent chaque zone d'usure en un materiau distinct. Sur `s11`, aucune methode photometrique ne depasse le temoin `couleur` (`0,362`).
   - **Limite residuelle sur `s09_relief`** : en `V = 8`, aucune methode ne separe le panneau `4: satine_imprime` (`25,5 %`) du `1: caoutchouc_mat_lisse` (`50,1 %`), sauf `ajustement-physique` en `V = 1` (`IoU = 0,342`, `ARI = 0,508`), et le ruban rasant `2: toile_deplacee` (`0,46 %`, 12 px de large) reste sous la resolution des super-regions `2,0 mm`.

### 4.2 Pistes d'amelioration priorisees (sans toucher au protocole gele)

1. **Activer `calculer_micro_pentes = True` dans le GNN de `hybride-unifie`** (ou coupler la fusion M1 + corridor de `hybride-unifie` avec le GNN micro-pentes de `reseau-regions`) : cela combinerait la precision `mSym / F1_b1` de `hybride-unifie` sur `s13`–`s15` avec le gain massif de `reseau-regions` sur `s09` et `s10`.
2. **Ajouter un detecteur d'anisotropie / tissage F1-4 pour router vers `dino-microrelief` de maniere ciblee** (ex. `s12_montre` fibre de carbone et `s10_sneaker` nylon/lacets) tout en renforcant la penalite de sur-segmentation (`K`) pour proteger `mSym`.
3. **Renforcer l'entrainement du GNN et la calibration de `tau_merge` contre l'usure spatiale (`usure = 0,5..0,8`)** afin de ne plus eclater une meme bakelite ou un meme acier vieilli (`s11`, `s12`).
4. **Evaluer la pose `24` sur `s11`, `s12` et `s14`** (deja rendue et finalisee localement en `d4`) pour mesurer directement la separation verre vs sous verre.

---

## 5. Cout Modal et hygiene finale

- **Infrastructure** : conteneurs Modal L40S (rendus et inference DINOv2) et CPU 4 coeurs (evaluations paralleles).
- **Budget avant mission** : `15,14 $` / `30,00 $`.
- **Budget final (`modal billing summary --json`)** : **`25,25 $`** (`metered_cost = 25,2458 $`, `billed_cost = 0 $`), soit un **cout total de mission de `10,11 $`** pour les 7 rendus Blender 5.2.6 L40S (`8` poses `d4` chacune, dont `s09` `8,05 M` faces et `s10` `18,95 M` faces), les evaluations CPU paralleles (16 conteneurs 4 coeurs, 24 a 64 GiB) et l'inference L40S DINOv2+DoRA. Ce total reste **`2,75 $` sous le plafond dur de `28,00 $`**.
- **Conteneurs actifs (`modal container list`)** : **`0` conteneur actif**.
- **Volumes temporaires (`banc-synthese`, `matseg-eval-cpu`)** : entierement nettoyes (`0` fichier residuel).

---

## 6. Inventaire des artefacts produits

Tous les artefacts lourds (JSON complet, 17 planches PNG `240 dpi`, 84 cartes `.npy`, metadonnees d'audit et scripts portables) sont archives sur le depot de donnees public Hugging Face (`Xelema/materials-segmentation`, branche `main`, commit `bbf2f83e`) :

- Dossier complet (`main`) : https://huggingface.co/datasets/Xelema/materials-segmentation/tree/main/runs/eval-realistes-2026-12-21
- Revision figee (`bbf2f83e`) : https://huggingface.co/datasets/Xelema/materials-segmentation/tree/bbf2f83e0f78bd6f0a2c5d023805c1625ea1f088/runs/eval-realistes-2026-12-21
- Tableau de bord global PNG : https://huggingface.co/datasets/Xelema/materials-segmentation/resolve/bbf2f83e0f78bd6f0a2c5d023805c1625ea1f088/runs/eval-realistes-2026-12-21/figures/DASHBOARD_S09_S15.png
- Resultats JSON bruts : https://huggingface.co/datasets/Xelema/materials-segmentation/resolve/bbf2f83e0f78bd6f0a2c5d023805c1625ea1f088/runs/eval-realistes-2026-12-21/resultats.json

Contenu archive dans `runs/eval-realistes-2026-12-21/` :

- Resultats chiffres : `resultats.json`
- Predictions brutes : `predictions/<scene>_<methode>_v8.npy` et `_v1.npy` (`84` cartes `.npy` = `7` scenes x `6` methodes x `2` regimes)
- Script de visualisation : `generer_planches.py`
- Planches PNG (`240 dpi`) dans `figures/` :
  - `DASHBOARD_S09_S15.png`
  - `<scene>_v8_comparaison.png` et `<scene>_v1_comparaison.png` pour chacune des 7 scenes (`14` planches)
  - `s09_relief_zoom.png` et `s10_sneaker_zoom.png` (`2` planches macro 3x-4x micro-relief)
