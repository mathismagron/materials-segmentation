# Générer des données de synthèse avec Blender

Écrit le 2026-12-08 et mis à jour le 2026-12-11. Il rassemble ce qu'on sait faire avec
Blender pour produire des données de synthèse : le générateur V1 puis V2 (4 et 5 décembre, abandonné), la réplique de
photos DTC (E005) et la scène sous 16 LED (E006). Tous ces rendus ont été supprimés le 2026-12-11, ce document en garde
le savoir-faire.

Depuis le recadrage du 2026-12-11, le jeu de synthèse sert à développer la méthode de segmentation avec une vérité
terrain exacte et des cas pièges fabriqués à volonté. Il doit être calibré sur MARTINE (dôme de 30 LED, caméra,
physique des matériaux) pour être au plus près des entrées réelles.

Les sources d'objets 3D sont résumées plus bas. Celles de matériaux sont dans
`docs/etat-de-l-art/jeux-de-materiaux-pbr.md`.

Le banc de synthèse du 2026-12-13 (`docs/banc-synthese.md`, code dans `banc-synthese/`) applique ce savoir-faire au
dispositif de MARTINE. Il corrige deux points de ce document : le dispositif simulé est celui de MARTINE (caméras de
`rock`, 30 LED calibrées, plateau), et le décalage du centre optique se règle par `shift_x = −(pp_x + 0,5) / largeur`
et `shift_y = (pp_y + 0,5) / largeur` (vérifié à 0,003 px près).

## Ce qu'un rendu doit produire

Le but des données de synthèse est de disposer, sur des images comparables à celles d'un dispositif réel, d'une vérité
terrain exacte pour chiffrer la segmentation. Pour une scène, il faut donc :

- les images du dispositif : pour chaque pose de caméra, une image par LED allumée seule, plus l'image « toutes LED »
- les caméras : intrinsèques K, extrinsèques R et t
- les positions et intensités des LED pour chaque pose
- le maillage de l'objet et l'étiquette de matériau de chaque face
- par vue, les cartes de vérité terrain : couleur de base (albédo), rugosité, métallicité, normales, profondeur,
  indice de matériau par pixel
- par matériau, des valeurs de référence (couleur, rugosité, métallicité)

Le dispositif à imiter est celui de MARTINE, seule source de données réelles du projet : 84 poses × 30 LED, calibrées
dans le repère de la caméra (`calibration/lights/` de son dépôt). Le dispositif des encadrants (126 poses × 16 LED)
n'est pas utilisé.

## Dispositif simulé lors de la première tentative

Ces valeurs sont des hypothèses, à remplacer dès que le vrai dispositif est connu :

- 126 caméras réparties sur une demi-sphère (spirale de Fibonacci), à 3 m du centre, visant l'origine
- objectif de 50 mm sur un capteur de 36 mm, images de 512 × 512
- 16 LED ponctuelles en anneau de 25 cm de rayon autour de l'objectif, qui suivent la caméra, 20 W chacune,
  rayon d'émission de 5 mm
- objet centré à l'origine, dans une sphère de rayon 0,8 m
- fond noir, aucun éclairage d'ambiance

Une LED qui suit la caméra correspond au cas « flash » du TP9. Si le vrai dispositif a des LED fixes dans la pièce,
il faudra changer ce point.

## Blender et la version à utiliser

Le cluster de l'école propose les modules `blender/4.0.2` et `blender/4.2.8`. Le groupe a retenu **4.2.8** et
l'a installée en version portable sur le PC local (`D:/blender-portable/blender-4.2.8-windows-x64/blender.exe`).
Un même jeu de données doit sortir d'une seule version, parce que Cycles change d'une version à l'autre
(échantillonnage, BRDF par défaut). La version Steam installée sur le PC (5.3) se met à jour toute seule et ne doit
pas servir au projet.

Le moteur est **Cycles**, pas EEVEE. Cycles trace des chemins de lumière : ombres portées exactes, inter-réflexions,
décroissance en 1/d² des sources ponctuelles. EEVEE rastérise et approxime justement les ombres et les reflets dont
DyNSR se sert pour retrouver les matériaux.

Le module du cluster a été testé le 2026-12-08 sur un nœud GPU : il voit la NVIDIA L40S en CUDA et en OptiX, et il
vient du même commit (`7685fdbb99ae`) que la version portable du PC. Détails et commande de test dans `docs/cluster.md`.

