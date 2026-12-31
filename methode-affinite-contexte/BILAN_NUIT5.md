# Bilan de la cinquième phase : la liste de toutes nos fautes, leur cause, et une chaîne plus juste

Du 2026-12-30 au 2026-12-31, branche `exp/E111-vers-sneakers`, fiches E155 à E226 de [`TRACKER.md`](TRACKER.md). Suite de [`BILAN_NUIT4.md`](BILAN_NUIT4.md). Lisible sans avoir rien suivi.

Les notes sont des ARI : 1 veut dire que la carte est celle de l'annotation, 0 qu'elle ne vaut pas mieux que le hasard. Une matière est « pure » quand 80 % de sa surface tient dans un groupe, et que ce groupe est fait d'elle à 80 %.

## L'essentiel

- **Quatre chaussures neuves, lues à l'aveugle : 0,881**, contre 0,865 pour t13, 0,796 pour la chaîne de la preuve et 0,873 pour celle d'avant-hier. 18 matières pures sur 24, contre 15, 16 et 16. Ce sont des rendus, pas des photos.
- **Dix objets neufs en tout, une seule lecture : 0,942**, contre 0,926, 0,894 et 0,937. Les gains sur t13 et sur la chaîne de la preuve sont établis. Celui sur la chaîne d'avant-hier ne l'est pas.
- **`sneakers` passe de 0,65 à 0,77** depuis la veille, et de 0,65 à **0,81** sur l'autre moitié de la chaussure, qui n'a servi à aucun réglage mais que j'avais entrevue. t13 fait 0,51 et 0,54. Notes rejouées de bout en bout.
- **Sur nos objets de développement, la chaîne rejouée fait 0,923, et non 0,958.** La lanterne tombe de 0,98 à 0,54 et `moka_pot` de 0,99 à 0,86. Les notes rejouées font foi dans tout ce bilan. **Le gain d'ARI sur la chaîne d'avant-hier (0,936) n'y survit pas** : il ne reste que les matières pures, 49 contre 44 sur 66.
- **Le piège de la couleur, sur de vraies photos** : `lego`, jamais lu par cette chaîne. Une vingtaine de couleurs d'un même plastique dans un seul groupe, les briques transparentes dans un autre.
- **Sur un autre appareil, la chaîne échoue.** Deux objets gardés secrets, lus une fois. L'un ne prouve rien. Sur l'autre, `obj_18`, elle fait comme le hasard (-0,01), quand t13 fait 0,61.
- **La cause de cet échec est trouvée, et elle est double : les lampes, et des têtes qui disent trop facilement « même matière ».** Avec les seules lampes proches de la caméra, sans rien changer d'autre, `obj_18` passe de -0,01 à **0,95** et le hérisson en peluche de 0,02 à **0,97**. Mais le champignon baisse, de 0,92 à 0,65. Corriger les deux causes les réussit tous les trois, à un réglage choisi en voyant les réponses : une cause démontrée, pas encore une réparation prouvée.
- **`sneakers` en d2, deux fois plus fine : 0,779**, contre 0,766 en d4 rejouée et 0,778 en développement. Mêmes huit matières pures, treize entières. Rien de gagné aux contours à 0,5 mm (F de 0,647), un mieux à 1 mm (0,82 contre 0,73).
- **Il reste 3,9 % de la surface mal rangée à coup sûr** sur les 17 objets rejoués. J'avais annoncé 2,3 %. La liste complète est plus bas, avec le prix de chaque faute et sa cause.
- **Il manque toujours une vraie chaussure jamais vue.** Rien ici ne la remplace : `sneakers` a guidé le travail, et les chaussures de `dev3` sont simulées.

## Ce qui est prouvé, et ce qui ne l'est pas

| | Ce que l'on peut dire | Sur quoi cela repose |
|---|---|---|
| **Prouvé** | sur des scènes neuves rendues comme MARTINE, la chaîne figée bat t13 (+0,016) et la chaîne de la preuve (+0,048) | dix scènes scellées, une lecture |
| **Prouvé** | elle ne suit pas la couleur : une vingtaine de couleurs d'un même plastique restent ensemble | `lego`, jamais lu par cette chaîne, annotation non relue |
| **Prouvé, contre nous** | **elle ne tient pas sur un autre appareil et d'autres matières** : comme le hasard sur `obj_18`, où t13 fait 0,61 | un objet scellé, une lecture. Le hérisson et la baleine, en développement, disaient déjà la même chose |
| Pas prouvé | un gain sur la chaîne d'avant-hier hors de nos objets (+0,005, intervalle à cheval sur zéro) | dix scènes |
| Pas prouvé | un gain sur une vraie chaussure jamais vue | il n'en existe pas : `sneakers` a guidé le travail |
| Pas prouvé | un gain sur les six autres photos annotées | elles étaient déjà presque justes |
| Pas prouvé | un gain sur la chaîne d'avant-hier, même sur nos objets : 0,923 rejouée, contre 0,936 | 17 objets rejoués de bout en bout. Celle d'avant-hier n'a pas été rejouée en entier |
| Pas atteint | zéro faute là où la vérité est sûre : il reste 3,9 % de la surface | 17 objets rejoués |
| Pas atteint | des contours à 0,5 mm partout : F de 0,82, et 0,65 sur `sneakers` | les mêmes |

## Ce qui est le plus proche du but

### Quatre chaussures de `dev3`

Faites par un agent qui n'a jamais vu nos cartes, scellées, lues une fois à 11:57 UTC, chaîne figée. ARI, puis matières pures.

