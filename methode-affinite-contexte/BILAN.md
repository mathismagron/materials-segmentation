# Bilan de la mission du 2026-12-24

Lisible sans avoir rien suivi. Le détail, échecs compris, est dans [`TRACKER.md`](TRACKER.md), fiches E020 à E037. Le plan pour le
cluster est dans [`VULCAN.md`](VULCAN.md).

## En bref

La méthode reçoit les photos d'un objet sous plusieurs éclairages et rend une carte de ses matières, sans connaître leur nombre.
Le but était de porter son score global S de 0,58 à 0,90. S est la moyenne de sept notes sur des objets de développement.

**La cible n'est pas atteinte.** S passe de 0,580 à **0,715** sans nouvel entraînement, en changeant la façon de lire et de décider du réseau
t13. Ce gain vient surtout d'un objet, le bol, et `lego` y perd beaucoup. Sur d'autres poses des scènes réalistes, aucun gain n'est détecté
(0,795 contre 0,790).

**Sur des scènes neuves, le résultat est net.** Neuf scènes de synthèse ont été fabriquées et scellées avant tout essai, puis notées une seule
fois à la fin. La version finale y obtient **0,959 d'ARI et trouve le bon nombre de matières 27 fois sur 27**, contre 0,831 et 19 pour la
version précédente, et 0,409 pour SAMa. Ces scènes ont des formes simples et des matières franches. Elles ne disent rien des vrais objets.

![Verdict gelé](figures/verdict.png)

*De gauche à droite : photo, vérité, ancienne version, version finale, SAMa.*

## Ce qui marche

1. **Décider en deux temps** (E029). Au lieu de chercher la meilleure partition cellule par cellule, on découpe trop, puis on réunit
   les régions selon leur ressemblance moyenne. Une petite zone très sûre d'elle n'attire plus ses voisines une à une.
2. **Ranger les cellules selon le critère de la partition** (E030). Le code défaisait une partie du travail à la dernière étape. Avec
   t13, cette correction fait passer S de 0,645 à 0,702, sans rien réentraîner.
3. **Lire à la taille d'entraînement** (E020). La grille est ramenée à 176 cellules de côté. Des trois corrections essayées pour lire
   plus fin, aucune ne la remplace.
4. **Un autre appareil** (E037). Sur cinq objets de DiLiGenT-MV (96 lumières lointaines au lieu de 30 LED proches), la méthode donne des
   cartes plausibles sans aucun réglage. C'est un jugement à l'œil, ce jeu n'a pas d'étiquettes de matière.

![Un autre dispositif](figures/autre_dispositif.png)

*Photos : DiLiGenT-MV, Li et al. 2020, CC BY-SA 4.0. Cartes : quatre versions de la méthode.*

## Ce qui surprend

- **Le simulateur était trop simple, et c'était sa géométrie** (E023). Sur des formes simples, tous nos réseaux atteignent 0,91 à 0,95. Sur
  de vrais modèles 3D habillés des mêmes matières, ils tombent à 0,67 à 0,73, avec les mêmes erreurs que sur les vraies photos.
- **Mais combler ce trou aide peu le réel** (E025). L'entraînement sur ces modèles fait monter la simulation de 0,73 à 0,83, et S de 0,01
  seulement. Il apprend même à ignorer les cadres fins de `s11`, que l'ancien réseau voyait.
- **Un réseau seize fois plus gros ne fait pas mieux** (E026), à nombre de pas égal et sur les mêmes scènes.
- **Aucun entraînement n'a été retenu** (E036). La meilleure recette donnait S = 0,739. Refaite avec une autre graine, elle donne 0,682. La
  moyenne des deux vaut 0,718, à peine plus que le réseau de départ (0,712).
- **S est bruité.** Changer les essais de symétrie le fait varier de 0,01 à 0,02, et un seul objet comme `lego` de 0,1. Plusieurs « gains »
  annoncés en cours de route n'en étaient pas. Le suivi dit lesquels.

## Ce qui est mort, et pourquoi

| Idée | Résultat |
|---|---|
| Positions ou attention remises à l'échelle (E020) | +0,012 et -0,038 de S à huit essais. Le débat avait vu mieux avec deux essais |
| Recalage entre maillage et photo comme cause principale (E021) | Un demi-pixel casse t13 en simulation, mais les vraies photos ne sont décalées que d'environ un quart de pixel |
| Choisir la meilleure méthode du groupe pour chaque objet | Même un choix parfait ne donne que 0,765 |
| Grille grossière qui décide, grille fine qui range (E024) | Trois essais, jamais au-dessus du seuil |
| Caler le décalage en simulation (E027) | Gain moyen de 0,023, mais t13 perd deux poses du bol |
| Perte directe sur la partition (E028) | +0,005 en simulation, S en baisse |
| Blocs décalés d'un essai à l'autre (E031), regroupement avant les descripteurs (E034) | Dans le bruit ou en baisse |
| Moyenne uniforme de tous les réseaux (E033) | 0,70 et 0,68 |
| Entraîner aussi à 320 cellules (E035) | S de 0,564, le bol retombe à zéro |

## Les limites

- **Deux objets portent les deux tiers du manque** : `lego`, où quelques briques à tenons sont mises à part, et `sneakers`, dont les 15
  matières, presque toutes blanches, se distinguent mal.
- **Le niveau de coupe reste propre à chaque objet.** `lego` voudrait réunir plus, le bol moins. Aucun réglage commun ne sert les deux.
- **Plafond estimé de cette lecture : S autour de 0,83** [supposé, critique d'un agent neuf].
- **S est un score de développement.** Ses objets ont guidé tous les choix, avant et pendant la mission.
- **Le verdict gelé n'a que des scènes de synthèse**, donc rien n'y juge les vrais objets. Son écart avec l'ancienne version va de 0,01 à 0,25
  selon les scènes retirées, et vient de cinq cas sur 27.

## La suite

1. **Pas de long entraînement d'un bloc sur Vulcan.** Au plus un demi jour-GPU pour huit graines courtes, et on s'arrête si leur moyenne ne
   gagne rien ([`VULCAN.md`](VULCAN.md)).
2. **Lire plus de vues.** À 24 vues au lieu de 8, le bol passe de 0,81 à 0,95, le banc de 0,88 à 0,90 et `lego` de 0,36 à 0,71, sans
   entraînement. `moka_pot` recule de 0,88 à 0,85. S est défini à huit vues, donc ce gain n'y entre pas.
3. **Annoter deux ou trois vrais objets de plus.** Sans eux, on ne peut ni vérifier un progrès sur le réel, ni séparer le bruit du gain.
4. **Changer la loi avant la durée** : matières translucides, cadres fins, bruit de vraies photos. Une chose à la fois.

**Pour le socle** : le tableau « Méthodes » de `PROJET.md` donne encore les scores de t09 pour cette méthode. À mettre à jour par une demande
de fusion séparée.
