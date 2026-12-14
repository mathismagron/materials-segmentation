# Pré-annotations de `sneakers`

Cette fiche complète [le guide de l’annotation](../docs/annotation.md) sur `feat/donnees-partagees`.

## V3 du 2026-12-14, reprise après correction manuelle de la pose 8

Le brouillon courant est `preannotation_v3`. Sa copie de travail `relecture_v3` contient les 84
poses d4. Les cartes de retouches de cette copie commencent à zéro. Les anciens brouillons,
les relectures et la peinture manuelle de départ sont conservés séparément. Rien n'est publié.

Depuis `donnees/`, avec `MATERIALS_SEG_DATA` défini, la première commande reconstruit le brouillon
et initialise les poses encore absentes de la copie de travail. Remplacer `alice` par le nom de
l'annotation manuelle locale. Il faut le scan MARTINE 4.0, les images d4, la V2, la légende de
18 entrées et les deux cartes d'origine `pose_08.png` et `pose_08_touche.png`. La seconde commande
ouvre les principales vues de contrôle dans l'atelier.

```
uv run python -m donnees.reprise_sneakers alice
uv run python -m donnees peindre sneakers relecture_v3 --depuis preannotation_v3 --tier d4 --poses 8 24 34 63 68 20 0 44 56 72
```

### Choix et contrôles du 2026-12-14

- Cette relecture remplace la séparation proposée en V2 pour le tissu du talon (5) et la maille
  ajourée (11). Il ne restait que 9 et 10 pixels de ces classes en pose 8, tous sans retouche.
  Les deux rejoignent la maille 1. Les indices restent réservés. La légende manuelle distingue
  les bandes noires (16), la feutrine (17) et le marquage de la languette (18).
- Les retouches guident le transfert sur les faces visibles de la pose 8. La profondeur évite de
  peindre à travers une pièce. Les profils 0, 34 et 44, le laçage en 24 et le revers en 63 précisent
  les limites cachées. Les inserts brillants sont assimilés à la coque (12), une hypothèse.
  Le lissage suit les arêtes du maillage. Deux îlots de maille entourés de doublure au revers
  de la languette ont rejoint la doublure. Le lettrage est reposé après le lissage. On compte six
  lettres sur le flanc, quatre au talon et dix éléments du marquage de la languette extrait en pose 20.
- Les 28 020 517 faces portent une des 16 matières actives. Les 86 composantes connexes par arête
  comptent au moins 339 faces chacune. Les 84 cartes couvrent exactement les masques d4.
  Sur 40 920 330 pixels d'objet cumulés, 1 893 696 (4,63 %) n'ont pas de face avant exploitable.
  Les cartes `complements/d4/` les signalent. Ces pixels sont estimés en image sans modifier le
  maillage. Le nettoyage de projection a aussi changé 12 534 pixels avec une face exploitable.
- Sur les 292 161 pixels retouchés de la pose 8, la projection V2 en retrouve 112 225 et la carte
  V3 en retrouve 289 454 (99,07 %). Sur toute la pose annotée, la V3 en retrouve 623 948 sur
  631 671 (98,78 %). La pose 8 a servi à la construction. Ces taux ne mesurent pas la précision
  sur les autres vues.
- Restent incertains le bord de la feutrine aux derniers œillets, le repli de la languette et les
  extrémités des lacets à l'intérieur. Le scan ne permet pas de vérifier le dessous de la semelle.
  Les tests synthétiques de `tests/test_reprise_sneakers.py` se lancent avec `uv run pytest`.

## Historique de la V2 du 2026-12-14

Pour la relecture, utiliser `preannotation_v2` et une
nouvelle copie `relecture_v2`. La première version et ses corrections restent à part. Depuis `donnees/`,
avec `MATERIALS_SEG_DATA` défini, la première commande régénère le brouillon 3D avec les images d4 et le maillage original de MARTINE 4.0.
La seconde ouvre les projections dans napari, en conservant les poses déjà corrigées dans `relecture_v2`.

```
uv run python -m donnees.chaussure
uv run --extra peinture python -m donnees annoter sneakers relecture_v2 --tier d4 --poses 0 3 63 64 24 44 8 20 34 52 56 60 68 --depuis-3d preannotation_v2
```

### Choix et vérifications de la V2

- Les hypothèses 1 à 10 gardent leur numéro. On distingue en plus la maille ajourée de la pointe (11),
  la coque du talon (12), les étiquettes tissées (13), Reebok sur le flanc (14, poses 0 et 3) et NANO
  au talon (15, poses 63 et 64). Ces deux marquages sont isolés à la demande du relecteur pour vérifier
  leur relief et leurs reflets. Le tracé suit le sillon du O, même là où la finition est usée.
  L'impression de la languette et les motifs noirs de la bande gaufrée restent avec leur support.
- Les tracés de `donnees/chaussure.py` suivent les coutures dans le repère du scan, avec un profil par
  côté et des cartes pour le laçage et la pointe. La pose 44 précise le retour des lacets dans les œillets.
  Les limites en profondeur évitent de reporter la languette sur le fond, notamment en poses 47 et 60.
  `donnees/peau.py` lisse entre triangles partageant une arête. Les lettres sont posées après le lissage.
- Sur 28 020 517 faces étiquetées, le nombre de composantes par arête et par matière de moins de 400 faces
  passe de 1 020 à 0, dont 202 triangles seuls au départ. Le contrôle final exige six composantes pour
  Reebok et quatre pour NANO. Sur ce scan, la plus petite région mesure 1 165 faces. Ces chiffres mesurent
  la continuité. La justesse des 15 hypothèses reste à vérifier.
- Contrôle visuel sur 33 poses d4, de 0 à 80 par pas de 4 et sur 3, 9, 19, 25, 34, 39, 47, 57, 61, 63, 65 et 81.
  L'intérieur manque en partie dans le scan. Pour ce brouillon, `ignorer_dos` écarte aussi les rayons qui
  touchent le dos d'une face. Ces zones restent non peintes dans napari et apparaissent en magenta dans
  `controle`. La projection de publication n'a pas changé. Vérifier la doublure, le revers de la languette,
  les œillets et le dessous de la semelle avant de décider des regroupements. Le brouillon reste à relire.

Les tests de `tests/test_chaussure.py` se lancent avec `uv run pytest`. Ils utilisent des exemples synthétiques.
