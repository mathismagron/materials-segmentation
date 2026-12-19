# Encodeur spatial à une vue et pilote Vulcan

Bilan du 2026-12-14. Les chiffres ci-dessous viennent des exécutions stabilisées de E051 et E052.
Les [fiches](TRACKER.md) conservent aussi les premiers calculs et les critères fixés avant les essais.

**E052 justifie un pilote GPU limité.** Le résultat principal est la correction des gains des LED
et le retrait du diffus. Le voisinage apporte un petit gain global mais pénalise les îlots.
La méthode reste expérimentale et hors de la chaîne de segmentation.

## Ce qui a été entraîné

On cherche à reconnaître la finition du centre parmi deux plastiques connus, de paramètres
α = 0,07 et 0,30, F0 = 0,04. Le simulateur tire des surfaces courbes, des positions de caméra et
16 à 36 LED proches. Il génère du RVB linéaire, des normales perturbées avec une composante commune,
du bruit noir, un plafond de saturation et des mesures manquantes. La couleur varie par zone ou
par point, indépendamment de la finition. Une partie des zones a une frontière ou un îlot central.

1. E052 estime un gain relatif par LED sur les voisinages d'une même pose. Pour un reflet blanc,
   l'écart entre les canaux le plus clair et le plus sombre annule le reflet avant saturation.
   On ajuste cette différence par un diffus à normale libre, puis on prend le rapport médian
   observation / prédiction par LED, sur quatre itérations. Si trop peu de points sont colorés,
   on utilise l'intensité moyenne loin du reflet. Aucun gain vrai fourni à la prédiction.
2. On projette les mesures hors de l'espace des trois composantes des directions lumineuses.
   La projection retire un diffus de Lambert même quand la normale est imparfaite, sous éclairage
   bien calibré, sans ombre manquée ni saturation. Double précision pour le calcul de la projection.
3. Quatorze caractéristiques par point comprennent énergie et forme du résidu, exposition et
   comparaison à deux lobes GGX. Un réseau partagé fournit une signature de 24 composantes.
   Deux têtes prédisent la finition du même centre. La première voit le centre seul. La seconde
   ajoute deux moyennes gaussiennes à 2 et 6 mm pondérées par l'accord des normales sur le centre
   et ses douze voisins visibles les plus proches. Ces échelles sont à vérifier à d'autres densités.
4. Les deux têtes partagent la supervision binaire. Les deux variantes voient les deux colorations
   pendant l'entraînement. La variante p2 ajoute deux fois le carré de l'écart de probabilité entre
   colorations. p0 enlève seulement cette pénalité. Trois graines de 600 pas par variante, 48 zones par pas.

Le réseau dépend encore des deux hypothèses physiques. Il ne sait ni découvrir un nouveau matériau,
ni estimer K. La projection en niveaux de gris ne convient pas à la couleur spéculaire des métaux.

## Évaluation

MARTINE fournit uniquement géométrie, directions, visibilité et exclusions des LED. Les intensités,
les finitions et les frontières sont simulées, sans entraînement sur les images de `synthetic-cluster`.
Chaque centre est présenté sous les deux finitions. Moyennes à poids égal entre lego, moka_pot et rock,
puis entre les trois graines. L'exposition demande une mesure à 10° ou moins du demi-vecteur par rapport
à la normale. Chaque centre retenu a au moins six mesures utilisables.

E051 tire des gains indépendants entre zones. Le réseau spatial p2 atteint 66,13 % sur GGX, dont
62,53 % hors exposition contre 62,86 % pour la référence. Les bascules à la recoloration passent
de 13,83 % sans pénalité à 9,34 %, au-dessus des 7,15 % de la référence. Premier critère non tenu.

E052 tire une erreur multiplicative commune par LED sur la pose, d'écart-type 3 %. En entraînement
on simule directement un écart-type résiduel entre 0,1 et 0,9 %. En évaluation on recalcule les gains
sur les mesures, indépendamment pour chaque variante. Les poses et les tirages changent entre E051
et E052. Pour isoler la correction, comparer les lignes avec et sans correction de E052.

### E052, exactitude équilibrée en %

| Méthode | GGX | GGX hors cône | Beckmann | Beckmann hors cône |
|---|---:|---:|---:|---:|
| Physique de E050 sans correction des gains | 65,64 | 63,15 | 67,01 | 64,42 |
| Même physique avec correction | 69,84 | 67,68 | 68,27 | 65,76 |
| Vote local sur cette physique | 66,84 | 64,85 | 65,38 | 62,97 |
| Physique avec la même projection que le réseau | 85,97 | 85,33 | 74,89 | 73,20 |
| Réseau au point p2 | 86,33 | 85,01 | 75,92 | 73,48 |
| Réseau spatial p2 | **86,75** | **85,48** | **76,46** | **74,11** |
| Réseau spatial p2 sans correction à l'inférence | 63,79 | 61,62 | 67,34 | 65,21 |
| Réseau spatial p0 | 86,79 | 85,51 | 76,22 | 73,85 |

5 698 centres retenus sur 6 048, dont 5 177 hors cône. Les 350 autres ne sont pas notés.
Les centres peuvent partager des points, les observations ne sont donc pas indépendantes.
Les trois graines gagnent chacune en moyenne globale face à leur tête au point, dans les deux familles.
Le gain moyen sur GGX n'est que de 0,42 point. Aucun test de significativité ni second banc physique.

