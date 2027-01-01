# Bilan de la sixième phase : les chaussures, et n'importe quel appareil

Du 2026-12-31 au 2027-01-01, branche `exp/E230-chaussures`, fiches E230 à E252 de [`TRACKER.md`](TRACKER.md). Suite de [`BILAN_NUIT5.md`](BILAN_NUIT5.md). Lisible sans avoir rien suivi.

Les notes sont des ARI : 1 veut dire que la carte est celle de la vérité, 0 qu'elle ne vaut pas mieux que le hasard. Une matière est « pure » quand 80 % de sa surface tient dans un groupe, et que ce groupe est fait d'elle à 80 %.

## L'essentiel

- **Le but n'est pas atteint.** Aucune chaussure n'a zéro faute, et `sneakers`, la seule vraie, n'a pas progressé.
- **Sur des chaussures de synthèse jamais vues, la nouvelle version gagne, et c'est prouvé.** Douze chaussures scellées, sous deux appareils, lues une seule fois : **0,946**, contre 0,915 pour la chaîne figée et 0,823 pour t13. La pire fait 0,877, contre 0,605 et 0,387. 111 matières pures sur 134, contre 103 et 74.
- **Sur de vraies photos, elle ne gagne pas.** Cinq vrais objets, lus deux fois de zéro avec le même résultat : 0,94 pour la chaîne figée, 0,91 pour G5, 0,87 pour G4. Sur `sneakers` : 0,75, 0,71 et 0,72. **Sur des photos prises comme MARTINE, je conseille donc de garder la chaîne figée.**
- **Sur un autre appareil, elle gagne nettement, avec peu d'objets.** Cinq objets d'OpenIllumination : 0,72 contre 0,40. Le chapeau `obj_18` passe de −0,01 à 0,99, le hérisson de 0,02 à 0,97. Mais le champignon baisse de 0,92 à 0,66, et la baleine reste fausse.
- **Elle est bien plus simple** : deux avis au lieu de onze, trois à cinq fois plus rapide.
- **Le mur est le réel, et il n'est pas seulement visuel.** Sur MARTINE et Bonn, la tête visuelle trie presque aussi bien le réel que la synthèse (0,91 et 0,93 d'aire). L'avis physique, lui, s'effondre (0,84 et 0,92), surtout sur le métal et le brillant.
- **Agrandir ne sert à rien**, et aucun entraînement visuel n'a passé son critère en petit. Le plan Vulcan le dit, et propose autre chose.

## Quelle version utiliser

| Vos photos | Version | Pourquoi |
|---|---|---|
| lampes du côté de la caméra, comme MARTINE ou Bonn | **la chaîne figée, `chaine_p9zq`** | 0,94 contre 0,91 (G5) et 0,87 (G4) sur nos cinq vrais objets. Elle y a été réglée pendant quatre missions, ce qui la flatte |
| lampes tout autour de l'objet, comme OpenIllumination ou OLATverse | **G5, `chaine_G5`** | 0,72 contre 0,40. G5 et G4 y sont à égalité, et G5 fait mieux que G4 sur le réel |
| chaussures de synthèse, ou beaucoup d'objets à lire vite | **G4, `chaine_G4`** | 0,95 contre 0,92 sur les chaussures scellées, trois à cinq fois plus rapide |

## Ce qui est prouvé, et ce qui ne l'est pas

