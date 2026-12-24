# Banc de synthèse : cahier des charges

Écrit le 2026-12-13, mis à jour le 2026-12-19 (scènes réalistes en d4, section « Scènes réalistes en d4 »). Le code
est dans `banc-synthese/`. Le savoir-faire Blender général
(réglages de Cycles, light groups, pièges) est dans `docs/generation-blender.md`, les conventions de MARTINE dans
`docs/martine.md`, et le partage des archives sur Hugging Face dans `docs/donnees-partagees.md`.

## À quoi sert le banc

- **Tester les méthodes** sur des scènes rendues par Blender au dispositif de MARTINE, avec une vérité terrain exacte
  par matériau, en complément des quelques objets de MARTINE annotés à la main (`docs/annotation.md`). Les scènes
  contrôlées permettent d'isoler chaque piège au pixel près, alors qu'une simulation par point, de la même famille que
  le modèle qu'on ajuste, est trop indulgente.
- **Ne pas entraîner.** Une dizaine de scènes, un seul dispositif et des pièges choisis à la main ne font pas un jeu
  d'entraînement. Une part apprise s'entraînerait sur des dispositifs tirés au hasard (P8). Le même générateur pourra
  produire un tel corpus plus tard, par une décision à part, et les scènes du banc resteront alors hors de
  l'entraînement.
- Une méthode qui règle des seuils sur le banc les règle sur certaines scènes et se chiffre sur les autres.
- Le banc ne dépend d'aucune méthode. Le lecteur de la méthode « ajustement physique » ne sert qu'à contrôler que le
  format est bien celui de MARTINE.

## Décisions du 2026-12-13

| Décision | Raison |
|---|---|
| Le code du banc vit sur `main`, dans `banc-synthese/` | Il sert toutes les méthodes (choix de l'utilisateur) |
| Matériaux paramétriques (Principled BSDF à paramètres constants par zone), pas de textures ambientCG pour l'instant | Vérité exacte : une carte de rugosité ou de relief téléchargée rend flou ce qu'est un matériau, et une carte de couleur contient de l'ombrage déjà calculé. Les textures pourront servir plus tard pour le relief fin |
| Formes générées par le script, sauf l'analogue de `rock`, qui reprend le vrai maillage de `rock` décimé | La forme importe peu (`PROJET.md`). Le vrai `rock` donne une géométrie réelle et permet de comparer le rendu aux vraies images |
| Les 84 poses et la caméra de `rock` en d8, pour toutes les scènes, et le repère de son maillage comme repère du monde | Caméras réelles, et l'analogue de `rock` tombe exactement sur les vraies images |
| Un plateau sous l'objet, comme dans MARTINE | Il occulte les LED basses aux poses basses, comme le vrai, et renvoie un peu de lumière |
| Bruit de capteur ajouté sur le modèle de MARTINE, et décalage de l'image noire | Entrées au plus près du réel |
| La matière minoritaire (piège 2) en trois scènes : tache de 3 %, tache de 10 %, bande étroite | Choix de l'utilisateur : un piège par scène |
| Stockage sur `D:` tant que la place suffit, puis Google Drive, une archive par scène | 37 Go libres après suppression de 3DCoMPaT++, DTC, ABO et des zips ambientCG (2026-12-13). **Remplacée le 2026-12-14** : publication sur le dépôt Hugging Face et téléchargement à la demande par `donnees/` (`PROJET.md`, `docs/donnees-partagees.md`) |
| Rendus sur un seul GPU L40S loué chez Modal, avec le Blender 4.2.8 officiel pour Linux | Choix de l'utilisateur. Le processeur du PC reste possible, environ 20 fois plus lent |

## Dispositif simulé

- **Repère du monde** : celui de `martine/rock/gt/gt.ply`, en mm. Le `sfm.json` écrit est celui de `rock` en d8, dans
  le repère d'AliceVision : le maillage écrit est donc dans `W = diag(1, −1, −1)` fois ce repère, comme dans MARTINE.
- **Caméra** : sténopé de `rock` en d8, 1 196 × 797, sans distorsion. Dans Blender : capteur de 36 mm en largeur,
  focale lue dans `sfm.json`, décalage du centre `shift_x = −(pp_x + 0,5) / 1196`, `shift_y = (pp_y + 0,5) / 1196`,
  parce que MARTINE place le centre du premier pixel en (0, 0) et Blender son coin. La matrice de la caméra Blender
  vaut `R' · diag(1, −1, −1)` en rotation et `C'` en position, avec `R' = W R` et `C' = W C`.
- **LED** : les 30 LED de `calibration/lights/anisotropic.json` (position, axe, `mu`, `I0`), placées à chaque pose par
  `X = C' + R' · S_cam`. Une LED est une lumière ponctuelle de rayon nul, sans « soft falloff », dont l'émission est
  multipliée par `max(0, a · u)^mu`, `u` étant la direction de la LED vers le point, lue par le nœud
  `Texture Coordinate > Normal` dans le repère de la lumière. Avec un rayon non nul, ce nœud donne la normale de la
  sphère lumineuse et non la direction du point : le cône est alors faussé d'un facteur 2/3 en moyenne (mesuré le
  2026-12-13, rapport de 0,669 au lieu de 1). La calibration fournie avec le banc est donc exacte. Les 30 LED ont la
  même couleur, la teinte du plateau mesurée sur MARTINE (supposition : le plateau est gris neutre).
