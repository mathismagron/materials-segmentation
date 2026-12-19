# Faut-il lancer un entraînement sur Vulcan ?

Avis du 2026-12-14 pour la méthode d'ajustement physique. Expériences et commandes dans
[le suivi](TRACKER.md). Avis conservé tel quel pour l'historique. Suite : la décision du 2026-12-14 du suivi a
donné la priorité à E054 à E056, le Transformer moyen E055 a été entraîné sur Vulcan (voir
[segmentation-ouverte.md](segmentation-ouverte.md)) et le pilote E053 n'a pas été soumis.

**Oui pour développer une petite brique apprise à partir des mesures. Je reporterais le calcul
sur Vulcan.** L'essai E050 sur CPU gagne près du reflet, mais la majorité des points se trouvent
ailleurs et le réseau est plus sensible à la clarté diffuse. La prochaine expérience doit tester
la mise en commun de mesures voisines. Un modèle plus gros ne répond pas à cette question.

## Ce qui est prêt

La table contient les directions, intensités corrigées, correspondances point-vue et drapeaux.
Elle suffit pour comparer des descripteurs. Conserver l'ajustement analytique comme témoin,
la simulation et les contrôles de couleur. En revanche, la chaîne par défaut E016 n'est pas validée.
Le nombre de matériaux, les points peu observés et la dépendance à la densité restent ouverts.

- Sur les douze scènes historiques de E042-B2, E043 obtient 0,781 de mIoU. Cinq scènes à un seul
  matériau ont 1. Les sept autres donnent environ **0,626** en moyenne d'après les valeurs arrondies.
  Le nombre est juste pour 4 des 7. Le croisement, les cinq reflets et le bol résistent.
- À 6 000 points sur la cafetière, E043 tombe à 0,507 contre 0,706 pour E037. À 20 000 points,
  E037 atteint 0,839. Ne pas comparer des densités différentes pour choisir une méthode.
  E047 fait tomber E042 de 0,755 à 0,646 sur les mêmes points annotés en changeant la densité
  du contexte. S25 reste utile pour isoler l'effet du profil angulaire avant propagation.
- E045 plafonne à 0,697 en corrigeant parfaitement les points douteux de la variante testée à
  20 000 points. Une frontière dessinée par SAM ne corrigera pas les erreurs déjà figées ailleurs.
