# Entraînement sur Vulcan : que lancer, et quand s'arrêter

Écrit le 2026-12-24, à la fin de la mission du même jour. Les fiches citées sont dans [`TRACKER.md`](TRACKER.md).
**[mesuré]** vient d'une commande de la mission, **[supposé]** n'a pas été vérifié. Rien n'a tourné sur Vulcan même.

## La réponse courte

**Ne pas lancer un long entraînement d'un seul bloc.** Prolonger la même loi n'a jamais aidé les vrais objets : ni t10, ni t12, ni
u04 [mesuré]. Et une seule graine ne prouve rien : la même recette donne S = 0,739 avec une graine et 0,682 avec l'autre (E036).

Si le groupe veut quand même utiliser Vulcan, lancer **plusieurs entraînements courts et indépendants**, faire la moyenne de leurs
poids, et s'arrêter dès qu'une étape ne gagne rien. L'étape 2 coûte un demi jour-GPU et suffit à savoir s'il faut continuer.

| Question | Réponse | Preuve |
|---|---|---|
| Un réseau plus gros ? | Non, garder 15,6 millions de paramètres | E026 : à pas égaux, 3,9 M, 15,6 M et 62,6 M finissent à 0,714, 0,719 et 0,710 de perte sur les maillages |
| Plus longtemps ? | Pas sur une seule trajectoire | u04 : 40 minutes de plus font passer S de 0,724 à 0,659, sans rien gagner en simulation (0,385 contre 0,386) |
| Quelle loi ? | Celle d'E025 : vrais maillages et défauts de prise de vue | E023 : c'est la seule loi simulée où nos réseaux échouent comme sur le réel |
| Quel départ ? | t13, le réseau retenu | Aucun des sept entraînements de la mission ne le dépasse de façon établie (E036) |
| Quel gain attendre ? | Inconnu, sans doute petit avec cette loi | La moyenne de deux graines gagne 0,006 en S sur t13 (0,718 contre 0,712) |

## Ce que dit la loi d'échelle

Trois réseaux partis de zéro ont appris sur exactement les mêmes scènes (E026, 2 676 pas de 16 scènes) [mesuré].

- **La taille ne change rien à cet horizon** : l'écart entre 15,6 et 62,6 millions reste sous 2 %, dans les deux sens.
- **La perte baisse lentement avec les pas**, environ en pas^-0,11 sur les formes simples. Doubler les pas fait donc gagner 7 à
  8 % de perte. C'est une droite ajustée sur moins d'un facteur dix, à ne pas prolonger loin.
- **La perte simulée ne prédit pas S.** De t13 à u03 elle passe de 0,575 à 0,386 sur les maillages et S ne gagne que 0,010. D'u03
  à u04 elle ne bouge pas et S perd 0,065. Le gain attendu d'un long entraînement en S est
  donc **inconnu**, et pas seulement petit. C'est la raison du plan par étapes.

## Le plan, par étapes

Budget total de 6 jours-GPU au plus, sur les 10 à 20 de `PROJET.md`. Chaque étape a son point d'arrêt.

| Étape | Contenu | Calcul | On continue si |
|---|---|---|---|
| 0 | Essai de dix minutes sur 2 GPU, coupé puis repris | 0,02 jour-GPU | le journal finit par `"fin": true` et les pertes sont des nombres |
| 1 | Banque de 5 000 modèles | 16 tâches d'une heure au plus | au moins 80 % des modèles donnent un décor |
| 2 | Huit graines de 90 minutes, un GPU chacune, depuis t13 | 0,5 jour-GPU | la moyenne des poids des huit dépasse t13 de 0,03 en S sur trois jeux d'essais, et ne baisse pas en validation. **Sinon, tout s'arrête là** |
| 3 | Même chose en changeant **une** chose dans la loi à la fois, trois lois | 1,5 jour-GPU | une loi dépasse l'étape 2 de 0,02 en S sur la moyenne de ses huit graines |
| 4 | Deux tours de plus depuis la moyenne gagnante | 1 à 3 jours-GPU | chaque tour gagne encore 0,01 en S et en validation |

Pourquoi huit graines : S varie d'environ 0,01 à 0,02 par le seul tirage des essais de symétrie, et de 0,057 entre deux graines de la même
recette [mesuré]. Avec huit graines, l'incertitude sur leur moyenne descend vers 0,02 [estimé].

