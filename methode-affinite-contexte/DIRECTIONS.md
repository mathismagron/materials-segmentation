# Directions pour améliorer le modèle

Écrit le 2026-12-24. Quatre relecteurs aux angles différents (physique, architecture, simulateur, rupture) ont débattu
pendant sept tours. Un cinquième, neuf, a ensuite cherché à démolir leur première liste. Deux de ses objections étaient
fondées et ont changé le classement. Aucun GPU et aucun nouveau modèle : quelques tests ont seulement réappris la
dernière couche d'un réseau existant, sur processeur, en moins d'une minute, pour mesurer un effet.

Conventions. **[mesuré]** renvoie à un script de `runs/debat/scripts/`, dossier non versionné qui n'existe que sur le PC
du débat. **[source]** donne un lien. **[supposé]** n'a pas été vérifié. Tous les scores du banc sont des scores de
développement. Les mesures du débat utilisent 1 à 8 essais de symétrie : ce sont des indices, pas des portes
officielles.

## 1. La réponse

**Ni plus de paramètres, ni nouvelle architecture pour l'instant, et pas de long entraînement sur Vulcan maintenant.**
Les gains les plus sûrs se jugent d'abord sans GPU : plus de vues, un relief lu plus finement, et comprendre pourquoi la
taille de la grille de lecture change autant les scores réels. Le simulateur a un défaut à corriger, mais personne n'a
encore montré quel ajout ferait progresser les vraies images.

**Un gain gratuit est peut-être déjà là.** Sans toucher aux poids de t09, ramener les positions du transformeur à
l'échelle de l'entraînement donne 0,804 au lieu de 0,785 sur `s09` à `s15`, et 0,600 au lieu de 0,374 sur `moka_pot`
(section 2). C'est la première expérience à confirmer.

| Question | Réponse courte |
|---|---|
| Modifier l'architecture ? | Pas encore. Élargir les convolutions ou varier la taille des scènes n'a rien à corriger en simulation. Deux idées d'architecture restent en liste, sous condition |
| Plus de paramètres ? | Rien ne le justifie. t13 obtient 0,962 d'ARI sur sa propre loi, à 320 cellules de côté (15 scènes à plusieurs matières) [mesuré, `X_taille_sim.py`]. C'est un argument, pas une preuve : la taille du réseau n'a jamais été variée |
| Le simulateur est-il le goulot ? | En partie. Le réseau maîtrise presque son monde simulé et échoue sur le réel. Mais les ajouts proposés (rebonds, joints, cavités, matières proches) n'ont pas tenu à la mesure |
| Pourquoi 8 vues ? | Par habitude. Le réseau en accepte davantage. À 24 vues, `s02b` pose 0 passe de 0,50 à 0,85, mais le gain moyen sur 8 autres cas n'est que de 0,018, porté surtout par l'un d'eux [mesuré, `A1_combine.py`, `A2_vues.py`] |
| 8 poses propres de plus, ou 84 bruitées, pour `s09` à `s15` ? | **Les 84 poses sont déjà rendues et publiées** sur le dépôt Hugging Face, le PC n'en a que 8 ou 9 [mesuré, `X_tar.py`, morceaux des archives de `s09`, `s13` et `s15`]. Ce qu'il faut rendre, ce sont des scènes neuves, pour un verdict gelé |
| Améliorer le modèle avant Vulcan ? | Oui. Un essai court doit d'abord montrer que prolonger t09 l'améliore. Le seul précédent comparable, t10, avait fait baisser les scènes réalistes de 0,785 à 0,724 |

## 2. Où se perdent les points

### Le réseau ordonne bien les paires, puis tranche mal

- **Bols simulés.** Sur 42 bols à matières vérifiées, la log-cote de t13 distingue une matière de deux avec une AUC de
  0,997. L'erreur est de 11 % au décalage utilisé et de 2 % au meilleur seuil [mesuré, `A2_bols.py`].
- **Vrais objets.** Entre cellules de `moka_pot`, l'AUC de t13 vaut 0,94 en pleine grille et 0,96 en grille regroupée
  [mesuré, `X_auc_reel.py`, 7 poses]. Elle vaut 0,94 sur `lego` et 0,86 sur `sneakers` [mesuré, `D3_wccn.py`].
