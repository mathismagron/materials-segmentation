# S30. Idées de Mathis pour segmenter les matériaux

2026-12-15 · Plan expérimental proposé après le [bilan S29](controles-s29.md).
Deux essais ont été lancés depuis le 2026-12-15 : E077a, essai exploratoire sur l'impression et le relief, lancé
avant E076 à la demande de Mathis ([bilan](impression-et-relief-e077a.md)), et E079
([bilan](fusion-ideale-e079.md)). L'essai E077 du plan reste à faire. E076, E078, E080, E081 et E082 ne sont pas
lancés. Les numéros E076 à E082 sont ceux du plan.
Vérifier leur disponibilité dans le [suivi](TRACKER.md#expériences) avant le premier calcul.

**Idée de Mathis · Sursegmenter puis fusionner.** Utiliser la couleur pour découper l'objet en petites régions, quitte
à en créer trop, puis réunir les régions qui correspondent au même matériau.

**Idée de Mathis · Analyser les fréquences.** Analyser les fréquences spatiales des images pour distinguer
les détails de texture et la structure à plus grande échelle. Vérifier si cette
information améliore la segmentation des matériaux.

**Rectification de Mathis sur l'albédo.** Son usage est libre dès qu'il aide à segmenter
les matériaux. Il peut intervenir dans le découpage, la description des régions, leur fusion,
leur redécoupage et l'estimation du nombre de matériaux. Une même matière peut avoir
plusieurs couleurs et deux matières peuvent avoir la même couleur. Ce sont des cas à réussir.
La correction de P1 est dans le socle (`PROJET.md`, P1 et décision du 2026-12-15). Les anciennes fiches datées
peuvent encore porter la formulation antérieure, c'est de l'historique.

## Ce qui change dans le plan

La première proposition réservait la couleur au découpage et imposait la fusion par
la seule réponse physique. On comparera maintenant **quatre usages de l'albédo**, dont une
fusion qui s'en sert directement. Une variante qui l'exploite à toutes les étapes peut gagner.
On jugera la carte obtenue face aux matériaux de référence. La recoloration permet de
comprendre les erreurs et la dépendance à la peinture. Elle ne sert pas à interdire un indice.

Commencer par deux essais indépendants et peu coûteux. E079 vérifie si le découpage
préserve les vraies frontières. E076 et E077 vérifient si la texture apporte une
information utile au-delà de la couleur et de la pente locale. Garder les deux voies
séparées jusqu'à ce qu'on sache ce que chacune apporte. Les détails de mise en œuvre
et les critères ci-dessous sont des propositions expérimentales.

| Ordre | Essai | Question qui détermine la suite |
|---|---|---|
| 1A | E079 | Une fusion idéale pourrait-elle récupérer les pièces après le découpage ? |
| 1B | E076 puis E077 | Le signal fréquentiel distingue-t-il une impression d'un relief de même période ? |
| 2 | E078 | Le signal apporte-t-il un gain face aux méthodes spatiales existantes ? |
| 3 | E080 | À quel stade l'albédo améliore-t-il les regroupements et l'estimation de K ? |
| 4 | E081 | L'association des deux idées améliore-t-elle les résultats sur des scènes inédites ? |
| 5 | E082 | Après gel, le résultat se retrouve-t-il sur les objets MARTINE réservés ? |

## Pourquoi ces essais

Les faits suivants viennent de [S29](controles-s29.md). Ils motivent le plan sans
préjuger de ses résultats.

- À 6 000 points, chacun des trois témoins de couleur dépasse E066 sur les neuf
  configurations de la chaussure. Sur la cafetière, E066 gagne les neuf. Ces témoins
  recevaient le nombre de groupes prédit par E066. Il faut maintenant évaluer une
  méthode couleur qui choisit elle-même ce nombre.
- Sur la cafetière à 20 000 points, 7 à 13 points de laiton entrent dans la recherche
  des modes pour un minimum de 60 voisins. Une proposition de région peut conserver
  cette pièce sans garantir qu'il y ait assez de mesures pour la reconnaître.
- À 6 000 points, E066 rattache au groupe plastique 99,4 % de la poignée et 60,0 %
  du bouton. Il faut pouvoir regrouper des pièces sans contact.
- Dans E074c, 266 configurations sur 360 passent le critère global de segmentation.
  Il n'en reste que 149 avec le critère de frontière à 0,50 mm. On mesurera séparément
  détection, localisation et nombre de groupes.
- Dans E075, une des deux moitiés des poses n'éclaire pas le reflet d'une matière.
  L'absence d'une mesure utilisable ne renseigne pas sur la présence d'un contraste.

## Protocole commun

### Jeux de données et séparation des essais

1. **Développement.** Reprendre les plaques d'E074, la cuvette et la selle d'E069,
   les inclusions d'E073 et les secteurs d'E075. Rejouer les cas difficiles déjà vus.
   Ils servent à comprendre les échecs et à choisir les variantes.
2. **Évaluation synthétique réservée.** Avant le réglage, écrire un manifeste séparant
   les objets et les familles de scènes. Réserver des géométries, orientations, périodes,
   positions d'inclusions et couples de finitions inédits. Un objet et toutes ses
   recolorations, poses, résolutions et répétitions restent dans le même lot.
   Conserver ce lot fermé jusqu'à E081. Tout lot consulté pour modifier la méthode
   rejoint le développement. Manifeste écrit le 2026-12-15 : [lot réservé](lot-reserve-s30.md).
3. **Photographies.** Partir d'une vue sous les 30 LED, puis vérifier la cohérence
   multivue sur le maillage. Distinguer les deux paliers dans les tableaux. Les variantes
   d'une comparaison reçoivent les mêmes images, la même géométrie et les mêmes
   calibrations. Documenter la provenance de chaque estimation d'albédo.
4. **Répétitions.** Proposer trois tirages de points et trois partages des poses sur
   MARTINE, dans la continuité d'E068. Sur synthèse, prévoir au moins trois graines
   de bruit par configuration. Apparier les aléas entre variantes. Rapporter les
   résultats par objet, puis entre objets. Les pixels et les LED d'un objet ne sont
   pas des répétitions indépendantes.

Avant les calculs, enregistrer les graines, le nombre de cas par famille, les critères
et les paramètres dans la fiche de chaque essai. Fixer un budget de réglage comparable
entre les variantes. Séparer production des cartes et notation. Les annotations servent
à évaluer, aux diagnostics idéaux et, si nécessaire, à un apprentissage identifié sur le
seul lot de développement. Aucun nombre de matériaux de référence n'est fourni à la
chaîne évaluée.

### Cas indispensables

| Scène | Résultat visé | Erreur recherchée |
|---|---|---|
| Un plastique multicolore, décor imprimé fin ou grossier | Un groupe | Suivre les couleurs ou les motifs |
| Deux finitions de même couleur, contraste variable | Deux groupes quand le contraste est observable | Fusionner uniquement par ressemblance |
| Trois zones de couleur croisées avec trois matières | Retrouver les trois matières à travers les peintures | Déplacer une frontière avec la peinture |
| Motif peint et relief réel de mêmes orientation et période | Identifier le changement de relief | Confondre fréquence et matériau |
| Même matière sur une surface lisse, courbe puis à arêtes | Conserver la matière | Confondre forme et matière |
| Deux pièces disjointes de même matière | Même étiquette | Limiter la fusion aux voisins |
| Inclusions de 0,3 %, 1 %, 3 % et 10 % | Détecter la pièce et mesurer sa limite de visibilité | La perdre dans une moyenne ou un seuil de taille |
| Rugosité qui varie continûment au sein d'une matière | Un groupe | Créer des classes sur un gradient |

Pour les cas à plusieurs matériaux, faire coïncider les contours de couleur et de
matière, puis les décaler, les croiser et supprimer le contraste de couleur. Garder
la géométrie et les matériaux fixes. Ajouter A2, répétition à peinture identique
et bruit renouvelé. Sur les métaux, conserver la couleur du reflet lors des variations
du diffus. Les essais sur deux métaux de reflets différents constituent une série distincte.

## Voie A. Découper puis fusionner

### E079. Mesurer ce que le découpage permet encore de retrouver

Sur une vue, partir d'une grille fine et de superpixels compacts. Comparer à nombre
de régions et distribution de tailles aussi proches que possible les découpages par
position seule, couleur seule avec compacité, géométrie et réponse aux LED, puis leur
combinaison. Tester plusieurs tailles physiques. En 3D, utiliser des voisinages sur
la surface qui ne traversent pas les parois. Conserver les petites régions à ce stade.

Distinguer le RVB moyen des images d'une estimation de couleur diffuse. Reprendre
le diffus ajusté et la médiane hors reflet d'E070 et E070b. Conserver par point la
quantité de mesures valides, la dispersion et les valeurs manquantes. Une valeur
interpolée garde une marque de confiance distincte. Un reflet coloré peut contaminer
une estimation diffuse, en particulier sur les métaux.

**Diagnostic de fusion idéale.** Après avoir figé la partition, calculer la surface
annotée de chaque matériau dans chaque région. Si une région doit garder une étiquette
unique, la meilleure exactitude possible par point ou par aire vaut

$$
A_{\max} = \frac{\sum_r \max_m a_{rm}}{\sum_{r,m} a_{rm}}.
$$

Ici $a_{rm}$ est l'aire annotée de la matière $m$ dans la région $r$, ou son effectif
pour un échantillonnage uniforme en aire. Cette borne suppose des regroupements libres,
y compris entre régions distantes. Elle vaut pour l'exactitude globale. L'affectation
majoritaire ne maximise pas forcément la mIoU ni l'ARI.

Exemple à vérifier dans les premiers tests. Une région contient 80 points de corps
et 20 de soupape. L'affecter au corps maximise le nombre de points justes dans cette
région et fait disparaître toute la soupape si elle n'existe nulle part ailleurs.
Rapporter aussi le rappel des frontières, l'IoU et le rappel de chaque petite pièce
après affectation majoritaire, la fraction de régions mixtes et le nombre de fragments
par matière. Exclure les points sans avis des calculs et indiquer leur proportion.

**Décision.** Si une vraie frontière disparaît déjà à ce stade, comparer une échelle
plus fine et une redécoupe locale guidée par l'hétérogénéité interne. Si la carte
idéale est satisfaisante et la fusion réelle échoue, travailler sur la comparaison
des régions. Publier le coût et le nombre de régions pour éviter qu'un découpage
presque point par point paraisse gratuitement supérieur.

### E080. Laisser l'albédo intervenir dans la fusion

Décrire chaque région par la distribution des couleurs, les signatures de réponse
aux LED, les pics de reflet, le relief disponible et la couverture angulaire. Garder
des statistiques robustes, les effectifs et les dispersions. Séparer les régions
mal mesurées de celles où un contraste est réellement faible.

Première variante interprétable. Construire un graphe avec des voisins de surface
et des candidats distants sélectionnés en recherchant des régions proches dans
chaque famille de descripteurs. Réunir les listes de candidats pour qu'un filtre
de couleur ne puisse pas écarter d'emblée deux plastiques de teintes différentes.
Comparer les régions par un coût de fusion, par exemple

$$
D(i,j) =
\frac{\sum_f w_f q_{ijf} d_f(i,j)}
     {\sum_f w_f q_{ijf}}.
$$

Pour la famille $f$, $d_f$ mesure une différence normalisée sur développement,
$w_f$ règle son importance et $q_{ijf}$ la qualité des comparaisons disponibles.
Inclure explicitement une distance d'albédo. Autoriser son poids à dominer si les
mesures le justifient. Si le dénominateur est nul, différer la fusion. Mesurer les
zones sans information et les affecter en fin de chaîne avec une confiance faible.

Fusionner les régions les plus compatibles, recalculer les distributions, puis
arrêter quand le meilleur gain ne justifie plus une fusion selon une règle figée sur
développement. Comparer à une règle qui pénalise le nombre de groupes. Tester une
redécoupe des régions hétérogènes, avec une limite d'itérations et un critère
d'amélioration fixé à l'avance. Enregistrer K, les fusions et les redécoupes.
L'albédo peut donc également agir sur K. N'imposer aucune fusion entre voisins
et autoriser une même classe sur plusieurs composantes disjointes.

| Variante | Albédo dans le découpage | Albédo dans le regroupement et l'arrêt |
|---|---|---|
| A | Non | Non |
| B | Oui | Non |
| C | Non | Oui |
| D | Oui | Oui |

Comparer B à A et D à C pour le découpage, C à A et D à B pour la fusion à partition
initiale fixe. Inclure les candidats distants et la redécoupe dans le facteur qui
les commande. Pour isoler la fusion, désactiver d'abord la redécoupe, puis mesurer son
effet séparément. Vérifier aussi un témoin RVB seul et un témoin albédo seul avec
K estimé. « Sans albédo » signifie ici sans ce descripteur explicite. Les images et
les résidus peuvent encore contenir des indices de couleur.

## Voie B. Chercher le relief dans les fréquences spatiales

### E076. Comparer les représentations sur une vue

La distinction « texture fine, structure lente » est une hypothèse à tester. Un bord
net, une ombre, un motif peint et du bruit produisent aussi des variations rapides.
Un tressage grossier peut occuper des fréquences basses. Le signal recherché est
une structure spatiale reproductible dont la réponse varie avec l'éclairage.

Comparer, à support physique et coût documentés, quatre représentations locales.

| Représentation | Mesure proposée | Limite à surveiller |
|---|---|---|
| Pentes d'E074 | Covariance locale de deux estimations de pente avec ou sans retrait affine | Déplacement du bord selon la phase |
| Fourier local | Énergie par bande radiale et direction après centrage et fenêtrage | Mélange de deux zones dans la même fenêtre |
| Gabor complexe | Réponse orientée, amplitude et phase à plusieurs échelles | Effet de l'orientation et des décalages entre images |
| Ondelettes | Énergie des détails à plusieurs résolutions | Sensibilité au décalage d'un pixel |

Sur les plaques, reprendre les pas de 0,25 et 0,50 mm et les demi-largeurs de 0,50
et 1 mm d'E074. Ajouter des supports couvrant plusieurs périodes de trame pour
estimer un spectre. Signaler les fenêtres trop courtes pour estimer une fréquence.
Écarter les bandes au-delà de la fréquence de Nyquist locale. Sur MARTINE, utiliser
la calibration pour mesurer le pas sur le plan tangent, tenir compte du raccourcissement
apparent et rapporter la part de surface résolue. Conserver les cartes à leur
résolution effective. Une interpolation ne crée pas de détail physique.

### E077. Distinguer une impression et une trame

Construire quatre cas appariés sur la même forme. Surface lisse unie, lisse imprimée,
en relief unie, en relief imprimée. Donner au motif et au relief la même période et
la même orientation, puis varier leur phase relative. Ajouter une scène où seule la
peinture change à la frontière et une où seul le relief change. Varier indépendamment
amplitude, période, orientation, courbure lente et contraste de peinture.

Calculer les filtres séparément sur l'intensité linéaire calibrée, l'albédo estimé
et le résidu après retrait de la composante diffuse prédite. Pour une LED $l$, un point
$x$, une échelle $s$ et une orientation $\theta$, une variante à comparer est

$$
R_l(x)=I_l(x)-\widehat I_l^{\mathrm{diffus}}(x),
\qquad C_{s,\theta,l}(x)=(G_{s,\theta} * R_l)(x).
$$

$G$ est un filtre de Gabor. Conserver les réponses complexes en plus de leur énergie.
Comparer les changements de signe ou de phase selon la direction d'éclairage et
leur répétabilité sur deux sous-ensembles de LED. Pour les méthodes qui ajustent
le diffus, comparer l'ajustement sur toutes les LED à un ajustement sur une partie
et une mesure des résidus sur l'autre, puis inverser les rôles. Vérifier la couverture
angulaire avant cette comparaison. Ne pas traiter les pixels masqués comme des zéros.

Regrouper les observations selon les directions locales de lumière et de vue.
Éviter toute dépendance à un numéro de LED. Rejouer les deux dômes d'E074 puis
un dispositif réservé. Sur chaque dispositif, comparer des partages équilibrés et
les secteurs séparés d'E075. Rapporter l'absence de recouvrement des directions.

**Diagnostic des faux reliefs.** Ajouter un seul défaut à la fois, puis les combiner.
Bruit additif, bruit proportionnel à l'intensité, saturation, erreur de normale,
ombre portée, reflet spéculaire et léger défaut de recalage. Sur le cas idéal simulé,
comparer l'albédo estimé à l'albédo exact utilisé pour le rendu. Cette dernière entrée
est un diagnostic de la limite de l'estimation, séparé du classement principal.

### E078. Vérifier l'apport propre des fréquences

Sur les mêmes scènes, comparer la couleur seule, le signal ponctuel, le voisinage
d'E074 et le meilleur descripteur fréquentiel de développement. Comparer ensuite
la même chaîne avec et sans ce descripteur, aux mêmes échelles. Inclure un témoin
géométrique et relever les gains par rapport à une simple augmentation de la fenêtre.

Distinguer deux sorties. Pour l'expérience limitée aux deux finitions connues,
comparer aussi à E052 si ses entrées et sa cible sont compatibles. Pour la segmentation
ouverte, appliquer la même procédure d'estimation de K aux descripteurs comparables.
Ne pas convertir l'exactitude de classification d'E052 en score de segmentation.
Si une méthode repère bien le relief et déplace les limites, tester une décision à
grande échelle suivie d'un raffinement local à petite échelle. Conserver le résultat
sans raffinement pour isoler l'effet de cette opération.

## E081. Combiner les deux idées et décider

Croiser les quatre usages de l'albédo d'E080 avec et sans la signature fréquentielle.
Dans un premier temps, les fréquences interviennent seulement dans la description des
régions. Mesurer ensuite séparément le gain quand elles proposent aussi des frontières.
Enregistrer les cartes intermédiaires et finales. Comparer aux témoins couleur,
à la signature manuelle et à E016, E037, E061 et E066 sur leurs entrées compatibles.
Prévoir SAMa sur les cas comparables du bilan final et expliciter toute comparaison
non réalisée. Aucune variante ne reçoit le K réel.

### Mesures et règle de choix proposées avant exécution

- Critère principal, mIoU symétrique moyenne par objet sur les points annotés.
  Apparier les groupes aux matières en maximisant la somme des IoU et diviser par
  le plus grand des deux nombres de classes. Rapporter aussi l'ARI face à la cible,
  la mIoU usuelle, K prédit et l'erreur sur K. Présenter les résultats par famille
  avant de calculer la moyenne entre objets.
- Pour chaque matière, donner effectif ou aire, IoU, rappel et part sans appui.
  Distinguer points vus, points extrapolés et ensemble annoté. Pour le bouton et
  la poignée, conserver un appariement global commun. Pour les surfaces uniformes,
  relever la part hors groupe dominant et le nombre de fausses frontières.
- Pour les scènes mixtes, mesurer le F-score des frontières à 0,50 mm sur les plaques
  d'E074. Publier 0,25 et 1 mm en sensibilité. Fixer la tolérance de chaque autre
  dispositif d'après sa résolution avant notation. Comparer les limites des matériaux
  et celles de la peinture, surtout quand elles sont décalées.
- Comparer chaque sortie à la vérité après recoloration. Rapporter séparément l'ARI
  entre sorties A/B, A/gris et A/A2. Conserver le taux de succès historique d'E061e
  pour la continuité avec S29. Un changement de carte peut corriger une erreur.
  Deux cartes identiques peuvent aussi être fausses.
- Pour mesurer la robustesse, séparer variations du tirage, du partage des poses et des
  acquisitions disjointes comme en E068. Donner moyenne, minimum et échecs par cas.
  Mesurer durée, mémoire et nombre de régions. Réserver les intervalles statistiques
  aux séries disposant d'assez d'objets indépendants.

**Choix sur développement.** Pour chaque ajout, comparer deux variantes différant
seulement par cet ajout. Retenir comme candidate celle qui améliore la mIoU symétrique
moyenne sans baisse d'ARI moyen, sans nouvelle division sur les témoins uniformes
auparavant réussis et sans recul moyen en mIoU symétrique sur les scènes de matériaux
différents de même couleur. À égalité, retenir la solution la plus simple puis la moins
coûteuse. Publier les compromis en cas de critères contradictoires. Si aucun ajout ne
passe, conserver la référence et documenter les échecs.

**Vérification réservée.** Figer la candidate et les témoins avant la première lecture
du lot synthétique réservé. Vérifier les mêmes critères avec les mêmes poids entre
familles. Présenter l'apport de chaque idée séparément. N'attribuer un gain à leur
combinaison que si elle dépasse aussi chacune des deux variantes isolées. Un résultat
décevant reste publié. Préparer un nouveau lot avant une nouvelle sélection.

## E082. Validation sur MARTINE

| Objet | Usage prévu |
|---|---|
| Roche, sphères et briques | Vérifier les témoins uniformes, les sphères ensemble et le plastique multicolore. Masquer les transparents pour la note opaque et montrer la carte complète. |
| Cafetière | Développement à trois matières. Suivre laiton, poignée et bouton à 6 000 et 20 000 points. |
| Chaussure | Diagnostic de stabilité et de relief. Les 16 classes manuelles sont indicatives. Aucun choix de méthode sur ce score. |
| Assiette d8 | Contrôle réservé. Faire confirmer l'uniformité de l'émail décoré, distinguer le dessous et mesurer les fausses limites sur les motifs. |
| Chapeau d8 | Contrôle réservé. Examiner tressage, ruban, coutures et liserés. Comparer au témoin couleur car le brouillon exploite la chromaticité du ruban. |

Faire relire l'assiette et le chapeau indépendamment par deux personnes, sans prédictions
affichées. Mesurer leur accord avant arbitrage, conserver les zones sans avis et publier
la version des références. Aucune note de validation tant que la double relecture
indépendante n'est pas faite. Les labels de ces deux objets sont en version 1 (`labels-v4`) depuis le 2026-12-16,
relus par un seul membre du groupe et gardés sans correction.
En cas de doute, limiter la note aux zones d'accord et indiquer leur couverture.

Geler code, poids, graines, seuils et protocole. Écrire les cartes avant d'ouvrir
les annotations. Sur la partie uniforme confirmée de l'assiette, vérifier qu'aucune
frontière de peinture ne crée une nouvelle matière. Sur le chapeau, rapporter l'IoU
du ruban et les écarts de mIoU symétrique et d'ARI face aux témoins, dont la couleur
seule. Deux objets constituent une vérification ciblée. La généralisation à un autre
dispositif calibré reste à établir.

## Livrables de chaque essai

Une fiche préalable dans le suivi, puis le commit, les commandes, les versions des
données, les prédictions archivées sous `runs/<ID>/`, les tableaux par scène, les cartes
d'erreur et une conclusion. Publier dans le dépôt les synthèses et les scripts de
reproduction. Distinguer ce qui améliore le découpage, ce qui améliore le regroupement
et ce qui change seulement la localisation des contours.
