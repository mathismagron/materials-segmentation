# Entraînement sur Vulcan : que lancer, et quand s'arrêter

**À lire d'abord : « À lancer dès le 4 janvier » juste en dessous**, écrit le 1er janvier 2027. Il remplace les plans d'avant, y compris « Après la cinquième phase ». Le reste garde les commandes, les mesures et l'histoire.


## À lancer dès le 4 janvier

Écrit le 2027-01-01. Chaque ligne dit ce qui a été mesuré, et ce qui ne l'a pas été.

### La réponse courte

1. **Ne pas produire plus de scènes pour D1 ou pour la tête DINOv3.** Huit fois plus de scènes baissent l'erreur simulée de 15 à 29 %, et ne changent rien à nos objets (E242).
2. **Nos pièces sont presque justes, tout se perd dans leur regroupement.** Si chaque pièce réunie prudemment prenait sa vraie matière, `sneakers` ferait 0,97.
3. **Un grand modèle de vision et langage sait les regrouper.** Ajouté à nos avis avec un plafond, Opus fait passer `sneakers` de 0,707 à **0,838** des photos à la carte (E255). Mais c'est un modèle fermé, et les modèles ouverts tels quels restent loin : 0,66 à 0,78 sur douze chaussures, où notre chaîne seule fait 0,85. Opus fait 0,92 sur cinq autres, où elle fait 0,85 aussi.
4. **La proposition : apprendre ce regroupement à un modèle ouvert, sur nos scènes simulées** (E256). Prouvé en petit : avec 1 320 exemples et 88 minutes de carte, un modèle de 8 milliards de paramètres passe de 0,62 à 0,78 d'aire sur nos vrais objets, et de 0,20 à 0,88 d'ARI à lui seul. **Il n'améliore pas encore la chaîne**, et le prolonger avec plus d'exemples du même genre n'aide pas le réel.

### La proposition : un modèle ouvert qui apprend notre définition

Le modèle voit l'objet entier avec ses pièces numérotées, puis une ligne par pièce : un gros plan, trois lampes, le relief. Il répond une lettre par pièce. Nos scènes simulées donnent la réponse exacte. Les pièces y sont recoloriées au hasard avec une courte palette commune : même matière en deux couleurs, deux matières de même couleur. La couleur ne dit donc plus rien.

**Ce qui est mesuré** (E256), Qwen3-VL-8B, aucun objet réel à l'apprentissage. Aire entre couples de pièces :

| | sans apprentissage | 1 320 exemples, 88 min | 3 560 exemples, 3 h 39 |
|---|---|---|---|
| vrais objets (5) | 0,617 | **0,784** | 0,770 |
| OpenIllumination (5) | 0,567 | **0,811** | 0,809 |
| chaussures à matières mesurées ou de Blender (12) | 0,622 | 0,778 | **0,815** |
| objets sans sens (7) | 0,576 | 0,828 | **0,838** |
| `sneakers`, ARI du modèle seul | 0,000 | 0,851 | **0,887** |

**Ce qui manque encore** : il coupe trop de matières, et notre chaîne seule trie mieux (0,85 sur les vrais objets, 0,91 sur les chaussures). Il faut donc un modèle plus fort, et pas seulement plus d'exemples.

| Étape | Contenu | Calcul sur L40S | On continue si |
|---|---|---|---|
| 1 | Trois graines du pilote, 330 pas (`GRAINE=1,2,3`), et leur vote | 3 fois 1 h 30 | l'aire gagne 0,05 sur le même modèle sans apprentissage, sur les vrais objets **et** sur les chaussures, pour les trois |
| 2 | Le même nombre d'exemples, avec un modèle plus grand : Qwen3-VL-32B ou Qwen3.8-27B, réparti sur deux à quatre cartes. **Le code d'aujourd'hui tient sur une seule carte : répartition à écrire** | 4 cartes, environ 6 h | 0,05 d'aire de plus que le 8B sur les vrais objets |
| 3 | Des exemples plus proches de la question posée : deux ou trois vues par objet au lieu d'une, et plus de pièces d'une même matière coupées par la lumière | même calcul que l'étape retenue | il coupe moins : sur les vrais objets, au plus une fois et demie le vrai nombre de matières |
| 4 | De bout en bout : chaîne G6 avec ce modèle (`VLM=appris`), sur les vrais objets, OpenIllumination, les chaussures ouvertes et les huit objets sans sens | environ 30 fois 4 min | les vrais objets gagnent 0,02 sur G5, `sneakers` compris, sans perdre 0,02 ailleurs |
| 5 | La preuve : OLATverse et les trois objets fermés, une seule fois | 1 jour-GPU | c'est la note finale |

