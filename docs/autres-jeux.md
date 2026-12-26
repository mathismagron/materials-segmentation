# D'autres jeux réels que MARTINE

Recherche du 2026-12-26, pour choisir un second jeu réel (P8 de `PROJET.md`). Chaque fait vient de la source liée, ouverte ce
jour-là. Les images des objets cités ont été regardées. Rien n'est encore téléchargé en grand : le groupe choisit d'abord.

Un jeu convient s'il a, pour un même objet, plusieurs vues et plusieurs éclairages, des caméras et des lumières calibrées, un
maillage, une licence qui permet de publier nos annotations, et des objets à **plusieurs matières franches**.

## Classement

| Rang | Jeu | Vues et lumières | Maillage | Licence et annotations | Un seul objet |
|---|---|---|---|---|---|
| 1 | [Bonn, OBJECTS2011](https://cg.cs.uni-bonn.de/btf/OBJECTS2011/README.txt) | 151 caméras sur un dôme (138 à 147 vues utiles), 137 à 142 flashs un par un, photos HDR linéaires. Position des flashs approchée, intensité calibrée | oui, dans le repère des caméras, en cm | recherche seulement, modification et redistribution permises | 144 à 350 Go, mais chaque photo (7,7 Mo pour Minotaur, 16,7 Mo pour Buddha) se prend à part, sans compte |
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
lumière à la fois et un maillage aligné. Prendre 30 vues et 30 flashs ferait environ 7 Go pour Minotaur et 15 Go pour Buddha.

### Tous les objets de Bonn, d'après leurs fiches (relevé le 2026-12-26)

| Objet | Matières déclarées par les auteurs | Vraies photos |
|---|---|---|
| Minotaur | bronze, peinture verte, marbre | oui, 2,9 Go pour 15 vues et 28 flashs |
| Buddha | peinture rouge, feuille d'or, bois | oui, 7,4 Go pour 15 vues et 28 flashs |
| Donkey, Samurai | laiton seul, terre cuite noire seule | oui |
| Moulage, Moulage2 | cire, peinture, bois laqué, tissu, papier | **non** |
| Shoe | tissu synthétique, caoutchouc, plastique | **non** |
| les 9 autres de 2012 | une seule matière, ou des aliments | **non** |

Les objets de 2012 ne sont donnés que par une apparence mesurée puis compressée (BTF), posée sur le maillage. On pourrait en
calculer des images sous n'importe quelle lampe, mais ce ne seraient pas des photos : elles ne prouveraient rien sur le réel.

Vu sur quatre photos de Minotaur, le maillage étant aligné : le marbre a des veines blanches et noires, donc une seule matière
en deux couleurs, un bon test de P1. Le vert s'use en dégradé jusqu'au bronze nu, aux cornes, aux oreilles et au museau.

## Buddha, choisi le 2026-12-26

```
uv run python -m donnees.bonn2011 Buddha --plan
uv run python -m donnees.bonn2011 Buddha
```

- 15 vues, 28 flashs par vue, soit 7,4 Go lus. Les vues sont choisies pour couvrir la surface (99,1 % vue), les flashs pour bien
  entourer l'axe de chaque vue, à moins de 80 degrés. Les appareils que les auteurs disent mal calibrés sont écartés.
- Chaque photo est réduite de moitié (2 000 × 1 500) et recadrée sur l'objet. Un pixel fait environ 0,17 mm. L'original n'est pas
  gardé.
- Rangé sous `MATERIALS_SEG_DATA/bonn2011/buddha/`, avec un `objet.json` que lit l'atelier. Il donne aussi la position de chaque
  flash dans le repère du maillage, en mm (`lumieres`).
- Silhouette du maillage comparée aux photos sur deux vues : juste au pixel près.
- Limites : le masque est la silhouette du maillage, la profondeur du flash (2,5 cm devant l'appareil) n'est qu'une estimation des auteurs, et
  les flashs ne sont pas les mêmes d'une vue à l'autre.

L'atelier d'annotation lit un objet d'un autre jeu par un fichier `objet.json` (`docs/annotation.md`). Le convertisseur de Bonn est
`donnees/donnees/bonn2011.py`. Un autre jeu demanderait le sien.
