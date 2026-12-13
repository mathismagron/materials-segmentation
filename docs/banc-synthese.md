# Banc de synthèse : cahier des charges

Écrit le 2026-12-13, sur la branche `feat/banc-synthese`. Le code est dans `banc-synthese/`. Le savoir-faire Blender
général (réglages de Cycles, light groups, pièges) est dans `docs/generation-blender.md`, les conventions de MARTINE
dans `docs/martine.md`.

## À quoi sert le banc

- **Tester les méthodes** sur des scènes rendues par Blender au dispositif de MARTINE, avec une vérité terrain exacte
  par matériau, là où les objets réels ne permettent pas de juger : aucun objet réel à plusieurs matières n'a de
  vérité fiable, et une simulation par point, de la même famille que le modèle qu'on ajuste, est trop indulgente.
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
| Stockage sur `D:` tant que la place suffit, puis Google Drive, une archive par scène | 37 Go libres après suppression de 3DCoMPaT++, DTC, ABO et des zips ambientCG (2026-12-13) |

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
  2026-12-13, rapport de 0,669 au lieu de 1). La calibration fournie avec le banc est donc exacte. Lumière blanche pour les 30 LED (supposition : la
  couleur des vraies LED n'est pas connue).
- **Exposition** : la puissance de la LED `j` vaut `c · I0_j`. `c` est choisi pour qu'une surface mate d'albédo 0,3
  donne le même niveau que `rock` (voir « Réglages tirés de MARTINE »).
- **Plateau** : disque mat sous l'objet, perpendiculaire à l'axe du plateau tournant, à la hauteur du point le plus
  bas de `rock`. Sa couleur est mesurée sur la marge de fond des images de `rock`.
- **Une image par LED** : un rendu par pose, une passe par LED (light groups), écrite par le nœud File Output du
  compositeur.
- **Réglages de Cycles** : ceux de la décision du 2026-12-04 (GGX simple, IOR 1,5, Specular IOR Level 0,5, pas de
  débruitage, pas d'échantillonnage adaptatif, pas d'écrêtage, graine par pose), plus un filtre de pixel « box » de
  1 px, qui imite le sous-échantillonnage `INTER_AREA` de MARTINE. Seul le cadre de l'objet plus une marge est rendu
  (« border »), le reste vaut 0, comme le fond noirci de MARTINE.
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
        ├── brut/pose_KK/     (rendu sans bruit, gardé seulement pour les scènes de contrôle)
        └── pose_KK/materiau.png, purete.png, albedo.exr, normale.exr, profondeur.exr
```

- `materiau.png` : 0 pour le fond et le plateau, `k` pour le matériau `k` (à partir de 1), au centre du pixel.
- `purete.png` : 1 si les 3 × 3 pixels voisins ont le même matériau. Les images sont filtrées, l'identifiant ne l'est
  pas : on ne compare une méthode qu'aux pixels purs, ou on le dit.
- `albedo.exr` : couleur de base (pour un métal, la couleur du reflet). `normale.exr` : normale du monde.
  `profondeur.exr` : distance selon l'axe de la caméra.
- `gt/gt.ply` est le maillage exact, sauf dans les variantes à géométrie dégradée (piège 8), où `verite/` garde
  l'exact.

## Scènes

Les paramètres exacts de chaque scène sont dans `banc-synthese/banc/scenes.py`. La rugosité est celle de Blender
(`alpha = rugosité²`).

| Scène | Piège | Contenu | Matériaux |
|---|---|---|---|
| `s00_sphere_mate` | contrôle | sphère de 100 mm, mate (Lambert pur) | 1 |
| `s00_sphere_brillante` | contrôle | même sphère, vernis brillant | 1 |
| `s01_sphere_coupee` | 1 | sphère coupée par un plan oblique, même couleur des deux côtés : plastique brillant contre plastique mat | 2 |
| `s02a_tache_3` | 2 | forme bosselée, tache de 3 % d'une autre matière | 2 |
| `s02b_tache_10` | 2 | même forme, tache de 10 % | 2 |
| `s02c_bande` | 2 | même forme, bande de 3 mm entre deux frontières | 2 |
| `s03_croisement` | 3 | 6 zones : 3 couleurs et 3 matériaux, chaque matériau sur 2 couleurs | 3 |
| `s04_facettes` | 4 | polyèdre à faces planes, un plastique brillant en 5 couleurs (analogue de `lego`) | 1 |
| `s05_rock` | 5 | vrai maillage de `rock`, mat, couleur bruitée | 1 |
| `s06a_reflets` | 6 | reflet net, reflet large, mat, acier et or à même rugosité | 5 |
| `s06b_rugosite_variable` | 6 | une seule matière, rugosité de 0,25 à 0,45 qui varie dans l'espace (Q15) | 1 |
| `s07_bol` | 7 | bol concave clair, intérieur et extérieur de deux matières | 2 |
| `s08_*` | 8 | `s01` et `s03` avec un `gt.ply` bruité, lissé ou décimé, sans nouveau rendu | comme l'original |

## Vérifications

Chaque scène de contrôle passe ces contrôles avant le rendu des suivantes (`banc-synthese/banc/verifier.py`) :

1. **Radiométrie** : pixels de `s00_sphere_mate` contre `albédo/π · c · I0 · max(0, a·u)^mu · n·l / d²`.
2. **Somme** : la somme des 30 images par LED égale l'image toutes LED.
3. **Caméras** : silhouette du maillage exact projeté avec le `sfm.json` écrit (avec `W`) contre le masque rendu.
4. **LED** : la scène relue avec `charger_scene` de la méthode « ajustement physique » (racine changée), et
   l'éclairement prédit qui suit les images, LED par LED.
5. **Vérité terrain** : identifiant par pixel contre identifiant des faces projetées.
6. **Bruit** : bruit de Monte-Carlo par LED (deux graines) devant le bruit de capteur de MARTINE.

## Réglages tirés de MARTINE

À remplir par `banc-synthese/banc/mesurer_martine.py`.

## Résultats des contrôles et coût

À remplir.
