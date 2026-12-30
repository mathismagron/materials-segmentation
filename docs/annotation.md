# Annotation des matériaux des objets réels

Proposition du 2026-12-14, à valider par la demande de fusion qui l'apporte. Le format des labels et leur publication
sont décrits dans `docs/donnees-partagees.md`. La définition d'un matériau est celle de `PROJET.md` (P1), qui fait foi.

## Annotation avec incertitude (2026-12-26)

Proposition à valider par la demande de fusion qui l'apporte. Elle remplace la procédure plus bas pour les objets à venir.
Les annotations déjà publiées gardent leur format et restent lisibles.

**Pourquoi.** Les annotations rangeaient tout, même ce dont l'annotateur doutait. On ne peut alors rien prouver sur le
réel. Une annotation dit maintenant ce qui est sûr, ce qui ne l'est pas et pourquoi. Mieux vaut une annotation incomplète et
juste qu'une annotation complète et fausse.

### Ce que contient une annotation

- **Des zones sûres**, avec leur matière.
- **Des zones incertaines**, avec la raison du doute et les réponses possibles. Elles sortent de la note.
- **Des finitions** : une zone sûre peut avoir une finition à part (« polie »), dans la même matière.
- **Des variantes admises** : une autre lecture nette de l'objet, fixée avant toute note, la même pour toutes les méthodes.
- **Des paires de points** sur la surface : même matière, même matière mais finition différente, matières différentes, ou je
  ne sais pas. Chacune a un niveau de confiance (`sure` ou `moyenne`).
- **Une fiche courte** (`fiche.md`) : ce qui est sûr, ce qui ne l'est pas, les indices vus et mesurés, les questions.

### Règle des finitions

Choix d'un membre du groupe, le 2026-12-26 : **un même métal, brut à un endroit et poli à un autre avec une limite nette,
fait un seul matériau.** Une différence de finition seule ne sépare donc pas deux matières. La zone polie garde son contour
et sa finition, dans la même matière.

Ce cas sera difficile pour une méthode. La variante admise `finitions_separees` compte chaque finition à part. **Les deux
scores, principal et variante, se donnent toujours ensemble.** « Même métal » reste une supposition quand rien dans les images
ne le prouve, et la fiche le dit. Un vrai doute sur le métal lui-même reste une zone incertaine.

### Règle des tissus

Choix d'un membre du groupe, le 2026-12-26, avant d'annoter `sneakers` : **un même tissu dont le motif de tissage change reste un
seul matériau.** C'est la même logique que pour le métal brut et poli. Chaque motif peut garder sa zone, avec une finition à
part, et la variante `finitions_separees` les compte séparément.

Deux tissus différents, comme les lacets et la maille ajourée de la languette, restent deux matériaux : leur relief fin n'est
pas le même (P1). Quand on ne sait pas si deux zones sont le même tissu, elles sont incertaines ou font l'objet d'une paire.

### Règle des états

Choix d'un membre du groupe, le 2026-12-26 : **une matière reste la même quelle que soit sa couleur, et quel que soit son état :
sale, rayée, usée ou ternie.** Une salissure ou une rayure prend donc la matière qu'elle couvre, sans zone à part.

La règle ne vaut que pour l'état d'une même matière. Une couche posée sur une autre matière, comme une peinture sur du métal, reste
une matière à part, et le métal mis à nu par l'usure en est une autre. C'était l'interprétation de l'annotateur. Le relecteur l'a suivie en
validant `minotaur`, où la couche verte et le bronze nu font deux matières. Quand on ne sait pas si une trace est une salissure ou une autre matière (colle, mastic), la zone est incertaine.

### Format

Tout tient dans le dossier de l'annotateur, `verite/annotation/<nom>/` :

| Fichier | Contenu |
|---|---|
| `zone_faces.npy` | uint8, le numéro de la zone de chaque face. 0 : sans avis |
| `materiaux.json` | la légende d'avant (`materiaux`), plus `zones` et `variantes` |
| `materiau_faces.npy` | déduit des zones, au format d'avant : le numéro de la matière, 255 hors de la note |
| `paires.json` | les paires : point 3D, normale, zone et poses qui voient chaque point, réponse, confiance, auteur, raison |
| `fiche.md` | la fiche |
| `limites.npz` | facultatif : les limites plus fines que le pixel, pour l'affichage de l'atelier (`frontieres.py`) |

```
{"id": 4, "nom": "nervures", "statut": "sur", "matiere": "aluminium", "finition": "polie", "raison": "..."}
{"id": 16, "nom": "axe_de_charniere", "statut": "incertain", "matiere": null, "raison": "...",
 "reponses": [{"texte": "De l'acier", "matiere": "acier"}], "vues": [{"pose": 0, "led": 0, "note": "..."}]}
{"nom": "finitions_separees", "fixee_le": "2026-12-26", "par_finition": true}
{"nom": "plastiques_reunis", "fixee_le": "2026-12-26", "matieres": {"film_plastique": "plastique", "plastique_de_la_coque": "plastique"}}
```

Une variante peut séparer les finitions (`par_finition`), renommer des matières (`matieres`) ou des zones (`zones`). Préférer `matieres` :
la variante reste juste quand la relecture change la matière d'une zone. Une zone incertaine y reste hors de la note.