- **Exposition** : la puissance Blender de la LED `j` vaut `4π k I0_j` (Cycles donne une intensité `P / 4π` à une
  lumière ponctuelle, vérifié à 1e-5 près), si bien qu'un pixel vaut `k · couleur · albédo/π · I0 · max(0, a·u)^mu ·
  n·l / d²`, `d` en mm. `k` est choisi pour qu'une surface mate d'albédo 0,3 donne le même niveau que `rock` (voir
  « Réglages tirés de MARTINE »).
- **Plateau** : disque mat de 350 mm de rayon sous l'objet, perpendiculaire à l'axe du plateau tournant, à la hauteur
  du point le plus bas de `rock`. Sa couleur est mesurée sur la marge de fond des images de `rock`. Il n'apparaît pas
  dans `materiau.png` ni dans le masque.
- **Une image par LED** : un rendu par pose, une passe par LED (light groups), écrite par le nœud File Output du
  compositeur.
- **Réglages de Cycles** : ceux de la décision du 2026-12-04 (GGX simple, IOR 1,5, Specular IOR Level 0,5, pas de
  débruitage, pas d'échantillonnage adaptatif, pas d'écrêtage, graine par pose), plus un filtre de pixel « box » de
  1 px, qui imite le sous-échantillonnage `INTER_AREA` de MARTINE. Seul le cadre de l'objet plus une marge est rendu
  (« border »), le reste vaut 0, comme le fond noirci de MARTINE. 4 096 échantillons par pixel, arbre de lumières
  activé, rebonds : 8 au total, dont 4 diffus et 4 brillants, caustiques par réflexion gardées, « filter glossy » à 0.
- **Bruit** : par canal, `I_bruitée = I + o + N(0, a + b · I)`, avec `o` le décalage de l'image noire, puis tout ce qui
  est à plus de 18 px du masque est mis à 0. L'image noire vaut `o + N(0, a)` dans la même zone. Écrêtage à 1.

## Format de sortie

Sous `MATERIALS_SEG_DATA/synthetic/`, la même arborescence que MARTINE. Une méthode qui lit MARTINE lit le banc en
changeant seulement sa racine (`martine/` devient `synthetic/`).

```
synthetic/
├── calibration/lights/anisotropic.json, isotropic.json   (copies de MARTINE)
├── docs/mvps_led_exclusions.json                         (calculé sur le banc, même format)
├── sources/                                              (maillage de rock décimé, réglages mesurés)
└── <scene>/
    ├── mvps/d8/images/pose_KK/lighting_LL.exr            (EXR demi-flottant, canaux R, V, B, bruités)
    ├── mvps/d8/dark/pose_KK.exr, masks/pose_KK.png, sfm.json
    ├── gt/gt.ply, gt_pcd.npy                             (le maillage donné à la méthode)
    └── verite/                                           (à ne pas lire par une méthode)
        ├── scene.json        (description complète, graines, réglages, version du code)
        ├── materiaux.json    (paramètres de chaque matériau)
        ├── maillage_exact.ply, materiau_faces.npy, materiau_pcd.npy
        ├── brut/pose_KK/     (rendu sans bruit, avec les passes de vérité, supprimable)
        └── pose_KK/materiau.png, purete.png, albedo.exr, rugosite.exr, normale.exr, profondeur.exr
