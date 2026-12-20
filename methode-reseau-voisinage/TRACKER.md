# Tracker de la methode reseau-voisinage

Suivi de la methode `Shared-PyrStencil-Multicut` (V1) : questions, decisions datees, journal, experiences,
bibliographie et prochaines etapes. Le socle commun est dans `PROJET.md` a la racine du depot et les regles dans
`AGENTS.md`. Les chemins locaux partent de `methode-reseau-voisinage/`.

## Etat au 2026-12-20

**V1 arretee apres resultat negatif confirme en evaluation gelee (E004 et E005).**

La chaine V1 valide ses verrous CPU (E001, `88/88` tests `pytest`), son debit GPU (E002 sur Modal, E003 sur Vulcan) et
sature ses metriques internes sur le micro-simulateur F2 au pas 20 000 (`T1 AUC = 0,9966`, `T2 = 3,4 %`, `cert 1,9 %`,
`T3 = 0,00 %`). En revanche, en evaluation gelee sur 16 scenes reelles MARTINE et synthetiques Cycles, elle obtient
`ARI <= 0,014` sur les 12 scenes multi-materiaux en E005 (`V = 8`) et `|ARI| <= 0,007` sauf `moka_pot = -0,101` en
E004 (`V = 3`), avec un effondrement a `K = 1` sur 10 scenes sur 16 en E005. Les causes mesurees, lues dans le code et
derivees analytiquement sont consignees dans `autopsie-v1.md`. Aucun reentrainement ni reglage de seuil n'est prevu sur
cette V1. La suite des travaux s'oriente vers les petites regions compactes a signatures angulaires denses dans le plan
S30 de `methode/ajustement-physique`.

## Questions ouvertes

- [x] **S01.** Le debit du micro-simulateur F2 sur 1 L40S atteint-il le seuil minimal de 50 chartes/s (cible 150+) sans
      ecrire d'EXR sur disque ? -> **Oui, tranche par E002 et E003** : `695` a `838 chartes/s` pour F2 seul (`722,2`
      sur Vulcan L40S), pic VRAM `1,00 Gio`, `0 Go` d'EXR ecrits.
- [x] **S02.** Un seul membre V1 entraine sur F2 depasse-t-il 0,85 d'AUC sur veines contre marche (T1) tout en gardant
      moins de 10 % de faux `J` sur imprimes vernis et trame noir/blanc (T2) et moins de 5 % de faux `J`/`C` haute
      confiance en bande aveugle (T3) ? -> **Oui sur le perimetre F2, tranche par E004** (pas 20 000 = 320 000
      chartes) : `T1 AUC = 0,9966`, `T2 = 3,4 %` (certifie `1,9 %`, `ARCH_PRINT = 5,1 %`, `ARCH_BW = 1,7 %`),
      `T3 = 0,00 %`. Voir **S05** pour le transfert vers les scenes gelees.
- [x] **S05.** Les scores T1, T2 et T3 mesures sur F2 predisent-ils la separation des materiaux sur les scenes gelees
      MARTINE et du banc ? -> **Non pour la V1, tranche par E004 et E005** : `ARI <= 0,014` sur les 12 scenes
      multi-materiaux (`moka_pot = -0,101` en E004, `K = 1` sur 10/16 scenes en E005) malgre `T1 = 0,9966` sur F2.
      Detail des causes dans `autopsie-v1.md`.
- [ ] **S03.** Sur `rock` d8 reel (T6 sur Vulcan), la calibration globale retrouve-t-elle le biais de 8 a 16 % des LED
      basses a 3 points pres ? -> **Non mesuree (V1 arretee)** : le `dry-run` sur `rock` d8 est verifie en E001 sans
      fuite `verite/`, mais l'audit multi-poses des gains n'a pas ete lance avant l'arret de la V1. A reprendre si
      `calibrate_led_gains` est reutilisee.
