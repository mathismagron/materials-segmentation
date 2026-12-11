# Sources d'objets et de matériaux pour la synthèse (4 au 8 décembre 2026)

Il résume ce que le groupe a cherché et essayé pour produire des données de synthèse,
avant le recadrage du 2026-12-11. Le projet est décrit dans `PROJET.md`, la méthode de rendu dans
`docs/generation-blender.md`.

## Rôle de la synthèse depuis le 2026-12-11

L'objectif est de segmenter un objet par matériau à partir de ses images multi-vues et multi-éclairages, sans cartes de
réflectance estimées au préalable. Le jeu de synthèse sert à développer la méthode avec une vérité terrain exacte, et à
fabriquer les cas où la couleur échoue (même couleur et matériaux différents, même matériau en plusieurs couleurs). Il
doit être calibré sur MARTINE, qui servira aussi à vérifier à l'œil la segmentation finale.

## Ce qu'il faut à un objet de synthèse

Un objet utile au projet doit avoir des matériaux réalistes, décrits par couleur, rugosité et métallicité. Il doit
aussi avoir une étiquette de matériau exacte par face, sans quoi on ne peut rien chiffrer. Les premiers objets procéduraux (sphère, tore, cylindre découpés en zones de couleur unie) étaient
justes mais pas réalistes. Le groupe a voulu des objets « proches d'une photo », d'où la recherche suivante.

## Collections d'objets 3D (vérifié en ligne le 5 décembre 2026)

| Collection | Contenu | Étiquettes de matériau | Licence |
|---|---|---|---|
| ABO (Amazon Berkeley Objects) | 7 953 modèles de produits réels (mobilier, décoration), glTF, textures 4K couleur, rugosité, métallicité, relief, 154 Go | non : 7 901 modèles n'ont qu'un matériau glTF, tous les matériaux sont peints dans une même texture | CC BY 4.0 depuis 2023, citer « Amazon.com » |
| 3DCoMPaT++ | 8 753 formes CAO dans le zip (10 009 annoncées, 42 catégories), parties annotées, 293 matériaux en 13 catégories, jusqu'à 1 000 styles par forme | oui : un matériau précis et sa catégorie par partie | non commerciale, accès par formulaire (rempli le 5/12) |
| DTC (Digital Twin Catalog, Meta) | 2 400+ objets réels scannés au millimètre, textures complètes, photos reflex de 50 objets sous 2 éclairages | non | CC BY-SA, vente interdite, inscription par e-mail |
| Quixel Megascans (Fab) | 8 000+ objets et 11 000 matériaux scannés | non | gratuit depuis le 12/11/2026, entraînement d'IA autorisé |
| Objaverse, sous-ensembles PBR | environ 30 000 modèles avec rugosité et métallicité valides, qualité inégale | peu fiables | variable |
| OpenIllumination | 64 objets réels, 70 vues, 142 lumières allumées une par une, masques | non | à vérifier |

Les objets scannés (DTC, Megascans) sont les plus proches d'une photo, mais n'ont pas d'étiquettes. 3DCoMPaT++ est la
seule source qui donne directement des étiquettes de matériau exactes. ABO donne les objets les plus crédibles,
avec des étiquettes à construire. Les boutiques payantes (TurboSquid, CGTrader) n'apportent rien de plus et leurs
licences limitent souvent l'usage en apprentissage.

## 3DCoMPaT++ : ce qu'on sait du format

- Données locales (sur le PC de développement, sous la racine des données) : `3dcompat/3DCoMPaT_ZIP.zip` (15,3 Go, MD5
  `74cde9108a6e8dff572472e2426b0b59` vérifié), dont les textures et les styles sont extraits dans
  `3dcompat/extracted/` (3,6 Go). Décompressé en entier, le zip ferait 33 Go, dont 29 Go de
  modèles glTF à tampons intégrés.
- `models/<forme>.gltf` : un nœud par partie (`seat_01`, `leg_02`), un matériau provisoire par partie, avec des
  images factices nommées `diffuse`, `metallic-roughness` et `normal`.
- `styles/<train|valid>/comp_<fine|coarse>_<k>.json` : pour chaque clé `forme__k`, le matériau de chaque partie
  (par exemple `{"seat": "leather_14", "leg": "metal_21"}`). La partie est le nom du nœud sans son suffixe `_NN`.
- `textures_map.json` : pour chaque matériau, les chemins de ses textures couleur, metallic-roughness et relief.
  Catégories présentes : metal 66, wood 64, marble 39, leather 34, fabric 32, plastic 21, granite 11, ceramic 6,
  glass 6, rubber 5, soil 4, wax 4, plant 1.
- **Piège des données** : dans `metallic-roughness`, le canal G est la rugosité et le canal B la métallicité, mais B
  vaut 1 pour beaucoup de bois, cuirs et plastiques, sans doute parce qu'une carte manquante a été remplacée par du
  blanc. Il faut imposer une métallicité nulle hors de la catégorie `metal`.
- Les styles sont des tirages aléatoires de matériaux compatibles, parfois peu naturels (une assise de fauteuil en
  métal, un dossier violet).
