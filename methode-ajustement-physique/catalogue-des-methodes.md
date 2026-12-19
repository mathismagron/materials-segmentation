# Catalogue des méthodes de segmentation de la branche

Ce catalogue couvre les méthodes jusqu'à E044. Pour la suite, lire `encodeur-spatial.md` (E051, E052),
`segmentation-ouverte.md` (E054 à E059), `signatures-et-regroupement.md` (E060 à E062), `stabilite-entre-vues.md`
(E063 à E067) et `controles-s29.md` (S29).

Écrit le 2026-12-13 (fiches E026 à E029 du [suivi](TRACKER.md)). Une fiche par méthode : ce qu'elle mesure, comment
elle décide, où est le code, comment la lancer, ce qu'elle tient, ce qui la casse. Les chiffres sont dans le
[tableau de bord](tableau-de-bord.md), qui se régénère. Ce document les commente sans les recopier, sauf quelques
valeurs repères. Il sert aussi de point d'entrée à un agent qui cherche des pistes d'amélioration : voir les deux
dernières sections.

Toutes les méthodes reçoivent la même chose : la table des mesures d'un objet (`matseg/mesures.py`), c'est-à-dire,
pour des points tirés sur le maillage, l'intensité RVB sous chaque LED dans chaque vue, divisée par l'éclairement
prédit de la LED, avec les drapeaux (ombre, saturation, LED exclue). Aucune ne lit de carte de réflectance, de nom de
matière ni de vérité. Aucune ne reçoit le nombre de matériaux, sauf la référence par la couleur.

## Réponse courte au 2026-12-14

Le [suivi](TRACKER.md) ajoute E036 à E039. À la densité d'E032, la frontière d'E018 quand elle sépare
est celle de deux groupes de positions. Elle mérite donc de servir de référence pour décider de fusionner
deux morceaux, avec une réserve forte sur la localisation. Sur les deux formes du banc testées en simulation,
E037 tient mieux la couleur qu'E020 F et suit les deux orientations, avec une précision insuffisante.
Sur les facettes, E016 amplifie aux points invisibles une petite variation des étiquettes observées.

Mise à jour du soir (E030 à E035, bilan complet dans [etat-et-perspectives.md](etat-et-perspectives.md)) :

- **Le contrôle par changement de couleur (E032) est obligatoire.** Seule **E018** le tient sur les deux
  géométries (`lego`, `rock`). E020 F et P coupent un plastique coloré, E020 P suit même la couleur. E023 et E024
  le tiennent mais ne séparent presque pas deux plastiques. E027, E031 et E033 à E035 ne le tiennent pas.
- La préférence pour E018 à la suite d'E032 est à nuancer depuis E036. L'encodeur par point reste une piste.

Avant la mise à jour du soir :

- **Sur le réel, la meilleure est E020 F** (taux de pics par fenêtres, groupes par modes) : la seule avec E018 et
  E020 P à séparer les deux sphères de calibration, la meilleure sur `moka_pot`, et `lego` laissé d'une pièce. Mais
  le réel n'a que deux cas à plusieurs matières.
- **La plus sobre en vrai est E024** : bon nombre de matériaux partout, aucune coupe en trop, mais elle sépare peu.
- **La plus puissante sur le banc est E027** (réglée dessus) : seule à trouver la bande, le bol, les métaux colorés et
  le croisement. Elle invente des matériaux sur toute surface brillante réelle.
- **E016 ne perd presque rien** quand la géométrie se dégrade, mais sépare peu, en vrai comme sur le banc.
- **Le plus prometteur** : la décision prudente des taux de pics (E020) combinée aux descripteurs de lobe d'E027,
  qui voient ce que les pics ne voient pas (frontières fines, métaux). Piste 1 en fin de document.
- Aucune méthode n'est validée. Score de « tout en un groupe », pour comparer : 0,46 sur le banc, 0 sur la géométrie
  dégradée, 0,56 sur le réel.

## Vue d'ensemble