- Dans la fiche [E048](TRACKER.md#expériences), reçue dans la branche de la méthode le 2026-12-15
  (résultats au commit [aab4d14](https://github.com/mathismagron/materials-segmentation/commit/aab4d14)),
  la simulation sur sphère suggère de tester l'erreur de normale et les zones de plusieurs points.
  L'observateur connaît les deux zones et utilise une famille de lobes et un seuil particuliers.
  Son score ne constitue pas un plafond mathématique pour un autre estimateur. Comparer les lignes
  « hors famille » et « pessimiste » pour isoler la normale, car le passage direct de « réaliste »
  à « pessimiste » change aussi de famille. La définition d'exposition diffère de E049.

## E049. Ce que contient le disque local

L'inventaire porte sur `synthetic-cluster` sous `MATERIALS_SEG_DATA`. Il ne décrit pas le stockage
distant. Dix scènes, 84 poses de 30 LED, 25 200 EXR éclairés en d8, plus 840 noirs et 840 masques.
Les noms et tailles non nulles des entrées ont été vérifiés. Neuf EXR éclairés par scène ont été
décodés et contrôlés à 1 196 × 797 × 3, ainsi que toutes les cartes de matière disponibles.
Les labels par face et par nuage sont lisibles sur les dix scènes, avec un million de points par scène.
Aucun contrôle exhaustif des EXR ou du recalage 3D n'a été fait.

| Cas | Matières par scène | Cartes 2D | Vues avec ≥ 2 matières | Dont ≥ 1 % chacune |
|---|---:|---:|---:|---:|
| Deux sphères s00, facettes s04 et roche s05 | 1 | 336 | 0 | 0 |
| s01, sphère coupée | 2 | 84 | 84 | 78 |
| s02a, tache de 3 % | 2 | 84 | 78 | 62 |
| s02b, tache de 10 % | 2 | 84 | 83 | 74 |
| s02c, bande de 2,39 % du nuage | 2 | 84 | 84 | 83 |
| s03, couleurs croisées | 3 | 84 | 84 | 84 |
| s06a, cinq reflets | 5 | 0 | inconnu | inconnu |
| Total disponible | | 756 | 413 | 381 |

Le seuil de 1 % est descriptif, rapporté aux pixels étiquetés hors fond. Il ne faut pas éliminer
les petites zones des scores. Retrouver les cartes de s06a ou les reprojeter depuis les faces et
vérifier les silhouettes. Les bruts locaux s'arrêtent à la pose 53.
`s06b_rugosite_variable` et `s07_bol` ont été récupérées le 2026-12-15 et notées en E059 (banc de douze scènes).
Le cas `s00_ensemble` est une combinaison logique.

**Risque de mémorisation.** Une seule configuration caméra, une liste de poses, une calibration LED
et une graine d'après les dix descriptions. Quatre des cinq scènes multimatériaux annotées en 2D
réutilisent le même couple de plastiques. Une séparation aléatoire par image ou par point retrouve
la même surface des deux côtés. Les ID sont locaux à chaque objet. Utiliser ces cas pour détecter les
régressions. Ils ont déjà servi au développement. Un test final demande des scènes nouvelles.

Trois tables MARTINE locales en d8, 50 000 points chacune. Exposition potentielle si au moins une
LED admissible a un angle normale / demi-vecteur ≤ 10° et n·l > 0,2. Les saturations sont acceptées
comme dans [le calcul des pics](matseg/pics.py). Cela ne garantit aucun reflet mesuré.

| Objet | Médiane des fractions visibles exposées par vue | Min à max | Union des 84 vues sur 50 000 points | Après filtre du diffus sur 84 vues |
|---|---:|---:|---:|---:|
| lego | 2,02 % | 0,73 à 51,20 % | 86,10 % | 43 046 |
| moka_pot | 6,47 % | 1,23 à 24,46 % | 80,77 % | 40 357 |
| rock | 17,15 % | 7,90 à 29,93 % | 83,62 % | 41 808 |

À une vue, le calcul de pics exige 30 LED valides au-delà de 20° pour ajuster le diffus,
puis au moins une LED à 10° ou moins. Avec 30 LED, **zéro point admissible**, vérifié sur les
trois tables. Ce problème concerne cette règle, pas toute la physique. Pour une vue, ajuster
le diffus sur les mesures disponibles avec une incertitude et un contexte local. Évaluer toutes
les poses, y compris les poses pauvres. Une carte issue des 84 vues reprojetée en 2D est un résultat
multivue, à présenter séparément.

## E050. Ce qu'a appris une première sonde

[Code](matseg/sonde.py). Une vue, deux plastiques gris de rugosités GGX α = 0,07 et 0,30,
F0 = 0,04. Le petit réseau partage le même calcul entre LED puis regroupe par moyenne et maximum
masqués. Entrées par LED, cosinus d'incidence et de vue, fonction de n·h et résidu après retrait
d'un diffus de Lambert libre. Référence analytique de cette expérience, le plus petit résidu
quadratique entre les deux hypothèses GGX avec le même retrait. Ce témoin est plus simple que E016.

Trois entraînements CPU de 600 pas sur des directions aléatoires de 12 à 36 LED. Au test, tirage
de 4 096 couples point-vue par objet sur les tables réelles. Deux observations simulées par couple,
une par matière, mêmes nuisances. On garde 11 492 couples dont 1 388 exposés après filtrage
(n·v > 0,15 et au moins six mesures utilisables avec n·l > 0,2). Ce tirage pondère davantage les
poses riches en points visibles que la médiane de E049. Seules les directions et la visibilité
proviennent de MARTINE. Aucune photo ni carte du banc ne sert de cible.

| Test | Exactitude physique | Exactitude réseau | Décisions modifiées par la clarté, physique | Réseau |
|---|---:|---:|---:|---:|
| GGX, tous | 66,67 % | 65,07 % | 11,21 % | 21,75 % |
| GGX, exposés | 88,30 % | 90,38 % | 6,31 % | 10,43 % |
| GGX, autres | 63,68 % | 61,56 % | 11,95 % | 23,35 % |
| Beckmann, tous | 67,49 % | 68,08 % | 9,13 % | 20,55 % |
| Beckmann, exposés | 89,96 % | 96,26 % | 2,63 % | 5,94 % |
| Beckmann, autres | 64,32 % | 64,19 % | 10,07 % | 22,57 % |

Moyenne à poids égal des trois objets, puis des trois graines pour le réseau. Hasard à 50 %.
Même test pour les trois graines, donc aucune preuve statistique de transfert. La clarté a devient
0,9 − a, pour a entre 0,05 et 0,85, à erreurs identiques. Une normale perturbée et un gain multiplicatif
font dépendre le résidu du diffus même après sa projection. L'instabilité observée ne prouve pas que le
réseau classe par couleur. Elle suffit à rejeter cette version comme brique robuste à la peinture.
Depuis le 2026-12-15, P1 autorise l'usage de l'albédo à toute étape, et la recoloration sert de contrôle de
robustesse, pas de critère de conformité.

Limites importantes. F0 et deux largeurs connus, bruit de normale de paramètre 1,5°, gain indépendant
de 3 % par mesure, bruit noir de 0,0004. Aucune saturation simulée, aucune variation spatiale ou
texture, pas de test RGB, pas de métal, pas de K inconnu. Beckmann change la forme du lobe,
sans ajouter les autres défauts de E015. Il s'agit d'une classification binaire simulée.
Les scores ne sont comparables ni à la mIoU de segmentation ni à la puissance de E048.

## Quel apprentissage financer ?

1. **D'abord, apprendre la similarité entre deux petites zones.** Garder un encodeur partagé sur les
   mesures calibrées, ajouter des voisinages à plusieurs rayons physiques et une estimation de confiance.
   Conserver une voie pour l'excès spéculaire RGB afin de distinguer les métaux. Éviter les coordonnées
   absolues et les numéros de LED. Pour les deux mats, tester la variation spatiale des résidus avec
   l'éclairage. Des points indépendants ne simulent pas la trame d'un tissu.
2. **Superviser avec le simulateur.** Positifs de même matière avec albédo, normale, densité et dispositif
   différents. Négatifs de même albédo avec matières différentes. Inclure les variations continues au
   sein d'une matière et les petits îlots. Commencer par une perte binaire sur les paires et une pénalité
   de changement de signature à la recoloration. Varier gains par LED partagés dans une scène, normales
   corrélées, occultations, saturation avant réduction, positions et nombre de sources. Réserver une famille
   de BRDF et un dispositif entiers. Vérifier la séparabilité de BRDF mesurées (S15) avant une campagne.
   [PS-FCN](https://arxiv.org/abs/1807.08696) fournit un précédent pour l'agrégation sans ordre en
   stéréophotométrie. Sa cible est la normale.
3. **Séparer représentation et partition.** Mesurer les paires, puis regrouper avec K estimé en testant
   les fusions contre des partitions témoins comme E030. Comparer aussi des zones disjointes pour réunir
   une même matière. Mesurer l'incertitude sans laisser de point sans étiquette. Garder la même règle de
   regroupement pour comparer les descripteurs. Une variante à K donné reste un diagnostic.
4. **JEPA comme expérience complémentaire.** [I-JEPA](https://arxiv.org/abs/2301.08243) prédit dans un
   espace latent des régions cachées. Ici, masquer des bandes angulaires entières ou des poses et prédire
   la représentation cible conditionnée par les directions. Utiliser une cible à moyenne mobile, des
   recolorations indépendantes et une supervision de similarité en parallèle. Comparer à l'encodeur seul
   et à la prédiction du résidu physique masqué. Surveiller la variance des signatures et un témoin géométrie
   seule. Un bon prédicteur peut apprendre surtout l'orientation ou l'identité du point.
5. **SAMa comme référence.** Le [papier fourni, v1](https://arxiv.org/abs/2411.19322v1), sections 3 et 4,
   tableau 1 et annexe A.1, adapte notamment la mémoire et le décodeur de SAM2, encodeur gelé,
   sur 500 vidéos variées de 30 images. La mIoU de 0,69 contre 0,36 pour SAM2 sur leur synthèse
   mesure une sélection au clic. La [v2, section 5.1](https://arxiv.org/pdf/2411.19322v2) traite la
   partition par clics automatiques successifs. Rapporter séparément sélection guidée et partition
   automatique, sur une somme des LED par pose avec exposition commune. Les LED ne sont pas un trajet
   caméra. [SAM2](https://arxiv.org/abs/2408.00714) gelé pourrait proposer des régions si Q13 est levée.
   Autoriser les fusions à travers une frontière de couleur et les coupes internes. Risque de biais
   à quantifier sur s03 et s04 avant tout ajustement des poids.

### Conditions proposées pour réserver du calcul

- D'abord sur CPU, comparer le point et la zone, avec et sans pénalité de recoloration. Imposer
  une meilleure exactitude globale et hors exposition que le témoin, sans plus de bascules à la
  recoloration, sur des tirages indépendants. Distinguer recoloration seule et répétition du bruit.
  Répéter en RGB avec contrôle du reflet coloré. Un échec oriente vers les normales et le signal local.
- Sur réussite, demander **une L40S, 4 CPU, 32 Go et une heure** pour mesurer débit, mémoire et convergence.
  Estimation de départ, sans réservation. Préparer les données hors nœud de calcul et vérifier CUDA,
  un pas avant/arrière et la parité avec le CPU. Le [relevé du cluster](../docs/cluster.md) mentionne
  PyTorch 2.14.1, le [projet](pyproject.toml) demande au moins 2.15. Vérifier les roues disponibles
  sur Vulcan avant soumission. Le budget partagé d'environ cinq jours n'est pas un solde vérifié.
- Avant une campagne, figer des géométries, matériaux et dispositifs nouveaux. Évaluer à 1, 4, 16 et 84 vues
  avec un sous-ensemble fixé à l'avance. Rapporter mIoU après appariement, ARI, erreur sur K, frontières,
  IoU minoritaire, stabilité à 6 000 et 20 000 points et fausses coupes sur scènes homogènes. Séparer
  les cas simples des cas multimatériaux. Inclure couleur seule, géométrie seule et groupe unique.
- Sur le réel, faire relire la cafetière et réserver un objet entier annoté avant adaptation, par exemple
  une chaussure pour la trame. Les [préannotations](https://github.com/mathismagron/materials-segmentation/blob/614c9a4/docs/annotation.md)
  restent des hypothèses. Le masque transparent de lego et la soupape de la cafetière changent la définition
  des scores. Figer les zones évaluées et ne pas assimiler les anciens scores à ces nouvelles annotations.
