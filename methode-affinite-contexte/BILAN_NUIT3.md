# Bilan de la troisième nuit : pourquoi le réel résistait, et ce qui l'a débloqué

Nuit du 2026-12-27 au 2026-12-28, branche `exp/E095-comprendre-le-reel`, fiches E095 à E110 de [`TRACKER.md`](TRACKER.md). Lisible sans avoir rien suivi.

## L'essentiel

1. **`minotaur` est découpé pour la première fois.** Sa carte 3D passe de 0,12 à **0,90**, sans rien perdre sur `moka_pot` (0,97) ni sur `buddha` (0,98). Le même avis fonctionne avec cinq réseaux différents et deux graines de tête.
2. **Les deux causes sont démontrées par une expérience.** Pour `minotaur` comme pour les tissus, la réponse était dans les photos. C'est ce que nos scènes appelaient « même matière » qui était faux.
3. **`sneakers` reste un échec : 0,33 pour 0,45 visés, et t13 seul y fait encore 0,41.** Notre chaîne y sépare mieux la semelle, la mousse et la doublure, mais réunit encore les tissus blancs entre eux et les plastiques blancs entre eux. Si l'on compte tous les tissus comme une seule matière, l'ordre s'inverse : 0,43 contre 0,20.
4. **Sur la moyenne des quatre objets, 0,80 contre 0,60 pour t13.** L'avance vient presque toute de `minotaur`.
5. **Les réseaux de la chaîne n'ont appris sur aucun modèle 3D proche d'un objet annoté**, ni cafetière, ni statue, ni chaussure. Les têtes, elles, ont vu des photos ordinaires (Open Images), où de tels objets peuvent apparaître, mais aucun des nôtres.

Les notes sont des ARI : 1 veut dire que la carte est celle de l'annotation, 0 qu'elle ne vaut pas mieux que le hasard.

## Les objectifs

| Objectif | Résultat | Verdict |
|---|---|---|
| 1. Une cause démontrée pour `minotaur` et pour les tissus blancs | Socle repeint : les cinq têtes changent d'avis dans les deux sens. Vrais tissus à l'apprentissage : de 0,33 à 0,61 sur 18 tissus jamais vus | **atteint**. Pour les tissus blancs de `sneakers` eux-mêmes, la cause explique l'échec sans suffire à le corriger |
| 2. `minotaur` à 0,40 au moins, sans perdre plus de 0,03 sur `moka_pot` et `buddha` | 0,90, et 0,97 et 0,98 (P1 au même découpage : 0,98 et 0,98). Deux graines d'une même tête, chacune seule avec P2 : 0,95 et 0,95 | **atteint** |
| 3a. `sneakers` à 0,45 au moins | 0,331 | **manqué** |
| 3b. t13 dépassé de 0,05 sur la moyenne des quatre objets | 0,796 contre 0,602, soit +0,19 | **atteint** |
| 4. À défaut, quatre pistes réellement testées | douze, voir plus bas | **atteint** |

## Les notes, une seule carte 3D par objet

Carte 3D, note principale. Tout est au même découpage (`--pure 0.9`), y compris t13 et P1.

