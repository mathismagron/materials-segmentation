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
conviennent, pour vérifier qu'une méthode marche sur un autre dispositif. Remplacé le 2026-12-30 pour OpenIllumination : nous avons reconstruit
des maillages, et ses photos sous une lampe à la fois sont utilisables (plus bas).

**Choisis le 2026-12-26 : Minotaur, puis Buddha.** Ce sont les seuls à remplir toutes les conditions, avec de vraies photos
linéaires, une lumière à la fois et un maillage aligné. Minotaur passe en premier, car il a le plus de matières.

### Tous les objets de Bonn, d'après leurs fiches (relevé le 2026-12-26)

| Objet | Matières déclarées par les auteurs | Vraies photos |
|---|---|---|
| Minotaur | bronze, peinture verte, marbre | oui, 6,3 Go pour 30 vues et 30 flashs |
| Buddha | peinture rouge, feuille d'or, bois | oui, 7,4 Go pour 15 vues et 28 flashs |
| Donkey, Samurai | laiton seul, terre cuite noire seule | oui |
| Moulage, Moulage2 | cire, peinture, bois laqué, tissu, papier | **non** |
| Shoe | tissu synthétique, caoutchouc, plastique | **non** |
| les 9 autres de 2012 | une seule matière, ou des aliments | **non** |

Les objets de 2012 ne sont donnés que par une apparence mesurée puis compressée (BTF), posée sur le maillage. On pourrait en
calculer des images sous n'importe quelle lampe, mais ce ne seraient pas des photos : elles ne prouveraient rien sur le réel.

## Minotaur et Buddha, téléchargés le 2026-12-26

```
uv run python -m donnees.bonn2011 Minotaur --vues 30 --flashs 30
uv run python -m donnees.bonn2011 Buddha
```

| | Minotaur | Buddha |
|---|---|---|
| Vues et flashs par vue | 30 et 30 | 15 et 28 |
| Lu sur le serveur, gardé sur le disque | 6,3 Go, 0,6 Go | 7,4 Go, 0,7 Go |
| Surface vue | 99,6 % | 99,1 % |
| Taille d'un pixel sur l'objet | 0,19 mm | 0,19 mm |

- Les vues sont choisies pour couvrir la surface, les flashs pour bien entourer l'axe de chaque vue, à moins de 80 degrés. Les
  appareils que les auteurs disent mal calibrés sont écartés. `--plan` dit ce qui serait pris, sans rien télécharger. Une
  commande interrompue reprend où elle en était.
- Chaque photo est réduite de moitié (2 000 × 1 500) et recadrée sur l'objet. L'original n'est pas gardé.
- Rangé sous `MATERIALS_SEG_DATA/bonn2011/<objet>/`, avec un `objet.json` que lit l'atelier. Il donne aussi la position de chaque
  flash dans le repère du maillage, en mm (`lumieres`), et la distance où un diffuseur blanc vaut 1 (`distance_reference`).
- **Recalage.** La calibration des auteurs est fausse de 0,1 à 1,3 pixel selon l'appareil. `python -m donnees.recalage <objet>` compare
  chaque photo aux couleurs que les autres poses donnent à la surface, et corrige le centre optique dans `objet.json` (l'original reste
  dans `objet_origine.json`). Fait le 2026-12-26 sur les deux objets.
- Limites : le masque est la silhouette du maillage, la profondeur du flash (2,5 cm devant l'appareil) n'est qu'une estimation
  des auteurs, et les flashs ne sont pas les mêmes d'une vue à l'autre. Au fond du creux de la tête de Minotaur, les triangles
  du maillage sont environ six fois plus grands qu'ailleurs.

Les deux sont annotés, relus et validés (`docs/annotation.md`), et leurs labels publiés (`docs/donnees-partagees.md`). `assurer bonn2011
minotaur` prend les labels et la calibration recalée sur notre dépôt. Relancer ensuite la commande de téléchargement ci-dessus prend les
photos sans toucher à cette calibration.

L'atelier d'annotation lit un objet d'un autre jeu par un fichier `objet.json` (`docs/annotation.md`). Le convertisseur de Bonn est
`donnees/donnees/bonn2011.py`. Un autre jeu demanderait le sien.

## OpenIllumination, photos sous une lampe à la fois (2026-12-30)

Le jeu contient aussi, pour 20 objets, des photos sous une seule lampe à la fois (`OLAT/`) : 22 vues, 142 lampes, JPEG 8 bits linéaires, CC BY 4.0.
Le classement plus haut ne parlait que de ses motifs de plusieurs lampes. Choix d'un membre du groupe : cinq objets servent
de nouveaux juges, parce que nos méthodes ont trop servi sur les mêmes objets annotés.

| Rôle | Objets |
|---|---|
| Développement | `obj_13_mushroom` (champignon), `obj_05_hedgehog` (hérisson), `obj_04_dolphin` (une baleine, malgré son nom) |
| **Preuve**, lue une seule fois, quand la chaîne sera figée | `obj_16_friends_cup`, `obj_18_fabric_hat` |

```
uv run python -m donnees.openillumination obj_13_mushroom
uv run python -m donnees.recalage obj_13_mushroom --jeu openillumination --teinte --flou 2.5 --portee 8 --passages 2
```

- **Ce qui est pris :** les 22 vues sous 30 lampes bien réparties, environ 180 Mo par objet. Une photo est recadrée sur l'objet, puis réduite pour qu'il tienne dans
  1 200 pixels : 0,2 mm par pixel, 0,1 mm pour le hérisson. Ce sont les mêmes vues, lampes, cadres et pixels que la commande `libre` de
  `methode-affinite-contexte/labo/reel/openillum.py`, dont la lecture est reprise.
- **Ce que le jeu ne dit pas,** et que `donnees/donnees/calibration/openillumination.json` corrige : le point principal de chaque caméra, le repère des lampes, l'intensité de
  chacune. Mesures du groupe, sans aucun réseau.
- **Maillages :** les nôtres, reconstruits par RNb-NeuS2 à partir des photos (`openillumination-rnbneus2/maillages/` du dépôt Hugging Face). Ce ne sont pas des scans. Le dessous,
  caché par le support, est inventé, et le relief des tissus est aplati. Chaque face est coupée en seize pour l'annotation, sans changer la forme : une face d'origine fait
  environ 1 mm.
- **Recalage nécessaire :** selon la caméra, les photos étaient décalées de 0 à 5 pixels par rapport au maillage, surtout les vues A1, A2, A6, D5 et D6. Sur un tissu, la comparaison
  ordinaire répond zéro partout, car les fibres la brouillent. L'option `--teinte` ne compare que la couleur.
- **Recalage local**, pour un objet à sillons ou à plis fins : `recalage obj_04_dolphin --jeu openillumination --local` écrit `deformation.npz`, un petit décalage par endroit de chaque
  photo. Il est publié avec la calibration, et toute lecture de l'objet par ce paquet en tient compte. Quand deux photos se contredisent, elles se partagent l'écart : ce fichier les met
  d'accord entre elles, il ne corrige pas la forme du maillage.
- **Lampes tout autour de l'objet :** la moitié d'entre elles laisse dans l'ombre ce que voit une caméra. La vue « sans reflets » de l'atelier prend donc le 80e centile des
  lampes, pas la médiane (`centile_sans_reflets` dans `objet.json`).

Annotation : `docs/annotation.md`. Publication : `docs/donnees-partagees.md`.
