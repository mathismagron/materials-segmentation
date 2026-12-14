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
| `rock` | un seul | oui (d8) | Tout le maillage reçoit l'étiquette 1 (commande `uniforme`). Fait en local le 2026-12-14, à relire avant publication |
| Sphères mate et brillante | un seul par sphère | oui (pleine résolution) | Pas de `gt.ply`, la géométrie est dans `sphere.json`. Le support noir est-il dans le masque ? À vérifier |
| `moka_pot` | métal du corps, plastique noir de la poignée | oui (d8) | Premier vrai cas. Une petite pièce jaune au pied de la poignée, sans doute une soupape en laiton, se voit à la pose 20 (relevé du 2026-12-14) : un troisième matériau possible |
| `plate` | céramique émaillée, plusieurs couleurs | non | Test de l'invariance à la couleur : probablement un seul matériau |
| `sneakers` | plusieurs matières, toutes blanches | oui (d4) | Le cas le plus difficile à annoter, et le plus utile. Double annotation |
| `lego` | un plastique de plusieurs couleurs, des pièces transparentes | oui (d4, d8) | Les pièces transparentes forment un matériau à part |
| `straw_hat` | paille, ruban de tissu | non | Relief fin |

## Pré-annotation locale

2026-12-14, branche `feat/donnees-partagees`. Les brouillons de `rock`, `plate`, `lego` et `moka_pot` se
recalculent depuis `donnees/` avec `uv run python -m donnees.preannotation_objets rock plate lego moka_pot`.
Le dossier `verite/annotation/preannotation/` contient les étiquettes par face et les doutes. Les données restent
hors dépôt. Aucune signature de relecture ni publication. Le premier essai sur la cafetière confond encore des
reflets du plastique avec le métal. Il reste à reprendre la poignée et à traiter le chapeau et la chaussure.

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

1. **Choisir les vues.** 6 à 10 poses qui, ensemble, voient le plus de surface. La commande `vues` les choisit de
   façon gloutonne sur des voxels de 2 mm. L'annotateur peut en ajouter.
2. **Peindre en 2D.** Pour chaque vue choisie, un masque par matériau, en regardant l'objet sous plusieurs LED : image
   de chaque LED (curseur), maximum, minimum et écart sur les 30 LED. Les reflets se voient mieux ainsi que sur une
   seule image. Un outil d'aide à la segmentation (clics avec SAM, par exemple) pourra servir, à condition que chaque
   masque soit vérifié à l'œil. Cela ne tranche pas Q13, qui porte sur les méthodes.
3. **Passer en 3D.** Chaque pixel peint donne un point du maillage avec son étiquette. Chaque face reçoit le vote des
   5 points peints les plus proches de son centre. Une face à plus de 3 tailles de pixel du point peint le plus proche
   n'est vue par aucune vue peinte : son étiquette vient de ses voisines, et elle est notée dans
   `faces_eloignees.npy`.
4. **Contrôler.** Projeter les étiquettes sur au moins 20 des 84 poses, superposées aux images. Corriger en peignant
   une nouvelle vue, ou en repartant des étiquettes projetées (`--depuis-3d`), puis recommencer l'étape 3.
5. **Relire.** Un second membre du groupe relit toutes les poses de contrôle et signe dans `materiaux.json`.
6. **Mesurer l'accord.** Sur `moka_pot` et `sneakers`, deux annotateurs travaillent séparément, de l'étape 1 à
   l'étape 4. On compare leurs étiquettes avec les métriques de l'évaluation (mIoU après appariement, ARI). Une
   méthode ne peut pas faire mieux que cet accord. Les deux annotations sont ensuite fusionnées.
7. **Publier.** Projection sur toutes les poses et toutes les résolutions téléchargées, archive `verite.tar`, envoi sur
   le dépôt Hugging Face, nouvelle étiquette de version (`docs/donnees-partagees.md`).

## Outil

Paquet `donnees/` (`docs/donnees-partagees.md`), avec ses dépendances de peinture : `uv sync --extra peinture` depuis
`donnees/`. Interface sur napari. Commandes, depuis `donnees/`, pour un annotateur `alice` :

