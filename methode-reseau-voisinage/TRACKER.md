# Tracker de la methode reseau-voisinage

Suivi de la methode `Shared-PyrStencil-Multicut` (Blueprint 1 V1) : questions, decisions datees, journal, experiences,
bibliographie et prochaines etapes. Le socle commun est dans `PROJET.md` a la racine du depot et les regles dans
`AGENTS.md`. Les chemins locaux partent de `methode-reseau-voisinage/`.

## Etat au 2026-12-20

Implementation complete de la V1 sur la branche `feat/v1-socle-et-simu` (fusionnee dans `methode/reseau-voisinage`).
Toutes les verifications CPU obligatoires sont vertes (E001 : 86/86 tests `pytest`, T0, T4, overfit, dry-run reel sur
`rock` et `s03_croisement` sans fuite `verite/`). Le test GPU borne sur 1 L40S (E002 sur Modal, 29,6 min cumulees) a
mesure un debit F2 de `695` a `838 chartes/s` (`1,00 Gio` VRAM), detecte et permis de corriger 4 defauts majeurs
(workspace cuSOLVER 32,8 Gio, VRAM arriere L40S, desequilibre de classes dans `mixed` et biais d'a priori a
l'evaluation), et valide le comportement de la boucle AMP bf16 et de la reprise de checkpoint avant Vulcan.

## Questions ouvertes

- [x] **S01.** Le debit du micro-simulateur F2 sur 1 L40S atteint-il le seuil minimal de 50 chartes/s (cible 150+) sans
      ecrire d'EXR sur disque ? -> **Oui, tranché par E002** : `695` a `838 chartes/s` pour F2 seul (`177` a `186`
      chartes/s pour F2 + F1), pic VRAM `1,00 Gio` (`1 028 Mio`), `0 Go` d'EXR ecrits.
- [ ] **S02.** Un seul membre V1 entraine sur F2 depasse-t-il 0,85 d'AUC sur veines contre marche (T1) tout en gardant
      moins de 10 % de faux `J` sur imprimes vernis et trame noir/blanc (T2) et moins de 5 % de faux `J`/`C` haute
      confiance en bande aveugle (T3) ? -> **En cours (partiellement verifie dans E002)** : a 27 488 chartes (9,2 % du
      budget cible de 300 000 chartes), `T3 = 0,00 %`, `T2` faux certifie `5,00 %` (argmax `10,82 %`), `T1 AUC =
      0,8265` (courbe montante `0,612 -> 0,805 -> 0,827`). A conclure demain sur Vulcan (`smoke_t0_t6.sbatch` a 64 000
      chartes puis `train_v1.sbatch` a 320 000 chartes).
- [ ] **S03.** Sur `rock` d8 reel (T6 sur Vulcan), la calibration globale retrouve-t-elle le biais de 8 a 16 % des LED
      basses a 3 points pres ? -> **A mesurer sur Vulcan** (`dry-run` sur `rock` d8 verifie en E001 sans fuite
      `verite/`, audit complet multi-poses des gains a lancer sur Vulcan).