- **Aucun décalage ne sert tous les objets.** `moka_pot` demande +2 à +3, la pose 50 du bol demande -2, et `rock` impose
  le même à tous. En choisissant avec la vérité la meilleure de 45 partitions, la moyenne de `moka_pot` (trois poses),
  `lego` et `sneakers` passe de 0,45 à 0,80 [mesuré, `D3_plafond.py`]. C'est un plafond. Trois façons de choisir sans la
  vérité ont échoué (section 5).
- **La recherche de partition compte aussi.** À affinités égales, sur-découper puis fusionner les régions fait passer
  t13 de 0,58 à 0,86 sur trois poses de `moka_pot`. Ailleurs le gain est de 0,005 en moyenne, sous le seuil de 0,02 fixé
  d'avance [mesuré, `D4_deux_temps.py`]. Le tracker mettait la recherche hors de cause (E006) : c'est faux pour cet
  objet.

### Le plus grand effet, sur le banc comme sur le réel : la taille de la grille de lecture

Le réseau s'entraîne sur 176 cellules de côté et lit des objets de 188 à 502. « Regroupée » veut dire : cellules
moyennées par blocs pour ne pas dépasser 176, canal de taille de cellule corrigé, décalage recalé sur `rock` et les
sphères (1,25 pour t09, 0,25 pour t13). Mêmes poids, mêmes images. [mesuré, `X_verif2.py` et `X_bilan_porte.py` pour
t09, `B_porte.py` pour t13]

| ARI | t09 publié | t09 regroupé | t13 publié | t13 regroupé |
|---|---|---|---|---|
| `moka_pot`, 7 poses | 0,374 | **0,888** | 0,599 | 0,604 |
| `s07_bol`, 7 poses | 0 | 0,269 | 0 | **0,818** |
| `banc_poses` sans le bol, 36 cas | **0,894** | 0,861 | 0,890 | 0,864 |
| `s09` à `s15` | **0,785** | 0,763 | 0,772 | 0,756 |
| `sneakers` | 0,281 | 0,094 | 0,427 | **0,478** |
| `lego` | **0,883** | 0,646 | 0,180 | 0,130 |

- **Ce n'est pas un hasard de seuil sur `moka_pot`.** L'ordre des paires s'améliore pour les quatre réseaux essayés, de
  0,89 à 0,95 d'AUC en pleine grille vers 0,95 à 0,96 regroupée [mesuré, `X_auc_reel.py`].
- **Ce n'est pas une solution.** `s11`, `s02b` et, avec t09, `sneakers` s'effondrent.
- **La cause n'est connue que pour le bol.** Là, c'est le champ des convolutions, qui couvre deux fois moins de l'objet
  en pleine grille [mesuré, `B_facteurs.py`, `X_champ.py`].
- **Le simulateur ne montre presque pas cet effet.** Rien sur 32 scènes tirées au hasard, ni sur le jumeau de
  `moka_pot`, qui a pourtant la même géométrie et les mêmes vues [mesuré, `X_taille_sim.py`, `X_jumeau_taille.py`]. Seul
  un jumeau du bol le reproduit. Pour `moka_pot`, la cause est donc sans doute dans les photos : bruit, flou, recalage
  entre vues ou détail plus fin qu'une cellule [supposé].

**Une lecture intermédiaire, plus équilibrée.** On garde la pleine grille et on ramène seulement les positions rotatives
du transformeur à l'échelle de l'entraînement. Piste signalée par un relecteur, mesurée après le vote [mesuré,
`X_rope.py`, `X_rope_banc.py` et `X_rope_paire.py`, t09, 2 essais, décalage recalé à 1,25, sphères séparées] :