| | t13 | E140 | à trame | **figée** |
|---|---|---|---|---|
| basket basse, 5 matières | 0,858, 3 | 0,841, 3 | 0,879, 4 | **0,896**, 3 |
| bottine, 6 matières | 0,953, 4 | 0,744, 6 | 0,968, 5 | **0,978, 6** |
| chaussure de course, 8 matières | 0,862, 5 | 0,823, 4 | 0,830, 4 | **0,863, 6** |
| montante en toile, 5 matières | 0,786, 3 | 0,775, 3 | **0,814**, 3 | 0,788, 3 |
| **moyenne, puis total sur 24** | 0,865, 15 | 0,796, 16 | 0,873, 16 | **0,881, 18** |
| contours à 0,5 mm (F) | 0,745 | 0,693 | **0,774** | 0,766 |

**Réserves.** Des rendus de Blender, avec des matières simulées et des frontières qui suivent les pièces du modèle. t13 a appris sur des scènes simulées, il est là sur son terrain. Quatre objets ne font pas un intervalle utile, et la chaîne d'avant-hier garde de meilleurs contours et la montante en toile.

### `lego`, le piège de la couleur

![lego](figures/nuit5_lego.jpg)

*Photo, puis groupes trouvés. Photos MARTINE, CC BY 4.0.*

81 % de la surface, une vingtaine de couleurs, dans un seul groupe. Toutes les briques transparentes dans un autre, bords nets. J'avais écrit cette attente avant la lecture.

| `lego`, contre la préannotation non relue | ARI | groupes de plus de 1 % | plus gros groupe de briques opaques |
|---|---|---|---|
| t13 | 0,138 | 12 | 45 % de la surface |
| chaîne de la preuve (E140) | **0,765** | 4 | 84 % |
| chaîne figée | 0,661 | 5 | 81 % |

t13 suit les couleurs, nos chaînes non. **Sur ce point, la chaîne figée fait un peu moins bien que celle du 29 décembre** : elle détache en plus la brique aux yeux et le socle.

**Réserves.** L'annotation de `lego` est automatique et n'a jamais été relue. Un seul groupe partout aurait déjà 89 % de la surface juste : la réussite est dans la séparation des briques transparentes, pas dans la réunion des couleurs seule. D'autres réseaux de la méthode avaient été notés dessus en décembre. Trois fautes restent : la barre noire, quelques briques sombres et le socle, la brique aux yeux.

## Les autres lectures uniques

**`dev3` en entier, dix scènes.** ARI, puis matières pures sur 49 :

| | t13 | E140 | à trame | **figée** |
|---|---|---|---|---|
| ARI moyen | 0,926 | 0,894 | 0,937 | **0,942** |
| matières pures, entières | 35, 43 | 36, 43 | 36, 45 | **40, 47** |
| contours à 0,5 mm (F) | 0,832 | 0,807 | 0,872 | 0,872 |
| la chaîne figée fait mieux de | +0,016 [+0,008, +0,024] | +0,048 [+0,017, +0,095] | +0,005 [-0,004, +0,014] | |

L'écart avec la chaîne d'avant-hier valait +0,022 dans nos notes de développement. Les trois quarts ne se retrouvent pas ici, et il s'efface sur nos propres objets une fois la chaîne rejouée.

**La seconde moitié de `sneakers`** (zone de contrôle, inscrite au registre, pas aveugle) : t13 0,539, E140 0,567, à trame 0,650, figée **0,817** [0,73, 0,91].

**Deux objets d'un autre dispositif, `obj_16` et `obj_18`.** Cartes scellées à 13:17 UTC, empreintes vérifiées des deux côtés, une seule lecture à 13:41 UTC, aucune correction ensuite.

| | matières sûres | un seul groupe partout | t13 | E140 | à trame | **figée** |
|---|---|---|---|---|---|---|
| `obj_16` | 1 | **1,000** | 0,896 | 0,897 | 0,899 | 0,900 |
| `obj_18` | 2 | 0,000 | **0,608** | -0,018 | -0,013 | **-0,011** |

- **`obj_16` ne prouve rien** : tout réunir suffit pour l'avoir juste. Les quatre méthodes font même un peu moins bien, en détachant un morceau.
- **`obj_18` est un échec net.** Nos trois chaînes font comme le hasard. t13 seul sépare les deux matières. J'avais écrit l'inverse avant de lire.
- **La cause, trouvée ensuite** : voir « Pourquoi la chaîne échoue sur un autre appareil ».
- **Ce que cette preuve vaut** : peu de chose sur les chaussures, une réponse claire sur le reste. Ce sont des peluches ou des tissus, photographiés par un autre appareil, en JPEG 8 bits, sur des maillages reconstruits, loin de notre but. Un seul objet compte. Mais elle demandait si la méthode tient sur un autre dispositif, et la réponse est **non**. Les peluches de développement disaient la même chose.

## Pourquoi la chaîne échoue sur un autre appareil

`obj_18` a été ouvert par son propriétaire après la lecture, pour comprendre. Il ne peut plus servir de preuve. La chaîne figée n'a pas changé (E224 à E226).

