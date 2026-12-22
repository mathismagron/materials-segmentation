# Methode `hybride-unifie` (Champion Grand Unifie V=8, V=1 et micro-relief d4)

Methode autonome et complete qui unifie en un seul paquet (`methode-hybride-unifie/`) et une seule
commande (`hybride_unifie.cli champion`) les trois briques complementaires validees du projet :

1. **Photometrie non parametrique et diffusion harmonique de Dirichlet certifiee (socle propre)** :
   - Tranches angulaires `theta_h` appariees, chromaticite speculaire Q14 strictement non saturee
     et symetrique RVB avec garde de coherence multi-LED, consolidation rigide 1D (`+-1,9 deg`),
     test de continuite de frontiere `b_star` et diffusion harmonique de Dirichlet (`gamma == 0`
     strict en bande aveugle).
   - Assure a elle seule le jalon vue unique `V = 1` et fournit la detection physique Q14/speculaire
     pour la fusion `V = 8`.
2. **Graphe de regions `RegionPhysGNN` 1,4 mm (`hybride_unifie.gnn`)** :
   - Code vendore en autonomie depuis `methode/reseau-regions` (commit `ac55f86`, simulateur V4.5
     aligne sur `323d036` et `7994485`), branche sur la garde anti-fuite unique `GARDE_VERITE`.
   - Fusionne avec la branche physique (`fusionner_gnn_et_physique`) puis affine par un corridor
     multi-vues 100 % sans albedo P1 respectant les plis geometriques (`cos_g >= 0,82`) et la loi de
     raccourcissement exacte (`ds <= 3,5 * pas_mm / max(nv0, 0,12)`), strictement inactif si `K <= 1`.
3. **Branche micro-relief `SpecFreeDINOv2DoRA` blanchie hors-echantillon (`hybride_unifie.microrelief`)** :
   - Code vendore en autonomie depuis `methode/dino-microrelief` (commit `33f4d16`), branche sur la
     meme garde unique `GARDE_VERITE`.
   - Blanchisseur nul estime exclusivement sur 3 temoins synthetiques P1 externes (`rock_d8_v16`
     exclu du blanchiment mais inclus dans le calcul du seuil), attachement creux `csr_matrix` et verification
     d'existence des 4 anneaux dans le stencil 4-points (`_post_merge_continuous_micro_4pt`) pour
     proteger les bandes fines de moins de 4 sauts contre le flou de couture DINOv2.

Garanties transverses :

- Une seule instance `GARDE_VERITE` active sur les trois sous-paquets (`verite_open_count == 0`,
  blocage permanent de `plate`, `straw_hat` et lot S30 `30001..30999`).
- Strictement P8 (angles issus des rayons 3D, zero indice de LED code en dur).
- Couverture Q16 de `1,000` (`n_gt_hors_masque == 0`) sur 100 % des scenes.
- Calibration strictement hors banc (`{rock, sphere_lambertian, sphere_specular}` + 3 temoins
  synthetiques P1 externes).
- Cout Modal de la methode `hybride-unifie` : `$0,00` (100 % CPU local pour l'inference et
  scripts Vulcan hors ligne prets pour le cluster).

## État après E012, 21 décembre 2026

**Un groupe que la physique ajoute contre l'avis du réseau doit maintenant le prouver** sur son intérieur, loin des
frontières. Le seuil se calibre sur rock et les deux sphères. Règle active par défaut, `--fusion-e004` la retire.

Le banc `hybride_unifie.banc_poses` évalue la chaîne sur plusieurs poses cibles. **Le score de 0,950 d'E004 ne vaut
que pour la pose 0.** Sur 43 cas à plusieurs matériaux et sept poses, à huit vues par étage.

| | E004 | Après E012 |
|---|---:|---:|
| ARI moyen | 0,831 | **0,838** |
| mSym moyen | 0,844 | **0,887** |
| Nombre de matériaux exact | 36 sur 43 | **40 sur 43** |

Quatre cas progressent, tous sur `s07_bol`, et aucun ne régresse. Le contrôle de recoloration échoue toujours.
Le gain reste à confirmer sur d'autres scènes. Essais rejetés et réserves dans les fiches E010 à E012 du `TRACKER.md`.

Sur trois scènes réalistes en d4, pose 0 et huit vues, l'ARI vaut 0,000 sur `s09`, 0,162 sur `s10` et 0,991 sur `s15`.
Les micro-pentes du réseau, option `--micro-pentes` du banc, le portent à 0,505, 0,559 et 0,674. Elles dégradent
aussi fortement les scènes en d8 et restent donc désactivées (E013 et E014).

Pour rejouer le banc, après les commandes de la fin de ce document qui préparent `runs/E004` et les poids. Les caches
se créent au premier passage. `predire` se lance en parallèle par scène, et seul `noter` lit la vérité.
Le chemin `--poids` peut aussi pointer vers le fichier publié.