Dans la vérité publiée, `materiau.png` vaut 255 sur une zone incertaine comme sur un pixel sans maillage. Une carte de plus,
`zone.png`, fait la différence : elle donne le numéro de la zone incertaine, et 0 sur un pixel sans maillage. **Pourquoi
255 dans les deux cas :** les lecteurs de cartes des méthodes gardent `0 < étiquette < 255` (relevé sur leurs branches le
2026-12-26). Une autre valeur, 254 par exemple, passerait pour une matière. `evaluation.py` écarte aussi 255 de lui-même côté
vérité, au cas où un appelant l'oublierait.

### Noter

```
from donnees import notation
notation.noter("martine", "moka_pot", "d8", {pose: carte_predite, ...})
```

Rend, pour la lecture principale et pour chaque variante, l'ARI, le mIoU symétrique, le nombre de groupes, le F-score des
frontières et la part de l'objet notée, puis les paires. Les étiquettes prédites partent de 1, sur tout l'objet. Pour les paires, le score est la moyenne de deux taux, paires à
réunir et paires à séparer : une sortie constante obtient 0,5. Une paire se juge dans chaque pose qui montre ses deux points,
ou une seule fois avec `coherentes=True` si les étiquettes prédites sont les mêmes d'une pose à l'autre.

### Relire une proposition

Une seule commande, depuis `donnees/`, avec `MATERIALS_SEG_DATA` défini :

```
uv run python -m donnees relire moka_pot
```

La page s'ouvre dans le navigateur, avec trois onglets. L'aide (`?`) redonne tout ce qui suit.

1. **Doutes.** Une question à la fois, sur la bonne photo, avec la raison du doute. Un chiffre répond, `0` laisse incertain,
   `Entrée` suit la proposition. La question suivante vient toute seule.
2. **Paires.** Les points A et B sur les photos, et leur couleur sous chaque lampe. `1` pareil, `2` pareil mais finition
   différente, `3` différent, `4` je ne sais pas, et `D` avant de répondre si on n'est pas très sûr. L'avis de la proposition
   ne s'affiche qu'après la réponse, pour ne pas l'influencer. Un avis différent reste marqué en orange.
3. **Peindre.** On choisit une zone et on peint sur la photo. Le trait se pose sur la surface 3D : il se voit aussitôt dans
   toutes les poses. La gomme remet la proposition. On peut créer une zone, changer la matière d'une zone entière ou la rendre
   incertaine.

- La proposition n'est jamais modifiée. Chaque geste s'ajoute à `annotation/<proposition>_relu_<relecteur>/journal.jsonl`,
  avec son auteur et sa date, et il est sur le disque avant que la page ne dise « Enregistré ». La même commande reprend là
  où on s'est arrêté.
- « Valider l'objet » écrit l'annotation relue dans ce même dossier, avec qui a décidé quoi (`decide_par` par zone, `auteur`
  par paire, `modifiees_faces.npy` pour les faces repeintes). Rien n'est publié.
- La vérité ne change qu'ensuite, par `python -m donnees finaliser <objet> <proposition>_relu_<relecteur>`. Cette commande
  refuse une proposition que personne n'a validée. Elle réécrit aussi la fiche : l'état final et les réponses du relecteur d'abord, la
  fiche de la proposition ensuite.
- Avant de finaliser, croiser les réponses aux paires avec la carte. Une paire « même matière » entre deux zones sûres de matières
  différentes est une contradiction : on repose la question, on ne tranche pas à la place du relecteur.
- Une réponse donnée après la validation, par message par exemple, ne modifie pas la relecture. Elle va dans un fichier de
  `donnees/donnees/complements/`, appliqué par `finaliser --complement` (`cloture.py`). Il ne peut changer ni le statut ni la matière d'une
  zone : cela demande une relecture.
- Un seul atelier peut écrire dans une relecture. Le lancer deux fois rouvre le premier.
- Les gestes désignent les zones et les paires par leur numéro. Une proposition refaite sous le même nom est donc refusée si une
  relecture a commencé : lui donner un autre nom.
- Le journal porte le nom du relecteur, ses horaires et ses commentaires. Il reste local et n'entre jamais dans l'archive publiée. Le reste
  du dossier de la relecture non plus, depuis le 2026-12-26 : la vérité finale en reprend tout, sauf les commentaires.
- Première ouverture d'un objet : une à deux minutes de préparation, gardées sous `MATERIALS_SEG_DATA/.donnees/cache/`.
  La découpe de la surface ne dépend que du maillage : une relecture commencée en d8 se reprend en d4.

### Annoter un objet d'un autre jeu

L'atelier ne dépend pas de MARTINE. Un fichier `<jeu>/<objet>/objet.json` décrit les caméras, les images de chaque lumière et le
maillage, sans copier les images (`ObjetLibre`, dans `donnees/donnees/geometrie.py`). Il faut un maillage dans le repère des
caméras. Puis `python -m donnees relire <objet> --jeu <jeu>`.

Si `objet.json` donne aussi la position des lampes (`lumieres`, dans le repère du maillage), `python -m donnees.photometrie
<objet> --jeu <jeu>` mesure la réflectance et la couleur de chaque point de la surface selon l'angle au reflet, en lumière directe.
Cela marche aussi pour MARTINE. C'est la mesure physique simple dont parle la procédure ci-dessous.