**Les lois à essayer à l'étape 3**, une à la fois : moins de maillages (20 % au lieu de 60 %, car `s11` se perd avec cette loi), matières
translucides pour `lego`, cadres et liserés fins faits exprès d'une autre matière.

## Commandes

Depuis `methode-affinite-contexte/`, sauf indication contraire. `<compte>` est le compte Alliance.

1. **Environnement, sur le nœud de connexion.** `trimesh`, `embreex` et `huggingface_hub` ne servent qu'à la banque. Leur
   présence dans les roues de l'Alliance n'est pas vérifiée : sans `--no-index`, `pip` les prend sur Internet.

```bash
git clone -b methode/affinite-contexte https://github.com/mathismagron/materials-segmentation.git
cd materials-segmentation/methode-affinite-contexte
module load python/3.13
virtualenv --no-download .venv && source .venv/bin/activate
pip install --no-index torch numpy scipy pillow
pip install trimesh embreex huggingface_hub
mkdir -p $SCRATCH/affinite-contexte/depart logs
```

2. **Modèles 3D, sur le nœud de connexion** (Internet y répond, pas sur les nœuds de calcul). Compter 1,5 Mo par modèle en
   moyenne [supposé].

```bash
python -m affinite_contexte.maillages telecharger $SCRATCH/affinite-contexte/glb --n 5000 --graine 2
```

3. **Banque de décors**, puis un fichier par taille :

```bash
sbatch cluster/banque_vulcan.sbatch
python -m affinite_contexte.maillages reunir $SCRATCH/affinite-contexte/decors
```

4. **Poids de départ** (t13, préparé comme dans le `README.md`), depuis le PC :

```powershell
scp runs/retenu/poids.pt <compte>@vulcan.alliancecan.ca:/scratch/<compte>/affinite-contexte/depart/poids.pt
```

5. **Étape 0**, deux GPU, dix minutes, en deux tâches qui se suivent (`ARRET=5` coupe la première) :

```bash
LOI="--depart $SCRATCH/affinite-contexte/depart/poids.pt --rejeu 8 --regions 0.5 --photo 0.7 --p_recolore 0.25 \
  --banque $SCRATCH/affinite-contexte/decors --part_banque 0.6"
NOM=essai MINUTES=10 ARRET=5 sbatch --array=1-2%1 --time=00:30:00 --gres=gpu:l40s:2 --mem=96G \
  cluster/entrainer_vulcan.sbatch $LOI
```

6. **Étape 2**, huit graines, un GPU chacune :

```bash
for g in 1 2 3 4 5 6 7 8; do
  NOM=v1_g$g MINUTES=90 GRAINE=$g sbatch --array=1-1 --time=02:30:00 --gres=gpu:l40s:1 --mem=64G \
    cluster/entrainer_vulcan.sbatch $LOI --part_fine 0.2 --lr 4e-4 --n_val 32
done
```

7. **Moyenne des poids, calage et notation**, depuis le PC, après avoir copié les huit `dernier.pt` dans `runs/v1/` :

```powershell
uv run python -m affinite_contexte.melange runs/v1/poids.pt runs/v1/g1.pt runs/v1/g2.pt runs/v1/g3.pt runs/v1/g4.pt runs/v1/g5.pt runs/v1/g6.pt runs/v1/g7.pt runs/v1/g8.pt
uv run python -m affinite_contexte.reglage runs/v1/poids.pt --cote 176 --decision deux_temps --caler brut
uv run python -m affinite_contexte.prediction --poids runs/v1/poids.pt --sortie runs/v1/pred --porte complet
uv run python -m affinite_contexte.notation runs/v1/pred
uv run python -m affinite_contexte.score_global runs/v1/pred --cote
```

## Ce qui a tourné pour de vrai

Le 2026-12-24, sur deux L40S chez Modal, avec le même `torchrun` et le même module que `cluster/entrainer_vulcan.sbatch` [mesuré] :

- Première tâche arrêtée d'elle-même à 5,01 minutes, au pas 343, avec son état écrit. Seconde tâche repartie du pas 343 et menée
  à 10 minutes, jusqu'à `"fin": true`. Les pertes restent des nombres, entre 0,47 et 0,54.
- 0,74 s par pas avec deux GPU de 16 scènes chacun, contre 0,70 s sur un seul GPU : deux GPU voient donc 1,9 fois plus de scènes
  par seconde.
- Reprendre coûte environ une demi-minute, plus la lecture de la banque (6,5 Go à 176 cellules, 9,8 Go à relief dense).
- La fabrication de la banque sans Modal (`maillages telecharger`, `fabriquer`, `reunir`) a été essayée sur le PC avec quatre modèles.