| Méthode | Preuve d'un matériau | Décision du nombre | Étiquetage | Code |
|---|---|---|---|---|
| E016 | résidu d'un ajustement physique (diffus d'Oren-Nayar, lobes GGX, métaux) | énergie de la coupe, retrait tant qu'il coûte moins de 0,047 par point | coupe de graphe | `chaine.segmenter_revisee` |
| E018 | taux de pics de reflet net par morceau de surface | saut d'un facteur 3 entre taux triés | un morceau, une étiquette | `pics.py` |
| E020 F et P | taux de pics par fenêtre glissante | modes de l'histogramme (F) ou mélange de binomiales (P) | groupe le plus vraisemblable pour la fenêtre | `groupes.py`, `descente.py` |
| E023 | profil de contraste par bande d'angle au reflet, par voisinage | scissions récursives confirmées sur des poses réservées | ancres puis propagation géodésique | `pics_locaux.py` |
| E024 | E023, puis largeur GGX vérifiée par point, F0 de 4 % | candidats de largeurs à un facteur 1,6 | coupe de graphe sur log des coûts | `pics_verifies.py` |
| E027 | lobe GGX par point, amplitude libre par canal | ancres : au moins 15 points qui préfèrent nettement le candidat | coupe, puis propagation géodésique hors ancres | `lobes.py` |
| E037 | pics au seuil absolu, exposition pondérée par classe d'angle | modes d'E020 F | coût de Poisson par fenêtre | `pics_angles.py` |
| E042 | pics d'E037 | modes d'E020 F, comme E037 | propagation et séparation des comptes de Poisson, plus proche point exposé | `pics_adaptatifs.py` |
| E043 | pics d'E037 pour le nombre, coûts d'E016 | modes d'E020 F, comme E037 | chemin de retraits d'E016 au nombre des pics, aux points exposés, plus proche point exposé ailleurs | `pics_adaptatifs.py` |
| E044, arêtes | coûts de Poisson d'E042 | groupes effectivement attribués par E042 | coupe pondérée par l'angle des normales et le doute des deux voisins | `contours.py` |
| couleur* | albédo de Lambert RVB | **reçoit le vrai nombre** | k-moyennes | `banc_cluster.predire` |