**À ne pas faire : prolonger le 8B avec plus d'exemples du même genre.** Essayé : les chaussures de synthèse gagnent, le réel non.

Étapes 1 et 2 : environ une journée de GPU. **S'arrêter à la première étape manquée.**

**Ce qui pourrait faire échouer le plan** : le modèle peut apprendre nos scènes et non nos matières. Le témoin de chaque étape est donc toujours un objet réel ou une chaussure à matières mesurées, jamais l'erreur simulée.

### Quel modèle ouvert, et comment s'en servir

Deux recherches du 2027-01-01, sources ouvertes ce jour-là. **[mesuré]** chez nous, **[source]** ailleurs.

- **Aucun modèle n'est prouvé meilleur que Qwen3.8-27B pour comparer des matières** [source : [AppCon-Bench](https://arxiv.org/abs/2611.27453)]. Même matière sous une autre lumière : 0,770, contre 0,757 pour Gemma-4-31B et 0,802 pour des humains. Il dit trop souvent « pareil ». Qwen4 et Inkling n'y sont pas.
- **Qwen4-35B-A3B est le plus pratique** [mesuré] : environ 15 secondes par réponse, deux fois moins que Qwen3.8 à effort moyen, et 0,910 et 0,855 sur les vrais objets et les autres appareils avec trois réponses. Il occupe 40 Go de la carte et 20 Go de mémoire vive.
- **Inkling-2-Mini** fait pareil que Qwen4 avec une seule réponse [mesuré]. Muse-Glimmer-1.5 et ZwZ2-27B-Qwen3.8 n'ont pas été essayés.
- **Il faut montrer l'objet entier, en grand, et la réflexion aide** [mesuré] : Qwen3.8 fait 0,66 sur les chaussures sans réflexion et 0,72 avec. Par couples isolés, Qwen4 fait 0,39 sur quatre chaussures. Agrandir les planches 1,4 fois et poser trois fois la question fait passer Qwen4 de 0,61 à 0,86 sur les autres appareils.

Commandes de service essayées sur une L40S : `labo/vlm.py` dit comment poser la question, et `cluster/vlm_servir.sh` comment lancer vLLM 0.36.0.

### Ce que P9 sait déjà, donc ce qu'il ne faut pas lui apprendre

Un lot où la tête visuelle fait plus de 0,90 d'aire ne lui apprend rien. Mesuré sans apprendre, en dix à vingt minutes chacun : mille pièces de maison du MIT 0,98, montages d'objets d'OpenIllumination 0,98, vrais tissus au hasard 0,98, vrais tissus voisins 0,95 (E240, E252). Nos vrais objets : 0,88 sur MARTINE et Bonn, 0,77 sur OpenIllumination.

### Ce qui a été essayé en petit, et qu'il ne faut pas lancer

- **La chaîne professeur, la tête élève** (E254). Huit objets d'OpenIllumination étiquetés par la chaîne : l'aire **baisse** de 0,905 à 0,888 sur MARTINE et Bonn. Le principe reste mesuré juste (E253 : 94 étiquettes sur 100 sur des objets rigides), mais huit objets d'un seul jeu ne suffisent pas. Rien ne dit que dix-neuf suffiraient.
- **Le réseau qui lit en couleur et en gris** (E249). Le critère est manqué avec la première graine : chaussures 0,864 contre 0,862. Le gain d'OpenIllumination (0,541 à 0,716) tient à un seul objet. La seconde graine n'a pas été finie.

### Commandes, prêtes à copier

Apprendre et répondre ont tourné sur une L40S louée avec ces mêmes commandes Python. **Jamais sous Slurm ni sur Vulcan.** Commencer par l'essai de dix minutes. Installation et comptes : section « Commandes » plus bas et `docs/cluster.md`.

