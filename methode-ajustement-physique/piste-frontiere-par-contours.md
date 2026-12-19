# Piste : placer la frontière par les contours, seulement là où la lumière doute

Note du 2026-12-14, écrite par un agent à la demande de xelema, après E042 et E043. **Proposition initiale.**
Voir les [essais E044 et E045](TRACKER.md#première-étape-géométrie-sur-la-base-e042) pour les limites mesurées
sur les points sûrs et les deux lectures du coût aux points douteux. La question de fond est S24. Elle prolonge
S22 (régions par la géométrie) et en garde la limite posée par xelema : un contour ne peut être qu'un appui.

## 1. Le problème

Segmenter demande deux décisions différentes.

1. **Quels matériaux existent, combien, et lequel est où quand on a une preuve.** C'est la lumière qui décide (P1).
2. **Où passe la frontière entre deux matériaux déjà établis, là où la lumière ne dit rien.**

Le point 2 n'a pas de réponse par la lumière. Le dôme de MARTINE est fixé à la caméra : une partie de la surface ne
voit jamais le reflet. Elle fait 36 % des points sur `s04_facettes`, 17 % sur `rock` et 13 % sur `lego` (E042). Ces
points prennent aujourd'hui l'étiquette du plus proche point exposé (E038). La frontière y est placée par la
géométrie de la couverture, c'est-à-dire au hasard du point de vue de la matière. Sur `s04`, ces points portent 66
à 392 des erreurs d'E043, contre 4 à 7 aux points exposés.

Sur un objet manufacturé, une frontière de matière tombe souvent sur un indice visible : une arête, une jointure, un
changement de couleur. La poignée de `moka_pot` est noire et collée au corps en métal. Ces indices peuvent placer la
frontière. Ils ne doivent jamais en créer une.

## 2. Le risque à éviter

Un même matériau en deux couleurs est un seul matériau (P1). Le danger est qu'un contour de couleur à l'intérieur
d'un matériau coupe celui-ci, ou attire une vraie frontière au mauvais endroit. Le contrôle de couleur (E032, E036)
est construit pour ce cas : ses cellules de couleur sont indépendantes des matières. Une méthode qui suivrait les
contours sans retenue y échouerait, et ce serait mérité.

## 3. Le principe : un contour ne compte qu'en proportion du doute

Trois garanties visées. La coupe seule ne les assure pas toutes, d'où les contrôles explicites d'E044.

- **Le nombre de matériaux vient de la lumière seule.** Si elle en trouve un, rien ne change. Un objet d'une seule
  matière en plusieurs couleurs, comme `lego`, reste d'une pièce.
- **Les points où la lumière est sûre gardent leur étiquette.** Le contour ne touche pas les points exposés dont la
  preuve est nette.
- **Aucune région nouvelle.** L'argument initial supposait qu'un point douteux n'avait pas de coût propre et
  qu'une île ajouterait forcément un coût de frontière. Or certains liens peuvent avoir un poids nul.
  Une région peut alors apparaître sans pénalité. E044 contrôle les régions qui gagnent des points et
  conserve la base en cas d'échec.

### 3.1 Le doute d'un point, par la lumière

Pour chaque point, la marge de la lumière entre le meilleur groupe et le second, en nats :

    marge_i = N_i KL(theta_i, t_second) - N_i KL(theta_i, t_meilleur)

avec theta_i et N_i le taux et l'exposition réunis par la descente d'E042, et t les taux des groupes. Un point sans
mesure propre dans la bande du reflet a, par définition, une marge nulle, même si ses voisins en ont. Le doute vaut d_i = exp(-marge_i), entre 0 et 1. Un point dont la marge dépasse ln 20
(rapport de vraisemblance de 20 contre 1) est dit sûr : son étiquette est figée. Ce seuil est une convention
statistique, posée avant tout calcul.

Pour un encodeur appris plus tard, la même marge se lit sur ses distances aux groupes. La construction reste valable.

### 3.2 La force d'un contour entre deux voisins

Calculée sur les données d'entrée seules, sans aucune information de matière :

- **arête géométrique** : angle entre les normales du maillage de deux voisins. a_ij = 1 - n_i.n_j, ramené entre
  0 et 1 par la médiane des angles voisins de l'objet (une arête vaut 1 quand l'angle dépasse 4 fois cette médiane)
