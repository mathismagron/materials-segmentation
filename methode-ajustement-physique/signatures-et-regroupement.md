# S27. Ce qui change quand la peinture change

Résultats du 2026-12-15. Les trois expériences utilisent les mêmes poids du Transformer
moyen [E055](segmentation-ouverte.md). Les [fiches E060 à E062](TRACKER.md#expériences)
donnent les versions, les données et les commandes. Aucun réentraînement.

**Sur les deux plastiques simulés, les signatures changent assez pour déplacer les frontières
même à centres fixes. Le regroupement amplifie certaines erreurs en créant un groupe de trop.**
La correction E061 améliore les six cas réservés en moyenne par cas. Elle reste expérimentale.
Sur les photos de la cafetière et de la chaussure, le transfert reste en échec.

## Distinguer les effets

Une signature est le vecteur de 128 valeurs produit pour un point. E056 regroupe les signatures
en recherchant des concentrations de points, appelées modes. Leurs centres servent à attribuer
les groupes. Les appuis sont les points disposant d'au moins une mesure dans les 5° du reflet
ou de quatre dans les 10°. En dessous de cinq appuis par objet, tous les points mesurés
servent d'appuis. Leurs signatures sont aussi utilisées pour les voisins mal observés.

Sur 6 000 points par forme, les peintures A et B suivent deux découpages différents. La version
grise donne le même albédo diffus aux deux plastiques. Leurs matériaux, poses et réalisations
du bruit sont fixes. Le témoin A2 change les tirages de bruit noir et proportionnel. Le réseau
regroupe les observations de chaque point sous toutes les poses et LED en une seule signature.
Les [centres et votes](matseg/diagnostic_s27.py) sont ensuite croisés. On compte les désaccords
après permutation des noms de groupe.

| Comparaison entre partitions | Briques, écarts | Briques, ARI | Roche, écarts | Roche, ARI |
|---|---:|---:|---:|---:|
| A et B, tout recalculé | 428 | 0,8385 | 58 | 0,9617 |
| Signatures A et B, centres gris fixes | 477 | 0,8311 | 56 | 0,9630 |
| Signatures grises fixes, centres A et B | 100 | 0,9643 | 3 | 0,9980 |
| A et A2, bruit seul, tout recalculé | 141 | 0,9469 | 20 | 0,9867 |

Les mêmes centres gris ne sont jamais disponibles à l'inférence. Ils isolent ici une cause
possible. Fixer plutôt les centres de A ou de B laisse respectivement 438 et 418 écarts sur
les briques. L'instabilité vient donc principalement des observations transformées en signatures
et propagées, dans cet essai. Ces écarts ne s'additionnent pas. Le diagnostic ne permet pas
de répartir la responsabilité entre retrait du diffus, erreurs des normales, bruit dépendant
de l'intensité et encodeur. Le troisième groupe existe même sur gris.

## Correction évaluée

[E061](matseg/modes_couverts.py) utilise uniquement les points, les normales, les signatures
et les nombres de mesures valides par bande angulaire.

1. E056 propose les centres avec tous les appuis. Cela conserve les candidats des petites
   régions et des métaux saturés qui manquent de mesures à 1,5°.
2. Pour chaque mode, calculer la fraction des appuis ayant au moins une mesure dans cette
   première bande. Traiter les modes par couverture décroissante. Un mode conservé écarte
   un autre mode si sa couverture est strictement plus de quatre fois supérieure et si les
   deux centres ont un cosinus d'au moins 0,50. Ces choix viennent du développement.
3. Parmi les appuis encore représentés, fixer les votes dont le cosinus au meilleur centre
   atteint 0,90 et dont l'avance sur le second atteint la moitié de la distance cosinus entre
   ces deux centres. Une classe sans vote sûr conserve ses appuis initiaux.
4. Propager les votes sur le graphe symétrisé des douze plus proches voisins. Le poids entre
   deux points de normales unitaires u et v est `exp(8 min(0, u·v))`. Des normales opposées
   réduisent fortement les échanges entre deux côtés d'une paroi. Chaque point libre reçoit
   le groupe de plus grande probabilité après [prolongement harmonique](matseg/prolongement.py).
   Une composante sans appui reprend le vote du point fixé le plus proche.

Aucun nombre de matières fourni. Les labels de référence ne sont lus que pour évaluer les
partitions enregistrées. Les contrôles à une matière évitent de récompenser une méthode qui
séparerait toujours deux groupes. Le cas sans observation exploitable reste un seul groupe.

## Développement

La comparaison a utilisé les douze scènes Blender et les cas E032 à une et deux matières sur
les formes `lego` et `rock`. Les valeurs ci-dessous ont donc servi à choisir la méthode.

| Mesure | E056 | E061 |
|---|---:|---:|
| Nombre exact sur douze scènes | 10 | 12 |
| mIoU sur douze scènes | 0,8216 | 0,8936 |
| mIoU sur sept scènes à plusieurs matières | 0,7482 | 0,8175 |
| mIoU sur les dix scènes hors bol et sphère brillante | 0,8936 | 0,8898 |
| ARI entre A et B, deux plastiques sur les briques | 0,8385 | 0,9248 |
| ARI entre A et B, deux plastiques sur la roche | 0,9617 | 0,9953 |

Le bol passe de 0,302 à 0,825 et la sphère brillante de 0,622 à 1,000. Ces deux gains
expliquent à eux seuls la hausse de la moyenne. La sphère coupée perd 0,021, la bande de 3 mm
perd 0,029 et les cinq finitions perdent 0,045. Détecter le bon nombre ne garantit pas la
bonne frontière. La commande `python -m matseg.planche_s27` produit `runs/E061/comparaison.png`.

## Vérification après gel de la variante

Les six combinaisons de formes et de coupes ont été réservées avant la modification. Les
formes étaient déjà connues du projet et le simulateur reste celui d'E032. Les scores ne
mesurent donc pas six objets physiques indépendants. Chaque cellule d'ARI matière est la
moyenne de A, B, gris et A2. Pour réussir, il faut retrouver le bon nombre à chaque fois
et atteindre 0,90 pour chaque ARI matière, ainsi que pour les accords A/B, A/gris et A/A2.

| Deux plastiques simulés | ARI matière E056 | ARI matière E061 | Résultat E061 |
|---|---:|---:|---|
| Briques, plan transverse | 0,741 | 0,926 | A/B à 0,884 |
| Briques, coupe courbe | 0,609 | 0,917 | A/gris à 0,890 |
| Roche, plan transverse | 0,944 | 0,983 | Réussi |
| Roche, coupe courbe | 0,864 | 0,991 | Réussi |
| Cafetière, plan transverse | 0,808 | 0,953 | Réussi |
| Cafetière, coupe courbe | 0,658 | 0,853 | A/B à 0,836 et ARI matière minimal à 0,749 |

Trois réussites sur six contre une pour E056. L'ARI moyen contre la matière passe de 0,771 à
0,937. L'ARI moyen A/B passe de 0,834 à 0,937. L'invariance à l'albédo n'est pas acquise.

## Quand les vues ne couvrent plus toute la forme

[E062 et E062b](matseg/controle_nombre.py) croisent deux répartitions de 36 vues et deux
montages lumineux. Chaque ligne représente dix essais sur les mêmes 3 000 points d'un
ellipsoïde, avec une à cinq matières et deux peintures (gris ou bicolore). Le simulateur
utilise un lobe de Beckmann. Une même matière peut occuper deux régions disjointes.
Les méthodes restent figées. K est le nombre de matières, inconnu pendant la prédiction.

| Vues | LED | K exact E056 → E061 | mIoU E056 → E061 | Part d'appuis | ARI E061 aux appuis | ARI E061 ailleurs |
|---|---|---:|---:|---:|---:|---:|
| Tout autour | 18 en spirale | 10 → 10 | 0,967 → 0,961 | 85 % | 0,991 | 0,755 |
| Calotte supérieure | 18 en spirale | 6 → 6 | 0,550 → 0,553 | 47 % | 0,989 | 0,078 |
| Tout autour | 12 en anneau | 9 → 10 | 0,927 → 0,904 | 59 % | 0,975 | 0,696 |
| Calotte supérieure | 12 en anneau | 8 → 8 | 0,552 → 0,550 | 43 % | 0,982 | 0,086 |

Les trois dernières colonnes excluent le cas à une matière. La mIoU inclut tous les essais
et vaut en moyenne 0,749 pour E056 et 0,742 pour E061. Il s'agit d'une seule forme. À LED
fixes, les tirages de bruit sont communs. Changer de montage change à la fois le nombre de
LED, leur disposition et ces tirages.

Sur calotte à cinq matières, [E062c](matseg/bilan_appuis.py) trouve une matière avec **zéro
appui sur 503 points** dans les quatre essais. Les deux méthodes donnent quatre groupes.
L'ARI élevé sur les appuis ignore entièrement cette matière. Même une propagation fidèle
des groupes détectés ne peut pas créer la classe manquante.

## Photos MARTINE

Sur la cafetière, E056 et E061 seuls donnent un groupe aux deux densités. Avec la référence
relue sans laiton, la mIoU vaut 0,4432 à 6 000 points et 0,4416 à 20 000. Sur la référence
géométrique historique, elle vaut 0,4393 et 0,4389. Les 0,8551 d'E059 à 20 000 points
proviennent du contrôle de pics E037, resté désactivé pour la comparaison.

Sur la chaussure en d4, version 1 des annotations relues, les 6 000 points couvrent seize
matières. E056 et E061 n'en distinguent que deux. La mIoU passe de 0,0228 à 0,0189 et l'ARI
de 0,0103 à 0,0016. E061 place 5 931 points dans le même groupe. Ni les reflets seuls ni leur
propagation ne suffisent sur cette chaussure. Le relief fin reste à tester directement.

La cafetière à 20 000 points comporte 9 630 appuis sur l'aluminium et 1 069 sur le plastique.
Sur la chaussure, chaque matière a entre 3 et 1 072 appuis. Sur les 4 162 appuis réunis,
l'ARI contre la matière passe de 0,0170 à 0,0024. L'absence totale d'appuis de certaines
matières observée sur l'ellipsoïde ne se retrouve donc pas sur ces deux objets.

### Que reste-t-il dans les signatures avant le regroupement ?

Le [diagnostic E062d](matseg/classement_appuis.py) utilise les annotations pour noter
des comparaisons à trois points. Pour un point d'appui, la similarité est-elle plus élevée
avec un appui de même matière qu'avec un appui d'une autre matière à distance comparable ?
Le tirage écarte les positifs à moins de 5 % de la diagonale de la boîte englobante et
tolère 1 % de cette diagonale d'écart de distance. Une égalité vaut un demi-point.
Chaque point admissible a le même poids au sein d'une matière et chaque matière le même
poids dans la moyenne. Toutes les formes ont 6 000 points avant filtrage.

| Observations | Appuis comparés | Signatures brutes | Après lissage E056 | Normales seules |
|---|---:|---:|---:|---:|
| Briques, simulation | 3 046 / 3 046 | 89,4 % | 94,0 % | 57,5 % |
| Roche, simulation | 4 816 / 4 816 | 97,3 % | 98,6 % | 65,2 % |
| Cafetière, simulation | 3 191 / 3 191 | 91,9 % | 95,9 % | 63,2 % |
| Cafetière, photos | 3 185 / 3 185 | 79,3 % | 83,6 % | 45,3 % |
| Chaussure, photos | 4 149 / 4 162 | 63,1 % | 67,2 % | 48,6 % |

Sur la chaussure, 15 matières sur 16 permettent ces comparaisons. Les simulations utilisent
la coupe transverse et la peinture A. Les photos et la simulation de la cafetière ont des
matières et des frontières différentes. L'écart entre les lignes ne mesure donc pas le seul
effet du passage aux photos. L'appariement ne neutralise ni la géométrie ni la couverture.

Sur la cafetière réelle, la similarité porte une information que le regroupement en un seul
mode perd. Cela ne garantit pas deux groupes séparables sans supervision. Ce test a
été fait en S28 (E063 à E067), voir [stabilite-entre-vues.md](stabilite-entre-vues.md). Les groupes
sont stables sur la cafetière (E066), mais pas sur la chaussure. Une division locale sur les seules
normales sursegmente la roche et les briques, objets présumés uniformes.

## Lancer la variante expérimentale

Depuis le dossier de la méthode avec `MATERIALS_SEG_DATA` défini, les tables déjà construites
et les poids `runs/E055/moyen-g55/meilleur.pt`. Utiliser un dossier de sortie neuf.
La notation est distincte de la segmentation. Exemple PowerShell pour deux tables disponibles.

```powershell
$tables = Join-Path $env:MATERIALS_SEG_DATA 'derived/mesures'
.venv\Scripts\python.exe -m matseg.partition_ouverte "$tables/synthetic-cluster/s07_bol_d8_6000" "$tables/sneakers_d4_50000" --e061 --sortie runs/E061/essai
.venv\Scripts\python.exe -m matseg.noter_ouverte --predictions runs/E061/essai --partitions-seules
```

Chaque dossier contient le nuage `materiaux.ply` et les tableaux de `partition.npz`.
Le champ `origine` indique la décision finale. `marge_signatures` reste la marge initiale E056,
sans valeur de confiance pour le résultat propagé. L'option `--controle-pics` est indépendante
et ne faisait pas partie de cette expérience.