**Avis par avis.** Les têtes DINOv3 séparent très bien les deux matières (0,93 d'aire), mais leur « je ne sais pas » est trop haut d'environ 2 : elles disent « même matière » trop facilement. C'est vrai aussi chez nous, où les réseaux physiques les corrigent. Sur `obj_18`, M1 et N115 ne classent presque plus rien (0,62), et ne corrigent plus rien. Le découpage, la trame, l'épreuve du décor et le seuil des reflets sont innocents.

**Ce qui dépend de l'appareil, une chose à la fois.**

| Ce qui change | Effet |
|---|---|
| **les lampes** : les trente plus proches de la caméra (49° au plus), au lieu de trente tout autour | **`obj_18` de -0,01 à 0,95, hérisson de 0,02 à 0,97**, mais champignon de 0,92 à 0,65. Baleine pas relue |
| photos JPEG 8 bits, sur une de nos scènes | rien |
| les cinq mesures que M1 et N115 lisent en plus de t13, sur `obj_18` | rien |
| lampes tout autour, sur trois de nos scènes de synthèse | le tambour s'effondre (0,94 à 0,33), le sac et la lanterne ne bougent pas |
| un maillage reconstruit | pas mesuré : ma première imitation était fausse, la seconde n'a pas eu le temps de tourner |
| finesse et blancs coupés | les mêmes que chez nous, mesurés sur quatre objets |

**Ce qui se passe.** Dans MARTINE, aucune lampe n'est à plus de 45° de la caméra. Sur l'autre appareil, la moitié sont derrière l'objet. Nos réseaux n'ont presque jamais vu cela. Ils prennent alors une même peluche, éclairée par derrière ici et de face là, pour deux matières, et ne corrigent plus les têtes.

**Les deux causes s'additionnent.** ARI sur les morceaux, avant les bords, au niveau de réunion figé (-0,6) et à un niveau plus sévère (-1,5) :

| | tout autour, -0,6 | tout autour, -1,5 | proches, -0,6 | **proches, -1,5** |
|---|---|---|---|---|
| `obj_18` | -0,01 | 0,65 | 0,93 | **0,93** |
| hérisson | 0,02 | 0,97 | 0,98 | **0,97** |
| champignon | 0,90 | 0,90 | 0,65 | **0,88** |

Mais -1,5 ferait tomber nos dix-neuf objets de 0,945 à 0,897. On ne peut donc pas durcir la réunion pour tout le monde : il faut que les têtes disent zéro quand elles ne savent pas, sur tout appareil.

**Ce que cela vaut.** La faute la plus chère de toute notre liste, la fourrure du hérisson, n'était pas une matière incomprise. Je l'avais classée ainsi à tort. Mais l'idée des lampes proches est née de l'échec d'`obj_18` : seul un objet neuf d'un autre appareil pourra la prouver.

## Les notes sur les objets de développement

**La colonne qui fait foi est la dernière.** Le 31 au soir, la chaîne figée a été rejouée de bout en bout, des photos à la carte, avec les poids livrés (E226). Les autres colonnes viennent d'étapes gardées pendant la mission, avec des poids appris sans l'objet noté. En gras, ce qui bouge de plus de 0,02. 17 objets sur dix-neuf ont été rejoués. **`Shoe` et `Moulage` ne l'ont pas été**, faute de temps : leur note reste celle de développement. ARI, puis matières pures sur le nombre de matières.

| Objet | t13 | chaîne de la preuve (E140) | chaîne à trame | figée, en développement | **figée, rejouée** |
|---|---|---|---|---|---|
| **`sneakers`**, photo, zone de réglage | 0,509, 4/14 | 0,561, 3/14 | 0,655, 6/14 | 0,778, 8/14 | 0,766, 8/14 |
| `moka_pot`, photo | 0,874, 2/3 | 0,947, 2/3 | 0,985, 2/3 | 0,987, 2/3 | **0,863, 2/3** |
| `minotaur`, photo | 0,131, 0/3 | 0,969, 3/3 | 0,957, 2/3 | 0,956, 2/3 | **0,977, 3/3** |
| `buddha`, photo | 0,934, 1/3 | 0,984, 2/3 | 0,984, 2/3 | 0,983, 2/3 | 0,985, 2/3 |
| `plate`, photo | 0,989, 1/1 | 0,999, 1/1 | 1,000, 1/1 | 1,000, 1/1 | 1,000, 1/1 |
| `Shoe`, matières mesurées | 0,647, 1/7 | 0,805, 6/7 | 0,783, 6/7 | 0,816, 6/7 | pas rejoué |
| `Moulage`, matières mesurées | 0,555, 2/4 | 0,974, 4/4 | 0,967, 4/4 | 0,972, 4/4 | pas rejoué |
| `d01_masque` | 1,000, 1/1 | 1,000, 1/1 | 1,000, 1/1 | 1,000, 1/1 | 1,000, 1/1 |
| `d02_theiere` | 0,863, 1/1 | 0,995, 1/1 | 0,965, 1/1 | 1,000, 1/1 | **0,974, 1/1** |
| `d03_perceuse` | 0,937, 4/4 | 0,985, 4/4 | 0,972, 4/4 | 0,984, 4/4 | 0,992, 4/4 |
| `d04_sac` | 0,868, 2/3 | 0,876, 2/3 | 0,864, 2/3 | 0,877, 2/3 | 0,877, 2/3 |
| `d05_bouilloire` | 0,814, 3/5 | 0,911, 3/5 | 0,976, 4/5 | 0,978, 4/5 | 0,977, 4/5 |
| `d06_lanterne` | 0,970, 7/7 | 0,872, 5/7 | 0,864, 5/7 | 0,978, 7/7 | **0,542, 5/7** |
| `d07_montre` | 0,981, 3/4 | 0,987, 3/4 | 0,988, 3/4 | 0,994, 4/4 | 0,994, 4/4 |
| `d08_tambour` | 0,937, 3/5 | 0,944, 3/5 | 0,947, 3/5 | 0,948, 3/5 | 0,947, 3/5 |
| `d09_radio` | 0,742, 2/5 | 0,693, 2/5 | 0,885, 2/5 | 0,917, 2/5 | **0,892, 2/5** |
| `d10_manette` | 0,994, 2/2 | 0,993, 2/2 | 0,995, 2/2 | 0,990, 2/2 | 0,996, 2/2 |
| `d11_bougeoir` | 0,996, 2/2 | 0,994, 2/2 | 0,993, 2/2 | 0,996, 2/2 | 0,996, 2/2 |
| `d12_jarre` | 0,796, 3/3 | 0,735, 1/3 | 0,877, 2/3 | 0,917, 3/3 | 0,916, 3/3 |

| Moyennes et totaux des 17 objets rejoués | t13 | E140 | à trame | figée, en développement | **figée, rejouée** |
|---|---|---|---|---|---|
| ARI moyen | 0,843 | 0,909 | 0,936 | 0,958 | **0,923** |
| matières entières, sur 66 | 52 | 58 | 57 | 60 | **61** |
| matières pures, sur 66 | 41 | 40 | 44 | 50 | **49** |
| couples de matières séparés, sur 171 | 146 | 155 | 156 | 164 | **163** |
| contours justes à 0,5 mm (F) | 0,698 | 0,768 | 0,806 | 0,843 | **0,819** |
| `sneakers`, doublure et semelle réunies | 0,576 | 0,616 | 0,713 | 0,838 | **0,825** |
| `sneakers`, plastiques réunis | 0,519 | 0,615 | 0,710 | 0,838 | **0,825** |

**Pourquoi l'écart.** Les mesures relues sont les mêmes, à un arrondi près (vérifié sur quatre objets). Le découpage en morceaux, lui, change un peu : il ne s'accorde qu'entre 0,75 et 0,97 d'ARI avec l'ancien. Quelques morceaux basculent.

- **La lanterne** : le veto qui sépare le cuivre du nickel (E201) coupe aussi l'émail peint en deux, et une moitié, 23 % de la surface, part avec le verre. Sans ce veto, 0,87. Un agent avait prévenu que l'émail trompait cette règle.
- **`moka_pot`** : un morceau d'aluminium, 2,6 % de la surface, se détache. Il est à la limite du niveau de réunion, -0,6 : à -0,3, il reste.
- **La théière** : la même chose, 2,5 % de la surface. **La radio** : un morceau de laiton part avec le noyer. **Le Minotaure**, lui, monte de 0,956 à 0,977.
- **`sneakers`** : 0,766 contre 0,778, et les mêmes huit matières pures.

**Ce qu'il faut en retenir.** Mes réglages, choisis sur un découpage gardé pendant deux jours, tenaient en partie à ce découpage. Les vingt secousses des poids (E210) ne le voyaient pas : elles gardaient les mêmes morceaux. Une carte se joue sur une ou deux réunions, et il faut rejouer tout, plusieurs fois, avant d'annoncer un gain. Les notes de `dev3`, de `lego` et des preuves viennent de la chaîne entière : elles ne changent pas. C'est sur elles que repose le conseil de garder cette chaîne : 0,942 contre 0,937, un écart qui n'est pas établi.

**Ce que je disais avant, et qui ne tient plus** : un gain de +0,023 d'ARI sur la chaîne d'avant-hier, avec un intervalle de +0,009 à +0,039.

Les quatre scènes réalistes du banc, jamais utilisées pour régler, lues par la chaîne entière (`s10`, `s12`, `s13`, `s14`) : t13 0,843, à trame 0,913, figée **0,919**. Les trois peluches, sur l'autre appareil : t13 0,319, à trame 0,334, figée 0,376, dont champignon 0,921, hérisson 0,018 et baleine 0,189.

## Toutes les fautes qui restent, et leur cause

Consigne du 31 décembre : zéro faute là où la vérité est sûre, contours à 0,5 mm, cause prouvée pour chaque faute. Mesures : `labo.reel.budget_fautes` et `labo.reel.sonde_fautes` (E197, E211, E212, E214, E216). L'unité est la part de la surface jugée, en %. Une seule cause par pixel.

| Où se perd la surface (moyenne des 17 objets rejoués) | Cartes de développement | **Cartes rejouées** | Ce qui la ramène à zéro |
|---|---|---|---|
| **Avis faux**, dans les pièces entières | 1,15 | **1,46** | le tableau des fautes, ci-dessous |
| **Contours**, à moins de 1 mm d'une vraie frontière | 0,68 | **0,68** | des cellules plus petites sur l'objet : les nôtres (0,7 mm environ) en causent 40 % à elles seules |
| **Pièces** qui mêlent deux matières | 0,09 | 0,11 | des pièces plus fines là où P9 et la photo ne sont pas d'accord |
| **Décision** : avis justes, réunion fausse | 0,00 | **1,60**, dont 1,32 pour l'émail de la lanterne et 0,28 pour la maille de `sneakers` | retirer ou refaire le veto des métaux (E201) |
| Vérité douteuse (coque et film, doublure et semelle, trois finitions de la jarre) | 0,80 | 0,70 | l'annotation, pas le calcul |
| **Total sûr** | 1,93 | **3,86** | |

**Et le plafond de 0,91 ?** Je me trompais. Il comptait les matières de `sneakers` retrouvées par les plus petites pièces. En surface, ranger parfaitement nos pièces d'aujourd'hui donne 0,98. Le découpage n'est donc pas ce qui bloque. Pour passer de 0,98 à 1, il faut quitter les cellules et décider au pixel, ce qui n'a de sens que lorsque les avis seront justes au pixel (E199).

### Les fautes sûres, de la plus chère à la moins chère

Surfaces des cartes rejouées de bout en bout, sauf `Shoe`, le moulage et les scènes `s10` à `s14`. Le hérisson et la baleine viennent aussi de la chaîne entière.

Causes : **1** l'information est dans les photos, nous ne la mesurons pas. **2** elle est mesurée, nos réseaux ou nos têtes l'interprètent mal. **3** les avis sont bons, le découpage ou la décision se trompe. **4** elle n'est pas dans les photos que nous lisons.

| Objet | Faute | Surface | ARI à gagner | Cause | La preuve |
|---|---|---|---|---|---|
| **lanterne** | la moitié de l'émail peint rangée avec le verre opalin | 22,9 | 0,448 | **3**, le veto des métaux | sans ce veto, la même relecture fait 0,87 au lieu de 0,54. Le pic d'un émail prend sa couleur diffuse et passe pour un autre métal (E201, E226) |
| radio | plastique brillant rangé avec le satiné | 9,4 | 0,046 | **4 et 2** | les têtes n'ont rien vu : aucune de leurs photos ne montre un reflet sur cette façade plane, vérifié à l'œil et par la géométrie. Les réseaux, eux, passent de -0,9 à -2,7 quand ils lisent 24 poses au lieu de 8 (E214). L'assurance des têtes (+2,2) annule leur avis |
| `sneakers` | maille ajourée rangée avec les lacets | 5,8 | 0,038 | **2 et 3** | cote de +0,6 entre les deux, au lieu de négative. En développement, 1,7 % seulement : la réunion se joue à peu de chose |
| `Shoe` | similicuir argenté coupé en trois | 4,1 | 0,089 | **2** | P9 dit « même matière » (+1,2), les réseaux non (-0,2 à -2,0). Les plis changent la force du reflet de 3,2 à 0,7 |
| `moka_pot` | un morceau d'aluminium à part | 2,6 | 0,128 | **3**, au bord du seuil | cote de +0,4 chez soi. Au niveau -0,3, il reste avec le reste de l'aluminium |
| théière | un morceau de porcelaine à part | 2,5 | 0,026 | **3**, au bord du seuil | la même chose |
| tambour | peau coupée entre le dessus et le dessous | 2,3 | 0,029 | **2** | P9 dit « même matière » (+2,6), t13 non (-1,0). Le dessus renvoie un reflet deux fois et demie plus fort. Trois fois plus de poses n'y change rien. Rendue deux fois plus fin, la peau se recolle (E223), un seul objet |
| sac | cuir entre les clous rangé avec le doré | 2,3 | 0,095 | **2**, trois cinquièmes bord | la sonde les sépare à 0,93 et plus dans toutes les mesures. Mais ce cuir est en pièces de quelques pixels entre des clous. Tous les avis faiblissent sur les pièces minces (aire de 0,86 au lieu de 0,96) |
| `Shoe` | similicuir rangé avec ses voisins | 2,1 | 0,058 | **3**, quatre cinquièmes bord | grille de cellules |
| `sneakers` | doublure rangée avec la maille ajourée | 1,8 | 0,015 | **2** | cote de -1,5 avec le reste de la doublure : coupée à tort, puis collée au voisin |
| bouilloire | plastique mat coupé | 1,65 | 0,009 | **2** | P9 dit « même matière » (+1,9), t13 non (-1,9) |
| tambour | fer noirci coupé, laiton mêlé au fer | 1,5 | 0,002 | **2** | P9 dit « même matière » (+2,7), t13 non (-1,5) |
| radio | satiné coupé ou rangé avec le brillant | 1,5 | 0,003 | **4 et 2** | la même que la façade brillante |
| `Shoe` | doublure rose coupée | 0,9 | 0,004 | **3** | la cote est bonne (+0,8). Seule faute de décision qui se voit |
| Minotaure | couche verte rangée avec le bronze nu | 0,7 | 0,018 | **2**, deux tiers bord | la couche s'use en dégradé. Le reflet les sépare à 0,93, moitiés à 0,75 |
| manette, perceuse, moulage, bougeoir, montre, Bouddha, masque, assiette | reste | 0 à 1,3 par objet | 0 à 0,02 | surtout **3**, bord | |
| `s12_montre` | acier coupé entre poli et brossé | 10,0 | 0,057 | **2** | finitions d'un même métal. Cote de 0,0 |
| `s10_sneaker` | fil, cuir et nylon mêlés | 3,7 | 0,08 | **3**, trois quarts bord | |
| `s14_polaroid` | plastique mat noir coupé | 1,0 | 0,033 | **2** | cote de -0,7 |
| hérisson | fourrure longue rangée avec la peluche rase | 46 | 0,95 | **4**, les lampes | avec les trente lampes les plus proches de la caméra, la faute disparaît (0,02 à 0,97), sans rien réapprendre. Le zéro des têtes y est aussi pour quelque chose |
| baleine | trame nue rangée avec le velours | 10 | 0,76 | **3**, bord, et grille | bande de quelques cellules |

### Le plan, cause par cause

**Cause 2, l'interprétation : la plus chère.** Presque tous les avis faux sont là, dans deux sens opposés.

- Quand une matière est coupée (`Shoe`, tambour, bouilloire, acier), les têtes ont raison et les réseaux se trompent : ils prennent un pli, une face ou une finition pour une autre matière. Il faut leur montrer la même matière sous des finitions et des plis différents, **en vraies photos** : les scènes simulées faites exprès n'ont rien changé (E155, E190).
- Quand deux matières sont réunies (radio, vernis, plastiques), les réseaux ont raison et les têtes se trompent, parce qu'elles n'ont vu aucun reflet et répondent quand même. Il faut une tête qui rende aussi ce qu'elle a vu, pour se taire quand elle n'a rien vu. Trois raccourcis ont été essayés et rejetés le dernier jour : faire taire les têtes par une règle, avec ou sans garde sur les métaux (E218, E220), et leur ajouter après coup une branche qui dit ce qu'elles n'ont pas vu (E219, trop timide sur la radio). Il faut l'apprendre avec la tête, sur des façades planes.
- Point d'arrêt : la radio, le sac et l'aluminium de `moka_pot`, ensemble. Réparer les deux premiers en coupant le troisième ne compte pas.

**Cause 4, les photos que nous ne lisons pas.** Les lampes comptent plus que tout, la finesse et le nombre de poses presque pas.

- **Les lampes : la faute la plus chère, le hérisson.** Lire celles qui sont proches de la caméra, et corriger les têtes en même temps. C'est l'étape 0 de `VULCAN.md`.

- **Des photos plus fines : rien à y gagner tant que les cellules gardent leur taille.** `sneakers` en d2 fait 0,779, contre 0,766 en d4 rejouée, l'écart de deux relectures. Un mieux à 1 mm (0,82 contre 0,73), rien à 0,5 mm. Pour descendre sous le demi-millimètre, il faut des cellules deux fois plus petites, donc des avis appris à cette taille.
- **Plus de poses : pas maintenant.** Les avis y gagnent (erreur de 0,211 à 0,202, radio de 0,391 à 0,261) mais pas les cartes, et refaire les pièces sur toutes les poses les abîme. `sneakers` à 48 poses donne la même carte qu'à 24.

**Contours et cause 3.** Les contours coûtent 0,68 % de la surface, dont 40 % viennent de la grille de cellules. Décider au pixel n'a rien donné avec nos avis (E199, deux fois), car ils ne sont pas plus fins que la grille. Il faut une tête apprise à deux fois la résolution, sur les pièces minces, où tous les avis tombent de 0,96 à 0,86 d'aire (E211). C'est l'étape 4 de `VULCAN.md`. **La décision coûte 1,60 % sur les cartes rejouées, et non 0,05 % comme je l'avais écrit.** Presque tout vient du veto des métaux sur l'émail de la lanterne : le retirer, ou exiger la preuve que la pièce est un métal. Et trois morceaux tiennent au bord du niveau de réunion : c'est encore le zéro des avis qui est en cause.

**Cause 1, ce que nous mesurons mal.** Une seule faute de ce genre a été trouvée, cuivre et nickel. La mesure les sépare bien, à chaque relecture, mais la règle qu'on en a tirée coupe un émail (E201, E226) : elle est à refaire. La rugosité lue par un estimateur public (E205) est la prochaine mesure à brancher : juste sur de vraies photos, indépendante de nos réseaux, mais trop souvent muette seule.

**La vérité.** 0,70 % de la surface tient à des limites que personne ne peut trancher sur les photos. Zéro faute n'y a pas de sens. Il faudrait l'objet en main.


## Ce que j'ai compris

1. **Les fautes viennent des avis, et d'une règle de décision de trop.** Sur les cartes rejouées, un avis faux coûte 1,5 % de la surface, la décision 1,6 %, dont 1,3 pour le seul veto des métaux, une pièce qui mêle deux matières 0,1 %. Je disais depuis deux jours que les pièces plafonnaient vers 0,91. C'était une erreur de lecture : l'affectation parfaite de nos pièces vaut 0,98.
2. **L'information est le plus souvent dans ce que nous lisons déjà.** Pour la plupart des fautes chères, une droite apprise sur l'objet sépare les deux matières. Ce qui manque est un avis qui sache quelle différence compte. Seule exception prouvée, et c'est la plus chère : la façade de la radio. Elle ne se sépare bien que dans des poses que nous ne lisions pas.
3. **Nos têtes ne savent pas se taire.** Sur une façade plane, aucune de leurs photos ne montre de reflet, même quand on choisit les lampes pour cela. Une personne n'y verrait qu'un plastique elle aussi. Elles répondent pourtant « même matière » avec assurance, et couvrent les réseaux qui, eux, voient la différence.
4. **La clarté trompe les têtes, pas la teinte.** Un cuir rouge et le même en noir sont deux matières pour elles. Dans la couche verte de la photo, où le rouge est aussi sombre que le noir, elles disent « même matière ». Trois agents sur huit l'ont trouvé sans se connaître.
5. **La couleur d'un reflet, lue là où il est net, est une constante du métal.** Moyennée par zone, elle est floue et ne sépare rien. Lue au pic, elle sépare le cuivre du nickel. Un double rebond la fait glisser sur une droite connue. Un émail coloré s'y fait passer pour un métal.
6. **Des photos plus fines n'abîment pas les cartes, et ne les améliorent pas.** `sneakers` lue deux fois plus fin donne 0,779 contre 0,766. Onze scènes de synthèse refaites deux fois plus fin font 0,912, contre 0,891 à la finesse d'origine, à nombre de poses égal. Nos cellules gardent la même taille sur l'objet : c'est cela qu'il faut réduire. Deux fois **moins** fin, `sneakers` perd 0,13. J'ai d'abord annoncé la finesse comme un levier, puis comme un danger. Les deux étaient faux.
7. **Tous les avis faiblissent sur les pièces minces**, réseaux et têtes ensemble. Aucune pesée n'y change rien.
8. **Regarder deux morceaux côte à côte n'apporte rien de plus que comparer leurs descriptions.** Cinq agents pensaient le contraire, moi aussi.
9. **Fabriquer des exemples d'une faute ne sert à rien si la tête sait déjà les résoudre.** Deux apprentissages l'ont payé (P10, P11). On mesure maintenant d'abord ce que la tête fait du lot. Le seul lot où elle échoue vraiment, deux pièces lisses de même couleur, est venu en regardant pourquoi P11 avait échoué (E216).
10. **Un meilleur juge de couples ne fait pas de meilleures cartes.** Trois fois dans la même journée, l'erreur baisse ou l'aire monte, et les cartes restent égales ou tombent (E202, E214, E215). Une seule grande réunion à tort efface cent couples mieux jugés.
11. **Un seuil d'adoption à 0,005 se jouait sous le bruit.** Changer les poids de 10 % fait bouger la note d'autant. On juge maintenant sur une note attendue, avec son intervalle (E210). Même cela ne suffit pas : elle garde les mêmes morceaux, et n'a pas vu la lanterne tomber de 0,98 à 0,54 (E226).
12. **Une réparation trouvée sur un objet se juge sur plusieurs lectures de cet objet.** Celle du sac tient (0,877 deux fois). Celle de la lanterne, non.

## Ce qui n'a pas marché

Les plus instructifs d'abord. Le critère de chacun, écrit avant sa lecture, est dans sa fiche. Les notes de 0,94 à 0,95 de ce tableau sont celles de développement : elles comparent deux versions sur les mêmes morceaux.

| Essai | Résultat | Ce qu'il apprend |
|---|---|---|
| Voter entre quarante cartes aux poids secoués (E222) | rien ne change (0,945 et 0,945) | la carte rendue est déjà celle de la majorité, à morceaux égaux. Rejouée avec un autre découpage, elle peut changer (E226) |
| **Le veto entre métaux, dans la chaîne figée** (E201, E226) | lanterne à 0,98 en développement, 0,54 rejouée, 0,87 sans lui | adopté sur un objet et un découpage. Il était à éprouver sur plusieurs |
| Photos deux fois plus fines (E223, E226) | `sneakers` 0,779 contre 0,766, onze scènes de synthèse 0,912 contre 0,891 | ni levier ni danger. Pour des contours plus fins, il faut des cellules plus petites |
| Ne garder que huit poses de l'objet au lieu de vingt-quatre (E226) | 0,891 contre 0,919 sur onze scènes, bouilloire de 0,98 à 0,86 | chaque vue lit ses voisines : si elles sont loin, les réseaux se trompent. C'est ce que j'avais pris pour un effet de la finesse |
| Une couche de couleur par pièce, pour apprendre que clair et sombre peuvent être une même matière (E202, P10) | cartes 0,945 contre 0,951 | la tête sait déjà le faire à 0,973 sur nos données d'apprentissage. La faute n'existe que sur nos objets |
| Montrer des reflets à la tête longue (E209, P11) | brillant et satiné toujours à +2,3 | même leçon : 28 minutes d'exemples simulés de la faute, bien appris, et rien ne passe à la radio |
| Lire toutes les poses qui existent, dix objets (E214) | avis meilleurs (erreur de 0,211 à 0,202), cartes non (0,934 contre 0,942) | les réseaux séparent enfin les deux plastiques de la radio, et les têtes, qui n'ont rien vu, annulent leur avis |
| Refaire aussi les pièces sur toutes les poses (E214) | 0,914 contre 0,942 | des pièces taillées sur trois fois plus de vues sont moins bonnes. `sneakers`, elle, retombe sur la même carte |
| Faire taire les têtes là où les trois réseaux voient une différence (E218, E220) | 62,4 matières pures au lieu de 59,4 une fois, 58,6 avec une garde de plus | un gain qui disparaît quand on précise la règle n'en est pas un |
| Apprendre à la tête à dire qu'elle n'a rien vu (E219) | doute de 0,18 sur la radio, 0,5 demandé | le sens est bon, la branche posée après coup ne suffit pas |
| Apprendre des pièces lisses de même couleur (E216, P12) | la radio ne bouge pas (+2,2) | seul lot simulé où la tête échoue vraiment (0,76 d'aire). Elle l'apprend, mais pas ce que les photos ne montrent pas |
| Comparer deux groupes de morceaux côte à côte (E206) | +0,003 pour +0,05 demandés | la distance entre deux descriptions suffit. Cinq agents et moi pensions le contraire |
| Un second avis là où la somme hésite (E215) | aire de 0,776 à 0,838, mais cartes à 0,905 contre 0,942 | mieux juger les couples en moyenne fait de pires cartes, si une seule grande réunion à tort s'y glisse |
| Rugosité lue par un estimateur public, seize lampes à la fois (E205) | juste sur de vraies photos, muette sur la radio | une source indépendante et sans entraînement. Il lui manque des lampes près du miroir |
| Trois graines au lieu de deux (E192) | 0,939 contre 0,951 | plus de graines ne donne pas toujours mieux |
| Réponse au miroir en unités absolues (E196) | 9 % de coupes à tort | juste là où elle existe, absente là où il la faudrait |
| Canal de couleur le plus sombre (E200) | répare le sac, rien d'autre | la bonne cause, mais un seul objet la montre |
| Bords décidés au pixel (E199, deux fois) | aucun gain | la grille de cellules compte pour 40 % des bords, mais nos avis ne sont pas plus fins qu'elle |
| Poids différents pour photos et rendus (E203), netteté des pièces (E204), veto unanime (E208), milieu du palier (E213) | aucun gain | la décision ne rattrape pas des avis faux |
| Apprendre sur RealMat, corriger l'exposition des photos vives (E195) | arrêtés avant de coûter de la carte | nos têtes font déjà 0,95 sur RealMat |
| Réseaux physiques réappris sur des chaussures ou des matières voisines (E150, E166, E190) | rejetés | perte plus basse, cartes égales ou pires |
| Relief réuni de toutes les poses (E157), vues comparées sous le même angle (E158), sens des fils, résidu du diffus, lecture apprise (E179 à E182) | rejetés | séparent sur le banc, n'ajoutent rien dans la chaîne |
| Seuils, cohortes, moyennes de pièces, votes, aiguillage (E162 à E164, E168, E171 à E173) | rejetés | le seuil et l'optimiseur sont épuisés |
| Lumière à l'horizon, sous une ombre portée, dans le rouge et le bleu (E174, E175, E185) | signe instable d'une matière à l'autre | |


## Mes erreurs, à garder en tête

- **J'ai comparé deux choses différentes pour juger la finesse des photos.** Mes scènes refaites deux fois plus fin n'avaient que huit poses en tout, contre vingt-quatre d'habitude pour choisir les vues voisines. J'ai écrit pendant trois heures que la finesse coûtait 0,05. Le témoin manquait.
- **Je n'avais pas rejoué la chaîne figée de bout en bout sur nos propres objets.** Je l'ai fait le dernier après-midi, et la lanterne ne se reproduit pas. Voir « Les notes sur les objets de développement ».
- **J'attendais que la chaîne batte t13 sur l'autre dispositif.** C'est l'inverse. Le hérisson et la baleine, notés 0,02 et 0,19 en développement, l'annonçaient. Je les avais rangés dans « loin du but » au lieu d'y lire un avertissement.
- **J'ai annoncé la finesse des photos comme un levier**, sur une pente et une seule scène, avant de la croire dangereuse.
- **Nos objets de développement flattaient la chaîne.** +0,022 chez eux, +0,005 sur des scènes neuves, et rien du tout une fois la chaîne rejouée en entier. L'intervalle que je donnais (+0,009 à +0,039) ne comptait ni les deux jours passés à les regarder, ni le découpage gardé.
- **P11 a appris un lot qui ne posait pas la question.** Je l'ai vu après 28 minutes de carte, en comptant ses couleurs.
- **La réparation du sac n'est pas une loi générale.** J'avais annoncé qu'elle recollait aussi le velours d'une baleine en peluche. Un agent a rejoué la carte : elle est la même sans la réparation. Je l'ai retiré.
- **Ma première réparation ouvrait un risque.** Sans borne, une matière brillante sur quatre passait pour une autre. La règle a été durcie avant toute lecture des preuves.
- **Les scripts qui devaient lire les preuves auraient lancé l'ancienne chaîne, sans aucune erreur affichée.** Un agent l'a trouvé en relisant.
- **La zone de contrôle de `sneakers` a été vue à l'oeil** sur des images de travail, sans l'inscrire tout de suite. Elle n'est plus aveugle, et je ne la présente pas comme une preuve.
- **Le 0,75 annoncé le 29 décembre venait en partie d'un défaut** : le scan n'a pas d'intérieur, et 14 % des points étaient de la semelle posée sur la coque. Une fois retirés, la même chaîne fait 0,655.
- **Des modèles interdits sont passés entre nos filtres** : 125 scènes de chaussures de la marque de `sneakers`, écartées depuis, et une cafetière italienne vue par quatre têtes L. `moka_pot` n'est donc pas un objet jamais approché pour elles.

## Où le temps est passé, et ce que cela a coûté

| Sur la carte, du 30 décembre 01:15 UTC au 31 décembre | Durée |
|---|---|
| Tête longue, trois graines (P9 6 h 35, P9b 5 h 05, P9c 6 h 25). Deux servent | 18 h |
| Apprentissages rejetés : P10 2 h 10, P7 2 h, P12 1 h 55, N155 1 h 40, N190 1 h 10, P11, le comparateur, le lecteur de relief et la branche du doute | 10 h |
| Tout le reste, souvent en même temps : lectures et cartes, scènes simulées, `dev3`, preuves, toutes les poses (E214), photos plus ou moins fines (E223) | le complément |

Durées lues dans les journaux d'apprentissage. **Ce que je referais autrement** : une heure pour compter les couleurs d'un lot avant de l'apprendre aurait évité P11, et juger sur la note attendue dès le début aurait évité une dizaine de réglages au centième.

**Facture.** Une L40S d'OVHcloud à 1,40 € HT de l'heure, du 28 décembre 17:49 au 31 décembre 17:07 UTC, sans interruption : 71 h 17, soit **100 € HT**, dont 56 € pour cette phase. Calculé sur la durée, facture non lue. Machine supprimée et vérifiée par l'API.

| Modèle, depuis le 30 décembre 01:15 UTC | Appels | Entrée neuve, millions de tokens | Cache relu | Sortie |
|---|---|---|---|---|
| claude-opus-5-6 | 3186 | 43,7 | 1287,3 | 5,6 |

Les deux relecteurs d'une autre famille, Astra et Helium, ne sont pas comptés ici.

## Suite conseillée

Dans cet ordre. Les commandes, durées et points d'arrêt sont dans [`VULCAN.md`](VULCAN.md).

1. **Une méthode qui tient sur un autre appareil, d'autres lampes et une autre finesse.** Nous nous sommes trop spécialisés sur les photos de MARTINE. Tout gain de plus sur nos dix-neuf objets vaut moins que de cesser d'échouer ailleurs. L'entraînement proposé : des scènes photographiées chacune par deux appareils tirés au hasard (lampes, format, exposition, maillage, finesse), de vraies photos d'objets d'une seule matière, un zéro appris et pas seulement un ordre. Deux à quatre jours de L40S. C'est l'étape 0 de `VULCAN.md`.
2. **Le juge qui va avec, avant l'entraînement.** Des lots scellés qui s'usent un par un, chaque scène sous quatre appareils, et la note la plus basse des quatre. Sur de vraies photos, des couples de points annotés en quelques minutes au lieu de cartes entières.
3. **Une vraie chaussure jamais vue, photographiée et annotée.** C'est le but, et rien aujourd'hui ne le juge. `sneakers` a guidé le travail, `dev3` est simulé, les peluches sont hors sujet.
4. **De vraies photos d'une même matière** sous d'autres plis, d'autres faces et d'autres finitions, pour que les réseaux cessent de couper (similicuir de `Shoe`, plastique de la bouilloire, acier). Les scènes simulées faites exprès n'ont rien changé.
5. **Une tête qui rend aussi sa sûreté**, apprise en entier avec des façades planes sans reflet, pour que la radio se sépare.

**À décider par le groupe** : l'usage d'un modèle pré-entraîné (Q13, DINOv3 est partout dans cette chaîne). Le droit de lire le relief du scan (P2). La vérité de `d12_jarre`, qui sépare trois finitions d'une même terre, contre la règle du 26 décembre. Les licences de UBOFAB19 et RealMat, réservées à la recherche.
