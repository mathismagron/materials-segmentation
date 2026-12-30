# Fiche d'annotation : champignon (`obj_13_mushroom`, OpenIllumination)

Proposition du 2026-12-30, dossier `claude`, à relire. Un champignon en tissu de 19 cm : chapeau rouge à pastilles blanches, dessous et pied blancs.
22 poses et 30 lampes, numérotées à partir de 0. Un pixel fait 0,2 mm.

## Proposé : 3 matières

@NOTE@ % de la surface vue compte dans la note. Les @INCERTAIN@ % qui restent sont incertains.

| Matière | Où | Ce qui le montre |
|---|---|---|
| tissu rouge ras | fond du chapeau (@P:chapeau_rouge@ % de la surface vue) | vu : poil court et couché, qui dépasse à peine à contre-jour |
| poil blanc long | pastilles (@P:pastilles@ %) | vu : touffes épaisses, sans trame, qui font de l'ombre sur le rouge. Mesuré : 1,1 à 2,3 mm plus haut que le rouge, sur un maillage pourtant lissé |
| tissu blanc ras | pied (@P:pied@ %) et dessous du chapeau (@P:dessous_du_chapeau@ %) | vu : bord net à contre-jour, aucun poil. Fines côtes espacées de 1,1 à 1,4 mm aux deux endroits |

Couleur moyenne, rouge et bleu pour un vert de 1 : pastilles @C:pastilles@, pied @C:pied@, dessous @C:dessous_du_chapeau@. Les deux blancs sont presque de la même
couleur, c'est leur relief qui les sépare. **C'est l'intérêt de cet objet pour P1 : deux matières blanches qui se touchent, à couleur presque égale.** En revanche le rouge se
sépare de tout par la couleur seule.

## Incertain, hors de la note

- **Deux petits coins de couture :** un coin rosé de 3 mm sur 8 et une pointe floue de 2 mm sur 4, au bord blanc du chapeau.
- **Trois fils qui traînent** sur le rouge. Ils ne sont pas dans le maillage : la bande où ils passent, large de 1,4 mm, sort de la note.
- **Papier et ombre noire** sous le pied : ce n'est pas l'objet.
- **Dessous du pied :** @CACHE@ % du maillage, qu'aucune photo ne montre et que la reconstruction a inventé.

## Supposé, à trancher

- **Pastilles et rouge : deux matières.** Les coutures coupent les pastilles : c'est sans doute une même nappe de tissu, à deux longueurs de poil. La règle « fourrure longue et
  tissu ras font deux matières » est suivie. La variante `chapeau_d_un_seul_tissu` donne l'autre lecture, et les deux notes se donnent ensemble.
- **Pied et dessous : un seul tissu.** Même teinte, même surface, mêmes côtes. Rien ne le prouve tout à fait.

## Pièges vérifiés

- Les traces roses du dessous et du pied sont de la lumière renvoyée par le rouge, ou un reflet dans l'objectif (pose 1). Elles changent avec la lampe.
- La bande grise en haut du pied est l'ombre du chapeau.

## Comment

- Deux annotateurs indépendants (des agents, pas des personnes) ont dessiné les pièces dans 15 et 12 poses, sans voir le travail de l'autre. Ils trouvent les mêmes trois
  matières. Leurs dessins donnent la même matière sur @ACCORD@ % de ce qu'ils couvrent tous les deux.
- La limite entre le rouge et le blanc suit la couleur, au milieu de la transition vue par toutes les photos, puis elle est lissée (`donnees/frontieres.py`). La limite entre une
  pastille et le tissu blanc suit les dessins.
- Les photos étaient décalées de 0 à 4 pixels par rapport au maillage selon la caméra. Elles sont recalées (`donnees/recalage.py --teinte`).
- Aucune carte de nos réseaux n'a servi. Tout est refait par `python -m donnees.proposition_dessin obj_13_mushroom`.

## Limites

- Le maillage vient des photos, pas d'un scanner. Il aplatit les touffes : le bord d'une pastille vue de côté peut être faux d'un demi-millimètre à un millimètre.
- La limite entre le pied et le dessous est approchée : le maillage bouche le creux. Elle ne compte que si les deux sont des tissus différents.