Sur le PC local, Cycles voit le processeur (Ryzen AI 7 350) et le GPU intégré AMD en HIP. Sur une scène simple,
le processeur était le plus rapide (1,3 s contre 3,9 s).

## Réglages de Cycles qui comptent

Chacun de ces réglages a été choisi pour une raison mesurée ou vérifiée pendant la première tentative.

- **Principled BSDF en `GGX` simple.** Blender 4.x utilise par défaut `Multiscatter GGX`, qui éclaircit les métaux
  rugueux. DyNSR utilise un GGX simple (Cook-Torrance avec masquage de Smith), et on veut que la vérité terrain
  corresponde à son modèle.
- **IOR 1,5 et Specular IOR Level 0,5**, ce qui donne F0 = 0,04 pour les diélectriques, comme DyNSR. Coat, Sheen,
  Transmission, Subsurface et Emission restent à 0.
- **Pas de débruitage, pas d'échantillonnage adaptatif, pas d'écrêtage** (`sample_clamp_direct` et
  `sample_clamp_indirect` à 0). Le débruitage et l'écrêtage faussent la photométrie. L'échantillonnage adaptatif
  juge la convergence sur l'image complète et laisse les images par LED plus bruitées : le couper a fait passer
  le bruit médian par LED de 12,7 % à 9,5 %.
- **Une graine d'échantillonnage différente par vue** (`scene.cycles.seed`), sinon le motif de bruit est le même
  dans toutes les images.
- **Film transparent et pas de monde.** Le fond vaut alors exactement 0 et le canal alpha donne le masque de l'objet.
- **Transformation d'affichage `Standard`**, pour des aperçus sans courbe artistique. Les EXR restent linéaires.
- **`use_persistent_data = True`**, pour ne pas reconstruire la scène à chaque pose.

## Scène de matériaux sous 16 LED (E006)