```bash
cd $SCRATCH/materials-segmentation/methode-affinite-contexte
export S=$SCRATCH/affinite-contexte/s; mkdir -p $S/hf $S/fine $S/vlm_poids
# sur le noeud de connexion : un environnement à part, le modèle, les scènes
python -m venv $SCRATCH/vlm_env && source $SCRATCH/vlm_env/bin/activate
pip install torch torchvision transformers peft accelerate scipy pillow zstandard embreex trimesh opencv-python-headless huggingface_hub
(deactivate; python -m venv $SCRATCH/vllm_env && $SCRATCH/vllm_env/bin/pip install vllm)   # le serveur, à part
hf download Qwen/Qwen3-VL-8B-Instruct --local-dir $S/modeles/qwen3vl8
sbatch --array=0,1,3 cluster/v8_lots.sbatch       # 1 200 scènes simulées, w0, w1, et w3 pour les chaussures, une heure par lot. Le pilote en avait 595, des mêmes lois. Ressources du simulateur : REFAIRE_P9.md, étape 1
PYTHONPATH=.:../donnees python -m labo.lampes lister $S/fine/vlm.liste.json $S/scenes/w0 $S/scenes/w1 $S/scenes/w3   # une fois les lots finis, dans l'environnement de la méthode
PYTHONPATH=.:../donnees python -m labo.vlm_apprendre voir $S/fine/vlm.liste.json $S/voir        # à regarder avant tout calcul

# essai de dix minutes, puis les trois graines
export VLM_ENV=$SCRATCH/vlm_env MODELE=$S/modeles/qwen3vl8 LISTE=$S/fine/vlm.liste.json
NOM=essai PAS=20 sbatch --time=00:20:00 cluster/vlm_apprendre.sbatch
for g in 1 2 3; do NOM=A8_$g GRAINE=$g sbatch cluster/vlm_apprendre.sbatch; done
# répondre, sur un noeud de calcul (salloc --gres=gpu:l40s:1). Les objets ont été lus avant par chaine_G puis chaine_G5, avec GARDER=1 : les mesures entre pièces restent
M="$S/cartes/G5_j60_{objet}/mesures/D1c+q~/{objet}.pt"; T="$S/finale_j60/{objet}/G_j60/trame"; O="sneakers moka_pot plate minotaur buddha"
for o in $O; do for t in 0 1 2; do python -m labo.vlm planches "${M//\{objet\}/$o}" $S/finale_j60/$o $S/vlm/${o}__t$t --trame "${T//\{objet\}/$o}" --tirage $t; done; done
(source $SCRATCH/vllm_env/bin/activate; ADAPTEUR=$S/vlm_poids/A8_1 bash cluster/vlm_servir.sh qwen3vl8 $MODELE > $S/serveur.log 2>&1 &)
python -m labo.vlm_apprendre repondre $S/vlm/*__t?/ --sortie $S/vlm_rep/temoin --modele base      # le témoin, sans apprentissage. Attend le serveur
python -m labo.vlm_apprendre repondre $S/vlm/*__t?/ --sortie $S/vlm_rep/A8_1 --modele appris
for r in temoin A8_1; do python -m labo.vlm_juger $S/vlm_rep/$r --planches $S/vlm/*__t?/ --mesures "$M" --trame "$T" --objets ${O// /,}; done
# de bout en bout, serveur allumé : VLM=appris dans une copie de chaine_G6.env, puis labo/reel/chaine.sh
```

### La recette de D1, si l'on veut refaire l'avis physique

Prouvée en petit : à zéro égal, elle fait passer huit chaussures jamais apprises de 0,759 à 0,900 (E244). 105 minutes d'une L40S, et 211 scènes suffisent autant que 1 680. Elle a donné ce qu'elle pouvait. `cluster/v8_lots.sbatch` puis `cluster/v8_d1.sbatch`.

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

## Après la cinquième phase : ce qu'il faut lancer, et dans quel ordre

Écrit le 31 décembre 2026, fiches E188 à E226 de [`TRACKER.md`](TRACKER.md). **Rien n'a tourné sur Vulcan** : les durées viennent d'une L40S d'OVHcloud. Cette section remplace le plan de la section précédente, dont le départ (P2) avait vu des chaussures de la marque de `sneakers`.

