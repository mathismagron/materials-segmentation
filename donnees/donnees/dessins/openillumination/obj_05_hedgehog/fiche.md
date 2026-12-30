# Fiche d'annotation : hérisson (`obj_05_hedgehog`, OpenIllumination)

Proposition du 2026-12-30, dossier `claude`, à relire. Un hérisson en peluche de 10 cm : dos en fourrure, corps vert clair, nez et oreilles vert sombre, yeux brodés, bouche en fil.
22 poses et 30 lampes, numérotées à partir de 0. Un pixel fait 0,1 mm.

## Proposé : 3 matières

@NOTE@ % de la surface vue compte dans la note. Les @INCERTAIN@ % qui restent sont incertains.

| Matière | Où | Ce qui le montre |
|---|---|---|
| fourrure longue | dos et arrière de la tête (@P:fourrure_du_dos@ % de la surface vue) | vu : longs poils en mèches, bord effiloché |
| peluche rase | tête, ventre, bras, pieds et dessous (@P:peluche_vert_clair@ %) | vu : poil court et serré, mat, fines stries. Le dessous a le même grain et presque la même couleur que le ventre |
| fil brodé | noir et blanc des yeux (@P:yeux@ %) | vu : points de fil, un bout de fil qui dépasse, aucun reflet de plastique sous les lampes qui les éclairent |

Couleur moyenne, rouge et bleu pour un vert de 1 : fourrure @C:fourrure_du_dos@, vert clair @C:peluche_vert_clair@, nez @C:nez@, oreilles @C:oreilles@.

**Intérêt pour P1 : une fourrure longue contre une peluche rase.** Réserve : ici la couleur suit la matière. Si le relecteur confirme que le nez et les oreilles sont la même peluche que la tête,
l'objet montre en plus un même tissu en deux verts.

## Incertain, hors de la note

- **Nez** (@P:nez@ %) et **oreilles** (@P:oreilles@ %), vert sombre : la même peluche que la tête dans une autre couleur, ou un autre tissu. Poil court partout, liseré de même largeur, mais
  aucune preuve dans un sens ni dans l'autre. Pour les oreilles, les annotateurs ne sont pas d'accord.
- **Bord de la fourrure** (@P:lisiere_de_la_fourrure@ %) : une bande de 2,2 mm où les longs poils recouvrent la peluche. Sous le corps, la fourrure passe devant et la
  limite est nette.
- **Bouche** : un trait de fil d'un demi-millimètre à un millimètre, sans doute le même que celui des yeux.
- **Creux sous l'oreille droite** (@P:creux_de_l_oreille@ %) : de la peluche, mais le maillage y colle l'oreille à la tête.
- **Papier** sous l'objet, et **dessous et replis** : @CACHE@ % du maillage, qu'aucune photo ne montre.

## Supposé, à trancher

- **Noir et blanc de l'œil : un seul fil**, en deux couleurs.

## Comment

- Deux annotateurs indépendants (des agents, pas des personnes) ont dessiné les pièces dans 15 et 14 poses, sans voir le travail de l'autre. Ils trouvent les mêmes trois matières. Pour le nez, ils
  penchent tous les deux pour la même peluche que la tête, avec une confiance moyenne. Leurs
  dessins donnent la même matière sur @ACCORD@ % de ce qu'ils couvrent tous les deux, sans compter les bandes que l'un ou l'autre a laissées de côté.
- Les limites sont recalées au milieu de la transition de couleur vue par toutes les photos (`donnees/frontieres.py`).
- Les photos étaient décalées de 0 à 5 pixels par rapport au maillage selon la caméra. Elles sont recalées (`donnees/recalage.py --teinte`).
- Deux relecteurs neufs ont cherché les erreurs, sur les limites puis sur les matières et les textes. Leurs remarques ont été revues sur les photos. Elles ont élargi la bande de doute, corrigé une
  vingtaine de petites taches, et rendu le nez incertain, faute de preuve.
- Aucune carte de nos réseaux n'a servi. Tout est refait par `python -m donnees.proposition_dessin obj_05_hedgehog`.

## Limites

- Le maillage vient des photos, pas d'un scanner. Il aplatit la fourrure : ses pointes dépassent du maillage de 0,5 à 1,5 mm.
- Les oreilles sont si minces que le maillage mélange leur dedans et leur dehors.
- Les points de couture et quelques bouts de fil blanc, plus fins que 1 mm, sont rangés avec le tissu voisin.
- À cette échelle, la compression des photos efface la trame des tissus sous 1 mm environ.
