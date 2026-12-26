# Lot de développement `dev2-affinite` : scènes `d01` à `d12`

Scènes de synthèse réalistes, tirées de vrais modèles 3D et rendues au dispositif de MARTINE, 24 poses et 30 LED, en d8.
C'est un **lot de développement** : on peut le regarder et le noter autant qu'on veut, mais pas s'entraîner dessus. Les
modèles d'Objaverse de la table plus bas sont donc à exclure de tout entraînement. Version 2, du 2026-12-25.

## Contenu

| Archive | Contenu |
|---|---|
| `commun.tar` | calibration des LED, exclusions propres à ce lot, sources |
| `<scene>/d8.tar` | images HDR (24 poses, 30 LED et une image noire), masques, caméras, maillage. Aucune étiquette de matière |
| `<scene>/verite.tar` | **la réponse** : matières par pixel, par face et par point, albédo, rugosité, normales, profondeur |

`empreintes.sha256` donne la somme SHA-256 de chaque archive. Les chemins partent du dossier du jeu : extraire les archives
dans `MATERIALS_SEG_DATA/dev2-affinite/`. Le paquet `donnees/` ne connaît pas encore ce lot.

| Scène | Objet | Matières | Ce qu'elle teste | K |
|---|---|---|---|---|
| `d01_masque` | masque de bois | bois ciré | veines qui changent la teinte et la rugosité | 1 |
| `d02_theiere` | théière | porcelaine émaillée | décor imprimé, émail usé par plaques | 1 |
| `d03_perceuse` | perceuse | plastique satiné, caoutchouc, acier, titane doré | un plastique en six couleurs, deux matières du même noir | 4 |
| `d04_sac` | sac à dos | cuir grainé, nylon tissé, doré poli | petits clous épars, cuir en deux couleurs | 3 |
| `d05_bouilloire` | bouilloire | laque vernie, acier brossé, plastique mat, caoutchouc, plastique dépoli | trois noirs voisins, joint fin | 5 |
| `d06_lanterne` | lanterne | émail peint, nickel, cuivre martelé, laiton, verre opalin, cuir, caoutchouc | trois métaux, cadres fins | 7 |
| `d07_montre` | montre de gousset | or usé, acier, acier bleui, émail | aiguilles fines, heures imprimées | 4 |
| `d08_tambour` | tambour | bois laqué, bois brut, peau tendue, fer noirci, laiton | deux bois séparés par la laque | 5 |
| `d09_radio` | radio | noyer ciré, tissu, laiton poli, plastique brillant, plastique satiné | deux plastiques du même ivoire | 5 |
| `d10_manette` | manette | plastique grainé, plastique lisse | deux couleurs et deux matières qui se croisent | 2 |
| `d12_jarre` | jarre fabriquée par le code | terre polie, terre mate, terre brute | même noir, rugosités proches | 3 |

K est le nombre de matières de la scène. Une pose peut ne pas les montrer toutes. Le numéro `d11` manque : la scène existe,
mais la licence de son modèle est en cours de vérification.

## Les 24 poses

Numéros des poses de MARTINE. Les huit premières sont celles du lot `verdict-affinite` : 0, 8, 10, 13, 24, 73, 77 et 83. Les
seize autres ont été fixées avant leur rendu, sans regarder de score : 2, 20, 26, 28, 35, 38, 42, 43, 52, 55, 58, 60, 61, 67,
69 et 76. Règle : partir des huit premières et ajouter à chaque fois la pose la plus éloignée, en angle, de toutes les poses
déjà prises. Toute pose de MARTINE est alors à 17 degrés au plus d'une pose rendue. Les poses de référence pour noter sont 0,
24 et 77.

`mvps/d8/sfm.json` décrit les 84 poses de MARTINE. Seules les 24 poses ci-dessus ont des images. Les notes déjà faites à 8
poses n'ont lu que les huit premières.

## Vérité et rendu

- Deux points sont du même matériau s'ils réagissent de la même façon à l'éclairage, quelle que soit leur couleur. Les
  frontières suivent les pièces du modèle, donc les arêtes du maillage. Les couleurs et les matières d'origine des modèles ne
  servent pas.
- Le relief fin (cuir, toile, martelage) est un vrai déplacement, absent du maillage donné (`gt/gt.ply`). Le maillage exact
  est dans `verite.tar`.