| | t09 publié | t09, positions à l'échelle |
|---|---|---|
| `s09` à `s15`, ARI | 0,785 | **0,804** |
| `moka_pot`, 7 poses, ARI | 0,374 | **0,600** |
| `banc_poses` sans le bol, ARI et K exacts sur 36 | 0,894, 32 | 0,898, 32 |
| `sneakers`, ARI | 0,281 | 0,280 |
| `lego`, ARI et K (vrai 2) | **0,883, 2** | 0,786, 3 |
| Témoins homogènes entiers, sur 26 | 22 | 22 |

Le bol reste à zéro. Sur `banc_poses`, le gain vient de la seule pose 0 de `moka_pot`, et `s02c` baisse un peu. Avec
t13, les scènes réalistes passent de 0,772 à 0,795, mais `sneakers` et `s02b` baissent. `lego` à K = 3 est un critère
perdu selon la règle d'adoption du tracker. C'est donc un candidat à passer en porte officielle, pas une nouvelle
version.

### Une vraie matière varie, mais notre jumeau ne le reproduit pas bien

- Un **jumeau** est la vraie scène re-rendue par notre simulateur, dans sa géométrie et sous ses LED. Avec des matières
  uniformes, `moka_pot` passe d'environ 0,5 à 0,96 (t09) et 0,99 (t13) [mesuré, `C_jumeau.py`]. Ajouter des variations
  lisses de reflet fait retomber le score [mesuré, `C4_banc.py`].
- Ces variations sont fixées à la surface. Réunir plus de poses ne les efface pas [mesuré, `B4_surface.py`].
- **Mais le jumeau varié classe les réseaux à l'envers du réel.** Il donne une AUC de 0,832 à t09 et 0,733 à t13, contre
  0,892 et 0,940 sur le vrai objet, en pleine grille [mesuré, `X_solidite.py`, `X_auc_reel.py`]. Il ne peut donc servir
  ni de critère ni de preuve tant qu'il n'est pas corrigé. C'est ce que la contre-expertise a établi.

### La couleur : un défaut réel mais rare

- La recoloration du simulateur (`_recolorer`) et le contrôle `exr_v1` plafonnent la lumière diffuse à 1,25 fois la
  médiane des LED. 36 à 39 % des mesures de `s15` et `s03` dépassent ce plafond, ce qui crée de faux reflets [mesuré,
  `X_recolor.py`].
- Ce défaut n'explique qu'une petite part de l'échec de `noniso3x`. Avec une recoloration posée selon le vrai
  éclairement, `s03` perd encore 0,15 (t09) et 0,20 (t13).
- En re-rendant vraiment les jumeaux avec cette palette, t13 perd une matière sur `s15` (0,999 à 0,719) et t09 perd 0,11
  sur `s03` pose 0. Presque rien ailleurs [mesuré, `X_palette.py`]. Sur 20 scènes simulées, une seule perd plus de 0,03
  [mesuré, `A5_palette.py`].

### `sneakers` : l'information manque en partie

42 % de ses paires de matières n'ont presque pas de contraste en reflet, contre 7 % à l'entraînement [mesuré,
`C2_frequence.py`]. Son relief en d4 n'ajoute presque rien à ce que `z` contient déjà [mesuré, `D3_sonde.py`]. La
meilleure de 45 partitions n'atteint que 0,52. **Aucune idée du débat ne mène cet objet à 0,9.**

### `s07_bol` : les rebonds sont hors de cause

Trois mesures indépendantes le montrent [mesuré, `A_bol_vrais.py`, `C_croise.py`, `D_jumeau.py`]. Une fois la
recoloration simulée retirée, t13 réussit 12 bols simulés sur 12 et garde 24 homogènes sur 24 [mesuré, `C4_banc.py`].
L'échec du bol du banc en pleine grille reste donc inexpliqué par notre simulateur.

## 3. La liste classée

**Consensus.** Après la contre-expertise, les quatre relecteurs ont donné séparément le même ordre préféré, celui-ci. Le
contre-expert a le même, sauf l'idée 3 qu'il place cinquième, faute de défaut visible en simulation. Les notes sont les
moyennes des quatre relecteurs, de 1 à 5, coût 5 pour le plus cher. Elles datent d'avant la contre-expertise, qui a fait
baisser les idées 4 et 5. Un premier accord, au tour 6, mettait la couleur en tête : cette relecture l'a défait.

