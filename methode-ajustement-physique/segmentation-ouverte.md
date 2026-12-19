# Segmenter sans fournir le nombre de matériaux

Résultats du 2026-12-14 et [contrôles du 2026-12-15](#couverture-du-reflet-e059).
E054 à E056 sur la branche `exp/E054-E056-segmentation-ouverte`.
[Commandes et historique](TRACKER.md). Le petit réseau sert de référence au Transformer
moyen entraîné sur Vulcan. JEPA est réservé à une expérience ultérieure.

## Ce que l'on peut faire

Passer une table de mesures d'un objet inconnu au réseau, puis partitionner la surface en groupes
anonymes. Le code donne une étiquette à chaque point échantillonné. Il ne prend aucun paramètre K,
aucune liste de matières, aucun clic ni carte préexistante de réflectance. Le code de prédiction
n'ouvre ni les fichiers d'étiquettes ni les indices de faces. Les deux hypothèses fixes de E050 à
E052 ont disparu. Le contexte spatial intervient après le calcul des signatures.

Le point faible actuel est le transfert aux photos. Sur la cafetière, le réseau seul trouve un groupe.
L'option de contrôle physique retrouve deux groupes grâce à E037. La soupape métallique supplémentaire
n'est pas identifiée. L'annotation de développement l'exclut de la notation.

## E054 et E055. Des observations à la signature

- [Simulateur](matseg/materiaux_continus.py). Tirage continu de α entre 0,014 et 0,75 en échelle
  logarithmique. Diélectriques de F0 entre 0,018 et 0,083, et 30 % de conducteurs à reflet RVB.
  L'albédo diffus est indépendant du matériau. Les métaux n'ont pas de diffus. GGX avec Fresnel,
  normales perturbées, variation locale de α, bruit, gains par LED, exclusions et saturation.
  Les directions sont exprimées dans le repère local. Les tirages de l'entraînement représentent
  des directions de rayons, sans lancer de rayons sur un maillage ni interréflexions.
- Le réseau reçoit douze bandes d'angle entre normale et demi-vecteur. Le diffus est ajusté
  séparément par pose et canal sur les mesures au-delà de 22° si elles sont assez nombreuses.
  Chaque bande contient dix statistiques des résidus RVB, de l'énergie, du maximum et de la
  couverture. Cette réduction conserve la couleur de l'excès spéculaire et perd l'azimut.
  La correction de gain de E052, fondée sur un reflet blanc, n'est pas appliquée aux métaux
  ni intégrée à cette nouvelle chaîne. La sortie reste sensible aux erreurs de calibration.
- [Apprentissage métrique](matseg/metrique.py). Deux acquisitions indépendantes de chaque matière,
  avec des géométries, peintures et défauts différents. Les cosinus de similarité doivent approcher
  un noyau gaussien calculé dans l'espace des paramètres continus. Une pénalité rapproche les
  deux observations. Une tête auxiliaire régresse cinq coordonnées physiques. Ces cibles servent
  uniquement à l'entraînement. La signature unitaire comporte 128 valeurs.
- [Entraînement](matseg/apprendre.py). Référence locale de 86 405 paramètres, 1 800 pas de 96 paires,
  3 à 10 vues et 16 à 36 LED. Apprentissage en 30,3 s sur ce CPU hors initialisation. La meilleure
  marge de validation entre paires positives et négatives désigne le fichier de poids.
  Sur 1 024 matières indépendantes du jeu de validation, le bon partenaire est plus proche qu'un
  partenaire aléatoire dans 93,75 % des cas GGX et 88,67 % des cas Beckmann, sans entraînement sur
  Beckmann. Cette mesure compare des distances et ne note pas une segmentation.

## E056. Décider du nombre de groupes

[Prédiction](matseg/partition_ouverte.py). Les points ayant une mesure à moins de 5° ou quatre
à moins de 10° servent d'appui. Si moins de cinq points sont exposés, le code utilise les points
observés. Douze voisins en 3D, pondérés par distance et accord des normales, stabilisent chaque
signature. Les points sans appui direct reçoivent aussi une étiquette, par interpolation.

Le nombre de modes denses dans l'espace des signatures détermine K. Jusqu'à 4 000 points servent
à chercher ces modes. Un mode a besoin d'au moins quatre appuis et de 1,5 % du sous-échantillon
à similarité ≥ 0,90. Un seuil de cosinus de 0,72 écarte les doublons et fusionne les centres proches.
Les régions éloignées peuvent appartenir à un même groupe. Ces seuils sont des choix expérimentaux.
Ils peuvent fusionner des matières proches, éliminer un petit îlot ou créer un groupe supplémentaire.
Un objet sans mesure exploitable reçoit conventionnellement un groupe et une marge nulle.
La marge enregistrée porte sur les signatures, même si la variante hybride retient le résultat de E037.

## Référence avec le petit réseau

Dix scènes Blender utilisées antérieurement par le projet, jamais pour entraîner le réseau.
6 000 points par scène, 84 poses disponibles. Le [module de notation](matseg/noter_ouverte.py)
lit les références après l'export, optimise la correspondance par appariement hongrois et donne
une IoU nulle à une matière sans prédiction. L'ARI et le nombre trouvé complètent la mIoU,
qui ne pénalise pas directement chaque groupe supplémentaire.

| Scène | Groupes trouvés / attendus | mIoU | ARI |
|---|---:|---:|---:|
| Deux sphères seules, facettes et roche, 4 scènes | 1 / 1 chacune | 1,000 | 1,000 |
| Sphère coupée | 2 / 2 | 0,719 | 0,462 |
| Tache de 3 % | 2 / 2 | 0,914 | 0,901 |
| Tache de 10 % | 2 / 2 | 0,894 | 0,858 |
| Bande fine | 2 / 2 | 0,726 | 0,619 |
| Croisement couleur et matière | 3 / 3 | 0,951 | 0,927 |
| Cinq finitions | 6 / 5 | 0,617 | 0,534 |

Nombre correct sur 9/10, soit 5/6 sur les scènes multimatériaux. Moyenne de 0,882 de mIoU
sur dix scènes, 0,803 sur les six multimatériaux contre 0,305 en affectant tout à un groupe.
L'ARI moyen est de 0,830 et 0,717 respectivement. La bande a une IoU minoritaire de 0,466.
Le contrôle E037 ne modifie aucune des dix partitions. Les deux scènes absentes localement,
rugosité variable et bol, ont été testées ensuite en E059 (voir la section « Couverture du
reflet, E059 »). Ces chiffres ne se comparent pas directement aux
moyennes historiques sur douze scènes.

**Objet inédit E056c.** [Ellipsoïde simulé](matseg/objet_inedit.py) de 6 000 points,
48 poses et 20 LED communes aux points d'une pose. Cinq bandes pour quatre finitions dont un
conducteur. Les deux extrémités ont la même matière. La peinture traverse les bandes.
Quatre groupes retrouvés dans les deux colorations, mIoU 0,989 puis 0,988, ARI entre
partitions 0,995. Géométrie convexe simple, 5 597 points exposés et fonction de rendu
de la même famille que l'entraînement. Les cylindres du contrôle initial, de une à cinq
matières, tirent leurs angles indépendamment par point. Ils sont encore plus favorables.

**Photos MARTINE.** Un seul groupe sur rock et lego, pour lequel seules les parties opaques
sont notées. Le résultat ne démontre pas à lui seul la qualité du réseau. Sur moka_pot à
6 000 points, la mIoU passe de 0,439 à 0,706 grâce au contrôle de pics. À 20 000 points, E037
est de nouveau retenue et atteint 0,839 sur les 19 296 points annotés. Ce contrôle a été proposé
après lecture de l'échec sur cette même cafetière. Vérifier sur un nouvel objet réel annoté.

## Transformer moyen entraîné sur Vulcan

Le journal contient 200 bilans pour 100 000 pas, soit 4 334 s de calcul rapportées par
le programme et 5 907 paires par seconde en moyenne. La validation GGX fixe retient le
pas 89 000 avec une marge de 0,6910 contre 0,6892 au dernier pas. La similarité sous
changement de couleur au pas retenu vaut 0,9764. Le choix du checkpoint précède E056.

Sur le contrôle indépendant de 1 024 paires par famille, la bonne paire est mieux classée
dans 96,88 % des cas en GGX et 92,09 % en Beckmann. Avec le petit modèle, les scores
étaient de 93,75 % et 88,67 %. Ces comparaisons portent sur des points de surface simulés.

Même tirage de points et mêmes seuils que pour le petit modèle, signatures sans contrôle E037.
Les moyennes donnent le même poids à chaque scène.

| Scène Blender | K trouvé / attendu | mIoU du petit réseau | mIoU du moyen | ARI du moyen |
|---|---:|---:|---:|---:|
| Sphère brillante | 2 / 1 | 1,000 | 0,622 | 0,000 |
| Sphère mate, facettes et roche, chacune | 1 / 1 | 1,000 | 1,000 | 1,000 |
| Sphère coupée | 2 / 2 | 0,719 | 0,716 | 0,457 |
| Tache de 3 % | 2 / 2 | 0,914 | 0,910 | 0,896 |
| Tache de 10 % | 2 / 2 | 0,894 | 0,896 | 0,861 |
| Bande fine | 2 / 2 | 0,726 | 0,732 | 0,631 |
| Croisement couleur et matière | 3 / 3 | 0,951 | 0,953 | 0,931 |
| Cinq finitions | 5 / 5 | 0,617 | 0,729 | 0,666 |
| Six scènes multimatériaux | 6 comptes exacts sur 6 | 0,803 | 0,823 | 0,740 |
| Dix scènes | 9 comptes exacts sur 10 | 0,882 | 0,856 | 0,744 |

Le contrôle E037 laisse les dix prédictions Blender identiques. Le gain sur les six scènes
multimatériaux provient surtout des cinq finitions. Sur les cinq autres, la mIoU moyenne
passe de 0,8407 à 0,8414. Sur la sphère
brillante uniforme, le premier groupe contient 2 258 points exposés sur 2 271 et le second
498 sur 3 729. Tester l'effet de la couverture angulaire sur les signatures et le regroupement
avant d'attribuer cette séparation au modèle de réflectance. Capacité et budget d'apprentissage
ont changé ensemble entre les deux réseaux.

**Diagnostic après prédiction sur MARTINE.** À 6 000 points, les signatures seules produisent
un groupe. Parmi les points annotés et exposés de la cafetière, on compte 2 738 points de métal
et 331 de plastique. Les similarités cosinus moyennes des signatures brutes sont de 0,675 entre
points de métal, 0,754 entre points de plastique et 0,523 entre matériaux. Sur tous les points
annotés, ces trois chiffres passent à 0,640, 0,522 et 0,534. Les moyennes portent sur toutes les
paires distinctes de chaque type. La couverture angulaire mérite un contrôle spécifique. Ces
moyennes ne suffisent pas à établir qu'un seuil unique séparerait les deux matières.
À 20 000 points, les signatures seules donnent encore un groupe, avec des similarités
respectives de 0,670, 0,755 et 0,522 sur les points annotés exposés.

| Cafetière MARTINE | Points notés | mIoU moyen seul | mIoU avec E037 | ARI avec E037 |
|---|---:|---:|---:|---:|
| 6 000 points | 5 795 | 0,439 | 0,706 | 0,571 |
| 20 000 points | 19 296 | 0,439 | 0,839 | 0,780 |

E037 remplace la prédiction homogène et retrouve exactement les étiquettes de la variante
hybride précédente aux deux densités. Ce résultat mesure l'apport du contrôle physique sur
un objet de développement. La référence géométrique approximative exclut la soupape.

## Couverture du reflet, E059

Le 2026-12-15, les deux scènes manquantes ont complété le banc de douze objets individuels.
Le Transformer moyen conserve les poids E055 du pas 89 000. Le nombre de groupes reste inconnu
en entrée. Les [fiches E059 à E059c](TRACKER.md#expériences) donnent les commandes et les versions.

### Déplacer la signature sans changer la surface

Sur chaque pose retenue, on retire les observations dont le demi-vecteur fait au plus 5° avec la
normale. Le témoin en retire autant entre 5° et 22° sur les mêmes points et les mêmes poses.
On laisse intacte toute pose ayant moins de cinq observations au-delà de 22° ou trop peu de
témoins. L'estimation du diffus est donc identique. La distance vaut un moins le cosinus entre
la signature avant et après le retrait.

| Sphère | Points modifiés | Mesures retirées | Distance moyenne à 5° | Distance témoin | Médiane à 5° |
|---|---:|---:|---:|---:|---:|
| Brillante | 2 690 | 22 477 | 0,7261 | 0,000970 | 0,8814 |
| Mate | 2 697 | 23 443 | 0,0292 | 0,000010 | 0,00012 |

Sur la sphère brillante, 2 524 des 2 690 signatures modifiées se rapprochent du profil moyen
des 66 appuis dépourvus de mesure à 5°. Le gain moyen de similarité vaut 0,372 contre −0,001
pour le témoin. Ces 66 points sont distincts des points modifiés. Ils appartiennent surtout au
second groupe (56 sur 66). Ce groupe reçoit aussi 3 231 des 3 244 points sans appui direct.
La perte des mesures proches change donc fortement la signature. L'expérience ne sépare pas
l'effet du contenu photométrique de celui des compteurs transmis au réseau.

### Quels points peuvent proposer un groupe ?

Les variantes filtrent les candidats à la découverte des centres. Les signatures, les voisins et
les règles de vote restent les mêmes. Les scores sont des moyennes par scène. La première bande
à 1,5° a été choisie après examen de la sphère. Les douze scènes servent au développement.

| Candidats | K exact | mIoU | ARI | Sphère brillante | Bande de 3 mm | Cinq finitions | Bol |
|---|---:|---:|---:|---:|---:|---:|---:|
| E056, appuis initiaux | 10/12 | 0,8216 | 0,7037 | 0,622 | 0,732 | 0,729 | 0,302 |
| Au moins une mesure à 5° | 10/12 | 0,8212 | 0,7036 | 0,622 | 0,732 | 0,728 | 0,298 |
| Au moins une mesure à 1,5° | 10/12 | 0,8009 | 0,7032 | 1,000 | 0,487 | 0,335 | 0,315 |
| À 1,5°, saturation admise pour la sélection | 10/12 | 0,8040 | 0,6506 | 0,626 | 0,487 | 0,728 | 0,333 |

Les quatre dernières colonnes donnent la mIoU de chaque scène. La rugosité variable reste un
groupe dans tous les cas. Sur le bol, la première bande donne deux groupes comme attendu mais
l'ARI vaut −0,003. Pour E056, seuls 223 points extérieurs sur 3 332 sont des appuis, contre
2 461 sur 2 668 à l'intérieur. L'origine exacte de l'erreur reste à déterminer.

- À 1,5°, les dix tirages témoins de même effectif gardent deux groupes sur la sphère,
  deux sur la bande et cinq sur les finitions. La sélection angulaire modifie ces trois comptes.
- Le masque de saturation écarte tous les candidats à 1,5° de l'acier et de l'or. Autoriser les
  points portant ce drapeau seul rétablit 280 et 316 candidats respectivement. Les cinq groupes
  reviennent. L'intensité saturée reste exclue des signatures. La sphère est de nouveau coupée.
- La bande fine passe de 5 à 18 candidats sur 1 476 en réadmettant la saturation. Le minimum
  de 1,5 % exige 23 voisins pour former un mode. Même parfaitement regroupés, les 18 points
  de la bande auraient donc besoin d'autres appuis. Sur les 2 790 appuis initiaux, la bande
  en avait 69 pour un minimum de 42.

Après calcul, `python -m matseg.planche_couverture` écrit `runs/E059/comparaison.png`.
Les couleurs des groupes sont appariées à la référence pour la lecture seulement.

### Contrôle de la couleur et transfert aux photos

Le contrôle E032 simule deux plastiques sur les géométries réelles, avec la même réalisation du
bruit et trois peintures. L'invariance demande un nombre constant et un ARI d'au moins 0,90
entre A et B et entre A et le gris. Le cas à une matière reste un groupe sur les deux formes
pour les trois variantes. Sur deux matières, les résultats diffèrent.

| Forme | Candidats | K pour A, B et gris | ARI A/B | ARI A/gris | ARI contre la matière, min à max |
|---|---|---:|---:|---:|---:|
| rock | E056 | 2 | 0,962 | 0,958 | 0,953 à 0,974 |
| rock | 5° | 2 | 0,962 | 0,958 | 0,953 à 0,974 |
| rock | 1,5° | 2 | 0,962 | 0,958 | 0,953 à 0,972 |
| lego | E056 | 3 | 0,839 | 0,845 | 0,789 à 0,801 |
| lego | 5° | 3 | 0,836 | 0,849 | 0,792 à 0,810 |
| lego | 1,5° | 2 | 0,777 | 0,820 | 0,786 à 0,884 |

Sur la cafetière, les archives E056e sont renotées avec les labels relus version 1 (Q19).
La colonne géométrique rappelle les anciens résultats. Toutes les valeurs sont des mIoU.

| Points | Variante | Sans le laiton | Avec le laiton | Géométrique |
|---|---|---:|---:|---:|
| 6 000 | E056 seul | 0,4432 | 0,2946 | 0,4393 |
| 6 000 | 5° | 0,3811 | 0,2536 | 0,3631 |
| 6 000 | 1,5° | 0,4232 | 0,2815 | 0,4040 |
| 6 000 | E056 avec E037 | 0,7174 | 0,4773 | 0,7062 |
| 20 000 | E056 seul | 0,4416 | 0,2936 | 0,4389 |
| 20 000 | 5° | 0,3823 | 0,2544 | 0,3630 |
| 20 000 | 1,5° | 0,3808 | 0,2590 | 0,3657 |
| 20 000 | E056 avec E037 | 0,8551 | 0,5691 | 0,8387 |

Le contrôle E037 fournit toute la séparation de la variante hybride sur cet objet. Les scores
sans laiton portent sur 5 983 et 19 946 points. Aucune variante évaluée ne sépare la soupape.
Une sélection angulaire stricte ne résout ni le transfert aux photos ni la sensibilité à
la peinture. Garder la référence E056 pour les comparaisons et E016 comme chaîne par défaut.

## Utilisation locale dans le dossier de la méthode

Depuis le 2026-12-15 (Q19), la notation et la planche utilisent par défaut les labels relus
de la cafetière en trois matières, laiton compris (`labels_3`). Pour la référence sans le
laiton, passer `--verite labels_2`. Le lanceur PowerShell garde `labels_2` par défaut, et
`-Verite labels_3` donne les trois matières. Pour retrouver
les chiffres historiques ci-dessus, passer `--verite geometrique` ou `-Verite geometrique`
au lanceur PowerShell. Le fichier de scores indique la référence retenue pour la cafetière.

Sous Windows, le [lanceur E056](outils/evaluer_e056.ps1) réunit les quatre commandes de
prédiction et leur notation. Utiliser l'environnement local `.venv`, définir `MATERIALS_SEG_DATA`
et placer le checkpoint dans `runs/E055/moyen-g55/meilleur.pt`. Le premier appel vérifie les
chemins et affiche les quatre sorties prévues. Le second lance le calcul.

```powershell
.\outils\evaluer_e056.ps1 -WhatIf
.\outils\evaluer_e056.ps1
```

Le script sélectionne toutes les tables `derived/mesures/synthetic-cluster/*_d8_6000`
et `derived/mesures/moka_pot_d8_50000` à 6 000 points, puis la cafetière seule à 20 000.
Chaque contrôle est évalué sans puis avec E037. Les dossiers `runs/E056/medium`,
`medium-hybride`, `medium-moka-20k` et `medium-moka-20k-hybride` contiennent les prédictions
et les fichiers `scores.json`. Le script refuse de remplacer un dossier existant. Utiliser
par exemple `-Prefixe runs/E056/autre-essai` pour une nouvelle série.

Les tables issues de `matseg.mesures` contiennent les mesures calibrées et les coordonnées
des points. Pour un objet au format MARTINE dans la racine `MATERIALS_SEG_DATA`,
remplacer le nom et le dossier dans cet exemple. Une table existante suffit pour la seconde commande.

```bash
python -m matseg.mesures --objet mon_objet --tier d8 --points 20000
python -m matseg.partition_ouverte "$MATERIALS_SEG_DATA/derived/mesures/mon_objet_d8_20000" --points 20000 --controle-pics --sortie runs/E056/nouveau
```

Sans `--controle-pics`, la chaîne utilise les seules signatures et leur contexte. Avec ce drapeau,
elle vérifie toute prédiction homogène par E037, sans utiliser le nom de l'objet. Le mode
`--poses` limite les vues, sans contrôle E037. L'évaluation ci-dessus est multivue.
Pour changer les poids, ajouter `--poids chemin/vers/meilleur.pt`. Le PLY contient les points
colorés par groupe. Le NPZ contient les indices, coordonnées, normales, signatures, effectifs
par bande, étiquettes, exposition, marge et origine de la prédiction. Aucun maillage dense n'est produit.

## Vulcan, entraînement avec reprise

**Aucun jeu de données à transférer.** Le Transformer démarre avec des poids aléatoires.
À chaque pas, E054 tire 256 finitions pour le modèle moyen. Chaque finition donne deux mesures
indépendantes d'un point, avec 3 à 10 vues et 16 à 36 LED par vue. Les 100 000 pas représentent
25,6 millions de paires, soit 51,2 millions de profils de points générés à la volée.
Les objets de `synthetic-cluster` et les photos MARTINE servent à évaluer E056 après entraînement.
Ils ne sont lus ni pour apprendre ni pour choisir le meilleur checkpoint de E055.

Le script [SLURM](outils/entrainer_e055.slurm) demande une L40S, 6 CPU et 48 Go de RAM.
Le plafond de 48 heures est choisi pour cet essai. Le relevé du groupe dans [la documentation
du cluster](../docs/cluster.md) mentionne des créneaux jusqu'à sept jours. Le temps de calcul
rapporté par Python exclut l'attente et la préparation de l'environnement.

| Taille | Paramètres | Architecture | Lot de paires | Taux initial cible |
|---|---:|---|---:|---:|
| moyen | 14 255 621 | 8 blocs, largeur 384 | 256 | 0,00015 |
| grand | 85 173 509 | 12 blocs, largeur 768 | 128 | 0,00008 |

Le grand devient utile si la généralisation sur les familles réservées
et les images stagne par manque de capacité. Vérifier d'abord que les douze bandes contiennent
assez d'information. Les tailles plus grandes ne résolvent pas le décalage entre le rendu et les photos.

### 1. Récupérer la branche une fois

Depuis le PC, utiliser `ssh mon_identifiant@vulcan.alliancecan.ca` avec son identifiant Alliance.
Sur le nœud de connexion, dans une nouvelle copie du dépôt pour garder le code stable pendant le calcul,
exécuter les commandes suivantes. En cas de dépôt privé, il faut un accès GitHub au dépôt.

```bash
git clone --single-branch --branch exp/E054-E056-segmentation-ouverte \
  https://github.com/mathismagron/materials-segmentation.git "$HOME/matseg-e055-code"
cd "$HOME/matseg-e055-code/methode-ajustement-physique"
git rev-parse HEAD
```

### 2. Vérifier la configuration

Vérifier que l'allocation `aip-hervete` est accessible et que les roues PyTorch pour Python 3.13
incluent une version de 2.14.1 à moins de 2.16. Le nœud de calcul installe hors ligne dans son
espace temporaire. [Le test SLURM](https://slurm.schedmd.com/sbatch.html#OPT_test-only)
vérifie la demande sans exécuter Python. Il ne valide donc ni CUDA ni les dépendances.

```bash
module load python/3.13
avail_wheels torch
sbatch --test-only outils/entrainer_e055.slurm moyen
```

### 3. Soumettre une fois et noter le numéro affiché

```bash
cd "$HOME/matseg-e055-code/methode-ajustement-physique"
sbatch outils/entrainer_e055.slurm moyen
squeue -u "$USER"
```

### 4. Suivre depuis SSH

Après reconnexion, revenir dans le même dossier. Remplacer 123456 par le numéro de la tâche.
Le log apparaît au démarrage. Pour quitter chaque affichage continu, faire Ctrl+C.
Fermer SSH laisse la tâche soumise à SLURM.

```bash
cd "$HOME/matseg-e055-code/methode-ajustement-physique"
job=123456
tail -F "e055-$job.log"
```

```bash
watch -n 15 python3 outils/suivi_e055.py moyen
```

Le [lecteur](outils/suivi_e055.py) fonctionne aussi sans `watch` pour un bilan ponctuel.
Il lit le journal, même après l'arrêt de la tâche. Le temps restant est une extrapolation
du débit moyen depuis la dernière reprise. Pour connaître l'état de la tâche, utiliser
`squeue -u "$USER"` et `sacct -j "$job" --format=JobID,State,Elapsed,ExitCode`.

| Mesure | Interprétation |
|---|---|
| `perte` | Perte du dernier lot d'apprentissage. Regarder la tendance sur plusieurs bilans. |
| `meme`, `autre` | Similarités moyennes entre deux mesures de la même finition et entre finitions tirées indépendamment. |
| `marge` | Différence entre les deux moyennes. Sa valeur maximale détermine `meilleur.pt`. |
| `ordre` | Fraction des cas où la bonne paire a une similarité supérieure à celle de la paire aléatoire. |
| `couleur` | Similarité sous changement d'albédo diffus de 0,08 à 0,82. Les métaux sans diffus sont inclus et tirent le score vers le haut. |

La validation réutilise 256 finitions fixes du même simulateur GGX avec une graine séparée.
Une forte similarité sous changement de couleur est peu informative si `autre` est également
proche de 1. La segmentation d'objets est évaluée séparément avec E056.

### 5. Reprendre après interruption

Vérifier que la tâche précédente ne tourne plus et ne figure plus dans la file. Un arrêt
après sauvegarde peut apparaître comme `COMPLETED` avant la fin des 100 000 pas.

```bash
cd "$HOME/matseg-e055-code/methode-ajustement-physique"
squeue -u "$USER"
python3 outils/suivi_e055.py moyen
ls -lh "$SCRATCH/matseg/E055/moyen-g55/"
```

S'il reste des pas, que `dernier.pt` existe et que la tâche n'est plus en file, relancer
`sbatch outils/entrainer_e055.slurm moyen`. Vérifier `Reprise au pas` dans le **nouveau** log.
Sans `dernier.pt`, une soumission démarre de zéro. Si le log signale une erreur, la corriger avant
de relancer. Conserver le même code et les mêmes options. Chaque taille utilise son dossier
`$SCRATCH/matseg/E055/<taille>-g55` et un verrou d'écriture. Sauvegarder les deux fichiers
`.pt`, le journal et les empreintes des sources hors de scratch avant purge.

Pour interrompre volontairement une tâche **pendant l'apprentissage**, après avoir vérifié son numéro
et vu la ligne des paramètres, utiliser [le signal SLURM](https://slurm.schedmd.com/scancel.html)
`scancel --signal=USR1 --batch "$job"`. Attendre `Arrêt après sauvegarde` dans le log.

### Fonctionnement des sauvegardes

- 100 000 pas, précision mixte BF16 sur GPU compatible, validation et checkpoint tous les 500 pas.
  La perte, le débit, la mémoire GPU, les similarités et la marge vont dans `journal.jsonl`.
- `dernier.pt` contient le modèle, AdamW, le pas, la configuration et la meilleure marge.
  `meilleur.pt` contient les poids retenus et leur configuration. Écriture par remplacement atomique.
  Le pas détermine la graine et le taux d'apprentissage. La validation utilise un autre tirage.
- Le script demande USR1 cinq minutes avant la limite et intercepte aussi TERM dans Python.
  Après le pas courant, il sauvegarde puis s'arrête. En cas d'arrêt brutal, reprise au dernier
  checkpoint complet. Une nouvelle soumission reprend automatiquement si le fichier existe.
  La remise en file dépend de SLURM. Il n'y a pas de boucle de soumission automatique.
- Sur CPU, un entraînement interrompu au pas 3 et repris jusqu'au pas 7 reproduit exactement
  poids et état AdamW. Même contrôle sur le moyen en FP32 avec 8 paires par pas, interruption
  après le premier pas sur trois. Les deux Transformers ont effectué un passage avant et arrière en BF16
  sur CPU. La reprise sur Vulcan et les résultats du modèle de 85,2 M de paramètres
  restent à vérifier.
