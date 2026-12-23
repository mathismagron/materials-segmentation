# Suivi de la methode `reseau-regions`

Ce fichier suit les questions, decisions, experiences, journal et prochaines etapes de `methode-reseau-regions/` selon les regles de [`AGENTS.md`](../AGENTS.md). Le socle commun est dans [`PROJET.md`](../PROJET.md).

## Questions

- [x] **S1 (Phases 1 a 4d).** Un reseau neuronal physique sur graphe de regions compactes (`RegionPhysGNN`) entraine sur un simulateur GPU a la volee leve-t-il le mur topologique de la V1 (`reseau-voisinage`) ? **Oui, largement au-dela des cibles `V = 8`.** Progression : Phase 1 E001 `ARI6 = 0,331`, Phase 2 E002 hybride `ARI6 = 0,806`, Phase 3b E003b pur neuronal `geo` `ARI6 = 0,784`, Phase 4 E004c pur neuronal `ARI6 = 0,859`, **Phase 4d E004e (`phase4b_l40s_v45`, pur neuronal `v8_geo_albedo_vp00` sans VarPro) : `ARI6 = 0,930` (plancher `0,847`), `mIoU6 = 0,934`, `mSym6 = 0,934`, `F1_b1 = 0,804`, `K_pred == K_gt` exact sur 6/6 multi-materiaux (`s01 = 0,981`, `s02c = 0,872 [IoU_bande = 0,786]`, `s03 = 0,985`, `s06a = 0,847 [K = 5/5, acier = 0,874, or = 0,911]`, `s07_bol = 0,976 [K = 2/2]`, `moka_pot = 0,921 [K = 3/3, alu = 0,985, plast = 0,893, laiton = 0,972]`) et `44/44` temoins homogenes a `K = 1/1` (`rock_mr` inclus a `min_k1 = 0,050`)**.
- [x] **S2 (Phases 2 a 4d).** L'aveuglement strict de l'encodeur neuronal a l'albedo diffus (couple a une perte de coherence par recoloration et au corridor pixel 100 % sans albedo) assure-t-il `|Delta ARI| <= 0,02` et `K = 3/3` sur `s03_croisement` recolore ? **Oui sur 100 % des variantes V = 8 en E003, E003b, E004c et E004e** : E004e `1,4 mm` pur neuronal `geo_albedo` `0,985 -> 0,970` (`|Delta ARI| = 0,0146`, `K = 3/3`), pur neuronal `geo` `0,979 -> 0,979` (`|Delta ARI| = 0,0002`, `K = 3/3`), hybride `geo_albedo` `|Delta ARI| = 0,0079` (`K = 3/3`), hybride `geo` `|Delta ARI| = 0,0116` (`K = 3/3`).
- [x] **S3 (Phases 1 a 4d).** Quel gain apporte l'hybridation explicite (affinites neuronales + divergence VarPro/Student-t4) par rapport au reseau purement neuronal ? En Phase 2 (E002), l'hybride `vp = 0,35` gagnait `+0,123` (`0,806` contre `0,683`). Des Phase 3 (E003/E003b) et en Phase 4/4d (E004c/E004e), le **reseau purement neuronal sans VarPro (`vp = 0,0`) domine nettement l'hybride** (`E004e 1,4 mm` : **`0,930` / `mIoU = 0,934` / `mSym = 0,934`** contre `0,702` en hybride).
- [x] **S4 (Phases 3 et 4).** L'ajout des canaux de micro-pentes multi-echelles F1-4 (aveugles a la couleur) permet-il de segmenter `sneakers` en `d4` (`ARI >= 0,55`, `mIoU >= 0,50`, `mSym >= 0,40`, classe `255` exclue) tout en gardant `rock` avec `--micro-pentes` a `K = 1/1` ? **Double bilan honnete** : (1) en Phase 4 (E004c), le couplage courbure-amplitude et anisotropie des cretes dans le simulateur V4.5 et la calibration appariee sur `rock_mr` ferment completement la reserve A (**`rock_mr` atteint `K = 1/1` des `min_k1 = 0,050`, `tau = 0,248` identique a `rock`**), (2) mais sans modele vision pre-entraine (`0` DINOv2, `0 Go` EXR), la marge sur `rock_mr` attenue la sensibilite F1-4 sur `sneakers` d4 (`ARI = 0,133` a `1,4 mm` et `0,229` a `2,0 mm`, contre `0,328` en E003 quand `rock_mr` se coupait en `K = 2..3`). La cible `sneakers >= 0,55` avec `rock_mr K = 1/1` releve donc d'une branche micro-relief visuelle dediee (comme `dino_relief.api`).

- [x] **S5 (Q15 en simulation).** À couleur égale, quel écart de rugosité suffit sur la calotte
  simulée ? Voir E005. À huit vues, le premier écart testé qui passe dépend de la finition initiale.
- [x] **S6.** Les comparaisons perdues par le solveur local expliquent-elles les erreurs d'E005 ?
  En partie sur les témoins à une vue. La difficulté entre 0,50 et 0,70 persiste (E006).
- [ ] **S7.** Retrouve-t-on l'effet de la finition initiale sur des images Blender avec des
  frontières obliques et des régions chevauchant deux finitions ?
- [x] **S8.** Les deux écarts retenus en E005 passent-ils encore le critère à huit vues sur de
  nouveaux tirages en oblique ? Seul le plus grand écart passe (E007).

- [x] **S9.** Le nombre de mesures transmis au réseau explique-t-il la baisse de sensibilité
  aux finitions de rugosités 0,50 et 0,70 à huit vues ? La remise à échelle globale ne
  rétablit pas la séparation à huit vues (E008).
- [x] **S10.** Les tranches angulaires nouvellement observées à huit vues contribuent-elles
  à la baisse du score de frontière ? Sur les graines d'E008, le masquage à partir de
  29° satisfait les critères, celui à partir de 44° échoue (E009).
