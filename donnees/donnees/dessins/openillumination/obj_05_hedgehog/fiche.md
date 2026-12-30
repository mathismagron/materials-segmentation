# Fiche d'annotation : hérisson (`obj_05_hedgehog`, OpenIllumination)

Proposition du 2026-12-30, dossier `claude`, à relire. Un hérisson en peluche de 10 cm : dos en fourrure, corps vert clair, nez et oreilles vert sombre, yeux et bouche cousus.
22 poses et 30 lampes, numérotées à partir de 0. Un pixel fait 0,1 mm.

## Proposé : 3 matières

@NOTE@ % de la surface vue compte dans la note. Les @INCERTAIN@ % qui restent sont incertains.

| Matière | Où | Ce qui le montre |
|---|---|---|
| fourrure longue | dos et arrière de la tête (@P:fourrure_du_dos@ % de la surface vue) | vu : longs poils en mèches, bord effiloché |
| peluche rase | tête, ventre, bras, pieds et dessous (@P:peluche_vert_clair@ %), nez (@P:nez@ %) | vu : poil court et serré, mat, fines stries. Mesuré par un annotateur : le nez et le vert clair renvoient autant de lumière à contre-jour |
| fil brodé | noir et blanc des yeux (@P:yeux@ %) | vu : points de fil, un bout de fil qui dépasse, aucun reflet de plastique sous les 30 lampes |

Couleur moyenne, rouge et bleu pour un vert de 1 : fourrure @C:fourrure_du_dos@, vert clair @C:peluche_vert_clair@, nez @C:nez@, oreilles @C:oreilles@.

**C'est l'intérêt de cet objet pour P1 : une fourrure longue contre une peluche rase, et une même peluche en deux verts.** Réserve : ici la couleur suit presque la matière, sauf pour le nez.

## Incertain, hors de la note

- **Oreilles** (@P:oreilles@ %) : même vert sombre que le nez, mais plus lisses. Un annotateur y voit la même peluche, l'autre n'ose pas.
- **Bord de la fourrure** (@P:lisiere_de_la_fourrure@ %) : une bande de 1,4 mm où les longs poils recouvrent la peluche.
- **Bouche** : un trait d'un demi-millimètre à un millimètre, sans doute le même fil que les yeux.
- **Creux des oreilles** (@P:creux_des_oreilles@ %) : quelques poils gris brun à l'ombre, fourrure ou peluche.
- **Papier** sous l'objet, et **dessous et replis** : @CACHE@ % du maillage, qu'aucune photo ne montre.

## Supposé, à trancher

- **Nez et vert clair : une seule peluche.** Même longueur de poil, même façon de s'éclairer. Rien ne prouve que ce soit le même tissu : la variante `nez_a_part` donne l'autre lecture, et
  les deux notes se donnent ensemble.
- **Noir et blanc de l'œil : un seul fil**, en deux couleurs.

## Comment

- Deux annotateurs indépendants (des agents, pas des personnes) ont dessiné les pièces dans 15 et 14 poses, sans voir le travail de l'autre. Ils trouvent les mêmes trois matières. Leurs
  dessins donnent la même matière sur @ACCORD@ % de ce qu'ils couvrent tous les deux, sans compter les bandes que l'un ou l'autre a laissées de côté.
- Les limites sont recalées au milieu de la transition de couleur vue par toutes les photos (`donnees/frontieres.py`).
- Les photos étaient décalées de 0 à 5 pixels par rapport au maillage selon la caméra. Elles sont recalées (`donnees/recalage.py --teinte`).
- Aucune carte de nos réseaux n'a servi. Tout est refait par `python -m donnees.proposition_dessin obj_05_hedgehog`.

## Limites

- Le maillage vient des photos, pas d'un scanner. Il aplatit la fourrure : ses pointes dépassent du maillage de 0,5 à 1,5 mm.
- Les oreilles sont si minces que le maillage mélange leur dedans et leur dehors.
- À cette échelle, la compression des photos efface la trame des tissus sous 1 mm environ.