```powershell
python -m hybride_unifie.banc_poses calibrer --sortie runs/banc_poses/essai
python -m hybride_unifie.banc_poses predire --sortie runs/banc_poses/essai --scenes s03_croisement s07_bol --poses-cibles 0 10 20 30 40 50 60
python -m hybride_unifie.banc_poses noter --sortie runs/banc_poses/essai
```

## Décision unique par objet, E015 et E017, 22 décembre 2026

`hybride_unifie.decision_3d` réunit les cartes de plusieurs poses sur la surface et rend un seul partage pour l'objet, avec
les mêmes étiquettes dans toutes les vues. **Elle n'est pas adoptée par défaut.** Elle aide sur les scènes simples du
banc, mais le gain n'est pas confirmé sur quatre scènes réalistes neuves.

| Situation | Pose par pose | Décision 3D |
|---|---:|---:|
| Environ 50 images par objet, 42 cas, ARI | 0,836 | **0,912** |
| Même mesure, K exacts et témoins entiers | 39 sur 42, 20 sur 22 | **42 sur 42, 22 sur 22** |
| Huit images en tout, 49 cas, ARI | 0,633 | 0,673, mais `s02c` et `moka_pot` régressent |
| Scènes neuves `s11` à `s14`, vues habituelles, 28 cas, ARI | 0,562 | 0,578, et mSym de 0,370 à 0,324 |
| Scènes neuves `s11` à `s14`, huit images en tout, 32 cas, ARI | 0,605 | 0,599 |
| Recoloration de `s03` à la pose 0, pire écart d'ARI sur trois contrôles | 0,235 | **0,044** |

Elle corrige les erreurs qui changent d'une pose à l'autre. Sur les scènes réalistes, les erreurs sont communes à toutes les
poses, un même matériau coupé en deux (`s11`, `s14`) ou deux matériaux que seul le relief sépare (`s12`), et le vote les
garde. À utiliser pour obtenir des étiquettes cohérentes entre vues, pas pour gagner en qualité sur un objet réaliste.

```powershell
python -m hybride_unifie.banc_poses predire --sortie runs/banc_poses/essai --scenes s03_croisement --poses-cibles 0 10 20 30 40 50 60
python -m hybride_unifie.decision_3d --entree runs/banc_poses/essai --sortie runs/banc_poses/essai_objet
python -m hybride_unifie.banc_poses noter --sortie runs/banc_poses/essai_objet
```

## Même matériau coupé en deux, E018, 22 décembre 2026

Sur `s11` et `s14`, la coupure persiste dans une scène idéale, sans reflets entre pièces, sans usure et avec les vraies normales. Elle
vient de la chaîne. Un groupe est résumé par un profil moyen, que quelques régions d'une autre matière faussent aux angles où le
reste du groupe n'est pas vu. Le réseau n'a été entraîné que sur des groupes purs. Trois correctifs sans réentraînement
ont été rejetés, car ils dégradent d'autres scènes. La chaîne livrée ne change pas.

Réentraîner la tête qui compare les groupes (E019), comparer par médiane entre morceaux et ôter les intrus (E020) ont été rejetés
aussi. Quand un angle proche du reflet n'est vu que par quelques régions, rien ne dit si elles sont des intruses ou la seule
preuve. Avec huit vues, 23 à 53 % de la surface visible de `s11` est vue près du reflet. D'autres poses en verraient plus.

| Essai, ARI du réseau seul | `s11` à `s14`, 27 cas | Banc, 42 cas | Commit |
|---|---:|---:|---|
| Chaîne actuelle | 0,548 | 0,733 | |
| Rattraper les groupes voisins, seuil de 10 % (E018) | 0,631 | 0,726, mais échec sur d'autres images | `e376f06` |
| Tête réentraînée (E019) | 0,544 | 0,669 | `09a5e5c` |
| Médiane entre morceaux (E020) | 0,626 | 0,576 | `2fa36ed` |
| Intrus ôtés du profil (E020) | 0,556 | 0,733 | `184c734` |

## Validation du 21 décembre 2026 avec les poids publiés

E004 reproduit sur les six scènes originales l'ARI moyen de **0,9503** à huit vues
(`geo_albedo`, six nombres de groupes corrects) et **0,6652** à une vue (trois sur six).
Sur `sneakers` d4, l'ARI vaut **0,6334** et le modèle produit 18 groupes pour 15 classes annotées.
Les 48 cartes couvrent tout leur masque. Aucune ouverture de vérité pendant les prédictions.

**Le contrôle P1 corrigé échoue.** Sur `s03` à huit vues, l'ARI original est 0,9845.
La règle exploratoire E009 rapproche les grandes zones en désaccord de la partition physique
quand deux groupes se correspondent par majorité réciproque. Elle reste hors de `champion`.

