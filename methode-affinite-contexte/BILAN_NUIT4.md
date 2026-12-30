# Bilan intermédiaire de la quatrième mission : découper `sneakers` seul, avec des bords nets

Du 2026-12-28 au 2026-12-30, branche `exp/E111-vers-sneakers`, fiches E111 à E154 de [`TRACKER.md`](TRACKER.md). Lisible sans avoir rien suivi.

Les notes sont des ARI : 1 veut dire que la carte est celle de l'annotation, 0 qu'elle ne vaut pas mieux que le hasard.

## L'essentiel

1. **L'objectif est atteint.** Sur la zone de contrôle de `sneakers`, lue une seule fois pendant cette mission, avec une chaîne figée et des critères écrits avant : **0,566**, pour 0,50 demandés. t13 y faisait 0,353 avant la mission. L'écart est établi (+0,21, intervalle de 0,15 à 0,28). L'objet entier avait déjà été noté les nuits d'avant (0,33 pour E109, 0,41 pour t13), et la mission est née de ses erreurs.
2. **`straw_hat`, jamais lu, fait 0,953**, avec exactement ses deux matières. t13 y faisait 0,858.
3. **Rien n'est perdu ailleurs** : `moka_pot` 0,95 (0,97 hier), `minotaur` 0,97, `buddha` 0,98, et `plate` reste entière.
4. **Les bords sont nets.** À un millimètre près, les frontières de `sneakers` sont justes à 0,67 (F-score), contre 0,35 pour t13 et 0,48 pour la chaîne d'hier.
5. **La chaîne tient sur un autre dispositif.** Sur douze objets d'OpenIllumination, avec d'autres lampes, d'autres caméras et des maillages que nous avons reconstruits, un seul est nettement faux.
6. **La réserve la plus importante** : une bonne part du gain vient des finitions (vote, bords, reflets), qui servent à n'importe quel réseau. t13 muni de ces finitions fait 0,538 sur la zone de contrôle, et l'écart avec nous n'y est pas établi en ARI. Ce que nos nouveaux avis ajoutent se voit ailleurs : 12 matières entières sur 14 contre 7, des bords plus justes (0,67 contre 0,54), et tous les autres objets.

7. **Depuis la preuve, un progrès réel mais plus étroit que sa note.** Une nouvelle version découpe l'objet en pièces, lit la trame des tissus dans le relief, puis reprend les bords. Sur la zone de réglage de `sneakers`, qui n'est plus une preuve : **0,75** contre 0,55. Mais 8 matières restent entières au lieu de 12, et si talon et tige comptent pour une seule matière, la note ne bouge pas (0,65 contre 0,66). Le gain est surtout là : ces deux tissus blancs sont enfin séparés. Sur les seize objets à plusieurs matières : 0,92 contre 0,89 au réglage commun, 0,91 au réglage choisi sans l'objet, où `moka_pot` tombe à 0,81.
8. **La chaussure n'est pas encore parfaite.** Avec les mêmes pièces et des décisions toutes justes, elle ferait 0,915. Restent surtout des morceaux d'une même matière coupés en deux, et deux couples de matières trop proches.

![sneakers](figures/nuit4_sneakers.jpg)

*Deux poses de la zone de réglage : photo, vérité, chaîne d'hier, chaîne finale. Photos : MARTINE, CC BY 4.0.*

## Les notes

| | `sneakers`, contrôle | `straw_hat` | `moka_pot` | `minotaur` | `buddha` | `plate`, part entière | `Shoe` | `Moulage` | moyenne de développement |
|---|---|---|---|---|---|---|---|---|---|
| t13, avant la mission | 0,353 | 0,858 | 0,91 | 0,12 | 0,97 | 1,00 | 0,70 | 0,45 | 0,806 |
| chaîne d'hier (E109) | 0,323 | pas lue | 0,97 | 0,83 | 0,98 | 0,97 | 0,69 | 0,60 | 0,844 |
| t13, avec les finitions | 0,538 | 0,898 | 0,87 | 0,13 | 0,93 | 0,99 | 0,65 | 0,55 | 0,840 |
| E109, avec les finitions | 0,533 | pas lue | 0,82 | 0,97 | 0,98 | 1,00 | 0,76 | 0,59 | 0,870 |
| **chaîne finale** | **0,566** | **0,953** | **0,95** | **0,97** | **0,98** | **1,00** | **0,80** | **0,97** | **0,900** |

