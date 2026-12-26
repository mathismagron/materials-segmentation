# D'autres jeux réels que MARTINE

Recherche du 2026-12-26, pour choisir un second jeu réel (P8 de `PROJET.md`). Chaque fait vient de la source liée, ouverte ce
jour-là. Les images des objets cités ont été regardées. Rien n'est encore téléchargé en grand : le groupe choisit d'abord.

Un jeu convient s'il a, pour un même objet, plusieurs vues et plusieurs éclairages, des caméras et des lumières calibrées, un
maillage, une licence qui permet de publier nos annotations, et des objets à **plusieurs matières franches**.

## Classement

| Rang | Jeu | Vues et lumières | Maillage | Licence et annotations | Un seul objet |
|---|---|---|---|---|---|
| 1 | [Bonn, OBJECTS2011](https://cg.cs.uni-bonn.de/btf/OBJECTS2011/README.txt) | 151 caméras sur un dôme (138 à 147 vues utiles), 137 à 142 flashs un par un, photos HDR linéaires. Position des flashs approchée, intensité calibrée | oui, dans le repère des caméras, en cm | recherche seulement, modification et redistribution permises | 144 à 350 Go, mais chaque photo (7,7 Mo) se prend à part, sans compte |
| 2 | [OpenIllumination](https://huggingface.co/datasets/OpenIllumination/OpenIllumination) | 48 vues, 13 motifs de 23 à 142 LED allumées ensemble, JPEG 8 bits. Positions des LED connues, intensité supposée égale | **non**, à reconstruire | CC BY 4.0 | environ 180 Mo utiles, sans compte |
| 3 | [LUCES-MV](https://arxiv.org/abs/2412.16737) | 12 vues, 15 LED proches calibrées comme celles de MARTINE | oui | recherche non commerciale, publication d'annotations pas clairement permise | non vérifié |
| 4 | [OpenSubstance](https://opensubstance.github.io/) | 270 vues, 36 petites sources par vue. Positions calibrées, intensités non trouvées | oui, scan, pour environ 140 objets sur 187 | **redistribution interdite**, accès sur demande pour chaque partie | 20 à 107 Go parmi les objets regardés |
| 5 | [OLATverse](https://github.com/xilongzhou/OLATverse) | 35 vues, 331 lampes une par une, images sRGB. Pas d'intensité calibrée | non, sauf 42 objets reconstruits | **redistribution interdite, dérivés compris**, compte et demande d'accès | non, archives d'environ 70 objets |

- Écartés : [ReNe](https://github.com/eyecan-ai/rene) (vues de face seulement, ni maillage ni licence pour les images),
  DiLiGenT-MV (bonne calibration, mais cinq figurines d'une seule matière), Stanford-ORB, Objects With Lighting, DTU et Skoltech3D
  (lumières non calibrées une à une, ou trop peu d'éclairages).
- LUCES-MV et les jeux écartés n'ont eu qu'un premier examen, sans la vérification à la source des quatre autres.

## Objets proposés

| Objet | Jeu | Matières vues sur les photos | Risque |
|---|---|---|---|
| **Buddha** | Bonn | feuille d'or, peinture rouge | usures : le rouge perce sous l'or par endroits. La couleur suit la matière |
| **Minotaur** | Bonn | bronze à patine verte, bronze nu, socle en marbre | la patine passe au bronze nu en dégradé : une zone incertaine toute trouvée |
| **obj_12_bag** | OpenIllumination | cuir ou similicuir lisse, anneaux et fermeture en métal doré | pièces de métal petites |
| **obj_28_metal_bucket** | OpenIllumination | tôle peinte à décor imprimé, tôle nue à l'intérieur, poignée en bois | décor collé ou peint |
| **obj_14_red_bucket** | OpenIllumination | métal laqué rouge, fruits en plastique vert, bande noire | matière des fruits supposée |

**Avis d'un membre du groupe le 2026-12-26 :** OpenIllumination est écarté, faute de maillage. Bonn est retenu si ses objets
conviennent, pour vérifier qu'une méthode marche sur un autre dispositif.

**Recommandation :** Buddha puis Minotaur. Ce sont les seuls à remplir toutes les conditions, avec de vraies photos linéaires, une
lumière à la fois et un maillage aligné. Prendre 30 vues et 30 flashs d'un objet ferait environ 7 Go.

L'atelier d'annotation lit un objet d'un autre jeu par un fichier `objet.json` (`docs/annotation.md`). Il restera à écrire le petit
convertisseur de chaque jeu.