| Écart absolu d'ARI à l'original | Permutation | Gains | Transformation forte |
|---|---:|---:|---:|
| E004 à huit vues | 0,2317 | 0,2347 | 0,2145 |
| E009 à huit vues | 0,0154 | 0,0178 | 0,2145 |
| E004 à une vue | 0,0587 | 0,0593 | 0,7050 |

Le seuil est 0,02. E009 a été conçue après examen de cette scène. La prochaine vérification doit
porter sur d'autres scènes et sur des rendus dont seule la composante diffuse change.
Le contrôle sur piles EXR estime le diffus par la médiane des LED et peut aussi altérer les reflets.

## Audit du 2026-12-21 et contrôle E003

Dans E002 à huit vues, la permutation conservait la carte GNN originale.
Le test de gains mélangeait deux transformations
et le test fort estimait le diffus séparément à trois endroits. Les chiffres ci-dessous décrivent
les essais historiques. L'audit ne remet pas en cause les scores sur images originales.

La commande `champion` applique maintenant le protocole `exr_v1` sur les piles d'images de
`s03_croisement` après soustraction du noir. Elle recalcule les mesures, le réseau et la fusion.
Le rapport ajoute `ari_avec_original`, accord des cartes sur le masque entier. Les contrôles
demandent les EXR locaux même si les anciens caches sont présents. Les commandes `extraire` et
`tout` de la physique seule gardent leur permutation historique. Voir E003 dans `TRACKER.md`.

## Résultats historiques du 2026-12-21, E002

E002 rapportait six objectifs atteints avant la révision du contrôle P1
(`runs/e002_champion/rapport_champion.json`, `522,15 s` CPU, `verite_open_count == 0`,
`13/13` tests unitaires PASS, `$0,00` Modal) :

- **Multi-vues `V = 8` d8 (`geo_albedo`)** :
  - `ARI6 = 0,9503` (`>= 0,88`), plancher `0,8891` (`>= 0,75`), `mIoU6 = 0,9475`, `mSym6 = 0,9475`
    (`>= 0,85`), `F1_b1 = 0,8397`, `6/6` nombres de materiaux `K` exacts.
  - `s01_sphere_coupee` : `K = 2/2`, `ARI = 0,9896`, `mSym = 0,9946`, `F1_b1 = 0,9942`.
  - `s02c_bande` : `K = 2/2`, `ARI = 0,8891`, `mSym = 0,9034`, `bande = 0,812` (`>= 0,80`), `F1_b1 = 0,9635`.
  - `s03_croisement` : `K = 3/3`, `ARI = 0,9845` (`>= 0,94`), `mSym = 0,9266`, `F1_b1 = 0,8661`.
  - `s06a_reflets` : `K = 5/5`, `ARI = 0,8951` (`>= 0,88`), `mSym = 0,8966`, `acier = 0,884` (`>= 0,85`), `or = 0,920` (`>= 0,92`).
  - `s07_bol` : `K = 2/2`, `ARI = 1,0000`, `mIoU = 1,0000`, `mSym = 1,0000`, `F1_b1 = 1,0000`.
  - `moka_pot` : `K = 3/3`, `ARI = 0,9436`, `mSym = 0,9636`, `alu = 0,989` (`>= 0,88`), `plastique = 0,922` (`>= 0,88`), `laiton = 0,979` (`>= 0,90`).
- **Contrôles P1 historiques sur `s03_croisement`, limites détaillées dans E003** :
  - `V = 8` (`geo_albedo`) : permutation cyclique `(1, 2, 0)` -> `K = 3/3`, `ARI = 0,9837` (`|Delta ARI| = 0,0008`),
    gains asymetriques `g42` -> `K = 3/3`, `ARI = 0,9668` (`|Delta ARI| = 0,0177`),
    recoloration non isometrique dite `2,78x` (inversion de luminance diffuse + gains asymetriques
    `[1,75, 0,48, 1,32]` + permutation `(2, 0, 1)`) -> `K = 3/3`, `ARI = 0,9648` (`|Delta ARI| = 0,0197 <= 0,02`).
  - `V = 1` : `|Delta ARI| = 0,0000` en permutation cyclique ET en non isometrique `2,78x`.
- **Vue unique `V = 1` d8** :
  - `ARI6 = 0,6652` (`>= 0,65`), `mIoU6 = 0,6835`, `mSym6 = 0,6835`, `moka_pot K = 3/3 ARI = 0,9668`
    (`>= 0,82`), `s01 K = 2/2 ARI = 0,9341` (`>= 0,85`), `s07_bol K = 2/2 ARI = 0,9188`.
