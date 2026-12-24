# Méthode « ajustement physique »

Une des méthodes du projet, sur la branche `methode/ajustement-physique`. Le problème, les entrées, la sortie et la définition d'un matériau sont dans le socle,
`PROJET.md`, à la racine du dépôt. Ce dossier contient tout ce qui est propre à cette méthode.

## Principe

- On rassemble, pour chaque point de la surface, toutes ses mesures sur toutes les vues et toutes les LED.
- Un ajustement physique par objet cherche quelques lobes de reflet partagés. Chaque point a sa propre couleur
  diffuse, ajustée pour chaque hypothèse de matériau. Le contrôle E032 mesure l'effet d'un changement
  de peinture sur les résultats. L'albédo est utilisable à toutes les étapes (précision de Mathis, S30).
- Un encodeur expérimental à une vue compare le point seul à son voisinage (E051 et E052).
  Il distingue deux finitions connues en simulation. Il reste hors de la chaîne.

La proposition complète est dans `proposition-methode.md`. Elle n'est pas validée par les encadrants.

**Pour reprendre le travail, lire le [plan S30, idées de Mathis](plan-s30-idees-mathis.md).**
Le [bilan S29](controles-s29.md) rassemble les derniers résultats mesurés.
La [revue après E067](revue-e067-martine.md) présente le plan MARTINE initial.
Le [bilan des pics et la mission S25](bilan-pics-et-suite.md) date du 2026-12-14.
Le [bilan du 2026-12-13](etat-et-perspectives.md) détaille les autres méthodes et le
calendrier jusqu'au 2027-01-26.

## État au 2026-12-21

**E086, expérience sur le découpage.** L'option `--decoupage-rvb` de `calibrer` ou `tout` remplace Lab par
une compression identique des trois canaux diffus pendant le découpage B et D. La fusion reste inchangée.
La commande `recoloration` distingue désormais la stabilité des bords des régions, celle de la carte finale et
un diagnostic où les régions originales sont figées. Avec une calibration sur `rock` seul, en D à huit vues,
l'ARI sur `moka_pot` passe de 0,218 à 0,586. Sur `s02c`, l'IoU de la bande tombe de 0,529 à 0,364.
La stabilité finale après recoloration de `s03` se dégrade. **L'option reste expérimentale**.
Voir la fiche E086 dans `TRACKER.md`. Les résultats d'E085 ci-dessous utilisent aussi les sphères.

**[E085, photométrie dense P8, micro-relief O(2) et cohérence 3D multi-vues](e085-photometrie-dense-relief.md)**
(branche `feat/e085-phys-dense` issue de `methode/ajustement-physique` `9552ec7`, `67` tests verts, `0` avertissement,
`verite_open_count = 0`, `plate`, `straw_hat` et S30 bloqués dès l'import, `0,00` USD GPU, métriques exactes
`donnees.evaluation` sur `gt_annote = (gt > 0) & (gt < 255)` sans filtre `purete`). Chaîne 100 % analytique calibrée
uniquement hors banc sur `martine/rock` et les deux sphères MARTINE (`lambertian` et `specular`, `spheres_separees =
1,0` strict sur `12/12` configurations d8 et `--micro-pentes` d4 sans repli `ratio_pic`) :

- **Banc d8 à `V = 8` (`E085_m1f`, `29c9d90`)** : la variante `D` atteint **`ARI moy = 0,763`, `mIoU = 0,829`,
  `mSym = 0,645`, `F1_b1 = 0,523`** sur les `6` scènes multi-matériaux (plancher par scène `>= 0,644`, contre `0,453`
  pour `E084c D`), avec **`5/5` témoins homogènes à `K = 1/1`** (`rock`, `s04`, `s06b`, deux sphères), `s01 = 0,972`
  (`K = 2/2`, `F1_b1 = 0,875`), `s03 = 0,854` (`K = 3/3`, `0,935` en `C`), `s02c = 0,682` (`F1_b1 = 0,867`, `0,724` et
  `K = 2/2` en `A`), `s06a = 0,755` (`0,894` et `mIoU = 0,852` en `A` sans albédo), `s07_bol = 0,673` (`K = 2/2`) et
  `moka_pot = 0,644` (`alu = 0,909`, `plastique = 0,787`, `laiton = 0,986` en `A`/`C`). La variante `B` sans albédo
  atteint `ARI moy = 0,708`, `mIoU = 0,796`, `mSym = 0,646` avec `5/5` homogènes `K = 1/1`.
- **Palier à une vue `V = 1` (`E085_m1f`)** : la variante `D` atteint **`ARI moy = 0,480`, `mIoU = 0,617`,
  `mSym = 0,520`** avec **`5/5` témoins homogènes à `K = 1/1`** (`s07_bol = 0,964`, `s01 = 0,794` et `0,884` en `B`,
  `s03 = 0,757`, `moka_pot laiton = 0,972`).
- **Micro-relief analytique `O(2)` en d4 (`E085_m2d`, `--micro-pentes`, 12 descripteurs F1-4)** : calibration appariée
  `rock --micro-pentes` (`K = 1/1` partout, `4/4` `spheres_separees = 1,0` strict, lecture en flux `8x` moins gourmande
  en RAM). Sur `sneakers` d4 (`15` classes visibles, `255` exclus), la variante `A` sans albédo atteint **`K = 15/15`,
  `ARI = 0,183`, `NMI = 0,382`, `mIoU = 0,111`, `F1_b2 = 0,369`** (`C` : `ARI = 0,174`, `NMI = 0,386`, `F1_b2 = 0,383`).
