# Tracker de la méthode « ajustement physique »

Suivi de cette méthode : questions ouvertes, décisions datées, journal, expériences, lectures, prochaines étapes. Le
socle du projet (problème, définition d'un matériau, données, décisions communes) est dans `PROJET.md`, à la racine du
dépôt, et ce tracker ne le recopie pas. Les règles de travail sont dans `AGENTS.md`.

Les chemins de ce fichier partent du dossier de la méthode. Font exception `PROJET.md`, `AGENTS.md` et les chemins qui
commencent par `docs/`, qui partent de la racine du dépôt.

Règles :

- une entrée de journal par séance de travail, avec qui a travaillé et sur quelle branche
- une fiche par expérience, avec son identifiant (E007, E008...), la commande, le commit et le chemin de ses sorties
  dans `runs/`
- chaque décision est datée, avec sa raison. Une décision qui en remplace une autre le dit
- une question tranchée est cochée et renvoie à la décision ou à l'expérience qui la tranche

## État au 2026-12-21

[E085, photométrie dense P8, micro-relief O(2) et cohérence 3D multi-vues](e085-photometrie-dense-relief.md) (suite
d'[E084](e084-fusion-regions-denses.md) sur `feat/e085-phys-dense`, `67` tests verts, `0` avertissement,
`verite_open_count = 0`, `plate`, `straw_hat` et S30 bloqués dès l'import, `0,00` USD GPU). Calibrée uniquement hors
banc sur `martine/rock` et les deux sphères MARTINE (`12/12` `spheres_separees = 1,0` strict sans repli `ratio_pic`) :

- **Banc d8 à `V = 8` (`E085_m1f`, `29c9d90`, variante `D`)** : `ARI moy = 0,763` (plancher `0,644`), `mIoU = 0,829`,
  `mSym = 0,645`, `F1_b1 = 0,523` sur les `6` scènes multi-matériaux avec `5/5` témoins homogènes `K = 1/1` (`B` sans
  albédo à `0,708`, `5/5` homogènes `K = 1/1`, `s06a A = 0,894`, `s03 C = 0,935`, `s01 D = 0,972`, `s07_bol D = 0,673`,
  `moka_pot D alu = 0,909`, `plastique = 0,787`, `laiton A/C = 0,986`).
- **Palier à une vue (`V = 1`, `E085_m1f D`)** : `ARI moy = 0,480`, `mIoU = 0,617`, `mSym = 0,520`, `5/5` homogènes
  `K = 1/1` (`s07_bol = 0,964`, `s01 B = 0,884`, `s03 = 0,757`, `moka_pot laiton = 0,972`).
- **Micro-relief analytique `O(2)` en d4 (`E085_m2d`, `--micro-pentes`)** : calibration appariée `rock --micro-pentes`
  (`K = 1/1`, `4/4` `spheres_separees = 1,0`), lecture en flux basse RAM. Sur `sneakers` d4 (`15` classes visibles,
  `255` exclus), `A` sans albédo atteint `K = 15/15`, `ARI = 0,183`, `NMI = 0,382`, `mIoU = 0,111`, `F1_b2 = 0,369`
  (`C` : `ARI = 0,174`, `NMI = 0,386`, `F1_b2 = 0,383`).
- **Cohérence 3D multi-vues P7, P8 multi-bancs et scripts Vulcan** : sur `4` poses jusqu'à `61 deg`
  (`verite_open_count_3d = 0`), `s01` COVIS3D `ARI = 0,968` (`cross_ARI = 0,893`), `s03` COVIS3D `ARI = 0,915`
  (`cross_ARI = 0,912`), `moka_pot` COVIS3D `ARI = 0,549` (`cross_ARI = 0,810`) et `sneakers` d4 `cross_ARI = 0,643`
  sur `337 271` pixels co-visibles. Scripts SLURM hors ligne (`LF` vérifié) : `cluster/e080_vulcan.sbatch` et
  `cluster/e085_sneakers_vulcan.sbatch`.
- **Limites ouvertes (E016 reste la chaîne par défaut)** : sur-segmentation fine sur `moka_pot` et `s06a`, recoloration
  P1 `s03` (`|Delta ARI| = 0,033` en `A`, `0,278..0,287` en `B`/`D`) et plafond analytique sans VFM sur `sneakers` d4.

Référence précédente du même jour : [E084, fusion RAG bi-étage et VarPro sur régions denses 2 mm](e084-fusion-regions-denses.md) (pivot post-E083, voie A
de S30, variantes `A` à `D`, trois exécutions gelées `E084a` `fd7884b`, `E084b` `7f00574` et `E084c` `3983e53`, `0`
lecture de `verite/`, `57` tests verts, `plate` et `straw_hat` fermés).
Calibrée uniquement sur `martine/rock` d8, la chaîne lève les trois verrous d'E083 avec `100 %` de couverture (Q16) :

- **Meilleur bilan multi-matériaux à `V = 8` (`E084b`, variante `D`)** : `ARI moy = 0,537`, `mIoU = 0,727`,
  `mSym = 0,616`, `F1_b1 = 0,366` (contre `0,301 / 0,489` pour le témoin `couleur` et `0,000` pour `reseau-voisinage`
  V1), dont `s03_croisement` (`K = 3/3`, `ARI = 0,930`, `mSym = 0,926`), `s02c_bande` (`K = 2/2`, `ARI = 0,799`,
  `IoU_bande = 0,671`), `s07_bol` (`K = 2/2`, `ARI = 0,778`), `s06a` (`IoU_or = 0,946`, `IoU_acier = 0,787`) et
  `s06b` (`K = 1/1`, `ARI = 1,000`).
- **Gain sans albédo sur le réel (`E084c`, variante `A` à `V = 8`)** : `ARI moy = 0,307`, `mIoU = 0,534`, et sur
  `moka_pot` réel `mIoU = 0,954`, `ARI = 0,674` (`alu = 0,919`, `plastique = 0,976`, `laiton = 0,968`).
- **Premier palier probant à une vue (`V = 1`, `E084b`/`E084c`, variante `D`)** : `moka_pot` réel à `K = 3/3`,
  `ARI = 0,808`, `mIoU = 0,903`, `mSym = 0,903` (`alu = 0,969`, `plastique = 0,741`, `laiton = 1,000`), et
  `s01_sphere_coupee` à `K = 2/2`, `ARI = 0,826`, `mSym = 0,911` (`0,969` en `E084a C`).
- **Limites restantes (E016 reste la chaîne par défaut)** : `s01` tombe à `K = 1` à `V = 8` à cause du maximum brut
  `max_local` sur `rock` (`tau_loc = 8,39` face au `max = 7,23` de `s01`), `s04` garde `1` à `2` micro-fragments
  d'arête (`11` à `20 px`, `mIoU = 0,999`), et les micro-pentes F1-4 (`d4`, `sneakers`/`s09`) attendent Vulcan
  (`cluster/e080_vulcan.sbatch`).

## État au 2026-12-20

[E083, signatures angulaires denses par petites régions](e083-signatures-denses.md), test falsifiable #1 S30
(2026-12-20, commit `a40d40d`, `7 min 54 s` CPU, verdict **`PIVOT`**). Sur 6 scènes d8 (pose 0, `V = 1` et `V = 8`,
calibré uniquement sur `rock` sans ouvrir `verite/`), le découpage compact à 2 mm conserve presque parfaitement les
petites pièces (`IoU*_bande = 0,786` sur `s02c` et `0,900` à 1 mm, **`IoU*_laiton = 0,986`** sur `moka_pot`) et monte
la couverture `< 7°` de `55,7 %` à `88,9 %` sur `moka_pot`. À `V = 8`, `regional_2mm` atteint `ARI = 0,312` sur `s01`
(`F1_b1 = 0,213`, double du point seul), `0,495` sur `s03` (`F1_b1 = 0,496` contre `0,273` au point seul) et `K = 1`
sur `s06b`, mais le k-means global efface `s02c` (`K = 1`), l'excès non normalisé en bruit coupe `s04_facettes`
(`K = 3`), et `moka_pot` réel échoue (`ARI = -0,015`, gains LED non calibrés et pics métalliques saturés). Suite :
garder ce découpage dense 2 mm dans E080 avec fusion locale RAG, calibration des gains et normalisation du bruit.

## État au 2026-12-15

[E079, borne de la fusion parfaite](fusion-ideale-e079.md), simulation à une vue (2026-12-15). Après un
découpage en régions de 1 à 8 mm, une fusion idéale garde au moins 95,8 % de l'aire. Les pertes portent sur les
limites décalées par la peinture et sur les pièces de moins de 1 %. E080 à E082 sont préparés (fiches écrites
avant calcul), aucun n'est lancé.

[E077a, impression contre relief](impression-et-relief-e077a.md), exploratoire. En simulation, la variation de la
réponse d'une LED à l'autre sépare une impression d'un relief de même période, pas l'énergie seule. Les
frontières débordent de 1 à 3 mm et le témoin d'E074b reste meilleur. Aucune mesure fréquentielle n'entre dans la
chaîne. Plan et lot réservé : [plan S30](plan-s30-idees-mathis.md) et [lot réservé](lot-reserve-s30.md).

[S29, contrôles E068 à E075b](controles-s29.md). Sur la cafetière à trois matières, E066 dépasse E037 à 6 000
points (ARI moyen de 0,873 contre 0,624) et passe derrière à 20 000 (0,768 contre 0,805). Le choix de branche
d'E066 explique l'échec dense (E068b). Les divisions ne se déclenchent pas sur les surfaces courbes simulées
(E069). Une inclusion de 90 points est retrouvée, pas celle de 30 (E073). Un retrait affine de la pente lente
sépare une trame d'un relief lent en simulation, mais la frontière reste mal placée à phase nulle (E074b, E074c).
La chaussure sert de diagnostic de stabilité. `plate` et `straw_hat` sont réservés à une validation après
relecture indépendante. E016 reste la chaîne par défaut.

[Revue après E067 et plan MARTINE](revue-e067-martine.md). Sur les trois lots après gel,
E066 atteint 0,617 de mIoU sur la cafetière à trois matières, sans isoler le laiton.
La chaussure reste un diagnostic difficile. Les 16 classes annotées ne sont pas validées
indépendamment. Les propositions de la revue restent à discuter.

Bilan du 2026-12-13 sur E007 à E035, leçons et perspectives : [etat-et-perspectives.md](etat-et-perspectives.md).
Il ne couvre pas E036 à E079.

[S28, expériences E063 à E067](stabilite-entre-vues.md). Les signatures et les pics
se complètent sur la cafetière. E066 garde aussi les témoins uniformes et améliore la
chaussure, mais la segmentation de ses seize matières reste insuffisante. Résultats
de répétitions sur les mêmes photos. E016 reste la chaîne par défaut.

[S27 et expériences E060 à E062d](signatures-et-regroupement.md). La variante E061
progresse sur les six cas simulés à deux matières mais échoue au transfert sur les photos.
Sur la cafetière réelle, la similarité entre signatures contient une information que le
regroupement en un seul mode perd. Aucune modification de la chaîne par défaut.

E059 à E059c, [résultats de la segmentation ouverte](segmentation-ouverte.md#couverture-du-reflet-e059).
Le banc de douze scènes est complet pour le Transformer moyen. La couverture change la
signature du vernis et le choix des centres. Aucun filtre testé ne tient tous les contrôles.

- Chaîne par défaut : `chaine.segmenter_revisee` (E016), choisie le 2026-12-12 sans être validée. `chaine.segmenter`
  (E011 à E014) sert à rejouer les anciennes fiches.
- Ce qui marche, en simulation seulement : des régions étendues de même couleur sont séparées par leur reflet,
  métaux colorés compris. ARI de 0,93 à 1,00 sur les 18 scènes à plusieurs matériaux qui n'ont ni matériau
  minoritaire ni lobe hors modèle (E016).
- Ce qui échoue en simulation avec E016 :
  - le nombre de matériaux quand le reflet sort du modèle ajusté : un matériau en trop, ARI de 0,76 et 0,86 (S20)
  - un matériau qui couvre 3 % de la surface : rejeté (S19)
  - le contrôle hors famille : ARI moyen de 0,56, bon nombre de matériaux sur 4 scènes sur 9 (E016)
- Sur le réel, rien n'est acquis :
  - `rock` sort en 1 matériau, ce qui seul ne prouve rien (E015)
  - les deux sphères de calibration sortent en 1 matériau au lieu de 2 (E013, E016)
  - `moka_pot` n'est pas séparé entre métal et plastique : ARI de 0,08 contre une annotation approximative (E016)
- Essai hors chaîne, non validé (E018, 2026-12-13) : un taux de pics de reflet par morceau de surface donne 2
  matériaux sur les deux sphères, 1 sur chaque sphère seule et 1 sur `rock`. Critères figés tenus, sur trois objets
  seulement. À relire avant toute intégration.
- Limite mesurée le même jour (E019) : sur une sphère chimère, faite des deux sphères réelles réunies avec une
  frontière sans arête, ce regroupement par morceaux se trompe de nombre de groupes. La descente au point par
  coupe de graphe lisse tout. Une fenêtre glissante place la frontière si les taux des groupes sont connus.
- Suite du même jour (E020) : estimer les groupes sans morceaux fixes donne le bon nombre de matériaux sur 11
  à 12 des 14 chimères nouvelles, et tient une grande frontière dans 7 scènes sur 10. Critères figés
  non tenus : les petites zones et les bandes étroites échappent. Rien n'entre dans la chaîne.
- Relecture indépendante d'E018 à E020 puis contrôle sur `lego` (E021), le même jour : la preuve par pics voit
  le plastique de `lego` comme brillant et ne le coupe pas par couleur, mais son taux dépend de la géométrie.
  Un flanc presque sans mesure proche du reflet est pris pour une autre matière avec le découpage figé.
- La soupape de `moka_pot` est une troisième matière dans `labels_3`. Elle reste « sans avis »
  pour le contrôle binaire `labels_2`.
- Rugosité variable : `s06b` rendue dès E026, reprise en E059. Relief fin (S14), étudié en simulation seulement sur
  plaque lambertienne (E074 à E074c, E077a, E079), jamais sur un tissu réel, et BRDF mesurées MERL (S15)
  restent à étudier.
  Première sonde supervisée à une vue (E049 et E050), hors chaîne. [Diagnostic](diagnostic-entrainement.md).
  [Encodeur spatial](encodeur-spatial.md) E051 et E052. Critère du pilote tenu après correction des LED.
  Les petits îlots et les gris extrêmes restent fragiles. E053 préparé, sans soumission.
  [E054 à E056](segmentation-ouverte.md), première partition 3D par signatures de 128 valeurs,
  sans nombre fourni. Essai sur dix scènes locales et sur un nouvel ellipsoïde peint.
  La séparation des photos de la cafetière en E056 provient de E037. Le modèle moyen E055
  a ensuite été entraîné sur Vulcan et évalué en E056e.
- Calcul : les parties lourdes tournent avec le même code sur processeur et sur GPU (E017).
- Rendus Blender : la variante E024 localise les deux finitions sur la sphère et la tache de 3 % sans
  connaître K. Elle recule face à E016 sur le croisement de trois matériaux. Voir E023 à E025.
- Banc rendu au cluster, toutes méthodes sur les mêmes mesures (E026) : aucune ne gagne partout. E024 est la
  meilleure existante (mIoU moyenne de 0,764). E027, réglée sur ce banc, atteint 0,849 et trouve la bande, le bol et
  les cinq reflets, mais échoue sur deux sphères isolées que les taux de pics (E018, E020) tiennent.
- E027 figée, données non vues (E028) : la meilleure mIoU sous géométrie dégradée (0,668 contre 0,520 au mieux),
  mais la plus grande perte par rapport au maillage exact (0,19, corrigé par E029),
  mais elle sur-segmente le réel (sphère brillante en 3, `moka_pot` en 5, `lego` en 3). Ses mesures par point se
  transposent, sa décision du nombre de matériaux non.
- Toutes les méthodes sur le réel (E029) : E020 F est la meilleure (deux sphères séparées, `moka_pot` à 0,78 de mIoU,
  `lego` d'une pièce). Notes par capacité et par jeu dans le [tableau de bord](tableau-de-bord.md), chaque méthode
  décrite dans le [catalogue](catalogue-des-methodes.md).
- Décision du nombre de matériaux contre l'objet lui-même (E030, E031, 2026-12-13) : un test sur poses réservées
  contre des coupes placebo de l'objet règle la sur-segmentation d'E027 sur les surfaces brillantes réelles, et E031
  (fusion de petites régions) sépare les deux sphères (mIoU 0,98) et `moka_pot` (0,64). Mais E031 coupe `lego` par
  la couleur (fuite d'albédo par les lobes larges colorés) et perd des cas fins du banc. Non validées.
- Contrôle par changement de couleur (E032, 2026-12-13) : seule E018 le tient sur les deux géométries. E020 F et
  P coupent un plastique coloré. E023 et E024 le tiennent sans séparer deux plastiques. Les méthodes à lobe ne le
  tiennent pas. La couleur ne dirige pas
  leurs séparations, mais elle change le bruit, et ces méthodes, qui coupent déjà une matière par la géométrie,
  basculent. La fuite par la forme du diffus est fermée par construction (E034).
- E036 à E039. En simulation sur deux autres formes, le contrôle d'E032 peut être tenu en gardant un
  seul groupe ou grâce à la position seule. E037 retrouve le nombre mais manque de précision. La propagation
  d'E016 aux points invisibles amplifie parfois un petit changement sur les points vus. Aucun changement de chaîne.
  Dans les huit essais à une matière, retirer le seuil relatif au diffus suffit à éviter les fausses séparations.
- E040 sur trois objets réels. E037 atteint 0,839 de mIoU sur la cafetière à 20 000 points mais recule
  face à E020 F à 6 000. E041 sur les géométries réelles avec intensités simulées reproduit le biais
  d'E018. Les frontières d'E037 peuvent rester stables tout en étant fausses.
- E042 et E043. Les pics gardent le nombre. Une descente par propagation et séparation place mieux la frontière :
  11 cas réussis sur 16 au contrôle étendu contre 4, mIoU de 0,733 contre 0,706 sur le banc Blender, mais recul sur
  `moka_pot` à 20 000 points. Garder E016 aux seuls points exposés au reflet (E043) donne 15 cas réussis sur 16 et 0,781
  sur le banc, mais échoue sur `moka_pot`. Les points jamais exposés au reflet (jusqu'à 36 % de la surface) restent extrapolés. Aucun changement
  de chaîne.
- E044 et E045. Sur la cafetière, la coupe par arêtes revient à la base aux deux densités. Même une
  correction parfaite des points douteux plafonne à 0,6974 de mIoU à 20 000 points. Une partie du corps
  métallique est affectée au groupe de la poignée avec une grande marge. Voir la figure d'E045.
- E058. Contre les labels relus de la cafetière (aluminium, plastique noir, laiton), les prédictions et l'ordre
  des méthodes d'E029 ne changent pas, E020 F reste en tête. Aucune méthode ne sépare le laiton. Sur `sneakers`
  (16 classes annotées), les méthodes de cette comparaison donnent 1 à 3 groupes, mIoU de 0,049 au mieux.
- E046 et E047. Sur les mêmes points, les étiquettes changent avec la densité. Deux explications
  insuffisantes sur la cafetière, la limite du nombre de voisins et les taux cibles des groupes.
- E048, simulation seulement. Borne de séparabilité sous un dôme comme celui de MARTINE, couleur éliminée.
  L'erreur de normale limite plus que le bruit ou la forme du lobe. Sur des zones exposées de 20 points, un rapport
  de rugosité de 1,5 à α = 0,15 se sépare, presque rien au point seul. La moitié basse d'une sphère ne voit jamais
  le reflet. Hors chaîne.
- La suite est dans « Prochaines étapes », en fin de document.

## Glossaire

- ARI : indice de Rand ajusté. Accord entre deux partitions, insensible aux noms des étiquettes. Il vaut 1 si elles
  sont identiques et 0 si l'accord ne dépasse pas le hasard.
- α : rugosité du lobe GGX, au sens de la formule de la fiche E007. La rugosité de Blender vaut √α.
- F0 : part de la lumière réfléchie de face. Environ 0,04 pour un plastique, 0,5 à 1 par canal pour un métal.
- Lobe : forme du reflet autour de la direction miroir. Sa largeur dépend de α.
- Candidat : un matériau possible, c'est-à-dire une rugosité et une force de reflet, ou le mat, ou un métal à reflet
  coloré. L'ajustement choisit parmi eux le matériau de chaque groupe de points.
- Famille du modèle : simulation faite avec le modèle qu'on ajuste ensuite (reflet GGX, diffus de Lambert ou
  d'Oren-Nayar). Les chiffres y sont optimistes.
- Hors famille : simulation faite avec un autre modèle. En E010 et E011, un diffus de Burley. Depuis E015, le
  simulateur `matseg/hors_famille.py` (scènes `hf`), avec une variante sévère (scènes `hfs`).
- Lobe hors modèle, ou « queue » : 30 % du lobe remplacé par un lobe deux fois plus large (E012). Les clés de scène
  le notent `queue 0.3`.
- Chaîne d'origine : `chaine.segmenter` (E011 à E014). Chaîne révisée : `chaine.segmenter_revisee` (E016), par
  défaut depuis le 2026-12-12.
- Règle A : un matériau est retiré si son retrait coûte moins de 0,047 en énergie, moyenne prise sur tous les
  points. Règle B : même retrait, coût rapporté aux seuls points du matériau, seuil 0,376 (E016).
- `lam` : coût d'une arête du graphe entre deux points de matériaux différents, en nats (unité du logarithme
  népérien d'une vraisemblance). Valeur retenue : 3.
- Élagage : retrait, après la coupe de graphe, des matériaux de moins de 1 % des points (chaîne d'origine). Chemin
  d'élagage : suite des étiquetages obtenus en retirant les matériaux un à un (chaîne révisée).
- Plancher : selon le passage, le résidu sous lequel un modèle ne descend pas (E008, E010), ou la constante 0,02
  ajoutée à la mesure dans le poids de l'erreur relative (`plancher=0.02`).
- Points identifiables : points qui ont assez de mesures près du reflet pour être décidés seuls. Voir Q18.
- d8, d4 : images de MARTINE réduites d'un facteur 8 ou 4.
- Étapes A à H : celles du plan d'expériences de `proposition-methode.md`.

## Questions ouvertes

- [x] E086. Stabiliser les bords des régions suffit-il à stabiliser les matériaux après permutation ?
  Non sur `s03` à huit vues sous calibration `rock` seule. Voir la contre-épreuve à régions fixes.
- [ ] E086. À découpage fixé, quelle part du changement vient de la photométrie réestimée,
  de la fusion locale, du regroupement global et de l'affinage des bords ?

### Validation de la méthode et points du socle

Les choix P1 à P8 et les questions Q2 à Q17 appartiennent au socle. Ils sont dans `PROJET.md`, sections « Choix qui
délimitent le problème », « Points du socle encore ouverts » et « Questions closes ». Ce tracker y renvoie par leur
identifiant. Jusqu'au 2026-12-12, ils étaient suivis ici : le journal en garde la trace.

- [ ] P6. Validation de cette méthode. Proposition en version 2 (`proposition-methode.md`) : ajustement physique par
  objet comme méthode principale, encodeur appris par point en complément, sans gros modèle d'image au cœur. Elle
  s'appuie sur l'analyse de l'état de l'art du 2026-12-11 (`choix-de-la-methode.md`). L'orientation hybride de la
  version 1 (signature apprise sur synthétique, puis regroupement par objet) est abandonnée.
  Réponse des encadrants du 2026-12-12 : la méthode reste une piste sur cette branche, `main` ne la valide pas pour
  l'instant (décision du 2026-12-12 ci-dessous).

Ce que cette méthode apporte aux points ouverts du socle :

- Q10 (modèle 3D). Cette méthode se sert du maillage pour la visibilité, les ombres portées, les distances aux LED
  et une première normale, qu'elle affine ensuite par point à partir des images (E008).
- Q13 (segmenteur d'images pré-entraîné). Dans la version 2 de la proposition, il ne reste que SAM 2, pour proposer
  des régions au palier à une vue. Il ne produit que des contours, aucune carte de réflectance. Question reformulée
  dans le socle le 2026-12-12, les encadrants n'avaient pas compris la première version. En attendant leur réponse,
  le palier à une vue doit marcher aussi avec de simples superpixels.
- Q14 (métaux colorés, tranché le 2026-12-12 : deux matériaux). Jusqu'à E012, la force du reflet était la
  même sur les trois canaux : tout reflet ajusté était gris, et un or et un acier de même rugosité tombaient sur le
  même candidat. Depuis E012, des candidats métal ont un reflet coloré par canal (décision du 2026-12-12). Voir S16.
- Q15 (écart minimal entre deux matériaux, à mesurer selon les encadrants). La version 2 de la proposition en fait un
  réglage explicite. Ordre de grandeur de l'écart séparable, en simulation (E010) : un rapport de rugosité de 1,5 à
  partir de α = 0,2, de 2 à 3 pour α = 0,1. Dans la chaîne d'origine, le nombre de matériaux se règle par un gain
  minimal de résidu, bon entre 0,05 et 0,1 sur les scènes d'E010. La chaîne par défaut le décide par l'énergie de
  l'étiquetage (règle A, seuil 0,047, E016). Le bois, dont la rugosité varie, doit rester un seul matériau, alors que
  l'ajustement donne un seul lobe de reflet par matériau. Voir S17.
- Q16 (zones incertaines, tranché le 2026-12-12 : refusées). Tout point doit recevoir un matériau. La sortie
  « incertain » prévue par la proposition est abandonnée. Les points non identifiables (Q18) doivent être étiquetés
  quand même, par leurs voisins sur le maillage (coupe de graphe ou propagation). Le chiffre qui compte devient l'ARI
  sur tous les points, 0,835 dans E010, et plus seulement celui des points identifiables. Fait par E011 : coupe de
  graphe sur tous les points, ARI de tous les points de 0,92 à 0,99 en simulation, sauf un matériau de 3 %.
- Q17 (calcul, pas de quota fixe d'après `docs/cluster.md`). La version 2 de la proposition demande environ 5
  jours-GPU, rendu compris. Une ou deux cartes suffisent. Élément du 2026-12-12 (E017) : à un point par pixel
  (300 000 points), la préparation de `rock` prendrait, par extrapolation, 49 minutes avec le code d'origine sur
  processeur, 7 minutes avec le code porté sur PyTorch et 30 s sur une L40S. Un GPU n'est donc pas indispensable.
  Il a servi pour le banc d'E016.

### Propres à la méthode

- [ ] Q18. Définition des points « identifiables », proposée par E007. À figer en groupe.
  - Toutes vues : au moins 2 mesures valides à moins de 10° du reflet et au moins 30 à plus de 20° (71 % de la
    surface de `lego`). Une vue : au moins 1 mesure valide à moins de 10° (7 % des points d'une vue en moyenne).
  - Question restante : le seuil de 10° convient-il, ou faut-il le lier à la rugosité visée ?
  - Éléments d'E009 : la part identifiable vaut 82 % sur `rock` et 68 % sur `sneakers`. Sur `lego`, 10 % des points
    changent de réponse entre d8 et d4, surtout parce que le lissage des normales change. La définition doit donc
    fixer aussi ce lissage, ou être donnée avec une marge.
  - Élément d'E010 : en simulation, elle prédit bien les erreurs. 94 % des points mal classés sont des points non
    identifiables.
  - Depuis E011, tout point reçoit un matériau par la coupe de graphe. La définition ne sert plus qu'à rapporter les
    chiffres par sous-ensemble.
  - Proposition, à valider en groupe : la figer telle qu'E007 la donne, avec le lissage des normales à l'empreinte
    d'un pixel.
- [x] Q19. Quelle vérité de la cafetière pour les scripts qui la notent encore avec `etape_c.annoter_moka` (`bilan`,
  `descente`, `etape_c`, `lobes`, `pics`) ? Proposée le 2026-12-14 après E058. Tranchée le 2026-12-15 par xelema
  pour `labels_2`, comme proposé ci-dessous, puis **pour `labels_3` le même jour** : les trois matières relues, la
  vérité la plus précise, et celle que demande Q14 (deux métaux de couleurs différentes font deux matériaux).
  Décisions et journal du 2026-12-15. La proposition ci-dessous reste pour l'historique.
  - Constat : `transfert_pics.reference` passe par `reel.verite`. Depuis `715232e`, elle rend donc déjà les labels
    relus en 3 matières. Les scripts d'E040 et d'E044 à E047 qui passent par elle (`bilan_contours`,
    `plafond_contours`, `densite_contours`) ne noteraient plus contre l'annotation géométrique s'ils étaient
    relancés, et `plafond_contours` s'arrête dès qu'il y a 3 matières. Les cartes déjà écrites ne changent pas.
  - Proposition : une seule fonction `etape_c.verite_moka(points, reference)`, avec trois références.
    `geometrique` est `annoter_moka`, gardée sans changement pour rejouer les fiches E015 à E047. `labels_2` prend
    les labels relus avec le laiton sans avis, comme la soupape dans l'annotation géométrique depuis le
    2026-12-13 (0 métal, 1 plastique). `labels_3` prend les trois matières.
  - Les cinq scripts et `transfert_pics.reference` prendraient `labels_2` par défaut, avec une option
    `--verite geometrique` pour rejouer. `reel` garde `labels_3` comme score principal et ajoute `labels_2`.
  - Raisons, mesurées dans E058 : `labels_2` garde la convention binaire dont dépendent `par_annotation`,
    `zones_moka` et le plafond binaire d'E045. Elle s'accorde avec l'annotation géométrique sur 97,8 % des points
    communs. Elle déplace la mIoU d'au plus 0,034 et ne change pas l'ordre des six premières méthodes.
    `labels_3` est la vraie référence, mais aucune méthode n'isole le laiton (IoU de 0,027 au mieux, 17 points sur
    6 000). Elle plafonne toute méthode à 2 groupes à 2/3 de mIoU et tasse les écarts entre méthodes.
  - Comparaisons d'E042 à E047 : leurs chiffres restent valables tels qu'écrits, « contre l'annotation
    géométrique ». Une fiche nouvelle note contre `labels_2` et rappelle le chiffre géométrique pour la continuité.

### Scientifiques, à trancher par l'expérience

- [ ] S1. Descripteur par pixel : le vecteur des intensités sous les LED (« lumitexel »), brut, normalisé par sa norme,
  en logarithme, en rapports entre LED ? Comment garder une segmentation robuste à un changement de couleur seul
  (contrôle par recoloration, l'albédo restant utilisable à toute étape, P1, rectification du 2026-12-15) tout en
  gardant la spécularité, la rugosité et le caractère métallique ?
  Éléments : cette méthode n'a pas de descripteur par pixel. Elle rassemble les mesures de chaque point de surface
  et élimine sa couleur diffuse par moindres carrés (E010). L'écart entre l'ARI des étiquettes contre la couleur et
  celui de la vérité contre la couleur est d'au plus 0,013 dans la famille du modèle (E016).
- [ ] S2. Séparer le matériau de la géométrie : invariants photométriques, normales estimées par stéréophotométrie puis
  résidu non lambertien, ou modèle de BRDF ajusté par pixel ?
  Éléments : choix fait, un modèle de BRDF ajusté par point, avec une normale affinée par stéréophotométrie (E008,
  E010), puis par matériau (E016).
- [ ] S3. Regroupement et nombre de matériaux : k-means, mélange de gaussiennes, regroupement spectral (règle de
  l'eigengap), HDBSCAN, processus de Dirichlet, critère BIC.
  Éléments : regroupement glouton avec alternance sur les coûts des candidats (E010). Le nombre de matériaux reste
  le point dur : gain minimal (E014), puis énergie de l'étiquetage (E016). Voir S19 et S20.
- [ ] S5. Passage en 3D : segmenter chaque vue puis fusionner sur le maillage, ou regrouper directement les observations
  de chaque point de surface sur toutes les vues et toutes les LED ? Comment étiqueter les zones jamais vues
  (propagation sur le maillage ou en UV) ?
  Éléments : choix fait, les observations de chaque point de surface sont regroupées sur toutes les vues et toutes
  les LED (table des mesures, E007). Les points jamais vus reçoivent leur matériau par la coupe de graphe (E011).
- [ ] S6. Apport du multi-vues par rapport à une seule vue : chaque point est vu sous plus d'angles, sa réflectance est
  donc mieux échantillonnée.
  Éléments (E010, simulation) : avec 1, 4, 16 et 84 vues, l'ARI sur tous les points vaut 0,02, 0,24, 0,61 et 0,84.
- [ ] S8. Que garder de SAMa et des méthodes de sélection de matériaux apprises, sachant qu'elles utilisent la couleur
  et une seule lumière par vue ?
  Pistes et limites dans le [diagnostic](diagnostic-entrainement.md). Reste à comparer sur le banc.
- [ ] Le réseau métrique sépare-t-il un nouvel objet réel au-delà du contrôle E037 ?
  Échec sur moka_pot (E056). Réserver une seconde annotation avant de modifier la règle.
- [ ] Une représentation locale à une vue peut-elle gagner hors du cône sans augmenter la sensibilité à
  l'albédo ? E050 ne le permet pas au point isolé.
  E052 le permet contre la référence initiale sur deux plastiques simulés. Reste à tester la
  généralisation aux peintures extrêmes et aux photos, face au témoin à projection identique.
- [ ] S9. La forme des objets du jeu de synthèse importe-t-elle ? Si oui, passer à des objets réalistes (Objaverse).
  Premier élément (E009) : elle pèse sur la couverture du reflet. Un objet à faces planes comme `lego` a une
  couverture en marches, très inégale d'une vue à l'autre. Les objets courbes `rock` et `sneakers` ont une
  couverture régulière.
- [ ] S10. Quelle part de la surface montre un reflet dans une vue, et dans N vues, avec le dôme de MARTINE ? Deux
  rugosités de même couleur sont-elles séparables selon le nombre de LED et de vues ? Aucune courbe publiée trouvée.
  Première moitié mesurée sur `lego` le 2026-12-11 (E007) : une mesure à moins de 10° du reflet pour 7 % des points
  d'une vue en moyenne, et pour 86 % de la surface avec les 84 vues. Sur `rock` et `sneakers` (E009) : 17 % et 20 %
  des points d'une vue, 84 % et 73 % de la surface avec les 84 vues. Seconde moitié, en simulation sur `rock`
  (E010) : deux rugosités de même force de reflet se séparent sur les points identifiables si leur rapport est
  d'au moins 1,5 à partir de α = 0,2, et de 2 à 3 pour α = 0,1. Avec 1, 4, 16 et 84 vues, l'ARI sur tous les
  points vaut 0,02, 0,24, 0,61 et 0,84. À confirmer sur le réel (étape C).
- [ ] S11. L'apprentissage apporte-t-il quelque chose de plus qu'un ajustement physique ? Comparer l'encodeur appris
  par point et l'ajustement physique par objet, sur une vue, sur toutes les vues, et sur des familles de BRDF que
  l'encodeur n'a jamais vues. Remplace la comparaison avec un tronc DINOv3 gelé, abandonnée avec la version 1.
- [ ] S12. Les matériaux réels suivent-ils le modèle de l'ajustement (reflet GGX, diffus de Lambert à rugueux) ?
  Regarder le résidu sur les sphères de calibration de MARTINE, puis sur `lego`. Premières mesures (E015) : le
  diffus réel baisse aux angles rasants, ce que ni Lambert ni Oren-Nayar ne font. À n·l = 0,2, la boule vernie perd
  18 %, `lego` 17 %, `rock` 13 %, la sphère mate 2 %. Et 0,15 % (`rock`) à 1,8 % (`lego`) des mesures dites valides
  tombent sous 0,3 fois la prédiction mate : des ombres manquées. Ces deux écarts suffisaient à ramener la chaîne
  d'origine à 1 matériau. Avec la chaîne révisée, 1 % d'ombres manquées ne coûte plus rien (3 matériaux, ARI de 0,97)
  et le diffus calé sur la boule laisse 0,94 (E016). Chiffres par objet : `runs/E015_revue/revue.json`, clé `ecarts`.
- [ ] S14. Le relief fin sépare-t-il les matières mates ? Sur `sneakers`, le tissu et le caoutchouc ont-ils des
  reliefs distincts à l'échelle d'un pixel en d4 ? Le maillage scanné contient-il déjà ce relief ? Étape A bis de
  la proposition. Éléments, en simulation sur une plaque lambertienne (pas de tissu réel) : le retrait affine de la
  pente lente sépare une trame de 1,6 à 2,4 mm d'un relief lent (E074b, 90/96 cas mixtes sur la réserve). Mais la
  frontière est mal placée à phase nulle (E074c, 0/24 à 7° et 0,50 mm). La variation de la réponse selon la LED
  sépare une impression d'un relief, pas l'énergie seule, et les frontières débordent de 1 à 3 mm (E077a). Sur
  `sneakers`, rien n'est mesuré.
- [ ] S15. Deux vraies matières lisses et mates, par exemple un plastique et un caoutchouc, donnent-elles des
  mesures distinctes sous ce dôme, une fois la couleur éliminée ? À tester sur les BRDF mesurées de MERL avant
  d'entraîner quoi que ce soit (étape C bis de la proposition). Un réseau ne peut pas séparer ce que les mesures
  confondent.
- [ ] S16. Comment séparer deux métaux de couleurs différentes (Q14) sans laisser la couleur diffuse peser ?
  - Réponse en simulation (E012) : force de reflet par canal et par matériau, sans diffus pour un métal, normales
    par le centre du reflet. Or contre acier et la scène à 4 matériaux marchent, la scène piège ne bouge pas.
  - Échecs d'E012 : cuivre contre or, et un objet tout en aluminium, découpé en 3.
  - Avec la normale affinée par matériau (E016) : cuivre contre or passe de 0,02 à 1,00 d'ARI, or contre acier de
    0,84 à 1,00, l'aluminium seul revient à 1 matériau.
  - Restent faux : les métaux dont le lobe sort du modèle (un matériau en trop), les métaux du contrôle hors
    famille (ARI de 0,32 à 0,54), et le métal poli de `moka_pot` sur le réel, non reconnu (E013, E016).
- [ ] S17. Comment garder un seul matériau quand la rugosité varie dans l'espace, comme les veines du bois (Q15) ?
  Avec un seul lobe par matériau, l'ajustement découpera le bois en plusieurs groupes. Pistes : un matériau décrit par
  une plage de rugosités plutôt qu'une valeur, ou une fusion des groupes voisins dont les rugosités se suivent sans
  frontière nette. À tester sur une scène simulée à rugosité qui varie doucement. Premiers éléments : la scène
  `s06b` du banc est coupée en deux par plusieurs méthodes (E026), et le Transformer moyen la garde en un groupe
  (E059). Aucune méthode dédiée à ce cas n'est faite.
- [ ] S18. Comment mesurer un reflet net (vernis, céramique émaillée, métal poli) ?
  - Constat (E013) : sur la boule de billard, le reflet fait 1 à 2° de large, moins que la précision des normales
    (1,4°). Il est plus petit qu'un pixel en d8 et saturé en pleine résolution. L'ajustement par point ne
    l'explique pas, et ni une grille de rugosité plus fine ni la normale au pic n'ont suffi.
  - Mesures (E015, `runs/E015_revue/revue.json`, clé `pics`) : avec les normales exactes, le reflet de la boule est
    net dans les mesures, 12,7 fois le diffus à moins de 0,5° et 3,5 fois entre 1 et 1,5°. Mais 93 % des mesures à
    moins de 0,5° étaient jetées comme saturées, et la normale estimée s'écarte de 2,8°.
  - Progrès (E016) : la saturation prise en borne basse et la normale au pic font voir le reflet sur 4 % des points
    de la boule, et sur aucun de la sphère mate. La preuve reste sous le seuil de décision : les deux sphères
    sortent encore en 1 matériau.
  - Essai (E018) : un pic est une mesure à moins de 10° du reflet, sur la normale du maillage, qui double la
    prédiction mate du point. Sur la boule, 3,4 % des mesures de cette bande sont des pics, à 1,3° du reflet en
    médiane. Aucun pic sur la sphère mate ni sur `rock`, sur 83 000 et 521 000 mesures. La statistique ne passe ni
    par le résidu ni par une normale estimée. Sur le métal de `moka_pot`, elle répond aussi (29 à 43 %), mais à un
    reflet large : elle mesure un reflet fort devant le diffus, pas seulement un reflet étroit. Non validé.
  - Pistes : une preuve qui ne soit pas relative au résidu total, par exemple le nombre de pics par région ou une
    statistique de pics par point qui ne dépend pas de la normale (essayé en E018). d4 ou d2 sur les zones brillantes. Saturation
    lue en pleine résolution. Un diffus qui modélise la rétrodiffusion (7 % d'écart à Lambert près du reflet sur la
    sphère mate).
- [ ] S19. Comment trouver un matériau qui couvre peu de surface (vis, étiquette) ? Échec sur une tache de 3 % en
  simulation (E011) : le gain minimal, relatif au résidu total, ne la voit pas. Aucun des critères essayés en E014
  ne règle ce cas sans ajouter de faux matériaux sur les métaux. E016 : la coupe de graphe délimite bien la tache
  (150 points sur 150, ARI de 0,97 à 0,99 avec 2 matériaux), c'est la décision du nombre qui la rejette. Une règle
  rapportée aux seuls points du matériau (règle B) la garde, mais perd le troisième matériau de `lego` et garde des
  matériaux en trop sur l'aluminium. Toujours ouvert.
  - Cas réel relevé le 2026-12-13 : la soupape dorée de `moka_pot`, quelques millimètres, un autre métal que le
    corps. La preuve par pics d'E018 ne regarde pas la couleur du reflet, elle ne peut pas la voir.
  - Élément d'E019 : une tache de boule de 3 % de la surface, sur la sphère chimère, est retrouvée avec un ARI
    de 0,47 par la fenêtre glissante (0,58 si les taux des groupes sont connus). La tache inverse est perdue dès
    le regroupement par morceaux.
  - Élément d'E020 : sur une tache de 3 % ailleurs sur la chimère, un mélange de binomiales sur les points
    retrouve la tache de boule (ARI de 0,73 et 0,67) mais pas la tache mate, et les modes des fenêtres font
    l'inverse à 20 000 points (ARI de 0,80). Un pic est une preuve forte, son absence une preuve faible.
- [ ] S20. Comment décider du nombre de matériaux quand le reflet réel sort du modèle ajusté ? Un lobe à queue plus
  large que GGX fait naître un matériau en trop que rien ne distingue d'un vrai matériau faiblement séparé, ni en
  coût moyen, ni en coût par point pris (E016). Pistes : deux lobes par matériau, ce qui rejoint S17, ou une
  validation sur des mesures mises de côté.
- [ ] S21. Comment régler un seuil de décision qui vaille sur le réel ? En simulation, deux matériaux changent le
  résidu d'un facteur 2. Sur les deux sphères réelles, de 4 à 10 % seulement, parce que l'erreur de modèle domine
  le résidu (E016). Un seuil calé en simulation ne s'y transpose pas.
  - Élément d'E018 : un seuil posé sur un taux de pics, et non sur le résidu, laisse une marge d'un facteur 9 sur
    les sphères, avec des constantes choisies par raisonnement avant le calcul. Mais ces constantes n'ont vu que
    trois objets, et le test des sphères n'était pas à l'aveugle. La question reste ouverte.
  - Élément d'E019 : le `lam` de la coupe de graphe ne se transpose pas non plus d'une preuve à l'autre. Avec la
    preuve par pics, il faudrait moins de 1,3 sur la boule et au moins 3 à 10 sur `moka_pot`.
- [ ] S22. Décider par région plutôt que par point aide-t-il quand la preuve est rare, comme un reflet net (S18) ?
  - Idée du 2026-12-13, venue de l'annotation de `moka_pot`, qui découpe l'objet par pièces.
  - Principe : découper la surface en régions par la géométrie seule (arêtes vives, courbure), sans couleur ni
    modèle appris. Mettre en commun les mesures des points d'une région, puis décider son matériau. Deux régions de
    même matière fusionnent.
  - Limite posée par xelema : ce ne peut être qu'un appui. Une frontière de matière sans arête (vernis partiel,
    étiquette collée) doit rester trouvable par les mesures seules. Une méthode qui reposerait entièrement sur les
    régions ne la trouverait pas.
  - Élément existant (E016) : 4 % des points de la boule ont un reflet net vu, aucun de la sphère mate. Une
    statistique par région les sépare peut-être là où le résidu moyen échoue. Rien n'est mesuré.
  - Premier test : les deux sphères, une région chacune. Remplacé en E018 par plusieurs morceaux par sphère : une
    région par sphère aurait donné la réponse d'avance.
  - Réponse partielle (E018) : oui sur les cas testés. Des morceaux découpés par la position seule (k-moyennes, un
    morceau pour 2 500 points) et un taux de pics par morceau donnent 2 matériaux sur les deux sphères, 1 sur
    chaque sphère seule et 1 sur `rock`. Sur `moka_pot`, 2 groupes (poignée contre le reste, ARI indicatif de
    0,64), mais 3 découpages sur 6 n'en donnent qu'un : le résultat tient à ce qu'un morceau isole la poignée.
  - Ce qu'E018 ne règle pas : la limite ci-dessus. Un morceau à cheval sur deux matières reçoit une seule
    étiquette, et aucune frontière sans arête n'a été testée. Le découpage par courbure ou par arêtes vives n'a
    pas été essayé.
  - Mesure de cette limite (E019) : sur la sphère chimère, les deux sphères réelles réunies avec une frontière
    sans arête, les morceaux à cheval donnent 3, 2 ou 1 groupes au lieu de 2, avec des taux dilués. Critères
    figés non tenus. Descendre au point par la coupe de graphe ne marche pas (1 matériau partout). Une fenêtre
    glissante de 2 000 mesures place la frontière à quelques millimètres près si les taux des groupes sont
    connus. Piste : estimer les groupes à partir des fenêtres plutôt que de morceaux fixes.
  - Essai de cette piste (E020) : deux estimateurs sans morceaux fixes, les modes de l'histogramme des taux de
    fenêtre et un mélange de binomiales sur les points. Sur 14 chimères nouvelles, le nombre de matériaux est
    juste 11 et 12 fois, et les grandes frontières sont tenues, à 90 % au moins de chaque côté, dans 7 scènes
    sur 10. Critères figés
    non tenus : une bande de 26 mm, une tache de 3 % et une minorité mate échappent, chacune à l'un des deux.
    Sur `moka_pot`, la descente par fenêtre reste en dessous de la coupe de graphe (0,69 contre 0,89).
  - Contrôle sur les rendus du banc (E022) : les pics sont présents aux positions miroir des sphères
    synthétiques, sans encore en déduire une partition.
  - Lien avec Q13 : une découpe par la géométrie ne demande pas de segmenteur d'images.
  - Complément proposé le 2026-12-13 dans [la revue du banc](revue-critique-banc.md). Comparer les pics par
    occasion de les voir, à plusieurs échelles. Les deux sphères seules ne testent pas la localisation d'une
    frontière. Contrôler aussi une surface lisse coupée en deux et un objet à facettes d'une seule matière.
- [ ] S24. Les contours (arêtes du maillage, puis couleur) peuvent-ils placer une frontière là où la lumière ne
  tranche pas, sans jamais couper un matériau par sa couleur ?
  - Ouverte le 2026-12-14 avec xelema, après E042 et E043 : les points jamais exposés au reflet portent l'essentiel
    des erreurs restantes. Principe : un contour ne compte qu'en proportion du doute de la lumière, le nombre de
    matériaux et les points sûrs restent ceux de la lumière.
  - Note : [piste-frontiere-par-contours.md](piste-frontiere-par-contours.md). Essai : E044. Touche la lecture de
    P1 dans le socle, à proposer par une branche `docs/...` selon les résultats.
  - E045 réfute l'espoir de rattraper E037 en gardant les points sûrs d'E042 sur la cafetière à
    20 000 points. La possibilité d'un gain ailleurs reste ouverte.
- [x] S26. La couverture angulaire suffit-elle à déplacer la signature d'une finition uniforme ?
  Oui sur la sphère brillante, intervention E059. Son rôle exact dans la partition reste ouvert.
- [x] S27. Sur les deux plastiques simulés sur `lego`, le changement de peinture déplace-t-il
  les centres ou modifie-t-il déjà l'attribution à centres fixés ? Les deux, avec un effet
  plus fort des observations à centres fixés (E060).
- [x] S28. Peut-on exploiter les relations entre signatures repérées en E062d pour
  distinguer plusieurs matières réelles sans couper les objets uniformes ? Vérifier la
  stabilité sur des vues distinctes et isoler la contribution du relief fin.
  Oui sur les essais E065 et E066 avec des pertes de stabilité. La dispersion relative
  d'E063 n'isole pas le relief fin. Son apport propre reste ouvert en S29.
- [ ] S29. Comment vérifier l'invariance à l'albédo quand les divisions d'E064 se
  déclenchent, et séparer le relief fin des variations de couverture, d'ombre et de bruit ?
  Les essais E071 et E075b isolent une partie des effets. Le contrôle mesure la robustesse.
  La rectification de Mathis en S30 autorise l'usage de l'albédo.
- [ ] S30. Quand l'albédo aide-t-il à découper, fusionner et estimer le nombre de matériaux ?
  Les fréquences locales sous plusieurs LED apportent-elles une information de relief
  complémentaire ? [Idées de Mathis et plan expérimental](plan-s30-idees-mathis.md).
  Éléments (simulation) : la fusion idéale après découpage garde au moins 95,8 % de l'aire, la couleur aide si
  elle suit la matière et déplace la limite si elle s'en écarte (E079). Pour les fréquences, seule la variation de
  la réponse selon la LED sépare une impression d'un relief, mais les frontières débordent de 1 à 3 mm (E077a,
  exploratoire). E080 à E082 ne sont pas lancés.
- [ ] À regroupement E056 identique, la prédiction de bandes angulaires masquées
  améliore-t-elle la segmentation et sa stabilité entre poses ? Voir la note JEPA du 2026-12-15.
- [ ] Quelles distinctions de la V4 de `sneakers` sont reproductibles entre deux personnes
  sans préannotation affichée ? [Protocole proposé](revue-e067-martine.md#la-chaussure-a-trois-limites-distinctes).
- [ ] S25. À quels pas de la descente les décisions divergent-elles sur les points communs des deux
  tirages de la cafetière ? Distinguer le profil angulaire propre au tirage, le voisinage géométrique
  et l'effet des poids de séparation (E046 et E047).
- [ ] Une vue et P8. Comment proposer des candidats quand aucune observation ne conserve 30 LED valides ?
  Distinguer une zone sans information d'une zone mate. Voir la revue du banc.
- [ ] Invariance à l'albédo. À géométrie et matériaux fixés, la partition tient-elle si on déplace uniquement les
  frontières de couleur diffuse ? Voir le contrôle du maillage de `s03` dans la revue du banc.
  E032 teste les couleurs. E036 ajoute un tirage du seul bruit de mesure et une autre frontière de matière.
- [ ] S23. Que doit fournir la segmentation à DyNSR pour l'améliorer, et comment mesurer le gain ?
  - Contexte : à terme, une segmentation des matériaux doit contraindre les sorties de DyNSR (`PROJET.md`). Il ne
    s'agit pas de refaire DyNSR. Notes du 2026-12-14, tirées d'une lecture du code et de l'article (hors dépôt),
    relues par un second agent. Rien n'est mesuré.
  - Ce que la segmentation apporte : partager les paramètres du reflet (rugosité, métallicité, F0) dans tout un
    matériau, l'albédo restant libre par point. C'est le modèle de cette méthode. Dans DyNSR, ces paramètres sont
    prédits par point et peuvent se concurrencer sur les reflets. Le commentaire du code le dit pour un F0 libre.
  - Forme proposée : un a priori hiérarchique, un jeu de paramètres par matériau et un écart par point pénalisé,
    avec des probabilités par matériau plutôt que des étiquettes dures. Les frontières et une segmentation en
    partie fausse ne bloquent alors pas les paramètres. La carte de confiance autorisée par le socle sert ici.
  - Attention : les configurations fournies avec le code utilisent un BRDF neuronal sans paramètres lisibles
    (`neural_brdf`). La variante à BRDF analytique (`disney_brdf`) doit être choisie explicitement, et seule
    elle a des paramètres à partager. Le code a aussi `learn_f0` vrai par défaut.
  - Support des étiquettes : la géométrie de DyNSR bouge pendant l'optimisation. Deux choix à comparer, des
    cartes d'étiquettes par vue échantillonnées par rayon (natives ici, P7) ou des étiquettes sur notre maillage
    reportées sur sa surface. Injecter la segmentation quand sa géométrie est figée, pour que l'erreur ne passe
    pas dans la forme.
  - Budget d'images, le point le plus important : DyNSR n'a qu'une image par vue, cette méthode en utilise 30.
    Deux cadres. Borne haute : DyNSR sur 1 LED par pose, avec la segmentation vraie (synthétique) ou calculée sur
    toutes les LED. Cadre réaliste : cette méthode sur le même sous-échantillon. Un point est vu dans 39 poses en
    médiane (E007), donc environ 39 mesures par point au lieu d'environ 1 200. À tester ici avant toute
    intégration.
  - Mesurer le gain : sur le synthétique, erreur sur la rugosité et la métallicité contre la vérité, avec la
    segmentation vraie, estimée, ou sans. Sur MARTINE, rééclairage sous des LED tenues à l'écart et Chamfer. Le
    code fourni n'a pas de chargeur pour MARTINE, il est à écrire.
  - Hors de portée : le modèle de DyNSR est opaque, à un rebond. Transparents et inter-réflexions n'y gagneront
    rien.
  - Supposition à tester : un reflet partagé par matériau pourrait aider à fixer le gain de chaque source, que
    DyNSR estime sans calibration. Cela contraindrait le gain d'une vue, pas la distance de la source seule.
  - Écartés après relecture : la perte L1 relative de DyNSR (elle réduit le poids des pixels brillants, donc des
    reflets, qui portent ici le matériau), et un latent séparé couleur et matériau dans DyNSR (c'est une
    modification de DyNSR, pas l'encodeur de l'étape D, qui part des mesures par point).

`choix-de-la-methode.md` et `proposition-methode.md` donnent une réponse provisoire à S1 et S8. Les fiches E007 à
E016 répondent en partie à S2, S3, S5 et S6 (voir chaque question).

### Questions tranchées

- [x] Avec l'annotation d'E040, les corrections des seuls points douteux d'E042 peuvent-elles atteindre
  E037 à 20 000 points sur `moka_pot` ? Non, même en leur donnant la vérité (E045).
- [x] Une borne de voisinage proportionnelle à la densité suffit-elle à rattraper la perte d'E042 sur
  `moka_pot` ? Non aux deux fractions testées (E046).
- [x] Le changement des taux cibles explique-t-il seul cette perte ? Non (E047).
- [x] S4. Régularisation spatiale : coupe de graphe sur les pixels ou sur le maillage, superpixels. Une frontière de
  matériau suit souvent une arête ou un changement de normale. Tranché le 2026-12-12 (décision
  du jour, E011) : coupe de graphe par α-expansion sur les 10 plus proches voisins de chaque point de surface.
  Reste à juger : le graphe sans arêtes entre faces opposées (E016, « Prochaines étapes »). E038 montre
  qu'à étiquettes observées identiques, changer la propagation modifie fortement le résultat sur `s04`.
- [x] S7. LED proches : atténuation en 1/d², anisotropie d'émission, direction qui varie sur l'objet. Faut-il compenser
  avec la calibration avant tout regroupement ? Oui : chaque mesure est divisée par
  l'éclairement calculé avec la calibration des LED (position, intensité, anisotropie), dès la table des mesures
  (E007). Contrôle sur la sphère mate : gain mesure sur prédiction de chaque LED de 1,00 ± 0,01, sauf la LED 24 à
  0,96 (E013).
- [x] S13. L'exposition est-elle la même à toutes les poses et pour toutes les LED d'un objet de MARTINE ? Oui pour
  `lego` et `sneakers`, vérifié le 2026-12-11 : ouverture, sensibilité (100 ISO) et temps de pose identiques sur
  les 2 520 images de chacun, et entre les deux objets (lu dans `sfm.json`). Les intensités des LED sont relatives,
  à une échelle commune près.

## Décisions

Les décisions du socle sont dans `PROJET.md`, section « Décisions actées du socle ». Ce tableau ne garde que celles
qui sont propres à cette méthode.

| Date | Décision | Raison |
|---|---|---|
| 2026-12-11 | Méthode (P6) : orientation hybride à confirmer après l'analyse de l'état de l'art. SAMa peut inspirer la méthode et sert de référence à battre. Le réseau peut être gros, entraîné sur le cluster. Remplacée le même jour par la décision du socle sur le calcul sobre (`PROJET.md`) et par la décision suivante | Choix du groupe. Remplace la décision « petit réseau » prise plus tôt le même jour |
| 2026-12-11 | Proposition de méthode réécrite (version 2) : ajustement physique par objet comme méthode principale, encodeur appris par point comme part apprise, sans gros modèle d'image au cœur. La version 1 (tronc DINOv3 gelé, attention sur l'axe lumière) est abandonnée. La version 2 reste à valider par le groupe et les encadrants, P6 n'est pas tranché | Relecture critique : sous un dôme fixé à la caméra, le signal est dans les mesures d'un point sur toutes ses vues, pas dans les images. Chances de bons résultats jugées meilleures, pour moins de calcul. Remplace la décision précédente sur l'orientation hybride |
| 2026-12-12 | Cette méthode a sa branche, `methode/ajustement-physique`, et son dossier, `methode-ajustement-physique/`, avec ce tracker. Les questions et les décisions communes passent dans le socle (`PROJET.md`). Les branches `docs/etat-de-l-art-methode`, `feat/mesures-par-point` et `exp/E010-etape-b` y sont reprises | Demande d'un membre du groupe : séparer le socle, qui change rarement, des méthodes, qui peuvent être plusieurs |
| 2026-12-12 | La méthode reste une piste sur sa branche, non validée sur `main` (P6). Plus de sortie « incertain » : tout point reçoit un matériau (Q16). Le métal coloré (S16) et la rugosité variable (S17) entrent dans le plan | Réponses des encadrants du 2026-12-12, reportées dans le socle (`PROJET.md`) |
| 2026-12-12 | Tout point reçoit son matériau par une coupe de graphe (α-expansion, modèle de Potts sur les 10 plus proches voisins, `lam` = 3 nats), suivie du retrait des matériaux de moins de 1 % des points. Le champ moyen est écarté. Depuis la décision du 2026-12-12 sur la chaîne par défaut, ce retrait ne vaut plus que pour la chaîne d'origine | E011 : ARI de tous les points de 0,92 à 0,99, contre 0,85 avec le champ moyen sur la scène de réglage |
| 2026-12-12 | Candidats métal (aucun diffus, reflet coloré par canal, F0 de 0,25 à 1,25) à côté des diélectriques (reflet gris, F0 d'au plus 0,25, diffus libre). Les mesures sont mises en réflectance absolue | E012. La séparation métal et diélectrique demande une échelle absolue, qu'une précision de 50 % suffit à fixer |
| 2026-12-12 | Normale par le centre du reflet pour les points que le diffus n'explique pas. La normale par le pic le plus fort est écartée. La chaîne révisée la réessaie pour les seuls lobes de rugosité inférieure à 0,06 (E016) | E012 et E014 : 14° d'erreur sur les métaux sans cela, 0,2° avec. Le pic dégradait les plastiques noirs |
| 2026-12-12 | Échelle absolue par l'albédo supposé de la sphère mate (0,75 sur le rouge), canaux égalisés par la couleur des LED mesurée sur la boule. L'énergie du reflet de la boule est écartée. Dans `etape_c`, seule la chaîne révisée égalise les canaux (constat d'E015) | E013 : ses reflets saturent en pleine résolution |
| 2026-12-12 | Nombre de matériaux : on garde le gain brut d'E010 (0,05). Le coût en log par point et le support sont écartés. Ne vaut plus que pour la chaîne d'origine depuis la décision du 2026-12-12 sur la règle A | E014 : aucun ne fait mieux, le log fait pire sur les métaux |
| 2026-12-12 | Grille de rugosité étendue à 0,01 à 0,8 en 19 valeurs | Couvrir les reflets nets d'un vernis, et mettre les rugosités simulées hors de la grille (relecture critique). E015 corrige : 0,3 et 0,6 restent à 0,7 % et 4 % d'une valeur de la grille |
| 2026-12-12 | Tout résultat de simulation se rapporte aussi sur le contrôle hors famille (`matseg/hors_famille.py`, scènes `hf` du banc), qui ne sert à aucun réglage | E015 : la chaîne d'origine y tombe à 1 matériau, alors qu'elle donne 0,92 à 0,99 d'ARI dans la famille du modèle |
| 2026-12-12 | Une chaîne révisée est proposée à côté de la chaîne d'origine, sans la remplacer : `chaine.segmenter_revisee` (coûts robustes, saturation en borne basse, normale affinée par matériau, nombre de matériaux par l'énergie, règle A). `chaine.segmenter` reste la chaîne d'E011 à E014. **Le choix entre les deux revient au groupe** | E016 : gains nets sur les métaux et hors famille, mais critères figés non tous tenus (deux scènes à lobe hors modèle reculent, le réel n'est pas réglé). Remplacée par la décision du même jour sur la chaîne par défaut, plus bas |
| 2026-12-12 | Dans la chaîne révisée, le nombre de matériaux se décide par l'énergie de l'étiquetage, coût moyenné sur tous les points (règle A, seuil 0,047). La règle B (coût par point pris) et le graphe sans arêtes entre faces opposées restent en option, éteints | E016 : la règle B perd un matériau sur `lego`, le filtre du graphe n'apporte rien de mesurable sur ce banc |
| 2026-12-12 | Les parties lourdes sont portées sur PyTorch (`matseg/calcul.py`). Le même code tourne sur processeur et sur GPU. Les calculs lourds de la séance ont tourné sur des GPU loués chez Modal, à la demande d'un membre du groupe | E017 : mêmes étiquettes que le code d'origine, 6 à 8 fois plus rapide sur ce PC, 70 à 100 fois sur une L40S. À signaler au socle, qui ne prévoit que le cluster Vulcan |
| 2026-12-12 | La chaîne révisée (`chaine.segmenter_revisee`) devient la chaîne par défaut : `etape_c` la lance sans option. `chaine.segmenter` est gardée pour rejouer E011 à E014 (`--chaine origine`). Par défaut ne veut pas dire validée : les critères figés d'E016 ne sont pas tous tenus. Avec elle, l'élagage à 1 % et le gain minimal de 0,05 ne s'appliquent plus. Remplace la décision du même jour qui laissait ce choix ouvert | Choix de xelema, membre du groupe, à relire par le groupe. E016 : avec 1 % d'ombres manquées, la chaîne d'origine tombe à 1 matériau (ARI 0,00) et la révisée tient à 0,97. La révisée fait au moins aussi bien sur les 6 défauts testés un par un et sur leur somme. L'ARI moyen des 35 scènes passe de 0,59 à 0,74. Un mélange des deux chaînes n'apporte rien de mesuré (journal du 2026-12-12) |
| 2026-12-13 | Les essais de Mathis, numérotés E018 à E021 sur leurs branches, deviennent E022 à E025 dans ce suivi. Les essais locaux de xelema gardent E018 à E021 | Ordre chronologique : les essais locaux ont été faits le matin, ceux de Mathis l'après-midi. Les noms des branches distantes ne changent pas |
| 2026-12-13 | Sur le banc, les ombres du plateau sont ajoutées aux mesures à partir de sa géométrie, lue dans `verite/scene.json`, pour toutes les méthodes (E024, E026) | Le plateau occulte les LED basses et n'est pas dans le maillage donné. C'est le dispositif, pas la matière. Sur MARTINE, il faudra le déduire des poses |
| 2026-12-13 | E027 est figée au commit `ef8fea4` et n'entre pas dans la chaîne par défaut, qui reste E016. Les scènes du banc du cluster sont des données de développement pour E027, plus des données de test | E028 : la méthode sur-segmente le réel. Remarque de xelema contre le sur-apprentissage. À relire par le groupe |
| 2026-12-13 | E030 et E031 restent hors de la chaîne par défaut, qui reste E016. Toute constante de décision nouvelle doit être physique ou tirée de l'objet traité, pas réglée sur le banc | E030 et E031 : critères figés non tenus. La statistique placebo est informative (diagnostic d'E030), mais E031 coupe `lego` par la couleur. Proposition de l'agent, à relire par le groupe |
| 2026-12-13 | Dans E036, rapporter séparément stabilité et justesse. Conserver E032 pour la comparaison historique | Une sortie constante est stable. À 6 000 points, E018 ne peut proposer qu'une seule frontière, entièrement déterminée par les positions. Sa justesse doit se comparer au découpage sans photométrie |
| 2026-12-14 | Garder E037 et les deux prolongements d'E038 hors chaîne | Les critères annoncés ne sont pas atteints sur les facettes. Deux géométries simulées ne suffisent pas à juger le transfert |
| 2026-12-14 | Maintenir cette décision après E040 et E041. Comparer à densité égale et publier les deux densités | Le classement sur la cafetière change avec le nombre de points. Le seuil absolu est sensible à l'échelle et le plan transverse de lego reste mal placé |
| 2026-12-14 | Garder E042 et E043 hors chaîne. E016 reste la chaîne par défaut | E042 : 11 cas réussis sur 16 au contrôle étendu (C1) et recul sur `moka_pot` à 20 000 points (C4). E043 : `moka_pot` à 0,51 contre 0,71 pour E020 F (C4) |
| 2026-12-14 | Essayer de placer les frontières par les contours (arêtes du maillage d'abord, couleur ensuite), seulement en cas de doute de la lumière et avec un poids qui suit ce doute. Le nombre de matériaux et les points sûrs restent décidés par la lumière seule | Choix de xelema après E042 et E043 : la lumière ne dit rien sur les points jamais exposés au reflet, où se concentrent les erreurs. Éviter qu'un matériau soit coupé par sa couleur (P1). Protocole E044, note `piste-frontiere-par-contours.md` |
| 2026-12-14 | Sur le PC de xelema, calculer dans la VM sur des tables réduites copiées sur son disque local (`outils/reduire_table.py`) | Le montage du dossier de données renvoie des lectures courtes et des erreurs de bus sur les tables de plus d'un gigaoctet |
| 2026-12-14 | E044, première étape limitée aux arêtes de la géométrie. Comparer les deux lectures du coût aux points douteux exposés | La note donne une formule avec le coût de lumière en 3.3 et indique aussi un coût nul en 3. P1 reste inchangé. La couleur alignée ne sert ici qu'à simuler les entrées |
| 2026-12-14 | Garder les essais E044 à E047 hors chaîne et ne pas proposer de modification de P1 à ce stade | Aucun gain des arêtes sur les cas mesurés. Les erreurs déjà figées limitent le gain possible sur la cafetière. Le contrôle et le banc restent incomplets |
| 2026-12-14 | E049 et E050 restent exploratoires sur CPU. Conserver les rendus pour l'évaluation | Un seul dispositif et une forte instabilité à la clarté diffuse. Aucun choix d'architecture de groupe |
| 2026-12-14 | E052 permet la préparation de E053 seulement. Maintenir les deux têtes et le témoin physique à projection identique | Le gain spatial est faible et les îlots reculent. Pas de validation sur photos |
| 2026-12-14 | Priorité à E054, E055 et E056, JEPA gardé pour la suite. Préparer un calcul reprenable avec deux tailles de Transformer | Demande de Mathis. Le modèle binaire ne résout pas la découverte de matériaux. Les 30 min de E053 ne constituent pas la limite du cluster |
| 2026-12-14 | Lire les données par le paquet commun `donnees` (`matseg/sources.py`) : téléchargement depuis le dépôt Hugging Face du projet de ce qui manque, banc par défaut `synthetic-cluster`, provenance notée dans les `scores.json`. `matseg.reel` note `moka_pot` avec ses labels publiés (version 1) à la place d'`etape_c.annoter_moka`. Les labels en version 0 ne servent pas à noter | Demande de xelema : lancer le banc et les objets réels sans copier les données à la main, avec les mêmes données pour tout le groupe. Le dépôt a été publié depuis `synthetic-cluster`, qui garde les chiffres et les caches des fiches précédentes |
| 2026-12-15 | Vérité de la cafetière pour la notation : les labels relus, laiton sans avis (`labels_2`), par `etape_c.verite_moka`, dans tous les scripts. `--verite geometrique` rejoue E015 à E047. `reel` garde les 3 matières comme score principal et ajoute `labels_2`. Remplace l'annotation géométrique d'`annoter_moka` comme vérité par défaut (Q19) | Décision de xelema après E058 : même convention métal ou plastique que l'annotation, accord de 97,8 %, ordre des méthodes inchangé. Aucune méthode ne sépare le laiton, qui tasserait les écarts en 3 matières |
| 2026-12-15 | Vérité de la cafetière par défaut : les labels relus en trois matières (`labels_3` : aluminium, plastique noir, laiton). `labels_2` et `geometrique` restent des options de `--verite`. Le plafond binaire d'E045 écarte le laiton. Remplace la décision du 2026-12-15 sur `labels_2` | Décision de xelema : `labels_2` retire une information sans rien apporter, et le laiton est un matériau à part (Q14). Que la mIoU pèse lourd sur 17 points est une limite de la métrique, pas de la vérité : rapporter l'ARI à côté |
| 2026-12-15 | Conserver les règles E056 comme référence expérimentale, sans adopter les filtres E059 à E059c | Le filtre à 1,5° corrige la sphère mais perd la bande fine. Le contrôle E032 échoue sur deux plastiques simulés sur la géométrie de `lego`. Aucun changement de E016 |
| 2026-12-15 | Conserver `confiance_opposition` comme variante expérimentale E061. E056 reste la référence de ce comparatif et E016 la chaîne par défaut | Le gain sur les plastiques simulés ne se généralise ni à l'ellipsoïde ni aux deux objets réels. Le contrôle de couleur échoue encore sur trois des six cas réservés |
| 2026-12-15 | Garder E066 avec confirmation par pics comme variante expérimentale pour les prochains contrôles sur photos. Aucune modification de la chaîne E016 | Le gain se répète sur trois tirages de la cafetière et de la chaussure. E066 échoue sur une autre division des vues. Les divisions seules restent sensibles à la couleur |
| 2026-12-15 | S29, garder les règles de sélection et les variantes E066 à E075b expérimentales. Conserver E016 par défaut. Réserver `plate` et `straw_hat` en d8, sans changer le socle | Le bénéfice sur la cafetière change avec la densité. La chaussure permet de mesurer l'instabilité sans dépendre de sa référence. Les préannotations des deux objets réservés ne suffisent pas pour une validation |
| 2026-12-15 | S30. L'albédo peut intervenir à toute étape de la segmentation, y compris dans la fusion et le choix de K. Cette précision remplace pour la suite la restriction envisagée dans S24 sur les seuls contours incertains | Rectification de Mathis. Mesurer l'utilité de chaque indice face aux matériaux de référence. Les anciennes fiches gardent leur protocole |
| 2026-12-15 | E077a reste exploratoire, aucune mesure fréquentielle n'entre dans la chaîne. L'essai, lancé avant E076, est numéroté E077a et la fiche E077 du manifeste reste à faire | Critère non tenu : les frontières débordent de 1 à 3 mm, le piège est réussi 233/1152 au mieux contre 452/1152 pour le témoin d'E074b. Décision de Mathis sur la numérotation |
| 2026-12-15 | E079 ne change pas la chaîne. Le code nouveau de S30 tirera le bruit de A2 avec la graine + 50 000, pour éviter les tirages qui coïncident entre répétitions voisines (règle du manifeste, pas encore appliquée à E079). La suite part de régions de 2 mm (E080) | E079 : borne de la fusion idéale, pas de méthode. Les graines 7401 + 100 et 7501 coïncidaient dans S29 |
| 2026-12-20 | Mutualisation de l'effort après l'arrêt de la V1 de `methode-reseau-voisinage` (tag `reseau-voisinage-v1-arret`) dans le plan S30, via le test falsifiable E083 (verdict `PIVOT`). Le découpage dense compact à 2 mm est retenu comme base pour E080, mais le k-means global sur excès gris brut est écarté | E083 (`a40d40d`) démontre une conservation quasi parfaite des petites pièces (`IoU*_bande = 0,786`, `IoU*_laiton = 0,986`) et un gain net de F-score de frontière sur `s01`/`s03`, tout en localisant précisément les 3 verrous restants (pénalité globale de k-means, normalisation bruit/albédo sur `s04`, gains LED et saturation métallique sur `moka_pot`) |
| 2026-12-21 | Dans la voie dense E084 (`matseg/photometrie_dense.py` et `matseg/fusion_rag_dense.py`) : absorption des éclats SLIC `< 4 px`, moyenne non biaisée par tranche avec précision exacte, plancher de bruit diffus (`i_bruit = max(rvb, rho E nl)`), variance hétéroscédastique séparée (`lam[b]` calme et `gamma[b]` sur pics `< 15°`) avec plancher diffus spatial, redécoupe bornée des régions de bord, priorité retardée des contacts en coin, dissolution des coutures mixtes par mélange convexe, et seuil calibré sur `rock` à `1,5 max_local` (avec garde `GARDE_VERITE` couvrant aussi `OpenEXR.File` et `lire_exr`). La chaîne reste expérimentale, E016 demeure la chaîne par défaut | E084a à E084c (`fd7884b`, `7f00574`, `3983e53`) : supprime le biais de poids signal-dépendant et le détournement par les ombres non modélisées, élimine le gonflement de `tau_loc` par le rétro-diffuseur Oren-Nayar de `rock` (`19,33` vers `8,04`), et lève les trois verrous d'E083 (`s02c_bande`, `s04_facettes`, `moka_pot` avec laiton `1,000`). Les limites résiduelles (`s01` à `V = 8` et `s04` fragments de bord) sont à régler avant toute promotion |

| 2026-12-21 | Dans E085 (`matseg/photometrie_dense.py`, `matseg/fusion_rag_dense.py`, `matseg/mesures.py`, `matseg/e080_fusion_regions.py`) : échelle RVB dynamique sur sphères MARTINE, plafond additif `lam[b]` sur tranches étroites, divergence linéaire symétrique invariante en taille, absorption des lambeaux rasants de silhouette, calibration hors banc avec critère strict `spheres_separees` sans repli `ratio_pic`, lecture EXR en flux basse RAM, descripteur de micro-relief multi-échelles `O(2)` à 12 dimensions (F1-4) avec plancher systématique non décroissant et porte d'énergie sur les canaux directionnels (`DOF_RELIEF_MULTI = 5,0`), et sous-commande `coherence3d` P7. E016 reste la chaîne par défaut jusqu'à validation en groupe | E085 jalons 1 à 3 (`E085_m1b`, `E085_m1f`, `E085_m2d`) : gain `+0,226` ARI à `V = 8` (`0,537 -> 0,763`, plancher `0,644`, `5/5` homogènes `K = 1/1`), `+0,209` ARI à `V = 1` (`0,480`), `12/12` `spheres_separees = 1,0` strict, `sneakers` d4 sans albédo `K = 15/15, ARI = 0,183` (contre `0,010`), cohérence 3D P7 validée jusqu'à `61 deg` et scripts Vulcan hors ligne prêts |

**2026-12-21, E086.** Garder le découpage RVB en option. Le gain sur une cafetière ne compense pas
la perte de la bande et l'instabilité de la partition sur `s03`. E016 reste la chaîne par défaut.

## Journal

### Avant le 2026-12-11 (résumé)

- Auteur et branche : non notés à l'époque.
- 2026-12-04 et 2026-12-05 : générateur de données de synthèse V1 puis V2 (formes procédurales, 3DCoMPaT++, ABO), sur une
  branche locale non poussée (`feat/generateur-synthetique`), abandonné le 2026-12-08.
- 2026-12-08 : rendu Blender validé sur de vraies photos reflex DTC (E005), première scène de matériaux ambientCG sous
  16 LED avec vérité terrain contrôlée (E006), recherche sur les jeux de matériaux, cluster Vulcan relevé et testé.

### 2026-12-11 Recadrage avec les encadrants

- Auteur : non noté à l'époque. Branche : `docs/documentation-commune` pour la documentation.
- Nouvel objectif : segmenter par matériau sans cartes de réflectance pré-estimées, à partir des seules images
  multi-vues et multi-éclairages, et d'un modèle 3D. Une vue sous plusieurs LED est un premier palier, la 3D est visée.
- Jeu réel : MARTINE (https://github.com/martine-benchmark/martine-dataset), vérifié en ligne : 28 objets, 84 poses,
  dôme de 30 LED calibrées dans le repère de la caméra, EXR linéaires, maillages scannés, pas d'étiquettes de matériau.
  L'objet `lego` est déjà téléchargé (d8, vérité terrain) sur le PC de développement.
- Code et article de DyNSR reçus de l'encadrant, gardés hors dépôt. L'article est une copie de relecture confidentielle.
- Premier rapport sur l'état de l'art : `docs/etat-de-l-art/segmentation-materiaux-multi-eclairage.md`. Conclusions :
  - aucune méthode publiée ne segmente par matériau à partir de piles sous LED proches, ni ne mesure la séparation de
    deux matériaux de même couleur
  - chez les méthodes à matériaux de base (Lensch, Goldman, Hertzmann et Seitz, Nam), la segmentation est un
    sous-produit de l'estimation de la réflectance, avec un nombre de matériaux fixé à la main et aucun chiffre publié
  - le seul levier physique identifié pour séparer deux matériaux de même couleur : décrire la façon dont l'intensité
    varie avec l'éclairage, dans le repère local de la surface, après correction des LED proches. Plusieurs méthodes
    initialisent par la couleur, ce qu'il faut éviter
  - les réseaux disponibles (stéréophotométrie universelle, segmenteurs d'images) ne sont ni faits pour des LED
    proches ni testés pour cette tâche
  - en 3D, la pratique courante est de voter sur les faces du maillage (visibilité, angle de vue), puis de lisser par
    champ de Markov
  - aucun jeu réel multi-vues n'a d'étiquettes de matériau
- Ménage : rendus Blender, planches de `runs/`, ancienne documentation et scripts de rendu non commités supprimés. Les
  données téléchargées sont gardées.
- Délimitation faite avec l'encadrant (réponses reportées dans les questions et les décisions) :
  - un même matériau en deux couleurs fait un seul matériau
  - utiliser surtout des caractéristiques physiques, ni étiquettes de classe ni zones visuelles
  - nombre de poses et de LED à notre choix, on reprend MARTINE (84 et 30)
  - une carte de segmentation abstraite suffit pour l'instant
  - pour le jeu de synthèse, une scène où 3 couleurs et 3 matériaux se croisent
  - pas de segmentation de référence des objets réels, sujet de recherche
- Lecture du document de Mathis du 2026-12-11 (PDF à la racine du dépôt). Divergences tranchées par le groupe :
  - définition du matériau : la nôtre, sans albédo (le document retenait l'identité visuelle)
  - méthode : orientation hybride à confirmer, SAMa comme inspiration possible et référence, gros réseau possible
  - données : MARTINE et synthétique Blender (le document prévoyait nos propres captures, OpenIllumination et
    Objaverse). OpenIllumination en secours, Objaverse si la forme importe
  - annotation : quelques objets à la main, pas le gros du travail (le document la jugeait indispensable)
  - géométrie : pas encore tranchée (le document proposait la stéréophotométrie multi-vues de Li 2020)
  - palier par vue d'abord (le document allait directement en 3D)
  - idées du document reprises : regroupement par HDBSCAN ou spectral (eigengap), propagation des étiquettes aux zones
    cachées, cohérence multi-vues jamais seule, limites de SAMa (segmentation gloutonne, éclairage non exploité)
  - faits du document à corriger : OpenIllumination n'a 142 éclairages OLAT que pour 20 de ses 64 objets, Murmann 2019
    a des étiquettes de matériau denses (vue unique), et le code de SAMa semble publié depuis 2026-03 (à vérifier)
- Documentation rendue commune : versionnée dans le dépôt, règles de travail dans `AGENTS.md`, poussée sur la branche
  `docs/documentation-commune` avec une demande de fusion. Le `README.md` renvoie vers elle.
- `docs/recherches.md` retiré de la doc commune : c'était surtout l'historique de l'approche abandonnée. Le tableau
  des sources d'objets 3D et leurs pièges sont passés dans `docs/generation-blender.md`.
- L'article confidentiel de DyNSR, un temps présent dans le dépôt public, en a été retiré le 2026-12-11, historique
  compris (vérifié sur `origin/main`).
- Reste à faire : analyse approfondie de l'état de l'art et proposition de méthode (entrée suivante).

### 2026-12-11 État de l'art approfondi et proposition de méthode

- Auteur : xelema, avec un agent. Branche : `docs/etat-de-l-art-methode`.
- Second rapport d'état de l'art : `choix-de-la-methode.md`. Six recherches en ligne (encodeurs
  multi-éclairages, similarité de matériaux, modèles de fondation, signature par point, regroupement et passage en
  3D, travaux les plus proches), relues en partie. Vérifié à la main le 2026-12-11 : licence et contenu du dépôt de
  LINO-UniPS, licence de DINOv3, existence du dépôt de SAMa, description du dôme dans l'article de MARTINE.
- Conclusions qui pèsent sur la méthode :
  - aucun travail équivalent trouvé. La nouveauté tient dans la combinaison et dans l'évaluation, chaque brique a un
    précédent
  - une signature par pixel sur une seule vue ne suffit pas : sans reflet visible, mat et brillant se confondent. Il
    faut partager l'information entre pixels et entre vues, et sortir une confiance
  - diviser par l'intensité du pixel ne retire pas la couleur. L'indépendance à l'albédo doit être apprise, par
    échange de la couleur diffuse entre rendus d'une même scène
  - l'attention sur l'axe lumière existe (LINO-UniPS, GeoUniPS), mais seulement pour estimer des normales
  - les modèles de similarité de matériaux (Materialistic, SAMa, DuMaS, Φeat, MatSeg) lisent une image et comptent
    la couleur comme partie du matériau
- Deux travaux proches manqués par le premier rapport : Khawaja et al. 2024 (regroupement sans étiquettes de profils
  sous dôme, en patrimoine) et Lee et al. 2021 (réseau supervisé sur les 25 éclairages de Murmann, 8 classes).
- Corrections du premier rapport :
  - le code, les poids et les données de SAMa sont publics depuis 2026-03, sous licence de recherche non commerciale
  - le mode automatique de SAMa ne sème ses clics sur les couleurs que dans la première version de l'article
  - les chiffres de Φeat ont changé entre versions : 72,0 contre 59,7 pour DINOv3 dans la version 2, qui fait foi
- Proposition de méthode rédigée, à valider : `proposition-methode.md`. Elle ne change pas l'état de référence
  tant qu'elle n'est pas validée. Nouvelles questions pour les encadrants : Q13 à Q17.
- Proposition redimensionnée le même jour pour un calcul sobre. Une première version comptait 50 à 300 jours-GPU,
  jugés beaucoup trop. Le socle tient maintenant en 8 jours-GPU, rendu compris : tronc DINOv3 gelé du début à la
  fin, décodeur par point pré-entraîné sur des mesures simulées sans rendu, jeu de synthèse d'environ 1 000 objets,
  quatre ablations au plus. Sortent du socle : l'affinage du tronc, la reprise de LINO-UniPS, la fusion apprise.
- Relecture critique de la proposition par un agent indépendant, le même jour. Elle la remet en cause, et l'auteur
  partage ses conclusions. Résumé en tête de `proposition-methode.md`. Points principaux : le tronc DINOv3 et
  les blocs sur l'axe lumière n'apportent presque rien (sur `lego`, l'objet ne couvre que 4,9 % de l'image en d8,
  mesuré), les vues doivent être mises en commun au niveau des mesures brutes, l'indépendance à la couleur a une
  limite physique, et il manque un ajustement physique par objet, qui serait la référence la plus forte.
  Conception recommandée : ajustement physique par objet, encodeur appris par point sans tronc d'image, régions
  pour le palier à une vue, pour 4 à 6 jours-GPU.
- Décision de réécrire la proposition, prise le même jour (voir les décisions). La version 2 est dans
  `proposition-methode.md` : ajustement physique par objet où la couleur de chaque point est éliminée par le
  calcul, encodeur appris par point entraîné sur des mesures simulées avec la vraie géométrie du dôme, mise en
  commun par régions au palier à une vue, sorties « incertain » et « hors modèle », environ 5 jours-GPU. Elle
  propose aussi des critères de réussite chiffrés, à figer avant de lancer. Elle reste à valider.
- Erreurs de fait corrigées dans la proposition : DINOv3 n'est pas en tête pour le matériau (RADIOv3 et PE Spatial
  font mieux sur le banc de Φeat), le résidu d'alignement de 1,22 pixel vaut 0,15 pixel en d8, et le diffus du
  Principled BSDF de Blender 4.2 est lambertien (rugosité du diffus ajoutée en 4.3, vérifié).
- Données ajoutées sur le PC de développement : `lego` en d4, `sneakers` en d4 avec sa vérité terrain, la calibration
  des LED, les deux sphères de calibration, la mire de couleur et `mvps_led_exclusions.json`. 21,5 Go en tout. Tout
  ce qu'il faut pour les étapes A, B et C de la proposition est là. Fiche écrite : `docs/martine.md` (contenu,
  conventions de repères, modèle des LED, pièges, usage de chaque élément).
- Relevé sur ces données : un point est vu dans 39 vues sur 84 en médiane, sur `lego` comme sur `sneakers`. Les
  masques de propriétés diffèrent d'un objet à l'autre (`specular` et `transparent` pour `lego`, `lambertian` et
  `excluded` pour `sneakers`). La mire de couleur ne peut pas servir de référence pour la couleur des LED. Les
  sphères n'existent qu'en pleine résolution et leur repère n'est pas en mm.
- Premières mesures sur la calibration des LED (S10, à compléter à l'étape A) : trois anneaux de 10 LED à environ
  18°, 32° et 44° de l'axe de visée pour un objet à 700 mm. Dans une vue, un reflet net n'est visible que près de
  l'une des 30 bissectrices, à 9°, 16° ou 22° de la direction de vue, soit au plus 15 % des pixels d'une sphère.
- Écart apparent dans la documentation de MARTINE, levé : les LED 24 et 25 sont noires à 30 poses environ selon le
  README de la calibration, et à écarter à 40 poses selon `DATA_FORMAT.md`, qui compte aussi une zone de transition
  où elles sont faiblement allumées. On suit la liste de 40 poses de `mvps_led_exclusions.json`.
- Précision de P1 par le groupe, à partir des objets réels : `lego` est fait presque d'un seul plastique en de
  nombreuses couleurs, `sneakers` de plusieurs matières toutes blanches. Un tissu et un caoutchouc de même couleur
  doivent être deux matériaux : le relief fin fait partie du matériau, un motif imprimé non (voir les décisions).
  Conséquence pour la proposition : une section « Relief fin » est ajoutée. Une normale par pixel, par
  stéréophotométrie sur les 30 LED, comparée à la normale lisse du maillage, puis décrite sur un petit voisinage.
  Nouvelle étape A bis et nouvelle question S14. Ce n'est qu'une conception, rien n'est mesuré.
- Question du groupe : un réseau bien entraîné pourrait-il séparer un plastique mat et un caoutchouc mat lisses ?
  Réponse retenue : seulement si leurs mesures diffèrent au-delà du bruit, et seulement s'il a appris sur de vraies
  matières. Test préalable ajouté à la proposition (étape C bis, S15), sur les BRDF mesurées de MERL.
- Session de code lancée sur la branche `feat/mesures-par-point`, partie de cette branche, dans un worktree à part
  (`materials-segmentation-mesures`) : mesures par point sur `lego`, vérification de la chaîne, étape A.
- Reste à faire : valider la proposition, puis lancer ses étapes A, B et C, qui ne demandent ni rendu massif ni
  entraînement. La calibration des LED de MARTINE (`calibration/lights/`) n'est pas encore téléchargée.

### 2026-12-11 Mesures par point et étape A (E007)

- Auteur : xelema, avec un agent. Branche : `feat/mesures-par-point`, partie de `docs/etat-de-l-art-methode`.
- Premier code du dépôt : `matseg/` (mesures par point, vérification, étape A), `tests/`, `pyproject.toml` géré
  par `uv`, `.gitignore`. Description et format de la table dans `mesures-par-point.md`.
- Table des mesures de `lego` construite en d8 : 50 000 points, 84 poses, 30 LED, 1 932 908 observations, 3,3 Go
  hors dépôt, en 1 min 46 s sur processeur.
- Chaîne vérifiée (E007) : la bonne convention gagne nettement contre l'absence du retournement `W` et contre un
  décalage des LED d'un cran. Le modèle isotrope et l'image noire ne se départagent pas sur `lego`, ce qui
  s'explique (objet au centre du dôme, image noire à 0,7 % du signal).
- Étape A faite sur `lego` (E007) : couverture du reflet selon le nombre de vues, lien avec la rugosité GGX,
  bruit des images noires, définition proposée des points identifiables (Q18).
- Écarts relevés avec la doc :
  - `proposition-methode.md` disait que l'angle entre la lumière et la vue ne dépasse pas 45°. Mesuré sur
    `lego` : jusqu'à 52°, 48° au centile 95. Phrase corrigée.
  - Le README de la calibration place les LED à environ 0,75 m des objets. Mesuré sur `lego` : 628 mm en médiane.
    Précisé dans `docs/martine.md`.
  - `docs/martine.md` complété : structure de `sfm.json`, lecture des EXR, saturation, zones de `lego` hors masques.
  - La proposition annonce environ 1 200 mesures par point. Mesuré : 1 160 au total, dont 903 valides en médiane.
    Elle juge les ombres portées surtout cachées à la caméra. Mesuré : 8,6 % des mesures des points visibles sont
    dans une ombre portée, et 15,0 % ont `n·l ≤ 0`. Ces deux phrases ne sont pas modifiées.
- Reste à faire : valider Q18, étape B (ajustement physique en simulation), puis étape C. La table n'existe que
  pour `lego` en d8.

### 2026-12-12 Modèle mat amélioré (E008), fusion de l'état de l'art

- Auteur : xelema, avec un agent. Branche : `feat/mesures-par-point`.
- `rock` et `moka_pot` téléchargés en d8 avec leur vérité terrain (4,4 Go). `rock` sert de référence mate,
  `moka_pot` servira à l'étape C (deux matières opaques de teintes proches).
- `lego` jugé mauvais premier objet : son bon résultat est « un seul groupe », qu'une méthode qui ne sépare rien
  obtient aussi, et son plastique sort du modèle. Il passe en dernier, comme cas difficile.
- Nouveau module `matseg/diffus.py` : diffus rugueux et normale affinée par point. Fiche E008.
- Reste à faire : même contrôle sur les zones mates de `sneakers` et sur la sphère mate, puis étape B.
- Branche `docs/etat-de-l-art-methode` fusionnée dans cette branche. Les deux conflits de ce tracker sont résolus
  en gardant les deux versions. Doc complétée : ordre des objets de test, `rock` et `moka_pot` dans
  `docs/martine.md`, phrase fausse sur les ombres portées corrigée dans la proposition.
- `PROJET.md` et `TRACKER.md` publiés sur `main` à la demande d'un membre du groupe, sans demande de fusion. Le reste
  (documents détaillés, code) attend sur les branches.

### 2026-12-12 Étape A selon la résolution et l'objet (E009)

- Auteur : xelema, avec un agent. Branche : `feat/mesures-par-point`.
- Tables des mesures construites pour `lego` en d4 et `sneakers` en d4, 50 000 points chacune, 3 et 4 minutes sur
  processeur. Chaîne vérifiée sur les deux. Elle l'est maintenant sur trois objets et deux résolutions.
- Étape A refaite sur `lego` d8 et d4, `rock` d8 et `sneakers` d4 (E009). `matseg.dome` sait comparer deux
  analyses des mêmes points (`--comparer`).
- Correction : la planche image réelle contre image prédite manquait de mémoire en d4 sur `sneakers` (maillage de
  27,9 millions de faces). Elle se calcule maintenant par blocs de pixels.
- Questions mises à jour : S9, S10 et Q18.
- Reste à faire : valider Q18 en tenant compte de E009, étape B sur un objet courbe, étape A bis sur `sneakers`.

### 2026-12-12 Étape B : ajustement à couleur éliminée en simulation (E010)

- Auteur : xelema, avec un agent. Branche : `feat/mesures-par-point`, poussée sous le nom `exp/E010-etape-b`.
- Critères de réussite de l'étape B figés dans la fiche E010 avant le lancement, à la demande d'un membre du
  groupe : ceux de la proposition.
- Nouveau code : `matseg/ajustement.py` (coûts par point à couleur éliminée, regroupement, nombre de matériaux) et
  `matseg/etape_b.py` (scène piège plantée sur `rock`, mesures simulées aux angles réels, évaluation). Un test
  sans données dans `tests/test_chaine.py`.
- Résultat : critères atteints en simulation avec le modèle retenu (fiche E010). La première version, en erreur
  absolue, échouait sous les défauts réalistes. Trois changements l'ont corrigée : erreur relative, mesures
  rasantes écartées, diffus libre par point.
- Questions mises à jour : S10, Q15 et Q18.
- Reste à faire : étape C sur le réel, coupe de graphe et sortie « incertain » pour les points non identifiables,
  métal, et le conflit entre diffus libre et relief fin (fiche E010).
- Temps chronométrés : 32 s pour 5 000 points, 2 min 5 s pour 20 000, sur processeur, avec les 209
  candidats d'E010. La chaîne complète en essaie davantage (19 rugosités, métaux) et met 161 s à 20 000 points
  (E017). Reste à faire pour la pleine
  densité : ajustement par blocs de points et table allégée. Reste à faire plus tard : portage sur PyTorch et mesure
  du gain sur GPU. Détail dans `mesures-par-point.md`. Branche `exp/E010-etape-b` poussée le même jour.

### 2026-12-12 Séparation du socle et des méthodes

- Auteur : xelema, avec un agent. Branche : `methode/ajustement-physique`, créée ce jour depuis
  `feat/mesures-par-point`.
- Nouvelle organisation du dépôt, à la demande d'un membre du groupe : `main` porte le socle, chaque méthode a sa
  branche et son dossier. Règles dans `AGENTS.md`.
- Tout ce qui est propre à cette méthode est rangé dans `methode-ajustement-physique/` : ce tracker, la proposition,
  le rapport de choix de méthode, la doc des mesures, le code `matseg/`, les tests, l'environnement `uv`.
- Sorties de ce tracker, passées dans `PROJET.md` : le suivi de P1 à P8, les questions Q2 à Q17 sauf leurs éléments
  propres à la méthode, et 21 des 23 décisions. Restent ici les deux décisions sur la méthode, les questions
  scientifiques S1 à S15 et Q18.
- Les commandes se lancent maintenant depuis le dossier de la méthode. Les sorties vont dans son dossier `runs/`.
- Socle fusionné dans `main` le même jour (demande de fusion 2), à la demande d'un membre du groupe, sans relecture
  par un second membre.
- Les branches `docs/etat-de-l-art-methode`, `feat/mesures-par-point` et `exp/E010-etape-b` sont reprises en entier
  dans celle-ci. Les deux dernières l'étaient déjà. Pour la première, vérifié ligne à ligne : ses deux derniers
  commits n'apportaient aucun contenu absent d'ici ou du socle. Elles ont été supprimées du dépôt distant le même
  jour, avec la branche du socle une fois fusionnée. Le dépôt distant ne garde que `main` et
  `methode/ajustement-physique`.
- Reste à faire : reprendre l'étape C.

### 2026-12-12 Réponses des encadrants

- Auteur : xelema, avec un agent. Branche : `docs/reponses-encadrants-methode`, partie de
  `methode/ajustement-physique`. Le socle est modifié à part, sur `docs/reponses-encadrants`, partie de `main`.
- Réponses des encadrants aux questions de la proposition, reportées dans le socle : la méthode reste une piste (P6),
  relief fin confirmé et bois d'un seul matériau (Q15), or et acier distincts (Q14), pas de zone « incertaine »
  (Q16), téléchargements de MARTINE et MERL acceptés mais différés. Q13 n'a pas été comprise et a été reformulée.
  Pas de quota chiffré (Q17) : la documentation de Vulcan dit qu'il n'y en a pas (`docs/cluster.md`).
- Conséquences pour la méthode : sortie « incertain » abandonnée, nouvelles questions S16 (métal coloré) et S17
  (rugosité variable). Constat sur le code : la force du reflet est la même sur les trois canaux, l'ajustement ne
  sait donc pas séparer deux métaux de couleurs différentes.
- Reste à faire : S16 et S17 en simulation, étiqueter les points non identifiables, figer Q18, étape C.

### 2026-12-12 Chaîne complète : tous les points, métaux, premier passage sur le réel (E011 à E014)

- Auteur : xelema, avec un agent. Branche : `exp/E011-E013-chaine-complete`, partie de
  `docs/reponses-encadrants-methode`.
- Demande : choisir et implémenter les étapes nécessaires, vérifier chaque étape, être critique sur les résultats.
- Fait :
  - coupe de graphe par α-expansion sur tous les points, vus ou non (Q16, E011)
  - candidats métal à reflet coloré, échelle absolue, normales par le centre du reflet (S16, E012)
  - sphères de calibration au format des objets, échelle absolue et couleur des LED (E013)
  - premier passage sur le réel : `rock`, les deux sphères, `moka_pot` (E013)
  - comparaison de critères pour le nombre de matériaux (E014)
  - chaîne commune à la simulation et au réel (`matseg/chaine.py`), 4 tests sans données de plus
- Relecture critique indépendante du code par un second agent. Aucun bogue d'algorithme trouvé. Points retenus :
  simulation de la même famille que le modèle ajusté (les rugosités simulées devaient sortir de la grille, ce
  qu'E015 dément pour 0,3 et 0,6),
  échelle d'un seul canal (corrigée par la couleur des LED), dilution du critère du nombre de matériaux (E014),
  ARI à rapporter sur les points vus et par couleur (fait dans E011), fuite possible de la couleur par la qualité
  des normales (constatée puis corrigée, voir E014).
- Erreurs faites et corrigées en cours de séance : masque des sphères réduit sur l'image entière au lieu du cadre
  (vu avant toute mesure), facteur π dans l'échelle, nom d'objet `moka_pot` mal découpé, normale par le pic qui
  dégradait les plastiques noirs (retirée).
- Bilan honnête : en simulation, la chaîne marche sur des régions étendues (ARI 0,92 à 0,99 sur tous les points),
  y compris avec des métaux de couleurs nettement différentes. Elle échoue sur un matériau de 3 % de la surface, sur
  deux métaux de couleurs proches, et découpe un objet tout en aluminium. Sur le réel, `rock` est juste, mais les
  deux sphères et `moka_pot` échouent : les reflets nets et les métaux polis échappent à la mesure par point.
- Reste à faire : voir « Prochaines étapes ».

### 2026-12-12 Revue critique, chaîne révisée et GPU (E015 à E017)

- Auteur : xelema, avec un agent. Branche : `exp/E015-revue-et-gpu`, partie de `exp/E011-E013-chaine-complete`. Rien
  n'est poussé.
- Demande : reprendre la méthode avec un regard critique. Revue de chaque maillon preuve à l'appui, améliorations là
  où un gain se mesure, portage sur GPU avec des temps mesurés.
- Fait :
  - rejeu d'E011, E012 et E013 : identiques aux fiches
  - banc commun de 35 scènes (`matseg/banc.py`) et contrôle hors famille calé sur des mesures réelles
    (`matseg/hors_famille.py`). La chaîne d'origine y tombe à 1 matériau (E015)
  - revue maillon par maillon, et relecture indépendante par un second agent, qui n'avait que le code et les
    questions (E015)
  - chaîne révisée : poids robustes, saturation en borne basse, normale affinée par matériau, nombre de matériaux
    par l'énergie de l'étiquetage (E016)
  - portage PyTorch des parties lourdes, chronométrage sur ce PC et sur trois GPU de Modal (E017)
  - annotation géométrique approximative de `moka_pot` (plastique contre métal), pour chiffrer l'étape C
  - 6 tests sans données de plus (`tests/test_revisee.py`)
- Erreurs faites et corrigées en cours de séance :
  - premier contrôle hors famille trop sévère (diffus d'Ashikhmin et Shirley), recalé sur la boule réelle
  - critère de fuite de la couleur mal posé : sur les scènes en taches, la vérité est corrélée à la couleur
  - premier envoi vers Modal au mauvais chemin (conversion des chemins par Git Bash), vu et refait
  - banc robuste lancé à 3 processus sur ce PC : mémoire épuisée, repris sur GPU
  - premier chemin d'élagage trop lent à 50 000 points, allégé sans changer un seul résultat du banc
- Bilan honnête :
  - en simulation, la chaîne révisée règle cuivre contre or, or contre acier et l'aluminium seul, et passe de 0,19 à
    0,56 d'ARI moyen hors famille
  - elle ne tient pas tous les critères figés : deux scènes de métaux à lobe hors modèle reculent, le matériau
    minoritaire reste rejeté par la règle retenue, quatre scènes hors famille sur neuf seulement ont le bon nombre
  - sur le réel, rien de nouveau ne marche : `rock` juste, les deux sphères et `moka_pot` toujours faux. Le reflet
    net est mieux mesuré, pas encore décidé
  - la rugosité variable (S17) n'est pas commencée
- Incohérences relevées entre la doc et le code, à ne pas trancher seul :
  - la fiche E013 dit les canaux égalisés, `etape_c.py` appliquait l'échelle scalaire. La chaîne révisée égalise
  - le socle ne prévoit que le cluster Vulcan pour le calcul. Les GPU de cette séance sont ceux de Modal
- Reste à faire : voir « Prochaines étapes ».

### 2026-12-12 Chaîne révisée par défaut

- Auteur : xelema, avec un agent. Branche : `exp/E015-revue-et-gpu`. Rien n'est poussé.
- Contrôle du bilan d'E015 à E017 par un second agent : 13 tests passent, les moyennes par famille se recalculent à
  l'identique depuis `runs/E015_bilan/bilan.json`. Non revérifié : les temps sur GPU et le rejeu d'E011 à E013.
- Décision : la chaîne révisée devient la chaîne par défaut (voir « Décisions »). `etape_c` la lance sans option et
  écrit alors dans `runs/E016_reel/`. `--chaine origine` rejoue E013 dans `runs/E013_etape_c/`.
- Question posée : peut-on mélanger les deux chaînes ? Réponse, à partir des chiffres d'E016, sans nouvelle mesure :
  - les coûts robustes et la normale affinée par matériau n'ont que des gains mesurés. Il n'y a rien à reprendre à
    la chaîne d'origine de ce côté
  - tous les reculs viennent du nombre de matériaux. Avec le bon nombre imposé, la révisée donne 0,93 à 1,00 d'ARI
    sur les 22 scènes à plusieurs matériaux de la famille
  - la règle d'origine (gain minimal sur tout l'objet, puis élagage à 1 %) est du même type que la règle A, et son
    élagage retire les petits matériaux par construction. La greffer sur les coûts robustes n'a pas été mesuré
  - combiner les règles A et B ne sépare pas les vrais matériaux des faux. Lecture du tableau d'E016, pas une mesure
    d'une règle combinée :

    | Cas | Nature | Règle A | Règle B |
    |---|---|---|---|
    | 3e matériau de `lego` | vrai | gardé | retiré |
    | Matériau minoritaire (3 %) | vrai | retiré | gardé |
    | Matériau en trop, aluminium seul | faux | retiré | gardé |
    | Matériau en trop, or contre acier à lobe hors modèle | faux | gardé | retiré |

  - conclusion : le blocage est le modèle à un seul lobe par matériau, pas la règle de décision (S20)
- Reste à faire : voir « Prochaines étapes ».

### 2026-12-12 Relecture du tracker et fusion dans la branche de la méthode

- Auteur : xelema, avec un agent. Branches : `exp/E015-revue-et-gpu`, puis `methode/ajustement-physique` et `main`.
- Relecture de ce tracker par un second agent, qui n'avait que les fichiers. Corrections faites :
  - état résumé et glossaire ajoutés en tête, questions rangées, S4 et S7 cochées avec leur renvoi
  - phrases périmées corrigées (P6, Q14, Q15, Q17, Q18), décisions propres à la chaîne d'origine marquées comme
    telles
  - notes ajoutées aux fiches E011 et E013 là où E015 les dément : rugosités « hors de la grille », échelle par
    canal, `rock` seul pris pour une preuve
  - lignes « Métriques » et « Sorties » ajoutées aux fiches E011 à E017, commandes « idem » écrites en entier
  - bibliographie : résumés de la version 1 mis à jour, références des modèles repris dans le code ajoutées
- Erreur trouvée et corrigée dans `matseg/bilan.py` : les fichiers d'essai du chronométrage remplaçaient les mesures
  de `rock` à 5 000 et 20 000 points dans `bilan.json` et `vitesse.png`. Le code porté sur ce PC y était donné à
  6,9 s et 23,9 s au lieu de 5,6 s et 26,5 s. La fiche E017 avait les bons chiffres. Figure refaite.
- Fusions faites en local et sans demande de fusion, à la demande de xelema. C'est un écart à la section 4
  d'`AGENTS.md` :
  - `docs/reponses-encadrants` dans `main` : réponses des encadrants et quota de Vulcan
  - `docs/reponses-encadrants-methode`, `exp/E011-E013-chaine-complete` et `exp/E015-revue-et-gpu` dans
    `methode/ajustement-physique`. Chacune partait de la précédente
  - `main` dans `methode/ajustement-physique`, pour que les renvois au socle (Q13 à Q17, `docs/cluster.md`)
    pointent sur le texte à jour
- Non fait : rien n'est poussé au moment de cette entrée. La bibliographie n'a aucune case cochée.
- Reste à faire : voir « Prochaines étapes ».

### 2026-12-13 Relecture de l'étape C avec xelema, piste des régions

- Auteur : xelema, avec un agent. Branche : `docs/piste-regions`, partie de `methode/ajustement-physique`.
- Lecture du tracker, du code et des sorties de `runs/`. Seul calcul : la relance d'`etape_c` sur les trois objets
  réels, sur ce PC, pour expliquer un écart (plus bas).
- Test des deux sphères vérifié dans les sorties, à la demande de xelema, qui le trouvait louche :
  - les deux sphères sont bien traitées ensemble : 40 000 points, 20 000 par sphère, tous dans le même matériau,
    dans `runs/E013_etape_c/`, `runs/E016_reel/` et `runs/E015_bilan/`
  - le code n'a aucune notion d'objet. La seconde sphère est décalée de 10 000 unités (`etape_c.charger_noms`), donc
    aucune arête du graphe ne relie les deux sphères
  - avec 3 matériaux imposés (`runs/E015_bilan/`, clé `trois`), le matériau le plus fréquent de la boule prend 71 %
    de ses points et 23 % de ceux de la sphère mate
- Constat à retenir : sur le réel, la chaîne n'a encore jamais trouvé 2 matériaux de façon juste. Aucun cas réel ne
  montre qu'elle sait répondre autre chose que 1.
- Écart relevé entre deux sorties, puis expliqué : les fichiers de `runs/E016_reel/` étaient périmés.

  | Objet | Fiche E016 (GPU, 50 000 points, 40 000 pour les sphères) | Anciens fichiers de `runs/E016_reel/` | Relance du 2026-12-13 (ce PC, 20 000 points par objet) |
  |---|---|---|---|
  | `rock`, coût du dernier retrait | 0,006 | 0,045 | 0,006 |
  | Deux sphères, coût du dernier retrait | 0,024 | 0,040 | 0,024 |
  | `moka_pot` | 2 matériaux, ARI de 0,08 | 1 matériau, ARI de 0,00 | 2 matériaux, ARI de 0,10 |

  - Cause : les anciens fichiers dataient du 2026-12-12, de 21 h 11 à 21 h 20, avant le commit `ab267ce` de
    21 h 50. Ils venaient d'un état intermédiaire du code, jamais commité.
  - Ni le nombre de points ni l'appareil ne jouent : la relance sur processeur redonne les chiffres du GPU, à
    l'identique sur les sphères (mêmes 40 000 points).
  - Commandes de la relance, au commit `0624d50`, celles de la fiche E013 sans `--chaine origine` :
    `uv run python -m matseg.etape_c sphere_lambertian sphere_specular --points 20000`, puis `rock_d8` et
    `moka_pot_d8`.
  - Les anciens fichiers sont dans `runs/E016_reel/perime_2026-12-12/`. Les nouveaux les remplacent.
  - Les chiffres de la fiche E016 tiennent donc. Ordre des coûts : `rock` 0,006, sphères 0,024, seuil 0,047,
    `moka_pot` 0,076.
- Baisser le seuil ne suffirait pas pour les sphères (`runs/gpu/E016_gpu/`, fichier du chemin d'élagage) : avec 2
  matériaux imposés, le même matériau prend 62 % de la sphère mate et 83 % de la boule. Avec 4 matériaux, un
  matériau prend 69 % de la boule et aucun point de la sphère mate.
- Annotation de `moka_pot` (`etape_c.annoter_moka`) : deux seuils de coordonnées écrits à la main par un agent, à
  partir de ce qu'on sait d'une cafetière. Ce n'est pas une mesure. Elle reste à relire par un membre du groupe.
- Nouvelle question : S22, décision par région.
- Pistes évoquées, non décidées : un diffus plus riche pour réduire l'erreur de fond (S12), l'encodeur appris pour
  lire les pics rares (étape D).
- Règle de travail changée dans le socle le 2026-12-13, à la demande de xelema : une branche de tâche se fusionne
  dans la branche de sa méthode sans demande de fusion (`AGENTS.md`, section 4). Cette branche est donc fusionnée
  directement dans `methode/ajustement-physique`, puis supprimée. Le changement du socle a été poussé sur `main`
  sans demande de fusion, à sa demande : c'est un écart à la règle, qui en demande toujours une pour `main`.
- Reste à faire : voir « Prochaines étapes ».

### 2026-12-13 Preuve par pics de reflet, par morceaux de surface (E018)

- Auteur : xelema, avec un agent. Branche : `exp/E018-pics-par-region`, partie de `methode/ajustement-physique`.
- Fiche E018 écrite et commitée avant tout calcul sur les intensités (`9ce37eb`) : statistique, règle, constantes
  et critères. Seule chose regardée avant : la couverture géométrique des sphères, sans intensité.
- Code : `matseg/pics.py`, avec `tests/test_pics.py` (scène jouet, sans données). Pas de GPU, quelques secondes par
  objet.
- Résultat : les trois critères figés sont tenus. Deux sphères ensemble en 2 matériaux, 100 % de chaque sphère
  dans le sien. Chaque sphère seule et `rock` en 1 matériau. `moka_pot`, sans réglage : 2 groupes, ARI indicatif
  de 0,64, instable selon le découpage. Détail et réserves dans la fiche.
- Écart à la demande d'origine, décidé par l'agent avant le calcul : la statistique d'un morceau est une part de
  mesures, pas une part de points, parce que la couverture varie d'un facteur 7 entre morceaux. La part de points
  est rapportée à côté.
- Ce qui n'est pas acquis : trois objets seulement, sphères non testées à l'aveugle, aucune frontière de matière
  à l'intérieur d'un objet hors `moka_pot`. La preuve n'est pas branchée sur la chaîne.
- Branche non fusionnée et non poussée : en attente de l'accord de xelema.
- Reste à faire : relecture critique indépendante d'E018, puis voir « Prochaines étapes ».

### 2026-12-13 Descente au point (E019) et soupape de `moka_pot`

- Auteur : xelema, avec un agent. Branche : `exp/E019-descente-au-point`, partie de `exp/E018-pics-par-region`.
- Demande de xelema, venue d'une conversation annexe où un essai exploratoire avait été fait hors dépôt : lancer
  E019, la descente au point à partir des pics d'E018, avec des critères figés.
- Fiche figée avant tout calcul (`40ee0d8`), avec deux prévisions écrites. Code : `matseg/descente.py` et
  `tests/test_descente.py`.
- Choix de l'agent, écrits dans la fiche avant le calcul :
  - un contrôle nouveau, la sphère chimère (les deux sphères réelles réunies, frontière sans arête), parce que
    `moka_pot` avait déjà été vu et que les sphères séparées et `rock` ne montrent que l'absence de régression
  - une seconde variante, la fenêtre glissante, à côté de la coupe de graphe demandée, parce que le calcul
    annonçait l'échec de la coupe sur la boule
  - `lam` selon la densité : 3 × 1,63 mm / espacement médian des points
- Résultat : critères figés non tenus par les deux variantes. Détail dans la fiche E019.
- Annotation de `moka_pot` corrigée à la demande de xelema (`f72a5a0`). Il a repéré sur la pose 41 une petite
  pièce dorée sur le flanc de la base : la soupape de sécurité, sans doute en laiton (déduit de la couleur, non
  mesuré). D'après Q14, deux métaux de couleurs différentes sont deux matériaux : `moka_pot` a donc 3 matériaux,
  dont un minoritaire que les méthodes actuelles ne visent pas (S19).
  - Repérage par l'agent : couleur moyenne de chaque point sur ses mesures valides, 20 000 points. Rapport rouge
    sur bleu au-dessus de 2 pour 79 points groupés (médiane du métal : 1,04), à 8,9 mm au plus du centre
    (−23,0, −49,0, −15,1) mm. Vérifié sur les poses 0 et 41. Seuls 2 autres points de l'objet passent ce seuil.
  - `etape_c.annoter_moka` met « sans avis » les points à moins de 12 mm de ce centre : 161 points sur 20 000.
  - Les ARI rapportés avant ce commit (E016, E018, journal) ont été calculés avec l'ancienne annotation. Effet
    mesuré : 0,002 au plus. E018 passe de 0,636 à 0,635. L'annotation reste approximative et non relue.
  - À signaler au socle : `PROJET.md` (Q12) décrit `moka_pot` comme « métal et plastique noir ».
- Branches `exp/E018-pics-par-region` et `exp/E019-descente-au-point` non fusionnées et non poussées : en attente
  de l'accord de xelema.
- Reste à faire : voir « Prochaines étapes ».

### 2026-12-13 Groupes sans morceaux fixes (E020)

- Auteur : xelema, avec un agent. Branche : `exp/E020-groupes-par-fenetres`, partie de
  `exp/E019-descente-au-point`.
- Choix de xelema après le compte rendu d'E019 : lancer l'essai où les groupes sont estimés à partir des
  fenêtres glissantes.
- Fiche figée avant tout calcul (`c0201ba`), avec ses prévisions. Code : `matseg/groupes.py`,
  `tests/test_groupes.py`. Les fenêtres et le chargement des scènes sont sortis de `matseg/descente.py` en
  fonctions, sans changer les sorties d'E019 (vérifié sur deux scènes).
- Choix de l'agent, écrits dans la fiche avant le calcul : 7 frontières nouvelles sur la sphère chimère, celles
  d'E019 ayant été vues. Une seconde variante, le mélange sur les points, à côté des modes des fenêtres.
- Résultat : critères figés non tenus par les deux variantes, avec un progrès net sur E019. Détail dans la fiche.
- Les trois branches `exp/E018-pics-par-region`, `exp/E019-descente-au-point` et
  `exp/E020-groupes-par-fenetres` s'empilent. Aucune n'est fusionnée ni poussée : en attente de l'accord de
  xelema.
- Reste à faire : voir « Prochaines étapes ». Aucun nouvel essai n'est lancé d'office.

### 2026-12-13 Relecture indépendante d'E018 à E020

- Auteur : un second agent, à la demande de xelema, qui n'avait que le dépôt et les sorties. Branche lue :
  `exp/E020-groupes-par-fenetres`. Il n'a rien modifié. Sa note et ses scripts sont hors dépôt, donc ses chiffres
  non revérifiés ci-dessous ne sont pas reproductibles depuis le dépôt.
- Verdict : code conforme aux fiches, aucun bogue derrière les chiffres clés, pas de fuite de l'objet d'origine,
  ordre fiche, code, résultats respecté. Constantes sans réglage caché : les critères d'E018 tiennent sur des
  plages larges de chacune. Mais le cas d'E018 est facile, et trois défauts graves sont relevés.
- **D1, la statistique.** Le taux se calcule sur toute la bande de 10°, alors que la boule n'a de pics que tout
  près du reflet. Revérifié sur les deux sphères à 20 000 points :

  | Angle au reflet | Boule, pics sur mesures | Sphère mate |
  |---|---|---|
  | moins de 1° | 834 sur 834 | 0 sur 840 |
  | 1 à 1,5° | 1 021 sur 1 061 | 0 sur 1 069 |
  | 1,5 à 2° | 725 sur 1 440 | 0 sur 1 507 |
  | 2 à 3° | 304 sur 4 161 | 0 sur 4 174 |
  | 3 à 4° | 28 sur 5 893 | 0 sur 5 776 |
  | 4 à 6° | 1 sur 16 985 | 0 sur 16 658 |
  | 6 à 10° | 0 sur 53 786 | 0 sur 53 379 |

  - 84 % des mesures de la bande sont à plus de 4° du reflet et ne disent rien. Elles comptent pourtant comme
    « mesure sans pic » dans le coût d'E019 et d'E020.
  - Le 3,4 % de la boule est donc surtout géométrique : il dépend du cône et de la répartition des angles.
  - Sous 1,5° du reflet, l'absence de pic est une preuve aussi forte qu'un pic. La phrase d'E020 « l'absence de
    pic est une preuve faible » ne vaut que pour la bande de 10°. La sur-dispersion du mélange P vient de là.
- **D2, l'albédo.** Un pic demande un excès au moins égal au diffus du point. À vernis égal, un support clair
  demande donc un reflet plus fort, ce qui va contre P1. Simulé par le relecteur sur les mesures de la boule
  (diffus multiplié, excès gardé) : taux de 5,6 % sur un support noir, 2,1 % sur un support blanc, soit un
  facteur 2,6, juste sous le facteur 3 de la règle. Non revérifié.
- **D3, l'annotation de `moka_pot`.** Revérifié à 20 000 points, taux de pics par zone de l'annotation :
  - poignée à plus de 20 mm du métal annoté : 1 518 points, 0,11 %
  - poignée entre 5 et 20 mm du métal : 449 points, 31 %, proche du métal (39 %). Hypothèse du relecteur, non
    vérifiée sur les photos : la pièce de fixation de la poignée, en métal, annotée plastique
  - bouton : 279 points, 1,7 %, un plastique brillant annoté avec la poignée mate
  - conséquence : les ARI de `moka_pot` d'E018 à E020 se lisent avec cette réserve, et l'écart entre la coupe
    (0,89) et la fenêtre (0,70) d'E019 ne classe pas les deux méthodes.
- Autres points : résultat d'E018 sur `moka_pot` minoritaire selon la graine (revérifié, noté dans la fiche), cause
  des 5 points d'E020 (notée dans la fiche), pour un métal la décision dépend du plancher absolu donc de l'échelle
  supposée, angle entre les zones couvertes des sphères de 28,3° et non 26°.
- Recommandation du relecteur : creuser la preuve, mais en la décidant selon l'angle au reflet (mesures à moins
  de 1,5 à 2°, ou un profil de pics par classe d'angle), et lancer d'abord `matseg.pics` tel quel sur `lego_d8`,
  le contrôle le plus dur et le moins cher. Rien de cela n'est lancé.
- À juger par xelema : l'annotation de `moka_pot` (pièce de fixation, bouton), et la suite.

### 2026-12-13 Contrôle de la preuve par pics sur `lego` (E021)

- Auteur : xelema, avec un agent. Branche : `exp/E021-pics-sur-lego`, partie de `exp/E020-groupes-par-fenetres`.
- Choix de xelema après la relecture indépendante : lancer `matseg.pics` tel quel sur `lego_d8`.
- Fiche figée avant tout calcul (`b0fc487`), avec ses prévisions. Code : `matseg/profil.py`,
  `tests/test_profil.py`. Il recompte les pics d'E018 par angle, par diffus et par masque, sans rien décider.
- Résultat : critères non tenus. 2 groupes avec la graine figée, 1 avec les 6 autres découpages. La cause est la
  géométrie d'un flanc, pas la couleur. Et le profil des pics de `lego` selon l'angle est bien plus plat que
  celui de la boule. Détail dans la fiche.
- Les quatre branches `exp/E018` à `exp/E021` s'empilent. Aucune n'est fusionnée ni poussée : en attente de
  l'accord de xelema.
- Reste à faire : voir « Prochaines étapes ». Aucun nouvel essai n'est lancé d'office.

### 2026-12-13 Échange avec xelema sur la suite, après E021

- Auteur : xelema, avec un agent. Branche : `exp/E021-pics-sur-lego`. Aucun calcul.
- Constat partagé : la preuve par pics ne tient proprement que sur les cas faciles (objets d'une seule matière,
  deux sphères séparées). Sur aucun objet réel à plusieurs matières, le résultat n'est stable et vérifiable.
- Avis de l'agent, non contredit par xelema : arrêter le taux de pics comme règle de décision, garder le signal
  près du reflet comme mesure.
- Dit par xelema :
  - le banc de synthèse est la priorité, et il aurait dû être fait plus tôt. E015 à E021 donnent la liste des
    pièges à y mettre
  - le code du banc va dans le socle (`main`), puisqu'il sert toutes les méthodes
  - objectif : une méthode qui marche avant tout, avec une étude honnête, et peut-être un article
  - échéance du BE : 2027-01-26. Cela répond en partie à Q6 du socle, à y porter par une modification du socle
  - palier : une vue ou la surface en 3D, celui qui marche le mieux
  - budget de calcul : inconnu, des encadrants aussi (Q17 du socle). À mesurer plutôt qu'à demander
- Pièges que le banc doit contenir, tirés des expériences : frontière de matière sans arête (E019), matière
  minoritaire de 3 % et de 10 %, bande étroite (E020), faces planes aux angles mal répartis (E021), une matière
  en plusieurs couleurs croisée avec plusieurs matières (scène piège de l'encadrant), reflet net, reflet large et
  mat, normales imparfaites, lissage du d8, saturation, inter-réflexions et ombres (E015, E021).
- Reste à faire : le banc, sur une branche partie de `main`. Aucun nouvel essai sur la preuve par pics.
### 2026-12-13 Revue du banc et du passage à une vue

- Auteur : Codex. Branche : `docs/revue-critique-banc`, depuis `0ca12c4`.
- Lecture du socle, des propositions, des fiches et du code. Inspection des entrées du banc Blender hors dépôt.
  Voir [la revue du banc](revue-critique-banc.md) pour les vérifications reproductibles et les pistes à discuter.
- Aucune décision de méthode. Aucune nouvelle expérience de segmentation. Restent à tester la sélection des
  candidats à une vue, la détection locale des pics et la stabilité quand seule la couleur diffuse change.

### 2026-12-13 Contrôle des pics des rendus de sphères

- Auteur : Codex. Branche : `exp/E018-controle-pics`. Contrôle local des rendus disponibles, voir E022.
- Objectif limité à la visibilité du signal sur les sphères synthétiques, sans modifier la chaîne.
- Les trois contrôles de sphères ont été effectués sur 12 poses. Les deux finitions de la sphère coupée
  donnent des réponses distinctes aux positions testées. À faire : localiser la séparation à l'aveugle et
  mesurer la robustesse à la saturation, au maillage et au bruit des photos.

### 2026-12-13 Segmentation sans frontière ni nombre imposés

- Codex sur `exp/E019-pics-locaux` depuis `155cd9a`. Lecture commune des EXR, deux variantes,
  correction des ombres du support pour tous les concurrents, comparaison à E016, essais de sensibilité.
  Aucun changement de la chaîne par défaut ni du socle.
- Tests locaux sous Python 3.13 avec `MATERIALS_SEG_DATA` désactivée pour pytest uniquement.
  18 tests réussis, un test d'intégration ignoré faute de données MARTINE pour `lego` à la résolution `d8`.
- S18, S19 et S22 progressent sur les rendus (E024). Reste à expliquer le défaut loin du reflet
  sur `s03` et à tester la méthode sur des photos. Les deux questions relatives à une seule vue et
  à la recoloration restent ouvertes.

### 2026-12-13 Fusion des deux lignes d'essais, comparaison sur le banc, E026 à E028

- Auteur : xelema avec un agent. Branche : `exp/E026-comparaison-banc`, partie de `methode/ajustement-physique`.
- Fusion de deux lignes d'essais faites le même jour sans se connaître : les essais locaux de xelema (E018 à E021,
  entre 1 h et 3 h, jamais poussés) et ceux de Mathis avec Codex (`docs/revue-critique-banc`,
  `exp/E018-controle-pics`, `exp/E019-pics-locaux`, entre 15 h 30 et 16 h 15). Les deux reprenaient les numéros
  E018 à E021. Ceux de Mathis deviennent E022 à E025 (décision du jour). Les branches distantes gardent leur nom.
  Aucun fichier de code n'était commun. Les conflits dans `TRACKER.md` et `README.md` gardent les deux textes.
- E026 : toutes les méthodes sur le banc du cluster (`synthetic-cluster`), lu comme MARTINE, mêmes mesures et même
  notation. Le lecteur de MARTINE prend désormais un paramètre `jeu` (`mesures.charger_scene`).
- E027 : une méthode qui réunit les pistes (coûts d'E024 à amplitude libre, coupe et énergie d'E016, propagation
  d'E023, ancres pour le nombre de matériaux). Construite en regardant le banc, figée au commit `ef8fea4` sur
  remarque de xelema : « il ne faut pas sur-apprendre ».
- E028 : E027 figée jugée sur la géométrie dégradée du banc rendu en local et sur le réel. Elle a la meilleure
  mIoU sous géométrie dégradée, mais c'est elle qui perd le plus face au maillage exact (0,19, corrigé par E029).
  Sur le réel, elle sur-segmente toute surface brillante.
- Remarque de xelema, à garder pour la suite : l'objectif n'est pas que ça marche parfaitement sur le banc. Il faut
  penser la chaîne globale et à quoi servent ces mesures. On ajoutera sûrement des mesures, des méthodes et un
  réseau appris. Voir la note sur la chaîne dans « Prochaines étapes ».
- À signaler au socle, sans le modifier ici : le banc ne simule pas l'écrêtage en pleine résolution, cause probable
  de l'écart d'E028. Le code du banc (`feat/banc-synthese`) n'est pas encore sur `main`.
- Reste à faire : voir « Prochaines étapes ».

### 2026-12-13 Tableau de bord et catalogue des méthodes (E029)

- Auteur : xelema avec un agent. Branche : `exp/E026-comparaison-banc`.
- Demande de xelema : des métriques précises pour savoir quelle méthode marche et laquelle est prometteuse, et une
  documentation par méthode, pour qu'un autre agent y cherche des pistes d'amélioration.
- Fait : toutes les méthodes sur le réel avec le lanceur du banc (`matseg/reel.py`), tableau de bord par capacité
  (`matseg/tableau_de_bord.py`, `tableau-de-bord.md`, `tableau-de-bord.json`), catalogue des méthodes avec protocole
  et pistes (`catalogue-des-methodes.md`). E028 corrigée sur la robustesse d'E027.
- Reste à faire : voir « Prochaines étapes » et les pistes du catalogue.

### 2026-12-13 Fusion dans la branche de la méthode

- Auteur : xelema avec un agent. À la demande de xelema, `exp/E026-comparaison-banc` est fusionnée dans
  `methode/ajustement-physique`. Elle contient toutes les branches de tâche du jour : `exp/E018-pics-par-region`,
  `exp/E019-descente-au-point`, `exp/E020-groupes-par-fenetres`, `exp/E021-pics-sur-lego` (locales), et
  `docs/revue-critique-banc`, `exp/E018-controle-pics`, `exp/E019-pics-locaux` (Mathis). Les mentions « non
  fusionnée, en attente de l'accord de xelema » des entrées précédentes sont donc dépassées.
- `feat/banc-synthese` n'est pas fusionnée ici : c'est une branche du socle, à porter dans `main` par une demande de
  fusion relue (`AGENTS.md`).
- Les branches de tâche fusionnées restent à supprimer, après accord, celles de Mathis comprises.

### 2026-12-13 Décision du nombre de matériaux par placebos (E030, E031)

- Auteur : un agent, à la demande de xelema. Branche : `exp/E030-decision-placebo`, partie de
  `methode/ajustement-physique` (`2d1299a`).
- Recherche dans l'état de l'art et note `piste-decision-auto-calibree.md` : un mélange mal spécifié invente des
  composantes (Cai et al. 2021, Miller et Dunson 2019). Proposition : décider le nombre contre l'objet lui-même.
- E030 puis E031, fiches figées et commitées avant chaque calcul. Résultats et réserves dans les fiches. E031 a été
  conçue après un diagnostic d'E030 qui regardait le réel : ses chiffres réels ne sont pas un test à l'aveugle.
- Calcul : dans la VM Linux du PC (Python 3.13, sans PyTorch), sur des copies locales des tables. Le montage du
  dossier de données renvoie parfois des lectures courtes sans erreur : `cp` tronque sans le dire. Les tables ont été
  copiées par un script qui vérifie chaque taille, ou réduites aux 6 000 points tirés (même tirage, mêmes mesures :
  E027 redonne à l'identique ses chiffres d'E029 sur `moka_pot` et les sphères). Ces scripts sont hors dépôt.
- `runs/E026`, `runs/E028_synthetic` et `runs/E029_reel` ont reçu les clés `e030_placebo_6000` et `e031_regions_6000`.
  Le tableau de bord est régénéré. E027 a été relancée sur les sphères et `moka_pot` : mêmes chiffres, temps
  différents.
- Tests : `tests/test_placebo.py`. Toute la suite passe dans la VM, sauf `tests/test_revisee.py`, qui demande PyTorch.
- Reste à faire : la fuite d'albédo des lobes larges (fiche E031, suite 1), relecture par le groupe.

### 2026-12-13 Contrôle par changement de couleur (E032 à E035)

- Auteur : un agent, à la demande de xelema, qui rappelle que la couleur ne doit jamais influer. Branche :
  `exp/E030-decision-placebo`.
- E032 : contrôle sans rendu, sur la géométrie réelle de `lego` et `rock`, mesures simulées hors famille, trois
  colorations au même bruit. E033 à E035 : diffus retiré sans couleur par construction (formes à coefficient libre
  par canal, diffus de Lambert à normale libre par vue, lobe gris, gains des LED estimés sur l'objet). Fiches figées
  avant chaque calcul. E034 et E035 conçues après l'échec de la précédente sur le contrôle.
- Résultat principal : aucune méthode ne tient le contrôle, mais aucune ne suit la couleur. Elles coupent une seule
  matière par la géométrie et basculent avec le bruit. Détail dans les fiches.
- Cache des étiquettes et bilans dans `runs/E032/`. Tests ajoutés dans `tests/test_invariant.py`.
- Question de xelema sur l'entrée d'un encodeur appris, sans rendu Blender : oui. La table des mesures donne, pour
  chaque point, chaque vue et chaque LED, les directions l et v, la normale et les drapeaux (ombre, saturation). Le
  simulateur par point (`hors_famille.simuler`, `etape_b.simuler`) remplace les intensités par une BRDF choisie sur
  cette géométrie réelle, en quelques secondes, comme E032 le fait. On peut ainsi tirer des millions de points
  étiquetés (matières, couleurs, BRDF MERL, bruit, erreurs de LED et de normales) sans aucun rendu. Ce que cette
  simulation ne contient pas : inter-réflexions, intégration sur le pixel, écrêtage en pleine résolution. Ils sont à
  ajouter à la main (normales perturbées dans l'empreinte, saturation simulée avant réduction), ou à garder pour
  quelques rendus Blender de validation.
- Reste à faire : voir « Prochaines étapes », point 000.

### 2026-12-13 Bilan et perspectives

- Auteur : un agent, à la demande de xelema. Branche : `exp/E030-decision-placebo`.
- Méthodes à pics (E018, E020, E023, E024) passées au contrôle de couleur : E018 le tient seule (fiche E032).
- Bilan écrit dans `etat-et-perspectives.md` : état des méthodes, leçons, usage du modèle 3D, problèmes ouverts,
  perspectives (court terme, encodeur appris, long terme), calendrier proposé jusqu'au 2027-01-26, décisions à
  prendre, reproduction des calculs. README, catalogue et en-tête du suivi y renvoient.
- Scripts de copie fiable des tables ajoutés dans `outils/`.
- À signaler au socle, sans le modifier depuis cette branche : rendre le contrôle de couleur obligatoire dans la
  section « Évaluation », porter l'échéance du 2027-01-26 dans Q6.
- Branche poussée le 2026-12-13 par xelema (le push est bloqué depuis la VM), puis fusionnée dans
  `methode/ajustement-physique` à sa demande, sans demande de fusion (`AGENTS.md`, section 4). La branche de tâche
  reste à supprimer, sur le dépôt distant aussi, une fois la fusion poussée.

### 2026-12-13 Contrôle du bruit et de la géométrie

- Un agent à la demande de Mathis, branche `exp/E036-controle-geometrie-bruit`. Reprise depuis la branche
  de méthode à jour, qui contient les essais de Mathis renumérotés E022 à E025 et les travaux jusqu'à E035.
- E036 ajoute un témoin géométrique et un second tirage de bruit au contrôle. Les archives brutes du banc sont
  présentes sur ce poste, les tables MARTINE ne le sont pas. Reste à reprendre le protocole sur les tables réelles.

### 2026-12-14 Résultats des contrôles et limites de la propagation

- Même séance, un agent à la demande de Mathis, `exp/E036-controle-geometrie-bruit`. E036, E037 et E038 ont
  chacune leur protocole commité avant leur calcul. Les deux dernières sont exploratoires. Les commandes,
  résultats et réserves sont dans les fiches. Le tableau de bord des trois jeux ne contient pas ces contrôles.
- Données. Les archives EXR ont servi à obtenir les observations utilisables. Les intensités de ce contrôle
  sont simulées, y compris pour `s05_rock`. Les tests sur le vrai `rock_d8` et sur `lego_d8` restent à faire.
- Vérification sur Windows dans l'environnement du projet. Avec la racine du banc seule, le test sur les photos
  de `lego` échoue faute de `sfm.json`. Sans `MATERIALS_SEG_DATA`, `.venv\Scripts\python.exe -m pytest -q -rs`
  donne 50 tests réussis, celui sur les photos ignoré. Les bilans relus depuis les étiquettes d'E036 et E037
  sont identiques aux originaux. Sur une scène jouet à 64 points, 8 vues et 30 LED, les six simulations d'E032
  avec le code modifié redonnent les mêmes intensités bit à bit qu'au commit `6d2c249`.
- E039 isole les changements d'E037. Le gain sur le plastique unique vient du retrait du doublement du
  diffus. Reste à le vérifier sur le réel, où le seuil absolu dépend de la calibration.

### 2026-12-14 Transfert sur MARTINE

- Un agent à la demande de Mathis, sur `exp/E036-controle-geometrie-bruit`. Reprise à `18e5878`.
  Les sept archives utiles ont été téléchargées hors dépôt depuis Harvard Dataverse. Tailles et empreintes
  MD5 conformes à l'API, 6 103 080 960 octets. Les trois tables sont construites. Les photos de `lego`
  permettent désormais d'exécuter le test de calibration. Les 53 tests passent avec `MATERIALS_SEG_DATA` défini.
- E040 évalue des prédictions sur les photos. E041 change les intensités sur la même géométrie.
  Les résultats sont séparés du tableau de bord historique pour conserver le protocole d'E029.
  Les 48 scores d'E040 recalculés depuis les prédictions correspondent aux fichiers enregistrés.
  Reste à étudier les points mal couverts de `lego` et à faire relire l'annotation de la cafetière.

### 2026-12-14 Pics pour le nombre, frontière adaptative, combinaison avec E016

- Un agent à la demande de xelema, branche `exp/E042-pics-et-frontieres`, partie de `exp/E036-controle-geometrie-bruit`
  (`c591d7e`). E042 et E043, fiches figées et commitées avant leurs calculs (`ad66e36`, `0aeba41`). E043 a été conçue
  après lecture de `s04` dans B1, puis testée sur le banc Blender et les photos, non vus.
- Recherche : la propagation et séparation de [Polzehl et Spokoiny 2006](https://doi.org/10.1007/s00440-005-0464-1)
  estime un paramètre constant par morceaux, cas de Poisson compris, avec un seuil qui suit la quantité de preuve.
  C'est ce qui manquait à la coupe de graphe d'E019. Constantes de l'article, sans réglage. Ajouts propres : la
  frontière courbe du contrôle (`deux_matieres_courbe`) et le diagnostic des erreurs aux points exposés ou non.
- Résultats dans les fiches. La descente adaptative divise par 2 à 6 les erreurs aux points exposés et passe de 4 à
  11 cas réussis sur 16 au contrôle étendu, sans fausse séparation. Elle recule sur `moka_pot` à 20 000 points. La
  combinaison E043 est la meilleure sur le banc Blender (mIoU 0,781 contre 0,706) mais échoue sur `moka_pot`.
  Rien n'entre dans la chaîne.
- Calcul dans la VM Linux du PC de xelema (4 cœurs, 6 Go), PyTorch 2.15 pour processeur. Le montage du dossier de
  données renvoie des lectures courtes et des erreurs de bus : tables réduites sur le disque local par
  `outils/reduire_table.py`, généralisé à toutes les colonnes et à l'API publique de NumPy 2.5. E016 prend de 50 à
  140 s par prédiction à 6 000 points. Le PC s'est mis deux fois en veille pendant les calculs.
- Tests : `tests/test_pics_adaptatifs.py`. Toute la suite passe dans la VM sauf `tests/test_revisee.py` : écart
  relatif de 3e-4 entre PyTorch et NumPy sur une colonne de `gris`, avec PyTorch 2.15 sous Linux. Non lié à E042,
  à vérifier sur le PC Windows.
- Reste : borner la descente par l'exposition réunie (densité), comprendre l'échec d'E016 sur `moka_pot`, le nombre de
  matériaux sur `s03`, `s06a` et `s07`, et l'hybride sur `s00_ensemble` (mémoire).

### 2026-12-14 Stratégie après E042 et E043, contours et modèle appris

- Un agent à la demande de xelema, sur `exp/E044-frontiere-par-contours`. Échange sur la suite, résumé ici.
- Limites mises en évidence : les points jamais exposés au reflet (jusqu'à 36 % de la surface), les couples de
  matériaux que ce dôme ne sépare peut-être pas (S15, test MERL à faire), le nombre de matériaux sur `s03`, `s06a`
  et `s07`, et un seul objet réel annoté.
- Contours : xelema retient l'idée de trancher par la couleur ou l'arête, seulement en cas de vrai doute et avec un
  poids qui suit ce doute (décision du jour, S24, note `piste-frontiere-par-contours.md`, fiche E044 avant calcul).
- Modèle appris : ajouter des statistiques de pics ou de lobes faites à la main n'est plus prometteur. Ce qui sert
  à un modèle appris : la table des mesures par point (son entrée), le simulateur par point sur géométrie réelle
  (ses données), les contrôles (son juge), la descente d'E042 et la décision du nombre contre des placebos (E030)
  pour regrouper ses signatures. Proposition, non décidée : un petit encodeur d'ensemble par point, entraîné de zéro
  par contraste sur le simulateur rendu plus réaliste (BRDF MERL, métaux colorés, saturation, erreurs de normales,
  dispositifs tirés au hasard), puis adapté au réel sans étiquette en demandant la même signature aux deux moitiés des
  poses d'un point. Fine-tuner un gros modèle d'image (SAM, DINOv2) pour décider du matériau est déconseillé : pas de
  données multi-éclairage annotées, et ces modèles apprennent la couleur. Ils pourraient servir plus tard à affiner
  une frontière au pixel.
- Reste : coder E044 et ses deux scènes, puis le calcul. Annoter un objet réel neuf.

### 2026-12-14 Lecture de DyNSR en vue de l'intégration

- Auteur : un agent, à la demande de xelema. Branche : `docs/pistes-dynsr`, partie de `methode/ajustement-physique`.
- Lu le code de DyNSR et son article, tous deux hors dépôt (copie de relecture confidentielle, rien n'en est
  recopié ici). Question : quelles idées en tirer pour qu'une segmentation des matériaux améliore DyNSR, sans
  refaire DyNSR.
- Six pistes proposées, relues par un second agent qui a vérifié chacune dans le code et l'article. Gardées et
  reformulées dans S23 : paramètres du reflet partagés par matériau sous forme d'a priori hiérarchique, support des
  étiquettes, budget d'une image par vue, mesure du gain. Deux pistes écartées (S23, dernier point).
- Écarts relevés entre le code et l'article : les configurations fournies n'utilisent pas le BRDF analytique de
  l'article, et le F0 appris par point reste actif par défaut alors que le commentaire du code conseille de le fixer.
  À signaler aux encadrants avant de partir de ce code.
- Reste : tester une méthode de segmentation sur 1 LED par pose (prochaines étapes, point 10).

### 2026-12-14 Reprise du protocole E044 sur la méthode à jour

- Un agent à la demande de Mathis, branche `exp/E044-controle-aretes`, partie de `a506aa7`.
  Intégration de la suite E036 à E044 jusqu'à `894853b`. Les deux branches avaient ouvert une question S23.
  S23 reste celle de la méthode sur DyNSR. La question sur les contours devient S24.
- Le test de concordance PyTorch et NumPy échoue aussi sous Linux sur ce poste avant modification.
  Dans la scène de `test_portage_pytorch_donne_les_memes_couts`, seuls les produits n·h diffèrent
  (20 982 sur 180 000, écart maximal 1,19 × 10⁻⁷). Le calcul explicite de la norme de l + v par
  somme de carrés dans `calcul.angles` ramène cet écart à zéro ici. Le test des coûts garde ses
  tolérances. Vérification sur processeur sous Linux, sans vérification sur GPU.
- Coupe pondérée, variantes géométriques, scènes et lanceur de la fiche E044. Reste à mesurer les effets sur
  les données disponibles. Aucun changement de chaîne par défaut.
- Préparation des tables du réel. Sur la cafetière, les écritures dispersées par pose dans toutes les
  colonnes sur disque ralentissent la machine. Pour les tables suivantes, `mesures.rassembler` écrit
  chaque pose à la suite et remet les mesures dans l'ordre des points une fois par colonne. Le format
  ne change pas. Deux tests vérifient l'égalité avec le résultat en mémoire sur une scène jouet
  et la permutation d'une colonne par tranches. Aucun gain de temps chiffré sur un même objet.
- Pour la descente E042 à 20 000 points, filtrer les normales opposées dans les mêmes lots que
  les distances évite de matérialiser 50 millions de vecteurs en une seule fois. Test de comparaison
  exacte des indices et distances avec le calcul global.
- E044 sur les photos de la cafetière. Les arêtes provoquent aux deux densités le retour à la base
  prévu par le contrôle des régions sans appui. Fiche E045 ouverte pour mesurer ce que les points
  douteux permettent encore de corriger.
- E045 montre que les erreurs se concentrent sur des points dits sûrs, dont une zone en plein
  corps de la cafetière. Le test suivant croise la densité et le plafond du nombre de voisins (E046).
- Porter la borne de 2 500 à 8 333 voisins à 20 000 points ne change que trois étiquettes sur
  la cafetière. E047 isole le rôle des taux des groupes dans la décision finale.
- Même constat en échangeant les taux. Le recul persiste sur les points communs. Vérification finale
  avec les données MARTINE disponibles, `.venv/bin/python -m pytest -q -rs`, 75 tests réussis sous Linux.
  Les sorties, les données et l'environnement Python restent hors du suivi Git. Suite proposée dans S25.

### 2026-12-14 Relecture et transmission de la piste des pics

- Un agent à la demande de Mathis, branche `docs/bilan-pics-et-suite`, sur les résultats de `e747087`.
  [Note pour le groupe et ses agents](bilan-pics-et-suite.md). Comparaison des fiches E042 et E043,
  relecture des 396 scores d'E044, des plafonds d'E045 et des cartes de la cafetière d'E046 et E047.
  Le banc Blender n'a pas été relancé. Aucune modification de la chaîne.
- Précision sur E047. L'identité du masque d'exposition brute ne garantit pas celle des expositions
  corrigées. Les valeurs enregistrées de `R` diffèrent sur les 4 846 points exposés communs.
  Comparaison exacte, sans seuil de taille d'effet. Voici la vérification sur les sorties existantes.

  ```bash
  .venv/bin/python - <<'PY'
  import numpy as np
  a, b = [np.load(f"runs/E047/{n}.npz") for n in (6000, 20000)]
  positions = {tuple(p): j for j, p in enumerate(b["points"])}
  i = [positions[tuple(p)] for p in a["points"]]
  assert len(set(i)) == 6000 and np.array_equal(a["K"], b["K"][i])
  with np.load("runs/E044/reel/moka_pot_d8/6000/cartes.npz") as f:
      assert np.array_equal(f["points"], a["points"])
      ecart = a["R"] != b["R"][i]
      assert np.array_equal(ecart, f["expose"])
      print(ecart.sum())
  PY
  ```

- Reste à isoler l'effet du profil angulaire en S25. Le choix entre enrichir les mesures physiques
  et entraîner un encodeur reste ouvert. Aucune répartition du temps de calcul n'est actée.

### 2026-12-14 Audit et sonde d'apprentissage

- Codex pour Mathis, branche `exp/E049-couverture-entrainement` depuis la méthode à jour. Lu E048
  (`ac575f9`) et la proposition de préannotations (`614c9a4`) séparément, sans fusion.
  Inventaire local, couverture, essai supervisé et [avis sur les pistes](diagnostic-entrainement.md).
  À suivre, test par voisinage avec recoloration et géométries réservées. S25 reste ouvert.
- Avec Python 3.13 et PyTorch 2.15 CPU sous Windows, sur 75 tests, le test de parité de
  `tests/test_revisee.py` échouait. Sur sa scène, 45 136 valeurs de n·h sur 180 000 différaient
  de NumPy, écart maximal 1,19 × 10⁻⁷. Sommes de carrés identiques, racines différentes.
  Remplacer en mémoire les trois cosinus par ceux de NumPy faisait passer le test. Dans
  `matseg/calcul.py`, seule la racine de la somme est maintenant calculée en double avant retour
  en simple précision. Tolérances inchangées. Avec les deux contrôles de la sonde,
  `.venv/Scripts/python.exe -m pytest -q -rs` donne 77 réussites avec les données. GPU non testé.
  La sonde utilise les angles de NumPy. Aucun score historique de segmentation recalculé.

### 2026-12-14 Encodeur avec contexte spatial

- Codex pour Mathis, branche `exp/E051-encodeur-spatial` dérivée de la branche E049 à `acd3ab9`
  pour conserver la sonde, les contrôles et la correction numérique. E051 puis E052 sur CPU.
  Résultats, limites et reproduction dans [la note](encodeur-spatial.md). Préparation de E053.
  La chaîne de segmentation par défaut n'est pas modifiée.
- Sur Windows, `.venv/Scripts/python.exe -m pytest -q -rs` avec la racine des données donne 84 réussites.
  Sept tests sur le nouveau code, dont l'ordre des LED et des voisins, les masques, la correction
  des gains, le diffus idéal et la relecture des poids. Suite, vérifier les gains sur de vraies images,
  réduire le lissage des îlots et tester le chemin CUDA.

### 2026-12-14 Segmentation d'un objet inconnu

- Codex pour Mathis, branche `exp/E054-E056-segmentation-ouverte` depuis `f67a72e` pour poursuivre
  les contrôles de E051. E054 à E056d, [rapport et guide](segmentation-ouverte.md).
  Génération continue, apprentissage sur CPU, dix tables Blender construites, comparaison sur
  trois tables MARTINE et objet inédit. Exports dans `runs/E056`. Le code ne change pas la chaîne E016.
- Calcul du gradient en BF16 sur CPU pour les deux Transformers. À `d21d221`, avec
  `MATERIALS_SEG_DATA` défini, `.venv/Scripts/python.exe -m pytest -q -rs` donne 93 réussites.
  Contrôle de syntaxe par `bash -n outils/entrainer_e055.slurm`. Ni CUDA ni SLURM exécutés.
  Suite, mesurer sur Vulcan, tester un objet réel neuf et vérifier les modes de s06a.

- 2026-12-14, Codex pour Mathis, branche `exp/E054-E056-segmentation-ouverte`.
  [Guide Vulcan](segmentation-ouverte.md#vulcan-entraînement-avec-reprise) et lecture des métriques
  avec `python3 outils/suivi_e055.py moyen`. Vérifié sur CPU, le moyen retrouve les mêmes poids,
  état AdamW et meilleure marge après reprise au pas 1 sur 3, avec 8 paires par pas. 94 tests passent.
  Reste à soumettre sur Vulcan, relever le débit et valider sur les objets E056.

- 2026-12-14, Codex pour Mathis, branche `exp/E054-E056-segmentation-ouverte`.
  Vérification de l'entraînement E055 rapatrié et exécution des quatre contrôles E056e.
  24 partitions vérifiées. Courbes, vues et CSV locaux dans `runs/E056/bilan-medium`.
  Le lanceur PowerShell reprend les commandes exécutées. Plan de calcul et protection des
  résultats existants vérifiés. Suite, vérifier la sensibilité à la couverture du reflet.

### 2026-12-14 Données partagées branchées sur la méthode

- Claude à la demande de xelema, branche `feat/donnees-hf` partie de `methode/ajustement-physique`.
- `matseg/sources.py` appelle le paquet commun `donnees` (pris sur le commit `478720e` de `feat/donnees-partagees`,
  demande de fusion #3 vers `main`). `charger_scene`, le banc (`banc_cluster`), les sphères et `reel` téléchargent ce
  qui manque. Les `scores.json` notent la révision demandée (`MATSEG_HF_REVISION`) et la source de chaque élément.
- Constat avant de choisir le nom du banc : sur le disque de xelema, `synthetic/` et `synthetic-cluster/` sont deux
  rendus différents (3 195 fichiers sur 3 203 diffèrent sur `s00_sphere_brillante`, contrôle arrêté après trois
  scènes). Le dépôt a été publié depuis `synthetic-cluster/` (`docs/donnees-partagees.md`), qui reste donc le banc
  par défaut. Le dossier `synthetic/` (variantes s08, rendus à 4096 échantillons) n'est pas sur le dépôt.
- `matseg.reel` note `moka_pot` avec ses labels relus (3 matières : aluminium, plastique noir, laiton) au lieu de
  l'annotation géométrique à 2 matières. Les autres scripts qui appellent `etape_c.annoter_moka` (`bilan`,
  `descente`, `etape_c`, `lobes`, `pics`) ne changent pas, pour ne pas déplacer les comparaisons d'E042 à E047.
- Tests : 78 dont 2 échecs. `test_revisee::test_portage_pytorch_donne_les_memes_couts` échoue aussi sur
  `methode/ajustement-physique` sans ces changements (écart relatif de l'ordre de 1e-5 entre NumPy et PyTorch). Le second,
  `test_transfert_pics`, venait de ce changement et est corrigé.
- Vérification dans E057 : aucune prédiction ne change, ni sur le banc lu depuis une racine vide, ni sur la
  cafetière. Seuls les scores de la cafetière dans `reel` changent, avec trois matières au lieu de deux.

### 2026-12-14 Paquet des données reçu de main

- Claude à la demande de xelema, branche `chore/donnees-locales`. La demande de fusion #3 (paquet `donnees`, doc
  commune, décisions du socle du 2026-12-14) est fusionnée dans `main` sans relecture d'un autre membre du groupe,
  à la demande de xelema. `main` est fusionnée ici, et `pyproject.toml` prend `donnees` dans `../donnees` au lieu du
  commit `478720e`. Tests : 77 passent, seul `test_revisee` échoue, comme avant.

### 2026-12-14 Labels relus pour toutes les méthodes sur le réel (E058)

- Claude à la demande de xelema, branche `exp/E058-labels-relus` partie de `methode/ajustement-physique`, qui a
  reçu en cours de route la fusion du paquet `donnees` pris dans `../donnees`.
- Toutes les méthodes d'E029 renotées sur `moka_pot` contre les labels relus (E058). Nouveau module
  `matseg.verites_moka`, qui note les mêmes étiquettes contre trois vérités. `sneakers_d4` devient un cas de
  `matseg.reel` (7 cas par défaut).
- Constat signalé : `transfert_pics.reference` passe par `reel.verite`, donc par les labels en 3 matières depuis
  `715232e`. Relancer `bilan_contours` sur la cafetière ne referait plus E044 à E047, et `plafond_contours`
  s'arrêterait. Proposition de bascule en Q19, à décider en groupe. Aucun de ces scripts n'est changé.
- Reste : la décision de Q19, puis la bascule des scripts sur une fiche nouvelle.

### 2026-12-14 Séparabilité théorique sous le dôme (E048)

- Un agent à la demande d'un membre du groupe, branche `claude/nice-rubin-85w6gs`, partie de
  `docs/bilan-pics-et-suite` (`6fe8e8d`). Demande : choisir et lancer un travail qui n'existait pas encore, sans
  entraînement, sur un processeur modeste.
- Choix : une borne de séparabilité par simulation, parce qu'elle répond à Q15 (laissée aux méthodes par le
  socle), touche S15 et P8, et sert de référence à toutes les méthodes de la famille, encodeur appris compris.
  MERL n'était pas joignable depuis la machine, les données de MARTINE non plus : tout est simulé.
- Commencé sous le numéro E045 à partir de `methode/ajustement-physique`, puis renuméroté E048 et reporté sur la
  branche de Mathis, la plus à jour, après lecture de `bilan-pics-et-suite.md`. Pas de recouvrement de fond avec
  S25 : E048 ne touche ni la chaîne ni les données réelles.
- Résultat principal : l'erreur de modèle limite la séparation, pas le bruit, et d'abord l'erreur de normale. La
  moitié basse d'une sphère n'est jamais exposée au reflet sous ce dôme. Détails et réserves dans la fiche E048.
- Aucun changement de chaîne. Branche poussée ensuite par un membre du groupe.

### 2026-12-15 Vérité de la cafetière basculée sur les labels relus (Q19)

- Claude à la demande de xelema, branche `feat/verite-moka` partie de `methode/ajustement-physique`.
- xelema retient `labels_2` (Q19). `etape_c.verite_moka(points, reference)` donne les trois vérités. `bilan`,
  `descente`, `etape_c`, `lobes`, `pics` et `transfert_pics.reference` l'appellent à la place d'`annoter_moka`.
  `etape_c`, `lobes`, `pics`, `descente`, `groupes`, `transfert_pics` et `bilan_contours` ont l'option
  `--verite {labels_2,labels_3,geometrique}`. Les sorties d'`etape_c`, `lobes`, `pics` et `bilan` notent la vérité
  utilisée (`verite_moka`). `annoter_moka` reste, sans changement, pour rejouer.
- `reel` ajoute la clé `labels_2` aux scores de la cafetière. `verites_moka` passe par `verite_moka`.
- Vérifié : `verites_moka` redonne `verites.json` à l'octet près. `reel moka_pot_d8 --methodes e016_6000` redonne
  0,3314 en 3 matières et 0,4982 en `labels_2`, les chiffres d'E058. `transfert_pics.reference` rend bien les trois
  vérités selon `--verite`. Nouveau test `tests/test_verite_moka.py`. Tests : 79 passent, seul `test_revisee`
  échoue, comme avant.
- Les cartes déjà écrites d'E040 et d'E044 à E047 gardent l'annotation géométrique. Pour les refaire à l'identique,
  ajouter `--verite geometrique`.

### 2026-12-15 Vérité de la cafetière : les trois matières relues par défaut

- Claude à la demande de xelema, branche `feat/verite-moka-3` partie de `methode/ajustement-physique`. xelema
  remplace `labels_2` par `labels_3` comme vérité par défaut (Q19). `labels_2` n'était que `labels_3` avec le laiton
  passé sans avis, une ligne de code, pas une autre annotation.
- `etape_c.VERITE_MOKA` vaut `labels_3`. `par_annotation` compte aussi le laiton, `zones_moka` a une zone `laiton`,
  la clé `ari_annotation_plastique_metal` devient `ari_verite`. `plafond_contours` reste binaire par construction et
  écarte les points du laiton. `reel` garde la clé `labels_2`, proche de la convention binaire d'E029 à E047.
- Vérifié : `verites_moka` redonne `verites.json` à l'octet près, `transfert_pics.reference` rend les 3 matières par
  défaut, le plafond tourne sur une vérité en 3 matières. Tests : 79 passent, seul `test_revisee` échoue.
- Chiffres de la cafetière contre cette vérité : colonne `labels_3` d'E058. Aucune méthode ne sépare le laiton, ce
  qui borne la mIoU à 2/3 pour une méthode à 2 groupes. Rapporter l'ARI à côté.

### 2026-12-15 E048 reçue dans la branche de la méthode

- Claude à la demande de xelema, branche `exp/E048-separabilite` partie de `methode/ajustement-physique`
  (`ead8658`). Les deux commits de `claude/nice-rubin-85w6gs` y sont repris avec des messages sans mention
  d'outil, puis la branche est fusionnée dans `methode/ajustement-physique`. `claude/nice-rubin-85w6gs` est
  supprimée.
- Le numéro E048 était libre sur la branche de la méthode et sur `exp/E054-E056-segmentation-ouverte`.
- Seul conflit : l'entrée de journal d'E048, ajoutée au même endroit que celles du 2026-12-14 et du
  2026-12-15. Toutes sont gardées.
- `tests/test_separabilite.py` passe sur la pointe de la branche de la méthode (2 tests). Suite complète : 80
  passent, seul `test_revisee` échoue, comme avant. E048 ne touche ni la chaîne ni la vérité de la cafetière,
  ses chiffres ne changent pas.

### 2026-12-15 Reprise de la segmentation ouverte

- Codex pour Mathis, branche `exp/E059-couverture-reflet` depuis `0addc31`.
  Fusion du travail E049 à E056e (`f854af1`) avec E057 et E058. Conflits du README et du
  suivi résolus en gardant les deux historiques. Le code E056 conserve pour le moment
  la référence géométrique de la cafetière. L'aligner sur Q19 avant de renoter.
- Notation, planche et lanceur E056 alignés sur Q19, 13 tests ciblés passent. Les faces
  du banc sont désormais contrôlées par les coordonnées des points. Les deux scènes
  supplémentaires et les labels de version 1 ont été récupérés au commit de données
  `36c5aa96049e3c9cc8c260689b9d8c5b474979a5` (`labels-v3`).
- E059 à E059c réalisées sur CPU avec les poids existants. Contrôles de couverture, de couleur
  et de saturation, [résultats](segmentation-ouverte.md#couverture-du-reflet-e059) et planche.
  Les scripts refusent un bilan incomplet. Nouvelle exécution des trois calculs de partitions
  dans `runs/E059/verification` à partir des mêmes archives. Les 530 tableaux des fichiers NPZ
  et les trois bilans JSON concordent exactement. Le contrôle de couleur a été exécuté une fois.
  `.venv\Scripts\python.exe -m pytest -q -rs` donne 106 tests réussis. Le lanceur PowerShell
  est vérifié avec `-WhatIf -Verite geometrique`. Suite, séparer les deux effets en S27.

### 2026-12-15 Origine des erreurs de regroupement

- Codex pour Mathis, branche `exp/E060-signatures-centres` partie de `f91e33a`.
  Le groupe a achevé E057 et E058 sur la branche de méthode. Reprise de S27 avec les
  poids E055 moyen, sans nouvel entraînement. Les observations et le regroupement ont
  été croisés dans E060. La préparation des entrées réservées est séparée de la notation.
  E061 et E061b testent une correction du regroupement et de la propagation. Les labels
  de la chaussure et les photos d4 ont été téléchargés par le paquet commun, révision
  `labels-v3`, commit de données `36c5aa96049e3c9cc8c260689b9d8c5b474979a5`.
- Sélection de la variante sur le développement, puis vérifications E061e et E062 à
  E062d sans réajustement. [Bilan et limites](signatures-et-regroupement.md). Suite en S28.
  À `85cc778`, la commande d'export E061 reproduit les points et les partitions du bol
  et de la chaussure. La figure est dans `runs/E061/comparaison.png`.

  ```powershell
  .venv\Scripts\python.exe -u -m matseg.partition_ouverte "$env:MATERIALS_SEG_DATA/derived/mesures/synthetic-cluster/s07_bol_d8_6000" "$env:MATERIALS_SEG_DATA/derived/mesures/sneakers_d4_50000" --e061 --sortie runs/E061/controle_cli
  .venv\Scripts\python.exe -u -m matseg.noter_ouverte --predictions runs/E061/controle_cli --partitions-seules
  .venv\Scripts\python.exe -m matseg.planche_s27
  ```

- `03e9daa`, `.venv\Scripts\python.exe -m pytest -q -rs` donne 118 tests réussis.
  Nouvelle exécution des deux premières commandes en remplaçant `controle_cli` par
  `controle_final`. Les neuf tableaux de chaque export sont identiques aux précédents.
  Points et groupes reproduisent exactement les prédictions d'E061d et E061e.

### 2026-12-15 Stabilité des signatures entre vues

- Codex pour Mathis sur `exp/E063-stabilite-vues`. Branche de méthode à jour au départ.
  S28 poursuit E062d sur les quatre tables réelles disponibles. Révision `labels-v3`.
- Développement sur les quatre objets de S27, première vérification E065 puis trois
  tirages disjoints après gel d'E066. Vérification des raccourcis spatiaux et de couverture
  en E067. [Résultats et limites](stabilite-entre-vues.md). Suite en S29.
- Export avec le code de `3dcad44`. Les indices, points et étiquettes des quatre sorties
  correspondent exactement aux partitions E066. Relecture des quatre PLY par trimesh,
  mêmes sommets et nombre de couleurs égal au nombre de groupes. La planche de comparaison
  est produite par `.venv\Scripts\python.exe -m matseg.planche_s28` (`ee37d6f`)
  sous `runs/E066/comparaison.png`.

  ```powershell
  .venv\Scripts\python.exe -u -m matseg.partition_s28 ../../derived/mesures/moka_pot_d8_50000 ../../derived/mesures/sneakers_d4_50000 --confirmation --sortie runs/E066/export
  .venv\Scripts\python.exe -u -m matseg.partition_s28 ../../derived/mesures/moka_pot_d8_50000 ../../derived/mesures/sneakers_d4_50000 --points 20000 --confirmation --sortie runs/E066/export_20k
  ```

- `e4347d3`, `.venv\Scripts\python.exe -m pytest -q -rs` donne 131 tests réussis.

### 2026-12-15 Revue des essais et de la référence de la chaussure

- Codex pour Mathis, branche `docs/revue-e067-martine` depuis `91f1881`. Lecture complémentaire
  de la branche de méthode à `86e4452` pour E048 et Q19, sans fusion.
- Le groupe signale l'incertitude de sa segmentation manuelle de la chaussure. Relecture de
  la V4, des scripts et des bilans, vérification des scores archivés et de la taille minimale
  des groupes. [Revue et plan proposé](revue-e067-martine.md). Aucun changement de méthode,
  d'annotation ou de protocole partagé. Le rôle des objets supplémentaires reste à valider.

### 2026-12-15 Contrôles de S29

- Codex pour Mathis, branche `exp/E068-controles-s29` depuis `86e4452` et la revue `4e1fb12`.
  Réunion des historiques à `f6d8e52`. Mise à jour du test de notation ouverte pour Q19.
  Mathis demande de poursuivre le plan de la revue. Réserver `plate` et `straw_hat` en d8,
  exclus des calculs de développement. Aucune notation sur leur version 0.
- `noter_ouverte` reconnaît les deux noms en d8, exige une référence relue et refuse un
  chapeau où le tirage ne permet pas de mesurer la distinction prévue. Tests sur données
  factices uniquement. Ne pas ajouter ces objets par défaut au lanceur historique `reel`.
  L'accord indépendant des annotateurs reste nécessaire pour interpréter les futurs scores.
- E068 à E075. Les fiches ci-dessous distinguent protocoles initiaux et diagnostics
  ajoutés après les premiers résultats. Lecture séparée des deux pièces en plastique de
  la cafetière en reprenant les limites géométriques d'E016, sans modifier la référence
  à trois matières. Les 150 tests passent après ajout des contrôles de partage, de pièces
  et du nombre d'appuis de laiton. Les tableaux contiennent 400 lignes de scores, 736
  accords et 72 relevés par région. Voir le [bilan S29](controles-s29.md) pour les limites,
  les commandes et les propositions à discuter.

### 2026-12-15. Plan S30, idées de Mathis

- Codex pour Mathis, branche `docs/idees-mathis-s30` depuis le bilan `05848eb`.
  Mathis propose la sursegmentation par couleur suivie d'une fusion par matériau et
  l'analyse fréquentielle des textures. [Plan détaillé](plan-s30-idees-mathis.md).
- Mathis précise que l'albédo est libre d'usage. La [proposition de correction du socle](https://github.com/mathismagron/materials-segmentation/blob/b123a73b0f1f259ae4ac1bc35396045ede47027f/PROJET.md)
  est sur `docs/albedo-mathis`. La formulation de P1 dans cette branche de méthode
  est antérieure à la correction. Aucune expérience lancée, aucun changement de code.

### 2026-12-15. Note JEPA et éclairages

- Codex pour Mathis, branche `docs/idees-mathis-s30`. Le fichier `jepa.py` du
  [dépôt signalé](https://github.com/geohot0199/JEPA) est identique à celui
  [des auteurs](https://github.com/zju3dv/INTACT-JEPA) lors de la consultation.
  INTACT prédit des actions. Chez nous, les directions des LED sont déjà connues.
- Piste à discuter, sans essai ni changement des priorités S30. Reprendre la
  [proposition I-JEPA](diagnostic-entrainement.md) avec E055. Masquer un secteur
  angulaire avant l'ajustement du diffus dans `matseg/materiaux_continus.py` pour
  que les mesures cachées ne contribuent pas au profil visible. Prédire la représentation
  des bandes observées dans ce secteur. Distinguer une bande cachée d'une bande sans mesure.
- Comparer E055 seul, la prédiction du résidu et celle de la représentation à données,
  budget et regroupement E056 identiques. Mesurer la mIoU sur les finitions de même
  couleur et les recolorations, puis l'accord entre partages de poses sur la cafetière.
  Deux partitions uniformes peuvent s'accorder à tort. E068b impose aussi de distinguer
  la stabilité des signatures de celle de la décision de fusion.

### 2026-12-15. Lot réservé de S30 et fiches préalables

- Claude pour Mathis, branche `docs/idees-mathis-s30`. [Manifeste du lot réservé](lot-reserve-s30.md)
  écrit avant tout calcul : 384 cas en dix familles, géométries R0 à R3, dispositifs
  réservés, bloc de graines 30001 à 30999. Fiches préalables E076 à E082 avec leurs
  graines et un budget de réglage commun de huit réglages par variante.
- Les règles actuelles de bruit de A2 (graine + 1 ou + 100) font coïncider des tirages
  entre répétitions voisines (7401 + 100 = 7501, graine d'E075). Le code de S30 prendra
  graine + 50 000.
- À confirmer avec Mathis : dôme interne D77 pour E077 à la place du dispositif réservé,
  taille du lot, présence des métaux, règle de A2. Aucune scène rendue, aucun code modifié.

### 2026-12-15. E077a, impression contre relief

- Claude pour Mathis, branche `exp/E077-motif-relief` depuis `docs/idees-mathis-s30`.
- Essai lancé avant E076, à la demande de Mathis. Code `matseg/impression_s30.py`, tableaux
  `matseg/bilan_e077a.py`, tests `tests/test_impression_s30.py`. [Bilan](impression-et-relief-e077a.md).
- Sa fiche a été écrite en même temps que la fiche E077 du manifeste (`a088f75`, autre session),
  sans la connaître. Décision de Mathis : l'essai devient E077a, exploratoire. La fiche E077 du
  manifeste reste à faire. L'orientation 30°, réservée, a été vue (signalé dans le manifeste).
- Une première exécution du développement a échoué à l'agrégation des AUC (tailles d'images
  mélangées). Corrigé, relancé, aucune carte modifiée. Les seuils n'ont pas été recalculés.
- Reste : E076, placement des frontières, essai avec ombre portée et LED proches.

### 2026-12-15. E079, borne de la fusion parfaite

- Claude pour Mathis, branche `exp/E079-fusion-parfaite` depuis `docs/idees-mathis-s30` (`9d365ce`).
- Fiche écrite avant calcul (`cfe2572`), puis `matseg/fusion_ideale_s30.py` et
  `tests/test_s30.py`. Deux paramètres optionnels ajoutés sans changer le comportement
  par défaut : `albedo` dans `trame_s29.rendu` et `couleur` dans `courbes_s29.rendre_alpha`.
  Les tests de S29 passent.
- Un essai de mise au point a montré que la grille tombait sur la limite des plaques.
  Origine décalée de 0,37 S, précisée dans la fiche avant la production.
- Résultats dans la fiche et dans [fusion-ideale-e079.md](fusion-ideale-e079.md). Reste à faire :
  le palier photographique (cafetière sur une vue, labels projetés), puis E080.

### 2026-12-19. Fusion des essais E049 à E082 et relecture de la doc

- xelema avec Claude, branche `docs/verification-doc` depuis `methode/ajustement-physique`.
- Fusion dans `methode/ajustement-physique` de `exp/E077-motif-relief` (pointe de la pile E049 à E078, plan S30,
  sans conflit) puis de `exp/E079-fusion-parfaite` (conflits du README et du suivi résolus en gardant les deux
  côtés). La fiche préalable E079 du manifeste renvoie à la fiche détaillée qui a été lancée. Tests : 157 passés,
  1 ignoré. Les branches distantes fusionnées ont été supprimées, ainsi que `docs/albedo-mathis`, déjà dans `main`
  par la demande de fusion n° 5.
- Relecture de toute la doc de la méthode, chaque constat vérifié contre le code, les fiches et les commits avant
  correction. 95 corrections. Les principales : en-tête « État » et tableau récapitulatif complétés jusqu'à E079,
  questions S1, S14, S17 et S30 reliées aux essais, deux décisions du 2026-12-15 portées au tableau (E077a, E079),
  commandes de `moka_pot` des fiches E016 à E020 complétées par `--verite geometrique` pour redonner leurs
  chiffres, chiffres recopiés faux corrigés (E043, E051, E077a), passages présentés comme actuels mis en accord
  avec le socle (albédo libre depuis le 2026-12-15, Q14, Q16, labels en version 1), table « Contenu du dossier »
  du README complétée (modules et rapports d'E049 à E079). L'historique daté n'a pas été réécrit.
- Reste : régénérer le tableau de bord sur une machine qui a les `scores.json` (E033 à E037, `sneakers`).

### 2026-12-20. E083, test falsifiable sur les signatures angulaires denses par petites régions

- xelema, branche `exp/e083-signatures-angulaires-denses` depuis `methode/ajustement-physique` (`8ab9bbc`).
- Suite à la clôture documentée de la V1 de `methode-reseau-voisinage` (tag `reseau-voisinage-v1-arret`) et à la PR
  socle n° 10, écriture de la fiche préalable E083, de `matseg/e083_signatures_denses.py` et de `tests/test_e083.py`
  (5/5 tests verts), gelés au commit `a40d40d` avant toute exécution.
- Exécution des 3 étapes séparées (`calibrer` sur `rock` seul, `predire` avec garde anti-fuite `verite/`, `noter`) en
  `7 min 54 s` sur CPU local (`embreex`, `D:/materials-seg-data`). Verdict automatique : **`PIVOT`**.
- Rapport complet dans [e083-signatures-denses.md](e083-signatures-denses.md). Reste : intégrer le substrat dense 2 mm
  dans E080 en remplaçant le k-means global par une fusion locale RAG avec calibration des gains LED, normalisation du
  bruit et variantes d'albédo P1, puis accélérer le palier multi-vues / d4 sur Vulcan dès que l'accès cluster sera
  ouvert.

### 2026-12-21. E084, fusion RAG bi-étage et VarPro sur régions denses 2 mm

- xelema, branche `feat/e080-fusion-regions-denses` depuis `methode/ajustement-physique` (`b7893cf`).
- Implémentation complète des quatre modules de la voie dense (`matseg/types_regions.py`, `matseg/photometrie_dense.py`,
  `matseg/fusion_rag_dense.py`, `matseg/e080_fusion_regions.py`), du script Vulcan (`cluster/e080_vulcan.sbatch`) et de
  `52` nouveaux tests (`57` tests verts au total avec E083, zéro `RuntimeWarning`). Revue croisée indépendante et
  correction de tous les bloquants avant calcul (`634cfdd`), dont la garde `GARDE_VERITE` couvrant `OpenEXR.File` et
  les chemins relatifs, la moyenne non biaisée par tranche angulaire, l'échelle absolue `ECHELLE_RVB`, la complexité
  `O(K log K)` de l'absorption et la dissolution de coutures mixtes.
- Trois exécutions gelées sur `D:/materials-seg-data` (`verite_open_count = 0`, `plate` et `straw_hat` fermés) :
  `E084a` (`fd7884b`), `E084b` (`7f00574`, meilleur bilan global `V = 8` : `D` à `ARI = 0,537`, `mIoU = 0,727`,
  `mSym = 0,616`, `s03 = 0,930`, `s02c bande = 0,671`, `s06a or = 0,946`, `moka_pot V = 1 : K = 3/3, mIoU = 0,903`,
  `laiton = 1,000`) et `E084c` (`3983e53`, variante `A` sans albédo à `mIoU = 0,954`, `ARI = 0,674` sur `moka_pot`
  `V = 8`). Inspection visuelle complète des planches 5 panneaux (`runs/E080b/figures/`, `runs/E080c/figures/`).
- Rapport complet dans [e084-fusion-regions-denses.md](e084-fusion-regions-denses.md). Reste : calibrer `tau_loc` par
  quantiles ou sphères MARTINE pour débloquer `s01` à `V = 8`, absorber les micro-fragments de bord sur `s04`, puis
  lancer le palier `d4` avec `--micro-pentes` sur `sneakers`/`s09` et le passage 3D sur Vulcan.

### 2026-12-21. E085 jalon 1, photométrie dense P8, calibration par quantiles et sphères, RAG-1 anti-fuite

- Branche `feat/e085-phys-dense`, partie de `methode/ajustement-physique` (`9552ec7`).
- Durcissement audit et P8 : `GARDE_VERITE` installé dès l'import (`sys.addaudithook`, `OpenEXR.File`,
  `OpenEXR.InputFile`, `PIL.Image.open`, `cv2.imread`, `imageio`), blocage permanent de `plate`, `straw_hat` et S30
  (graines 30001 à 30999), nombre de LED dynamique `len(scene.led_pos)` dans `matseg/mesures.py`, borne de distance
  `t < d_led - 2 * DECALAGE_RAYON` dans `occultes`, intersecteur de rayons par lots sans `rtree`, échelle RVB calibrée
  dynamiquement depuis les sphères MARTINE (`calibrer_echelle_spheres`, aucune constante MARTINE figée).
- Correctifs physiques dans `matseg/fusion_rag_dense.py` et `matseg/photometrie_dense.py` : porte conducteur sur `f0`
  (`SEUIL_F0_CHROMA = 0,12`), `d_chi` conditionné à la conductivité (`PLANCHER_CHI = 0,08`), plancher physique de
  non-négativité de l'excès spéculaire, porte de censure physique sur la saturation par tranche étroite (`g_both *
  g_ceil`), jitter inter-plis empirique étendu aux tranches brillantes des métaux brossés, RAG-1 anti-fuite priorisant
  les régions observées sous 8 degrés avec garde noeud entier sur frontière aveugle, calibration hors banc sur `rock` et
  les deux sphères (`lambertian` et `specular`, `spheres_separees = 1,0`). Notation principale portée sur
  `gt_annote = (gt > 0) & (gt < 255)` sans filtre `purete`, ajout du sous-commande `recoloration` sur `s03_croisement`.
- `59` tests unitaires et d'intégration verts (`uv run pytest tests/test_photometrie_dense.py
  tests/test_fusion_rag_dense.py tests/test_e080_eval.py tests/test_e080_integration.py -q`).
- Exécution gelée `E085_m1b` (`runs/E085_m1b/`, `verite_open_count = 0`, 100 % de couverture Q16, 0 USD GPU) :
  - À `V = 8`, la variante `A` sans albédo atteint `ARI = 0,640`, `mIoU = 0,751`, `mSym = 0,621`, `F1_b1 = 0,491` sur
    les 6 scènes multi-matériaux (contre `0,453` pour `E084c D` sur `gt_annote` sans `purete`), avec `s01 = 0,962`
    (`K = 2/2`, `D = 0,977`), `s06a = 0,880` (`mIoU = 0,840`, les 5 classes entre `0,710` et `0,954`), `s02c = 0,736`
    (`K = 2/2`, `D = 0,797`, `bande = 0,681`), `moka_pot` `mIoU = 0,903` (`alu = 0,910`, `plastique = 0,814`,
    `laiton = 0,986`, et en `B` `mIoU = 0,949`, `alu = 0,928`, `plastique = 0,942`, `laiton = 0,979`), `s03 = 0,612`
    (`K = 3/3` sur `A` à `D`, recoloration `C` à `|Delta ARI| = 0,0058`, `K = 3/3`).
  - À une vue (`V = 1`), la variante `A` sans albédo atteint `ARI = 0,377`, `mIoU = 0,547`, `mSym = 0,446`, avec `5/5`
    témoins homogènes à `K = 1/1` (`rock`, `s04`, `s06b`, deux sphères), `s07_bol` à `K = 2/2, ARI = 0,960, mSym = 0,980`
    (`0,967` en `B`/`D`), `moka_pot` à `ARI = 0,752, mIoU = 0,923` (`alu = 0,942`, `plastique = 0,855`, `laiton = 0,972`),
    et `s01` à `ARI = 0,842` en `C`.
- Reste à faire : éliminer la dérive d'îlot déconnecté sur `rock` V8 qui relève `tau_glob` à `7,51` et effondre `s07_bol`
  à `V = 8` (`K = 1/2`), améliorer `s03` et `s02c` (`IoU_bande >= 0,80`), puis lancer le jalon 2 (`--micro-pentes`
  multi-échelles sur `sneakers` d4) et le jalon 3 (cohérence 3D multi-vues et scripts Vulcan).

### 2026-12-21. E085 jalon 1b, divergence symétrique invariante en taille, plafond additif `lam[b]` et séparation stricte des sphères

- Branche `feat/e085-phys-dense` (suite de `d13177e`).
- Diagnostic physique et correctifs dans `matseg/fusion_rag_dense.py` et `matseg/e080_fusion_regions.py` :
  - Dans `_estimer_contexte`, plafonnement de la surdispersion additive `lam[b]` sur les tranches étroites par `2,5` fois
    la médiane des tranches larges (`lam[0]` passe de `407,5` à `23,5` sur `sphere_specular`), afin que le jitter
    multiplicatif spéculaire soit porté par `rel_tranche[b]` et non par le plancher additif.
  - Dans `_divergence`, modèle conjoint symétrique en espace linéaire BRDF (`m_sym = 0,5 * (|m_0| + |m_1|)`, précision
    bornée `1 / (v_obs + k2_disj)` et somme symétrique `(acc.sum(0) + mono_acc) / sqrt(12 * mut + 3 * mono)`),
    garantissant l'invariance exacte vis-à-vis du rapport d'aires `W0 / W1`.
  - Dans `_absorber_aveugles`, absorption des lambeaux rasants de silhouette sur maillage dense (`px < 0,8 %`, non
    saturés, non conducteurs, part d'observations `< 8 deg` inférieure à `0,5 %`), supprimant l'îlot fantôme de `rock`.
  - Dans `calibrer_seuils_hors_banc`, relèvement direct de `tau_loc` en cas de veto local + serrage de `tau_glob`, et
    correction du critère `spheres_separees` (`sep_glob > max(tau_loc, tau_glob)` uniquement, sans repli `ratio_pic`, les
    deux indicateurs `separation_spheres` et `ratio_pic_spheres` étant journalisés séparément).
  - Activation de `_affiner_pixels_bord` par défaut avec variance linéaire symétrique, Potts faible (`0,08`) et porte
    d'identifiabilité par paire protégeant les frontières chromatiques entre conducteurs. Correction de la permutation
    RVB linéaire dans `verifier_recoloration_s03` (suppression de la division par l'échelle MARTINE sur scène synthétique).
- Exécution gelée `E085_m1f` (`runs/E085_m1f/`, `59/59` tests verts, `verite_open_count = 0`, 100 % Q16, 0 USD GPU) :
  - **Calibration (`8/8` `spheres_separees = 1,0` strict, 0 avertissement)** : `V = 1` `geo` `2,55 / 2,86` (`sep = 5,58`),
    `geo_albedo` `2,71 / 3,05` (`sep = 5,43`), `V = 8` `geo` `3,77 / 3,77` (`sep = 4,69`), `geo_albedo` `3,69 / 4,10`
    (`sep = 4,97`).
  - **`V = 8` (6 scènes multi-matériaux)** : `D` atteint **`ARI = 0,763`, `mIoU = 0,829`, `mSym = 0,645`, `F1_b1 = 0,523`**
    (plancher `0,644`, `5/5` homogènes `K = 1/1`), `B` sans albédo atteint `ARI = 0,708`, `mIoU = 0,796`, `mSym = 0,646`
    (`5/5` homogènes `K = 1/1`), `C` atteint `0,704` (`s03 = 0,935`), `A` sans albédo atteint `0,661` (`s06a = 0,894`,
    `mIoU = 0,852`). `s07_bol` est débloqué sur les 4 variantes (`K = 2/2`, `ARI = 0,667..0,673`, `mSym = 0,829`).
  - **`V = 1` (6 scènes multi-matériaux)** : `D` atteint **`ARI = 0,480`, `mIoU = 0,617`, `mSym = 0,520`** (`5/5`
    homogènes `K = 1/1`, `s07_bol = 0,964`, `s01 = 0,794`, `s03 = 0,757`, `moka_pot laiton = 0,972`), `B` sans albédo
    atteint `0,383` (`5/5` homogènes `K = 1/1`, `s01 = 0,884`).
- Reste à faire : jalon 2 (`--micro-pentes` multi-échelles + harmoniques `O(2)` sur `sneakers` d4 avec calibration
  appariée `rock --micro-pentes`) et jalon 3 (cohérence 3D multi-vues P7, test multi-bancs P8, scripts Vulcan).

### 2026-12-21. E085 jalons 2 et 3, micro-relief multi-échelles O(2) en d4, cohérence 3D P7, test P8 et Vulcan

- Branche `feat/e085-phys-dense` (suite de `29c9d90`).
- Sobriété mémoire d4 (`matseg/mesures.py`) : remplacement de `list(fils.map(...))` (qui chargeait 30 images d4
  complètes soit `1,32 Go` en parallèle et provoquait un `_ArrayMemoryError` sur les sphères d4) par un échantillonnage
  en flux `_echantillonner_led` (`ThreadPoolExecutor(4)`), divisant le pic RAM par `8`.
- Micro-relief analytique `O(2)` (`matseg/photometrie_dense.py` et `matseg/fusion_rag_dense.py`) :
  - Extension de `_descripteurs_micro_relief_vue` à `12` dimensions adimensionnées : trois bandes physiques (`0,6 mm`,
    `0,6..1,8 mm`, `1,8..4,0 mm`) x `[l_max, l_min, aniso]`, harmonique `O(2)` d'ordre 4 `h4`, courbure moyenne et
    ombrage local `shadow_mad`.
  - Diagnostic sur `rock` et les sphères lisses : sans plancher systématique non décroissant ni porte d'énergie sur les
    rapports directionnels `[2, 5, 8, 9]`, la dérive de bruit au limbe de `sphere_specular` gonflait `tau_glob` jusqu'à
    `9,73` (`E085_m2b` : `spheres_separees = 0,0`, `sneakers D = 0,089`). Ajout de `PLANCHER_RELIEF_ABS = 0,06`,
    `FACTEUR_RELIEF_SYS = 0,50`, `PLANCHER_RELIEF_REL = 0,15`, porte `es / (es + 0,15)` sur `[2, 5, 8, 9]` et
    normalisation `sqrt(DOF_RELIEF_MULTI)` (`5,0`).
  - Exécution gelée `E085_m2d` (`runs/E085_m2d/`, `verite_open_count = 0`, `0` avertissement, `0,00` USD GPU) :
    calibration appariée `rock --micro-pentes` à `K = 1/1` partout avec `4/4` `spheres_separees = 1,0` strict (`geo`
    `3,09 / 3,87 < 4,69`, `geo_albedo` `3,78 / 3,78 < 4,97`). Sur `sneakers` d4 (`15` classes visibles, `255` exclus),
    `A` sans albédo atteint **`K = 15/15`, `ARI = 0,183`, `NMI = 0,382`, `mIoU = 0,111`, `F1_b2 = 0,369`** (`C` :
    `ARI = 0,174`, `NMI = 0,386`, `mIoU = 0,113`, `F1_b2 = 0,383`).
- Cohérence 3D multi-vues P7 (`matseg/e080_fusion_regions.py`, sous-commande `coherence3d`, `verite_open_count_3d = 0`) :
  relevé 3D sur 4 poses jusqu'à `61 deg` et accord d'inférence indépendante sur la deuxième pose : `s01` COVIS3D
  `ARI = 0,968` (`cross_ARI = 0,893`), `s03` COVIS3D `ARI = 0,915` (`cross_ARI = 0,912`), `moka_pot` COVIS3D
  `ARI = 0,549` (`pose 17 = 0,758`, `cross_ARI = 0,810`) et `sneakers` d4 (`C`) COVIS3D `ARI = 0,149`
  (`cross_ARI = 0,643` sur `337 271` pixels co-visibles).
- Test P8 multi-bancs (`16` LED, `48` LED, `20` sources directionnelles), test 12D porte directionnelle et tests SLURM
  Vulcan (`cluster/.gitattributes`, `cluster/e080_vulcan.sbatch`, `cluster/e085_sneakers_vulcan.sbatch`) : `67/67` tests
  verts. Rapport complet écrit dans [e085-photometrie-dense-relief.md](e085-photometrie-dense-relief.md).

### 2026-12-21. E086, stabilité du découpage et de la fusion

Mathis avec Codex, branche `exp/E086-invariance-rvb`. Comparaison à huit vues, régions fixes
et échange des seuils. Les deux contrôles homogènes ne sont pas tous réussis. Il faut revoir
la stabilité de la fusion et répliquer avec la calibration complète. Aucun accès au lot réservé.

## Expériences

Les sorties de E001 à E006 ont été supprimées le 2026-12-11. Ce qu'elles ont appris sur Blender est dans
`docs/generation-blender.md`.

| ID | Date | Question visée | Résultat en une ligne |
|---|---|---|---|
| E001 | 2026-12-04 | Le générateur V1 produit-il des scènes correctes, à quel coût ? | chaîne correcte, bruit par LED 9,5 % en médiane à 128 échantillons |
| E002 | 2026-12-05 | Les modèles ABO sont-ils réalistes et étiquetables ? | réalistes, mais un seul matériau glTF par modèle |
| E003 | 2026-12-05 | 3DCoMPaT++ donne-t-il des objets étiquetés rendables ? | étiquettes exactes par partie, métallicité des données à corriger |
| E004 | 2026-12-05 | Le générateur V2 tient-il sur les vraies données ? | oui, mais générateur abandonné ensuite |
| E005 | 2026-12-08 | Un objet DTC rendu dans Blender ressemble-t-il à sa vraie photo ? | oui, écart moyen 0,05 en sRGB, rendu un peu plus doux que la photo |
| E006 | 2026-12-08 | Une scène sous 16 LED donne-t-elle des images et une vérité terrain justes ? | oui, étiquettes projetées justes à 100 %, 25 s par pose, bruit par LED 4,6 % à 1 024 échantillons |
| E007 | 2026-12-11 | La chaîne des mesures par point est-elle juste, et quelle part de la surface de `lego` a une mesure près du reflet ? | chaîne validée contre 5 conventions fausses. À moins de 10° du reflet : 7 % des points d'une vue, 86 % de la surface en 84 vues |
| E008 | 2026-12-12 | D'où vient l'écart au modèle mat, et un meilleur modèle le réduit-il ? | sur `rock`, l'écart médian passe de 0,136 à 0,071 avec un diffus rugueux et une normale affinée par point. Plancher à 0,060 |
| E009 | 2026-12-12 | Les chiffres de l'étape A tiennent-ils de d8 à d4 sur `lego`, et que valent-ils sur `sneakers` ? | stables à 2 points près de d8 à d4, mais 10 % des points changent de réponse. À moins de 10° du reflet sur `sneakers` : 20 % des points d'une vue, 73 % de la surface en 84 vues |
| E010 | 2026-12-12 | L'ajustement à couleur éliminée sépare-t-il des matériaux pièges simulés sur `rock` (étape B) ? | oui en simulation : ARI de 0,99 sur les points identifiables avec 84 vues et des défauts réalistes, 3 matériaux sur 3, k-means couleur à 0,01. Lambert seul tombe à 0,18. Réglages choisis sur la scène de test |
| E011 | 2026-12-12 | Tous les points peuvent-ils recevoir un matériau par leurs voisins (Q16) ? | oui sur des régions étendues : ARI de 0,92 à 0,99 sur tous les points après une coupe de graphe. Échec sur un matériau de 3 % de la surface |
| E012 | 2026-12-12 | La chaîne sépare-t-elle des métaux de couleurs différentes (S16) ? | or contre acier et 4 matériaux oui (0,84 à 0,99), cuivre contre or non (0,02), aluminium seul découpé en 3 |
| E013 | 2026-12-12 | Sur le réel, le bon nombre de matériaux sort-il pour des objets de réponse connue ? | `rock` juste. Les deux sphères et `moka_pot` faux : les reflets nets échappent à la mesure par point |
| E014 | 2026-12-12 | Quel critère donne le bon nombre de matériaux ? | aucun des trois essayés ne convient partout |
| E015 | 2026-12-12 | Les fiches se reproduisent-elles, chaque maillon est-il le bon choix, les chiffres tiennent-ils hors famille ? | rejeux identiques. Hors famille, la chaîne tombe à 1 matériau : 1 % d'ombres manquées suffit. Normales, poids des mesures et nombre de matériaux à revoir |
| E016 | 2026-12-12 | Des coûts robustes, une normale par matériau et une énergie unique règlent-ils les échecs connus ? | en partie : ARI moyen de 0,70 à 0,87 sur les métaux et de 0,19 à 0,56 hors famille. Critères figés non tous tenus, réel non réglé |
| E017 | 2026-12-12 | Que gagne-t-on à porter les parties lourdes sur PyTorch et sur GPU ? | mêmes étiquettes. Préparation de 50 000 points de `rock` : 486 s avec le code d'origine, 67 s porté sur ce PC, 5 s sur L40S. La T4 n'apporte rien |
| E018 | 2026-12-13 | Une preuve par pics de reflet net, mise en commun par morceaux de surface, donne-t-elle le bon nombre de matériaux sur le réel ? | critères figés tenus : deux sphères en 2 matériaux (100 % de chaque sphère), chaque sphère seule et `rock` en 1. `moka_pot` en 2, ARI indicatif de 0,64, instable selon le découpage. Pas une validation : trois objets, sphères non testées à l'aveugle |
| E019 | 2026-12-13 | Les pics d'E018, lus point par point, placent-ils une frontière de matière sans arête ? | non : critères figés non tenus. La coupe de graphe lisse tout sur une sphère chimère (1 matériau sur 8 scènes). Une fenêtre glissante place la frontière (89 à 93 % côté mat), mais le regroupement par morceaux d'E018 se trompe de nombre de groupes quand les morceaux chevauchent la frontière |
| E020 | 2026-12-13 | Peut-on estimer les groupes sans morceaux fixes, et tenir une frontière sans arête ? | non : critères figés non tenus, mais mieux que les morceaux fixes. Nombre de matériaux juste sur 11 (modes des fenêtres) et 12 (mélange sur les points) des 14 chimères nouvelles. Les modes perdent une tache de boule de 3 %, le mélange perd une minorité mate |
| E021 | 2026-12-13 | Sur `lego`, la preuve par pics d'E018, inchangée, donne-t-elle un seul plastique, et dépend-elle de la couleur ? | non : 2 groupes avec la graine figée, 1 groupe avec les 6 autres découpages. La coupure vient de la géométrie d'un flanc, pas de la couleur (facteur 1,7 entre briques sombres et claires). Près du reflet, `lego` ne donne un pic que 17 à 19 fois sur 100, contre 100 pour la boule |
| E022 | 2026-12-13 | Le reflet prévu est-il visible dans les deux demi-rendus ? | Sur la sphère coupée, hors bande de 6 mm de part et d'autre de la coupe, 253 pics sur 253 côté brillant, 0 sur 48 côté mat. Diagnostic ponctuel |
| E023 | 2026-12-13 | Les pics locaux suffisent-ils ? | Trop de faux positifs et des groupes intermédiaires |
| E024 | 2026-12-13 | Vérifier les profils sur les points aide-t-il ? | ARI 0,902 sur la sphère, 0,974 sur la tache de 3 %, recul sur les trois matières |
| E025 | 2026-12-13 | Que coûtent 2° d'erreur sur les normales ? | L'IoU de la petite tache baisse de 0,954 à 0,829 |
| E026 | 2026-12-13 | Sur le banc rendu au cluster, avec les mêmes mesures, comment se classent toutes les méthodes de la branche ? | aucune ne gagne partout. Meilleure existante : E024, mIoU moyenne de 0,764, 10 nombres justes sur 13. Aucune méthode existante ne trouve la bande de 3 mm ni le bol (E027 les trouve, mais elle a été réglée sur ce banc). E018 et E020 seules séparent parfaitement deux sphères isolées |
| E027 | 2026-12-13 | Un lobe par point à amplitude libre, avec le nombre de matériaux par les ancres, tient-il les cas qu'aucune méthode ne tient seule ? | sur le banc, en développement : mIoU de 0,849, 12 nombres justes sur 13, bande, bol, croisement et métaux colorés trouvés. Échec sur deux sphères isolées. Réglée en regardant le banc |
| E028 | 2026-12-13 | E027 figée tient-elle sur des données non vues ? | géométrie dégradée : meilleure mIoU (0,668 contre 0,520 au mieux), mais la plus grande perte face au maillage exact (0,19). Réel : non, elle sur-segmente la sphère brillante (3), `moka_pot` (5) et `lego` (3). La décision du nombre ne se transpose pas |
| E029 | 2026-12-13 | Sur le réel, avec le lanceur du banc, quelle méthode sépare le mieux sans inventer ? Et un tableau de bord par capacité | E020 F la meilleure sur le réel (deux sphères, `moka_pot` à 0,78, `lego` d'une pièce). E024 la plus sobre. E027 la dernière. Tableau de bord et catalogue des méthodes |
| E030 | 2026-12-13 | Peut-on fusionner les groupes d'E027 contre des frontières placebo ? | La sur-segmentation diminue mais le nombre reste fragile |
| E031 | 2026-12-13 | Et en partant de petites régions ? | Les deux sphères sont séparées, mais la couleur coupe `lego` |
| E032 | 2026-12-13 | La couleur change-t-elle les partitions ? | E018 tient le contrôle initial sur les deux objets, voir la réserve d'E036 |
| E033 | 2026-12-13 | Retirer plus de formes diffuses suffit-il ? | Échec sur le plastique unique |
| E034 | 2026-12-13 | Une normale libre par vue aide-t-elle ? | Test unitaire tenu, contrôle de couleur échoué |
| E035 | 2026-12-13 | Corriger les gains des LED et les ombres suffit-il ? | Le contrôle reste en échec |
| E036 | 2026-12-14 | Que disent la position seule, le bruit seul et une autre coupe ? | En tournant le plan, E018 passe à un seul groupe sur les deux formes |
| E037 | 2026-12-14 | Corriger les pics par angle aide-t-il ? | Nombre juste 24 fois sur 24, frontières insuffisamment précises |
| E038 | 2026-12-14 | Quel rôle jouent les points jamais vus ? | Sur une coupe de `s04`, ils concentrent 710 des 764 changements entre A et B |
| E039 | 2026-12-14 | Est-ce le seuil ou la correction angulaire qui évite les fausses séparations ? | Avec ou sans correction, retirer le doublement du diffus fait passer les fausses séparations de 6 sur 8 à 0 |
| E040 | 2026-12-14 | Les pics se transposent-ils aux photos ? | E037 améliore la cafetière à 20 000 points seulement. E018 coupe le plastique de lego à cette densité |
| E041 | 2026-12-14 | La position explique-t-elle les scores d'E018 sur les géométries de MARTINE ? | Oui à deux morceaux, et tourner la frontière suffit à les faire fusionner |
| E042 | 2026-12-14 | La descente adaptative place-t-elle mieux la frontière ? | 11 cas sur 16 et recul sur la cafetière à 20 000 points |
| E043 | 2026-12-14 | Et en gardant E016 aux points exposés ? | 15 cas sur 16, mais échec sur la cafetière |
| E044 | 2026-12-14 | Les contours aident-ils aux points douteux ? | Pas de gain des arêtes sur les deux géométries disponibles. Retour à la base sur la cafetière |
| E045 | 2026-12-14 | Les points douteux suffisent-ils pour égaler E037 sur la cafetière ? | Non à 20 000 points. Même avec la vérité, plafond de 0,6974 contre 0,8387 |
| E046 | 2026-12-14 | Le plafond du nombre de voisins explique-t-il le recul à forte densité ? | Non. Passer à 8 333 voisins change 3 étiquettes sur 20 000 |
| E047 | 2026-12-14 | Le recul vient-il du choix des taux des groupes ? | Non. L'échange des taux ne change que 3 étiquettes sur 20 000 |
| E048 | 2026-12-14 | Quel plus petit écart de matériau le dôme permet-il de séparer, couleur éliminée ? | En simulation, l'erreur de normale pèse plus que le modèle de reflet. Sur 20 points exposés : rugosité 1,5 fois, force du reflet 2 fois. Un point jamais exposé ne se sépare pas par son reflet |
| E049 | 2026-12-14 | Les données et la couverture du reflet suffisent-elles à entraîner ? | Sur les tables réelles, couverture médiane par vue de 2,02 à 17,15 % avant le filtre, zéro après |
| E050 | 2026-12-14 | Un petit réseau à une vue sépare-t-il deux plastiques gris ? | Exactitude GGX de 65,07 % contre 66,67 % pour la référence, 21,75 % de changements à la recoloration contre 11,21 %. Hors chaîne |
| E051 | 2026-12-14 | Un voisinage aide-t-il à une vue sans suivre la clarté diffuse ? | Non, critère non tenu. GGX hors cône 62,53 % contre 62,86 % en physique, bascules 9,34 % à la relecture |
| E052 | 2026-12-14 | Corriger les gains des LED par pose rétablit-il le gain du voisinage ? | Critère tenu en simulation : exactitude de 86,75 % en GGX et 76,46 % en Beckmann, bascules de 6,13 et 6,68 % |
| E053 | 2026-12-14 | Peut-on préparer un pilote GPU sur Vulcan ? | Préparé, aucune tâche soumise. Six modèles de trois pas relus sur CPU |
| E054 | 2026-12-14 | Peut-on simuler des matériaux continus et des tirages indépendants ? | Simulateur et 9 tests passés. Matériaux hétérogènes non vérifiés |
| E055 | 2026-12-14 | Une signature apprise sans classes fixes sépare-t-elle les matières ? | Partenaire correct dans 93,75 % des cas GGX et 88,67 % en Beckmann (modèle local). Modèle de 14,3 M de paramètres entraîné sur Vulcan, marge de 0,6910 |
| E056 | 2026-12-14 | Combien de groupes sans lire la vérité ? | Dix scènes du banc : mIoU de 0,882, ARI de 0,830, K exact 9/10. Cafetière en un seul groupe. E056b à E056e : les pics de E037 corrigent la cafetière (mIoU de 0,706 contre 0,439), le Transformer moyen seul ne transfère pas aux photos |
| E057 | 2026-12-14 | Le banc et les objets réels lus depuis Hugging Face donnent-ils les mêmes prédictions ? | Oui, aucune prédiction ne change |
| E058 | 2026-12-14 | Les méthodes d'E029 contre les labels relus de `moka_pot`, et sur `sneakers` ? | Prédictions et ordre inchangés sur la cafetière, E020 F en tête, laiton jamais séparé. `sneakers` : 1 à 3 groupes, mIoU de 0,049 au mieux |
| E059 | 2026-12-15 | La couverture du reflet crée-t-elle une matière artificielle ? Restreindre les candidats aux points très proches du reflet ? | La distance des signatures suit le retrait des mesures proches (0,726 contre 0,00097 pour le témoin). Restreindre à 5° garde les deux faux groupes de la sphère, écarté. Restreindre à 1,5° (E059b) corrige la sphère mais perd la bande fine et deux groupes de la scène à cinq finitions, et les trois variantes échouent à deux matières sur `lego`. Aucune variante retenue. E059c : la saturation explique l'absence de candidats pour les deux métaux |
| E060 | 2026-12-15 | Signatures ou centres ? | Sur les briques, 477 écarts à centres gris fixés et 100 en changeant seulement les centres |
| E061 | 2026-12-15 | Le contrôle des modes suivi de la propagation améliore-t-il le résultat ? | Sur six cas simulés réservés, trois réussites contre une. Aucun gain sur photos |
| E062 | 2026-12-15 | Le gain tient-il avec une à cinq matières ? | Sur l'ellipsoïde, mIoU de 0,749 à 0,742. Les vues restreintes pénalisent les deux méthodes |
| E063 | 2026-12-15 | Les contrastes sont-ils répétables entre vues ? | Oui, mais les normales et la couverture le sont aussi |
| E064 | 2026-12-15 | Le contraste permet-il une division récursive ? | Gain en développement mais forte sensibilité à l'échelle |
| E065 | 2026-12-15 | Peut-on conserver E061 quand ses groupes sont stables ? | Douze rendus préservés, amélioration sur les photos avec morcellement de la cafetière |
| E066 | 2026-12-15 | Les pics permettent-ils de fusionner le métal fragmenté ? | Oui sur trois tirages après gel, échec sur la première réserve |
| E067 | 2026-12-15 | Les signatures dépassent-elles un simple découpage spatial ? | Sur la chaussure, ARI de 0,250 contre 0,126 sur le premier tirage réservé |
| E068 | 2026-12-15 | La stabilité d'E066 tient-elle au nombre de points ou au partage de poses ? | ARI moyen face aux trois matières de 0,873 à 6 000 contre 0,624 pour E037, 0,768 à 20 000 contre 0,805. Aucun groupe de laiton. Ne pas promouvoir E066. E068b : le choix de branche explique l'échec dense |
| E069 | 2026-12-15 | Les divisions se déclenchent-elles sur des surfaces courbes simulées ? | 28/28 pour E061, E065 et E066, 14/28 pour E037. Aucune division automatique |
| E070 | 2026-12-15 | Les signatures aident-elles après la confirmation physique ? | E066 dépasse les témoins géométriques. Contre le diffus ajusté : neuf victoires sur la cafetière, neuf défaites sur la chaussure. E070b : même classement avec des témoins de couleur plus robustes |
| E071 | 2026-12-15 | Les divisions résistent-elles à un ajout diffus connu ? | ARI de 1 à normale exacte. Avec 1,5° de décalage : minimum de 0,908 sur la cafetière et de 0,655 sur la chaussure |
| E072 | 2026-12-15 | Une partition représentative des trois partages stabilise-t-elle E066 ? | Accord entre tirages denses de 0,738 à 0,927 sur la cafetière, mais critère non atteint sur la chaussure. Règle non adoptée |
| E073 | 2026-12-15 | À quelle taille une inclusion cesse-t-elle d'être retrouvée ? | Échec à 9 et 30 points, succès à 90 et 300 (IoU minimale de 0,956). E073b : gain non vérifié en couverture large. E073c : non lancé |
| E074 | 2026-12-15 | Un voisinage sépare-t-il une trame d'un motif imprimé à une vue ? | 6/48 cas mixtes réussis contre 0/48 au point, trop de fausses frontières. E074b : le retrait affine de la pente lente tient 90/96 sur la réserve. E074c : frontière mal placée à phase nulle (0/24 à 7° et 0,50 mm) |
| E075 | 2026-12-15 | La vérification des modes résiste-t-elle à deux secteurs de vues ? | Six succès sur six avec partage équilibré, quatre avec secteurs séparés pour E065 et E066. E075b : le bruit seul fait basculer le nombre de groupes |
| E076, E077, E078, E080 à E082 | 2026-12-15 | Fiches S30 écrites avant calcul | Non lancées |
| E077a | 2026-12-15 | La variation selon la LED sépare-t-elle une impression d'un relief ? | Oui en simulation, mais les frontières débordent de 1 à 3 mm et le piège est réussi 233/1152 au mieux contre 452/1152 pour E074b. Exploratoire, critère non tenu |
| E079 | 2026-12-15 | Que retrouverait une fusion parfaite après le découpage ? | A_max d'au moins 0,958, de 0,992 à 0,996 avec des régions de 2 mm sur les surfaces. Pertes sur les limites décalées et les pièces sous 1 % |
| E083 | 2026-12-20 | La mise en commun angulaire sur régions de 2 mm améliore-t-elle la segmentation à K inconnu ? | Verdict `PIVOT` (`a40d40d`) : `IoU*_bande = 0,786`, `IoU*_laiton = 0,986`, `F1` frontières doublé sur `s01`/`s03`, mais k-means global perd `s02c` et excès brut échoue sur `s04` et `moka_pot` |
| E084 | 2026-12-21 | La photométrie corrigée P8 et la fusion RAG bi-étage sur régions 2 mm lèvent-elles les 3 verrous d'E083 ? | Oui (`E084b D` `7f00574` : `ARI = 0,537`, `mIoU = 0,727`, `s03 = 0,930`, `s02c bande = 0,671`, `s06a or = 0,946`, `moka_pot V = 1 : K = 3/3, mIoU = 0,903`, `laiton = 1,000`, et `E084c A` `3983e53` : `moka_pot V = 8` sans albédo `mIoU = 0,954`). Limites : `s01 V = 8` (`K = 1`), 2 éclats sur `s04` (`mIoU = 0,999`) |
| E085 (jalon 1) | 2026-12-21 | Calibration par quantiles et sphères, saturation censurée, jitter métaux et RAG-1 anti-fuite lèvent-ils `s01 V=8`, `s06a`, `s04` et `V=1` ? | Oui en grande partie (`E085_m1b` : `V=8 A` sans albédo `ARI = 0,640, mIoU = 0,751, mSym = 0,621`, `s01 = 0,962..0,977`, `s06a A = 0,880`, `moka_pot B mIoU = 0,949`, `s02c D bande = 0,681`, `V=1 A` `ARI = 0,377` avec `5/5` homogènes `K = 1/1`, `s07_bol V=1 = 0,967`, `moka_pot V=1 A = 0,752`). Limite ouverte : `tau_glob = 7,51` à `V=8` effondre `s07_bol V=8` (`K=1/2`) |
| E085 (jalon 1b) | 2026-12-21 | Plafond additif `lam[b]`, divergence symétrique invariante en taille et absorption des lambeaux rasants lèvent-ils `spheres_separees` strict et `s07_bol V=8` ? | Oui (`E085_m1f` : `8/8` `spheres_separees = 1,0` strict sans repli `ratio_pic`, `V=8 D` **`ARI = 0,763, mIoU = 0,829, mSym = 0,645`** avec `5/5` homogènes `K=1/1` et plancher `>= 0,644`, `V=8 B` sans albédo `0,708`, `s06a A = 0,894`, `s03 C = 0,935`, `s07_bol V=8` débloqué `K=2/2` partout, `V=1 D` `ARI = 0,480` avec `5/5` homogènes `K=1/1`) |
| E085 (jalons 2 et 3) | 2026-12-21 | Des descripteurs F1-4 multi-échelles `O(2)` (12D) et un relevé 3D P7 améliorent-ils `sneakers` d4 sous calibration appariée `rock --micro-pentes` et prouvent-ils la cohérence 3D ? | Oui sur la cohérence 3D et le gain relatif (`E085_m2d` : `4/4` `spheres_separees = 1,0`, `rock K=1/1`, `sneakers A` sans albédo **`K = 15/15, ARI = 0,183, NMI = 0,382, F1_b2 = 0,369`** contre `0,010`, COVIS3D `s01 = 0,968`, `s03 = 0,915`, `moka_pot cross_ARI = 0,810`, `sneakers cross_ARI = 0,643`, `67/67` tests, Vulcan LF prêt). Limite : sans VFM, la physique F1-4 plafonne à `0,183` sur les 16 sous-textiles de `sneakers` |

Gabarit d'une fiche :

```
### E000. Titre court
- Question ou hypothèse :
- Auteur et branche :
- Données :
- Méthode et paramètres (commande exacte, commit) :
- Métriques :
- Sorties : runs/E000_.../
- Résultats :
- Conclusion et suite :
```

Les commits des fiches E007 à E010 précèdent le rangement du code dans le dossier de la méthode (`d755015`). Pour
les rejouer à ces commits, lancer les commandes depuis la racine du dépôt.

### E007. Mesures par point sur `lego` et ce que le dôme permet de distinguer (étape A)

- Question ou hypothèse : la chaîne des mesures par point est-elle juste (repères, ordre des LED, éclairement) ?
  Puis, avec la géométrie seule, quelle part de la surface a une mesure près du reflet, dans une vue et dans N vues
  (S10) ?
- Auteur et branche : xelema, avec un agent. `feat/mesures-par-point`.
- Données : MARTINE, `lego/mvps/d8` (84 poses × 30 LED, 1 196 × 797), `lego/gt` (`gt.ply`, `gt_pcd.npy`, masques
  `specular` et `transparent`, compte de visibilité), `calibration/lights/anisotropic.json` et `isotropic.json`,
  `docs/mvps_led_exclusions.json` du dépôt de MARTINE
  (https://github.com/martine-benchmark/martine-dataset/blob/main/docs/mvps_led_exclusions.json).
- Méthode et paramètres : commit `5781eb0`, variable `MATERIALS_SEG_DATA` définie, processeur seul, 4 minutes en
  tout.

  ```
  uv run python -m matseg.mesures --objet lego --tier d8 --points 50000
  uv run python -m matseg.verification
  uv run python -m matseg.dome
  uv run pytest
  ```

  50 000 points tirés uniformément en aire sur `gt.ply` (graine 0), normales lissées sur 0,25 mm de rayon. Une
  mesure est valide si le point est visible, hors ombre portée, avec `n·l > 0`, sous une LED non écartée. Détail de
  la chaîne et format de la table : `mesures-par-point.md`.
- Métriques : résidu relatif et corrélation d'un ajustement mat par point, erreur de normale par stéréophotométrie
  mate, et les mêmes chiffres avec une convention fausse à la fois. Puis part des points ayant au moins une mesure
  valide dont la bissectrice lumière-vue est à moins de θ de la normale.
- Sorties : `runs/E007_dome/` (`verification.json`, `planche_mat.png`, `dome.json`, `dome_couverture.png`,
  `dome_distributions.png`). Table des mesures : `MATERIALS_SEG_DATA/derived/mesures/lego_d8_50000/`, 3,3 Go.
- Résultats, tous mesurés sauf mention contraire :
  - **La chaîne est validée.** 1 932 908 observations (point, pose), 39 vues par point en médiane, comme le compte
    de MARTINE. Contre-épreuves sur 5 000 points et 12 poses :

    | Convention | Résidu mat médian | Erreur de normale médiane |
    |---|---|---|
    | Référence | 0,210 | 8,5° |
    | Sans le retournement `W` | 0,653 | 31,6° |
    | LED décalées de +1 ou de −1 dans leur anneau | 0,403 et 0,404 | 31,9° et 31,4° |
    | Modèle de LED isotrope | 0,210 | 8,5° |
    | Sans soustraire l'image noire | 0,209 | 8,4° |

    Le retournement `W` et l'ordre des LED gagnent nettement. Le modèle isotrope et l'image noire ne se départagent
    pas sur `lego` : l'objet est au centre du dôme, les deux éclairements ne diffèrent que de 1,4 % (dispersion), et
    l'image noire vaut 0,7 % du signal médian. Sur les briques opaques lisses (zone `specular`, 45,6 % des points),
    le résidu mat médian est de 0,165 et l'erreur de normale de 4,1°. Sur la zone `transparent`, 0,674 et 33,3°.
    Les ombres portées prédites sont justes : la mesure y vaut 5 % de la prédiction mate en médiane. Tableau complet
    dans `mesures-par-point.md`.
  - **Mesures.** 74,4 % des mesures des points visibles sont valides, 15,0 % ont `n·l ≤ 0`, 8,6 % sont dans une
    ombre portée, 3,2 % viennent d'une LED à écarter. Un point a 903 mesures valides en médiane (318 à 1 350 entre
    les centiles 5 et 95). Les LED sont à 628 mm des points en médiane (557 à 690).
  - **Part de la surface ayant au moins une mesure valide à moins de θ du reflet.** Sous-ensembles de vues tirés
    au hasard, 200 tirages, rapportés à toute la surface.

    | Vues | θ = 2° | 5° | 10° | 15° | 20° |
    |---|---|---|---|---|---|
    | 1 vue, parmi les points de la vue (moyenne des 84 vues) | 0,3 % | 2,1 % | 7,1 % | 13,7 % | 22,3 % |
    | 1 | 0,1 % | 0,9 % | 3,2 % | 6,5 % | 10,1 % |
    | 2 | 0,3 % | 1,8 % | 6,0 % | 11,7 % | 19,1 % |
    | 4 | 0,5 % | 3,1 % | 10,3 % | 20,5 % | 33,8 % |
    | 8 | 1,1 % | 6,8 % | 22,7 % | 39,5 % | 56,0 % |
    | 16 | 2,1 % | 12,3 % | 37,9 % | 58,6 % | 76,2 % |
    | 84 | 7,8 % | 37,2 % | 86,1 % | 93,1 % | 95,3 % |

    D'une vue à l'autre, la part à moins de 10° va de 0,7 % à 51 %. Avec les 84 vues, 71,2 % des points ont au
    moins 2 mesures à moins de 10°, et 57,6 % au moins 3. À moins de 5°, 15,8 % en ont au moins 2.
  - **Lien avec la rugosité.** Le lobe GGX tombe à la moitié de son pic quand l'angle entre la normale et la
    bissectrice vaut `θ½`, avec `tan θ½ = α √((√2 − 1) / (1 − √2 α²))`, soit environ 36,9° × α pour α petit.
    Formule dérivée de `D(θ) = α² / (π (cos²θ (α² − 1) + 1)²)` et vérifiée numériquement à 0,001° près (test
    automatique). `θ½` vaut 3,7° pour α = 0,1, 7,5° pour 0,2, 11,7° pour 0,3 et 21,8° pour 0,5. Dans l'autre
    sens, les seuils de 2°, 5°, 10°, 15° et 20° correspondent à α = 0,054, 0,134, 0,26, 0,37 et 0,47 (rugosité de
    Blender 0,23, 0,37, 0,51, 0,61 et 0,68).
  - **Distributions.** Seules 0,54 % des mesures valides sont à moins de 10° du reflet, et 3,4 % à moins de 20°
    (médiane 53°). L'angle entre la lumière et la bissectrice se groupe autour de 9°, 16° et 22°, un paquet par
    anneau, avec un maximum de 26,0°. L'angle entre la lumière et la vue atteint donc 52°, et 48° au centile 95.
  - **Bruit.** Dans le masque, en d8, l'image noire vaut 1,8e-4, 3,5e-5 et 9,2e-5 en R, V et B, soit 0,7 % du
    signal valide médian (0,014). Son bruit, estimé sur les différences entre pixels voisins, vaut 2,7e-5 en
    niveau de gris. Le signal valide vaut 34, 525 et 2 280 fois ce bruit aux centiles 5, 50 et 95. Le bruit au
    niveau du signal n'est pas mesurable avec une seule prise par LED. Borne haute très large, par les différences
    entre pixels voisins d'images éclairées : 3,9 %, texture et ombrage compris.
  - **Force du reflet, par le calcul** (supposition : plastique à F0 = 0,04, lumière à 32° de la vue). Le pic du
    reflet GGX vaut 5,4 % du diffus d'un blanc d'albédo 0,8 et 1,07 fois celui d'un noir d'albédo 0,04 pour
    α = 0,5. Pour α = 0,1, il vaut 1,35 fois le diffus du blanc. Le calcul simple de la proposition est confirmé.
    Un reflet à 5 % du diffus d'un point clair vaut encore une centaine de fois le bruit de l'image noire.
  - **Définition proposée des points identifiables** (Q18). Toutes vues : au moins 2 mesures valides à moins de
    10° du reflet, et au moins 30 à plus de 20° pour fixer la couleur. Cela fait 71,2 % de la surface de `lego`,
    79,4 % de la zone `specular` et 55,7 % de la zone `transparent`. La seconde condition est remplie par 99,1 %
    des points. Une vue : au moins 1 mesure valide à moins de 10° parmi les 30 LED, soit 7,1 % des points de la vue
    en moyenne. À 10°, un lobe GGX est encore à plus de la moitié de son pic pour α ≥ 0,26, et à plus du dixième
    pour α ≥ 0,12.
- Conclusion et suite :
  - Le socle des mesures par point est prêt pour les étapes B et C. Un test automatique garde la chaîne.
  - Les vues comptent bien plus que les LED, ce que la proposition annonçait. Sur une vue, 93 % des points n'ont
    aucune mesure à moins de 10° du reflet. La mise en commun par régions y est indispensable, et la part
    identifiable dépend beaucoup de la vue.
  - Avec les 84 vues, un matériau assez rugueux (α ≥ 0,26) est vu dans son lobe sur 86 % de la surface. Un matériau
    très brillant (α < 0,1) ne l'est que sur 8 % à 37 % des points : son lobe ne peut s'estimer qu'en partageant
    les mesures entre points, ce que fait l'ajustement à lobes partagés.
  - Le bruit du capteur n'est pas le facteur limitant. L'écart au modèle mat l'est : résidu de 0,17 sur les briques
    opaques. L'étape B doit donc simuler un écart de modèle (diffus non lambertien, erreur de normale de quelques
    degrés), pas seulement un bruit additif.
  - Non vérifié : le modèle anisotrope des LED sur un objet excentré, le niveau de saturation (la résolution d1
    n'est pas téléchargée), le bruit au niveau du signal, l'écart de 1° entre le repère de la calibration et celui
    de l'objet, la nature des 43 % de points de `lego` hors des deux masques (résidu mat de 0,30). Un seul objet,
    en d8.
  - Suite : figer la définition des points identifiables (Q18), puis étape B sur la table existante, en remplaçant
    les valeurs mesurées par des valeurs simulées aux mêmes angles.

### E008. Modèle mat amélioré : diffus rugueux et normale affinée, sur `rock` et `lego`

- Question ou hypothèse : E007 laissait un écart au modèle mat de 0,165 sur les briques lisses de `lego`. Vient-il
  de l'objet ou de la chaîne ? Un meilleur modèle du mat le réduit-il ?
- Auteur et branche : xelema, avec un agent. `feat/mesures-par-point`.
- Données : MARTINE, `rock/mvps/d8` et `rock/gt` (téléchargés le 2026-12-11 avec `moka_pot`, 4,4 Go), `lego/mvps/d8`.
  `rock` est un galet gris, mat, d'une seule matière, entièrement dans le masque `lambertian`.
- Méthode et paramètres : code de `matseg/diffus.py`, commit `7e690e9`. Processeur seul, environ 6 minutes par objet.

  ```
  uv run python -m matseg.mesures --objet rock --tier d8 --points 50000
  uv run python -m matseg.verification --objet rock --tier d8 --points 50000 --sortie runs/E008_rock
  uv run python -m matseg.diffus --objet rock
  uv run python -m matseg.diffus --objet lego
  ```

  10 000 points tirés dans la table. Deux ajouts au modèle de Lambert : un diffus rugueux d'Oren-Nayar, de rugosité
  `sigma` commune à l'objet et choisie parmi 6 valeurs, et une normale par point, recalculée par stéréophotométrie
  sur toutes les vues du point, hors reflet.
- Métriques : résidu relatif par point (comme E007), écart entre normale affinée et normale du maillage, écart
  entre les normales affinées sur deux moitiés de vues indépendantes, gain mesure sur prédiction par LED.
- Sorties : `runs/E008_rock/verification.json`, `runs/E008_diffus/diffus_rock.json` et `diffus_lego.json`.
- Résultats, tous mesurés :
  - **La chaîne est confirmée sur un second objet.** Sur `rock`, l'erreur de normale médiane est de 5,9° avec la
    bonne convention, 60° sans le retournement `W`, 32,6° avec les LED décalées d'un cran.
  - **Résidu médian, hors reflet.**

    | Modèle | `rock` | `lego` |
    |---|---|---|
    | Lambert, normale du maillage (E007) | 0,136 | 0,223 |
    | Diffus rugueux, normale du maillage | 0,108 | 0,223 |
    | Lambert, normale affinée | 0,092 | 0,187 |
    | Diffus rugueux, normale affinée | 0,071 | 0,187 |
    | Idem, avec une échelle libre par vue (plancher) | 0,060 | 0,162 |

  - **Le diffus de `rock` est rugueux, celui de `lego` ne l'est pas.** Meilleur `sigma` : 0,2 pour `rock`, 0 pour
    `lego`. Avec un diffus de Lambert, `rock` paraît 16 % trop clair en vue rasante et 5 % trop sombre de face.
  - **La normale du maillage est trop lisse.** La normale affinée s'en écarte de 5,5° en médiane sur `rock` et de
    6,3° sur `lego`. Elle est reproductible : deux moitiés de vues indépendantes donnent la même à 0,6° près sur
    `rock`, à 1,9° sur `lego`.
  - **Gain par LED.** Avec Lambert et la normale du maillage, il varie de 6 % d'une LED à l'autre, avec le même
    motif sur les deux objets (corrélation 0,93). Avec le modèle amélioré, il ne varie plus que de 2,8 % sur `rock`
    et le motif commun disparaît presque (corrélation 0,36 au sein des anneaux). L'anneau extérieur reste 3 % trop
    sombre sur `rock`, 6 % sur `lego`.
  - **Ombres portées sur `rock`.** 3,8 % des mesures. 92 % d'entre elles ont `n·l` inférieur à 0,2 : ce sont des
    lumières rasantes. Le rapport de 1,09 relevé d'abord portait sur les rares autres, il n'indique pas un défaut.
- Conclusion et suite :
  - L'écart de E007 venait du modèle, pas d'un défaut de la chaîne. Sur un vrai mat, le modèle amélioré explique
    les mesures à 7 % près, pour un plancher de 6 %.
  - Supposition, non vérifiée : le motif commun aux deux objets vient d'une petite inclinaison systématique, comme
    le décalage d'environ 1° du repère de la calibration, ou la lumière renvoyée par le plateau. La normale
    affinée l'absorbe.
  - Le résidu de `lego` reste élevé (0,187). Il mélange des briques opaques, des zones transparentes et des
    creux entre picots. Ce n'est pas un objet pour valider un modèle mat.
  - Pour l'ajustement physique (étape B) : prévoir un diffus rugueux par matériau et une normale par point. Une
    normale libre peut aussi absorber un reflet décalé : elle est calculée hors reflet, et c'est à surveiller.
  - Pas de correction des gains des LED : ce qui reste est faible et peu commun aux deux objets.

### E009. Étape A selon la résolution et l'objet : `lego` en d8 et d4, `sneakers` en d4

- Question ou hypothèse : les chiffres de l'étape A (E007, `lego` en d8) tiennent-ils quand on passe en d4, là où
  le pixel fait 0,25 mm au lieu de 0,5 mm ? Que valent-ils sur `sneakers`, objet à formes courbes et à plusieurs
  matières, qui n'existe qu'en d4 ? Hypothèse : la géométrie change peu avec la résolution, et un objet courbe a
  une couverture du reflet plus régulière d'une vue à l'autre qu'un objet à faces planes.
- Auteur et branche : xelema, avec un agent. `feat/mesures-par-point`.
- Données : MARTINE, `lego/mvps/d8` et `d4`, `sneakers/mvps/d4`, `rock/mvps/d8`, leurs vérités terrain, la
  calibration des LED et les exclusions. `rock` est ajouté parce que sa table existait déjà (E008) : cela donne un
  second objet courbe, en d8.
- Méthode et paramètres : commits `94ccae9` à `c5bb95a`, qui ne diffèrent que par le calcul de la planche par blocs
  et par trois chiffres de comparaison. Processeur seul, environ 15 minutes en tout. Mêmes 50 000 points que E007
  pour `lego` (même graine). Rayon de lissage des normales de 0,125 mm en d4, où le pixel fait 0,25 mm.

  ```
  uv run python -m matseg.mesures --objet lego --tier d4 --points 50000 --rayon-normale 0.125
  uv run python -m matseg.mesures --objet sneakers --tier d4 --points 50000 --rayon-normale 0.125
  uv run python -m matseg.dome --objet lego --tier d8 --sortie runs/E009_dome/lego_d8
  uv run python -m matseg.dome --objet lego --tier d4 --sortie runs/E009_dome/lego_d4 --comparer runs/E009_dome/lego_d8
  uv run python -m matseg.dome --objet rock --tier d8 --sortie runs/E009_dome/rock_d8
  uv run python -m matseg.dome --objet sneakers --tier d4 --sortie runs/E009_dome/sneakers_d4
  uv run python -m matseg.verification --objet lego --tier d4 --sortie runs/E009_dome/lego_d4
  uv run python -m matseg.verification --objet sneakers --tier d4 --sortie runs/E009_dome/sneakers_d4
  ```

- Métriques : celles de E007. En plus, pour `lego`, l'écart point par point entre d8 et d4 (normales, visibilité,
  angle minimal au reflet, réponse « identifiable »).
- Sorties : `runs/E009_dome/<objet>_<résolution>/` (`dome.json`, `verification.json`, figures, `par_point.npz`).
  Tables : `MATERIALS_SEG_DATA/derived/mesures/lego_d4_50000/` (3,1 Go) et `sneakers_d4_50000/` (2,8 Go).
- Résultats, tous mesurés sauf mention contraire :
  - **La chaîne est validée en d4 et sur un troisième objet.**

    | Convention | `lego` d4, résidu mat et erreur de normale | `sneakers` d4 |
    |---|---|---|
    | Référence | 0,214 et 8,8° | 0,232 et 13,8° |
    | Sans le retournement `W` | 0,660 et 31,3° | 0,678 et 72,2° |
    | LED décalées de +1 dans leur anneau | 0,409 et 32,0° | 0,410 et 32,8° |

    Sur `sneakers`, un point est vu dans 37 poses en médiane (39 pour le compte de MARTINE, corrélation 0,97). Zone
    `lambertian` (44,4 % des points) : résidu mat 0,164, erreur de normale 8,1°. Hors des masques (53,8 %) : 0,314
    et 18,9°. Dans l'ombre portée prédite, la mesure vaut 4 % de la prédiction mate en médiane.
  - **Part de la surface ayant au moins une mesure valide à moins de θ du reflet.**

    | | `lego` d8 | `lego` d4 | `rock` d8 | `sneakers` d4 |
    |---|---|---|---|---|
    | 1 vue, parmi ses points, à 5° | 2,1 % | 2,2 % | 10,2 % | 11,4 % |
    | 1 vue, à 10° | 7,1 % | 7,0 % | 17,2 % | 19,6 % |
    | 1 vue, à 10°, de la pire à la meilleure vue | 0,7 à 51,2 % | 0,7 à 47,9 % | 7,9 à 29,9 % | 10,2 à 36,2 % |
    | 4 vues, à 10° | 10,3 % | 10,3 % | 34,7 % | 26,3 % |
    | 16 vues, à 10° | 37,9 % | 37,5 % | 72,0 % | 57,2 % |
    | 84 vues, à 2° | 7,8 % | 9,1 % | 55,1 % | 42,1 % |
    | 84 vues, à 5° | 37,2 % | 39,2 % | 78,5 % | 65,8 % |
    | 84 vues, à 10° | 86,1 % | 83,8 % | 83,6 % | 73,0 % |
    | 84 vues, à 15° | 93,1 % | 92,4 % | 86,4 % | 78,1 % |
    | 84 vues, à 20° | 95,3 % | 94,9 % | 88,8 % | 82,4 % |
    | Au moins 2 mesures à moins de 5° | 15,8 % | 18,2 % | 73,9 % | 59,8 % |
    | Points identifiables (Q18) | 71,2 % | 69,0 % | 82,1 % | 68,1 % |

  - **De d8 à d4 sur `lego`, les parts bougent de 2 points au plus, mais pas les mêmes points.** 89,5 % des points
    gardent la même réponse « identifiable », 4,2 % ne le sont qu'en d4 et 6,3 % qu'en d8. Les normales diffèrent
    de 1,9° en médiane et de 5,6° au centile 90, à cause du rayon de lissage. L'accord monte à 95,6 % quand elles
    diffèrent de moins de 1° et tombe à 83,6 % au-delà de 5°. La visibilité change peu : 1,4 % des couples
    (point, pose) ne sont vus qu'en d4, 0,3 % qu'en d8. L'angle minimal au reflet d'un point bouge de 1,0° en
    médiane et de 3,0° au centile 90.
  - **Le reste change peu avec la résolution.** Résidu mat sur la zone `specular` : 0,165 en d8, 0,167 en d4.
    Erreur de normale : 4,1° et 4,7°. Bruit de l'image noire en gris : 2,7e-5 et 3,9e-5, soit 1,45 fois plus en
    d4, moins que le double attendu pour un bruit indépendant d'un pixel à l'autre. Le signal médian vaut 525 puis
    354 fois ce bruit. Mesures saturées au seuil de 0,9 : 0,0005 % puis 0,001 %.
  - **D'un objet à l'autre.**

    | | `lego` d8 | `rock` d8 | `sneakers` d4 |
    |---|---|---|---|
    | Mesures valides par point, médiane | 903 | 1 352 | 823 |
    | Idem, centile 5 | 318 | 261 | 33 |
    | Mesures dans une ombre portée | 8,6 % | 3,9 % | 11,8 % |
    | Mesures avec `n·l ≤ 0` | 15,0 % | 13,4 % | 13,6 % |
    | Angle maximal entre la lumière et la vue | 52° | 52° | 59° |
    | Signal valide médian sur bruit de l'image noire | 525 | 666 | 1 097 |

    Sur `sneakers`, 5,5 % des points ont moins de 30 mesures hors reflet et 0,9 % ne sont jamais vus. La part
    identifiable vaut 76,0 % dans la zone `lambertian` et 40,9 % dans la zone `excluded`.
- Conclusion et suite :
  - L'hypothèse tient. Sur un objet courbe, une vue montre un reflet à 10° près sur 17 à 20 % de ses points, contre
    7 % sur `lego`, et l'écart entre vues est bien plus faible.
  - La couverture n'a pas la même forme. Sur `rock` et `sneakers`, elle monte très vite puis plafonne : 78 % et
    66 % de la surface à 5°, 89 % et 82 % à 20°. Sur `lego`, elle avance par marches, de 37 % à 5° à 86 % à 10°.
    Supposition, non vérifiée : les 2 520 bissectrices couvrent une calotte de directions. Un point dont la normale
    est dans la calotte a toujours une mesure tout près du reflet, un point hors calotte ou dans un creux n'en a
    jamais. Les faces planes de `lego` n'ont que quelques normales, d'où les marches.
  - La conclusion de E007 sur les matières très brillantes ne valait que pour `lego`. Avec les 84 vues, un lobe
    étroit (α < 0,1) est vu par au moins 2 mesures à moins de 5° sur 74 % de `rock` et 60 % de `sneakers`, contre
    16 % de `lego`.
  - La résolution ne change pas les conclusions de l'étape A. Elle change la réponse de 10 % des points, surtout
    par le lissage des normales. La définition des points identifiables (Q18) doit fixer ce lissage, ou être
    donnée avec une marge.
  - Non vérifié : l'explication par la calotte, les 54 % de points de `sneakers` hors des masques (résidu mat de
    0,31), l'effet du seul rayon de lissage à résolution égale. `sneakers` n'existe qu'en d4 et `rock` qu'en d8 :
    la comparaison entre objets mêle un peu la résolution, dont l'effet mesuré sur `lego` est faible.
  - Suite : pour l'étape B, simuler sur un objet courbe (`rock`) plutôt que sur `lego`, dont la couverture en
    marches n'est pas représentative. Pour l'étape A bis sur `sneakers` (S14), la table en d4 est prête.

### E010. Étape B : ajustement à couleur éliminée sur des matériaux pièges simulés, sur `rock`

- Question ou hypothèse : sur le vrai maillage de `rock`, avec les vraies poses et les vraies LED, un ajustement à
  lobes de reflet partagés, où la couleur de chaque point est éliminée par le calcul, retrouve-t-il des matériaux
  plantés qui ne diffèrent que par leur reflet ? Seconde moitié de S10 : deux rugosités de même couleur sont-elles
  séparables, selon leur écart et le nombre de vues ?
- Critères, figés le 2026-12-12 avant le lancement (ceux de la proposition, étape B) :
  - Réussite : avec les 84 vues et des défauts réalistes (normales fausses de 5°, gains des LED faux de 3 %,
    diffus rugueux, bruit), ARI d'au moins 0,9 sur les points identifiables (définition de Q18) et bon nombre de
    matériaux. Une scène d'un seul matériau en trois couleurs doit donner un seul groupe.
  - Contrôle : un k-means sur la couleur doit rester sous 0,2 d'ARI, sinon la scène n'est pas un piège.
  - Échec : ARI sous 0,5 dès que le diffus simulé n'est plus lambertien.
- Auteur et branche : xelema, avec un agent. Développé sur `feat/mesures-par-point`, poussé sur
  `exp/E010-etape-b`, qui part de cette branche et contient aussi E009.
- Données : table `rock_d8_50000` (E008), 5 000 points tirés dedans, 84 poses, 30 LED. Aucune image n'est lue :
  les valeurs sont simulées aux angles réels de la table (directions de lumière et de vue, mesures valides).
- Méthode et paramètres : commit `c627220`, processeur seul, environ 20 minutes.

  ```
  uv run python -m matseg.etape_b --objet rock --points 5000 --sortie runs/E010_etape_b
  uv run python -m matseg.etape_b --vue
  uv run pytest
  ```

  - Scène piège : 3 bandes de matériau le long du premier axe principal de l'objet, 3 bandes de couleur (blanc,
    rouge, noir) le long du second. Les matériaux ne diffèrent que par la rugosité de leur reflet GGX (0,1, 0,3
    et 0,6), avec la même force de reflet (F0 = 0,04). Écart avec la scène de l'encadrant : chaque matériau s'étend
    sur les 3 couleurs, pas sur 2. Le croisement est complet.
  - Défauts « réalistes » : vraie normale à 5° de celle du maillage en médiane, gain de chaque LED faux de 3 %,
    diffus d'Oren-Nayar de rugosité 0,3, bruit de 2 % plus le bruit de l'image noire. Défauts « hors famille » : les
    mêmes, avec un diffus de Burley que le modèle ajusté ne contient pas.
  - Ajustement (`matseg/ajustement.py`) : 209 matériaux candidats (13 rugosités, 16 forces de reflet, et le mat).
    Le coût d'un candidat pour un point est le résidu qui reste une fois sa couleur calculée par moindres carrés.
    Les matériaux sont ajoutés un à un, puis affinés par alternance : chaque point va au candidat le moins coûteux,
    chaque groupe reprend son meilleur candidat. On s'arrête quand un matériau de plus réduit le résidu de moins de
    `gain_mini` fois le résidu plancher (celui à 6 matériaux).
  - Modèle retenu : normale affinée par point (E008), diffus libre par point, erreur relative, mesures rasantes
    écartées (`n·l` ou `n·v` sous 0,2). Le diffus d'Oren-Nayar est linéaire en deux fonctions, `n·l` et `n·l × t`.
    Avec un coefficient libre sur chacune, la rugosité du diffus d'un point est éliminée comme sa couleur.
- Métriques : ARI entre groupes et matériaux plantés, sur tous les points et sur les points identifiables (Q18,
  83 % des points ici), nombre de matériaux trouvé, ARI d'un k-means sur la couleur.
- Sorties : `runs/E010_etape_b/` (`etape_b_rock.json`, `piege_realiste_rock.png`, `piege_realiste_rock.npz`).
  `vue_piege_rock.png`, tracée par `--vue` (commit `b4a06cd`), montre la scène depuis une vraie pose : la photo
  réelle du galet, la scène piège telle que la caméra la verrait, le reflet seul, puis les matériaux plantés, la
  segmentation par la couleur et celle de l'ajustement. Ses images simulées sont une illustration sans défauts.
- Résultats, tous mesurés en simulation :
  - **Critères atteints avec le modèle retenu.** ARI sur les points identifiables, avec les 84 vues :

    | Modèle | Sans défaut | Réaliste | Hors famille |
    |---|---|---|---|
    | Lambert, normale du maillage, erreur absolue | 1,000 | 0,176 | 0,242 |
    | Diffus rugueux par objet, normale affinée, erreur absolue | 1,000 | 0,824 | 0,805 |
    | Idem, erreur relative, sans mesures rasantes | 1,000 | 0,599 | 0,782 |
    | Diffus libre par point, normale affinée, erreur relative, sans rasant (retenu) | 1,000 | 0,987 | 0,972 |

    Trois autres tirages de la scène réaliste avec le modèle retenu : 0,955, 0,999 et 0,987. Rugosités retrouvées :
    0,10, 0,32 et 0,64, les valeurs de la grille les plus proches. Par couleur : 0,973 sur le blanc, 1,000 sur le
    rouge, 0,985 sur le noir.
  - **La scène est bien un piège.** Le k-means sur la couleur obtient 0,011 contre les matériaux et 0,998 contre
    les couleurs.
  - **Nombre de matériaux.** Gains successifs sur la scène piège : 0,876, 0,237, puis 0,004. Sur la scène d'un
    seul matériau en trois couleurs : 0,022, et 0,045 hors famille. Avec `gain_mini` à 0,05 ou 0,1, on trouve
    3 matériaux sur les 4 tirages de la scène piège et hors famille, et 1 seul sur la scène d'un seul matériau. À
    0,02 on découpe trop, à 0,2 on fusionne à tort sur un tirage.
  - **Sur tous les points, l'ARI n'est que de 0,835** (0,68 à 0,90 selon le tirage). 6 % des points sont mal
    classés, et 94 % d'entre eux sont non identifiables. La mise en commun des coûts avec les 20 plus proches
    voisins n'apporte presque rien : 0,848.
  - **Un défaut à la fois**, modèle retenu : normales 0,994, gains 1,000, diffus 0,996, bruit 1,000. Avec le
    diffus rugueux par objet et l'erreur absolue : 0,999, 1,000, 0,946 et 1,000. C'est le diffus qui coûte.
  - **Selon le nombre de vues**, scène réaliste, modèle retenu, 5 tirages de vues, normales affinées avec les
    seules vues gardées :

    | Vues | Points identifiables | ARI, tous les points | ARI, points identifiables |
    |---|---|---|---|
    | 1 | 11 % | 0,02 | 0,42 |
    | 4 | 25 % | 0,24 | 0,75 |
    | 16 | 64 % | 0,61 | 0,92 |
    | 84 | 83 % | 0,84 | 0,99 |

  - **Écart minimal entre deux rugosités**, scènes à 2 matériaux, défauts réalistes, `gain_mini` à 0,1 :

    | Rugosités | ARI, points identifiables | Matériaux trouvés |
    |---|---|---|
    | 0,1 contre 0,15 | 0,07 | 1 |
    | 0,1 contre 0,2 | 0,87 | 2 |
    | 0,1 contre 0,3 | 0,99 | 2 |
    | 0,2 contre 0,3 | 0,97 | 2 |
    | 0,2 contre 0,4 | 1,00 | 2 |
    | 0,3 contre 0,45 | 0,99 | 2 |
    | 0,3 contre 0,6 | 1,00 | 2 |
    | 0,4 contre 0,8 | 0,99 | 2 |

- Conclusion et suite :
  - En simulation, l'ajustement à couleur éliminée sépare des matériaux que la couleur ne distingue pas, et ne
    découpe pas un matériau qui change de couleur. Les trois critères figés sont atteints.
  - Réserve principale : l'erreur relative, le seuil des mesures rasantes et le diffus libre ont été choisis en
    regardant cette scène, sur des essais à 3 000 points. Les autres tirages, le diffus hors famille, les paires et
    les sous-ensembles de vues servent de contrôle. Ce n'est pas une validation indépendante.
  - Le modèle du diffus est le point dur. Avec Lambert et la normale du maillage, l'ARI tombe à 0,18 : le critère
    d'échec aurait été atteint sans le travail de E008. Une erreur de 0,1 sur la rugosité du diffus suffit à faire
    passer un diffus mal modélisé pour un reflet large.
  - L'erreur absolue échoue parce que les reflets les plus nets dominent le coût : le regroupement dépense ses
    groupes à découper le matériau le plus brillant. L'erreur relative règle cela.
  - Une vue ne suffit pas à une décision point par point : 0,02 d'ARI. Le palier à une vue demande la mise en
    commun par régions prévue par la proposition.
  - Limites de la simulation : le reflet simulé et le reflet ajusté sont de la même famille (GGX), la force du
    reflet est la même partout, pas de métal, pas d'inter-réflexions, pas d'erreur sur les ombres, erreurs de
    normales indépendantes d'un point à l'autre, pixel de d8 non simulé.
  - Conflit à signaler avec la précision de P1 sur le relief fin : le diffus libre par point élimine la rugosité
    du diffus. Deux mats qui ne diffèrent que par leur relief ne seront donc pas séparés par ce coût. Les deux
    coefficients de diffus de chaque point restent disponibles comme signature pour l'étape A bis.
  - Non fait : la coupe de graphe sur le maillage, la sortie « incertain », la sortie « hors modèle », le métal,
    le test de vraisemblance contre le bruit (remplacé ici par un gain minimal réglé à la main).
  - Suite : étape C sur les sphères de calibration puis `moka_pot`. Avant, rapporter les forces de reflet
    candidates à l'échelle des images réelles, qui est arbitraire.

### E011. Donner un matériau à tous les points : coupe de graphe sur les voisins (Q16)

- Question ou hypothèse : les points non identifiables (sans reflet assez proche) et les points jamais vus peuvent-ils
  recevoir le bon matériau de leurs voisins ? Les encadrants refusent les zones « incertaines » (Q16).
- Critères, fixés avant le réglage : `lam` choisi sur une seule scène (`rock`, bandes, défauts réalistes, graine 0),
  puis vérifié sans retouche sur 12 autres scènes : autres tirages, diffus hors famille, découpage en taches de
  Voronoï, `sneakers` en d4, `lego` en d8, et un matériau minoritaire de 3 % de la surface.
- Auteur et branche : xelema, avec un agent, `exp/E011-E013-chaine-complete`.
- Données : tables `rock_d8_50000`, `sneakers_d4_50000`, `lego_d8_50000`, 5 000 points tirés dans chacune, valeurs
  simulées aux angles réels (même simulateur que E010). Rugosités plantées 0,1, 0,3 et 0,6, hors de la grille des
  candidats depuis son élargissement (0,01 à 0,8 en 19 valeurs). Correction d'E015 : 0,3 et 0,6 restent à 0,7 % et
  4 % d'une valeur de la grille (0,302 et 0,627).
- Méthode et paramètres : commit `ddd7b4a`, processeur seul, environ 25 minutes.

  ```
  uv run python -m matseg.tous_les_points
  ```

  - Coût de chaque matériau pour chaque point en nats : log-vraisemblance profilée d'un bruit gaussien d'écart
    inconnu, n/2 log(résidu / meilleur résidu) (`ajustement.vraisemblance`). Un point qui ne départage rien pèse peu.
  - Modèle de Potts sur le graphe des 10 plus proches voisins : chaque arête entre deux matériaux coûte `lam` nats.
  - Minimisation par α-expansion (Boykov, Veksler et Zabih, 2001), coupes exactes avec le flot de scipy
    (`ajustement.couper`). Vérifiée par force brute sur de petits graphes (`tests/test_chaine.py`).
  - Après la coupe, un matériau qui garde moins de 1 % des points est retiré et la coupe refaite (E014).
- Métriques : ARI entre les étiquettes et les matériaux plantés, sur tous les points, sur les points vus, sur les
  points non identifiables (Q18) et par couleur. Nombre de matériaux trouvé.
- Sorties : `runs/E011_tous_les_points/tous_les_points.json`.
- Essai écarté : un champ moyen (optimisation point par point). Il ne montait l'ARI de tous les points que de 0,80 à
  0,86 sur la scène de réglage. Diagnostic : les erreurs forment une seule grande région sans reflet (254 points
  reliés, 2 % de voisins identifiables) qui penche faiblement mais toujours vers le même mauvais matériau. Un
  algorithme local ne la retourne pas. L'α-expansion la retourne en bloc.
- Résultats, ARI sur tous les points (vus ou non), `lam` = 3 :

  | Scène | Sans coupe | Avec coupe | Points vus | Non identifiables | Couleur noire |
  |---|---|---|---|---|---|
  | `rock`, bandes, graine 0 (réglage) | 0,80 | 0,99 | 0,99 | 0,95 | 1,00 |
  | `rock`, bandes, graines 1 à 3 | 0,75 à 0,90 | 0,97 à 0,99 | 0,97 à 0,99 | 0,94 à 0,95 | 0,92 à 1,00 |
  | `rock`, bandes, diffus hors famille | 0,87 | 0,96 | 0,96 | 0,78 | 0,98 |
  | `rock`, taches, graines 5 et 6 | 0,78 et 0,81 | 0,93 et 0,96 | 0,93 et 0,96 | 0,67 et 0,81 | 0,99 et 0,97 |
  | `sneakers` d4, bandes et taches | 0,63 et 0,64 | 0,97 et 0,92 | 0,97 et 0,92 | 0,93 et 0,77 | 0,95 et 0,86 |
  | `lego` d8, bandes et taches | 0,85 et 0,71 | 0,98 et 0,97 | 0,98 et 0,97 | 0,96 et 0,95 | 0,96 et 0,98 |
  | `rock`, matériau minoritaire de 3 %, graines 8 et 9 | 0,22 et 0,00 | 0,27 et 0,00 | 0,26 et 0,00 | | |

  - Le nombre de matériaux est juste dans les 11 scènes à 3 matériaux.
  - `lam` : plateau de 1 à 10 sur presque toutes les scènes. À 30, `sneakers` et les taches perdent jusqu'à 0,09.
- Conclusion et suite :
  - La coupe de graphe règle Q16 sur les régions étendues : tout point reçoit un matériau, et l'ARI de tous les
    points passe de 0,63 à 0,90 sans coupe à 0,92 à 0,99 avec.
  - **Échec sur un matériau minoritaire de 3 % de la surface.** Sur un tirage, il n'est pas trouvé (un seul
    matériau). Sur l'autre, il est trouvé mais mal placé (ARI 0,27). Un petit élément (vis, étiquette, joint)
    n'est donc pas segmenté de façon fiable. Cause probable : le gain minimal de 5 % est relatif au résidu total,
    qu'une petite zone ne fait presque pas bouger (même dilution qu'en E013 et E014).
  - Les taches petites dans une zone sans reflet restent difficiles (non identifiables : 0,67 à 0,81).
  - Le graphe relie des points proches dans l'espace, pas sur la surface : il peut traverser un espace mince entre
    deux parties d'un objet. Un graphe sur le maillage serait plus juste.
  - Le simulateur reste celui d'E010 (même famille GGX que le modèle ajusté). Les chiffres sont donc optimistes.

### E012. Métaux colorés en simulation : or contre acier, métal contre plastique noir brillant (Q14, S16)

- Question ou hypothèse : avec des candidats métal (aucun diffus, reflet coloré par canal) et des diélectriques
  (reflet gris d'au plus F0 = 0,25, diffus libre), la chaîne sépare-t-elle deux métaux de même rugosité et de
  couleurs différentes, sans que la couleur diffuse des plastiques pèse ?
- Critères, fixés avant : la scène piège diélectrique d'E010 ne doit pas se dégrader. Or contre acier, et métal
  contre plastique noir brillant, doivent être séparés. Un objet tout en aluminium doit rester d'un seul matériau.
- Auteur et branche : xelema, avec un agent, `exp/E011-E013-chaine-complete`.
- Données : tables `rock_d8_50000` et `sneakers_d4_50000`, 5 000 points, valeurs simulées en réflectance absolue.
  Diélectriques : diffus coloré (3 bandes croisées) et reflet gris de F0 0,04. Métaux : pas de diffus, F0 de la
  littérature (or 1,0, 0,78, 0,34, cuivre 0,95, 0,64, 0,54, acier 0,56, 0,57, 0,58, aluminium 0,91, 0,92, 0,92).
  Défauts réalistes d'E010. Variante « queue » : 30 % du lobe remplacé par un lobe deux fois plus large, hors du
  modèle ajusté.
- Méthode et paramètres : commit `ddd7b4a`, chaîne complète (`matseg/chaine.py`), environ 25 minutes.

  ```
  uv run python -m matseg.metaux
  ```

  - Normales : pour un point que le diffus n'explique pas (résidu mat au-dessus de 0,3, cas d'un métal), la normale
    vient du centre de son reflet. Log(intensité) est ajusté par une parabole de révolution autour du pic, en
    coordonnées de la bissectrice (`diffus.normales_reflet`). Sans cela, les normales des métaux, affinées sur un
    diffus qui n'existe pas, s'écartaient de 14° en médiane et or contre acier donnait un ARI de 0. Avec, l'écart
    tombe à 0,2° (contre 5° pour le maillage), sur les métaux comme sur les diélectriques.
- Métriques : ARI sur tous les points après la coupe de graphe, nombre de matériaux trouvé.
- Sorties : `runs/E012_metaux/metaux.json`.
- Résultats, ARI sur tous les points après la coupe de graphe :

  | Scène | Vrai | Sans métaux | Avec métaux | Matériaux trouvés avec métaux |
  |---|---|---|---|---|
  | piège diélectrique (E010) | 3 | 0,990 | 0,990 | les 3 rugosités, F0 0,042 |
  | or contre acier | 2 | 0,525 | 0,839 (3 trouvés) | or (1,08, 0,81, 0,39), acier (0,60), un diélectrique en trop |
  | or contre acier, lobe hors modèle | 2 | 0,910 | 0,997 | or (1,08, 0,81, 0,34), acier (0,60) |
  | cuivre contre or | 2 | 0,000 | 0,020 | un métal entre les deux et un diélectrique |
  | plastique noir brillant contre acier | 2 | 0,993 | 0,915 | plastique (0,042), acier (0,60, métal) |
  | 4 matériaux (or, acier, 2 plastiques) | 4 | 0,895 | 0,987 | les 4, métaux reconnus |
  | 4 matériaux, lobe hors modèle | 4 | 0,498 | 0,959 | les 4 |
  | 4 matériaux sur `sneakers` | 4 | 0,542 | 0,957 | les 4 |
  | piège diélectrique sur `sneakers` | 3 | 0,978 | 0,978 | les 3 |
  | aluminium seul, avec et sans lobe hors modèle | 1 | 3 trouvés | 3 trouvés | aluminium (0,93) et 2 matériaux en trop |

- Conclusion et suite :
  - Les métaux colorés marchent quand leurs couleurs sont nettement différentes (or contre acier, 4 matériaux),
    et la couleur diffuse ne fuit pas : la scène piège ne bouge pas.
  - **Échecs** : cuivre contre or (couleurs trop proches à cette précision de normale), aluminium seul découpé en
    3, un matériau de trop sur or contre acier. Les matériaux en trop sont des diélectriques ou des métaux
    gris de F0 plus faible. Ils couvrent des zones étendues et survivent à l'élagage de 1 % après la coupe. Cause
    probable : les points dont la normale par le reflet échoue (15 % environ sur les métaux) sont mal expliqués
    par le vrai matériau, et un second matériau les absorbe.
  - Le métal fait un peu reculer la scène plastique noir contre acier (0,993 à 0,915).
  - Rappel : simulation de la même famille que le modèle (relecture du 2026-12-12). Et sur le réel, le métal poli de
    `moka_pot` n'est pas reconnu (E013).
  - Suite : affiner la normale de chaque point avec le matériau retenu, puis refaire les coûts (une alternance
    matériau et normale). Elle devrait retirer une partie des matériaux en trop.

### E013. Étape C, premier passage sur le réel : sphères de calibration, `rock`, `moka_pot`

- Question ou hypothèse : sur de vraies images, la chaîne donne-t-elle le bon nombre de matériaux pour des objets
  de réponse connue ? Critères de la proposition et de `docs/martine.md`, antérieurs à l'essai : `rock` d'un seul
  matériau, sphère mate et boule de billard vernie séparées, métal et plastique noir de `moka_pot` séparés.
- Auteur et branche : xelema, avec un agent, `exp/E011-E013-chaine-complete`.
- Données :
  - sphères : 20 vues × 30 LED en pleine résolution, découpées autour du masque et réduites d'un facteur 4 par nos
    soins (`matseg/spheres.py`), sphère ajustée de `sphere.json`, normales exactes, 20 000 points par sphère
  - `rock` : table `rock_d8_50000`. `moka_pot` : table `moka_pot_d8_50000`, construite ce jour (2 min 50 s).
    20 000 points tirés dans chacune.
- Méthode et paramètres : commit `ddd7b4a`, chaîne complète (`matseg/chaine.py`), avec les métaux.

  ```
  uv run python -m matseg.spheres                       # images réduites et tables des sphères, 15 minutes
  uv run python -m matseg.echelle                       # échelle absolue et couleur des LED
  uv run python -m matseg.etape_c rock_d8 --points 20000
  uv run python -m matseg.etape_c moka_pot_d8 --points 20000
  uv run python -m matseg.etape_c sphere_lambertian sphere_specular --points 20000
  ```

  Depuis le commit `1839fc5` (chaîne révisée par défaut), ajouter `--chaine origine` aux trois commandes `etape_c`
  pour rejouer cette fiche.

- Vérifications de la chaîne sur les sphères, dont la forme est exacte :
  - le centre de la sphère projeté retombe sur celui de `sphere.json` à moins de 0,001 pixel dans les 40 vues
  - normale par stéréophotométrie de Lambert contre normale exacte, sphère mate : 1,4° en médiane. La calibration
    de MARTINE annonce 1,04°. Avec un diffus d'Oren-Nayar de rugosité 0,3 imposé, l'écart monte à 6°, d'où
    l'importance de choisir cette rugosité par le résidu, comme le fait la chaîne (elle prend 0 ici)
  - gain mesure sur prédiction de chaque LED, normales exactes : 1,00 ± 0,01, sauf la LED 24 (0,96)
- Échelle absolue (`matseg/echelle.py`) :
  - Essai écarté : comparer l'énergie du reflet de la boule à celle d'un vernis de F0 connu. Les reflets de la
    boule saturent en pleine résolution, de 30 à 212 pixels à 1,0 dans les 5 cas regardés. L'énergie mesurée est
    tronquée, et le F0 apparent varie de 0,04 à 0,37 d'une LED à l'autre.
  - Retenu : albédo de la sphère mate, 4,29 en unités de rvb/E sur le rouge, supposé valoir 0,75 (non mesuré,
    plage plausible 0,6 à 0,9). Échelle : 0,175. Contrôle : le diffus de la boule sort à (0,78, 0,59, 0,20), une
    boule jaune.
  - Couleur de la lumière des LED, mesurée sur les pics de la boule où le reflet vaut au moins 3 fois le diffus
    (568 mesures) : (1,125, 1,025, 0,85). La couleur se resserre quand le seuil monte : la LED est un peu chaude
    après la balance des blancs de la caméra. Les canaux sont égalisés pour que le reflet d'un diélectrique soit
    gris (`ECHELLE_RVB`), sans quoi un plastique passerait pour un métal coloré.
    Note du 2026-12-12 (E015) : au commit `ddd7b4a`, `etape_c` appliquait l'échelle scalaire `ECHELLE`. Les
    chiffres réels de cette fiche sont donc sans égalisation des canaux. Seule la chaîne révisée égalise.
- Métriques : nombre de matériaux trouvé contre le nombre attendu, et description des matériaux trouvés.
- Sorties : `runs/E013_etape_c/` (un `.json`, un `.png` et les étiquettes par objet) et
  `runs/E013_echelle/echelle.json`.
- Résultats :

  | Objet | Attendu | Trouvé | Matériaux trouvés (rugosité, F0, métal) |
  |---|---|---|---|
  | `rock` | 1 | 1 | mat, sans reflet. Gain d'un 2e matériau : 0,008 |
  | Sphère mate + boule vernie | 2 | 1 | (0,39, 0,042, diélectrique). Gain d'un 2e : 0,016 |
  | `moka_pot` | 2 (aluminium, plastique noir) | 2, mais faux | (0,39, 0,042) et (0,30, 0,084), deux diélectriques |

  - `moka_pot` : la coupure ne passe pas entre la poignée et le corps. La poignée tombe avec le bas du corps, le
    haut du corps forme l'autre groupe. Les deux zones suivent l'orientation des facettes, pas la matière.
    L'aluminium n'est pas reconnu comme métal. Planche : `runs/E013_etape_c/moka_pot_d8.png`.
  - Sphères : l'information existe dans les mesures. Avec les normales exactes, les mesures à moins de 2° du reflet
    valent en moyenne 2,2 fois le diffus sur la boule, contre 0,07 sur la sphère mate, et 465 points de la boule ont
    au moins une mesure à plus de 3 fois le diffus, contre aucun sur la sphère mate.
- Conclusion et suite :
  - **Ce qui marche sur le réel** : un objet mat d'une seule matière reste d'un seul matériau. La chaîne de mesure
    est juste à 1,4° sur une forme exacte. Réserve d'E015 : `rock` en 1 matériau ne prouve rien seul, la chaîne
    d'origine répond 1 matériau dès que des ombres sont manquées.
  - **Ce qui ne marche pas : les reflets nets.** Le reflet de la boule fait 1 à 2° de large, moins que la précision
    des normales (1,4°). Il est aussi plus petit qu'un pixel, et saturé en pleine résolution. Le lobe prédit tombe
    donc à côté du pic, et l'ajustement n'explique rien. Le métal poli de `moka_pot` est dans le même cas. Son
    énergie de reflet échappe à la mesure par point, et il sort en diélectrique de F0 0,04 à 0,08 au lieu de 0,9.
  - Une grille de rugosité étendue jusqu'à 0,01 ne suffit pas. Prendre la normale au pic le plus fort n'a pas aidé
    non plus, et a dégradé les plastiques noirs simulés (E014).
  - L'écart de 7 % entre le diffus mesuré et celui de Lambert près de la direction du reflet, sur la sphère mate,
    a la couleur de son albédo. C'est donc du diffus, pas un reflet : sous ce dôme, la direction du reflet est
    aussi celle de la rétrodiffusion. Cet écart domine le résidu, et les pics rares de la boule n'y pèsent pas
    plus qu'une mesure ordinaire.
  - Suite : ces objets demandent d'autres mesures du reflet net plutôt qu'un réglage. Pistes : images en d4 ou d2
    pour les zones brillantes, saturation détectée en pleine résolution, une statistique de pics par point qui ne
    dépend pas de la normale, un diffus qui modélise la rétrodiffusion.

### E014. Nombre de matériaux : quel critère, en simulation et sur des objets réels de réponse connue

- Question ou hypothèse : le gain minimal de résidu d'E010 donne-t-il le bon nombre de matériaux sur les scènes
  métal et sur le réel ? Deux autres critères sont comparés : un coût en log par point (chaque point pèse autant)
  et un support (nombre de points dont le résidu baisse d'au moins 1,5 fois quand on ajoute le matériau).
- Auteur et branche : xelema, avec un agent, `exp/E011-E013-chaine-complete`.
- Données : 6 scènes simulées sur `rock` (5 000 points), `rock` réel, les deux sphères seules et ensemble
  (10 000 points par objet).
- Méthode et paramètres : commit `139b582`, avec une version des normales qui prenait la bissectrice du pic le plus
  fort pour les points à pic net (retirée ensuite, voir la conclusion).

  ```
  uv run python -m matseg.nombre_de_materiaux
  ```

- Métriques : gain de résidu de chaque matériau ajouté, support, nombre de matériaux retenu par chaque critère.
- Sorties : `runs/E014_nombre/nombre.json`.
- Résultats (gains bruts, comme en E010, et supports) :

  | Scène | Vrai | Gains bruts des ajouts 1 à 4 | Supports |
  |---|---|---|---|
  | piège à 3 rugosités | 3 | 1,02, 0,29, 0,005, 0,004 | 1 583, 902, 4, 18 |
  | un seul matériau | 1 | 0,005, 0,002 | 0, 0 |
  | 4 matériaux dont or et acier | 4 | 21, 4,3, 0,33, 0,055 | 3 697, 2 379, 654, 37 |
  | aluminium seul | 1 | 41, 0,47, 0,07, 0,07 | 4 397, 305, 123, 90 |
  | or contre acier | 2 | 24, 5,6, 0,12, 0,03 | 4 345, 4 393, 168, 49 |
  | plastique noir brillant contre acier | 2 | 18, 0,52, 0,07, 0,01 | 3 053, 891, 110, 19 |
  | `rock` réel | 1 | 0,008, 0,001 | 0, 0 |
  | sphère mate, puis boule seule | 1 et 1 | 0,023 et 0,016 | 0 et 3 |
  | les deux sphères ensemble | 2 | 0,012, 0,011 | 5, 0 |

  Le premier ajout passe d'un seul matériau à deux. Le gain du premier ajout est relatif au résidu à 6 matériaux.
- Conclusion et suite :
  - Avec le gain brut et le seuil de 0,05, les scènes à diélectriques et les objets réels d'un seul matériau sont
    justes. Les scènes métal comptent un ou deux matériaux de trop, qui couvrent 2 à 6 % des points.
  - Le support ne fait pas mieux. Aucun seuil ne sépare à la fois les vrais ajouts (654 points dans la scène à 4
    matériaux) et les faux (305 sur l'aluminium seul).
  - Le coût en log par point est écarté : sur or contre acier, il sépare d'abord le métal d'un faux diélectrique
    large au lieu de séparer l'or de l'acier.
  - Décision : garder le gain brut d'E010, et retirer après la coupe de graphe tout matériau qui garde moins de 1 %
    des points (E011). Cet élagage ne suffit pas : sur les métaux simulés, les matériaux en trop couvrent des zones
    étendues et restent (E012). Le nombre de matériaux sur les métaux reste un problème ouvert.
  - Aucun critère ne trouve les deux sphères. Ce n'est pas un problème de seuil (E013).
  - Les normales par le pic le plus fort, utilisées dans cette expérience, ont ensuite été retirées : elles
    faisaient tomber l'ARI des points noirs de `lego` simulé de 0,96 à 0,64 (contrôle du 2026-12-12, scène bandes,
    graine 7). Les chiffres de ce tableau sur les métaux en dépendent un peu (2 à 17 % des points normés par le pic).

### E015. Revue critique de la chaîne : rejeu, essais par maillon, contrôle hors famille

- Question ou hypothèse : les chiffres d'E011 à E013 se reproduisent-ils ? Chaque maillon de `chaine.py` est-il le
  meilleur choix raisonnable ? Les résultats de simulation tiennent-ils hors de la famille du modèle ajusté ?
- Critères, fixés avant : un rejeu doit redonner les sorties des fiches. Un maillon est « à revoir » dès qu'un
  contre-exemple est mesuré. Le contrôle hors famille est construit avant tout changement de la chaîne, ses défauts
  sont calés sur des mesures réelles, et il ne sert à aucun réglage.
- Auteur et branche : xelema, avec un agent, `exp/E015-revue-et-gpu`. Une relecture indépendante du code par un second
  agent, à qui on a donné le code et les questions sans nos conclusions, a rejoint les constats 1, 2, 5 et 6.
- Données : tables `rock_d8_50000`, `lego_d8_50000`, `sneakers_d4_50000`, `moka_pot_d8_50000` et les deux sphères.
  5 000 points par scène simulée.
- Méthode et paramètres : commit `7accb1d` pour le banc et le contrôle, commit `0bce735` pour `matseg.revue`.

  ```
  uv run python -m matseg.tous_les_points --sortie runs/E015_rejeu/E011     # rejeu d'E011
  uv run python -m matseg.metaux --sortie runs/E015_rejeu/E012              # rejeu d'E012
  uv run python -m matseg.etape_c rock_d8 --points 20000 --sortie runs/E015_rejeu/E013
  uv run python -m matseg.etape_c moka_pot_d8 --points 20000 --sortie runs/E015_rejeu/E013
  uv run python -m matseg.etape_c sphere_lambertian sphere_specular --points 20000 --sortie runs/E015_rejeu/E013
  uv run python -m matseg.banc --nom reference       # chaîne d'origine sur les 35 scènes du banc
  uv run python -m matseg.revue                      # essais par maillon
  ```

  Depuis le commit `1839fc5` (chaîne révisée par défaut), ajouter `--chaine origine` aux trois commandes `etape_c`.

  - `matseg/banc.py` : toutes les scènes de contrôle au même endroit. Chaque scène est préparée une fois (coûts des
    candidats), mise en cache, puis les variantes d'étiquetage se comparent en quelques secondes.
  - `matseg/hors_famille.py` : simulateur de contrôle. Lobe de Beckmann, masquage en V, Fresnel de Schlick, erreurs
    de normales corrélées dans l'espace, diffus qui baisse aux angles rasants, 1 % d'ombres manquées. Rugosités et
    forces de reflet hors de la grille des candidats.
- Métriques : identité des sorties rejouées, ARI sur tous les points et nombre de matériaux sur le banc, une preuve
  chiffrée par maillon.
- Sorties : `runs/E015_rejeu/`, `runs/E015_banc/reference.json` et `reference_hf.json`,
  `runs/E015_revue/revue.json`.
- Résultats :
  - **Les fiches se reproduisent.** Rejeux d'E011 (13 scènes), d'E012 (11 scènes) et d'E013 (3 objets) identiques
    aux sorties d'origine, étiquettes comprises.
  - **Le contrôle hors famille fait tomber la chaîne.** Sur 3 bandes de rugosité, elle trouve 1 matériau (ARI 0).
    Un seul défaut à la fois, même scène :

    | Défaut ajouté à une simulation dans la famille | Matériaux trouvés | ARI |
    |---|---|---|
    | aucun | 3 | 0,96 |
    | normales corrélées dans l'espace | 3 | 0,96 |
    | lobe de Beckmann | 3 | 0,95 |
    | Fresnel de Schlick | 3 | 0,96 |
    | diffus calé sur la boule réelle (18 % de moins à n·l = 0,2) | 3 | 0,90 |
    | diffus d'Ashikhmin et Shirley (59 % de moins à n·l = 0,2) | 2 | 0,05 |
    | 1 % d'ombres manquées (mesure à 0,2 fois sa valeur) | 1 | 0,00 |
    | tous les défauts du contrôle retenu | 1 | 0,00 |

    Ces deux défauts sont-ils réalistes ? Mesuré sur le réel : 0,15 % (`rock`) à 1,8 % (`lego`) des mesures dites
    valides tombent sous 0,3 fois la prédiction mate, donc 1 % d'ombres manquées est réaliste. Le diffus
    d'Ashikhmin et Shirley perd 59 % à n·l = 0,2, alors que la boule vernie réelle perd 18 % et `rock` 13 % : il
    est trop sévère, et sous lui les étiquettes suivent la couleur (ARI de 0,32 contre les bandes de couleur). Le
    contrôle retenu utilise donc un diffus calé sur la boule (18 % à 0,2, 9 % à 0,3), et la version d'Ashikhmin et
    Shirley reste comme variante sévère (`hfs`). Ce sont les ombres manquées qui font tomber la chaîne.
  - **Maillon par maillon :**

    | Maillon | Verdict | Preuve |
    |---|---|---|
    | 1. Rugosité du diffus | Bon choix | Sur le contrôle, la rugosité retenue par le résidu est celle qui donne les meilleures normales : 2,6° d'erreur médiane, contre 5,3° à 10,5° pour les trois autres |
    | 2. Normales | À revoir | Fixées avant de connaître le matériau. 15 % des points des métaux gardent la normale du maillage, fausse de 5°. Sur la boule, géométrie exacte, la chaîne s'écarte de 2,8° en médiane, plus que la largeur du reflet |
    | 3. Coût des candidats | À revoir | Poids 1 / (mesure + 0,02)² : un pic prédit sur une mesure sombre coûte jusqu'à 2 500 fois plus qu'un pic mesuré et manqué. 1 % d'ombres manquées suffit à tout fausser. Mesures saturées jetées : sur la boule, 93 % des mesures à moins de 0,5° du reflet, qui valent 12,7 fois le diffus |
    | 3 bis. Couleur éliminée | Bon choix | ARI des étiquettes contre les bandes de couleur : 0,00 à 0,02 sur les bandes. Jusqu'à 0,14 sur les taches, où couleur et matériau sont corrélés par construction |
    | 4. Regroupement glouton | Bon choix avec réserve | Retrouve les matériaux plantés dans la famille. Réserve : il minimise la somme brute des résidus, pas le coût en nats de l'étiquetage |
    | 5. Nombre de matériaux | À revoir | Aucun seuil de gain ne convient partout : les diélectriques demandent moins de 0,055, les métaux plus de 0,14 à 2,8, le contrôle moins de 0,03. Le choix de `K_MAX` (4, 6 ou 8) ne change rien |
    | 6. Coût en nats | À revoir | Bien ordonné dans la famille : les points faux avant la coupe ont 0,2 à 1,7 nat de marge, les justes 60 à 390. Sur-confiant dès que le modèle est faux : 230 à 1 400 nats de marge sur des points faux (cuivre contre or, contrôle). Compte les mesures et non les canaux |
    | 7. Coupe de graphe | Bon choix | Vérifiée par force brute. Plateau de `lam` de 1 à 10 confirmé sur 24 scènes |
    | 7 bis. Graphe de voisins | À revoir | Arêtes entre deux points de normales opposées, donc sur deux faces d'une paroi : 0 % sur `rock`, 2,7 % sur `moka_pot`, 5,9 % sur `sneakers`, 11,2 % sur `lego`, à 5 000 points |
    | 8. Élagage à 1 % | À revoir | Rejette par construction tout matériau sous 1 %, et ne retire pas les matériaux en trop des métaux, qui couvrent 2 à 12 % (E014 relevait 2 à 6 %, écart non expliqué) |

  - **Autres constats.**
    - `rock` réel en 1 matériau ne prouve rien : avec des ombres manquées, la chaîne répond 1 matériau à tout.
    - `etape_c.py` applique l'échelle scalaire `ECHELLE`. La fiche E013 dit que les canaux sont égalisés
      (`ECHELLE_RVB`), ce qui n'est vrai que dans `nombre_de_materiaux.py`.
    - Les rugosités simulées 0,3 et 0,6 sont à 0,7 % et 4 % d'une valeur de la grille (0,302 et 0,627), et F0 = 0,04
      à 4 % (0,0416). La fiche E011 les dit « hors de la grille ».
    - E010 mesure l'ARI avec le vrai nombre de matériaux (`etape_b.py`, `evaluer`). La chaîne complète l'estime.
    - Un coût nul donne un log infini, remplacé par 0 (`ajustement.vraisemblance`) : le point le mieux expliqué
      devient neutre. Rare.
    - Aucune fuite de la vérité terrain vers la méthode n'a été trouvée : `d` et `m` ne contiennent que des mesures.
    - Le masque `specular` de MARTINE sur `moka_pot` ne couvre que le couvercle poli. Ce n'est pas une étiquette de
      matériau.
- Conclusion et suite :
  - Les chiffres d'E011 et d'E012 sont justes mais ne valent que dans la famille du modèle. Deux défauts réalistes,
    des ombres manquées et un diffus qui baisse aux angles rasants, suffisent à ramener la chaîne à 1 matériau.
  - Trois maillons portent les échecs connus : le poids des mesures (3), les normales (2) et la décision du nombre
    de matériaux (5, 6, 8). Suite : E016.
  - Le contrôle hors famille reste une simulation par point. Il ne remplace pas un rendu Blender.

### E016. Chaîne révisée : coûts robustes, normale affinée par matériau, énergie unique

- Question ou hypothèse : les trois défauts relevés par la revue (E015) expliquent-ils les échecs connus ? Hypothèse :
  un poids symétrique qui écarte les ombres manquées, les mesures saturées prises comme bornes basses, une normale
  affinée pour chaque matériau retenu, et un nombre de matériaux décidé par la même énergie que l'étiquetage
  retirent les matériaux en trop des métaux, tiennent hors de la famille du modèle et voient les reflets nets.
- Auteur et branche : xelema, avec un agent, `exp/E015-revue-et-gpu`.
- Critères, **figés le 2026-12-12 avant de lancer le banc complet** (commit de cette fiche). Trois scènes avaient déjà
  été vues avec les nouveaux coûts : la scène de réglage, `hf | rock d8 | bandes | graine 20` (3 matériaux, ARI
  0,77) et `e012 | rock d8 | un_seul_alu | queue 0.0 | graine 0` (retrait du 2e matériau à 7,5 nats par point).
  - Réglage : une seule scène, `e011 | rock d8 | bandes | realiste | graine 0`, et un seul réglage, le seuil de
    retrait d'un matériau. Règle fixée d'avance : le milieu géométrique de la plage qui donne 3 matériaux sur cette
    scène, soit 0,047 (plage de 0,008 à 0,276, en baisse moyenne du log du résidu). Les autres constantes ne sont
    pas réglées sur une scène : 3 écarts-types robustes pour écarter une mesure sombre (convention), 2° d'écart-type
    a priori sur la normale (entre 1,4° et 2,8° mesurés sur les deux sphères), grille de normales à 2,5° et 5°
    (erreur du maillage simulée), lobe « net » sous 0,06 de rugosité, pic cherché à moins de 6° de la normale.
  - Sans régression, sinon le changement n'est pas gardé : sur les 11 scènes à 3 matériaux d'E011, 3 matériaux et un
    ARI sur tous les points au moins égal à la référence moins 0,02, et le plus faible ARI par couleur au moins
    égal à la référence moins 0,03. Sur les scènes d'E012 déjà justes (piège, 4 matériaux, or contre acier avec lobe
    hors modèle, plastique noir contre acier) : même règle. `rock` réel : 1 matériau.
  - Réussite sur les échecs connus : aluminium seul (2 scènes) en 1 matériau. Or contre acier en 2 matériaux, ARI
    d'au moins 0,95. Matériau minoritaire (2 scènes d'E011, 1 hors famille) : 2 matériaux et ARI d'au moins 0,5.
  - Réussite hors famille (scènes jamais utilisées pour régler) : bon nombre de matériaux partout, ARI d'au moins
    0,8 sur les scènes à plusieurs matériaux.
  - Fuite de la couleur : ARI des étiquettes contre les bandes de couleur sous 0,05 partout.
  - Réel : les deux sphères ensemble en 2 matériaux, au moins 90 % des points de chaque sphère dans son matériau.
    `moka_pot` : ARI d'au moins 0,5 contre une annotation géométrique approximative (poignée et bouton en plastique
    contre le reste en métal), et au moins un matériau reconnu comme métal.
  - Non visé : cuivre contre or. Rapporté quand même.
- Seconde règle de décision, **ajoutée le 2026-12-12 en cours d'expérience** (commit `4a27738`). Scènes vues à ce
  moment : les 13 scènes d'E011, `e012 | rock d8 | un_seul_alu | queue 0.0 | graine 0` (lobe dans le modèle) et
  `hf | rock d8 | bandes | graine 20`. Les autres scènes d'E012, les
  autres scènes hors famille et le réel n'avaient pas été regardés.
  - Constat qui la motive : avec la règle figée, appelée règle A dans la suite (coût de retrait moyenné sur
    tous les points, seuil 0,047), le
    matériau minoritaire reste rejeté (coûts de 0,045 et 0,020), alors que la coupe le délimite bien : à 2 matériaux,
    150 points sur 150 et un ARI de 0,99 et 0,97. Un matériau de 3 % ne peut pas peser 5 % d'une moyenne sur tout
    l'objet.
  - Règle B : le coût de retrait est rapporté aux seuls points que le matériau étiquette. Un matériau est gardé s'il
    baisse le log du résidu de ses propres points d'au moins `SEUIL_PAR_POINT_PRIS` en moyenne, quelle que soit sa
    surface.
  - Seuil : même règle que la première, sur la même scène de réglage et sur elle seule. Faux matériaux à 0,037 et
    0,170, vrais à 0,833 et 1,010. Milieu géométrique de la plage : 0,376.
  - Ce que la règle B a déjà vu, donc ce qui ne la contrôle plus : les deux scènes minoritaires d'E011 (0,635 et
    1,495) et l'aluminium seul (faux matériaux à 0,227 au plus). Contrôles restants, sans retouche : les 10 autres
    scènes d'E012, les 10 autres scènes hors famille dont une minoritaire, et le réel.
  - Les résultats des deux règles sont rapportés. Les critères de réussite ne changent pas.
- Données : les 35 scènes du banc (5 000 points), et les tables réelles entières de `rock` et `moka_pot` (50 000
  points) et des deux sphères (40 000 points).
- Méthode et paramètres : coûts au commit `d1aaeb4` (`matseg/calcul.py`), calculés sur un GPU L40S de Modal (E017).
  Étiquetage sur ce PC, au commit `0bce735`.

  ```
  uv run python -m matseg.banc --extraire      # extraits des tirages du banc, dans derived/extraits/
  modal volume put matseg-extraits $MATERIALS_SEG_DATA/derived/extraits/banc_rock_d8_5000.npz banc_rock_d8_5000.npz
  modal volume put matseg-extraits $MATERIALS_SEG_DATA/derived/extraits/banc_lego_d8_5000.npz banc_lego_d8_5000.npz
  modal volume put matseg-extraits $MATERIALS_SEG_DATA/derived/extraits/banc_sneakers_d4_5000.npz banc_sneakers_d4_5000.npz
  GPU=L40S modal run modal_vitesse.py python -m matseg.banc --version robuste --device cuda --procs 1 --nom robuste
  modal volume get matseg-sorties E015_cache runs/gpu
  cp runs/gpu/E015_cache/*_robuste.pkl runs/E015_cache/
  uv run python -m matseg.banc --version robuste --procs 1 --nom robuste        # étiquetage, 1 minute
  GPU=L40S modal run modal_vitesse.py python -m matseg.vitesse revisee rock_d8 moka_pot_d8 sphere_lambertian+sphere_specular --device cuda --sortie runs/E016_gpu
  uv run python -m matseg.bilan                # étiquetage du réel, figures, bilan.json
  uv run pytest
  ```

  Depuis le 2026-12-15, `matseg.bilan` note `moka_pot` contre `labels_3`. L'ARI de 0,08 de cette fiche est celui
  de l'annotation géométrique (`annoter_moka`). Pour le rejouer :
  `uv run python -m matseg.etape_c moka_pot_d8 --points 20000 --verite geometrique` (champ `ari_verite`).

  Sans GPU : `uv run python -m matseg.banc --version robuste --procs 2`, environ une heure sur ce PC.
  Les commandes `modal` sont écrites pour Git Bash, avec `MSYS_NO_PATHCONV=1` exporté avant `modal volume put`.
  Les trois lignes `modal volume put` et la ligne `cp` sont reconstituées d'après `matseg/banc.py`,
  `modal_vitesse.py` et les fichiers présents : la séance ne les avait pas notées.

  - Coûts (`calcul.preparer_robuste`) : un premier ajustement avec les poids d'origine donne le meilleur candidat de
    chaque point. Le poids de chaque mesure devient 1 / (max(mesure, prédiction) + 0,02)², et une mesure en dessous
    de la prédiction est écartée progressivement au-delà de 3 écarts-types robustes du résidu de l'objet. Une
    mesure saturée ne coûte que si la prédiction passe sous sa valeur. Les lobes de rugosité inférieure à 0,06 sont
    aussi essayés à la normale du pic le plus fort. Le regroupement glouton d'E010 propose 6 matériaux. Pour chacun,
    la normale de chaque point est affinée sur 22 directions (la base, 6 à 2,5°, 12 à 5°, 3 pics) avec un a priori
    d'écart de 2°, à poids et mesures fixés.
  - Étiquetage (`chaine.etiqueter_par_energie`) : coût en nats, coupe de graphe d'E011, puis retrait un à un du
    matériau dont le retrait coûte le moins d'énergie, tant que ce coût reste sous le seuil. Plus de gain minimal ni
    d'élagage à 1 %.
- Métriques : ARI sur tous les points, nombre de matériaux trouvé, plus faible ARI par couleur, ARI des étiquettes
  contre les bandes de couleur.
- Sorties : `runs/E015_banc/reference.json` et `robuste.json`, `runs/gpu/E016_gpu/`, `runs/E015_bilan/` (`bilan.json`,
  `avant_apres.png`, une planche par objet réel).
- Résultats, ARI sur tous les points :

    | Scène | Vrai | Avant : matériaux | Avant : ARI | Règle A : matériaux | Règle A : ARI | Règle B : matériaux | Règle B : ARI |
    |---|---|---|---|---|---|---|---|
    | E011, rock d8, bandes, graine 0 | 3 | 3 | 0,990 | 3 | 0,993 | 3 | 0,993 |
    | E011, rock d8, bandes, graine 1 | 3 | 3 | 0,990 | 3 | 0,968 | 3 | 0,968 |
    | E011, rock d8, bandes, graine 2 | 3 | 3 | 0,990 | 3 | 0,992 | 3 | 0,990 |
    | E011, rock d8, bandes, graine 3 | 3 | 3 | 0,966 | 3 | 0,992 | 3 | 0,992 |
    | E011, rock d8, bandes, diffus de Burley (hors famille d'E011), graine 4 | 3 | 3 | 0,962 | 3 | 0,953 | 3 | 0,953 |
    | E011, rock d8, taches, graine 5 | 3 | 3 | 0,928 | 3 | 0,930 | 3 | 0,930 |
    | E011, rock d8, taches, graine 6 | 3 | 3 | 0,960 | 3 | 0,969 | 3 | 0,969 |
    | E011, sneakers d4, bandes, graine 7 | 3 | 3 | 0,966 | 3 | 0,978 | 3 | 0,982 |
    | E011, sneakers d4, taches, graine 7 | 3 | 3 | 0,919 | 3 | 0,963 | 3 | 0,961 |
    | E011, lego d8, bandes, graine 7 | 3 | 3 | 0,977 | 3 | 0,992 | 2 | 0,451 |
    | E011, lego d8, taches, graine 7 | 3 | 3 | 0,975 | 3 | 0,993 | 2 | 0,453 |
    | E011, rock d8, minorite, graine 8 | 2 | 2 | 0,265 | 1 | 0,000 | 2 | 0,993 |
    | E011, rock d8, minorite, graine 9 | 2 | 1 | 0,000 | 1 | 0,000 | 2 | 0,968 |
    | E012, rock d8, piege dielectrique, graine 0 | 3 | 3 | 0,990 | 3 | 0,993 | 3 | 0,993 |
    | E012, rock d8, or contre acier, graine 0 | 2 | 3 | 0,839 | 2 | 1,000 | 2 | 1,000 |
    | E012, rock d8, cuivre contre or, graine 0 | 2 | 2 | 0,020 | 2 | 1,000 | 2 | 1,000 |
    | E012, rock d8, noir brillant contre acier, graine 0 | 2 | 2 | 0,915 | 2 | 0,953 | 2 | 0,953 |
    | E012, rock d8, quatre, graine 0 | 4 | 4 | 0,987 | 4 | 0,998 | 4 | 0,998 |
    | E012, rock d8, un seul alu, graine 0 | 1 | 3 | 0,000 | 1 | 1,000 | 2 | 0,000 |
    | E012, rock d8, or contre acier, lobe hors modèle, graine 1 | 2 | 2 | 0,997 | 3 | 0,755 | 2 | 1,000 |
    | E012, rock d8, quatre, lobe hors modèle, graine 1 | 4 | 4 | 0,959 | 5 | 0,863 | 5 | 0,863 |
    | E012, rock d8, un seul alu, lobe hors modèle, graine 1 | 1 | 3 | 0,000 | 2 | 0,000 | 2 | 0,000 |
    | E012, sneakers d4, quatre, graine 2 | 4 | 4 | 0,957 | 4 | 0,978 | 4 | 0,978 |
    | E012, sneakers d4, piege dielectrique, graine 2 | 3 | 3 | 0,978 | 3 | 0,983 | 3 | 0,982 |
    | hors famille, rock d8, bandes, graine 20 | 3 | 1 | 0,000 | 3 | 0,775 | 3 | 0,775 |
    | hors famille, rock d8, taches, graine 21 | 3 | 1 | 0,000 | 3 | 0,955 | 3 | 0,955 |
    | hors famille, rock d8, un seul, graine 22 | 1 | 1 | 1,000 | 1 | 1,000 | 1 | 1,000 |
    | hors famille, rock d8, or contre acier, graine 23 | 2 | 2 | 0,060 | 4 | 0,316 | 1 | 0,000 |
    | hors famille, rock d8, un seul alu, graine 24 | 1 | 2 | 0,000 | 2 | 0,000 | 2 | 0,000 |
    | hors famille, rock d8, quatre, graine 25 | 4 | 2 | 0,385 | 3 | 0,536 | 2 | 0,182 |
    | hors famille, rock d8, minorite, graine 26 | 2 | 1 | 0,000 | 1 | 0,000 | 1 | 0,000 |
    | hors famille, lego d8, bandes, graine 30 | 3 | 1 | 0,000 | 3 | 0,990 | 2 | 0,283 |
    | hors famille, sneakers d4, quatre, graine 31 | 4 | 2 | 0,248 | 3 | 0,498 | 3 | 0,480 |
    | sévère, rock d8, bandes, graine 40 | 3 | 1 | 0,000 | 4 | 0,172 | 2 | 0,030 |
    | sévère, rock d8, quatre, graine 41 | 4 | 2 | 0,477 | 3 | 0,406 | 2 | 0,437 |

  - **Par famille.**

    | Famille | Scènes | ARI moyen avant | Règle A | Règle B | Bon nombre de matériaux avant | Règle A | Règle B |
    |---|---|---|---|---|---|---|---|
    | Diélectriques simulés (E011) | 13 | 0,837 | 0,825 | 0,892 | 12 | 11 | 11 |
    | dont les 11 scènes à 3 matériaux | 11 | 0,966 | 0,975 | 0,877 | 11 | 11 | 9 |
    | Métaux simulés (E012) | 11 | 0,695 | 0,866 | 0,797 | 8 | 8 | 8 |
    | Contrôle hors famille | 9 | 0,188 | 0,563 | 0,408 | 2 | 4 | 3 |
    | Contrôle sévère | 2 | 0,238 | 0,289 | 0,234 | 0 | 0 | 0 |

  - **Critères figés, un par un, avec la règle A.**
    - Sans régression : **non tenu sur 3 scènes**. Sur E011, 3 matériaux dans les 11 scènes, mais la graine 1
      recule de 0,990 à 0,968 (0,022 pour 0,02 toléré, et 0,974 à 0,90 sur sa couleur la plus faible). La
      référence elle-même varie de 0,966 à 0,990 d'une graine à l'autre sur cette scène. Sur E012, les deux scènes
      à lobe hors modèle reculent nettement : or contre acier de 0,997 à 0,755 (3 matériaux), 4 matériaux de 0,959 à
      0,863 (5 matériaux). `rock` réel reste à 1 matériau.
    - Échecs connus : aluminium seul juste (3 matériaux avant, 1 après), sauf avec un lobe hors modèle (2 après).
      Or contre acier juste, ARI de 0,839 à 1,000. Matériau minoritaire : toujours rejeté.
    - Hors famille : bon nombre de matériaux sur 4 scènes sur 9 (2 avant), ARI d'au moins 0,8 sur 2 des 7 scènes à
      plusieurs matériaux (0,955 et 0,990), 0,775 sur une troisième. **Non tenu**, mais l'ARI moyen passe de 0,19 à
      0,56.
    - Fuite de la couleur : le critère était mal posé. Sur les scènes en taches, la vérité elle-même est corrélée à
      la couleur (ARI jusqu'à 0,14). L'écart entre l'ARI des étiquettes contre la couleur et celui de la vérité
      contre la couleur est d'au plus 0,013 dans la famille et 0,025 hors famille. Il monte à 0,34 sur la scène
      sévère en bandes : sous un diffus très loin du modèle, les étiquettes suivent la couleur.
    - Réel : **non tenu**. `rock` : 1 matériau, avec une marge (coût de retrait de 0,006 pour un seuil de 0,047).
      Les deux sphères : 1 matériau (coût de retrait de 0,024 au plus). `moka_pot` : 2 diélectriques, ARI de 0,08
      contre l'annotation (−0,04 avant), aucun métal reconnu.
    - Non visé : cuivre contre or passe de 0,020 à 1,000.
  - **Un seul défaut à la fois**, scène à 3 bandes de `rock`, comme en E015 (`uv run python -m matseg.revue ablation
    ablation_revisee`) :

    | Défaut ajouté à une simulation dans la famille | Chaîne d'origine : matériaux, ARI | Chaîne révisée : matériaux, ARI |
    |---|---|---|
    | aucun | 3, 0,96 | 3, 0,97 |
    | normales corrélées dans l'espace | 3, 0,96 | 3, 0,97 |
    | lobe de Beckmann | 3, 0,95 | 3, 0,95 |
    | Fresnel de Schlick | 3, 0,96 | 3, 0,97 |
    | diffus calé sur la boule réelle | 3, 0,90 | 3, 0,94 |
    | diffus d'Ashikhmin et Shirley | 2, 0,05 | 3, 0,18 |
    | 1 % d'ombres manquées | 1, 0,00 | 3, 0,97 |
    | tous les défauts du contrôle retenu | 1, 0,00 | 3, 0,78 |

    Les ombres manquées ne coûtent plus rien. Le diffus sévère reste hors de portée, et les étiquettes y suivent
    encore la couleur (ARI de 0,31 contre les bandes de couleur).
  - **Règle B.** Elle trouve le matériau minoritaire des deux scènes d'E011 (ARI 0,993 et 0,968) et garde or contre
    acier à lobe hors modèle (1,000). Mais elle perd le troisième matériau de `lego` (0,45), garde 2 matériaux sur
    l'aluminium seul et rate la scène minoritaire hors famille. Elle n'est pas retenue par défaut.
  - **Avec le bon nombre de matériaux**, les étiquettes du chemin d'élagage donnent 0,93 à 1,00 d'ARI sur les 22
    scènes à plusieurs matériaux de la famille, minoritaires compris. Dans la famille, c'est donc la décision du
    nombre qui limite. Hors famille, 0,42 à 0,99 : les coûts limitent aussi.
  - **Sphères, diagnostic.** Le reflet net est maintenant vu : 4 % des points de la boule ont un candidat à reflet
    net qui baisse leur résidu d'au moins 20 %, aucun sur la sphère mate. Avec 3 matériaux, un matériau à reflet
    net (rugosité 0,016) prend 70 % des points de la boule et 24 % de la sphère mate. Mais en médiane, le meilleur
    matériau d'une sphère ne baisse le résidu de l'autre que de 4 à 10 %. Sur le réel, l'erreur de modèle domine le
    résidu, et un seuil calé en simulation, où deux matériaux diffèrent d'un facteur 2, ne s'y transpose pas.
  - **Essais écartés.**
    - Graphe sans les arêtes entre faces opposées (`ajustement.graphe_voisins`, option `normales`) : ARI moyen
      −0,002 sur 35 scènes, −0,032 au pire (`sneakers`). La vérité simulée est plantée dans l'espace, pas sur la
      surface, donc ce banc ne peut pas montrer de gain. Option gardée, éteinte par défaut.
    - Règle B par défaut : voir ci-dessus.
    - Recouper le graphe pour chaque retrait possible : mêmes résultats sur les 70 cas que de recouper les 2 moins
      chers, pour 2 fois plus de temps.
- Conclusion et suite :
  - Les trois défauts de la revue expliquent une bonne part des échecs en simulation : ombres manquées, normales
    des métaux, élagage. Cuivre contre or, or contre acier, l'aluminium seul et trois scènes hors famille sont
    réglés.
  - **Les critères figés ne sont pas tous tenus.** La chaîne révisée n'est donc pas imposée : `chaine.segmenter`
    reste la chaîne d'origine, `chaine.segmenter_revisee` est proposée à côté. Le choix revient au groupe.
    Suite, le 2026-12-12 : la chaîne révisée devient la chaîne par défaut, sans être validée (voir « Décisions »).
  - Le nombre de matériaux reste le point dur. Un lobe hors du modèle ajusté crée des matériaux que rien ne
    distingue d'un vrai matériau faiblement séparé, ni en coût moyen, ni en coût par point pris. La suite logique
    est un modèle de reflet plus riche par matériau (deux lobes), qui rejoint S17.
  - Les reflets nets du réel restent un échec. Ils demandent une preuve qui ne soit pas relative au résidu total.
  - Non fait : la rugosité variable (S17).

### E017. Portage sur PyTorch et mesures sur GPU

- Question ou hypothèse : les parties lourdes de la chaîne peuvent-elles tourner sur processeur et sur GPU avec le
  même code, sans changer les résultats ? Que gagne-t-on, à quel coût, et où est le temps à pleine densité ?
- Critères, fixés avant : mêmes étiquettes que le code d'origine sur les mêmes entrées (ARI de 1), coûts égaux à 1 %
  près. Temps de calcul séparé du démarrage et du transfert. Moins de 2 heures de GPU au total.
- Auteur et branche : xelema, avec un agent, `exp/E015-revue-et-gpu`.
- Données : extraits des tables réelles `rock_d8_50000` et `moka_pot_d8_50000`, mesures en réflectance absolue. Les
  essais à 5 000 et 20 000 points sont des sous-ensembles tirés avec une graine fixe : le PC et les GPU traitent les
  mêmes entrées. Seuls ces extraits (mesures de MARTINE, CC BY 4.0) et le dossier `matseg/` sont envoyés.
- Méthode et paramètres : commit `d1aaeb4` pour `matseg/calcul.py`, commit `0bce735` pour le reste. PC :
  16 cœurs, sans GPU. GPU : loués à la seconde chez Modal (https://modal.com), conteneur de 8 cœurs et 32 Go.

  ```
  uv run python -m matseg.vitesse extraire rock_d8 moka_pot_d8
  uv run python -m matseg.vitesse mesurer rock_d8 moka_pot_d8 --moteur numpy       # code d'origine, ce PC
  uv run python -m matseg.vitesse mesurer rock_d8 moka_pot_d8 --moteur torch --device cpu   # code porté, ce PC
  modal volume put matseg-extraits $MATERIALS_SEG_DATA/derived/extraits/rock_d8.npz rock_d8.npz
  modal volume put matseg-extraits $MATERIALS_SEG_DATA/derived/extraits/moka_pot_d8.npz moka_pot_d8.npz
  GPU=T4 modal run modal_vitesse.py python -m matseg.vitesse mesurer rock_d8 moka_pot_d8 --moteur torch --suffixe _gpu_t4
  GPU=L40S modal run modal_vitesse.py python -m matseg.vitesse mesurer rock_d8 moka_pot_d8 --moteur torch --suffixe _gpu_l40s
  GPU=A100-40GB modal run modal_vitesse.py python -m matseg.vitesse mesurer rock_d8 moka_pot_d8 --moteur torch --suffixe _gpu_a10040gb
  modal volume get matseg-sorties E015_vitesse runs/gpu
  uv run python -m matseg.vitesse comparer rock_d8 moka_pot_d8   # sorties du code porté contre le code d'origine
  ```

  Commandes `modal` écrites pour Git Bash, avec `MSYS_NO_PATHCONV=1` exporté avant `modal volume put`.

  - `matseg/calcul.py` reprend en PyTorch le choix de la rugosité du diffus, les normales et les coûts, avec les
    mêmes précisions que le code d'origine (angles en simple précision, lobes et sommes en double). Les points sont
    traités par lots de 300 000 observations, ce qui borne la mémoire à 1,7 Go de GPU quelle que soit la densité.
  - Le regroupement et la coupe de graphe restent en numpy et scipy, sur processeur.
- Métriques : temps par étape, identité des étiquettes avec le code d'origine (ARI), écart relatif des coûts.
- Sorties : `runs/E015_vitesse/` (ce PC), `runs/gpu/E015_vitesse/` (GPU), `runs/E015_bilan/vitesse.png`.
- Résultats :
  - **Profil du code d'origine** sur ce PC, `rock`, 20 000 points : rugosité du diffus 73 s (46 %), coûts 66 s (41 %),
    normales 20 s (12 %), nombre de mesures 2 s. Regroupement 5 s, graphe et coupe moins de 0,1 s.
  - **Mêmes résultats.** Étiquettes identiques au code d'origine dans les 24 comparaisons (2 objets, 3 tailles, ce
    PC et 3 GPU). Coûts : écart relatif médian de 2e-7 au plus, 0,3 % au 999e millième, 1,1 % au maximum, sur de
    rares points dont le système de la normale est mal conditionné. Le nombre de mesures par point est identique
    dans 21 comparaisons, à quelques mesures près au seuil rasant dans les 3 autres.
  - **Temps de la préparation** (rugosité du diffus, normales, coûts), en secondes :

  | Objet | Points | Observations | PC, code d'origine | PC, code porté | GPU T4 | GPU L40S | GPU A100 | Étiquetage d'origine, PC |
  |---|---|---|---|---|---|---|---|---|
  | `rock` | 5 000 | 0,27 M | 32,9 | 5,6 | 5,3 | 0,48 | 0,30 | 1,1 |
  | `rock` | 20 000 | 1,08 M | 160,9 | 26,5 | 20,7 | 2,01 | 1,02 | 4,7 |
  | `rock` | 50 000 | 2,69 M | 485,6 | 66,5 | 52,2 | 5,00 | 2,50 | 11,8 |
  | `moka_pot` | 5 000 | 0,18 M | 28,7 | 4,4 | 3,5 | 0,31 | 0,19 | 1,0 |
  | `moka_pot` | 20 000 | 0,74 M | 116,7 | 19,8 | 14,2 | 1,35 | 0,73 | 4,2 |
  | `moka_pot` | 50 000 | 1,85 M | 317,6 | 41,3 | 35,7 | 3,40 | 1,72 | 8,6 |
  - Le code porté va 6 à 8 fois plus vite que le code d'origine sur le même PC. La L40S va 12 à 15 fois plus vite
    que le PC avec le même code, soit 70 à 100 fois plus vite que le code d'origine. L'A100 double encore. Les
    deux mesures du code d'origine à 50 000 points ont tourné pendant qu'un autre calcul occupait un cœur.
  - **La T4 n'apporte rien** : 1,1 à 1,4 fois le PC. Elle traite mal la double précision.
  - **Démarrage et transfert**, à part du calcul :
    - envoi des extraits, une fois : 37 s pour 1,6 Go et 52 s pour 2,4 Go
    - image du conteneur, une fois : environ 35 s
    - chaque lancement : 5 à 7 s pour obtenir le conteneur, 1 à 5 s de lecture d'un extrait, 0,5 s d'échauffement
      du GPU. Un lancement de 6 mesures sur L40S dure 65 s vu du PC, dont 37 s de calcul
  - **Chaîne révisée** (E016), sur L40S : préparation de 27 s pour `rock` et 21 s pour `moka_pot` à 50 000 points,
    10 s pour les deux sphères (40 000 points). Sur ce PC, 40 à 110 s pour 5 000 points. Le banc de 35 scènes a pris
    3 min 30 s sur L40S, simulation comprise, contre plus d'une heure sur ce PC. L'étiquetage par énergie, sur
    processeur, prend 23 à 92 s à 50 000 points.
  - **Temps de GPU consommé** : 11 minutes en tout (T4 4 min, L40S 6 min, A100 1 min), pour environ 0,30 $ de GPU,
    auxquels s'ajoutent quelques centimes de processeur et de mémoire. Budget de 2 heures tenu.
  - **Pleine densité**, extrapolée en proportion du nombre de points, non mesurée : à 300 000 points (un point par
    pixel en d8), la préparation de `rock` prendrait 49 minutes avec le code d'origine sur ce PC, 7 minutes avec le
    code porté, 5 minutes sur T4, 30 s sur L40S et 15 s sur A100. L'étiquetage d'origine prendrait environ 70 s sur
    processeur, celui de la chaîne révisée plusieurs minutes.
- Conclusion et suite :
  - Mêmes étiquettes partout. Coûts à 0,3 % près pour 999 valeurs sur 1 000. Le critère de 1 % est dépassé de peu
    au maximum (1,1 %).
  - Sur GPU, la préparation n'est plus le goulot. À pleine densité, il reste trois postes sur processeur : la table
    des mesures (lancer de rayons et lecture des images, environ 3 minutes pour 50 000 points), le regroupement et
    l'étiquetage par énergie.
  - Pour ce code, prendre une L40S ou une A100, pas une T4. La L40S est aussi le GPU du cluster Vulcan.
  - Non fait : la simple précision, qui rendrait la T4 utile mais demande de vérifier les lobes les plus étroits.
    Le regroupement sur PyTorch. La table des mesures à 300 000 points.

### E018. Preuve par pics de reflet net, mise en commun par morceaux de surface

- Question ou hypothèse : une preuve par pics de reflet, qui ne passe pas par le résidu total, et mise en commun
  par morceaux de surface, décide-t-elle correctement du nombre de matériaux sur les objets réels de réponse
  connue (S18, S21, S22) ? Hypothèse : la part des mesures proches du reflet qui dépassent nettement la prédiction
  mate sépare la boule vernie de la sphère mate, et reste homogène sur `rock`.
- Auteur et branche : xelema, avec un agent, `exp/E018-pics-par-region`.
- Données : tables réelles des deux sphères de calibration (20 000 points chacune), de `rock_d8` et de `moka_pot_d8`
  (tirage de 20 000 points, celui d'`etape_c`). Mesures en réflectance absolue (`ECHELLE_RVB`, E013).
- Ce qui a déjà été vu avant de figer la fiche :
  - les chiffres d'E013, E015 et E016 sur les sphères, obtenus avec d'autres statistiques : 4 % des points de la
    boule ont un candidat à reflet net qui baisse leur résidu d'au moins 20 %, aucun de la sphère mate. Avec les
    normales exactes, le reflet de la boule vaut 12,7 fois le diffus à moins de 0,5° et 3,5 fois entre 1 et 1,5°.
    Ces chiffres ont motivé l'essai. Le test des sphères n'est donc pas à l'aveugle
  - la couverture géométrique des deux sphères, sans lire aucune intensité : 42 % des points vus ont au moins 2
    mesures à moins de 10° du reflet et 30 au-delà de 20°. Le nombre moyen de mesures proches du reflet par point
    varie de 2 à 15 d'un morceau à l'autre
  - rien de la statistique ci-dessous n'a été calculé, sur aucun objet
- Statistique et règle, **figées le 2026-12-13 avant tout calcul sur les intensités** (commit de cette fiche). Les
  constantes sont choisies par raisonnement, pas réglées sur un objet. Rien ne dépend de l'objet d'origine d'un
  point, ni du résidu d'un ajustement, ni d'une normale estimée : seule la normale du maillage sert, dans un cône
  large.
  - Diffus de chaque point : amplitude d'un diffus de Lambert sur la normale du maillage, par moindres carrés sur
    ses mesures valides à plus de 20° du reflet (angle entre la normale et la bissectrice de la lumière et de la
    vue), avec n·l > 0,1. C'est le calcul de `revue.essai_pics` (E015). Un point compte s'il a au moins 30 de ces
    mesures.
  - Mesures retenues : ni ombre, ni LED exclue, n·l > 0,2. Les mesures saturées sont gardées, leur valeur est une
    borne basse.
  - Pic : une mesure dont l'excès sur la prédiction mate vaut au moins cette prédiction (la mesure la double), et au
    moins 0,1 en réflectance absolue. Le doublement met le pic hors de portée de l'erreur du diffus (7 à 18 %,
    E015). Le plancher de 0,1, un tiers du diffus d'une surface blanche de face, évite qu'une surface sombre donne
    des pics pour un reflet faible.
  - Bande du reflet : mesures à moins de 10° du reflet, le seuil de Q18. Bande témoin : mesures à plus de 20°, où
    un reflet net ne peut pas tomber. Elle donne le taux de fausses alarmes de la scène (bruit, erreurs de
    recalage, inter-réflexions).
  - Morceaux : k-moyennes sur la position des points de toute la scène, graine 0, un morceau pour 2 500 points.
    Soit 16 pour les deux sphères ensemble et 8 pour un objet seul. Ni couleur, ni mesure, ni nom d'objet. La
    seconde sphère est décalée de 10 000 unités, comme dans `etape_c` : aucun morceau ne peut chevaucher les deux.
  - Statistique d'un morceau : nombre de pics dans la bande du reflet, divisé par le nombre de mesures de cette
    bande. Écart assumé à la demande d'origine, qui parlait d'une part de points : la couverture varie d'un
    facteur 7 entre morceaux, et une part de points la suivrait. La part de points à pic parmi les points à au
    moins 2 mesures dans la bande est rapportée à côté, sans décider.
  - Règle : un morceau donne un avis s'il a au moins 2 000 mesures dans la bande du reflet. Son taux est relevé au
    plancher, le plus grand de 0,1 % et du taux de la bande témoin de la scène. Les morceaux sont triés par taux.
    Deux morceaux voisins dans ce tri sont de matériaux différents si leurs taux diffèrent d'un facteur 3 ou plus.
    Le nombre de matériaux est le nombre de groupes obtenus. Un morceau sans avis prend le groupe du morceau avec
    avis dont le centre est le plus proche. Tous les points d'un morceau prennent son groupe.
  - Limites connues d'avance. La règle ne distingue que des taux de pics : deux matériaux sans reflet net restent
    confondus. Un morceau à cheval sur deux matières reçoit une seule étiquette : cette preuve vise le nombre de
    matériaux, en appui, pas le tracé d'une frontière (limite posée par xelema, S22). Entre un reflet net et un
    reflet large (rugosité de 0,1 à 0,2), le critère dépend encore de la couleur diffuse.
- Critères, figés avec la statistique :
  - les deux sphères ensemble : 2 matériaux, un par sphère, au moins 90 % des points de chaque sphère dans son
    matériau (critère réel d'E016)
  - chaque sphère seule : 1 matériau
  - contrôle négatif, `rock_d8` : 1 matériau
  - `moka_pot_d8` : rapporté sans rien régler. Son annotation (`etape_c.annoter_moka`) est approximative et non
    relue, son ARI n'est qu'indicatif
  - l'essai réussit si les trois premiers critères sont tenus ensemble. Séparer les sphères en cassant `rock`, ou
    l'inverse, est un échec
  - sensibilité, rapportée sans rien choisir dessus : graines 1 à 4 des k-moyennes, et un morceau pour 1 250 et
    pour 5 000 points
- Méthode et paramètres : fiche figée au commit `9ce37eb`, code au commit `c8ffe00` (`matseg/pics.py`). Sur
  processeur, 6 à 20 s par lancement sur ce PC. Aucun ajustement, aucune coupe de graphe, aucune sortie d'E016
  réutilisée : la statistique se calcule sur la table des mesures.

  ```
  uv run python -m matseg.pics sphere_lambertian sphere_specular
  uv run python -m matseg.pics sphere_lambertian
  uv run python -m matseg.pics sphere_specular
  uv run python -m matseg.pics rock_d8
  uv run python -m matseg.pics moka_pot_d8 --verite geometrique
  uv run pytest
  ```

  Depuis le 2026-12-15, sans `--verite geometrique`, l'ARI de `moka_pot_d8` est calculé contre `labels_3`. Les
  chiffres de cette fiche (ARI de 0,64 et 0,635) sont ceux de l'annotation géométrique.

  Un premier lancement a eu lieu au commit `0c5f7b4`. Le commit `c8ffe00` n'ajoute que deux chiffres au fichier de
  sortie (angle au reflet et part saturée des pics). La statistique et la règle n'ont pas changé, et les cinq
  relances redonnent les mêmes groupes et les mêmes taux.
- Métriques : nombre de matériaux, part des points de chaque sphère dans son matériau, taux de pics par morceau.
- Sorties : `runs/E018_pics_regions/`. Par lancement : un fichier `.json` (détail par morceau, sensibilité), les
  étiquettes, `*_taux.png` (taux de pics par morceau) et une planche des groupes posés sur les photos.
- Résultats :

    | Scène | Attendu | Matériaux trouvés | Morceaux avec avis | Mesures dans la bande du reflet | Pics | Taux des morceaux avec avis |
    |---|---|---|---|---|---|---|
    | Deux sphères ensemble | 2 | 2 | 9 sur 16 | 167 563 | 2 913 | sphère mate : 0 dans ses 5 morceaux. Boule : 3,42 à 3,53 % dans ses 4 morceaux |
    | Sphère mate seule | 1 | 1 | 5 sur 8 | 83 403 | 0 | 0 partout |
    | Boule vernie seule | 1 | 1 | 5 sur 8 | 84 160 | 2 913 | 2,80 à 3,84 % |
    | `rock_d8` | 1 | 1 | 8 sur 8 | 521 334 | 0 | 0 partout |
    | `moka_pot_d8` | 2 d'après l'annotation | 2 | 8 sur 8 | 118 906 | 39 492 | un morceau à 0, sept de 29 à 43 % |

  - **Les trois critères figés sont tenus.** Deux sphères ensemble : 2 matériaux, 100 % des points de chaque sphère
    dans le sien. Chaque sphère seule : 1 matériau. `rock` : 1 matériau.
  - Marges. Le seuil de coupure vaut 0,3 % (plancher de 0,1 %, facteur 3). Le plus faible morceau de la boule est
    à 2,80 %, 9 fois au-dessus. La sphère mate et `rock` n'ont aucun pic, sur 83 403 et 521 334 mesures. La bande
    témoin n'a aucun pic sur les sphères ni sur `rock`.
  - Les pics de la boule sont bien son reflet : à 1,3° du reflet en médiane, 2,0° au 9e décile, 3,0° au 99e
    centile, avec les normales exactes de la sphère. 24 % sont des mesures saturées, qu'une chaîne qui les jette
    aurait perdues.
  - Sensibilité, deux sphères, sphères seules et `rock` : même nombre de matériaux dans les 6 variantes (graines 1
    à 4, morceaux de 1 250 et de 5 000 points).
  - Ce que le critère des 90 % ne mesure pas ici. Sur les deux sphères, 7 morceaux sur 16 n'ont pas assez de
    mesures (le bas des sphères, peu ou jamais vu). Ils prennent le groupe du morceau le plus proche, qui est
    forcément sur la même sphère. Ce qui est mesuré, c'est que les 9 morceaux avec avis, soit 11 093 points de la
    sphère mate et 11 220 de la boule, sont tous bien classés. Le reste est acquis par construction.
  - Part de points à pic, rapportée sans décider : 25 à 39 % des points testables dans les morceaux de la boule
    avec avis, 14 % dans un morceau mal couvert, 0 sur la sphère mate et sur `rock`. Elle suit la couverture,
    comme prévu. D'après ces chiffres, la même règle aurait donné les mêmes groupes ici. Ce n'est pas recalculé.
  - **`moka_pot`, sans réglage, indicatif.** 2 groupes : le morceau de la poignée (1 293 points, aucun pic sur
    11 220 mesures) contre le reste. ARI de 0,64 contre l'annotation approximative (0,08 pour la chaîne révisée,
    E016). Le bouton du couvercle, annoté plastique, tombe dans un morceau de métal : 1 066 points annotés
    plastique sont dans le groupe du métal. Deux réserves :
    - le résultat dépend du découpage. 3 variantes sur 6 donnent 1 seul groupe (graines 3 et 4, morceaux de 5 000
      points) : quand aucun morceau n'isole la poignée, les taux se suivent sans saut d'un facteur 3
    - complément de la relecture du 2026-12-13, revérifié : sur les graines 0 à 9 à la taille figée, seules les
      graines 0, 1 et 2 donnent 2 groupes. Le résultat annoncé avec la graine 0 est l'issue minoritaire
    - les pics du métal ne sont pas un reflet net. Ils couvrent toute la bande : 5,4° du reflet en médiane, 9,8°
      au 99e centile. Sur un métal, sans diffus, la statistique mesure un reflet fort devant la prédiction mate,
      pas un reflet étroit. Le taux de la bande témoin y monte à 0,13 %
    - ajout du 2026-12-13, après la fiche : l'annotation a changé (soupape dorée passée en « sans avis », journal
      du 2026-12-13). Relancé au commit `f72a5a0` : mêmes groupes, ARI de 0,635 au lieu de 0,636
  - Figures : `runs/E018_pics_regions/sphere_lambertian+sphere_specular_taux.png` (taux par morceau des deux
    sphères) et `moka_pot_d8.png` (groupes sur les photos).
- Conclusion et suite :
  - Pour la première fois, une mesure donne 2 matériaux de façon juste sur un cas réel, et 1 sur les trois cas à
    1 matériau. Elle ne passe ni par le résidu ni par une normale estimée, et les saturations y servent.
  - Ce qui est mesuré : les chiffres ci-dessus, sur 4 objets et 20 000 points par objet. Ce qui est supposé :
    que les constantes (doublement, 0,1, 10°, 20°, 0,1 %, facteur 3) valent ailleurs. Le plancher de 0,1 dépend de
    l'échelle absolue, elle-même tirée d'un albédo supposé (E013).
  - **Ce n'est pas une validation.** Il n'y a que trois objets réels de réponse connue. Les constantes ont été
    figées avant le calcul, mais en connaissant les chiffres d'E013, E015 et E016 sur les sphères : le test des
    sphères n'est pas à l'aveugle. Le seul contrôle indépendant est `rock`, dont rien n'était connu pour cette
    statistique. Il montre l'absence de fausse alarme sur un objet mat. Il ne montre pas que la règle garde 1
    matériau sur un objet brillant de forme quelconque : seule la boule le teste, avec une géométrie exacte.
  - Cas le plus facile : deux objets séparés, qui ne partagent aucun morceau. Une frontière de matière à
    l'intérieur d'un objet n'est testée que sur `moka_pot`, où le résultat tient au découpage. La limite posée
    par xelema reste entière : un morceau à cheval reçoit une seule étiquette.
  - Non testé : un objet brillant d'une seule matière en plusieurs couleurs (`lego`), un matériau minoritaire
    (S19), un reflet large, le banc simulé, un autre dispositif (P8).
  - La preuve n'entre pas dans la chaîne par défaut. Suite proposée, à décider avec xelema : d'abord une
    relecture critique par un agent indépendant. Ensuite, s'il le souhaite, des contrôles plus durs (`lego`, banc
    simulé avec une frontière sans arête), puis la façon de combiner cette preuve avec l'énergie de la chaîne.

### E019. Descente au point : des pics d'E018 à une étiquette par point

- Question ou hypothèse : les pics d'E018, lus point par point, placent-ils une frontière de matière qui ne suit
  aucune arête, là où un morceau à cheval ne reçoit qu'une étiquette (S22) ? Deux façons de descendre sont
  comparées : la coupe de graphe de la chaîne, et une fenêtre glissante sans réglage de lissage.
- Auteur et branche : xelema, avec un agent, `exp/E019-descente-au-point`, partie de `exp/E018-pics-par-region`
  (E018 n'était pas encore fusionnée dans la branche de la méthode à la date de la fiche. Elle l'a été le
  2026-12-13.)
- Origine : demande de xelema du 2026-12-13, après un essai exploratoire mené dans une conversation annexe, hors
  dépôt. Ses chiffres sont repris plus bas comme « déjà vus ».
- Données : les deux sphères de calibration, `rock_d8`, `moka_pot_d8`, comme en E018. Plus un contrôle nouveau, la
  **sphère chimère** : les deux sphères réelles réunies en un seul objet. Chaque sphère est recentrée sur la
  moyenne de ses points, puis on garde les points de la boule d'un côté d'une frontière et ceux de la sphère mate
  de l'autre. Les mesures ne sont pas touchées. La vérité est exacte, la frontière ne suit aucune arête, et les
  morceaux d'E018 la chevauchent. Aucune mesure n'a jamais été regardée sur ces scènes.
  - Repère : axe moyen des zones couvertes des deux sphères (somme des deux axes, chacun étant la moyenne des
    directions des points pondérée par leur nombre de mesures dans la bande du reflet). Deux directions
    perpendiculaires, e1 et e2.
  - `moitie_0` et `moitie_90` : la boule du côté positif de e1, puis de e2. La frontière est un grand cercle.
  - `tache_boule` : la boule à moins de 20° d'un centre placé à 45° de l'axe vers e1, soit 3 % de la surface (la
    taille du matériau minoritaire d'E011). La sphère mate partout ailleurs. `tache_mate` : l'inverse.
- Ce qui a déjà été vu avant de figer la fiche :
  - les résultats d'E018
  - l'essai exploratoire sur `moka_pot`, avec la coupe de graphe et un `lam` choisi en regardant l'annotation. À
    20 000 points, ARI de 0,34, 0,89 et 0,86 pour `lam` de 1, 3 et 10. À 50 000 points, 0,54 pour 3 et 0,89 pour
    10. Taux de pics par zone à 50 000 points : métal 39,1 %, poignée 6,0 %, bouton 1,8 %. Deux sphères séparées :
    inchangées pour `lam` de 1, 3 et 10. Des fenêtres de voisins à taille fixe ont aussi été essayées sur
    `moka_pot`, leurs chiffres ne sont pas connus de l'agent. **`moka_pot` n'est donc plus un contrôle**
  - la géométrie seule, sans intensité : espacement médian entre points voisins de 1,63 mm pour `rock` à 5 000
    points, 0,81 mm à 20 000, 0,83 et 0,53 mm pour `moka_pot` à 20 000 et 50 000, 0,35 et 0,50 mm pour une sphère
    à 20 000 et 10 000. Les axes des zones couvertes des deux sphères diffèrent de 26°. 37 % des points d'une
    sphère ont au moins une mesure dans la bande du reflet, surtout entre 20° et 75° de l'axe. Un grand cercle
    coupe 1 144 arêtes du graphe des 10 plus proches voisins à 20 000 points, soit 2,1 par espacement
- Méthode, **figée le 2026-12-13 avant tout calcul** (commit de cette fiche) :
  - Départ commun, E018 sans changement : pics, morceaux, groupes. Le taux d'un groupe est le nombre de pics de
    ses points divisé par leur nombre de mesures dans la bande du reflet, relevé au plancher d'E018. Avec 1 seul
    groupe, il n'y a rien à descendre.
  - Coût d'un point pour un groupe de taux t : −(K log t + (R − K) log(1 − t)), avec R ses mesures de la bande du
    reflet et K ses pics. Nul pour un point sans mesure.
  - **Variante A, coupe de graphe** (celle de l'essai exploratoire) : `ajustement.couper` sur les 10 plus proches
    voisins. `lam` rendu indépendant de la densité par raisonnement. La preuve croît comme le nombre de points
    par unité de surface, le coût d'une frontière comme le nombre de points par unité de longueur. À `lam` fixe,
    la plus petite zone gardée se compte donc en points et non en millimètres. Pour la tenir fixe en millimètres,
    `lam` = 3 × 1,63 mm / espacement médian de la scène : 3 et 1,63 mm sont le `lam` et l'espacement de la scène
    de réglage d'E011 (`rock` à 5 000 points), sans rien tirer de `moka_pot`. Soit 13,9 pour les sphères à 20 000
    points, 9,8 à 10 000, 5,9 et 9,3 pour `moka_pot` à 20 000 et 50 000.
  - **Variante B, fenêtre glissante** : chaque point réunit ses plus proches voisins, par distance croissante,
    jusqu'à 2 000 mesures dans la bande du reflet, et au plus 2 500 points. Ce sont les constantes d'un morceau
    d'E018 : un morceau glissant, centré sur le point. Il prend le groupe le plus vraisemblable pour les pics et
    les mesures de sa fenêtre. S'il n'atteint pas 2 000 mesures, il prend le groupe du point avec avis le plus
    proche. Pas de `lam`.
  - Le nombre de matériaux d'une variante est le nombre de groupes qui gardent au moins un point.
- Prévisions écrites avant le calcul, à partir des chiffres d'E018 :
  - La variante A devrait échouer sur les chimères. Sur une moitié de sphère, étiqueter la moitié mate comme la
    boule coûte environ 1 400 nats (42 000 mesures sans pic à 0,034 nat). Tracer la frontière coûte 1 144 arêtes
    × 13,9, soit 15 900 nats. Tout devrait passer dans un seul groupe, pour tout `lam` au-dessus de 1,3 environ.
    Sur `moka_pot`, le taux du métal (39 %) donne une preuve dix fois plus forte par mesure.
  - La variante B devrait tenir les moitiés, avec une frontière déplacée d'environ 2 mm vers le côté mat (une
    fenêtre de 6 mm de rayon bascule dès que 28 % de ses mesures viennent de la boule). Le critère des 90 %
    serait alors tenu de peu. Les taches de 10,5 mm de rayon sont à la limite de cette résolution.
  - Sur les chimères, les morceaux à cheval ont des taux intermédiaires. La règle d'E018 peut donc donner 1, 3
    ou 4 groupes au lieu de 2, avant toute descente. C'est la limite connue d'E018.
- Critères, figés avec la méthode, jugés pour chaque variante :
  - C1, non-régression : deux sphères séparées en 2 matériaux, au moins 90 % des points de chaque sphère dans
    le sien. Chaque sphère seule et `rock` en 1 matériau
  - C2, `moitie_0` et `moitie_90`, 20 000 points par sphère : 2 matériaux, et au moins 90 % des points à mesures
    de chaque côté dans son matériau (points avec au moins une mesure dans la bande du reflet)
  - C3, `tache_boule` et `tache_mate` : 2 matériaux, ARI d'au moins 0,5 sur les points à mesures (critère du
    matériau minoritaire d'E016)
  - C4, densité : C2 et C3 tenus aussi à 10 000 points par sphère
  - une variante réussit si C1 à C4 sont tenus. Les ARI sur tous les points sont rapportés à côté
  - `moka_pot`, à 20 000 et 50 000 points : rapporté, indicatif, déjà vu pour la variante A
  - diagnostics rapportés sans juger : la variante A avec `lam` fixe de 1, 3 et 10. Les deux variantes avec les
    taux imposés à ceux des sphères séparées (plancher et taux de la boule d'E018), pour séparer l'erreur du
    regroupement de celle de la descente
- Méthode et paramètres : fiche figée au commit `40ee0d8`, code au commit `928e477` (`matseg/descente.py`). Sur
  processeur, 9 à 58 s par lancement sur ce PC, lancés l'un après l'autre.

  ```
  uv run python -m matseg.descente --chimere moitie_0                  # puis moitie_90, tache_boule, tache_mate
  uv run python -m matseg.descente --chimere moitie_0 --points 10000   # de même pour les quatre formes
  uv run python -m matseg.descente sphere_lambertian sphere_specular
  uv run python -m matseg.descente sphere_lambertian
  uv run python -m matseg.descente sphere_specular
  uv run python -m matseg.descente rock_d8
  uv run python -m matseg.descente moka_pot_d8 --verite geometrique
  uv run python -m matseg.descente moka_pot_d8 --points 50000 --verite geometrique
  uv run pytest
  ```

  Depuis le 2026-12-15, la vérité par défaut de `moka_pot` est `labels_3`. Les ARI de cette fiche se rejouent
  avec `--verite geometrique`.

  Les deux lancements de `moka_pot` ont été refaits au commit `f72a5a0`, qui passe la soupape en « sans avis »
  dans l'annotation (journal du 2026-12-13). Les étiquettes sont les mêmes, seuls les ARI bougent, de 0,002 au
  plus. Les sorties d'avant sont gardées sous le nom `*_annotation_du_2026-12-12.json`.
- Métriques : nombre de matériaux, part des points de chaque côté dans son matériau, ARI.
- Sorties : `runs/E019_descente/`. Par lancement : un fichier `.json`, les étiquetages (`.npz`), et une figure. Pour
  une chimère, la face couverte vue le long de l'axe : vérité, morceaux, coupe, fenêtre.
- Résultats :
  - **Aucune des deux variantes ne tient les critères figés.**
  - Chimères, sur les points à mesures. « Parts » : part des points du côté mat, puis du côté de la boule, dans
    leur groupe.

    | Chimère | Points par sphère | Groupes par morceaux (taux en %) | A, coupe | B, fenêtre | Diagnostic : B à taux imposés |
    |---|---|---|---|---|---|
    | `moitie_0` | 20 000 | 3 (0,10, 0,83, 2,94) | 1 matériau | 3 matériaux, parts 90,6 % et 97,4 % | 2, parts 94,7 % et 99,8 % |
    | `moitie_90` | 20 000 | 2 (0,10, 2,32) | 1 | 2, parts 93,0 % et 100 % | 2, parts 95,2 % et 100 % |
    | `tache_boule` | 20 000 | 2 (0,10, 0,82) | 1 | 2, ARI 0,47 | 2, ARI 0,58 |
    | `tache_mate` | 20 000 | 1 (3,18) | 1 | 1 | 2, ARI 0,71 |
    | `moitie_0` | 10 000 | 2 (0,10, 1,85) | 1 | 2, parts 90,0 % et 100 % | 2, parts 92,6 % et 99,0 % |
    | `moitie_90` | 10 000 | 2 (0,10, 2,41) | 1 | 2, parts 89,0 % et 100 % | 2, parts 92,3 % et 100 % |
    | `tache_boule` | 10 000 | 2 (0,10, 0,55) | 1 | 2, ARI 0,33 | 2, ARI 0,50 |
    | `tache_mate` | 10 000 | 1 (3,15) | 1 | 1 | 2, ARI 0,61 |

  - **C1, non-régression : tenu par les deux.** Deux sphères séparées : 100 % et 100 % avec la coupe, 100 % et
    99,97 % avec la fenêtre. Sphères seules et `rock` : 1 groupe dès les morceaux, donc rien à descendre. Ce
    critère est acquis par construction.
  - **Variante A, coupe de graphe : C2, C3 et C4 non tenus.** 1 seul matériau sur les 8 chimères, comme prévu
    par le calcul. Même avec les taux imposés. Diagnostic à `lam` fixe : avec 3 et 10, 1 matériau partout. Avec
    1, 2 matériaux sur 4 des 6 chimères à plusieurs groupes (parts de 77,0 à 91,3 % côté mat sur les moitiés,
    ARI de 0,90 sur `tache_boule` à 20 000 points), 1 matériau sur les 2 autres. Or `lam` = 1 échoue sur `moka_pot` (ARI de 0,33). Aucun `lam` ne
    convient aux deux : le coût d'une frontière n'est pas à l'échelle de la preuve, qui va de 0,034 nat par
    mesure sans pic sur la boule à 0,46 sur le métal.
  - **Variante B, fenêtre glissante : C2 tenu sur une moitié sur deux, C3 non tenu, C4 non tenu.**
    - Elle place la frontière. Sur les moitiés, 89,0 à 93,0 % des points du côté mat et 97,4 à 100 % du côté de
      la boule sont dans leur groupe. La frontière est déplacée vers le côté mat, comme prévu.
    - Ce qui la fait échouer vient d'avant elle. Sur `moitie_0`, les morceaux à cheval donnent 3 groupes, et le
      troisième devient une bande le long de la frontière. Sur `tache_mate`, la tache est diluée dans des
      morceaux de boule : 1 seul groupe. Sur `tache_boule`, le taux du groupe brillant est dilué (0,82 % au lieu
      de 3,4 %), et la tache trouvée déborde (ARI de 0,47, puis 0,33 à 10 000 points).
    - À 10 000 points, `moitie_90` passe sous le seuil de peu (89,0 %).
  - Diagnostic à taux imposés (plancher et taux de la boule d'E018, donc tirés de la vérité : ce n'est pas un
    résultat de la méthode). La fenêtre tiendrait alors C2, C3 et C4 sur les 8 chimères : parts de 92,3 à 95,2 %
    côté mat, ARI de 0,50 à 0,71 sur les taches. La coupe reste à 1 matériau. Le maillon faible est donc le
    regroupement par morceaux d'E018, pas la descente par fenêtre.
  - ARI sur tous les points, moitiés, variante B : 0,64 à 0,68. Les points sans mesure, sous la sphère, prennent
    le groupe du voisin le plus proche. La frontière n'y est pas observable.
  - **`moka_pot`, indicatif, déjà vu pour la variante A.** ARI contre l'annotation corrigée, sur tous les
    points :

    | Points | Morceaux (E018) | A, coupe, `lam` selon la densité | A, `lam` fixe de 3 | B, fenêtre |
    |---|---|---|---|---|
    | 20 000 | 0,64 | 0,89 (`lam` 5,9) | 0,89 | 0,70 |
    | 50 000 | 0,68 | 0,89 (`lam` 9,3) | 0,54 | 0,66 |

    - La règle de densité fait ce qu'elle devait : la coupe donne 0,89 aux deux densités, là où `lam` fixe tombe à
      0,54. Mais c'est sur l'objet qui a servi à l'essai exploratoire.
    - Avec la coupe, le bouton du couvercle sort du métal : 94 % de ses points dans le groupe sans reflet à
      20 000 points, 81 % à 50 000. La poignée : 85 et 89 %. Le métal : 0,2 et 0,4 %.
    - La fenêtre fait moins bien : bouton 56 et 78 %, poignée 74 et 85 %, métal 1,9 et 5,2 %. Explication
      probable, non vérifiée : le groupe sans reflet a pour taux le plancher (0,14 %), alors que la poignée
      montre 6 % de pics d'après l'essai exploratoire. Une fenêtre bascule vers le métal dès 7,6 % de pics.
    - Corrigé par la relecture du 2026-12-13 (voir le journal) : ce 6 % est la moyenne d'une zone à 0,11 % et
      d'une zone à 31 %, annotée plastique. L'explication ci-dessus ne tient pas, et l'ARI contre cette annotation
      ne classe pas la coupe devant la fenêtre.
  - Figures : `runs/E019_descente/moitie_0_20000.png` (les 3 groupes des morceaux, la coupe qui lisse tout, la
    fenêtre et sa bande) et `moka_pot_d8_20000_coupe.png`.
- Conclusion et suite :
  - Échec au sens des critères, pour les deux variantes. Les deux prévisions écrites avant le calcul se
    vérifient : la coupe lisse tout dès que le matériau brillant a un taux faible, et la règle des morceaux se
    trompe sur le nombre de groupes quand les morceaux chevauchent la frontière.
  - La limite posée par xelema (S22) est mesurée pour la première fois sur des mesures réelles, avec une vérité
    exacte : le regroupement par morceaux d'E018 ne tient pas une frontière sans arête. Il donne 3, 1 ou 2
    groupes selon la scène, avec des taux dilués.
  - La coupe de graphe n'est pas la bonne descente pour cette preuve, quel que soit `lam`. Elle reste bonne sur
    `moka_pot`, où le taux du métal est fort, mais ce cas n'est plus indépendant.
  - La fenêtre glissante place la frontière à quelques millimètres près, à condition de connaître les taux des
    groupes. C'est une piste, pas un résultat : les taux imposés viennent de la vérité.
  - Réserves sur la chimère. Ce sont de vraies mesures, mais un objet artificiel : deux sphères de rayons 30,25
    et 30,1 mm, recentrées, avec une frontière parfaitement nette et des zones couvertes décalées de 26°. Les
    chimères ont maintenant été vues : elles ne seront plus un contrôle indépendant pour un essai suivant.
  - Rien n'entre dans la chaîne.
  - Suite possible, à décider avec xelema : estimer les groupes à partir des fenêtres plutôt que de morceaux
    fixes (le taux de la fenêtre de chaque point, puis le regroupement de ces taux, ou une alternance entre
    descente et taux des groupes). Il faudra d'autres frontières que celles d'E019 pour le juger.

### E020. Groupes estimés sans morceaux fixes : modes des fenêtres glissantes, mélange sur les points

- Question ou hypothèse : E019 a montré que les morceaux fixes d'E018 se trompent de nombre de groupes quand ils
  chevauchent une frontière, et qu'une fenêtre glissante place la frontière si les taux des groupes sont connus.
  Peut-on estimer ces groupes sans morceaux fixes, et tenir alors une frontière sans arête ?
- Auteur et branche : xelema, avec un agent, `exp/E020-groupes-par-fenetres`, partie de
  `exp/E019-descente-au-point`.
- Origine : choix de xelema du 2026-12-13, après le compte rendu d'E019 (« lancer cet essai »).
- Données : comme E019. Les sphères chimères d'E019 ont été vues, elles sont rejouées sans compter comme
  contrôle. Contrôles nouveaux, jamais regardés, dans le même repère (axe, e1, e2) :
  - `moitie_45` : la boule du côté positif de e1 + e2
  - `quartier` : la boule là où e1 et e2 sont tous deux positifs, la frontière fait un coin
  - `bande_boule` : la boule à moins de 25° du grand cercle perpendiculaire à e2, soit une bande de 26 mm de
    large, la sphère mate des deux côtés
  - `tache_boule_10` : la boule à moins de 37° d'un centre placé à 50° de l'axe vers e2, soit 10 % de la
    surface. `tache_mate_10` : l'inverse
  - `tache_boule_3b` : la boule à moins de 20° d'un centre placé à 45° de l'axe vers −e1, soit 3 % de la
    surface, ailleurs que la tache d'E019. `tache_mate_3b` : l'inverse
- Ce qui a déjà été vu avant de figer la fiche : les résultats d'E018 et d'E019, dont les 4 chimères d'E019 et
  `moka_pot`. Les deux sphères servent encore : seules les frontières sont nouvelles. Rien de ce qui suit n'a été
  calculé, sur aucun objet. La dispersion des pics par point n'a pas été regardée.
- Méthode, **figée le 2026-12-13 avant tout calcul** (commit de cette fiche). Pics, bandes et plancher d'E018.
  Fenêtre de chaque point comme en E019 : ses plus proches voisins jusqu'à 2 000 mesures, au plus 2 500 points.
  Deux façons d'estimer les groupes, puis la même descente.
  - **Variante F, modes des fenêtres** (celle retenue avec xelema). Taux de la fenêtre de chaque point qui
    atteint 2 000 mesures, relevé au plancher. Histogramme de ces taux en cases de largeur √3 en rapport, à
    partir du plancher : deux cases d'écart font le facteur 3 d'E018. Un groupe est un maximum local de
    l'histogramme. Deux maxima sont deux groupes s'ils sont à 2 cases ou plus l'un de l'autre et si la case la
    moins remplie entre eux contient moins du tiers des points du plus petit des deux. Les maxima sont
    acceptés du plus rempli au moins rempli. Le taux d'un groupe est le nombre de pics des points de sa case,
    divisé par leur nombre de mesures. Raison : une zone d'une seule matière donne un mode, une frontière donne
    une traînée peu peuplée entre deux modes.
  - **Variante P, mélange sur les points**. Un point est d'une seule matière : il n'y a pas de traînée. Mélange
    de lois binomiales sur les couples (pics, mesures) des points qui ont au moins une mesure, par
    espérance-maximisation, de 1 à 4 composantes, départ sur des taux en progression géométrique de 0,1 % à 30 %.
    Nombre de composantes par le critère BIC. Les composantes dont les taux, relevés au plancher, diffèrent de
    moins d'un facteur 3 sont réunies (règle d'E018).
  - Descente, la même pour les deux : chaque point prend le groupe le plus vraisemblable pour les pics et les
    mesures de sa fenêtre. Un point dont la fenêtre n'atteint pas 2 000 mesures prend le groupe du point avec
    avis le plus proche. Le nombre de matériaux est le nombre de groupes qui gardent au moins un point.
  - Aucune constante nouvelle n'est réglée : 2 000 mesures, 2 500 points, facteur 3 et plancher viennent
    d'E018. Le tiers et les cases de √3 reprennent ce facteur 3. Les 4 composantes au plus sont un choix.
- Prévisions écrites avant le calcul :
  - F devrait trouver 2 groupes sur les grandes frontières. La frontière resterait déplacée vers le côté mat :
    92 à 95 % côté mat sur les moitiés d'E019 à taux imposés. Sur `quartier` et `bande_boule`, où la frontière
    est plus longue devant la surface, le seuil de 90 % peut être manqué.
  - F devrait échouer sur les taches de 3 % : une fenêtre fait 6 mm de rayon, la tache 10,5 mm. Son cœur pur
    est plus petit que sa couronne de fenêtres mélangées, donc pas de maximum local. C'est la limite de
    résolution d'un regroupement par fenêtres.
  - P n'a pas cette limite, mais le nombre de pics d'un point n'est sans doute pas binomial : un pic tombe
    quand une mesure passe à moins de 2° du reflet, ce qui tient à la géométrie. Le BIC peut alors couper une
    seule matière en plusieurs composantes. Issue incertaine.
- Critères, figés avec la méthode, jugés pour chaque variante, sur les points à mesures comme en E019 :
  - C1, non-régression : deux sphères séparées en 2 matériaux, au moins 90 % des points de chaque sphère dans
    le sien. Chaque sphère seule et `rock` en 1 matériau. Ce n'est plus acquis par construction
  - C2, grandes frontières nouvelles (`moitie_45`, `quartier`, `bande_boule`, `tache_boule_10`,
    `tache_mate_10`), 20 000 points par sphère : 2 matériaux, au moins 90 % des points de chaque côté dans son
    matériau
  - C3, petites taches nouvelles (`tache_boule_3b`, `tache_mate_3b`) : 2 matériaux, ARI d'au moins 0,5
  - C4, densité : C2 et C3 tenus aussi à 10 000 points par sphère
  - une variante réussit si C1 à C4 sont tenus
  - rapportés sans juger : les 4 chimères d'E019 (déjà vues), `moka_pot` à 20 000 et 50 000 points
- Méthode et paramètres : fiche figée au commit `c0201ba`, code au commit `625c32c` (`matseg/groupes.py`, et
  `matseg/descente.py` pour les fenêtres et les frontières nouvelles). Ce commit réorganise le code d'E019 sans
  changer ses sorties : `moitie_90` et `moka_pot` rejoués redonnent les mêmes étiquettes. Sur processeur, 28
  lancements l'un après l'autre, 10 à 60 s chacun.

  ```
  uv run python -m matseg.groupes --chimere moitie_45                  # puis les 6 autres frontières nouvelles
  uv run python -m matseg.groupes --chimere moitie_0                   # puis les 3 autres frontières d'E019
  uv run python -m matseg.groupes --chimere moitie_45 --points 10000   # de même pour les 11 frontières
  uv run python -m matseg.groupes sphere_lambertian sphere_specular
  uv run python -m matseg.groupes sphere_lambertian
  uv run python -m matseg.groupes sphere_specular
  uv run python -m matseg.groupes rock_d8
  uv run python -m matseg.groupes moka_pot_d8 --verite geometrique
  uv run python -m matseg.groupes moka_pot_d8 --points 50000 --verite geometrique
  uv run pytest
  ```

  Depuis le 2026-12-15, sans `--verite geometrique`, `moka_pot_d8` est noté contre `labels_3`. Les ARI de
  `moka_pot` de cette fiche sont ceux de l'annotation géométrique.
- Métriques : nombre de matériaux, part des points de chaque côté dans son matériau, ARI.
- Sorties : `runs/E020_groupes/`. Par lancement : un fichier `.json`, les étiquetages (`.npz`) et une figure.
- Résultats :
  - **Aucune des deux variantes ne tient les critères figés.** Les deux font nettement mieux que les morceaux
    fixes d'E019, et elles échouent sur des cas opposés.
  - Frontières nouvelles, sur les points à mesures. « Parts » : côté mat, puis côté de la boule.

    | Chimère | Points par sphère | F, modes des fenêtres | P, mélange sur les points |
    |---|---|---|---|
    | `moitie_45` | 20 000 | 2 matériaux, parts 95,4 % et 98,1 % | 2, parts 98,1 % et 95,6 % |
    | `quartier` | 20 000 | 2, parts 96,7 % et 99,6 % | 2, parts 97,0 % et 98,8 % |
    | `bande_boule` | 20 000 | 2, parts **87,4 %** et 98,1 % | 2, parts 97,4 % et **89,8 %** |
    | `tache_boule_10` | 20 000 | 2, parts 93,3 % et 97,6 % | 2, parts 93,5 % et 97,3 % |
    | `tache_mate_10` | 20 000 | 2, parts 93,2 % et 98,2 % | 2, parts 99,7 % et **61,1 %** |
    | `tache_boule_3b` | 20 000 | **1 matériau** | 2, ARI 0,73 |
    | `tache_mate_3b` | 20 000 | 2, ARI 0,80 | **1 matériau** |
    | `moitie_45` | 10 000 | 2, parts 93,1 % et 97,7 % | 2, parts 97,1 % et 95,4 % |
    | `quartier` | 10 000 | 2, parts 95,0 % et 97,6 % | 2, parts 95,0 % et 97,2 % |
    | `bande_boule` | 10 000 | 2, parts **80,5 %** et 98,5 % | 2, parts 94,9 % et 91,3 % |
    | `tache_boule_10` | 10 000 | 2, parts 90,2 % et 98,7 % | 2, parts 92,0 % et 97,9 % |
    | `tache_mate_10` | 10 000 | 2, parts **87,0 %** et 98,0 % | 2, parts 99,6 % et **63,6 %** |
    | `tache_boule_3b` | 10 000 | **1 matériau** | 2, ARI 0,67 |
    | `tache_mate_3b` | 10 000 | **1 matériau** | **1 matériau** |

  - **C1.** F : non tenu, de 5 points. Deux sphères séparées en 2 matériaux (100 % et 99,98 %), sphère mate et
    `rock` en 1. Mais la boule seule sort en 2 matériaux : 5 points sur 20 000 passent dans un groupe au
    plancher. P : tenu (deux sphères à 100 % et 99,4 %, les trois objets seuls en 1 matériau).
  - **C2, grandes frontières à 20 000 points.** F : 4 sur 5, `bande_boule` manque le seuil côté mat (87,4 %). P :
    3 sur 5, `bande_boule` manque le seuil de 0,2 point et `tache_mate_10` est fausse.
  - **C3, taches de 3 %.** F : la tache mate est trouvée (ARI 0,80), la tache de boule est perdue, comme prévu. P :
    l'inverse, tache de boule trouvée (ARI 0,73), tache mate perdue.
  - **C4, 10 000 points.** F : 3 des 7 scènes tenues. P : 5 sur 7.
  - Nombre de matériaux juste sur les 14 scènes nouvelles : 11 pour F, 12 pour P. Dont deux scènes de P où le
    nombre est juste et le découpage faux (`tache_mate_10`, aux deux densités). Avec les morceaux fixes, E019 se trompait de nombre
    sur 3 de ses 8 chimères.
  - Les deux échecs sont symétriques et s'expliquent :
    - F regroupe par fenêtres de 6 mm de rayon environ. Elle perd ce qui est plus petit qu'une fenêtre, et sa
      frontière reste déplacée vers le côté mat. Sur une bande, deux frontières pour peu de surface, le côté mat
      perd 13 à 20 % de ses points.
    - P regroupe par points. Un pic est une preuve forte, l'absence de pic une preuve faible : 61 à 75 % des
      points de la boule n'ont aucun pic. Une minorité mate dans la boule est donc invisible point par point.
      Sur `tache_mate_10`, le mélange coupe la boule en deux taux (1,5 % et 5,2 %) au lieu de voir la matière
      mate. C'est la sur-dispersion crainte dans la fiche.
  - Défaut relevé dans F : sur `tache_boule` d'E019 à 10 000 points, deux modes reçoivent le même taux, le
    plancher, et tout retombe en 1 matériau. Le taux d'un mode est calculé sur les pics des points de sa case.
    Quand ce mode est fait de fenêtres mélangées, ces points sont mats et leur taux est nul.
  - Les 5 points de la boule seule : cause non cherchée. Hypothèse : des fenêtres au bord de la zone couverte,
    où les mesures de la bande restent loin du reflet. E019 en montrait déjà 6 sur les deux sphères.
    Corrigé par la relecture du 2026-12-13 : l'hypothèse est fausse sur le lieu. Ce sont des points sans mesure
    au centre de l'anneau couvert, dont la fenêtre s'étire jusqu'au bord intérieur de l'anneau (mesuré par le
    relecteur, non revérifié).
  - « L'absence de pic est une preuve faible » : vrai du taux sur la bande de 10° seulement, voir la relecture
    du 2026-12-13 dans le journal.
  - Chimères d'E019, déjà vues, rapportées sans juger. F : `moitie_0` 94,5 % et 99,8 %, `moitie_90` 95,2 % et
    100 %, `tache_boule` ARI 0,52, `tache_mate` ARI 0,70. À 10 000 points : 92,6 % et 99,0 %, 91,8 % et 100 %,
    1 matériau, ARI 0,61. P : parts de 96,8 à 98,8 % et de 94,0 à 97,3 % sur les moitiés, `tache_boule` ARI 0,58
    et 0,43, `tache_mate` en 1 matériau.
  - ARI sur tous les points, grandes frontières : 0,29 à 0,69 pour F, −0,04 à 0,69 pour P. Les points sans mesure prennent le groupe du
    voisin le plus proche, et la frontière n'y est pas observable.
  - **`moka_pot`, indicatif.** ARI de 0,69 (20 000 points) et 0,62 (50 000) pour F, 0,69 et 0,65 pour P. Les
    deux trouvent 2 groupes, aux taux de 0,14 % et de 41 à 46 %. C'est le niveau de la fenêtre d'E019 (0,70 et
    0,66), loin de la coupe de graphe d'E019 (0,89). Sur cet objet, la limite vient de la descente par fenêtre,
    pas des groupes.
  - Figure : `runs/E020_groupes/bande_boule_20000.png` (vérité, F, P).
- Conclusion et suite :
  - Échec au sens des critères, pour les deux variantes. Réponse à la question : les groupes s'estiment mieux
    sans morceaux fixes, mais pas assez bien pour tenir les critères. Une grande frontière sans arête est tenue,
    à 90 % au moins de chaque côté, dans 7 scènes sur 10 par chaque variante.
  - Les prévisions se vérifient : F perd la tache de boule de 3 %, et manque le seuil sur la bande. Pour P,
    l'issue était incertaine : la sur-dispersion ne casse pas la boule seule, mais elle casse `tache_mate_10`.
  - Ce qui est mesuré : ces chiffres, sur deux matières seulement (la boule et la sphère mate), avec des
    frontières artificielles et nettes. Ce qui est supposé : que cela vaille pour d'autres matières. `moka_pot`
    suggère l'inverse pour la descente par fenêtre.
  - F et P se complètent (présence de pics contre absence de pics). Les réunir est une idée, pas un résultat :
    rien ne dit comment, et toutes les frontières d'E019 et d'E020 ont maintenant été vues.
  - Après trois essais, le constat tient en trois lignes. La preuve par pics sépare deux matières réelles
    (E018). Elle place une grande frontière à quelques millimètres près (E019, E020). Elle ne règle ni les
    petites zones, ni le choix de la descente, qui diffère entre les sphères et `moka_pot`.
  - Rien n'entre dans la chaîne. Suite à décider avec xelema, sans nouvel essai lancé d'office : la relecture
    indépendante d'E018 à E020, puis le choix entre creuser cette preuve ou revenir aux autres pistes (diffus
    plus riche, encodeur appris).

### E021. `lego` : la preuve par pics, inchangée, face à un plastique de plusieurs couleurs

- Question ou hypothèse : la relecture du 2026-12-13 relève que le seuil d'un pic dépend de l'albédo du point
  (D2) et que le taux sur la bande de 10° dépend de la géométrie (D1). `lego` est un plastique brillant en
  beaucoup de couleurs, sur des faces planes. La preuve d'E018, sans rien changer, y donne-t-elle un seul
  matériau pour les briques opaques, et son taux de pics dépend-il de la couleur ?
- Auteur et branche : xelema, avec un agent, `exp/E021-pics-sur-lego`, partie de
  `exp/E020-groupes-par-fenetres`.
- Origine : contrôle proposé par la relecture indépendante, choisi par xelema le 2026-12-13 (« lancer sur lego »).
- Données : `lego_d8`, table des mesures de 50 000 points, 20 000 points tirés comme pour les autres objets.
  Masques de propriétés de MARTINE portés par la table : `transparent` (11,4 % de la surface) et `specular`
  (45,8 %). 43 % de la surface n'est dans aucun des deux, et sa nature n'a pas été vérifiée (`docs/martine.md`).
  Pas d'annotation par matériau.
- Ce qui a déjà été vu avant de figer la fiche : la couverture du reflet sur `lego` (E007, E009), le résidu mat
  (E015), et les sorties de l'ancienne chaîne sur `lego`. Aucun taux de pics de `lego` au sens d'E018 n'a été
  calculé ni regardé, ni par l'agent, ni par le relecteur.
- Méthode, **figée le 2026-12-13 avant tout calcul** (commit de cette fiche) :
  - **Verdict.** `matseg.pics lego_d8`, code et constantes d'E018 sans changement : graine 0, 2 500 points par
    morceau, 6 variantes de découpage.
  - **Profils, rapportés avec le même calcul de pics** (code nouveau, `matseg/profil.py`, qui ne décide rien) :
    - par classe d'angle au reflet (0 à 1°, 1 à 1,5°, 1,5 à 2°, 2 à 3°, 3 à 4°, 4 à 6°, 6 à 10°) : mesures et
      pics, pour chaque zone des masques (`transparent`, `specular`, aucun des deux)
    - par classe de diffus : les points hors du masque `transparent`, ayant au moins une mesure dans la bande,
      rangés en 5 classes de même effectif selon leur diffus ajusté. Par classe : albédo gris médian, mesures
      et pics dans la bande de 10°, mesures et pics à moins de 2° du reflet
    - par morceau : part des mesures de la bande à moins de 2° du reflet, et taux de pics parmi elles.
- Critères, **figés avant le calcul** :
  - C1, nombre de matériaux : 1 groupe. 2 groupes sont acceptés si le masque `transparent` pèse au moins 2 fois
    plus dans le plus petit groupe que dans l'objet. 3 groupes ou plus : non tenu.
  - C2, stabilité : les 6 variantes de découpage donnent le même nombre que la graine 0.
  - C3, couleur : entre la classe de diffus la plus sombre et la plus claire, le taux de pics sur la bande de
    10° varie de moins d'un facteur 3, le facteur de la règle de coupure. Au-delà, la règle peut couper un même
    plastique selon sa couleur, ce que P1 interdit.
  - Réussite si C1, C2 et C3. Un C1 tenu avec des taux au plancher partout sera dit tel : le « 1 » serait alors
    celui d'un objet mat, comme `rock`, et ne prouverait rien.
  - Le taux à moins de 2° par classe de diffus est rapporté pour séparer l'effet de l'albédo de celui de la
    géométrie. Il ne juge pas : les couleurs ne sont pas réparties au hasard sur les faces.
- Prévisions, écrites avant le calcul :
  - les taux ne sont pas au plancher : le plastique brille. Mais plus bas que la boule (3,4 %), car la table en
    d8 lisse les reflets nets et les faces planes concentrent les angles
  - C1 et C2 incertains : des faces planes donnent des morceaux aux répartitions d'angle très différentes, donc
    des taux qui peuvent différer d'un facteur 3 sans changement de matière
  - C3 : le taux baisse quand le diffus monte. La simulation du relecteur donne un facteur 2,6 entre un support
    noir et un support blanc pour un vernis net. Pour un reflet moins net, l'écart attendu est plus grand, et
    le facteur 3 peut être franchi
  - zone `transparent` : taux différent de celui des briques opaques, sens inconnu.
- Méthode et paramètres : fiche figée au commit `b0fc487`, code au commit `4325b28` (`matseg/profil.py`, et
  `matseg/pics.py` qui renvoie en plus le diffus de chaque point, sans autre changement). Sur processeur, 25 s
  par commande.

  ```
  uv run python -m matseg.pics lego_d8 --sortie runs/E021_pics_lego
  uv run python -m matseg.profil lego_d8
  uv run pytest
  ```
- Métriques : nombre de groupes, taux de pics par morceau, par classe d'angle, par classe de diffus, par zone.
- Sorties : `runs/E021_pics_lego/` (`lego_d8.json`, `lego_d8_profil.json`, étiquettes, deux figures).
- Résultats :
  - **Critères figés non tenus : C1 et C2 échouent, C3 tient.**
  - **C1, non tenu.** 2 groupes : 18 247 points et 1 753 points. Le petit groupe est un seul morceau, sans
    rapport avec les briques transparentes : le masque `transparent` y pèse 2,2 %, contre 11,4 % dans l'objet.
    Il est à 97 % dans le masque `specular`. Lu sur la figure : un flanc vertical du modèle.
  - **C2, non tenu.** Les 6 variantes de découpage donnent 1 groupe. La graine 0 est la seule à en donner 2.
  - **C3, tenu.** Taux sur la bande de 10° par classe de diffus, de la plus sombre à la plus claire :

    | Albédo gris médian | Mesures | Taux sur la bande | Taux à moins de 2° |
    |---|---|---|---|
    | 0,07 | 24 114 | 2,48 % | 15,5 % (115 sur 741) |
    | 0,17 | 15 381 | 3,01 % | 30,7 % (132 sur 430) |
    | 0,28 | 14 968 | 1,85 % | 15,5 % (43 sur 278) |
    | 0,38 | 19 879 | 1,12 % | 15,6 % (86 sur 550) |
    | 0,54 | 14 497 | 1,46 % | 16,9 % (46 sur 272) |

    Facteur 1,7 entre la plus sombre et la plus claire, 2,7 entre les deux extrêmes du tableau. Le taux baisse
    bien quand le diffus monte, comme prévu, sans franchir le facteur 3. À moins de 2° du reflet, l'effet
    disparaît (15 à 17 %, sauf une classe à 31 %). La couleur joue donc sur les ailes du reflet, pas sur son
    centre.
  - Les taux ne sont pas au plancher : 2,12 % sur l'objet, 0,67 à 4,08 % pour les 7 morceaux du grand groupe.
    Le plastique est vu comme brillant. Prévision juste, sauf que deux morceaux dépassent la boule (3,4 %).
  - **Cause de la coupure fausse : la géométrie (D1 de la relecture).** Par morceau, trié :

    | Morceau | Mesures de la bande | Part à moins de 2° | Taux à moins de 2° | Taux sur la bande | Groupe |
    |---|---|---|---|---|---|
    | 3 | 5 775 | 0,36 % | 0 % (0 sur 21) | 0,10 % | petit |
    | 2 | 6 150 | 0,81 % | 8,0 % | 0,67 % | grand |
    | 7 | 10 619 | 1,81 % | 9,9 % | 1,02 % | grand |
    | 1 | 14 801 | 2,20 % | 5,8 % | 1,72 % | grand |
    | 4 | 13 487 | 2,97 % | 20,5 % | 1,74 % | grand |
    | 6 | 22 685 | 3,40 % | 20,5 % | 2,53 % | grand |
    | 5 | 8 122 | 2,50 % | 27,1 % | 3,48 % | grand |
    | 0 | 11 933 | 2,69 % | 28,0 % | 4,08 % | grand |

    - la part des mesures proches du reflet varie d'un facteur 9 entre morceaux (0,36 à 3,4 %). Sur la boule,
      elle va de 3,7 à 4,1 %. Le taux sur la bande suit cette part (corrélation de rang de 0,81)
    - le morceau 3 n'a que 21 mesures à moins de 2° du reflet. Son taux retombe au plancher (0,13 %), 5 fois
      sous le morceau suivant, et la règle coupe. Rien ne dit que sa matière diffère : la bande ne l'a
      presque pas regardé là où un reflet se voit
    - réserve : 0 pic sur 21 mesures proches reste peu probable si ce flanc brillait comme les morceaux à 20 %
      et plus (1 % de chances), et banal au niveau du morceau 1 (28 %). Non tranché.
  - **Près du reflet, `lego` ne répond pas comme la boule.** Taux de pics par classe d'angle, tout l'objet :

    | Angle au reflet | Mesures | Pics | Taux | Boule (relecture) |
    |---|---|---|---|---|
    | moins de 1° | 556 | 94 | 16,9 % | 100 % |
    | 1 à 1,5° | 671 | 127 | 18,9 % | 96 % |
    | 1,5 à 2° | 1 057 | 206 | 19,5 % | 50 % |
    | 2 à 3° | 3 262 | 489 | 15,0 % | 7 % |
    | 3 à 4° | 4 964 | 429 | 8,6 % | 0,5 % |
    | 4 à 6° | 16 479 | 390 | 2,4 % | 0,01 % |
    | 6 à 10° | 66 583 | 252 | 0,4 % | 0 |

    - le profil est plat jusqu'à 3°, puis s'étale : un pic de `lego` est à 3,1° du reflet en médiane, 6,4° au
      9e décile. 1,6 % des pics sont saturés
    - à moins de 2° du reflet, 81 % des mesures ne sont pas des pics. L'absence de pic près du reflet n'est donc
      pas une preuve forte sur cet objet, contrairement à la boule. Causes possibles, non départagées : normales
      du maillage scanné moins justes que celles d'une sphère exacte, reflets lissés en d8, tenons et arêtes,
      reflet réellement plus large
  - Par zone des masques, taux sur la bande et à moins de 2° : `specular` 2,32 % et 33 %, aucun masque 1,79 % et
    14 %, `transparent` 4,52 % et 38 % (13 mesures proches seulement). Aucun écart d'un facteur 3 sur la bande.
    Les briques transparentes ne se détachent pas par cette preuve.
  - Taux témoin de l'objet : 0,13 %, jusqu'à 0,32 % sur un morceau. C'est plus que sur `rock` (0) : il y a des
    pics loin du reflet, non expliqués (inter-réflexions entre briques, tenons).
- Conclusion et suite :
  - Échec au sens des critères. La preuve d'E018, inchangée, voit bien un plastique brillant et ne le coupe pas
    par couleur. Mais elle le coupe une fois sur sept selon le découpage, pour une raison de géométrie.
  - Le défaut D1 de la relecture est confirmé sur un objet réel : le taux sur la bande de 10° mesure autant la
    répartition des angles d'un morceau que sa matière.
  - Le défaut D2 (albédo) est réel mais ne suffit pas à couper ici : facteur 1,7 à 2,7, sous le facteur 3.
  - Le remède proposé par la relecture, décider sur les mesures à moins de 1,5 à 2° du reflet, ne se transpose
    pas tel quel : sur `lego`, ces mesures ne sont des pics que 17 à 19 fois sur 100, et elles sont rares
    (2,4 % de la bande, 0,4 % sur un flanc). Un profil de pics selon l'angle, estimé par groupe, reste une
    idée à essayer, rien de plus.
  - Mesuré : tous les chiffres ci-dessus, sur un seul objet, en d8, à 20 000 points. Supposé : que le flanc du
    petit groupe soit du même plastique que le reste (aucune annotation), et les causes du profil plat.
  - Rien n'entre dans la chaîne. Aucun nouvel essai n'est lancé d'office.
### E022. Les pics des sphères synthétiques sont-ils reproductibles à l'échelle du pixel ?

- Numéro d'origine : E018, sur la branche `exp/E018-controle-pics` de Mathis. Renuméroté E022 le 2026-12-13 à la fusion avec
  les essais locaux E018 à E021, faits plus tôt le même jour (voir le journal).

- Question : dans les deux demi-rendus de chaque pose et LED, le même pixel près du reflet prédit
  dépasse-t-il le voisinage ? Comparer les contrôles mat et brillant de `s00`, puis les deux régions de
  `s01` si l'archive est disponible. Unité de comptage : un couple pose et LED.
- Auteur et branche : Codex, `exp/E018-controle-pics`. Contrôle de S18 et S22. Aucune segmentation calculée.
- Données hors dépôt sous `MATERIALS_SEG_DATA` : `cluster/banc.tar` et les archives de `synthetic/cluster/`.
- Protocole avant lecture des intensités : prendre les poses de 0 à 83 par pas de 7 et toutes les LED.
  Projeter la position miroir calculée avec la sphère et les positions de la caméra et de la LED.
  Par demi-rendu, diviser le niveau de gris linéaire par sa médiane entre 5 et 8 pixels du centre prédit.
  Retenir dans le disque de rayon 2 pixels le maximum du minimum des deux rapports au même pixel.
  Compter un pic à partir d'un facteur 3, seuil exploratoire issu du diagnostic d'E013. Exclure les
  couples à fond nul et en donner le nombre. Mesurer aussi l'aire en pixels à mi-hauteur au-dessus du
  fond dans le disque de rayon 4 sur la moyenne des deux profils normalisés. Sur `s01`, écarter les
  centres à moins de 6 mm de la coupe et utiliser les étiquettes uniquement pour le bilan.
- Limites : géométrie exacte, reflets attendus, deux graines de rendu. La répétition ne constitue ni une
  seconde direction ni une validation sur des photos. Les poses et LED ne sont pas indépendantes.
- Protocole et calcul au commit `5ee9d40`. Exécution autonome sur processeur avec Python 3.14, NumPy 2.4.0 et
  OpenCV 4.13.0 avec EXR, hors de l'environnement Python 3.13 de la chaîne. Le calcul décode les EXR en
  mémoire et n'utilise aucun modèle appris. Aucun rendu supplémentaire. Commandes dans le dossier de la
  méthode, avec `MATERIALS_SEG_DATA` défini comme ci-dessus.

  ```
  python controle_pics.py s00_sphere_brillante s00_sphere_mate
  python controle_pics.py s01_sphere_coupee
  python figure_pics.py
  ```

  La dernière commande, ajoutée avec les résultats, trace la couverture avec Matplotlib à partir des JSON.
  Sorties dans `runs/E022_controle_pics/`, un JSON par scène et `couverture.png`. La pose 70 a été choisie
  après le calcul pour illustrer le cas où les deux côtés sont échantillonnés.
- Les archives de rendus contiennent 168 marqueurs de fin chacune. SHA-256 des fichiers `.tar` utilisés.

  | Scène | SHA-256 |
  |---|---|
  | `s00_sphere_mate` | `ba74f527d6bb5200fb730b3c1cb772dbe0964514c63b24b5f76358f564b984b3` |
  | `s00_sphere_brillante` | `9d0ad9bc395350237380edb158cbdadeb812d45d3566ec2374940fd7fc1536c8` |
  | `s01_sphere_coupee` | `b203b5df3c0e2f490925001706157293724bea8f24053a3ec99daefc80846720` |

- Résultats. Sur chacune des trois scènes, 360 couples et 11 fonds nuls aux mêmes positions. Sur `s01`,
  le plan calculé à partir de la coupe classe correctement tous les centres des faces. Les étiquettes
  servent uniquement à répartir les mesures dans le tableau. La bande écartée est donnée à part.

  | Zone | Pics / couples valides | Rapport médian | Aire médiane des pics à mi-hauteur (pixels) |
  |---|---:|---:|---:|
  | Sphère mate | 0 / 349 | 1,012 | sans pic |
  | Sphère brillante | 349 / 349 | 624,617 | 1 |
  | Sphère coupée, côté mat | 0 / 48 | 1,014 | sans pic |
  | Sphère coupée, côté brillant | 253 / 253 | 37,121 | 7 |
  | Sphère coupée, bande écartée | 32 / 48 | 36,242 | 7 |

- Conclusion. Le signal est net aux positions prédites, avec une couverture très inégale. Hors bande, seules
  les poses 0, 7, 63 et 70 sur les douze fournissent au moins une occasion exploitable de chaque côté.
  L'aire médiane d'un pixel sur la sphère brillante correspond à 252 cas sur 349 à un seul pixel.
  Le rapport sur ces EXR bruts ne se transpose pas directement à un capteur saturé. Le seuil 3 par
  rapport au voisinage diffère du seuil 3 par rapport au diffus d'E013. La statistique régionale et
  l'estimation du nombre de matériaux restent à tester sans les étiquettes.

### E023. Les pics locaux permettent-ils une partition à nombre libre ?

- Numéro d'origine : E019, sur la branche `exp/E019-pics-locaux` de Mathis. Renuméroté E023 le 2026-12-13 à la fusion avec
  les essais locaux E018 à E021, faits plus tôt le même jour (voir le journal).

- Codex, `exp/E019-pics-locaux`, 2026-12-13. Comparer à E016 sans frontière ni nombre fournis.
- Protocole avant lancement. Sur les rendus Blender de `s01`, puis de `s02a`, tirer uniformément en aire
  6 000 points (graine 19), conserver les points non vus dans la note, utiliser les deux demi-rendus
  moyennés des 84 poses et la calibration de synthèse. Contrôles sur les deux sphères homogènes `s00`.
  Les deux méthodes reçoivent les mêmes mesures. Aucune carte de réflectance en entrée. Réserver les
  indices de faces et les étiquettes à une évaluation séparée. E022 a déjà servi à explorer les pics
  sur 12 poses de `s01`, ce n'est donc pas un test sur un objet inédit.
- Comparer K libre, ARI sur tous les points, mIoU après appariement avec zéro pour les groupes sans
  correspondant, précision, rappel et IoU par matière. Distinguer les points vus des points propagés.
  Garder les mêmes réglages pour tous les objets. Succès recherché : localiser les deux séparations
  mieux qu'E016 en ARI et mIoU sans scinder les témoins. Rapporter aussi les échecs.
- Variante figée avant le premier calcul des scores : contraste angulaire par point centré sur la médiane
  entre 16 et 28 degrés, échelle 0,10, regroupement des occasions sur 24 puis 64 voisins. Propositions
  récursives sur quatre bandes sous 9 degrés, vérification sur 42 autres poses, réestimation sur toutes
  les poses. Propagation des ancrages par distance sur le graphe. Les seuils de `matseg/pics_locaux.py`
  sont exploratoires. Même configuration pour les quatre scènes. Les seuils ne proviennent pas d'une
  optimisation sur les segmentations. Les effectifs d'E016 étaient déjà connus.

- Commandes depuis le dossier de la méthode avec Python 3.13 (`uv sync --frozen`), processeur, 6 fils
  OpenMP. Racine dans `MATERIALS_SEG_DATA` comme en E022. Dans les commandes, `SCENES` désigne la liste
  `s01_sphere_coupee s02a_tache_3 s00_sphere_mate s00_sphere_brillante`, dans cet ordre.
  - `python -m matseg.banc_exr SCENES` au commit `f357a06`
  - `python -m matseg.comparer_exr e016 SCENES` à `d3597a1` (sortie JSON du candidat purement diffus
    corrigée à `546ecc4`, sans changement de prédiction)
  - `python -m matseg.comparer_exr pics SCENES` à `546ecc4`
  - `python -m matseg.noter_exr SCENES` à `9810b49`, résultats dans `runs/E023/<scène>/`.
- Sur `s01`, E016 trouve 2 groupes, ARI 0,004, mIoU 0,345. E023 en trouve 3, ARI 0,199, mIoU 0,356.
  Sur `s02a`, E016 donne 1 groupe, ARI 0 et mIoU 0,483. E023 en trouve 3, ARI 0,075, mIoU 0,275.
  La tache couvre 208 des 6 000 points. E023 en retrouve 200 mais ajoute 1 151 faux positifs.
  Les deux méthodes conservent 1 groupe sur chacun des deux témoins.
- Échec du critère de réussite. Les voisinages près des limites peuvent produire un profil intermédiaire
  reproductible. Les angles loin du pic se transfèrent mal d'un point à un autre. À tester en E024.

### E024. Vérifier les profils sur les points individuels

- Numéro d'origine : E020, sur la branche `exp/E019-pics-locaux` de Mathis. Renuméroté E024 le 2026-12-13 à la fusion avec
  les essais locaux E018 à E021, faits plus tôt le même jour (voir le journal).

- Codex, 2026-12-13. Après examen des erreurs d'E023, tester une vérification par modèle de reflet
  GGX avec une couleur diffuse ajustée par point et pose, puis régulariser sur le graphe. Aucun K fourni.
  Les deux scènes demandées passent en développement. Figer la variante avant de noter également
  `s02b_tache_10` et `s03_croisement`, jusque-là non notées. Garder les mêmes métriques et témoins.
  Le succès reste une amélioration simultanée d'ARI et de mIoU face à E016 sur les cibles sans faux
  découpage des témoins. Rapporter séparément les résultats sur les nouvelles scènes.
- Avant correction des ombres, au commit `fc21eda`, la vérification par point donne une IoU de 0,958
  sur la tache mais seulement 0,038 d'ARI sur `s01`. Diagnostic sur les mesures considérées valides avec
  n·l et n·v au-dessus de 0,35 : un rayon bloqué par le plateau explique les 28 293 mesures de `s01`
  sous 0,1 de réflectance apparente et 21 274 des 21 277 de `s02a`. Le premier chargeur ne traçait
  que les ombres de l'objet. Rejouer les trois méthodes avec l'intersection du disque de support fournie
  par la scène, sans modifier la segmentation ni employer de seuil d'intensité pour cette correction.
- Données et commandes. Les quatre tables d'E023 sont complétées par les deux autres scènes au commit
  `b5f3560`. Prédictions corrigées à `b6b52b9`, notation et figure à `d15ce97`. Commandes PowerShell
  depuis le dossier de la méthode. La première commande Python régénère les six tables depuis les archives,
  inutile si elles existent déjà. Les commandes ci-dessous rejouent aussi l'analyse avec le code final.

  ```powershell
  $env:OMP_NUM_THREADS = '6'
  $env:OPENBLAS_NUM_THREADS = '1'
  $scenes = 's01_sphere_coupee','s02a_tache_3','s00_sphere_mate','s00_sphere_brillante','s02b_tache_10','s03_croisement'
  uv sync --frozen
  .venv/Scripts/python -m matseg.banc_exr @scenes
  .venv/Scripts/python -m matseg.comparer_exr e016 @scenes
  .venv/Scripts/python -m matseg.comparer_exr verifies @scenes
  .venv/Scripts/python -m matseg.comparer_exr pics @scenes
  .venv/Scripts/python -m matseg.noter_exr @scenes
  .venv/Scripts/python -m matseg.planche_exr
  ```

- Sorties dans `runs/E024/`. Le CSV regroupe les scores. La planche montre les poses 81 et 26, choisies
  après calcul pour montrer les deux zones. Le fond de référence est évalué sur les mêmes points que les
  prédictions. L'affichage par plus proche point n'entre pas dans les scores. Le dossier de chaque scène
  contient les étiquettes, les diagnostics et les scores. Pour rejouer les essais initiaux, ajouter
  `--sans-plateau` aux commandes de prédiction et de notation. Les sorties initiales vont dans `runs/E023/`.
- Entrées communes. Les EXR linéaires sont moyennés sur les deux graines par pose et LED puis corrigés de
  la couleur de la LED, de son anisotropie, de la distance et de la puissance (division par 4π pour la
  source ponctuelle). Vérification sur la sphère mate à albédo 0,5 de `s00`. Les valeurs HDR dépassant
  0,9 restent utilisables. Il n'y a pas d'écrêtage du capteur dans ces rendus. Les normales interpolées du
  modèle et les positions sont connues. Le code de segmentation ne lit ni `materiau_face`, ni attribut
  de couleur, ni rugosité, ni passe de vérité. Les indices de faces servent uniquement à la notation.
  Les deux chaînes disposent des mêmes observations, y compris les mêmes masques. La correction retire
  42 804 mesures sur `s01` et 32 943 sur `s02a`, toutes incidences confondues.
- `e016` appelle directement `chaine.segmenter_revisee` sans modifier ses paramètres. `pics` est la
  variante locale d'E023. `verifies` reprend ses scissions, ajuste la largeur sur les points centraux bien
  observés puis fusionne les candidats de largeurs proches. Grille GGX de 40 valeurs de 0,0025 à 0,95,
  F0 fixé à 0,04, rapport minimal de largeurs de 1,6. Le diffuseur est ajusté par point et pose sur les LED
  valides. Une coupe de graphe utilise le log des coûts avec un poids de frontière de 0,12. Aucun seuil
  de surface fourni. Les réglages sont exploratoires. Les profils locaux et le modèle vérifié restent
  des variantes de recherche.
- **Résultats corrigés** sur les 6 000 points de chaque scène. Dans chaque colonne figurent K, ARI et mIoU.

  | Scène | E016 | Pics locaux | Pics vérifiés |
  |---|---|---|---|
  | Sphère coupée | 3 / 0,078 / 0,233 | 3 / 0,425 / 0,442 | 2 / 0,902 / 0,951 |
  | Tache 3 % | 1 / 0,000 / 0,483 | 2 / 0,289 / 0,555 | 2 / 0,974 / 0,976 |
  | Sphères homogènes prises séparément | 1 / 1 / 1 | 1 / 1 / 1 | 1 / 1 / 1 |
  | Tache 10 %, contrôle | 2 / 0,033 / 0,371 | 3 / 0,388 / 0,470 | 2 / 0,911 / 0,931 |
  | Croisement, contrôle | 3 / 0,417 / 0,624 | 2 / 0,365 / 0,399 | 3 / 0,368 / 0,608 |

- Sur la sphère, 150 erreurs dont 148 sur des points vus mais jamais à moins de 6° du reflet.
  Sur la petite tache, les 208 points positifs du tirage sont retrouvés, avec 10 faux positifs.
  L'IoU vaut 208/218 = 0,954. Le tirage en aire donne 3,47 % des points pour une tache d'aire 3,00 %.
  Les 667 points non vus de la sphère et les 1 275 de la seconde scène sont tous mats et bien propagés.
  L'ARI sur les seuls points vus vaut respectivement 0,891 et 0,973.
- Le critère est atteint sur les deux scènes de développement. Sur la tache de 10 %, 633 vrais positifs
  et 87 faux positifs, IoU 0,879. Sur le croisement, E016 reste meilleur. La variante vérifiée classe
  correctement les 2 904 points ayant au moins une mesure valide à moins de 6° du reflet, mais se trompe
  sur 959 des 2 225 autres points vus et 546 des 871 non vus. Elle affecte à la finition mate 816 points
  brillants et 679 satinés. La couverture à 6° sert ici au diagnostic, elle ne remplace pas Q18.
- Limites : les contrôles reprennent le même dispositif et le même moteur de rendu. Le contrôle à 10 %
  est de la même famille que la petite tache. Le modèle suppose des diélectriques isotropes à F0 commun.
  Une même couleur diffuse à l'intérieur des deux scènes cibles ne prouve pas l'invariance à l'albédo.
  Les normales de rendu sont privilégiées par rapport à une géométrie reconstruite. Un seul tirage de
  points et un seul partage des poses. Aucune conclusion de transfert à MARTINE.

### E025. Sensibilité aux normales

- Numéro d'origine : E021, sur la branche `exp/E019-pics-locaux` de Mathis. Renuméroté E025 le 2026-12-13 à la fusion avec
  les essais locaux E018 à E021, faits plus tôt le même jour (voir le journal).

- Codex, 2026-12-13, `exp/E019-pics-locaux`. À réglages inchangés, sur `s01` et `s02a`, comparer E016
  et E024 à une rotation de 2° de chaque normale dans une direction tangente aléatoire indépendante,
  graine 21. Les vues, positions, visibilités et ombres restent inchangées. Recalculer le masque angulaire
  du diffus d'E016. Mêmes métriques qu'E023. Test de sensibilité isolé, sans prétendre reproduire une
  reconstruction réelle.
- Commandes à `483492d`, notation finale à `d15ce97`, sorties dans `runs/E025/`.

  ```powershell
  .venv/Scripts/python -m matseg.comparer_exr verifies s01_sphere_coupee s02a_tache_3 --bruit
  .venv/Scripts/python -m matseg.comparer_exr e016 s01_sphere_coupee s02a_tache_3 --bruit
  .venv/Scripts/python -m matseg.noter_exr s01_sphere_coupee s02a_tache_3 --bruit --methodes e016 verifies
  ```

- E016 donne 3 et 1 groupes, ARI de 0,077 et 0,000. La variante vérifiée conserve 2 groupes par objet,
  ARI de 0,882 puis 0,898, mIoU de 0,941 puis 0,912. Sur la tache, 175 points retrouvés, 33 manqués,
  3 faux positifs. IoU de 0,829, contre 0,954 sans perturbation. Les petites régions sont sensibles
  aux erreurs de normales même quand le nombre de matériaux reste juste.

### E026. Toutes les méthodes de la branche sur les mêmes mesures du banc rendu au cluster

- Question : avec les mêmes mesures, les mêmes points et la même notation, comment se classent les méthodes de la
  branche sur le banc de synthèse rendu au cluster ? Lesquelles tiennent quelles scènes, et pourquoi ?
- Auteur et branche : xelema avec un agent, `exp/E026-comparaison-banc`, partie de `methode/ajustement-physique`
  après la fusion des essais locaux (E018 à E021) et de ceux de Mathis (E022 à E025).
- Données : `MATERIALS_SEG_DATA/synthetic-cluster/`, les 12 scènes du banc (`docs/banc-synthese.md` sur la branche
  `feat/banc-synthese`), rendues sur le cluster, au format de MARTINE (`mvps/d8`, une image par LED, bruit de capteur,
  écrêtage à 1). Plus `s00_ensemble` : les deux sphères `s00` traitées ensemble, décalées de 10 m.
- Lecture : `charger_scene(..., jeu="synthetic-cluster")`, sans autre changement que la racine. 20 000 points tirés
  uniformément en aire (graine 0), table des mesures de MARTINE (`mesures.rassembler`), mise en cache sous
  `derived/mesures/synthetic-cluster/` (0,7 Go par scène). Les ombres du plateau tournant sont ajoutées, comme en
  E024 : le plateau n'est pas dans le maillage donné. Sa géométrie (centre, axe, rayon) est lue dans
  `verite/scene.json`. C'est le dispositif et non la matière. Sur MARTINE, elle se déduirait des poses et du point
  le plus bas du maillage, ce qui n'est pas fait.
- Échelle : celle de MARTINE (`ECHELLE_RVB`, E013), pas l'exposition du banc. D'après les réglages du banc
  (exposition 3,729, couleur des LED), la vraie échelle est 1,2 à 1,6 fois plus grande selon le canal (calculé,
  non mesuré). Les méthodes à amplitude fixe (E024, F0 de 4 %) reçoivent donc un reflet sous-estimé, comme sur le
  réel si l'albédo supposé en E013 est faux.
- Méthodes, toutes sans le nombre de matériaux sauf la référence par la couleur :
  - `couleur` : k-moyennes sur l'albédo de Lambert RVB par point, **avec le vrai nombre de matériaux**. Référence à
    battre (`PROJET.md`), pas une méthode
  - `e016` : la chaîne révisée, à 6 000 et 20 000 points
  - `e018`, `e020_modes`, `e020_melange` : taux de pics par morceaux, puis par fenêtres, à 20 000 points
  - `e023_pics_locaux`, `e024_pics_verifies` : les variantes de Mathis, à 6 000 points (leur densité d'origine) et
    à 20 000. Les mesures leur sont passées au format de `banc_exr` par `banc_cluster.vers_e019`
  - `e027_lobes` : la méthode d'E027, à 6 000 points
- Métriques : nombre de matériaux, ARI, mIoU après appariement hongrois (une matière sans groupe compte 0), ARI
  contre la couleur de base quand elle a au plus 10 valeurs. La mIoU sert de score commun : l'ARI vaut 0 dès qu'une
  scène à une seule matière est coupée.
- Commandes, depuis le dossier de la méthode, au commit `ef8fea4` :

  ```
  $env:MATERIALS_SEG_DATA = "D:/materials-seg-data"
  uv run python -m matseg.banc_cluster s01_sphere_coupee s02a_tache_3 ...   # les 13 scènes, toutes les méthodes
  uv run python -m matseg.banc_cluster --bilan                               # comparaison.csv, .md et .png
  ```

  La première passe (toutes les méthodes sauf E027) a tourné avant ce commit, avec le même code de lecture. Une
  passe ne recalcule que les méthodes demandées (`--methodes e027_lobes_6000`) et garde les autres résultats.
  Environ 7 minutes par scène sur processeur, dont 3 pour E016 à 20 000 points.
- Sorties : `runs/E026/<scène>/` (étiquettes, `scores.json`), `runs/E026/comparaison.csv`, `.md` et `.png`.
- Résultats, mIoU et nombre trouvé sur nombre vrai :

  | Scène | couleur* | E016 6k | E016 20k | E018 | E020 P | E020 F | E023 6k | E023 20k | E024 6k | E024 20k | E027 |
  |---|---|---|---|---|---|---|---|---|---|---|---|
  | `s00_sphere_mate` | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) |
  | `s00_sphere_brillante` | 1,00 (1/1) | 0,58 (2/1) | 0,59 (2/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 0,97 (2/1) |
  | `s00_ensemble` | 0,97 (2/2) | 0,85 (2/2) | 0,85 (2/2) | 1,00 (2/2) | 1,00 (2/2) | 1,00 (2/2) | 0,70 (2/2) | 0,63 (2/2) | 0,58 (2/2) | 0,54 (2/2) | 0,27 (2/2) |
  | `s01_sphere_coupee` | 0,31 (2/2) | 0,38 (3/2) | 0,39 (3/2) | 0,25 (1/2) | 0,62 (2/2) | 0,62 (2/2) | 0,79 (3/2) | 0,79 (3/2) | 0,94 (2/2) | 0,92 (2/2) | 0,89 (2/2) |
  | `s02a_tache_3` | 0,39 (2/2) | 0,48 (1/2) | 0,49 (1/2) | 0,44 (2/2) | 0,80 (2/2) | 0,80 (2/2) | 0,82 (3/2) | 0,91 (2/2) | 0,97 (2/2) | 0,88 (2/2) | 0,96 (2/2) |
  | `s02b_tache_10` | 0,44 (2/2) | 0,39 (2/2) | 0,38 (2/2) | 0,52 (3/2) | 0,82 (2/2) | 0,82 (2/2) | 0,88 (3/2) | 0,87 (3/2) | 0,99 (2/2) | 0,95 (2/2) | 0,97 (2/2) |
  | `s02c_bande` | 0,38 (2/2) | 0,49 (1/2) | 0,49 (1/2) | 0,49 (1/2) | 0,55 (2/2) | 0,51 (2/2) | 0,49 (1/2) | 0,49 (1/2) | 0,49 (1/2) | 0,49 (1/2) | 0,70 (2/2) |
  | `s03_croisement` | 0,35 (3/3) | 0,66 (3/3) | 0,65 (3/3) | 0,28 (2/3) | 0,44 (2/3) | 0,42 (2/3) | 0,33 (2/3) | 0,51 (3/3) | 0,58 (3/3) | 0,54 (3/3) | 0,94 (3/3) |
  | `s04_facettes` | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) |
  | `s05_rock` | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) |
  | `s06a_reflets` | 0,22 (5/5) | 0,35 (4/5) | 0,33 (4/5) | 0,24 (3/5) | 0,34 (4/5) | 0,34 (3/5) | 0,42 (5/5) | 0,26 (5/5) | 0,12 (2/5) | 0,11 (2/5) | 0,53 (5/5) |
  | `s06b_rugosite_variable` | 1,00 (1/1) | 0,74 (2/1) | 0,75 (2/1) | 1,00 (1/1) | 0,66 (3/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) | 1,00 (1/1) |
  | `s07_bol` | 0,83 (2/2) | 0,28 (1/2) | 0,28 (1/2) | 0,28 (1/2) | 0,28 (1/2) | 0,28 (1/2) | 0,28 (1/2) | 0,28 (1/2) | 0,28 (1/2) | 0,28 (1/2) | 0,82 (2/2) |
  | moyenne mIoU | 0,684 | 0,631 | 0,630 | 0,653 | 0,731 | 0,753 | 0,747 | 0,748 | 0,764 | 0,747 | 0,849 |
  | K juste | 13/13 | 6/13 | 6/13 | 7/13 | 9/13 | 10/13 | 7/13 | 9/13 | 10/13 | 10/13 | 12/13 |

  `couleur*` reçoit le vrai nombre de matériaux. 6k et 20k : 6 000 et 20 000 points.

- Lecture :
  - La couleur seule échoue là où elle doit échouer (`s01`, `s02`, `s03`) même avec le vrai nombre. Elle réussit
    sur `s07_bol` (0,83) pour une raison géométrique : l'intérieur du bol reçoit plus de lumière réfléchie, ce qui
    éclaircit son albédo apparent.
  - E024 (Mathis) est la meilleure méthode existante : 0,764 de mIoU moyenne, 10 nombres justes sur 13. Elle
    se transpose bien des rendus de Mathis à ceux-ci (`s01` : ARI de 0,87 ici, 0,90 dans E024).
  - E016 sépare mieux le croisement `s03` que les variantes à pics (0,66), mais rate les taches et la bande, et
    coupe la sphère brillante et la rugosité variable en deux.
  - E018 et E020 sont les seules à séparer parfaitement les deux sphères isolées (`s00_ensemble`, 1,00). Leur taux
    de pics est une preuve robuste quand un objet entier n'a aucun pic. Elles échouent dès que la frontière est à
    l'intérieur d'un objet.
  - Aucune méthode existante ne trouve la bande de 3 mm (`s02c`) ni l'intérieur émaillé du bol (`s07`).
  - E027 a la meilleure moyenne (0,849, 12 nombres justes sur 13), mais **ses chiffres sur ce banc sont des
    chiffres de développement** : elle a été réglée en regardant ces scènes (voir E027). Elle échoue sur
    `s00_ensemble` (0,27), que les méthodes à taux de pics tiennent.
- Limites : un seul tirage de points, un seul rendu par scène, un seul dispositif. E023 et E024 avaient été
  développées sur `s01` et `s02a` d'un autre rendu du même banc. La référence par la couleur reçoit le vrai nombre.
- Conclusion : aucune méthode ne gagne partout. Les preuves se complètent : taux de pics (un objet sans aucun
  pic), largeur et amplitude du lobe (frontières internes, métaux, croisement), coût robuste d'E016. La suite est
  de juger E027 sur des données qu'elle n'a pas vues (E028).

### E027. Lobe de reflet par point à amplitude libre, nombre de matériaux par les ancres

- Question : en réunissant les pistes de la branche, peut-on tenir sur le banc les cas qu'aucune méthode ne tient
  seule (bande étroite, bol, métaux colorés, croisement) sans casser les contrôles à une seule matière ?
- Auteur et branche : xelema avec un agent, `exp/E026-comparaison-banc`. Code : `matseg/lobes.py`,
  `tests/test_lobes.py`. Commit figé : `ef8fea4`.
- **Ce n'est pas un essai à critères figés.** La méthode a été construite en regardant les scores du banc, scène
  par scène. Ses chiffres sur le banc mesurent ce qu'elle sait faire sur des cas qu'on lui a montrés. Le jugement
  sur des données non vues est E028.
- Principe, de bout en bout, sans nombre de matériaux fourni ni carte de réflectance :
  1. **Mesures** : réflectance apparente q = π I / (E n·l) de chaque point sous chaque LED, comme E024. Mesures
     valides avec n·l et n·v au-dessus de 0,35, au moins 5 LED par vue. Le centre des pics est gardé.
  2. **Diffus retiré vue par vue** : par point, par pose et par canal, on retire une constante (la couleur diffuse,
     libre) et une forme (1 − n·l)⁵ (le diffus sous un vernis baisse en incidence rasante). L'albédo ne pèse donc
     jamais sur la décision (P1).
  3. **Lobe par point** : pour 48 largeurs GGX (α de 0,0015 à 0,95), l'amplitude par canal qui explique le mieux le
     reste, par moindres carrés, positive. Trois sommes par point suffisent ensuite à évaluer exactement le coût
     de n'importe quel lobe. L'amplitude libre par canal voit un métal (F0 de 0,5 à 1) et la couleur de son reflet
     (Q14). E024 imposait un F0 de 4 %.
  4. **Candidats** : les points où le lobe explique au moins la moitié de la variance entre LED, avec au moins deux
     mesures à moins de 6° du reflet. Regroupement hiérarchique en largeur, amplitude et teinte (facteur 3). Sous
     une largeur de 0,03, deux lobes de même A α² sont réunis. Un candidat reste s'il est soutenu par au moins 20
     points. Plus un candidat « sans lobe ».
  5. **Coûts** : 0,5 n log(C / C_min) par point et par candidat, comme E016, chaque candidat étant une famille
     (largeur et amplitude à un facteur √6 près : pixels, normales, rugosité variable).
  6. **Nombre de matériaux** : on retire un à un le candidat qui a le moins d'**ancres**, tant qu'il en a moins de
     15. Une ancre est un point qui préfère un candidat d'au moins 0,1 en log du rapport des coûts. La règle d'E016
     moyennait le coût d'un retrait sur tous les points, ce qui rejette toute matière de quelques pour cent (S19).
  7. **Étiquettes** : coupe de graphe d'E016 (10 voisins, `lam` de 3), puis chaque point qui n'est pas une ancre
     prend le matériau de l'ancre la plus proche le long de la surface (Dijkstra, comme E023).
- Étapes de construction, chacune motivée par une scène, dans l'ordre :

  | Étape | Motivée par | Effet mesuré |
  |---|---|---|
  | Coûts d'E024 à amplitude libre, élagage d'E016 | `s01` | 4 matériaux, ARI 0,12. Les deux vrais lobes sont retrouvés (α de 0,478 et 0,023 pour 0,49 et 0,0225) |
  | Famille à un facteur 3 près | `s01` | 2 matériaux, ARI 0,54. Les 801 erreurs sont des points brillants jamais vus près du reflet |
  | Forme rasante retirée, ancres et propagation, famille à un facteur 6 | `s01` | ARI 0,78. 3 ancres fausses sur 2 863. Les erreurs restantes sont dans la zone jamais vue près du reflet |
  | Nombre de matériaux par les ancres | `s02c` | bande trouvée, mais des doubles du reflet net sur `s01` et `s02b` |
  | Lobes étroits réunis à A α² égal | `s01`, `s02b` | doubles retirés |
  | Regroupement plus fin (3) que la famille (6) | `s03` | `s03` de 0,40 à 0,88 |
  | Soutien compté sur toute la famille | `s02c` | bande retrouvée |
  | Centre des pics gardé | `s07`, `s06a` | bol trouvé (0,82), 5 matériaux sur `s06a`. Recul sur les deux sphères |
  | Essai rejeté : lobes étroits non réunis | `s00_ensemble` | sphères séparées (0,87), mais trop de matériaux sur 5 autres scènes |

  Arrêt à la dernière ligne : chaque correction ciblée en défaisait une autre, signe de réglage sur le banc.
- Scènes regardées en détail pour régler : `s01`, `s02b`, `s02c`, `s03`, `s06a`, `s07`, `s00_sphere_brillante`,
  `s00_ensemble`. Les autres n'ont servi qu'au score de chaque passe.
- Résultats sur le banc, développement : voir le tableau d'E026, colonne `e027_lobes_6000`. 0,849 de mIoU moyenne,
  12 nombres justes sur 13. Les 6 contrôles à une seule matière restent en 1, sauf la sphère brillante (2, avec
  97 % des points dans le grand groupe). Échec sur `s00_ensemble` : la sphère mate et l'aile très étroite du vernis
  ne se départagent pas, le candidat « sans lobe » perd ses ancres.
- Temps : 20 s par scène à 6 000 points sur processeur, dont 15 pour les sommes par point.
- Limites connues :
  - le diffus est retiré vue par vue : un matériau qui ne se distingue que par son diffus (relief fin, S14,
    rétrodiffusion) est invisible
  - la zone jamais vue près du reflet est étiquetée par proximité, pas par la mesure. C'est la cause des erreurs
    restantes sur `s01`
  - un reflet plus étroit que le pixel donne une amplitude qui dépend des pixels touchés : regroupement fragile
  - constantes choisies à la main (0,5, 2, 20, 3, 6, 0,03, 0,1, 15). Aucune n'est issue d'une optimisation, mais
    toutes ont été vues sur le banc

### E028. E027 figée, jugée sur des données qu'elle n'a pas vues

- Question : E027, figée au commit `ef8fea4` après son réglage sur le banc du cluster, tient-elle sur des données
  qui n'ont servi à aucun réglage ? Comparée à E016, E023 et E024 dans les mêmes conditions.
- Auteur et branche : xelema avec un agent, `exp/E026-comparaison-banc`, le 2026-12-13. Aucune constante changée
  après le commit `ef8fea4`.
- Deux jeux :
  - **géométrie dégradée** (`MATERIALS_SEG_DATA/synthetic/`, le banc rendu en local, version `e5903e0` du code du
    banc, avant l'abaissement du plateau). `s01` et `s03` avec le maillage exact, puis les variantes `s08` : maillage
    bruité (5° d'erreur de normale en médiane) ou décimé à 3 % puis lissé. Les images sont celles de la source. La
    vérité de `s08` passe par le nuage de points (`materiau_pcd.npy`), les faces du maillage donné n'étant pas
    celles de la vérité. Ce rendu n'a servi à aucun réglage d'E027. Les scènes `s01` et `s03` ont été vues sous
    un autre rendu
  - **réel** : les deux sphères de calibration (d4, 20 000 points tirés comme en E018), `rock_d8`, `moka_pot_d8` et
    `lego_d8`, 6 000 points. Vérité : l'objet d'origine pour la paire de sphères, l'annotation approximative de
    `moka_pot` (`etape_c.annoter_moka`). `lego` et chaque sphère seule doivent donner 1 matériau, à part les
    briques transparentes de `lego` (P5)
- Commandes, au commit `ef8fea4`, qui contient aussi les deux lanceurs :

  ```
  uv run python -m matseg.banc_cluster --jeu synthetic s01_sphere_coupee s08_s01_bruite s08_s01_lisse s03_croisement s08_s03_bruite s08_s03_lisse --methodes e016_6000 e024_pics_verifies_6000 e023_pics_locaux_6000 e027_lobes_6000 couleur_20000 --bilan
  uv run python -m matseg.lobes sphere_lambertian sphere_specular --methode e027    # de même : chaque sphère, rock_d8, moka_pot_d8, lego_d8, et --methode e024
  ```

- Sorties : `runs/E028_synthetic/` (`comparaison.md`, `.csv`, `.png`), `runs/E028_reel/` (un JSON, les étiquettes et
  une planche par lancement), journal brut dans `runs/E026/journal_reel.txt`.
- Résultats, géométrie dégradée, mIoU et nombre trouvé sur nombre vrai :

  | Scène | couleur* | E016 | E023 | E024 | E027 |
  |---|---|---|---|---|---|
  | `s01`, maillage exact | 0,39 (2/2) | 0,43 (2/2) | 0,73 (4/2) | 0,38 (2/2) | 0,75 (2/2) |
  | `s08_s01_bruite` | 0,40 (2/2) | 0,44 (2/2) | 0,25 (1/2) | 0,25 (1/2) | 0,66 (3/2) |
  | `s08_s01_lisse` | 0,38 (2/2) | 0,43 (2/2) | 0,73 (2/2) | 0,52 (2/2) | 0,62 (3/2) |
  | `s03`, maillage exact | 0,36 (3/3) | 0,63 (3/3) | 0,43 (3/3) | 0,57 (3/3) | 0,83 (3/3) |
  | `s08_s03_bruite` | 0,35 (3/3) | 0,60 (3/3) | 0,32 (2/3) | 0,34 (2/3) | 0,53 (3/3) |
  | `s08_s03_lisse` | 0,35 (3/3) | 0,59 (3/3) | 0,48 (4/3) | 0,32 (3/3) | 0,60 (3/3) |
  | moyenne | 0,373 | 0,520 | 0,490 | 0,397 | **0,668** |

  - E024 tombe de 0,94 (rendu du cluster) à 0,38 sur `s01` exact de ce rendu : les pics vérifiés dépendent du
    rendu, avant même de dégrader la géométrie. Cause non cherchée.
  - E027 garde la meilleure moyenne et le bon nombre de matériaux sur `s03` sous les trois géométries. Elle ajoute un
    matériau sur les deux variantes de `s01`. 5° d'erreur de normale coûtent 0,09 à 0,30 de mIoU.
  - E016 est la plus stable d'une géométrie à l'autre (0,43 à 0,63), mais elle part de bas sur `s01`.
- Résultats, réel :

  | Objet | Attendu | E027 | E024 |
  |---|---|---|---|
  | Sphère mate seule | 1 | 1 | 1 |
  | Sphère brillante seule | 1 | **3** (2 487, 704, 2 809 points) | 1 |
  | Les deux sphères | 2, une par sphère | 3. Sphère mate entière dans un groupe, brillante répartie sur trois. ARI 0,54 | 2. Sphère mate entière, brillante coupée en deux moitiés. ARI 0,25 |
  | `rock` | 1 | 1 | 1 |
  | `moka_pot` | 2 ou 3 (métal, plastique, soupape) | **5**, ARI −0,04 contre l'annotation | 2, ARI 0,33 |
  | `lego` | 1, ou 2 avec le transparent | **3** | 1 |

  Pour mémoire, sur les mêmes objets réels : E016 donne 1 matériau sur la paire de sphères et un ARI de 0,08 sur
  `moka_pot`. E018 donne 2 matériaux justes sur la paire et un ARI de 0,64 sur `moka_pot` (avec la réserve de la
  relecture sur son annotation).
- Lecture :
  - **E027 ne se transpose pas au réel.** Elle sur-segmente toute surface brillante réelle : la sphère brillante,
    le métal de `moka_pot`, le plastique de `lego`. Les candidats en trop ont des largeurs proches (α de 0,03 à 0,07
    sur la sphère brillante) mais des amplitudes différentes, et chacun garde des centaines d'ancres. Le seuil de 15
    ancres et la tolérance d'un facteur 6 sont tenus sur le banc, pas sur le réel.
  - Cause probable, non vérifiée : sur MARTINE, un reflet saturé en pleine résolution puis moyenné en d8 est
    écrêté sans être marqué. Son amplitude apparente dépend alors de la part saturée du pixel. Le banc rend
    directement en d8 et ne simule pas cet écrêtage (`docs/banc-synthese.md` sur la branche
    `feat/banc-synthese`, « Ce qui sépare le banc de MARTINE »). S'y ajoutent les écarts de calibration des LED
    (8 à 16 % sur les LED basses) et les normales du maillage scanné.
  - E024 est prudente sur le réel (jamais trop de matériaux) mais ne sépare pas les deux sphères proprement.
  - Ce qui transfère d'E027 : les mesures, pas la décision. Les lobes trouvés sont physiquement plausibles (la
    sphère mate est entière d'un côté, `rock` reste d'une pièce), et la robustesse à la géométrie dégradée est la
    meilleure mesurée. Ce qui ne transfère pas : la règle qui décide du nombre de matériaux.
    Corrigé par E029 : sous géométrie dégradée, E027 a la meilleure mIoU mais la plus grande perte face au
    maillage exact (0,19). E016, E018 et E020 ne perdent presque rien.
- Conclusion :
  - aucune méthode de la branche n'est validée. E027 n'entre pas dans la chaîne par défaut
  - E027 est la meilleure sur le banc et sur la géométrie dégradée, mais le banc est trop propre pour régler la
    décision du nombre de matériaux. Le régler davantage sur le banc serait du sur-apprentissage
  - avant tout nouveau réglage : ajouter au banc l'écrêtage en pleine résolution et les erreurs de calibration des
    LED, puis vérifier que le banc reproduit la sur-segmentation de la sphère brillante réelle

### E029. Toutes les méthodes sur le réel avec un seul lanceur, et tableau de bord par capacité

- Question : sur les objets réels de MARTINE, avec le lanceur et la notation du banc (E026), quelle méthode sépare
  le mieux sans inventer de matériau ? Et comment résumer les trois jeux (banc, géométrie dégradée, réel) sans qu'une
  méthode qui ne sépare rien paraisse bonne ?
- Auteur et branche : xelema avec un agent, `exp/E026-comparaison-banc`, le 2026-12-13. Demande de xelema : des
  métriques précises pour comprendre quelle méthode marche, et une documentation qu'un autre agent pourra utiliser
  pour chercher des pistes.
- Données : la paire de sphères de calibration (d4), chaque sphère seule, `rock_d8`, `moka_pot_d8`, `lego_d8`. Tables
  existantes sous `derived/mesures/` (11 Go). Vérité : l'objet d'origine pour la paire, l'annotation approximative de
  `moka_pot` (notée sur les points qui ont un avis), un seul matériau pour les autres (les briques transparentes de
  `lego` ne sont pas annotées).
- Méthodes et densités : celles du banc. E016, E023, E024 et E027 à 6 000 points par objet, E018 et E020 à 20 000.
  Pas de référence par la couleur (elle demande le vrai nombre).
- Calcul sur processeur, environ 20 min. Pas sur Modal : envoyer les 11 Go de tables prendrait plus longtemps que le
  calcul.
- Commandes, au commit de cette fiche :

  ```
  uv run python -m matseg.reel                  # les 6 cas, toutes les méthodes, runs/E029_reel/
  uv run python -m matseg.tableau_de_bord        # tableau-de-bord.md et tableau-de-bord.json
  ```

  Pendant le calcul, `verite_6000.npz` de chaque cas a été écrit à part (même tirage), le lanceur l'écrit depuis.
- Notes du tableau de bord (définitions dans `catalogue-des-methodes.md`) : sobriété, séparation normalisée par
  « tout en un groupe », nombre juste, trop, trop peu, suivi de la matière plutôt que de la couleur, perte en
  géométrie dégradée, temps. Plus un score de lecture rapide, moyenne de la séparation, de la sobriété et du nombre
  juste.
- Résultats sur le réel, mIoU et nombre trouvé sur nombre vrai :

  | Cas | Tout en un groupe | E016 | E018 | E020 F | E020 P | E023 | E024 | E027 |
  |---|---|---|---|---|---|---|---|---|
  | Deux sphères | 0,25 | 0,25 (1/2) | 1,00 (2/2) | 1,00 (2/2) | 0,99 (2/2) | 0,65 (2/2) | 0,58 (2/2) | 0,74 (3/2) |
  | `moka_pot` | 0,44 | 0,50 (2/2) | 0,74 (2/2) | 0,78 (2/2) | 0,78 (2/2) | 0,42 (3/2) | 0,59 (2/2) | 0,25 (5/2) |
  | Sphère mate | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
  | Sphère brillante | 1 | 1 | 1 | 2 groupes, 1,00 | 1 | 1 | 1 | 3 groupes, 0,47 |
  | `rock` | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
  | `lego` | 1 | 1 | 2 groupes, 0,91 | 1 | 2 groupes, 0,59 | 1 | 1 | 3 groupes, 0,42 |

- Score de lecture rapide par jeu, voir le tableau de bord. Réel : E020 F 0,80, E018 0,79, E020 P 0,79, E024 0,78,
  E023 0,70, E016 0,63, E027 0,33, « tout en un groupe » 0,56.
- Lecture :
  - **Sur le réel, E020 F est la meilleure** : seule à tenir la paire de sphères, `moka_pot` (0,78, meilleur
    résultat de la branche) et `lego` à la fois. E018 coupe `lego`, E020 P aussi.
  - E024 est la plus sobre (nombre juste partout), mais sépare peu.
  - E016 met les deux sphères dans un seul matériau, comme en E016.
  - E027 est la dernière sur le réel (voir E028).
  - Correction d'E028 : E027 a la meilleure mIoU sous géométrie dégradée, mais c'est elle qui perd le plus face au
    maillage exact (0,19). E016, E018 et E020 ne perdent presque rien. « La plus robuste » était faux.
  - Les mêmes classements diffèrent d'un jeu à l'autre : E027 en tête sur le banc, E020 F en tête sur le réel. Le
    banc récompense ce qu'il contient (frontières fines, métaux, bol), le réel récompense la prudence.
- Limites : le réel n'a que deux cas à plusieurs matières, dont deux objets séparés. Un seul tirage de points.
  L'annotation de `moka_pot` est approximative. Les densités diffèrent d'une méthode à l'autre (leur densité
  d'origine).
- Suite : voir les pistes du [catalogue](catalogue-des-methodes.md). La première est de combiner la décision des
  taux de pics (E020) et les descripteurs de lobe (E027).

### E030. E027, nombre de matériaux décidé contre des frontières placebo de l'objet

- Question : si la décision du nombre de matériaux se calibre sur l'objet lui-même, et non sur le banc, E027 cesse-t-elle
  de couper les surfaces brillantes réelles, sans perdre ce qu'elle trouve sur le banc ?
- Auteur et branche : un agent, à la demande de xelema, `exp/E030-decision-placebo`, partie de
  `methode/ajustement-physique` (`2d1299a`). Fondement et état de l'art : `piste-decision-auto-calibree.md`.
- Fiche écrite avant tout calcul de la variante. Seul calcul fait avant : E027 inchangée relancée sur `s01` dans la VM
  du PC, pour vérifier l'environnement (mIoU de 0,89, 2/2, identique à E026).
- Variante (`matseg/placebo.py`) : mesures, candidats, ancres, coupe et propagation d'E027 sans changement. Puis
  fusion :
  1. poses coupées en paires et impaires, sommes d'E027 sur chaque moitié
  2. gain d'une séparation : gain relatif de deux lobes contre un, ajustés sur une moitié, jugés sur l'autre, moyenné
     sur les deux sens
  3. deux matériaux voisins : bandes de 3 espacements de points de part et d'autre de la frontière. Placebos :
     frontières parallèles à 1, 2 et 3 largeurs de bande à l'intérieur de chaque matériau
  4. deux matériaux sans frontière commune : zones entières. Placebos : 10 coupes par un plan aléatoire de chacune
  5. séparation gardée si son gain dépasse 2 fois le plus fort placebo. Sinon la paire la moins séparée est fusionnée
     (le candidat qui a le moins de points est retiré), l'étiquetage d'E027 est refait, et on recommence
- Ce qui n'est pas fait, et pourquoi : le plancher de largeur par point (section 4.1 de la note) n'est pas introduit,
  la constante de 0,03 d'E027 tombant déjà dans la plage calculée pour le réel (0,020 à 0,036). La censure de
  l'amplitude (section 4.2) n'est pas introduite : elle demande une borne sur la perte due à l'écrêtage, donc une
  constante de plus, et les placebos absorbent en principe l'écrêtage, qui varie avec la géométrie.
- Constantes figées avant calcul : rapport 2, bandes de 3 espacements, décalages 1, 2 et 3, 10 plans, 20 points par
  côté, graine 0. Aucune n'est réglée ensuite. Si un critère échoue, on le rapporte, on ne retouche rien.
- Critères figés :
  - réel (E029) : `rock`, chaque sphère seule et `lego` en 1 matériau. Les deux sphères ensemble en 2, ARI d'au moins
    0,9. `moka_pot` en 2 ou 3, mIoU d'au moins 0,59 (E024)
  - banc du cluster (E026) : mIoU moyenne d'au moins 0,80 (E027 : 0,849) et nombre juste sur au moins 11 scènes sur 13
  - géométrie dégradée (E028) : mIoU moyenne d'au moins 0,60 (E027 : 0,668)
- Prévisions écrites avant calcul : la sphère brillante revient à 1. `lego` revient à 1 ou 2. Sur le banc, risque de
  fusion de la bande `s02c` (2,4 % de l'aire, bandes étroites) et de deux métaux de `s06a`. Les deux sphères
  ensemble restent à 3 si E027 y voit 3 candidats dont deux sur la boule : on attend 2.
- Commandes (VM Linux du PC, Python 3.13, sans PyTorch, tables copiées sur le disque local de la VM) :

  ```
  uv run python -m matseg.banc_cluster <13 scènes> --methodes e030_placebo_6000 --bilan
  uv run python -m matseg.banc_cluster --jeu synthetic <6 scènes> --methodes e030_placebo_6000 --bilan
  uv run python -m matseg.reel --methodes e030_placebo_6000
  uv run python -m matseg.tableau_de_bord
  ```

- Résultats, au commit `1cc289a` (code) :

  | Jeu | E027 | E030 | Critère |
  |---|---|---|---|
  | Réel : sphère mate, `rock` | 1, 1 | 1, 1 | tenu |
  | Réel : sphère brillante seule | 3 | **1** | tenu |
  | Réel : `lego` | 3 | **1** | tenu |
  | Réel : deux sphères ensemble | 3 (ARI 0,54) | **1** (ARI 0) | non tenu |
  | Réel : `moka_pot` | 5, mIoU 0,25 | 2, mIoU 0,39 | non tenu (0,59 visé) |
  | Banc du cluster, mIoU moyenne et nombre juste | 0,849, 12/13 | 0,792, 10/13 | non tenu (0,80 et 11/13) |
  | Géométrie dégradée, mIoU moyenne | 0,668 | 0,505 | non tenu (0,60) |

  - Sur le banc, E030 ne change que deux scènes : `s06a` passe de 5 à 3 matériaux, `s07` (le bol) de 2 à 1. Sur la
    géométrie dégradée, `s03` bruité et lissé tombent à 1 matériau.
  - Les fusions de chaque cas sont dans `scores.json`, clé `info.fusions` (`runs/E026`, `runs/E028_synthetic`,
    `runs/E029_reel`). Sur les deux sphères, le groupe d'E027 qui contient toute la sphère mate contient aussi
    1 251 points de la boule. La frontière testée est donc sur la boule. Son gain est négatif, la fusion se fait, et
    la sphère mate et la boule finissent dans le même matériau. Sur `moka_pot`, le candidat du métal net (α de
    0,031, amplitude de 0,9) est retiré parce qu'il a le moins de points.
- Diagnostic (avec la vérité, pour comprendre seulement, `diag.py` hors dépôt) : la statistique, appliquée à la
  vraie partition, sépare bien. Deux sphères : gain de 1,15 contre 0,04 au plus pour 20 coupes placebo. `moka_pot`
  (métal contre plastique annotés) : 0,061 contre 0,015. **La statistique marche, la recherche échoue** : fusionner
  les groupes d'E027, qui chevauchent déjà les matières, ne peut pas retrouver une séparation qu'E027 a mal placée.
- Conclusion : E030 corrige la sur-segmentation des surfaces brillantes d'une seule matière (sphère brillante,
  `lego`), mais perd des séparations vraies. Critères non tenus. E030 n'entre pas dans la chaîne. Suite : E031.

### E031. Fusion de petites régions par la statistique placebo d'E030

- Question : la statistique d'E030 (gain sur poses réservées contre coupes placebo de l'objet), appliquée à une
  fusion de régions partie de petites régions découpées par la position seule, décide-t-elle le nombre de matériaux
  mieux qu'E027 et qu'E030, sur les trois jeux ?
- Auteur et branche : un agent, à la demande de xelema, `exp/E030-decision-placebo`. Code : `placebo.segmenter_regions`.
- **Réserve à lire avant les chiffres** : le choix d'une fusion de régions vient du diagnostic d'E030, qui a regardé
  le réel (les deux sphères et `moka_pot`). Le réel n'est donc plus tout à fait un jeu de test pour E031. Le principe
  était écrit avant E030 dans `piste-decision-auto-calibree.md` (sections 3.2 et 6, fusion de régions de Nock et
  Nielsen 2004), mais son application ici suit un échec vu sur le réel.
- Principe :
  1. régions : k-moyennes sur la position seule, environ 60 points par région (100 régions à 6 000 points), sans
     lire les mesures
  2. sommes d'E027 sur les poses paires et impaires, réunies par région
  3. fusion des régions voisines, la paire la plus semblable d'abord. Une fusion est refusée si le gain de la
     séparation dépasse 2 fois le plus fort de 10 placebos (coupes par un plan aléatoire) de chacun des deux groupes.
     Les placebos d'un groupe sont recalculés quand il grandit
  4. puis même test sur toutes les paires restantes, voisines ou non
  5. un lobe partagé par groupe (ajusté sur toutes les poses), puis coupe de graphe et propagation d'E027
- Constantes figées avant calcul : celles d'E030 (rapport 2, 10 plans, 20 points par côté, graine 0), plus 60 points
  par région. Aucune réglée ensuite.
- Critères figés : ceux d'E030.
- Prévisions écrites avant calcul : les deux sphères ensemble en 2. `moka_pot` en 2 ou 3, mieux qu'E030. Sur le
  banc, la bande `s02c` (3 mm, plus étroite qu'une région de 60 points) risque d'être perdue, et la tache de 3 %
  aussi (environ 180 points, trois régions).
- Commandes : celles d'E030 avec `--methodes e031_regions_6000`.
- Résultats, au commit `82fc912` (code) :

  | Jeu | E027 | E030 | E031 | Critère |
  |---|---|---|---|---|
  | Réel : sphère mate, sphère brillante, `rock` | 1, 3, 1 | 1, 1, 1 | **1, 1, 1** | tenu |
  | Réel : `lego` | 3 | 1 | **3** | non tenu |
  | Réel : deux sphères ensemble | 3, mIoU 0,74 | 1, mIoU 0,25 | **3, mIoU 0,98, ARI 0,96** | non tenu (3 groupes, ARI de 0,96 au-dessus de 0,9) |
  | Réel : `moka_pot` | 5, mIoU 0,25 | 2, mIoU 0,39 | **2, mIoU 0,64** | tenu (0,59 visé) |
  | Banc du cluster, mIoU moyenne et nombre juste | 0,849, 12/13 | 0,792, 10/13 | 0,764, 9/13 | non tenu |
  | Géométrie dégradée, mIoU moyenne | 0,668 | 0,505 | 0,494 | non tenu |

  - Score de lecture rapide du tableau de bord (réel) : E031 0,69, E030 0,60, E027 0,33, E020 F 0,80.
  - Sur les deux sphères, la sphère mate est coupée en deux groupes, sans aucun point de la boule (IoU de 1,0 et
    0,96 après appariement). La séparation entre les deux objets est donc juste. Le groupe en trop est sur la mate.
  - **Défaut nouveau, contraire à P1 : `lego` est coupé par la couleur.** Les trois groupes ont des lobes très larges
    (α de 0,95) aux amplitudes colorées et différentes ([0,51 ; 0,34 ; 0,46] contre [2,15 ; 0,89 ; 1,39]). La sphère
    mate a aussi des lobes larges colorés, sans bleu (α de 0,63 et 0,72). Un lobe aussi large ressemble à un diffus.
    Avec une amplitude libre par canal, il absorbe l'écart du vrai diffus à la forme retirée, et cet écart est
    proportionnel à l'albédo. E027 avait le même défaut en germe, masqué par ses ancres.
  - Banc : la bande `s02c` est perdue (prévue), la tache de 3 % est gardée, `s06a` passe à 2 matériaux, le bol à 1,
    `s03` recule de 0,94 à 0,61. La sphère brillante seule redevient d'une pièce (E027 et E030 : 2).
  - Temps : 5 à 25 s par cas à 6 000 points dans la VM du PC.
- Conclusion :
  - le test placebo règle la sur-segmentation des surfaces brillantes d'une seule matière (sphère brillante réelle et
    du banc). Il sépare les deux sphères réelles et `moka_pot` mieux qu'E027 et E030. Aucune méthode de la branche
    n'avait séparé `moka_pot` à ce niveau avec un lobe (E020 F, par les pics, reste devant à 0,78)
  - il perd des séparations fines du banc (bande, bol, métaux de `s06a`) et résiste mal à la géométrie dégradée
  - il révèle une fuite d'albédo par les lobes larges à amplitude colorée, à corriger avant toute autre chose
  - E031 n'est pas validée et n'entre pas dans la chaîne. Le réel ayant servi au diagnostic d'E030, ses chiffres réels
    sont à confirmer sur un objet non vu (`sneakers`, `plate`) une fois annotés
- Suite proposée, non lancée :
  1. **fuite d'albédo** : imposer une amplitude grise aux lobes larges (au-dessus d'une largeur à fixer par la
     physique, par exemple là où le lobe GGX ne se distingue plus d'un diffus sous le dôme), et garder la couleur
     par canal seulement pour les lobes étroits, ceux des métaux (Q14). Contrôle : `lego` et la recoloration de `s03`
  2. **régions** plus petites près des frontières (bande, bol) : redécouper une région dont les deux moitiés
     donnent un gain au-dessus des placebos
  3. combiner la statistique placebo et les taux de pics (piste 1 du catalogue) sur la même fusion de régions

### E032. Contrôle par changement de couleur : la couleur ne doit jamais changer la segmentation

- Question : à géométrie, poses, LED, matières et bruit identiques, les étiquettes d'une méthode changent-elles quand
  seule la couleur diffuse change ? Exigence rappelée par xelema le 2026-12-13 : la couleur ne doit jamais influer
  (P1). Contrôle proposé dans la revue du banc, jamais fait jusqu'ici.
- Auteur et branche : un agent, à la demande de xelema, `exp/E030-decision-placebo`. Code : `matseg/controle_couleur.py`.
- Principe : géométrie, poses, LED, ombres et drapeaux d'un objet réel (`lego_d8`, aux faces planes, et `rock_d8`,
  courbe), 6 000 points. Mesures remplacées par la simulation hors famille d'E015 (`hors_famille.simuler` : lobe de
  Beckmann, Fresnel, diffus qui baisse aux angles rasants, normales fausses de 5°, bruit, ombres manquées). Trois
  colorations avec le même tirage de bruit : `A` et `B`, deux cartes de 12 cellules de Voronoï indépendantes des
  matières, palette de 8 couleurs du noir (0,04) au blanc (0,85) en passant par des couleurs saturées, et `gris`
  (0,4 partout). Deux scènes : `une_matiere` (un plastique, rugosité de Beckmann 0,15, F0 de 4 %) et
  `deux_matieres` (rugosités 0,04 et 0,3, même F0, de part et d'autre d'un plan). Aucun rendu Blender.
- Critères figés, pour chaque méthode et chaque géométrie : `une_matiere` en 1 matériau sous les trois colorations.
  `deux_matieres` : même nombre de matériaux sous les trois, ARI entre `A` et `B` d'au moins 0,9, et entre `A` et
  `gris` d'au moins 0,9. Une méthode qui ne tient pas ce contrôle n'est pas robuste à la
  couleur, quels que soient ses autres chiffres. Depuis le 2026-12-15, P1 laisse l'albédo libre à toutes les
  étapes, et ce contrôle mesure la robustesse de la segmentation (`PROJET.md`).
- Témoin positif : la référence par la couleur (`couleur`, qui reçoit le vrai nombre) doit échouer sur
  `deux_matieres`. Si elle passait, le contrôle ne verrait pas la couleur.
- Méthodes : E027, E031, et les variantes d'E033. Prévision : E027 et E031 échouent sur `lego_d8`, au moins sur
  `une_matiere`.
- Commande : `uv run python -m matseg.controle_couleur lego_d8 rock_d8 --methodes couleur e027_lobes e031_regions e033_lobes e033_regions`
- Résultats, au commit du code de `controle_couleur.py` (cache des étiquettes dans `runs/E032/<objet>/<scène>/`,
  bilan dans `runs/E032/<objet>.json`). Nombre de matériaux sous `A`, `B` et `gris`, puis ARI entre `A` et `B` :

  | Méthode | `lego`, une matière | `lego`, deux matières | `rock`, une matière |
  |---|---|---|---|
  | couleur* (témoin, reçoit le vrai nombre) | 1, 1, 1 | 2, 2, 2. ARI A-B 0,04, contre la couleur 0,2 à 0,3 | non lancé |
  | E027 | 2, 2, 1. ARI A-B 0,04 | 4, 5, 5. ARI A-B 0,60 | 2, 1, 1 |
  | E031 | 3, 3, 2 | 3, 1, 2 | 2, 1, 1 |
  | E035, sur E027 | 2, 3, 2 | 5, 4, 5. ARI A-B 0,55 | 2, 2, 2 |
  | E035, sur E031 | 2, 2, 3. ARI A-B 0,73 | 2, 3, 3 | non lancé (temps) |
  | E018 (6 000 points) | **1, 1, 1** | **2, 2, 2. ARI A-B 1,0, contre la matière 0,98** | **1, 1, 1** (deux matières : 2, 2, 2, ARI 0,93) |
  | E020 F (6 000 points) | 2, 1, 1 | 2, 2, 2. ARI A-B 0,85 | 2, 2, 1 |
  | E020 P (6 000 points) | 3, 3, 1. ARI contre la couleur 0,28 | 2, 2, 2. ARI A-B 0,93 | 3, 3, 2 |
  | E023 | 1, 1, 1 | 1, 1, 1 (ne sépare pas) | 1, 1, 1 (deux matières : 2, 2, 2, ARI 0,43) |
  | E024 | 1, 1, 1 | 1, 1, 1 (ne sépare pas) | 1, 1, 1 (deux matières : 1, 2, 1) |

  - Ajout du soir : les méthodes à pics ont été passées au contrôle, à 6 000 points (E018 et E020 sont faites pour
    20 000). **E018 est la seule méthode de la branche qui tient tout le contrôle.** E020 coupe un plastique dès
    qu'il est coloré, et E020 P suit la couleur, comme le prévoyait le défaut D2 de la relecture (seuil d'un pic
    relatif au diffus). E023 et E024 sont stables mais trop prudentes.

  - **Aucune méthode à lobe ne tient le contrôle.** Le témoin par la couleur l'échoue bien, comme prévu : le
    contrôle voit la couleur.
  - **Pour les méthodes à lobe de ce premier essai** (périmètre précisé le 2026-12-14, avant l'ajout des
    méthodes à pics), ARI contre la carte de couleur de −0,01 à 0,09, contre 0,2 à 0,3 pour le témoin.
    Une hypothèse est l'effet du bruit, dont une composante est proportionnelle au signal dans la simulation
    (2 %). Ce contrôle seul ne démontre pas la cause et ne simule pas un comptage de photons. Un point blanc cache un
    reflet faible que le même point noir montre. Les méthodes, qui coupent déjà le plastique par la géométrie (lobe
    de Beckmann et Fresnel hors modèle, normales fausses corrélées, faces planes), basculent alors d'une partition
    à l'autre.
  - Plusieurs « matériaux » n'ont que 1 à 7 points, des restes de la propagation (par exemple `gris` d'E035 sur
    `lego` : 1 et 5 999 points). Une règle de taille minimale les retirerait, sans régler les coupes géométriques,
    qui font des centaines à des milliers de points.
  - Deux matières (rugosités 0,04 et 0,3). Pour ces mêmes méthodes à lobe sur `lego`, ARI contre la matière
    de 0,48 au mieux. Le chiffre de 0,98 d'E018 ajouté ensuite est à lire avec la réserve d'E036.
- Conclusion : la couleur entre dans E027 et E031 par deux chemins. Le premier, le diffus hors Lambert sous une
  normale fausse, est fermé par construction (E034, testé). Le second ne se ferme pas par construction : la couleur
  change le rapport signal sur bruit, donc ce qui est observable. Il faut une décision qui reste stable quand la
  preuve est faible, c'est-à-dire qui ne coupe pas une matière par la géométrie. Ce défaut est antérieur à la
  couleur : il est déjà vu sur le réel (sur-segmentation d'E027, E028).
- Suite : le contrôle devient obligatoire pour toute méthode, à côté du tableau de bord. Ajouter un tirage de bruit
  différent sans changer la couleur, pour séparer l'effet du bruit de celui de la couleur.


### E033. Diffus retiré sans couleur par construction, lobe gris

- Question : en retirant plus de formes de diffus, chacune avec un coefficient libre par canal, et en imposant un
  lobe gris, E027 et E031 passent-elles le contrôle d'E032 sans perdre ce qu'elles savent faire ?
- Code : `matseg/invariant.py`, réglages `lobes.FORMES_DIFFUS` et `lobes.GRIS` (par défaut, E027 est inchangée).
  Méthodes `e033_lobes` (E027 ainsi modifiée) et `e033_regions` (E031 ainsi modifiée).
- Changements, rien d'autre :
  1. formes retirées par vue, coefficient libre par point, par vue et par canal : (1 − n·l)⁵ (déjà dans E027),
     l·v (rétrodiffusion d'un diffus rugueux) et n·l (écart à Lambert). Une forme qui ne dépend que de n·v est
     constante dans une vue, donc déjà retirée par le centrage
  2. amplitude du lobe commune aux trois canaux. Le reflet d'un diélectrique est gris
- Garantie par construction, testée (`tests/test_invariant.py`) : un diffus coloré qui s'écarte de Lambert selon ces
  formes ne laisse aucune trace dans les sommes par point, quelle que soit sa couleur. Un écart d'une autre forme
  peut encore passer, d'où le contrôle d'E032.
- Coût connu, accepté avant calcul : la couleur du reflet d'un métal n'est plus vue. Or contre acier (Q14, `s06a`)
  sera perdu. Elle devra revenir par une hypothèse « métal » séparée.
- Critères figés : passer E032 sur les deux géométries (prioritaire). Puis ceux d'E030 sur les trois jeux, rapportés
  même s'ils échouent.
- Commandes : celles d'E030 avec `--methodes e033_lobes_6000 e033_regions_6000`, et celle d'E032.
- Résultats (E032, géométrie `lego_d8`, scène `une_matiere`, au commit `a788d16`) : E033 échoue au contrôle.

  | Méthode | `A` | `B` | `gris` |
  |---|---|---|---|
  | E027 | 2 | 2 | 1 |
  | E031 | 3 | 3 | non lancé (temps) |
  | E033, sur E027 | 2 | 2 | non lancé |
  | E033, sur E031 | 3 | 3 | non lancé |

  - Le contrôle voit la fuite : E027 donne 1 matériau en gris et 2 dès qu'on colore le même plastique.
  - Cause probable, par le calcul : la simulation a des normales fausses de 5°, comme le réel. Le diffus apparent
    vaut alors albédo × (n_vraie·l) / (n·l), une forme que les trois formes retirées ne contiennent pas. Elle porte
    la couleur. Le lobe gris ne suffit pas.
- Conclusion : E033 ne tient pas son premier critère. Elle n'est pas lancée sur les trois jeux. Suite : E034.

### E034. Diffus de Lambert à normale libre par vue

- Question : retirer par vue un diffus de Lambert dont la normale et l'albédo sont libres (trois coefficients libres
  par canal, en l_x / n·l, l_y / n·l, l_z / n·l), avec la forme rasante, la rétrodiffusion et le lobe gris, fait-il
  passer le contrôle d'E032 ?
- Réserve : E034 est conçue après avoir vu E033 échouer sur le contrôle. Le contrôle sert ici de test de propriété,
  pas de jeu de réglage : aucune constante n'est ajustée, la forme ajoutée découle du calcul d'E033.
- Garantie par construction, testée (`tests/test_invariant.py`) : un diffus coloré sous une normale fausse de 5° ne
  laisse aucune trace dans les sommes par point.
- Coût attendu : trois degrés de liberté de plus par vue. Un lobe large, qui varie lentement avec l, sera en partie
  absorbé comme un diffus. Le reflet net reste visible.
- Critères figés : ceux d'E033 (passer E032 sur les deux géométries, puis ceux d'E030 sur les trois jeux).
- Méthodes : `e034_lobes`, `e034_regions`.
- Résultats (E032, `lego_d8`, `une_matiere`, E027 modifiée) : 1 matériau sous `A` et sous `gris`, 2 sous `B`.
  Critère non tenu. Nuisances encore proportionnelles à l'albédo dans la simulation : l'erreur d'intensité de chaque
  LED (3 %) et les ombres manquées (1 % des mesures, à 20 % de leur valeur). Suite : E035.

### E035. Gains des LED estimés sur l'objet, mesures trop sombres écartées

- Question : E034 plus deux corrections faites par des rapports, donc sans lire la couleur, passe-t-elle E032 ?
  1. gain de chaque LED : médiane, sur les mesures loin du reflet (plus de 20°), du rapport entre la mesure et un
     diffus de Lambert à normale et albédo libres ajusté dans la vue. Deux tours. Le gain médian est ramené à 1
  2. une mesure sous 0,3 fois ce diffus est marquée comme ombre (comme E015 et E016)
- Réserve : conçue après l'échec d'E034 sur le contrôle. Constantes reprises d'E015 et E016 (0,3, 20°), aucune
  ajustée. La correction des gains vaut aussi pour le réel, où les LED basses sont fausses de 8 à 16 % (`rock`).
- Code : `invariant.nettoyer`, méthodes `e035_lobes` et `e035_regions`.
- Critères figés : ceux d'E033.
- Résultats : voir le tableau d'E032. E035 ne tient pas le contrôle. Les gains estimés sur `lego` simulé restent à
  ±5 % (3 % simulés), et 31 000 mesures sur 5,2 millions sont écartées comme trop sombres (1 % d'ombres manquées
  simulées). Sur `rock` en gris, E035 sur E027 coupe 180 à 846 points que E027 laissait d'une pièce : les trois
  degrés de liberté de plus par vue rendent la décision plus fragile.
- Conclusion : la fuite de la couleur par la forme du diffus est fermée (test unitaire). La coupe géométrique d'une
  seule matière, qui rend la sortie sensible au bruit et donc à la couleur, ne l'est pas. E033 à E035 n'entrent pas
  dans la chaîne. Elles ne sont pas lancées sur les trois jeux, leur premier critère n'étant pas tenu.




### E036. Le contrôle de couleur distingue-t-il une bonne frontière d'un découpage géométrique chanceux ?

- Question posée avant calcul. À 6 000 points, E018 donne exactement deux morceaux par position
  (`round(6000 / 2500)`). S'ils sont séparés, leur frontière est fixée avant la première mesure. La vérité
  à deux matières d'E032 coupe selon le premier axe principal du même nuage. Comment change le résultat si
  on tourne ce plan ? Quelle est la stabilité quand seul le bruit de mesure change ?
- Auteur et branche. Un agent à la demande de Mathis, `exp/E036-controle-geometrie-bruit`, depuis `6d2c249`.
- Données prévues. Les tables MARTINE d'E032 sont absentes de ce poste. Prendre les géométries du banc
  `s04_facettes` et `s05_rock` (E023, 6 000 points, ombres du plateau d'E024). Remplacer les intensités par
  la simulation hors famille d'E032. Aucune étiquette Blender ne sert. Garder la possibilité de rejouer sur
  `lego_d8` et `rock_d8` avec leurs tables. Aucune scène ne sert au réglage.
- Protocole figé. Une matière, deux selon le premier axe principal, puis deux selon le deuxième, mêmes
  plastiques qu'E032. Pour chaque scène, A, B, gris à tirage commun (7), puis A avec un second tirage (8)
  du seul bruit multiplicatif et du bruit de noir. Normales, erreurs de gain et ombres manquées restent fixes.
  Comparer E016, E018 et le témoin couleur d'E032. Rapporter aussi l'ARI des deux morceaux bruts d'E018
  contre chaque vérité, sans lire les intensités. Ce témoin impose deux groupes, il ne décide pas du nombre.
- Critères. Garder les critères d'E032, ajouter K identique et ARI ≥ 0,9 entre les deux A. Distinguer la
  stabilité de la réussite sur le fond, qui demande en plus K juste et ARI matière ≥ 0,9 sur les quatre essais
  de chaque coupe. Juger sur tous les points. Une solution constante échoue donc à séparer. L'ARI du témoin
  géométrique doit être identique à celui d'E018 à chaque fois qu'E018 donne deux groupes.
- Protocole `26f2a9c`, code `01e9991`. Python 3.13 de l'environnement de la méthode. Depuis ce dossier,
  `MATERIALS_SEG_DATA` désigne la racine contenant `cluster/banc.tar` et `synthetic/cluster/*.tar`.
  Les deux premières tables ont été produites par `banc_exr.construire` de `26f2a9c`, maintenant accessible
  par la première commande. Les deux premières commandes suffisent. Une partie de `s05` a aussi tourné
  en parallèle, avec la troisième commande. Les prédictions communes ont donné les mêmes ARI publiés.

  ```powershell
  $env:OPENBLAS_NUM_THREADS = '1'
  $env:OMP_NUM_THREADS = '4'
  .venv\Scripts\python.exe -m matseg.banc_exr s04_facettes s05_rock
  .venv\Scripts\python.exe -u -m matseg.controle_couleur s04_facettes s05_rock --etendu --methodes couleur e018 e016
  .venv\Scripts\python.exe -u -m matseg.controle_couleur s05_rock --etendu --methodes couleur e018 e016 --scenes une_matiere deux_matieres
  ```

- Sorties dans `runs/E036/<objet>.json` et `runs/E036/<objet>/<scène>/`. `tenu` garde le test de couleur,
  `stable_bruit` compare A et A2, `tenu_etendu` exige les deux et `reussi` ajoute la justesse. Une comparaison
  incomplète ne donne pas de verdict. `--etendu --bilan` relit les étiquettes sans refaire les calculs.
  Comme pour E032, utiliser un nouveau nom de méthode ou archiver son cache si le code de prédiction change.
- Résultats. Les deux méthodes donnent un seul groupe sur le plastique unique, pour les huit essais.
  Sur les coupes, le plan 1 a pour normale le premier axe principal, le plan 2 le deuxième. ARI contre
  la vérité sur les 6 000 points. E016 donne deux groupes dans les 16 essais. Les trois dernières colonnes
  comparent les partitions d'E016 à celle sous A.

  | Objet et plan | Position seule | E018, K et ARI | E016, ARI min à max | A et B | A et gris | A et A2 |
  |---|---:|---|---:|---:|---:|---:|
  | Facettes, 1 | 0,9493 | 2 et 0,9493 | 0,4923 à 0,8705 | 0,5553 | 0,9966 | 0,9960 |
  | Facettes, 2 | 0,0003 | 1 et 0 | 0,4820 à 0,4984 | 0,9713 | 0,9960 | 0,9980 |
  | Rocher, 1 | 0,7615 | 2 et 0,7615 | 0,9448 à 0,9821 | 0,9344 | 0,9847 | 0,9980 |
  | Rocher, 2 | 0,0132 | 1 et 0 | 0,7732 à 0,7903 | 0,9728 | 0,9454 | 0,9973 |

- Le témoin couleur reçoit K et échoue au contrôle sur les quatre coupes, ARI A-B de −0,025 à 0,038.
  Dans les huit essais où E018 sépare, l'ARI entre E018 et les morceaux bruts est exactement 1. E018
  reste stable sur les six cas, mais ne réussit que trois cas (les deux plastiques uniques et le plan 1
  des facettes). E016 en réussit trois aussi, dont le plan 1 du rocher. Le contrôle par bruit seul est tenu
  partout par les deux méthodes. Deux tirages ne suffisent pas à estimer une variance.
- Interprétation. À 6 000 points, E018 peut décider de fusionner deux morceaux, mais elle ne peut pas
  déplacer leur frontière. Cette propriété du code explique pourquoi son ARI d'E032 lorsqu'elle trouve deux
  groupes est accessible sans lumière si on impose deux groupes. La tenue de la couleur et le choix de K
  restent des informations utiles. Les chiffres de MARTINE n'ont pas été rejoués, et cette démonstration
  à deux morceaux ne s'étend pas telle quelle à 20 000 points. Pour E016, voir E038.
- Figure après E037, code `cd35397`. `.venv\Scripts\python.exe -m matseg.planche_controle` génère
  `runs/E036/comparaison.png`. Les points superposés dans la projection peuvent être sur deux faces opposées.

### E037. Les pics corrigés par les angles observés permettent-ils de déplacer la frontière ?

- Question. Peut-on garder le contrôle sur une matière et mieux suivre les deux coupes d'E036 en supprimant
  les morceaux fixes d'E018, le seuil qui dépend directement du diffus et le biais de couverture angulaire ?
- Un agent à la demande de Mathis, même branche qu'E036. Hypothèse écrite pendant les calculs d'E036.
  Les deux ARI de la position seule ont déjà été lus sur les deux objets. Aucun réglage sur ces scènes.
- Variante hors chaîne. Partir d'E020 F pour localiser la frontière. Garder l'excès absolu d'E018 (0,1),
  retirer la condition de doublement du diffus. Pour chaque classe angulaire d'E021, estimer le taux de pics
  sur l'objet. Pondérer chaque occasion par ce taux divisé par le taux moyen. Si l'objet est homogène à angle
  donné, le nombre de pics attendu est alors proportionnel à la somme des poids, même si les fenêtres
  n'observent pas les mêmes angles. Une classe sans pic n'apporte aucune preuve négative.
- Fenêtres et détection des modes d'E020 F, mêmes constantes. Estimer les taux des modes sur les fenêtres,
  puis affecter par coût de Poisson avec cette exposition pondérée. Les taux corrigés ne sont pas bornés à 1.
  Une fenêtre sans avis prend le groupe le plus proche. Un seul groupe si aucune ne peut conclure.
- Données et critères figés. Comparer à E020 F sur les six cas et quatre tirages par cas d'E036, mêmes
  6 000 points. Exiger les six réussites d'E036, puis seulement si ce premier filtre tient, évaluer sur
  les trois jeux du catalogue avant toute proposition d'intégration. Rapporter les échecs. Aucune variante
  ne remplace la chaîne par défaut.
- Limites attendues. Un taux global par angle mélange les matières. Un biais corrélé des normales n'est
  pas corrigé, et l'excès absolu suppose l'échelle photométrique connue. Un reflet faible peut rester invisible.
  La comparaison de la variante complète ne mesure pas l'effet individuel de chaque changement.
- Protocole `126d7d3`, code `fd47330`. Même environnement et mêmes tables qu'E036.
  `.venv\Scripts\python.exe -u -m matseg.controle_couleur s04_facettes s05_rock --etendu --sortie runs/E037 --methodes e020_modes e037_angles`.
  Les deux bilans sont dans `runs/E037/<objet>.json`.
- Sur une seule matière, E020 F donne 2, 2, 1, 2 groupes (A, B, gris, A2) sur chaque objet. ARI A-B
  de 0,025 et 0,246 contre 0,967 et 0,964 entre A et A2. Pour ces deux tirages, la recoloration change
  bien plus la partition qu'un autre bruit à couleur fixe. E037 donne toujours un groupe.
- Sur deux matières, les deux variantes donnent toujours deux groupes. Minimum de l'ARI matière sur les
  quatre essais de chaque plan, puis minimum des trois ARI de stabilité pour E037.

  | Objet et plan | E020 F | E037 | Stabilité E037 |
  |---|---:|---:|---:|
  | Facettes, 1 | 0,8064 | 0,7992 | 0,9993 |
  | Facettes, 2 | 0,8674 | 0,8830 | 0,9973 |
  | Rocher, 1 | 0,8544 | 0,8384 | 0,9993 |
  | Rocher, 2 | 0,8311 | 0,8470 | 0,9987 |

- Bilan. E037 est stable sur les six cas et trouve le nombre 24 fois sur 24 contre 18 pour E020 F.
  La justesse recule sur les deux premiers plans et progresse sur les deux seconds. Seuls les deux cas
  à une matière réussissent, contre aucun pour E020 F. Critère non tenu. Pas de passage sur les trois jeux.
  La comparaison du seuil seul et de la correction angulaire seule suit en E039.

### E038. Que coûte la propagation d'E016 sur les points jamais vus ?

- Question posée pendant E036, après lecture de la première coupe de `s04`. Sur les points vus seulement,
  l'ARI matière d'E016 y dépasse 0,95 pour A et B. Tous points confondus il vaut 0,49 et 0,87. Le changement de
  couleur fait-il surtout basculer une grande zone sans mesure, par la coupe de graphe ?
- Auteur et branche. Un agent à la demande de Mathis, même branche qu'E036. Ce diagnostic est conçu sur le
  premier plan de `s04`. Les autres partitions à deux matières d'E016 n'ont pas encore été examinées.
- Essai sur les étiquettes en cache d'E036. Figer les étiquettes de tous les points vus d'E016. Remplacer
  uniquement les points jamais vus par le plus proche point vu en distance euclidienne, ou par un prolongement
  harmonique sur le graphe non pondéré d'E016 (10 voisins symétrisés). Résoudre une fonction par classe,
  valant 0 ou 1 sur les points vus et la moyenne des voisins ailleurs. Prendre le maximum. Composante
  sans point vu, repli sur le plus proche point vu. Aucune étiquette de vérité ne guide la propagation.
- Rapporter les six cas d'E036 sur tous les points et l'ARI sur les points vus. Mesurer aussi combien
  d'étiquettes changent entre A et B sur chaque zone après permutation optimale sur les points vus.
  Critères de cette analyse exploratoire, sans retoucher E016. Sur la première coupe de `s04`, ARI A-B
  d'au moins 0,9 et amélioration du pire ARI matière des quatre essais. Sur les trois autres coupes, ne
  pas dégrader le pire ARI de plus de 0,01. Rapporter séparément les réussites au sens d'E036.
- Il s'agit d'une ablation après prédiction. La décision du nombre et la coupe aux points vus dépendent
  encore du graphe complet. Une zone invisible n'acquiert aucune information photométrique par ce procédé.
- Protocole `9727f82`, code `e507da8`. Après E036, `.venv\Scripts\python.exe -m matseg.prolongement s04_facettes s05_rock`.
  Bilans dans `runs/E038/<objet>.json`. Aucune inférence photométrique supplémentaire.
- Résultats. ARI matière minimum sur les quatre tirages. La première colonne porte sur les seuls points
  vus, commune aux trois calculs. Les trois suivantes comptent tous les points. Les trois dernières donnent
  le nombre de points jamais vus dont l'étiquette change entre A et B, après appariement sur les vus.

  | Objet et plan | Vus | E016 | Voisin | Harmonique | Changés E016 | Voisin | Harmonique |
  |---|---:|---:|---:|---:|---:|---:|---:|
  | Facettes, 1 | 0,9502 | 0,4923 | 0,8238 | 0,8329 | 710 | 186 | 186 |
  | Facettes, 2 | 0,9425 | 0,4820 | 0,7465 | 0,6680 | 16 | 85 | 89 |
  | Rocher, 1 | 0,9446 | 0,9448 | 0,9448 | 0,9448 | 0 | 0 | 0 |
  | Rocher, 2 | 0,7742 | 0,7732 | 0,7732 | 0,7732 | 0 | 0 | 0 |

- Facettes, plan 1. Sous E016, 54 des 4 048 points vus et 710 des 1 952 points jamais vus changent.
  Les deux prolongements ramènent l'écart sur les points jamais vus à 186. L'ARI A-B monte de 0,5553 à
  0,8464, sous 0,9. Sur le plan 2, 27 points vus changent. La justesse progresse avec les deux variantes
  mais la stabilité baisse. L'ARI A-B passe de 0,9713 à 0,9267 pour le voisin et à 0,9241 en harmonique.
- Rocher. Seuls 21 points sur 6 000 sont invisibles. Leurs étiquettes ne suffisent pas à expliquer les
  erreurs du plan 2. Entre A et B, 100 points vus changent sur le premier plan et 41 sur le deuxième.
  La couverture du reflet parmi les points vus reste à étudier.
- Conclusion. Trois réussites sur six pour chaque variante, comme E016. Le critère de non-régression
  sur le pire ARI matière des autres coupes tient, celui sur A-B échoue. Le voisin est une référence
  simple à garder, l'harmonique n'a pas d'avantage systématique. Ne pas confondre l'amélioration de
  la propagation sur une grande partie invisible et celle de la mesure de la matière.

### E039. Quel changement d'E037 évite les fausses séparations ?

- Question. La correction angulaire améliore-t-elle les résultats d'E037 à seuil fixé ? Le retrait du
  doublement du diffus suffit-il pour garder une seule matière ? Essai exploratoire conçu après lecture
  d'E037, par un agent à la demande de Mathis, sur `exp/E036-controle-geometrie-bruit`.
- Plan factoriel. Garder les fenêtres, le calcul du taux des modes sur ces fenêtres et le coût de Poisson
  d'E037. Croiser seuil absolu seul ou avec doublement du diffus, et exposition brute ou corrigée par angle.
  La combinaison seuil seul et correction est E037, déjà calculée. Le doublement avec exposition brute
  diffère encore d'E020 F par l'estimation des modes et le coût. Aucun réglage.
- Données et critères fixés. Mêmes 24 essais qu'E036 et E037. Compter les fausses séparations sur les huit
  simulations d'une matière et les réussites complètes d'E036. Rapporter le pire ARI matière par coupe.
  Ne retenir un avantage systématique des angles sur les frontières que si ce minimum progresse ou reste
  égal sur chaque coupe à seuil fixé, avec au moins une amélioration stricte. Ne pas extrapoler aux photos.
- Protocole `8dfc35f`, code `dd9c691`. Même environnement et mêmes tables qu'E036. Les trois variantes
  sont accessibles dans le contrôle uniquement. Sorties dans `runs/E039/<objet>.json` et dans les sous-dossiers
  par scène. La quatrième colonne de résultats ci-dessous vient du cache d'E037.

  ```powershell
  .venv\Scripts\python.exe -u -m matseg.controle_couleur s04_facettes --etendu --sortie runs/E039 --methodes e039_double_brut e039_double_angles e039_absolu_brut
  .venv\Scripts\python.exe -u -m matseg.controle_couleur s05_rock --etendu --sortie runs/E039 --methodes e039_double_brut e039_double_angles e039_absolu_brut
  ```

- Résultats. « Double » exige un excès supérieur ou égal au maximum entre 0,1 et la prédiction diffuse.
  « Absolu » ne conserve que 0,1. « Brut » compte les occasions sans pondération angulaire. Les quatre
  dernières lignes donnent le minimum de l'ARI matière sur les quatre essais.

  | Mesure | Double, brut | Double, angles | Absolu, brut | Absolu, angles (E037) |
  |---|---:|---:|---:|---:|
  | Fausses séparations sur 8 | 6 | 6 | 0 | 0 |
  | Cas réussis sur 6 | 0 | 0 | 2 | 2 |
  | Facettes, 1 | 0,7992 | 0,7968 | 0,8016 | 0,7992 |
  | Facettes, 2 | 0,8612 | 0,8686 | 0,8748 | 0,8830 |
  | Rocher, 1 | 0,8464 | 0,8415 | 0,8403 | 0,8384 |
  | Rocher, 2 | 0,8269 | 0,8244 | 0,8538 | 0,8470 |

- Conclusion. À décision identique, supprimer le doublement suffit à prévenir les six fausses séparations
  des essais colorés. Les deux essais gris passaient déjà. La correction angulaire améliore le pire ARI sur
  une seule coupe sur quatre à chacun des deux seuils. Son avantage systématique n'est donc pas établi.
  Les quatre combinaisons trouvent deux groupes sur les seize essais à deux matières, mais aucune ne localise
  suffisamment bien les frontières. Les essais réutilisent les mêmes deux formes et les mêmes tirages.
  Pour un prochain test indépendant, garder le seuil absolu sans pondération comme référence simple.
  Son intérêt sur des réflectances réelles mal calibrées reste à établir.

### E040. Le seuil absolu se transpose-t-il aux photos de MARTINE ?

- Fiche avant calcul. Un agent à la demande de Mathis, suite des contrôles d'E036 à E039 sur
  `exp/E036-controle-geometrie-bruit`. Repartir du code publié `18e5878`. Aucune constante à régler.
- Données. [MARTINE v4.0, Harvard Dataverse](https://doi.org/10.7910/DVN/2BEPEH), archives de calibration
  des LED, maillages et MVPS d8 de `rock`, `lego`, `moka_pot`. Liste des
  [exclusions](https://github.com/martine-benchmark/martine-dataset/blob/main/docs/mvps_led_exclusions.json)
  du dépôt officiel. Construire les tables usuelles de 50 000 points, graine 0. Mesures réelles, 84 poses.
- Test. Comparer à 6 000 points identiques E018, E020 F, E037 et les trois variantes d'E039. E018 ne peut
  proposer que deux morceaux. Refaire la comparaison à 20 000 points, densité d'E018 et E020 sur le réel,
  pour distinguer l'effet du nombre de morceaux et des fenêtres. Pas de vérité fournie à la prédiction.
- Critères. Exiger un groupe sur `rock`, puis sur les points de `lego` hors masque transparent. Rapporter
  aussi tous les points de `lego`, et la part du groupe majoritaire. Sur `moka_pot`, exiger au moins deux
  groupes et une mIoU au moins égale à E020 F à même densité contre l'annotation indicative d'E029.
  Exiger ces trois critères aux deux densités. Rapporter la sensibilité de la variante à seuil absolu brut
  si l'échelle de réflectance est multipliée par 0,5 ou 1,5, sans modifier la calibration géométrique.
  Les deux multiplicateurs sont un test de contrainte, pas des erreurs mesurées. Aucun de ces objets
  n'est inédit pour le projet. Un groupe sur un objet réputé homogène ne prouve pas l'invariance à la couleur.
- Protocole `135e442`, code `fa808a2`, figure `5c3f06f`. Archives Dataverse identifiées par leur numéro
  de fichier, calibration 14385798, `rock` 14408242 et 14386273, `lego` 14479839 et 14386050, `moka_pot`
  14408180 et 14386108 (GT puis MVPS d8). Extraire dans `$env:MATERIALS_SEG_DATA/martine`. Le fichier
  `docs/mvps_led_exclusions.json` de MARTINE a pour objet Git `ff5ed753e14937094317be540cd36a8f84fa9084`.
  Chaque objet donne 2 520 images de mesure, 84 images noires et 84 masques. Nombre de couples point et pose
  dans les tables, dans cet ordre, 2 692 849, 1 932 908 et 1 848 300.

  ```powershell
  $env:OPENBLAS_NUM_THREADS = '1'
  $env:OMP_NUM_THREADS = '4'
  foreach ($objet in 'rock','lego','moka_pot') {
      .venv\Scripts\python.exe -u -m matseg.mesures --objet $objet --tier d8 --points 50000
      .venv\Scripts\python.exe -u -m matseg.transfert_pics "${objet}_d8"
  }
  .venv\Scripts\python.exe -m matseg.planche_transfert
  .venv\Scripts\python.exe -m pytest -q -rs
  ```

- Sorties dans `runs/E040/<objet>/<densité>/`. `reference.npz` donne les points, le masque des vus et
  l'annotation. Chaque prédiction est un fichier NPY. `scores.json` distingue K sur les points annotés
  et `k_tous` sur tous les points. L'annotation et le masque transparent n'entrent jamais dans la décision.
- `rock` et `lego`. Un groupe unique dans tous les cas sauf E018 sur `lego` à 20 000 points. E018 obtient
  alors 1 753 et 18 247 points, dont 1 714 et 16 002 hors masque transparent. Le groupe majoritaire
  contient donc 90,33 % des points notés. Le masque seul n'explique pas cette coupure. À 6 000 points,
  5 298 points de `lego` sont notés. Les deux changements d'échelle du seuil absolu brut laissent les deux
  objets en un groupe à chaque densité.
- `moka_pot`. mIoU indicative après appariement hongrois, sur 5 795 et 19 296 points annotés. Deux
  groupes à chaque essai sauf E018 à 6 000 points qui n'en donne qu'un. Échelle 1 sauf mention.

  | Méthode | 6 000 | 20 000 |
  |---|---:|---:|
  | E018 | 0,4393 | 0,7445 |
  | E020 F | 0,7125 | 0,7841 |
  | E037 | 0,7062 | 0,8387 |
  | E039 double, brut | 0,7054 | 0,7867 |
  | E039 double, angles | 0,7062 | 0,8387 |
  | E039 absolu, brut | 0,7062 | 0,7866 |
  | E039 absolu, brut, échelle × 0,5 | 0,6950 | 0,7304 |
  | E039 absolu, brut, échelle × 1,5 | 0,7085 | 0,8369 |

- À 20 000 points, E037 améliore surtout l'IoU du plastique, de 0,6277 à 0,7159 contre E020 F.
  Sur la pose 18 de `runs/E040/moka.png`, la zone orange sur le flanc métallique gauche disparaît.
  Les partitions d'E037 et d'E039 double avec angles ont un ARI mutuel de 1 aux deux densités.
  Retirer le doublement n'explique donc pas ce gain sur la cafetière. Le seuil absolu brut seul passe
  de 0,7304 à 0,8369 en variant l'échelle. Choisir cette dernière valeur après lecture biaiserait le test.
- Conclusion. Aucune variante nouvelle ne rejoint E020 F aux deux densités. L'avantage des angles à
  20 000 points mérite un contrôle indépendant sur un autre objet. La soupape et les jonctions sans avis ne
  sont pas notées. L'annotation grossière de la poignée ne certifie pas la nature de sa fixation.

### E041. La stabilité d'E037 et du seuil absolu se retrouve-t-elle sur les géométries de MARTINE ?

- Fiche avant calcul. Même séance et même branche qu'E040, un agent à la demande de Mathis. Le contrôle
  réutilise les directions et les drapeaux des tables de `lego_d8` et `rock_d8` mais remplace leurs intensités.
  Le succès sur le galet mat en E040 est déjà connu. Ce test complémentaire ne se substitue pas aux photos.
- Protocole et critères d'E036 inchangés à 6 000 points. E018, E020 F, E037 et le seuil absolu brut d'E039,
  témoin par position. Mesurer la stabilité et la justesse séparément sur les deux plans. Exiger les six
  réussites. Vérifier si l'ARI annoncé pour E018 sur le premier plan dans E032 se reproduit sans lumière
  en imposant deux morceaux. Aucune mise au point sur ces objets.

- Protocole et code `fe9ecc2`. Pour chaque objet, dans le même environnement qu'E040.

  ```powershell
  .venv\Scripts\python.exe -u -m matseg.controle_couleur rock_d8 --etendu --sortie runs/E041 --methodes e018 e020_modes e037_angles e039_absolu_brut
  .venv\Scripts\python.exe -u -m matseg.controle_couleur lego_d8 --etendu --sortie runs/E041 --methodes e018 e020_modes e037_angles e039_absolu_brut
  ```

- Sorties dans `runs/E041/<objet>.json` et sous-dossiers par scène. Les points sont identiques à ceux
  d'E040 à 6 000 points. Les bilans relus avec `--bilan` sont identiques. Minimum de l'ARI matière sur
  A, B, gris et A2 pour les deux coupes. Le témoin impose deux groupes, sans lire les intensités.

  | Géométrie et plan | Position | E018 | E020 F | E037 | E039 absolu brut |
  |---|---:|---:|---:|---:|---:|
  | lego, 1 | 0,9768 | 0,9768 | 0,6806 | 0,7067 | 0,7225 |
  | lego, 2 | 0,0002 | 0 | 0,2638 | 0,2147 | 0,2447 |
  | rock, 1 | 0,9293 | 0,9293 | 0,8618 | 0,8593 | 0,8599 |
  | rock, 2 | 0,0026 | 0 | 0,8409 | 0,8464 | 0,8507 |

- Le premier plan reproduit les ARI arrondis d'E032. Dans les huit essais où E018 donne deux groupes,
  ce sont exactement les deux morceaux de position, à permutation près. Sur le second plan, E018 donne
  un seul groupe dans les huit essais. E018 réussit quatre cas sur six et échoue au critère global.
- Une seule matière. E020 F coupe à tort deux fois sur quatre sur `lego` (A et A2) et trois fois sur
  quatre sur `rock` (A, B, A2). Les trois autres méthodes n'y font aucune coupe. E020 F ne réussit aucun
  des six cas. E037 et E039 absolu brut réussissent les deux cas homogènes et échouent aux quatre coupes.
  Le nombre est juste dans leurs 24 essais. Le minimum des ARI de stabilité est de 0,9920 et 0,9907
  respectivement. La frontière transverse de `lego` est donc très stable et très fausse.
- Suite. Mesurer où se concentrent les erreurs sur cette coupe, selon les occasions de voir un reflet.
  Ne pas choisir une variante sur la seule stabilité ou sur l'ARI du premier plan.

### E042. Les pics décident du nombre, une descente adaptative place la frontière

- Question posée avant les calculs du banc. E037 trouve le bon nombre de groupes et tient la couleur, mais ses
  frontières restent décalées (E036 à E041). Les fenêtres d'E020 F réunissent 2 000 mesures, soit une soixantaine
  de points de part et d'autre d'une frontière. Une descente qui réunit les voisins tant que leurs taux de pics
  restent compatibles place-t-elle mieux la frontière ? La chaîne d'E016, à qui on impose le nombre des pics,
  fait-elle mieux ? C'est la combinaison proposée après la relecture d'E036 à E041 : les pics pour le nombre, une
  preuve plus fine pour la frontière.
- Auteur et branche. Un agent à la demande de xelema, `exp/E042-pics-et-frontieres`, partie de
  `exp/E036-controle-geometrie-bruit` (`c591d7e`). Calculs dans une VM Linux du poste de xelema, Python 3.13,
  PyTorch 2.15 pour processeur, données dans `D:/materials-seg-data`.
- Source de la méthode. Propagation et séparation de [Polzehl et Spokoiny 2006](https://doi.org/10.1007/s00440-005-0464-1),
  estimation locale par vraisemblance d'un paramètre constant par morceaux, cas de Poisson compris. Version sans
  étape de mémoire, étudiée par [Becker et Mathé 2013](https://doi.org/10.1214/13-ejs860). Constantes de l'article :
  croissance de 1,25 du nombre de voisins par pas en dimension 2, noyau de position 1 - u, noyau statistique exp(-s)
  tronqué à 5, lambda égal au quantile à 0,99 de la loi du chi-deux à un degré de liberté (6,63). Aucune n'est
  réglée ici.
- Variantes, `matseg/pics_adaptatifs.py`. Le nombre de groupes et leurs taux sont ceux d'E037 à l'identique.
  - `e042_ps` : descente par propagation et séparation des comptes de pics, avec l'exposition corrigée par angle
    d'E037. Pénalité N_i KL(theta_i, theta_j) / lambda, où N_i est l'exposition déjà réunie autour du point. Au
    plus `pics.POINTS_PAR_MORCEAU` voisins, aucun de normale opposée (convention d'E015). Un point avec exposition
    prend le groupe de taux le plus proche au sens de KL. Les autres prennent le groupe du plus proche point avec
    exposition (E038).
  - `e042_ps_brut` : la même chose avec l'exposition brute, pour séparer l'effet de la correction angulaire (E039).
  - `e042_hybride` : chemin de retraits d'E016, arrêté au nombre de matériaux d'E037. Les points jamais vus prennent
    l'étiquette du plus proche point vu (E038).
- Ce qui a été vu avant de figer ce protocole, sur la seule géométrie de développement `s07_bol_d8` (contrôle
  simulé, coloration A). Une matière : un groupe pour E037 et `e042_ps`. Plan 1 : ARI de 0,795 pour E037, 0,893
  pour `e042_ps`, 0,712 pour `e042_hybride` (50 s par prédiction). Calotte : 0,855 et 0,903. Sur le plan 1,
  `e042_ps` fait 60 erreurs parmi les 2 860 points qui ont une exposition, et 105 parmi les 3 140 qui n'en ont
  pas. Lu aussi : les comptes par point de `s04_facettes_d8` sous A (35 mesures en moyenne dans la bande du
  reflet, taux de 0,15 et 0,0001 pour les deux plastiques). Rien n'a été changé après ces lectures.
  `s07_bol_d8` n'entre pas dans B1.
- B1, contrôle étendu d'E036 avec une frontière courbe. Géométries `s04_facettes_d8` et `s05_rock_d8` (tables du
  banc au format de MARTINE, 6 000 points tirés dans celles de 20 000, donc un autre tirage qu'en E036, faute des
  archives EXR brutes sur ce poste), `lego_d8` et `rock_d8` (mêmes points qu'E041). Scènes `une_matiere`,
  `deux_matieres` (plan 1), `deux_matieres_transverse` (plan 2) et `deux_matieres_courbe`, nouvelle. Sa matière 1,
  la rugosité 0,3, occupe les 35 % de points les plus proches d'un point tiré avec la graine 5. Colorations A, B,
  gris, A2. Méthodes `couleur`, `e018`, `e020_modes`, `e037_angles`, `e039_absolu_brut` et les trois variantes.
- B2, banc Blender (E026), les 13 cas à 6 000 points : `e020_modes`, `e037_angles`, `e039_absolu_brut` et les
  trois variantes, dans `runs/E042/banc`.
- B3, photos de MARTINE (E040) : `rock_d8`, `lego_d8`, `moka_pot_d8` à 6 000 et 20 000 points, `e020_modes`,
  `e037_angles`, `e042_ps`, `e042_ps_brut`. `e042_hybride` à 6 000 points seulement, pour le temps de calcul.
- Critères figés.
  - C1, B1 : `reussi` au sens d'E036 sur les 16 cas, comme exigé depuis E036. Rapporter le nombre de cas réussis
    et le comparer à E037. Aucune fausse séparation sur les 16 essais à une matière.
  - C2, B1 : sur au moins 11 des 12 cas à deux matières, pire ARI matière d'une variante au moins égal à celui
    d'E037 moins 0,01.
  - C3, B2 : mIoU moyenne au moins égale à celle d'E037 à 6 000 points, et nombre juste au moins aussi souvent.
  - C4, B3 : critères d'E040. Un groupe sur `rock` et sur `lego` hors masque transparent, au moins deux groupes
    sur `moka_pot` et une mIoU au moins égale à E020 F à même densité, aux deux densités.
  - Une variante qui tient C1 à C4 peut être proposée pour la chaîne. La décision revient au groupe.
  - Rapporté sans critère : ARI des points avec et sans exposition dans la bande du reflet, et part de ces points.
- Limites attendues. Le nombre de groupes des variantes est celui d'E037 par construction. Elles ne changent rien
  aux erreurs de nombre. Aucune preuve n'existe aux points sans mesure proche du reflet : leur étiquette reste une
  extrapolation. La propagation n'est vérifiée que sur les scènes à une matière.

- Protocole `ad66e36`, code `ad66e36` puis `0aeba41` (lanceurs ouverts à un dossier de sortie, sans changer les
  prédictions). Calcul en Linux dans la VM du PC de xelema. Le montage du dossier de données y renvoie des lectures
  courtes et des erreurs de bus sur les grandes tables : les tables ont été réduites aux points tirés, sur le disque
  local de la VM, par `outils/reduire_table.py` (généralisé ici à toutes les colonnes). Même tirage, donc mêmes
  points et mêmes mesures. Contrôle : E020 F et E037 redonnent sur `moka_pot` à 6 000 et 20 000 points les mIoU
  d'E040 au dix-millième (0,7125, 0,7062, 0,7841, 0,8387).

  ```bash
  # racine réduite : derived/mesures/<table>, plus des liens vers synthetic-cluster, synthetic et martine
  python outils/reduire_table.py $DONNEES/derived/mesures/lego_d8_50000 $REDUITE/derived/mesures/lego_d8_50000 6000
  MATERIALS_SEG_DATA=$REDUITE python -u -m matseg.controle_couleur lego_d8 --etendu --courbe --sortie runs/E042 \
      --methodes couleur e018 e020_modes e037_angles e039_absolu_brut e042_ps e042_ps_brut e042_hybride
  MATERIALS_SEG_DATA=$REDUITE python -u -m matseg.banc_cluster s01_sphere_coupee --sortie runs/E042/banc \
      --methodes e020_modes_6000 e037_angles_6000 e039_absolu_brut_6000 e042_ps_6000 e042_ps_brut_6000 e042_hybride_6000 e043_combine_6000
  python -m matseg.banc_cluster --sortie runs/E042/banc --bilan
  MATERIALS_SEG_DATA=$REDUITE python -u -m matseg.transfert_pics moka_pot_d8 --points 6000 --sortie runs/E042/reel \
      --methodes e020_modes e037_angles e042_ps e042_ps_brut e042_hybride e043_combine
  ```

  Les tables du banc sont réduites de 20 000 à 6 000 points, celles de MARTINE de 50 000 à 6 000 ou 20 000.
  Sorties : `runs/E042/<géométrie>.json` et `runs/E042/bilan_b1.json` (B1), `runs/E042/banc/comparaison.md` (B2),
  `runs/E042/reel/<objet>/<densité>/scores.json` (B3).
- B1, pire ARI matière sur A, B, gris et A2. En gras, les cas réussis au sens d'E036. P1 et P2 : plans 1 et 2,
  C : calotte. La dernière colonne compte les essais à plusieurs groupes sur les 16 essais à une matière.

  | Méthode | s04 P1 | s04 P2 | s04 C | s05 P1 | s05 P2 | s05 C | rock P1 | rock P2 | rock C | lego P1 | lego P2 | lego C | Réussis | Fausses séparations |
  |---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
  | E018 | **0,978** | 0 | 0 | **0,935** | 0 | 0,546 | **0,929** | 0 | 0 | **0,977** | 0 | 0,156 | 8/16 | 0 |
  | E020 F | 0,837 | 0,807 | 0,638 | 0,854 | 0,834 | 0,852 | 0,862 | 0,841 | 0,853 | 0,681 | 0,264 | 0,445 | 0/16 | 10 |
  | E037 | 0,817 | 0,827 | 0,648 | 0,853 | 0,835 | 0,865 | 0,859 | 0,846 | 0,845 | 0,707 | 0,215 | 0,530 | 4/16 | 0 |
  | E039 absolu brut | 0,823 | 0,821 | 0,647 | 0,854 | 0,842 | 0,867 | 0,860 | 0,851 | 0,848 | 0,723 | 0,245 | 0,534 | 4/16 | 0 |
  | `e042_ps` | 0,877 | **0,934** | 0,710 | **0,927** | **0,929** | **0,942** | **0,949** | **0,934** | **0,946** | 0,845 | 0,670 | 0,712 | 11/16 | 0 |
  | `e042_ps_brut` | 0,878 | **0,934** | 0,725 | **0,927** | **0,927** | **0,944** | **0,949** | **0,934** | **0,944** | 0,846 | 0,731 | 0,666 | 11/16 | 0 |
  | `e042_hybride` | 0,798 | 0,770 | 0,636 | 0,636 | 0,817 | **0,963** | 0,645 | 0,836 | **0,984** | **0,981** | **0,988** | **0,971** | 9/16 | 0 |

  Le témoin couleur échoue partout (ARI matière de -0,04 à 0,01). E018 ne réussit le plan 1 qu'avec les deux
  morceaux de position (E036) et donne un seul groupe sur le plan 2 des quatre géométries.
- C1 non tenu : 11 cas sur 16 pour `e042_ps`, contre 4 pour E037, et aucune fausse séparation. C2 tenu : sur les
  12 coupes, le pire ARI de `e042_ps` dépasse celui d'E037, de 0,06 à 0,46 (`lego` P2 de 0,215 à 0,670). Exposition
  brute ou corrigée par angle : même bilan, à 0,06 près cas par cas.
- Diagnostic, points mal étiquetés sous A, après appariement sur tous les points, parmi les points exposés (une
  mesure au moins à moins de 10° du reflet) puis parmi les autres. E037 puis `e042_ps`.

  | Géométrie | Part exposée | P1 | P2 | C |
  |---|---:|---|---|---|
  | s04 | 64 % | 143 et 143, puis 53 et 133 | 132 et 140, puis 21 et 77 | 109 et 460, puis 94 et 372 |
  | s05 | 81 % | 183 et 45, puis 63 et 48 | 214 et 42, puis 75 et 33 | 197 et 11, puis 67 et 17 |
  | rock | 83 % | 189 et 28, puis 57 et 20 | 211 et 29, puis 83 et 18 | 221 et 16, puis 71 et 9 |
  | lego | 87 % | 415 et 51, puis 217 et 25 | 1 417 et 179, puis 474 et 53 | 644 et 125, puis 376 et 86 |

  La descente adaptative divise les erreurs aux points exposés par 1,2 à 6,3 selon les cas (par 2,5 à 3,3 sur `s05`
  et `rock`, mais seulement par 1,2 sur la calotte de `s04` et par 1,7 à 1,9 sur deux coupes de `lego`). Ce qui
  reste sur `s04` et sur ses
  calottes vient surtout des points qui ne voient jamais le reflet : leur étiquette est une extrapolation. Sur
  `lego`, les erreurs restent aux points exposés : la preuve y est plus faible.
- B2, banc Blender à 6 000 points, mIoU et nombre trouvé sur nombre vrai. Moyenne sur les 12 cas où toutes les
  méthodes ont tourné, celle de `runs/E042/banc/comparaison.md`. `s00_ensemble` (12 000 points), relancé ensuite
  pour les cinq méthodes à pics seulement : 1,00 et 2/2 pour chacune. La partie E016 de l'hybride y a manqué de
  mémoire dans la VM.

  | Scène | E020 F | E037 | E039 absolu brut | `e042_ps` | `e042_ps_brut` | `e042_hybride` | `e043_combine` |
  |---|---:|---:|---:|---:|---:|---:|---:|
  | `s00_sphere_mate`, `s00_sphere_brillante`, `s04_facettes`, `s05_rock`, `s06b_rugosite_variable` | 1,00 (1/1) | 1,00 | 1,00 | 1,00 | 1,00 | 1,00 | 1,00 |
  | `s01_sphere_coupee` | 0,56 (2/2) | 0,56 | 0,55 | 0,61 | 0,61 | 0,48 | 0,80 |
  | `s02a_tache_3` | 0,76 (2/2) | 0,74 | 0,74 | 0,76 | 0,76 | 0,34 | 0,95 |
  | `s02b_tache_10` | 0,76 (2/2) | 0,75 | 0,75 | 0,83 | 0,82 | 0,39 | 0,92 |
  | `s02c_bande` | 0,45 (2/2) | 0,44 | 0,44 | 0,49 | 0,48 | 0,34 | 0,65 |
  | `s03_croisement` | 0,39 (2/3) | 0,38 | 0,39 | 0,46 | 0,46 | 0,35 | 0,50 |
  | `s06a_reflets` | 0,33 (3/5) | 0,33 | 0,33 | 0,37 | 0,37 | 0,22 | 0,28 |
  | `s07_bol` | 0,28 (1/2) | 0,28 | 0,28 | 0,28 | 0,28 | 0,28 | 0,28 |
  | Moyenne | 0,710 | 0,706 | 0,707 | 0,733 | 0,732 | 0,615 | 0,781 |
  | Nombre juste | 9/12 | 9/12 | 9/12 | 9/12 | 9/12 | 9/12 | 9/12 |

  C3 tenu par `e042_ps` et `e042_ps_brut`. Le nombre de groupes vient d'E037 dans toutes les variantes : les trois
  erreurs de nombre (`s03`, `s06a`, `s07`) restent.
- B3, photos de MARTINE. `rock` et `lego` (hors masque transparent) donnent un groupe pour toutes les méthodes
  aux deux densités. `moka_pot`, mIoU contre l'annotation indicative d'E029 :

  | Méthode | 6 000 | 20 000 |
  |---|---:|---:|
  | E020 F | 0,7125 | 0,7841 |
  | E037 | 0,7062 | 0,8387 |
  | `e042_ps` | 0,7549 | 0,6489 |
  | `e042_ps_brut` | 0,6507 | 0,5887 |
  | `e042_hybride` | 0,5008 | non calculé |
  | `e043_combine` | 0,5069 | non calculé |

  C4 non tenu par `e042_ps` ni par `e042_ps_brut` (0,6507 et 0,5887). `e042_ps` est au-dessus d'E020 F à 6 000 points, en dessous à 20 000. Là, le groupe sans reflet
  compte 4 242 points notés contre 1 730 pour E037, et l'IoU du métal tombe de 0,96 à 0,85. Explication probable,
  non vérifiée : la borne de 2 500 voisins couvre une surface 3,3 fois plus petite à 20 000 points, et la descente
  sépare alors des variations réelles du taux de pics à l'intérieur du métal (rugosité qui varie, Q15).
- Conclusion. La descente adaptative place nettement mieux la frontière que les fenêtres d'E020 F, en simulation
  et sur le banc Blender, sans fausse séparation. Elle ne tient ni C1 ni C4 : `e042_ps` reste hors chaîne. Elle
  rend visible la vraie limite : les points jamais exposés au reflet, dont l'étiquette ne peut qu'être extrapolée.
  Suite : borner la mise en commun par l'exposition réunie plutôt que par un nombre de points, pour ne plus
  dépendre de la densité, puis rejouer `moka_pot` à 20 000 points sur une fiche nouvelle.

### E043. Combiner : les pics pour le nombre, E016 aux points exposés, le plus proche point exposé ailleurs

- Question posée après lecture des résultats d'E042 sur `s04_facettes_d8` seulement, avant toute lecture des
  trois autres géométries de B1, de B2 et de B3. Sur `s04`, `e042_hybride` est presque parfait aux points qui ont
  une mesure à moins de 10° du reflet (ARI de 0,993 à 0,996 sous A) mais mauvais ailleurs (0,21 à 0,68), et sa
  stabilité entre A et B tombe à 0,84. `e042_ps` fait mieux ailleurs. E016 ne voit la matière qu'au reflet :
  ailleurs, son ajustement lit surtout le diffus. Garder E016 aux seuls points exposés, puis donner aux autres
  l'étiquette du plus proche point exposé (E038), tient-il mieux que chacune des deux ?
- Auteur et branche. Le même agent, à la demande de xelema, sur `exp/E042-pics-et-frontieres`.
- Variante `e043_combine`, `pics_adaptatifs.segmenter_combine`. Nombre de matériaux d'E037, chemin de retraits
  d'E016 arrêté à ce nombre comme `e042_hybride`. Un point est exposé s'il a au moins une mesure retenue dans la
  bande du reflet de `pics.mesurer`, sans doublement. C'est la définition du diagnostic d'E042. Rien n'est réglé.
- Lu avant de figer, sur `s04_facettes_d8` et les étiquettes en cache d'E042 : cette combinaison donne un pire ARI
  matière de 0,951, 0,951 et 0,748 sur les plans 1, 2 et la calotte, contre 0,877, 0,934 et 0,710 pour `e042_ps`,
  avec une stabilité A-B d'au moins 0,993. Ces trois chiffres ne sont donc pas un test.
- Données. Dans B1, les étiquettes sont dérivées du cache d'`e042_hybride` par `pics_adaptatifs.deriver_combine`,
  sans refaire E016, ce qui donne les mêmes étiquettes que `segmenter_combine`. Dans B2 et B3, `e043_combine`
  tourne en entier, aux côtés des méthodes d'E042, à 6 000 points seulement.
- Critères figés, ceux d'E042. B2 (C3) et B3 (C4 à 6 000 points) sont le test, puisqu'aucun de leurs résultats
  n'a été lu. B1 (C1 et C2) est rapporté, sauf `s04`, sans valeur de test pour le plan 1, le plan 2 et la calotte.
- Limites attendues. Les points non exposés reçoivent une étiquette extrapolée, comme dans E042. Le coût est celui
  d'E016, environ une minute par objet à 6 000 points sur ce processeur. Le nombre reste celui d'E037.
- Résultats, mêmes commandes et mêmes sorties qu'E042. Dans B1, `pics_adaptatifs.deriver_combine` sur le cache
  d'`e042_hybride`.
- B1, pire ARI matière, en gras les cas réussis. `s04` n'est pas un test.

  | Géométrie | P1 | P2 | C | Une matière | Réussis |
  |---|---:|---:|---:|---|---:|
  | s04 (non test) | **0,951** | **0,951** | 0,748 | réussi | 3/4 |
  | s05 | **0,938** | **0,936** | **0,961** | réussi | 4/4 |
  | rock | **0,975** | **0,979** | **0,987** | réussi | 4/4 |
  | lego | **0,989** | **0,986** | **0,977** | réussi | 4/4 |

  C1 non tenu de peu : 15 cas réussis sur 16, 12 sur les 12 cas tirés de `s05`, `rock` et `lego`, sans fausse séparation. Seule la
  calotte de `s04` échoue, par ses points non exposés. Erreurs aux points exposés sous A : de 4 à 61, contre 21
  à 474 pour `e042_ps`. Sur `lego`, 11 à 16 contre 217 à 474. Aux points non exposés, l'extrapolation fait
  comme `e042_ps`, à quelques dizaines de points près.
- B2 (test) : mIoU moyenne de 0,781 contre 0,706 pour E037 et 0,733 pour `e042_ps`, nombre juste 9/12. C3 tenu.
  Gains sur les frontières (`s01` 0,80, `s02a` 0,95, `s02b` 0,92, `s02c` 0,65), recul sur `s06a` (0,28 contre 0,33).
- B3 (test) : un groupe sur `rock` et `lego`. `moka_pot` à 6 000 points : 0,507, contre 0,7125 pour E020 F. C4 non
  tenu. L'hybride seul fait 0,501 : c'est la partie E016 qui ne se transpose pas, comme en E016 (ARI de 0,19 contre
  l'annotation géométrique de la cafetière en E029, mIoU de 0,50).
- Conclusion. La combinaison est la meilleure variante sur le contrôle et sur le banc Blender, mais elle échoue sur
  le seul objet réel à deux matériaux. Hors chaîne. Avant de la reprendre, comprendre pourquoi l'ajustement d'E016
  aux points exposés de `moka_pot` se trompe (forme du lobe réel, saturation, normales du maillage scanné).

### E044. Placer la frontière par les contours, avec un poids qui suit le doute de la lumière

- Question, posée avant tout calcul. Dans E042 et E043, les points sans mesure proche du reflet prennent l'étiquette
  du plus proche point exposé. Sur `s04`, ils portent l'essentiel des erreurs restantes. Une coupe qui laisse les
  arêtes du maillage, puis les contours de couleur, placer la frontière dans cette zone, et seulement là, fait-elle
  mieux sans couper un matériau par sa couleur ? Principe, garanties et formules :
  [piste-frontiere-par-contours.md](piste-frontiere-par-contours.md). Question de fond : S24.
- Auteur et branche. Un agent à la demande de xelema, `exp/E044-frontiere-par-contours`, partie de
  `exp/E042-pics-et-frontieres` (`2b3c3d0`). xelema a validé le principe le 2026-12-14 : trancher par la couleur ou
  l'arête seulement en cas de vrai doute, avec un poids qui suit ce doute.
- Variantes, à coder dans `matseg/contours.py`. Base : les coûts de lumière d'`e042_ps` (taux et exposition réunis,
  taux des groupes d'E037). Marge et doute par point, seuil de point sûr à ln 20, force des contours et énergie
  comme dans la note, graphe d'E016 sans arête entre faces opposées, lambda = 1.
  - `e044_aretes` : contours géométriques seuls
  - `e044_couleur` : contours de couleur seuls
  - `e044_les_deux` : le maximum des deux forces
  - `e044_sans_contour` : même coupe avec a_ij = 0, pour isoler l'effet de la coupe elle-même
  - même chose sur la base d'`e043_combine`, en témoin seulement, puisqu'elle échoue sur `moka_pot`
- Nouvelles scènes du contrôle, à coder avant le calcul. `couleur_alignee` : les cellules de couleur d'A, mais toute
  cellule coupée par la frontière de matière prend deux couleurs, une de chaque côté. Les contours de couleur
  contiennent donc la frontière et des contours intérieurs à chaque matériau. `deux_matieres_aretes` : sur
  `s04_facettes_d8`, frontière de matière le long d'arêtes vives, par regroupement en deux des normales du maillage.
  Aucune de ces scènes n'a été calculée ni regardée.
- Données. Contrôle étendu d'E042 sur les quatre géométries (B1), avec ses scènes et la calotte, plus les deux
  nouvelles. Banc Blender à 6 000 points (B2). Photos de MARTINE `rock`, `lego`, `moka_pot` à 6 000 et 20 000 points
  (B3). Tables réduites comme en E042.
- Critères figés.
  - G1, par construction, à vérifier partout : nombre de groupes identique à la base, étiquettes des points sûrs
    identiques à la base, aucun groupe nouveau.
  - G2, couleur adverse (contrôle d'E042) : sur chaque cas, pire ARI matière au moins égal à celui de la base moins
    0,02, et pas moins de cas réussis que la base.
  - G3, couleur alignée et arêtes : erreurs aux points douteux réduites d'au moins 30 % en moyenne par rapport à la
    base, et pire ARI en hausse sur au moins trois des quatre géométries.
  - G4, banc Blender : mIoU moyenne au moins égale à la base.
  - G5, réel : un groupe sur `rock` et `lego`, mIoU de `moka_pot` au moins égale à la base aux deux densités.
  - Les arêtes géométriques sont jugées d'abord. Les contours de couleur ne sont proposés que si G1 à G5 tiennent
    pour eux. Toute adoption reste à décider par le groupe.
  - Rapporté sans critère : part des points sûrs, douteux et jamais exposés, sensibilité à lambda (0,5 et 2), et
    carte de confiance sur `moka_pot`.
- Limites attendues. Le nombre de matériaux reste celui d'E037. Une frontière sans contour dans une zone jamais
  exposée reste extrapolée. Le seuil ln 20 est une convention, non une mesure.

#### Première étape, géométrie sur la base E042

- Précisions avant calcul. Un agent à la demande de Mathis, branche `exp/E044-controle-aretes`.
  Le protocole initial reste celui de `894853b`. La section 3 de la note attribue un coût nul aux points
  douteux, la formule de 3.3 conserve un coût de lumière. Rapporter séparément les deux, sans choisir
  après coup. Dans `e044_aretes` et `e044_sans_contour`, coûts de Poisson relatifs au meilleur groupe
  sur les points exposés avec exposition corrigée positive, nuls ailleurs. Le suffixe `_cout_nul`
  met aussi à zéro les coûts des points exposés douteux. Lambda vaut 1. Sensibilité à 0,5 et 2 pour
  la première lecture. Avec des coûts nuls, lambda ne fait que multiplier toute l'énergie libre.
- Même base et mêmes points sûrs pour toutes les coupes. Un seul groupe ne donne aucune marge mesurable.
  On distingue l'exposition brute au reflet, au sens du diagnostic E042, de l'exposition corrigée pour le coût.
  La force d'une arête est (1 − cos angle) divisé par (1 − cos de quatre fois l'angle médian), bornée à 1.
  Si la médiane vaut zéro, seuls les angles non nuls ont une force de 1. Coûts arrondis à 0,0001 nat.
- La coupe seule ne garantit pas G1. Si un groupe n'a aucun point sûr, on garde la base. On fige les
  composantes sans point sûr. Si une région qui gagne des points ne contient aucun point sûr de ce groupe,
  on garde aussi la base. Le motif est enregistré. G1 est contrôlé sur les étiquettes avant notation.
- B1, mêmes quatre colorations pour G2. Pour G3, ajouter `couleur_alignee` aux trois coupes de chaque
  géométrie. Dans une cellule de A à cheval sur la coupe, le côté 1 prend la couleur suivante de la palette.
  Sur les facettes, ajouter aussi la coupe par k-moyennes des normales (graine 0, initialisation ++).
  Compter les erreurs aux points douteux après appariement sur tous les points notés. Rapporter les
  réductions relatives moyennées par cas et le pire ARI des coupes alignées par objet. Un sous-ensemble
  de géométries ne permet pas de valider G3.
- B3 reprend les points, le masque transparent de `lego` et l'annotation indicative d'E040. Les cartes de
  sortie conservent les points, l'exposition, la marge, les points sûrs et chaque étiquetage.
  Les mesures et annotations proviennent des mêmes sources qu'E040. Aucun réglage sur les photos.

- Protocole géométrique et tests `b8c355f`, sur processeur sous Linux, Python 3.13.
  Tables de la cafetière, de `rock` et de `lego` respectivement à `1bc6c64`, `38d485a` et `a3cdf1a`.
  La table de la cafetière précède la réorganisation des écritures de `a9b57dd`.
  Prédictions dans le même ordre à `38d485a`, `a3cdf1a` et `a828a41`. Ce dernier sépare le calcul
  des comptes et la descente pour E046. Aucun changement de paramètre.
  Les deux mIoU de la base reproduisent E042 au dix-millième.
- Les sept fichiers de MARTINE cités en E040 ont les tailles et empreintes MD5 du catalogue.
  Même fichier d'exclusions et mêmes nombres de couples point-pose qu'E040. Tables entières, sans
  réduction préalable. Depuis le dossier de la méthode, `MATERIALS_SEG_DATA` défini, données extraites
  dans son sous-dossier `martine/`, environnement Python de la méthode avec PyTorch 2.15.0 pour processeur.

  ```bash
  export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4
  for objet in moka_pot rock lego
  do
      .venv/bin/python -u -m matseg.mesures --objet "$objet" --tier d8 --points 50000
      .venv/bin/python -u -m matseg.bilan_contours reel "${objet}_d8"
  done
  .venv/bin/python -u -m matseg.bilan_contours controle rock_d8
  .venv/bin/python -u -m matseg.bilan_contours controle lego_d8
  ```

  Les commandes sont regroupées ici. Les calculs ont démarré dès que chaque table était disponible.
  Cartes et scores sous `runs/E044/reel/` et `runs/E044/controle/`. La figure et le plafond sont dans E045.
- B1, deux géométries sur quatre, 6 000 points, intensités simulées. G2 sur ce sous-ensemble uniquement.
  La base et les deux coupes réussissent les mêmes 5 cas sur 8. Un groupe aux huit essais à une matière.
  Pour les deux plastiques, pire ARI matière des quatre colorations adverses dans l'ordre plan 1, plan 2, calotte.

  | Géométrie | Base E042 | Sans contour | Arêtes |
  |---|---|---|---|
  | `rock` | 0,9487 / 0,9338 / 0,9462 | 0,9480 / 0,9190 / 0,9442 | 0,9480 / 0,9190 / 0,9442 |
  | `lego` | 0,8445 / 0,6705 / 0,7117 | 0,8433 / 0,6677 / 0,7070 | 0,8445 / 0,6705 / 0,7117 |

  Pour les deux plastiques de `lego`, le contrôle des régions sans appui rejette les 15 coupes par
  arêtes, couleur alignée comprise. Sur `rock`, les scores de la coupe pondérée rejoignent ceux de la
  coupe uniforme. Aucun gain du pire ARI sur ces six cas. La plus forte baisse vaut 0,0148.
- G3, couleur alignée uniquement. Erreurs aux points douteux de `rock`, dans le même ordre, 20, 18 et 9
  pour la base, 21, 41 et 13 avec ou sans arêtes. Sur `lego`, 25, 62 et 86 pour la base et la coupe par
  arêtes, 28, 65 et 94 sans contour. Moyenne des six variations relatives, les erreurs augmentent de
  29,5 % avec arêtes et de 33,9 % sans contour. Le petit dénominateur de `rock` pèse lourd.
  Le pire ARI aligné passe de 0,9338 à 0,9190 sur `rock` et reste à 0,6793 sur `lego` avec arêtes.
  À lambda 0,5 et 2, la hausse moyenne avec arêtes vaut 27,7 % et 29,5 %. Le coût nul donne la même
  hausse à lambda 1. La partie déjà mesurée ne soutient pas l'hypothèse.
- Sur la cafetière, les deux interprétations du coût donnent les mêmes scores à lambda 1.
  La coupe uniforme passe de 0,7549 à 0,7593 à 6 000 points et de 0,6489 à 0,6521 à 20 000.
  La coupe pondérée produit une région qui gagne des points sans contenir de point sûr.
  Le garde-fou rejette donc la coupe entière aux deux densités et aux trois valeurs de lambda.
  Le score identique à la base ne prouve aucun apport des arêtes. Voir aussi E045.
- B3. G5 tenu aux deux densités par les deux coupes, avec la réserve du retour à la base pour
  les arêtes. Un groupe sur `rock` et sur `lego` avec ou sans masque. Les 5 298 et 17 716 points de
  `lego` hors transparence sont ceux d'E040. Sur la cafetière, lambda 0,5 donne 0,7597 et 0,6520
  sans contour, lambda 2 redonne 0,7593 et 0,6521. À lambda 1, 36 et 139 points changent sans contour.
  La marge dépasse ln 20 en 4 845 et 16 136 points sur l'objet entier. Sur les 1 155 et 3 864 points
  restants, seuls 1 et 5 sont exposés. Les taux d'erreur sur la partie annotée sont dans E045.
- Les fichiers de `synthetic-cluster` ne sont pas disponibles sur ce poste. Restent les deux contrôles
  `.venv/bin/python -u -m matseg.bilan_contours controle s04_facettes_d8 s05_rock_d8` et les rendus
  `.venv/bin/python -u -m matseg.bilan_contours banc`. Impossible de conclure sur G4, ni de valider
  G2 et G3 sur les quatre géométries. Le témoin fondé sur E043 et l'étape par la couleur ne sont pas
  implémentés. Les contrôles de couleur alignée ne font pas intervenir la couleur dans la coupe.
- Vérification sur les 38 simulations et les 6 jeux de photos et densités. Les 396 étiquetages relus
  depuis les cartes redonnent les scores enregistrés. G1 est tenu, y compris les points sans annotation.
  Une égalité après rejet d'une coupe ne compte pas comme un progrès.
- Conclusion. G1 tenu partout. G2 tenu sur `rock` et `lego` (baisse du pire ARI de 0,0148 au plus), non vérifié
  sur les deux autres géométries. G3 non tenu : les erreurs aux points douteux montent de 29,5 % avec arêtes au
  lieu de baisser de 30 %. G5 tenu aux deux densités, mais sur la cafetière la coupe pondérée est rejetée par le
  garde-fou et revient à la base, donc sans apport démontré des arêtes. G4 non évalué faute des fichiers de
  `synthetic-cluster` sur ce poste. Les arêtes restent hors chaîne et la couleur n'est pas essayée. Suite : S24,
  rejouer E044 sur `s04` et `s05` et sur les rendus du banc dès qu'ils sont disponibles.

### E045. Jusqu'où peut aller une correction limitée aux points douteux ?

- Question avant calcul. Sur la cafetière à 6 000 points, E044 n'a qu'un point exposé douteux et
  1 154 points jamais exposés. En gardant fixes les points dits sûrs, même un placement idéal des
  autres points pourrait-il rattraper E037 aux deux densités ? Ce diagnostic vise S24 et la limite
  des cartes de confiance. Il ne propose aucune nouvelle segmentation.
- Un agent à la demande de Mathis, branche `exp/E044-controle-aretes`. Cartes de la base E042
  enregistrées par E044 sur les photos de `moka_pot_d8` à 6 000 et 20 000 points. Même annotation
  indicative qu'E040. Les deux mIoU de référence d'E037 sont celles d'E040. Contrôle complémentaire
  sur les simulations à deux matières des géométries disponibles de B1, coloration A.
- Compter les erreurs aux points sûrs, exposés douteux et jamais exposés après un appariement global.
  Calculer une borne supérieure de mIoU pour les partitions à deux groupes. Pour chacun des deux
  appariements, conserver les étiquettes sûres et attribuer à tous les autres points leur vérité.
  Prendre le maximum. Pour un appariement fixé, une correction augmente l'intersection de la bonne
  classe et réduit l'union de la mauvaise, sans pénaliser l'autre terme. C'est donc bien le plafond,
  sans aucune contrainte de voisinage. La vérité sert à la notation seule.
- Critère de réfutation. Si cette borne reste sous E037 à une densité, placer la frontière aux seuls
  points douteux ne peut pas suffire à cette densité. L'inverse ne prouve pas qu'on puisse l'atteindre.
  Sorties dans `runs/E045/`.

- Protocole et calcul `a3cdf1a`. Commande `.venv/bin/python -m matseg.plafond_contours`.
  Sur les points annotés de la cafetière, les fractions sont les erreurs sur l'effectif de chaque catégorie.

  | Points tirés | Sûrs | Exposés douteux | Jamais exposés | mIoU E042 | Plafond | E037 |
  |---:|---:|---:|---:|---:|---:|---:|
  | 6 000 | 319/4 673 | 0/1 | 100/1 121 | 0,7549 | 0,8027 | 0,7062 |
  | 20 000 | 2 029/15 575 | 2/5 | 506/3 716 | 0,6489 | 0,6974 | 0,8387 |

- À 20 000 points, la borne est inférieure de 0,1413 à E037. Même corriger toutes les étiquettes
  modifiables ne suffit pas. À 6 000 points, la base dépasse déjà E037. Les erreurs figées font 76 %
  et 80 % des erreurs. La marge de vraisemblance des mesures réunies est une confiance du modèle,
  sans garantie de justesse. L'annotation de la cafetière reste approximative.
- Figure `runs/E045/confiance_moka.png` par `.venv/bin/python -m matseg.planche_contours`. Même pose
  aux deux densités, choisie pour le nombre de points visibles à 6 000. Sur le corps de la cafetière,
  une zone classée comme la poignée s'étend à 20 000 points, même loin des jonctions.
  Script de figure au commit `a828a41`. Attention à la taille des groupes. Les points sûrs sont aussi
  les plus nombreux. À 20 000 points, le taux d'erreur est de 13,0 % aux points sûrs et de 13,6 % aux
  points jamais exposés. La marge ne distingue donc guère ces deux risques ici.
- Contrôle simulé sous A, plafond des deux plans puis de la calotte. Sur `rock`, 0,9812, 0,9727
  et 0,9742. Sur `lego`, 0,9300, 0,8523 et 0,8689. Sur le deuxième plan de `lego`, 465 des 527
  erreurs sont figées malgré la vérité disponible en simulation.

### E046. Croiser la densité et la taille relative du voisinage

- Question avant calcul. E042 suppose que ses 2 500 voisins couvrent trop peu de surface à 20 000 points.
  La limite mesurée par E045 vient-elle de là ? Un agent à la demande de Mathis, sur
  `exp/E044-controle-aretes`. Diagnostic sur un objet déjà vu, pas une validation.
- Photos et tirages de la cafetière d'E044. Garder les taux des groupes d'E037 à chaque densité, faire
  varier seulement le nombre maximal de voisins de `pics_adaptatifs.propager`, sans coupe. Croiser les
  deux fractions déjà utilisées, 2 500/20 000 et 2 500/6 000. Cela donne 750 et 2 500 voisins à 6 000
  points, 2 500 et 8 333 à 20 000. Réutiliser les deux bases E042 des cartes d'E044.
- Hypothèse. Si la fraction explique le recul, la grande fraction doit faire mieux que la petite aux deux
  densités, et réduire l'écart de mIoU entre densités par rapport aux 0,1060 d'E042. Rapporter aussi
  les erreurs figées et le plafond d'E045. La fraction n'impose ni un rayon géodésique ni une exposition
  identique. Un changement du nombre de voisins change aussi le nombre de pas de la descente.
  Sorties dans `runs/E046/`.

- Protocole et code `a828a41`, commande `.venv/bin/python -u -m matseg.densite_contours`. Même environnement
  qu'E044, lots de 250 points pour limiter la mémoire. Les lignes à 2 500 reprennent E044 et E045.

  | Points | Voisins | mIoU | Erreurs sûres | Plafond |
  |---:|---:|---:|---:|---:|
  | 6 000 | 750 | 0,7348 | 352 | 0,7884 |
  | 6 000 | 2 500 | 0,7549 | 319 | 0,8027 |
  | 20 000 | 2 500 | 0,6489 | 2 029 | 0,6974 |
  | 20 000 | 8 333 | 0,6488 | 2 032 | 0,6971 |

- Hypothèse non tenue. La grande fraction aide à 6 000 points. À 20 000, elle ne change que
  trois étiquettes, toutes dans le mauvais sens. L'écart entre densités reste de 0,1061 avec
  la grande fraction. La borne finale de 2 500 voisins ne suffit donc pas à expliquer le recul.
  Les premières étapes de la descente et l'exposition cumulée ne sont pas contrôlées ici.

### E047. Les taux des groupes changent-ils la décision à forte densité ?

- Question avant calcul. À chacune des deux densités de la cafetière, la descente d'E042 estime un taux
  local par point indépendamment des deux taux des groupes. Si on échange seulement ces deux taux
  globaux entre densités, les étiquettes changent-elles assez pour expliquer le recul de 0,1060 ?
  Un agent à la demande de Mathis, branche `exp/E044-controle-aretes`. Même objet de développement.
- Données, tirages et annotation d'E044. Recalculer les taux des groupes et la descente aux 2 500
  voisins d'origine. Exiger les étiquettes d'E044 à l'identique avant échange. Le profil de correction
  angulaire, le voisinage, les taux par point et les points non exposés restent ceux du tirage traité.
  Seuls les taux cibles de l'affectation finale changent. La vérité sert à la notation seule.
- Chiffrer les taux, leur seuil de décision (moyenne logarithmique des deux taux, par égalité des coûts
  de Poisson), les changements et la mIoU. Pour que cet échange suffise à expliquer la baisse, les taux
  issus de 6 000 points doivent au moins ramener le score à 20 000 points à 0,7549. Un échec ne dit
  rien du profil angulaire ou de la descente. Sorties dans `runs/E047/`.

- Protocole et calcul `c6cf8c3`, `.venv/bin/python -u -m matseg.densite_contours --echanger`.
  Les deux prédictions de départ reproduisent point par point les cartes d'E044.

  | Points | Taux du groupe bas / haut | Seuil initial | mIoU initiale | Après échange | Étiquettes changées |
  |---:|---|---:|---:|---:|---:|
  | 6 000 | 0,001350 / 0,398911 | 0,069886 | 0,7549 | 0,7545 | 1 |
  | 20 000 | 0,001354 / 0,430305 | 0,074456 | 0,6489 | 0,6491 | 3 |

- Le changement des taux cibles ne suffit pas à expliquer le recul. La mIoU à 20 000 points reste
  très en dessous de 0,7549. Les trois étiquettes changées ici ne sont pas nécessairement les mêmes
  qu'en E046.
- Vérification complémentaire après lecture des résultats, `5ffdfbe`,
  `.venv/bin/python -m matseg.densite_contours --communs`.
  Les tirages sont emboîtés ici. Points, visibilité, annotation, exposition brute au reflet et nombres de
  pics identiques sur les 6 000 points communs. En évaluant les deux bases sur ces seuls points,
  419 étiquettes changent, dont 329 sur les 4 846 exposés. Sur les 5 795 points annotés communs,
  la mIoU passe de 0,7549 à 0,6462. Le recul ne tient donc pas simplement au changement des points
  notés. Le profil de correction angulaire et les premières étapes de la propagation restent à isoler.
### E048. Plus petit écart de matériau que le dôme permet de séparer, couleur éliminée (Q15, S15, P8)

- Question : sous un dôme comme celui de MARTINE, quel est le plus petit écart de rugosité, de force du reflet ou de
  couleur du reflet d'un métal qu'on peut séparer entre deux zones voisines, une fois la couleur diffuse de chaque
  point éliminée ? Comment cet écart dépend-il de la taille des zones, du nombre de vues, des défauts de modèle et
  de la disposition des LED ? C'est une borne haute pour toute méthode de cette famille (E016, E027, encodeur
  appris) : ce qui n'est pas séparé ici ne le sera par aucune.
- Auteur et branche : un agent, à la demande d'un membre du groupe, sur `claude/nice-rubin-85w6gs`, partie de
  `docs/bilan-pics-et-suite` (`6fe8e8d`), la branche la plus à jour au moment du travail. Numéro E048 pris après E047.
  Le travail avait commencé sous le numéro E045 à partir de `methode/ajustement-physique`, renuméroté avant
  toute diffusion pour ne pas heurter l'E045 de Mathis.
  Branche à renommer `exp/E048-separabilite` à la fusion si le groupe le souhaite.
- Données : aucune donnée réelle, aucun rendu, aucun entraînement. Simulation par point sur une sphère de 30 mm,
  2 000 points. Dispositif reconstruit d'après `docs/martine.md` : trois anneaux de 10 LED à 18°, 32° et 44° de
  l'axe, à 630 mm, fixés à la caméra, 84 poses (7 élévations de 20° à 70° × 12 azimuts). Le décalage de 12° entre
  anneaux et la grille des poses sont des suppositions. Variantes : une seule vue (élévation 45°), et les mêmes
  30 LED à 25°, 50° et 75° de l'axe (« large »).
- Méthode (`matseg/separabilite.py`) :
  - vérité : lobe GGX (ou Beckmann, Fresnel de Schlick et baisse du diffus rasant en « hors famille », comme E015),
    rugosité élargie par le pixel (α ⊕ 0,03), couleur diffuse par taches de la palette d'E010 sans lien avec la
    matière, bruit de 2 % plus le bruit noir d'E010, gains des LED à 3 %, erreurs de normales lisses et corrélées
    (1,5° en « réaliste », 5° en « pessimiste »), mesures saturées au-dessus de 10 fois le diffus blanc écartées
  - observateur : pour deux zones voisines de n points, rapport de vraisemblance entre une matière (rugosité GGX
    sur une grille de 50 valeurs, force du reflet par canal, positive) et deux. Chaque point garde une couleur
    diffuse libre par canal, éliminée par le calcul. Pondération par l'inverse du bruit attendu. Deux
    observateurs : « naif » (seul le bruit de 2 % est attendu) et « robuste » (10 % d'erreur de modèle attendue en
    plus, ordre de grandeur des résidus réels d'E016). Ajouté après un premier essai, avant le calcul complet : avec
    1,5° d'erreur de normale, les placebos du naïf donnent déjà de très gros gains
  - strates : paires de zones dont les deux zones ont au moins 80 % de points exposés au reflet (au moins 2 mesures
    à moins de 10° de la direction miroir, définition d'E007), et les autres. Seuil des placebos pris par strate.
    Ajouté pour la même raison : sous ce dôme, la moitié basse de la sphère ne voit jamais le reflet
  - seuil pris sur des placebos (deux zones de la même matière, mêmes positions, mêmes couleurs, mêmes défauts),
    au quantile 95 %, le plus haut des placebos des deux matières. Puissance : part des paires au-dessus
  - scénarios : rugosité de plastique (α de base 0,05, 0,15, 0,4, rapports 1,1 à 3), force du reflet (F0 0,04,
    rapports 1,1 à 3), acier contre un mélange acier-or (part d'or 0,05 à 1), diffus de Lambert contre Oren-Nayar
    (σ 0,1 à 0,5, proxy de S15 sans MERL). Zones de 1, 5, 20, 80 et 320 points (un point couvre 5,7 mm²)
- Métrique : puissance à 5 % de fausses séparations. Écart minimal = plus petit écart testé de puissance ≥ 0,9.
- Prédictions écrites avant le calcul : à 20 points, un rapport de rugosité de 1,5 est séparé dès α = 0,15
  (ordre de grandeur d'E010 : 1,5 à α = 0,2 avec la chaîne). Une seule vue sépare beaucoup moins (E010 : ARI de
  0,02 avec une vue). Le diffus d'Oren-Nayar contre Lambert ne sera pas séparé à 1 point.
- Sorties : `runs/E048/` (`resume.csv`, `ecart_minimal.json`, `brut.json`, `puissance_toutes.png`,
  `puissance_exposees.png`, `puissance_peu_exposees.png`). Non versionnées, à rejouer avec la commande.
- Commande, depuis ce dossier, 66 min sur 4 cœurs de processeur, sans GPU :
  `uv run python -m matseg.separabilite --repliques 8 --essais 40 --processus 4 --sortie runs/E048`.
  Lancée sous le numéro E045 avec `--sortie runs/E045` puis dossier renommé, code identique à `9d29da2` à l'en-tête
  et à la sortie par défaut près. Lancée dans un environnement sans PyTorch (NumPy, SciPy, Matplotlib, OpenEXR,
  trimesh, embreex), le module n'en a pas besoin. 8 répliques de nuisances × 40 placements par taille de zone,
  soit 320 paires de zones par case, dont 35 à 185 dans la strate exposée sous le dôme MARTINE.
  Test : `tests/test_separabilite.py` (modèle exact retrouvé, χ² par mesure entre 0,8 et 1,3, couleur sans effet).
- Résultats, mesurés en simulation :
  - **Couverture du reflet.** Part des points de la sphère exposés au reflet : 54 % sous le dôme MARTINE (toute la
    moitié haute, rien en dessous de l'équateur), 66 % avec les LED écartées, 4,8 % avec une seule vue. Avec une
    vue, les zones exposées de plus d'un point sont trop rares pour être testées (29 paires à 1 point).
  - **Le bruit de mesure ne limite pas.** Modèle exact (« ideal ») et zones exposées : tous les écarts testés sont
    séparés, même au point seul. Rugosité et force à un rapport de 1,1 (le pas de la grille, 1,099, est la limite
    de résolution), acier contre 5 % d'or. Seul le diffus d'Oren-Nayar contre Lambert ne l'est jamais
    (puissance 0,1 à 0,4).
  - **L'erreur de modèle limite.** Écart minimal à une puissance de 0,9, observateur naïf, zones exposées. « > »
    veut dire que le plus grand écart testé ne suffit pas (3 pour la rugosité et la force, 2,5 pour α = 0,4,
    or pur pour le métal).

    | Défauts | Points par zone | Rugosité α 0,05 | Rugosité α 0,15 | Rugosité α 0,4 | Force F0 | Acier vers or |
    |---|---:|---:|---:|---:|---:|---:|
    | réaliste (normales 1,5°) | 1 | > 3 | > 3 | > 2,5 | 3 | 1,0 |
    | réaliste | 20 | > 3 | 1,5 | > 2,5 | 2 | 0,4 |
    | réaliste | 80 | 3 | 1,2 | 1,2 | 1,25 | 0,4 |
    | réaliste | 320 | 1,5 | 1,2 | 1,1 | 1,1 | 0,1 |
    | hors famille | 20 | > 3 | 2 | > 2,5 | 2 | > 1 |
    | hors famille | 320 | 1,5 | 1,2 | 1,35 | 1,25 | 0,4 |
    | pessimiste (normales 5°) | 20 | > 3 | > 3 | > 2,5 | > 3 | > 1 |
    | pessimiste | 320 | 3 | 2 | 2 | > 3 | > 1 |
    | LED écartées, réaliste | 20 | > 3 | 1,5 | 2 | 2 | 0,4 |
    | LED écartées, réaliste | 320 | 1,5 | 1,2 | 1,1 | 1,1 | 0,1 |

    Puissance pour la rugosité α = 0,15 à un rapport de 2, zones de 20 points exposées : 0,97 en réaliste, 0,93 hors
    famille, 0,62 en pessimiste. Un point couvre 5,7 mm² sur cette sphère : 20 points font environ 110 mm².
  - **Zones non exposées.** Aucun écart n'y atteint 0,9, dans aucune configuration réaliste. Toutes strates
    mêlées, presque rien n'est séparé sous le dôme MARTINE, sauf à 320 points (rapport 2).
  - **Une vue contre 84.** Au point seul exposé, la puissance est presque la même : 0,59 contre 0,61 pour un rapport
    de rugosité de 1,5 à α = 0,15. Ce qui manque à une vue, c'est la couverture (4,8 % des points), pas
    l'information par point exposé.
  - **LED écartées.** Puissance par zone exposée presque inchangée, couverture plus grande (66 % contre 54 %).
    Toutes strates mêlées, la rugosité α = 0,15 passe d'un rapport 2 à 1,35 à 320 points.
  - **Observateur robuste.** Attendre 10 % d'erreur de modèle ne change presque rien, parfois un peu moins bien.
    L'erreur de modèle n'est pas un bruit qu'une pondération absorbe.
  - **Acier contre or.** Le reflet coloré se sépare sans défaut dès 5 % d'or, mais il faut 40 % d'or à 20 points en
    réaliste, et l'or pur ne suffit plus hors famille à 20 points.
- Conclusion (simulation seulement, borne pour cette famille de modèles) :
  - la limite vient de l'erreur de modèle, et d'abord des normales : passer de 1,5° à 5° coûte plus que de passer au
    lobe de Beckmann avec Fresnel et diffus rasant. Pour toute méthode de cette famille, y compris un encodeur
    entraîné sur ce simulateur, affiner les normales vaut plus qu'enrichir le modèle de reflet
  - réponse provisoire à Q15 pour ce dôme : sur des zones exposées de 20 points, un rapport de rugosité de 1,5 à
    α = 0,15, un rapport 2 sur la force du reflet, 40 % d'or dans un acier. Les reflets très nets (α = 0,05, élargis
    par le pixel) et les reflets larges (α = 0,4) demandent des zones 4 à 16 fois plus grandes. Au point seul,
    presque rien n'est séparable. La décision doit se prendre par zones, ce que font déjà E018 à E042
  - un point jamais exposé au reflet ne peut pas être séparé par son reflet, quelle que soit la méthode. Sous ce
    dôme, c'est la moitié basse d'une sphère. C'est cohérent avec E042 (diagnostic de la part exposée :
    36 % de la surface de `s04` jamais exposée au reflet) et avec la relecture d'E045 (erreurs aussi fréquentes
    aux points sûrs qu'aux points jamais exposés). Leur étiquette ne peut venir que de la propagation. Une
    carte de confiance doit les marquer (Q16 l'autorise)
  - le palier à une vue est un problème de couverture : un point exposé y vaut presque autant qu'avec 84 vues,
    mais 5 % seulement des points le sont. Il faudra mettre en commun par régions (S22)
  - P8 : la disposition des LED joue surtout par la part de surface exposée
  - S15 n'est pas tranchée. La forme du diffus (Oren-Nayar contre Lambert) n'est pas séparée, même sans défaut, par
    cet observateur, qui n'a pas Oren-Nayar dans son modèle. Deux matières mates de même couleur ne se distinguent
    donc probablement pas par la forme de leur diffus sous ce dôme. Le relief fin devra passer par le voisinage
    (S14). À vérifier sur MERL
- Limites : sphère convexe (ni ombres portées ni inter-réflexions), un seul objet et une densité (2 000 points),
  dôme et poses reconstruits avec deux suppositions (décalage entre anneaux, grille des poses), observateur qui
  connaît la famille de lobes et le nombre de matières (deux zones), seuil des placebos pris sur la vérité simulée
  (sur le réel, il faut des placebos tirés de l'objet, comme E030), grille de rugosité au pas de 1,099, pas de BRDF
  mesurées. Ce n'est pas une mesure sur MARTINE.
- Suite : relever l'erreur de normale réelle après affinement, pour situer MARTINE entre « réaliste » et
  « pessimiste ». Rejouer l'observateur sur la géométrie réelle d'un objet de MARTINE, avec la calibration des LED
  (le simulateur de `hors_famille` le fait déjà sur une table). Passer les BRDF MERL dès qu'elles sont téléchargées.

### E049. Données disponibles et couverture avant entraînement

- 2026-12-14, Codex pour Mathis, branche `exp/E049-couverture-entrainement` depuis `4257f12`.
- Question avant mesure. Combien de poses comportent plusieurs matériaux visibles sur le banc local ?
  Sur les tables réelles, quelle part des points a au moins une LED dans le cône de 10° de E018,
  par vue et en réunissant les vues ? Que reste-t-il avec le minimum de 30 mesures lointaines ?
  On attend zéro point satisfaisant les deux critères à une vue avec 30 LED.
- Diagnostic de disponibilité et de géométrie. Aucun apprentissage ni réglage de la chaîne.
- Commit `9d5ec3f`. Avec `MATERIALS_SEG_DATA` défini, `.venv/Scripts/python.exe outils/audit_apprentissage.py`.
  Sortie `runs/E049/bilan.json`. Dix scènes, 756 cartes de matière dont 413 avec au moins deux
  matériaux. Sur les trois tables réelles, médianes de couverture par vue de 2,02 à 17,15 % avant
  le filtre, zéro après. Les effectifs et les limites sont dans le [diagnostic](diagnostic-entrainement.md).
  Il faut une référence physique spécifique à une vue.

### E050. Sonde supervisée à une vue avant de réserver un GPU

- 2026-12-14, Codex pour Mathis, suite de E049. Peut-on distinguer deux plastiques gris
  (α = 0,07 et 0,30, F0 = 0,04) avec un petit réseau invariant à l'ordre des LED ?
  Comparer à l'ajustement des deux mêmes hypothèses avec diffus libre, puis changer GGX en Beckmann.
- Entraîner sur directions aléatoires. Tester sur les directions de chaque objet réel en simulant les
  deux matières aux mêmes points. Mesurer exactitude équilibrée, avec et sans exposition, et changements
  de décision si on inverse la clarté diffuse à bruit fixé. Hypothèse avant calcul, la généralisation
  hors du cône et la stabilité à la couleur limiteront l'intérêt du réseau. Aucun réglage sur le banc.
  Deux hypothèses connues, aucune estimation de K, donc aucun score de segmentation.
- Commit `ddea197`. Avec la même racine, `.venv/Scripts/python.exe -m matseg.sonde`.
  Sorties `runs/E050/bilan.json` et `sonde_{0,1,2}.pt`. Chaque vecteur du JSON commence par
  la référence analytique, puis les graines 0, 1, 2. Exactitude GGX de 65,07 % contre 66,67 %,
  changements à la recoloration de 21,75 % contre 11,21 %. Hausse près du reflet sous Beckmann,
  trop faible globalement pour justifier une montée en taille. [Détails et suite](diagnostic-entrainement.md).

### E051. Un voisinage aide-t-il à une vue sans suivre la clarté diffuse ?

- 2026-12-14, Codex pour Mathis, branche `exp/E051-encodeur-spatial` depuis `acd3ab9`.
  Avant calcul, garder les deux plastiques de E050 et comparer sur les mêmes mesures la référence
  physique de E050, une agrégation physique locale, une tête au point et une tête spatiale.
  Entraîner sur des surfaces procédurales en GGX avec et sans pénalité de recoloration.
  Trois graines. Aucune intensité de MARTINE ou du banc en apprentissage.
- Contrôle sur les voisinages d'une seule pose des tables réelles de lego, moka_pot et rock avec
  intensités simulées en GGX puis Beckmann. À chaque géométrie associer les deux classes au centre.
  Mesurer aussi les frontières et les îlots. Rejouer à albédo RVB changé seul, puis à bruit seul changé.
  Moyennes à poids égal par objet et graine. Garder les sorties séparées par famille.
- Critère pour préparer un pilote GPU, fixé avant résultats. Pour les deux familles, la tête spatiale
  avec pénalité doit dépasser la référence physique au point et la tête apprise au point, globalement
  et hors du cône de 10°, avec au plus autant de bascules à la recoloration que la référence au point.
  Rapporter aussi l'écart au témoin spatial simple, les effets de bord et le taux de bascule au bruit.
  Un succès permet seulement un pilote, pas une validation de segmentation sur photos.

- Commandes CPU avec la racine des données définie, depuis le dossier de la méthode.
  `.venv/Scripts/python.exe -m matseg.entrainer_local` à `45c3c8b` et
  `.venv/Scripts/python.exe -m matseg.evaluer_local` à `7c512be`. Sorties dans `runs/E051`.
  Trois graines à 600 pas de 48 zones, 16 à 36 LED. 96 centres par pose, poses 1, 5, …, 81.
  Sur 6 048 centres, 5 652 avec au moins six mesures. Critère non tenu. GGX hors cône 62,31 %
  contre 62,86 % en physique, bascules 8,98 % contre 7,15 %. Beckmann 8,26 % contre 5,52 %.
  La pénalité réduit les bascules (14,88 % en GGX sans pénalité). Ces chiffres sont ceux de la première
  exécution. À la relecture finale (`60fbddb`, voir E052 et `encodeur-spatial.md`), E051 donne GGX hors cône
  62,53 %, bascules 9,34 % et 13,83 % sans pénalité, et le critère reste non tenu. Un gain par LED tiré par zone
  reste confondu avec le diffus. Tester un gain partagé et réestimé à l'échelle de la vue.

### E052. Correction des gains avec plusieurs voisinages d'une même vue

- 2026-12-14, Codex pour Mathis, même branche. Hypothèse avant calcul, les écarts entre canaux
  annulent le reflet blanc et permettent de corriger les gains des LED à l'échelle de la pose.
  Tester sur les poses 2, 6, …, 82 avec de nouveaux tirages et un gain commun par LED par pose.
  Affecter les matières indépendamment par zone avant de les inverser. Recalculer les gains
  à chaque recoloration sans accès à la vérité. Entraîner sur des erreurs de gain résiduelles plus faibles.
- Même critère que E051 sur mesures corrigées pour toutes les méthodes. Ajouter un témoin physique
  sans correction. Les cas gris extrêmes, peinture, îlot et normales dégradées restent des diagnostics.
  Conserver séparément le verdict de E051.

- Première exécution à `b4a3ce7` puis `de8305a`, sorties `runs/E052`. Critère tenu sur simulation
  (86,79 % GGX et 76,45 % Beckmann). Le contrôle unitaire sans bruit ni défaut de géométrie
  a ensuite révélé une sensibilité numérique sur les lobes d'énergie presque nulle.
  Nouvelle exécution des deux essais avec projection en double et plancher au niveau du bruit noir.
  Garder les mêmes critères et tirages, ajouter un témoin analytique avec la même projection
  et un passage du réseau sur les mesures non corrigées. Il s'agit d'une vérification sur les mêmes données.
- Relecture finale à `60fbddb`, commandes de la section « Reproduction CPU » de
  [la note](encodeur-spatial.md), avec `.venv/Scripts/python.exe`. E051 échoue encore
  (GGX hors cône 62,53 %, bascules 9,34 %). E052 tient le critère sur 5 698 centres.
  GGX et Beckmann, exactitude de 86,75 et 76,46 %, bascules de 6,13 et 6,68 %.
  Le témoin à projection identique atteint 85,97 et 74,89 %. Le changement de gris extrême
  fait basculer 19,07 % des prédictions spatiales. Conserver les deux têtes et les six poids.

### E053. Pilote de calcul sur Vulcan, préparation sans soumission

- 2026-12-14, Codex pour Mathis, branche de E051. Si E052 est confirmé, peut-on reproduire les deux
  têtes sur GPU et mesurer le débit, la mémoire et l'effet d'un lot plus grand, à budget limité ?
  Préparer une seule tâche, indépendante des données, avec contrôle de parité avant entraînement,
  puis trois graines avec et sans pénalité. Aucun job soumis dans cette séance.
  Comparer ensuite les six poids en local avec le même évaluateur, sur des poses encore réservées.
- Code `e18df43`. `.venv/Scripts/python.exe -m matseg.pilote_local --essai-cpu --sortie runs/E053/verification`.
  Les six modèles de trois pas ont été relus. Validation syntaxique de `outils/pilote_e053.slurm`
  avec `bash -n`. Le pilote utilise uniquement PyTorch. Version CUDA, roues, ressources et
  soumission à vérifier sur Vulcan. Protocole dans [la note](encodeur-spatial.md).

### E054. Matériaux continus et tirages indépendants

- 2026-12-14, Codex pour Mathis, branche `exp/E054-E056-segmentation-ouverte` depuis `f67a72e`.
  Avant calcul. Peut-on produire des observations appariées avec rugosité continue, force et teinte
  spéculaire, albédo diffus et dispositif indépendants ? Contrôler les changements d'albédo à paramètres
  fixés et la distinction des métaux. Aucun rendu du banc pour entraîner.
- `a99db83`, simulateur dans `matseg/materiaux_continus.py`. Contrôles dans `tests/test_ouverte.py`
  à `d21d221`, `.venv/Scripts/python.exe -m pytest -q tests/test_ouverte.py`, 9 tests passés.
  Les deux teintes métalliques se distinguent au rendu et la projection annule un changement du
  diffus idéal sur les mesures communes. Reste à vérifier les matériaux hétérogènes.
- Sorties : aucune, vérification par tests unitaires seulement. Le simulateur sert à E055. Les matériaux
  hétérogènes restent à vérifier, aucune fiche ne reprend ce point à ce jour.

### E055. Signature apprise sans classes fixes

- Même séance. Apprendre une représentation de dimension 128. Comparer les distances intra et
  intermatériaux sur de nouveaux tirages, avec variation de couleur et d'éclairage. Préparer une
  variante de plus grande capacité sur Vulcan. Vérifier la reprise après interruption sur CPU.
- `a99db83`, `.venv/Scripts/python.exe -u -m matseg.apprendre`, `runs/E055/local`, 30,3 s pour 1 800
  pas, 172 800 paires générées. Pas 1 800 retenu. Test indépendant de 1 024 paires au cours de E056,
  partenaire correct devant un autre tiré au hasard dans 93,75 % des cas GGX et 88,67 % des cas Beckmann.
  Reprise à l'identique sur CPU, essai de sept pas interrompu au troisième. Le calcul à 14,3 M
  ou 85,2 M de paramètres : le calcul à 14,3 M a été fait ensuite (voir la puce suivante). Celui à 85,2 M
  reste à lancer, voir le [guide](segmentation-ouverte.md).
- 2026-12-14, Mathis sur Vulcan, `sbatch outils/entrainer_e055.slurm moyen`.
  Les empreintes SHA-256 de `apprendre.py`, `metrique.py` et `materiaux_continus.py`
  correspondent à `0cc29fb` en fins de lignes LF. Journal et checkpoints chargés dans
  `runs/E055/moyen-g55`, 14 255 621 paramètres. 100 000 pas de 256 paires, graine 55,
  BF16, 4 334 s, 5 907 paires/s. Meilleure marge de 0,6910 au pas 89 000.
  [Analyse du transfert de ces poids](segmentation-ouverte.md#transformer-moyen-entraîné-sur-vulcan).

### E056. Combien de groupes sans lire la vérité ?

- Même séance. Produire une partition complète en 3D sans K fourni, y compris si un seul matériau
  est présent. Distinguer estimation du nombre, erreurs de frontières et couverture. Geler les sorties
  avant la notation sur les dix scènes locales du banc Blender à 6 000 points et les tables réelles
  disponibles. Rapporter mIoU appariée, ARI, K et résultat du groupe unique. Le banc déjà connu
  du projet est un contrôle de développement. Tester aussi des matériaux et partitions inédits sur
  géométrie simulée, la recoloration et les régions disjointes.
- `c879baa`, tables hors dépôt avec `.venv/Scripts/python.exe -c "from matseg import banc_cluster as b; [b.table(p.name,6000) for p in sorted((b.racine()/b.JEU).glob('s[0-9]*'))]"`.
  Les paramètres du plateau servent au masque d'ombre. Puis `78d2aab`,
  `.venv/Scripts/python.exe -u -m matseg.partition_ouverte --banc` et `18f1832`,
  `.venv/Scripts/python.exe -m matseg.noter_ouverte`. Sorties `runs/E056/predictions`.
  Dix scènes, mIoU 0,882, ARI 0,830, K exact 9/10. Sur les six multimatériaux, mIoU 0,803
  et ARI 0,717. Les cinq cylindres contrôlés donnent les nombres 1 à 5 dans les deux colorations,
  mais chaque point a sa propre géométrie de prise de vue. Cafetière en un seul groupe.

### E056b. Contrôle physique d'une proposition à un seul groupe

- Après lecture de E056, le réseau donne une seule matière sur la cafetière. Avant calcul, tester
  la même règle sur tous les objets. Si les signatures proposent un seul groupe avec toutes les
  poses, laisser E037 vérifier les pics et reprendre sa partition si elle sépare. Conserver les
  deux résultats et indiquer la méthode qui a décidé. Ce sera un contrôle de développement, la
  cafetière a motivé le changement. Aucun nom d'objet ou score ne doit entrer dans la décision.
- `51097f2`, `.venv/Scripts/python.exe -u -m matseg.partition_ouverte --banc --controle-pics` puis
  `.venv/Scripts/python.exe -m matseg.noter_ouverte --predictions runs/E056/hybride`.
  Seule la cafetière change, deux groupes et mIoU 0,706 contre 0,439. Comparaison graphique
  à `43dc4fd` après E056c, `.venv/Scripts/python.exe -m matseg.planche_ouverte`,
  `runs/E056/comparaison.png`. L'apport sur le réel vient des pics.

### E056c. Objet inédit et contrôle de la cohérence des poses

- Les cylindres E056 tirent les directions indépendamment en chaque point. Avant calcul, évaluer
  les mêmes poids et seuils sans ajustement sur un ellipsoïde inédit, quatre finitions dont un
  métal, couches disjointes et peinture transverse. Même jeu de caméras et de LED pour toute
  la surface. Comparer à une recoloration, à poses fixées et bruit fixé. Écrire les prédictions
  avant la notation. Conserver même les erreurs.
- `8a9afbb`, `.venv/Scripts/python.exe -m matseg.objet_inedit`, `runs/E056/inedit`.
  6 000 points, 48 vues, 20 LED. Quatre groupes retrouvés dans les deux cas, mIoU 0,989 et
  0,988, ARI entre partitions 0,995. Cas favorable avec 5 597 points exposés.

### E056d. Contrôle de densité sur la cafetière

- E056b reprend E037 à 6 000 points. Avant calcul, vérifier si le même choix se produit
  à 20 000, sans changer les seuils et en gardant la soupape hors des points notés.
- `954493d`, `.venv/Scripts/python.exe -u -m matseg.partition_ouverte "$MATERIALS_SEG_DATA/derived/mesures/moka_pot_d8_50000" --points 20000 --controle-pics --sortie runs/E056/densite`
  (sous PowerShell : `"$env:MATERIALS_SEG_DATA/derived/mesures/moka_pot_d8_50000"`)
  puis `.venv/Scripts/python.exe -c "from matseg.noter_ouverte import noter,Path; noter(Path('runs/E056/densite'))"`.
  E037 à nouveau retenue, deux groupes, mIoU 0,839 et ARI 0,780 sur 19 296 points annotés.

### E056e. Transfert du Transformer moyen

- 2026-12-14, reprise des contrôles E056, E056b et E056d avec le meilleur checkpoint de Vulcan.
  Après le constat d'un groupe unique sur la cafetière à 6 000 points, vérifier sur les signatures
  déjà exportées si les points exposés du métal et du plastique présentent des similarités différentes.
  Réserver les annotations à l'analyse après prédiction. Aucun ajustement des seuils sur cet objet.
- Code `0cc29fb`, poids `runs/E055/moyen-g55/meilleur.pt`. Depuis le dossier de la méthode,
  `.venv/Scripts/python.exe -u -m matseg.partition_ouverte <tables> --poids <poids> --points <n> --sortie <dossier>`
  puis `.venv/Scripts/python.exe -u -m matseg.noter_ouverte --predictions <dossier> --poids <poids>`.
  Répéter avec `--controle-pics` sur la prédiction, dans un autre dossier. Le [lanceur](outils/evaluer_e056.ps1)
  reprend les arguments des quatre calculs et la sélection des dix tables Blender et de la cafetière.
  Calcul de la similarité moyenne entre groupes sur les points annotés, produit scalaire des
  signatures moyennes. Pour un groupe de n signatures unitaires, retirer les n termes diagonaux
  du carré de la norme de la somme des signatures et diviser par n(n−1).
  [Scores et diagnostic](segmentation-ouverte.md#transformer-moyen-entraîné-sur-vulcan).
- À 6 000 points, le moyen retrouve K sur 9 scènes Blender sur 10, dont 6 sur 6
  multimatériaux. mIoU moyenne de 0,856 sur dix scènes et 0,823 sur les six.
  Sur la cafetière, le moyen seul donne un groupe aux deux densités. E037 retrouve les
  deux groupes de la référence avec les mêmes étiquettes qu'en E056b et E056d.
  La plus grande capacité n'a pas suffi pour le transfert aux photos.

### E057. Le banc et les objets réels lus depuis le dépôt Hugging Face donnent-ils les mêmes prédictions ?

- Question avant calcul. Une fois les données lues par le paquet `donnees`, une racine vide doit se remplir depuis
  le dépôt et donner exactement les prédictions d'une copie locale. Sur `moka_pot`, les prédictions ne doivent pas
  changer, seuls les scores changent avec les labels relus. Claude à la demande de xelema, branche `feat/donnees-hf`.
- Banc : `s03_croisement`, méthodes `e016_6000` et `e037_angles_6000`, une fois dans une racine vide
  (`MATERIALS_SEG_DATA=D:/materials-seg-e057`), une fois sur la copie locale (`D:/materials-seg-data`). Critère :
  étiquettes identiques point par point et mêmes scores. Sorties dans `runs/E057/`.
- Objet réel : `uv run python -m matseg.reel moka_pot_d8 --methodes e016_6000` sur la copie locale, tables d'E029.
  Critère : étiquettes identiques à `runs/E029_reel/moka_pot_d8/e016_6000.npy` du dossier principal, nouveaux
  scores contre les labels relus.

- Calcul au commit `715232e`. Commandes, depuis ce dossier :

  ```
  MATERIALS_SEG_DATA=D:/materials-seg-e057 uv run python -m matseg.banc_cluster s03_croisement --methodes e016_6000 e037_angles_6000 --sortie runs/E057/banc_hf
  MATERIALS_SEG_DATA=D:/materials-seg-data uv run python -m matseg.banc_cluster s03_croisement --methodes e016_6000 e037_angles_6000 --sortie runs/E057/banc_local
  MATERIALS_SEG_DATA=D:/materials-seg-data uv run python -m matseg.reel moka_pot_d8 --methodes e016_6000
  ```

- Banc. La racine vide a reçu `synthetic/commun.tar`, `s03_croisement/d8.tar` et `verite.tar` du dépôt (commit
  `36c5aa9`, noté dans `scores.json`), puis a construit la table en 91 s. Étiquettes, vérité et scores identiques
  à ceux de la copie locale pour les deux méthodes. `e016_6000` donne aussi les étiquettes d'E026 point par point
  (mIoU 0,6638, ARI 0,4538). `e037_angles_6000` : mIoU 0,3849, 2 groupes pour 3 matières.
- Cafetière. Étiquettes identiques à E029. Les scores changent avec la vérité :

  | Vérité | Matières | Points notés | ARI | mIoU | IoU par matière |
  |---|---:|---:|---:|---:|---|
  | Annotation géométrique (E029) | 2 | 5 795 | 0,1918 | 0,5014 | 0,71 / 0,29 |
  | Labels relus, version 1 | 3 | 6 000 | 0,1872 | 0,3314 | 0,71 / 0,28 / 0 (laiton) |

  Sur les 5 795 points où l'annotation géométrique a un avis, elle s'accorde avec les labels relus à 97,8 %. La
  soupape en laiton compte 17 points sur 6 000. `e016` ne la sépare pas, d'où une IoU nulle qui tire la mIoU vers
  le bas. La provenance de `moka_pot` est vide : ses données étaient sur le disque avant le paquet, sans marqueur.
- Conclusion : lire les données depuis le dépôt ne change aucune prédiction. Les scores de la cafetière dans `reel`
  ne sont plus comparables à ceux d'E029, à cause de la troisième matière. Les autres méthodes d'E029 restent à
  renoter sur la cafetière.

### E058. Toutes les méthodes d'E029 renotées contre les labels relus, et `sneakers` comme cas réel

- Questions avant calcul. Sur `moka_pot`, que deviennent les scores d'E029 contre les labels relus en 3 matières
  (aluminium, plastique noir, laiton) ? L'ordre des méthodes change-t-il ? Sur `sneakers` (16 matières actives,
  surtout blanches), une méthode de la branche sépare-t-elle quelque chose ?
- Claude à la demande de xelema, branche `exp/E058-labels-relus` partie de `methode/ajustement-physique`
  (`09f8ddf`), le 2026-12-14.
- Données : tables d'E029 sur le disque de xelema (`moka_pot_d8_50000`, `sneakers_d4_50000`). Labels version 1
  publiés sous l'étiquette `labels-v3` du dépôt Hugging Face (`MATSEG_HF_REVISION=labels-v3`), déjà sur le disque,
  donc sans téléchargement : la provenance des `scores.json` est vide. Mêmes tirages et densités qu'E029.
- Code. `matseg.verites_moka` (nouveau) renote les étiquettes déjà écrites par `reel` contre trois vérités, sur les
  mêmes points : `geometrique` (`annoter_moka`, 2 matières), `labels_2` (labels relus, laiton sans avis, comme la
  soupape dans l'annotation géométrique) et `labels_3`. `reel` reçoit le cas `sneakers_d4`.
- Commandes, depuis ce dossier, avec `MATERIALS_SEG_DATA=D:/materials-seg-data MATSEG_HF_REVISION=labels-v3` :

  ```
  uv run python -m matseg.reel moka_pot_d8          # au commit 09f8ddf, toutes les méthodes
  uv run python -m matseg.verites_moka              # au commit 8a718a9, runs/E029_reel/moka_pot_d8/verites.json
  uv run python -m matseg.reel sneakers_d4          # au commit 8a718a9
  ```

  Journaux dans `runs/E058/`. Le code de `reel` qui touche `moka_pot` est le même aux deux commits.
- Contrôle. Les étiquettes de la cafetière sont identiques point par point à celles d'E029 dans le dossier
  principal pour les 9 méthodes qui y sont (E016 à E031). Contre l'annotation géométrique, les 16 méthodes redonnent
  exactement leurs chiffres d'E029 et des fiches suivantes (E037 : 0,7062). Les prédictions ne changent pas.
- Accord des vérités : l'annotation géométrique et `labels_2` s'accordent sur 97,8 % des points communs (5 795 à
  6 000 points, 19 296 à 20 000). Le laiton compte 17 points sur 6 000 et 54 sur 20 000. Les labels donnent un avis
  sur 6 000 points sur 6 000, contre 5 795 pour l'annotation géométrique.
- Résultats sur `moka_pot`, mIoU (ARI) :

  | Méthode | Points | Géométrique, 2 (E029) | `labels_2` | `labels_3` | Groupes | IoU du laiton |
  |---|---:|---:|---:|---:|---:|---:|
  | E020 F (`e020_modes`) | 20 000 | 0,7841 (0,690) | 0,8177 (0,745) | 0,5442 (0,733) | 2 | 0 |
  | E020 P (`e020_melange`) | 20 000 | 0,7821 (0,688) | 0,8128 (0,738) | 0,5409 (0,726) | 2 | 0 |
  | E018 | 20 000 | 0,7445 (0,635) | 0,7500 (0,645) | 0,4991 (0,633) | 2 | 0 |
  | E037 | 6 000 | 0,7062 (0,571) | 0,7174 (0,592) | 0,4773 (0,580) | 2 | 0 |
  | E031 | 6 000 | 0,6411 (0,429) | 0,6508 (0,449) | 0,4330 (0,443) | 2 | 0 |
  | E024 | 6 000 | 0,5861 (0,330) | 0,5941 (0,347) | 0,3952 (0,342) | 2 | 0 |
  | E016 | 6 000 | 0,5014 (0,192) | 0,4982 (0,190) | 0,3314 (0,187) | 2 | 0 |
  | E023 | 6 000 | 0,4234 (0,080) | 0,4339 (0,089) | 0,2959 (0,091) | 3 | 0,021 |
  | E033 régions | 6 000 | 0,4149 (0,096) | 0,4090 (0,090) | 0,2722 (0,089) | 3 | 0 |
  | E035 régions | 6 000 | 0,4140 (0,093) | 0,4086 (0,087) | 0,2720 (0,086) | 4 | 0 |
  | E030 | 6 000 | 0,3893 (0,046) | 0,3974 (0,056) | 0,2644 (0,056) | 2 | 0 |
  | E034 régions | 6 000 | 0,3886 (0,075) | 0,3846 (0,070) | 0,2560 (0,070) | 3 | 0 |
  | E035 lobes | 6 000 | 0,3687 (0,035) | 0,3821 (0,038) | 0,2637 (0,041) | 5 | 0,027 |
  | E034 lobes | 6 000 | 0,3432 (0,032) | 0,3540 (0,034) | 0,2409 (0,035) | 5 | 0,015 |
  | E033 lobes | 6 000 | 0,3376 (0,024) | 0,3411 (0,025) | 0,2348 (0,026) | 6 | 0,022 |
  | E027 | 6 000 | 0,2507 (−0,044) | 0,2572 (−0,043) | 0,1748 (−0,044) | 5 | 0,011 |

- Lecture sur `moka_pot` :
  - les labels relus ne changent pas l'ordre des six premières méthodes, quelle que soit la vérité. E020 F reste
    en tête. Contre `labels_2`, la mIoU bouge d'au plus 0,034 (E020 F), et l'ARI suit
  - aucune méthode n'isole le laiton. Les plus fortes IoU du laiton (0,027 au mieux) viennent de méthodes qui
    coupent la cafetière en 3 à 6 groupes, pas d'une vraie séparation. Contre `labels_3`, toute méthode à 2 groupes
    est donc plafonnée à 2/3 de mIoU, et les écarts entre méthodes se tassent
  - l'ARI change peu d'une vérité à l'autre : le laiton pèse 0,3 % des points
- Résultats sur `sneakers_d4`, 16 matières actives sur 18 noms (les indices 5 et 11 sont inactifs, voir la fiche des
  labels). « Tout en un groupe » vaut 0,0135 de mIoU, la plus grande matière (maille avant) faisant 22 % des points.

  | Méthode | Points | Groupes | mIoU | ARI | Plus grand groupe |
  |---|---:|---:|---:|---:|---:|
  | E016 | 6 000 | 2 | 0,0486 | 0,060 | 76 % |
  | E031 | 6 000 | 3 | 0,0481 | 0,080 | 48 % |
  | E034 lobes | 6 000 | 2 | 0,0388 | 0,007 | 90 % |
  | E035 lobes | 6 000 | 2 | 0,0383 | 0,005 | 91 % |
  | E027 | 6 000 | 2 | 0,0296 | 0,024 | 89 % |
  | E035 régions | 6 000 | 2 | 0,0260 | 0,064 | 56 % |
  | E020 P | 20 000 | 2 | 0,0233 | 0,011 | 92 % |
  | E018, E020 F, E023, E024, E030, E033 lobes et régions, E034 régions, E037 | 6 000 ou 20 000 | 1 | 0,0135 | 0 | 100 % |

- Lecture sur `sneakers` :
  - les méthodes par les pics (E018, E020 F, E023, E024, E037) trouvent un seul matériau. Les matières de la
    chaussure sont mates, sans pic de reflet net, et les pics ne voient pas le relief fin
  - le groupe à part d'E016 est surtout la doublure (871 de ses 1 460 points), à l'intérieur de la chaussure.
    Explication probable, non vérifiée : l'éclairage y est faible et rasant, et c'est lui qui est séparé, pas la
    matière. E031 isole aussi la doublure et coupe le reste en deux groupes mêlés
  - aucune méthode de la branche ne sépare les matières de `sneakers`. Ce cas mesure le relief fin, qu'aucune
    méthode actuelle ne cherche (`PROJET.md`, définition d'un matériau)
- Conclusion. Les labels relus confirment E029 sur la cafetière : mêmes prédictions, même ordre, E020 F en tête.
  Le laiton n'est séparé par aucune méthode. `sneakers` est un échec complet de toutes les méthodes, attendu
  puisqu'aucune ne lit le relief fin. Suite : décider de la vérité des autres scripts de la cafetière (Q19), et
  traiter le relief fin avant de juger une méthode sur `sneakers`.

### E059. La couverture du reflet crée-t-elle une matière artificielle ?

- 2026-12-15, Codex pour Mathis, branche `exp/E059-couverture-reflet`. Protocole avant mesure.
  Reprendre les poids E055 moyen et les seuils E056e sans réentraînement. Sur la sphère
  brillante uniforme, croiser les deux groupes avec le nombre de mesures à 5° et à 10°.
  Pour les mêmes points, enlever des mesures à 5° ou moins et comparer au retrait du même
  nombre par pose entre 5° et 22°. Garder les mêmes poses et la même estimation du diffus,
  sinon exclure la pose de l'intervention. Comparer les distances cosinus à la signature
  initiale et le rapprochement du groupe le moins couvert, sur les points touchés.
  Répéter sur la sphère mate comme témoin. Une association spatiale seule ne suffit pas.
- Essai hors chaîne. Réserver la découverte des centres aux appuis avec au moins une mesure
  à 5° ou moins, sans changer l'attribution aux points ni les signatures. Si moins de cinq
  appuis de ce type, revenir à E056. Comparer à E056 et à un tirage aléatoire du même nombre
  d'appuis (graines 0 à 9). Vérifier que la sphère reste entière sans perdre de matière sur les
  six scènes multiples. Donner K, mIoU et ARI, y compris les reculs. Évaluer aussi la rugosité
  variable et le bol, encore jamais passés dans E056, et la cafetière à 6 000 et 20 000 points.
  Conserver séparément les prédictions avant notation. Aucun changement de la chaîne E016.
- Renoter également les sorties archivées avec et sans pics sur la cafetière selon Q19
  (`labels_2`, `labels_3` et rappel géométrique). Les deux nouvelles scènes et les labels
  viennent du dépôt de données du groupe, révision demandée `labels-v3`.

- Commandes PowerShell, avec `MATERIALS_SEG_DATA` à la racine des données et
  `MATSEG_HF_REVISION=labels-v3`. Tables et prédictions supplémentaires à `0cfed5e`,
  puis diagnostic à `6796355`. Les autres prédictions sont les archives E056e.

  ```powershell
  .venv\Scripts\python.exe -u -c "from matseg import banc_cluster as b; [print(b.table(n,6000)[1]) for n in ('s06b_rugosite_variable','s07_bol')]"
  .venv\Scripts\python.exe -u -m matseg.partition_ouverte "$env:MATERIALS_SEG_DATA/derived/mesures/synthetic-cluster/s06b_rugosite_variable_d8_6000" "$env:MATERIALS_SEG_DATA/derived/mesures/synthetic-cluster/s07_bol_d8_6000" --poids runs/E055/moyen-g55/meilleur.pt --sortie runs/E059/complement
  $env:OPENBLAS_NUM_THREADS="1"
  .venv\Scripts\python.exe -u -m matseg.couverture_ouverte predire
  .venv\Scripts\python.exe -u -m matseg.couverture_ouverte noter
  ```

- Sorties dans `runs/E059/partitions`. Toutes les partitions de départ sont reproduites à
  l'identique, étiquettes comprises. Sur 2 690 points brillants, retirer 22 477 mesures proches donne une distance
  cosinus moyenne de 0,726 contre 0,00097 pour le témoin. 77 mesures proches restent en place.
  Sur la sphère mate, 2 697 points, distances de 0,029 et 0,000010. Sur les douze scènes,
  10 comptes exacts, mIoU de 0,8216 et ARI de 0,7037. La recherche à 5° conserve les deux
  faux groupes de la sphère et les trois groupes du bol, mIoU moyenne de 0,8212. Aucun des
  dix tirages témoins ne corrige le compte de la sphère. Sur la cafetière, la restriction
  à 5° crée deux groupes mais l'ARI reste sous 0,04 aux deux densités avec `labels_2`.
  Le contrôle E037 atteint 0,7174 et 0,8551 en mIoU. Le choix à 5° est écarté.
- Poids du Transformer moyen, SHA-256 `f93cf12bcba3cd9f144255f7876ce02fb67f3a5f2a3da9405e0b82c33c4e4ce7`.
  Le [rapport](segmentation-ouverte.md#couverture-du-reflet-e059) détaille les scores avec
  la référence géométrique et les labels relus. Pour le rapprochement des signatures, le centre
  est calculé sur les appuis sans mesure à 5° indépendamment du groupe prédit.

### E059b. La première bande du profil suffit-elle pour découvrir les centres ?

- Après E059, 935 appuis du premier groupe de la sphère ont une mesure dans la première
  bande (jusqu'à 1,5°), aucun des 498 appuis du second. Essai exploratoire choisi sur cet
  échec. Même protocole de recherche des centres et mêmes dix témoins, en ne changeant
  que la bande admissible. Vérifier les douze scènes et les deux densités sur la cafetière.
  Un meilleur compte ne justifie pas à lui seul la variante.
- Contrôle E032 de la référence et des deux variantes, sur les géométries `rock_d8` et
  `lego_d8` à 6 000 points. Une et deux matières, peintures A, B et gris. Même simulation
  hors famille et même graine que E032. Relever les ARI entre peintures et contre la matière.
  Ces objets servent ici de géométries, aucune conclusion sur leurs matières réelles.
  Ne retenir aucune variante qui fragmente une matière ou échoue au contrôle de couleur.

- `e9242ea`, même environnement que E059, sorties `runs/E059/premiere` et `runs/E059/couleur`.

  ```powershell
  .venv\Scripts\python.exe -u -m matseg.couverture_ouverte predire --premiere
  .venv\Scripts\python.exe -u -m matseg.couverture_ouverte noter --premiere
  .venv\Scripts\python.exe -u -m matseg.couverture_ouverte couleur
  ```

- La première bande corrige la sphère, mais fait disparaître la bande fine et deux groupes
  de la scène à cinq finitions. Ces deux pertes sont absentes des dix témoins de même taille.
  mIoU de 0,8009, ARI de 0,7032. Le bol a deux groupes mais un ARI de −0,0034.
- Contrôle E032. Les trois variantes gardent une seule matière sur les deux formes et
  tiennent le contrôle à deux matières sur `rock`. Elles échouent à deux matières sur `lego`.
  L'ARI entre peintures A et B vaut 0,8385 pour E056, 0,8363 à 5° et 0,7767 à 1,5°.
  Aucune variante retenue. Comparer à centres fixes en S27.

### E059c. Les mesures marquées saturées expliquent-elles les pertes à 1,5° ?

- Après E059b, vérifier sur le banc uniquement si les matières perdues manquent de mesures
  à 1,5° ou si le masque de saturation les écarte. Compter les appuis par matière après
  prédiction. Parmi les appuis E056, permettre aussi aux points ayant une observation à
  1,5° avec le seul drapeau de saturation de proposer un centre. Garder les autres critères
  de validité par pose. Ne jamais donner l'intensité saturée au réseau. Même répartition
  des votes. Vérifier les douze scènes, y compris les échecs. Diagnostic uniquement, car
  un masque de saturation peut dépendre de l'albédo. Les drapeaux E032 proviennent des
  photos avant recoloration et ne permettent pas de vérifier cet effet.
- `c4984ca`, mêmes tables et signatures que E059, même environnement.
  `.venv\Scripts\python.exe -u -m matseg.saturation_ouverte predire` puis
  `.venv\Scripts\python.exe -u -m matseg.saturation_ouverte noter`.
  Sorties dans `runs/E059/saturation`. La saturation explique l'absence de candidats à 1,5°
  pour les deux métaux. En les réadmettant, la scène à cinq finitions retrouve ses cinq
  groupes, mais la sphère brillante se divise et la bande reste perdue. K exact sur 10/12,
  mIoU de 0,8040 et ARI de 0,6506. Distinguer à l'avenir la couverture géométrique des
  mesures exploitables. Garder les intensités saturées hors du profil.

### E060. S27, séparer l'effet des signatures de celui des centres

- 2026-12-15, Codex pour Mathis, branche `exp/E060-signatures-centres` depuis `f91e33a`.
  Les données et références E057 et E058 sont disponibles. La question restante porte sur
  les erreurs de segmentation. Utiliser le Transformer moyen E055 à poids fixes et E056.
- Avant calcul, refaire E032 sur les géométries de `lego_d8` et `rock_d8` (6 000 points)
  avec une et deux matières, peintures A, B, gris, et témoin de bruit A2 d'E036. Vérifier les
  partitions archivées E059b. Conserver les signatures pour éviter de répéter l'inférence.
  Croiser chaque observation avec les centres estimés séparément sur chacune. Aucune
  vérité dans ce croisement. Les centres du gris servent au diagnostic uniquement.
- Comparer les ARI A/B à centres libres, à centres gris fixés et en ne changeant que les
  centres sur les signatures grises. Mesurer aussi les changements A/B à centres A et B
  fixes, sur appuis et hors appuis. Comparer aux signatures brutes et au contrôle de bruit.
  Noter séparément la justesse contre la matière. Les effets peuvent interagir.
- Réserver pour la suite, avant toute modification, les séparations transverse et courbe
  des deux géométries et la géométrie de `moka_pot_d8` avec ces deux séparations simulées.
  Aucun de ces six cas ne sert au choix des paramètres. Les douze rendus et la cafetière
  réelle sont des contrôles de développement déjà vus.

- Commandes et résultats E060. Environnement de E059 avec `OPENBLAS_NUM_THREADS=1`.
  `5cbe6e1`, `.venv\Scripts\python.exe -u -m matseg.acquisitions_s27 developpement`.
  `43c9eec`, même commande avec `reserve` pour préparer les entrées réservées. Les prédictions
  réservées attendent le gel de la correction. `413949e`, `.venv\Scripts\python.exe -m matseg.diagnostic_s27`
  et `.venv\Scripts\python.exe -m matseg.profils_modes`. Poids E055 moyen de E059.
  Sorties dans `runs/E060/signatures`, `croisement` et `modes.json`.
- E060. Les douze prédictions d'E059b sont reproduites exactement. À deux matières sur
  `lego`, désaccords A/B après permutation sur 6 000 points, 428 en recalculant tout,
  477 aux centres gris figés (268 sur les appuis, 209 ailleurs), 438 aux centres A et
  418 aux centres B. Sur observations grises constantes, échanger les centres A et B en
  change 100. Le bruit seul en change 141. Sur `rock`, 58, 56, 56, 58, 3 et 20 dans le même
  ordre. Les effets ne s'additionnent pas. Sur les points vus de `lego`, l'ARI A/B des
  signatures brutes affectées aux centres gris vaut 0,715. Avec voisinage et propagation
  sur tous les points, il vaut 0,831. Ces résultats ne séparent pas le prétraitement du réseau.

### E060b. Un mode est-il associé au manque de mesures proches ?

- Après le premier croisement, le troisième groupe sur `lego` semble avoir moins de mesures
  proches. Sur les exemples de développement E060 et E056, examiner les effectifs par mode,
  la part des appuis dans les trois premières bandes, les contrastes entre centres et les
  sorties de la tête auxiliaire du Transformer. Les paramètres prédits n'ont pas de calibration
  garantie sur ces données. Ne pas utiliser les étiquettes de matière pour ce diagnostic.
- Commande et commit dans E060. Sur `lego` en A, seuls 2 des 278 appuis du troisième mode atteignent la première
  bande contre 280 sur 2 768 pour les deux autres ensemble. Ce mode est proche des deux
  autres (cosinus de 0,58). Le faux mode de la sphère a 0 sur 498 et un cosinus de 0,51.
  Les deux modes sans première bande de la scène à cinq finitions sont en revanche éloignés
  des autres (cosinus maximal de 0,18). La tête auxiliaire estime des F0 médians de 0,47
  et 0,48 pour eux, et même 1,40 pour un mode du bol. Ne pas traiter ces valeurs comme
  une mesure physique. Les contrôles de développement motivent E061.

### E061. Vérifier la couverture des modes après leur découverte

- Hypothèse avant calcul. Un mode proche d'un autre, mais presque sans observation dans
  la première bande, peut provenir d'une finition mal observée. Estimer les centres sur
  tous les appuis E056 pour garder les petites régions, puis écarter un mode uniquement
  si son taux de mesures dans la première bande par appui est inférieur au quart du taux
  global et si son cosinus avec un mode suffisamment couvert atteint 0,50. Ces paramètres
  sont exploratoires et informés par E060b. Vérifier la sensibilité à 0,40 et 0,60.
- Comparer E056, le retrait seul et le retrait suivi d'une nouvelle interpolation depuis
  les appuis des modes conservés. Comparer aussi un vote spatial des appuis les plus
  confiants. K entièrement estimé. Aucune couleur, annotation ni identité d'objet dans la
  décision. Comparer les douze scènes, E032 avec A2 et les deux densités sur la cafetière.
  Figer une seule variante avant de noter les six cas réservés. Évaluer aussi `sneakers`
  en d4 avec les labels relus, comme test de transfert du Transformer sur un second objet.
  Distinguer une stabilité artificielle par fusion des matières d'une meilleure segmentation.

- `0301c38`, `.venv\Scripts\python.exe -u -m matseg.evaluer_modes predire developpement` puis
  même commande avec `noter` à la place de `predire`. Sorties dans `runs/E061/developpement`.
  L'interpolation corrige la sphère brillante sans changer la mIoU des sept scènes multiples.
  Elle passe de 10 à 11 comptes exacts sur 12 et de 0,8216 à 0,8531 de mIoU. À 0,60,
  elle perd ce gain. Sur `lego` simulé, l'ARI A/B passe de 0,8385 à 0,8711. Le retrait seul
  donne 0,7885, la stratégie de confiance 0,8792. Le seuil E032 de 0,90 reste manqué.
  Le bol reste en trois groupes. Sur les photos de la cafetière, toutes les variantes
  restent à un groupe sans le contrôle de pics. Aucun cas réservé noté à ce stade.

### E061b. Propager les votes sans traverser les parois

- Sur les seuls contrôles de développement, localiser les erreurs du bol et des deux
  plastiques de `lego` entre appuis et autres points. Comparer le vote des appuis sûrs
  à une interpolation pénalisant la traversée des parois par le désaccord des normales.
  Conserver aussi un témoin isotrope. Distinguer le choix des centres, le vote local et
  le traitement des petites matières. Refuser toute sélection par nom ou par score à
  l'inférence. Garder les mêmes six cas réservés pour une seule évaluation finale.

- Lecture de développement, `0301c38`. Sur les 1 136 points jamais vus du bol, E056 donne
  partout le groupe dominant à l'intérieur. Les deux modes proches du bol ont 44/483 et
  4/188 appuis dans la première bande, tous deux sous le seuil global. Tester aussi le
  même facteur quatre relativement à chaque mode voisin, en traitant les mieux couverts en
  premier. Ce choix vient du bol. Pour le vote, comparer des appuis sûrs selon E061 à la
  moitié la plus proche de chaque centre. Graphe de douze voisins avec et sans suppression
  des arêtes entre normales opposées. Pas de nouveau seuil par objet.

- `3992156`, commandes E061 avec `--propagation` aux deux appels. Les centres relatifs
  donnent 12 comptes corrects. Le graphe à normales non opposées et appuis sûrs donne un
  ARI A/B de 0,9209 sur `lego`, mIoU de 0,8527 sur le banc. Sur le bol, l'ARI reste
  voisin de zéro. Les 223 appuis extérieurs sont tous sur le rebord. Sur les 1 136 points
  jamais vus, 1 124 sont encore attribués au groupe dominant à l'intérieur.

### E061c. Propagation tenant compte de la courbure

- Après E061b, essayer un poids décroissant continûment avec l'angle entre normales au
  lieu de couper à 90°. Garder les douze voisins et le choix relatif des centres. Comparer
  le prolongement harmonique à la distance sur graphe depuis le plus proche appui sûr.
  Essayer aussi une propagation depuis tous les appuis retenus pour mesurer le recul sur
  les petites régions. Comparer les contrôles de couleur, les sept objets à plusieurs
  matières et le détail des reculs. Les cas réservés n'interviennent pas.

- `6a5f489`, commandes E061 avec `--surface`. La pondération exponentielle de la
  conductance par `exp(-4 (1 - cos))` porte la mIoU du bol de 0,302 à 0,836 avec les
  appuis sûrs, et celle du banc de 0,822 à 0,895. La stabilité A/B sur la forme de
  `lego` simulée retombe à 0,8705. Le plus court chemin sur le graphe atteint 0,892
  de mIoU mais 0,832 en stabilité. La couverture seule ne résout pas le bruit du vote.

### E061d. Stabiliser les appuis avant la vérification réservée

- Dernière comparaison de développement. Reprendre la médiane d'E061b avec le graphe
  continu d'E061c. Tester aussi un compromis qui ne conserve que les appuis sûrs au-dessus
  de leur médiane de similarité tout en gardant au moins l'effectif minimal utilisé par
  E056 pour proposer un mode, si disponible. Comparer à un graphe qui ne pénalise que
  les normales opposées, sans pénaliser les plis à angle droit. Pas de réglage par objet.
- Choix avant ouverture des cas réservés. Sur les quatre contrôles de développement,
  demander E032, la stabilité au bruit et la justesse (ARI au moins 0,90 dans chaque cas,
  comptes corrects). Parmi les variantes E061b à E061d satisfaisant ces exigences, garder
  celle de meilleure mIoU moyenne sur les sept scènes Blender à plusieurs matières.
  Publier aussi les reculs. Les valeurs de développement après ce choix sont optimistes.

- `b7543f6`, commandes E061 avec `--stabilite`, puis `3877b66`,
  `.venv\Scripts\python.exe -m matseg.choix_modes`. La règle choisit `confiance_opposition`.
  Sur les 12 scènes, 0,8936 de mIoU et 0,8390 d'ARI. Sur les sept multiples, 0,8175 de mIoU
  contre 0,7482 pour E056. La variante à 0,8955 échoue au contrôle de couleur.

### E061e. Vérification du choix figé

- Avant notation, figer `confiance_opposition` dans `matseg.modes_couverts.E061`.
  Poids E055 moyen, centres E056, comparaison relative (facteur 4, cosinus 0,50), appuis
  de confiance E061, prolongement harmonique à 12 voisins avec poids
  `exp(8 min(0, cos))` sur les normales. Aucun contrôle E037 pour cette comparaison.
  Comparer E056 et E061 sur les six cas réservés et les photos de `sneakers`. Aucune
  sélection ultérieure sur ces cas. Donner l'ARI contre la matière, la stabilité et K.
  Distinguer une nouvelle frontière sur une forme connue d'un nouvel objet réel.
- Préparation des photos à `0301c38`, même environnement, avec `MATSEG_HF_REVISION=labels-v3`.

  ```powershell
  .venv\Scripts\python.exe -u -m donnees assurer martine sneakers --tiers d4
  .venv\Scripts\python.exe -u -m matseg.mesures --objet sneakers --tier d4 --points 50000
  .venv\Scripts\python.exe -u -m matseg.partition_ouverte "$env:MATERIALS_SEG_DATA/derived/mesures/sneakers_d4_50000" --poids runs/E055/moyen-g55/meilleur.pt --sortie runs/E061/photos
  ```

- `61882c9`. Pour chaque valeur de `$serie` dans `reserve`, `photos`,
  `.venv\Scripts\python.exe -u -m matseg.evaluer_modes predire $serie` puis
  `.venv\Scripts\python.exe -u -m matseg.evaluer_modes noter $serie`.
  Les deux bilans sont dans `runs/E061/<serie>/bilan.json`. Les six cas de simulation
  à deux matières donnent 3 réussites complètes au lieu de 1 et 24 comptes exacts au
  lieu de 6 sur 24 acquisitions. ARI moyen contre la matière 0,9372 au lieu de 0,7708.
  Les deux cas de `lego` échouent à l'invariance et la coupe courbe sur la cafetière à
  l'invariance et à la justesse. Les photos de `sneakers` donnent deux groupes sur
  seize pour les deux variantes. E061 recule de 0,0228 à 0,0189 de mIoU.

### E062. Le gain tient-il quand le nombre de matières varie ?

- Après E061e, tester les deux méthodes figées sans intervention ni réglage sur un
  ellipsoïde simulé inédit avec un à cinq matériaux. Deux dispositifs, 36 vues sur
  la sphère avec 18 LED en spirale, puis 36 vues sur une calotte avec 12 LED en anneau.
  Comparer un gris constant à une peinture colorée transversale, même bruit par paire.
  Même forme, 3 000 points, lobe de Beckmann du simulateur E054, graine 6201.
  Régions disjointes et deux métaux à rugosité identique pour K = 5. K et étiquettes
  réservés à la simulation et à la notation. Mesurer K, mIoU, ARI et accord des peintures,
  avec résultats séparés par dispositif. Ne pas traiter les vingt essais comme des
  objets indépendants. Aucun de ces essais ne servira à modifier le choix E061.

- `96e1108`, `.venv\Scripts\python.exe -u -m matseg.controle_nombre predire` puis
  `.venv\Scripts\python.exe -u -m matseg.controle_nombre noter`, même environnement.
  `runs/E062/bilan.json`. K exact dans 18 cas sur 20 avec les deux méthodes. E056 puis
  E061, mIoU de 0,9668 et 0,9614 sur sphère avec spirale, 0,5525 et 0,5497 sur calotte
  avec anneau. L'ARI moyen entre peintures passe de 0,9764 à 0,9924. Meilleure stabilité
  sans amélioration de justesse. Les poses et les lumières changent simultanément.

### E062b. Croiser la couverture des caméras et les LED

- Sans modifier aucune prédiction d'E062, réaliser aussi les deux configurations croisées,
  sphère avec anneau et calotte avec spirale. Comparer à LED fixes pour conserver les mêmes
  dimensions de tenseurs et les mêmes tirages aléatoires. Rapporter aussi la proportion de
  points d'appui, la justesse sur ceux-ci et sur les autres points. La comparaison entre
  LED change leur disposition, leur nombre et les réalisations du bruit. Aucune adaptation.

- 2026-12-15, `f29ee91`. `.venv\Scripts\python.exe -u -m matseg.controle_nombre predire --croiser`
  puis `.venv\Scripts\python.exe -u -m matseg.controle_nombre noter --croiser`.
  `runs/E062/croises/bilan.json` reprend aussi les vingt partitions précédentes.
  mIoU E056 et E061 sur sphère avec anneau de 0,9271 et 0,9040, sur calotte avec spirale
  de 0,5498 et 0,5534. Sur les quarante essais, 33 puis 34 nombres corrects et mIoU de
  0,7490 puis 0,7421. À plusieurs matières, l'ARI moyen d'E061 sur calotte avec spirale
  vaut 0,989 sur les appuis et 0,078 ailleurs. Sur cette forme, la restriction des poses
  pénalise nettement les deux méthodes, quel que soit le montage lumineux.

### E062c. Les matières manquantes ont-elles des appuis ?

- Après E062b, compter les appuis de chaque matière de référence sur les quarante essais
  simulés et les photos de la cafetière (6 000 et 20 000 points, laiton sans avis) et de
  la chaussure (6 000 points). Mesurer aussi l'ARI sur les seuls appuis réels. Distinguer
  une matière jamais représentée parmi les appuis d'un échec de séparation malgré leur
  présence. Lecture des partitions enregistrées uniquement, sans réglage ni réestimation.
- `85cc778`, `.venv\Scripts\python.exe -m matseg.bilan_appuis`, `runs/E062/appuis.json`.
  Sur calotte avec cinq matières, la deuxième a 0 appui sur 503 points, pour les deux
  montages et les deux peintures. Les quatre essais perdent une classe. À quatre matières
  avec spirale, cette même finition a 18 appuis sur 604 et les deux méthodes donnent trois
  groupes. Sur les photos à 20 000 points, 9 630 appuis aluminium et 1 069 plastique, un
  seul groupe. Sur la chaussure, les 16 matières ont des appuis (3 à 1 072 chacune).
  Sur ces 4 162 points, l'ARI recule de 0,0170 à 0,0024. Le manque total d'appuis de
  certaines matières ne suffit donc pas à expliquer les échecs réels.

### E062d. Les signatures des appuis distinguent-elles les matières avant le regroupement ?

- Diagnostic de notation seul, sans entraînement ni choix de variante. Sur les photos à
  6 000 points d'E062c et les deux plastiques simulés en A sur les trois formes avec coupe
  transverse, comparer pour chaque appui un autre appui de même matière et un d'une autre
  matière. Tirer 32 positifs par ancre à plus de 5 % de la diagonale de boîte et apparier
  chacun au négatif le plus proche en distance à l'ancre (écart maximal 1 % de la diagonale).
  Compter les préférences correctes par cosinus, avec demi-point pour une égalité. Graine
  624, moyenne par ancre puis par matière puis par objet. Comparer les signatures brutes,
  les propositions lissées d'E056 et les normales seules. Signaler les exclusions. Mesure
  de classement locale à chaque objet, sans interprétation en score de segmentation.
- `03e9daa`, `.venv\Scripts\python.exe -m matseg.classement_appuis`.
  `runs/E062/classement.json`. Les signatures lissées classent correctement 94,0 %, 98,6 %
  et 95,9 % des comparaisons pondérées sur les briques, la roche et la cafetière simulées.
  Sur les photos de la cafetière, 79,3 % en brut, 83,6 % après lissage, 45,3 % avec les
  normales seules. Tous les appuis annotés sont comparables sur ces quatre cas. Sur la
  chaussure, 63,1 %, 67,2 % et 48,6 %, sur 4 149 appuis sur 4 162, 15 matières sur 16.
  La similarité est informative même quand E056 fusionne tout. La séparabilité sans
  supervision reste à démontrer. La géométrie peut aussi contribuer à ces scores.

### E063. S28, quelles différences entre signatures se répètent sur des vues distinctes ?

- 2026-12-15, Codex pour Mathis, branche `exp/E063-stabilite-vues` depuis `4f952a1`.
  Poids E055 moyen figés. Avant calcul, extraire sur chaque point la signature complète
  et celles de deux moitiés de poses sans recouvrement, tirées à graine 63. Contrôler
  l'effet des bandes angulaires, comparer normales seules et variation relative entre
  LED loin du reflet. Cette dernière mesure est une piste pour le relief, elle peut aussi
  répondre aux ombres, aux erreurs de normale et au bruit. Aucune couleur en entrée directe.
- Développement à 6 000 points, tirage E056 de la cafetière, de la chaussure et des témoins
  `rock` et `lego` (hors transparents à la notation). Comparer aux signatures d'E056,
  à E061 et aux pics E037 sur les mêmes points. Séparer prédiction et notation. Les scores
  déjà vus ne sont pas une validation. Conserver les cas réservés de S27 hors réglage.
- Réserver avant tout choix 6 000 autres points par objet, tirés à graine 6301 après
  exclusion de l'union des tirages historiques à 6 000 et 20 000 points (graine 0).
  Nouvelle division des poses à graine 6301. Garder aussi le tirage à 20 000 points
  de la cafetière et de la chaussure pour la vérification de densité après gel.
  Ces essais réutilisent les mêmes photos. Contrôler les douze scènes Blender et
  E032 à une et deux matières, y compris le bruit A2. Ne pas fournir K, les labels,
  l'identité de l'objet ou des cartes externes à la méthode. Aucun réglage par objet.

- `5d9cfc4`, `.venv\Scripts\python.exe -u -m matseg.vues_s28 $serie` pour
  `developpement`, `banc` et `couleur`, sous `runs/E063/<serie>`. Environnement d'E060.
  Les signatures complètes de la cafetière sont identiques à celles d'E056.
- Diagnostic de développement. Sur le graphe de surface d'E061, comparer après diffusion
  des moyennes locales la première direction de covariance commune aux demi-acquisitions
  et la première direction estimée indépendamment dans chaque moitié. Comparer les signatures
  des appuis, leur résidu après régression sur les comptes angulaires, une mesure de dispersion
  relative par pose loin des reflets, les comptes seuls et les normales seules. Coupure
  binaire exploratoire même sur les témoins, jamais une décision finale sur K. Mesurer
  l'ARI entre moitiés, la corrélation sur l'axe commun, la variance expliquée par la
  coupure et la mIoU des propositions. Ne pas utiliser les annotations pour les générer.

- `fd6e297`, `.venv\Scripts\python.exe -u -m matseg.explorer_s28 predire` puis
  `.venv\Scripts\python.exe -u -m matseg.explorer_s28 noter`. Sorties dans
  `runs/E063/diagnostic`. Extraction des entrées réservées et de densité par la commande
  E063 avec `reserve` et `densite`, sans les consulter pour choisir la méthode.
- Sur la cafetière à 6 000 points, mIoU de 0,4432 pour E056 et E061, 0,7174 pour E037,
  0,6542 pour la coupure brute et 0,6827 après régression. Normales seules 0,2869 et
  dispersion seule 0,3167. Sur la chaussure, 0,0528 en brut, 0,0348 après régression,
  0,0582 avec la dispersion et 0,0245 avec les normales. La corrélation des signatures
  projetées sur leur premier axe commun vaut 0,800 sur la cafetière, 0,924 sur la chaussure,
  0,529 sur la roche et 0,443 sur les briques. L'ARI entre les deux premières coupures
  estimées séparément sur la chaussure vaut −0,010. La corrélation sur l'axe choisi avec
  les deux moitiés est optimiste. Une répétition des poses ne suffit pas à valider une
  frontière de matière. Sur la roche uniforme, les comptes seuls donnent 0,938 de corrélation.
  E061 divise la roche en trois groupes et les briques en deux, E037 les garde uniformes.

### E064. Peut-on choisir le nombre de groupes par répétabilité des contrastes ?

- Hypothèse de développement issue d'E063. Dans chaque région, chercher la première direction
  commune aux deux moitiés. Demander une corrélation de 0,70, un écart type sur la signature
  complète d'au moins 0,05 et une coupure expliquant au moins la moitié de la variance.
  Essayer récursivement dans chaque côté, sans K cible. Comparer les signatures brutes et
  corrigées à 4, 12 et 36 pas de diffusion. Mesurer aussi la contribution d'une coupe
  de graphe guidée par les signatures individuelles pour placer la frontière. Les seuils
  sont exploratoires. Les photos de développement ont servi à les fixer. Comparer sur les
  quatre objets sans exclure les reculs ni choisir la variante selon le nom de l'objet.

- `0ccead5`, `.venv\Scripts\python.exe -u -m matseg.essais_s28 predire` puis
  `.venv\Scripts\python.exe -u -m matseg.essais_s28 noter`. Sorties dans
  `runs/E064/developpement`. Les deux témoins restent entiers sauf la roche à 36 pas
  sans correction. Avec correction et coupe de graphe à 36 pas, la mIoU sur la cafetière
  vaut 0,9221 (ARI 0,8990, deux groupes) et sur la chaussure 0,0781 (ARI 0,1248,
  six groupes). Le contraste brut à 12 pas sans coupe donne 0,7921 et 0,1602, mais
  trois groupes sur la cafetière pour deux matières notées. Le meilleur score par objet
  ne constitue pas un résultat utilisable. Garder les deux propositions pour comparaison.

### E064b. Quand conserver les modes d'E061 ?

- Avant calcul. Mesurer la cohésion des signatures brutes autour des centres des classes
  proposées par E061. Vérifier la stabilité des affectations sur les deux moitiés à centres
  constants pour les appuis communs. Comparer les contrôles d'E063 et les douze scènes du
  banc. Ne pas déduire une matière uniforme du seul fait qu'un mode a été proposé.
  Vérifier la possibilité d'un choix commun par la concentration des signatures à l'intérieur
  des groupes. Sans label de référence pour le calcul de ces indicateurs.

- `cfafd94`, `.venv\Scripts\python.exe -u -m matseg.cohesion $serie` pour
  `developpement` et `banc`, `runs/E064/cohesion_<serie>.json`. Cohésion moyenne 0,801
  sur la cafetière, 0,842 sur la chaussure et 0,776 sur les briques, de 0,871 à 0,998 sur
  les rendus. La roche atteint 0,975 malgré trois groupes, dont les attributions ne sont
  pas stables (ARI 0,140). Sur le bol, ARI de 0,147 malgré une séparation utile.
  La stabilité point par point est insuffisante comme critère unique. Les moyennes par
  groupe d'une moitié à l'autre semblent plus stables sur le bol que sur la roche.

### E065. S28, règle commune de sélection et vérification après gel

- Geler avant notation la règle suivante, informée par E063 et E064. Garder la proposition
  E061 si la moyenne des cosinus aux centres atteint 0,85 et si les centres recalculés
  sur les appuis de chaque moitié de vues restent distincts au sens d'E056 (cosinus
  inférieur à 0,72 pour chaque paire, au moins cinq appuis par groupe). Sinon choisir
  la division corrigée à 36 pas avec coupe de graphe quand la première coupure explique
  au moins 70 % de la variance de son axe et satisfait les contrôles d'E064. En l'absence
  de ce contraste dominant, utiliser la division brute à 12 pas sans coupe. La dispersion
  loin du reflet n'entre pas dans cette première règle, vu le contre-exemple de la cafetière.
- Ces seuils sont des choix de développement sur peu d'objets. Il faut publier séparément
  les deux variantes à échelle fixe, le choix commun et les références E056, E061 et E037.
  Aucun ajustement après consultation de la réserve, de la densité ou des tests de couleur.
  Mesurer mIoU des matières annotées, ARI, K et aussi somme des IoU appariées divisée par
  le plus grand des deux nombres de groupes pour rendre visibles les groupes en trop.
  Garder les deux annotations relues de la cafetière. Vérifier la prédiction sur tous les
  points et rapporter l'accord des partitions entre densités aux indices communs.
- Principaux critères de progrès sur le tirage réservé, améliorer à la fois mIoU et ARI
  contre E061 sur les deux objets annotés, conserver un seul groupe sur les témoins.
  Comparer aussi au meilleur contrôle physique E037 de S27 et aux méthodes historiques
  d'E058 sans présenter une amélioration sur E061 comme un record du projet.
  À part, comparer à E061 sur les douze rendus et vérifier E032 avec les quatre acquisitions.
  Les prédictions du banc et du contrôle de couleur utilisent la règle commune. Aucune
  validation sur un nouvel objet physique n'est revendiquée.

- `9189462`, `.venv\Scripts\python.exe -u -m matseg.evaluer_s28 predire $serie` puis
  `.venv\Scripts\python.exe -u -m matseg.evaluer_s28 noter $serie`. Pour `developpement`,
  `reserve`, `densite` et `banc` dans `runs/E065/<serie>`. Sur réserve, chaussure
  à 0,1475 de mIoU et 0,2501 d'ARI avec 13 groupes, contre 0,0136 et 0 pour E061.
  Les deux témoins restent entiers. La cafetière atteint 0,7739 de mIoU mais 0,2993
  d'ARI et seulement 0,3096 de mIoU symétrique, cinq groupes pour deux matières notées.
  E037 garde deux groupes et un ARI de 0,5768. Le progrès sur E061 est insuffisant.
  Les partitions et la règle E065 restent figées.

### E066. Une confirmation par les pics peut-elle réduire le morcellement ?

- Après le constat d'E065, nouvelle hypothèse distincte. Quand E065 a dû remplacer les
  modes E061 et que deux méthodes trouvent plusieurs groupes, prendre dans chaque groupe
  E065 le vote majoritaire des étiquettes d'E037. Fusionner seulement si toutes les
  classes proposées par les pics ont au moins un groupe majoritaire et si la fusion réduit
  effectivement le nombre. En cas d'égalité, ne rien modifier. Aucune matière de référence
  ni aucun nombre attendu. Cette règle ne peut pas faire apparaître une nouvelle frontière.
  Tester aussi si les résultats sont dus à la seule géométrie en comparant avec la même
  construction E064 appliquée aux normales, sans considérer la répétition de géométrie
  comme une preuve physique. Le diagnostic E063 des normales est le témoin binaire.
- Avant calcul, réserver trois tirages de 6 000 points par objet sans recouvrement entre
  eux ni avec les développements ou la première réserve. Permutation à graine 6601 du reste
  des 50 000 points. Diviser les vues aux graines 6601, 6602 et 6603. Figer la règle
  avant toute notation. Aucun ajustement ultérieur sur ces résultats. Mêmes images sous-jacentes.
  Rapporter les douze essais, même les régressions. Comparer à E037 et E065, y compris
  l'ARI et la mIoU pénalisant les groupes en trop. Tester sur les mêmes contrôles Blender
  et E032. Seuls les cas où E065 quitte E061 et sépare plusieurs groupes demandent les pics.

- Règle figée dans `62c7255`. `.venv\Scripts\python.exe -u -m matseg.confirmation`
  pour les entrées dans `runs/E066/entrees`. Même environnement et mêmes poids qu'E063.
  À `3dcad44`, `.venv\Scripts\python.exe -u -m matseg.valider_s28 predire developpement reserve densite banc`
  puis même commande avec `noter`. Sorties dans `runs/E066/<serie>`. Sur réserve, un vote
  de 342 contre 352 laisse cinq groupes sur la cafetière. Aucun changement de règle.
  À 20 000 points, E066 donne deux groupes, mIoU de 0,9211 et ARI de 0,8972, contre
  0,8551 et 0,8057 pour E037, 0,8779 et 0,6141 pour E065. L'ARI entre densités vaut
  0,9328 pour E066, 0,6086 pour E065 et 0,7630 pour E037. Le laiton reste ignoré.
  Sur la chaussure à 20 000 points, E065 et E066 donnent neuf groupes, mIoU de
  0,1537 et ARI de 0,2733. L'ARI entre densités est de 0,3506 seulement.
  E065 et E066 conservent les partitions E061 sur les douze rendus, mIoU 0,8936.
- `e4347d3`. `.venv\Scripts\python.exe -u -m matseg.valider_s28 predire lot1 lot2`
  et `.venv\Scripts\python.exe -u -m matseg.valider_s28 predire lot3`, chaque commande
  suivie de la même avec `noter` à la place de `predire`. Bilans sous `runs/E066/lot*/bilan.json`.
  Les 44 000 indices des quatre tirages de 6 000 et du tirage de 20 000 sont distincts
  pour chaque objet. [Douze résultats](stabilite-entre-vues.md#vérification-après-gel-de066).
  Sur les trois nouveaux lots, la cafetière passe de 0,7180 de mIoU pour les pics seuls et
  0,7043 pour E065 à 0,9279 pour E066, ARI de 0,9054. Avec le laiton, mIoU de 0,6172.
  La chaussure reste à 0,1451 et 0,1955 d'ARI pour E065 et E066. Le témoin des normales
  a un ARI de 0,0786. Les briques et la roche restent en un groupe six fois sur six.
- `e4347d3`. Commandes E065 avec `couleur` puis
  `.venv\Scripts\python.exe -u -m matseg.valider_s28 predire couleur` et
  `.venv\Scripts\python.exe -u -m matseg.valider_s28 noter banc couleur`.
  Les 16 partitions E065 et E066 restent identiques à E061 sur E032, quatre contrôles
  réussis. En forçant la division large, un seul contrôle passe. En forçant la division
  locale, aucun. Ne pas conclure à l'invariance sur les photos.

### E067. Les signatures aident-elles au-delà de la géométrie et de la couverture ?

- Diagnostic négatif sur les 6 000 points de la première réserve, sans optimisation.
  Permuter ensemble les trois signatures de chaque point avec celles d'autres points
  de couverture voisine. Conserver les comptes, normales, positions et les deux moitiés
  du même point source. Former des strates par présence d'appuis dans chaque moitié et
  dans l'ensemble puis par blocs de 64 points ordonnés selon le nombre de mesures à 10°.
  Cinq permutations aux graines 6701 à 6705. Évaluer E065 seule sur les deux objets
  annotés, sans pics. Inclure un témoin géométrique de Voronoï ayant le même nombre de
  groupes que la prédiction E065 originale, jamais le nombre annoté. Ce dernier contrôle
  n'est pas une méthode candidate. Pas de valeur p ni d'indépendance revendiquée.

- `ee37d6f`, `.venv\Scripts\python.exe -u -m matseg.temoins_s28 predire` puis
  `.venv\Scripts\python.exe -u -m matseg.temoins_s28 noter`. Sortie `runs/E067/bilan.json`.
  Sur la chaussure, mIoU et ARI de 0,1475 et 0,2501 pour E065, 0,0138 et −0,0001 pour
  la permutation, 0,1228 et 0,1261 pour les positions seules à treize groupes.
  Sur la cafetière, E065 à cinq groupes donne 0,7739 et 0,2993, les permutations
  0,5840 et 0,4497, la position seule 0,3003 et 0,0228. L'ARI et la mIoU symétrique
  des permutations (0,4206 contre 0,3096) dépassent E065 sur cette cafetière.
  Ce contrôle n'élimine pas les indices liés à la couverture. Son interprétation dépend
  du nombre de groupes retrouvés. Aucun ajustement après ce constat.

### S29. Commandes, versions et résultats détaillés

Les fiches E068 à E075b partagent le [tableau des commits et les commandes de reproduction](controles-s29.md#reproduire).
Les chiffres ci-dessous résument les tableaux par condition du [bilan S29](controles-s29.md).
Tous les essais de cette série datent du 2026-12-15. Les variantes sont expérimentales.

### E068. S29, stabilité à points ou à partage de poses fixes

- Protocole avant calcul, 2026-12-15. Tables de 50 000 points de la cafetière, de la chaussure,
  de la roche et des briques de S28. Modèle moyen E055 inchangé, empreinte E059 vérifiée.
  Trois tirages à 6 000 points avec 2 000 communs, imbriqués dans trois tirages à 20 000
  avec 8 000 communs. Permutation de graine 6800. Croiser avec trois partages des 84 poses
  (6801 à 6803). E037 et E061 ne dépendent pas du partage. Relever branches, K et votes.
  Prédiction sans labels, puis notation séparée. Exclure les transparents de la note des briques.
- Comparaison principale sur le même noyau de 2 000 points, moyenne et minimum des ARI
  par paires à tirage fixe ou partage fixe, puis entre densités. Rapporter aussi l'accord
  sur toutes les intersections et les scores par cellule, notamment les échecs. Seuil descriptif
  de stabilité de 0,90 dans chaque paire, sans revendication d'indépendance. Tester aussi
  sur le premier tirage à 6 000 deux prédictions entièrement séparées par moitié de poses
  du premier partage. Ne pas utiliser la V4 de la chaussure pour régler la méthode.

- Production lancée à `8327c6a`, avec `MATERIALS_SEG_DATA` défini, `MATSEG_HF_REVISION=labels-v3`
  et `OPENBLAS_NUM_THREADS=1`. Commande `.venv/Scripts/python.exe -u -m matseg.stabilite_s29 moka_pot_d8 sneakers_d4 rock_d8 lego_d8`.

- Résultat E068, l'ARI moyen d'E066 face aux trois matières vaut 0,873 à 6 000
  et 0,768 à 20 000 contre 0,624 et 0,805 pour E037. Aucun groupe de laiton en
  18 configurations. Sur le noyau commun, l'ARI entre demi-acquisitions vaut 0,919
  sur la cafetière et 0,308 sur la chaussure. Roche et briques restent uniformes
  sur les vingt sorties E066 par objet. Voir les [contrôles et accords par
  tirage](controles-s29.md#e068-tirages-et-vues-sur-quatre-objets). Ne pas promouvoir E066.

### E068b. L'échec dense de la cafetière vient-il du choix de branche ?

- Après notation, un cas à 20 000 points donne un ARI de 0,085 au lieu de 0,845 ou 0,830
  aux deux autres partages sur les mêmes points. Diagnostic rétrospectif sur toutes les
  neuf cellules denses de la cafetière. Rejouer E066 et exiger les partitions archivées.
  Calculer aussi, avant la nouvelle notation, le résultat si on poursuit systématiquement
  après E061, en gardant la règle large ou locale et les mêmes pics. Rapporter le gain
  dans la cellule défaillante et les éventuels autres changements. Ne pas déduire une
  nouvelle règle de sélection de cet objet. Comparaison géométrique historique en annexe.

- Résultat E068b, les neuf partitions initiales sont reproduites. Poursuivre après E061
  remonte l'ARI de la cellule défaillante à 0,843, les huit autres sont inchangées.
  Le choix de la branche suffit à expliquer cet échec. Aucun déplacement de seuil.

### E069. S29, interventions sur la couleur des surfaces courbes

- Avant calcul, 2026-12-15. Poids et règles de S28 figés. Deux surfaces quadratiques inédites,
  cuvette concave et selle, 1 800 points uniformes en aire par forme. 24 caméras en calotte,
  30 LED par pose, visibilité et ombres par intersection analytique. Une finition ou deux
  diélectriques de rugosités 0,08 et 0,34, F0 de 0,04. Comparer peintures A, B, gris et A2
  (bruit seul), même forme, mêmes aléas hors bruit A2. Ne donner ni K ni la coupe aux méthodes.
  Saturation recalculée par acquisition. Simuler les intensités corrigées de l'éclairement.
- Série principale, deux couvertures (calotte large et restreinte) avec erreur de normale
  de 1,5°, bruit et écrêtage. Témoins sur la calotte large, idéal, bruit seul, écrêtage seul,
  normale seule et combinaison à 5°. A2 identique à A sans bruit. Séparer résultats de chaque
  condition. Publier les choix automatiques, divisions forcées et fusions. Rapporter tous les
  cas, y compris si aucune division ne se déclenche. Critère E061e par cas, K exact et ARI
  matière, A/B, A/gris et A/A2 tous au moins à 0,90. Comparer E037, E061, E065 et E066.
  Décrire les changements de branche et les masques de saturation. Aucune optimisation sur ce lot.

- Production lancée à `6757fa6`, même environnement, avec
  `.venv/Scripts/python.exe -u -m matseg.courbes_s29 large restreint ideal bruit plafond normale severe`.

- Résultat E069, 28/28 pour E061, E065 et E066, 14/28 pour E037. Aucune division
  automatique ni fusion. Les branches forcées locale et large passent 13 et 15 cas.
  Vérifier la répartition des appuis dans des secteurs opposés (E075).

### E070. Les signatures aident-elles après la confirmation physique ?

- Avant notation E068, répliquer E067 sur les neuf cellules à 6 000 des deux objets annotés.
  Cinq permutations des signatures par strate (7001 à 7005), mêmes pics non permutés pour E066.
  K libre. Témoins à K prédit par E066, k-moyennes avec les mêmes cinq graines sur XYZ,
  normales ou couleur RVB estimée par moindres carrés lambertiens hors reflet (plus de 22°,
  cosinus supérieur à 0,25). Compléter les couleurs manquantes par le point mesuré le plus
  proche. Ces témoins utilisent la géométrie ou le K de la candidate, ce sont des diagnostics.
  Inclure un seul groupe. Toutes les étiquettes sont enregistrées avant la notation.
  Rapporter mIoU symétrique et ARI, moyenne des graines par cellule puis des neuf cellules,
  nombre de victoires strictes simultanées d'E066 et résultats des permutations avec et sans
  fusion. Aucun test de significativité, aucune adaptation au résultat.

- Résultat E070, E066 dépasse les témoins géométriques et les permutations avec ou sans
  confirmation dans les neuf cellules des deux objets. Contre le diffus ajusté, neuf
  victoires sur la cafetière et neuf défaites sur la chaussure. Vérifier la couleur.

### E070b. Le témoin couleur résiste-t-il à une estimation plus robuste ?

- Après E070 sur la cafetière, l'ARI de la couleur estimée vaut −0,029, étonnamment bas pour
  une poignée noire. Deux témoins supplémentaires avant calcul, mêmes K prédits et mêmes
  graines. Médiane RVB des mesures valides corrigées du cosinus hors reflet, bornée à [0,1],
  et moyenne directe des photos linéaires valides (ombrage inclus). Même prolongement spatial.
  Publier les deux sur les deux objets en complément de la première comparaison.

- Résultat E070b, même classement dans les neuf cellules. ARI de la médiane et de la
  moyenne de −0,046 et −0,042 sur la cafetière, 0,302 et 0,291 sur la chaussure.
  Maintenir ces témoins à côté de la méthode. Ils reçoivent son K.

### E071. Les divisions sur les photos résistent-elles à un ajout diffus connu ?

- Après les quatre premiers cas d'E069 (couverture large, E061 conservée 16 fois),
  intervention numérique sur les deux objets annotés à 6 000 points du développement S28.
  Les branches locale et large y étaient actives. Conserver les mesures observées et ajouter
  un terme lambertien positif de teinte variable. Deux motifs transversaux A et B et un gris
  uniforme de même intensité moyenne. Comparer à l'original et entre motifs. Même réseau,
  même partage 63, mêmes points, aucun nouveau bruit. Jamais de labels pour intervenir.
- Trois régimes fixés avant calcul. Ajout selon la normale fournie à masque fixe (contrôle
  algébrique), selon une normale décalée de 1,5° à masque fixe, puis selon la normale fournie
  avec écrêtage supplémentaire en unités caméra. Conserver toutes les exclusions d'origine.
  Dans le dernier régime le seuil de 0,9 porte sur la mesure interpolée après soustraction
  du noir, approximation distincte du maximum originel sur quatre pixels. Ne jamais prétendre
  simuler une vraie peinture sur un métal ou un textile. C'est un test de sensibilité du calcul.
- K constant et ARI au moins 0,90 pour original/A, original/B, original/gris, A/B et A/gris.
  Noter séparément les variations des signatures, des masques, du choix et des pics. Une
  partition stable peut rester fausse. Vérifier la reproduction de l'original contre E066.

- Résultat E071, ARI de 1 à normale exacte et après écrêtage supplémentaire très limité.
  Au décalage de 1,5°, minimum de 0,908 sur la cafetière et de 0,655 sur la chaussure,
  qui passe de 14 à 12 groupes. Diagnostiquer les facteurs sur synthèse (E075b).
  Le gris est la moyenne des deux teintes à poids égaux, pas nécessairement celle de la surface.

### E072. Une partition représentative des trois partages stabilise-t-elle E066 ?

- Après observation des choix et votes E068 de la cafetière, avant ouverture des notes,
  le premier tirage à 20 000 points garde E061 une fois sur trois malgré K égal à deux partout.
  Essai exploratoire sur les prédictions d'E068. À tirage et densité fixes, choisir parmi
  les trois partitions E066 celle dont l'ARI moyen avec les deux autres est maximal sur
  tous les points, premier partage en cas d'égalité. Ni mélange de labels ni nouveau seuil.
- Comparer à la moyenne des trois partages et au premier seul. Mesurer l'ARI entre tirages
  sur le noyau, entre densités sur les 6 000 points imbriqués, la mIoU symétrique et l'ARI
  contre les annotations. Vérifier les deux témoins. Garder comme piste seulement si
  l'accord moyen entre tirages augmente aux deux densités sur les deux objets annotés
  sans recul moyen en mIoU symétrique et ARI ni perte sur les témoins. Aucun test indépendant.

- Résultat E072, l'accord entre tirages denses passe de 0,738 à 0,927 sur la cafetière.
  À 6 000 sur la chaussure, mIoU symétrique de 0,144 à 0,142 et ARI de 0,235 à 0,234.
  Le critère n'est pas atteint. Ne pas adopter la règle.

### E073. À quelle taille une inclusion cesse-t-elle d'être retrouvée ?

- Après les huit cas principaux d'E069, les grandes zones à deux finitions passent toutes
  les conditions sur les deux formes. Tester maintenant E061 à E066 sans changer de seuil
  sur deux nouveaux tirages à 3 000 points (graine 7301). Garder la géométrie des deux
  surfaces d'E069, calotte large, bruit, saturation et erreur de normale de 1,5°. À partir
  d'un point central (6, −9) dans le plan, affecter les 9, 30, 90 et 300 points les plus
  proches en 3D à la finition mate (α = 0,34) sur fond brillant (0,08), puis l'inverse.
  Quatre acquisitions A, B, gris et A2. Tirages du bruit et des poses à graines 7302 à 7304.
  Témoins uniformes pour chaque finition et variation continue d'α de 0,08 à 0,34 selon x
  sur un seul matériau. Pas de nouvelle règle ni d'optimisation.
- Examiner la taille minimale à deux endroits, nombre d'appuis de la région dans E061
  et taille des enfants des divisions E064. La première est un seuil de densité de modes,
  pas une borne sur la taille des groupes finaux. Relever K et IoU de l'inclusion après
  appariement, taux d'appui, choix de branche et ARI entre peintures. Demander le critère
  E061e et une IoU de l'inclusion au moins égale à 0,50 dans chaque acquisition.
  Exiger un groupe sur chacun des témoins à une matière. La position et les formes limitent
  la portée du résultat.

- Résultat E073, quatre échecs à 9 points et quatre à 30, puis quatre succès à 90
  et quatre à 300, IoU minimale de 0,956 sur les succès. Six témoins intacts. Toutes
  les sorties E066 conservent E061. Examiner la recherche des modes avant la division.

### E073b. Les petites zones disparaissent-elles dès la recherche des modes ?

- Après E073, quatre échecs sur quatre à chacune des deux petites tailles malgré 100 %
  d'appuis. Les 88 sorties conservent E061. Le minimum de 3 % des divisions n'intervient
  donc jamais ici. Avant calcul, mesurer le nombre de centres avant contrôle de couverture.
  Remplacer dans la recherche des modes la proportion de 1,5 % par le plancher existant
  de quatre appuis. Conserver tous les autres paramètres. Comparer le résultat brut et
  le résultat accepté seulement si chaque groupe a au moins cinq appuis par moitié de poses
  et si tous les cosinus entre groupes sont inférieurs à 0,72 dans chaque moitié (E065).
  À défaut, garder E061. Ce test ne prouve pas l'indépendance des deux moitiés puisque la
  proposition initiale utilise toutes les poses.
- Reproduire les 22 conditions E073, vérifier à l'identique les partitions initiales. Appliquer
  aussi la comparaison au même emplacement sur des points neufs à couverture restreinte
  (graines 7311 à 7314). Même critère E073. Pour retenir la variante vérifiée comme piste,
  exiger un gain de cas réussis à 0,3 % ou 1 % sur les deux lots, sans perdre aucun cas réussi
  initialement et sans diviser de témoin. Aucune modification du réglage par défaut.

- Résultat E073b, le plancher brut retrouve 4/4 inclusions à 1 % dans les deux lots.
  La vérification en conserve 0/4 en couverture large et 4/4 en couverture restreinte.
  Aucun gain vérifié en couverture large. Critère manqué. Pour comprendre la portée
  de ce résultat, comptage des appuis du laiton des sorties E068 existantes.
  Il reste 7 à 9 points pour un minimum de 49 à 6 000 points, puis 7 à 13 pour un
  minimum de 60 à 20 000 après sous-échantillonnage. Un centre de laiton pur est exclu.
  Étudier la sélection des appuis sans changer la vérité de la cafetière.

### E073c. Contrôle de transfert conditionnel sur les tables réelles

- Avant notation d'E073b, uniquement si son critère est rempli. Appliquer le changement
  de minimum et sa vérification tels quels aux signatures archivées d'E068 à 6 000 et
  20 000 points, sur la cafetière, la roche et les briques. La chaussure reste hors
  de la décision. Comparer à E061 sur ces mêmes entrées, sans appliquer E065 ou E066.
  Exiger que la variante n'augmente jamais le nombre de groupes sur les contrôles
  uniformes, ne diminue pas l'ARI ni la mIoU symétrique moyens de la cafetière à chaque
  densité et atteigne 0,50 d'IoU du laiton au moins une fois à chaque densité. Une réussite
  ponctuelle justifierait un autre test, pas une intégration. L'inclusion diélectrique
  simulée et la pièce métallique réelle diffèrent aussi par la matière et la visibilité.

- Non lancé. La condition d'E073b n'est pas satisfaite. Aucune notation de la variante
  sur photographie, aucun changement de paramètre dans la chaîne.

### E074. S14, distinguer une trame d'un motif imprimé à une vue

- Avant calcul. Diagnostic physique séparé de S28. Plaque lambertienne de 48 × 24 mm,
  vue orthographique de dessus, normales de référence du plan sans relief. Pente sinusoïdale
  d'amplitude 2° ou 7° à période de 24 mm (variation géométrique lente) ou de 2 mm
  (trame). Sur les deux moitiés, même distribution théorique de pentes. Scènes uniformes
  lisse, lente ou fine, puis lente et fine séparées à x = 0. Comparer à une peinture
  transversale A, B, un gris et A2 au bruit seul changé. 30 LED directionnelles, deux dômes
  simulés. Pas d'ombre portée, d'interréflexion ni de composante spéculaire.
- Évaluer à pas de 0,25 et 0,50 mm avec intégration de huit sous-échantillons suivant x.
  Trois graines de bruit par cas. Reconstruire la pente par moindres carrés indépendamment
  sur deux moitiés de LED. Comparer le produit scalaire des pentes en chaque point à leur
  covariance locale sur un carré de demi-largeur 0,50 mm. Classer au-dessus de tan²(1°),
  seuil exploratoire fixé ici en unités de pente, sans entrée K. Étiqueter tous les pixels.
  Inverser les côtés et l'orientation de trame dans une répétition par rotation de la surface.
  Ne pas utiliser la frontière pour prédire. Sur les cas à deux zones, critère E061e et
  F-score de frontière à 0,50 mm au moins 0,90 dans chaque acquisition. Exiger une seule
  classe sur les témoins. Rapporter les échecs, sans en déduire une validation sur textile.

- Résultat E074, le voisinage réussit 6/48 cas mixtes et 39/120 uniformes contre
  0/48 et 10/120 au point. Le gain laisse trop de fausses frontières. Tester l'échelle.

### E074b. Soustraire la pente lente à une échelle plus grande

- E074 initial donne 6/48 cas mixtes réussis en local et 0/48 au point. Le témoin à trame
  fine est souvent fractionné, y compris au bord du champ. Hypothèse, une fenêtre plus
  grande stabilise l'énergie mesurée mais demande de retirer une variation lente de la pente.
  Essayer une fenêtre de demi-largeur 1 mm, complète et décalée au bord, avec ou sans retrait
  d'un plan ajusté sur chaque composante de pente. Seuil et critère conservés. Comparer à
  E074 sur les mêmes cas et à la même petite fenêtre complète pour contrôler l'effet de bord.
- Avant tout score des variantes, réserver les périodes de 1,6 et 2,4 mm croisées avec une
  variation lente de 16 mm et une phase de 0,7 radian commune à la jonction. Pentes maximales
  de 3,5° et 7°, graines 7411 à 7413. Les témoins sans trame fine ne dépendent pas de sa période,
  les compter une fois. Même famille de plaques, mêmes deux dômes. Variante candidate fixée
  au retrait affine sur 1 mm. Pour la retenir comme piste, demander plus de succès mixtes
  et au moins autant de succès uniformes qu'en E074 initial sur ces nouveaux cas.

- Résultat E074b, critère exploratoire tenu sur la réserve, 90/96 mixtes et 151/168
  uniformes contre 8 et 44 en local. Aucun succès mixte initial avec le retrait affine.
  Départager les paramètres géométriques avant de conclure.

### E074c. Pourquoi 90/96 réussites sur la réserve et 0/48 sur le développement ?

- Après E074b, diagnostic factoriel de la variante affine à demi-largeur 1 mm sans aucun
  réglage. Croiser période lente (16 et 24 mm), fine (1,6, 2 et 2,4 mm), pente maximale
  (2°, 3,5° et 7°), phase à la frontière (0, 0,7, 1,4, 2,1 et 2,8 radians), les deux pas
  et les deux dômes. Scènes mixtes uniquement, orientation initiale, graine commune 7421.
  360 configurations, quatre acquisitions chacune. Mesurer critère complet, critère sans
  frontière et sensibilité à la tolérance (0,25, 0,50 et 1 mm, le seuil principal reste
  0,50 mm). Une meilleure note à 1 mm ne change pas la décision à 0,50 mm.

- Résultat E074c, 266/360 cas passent sans frontière, 55, 149 et 248 aux trois tolérances.
  À 7° et 0,50 mm, 0/24 à phase nulle et 24/24 à 0,7 radian. Revoir la localisation
  du bord. Aucune validation sur un matériau textile.

### E075. La vérification des modes résiste-t-elle à deux secteurs de vues ?

- Après E069, aucune des 112 partitions n'a quitté E061. Nouveau test de développement
  avant calcul sur deux secteurs opposés (azimuts ±25° autour de 0° et de 180°, 12 poses
  chacun à 38° d'élévation). Hypothèse, les appuis des deux moitiés de l'objet ne se
  retrouvent plus lorsque l'on sépare les secteurs. Même ensemble de 24 poses, deux partages
  prédéfinis de 12 poses, alternance équilibrée ou séparation par secteur. Seuls changent
  les masques de pose utilisés pour les deux demi-signatures. Ne pas imposer de branche.
- Tirages 7501 sur les deux géométries d'E069 à 1 800 points. 1,5°, bruit et plafond
  comme en E069 large, graines 7502 et 7503. Surface uniforme brillante, puis mêmes deux
  finitions séparées par x = 0 ou y = 0. Mesurer les appuis de chaque matière dans les
  demi-vues après prédiction. Critère E061e dans chaque cas, contrôles A, B, gris et A2.
  Comparer aussi l'ARI entre partages pour E061, E065 et E066. Ne pas traiter la séparation
  volontaire des secteurs comme un partage aléatoire du protocole standard.

- Résultat E075, six succès sur six avec répartition équilibrée, quatre avec secteurs
  séparés pour E065 et E066. E061 réussit les six avec les deux partages. Quand une
  matière manque d'appuis dans chaque moitié, l'ARI entre A et gris tombe à zéro pour
  les deux coupes selon x. Croiser les facteurs du rendu.

### E075b. Quel facteur suffit à modifier la décision entre A et gris ?

- Après E075, accord A/gris nul pour la coupe selon x avec les secteurs séparés sur
  les deux formes. Diagnostic sur ces deux cas sélectionnés, même partage, sans réglage.
  Croiser les huit combinaisons de trois facteurs, normale exacte ou décalée de 1,5°,
  bruit nul ou dépendant de l'intensité comme en E075, plafond absent ou à 0,65. Même
  graine de bruit pour A et gris. Aucune autre peinture. Exiger la reproduction d'E075
  dans la condition complète. Pour chaque couple, relever branche, K, ARI matière, ARI
  entre peintures, variations des masques et des signatures. Comparer à E061 et E065.
  Une bascule dans le cas idéal indiquerait une sensibilité même sans ces trois facteurs.
  Une bascule avec un seul facteur suffit sur ce cas, sans prouver une cause unique.
  Ce diagnostic partiel ne vaut pas réussite au contrôle E061e.

- Résultat E075b, le bruit seul fait basculer le nombre de groupes entre les deux
  peintures sur les deux surfaces. L'erreur de normale seule suffit sur la cuvette.
  Le plafond seul ne suffit pas. En condition idéale, E061 produit trois groupes et
  E066 un seul, tous deux stables mais faux. Séparer bruit additif et proportionnel.

### S30. Fiches préalables E076 à E082

Fiches écrites le 2026-12-15, avant tout calcul, d'après le [plan S30](plan-s30-idees-mathis.md).
Les lots, les valeurs réservées et le bloc de graines 30001 à 30999 sont dans le
[manifeste du lot réservé](lot-reserve-s30.md). Numéros vérifiés libres sur toutes les
branches du dépôt le 2026-12-15. Les critères sont des propositions expérimentales.
Budget de réglage commun : chaque variante comparée dispose au plus de huit réglages
évalués sur le développement, tous listés dans la fiche avec leurs scores, y compris
ceux qui ne sont pas retenus. Prévu pour le code nouveau de S30 : la graine du bruit de A2
vaudra la graine du bruit + 50 000 (règle du manifeste, à confirmer). Pas encore appliqué :
E079 réutilise les simulateurs d'E074 et d'E069 avec leur ancienne règle (graine + 100 sur
les plaques, graine + 1 sur les surfaces). Aucune chaîne ne reçoit K.

### E076. Comparer les représentations fréquentielles sur une vue

- Question : à support physique et coût documentés, une représentation par Fourier local,
  Gabor complexe ou ondelettes sépare-t-elle mieux la trame de la pente lente que la
  covariance des pentes d'E074 et d'E074b ?
- Auteur et branche : à remplir au lancement, branche `exp/E076-...` depuis la branche de la méthode.
- Données : développement seul. Plaques d'E074 (168 cas, deux dômes, deux pas, trois
  graines) et grille mixte d'E074c (360 configurations). Aucune valeur réservée.
- Graines : bruit 7601, 7602 et 7603 (A2 à 57601 à 57603). Partage des LED par parité,
  comme en E074.
- Paramètres : demi-largeurs 0,50 et 1 mm comme en E074 et E074b, plus des supports de
  4 et 8 périodes de la trame fine. Fenêtre de Hann pour Fourier, 6 bandes radiales et
  4 directions. Gabor à 3 échelles et 4 orientations. Ondelettes de Daubechies d'ordre 4
  sur 3 niveaux. Bandes au-delà de Nyquist écartées. Fenêtres trop courtes pour estimer
  une fréquence signalées et comptées.
- Métriques et critère : critère d'E074 inchangé, E061e et F-score de frontière à 0,50 mm
  au moins 0,90 dans chaque acquisition, une seule classe sur les témoins. Rapporter
  aussi 0,25 et 1 mm, la durée et la mémoire. Une représentation est retenue pour E077
  si elle passe plus de cas mixtes que le retrait affine d'E074b sans perdre de témoin
  uniforme réussi.
- Sorties : `runs/E076/`.
- État : non lancé.

### E077. Distinguer une impression d'une trame de même période

- Question : le résidu après retrait de la composante diffuse prédite, filtré par Gabor
  complexe, distingue-t-il un motif imprimé d'un relief de mêmes période et orientation ?
- Auteur et branche : à remplir au lancement.
- Données : développement. Plaque de 48 × 24 mm, période fine de 2 mm, orientations 0° et
  90°, pentes 2° et 7°, phases relatives 0, 0,7, 1,4, 2,1 et 2,8 radians. Contraste de
  peinture 0,08 et 0,72, puis 0,30 et 0,50. Six scènes : lisse unie, lisse imprimée,
  en relief unie, en relief imprimée, frontière de peinture seule, frontière de relief seul.
  Dômes `serre` et `ouvert`, puis dôme interne D77 (élévations 18°, 36° et 55°, décalage
  0,15 × π/5), qui rejoint le développement dès sa lecture. Le dôme réservé PR n'est pas utilisé.
- Graines : bruit 7701, 7702 et 7703. Partages de LED par parité (comme E074) et par
  secteurs d'azimut opposés (comme E075), sans numéro de LED dans la décision.
- Paramètres : filtres calculés séparément sur l'intensité linéaire, l'albédo estimé et le
  résidu. Ajustement diffus sur toutes les LED, puis sur une moitié avec mesure des résidus
  sur l'autre, rôles inversés. Défauts ajoutés un par un puis combinés : bruit additif,
  bruit proportionnel, saturation à 0,65, erreur de normale de 1,5°, ombre portée, reflet
  GGX α = 0,2, décalage d'un demi-pixel. Albédo exact en diagnostic, hors classement.
- Métriques et critère : séparation des quatre cas appariés, répétabilité du signe et de la
  phase entre les deux moitiés de LED, critère d'E074 sur les deux scènes à frontière.
  Rapporter le recouvrement des directions entre moitiés.
- Sorties : `runs/E077/`.
- État : non lancé tel quel. Dépend du choix de représentation d'E076. L'essai exploratoire E077a (voir plus
  bas) en a traité une partie, sans comparer les représentations d'E076.

### E078. Apport propre des fréquences face aux méthodes spatiales

- Question : le meilleur descripteur fréquentiel d'E076 et E077 apporte-t-il un gain par
  rapport à la couleur seule, au signal ponctuel, au voisinage d'E074 et à une simple
  fenêtre plus grande ?
- Données : développement. Plaques d'E076 et d'E077, surfaces cuvette et selle d'E069
  (graine des points 6901) pour le témoin géométrique.
- Graines : bruit 7801, 7802 et 7803. Partages des poses 7811 à 7813.
- Paramètres : même chaîne avec et sans le descripteur, aux mêmes échelles. Même
  procédure d'estimation de K pour tous les descripteurs comparables. E052 seulement
  sur l'expérience à deux finitions connues, sans conversion de son exactitude en score
  de segmentation. Variante grande échelle puis raffinement local rapportée à côté de la
  même sans raffinement.
- Métriques et critère : mIoU symétrique, ARI, K et F-score de frontière à 0,50 mm.
  Gain retenu si la mIoU symétrique moyenne augmente sans baisse d'ARI moyen ni nouvelle
  division sur les témoins uniformes.
- Sorties : `runs/E078/`.
- État : non lancé.

### E079. Ce que le découpage permet encore de retrouver (fiche préalable, résultats dans la fiche E079 S30 plus bas)

- Question : une fusion idéale pourrait-elle récupérer les matières après le découpage
  initial, et quel découpage perd le moins de frontières ?
- Données : développement. Cuvette et selle à 1 800 points (6901), inclusions d'E073 à
  3 000 points (7301), plan D0 et toit D3 de développement à tirer ici (7921 et 7922),
  plaques d'E074. Peintures A, B, gris et A2.
- Graines : bruit 7901, 7902 et 7903. Partages des poses 7911 à 7913.
- Paramètres : grille, superpixels compacts par position seule, couleur seule avec
  compacité, géométrie et réponse aux LED, puis leur combinaison. Régions de 10, 30 et 90
  points sur les surfaces, de 0,5, 1 et 2 mm sur les plaques, à nombre et distribution de
  tailles aussi proches que possible. Voisinages de surface sans traverser les parois.
  Couleur moyenne RVB et diffus ajusté et médiane hors reflet d'E070 et E070b, chacun
  avec effectif, dispersion et marque des valeurs interpolées.
- Métriques : borne A_max par point et par aire, rappel des frontières, IoU et rappel de
  chaque petite pièce après affectation majoritaire, fraction de régions mixtes, nombre
  de fragments par matière, nombre de régions et coût. Points sans avis exclus et comptés.
- Décision : règle du plan, sans seuil chiffré fixé à l'avance. Une frontière perdue dès
  ce stade oriente vers une échelle plus fine ou une redécoupe locale.
- Sorties : `runs/E079/`.
- État : fait le 2026-12-15, sous une fiche détaillée écrite avant calcul, qui précise et resserre
  celle-ci (une vue, plaques et surfaces seulement). Résultats dans la fiche « E079. S30, ce
  qu'une fusion parfaite retrouverait après le découpage », plus bas, et dans
  `fusion-ideale-e079.md`. Le palier sur photographie reste à faire.

### E080. Laisser l'albédo intervenir dans la fusion

- Question : à quel stade l'albédo améliore-t-il les regroupements et l'estimation de K ?
- Données : développement, mêmes scènes qu'E079 plus les secteurs d'E075 et deux disques
  disjoints de développement (manifeste).
- Graines : bruit 8001, 8002 et 8003. Partages des poses 8011 à 8013. Candidats distants
  sans tirage aléatoire.
- Paramètres : variantes A, B, C et D du plan. Partition initiale fixe pour comparer la
  fusion, redécoupe désactivée puis mesurée seule. Poids w_f, normalisation des d_f et
  règle d'arrêt fixés sur le développement dans le budget commun de huit réglages par
  variante. Comparaison à une règle qui pénalise le nombre de groupes. Témoins RVB seul
  et albédo seul avec K estimé.
- Métriques et critère : mIoU symétrique, ARI, K et erreur sur K, ARI A/B, A/gris et A/A2,
  journal des fusions et redécoupes. Comparer B à A et D à C pour le découpage, C à A et
  D à B pour la fusion.
- Sorties : `runs/E080/`.
- État : non lancé. E079 est fait en simulation (voir sa fiche), E080 peut partir de régions de 2 mm.

### E081. Combiner les deux idées et décider

- Question : l'association des quatre usages de l'albédo et de la signature fréquentielle
  améliore-t-elle les résultats sur des scènes inédites ?
- Données : sélection sur le développement, puis une seule ouverture du lot réservé
  (384 cas, familles F1 à F10 du manifeste).
- Graines : développement 8101 à 8103 (bruit) et 8111 à 8113 (poses). Lot réservé selon
  le manifeste : points 30001 à 30004, 30012 et 30013, bruit 30110, 30120 et 30130,
  poses 30301 à 30303.
- Paramètres : quatre usages de l'albédo × avec ou sans fréquences, d'abord dans la
  description des régions seule, puis aussi pour proposer des frontières. Témoins couleur,
  signature manuelle, E016, E037, E061 et E066 sur leurs entrées compatibles. SAMa sur les
  cas comparables du bilan, toute comparaison non faite étant nommée.
- Métriques : celles du plan, critère principal mIoU symétrique moyenne par objet, puis
  par famille, puis entre familles F1 à F8 à poids égaux. F9 et F10 à part.
- Règle de choix sur le développement et vérification réservée : celles du plan, sans
  changement. Commit du gel à inscrire ici avant la première lecture du lot.
- Sorties : `runs/E081/developpement/` et `runs/E081/reserve/`.
- État : non lancé. Lot réservé fermé.

### E082. Validation sur MARTINE

- Question : après gel, le résultat d'E081 se retrouve-t-il sur les objets réels réservés ?
- Données : roche, sphères et briques (témoins), cafetière à trois matières et chaussure en
  développement et en diagnostic, `plate` et `straw_hat` en d8 réservés depuis S29.
  Version des labels à inscrire au lancement.
- Graines : comme E068, permutation 8200, trois tirages à 6 000 points avec 2 000 communs
  (8201 à 8203), imbriqués dans trois tirages à 20 000 avec 8 000 communs. Partages des
  84 poses 8211 à 8213.
- Préalables : double relecture indépendante de l'assiette et du chapeau, sans prédictions
  affichées, accord mesuré avant arbitrage, zones sans avis conservées. Aucune note sur les
  préannotations v0. Gel du code, des poids, des graines et des seuils d'E081.
- Métriques : celles d'E081, plus l'IoU du ruban et les fausses frontières sur l'émail
  décoré. Cartes écrites avant l'ouverture des annotations.
- Sorties : `runs/E082/`.
- État : non lancé. Attend E081 et les relectures.

### E077a. S30, essai exploratoire, impression contre relief

- Avant calcul, 2026-12-15. Numéroté E077 à l'écriture, renommé E077a le même jour (décision de
  Mathis, voir le journal). Lancé avant E076 à la demande de Mathis. E076 n'est pas fait,
  la comparaison des représentations se fait donc ici sur ce seul cas. Plaque lambertienne
  de 48 × 24 mm d'E074, vue orthographique de dessus, deux dômes de 30 LED directionnelles
  d'E074. Relief : pente sinusoïdale de période P. Impression : albédo 0,4 × (1 + c cos)
  de même période et de même orientation. Le modèle 3D donné contient la courbure lente,
  jamais la trame. Lumières lointaines, sans ombre portée, interréflexion ni reflet.
- Scènes. Quatre uniformes appariées (lisse unie, lisse imprimée, relief uni, relief imprimé)
  et quatre à frontière en x = 0 : impression seule qui change sur lisse, impression seule
  qui change sur relief, relief seul qui change sous une impression continue, et le piège,
  lisse imprimée à gauche et relief uni à droite. La cible est la présence du relief.
- Facteurs croisés. Phase relative 0, π/2 et π. Pente maximale 3,5° et 7°. Orientation 0°
  et 30°. Courbure lente nulle ou de 5° à période 24 mm. Contraste d'impression 0,3 et 0,8.
  Deux dômes, pas de 0,25 et 0,50 mm. Bruit d'E074. Développement à P = 2 mm, graines
  7701 à 7703. Réserve à P = 1,6 et 2,4 mm, graines 7711 à 7713, lue une seule fois.
- Signaux. Intensité de chaque LED divisée par sa moyenne locale (gaussienne de 2 mm).
  Albédo estimé comme `matseg/albedo.py`, médiane sur les LED de I/(n·l) avec la normale
  du modèle. Résidu R = I − albédo × n·l, divisé par la même moyenne locale. Albédo exact
  en diagnostic seulement.
- Représentations, sans connaître P. Fourier local : fenêtre de Hann de 6 mm tous les
  0,5 mm, énergie par bande radiale et par quatre secteurs de direction. Gabor complexe :
  longueurs d'onde 1,2, 1,7, 2,4 et 3,4 mm, quatre orientations, réponse complexe et énergie.
  Ondelettes : Haar sans décimation, quatre niveaux, coefficients signés. Témoin E074b :
  covariance des pentes, retrait affine sur 1 mm. Pour chaque canal, deux mesures :
  énergie moyenne sur les LED (texture, aveugle à l'éclairage) et énergie de la part qui
  varie d'une LED à l'autre, moyennée sur 1 mm, maximum sur les canaux. Aucun numéro
  de LED n'intervient. Bandes au-delà de la fréquence de Nyquist écartées.
- Mesures. AUC présence du relief sur tous les pixels des scènes uniformes. Puis seuil
  unique sur le logarithme de chaque mesure, fixé sur le développement (meilleure
  exactitude équilibrée des scènes uniformes), appliqué tel quel à la réserve. Réussite
  d'une scène à frontière : nombre de classes juste, ARI ≥ 0,90 et F-score de frontière
  ≥ 0,90 à 0,50 mm. Réussite d'une scène sans changement de relief : une seule classe.
  Répétabilité : corrélation des cartes calculées sur deux moitiés de LED, alternées
  ou séparées par secteur d'azimut comme E075, avec albédo pris sur l'autre moitié pour
  le résidu.
- Faux reliefs, sur le piège et l'impression seule, P = 2 mm, 3,5°, π/2, c = 0,8,
  dôme serré, 0,25 mm, graines 7721 à 7723. Un défaut à la fois puis tous : bruit
  additif seul, bruit proportionnel seul, saturation, normale du modèle décalée de 1,5°,
  reflet spéculaire, recalage d'un pixel de la moitié des LED. Ombre portée non simulée.
- Critère de retenue proposé avant calcul : une mesure qui sépare l'impression du relief
  doit tenir AUC ≥ 0,95 sur la réserve et réussir le piège sans fausse frontière sur les
  scènes d'impression seule, mieux que l'énergie aveugle à l'éclairage et que le témoin E074b.

- Résultat E077a, 2026-12-15, calcul à `12d6338`, correctif d'agrégation des AUC et bilan à `9e485f5`,
  2 616 cas de développement et 5 208 de réserve. Commandes dans
  [le bilan](impression-et-relief-e077a.md#reproduire), sorties dans `runs/E077a/`, environ 3 h 30 sur
  quatre cœurs. [Bilan](impression-et-relief-e077a.md). La variation selon la LED sépare l'impression du relief,
  pas la fréquence : l'énergie aveugle à la LED donne une AUC impression contre relief de 0,000.
  Sur l'intensité brute, Gabor complexe atteint 1,000 sur la réserve et les ondelettes signées 0,998 à 1,000,
  l'énergie seule (Fourier, énergie de Gabor) 0,53 à 0,62. Sur le résidu, toutes les représentations
  atteignent 1,000, sans fausse frontière sur l'impression seule avec Gabor et Fourier (192/192).
  Les frontières sont trouvées mais débordent de 1 à 3 mm : piège réussi 233/1152 au mieux
  (ondelettes signées sur l'intensité, 216/1152 sur le résidu) contre 452/1152 pour le témoin E074b.
  Saturation et recalage d'un pixel font prendre l'impression pour du relief. Critère non tenu,
  aucune mesure fréquentielle retenue.
  Revoir le placement des frontières (E078) et normaliser par la couverture angulaire.

### E079. S30, ce qu'une fusion parfaite retrouverait après le découpage

- Avant calcul, 2026-12-15. Voie A du [plan S30](plan-s30-idees-mathis.md#e079-mesurer-ce-que-le-découpage-permet-encore-de-retrouver).
  Question : après un découpage en petites régions sur une vue, une fusion idéale, libre de
  réunir des régions distantes, pourrait-elle encore retrouver les matières ? Aucune fusion
  réelle, aucun nombre de matériaux donné au découpage. Les annotations servent seulement
  à noter la partition figée.
- Plaques d'E074, une vue orthographique. Deux dômes, pas de 0,25 et 0,50 mm, pentes de 2°
  et 7°, scène mixte (trame fine pour u ≥ 0), rotation 0 et 1, soit 16 configurations.
  Peintures A, B, gris et A2 d'E074, plus C (limite de couleur confondue avec u = 0)
  et D (limite décalée de 2 mm, u = 2). Graines de bruit 7901 à 7903.
- Surfaces d'E069, cuvette et selle, 40 000 points uniformes en aire (graine 7904), une seule
  caméra à 70° d'élévation (azimut 0,6 rad) avec ses 30 LED du dispositif d'E069. Normale
  décalée de 1,5°, bruit et plafond de 0,65 comme la condition « large ». Points cachés de
  la caméra exclus et comptés. Trois familles. Deux finitions (α 0,08 et 0,34, limite d'E069)
  sous A, B, gris, A2, C (couleur = matière) et D (limite de couleur décalée de 3 mm).
  Inclusions d'E073 (mate dans brillant et l'inverse) à 0,3, 1, 3 et 10 % des points autour
  de (6, −9), sous A, B et gris. Trois matières (α 0,08, 0,18, 0,34) en secteurs de 120°,
  trois couleurs en secteurs tournés de 60°, sous « croisé » et gris. Graines 7901 à 7903.
- Découpages, tous figés avant notation : grille de cellules carrées de côté S dans le plan,
  puis k-moyennes compactes de type SLIC sur la position seule, position et RVB moyen
  des images, position et diffus ajusté (moindres carrés lambertiens), position et médiane
  hors reflet (E070b, plus de 22° du miroir, cosinus supérieur à 0,25), position, normale
  du modèle et réponse aux LED normée, puis la combinaison position, médiane, normale et
  réponse. Côtés S de 1, 2 et 4 mm sur les plaques, de 2, 4 et 8 mm sur les surfaces.
  Distance D² = |Δp|²/S² + Σ_f |Δx_f|²/(F σ_f²), σ_f² variance totale de la famille f sur la
  vue, F nombre de familles. Même compacité pour tous, dix itérations, centres initiaux
  au centre de la grille, aucun réglage. Les composantes non connexes deviennent des
  régions distinctes, les petites régions sont conservées. Graphe à quatre voisins sur les
  plaques, huit plus proches voisins en 3D sur les surfaces, qui sont des graphes de hauteur
  sans paroi. Moins de trois mesures valides : couleur prise au point mesuré le plus proche,
  marquée et comptée.
- Mesures par acquisition : A_max, puis après affectation majoritaire IoU et rappel de chaque
  matière, mIoU symétrique et ARI, rappel des limites de la carte majoritaire et de la partition
  à 0,50 mm (0,25 et 1 mm en sensibilité), part des régions mixtes et de leur aire, fragments
  par matière, nombre de régions, tailles médiane, p10 et p90, durée.
- Critère fixé avant calcul. Un découpage conserve une configuration si, dans chaque
  acquisition, A_max ≥ 0,97, rappel des limites majoritaires ≥ 0,90 à 0,50 mm et rappel
  de chaque matière ≥ 0,50 après affectation majoritaire. Pour les inclusions, donner la plus
  petite taille conservée. Comparer les découpages à S égal et publier nombre de régions
  et durée. Les témoins uniformes ont A_max = 1 par construction et ne sont pas notés ici.
- Précisions ajoutées après un essai de mise au point sur quatre acquisitions, avant la
  production. Sur les plaques, la limite u = 0 tombait exactement sur une ligne de la grille
  et rendait la borne triviale. L'origine de la grille et des centres initiaux est décalée
  de 0,37 S sur tous les jeux. Les plaques n'ont qu'un canal et pas de reflet. Leur normale
  de référence est constante, donc « géométrie et LED » s'y réduit à la réponse aux LED, et
  la règle des 22° (qui écarterait toutes les LED du dôme serré) n'y est pas appliquée.
  Sur les surfaces, la règle hors reflet est celle du code d'E070b : angle entre demi-vecteur
  et normale estimée supérieur à 22°. Aucun seuil ni poids modifié.

- Production à `282b0b2`, notation et synthèse à `03febfa`, depuis le dossier de la méthode :
  `uv run python -m matseg.fusion_ideale_s30 predire --travailleurs 4`, puis `noter` et
  `synthese`. 480 acquisitions, 10 080 partitions, 20 min sur 4 cœurs. Sorties dans
  `runs/E079/`. [Rapport](fusion-ideale-e079.md).

- Résultat E079, A_max au moins 0,958 partout, 0,992 à 0,996 avec des régions de 2 mm sur
  les surfaces. Le critère complet n'est tenu sur les surfaces que par les découpages qui
  suivent une différence mesurée : couleur confondue avec la matière, ou estimation du
  diffus sous peinture grise. Celle-ci garde la trace du lobe mat (0,393 contre 0,383 pour
  un albédo vrai de 0,38). Sans couleur utile, rappel des limites de 0,56 à 0,50 mm avec
  des régions de 2 mm. Une peinture décalée de 3 mm ramène ce rappel à 0,01 à 8 mm. Une
  inclusion de 0,3 % disparaît dès 8 mm sauf sous peinture grise. Sur les plaques, seule
  la réponse aux LED suit le relief à 4 mm (8 à 14 configurations sur 16, contre 0), avec
  2,6 fois plus de régions. Suite dans E080 : partir de 2 mm, tester la redécoupe sur la
  peinture décalée et les petites pièces, juger l'albédo sous peinture unie et contrastée.

### E083. S30, test falsifiable sur les signatures angulaires denses par petites régions

- Avant calcul, 2026-12-20. Suite à l'arrêt de la V1 de `methode-reseau-voisinage` (tag
  `reseau-voisinage-v1-arret`) et au choix de mutualiser l'effort dans le plan S30.
  Note de transparence : la V1 de `reseau-voisinage` avait déjà observé `plate` et
  `s03_croisement` (en E003). `plate` et `straw_hat` restent fermés ici (réservés à E082).
- Question : la mutualisation des observations angulaires dans de petites régions compactes
  de 2 mm améliore-t-elle une segmentation à K inconnu, comparée au point seul et à la
  couleur, sans découper les matériaux uniformes ni effacer les petites régions ?
- Périmètre figé avant calcul : tout en d8, pose 0 cible, `V = 1` puis `V = 8` (sélection
  angulaire déterministe farthest-point), toutes les LED valides (exclusions retirées,
  ombres portées Embree, `nl >= 0,25`, `nv >= 0,20`, saturation `0,90`).
  Calibration exclusivement hors banc sur `martine/rock` d8 (échelle robuste `s` des
  résidus diffus à `theta_h >= 25°` et pénalité `lambda = 1,10 max_{k=2..6} (D_1 - D_k)/(k-1)`
  de `J_K = D_K + lambda (K - 1)` pour `K` de 1 à 6).
  Évaluation gelée sur `s01_sphere_coupee`, `s03_croisement`, `s02c_bande`, `s04_facettes`,
  `s06b_rugosite_variable` (`synthetic-cluster`) et `moka_pot` (`martine`).
- Quatre variantes : témoin constant, couleur moyenne RVB sur régions 2 mm, signature
  angulaire ponctuelle (3 tranches `[0,7[`, `[7,15[`, `[15,25[` en `asinh(excès / s)` avec
  valeurs manquantes), et **angulaire régionale 2 mm** (candidate principale). Une grille
  compacte de 1 mm sert uniquement au diagnostic de conservation (`A_max`, `IoU*_c`).
- Séparation stricte en 3 commandes (`calibrer`, `predire`, `noter`) avec garde runtime
  `sys.addaudithook` interdisant l'ouverture de `verite/` hors `noter`.
- Critères figés avant calcul :
  - **GO** : `K = 1` sur `s04` et `s06b` à V1 et V8, `ARI >= 0,30` sur `s01` et `s03` à V8,
    `ARI moyen >= 0,15` sur `s01`/`s03` à V1 sans carte constante, gain moyen V8 `>= +0,05`
    face au meilleur témoin non trivial par scène, `IoU_bande >= 0,25` sur `s02c` à V8,
    `K >= 2` et `ARI >= 0,20` sur `moka_pot` à V8, couverture 100 % du masque (Q16).
  - **STOP** : à V8, `ARI < 0,10` sur `s01` et `s03` sans gain `>= +0,05`, ou aucune
    amélioration face au point seul sur `s01`, `s03`, `IoU_bande` et `moka_pot`.
  - **PIVOT** : tout cas intermédiaire, orienté par `IoU*_bande` et les diagnostics.
- Code : `matseg/e083_signatures_denses.py`, tests `tests/test_e083.py`. Sorties : `runs/E083/`.
- Résultat E083, 2026-12-20, commit gelé `a40d40d`, commandes `calibrer`, `predire`, `noter` en `7 min 54 s` sur CPU
  (`verite_open_count = 0`). Rapport détaillé : [e083-signatures-denses.md](e083-signatures-denses.md).
  Verdict automatique : **`PIVOT`**.
  - Conservation du découpage 2 mm : `s01` `A_max = 0,9959` (`IoU* >= 0,990`), `s03` `0,9971` (`>= 0,971`),
    `s02c_bande` `0,9941` (**`IoU*_bande = 0,786`**, `0,900` à 1 mm), `moka_pot` `0,9986` (**`IoU*_laiton = 0,986`**,
    `0,993` à 1 mm). La couverture `< 7°` passe de `55,7 %` à `88,9 %` sur `moka_pot` (`V = 8`).
  - Scores `regional_2mm` (`V = 8`) : `s01` `K = 2/2`, `ARI = 0,312`, `mSym = 0,638`, `F1_b1 = 0,213` (contre `0,294`
    et `0,107` au point seul, `0,000` en couleur), `s03` `K = 2/3`, `ARI = 0,495`, `mSym = 0,482`, `F1_b1 = 0,496`
    (contre `0,528` et `0,273` au point seul, `0,464` en couleur), `s06b` `K = 1/1` (`ARI = 1,000`), `s02c` `K = 1/2`
    (`IoU_bande = 0`), `s04` `K = 3/1`, `moka_pot` `K = 2/3` (`ARI = -0,015`). À `V = 1`, `NoSig = 43` à `50 %` laisse
    `s01`/`s03`/`s02c` à `K = 1`.
  - Conclusion : le découpage dense 2 mm est validé (il conserve les pièces fines comme la bande 3 mm et le laiton),
    mais le k-means global écrase les classes minoritaires, l'excès gris brut fuit sur `s04_facettes` et `moka_pot`
    demande calibration des gains LED, gestion de la saturation métallique et chromaticité RVB. Suite dans E084.

### E084. Pivot post-E083, fusion RAG bi-étage et VarPro sur régions denses 2 mm (variantes S30 A à D)

- Avant calcul, 2026-12-21. Suite au verdict `PIVOT` d'E083 (`a40d40d`) et en préparation de la voie dense d'E080.
  `plate` et `straw_hat` restent strictement fermés (réservés à E082) et le lot réservé S30 (graines 30001 à 30999)
  n'est pas touché.
- Question : sur le découpage dense en régions compactes de 2 mm validé par E083, le remplacement du k-means global par
  une photométrie corrigée P8 (gains LED calibrés, réflectance spéculaire géométriquement corrigée à 2 plis disjoints,
  pics saturés comptés avec borne basse physique, chromaticité spéculaire Q14) et une fusion locale RAG-1 (avec test de
  dérive continue et dissolution des coutures mixtes) puis non locale RAG-2 résout-il les trois verrous d'E083
  (`s02c_bande`, `s04_facettes`, `moka_pot`) tout en gardant `K = 1` sur `s06b` et une couverture à 100 % (Q16) ?
- Protocole figé avant calcul :
  - Tout en `d8`, pose cible `0`, `V = 1` et `V = 8` (mêmes poses déterministes qu'E083), toutes les LED valides
    (exclusions retirées, ombres Embree, `nl >= 0,25`, `nv >= 0,20`, saturation `0,90`).
  - Échelle absolue et balance des blancs LED issues exclusivement de la calibration sphères MARTINE E013
    (`matseg.echelle.ECHELLE_RVB`), plus auto-centrage de la teinte LED résiduelle sur les régions diélectriques.
  - Calibration des seuils (`tau_loc`, `tau_glob`, `poids_albedo`, `lambda_couleur`) exclusivement hors banc sur
    `martine/rock` d8 (`verite/` bloqué en runtime par `GARDE_VERITE` couvrant `open`, chemins relatifs, `OpenEXR.File`
    et `lire_exr`).
  - Variantes S30 : `A` (découpage `geo`, fusion sans albédo), `B` (`geo_albedo`, fusion sans albédo), `C` (`geo`,
    fusion avec albédo borné), `D` (`geo_albedo`, fusion avec albédo borné), face aux témoins `constante` et `couleur`
    (k-means CIELab calibré sur `rock`).
  - Évaluation gelée sur `s01_sphere_coupee`, `s03_croisement`, `s02c_bande`, `s04_facettes`, `s06a_reflets`,
    `s06b_rugosite_variable`, `s07_bol` (`synthetic-cluster`) et `moka_pot` (`martine`), plus `rock` rapporté à part
    comme contrôle de calibration. Métriques `donnees.evaluation` (`mIoU` hongrois, `mIoU` symétrique, `ARI`, `NMI`,
    `F1` frontières tolérances 1 et 2 sans `purete`, couverture GT Q16, conservation `A_max` et `IoU*`).
- Code : `matseg/types_regions.py`, `matseg/photometrie_dense.py`, `matseg/fusion_rag_dense.py`,
  `matseg/e080_fusion_regions.py`, script cluster `cluster/e080_vulcan.sbatch`.
  Tests : `tests/test_photometrie_dense.py`, `tests/test_fusion_rag_dense.py`, `tests/test_e080_eval.py`,
  `tests/test_e080_integration.py` (57 tests verts avec E083, zéro `RuntimeWarning`).
- Sorties : `runs/E080/` (`E084a`), `runs/E080b/` (`E084b`), `runs/E080c/` (`E084c`) avec `calibration.json`,
  `predictions_manifest.json`, `notes.json` et `18` planches 5 panneaux par essai.
- Commande exacte (depuis `methode-ajustement-physique/`, `MATERIALS_SEG_DATA` défini, `0` lecture de `verite/`) :

  ```bash
  uv run python -m matseg.e080_fusion_regions tout --sortie runs/E080c --cache-dir runs/E080/cache
  ```

- Résultats mesurés (2026-12-21, rapport détaillé dans [e084-fusion-regions-denses.md](e084-fusion-regions-denses.md),
  couverture GT Q16 à `1,000` et `rock` à `K = 1` partout) :
  - **`E084a` (`fd7884b`, `16 min 15 s` sans cache)** : `rock` V8 gonfle `tau_loc = 19,33 / 21,62` (rétro-diffusion
    rugueuse Oren-Nayar), éteignant `s01`, `s03`, `s02c` et `s07_bol` à `V = 8` (`D : ARI moy = 0,118`). À `V = 1`, `C`
    atteint `ARI moy = 0,400`, `mIoU = 0,538`, `mSym = 0,499` (`s01 : ARI = 0,969`, `moka_pot : ARI = 0,894`,
    `mIoU = 0,953`, `laiton = 1,000`).
  - **`E084b` (`7f00574`, `9 min 52 s` depuis cache, meilleur équilibre global à `V = 8`)** : séparation `lam[b]` /
    `gamma[b]` et plancher diffus spatial ramènent `tau_loc` à `8,035 / 8,363` (`1` itération). Moyennes multi-matériaux
    `V = 8` : `A` `ARI = 0,255` (`mIoU = 0,486`), `B` `0,515` (`0,724`), `C` `0,257` (`0,487`), **`D` `0,537`
    (`mIoU = 0,727`, `mSym = 0,616`, `F1_b1 = 0,366`, `F1_b2 = 0,382`)** contre `couleur` `0,301 / 0,489`. Par scène en
    `D` (`V = 8`) : `s03 = 0,930` (`K = 3/3`, `mSym = 0,926`), `s02c = 0,799` (`K = 2/2`, `IoU_bande = 0,671`,
    `F1_b1 = 0,772`), `s07_bol = 0,778` (`K = 2/2`), `s06a` (`IoU_or = 0,946`, `IoU_acier = 0,787`), `s06b = 1,000`
    (`K = 1/1`), `s04` (`mIoU = 0,999`, `K = 3/1`, 2 éclats de bord de `11` et `20 px`), `s01` (`K = 1/2`), `moka_pot`
    (`laiton = 1,000`, `plastique = 0,780`, aluminium scindé sur sa ceinture physique médiane). À `V = 1` : `moka_pot D`
    obtient **`K = 3/3`, `ARI = 0,808`, `mIoU = 0,903`, `mSym = 0,903`** (`alu = 0,969`, `plastique = 0,741`,
    `laiton = 1,000`) et `s01 D` **`K = 2/2`, `ARI = 0,826`, `mSym = 0,911`**.
  - **`E084c` (`3983e53`, `9 min 04 s` depuis cache)** : moyenne disjointe `m_grp` dans `s2d` et `gamma[b]` restreint à
    `< 15°` (`tau_loc = 8,236 / 8,393`). Améliore nettement la variante **`A` sans albédo** à `V = 8` (`ARI moy = 0,307`,
    `mIoU = 0,534`, devant `couleur`), qui obtient sur `moka_pot` réel **`mIoU = 0,954`, `ARI = 0,674`** (`alu = 0,919`,
    `plastique = 0,976`, `laiton = 0,968`). La variante `D` passe à `ARI moy = 0,522`, `mIoU = 0,682`, `mSym = 0,563`.
- Conclusion et suite : les trois verrous d'E083 sont levés sans entraînement GPU, avec un gain massif de `geo_albedo`
  (`B` contre `A`, `D` contre `C`) et un premier palier solide à une vue sur photos réelles. Restent ouverts : calibrer
  `tau_loc` sans dépendre du seul maximum extrême `max_local` sur `rock` (qui bloque `s01` à `V = 8`), nettoyer les
  micro-fragments de bord sur `s04`, puis tester `--micro-pentes` sur `sneakers`/`s09` en `d4` et le vote 3D sur Vulcan.

### E085 (jalon 1). Photométrie dense P8, calibration quantiles + sphères, RAG-1 anti-fuite et recoloration

- Question ou hypothèse : remplacer la calibration par `max_local` par des quantiles vérifiés en boucle fermée sur
  `rock` et les deux sphères MARTINE, ajouter une porte conducteur sur `f0`, une porte de censure physique sur la
  saturation par tranche, un jitter inter-plis étendu aux métaux brossés et un RAG-1 anti-fuite débloque-t-il `s01`
  à `V = 8`, `s04`, `s06a`, `moka_pot` et le régime `V = 1` sans aucun réglage sur les scènes d'évaluation ?
- Auteur et branche : `feat/e085-phys-dense` (partie de `methode/ajustement-physique` `9552ec7`).
- Données : `martine/rock` d8, sphères `derived/spheres/{lambertian_d4,specular_d4}` (calibration hors banc uniquement),
  6 scènes multi-matériaux (`s01_sphere_coupee`, `s03_croisement`, `s02c_bande`, `s06a_reflets`, `s07_bol`,
  `martine/moka_pot` v1) et 2 témoins homogènes non vus (`s04_facettes`, `s06b_rugosite_variable`) en d8, pose 0.
  `plate`, `straw_hat` et S30 strictement fermés et bloqués par `GARDE_VERITE` dès l'import (`verite_open_count = 0`).
- Commandes exactes (depuis `methode-ajustement-physique/`, avec `MATERIALS_SEG_DATA` pointant sur la racine locale) :
  - `uv run pytest tests/test_photometrie_dense.py tests/test_fusion_rag_dense.py tests/test_e080_eval.py tests/test_e080_integration.py -q`
  - `uv run python -u -m matseg.e080_fusion_regions tout --sortie runs/E085_m1b --cache-dir runs/E085_cache_v3`
  - `uv run python -u -m matseg.e080_fusion_regions recoloration --sortie runs/E085_m1b --vues 8`
- Sorties : `runs/E085_m1b/{calibration.json,predictions_manifest.json,notes.json,recoloration_s03_v8.json,figures/}`.
- Résultats mesurés (2026-12-21, métriques exactes `donnees.evaluation` sur `gt_annote = (gt > 0) & (gt < 255)` sans
  filtre `purete`, couverture Q16 = 1,000 partout, `verite_open_count = 0`, 0 USD GPU) :
  - **Calibration dynamique P8** : `echelle_rvb = [0,1722, 0,2008, 0,2881]` (mesurée sur les sphères), `spheres_separees
    = 1,0` à `V = 1` (`sep = 3,72 / 4,53`) et `V = 8` (`sep = 3,44 / 3,55`). Seuils `V = 8` : `geo` `tau_loc = 3,844,
    tau_glob = 7,509`, `geo_albedo` `tau_loc = 5,166, tau_glob = 9,025`. Seuils `V = 1` : `geo` `tau_loc = 3,598,
    tau_glob = 5,928`, `geo_albedo` `tau_loc = 5,099, tau_glob = 12,163`.
  - **6 scènes multi-matériaux à `V = 8`** :
    - `A` (sans albédo) : **`ARI = 0,640`, `mIoU = 0,751`, `mSym = 0,621`, `F1_b1 = 0,491`** (`s01 = 0,962 [K=2/2]`,
      `s03 = 0,612 [K=3/3]`, `s02c = 0,736 [K=2/2, bande=0,604]`, **`s06a = 0,880 [mIoU=0,840, cls1=0,954, cls2=0,880,
      cls3=0,882, acier=0,710, or=0,772]`**, `s07_bol = 0,000 [K=1/2]`, `moka_pot = 0,651 [mIoU=0,903, alu=0,910,
      plastique=0,814, laiton=0,986]`).
    - `B` : `ARI = 0,601`, `mIoU = 0,737`, `mSym = 0,638` (`s01 = 0,975 [K=2/2]`, `s02c = 0,784 [bande=0,664]`, `s06a
      K=5/5 [or=0,859, acier=0,731]`, **`moka_pot mIoU = 0,949 [alu=0,928, plastique=0,942, laiton=0,979]`**).
    - `C` : `ARI = 0,631`, `mIoU = 0,749`, `mSym = 0,605` (recoloration `s03` : **`K = 3/3`, `|Delta ARI| = 0,0058`**).
    - `D` : `ARI = 0,582`, `mIoU = 0,726`, `mSym = 0,635` (`s01 = 0,977 [K=2/2, F1_b1=0,886]`, `s02c = 0,797 [K=2/2,
      bande=0,681, F1_b1=0,878]`, `s06a K=5/5 [or=0,861]`).
  - **6 scènes multi-matériaux à `V = 1`** :
    - `A` (sans albédo) : **`ARI = 0,377`, `mIoU = 0,547`, `mSym = 0,446`, `F1_b1 = 0,233`** (`s07_bol = 0,960 [K=2/2,
      mSym=0,980, F1_b1=0,780]`, **`moka_pot = 0,752 [mIoU=0,923, alu=0,942, plastique=0,855, laiton=0,972]`**,
      `s06a = 0,371`, `s01 = 0,179`, `s03 = 0,000`, `s02c = 0,000`). En `C`, `s01 V=1` atteint **`ARI = 0,842`**.
      En `B` et `D`, `s07_bol V=1` atteint **`K = 2/2, ARI = 0,967, mSym = 0,983, F1_b1 = 0,796`**.
  - **Témoins homogènes** : à `V = 1`, `A` et `B` tiennent **`5/5` à `K = 1/1`** (`rock`, `lambertian`, `specular`, `s04`,
    `s06b`). À `V = 8`, `rock`, `lambertian`, `specular` sont `K = 1/1` partout, `s04` est `K = 1/1` en `A`/`C`
    (`mIoU = 1,000` en `B`/`D` avec 1 micro-éclat), `s06b` est `K = 1/1` en `B`/`D` (`mIoU = 0,986` en `A`/`C`).
  - **Recoloration `s03_croisement` (`V = 8`, permutation diffuse équilibrée en blanc avant extraction)** : `C` valide
    (`K = 3/3`, `|Delta ARI| = 0,0058 <= 0,02`), `A` donne `K = 3/3, |Delta ARI| = 0,0379`, `B`/`D` varient
    (`0,62 -> 0,91 / 0,98`) car `tau_glob = 9,02` laisse `s03` sur une bascule de fusion RAG-2.
- Conclusion et suite : jalon 1 validé sans entraînement GPU ni données externes, avec un net saut sur `s01`, `s06a`,
  `moka_pot` et `V = 1`. Suite immédiate : comprendre et corriger l'îlot de bord déconnecté sur `rock` V8 (qui gonfle
  `tau_glob` à `7,51` et casse `s07_bol` à `V = 8` ainsi que la stabilité de `s03`), puis activer et enrichir
  `--micro-pentes` sur `sneakers` d4 (jalon 2) et porter la cohérence 3D multi-vues + scripts Vulcan (jalon 3).

### E085 (jalon 1b). Divergence symétrique invariante en taille, plafond additif `lam[b]` et séparation stricte des sphères

- Question ou hypothèse : plafonner la surdispersion additive `lam[b]` des tranches étroites par le fond diffus, rendre
  le modèle conjoint de `_divergence` exactement symétrique et invariant vis-à-vis du rapport d'aires `W0 / W1`, absorber
  les lambeaux rasants de silhouette (`< 0,5 %` d'observations `< 8 deg`) et corriger la boucle de calibration permet-il
  d'obtenir `spheres_separees = 1,0` strict (`sep_glob > max(tau_loc, tau_glob)` sans repli `ratio_pic`) tout en
  débloquant `s07_bol` à `V = 8` et en améliorant la moyenne multi-matériaux ?
- Auteur et branche : `feat/e085-phys-dense` (suite de `d13177e`).
- Données : mêmes scènes d8 et sphères MARTINE que `E085 (jalon 1)`, `plate`, `straw_hat` et S30 bloqués (`verite_open_count = 0`).
- Commandes exactes (depuis `methode-ajustement-physique/`, `$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"`) :
  - `uv run pytest tests/test_photometrie_dense.py tests/test_fusion_rag_dense.py tests/test_e080_eval.py tests/test_e080_integration.py -q`
  - `uv run python -u -m matseg.e080_fusion_regions calibrer --sortie runs/E085_m1f --cache-dir runs/E085_cache_v3 --vues 1 8 --variantes A B C D`
  - `uv run python -u -m matseg.e080_fusion_regions predire --sortie runs/E085_m1f --cache-dir runs/E085_cache_v3 --vues 1 8 --variantes A B C D`
  - `uv run python -u -m matseg.e080_fusion_regions noter --sortie runs/E085_m1f --vues 1 8 --variantes A B C D`
  - `uv run python -u -m matseg.e080_fusion_regions recoloration --sortie runs/E085_m1f --cache-dir runs/E085_cache_v3 --vues 8 --variantes A B C D`
- Sorties : `runs/E085_m1f/{calibration.json,predictions_manifest.json,notes.json,recoloration_s03_v8.json}`.
- Résultats mesurés (2026-12-21, `donnees.evaluation` sur `gt_annote` sans `purete`, couverture Q16 = `1,000`, `verite_open_count = 0`, 0 USD GPU) :
  - **Calibration stricte (8/8 `spheres_separees = 1,0`, 0 avertissement)** :
    - `V = 1` : `geo` `tau_loc = 2,546, tau_glob = 2,864, sep = 5,582` (`ratio_pic = 3,683`), `geo_albedo` `tau_loc = 2,709, tau_glob = 3,047, sep = 5,432` (`ratio_pic = 3,662`).
    - `V = 8` : `geo` `tau_loc = 3,772, tau_glob = 3,772, sep = 4,694` (`ratio_pic = 3,436`), `geo_albedo` `tau_loc = 3,694, tau_glob = 4,104, sep = 4,966` (`ratio_pic = 3,423`).
  - **6 scènes multi-matériaux à `V = 8`** :
    - `D` : **`ARI = 0,763`, `mIoU = 0,829`, `mSym = 0,645`, `F1_b1 = 0,523`** (`5/5` homogènes `K = 1/1`, plancher `0,644` : `s01 = 0,972 [K=2/2, F1=0,875]`, `s03 = 0,854 [K=3/3, mSym=0,864]`, `s02c = 0,682 [F1=0,867]`, `s06a = 0,755 [or=0,852]`, `s07_bol = 0,673 [K=2/2, mSym=0,829]`, `moka_pot = 0,644 [alu=0,909, plastique=0,787]`).
    - `B` (sans albédo) : **`ARI = 0,708`, `mIoU = 0,796`, `mSym = 0,646`, `F1_b1 = 0,502`** (`5/5` homogènes `K = 1/1`, `s01 = 0,968`, `s03 = 0,858 [K=3/3]`, `s02c = 0,730 [bande=0,595]`, `s06a = 0,880 [mIoU=0,849]`, `s07_bol = 0,668 [K=2/2]`, `moka_pot = 0,142`).
    - `C` : `ARI = 0,704`, `mIoU = 0,819`, `mSym = 0,625`, `F1_b1 = 0,506` (`s03 = 0,935`, `s02c = 0,716 [K=2/2]`, `moka_pot laiton = 0,986`).
    - `A` (sans albédo) : `ARI = 0,661`, `mIoU = 0,811`, `mSym = 0,644`, `F1_b1 = 0,484` (**`s06a = 0,894 [mIoU=0,852, F1=0,773]`**, `s02c = 0,724 [K=2/2, F1=0,850]`, `s07_bol = 0,667 [K=2/2]`, `moka_pot laiton = 0,986`).
  - **6 scènes multi-matériaux à `V = 1`** :
    - `D` : **`ARI = 0,480`, `mIoU = 0,617`, `mSym = 0,520`, `F1_b1 = 0,284`** (`5/5` homogènes `K = 1/1`, `s07_bol = 0,964 [K=2/2, mSym=0,982, F1=0,796]`, `s01 = 0,794`, `s03 = 0,757`, `s06a = 0,436`, `moka_pot laiton = 0,972`).
    - `B` (sans albédo) : **`ARI = 0,383`, `mIoU = 0,571`, `mSym = 0,464`** (`5/5` homogènes `K = 1/1`, `s01 = 0,884`, `s07_bol = 0,964`, `s06a = 0,473`).
  - **Recoloration `s03_croisement` (`V = 8`)** : `A` `K = 5/5, |Delta ARI| = 0,0332` (`ari_orig_vs_recol = 0,909`), `B` `K = 3/3, 0,858 -> 0,580`, `C` `0,935 -> 0,758`, `D` `K = 3/3, 0,854 -> 0,567` (non validée, `<= 0,02` non atteint sur `E085_m1f`).
- Conclusion et suite : net gain de `+0,123` ARI à `V = 8` (`0,640 -> 0,763`, plancher `0,644`), `+0,103` ARI à `V = 1`
  (`0,377 -> 0,480`), séparation stricte des sphères validée sur `8/8` configurations et `5/5` témoins homogènes
  `K = 1/1` en `B` et `D` aux deux régimes. Enchaîner directement sur le jalon 2 (`--micro-pentes` multi-échelles +
  harmoniques `O(2)` sur `sneakers` d4 avec calibration appariée `rock --micro-pentes`) et le jalon 3 (cohérence 3D
  multi-vues P7, test P8 multi-bancs et scripts Vulcan hors ligne).

### E085 (jalons 2 et 3). Micro-relief analytique O(2) en d4, cohérence 3D multi-vues P7, test P8 et Vulcan

- Question ou hypothèse : étendre `--micro-pentes` (F1-4 hors reflet) à `12` descripteurs `O(2)` multi-échelles avec
  plancher systématique non décroissant et porte d'énergie directionnelle permet-il de segmenter `sneakers` d4 sous
  calibration appariée `rock --micro-pentes` tout en gardant `spheres_separees = 1,0` strict, et la segmentation
  obtenue reste-t-elle cohérente en 3D sur 4 poses jusqu'à `61 deg` (P7) ?
- Auteur et branche : `feat/e085-phys-dense` (suite de `29c9d90`).
- Données : calibration appariée sur `martine/rock` d8 et sphères `lambertian`/`specular` d4, évaluation sur
  `martine/sneakers` d4 (`15` classes visibles à la pose `0`, `16` à la pose `75`, pixels `255` exclus) et cohérence 3D
  sur `s01_sphere_coupee`, `s03_croisement`, `martine/moka_pot` d8 et `martine/sneakers` d4. `plate`, `straw_hat` et
  S30 bloqués (`verite_open_count = 0`, `verite_open_count_3d = 0`).
- Commandes exactes (depuis `methode-ajustement-physique/`, avec `MATERIALS_SEG_DATA` défini) :
  - `uv run pytest tests/test_photometrie_dense.py tests/test_fusion_rag_dense.py tests/test_e080_eval.py tests/test_e080_integration.py tests/test_vulcan_scripts.py -q`
  - `uv run python -u -m matseg.e080_fusion_regions calibrer --sortie runs/E085_m2d --vues 8 --variantes A B C D --micro-pentes --cache-dir runs/E085_cache_m2`
  - `uv run python -u -m matseg.e080_fusion_regions predire --sortie runs/E085_m2d --scenes rock sneakers --vues 8 --variantes A B C D --micro-pentes --cache-dir runs/E085_cache_m2`
  - `uv run python -u -m matseg.e080_fusion_regions noter --sortie runs/E085_m2d`
  - `uv run python -u -m matseg.e080_fusion_regions coherence3d --sortie runs/E085_m1f --scenes s01_sphere_coupee --vues 8 --variantes D --cache-dir runs/E085_cache_v3`
  - `uv run python -u -m matseg.e080_fusion_regions coherence3d --sortie runs/E085_m1f --scenes s03_croisement --vues 8 --variantes D --cache-dir runs/E085_cache_v3`
  - `uv run python -u -m matseg.e080_fusion_regions coherence3d --sortie runs/E085_m1f --scenes moka_pot --vues 8 --variantes D --cache-dir runs/E085_cache_v3`
  - `uv run python -u -m matseg.e080_fusion_regions coherence3d --sortie runs/E085_m2d --scenes sneakers --vues 8 --variantes C --cache-dir runs/E085_cache_m2`
- Sorties : `runs/E085_m2d/{calibration.json,predictions_manifest.json,notes.json,coherence3d_sneakers_v8_C.json}` et
  `runs/E085_m1f/coherence3d_{s01_sphere_coupee,s03_croisement,moka_pot}_v8_D.json`.
- Résultats mesurés (2026-12-21, rapport complet dans [e085-photometrie-dense-relief.md](e085-photometrie-dense-relief.md),
  `67/67` tests verts, `0` avertissement, `verite_open_count = 0`, `0,00` USD GPU) :
  - **Calibration appariée `--micro-pentes` (`4/4` `spheres_separees = 1,0`)** : `geo` `tau_loc = 3,094`,
    `tau_glob = 3,867`, `sep = 4,694` (`2` itérations), `geo_albedo` `tau_loc = 3,777`, `tau_glob = 3,777`,
    `sep = 4,966` (`1` itération). `rock` sort à `K = 1/1` sur `A` à `D`.
  - **`sneakers` d4 (`501 665` px notés, `5 261` px `255` exclus, `A_max = 0,9746 / 0,9859`, couverture `1,000`)** :
    - `A` (0 albédo) : **`K = 15/15`, `ARI = 0,183` (`ARI_pur = 0,208`), `NMI = 0,382`, `mIoU = 0,111`,
      `mSym = 0,111`, `F1_b1 = 0,247`, `F1_b2 = 0,369`** (`cls 6 = 0,490`, `cls 2 = 0,423`, `cls 1 = 0,371`).
    - `C` : `K = 18/15`, `ARI = 0,174`, `NMI = 0,386`, `mIoU = 0,113`, `mSym = 0,095`, `F1_b1 = 0,267`, `F1_b2 = 0,383`.
    - `B` : `K = 23/15`, `ARI = 0,081`, `NMI = 0,337`, `mIoU = 0,117`, `F1_b1 = 0,273`, `F1_b2 = 0,372`.
    - `D` : `K = 21/15`, `ARI = 0,110`, `NMI = 0,346`, `mIoU = 0,095`, `F1_b1 = 0,276`, `F1_b2 = 0,369`.
  - **Cohérence 3D P7 (`4` poses jusqu'à `61 deg`, `verite_open_count_3d = 0`)** :
    - `s01_sphere_coupee` (`D`) : COVIS3D `ARI = 0,968` (`min = 0,963`), `mIoU = 0,981`, `mSym = 0,981`, accord
      indépendant pose `0` contre pose `24` (`61,4 deg`) `cross_ARI = 0,893`, `cross_mSym = 0,922`.
    - `s03_croisement` (`D`) : COVIS3D `ARI = 0,915` (`min = 0,854`), `mIoU = 0,880`, `mSym = 0,880`, accord
      indépendant pose `0` contre pose `24` `cross_ARI = 0,912`.
    - `moka_pot` (`D`) : COVIS3D `ARI = 0,549` (`pose 17 = 0,758`), `mIoU = 0,692`, accord indépendant pose `0` contre
      pose `17` (`61,1 deg`, `48 837` px) `cross_ARI = 0,810`.
    - `sneakers` d4 (`C`) : COVIS3D `ARI = 0,149` (`pose 75 = 0,165`), `mIoU = 0,114`, accord indépendant pose `0`
      contre pose `18` (`61,3 deg`, `337 271` px) `cross_ARI = 0,643`.
- Conclusion et suite : la voie purement analytique E085 est complète, auditée en partie 1b et prête pour audit final et
  reproduction hors ligne sur Vulcan (`cluster/e080_vulcan.sbatch`, `cluster/e085_sneakers_vulcan.sbatch`). Elle atteint
  `ARI = 0,763` à `V = 8` et `0,480` à `V = 1` sur d8 avec `0,00` USD GPU et une forte cohérence 3D P7, et démontre la
  frontière physique exacte du micro-relief F1-4 sans VFM sur `sneakers` d4 (`0,183`).

### E086. Robustesse à la permutation des canaux diffus

2026-12-21, Mathis avec Codex, branche `exp/E086-invariance-rvb`, départ `455f2b5`.

- Question. Un découpage dont la distance couleur est symétrique en R, V, B réduit-il la perte sur
  `s03_croisement` sans renoncer à séparer les trois matériaux et sans dégrader les autres scènes ?
- Protocole. Garder la recoloration d'E085, d8, huit vues, pose 0. Comparer à code et calibration appariés
  les variantes B et D avant et après. Mesurer K, ARI original et recoloré, accord entre cartes et entre
  découpages. Cible historique de trois groupes et écart d'ARI au plus 0,02. Vérifier aussi la qualité
  absolue, la bande fine, les témoins homogènes et la cafetière. Calibration locale sur `rock` seul
  (sphères réduites absentes), sans réglage sur les annotations. Garder les lots réservés fermés.
- Contre-épreuve après la première comparaison. Refaire la fusion sur les images recolorées en imposant
  les régions de l'original. Ce diagnostic distingue la sensibilité en aval du découpage de l'effet
  supplémentaire d'un nouveau découpage. Il ne contribue pas au score P1.
- Contrôle des seuils. Les deux calibrations sur `rock` donnent des seuils différents. Sur les cinq
  scènes de contrôle, le gain de D persiste-t-il si on échange leurs seuils, à régions inchangées ?
  Utiliser les caches existants, sans retenir le meilleur seuil par scène.

**Reproduction.** Code `0c81462`, référence Lab d'E085 inchangée (premier calibrage sur `455f2b5`).
Python 3.13, CPU Windows, `MATERIALS_SEG_DATA` défini, `OPENBLAS_NUM_THREADS=1` et `OMP_NUM_THREADS=1`.
Les sphères d4 étaient absentes. Aucune échelle RVB issue des sphères, aucune vérification de leur séparation.
Les seuils locaux et globaux valent `2,775 / 3,083` pour Lab et `3,084 / 3,084` pour RVB.
Ce protocole n'est pas comparable directement à E085. Données locales `synthetic-cluster` et
`martine/moka_pot` v1. Pour `s06a`, les deux PNG manquants de la pose 0 viennent de
[`verite.tar`](https://huggingface.co/datasets/Xelema/materials-segmentation/blob/f992e9943dc04357f55fa4117e4117cb4c908a3f/synthetic/s06a_reflets/verite.tar),
après vérification de l'égalité des étiquettes par face. Commandes PowerShell depuis la méthode,
avec l'environnement Python activé et sans sphères réduites dans la racine des données.

```powershell
foreach ($nom in 'reference','rvb') {
    $sortie = "runs/E086/$nom"
    $option = @()
    if ($nom -eq 'rvb') { $option = @('--decoupage-rvb') }
    python -u -m matseg.e080_fusion_regions calibrer --sortie $sortie --vues 8 --variantes B D --cache-dir runs/E086/cache @option
    python -u -m matseg.e080_fusion_regions recoloration --sortie $sortie --vues 8 --variantes B D
    python -u -m matseg.e080_fusion_regions predire --sortie $sortie --vues 8 --variantes B D --cache-dir runs/E086/cache --scenes s02c_bande s04_facettes moka_pot s06b_rugosite_variable s06a_reflets
    python -u -m matseg.e080_fusion_regions noter --sortie $sortie
}
python -m pytest tests/test_photometrie_dense.py tests/test_fusion_rag_dense.py tests/test_e080_eval.py tests/test_e080_integration.py tests/test_vulcan_scripts.py -q
```

Contrôle croisé, à exécuter ensuite dans Python.

```python
from pathlib import Path
import json
from matseg.e080_fusion_regions import predire, noter
base = Path("runs/E086")
scenes = ["s02c_bande", "s04_facettes", "moka_pot", "s06b_rugosite_variable", "s06a_reflets"]
for nom, autre in [("rvb", "reference"), ("reference", "rvb")]:
    sortie = base / (nom + "_seuils_" + autre)
    sortie.mkdir(exist_ok=True)
    cal = json.loads((base / autre / "calibration.json").read_text())
    cal["decoupage_rvb"] = nom == "rvb"
    cal["seuils_de"] = autre
    (sortie / "calibration.json").write_text(json.dumps(cal))
    predire(sortie, vues=[8], variantes=["D"], scenes=scenes, cache_dir=base / "cache")
    noter(sortie)
```

**Résultats.** 70 tests ciblés réussis. Aucune ouverture de `verite/` enregistrée en prédiction,
recoloration ou calibration. Tous les pixels du masque sont étiquetés. Sur `s03`, la permutation
agit sur le diffus estimé avant balance des blancs. La moyenne des trois canaux est conservée avant
écrêtage, sans garantie sur la luminance pondérée. L'IoU des arêtes coupées entre les deux découpages
passe de 0,878 à 0,983. L'accord entre cartes finales est l'ARI entre prédictions sur les pixels annotés.
La dernière colonne refait cette mesure en imposant les régions initiales sur l'entrée recolorée.

| Découpage et fusion | K original puis recoloré | ARI original | ARI recoloré | Accord des cartes | Accord à régions fixes |
|---|---|---:|---:|---:|---:|
| Lab B | 3 puis 4 | 0,646 | 0,613 | 0,882 | 0,802 |
| RVB B | 4 puis 4 | 0,645 | 0,784 | 0,499 | 0,484 |
| Lab D | 3 puis 4 | 0,627 | 0,766 | 0,704 | 0,773 |
| RVB D | 3 puis 4 | 0,626 | 0,792 | 0,496 | 0,477 |

Aucune ligne ne tient la cible. La variation persiste à régions fixes, même en B qui n'emploie
pas l'albédo dans la fusion. L'expérience ne permet pas de l'attribuer à l'ordre de fusion seul.

| Scène | K vrai | D Lab, K / ARI / mSym | D RVB, K / ARI / mSym | B Lab puis RVB, ARI | D Lab avec seuils RVB, ARI | D RVB avec seuils Lab, ARI |
|---|---:|---|---|---|---:|---:|
| s02c | 2 | 4 / 0,652 / 0,379 | 4 / 0,684 / 0,338 | 0,699 puis 0,693 | 0,531 | 0,710 |
| s04 | 1 | 2 / 0 / 0,500 | 2 / 0 / 0,500 | 0 puis 0 | 0 | 0 |
| s06a | 5 | 10 / 0,776 / 0,400 | 9 / 0,816 / 0,463 | 0,875 puis 0,814 | 0,451 | 0,815 |
| s06b | 1 | 1 / 1 / 1 | 1 / 1 / 1 | 1 puis 1 | 1 | 1 |
| moka_pot | 3 | 13 / 0,218 / 0,166 | 9 / 0,586 / 0,290 | 0,254 puis 0,177 | 0,205 | 0,579 |

Sur `moka_pot`, D réunit mieux les deux parties en aluminium. L'IoU du laiton passe de 0,697
à 0,910. Le gain d'ARI persiste aux deux seuils mais neuf groupes restent excessifs et le F1
des frontières à un pixel reste faible (0,069 puis 0,075). Sur `s02c`, l'ARI masque la chute
de l'IoU de la bande (0,529 puis 0,364). Les gains ne se retrouvent pas en B. La commande
`noter` fournit les valeurs par classe et les témoins. Pas de sélection par objet ni de promotion.

## Bibliographie

Références à vérifier avant usage. Cocher une fois lue, avec une ligne de résumé. Le premier rapport d'état de l'art
(`docs/etat-de-l-art/segmentation-materiaux-multi-eclairage.md`) donne les liens et le contexte de chacune.

Consultés le 2026-12-15 pour la note JEPA

- [x] Sun et al., [INTACT](https://arxiv.org/abs/2607.26056), résumé et dépôt.
  Le modèle apprend à choisir des actions pour atteindre un but visuel en robotique.
- [x] Assran et al., [I-JEPA](https://arxiv.org/abs/2301.08243), résumé.
  Un contexte visible sert à prédire les représentations de blocs cachés de l'image.

Lu pour E042 (2026-12-14) :

- [x] Polzehl et Spokoiny, *Propagation-separation approach for local likelihood estimation*, Probab. Theory Relat.
  Fields 2006, https://doi.org/10.1007/s00440-005-0464-1. Estimation locale d'un paramètre de famille exponentielle,
  Poisson compris, avec des poids qui baissent avec la distance et avec N KL / lambda. Constantes par défaut : croissance
  1,25, noyaux 1 - u et exp(-s) tronqué à 5, lambda quantile du chi-deux. Lu à travers un résumé de son texte complet.
- [ ] Becker et Mathé, *A different perspective on the propagation-separation approach*, Electron. J. Statist.
  2013, https://doi.org/10.1214/13-ejs860. Version simplifiée sans étape de mémoire, propagation et stabilité pour
  un paramètre constant par morceaux. Seul le résumé a été lu.

À lire en premier (choix du rapport du 2026-12-11) :

- [ ] Lensch et al., *Image-based reconstruction of spatial appearance and geometric detail*, ACM TOG 2003.
  Lumitexels normalisés par la distance à la source, regroupés par split-recluster-fit en matériaux de base. Base
  transposable à MARTINE avec le maillage de vérité terrain.
- [ ] Hertzmann et Seitz, *Example-based photometric stereo*, PAMI 2005. Regroupement explicite qui sépare l'ombrage
  du matériau, et ses échecs sur les variations lisses d'albédo.
- [ ] Nayar et Bolle, *Reflectance based object recognition*, IJCV 1996. Rapport de réflectance entre points voisins,
  invariant à l'éclairage, utile comme terme de contraste d'une régularisation.
- [ ] Wang et al., *Material classification using BRDF slices*, CVPR 2009. Descripteur en harmoniques hémisphériques
  dans le repère local de la surface, la preuve que les lumières multiples aident à segmenter.
- [ ] Quéau et al., *LED-based photometric stereo: modeling, calibration and numerical solution*, JMIV 2018. Modèle
  d'atténuation et d'anisotropie des LED, à appliquer avant de comparer des profils.
- [ ] Schmitt et al., *On joint estimation of pose, geometry and svBRDF from a handheld scanner*, CVPR 2020. Regroupement
  différentiable avec choix du nombre de matériaux et régularisation de matériau. Code public.
- [ ] Zhong et al., *VQ-NeRF*, IEEE TVCG 2023. Matériaux discrets cohérents entre vues, nombre de matériaux choisi par
  abandon de codes.
- [ ] Bruneau, Brument et al., *Martine*, NeurIPS 2026. Calibration, pièges des LED, nature des masques de propriétés.

Sélection de matériaux apprise et segmentation 3D :

- [x] Fischer et al., [SAMa](https://arxiv.org/abs/2411.19322), 3DV 2026. Sélection au clic par SAM2
  adapté sur vidéos puis vote 3D. Lecture de la méthode et du supplément de la version fournie,
  contrôle du mode automatique de la v2. Reste à reproduire.
- [ ] Sharma et al., *Materialistic: selecting similar materials in images*, SIGGRAPH 2023.
- [ ] Guerrero-Viu et al., *Fine-grained spatially varying material selection in images* (DuMaS), SIGGRAPH Asia 2025.
  Deux niveaux, texture et sous-texture.
- [ ] Park et al., *MAOAM: unified object and material selection with vision-language models*, préprint 2026.

Segmentation et regroupement par la réflectance sous éclairage variable :

- [ ] Goldman et al., *Shape and spatially-varying BRDFs from photometric stereo*, ICCV 2005.
  Quelques matériaux de base et des poids de mélange par pixel.
- [ ] Alldrin, Zickler, Kriegman, *Photometric stereo with non-parametric and spatially-varying reflectance*, CVPR 2008.
- [ ] Nam et al., *Practical SVBRDF acquisition of 3D objects with unstructured flash photography*, SIGGRAPH Asia 2018.
  Initialisation par k-means sur la couleur, exactement ce qu'on veut éviter.
- [ ] Chung et al., *Differentiable inverse rendering with interpretable basis BRDFs*, CVPR 2025. Nombre de bases adaptatif.
- [ ] Wiersma et al., [*Uncertainty for SVBRDF Acquisition using Frequency Analysis*](https://svbrdf-uncertainty.github.io/),
  SIGGRAPH 2025. Page des auteurs consultée le 2026-12-13. Mesurer l'incertitude d'acquisition selon les vues et
  les lumières. À lire en entier pour Q18.

Reconnaissance de matériaux par classes (écartée, pour mémoire) :

- [ ] Bell et al., *Material recognition in the wild with the Materials in Context Database* (MINC), CVPR 2015.
- [ ] Upchurch et Niu, *A dense material segmentation dataset for indoor and outdoor scene parsing* (DMS), ECCV 2022.

Stéréophotométrie multi-vues et jeux de données :

- [ ] Li et al., *Multi-view photometric stereo: a robust solution and benchmark dataset for spatially varying isotropic
  materials* (DiLiGenT-MV), IEEE TIP 2020.
- [ ] Liu et al., *OpenIllumination*, NeurIPS 2023.
- [ ] Kuang et al., *Stanford-ORB*, NeurIPS 2023.
- [ ] Wang et al., *NeuS*, NeurIPS 2021.

Régularisation :

- [ ] Boykov, Veksler, Zabih, *Fast approximate energy minimization via graph cuts*, PAMI 2001.

Données de synthèse :

- [ ] Vecchio et Deschaintre, *MatSynth*, CVPR 2024. Matériaux PBR libres.
- [ ] Ma et al., *OpenSVBRDF*, SIGGRAPH Asia 2023. Matériaux mesurés sous LED proches.

Ajouts du second rapport (2026-12-11), liens et contexte dans `choix-de-la-methode.md` :

- [ ] Li, Chen et al., *Light of Normals: unified feature representation for universal photometric stereo*
  (LINO-UniPS), ICLR 2026. Attention dans l'image puis entre lumières, tête par pixels échantillonnés. Code
  d'entraînement et poids sous licence MIT. Point de départ du code dans la version 1 de la proposition, abandonnée.
- [ ] Tam, Ikehata et al., *GeoUniPS* et jeu PS-Perp, AAAI 2026. Attention sur l'axe lumière greffée sur un modèle
  de fondation gelé. Mesure l'effet d'un modèle de caméra mal reproduit à l'entraînement.
- [ ] Siméoni et al., *DINOv3*, 2025. Tronc proposé par la version 1, abandonnée.
- [ ] Φeat, *Physically-grounded feature representation*, ECCV 2026. DINOv3 ré-entraîné par contraste entre
  matériaux. Recette à reprendre, poids non publiés.
- [ ] Ma et al., *OpenSVBRDF*, SIGGRAPH Asia 2023 (déjà cité plus haut pour ses données). À lire pour l'échange
  d'albédo qui sépare un code de couleur et un code de forme.
- [ ] Kang et al., *Learning efficient photometric feature transform for multi-view stereo*, ICCV 2021. Signature
  contrastive par point à partir de mesures sous éclairage, pour la stéréo. Ancêtre le plus proche de l'encodeur
  appris par point (étape D).
- [ ] Khawaja et al., regroupement non supervisé de profils RTI, CVCS 2024. Travail le plus proche en patrimoine.
- [ ] Lee et al., segmentation de matériaux multi-éclairage supervisée, IEEE Access 2021.
- [ ] Zickler et al., *Reflectance sharing*, PAMI 2006. Partager la réflectance entre points de normales différentes.
- [ ] Nielsen et al., *On optimal, minimal BRDF sampling for reflectance acquisition*, SIGGRAPH Asia 2015.
- [ ] Lichy et al., *Fast light-weight near-field photometric stereo*, CVPR 2022. Seule mesure du gain des cartes
  d'éclairage par pixel en champ proche.
- [ ] Bailoni et al., *GASP*, CVPR 2022. Partition de graphes signés, nombre de segments non fixé.
- [ ] Bieron et Peers, *An adaptive BRDF fitting metric*, CGF 2020. Distance entre BRDF pour définir « même matériau ».
- [ ] Eppel et al., *MatSeg*, 2024. Seule référence publique qui sort une signature dense à regrouper.
- [ ] Cao et Taketomi, *Neural multi-view self-calibrated photometric stereo without photometric stereo cues*
  (MVSCPS), ICCV 2025. Latent de réflectance par point en multi-vues multi-éclairages, référence à battre.

Ajouts de la version 2 de la proposition (2026-12-11). Lensch 2003, Schmitt 2020 et Chung 2025, déjà listés plus
haut, deviennent les précédents directs de la méthode principale et sont à lire en premier.

- [ ] Matusik et al., *A data-driven reflectance model* (MERL), SIGGRAPH 2003. Cent BRDF isotropes mesurées, dont
  des caoutchoucs, des plastiques et des tissus, pour entraîner et tester l'encodeur hors du modèle GGX, et pour le
  test de séparabilité (S15). Données sur Zenodo (https://zenodo.org/records/8101681), licence CC BY-SA 4.0,
  1,3 Go, vérifié le 2026-12-11. Téléchargement accepté par les encadrants le 2026-12-12, différé faute de place.
- [ ] Oren et Nayar, *Generalization of Lambert's reflectance model*, SIGGRAPH 1994. Diffus rugueux, plus proche
  des vrais mats que Lambert quand la lumière est près de la vue.

Modèles et mesures repris dans le code (2026-12-12). Les formules sont reprises, les articles n'ont pas été relus
en entier. Références vérifiées en ligne le 2026-12-12. Oren et Nayar 1994 et Boykov et al. 2001, listés plus haut,
en font partie.

- [ ] Walter, Marschner, Li, Torrance, *Microfacet models for refraction through rough surfaces*, EGSR 2007
  (https://doi.org/10.2312/egwr/egsr07/195-206). Lobe GGX du reflet ajusté.
- [ ] Beckmann et Spizzichino, *The scattering of electromagnetic waves from rough surfaces*, Pergamon Press, 1963.
  Lobe de Beckmann du contrôle hors famille (E015). Livre, sans lien.
- [ ] Schlick, *An inexpensive BRDF model for physically-based rendering*, Computer Graphics Forum, 1994
  (https://doi.org/10.1111/1467-8659.1330233). Fresnel du contrôle hors famille (E015).
- [ ] Ashikhmin et Shirley, *An anisotropic Phong BRDF model*, Journal of Graphics Tools, 2000
  (https://doi.org/10.1080/10867651.2000.10487522). Diffus de la variante sévère du contrôle (E015).
- [ ] Burley, *Physically based shading at Disney*, notes de cours SIGGRAPH 2012
  (https://disneyanimation.com/publications/physically-based-shading-at-disney/). Diffus hors famille d'E010 et
  d'E011.
- [ ] Hubert et Arabie, *Comparing partitions*, Journal of Classification, 1985
  (https://doi.org/10.1007/BF01908075). Indice de Rand ajusté (ARI).

Décision du nombre de matériaux, ajouts du 2026-12-13 (note `piste-decision-auto-calibree.md`). Lus par le résumé
ou des extraits, sauf mention :

- [ ] Cai, Campbell, Broderick, *Finite mixture models do not reliably learn the number of components*, ICML 2021
  (https://doi.org/10.48550/arXiv.2007.04470). Sous composantes mal spécifiées, le nombre estimé ne converge pas.
- [ ] Miller et Dunson, *Robust Bayesian inference via coarsening*, JASA 2019
  (https://doi.org/10.1080/01621459.2018.1469995). Vraisemblance tempérée, nombre de composantes stable. Lu en
  partie (sections 5 à 7 manquantes).
- [ ] Tibshirani et Walther, *Cluster validation by prediction strength*, JCGS 2005
  (https://doi.org/10.1198/106186005X59243). Nombre de groupes par la prédiction sur données réservées.
- [ ] Nock et Nielsen, *Statistical region merging*, PAMI 2004 (https://doi.org/10.1109/tpami.2004.110). Fusion de
  régions par un test statistique. Principe d'E031.
- [x] Kaplanyan, Hill, Patney, Lefohn, *Filtering distributions of normals for shading antialiasing*, HPG 2016
  (https://doi.org/10.2312/hpg.20161201). Méthode lue par un résumé du texte : rugosité filtrée α' ≈ √(α² + Δh²).
- [ ] Romeiro, Vasilyev, Zickler, *Passive reflectometry*, ECCV 2008 (https://doi.org/10.1007/978-3-540-88693-8_63).
  BRDF isotrope à deux angles.
- [ ] Hui et Sankaranarayanan, *Shape and spatially-varying reflectance estimation from virtual exemplars*, PAMI 2017
  (https://doi.org/10.1109/TPAMI.2016.2623613). BRDF de chaque pixel dans un dictionnaire.

## Prochaines étapes

**Après E086.** Refaire la comparaison avec les deux sphères. À régions fixes, relever l'accord après
chaque étage de la fusion et comparer les signatures avant toute fusion. Vérifier la bande et les objets
homogènes avant de retenir un changement. Les lots réservés restent fermés.

**E085 fait (jalons 1 à 3, `E085_m1b` `d13177e`, `E085_m1f` `29c9d90`, `E085_m2d`)** ([bilan](e085-photometrie-dense-relief.md)) :
la voie purement analytique atteint `V = 8 D` `ARI = 0,763`, `mIoU = 0,829`, `mSym = 0,645` (`5/5` homogènes `K = 1/1`,
`8/8` `spheres_separees = 1,0` strict), `V = 1 D` `ARI = 0,480` (`5/5` homogènes `K = 1/1`), `sneakers` d4 sans albédo
`K = 15/15`, `ARI = 0,183`, `NMI = 0,382` (`4/4` `spheres_separees = 1,0` sous calibration appariée `rock --micro-pentes`),
cohérence 3D P7 validée jusqu'à `61 deg` et scripts Vulcan hors ligne prêts (`cluster/e080_vulcan.sbatch`,
`cluster/e085_sneakers_vulcan.sbatch`). Prochaines étapes :

1. **Revue finale et fusion dans `methode/ajustement-physique`** après audit, en gardant `plate`, `straw_hat` et le lot
   réservé S30 fermés jusqu'au gel final.
2. **Stabilité P1 (`s03` recoloration) et réduction de la sur-segmentation fine (`moka_pot`, `s06a`)** : stabiliser le
   découpage `geo_albedo` face à la permutation de chromaticité diffuse et réduire les micro-classes résiduelles pour
   rapprocher `mSym` de `mIoU`.
3. **Complémentarité sur Vulcan** : lancer `cluster/e080_vulcan.sbatch` et `cluster/e085_sneakers_vulcan.sbatch` sur
   Vulcan à l'ouverture de l'accès cluster, et croiser la voie analytique E085 avec les méthodes hybrides et VFM pour le
   relief textile fin.

**E084 fait (`E084a` à `E084c`, `fd7884b` / `7f00574` / `3983e53`)** ([bilan](e084-fusion-regions-denses.md)) : la
chaîne dense RAG bi-étage + VarPro lève les trois verrous d'E083 (`s02c_bande` à `0,671` d'IoU, `s03_croisement` à
`0,930` d'ARI, `s06a` or à `0,946`, `s06b` à `K = 1/1`, `moka_pot` à `mIoU = 0,903` en 1 vue et `0,954` sans albédo à
`V = 8`, `laiton = 1,000`). Prochaines étapes prioritaires :

1. **Calibration des seuils hors banc** : remplacer le maximum brut `max_local` d'une arête isolée sur `rock` par un
   quantile élevé ou un jeu de calibration élargi aux sphères MARTINE E013 afin de débloquer `s01_sphere_coupee` à
   `V = 8` (aujourd'hui `max = 7,23` sous `tau_loc = 8,39`) sans dégrader `s04` ni `s06b`.
2. **Nettoyage des micro-fragments de bord** : absorber les `1` à `2` éclats d'arête (`11` à `20 px`) qui laissent
   `s04_facettes` à `K = 2` ou `3` malgré `mIoU = 0,999`.
3. **Palier Vulcan (`cluster/e080_vulcan.sbatch`)** : dès l'ouverture de l'accès cluster, lancer `--micro-pentes` (F1-4)
   en `d4` sur `sneakers` et `s09_relief` (Q15), puis évaluer le passage 3D sur les `84` vues (P7) avant d'ouvrir E081
   et E082 (`plate` et `straw_hat` restent fermés).

**E083 fait, verdict `PIVOT`** ([bilan](e083-signatures-denses.md)) : le découpage dense compact à 2 mm conserve les
petites pièces (`IoU*_bande = 0,786`, `IoU*_laiton = 0,986`) et sert désormais de substrat à E084.

**E077a fait, exploratoire** ([bilan](impression-et-relief-e077a.md)) : la variation selon la LED sépare
l'impression du relief en simulation, mais les frontières débordent. Avant E078, tester un
placement relatif des frontières sur le développement, puis faire E076.

**[S30, idées de Mathis](plan-s30-idees-mathis.md)**. Le diagnostic de fusion idéale (E079)
et l'essai de l'impression face au relief (E077a) sont faits en simulation, avec leur code
dans `matseg/`. Restent E076, E077 selon sa fiche, E078, puis E080 à E082, en croisant les
usages de l'albédo et l'apport des fréquences. Les numéros E076 à E082 sont proposés.
Lots et graines figés dans le [manifeste du lot réservé](lot-reserve-s30.md) et les
fiches E076 à E082. Faire confirmer les cinq points ouverts du manifeste avant le gel.
Maintenir les réserves MARTINE de S29.
E079 fait (simulation à une vue) : la fusion idéale garde presque toute l'aire et perd
les limites décalées par la peinture et les pièces de moins de 1 %. Prochain essai de
la voie A : E079 sur une vue réelle de la cafetière, puis E080 à partir de régions de 2 mm.

Priorités après [S29](controles-s29.md#suite-proposée), 2026-12-15. Traiter séparément
les demi-vues sans appui commun et les décisions proches du seuil de séparation. Puis
isoler les deux termes du bruit, revoir la sélection des appuis des petites pièces et
la localisation des frontières du relief. Préparer en parallèle deux relectures de
`plate` et `straw_hat`, sans montrer les prédictions. Garder la cafetière à trois matières
en développement et la chaussure comme diagnostic. Les listes ci-dessous retracent
les priorités des séances passées.

Après E067, S29. Construire un contrôle de couleur et de bruit sur lequel les nouvelles
divisions se déclenchent effectivement. Mesurer la variation locale de la réponse aux LED
sur textile et caoutchouc, avec témoins de couverture et d'ombrage. Fixer les règles sur
le développement avant tout test indépendant. Vérifier la dépendance au partage des
poses en gardant les points fixes et réciproquement. Ne pas régler le vote sur la première
réserve ni sur les trois répétitions. Confronter la méthode à un nouvel objet annoté et
à un autre dispositif avant de conclure sur le transfert.
La reprise GPU en cas d'interruption reste à vérifier.
Garder JEPA pour une comparaison ultérieure à données identiques. Aucun gain du grand modèle démontré.
Le [guide](segmentation-ouverte.md) donne les commandes.

Après E052, contrôler la stabilité des gains par pose sur les sphères, évaluer les petites régions à
plusieurs densités et comparer E053 aux six modèles de E052 sur les poses réservées si le pilote est lancé.

Après E049 et E050, proposition à discuter dans le [diagnostic](diagnostic-entrainement.md).
Comparer point et voisinage à budget égal avec changement de clarté et de bruit séparés.
Figer de nouvelles scènes avant toute adaptation sur photos. Ne pas utiliser les dix scènes pour entraîner.

Ce qui est fait est résumé dans « État au 2026-12-15 », en tête, et détaillé dans le journal.

Après E044 à E047, voir aussi la [mission S25 à transmettre](bilan-pics-et-suite.md) du 2026-12-14.

Après E048 (2026-12-14), propositions sans priorité sur S25 :

- mesurer l'erreur de normale réelle après affinement (E008, E016) pour situer MARTINE entre les cas « réaliste »
  (1,5°) et « pessimiste » (5°) d'E048. Si elle est proche de 5°, aucune méthode de la famille ne séparera des
  zones de moins de 300 points par leur reflet
- rejouer `matseg.separabilite` sur la géométrie réelle d'un objet et la calibration des LED, sur une machine qui a
  les données
- rendre avec chaque segmentation la carte des points jamais exposés au reflet, comme carte de confiance
- avant d'entraîner un encodeur sur le simulateur, lui faire passer la même borne : il ne doit pas faire mieux
  qu'E048 sur une scène simulée, sinon il triche (par exemple par la couleur)

1. S25. Rejouer les premières étapes de la descente sur les points communs. Commencer par appliquer
   le même profil angulaire aux deux tirages. Relever à chaque pas le taux, l'exposition réunie et
   les changements d'étiquette sur le corps de la cafetière. Garder E037 comme référence aux deux densités.
2. S24. Reprendre E044 sur les deux géométries et les rendus manquants dès que le banc est disponible.
   Distinguer le rejet global d'une coupe de l'effet propre des arêtes. Les essais actuels ne justifient
   pas le passage aux contours de couleur proposé dans [la note](piste-frontiere-par-contours.md).
3. Les scripts notent la cafetière avec les labels relus en trois matières (`labels_3`, Q19, décision du
   2026-12-15). Une fiche nouvelle sur la cafetière rapporte la mIoU et l'ARI, et rappelle le chiffre géométrique
   pour la continuité. Séparer le laiton (17 points sur 6 000) reste à faire : aucune méthode n'y arrive (E058). Aucune méthode ne sépare `sneakers` : traiter le relief fin avant de
   juger une méthode sur cet objet.
   Voie apprise à discuter en groupe, voir le journal du 2026-12-14 (stratégie).

Après E042 et E043 (2026-12-14), dans l'ordre proposé :

- borner la descente d'E042 par l'exposition réunie plutôt que par 2 500 points, pour qu'elle ne dépende plus de la
  densité, puis rejouer `moka_pot` à 6 000 et 20 000 points sur une fiche nouvelle
- donner aux pics une signature à plusieurs dimensions, toujours sans albédo : comptes par bande d'angle au reflet
  (finesse du lobe) et couleur de l'excès au reflet (métal coloré contre diélectrique, Q14). La même descente
  s'applique à un modèle multinomial. Vise les erreurs de nombre de `s03`, `s06a` et `s07`, et la soupape de `moka_pot`
- comprendre pourquoi E016 se trompe aux points exposés de `moka_pot` alors qu'il y est presque parfait en
  simulation (E043)
- carte de confiance avec les étiquettes, qui marque les points jamais exposés au reflet (Q16).
  Disponible pour E044. Sa marge se révèle peu discriminante sur la cafetière (E045)
- annoter un objet réel neuf et faire relire l'annotation de `moka_pot`
- calcul : E016 coûte 50 à 140 s par prédiction sur le processeur de la VM, contre 70 à 100 fois moins sur une L40S
  (E017). Le réseau de la VM n'atteint pas Modal

Après E040 et E041, le contrôle étendu sur `lego_d8` et `rock_d8` est fait pour les variantes retenues.
Priorité proposée, mesurer les erreurs du second plan de `lego` selon la couverture du reflet.
Faire varier le nombre de points et tester une frontière courbe indépendante des axes de l'objet. Garder les
scores sur tous les points et isoler aussi ceux sans mesure. Pour E038, tester en masquant des zones
**observées** dont on connaît l'étiquette.

000. Après E030 à E035 (2026-12-13) :
     - le contrôle par changement de couleur (E032) est obligatoire pour toute méthode. Le second tirage
       de bruit sans changer la couleur est disponible depuis E036 avec `--etendu`
     - la fuite par la forme du diffus est fermée (E034). Reste la coupe d'une seule matière par la géométrie, qui
       rend la sortie instable. C'est le défaut à traiter en premier, avant tout réglage sur le banc
     - pour un encodeur appris : le simulateur par point (`hors_famille.simuler` sur une géométrie réelle) produit
       des mesures en quelques secondes, sans Blender. Voir le journal du 2026-12-13, contrôle par changement de couleur
     - annoter `sneakers` ou `plate` pour avoir un objet réel que ni E030 ni E031 n'ont vu

00. Point d'entrée pour toute nouvelle piste : le [catalogue des méthodes](catalogue-des-methodes.md) (protocole,
    pistes relevées) et le [tableau de bord](tableau-de-bord.md), à régénérer après chaque essai.
0. Après E026 à E028 (2026-12-13) : rapprocher le banc du réel avant de régler quoi que ce soit dessus.
   - ajouter au banc l'écrêtage en pleine résolution puis la réduction en d8, et des erreurs de calibration des LED
     de l'ordre mesuré sur `rock` (8 à 16 % sur les LED basses). Vérifier que le banc reproduit alors la
     sur-segmentation d'E027 sur la sphère brillante réelle. Sinon, chercher la vraie cause sur la sphère
   - séparer le banc en scènes de réglage et scènes de test, figées avant tout nouvel essai
   - faire relire `moka_pot` et annoter `lego` et `sneakers`, pour avoir un test réel qui ne soit pas seulement
     « 1 matériau »
   - la chaîne globale vue depuis ces essais. Mesures par point (la table), puis descripteurs physiques par point :
     largeur et amplitude du lobe et leur confiance (E027), taux de pics près du reflet (E018). Puis proposition de
     matériaux, décision du nombre, étiquetage. Les descripteurs sont la partie qui se transpose (E028). La
     décision du nombre est la partie fragile. Un encodeur appris (étape D) remplacerait ou compléterait les
     descripteurs. Il s'entraînerait sur un corpus du banc tiré au hasard (dispositifs, matériaux, MERL, écrêtage,
     normales bruitées), jamais sur les 12 scènes, qui restent pour la validation
   - combiner les preuves plutôt que choisir : les taux de pics tiennent un objet entier sans pic, le lobe tient
     les frontières internes et les métaux. Une décision du nombre qui exige l'accord des deux est une piste
0 bis. Le banc de synthèse rendu par Blender est fait (branche `feat/banc-synthese`, à porter dans le socle). Les
   pièges relevés d'E015 à E021 y sont, sauf l'écrêtage en pleine résolution.
1. Le plus urgent, parce que le réel en dépend : une preuve du reflet net qui ne soit pas relative au résidu total
   (S18, S21). Premier essai tenu sur les sphères et `rock` (E018, taux de pics par morceau de surface), non
   validé. Dans l'ordre, à décider avec xelema :
   - faire relire E018 par un agent indépendant, avant toute intégration
   - des contrôles plus durs, qui demandent son accord : `lego` (une seule matière brillante en plusieurs
     couleurs, vérité à juger par un membre du groupe), et une scène simulée avec une frontière de matière sans
     arête et un matériau minoritaire
   - si cela tient, combiner cette preuve avec l'énergie de la chaîne, en appui seulement (S22)
   - E019 a mesuré la limite des morceaux fixes : ils ne tiennent pas une frontière sans arête. E020 a essayé
     deux estimateurs sans morceaux fixes : mieux, mais critères non tenus
   - relecture indépendante d'E018 à E020 faite le 2026-12-13 (journal). Elle propose, à décider par xelema :
     - lancer `matseg.pics` sans rien changer sur `lego_d8` : fait (E021), critères non tenus. La géométrie
       d'un flanc coupe le plastique en 2 pour un découpage sur 7. La couleur ne coupe pas
     - décider selon l'angle au reflet plutôt que sur toute la bande de 10°, et retirer l'albédo du seuil.
       E021 nuance : près du reflet, `lego` ne donne un pic que 17 à 19 fois sur 100. Avant d'essayer, il
       faut savoir pourquoi (normales du maillage, lissage du d8, reflet plus large) : comparer d4 et d8, ou
       regarder les normales estimées, sont deux contrôles peu chers
     - revoir l'annotation de `moka_pot` sur les photos (pièce de fixation de la poignée, bouton brillant)
   - les frontières d'E019 et d'E020 ont été vues : un essai de plus demandera d'autres contrôles, et deux
     sphères ne font que deux matières
   - [contrôles proposés](revue-critique-banc.md) dans la revue du banc, pour isoler l'effet des régions,
     du nombre de matériaux et de la couleur, y compris à une vue
2. Un modèle de reflet plus riche par matériau, deux lobes ou une plage de rugosités : il vise à la fois les
   matériaux en trop quand le lobe sort du modèle (S20) et la rugosité variable (S17), pas commencée.
3. Matériaux minoritaires (S19) : la coupe les délimite, la décision du nombre les rejette.
4. Juger le graphe sans arêtes entre faces opposées sur un objet réel annoté à parois minces. Le banc simulé ne peut
   pas le faire, sa vérité est plantée dans l'espace.
5. Après E024, mesurer le biais vers le mat sur les zones peu observées de `s03`. Comparer plusieurs
   tirages, déplacer uniquement les couleurs, tester le bruit du capteur et la saturation avant le réel.
6. Faire relire l'annotation de `moka_pot` par le groupe (3 matériaux depuis le 2026-12-13, soupape « sans avis »), et annoter `plate`, `sneakers` et `lego` (étape C, Q11,
   Q12).
7. Étape A bis (relief fin, S14) et étape C bis (MERL, S15), sur processeur.
8. Pleine densité (300 000 points) : la table des mesures et l'étiquetage par énergie restent à porter (E017).
9. Selon leurs résultats : encodeur appris (étape D).
10. Intégration dans DyNSR (S23). D'abord, faire tourner une méthode de segmentation sur 1 LED par pose (une LED
    différente à chaque pose) et comparer avec les 30 LED. Le gain apporté à DyNSR en dépend. Pour l'hypothèse
    « métal » séparée (Q14, E033) : la paramétrisation de Burley (F0 mélangé entre 0,04 et la couleur selon la
    métallicité, diffus multiplié par 1 − métallicité), aussi celle de DyNSR, donnerait un même modèle aux deux.

À voir en groupe ou avec les encadrants :

- reposer Q13, reformulée, aux encadrants (segmenteur d'images pré-entraîné)
- relire le choix de la chaîne révisée par défaut (décision du 2026-12-12)
- décider où tournent les calculs lourds, cluster Vulcan ou GPU loués, et le porter au socle
- figer Q18
- cocher dans la bibliographie les autres articles lus, à mesure (seuls Polzehl et Spokoiny, SAMa et Kaplanyan et al.
  le sont au 2026-12-15)