Une sphère et un tore découpés en zones, couverts de 8 matériaux ambientCG, sous le dispositif simulé à 1 m (script
supprimé le 2026-12-11). Contrôles faits : somme des LED égale à l'image toutes LED, fond nul, étiquettes projetées
justes à 100 %. Mesures sur le PC, 512 px, 1 024 échantillons :
25 s par pose, bruit par LED de 4,6 % en médiane (0,7 % pour l'image toutes LED). Les primitives Blender doivent être
triangulées avant d'exporter le maillage, sinon `mesh_arrays` échoue sur les quadrilatères.

## Une image par LED en un seul rendu

Cycles sait séparer la contribution de chaque lumière grâce aux *light groups* : on crée un groupe par LED
(`view_layer.lightgroups.add(name="led00")`, puis `light_obj.lightgroup = "led00"`), et chaque rendu écrit une passe
par groupe (`Combined_led00` à `Combined_led15`) en plus de l'image complète. On fait ainsi 126 rendus par objet
au lieu de 2 016. La somme des 16 passes redonne l'image complète, ce qui sert de test.

Le revers est le bruit. Les échantillons d'un pixel sont partagés entre les 16 lumières, si bien que chaque image
par LED est bien plus bruitée que l'image complète. Mesures sur une pose, deux graines différentes, 512 px :

| Échantillons | Image toutes LED | Image d'une LED (min / médiane / max) |
|---|---|---|
| 128, avec échantillonnage adaptatif | 1,9 % | 4,2 / 12,7 / 28,2 % |
| 128, sans échantillonnage adaptatif | 1,2 % | 3,1 / 9,5 / 22,5 % |

Le bruit décroît en 1/√N. Pour descendre vers 2 % par LED, il faut environ 20 fois plus d'échantillons,
soit 2 000 à 3 000 par pixel : envisageable sur le GPU du cluster, pas sur le PC. Rendre chaque LED séparément ne
coûte pas moins cher à qualité égale, puisque chaque rendu ne voit alors qu'une lumière.

## Vérité terrain par vue

- **Couleur, rugosité, métallicité** : des nœuds *AOV Output* placés dans chaque matériau (`base_color` en couleur,
  `roughness` et `metallic` en valeur) et branchés sur les mêmes entrées que le Principled. Il faut déclarer les AOV
  dans la couche de rendu (`view_layer.aovs.add()`).
- **Indice de matériau** : passe `IndexMA`, avec `material.pass_index = id + 1`, 0 étant le fond.
  Cette passe n'est pas anticrénelée (valeurs entières exactes), alors que les AOV le sont et débordent jusqu'à 2 px
  aux frontières de matériaux. Pour comparer les deux, on ne garde que les pixels dont le voisinage 5 × 5 a un seul
  indice.
- **Normales** : passe `Normal`, en repère monde.
- **Profondeur** : passe `Depth`, qui donne la distance selon l'axe de la caméra (z), et 1e10 sur le fond.

## Fichiers EXR

- Format `OPEN_EXR_MULTILAYER`, demi-flottants, compression ZIP. En Blender 5.x, il faut d'abord régler
  `image_settings.media_type = "MULTI_LAYER_IMAGE"`, et le fichier devient un EXR multi-part (une part par passe).
- Les canaux s'appellent `ViewLayer.<passe>.<canal>`, par exemple `ViewLayer.Combined_led00.R`.
- Lecture en Python avec `OpenEXR` 3.3 ou plus : `OpenEXR.File(path, separate_channels=True)`, puis parcourir
  toutes les parts.
- Taille mesurée : environ 7 Mo par vue à 512 px pour les 17 images et la vérité terrain, soit 0,6 à 0,85 Go
  par objet complet. Un corpus de milliers d'objets dépasse le téraoctet.

## Caméras : convention et piège de Blender

On stocke les caméras en convention OpenCV, celle de DyNSR et du TP9 : `x_cam = R x_monde + t`, x vers la droite,
y vers le bas, z vers l'avant, et `cx = cy = (res - 1) / 2` avec des centres de pixels entiers. Une caméra Blender
regarde selon -Z avec Y vers le haut : la matrice de l'objet caméra vaut `R.T @ diag(1, -1, -1)` en rotation et
`-R.T @ t` en position.

En Blender 4.2, affecter un tableau numpy 4 × 4 à `matrix_world` le lit transposé. Il faut passer par
`mathutils.Matrix(M.tolist())`.

Une caméra placée au zénith rend le calcul `look_at` dégénéré avec un vecteur « haut » égal à Z. Il faut prévoir
un vecteur de repli.

## Refaire une photo DTC (E005)

On a rendu un objet DTC avec la caméra, la pose et l'éclairage d'une photo reflex DTC, puis comparé le rendu à la photo
(scripts supprimés le 2026-12-11). Ce qu'il faut savoir :

- Le repère DTC a y vers le haut. On le garde tel quel dans Blender, la caméra et l'objet y sont placés en nombres bruts.
- L'import glTF de Blender convertit y en haut vers z en haut, sommets compris. On l'annule en appliquant au maillage
  `T_world_object @ C⁻¹`, où `C⁻¹` envoie (x, y, z) Blender sur (x, z, -y). On applique la transformation au maillage
  plutôt qu'à l'objet, parce que `T_world_object` contient une petite échelle et un cisaillement que la matrice d'un objet
  Blender perdrait.
- `env.exr` est une carte équirectangulaire dans le repère DTC. Dans le monde Blender, on envoie la direction d sur
  (d.z, d.x, d.y) avant le nœud Environment Texture (Separate XYZ, puis Combine XYZ).
- Les PNG des photos sont plus chauds que la carte d'environnement. Pour comparer, on ajuste un gain par canal.
- Coût mesuré sur le PC : 55 s par vue à 1 000 px et 512 échantillons, pour 250 000 triangles et trois textures 4K.

## Pièges rencontrés

- `scene.render.filepath` relatif est résolu par Blender depuis la racine du disque, alors que Python écrit
  relativement au dossier courant. Les sorties se retrouvent séparées. Toujours passer un chemin absolu.
- Une exception dans un script lancé par `-P` finit avec le code 0, sauf si l'on passe `--python-exit-code 1`
  ou si le script attrape lui-même l'exception. Sous SLURM, un rendu raté passerait pour un succès.
- `bpy.app.version_string` vaut `"4.2.8 LTS"`. Pour comparer, utiliser `bpy.app.version`.
- L'import glTF :
  - émet des erreurs « Missing image file » pour des images factices, sans conséquence
  - règle `blend_method = HASHED` même pour des matériaux opaques
  - crée souvent deux cartes UV, et le rendu et l'échantillonnage des textures doivent lire la même
  - peut partager un même maillage entre deux objets, si bien que changer le matériau de l'un change l'autre
- `bmesh.ops.subdivide_edges` suivi d'une triangulation ne converge pas sur certains maillages (9 modèles ABO
  sur 20) : le nombre de faces double à chaque passe. Reconstruire le maillage fait aussi perdre les normales
  personnalisées importées, d'où un ombrage plat sur les modèles grossiers.
- La métallicité des textures 3DCoMPaT++ vaut 1 pour beaucoup de non-métaux. Voir la section « Sources d'objets 3D ».

