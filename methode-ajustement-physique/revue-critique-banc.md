# Segmentation par matériau sous plusieurs éclairages

**Revue du 2026-12-13.** Proposition à discuter. Code examiné au commit `0ca12c4` de
`methode/ajustement-physique`. Les résultats de segmentation cités viennent du
[suivi expérimental](TRACKER.md), en particulier d'E010, E013, E015, E016 et de la relecture du
2026-12-13. Le contrôle E022 porte sur des rendus Blender. Il mesure la détection des reflets aux positions
prévues, sans produire de segmentation.

## Recommandation

Garder E016 comme référence, sa correction photométrique et son graphe. Tester d'abord si des **reflets
rares, regroupés sur une petite zone et rapportés aux occasions de les voir**, permettent de tracer une
frontière de matière. Faire le test sur une vue, puis enrichir les mêmes zones avec d'autres vues. Attendre
ce résultat avant de consacrer du calcul à un encodeur ou à un nouvel ajustement de géométrie.

Le [socle](../PROJET.md) demande de regrouper un plastique peint en deux couleurs et de séparer deux
finitions de même teinte. La couleur d'un reflet métallique et le relief fin comptent. La rugosité peut
varier à l'intérieur d'un même matériau. La sortie doit couvrir toute la surface avec un nombre de
matériaux estimé. Une carte de confiance peut indiquer les points où le voisinage a décidé.

**Le cas décisif est une frontière sans indice de couleur ni arête géométrique.** Séparer deux objets
disjoints, même correctement, laisse encore ouverte la question de la localisation de cette frontière.

## Nouveau contrôle sur les rendus Blender

Sur `s01`, une sphère de couleur uniforme est divisée en deux moitiés de même aire, l'une mate, l'autre
brillante. Pour chaque LED et chaque vue testée, on calcule où tomberait le reflet d'un miroir. On vérifie
si le même pixel près de cette position dépasse trois fois le fond local dans les deux demi-rendus.
Les étiquettes servent ensuite à compter les résultats par finition. Détails et commandes dans E022.

| Zone de la sphère | Pics confirmés / positions testées | Rapport médian au fond local |
|---|---:|---:|
| Moitié brillante | 253 / 253 | 37,12 |
| Moitié mate | 0 / 48 | 1,01 |

Sur 360 couples vue et LED de douze poses, 11 fonds nuls et 48 positions valides dans la bande proche de
la frontière sont écartés. **Seulement quatre des douze poses offrent des mesures des deux côtés hors de
cette bande.** Les pics séparent les deux finitions là où on sait les chercher. Il reste à trouver le contour
et à étiqueter les zones non couvertes sans le plan de coupe. Sur les témoins `s00`, on détecte un pic
dans 349 cas sur 349 sur la sphère brillante, aucun sur 349 sur la mate. À mi-hauteur, 252 des 349 pics
du vernis ne couvrent qu'un pixel. Les images sont des EXR bruts, la géométrie est connue et les deux
demi-rendus ont des graines différentes. Le résultat ne mesure pas la performance sur MARTINE.

La figure `runs/E022_controle_pics/couverture.png` (positions miroir en une et douze vues, avec les deux finitions
en fond) n'est pas versionnée, car `runs/` est ignoré.

La carte est générée localement avec `python figure_pics.py` après les deux commandes de calcul d'E022.
La pose 70 est une illustration choisie pour montrer les deux zones. Le fond représente la vérité terrain.

## Ce que les résultats antérieurs permettent d'affirmer

