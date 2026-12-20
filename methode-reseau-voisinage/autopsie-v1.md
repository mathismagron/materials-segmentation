# Autopsie de la methode reseau-voisinage (V1 arretee le 2026-12-20)

Ce document rassemble les causes techniques et mathematiques de l'echec de la V1 (`Shared-PyrStencil-Multicut`) apres
les evaluations gelees E004 (`V = 3`) et E005 (`V = 8`). Les tableaux complets de chiffres vivent dans `TRACKER.md` et
ne sont pas recopies ici.

Chaque element est classe par niveau de preuve :

- **Mesure** : valeur verifiee dans les sorties JSON d'E001 a E005, archivees sur Hugging Face
  (`https://huggingface.co/datasets/Xelema/materials-segmentation/tree/main/runs/reseau-voisinage/`).
- **Lu dans le code** : comportement verifie directement dans le depot au commit `729c07d`, avec fichier et lignes.
- **Derive analytiquement** : consequence mathematique directe des formules implementees.
- **Transmis hors depot** : mesure issue d'un script exploratoire non versionne, a reproduire par script commite avant
  de la citer comme preuve.

## 1. Bilan synthetique par niveau de preuve

| Facteur | Niveau de preuve | Reference | Effet observe ou mecanisme |
|---|---|---|---|
| Effondrement de la segmentation multi-materiaux (`ARI <= 0,014` en E005, `moka_pot = -0,101` en E004, `K = 1` sur 10/16 scenes en E005) | Mesure | `TRACKER.md` (E004, E005) | La V1 ne separe aucun des 12 objets multi-materiaux evalues |
| Scores `1,000` sur scenes homogenes (`plate`, `rock`, `s00`, `s06b`) | Mesure + Derive | `donnees/evaluation.py`, E004, E005 | Avec `K_gt = 1`, une sortie constante `K = 1` obtient `mIoU = 1,000` et `ARI = 1,000`, cela ne valide pas la separation |
| Verrou dominant sur le seuil absolu de `p_J` (`pj_ok <= 0,31`, sous `0,09` sur 10/12 scenes multi-materiaux) | Mesure | E005 (`eval-3133622`) | Le reseau classe partiellement les aretes (`eAUC` de `0,592` a `0,832`), mais les probabilites `p_J` ne passent presque jamais `tau_j = 0,6` |
| Incomparabilite directe des `eAUC` et `cert_rec` entre E004 et E005 | Lu dans le code | `cli.py:1843-1848` (`45153ec`) contre `cli.py:1914-1942` (`729c07d`) | E004 filtrait les aretes evaluees par `pure_roi` (impossible au pas 2 px), E005 retire ce filtre. L'effet causal propre de `V = 8` n'est pas isole |
| Mur topologique du Multicut a garde positive (Theoreme 1) | Lu dans le code + Derive | `multicut.py:103-129` | Toute arete non certifiee a un cout strictement positif `>= l_e * m0`, ce qui fusionne les frontieres ouvertes |
| Absence de raycast d'ombres portees vers les LED et du plateau | Lu dans le code | `donnees_io.py:407-426`, `678-680`, `790-801` | Seule l'occlusion camera est testee. Un pixel dans l'ombre portee d'une anse, d'un rebord ou du plateau reste `valid = True` |
| Calibration des gains LED coupee en evaluation | Lu dans le code | `cli.py:1689` | `apply_gain_calibration=False` sans `frozen_gains`, donc le biais reel des LED basses de MARTINE (8 a 16 %) n'est jamais corrige |
| Retrait aleatoire de 30 % des observations valides en inference | Lu dans le code | `cli.py:1707`, `model.py:293-300` | `compute_predictive=True` masque 30 % du `valid_mask` avant le calcul des aretes afin d'estimer `kappa_obj` |
| Variance de bruit elevee au carre deux fois | Lu dans le code | `cli.py:1753-1756`, `simulator.py:1315` | `NOISE_A_DEFAULT` et `NOISE_B_DEFAULT` sont deja une variance `sigma^2`, l'elevation au carre dans `cli.py` fausse `sigma_e` |
| Rang diffus `q_b = 3` decide au niveau du lot et non du pixel | Lu dans le code | `barrier.py:396-402`, `532-544` | Un pixel de bord visible dans 1 seule vue recoit 3 colonnes diffuses colineaires au lieu de 1 |
| `refine_normals_gn` et `extract_micro_slope` sans `rho` par `(site, vue)` | Lu dans le code | `barrier.py:278`, `463` | Melange des vues rasantes et frontales dans un unique scalaire diffus, introduisant un biais de Fresnel a `V = 8` |
| Conditionnement `geom_film` moyenne sur toute la tuile `64 x 64` hors masque inclus | Lu dans le code | `merl.py:76-97`, `donnees_io.py:446`, `864` | Sur une surface courbe (tore `s15`, facettes `moka_pot`), la normale moyenne efface la position exacte des pics `theta_h` |
| Relief fin `gk` scalaire par charte dans F2 et MERL restreint aux chartes homogenes | Lu dans le code | `simulator.py:439-441`, `695-699` | Aucune frontiere `J` entre deux reliefs fins n'a ete vue pendant les 320 000 chartes d'entrainement |
| Normales de faces plates non interpolees et retournement pixel par pixel | Lu dans le code | `donnees_io.py:362-368`, `397-398`, `777-778` | Degrade les maillages lisses et peut inverser des normales rasantes |
| Etiquette `255` (hors maillage) non filtree sur `sneakers` | Lu dans le code | `cli.py:1898-1902` | Compte la valeur `255` comme un materiau supplementaire dans les metriques de `sneakers` |
| Metrique `boundary` degeneree (`n_true = 0` partout) | Mesure + Lu dans le code | `evaluation.py:114-135`, `cli.py:1898` | `pure_roi` vaut `False` sur un voisinage 3x3 autour de toute frontiere vraie, donc `b_true` est vide et `K = 1` rend un faux `F1 = 1,0` |
| Aveuglement impose a l'albedo a l'etape 1 | Lu dans le code | `multicut.py:563`, `PROJET.md` (P1 du 2026-12-15) | Contrainte heritee d'une version anterieure du socle, alors que P1 autorise l'albedo a toutes les etapes |
| Couverture angulaire `theta_h < 7 deg` (14 % en 1 vue, 34-40 % a 8 poses, 54-58 % en 84 vues contre 63-81 % en regions de 6 mm) et baseline angulaire sans apprentissage (`ARI = 0,48` sur `s03` a 8 poses, `0,62` en 84 vues) | Transmis hors depot | Scripts exploratoires externes (non versionnes) | Indique le potentiel de la mutualisation par regions, a confirmer par une experience reproductible dediee (`E083` dans le plan S30) |