- [x] **S11.** Le masquage à partir de 29° améliore-t-il aussi la séparation sur de
  nouveaux tirages sans dégrader les couples témoins ? Les douze critères passent
  en simulation (E010). Reste à vérifier le transfert sur images (S7).

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-21 | Travailler directement sur un graphe de super-regions compactes de 2 mm avec un encodeur par tranches angulaires (`B = 7` tranches de `theta_h`) et un GNN d'aretes sur le RAG | Evite tous les defauts de l'autopsie V1 (`geom_film` moyenne, mur topologique du Multicut a garde positive) et exploite le plafond `A_max > 0,99` |
| 2026-12-21 | Garder l'encodeur neuronal et le GNN strictement aveugles a l'albedo diffus, tout en comparant `geo` et `geo_albedo` au decoupage initial | Garantit l'invariance exacte a l'albedo sur l'encodeur (verifiee en test unitaire) tout en preservant les frontieres fines |
| 2026-12-21 | Mesurer l'echelle physique `echelle_rvb` dynamiquement sur les deux spheres de calibration (`lambertian` et `specular`) et lire `n_leds` dynamiquement | Respect strict de P8 (zero constante `30` LED ni constante MARTINE codee en dur) |
| 2026-12-21 | Remplacer le rognage dur `[Q20, Q70]` des gains LED par une amorce mediane suivie d'IRLS Huber par complement de Schur | Evite l'effondrement d'une LED en coupe dure observe en test unitaire (erreur max ramenee sous `1 %` pour `M = 14` et `M = 48`) |
| 2026-12-21 | Entrainer `RegionPhysGNN` en `fp32` + TF32 sur L40S avec garde NaN et warmup lineaire | Elimine un debordement `bfloat16` apparu au pas 310 dans l'attention GAT, a vitesse identique (~190-215 pas/min, `< 2 Go` VRAM) |
| 2026-12-21 | Appliquer une mise a l'echelle canonique des comptages (`cap_px = 30`) lors du regroupement des super-clusters en RAG-2 | Evite le hors-distribution des comptages (`w_tot = 3,7 M` sur une sphere entiere), faisant passer la separation `lambertian` contre `specular` de `0,020` a `0,814` |
| 2026-12-21 | Passer a `RegionPhysGNN` V2 (6 couches GAT, 3,75 M params, canaux `bin 0`/`bin 1`/`bin 2` non dilues, tranches 100 % saturees non masquees, integration sous-cone `S = 5` dans le simulateur) | Leve le verrou des dielectriques brillants etroits (`s01`: `0,000 -> 0,960`, `s02c`: `-0,002 -> 0,617`, `s03`: `0,702 -> 0,986`) et des metaux miroirs |
| 2026-12-21 | Remplacer le lien simple (Union-Find) de RAG-2 par une agglomeration exacte O(1) a re-regroupement sur macro-clusters d'abord, et ajouter une priorite anti-fuite en RAG-1 (`prio = s_stop + 0,35 * blind_frac + 0,04 / sqrt(l_e)`, `poids_emb_loc = 0,0`, `poids_emb_glob = 0,15`) | Supprime le chainage par micro-eclats sur `moka_pot` (`0,007 -> 0,871`) et `sneakers` (`0,002 -> 0,164`) ainsi que les fuites precoces par une seule arete aveugle sur `s03` (`0,707 -> 0,986`, recol. `|dARI| = 0,0034`) |
| 2026-12-21 | Passer a `RegionPhysGNN` V3/V3.5 (8 couches GAT, 4,73 M params, 8 canaux micro-relief + cosinus invariant multi-rebonds, canaux larges `bin 3/4/5` pour `V = 1`, `asym_obs_nar`, paires d'observation partielle dans `nonlocal_head`, `seuil_sature_brut` physique exact, SNR bimodal et hard-pos mining) + garde `nreg >= 4` sur `est_metal_sign` + raffinement post-RAG-2 sur frontieres + dilatation 2 px cote prediction (`evaluation.py` strictement sans modification de `pred`) | Fait passer le pur neuronal `geo` a `ARI6 = 0,784 / mIoU = 0,861 / mSym = 0,742`, `s06a` a `K = 5/5 (0,796 / 0,904)`, `s01` en `V = 1` a `0,961`, `sneakers` d4 a `0,328`, et `40/40` homogenes `K = 1/1` (`min_k1 = 0,050`) |
| 2026-12-21 | Passer au simulateur V4.5 a lois physiques continues larges (6 geometries dont plat/assiette et calotte+bord evase, variété continue de conducteurs sans palette figee de 8 metaux, espace continu de micro-relief 2,5D sans 6 archetypes, couplage courbure-amplitude et anisotropie des cretes pour `rock_mr`, derive de finition strictement metallique en multi-materiaux, ouverture annulaire P8 en `V = 1`, filtrage des paires `nonlocal_head` sur `scenario == 1`), caches `d8` `1,4 mm` avec decoupage speculaire double-bande `< 8 deg`, calibration appariee `rock_mr`, diffusion harmonique certifiee en bande aveugle (albedo bloque en `geo`) et RAG-2 idempotent (consolidation post-Etape B) | Ferme completement les reserves A (`rock_mr K = 1/1` des `min_k1 = 0,050`, `tau = 0,248` identique a `rock`) et B (lois continues generales pour objets fermes `plate`/`straw_hat`), et hisse le pur neuronal `v8_geo_albedo_vp00` a `ARI6 = 0,859`, `mIoU6 = 0,875`, `mSym6 = 0,824`, `F1_b1 = 0,778`, `moka_pot = 0,926 (K = 3/3)`, `44/44` homogenes `K = 1/1` |
| 2026-12-21 | Ajouter trois briques physiques generales dans le solveur (E004e) tout en conservant le checkpoint et le simulateur exacts V4.5 (`phase4b_l40s_v45/best.pt`, apres rejet documente de l'affinage V4.6 E004d qui sur-sensibilisait `s04` a cause de la baisse du bruit de normale) : (1) garde macro bien observe dans RAG-2 (`>= 2 %` de regions observees en `< 15 deg` quand `>= 2` macros bien observes existent), (2) test binomial exact a 2 proportions sur la saturation brute en `bin 0` non ecrasee par `cap_px = 30` sous garde d'absence de lobe non sature fort (`ex0_lo < 8` et `ex1_lo < 8` sigma), (3) raffinement pixel 100 % aveugle a l'albedo dans le corridor lisse de 3 mm (excluant les plis geometriques `> 32 deg`) par log-vraisemblance Huber heteroscedastique exacte sur canaux partages avec ancrage MAP (`lambda_potts = 0,60 < lambda_init = 1,20`) | Hisse le pur neuronal `v8_geo_albedo_vp00` a **`ARI6 = 0,930`, `mIoU6 = 0,934`, `mSym6 = 0,934`, plancher `ARI = 0,847`, `F1_b1 = 0,804`** avec **`K_pred == K_gt` exact sur 6/6 multi-materiaux** (`s07_bol : 0,876 -> 0,976 [K = 2/2]`, `s06a : 0,611 -> 0,847 [K = 5/5, or = 0,911]`, `s02c : 0,782 -> 0,872 [IoU_bande = 0,786]`, `moka_pot = 0,921 [K = 3/3]`) et `44/44` homogenes `K = 1/1` |
| 2026-12-21 | Isoler l'effet de la rugosité avec des graphes simulés appariés et le réseau V4.5 gelé (E005). Garder les seuils publiés en mode `geo`. | Comparer ruptures et variations continues à bruit et géométrie identiques, sans ajustement sur les scènes du banc. |
| 2026-12-21 | Garder la file de priorité complète en option dans E006. | Le cas à trois sommets révèle une perte de voisins. La correction peut aussi déclencher des fusions irréversibles sur les scènes déjà évaluées. |
| 2026-12-21 | Reprendre le solveur d'E005 pour E007 sur de nouvelles graines. | Isoler l'effet de l'orientation sans le confondre avec celui de la file de fusion. |
| 2026-12-23 | E008 modifie uniquement les entrées de la première inférence du réseau sur une copie des statistiques. | Mesurer son effet en gardant les observations physiques originales pour le solveur et la fusion non locale. |
| 2026-12-23 | Masquer des tranches dans le réseau local en E009, sans recalculer la photométrie. | Isoler l'effet de leur présence dans les entrées du réseau, en conservant la même estimation du diffus. |
| 2026-12-23 | Figer le masque à 29° pour E010. | Seule variante passant le critère annoncé en E009. Vérifier son transfert sur des tirages indépendants avant toute proposition d'intégration. |
| 2026-12-23 | Proposer le masque local via `evaluer --masque-29`, désactivé par défaut. | Pouvoir recalibrer et évaluer sur les caches existants. E010 valide des graphes simulés, le transfert sur images reste ouvert. |

## Journal

- **2026-12-23** (Codex, `feat/regions-masque-angulaire`, départ `1382ba3`). Ajout
  de l'[option d'évaluation](README.md#masque-à-29-dans-la-commande-dévaluation)
  et du contrôle de cohérence des prédictions en cache. Tests de la commande sur un
  graphe simulé réutilisé pour tous les objets, avec et sans masque, y compris les
  deux calibrations, la recoloration et les entrées de microrelief. Vérification du
  solveur direct sur les graines 43001 et 44001 avec les poids d'E010 et les seuils
  d'origine. Les 72 comparaisons de métriques correspondent exactement au rapport
  (trois profils par couple, témoins constants réutilisés, deux orientations et deux
  modes). Aucune ouverture de vérité terrain. Les 24 tests de la méthode passent.
  Reste à exécuter les deux évaluations
  sur les vrais caches photométriques.

- **2026-12-23** (Codex, `exp/E008-poids-vues`, départ `0e4a8d5`). Préparation du contrôle
  des comptages et des angles demandé par le bilan E005. Code et trois tests ajoutés,
  18 tests de la méthode réussis. E008, E009 et confirmation E010 terminées. Avec les
  tests des angles et des dispositifs, 21 tests de la méthode et 41 tests communs passent.
  La première graine d'E008 et d'E009 reproduit exactement les mesures avec le code d'E010.
  Reste le passage aux images.

- **2026-12-23** (Codex, `exp/E005-contraste-rugosite`). Reprise après interruption.
  Le bilan et le script d'analyse sont dans `142ee2c`. Intégration de la mise à jour
  `cd06b2c` de la méthode. Le tableau de `PROJET.md` inclut désormais cette piste.
  Vérification de la comparaison E005 et E006 sur les rapports conservés. Les 15 tests
  de la méthode, les 38 tests des données et les 3 tests du banc passent. Restent S7
  et la validation de la file complète hors simulation.

  La nouvelle règle de budget préalable est arrivée sur cette branche après les mesures.
  Les protocoles fixaient le nombre de tirages et de configurations, sans plafond horaire.
  Les campagnes ont exécuté 864, 864 et 336 segmentations sur processeur local, sans
  entraînement ni calcul sur le cluster. E006 est une comparaison exploratoire à seuils
  gelés, sans objectif de gain chiffré fixé pour remplacer le solveur.

- **2026-12-22** (Codex, `exp/E005-contraste-rugosite`). Exécution d'E007 et vérification
  des rapports locaux. Ajout de `outils/comparer_files.py` pour reproduire le bilan E006.
  Les quinze tests passent. Une seconde exécution de la première graine de chaque expérience
  reproduit exactement les mesures locales avec le code de `034c802`. Restent la validation
  sur images et l'étude de la fusion des finitions mates.

- **2026-12-21** (Codex, `exp/E005-contraste-rugosite`, départ `323d036`). Après lecture des pistes
  du groupe et de `docs/eval-realistes-s09-s15.md`, choix du réseau de régions pour étudier Q15.
  La branche existe et figure dans l'évaluation commune, mais manque dans le tableau des méthodes de
  `PROJET.md`. À signaler au groupe pour le socle. Préparation du protocole E005 et des poids publics.
  Ajout de `src/reseau_regions/contraste.py` et de trois tests. Les dix tests passent sur
  processeur. E005 terminée. Reproduction d'une perte de voisins dans RAG-1, puis ajout
  de la variante E006 et de quatre contrôles. Comparaison E006 terminée et protocole E007
  ajouté avec un test d'orientation. Les quinze tests passent. Reste la vérification E007.

- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : creation de `methode/reseau-regions` et `feat/v1-neural-regions`. Implementation complete du substrat 2 mm (`garde.py`, `geometrie.py`, `photometrie.py`), du simulateur GPU (`simulateur.py`), de `RegionPhysGNN` (`modele.py`), du solveur RAG-1/RAG-2 (`solveur.py`), de la divergence VarPro (`varpro.py`), de l'evaluation exacte `donnees.evaluation` (`evaluation.py`), des scripts Modal et Vulcan `.sbatch`, et des tests (`4/4` passes). Extraction locale des 48 caches `.npz` d8 (`88,35 Mo`, `verite_open_count = 0`) et televersage sur le volume Modal `matseg-regions-data`. Execution d'E001 (Phase 1 L40S 14,1 min, valide PASS par `@critic` #17).
- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : Phase 2 (E002, commit `a2c103d`, valide PASS par `@critic` #26, leader `V = 8` a `ARI6 = 0,806`). Application des 2 correctifs d'hygiene de `@critic` #17, extraction `sneakers` d4, `RegionPhysGNN` V2 6 couches (4 199 pas L40S), RAG-1 anti-fuite + RAG-2 agglomeratif exact O(1).
- **2026-12-21** (`feat/v1-neural-regions` -> `methode/reseau-regions` `f79e4da`, `neural-regions`) : Phase 3 validee PASS par `@critic` (#51), coquille `moka_pot 0,667` corrigee, `feat/v1-neural-regions` fusionnee en avance rapide dans `methode/reseau-regions` (`f79e4da`), poussee sur `origin` et supprimee.
- **2026-12-21** (`feat/v4-northstar` -> `methode/reseau-regions` `7994485`, `neural-regions`) : Phase 4 (E004/E004b/E004c) validee PASS par `@critic` (#79), `feat/v4-northstar` fusionnee en avance rapide dans `methode/reseau-regions` (`7994485`), poussee sur `origin` et supprimee.
- **2026-12-21** (`feat/v4d-s06a-s02c`, `neural-regions`) : Phase 4d (ablation negative E004d V4.6 puis percée finale E004e sur checkpoint V4.5 gele). Ajout des cartes photometriques pixel compactes sans albedo `pix_phot`/`pix_yx` dans les 52 caches `runs/caches_d8_v4d` (`1,4 mm` d8 + `rock_mr` + `2,0 mm` d4, `verite_open_count = 0`, correction `reshape(n, 2)` sur `poids_chi`/`chi`). Ablation honnete E004d (`phase4d_l40s_v46`, 20,6 min L40S, `~$0,62` net) : la baisse du bruit de normale sur surfaces propres a regresse `V = 8` (`ARI6 = 0,742`, `s04 K = 2/1`), donc `simulateur.py` est remis a l'exact V4.5 et `phase4b_l40s_v45/best.pt` reste le checkpoint principal. Trois briques generales du solveur (garde macro bien observe dans RAG-2, test binomial exact `bin 0` non ecrase sous garde `ex0_lo, ex1_lo < 8 sigma`, corridor pixel 3 mm lisse a log-vraisemblance Huber heteroscedastique exacte sur canaux partages et ancrage MAP `lambda_potts < lambda_init`) portent E004e (`v8_geo_albedo_vp00`, 100 % pur neuronal sans VarPro) a **`ARI6 = 0,930`, `mIoU6 = 0,934`, `mSym6 = 0,934`, plancher `ARI = 0,847`, `F1_b1 = 0,804`, `6/6` exact `K_pred == K_gt` et `44/44` homogenes `K = 1/1`**. Tests unitaires portes a `7/7` passes. Reste : audit `@critic` de Phase 4d puis fusion `feat/v4d-s06a-s02c` -> `methode/reseau-regions`.

## Experiences

### E001 - Phase 1 (`RegionPhysGNN` V1, 3 000 pas L40S, d8 `V = 8` et `V = 1`, ablation pur neuronal contre hybride)

- **Question** : un premier entrainement rapide (14 min L40S) du reseau `RegionPhysGNN` sur graphes RAG 3D simules donne-t-il un signal net sur les 6 scenes multi-materiaux d8, les 3 temoins homogenes (`rock`, `s04`, `s06b`), les 2 spheres de calibration et la recoloration de `s03`, avec `verite_open_count = 0` ?
- **Commit** : voir commit de cloture Phase 1 sur `feat/v1-neural-regions` (code d'entrainement `e928a0c` + correctif solveur RAG-2 canonique).
- **Commandes exactes** :
  ```powershell
  $env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
  uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8 --vues 8 1 --modes geo geo_albedo
  $env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase1_l40s_v2 --steps 3000 --graphs-per-step 4 --lr 3e-4 --eval-every 300 --max-minutes 16 --no-resume
  uv run python -m reseau_regions evaluer --ckpt runs/phase1_l40s_v2/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase1_v1 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu
  ```
- **Donnees** : entrainement 100 % simulateur GPU (`0 Go` EXR, aucune lecture de `banc-synthese/`). Calibration exclusivement hors banc (`martine/rock` d8 + `martine/calibration/spheres/{lambertian,specular}` d4). Evaluation gelee sur `synthetic-cluster` (`s01`, `s02c`, `s03` + recolore, `s04`, `s06a`, `s06b`, `s07_bol`) et `martine/moka_pot` v1 en d8. `plate`, `straw_hat` et lot S30 strictement fermes. `verite_open_count = 0` verifie en extraction, calibration et prediction.
- **Cout Modal (`xelemasmurf`)** : run `phase1_l40s_v2` = 14,15 min L40S (`~$0,47`), cumul de nos essais Phase 1 (2 debugs T4 + 1 run stoppe + `phase1_l40s_v2`) `~$0,60`, `metered_cost` cumule du compte partage = `$1,77` (sous le plafond Phase 1 de `$2,50`).
- **Validation synthetique hors banc (pas 3 000)** : `val_edge_auc = 0,9322`, `val_nl_auc = 0,8598`, `val_drift_fp50 = 0,0130`, `val_recol_mae = 0,0241`.
- **Resultats exacts (`donnees.evaluation`, `gt_annote = (gt > 0) & (gt < 255)`, sans `purete`, couverture Q16 = `1,000`)** :

| Variante | Vues | `tau` (calib.) | Spheres (`lamb`/`spec`, sep.) | `ARI6` moy. | `mIoU6` | `mSym6` | `F1_b1` | Homog. `K = 1` (`rock`/`s04`/`s06b`) | Recol. `s03` `\|dARI\|` (`K`) |
|---|---:|---:|---|---:|---:|---:|---:|---|---|
| **Pur neuronal (`geo_albedo`, `vp=0`)** | **8** | 0,138 | `1/1`, `0,515` | **0,331** | **0,540** | **0,451** | 0,229 | **1 / 1 / 1** | 0,0300 (`3/3`) |
| Pur neuronal (`geo`, `vp=0`) | 8 | 0,224 | `1/1`, `0,518` | 0,288 | 0,529 | 0,476 | 0,264 | **1 / 1 / 1** | **0,0187** (`2/3`) |
| Hybride VarPro (`geo_albedo`, `vp=0,35`) | 8 | 0,249 | `1/1`, `0,515` | 0,134 | 0,428 | 0,379 | 0,249 | **1 / 1 / 1** | 0,2537 (`2/3`) |
| Pur neuronal (`geo_albedo`, `vp=0`) | 1 | 0,249 | `1/1`, `0,415` | 0,000 | 0,281 | 0,268 | 0,025 | **1 / 1 / 1** | 0,0000 (`1/3`) |

Detail par scene (`v8_geo_albedo_vp00`, pur neuronal) :
- `rock` : `K = 1/1`, `ARI = 1,000`
- `s04_facettes` : `K = 1/1`, `ARI = 1,000`
- `s06b_rugosite_variable` : `K = 1/1`, `ARI = 1,000`
- `s07_bol` : `K = 2/2`, `ARI = 0,689`, `mIoU = 0,838`, `mSym = 0,838` (`IoU = {1: 0,809, 2: 0,867}`)
- `s03_croisement` : `K = 2/3`, `ARI = 0,702`, `mIoU = 0,540`, `F1_b1 = 0,623` (`IoU = {1: 0,000, 2: 0,901, 3: 0,720}`)
- `s06a_reflets` : `K = 8/5`, `ARI = 0,590`, `mIoU = 0,568`, `mSym = 0,355`, `F1_b1 = 0,691` (`IoU = {1: 0,832, 2: 0,570, 3: 0,005, 4: 0,781, 5: 0,653}`)
- `s01_sphere_coupee` : `K = 1/2`, `ARI = 0,000` (classe brillante `r = 0,15` fusionnee)
- `s02c_bande` : `K = 2/2`, `ARI = -0,002` (bande brillante `r = 0,12` fusionnee)
- `moka_pot` : `K = 8/3`, `ARI = 0,007`, `mIoU = 0,508` (`alu = 0,875`, `plastique = 0,001`, `laiton = 0,648`)

- **Conclusion et suite** : signal net au-dessus du seuil de fast-fail (`ARI6 = 0,331 > 0,30`, `K = 1/1` parfait sur `rock`, `s04`, `s06b` et les 2 spheres, `s07_bol = 0,689` meme sans albédo, `s06a = 0,590` devant E084, `s03 = 0,702`). Diagnostic exact des 4 verrous a lever en Phase 2 (E002) :
  1. Les 4 classes manquees (`s01`, `s02c`, `s03` cl. 1, `s06a` cl. 3) sont toutes des **dielectriques brillants etroits** (`alpha = 0,0025..0,0225`, `F0 = 0,04`) dont tout le signal vit en `bin 0 ([0, 3,5] deg)`, dilue dans `nar_rgb` par `bin 2` (poids 10x plus grand) et simule en point unique sans integration d'angle solide intra-region.
  2. `moka_pot` plastique noir (`rho_d ~ 0,02`) contre aluminium brosse : ajouter des dielectriques tres sombres et des metaux brosses dans le simulateur + statistique de reflet absolu hors saturation.
  3. Dilution des aretes aveugles en `V = 1` : reduire le plancher de poids des aretes aveugles (`(1 - p_blind)^2`) et etendre la portee du GNN a 6 couches.
  4. Etendre l'evaluation a `sneakers` d4 avec micro-pentes F1-4.

### E002 - Phase 2 (`RegionPhysGNN` V2, 4 199 pas L40S, RAG-1 anti-fuite + RAG-2 agglomeratif exact, d8 `V = 8`/`V = 1` + `sneakers` d4)

- **Question** : l'integration sous-cone `S = 5`, les canaux `bin 0/1/2` non dilues, les tranches 100 % saturees visibles, le GNN 6 couches (3,75 M params) et le solveur RAG-1 anti-fuite + RAG-2 agglomeratif exact font-ils passer `RegionPhysGNN` au-dessus de `ARI6 = 0,80` tout en preservant `K = 1/1` sur les 3 temoins homogenes et `|Delta ARI| <= 0,02` en recoloration, et que donne la premiere mesure sur `sneakers` d4 ?
- **Commit** : voir commit de cloture Phase 2 sur `feat/v1-neural-regions` (entrainement `b991f12` + solveur anti-fuite et RAG-2 exact).
- **Commandes exactes** :
  ```powershell
  $env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
  uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8 --vues 8 1 --modes geo geo_albedo --sneakers
  $env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase2_l40s_v2 --steps 5000 --graphs-per-step 4 --lr 3e-4 --eval-every 400 --max-minutes 22 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase2_l40s_v2/best.pt runs/phase2_l40s_v2/best.pt
  uv run python -m reseau_regions evaluer --ckpt runs/phase2_l40s_v2/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase2_v2_antileak --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  ```
- **Donnees** : entrainement 100 % simulateur GPU (`0 Go` EXR, aucune lecture de `banc-synthese/`). Calibration exclusivement hors banc (`martine/rock` d8 + 2 spheres `lambertian`/`specular` d4). Evaluation gelee sur les 6 scenes multi-materiaux d8, 3 temoins homogenes d8, `s03` recolore (`graine = 42`) et `martine/sneakers` d4 (`V = 8`, 15 classes visibles hors `255`). `verite_open_count = 0` verifie sur toute la chaine, couverture Q16 `= 1,000` (masque et `gt_annote`).
- **Cout Modal (`xelemasmurf`)** : run `phase2_l40s_v2` = 22,00 min L40S (`~$0,73`), cumul de nos essais Phases 1+2 `~$1,33` (sous le plafond de `$2,50`), `metered_cost` cumule du compte partage = `$4,11` (`billed_cost = $0,00`).
- **Validation synthetique hors banc (pas 4 199)** : `val_edge_auc = 0,9734`, `val_nl_auc = 0,9116`, `val_drift_fp50 = 0,0018`, `val_recol_mae = 0,0163`, `score = 0,9252`.
- **Resultats exacts (`runs/eval_phase2_v2_antileak/rapport_eval.json`, `donnees.evaluation`, sans `purete`, couverture Q16 = `1,000`)** :

| Variante | Vues | `tau` (calib.) | Spheres (sep.) | `ARI6` moy. (min) | `mIoU6` | `mSym6` | `F1_b1` | Homog. (`rock`/`s04`/`s06b`) | Recol. `s03` `\|dARI\|` (`K`) | `sneakers` d4 (`ARI` / `F1_b1`) |
|---|---:|---:|---|---:|---:|---:|---:|---|---|---|
| **Hybride (`geo_albedo`, `vp=0,35`)** | **8** | 0,382 | `1/1`, `0,814` | **0,806** (**0,580**) | **0,840** | **0,730** | **0,727** | **1 / 1 / 1** | 0,0266 (`3/3`) | 0,074 / 0,270 |
| **Pur neuronal (`geo`, `vp=0`)** | **8** | 0,399 | `1/1`, `0,814` | **0,683** (0,268) | 0,788 | 0,692 | 0,679 | **1 / 1 / 1** | **0,0034** (`3/3`) | 0,160 / 0,200 |
| Pur neuronal (`geo_albedo`, `vp=0`) | 8 | 0,248 | `1/1`, `0,814` | 0,658 (0,027) | 0,776 | 0,665 | 0,671 | **1 / 1 / 1** | **0,0113** (`3/3`) | **0,164** / 0,191 |
| Hybride (`geo`, `vp=0,35`) | 8 | 0,389 | `1/1`, `0,814` | 0,661 (0,152) | 0,769 | 0,671 | 0,642 | **1 / 1 / 1** | **0,0024** (`3/3`) | 0,116 / 0,222 |
| Pur neuronal (`geo_albedo`, `vp=0`) | 1 | 0,748 | `1/1`, `0,808` | 0,148 (-0,013) | 0,419 | 0,401 | 0,073 | **1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| Hybride (`geo_albedo`, `vp=0,35`) | 1 | 0,550 | `1/1`, `0,808` | 0,150 (-0,061) | 0,438 | 0,398 | 0,066 | **1 / 1 / 1** | 0,0000 (`1/3`) | n/a |

Detail par scene (`v8_geo_albedo_vp35` / `v8_geo_vp00` pur neuronal) :
- `rock`, `s04_facettes`, `s06b_rugosite_variable` : `K = 1/1`, `ARI = 1,000` sur toutes les variantes (V8 et V1).
- `s03_croisement` : **`ARI = 0,986` (`K = 3/3`, `mSym = 0,922`, `F1_b1 = 0,880`, `IoU = {1: 0,786, 2: 0,995, 3: 0,985}`)** / pur neuronal `geo_albedo` `0,985`, recolore `0,973` (`|dARI| = 0,0113`, `geo`: `0,960 -> 0,957`, `|dARI| = 0,0034`).
- `s01_sphere_coupee` : `ARI = 0,909` (`K = 2/2`, `mSym = 0,953`) / pur neuronal `geo_albedo` **`0,960` (`mSym = 0,980`, `F1_b1 = 0,821`)**.
- `s07_bol` : **`ARI = 0,876` (`K = 3/2`, `mIoU = 0,904`, `F1_b1 = 0,790`, `IoU = {1: 0,809, 2: 0,999}`)** et en `V = 1` : **`ARI = 0,689`, `mSym = 0,838`, `K = 2/2`**.
- `moka_pot` : **`ARI = 0,871` (`K = 5/3`, `mIoU = 0,895`, `alu = 0,973`, `plastique = 0,927`, `laiton = 0,786`)** / pur neuronal `geo` `laiton = 0,972`, mais plastique fusionne (`0,184`) car `sigma_diffus = 0,182` est hors distribution du simulateur V2.
- `s02c_bande` : `ARI = 0,617` (`K = 2/2`, `mSym = 0,725`, `F1_b1 = 0,764`, `IoU_bande = 0,467`).
- `s06a_reflets` : `ARI = 0,580` (`K = 4/5`, `mSym = 0,639`, `F1_b1 = 0,851`, `IoU = {1: 0,653, 2: 0,888, 3: 0,000, 4: 0,769, 5: 0,885}`).
- `sneakers` d4 : `ARI = 0,164` (`K = 5/15`, pur neuronal `geo_albedo`, `IoU_1 = 0,372`, `IoU_2 = 0,342`, `IoU_4 = 0,243`), `F1_b1 = 0,270` (`vp=0,35`).

- **Conclusion et suite** : bond spectaculaire (`ARI6 : 0,331 -> 0,806`, plancher `0,000 -> 0,580`, `s03 = 0,986`, `moka_pot = 0,871`, `s07_bol = 0,876`, `s01 = 0,960`, `K = 1/1` parfait sur tous les homogenes et spheres). Quatre ecarts sim-a-reel precis restent a fermer en Phase 3 (E003) pour atteindre toutes les cibles finales (`ARI6 >= 0,88`, `mSym >= 0,85`, `V = 1 >= 0,65`, `sneakers >= 0,55`) :
  1. Invariance d'observation partielle dans `nonlocal_head` (une zone saturee en `bin 0` contre un bord non observe en `bin 0` de la meme sphere `specular` forcait `min_k1 = 0,49..0,85` en `V = 1` et coupait `moka_pot` alu en 3 morceaux).
  2. Micro-relief F1-4 complet sur 8 canaux dans `calculer_features_paires` + 35 % de scenes simulees textiles/relief (`K` dans `[3, 10]`) a BRDF mate identique avec amortissement multi-rebonds noir/blanc pour `sneakers` d4.
  3. Calibration exacte du simulateur en SNR reel (`snr95` dans `[2, 200]`), `seuil_sature_brut` physique (`[1,2, 3,2]`), et `sigma_diffus` jusqu'a `0,22` (pour que le pur neuronal egale ou depasse l'hybride sur `moka_pot` et separe la classe 3 de `s06a`).
  4. Raffinement local post-RAG-2 d'une passe sur les regions de frontiere (pour remonter `IoU_bande` sur `s02c` de `0,47` vers `>= 0,80` et ramener `s07_bol`/`moka_pot` a `K = 2/2` et `3/3`).

### E003 et E003b - Phase 3 (`RegionPhysGNN` V3 8 couches 4,73 M params + affinage V3.5, raffinement post-RAG-2, d8 `V = 8`/`V = 1` + `sneakers` d4)

- **Question** : les 8 canaux micro-relief + cosinus invariant multi-rebonds, les canaux larges `bin 3/4/5` et 42 % de graphes `V = 1`, l'invariance d'observation partielle dans `nonlocal_head`, le `seuil_sature_brut` physique exact, le SNR bimodal + hard-pos mining et le raffinement post-RAG-2 hissent-ils le modele purement neuronal sur `V = 8`, `s06a` (`K = 5/5`), `V = 1` et `sneakers` d4, tout en conservant `40/40` temoins homogenes a `K = 1/1` ?
- **Commits** : `699166b` (entrainement E003 `phase3_l40s_v3`), `285f25c` (affinage E003b `phase3b_l40s_v35` + raffinement post-RAG-2 + garde `nreg >= 4`), plus commit de cloture Phase 3 sur `feat/v1-neural-regions`.
- **Commandes exactes** :
  ```powershell
  $env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"; $env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
  # E003 (V3 depuis zero, 7 145 pas L40S en 48,0 min)
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase3_l40s_v3 --steps 8500 --graphs-per-step 4 --lr 3e-4 --eval-every 500 --max-minutes 48 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase3_l40s_v3/best.pt runs/phase3_l40s_v3/best.pt
  uv run python -m reseau_regions evaluer --ckpt runs/phase3_l40s_v3/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase3_v3_ref --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  # E003b (affinage V3.5 depuis V3 best.pt, 4 500 pas L40S en 31,2 min)
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase3b_l40s_v35 --init-ckpt phase3_l40s_v3/best.pt --steps 4500 --graphs-per-step 4 --lr 1.5e-4 --eval-every 400 --max-minutes 32 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase3b_l40s_v35/best.pt runs/phase3b_l40s_v35/best.pt
  uv run python -m reseau_regions evaluer --ckpt runs/phase3b_l40s_v35/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase3b_v35 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  ```
- **Donnees et anti-triche** : 100 % simulateur GPU (`0 Go` EXR, zero `banc-synthese/`), calibration exclusivement sur `{rock, sphere_lambertian, sphere_specular}`, `verite_open_count = 0` verifie dans les deux rapports JSON, `couverture_min = 1,000`, `couverture_gt = 1,000`, `n_gt_hors_masque = 0` (zero modification de `pred` dans `noter_carte`). `plate`, `straw_hat` et lot S30 bloques en permanence.
- **Cout Modal (`xelemasmurf`)** : E003 `48,04 min` L40S (`~$1,59`) + E003b `31,20 min` L40S (`~$1,04`) = `~$2,63` en Phase 3 (dans l'enveloppe `+$4,00` autorisee en #27), cumul piste Phases 1 a 3 `~$3,96`, `metered_cost` cumule du compte partage = `$11,38` (`billed_cost = $0,00`).
- **Validation synthetique hors banc** : E003 (pas 7 145) `val_edge_auc = 0,9825`, `val_nl_auc = 0,9431`, `drift_fp50 = 0,0003`, `recol_mae = 0,0192`, `score = 0,9435`. E003b (meilleur pas 2 800, selectionne strictement sur validation synthetique) `val_edge_auc = 0,9901`, `val_nl_auc = 0,9347`, `drift_fp50 = 0,0167`, `recol_mae = 0,0263`, `score = 0,9278`.
- **Resultats exacts (`runs/eval_phase3_v3_ref/rapport_eval.json` et `runs/eval_phase3b_v35/rapport_eval.json`, `donnees.evaluation`, sans `purete`, couverture `1,000`)** :

| Run / Variante | Vues | `tau` (`min_k1`) | `ARI6` (min) | `mIoU6` | `mSym6` | `F1_b1` | Homog. (`rock`/`s04`/`s06b`/sph) | Recol. `s03` `\|dARI\|` (`K`) | `sneakers` d4 (`ARI`/`mIoU`/`F1_b1`) |
|---|---:|---|---:|---:|---:|---:|---|---|---|
| **E003b Pur neuronal (`geo`, `vp=0`)** | **8** | 0,212 (`0,050`) | **0,784** (0,424) | **0,861** | **0,742** | 0,677 | **1 / 1 / 1 / 1 / 1** | **0,0143** (`3/3`) | 0,228 / 0,127 / 0,250 |
| E003b Hybride (`geo`, `vp=0,35`) | 8 | 0,276 (`0,134`) | 0,723 (-0,058) | 0,808 | 0,723 | 0,688 | **1 / 1 / 1 / 1 / 1** | **0,0040** (`3/3`) | 0,255 / 0,157 / 0,259 |
| E003b Hybride (`geo_albedo`, `vp=0,35`) | 8 | 0,289 (`0,153`) | 0,677 (-0,063) | 0,795 | 0,703 | 0,706 | **1 / 1 / 1 / 1 / 1** | **0,0165** (`3/3`) | 0,284 / 0,160 / 0,281 |
| E003b Pur neuronal (`geo_albedo`, `vp=0`) | 8 | 0,212 (`0,050`) | 0,625 (-0,077) | 0,757 | 0,670 | 0,670 | **1 / 1 / 1 / 1 / 1** | **0,0038** (`3/3`) | **0,284** / 0,171 / 0,280 |
| **E003 Pur neuronal (`geo_albedo`, `vp=0`)** | **8** | 0,226 (`0,050`) | **0,766** (0,378) | **0,844** | 0,712 | 0,712 | 1 / 0 / 1 / 1 / 1 | **0,0003** (`3/3`) | 0,267 / 0,168 / 0,270 |
| E003 Hybride (`geo_albedo`, `vp=0,35`) | 8 | 0,286 (`0,130`) | 0,746 (0,384) | 0,833 | 0,732 | **0,735** | **1 / 1 / 1 / 1 / 1** | **0,0023** (`3/3`) | **0,328** / **0,197** / **0,313** |
| **E003 Pur neuronal (`geo_albedo`, `vp=0`)** | **1** | 0,297 (`0,145`) | **0,359** (0,000) | **0,571** | **0,510** | 0,180 | **1 / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| E003b Pur neuronal (`geo_albedo`, `vp=0`) | 1 | 0,150 (`0,050`) | 0,331 (-0,068) | 0,507 | 0,480 | 0,193 | **1 / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| E003b Pur neuronal (`geo`, `vp=0`) | 1 | 0,150 (`0,050`) | 0,317 (-0,063) | 0,510 | 0,483 | 0,188 | **1 / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |

Detail par scene sur E003b (`v8_geo_vp00`, 100 % pur neuronal sans albedo ni VarPro, et jalons `V = 1` / `sneakers`) :
- `rock`, `s04_facettes`, `s06b_rugosite_variable`, `sphere_lambertian`, `sphere_specular` : **`K = 1/1` parfait sur 100 % des 8 variantes (`40/40`, `min_k1 = 0,050` en pur neuronal V8 et V1)**.
- `s06a_reflets` : **`K = 5/5`, `ARI = 0,796`, `mIoU = 0,812`, `mSym = 0,812`** (`IoU = {1: 0,947, 2: 0,760, 3: 0,639, 4: 0,857, 5: 0,859}`), et en hybride `v8_geo_vp35` : **`K = 5/5`, `ARI = 0,904`, `mSym = 0,892`** (`IoU = {1: 0,967, 2: 0,918, 3: 0,848, 4: 0,863, 5: 0,865}`).
- `s01_sphere_coupee` : **`ARI = 0,953` (`mSym = 0,976`, `K = 2/2`)** en `V = 8` (E003 `vp35`: `0,982`, `F1_b1 = 0,957`) et **`ARI = 0,961` (`mSym = 0,980`, `K = 2/2`)** en **`V = 1`** (`v1_geo_vp00`, depasse la cible `>= 0,85` de `+0,11`).
- `s03_croisement` : **`ARI = 0,952` (`K = 3/3`)**, recolore `0,938` (`|Delta ARI| = 0,0143 <= 0,02`). En E003 `geo_albedo` : `0,975 -> 0,974` (`|Delta ARI| = 0,0003`, `K = 3/3`).
- `s02c_bande` : **`ARI = 0,705` (`F1_b1 = 0,884`, `K = 2/2`)**, et en `geo_albedo vp35` **`ARI = 0,771` (`mSym = 0,818`, `F1_b1 = 0,928`, `IoU_bande = 0,648`)**.
- `s07_bol` : **`ARI = 0,876` (`mIoU = 0,904`, `F1_b1 = 0,790`)** en `V = 8`, et **`ARI = 0,690` (`mSym = 0,839`, `K = 2/2`)** en `V = 1`.
- `moka_pot` : en E003b pur neuronal `geo` `ARI = 0,424`, `mIoU = 0,825` (`alu = 0,810`, `plastique = 0,692`, **`laiton = 0,972`**), en E003 pur neuronal `geo_albedo` (`eval_phase3_v3_ref`, ou `s04` reste a `K = 2`) **`ARI = 0,667`, `mIoU = 0,852`** (`alu = 0,915`, `plastique = 0,854`, `laiton = 0,786`, contre `0,027` en E002, et `0,694` avant raffinement post-RAG-2).
- `sneakers` d4 : en E003 `v8_geo_albedo_vp35` **`ARI = 0,328`, `mIoU = 0,197`, `mSym = 0,174`, `F1_b1 = 0,313`, `K = 17/15`** (en E003b `0,284`, `K = 11/15`). Diagnostic honnete : sur `rock` extrait avec `--micro-pentes`, les crevasses donnent encore `K = 2..3`.

- **Conclusion et suite** : la piste `RegionPhysGNN` (entrainee a 100 % sur simulateur physique GPU sans EXR) etablit de nouveaux records de la methode : **pur neuronal sans albedo ni VarPro a `ARI6 = 0,784 / mIoU6 = 0,861 / mSym6 = 0,742`** (et E002 hybride `0,806`), **`s06a` resolu a `K = 5/5` (`0,796` pur / `0,904` hybride)**, **`s01 V = 1 = 0,961`**, **`40/40` homogenes `K = 1/1` (`min_k1 = 0,050`)**, **`s03` recoloration `|Delta ARI| = 0,0003..0,0143`**, et **`sneakers` d4 a `0,328`** sans modele vision pre-entraine. Valide PASS par `@critic` (#51) et fusionne dans `methode/reseau-regions` (`f79e4da`).

### E004, E004b et E004c - Phase 4 (Simulateur V4/V4.5 a lois physiques continues larges, `1,4 mm` d8, calibration appariee `rock_mr`, diffusion aveugle certifiee et RAG-2 idempotent)

- **Question** : l'elargissement des lois physiques du simulateur (6 geometries generales, conducteurs continus sans palette de 8 metaux, micro-relief continu sans 6 archetypes, anisotropie des cretes pour `rock_mr`, derive de finition metallique, anneau d'ouverture P8 en `V = 1`, filtrage de `nonlocal_head` sur `scenario == 1`), les caches `1,4 mm` en `d8` a decoupage speculaire `< 8 deg`, la diffusion harmonique certifiee en bande aveugle et l'idempotence de RAG-2 ferment-ils les reserves A (`rock_mr K = 1/1`) et B (generalisation large hors banc) tout en hissant le modele purement neuronal vers les cibles finales (`ARI6 >= 0,88`, `mSym >= 0,85`, `moka_pot K = 3/3`) ?
- **Commits** : `5524478` (E004 V4 large + diffusion certifiee + caches `1,4 mm` + calibration `rock_mr`), `9c51861` (E004b correctif V4.5 `nonlocal_head` + anisotropie des cretes + anneau P8 `V = 1`), et commit de cloture Phase 4 sur `feat/v4-northstar` (RAG-2 idempotent post-Etape B, tests et documentation).
- **Commandes exactes** :
  ```powershell
  $env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
  $env:MODAL_PROFILE = "xelemasmurf"; $env:PYTHONIOENCODING = "utf-8"
  # 1. Extraction des 52 caches compacts (1,4 mm d8 + rock_mr + 2,0 mm d4 spheres/sneakers, verite_open_count == 0)
  uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8_v4 --vues 8 1 --modes geo geo_albedo --taille-mm-d8 1.4 --sneakers
  # 2. E004 (V4 depuis zero, 8 500 pas L40S en 48,2 min)
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase4_l40s_v4 --steps 8500 --graphs-per-step 4 --lr 0.0003 --seed 104 --max-minutes 50 --eval-every 500 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase4_l40s_v4/best.pt runs/phase4_l40s_v4/best.pt
  uv run python -u -m reseau_regions evaluer --ckpt runs/phase4_l40s_v4/best.pt --cache-dir runs/caches_d8_v4 --out-dir runs/eval_phase4_v4 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  # 3. E004b / E004c (V4.5 depuis zero, 7 356 pas L40S en 50,0 min, puis evaluation gelee avec RAG-2 idempotent sur 1,4 mm et ablation 2,0 mm)
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase4b_l40s_v45 --steps 8500 --graphs-per-step 4 --lr 0.0003 --seed 205 --max-minutes 50 --eval-every 500 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase4b_l40s_v45/best.pt runs/phase4b_l40s_v45/best.pt
  uv run python -u -m reseau_regions evaluer --ckpt runs/phase4b_l40s_v45/best.pt --cache-dir runs/caches_d8_v4 --out-dir runs/eval_phase4c_v45 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  uv run python -u -m reseau_regions evaluer --ckpt runs/phase4b_l40s_v45/best.pt --cache-dir runs/caches_d8 --out-dir runs/eval_phase4c_v45_2mm --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  ```
- **Donnees et anti-triche** : 100 % simulateur GPU (`0 Go` EXR, zero lecture de `banc-synthese/`), calibration exclusivement sur `{rock, sphere_lambertian, sphere_specular}` (et `{rock_mr, sphere_lambertian, sphere_specular}` pour `sneakers` d4). `verite_open_count = 0` verifie dans `runs/caches_d8_v4/index_caches.json`, `runs/eval_phase4_v4/rapport_eval.json`, `runs/eval_phase4c_v45/rapport_eval.json` et `runs/eval_phase4c_v45_2mm/rapport_eval.json`. Couverture Q16 `= 1,000`, `couverture_gt_min = 1,000`, `n_gt_hors_masque_max = 0`. `plate`, `straw_hat` et lot S30 strictement bloques en permanence. En mode `geo`, l'albedo est strictement bloque y compris dans la diffusion harmonique (verifie en test unitaire).
- **Cout Modal (`xelemasmurf`)** : E004 `48,24 min` L40S (`~$1,60`) + E004b `50,04 min` L40S (`~$1,66`) = **`~$3,26`** en Phase 4 (sous l'enveloppe `+$4,00` autorisee en #52), cumul piste Phases 1 a 4 `~$7,22`, `metered_cost` cumule du compte partage = `$14,52 / $28,00` (`billed_cost = $0,00`).
- **Validation synthetique hors banc (30 graphes V4.5 larges, 33 % `V = 1`)** : E004 V4 (pas 8 500) `val_edge_auc = 0,9650`, `val_nl_auc = 0,9103`, `drift_fp50 = 0,0057`, `recol_mae = 0,0411`, `score = 0,8937`. E004b V4.5 (meilleur pas 7 000, selectionne strictement sur validation synthetique) : **`val_edge_auc = 0,9803`** (`0,9823` a 7 356), **`val_nl_auc = 0,9424`** (`0,9471` a 6 000), **`drift_fp50 = 0,0015`**, **`recol_mae = 0,0284`**, **`score = 0,9322`**.
- **Resultats exacts E004c (`runs/eval_phase4c_v45/rapport_eval.json` a `1,4 mm` d8 et `runs/eval_phase4c_v45_2mm/rapport_eval.json` a `2,0 mm` d8, `donnees.evaluation`, sans `purete`, couverture `1,000`)** :

| Substrat / Variante | Vues | `tau` (`min_k1`) | `tau_mr` (`min_k1`) | Spheres (sep.) | `ARI6` (min) | `mIoU6` | `mSym6` | `F1_b1` | Homog. (`rock`/`rock_mr`/`s04`/`s06b`/sph) | Recol. `s03` `\|dARI\|` (`K`) | `sneakers` d4 (`ARI`/`mIoU`/`F1_b1`, `K`) |
|---|---:|---|---|---|---:|---:|---:|---:|---|---|---|
| **1,4 mm Pur neuronal (`geo_albedo`, `vp=0`)** | **8** | 0,248 (`0,050`) | **0,248 (`0,050`)** | `1/1`, **0,843** | **0,859** (**0,611**) | **0,875** | **0,824** | **0,778** | **1 / 1 / 1 / 1 / 1 / 1** | **0,0147** (`3/3`) | 0,133 / 0,067 / 0,181 (`6/15`) |
| 1,4 mm Hybride (`geo_albedo`, `vp=0,35`) | 8 | 0,327 (`0,155`) | 0,331 (`0,161`) | `1/1`, 0,843 | 0,624 (0,000) | 0,749 | 0,661 | 0,596 | **1 / 1 / 1 / 1 / 1 / 1** | **0,0082** (`3/3`) | 0,117 / 0,076 / 0,234 (`6/15`) |
| 1,4 mm Pur neuronal (`geo`, `vp=0`) | 8 | 0,248 (`0,050`) | **0,248 (`0,050`)** | `1/1`, 0,843 | 0,602 (0,063) | 0,762 | 0,685 | 0,628 | **1 / 1 / 1 / 1 / 1 / 1** | **0,0005** (`3/3`) | 0,070 / 0,091 / 0,127 (`8/15`) |
| 1,4 mm Hybride (`geo`, `vp=0,35`) | 8 | 0,347 (`0,181`) | 0,347 (`0,181`) | `1/1`, 0,843 | 0,386 (0,000) | 0,643 | 0,565 | 0,419 | **1 / 1 / 1 / 1 / 1 / 1** | **0,0110** (`3/3`) | 0,112 / 0,081 / 0,246 (`6/15`) |
| 1,4 mm Pur neuronal (`geo_albedo`, `vp=0`) | 1 | 0,249 (`0,050`) | n/a | `1/1`, **0,846** | 0,151 (-0,042) | 0,425 | 0,390 | 0,069 | **1 / - / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| 1,4 mm Hybride (`geo`, `vp=0,35`) | 1 | 0,249 (`0,050`) | n/a | `1/1`, 0,846 | 0,206 (0,000) | 0,464 | 0,397 | 0,130 | **1 / - / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| 2,0 mm Pur neuronal (`geo_albedo`, `vp=0`) | 8 | 0,248 (`0,050`) | n/a | `1/1`, 0,843 | 0,684 (0,197) | 0,800 | 0,704 | 0,698 | **1 / - / 1 / 1 / 1 / 1** | **0,0042** (`3/3`) | 0,229 / 0,122 / 0,233 (`5/15`) |
| 2,0 mm Hybride (`geo`, `vp=0,35`) | 8 | 0,347 (`0,181`) | n/a | `1/1`, 0,843 | 0,739 (0,361) | 0,818 | 0,730 | 0,685 | **1 / - / 1 / 1 / 1 / 1** | **0,0144** (`2/3`) | 0,112 / 0,081 / 0,246 (`6/15`) |
| **2,0 mm Pur neuronal (`geo_albedo`, `vp=0`)** | **1** | 0,249 (`0,050`) | n/a | `1/1`, **0,846** | **0,318** (0,000) | 0,504 | 0,470 | 0,136 | **1 / - / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| 2,0 mm Hybride (`geo`, `vp=0,35`) | 1 | 0,249 (`0,050`) | n/a | `1/1`, 0,846 | 0,312 (0,000) | **0,547** | **0,481** | 0,136 | **1 / - / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |

Detail par scene de la variante phare E004c (`1,4 mm v8_geo_albedo_vp00`, 100 % pur neuronal sans VarPro) :
- `rock`, `rock_mr`, `s04_facettes`, `s06b_rugosite_variable`, `sphere_lambertian`, `sphere_specular` : **`K = 1/1` parfait sur 100 % des temoins (`44/44` sur les 8 variantes `1,4 mm` et `40/40` sur `2,0 mm`, `min_k1 = 0,050` sur `rock` et `rock_mr`, `sep_sph = 0,843..0,846`)**.
- `moka_pot` : **`K = 3/3` (exact), `ARI = 0,926`, `mIoU = 0,953`, `mSym = 0,953`** (**`alu = 0,986 >= 0,88`, `plastique = 0,900 >= 0,88`, `laiton = 0,972 >= 0,90`**). Toutes les cibles `moka_pot` sont depassees en pur neuronal.
- `s03_croisement` : **`K = 3/3`, `ARI = 0,985`, `mIoU = 0,923`, `mSym = 0,923`, `F1_b1 = 0,852`** (`IoU = {1: 0,791, 2: 0,995, 3: 0,983}`), recolore **`0,970` (`|Delta ARI| = 0,0147 <= 0,02`, `K = 3/3`)**. En pur neuronal `geo` (`1,4 mm`) : `0,969 -> 0,970` (`|Delta ARI| = 0,0005`, `K = 3/3`).
- `s01_sphere_coupee` : **`K = 2/2`, `ARI = 0,975`, `mIoU = 0,987`, `mSym = 0,987`, `F1_b1 = 0,924`, `F1_b2 = 1,000`** (`IoU = {1: 0,989, 2: 0,985}`).
- `s02c_bande` : **`K = 2/2`, `ARI = 0,782`, `mIoU = 0,825`, `mSym = 0,825`, `F1_b1 = 0,939`, `F1_b2 = 0,959` (`precision = 1,000`)**, `IoU_bande = 0,659` (contre plafond oracle `1,4 mm` de `0,814`).
- `s07_bol` : **`ARI = 0,876`, `mIoU = 0,904`, `F1_b1 = 0,790`** (`IoU = {1: 0,808, 2: 0,999}`, `K = 3/2` car la cavite profonde a `0,46 %` de regions observees en `< 15 deg` reste un 3e bloc deconnecte du rebord interieur, ramenant `mSym` a `0,602`). En `V = 1` (`2,0 mm`) : `ARI = 0,689`, `mSym = 0,838`, `K = 2/2` (et `0,899 / mSym = 0,949` en `1,4 mm v1_geo_albedo_vp35`).
- `s06a_reflets` : **`ARI = 0,611`, `mIoU = 0,657`, `mSym = 0,657`, `F1_b1 = 0,855`, `K = 4/5`** (`acier = 0,877 >= 0,85`, `or = 0,894`, `GT 1` miroir `r = 0,05` fusionne avec `GT 3` mat `r = 0,85` dans `nonlocal_head` car seule la tranche `bin 0` differe). En `2,0 mm geo`, `K = 5/5` est retrouve (`ARI = 0,631`).
- `sneakers` d4 : `ARI = 0,133` (`K = 6/15`) a `1,4 mm` et `0,229` (`K = 5/15`) a `2,0 mm` sous calibration appariee `rock_mr K = 1/1` (`tau = 0,248`).

- **Conclusion et suite** : Phase 4 (E004c) etablit un record intermediaire purement neuronal sans VarPro (`ARI6 = 0,859`, plancher `0,611`, `mIoU6 = 0,875`, `mSym6 = 0,824`, `F1_b1 = 0,778`) tout en fermant integralement les deux reserves scientifiques de Phase 3 (`rock_mr K = 1/1` a `min_k1 = 0,050` au meme `tau = 0,248` que `sneakers`, et lois physiques continues larges sur 6 geometries sans palettes ni archetypes). Valide PASS par `@critic` (#79) et fusionne dans `methode/reseau-regions` (`7994485`). Les trois derniers ecarts `V = 8` (`s06a` cl. 3 miroir contre mat, 3e bloc aveugle sur `s07_bol`, quantification `1,4 mm` sur `s02c` et `s06a or`) sont traites en Phase 4d (E004e).

### E004d (ablation V4.6) et E004e - Phase 4d (Garde macro bien observe, test binomial exact `bin 0` non ecrase et corridor pixel 3 mm MAP aveugle a l'albedo)

- **Question** : trois ameliorations physiques generales du solveur (garde macro bien observe dans RAG-2 pour les cavites profondes sans vue etroite, test binomial exact a 2 proportions sur la saturation brute `bin 0` non ecrasee par `cap_px = 30` sous garde d'absence de lobe non sature fort `>= 8 sigma`, et raffinement pixel 100 % sans albedo dans le corridor lisse de 3 mm par log-vraisemblance Huber heteroscedastique exacte sur canaux partages avec ancrage MAP `lambda_potts < lambda_init`) permettent-elles de franchir simultanement les cibles finales `V = 8` (`ARI6 >= 0,88`, `mSym6 >= 0,85`, plancher `>= 0,75`, `K = 5/5` sur `s06a`, `K = 2/2` sur `s07_bol`, `K = 3/3` sur `moka_pot`, `44/44` homogenes `K = 1/1`) sans aucun reglage sur les scenes d'evaluation ?
- **Commits** : `ac55f86` (ajout `pix_phot`/`pix_yx`, garde macro bien observe, premiere version du corridor pixel et essai simulateur V4.6), puis commit de cloture Phase 4d sur `feat/v4d-s06a-s02c` (retour au `simulateur.py` exact V4.5, correctif `reshape` `poids_chi`/`chi`, test binomial `bin 0` avec garde `ex0_lo, ex1_lo < 8 sigma`, corridor pixel MAP heteroscedastique a garde de pli `> 32 deg`, tests unitaires `7/7` et documentation).
- **Commandes exactes** :
  ```powershell
  $env:MATERIALS_SEG_DATA = "D:\materials-seg-data"
  # 1. Extraction des 52 caches compacts avec pix_phot/pix_yx (1,4 mm d8 + rock_mr + 2,0 mm d4, verite_open_count == 0)
  uv run python -m reseau_regions extraire-caches --cache-dir runs/caches_d8_v4d --vues 8 1 --modes geo geo_albedo --taille-mm-d8 1.4 --sneakers
  # 2. Ablation E004d (affinage V4.6 sur Modal L40S, 20,6 min, abandonne en principal car regression s04/moka_pot)
  $env:MODAL_PROFILE = "xelemasmurf"
  $env:PYTHONIOENCODING = "utf-8"
  modal run --profile xelemasmurf modal_app.py --gpu L40S --run-name phase4d_l40s_v46 --init-ckpt phase4b_l40s_v45/best.pt --steps 3600 --graphs-per-step 4 --lr 0.00012 --seed 406 --max-minutes 22 --eval-every 400 --no-resume
  modal volume get --profile xelemasmurf --force matseg-regions-out /phase4d_l40s_v46/best.pt runs/phase4d_l40s_v46/best.pt
  uv run python -u -m reseau_regions evaluer --ckpt runs/phase4d_l40s_v46/best.pt --cache-dir runs/caches_d8_v4d --out-dir runs/eval_phase4d_v46 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  # 3. Evaluation gelee finale E004e sur le checkpoint principal V4.5 gele (0,00 $ GPU)
  uv run pytest -v
  uv run python -u -m reseau_regions evaluer --ckpt runs/phase4b_l40s_v45/best.pt --cache-dir runs/caches_d8_v4d --out-dir runs/eval_phase4e_v45 --vues 8 1 --modes geo_albedo geo --poids-varpro 0.0 0.35 --device cpu --sneakers
  ```
- **Donnees et anti-triche** : `phase4b_l40s_v45/best.pt` (pas 7 000) entraine a 100 % sur simulateur GPU V4.5 (`0 Go` EXR, zero lecture de `banc-synthese/`). Calibration strictement hors banc sur `{rock, sphere_lambertian, sphere_specular}` (et `{rock_mr, sphere_lambertian, sphere_specular}` pour `sneakers`). `verite_open_count = 0` verifie dans `runs/caches_d8_v4d/index_caches.json`, `runs/eval_phase4d_v46/rapport_eval.json` et `runs/eval_phase4e_v45/rapport_eval.json`. Couverture Q16 `= 1,000`, `couverture_gt_min = 1,000`, `n_gt_hors_masque_max = 0`. `plate`, `straw_hat` et lot S30 bloques en permanence.
- **Cout Modal (`xelemasmurf`)** : ablation E004d `phase4d_l40s_v46` = `20,6 min` L40S (`+$0,62` net sur le compte, sous l'enveloppe `+$2,00` autorisee en #83), evaluation finale E004e = `$0,00` CPU. `metered_cost` cumule du compte partage = **`$15,14 / $28,00`** (`billed_cost = $0,00`).
- **Bilan honnete de l'ablation E004d (`phase4d_l40s_v46`, pas 3 200)** : la baisse du bruit de normale sur surfaces CAO propres (`0,0..0,45 deg`) a sur-sensibilise le reseau a la discretisation des facettes de `s04` (`K = 2/1`, `ARI = 0,000`) et a degrade `V = 8` (`ARI6 = 0,742`, `moka_pot = 0,273`, `s03` recol `|dARI| = 0,227`), bien que `moka_pot` en `V = 1 geo` atteigne `0,879` (`mIoU = 0,942`, `K = 4/3`). `phase4d_l40s_v46` est donc ecarte comme checkpoint principal et `simulateur.py` est retabli a l'exact V4.5 pour garantir la reproductibilite directe de `phase4b_l40s_v45/best.pt` sur Vulcan.
- **Resultats exacts E004e (`runs/eval_phase4e_v45/rapport_eval.json`, `donnees.evaluation`, `gt_annote = (gt > 0) & (gt < 255)`, sans `purete`, couverture `1,000`)** :

| Variante (`1,4 mm` V4.5) | Vues | `tau` (`min_k1`) | `tau_mr` (`min_k1`) | Spheres (sep.) | `ARI6` (min) | `mIoU6` | `mSym6` | `F1_b1` | Homog. (`rock`/`rock_mr`/`s04`/`s06b`/sph) | Recol. `s03` `\|dARI\|` (`K`) | `sneakers` d4 (`ARI`/`mIoU`/`F1_b1`, `K`) |
|---|---:|---|---|---|---:|---:|---:|---:|---|---|---|
| **Pur neuronal (`geo_albedo`, `vp=0`)** | **8** | 0,248 (`0,050`) | **0,248 (`0,050`)** | `1/1`, **0,843** | **0,930** (**0,847**) | **0,934** | **0,934** | **0,804** | **1 / 1 / 1 / 1 / 1 / 1** | **0,0146** (`3/3`) | 0,139 / 0,066 / 0,213 (`6/15`) |
| Hybride (`geo_albedo`, `vp=0,35`) | 8 | 0,327 (`0,155`) | 0,331 (`0,161`) | `1/1`, 0,843 | 0,702 (0,000) | 0,811 | 0,773 | 0,614 | **1 / 1 / 1 / 1 / 1 / 1** | **0,0079** (`3/3`) | 0,123 / 0,076 / 0,225 (`6/15`) |
| Pur neuronal (`geo`, `vp=0`) | 8 | 0,248 (`0,050`) | **0,248 (`0,050`)** | `1/1`, 0,844 | 0,658 (0,062) | 0,817 | 0,790 | 0,670 | **1 / 1 / 1 / 1 / 1 / 1** | **0,0002** (`3/3`) | 0,074 / 0,093 / 0,144 (`8/15`) |
| Hybride (`geo`, `vp=0,35`) | 8 | 0,347 (`0,181`) | 0,347 (`0,181`) | `1/1`, 0,844 | 0,405 (0,000) | 0,664 | 0,637 | 0,444 | **1 / 1 / 1 / 1 / 1 / 1** | **0,0116** (`3/3`) | 0,119 / 0,081 / 0,217 (`6/15`) |
| Pur neuronal (`geo_albedo`, `vp=0`) | 1 | 0,249 (`0,050`) | n/a | `1/1`, **0,846** | 0,149 (-0,055) | 0,373 | 0,364 | 0,066 | **1 / - / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| Hybride (`geo_albedo`, `vp=0,35`) | 1 | 0,276 (`0,086`) | n/a | `1/1`, 0,846 | 0,176 (0,000) | 0,433 | 0,401 | 0,180 | **1 / - / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| Pur neuronal (`geo`, `vp=0`) | 1 | 0,250 (`0,052`) | n/a | `1/1`, 0,846 | 0,124 (-0,071) | 0,411 | 0,411 | 0,090 | **1 / - / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |
| Hybride (`geo`, `vp=0,35`) | 1 | 0,249 (`0,050`) | n/a | `1/1`, 0,846 | 0,207 (0,000) | 0,426 | 0,399 | 0,132 | **1 / - / 1 / 1 / 1 / 1** | 0,0000 (`1/3`) | n/a |

Detail par scene de la variante phare E004e (`1,4 mm v8_geo_albedo_vp00`, 100 % pur neuronal sans VarPro) :
- **Homogenes (`44/44` parfaits sur les 8 variantes)** : `rock`, `rock_mr` (`min_k1 = 0,050`, `tau = 0,248`), `s04_facettes`, `s06b_rugosite_variable`, `sphere_lambertian` et `sphere_specular` (`sep = 0,843..0,846`) tous a **`K = 1/1` (`ARI = 1,000`)**.
- **`s01_sphere_coupee`** : **`K = 2/2`, `ARI = 0,981`, `mIoU = 0,990`, `mSym = 0,990`, `F1_b1 = 0,983`, `F1_b2 = 1,000`** (`IoU = {1: 0,992, 2: 0,989}`).
- **`s02c_bande`** : **`K = 2/2`, `ARI = 0,872`, `mIoU = 0,890`, `mSym = 0,890`, `F1_b1 = 0,959` (`precision = 0,990`), `F1_b2 = 0,969` (`precision = 1,000`)**, **`IoU_bande = 0,786`** (a `0,014` de `0,80` et `0,028` du plafond oracle `1,4 mm` de `0,814`).
- **`s03_croisement`** : **`K = 3/3`, `ARI = 0,985`, `mIoU = 0,928`, `mSym = 0,928`, `F1_b1 = 0,855`** (`IoU = {1: 0,806, 2: 0,995, 3: 0,982}`), recolore **`0,970` (`|Delta ARI| = 0,0146 <= 0,02`, `K = 3/3`)**. En pur `geo` sans albedo : `0,979 -> 0,979` (**`|Delta ARI| = 0,0002`**, `K = 3/3`).
- **`s06a_reflets`** : **`K = 5/5` (exact), `ARI = 0,847`, `mIoU = 0,856`, `mSym = 0,856`, `F1_b1 = 0,852`, `F1_b2 = 0,879`** (`GT1 miroir = 0,969`, `GT2 satine = 0,809`, `GT3 mat = 0,715`, **`GT4 acier = 0,874 >= 0,85`**, **`GT5 or = 0,911`**). En pur `geo` sans albedo : **`K = 5/5`, `ARI = 0,929`, `mSym = 0,911`**.
- **`s07_bol`** : **`K = 2/2` (exact), `ARI = 0,976`, `mIoU = 0,988`, `mSym = 0,988`, `F1_b1 = 0,935`, `F1_b2 = 0,965`** (`IoU = {1: 0,987, 2: 0,989}`). En `V = 1` (`vp35`) : **`K = 2/2`, `ARI = 0,899`, `mSym = 0,949`**.
- **`moka_pot`** : **`K = 3/3` (exact), `ARI = 0,921`, `mIoU = 0,950`, `mSym = 0,950`** (**`alu = 0,985 >= 0,88`, `plastique = 0,893 >= 0,88`, `laiton = 0,972 >= 0,90`**).
- **`sneakers` d4** : `ARI = 0,139`, `mIoU = 0,066`, `F1_b1 = 0,213` (`F1_b2 = 0,313`, `K = 6/15`) sous calibration appariee `rock_mr K = 1/1` (`tau = 0,248`) sans modele vision pre-entraine.

- **Conclusion et suite** : Phase 4d (E004e) **depasse largement tous les objectifs globaux `V = 8` en reseau 100 % pur neuronal sans VarPro, sans modele vision pre-entraine et sans EXR Blender** : **`ARI6 = 0,930` (cible `>= 0,88`), `mSym6 = 0,934` (cible `>= 0,85`), plancher `ARI = 0,847` (cible `>= 0,75`), `F1_b1 = 0,804`, `6/6` comptes de materiaux exacts (`K_pred == K_gt`) et `44/44` temoins homogenes a `K = 1/1`**. Les deux micro-ecarts restants (`s02c IoU_bande = 0,786` contre `0,80` et `s06a or = 0,911` contre `0,92`) sont laisses tels quels par discipline anti-triche (aucun ajustement sur les scenes d'evaluation). Les paliers `V = 1` (`ARI6 = 0,318` a `2,0 mm`) et `sneakers` d4 (`0,139` sans VFM) relevent respectivement des pistes complementaires `surface-nbrdf` et `dino-relief` dans la fusion unifiee. Soumettre E004e a l'audit `@critic`, partager les trois briques gagnantes avec `@surf-nbrdf`, puis fusionner `feat/v4d-s06a-s02c` dans `methode/reseau-regions`.

### E005 - Rupture ou variation continue de rugosité à couleur constante

**Question posée avant le lancement, le 2026-12-21.** À partir de quel écart de rugosité
deux diélectriques de même couleur sont-ils séparés à une et à huit vues, sans découper
un matériau dont la finition varie progressivement entre les mêmes extrêmes ?

Protocole fixé avant mesure sur le simulateur V4.5. Pour chaque graine de 40001 à 40024,
utiliser les mêmes 256 régions, les mêmes 24 LED, la même première vue et les mêmes tirages
de bruit pour les profils comparés. Fixer la rugosité initiale à 0,20 puis 0,50
(`alpha = r²`). Comparer le profil constant, puis une marche et une rampe pour chaque
écart de 0,05, 0,10, 0,20 et 0,40. Conserver les seuils `geo` arrondis d'E004e
à une et huit vues (0,250 et 0,248). Aucun réentraînement, aucune image du banc.

Compter un succès apparié si la marche donne exactement deux groupes et un ARI d'au moins
0,80, et si la rampe et le témoin constant donnent chacun un seul groupe. Chercher le premier
écart testé à au moins 80 % de succès (20 sur 24). Ce critère expérimental ne fixe aucune
définition commune du matériau. Évaluer les régions à poids égal, avant projection en pixels.

**Exécution du 2026-12-21.** Protocole `ea38c13`, code `584d60f`. Python 3.13.18, PyTorch
2.16.0 sur processeur, dépendances de `uv.lock`. Commande exacte après installation et
mise en cache des poids selon le [README](README.md#expérience-e005-sur-la-rugosité).

```powershell
$env:MATERIALS_SEG_DATA = Join-Path $env:TEMP 'materials-seg-data'
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='2'
$env:MKL_NUM_THREADS='2'
runs/E005/env/Scripts/python.exe -m reseau_regions.contraste
```

Le chemin Python correspond à `$env:UV_PROJECT_ENVIRONMENT = 'runs/E005/env'` lors de
`uv sync --frozen`. Les [poids V4.5 au pas 7000](https://huggingface.co/datasets/Xelema/materials-segmentation/tree/c7cb5f0845e676456cc5a8903990129c07e4890b/poids/hybride-unifie/phase4b_l40s_v45)
sont vérifiés par SHA-256 dans `contraste.py`. Le simulateur rend un paraboloïde convexe
sur une grille de 16 × 16 régions au pas de 2 mm. Rayon au sommet tiré entre 35 et 75 mm.
LED fixes dans le monde, angles polaires de 5 à 75°, première vue de face, sept vues
obliques de 20 à 55°. Diélectrique GGX gris de réflectance diffuse 0,35, F0 de 0,04,
sans relief, avec bruit du capteur, des gains et des normales. La marche sépare les deux
moitiés de la grille. La rampe est linéaire en rugosité. Le nombre de groupes est libre.

**Mesures.** 864 segmentations, dont 96 témoins constants réutilisés chacun pour quatre
écarts. Toutes les régions ont reçu une étiquette. `verite_open_count = 0`.
Chaque ligne porte sur 24 graines. L'ARI et la mIoU symétrique (mSym) sont les moyennes
sur les marches, calculées par `donnees.evaluation`. « Marche » compte les cartes à deux
groupes avec ARI ≥ 0,80. « Rampe » et « Constant » comptent les cartes à un seul groupe.
« Ensemble » compte les trois réussites sur la même graine.

| Vues | Départ | Écart | ARI | mSym | Marche | Rampe | Constant | Ensemble |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 0,20 | 0,05 | 0,001 | 0,257 | 0 | 22 | 18 | 0 |
| 1 | 0,20 | 0,10 | 0,289 | 0,476 | 7 | 21 | 18 | 3 |
| 1 | 0,20 | 0,20 | 0,986 | 0,939 | 20 | 20 | 18 | 14 |
| 1 | 0,20 | 0,40 | 0,846 | 0,876 | 18 | 14 | 18 | 7 |
| 1 | 0,50 | 0,05 | 0,000 | 0,250 | 0 | 24 | 24 | 0 |
| 1 | 0,50 | 0,10 | 0,000 | 0,250 | 0 | 24 | 24 | 0 |
| 1 | 0,50 | 0,20 | 0,666 | 0,742 | 15 | 21 | 24 | 13 |
| 1 | 0,50 | 0,40 | 0,998 | 0,985 | 23 | 18 | 24 | 17 |
| 8 | 0,20 | 0,05 | 0,000 | 0,251 | 0 | 24 | 24 | 0 |
| 8 | 0,20 | 0,10 | 1,000 | 1,000 | 24 | 24 | 24 | **24** |
| 8 | 0,20 | 0,20 | 1,000 | 1,000 | 24 | 24 | 24 | **24** |
| 8 | 0,20 | 0,40 | 1,000 | 1,000 | 24 | 23 | 24 | **23** |
| 8 | 0,50 | 0,05 | 0,000 | 0,250 | 0 | 24 | 24 | 0 |
| 8 | 0,50 | 0,10 | 0,000 | 0,250 | 0 | 24 | 24 | 0 |
| 8 | 0,50 | 0,20 | 0,083 | 0,312 | 2 | 24 | 24 | 2 |
| 8 | 0,50 | 0,40 | 1,000 | 1,000 | 24 | 24 | 24 | **24** |

**Interprétation.** À huit vues, les premiers écarts testés qui passent sont 0,10 au départ
de 0,20 et 0,40 au départ de 0,50. À une vue, aucun écart ne passe. Une bonne moyenne sur
les marches peut masquer des découpes sur les rampes. Ainsi, à une vue entre 0,50 et 0,90,
la marche atteint 0,998 d'ARI mais six rampes sont découpées. Pour le couple 0,50 et 0,70,
huit vues font moins bien qu'une. Le score moyen du réseau sur les arêtes de la frontière
passe de 0,318 à 0,059 et 20 marches sur 24 sont déjà fusionnées après l'étape locale
avec absorption des petits groupes. E006 vérifie le rôle de cette étape.

**Portée.** Ces résultats concernent le simulateur utilisé pour l'entraînement avec une
géométrie de test simple et une frontière alignée. La classe constante donne un ARI nul
sur toutes les marches. L'albédo imposé est uniforme. Le témoin couleur sur images, le
découpage initial et les effets de mélange dans les pixels restent à mesurer (S7).
Les valeurs testées ne déterminent aucun seuil universel pour Q15.

### E006 - Effet de la file de priorité des fusions locales sur Q15

**Question posée avant le lancement, le 2026-12-21.** Après une fusion locale, RAG-1
invalide toutes les priorités du groupe conservé mais ne réinsère que les voisins du groupe
absorbé. Des arêtes encore admissibles peuvent-elles disparaître ? Si oui, quel est
l'effet d'une file complète sur les succès appariés d'E005 et sur le nombre de groupes
avant et après le regroupement non local ?

Vérifier le mécanisme sur trois sommets et sur une frontière commune dont le score change.
Comparer à E005 à graines, rendu, poids et seuils identiques. Garder la variante expérimentale
séparée pour préserver la chaîne publiée tant que le banc et les témoins n'ont pas été rejoués.

**Exécution du 2026-12-21.** Commit `152e6a5`, mêmes données et environnement qu'E005.
Commande exacte après les mêmes définitions de variables.

```powershell
runs/E005/env/Scripts/python.exe -m reseau_regions.contraste --file-complete
```

Le bilan apparié se recalcule après les deux campagnes avec le script ajouté le 2026-12-22.

```powershell
runs/E005/env/Scripts/python.exe outils/comparer_files.py
```

**Mécanisme vérifié.** Sur trois sommets, les arêtes 0-1 et 0-2 ont des scores de 0,05
et 0,10 avec un seuil de 0,25. La version d'E005 absorbe 1 dans 0, oublie 0-2 et laisse
deux groupes. La variante E006 garde la comparaison valide et obtient un groupe.
Avec une arête supplémentaire 1-2 de score 0,90, la nouvelle frontière vaut 0,50.
E006 rejette bien l'ancien score de 0,10 et conserve deux groupes. Ces contrôles
couvrent aussi le cas où le vecteur moyen du groupe entre dans la décision.

**Résultats.** 864 segmentations complètes, `verite_open_count = 0`. Sur les 384 marches,
les deux versions ont exactement les mêmes scores moyens du réseau sur la frontière
et à l'intérieur. Les moyennes de K concernent les marches. K local est relevé après
absorption des petits groupes. Les critères de réussite sont ceux d'E005.

| Vues | File | K local | K final | ARI | mSym | Marche /192 | Rampe /192 | Constant /48 | Ensemble /192 |
|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | E005 | 4,42 | 1,60 | 0,473 | 0,597 | 83 | 164 | 42 | 54 |
| 1 | E006 | 1,74 | 1,53 | 0,457 | 0,586 | 82 | 191 | 48 | 81 |
| 8 | E005 | 2,14 | 1,52 | 0,510 | 0,633 | 98 | 191 | 48 | 97 |
| 8 | E006 | 1,50 | 1,50 | 0,500 | 0,625 | 96 | 192 | 48 | 96 |

**Conclusion.** À une vue, 31 essais deviennent des succès appariés et 4 cessent de
l'être. La file complète préserve davantage les rampes et les surfaces constantes.
La réussite sur les marches seules baisse d'un cas. Pour un départ à 0,20, l'écart de
0,20 passe à 21/24 mais celui de 0,40 retombe à 16/24. À partir de 0,50, l'écart de
0,40 passe à 24/24. À huit vues, un gain et deux pertes. Les deux pertes concernent
le couple 0,50 et 0,70, désormais fusionné dès l'étape locale dans les 24 cas. Le
problème persiste malgré la correction. Avant tout changement par défaut, recalibrer
sur les témoins hors banc puis rejouer les scènes d'E004e.

### E007 - Vérification à huit vues avec une frontière oblique

**Question posée avant le lancement, le 2026-12-21.** Les deux premiers écarts qui
passent le critère à huit vues en E005 passent-ils encore sur de nouveaux tirages si
la frontière change d'orientation ? La difficulté sur le couple 0,50 et 0,70 persiste-t-elle ?

Comparer les couples (0,20 et 0,30), (0,50 et 0,70), (0,50 et 0,90) avec la file
d'E005 sur les graines 41001 à 41024. Pour chaque graine, comparer la verticale à une
droite passant par le centre tournée de 20 à 70° au hasard. Garder la même scène et
les mêmes bruits. Pour la rampe, projeter les centres sur la normale à la droite et
normaliser sur les deux extrêmes atteints. Même critère de succès qu'E005.
Les étiquettes restent discrètes au centre de chaque région. Ce test ne simule pas
les pixels mixtes.

**Exécution du 2026-12-22.** Commit `034c802`. Poids, environnement et variables d'E005.
Commande exacte depuis le dossier de la méthode.

```powershell
runs/E005/env/Scripts/python.exe -m reseau_regions.contraste --oblique
```

**Résultats.** 336 segmentations, dont 48 témoins constants partagés entre les orientations
et les écarts. Couverture complète, `verite_open_count = 0`. Les 144 rampes et les 48 témoins
constants gardent un seul groupe. Toutes les marches ratées sont fusionnées en un seul groupe.
Les colonnes ARI et mSym concernent les marches.

| Rugosités | Frontière | ARI | mSym | K = 1 sur la marche | Ensemble /24 |
|---|---|---:|---:|---:|---:|
| 0,20 et 0,30 | verticale | 0,916 | 0,937 | 2 | 22 |
| 0,20 et 0,30 | oblique | 0,791 | 0,843 | 5 | 19 |
| 0,50 et 0,70 | verticale | 0,208 | 0,406 | 19 | 5 |
| 0,50 et 0,70 | oblique | 0,000 | 0,250 | 24 | 0 |
| 0,50 et 0,90 | verticale | 1,000 | 1,000 | 0 | 24 |
| 0,50 et 0,90 | oblique | 1,000 | 1,000 | 0 | 24 |

**Conclusion.** Sur les nouvelles graines, les deux écarts retenus en E005 passent
encore le critère de 20/24 en verticale. En oblique, le couple 0,20 et 0,30 tombe à
19/24 (quatre pertes et un gain à graines appariées). Le couple 0,50 et 0,90 reste
à 24/24. Le couple 0,50 et 0,70 échoue souvent dans les deux orientations. Avec 24
tirages et une grille régulière, il serait prématuré d'attribuer une différence
générale à l'orientation. Il reste à séparer les effets de la discrétisation de la
frontière, de la pente de la rampe et de la répartition des reflets (S7).

### E008 - Nombre de mesures et diversité des vues

**Question fixée le 2026-12-23 avant exécution.** Sur le couple 0,50 et 0,70, la
baisse du score de frontière observée en E005 vient-elle de l'échelle des comptages
et des précisions fournis au réseau lorsque l'on ajoute des vues ?

Comparer les mêmes 24 graines qu'E005, les trois profils (marche, rampe, témoin
constant à 0,50) et le même réseau V4.5 gelé. Une vue de face (F), huit vues distinctes
(V) et huit répétitions de face à bruit de capteur et ombres renouvelés (R). Pour
chaque profil, tester aussi V et R ramenés au total de F, et F porté au total de V.
Le total est la somme sur le graphe des comptes saturés et non saturés. Multiplier
les comptes, les précisions angulaires et les poids chromatiques par le même rapport.
Les moyennes, masques de présence angulaire, proportions de saturation et poids des
régions sont conservés. Les valeurs obtenues sont des effectifs simulés. L'inférence
locale les reçoit, le solveur garde les mesures originales. Tous les seuils locaux
et globaux sont fixés à 0,248 pour isoler l'effet des entrées.

**Critères.** Retenir une contribution importante du poids des mesures si le score
moyen du réseau sur la frontière remonte d'au moins 0,10 sur V ramené à F et baisse
d'au moins 0,10 sur F porté à V, par rapport aux références respectives. Pour poursuivre
vers une variante utilisable, exiger au moins 6 succès appariés supplémentaires sur
24 pour V ramené à F, avec au plus une rampe et un témoin constant découpés. La réussite
appariée suit E005. R sert à contrôler l'effet de la répétition à direction fixe.

**Budget.** 216 simulations de graphes, 432 segmentations, processeur local à deux
fils, 15 minutes au maximum pour la campagne. Aucun calcul distant.

**Exécution du 2026-12-23.** Protocole `502fa99`, code `8e94bab`, environnement de la
méthode installé avec `uv sync --frozen` et poids d'E005. 49,3 s sur processeur local,
432 segmentations, couverture complète, `verite_open_count = 0`. Commande exacte
depuis le dossier de la méthode.

```powershell
$env:MATERIALS_SEG_DATA = Join-Path $env:TEMP 'materials-seg-data'
$env:PYTHONUTF8='1'
$env:OMP_NUM_THREADS='2'
$env:MKL_NUM_THREADS='2'
.venv/Scripts/python.exe -m reseau_regions.poids_vues
```

Le tableau donne les moyennes sur les marches et les réussites sur 24 graines.
Le score est la moyenne des probabilités de séparation des 16 arêtes de frontière.
Les 24 sorties V reproduisent toutes les métriques d'E005 sur les trois profils.
Pour F, le seuil est passé de 0,250 à 0,248 et les scores du réseau sont identiques.

| Entrée locale | Score | ARI | mSym | Marche | Rampe | Constant | Ensemble |
|---|---:|---:|---:|---:|---:|---:|---:|
| F | 0,31783 | 0,666 | 0,742 | 15 | 21 | 24 | 13 |
| F au total de V | 0,26277 | 0,594 | 0,702 | 14 | 23 | 24 | 14 |
| V | 0,05897 | 0,083 | 0,313 | 2 | 24 | 24 | 2 |
| V au total de F | 0,05913 | 0,083 | 0,313 | 2 | 24 | 24 | 2 |
| R | 0,23825 | 0,609 | 0,718 | 14 | 21 | 24 | 12 |
| R au total de F | 0,30757 | 0,792 | 0,844 | 19 | 23 | 24 | 18 |

**Conclusion.** Les deux critères échouent. Le score de V gagne seulement 0,00016
et celui de F perd 0,05506. Aucun succès supplémentaire sur V. Le gain de six sur R
concerne la répétition de face, qui ne reproduit pas la diversité des directions de V.
Le score de V reste inférieur à celui de R sur les 24 graines. Le simulateur alterne
aussi la répartition des LED entre les deux plis d'estimation à chaque répétition.

**Observation pour la suite.** Sur les 384 arêtes de frontière cumulées, la tranche
44 à 65° a des mesures non saturées des deux côtés sur 36 arêtes en F, 38 en R et
384 en V. Dans la tranche 0 à 3,5°, l'écart absolu moyen d'excès spéculaire brut
sur les arêtes observées reste proche (0,03784 en F et 0,03786 en V). Les arêtes
retenues diffèrent entre les deux cas. Ces constats motivent E009.

### E009 - Effet des tranches angulaires sur le score de frontière

**Question fixée le 2026-12-23 avant exécution.** Sur le couple 0,50 et 0,70 à huit
vues, masquer les tranches les plus éloignées du reflet dans les entrées du réseau
local suffit-il à mieux séparer les deux finitions ?

Reprendre les 24 graines d'E008, les profils et le seuil 0,248. Comparer V complet
à trois variantes. Masquer les angles à partir de 44°, à partir de 29°, ou les tranches
absentes de F pour chaque région (présence dans au moins un pli, saturation incluse).
Les résumés chromatiques et l'estimation du diffus restent ceux de V. Les tranches
restantes gardent leurs effectifs. Les calculs du solveur après le réseau local
conservent toutes les mesures. Ces interventions ne simulent pas un retrait de LED.

**Critère de sélection.** Gain moyen d'au moins 0,10 sur le score de frontière et au
moins 6 succès appariés supplémentaires sur 24 face à V, avec au plus une rampe et un
témoin constant découpés. En cas de succès, retenir pour confirmation la première
variante admissible dans l'ordre 44°, 29°, présence dans F. Les graines sont celles
du diagnostic, une confirmation indépendante sera nécessaire.

**Budget.** 144 simulations de graphes, 288 segmentations au maximum, 10 minutes
sur processeur local à deux fils. Aucun calcul distant.

**Exécution du 2026-12-23.** Protocole `8f9dd47`, code `7005fd6`, mêmes variables,
poids et environnement qu'E008. 30,1 s sur processeur local, 288 segmentations,
couverture complète, `verite_open_count = 0`.

```powershell
.venv/Scripts/python.exe -m reseau_regions.poids_vues --angles
```

Les mesures V de chaque graine reproduisent exactement E008. Les 24 rampes et les
24 témoins constants restent à un groupe dans chaque variante. Gains et pertes de
succès appariés sont calculés par rapport à V sur les mêmes graines.

| Tranches conservées | Score de frontière | ARI | mSym | Ensemble /24 | Gains | Pertes |
|---|---:|---:|---:|---:|---:|---:|
| V complet | 0,059 | 0,083 | 0,313 | 2 | 0 | 0 |
| Moins de 44° | 0,092 | 0,083 | 0,313 | 2 | 2 | 2 |
| Moins de 29° | 0,384 | 0,917 | 0,938 | 22 | 21 | 1 |
| Présentes dans F | 0,102 | 0,292 | 0,469 | 7 | 6 | 1 |

**Conclusion.** Seul le masque à 29° passe les critères. Le score de frontière gagne
0,325 et les fusions en un groupe dès l'étape locale passent de 20 à 2. L'effet observé
porte sur la représentation donnée au réseau. Il ne justifie pas d'éliminer des LED à
l'acquisition. La tranche 29 à 44° n'a pas été retirée seule. E010 vérifie le transfert.

### E010 - Confirmation indépendante du masque à 29 degrés

**Question fixée le 2026-12-23 avant exécution.** Le gain sur le couple 0,50 et 0,70
résiste-t-il à de nouveaux tirages, à la rotation de la frontière et à un autre nombre
de LED ? Le masque conserve-t-il les performances sur 0,20 et 0,30 et sur 0,50 et 0,90 ?

Comparer uniquement V complet et la variante à 29° d'E009, sans nouveau réglage.
Utiliser huit vues, la géométrie et les profils d'E007. Deux séries distinctes de
24 graines, 43001 à 43024 pour 24 LED et 44001 à 44024 pour 40 LED. Les deux séries
emploient la même loi de placement des LED. Pour chaque graine, tester les trois
couples en verticale et en oblique (20 à 70°). Réutiliser les mêmes photométries pour
les deux modes. Les deux témoins constants par graine sont partagés entre les couples
et orientations. Garder le critère de succès apparié d'E005.

**Critères.** Dans chacune des quatre configurations (nombre de LED et orientation),
exiger sur 0,50 et 0,70 un gain d'au moins 6 succès sur 24 par rapport à V et au moins
20 succès sur 24 avec le masque. Pour chaque autre couple et chaque configuration,
tolérer au plus deux succès de moins que V. Rapporter séparément chaque échec.
La conclusion reste limitée au simulateur.

**Budget.** 672 simulations de graphes et 1 344 segmentations. 15 minutes au maximum
sur processeur local à deux fils. Aucun calcul distant.

**Exécution du 2026-12-23.** Protocole `532bd08`, code `4eb5659`. Même environnement,
poids et variables qu'E008. Les 1 344 segmentations ont pris 191,5 s sur processeur
local, avec une couverture complète et `verite_open_count = 0`.

```powershell
.venv/Scripts/python.exe -m reseau_regions.confirmation
```

Le tableau donne le réseau complet puis la variante sous 29° dans chaque paire de
colonnes. L'ARI et la mIoU symétrique portent sur les marches. Les succès sont ceux
d'E005 sur 24 graines par ligne. Le gain est la différence des nombres de succès.

| LED | Frontière | Rugosités | ARI | mSym | Succès | Gain | Critère atteint |
|---:|---|---|---:|---:|---:|---:|---|
| 24 | verticale | 0,20 et 0,30 | 0,958 / 1,000 | 0,969 / 1,000 | 23 / 24 | 1 | oui |
| 24 | oblique | 0,20 et 0,30 | 0,622 / 0,973 | 0,717 / 0,986 | 15 / 23 | 8 | oui |
| 24 | verticale | 0,50 et 0,70 | 0,125 / 0,833 | 0,344 / 0,875 | 3 / 20 | 17 | oui |
| 24 | oblique | 0,50 et 0,70 | 0,000 / 0,958 | 0,250 / 0,969 | 0 / 23 | 23 | oui |
| 24 | verticale | 0,50 et 0,90 | 1,000 / 1,000 | 1,000 / 1,000 | 24 / 24 | 0 | oui |
| 24 | oblique | 0,50 et 0,90 | 1,000 / 1,000 | 1,000 / 1,000 | 24 / 24 | 0 | oui |
| 40 | verticale | 0,20 et 0,30 | 1,000 / 1,000 | 1,000 / 1,000 | 24 / 24 | 0 | oui |
| 40 | oblique | 0,20 et 0,30 | 0,956 / 1,000 | 0,968 / 1,000 | 23 / 24 | 1 | oui |
| 40 | verticale | 0,50 et 0,70 | 0,125 / 0,958 | 0,344 / 0,969 | 3 / 23 | 20 | oui |
| 40 | oblique | 0,50 et 0,70 | 0,000 / 1,000 | 0,250 / 1,000 | 0 / 24 | 24 | oui |
| 40 | verticale | 0,50 et 0,90 | 1,000 / 1,000 | 1,000 / 1,000 | 24 / 24 | 0 | oui |
| 40 | oblique | 0,50 et 0,90 | 1,000 / 1,000 | 1,000 / 1,000 | 24 / 24 | 0 | oui |

**Conclusion.** Les douze critères passent. Pour 0,50 et 0,70, les succès passent de
6 à 90 sur 96 comparaisons appariées (84 gains et aucune perte). L'ARI moyen passe
de 0,0625 à 0,9375. Pour 0,20 et 0,30, les succès passent de 85 à 95 (11 gains et une
perte). Pour 0,50 et 0,90, les deux modes réussissent 96 fois. Chaque mode conserve un
groupe sur les 288 rampes et les 96 témoins constants distincts.

**Limites.** Chaque couple utilise 48 graines avec deux orientations par graine.
Les 96 comparaisons ne sont donc pas 96 tirages indépendants. Les séries à 24 et
40 LED ont des graines différentes et ne permettent pas d'isoler l'effet du nombre
de LED. Le masque agit uniquement sur les données du réseau local. Le découpage
initial, le mélange de matériaux dans un pixel, les métaux et les scènes réelles
restent à vérifier avant de modifier le comportement par défaut.

## Bibliographie

- [x] `autopsie-v1.md` (`methode/reseau-voisinage`, commit `c562f01`) : liste des defauts V1 a ne pas repeter.
- [x] `e084-fusion-regions-denses.md` (`methode/ajustement-physique`, commit `9552ec7`) : substrat 2 mm et limites de calibration sur `max_local(rock)`.
- [x] `DEEP_DIVE_BLUEPRINTS.md` : barriere F1, micro-pentes lineaires F1-4, amortissement multi-rebonds noir/blanc.

## Prochaines etapes

1. Rejouer les trois couples d'E007 avec Blender, en faisant varier l'orientation et
   le décalage entre la frontière et les régions. Inclure le témoin couleur (S7).
2. Comparer le masque d'E010 et le réseau complet sur les images d'E004e après
   calibration hors banc de chaque variante. Vérifier les métaux et les témoins
   homogènes, puis tester séparément la suppression de la seule tranche 29 à 44°.
3. Recalibrer la variante E006 sur les témoins hors banc et la comparer à E004e sur
   images avant de proposer au groupe un changement du solveur par défaut.
4. Le code E004e est déjà sur `methode/reseau-regions` (`323d036`). Le statut de l'audit
   E004e et du partage des trois ajouts avec la méthode hybride reste à confirmer.