- **Cohérence 3D multi-vues P7 et Vulcan** : relevé 3D sur `4` poses jusqu'à `61 deg` (`verite_open_count_3d = 0`),
  avec `s01` COVIS3D `ARI = 0,968` (`cross_ARI = 0,893`), `s03` COVIS3D `ARI = 0,915` (`cross_ARI = 0,912`), `moka_pot`
  COVIS3D `ARI = 0,549` (`pose 17 = 0,758`, `cross_ARI = 0,810`) et `sneakers` d4 `cross_ARI = 0,643` sur `337 271`
  pixels co-visibles. Test P8 multi-bancs validé (`16` LED, `48` LED, `20` sources directionnelles). Scripts SLURM hors
  ligne prêts : `sbatch cluster/e080_vulcan.sbatch` et `sbatch cluster/e085_sneakers_vulcan.sbatch`.
- **Limites ouvertes (E016 reste la chaîne par défaut)** : sur-segmentation fine sur `moka_pot` et `s06a` limitant
  `mSym`, recoloration P1 sur `s03` encore au-dessus de `0,02` (`|Delta ARI| = 0,033` en `A`, `0,278..0,287` en
  `B`/`D`), et plafond du relief analytique pur sans VFM sur les 16 sous-textiles de `sneakers` (`0,183`).

**E085 jalon 1 (`E085_m1b`, `d13177e`)**, photométrie dense P8, calibration quantiles + sphères et RAG-1 anti-fuite :
`V = 8 A` sans albédo `ARI = 0,640`, `mIoU = 0,751`, `mSym = 0,621`, `V = 1 A` `ARI = 0,377`, `5/5` homogènes `K = 1/1`
à `V = 1`. Remplacé par le jalon 1b (`E085_m1f`) ci-dessus.

**[E084, fusion RAG bi-étage et VarPro sur régions denses 2 mm](e084-fusion-regions-denses.md)** (pivot post-E083,
voie A de S30, variantes `A` à `D`, `57` tests verts, `0` lecture de `verite/`, `plate` et `straw_hat` fermés).
Calibrée uniquement sur `martine/rock` d8, la chaîne lève les trois verrous d'E083 (`s02c_bande`, `s04_facettes`,
`moka_pot`) avec `100 %` de couverture Q16 :

- À `V = 8`, `E084b D` (`7f00574`) atteint `ARI moy = 0,537`, `mIoU = 0,727`, `mSym = 0,616` sur `6` scènes
  multi-matériaux (contre `0,301 / 0,489` pour le témoin `couleur`), dont `s03_croisement` (`K = 3/3`, `ARI = 0,930`),
  `s02c_bande` (`K = 2/2`, `IoU_bande = 0,671`), `s06a` (`IoU_or = 0,946`, `IoU_acier = 0,787`), `s07_bol`
  (`ARI = 0,778`) et `s06b` (`K = 1/1`).
- En variante `A` sans albédo à `V = 8`, `E084c` (`3983e53`) obtient `mIoU = 0,954` (`ARI = 0,674`, `alu = 0,919`,
  `plastique = 0,976`, `laiton = 0,968`) sur `moka_pot` réel.
- À une vue (`V = 1`), `D` obtient `K = 3/3`, `ARI = 0,808`, `mIoU = 0,903`, `mSym = 0,903` (`laiton = 1,000`) sur
  `moka_pot` réel et `K = 2/2`, `ARI = 0,826` sur `s01_sphere_coupee`.
- Reste hors chaîne par défaut (E016 inchangée) : `s01` reste à `K = 1` à `V = 8` (`tau_loc` fixé par `max_local` sur
  `rock`), `s04` garde `1` à `2` éclats d'arête (`mIoU = 0,999`) et `--micro-pentes` (d4, Q15) attend Vulcan.
- Code : `matseg/types_regions.py`, `matseg/photometrie_dense.py`, `matseg/fusion_rag_dense.py`,
  `matseg/e080_fusion_regions.py`, script SLURM `cluster/e080_vulcan.sbatch`.

## État au 2026-12-20

**[E083, signatures angulaires denses par petites régions](e083-signatures-denses.md)** (test falsifiable #1 S30,
verdict **`PIVOT`**). En d8 sur 6 scènes (`V = 1` et `V = 8`, calibré sur `rock` seul, `7 min 54 s` CPU), le découpage
compact à 2 mm conserve les petites pièces (`IoU*_bande = 0,786` sur `s02c`, `IoU*_laiton = 0,986` sur `moka_pot`) et
améliore nettement les frontières sur `s01` (`ARI = 0,312`, `F1_b1 = 0,213`) et `s03` (`ARI = 0,495`, `F1_b1 = 0,496`)
tout en gardant `K = 1` sur `s06b`, mais le k-means global perd `s02c` et l'excès brut échoue sur `s04` et `moka_pot`.
Code : `matseg/e083_signatures_denses.py`.

## État au 2026-12-15

**[E077a, impression contre relief, exploratoire](impression-et-relief-e077a.md).** En simulation idéale, la part
de la réponse qui varie d'une LED à l'autre distingue une impression d'un relief de même période,
à condition de garder la phase ou le signe (Gabor complexe, ondelettes signées). L'énergie seule
échoue. Les frontières débordent de 1 à 3 mm et le témoin des pentes d'E074b reste meilleur.
Aucune mesure fréquentielle n'entre dans la chaîne.