- **Objets homogenes et temoins P1 (`K = 1/1` partout)** :
  - `6/6` en `V = 8` (`rock`, `rock_mr`, `sphere_lambertian`, `sphere_specular`, `s04_facettes`,
    `s06b_rugosite_variable`), `5/5` en `V = 1`, `rock_d8_v16` 100 % hors-echantillon (`K = 1/1`) et
    `3/3` temoins synthetiques P1 externes en validation LONO (`K = 1/1`).
- **Micro-relief `sneakers` d4 (`geo_albedo`, 16 classes, etiquette `255` exclue, `501665` px)** :
  - `K = 18/15`, `ARI = 0,6334` (`>= 0,55`), `mIoU = 0,5085` (`>= 0,50`), `mSym = 0,4238` (`>= 0,40`),
    `F1_b1 = 0,4406`, `couverture_gt = 1,0000`, `5261` pixels `255` exclus.

## Limites connues et honnetes

- Le decoupage purement geometrique `geo` (sans `geo_albedo`) reste en retrait sur `moka_pot`
  (`K = 4/3`, `ARI = 0,0558`, `mIoU = 0,6421`) et `sneakers` d4 (`mIoU = 0,4038`) car l'alignement
  de frontiere des super-regions beneficie des discontinuites d'albedo diffus.
- En vue unique `V = 1`, la bande fine de `s02c_bande` tombe integralement dans la bande aveugle
  speculaire (`ARI = 0,0000`, `K = 1/2`), et sur `moka_pot` en `V = 8` la finesse du joint
  `F1_b1 = 0,3607` reste contrainte par la discretisation du maillage.
- L'execution sur Vulcan necessite de pre-telecharger une fois les poids DINOv2 et les artefacts
  de poids (`runs/gnn_v45/best.pt`, `runs/micro_v16/`) depuis un noeud de connexion avant de
  soumettre le travail SLURM hors ligne.

## Commandes

Depuis `methode-hybride-unifie/` (avec `MATERIALS_SEG_DATA` defini, par exemple `D:\materials-seg-data`) :

```powershell
uv sync --frozen --extra gpu
uv run --no-sync python outils/recuperer_poids.py
uv run --no-sync python outils/preparer_spheres.py
$env:TEST_EXR_P1 = "1"
uv run --no-sync pytest -q
foreach ($v in 1,8) { uv run --no-sync python -m hybride_unifie.cli extraire --cache-dir runs/E004/m1 --n-vues $v }
uv run --no-sync python -m hybride_unifie.cli extraire-gnn --cache-dir runs/E004/gnn --vues 8 --modes geo_albedo geo
uv run --no-sync python -m hybride_unifie.cli champion --cache-m1 runs/E004/m1 --cache-gnn runs/E004/gnn --gnn-ckpt runs/E004/poids/hybride-unifie/phase4b_l40s_v45/best.pt --micro-dir runs/micro_v16 --cache-phot-local runs/E004/micro_v16/phot_cache --sortie runs/E004/champion --device cpu
```

Les scripts récupèrent les [poids et descripteurs publiés](https://huggingface.co/datasets/Xelema/materials-segmentation/tree/c7cb5f0845e676456cc5a8903990129c07e4890b/poids/hybride-unifie)
et les deux sphères MARTINE si elles manquent. Ils vérifient les SHA-256 des téléchargements.
Prévoir les scènes de développement et les annotations locales. L'option `gpu` installe aussi les
outils de téléchargement. L'inférence CPU consomme les descripteurs DoRA précalculés.
Réserver `--cache-phot-local` aux fichiers générés sur une machine de confiance. La commande
refuse un index sans `rock_mr` ou un microrelief incomplet. `--sans-micro` limite explicitement la portée.

Outils de diagnostic (`outils/diagnostics/`, mode d'emploi en tête de chaque fichier, commandes dans les fiches E018 et E020) :

| Script | Rôle | Lit la vérité |
|---|---|---|
| `rendu_direct.py` | Refait les images d'une scène réaliste sans lumière indirecte, ou les compare au rendu | oui |
| `vraies_normales.py` | Lance la chaîne avec les vraies normales | oui, par le fichier fourni |
| `reseau_seul.py` | Note le réseau seul depuis les régions en cache et compare deux essais | pour noter seulement |
| `couverture_reflets.py` | Mesure la surface vue près du reflet selon les vues choisies | non |

Sur le cluster Vulcan (Alliance, depuis `methode-hybride-unifie/`) :

```bash
# 1. Une seule fois sur le noeud de connexion (acces reseau autorise)
bash cluster/download_weights_login.sh

# 2. Soumission sur noeud de calcul strictement hors ligne (HF_HUB_OFFLINE=1)
sbatch cluster/hybride_unifie_vulcan.sbatch runs/vulcan_e002
```
