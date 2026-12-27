# Bilan de la seconde nuit : le réel annoté, 10 000 scènes, une carte par objet

Nuit du 2026-12-26 au 2026-12-27, branche `exp/E085-reel-et-surface`, fiches E085 à E094 de [`TRACKER.md`](TRACKER.md). Lisible sans avoir rien suivi.

## L'essentiel

1. **Pour la première fois, nos réseaux sont notés sur de vrais objets annotés.** Surprise : t13, un vieux réseau, y battait tous ceux de la veille.
2. **Dix fois plus de scènes font un vrai progrès sur la cafetière.** La carte 3D de `moka_pot` atteint 0,96 et 0,95 sur deux graines. Lus au même niveau de décision, les réseaux d'hier réunis font 0,84 et t13 0,87.
3. **Ce progrès ne s'étend pas à la chaussure, notre preuve finale.** Sur `sneakers`, le réseau conseillé fait 0,30 par vue et 0,28 en carte 3D, contre 0,39 et 0,41 pour t13.
4. **Sur les quatre objets, nous arrivons donc à la hauteur de t13, sans le dépasser** : 0,555 contre 0,572 par vue, 0,589 contre 0,595 en carte 3D. Les réseaux d'hier étaient à 0,44.
5. **La suite n'est pas 30 000 scènes du même genre.** Ce qui bloque encore n'a pas bougé avec dix fois plus de scènes.

Les notes sont des ARI : 1 veut dire que la carte est celle de l'annotation, 0 qu'elle ne vaut pas mieux que le hasard.

## Les six objectifs

| Objectif | Seuil, figé avant | Résultat | Verdict |
|---|---|---|---|
| 1. Note de départ et seuils | avant tout entraînement | quatre objets, six méthodes, seuils écrits à 22:15 | **atteint** |
| 2. Scènes et couverture | environ 10 000, `moka_pot` 10 % plus proche, aucun objet dégradé de plus de 3 % | 9 973 scènes, `moka_pot` 10,0 % plus proche, mais la sphère mate recule de 5 % | scènes **atteint**, couverture **manqué** |
| 3. Meilleurs réseaux | 0,913 sur `dev2`, sans perdre sur le réel | 0,889 et 0,886, soit 0,888. Sur le réel : 0,555 contre 0,435 | `dev2` **manqué**, réel **atteint** |
| 4. Accord entre poses | 0,75 sur `moka_pot`, 0,60 sur `sneakers` | 0,59 et 0,42 | **manqué** |
| 5. La carte 3D bat la lecture par vue et t13 | 0,57 et 0,60 | 0,589. Elle bat la lecture par vue (0,555), pas la carte de t13 (0,595, soit 0,60 arrondi dans le seuil) | **manqué de peu** |
| 6. Faut-il 30 000 scènes ? | une réponse claire | non, voir plus bas | **répondu** |

`dev2` lui-même est fragile : N et N2, relus cette nuit, n'y font plus que 0,874 au lieu de 0,893. Face à eux par la même chaîne, le gain est de 0,014.

## Les notes sur les vrais objets

Par vue, puis en une seule carte 3D. `sneakers` a été lu une fois au départ et une fois à la fin, le réseau conseillé étant déjà choisi.

| | `moka_pot` | `minotaur` | `buddha` | `sneakers` | moyenne |
|---|---|---|---|---|---|
| couleur seule | 0,02, 0,12 | 0,42, 0,36 | 0,30, 0,34 | 0,29, 0,38 | 0,25, 0,30 |
| t13 | 0,79, 0,87 | 0,14, 0,12 | 0,97, 0,98 | 0,39, 0,41 | **0,57, 0,59** |
| N (hier) | 0,26, 0,29 | 0,17, 0,13 | 0,93, 0,97 | 0,36, 0,43 | 0,43, 0,46 |
| N2 (hier) | 0,53, 0,73 | 0,08, 0,05 | 0,98, 0,98 | 0,17, 0,17 | 0,44, 0,48 |
| **P1, conseillé** | 0,78, **0,96** | 0,16, 0,13 | 0,98, 0,98 | 0,30, 0,28 | 0,55, 0,59 |
| P2, autre graine | 0,71, 0,95 | 0,16, 0,15 | 0,97, 0,98 | 0,38, 0,30 | 0,55, 0,59 |

Les cartes 3D de N, N2 et t13 sont ici au niveau de décision de chacun, comme au départ. Au même niveau (0,5) et par une seule chaîne, la moyenne des trois objets de développement est de 0,65 pour N et N2 réunis, 0,66 pour t13 et 0,69 pour P1. L'avance de P1 est donc réelle mais modeste, et vient toute de `moka_pot`.

Quatre objets, c'est peu : un écart de quelques centièmes entre deux lignes ne prouve rien.

## D'où vient le gain