**Ce que la liste ne promet pas.** Elle est plus prudente que l'ambition de départ. Les paris les plus audacieux (jumeau
par objet, générer puis vérifier, prototypes de surface) ont été testés, et leurs premiers tests ont échoué. Aucune de
ces idées ne garantit à elle seule de dépasser l'état de l'art, et la comparaison avec SAMa n'est pas faite.

| Rang | Idée | Gain | Succès | Coût | Nouveauté | Se juge d'abord |
|---|---|---|---|---|---|---|
| 1 | De 1 à 24 vues | 2,0 | 4,0 | 2,0 | 1,0 | sans GPU |
| 2 | Relief plus fin | 3,0 | 2,0 | 1,5 | 2,0 | sans GPU |
| 3 | Comprendre puis corriger l'effet de la taille de lecture | 2,0 | 2,0 | 3,0 | 1,8 | sans GPU |
| 4 | Variations d'intensité du reflet dans une même matière | 3,0 | 2,3 | 2,0 | 2,0 | sans GPU |
| 5 | Couleur : contrôle par vrai re-rendu | 2,5 | 2,8 | 2,0 | 2,0 | sans GPU |
| 6 | Partition de surface sans seuil | 2,5 | 1,0 | 5,0 | 3,8 | GPU |

**Préalable, qui n'est pas une idée.** Retirer la recoloration plafonnée du simulateur et la remplacer par un vrai
re-rendu. Donner chaque score du banc avec et sans `s07`. Donner la fenêtre de décalages de chaque version, du plus
petit qui garde les homogènes entiers au plus grand qui sépare encore les paires difficiles. Toujours un bras témoin de
même durée.

### 1. De 1 à 24 vues

- **Principe.** Au test, garder les 8 vues et en ajouter. À l'entraînement, tirer de 1 à 24 vues.
- **Échec visé.** Petites matières (`s02b`, `s02c`) et le bol. Avec 24 vues et la lecture regroupée, t13 sépare le bol
  aux cinq poses testées, dont la 40 et la 50 qu'aucune des deux ne débloque seule [mesuré, `A1_combine.py`].
- **Pourquoi.** Les erreurs propres à chaque vue se moyennent. Ce n'est pas une question d'angles nouveaux : la part de
  surface qui voit son reflet passe seulement de 0,27 avec nos 8 vues à 0,34 avec les 84 [mesuré, `A_geo84.py`].
