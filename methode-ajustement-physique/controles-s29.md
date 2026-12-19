# S29. Quand peut-on se fier à la segmentation ?

2026-12-15. Suite de la [revue E067](revue-e067-martine.md). Les [fiches du suivi](TRACKER.md#expériences)
donnent les hypothèses, les seuils et les graines fixés avant chaque essai. Les résultats
ci-dessous portent sur le développement. Aucun nouvel objet annoté indépendamment n'a été testé.

**Décision proposée.** Garder E016 par défaut et E037 comme témoin. E066 apporte un gain
sur la cafetière à 6 000 points mais le perd à 20 000. Sur des photos inchangées, le choix
de la branche suffit à expliquer un échec majeur. La priorité est de savoir quand deux
moitiés de vues apportent effectivement deux mesures du même contraste. Une absence de
mesures dans l'une d'elles ne permet pas de conclure que le contraste est absent.

**Usage de MARTINE.** Conserver la chaussure comme épreuve de stabilité et de relief.
Son annotation reste utile pour décrire les erreurs possibles. E072 l'a incluse dans
son critère exploratoire de non-régression. Aucun seuil n'a été réglé dessus. Pour
la suite, retirer cette note des critères de sélection. Réserver l'assiette et le chapeau pour une
évaluation après gel et relecture indépendante. Aucun poids réentraîné, aucune prédiction
sur ces deux objets dans S29. La note à trois matières de la cafetière suit Q19 depuis
la réunion des historiques. La [revue E067](revue-e067-martine.md) décrivait les branches
avant cette réunion.

## Ce qui a été mesuré

E037 regroupe selon les pics de reflet. E061 cherche des groupes dans les signatures
apprises des réponses aux LED. E065 conserve ces groupes s'ils sont cohérents et
séparés sur deux moitiés des poses. Sinon il cherche des divisions à grande ou petite
échelle. E066 peut ensuite fusionner les groupes selon les votes d'E037. Aucun de ces
quatre calculs ne reçoit le nombre de matières K. La comparaison avec E016, la signature
manuelle et SAMa sur un même banc final reste à faire.

- L'ARI compare deux partitions sans dépendre des noms de classe. Un ARI de 1 indique
  un accord parfait. Deux cartes uniformes s'accordent même sur un objet complexe.
  On sépare **accord entre sorties** et **accord avec les annotations**.
- Pour chaque sortie, on associe les groupes aux matières une seule fois en maximisant
  la somme des IoU. Une matière manquée reçoit zéro. La mIoU divise cette somme par le
  nombre de matières de référence. La version symétrique divise par le plus grand des
  deux nombres de classes sur les points notés. Elle pénalise aussi les groupes en trop.
- Sur les simulations, sauf indication contraire, un cas réunit deux peintures A et B,
  le gris et une répétition A2 avec nouveau bruit. Succès si K est exact et tous les
  ARI contre la cible et entre A et chacune des trois autres sorties atteignent 0,90.
  Les inclusions et le relief ont aussi un critère local. Les accords parfaits obtenus
  quand un groupe unique remplace deux matières restent des échecs.
- Tous les scores sont descriptifs. Les partages réutilisent des photos, les tirages
  partagent des points et plusieurs simulations partagent leurs aléas. Aucun intervalle
  de généralisation ne peut être tiré des milliers de points d'un seul objet.

## E068. Tirages et vues sur quatre objets

Trois tirages à chaque densité, trois répartitions des 84 poses par tirage, puis deux
prédictions indépendantes des signatures et des pics sur 42 poses disjointes chacune,
au premier tirage de 6 000. Ce dernier contrôle partage encore la géométrie et le scan.
Les archives vérifient l'alignement des points, la séparation des poses et l'identité
d'E037 et E061 à points fixes.

**Stabilité d'E066.** Chaque paire de nombres indique la moyenne et le minimum de l'ARI sur
le même noyau de 2 000 points. Neuf paires par case, sauf une pour les demi-acquisitions.
Changer le partage conserve toutes les poses pour la signature complète. Changer les
points conserve le partage. Pour changer la densité, on conserve le tirage imbriqué
et le partage.

| Variation | Cafetière | Chaussure | Roche | Briques |
|---|---:|---:|---:|---:|
| Partage, 6 000 | 0,985 / 0,937 | 0,658 / 0,495 | 1,000 / 1,000 | 1,000 / 1,000 |
| Points, 6 000 | 0,929 / 0,897 | 0,447 / 0,373 | 1,000 / 1,000 | 1,000 / 1,000 |
| Partage, 20 000 | 0,782 / 0,100 | 0,649 / 0,507 | 1,000 / 1,000 | 1,000 / 1,000 |
| Points, 20 000 | 0,738 / 0,078 | 0,504 / 0,358 | 1,000 / 1,000 | 1,000 / 1,000 |
| Densité | 0,812 / 0,095 | 0,388 / 0,321 | 1,000 / 1,000 | 1,000 / 1,000 |
| Demi-acquisitions | 0,919 | 0,308 | 1,000 | 1,000 |

Le seuil descriptif de 0,90 pour **chaque** paire n'est atteint ni sur la chaussure
ni sur la cafetière. Même à 6 000 points une paire de tirages de la cafetière donne
0,897. Sur toutes les intersections, les moyennes dans l'ordre des lignes valent
0,985 / 0,929 / 0,779 / 0,739 / 0,808 / 0,907 pour la cafetière et
0,657 / 0,447 / 0,640 / 0,495 / 0,377 / 0,320 pour la chaussure.
Toutes les paires et tous les scores par cellule sont exportés par la commande finale.

**Accord avec les annotations.** Moyennes sur les neuf configurations à chaque densité.
Les trois nombres indiquent mIoU / mIoU symétrique / ARI.

| Objet et taille | E037 | E061 | E065 | E066 |
|---|---|---|---|---|
| Cafetière, 6 000 | 0,496 / 0,496 / 0,624 | 0,292 / 0,292 / 0 | 0,545 / 0,468 / 0,523 | 0,609 / 0,609 / 0,873 |
| Cafetière, 20 000 | 0,576 / 0,576 / 0,805 | 0,284 / 0,284 / 0,052 | 0,509 / 0,474 / 0,398 | 0,564 / 0,564 / 0,768 |
| Chaussure, 6 000 | 0,014 / 0,014 / 0 | 0,014 / 0,014 / 0 | 0,144 / 0,144 / 0,235 | 0,144 / 0,144 / 0,235 |
| Chaussure, 20 000 | 0,014 / 0,014 / 0 | 0,014 / 0,014 / 0 | 0,163 / 0,163 / 0,263 | 0,163 / 0,163 / 0,263 |

### Cafetière

E066 rend toujours deux groupes. Les IoU moyennes aluminium / plastique noir / laiton
sont 0,975 / 0,851 / 0 à 6 000 et 0,931 / 0,762 / 0 à 20 000. Le laiton compte
17, 19 et 16 points, puis 51, 61 et 62. Même à haute densité, il ne reçoit jamais
de groupe propre. Sans le laiton, mIoU / ARI de 0,915 / 0,887 puis 0,848 / 0,781.
Avec l'ancienne référence géométrique approximative, 0,895 / 0,857 puis 0,805 / 0,718.

Le rappel du plastique vaut 99,4 % sur la poignée et 60,0 % sur le bouton à 6 000,
puis 97,1 % et 55,3 % à 20 000. On intersecte les points annotés plastique avec
les régions historiques x < −36 mm et hauteur axiale > 77 mm, en excluant leur
intersection. Ces régions sont des approximations des pièces. On garde l'appariement
global, même si le bouton se retrouve avec le métal. Le rappel seul ignore les fausses
détections. Il peut être élevé même dans un cas de forte confusion.

Au sens du masque d'appui d'E061, environ 54 % des points sont exposés aux reflets
aux deux densités. L'ARI d'E066 sur eux vaut 0,908 puis 0,831, contre 0,837 et 0,715
sur les autres. Ces sous-ensembles diffèrent aussi par leur géométrie et leurs matières.

À 6 000, les neuf sorties passent par la division large, dont cinq avec fusion effective.
Le plus faible écart entre les deux proportions de votes dans un groupe fusionné atteint
seulement 2,8 points de pourcentage. À 20 000, huit passent par la division large avec
fusion et une conserve E061. L'ARI moyen entre partages à 6 000 passe de 0,459 avant
confirmation à 0,985 après. À 20 000, il passe de 0,636 à 0,782.

### E068b. Rejeu de l'échec à 20 000 points

Sur exactement les mêmes points, tirage 0, les partages 6801, 6802 et 6803 donnent
des ARI de 0,085, 0,845 et 0,830. La cohésion vaut 0,850089 pour un seuil de 0,85.
Les cosinus maximaux entre groupes valent 0,7155, 0,7292 et 0,7524. Seul le premier
passe sous 0,72 et conserve E061. La partition coupe alors le corps de la cafetière.
Le nombre de groupes ne signale rien.

Le rejeu reproduit les neuf sorties archivées. Si l'on poursuit le calcul après E061
dans tous les cas, la première sortie passe de 0,085 à 0,843, les huit autres sont
inchangées. Moyenne de 0,599 en mIoU et 0,852 en ARI. C'est un diagnostic choisi
après l'échec. Supprimer systématiquement le retour serait risqué, comme le montrent
les branches forcées d'E069.

### Chaussure et contrôles uniformes

Les 18 cartes de la chaussure utilisent la division locale, sans fusion, avec 9 à
16 groupes aux deux densités. Les deux demi-acquisitions donnent 9 et 7 groupes.
L'instabilité se constate sans ouvrir les 16 classes manuelles. Elle suffit à limiter
la portée du résultat, même si l'annotation était parfaite.

La roche reste uniforme avec E037, E065 et E066 sur les vingt sorties. E061 seul la
divise toujours en deux, même si sa mIoU approche 0,94. La mIoU symétrique vaut
environ 0,47 et l'ARI zéro. Ici la branche locale corrige donc une erreur.

Les briques restent en un groupe sur les vingt sorties E037, E065 et E066, y compris
les éléments transparents. L'hypothèse d'un seul plastique vaut pour les briques opaques.
Le masque laisse 5 310 à 5 332 points notés sur 6 000 et 17 674 à 17 709 sur 20 000.
Sur ce sous-ensemble, les scores de ces trois méthodes valent 1. E061 donne deux groupes
à 6 000, deux ou trois à 20 000, ARI nul aux deux densités. La branche locale rétablit
l'uniformité. E072 préserve les deux témoins.

### E072. Prendre la partition la plus proche des deux autres

À points fixes, on choisit le partage de plus grand ARI moyen avec les deux autres,
sans consulter les annotations. Les triplets sont accord entre tirages sur le noyau /
mIoU symétrique / ARI annoté. Le premier partage utilise la graine 6801. La moyenne donne le
résultat attendu si l'on choisit un seul des trois partages au hasard.

| Objet et taille | Premier | Moyenne | Partition représentative |
|---|---|---|---|
| Cafetière, 6 000 | 0,931 / 0,612 / 0,879 | 0,929 / 0,609 / 0,873 | 0,933 / 0,612 / 0,880 |
| Cafetière, 20 000 | 0,364 / 0,494 / 0,597 | 0,738 / 0,564 / 0,768 | 0,927 / 0,600 / 0,855 |
| Chaussure, 6 000 | 0,440 / 0,144 / 0,240 | 0,447 / 0,144 / 0,235 | 0,451 / 0,142 / 0,234 |
| Chaussure, 20 000 | 0,589 / 0,156 / 0,238 | 0,504 / 0,163 / 0,263 | 0,526 / 0,169 / 0,279 |

Sur les 6 000 points imbriqués, l'accord entre densités passe de 0,808 à 0,898 sur
la cafetière et de 0,377 à 0,366 sur la chaussure. Le critère écrit avant la notation
n'est pas tenu, les deux scores annotés de la chaussure reculent à 6 000. Même en
écartant ces scores incertains, la stabilité reste insuffisante. Ne pas adopter E072.

## E070 et E070b. Que peut expliquer la couleur ?

Le K fourni aux k-moyennes est celui prédit par E066. La classe unique et les permutations
gardent leur propre K. Cinq graines par configuration pour les k-moyennes et les
permutations, moyenne des graines puis des neuf configurations à 6 000 points.
Les valeurs sont mIoU symétrique / ARI.

| Entrée | Cafetière | Chaussure |
|---|---|---|
| E066 | 0,609 / 0,873 | 0,144 / 0,235 |
| Position | 0,223 / −0,003 | 0,120 / 0,139 |
| Normale | 0,212 / 0,003 | 0,088 / 0,045 |
| Diffus ajusté hors reflet | 0,291 / −0,029 | 0,187 / 0,312 |
| Médiane hors reflet | 0,282 / −0,046 | 0,186 / 0,302 |
| RVB moyen des photos valides | 0,284 / −0,042 | 0,177 / 0,291 |
| Signatures permutées, avant fusion | 0,312 / 0,097 | 0,015 / 0,000 |
| Signatures permutées, après fusion | 0,318 / 0,090 | 0,015 / 0,000 |
| Classe unique | 0,292 / 0,000 | 0,014 / 0,000 |

- Sur la cafetière, E066 gagne strictement sur les deux mesures dans 9/9 configurations
  face à chacun des témoins. Sur la chaussure, chacun des trois témoins de couleur le
  dépasse dans 9/9. E066 bat chacun des autres témoins dans 9/9. Un témoin recevant K
  ne peut servir de méthode autonome. Les trois couleurs restent des estimations imparfaites,
  notamment sur le métal. Le diffus ajusté est disponible directement pour 5 882 à 5 892
  points et 5 926 à 5 933 points respectivement. Les autres héritent du voisin mesuré.
- Les permutations gardent les masques d'appui, regroupent les points de couverture proche
  et laissent les pics intacts. K moyen passe de 2 à 1,422 avant fusion et 1,311 après
  sur la cafetière. Sur la chaussure, de 12,667 à 1,022 dans les deux cas. Déplacer
  les signatures détruit aussi leur cohérence spatiale. Le recul indique que leur
  emplacement compte, sans isoler une preuve purement physique.

## E071. Ajouter du diffus aux mesures réelles

Reproduction exacte des quatre partitions S28 avant intervention sur le premier tirage
de développement. La teinte grise 0,16 est la moyenne des composantes des deux teintes
à poids égaux. Les motifs n'ont pas nécessairement la même moyenne sur le nuage.
Avec la normale fournie et le masque fixe, la distance moyenne entre signatures
(demi-carré de la norme de la différence) reste sous 3 × 10⁻¹². Tous les ARI valent 1.
Avec écrêtage supplémentaire, les partitions restent identiques. Seulement 12, 11 et 2
mesures changent de masque sur la cafetière, aucune sur la chaussure. On ne peut pas
en tirer une conclusion sur une forte saturation.

Pour le seul terme ajouté, décaler de 1,5° la normale par rapport à celle utilisée en
inférence, sans modifier les masques ni les comptes, donne les ARI E066 suivants.

| Objet | Original/A | Original/B | Original/gris | A/B | A/gris | K original, A, B, gris |
|---|---:|---:|---:|---:|---:|---|
| Cafetière | 0,981 | 0,908 | 0,992 | 0,925 | 0,973 | 2, 2, 2, 2 |
| Chaussure | 0,656 | 0,827 | 0,655 | 0,721 | 0,936 | 14, 12, 14, 12 |

La distance moyenne maximale est plus grande sur la cafetière (0,0280) que sur la
chaussure (0,0095), malgré le meilleur accord de la carte finale. E037 reste identique,
mais uniforme sur la chaussure. E061, E065 et E066 échouent sur la chaussure. La branche
reste large sur la cafetière et locale sur la chaussure, sans fusion effective. Ce test
numérique ne mesure ni l'erreur réelle des normales ni l'effet d'une peinture physique.

## E069. Les grandes zones simulées

Deux surfaces quadratiques avec visibilité et ombres calculées. Deux finitions
diélectriques très différentes, rugosités 0,08 et 0,34. Chaque ligne comporte deux
surfaces uniformes et deux à frontière courbe. On compte les cas réussis sur quatre.
La dernière colonne donne le nombre de différences de drapeau de saturation par rapport
à A, cumulé sur les quatre cas, dans l'ordre B / gris / A2.

| Condition | E037 | E061, E065 et E066 chacun | Locale forcée | Large forcée | Saturation |
|---|---:|---:|---:|---:|---|
| Large, 1,5°, bruit et plafond | 2 | 4 | 3 | 2 | 1 257 / 1 411 / 73 |
| Restreinte, 1,5°, bruit et plafond | 2 | 4 | 0 | 3 | 1 899 / 1 820 / 96 |
| Idéale | 2 | 4 | 2 | 2 | 0 / 0 / 0 |
| Bruit seul | 2 | 4 | 2 | 2 | 0 / 0 / 0 |
| Plafond seul | 2 | 4 | 2 | 2 | 1 234 / 1 408 / 0 |
| Normales à 1,5° seules | 2 | 4 | 2 | 2 | 0 / 0 / 0 |
| Large, 5°, bruit et plafond | 2 | 4 | 2 | 2 | 1 257 / 1 411 / 73 |

Les 112 sorties automatiques conservent E061 sans fusion. Douze A2 sont des copies
exactes de A en l'absence de bruit. ARI minimal contre la cible de 0,993 et entre
peintures ou répétitions de 0,998. E037 retrouve K mais échoue sur chaque cas à deux
matières. Les divisions forcées réussissent 13/28 et 15/28. Les 28 succès automatiques
montrent que la première partition fonctionne sur ces cas, sans valider les divisions.

## E075. Répartir les mêmes poses autrement

Les signatures complètes et les partitions E061 sont identiques pour les deux partages.
Avec 12 poses de chaque côté sur les deux surfaces, le partage équilibré réussit les six
cas avec E061, E065 et E066. Le partage par secteurs en réussit quatre avec E065 et
E066, six avec E061. E037 ne réussit que les deux cas uniformes. Les cas uniformes
et les deux découpes selon y sont inchangés entre les partages pour E066.

Pour les deux coupes selon x, avec la peinture A, les appuis par matière et par moitié
de poses passent de (499, 490) et (434, 430) à (539, 0) et (0, 482) dans la cuvette.
Sur la selle, de (520, 521) et (538, 544) à (561, 0) et (0, 579). Il manque une
matière dans chaque moitié au sens de l'exposition au reflet. La séparation des
centres devient impossible à vérifier. Le code déclenche alors la recherche de divisions.

| Secteurs séparés, coupe selon x | A | B | Gris | A2 | ARI A/B, A/gris, A/A2 |
|---|---|---|---|---|---|
| Cuvette | locale, 1 | locale, 1 | large, 2 | locale, 1 | 1 / 0 / 1 |
| Selle | large, 2 | large, 2 | locale, 1 | large, 2 | 0,928 / 0 / 1 |

Aucune fusion effective. Même les quatre cartes en deux groupes n'atteignent que
0,850 à 0,877 d'ARI contre la cible. Ce partage défavorable est volontaire. Il établit
un mode d'échec sans en estimer la fréquence sous partage aléatoire.

### E075b. Quel facteur suffit ?

On reprend uniquement les deux coupes selon x défaillantes. Les deux sorties de la
condition complète sont reproduites sur chaque forme. Sur ces 32 prédictions, la
branche locale donne toujours un groupe et la branche large deux, sans fusion.
Le tableau donne K pour A puis gris. Quand K change, l'ARI entre peintures vaut 0.
Quand les deux valeurs valent 1, l'accord vaut 1 mais les deux sorties sont fausses.

| Facteurs présents | Cuvette A / gris | Selle A / gris | Différences de masque, cuvette / selle |
|---|---:|---:|---:|
| Aucun | 1 / 1 | 1 / 1 | 0 / 0 |
| Plafond | 1 / 1 | 1 / 1 | 282 / 451 |
| Bruit | 2 / 1 | 2 / 1 | 0 / 0 |
| Bruit et plafond | 2 / 1 | 2 / 1 | 278 / 445 |
| Erreur de normale | 1 / 2 | 1 / 1 | 0 / 0 |
| Erreur de normale et plafond | 1 / 2 | 2 / 1 | 282 / 451 |
| Erreur de normale et bruit | 1 / 2 | 1 / 1 | 0 / 0 |
| Les trois | 1 / 2 | 2 / 1 | 278 / 445 |

Le bruit seul suffit sur les deux formes, avec les mêmes tirages aléatoires dans A
et gris et des masques identiques. L'écart type est 0,00035 + 0,007 fois l'intensité.
Les termes constant et proportionnel n'ont pas été séparés ici. L'erreur de normale
seule suffit sur la cuvette. Le plafond seul ne provoque aucune bascule, mais il en
provoque sur la selle en présence d'une erreur de normale. La distance moyenne des
signatures complètes entre A et gris est inférieure à 5 × 10⁻¹¹ dans le cas idéal,
de 0,025 et 0,021 avec bruit seul, de 0,16 et 0,07 avec erreur de normale seule.

Sur ces mêmes cas, E061 a un accord A/gris d'au moins 0,977. Il prédit trois groupes
au lieu de deux dans le cas idéal et avec le plafond seul (ARI matière de 0,734 à
0,762). Dans les six autres conditions il prédit deux groupes avec ARI d'au moins
0,932 à l'arrondi. Un retour automatique vers E061 en absence d'appuis ne suffirait
donc pas non plus. Les résultats portent sur deux géométries et une graine, sans B ni A2.

## E073. À quelle étape disparaissent les petites zones ?

3 000 points par surface, inclusion centrale à position fixe sur la cuvette et la selle.
On inverse le fond et l'inclusion. L'IoU minimale de l'inclusion sur les quatre acquisitions
doit atteindre 0,50 en plus du critère de base.

| Taille | Cas réussis par E061, E065 et E066 chacun | Plus faible IoU d'inclusion |
|---|---:|---:|
| 9 points, 0,3 % | 0/4 | 0 |
| 30 points, 1 % | 0/4 | 0 |
| 90 points, 3 % | 4/4 | 0,956 |
| 300 points, 10 % | 4/4 | 0,977 |

100 % des points sont des appuis. Les 88 sorties automatiques conservent E061. L'ARI
entre peintures reste au moins à 0,987, y compris lorsque la région disparaît. Les six
témoins uniformes ou à rugosité continue restent entiers. E037 échoue sur toutes les
inclusions et sur les deux gradients. Le minimum de 3 % des divisions n'intervient
jamais. Dès la recherche des modes, E061 exige ici 45 voisins encore disponibles dans
l'espace des signatures. Une région isolée de 30 points ne peut pas les fournir seule.
Le minimum porte sur la découverte d'un centre, sans imposer une taille finale.

### E073b. Retirer le minimum proportionnel

E073b reproduit exactement les 88 partitions E061 initiales. À 9 et 30 points,
un seul centre est découvert avant le contrôle de couverture. Avec le plancher de
quatre, il y en a deux dans chacune de ces 32 acquisitions. La colonne « vérifié »
exige ensuite au moins cinq appuis par groupe dans chaque moitié et une séparation
suffisante des signatures, sinon on reprend E061.

| Couverture et taille | E061 | Plancher seul | Plancher vérifié |
|---|---:|---:|---:|
| Large, 9 | 0/4 | 0/4 | 0/4 |
| Large, 30 | 0/4 | 4/4 | 0/4 |
| Restreinte, 9 | 0/4 | 4/4 | 4/4 |
| Restreinte, 30 | 0/4 | 4/4 | 4/4 |
| Deux couvertures, 90 et 300 | 16/16 | 16/16 | 16/16 |
| Deux couvertures, témoins et gradients | 12/12 | 12/12 | 12/12 |

En couverture large, pour les 30 points, IoU minimale de 0,967 après retrait du minimum
proportionnel. Les 30 sont exposés dans la seconde moitié des vues et aucun dans la première.
Toutes les propositions sont alors rejetées. À 9 points, le contrôle interne de couverture
d'E061 retire déjà un des deux centres dans 5/16 acquisitions. En couverture restreinte,
les petites zones sont entièrement exposées dans chaque moitié. Le tirage des points,
la répartition des poses et le bruit diffèrent aussi entre les lots. On ne peut pas
attribuer l'écart de performance à la seule étendue du champ.

Le gain vérifié était requis sur les deux lots. Le critère échoue. **E073c, transfert
conditionnel de la variante sur photos, n'a donc pas été lancé.**

En relisant uniquement les entrées d'E068, on peut compter combien de points de
laiton restent disponibles pour rechercher un centre. L'ordre des trois tirages est conservé.

| Densité | Annotés laiton | Appuis toutes poses | Dans la recherche des modes | Minimum de voisins |
|---|---|---|---|---:|
| 6 000 | 17, 19, 16 | 9, 9, 7 | 9, 9, 7 | 49 |
| 20 000 | 51, 61, 62 | 20, 26, 26 | 7, 9, 13 | 60 |

Le sous-échantillonnage interne à 4 000 appuis absorbe une grande partie du gain de
densité. **Un centre formé uniquement de laiton ne peut pas être découvert par E061
sur ces six tirages.** Des voisins d'autres matières pourraient encore contribuer à
un centre mixte. Ce comptage ne prouve ni l'absence de signal dans les LED, ni la
possibilité de distinguer le laiton une fois le minimum abaissé. À 20 000, chaque
moitié dispose pourtant de 12 à 25 points de laiton exposés avant sous-échantillonnage.
Les branches de division ont en outre un plancher de 600 points à cette densité.

## E074. Une vue, une trame et un motif peint

Plaque lambertienne de synthèse avec intégration sur huit positions par pixel,
sans ombres portées ni spéculaire textile. La géométrie fournie est plane. À gauche
ou à droite, une variation lente de pente et une trame fine ont la même amplitude.
Deux groupes de 15 LED donnent deux estimations de pente. Le témoin ponctuel mesure
leur produit scalaire. Le voisinage mesure leur covariance, éventuellement après
soustraction d'un plan ajusté aux pentes. Un seuil fixe de tan²(1°) donne une ou deux
classes. Ce test est limité à deux régimes et n'évalue pas un nombre arbitraire de matières.

À la justesse et à la stabilité s'ajoute un F-score des frontières d'au moins 0,90
dans chaque acquisition, avec une tolérance de 0,50 mm entre milieux d’arêtes. Les témoins sans séparation
doivent rester en un seul groupe. La petite fenêtre a une demi-largeur de 0,50 mm,
la grande de 1 mm. Une fenêtre complète se décale au bord.

| Variante | Mixtes initiaux /48 | Uniformes initiaux /120 | Mixtes réservés /96 | Uniformes réservés /168 |
|---|---:|---:|---:|---:|
| Point seul | 0 | 10 | non mesuré | non mesuré |
| Petite fenêtre avec réflexion | 6 | 39 | 8 | 44 |
| Petite fenêtre complète | 6 | 56 | 14 | 90 |
| Grande fenêtre complète | 13 | 76 | 0 | 118 |
| Grande fenêtre et retrait affine | 0 | 96 | 90 | 151 |

La variante affine satisfait la règle exploratoire d'E074b sur les périodes réservées.
Sur les scènes mixtes, ARI moyen de 0,920 et F-score moyen de 0,290 au départ, contre
0,974 et 0,992 sur la réserve. Les pentes, les périodes et la phase à la frontière
changent ensemble entre ces deux séries. L'écart de succès ne peut pas être attribué
à la fréquence de la trame seule.

### E074c. Localisation de la frontière

Croisement complet de 360 configurations, une graine de bruit et l'orientation initiale.
Le tableau donne le nombre de succès, en ajoutant ou non la contrainte de frontière.

| Pente maximale | Sans frontière | 0,25 mm | 0,50 mm, principal | 1 mm |
|---|---:|---:|---:|---:|
| 2°, sur 120 | 26 | 7 | 11 | 16 |
| 3,5°, sur 120 | 120 | 44 | 100 | 112 |
| 7°, sur 120 | 120 | 4 | 38 | 120 |
| Total sur 360 | 266 | 55 | 149 | 248 |

À 7°, on passe de **0/24** à la phase 0 à **24/24** à 0,7 radian, puis 14/24,
0/24 et 0/24 à 1,4, 2,1 et 2,8 radians. À l'inverse, les périodes lentes de 16
et 24 mm donnent 74/180 et 75/180 au total. À faible pente, le critère global échoue
souvent avant même de regarder les frontières. À forte pente, tous les cas passent
le critère global mais la localisation limite le résultat. Garder la tolérance de 0,50 mm.
Il reste à séparer détection et localisation et à confronter le signal au masque
géométrique et à E052 avant toute conclusion sur une chaussure réelle.

## Suite proposée

1. **Évaluer la décision de conserver ou de remplacer E061.** Distinguer une séparation
   mal mesurée faute d'appuis d'une séparation effectivement faible. Dans le premier
   cas, répartir les poses en équilibrant les directions et l'exposition au reflet,
   sans annotation et sans imposer de coupe. Dans le second, mesurer l'incertitude de
   la décision sur plusieurs partages. Mettre à l'épreuve sur d'autres axes de coupe,
   angles de secteurs et matières plus proches, avec des témoins uniformes. Demander
   le critère complet d'E069, publier les cas sans appui et l'activation des branches.
   Le défaut de couverture d'E075 ne suffit pas à expliquer la cafetière, dont les
   deux groupes ont des appuis. Ne pas déplacer le seuil de 0,72 sur ce seul exemple.
2. **Isoler la sensibilité à la couleur.** Croiser bruit additif seul, bruit proportionnel seul et combinaison avec
   plusieurs graines, d'abord à masque fixe et normales exactes, puis avec les erreurs
   de normales et la saturation. Conserver les conditions idéales où les solutions
   stables sont fausses. Rejouer le contrôle de couleur et A2 sur tout changement.
3. **Séparer les petites pièces et le relief.** Tester un minimum fondé sur les mesures
   réellement disponibles dans les deux moitiés. À points, bruit et vues fixes, faire
   varier uniquement le partage. Comparer à un échantillonnage qui réserve des appuis
   locaux aux petites pièces. Vérifier la préservation des témoins uniformes et les
   contrastes entre métaux. Pour les trames, estimer la
   position d'une transition après détection, avec des phases et orientations inédites,
   une rugosité continue et des limites obliques. Conserver 0,50 mm et les uniformes.
4. **Préparer la validation MARTINE sans consulter les sorties.** Sur `plate`, faire
   préciser l'uniformité de l'émail décoré, le dessous et les ruptures incertaines.
   Sur `straw_hat`, distinguer tressage, ruban, liserés, coutures et zones douteuses.
   Deux lectures indépendantes des prédictions et l'une de l'autre, puis mesure de
   leur accord avant arbitrage. Conserver séparément les désaccords et le sans-avis.
   L'annotation initiale du ruban dépend de sa couleur. Un témoin RVB reste indispensable.
   Ne pas choisir une classe uniquement parce qu'une teinte change.
5. Avant le premier test, figer le code, les poids, les graines, le masque de référence
   et les métriques du [plan initial](revue-e067-martine.md#plan-proposé-dans-lordre).
   Noter le ruban et les fausses frontières de l'émail à part. Contrôler la part
   extrapolée et sans avis. À défaut d'accord humain, limiter les scores aux zones
   consensuelles et fournir leur couverture. Une version ≥ 1 dans les fichiers ne
   garantit pas cet accord. Garder la chaussure hors de cette sélection.

## Reproduire

Depuis le dossier de la méthode. Même environnement que S28. Définir
`MATERIALS_SEG_DATA` sur la racine des données. Utiliser les tables `derived/mesures`
de 50 000 points de S28 et le masque transparent des briques, les références v1
publiées de la cafetière et de la chaussure, ainsi que l'archive de développement
`runs/E066/developpement` pour le contrôle d'identité d'E071. Consulter les fiches
E063, E065 et E066 pour les construire. Le réseau est `runs/E055/moyen-g55/meilleur.pt`,
SHA-256 `f93cf12bcba3cd9f144255f7876ce02fb67f3a5f2a3da9405e0b82c33c4e4ce7`.
Les sorties restent locales dans `runs`. Pour un rejeu neuf, utiliser des dossiers
E068 à E075 absents. Plusieurs commandes reprennent les archives existantes.

| Essai | Commit du calcul | Module dans `matseg` |
|---|---|---|
| E068 | `8327c6a`, notation `02a3b4b` | `stabilite_s29` et `noter_s29` |
| E068b | `7bdd19f` | `bascule_s29` |
| E069 | `6757fa6`, notation `02a3b4b` | `courbes_s29` et `noter_s29` |
| E070 et E070b | `041ce8c` et `1b24bab` | `temoins_s29` et `couleurs_s29` |
| E071 | `768e35c` | `ajout_s29` |
| E072 | `3c7afa6` | `representant_s29` |
| E073 | `7f77978`, notation revérifiée à `5d74922` | `inclusions_s29` |
| E073b | `5d74922` | `petits_modes` |
| E074, E074b et E074c | `3858595`, `34673d3` et `1aa9ebd` | `trame_s29`, `trame_affine` et `phase_s29` |
| E075 et E075b | `e0bf3cd` et `26cc7c5` | `secteurs_s29` et `facteurs_s29` |
| Figure et tableaux | `bb36aea` | `planche_s29` |

Commandes PowerShell regroupées dans l'ordre des dépendances. Les données réelles
ont été traitées objet par objet à mesure de la disponibilité des prédictions.
Les scripts de notation lisent les sorties enregistrées. Les expériences complémentaires
ont été décidées après les constats indiqués dans le suivi.

```powershell
$env:MATSEG_HF_REVISION = "labels-v3"
$env:OPENBLAS_NUM_THREADS = "1"
$env:MPLCONFIGDIR = Join-Path $env:TEMP "matseg-mpl"
$py = ".venv/Scripts/python.exe"
$objets = "moka_pot_d8", "sneakers_d4", "rock_d8", "lego_d8"
$cas = "large", "restreint", "ideal", "bruit", "plafond", "normale", "severe"
& $py -u -m matseg.stabilite_s29 @objets
& $py -u -m matseg.courbes_s29 @cas
& $py -m matseg.noter_s29 @cas
foreach ($nom in $objets) {
    & $py -m matseg.representant_s29 predire $nom
    & $py -m matseg.noter_s29 $nom
    & $py -m matseg.representant_s29 noter $nom
}
foreach ($nom in "moka_pot_d8", "sneakers_d4") {
    foreach ($module in "matseg.temoins_s29", "matseg.couleurs_s29") {
        & $py -u -m $module predire $nom
        & $py -m $module noter $nom
    }
}
$modules = "ajout_s29", "inclusions_s29", "petits_modes", "trame_s29", "trame_affine",
           "phase_s29", "secteurs_s29", "facteurs_s29"
foreach ($module in $modules) {
    & $py -u -m "matseg.$module" predire
    & $py -m "matseg.$module" noter
}
$env:OMP_NUM_THREADS = "2"
& $py -u -m matseg.bascule_s29 predire
& $py -m matseg.bascule_s29 noter
& $py -m matseg.planche_s29
& $py -m pytest -q -rs
```

`runs/E068/comparaison.png` montre les trois partages sur le premier tirage dense.
`cellules.csv` contient les mesures et la marge de votes, y compris les versions
à deux et trois matières de la cafetière. `accords.csv` compare les partitions
sur le noyau et sur les intersections complètes. `regions.csv` détaille exposition,
zones annotées et pièces en plastique. Les fichiers `bilan.json` et les fichiers
par forme dans les dossiers des essais conservent les scores individuels.
