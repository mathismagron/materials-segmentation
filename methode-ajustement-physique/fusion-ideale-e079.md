# E079. Ce qu'une fusion parfaite retrouverait après le découpage

2026-12-15 · Voie A du [plan S30](plan-s30-idees-mathis.md). Fiche, protocole et graines dans le
[suivi](TRACKER.md#e079-s30-ce-quune-fusion-parfaite-retrouverait-après-le-découpage).
Simulation seulement, une vue, aucune photo de MARTINE.

## Question

On découpe une vue en petites régions, avec ou sans couleur, puis on suppose une fusion
parfaite : chaque région reçoit la matière majoritaire, et des régions distantes peuvent
être réunies. Que perd-on déjà au découpage ? La borne est

$$
A_{\max} = \frac{\sum_r \max_m a_{rm}}{\sum_{r,m} a_{rm}}.
$$

Elle ne dit rien de la fusion réelle (E080). Elle mesure ce que le découpage interdit.

## Ce qui a été fait

- Sept découpages : grille, k-moyennes compactes sur la position seule, puis position
  et RVB moyen, diffus ajusté, médiane hors reflet, normale et réponse aux LED, et la
  combinaison médiane, normale et LED. Trois tailles de régions par jeu.
- Plaques d'E074 (relief fin d'un côté, une vue de dessus, 16 configurations) sous six
  peintures : A et B d'E074, gris, A2 (bruit seul changé), C (couleur et matière confondues)
  et D (limite de couleur décalée de 2 mm).
- Cuvette et selle d'E069 vues par une seule caméra à 40 000 points : deux finitions
  sous les mêmes six peintures, inclusions de 0,3 à 10 %, trois matières croisées avec
  trois couleurs.
- 480 acquisitions, trois graines de bruit chacune, 10 080 partitions. Production et
  notation séparées.

Commandes, depuis le dossier de la méthode, au commit de la fiche de résultat :

```
uv run python -m matseg.fusion_ideale_s30 predire --travailleurs 4   # 20 min sur 4 cœurs
uv run python -m matseg.fusion_ideale_s30 noter                      # 1 min
uv run python -m matseg.fusion_ideale_s30 synthese
```

Sorties dans `runs/E079/` (non versionné) : une archive par acquisition, `bilan.json`
et `synthese.json`.

## Résultats

### 1. La borne reste haute, c'est la limite qui se perd

Sur toutes les familles, A_max ne descend jamais sous 0,958, même avec les plus grandes
régions. Une fusion parfaite retrouverait donc presque toute l'aire. Ce qui manque est
concentré le long des limites, qui sont déplacées de la moitié d'une région environ.

Deux finitions sur les surfaces, A_max moyen / rappel des limites à 0,50 mm, régions
de 2 mm puis de 8 mm (environ 2 400 puis 175 régions).

| Découpage | A | B | gris | C (= matière) | D (décalée) |
|---|---|---|---|---|---|
| grille | 0,995 / 0,67 puis 0,976 / 0,13 | idem | idem | idem | idem |
| position | 0,995 / 0,56 puis 0,977 / 0,12 | idem | idem | idem | idem |
| RVB moyen | 0,995 / 0,56 puis 0,979 / 0,15 | 0,996 / 0,59 puis 0,980 / 0,22 | 0,996 / 0,61 puis 0,982 / 0,26 | 1,000 / 1,00 puis 1,000 / 1,00 | 0,995 / 0,52 puis 0,974 / 0,01 |
| médiane hors reflet | 0,995 / 0,55 puis 0,977 / 0,10 | 0,995 / 0,58 puis 0,980 / 0,23 | 1,000 / 0,99 puis 1,000 / 0,98 | 1,000 / 0,98 puis 1,000 / 0,98 | 0,995 / 0,53 puis 0,974 / 0,01 |
| normale et LED | 0,996 / 0,63 puis 0,981 / 0,19 | 0,996 / 0,64 puis 0,984 / 0,26 | 0,996 / 0,63 puis 0,980 / 0,19 | 0,996 / 0,65 puis 0,985 / 0,30 | 0,996 / 0,65 puis 0,985 / 0,31 |
| combinaison | 0,996 / 0,63 puis 0,980 / 0,20 | 0,996 / 0,67 puis 0,983 / 0,32 | 1,000 / 0,96 puis 1,000 / 0,98 | 1,000 / 0,99 puis 1,000 / 0,98 | 0,996 / 0,61 puis 0,975 / 0,05 |