- **Travaux proches et nouveauté.** Le choix de vues ou de lumières est étudié depuis longtemps, par exemple
  [ReLeaPS](https://openaccess.thecvf.com/content/ICCV2023/papers/Chan_ReLeaPS__Reinforcement_Learning-based_Illumination_Planning_for_Generalized_Photometric_Stereo_ICCV_2023_paper.pdf).
  Aucune nouveauté.
- **Code.** Choix des vues dans `extraction.py`. Pour l'entraînement, `VUES` dans `entrainement.py`, `n_vues` dans
  `creer_decor` et la borne du canal « nombre de vues ».
- **Réfutation.** t09 et t13 figés, recalés à 24 vues, sur les 36 cas de `banc_poses` hors du bol. Abandon de
  l'entraînement sous 0,02 de gain, ou si le gain vient d'un seul cas. Processeur seulement.
- **Risque.** Un petit gain. Et la place : le disque D: n'a plus que 31 Go libres, autant que les sept archives de `s09`
  à `s15`. Ne télécharger que les poses utiles.

### 2. Relief plus fin

- **Principe.** `moka_pot` est lu à 0,49 mm par pixel, `sneakers` à 0,24 mm. Sonde sur `moka_pot` en d4, puis sur
  `sneakers` en d2 si elle gagne. Ensuite seulement, un encodeur d'imagettes de taille fixe en millimètres.
- **Échec visé.** `sneakers` et `moka_pot`. C'est la seule idée du classement qui ajoute de l'information.
- **Pourquoi.** Dégrader le relief de `sneakers` de 0,24 à 0,48 mm coûte 0,055 d'ARI à une sonde [mesuré, `D3_relief.py`
  et `D3_sonde.py`]. [Kampouris et al.](https://ibug.doc.ic.ac.uk/media/uploads/documents/1119.pdf) reconnaissent neuf tissus par
  leurs seules normales, à une échelle dix fois plus fine que d4 [source].
- **Nouveauté.** Reconnaître une matière par ses normales est connu. Rien trouvé qui découpe un objet par son relief fin
  et son reflet ensemble, avec K inconnu, sur une recherche courte.
- **Code.** `extraction.py` pour la résolution, puis `texture` et `Reseau.relief`.
- **Réfutation.** Sonde sur blocs disjoints, avec un faux découpage de même forme en témoin. Abandon sous 0,10 d'ARI de
  gain net. Sans GPU, environ 0,4 Go à télécharger pour huit poses de `moka_pot` en d4 [estimé].
- **Risque.** L'optique limite d2 : au bord de la sphère mate, le contraste mesuré à cette échelle n'est plus que de
  0,01 (borne basse) [mesuré, `A3_optique.py`]. Un encodeur pré-entraîné dépend de la question Q13, encore ouverte.
  Variante sans : le pré-entraîner sur nos cartes simulées.

### 3. Comprendre puis corriger l'effet de la taille de lecture

- **Principe.** D'abord trouver la cause. On sépare les effets du regroupement (moyenne des mesures, champ des
  convolutions, nombre de jetons, positions) et on juge chacun par l'AUC sur `moka_pot`, `lego`, `sneakers`, `s11` et
  `s02b`. Ensuite, une lecture qui garde les petites pièces : positions remises à l'échelle en pleine grille, ou jetons
  fins et grossiers dans le même transformeur.
- **Échec visé.** `moka_pot` et le bol, sans perdre `s11` et `s02b`.
- **Pourquoi.** C'est le plus grand effet mesuré sur de vraies images, et le tableau de la section 2 montre qu'aucune
  lecture ne gagne partout.