| | Ce que l'on peut dire | Sur quoi cela repose |
|---|---|---|
| **Prouvé** | G4 bat la chaîne figée (+0,031, de +0,002 à +0,066) et t13 (+0,123, de +0,065 à +0,190) sur des chaussures de synthèse jamais vues | douze chaussures scellées, vingt-quatre lectures, une seule ouverture, attentes écrites avant |
| **Prouvé** | elle tient aussi sous des lampes tout autour, en photos 8 bits et sur un maillage reconstruit : 0,939 contre 0,897 | les mêmes, appareil (b) |
| Pas prouvé | un gain sur une vraie chaussure. `sneakers` dit même l'inverse, dans le bruit | une seule vraie chaussure, et elle a guidé quatre missions |
| Pas prouvé | que G5 vaut mieux que G4 ou que la chaîne figée sur de vraies photos | cinq objets, tous de développement |
| Pas prouvé | qu'elle tient sur n'importe quel appareil | cinq objets d'OpenIllumination, tous de développement, dont deux échouent |
| Pas atteint | zéro faute là où la vérité est sûre | sur les scellées, 23 matières sur 134 ne sont pas pures |
| Pas atteint | des contours à 0,5 mm partout : F de 0,90 sous l'appareil de MARTINE, 0,71 sous l'autre | les mêmes |
| Pas atteint | 98 % sur le reste : 0,932, contre 0,948 pour la chaîne figée | vingt-trois autres objets |

## Les notes, des photos à la carte, par une seule commande

ARI moyen, et la pire note entre parenthèses.

| | t13 | chaîne figée | G4 | G5 |
|---|---|---|---|---|
| **Chaussures, synthèse, scellées** : douze, deux appareils | 0,823 (0,387) | 0,915 (0,605) | **0,946 (0,877)** | 0,941 (0,837) |
| Chaussures, synthèse, de développement : dix-sept | 0,728 (0,136) | 0,829 (0,144) | **0,907 (0,747)** | 0,885 (0,619) |
| **Chaussure, vraie photo** : `sneakers`, zone de réglage | 0,522 | **0,745** | 0,723 | 0,707 |
| **Autres objets, vraies photos** : `moka_pot`, `minotaur`, `buddha`, `plate` | 0,739 (0,112) | **0,985 (0,966)** | 0,906 (0,804) | 0,960 (0,885) |
| Autres objets, synthèse : dix-neuf | non relu | **0,946** (0,542) | 0,937 (0,788) | non lu |
| **Autre appareil, vraies photos** : cinq d'OpenIllumination | 0,458 sur quatre | 0,404 (−0,011) | **0,721 (0,093)** | **0,721 (0,093)** |
| Autre appareil, mêmes matières : `minotaur` et `buddha` sous des flashs tout autour | 0,547 | 0,932 | 0,928 | **0,982** |

Quatre notes de la chaîne figée sur les peluches et sept sur les chaussures de développement viennent des lectures de la veille. Les `dev2` et `dev3` de la chaîne figée viennent de la cinquième phase (E226).

| Chaussures scellées | t13 | chaîne figée | G4 | G5 |
|---|---|---|---|---|
| matières pures sur 134 | 74 | 103 | 111 | **112** |
| contours à 0,5 mm (F), lampes côté caméra, puis tout autour | 0,758, 0,549 | 0,867, 0,677 | **0,903, 0,712** | 0,903, 0,709 |

## Ce que j'ai compris

1. **Le zéro des avis dépend de l'objet.** Sur de vraies photos tout se ressemble plus, et le seuil juste s'y déplace d'environ trois. L'étendue des avis de l'objet le dit, sans vérité. Cette règle répare une partie de l'ancienne chaîne à elle seule.
2. **Nos pièces de surface sont presque parfaites.** Si chacune prenait sa vraie matière, `sneakers` ferait 0,98 avec ses quatorze matières. Toutes les fautes viennent de leur regroupement.
3. **La couleur est la première cause de faute des chaussures.** Une même matière perd quatre points de cote quand sa couleur change. Repeindre chaque pièce du même gris avant de relire la photo répare ces cas et en casse d'autres : ailleurs, la couleur aide à séparer bronze et marbre.
4. **Sur le réel, le défaut principal n'est pas de couper, c'est de trop rapprocher.** Entre deux matières de nos vrais objets, la tête visuelle donne +0,8 à +1,5, contre −0,9 à −1,8 sur les rendus. Ce n'est ni la photo réelle (−5,0 sur de vraies scènes du MIT), ni les tissus blancs voisins (−2,8), ni le contexte, ni le mélange des vues : chacune de ces hypothèses a été testée et réfutée.
5. **L'avis physique se trompe sur ce qui brille, en vrai seulement.** Lui donner moitié moins de poids là où une pièce brille gagne 0,04 sur les cinq vrais objets (G5).
6. **P1 prise à la lettre est une bonne règle.** Deux groupes de même avis, de même teinte et de même reflet sont la même matière, quel que soit le seuil. La jeep passe de 0,79 à 1,00.
7. **Une lecture n'est pas une mesure.** Une seule réunion de deux groupes fait bouger un objet de 0,1 à 0,3. Je compare donc des notes attendues sous de petites secousses, puis je vérifie de bout en bout. Relue de zéro, chaque version retombe à 0,002 près de sa moyenne.

