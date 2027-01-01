# Bilan de la sixième phase : les chaussures, et n'importe quel appareil

Du 2026-12-31 au 2027-01-01, branche `exp/E230-chaussures`, fiches E230 à E249 de [`TRACKER.md`](TRACKER.md). Suite de [`BILAN_NUIT5.md`](BILAN_NUIT5.md). Lisible sans avoir rien suivi.

Les notes sont des ARI : 1 veut dire que la carte est celle de la vérité, 0 qu'elle ne vaut pas mieux que le hasard. Une matière est « pure » quand 80 % de sa surface tient dans un groupe, et que ce groupe est fait d'elle à 80 %.

## L'essentiel

- **Le but n'est pas atteint.** Aucune chaussure n'a zéro faute, et le reste n'est pas à 98 %. `sneakers`, la seule vraie chaussure, fait 0,72 avec la nouvelle version, contre 0,77 avec l'ancienne.
@@SCELLE_ESSENTIEL@@
- **La méthode est bien plus simple** : deux avis au lieu de onze, et une lecture trois à cinq fois plus rapide. Un réseau physique, D1, qui lit un ensemble de lampes quelconque, et une tête visuelle, P9.
- **Elle tient mieux sur un autre appareil.** Quatre objets d'OpenIllumination : 0,68 contre 0,28. Le chapeau `obj_18` passe de −0,01 à 0,99, le hérisson de 0,02 à 0,97. Mais le champignon baisse de 0,92 à 0,65, et la baleine reste fausse. Bronze et marbre sous des flashs tout autour : 0,87 et 0,98.
- **Elle perd un peu ailleurs** : 0,932 contre 0,948 sur vingt-trois autres objets, et 0,906 contre 0,956 sur les quatre vrais.
- **Ce qui a le plus compté n'est pas un réseau, c'est le seuil.** Il était le même pour tous les objets. Il dépend maintenant de l'étendue des avis de chacun, sans vérité à regarder. Il répare une partie de l'ancienne chaîne à lui seul.
- **Nos pièces de surface sont presque parfaites** : si chacune prenait sa vraie matière, `sneakers` ferait 0,98 avec ses 14 matières. Toutes les fautes viennent de leur regroupement.
- **Agrandir ne sert plus à rien**, c'est mesuré cinq fois en petit. Le plan Vulcan en tient compte.

## Ce qui est prouvé, et ce qui ne l'est pas

@@PREUVES@@

## Les notes, lues des photos à la carte par une seule commande

@@NOTES@@

## Ce que j'ai compris

1. **Le zéro des avis dépend de l'objet.** Sur de vraies photos tout se ressemble plus que sur nos scènes, et le seuil juste s'y déplace d'environ trois. L'étendue des avis de l'objet le dit : sa cote avec lui-même, moins 0,35 fois l'écart jusqu'au quart le plus bas. Vingt-deux plis sur vingt-deux ont choisi cette règle.
2. **La couleur est la première cause de faute des chaussures.** Une même matière perd quatre points de cote quand sa couleur change. Repeindre chaque pièce du même gris avant de relire la photo répare vraiment ces cas, et en casse d'autres : ailleurs, la couleur aide à séparer bronze et marbre. C'est exactement ce que dit `PROJET.md`.
3. **P1 prise à la lettre est une bonne règle.** Deux groupes de même avis, de même teinte et de même reflet à géométrie égale sont la même matière, quel que soit le seuil. Parmi les couples faux de cinquante objets, aucun ne remplit ces conditions. La jeep passe de 0,79 à 1,00.
4. **Une règle simple peut valoir un réseau.** L'épreuve du décor, trois lignes de physique de la mission précédente, vaut 0,034 sur les chaussures.
5. **Nos juges se contredisent.** Les chaussures de synthèse disent +0,08, `sneakers` dit −0,04. Tant qu'il n'existe qu'une vraie chaussure, on ne saura pas qui a raison.

## Ce qui a échoué

| Piste | Mesure | Décision |
|---|---|---|
| Vraies photos d'une seule matière à l'apprentissage (E235) | le réseau réunit tout sur le chapeau | retirée |
| Recentrer les têtes par une répétition simulée (E234) | le zéro est juste en simulation, faux de deux en photo | abandonnée |
| Montages d'OpenIllumination et scènes du MIT pour P9 (E240) | P9 y fait déjà 0,98 | fermée en vingt minutes |
| Rendre aux couples ce que la couleur leur prend (E241) | 0,789 contre 0,852 | rejetée |
| Lire sans aucune couleur (E243) | chaussures +0,013 à +0,029, autres −0,06 à −0,14 | éteinte par défaut |
| Huit fois plus de scènes (E242) | rien sur nos objets | pas de grand lot sur Vulcan |
| Moyennes de réseaux, votes, niveau le plus stable (E239, E241, E243) | moins de 0,01 | rejetées |
| P9 réapprise sur la loi à deux appareils (E245) | rien au tiers | arrêtée |
@@GRIS_ECHEC@@

## Ce que j'ai cru à tort

- **Que les appareils étaient le problème.** Mon juge devait faire tomber l'ancienne chaîne sous des lampes tout autour. Elle y fait 0,88, mieux que sous MARTINE. Ce qui la fait échouer sur OpenIllumination est ailleurs, sans doute dans les fibres des peluches.
- **Que le nouveau réseau expliquait le gain.** Rejoué sur l'ancienne chaîne, le nouveau seuil en donnait presque autant sur nos vieux objets. Il a fallu le duel au même seuil, sur des chaussures neuves, pour voir la part du réseau.
- **Mon outil rapide oubliait deux étapes de la vraie chaîne** pendant six heures. Les conclusions ont tenu une fois refaites, mais j'ai failli en publier de fausses.
- **Les noms des matières du juge étaient décalés d'un rang.** Une « semelle de cuir confondue avec la laque » était du daim confondu avec du simili.
- **Que nos scènes manquaient de matières mesurées.** La moitié en est pleine.

## Où le temps est passé, et ce que cela a coûté

@@COUT@@

## Suite conseillée

@@SUITE@@

**À décider par le groupe** : cuir de tige et cuir de semelle, une ou deux matières (le juge en compte deux). L'usage d'un modèle pré-entraîné (Q13, DINOv3 est partout). La demande d'accès à OLATverse, qui contient de vraies chaussures sous 331 lampes.