- **Travaux proches et nouveauté.** [ScaleCrafter](https://arxiv.org/abs/2310.07702) élargit les convolutions au test pour des
  réseaux de diffusion.
  [MuViT](https://openaccess.thecvf.com/content/CVPR2026/papers/Mantes_MuViT_Multi-Resolution_Vision_Transformers_for_Learning_Across_Scales_in_Microscopy_CVPR_2026_paper.pdf)
  lit plusieurs résolutions en microscopie. Nouveauté faible.
- **Code.** `plongements` a déjà une option `cote`, jamais appelée. `reduire` laisse faux le canal de taille de cellule.
- **Réfutation.** Une lecture unique est retenue si, recalée, elle garde `banc_poses` hors du bol à 0,02 près de la
  pleine grille et donne au moins 0,80 sur `moka_pot`. Pas de GPU tant qu'aucune famille simulée ne montre le défaut :
  le réseau n'aurait rien à apprendre. Les positions à l'échelle ne remplissent que la première moitié du critère
  (0,898 hors du bol, mais 0,600 sur `moka_pot`) : c'est un gain partiel, pas la réponse.
- **Risque.** La cause peut être propre à MARTINE. P8 demande de le vérifier sur un second dispositif.

### 4. Variations d'intensité du reflet dans une même matière

- **Principe.** Un champ lisse d'intensité du reflet sur toute la surface, ajouté à `usure`, qui fait déjà varier la
  rugosité. Ampleur réglée matière par matière sur le réel, avec homogènes, sans paires presque identiques.
- **Échec visé.** `moka_pot`, peut-être `lego`. C'est aussi la demande du socle sur la rugosité variable (Q15).
- **Pourquoi.** L'aluminium réel varie plus que la plupart des matières simulées. La règle `distincts` déclare deux
  matières dès 0,6 d'écart de profil, alors que deux zones du même aluminium peuvent différer de 0,9 [mesuré,
  `C1_ampleur.py`, puis calcul].
- **Travaux proches et nouveauté.** La variation interne est connue depuis
  [Lensch et al. (2001)](https://vccimaging.org/Publications/Lensch2001IBR/Lensch2001IBR.pdf).
  [MatSeg (NeurIPS 2024)](https://proceedings.neurips.cc/paper_files/paper/2024/file/6ef4a4b387a5a547ea699f3df7fc1248-Paper-Datasets_and_Benchmarks_Track.pdf)
  injecte des motifs réels dans des scènes synthétiques. Nouveauté faible.
- **Code.** `_materiau`, `distincts` et les auréoles dans `simulateur.py`.
- **Réfutation.** D'abord un jumeau valide, sans GPU : AUC à 0,05 près du vrai `moka_pot`, t13 au moins égal à t09, et
  un gain en lecture regroupée. Sans lui, l'idée est abandonnée. Avec lui, un bras de 45 minutes, environ 1,8 $.
- **Risque.** Apprendre à tout réunir. Réapprendre la dernière couche sur des matières presque identiques a fait tomber
  `moka_pot` à 0,24 et 0,36 [mesuré, `D2_tete.py`].

### 5. Couleur : contrôle par vrai re-rendu

- **Principe.** Une fois le plafond retiré (préalable), juger la sensibilité à la couleur sur de vrais re-rendus, avec
  des palettes fixées d'avance. Une perte d'accord entre deux palettes n'est ajoutée que si le défaut persiste.
- **Échec visé.** `noniso3x` sur `s03` et `s15`. Même matière en plusieurs couleurs est la règle centrale du socle.
- **Pourquoi plus bas qu'au premier vote.** L'idée échouait à sa propre porte : 20 % des scènes simulées devaient perdre
  0,03 d'ARI, une sur 20 le fait.
- **Travaux proches et nouveauté.** Les pertes d'accord entre deux rendus sont connues. Pour l'invariance inverse, à la
  lumière, voir [SAIL](https://openaccess.thecvf.com/content/WACV2026/papers/Djeghim_SAIL_Self-supervised_Learning_of_Lighting-Invariant_Representations_from_Real_Images_with_WACV_2026_paper.pdf).
  Nouveauté faible.
- **Code.** `habiller` sait déjà re-rendre avec `palette_autre`.
- **Réfutation.** `s03` (plusieurs poses) et `s15` re-rendus, à huit essais : 0,03 d'écart au plus **et** K = 3. Un bras
  dédié seulement si 20 % de 50 scènes perdent 0,03 de plus que le placebo.
- **Risque.** Il n'y a peut-être presque rien à apprendre.

### 6. Partition de surface sans seuil

- **Principe.** Des jetons posés sur le maillage réunissent toutes les poses. Un décodeur rend directement la partition
  et K, sans décalage à caler. C'est l'idée la plus ambitieuse et la forme naturelle du palier P7.
- **Échec visé.** Le décalage unique, qui coûte le plus cher aujourd'hui.
- **Travaux proches et nouveauté.** [TabClustPFN](https://arxiv.org/abs/2601.21656) prédit des partitions de tableaux,
  [PointX](https://arxiv.org/html/2611.33157v1) des paramètres par point de surface. Leur réunion n'a pas été trouvée, sur une
  recherche courte. C'est la plus nouvelle de la liste.
- **Pourquoi si bas.** Réunir sept poses n'a pas réduit la confusion interne de `moka_pot` : elle monte de 0,913 à 0,953
  [mesuré, `B4_surface.py`]. Et un juge appris n'a pas su reconnaître la bonne partition.
- **Code.** Extraction, simulateur et entrée du réseau, soit l'essentiel.
- **Réfutation.** Le décodeur seul sur un réseau figé, 60 minutes, environ 2,4 $ : 0,02 de mieux sur les 40 scènes de
  contrôle et 0,60 sur `sneakers`, sans calage. Pas avant les idées 1 à 3.

### Hors classement, décision du groupe

**Apprendre sans étiquettes sur de vraies captures**, en demandant au réseau de s'accorder entre deux tailles ou deux
jeux de vues du même objet. Argument pour : le désaccord entre tailles est grand sur le réel et invisible en simulation.
Arguments contre : l'accord ne dit pas quelle lecture a raison, et tout réunir le satisfait. Des images réelles
entreraient dans l'entraînement. Données possibles : OpenIllumination, ou MARTINE sans aucun objet de test ni de
calibration.

## 4. Ordre des expériences

| Étape | Contenu | Coût | Point d'arrêt |
|---|---|---|---|
| 0a | **Première expérience.** Porte officielle, à huit essais, de t09 avec les positions à l'échelle | Processeur : 0,3 $ sur Modal, ou une heure et demie sur le PC | Non retenue si `s09` à `s15` repassent sous 0,785 ou si un témoin est perdu. `lego` à K = 3 : au groupe de décider |
| 0b | Sans GPU, dans cet ordre : porte de l'idée 1 à 24 vues, sonde de l'idée 2 sur `moka_pot` en d4, recherche de cause de l'idée 3. Retirer le plafond de recoloration | Processeur, environ une journée [estimé] | Une idée dont la porte échoue est abandonnée |
| 1 | **Premier essai de GPU.** Deux bras de 45 minutes depuis t09, plafond retiré : avec, puis sans les auréoles et le support d'E017 | 3,6 $ la paire | Si les deux bras passent sous t09, prolonger t09 nuit : on ne paie pas la seconde graine et Vulcan s'arrête là |
| 2 | Seconde graine appariée | 3,6 $ | Un écart qui change de signe entre graines ne compte pas |
| 3 | Ajouter à la loi gagnante les idées qui ont passé leur porte, une par bras | 1,8 $ par bras | Marges ci-dessous |
| 4 | Scènes neuves gelées, avec les références de `PROJET.md` (constante, couleur seule, SAMa) et un second dispositif (P8) | Rendu Blender | Sans elles, aucun progrès sur l'état de l'art ne peut être annoncé |
| 5 | **Entraînement long sur Vulcan** | environ 2 jours-GPU | Condition ci-dessous |

**Pourquoi l'étape 1.** Personne ne sait si E017 a aidé ou nui. De t12 à t13, les scènes réalistes passent de 0,668 à
0,772 et `moka_pot` de 0,361 à 0,599, mais `lego` tombe de 0,543 à 0,180 (tracker). Les idées 4 et suivantes en
dépendent.

**Lecture d'un essai.** Huit essais de symétrie, décalage recalé, deux tailles de grille. Le jumeau n'arbitre pas.

| Mesure | Un écart entre deux bras compte au-delà de |
|---|---|
| `banc_poses` sans le bol | 0,02 |
| `s09` à `s15` | 0,03 |
| `moka_pot` (7 poses) | 0,05 |
| `sneakers`, `lego` | 0,10 |
| `rock` et sphères | `rock` entier, sphères séparées |

Ces marges sont provisoires [supposé]. L'écart entre deux graines n'a jamais été mesuré, et l'étape 2 servira à les
corriger.

**Condition pour lancer Vulcan.** Un bras bat t09 lui-même, et pas seulement son témoin, de 0,02 sur `banc_poses` sans
le bol, sur deux graines, sans recul au-delà des marges ailleurs. Il doit aussi faire au moins aussi bien que la moyenne
des poids de t10 et t11 (E014). Le départ est ce bras, pas t13, qui découpe trop `lego` et `s13`.

## 5. Idées écartées, désaccords et plafond

### Écartées, et l'argument qui les a tuées

| Idée | Pourquoi |
|---|---|
| Entraîner à des tailles variées, élargir les convolutions | Rien à corriger en simulation : 0,962 en pleine grille contre 0,878 et 0,875 (32 scènes), aucun gain du champ large sur 12 bols difficiles |
| Adapter le réseau à chaque objet sur ses propres jumeaux | Réapprendre sur 24 scènes ordinaires fait aussi bien, sans couper `rock` |
| Scènes de matières presque identiques | `moka_pot` tombe à 0,24 et 0,36. En partie ambigu : un décideur qui connaît la frontière plafonne à 77 % |
| Plus de bols et de cavités | L'échec simulé venait surtout de la recoloration plafonnée. Sans elle, t13 réussit 12 bols sur 12 |
| Paires jumelles, avec une perte sur la différence | Erreur inchangée et décalage calé relevé de 1,9. Une partie des scènes portait le plafond, donc test à refaire si l'idée revient |
| Décider par une marge relative au lieu d'un seuil | 50 % des couples séparés pour 95 % exigés, pas mieux qu'un simple décalage |
| Générer puis vérifier, juge appris | 14 % de l'écart au plafond récupéré, pour 50 % exigés. `lego` passe de 7 à 16 groupes |
| Générer puis vérifier, juge physique sur des photos cachées | -60 % de l'écart, et aucun des 5 homogènes laissé entier : les variations internes se retrouvent dans les photos cachées |
| Partition en deux temps | Grand gain sur `moka_pot` avec t13, mais 0,005 ailleurs pour 0,02 exigés. À garder en tête pour cet objet |
| Base diffuse commune à deux termes | Dispersion des homogènes de 0,29 et 0,36 pour 0,17 exigé, aucun gain sur les vraies matières |
| Encodeur de relief en d4 | Un des trois critères atteint sur `sneakers` (+0,061, -0,004 et -0,021 pour +0,05, +0,05 et +0,03) |
| Plusieurs rebonds dans le simulateur | Aucun effet, par trois mesures |
| Joints et gravures plus fins qu'une cellule | Peu soutenue : le relief réel ne casse pas le jumeau de `lego` |
| Couper la couleur en entrée | Ne corrige ni `lego`, ni `moka_pot`, ni `s07`. E009 en avait montré le coût |
| Incertitude par cellule | À 8 vues, les log-cotes sont déjà bien calibrées. À une vue, elles sont trop sûres (pente de 0,62) : piste à garder pour ce seul cas |
| Moyenne de t09 et t13 regroupés | 0,647 sur `moka_pot` et 0,744 sur `s09` à `s15` : moins bien que chacun à son meilleur |

### Désaccords restants

- **Le support d'E017 dans l'essai de l'étape 1.** Un relecteur veut le garder dans les deux bras et ne tester que les
  auréoles. Les trois autres et le contre-expert veulent retirer les deux. La version à deux
  changements est retenue : elle dit d'abord si E017, pris en entier, a nui.
- **L'issue de cet essai.** Un relecteur parie que la loi actuelle gagne, un autre laisse la question ouverte.
- **Pourquoi la taille de lecture compte sur le réel et pas en simulation.** Personne ne l'explique. C'est la plus
  grosse question ouverte, d'où le rang 3.

### Ce qui empêche d'atteindre 100 %

Plafonds estimés par les relecteurs, en ARI [supposé] :

| Famille | Meilleur score vu | Plafond estimé | Ce qui bloque |
|---|---|---|---|
| `s07_bol` | 0,82 (7 poses) | 0,80 à 0,95 | L'extérieur mat ne voit presque jamais son reflet |
| `moka_pot` | 0,888 (7 poses) | 0,90 à 0,95 | Le laiton tient en quelques cellules |
| `lego` | 0,931 | 0,95 | |
| `s09` à `s15` | 0,804 | 0,85 à 0,90 | Pièces de `s11` plus fines qu'une cellule |
| `sneakers` | 0,48 | 0,55, ou 0,60 à 0,75 avec une information nouvelle | Matières presque sans contraste en reflet |

**Aucune version ne réunit tous ces meilleurs scores : la marge la plus proche est là.** Trois obstacles ne se lèvent
pas par l'entraînement :

- **Le dispositif.** 45 % de la surface ne voit pas son reflet à moins de 7,5° du miroir avec 8 vues [mesuré,
  `A_expo.py`]. Les LED sont trop proches de la caméra pour que l'effet de Fresnel se voie. Seul un autre dispositif le
  lèverait.
- **La vue unique.** Une matière dont aucun reflet n'est vu ne peut être que devinée par le contexte.
- **L'annotation.** L'accord entre deux annotateurs indépendants n'a jamais été mesuré. Tant qu'il ne l'est pas, viser
  0,9 sur `sneakers` n'a pas de sens. Une double annotation de cet objet lèverait le doute.
