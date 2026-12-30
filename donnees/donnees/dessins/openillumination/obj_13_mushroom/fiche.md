# Fiche d'annotation : champignon (`obj_13_mushroom`, OpenIllumination)

Proposition du 2026-12-30, dossier `claude`, à relire. Un champignon en tissu de 19 cm : chapeau rouge à pastilles blanches, dessous et pied blancs.
22 poses et 30 lampes, numérotées à partir de 0. Un pixel fait 0,2 mm.

## Proposé : 3 matières

@NOTE@ % de la surface vue compte dans la note. Les @INCERTAIN@ % qui restent sont incertains.

| Matière | Où | Ce qui le montre |
|---|---|---|
| tissu rouge à poil | fond du chapeau (@P:chapeau_rouge@ % de la surface vue) | vu : poil couché, qui dépasse parfois de 2 à 3 mm à contre-jour, pas de côtes |
| touffes blanches | pastilles (@P:pastilles@ %) | vu : touffes épaisses et dressées, qui font de l'ombre sur le rouge. Mesuré : 0,7 à 2,3 mm plus haut que le rouge, sur un maillage pourtant lissé |
| tissu blanc ras | pied (@P:pied@ %) et dessous du chapeau (@P:dessous_du_chapeau@ %) | vu : bord net à contre-jour, presque aucun poil. Fines côtes espacées de 1,1 à 1,4 mm aux deux endroits |

Couleur moyenne, rouge et bleu pour un vert de 1 : pastilles @C:pastilles@, pied @C:pied@, dessous @C:dessous_du_chapeau@.

**Intérêt pour P1 : deux blancs voisins faits de deux matières.** Réserve : ils sont proches, pas égaux. Les pastilles sont un peu plus roses, ce que l'œil voit à peine, mais ce qui
suffit à les séparer du tissu blanc par la couleur seule sur plus de 90 % des pixels (mesure d'un relecteur). Le rouge se sépare de tout par la couleur.

## Incertain, hors de la note

- **Trois petits coins de couture**, au bord blanc du chapeau : un coin rosé, une pointe floue et une languette rosée, de 2 à 4 mm sur 6 à 8.
- **Trois fils qui traînent** sur le bas du chapeau. L'un descend sur le bord blanc. Ils ne sont pas dans le maillage : la bande où ils passent, large d'environ 3 mm, sort de la note.
- **Papier et ombre noire** sous le pied : ce n'est pas l'objet.
- **Dessous du pied :** @CACHE@ % du maillage, qu'aucune photo ne montre et que la reconstruction a inventé.

## Supposé, à trancher

- **Pastilles et rouge : deux matières**, pour leur relief fin : touffe dressée contre poil couché. Mais le rouge a aussi du poil, et les coutures coupent les pastilles : c'est peut-être
  une même nappe de tissu. La variante `chapeau_d_un_seul_tissu` donne l'autre lecture, et les deux notes se donnent ensemble.
- **Pied et dessous : un seul tissu.** Même teinte, même surface, mêmes côtes. Un relecteur a cherché à le réfuter, sans y arriver. Rien ne le prouve tout à fait.

## Pièges vérifiés

- Les traces roses du dessous et du pied sont de la lumière renvoyée par le rouge, ou un reflet dans l'objectif (pose 1). Elles changent avec la lampe.
- La bande grise en haut du pied est l'ombre du chapeau.

## Comment

- Deux annotateurs indépendants (des agents, pas des personnes) ont dessiné les pièces dans 15 et 12 poses, sans voir le travail de l'autre. Ils trouvent les mêmes trois
  matières et répondent oui aux deux premières questions. Leurs dessins donnent la même matière sur @ACCORD@ % de ce qu'ils couvrent tous les deux, avant de séparer rouge et pastilles.
- La limite entre le rouge et le blanc suit la couleur, au milieu de la transition vue par toutes les photos, puis elle est lissée (`donnees/frontieres.py`). La limite entre une
  pastille et le tissu blanc suit les dessins.
- Deux relecteurs neufs ont cherché les erreurs, sur les limites puis sur les matières et les textes. Leurs remarques ont été revues sur les photos. Les pastilles étaient trop petites de
  12 à 17 %, à cause d'un seuil de couleur mal réglé : c'est corrigé, et les erreurs restantes sont égales des deux côtés de la limite. Des touffes prises dans les coutures ont été ajoutées.
- Les photos étaient décalées de 0 à 4 pixels par rapport au maillage selon la caméra. Elles sont recalées (`donnees/recalage.py --teinte`).
- Aucune carte de nos réseaux n'a servi. Tout est refait par `python -m donnees.proposition_dessin obj_13_mushroom`.

## Limites

- Le maillage vient des photos, pas d'un scanner. Il aplatit les touffes : le bord d'une pastille vue de biais peut être faux de 1 à 2 mm.
- La limite entre le pied et le dessous est approchée : le maillage bouche le creux. Elle ne compte que si les deux sont des tissus différents.