- [ ] **S04.** Quel gain apporte l'ajout des BRDF mesurees MERL `fp16` et d'un ensemble de 3 membres sur Vulcan par
      rapport a la V1 analytique a 1 membre ? -> **Ouverte** (V2 apres validation de l'entrainement V1 sur Vulcan).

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

## Journal

- **2026-12-20** (branche `feat/v1-socle-et-simu`) : creation de `methode/reseau-voisinage` depuis `main` (`d946ff3`)
  et de `feat/v1-socle-et-simu`. Implementation modulaire complete de la V1 : socle de types, harnais d'evaluation,
  CLI et scripts Vulcan (`00cf817`, `eb3e2d4`), revue croisee et corrections (`da1eb42`), barriere physique F1, reseau
  `SetConv2D` et garde Multicut (`31f8663`), micro-simulateur F2, chargeur MERL et lecteur `donnees_io` (`76e6bf3`).
  Integration et corrections physiques F1/F2 (`8909a03`). Validation CPU complete E001 (86/86 `pytest`, T0, T4,
  overfit, dry-run reel `rock` et `s03_croisement` sans fuite `verite/`).
- **2026-12-20** (branche `feat/v1-socle-et-simu`) : test GPU court et borne E002 sur 1 L40S Modal (29,6 min
  cumulees). Detection et correction de l'OOM cuSOLVER (`2bea1b1`), de la VRAM arriere par gradient checkpointing
  (`1eafd43`), du desequilibre `J/C/U` (`28fbb4f`) et de l'a priori bayesien + `grid_sample` float32 (`048a9ba`).
  Revalidation complete sur CPU (`a5c5ca9`) : 86/86 `pytest`, T0, T4, overfit, dry-run entraine sur `rock` et
  `s03_croisement`. Mise a jour de `cluster/smoke_t0_t6.sbatch` (4 000 pas = 64 000 chartes) et `prepare_vulcan.sh`
  (`embreex` optionnel). Reste a lancer le smoke test et l'entrainement complet demain sur Vulcan.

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
- **Conclusion et suite** : le plafond Modal de 30 min est atteint a 27 488 chartes (soit 9,2 % du budget de 300 000
  chartes prevu pour T1 dans le Blueprint 1). A ce stade intermediaire, T3 passe (`0,00 %`), T2 passe sur le critere
  exact de certification de la garde (`5,00 %`) et reste a 0,8 point du seuil en argmax (`10,82 %`), tandis que T1
  progresse de facon monotone (`0,612 -> 0,805 -> 0,827`). La pile GPU est saine, rapide et sobre en VRAM (`12 Gio`),
  prete pour les 64 000 chartes de `smoke_t0_t6.sbatch` (~40 min) et les 320 000 chartes de `train_v1.sbatch` (~3 h 30)
  demain sur Vulcan.

## Bibliographie

- [ ] Saerens, Latinne, Decaestecker (2002), ajustement de frequences a priori par EM sans etiquette (a verifier avant
      calibration complete sur Vulcan).
- [ ] Grady (2006), Random Walks for Image Segmentation, IEEE TPAMI (marcheur aleatoire pour la localisation en
      corridor a l'etape 2 de la garde d'albedo).
- [ ] Stirn et al. (2023), Faithful Heteroscedastic Regression with Neural Networks, `arXiv:2212.09184` (gradient coupe
      sur la tete d'echelle de la NLL predictive).
- [ ] Miller et Dunson (2019), Robust Bayesian Inference via Coarsening, `arXiv:1506.06101` (selection temperee de `K`
      sous defaut de modele).

## Prochaines etapes

1. Sur le noeud de connexion Vulcan : executer `bash methode-reseau-voisinage/cluster/prepare_vulcan.sh` pour creer le
   virtualenv dans `$HOME/venvs/reseau-voisinage` et telecharger les objets MARTINE de controle (`rock`, `plate`,
   `spheres`, `sneakers`) vers `$SCRATCH/materials-seg-data`.
2. Soumettre `sbatch methode-reseau-voisinage/cluster/smoke_t0_t6.sbatch` (1 L40S, 4 000 pas = 64 000 chartes, ~40 min)
   pour trancher S02 (`T1 > 0,85`, `T2 < 10 %`, `T3 < 5 %`) et executer T6 sur `rock` et `plate` d8 reels.
3. Soumettre `sbatch methode-reseau-voisinage/cluster/train_v1.sbatch` (1 L40S, 20 000 pas = 320 000 chartes, ~3 h 30)
   puis evaluer le modele gele sur `s00` a `s10` (incluant `s09_relief` et `s10_sneaker` une fois disponibles) et sur
   MARTINE.
4. Proposer separement sur une branche `docs/...` partie de `main` (jamais depuis une branche de methode) l'ajout de
   `methode-reseau-voisinage/` dans le tableau Methodes de `PROJET.md`.
5. En V2 (apres validation de la V1 sur Vulcan) : telecharger les 100 BRDF MERL sous
   `$SCRATCH/materials-seg-data/materials/merl/`, mesurer l'ablation MERL contre analytique et entrainer un ensemble de
   3 membres.