- **contour de couleur** : écart de couleur diffuse entre deux voisins, estimée loin du reflet (comme la référence
  `couleur`), ramené par l'écart médian absolu des couleurs voisines de l'objet, avec la même règle

Les deux échelles viennent de l'objet lui-même. Rien n'est réglé sur une scène.

### 3.3 La coupe

Énergie de Potts sur le graphe des voisins d'E016, sans arête entre faces opposées :

    E(z) = somme_i u_i(z_i) + somme_ij lambda w_ij [z_i != z_j]
    w_ij = 1 - a_ij d_ij,  avec d_ij = min(d_i, d_j)

- u_i est le coût de la lumière (infini hors de son étiquette pour un point sûr, nul pour un point jamais exposé).
- Entre deux points sûrs, d_ij est proche de 0 : le contour n'a aucun poids.
- Entre deux points douteux sur un contour net, couper ne coûte presque rien.
- Le poids du contour suit donc le doute, comme xelema l'a demandé le 2026-12-14.

lambda ne sert qu'à ordonner les coupes dans la zone douteuse. Comme seuls les points douteux bougent, son effet
est borné par l'étendue de cette zone. Il est fixé à 1 et rapporté avec 0,5 et 2 dans la fiche E044.

## 4. Ordre proposé

1. **Arêtes géométriques seules.** Le maillage est une entrée du problème, P1 n'est pas en jeu.
2. **Contours de couleur, bornés par le doute.** Seulement si l'étape 1 ne régresse pas, et jugé par deux familles
   de scènes : couleur adverse (le contrôle actuel) et couleur alignée sur une partie de la frontière (nouvelle).
3. **Carte de confiance** rendue avec les étiquettes (Q16) : chaque point dont l'étiquette dépend d'un contour ou
   d'une extrapolation y est marqué. Elle ne remplace pas l'étiquette.

## 5. Lecture de P1 proposée pour le socle

« La lumière décide seule de l'existence, du nombre et de l'identité des matériaux. Les contours géométriques et de
couleur peuvent seulement placer une frontière déjà établie par la lumière, là où elle ne tranche pas, avec un poids
qui suit son doute. Chaque point placé ainsi est marqué dans la carte de confiance. »

Cette lecture concerne le socle. Elle se propose par une branche `docs/...` partie de `main`, après E044 et selon
ses résultats. Elle n'est pas appliquée ici.

**Statut au 2026-12-19 : cette lecture de P1 n'est pas proposée au socle.** Les essais E044 à E047 ne l'ont pas
justifiée (décision du 2026-12-14), et la décision du 2026-12-15 (S30) autorise l'albédo à toute étape, y compris la
fusion et le choix du nombre de matériaux, ce qui remplace la restriction envisagée ici. La phrase du paragraphe 1
(« C'est la lumière qui décide (P1) ») se lit de la même façon, comme un choix de conception des variantes E044 et
non comme une lecture de P1. Le texte ci-dessus est gardé pour l'historique.

## 6. Ce que la piste ne règle pas

- Une frontière de matière sans contour dans une zone jamais exposée reste introuvable. La carte de confiance le dit.
- Une frontière qui tombe près d'un contour de couleur intérieur à un matériau peut s'y accrocher. Le décalage est
  borné par la zone douteuse. E044 le mesure sur les scènes à couleur adverse.
- Les erreurs de nombre de matériaux (`s03`, `s06a`, `s07`) viennent d'avant. Cette piste n'y touche pas.