Sur GGX, le contexte passe de 86,30 à 88,24 % sur les 3 478 zones homogènes, de 86,62 à 85,61 %
sur les 1 866 zones de frontière et de 85,06 à 78,06 % sur les 354 îlots. Une moyenne locale peut effacer
un détail. Prochaine piste, apprendre quand conserver la prédiction centrale, avec la taille de l'îlot
et la distance à la frontière comme strates d'évaluation.

### E052, sensibilité de la tête spatiale p2

| Intervention | Décisions modifiées | Exactitude avant | Après recoloration |
|---|---:|---:|---:|
| GGX, albédo a remplacé par 0,9 − a, canal par canal | 6,13 % | 86,75 % | 87,31 % |
| Beckmann, même échange | 6,68 % | 76,46 % | 76,68 % |
| GGX, nouvelle peinture RVB indépendante par point | 4,45 % | 85,70 % | 85,55 % |
| GGX, gris 0,05 vers gris 0,85 | 19,07 % | 85,74 % | 78,98 % |

À albédo fixé, un second bruit noir seul fait basculer 9,08 % des décisions GGX et 9,75 % des décisions
Beckmann. Les bascules de la référence E050 corrigée au changement d'albédo sont de 9,82 et 7,75 %.
Avec le témoin plus exigeant à projection identique, elles sont de 6,32 et 6,52 %. Le réseau ne gagne
donc pas systématiquement contre ce témoin. La pénalité n'apporte pas de bénéfice net après correction.
La comparaison au bruit ne prouve pas l'invariance et les gris extrêmes la contredisent.

Le biais de simulation le plus important est le reflet blanc. Une LED dont les canaux sont mal calibrés,
un métal, des réflexions indirectes ou un pixel saturé peuvent invalider la correction. Les zones d'une
pose sont simulées séparément. Deux voisinages qui se chevauchent peuvent donner des matières différentes
au même point. Il s'agit d'une expérience locale, sans carte cohérente de l'objet. Vérifier la correction
sur les sphères réelles et sur les rendus couleur croisée avant une campagne.

## Reproduction CPU

Depuis le dossier de la méthode avec Python 3.13, les dépendances du projet et `MATERIALS_SEG_DATA` défini
pour l'évaluation. Les deux premières commandes rejouent E051, les deux suivantes E052.

```bash
python -m matseg.entrainer_local --sortie runs/E051/stable
python -m matseg.evaluer_local --dossier runs/E051/stable
python -m matseg.entrainer_local --corrige --sortie runs/E052/stable
python -m matseg.evaluer_local --corrige --dossier runs/E052/stable
```

Chaque dossier reçoit les poids, paramètres et pertes des six entraînements, puis `bilan.json`.
Dans le bilan, `metriques` donne l'ordre des valeurs, `moyennes` les scores et `details` les effectifs
et résultats par objet et graine. Les valeurs sont des fractions. Les premiers calculs restent un
niveau plus haut, avant stabilisation numérique.

## Pilote Vulcan E053

Le paquet autonome contient le simulateur, l'encodeur, l'entraînement, le contrôle du pilote et
le script SLURM. Aucune photo, table ou clé à transférer. Le pilote génère ses données sur le GPU.
Une seule L40S, 4 CPU, 32 Go et 30 minutes maximum. Trois graines avec et sans pénalité,
1 500 pas par modèle, lots de 256. Les sorties se trouvent dans `runs/E053/<identifiant du job>`.
Le script refuse l'absence de CUDA, compare les sorties et gradients CPU/GPU, puis relit les six
modèles et mesure le débit et la mémoire. L'essai CPU réduit vérifie le parcours logiciel uniquement.

Sur le nœud de connexion, dans un répertoire de travail sur scratch où l'archive a été déposée,
vérifier les roues hors ligne avant soumission. Le pilote isolé n'importe que PyTorch et la bibliothèque
standard. Il accepte PyTorch 2.14.1 à moins de 2.16 pour tenir compte du relevé de Vulcan.
La machine de développement utilise 2.15 CPU. La version 2.14.1 et CUDA restent à vérifier sur place.
L'environnement complet du projet garde ses propres contraintes.

L'archive n'est pas versionnée. Pour la construire, depuis le dossier de la méthode, puis la déposer
sur scratch :

```bash
tar -czf pilote-e053.tar.gz --transform 's,^,pilote-e053/,' matseg/__init__.py matseg/simulation_locale.py \
  matseg/encodeur_local.py matseg/entrainer_local.py matseg/pilote_local.py outils/pilote_e053.slurm
```

```bash
tar -xzf pilote-e053.tar.gz
cd pilote-e053
module load python/3.13
avail_wheels torch
sbatch --test-only outils/pilote_e053.slurm
```

La commande de soumission réelle est `sbatch outils/pilote_e053.slurm` depuis ce même dossier.
Aucune soumission ne fait partie de la préparation. Après rapatriement du dossier de résultats
dans la méthode, évaluer sur les poses 3, 7, …, 83 réservées au pilote et comparer au modèle E052
sur ces mêmes poses. Remplacer la variable par le numéro de tâche.

```bash
python -m matseg.evaluer_local --corrige --reserve --dossier "runs/E053/$SLURM_JOB_ID"
python -m matseg.evaluer_local --corrige --reserve --dossier runs/E052/stable
```

Les résultats de ce contrôle iront dans `bilan_reserve.json`. Ces poses sont nouvelles pour E051
et E052, mais les objets et le dispositif restent les mêmes.