```

- `materiau.png` : 0 pour le fond et le plateau, `k` pour le matériau `k` (à partir de 1), au centre du pixel.
- `purete.png` : 1 si les 3 × 3 pixels voisins ont le même matériau. Les images sont filtrées, l'identifiant ne l'est
  pas : on ne compare une méthode qu'aux pixels purs, ou on le dit.
- `albedo.exr` : couleur de base (pour un métal, la couleur du reflet). `rugosite.exr` : rugosité Blender, utile pour
  `s06b`. `normale.exr` : normale du monde.
  `profondeur.exr` : distance selon l'axe de la caméra.
- `gt/gt.ply` est le maillage exact, sauf dans les variantes à géométrie dégradée (piège 8), où `verite/` garde
  l'exact.
- Publication et téléchargement : les 12 scènes en d8 et leur vérité terrain (sans `verite/brut/`) sont archivées et
  partagées sur le dépôt Hugging Face via le paquet `donnees/` (`docs/donnees-partagees.md`).
- Rangement des cartes par vue : `verite/pose_KK/` pour les 12 scènes d8 déjà publiées, `verite/<tier>/pose_KK/` pour
  les scènes réalistes, comme les labels de MARTINE (`scene.json` : `verite_par_tier`). `banc.commun.dossier_vue`
  donne le bon dossier.

## Scènes

Les paramètres exacts de chaque scène sont dans `banc-synthese/banc/scenes.py`. La rugosité est celle de Blender
(`alpha = rugosité²`).

| Scène | Piège | Contenu | Matériaux (rugosité Blender) | Bonne réponse |
|---|---|---|---|---|
| `s00_sphere_mate` | contrôle | sphère de 100 mm, albédo 0,5 | Lambert pur | 1 |
| `s00_sphere_brillante` | contrôle | même sphère, gris 0,3 | vernis 0,05 | 1 |
| `s01_sphere_coupee` | 1 | sphère de 100 mm coupée par un plan incliné de 40° passant par son centre, même couleur des deux côtés | plastique mat 0,7, plastique brillant 0,15 | 2 |
| `s02a_tache_3` | 2 | forme bosselée de 140 × 110 × 96 mm, tache découpée par un plan, 3,00 % de l'aire | mat 0,6, tache brillante 0,12 | 2 |
| `s02b_tache_10` | 2 | même forme, tache de 10,00 % | mat 0,6, tache brillante 0,12 | 2 |
| `s02c_bande` | 2 | même forme, bande de 3 mm (6 px environ) entre deux plans, 2,4 % de l'aire | mat 0,6, bande brillante 0,12 | 2 |
| `s03_croisement` | 3 | forme bosselée de 150 mm, 3 secteurs de matériau autour de l'axe, couleur = (secteur + moitié haute) modulo 3, rouge, vert, bleu | brillant 0,12, satiné 0,35, mat 0,8 | 3 |
| `s04_facettes` | 4 | enveloppe convexe de 66 faces planes, base plane, 5 couleurs tirées par face, ombrage plat | plastique brillant 0,15 | 1 |
| `s05_rock` | 5 | vrai maillage de `rock` décimé, à sa place, albédo moyen de `rock` modulé de 20 % par un bruit lisse | pierre 0,85 | 1 |
| `s06a_reflets` | 6 | forme bosselée allongée de 180 mm, 5 bandes de même aire le long du grand axe | reflet net 0,05, reflet large 0,4, mat 0,9, acier 0,2, or 0,2 | 5 |
| `s06b_rugosite_variable` | 6 | forme bosselée, rugosité par sommet 0,35 ± 0,10, bruit lisse aux échelles 12 et 25 mm | une matière, rugosité variable | 1 (Q15) |
| `s07_bol` | 7 | bol de révolution de 150 mm de diamètre, 60 mm de haut, paroi de 5 mm, clair (0,75) | extérieur et bord mats 0,6, intérieur émaillé 0,08 | 2 |
| `s08_s01_bruite`, `s08_s03_bruite` | 8 | images de `s01` ou `s03`, `gt.ply` déplacé par un bruit lisse de 0,085 mm : 5° d'erreur de normale en médiane | comme la source | comme la source |
| `s08_s01_lisse`, `s08_s03_lisse` | 8 | images de `s01` ou `s03`, `gt.ply` décimé à 3 % des faces puis lissé (Taubin) | comme la source | comme la source |

Les diélectriques ont un IOR de 1,5 (F0 = 0,04). Les métaux ont pour couleur de base leur F0 : acier (0,56, 0,57,
0,58), or (1,00, 0,71, 0,29), valeurs linéaires usuelles de la table de Real-Time Rendering reprise par Hoffman
(cours SIGGRAPH 2013), non revérifiées en ligne. Une forme bosselée est un ellipsoïde déformé par 8 ondes lentes sur la
sphère (amplitude 5 %), maillé en 81 920 triangles avant découpe. Les frontières de matériau sont des coupes exactes
par des plans : aucune face n'est à cheval sur deux matériaux.

## Scènes réalistes en d4

Ajoutées le 2026-12-19 et complétées le 2026-12-20 sur la branche `feat/banc-scenes-realistes`. Elles complètent les
scènes paramétriques par un vrai relief fin et cinq objets réels multi-matières, en d4 (2 392 × 1 594, environ
0,25 mm par pixel sur l'objet). Code : `banc/scenes_realistes.py`, `banc/scenes_objets.py`, `banc/relief.py`,
`banc/sources_3d.py`.

### Décisions du 2026-12-19

| Décision | Raison |
|---|---|
| Résolution d4 pour les scènes réalistes. Les caméras sont celles de `rock` en d8, passées en d4 : mêmes poses, taille doublée, point principal `2 pp + 0,5` | Relation vérifiée à l'identique sur les sfm.json de `lego` en d8 et en d4. Rien à télécharger |
| Blender 5.2.6 LTS pour les scènes réalistes, 4.2.8 garde les 12 scènes d8. `scene.json` dit la version (`blender`), `rendre.py` refuse un autre Blender | Choix de l'utilisateur, pour le réalisme : rugosité diffuse d'Oren-Nayar (4.3), diffusion sous la surface plus juste (5.0 et 5.2), lus dans les notes de version de Cycles. Radiométrie et somme des LED identiques à 4.2.8 (mesuré, voir les contrôles) |
| Relief fin en vrai déplacement géométrique, calculé une fois en numpy avant le rendu | Géométrie identique aux 84 poses, maillage exact exportable. Le manuel de Blender 4.2 signale des incohérences entre vues avec la subdivision adaptative |
| Le maillage donné aux méthodes (`gt/gt.ply`) est le maillage sans relief, le maillage exact déplacé reste dans `verite/maillage_exact.ply`. Mêmes faces, donc mêmes étiquettes | P2 : un modèle 3D approximatif. Le relief ne se lit que dans les images |
| Matériau = paramètres Principled constants + un générateur de relief. Seule la carte de hauteur des textures téléchargées sert, jamais leur couleur ni leur occlusion | Vérité exacte, pas d'ombrage cuit |
| Sheen sur les tissus de `s10` | Choix de l'utilisateur : plus réaliste. Les scènes paramétriques gardent un Sheen nul |
| Blanc des scènes réalistes : albédo 0,90 | La sphère mate de calibration de MARTINE vaut 0,96 à 0,98 avec l'exposition du banc (voir plus bas), les blancs de `sneakers` sont aussi clairs |
| Rendu 1 LED à la fois avec échantillonnage adaptatif (option C+ adaptative, 2026-12-20) pour les scènes réalistes en d4 : plancher de 256 échantillons/LED, plafond de 4 096 échantillons/LED, seuil adaptatif `0,005`, `use_persistent_data = True`, `filter_glossy = 1,0`, `sample_clamp_indirect = 10,0`, `sample_clamp_direct = 0,0`, sans débruitage | En light groups à 16 384 échantillons, l'arbre des 30 LED sous-échantillonne les LED secondaires dans les reflets métalliques concaves (`s12_montre`, `q90` à 3,83 fois le bruit capteur, `q99` à 42,75). En 1 LED à la fois (`filter_glossy = 1,0`, `clamp_indirect = 10`), le `q90` tombe à 1,23 à 512 éch./LED, puis l'échantillonnage adaptatif (`256..4096`, seuil `0,005`) concentre les rayons supplémentaires sur les seuls reflets brillants et fait tomber le `q99` de 19,48 à 7,43 (5,7 fois moins qu'à l'origine) sans aucun biais sur l'éclairage direct, pour 92 s/pose sur L40S (`s12_montre`) |
| Rendus d'essai sur Modal (1 à 3 poses), rendus complets sur Vulcan | Crédits Modal limités. `modal_rendre.py` refuse plus de 3 poses pour une scène réaliste |

### Dispositif en d4

- Caméras : `banc.commun.cameras_banc("d4")`. Marge de fond de MARTINE en d4 : 37 px.
- Bruit de capteur en d4 : pas d'images de `rock` en d4 sur le disque. Le rapport d4 / d8 de `a`, `b` et du décalage
  noir est mesuré sur `lego`, présent aux deux résolutions, puis appliqué aux valeurs de `rock` en d8
  (`uv run python -m banc.mesurer_martine --bruit-tier d4 --objet lego`, écrit `bruit_par_tier` dans
  `reglages_martine.json`). Rapports mesurés le 2026-12-19 : `a` × 2,3, 2,3 et 2,0, `b` × 1,36, 1,31 et 1,29, décalage
  × 0,92. En bruit indépendant, on attendrait × 4 : le bruit de MARTINE est corrélé entre pixels voisins.
- Exposition vérifiée le 2026-12-19 sur la sphère mate de calibration (géométrie connue, même exposition et même
  balance des blancs que `rock` et `sneakers`, 7 vues × 30 LED) : albédo 0,96, 0,98 et 0,98 avec `k` = 3,729 et la
  couleur des LED du banc. Les trois canaux égaux confirment la couleur des LED déduite du plateau. `k` ne peut pas
  être plus bas (la sphère dépasserait 1). Il peut être plus haut d'environ 15 % si la sphère est un blanc à 0,85,
  ce qui n'est pas vérifiable. `k` est gardé.
- Teinte : sur la maille blanche de `sneakers`, les images brutes donnent R/V = 1,22 et B/V = 0,71, la couleur des LED
  du banc 1,23 et 0,71.

### Relief fin (`banc/relief.py`)

- Subdivision conforme (chaque face en 4, milieux partagés) avec tessellation de Phong (Boubekeur et Alexa 2008) :
  la surface s'arrondit au lieu de garder les facettes du modèle. Les UV sont gardées par coin de face.
- Hauteur par sommet, déplacement selon la normale lissée, relief ramené à zéro sur 0,5 à 1 mm près des bords ouverts
  et des frontières de secteurs (pas de fissure).
- Toile procédurale (armure unie, fils elliptiques, ondulation dessus-dessous), relief isotrope de même spectre radial
  (phases au hasard), cartes de hauteur EXR de Poly Haven remises à l'échelle métrique par l'échelle des UV du modèle.

### `s09_relief`

Galet de révolution de 140 × 140 × 90 mm, flanc en 5 secteurs de 72 degrés (a, b, c, e, d), dessus, dessous et congés
en (a). Même blanc partout, même rugosité de base (0,65, rugosité diffuse 0,5) pour a, b, c, d.

| Secteur | Contenu | Étiquette |
|---|---|---|
| a | caoutchouc mat lisse | 1 |
| b | toile en vrai déplacement, fils espacés de 1 mm, 0,35 mm crête à creux | 2 |
| c | relief isotrope de même spectre radial et même pente quadratique moyenne que b (0,67 mesuré) | 3 |
| d | rayures imprimées sur le caoutchouc de a : de la couleur seulement | 1 |
| e | mêmes rayures sur un satiné (rugosité 0,35) | 4 |

8 millions de faces (maillage du flanc au pas de 0,1 mm). Poses qui montrent bien les secteurs : 18 (d et e), 74 (b et
c), 70.

### `s10_sneaker`

Modèle « BlueHills » de tr3vix (https://sketchfab.com/3d-models/bluehills-9b2d0dcb628e4457a709d52817eda679, CC BY 4.0),
pris dans Objaverse 1.0 sans compte (`uv run python -m banc.sources_3d`, empreinte SHA-256 figée, licence et
attribution écrites à côté du fichier, sous `MATERIALS_SEG_DATA/sources/`). Matériaux d'origine remplacés.
Mis à 300 mm de long et posé comme la vraie `sneakers` de MARTINE : les poses de MARTINE sont les mêmes d'un objet à
l'autre (similitude entre les centres des caméras de `sneakers` et de `rock` : résidu médian 3 mm, orientations à
1,4 degré près, mesuré le 2026-12-19), si bien que la pose k du banc se compare à la pose k de `sneakers`.

| # | Matériau | Pièces du modèle | Couleur | Rugosité et relief |
|---|---|---|---|---|
| 1 | cuir lisse | panneaux de l'empeigne, renforts, disque du smiley | blanc, renforts verts et jaunes | 0,45, grain `leather_white` 0,12 mm |
| 2 | caoutchouc de semelle | flanc de semelle, semelle extérieure | blanc, gris foncé | 0,6, rugosité diffuse 0,5, diffusion sous la surface (0,3 mm) |
| 3 | nylon tissé | languette | blanc | 0,45, toile de 0,6 mm, Sheen 0,3 |
| 4 | textile de doublure | doublure, semelle intérieure | jaune pâle | 0,8, maille `cotton_jersey`, Sheen 0,5 |
| 5 | fil polyester | lacets, coutures | blanc | 0,55, tresse `bi_stretch` 0,3 mm sur les lacets, Sheen 0,4 |
| 6 | plastique noir | yeux et bouche du smiley | noir | 0,3 |

Pièges : cuir, caoutchouc et nylon du même blanc (trois matériaux), un même cuir en trois couleurs, un même caoutchouc
en deux couleurs, une matière noire très minoritaire. 19 millions de faces.

### Objets multi-matières `s11` à `s14` (2026-12-20)

Quatre objets réels issus de modèles 3D à **slots matériaux déjà séparés par pièce** (Objaverse 1.0 / Sketchfab et
Khronos `glTF-Sample-Assets`, tous sous licence CC BY 4.0, téléchargés par `uv run python -m banc.sources_3d` avec
empreinte SHA-256 figée et fichier `.licence.json`). Comme sur `s10_sneaker`, chaque slot correspond à une seule
matière physique, sans seuillage de texture ni retouche manuelle, ce qui garantit des frontières géométriques exactes.
Les modèles Poly Haven à atlas unique (plusieurs matières fondues dans une même texture) ont été écartés pour cette
raison.

Au rendu (`blender/rendre.py`, fonction `materiau_texture`), chaque matériau garde une métallicité strictement
constante et une rugosité bornée dans une plage propre (`plage_rugosite`, autorisée par Q15). Les couleurs imprimées
(cadran de montre, décors du moulin à café) et les cartes de normales utiles (fibre de carbone, grain moulé du
Polaroid, bois et laiton du moulin) sont conservées, enrichies d'une usure 3D procédurale en coordonnées objet
(traces de manipulation, micro-rayures, léger lustrage des arêtes et fine poussière de creux via la courbure
`Pointiness`, sans rayon secondaire ni ombrage directionnel cuit). Les passes AOV `albedo` et `rugosite` lisent
directement les entrées évaluées du Principled BSDF.

| Scène | Modèle et source (CC BY 4.0) | Faces | Matériaux (étiquettes 1 à K) | Pièges principaux |
|---|---|---|---|---|
| `s11_camera_cinema` | « 1930's Movie Camera » (Objaverse `9310aa5c...`) | 154 448 | `acier_vieilli`, `bakelite`, `bois_poignee`, `metal_noir`, `verre_optique` | Bakélite en deux couleurs (sombre et crème), acier clair contre métal noir (Q14), verre optique |
| `s12_montre` | « ChronographWatch » (Khronos `glTF-Sample-Assets`) | 100 002 | `acier`, `cadran`, `caoutchouc_noir`, `fibre_carbone`, `or_brosse`, `verre` | Fibre de carbone noire contre caoutchouc noir, acier contre or brossé (Q14), cadran et aiguilles sous verre plat |
| `s13_moulin_cafe` | « Coffee Grinder, PBR » (Objaverse `2aff2683...`) | 76 645 | `acier_sombre`, `bois_verni`, `laiton`, `plastique_brillant` | Bois verni décoré à motif doré contre vrai laiton, deux métaux (laiton contre acier sombre), 4 jeux PBR séparés |
| `s14_polaroid` | « Polaroid Camera » (Objaverse `920ad62f...`) | 271 187 | `chrome`, `plastique_brillant_noir`, `plastique_mat_noir`, `plastique_satine`, `verre` | Même plastique satiné en 8 couleurs (P1), deux plastiques noirs de même couleur (mat grainé contre brillant lisse), fenêtres en verre |

### `s15_tore_croisement` (2026-12-20)

Tore réaliste posé à plat (grand rayon 65 mm, petit rayon 25 mm, diamètre 180 mm, hauteur 50 mm, 2 160 000 faces) qui
reprend en d4 le piège de croisement 3 matériaux × 3 couleurs (`PROJET.md`) :

- 3 secteurs de 120 degrés autour de l'anneau donnent les 3 matériaux, bien distincts :
  1. `vernis_brillant` (rugosité `[0,06, 0,11]`, reflets nets des 30 LED)
  2. `plastique_satine` (rugosité `[0,33, 0,43]`, léger grain moulé)
  3. `tissu_mat_tisse` (rugosité `[0,76, 0,88]`, rugosité diffuse 0,60, Sheen 0,40, toile en vrai déplacement
     géométrique de période 1,4 mm et hauteur 0,28 mm, ramené à zéro aux frontières sur 1,5 mm)
- Les 2 moitiés extérieur et intérieur de l'anneau (séparées le long de la crête supérieure pour rester également
  visibles aux élévations de MARTINE, 20° à 70°) donnent 3 couleurs réalistes (brique, bleu pétrole, ivoire) par
  `couleur = (matériau + moitié) mod 3`. Chaque matériau porte exactement 2 couleurs, et chaque couleur apparaît sur
  exactement 2 matériaux. Le maillage lisse sans relief est donné dans `gt/gt.ply`.

### Cas particulier du verre : `materiau_sous_verre.png`

Pour les scènes qui contiennent du verre (`s11_camera_cinema`, `s12_montre`, `s14_polaroid`), `banc.finaliser` écrit
une seconde carte par pose, `materiau_sous_verre.png`, à côté de `materiau.png`. Elle vaut `materiau.png` hors verre,
et le premier matériau non vitré rencontré le long du rayon droit caméra sur les pixels de verre (`0` si aucune
surface opaque ne se trouve derrière).

Points délicats à garder en tête lors de l'évaluation sur ces scènes :

- **Superposition optique.** Sur un pixel de verre, l'image sous LED mélange le reflet spéculaire du verre (Fresnel) et
  la lumière transmise par le matériau derrière (cadran, aiguilles, intérieur d'objectif). Ni `materiau.png` (surface
  externe = verre) ni `materiau_sous_verre.png` (matériau opaque derrière) ne décrit seul tout le signal optique : les
  deux cartes servent selon que l'on évalue la détection de la surface vitrée ou celle des matériaux visibles à travers.
- **Approximation sans réfraction.** `materiau_sous_verre.png` est calculée par lancer de rayon en ligne droite après
  retrait des faces de verre. Sur une vitre fine et plane (`s12_montre`, fenêtres plates de `s14_polaroid`), le décalage
  est négligeable. Sur une lentille courbe ou épaisse (`verre_optique` de `s11_camera_cinema`, objectif de
  `s14_polaroid`), le rayon réfracté par Cycles est dévié et le point vu à travers la lentille peut être légèrement
  décalé par rapport à la projection droite.
- **Ombres à travers les vitres fines.** Avec des LED ponctuelles, un verre purement réfractant bloquerait la lumière
  directe dans Cycles. Les verres fins (`ombre_transparente = True`) laissent passer les rayons d'ombre avec une
  transmission constante (0,92 à 0,94), ce qui ignore la déviation de l'éclairage direct à travers la vitre.
- **Fond derrière le verre.** Si un rayon de verre ne rencontre aucune face opaque derrière lui (par exemple à travers
  un viseur traversant), `materiau_sous_verre.png` vaut `0` (fond), tandis que `materiau.png` garde l'identifiant du
  verre.

### Contrôles des essais (Modal, L40S, 4 096 échantillons)

| Contrôle | `s09_relief` (poses 18, 74) | `s10_sneaker` (poses 8, 70) | `s11_camera_cinema` (pose 40) | `s12_montre` (pose 40) | `s13_moulin_cafe` (pose 40) | `s14_polaroid` (pose 40) | `s15_tore_croisement` (pose 40) |
|---|---|---|---|---|---|---|---|
| Somme des 30 LED (q99) | 4,6e-4 | 4,6e-4 | 4,6e-4 | 4,8e-4 | 4,7e-4 | 4,6e-4 | 4,5e-4 |
| IoU de la silhouette | 0,9996 | 0,9995 | 0,9994 | 0,9995 | 0,9998 | 0,9996 | 0,9995 |
| Décalage max du centre | 0,0014 px | 0,0033 px | 0,0005 px | 0,0016 px | 0,0022 px | 0,0019 px | 0,0022 px |
| Matériau juste, pixels purs | 100,00 % | 99,99 % | 100,00 % | 100,00 % | 100,00 % | 100,00 % | 100,00 % |
| Temps par pose sur L40S (4 096 éch.) | 19 s | 30 s | 24 s | 19 s | 23 s | 22 s | 24 s |

Radiométrie avec Blender 5.2.6 (`s00_sphere_mate`, pose 40) : rapport rendu sur formule 1,0018, comme en 4.2.8.
En mode 1 LED à la fois avec échantillonnage adaptatif (256 à 4 096 échantillons par LED, seuil 0,005,
`filter_glossy = 1,0`, `sample_clamp_indirect = 10,0`), une pose de `s12_montre` prend 92 s sur L40S (`somme` q99 =
4,4e-4, bruit MC / capteur `q50` = 0,24, `q90` = 1,20, `q99` = 7,43 contre 42,75 en 30 LED à 16 384 échantillons et
19,48 en C+ fixe à 512 échantillons/LED). Sur Vulcan, compter environ 2 h de GPU pour `s12_montre` (environ 32 min par
tâche de 21 poses pour une limite SLURM de 3 h), et environ 1,5 à 3 h par scène selon la géométrie, chaque scène étant
découpée en 4 tâches parallèles de 21 poses.

### Rendre sur Vulcan

Sur le PC, depuis `banc-synthese/` : `uv run python -m banc.preparer <scene>` pour chaque scène, puis
`uv run python -m banc.paquet s09_relief s10_sneaker s11_camera_cinema s12_montre s13_moulin_cafe s14_polaroid s15_tore_croisement`. L'archive `synthetic/cluster/banc.tar` contient le code, les
scripts, les scènes préparées et ce que lit la finalisation. Sur le cluster, depuis le dossier extrait :

```
bash code/cluster/installer.sh                          # nœud de connexion : Blender 5.2.6 portable, uv, jeton HF
nohup bash code/cluster/lancer.sh > lancer.log 2>&1 &   # essai d'une pose, rendus, finalisation, publication HF
```

`lancer.sh` attend la fin des tâches sur le nœud de connexion (une vérification toutes les 5 minutes), puis publie
`commun`, `d4` et `verite` de chaque scène sur le dépôt Hugging Face. Les scènes réalistes sont rendues en 4 tâches
de 21 poses (`--morceaux`).

## Vérifications

Chaque scène de contrôle passe ces contrôles avant le rendu des suivantes (`banc-synthese/banc/verifier.py`) :

1. **Radiométrie** : pixels de `s00_sphere_mate` contre `albédo/π · c · I0 · max(0, a·u)^mu · n·l / d²`.
2. **Somme** : la somme des 30 images par LED égale l'image toutes LED.
3. **Caméras** : silhouette du maillage exact projeté avec le `sfm.json` écrit (avec `W`) contre le masque rendu.
4. **LED** : la scène relue avec `charger_scene` de la méthode « ajustement physique » (racine changée), et
   l'éclairement prédit qui suit les images, LED par LED.
5. **Vérité terrain** : identifiant par pixel contre identifiant des faces projetées.
6. **Bruit** : bruit de Monte-Carlo par LED (deux graines) devant le bruit de capteur de MARTINE.

## Régénérer le banc

Depuis `banc-synthese/`, avec `uv` et la variable `MATERIALS_SEG_DATA` posée (sur le PC de développement,
`$env:MATERIALS_SEG_DATA = "D:/materials-seg-data"`). Blender 4.2.8 seulement : le portable sur le PC, le module
`blender/4.2.8` sur le cluster, l'archive officielle pour Linux sur Modal (vérifiée par sa somme SHA-256).

```
uv sync
uv run python -m banc.mesurer_martine                       # rock décimé, plateau, exposition, bruit (1 min)
uv run python -m banc.preparer s01_sphere_coupee            # scene.json et geometrie.npz d'une scène
modal run modal_rendre.py --scene s01_sphere_coupee         # rendu sur un seul GPU L40S, rapatrie verite/brut
uv run python -m banc.finaliser s01_sphere_coupee           # format MARTINE, bruit, vérité par pose
uv run python -m banc.verifier s01_sphere_coupee --poses 0 20 40 60 83 --controles somme cameras_et_verite
uv run python -m banc.degrader s01_sphere_coupee bruite     # piège 8, sans nouveau rendu (bruite ou lisse)
modal run modal_rendre.py --scene s01_sphere_coupee --poses 20,40,60 --graine 2   # seconde graine, dans essais/
uv run python -m banc.verifier s01_sphere_coupee --poses 20 40 60 --controles bruit_mc --brut2 <essais>/brut
uv run pytest
```

Sans Modal, le même rendu tourne sur le processeur :
`blender -b --factory-startup --python-exit-code 1 -P blender/rendre.py -- <MATERIALS_SEG_DATA>/synthetic/<scene>/verite`.
Le contrôle `lecteur` demande le `mesures.py` de la méthode « ajustement physique », extrait par
`git show methode/ajustement-physique:methode-ajustement-physique/matseg/mesures.py > <fichier>` et passé par
`--lecteur <fichier>`.

### Sur le cluster Vulcan

Les 12 scènes d8 ont été rendues le 2026-12-13 avec une première version de `banc.paquet` : une scène par tâche,
archives du dossier `brut/` rapatriées, puis finalisation sur le PC. Depuis le 2026-12-19, tout se fait sur place,
publication comprise (section « Rendre sur Vulcan » des scènes réalistes). `taches.txt` dit pour chaque tâche GPU la
scène, les poses et la version de Blender (le module `blender/4.2.8` pour les scènes d8, le Blender 5.2.6 portable
installé par `installer.sh` pour les scènes réalistes).

## Réglages tirés de MARTINE

Mesurés le 2026-12-13 par `banc-synthese/banc/mesurer_martine.py` sur `rock` en d8 (12 poses, 30 LED), écrits dans
`synthetic/sources/reglages_martine.json`.

| Réglage | Valeur | Comment |
|---|---|---|
| Maillage de `rock` | 16 406 212 faces décimées en 300 000 (`fast-simplification`) | mesuré |
| Axe du plateau tournant | ajusté sur l'élévation de chaque pose donnée par MARTINE, résidu médian 0,030°, maximum 0,082° | mesuré |
| Hauteur du plateau | point le plus bas de `rock` le long de l'axe | supposé : `rock` touche le plateau |
| Rayon du plateau | 350 mm | ajusté : avec ce disque, 98,8 % des images de `rock` sont noires ou éclairées comme dans MARTINE. Les écarts (8 images noires en trop, 23 manquantes) sont dans la zone de transition des LED 24 et 25 |
| `k ρ / π` de `rock` (R, V, B) | 0,508, 0,379, 0,212 (quartiles 0,44 à 0,58 en R) | mesuré, points non ombrés, `n·l > 0,4`, `rock` supposé mat |
| `k ρ / π` du plateau | 0,031, 0,025, 0,018 | mesuré sur la marge de fond, à 4 à 14 px du masque |
| Couleur des LED | 1,255, 1,023, 0,723 (moyenne 1) | supposé : le plateau est gris neutre, sa teinte est celle des LED et de la caméra |
| Exposition `k` | 3,729 | choisi pour que l'albédo moyen de `rock` vaille 0,3 (supposé). Albédo de `rock` alors 0,34, 0,31, 0,25, celui du plateau 0,021 |
| Décalage de l'image noire | 1,8e-4, 3,3e-5, 9,0e-5 | mesuré, médiane dans la marge |
| Bruit `a` (image noire) | 5,3e-9, 1,8e-10, 1,3e-9 | mesuré sur les images noires, écart à la moyenne 3 × 3 |
| Bruit `b` (bruit de photons) | 2,4e-5, 7,6e-6, 1,1e-5 | mesuré par variogramme aux pas 1 et 2 sur la différence de deux LED voisines, ce qui efface la couleur de la surface. Le résidu brut donne 10 % de plus, borne haute |

Au signal médian de `rock` par LED (0,029, 0,022, 0,012), le bruit de capteur vaut 2,9 %, 1,9 % et 3,1 % du signal,
et l'image noire 0,25 %, 0,06 % et 0,29 %. Le relief de `rock` à l'échelle de 2 px compte comme du bruit dans cette
mesure : `b` peut être un peu surestimé.

## Résultats des contrôles et coût

Mesurés le 2026-12-13 sur les rendus finaux (4 096 échantillons, L40S), sauf mention contraire. Chaque scène a un
`verite/controles.json` qui garde les chiffres.

| Contrôle | Scènes | Résultat |
|---|---|---|
| Radiométrie | `s00_sphere_mate`, poses 0, 17, 40, 52, 69, 83 | rapport rendu sur formule 1,0017 en moyenne, de 1,0005 à 1,0021 selon la LED |
| Somme des 30 LED | les 12 scènes, poses 0, 20, 40, 60, 83 | écart relatif médian 1,7e-4, 99e centile 4,6e-4 (arrondi des EXR en demi-flottant) |
| Caméras et vérité | les 12 scènes, mêmes poses | IoU de la silhouette ≥ 0,998, centre décalé de 0,004 px au plus, matériau par pixel juste à 100 % sur les pixels purs et à 99,8 % sur tous les pixels |
| Lecteur de la méthode | `s00_sphere_mate` bruitée, poses 5, 40, 70 | `charger_scene` de la méthode « ajustement physique » relit le banc. Image sur éclairement prédit : 1,001 en moyenne, 90 % des 482 548 mesures à ±3,5 % (bruit compris) |
| Bruit de rendu | `s01`, `s06a`, poses 20, 40, 60, seconde graine | bruit de Monte-Carlo par LED sur bruit de capteur, en médiane : 0,28, 0,37, 0,21 (`s01`) et 0,32, 0,51, 0,33 (`s06a`). 90e centile : 0,54, 0,71, 0,39 et 0,58, 0,92, 0,62. Bruit relatif 0,7 % et 1,0 % |
| Contre MARTINE | `s05_rock` contre `rock`, poses 2, 12, 22, 40, 50, 60, 83 | rapport réel sur rendu stable d'une pose à l'autre pour une LED (écart type médian 0,9 %), mais de 0,84 à 1,06 d'une LED à l'autre (voir plus bas). Corrélation médiane des pixels, en log, 0,90 |
| Images noires | les 12 scènes | règle de MARTINE (p99 dans le masque < 2 % de la médiane des 30 LED). On retrouve les LED 24 et 25 aux poses basses, et quelques images des LED 14, 15, 23 et 26 selon la forme |

Le bruit de rendu a été mesuré à 1 024 échantillons d'abord : 0,63, 0,84, 0,47 fois le bruit de capteur sur `s01`,
trop pour le seuil de 0,5 que l'agent s'était fixé. Tout a été rendu à nouveau à 4 096. Sur `s06a`, la plus
brillante, le canal vert reste à 0,51 en médiane. À 256 échantillons, la plupart des valeurs par LED valent 0, ce qui
fausse une mesure par médiane : la première estimation, faite à 256, était donc trop optimiste.

Piège 8, écart du maillage donné au maillage exact (distance des sommets exacts à la surface donnée) :

| Variante | Faces données | Distance médiane, 99e centile | Erreur de normale médiane, 90e centile |
|---|---|---|---|
| `s08_s01_bruite` | 83 452 | 0,05 mm, 0,19 mm | 5,1°, 9,1° |
| `s08_s01_lisse` | 2 502 | 0,05 mm, 0,16 mm | 2,2°, 3,6° |
| `s08_s03_bruite` | 88 102 | 0,05 mm, 0,18 mm | 4,7°, 8,4° |
| `s08_s03_lisse` | 2 642 | 0,10 mm, 0,36 mm | 2,8°, 5,7° |

Les variantes partagent les images de leur source par liens physiques : elles ne prennent pas de place en plus.

Temps et coût :

| | Processeur du PC (16 fils) | L40S sur Modal (OptiX) |
|---|---|---|
| Une pose de sphère, 1 024 échantillons | 23 s | 1 s |
| Une pose, 4 096 échantillons | non mesuré | 2 à 3,5 s selon la scène |
| Une scène de 84 poses, 4 096 échantillons | environ 2 h, estimé | 166 à 305 s, plus 15 à 30 s de rapatriement |
| Les 12 scènes, 4 096 échantillons | | 64 min de GPU |

Crédits Modal du mois à la fin du banc : 5,94 $ sur 30 $, dont environ 4,40 $ pour le banc (essais, rendus à 1 024
puis à 4 096). Une scène coûte environ 0,20 $ à 4 096 échantillons. La mise au format prend 2 min par scène sur le
PC (8 processus).

Place sur `D:` : environ 0,5 à 0,7 Go d'images MARTINE (`mvps/`) par scène, 0,07 à 0,1 Go de vérité, et autant que
les images pour le rendu brut (`verite/brut/`). Les bruts sont tous gardés pour l'instant : ils permettent de refaire
le bruit ou d'ajouter un contrôle sans nouveau rendu. On peut les supprimer, un rendu les refait.

## Ce qui sépare le banc de MARTINE

Mesuré ou supposé le 2026-12-13. Une méthode qui réussit sur le banc peut échouer sur MARTINE pour ces raisons.

- **Calibration des LED exacte.** Le banc rend avec le modèle de LED de MARTINE tel quel. Sur `rock`, les vraies images
  s'en écartent : rapport réel sur rendu de 0,84 à 1,06 selon la LED (moyenne de 7 poses), stable d'une pose à l'autre
  (écart type 0,8 %). Les LED du bas du dôme (13 à 16, 22 à 27) donnent 8 à 16 % de moins que leur calibration.
  Cet écart peut venir de la calibration ou du fait que `rock` n'est pas tout à fait mat : il n'est pas tranché.
- **Pas d'écrêtage au niveau du capteur.** Le rendu est fait directement en d8. Un reflet saturé en pleine résolution
  puis moyenné en d8 n'est pas reproduit : seul l'écrêtage à 1 en d8 l'est.
- **Bruit de rendu en plus du bruit de capteur.** 0,2 à 0,5 fois le bruit de capteur en médiane, jusqu'à 0,9 au 90e
  centile sur les reflets (voir les résultats). Il augmente le bruit total de 2 à 12 %.
- **Couleur des LED** : la même pour les 30, celle du plateau supposé gris. La LED 24, plus jaune dans MARTINE, ne
  l'est pas ici.
- **Bruit de capteur** : gaussien, indépendant d'un pixel à l'autre, `σ² = a + b I`. `b` peut être un peu surestimé
  (relief de `rock` à 2 px).
- **Plateau** : disque mat et gris de 350 mm, ajusté sur les images noires de `rock`. Le vrai plateau n'a pas été
  regardé de près.
- **Scènes réalistes (2026-12-19)** : le bruit de capteur en d4 reste indépendant d'un pixel à l'autre, alors que celui
  de MARTINE est corrélé (dématriçage puis réduction). Les reliefs sont des cartes ou des motifs procéduraux plaqués
  sur les UV du modèle : leur motif saute aux coutures d'UV. Les matériaux de `s10` sont des modèles physiques à
  paramètres constants, sans usure ni salissure.

## Décisions qui attendent le groupe

- Reproduire l'écart des LED du bas (un gain par LED mesuré sur `rock`, appliqué au rendu mais pas à la calibration
  fournie), ou garder une calibration exacte.
- Valider le seuil du bruit de rendu (0,5 fois le bruit de capteur), fixé par l'agent. `s06a` le dépasse à peine en
  vert (0,51).
- Corpus d'entraînement (formes, matériaux et dispositifs tirés au hasard) : hors du banc, à décider à part.

## Points encore à valider pour le socle

- `PROJET.md`, « Contraintes et outils » : Blender 5.2.6 pour les scènes réalistes (décision du 2026-12-19), en plus
  de 4.2.8.
- `PROJET.md`, Q6 : échéance du BE (2027-01-26 évoqué le 2026-12-13, à confirmer avec les encadrants).
- `PROJET.md`, Q5 : temps de rendu mesuré sur une L40S (Modal), à comparer avec une L40S sur Vulcan.
- `PROJET.md`, « Contraintes et outils » : préciser si Modal reste utilisé en complément du cluster Vulcan.