| Observation du suivi | Conséquence pour la suite |
|---|---|
| E010, simulation sur `rock`, ARI sur tous les points de 0,02 avec une vue et 0,84 avec 84 vues | Rapporter une vraie expérience à une vue, avec les seules images de cette pose. Projeter le résultat multi-vues sur une image ne répond pas à la question. |
| E016, 11 scènes simulées à trois matériaux, ARI moyen de 0,975. Sur neuf scènes hors famille, 0,563 et le bon nombre dans 4 cas | Isoler l'effet du modèle de réflectance. Les résultats sur les simulations proches du modèle surestiment ce qui est acquis. |
| E016, un candidat à reflet net améliore le coût d'au moins 20 % sur 4 % des points de la boule vernie et aucun de la sphère mate | Le signal existe. Sa répartition spatiale et sa stabilité restent à mesurer. |
| Les sphères sont fusionnées. En imposant deux groupes sur le chemin d'élagage, un même groupe couvre 62 % de la mate et 83 % de la brillante | Baisser le seuil seul ne rétablit pas la bonne partition. |
| E016, `moka_pot` donne deux groupes, ARI de 0,08, puis 0,10 à la relance avec moins de points | [L'annotation géométrique d'origine](https://github.com/mathismagron/materials-segmentation/blob/0ca12c45d62169b3ace0a50169efe3ee7b887484/methode-ajustement-physique/matseg/etape_c.py#L73) utilisait des seuils spatiaux. Elle a été remplacée le 2026-12-15 par les labels relus (`labels_2` et `labels_3`, Q19) pour la notation. |

Les sphères ont aussi servi à régler l'échelle et la couleur des LED. Elles restent un contrôle de mise au
point. Pour tester la généralisation, réserver un autre objet. Sur `moka_pot`, réussir à isoler le plastique
noir pourrait s'expliquer par la couleur seule. Comparer à cette référence et tester aussi des surfaces de même
couleur. L'identification physique du métal est un diagnostic interne. La justesse de la partition est l'objectif.

## Trois points à corriger ou contrôler avant de comparer les méthodes

### 1. Une vue peut n'apporter aucun point à la recherche des matériaux

Dans [calcul.py](https://github.com/mathismagron/materials-segmentation/blob/0ca12c45d62169b3ace0a50169efe3ee7b887484/methode-ajustement-physique/matseg/calcul.py#L526), seuls les points ayant au moins 30 mesures valides après filtrage
proposent des matériaux. Une vue MARTINE fournit au maximum 30 mesures. Aux 40 poses où deux LED sont
exclues, **aucun point ne peut en fournir plus de 28**. Ailleurs, une seule mesure écartée suffit à exclure
ce point de cette étape. Les mesures saturées peuvent ensuite intervenir comme bornes. Elles ne comptent
pas dans ces 30 mesures. Le [résidu du diffus](matseg/calcul.py#L101) a aussi un minimum de 30, avec un
filtrage différent.

C'est une limite de la réutilisation directe de la chaîne multi-vues. L'étape à une vue reste à construire.
Proposer les candidats à partir d'un ensemble de points aux orientations variées, avec un ajustement du
diffus individuel. Tester le rang et le conditionnement de l'ajustement, le bruit et la couverture angulaire.
Prévoir un résultat explicite en l'absence de signal, avec étiquettes propagées et confiance faible. Un
panneau plan vu sous des angles presque identiques peut rester ambigu même avec mille pixels.

Pour P8, isoler les conventions de [lecture de MARTINE](https://github.com/mathismagron/materials-segmentation/blob/0ca12c45d62169b3ace0a50169efe3ee7b887484/methode-ajustement-physique/matseg/mesures.py#L83) dans son chargeur.
Tester le calcul en permutant les LED et leur calibration ensemble, puis en retirant des LED et en changeant
de dispositif. Seule la permutation doit laisser le résultat inchangé à l'arrondi près.

### 2. La règle A pénalise fortement les petites zones

[D'après l'énergie utilisée](matseg/chaine.py#L118), si tous les points ont le même nombre de mesures,
si seul un groupe de fraction `p` change à son retrait et si on néglige les frontières, le coût de retrait
normalisé est `p × moyenne(log(C_sans / C_avec))` sur ce groupe. Le seuil 0,047 impose donc les rapports
géométriques moyens suivants pour le conserver.

| Part des points | Rapport minimal des coûts sans et avec le groupe |
|---:|---:|
| 50 % | 1,10 |
| 10 % | 1,60 |
| 3 % | 4,79 |

Ces valeurs viennent de `exp(0,047 / p)`. Ce sont des ordres de grandeur sous hypothèses, sans nouvelle
mesure de performance. Supprimer une frontière économise en plus son coût si les deux côtés fusionnent.
E016 retrouve déjà la tache simulée à 3 % quand deux groupes sont imposés. La règle B conserve la tache
mais sur-segmente l'aluminium. Comparer les propositions localement sur des données réservées avant de
conserver une séparation. Vérifier également si le bon candidat existe **avant** l'élagage. La grille
n'en retient que six au maximum et leur présélection utilise une autre fonction de coût que la coupe.

### 3. La largeur d'un reflet peut être inférieure à celle d'un pixel

Dans [Cycles 4.2.8](https://github.com/blender/blender/blob/v4.2.8/intern/cycles/kernel/svm/closure.h#L158),
le paramètre GGX isotrope vaut `α = rugosité²`. La [grille de la méthode](matseg/ajustement.py#L18)
couvre de 0,01 à 0,8. Le vernis de `s00_sphere_brillante` et le reflet net de `s06a` ont une rugosité de
0,05, soit α = 0,0025. L'émail de `s07` donne α = 0,0064. Ils sont sous la borne basse. Le mat de `s06a`
à 0,90 donne 0,81, juste au-dessus de la borne haute.

Pour le vernis, la [demi-largeur à mi-hauteur du terme D](matseg/dome.py#L22) vaut environ 0,092° en
angle normale-bissectrice, contre 0,369° au bas de la grille. Sur la sphère synthétique de rayon 50 mm,
près du centre projeté, la normale change d'environ **0,55° par pixel** en d8. Estimation au premier
ordre avec la distance médiane au centre de 715,4 mm et la focale de 1 389,6 pixels, soit
`(715,4 − 50) / (50 × 1 389,6)` radians. Cette comparaison d'échelles ne prédit pas la largeur mesurée
dans les images. Il faut tenir compte de l'intégration sur le pixel, du filtrage et des erreurs de normale.

Comparer trois variantes à données égales. Garder la grille actuelle, puis l'étendre seule, puis intégrer
le reflet sur l'empreinte du pixel et l'incertitude de normale. Conserver les mesures saturées comme bornes
quand on dispose du masque de saturation. Vérifier sur la sphère mate que le traitement n'invente pas de pics.

## Ce que testent les douze scènes

Le banc contient 84 poses et 30 LED par scène. Le script de rendu prévoit deux demi-rendus par pose
avec des graines différentes. Les différences entre moitiés renseignent sur le bruit de rendu. Elles ne
reproduisent ni le bruit du capteur ni une nouvelle direction d'éclairage.

Pour Q5, les journaux fournis dans `synthetic/cluster/journaux/` indiquent 325 à 570 secondes de rendu par
scène sur L40S pour les onze scènes terminées à 4 096 échantillons, soit 4 497 secondes cumulées hors
attente et archivage. Le relevé du bol à 65 536 échantillons s'arrête après 40 poses. Sa durée finale
reste inconnue dans cette copie. Ces temps ne couvrent ni l'entraînement ni l'évaluation de la méthode.

| Scènes | Test à faire | Erreur à surveiller |
|---|---|---|
| `s00` mate et brillante | Une matière sur chaque sphère seule, deux quand elles sont réunies | Utiliser l'identité de la sphère comme raccourci. Comparer aussi deux moitiés d'une même sphère. |
| `s01` | Deux matières sur une même sphère, couleur uniforme, surfaces à parts égales | Tracer la coupure à partir de la triangulation. Échantillonner uniformément en aire, masquer les attributs de vérité et contrôler après remaillage. |
| `s02a/b/c` | Taches de 3,00 % et 10,00 %, bande de 2,39 % de l'aire | Mesurer l'IoU du petit matériau et sa précision, y compris si aucun groupe ne lui est attribué. |
| `s03` | Distinguer trois matières, chacune en deux couleurs | Toutes les frontières de matière changent aussi de couleur. |
| `s04`, `s05` | Une seule matière malgré les facettes colorées ou le relief de `rock` | Fragmentation due aux normales, à l'orientation ou à l'albédo. |
| `s06a`, `s06b` | Séparer or et acier à rugosité identique, conserver une matière quand la rugosité varie de 0,25 à 0,45 | Confondre variation lisse et changement de matière. |
| `s07` | Intérieur et extérieur d'un bol, matériaux différents | Relier les deux parois avec les voisins en distance 3D. Comparer avec un voisinage sur la surface. |

**Contrôle direct de `s03`.** Sur le maillage, 1 159 arêtes séparent deux matériaux et 1 940 arêtes
séparent deux couleurs. Les 1 159 premières font toutes partie des secondes. En longueur, un détecteur
idéal des bords d'albédo aurait un rappel de 100 % et une précision de 57,9 % sur les bords de matière.
Ce calcul utilise la vérité des faces. Il ne donne aucun score sur les photos. La scène teste bien la
fusion de couleurs différentes. Elle ne suffit pas à démontrer l'indépendance à la couleur.

Garder `s03` et ajouter, sur le même support, une version à albédo uniforme et une version où les frontières
de couleur traversent les matières indépendamment de leurs limites. Éviter la simple permutation des trois
noms de couleur, qui conserve les contours. Garder les reflets métalliques fixes. Sur les mêmes points, comparer
l'ARI entre prédictions après recoloration **et** l'ARI face à la vérité pour chaque variante. Une partition
constante est parfaitement stable même quand elle est fausse. Mesurer séparément les frontières de matière
seules et les fausses frontières sur les changements de couleur seuls.

Le banc ne contient pas de paire contrôlée « trame en relief contre motif imprimé » ni de test de transmission.
Le complément le plus utile pour `sneakers` serait un même motif, une fois dans l'albédo et une fois en relief.
Comparer la variation locale des normales photométriques autour du maillage lissé, dans le plan tangent et à
plusieurs échelles en millimètres. Contrôler les coutures et les plis. Garder l'étiquette obligatoire même
pour une surface transparente, avec une confiance distincte.

## Alternative à tester, par ordre de coût

1. **Mesurer les occasions de voir un reflet.** À chaque point, conserver la correction des LED et le
   masque de visibilité. Estimer le diffus hors du pic. Pour plusieurs largeurs de reflet, estimer la
   probabilité que la normale et l'empreinte du pixel placent chaque mesure près de la bissectrice
   lumière-vue. Déterminer ces occasions à partir de la géométrie avant de regarder l'intensité.
2. **Comparer des voisinages qui se chevauchent.** Sur une vue, travailler à plusieurs rayons dans le masque
   en respectant les ruptures de profondeur. En 3D, prendre des disques sur la surface. Compter les excès
   positifs au-dessus du bruit parmi les occasions comparables, et le taux de fausses alertes hors reflet.
   Garder aussi la largeur et la couleur calibrée des excès. Une zone peu exposée apporte peu de poids.
   Un excès isolé peut venir d'une inter-réflexion. Vérifier qu'il se reproduit sur des groupes de poses
   indépendants quand ils existent.
3. **Proposer des frontières locales et les vérifier.** Sur une partie des mesures, comparer l'hypothèse
   d'un profil commun à celle de deux profils. Figer les régions et les paramètres, puis comparer leurs
   prédictions sur des blocs réservés, équilibrés en angles. Réserver des LED à une vue, des poses en
   multi-vues. Si la couverture est insuffisante, reporter ce manque de preuve. Étalonner les fausses
   scissions sur des zones homogènes de tailles et de couvertures comparables. Mesurer l'apport sur les
   petites zones à taux de fausses scissions égal. Un meilleur résidu prédictif ne suffit pas si le modèle
   fragmente toujours une matière homogène.
4. **Réunir les zones compatibles, même disjointes.** Deux plages de même plastique peuvent être séparées
   par du métal. Partager des profils entre régions compatibles, puis appliquer le graphe pour régulariser les
   frontières. Le nombre de profils distincts donne le nombre de matériaux. Sur le bois, comparer une
   rugosité locale variable autour d'un profil commun à une vraie rupture de finition. Deux lobes au même
   point et une variation de rugosité d'un point à l'autre représentent deux phénomènes différents.
5. **Comparer à coût maîtrisé.** Tester successivement E016, l'ajout du signal de pics, puis le changement de
   décision sur le nombre de groupes. Sur chaque variante, afficher les candidats, la partition à nombre
   imposé pour le diagnostic seulement et la partition libre pour le résultat. Comparer à un seul groupe,
   à la couleur, à une signature angulaire simple et à SAMa. Mesurer l'ARI, la mIoU avec groupes sans
   correspondant pénalisés, le nombre de matériaux, les bords et l'IoU minoritaire. Agréger par objet et
   rapporter aussi les zones peu observées. En 3D, pondérer par l'aire.

**Critère de poursuite proposé.** La variante doit mieux localiser la séparation de `s01`, garder les
témoins homogènes en un groupe et améliorer l'IoU minoritaire à nombre libre, sur des poses ou variantes
indépendantes du réglage. Si le signal échoue sur les sphères, revoir d'abord les mesures et la calibration.
S'il réussit sur les sphères mais échoue sur `s01`, regarder l'échelle spatiale et le graphe. S'il fonctionne
à nombre imposé seulement, concentrer l'effort sur la sélection des groupes. Figer les critères chiffrés
avant les essais. Réserver ensuite un objet réel annoté et un second dispositif.

### Place des autres pistes

- **SAMa.** La [page des auteurs](https://mfischer-ucl.github.io/sama/) donne accès au code et au modèle.
  La méthode part d'un clic et de vues RVB avec profondeur. Pour une comparaison automatique, fixer un
  protocole de clics sans vérité terrain et compter son coût. La concaténation directe des similarités
  avec les paramètres physiques fait entrer la couleur dans la décision. Le socle l'autorise depuis le 2026-12-15
  (P1), et S30 prévoit d'en mesurer l'apport. Attendre la réponse à Q13 avant d'utiliser
  un segmenteur pré-entraîné pour proposer des régions dans la méthode.
- **Encodeur appris.** Si les mesures séparent les matières mais que GGX échoue hors modèle, essayer un
  petit modèle de similarité de deux zones. Lui donner les observations et angles comme un ensemble sans
  ordre, avec changement de dispositif et d'albédo à l'entraînement. Réserver des objets et familles de
  réflectance entiers au test. Comparer à la signature manuelle avant toute extension.
- **Géométrie.** Partir du maillage donné, puis mesurer l'effet de normales perturbées, d'un décalage de
  projection et du lissage. La reconstruction complète et l'intégration en rendu inverse peuvent attendre
  un gain démontré sur la segmentation.
- **Précédents.** [Chung et al.](https://openaccess.thecvf.com/content/CVPR2025/papers/Chung_Differentiable_Inverse_Rendering_with_Interpretable_Basis_BRDFs_CVPR_2025_paper.pdf)
  pondèrent les erreurs de rendu pour les reflets rares. [Wiersma et al.](https://svbrdf-uncertainty.github.io/)
  étudient l'incertitude d'acquisition en fonction des vues et des lumières. Ces travaux motivent les
  contrôles proposés. La variante de segmentation décrite ici reste à évaluer.

## Refaire le contrôle des entrées

Archive `banc.tar` hors dépôt, version indiquée dans les scènes `e5903e0`, absente des références Git
consultées. SHA-256 de l'archive examinée
`7b7e062f456cd7e9cdc6eccb50df9f5e95e3a90b8933e4f410165b265e6857e8`.
Les constantes de calibration de la branche pour MARTINE ne doivent pas être appliquées d'office aux
rendus. La couleur des LED décrite dans le banc diffère de celle estimée en E013. Vérifier la réponse
de la sphère mate avec les paramètres de la scène, puis la neutralité du reflet diélectrique corrigé.

Pour vérifier les arêtes de `s03` et les aires, exécuter ce bloc Python avec NumPy. Le chemin de l'archive
est relatif à `MATERIALS_SEG_DATA`. Le bloc ne décompresse aucun fichier sur disque.

```python
import io
import os
import tarfile
from pathlib import Path
import numpy as np

with tarfile.open(Path(os.environ["MATERIALS_SEG_DATA"]) / "cluster/banc.tar") as archive:
    for nom in ("s01_sphere_coupee", "s02a_tache_3", "s02b_tache_10", "s02c_bande", "s03_croisement"):
        fichier = archive.extractfile(f"banc/{nom}/verite/geometrie.npz")
        with np.load(io.BytesIO(fichier.read()), allow_pickle=False) as g:
            v, f, m = g["sommets"], g["faces"], g["materiau_face"].ravel()
            c = g["couleur_coin"].reshape(-1, 3, 3)
        assert np.all(c == c[:, :1])
        a, b, d = v[f].transpose(1, 0, 2)
        aire = np.linalg.norm(np.cross(b - a, d - a), axis=1) / 2
        e = np.sort(np.stack([f, np.roll(f, -1, 1)], -1).reshape(-1, 2), axis=1)
        aretes, index, nb = np.unique(e, axis=0, return_inverse=True, return_counts=True)
        assert np.all(nb == 2)
        gauche, droite = np.argsort(index.ravel()).reshape(-1, 2).T // 3
        dm = m[gauche] != m[droite]
        dc = np.any(c[gauche, 0] != c[droite, 0], axis=1)
        longueurs = np.linalg.norm(v[aretes[:, 0]] - v[aretes[:, 1]], axis=1)
        print(nom, np.bincount(m, weights=aire) / aire.sum())
        for masque in (dm, dc, dm & dc):
            print(masque.sum(), longueurs[masque].sum())
```
