# Segmenter sans fournir le nombre de matériaux

Résultats du 2026-12-14. E054 à E056 sur la branche `exp/E054-E056-segmentation-ouverte`.
[Commandes et historique](TRACKER.md). Les mesures locales utilisent le modèle CPU.
Les Transformers de Vulcan restent à entraîner. JEPA est réservé à une expérience ultérieure.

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

## Résultats mesurés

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
rugosité variable et bol, restent à tester. Ces chiffres ne se comparent pas directement aux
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

## Utilisation locale dans le dossier de la méthode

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
Les objets de `synthetic_cluster` et les photos MARTINE servent à évaluer E056 après entraînement.
Ils ne sont lus ni pour apprendre ni pour choisir le meilleur checkpoint de E055.

Le script [SLURM](outils/entrainer_e055.slurm) demande une L40S, 6 CPU et 48 Go de RAM.
Le plafond de 48 heures est choisi pour cet essai. Le relevé du groupe dans [la documentation
du cluster](../docs/cluster.md) mentionne des créneaux jusqu'à sept jours. La durée réelle
et le solde de l'allocation n'ont pas été mesurés.

| Taille | Paramètres | Architecture | Lot de paires | Taux initial cible |
|---|---:|---|---:|---:|
| moyen | 14 255 621 | 8 blocs, largeur 384 | 256 | 0,00015 |
| grand | 85 173 509 | 12 blocs, largeur 768 | 128 | 0,00008 |

Commencer par moyen. Le grand devient utile si la généralisation sur les familles réservées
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
  sur CPU. Les performances GPU, la reprise sur Vulcan et les résultats des grands modèles
  ne sont pas encore vérifiés.
