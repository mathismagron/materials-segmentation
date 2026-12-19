# Segmentation des matériaux par les reflets

**Note de transmission du 2026-12-14 · Méthode ajustement physique · Bilan jusqu’à E047**

## Priorité proposée au groupe

Comprendre pourquoi E042 se dégrade quand on passe de 6 000 à 20 000 points sur la même cafetière.
Sur les mêmes points annotés, la qualité de segmentation tombe de **0,7549 à 0,6462**.
On peut étudier cet écart avec les données existantes, avant de changer de modèle.

Gardons **E037 comme référence** et **E042 comme piste à améliorer**. E042 place mieux
certaines frontières en simulation et obtient le meilleur score du tableau sur la cafetière à 6 000 points.
À 20 000 points, E037 reste nettement devant. Aucune variante n’est validée pour remplacer E016,
la chaîne par défaut, elle-même encore expérimentale.

## Ce que les reflets apportent

Un plastique imprimé en deux couleurs doit recevoir une seule étiquette. Deux matériaux de même couleur doivent
pouvoir être séparés. On observe donc comment chaque point réagit quand la LED et la vue changent.
Deux points de même matériau peuvent avoir des couleurs différentes, mais le socle autorise l’albédo à toute étape
(P1, 2026-12-15). Les variantes E037 à E043 ne s’en servent pas, par choix de méthode.
La teinte du reflet d’un métal et le relief fin comptent.
Une variation de rugosité au sein d’une matière ne suffit pas à la scinder.

