# Annotation des matériaux des objets réels

Proposition du 2026-12-14, à valider par la demande de fusion qui l'apporte. Le format des labels et leur publication
sont décrits dans `docs/donnees-partagees.md`. La définition d'un matériau est celle de `PROJET.md` (P1), qui fait foi.

## But

- Une vérité terrain des matériaux pour quelques objets de MARTINE, faite une seule fois, relue, publiée et la même
  pour tout le groupe.
- Des chiffres sur du réel, à côté de ceux du banc de synthèse, avec les métriques de `PROJET.md` (« Évaluation »).
- Une mesure de l'accord entre deux annotateurs, qui dit jusqu'où les chiffres d'une méthode ont un sens.

## Pourquoi annoter le maillage, et pas chaque image

- Une étiquette par face du maillage scanné donne, par projection, les cartes des 84 vues à toutes les résolutions.
  Annoter image par image demanderait 84 annotations par résolution, qui ne seraient pas cohérentes entre elles.
- La vérité est directement en 3D, ce qui sert au palier visé (P7).
- Mais on peint en 2D, sur les photos. Certaines frontières ne se voient que sous certaines LED : les matières
  blanches de `sneakers`, par exemple. Peindre directement le maillage dans Blender ferait rater ces frontières.

## Objets, dans l'ordre

L'ordre suit celui des tests du socle (`PROJET.md`, « Évaluation »). Les matériaux attendus viennent des vignettes du
site de MARTINE et d'un premier regard sur les images. Ils sont à confirmer pendant l'annotation.

| Objet | Matériaux attendus | Téléchargé | Remarque |
|---|---|---|---|
| `rock` | un seul | oui (d8) | Tout le maillage reçoit l'étiquette 1. Sert à vérifier la chaîne de projection |
| Sphères mate et brillante | un seul par sphère | oui (pleine résolution) | Pas de `gt.ply`, la géométrie est dans `sphere.json`. Le support noir est-il dans le masque ? À vérifier |
| `moka_pot` | métal du corps, plastique noir de la poignée | oui (d8) | Premier vrai cas. D'autres pièces sont possibles (bouton, joint) |
| `plate` | céramique émaillée, plusieurs couleurs | non | Test de l'invariance à la couleur : probablement un seul matériau |
| `sneakers` | plusieurs matières, toutes blanches | oui (d4) | Le cas le plus difficile à annoter, et le plus utile. Double annotation |
| `lego` | un plastique de plusieurs couleurs, des pièces transparentes | oui (d4, d8) | Les pièces transparentes forment un matériau à part |
| `straw_hat` | paille, ruban de tissu | non | Relief fin |

## Règles d'annotation

Elles appliquent P1. En cas de désaccord, `PROJET.md` gagne.

- Deux zones sont du même matériau si elles réagissent de la même façon à la lumière (reflets, rugosité, caractère
  métallique), quelle que soit leur couleur diffuse.
- Un motif imprimé ou une peinture de même finition ne change pas le matériau. C'est de la couleur.
- Un relief fin différent (trame d'un tissu contre caoutchouc lisse) fait deux matériaux, même si aucun ne brille.
- Deux métaux dont le reflet a une couleur différente font deux matériaux.
- Une rugosité qui varie dans l'espace, comme les veines du bois, reste un seul matériau.
- Une partie transparente ou translucide est un matériau à part entière.
- On annote d'après ce qu'on voit sous les LED, pas d'après ce qu'on sait de l'objet. Une différence qu'on soupçonne
  sans la voir dans aucune image n'est pas séparée : elle est notée dans les doutes de `materiaux.json`.
- Tout cas douteux est noté dans `materiaux.json` et tranché par le groupe, jamais par l'annotateur seul.

## Procédure

1. **Choisir les vues.** 6 à 10 poses qui, ensemble, voient toute la surface. Un script les choisit à partir de la
   visibilité de chaque face, l'annotateur peut en ajouter.
2. **Peindre en 2D.** Pour chaque vue choisie, un masque par matériau, en regardant l'objet sous plusieurs LED :
   image d'une LED, maximum et minimum sur les 30 LED, rapport entre deux LED. Les reflets et le relief fin se voient
   mieux ainsi que sur une seule image. Un outil d'aide à la segmentation (clics avec SAM, par exemple) peut servir,
   à condition que chaque masque soit vérifié à l'œil. Cela ne tranche pas Q13, qui porte sur les méthodes.
3. **Passer en 3D.** Chaque face visible dans une vue annotée reçoit le vote majoritaire de ces vues. Une face qu'aucune
   vue annotée ne voit reçoit l'étiquette de ses voisines sur le maillage, et cela est noté.
4. **Contrôler.** Projeter les étiquettes sur au moins 20 des 84 poses, en d8, superposées aux images. Corriger en
   repeignant une vue (étape 2) ou directement le maillage dans Blender 4.2.8, puis recommencer l'étape 3.
5. **Relire.** Un second membre du groupe relit toutes les poses de contrôle et signe dans `materiaux.json`.
6. **Mesurer l'accord.** Sur `moka_pot` et `sneakers`, deux annotateurs travaillent séparément, de l'étape 1 à
   l'étape 4. On compare leurs étiquettes avec les métriques de l'évaluation (mIoU après appariement, ARI). Une
   méthode ne peut pas faire mieux que cet accord. Les deux annotations sont ensuite fusionnées.
7. **Publier.** Projection sur toutes les poses et toutes les résolutions téléchargées, archive `verite.tar`, envoi sur
   le dépôt Hugging Face, nouvelle étiquette de version (`docs/donnees-partagees.md`).

## Limites connues

- **Alignement du maillage et des images.** Le maillage scanné est dans le repère des caméras à `W` près, mais son
  recalage sur les images n'a pas été mesuré au pixel près. À vérifier sur `rock` avant tout le reste : le contour du
  maillage projeté doit tomber sur le contour du masque.
- **Frontières.** Une erreur d'un ou deux pixels y est inévitable. `purete.png` permet d'évaluer seulement les pixels
  purs, comme sur le banc.
- **Zones jamais vues.** Environ 0,36 % de la surface de `lego` n'est vue dans aucune pose (`docs/martine.md`). Leurs
  étiquettes viennent des voisines et ne comptent pas dans l'évaluation 2D.
- **Pixels sans maillage.** Un pixel du masque de l'objet que le maillage ne couvre pas reçoit 255 et sort de
  l'évaluation.

## Points à trancher

- L'outil de peinture 2D. Il doit lire les EXR et passer vite d'une LED à l'autre.
- Le nombre de poses de contrôle (20 proposées) et le seuil d'accord entre annotateurs jugé suffisant.
- La règle pour une différence de matériau soupçonnée mais invisible dans les images (proposition plus haut : ne pas
  la séparer, la noter).
