# Fiche d'annotation : baleine en velours (`obj_04_dolphin`, OpenIllumination)

Proposition du 2026-12-30, dossier `claude`, à relire. Le jeu l'appelle « dolphin », c'est une baleine en peluche de 21 cm de long : dos bleu, ventre écru, deux yeux cousus. 22 poses et 30
lampes, numérotées à partir de 0. Un pixel fait 0,2 mm.

**Reprise le même jour :** xelema voit dans le fond des sillons une matière à part. Cette version les sépare des côtes. Ses autres réponses sont gardées.

## Proposé : 4 matières

@NOTE@ % de la surface vue compte dans la note. Les @INCERTAIN@ % qui restent sont incertains.

| Matière | Où | Ce qui le montre |
|---|---|---|
| velours côtelé | côtes du dos et de la queue (@P:dos_et_queue@ % de la surface vue), des nageoires (@P:nageoires@ %) et du ventre (@P:ventre@ %) | vu : poil ras, presque mat, avec un voile clair sous les lampes rasantes |
| trame nue | fond des sillons bleus (@P:fond_des_sillons_bleus@ %) et écrus (@P:fond_des_sillons_ecrus@ %) | vu : tricot à mailles un peu brillantes, sans poil. Mesuré : une maille tous les 1,1 mm environ, en bleu marine comme en écru |
| feutrine blanche | disque des yeux (@P:blanc_des_yeux@ %) | vu : plat, fibres emmêlées, ni côte ni trame |
| fil noir brodé | tour des yeux et pupilles (@P:noir_des_yeux@ %) | vu : points serrés, bord dentelé, et un fil qui relie la pupille au tour sur les deux yeux |

Couleur moyenne, rouge et bleu pour un vert de 1 : dos @C:dos_et_queue@, ventre @C:ventre@, blanc des yeux @C:blanc_des_yeux@.

**C'est l'intérêt de cet objet pour P1 : deux matières qui portent chacune deux couleurs franches (poil bleu ou écru, trame bleu marine ou écrue), et trois clairs
faits de trois matières (poil, trame, feutrine).** Sur le ventre, seul le relief fin sépare la trame du poil. Une segmentation par la couleur risque de
couper la baleine en deux et de réunir l'œil avec le ventre (non essayé). Réserve : l'œil et la broderie sont petits, le velours fait presque tout l'objet.

## Incertain, hors de la note

- **Bouts de sillon mal vus** sur le ventre (@P:bouts_de_sillon@ %) : le fond ne s'y voit sous aucune lampe.
- **Reste d'étiquette** dans la couture arrière, 2 à 3 mm sur 16 à 20 : un ruban lisse, ou le bord du velours.
- **Creux sous la nageoire droite** (@P:creux_de_la_nageoire@ %) : le maillage colle la nageoire au ventre.
- **Papier** sous l'objet : ce n'est pas la baleine.
- **Dessous et replis :** @CACHE@ % du maillage, qu'aucune photo ne montre.

## Supposé, à trancher

- **Ventre et dos : un seul velours.** Même écart entre les côtes, même poil, même trame. Les photos ne peuvent pas prouver que c'est le même tissu : la variante `ventre_a_part` donne l'autre
  lecture, et les deux notes se donnent ensemble.
- **Fond des sillons et côtes : deux matières**, décision de xelema : tricot nu contre poil. C'est la même logique que pour les pastilles du champignon. Mais c'est un seul tissu, fabriqué
  d'une pièce : la variante `velours_d_une_piece` réunit les deux, et les notes se donnent ensemble.

## Comment

- Deux annotateurs indépendants (des agents, pas des personnes) ont dessiné les pièces dans 14 poses chacun, sans voir le travail de l'autre. Ils trouvent les mêmes trois matières et
  la même étiquette, et répondent oui aux trois premières questions. Leurs dessins donnent la même matière sur @ACCORD@ % de ce qu'ils couvrent tous les deux.
- Le fond bleu marine des sillons est séparé par la couleur, avec un seuil réglé pour que la bande ait la largeur vue sur les photos. Sur le ventre, où elle ne dit rien, deux autres annotateurs ont dessiné chaque sillon sous les lampes qui font briller les
  mailles, sur une dizaine de photos chacun. La ligne retenue est la moyenne de tous leurs tracés.
- Un maillage reconstruit aplatit les creux : un sillon glissait de 1 à 5 pixels d'une photo à l'autre. Chaque photo est maintenant recalée sur le maillage endroit par endroit
  (`donnees/recalage.py --local`), puis les bandes sont lissées dans le sens du sillon (`donnees/bandes.py`).
- Les limites sont recalées au milieu de la transition de couleur vue par toutes les photos (`donnees/frontieres.py`). Entre deux pièces du même velours, elles sont approchées.
- Les photos étaient décalées de 0 à 4 pixels par rapport au maillage selon la caméra. Elles sont recalées (`donnees/recalage.py --teinte`).
- Deux relecteurs neufs ont cherché les erreurs, sur les limites puis sur les matières et les textes. Leurs remarques ont été revues sur les photos. La principale : la limite entre
  dos et ventre était tirée de 0,7 mm vers le ventre, à cause de l'ombre du pli. La couleur se lit maintenant sous les lampes qui éclairent le mieux chaque point.
- Aucune carte de nos réseaux n'a servi. Tout est refait par `python -m donnees.proposition_dessin obj_04_dolphin`.

## Limites

- Le maillage vient des photos, pas d'un scanner. Il colle la nageoire au ventre dans le creux sous la nageoire droite, et bouche en partie le trou sous la queue.
- Les taches roses du ventre (poses 1, 8 et 15) sont de la lumière parasite, pas une matière.
- Un sillon fait 1 à 2 mm de large : l'erreur de placement, 0,2 mm environ, y compte beaucoup.
- Le tour noir des yeux fait 2 mm : une erreur d'un pixel y compte beaucoup.