**Jamais essayé** : les scripts `sbatch` eux-mêmes sur le cluster, l'installation de `embreex` et `trimesh` sur Vulcan, plus de deux GPU.

## Fabriquer des scènes avec le nouveau simulateur

Écrit le 2026-12-26. Ce que fait ce simulateur est dans [`SIMULATEUR.md`](SIMULATEUR.md). **Rien n'a tourné sur Vulcan** : les chiffres
viennent d'une L40S d'OVHcloud avec 15 cœurs.

1. **Bibliothèques, sur le nœud de connexion.** Le traceur demande OptiX, donc une L40S, et le pilote NVIDIA de Vulcan. La présence de Mitsuba dans
   les roues de l'Alliance n'est pas vérifiée.

```bash
source .venv/bin/activate
pip install mitsuba==3.10.0 drjit==1.6.0 opencv-python-headless zstandard huggingface_hub trimesh embreex
```

2. **Données, sur le nœud de connexion** (les nœuds de calcul n'ont pas Internet) : environ 20 Go.

```bash
export SIM2=$SCRATCH/affinite-contexte/s TEXTURES=$SCRATCH/affinite-contexte/s/textures PYTHONPATH=.:../donnees
python -m labo.sim2.modeles $SIM2/glb --n 3000
hf download Xelema/materials-segmentation --repo-type dataset --include "simulateur-e076/textures/*" "simulateur-e076/chaussures/*" --local-dir $SCRATCH/affinite-contexte/hf
mkdir -p $SIM2/textures $SIM2/chaussures
tar -I zstd -C $SIM2/textures -xf $SCRATCH/affinite-contexte/hf/simulateur-e076/textures/tuiles.tar.zst
tar -I zstd -C $SIM2/chaussures -xf $SCRATCH/affinite-contexte/hf/simulateur-e076/chaussures/cache.tar.zst
```

3. **Banque de tuiles**, une fois, sur un nœud de calcul (processeur seul, 38 Go) :

```bash
OMP_NUM_THREADS=1 python -m labo.sim2.banque $SIM2 --coeurs 12 && OMP_NUM_THREADS=1 python -m labo.sim2.banque $SIM2 --imprimes 500
```

4. **Cinq scènes d'abord, puis le lot** :

```bash
PAR=5 sbatch --array=0-0 --time=00:15:00 cluster/simulateur_vulcan.sbatch
sbatch cluster/simulateur_vulcan.sbatch        # 15 tâches de 2 000 scènes, 2 références chacune
```

Une tâche coupée se relance telle quelle et saute ce qui est fait. Pour garder peu de place, ne garder que `recettes.jsonl` et refaire les scènes au besoin.

## Après la quatrième mission : la tête fine qui lit le relief

Écrit le 2026-12-29. Les fiches citées sont dans [`TRACKER.md`](TRACKER.md). **Rien n'a tourné sur Vulcan** : les durées viennent d'une L40S d'OVHcloud. Cette section remplace le plan écrit le matin (huit réseaux lisant l'avis visuel) : deux graines de N115 ensemble n'apportaient rien (0,2192 contre 0,2175 et 0,2162 séparément), et N146 a baissé la perte sans changer les cartes (E150).

**Pourquoi cette piste.** Trois faits du 2026-12-29. Le relief au pixel, tiré des lampes, montre la trame que la photo cache (E152). Une tête au pixel qui le lit est la meilleure jamais apprise, aire de 0,955 contre 0,943 pour nos cinq têtes réunies, et elle distingue la fourrure et les pastilles d'objets jamais vus (E153). Elle n'a pourtant appris que deux heures et quart, sur 13 600 lectures.