Deux autres outils n'utilisent que le scan ou le dessin, sans aucun réseau. `python -m donnees.relief <objet>` mesure le relief fin
(un film lisse, un tissu et un daim s'y distinguent sans couleur). `donnees/contours.py` cale les limites d'un dessin grossier sur les
vraies ruptures de couleur ou de relief.

Pour regarder et dessiner sans l'atelier : `python -m donnees.regarder` montre une pose de près, graduée, avec un dessin ou une annotation par-dessus. `python -m
donnees.dessiner` pose sur la surface un dessin fait sur plusieurs photos, et dit où deux photos se contredisent. `python -m donnees.proposition_dessin <objet>` en fait une
proposition, à partir des dessins de deux annotateurs et d'une légende (`donnees/donnees/dessins/<jeu>/<objet>/`).

### Procédure d'une proposition

1. Regarder les photos sous plusieurs lampes et plusieurs poses, avec le maximum, la médiane et l'écart entre lampes.
2. Faire annoter l'objet séparément par deux annotateurs qui ne voient ni l'annotation existante ni celle de l'autre. Leurs
   désaccords deviennent des mesures à faire, des zones incertaines ou des questions, jamais un vote.
3. Faire chercher les erreurs par un troisième.
4. Ne jamais utiliser les cartes de nos méthodes pour décider : on les noterait avec leurs propres réponses. Une mesure
   physique simple est permise (réflectance selon l'angle, couleur du reflet, relief du scan), si la fiche dit laquelle.
5. Relire, valider, finaliser.

### `moka_pot`, version 2 du 2026-12-26

Dossier `annotation/claude/`, refait par `python -m donnees.proposition_moka_pot`. 19 zones : 10 sûres (aluminium,
plastique noir, laiton) et 9 incertaines, qui font 5 % de la surface du scan. 34 paires. Deux annotateurs indépendants (des agents) s'accordent entre eux sur 99,7 % de la surface que chacun juge sûre. Un
troisième a cherché les erreurs, et ses vingt constats ont été corrigés. Détail, mesures et questions dans sa `fiche.md`.

**Relu et validé par xelema le 2026-12-26**, puis finalisé en d8 comme version 2 et publié le même jour, étiquette `labels-v5`
(commit `ec4e0114` du dépôt Hugging Face). Archive retéléchargée et comparée à la copie locale : 305 fichiers identiques. La
version 1 reste à l'étiquette `labels-v4`. Aucune zone n'est repeinte et les 14 questions sont confirmées, donc les 9 zones incertaines le
restent (1,3 % des pixels). Sur les paires, où l'avis de la proposition était caché, l'accord sur « même matière ou non » est de
33 sur 34. Le seul écart est la paire 19 (deux points de la bague, l'un sur le reflet jaune de la soupape), laissée à « je ne sais
pas », donc hors de la note. Cinq paires passent de « finition différente » à « pareil » (corps, bague, couvercle, bouton) :
seules les nervures gardent une finition à part, et la variante `finitions_separees` reste la seule. Hors des zones
incertaines, 99,7 % des faces ont la même matière qu'en version 1.

Essai des outils de bout en bout le 2026-12-26, sur cet objet, dans une copie à part : relecture dans Firefox (réponses, paires,
peinture, coupure du serveur, reprise, validation), `finaliser` en d8 (1 min 34 s), puis `notation.noter` sur six poses. Une
sortie constante obtient 0 d'ARI et 0,5 aux paires.

### `minotaur` (Bonn), version 1 du 2026-12-26

Une statuette de 10 cm, hors de MARTINE (`docs/autres-jeux.md`). Dossier `bonn2011/minotaur/verite/annotation/claude/`, refait par
`python -m donnees.proposition_minotaur`.

**Relu et validé par xelema le 2026-12-26**, sans rien repeindre, puis finalisé en d8 (`finaliser minotaur claude_relu_xelema --jeu bonn2011`).
Les poils, la marche brune et le dos du cou sont confirmés comme la même couche. Les 11 zones incertaines le restent : 16 % de la surface, 11 % des
pixels. Sur 37 paires, 27 sont notées. Aucune ne contredit la carte. Publié le même jour dans `bonn2011/`, étiquette `labels-v6`.

- Trois matières sûres : la couche verte qui recouvre le métal, le bronze mis à nu par l'usure, le marbre du socle. 17 zones, dont 11
  incertaines qui font 16 % de la surface, surtout l'intérieur creux de la tête. 37 paires.
- La limite entre le bronze et la couche est une usure en dégradé : elle est tracée par la couleur du reflet et celle du fond, et
  devient une zone incertaine là où les mesures hésitent.
- Deux annotateurs indépendants (des agents) s'accordent sur 99,8 % de la surface que chacun juge sûre, si l'on compte le métal cuivré et
  le métal jaune comme un seul. L'un des deux les sépare. Le relecteur laisse le métal jaune incertain, donc hors de la note.
- Trois autres agents ont cherché les erreurs, sur les photos, dans les textes et dans le code.
- Intérêt pour P1 : une même couche du vert vif au noir, une même pierre blanche, noire et brune, et le reflet du bronze dans le
  marbre. Mais la couleur y suit en partie la matière.

### `buddha` (Bonn), version 1 du 2026-12-26

Une statuette de 13 cm en bois peint et doré. Dossier `bonn2011/buddha/verite/annotation/claude/`, refait par
`python -m donnees.proposition_buddha`.

**Relu et validé par xelema le 2026-12-26**, sans rien repeindre, puis finalisé en d8 (`finaliser buddha claude_relu_xelema --jeu bonn2011`).
Tous les rouges sont confirmés comme une seule peinture, et l'éclat du crâne comme du bois. Les 5 zones incertaines le restent : 7 % de la surface,
5 % des pixels. Sur 29 paires, 24 sont notées. Aucune ne contredit la carte. Publié le même jour dans `bonn2011/`, étiquette `labels-v6`.

- Trois matières sûres : la dorure, la peinture rouge, et le bois dans un éclat de 5 mm. 10 zones, dont 5 incertaines qui font 7 % de la
  surface, surtout là où l'or s'écaille plus finement que les photos. 29 paires.
- Point supposé, puis confirmé par le relecteur : tous les rouges sont une seule peinture. Le rouge brillant du genou et de l'arrière de la tête est un peu
  moins bleu que celui du visage.
- Deux annotateurs s'accordent à 99,4 % là où les deux sont sûrs. Deux autres agents ont cherché les erreurs.
- Intérêt pour P1 : une même peinture, mate et brillante. Mais l'or et le rouge se séparent très bien par la couleur seule.

### `sneakers`, version 2 du 2026-12-26

Repartie de zéro, en d4 et avec le scan. Dossier `annotation/claude/`, refait par `python -m donnees.proposition_sneakers` à partir de
`donnees/donnees/dessins/sneakers.json`. Elle remplace la version 1, dont il ne faut pas se servir pour juger une méthode et qui reste à
l'étiquette `labels-v5`.

**Relu et validé par xelema le 2026-12-26**, sans rien repeindre, puis finalisé en d4 :

```
uv run python -m donnees finaliser sneakers claude_relu_xelema --tiers d4 --version 2 --complement donnees/complements/sneakers.json
```

- Publié le même jour, étiquette `labels-v6`. Archive retéléchargée et comparée à la copie locale : 1 139 fichiers identiques.
- **89,7 % de la surface compte dans la note, en 14 matières.** 15 zones incertaines font le reste. Sur 49 paires, 35 sont notées.
- Un seul statut change : **les panneaux jaunes des flancs (3,5 % de la surface) passent en incertain**. Le relecteur y voit sans doute le tissu de la
  pointe, mais peut-être sous une couche de peinture. C'est dommage pour P1, car c'était le même tissu en deux couleurs. Il reste la maille de
  doublure, noire au col et jaune à la languette, que le relecteur confirme.
- **Une contradiction, reposée au relecteur.** La paire 40 disait « même matière » pour le col noir et la semelle intérieure, que la carte sépare. Il
  répond « je ne sais pas ». La carte garde donc deux matières, la paire sort de la note, et une quatrième variante les réunit
  (`doublures_et_semelle`, `donnees/donnees/complements/sneakers.json`).
- La proposition avait 14 matières au lieu de 18 dans la version 1, 31 zones, dont 14 incertaines qui faisaient 7 % de la surface, 49 paires et 20
  questions.
- Trois annotateurs indépendants (des agents) ont dessiné les pièces dans 9 ou 10 poses. Deux dessins coïncident sur 93 % de ce qu'ils couvrent
  tous les deux. Les limites se calent ensuite sur les ruptures de couleur et de relief.
- **Coque du talon, crochet et renfort du premier œillet : une seule matière.** Décision de xelema, le 2026-12-26. Les mesures ne le
  prouvent pas, sans le contredire. Là où le blanc s'arrête, côté intérieur, le plastique translucide dessous brille bien plus : il a sa propre question.
- **Limites recalées** le même jour, à la demande de xelema (`frontieres.py`). Chaque limite se pose au milieu de la transition de couleur vue sur les
  photos, en lumière linéaire, puis se lisse. Avant, elle tombait souvent un pixel trop loin du côté sombre. Six agents ont ensuite contrôlé toutes
  les limites, et leurs corrections sont dans `donnees/donnees/dessins/sneakers_limites.json`. Écart médian entre
  la limite et la couleur vue : 0,09 mm, contre 0,26 avant (un pixel fait 0,24 mm). Il est mesuré sur les photos qui ont servi au recalage, donc il
  dit que le calcul a marché, pas que tout est juste.
- Quatre agents neufs ont cherché les erreurs, dans les limites, les matières, les textes et le code, puis trois autres sur la version
  corrigée. Exemple trouvé au second passage : la coque se prolonge en une fine languette sous la mousse, que tous avaient prise pour de la
  mousse. Chaque remarque a été revue sur les photos avant d'être suivie. Quatre zones dites sûres sont
  devenues incertaines (rayures, logo de la semelle, blocs jaunes, daim de la languette). Ce que personne n'avait dessiné a été
  regardé à part, et mis hors de la note quand on n'y voit rien.
- Trois mesures aident là où l'œil hésite : la hauteur de la marche au bord de chaque pièce (`contours.marche`), le relief fin
  (`relief.py`) et le reflet selon l'angle (`photometrie.py`). Elles ne disent pas si le film et le plastique blanc sont un seul plastique.
- **Quatre variantes fixées avant toute note** : `talon_et_pointe` (les deux tissus blancs n'en font qu'un), `tissus_reunis` (tous les tissus ne font
  qu'une matière), `plastiques_reunis` (film et plastique blanc ensemble) et `doublures_et_semelle` (les deux tissus noirs ensemble).
- Intérêt pour P1 : c'est l'objet où la couleur aide le moins. La même maille y est noire et jaune, et au moins sept matières différentes y
  sont blanches.

### Objets d'OpenIllumination, version 1

Cinq objets, choisis comme nouveaux juges (`docs/autres-jeux.md`). Dossiers `openillumination/<objet>/verite/annotation/claude/`, refaits par
`python -m donnees.proposition_dessin <objet>`. Les fiches donnent les preuves, les doutes et les questions.

- **`obj_13_mushroom` et `obj_05_hedgehog` : relus et validés par xelema le 2026-12-30**, sans rien repeindre, puis finalisés en d8 et publiés le même jour dans `openillumination/`, étiquette
  `labels-v7`. Archives retéléchargées et comparées à la copie locale : 202 fichiers identiques.
- **`obj_04_dolphin` : relu et validé par xelema le 2026-12-30**, après une reprise, sans rien repeindre. Publié le même jour, étiquette `labels-v8`. Archives retéléchargées et comparées à
  la copie locale : 108 fichiers identiques. Quatre matières : velours côtelé, trame nue, feutrine blanche et fil noir brodé.
- **Le fond des sillons d'un velours côtelé est une matière à part des côtes** (choix de xelema) : un tricot nu contre du poil. Comme c'est un seul tissu, fabriqué d'une pièce, la variante
  `velours_d_une_piece` réunit les deux, et les notes se donnent ensemble. La variante `ventre_a_part` sépare le poil écru du poil bleu.
- **Les deux objets de preuve : relus et validés par xelema le 2026-12-30**, finalisés en d8. Leur vérité reste locale, avec une copie de sauvegarde.

- **Deux annotateurs indépendants** par objet (des agents), puis **deux relecteurs neufs**, un pour les limites et un pour les matières et les textes. Les annotateurs trouvent
  les mêmes matières sur les trois objets de développement. Leurs dessins donnent la même matière sur 98 à 99,8 % de ce qu'ils couvrent tous les deux.
- Les relecteurs ont trouvé trois erreurs de fond, corrigées pour tous les objets. Un seuil de couleur mal réglé rendait les pastilles du champignon trop petites de 12 à 17 %. L'ombre
  d'un pli grise le bord des deux tissus qui s'y rejoignent, et décalait la limite de 0,7 mm : la couleur se lit maintenant sous les lampes qui éclairent le mieux chaque
  point (`photos.eclairee`). Et des points sans couleur fiable, au bord des touffes, prenaient la matière du fond.
- **Bandes étroites.** Le fond d'un sillon fait 1 à 2 mm de large. Le maillage reconstruit comble les creux d'environ 1 mm, donc un sillon glissait de 1 à 5 pixels d'une photo à l'autre et
  sa bande était floue. Chaque photo est maintenant recalée endroit par endroit (`recalage --local`, fichier `deformation.npz`), puis la bande est moyennée dans le sens du sillon
  (`donnees/donnees/bandes.py`). Le seuil de couleur est réglé sur la largeur vue
  dans les photos, au passage à mi-hauteur du clair au foncé : sur onze photos qui n'ont pas servi au réglage, neuf bords sur dix tombent à 2 pixels (0,4 mm) ou moins, et l'aire
  des bandes est juste à 3 % près. Réglé à vue, il les élargissait de 39 %. Là où la couleur ne dit rien, sur le ventre, deux annotateurs de plus ont dessiné les sillons, et la ligne est la moyenne de leurs tracés.
- Là où de longs poils recouvrent un tissu ras, aucune photo ne dit où l'un finit : une bande de 2,2 mm sort de la note sur le hérisson.
- **Les deux objets de preuve ne sont décrits nulle part en ligne.** Leur vérité, leurs dessins et leur fiche restent sous `MATERIALS_SEG_DATA/openillumination/`, et `publier` refuse de les
  envoyer (`PREUVES`, dans `donnees/donnees/paquets.py`), jusqu'à ce que la chaîne soit figée.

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

## Brouillons locaux du 2026-12-14

Branche `feat/donnees-partagees`, travail commun aux méthodes. Les six maillages retenus pour l'annotation
ont une étiquette par face. Les deux sphères de calibration ont des masques par vue. Ces hypothèses restent
à relire et ne constituent pas une référence validée. Les données restent hors dépôt.

| Objet | Résolution du brouillon | Faces | Étiquettes proposées et points à contrôler |
|---|---|---:|---|
| `rock` | d8 | 16 406 212 | 1, galet mat |
| Sphères `lambertian` et `specular` | d1 | sans maillage | 1 par sphère, vérifier le contact avec le support |
| `moka_pot` | d8 | 16 470 244 | 3, corps métallique, poignée et bouton, soupape jaune. Contrôler la charnière et la bague |
| `plate` | d8 | 65 893 342 | 1, émail commun à tous les motifs. Dessous à confirmer |
| `sneakers` | d4 | 28 020 517 | 10 hypothèses de trames ou finitions. Vérifier les lacets, la languette, les renforts, le talon et les regroupements possibles |
| `lego` | d8 | 10 638 422 | 2, plastique opaque et transparent. Contrôler les bords des pièces transparentes |
| `straw_hat` | d8 | 31 601 679 | 2, tressage et ruban. Vérifier les liserés |

Les photos d4 de `sneakers` montrent aussi des parties vertes, jaunes et noires. La mention « toutes blanches »
du socle est à revoir. Les trames et les reflets restent les critères de séparation. Pour `lego`, le tableau
suit la règle de cette proposition sur les transparents. Le groupe doit encore clarifier la mention « un seul
groupe » du socle avant toute évaluation.

### Reproduire et corriger

Depuis `donnees/`, avec les objets de [MARTINE 4.0](https://doi.org/10.7910/DVN/2BEPEH) déjà téléchargés
et `MATERIALS_SEG_DATA` défini, choisir les noms à recalculer. La première commande réécrit les brouillons.
Les deux suivantes permettent de contrôler puis de peindre une copie dans un dossier distinct.

```
uv run python -m donnees.preannotation_objets rock plate lego moka_pot straw_hat sneakers lambertian specular
uv run python -m donnees controle sneakers preannotation --tier d4 --poses 0 8 20 24 44 56 64 68
uv run --extra peinture python -m donnees annoter sneakers relecture --tier d4 --poses 0 8 20 24 44 56 64 68 --depuis-3d preannotation
```

- Sous `martine/<objet>/verite/annotation/preannotation/`, lire `materiaux.json` pour la légende et les doutes.
  Les identifiants de `materiau_faces.npy` suivent cette légende. Sur les objets traités par vote,
  `faces_eloignees.npy` indique les centres éloignés de plus de trois tailles de pixel des échantillons.
  Pour les règles appliquées directement au maillage ou aux points de référence, ce tableau est faux partout.
- `--depuis-3d preannotation` charge les faces de la source et reprend sa légende. Les poses déjà peintes
  dans le dossier cible gardent la priorité. Pour corriger, utiliser un nom distinct comme `relecture`.
  Sans nom après `--depuis-3d`, on reprend ses propres faces comme auparavant. Avant `relever`, enregistrer
  assez de poses pour couvrir l'objet, car cette commande recalcule tout le maillage depuis la peinture.
  Une correction guidée ne compte pas comme seconde annotation indépendante.
- Les sphères sont à part sous `martine/calibration/spheres/<nom>/verite/annotation/preannotation/d1/view_XX.png`.
  Les masques convertis donnent 0 pour le fond et 1 pour la sphère. Les 20 vues de chaque
  sphère ont été comparées à `sphere.json`. Le débordement extérieur maximal estimé est de 3,57 pixels
  pour la mate et 4,01 pour la brillante. Ce contrôle géométrique ne garantit pas la précision du bord.

### Contrôles et limites

Le premier essai sur la cafetière (commit `9e55b40`) confondait les reflets du plastique avec l'aluminium.
La coupe du scan selon l'axe du fond et le profil de la poignée remplace ce classement. Les limites en mm
sont propres à ce scan. Sur le chapeau, la trame du ruban diffère du tressage. Sa chromaticité aide à tracer
ses limites sur 15 vues. Sur la chaussure, huit vues d4 sont tracées par polygones. Les dos de triangles et
les incidences rasantes sont écartés du vote. Les paramètres et tracés sont dans `donnees/donnees/surfaces.py` depuis la racine.

Contrôle visuel local sur 20 poses par objet, 21 pour le chapeau et la chaussure, avec les LED 2, 11, 20 et 27.
La commande `controle` utilise le maximum sur les 30 LED. Les 169 030 416 faces portent toutes une étiquette
de leur légende. Cela vérifie la couverture, sans mesurer la justesse des matériaux. Sur `sneakers`, 3,90 %
des faces sont éloignées des échantillons. En pose 68, 10,76 % des pixels du masque n'ont aucune intersection.
En pose 56, environ 8,77 % touchent un dos de triangle. La projection ordinaire montre alors la matière
de la paroi opposée. Examiner ces zones avant d'utiliser cet objet pour mesurer les performances.

Suite du 2026-12-14, à la charge du groupe. Relire les hypothèses, faire les annotations indépendantes prévues
pour `moka_pot` et `sneakers`, puis décider des regroupements avant de finaliser et de publier.


## Règles d'annotation

Elles appliquent P1. En cas de désaccord, `PROJET.md` gagne.

- Deux zones sont du même matériau si elles réagissent de la même façon à la lumière (reflets, rugosité, caractère
  métallique), quelle que soit leur couleur diffuse.
- Un motif imprimé ou une peinture de même finition ne change pas le matériau. C'est de la couleur.
- Un relief fin différent (trame d'un tissu contre caoutchouc lisse) fait deux matériaux, même si aucun ne brille.
- Deux métaux dont le reflet a une couleur différente font deux matériaux.
- Une rugosité qui varie dans l'espace, comme les veines du bois, reste un seul matériau.
- Un même métal, brut ici et poli là, reste un seul matériau, même avec une limite nette. On garde deux zones et deux
  finitions (« Règle des finitions »).
- Le reflet d'une pièce dans une autre n'est pas une matière. Il glisse sur la surface quand la caméra tourne.
- Une partie transparente ou translucide est un matériau à part entière.
- On annote d'après ce qu'on voit sous les LED, pas d'après ce qu'on sait de l'objet. Une différence qu'on soupçonne
  sans la voir dans aucune image n'est pas séparée : elle est notée dans les doutes de `materiaux.json`.
- Tout cas douteux devient une zone incertaine, avec sa raison, et le groupe le tranche, jamais l'annotateur seul.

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

## Atelier de peinture et revue des désaccords (2026-12-14)

Remplace napari pour peindre, jugé trop peu intuitif par le premier relecteur. L'atelier tourne dans le navigateur, sans
dépendance de plus. La correction d'une pré-annotation se fait en deux temps, et le second n'est pas automatique.

**1. Peindre quelques vues.** Depuis `donnees/`, avec `MATERIALS_SEG_DATA` défini :

```
uv run python -m donnees peindre moka_pot alice --depuis preannotation --poses 50 1 69 21
```

Sans `--poses`, l'atelier prend les 4 poses qui voient le plus de surface. Avec `--depuis`, chaque pose s'ouvre sur la
projection de la pré-annotation, à corriger. Outils, comme dans un logiciel de retouche :

- `B` pinceau, `E` gomme (« sans avis »), `L` lasso polygonal (un clic par sommet, `Entrée` ou double-clic ferme),
  `O` lasso libre, `G` pot de peinture (remplace une zone d'un seul tenant), `I` pipette, `H` ou `Espace` main
- `1` à `9` ou clic dans la liste : matériau. Un champ ajoute un matériau à la suite de la légende
- molette : zoom, `0` : ajuster, `V` : maximum, minimum, écart (reflets) ou une LED, `←` `→` : LED suivante
- panneau de calques, chacun avec un œil et une opacité : trait en cours (à 0 % pour peindre sans voir le trait, seul
  le contour du pinceau reste), étiquettes (contours seulement, ou pâlir ce que l'annotateur n'a pas touché),
  pré-annotation d'origine en lecture seule, image 2 avec un mode de fusion (normal, superposition claire, produit,
  différence...) et image de base avec luminosité et contraste. Chaque image se choisit parmi maximum, minimum, écart
  et une LED
- `C` contours seulement, `X` étiquettes, `R` pré-annotation d'origine
- `Ctrl+Z` et `Ctrl+Y`, `Ctrl+S`, `Page suiv.` et `Page préc.` (enregistrent la pose)

Chaque pose donne `pose_KK.png` (étiquettes) et `pose_KK_touche.png` (pixels peints ou gommés par l'annotateur, par
opposition aux pixels de la pré-annotation laissés tels quels).

**2. Revue, par un relecteur.** La peinture n'est pas parfaite et la pré-annotation non plus. Personne ne les fusionne
à l'aveugle : un relecteur (un membre du groupe, ou Claude à sa demande) regarde chaque désaccord et décide.

```
uv run python -m donnees revue-preparer moka_pot alice --depuis preannotation
uv run python -m donnees revue-vignette moka_pot alice 50-3
uv run python -m donnees revue-appliquer moka_pot alice
```

- `revue-preparer` découpe, dans chaque vue peinte, les pixels où peinture et pré-annotation diffèrent en régions
  numérotées (`50-3` : région 3 de la pose 50). Il écrit sous `annotation/alice/revue/` une planche par pose (photo,
  pré-annotation, peinture, régions détourées) et `decisions.json`, où chaque région attend une décision.
- `revue-vignette` agrandit une région sous le maximum, le minimum et l'écart des LED.
- Le relecteur remplit pour chaque région `decision` (`peinture`, `preannotation` ou le nom d'un matériau), `portee`
  (`locale` : les faces vues par la région, `zone` : toute la zone d'un seul tenant de la pré-annotation qui la
  contient, sans franchir d'arête vive, de changement d'apparence ni de surface que la peinture confirme) et `raison`.
- `revue-appliquer` part de la pré-annotation, n'y change que ce que les décisions demandent, et écrit
  `alice_revu`. Il refuse tant qu'une région n'a pas de décision.
- Champ facultatif `distance_max_mm` : ne garde que les faces proches d'une partie déjà de ce matériau. À mettre sur
  les déplacements de frontière. Sans lui, les pixels d'une région qui débordent d'une petite pièce touchent la
  surface derrière elle et y créent des îlots, visibles depuis d'autres poses (cas de la soupape de `moka_pot`).

Revue de `moka_pot` (2026-12-14) : peinture de xelema sur les poses 1, 21 et 50, en partant de `preannotation`, revue
par Claude. La peinture était d'accord avec la pré-annotation à 99,7 %. 7 régions de désaccord, toutes des frontières
de quelques pixels :

| Région | Peinture contre pré-annotation | Décision | Raison |
|---|---|---|---|
| 01-1, 21-1, 21-2 | aluminium contre plastique | peinture, 1 mm | bas de la charnière, brillant : du métal |
| 01-2 | plastique contre aluminium | peinture, 1 mm | à droite de la charnière, texture sombre et rugueuse de la poignée |
| 21-3, 50-2 | laiton contre aluminium | peinture, 1 mm | bord jaune de la soupape, que la pré-annotation décalait |
| 50-1 | plastique contre aluminium | pré-annotation | la bande couvre le bord de la charnière, avec des reflets de métal poli |

Résultat `xelema_revu` : 0,13 % de l'aire change. Accord avec la peinture : 99,91 %, 99,86 % et 99,71 % sur les poses
1, 21 et 50. Contrôle sur les poses 29, 34 et 77, non peintes : cohérent. Une première application sans limite de
distance laissait des stries de laiton à droite de la soupape, d'où `distance_max_mm`.

Finalisé en d8 et publié le 2026-12-14 : `finaliser moka_pot xelema_revu --tiers d8 --relecteur claude`, puis
`martine/moka_pot/verite.tar` sur le dépôt Hugging Face (206 fichiers, 106 Mo, avec la pré-annotation, la peinture et
les décisions), étiquette `labels-v1`. Archive retéléchargée et comparée à la copie locale : identique. 0,03 % des
pixels du masque ne sont pas couverts par le maillage. Doutes notés dans `materiaux.json` : le bouton du couvercle
(rangé en plastique noir), la bague du milieu et la charnière (rangées en aluminium, peut-être de l'acier). Le
relecteur est Claude, pas un second membre du groupe comme le prévoit la procédure.

Revue de `sneakers` (2026-12-14) : peinture de xelema sur les poses 8 et 26, en d4. La V4 (`donnees/SNEAKERS.md`)
a été calculée à partir de ces deux poses, donc la comparaison ne vaut pas validation indépendante. xelema a choisi
de garder la V4 telle quelle, sauf gros problème. `revue-preparer sneakers xelema --depuis preannotation_v4 --tier d4`
donne un accord de 98,87 % en pose 8 et de 99,43 % en pose 26, sur 100 régions et 20 392 pixels. Les deux plus
grandes régions (15 075 pixels) sont l'intérieur de la chaussure, peint en doublure, où le scan n'a pas de face.
Les autres sont des liserés de 300 pixels au plus. Contrôle à l'œil des poses 0, 44, 56 et 68, non peintes : pas
d'erreur visible, hors des trous du scan à l'intérieur. Aucune décision de revue n'a donc été appliquée.

Gros problème trouvé, dans `finaliser` et pas dans la V4 : la projection ne tenait pas compte de `ignorer_dos`. Un
rayon qui traverse un trou du scan touche le dos de la paroi opposée et en aurait pris la matière. Corrigé le
2026-12-14 : `finaliser` lit `ignorer_dos` dans la légende de l'annotateur, et ces pixels restent à 255. Les objets
déjà publiés n'ont pas ce réglage et ne changent pas. Les estimations 2D de la V4 dans ces trous restent sous
`annotation/preannotation_v4/complements/`, hors de la vérité.

Finalisé en d4 le 2026-12-14 : `finaliser sneakers preannotation_v4 --tiers d4 --relecteur claude`, en 3 min 20 s.
84 cartes, 16 matières actives sur les faces et les points de vérité. 4,63 % des pixels du masque restent non
couverts (255), surtout l'intérieur de la chaussure. Publié le même jour : `martine/sneakers/verite.tar` (0,32 Go)
et la copie de MARTINE en d4, étiquette `labels-v3`. Archives retéléchargées et comparées à la copie locale :
identiques.

Relecture de `plate` et `straw_hat` : xelema confirme le 2026-12-16 que les deux préannotations du 2026-12-14 ont été
relues et sont correctes. Aucune correction. Dans leur `materiaux.json` : version 1, relecteur xelema, doutes gardés
(dessous de l'assiette jamais vu, couture et liserés du ruban rangés avec le tissu). Publié le même jour, commit
`b91ce88a` du dépôt Hugging Face, étiquette `labels-v4`. Avant la modification, les deux archives reconstruites depuis
la copie locale avaient la même taille que celles du dépôt. Comme pour `moka_pot`, un seul relecteur : l'accord entre
deux annotateurs n'est pas mesuré sur ces objets.

Essais du 2026-12-14 :

- Atelier, dans le navigateur intégré, sur `s03_croisement` : lasso polygonal, pinceau, annulation, enregistrement,
  changement d'image et de pose.
- Revue sur `s03_croisement`, pré-annotation faussée exprès (une zone de 17 % de l'aire et 25 taches de 4 mm), 3 vues
  corrigées : 45 régions. Décisions écrites à la main, `zone` pour les trois grandes régions et `locale` pour les
  taches. mIoU 0,708 avant, 1,000 après, sur les pixels purs des 84 poses. Une première version de `zone`, qui
  franchissait les surfaces confirmées par la peinture, donnait 0,512 : d'où la règle ci-dessus.
- Revue sur `moka_pot` (16 millions de faces), une vue et une région simulée : préparation en 18 s, application en
  25 s. La mesure de l'apparence sur les 84 poses prend environ 2 min la première fois, puis reste en cache sous
  `MATERIALS_SEG_DATA/.donnees/cache/`.

## Outil napari (première version)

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
- **Taille des retouches.** Une retouche se pose sur des cellules de la surface, de 0,2 mm sur `moka_pot`. Les limites que
  personne ne repeint gardent la précision du maillage.
- **Zones jamais vues.** Environ 0,36 % de la surface de `lego` n'est vue dans aucune pose (`docs/martine.md`). Leurs
  étiquettes viennent des voisines et ne comptent pas dans l'évaluation 2D.
- **Pixels sans maillage.** Un pixel du masque de l'objet que le maillage ne couvre pas reçoit 255 et sort de
  l'évaluation.

## Points à trancher

- L'outil de peinture 2D. napari a été jugé peu intuitif. L'atelier dans le navigateur le remplace, à valider après
  une première vraie annotation.
- La propagation aux faces qu'aucune vue peinte ne voit se fait au plus proche voisin dans l'espace. Elle peut
  traverser une paroi mince. Une propagation le long de la surface serait plus juste.
- Le nombre de poses de contrôle (20 proposées) et le seuil d'accord entre annotateurs jugé suffisant.
- La règle pour une différence de matériau soupçonnée mais invisible dans les images (proposition plus haut : ne pas
  la séparer, la noter).