- Le verre est hors du modèle de DyNSR. Les styles qui en contiennent ont été écartés.
- Les maillages sont des modèles CAO assez grossiers (arêtes jusqu'à 1,5 pour un objet de rayon 0,8).

## DTC : ce qu'on sait (vérifié le 8 décembre 2026)

- Inscription par e-mail sur la page DTC de Project Aria. Les fichiers de liens (1 999 objets DTC et 400 objets ADT,
  200 séquences Aria, 105 séquences DSLR) sont gardés hors dépôt : les liens sont signés, personnels et expirent.
- Par objet : `3d-asset.glb` (environ 250 000 triangles, textures 4K couleur, métallicité et rugosité, relief), une version
  étanche, une version à 10 000 triangles, une fiche (`category`, `avg_metallic`, `avg_roughness`, `texture` mate ou
  brillante). Un seul matériau glTF par objet : pas d'étiquettes de matériau.
- Séquences DSLR : 50 objets sous deux éclairages (`Lighting001`, `Lighting002`). Par séquence, 120 photos de 2 000 px en
  PNG (environ 0,6 Go, zip `main_groundtruth`) ou en EXR HDR (environ 1,6 Go, zip `dslr_capture`), poses et paramètres
  des caméras, pose de l'objet, carte d'environnement HDR de la pièce.
- Objets de table : vaisselle, théières, vases, figurines, outils, chaussures, oiseaux décoratifs. Les objets à deux
  matériaux nets sont rares (poêle à manche en bois, marteaux, théière à dorure).
- Licence CC BY-SA dans les fichiers, CC BY-NC dans le dépôt GitHub. Usage scolaire non commercial dans les deux cas.
- Explorateur : https://dtc.projectaria.com/ (aperçu 3D de chaque objet).

## ABO : ce qu'on sait

- Données locales (sous la racine des données) : `abo/` avec les métadonnées 3D (`metadata/3dmodels.csv.gz`), les fiches
  produits (`listings/`, 83 Mo) et une trentaine de modèles glb dans `models/`.
- Les fiches indiquent les matériaux déclarés par le vendeur. Il faut ne lire que les valeurs en anglais, sinon les
  traductions gonflent les comptes. 639 fiches de modèles 3D déclarent au moins deux matériaux (metal + wood 29,
  leather + wood 17, glass + metal 15…).
- L'import glTF de Blender construit un Principled dont la couleur, la rugosité (canal G) et la métallicité
  (canal B) viennent des textures. C'est donc la texture qui sépare les matériaux, pas la géométrie.
- Pour étiqueter ABO, le groupe a choisi de dériver automatiquement les étiquettes des cartes exactes : on regroupe
  les faces voisines de même classe métal, de rugosité et de couleur proches. **Limite** : la vérité terrain dépend
  alors de nos propres seuils, et les chiffres obtenus sur ABO doivent être rapportés à part de ceux sur des
  étiquettes exactes. La pureté (part des points d'une face qui ont le même matériau) aide à filtrer les cas douteux,
  comme le tissu, dont la carte de métallicité est bruitée.

## Les quatre essais

- **E001, objet procédural** : la chaîne de rendu est juste. Une relecture indépendante a reprojeté les étiquettes
  sur les vues à 512 px avec 99,9 à 100 % d'accord. Un objet de 126 poses pèse 832 Mo et prend environ 12 min sur le
  processeur. Le bruit par LED à 128 échantillons est trop élevé (médiane 9,5 %). Le piège « même couleur, matériaux
  différents » se voit bien sur les planches.
- **E002, produits ABO** : 6 modèles rendus dans notre dispositif. Le réalisme est nettement meilleur (grain du cuir,
  veinage du bois, marbre, armatures fines). On découvre qu'un modèle n'a qu'un matériau glTF, donc pas d'étiquettes
  toutes faites.
- **E003, 3DCoMPaT++** : 4 formes rendues avec leurs textures. Les étiquettes par partie sont exactes, les textures
  crédibles. C'est ici qu'on découvre le piège du canal de métallicité.
- **E004, pilote du générateur V2** : 3 scènes 3DCoMPaT++ et 3 scènes ABO, 32 poses à 384 px. Sur les pixels
  intérieurs, l'écart entre les cartes rendues et les valeurs de référence par matériau reste sous 0,02 en général,
  et monte à 0,09 sur les matières bruitées. Les étiquettes projetées ne concordent qu'à 80 à 90 % sur ces objets,
  parce que leurs pièces fines (pieds, cadres) concentrent les sommets de bordure.

Les rendus et les planches de ces essais ont été supprimés le 2026-12-11.

## Ce que la première tentative a appris sur la méthode

Le générateur V1 puis V2 a été construit tâche par tâche, chaque tâche relue par un relecteur indépendant, puis une
relecture de toute la branche. Ces relectures ont trouvé de vrais défauts, invisibles sur les aperçus : variante de
GGX différente de celle de DyNSR, même motif de bruit sur toutes les vues, valeurs de référence non pondérées par la
surface, faux deuxième matériau ABO de 0,05 % de la surface. Le coût était élevé, avec deux jours pour un corpus
qui n'a jamais été rendu en entier. D'où la décision du 8 décembre de partir d'un seul rendu qui fonctionne bien,
de le vérifier de près (y compris dans DyNSR), puis seulement de généraliser.

## Questions ouvertes

Elles sont tenues à jour dans `TRACKER.md`. Pour la synthèse, le choix P1 (définition d'un matériau) compte le plus :
3DCoMPaT++ fournit les deux niveaux, matériau précis et catégorie.
