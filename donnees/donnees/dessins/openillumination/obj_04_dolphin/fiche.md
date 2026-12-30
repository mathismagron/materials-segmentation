# Fiche d'annotation : baleine en velours (`obj_04_dolphin`, OpenIllumination)

Proposition du 2026-12-30, dossier `claude`, à relire. Le jeu l'appelle « dolphin », c'est une baleine en peluche de 21 cm de long : dos bleu, ventre écru, deux yeux cousus. 22 poses et 30
lampes, numérotées à partir de 0. Un pixel fait 0,2 mm.

## Proposé : 3 matières

@NOTE@ % de la surface vue compte dans la note. Les @INCERTAIN@ % qui restent sont incertains.

| Matière | Où | Ce qui le montre |
|---|---|---|
| velours côtelé | dos et queue (@P:dos_et_queue@ % de la surface vue), nageoires (@P:nageoires@ %), ventre (@P:ventre@ %) | vu : poil ras sur les côtes, trame nue au fond des sillons, pas de reflet net, seulement un voile clair sur le poil sous les lampes rasantes. Mesuré : une côte tous les 10 mm environ et une maille du fond tous les 1,1 mm environ, en bleu comme en écru |
| feutrine blanche | disque des yeux (@P:blanc_des_yeux@ %) | vu : plat, fibres emmêlées, ni côte ni trame |
| fil noir brodé | tour des yeux et pupilles (@P:noir_des_yeux@ %) | vu : points serrés, bord dentelé, et un fil qui relie la pupille au tour sur les deux yeux |

Couleur moyenne, rouge et bleu pour un vert de 1 : dos @C:dos_et_queue@, ventre @C:ventre@, blanc des yeux @C:blanc_des_yeux@.

**C'est l'intérêt de cet objet pour P1 : un même tissu en deux couleurs franches, bleu et écru, et deux blancs voisins faits de deux matières.** Une segmentation par la couleur risque de
couper la baleine en deux et de réunir l'œil avec le ventre (non essayé). Réserve : l'œil et la broderie sont petits, le velours fait presque tout l'objet.

## Incertain, hors de la note

- **Reste d'étiquette** dans la couture arrière, 2 à 3 mm sur 16 à 20 : un ruban lisse, ou le bord du velours.
- **Creux sous la nageoire droite** (@P:creux_de_la_nageoire@ %) : le maillage colle la nageoire au ventre.
- **Papier** sous l'objet : ce n'est pas la baleine.
- **Dessous et replis :** @CACHE@ % du maillage, qu'aucune photo ne montre.

## Supposé, à trancher

- **Ventre et dos : un seul velours.** Même écart entre les côtes, même poil, même trame. Les photos ne peuvent pas prouver que c'est le même tissu : la variante `ventre_a_part` donne l'autre
  lecture, et les deux notes se donnent ensemble.
- **Fond bleu marine des sillons :** compté avec le velours. Bien éclairé, il reste plus foncé et plus bleu que les côtes : c'est la couleur de la trame, pas une ombre. Dans le ventre, le
  gris des sillons n'est que de l'ombre.

## Comment

- Deux annotateurs indépendants (des agents, pas des personnes) ont dessiné les pièces dans 14 poses chacun, sans voir le travail de l'autre. Ils trouvent les mêmes trois matières et
  la même étiquette, et répondent oui aux trois premières questions. Leurs dessins donnent la même matière sur @ACCORD@ % de ce qu'ils couvrent tous les deux.
- Les limites sont recalées au milieu de la transition de couleur vue par toutes les photos (`donnees/frontieres.py`). Entre deux pièces du même velours, elles sont approchées.
- Les photos étaient décalées de 0 à 4 pixels par rapport au maillage selon la caméra. Elles sont recalées (`donnees/recalage.py --teinte`).
- Deux relecteurs neufs ont cherché les erreurs, sur les limites puis sur les matières et les textes. Leurs remarques ont été revues sur les photos. La principale : la limite entre
  dos et ventre était tirée de 0,7 mm vers le ventre, à cause de l'ombre du pli. La couleur se lit maintenant sous les lampes qui éclairent le mieux chaque point.
- Aucune carte de nos réseaux n'a servi. Tout est refait par `python -m donnees.proposition_dessin obj_04_dolphin`.

## Limites

- Le maillage vient des photos, pas d'un scanner. Il colle la nageoire au ventre dans le creux sous la nageoire droite, et bouche en partie le trou sous la queue.
- Les taches roses du ventre (poses 1, 8 et 15) sont de la lumière parasite, pas une matière.
- Le tour noir des yeux fait 2 mm : une erreur d'un pixel y compte beaucoup.