## Temps de rendu mesurés (PC local, processeur)

| Cas | Réglages | Temps |
|---|---|---|
| Sphère simple, 16 LED | 512 px, 64 échantillons | 1,3 s par pose |
| Objet procédural, 126 poses | 512 px, 128 échantillons | 12 min par objet, d'autres calculs tournant en même temps |
| Une pose seule, scène complète | 512 px, 128 échantillons | 11 à 13 s |
| Objet 3DCoMPaT++, 32 poses | 384 px, 64 échantillons | environ 25 s par scène |
| Objet ABO, 32 poses | 384 px, 64 échantillons | environ 40 s par scène |

## Sources d'objets 3D (si la forme importe)

En principe, la forme des objets importe peu et le jeu de synthèse utilise des formes aléatoires. Si elle s'avère
importer, voici les collections examinées en décembre 2026 (vérifiées en ligne le 2026-12-05) :

| Collection | Contenu | Étiquettes de matériau | Licence |
|---|---|---|---|
| ABO (Amazon Berkeley Objects) | 7 953 modèles de produits réels (mobilier, décoration), glTF, textures 4K couleur, rugosité, métallicité, relief, 154 Go | non : presque tous les modèles n'ont qu'un matériau glTF, peint dans une seule texture | CC BY 4.0, citer « Amazon.com » |
| 3DCoMPaT++ | 8 753 formes CAO (42 catégories), parties annotées, 293 matériaux en 13 catégories, jusqu'à 1 000 styles par forme | oui : un matériau précis et sa catégorie par partie | non commerciale, accès par formulaire |
| DTC (Digital Twin Catalog, Meta) | 2 400+ objets réels scannés au millimètre, textures complètes, photos reflex de 50 objets sous 2 éclairages | non | CC BY-SA, inscription par e-mail |
| Quixel Megascans (Fab) | 8 000+ objets et 11 000 matériaux scannés | non | gratuit, entraînement d'IA autorisé |
| Objaverse, sous-ensembles PBR | environ 30 000 modèles avec rugosité et métallicité valides, qualité inégale | peu fiables | variable |

Ce qu'on en a appris (essais E002, E003 et E005) :

- ABO donne les objets les plus crédibles, mais pas d'étiquettes : il faudrait les construire à partir des cartes de
  textures.
- 3DCoMPaT++ est la seule source avec des étiquettes exactes par partie. Piège : dans sa carte `metallic-roughness`,
  le canal B (métallicité) vaut 1 pour beaucoup de bois, cuirs et plastiques. Il faut imposer une métallicité nulle hors
  de la catégorie `metal`. Ses maillages CAO sont grossiers et ses styles parfois peu naturels.
- DTC est le plus proche d'une photo, sans étiquettes. Ses photos reflex ont permis de valider un rendu (E005).
- Les boutiques payantes (TurboSquid, CGTrader) n'apportent rien de plus et leurs licences limitent souvent
  l'apprentissage.

## Ce qui existe déjà

Le dépôt contenait une première version complète du générateur, sur la branche locale `feat/generateur-synthetique`
(21 commits, rien de poussé, 116 tests). Constaté le 2026-12-13 : cette branche n'existe plus dans le dépôt (aucune
référence, aucun commit retrouvé). La liste ci-dessous ne décrit donc plus que ce qu'elle contenait. Elle a été écrite pour produire tout un corpus d'un coup, ce que le groupe
a décidé de mettre de côté. On peut s'en servir comme réservoir de solutions déjà testées :

- `synth/rig.py` : caméras OpenCV, intrinsèques, anneau de LED, matrice caméra Blender
- `synth/generate.py` : réglages Cycles, light groups, passes, AOV, EXR, reprise, codes de sortie
- `synth/sources/` : objets procéduraux, 3DCoMPaT++, ABO
- `seg/io.py` : lecture des EXR, du maillage et de `scene.json`
- `scripts/preview.py` : planche d'aperçu d'une vue, `scripts/noise.py` : bruit des images par LED
## Ce qu'il reste à décider

- Imiter le dôme de 30 LED de MARTINE (positions, axes et intensités calibrés) plutôt que l'anneau hypothétique, et
  recaler l'exposition, le bruit et l'apparence des matériaux sur ses images.
- Des pièges de couleur vraiment appariés (choix des matériaux par écart Lab, ou recoloration de la couleur de base).
- Le nombre d'échantillons, selon le bruit par LED que supporte la méthode de segmentation.