**La première priorité a changé : une méthode qui tient sur un autre appareil, d'autres lampes et une autre finesse.** Tout ce qui a été gagné depuis le 28 décembre l'a été sur les photos de MARTINE et sur des rendus qui les imitent. Sur le seul objet lisible d'un autre appareil (`obj_18`), la chaîne fait comme le hasard, et t13, plus ancien et plus simple, fait 0,61. Les étapes 1 à 4, qui réparent des fautes de quelques dixièmes de pour cent, viennent après l'étape 0.

**Ce que la phase a établi, et qui décide de l'ordre.**

1. Sur les cartes rejouées de bout en bout (E226), les fautes viennent des avis (1,46 % de la surface), de la décision (1,60 %, l'émail de la lanterne et la maille de `sneakers`), des contours (0,68 %), presque jamais des pièces (0,11 %). Voir la liste dans [`BILAN_NUIT5.md`](BILAN_NUIT5.md).
2. **Fabriquer des exemples de la faute ne marche pas.** N190, P10 (clair et sombre) et P11 (reflets) l'ont montré : le réseau savait déjà résoudre nos exemples, et la faute est restée. Le seul lot où P9 échoue vraiment (deux pièces lisses de même couleur, loi v7) s'apprend, mais pas ce que les photos ne montrent pas.
3. **Ce qui a marché** : de vrais coloris de tissus, une greffe légère sur DINOv3 et un long apprentissage (P9). La couleur du reflet lue au pic est une bonne mesure, mais le veto qu'on en a tiré coupe un émail (E226) : à refaire.
4. **Lire toutes les poses rend les avis meilleurs, pas les cartes.** Les réseaux séparent enfin les deux plastiques de la radio à 24 poses (de -0,9 à -2,7), mais les têtes, qui n'ont vu aucun reflet, annulent leur avis avec assurance (E214, E216). Les faire taire par une règle ne tient pas : trois matières pures de plus avec une version, une de moins avec une garde supplémentaire (E218, E220). Une petite branche posée après coup pour dire « je n'ai rien vu » reste trop timide (E219).
5. Une perte plus basse, ou une meilleure aire entre pièces, ne dit pas que les cartes seront meilleures (E202, E215). Seules les cartes jugent, **rejouées de bout en bout, témoin compris**. La note attendue (E210) garde les mêmes morceaux et n'a pas vu la lanterne tomber (E226). Les seuils de note attendue des étapes 1 à 3 sont à recalculer sur des cartes rejouées.

### 0. Tenir sur un autre appareil

**Deux causes trouvées, qui s'additionnent : les lampes, et le zéro des têtes** (E225). La chaîne figée, relue sur les mêmes photos et le même maillage, avec les trente lampes les plus proches de la caméra (49° au plus) au lieu de trente réparties tout autour :

| ARI, chaîne figée | lampes tout autour | lampes proches de la caméra | lampes proches **et** réunion plus sévère (-1,5) |
|---|---|---|---|
| `obj_18` (ouvert le 31 décembre) | -0,01 | **0,95** | 0,93 |
| hérisson | 0,02 | **0,97** | 0,97 |
| champignon | **0,92** | 0,65 | 0,88 |
| baleine | 0,19 | pas relue | pas relue |

La dernière colonne est lue sur les pièces, avant les bords, à un niveau choisi en voyant les vérités. Elle dit où sont les causes, pas ce que la chaîne saurait faire. Le même niveau ferait tomber nos dix-neuf objets de 0,945 à 0,897 : durcir la réunion pour tous n'est pas la réponse.

- **Nos réseaux n'ont presque jamais vu une lampe derrière l'objet.** Sur l'autre appareil, 73 % des lampes sont à plus de 60° de la caméra, la moitié à plus de 90°. Dans MARTINE, aucune (45° au plus).
- **Ce que cela casse** : M1 et N115 disent « matières différentes » à l'intérieur d'une même matière (-0,5 et -0,7 au lieu de 0). Les têtes DINOv3, dont le zéro est trop haut d'environ 2 partout, ne sont plus corrigées par eux, et tout se réunit.
- **Ce n'est pas la lampe seule.** De trois de nos scènes rendues avec des lampes tout autour, une seule s'effondre (le tambour, de 0,94 à 0,33 sur les pièces). Le sac et la lanterne ne bougent pas. Il faut sans doute aussi une vraie matière à fibres, ou un maillage reconstruit, que nos rendus n'ont pas. **Pas encore vérifié.**
- **Un second tirage de lampes proches** réussit aussi `obj_18` (0,95) : ce n'est pas un hasard de lampes.
- **Sans réponse, faute de temps** : la baleine, un second tirage de lampes tout autour, et le maillage reconstruit.
- **Innocents** : le format JPEG (sur une scène), les mesures en plus de M1 et N115 (sur `obj_18`), la trame, l'épreuve du décor.

**Dans l'ordre.**

1. **Avant tout calcul long, deux corrections sans réseau neuf, à essayer ensemble.** (a) Pour chaque vue, ne lire que les lampes à moins de 60° de la caméra quand il y en a assez : une règle d'angle, valable pour tout appareil (P8). (b) Recentrer l'avis des têtes par une constante mesurée sans vérité, par exemple sur deux objets d'une seule matière posés côte à côte devant le même appareil. Chacune seule laisse un objet sur trois en échec. **Elles se prouvent sur des objets neufs**, pas sur ceux-ci, qui les ont inspirées. Coût : dix minutes par objet.
2. **Ensuite, apprendre les autres lampes et un zéro juste**, pour les appareils qui n'ont pas de lampes proches. C'est l'entraînement ci-dessous.

**Ce que notre simulateur n'a jamais montré, ou presque.** Relu dans `labo/sim2/usine.py` (`dispositif`, `prise_de_vue`, `cameras`) et mesuré sur quatre objets de l'autre appareil :

| | Ce que les réseaux ont vu | L'autre appareil | À tirer au hasard |
|---|---|---|---|
| Lampes | fixées à la caméra (15 % de scènes à lampes fixes dans l'ancien simulateur de t13), à 60° au plus de son axe, 85° pour une scène sur cinq | fixes autour de l'objet, de 24° à 155° de la caméra | la moitié des scènes avec des lampes fixes dans la pièce, de 8 à 140, jusqu'à 170° de l'axe |
| Matières à fibres | tissus plats, au plus un duvet peint dans le relief (`reliefs.py`) | peluche, fourrure, feutre | des poils et des fibres rendus comme des fibres, éclairés par derrière |
| Maillage | bruit de 0,01 à 0,08 mm | reconstruit, facettes de 0,6 à 0,9 mm, normales fausses de 6 à 9° | facettes de 0,05 à 2 mm, lissage, trous et bosses de 0 à 1 mm |
| Exposition | la même pour toutes les scènes, à 40 % près | réglée par lampe | un facteur de 0,2 à 5 par scène |
| Format | flottant, jamais saturé | JPEG 8 bits, 0,04 % de blancs coupés | 16 bits, 8 bits, JPEG de qualité 60 à 98, courbe de contraste mal inversée, blancs coupés |
| Finesse | 0,14 à 0,6 mm par pixel | 0,10 à 0,19 mm : la même | 0,08 à 1,5 mm |

**L'entraînement proposé.**

1. **Loi `v8`, « appareils »** : la loi v6 (sans chaussures) avec le tableau ci-dessus, et **chaque scène photographiée par deux appareils tirés au hasard**.
2. **Un réseau physique neuf (D1), deux graines.** À la perte par couples s'ajoute un accord entre les deux appareils, **pondéré par ce que chacun a vu** : si un seul montre le reflet, l'autre n'a pas à être d'accord.
3. **Les têtes DINOv3 : corriger d'abord leur zéro par une constante.** Il est faux de -2 des deux côtés, donc une constante suffit peut-être. L'apprendre avec la tête ne vient qu'après, avec le risque qu'il se décale encore ailleurs.
4. **De vraies photos de matières à fibres sous des lampes tout autour.** OpenIllumination en a, moins les cinq objets gardés. C'est la seule façon sûre de montrer une vraie fourrure éclairée par derrière.

| Étape | Calcul mesuré sur une L40S | On continue si |
|---|---|---|
| Lampes proches et têtes recentrées, sur des objets neufs d'un autre appareil | 10 minutes par objet | elle fait mieux que t13 et que la chaîne figée. Sinon, revenir au diagnostic |
| Loi v8, 200 scènes doublées, planches regardées en grand | plusieurs jours d'écriture pour les fibres (supposition), 10 minutes de carte | **porte de réalisme : M1 et N115 y perdent autant que sur la vraie photo** (0,62 au lieu de 0,90). Nos rendus à lampes tout autour ne la passent pas encore |
| 12 000 scènes, deux appareils chacune | 8 à 16 h, à répartir en tâches d'une heure | |
| D1, deux graines | 90 minutes à 3 h chacune | au tiers : aire au-dessus de 0,80 sur les scènes v8 de contrôle à lampes lointaines, sans perdre plus de 0,02 sur nos objets. Les trois peluches restent un garde-fou, pas un point d'arrêt |
| Chaîne entière sur le juge | 6 à 10 minutes par objet | voir le juge |

En tout, 2 à 4 jours de L40S après l'écriture. C'est le premier calcul long à lancer, avant toute réparation de la radio ou du sac.

**Le juge, à construire et à prouver avant l'entraînement.** Nos objets sont usés, et une note moyenne sur nos dix-neuf objets n'a pas vu venir l'échec. Un premier plan du juge a été attaqué par un agent neuf, et sa plus grosse faille était réelle : des appareils simulés, avec les défauts mêmes que l'entraînement enseigne, ne mesurent que « tenir dans notre simulateur ». Voici le plan corrigé.

- **Un contrôle d'abord, sans quoi le juge ne vaut rien : la chaîne figée doit y échouer, et t13 y faire mieux**, comme sur `obj_18`. Si elle réussit, le juge ne montre pas ce qui nous arrive, et on ne lance aucun entraînement.
- **De vraies photos d'objets à plusieurs matières, prises par un autre appareil.** C'est la note qui décide. OpenIllumination n'a que 20 objets photographiés lampe par lampe, presque tous d'une seule matière : cela ne suffit pas. Il faut donc en photographier (une dizaine d'objets, avec le banc des encadrants ou un simple appareil fixe et des lampes déplacées), ou en trouver.
- **Annoter des couples de points, pas des cartes entières.** Dix à vingt couples « même matière » et autant de couples « matières différentes » par objet, en quelques minutes. **Les deux sortes se notent à part** : répondre « même matière » partout ne doit rien rapporter.
- **Des lots scellés qui s'usent un par un.** Chaque version finie ouvre un lot, une seule fois, puis ce lot rejoint le développement.
- **Les scènes simulées ne font que le tri.** Quarante scènes faites par un agent neuf, chacune sous quatre appareils, disent vite si une version s'effondre. La note est la plus basse des quatre. Une réussite là ne prouve rien sur de vraies photos.
- **La taille du lot.** Sur un autre appareil, une carte réussit ou échoue : l'écart d'un objet à l'autre vaut environ 0,45 d'ARI. Huit objets ne voient qu'une différence de 0,3, vingt-quatre une différence de 0,2. Les couples de points disent plus avec moins d'objets. Le bruit de cette note est à mesurer avant de fixer un seuil.
- **Une réussite, écrite d'avance** : sur un lot réel neuf, 85 % de chaque sorte de couples justes, et mieux que t13. En dessous, on n'annonce pas que la méthode tient ailleurs.

### 1. Une tête qui dit aussi ce qu'elle a vu

La faute la plus chère vient de là (E216). Entre deux pièces lisses de même couleur, nos têtes répondent « même matière » avec assurance, qu'elles aient vu un reflet ou non. Trois raccourcis ont été essayés et rejetés le dernier jour. Reste à l'apprendre pour de bon :

- la tête rend sa description et une sûreté, apprises ensemble, tête et greffe dégelées (`labo.surete` en est le début : la même perte, un doute retiré des deux côtés de la cote)
- la moitié des scènes à éclat seul (`--loi v7`) avec des **façades planes, entourées de détails**, où aucune photo ne montre de reflet. C'est ce qui manquait à E219 : ses formes courbes montrent toujours un reflet quelque part
- les réseaux physiques lisent toutes les poses (`labo.reunir --toutes`). À huit poses, ils voient mal la radio

| Étape | Calcul mesuré sur une L40S | On continue si |
|---|---|---|
| Scènes v7 avec façades planes | 1 500 à 3 000 scènes par heure | P9 y fait moins de 0,80 d'aire (0,76 sur v7 aujourd'hui). Au-dessus de 0,90, le lot n'apprend rien |
| Tête à sûreté, depuis P9, 6 000 pas, deux graines | 1,7 s par pas, 3 h chacune | au pas 1 500 : doute de la radio au-dessus de 0,8 par pièce, sous 0,2 sur le tissu, le noyer et `sneakers` (E219 : 0,18 et 0) |
| Les objets à toutes leurs poses | 5 à 10 min par objet à 24 poses, 30 min pour `sneakers` à 48 | erreur entre points sous 0,205 |
| Cartes | une heure de processeur | note attendue au-dessus de 0,947, et ni `moka_pot`, ni `sneakers`, ni la théière en baisse de plus de 0,02 |

**À mesurer avant tout apprentissage, pour n'importe quel lot** : ce que P9 en fait déjà. P10 et P11 ont appris des exemples qu'elle résolvait à 0,97 et 0,95.

### 2. Donner de vraies photos aux têtes, au lieu de scènes simulées

C'est la seule façon d'attaquer les causes 2 qui restent. Les images existent, l'annotation n'est presque pas nécessaire :

- **objets d'une seule matière, en photo réelle sous beaucoup de lampes et de poses** : une matière vue sous toutes ses orientations et tous ses éclairements, ce que nos montages de tissus à plat n'ont pas. Candidats : OpenIllumination (64 objets, moins les cinq gardés), les objets non annotés de MARTINE, moins `lego`, `rock` et les sphères
- **deux objets côte à côte dans un montage** font un couple « deux matières » sûr, avec le bruit et les reflets d'une vraie prise de vue
- **de vrais coloris** : RoboCloth (58 séries triées, `resultats/series_coloris.json`), déjà dans P9

| Étape | Calcul mesuré sur une L40S | On continue si |
|---|---|---|
| Trier les objets d'une seule matière, une planche par objet, à l'œil | à la main | au moins 25 objets sûrs |
| Lectures sous lampes et relief, montages | 1 300 lectures par heure | une planche regardée en grand |
| Trois graines de la recette P9 avec ces montages pour un quart, 12 000 pas | 1,6 s par pas, 27 Go, 5 h 30 chacune | au pas 4 000 : radio, brillant et satiné sous +1 (P9 est à +2,2), et cuir rouge et noir du sac au-dessus de 0 |
| Cartes, à la place de P9 et P9b | une heure de processeur | note attendue au-dessus de 0,942 de 0,01 au moins, borne basse au-dessus de zéro, **sur des objets neufs** |

**Point d'arrêt principal** : la radio et le sac au pas 4 000. P10 et P11 s'y sont arrêtées toutes les deux. Si de vraies photos n'y changent rien non plus, l'avis des têtes ne se corrige pas par les données, et il faut lire l'éclat autrement (étape 3).

### 3. Donner l'éclat aux têtes comme une mesure

LINO-UniPS (MIT, E205) lit une rugosité juste sur de vraies photos, sans rien savoir de nos objets : brillant 0,09 pour 0,08, noyer 0,60 pour 0,60, caoutchouc 0,77 pour 0,80. Seul, il se tait trop souvent. À donner en entrée de la tête, avec la part de surface vue au miroir, pour qu'elle apprenne quand le croire.

- Calcul : 4 s par vue. 21 000 lectures d'apprentissage font 24 h de L40S, à répartir en tâches d'une heure.
- On continue si, à perte égale ailleurs, brillant et satiné de la radio passent sous 0 sans que l'aluminium brossé de `moka_pot` se coupe (17 % de coupes à tort quand il était lu seul).

### 4. Des cellules plus petites, pour des contours à 0,5 mm

Tous les avis tombent de 0,96 à 0,86 d'aire sur les pièces minces (E211), et 40 % des fautes de contour viennent de la grille de cellules. **Lire des photos plus fines ne suffit pas** (E223) : `sneakers` en d2 donne 0,779 contre 0,778 en d4, et le même F à 0,5 mm (0,647 et 0,651), parce que la chaîne garde des cellules de même taille sur l'objet, environ 0,7 mm. Des photos plus fines ne font pas de mal non plus : onze scènes de synthèse font 0,912 deux fois plus fin, contre 0,891, à nombre de poses égal (E226).

| Étape | Calcul mesuré sur une L40S | On continue si |
|---|---|---|
| Réseaux et têtes au pixel réappris avec la taille de cellule tirée au hasard entre 0,2 et 1 mm. Pièces et trame : exprimer chaque taille en millimètres | 90 minutes par réseau | mêmes cartes à cellules de 0,7 mm, à 0,01 près |
| `sneakers` en d2 à cellules de 0,35 mm | une heure de chaîne, mesures quatre fois plus lourdes | F à 0,5 mm au-dessus de 0,68, pour 0,65 aujourd'hui |

### Ce qu'il ne faut pas relancer

Réseaux physiques réappris sur des chaussures ou des matières voisines (N146, N155, N190). Scènes simulées faites pour une faute (P10, P11). RealMat (nos têtes y font déjà 0,95). Comparateur de groupes (E206). Pesées par domaine, par netteté, par hésitation, par unanimité (E203, E204, E208, E215, E218, E220). Vote de plusieurs cartes (E222). Bords au pixel (E199). Troisième graine de P9 (E192).

### Avant tout calcul : l'audit des formes

Des modèles interdits sont passés deux fois entre nos filtres, parce que chaque liste était faite à la main : 125 scènes de chaussures de la marque de `sneakers` dans trois lots, et une cafetière italienne dans trois autres. Une scène composée range en plus plusieurs modèles dans un même champ, séparés par « + ». Chercher modèle par modèle, dans la source ET le titre, sur tous les lots, et refuser de lancer sinon.

### Ce qui vaut plus que tout calcul

De vrais objets neufs et annotés. Une carte se joue sur une ou deux réunions par objet. Un gain de 0,023, avec un intervalle à 95 % de 0,009 à 0,039 sur dix-neuf objets, s'est effacé quand la chaîne a été rejouée en entier (E226). Nos objets de développement sont usés : ils ont servi à une trentaine de grilles.

### Commandes

```bash
# la chaîne entière sur un objet, de ses photos à sa carte, sans vérité : environ dix minutes à 24 poses
bash labo/reel/chaine.sh <objet> labo/reel/chaine_p9zq.env <jeu>:<tier>:<poses>:<objet>
# recette de P9, une tâche par graine. Une tâche coupée reprend à son dernier multiple de 500 pas
python -m labo.tete_fine apprendre $S/fine/V1.pt --simulees $S/fine/v.liste.json --photos $D/dms --dumas $D/dumas --socle $S/e114/L12.pt --trame $S/recul/mm1.pt \
  --relief --greffe 12 --rang 16 --taux_corps 1e-4 --taux 5e-4 --taux_socle 0.1 --graine 21 --pas 12000 --lot 4 --images 5 --cote 768 --part 0.6 --part_dumas 0.2 \
  --couleur 0.15,0.5,0.5 --decor 0.15 --paires 0.5 --parts "rcS:3,vR3:2,vB2:1.5,vM2:1,vS1:1.5,vN1:1.5,vD1:2,vA1:1,vB1:1,sB1:1,mB1:2.5" --sans_reserve scenes_ecartees_v3.json --ouvriers 7
# contrôle en route, sur les couples de matières de nos objets
python -m labo.reel.couples_tetes P9=<avis> V1=<avis> --objets d09_radio,d04_sac,d10_manette --rapport
# juger une version : cartes, puis note attendue sous vingt secousses des poids
python -m labo.reel.note_attendue P9=<mesures>:<poids.json>:-0.6:repare V1=<mesures>:<poids.json>:<niveau>:repare --trame <dossier> --pic <dossier>
```

## Risques

- Le lot de validation a servi à deux versions de la mission. Pour l'étape 4, rendre de nouvelles scènes.
- Le verdict gelé de `verdict/` a été noté : il ne peut plus juger une nouvelle version sans biais.
- La banque vient d'Objaverse, dont chaque modèle a sa licence. Elle sert à entraîner et ne doit pas être redistribuée.
- Le calage dépend de `rock` et de deux sphères de MARTINE. Aucun autre appareil n'a été essayé (P8).