- Les normales écrites par les auteurs des modèles sont remises d'accord avec la forme quand elles s'en écartent de plus de
  25 degrés.
- Rendu avec Blender 5.2.6 (Cycles), un seul rendu pour les 30 LED, 4 096 à 32 768 échantillons selon la scène.
  `verite/scene.json` donne les réglages. Exception : les huit premières poses de `d01_masque` sont rendues une LED à la fois,
  2 048 échantillons au plus par LED, et c'est ce réglage que donne son fichier. Ses seize autres poses ont 8 192
  échantillons pour les 30 LED.
- Bruit de capteur de MARTINE ajouté. Le bruit de rendu reste sous lui en médiane sur chaque scène, mais le dépasse par
  endroits sur certains métaux et sur la peau du tambour. Les rendus bruts ne sont pas publiés.

## Origine et licences

Le lot est sous licence CC BY 4.0. Les modèles viennent d'Objaverse 1.0 (https://objaverse.allenai.org). Auteurs, pages et
licences relus sur Sketchfab le 2026-12-25 : tous sont sous
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), qui permet la republication avec attribution.

| Scène | Modèle et page | Auteur | Licence |
|---|---|---|---|
| `d01_masque` | [Máscara Danza de los Viejitos](https://sketchfab.com/3d-models/mascara-danza-de-los-viejitos-e3f411a7470a4ae4af6b6279bba85463) | luis.rod.ag | CC BY 4.0 |
| `d02_theiere` | [9f1c35080efa66f5194a844473bacf99c59e839a](https://sketchfab.com/3d-models/9f1c35080efa66f5194a844473bacf99c59e839a-eead548258ef4a149d486c810a0a8885) | newfields-3dprinting | CC BY 4.0 |
| `d03_perceuse` | [Electric Drill](https://sketchfab.com/3d-models/electric-drill-3a39f00e440148efb8b8d08730758ab1) | K Wang | CC BY 4.0 |
| `d04_sac` | [abbey_backpack](https://sketchfab.com/3d-models/abbey-backpack-5cd13916f89e4552a25efa27e03170b7) | suningDEMO | CC BY 4.0 |
| `d05_bouilloire` | [Teapot](https://sketchfab.com/3d-models/teapot-46617e30864a45eba268c756cf53c52f) | 19brian16 | CC BY 4.0 |
| `d06_lanterne` | [CGT 116 - Final Lamp Render](https://sketchfab.com/3d-models/cgt-116-final-lamp-render-53992e31e2ad46faa881b6c1490d8f1d) | emjen17 | CC BY 4.0 |
| `d07_montre` | [Pocket Watch](https://sketchfab.com/3d-models/pocket-watch-acb7d4569b52426a8f0cd9266814ae9c) | Smoggybeard | CC BY 4.0 |
| `d08_tambour` | [Drum](https://sketchfab.com/3d-models/drum-b8b2168c2ec24e28b588657580faba2a) | tsutomu.saito | CC BY 4.0 |
| `d09_radio` | [Vintage Graetz Radio](https://sketchfab.com/3d-models/vintage-graetz-radio-296893c411fe46dcac6df974b6093161) | nsadoun | CC BY 4.0 |
| `d10_manette` | [Competition Pro Joystick](https://sketchfab.com/3d-models/competition-pro-joystick-8ba0d24f3a1d43ffa5410d45406dea57) | contraryk | CC BY 4.0 |

**Modifications** : matières, couleurs et textures d'origine remplacées, quelques pièces retirées (verre de la montre, logo du
sac, grille de la radio), modèles mis à l'échelle, maillages affinés, relief ajouté et normales corrigées. Les auteurs des
modèles n'ont ni produit ni validé ce lot.

Le grain des cuirs vient de la carte de hauteur « Leather026 » d'[ambientCG](https://ambientcg.com/a/Leather026) (CC0). La
calibration des LED, les caméras, les exclusions et le maillage `rock` viennent de MARTINE, sous CC BY 4.0, avec
l'attribution donnée dans la fiche principale du dépôt.

Code des scènes : `methode-affinite-contexte/dev2/`, sur la branche `methode/affinite-contexte` du
[dépôt de code](https://github.com/mathismagron/materials-segmentation).
