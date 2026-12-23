# Methode reseau-regions

Segmentation de materiaux sous eclairages multiples par **encodeur neuronal physique sur graphe de super-regions compactes** (`RegionPhysGNN`, `1,4 mm` en `d8` et `2,0 mm` en `d4`).

Cette methode repond au probleme defini dans [`PROJET.md`](../PROJET.md) (P1 a P8, Q14 a Q16). Elle s'appuie sur trois briques :

1. **Substrat photometrique dense** (`geo` et `geo_albedo`, decoupage speculaire double-bande `< 8 deg` et `< 15 deg`) avec lancer de rayons d'ombres portees borne `t < d_led` + plan plateau (`embreex` localement, repli Moller-Trumbore par paquets sur Vulcan sans `rtree`), calibration globale IRLS Huber des gains LED (P8), echelle physique mesuree dynamiquement sur les spheres de calibration, profils angulaires a deux plis de LED sans diffus (`B = 7` tranches), comptage des pics satures, chromaticite speculaire Q14 et micro-pentes multi-echelles F1-4 aveugles a la couleur (palier `d4`).
2. **Reseau neuronal physique sur graphe d'adjacence (`RegionPhysGNN`)**, strictement aveugle a l'albedo diffus, entraine sur un simulateur GPU a la volee a lois physiques continues larges (`0 Go` d'EXR Blender, aucune lecture de `banc-synthese/` ni `verite/`, 6 geometries generales dont plat/assiette et calotte+bord evase, conducteurs et micro-relief continus sans palettes ni archetypes).
3. **Solveur hierarchique sans mur Multicut** : agglomeration locale RAG-1 ponderee par confiance hors bande aveugle et sensible a la derive continue (`s06b`), absorption bornee des micro-eclats d'arete (`s04`), fusion non locale RAG-2 agglomerative exacte O(1) et idempotente avec garde macro bien observe (`s07_bol`) et test binomial exact a 2 proportions sur la saturation brute en `bin 0` (sous garde d'absence de lobe non sature fort `>= 8 sigma`), diffusion harmonique certifiee en bande aveugle (albedo bloque en `geo`), raffinement pixel 100 % aveugle a l'albedo dans le corridor lisse de 3 mm par log-vraisemblance Huber heteroscedastique exacte a ancrage MAP (`lambda_potts < lambda_init`), et couverture Q16 a 100 %. Seuils calibres exclusivement hors banc (`rock` ou `rock_mr` + 2 spheres de calibration).

## Etat