Le diffus ajusté donne les mêmes chiffres que la médiane à 0,01 près.

Avec le critère fixé avant calcul (A_max ≥ 0,97, limites ≥ 0,90 à 0,50 mm, chaque matière
retrouvée à 50 % au moins), aucun découpage sans couleur ne conserve une configuration
des surfaces, à aucune taille. Avec des points espacés d'environ 0,5 mm, même des régions
de 2 mm laissent la limite à plus de 0,50 mm dans 40 % des cas. À 1 mm de tolérance,
position et grille atteignent 0,94 et 0,98 avec des régions de 2 mm.

### 2. La couleur aide quand elle suit la matière, et nuit quand elle s'en écarte

- Peinture confondue avec la matière (C) : tous les découpages par la couleur gardent la
  limite à toutes les tailles, sur les plaques (16/16 à 4 mm) comme sur les surfaces.
- Peinture décalée (D) : la couleur tire les limites vers la peinture. Sur les surfaces à
  8 mm, le rappel des limites tombe à 0,01 contre 0,12 pour la position seule, et A_max
  passe sous la grille (0,974 contre 0,976). Sur les plaques à 4 mm, 0,958 contre 0,974.
- Peintures croisées (A, B, trois matières croisées) : la couleur ne fait ni mieux ni moins
  bien que la position seule. Elle découpe la peinture, en plus de ce que fait la grille.

C'est le risque annoncé dans le plan pour la voie A : une région unique de couleur peut
mêler deux matières, et la fusion ne pourra plus les séparer. Le dommage reste petit en
aire (1 à 2 points de A_max), mais il porte sur la limite elle-même.

### 3. L'estimation du diffus contient une trace du reflet, utile sous une peinture unie

Sous la peinture grise uniforme, la médiane hors reflet et le diffus ajusté gardent
parfaitement les limites (0,98 à 8 mm) et toutes les inclusions, même à 0,3 %. Ce n'est
pas de la couleur : l'albédo vrai vaut 0,38 partout, mais l'estimation donne 0,383 sur
la finition brillante et 0,393 sur la mate (cuvette, graine 7901, médianes par matière).
Le lobe large de la finition mate déborde au-delà de 22° et s'ajoute au diffus estimé.

Comme chaque famille est divisée par sa propre dispersion, cet écart de 2,6 % domine
quand la peinture est unie. Sous les peintures A et B, la dispersion vaut 0,44 et l'écart
disparaît. Le RVB moyen, qui garde l'ombrage, ne le voit presque pas (0,61 à 2 mm).
Le même mécanisme existe sur les vraies photos, avec un écart qui dépendra du dôme et
des finitions. Il n'a pas été mesuré ici.

### 4. Les petites pièces disparaissent avec les grandes régions

Rappel de l'inclusion de 0,3 % (environ 28 mm², 120 points) après affectation majoritaire,
moyenne sur les deux formes, avec des régions de 2, 4 puis 8 mm.

| Découpage | mate, peinture A | mate, gris | brillante, peinture A | brillante, gris |
|---|---|---|---|---|
| grille | 0,76 / 0,56 / 0 | 0,76 / 0,56 / 0 | 0,76 / 0,56 / 0 | 0,76 / 0,56 / 0 |
| position | 0,91 / 0,35 / 0 | 0,91 / 0,35 / 0 | 0,91 / 0,35 / 0 | 0,91 / 0,35 / 0 |
| RVB moyen | 0,91 / 0,34 / 0 | 0,87 / 0,35 / 0 | 0,91 / 0,34 / 0 | 0,88 / 0,34 / 0 |
| médiane hors reflet | 0,91 / 0,34 / 0 | 1 / 1 / 1 | 0,91 / 0,34 / 0 | 1 / 1 / 1 |
| normale et LED | 0,92 / 0,38 / 0 | 0,89 / 0,35 / 0 | 0,90 / 0,52 / 0 | 0,92 / 0,36 / 0 |
| combinaison | 0,92 / 0,37 / 0 | 1 / 1 / 1 | 0,91 / 0,38 / 0 | 1 / 1 / 1 |