E019 (descente au point par coupe de graphe ou par fenêtre à partir des groupes d'E018) est remplacée par E020 et
n'est pas au tableau de bord.

## Les méthodes une par une

### E016, la chaîne révisée (chaîne par défaut, non validée)

- **Mesure** : ajuste à chaque point un diffus (Oren-Nayar, σ choisi par objet) et un lobe de reflet GGX pris dans
  une grille (19 largeurs, 16 forces, plus des métaux colorés). Coûts robustes : une mesure saturée compte comme une
  borne basse, les valeurs aberrantes sombres (ombres manquées) sont écartées. Normale affinée par matériau.
- **Décide** : part de candidats, retire le matériau le moins utile tant que son retrait coûte moins de 0,047 en log
  du résidu moyen par point (règle A). Coupe de graphe à 10 voisins, `lam` de 3.
- **Code et commande** : `matseg/chaine.py`, `calcul.py` (PyTorch, processeur ou GPU), `ajustement.py`, `diffus.py`.
  Sur un objet réel : `uv run python -m matseg.etape_c moka_pot_d8`.
- **Tient** : le croisement de trois matières `s03` mieux que les méthodes à pics. La plus stable quand la géométrie
  se dégrade. Ne coupe jamais un objet mat.
- **Casse** : rejette toute matière de quelques pour cent (la règle moyenne sur tous les points, S19). Coupe la
  sphère brillante et la rugosité variable en deux (lobe hors modèle, S20). Sur le réel, met les deux sphères de
  calibration dans un seul matériau. 54 s par scène à 6 000 points sur processeur.

### E018, taux de pics par morceaux (xelema)

- **Mesure** : un pic est une mesure à moins de 10° du reflet miroir qui double au moins la prédiction mate du point
  (Lambert ajusté sur les mesures à plus de 20° du reflet) et dépasse 0,1 en réflectance absolue. Les saturées
  comptent. Taux d'un morceau : pics sur mesures dans la bande de 10°.
- **Décide** : morceaux par k-moyennes sur la position (2 500 points chacun). Un morceau donne un avis s'il a 2 000
  mesures dans la bande. Taux triés, coupure à chaque saut d'un facteur 3.
- **Code et commande** : `matseg/pics.py`. `uv run python -m matseg.pics sphere_lambertian sphere_specular`.
- **Tient** : deux objets séparés, l'un brillant, l'autre mat, en vrai comme sur le banc. Aucun pic sur un objet mat
  (`rock`), donc aucune fausse alarme. Sur `moka_pot`, deuxième derrière E020 F (annotation approximative).
- **Casse** : un morceau à cheval sur deux matières reçoit une seule étiquette (frontière interne). Le taux dépend
  de la géométrie : un flanc peu vu près du reflet passe pour une autre matière (`lego`, E021). Le seuil d'un pic
  dépend de l'albédo (relecture du 2026-12-13, D2). Ne voit pas les métaux autrement que comme « brillant ».

### E020 F et P, taux de pics par fenêtres (xelema)

- **Mesure** : les pics d'E018. Chaque point réunit ses plus proches voisins jusqu'à 2 000 mesures dans la bande.
- **Décide** : F, les modes de l'histogramme des taux de fenêtre, séparés par un creux. P, un mélange de lois
  binomiales sur les comptes par point, nombre par le BIC, composantes réunies à moins d'un facteur 3.
- **Étiquette** : chaque point prend le groupe le plus vraisemblable pour sa fenêtre.
- **Code et commande** : `matseg/groupes.py`, `matseg/descente.py`. `uv run python -m matseg.groupes moka_pot_d8`.
- **Tient** : **la meilleure méthode sur le réel** (E029) : deux sphères parfaitement séparées, `moka_pot` le mieux
  séparé de toutes les méthodes, `lego` et `rock` d'une pièce. Les grandes frontières internes, que E018 ne tient
  pas. Ne perd rien quand la géométrie se dégrade. Sur le banc, F ne coupe aucun objet d'une matière.
- **Casse** : la résolution d'une fenêtre (6 mm environ). F perd une tache brillante de 3 %, P une minorité mate.
  Ne trouve ni la bande, ni le bol, ni les métaux (un métal n'est que « brillant »). Même dépendance à la géométrie et
  à l'albédo qu'E018. Sur la sphère brillante réelle, F laisse un petit second groupe.

### E037, pics par fenêtre selon la couverture angulaire

- **Mesure**. L'excès de réflectance doit dépasser 0,1. Chaque occasion de voir un pic est pondérée par
  la fréquence relative des pics de sa classe angulaire sur l'objet. La fréquence vaut zéro si aucun pic
  n'a été vu à ces angles.
- **Décision**. Les fenêtres d'E020 F cumulent 2 000 occasions pondérées. Les modes donnent les groupes,
  puis un coût de Poisson affecte chaque fenêtre. Propagation par proximité pour les fenêtres sans avis.
- **Limite**. Le profil de l'objet mélange les matières. Le nombre juste et une bonne stabilité sur les
  deux formes d'E036 ne suffisent pas, les frontières restent décalées. Sur les photos de la cafetière (E040), E037 dépasse E020 F
  à 20 000 points et passe derrière à 6 000. E041 montre une coupe transverse stable mais très mal placée
  sur la géométrie de `lego` avec des mesures simulées.
  Commande et comparaison à E020 F dans E037. E039 montre que le seuil absolu seul évite les fausses
  séparations sur le plastique unique de ces deux formes. Le générateur du tableau de bord sait noter E037, mais le
  tableau commité date d'avant et ne la contient pas encore.

### E042 et E043, la frontière après le nombre

- **Mesure**. Celle d'E037. E043 ajoute les coûts des matériaux d'E016 aux points qui ont une mesure à moins de 10°
  du reflet.
- **Décision**. Le nombre et les taux d'E037. E042 remplace les fenêtres fixes par une descente adaptative qui
  réunit les voisins tant que leurs taux restent compatibles, au sens de N KL / lambda (Polzehl et Spokoiny 2006).
- **Limite**. Mieux qu'E037 au contrôle étendu (11 cas réussis sur 16 contre 4) et sur le banc Blender (0,733 et
  0,781 de mIoU contre 0,706). E043 réussit 15 cas sur 16 au contrôle. E042 recule sur `moka_pot` à 20 000 points, E043 y échoue dès 6 000 (0,51). Les
  points jamais exposés au reflet restent extrapolés. Les erreurs de nombre d'E037 restent.

### E044, déplacer une frontière aux points douteux

- **Mesure**. L'écart entre les deux meilleurs coûts de Poisson sert à figer les points sûrs. Les
  points sans exposition ont une marge nulle. Le graphe à dix voisins écarte les normales opposées.
- **Décision**. Les arêtes géométriques réduisent le coût de séparation quand les deux extrémités sont
  douteuses. Comparaison avec la même coupe à poids uniformes. Les couleurs servent aux seuls contrôles.
- **Limite**. Sur les photos de la cafetière, le contrôle des régions sans appui rejette la coupe par
  arêtes. E045 montre surtout que corriger les seuls points douteux ne peut pas rattraper E037 à 20 000
  points. E046 et E047 étudient cette dépendance à la densité. L'annotation reste indicative.
- **Reproduction**. [Fiches et commandes](TRACKER.md#première-étape-géométrie-sur-la-base-e042).
  Les contrôles partiels ne sont pas inclus dans le tableau de bord des trois jeux.

### E023, profils de pics locaux (Mathis)

- **Mesure** : pour chaque point, un profil de contraste dans 11 bandes d'angle au reflet (1,5° à 37°), contraste
  rapporté à la médiane du point entre 16° et 28°, comprimé par `arcsinh`. Profils moyennés sur 24 puis 64 voisins.
- **Décide** : deux moyennes récursives sur les quatre bandes proches, chaque scission confirmée sur une moitié des
  poses réservée.
- **Étiquette** : ancres photométriques nettes, puis propagation par la plus courte distance sur le graphe.
- **Code et commande** : `matseg/pics_locaux.py`, lancé par `banc_cluster` ou `reel` (`e023_pics_locaux`).
- **Tient** : rapide (1,5 s), sobre sur le banc, bonnes taches de 3 et 10 %.
- **Casse** : crée des groupes intermédiaires aux frontières (trop de matériaux sur 3 scènes du banc). Très sensible au
  rendu et à la géométrie.

### E024, pics vérifiés (Mathis)

- **Mesure** : propositions d'E023, puis pour chaque point un coût par largeur GGX (40 largeurs), avec un diffus libre
  par point et par pose et un F0 imposé de 4 %. Le centre des pics (moins de 1,5°) est écarté.
- **Décide** : une largeur médiane par proposition, deux propositions distinctes si leurs largeurs diffèrent d'un
  facteur 1,6.
- **Étiquette** : coupe de graphe sur le log des coûts, borné à 4, poids de frontière de 0,12.
- **Code et commande** : `matseg/pics_verifies.py` (`e024_pics_verifies`).
- **Tient** : la meilleure méthode existante sur le banc du cluster, et la plus prudente en vrai : elle ne coupe aucun
  objet réel d'une seule matière et trouve toujours le bon nombre.
- **Casse** : le F0 imposé l'empêche de voir les métaux (`s06a`). Ne trouve ni la bande ni le bol. Chute de 0,94 à
  0,38 de mIoU sur `s01` d'un autre rendu du même banc, cause non cherchée. Sépare mal les deux sphères réelles.

### E027, lobe par point à amplitude libre (xelema avec un agent)

- **Mesure** : réflectance apparente q = π I / (E n·l). Par point, par pose et par canal, on retire une constante
  (couleur diffuse libre) et une forme (1 − n·l)⁵ (diffus sous vernis). Sur ce qui reste, pour 48 largeurs GGX,
  l'amplitude par canal la meilleure (positive). Trois sommes par point (Sqq, Sqs, Sss) donnent le coût exact de
  tout lobe. Le centre des pics est gardé.
- **Propose** : les points dont le lobe explique au moins la moitié de la variance entre LED, regroupés en largeur,
  amplitude et teinte. Un lobe plus étroit que 0,03 est ramené à A α² constant. Un candidat « sans lobe » en plus.
- **Décide** : coût 0,5 n log(C / C_min) par point et par candidat, chaque candidat étant une famille (largeur et
  amplitude à √6 près). On retire le candidat qui a le moins d'ancres tant qu'il en a moins de 15. Une ancre préfère
  son candidat d'au moins 0,1 en log du rapport des coûts.
- **Étiquette** : coupe de graphe d'E016, puis tout point qui n'est pas une ancre prend le matériau de l'ancre la
  plus proche le long de la surface.
- **Code et commande** : `matseg/lobes.py`. `uv run python -m matseg.lobes moka_pot_d8`.
- **Tient** : la seule à trouver sur le banc la bande de 3 mm, l'intérieur du bol, les cinq reflets dont l'acier et
  l'or, et le croisement. Meilleure mIoU sous géométrie dégradée, mais c'est elle qui perd le plus face au maillage
  exact (E016 et E020 ne perdent presque rien). Les lobes retrouvés sont justes (α de 0,478
  et 0,023 pour 0,49 et 0,0225 sur `s01`).
- **Casse** : sur le réel, coupe toute surface brillante en plusieurs matériaux (sphère brillante, métal de
  `moka_pot`, plastique de `lego`). Sur le banc, ne sépare pas deux sphères isolées : la sphère mate ne contredit pas
  un lobe très étroit. Réglée sur le banc : ses chiffres sur le banc ne comptent pas comme un test.

### E030 et E031, nombre de matériaux contre des placebos de l'objet (agent, 2026-12-13)

- **Mesure** : celle d'E027 (sommes par point), calculée aussi sur les poses paires et sur les impaires.
- **Statistique** : gain relatif de deux lobes contre un pour deux zones, ajustés sur une moitié des poses, jugés
  sur l'autre. Loi nulle tirée de l'objet : le même gain pour des coupes placebo (frontières parallèles ou plans
  aléatoires) à l'intérieur de chaque zone. Une séparation est gardée si elle fait au moins 2 fois le plus fort
  placebo. Fondement : `piste-decision-auto-calibree.md`.
- **E030** fusionne les matériaux d'E027. **E031** fusionne de petites régions découpées par la position seule
  (60 points), puis étiquette comme E027 avec un lobe par groupe.
- **Code et commande** : `matseg/placebo.py`, lancés par `banc_cluster` ou `reel` (`e030_placebo`, `e031_regions`).
- **Tient** : la sphère brillante, réelle comme du banc, reste d'une pièce. E031 sépare les deux sphères réelles
  (mIoU 0,98) et `moka_pot` (0,64), le meilleur résultat d'une méthode à lobe. La statistique, appliquée à la vraie
  partition, sépare nettement (diagnostic de la fiche E030).
- **Casse** : E030 fusionne des matières qu'E027 avait mal regroupées (deux sphères en 1). E031 coupe `lego` par la
  couleur : un lobe très large à amplitude libre par canal se comporte comme un diffus coloré (la coupe suit la
  peinture au lieu du matériau et le contrôle E032 échoue. L'albédo est libre depuis le 2026-12-15, c'est la
  dépendance à la seule couleur qui pose problème). Les deux perdent la bande, le bol et des métaux de `s06a`, et reculent sous géométrie
  dégradée.
  Les chiffres réels d'E031 ne sont pas à l'aveugle (fiche E031).

### couleur*, la référence par la couleur

- k-moyennes sur l'albédo de Lambert RVB de chaque point (mesures à plus de 20° du reflet), **avec le vrai nombre
  de matériaux**. Elle montre ce que donnerait une segmentation par la couleur, à battre (`PROJET.md`). Son « nombre
  juste » ne veut rien dire. Elle réussit sur le bol pour une raison géométrique : l'intérieur reçoit plus de lumière
  réfléchie.

## Lire le tableau de bord

Trois jeux, à ne jamais moyenner sans les regarder un par un :

- **banc du cluster** (E026) : 12 scènes et la paire de sphères, vérité exacte. Données de développement pour E027,
  et pour E023 et E024 sur deux scènes (`s01`, `s02a`, d'un autre rendu)
- **géométrie dégradée** (E028) : `s01` et `s03` du banc rendu en local, maillage exact puis bruité (5° d'erreur de
  normale) ou décimé et lissé. Aucune méthode n'y a été réglée
- **réel** (E029) : les deux sphères de calibration ensemble et seules, `rock`, `moka_pot` (labels relus en 3
  matières), `lego` et `sneakers` en d4 (16 classes relues). Vérité relue pour `moka_pot` et `sneakers`, objet
  d'origine pour les sphères. Le tableau commité date d'avant `sneakers` et des labels relus.

Notes, par jeu :

- **Sobriété** : part des objets d'une seule matière laissés en un seul groupe. 1 est le but. « Tout en un groupe »
  l'obtient aussi, d'où les autres notes
- **Séparation (gain)** : sur les objets à plusieurs matières, (mIoU − mIoU de « tout en un groupe ») / (1 − mIoU
  de « tout en un groupe »). 0 : pas mieux que ne rien séparer. 1 : parfait. La mIoU apparie groupes et matières
  par la méthode hongroise, une matière sans groupe compte 0
- **mIoU multi, ARI multi** : les mêmes scènes, sans normalisation
- **Nombre juste, trop, trop peu** : sur toutes les scènes du jeu
- **Matière moins couleur** : ARI contre la matière moins ARI contre la couleur, sur les scènes où les deux
  diffèrent et où la couleur a au plus 10 valeurs (`s03`). Positif : la méthode suit la matière plus que la couleur
- **Perte en géométrie dégradée** : mIoU sur le maillage exact moins mIoU sur les deux variantes dégradées
- **Score** : moyenne de la séparation (gain), de la sobriété et du nombre juste. Convention de lecture rapide. Une
  méthode qui ne sépare rien a un score d'un tiers à deux tiers selon la part de scènes d'une matière

Ce que le tableau ne mesure pas : le relief fin (S14), les matériaux transparents, la cohérence entre vues, une
autre disposition des LED (P8). Le réel a trois cas à plusieurs matières : les deux sphères
ensemble, `moka_pot` et `sneakers`.

## Protocole pour proposer une amélioration

Pour un humain ou un agent. Le but n'est pas de monter le score du banc, mais de faire mieux en vrai.

1. Lire `PROJET.md` (P1 : deux points sont du même matériau s'ils réagissent de la même façon à l'éclairage, et
   l'albédo est libre à toutes les étapes depuis le 2026-12-15), ce catalogue et le tableau de bord.
2. Écrire la fiche de l'expérience avant le calcul (numéro suivant du suivi) : la question, la variante, les
   critères, et les scènes qui serviront au réglage.
3. Ne régler que sur le banc du cluster. Juger sur la géométrie dégradée et le réel, sans y toucher aux constantes.
   Une variante qui ne gagne que sur le banc ne compte pas.
4. Une méthode ne lit jamais `verite/` ni les étiquettes. Seule la notation les lit (`banc_cluster.verite`,
   `reel.verite`). La géométrie du plateau, lue dans `verite/scene.json`, est la seule exception, faite pour toutes
   les méthodes.
5. Brancher la méthode dans `banc_cluster.predire` et `banc_cluster.METHODES`, dans `reel.METHODES`, et dans
   `tableau_de_bord.METHODES` et `DENSITE`. Puis :

   ```
   $env:MATERIALS_SEG_DATA = "D:/materials-seg-data"
   uv run python -m matseg.banc_cluster s00_sphere_mate s00_sphere_brillante s00_ensemble s01_sphere_coupee s02a_tache_3 s02b_tache_10 s02c_bande s03_croisement s04_facettes s05_rock s06a_reflets s06b_rugosite_variable s07_bol --methodes <nom>_<densité> --bilan
   uv run python -m matseg.banc_cluster --jeu synthetic s01_sphere_coupee s08_s01_bruite s08_s01_lisse s03_croisement s08_s03_bruite s08_s03_lisse --methodes <nom>_<densité> --bilan
   uv run python -m matseg.reel --methodes <nom>_<densité>
   uv run python -m matseg.tableau_de_bord
   uv run pytest
   ```

6. Les tables sont en cache : banc du cluster sous `derived/mesures/synthetic-cluster/` (8 Go), banc local sous
   `derived/mesures/synthetic/` (4 Go), réel sous `derived/mesures/` (11 Go). Une méthode à 6 000 points tourne en
   quelques dizaines de secondes par scène sur processeur. Un calcul de plusieurs heures (réseau, grille de
   réglages) passe sur Modal ou le cluster. Il faut alors envoyer les tables une fois sur un volume, car les
   envoyer prend plus de temps que le calcul.
7. Rapporter les trois jeux, même quand ils déçoivent, et mettre à jour ce catalogue.

## Pistes d'amélioration relevées

Chaque piste dit d'où elle vient. Aucune n'est essayée, sauf mention.

0. **Contrôle par changement de couleur** (E032, 2026-12-13, rôle précisé le 2026-12-15 : il mesure la robustesse
   à la peinture et aide à comprendre les erreurs, il n'interdit pas l'albédo) : `uv run python -m matseg.controle_couleur
   lego_d8 rock_d8 --methodes <nom>` puis `--bilan`. E018 le tient sur ces deux géométries, avec la réserve
   d'E036. Ajouter `--etendu` aux deux commandes pour le second tirage de bruit, le témoin par position et la
   seconde coupe. Vérifier `reussi` en plus de `tenu`. La fuite par la forme
   du diffus est fermée par `invariant.FORMES_E034` (diffus de Lambert à normale libre par vue, lobe gris). Reste
   la coupe d'une seule matière par la géométrie, qui rend la sortie sensible au bruit, donc à la couleur.

1. **Décider du nombre de matériaux avec deux preuves.** Les taux de pics (E018, E020) séparent deux objets entiers
   sans se tromper en vrai. Le lobe d'E027 sépare les frontières internes et les métaux, mais invente des matériaux
   en vrai. Garder un candidat d'E027 seulement si sa zone a aussi un taux de pics différent, ou l'inverse.
2. **Rapprocher le banc du réel avant de régler.** Simuler l'écrêtage en pleine résolution puis la réduction en d8,
   et des erreurs de calibration des LED (8 à 16 % sur les LED basses, mesurées sur `rock`). Vérifier que le banc
   reproduit la sur-segmentation d'E027 sur la sphère brillante réelle. C'est la cause supposée de l'échec d'E028.
3. **Repérer les pixels partiellement saturés** sur MARTINE : comparer d4 et d8 (`lego` existe aux deux), ou marquer
   une mesure dont l'intensité plafonne quand le reflet prédit monte.
4. **Remplacer les descripteurs par un encodeur appris** (étape D). Entrée : le profil de chaque point en angles
   (angle au reflet, n·l, n·v), ou les sommes d'E027. Sortie : un vecteur par point, appris par contraste (même
   matière ou non) sur un corpus du banc tiré au hasard : dispositifs, matériaux, BRDF MERL, écrêtage, normales
   bruitées. Les 12 scènes du banc et le réel restent pour l'évaluation. Calcul sur Modal ou le cluster.
5. **Zone jamais vue près du reflet.** Sur `s01`, toutes les erreurs d'E027 y sont : elle est étiquetée par
   proximité. Pistes : un a priori géométrique (arêtes, courbure, Q13), ou une carte de confiance à côté de
   l'étiquette (Q16 l'autorise).
6. **Comprendre la chute d'E024** d'un rendu du banc à l'autre (0,94 à 0,38 sur `s01`). Les deux rendus diffèrent
   par la hauteur du plateau et le bruit. Une méthode aussi sensible ne passera pas au réel.
7. **Ce que le centrage par vue efface.** E027 retire tout ce qui est constant dans une vue : une matière qui ne
   diffère que par son diffus (relief fin, S14, rétrodiffusion) est invisible. Il faut une autre mesure.
8. **Plus de vérité réelle.** `moka_pot` (3 matières) et `sneakers` (16) ont des labels relus en version 1, `plate`
   et `straw_hat` aussi (`docs/donnees-partagees.md`). Restent à faire : une relecture indépendante de ces labels
   avant toute validation (voir `controles-s29.md`), et la relecture de `lego` (briques transparentes), encore en
   version 0 non relue.