- [ ] **S04.** Quel gain apporte l'ajout des BRDF mesurees MERL `fp16` et d'un ensemble de 3 membres sur Vulcan par
      rapport a la V1 analytique a 1 membre ? -> **Sans objet (V1 arretee)** : les extensions V2 sont abandonnees.

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-20 | Creation de la methode `reseau-voisinage` sur la branche `methode/reseau-voisinage`, implementant une V1 epuree du Blueprint 1 (`Shared-PyrStencil-Multicut`) | Eviter une architecture trop lourde au premier jet (1 membre `SetConv2D`, pas de RGL-EPFL, pas d'atlas `d4` complexe) tout en validant toutes les garanties physiques et mathematiques (F1, F2, oracle `D^2`, garde d'albedo en 2 temps) avant Vulcan |
| 2026-12-20 | Repli analytique propre dans `merl.py` lorsque les fichiers MERL ne sont pas presents sous `MATERIALS_SEG_DATA/materials/merl/`, et repli CPU GAEC + Kernighan-Lin + stabilite dans `multicut.py` si `nifty` n'est pas installe | Permettre tous les tests CPU sur Windows et le smoke test GPU sans dependance C++ bloquante, tout en gardant la compatibilite MERL et `nifty` sur Linux/Vulcan |
| 2026-12-20 | Verification GPU courte et bornee sur Modal (1 L40S, plafond strict de 30 min cumulees) uniquement pour mesurer le debit F2 et executer un mini-smoke test T1/T2/T3, le gros entrainement restant strictement reserve a Vulcan | Detecter et corriger les defauts GPU/VRAM/convergence avant l'acces a Vulcan sans consommer le budget Modal en entrainement long |
| 2026-12-20 | Estimation de la base diffuse `a_{x,v,c}` par `(site, vue)` dans `calibrate_led_gains` (`barrier.py`) avec passe d'amorce puis filtrage `[Q20, Q70]` corrige du gain courant | En multi-vues, melanger vues rasantes et frontales introduisait un biais de Fresnel atteignant 22 % sur les gains. La base par vue ramene l'erreur max a `0,27 %` (seuil `2 %`) |
| 2026-12-20 | Compensation affine locale sur `[1, rho]` dans `extract_micro_slope` (Lemme F1-4, `barrier.py`) | Sur imprimes vernis multi-vues, diviser directement `G - B[G]` par un albedo sombre `rho = 0,05` amplifiait les residus multiplicatifs (Fresnel + gains) a 41 % de faux relief. La regression locale sur `[1, rho]` ramene le faux relief a `1,23 %` (seuil `5 %`) tout en conservant le signal du tissage a 10 deg |
| 2026-12-20 | Remplacement de `torch.linalg.eigvalsh` et `torch.linalg.solve` dans `barrier.py` par des formules fermees 2x2 et une Cholesky PyTorch pure pour `q <= 4` | Sur L40S CUDA 13, `torch.linalg.eigvalsh` sur `[16, 4096, 2, 2]` allouait `32,76 Gio` de workspace cuSOLVER et declenchait un OOM au pas 2. Les formules fermees eliminent 100 % des appels cuSOLVER et reduisent le pic VRAM F2+F1 de `33,2 Gio` a `1,00 Gio` |
| 2026-12-20 | Activation du gradient checkpointing CUDA dans `SetConv2DBlock` (`model.py`), sous-echantillonnage a 4 jumeaux positifs pour `L_inv` (`cli.py`) et `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` dans les `.sbatch` | Sans checkpointing, le double passage avant/jumeau a `B = 16, K = 48` depassait 36 Gio de VRAM. Ces trois ajustements stabilisent le pic VRAM d'entrainement a `12,0 Gio` sur L40S (marge > 32 Gio) |
| 2026-12-20 | Poids de classe fixes `TRAIN_CLASS_WEIGHTS = (2.5, 1.0, 1.0)` a l'entrainement associes a la correction exacte d'a priori bayesien `adjust_logits_for_prior` a l'evaluation (`model.py`, `cli.py`), et filtrage des chartes homogenes dans `_supcon` | Le tirage `mixed` initial ne contenait que 6,1 % de `J` et la correction inverse manquante gonflait les faux `J` sur T2 (32 %). La ponderation fixe avec soustraction exacte de `log(w)` a l'inference stabilise la calibration et ramene `T2` faux certifie a `5,00 %` |
| 2026-12-20 | Alignement des metriques T2/T3 sur le critere exact de certification de la garde (`p_J >= tau_j` et `p_U <= tau_u`), reutilisation de `donnees.evaluation`, audit `sys.addaudithook` en direct sur `verite/`, `exec python` et sauvegarde atomique dans `cli.py` et `.sbatch` | Suite a la revue croisee sur `evaluation.py`, `cli.py` et `cluster/` : garantir la coherence stricte entre metriques de test et garde Multicut, la reproductibilite des reprises SLURM et l'honnetete des sorties de dry-run |
| 2026-12-20 | Calibration des constantes de cavite intra-trame (`CAVITY_GAIN = 16`, `CAVITY_DIRECT = 0.9`) et ecretage doux des reflets miroir (`2 * tanh(x / 2)`) dans `simulator.py`, ainsi que gradients analytiques pour la trame tissage | Obtenir un rapport de contraste noir/blanc physiquement coherent (`1,38` dans `[1,15, 2,5]`), des radiances bornees compatibles avec MARTINE d8 et des pentes de tissage exactes a 4 px par periode |
| 2026-12-20 | Alignement du masque holdout entre `pred` et `pred_recol_sub` dans `L_inv`, priorite aux groupes `ARCH_BW` et `ARCH_PRINT` (jusqu'a 6 jumeaux par pas) dans `cli.py`, et hausse de leur part dans `_ARCH_PATTERN` (`simulator.py`) | En E003, la trame N/B (`ARCH_BW`) representait la principale source de faux positifs T2 (`17,19 %` contre `10,46 %` sur `ARCH_PRINT`), et `pred_recol_sub` voyait 100 % des observations contre 70 % pour `pred` |
| 2026-12-20 | Recentrage de `exposure` dans `simulator.py` (`[0,05, 0,45]`, bande aveugle `[0,015, 0,06]`) et ajout d'une courbure macroscopique 3D lisse sur 60 % des chartes `mixed` | Mesure directe sur `rock` et `s03_croisement` : l'eclairement reel vaut `0,084` (hors de l'ancien `[0,12, 0,70]`, ce qui poussait les scenes reelles vers `U`), et les cretes courbes de `s03_croisement` declenchaient de faux pics de `p_J` faute de surfaces courbes dans l'entrainement |
| 2026-12-20 | Ajout de `load_view_roi` (mono et multi-vues `V >= 2` avec reprojection 3D), de `eval-scene` (inference tuilee `64 x 64` avec `geom_film` local, `kappa_obj`, Multicut avant-plan, metriques socle et figures PNG 5 panneaux) et de `cluster/eval_benchmark.sbatch` | Permettre d'evaluer un checkpoint gele sur l'objet entier (`rock`, `plate`, `s00` a `s07` en d8 et `s09` a `s15` en d4 sur Hugging Face) avec 0 lecture de `verite/` en inference |
| 2026-12-20 | Telemetrie en direct `metrics_history.jsonl`, decomposition `T2_print`/`T2_bw`, selection de `checkpoint_best.pt` par score composite (T1 - penalites T2/T3) et passage de `train_v1.sbatch` a `60 000` pas (~960k chartes, ~10 h sur 1 L40S) | Suivre les courbes en cours de run dans la tranche 12 h de Vulcan et eviter de retenir un checkpoint a fort T1 mais mauvais T2 |
| 2026-12-20 | Remplacement de `trimesh.ray.ray_triangle` (`rtree`) par un lancer de rayons exact par camera stenope (`_cast_pinhole_roi`, Moller-Trumbore en NumPy pur) dans `donnees_io.py` | Sur Vulcan (`eval-3132482`), `rtree` materialisait les paires `(rayon, triangle)` en bloc et provoquait un OOM (> 48 Go RAM) des la premiere scene. Le raycaster stenope exact passe `s03_croisement` (V = 3) en `4,5 s` (`578 Mo`) et `rock` (300 Mo, V = 3 avec auto-occlusion) en `10,6 s` (`1,91 Go`), sans `rtree` ni `embreex` |
| 2026-12-20 | Passage de l'evaluation a `V = 8` poses reparties a 360 degres (`MAX_LEDS = 16`), tuiles chevauchantes moyennees, soutien longue portee replie `S_e`, absorption des micro-ilots `<= 3` noeuds et diagnostic par verrou (`pj_ok`, `pu_ok`, `d_ok`) dans `cli.py` et `eval_benchmark.sbatch` (`729c07d`) | Tester en E005 si l'elargissement angulaire et le soutien `S_e` ferment les contours sans reentrainer le reseau |
| 2026-12-20 | Declaration d'invalidite de la metrique `boundary` dans les sorties JSON d'E004 et E005 | `evaluate_segmentation` etait appelee avec `valid_mask` incluant `pure_roi`, ce qui force `n_true = 0` sur 100 % des scenes et donne un faux `F1 = 1,0` quand `K_pred = 1` (`evaluation.py:114-135`). Aucune valeur `boundary` n'est plus citee |
| 2026-12-20 | **Arret definitif de la V1 `Shared-PyrStencil-Multicut`**, aucun reentrainement ni reglage de seuil, archivage de la branche `methode/reseau-voisinage` (tag `reseau-voisinage-v1-arret`) et reorientation vers les petites regions compactes a signatures angulaires denses dans le plan S30 de `methode/ajustement-physique`. Remplace la decision du 2026-12-20 sur l'entrainement a `60 000` pas et les extensions V2 | Resultat negatif confirme sur 12 scenes multi-materiaux en E004 et E005 (`ARI <= 0,014` en E005, `moka_pot = -0,101` en E004, `K = 1` sur 10/16 scenes) malgre `T1 = 0,9966` sur F2. Causes structurelles (mur du Multicut Theoreme 1, verrou `p_J`, ecart F2 vers reel et bugs d'inference) detaillees dans `autopsie-v1.md` |

## Journal

- **2026-12-20** (`xelema`, branche `feat/v1-socle-et-simu`) : creation de `methode/reseau-voisinage` depuis `main`
  (`d946ff3`) et de `feat/v1-socle-et-simu`. Implementation modulaire complete de la V1 : socle de types, harnais
  d'evaluation, CLI et scripts Vulcan (`00cf817`, `eb3e2d4`), revue croisee et corrections (`da1eb42`), barriere
  physique F1, reseau `SetConv2D` et garde Multicut (`31f8663`), micro-simulateur F2, chargeur MERL et lecteur
  `donnees_io` (`76e6bf3`). Integration et corrections physiques F1/F2 (`8909a03`). Validation CPU complete E001
  (`86/86` `pytest`, T0, T4, overfit, dry-run reel `rock` et `s03_croisement` sans fuite `verite/`).
- **2026-12-20** (`xelema`, branche `feat/v1-socle-et-simu`) : test GPU court et borne E002 sur 1 L40S Modal (29,6 min
  cumulees). Detection et correction de l'OOM cuSOLVER (`2bea1b1`), de la VRAM arriere par gradient checkpointing
  (`1eafd43`), du desequilibre `J/C/U` (`28fbb4f`) et de l'a priori bayesien + `grid_sample` float32 (`048a9ba`).
  Revalidation complete sur CPU (`a5c5ca9`) : `86/86` `pytest`, T0, T4, overfit, dry-run entraine sur `rock` et
  `s03_croisement`. Mise a jour de `cluster/smoke_t0_t6.sbatch` (4 000 pas = 64 000 chartes) et `prepare_vulcan.sh`
  (`embreex` optionnel).
- **2026-12-20** (`xelema`, branche `feat/train-v1-l40s-eval`, fusionnee dans `methode/reseau-voisinage`) : analyse du
  smoke test Vulcan E003 (`smoke-3124920`, `T1 AUC = 0,9325`, `T3 = 0,00 %`, `T2` faux certifie `6,93 %` et argmax
  `10,60 %`, diagnostic `ARCH_PRINT` contre `ARCH_BW`), ajout de `load_view_roi` multi-vues, `eval-scene` (metriques
  socle + figures PNG), `eval_benchmark.sbatch`, telemetrie `metrics_history.jsonl` et score composite. Le premier test
  `eval-scene` sur `s03_croisement` a revele l'ecart d'exposition (`E = 0,084` reel contre `[0,12, 0,70]` simule) et
  les faux pics de `p_J` sur surfaces courbes, tous deux corriges dans `simulator.py` et `cli.py` (`88/88` tests
  `pytest` verts).
- **2026-12-20** (`xelema`, branche `fix/vulcan-libspatialindex`, fusionnee dans `methode/reseau-voisinage`) : suivi en
  cours du run `rv-train-v1` (`3131247`) sur Vulcan : au pas `10 000/60 000` (`26,2 ch/s`), `T1 AUC = 0,9759`,
  `T2 = 3,7 %` (certifie `2,3 %`, `ARCH_PRINT = 5,5 %`, `ARCH_BW = 1,9 %`), `T3 = 0,00 %`. Ajout de
  `module load libspatialindex` requis par la roue Alliance `rtree 1.4.1` dans `cluster/` et passage des scenes
  synthetiques avant MARTINE dans `eval_benchmark.sbatch`.
- **2026-12-20** (`xelema`, branche `fix/exact-pinhole-raycast`, fusionnee dans `methode/reseau-voisinage`) :
  diagnostic des 13 OOM RAM (> 48 Go) du job `eval-3132482` lies a `trimesh.ray.ray_triangle` (`rtree`) sur 55 000+
  rayons. Remplacement dans `donnees_io.py` par `_cast_pinhole_roi` (Moller-Trumbore exact en NumPy pur avec Z-buffer
  d'auto-occlusion) : `18/18` tests `test_donnees_io.py` verts en `14,5 s`, `s03_croisement` V = 3 en `4,5 s`
  (`578 Mo`) et `rock` V = 3 en `10,6 s` (`1,91 Go`).
- **2026-12-20** (`xelema`, branche `feat/multiview-multicut-closure`, fusionnee dans `methode/reseau-voisinage`) :
  premier releve de E004 (`eval-3133444`, `V = 3`) et integration des evolutions pour E005 : echantillonnage angulaire
  360 degres (`V = 8`, `MAX_LEDS = 16`), tuiles chevauchantes moyennees a 50 %, soutien longue portee replie `S_e`,
  absorption des micro-ilots `<= 3` noeuds et diagnostic par verrou (`pj_ok`, `pu_ok`, `d_ok`). `33/33` tests cibles
  (`test_donnees_io.py` et `test_multicut.py`) verts et verification bout-en-bout `V = 8` sur `s03_croisement`.
- **2026-12-20** (`xelema`, branche `docs/cloture-v1-reseau-voisinage`) : analyse complete des artefacts E004
  (`eval-3133444`) et E005 (`eval-3133622`) archives sur Hugging Face, relecture du code et audit croise. Confirmation
  du resultat negatif sur 12 scenes multi-materiaux, mise en evidence du changement de masque d'aretes entre E004 et
  E005 et de l'invalidite de `boundary`. Redaction de la fiche E005, correction de la fiche E004, redaction de
  `autopsie-v1.md`, mise a jour du `README.md` et decision d'arret de la V1. Suite : fusion dans
  `methode/reseau-voisinage`, tag `reseau-voisinage-v1-arret`, PR socle vers `main` et bascule vers le plan S30 sur
  `methode/ajustement-physique`.

## Experiences

### E001 : Validation CPU V1 (pytest, T0, overfit, T4, dry-run `rock` et `s03_croisement`)

- **Question** : la chaine V1 respecte-t-elle toutes les contraintes physiques T0 (fuite diffuse <= 0,5 %, gains LED
  <= 2 %, zero etiquette double dans l'oracle `D^2`, Lemme F1-4 < 5 % sur imprimes vernis), optimise-t-elle sans NaN
  sur 1 mini-lot CPU, verifie-t-elle T4 (garde d'albedo en 2 temps + Multicut) et lit-elle `rock` et `s03_croisement`
  sans aucune lecture de `verite/` ?
- **Commit** : `a5c5ca9` (code Python identique a `048a9ba`).
- **Donnees** : scenes analytiques F2 (`0 Go` EXR) + `martine/rock` d8 (pose 0) et `synthetic-cluster/s03_croisement` d8
  (pose 0) via `MATERIALS_SEG_DATA` (aucune table MERL telechargee sur ce poste, repli analytique actif).
- **Commandes exactes** (depuis `methode-reseau-voisinage/`, avec `MATERIALS_SEG_DATA` defini) :
  - `RESEAU_REAL_DATA_TESTS=1 uv run pytest -v`
  - `uv run reseau-voisinage smoke-t0 --out runs/e001/t0.json`
  - `uv run reseau-voisinage smoke-t4 --out runs/e001/t4.json`
  - `uv run reseau-voisinage overfit --steps 15 --batch-size 2 --k-obs 8 --lr 3e-3 --out runs/e001/overfit.json`
  - `uv run reseau-voisinage dry-run --jeu martine --objet rock --tier d8 --out runs/e001/dry_run_rock.json`
  - `uv run reseau-voisinage dry-run --jeu synthetic --objet s03_croisement --tier d8 --out runs/e001/dry_run_s03.json`
  - Variante avec checkpoint Modal pas 1 718 : ajout de `--checkpoint runs/e002_modal_v2/checkpoint_step1718.pt`
- **Chiffres obtenus (mesures sur CPU)** :
  - **Suite `pytest`** : **86/86 passes** en `70,77 s` (`0` echec, `0` ignore), incluant P8 `M = 12` et `M = 45`,
    invariance `nu -> -nu`, recoloration, garde anti-fuite `verite/`, `rock` reel et `smoke-t0`.
  - **T0 (`runs/e001/t0.json`) : PASSE (5/5)** :
    - Fuite diffuse nominale `eps_D` : `1,37e-10` sur MARTINE 3 colonnes (`kappa_d = 0,792`, `ret_satin = 0,901`) et
      `2,75e-11` sur dispositif aleatoire P8 a 45 LED (`kappa_d = 0,874`), tres inferieur au seuil `0,5 %`.
    - Calibration des gains LED : erreur relative max `0,27 %`, mediane `0,068 %` (seuil `<= 2 %`).
    - Oracle `D^2` : `0` etiquette double, effectifs non nuls sur chaque classe (`J = 59`, `C = 173`, `U = 106`,
      `IGNORE = 46`).
    - Lemme F1-4 (imprime verni contre tissage 10 deg) : `print_rms = 0,00130`, `weave_rms = 0,1056`, rapport
      **`1,23 %`** (seuil `< 5 %`).
    - Amortissement multi-rebonds noir/blanc : rapport `1,383` (dans `[1,15, 2,5]`).
  - **T4 (`runs/e001/t4.json`) : PASSE (5/5)** :
    - Force brute 3x3 (200 tirages x 21 147 partitions) : `0` violation, marge minimale `0,297 >= 0,25`, ecart moyen
      du solveur `gaec+kl+stabilite` a l'optimum exact `0,0`.
    - Theoreme 4 : `0` violation. Bois (veines proches du seuil) : `0/10` scissions.
    - Bande etroite 3 mm : `IoU moyen = 1,000`, `IoU min = 1,000`.
    - Recoloration (jumeaux) : `0/10` ecarts de `K`, `ARI min = 1,000`.
  - **Overfit 1 mini-lot CPU (`runs/e001/overfit.json`) : PASSE** : perte `1,945 -> 1,214` (ratio `0,624`) en 15 pas
    (`28,9 s`), `nan_detected = false`, `max_grad_norm = 23,66`.
  - **Dry-run reel (audit `sys.addaudithook` actif)** :
    - `rock` (MARTINE d8, pose 0) : 28 LED retenues (exclusions 24 et 25 retirees), `pixel_size_mm = 0,473`,
      `valid_frac = 99,9 %`, `basis_cols = 1`, `micro_slope_rms = 0,108`, **`verite_open_count = 0`**. Avec checkpoint
      pas 1 718 (`21,1 s`) : `k_stage1 = 1`, `k_final = 1`, `certified_edge_frac = 0,0`, `mean_p_u = 0,763`.
    - `s03_croisement` (synthetic-cluster d8, pose 0) : 28 LED retenues, `pixel_size_mm = 0,474`, `valid_frac = 99,9 %`,
      `basis_cols = 1`, `micro_slope_rms = 0,0081`, **`verite_open_count = 0`**. Avec checkpoint pas 1 718 (`3,9 s`) :
      `k_stage1 = 1`, `k_final = 1`, `certified_edge_frac = 0,0`, `mean_p_u = 0,182`.
- **Conclusion et suite** : tous les verrous CPU (physique F1, simulateur F2, reseau, garde Multicut, lecture reelle
  sans fuite) sont valides. La base de code est prete pour Vulcan.

### E002 : Test GPU court et borne sur Modal (1 L40S, debit F2 + mini-smoke T1/T2/T3)

- **Question** : quel est le debit reel et la VRAM du micro-simulateur GPU F2 sur 1 L40S, et un mini-entrainement
  borne (< 30 min cumulees) valide-t-il la sante numerique de la V1 et sa trajectoire sur T1, T2 et T3 avant Vulcan ?
- **Commits** : `2bea1b1` (benchmark post-correctif cuSOLVER), `28fbb4f` (smoke 1 200 pas `e002_modal_v2`), `048a9ba`
  (reprise pas 1 200 -> 1 718 avec correction d'a priori bayesien et `grid_sample` float32).
- **Donnees** : micro-simulateur GPU F2 a la volee (`0 Go` EXR sur disque, repli analytique sans MERL), `batch_size =
  16`, P8 aleatoire `K in {12, 16, 24, 32, 48}`, AMP bf16 + gradient checkpointing CUDA.
- **Commandes exactes (lancees sur 1 NVIDIA L40S via le lanceur `gpu-modal`, budget cumule ~29,6 min <= 30 min)** :
  - `python -m reseau_voisinage bench-sim --device cuda --batch-size 16 --k-obs 32 --steps 20 --out out/bench.json`
  - `python -m reseau_voisinage smoke-gpu --device cuda --steps 1200 --batch-size 16 --lr 5e-4 --eval-batches 32 --amp --max-minutes 12 --seed 42 --out-dir out/e002_modal_v2`
  - `python -m reseau_voisinage train --device cuda --steps 2500 --batch-size 16 --lr 3e-4 --eval-batches 32 --amp --max-minutes 5 --checkpoint-every 250 --resume auto --out-dir out/e002_modal_v2`
- **Chiffres obtenus (mesures sur 1 NVIDIA L40S)** :
  - **Debit F2 et VRAM (post-correctif cuSOLVER `2bea1b1`)** :
    - F2 seul : **`695` a `838 chartes/s`** (`0,38` a `0,46 s` pour 320 chartes, tres au-dessus de la cible 150+).
    - F2 + barriere F1 : **`177` a `186 chartes/s`**.
    - Pic VRAM F2 + F1 : **`1 027` a `1 028 Mio` (`1,00 Gio`)**, reduit d'un facteur 33 par rapport aux `34 013 Mio`
      mesures avant suppression de `torch.linalg.eigvalsh`.
    - Stockage EXR : **`0 Go`**.
  - **Entrainement AMP bf16 + gradient checkpointing** :
    - Debit effectif : **`26,2` a `27,9 chartes/s`** (`B = 16`, `K` aleatoire P8).
    - Pic VRAM : **`12 273` a `12 300 Mio` (`12,0 Gio`)** sur 44,4 Gio disponibles sur L40S.
    - Reprise `--resume auto` + arret propre `--max-minutes 5` : verifies sans erreur ni corruption de checkpoint.
  - **Progression T1 / T2 / T3 (12 288 aretes evaluees par scenario, `n_non_finite = 0`)** :

| Etape | Commit | Chartes vues | T1 AUC (cible > 0,85) | T2 faux certifie (< 10 %) | T2 faux `J` argmax (< 10 %) | T3 faux `J`/`C` (< 5 %) |
|---|---|---:|---:|---:|---:|---:|
| Essai initial (pre-equilibrage) | `1eafd43` | 12 800 (800 pas) | 0,612 | non mesure | 0,08 % | 0,00 % |
| `e002_modal_v2` (post-equilibrage) | `28fbb4f` | 19 200 (1 200 pas) | 0,8045 | 15,68 % (2,71 % apres corr. a priori) | 31,97 % (5,59 % apres corr. a priori) | 0,00 % (cert. 0,09 %) |
| `e002_modal_v2` reprise (poids fixes + corr. a priori) | `048a9ba` | 27 488 (1 718 pas) | **0,8265** (`prec J 90,5 %`, `ECE 0,097`) | **5,00 %** | 10,82 % | **0,00 %** (cert. **0,00 %**, `acc 99,6 %`) |

- **Bugs reels detectes sur L40S et corriges immediatement** :
  1. OOM cuSOLVER (`32,76 Gio` sur `eigvalsh`) -> corrige par formules fermees 2x2 et Cholesky pure (`2bea1b1`).
  2. OOM arriere a `B = 16, K = 48` (`36,4 Gio`) -> corrige par gradient checkpointing CUDA et 4 jumeaux `L_inv` (`1eafd43`, `28fbb4f`).
  3. Plafonnement de T1 a `0,612` lie a la rarete des veines observables dans `mixed` -> corrige par reequilibrage `exposure`/`kappa`, `log1p(slope)` dans `L_Delta` et filtre des chartes homogenes dans `_supcon` (`28fbb4f`).
  4. Sur-prediction de `J` sur T2 a cause de la ponderation de classe sans correction bayesienne -> corrige par poids fixes `(2.5, 1.0, 1.0)` et `adjust_logits_for_prior` a l'evaluation (`048a9ba`).
- **Conclusion et suite** : le plafond Modal de 30 min est atteint a 27 488 chartes. La pile GPU est saine, rapide et
  sobre en VRAM (`12 Gio`), prete pour `smoke_t0_t6.sbatch` et `train_v1.sbatch` sur Vulcan.

### E003 : Smoke test Vulcan 1 L40S (`smoke-3124920`, 4 000 pas = 64 000 chartes) et diagnostic sim-to-real

- **Question** : le smoke test `T0` a `T6` passe-t-il sur 1 L40S Vulcan (`torch 2.14.1+computecanada`, CUDA 13.2) en
  4 000 pas, d'ou proviennent les faux positifs residuels sur T2, et quels ecarts apparaissent en inference reelle sur
  `s03_croisement` ?
- **Commit** : `8456b62` (branche `methode/reseau-voisinage`).
- **Donnees** : micro-simulateur GPU F2 a la volee (`0 Go` EXR, sans MERL) + diagnostic `eval-scene` sur
  `synthetic-cluster/s03_croisement` d8 et `martine/rock` d8.
- **Commande exacte** : `sbatch methode-reseau-voisinage/cluster/smoke_t0_t6.sbatch` (job SLURM `3124920`).
- **Chiffres obtenus (mesures sur 1 NVIDIA L40S Vulcan)** :
  - **T0 et T4** : `5/5` et `5/5` PASSES.
  - **Bench F2** : **`722,2 chartes/s`** (`175,2 chartes/s` avec F1, **`1 031 MiB` VRAM**).
  - **Entrainement (4 000 pas, AMP bf16)** : **`38,0 min`**, **`28,1 chartes/s`**, **`12 311 MiB` VRAM**, `0` NaN.
  - **T1 (veines contre marche)** : **`AUC = 0,9325`** (`acc = 83,82 %`, **`ECE = 0,0423`**), seuil `> 0,85` atteint.
  - **T3 (bande aveugle)** : **`0,00 %`** faux `J`/`C` haute confiance, **`0,00 %`** faux certifie (`acc = 99,75 %`),
    seuil `< 5 %` atteint.
  - **T2 (imprimes vernis + trame N/B)** : faux certifie **`6,93 %`** (`< 10 %`), argmax faux `J` **`10,60 %`** (seuil
    `< 10 %` manque de 0,6 pt, provoquant le code retour `2` avant T6). Decomposition sur `checkpoint_best.pt` :
    - `ARCH_PRINT` (imprimes vernis) : `false_J = 10,46 %`, **`false_cert = 3,73 %`**.
    - `ARCH_BW` (trame noir et blanc) : `false_J = 17,19 %`, `false_cert = 9,09 %` (groupe GroupDRO `g3` le plus dur).
  - **Diagnostic sim-to-real sur `rock` et `s03_croisement` d8** :
    - Eclairement moyen reel mesure : `E = 0,0840` (`rock`) et `E = 0,0843` (`s03_croisement`), contre `[0,12, 0,70]`
      dans le simulateur E003 (ce qui poussait les objets reels vers `U`, `mean_p_u = 0,45`).
    - Figure `eval-scene` sur `s03_croisement` (`V = 3`, `basis_cols = 3`, `verite_open_count = 0`) : les cretes
      courbes 3D creent de faux pics de `p_J` car `mixed` etait macroscopiquement plan. Note de rigueur : cette
      inspection de `s03_croisement` a motive les correctifs d'exposition et de courbure avant l'entrainement E004,
      donc `s03_croisement` n'est plus une scene strictement independante pour la V1.
- **Conclusion et suite** : les 4 correctifs issus de E003 (`L_inv` holdout + priorite `ARCH_BW`/`ARCH_PRINT`,
  `exposure [0,05, 0,45]`, courbure 3D lisse sur 60 % de `mixed`, `geom_film` par tuile `64 x 64`) sont integres et
  testes sur CPU (`88/88` `pytest`).

### E004 : Entrainement Vulcan `rv-train-v1` (pas 20 000) et premiere evaluation gelee 16 scenes (`eval-3133444`, V = 3)

- **Question** : quelles performances obtient le modele V1 entraine a 320 000 chartes (`T1 = 0,9966`, `T2_cert = 1,9 %`,
  `T3 = 0,00 %`) en evaluation gelee multi-vues (`V = 3`) sur les 16 scenes MARTINE (`rock`, `plate`, `lego`,
  `moka_pot`, `sneakers`) et du banc (`s00` a `s07` d8, `s09`, `s10`, `s12`, `s15` d4) ?
- **Note de perimetre** : cette fiche regroupe l'entrainement (job `3131247`, commit `5d4af99`) et l'evaluation
  `V = 3` (job `3133444`, commit `45153ec`). Les valeurs `boundary` des JSON sont invalides (voir E005 et
  `autopsie-v1.md`). Les sorties completes sont archivees sur Hugging Face :
  `https://huggingface.co/datasets/Xelema/materials-segmentation/tree/main/runs/reseau-voisinage/eval-3133444`
- **Commandes exactes** :
  - `sbatch methode-reseau-voisinage/cluster/train_v1.sbatch` (job `3131247`, arrete apres `[eval step 20000]`)
  - `CHECKPOINT=$SCRATCH/reseau-voisinage-runs/v1-seed42-60k/checkpoint_best.pt N_VIEWS=3 sbatch methode-reseau-voisinage/cluster/eval_benchmark.sbatch` (job `3133444`)
- **Chiffres obtenus (mesures sur 1 L40S Vulcan, 0 OOM, ~4 min pour les 16 scenes, `verite_open_count = 0`)** :
  - **Entrainement pas 20 000 (`26,4 ch/s`)** : `T1 AUC = 0,9966`, `T2 = 3,4 %` (certifie `1,9 %`,
    `ARCH_PRINT = 5,1 %`, `ARCH_BW = 1,7 %`), `T3 = 0,00 %`.
  - **Scenes homogenes** : `plate`, `s00_sphere_mate` et `s06b_rugosite_variable` sortent a `K = 1` (`mIoU = 1,000`,
    `ARI = 1,000`). `rock` sort a `K = 2` (`mIoU = 1,000`, **`ARI = 0,000`**). Ces scores ne prouvent pas la
    separation : avec `K_gt = 1`, le mIoU hongrois vaut environ 1 quelle que soit la prediction, et une sortie
    constante obtient `1,000`.
  - **Detection d'aretes (`eAUC`, `cert_rec`)** : mesuree uniquement sur 6 scenes a cause du filtre `pure_roi` sur les
    aretes au commit `45153ec` (qui rend les transitions pures impossibles au pas de graphe 2 px, donnant `NaN` sur les
    scenes d8 du banc) : `moka_pot` `0,937` (`cert_rec 0,273`), `s15` `0,838` (`0,328`), `s10` `0,757` (`0,171`),
    `s09` `0,715` (`0,065`), `s12` `0,643` (`0,042`), `sneakers` `0,638` (`0,085`). L'eAUC indique un classement
    partiel, mais le rappel certifie reste entre `4 %` et `33 %`. Cette formulation corrige l'interpretation initiale
    qui parlait de contours nets.
  - **Segmentation Multicut (`V = 3`, `S_e = 0`)** : echec complet sur les 12 scenes multi-materiaux : `moka_pot` vaut
    **`ARI = -0,101`** (`mIoU = 0,248`, `K = 7/3`) et les 11 autres scenes multi-materiaux restent dans
    `[-0,007, +0,003]` (`K_pred` de `1` a `53`). L'hypothese initiale attribuant l'echec au seul `p_U` eleve sur 3
    poses groupees n'est pas isolee et est remise en cause par E005.
- **Conclusion et suite** : E004 ne valide pas la methode. Une seconde evaluation sans reentrainement a `V = 8` avec
  diagnostic par verrou est lancee en E005.

### E005 : Evaluation gelee 16 scenes a `V = 8`, tuiles chevauchantes et soutien `S_e` (`eval-3133622`)

- **Question** : l'echantillonnage a 360 degres (`V = 8`, `MAX_LEDS = 16`), les tuiles chevauchantes, le soutien `S_e`
  replie et l'absorption des micro-ilots `<= 3` noeuds permettent-ils d'obtenir une segmentation utile sur les 16 scenes
  de E004 sans reentrainer le reseau ?
- **Commit** : `729c07d`. Meme checkpoint qu'E004 (pas 20 000, entraine au commit `5d4af99`, job `3131247`).
- **Donnees** : memes 16 scenes MARTINE et banc de synthese (d8 et d4), pose 0 cible et 7 poses supplementaires
  reparties a 360 degres selon la geometrie de chaque objet (`verite_open_count = 0` en inference).
- **Commande exacte** :
  `CHECKPOINT=$SCRATCH/reseau-voisinage-runs/v1-seed42-60k/checkpoint_best.pt sbatch methode-reseau-voisinage/cluster/eval_benchmark.sbatch`
  (job SLURM `3133622`, 1 L40S, valeurs par defaut du script : `N_VIEWS=8`, `MAX_LEDS=16`).
- **Sorties archivees** :
  `https://huggingface.co/datasets/Xelema/materials-segmentation/tree/main/runs/reseau-voisinage/eval-3133622`

| Scene | Tier | K_pred / K_gt | mIoU | ARI | eAUC | cert_rec | pj_ok | pu_ok | d_ok | pU |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `lego` | d8 | 2 / 2 | 0,483 | -0,001 | 0,638 | 0,007 | 0,007 | 0,130 | 0,952 | 0,406 |
| `moka_pot` | d8 | 3 / 3 | 0,298 | -0,005 | 0,784 | 0,000 | 0,085 | 0,319 | 0,979 | 0,169 |
| `plate` | d8 | 1 / 1 | 1,000 | 1,000 | | | | | | 0,532 |
| `rock` | d8 | 1 / 1 | 1,000 | 1,000 | | | | | | 0,512 |
| `s00_sphere_mate` | d8 | 1 / 1 | 1,000 | 1,000 | | | | | | 0,913 |
| `s01_sphere_coupee` | d8 | 1 / 2 | 0,298 | 0,000 | 0,814 | 0,023 | 0,023 | 0,620 | 1,000 | 0,457 |
| `s02c_bande` | d8 | 2 / 2 | 0,500 | 0,014 | 0,734 | 0,033 | 0,033 | 0,549 | 1,000 | 0,218 |
| `s03_croisement` | d8 | 4 / 3 | 0,235 | -0,000 | 0,832 | 0,235 | 0,306 | 0,529 | 0,529 | 0,350 |
| `s06a_reflets` | d8 | 7 / 5 | 0,085 | 0,000 | 0,701 | 0,167 | 0,180 | 0,479 | 0,817 | 0,451 |
| `s06b_rugosite_variable` | d8 | 1 / 1 | 1,000 | 1,000 | | | | | | 0,254 |
| `s07_bol` | d8 | 1 / 2 | 0,286 | 0,000 | 0,690 | 0,005 | 0,011 | 0,241 | 1,000 | 0,464 |
| `s09_relief` | d4 | 1 / 4 | 0,125 | 0,000 | 0,702 | 0,002 | 0,016 | 0,023 | 0,888 | 0,620 |
| `s10_sneaker` | d4 | 2 / 6 | 0,100 | -0,000 | 0,628 | 0,007 | 0,012 | 0,295 | 0,975 | 0,295 |
| `s12_montre` | d4 | 1 / 4 | 0,112 | 0,000 | 0,643 | 0,008 | 0,013 | 0,241 | 0,569 | 0,412 |
| `s15_tore_croisement` | d4 | 1 / 3 | 0,157 | 0,000 | 0,809 | 0,047 | 0,080 | 0,371 | 0,751 | 0,351 |
| `sneakers` | d4 | 1 / 16 | 0,016 | 0,000 | 0,592 | 0,003 | 0,007 | 0,133 | 0,962 | 0,398 |

- **Observations chiffrees** :
  - **Echec sur 12/12 scenes multi-materiaux** : l'ARI maximal est `0,014` (`s02c_bande`). 10 scenes sur 16 sortent a
    `K = 1` (les 4 scenes homogenes plus 6 scenes multi-materiaux). Meme quand `K_pred = K_gt` (`lego`, `moka_pot`,
    `s02c`), l'ARI reste nul (`-0,001`, `-0,005`, `0,014`), sur `moka_pot` les IoU par classe valent `0,895 / 0 / 0`.
  - **Verrou dominant sur `p_J`** : `pj_ok` ne depasse jamais `0,306` (`s03`) et reste sous `0,09` sur 10 des 12 scenes
    multi-materiaux. Sur `s03`, `p_J` moyen vaut `0,337` sur les frontieres contre `0,020` a l'interieur : le reseau
    ordonne partiellement les aretes, mais le seuil de certification calibre sur F2 ne transfere pas.
  - **Note de comparabilite E004 contre E005** : entre `45153ec` et `729c07d`, le masque d'evaluation des aretes a
    change (retrait du filtre `pure_roi` dans `cli.py:1914-1942`, plus changement de `MAX_LEDS`, du chevauchement de
    tuiles et de `S_e`). Les indicateurs d'aretes publies baissent sur 5 des 6 scenes communes et `cert_rec` baisse sur
    les 6, mais l'effet causal propre de `V = 8` n'est pas isole.
  - **Metrique `boundary` invalide** : sur `s15`, `boundary.f1 = 1,0` avec `n_pred = 0` et `n_true = 0`. Sur `s03`,
    `n_true = 0` alors que `n_gt_boundary_edges = 255`. Aucune valeur `boundary` n'est retenue.
- **Conclusion et suite** : la V1 est definitivement arretee (decision du 2026-12-20, detail dans `autopsie-v1.md`).
  Aucune suite d'entrainement ou de reglage n'est lancee sur cette architecture.

## Bibliographie

- [ ] Saerens, Latinne, Decaestecker (2002), ajustement de frequences a priori par EM sans etiquette.
- [ ] Grady (2006), Random Walks for Image Segmentation, IEEE TPAMI (marcheur aleatoire pour la localisation en
      corridor a l'etape 2 de la garde d'albedo).
- [ ] Stirn et al. (2023), Faithful Heteroscedastic Regression with Neural Networks, `arXiv:2212.09184` (gradient coupe
      sur la tete d'echelle de la NLL predictive).
- [ ] Miller et Dunson (2019), Robust Bayesian Inference via Coarsening, `arXiv:1506.06101` (selection temperee de `K`
      sous defaut de modele).

## Prochaines etapes

1. Clore et archiver la V1 sur `methode/reseau-voisinage` (tag `reseau-voisinage-v1-arret`, sans PR vers `main` a ce
   stade).
2. Ouvrir une PR socle separee depuis `origin/main` pour inscrire la V1 arretee dans le tableau « Methodes » de
   `PROJET.md`, ajouter le temoin constant, une metrique `boundary_f1` valide dans `donnees/evaluation.py` et les
   pieges Vulcan dans `docs/cluster.md`.
3. Basculer l'effort vers le plan S30 de `methode/ajustement-physique` (experience `E083` : test falsifiable sur les
   petites regions compactes a signatures angulaires denses).