```
uv run python -m donnees assurer martine moka_pot --tiers d8
uv run python -m donnees vues moka_pot -n 8
uv run python -m donnees annoter moka_pot alice --poses 42 72 17 52 20 61 77 34 --materiaux metal plastique_noir
uv run python -m donnees relever moka_pot alice
uv run python -m donnees controle moka_pot alice
uv run python -m donnees annoter moka_pot alice --poses 5 30 --depuis-3d
uv run python -m donnees accord moka_pot alice --autre bob
uv run python -m donnees finaliser moka_pot alice --tiers d8 d4 --relecteur bob
uv run python -m donnees publier martine moka_pot --quoi verite
uv run python -m donnees uniforme rock regle galet_mat
```

- `annoter` ouvre une pose à la fois, recadrée sur le masque. Calques : `leds` (une LED par position du curseur),
  `maximum`, `minimum`, `ecart`, `masque` (contour de l'objet), `materiaux` (la peinture). Le numéro du matériau se
  choisit avec `-` et `=`, ou dans le champ « label » des réglages du calque `materiaux`. Les chiffres changent d'outil
  (napari 0.10) : 2 pinceau, 3 polygone, 4 remplissage, 1 gomme, 6 déplacement. La légende des numéros est dans le
  panneau de droite. Page suivante et Page précédente changent de pose. Chaque coup de pinceau enregistre la pose. Le
  contraste se règle dans les réglages du calque d'image.
- `controle` écrit des superpositions dans `annotation/<annotateur>/controle/<tier>/` : matériaux en couleur,
  frontières en blanc, pixels du masque sans maillage en magenta. Ce dossier n'est pas publié.
- `finaliser` écrit `materiaux.json` avec la part du masque non couverte par le maillage, pour chaque résolution.
- `accord` sans `--autre` compare un annotateur à la vérité déjà écrite.

## Validation de l'outil (2026-12-14)

- **Sur le banc de synthèse, vérité exacte.** Scène `s03_croisement` (3 matériaux sur 3 couleurs qui se croisent). On
  prend comme « peinture » les vraies cartes du banc sur les 8 poses choisies par `vues` (42, 72, 17, 52, 20, 61, 77,
  34), puis `relever` et `accord`. Résultat : mIoU 1,00 et ARI 1,00 sur les 5,3 millions de pixels purs des 84 poses.
  Par face, 98,7 % de l'aire a la bonne étiquette : les écarts sont aux frontières et sur les 10,7 % de surface
  qu'aucune des 8 vues ne voit. Les 8 vues couvrent 75 % des voxels vus par l'ensemble des 84 poses. La projection
  retrouve exactement les cartes du banc, ce qui valide les conventions de caméra.
- **Sur `rock`, réel.** `uniforme` puis `finaliser` en d8 : 39 s pour les 84 poses, sur un maillage de 16,4 millions de
  faces. 0,017 % des pixels du masque ne sont pas couverts par le maillage. Sur les poses 0, 20, 40, 60 et 83, moins
  de 0,01 % de pixels hors du masque sont couverts par le maillage. Le recalage du maillage sur les images est donc
  bon au pixel près en d8.
- **Interface.** Essai sans fenêtre : chargement des calques, peinture, changement de pose, enregistrement en pleine
  taille et relecture. Elle n'a pas encore servi à une vraie annotation, et son affichage n'a été vu que sur les
  images de calques.
- Tests unitaires : `uv run pytest` dans `donnees/`.

## Limites connues

- **Alignement du maillage et des images.** Mesuré bon en d8 sur `rock` (section précédente). À revérifier en d4, et
  sur un objet brillant.
- **Frontières.** Une erreur d'un ou deux pixels y est inévitable. `purete.png` permet d'évaluer seulement les pixels
  purs, comme sur le banc.
- **Zones jamais vues.** Environ 0,36 % de la surface de `lego` n'est vue dans aucune pose (`docs/martine.md`). Leurs
  étiquettes viennent des voisines et ne comptent pas dans l'évaluation 2D.
- **Pixels sans maillage.** Un pixel du masque de l'objet que le maillage ne couvre pas reçoit 255 et sort de
  l'évaluation.

## Points à trancher

- L'outil de peinture 2D. Proposition, déjà écrite : napari (section « Outil »). À valider après une première vraie
  annotation.
- La propagation aux faces qu'aucune vue peinte ne voit se fait au plus proche voisin dans l'espace. Elle peut
  traverser une paroi mince. Une propagation le long de la surface serait plus juste.
- Le nombre de poses de contrôle (20 proposées) et le seuil d'accord entre annotateurs jugé suffisant.
- La règle pour une différence de matériau soupçonnée mais invisible dans les images (proposition plus haut : ne pas
  la séparer, la noter).