`minotaur` fait 0,83 avec la chaîne d'hier relue ici, 0,90 dans le bilan de la nuit d'avant : c'est le bruit du tirage. La dernière colonne est au niveau que la règle choisit pour chaque chaîne, pas toujours celui des autres colonnes (au même niveau, 0,783 pour t13 et 0,834 pour E109). C'est la moyenne lissée de quinze objets de développement et de la zone de réglage de `sneakers` (règle d'E130). Seules les deux premières colonnes sont des preuves. Les autres objets ont servi à régler les poids et le niveau, sauf `minotaur`.

## La chaîne finale, en une page

1. **Quatre avis** répondent à la question « ces deux points sont-ils la même matière ? » : trois réseaux physiques (t13, M1, N115) et la moyenne de cinq petites têtes posées sur DINOv3 gelé. Trois de ces têtes lisent cinq photos de la même vue, une sans reflet et quatre prises chacune sous une seule lampe.
2. **La description de chaque point se moyenne sur toutes ses vues**, puis les points se comparent.
3. **La partition se vote** : cinq tirages de 3 000 points et trois niveaux voisins. Sans vote, la note de `sneakers` allait de 0,40 à 0,52 selon la chance du tirage.
4. **Les bords se reprennent** : près d'une frontière, chaque cellule rechoisit sa matière d'après tous les avis de toutes les vues, puis la frontière se colle au contour de la photo.
5. **Deux groupes qui brillent pareil se réunissent**, quelle que soit leur couleur.

Une commande par objet : `final.sh` avec `chaine_finale.env` (dépôt de données, `nuit4-e111/scripts/`). Environ huit minutes par objet sur une L40S.

## Ce que j'ai compris

1. **L'avis visuel regardait la mauvaise image.** Il lisait une image moyenne sans reflet, où un tissu blanc, une mousse et un plastique blanc se ressemblent. Sous une seule lampe, la trame, les plis et les reflets se voient.
2. **Il fallait de vrais tissus.** 315 tissus mesurés dans nos scènes (UBOFAB19), et des montages faits de vraies photos de 400 tissus sous plusieurs lampes (RoboCloth).
3. **L'ordre des moyennes compte.** Comparer dans chaque vue puis moyenner gardait du bruit. Moyenner la description d'abord baisse l'erreur de 4 %, et l'ancienne façon ne garde plus aucun poids quand on propose les deux.
4. **Une bonne part de la note de `sneakers` se perdait après la décision.** Avec 3 000 points étiquetés à la perfection, la carte n'aurait fait que 0,77 : un lacet passe entre les points.
5. **Les bords nets viennent des réseaux physiques, pas du modèle visuel**, flou sur 3 à 5 mm. Seul, il abîme les bords.
6. **Le piège de la couleur se règle avec le reflet, à l'échelle du groupe.** Point par point, le reflet se voit trop peu. Sur un groupe entier, deux moitiés d'assiette de couleurs différentes ont le même profil de reflet.
7. **Effacer la couleur à l'apprentissage est une fausse bonne idée.** La tête qui apprend à l'ignorer ne distingue plus le bronze du marbre. Sur un vrai objet, un changement de couleur annonce le plus souvent un changement de matière.
8. **Nos scènes simulées ne prédisent plus le réel.** Avec 12 000 lectures au lieu de 1 600, la note des scènes de contrôle s'améliore, celle des vrais objets non.
9. **Réunir des avis appris sur des données différentes vaut mieux que chercher le meilleur.** Chacun a ses trous : le bec de la cafetière, le socle du Minotaure, la fourrure. La moyenne simple de cinq têtes bat chacune d'elles, et trois réseaux ensemble rendent la note presque indépendante du niveau de coupe.
10. **Un autre dispositif montre ce que nos objets cachent.** Le champignon en peluche d'OpenIllumination a révélé qu'une tête prenait des pastilles en fourrure pour un décor, alors que nos seize objets ne disaient rien.

## Sur un autre dispositif

![galerie](figures/nuit4_galerie_2.jpg)

*Six objets d'OpenIllumination (CC BY 4.0) : photo sous une lampe, t13, chaîne finale. Aucun réglage de la chaîne n'a été fait pour ce jeu, mais il a servi de critère d'entrée à deux têtes, non retenues (L10 et L11). Il n'a pas d'annotation. Suite dans `figures/nuit4_galerie_1.jpg` et `_3.jpg`.*

- Les rainures et le logo du ballon, le ventre et l'oeil du dauphin, les queues des citrouilles se détachent.
- La paille tressée de trois façons, l'oeuf aux cordes de trois couleurs et les citrouilles peintes de trois couleurs restent chacun **une seule matière**, comme le veut la règle.
- L'échec est le hérisson : la fourrure et le tissu ras y sont réunis.
- De petits groupes en trop apparaissent dans les creux sombres et au bord du support, là où le maillage est inventé.

## Ce que DINOv3 apporte

| Avis visuel ajouté à t13 et M1 | erreur hors objet |
|---|---|
| aucun | 0,259 |
| le même apprentissage, sans modèle pré-entraîné (E125) | 0,261 |
| cinq têtes sur DINOv3 | **0,214** |

- **Il est indispensable** : à données égales, un encodeur neuf n'apporte rien. La question Q13 du socle (un modèle pré-entraîné est-il permis ?) devient donc décisive.
- **Il apporte** les tissus, le marbre et la patine, la cire et le linge, que les réseaux physiques ne voient pas.
- **Il abîme** ce qui brille : il dit « même matière » pour patine et bronze, plastique et caoutchouc, fer et laiton. t13, M1 et N115 rattrapent la plupart.
- **`plate`, contrôle du piège de la couleur** : sans DINOv3, t13 seul la garde entière et M1 seul en détache 45 %. Avec la chaîne d'hier, 3 % s'en détachaient. Avec la chaîne finale, elle est entière. Mais c'est elle qui a servi à fixer le seuil des reflets : cela ne prouve rien.

## Les pistes testées

| Piste | Question | Résultat | Gardée |
|---|---|---|---|
| E111 | Deux zones sur `sneakers`, une pour régler, une pour contrôler | La zone de contrôle redonne les notes de réglage à 0,02 près | **oui** |
| E112 | Lire les têtes d'hier sous une seule lampe | 1,8 % de mieux, pour 3 % demandés | l'idée, reprise en E114 |
| E113, E114 | De vrais tissus, et une tête qui lit cinq photos ensemble | Deux graines confirment : 0,2207 et 0,2188, contre 0,2272 pour cinq têtes d'hier lues de la même façon | **oui** |
| E115 | Un réseau physique qui lit aussi l'avis visuel | Meilleur réseau seul (0,260). N'ajoute rien à la perte, mais rend la note stable | **oui**, par la règle d'E140 |
| E116, E118, E122, E135 | D'autres façons de réunir les avis : règle asymétrique, écart relatif, frontière, reflet et trame par région | Aucune ne bat la simple somme | non |
| E120, E127 | Apprendre à ignorer la couleur | Le décor va mieux, tout le reste perd | non |
| E121, E126 | Choisir le niveau de coupe, objet par objet, sans étiquette | La découpe la plus stable est souvent la plus grossière | non |
| E123 | Une tête qui consulte tout l'objet | Non lancée : incompatible avec E129 | non |
| E124 | Réapprendre les derniers blocs de DINOv3 | Non lancée : nos scènes ne prédisent plus le réel, le risque d'apprendre le simulateur est trop grand | non |
| E125 | Le même apprentissage sans modèle pré-entraîné | N'apporte rien | témoin |
| E128, E132 | Des bords fins | Frontières à 1 mm de 0,69 à 0,80 sur seize objets | **oui** |
| E129 | Moyenner les descriptions avant de comparer | -4 % d'erreur | **oui** |
| E130 | Réparer le juge | Une vérité contraire à la règle de matière (`d12_jarre`), et une note tout ou rien, écartées du réglage | **oui** |
| E131 | Un modèle visuel plus grand | Tête seule 2,3 % de mieux, mais 0,2 % seulement une fois moyennée avec une autre, pour trois fois plus de calcul | non |
| E133, E136, E139 | Plus de scènes, plus de vraies photos, de petites pièces, d'autres couleurs | L9 est la meilleure tête seule. Aucune ne corrige la fourrure | non |
| E134 | Réunir deux groupes brillants au même reflet | `plate` de 0,70 à 1,00, le cuir du sac de 0,72 à 0,88 | **oui** |
| E137, E140 | Réunir des avis différents | Trois réseaux et cinq têtes : 0,90, presque sans dépendre du niveau | **oui** |
| E138 | Voter la partition | Deux votes indépendants diffèrent de moins de 0,01 | **oui** |
| E142 | Des tissus épais et poilus, pour la fourrure | Non lancé : la carte est passée aux chaussures | en réserve |
| E143 | Ranger les miettes du vote | `sneakers` de 32 à 15 groupes sans rien perdre, mais 23 % de groupes en moins au total, pour un tiers demandé | option, éteinte par défaut |
| E119 | OpenIllumination, sans étiquettes | Quatorze objets reconstruits et publiés, douze lus par la chaîne | **oui**, comme contrôle |
| E101, travail de Mathis | Le relief lu dans la photo la plus de face | Pas repris : l'avis sous plusieurs lampes voit déjà la trame | à décider avec Mathis |

## Ce qui a échoué ou reste fragile

- **Mousse, coque et film de `sneakers` sont encore réunis.** Une version sans le réseau M1 les sépare (0,67 en réglage), mais coupe les plastiques de la cafetière et de la manette. Je n'ai pas trouvé de règle qui garde les deux.
- **Tige et talon** aussi, deux tissus blancs très proches.
- **La fourrure** : sur le hérisson en peluche d'OpenIllumination, la chaîne réunit le poil long du dos et le tissu ras du ventre. Cinq têtes neuves n'y ont rien changé, et deux de mes explications étaient fausses (la part de vraies photos, puis les couleurs des montages).
- **Le niveau de coupe s'est joué à rien** (0,9003 contre 0,8997). Sans la zone de réglage de `sneakers`, la règle aurait choisi le niveau 0, où cette zone vaut 0,41 au lieu de 0,55.
- **t13 avec les finitions et un niveau choisi après coup fait mieux que nous sur `sneakers`** (0,64), mais il ruine alors la cafetière (0,32) et le Minotaure (0,13). Ce que la chaîne gagne vraiment, c'est un seul réglage qui tient partout.
- **`straw_hat` était un cas facile** : la couleur seule y fait 0,97 si on lui dit qu'il y a deux matières. Il montre que la chaîne tient sur un objet neuf, pas qu'elle résout un cas où la couleur échoue.

## Après la preuve : des chaussures, et un relief à lire

Le groupe a demandé d'aller plus loin : une chaussure parfaitement découpée, avec le droit d'apprendre sur d'autres chaussures. `sneakers` n'est donc plus une preuve pour ce qui suit. Tout se lit sur sa **zone de réglage**, et les réglages viennent des autres objets, sauf mention contraire. La chaîne de la preuve reste à part, inchangée.

| `sneakers`, zone de réglage, note officielle | |
|---|---|
| chaîne de la preuve | 0,55 |
| des pièces d'abord, réunies par une règle commune | 0,63 |
| **la trame lue dans le relief** | **0,71** |
| bords repris après la réunion | **0,75** |
| plafond : toutes les décisions justes, avec ces pièces | 0,915 |

![relief](figures/nuit4_relief.jpg)

*Le relief de `sneakers`, calculé au pixel à partir des trente photos. La couleur a disparu. La tige, le talon, la languette et les lacets, tous blancs, ont chacun leur trame. Photos : MARTINE, CC BY 4.0.*

1. **Découper d'abord, décider ensuite.** Avec les pièces exactes, la chaîne serait passée de 0,79 à 0,93 de moyenne (E145). Une découpe automatique en une centaine de pièces atteint 0,978 de plafond, et 98 % des vraies frontières de `sneakers` sont à moins d'un millimètre d'un bord de pièce (E147).
2. **Le relief dit ce que la photo cache.** J'accusais le réalisme de nos tissus. Un relecteur a montré que l'information manquait à l'entrée : nos têtes lisaient des photos où la trame d'un tissu blanc est noyée. Le même simulateur suffit dès qu'on lit le relief tiré des trente lampes (E152). Avec un relief mélangé au hasard, le gain est nul.
3. **Un décor brillant se reconnaît** : deux morceaux qui brillent, de couleurs franchement différentes, au même reflet à géométrie égale, sont une seule matière (E151).
4. **Une image flatteuse n'est pas une note.** La première tête fine donnait des fausses couleurs magnifiques et une erreur presque double des autres (E146).
5. **La perte par paires ne prédit plus les cartes.** Trois fois, un avis à l'erreur plus basse n'a rien changé aux cartes, ou les a abîmées.
6. **Cent chaussures à vraies pièces** (TexVerse, CC BY 4.0), rendues à la finesse des vraies photos, avec de vrais tissus et cuirs mesurés : les anciennes scènes montraient l'objet en 450 pixels, contre 1 266 pour `sneakers`.

| Piste | Question | Résultat | Gardée |
|---|---|---|---|
| E145 | Qu'est-ce qui sépare d'une carte parfaite ? | Les pièces d'abord : 0,15 d'ARI en moyenne | mesure |
| E146 | Une tête visuelle au pixel | Partie de zéro, elle échoue. Partie de L9 : meilleure tête sur `sneakers`, mais prend un décor pour une matière | étape vers E153 |
| E147 | Des pièces avant toute décision | Plafond de `sneakers` de 0,755 à 0,945 | **oui** |
| E148 | Des bords décidés au pixel | Rien de plus que par cellule | non |
| E149 | Un juge appris sur les pièces de scènes simulées | Apprend un raccourci, la couleur. Ne passe pas au réel | non |
| E150 | Le réseau physique réappris sur des chaussures | Perte -4,5 %, cartes inchangées | non |
| E151 | Une règle commune pour réunir, l'épreuve du décor | 0,85 au lieu de 0,77 en note tout ou rien. Aucun gain (0,892 contre 0,894) quand un objet d'une seule matière est noté par sa part entière | **oui**, socle de la trame |
| E152 | La trame lue dans le relief | `sneakers` +0,12, cinq critères tenus sur cinq | **oui** |
| E154 | La chaîne sur treize objets neufs | Mieux trois fois, pareil huit fois, moins bien deux fois | contrôle |
| E153 | Une tête fine qui lit aussi le relief | Meilleure tête seule, contours de `sneakers` de 0,61 à 0,71, mais elle coupe ailleurs. Critère manqué de peu, trois fois | non |
| E155 | Des plastiques et des mousses nervurés par endroits, deux têtes fines sans aucune Reebok | En cours d'apprentissage | à lire |
| E156 | Quatre scènes à vérité exacte, neuves pour cette chaîne | 0,913 contre 0,906 pour la preuve et 0,844 pour t13. Avance non établie | **oui**, comme juge |
| E157 | Le relief réuni sur la surface avant de lire la trame | Il se répète bien d'une vue à l'autre, mais nos têtes n'en tirent rien | non |
| E159 | La clarté comptée plusieurs fois par la somme des avis | Réfuté : le terme correctif reçoit un poids négatif | non |

![neufs](figures/nuit4_neufs.jpg)

*Quatre objets d'OpenIllumination (CC BY 4.0) : photo sous une lampe, chaîne de la preuve, chaîne à trame. Aucun réglage pour ce jeu.*

**Sur treize objets neufs**, jugés à l'oeil face à la chaîne de la preuve : mieux trois fois, pareil huit fois, un peu moins bien deux fois. Le ballon a des rainures continues, le champignon ses trois matières (0,927). Le hérisson reste raté. Presque aucun de ces objets n'oppose deux tissus blancs ou un décor brillant : la chaîne ne nuit pas ailleurs, elle n'y prouve pas son progrès.

**Ce qui reste faux sur `sneakers`** : la semelle intérieure et la doublure réunies (0,050, l'annotateur a répondu « je ne sais pas »), le daim des oeillets avec les lacets, la coque en deux morceaux, un film noir avec la doublure. Aucune autre faute ne vaut 0,03. L'impureté des pièces près des bords coûte 0,055.

## Sur des objets neufs pour elle

![banc](figures/nuit4_banc.jpg)

*Une rangée par objet : photo sans reflet, vérité, t13, chaîne de la preuve, chaîne à trame, la même avec des bords à moyenne locale. Rendus du banc commun. En haut, la languette (jaune) se sépare enfin du cuir, mais les lacets s'y fondent.*

| quatre scènes du banc, jamais vues par les pièces ni la trame | ARI | contours à 0,5 mm | matières entières, sur 20 | couples séparés, sur 43 |
|---|---|---|---|---|
| t13 seul | 0,844 | 0,690 | 14 | 32 |
| chaîne de la preuve | 0,906 | 0,720 | 18 | 37 |
| **chaîne à trame** | **0,913** | **0,736** | 18 | **39** |

La chaîne à trame gagne sur la chaussure (0,85 contre 0,76) et perd un peu sur la montre (0,87 contre 0,92), dont l'acier est coupé en deux. Les deux chaînes se valent donc, et dépassent nettement t13. C'est la seule comparaison propre de la phase chaussures : les dix-neuf objets de développement ont servi à trop d'essais.

**La version conseillée** est la chaîne à trame, de peu : contours plus justes, plus de matières séparées, autant de matières entières. Sur `sneakers`, elle en garde pourtant moins entières (8 au lieu de 12). Qui préfère peu de morceaux gardera la chaîne de la preuve.

## Où le temps est passé

Au 30 décembre à 01:45 UTC, 32 heures de carte louée. Les trois premières lignes viennent des journaux, les autres sont des estimations.

| Poste | Heures de carte, environ |
|---|---|
| Têtes visuelles à plusieurs lampes (L1 à L11, témoin sans pré-entraînement, ViT-H+) | 16 |
| Têtes fines (P0 à P4) | 9 |
| Réseaux physiques (N115, N146, deux graines chacun) | 9 |
| Scènes simulées (environ 9 000 lectures) et rendus | 8 |
| Reconstruction de quatorze objets d'OpenIllumination | 2 |
| Lectures, cartes et bords | 10 |

La somme dépasse les heures louées : deux ou trois calculs partagent presque toujours la carte.

## Coût

Une L40S à 1,40 € HT de l'heure, louée le 28 décembre à 17:49 UTC : environ 45 € HT au 30 décembre à 01:45 UTC. La mission continue jusqu'au 31 à 19:00 UTC au plus tard, soit 102 € HT au plus. Le coût final et les tokens par modèle seront dans le bilan suivant.

## Suite conseillée

1. **Annoter de vrais objets neufs.** Cinq arrivent : trois pour le développement (champignon, hérisson, dauphin), deux gardés comme preuves (tasse en peluche, chapeau de tissu).
2. **Garder les matières entières.** C'est la faute la plus visible : un gros morceau d'une matière reste seul, avec une cote presque neutre.
3. **Comparer les vues sous le même angle.** Premier essai : l'erreur de chaque avis visuel baisse de 10 à 19 %. À confirmer sur les cartes.
4. **Trancher la question du modèle pré-entraîné** avec les encadrants.

## Limites à garder en tête

- **Plus aucun objet réel annoté n'est vierge.** La zone de contrôle et `straw_hat` ont été lus. Un progrès futur ne pourra plus se prouver sans nouvelle annotation.
- Onze des quinze objets de réglage sont des rendus. La chaîne y fait mieux que sur les cinq vrais.
- Les vérités de `Shoe` et `Moulage` ne sont pas validées par le groupe. Celle de `d12_jarre` contredit la règle des finitions : à trancher.
- La zone de contrôle appartient au même objet que la zone de réglage. Elle dit que le réglage tient sur d'autres points, pas sur une autre chaussure.
- Les objets d'OpenIllumination sont jugés à l'oeil, sans annotation.
- Têtes et N115 sont en usage non commercial (DMS, DuMaS, matières de Bonn).