| | `moka_pot` | `minotaur` | `buddha` | `sneakers` | moyenne |
|---|---|---|---|---|---|
| t13 seul | 0,896 | 0,123 | 0,976 | **0,412** | 0,602 |
| P1 seul, conseillé hier | 0,981 | 0,144 | 0,981 | 0,28 (note d'hier) | 0,60 |
| t13 et M1, sans les têtes | 0,910 | 0,122 | 0,978 | 0,296 | 0,577 |
| **chaîne de la nuit : t13, M1 et cinq têtes** | 0,974 | **0,901** | 0,976 | 0,331 | **0,796** |
| témoin : P2 et cinq têtes (P2 a vu des cafetières et des chaussures) | 0,980 | 0,935 | 0,983 | 0,257 | 0,789 |

Variantes de la chaîne, puis de t13 : `moka_pot` finitions séparées 0,800 et 0,745. `sneakers` talon et pointe 0,390 et 0,473, **tissus réunis 0,429 et 0,200**, plastiques réunis 0,366 et 0,425, doublures et semelle 0,337 et 0,420.

La chaussure mesurée de Bonn (`Shoe`, vérité non validée par le groupe) fait 0,72 avec la chaîne et de 0,75 à 0,79 avec un seul réseau et les têtes, contre 0,70 pour t13 seul et 0,69 pour P1.

## Ce que j'ai compris

1. **`minotaur` : la réponse était dans la photo, pas dans ce qu'on avait appris au réseau.** Une petite tête posée sur DINOv3 gelé, apprise sur de vraies photos étiquetées par matière, sépare le marbre de la patine que tous nos réseaux réunissent. Pour vérifier qu'elle ne se contente pas de reconnaître une autre pièce, j'ai repeint le socle avec la patine de la même photo : les cinq têtes changent d'avis (de -1,1 à +1,4). Repeint avec son propre marbre, il reste séparé (-2,9). Cela prouve qu'elle lit l'aspect de surface, pas qu'elle reconnaît la matière : un motif imprimé pourrait la tromper, et ce contrôle reste à faire (précision ajoutée à la relecture). L'échelle des photos de Bonn était bien fausse (4,3 fois trop sombre), elle est corrigée, mais ce n'était pas la cause.
2. **Tissus : nos tissus inventés ne ressemblent pas à de vrais tissus.** À formes égales, P1 passe de 0,58 à 0,29 quand on remplace nos tissus simulés par des tissus mesurés à Bonn. Le même réseau de départ, entraîné sur 18 vrais tissus, passe de 0,33 à 0,61 sur 18 autres qu'il n'a jamais vus, et gagne quatre fois moins sur les tissus simulés. Dix fois plus de tissus inventés ne pouvaient rien y changer. C'est sans doute aussi pourquoi les 559 scènes `blancs` d'hier n'ont servi à rien.
3. **Le réseau voyait la différence et la jugeait sans importance.** Une sonde linéaire lit la matière dans son vecteur presque sans faute. Ce qui manquait n'était pas une mesure, mais une bonne définition de « même matière ».
4. **Le 0,96 de `moka_pot` n'était pas qu'un effet de copie.** Sans aucune cafetière ni recette copiée d'elle à l'entraînement, et avec deux fois moins de scènes que P1, M1 y fait 0,95 et G1 0,92 (t13, leur point de départ : 0,90). Réserve : la loi de nos métaux a été réglée hier en partie sur ses photos.
5. **Le zéro d'un avis compte autant que l'avis.** Une première tête séparait parfaitement marbre et patine en théorie, et la carte échouait encore une fois sur deux. Régler le poids et le zéro sur seize objets, sans `minotaur`, a rendu le gain solide.
6. **Une étiquette trop large apprend une erreur.** Dans les photos étiquetées d'Apple (DMS), « tissu » couvre une chemise et un pantalon qui se touchent. La première tête en avait conclu que tout tissu est le même. Ignorer ces paires éloignées et montrer de vrais tissus différents a corrigé le défaut.

## Les pistes testées

| Piste | Question | Résultat | Gardée |
|---|---|---|---|
| E095 | L'échelle des photos de Bonn explique-t-elle `minotaur` ? | L'erreur est réelle (4,3 fois), corrigée. La note ne bouge pas (0,14) | non, corrigé quand même |
| E096 | Le marbre brille-t-il à un angle jamais photographié ? | Non, la confusion est la même à tous les angles. Nos scènes elles-mêmes apprennent à réunir les deux | explication trouvée |
| E098, E102 | Un modèle appris sur de vraies photos sépare-t-il ce que nous confondons ? | Oui, 0,98 contre 0,67 | **oui** |
| E099 | Nos tissus valent-ils de vrais tissus ? | Non, P1 y perd 0,28 | **oui**, réseaux M1 et G1 |
| E100 | La règle qui interdisait deux matières proches est-elle en cause ? | Non, la nouvelle loi ne change rien à `minotaur` | non |
| E101, travail de Mathis | Le relief lu dans la photo la plus de face sépare-t-il mieux deux tissus ? | Oui, un peu : +0,03 sur de vrais tissus. Porte ouverte, entraînement arrêté faute de temps | à reprendre |
| E103 | Les photos sont-elles trop grossières pour voir un tissu ? | Non, deux fois plus de finesse ne change rien | non |
| E104 | Apprendre la tête sur nos scènes simulées ? | Moins bon : les matières simulées n'y sont que des aplats | non |
| E105 | Additionner plusieurs réseaux ? | Peu de gain entre réseaux voisins, 6 % entre réseaux propres différents | selon la règle |
| E109 | Le niveau de décision, et une matière coupée en pièces séparées | Sa cote tombe de +3,6 à +1,0. Niveau fixé à 0,25 | **oui** |
| E110 | Montrer à la tête des paires entre pièces séparées | +0,2 au lieu de +0,5 | non |
| E107, E108 | Corriger la tête sur les tissus, puis lui montrer des images où chaque matière est étiquetée (DuMaS) | Tissus de `Shoe` de +2,3 à +0,3, mais DuMaS affaiblit marbre et patine | **oui**, moyenne de cinq têtes |

## Ce qui a échoué

- **`sneakers`**, la preuve finale. Une dizaine de couples de matières sur 91 est encore mal jugée, mais ce sont les plus étendus : tige et talon, tige et lacets, coque et mousse. Les têtes portent une part de la faute. Sur du blanc lisse, l'image qu'elles lisent ne montre presque rien.
- **La seconde graine de la tête f n'a pas confirmé la première**, et la recette g, meilleure sur les tissus, a perdu `minotaur`. D'où la moyenne des cinq têtes, au lieu d'un choix.
- **G1, 1 000 scènes générales de plus que M1, n'a rien apporté.**
- **Mon banc de vrais tissus ne prédit pas `sneakers`.** N y est mauvais (0,20) alors qu'il avait la meilleure note sur `sneakers`. Je l'ai écarté comme juge.
- Six explications réfutées : l'échelle des photos, l'angle des reflets, la règle des matières proches, la finesse des photos, l'apprentissage sur nos scènes simulées, les collages de tissus.
- Pas lancés : E097 (la couleur seule) et le réseau quatre fois plus gros. Le relief de face de Mathis (E101) a passé sa porte, son entraînement a été arrêté au pas 2 000 pour laisser la carte à G1.
- La carte n'est arrivée qu'après 5 h 40 d'attente chez OVH.

## L'objectif 3 n'est pas atteint, et la mission s'est arrêtée avant ses limites

La consigne était de ne s'arrêter qu'une fois les trois objectifs atteints, ou le temps ou le budget épuisé. J'ai arrêté après environ 19 h 30 sur 24 et 18,9 € sur 40. **C'est mon choix, pas une limite atteinte.** La même consigne n'autorise qu'une seule note de `sneakers`, et je l'avais utilisée : un nouveau réseau n'aurait pas pu prouver 0,45 sans une seconde lecture, que je n'ai pas le droit de décider. J'aurais pu continuer à améliorer la chaîne sur les autres objets, et garder la machine en attendant. Je l'ai supprimée trop tôt. Le propriétaire du projet, consulté ensuite, a choisi d'en rester là et d'annoter d'abord un nouvel objet.

## Limites à garder en tête

- Un avis d'Opus a trouvé que je choisissais la tête en regardant `minotaur`, et que P2 avait appris sur des cafetières et des chaussures. J'ai refait le choix sans `minotaur`, et la chaîne principale n'utilise que des réseaux propres.
- `moka_pot`, `buddha`, `Shoe` et `Moulage` servent au réglage du poids et du zéro. Leurs notes ne sont pas des tests. `minotaur` n'y sert pas.
- Les vérités de `Shoe` et `Moulage` ont été faites par un agent pendant cette mission. Aucun membre du groupe ne les a validées.
- `minotaur` a été lu souvent pendant la nuit. Il ne règle ni les poids ni le zéro, mais ce n'est pas un objet vierge.
- `sneakers` avait déjà été noté les nuits passées pour cinq réseaux. Rien de cette nuit n'a été réglé dessus.
- Quatre objets, c'est peu. Un écart de quelques centièmes ne prouve rien.
- La tête utilise un modèle pré-entraîné. La question Q13 du socle (est-ce autorisé ?) est ouverte : à poser aux encadrants. Les données de la tête sont en licence non commerciale.

## La suite que je conseille

1. **Annoter deux ou trois vrais objets de plus**, dont un en tissus ou en plastiques clairs. `sneakers` a déjà été lu plusieurs fois : il ne peut plus prouver un progrès.
2. **Montrer la brillance à l'avis visuel.** Il ne lit qu'une image sans reflet, où une mousse blanche et une coque en plastique blanc sont le même aplat. Les photos sous une seule lampe existent déjà.
3. **Trouver plus de vrais tissus mesurés.** 18 ont suffi pour presque doubler la note sur des tissus jamais vus.
4. **Finir le relief de face de Mathis**, prêt à lancer.
5. **Poser la question Q13 aux encadrants** : a-t-on le droit d'utiliser un modèle pré-entraîné comme DINOv3 ? La chaîne de cette nuit en dépend.

Je ne conseille toujours pas 30 000 scènes de plus du même genre : G1 montre qu'ajouter des scènes générales ne change rien. Le réseau quatre fois plus gros reste non essayé avec ce simulateur.

## Où tout se trouve

- **Chaîne de la nuit** : t13, M1 et cinq têtes. Réglages dans [`resultats/e109_reglages.json`](resultats/e109_reglages.json), commande complète dans [`labo/reel/final_e109.sh`](labo/reel/final_e109.sh).
- **Pour une chaussure ou un objet surtout en tissus blancs**, garder aussi t13 seul en comparaison.
- **Poids, têtes, recettes des scènes, réglages et notes** : dépôt de données public, dossier `nuit3-e095/` (284 Mo). Aucune image de Bonn, aucune scène. Usage non commercial pour les têtes.
- **Coût** : 18,9 € HT, une L40S pendant 13 h 32 (calculé sur la durée). Machine supprimée le 2026-12-28 à 08:18 UTC, vérifié par l'API.
- **Tokens** (journaux de Claude Code) : Opus 0,65 million écrits et 142 millions relus en cache, Sonnet 0,36 et 27 millions. Les appels à Helium et l'unique appel à Astra ne sont pas dans ces journaux. Le fil principal est monté à 606 000 tokens de contexte, trop, comme la nuit d'avant.
