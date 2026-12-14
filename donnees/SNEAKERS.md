# Seconde pré-annotation de `sneakers` du 2026-12-14

Cette fiche complète [le guide de l’annotation](../docs/annotation.md) sur `feat/donnees-partagees`.
Pour la relecture, utiliser `preannotation_v2` et une
nouvelle copie `relecture_v2`. La première version et ses corrections restent à part. Depuis `donnees/`,
avec `MATERIALS_SEG_DATA` défini, la première commande régénère le brouillon 3D avec les images d4 et le maillage original de MARTINE 4.0.
La seconde ouvre les projections dans napari, en conservant les poses déjà corrigées dans `relecture_v2`.

```
uv run python -m donnees.chaussure
uv run --extra peinture python -m donnees annoter sneakers relecture_v2 --tier d4 --poses 0 3 63 64 24 44 8 20 34 52 56 60 68 --depuis-3d preannotation_v2
```

## Choix et vérifications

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