**[S30, idées de Mathis](plan-s30-idees-mathis.md).** Deux pistes à tester. Découper par
couleur puis regrouper les régions par matériau, et mesurer les fréquences spatiales sous
plusieurs éclairages. Comparer l'apport de l'albédo au découpage, à la fusion et aux deux.
Plan proposé, sans changement de la chaîne par défaut.
Le [lot synthétique réservé](lot-reserve-s30.md) et les fiches E076 à E082 sont écrits.
Deux essais ont des résultats, E077a (exploratoire) et E079. Les autres ne sont pas lancés.

**[E079, borne de la fusion parfaite](fusion-ideale-e079.md)**, simulation à une vue.
Après un découpage en régions de 2 à 8 mm, une fusion idéale retrouverait au moins 95,8 %
de l'aire. Les pertes portent sur les limites et sur les pièces de moins de 1 %. La couleur
aide si elle suit la matière et déplace la limite si elle s'en écarte. Code :
`matseg/fusion_ideale_s30.py`.

**[S29, contrôles E068 à E075b](controles-s29.md).** Sur la cafetière à trois matières,
E066 dépasse E037 à 6 000 points (ARI moyen de 0,873 contre 0,624) et passe derrière
à 20 000 (0,768 contre 0,805). Un changement du partage des mêmes vues suffit à
couper le corps de la cafetière. Trop peu de points de laiton entrent dans la recherche
des groupes. La chaussure sert à tester la stabilité. Son annotation reste secondaire.
L'assiette et le chapeau sont réservés à une validation après relecture indépendante.
E016 reste la chaîne par défaut. [Commandes et tableaux par tirage](controles-s29.md#reproduire).

**[S28, stabilité des signatures entre vues](stabilite-entre-vues.md).** E065 vérifie les
groupes sur deux ensembles de poses. E066 utilise en plus les pics de reflet pour fusionner
des groupes. Sur trois nouveaux tirages des mêmes photos, la mIoU moyenne vaut 0,617 sur
la cafetière à trois matières (0,928 sans le laiton) et 0,145 contre la référence provisoire
de la chaussure. La roche et les briques restent
uniformes. Un autre tirage de la cafetière reste en cinq groupes. L'invariance à la couleur
reste fragile. Les deux variantes restent expérimentales. [Commande et export PLY](stabilite-entre-vues.md#reproduire-une-segmentation).

**[S27 et expériences E060 à E062](signatures-et-regroupement.md).** À centres fixes, changer
la peinture modifie encore les attributions. La variante expérimentale `--e061` vérifie la
couverture des groupes et propage les votes sûrs sur la surface. Sur six cas réservés à deux
plastiques simulés, l'ARI moyen passe de 0,771 à 0,937. Trois cas satisfont tous les critères.
Le gain ne se retrouve ni sur l'ellipsoïde à nombre variable ni sur les photos. La cafetière
réelle reste en un groupe malgré un signal dans les signatures. E016 reste la chaîne par défaut.

**[E059, couverture du reflet](segmentation-ouverte.md#couverture-du-reflet-e059).**
Le Transformer moyen retrouve le nombre de matières sur 10 des 12 scènes Blender individuelles
(mIoU de 0,822). Il coupe la sphère brillante et échoue sur le bol. La restriction des centres
aux points les plus proches du reflet corrige la sphère, mais perd la bande fine et dégrade
la séparation des cinq finitions. Le contrôle de couleur échoue sur deux plastiques simulés
sur la forme de `lego`. Sur les photos de la cafetière à 20 000 points, E037 seul fournit
la séparation de la variante hybride (mIoU de 0,855 avec les labels relus sans le laiton).
Les variantes restent hors chaîne. [Commandes et historique](TRACKER.md#expériences).

**E058 (2026-12-14).** Contre les labels relus de `moka_pot` (3 matières), les prédictions et l'ordre des
méthodes d'E029 ne changent pas, E020 F reste en tête. Le laiton n'est séparé par aucune méthode. `sneakers`
(16 classes annotées) est un nouveau cas de `matseg.reel`. Les méthodes d'E058 échouent sur cet objet.
La référence de la cafetière inclut le laiton par défaut depuis l'intégration de Q19.
Voir [Q19](TRACKER.md#propres-à-la-méthode).

[Segmentation sans K fourni, E054 à E056](segmentation-ouverte.md). Un encodeur métrique produit
128 valeurs par point. Regroupement automatique, option de contrôle physique E037 et export PLY.
Le Transformer moyen entraîné sur Vulcan trouve le bon nombre sur les six scènes multimatériaux
mais divise la sphère brillante uniforme. Sur les dix scènes disponibles le 2026-12-14, 9 comptes exacts sur 10
et 0,856 de mIoU contre 0,882 pour le petit modèle. Sur la cafetière, seul le contrôle E037 sépare
les matières à 6 000 et 20 000 points. [Lanceur PowerShell](outils/evaluer_e056.ps1). Hors chaîne.

[Encodeur spatial et pilote Vulcan](encodeur-spatial.md). La correction des gains et le retrait du
diffus dominent le résultat. Apport modeste du voisinage, recul sur les îlots et sensibilité aux gris
extrêmes. Le pilote E053 est prêt pour un essai limité, sans soumission.

[Diagnostic avant entraînement](diagnostic-entrainement.md). E049 vérifie les données et le cas à une vue.
E050 entraîne sur CPU une sonde à deux finitions connues, hors chaîne. Elle gagne près du reflet mais
reste trop sensible à la clarté diffuse. Commandes dans [le suivi](TRACKER.md).

**E042 et E043 (2026-12-14).** Les pics d'E037 gardent le nombre de matériaux, une descente par propagation et
séparation ([Polzehl et Spokoiny 2006](https://doi.org/10.1007/s00440-005-0464-1)) place la frontière. Contrôle
étendu : 11 cas réussis sur 16 contre 4. Banc Blender : mIoU de 0,733 contre 0,706. Mais `moka_pot` recule à
20 000 points. Garder E016 aux points exposés au reflet (E043) donne 15 cas réussis sur 16 et 0,781 sur le banc, mais échoue sur
`moka_pot`.
Hors chaîne. Voir les [fiches](TRACKER.md#expériences).

**E044 et E045.** Sur la cafetière à 20 000 points, même une correction parfaite des seuls points douteux
plafonnerait à 0,6974 de mIoU contre 0,8387 pour E037. L'annotation est approximative. Des points classés
« sûrs » sont mal étiquetés sur le corps métallique. Les arêtes géométriques ne règlent pas ce problème.
La couleur ne sert qu'à construire des scènes de contrôle. [Protocole et résultats](TRACKER.md#première-étape-géométrie-sur-la-base-e042).

**E046 et E047.** Sur les mêmes 6 000 points de la cafetière, 419 étiquettes changent quand la descente
utilise les 20 000 points. Ni augmenter la limite du nombre de voisins ni échanger les taux cibles ne
rattrape le recul. La cause reste ouverte. Les essais E044 à E047 restent hors chaîne. Le banc Blender
et deux des quatre géométries du contrôle restent à passer pour E044.

**E048, borne de séparabilité (simulation, 2026-12-14).** Sous un dôme comme celui de MARTINE, couleur éliminée,
c'est l'erreur de modèle qui limite la séparation, d'abord l'erreur de normale, pas le bruit. Sur des zones
exposées au reflet de 20 points, un rapport de rugosité de 1,5 à α = 0,15 se sépare avec 1,5° d'erreur de
normale, rien avec 5°. La moitié basse d'une sphère ne voit jamais le reflet. Une vue : même puissance par point
exposé, mais 5 % de points exposés. [Fiche](TRACKER.md#expériences).

**Derniers contrôles, E040 et E041.** Sur les photos de MARTINE, E037 obtient 0,839 de mIoU sur
`moka_pot` à 20 000 points contre 0,784 pour E020 F. Le classement s'inverse à 6 000 points et
l'annotation est approximative. Sur la géométrie réelle de `lego` avec deux plastiques simulés,
le plan transverse reste mal localisé. Voir les [fiches et commandes](TRACKER.md#expériences).

**E036 à E039.** À 6 000 points, E018 décide si les deux morceaux doivent fusionner.
Leur frontière est imposée par la géométrie. Pour tester sa localisation, on tourne la séparation entre deux
plastiques simulés et on distingue stabilité et justesse. Les résultats sur deux formes du banc restent
expérimentaux. E016 reste la chaîne par défaut. Voir les [fiches et commandes](TRACKER.md#expériences).

| Étape de la proposition | État |
|---|---|
| Mesures par point | Faites et vérifiées sur `lego`, `rock`, `sneakers`, `moka_pot` et les deux sphères de calibration (E007 à E009, E013) |
| A. Ce que le dôme permet de distinguer | Faite (E007, E009) |
| B. Ajustement physique en simulation | Faite (E010), complétée par la coupe de graphe sur tous les points (E011) et les métaux colorés (E012) |
| C. Ajustement physique sur le réel | Commencée (E013, E016). `rock` sort en 1 matériau, ce qui seul ne prouve rien (E015). Échoue sur les deux sphères et sur `moka_pot` : le reflet net est mieux mesuré depuis E016, mais pas encore décidé |
| Revue critique et chaîne révisée | Faites (E015, E016). La chaîne d'origine tombe à 1 matériau sur un contrôle hors de la famille du modèle. La chaîne révisée est la chaîne par défaut depuis le 2026-12-12, sans être validée |
| Portage sur PyTorch et GPU | Fait pour les parties lourdes (E017). Mêmes étiquettes que le code d'origine |
| Preuve par pics de reflet, par morceaux de surface | Essai hors chaîne (E018, `matseg/pics.py`). Critères figés tenus sur les deux sphères et sur `rock`. Trois objets seulement, non validé, pas branché sur la chaîne. Ne tient pas une frontière sans arête (E019, `matseg/descente.py`, critères non tenus). Groupes sans morceaux fixes : mieux, critères non tenus (E020, `matseg/groupes.py`). Sur `lego`, le taux dépend de la géométrie et coupe un flanc à tort (E021, `matseg/profil.py`) |
| Contrôle des pics sur les rendus Blender | E022. Pics reproductibles près des positions miroir sur trois sphères synthétiques. Couverture partielle, aucune partition déduite |
| Segmentation des rendus sans frontière ni nombre de matériaux fournis | E023 à E025. La vérification des pics par point retrouve les deux finitions sur la sphère coupée et la tache de 3 %. Elle recule face à E016 sur le croisement de trois matériaux |
| Comparaison de toutes les méthodes sur le banc du cluster | E026. Aucune ne gagne partout. Meilleure existante : E024 (mIoU moyenne de 0,764) |
| Lobe par point à amplitude libre, nombre par les ancres | E027 (`matseg/lobes.py`), réglée sur le banc : 0,849. Données non vues (E028, E029) : meilleure mIoU sous géométrie dégradée, mais sur-segmente le réel. Hors chaîne |
| Nombre de matériaux décidé contre des placebos de l'objet | E030 (fusion des groupes d'E027) puis E031 (fusion de petites régions), `matseg/placebo.py`. Règlent la sur-segmentation des surfaces brillantes réelles. E031 sépare les deux sphères (0,98) et `moka_pot` (0,64), mais coupe `lego` par la couleur. Non validées, hors chaîne. Note : `piste-decision-auto-calibree.md` |
| Contrôle par changement de couleur | E032 (`matseg/controle_couleur.py`), contrôle de robustesse à la peinture. Depuis le 2026-12-15 (socle, P1), il évalue la dépendance à la couleur et n'interdit pas l'usage de l'albédo. Seule E018 le tient sur les deux géométries. E020 suit la couleur. Les méthodes à lobe coupent une matière par la géométrie et basculent avec le bruit |
| Diffus sans couleur par construction | E033 à E035 (`matseg/invariant.py`). Ferme la fuite par la forme du diffus (test unitaire), pas l'effet du bruit. Ne tiennent pas le contrôle |
| Frontière et bruit de mesure | E036. Les deux plastiques peuvent aboutir à un seul groupe stable. Le témoin sans image mesure la contribution du découpage par position |
| Pics corrigés par angle | E037 (`matseg/pics_angles.py`). Bon nombre de groupes sur 24 simulations, ARI insuffisant pour les deux coupes sur chaque forme. Hors chaîne |
| Points jamais vus | E038 (`matseg/prolongement.py`). Sur les facettes, changer uniquement la propagation d'E016 améliore la justesse mais ne tient pas le critère de stabilité fixé. Hors chaîne |
| Effet du seuil des pics | E039. Retirer le doublement du diffus évite les six fausses séparations sur huit essais à une matière, même sans correction angulaire. Calibration absolue à vérifier sur le réel |
| Frontière adaptative et combinaison avec E016 | E042 et E043 (`matseg/pics_adaptatifs.py`). Le nombre vient des pics, la frontière d'une descente par propagation et séparation, ou d'E016 aux points exposés. Meilleures sur le contrôle et le banc, recul sur `moka_pot`. Hors chaîne |
| Borne de séparabilité sous le dôme | E048 (`matseg/separabilite.py`). Simulation par point sur une sphère, sans données. Écart minimal séparable selon la taille de zone, les défauts de modèle et le dispositif (Q15, P8). Hors chaîne |
| D à H. Encodeur appris, hybride, palier à une vue, validation, références | E050 à E052, classification binaire simulée. E054 à E056, segmentation multivue sans K fourni. Validation indépendante sur photos à faire |
| Données partagées et labels relus | E057 (banc et réels lus depuis Hugging Face, mêmes prédictions), E058 (méthodes d'E029 renotées contre les labels relus de `moka_pot`, `sneakers` en nouveau cas, laiton jamais séparé). Hors chaîne |
| Segmentation ouverte, signatures et vote | E059 à E062 (`matseg/couverture_ouverte.py`, `modes_couverts.py`). Couverture du reflet, vérification des modes, propagation. Gain sur six cas simulés (ARI de 0,771 à 0,937), aucun sur photos. Hors chaîne |
| Stabilité entre vues, confirmation par les pics | E063 à E067. E066 donne mIoU de 0,617 sur la cafetière (0,928 sans le laiton). Hors chaîne |
| Contrôles S29 | E068 à E075b. E066 dépasse E037 à 6 000 points (ARI de 0,873 contre 0,624) et recule à 20 000 (0,768 contre 0,805). Mesure de la trame, petites inclusions. E016 reste la chaîne par défaut |
| S30, impression et relief | E077a (`matseg/impression_s30.py`), exploratoire. La variation selon la LED sépare impression et relief, les frontières débordent de 1 à 3 mm. Critère non tenu |
| S30, borne de la fusion parfaite | E079 (`matseg/fusion_ideale_s30.py`). Simulation à une vue, A_max au moins 0,958. E076, E077, E078, E080, E081, E082 écrites, non lancées |

Deux chaînes existent dans `matseg/chaine.py` :

- `segmenter_revisee` (E016), la chaîne par défaut depuis le 2026-12-12 : coûts robustes, mesures saturées en
  bornes basses, normale affinée par matériau, nombre de matériaux décidé par l'énergie de l'étiquetage. Elle règle
  cuivre contre or, or contre acier et l'aluminium seul, et tient mieux hors famille (ARI moyen de 0,19 à 0,56).
  Elle ne tient pas tous ses critères figés : deux scènes à lobe hors modèle reculent, le matériau minoritaire
  reste rejeté.
- `segmenter`, la chaîne d'origine (E011 à E014), gardée pour rejouer ces expériences. En simulation dans la
  famille du modèle, elle marche sur des régions étendues. Elle échoue hors famille, sur les matériaux en trop des
  métaux et sur un matériau minoritaire.

Sur le réel, aucune des deux ne sépare encore un objet à plusieurs matériaux. La chaîne révisée est choisie par
défaut, pas validée. Chiffres, réserves et suite dans `TRACKER.md`.

La variante expérimentale E024 propose des matériaux à partir des pics locaux, puis vérifie la largeur
du reflet GGX sur les mesures de chaque point. Elle suppose des diélectriques isotropes de même F0.
Sur la tache de 3 %, son IoU passe de 0,954 à 0,829 avec une perturbation de 2° des normales.
Les deux scènes cibles ont servi au développement. Le transfert aux photos reste à tester.

## Contenu du dossier

| Fichier | Contenu |
|---|---|
| `TRACKER.md` | Suivi de la méthode, questions, décisions, journal, expériences, bibliographie, prochaines étapes |
| `controle_pics.py`, `figure_pics.py` | Diagnostic autonome E022. NumPy et OpenCV avec EXR pour le calcul, Matplotlib pour la carte. Voir la fiche pour les commandes et fichiers |
| `matseg/pics_locaux.py`, `matseg/pics_verifies.py` | Découverte locale des profils et variante avec vérification physique par point |
| `matseg/banc_exr.py`, `comparer_exr.py`, `noter_exr.py`, `planche_exr.py` | Préparation des données, prédiction, évaluation séparée et comparaison visuelle dans le module `matseg` |
| [Catalogue des méthodes](catalogue-des-methodes.md) | Chaque méthode de la branche : mesure, décision, code, forces, défauts. Lecture du tableau de bord, protocole pour proposer une amélioration, pistes relevées |
| [Tableau de bord](tableau-de-bord.md), `tableau-de-bord.json` | Notes par capacité et par jeu (banc, géométrie dégradée, réel), à côté de « tout en un groupe ». Généré par `matseg/tableau_de_bord.py`. Version commitée du 2026-12-13, sans E033 à E037 que le générateur sait noter, ni `sneakers` |
| `matseg/reel.py` | E029 : toutes les méthodes sur les objets réels de MARTINE, même lanceur et même notation que le banc |
| `matseg/verites_moka.py` | E058 : les prédictions de `reel` sur `moka_pot` notées contre l'annotation géométrique et les labels relus, en 2 et 3 matières |
| `matseg/banc_cluster.py` | E026 et E028 : lecture du banc au format de MARTINE, toutes les méthodes sur les mêmes mesures, notation et bilan |
| [État et perspectives](etat-et-perspectives.md) | Bilan du 2026-12-13 : où on en est, ce qu'on a appris, perspectives |
| `matseg/controle_couleur.py` | E032, contrôle par changement de couleur. Option `--etendu` d'E036 pour varier le bruit seul et tourner la frontière. Géométries MARTINE ou tables du banc EXR |
| `matseg/transfert_pics.py`, `matseg/planche_transfert.py` | E040, transfert sur les photos réelles, annotation séparée et comparaison sur la cafetière. E041 utilise le contrôle étendu sur les mêmes tables |
| [Piste : frontière par les contours](piste-frontiere-par-contours.md) | Proposition initiale (S24, E044). La deuxième étape par la couleur reste en attente |
| `matseg/pics_adaptatifs.py` | E042 et E043 : descente par propagation et séparation des comptes de pics, hybride et combinaison avec E016. Option `--courbe` du contrôle pour la frontière courbe |
| `matseg/contours.py`, `matseg/bilan_contours.py` | E044, coupe pondérée, garde des points sûrs, comparaison sur simulations, rendus et photos. Lancer `uv run python -m matseg.bilan_contours --help` |
| `matseg/plafond_contours.py`, `matseg/planche_contours.py` | E045, plafond de mIoU à points sûrs figés et carte des erreurs sur une même pose de la cafetière |
| `matseg/separabilite.py` | E048, borne de séparabilité par simulation, sans données ni GPU. `uv run python -m matseg.separabilite --help` |
| `matseg/densite_contours.py` | E046, densité et voisinage. E047, échange des taux cibles et comparaison sur les points communs |
| `outils/reduire_table.py` | Table réduite aux points tirés, lue en flux sur le montage de la VM. Toutes les colonnes depuis E042 |
| `matseg/invariant.py` | E033 à E035 : diffus retiré sans couleur, lobe gris, gains des LED estimés sur l'objet |
| `outils/copier_table.py` | Copie fiable des tables depuis le montage de la VM (lectures courtes sans erreur). Les autres fichiers de `outils/` (`audit_apprentissage.py`, `pilote_e053.slurm`, `entrainer_e055.slurm`, `suivi_e055.py`, `evaluer_e056.ps1`) sont décrits avec leur expérience, dans les lignes de E049 à E056 |
| `outils/audit_apprentissage.py`, `matseg/sonde.py` | E049 : inventaire des données et couverture. E050 : sonde supervisée à une vue |
| `matseg/simulation_locale.py` | E051 : simulateur de voisinages à une vue (zones, lobes GGX et Beckmann, nuisances), sans données externes. Sert à l'entraînement et à l'évaluation de l'encodeur |
| `matseg/encodeur_local.py` | E051 : descripteurs photométriques sans ordre des LED et encodeur à deux échelles (point seul, voisinage). Hors chaîne |
| `matseg/gains_locaux.py` | E052 : correction relative des gains des LED d'une pose, sans lire les labels. Utilisé par `evaluer_local.py` |
| `matseg/entrainer_local.py`, `matseg/evaluer_local.py`, `matseg/pilote_local.py`, `outils/pilote_e053.slurm` | E051 à E053 : entraînement CPU, évaluation appariée, pilote Vulcan préparé (voir `encodeur-spatial.md`) |
| `matseg/materiaux_continus.py`, `matseg/apprendre.py`, `matseg/metrique.py`, `outils/entrainer_e055.slurm`, `outils/suivi_e055.py` | E054 et E055 : simulateur de matériaux continus, entraînement de la signature à 128 valeurs, suivi sur Vulcan |
| `matseg/partition_ouverte.py`, `matseg/noter_ouverte.py`, `matseg/planche_ouverte.py`, `matseg/objet_inedit.py`, `outils/evaluer_e056.ps1` | E056 à E056e : partition sans K fourni (option `--e061`), notation séparée, ellipsoïde inédit |
| `matseg/couverture_ouverte.py`, `matseg/saturation_ouverte.py`, `matseg/planche_couverture.py` | E059, E059c : couverture du reflet, mesures saturées |
| `matseg/couleur_ouverte.py` | E059b : protocole de recoloration d'E032 appliqué à la segmentation ouverte (table simulée, contrôle). Réutilisé par E059, E060 et E063 |
| `matseg/acquisitions_s27.py`, `matseg/diagnostic_s27.py`, `matseg/profils_modes.py`, `matseg/modes_couverts.py`, `matseg/evaluer_modes.py`, `matseg/choix_modes.py`, `matseg/controle_nombre.py`, `matseg/bilan_appuis.py`, `matseg/classement_appuis.py`, `matseg/planche_s27.py` | S27, E060 à E062d : signatures, centres, vérification des modes, propagation, nombre de matières variable |
| `matseg/vues_s28.py`, `matseg/contrastes.py`, `matseg/groupes_stables.py`, `matseg/cohesion.py`, `matseg/selection_s28.py`, `matseg/partition_s28.py`, `matseg/evaluer_s28.py`, `matseg/confirmation.py`, `matseg/valider_s28.py`, `matseg/temoins_s28.py`, `matseg/explorer_s28.py`, `matseg/essais_s28.py`, `matseg/planche_s28.py` | S28, E063 à E067 : contrastes répétables, règle de sélection figée, confirmation par les pics (E066), témoins |
| `matseg/stabilite_s29.py`, `bascule_s29.py`, `courbes_s29.py`, `noter_s29.py`, `temoins_s29.py`, `couleurs_s29.py`, `ajout_s29.py`, `representant_s29.py`, `inclusions_s29.py`, `petits_modes.py`, `trame_s29.py`, `trame_affine.py`, `phase_s29.py`, `secteurs_s29.py`, `facteurs_s29.py`, `planche_s29.py` | S29, E068 à E075b : un module par essai, correspondance dans [controles-s29.md](controles-s29.md#reproduire) |
| `matseg/impression_s30.py`, `matseg/bilan_e077a.py` | E077a : impression contre relief en simulation, bilan sur la réserve |
| `matseg/fusion_ideale_s30.py` | E079 : sursegmentation sur une vue et borne de la fusion parfaite. `uv run python -m matseg.fusion_ideale_s30 predire`, `noter`, `synthese` |
| `matseg/e083_signatures_denses.py`, [E083](e083-signatures-denses.md) | E083 : test falsifiable #1 S30 sur les signatures angulaires denses par régions compactes de 2 mm |
| `matseg/types_regions.py`, `matseg/photometrie_dense.py`, `matseg/fusion_rag_dense.py`, `matseg/e080_fusion_regions.py`, `cluster/e080_vulcan.sbatch`, `cluster/e085_sneakers_vulcan.sbatch`, [E084](e084-fusion-regions-denses.md), [E085](e085-photometrie-dense-relief.md) | E084 et E085 : photométrie dense P8, fusion RAG bi-étage symétrique, VarPro diélectrique-conducteur, micro-relief multi-échelles `O(2)` (F1-4), harnais S30 (`A` à `D`), recoloration P1, cohérence 3D P7 et scripts SLURM Vulcan hors ligne |
| [Plan S30, idées de Mathis](plan-s30-idees-mathis.md) | Plan de S30 : découper par couleur puis regrouper, fréquences spatiales, usages de l'albédo. Fiches E076 à E082 |
| [Lot réservé de S30](lot-reserve-s30.md) | Manifeste du lot synthétique réservé, familles, graines 30001 à 30999, règle d'ouverture unique |
| [Impression et relief, E077a](impression-et-relief-e077a.md) | Bilan exploratoire et commandes de `matseg/impression_s30.py` et `matseg/bilan_e077a.py` |
| [Fusion idéale, E079](fusion-ideale-e079.md) | Rapport et commandes de la borne de la fusion parfaite (`matseg/fusion_ideale_s30.py`) |
| [Contrôles S29](controles-s29.md) | Bilan de E068 à E075b, tableau des commits et commandes de reproduction |
| [Revue après E067](revue-e067-martine.md) | Évaluation des essais S27 et S28 et plan de contrôles sur MARTINE |
| [Segmentation ouverte](segmentation-ouverte.md) | Guide de E054 à E059 : encodeur métrique, partition sans K, Transformer entraîné sur Vulcan |
| [Signatures et regroupement](signatures-et-regroupement.md) | S27, E060 à E062 : signatures, centres, vote et propagation |
| [Stabilité entre vues](stabilite-entre-vues.md) | S28, E063 à E067 : contrastes répétables, confirmation par les pics, export PLY |
| [Diagnostic avant entraînement](diagnostic-entrainement.md) | E049 et E050 : données disponibles, sonde à une vue |
| [Encodeur spatial et pilote Vulcan](encodeur-spatial.md) | E051 à E053 : voisinage, gains par pose, pilote GPU préparé |
| [Bilan des pics et mission S25](bilan-pics-et-suite.md) | Bilan du 2026-12-14 sur les pics de reflet et mission à transmettre |
| `matseg/placebo.py` | E030 et E031 : nombre de matériaux décidé par un gain sur poses réservées contre des coupes placebo de l'objet |
| [Piste de décision auto-calibrée](piste-decision-auto-calibree.md) | État de l'art sur le choix du nombre de matériaux sous modèle faux, et proposition à l'origine d'E030 et E031 |
| `matseg/lobes.py` | E027 : lobe de reflet par point à amplitude libre, candidats, ancres, propagation. Lanceur sur le réel (E028) |
| [Revue du banc](revue-critique-banc.md) | Analyse du 2026-12-13, contrôles des scènes et proposition pour distinguer les pics rares à une vue puis en 3D |
| `proposition-methode.md` | La méthode proposée, son plan d'expériences, ses critères de réussite |
| `choix-de-la-methode.md` | Le rapport d'état de l'art qui fonde ce choix de méthode |
| `mesures-par-point.md` | Le code : comment le lancer, format de la table des mesures, vérifications, temps de calcul, chaîne de segmentation |
| `matseg/` | Le code Python |
| `tests/` | Les tests |
| `modal_vitesse.py` | Lanceur d'une commande de `matseg` sur un GPU loué chez Modal. N'envoie que `matseg/` |
| `pyproject.toml`, `uv.lock` | L'environnement Python de la méthode, géré par `uv`. PyTorch en fait partie depuis E017 |

## Lancer

Depuis ce dossier, avec la racine des données dans `MATERIALS_SEG_DATA` :

```
uv sync
uv run pytest
```

Les données n'ont pas à être copiées à la main. Depuis le 2026-12-14, `matseg/sources.py` passe par le paquet
commun `donnees` (`docs/donnees-partagees.md`, depuis la racine du dépôt) : avant de lire un objet ou une scène, ce
qui manque sous `MATERIALS_SEG_DATA` est téléchargé depuis le dépôt Hugging Face du projet
(https://huggingface.co/datasets/Xelema/materials-segmentation), ou depuis Dataverse pour MARTINE en secours. Ce qui
est déjà sur le disque est gardé, sans accès au réseau.

- Banc de synthèse : dossier `synthetic-cluster/`, la copie publiée sur le dépôt. Le dossier local `synthetic/` de
  certains disques contient un autre rendu (variantes s08, essais), qui n'est pas sur le dépôt.
- MARTINE : `martine/<objet>/`. `matseg.reel` note avec les labels publiés en version 1 au moins (`moka_pot`,
  `sneakers`). Les
  versions 0 (`lego`, `rock`...) sont des préannotations non relues et ne sont pas utilisées.
- Version des données : `MATSEG_HF_REVISION=labels-v3` (une étiquette du dépôt) les fige pour une expérience. Le
  `scores.json` du banc et des objets réels note la révision demandée et la source de chaque élément (`donnees`).
- Vulcan : les nœuds de calcul n'ont pas Internet. Télécharger d'abord sur le nœud de connexion, avec
  `MATERIALS_SEG_DATA` sur scratch, par exemple `uv run python -m donnees assurer martine moka_pot --tiers d8`
  ou `uv run python -m donnees assurer synthetic-cluster s03_croisement`, puis soumettre le calcul.
- Modal : `modal_vitesse.py` ne lit que des extraits dérivés (`derived/extraits/`), pas les données publiées. Rien
  ne change pour lui.

Le paquet `donnees` est pris dans `../donnees`, à la racine du dépôt (`pyproject.toml`), depuis la fusion de `main`
du 2026-12-14. `uv sync` l'installe en mode éditable.

Les commandes de chaque étape sont dans `mesures-par-point.md`. Les sorties vont dans `runs/`, qui n'est pas
versionné. Le bilan de la revue (E015 à E017) se régénère avec `uv run python -m matseg.bilan`, dans
`runs/E015_bilan/`.

Pour savoir quelle méthode fait quoi, lire d'abord le [catalogue](catalogue-des-methodes.md) et le
[tableau de bord](tableau-de-bord.md). Pour comparer toutes les méthodes sur le banc rendu au cluster (E026), la racine des données posée :
`uv run python -m matseg.banc_cluster <scènes>` puis `uv run python -m matseg.banc_cluster --bilan`. Les tables du
banc sont gardées sous `derived/mesures/synthetic-cluster/` (0,7 Go par scène). E027 sur un objet réel :
`uv run python -m matseg.lobes moka_pot_d8`. Détails dans les fiches E026 à E028.

Pour le banc Blender, suivre les commandes PowerShell des fiches E024 et E025 du [suivi](TRACKER.md).
E024 produit `runs/E024/comparaison.csv` et `runs/E024/comparaison.png`. E025 mesure l'effet du bruit
sur les normales dans `runs/E025/comparaison.csv`.

## Conventions de ce dossier

- Les chemins sont donnés depuis ce dossier, et les commandes se lancent depuis ce dossier.
- Font exception `PROJET.md`, `AGENTS.md` et les chemins qui commencent par `docs/` : ils partent de la racine du
  dépôt. `docs/martine.md` est donc la doc commune sur les données.
- Cette branche ne modifie rien hors de ce dossier (règles dans `AGENTS.md`).