## Ce qui a échoué

| Piste | Mesure | Décision |
|---|---|---|
| Vraies photos d'une seule matière à l'apprentissage (E235) | le réseau réunit tout sur le chapeau | retirée |
| Recentrer les têtes par une répétition simulée (E234) | juste en simulation, faux de deux en photo | abandonnée |
| Vraies scènes et vrais montages pour la tête (E240) | elle y fait déjà 0,98 | fermée en vingt minutes |
| Vrais tissus voisins pour la tête (E252) | elle y fait déjà 0,95 | fermée sans apprendre |
| Corriger la couleur après coup, cinq façons (E241, E250) | rien, ou pire | rejetées |
| Lire sans aucune couleur (E243) | chaussures +0,01 à +0,03, autres −0,06 à −0,14 | éteinte par défaut |
| Huit fois plus de scènes (E242) | rien une fois la tête visuelle à côté | pas de grand lot |
| Tête visuelle réapprise sur deux appareils (E245) | rien au tiers | arrêtée |
| Réseau qui lit en couleur et en gris (E249) | @@GRIS_ECHEC@@ |
| Estimateur public de rugosité et de métal (E250) | aide `sneakers`, abîme presque tout le reste | rejeté |
| Métrique propre à chaque objet, votes, moyennes de réseaux, fusion des deux chaînes (E239, E248, E250, E251) | moins de 0,02, ou pire | rejetés |

## Ce que j'ai cru à tort

- **Que les lampes étaient la cause de l'échec ailleurs.** Mon juge devait faire tomber la chaîne figée sous des lampes tout autour. Elle y fait presque aussi bien.
- **Que l'écart sur le réel venait surtout de la partie visuelle.** C'est l'avis physique qui s'y effondre.
- **Que la moyenne des vues effaçait le contraste.** Je l'ai écrit, puis réfuté une demi-heure plus tard.
- **Mon outil rapide oubliait deux étapes de la vraie chaîne** pendant six heures. Les conclusions ont tenu une fois refaites.
- **Les noms des matières du juge étaient décalés d'un rang**, et les graines hautes prenaient les modèles du contrôle. Le plan Vulcan d'hier aurait tourné à vide.
- **J'ai surchargé la carte, puis rempli le disque.** Deux heures perdues, des lectures à refaire, aucune note faussée.

## Où le temps est passé, et ce que cela a coûté

@@COUT@@

## Suite conseillée

1. **OLATverse, dès que l'accès arrive.** Vingt-deux vraies chaussures sous 331 lampes. Tout est prêt : lecteur, tests, ordre d'annotation, moitié à sceller ([`OLATVERSE.md`](OLATVERSE.md)). C'est le seul juge qui peut dire si le gain des chaussures de synthèse est vrai.
2. **Annoter `obj_06`, `obj_08` et `obj_20`.** Leurs maillages sont reconstruits et publiés, aucun réseau ne les a lus.
3. **Ne lancer sur Vulcan que de petits essais à critère**, dans l'ordre de [`VULCAN.md`](VULCAN.md).

**À décider par le groupe** : cuir de tige et cuir de semelle, une ou deux matières (le juge en compte deux). L'usage d'un modèle pré-entraîné (Q13, DINOv3 est partout). La liste des onze chaussures d'OLATverse à sceller. Le `.gitignore` de la racine, où `*.avif` manque pour ce jeu privé.