C'est l'exemple du plan (80 points de corps, 20 de soupape) : la borne reste à 0,99,
mais la pièce disparaît. À 1 %, la pièce reste majoritaire dans quelques régions à 8 mm
(rappel de 0,38 à 0,77, hors médiane sous peinture grise). À 3 et 10 %, le rappel dépasse 0,77 à toutes les tailles.

### 5. La réponse aux LED suit le relief, avec plus de régions

Sur les plaques, seul le découpage par la réponse aux LED suit la limite du relief sans
aide de la couleur. Avec des régions de 4 mm, il conserve 8 à 14 configurations sur 16
selon la peinture, contre 0 pour la position seule (rappel des limites de 0,73 contre 0).
Il produit 230 à 250 régions au lieu de 91 : une part du gain vient de régions plus
nombreuses, ce qui fausse la comparaison à taille égale. Sur les surfaces courbes, où
la normale varie lentement, il ne fait que légèrement mieux que la position (0,63 contre
0,56 à 2 mm).

### 6. Coût et nombre de régions

À taille égale, les découpages compacts donnent en général le même nombre de régions
que la position (à 2 % près). Trois exceptions. Sur les plaques grises, la couleur fait
passer de 91 à 3 000 régions avec des régions de 4 mm : divisée par sa faible dispersion,
elle y amplifie le bruit et le relief. La réponse aux LED en fait jusqu'à 2,6 fois plus sur
les plaques. Sur les surfaces grises à 8 mm, la médiane fait 238 à 493 régions au lieu
de 172. La combinaison reste plus proche (179 à 216) et retrouve pourtant toutes les
inclusions, ce qui montre que le résultat 3 ne tient pas seulement au nombre de régions.
Ces écarts doivent accompagner toute comparaison. Durée par partition sur 4 cœurs :
0,03 s pour la grille, 0,6 à 0,8 s pour une seule famille, 1,5 à 1,8 s pour la réponse
aux LED et la combinaison, à 40 000 points.

## Ce que cela décide pour la suite

Suivant la règle du plan :

- **La fusion idéale est presque parfaite en aire**, donc le découpage n'est pas le
  goulet d'étranglement de la voie A pour les grandes zones. E080 peut partir d'un
  découpage de 2 mm et travailler sur la comparaison des régions.
- **Mais une vraie limite disparaît déjà dans deux cas**, qui demandent la redécoupe locale
  prévue par le plan : une peinture décalée de la matière, et une pièce de moins de 1 %
  avec des régions de 4 mm ou plus. Ces deux cas sont à tester en premier dans E080, avec
  la redécoupe activée puis désactivée.
- **L'estimation du diffus porte une trace de la matière.** Normalisée par sa dispersion,
  elle sépare deux finitions sous une peinture unie, et rien sous une peinture contrastée.
  Le poids de l'albédo dans E080 devrait se juger sur ces deux régimes, et pas seulement
  en moyenne.
- **Comparer à nombre de régions égal.** Sur les plaques, la réponse aux LED et la couleur
  sous peinture grise multiplient le nombre de régions. Un découpage plus fin gagne en
  bornes sans rien prouver.

## Limites

- Simulation seulement, une vue, deux formes et une famille de plaques. Aucun matériau
  métallique ni textile, aucune photo de MARTINE. Le palier « photographies » du plan
  reste à faire (cafetière en une vue avec labels projetés).
- Les surfaces sont des graphes de hauteur : les voisinages euclidiens ne traversent
  aucune paroi. Sur un vrai objet, il faudra des voisinages géodésiques.
- Les seuils (compacité unique, normalisation par la dispersion totale de chaque famille)
  n'ont pas été réglés. Une autre normalisation changerait les résultats 2, 3 et 6.
- Sur les plaques, la règle des 22° n'est pas appliquée (aucun reflet simulé), et la
  normale de référence est constante. Origine de la grille décalée de 0,37 S pour ne
  pas tomber sur la limite (précisé dans la fiche avant la production).
- Le critère exige 0,90 de rappel des limites à 0,50 mm. Sur les surfaces, l'espacement des
  points (environ 0,5 mm) rend ce critère dur pour tout découpage qui ne suit pas une
  différence mesurée. Les rappels à 1 mm sont dans `synthese.json`.