## 2. Mecanisme du mur topologique (Theoreme 1 de `multicut.py`)

Dans `multicut.py:103-129`, le cout d'une partition est la somme des couts `c_e` des aretes coupees :

- Arete certifiee (`chi_e = True`) : `c_e = -l_e * (min(c_max, log(p_J / (1 - p_J))) + S_e) < 0`.
- Arete non certifiee (`chi_e = False`) : `c_e = +l_e * (m0 + (1 - p_U) * clip(log(p_C / p_J), 0, c_max) + p_U * nu0 * (1 - eta_a * a_e)) >= l_e * m0 > 0`.

Considere une vraie frontiere fermee composee de `L` aretes certifiees et de `G` aretes non certifiees (de cout moyen
positif `c_uncert`), entourant une region vraie. Couper la vraie frontiere coute la somme des `L` couts negatifs plus
`G * c_uncert`. A l'inverse, isoler uniquement un ruban etroit (« ver ») d'epaisseur 1 noeud le long des `L` aretes
certifiees coupe les memes `L` aretes certifiees et au plus `L + 2` aretes non certifiees en travers :

- Ecart de cout : `C_ver - C_vraie = (L + 2 - G) * c_uncert`, independant de `p_J` et du soutien replie `S_e`.
- Des que la fraction certifiee le long d'une frontiere tombe sous environ 50 % (`L + 2 < G`), le solveur exact prefere
  mathematiquement soit fusionner les deux regions (`K = 1`), soit detacher des eclats ou des vers d'epaisseur 1 noeud.

En E005, le rappel certifie `cert_rec` reste entre `0,0 %` (`moka_pot`) et `23,5 %` (`s03_croisement`). Le seuil
topologique d'environ 50 % n'est atteint sur aucune des 12 scenes multi-materiaux.

## 3. Reutilisation des briques V1

L'ensemble de la V1 est gele comme archive sur `methode/reseau-voisinage`. Aucune copie en bloc des fichiers
`donnees_io.py` ou `barrier.py` ne doit etre faite sans corriger les defauts listes en section 1.

- **Briques saines a reprendre ponctuellement (avec provenance et tests)** :
  - `_moller_trumbore_batch` et `_cast_pinhole_roi` (`donnees_io.py:192-360`, apres ajout de l'interpolation des
    normales et d'un lancer de rayons separe pour les ombres portees). Note : le module commun `donnees/geometrie.py`
    s'appuie sur `ray_pyembree` (Embree), absent sur certains environnements Vulcan.
  - Gardes anti-fuite `verite/` (`donnees_io.py:40-78`) et audit `sys.addaudithook` (`cli.py:1515-1523`).
  - Lecture des exclusions et du modele anisotrope LED (`donnees_io.py:94-141`).
  - `calibrate_led_gains` par `(site, vue)` (`barrier.py:157-240`, erreur max `0,27 %` en E001) et solveurs fermes 2x2
    sans cuSOLVER (`barrier.py:51-110`).
  - Compensation affine `[1, rho]` du Lemme F1-4 (`barrier.py:494-503`, faux relief `1,23 %` en E001, a reprendre avec
    `rho` par vue).
  - `directions_to_rusinkiewicz` (`merl.py:32-57`) et trames SLURM Vulcan (`cluster/prepare_vulcan.sh`, gestion
    `SIGUSR1` et `exec python` dans `cluster/train_v1.sbatch`).
- **Briques ecartees sans regret** :
  - `simulator.py` (simulateur 2,5D de chartes planes et oracle `D^2`).
  - `model.py` (`SharedPyrStencilNet`, `SetConv2DBlock`, tete d'aretes 1D `(J, C, U)`).
  - `multicut.py` (certification d'aretes, soutien replie `S_e`, corridor par marcheur aleatoire).
  - Inference par tuiles 2D chevauchantes `64 x 64` dans `cli.py`.