| Étape | Contenu | Calcul mesuré sur une L40S | On continue si |
|---|---|---|---|
| 0 | Vingt scènes, quarante pas, une lecture : tout s'enchaîne | vingt minutes | les pertes sont des nombres |
| 1 | 8 000 scènes neuves avec photos sous six lampes et relief, deux poses : un tiers `v4+souples/A` et un tiers `v4` sur les chaussures à vraies pièces, un tiers `v4-chaussures` (autres objets, décors francs sous vernis) | 1 100 scènes par heure, donc 7 h 30, en huit tâches | 90 % des scènes réussies, et une planche regardée en grand |
| 2 | Trois graines de la tête fine, 20 000 pas chacune, au départ de P2 (`--relief --par_piece --decor 0.3`) | 1,4 s par pas et 26 Go, 7 h 45 chacune | au pas 6 000, chaque graine dépasse 0,955 d'aire hors objet, et `d02_theiere` passe sous 0,60 de perte (0,88 pour P2) |
| 3 | La moyenne des trois à la place de nos cinq têtes, dans la chaîne à trame (`labo.reunir essayer`, puis bords) | deux heures de processeur | F-score à 0,5 mm +0,02, et aucun objet protégé ne perd 0,03 |
| 4 | Les pièces refaites avec elle (`labo.pieces3d`) | une heure | plafond de `sneakers` au-dessus de 0,945 |

Total : environ un jour et demi de carte. **Point d'arrêt principal** : si la théière reste au-dessus de 0,60 au pas 6 000, le décor n'est pas une affaire de quantité. Arrêter, et revoir la façon de poser les décors.

**Ce qui vaut plus que tout calcul** : deux ou trois vrais objets neufs, annotés, dont une autre chaussure. `sneakers` et `straw_hat` sont lus, et la chaîne à trame a été conçue en regardant la zone de réglage de `sneakers`. Sans objet neuf, aucun progrès ne peut plus se prouver.

**Données.** Les scènes se refont, elles ne se partagent pas. Sur le nœud de connexion : les cent chaussures (`simulateur-e076/chaussures_texverse/` du dépôt de données, CC BY 4.0), UBO2014 (`python -m labo.sim2.mesurees telecharger`), UBOFAB19 (à demander à l'université de Bonn, puis `python -m labo.sim2.tissus_axf`), modèles et textures comme dans la section précédente, DMS et DuMaS pour les vraies photos. Poids de départ : `nuit4-e111/tetes/` et `nuit4-e111/trame/`. DINOv3 demande un accès accepté sur Hugging Face.

**Commandes** (depuis `methode-affinite-contexte/`, `$S` : dossier de travail) :

```bash
# étape 1, une tâche de tableau par tranche de 750 graines, jamais prises (40000 à 47999 : les graines 30001 à 30999 sont un lot de preuve fermé)
python -m labo.sim2.produire $S/scenes/w1 --loi v4+souples/A --famille chaussure_vraie --graines 40000-40749 --refs 2 --tasser --brut 0 --lampes 6 --spp 64,48
python -m labo.sim2.produire $S/scenes/w2 --loi v4 --famille chaussure_vraie --graines 42700-43449 --refs 2 --tasser --brut 0 --lampes 6 --spp 64,48
python -m labo.sim2.produire $S/scenes/w3 --loi v4-chaussures --graines 45400-46149 --refs 2 --tasser --brut 0 --lampes 6 --spp 64,48
python -m labo.lampes lister $S/fine/w.liste.json $S/scenes/w1 $S/scenes/w2 $S/scenes/w3
# étape 2, une tâche par graine. Une tâche coupée reprend toute seule à son dernier multiple de 500 pas
python -m labo.tete_fine apprendre $S/fine/W1.pt --simulees $S/fine/w.liste.json --photos $D/dms --dumas $D/dumas --graine 11 --pas 20000 \
  --parts "w1:1,w2:1,w3:1" --part 0.7 --part_dumas 0.15 --depart $S/fine/P2.pt --relief --par_piece --decor 0.3 --taux 4e-4 --ouvriers 6
# lecture des objets de développement, puis poids des avis et cartes
python -m labo.tete_fine decrire $S/photos2 $S/avis/W1 --tete $S/fine/W1.pt
python -m labo.reel.moyenner $S/lectures/m_W.json --reseaux t13 M1 N115 --tetes w=$S/avis/W1+$S/avis/W2+$S/avis/W3 --essais "w~" "t13+M1+N115+w~"
python -m labo.reunir essayer <pièces> $S/lectures/m_W.json $S/cartes/w --essai "t13+M1+N115+w~" --tetes w=... --trame <trame>
```

## Risques

- Le lot de validation a servi à deux versions de la mission. Pour l'étape 4, rendre de nouvelles scènes.
- Le verdict gelé de `verdict/` a été noté : il ne peut plus juger une nouvelle version sans biais.
- La banque vient d'Objaverse, dont chaque modèle a sa licence. Elle sert à entraîner et ne doit pas être redistribuée.
- Le calage dépend de `rock` et de deux sphères de MARTINE. Aucun autre appareil n'a été essayé (P8).
