# OLATverse, prêt pour le jour où il arrive

Écrit le 2027-01-01, **avant d'avoir vu un seul fichier du jeu**. Code : `labo/reel/olatverse.py`, testé sur un faux objet seulement (`tests/test_olatverse.py`).
But : de vraies chaussures sous des lampes connues, d'abord pour juger la chaîne.

**Données privées.** La licence interdit toute redistribution, totale ou partielle, dérivés compris. Donc ni Hugging Face (même privé), ni page partagée, ni capture, ni maillage, ni étiquettes, ni figure dans le dépôt. Le code refuse d'écrire dans un dépôt git.

## Ce qu'on sait, et d'où

| Fait | Source |
|---|---|
| 767 objets en 11 archives d'environ 70, et 42 objets de validation à part. Accès par compte, adresse d'établissement exigée, usage académique non commercial | [dépôt public](https://github.com/xilongzhou/OLATverse), [page d'inscription](https://gvv-assets.mpi-inf.mpg.de/OLATverse/?page_id=12) |
| 35 caméras fixes, 331 lampes une par une, 1 500 x 2 844 pixels, 363 photos par caméra. Cinq caméras ont un filtre polarisant | dépôt public |
| Photos **AVIF, 8 bits, sRGB, éclaircies deux fois** : tout ce qui dépasse la moitié du blanc du capteur est coupé. Fond effacé. Les EXR linéaires de quelques objets se demandent aux auteurs | dépôt public |
| Lampes sur une sphère de 1,71 m de rayon, positions données en mètres, **intensités jamais mesurées** (1 partout). 21 lampes, sur une trappe, ont une position que le code des auteurs déconseille | `shared/all_lights.json`, `relighting/utils/metadata_readers.py` |
| Fournis : K et pose de chaque caméra, masques, normales et albédo approchés. **Maillage seulement pour la validation**, par photogrammétrie. Aucun scan | dépôt public, [article](https://arxiv.org/abs/2511.02483) |
| Calibration faite sur des objets repères toutes les 20 à 30 prises, photos redressées | article |
| **22 chaussures** : 15 fermées, 1 claquette, 6 pantoufles ou sabots, avec leur vignette | `assets/preview.xlsx` |

Les photos publiées sont verdâtres : le blanc n'est pas neutre, il faut le mesurer.

**Ce qu'on suppose, et que `inspecter` vérifie** : poses de la caméra au monde en convention OpenGL (celle de [GS3](https://github.com/gsrelight/gs-relight), dont viennent les noms des champs), K pour l'image 1 500 x 2 844, mètres partout, maillage dans le repère des caméras, objet immobile, réponse linéaire une fois le sRGB défait. Chaque supposition est une ligne en tête du code.
**Ce qu'on ignore** : la taille des archives, le nom exact des fichiers de `model/`, la liste des 42, la précision de la calibration, et si la mise au point refaite à chaque séance change le K donné.

## Demander quoi

L'accès se demande par le formulaire du jeu (nom, page personnelle, établissement, encadrant, usage prévu). Ce serait bien de poser en même temps ces questions :

1. Les **EXR linéaires** des chaussures, au moins C115, C232 et C119 : c'est la plus grosse limite du jeu pour nous, et le dépôt invite à les demander.
2. Une mesure de l'intensité des lampes, ou une photo de mire grise ou de couleurs.
3. Ce que la licence permet : une figure dans un rapport d'étudiants, des scores publiés, des poids appris sur ces photos, l'usage par les autres membres du groupe, le calcul sur une machine louée. **Sans réponse, rien de tout cela sauf les scores.**

## Le jour de l'arrivée

Depuis `methode-affinite-contexte/`, avec `MATERIALS_SEG_DATA` et `PYTHONPATH=.:../donnees`. Sur une machine x86 pour la suite complète (embreex manque sur le VPS).

```bash
D=$MATERIALS_SEG_DATA/olatverse; mkdir -p $D/brut $D/maillages
git clone --depth 1 https://github.com/xilongzhou/OLATverse /tmp/ov && cp -r /tmp/ov/shared $D/
# 1. Télécharger l'archive 1 depuis le site, puis n'extraire que l'utile : dix chaussures et l'objet blanc
tar xzf OLATverse_Tr0001-0070.tar.gz -C $D/brut --wildcards '*data-040325-C028/*' '*data-040325-C115/*' '*data-040325-C119/*'
# 2. Inspecter. Un « NON » : lire la ligne, corriger la table en tête du code, recommencer. Ne rien convertir avant
python -m labo.reel.olatverse inspecter data-040325-C028
python -m labo.reel.olatverse etalonner data-040325-C028     # le blanc. data-040425-C220 (archive 2) est mieux, plus rond
python -m labo.reel.olatverse inspecter data-040325-C115
# 3. Maillage, avec la recette d'OpenIllumination
o=data-040325-C115; python -m labo.reel.olatverse preparer_maillage $o
(cd ~/rnb/RNb-NeuS2 && .venv/bin/python run_pipeline.py --input $D/rnb/$o --testbed build/testbed --output ~/rnb/out/$o --has-albedo --mesh-resolution 512)
python -m labo.reel.openillum exporter ~/rnb/out/$o/mesh.obj $D/maillages/$o.ply
# 4. Convertir, contrôler, regarder la planche
python -m labo.reel.olatverse convertir $o && python -m labo.reel.olatverse controler $o --planche ~/planche_$o.png
# 5. Lire, avec les variables de RELAIS.md. G4 demande les pièces de G
l=olatverse:d8:$(seq -s, 0 29):$o
GARDER=pieces bash labo/reel/chaine.sh $o labo/reel/chaine_G.env $l && bash labo/reel/chaine.sh $o labo/reel/chaine_G4.env $l
```

- `convertir` garde les 30 caméras sans filtre (`--vues 22` pour aller plus vite) et 30 lampes par vue, **étalées** à moins de 60 degrés de la caméra. Les 30 plus proches se tasseraient à moins de 35 degrés.
- `controler` refuse un maillage à moins de 0,95 d'IoU ou à plus de 15 degrés de nos normales. C'est lui qui dit si le maillage des auteurs suffit.
- Le dessous de la chaussure est en partie caché par le support : le maillage y est inventé, à mettre hors de la note.

| Quoi | Estimation | D'où vient le chiffre |
|---|---|---|
| Un objet téléchargé | 0,5 à 0,9 Go | 12 705 photos, 37 à 68 Ko pour une photo imitée, encodée ici en AVIF 75 et 90. Réglage des auteurs inconnu |
| Une archive | 35 à 60 Go | 70 fois cela. **Trop pour le VPS (34 Go libres)** : extraire sur une autre machine ou à la volée |
| Un objet converti | environ 1,3 Go | 2,4 octets par pixel sur `obj_09_ball`, 900 photos de 1 070 x 550 |
| Inspecter, étalonner | 2 et 10 min sur deux coeurs | 0,03 s par photo lue, mesuré. Le reste est supposé |
| Maillage | 10 min de L40S | 14 objets en deux heures (E119) |
| Lecture par la chaîne | 10 à 20 min de L40S | 5 à 10 min pour 8 à 22 vues (`RELAIS.md`), allongé pour 30 |

## Quelles chaussures d'abord

Choisies sur les vignettes de 200 pixels, donc à confirmer sur les vraies photos. L'archive est déduite du rang dans le tableur. Noms : `data-<date>-<numéro>`.

| Ordre | Chaussure | Archive | Pourquoi |
|---|---|---|---|
| 1 | 040325-C115, basket crème, marque non lue | 1 | cuir lisse, daim, tissu et lacets presque de la même couleur : la couleur y échoue |
| 2 | 040425-C232, botte Timberland | 2 et sans doute validation | nubuck et cuir lisse, oeillets de métal, semelle. Montrée parmi les objets de validation, donc sans doute avec un maillage |
| 3 | 040325-C119, Nike à maille chinée | 1 | une même maille noire et blanche, et des plastiques noirs à côté |
| 4 | 040325-C121, Nike rouge et bordeaux | 1 | sans doute la même maille en deux couleurs |
| 5 | 072125-C063, sabot en deux verts | 10 | sans doute une même mousse en deux couleurs, facile à annoter : bon témoin |

- **Règle Reebok.** Aucune ne porte cette marque de façon lisible. Lues : La Sportiva, Nike (5), Lowa, Timberland, adidas, Converse (2). **Sans marque lisible : C115, C131, C133, 042525-C370, 042525-C427 et les pantoufles. Les regarder avant tout apprentissage**, surtout C115 et C131, et les en exclure au moindre doute.
- À éviter au début : semelles ou crampons translucides (C129), fourrure (042525-C370), claquettes d'une seule matière.

## Garder une moitié scellée

- **Proposition, à valider avant la première carte** : 11 chaussures sur 22, liste `SCELLEES` du code. C117, C123, C125, C131 (040325), C390, C392, C394 (040625), C427 (042525), et trois pantoufles. Les deux Converse, même modèle en deux couleurs, sont du même côté.
- Elles vont dans `olatverse_scelle/`, et seulement avec `--preuve`. Aucune carte, aucun réglage, aucun apprentissage dessus avant la preuve. Seules leurs vignettes ont été vues.
- Inspection, maillage et annotation peuvent se faire avant, par quelqu'un qui ne voit aucune carte. Pour la preuve : version de la chaîne et critère écrits et commités d'abord, puis une seule lecture, toutes les chaussures ensemble. Une lecture les use pour toujours.
- Ne pas apprendre sur les ouvertes tant qu'elles servent à régler. Une chaussure apprise ne juge plus rien.

## Temps d'annotation

`../docs/annotation.md` ne donne aucune durée. On y lit la charge : `sneakers` a 31 zones, 20 questions et 49 paires, et quatre objets ont été proposés, relus et finalisés le même jour (2026-12-26).
À ce rythme, **compter 3 jours pour les 11 ouvertes et autant pour les scellées**. Pour le relecteur, avec 30 secondes à une minute par question ou par paire (supposé), cela fait 35 à 70 minutes par chaussure comme `sneakers`, moins pour un sabot. Chronométrer C115 et corriger ce chiffre.
Le maillage doit être définitif avant d'annoter, car les étiquettes sont par face : `convertir` refuse d'en changer ensuite. Atelier : `python -m donnees relire <objet> --jeu olatverse`. Ne jamais lancer `publier` sur ce jeu.
