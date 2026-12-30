# Lot de choix dev3

Écrit le 2026-12-30. Dix scènes neuves, à vérité exacte, faites pour servir **une seule fois** : choisir entre deux versions de
la chaîne. Ne pas les regarder ni les noter avant ce choix. Une fois la note lue, le lot n'est plus un juge neuf. Jamais
d'entraînement dessus : les identifiants à exclure sont dans `modeles.json` (`a_exclure`).

Les scènes ont été choisies d'après `PROJET.md` seulement, sans lire les notes, les cartes, le tracker ni les bilans de la
méthode. Les modèles viennent de TexVerse (copies de Sketchfab), tous sous CC BY 4.0, licence relue sur Sketchfab le
2026-12-30. Les reliefs de cuir viennent d'ambientCG (CC0, `Leather006` et `Leather029`, absents de `labo/sim2/textures.json`).
Les tissus sont des reliefs calculés. Aucune donnée d'UBOFAB19, d'UBO2014 ni de RoboCloth.

Attention, le tableau qui suit décrit les pièges.

| Scène | Objet, modèle | Matières | Piège | K |
|---|---|---|---|---|
| `e01_basket_basse` | basket basse à semelle de gomme, [aaa40401](https://sketchfab.com/3d-models/adidas-sambae-57413d6cea774d289d4a9a59cbbd884a) | cuir lisse, daim, maille, coton tressé, gomme | cuir blanc et vert, daim de la teinte du cuir, deux tissus blancs | 5 |
| `e02_bottine` | bottine de ville à talon, [offshoreclipping](https://sketchfab.com/3d-models/tyler-ankle-boots-bfcc490ba1a24038b9d81297d6b0769f) | cuir, élastique, ruban, bois ciré, caoutchouc, laiton | quatre noirs voisins, cuir noir et bordeaux, veines du bois (0,28 à 0,42), petite boucle | 6 |
| `e03_running` | chaussure de course rétro, [sundar04rajan](https://sketchfab.com/3d-models/shoe-961ccfcafbb24d3792fedfea3ed70fb6) | daim, filet, jersey, lacet, cuir lisse, film brillant, mousse, caoutchouc | filet et cuir de la même couleur, trois tissus clairs, daim et mousse en deux couleurs | 8 |
| `e04_montante_toile` | basket montante en toile, [Kostikkr](https://sketchfab.com/3d-models/converse-all-star-9561813a54464383a6ff3b6717aa1d3c) | toile de coton, gomme, lacet, aluminium, écusson en plastique | tout blanc cassé, gomme et toile aussi en rouge, étoile imprimée, petits oeillets | 5 |
| `e05_metre_ruban` | mètre ruban, [LisaGrint](https://sketchfab.com/3d-models/tape-measure-d1d1c4b27f5c45a29910830e268f7ee2) | caoutchouc, ABS, polycarbonate, ruban laqué, acier | ABS et caoutchouc du même noir, ABS en deux couleurs, pastille et ruban imprimés | 5 |
| `e06_besace` | besace, [Brendan Wood](https://sketchfab.com/3d-models/tweed-messenger-bag-03731f4f6cb64860b1627679d6e8e5e8) | laine, cuir, nylon tissé, vinyle, laiton | tweed à chevrons de deux gris, cuir et nylon du même brun, badges imprimés, petites boucles | 5 |
| `e07_balance` | balance de cuisine, [Kless](https://sketchfab.com/3d-models/metal-kitchen-scale-free-download-fc7516eb93ec4c99a3c155c765d58aef) | émail, inox brossé, laiton, cadran sous plastique | émail en deux couleurs, usé par plaques (0,18 à 0,38), deux métaux, chiffres imprimés | 4 |
| `e08_appareil_photo` | appareil photo, [macriciox](https://sketchfab.com/3d-models/olympus-ep2-digital-camera-63390508795d4250b4d087a5303c7be6) | similicuir, plastique satiné, caoutchouc, verre, aluminium, chrome | quatre noirs séparés par le relief et le brillant, deux métaux gris | 6 |
| `e09_jeep` | jouet en bois, [trinityscsp](https://sketchfab.com/3d-models/old-jeep-wooden-toy-50131b2e3f5a476eaa771c79a0363f60) | bois ciré | une matière en six teintes, veines (0,34 à 0,52), étoile au pochoir | 1 |
| `e10_lampe` | lampe de bureau, [Zilver](https://sketchfab.com/3d-models/bank-desk-lamp-4c119ebcdd9843e7b1f14b6f67ef20d7) | verre opalin, laiton, fonte peinte, ébène | verre vert et blanc, fonte et ébène du même noir, laiton patiné (0,18 à 0,36) | 4 |

K est le nombre de matières. Les frontières suivent les pièces du modèle. La vérité, les poses et le format sont ceux de
dev2 : 8 poses (0, 8, 10, 13, 24, 73, 77, 83), 30 LED, d8, Blender 5.2.6.

## Fabriquer

`scenes_dev3.py` écrit les matières avec les outils de `dev2/scenes_dev2.py`, `fabriquer_dev3.py` appelle ceux de
`dev2/fabriquer.py`. Aucun fichier de dev2 n'a changé. Avec `MATERIALS_SEG_DATA` posée, depuis `methode-affinite-contexte/` :

```
python dev3/exclusions.py --machine ~/s              # aucun modèle déjà utilisé, aucun objet interdit
python dev3/fabriquer_dev3.py preparer               # modèles, scènes, contrôles
bash dev3/rendre_tout.sh                             # sur la carte : rendu, images, masques, vérité, relecture
```

`rendre_tout.sh` suppose le dossier `~/dev3/` de la machine louée : `code/` (banc, dev2, dev3 et les listes d'exclusion),
`env.sh` (chemins) et `racine/`, une racine de données faite de liens vers la calibration de MARTINE, avec les caméras de
`rock` reprises d'une scène finie de dev2. Il saute une pose ou une scène finie, écrit `~/dev3/AVANCEMENT`, et arrête une
scène qui dépasse 10 000 Mio de carte. Les données vont dans `dev3-affinite/`, avec un fichier `FINI` par scène complète.

Échantillons pour les 30 LED : 16 384 pour `e05`, `e07`, `e08` et `e10`, qui ont du métal ou du verre en grand, 8 192 pour
les autres.

Blender 5 fait passer son compositeur par la carte même quand le rendu est au processeur (1,2 Go mesurés). Pour un essai qui
ne doit pas toucher la carte, poser d'abord `bpy.context.scene.render.compositor_device = "CPU"`.

## Contrôles faits avant le rendu

- Modèles : `exclusions.py` compare les identifiants à `dev2`, `verdict*`, `labo/sim2`, `labo/trace`, `banc-synthese`,
  `docs`, et aux listes de la machine (`chaussures*`, `chaussures_vraies/liste.json`, `glb`, `pieces`).
- Chaque matière couvre au moins 0,5 % de l'objet aux poses 0, 24 et 77, mesuré par lancer de rayons (0,89 % au pire, la
  boucle de `e02_bottine`).
- L'objet tient dans le cadre aux 8 poses rendues.
- Aucun coin rendu n'a une normale à plus de 25 degrés de sa face (`accorder`, comme dans dev2).
- Vignettes des poses 0, 24 et 77 de chaque scène, rendues au processeur avec peu d'échantillons, regardées à l'oeil.
- `rendre_tout.sh` essayé en entier au processeur sur une copie de `e10_lampe`, arrêt et reprise compris.

Les chiffres de chaque scène sont dans `verite/controles_dev3.json`.

## Limites

- Les reliefs et les matières restent des modèles : pas de poussière, de rayure franche ni de pli.
- Les tailles sont ramenées à 180 à 235 mm pour tenir dans le cadre, donc les tissus sont un peu gros pour l'objet.
- Les coutures de `e01_basket_basse` font des traits d'un pixel, d'une autre matière que le cuir.
- Le dedans blanc de l'abat-jour de `e10_lampe` ne se voit pas aux poses 0, 24 et 77.
- Le bruit de rendu n'est pas mesuré. Les échantillons suivent ceux des scènes de dev2 qui leur ressemblent.
