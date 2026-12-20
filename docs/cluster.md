# Le cluster Vulcan

Relevé le 2026-12-08 depuis un compte du groupe, complété par la documentation publique de Vulcan
(https://ualberta-rcg.github.io/ragflow-wiki-data/base/clusters/vulcan/) et celle des clusters PAICE. Le dépôt est
public : aucun identifiant de compte n'est noté ici.

## En bref

- Vulcan est un cluster de l'Alliance de recherche numérique du Canada, du réseau PAICE, géré par l'Université de
  l'Alberta et Amii. Il est réservé à la recherche en IA.
- Connexion : `ssh <compte>@vulcan.alliancecan.ca`. Le nœud de connexion vu est `vulcan3`. L'Alliance impose une
  authentification multifacteur pour SSH (à confirmer).
- Allocation SLURM : `aip-hervete`, à passer dans `--account`.
- Système : Ubuntu 24.04.5. Logiciels de l'Alliance sous `/cvmfs/soft.computecanada.ca`, chargés avec `module`.
- Portails : Open OnDemand et métriques sur https://metrix.vulcan.alliancecan.ca.

## Matériel

- Environ 250 nœuds GPU. Chacun a 4 NVIDIA L40S de 48 Go, 64 cœurs (2 Intel Xeon Gold 6448Y) et 512 Go de mémoire.
- Une vingtaine de nœuds acceptent le partage d'un GPU entre plusieurs tâches (`shard:l40s:16`).
- 2 nœuds sans GPU (64 cœurs, 128 Go) pour les partitions CPU, et 2 autres dans la partition interactive.
- Réseau Ethernet 100 Gb/s avec RoCE.

## Partitions et durées

On ne choisit pas la partition. SLURM la déduit de la durée demandée (`--time`) et des GPU demandés, et une tâche en
attente apparaît dans plusieurs partitions à la fois.

| Durée maximale | Partitions GPU (`bygpu` par GPU, `bynode` par nœud entier) | Nœuds GPU | Partitions CPU |
|---|---|---|---|
| 3 h | `gpubase_bygpu_b1` (par défaut), `gpubase_bynode_b1` | 230 | `cpubase_bycore_b1`, `cpubase_bynode_b1` |
| 12 h | `gpubase_*_b2` | 215 | `cpubase_*_b2` |
| 1 jour | `gpubase_*_b3` | 147 | `cpubase_*_b3` |
| 3 jours | `gpubase_*_b4` | 147 | `cpubase_*_b4` |
| 7 jours | `gpubase_*_b5` | 30 | `cpubase_*_b5` |
| 8 h, interactif | `gpubase_interac` | 244 | `cpubase_interac` (3 h) |

- Plus une tâche est courte, plus elle a de nœuds possibles. Mais la file des tâches courtes est aussi la plus chargée.
  Relevé du 2026-12-08 : environ 490 tâches en attente et 310 en cours sur `gpubase_bygpu_b1`, 12 en attente et 31 en
  cours sur `gpubase_bygpu_b5`.
- Pour nos rendus, des tâches de moins de 3 h, une scène par tâche, sont le meilleur choix.

## Limites de l'allocation

- QOS `normal` et `interac`. QOS `normal` : aucune limite affichée. QOS `interac` : 4 tâches en même temps par
  utilisateur.
- Tableaux de tâches : jusqu'à 1 001 éléments (`MaxArraySize = 1001`), donc indices 0 à 1000.
- `DefMemPerNode = UNLIMITED` : toujours préciser `--mem` (ou `--mem-per-cpu`) dans les tâches.
- La priorité dépend du partage équitable entre utilisateurs de l'allocation (`sshare -U -A aip-hervete`). Elle baisse
  à mesure qu'on consomme.
- Une session interactive d'une L40S a été accordée sans attente notable le 2026-12-08.

## Quota de calcul (Q17)

Recherché le 2026-12-12 dans la documentation, après la réponse des encadrants, qui ne connaissent pas de quota chiffré.

Ce que disent les sources :

- Les clusters PAICE (Vulcan, Killarney, tamIA) ne passent pas par le concours d'allocation de l'Alliance. Chaque
  projet `aip-*` appartient à l'un de quatre niveaux, qui reçoivent 45 %, 40 %, 10 % et 5 % des parts du cluster.
  La part d'un niveau est divisée à égalité entre ses projets
  (https://ualberta-rcg.github.io/ragflow-wiki-data/base/general/accessing_the_paice_clusters/).
- Une allocation de calcul n'est pas un plafond. C'est un usage moyen visé. Le planificateur donne la priorité aux
  groupes qui ont peu consommé récemment. Un groupe qui dépasse sa part peut continuer à lancer des tâches, mais elles
  passent après celles des autres pendant un temps. Le passé compte de moins en moins, avec une demi-vie
  (https://ualberta-rcg.github.io/ragflow-wiki-data/base/running-jobs/allocations_and_compute_scheduling/ et
  https://ualberta-rcg.github.io/ragflow-wiki-data/base/policies/rac_faq/).
- Durée maximale d'une tâche sur Vulcan : 7 jours
  (https://ualberta-rcg.github.io/ragflow-wiki-data/base/clusters/vulcan/).

Conséquences pour nous :

- Il n'y a pas de limite précise ni nette de L40S ou de jours-GPU à ne pas dépasser. La vraie contrainte est la
  priorité du groupe de l'encadrant : nos tâches consomment sur l'allocation `aip-hervete`, et chaque heure de GPU
  fait passer après les tâches de tout ce groupe. L'ordre de grandeur visé par le projet (10 à 20 jours-GPU voire un
  peu plus, répartis sur plusieurs GPU sur 5 à 10 jours réels, sans abuser) est précisé dans `PROJET.md`.
- Le niveau de l'allocation `aip-hervete` et sa part ne sont pas connus. Le relevé du 2026-12-08 n'a vu aucune limite
  sur la QOS `normal`, mais l'association de l'allocation peut en avoir.

À relever sur le cluster (non fait, commandes standard de SLURM, non vérifiées sur Vulcan) :

```bash
sshare -l -A aip-hervete
sacctmgr show assoc account=aip-hervete format=account,user,fairshare,grptres,maxtres,maxjobs
sacctmgr show qos normal format=name,maxtrespu,maxjobspu,maxsubmitpu
```

La première donne la part de l'allocation et sa consommation récente. Les deux autres donnent les limites
éventuelles de GPU et de tâches en même temps.

## Stockage

| Espace | Chemin | Taille | Usage |
|---|---|---|---|
| Home | `/home/$USER` | 50 Gio | code, scripts, petits environnements. Sauvegardé |
| Scratch | `$SCRATCH` = `/scratch/$USER` | 5 Tio par utilisateur | rendus, données de travail. Pas de sauvegarde, fichiers inactifs purgés |
| Project | `/project/aip-hervete/`, lien `~/projects/aip-hervete` | 5 Tio partagés par toute l'allocation | données à garder. Sauvegardé |
| Disque local | `$SLURM_TMPDIR` | disque NVMe du nœud, partagé entre les tâches du nœud | copie des textures et du modèle pendant une tâche. Effacé en fin de tâche |

- Les fichiers non lus depuis deux semaines passent sur disque lent. Le premier accès suivant est plus lent.
- Quotas : `diskusage_report`. La commande `quota` n'existe pas sous ce nom.
- Place largement suffisante : MatSynth complet (433 Go) et des centaines d'objets rendus (0,6 à 0,85 Go chacun)
  tiennent dans le scratch. Les données à garder iront dans `/project`, qui est partagé avec l'allocation.

## Logiciels

- Blender : modules `blender/4.0.2` et `blender/4.2.8` (version du projet).
- CUDA 12.2, 12.6, 12.9 et 13.2. gcc 12.3, 13.3 et 14.3.
- Python 3.10 à 3.14 en modules. `python3` du système : 3.11.4.
- Pas de conda en module. L'Alliance recommande un `virtualenv` et les roues de son dépôt
  (`pip install --no-index ...`). PyTorch 2.14.1 y est disponible pour Python 3.12, 3.13 et 3.14 (`avail_wheels torch`).

## Réseau et transferts

- Le nœud de connexion a accès à Internet (Hugging Face répond).
- Les nœuds de calcul n'y ont pas accès, sauf quelques domaines autorisés par un proxy. Il faut donc télécharger
  MatSynth, MARTINE ou DTC depuis le nœud de connexion vers `$SCRATCH`, jamais depuis une tâche.
- Transferts avec un PC : `scp` ou `rsync` vers `vulcan.alliancecan.ca`, ou Globus (collection « Vulcan Globus v5 »)
  pour les gros volumes.

## DyNSR

- Absent de l'espace du cluster au 2026-12-08. Le code est fourni par l'encadrant, hors dépôt, et DyNSR est mis de côté
  pour l'instant. Il demande un GPU CUDA.

## Test GPU de Blender (fait le 2026-12-08)

```bash
salloc --account=aip-hervete --gres=gpu:l40s:1 --cpus-per-task=8 --mem=32G --time=0:30:00
nvidia-smi
module load blender/4.2.8
blender -b --factory-startup --python-expr "import bpy; p=bpy.context.preferences.addons['cycles'].preferences; [print(t, [(d.name, d.type) for d in (setattr(p, 'compute_device_type', t), p.get_devices(), p.devices)[2]]) for t in ('CUDA', 'OPTIX')]"
exit
```

Si `module load blender/4.2.8` échoue, `module spider blender/4.2.8` indique les modules à charger avant.

Résultat du 2026-12-08 :

- `nvidia-smi` : une NVIDIA L40S, pilote 595.112.07 (CUDA 13.2 au plus), 46 068 Mio de mémoire utilisable.
- Blender : `Blender 4.2.8 LTS (hash 7685fdbb99ae)`, le même commit que la version portable du PC. Les rendus du PC et
  du cluster sortent donc de la même version de Cycles.
- Périphériques vus par Cycles : la L40S en CUDA et en OptiX, et le processeur Xeon Gold 6448Y.
- Conclusion : on peut rendre en OptiX, le mode le plus rapide sur cette carte.

Taper les commandes une par une, après que l'invite a changé pour le nom du nœud de calcul. Collées d'un bloc avec
`salloc`, les lignes suivantes peuvent être perdues au moment où `salloc` ouvre le terminal du nœud.
Pour vérifier qu'aucune réservation ne reste ouverte : `squeue -u $USER`, puis `scancel <numéro>` si besoin.

## Retours d'expérience Vulcan (relevés le 2026-12-20)

Pièges techniques rencontrés sur L40S (CUDA 13.2, Python 3.13, PyTorch 2.14.1) lors des premiers essais :

- **Lancer de rayons avec `trimesh` et `rtree`** : la roue Alliance `rtree 1.4.1` demande `module load libspatialindex`.
  De plus, `trimesh.ray.ray_triangle` (`rtree`) matérialise les paires rayon-triangle en bloc et déclenche un OOM RAM
  (> 48 Go) dès ~55 000 rayons sur un maillage dense. Sans `embreex`, prévoir un lancer par paquets ou un lancer
  sténopé en mémoire bornée.
- **Workspace cuSOLVER sur `torch.linalg.eigvalsh`** : sur L40S CUDA 13, appeler `eigvalsh` sur des lots de matrices
  2 × 2 (`[16, 4096, 2, 2]`) alloue 32,76 Gio de workspace cuSOLVER et peut provoquer un OOM VRAM. Remplacer les
  petits systèmes (`<= 4`) par des formules fermées ou une Cholesky PyTorch pure évite cet appel.
- **Fragmentation VRAM PyTorch** : exporter `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` dans les scripts SLURM
  stabilise le pic mémoire sur L40S.

## À régler

- Les comptes de l'Alliance sont personnels : chacun travaille avec son propre compte, rattaché à l'allocation. Ne
  jamais partager ses identifiants.
- Encore à relever : temps d'un rendu de synthèse et d'un entraînement sur une L40S, authentification multifacteur.
