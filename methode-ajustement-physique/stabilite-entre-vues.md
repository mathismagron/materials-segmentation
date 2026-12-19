# S28. Regrouper les signatures qui se répètent entre vues

Le 2026-12-15. Suite de [S27](signatures-et-regroupement.md). Les [fiches E063 à E067](TRACKER.md#expériences)
donnent les commandes et les versions. E065 et E066 sont expérimentales. Les deux utilisent
les mêmes poids E055 moyen, sans apprentissage supplémentaire. E016 reste la chaîne par défaut.

## Ce qui a changé

Sur la cafetière photographiée, les signatures d'E055 rapprochent déjà des points de même
matière. Pourtant E061 les regroupe toutes en une seule classe. La question est de savoir
si un contraste moins marqué que les modes d'E056 se retrouve quand on change les vues.

1. [Diviser les poses](matseg/vues_s28.py) en deux ensembles disjoints. Pour chaque point,
   encoder les mesures sur toutes les poses et sur chacune des moitiés. Garder les mêmes LED.
   Les nombres de mesures valides par bande dans les deux moitiés doivent s'additionner
   exactement. Aucun identifiant d'objet ni nombre de matières attendu dans la décision.
2. [Contrôler les groupes E061](matseg/selection_s28.py). Garder cette partition si le cosinus
   moyen des signatures aux centres de leurs groupes atteint 0,85. Chaque groupe doit avoir
   au moins cinq appuis par moitié et les centres recalculés séparément dans chaque moitié
   doivent avoir des cosinus entre groupes inférieurs à 0,72. Un appui a au moins une mesure
   dans les 5° du reflet ou quatre dans les 10°. Sous 128 points, garder E061.
3. En cas d'échec, [calculer les contrastes](matseg/contrastes.py). Sur le graphe à douze
   voisins d'E061, diffuser les signatures centrées des appuis et leurs poids, puis diviser
   les sommes par les poids locaux. Dans chaque région chercher la direction de plus grande
   covariance symétrisée entre les deux moitiés. Sur cet axe, couper la projection obtenue
   avec toutes les vues au seuil qui réduit le plus la variance au sein des deux groupes.
4. [Répéter la division](matseg/groupes_stables.py) si la corrélation entre moitiés atteint
   0,70, l'écart type de la projection complète 0,05 et la variance expliquée 50 %. Estimer
   ces quantités avec au moins 128 points dont le poids diffusé atteint 0,02 dans les trois
   acquisitions. Chacun des enfants doit conserver au moins 3 % du nuage et au moins huit
   points. Ces limites écartent aussi de vraies petites zones. Les points sans appui proche
   ont une projection centrée nulle en l'absence de poids et reçoivent eux aussi une classe.
5. Pour la variante **large**, retirer par régression linéaire régularisée la part des
   signatures liée à la présence et au logarithme des comptes par bande. Diffuser sur
   36 pas et repositionner les frontières par coupe de graphe avec les signatures individuelles.
   E065 garde cette variante si la première division aboutit et explique au moins 70 % de la
   variance sur son axe. Sinon, prendre la variante **locale** à 12 pas sans régression
   ni coupe de graphe. Ce choix et les seuils viennent du développement sur quatre objets.
6. [E066](matseg/confirmation.py) ajoute un contrôle physique si E065 a remplacé E061
   et prédit plusieurs groupes. Dans chaque groupe, compter les votes de la partition E037
   fondée sur les pics de reflet. Fusionner les groupes de même majorité seulement si E037
   propose plusieurs groupes mais moins qu'E065, si chaque groupe E037 est majoritaire
   quelque part et s'il n'y a pas d'égalité. Aucune frontière nouvelle ne peut alors apparaître.

La corrélation sur l'axe choisi avec les deux moitiés est optimiste. Les deux ensembles
de poses servent à la prédiction. Ils ne constituent pas une validation indépendante.
La variation relative entre LED loin du reflet a aussi été testée. Elle est très répétable
sur la cafetière, mais la coupure correspondante a un ARI de −0,013. Cela ne permet pas
de conclure sur la valeur du véritable relief fin, qui reste à mesurer localement.

## Protocole et résultats sur les photos

Les prédictions sont enregistrées avant la notation. Les labels relus de MARTINE
(`labels-v3`, version 1) servent à mesurer les résultats et à choisir les variantes sur
le développement. Pour la cafetière, les tableaux historiques ci-dessous ignorent le laiton
sauf mention contraire. La [revue après E067](revue-e067-martine.md) présente la référence à
trois matières retenue ensuite par le groupe, à prédictions inchangées. L'ARI mesure
l'accord des partitions après correction du hasard. La mIoU est la moyenne des IoU
après appariement optimal à une seule prédiction par matière. Une matière manquante vaut
zéro. Pour repérer les groupes superflus, la mIoU symétrique divise la somme des IoU par
le plus grand des deux nombres de groupes sur les points annotés.

Les valeurs sont les **mIoU / ARI**. La dernière colonne indique le nombre de groupes
d'E066 et le nombre de matières évaluées.

| Cas | E061 | E037 | E065 | E066 | Groupes / cible |
|---|---:|---:|---:|---:|---:|
| Cafetière, développement, 6 000 | 0,443 / 0,000 | 0,717 / 0,592 | 0,922 / 0,899 | 0,922 / 0,899 | 2 / 2 |
| Cafetière, première réserve, 6 000 | 0,441 / 0,000 | 0,709 / 0,577 | 0,774 / 0,299 | 0,774 / 0,299 | 5 / 2 |
| Cafetière, 20 000 | 0,442 / 0,000 | 0,855 / 0,806 | 0,878 / 0,614 | 0,921 / 0,897 | 2 / 2 |
| Cafetière avec laiton, 20 000 | 0,294 / 0,000 | 0,569 / 0,792 | 0,584 / 0,606 | 0,613 / 0,883 | 2 / 3 |
| Chaussure, développement, 6 000 | 0,019 / 0,002 | 0,013 / 0,000 | 0,160 / 0,270 | 0,160 / 0,270 | 14 / 16 |
| Chaussure, première réserve, 6 000 | 0,014 / 0,000 | 0,014 / 0,000 | 0,147 / 0,250 | 0,147 / 0,250 | 13 / 16 |
| Chaussure, 20 000 | 0,014 / 0,000 | 0,014 / 0,000 | 0,154 / 0,273 | 0,154 / 0,273 | 9 / 16 |

La [planche](matseg/planche_s28.py) montre les résultats à 20 000 points et le premier
tirage réservé sur la cafetière. Elle se trouve dans `runs/E066/comparaison.png`.

**Cafetière.** Les 20 000 points incluent les 6 000 du développement. À cette densité,
l'IoU du plastique atteint 0,860 et celle de l'aluminium 0,982. Le laiton reste à zéro.
L'accord d'E066 entre densités vaut 0,933 sur les points communs, contre 0,763 pour E037.
Sur la première réserve, E065 fragmente le métal et le contrôle E066 ne fusionne rien.
Dans le groupe de 694 points, la classe minoritaire d'E037 n'obtient que 342 voix. La
mIoU symétrique tombe à 0,310. Le vote est fragile quand les pics ne couvrent qu'une
partie d'une matière. E066 a été conçue après avoir vu les résultats E065 sur ces points.

**Chaussure.** À 20 000 points, l'IoU de la doublure atteint 0,766, mais sept des seize
matières actives n'ont pas de groupe apparié. L'ARI entre densités est seulement de 0,351.
Le meilleur score historique d'E058 à 6 000 points était de 0,049 de mIoU. La progression
sur le développement est encourageante, mais les régions restent trop grossières.
La référence est issue d'une préannotation relue. Les scores ne mesurent pas la fidélité
à une caractérisation physique indépendante des matériaux.

### Vérification après gel d'E066

Trois nouveaux tirages de 6 000 points par objet ont chacun une autre division des poses.
Les 18 000 points sont distincts entre eux, des 6 000 de la première réserve et des 20 000
du contrôle de densité. Les 44 000 indices ont été vérifiés pour chaque objet. Les mêmes
photos et les mêmes annotations servent à ces répétitions. Ce sont quatre objets, dont
deux portent des annotations relues. Changer les points et les moitiés simultanément
ne sépare pas leurs effets.

| Objet et tirage | E061 | E037 | E065 | E066 | Groupes E065 → E066 |
|---|---:|---:|---:|---:|---:|
| Cafetière 1 | 0,442 / 0,000 | 0,731 / 0,613 | 0,767 / 0,258 | 0,913 / 0,886 | 5 → 2 |
| Cafetière 2 | 0,448 / 0,114 | 0,721 / 0,596 | 0,604 / 0,077 | 0,932 / 0,911 | 9 → 2 |
| Cafetière 3 | 0,435 / 0,000 | 0,703 / 0,564 | 0,741 / 0,203 | 0,939 / 0,919 | 7 → 2 |
| Chaussure 1 | 0,014 / 0,000 | 0,014 / 0,000 | 0,138 / 0,214 | 0,138 / 0,214 | 14 → 14 |
| Chaussure 2 | 0,014 / 0,000 | 0,014 / 0,000 | 0,152 / 0,184 | 0,152 / 0,184 | 16 → 16 |
| Chaussure 3 | 0,013 / 0,000 | 0,013 / 0,000 | 0,145 / 0,188 | 0,145 / 0,188 | 16 → 16 |
| Roche, moyenne | 0,933 / 0,000 | 1,000 / 1,000 | 1,000 / 1,000 | 1,000 / 1,000 | 1 → 1 |
| Briques, moyenne | 0,557 / 0,000 | 1,000 / 1,000 | 1,000 / 1,000 | 1,000 / 1,000 | 1 → 1 |

Sur la cafetière, les signatures placent des frontières que les pics seuls localisent
moins bien. La fusion joue un rôle majeur. L'ARI moyen est de 0,179 pour les signatures
seules, de 0,591 pour les pics seuls et de **0,905 pour E066**. La mIoU moyenne atteint
**0,928** pour deux matières et **0,617** avec le laiton. Sur la chaussure, aucun pic
ne déclenche de fusion. Même quand le nombre de groupes tombe juste, la mIoU reste basse,
avec une moyenne de 0,145 et un ARI de 0,195. Une division locale sur les seules normales
produit 25 à 27 groupes sur la chaussure et un ARI moyen de 0,079. Elle sursegmente
aussi la roche et les briques, utilisées comme témoins présumés uniformes selon E029.
La notation des briques exclut les éléments transparents, sans les retirer à l'inférence.

### Témoins de géométrie et de couverture

Sur la première réserve, [E067](matseg/temoins_s28.py) garde les positions, normales et
comptes mais permute ensemble les trois signatures entre points ayant des profils
d'appui voisins. Cinq permutations et cinq découpages spatiaux par k-moyennes, ces
derniers avec le nombre de groupes **prédit** par E065. Moyennes des cinq essais.

| Objet | E065 | Signatures permutées | Positions seules |
|---|---:|---:|---:|
| Cafetière | 0,774 / 0,299 | 0,584 / 0,450 | 0,300 / 0,023 |
| Chaussure | 0,147 / 0,250 | 0,014 / 0,000 | 0,123 / 0,126 |

Pour la chaussure, la seule forme donne déjà une bonne partie du score. Les signatures
apportent surtout un meilleur accord entre paires de points. Sur la cafetière, les
permutations donnent moins de groupes et un meilleur ARI que la partition à cinq groupes.
Ce contre-exemple empêche d'attribuer tout le gain à la représentation apprise.

### Les contrôles de couleur et les scènes Blender

| Méthode | Nombre correct sur Blender | mIoU Blender | Contrôles E032 avec bruit A2 réussis |
|---|---:|---:|---:|
| E056 | 10 / 12 | 0,822 | 3 / 4 |
| E061 | 12 / 12 | 0,894 | 4 / 4 |
| Division locale seule | 4 / 12 | 0,695 | 0 / 4 |
| Division large seule | 8 / 12 | 0,805 | 1 / 4 |
| E065 et E066 | 12 / 12 | 0,894 | 4 / 4 |

E065 et E066 reprennent E061 sur les douze rendus et les seize acquisitions du contrôle
de couleur. Aucun nouveau gain sur ces données. Quand on impose la division locale sur les
deux plastiques simulés des briques, l'ARI entre peintures vaut 0,337 au lieu de 0,925
pour E061. Il vaut 0,777 en division large. Les deux variantes découpent même le témoin
à une matière dans certaines conditions. **L'invariance à l'albédo des nouvelles divisions
n'est pas démontrée.** Leur déclenchement sur des données différentes peut faire régresser
le résultat. Les seuils de S28 n'ont pas été éprouvés avec un autre dispositif réel.

## Reproduire une segmentation

Depuis le dossier de la méthode, avec `MATERIALS_SEG_DATA` défini, les tables construites
et les poids `runs/E055/moyen-g55/meilleur.pt`. Utiliser une sortie neuve.

```powershell
$tables = Join-Path $env:MATERIALS_SEG_DATA 'derived/mesures'
.venv\Scripts\python.exe -m matseg.partition_s28 "$tables/moka_pot_d8_50000" "$tables/sneakers_d4_50000" --points 20000 --confirmation --sortie runs/E066/essai
.venv\Scripts\python.exe -m matseg.noter_ouverte --predictions runs/E066/essai --partitions-seules
```

Omettre `--confirmation` pour E065. La [commande de segmentation](matseg/partition_s28.py)
écrit le nuage coloré `materiaux.ply`, les indices, points, normales, groupes et numéros de
poses dans `partition.npz` et les diagnostics dans `decision.json`. Les couleurs du PLY
sont arbitraires. Seule la [planche de comparaison](matseg/planche_s28.py) utilise
l'appariement avec les annotations pour harmoniser les couleurs après prédiction.