- **Du nombre de scènes.** Même recette et même nouvelle loi, 1 000 scènes (Q) contre 10 000 (P1, P2) : de 0,49 à 0,64 et 0,61 par vue sur les trois objets de développement. Q avait appris ses scènes par cœur.
- **Pas de la nature des scènes seule.** À 1 000 scènes, la nouvelle loi (Q) vaut l'ancienne (N et N2). **Ce qu'on ne sait pas** : 10 000 scènes de l'ancienne loi auraient peut-être suffi. Ce bras n'a pas été fait.
- **Presque pas des mesures ajoutées.** Le même réseau, lu sans elles, perd 0,02 sur le réel et rien sur `dev2`.
- **Pas de la durée.** 6 000 pas de plus sur les mêmes scènes n'apportent rien.

## Ce qu'on a compris

1. **La cafetière était mal copiée à cause de notre façon de régler.** Ajuster pixel à pixel éteignait les reflets et rendait l'aluminium deux fois trop sombre. Corrigé, avec du grain, des taches et des rayures tirés au hasard. Réglée point par point, la copie passe de 0,225 à 0,182 d'erreur, loin des 0,150 visés. Avec des taches tirées au hasard, comme dans nos scènes, l'erreur reste à 0,23 : une tache au hasard ne tombe jamais au bon endroit. C'est l'aspect qui est bien plus juste.
2. **Le grain du rendu ne trompe pas le réseau** : deux tirages donnent des cartes d'accord à 0,97. Le débruitage est abandonné.
3. **La façon de réunir les vues compte peu.** Neuf approches comparées, aucune ne bat la moyenne simple. Réunir les vues aide beaucoup, la règle choisie non. Une erreur partagée par la plupart des vues ne se corrige pas après coup.
4. **Lire 24 photos par pose au lieu de 8 aide un peu partout** avec P1 (accord sur `moka_pot` de 0,61 à 0,71), sans passer les seuils fixés. À reprendre.
5. **`minotaur` : le marbre et la patine sont confondus par tous nos réseaux, qui en sont sûrs.** Tous deux sont très sombres, un cas presque absent de nos scènes. Nous avons fabriqué 561 scènes très sombres. En simulation, le manque est comblé (0,69 à 0,76). Sur la vraie photo, rien ne change. Notre simulateur ne montre donc pas encore ce qui
   distingue vraiment ces deux matières.

## Ce qui a échoué

- La preuve finale : `sneakers` ne progresse pas, et la carte 3D y fait un peu moins bien que la lecture par vue.
- `minotaur` reste à 0,16. Une simple segmentation par la couleur y fait 0,42.
- Les scènes très sombres, le débruitage, le choix automatique du nombre de matières, la moyenne de P1 et P2.
- La couverture du réel, et l'accord entre poses.
- Le pilotage : le fil principal a dépassé 400 000 tokens de contexte, le double de la cible. Des processus orphelins ont ralenti la production.

## Faut-il 30 000 scènes ?

**Non, pas du même genre.** De 1 000 à 10 000 scènes, le contrôle simulé gagne 0,04. En prolongeant cette pente, ce qui est une supposition, tripler donnerait environ 0,02. Et les deux vrais échecs, `sneakers` et `minotaur`, n'ont pas bougé avec dix fois plus de scènes. Je conseille, dans l'ordre :

1. **Apprendre aussi sur de vraies photos, sans annotation.** Un même point vu de deux poses a la même matière : cela suffit pour entraîner sur les autres objets de MARTINE et sur OpenIllumination. C'est la piste la plus directe contre l'écart entre simulé et réel, et contre les cartes qui changent d'une pose à l'autre. À écarter de l'entraînement : les objets annotés.
2. **Annoter cinq à dix vrais objets de plus.** Avec quatre, on ne sait plus départager deux réseaux proches. `sneakers` a servi deux fois et s'use comme preuve.
3. **Copier de près deux cas ratés**, comme pour la cafetière : pierre polie contre patine, et tissus blancs contre cuir blanc. Vérifier que le réseau se trompe aussi sur la copie avant de produire quoi que ce soit.
4. **Refaire la lecture à 24 photos** avec un réseau entraîné sur plus de scènes à 24 vues ou plus.

Vulcan servirait mieux à cela qu'à produire 30 000 scènes.

## Où tout se trouve

- Réseau conseillé : **P1**, décalage 0,5, carte 3D par la moyenne des vues au niveau 0,5. Garder t13 pour les objets faits de tissus.
- Poids, 10 000 recettes, 500 scènes et contrôles : dépôt de données public, dossier `surface-e085/` (9,7 Go). Cinq scènes sur cinq se refont à l'identique depuis leur recette.
- Évaluer un nouveau réseau : `bash labo/reel/evaluer.sh <nom> <poids> --controle <dossier>`, en 5 à 20 minutes.
- **Coût** : 20,14 € HT, une L40S pendant 14 h 23 (calculé sur la durée). Machine supprimée le 2026-12-27 à 11:02, vérifié par l'API.