Le [socle du projet](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/PROJET.md#L20-L122) autorise les photos calibrées et le modèle 3D.
On estime le nombre de matériaux et on attribue une étiquette à chaque point, sans carte de réflectance externe.
Les résultats ci-dessous portent sur plusieurs vues. Le premier palier, segmenter les pixels d’une seule vue
éclairée successivement par plusieurs LED, reste à valider séparément. Le transfert à un autre dispositif
d’éclairage reste aussi à démontrer.

- **E037** compte les observations où la lumière dépasse nettement la prédiction diffuse près de la direction
  du reflet. Ce sont les pics. Elle pondère les occasions de voir un reflet selon l’angle, puis estime les
  groupes de matériaux à partir des taux de pics.
- **E042** conserve le nombre et les taux des groupes d’E037. Pour placer les frontières, chaque point
  rassemble progressivement les mesures des voisins dont les taux semblent compatibles. Un point sans
  exposition utile reçoit l’étiquette du point le plus proche qui en a une.
- **E043** conserve le nombre estimé par E037 et utilise l’ajustement physique d’E016 aux points exposés.
  Elle complète les autres par proximité. C’est une autre façon de placer la frontière.

## Comparaison des quatre variantes

La mIoU mesure le recouvrement moyen entre les régions prédites et annotées après appariement.
Un score de 1 indique un recouvrement parfait. La première colonne de résultats compte des cas réussis.

| Variante | Contrôles simulés | Blender, 12 scènes | Cafetière, 6 000 points | Cafetière, 20 000 points |
|---|---:|---:|---:|---:|
| E020 F, référence antérieure | 0/16 | 0,710 | 0,7125 | 0,7841 |
| E037, pics corrigés par angle | 4/16 | 0,706 | 0,7062 | **0,8387** |
| E042, propagation adaptative | 11/16 | 0,733 | **0,7549** | 0,6489 |
| E043, combinaison avec E016 | **15/16** | **0,781** | 0,5069 | non calculé |

- **Simulation.** Les 16 cas testent notamment la stabilité face aux changements de couleur diffuse et
  de bruit sur quatre géométries, dont une déjà utilisée pendant le développement. Le résultat d’E043
  ne garantit donc pas l’invariance à la couleur sur un objet réel.
- **Blender.** Sur les 12 scènes communes à 6 000 points, les quatre variantes trouvent le bon nombre de
  matériaux dans 9 cas sur 12. Les gains portent surtout sur les frontières. E042 et E043 héritent
  des erreurs de comptage d’E037 sur `s03`, `s06a` et `s07`.
- **Photos MARTINE.** La cafetière `moka_pot` est le seul objet de ce comparatif avec une annotation
  de plusieurs matières. Elle est approximative et couvre le métal du corps et le plastique.
  La soupape dorée, troisième matière, est exclue du calcul. Trouver un seul groupe sur `rock` ou
  `lego` ne démontre pas qu’on sait séparer deux matières.

[Comparaison E042 et E043](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/TRACKER.md#L3945-L4141) · [Limites de l’annotation](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/TRACKER.md#L47-L48).
Les résultats historiques viennent des fiches. La relecture a porté sur les sorties locales d’E044 à E047,
sans relancer le banc Blender.

## Ce que la cafetière a permis de trancher

**Retoucher seulement les zones douteuses ne suffira pas ici.** À 20 000 points, E042 classe comme
« sûrs » 15 575 des 19 296 points annotés. Parmi eux, 2 029 sont mal classés, soit 13,0 % contre
13,6 % parmi les points jamais exposés. En gardant les étiquettes « sûres » et en corrigeant parfaitement
toutes les autres, la mIoU plafonnerait à **0,6974**, loin des **0,8387** d’E037.
La marge du modèle ne garantit donc pas la justesse de l’étiquette. Dans E044, le contrôle de cohérence
a rejeté les corrections par arêtes aux deux densités sur la cafetière. Les scores identiques à la base
viennent de ce rejet. Les essais disponibles ne justifient pas de donner la priorité aux contours de couleur.

**Deux explications simples ont été testées séparément.** À 20 000 points, passer de 2 500 à 8 333 voisins
au maximum change trois étiquettes et donne 0,6488. Emprunter uniquement les taux des groupes du tirage
à 6 000 points pour la décision finale change aussi trois étiquettes et donne 0,6491.
Ces essais laissent ouverte la question des premiers voisinages.

**L’écart subsiste à points identiques.** Les 6 000 points du petit tirage figurent tous dans le grand.
Sur ces 6 000 points, 419 étiquettes changent, dont 329 sur les 4 846 points exposés au reflet.
Le masque d’exposition et le nombre de pics `K` restent identiques. La valeur de l’exposition corrigée
`R` diffère sur les 4 846 points exposés. Cette différence numérique ne mesure pas son effet sur la décision.

| Points utilisés pour noter E042 | Calcul sur 6 000 | Calcul sur 20 000 |
|---|---:|---:|
| Tous les points annotés de chaque tirage | 0,7549 | 0,6489 |
| Les 5 795 mêmes points annotés | 0,7549 | 0,6462 |

[Contours et plafond E044 et E045](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/TRACKER.md#L4142-L4314) · [Densité et points communs E046 et E047](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/TRACKER.md#L4315-L4378).

## Mission S25 à copier dans un agent

> Travaille dans `methode-ajustement-physique/`. Lis dans l’ordre [AGENTS.md](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/AGENTS.md),
> [PROJET.md](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/PROJET.md), [README.md](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/README.md) et [TRACKER.md](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/TRACKER.md)
> sur la branche à jour. Les fiches E044 à E047 et leur code sont dans `methode/ajustement-physique`
> (fusion 4257f12, branche de tâche supprimée). Pars de cette branche à jour.
> Les liens de cette note figent le [point de départ e747087](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/TRACKER.md#L4531-L4555).
> Vérifie les données MARTINE via `MATERIALS_SEG_DATA`. Les sorties `runs/` sont locales.
> Suis les règles de branchement du dépôt. Avant tout calcul, inscris la question S25,
> les comparaisons et les critères dans une fiche au prochain numéro libre, puis enregistre le protocole.
>
> 1. Reproduis les deux bases E042 (`e042_ps`) sur `moka_pot_d8` selon E044. Vérifie les scores
>    attendus de 0,7549 et 0,6489 sur les tirages complets, puis de 0,7549 et 0,6462
>    sur points communs avec `--echanger` puis `--communs` du module `matseg.densite_contours` décrit dans
>    [densite_contours.py](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/matseg/densite_contours.py#L51-L98).
>    En cas d’écart, explique-le avant d’interpréter une variante.
> 2. Compare les profils propres à chaque tirage à un profil commun calculé sur les 20 000 points.
>    Fige aussi le facteur de normalisation de [pics_angles.exposition](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/matseg/pics_angles.py#L21-L32).
>    Garde les taux cibles de chaque base inchangés pour isoler l’effet sur la propagation.
>    Vérifie que les points communs ont alors les mêmes `K` et `R` à la précision du calcul.
> 3. Dans [pics_adaptatifs.propager](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/matseg/pics_adaptatifs.py#L64-L106), relève dès l’initialisation
>    puis à chaque pas le rayon, le nombre de voisins retenus, l’exposition cumulée `N`, le taux local
>    `theta` et l’étiquette provisoire. Localise les premiers désaccords qui persistent jusqu’à la fin.
>    Si l’écart persiste à profil commun, distingue l’effet du voisinage géométrique de celui des poids
>    de séparation. Ne règle aucun seuil sur l’annotation.
> 4. Livre un tableau par pas, une carte des désaccords et les mIoU sur points communs et tirages complets.
>    Compare les tirages complets à E037 et E020 F aux deux densités. Consigne commandes, commit et données
>    avec les résultats et limites dans la fiche. Garde la chaîne par défaut inchangée.

## Après ce diagnostic

1. **Vérifier le transfert.** L’annotation de la cafetière est relue (labels en trois matières, vérité par défaut
   depuis le 2026-12-15, Q19) et E058 montre que l’ordre des méthodes ne change pas. `plate` et `straw_hat` sont
   réservés en d8 (S29), mais leurs préannotations ne suffisent pas pour une validation indépendante.
   Rejouer les contrôles de couleur et de bruit. Compléter E044 sur les deux géométries et
   les rendus manquants dès que le banc est disponible.
2. **Traiter les erreurs de comptage.** Deux pistes restent à discuter. La première enrichit la signature
   physique avec la répartition angulaire des pics, la teinte du reflet métallique et le relief local.
   La seconde entraîne un petit encodeur par point en simulation. Il devrait rapprocher les mesures
   d’une même matière sous différentes couleurs diffuses et séparer des matières de même couleur.
   Comparer les deux pistes sur les mêmes contrôles et mesurer le coût avant d’engager un entraînement long.

La [discussion sur l’apprentissage](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/TRACKER.md#L1156-L1174) et les [suites proposées](https://github.com/mathismagron/materials-segmentation/blob/e7470875f20e7e32c6686557b8a3b11ba0eb111c/methode-ajustement-physique/TRACKER.md#L4531-L4555)
restent ouvertes. Le groupe décidera d’une éventuelle intégration après les contrôles sur données nouvelles.
