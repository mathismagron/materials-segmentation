# Quelle expérience permettrait de conclure sur les matériaux ?

Revue du 2026-12-15. **Garder E066 comme candidate multivue. Réserver deux nouveaux
objets, `plate` et `straw_hat`. Garder la chaussure comme cas difficile de développement.**
Le premier travail est de vérifier que la méthode sépare deux finitions de même couleur
sans découper une finition repeinte, y compris quand elle utilise ses nouvelles divisions.
Je ne recommande ni un nouveau grand entraînement ni un réglage du vote sur la cafetière à ce stade.

## Ce que les résultats permettent de défendre

Le [socle](../PROJET.md) demande d'ignorer la couleur diffuse, de garder la couleur du reflet
métallique et le relief fin, d'estimer le nombre de groupes K et d'étiqueter toute la surface.
La chaîne par défaut E016 reste expérimentale. Le projet sait produire une partition 3D
à K libre. La découverte des matières sur une seule vue, la généralisation à des objets
inédits et le transfert à un deuxième dispositif réel restent à démontrer.

### Ce que change la prise en compte du laiton

La [décision Q19 de la branche de méthode](https://github.com/mathismagron/materials-segmentation/commit/b939f28)
retient les trois matières. Au moment de cette revue, la branche locale d'E067 utilisait
encore `labels_2` par défaut dans `etape_c`. Depuis la réunion des historiques, `labels_3`
est le défaut. Les archives S28 contiennent les deux notations. Lire **`moka_laiton`**
pour les trois matières et garder `moka` comme diagnostic aluminium contre plastique.
Les chiffres ci-dessous portent sur les mêmes prédictions pour les deux notations.

| Cafetière, 3 matières | K prédit | mIoU | mIoU symétrique | ARI |
|---|---:|---:|---:|---:|
| E037, moyenne des trois lots après gel | 2 | 0,477 | 0,477 | 0,576 |
| E061, mêmes lots | 1, 2, 1 | 0,293 | 0,293 | 0,037 |
| E065, mêmes lots | 5, 9, 7 | 0,484 | 0,224 | 0,182 |
| **E066, mêmes lots** | **2, 2, 2** | **0,617** | **0,617** | **0,887** |
| E066, première réserve d'E065 | 5 | 0,536 | 0,322 | 0,305 |
| E037, même réserve | 2 | 0,472 | 0,472 | 0,563 |
| E066, 20 000 points | 2 | 0,613 | 0,613 | 0,883 |

Chaque lot contient 6 000 points. E066 atteint en moyenne **0,979, 0,873 et 0,000 d'IoU**
pour l'aluminium, le plastique et le laiton. La mIoU de **0,928** publiée sur deux matières
mesure la séparation des grandes zones. À deux groupes pour trois matières, la mIoU ne peut
dépasser 2/3 avec un appariement un à un. L'ARI reste élevé car les paires contenant du laiton
sont rares. À l'inverse, quand il y a trop de groupes, la mIoU classique pénalise peu les
fragments. La version symétrique divise la somme des IoU appariées par le plus grand des
deux nombres de groupes sur les points notés. Sur la première réserve, elle change le classement.

La première réserve d'E065 a motivé E066. La garder visible comme échec connu. Les trois lots
suivants étaient réservés avant notation, mais reprennent les mêmes photos et la même annotation.
Les 20 000 points incluent le développement. Aucun de ces résultats ne mesure la variabilité
entre objets. Enfin, la poignée noire et le métal diffèrent aussi par l'apparence et la forme.
Il manque un témoin couleur sur les mêmes points pour attribuer le succès à la réponse aux LED.

### La chaussure a trois limites distinctes

1. **Référence humaine.** Les [retouches des poses 8 et 26](../donnees/SNEAKERS.md) ont servi
   à produire la V4. Les accords de 98,87 % et 99,43 % sur ces vues ne mesurent donc pas un
   accord indépendant. Les 16 classes actives sont des hypothèses. Les marquages et deux
   parties de même trame demandent notamment de justifier la différence de réponse à la lumière.
   La [fiche d'annotation](../docs/annotation.md) signale aussi des parties colorées et
   4,63 % de pixels du masque sans face exploitable. Ce taux 2D ne mesure ni les erreurs
   d'annotation ni la part des points 3D mal classés.
2. **Limite de la méthode.** Dans les branches locale et large effectivement choisies,
   [chaque division](matseg/groupes_stables.py) exige au moins 3 % du nuage dans chaque enfant.
   [E066](matseg/confirmation.py) peut uniquement fusionner ensuite. À 20 000 points, il en
   faut 600. L'étiquette tissée (445), la feutrine (266) et trois marquages (25, 25, 17)
   sont trop petits pour être isolés exactement. Sur les trois lots à 6 000 points, 6, 5
   puis 5 classes sont sous le minimum de 180. Même problème pour le laiton de la cafetière,
   54 points sur 20 000, soit une IoU au mieux de 54/600 = 0,09 pour un groupe issu de ces
   divisions. Augmenter la densité à proportions constantes ne résout rien. Cette limite
   ne s'applique pas à une partition E061 conservée.
3. **Erreurs sur les grandes zones aussi.** Sur les trois lots, E065 et E066 donnent les
   mêmes partitions, 14, 16 et 16 groupes, mIoU moyenne de 0,145 et ARI de 0,195.
   Les IoU moyennes de la maille avant, de la mousse et de la gomme valent 0,214, 0,356 et
   0,322. L'accord entre densités vaut 0,351 d'ARI sur les points communs. Cette instabilité
   se mesure sans référence humaine. L'incertitude des labels ne suffit donc pas à expliquer
   les difficultés. Le nombre de groupes ne valide pas les frontières.

**Usage proposé.** Conserver la V4 intacte et le score complet en annexe. Deux personnes
choisissent indépendamment, sans V4 ni prédiction affichée, des zones intérieures de maille,
de mousse et de gomme sur des vues non utilisées pour les retouches. Inclure des zones
éloignées supposées identiques, des paires proches supposées différentes à couleur comparable
et des motifs imprimés. Autoriser « indécidable » pour l'annotation. Comparer les jugements
« même / différent » sur les mêmes paires, publier l'accord, les désaccords et la couverture.
Figer le sous-ensemble consensuel avant notation et mesurer séparément les fusions abusives
et les séparations abusives. Garder une prédiction partout. Un accord humain élevé mesure
la reproductibilité du jugement, sans certifier la composition physique.

## Valeur des expériences

Les [fiches](TRACKER.md#expériences) donnent les protocoles et les commandes. Les résultats
antérieurs à E048 sont regroupés par question. Les contrôles les plus récents sont détaillés
dans [E054 à E059](segmentation-ouverte.md), [E060 à E062](signatures-et-regroupement.md)
et [E063 à E067](stabilite-entre-vues.md).

| Essai | Jugement et conséquence |
|---|---|
| E001 à E006 | Historique du rendu. Sorties supprimées, à exclure des comparaisons actuelles. |
| E007 à E009 | Fondamentaux pour la calibration, les normales et l'écart de couverture entre une et 84 vues. |
| E010 à E014 | Bons tests des hypothèses physiques. Les mesures simulées proches du modèle surestiment le transfert. |
| E015, E016, E017 | Conserver le test hors famille et E016 comme référence. E017 apporte une vérification numérique et un gain de temps. |
| E018 à E021 | Les sphères établissent l'intérêt des pics. Les chimères et les briques révèlent les biais de position et de couverture. Garder E020 F comme comparaison historique. |
| E022 à E025 | Tests utiles de localisation et de sensibilité aux normales. E024 sur la petite tache a servi au développement. |
| E026 à E029 | Comparaison commune indispensable. Ne pas classer ensemble des chiffres obtenus à densités ou annotations différentes. E028 révèle la fragilité d'E027. |
| E030, E031 | Placebos instructifs pour les fausses divisions. L'échec sur la couleur écarte leur adoption directe. |
| E032 à E036 | Contrôles prioritaires. Une partition stable peut être uniforme ou suivre la géométrie. Garder la rotation des frontières et le bruit seul. |
| E037 à E041 | Garder E037 comme témoin physique. E038 localise les erreurs propagées, E039 isole le seuil, E040 et E041 montrent que K correct ne suffit pas. |
| E042 à E047 | Gains simulés fragiles. E045 exclut une correction des seuls points douteux dans son protocole binaire. E046 et E047 éliminent deux explications simples. Suspendre les réglages de contours. |
| [E048](https://github.com/mathismagron/materials-segmentation/commit/aab4d14) | Très utile pour choisir les perturbations. À rapport de rugosité 2, α = 0,15 et 20 points exposés par zone, la puissance hors famille passe de 0,93 à 0,62 quand l'erreur de normale passe de 1,5° à 5°. Zones connues, sphère simulée, seuil sur placebos. L'échec de cet observateur ne prouve aucune impossibilité générale. |
| E049 | Essentiel pour une vue. Exiger 30 mesures lointaines et une proche bloque le cas à 30 LED. |
| E050 | Bonne sonde négative. Deux finitions connues, forte sensibilité à la clarté. |
| E051 | Comparaison utile du point et du voisinage. Critère initial manqué. |
| E052 | Garder la correction des gains à vérifier. Sur GGX, 86,75 % contre 85,97 % à projection identique. Le gain spatial est modeste, 19,07 % de bascules sur les gris extrêmes. |
| E053 | Pilote préparé, aucun résultat GPU pour ce pilote. |
| E054 | Simulateur utile pour les interventions contrôlées. L'annulation du diffus idéal ne couvre pas les ombres et l'écrêtage réel. |
| E055 | Représentation réutilisable. Classer des paires ne résout ni K ni les frontières. Garder les poids moyens figés. |
| E056, b à e | Première partition ouverte crédible sur synthèse. Le cas inédit est très exposé. Sur la cafetière la séparation hybride vient d'E037. Aucun avantage général de taille établi. |
| E057 | Contrôle de reproductibilité des entrées. Sépare changement de notation et changement de prédiction. |
| E058 | Renotation indispensable. Les inventaires de matières de la chaussure restent à vérifier. |
| E059, b, c | Intervention convaincante sur la couverture. Le filtre à 5° échoue, celui à 1,5° perd des matières. La saturation explique une partie des pertes. Écarter ces filtres globaux. |
| E060, b | Bon diagnostic. Sur les briques simulées, 477 désaccords à centres gris fixes contre 100 en variant les centres seuls. Le prétraitement et le réseau restent confondus. |
| E061, b à d | Développement utile. Le bol et la sphère brillante expliquent le gain moyen du banc. Sur les dix autres scènes, léger recul. |
| E061e | Meilleure vérification du progrès à deux plastiques. ARI moyen de 0,771 à 0,937, mais seulement trois succès complets sur six contre un. |
| E062, b | Contre-épreuve déterminante. Sur les 40 essais croisés, mIoU de 0,749 à 0,742. Les vues restreintes coûtent bien plus que le changement de regroupement sur cet ellipsoïde. |
| E062c, d | Une classe sans appui sur 503 points et des similarités utiles avant regroupement. Mesurer les appuis par classe. Le classement de paires reste conditionnel aux zones observables. |
| E063 | Bon diagnostic de confusion. Sur la roche, les comptes seuls atteignent 0,938 de corrélation. Les deux moitiés servent à choisir l'axe. |
| E064, b | Exploration utile des échelles. Les seuils de cohésion et de diffusion ont vu les objets de développement. |
| E065 | Sélecteur intéressant, instable sur la cafetière. Les 12 rendus et 16 acquisitions de couleur conservent tous E061. Ils ne testent pas les nouvelles divisions. |
| E066 | Meilleure candidate sur les grandes zones de la cafetière. Fusion fragile sur la première réserve et sans effet sur la chaussure. |
| E067 | Contrôle indispensable, limité à E065 et une réserve. Sur la chaussure, mIoU de 0,147 contre 0,123 par position seule, ARI de 0,250 contre 0,126. Sur la cafetière à trois matières, permuter améliore même l'ARI de 0,305 à 0,441 en moyenne en changeant K. Répéter sur E066. |

## Plan proposé, dans l'ordre

### 1. Réserver les objets et les mesures avant de modifier la méthode

| Objet MARTINE | Rôle et condition de lecture |
|---|---|
| `rock`, sphères mate et brillante | Contrôles de développement. Exiger une classe par objet uniforme. Tester aussi la paire de sphères et les chimères pour déceler une méthode qui fusionne tout. |
| `moka_pot` | Développement. Trois matières en principal, IoU du laiton et du plastique séparées. Suivre la poignée et le bouton séparément pour vérifier le regroupement de zones disjointes. |
| **`plate` d8** | Nouveau contrôle négatif. Vérifier l'hypothèse d'une finition émaillée commune sur la face décorée visible. Le dessous reste à contrôler. Mesurer les fausses frontières le long des motifs et la part hors groupe dominant. |
| **`straw_hat` d8** | Nouveau contrôle positif, tressage et ruban. Revoir liserés, coutures et dessous. Le [brouillon](../donnees/donnees/surfaces.py) utilise la chromaticité du ruban. Le score seul ne démontrera donc pas une séparation indépendante de la couleur. |
| `sneakers` | Diagnostic du relief et de la stabilité selon le protocole ci-dessus. Aucun choix de seuil sur ses 16 classes. |
| `lego` | Témoin difficile sur le plastique opaque multicolore. Fixer le masque des éléments transparents avant notation, donner aussi le résultat sur l'objet complet et préciser l'hypothèse sur les transparents. |

Les [versions documentées](../docs/donnees-partagees.md) de l'assiette et du chapeau sont
des préannotations automatiques, passées en version 1 (`labels-v4`) le 2026-12-16 après
relecture par un seul membre du groupe, sans correction. Cela ne remplace pas la relecture
indépendante demandée ici. Les données de ces deux objets étaient absentes du cache local
examiné le 2026-12-15.
Les faire revoir indépendamment des prédictions, publier la version et les zones sans avis
avant tout score. Garder les sorties scellées jusqu'au gel des choix. Vérifier la notation
sur un exemple connu par objet. [Le script S28](matseg/explorer_s28.py) ne connaît que
quatre objets et [le lanceur réel](matseg/reel.py) peut supposer une seule matière en l'absence
de labels. Pour le chapeau, arrêter la notation si la référence manque.

### 2. Vérifier les divisions et les fusions avec les poids actuels

- **Test prioritaire de couleur.** Sur des formes simulées nouvelles, croiser une et deux
  matières avec gris uniforme, peintures A et B traversant la frontière et répétition A2
  à bruit seul changé. Inclure des objets concaves, des prises de vue limitées et des erreurs
  de normales. Garder aussi des scènes sans bruit. Simuler à nouveau l'écrêtage et les masques
  dépendant de l'intensité après recoloration. Ne changer ni la couleur spéculaire du métal
  ni les autres paramètres physiques lors du changement de diffus.
- Enregistrer pour chaque essai le choix E061, local ou large, les votes et la fusion effective.
  Publier tous les cas et les résultats par branche. Rejouer les branches forcées comme diagnostic.
  Si la sélection automatique ne les active jamais, leur validation reste ouverte.
  Reprendre le critère E061e sur chaque cas réservé, K exact, ARI matière et accords A/B,
  A/gris et A/A2 tous au moins égaux à 0,90. Rapporter le nombre de cas réussis et les échecs.
  Une classe uniforme doit rester entière. Un cas à deux matières doit aussi être séparé.
- **Stabilité.** Sur chaque objet de développement, croiser trois tirages de points et trois
  partages de poses, à 6 000 puis 20 000 points imbriqués. Conserver un noyau commun pour
  l'accord point à point. Comparer à points fixes puis à partage fixe. Calculer K, ARI sur
  le noyau, variation de la branche et marge des votes. Une autre répartition des mêmes poses
  mesure la sensibilité de la règle. Pour tester la reproductibilité entre acquisitions,
  prédire aussi séparément sur deux sous-ensembles de poses disjoints sans partager leurs signatures.
- Comparer E037, E061, E065 et E066 sur les mêmes tirages. Ajouter une classe unique,
  la couleur diffuse estimée seule, et la position ou les normales seules. Refaire E067
  avec et sans confirmation, en indiquant K. Un témoin recevant le K prédit reste un diagnostic.
  Conserver E016, la signature manuelle et la comparaison à SAMa prévue par le socle dans le
  bilan final, en distinguant les entrées à une vue des entrées multivues.

### 3. Choisir la prochaine modification d'après ces échecs

1. Si la peinture déclenche les divisions, mesurer séparément l'effet des normales, des ombres,
   du bruit proportionnel et de la saturation à signatures ou centres contrôlés. Corriger la
   première cause reproduite avant de rendre la division plus sensible.
2. Si les grands groupes sont fiables, tester sur synthèse des inclusions de 0,3 %, 1 %, 3 %
   et 10 %, avec et sans contraste de couleur, ainsi qu'une surface uniforme et une rugosité
   continue. Comparer le minimum de 3 % à une décision fondée sur le nombre de mesures
   exploitables et la répétition du contraste sur des poses séparées. Rejeter une variante qui
   gagne les petites zones au prix de subdivisions sur les témoins uniformes.
3. Pour le relief, fabriquer le croisement « motif imprimé / relief réel » à couleur comparable.
   Comparer point seul, voisinage en millimètres et témoin géométrique, à couverture et incidence
   comparables. Mesurer à part le palier une vue en partant d'E052, avec K inconnu pour un score
   de segmentation. N'utiliser la chaussure qu'après ce test de mécanisme.

### 4. Figer puis examiner les nouveaux objets une fois

Fixer code, poids, graines, versions et règles d'évaluation. Écrire les prédictions avant de
lire les annotations. Publier par objet K, mIoU, mIoU symétrique, ARI, IoU et effectif par classe,
F-score des frontières avec tolérance en mm fixée avant le test, part de surface notée et
part sans appui. Distinguer points vus, points extrapolés et ensemble annoté, avec pondération
par aire ou tirage uniforme en aire. Donner l'étendue entre répétitions, sans traiter les points
ou les vues comme des objets indépendants.

Pour retenir E066 sur ces deux cas, demander une face émaillée intacte si son uniformité est
confirmée, et sur le chapeau un gain de mIoU symétrique et d'ARI face à E037 et E061 avec
séparation du ruban. Publier aussi la comparaison couleur. Si celle-ci suffit à expliquer
le résultat, la preuve d'un apport propre des LED reste ouverte. Si la référence est douteuse,
limiter la conclusion aux zones d'accord et garder le reste en qualitatif.

Même en cas de succès, il manquera un cas réel à deux finitions proches en couleur et une
acquisition sur un second dispositif calibré pour P8. Choisir ce prochain objet avant tout
calcul selon la visibilité, les finitions et la possibilité d'une annotation indépendante.
Si les deux nouveaux objets servent ensuite au réglage, les reclasser en développement.

## Traçabilité de la revue

Lecture des branches `91f1881` et `86e4452`, du socle et des fichiers de référence locaux
version 1. E048 est lu dans sa fiche et son code, sans rejeu. Aucun nouvel entraînement.
Pour E066, vérification des 44 000 indices distincts par objet annoté hors développement
imbriqué, de la correspondance des coordonnées avec les tables et des annotations par plus
proche voisin comme dans [sources.py](matseg/sources.py). Recalcul de la table de contingence,
appariement hongrois sur les IoU et ARI pour E061, E037, E065 et E066 sur les six tirages.
Les scores concordent avec les bilans. Vérification des choix dans les JSON et de l'identité
des partitions E061 et E066 dans les 28 archives du banc et du contrôle de couleur.
Les commandes de production sont celles des fiches E063 à E067. Pour relire les principaux
chiffres sans régénérer les données, depuis ce dossier avec les archives locales :

```python
import json
from pathlib import Path
import numpy as np

racine = Path("runs/E066")
lots = [json.loads((racine / f"lot{i}/bilan.json").read_text()) for i in (1, 2, 3)]
for objet in ("moka_laiton", "moka", "sneakers"):
    for methode in ("pics", "e061", "e065", "e066"):
        lignes = [lot[objet][methode] for lot in lots]
        print(objet, methode, [r["k"] for r in lignes])
        for cle in ("miou", "miou_sym", "ari", "iou"):
            print(cle, np.mean([r[cle] for r in lignes], axis=0))
```