- **2026-12-21 (E004e, Phase 4d, record de la methode)** : `RegionPhysGNN` V4.5 (`phase4b_l40s_v45/best.pt`, pas 7 000, 8 couches GAT, 4,73 M params, simulateur a lois continues larges, caches `1,4 mm` d8 avec `pix_phot` aveugle a l'albedo, calibration appariee `rock_mr`, `verite_open_count = 0`, couverture Q16 `= 1,000`, `couverture_gt = 1,000`, `n_gt_hors_masque = 0`, `7/7` tests passes) :
  - **Pur neuronal sans VarPro (`1,4 mm v8_geo_albedo_vp00`)** : **`ARI6 = 0,930` (plancher `0,847`), `mIoU6 = 0,934`, `mSym6 = 0,934`, `F1_b1 = 0,804`**, **`K_pred == K_gt` exact sur 6/6 scenes multi-materiaux** :
    - `s01_sphere_coupee` : `K = 2/2`, `ARI = 0,981`, `mSym = 0,990`, `F1_b1 = 0,983`, `F1_b2 = 1,000`
    - `s02c_bande` : `K = 2/2`, `ARI = 0,872`, `mSym = 0,890`, `F1_b1 = 0,959`, `IoU_bande = 0,786`
    - `s03_croisement` : `K = 3/3`, `ARI = 0,985`, `mSym = 0,928`, recolore `0,970` (`|dARI| = 0,0146`, `K = 3/3`, et `|dARI| = 0,0002` en pur `geo`)
    - `s06a_reflets` : `K = 5/5`, `ARI = 0,847`, `mSym = 0,856`, `F1_b1 = 0,852` (`GT1 = 0,969`, `GT2 = 0,809`, `GT3 = 0,715`, `acier = 0,874`, `or = 0,911`, et `ARI = 0,929` / `mSym = 0,911` en pur `geo`)
    - `s07_bol` : `K = 2/2`, `ARI = 0,976`, `mSym = 0,988`, `F1_b1 = 0,935` (`IoU = {1: 0,987, 2: 0,989}`)
    - `moka_pot` : `K = 3/3`, `ARI = 0,921`, `mSym = 0,950` (`alu = 0,985`, `plastique = 0,893`, `laiton = 0,972`)
  - **Homogenes (`44/44` parfaits a `1,4 mm`)** : `rock`, `rock_mr` (`min_k1 = 0,050`, `tau = 0,248` identique a `rock`), `s04_facettes`, `s06b_rugosite_variable` et les 2 spheres de calibration (`sep = 0,843..0,846`) tous a `K = 1/1` sur les 8 variantes (`V = 8` et `V = 1`).
  - **Palier `V = 1` et `sneakers` d4** : en `V = 1`, `s07_bol = 0,899 (K = 2/2, mSym = 0,949)` en `1,4 mm vp35` et `ARI6 = 0,318` en `2,0 mm` (`eval_phase4c_v45_2mm`, meilleur SNR par region en vue unique). Sur `sneakers` d4 sous calibration appariee `rock_mr K = 1/1` : `ARI = 0,139` (`F1_b1 = 0,213`) sans modele vision pre-entraine (`0` DINOv2).
- **2026-12-21 (E004c, Phase 4, valide PASS #79)** : `RegionPhysGNN` V4.5 avant raffinement corridor pixel et garde binomiale `bin 0` : pur neuronal `v8_geo_albedo_vp00` `ARI6 = 0,859`, `mIoU6 = 0,875`, `mSym6 = 0,824`, `moka_pot = 0,926`, `44/44` homogenes `K = 1/1`.
- **2026-12-21 (E003 et E003b, Phase 3, valide PASS #51)** : `RegionPhysGNN` V3/V3.5 (`2,0 mm`) : pur neuronal 100 % sans albedo ni VarPro `v8_geo_vp00` `ARI6 = 0,784`, `mIoU6 = 0,861`, `mSym6 = 0,742`, `s01 V = 1 = 0,961`, `V = 1 ARI6 = 0,359`.
- **2026-12-21 (E002, Phase 2, valide PASS #26)** : `RegionPhysGNN` V2 6 couches hybride `v8_geo_albedo_vp35` : `ARI6 = 0,806`, `mIoU6 = 0,840`, `mSym6 = 0,730`, `100 % K = 1/1` sur tous les homogenes.
- **2026-12-21 (E001, Phase 1, valide PASS #17)** : V1 4 couches (`ARI6 = 0,331`, `K = 1/1` sur `rock`/`s04`/`s06b`/spheres). Voir `TRACKER.md`.

## Installation et commandes

### Expérience E005 sur la rugosité

Le module `reseau_regions.contraste` mesure la séparation de deux finitions de même couleur
sur des graphes simulés. Il utilise le réseau V4.5 gelé et le solveur jusqu'aux étiquettes
des régions. Le découpage initial et le raffinement des pixels restent hors de cette mesure.
Le protocole et les résultats figurent dans [la fiche E005](TRACKER.md#e005---rupture-ou-variation-continue-de-rugosité-à-couleur-constante).

Depuis le dossier de la méthode, définir `MATERIALS_SEG_DATA` vers un cache hors dépôt.
L'option `--telecharger` récupère les [poids publics](https://huggingface.co/datasets/Xelema/materials-segmentation/tree/c7cb5f0845e676456cc5a8903990129c07e4890b/poids/hybride-unifie/phase4b_l40s_v45)
s'ils manquent. Chaque lancement vérifie leur empreinte SHA-256. Après le premier téléchargement,
la commande fonctionne hors ligne sans cette option.

```powershell
uv sync --frozen
uv run --no-sync python -m reseau_regions.contraste --telecharger
```

Le fichier local `runs/E005/contraste.json` contient les résultats par graine et les moyennes.
À huit vues, le premier écart testé qui sépare la marche tout en préservant les témoins
dans au moins 80 % des essais vaut 0,10 ou 0,40 selon la finition de départ. À une vue,
aucun écart testé ne passe ce critère avec le solveur de référence. Ces résultats portent
sur une grille simulée.

La variante E006 se lance avec `--file-complete` et écrit dans `runs/E006/contraste.json`.
Elle conserve les voisins admissibles après une fusion locale. À une vue, elle réduit les
fausses découpes mais fait légèrement baisser l'ARI moyen sur les ruptures. Le solveur
par défaut reste celui d'E004e. Pour comparer E005 et E006 après les deux campagnes,
lancer `uv run --no-sync python outils/comparer_files.py`.

L'option `--oblique` lance E007 avec le solveur de référence sur 24 nouvelles graines.
Elle compare une frontière verticale à une frontière oblique à huit vues et écrit dans
`runs/E007/contraste.json`. Les options `--oblique` et `--file-complete` correspondent à
deux protocoles distincts et ne se combinent pas. Le couple de rugosités 0,20 et 0,30
passe sous le critère en oblique (19/24). Le couple 0,50 et 0,90 reste à 24/24.
La vérification sur images reste à faire.

### Expérience E008 sur les comptages par vue

Avec le même environnement et le même cache que pour E005, lancer
`uv run --no-sync python -m reseau_regions.poids_vues`. L'option `--telecharger` est
disponible si les poids manquent. Le [protocole E008](TRACKER.md#e008---nombre-de-mesures-et-diversité-des-vues)
compare une vue, huit vues distinctes et huit répétitions à pose fixe sur les mêmes
graphes. Les résultats par graine et par tranche angulaire vont dans
`runs/E008/poids_vues.json`. Ramener les comptages de huit vues au total d'une seule
laisse le couple 0,50 et 0,70 à deux succès sur 24. Le solveur par défaut reste inchangé.

L'option `--angles` lance E009. Elle masque certaines tranches angulaires uniquement
pour la première inférence du réseau. Les mesures physiques d'origine alimentent les
étapes suivantes. Le rapport est dans `runs/E009/poids_vues.json`. Sur les graines de
diagnostic d'E008, conserver les angles inférieurs à 29° donne 22 succès sur 24.

Pour la [confirmation E010](TRACKER.md#e010---confirmation-indépendante-du-masque-à-29-degrés)
sur deux séries de graines distinctes, lancer
`uv run --no-sync python -m reseau_regions.confirmation`. Le fichier local
`runs/E010/confirmation.json` contient les résultats par graine et les douze
comparaisons avec le solveur complet.

Pour le couple 0,50 et 0,70, la variante passe de 6 à 90 succès sur 96 comparaisons
à huit vues (48 nouvelles graines, deux orientations). Les deux couples témoins
respectent aussi les critères. Ce gain concerne des régions simulées sans mélange
de matériaux. La validation sur images reste ouverte.

### Masque à 29° dans la commande d'évaluation

L'option expérimentale `evaluer --masque-29` conserve les tranches dont la borne
supérieure est au plus 29° lors de l'inférence locale. Elle concerne toutes les vues
demandées, en calibration et en prédiction. Le calcul du diffus, les données fournies
au regroupement non local et les caches photométriques restent complets. Sans cette
option, la commande garde toutes les tranches. La validation E010 porte sur huit vues.

Après l'extraction des caches décrite ci-dessous et le téléchargement des poids d'E005,
utiliser deux dossiers de sortie distincts pour conserver les deux rapports.

```powershell
$poids = Join-Path $env:MATERIALS_SEG_DATA 'poids/hybride-unifie/phase4b_l40s_v45/best.pt'
uv run python -m reseau_regions evaluer --ckpt $poids --cache-dir runs/caches_d8_v4d --out-dir runs/eval_complet --vues 8 --modes geo --poids-varpro 0 --device cpu
uv run python -m reseau_regions evaluer --ckpt $poids --cache-dir runs/caches_d8_v4d --out-dir runs/eval_masque29 --vues 8 --modes geo --poids-varpro 0 --device cpu --masque-29
```

Le champ `masque_local_deg` de `rapport_eval.json` vaut `null` ou `29`. Chaque
commande recalcule ses seuils hors banc. En Python, utiliser
`ConfigSolveur(masque_29=True)` et, en cas de précalcul, le même réglage dans
`inferer_reseau`. La commande a été testée sur des caches simulés. Les scores sur les
images du banc et de MARTINE restent à mesurer avant tout changement par défaut.

### Chaîne complète

Toutes les commandes se lancent depuis `methode-reseau-regions/` avec `MATERIALS_SEG_DATA` defini.

```powershell
$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
uv sync
uv run pytest -v

# 1. Extraction des caches compacts (1,4 mm d8 + pix_phot + rock_mr + 2,0 mm d4 spheres/sneakers, verite_open_count == 0)
uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8_v4d --vues 8 1 --modes geo geo_albedo --taille-mm-d8 1.4 --sneakers

# 2. Entrainement V4.5 sur Modal L40S (profil xelemasmurf obligatoire)
$env:MODAL_PROFILE = "xelemasmurf"
$env:PYTHONIOENCODING = "utf-8"
modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase4b_l40s_v45 --steps 8500 --graphs-per-step 4 --lr 0.0003 --seed 205 --max-minutes 50 --eval-every 500 --no-resume

# 3. Calibration hors banc (rock + rock_mr + spheres), prediction gelee et notation exacte (donnees.evaluation)
uv run python -m reseau_regions evaluer --ckpt runs/phase4b_l40s_v45/best.pt --cache-dir runs/caches_d8_v4d --out-dir runs/eval_phase4e_v45 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
```

Scripts Vulcan prets (fins de ligne LF garanties par `cluster/.gitattributes`) : `sbatch cluster/train_vulcan.sbatch` et `CKPT=... sbatch cluster/eval_vulcan.sbatch`.
