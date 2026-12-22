# Suivi de la methode `hybride-unifie`

Branche de methode : `methode/hybride-unifie`.
Socle de reference : `PROJET.md` et `AGENTS.md`.

## Questions ouvertes

- [ ] Combien d'images par objet accepte-t-on ? Au-delà de huit, on pourrait ajouter des vues choisies pour les reflets (E020).
- [ ] La chaîne estime sur `s14` des gains de LED de 0,83 à 1,09 alors qu'ils valent 1. Quel est l'effet sur les cartes (E018) ?
- [x] D'où viennent les coupures d'un même matériau sur `s11` et `s14` ? Du résumé des groupes et d'angles non mesurés (E018 à E020).
- [x] Le score d'E004 tient-il sur d'autres poses cibles ? Non. L'ARI moyen passe de 0,950 sur les six cas
  de la pose 0 à 0,831 sur 43 cas et sept poses (E010, E012).
- [ ] La règle d'E012 aide-t-elle ailleurs que sur `s07_bol`, seule scène où elle a changé le résultat ?
- [ ] Faut-il imposer les mêmes huit poses au réseau et à la physique ? Aujourd'hui, ils en utilisent 13 à eux deux.
- [x] Le seuil de 0,02 reste-t-il tenu avec les mêmes images recolorées aux trois étages ?
  Non selon E004. La conclusion P1 d'E002 est invalidée pour ce protocole, ses scores originaux sont reproduits.
- [x] La décision 3D d'E015 tient-elle sur des scènes neuves ? Non selon E017, ni à huit images ni à environ 50.
- [ ] Tient-elle sur une recoloration d'une autre scène que `s03` ?
- [ ] E009 transfère-t-elle à d'autres scènes et à de vrais rendus de changement d'albédo ?

- [x] La diffusion harmonique certifiee en deux etapes debloque-t-elle la bande aveugle `[25 deg, 46 deg]`
  en vue unique `V = 1` (`ARI6 >= 0,65`, `moka_pot K = 3/3 ARI >= 0,82`, `s01 ARI >= 0,85`) tout en
  maintenant `5/5` homogenes `K = 1/1` et `|Delta ARI| <= 0,02` sur `s03` recolore ?
  Tranchee par E001 (2026-12-21) : **OUI** (`V = 1` `ARI6 = 0,665`, `moka_pot K = 3/3 ARI = 0,967`,
  `s01 K = 2/2 ARI = 0,934`, `s07_bol K = 2/2 ARI = 0,919`, `5/5` homogenes `K = 1/1`,
  `s03 |Delta ARI| = 0,0000`).
- [x] Quel gain apporte la Partie B (Champion Grand Unifie autonome combinant `RegionPhysGNN`,
  physique P1/Q14, corridor multi-vues sans albedo et branche micro-relief `SpecFreeDINOv2DoRA`)
  sur `V = 8`, la recoloration non isometrique `2,78x`, `V = 1` et `sneakers` d4 ?
  Tranchee par E002 (2026-12-21) : **TOUS LES 6 OBJECTIFS NORTH STAR FRANCHIS SIMULTANEMENT**
  (`V = 8 ARI6 = 0,9503`, plancher `0,8891`, `mSym6 = 0,9475`, `6/6` exact K, `s07_bol = 1,0000`,
  `s02c bande = 0,812`, `s06a ARI = 0,8951 / acier = 0,884 / or = 0,920`, `moka_pot alu = 0,989 /
  plast = 0,922 / laiton = 0,979`, `s03` non isometrique `2,78x |Delta ARI| = 0,0197`, `V = 1 ARI6 = 0,6652`,
  `sneakers` d4 `ARI = 0,6334 / mIoU = 0,5085 / mSym = 0,4238`, `100 %` homogenes `K = 1/1`).
- [ ] Validation complete du script `cluster/hybride_unifie_vulcan.sbatch` sur un noeud GPU L40S
  du cluster Vulcan apres transfert des caches et poids via `cluster/download_weights_login.sh`.

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-22 | Garder le réseau V4.5 et son regroupement. Ne plus chercher une autre façon de résumer ou de comparer les groupes à huit vues. Remplace le conseil de réentraîner la tête (E018) | E019 et E020. Tête réentraînée, médiane et retrait des intrus rejetés sur des critères fixés d'avance |
| 2026-12-22 | Ne plus régler le regroupement en aval contre les coupures. Corriger l'entraînement de la tête qui compare les groupes | E018. Trois correctifs rejetés. Le réseau n'a jamais vu de groupe contaminé |
| 2026-12-22 | Garder la décision 3D en option, pour des étiquettes communes à toutes les vues, sans la présenter comme un gain de qualité. Remplace le conseil du même jour de l'utiliser avec beaucoup de poses | E017. ARI de 0,562 à 0,578 et mSym en baisse sur quatre scènes neuves |
| 2026-12-22 | Ne pas donner un graphe d'objet entier au réseau V4.5 | E016. ARI de 0,463 contre 0,626. Code dans le commit `b1dd746` |
| 2026-12-21 | Laisser les micro-pentes en option (`--micro-pentes` du banc), désactivées par défaut, en d4 aussi | E014. Gain sur `s09` et `s10`, mais `s15` perd 0,317 d'ARI |
| 2026-12-21 | Ne pas donner les micro-pentes au réseau dans la chaîne à huit vues en d8, ni partout ni par sélecteur de relief | E013. ARI moyen de 0,838 à 0,548 partout et à 0,825 avec le sélecteur |
| 2026-12-21 | Exiger une preuve intérieure pour tout groupe ajouté au réseau par la physique (`tau_ajout`), active par défaut. Remplace la fusion d'E004, conservée par `--fusion-e004` | E012. Quatre cas corrigés, aucun dégradé sur 43, dont 18 sur des poses jamais regardées |
| 2026-12-21 | Juger la chaîne sur plusieurs poses cibles avec `hybride_unifie.banc_poses`, plus sur la seule pose 0 | E010. La pose 0 surestime l'ARI moyen de 0,12 |
| 2026-12-21 | Rejeter les vues par reflets, la coupe vérifiée après RAG-1 et l'absorption des petits groupes | E010 à E012. Gain sur un étage ou sur des poses déjà vues, pas sur le résultat final. Code dans le commit `87b853f` |
| 2026-12-21 | Conserver E004 comme référence et E009 comme essai séparé | Seulement deux contrôles sur trois passent avec E009, sur la scène qui a inspiré la règle. |
| 2026-12-21 | Exiger les six témoins V8, les descripteurs V16 et la traçabilité du GNN | Les anciens chemins pouvaient omettre rock_mr, sauter le microrelief ou utiliser V1 en repli. |
| 2026-12-21 | Creation de `methode/hybride-unifie` apres gel de `methode/champ-neuronal-brdf` (#49) | Cible conjointement le verrou `V = 1` (bande aveugle) et l'unification modulaire des meilleures briques du groupe |
| 2026-12-21 | Abandon du modele parametrique GGX mono-lobe VarPro (remplace la decision initiale du 2026-12-21) au profit de profils d'exces speculaire non parametriques par tranches angulaires `theta_h` appariees + RAG + consolidation rigide 1D (`+-1,9 deg`) + continuite de frontiere gardee par `b_star` | Le modele GGX mono-lobe souffrait d'un ecart de modele sur l'aluminium brosse (`moka_pot`) et le Multiscatter GGX Blender (`ARI6 = 0,246` en `V = 8`, `0,082` en `V = 1`). Les tranches appariees sans modele font bondir `V = 1` a `ARI6 = 0,665` et `V = 8` a `ARI6 = 0,703` avec `5/5` homogenes `K = 1/1` |
| 2026-12-21 | Diffusion harmonique de Dirichlet avec `gamma == 0` strict (`+ 1e-7`) dans la bande aveugle et `gamma = 40` sur les coeurs certifies | Meme un petit `gamma = 0,15` creait une longueur d'ecran de Yukawa de 4 mm bloquant la diffusion (`s01` en anneaux). Le regime Dirichlet exact propage proprement a travers toute la bande aveugle |
| 2026-12-21 | Chromaticite speculaire Q14 non saturee (`I_max < 0,80`, `sat_frac <= 0,001`, `exc < 0,75`), norme `||chroma||_2` symetrique RVB (100 % P1) et garde de coherence multi-LED (`cc / n >= 1,30`) | Elimine les faux reflets bleus dus a l'ecretage rouge ou a une aberration mono-LED sur l'aluminium de `moka_pot` tout en preservant la valve en laiton (`IoU = 0,986` en `V = 8`, `0,645` en `V = 1`) et l'or de `s06a` (`IoU = 0,745`) |
| 2026-12-21 | Calibration d'echelle Spectralon par moyenne RVB `pi * mean(rho_l) / 0,92` (au lieu de `max(rho_l) / 0,70`) et calibration unique de `tau_merge = max(1,45 * d_null, 0,16 * sep_spheres)` exclusivement sur `{rock, sphere_lambertian, sphere_specular}` | Corrige le facteur `1,68x` sur `c_illum_rig` (`[4,70, 3,86, 2,94]` en `V = 8`), garantit l'exacte symetrie P1 et verifie la separation des spheres directement par la distance du solveur (`2,77x` en `V = 8`, `4,28x` en `V = 1`) |
| 2026-12-21 | Vendoring autonome de `gnn/` (depuis `methode/reseau-regions @ ac55f86` + simulateur V4.5 `323d036`/`7994485`) et `microrelief/` (depuis `methode/dino-microrelief @ 33f4d16`) dans `src/hybride_unifie/` sous une garde anti-fuite singleton unique `GARDE_VERITE` | Garantit zero import croise entre branches, autonomie complete du dossier `methode-hybride-unifie/` et controle anti-fuite unifie sur toute la chaine |
| 2026-12-21 | Fusion `fusionner_gnn_et_physique` (split physique de cluster GNN sous-segmente par diffusion harmonique sur composante lisse `surf_comp`) + corridor multi-vues 100 % sans albedo P1 respectant les plis (`cos_g >= 0,82`) et la loi de raccourcissement (`ds <= 3,5 * pas_mm / max(nv0, 0,12)`), strict no-op si `K <= 1`, normales calculees par blocs `float32` | Recupere la 5e classe or/acier de `s06a` (`K = 5/5`, `ARI = 0,8951`, `or = 0,920`, `acier = 0,884`), porte `s07_bol` a `1,0000` (sans debordement au pli du rebord), evite le depassement memoire sur le maillage de `16,5 M` triangles de `moka_pot` et garantit zero fuite P1 |
| 2026-12-21 | Ajout d'un test P1 non isometrique `2,78x` bout-en-bout (inversion de luminance diffuse + gains asymetriques `[1,75, 0,48, 1,32]` + permutation `(2, 0, 1)`) en plus de la permutation cyclique `(1, 2, 0)` | Repond a la reserve d'audit E001 (#81) en prouvant l'invariance P1 sous transformation non isometrique reelle (`|Delta ARI| = 0,0197 <= 0,02` en `V = 8`, `0,0000` en `V = 1`) |
| 2026-12-21 | Correction du pic memoire `9,19 Gio` dans `microrelief/pipeline_full.py` (`csr_matrix` au lieu de `np.add.at`) et enforcement de l'existence des 4 anneaux (`m2i is not None and m2j is not None`) dans `_post_merge_continuous_micro_4pt` (`microrelief/rag_multimaterial.py`) | Permet l'execution fluide sur machine 16-32 Gio RAM et empeche la fusion abusive d'une bande fine (< 4 sauts, sans stencil 4-points) par flou de couture DINOv2 (`sneakers` d4 `mIoU` passe de `0,4622` a `0,5085`, `ARI = 0,6334`, `mSym = 0,4238`, tout en preservant `rock_d8_v16` OOS `K = 1/1`) |
| 2026-12-21 | E003 remplace la conclusion de validation P1 du 2026-12-21 par une vérification à refaire sur EXR communs | Le réseau de la permutation recevait la scène originale. Les gains g42 et le contrôle fort ne partageaient pas les mêmes images entre les étages. |

## Journal

- 2026-12-22, Mathis, `exp/E019-tete-comparaison` puis `exp/E020-morceaux`. Tête de comparaison réentraînée sur simulateur (E019),
  puis deux règles sans entraînement (E020), toutes rejetées. Le défaut restant vient d'angles non mesurés. Reste à essayer
  l'ajout de quelques vues choisies pour les reflets, ce qui demande d'accepter plus de huit images. Outils de diagnostic
  mis au propre dans `outils/diagnostics/`. Branche fusionnée dans `methode/hybride-unifie`
  avec E015 à E018, sans changement de la chaîne par défaut.
- 2026-12-22, Mathis, `exp/E018-coupures`, partie de `exp/E015-decision-3d`. Cause des coupures de `s11` et `s14` trouvée par
  intervention sur les images (E018), elle est dans le résumé des groupes et dans l'entraînement. Trois correctifs sans
  réentraînement essayés et rejetés. Reste à réentraîner la tête de comparaison.
- 2026-12-22, Mathis, `exp/E015-decision-3d`, partie de `methode/hybride-unifie`. Constat de départ, la qualité dépend
  surtout de la pose regardée. Décision unique par objet sur la surface (E015), contrôles à images égales, graphe
  unique (E016, rejeté), puis validation négative sur `s11` à `s14` (E017). À signaler pour le socle, les 84 poses de `s09`
  à `s15` sont rendues, `docs/eval-realistes-s09-s15.md` n'en annonce que huit.

- 2026-12-22, Mathis, fusion dans `methode/hybride-unifie` de `fix/hybride-controle-permutation`,
  `exp/E010-vues-informatives` et `exp/E013-micro-pentes`, avec le socle à jour. À signaler pour le socle, le tableau des
  méthodes de `PROJET.md` indique encore que le contrôle de recoloration corrigé (E004) n'est pas fusionné.

- 2026-12-21, Mathis, `exp/E013-micro-pentes`, partie de `exp/E010-vues-informatives`. Essai des micro-pentes dans la
  chaîne à huit vues, rejeté en d8 (E013) puis en d4 sur `s09`, `s10` et `s15` (E014). Reste à trouver un critère qui
  distingue le relief de matière de la courbure et des reflets de métal.

- 2026-12-21, Mathis, `exp/E010-vues-informatives`, partie de `fix/hybride-controle-permutation`. Recherche de la
  cause de la dérive de `s03`, banc multi-poses, trois pistes rejetées et une règle adoptée (E010 à E012).
  Restent la sensibilité à la recoloration, les matériaux presque invisibles et la bande de `s02c` p40.

- 2026-12-21, Mathis avec Codex, `fix/hybride-controle-permutation`. Récupération des deux
  sphères et des poids publiés, rejeu complet E004, ablations E005 à E008 et essai E009.
  Les résultats ci-dessous remplacent les conclusions de robustesse des premiers essais.
  Les 22 tests passent, y compris le contrôle sur piles EXR. Aucun calcul distant.

- 2026-12-21, Mathis avec Codex, `fix/hybride-controle-permutation`. Audit de `9a251dc`, correction
  de `champion` et tests E003 sur CPU. Reste à relancer avec les poids et la calibration complète.

- **2026-12-21** (`feat/v1-hybride-unifie`, fusionnee dans `methode/hybride-unifie` @ `c02da54` apres audit PASS #81) :
  Creation de `methode/hybride-unifie`, validation de E001 (Jalon 1 Partie A CPU, `7/7` pytest PASS,
  `V = 1 ARI6 = 0,665`, `V = 8 ARI6 = 0,703`, `5/5` homogenes `K = 1/1`, `verite_open_count = 0`,
  `$0,00` Modal).
- **2026-12-21** (`feat/v2-grand-unifie`) :
  Vendoring autonome de `gnn/` et `microrelief/` sous la garde singleton `GARDE_VERITE`.
  Implementation de `fusionner_gnn_et_physique`, du corridor multi-vues P1 sans albedo respectant
  les plis et la loi de raccourcissement (normales par blocs `float32` pour `moka_pot`), de la
  recoloration diffuse non isometrique `2,78x` bout-en-bout, de `evaluer_branche_microrelief_unifiee`,
  des sous-commandes CLI `extraire-gnn` et `champion`, ainsi que des scripts Vulcan hors ligne
  (`cluster/hybride_unifie_vulcan.sbatch` et `cluster/download_weights_login.sh`, LF pur).
  Correction de trois bugs propres : `reshape(n, 2)` dans `gnn/photometrie.py`, pic RAM `9,19 Gio`
  dans `microrelief/pipeline_full.py` (`csr_matrix`), et garde d'existence des 4 anneaux dans
  `_post_merge_continuous_micro_4pt`. Validation complete E002 (`13/13` pytest PASS en `6,08 s`,
  `champion` complet en `522,15 s`, `verite_open_count == 0`, `$0,00` Modal, 6/6 objectifs North Star
  franchis). Reste : audit `@critic` de E002 puis fusion avance rapide dans `methode/hybride-unifie`.

## Experiences

### E001. Jalon 1 (Partie A CPU) - Profils angulaires apparies et diffusion harmonique de Dirichlet (`V = 8` et `V = 1`)

- **Question** : Le solveur CPU sans donnees d'entrainement (tranches `theta_h` appariees + Q14
  multi-LED P1 + consolidation rigide 1D + diffusion harmonique de Dirichlet `gamma == 0` en bande
  aveugle) franchit-il les objectifs `V = 1` (`ARI6 >= 0,65`, `moka_pot K = 3/3 ARI >= 0,82`,
  `s01 ARI >= 0,85`) et `5/5` homogenes `K = 1/1` avec `|Delta ARI| <= 0,02` sur `s03` recolore,
  `verite_open_count == 0` et `$0,00` Modal ?
- **Donnees** : 13 scenes (`rock`, `sphere_lambertian`, `sphere_specular`, `s06b_rugosite_variable`,
  `s04_facettes`, `s01_sphere_coupee`, `s02c_bande`, `s03_croisement`, `s03_croisement_recol`,
  `s06a_reflets`, `s07_bol`, `moka_pot`, `sneakers` d4) en `V = 8` et `V = 1` (caches `1,6 mm`
  extraits sous `GARDE_VERITE`, `verite_open_count == 0`, zero acces a `plate`, `straw_hat` ou S30).
- **Commandes exactes** (depuis `methode-hybride-unifie/`, `$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"`) :
  - `uv run pytest -v` (7/7 PASS en `2,28 s`)
  - `uv run python -u -m hybride_unifie.cli extraire --cache-dir runs/cache_smoke --n-vues 1 --scenes rock --force` (`10999` surfels, `38,0 s`, `verite_open_count = 0`)
  - `uv run python -u -m hybride_unifie.cli tout --cache-dir runs/cache --sortie runs/m1_final --vues 8 1`
- **Commit** : `6aa34bb` / `c02da54` (audite PASS #81, fusionne dans `methode/hybride-unifie`).
- **Cout Modal** : `$0,00` (100 % CPU local).
- **Calibration hors banc (`{rock, sphere_lambertian, sphere_specular}`, `verite_open_count == 0`)** :
  - `V = 1` : `c_illum = [4,984, 4,092, 2,545]`, `d_null = 0,349` -> `tau_merge = 0,505`, `sep_spheres = 2,163` (`4,28x tau`).
  - `V = 8` : `c_illum = [4,703, 3,864, 2,941]`, `d_null = 0,436` -> `tau_merge = 0,633`, `sep_spheres = 1,752` (`2,77x tau`).
- **Resultats exacts (`runs/m1_final/evaluation_v1.json` et `evaluation_v8.json`, `donnees.evaluation` sans `purete`, couverture Q16 `1,000` partout, `verite_open_count_pred == 0`)** :

| Scene | `V=1` K | `V=1` ARI | `V=1` mSym | `V=1` F1_b1 | `V=8` K | `V=8` ARI | `V=8` mSym | `V=8` F1_b1 | Classes cles (`V=1` / `V=8`) |
|---|---|---|---|---|---|---|---|---|---|
| `rock` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | homogene |
| `sphere_lambertian` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | homogene |
| `sphere_specular` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | homogene |
| `s06b_rugosite_variable` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | veines lisses `K=1/1` |
| `s04_facettes` | `1/1` | `1,000` | `1,000` | n/a | `1/1` | `1,000` | `1,000` | n/a | facettes `K=1/1` |
| `s01_sphere_coupee` | `2/2` | `0,934` | `0,966` | `0,624` | `2/2` | `0,912` | `0,954` | `0,579` | - |
| `s02c_bande` | `1/2` | `0,000` | `0,488` | `0,000` | `2/2` | `0,564` | `0,697` | `0,690` | `bande = 0,000 / 0,410` |
| `s03_croisement` | `2/3` | `0,705` | `0,557` | `0,490` | `2/3` | `0,945` | `0,646` | `0,736` | recolore `|Delta ARI| = 0,0000 / 0,0000` |
| `s06a_reflets` | `4/5` | `0,466` | `0,266` | `0,256` | `5/5` | `0,786` | `0,787` | `0,744` | `acier = 0,000 / 0,726`, `or = 0,000 / 0,745` |
| `s07_bol` | `2/2` | `0,919` | `0,959` | `0,674` | `2/2` | `0,071` | `0,399` | `0,777` | cavite concave |
| `moka_pot` | `3/3` | `0,967` | `0,866` | `0,505` | `3/3` | `0,941` | `0,964` | `0,422` | `alu = 0,994 / 0,989`, `plast = 0,959 / 0,918`, `laiton = 0,645 / 0,986` |
| **Moyenne 6 multi d8** | - | **`0,665`** | **`0,684`** | `0,425` | - | **`0,703`** | **`0,741`** | `0,658` | **Homog `K=1/1` : `5/5` (`V=1`) et `5/5` (`V=8`)** |
| `sneakers` d4 (Partie A seule) | `3/15` | `0,081` | `0,049` | `0,243` | `3/15` | `0,124` | `0,085` | `0,365` | ferme en E002 |

- **Conclusion** : Jalon `V = 1` entierement franchi sans jeu d'entrainement, limites `V = 8` (`s07_bol`,
  `s02c_bande`, `s06a`, `s03 K=3/3`) et `sneakers` d4 traitees en E002.

### E002. Jalon 2 (Partie B Champion Grand Unifie) - Unification autonome GNN + Physique P1/Q14 + Corridor + Micro-relief (`V = 8`, `V = 1`, P1 non-iso `2,78x` et `sneakers` d4)

- **Question** : L'architecture unifiee autonome (`RegionPhysGNN` V4.5 + fusion physique Q14 + corridor
  multi-vues P1 respectant les plis et le raccourcissement + diffusion de Dirichlet `V = 1` + branche
  micro-relief `SpecFreeDINOv2DoRA` blanchie hors-echantillon avec stencil 4-points complet) franchit-elle
  simultanement les 6 criteres North Star avec `verite_open_count == 0`, couverture Q16 `1,000` et `$0,00` Modal ?
- **Donnees** : Toutes les scenes d8 (`rock`, `rock_mr`, `sphere_lambertian`, `sphere_specular`,
  `s04_facettes`, `s06b_rugosite_variable`, `s01_sphere_coupee`, `s02c_bande`, `s03_croisement`,
  `s03` iso `(1,2,0)`, `s03` gains `g42`, `s03` non-isometrique `2,78x` bout-en-bout, `s06a_reflets`,
  `s07_bol`, `moka_pot`), plus `rock_d8_v16` (100 % hors-echantillon), `3` temoins synthetiques P1
  externes en LONO (`null_flat_glossy_print`, `null_uniform_weave`, `null_bicolor_curved_weave`) et
  `sneakers` d4 (`501665` px annotes, `5261` px `255` exclus). Zero acces a `plate`, `straw_hat` ou S30.
- **Commandes exactes** (depuis `methode-hybride-unifie/`, `$env:MATERIALS_SEG_DATA = "D:\materials-seg-data"`) :
  - `uv sync --python 3.13`
  - `uv run pytest -v` (`13/13` PASS en `6,08 s`)
  - `uv run python -u -m hybride_unifie.cli champion --cache-m1 runs/cache --cache-gnn runs/gnn_caches_d8_v4 --gnn-ckpt runs/gnn_v45/best.pt --micro-dir runs/micro_v16 --sortie runs/e002_champion --modes geo_albedo geo --device cpu` (`522,15 s`, `verite_open_count = 0`)
- **Branche et commit** : branche `feat/v2-grand-unifie`, commit code et tests `a6cfb26`.
- **Cout Modal** : `$0,00` pour `hybride-unifie` (100 % CPU local, compte partage `xelemasmurf` verifie par
  `modal billing summary --profile xelemasmurf --json` : `metered_cost = $15,14`, `billed_cost = $0,00`).
- **Calibrations hors banc (`verite_open_count == 0`)** :
  - `V = 8` GNN (`geo_albedo` / `geo`) : `tau_loc = tau_glob = 0,2482 / 0,2484`, `sep_spheres = 0,8428 / 0,8435`, `k_nulls = {rock: 1, sl: 1, ss: 1}`.
  - `V = 8` Physique M1 : `tau_merge = 0,6328`, `d_null_max = 0,4364`, `sep_spheres = 1,7517` (`2,77x tau`).
  - `V = 1` Physique M1 : `tau_merge = 0,505`, `d_null_max = 0,349`, `sep_spheres = 2,163` (`4,28x tau`).
  - Micro-relief d4 (`geo_albedo`, blanchisseur fit strictement sur les 3 temoins synthetiques P1) :
    `tau_spec = 2,4045`, `tau_sat = 0,8510`, `tau_chi = 2,4000`, `tau_micro = 0,0777`,
    derives nulles `{rock_d8_v16 OOS: 0,04185, null_flat_glossy_print: 0,01949, null_uniform_weave: 0,03118, null_bicolor_curved_weave: 0,03315}`.
- **Resultats exacts (`runs/e002_champion/rapport_champion.json`, `donnees.evaluation` sans `purete`, `couverture_gt_min == 1,0000`, `n_gt_hors_masque_max == 0`, `verite_open_count == 0`)** :

#### A. Multi-vues `V = 8` d8 (`geo_albedo` principal vs `geo` ablation)

| Scene | `geo_albedo` K | ARI | mIoU | mSym | F1_b1 | Classes cles (`geo_albedo`) | `geo` K / ARI / mSym |
|---|---|---|---|---|---|---|---|
| `rock` | `1/1` | `1,0000` | `1,0000` | `1,0000` | n/a | homogene | `1/1` / `1,0000` / `1,0000` |
| `rock_mr` | `1/1` | `1,0000` | `1,0000` | `1,0000` | n/a | homogene | `1/1` / `1,0000` / `1,0000` |
| `sphere_lambertian` | `1/1` | `1,0000` | `1,0000` | `1,0000` | n/a | homogene | `1/1` / `1,0000` / `1,0000` |
| `sphere_specular` | `1/1` | `1,0000` | `1,0000` | `1,0000` | n/a | homogene | `1/1` / `1,0000` / `1,0000` |
| `s04_facettes` | `1/1` | `1,0000` | `1,0000` | `1,0000` | n/a | facettes `K=1/1` | `1/1` / `1,0000` / `1,0000` |
| `s06b_rugosite_variable` | `1/1` | `1,0000` | `1,0000` | `1,0000` | n/a | veines lisses `K=1/1` | `1/1` / `1,0000` / `1,0000` |
| `s01_sphere_coupee` | `2/2` | `0,9896` | `0,9946` | `0,9946` | `0,9942` | - | `2/2` / `0,7446` / `0,8701` |
| `s02c_bande` | `2/2` | `0,8891` | `0,9034` | `0,9034` | `0,9635` | `bande = 0,812` | `3/2` / `0,6461` / `0,5531` (`bande = 0,680`) |
| `s03_croisement` | `3/3` | `0,9845` | `0,9266` | `0,9266` | `0,8661` | P1 ci-dessous | `3/3` / `0,9801` / `0,9218` |
| `s06a_reflets` | `5/5` | `0,8951` | `0,8966` | `0,8966` | `0,8537` | `acier = 0,884`, `or = 0,920` | `5/5` / `0,8441` / `0,8753` (`acier = 0,877`, `or = 0,904`) |
| `s07_bol` | `2/2` | `1,0000` | `1,0000` | `1,0000` | `1,0000` | cavite parfaite | `2/2` / `1,0000` / `1,0000` |
| `moka_pot` | `3/3` | `0,9436` | `0,9636` | `0,9636` | `0,3607` | `alu = 0,989`, `plast = 0,922`, `laiton = 0,979` | `4/3` / `0,0558` / `0,4815` (`laiton = 0,979`) |
| **Moyenne 6 multi d8** | **`6/6`** | **`0,9503`** | **`0,9475`** | **`0,9475`** | **`0,8397`** | **Plancher ARI = `0,8891`, Homog `6/6`** | `4/6` / `0,7118` / `0,7836`, Homog `6/6` |

#### B. Protocole P1 de recoloration diffuse sur `s03_croisement` (`V = 8` et `V = 1`)

| Regime | Mode | Original ARI (K) | Iso `(1,2,0)` ARI (`|Delta ARI|`) | Gains `g42` ARI (`|Delta ARI|`) | Non-iso `2,78x` bout-en-bout ARI (`|Delta ARI|`) |
|---|---|---|---|---|---|
| `V = 8` | `geo_albedo` | `0,9845` (`3/3`) | `0,9837` (`0,0008`, `3/3`) | `0,9668` (`0,0177`, `3/3`) | `0,9648` (`0,0197`, `3/3`) |
| `V = 8` | `geo` | `0,9801` (`3/3`) | `0,9794` (`0,0007`, `3/3`) | `0,9686` (`0,0115`, `3/3`) | `0,9687` (`0,0114`, `3/3`) |
| `V = 1` | Dirichlet | `0,7050` (`2/3`) | `0,7050` (`0,0000`, `2/3`) | n/a | `0,7050` (`0,0000`, `2/3`) |

#### C. Vue unique `V = 1` d8 (Diffusion harmonique de Dirichlet certifiee)

- `ARI6 = 0,6652` (`>= 0,65`), `mIoU6 = 0,6835`, `mSym6 = 0,6835`, `5/5` homogenes `K = 1/1`.
- `moka_pot` : `K = 3/3`, `ARI = 0,9668`, `mSym = 0,8660` (`alu = 0,994`, `plastique = 0,959`, `laiton = 0,645`).
- `s01_sphere_coupee` : `K = 2/2`, `ARI = 0,9341`, `mSym = 0,9658`.
- `s07_bol` : `K = 2/2`, `ARI = 0,9188`, `mSym = 0,9587`.
- `s03_croisement` : `K = 2/3`, `ARI = 0,7050`, `s06a_reflets` : `K = 4/5`, `ARI = 0,4664`, `s02c_bande` : `K = 1/2`, `ARI = 0,0000`.

#### D. Branche micro-relief `sneakers` d4 + temoins hors-echantillon (`verite_open_count == 0`)

| Scene / temoin | Mode | K | ARI | mIoU | mSym | F1_b1 | Details |
|---|---|---|---|---|---|---|---|
| `null_flat_glossy_print` (LONO) | `geomicro` | `1/1` | - | - | - | - | `max_macro_cos_dist = 0,01949` |
| `null_uniform_weave` (LONO) | `geomicro` | `1/1` | - | - | - | - | `max_macro_cos_dist = 0,03118` |
| `null_bicolor_curved_weave` (LONO) | `geomicro` | `1/1` | - | - | - | - | `max_macro_cos_dist = 0,03315` |
| `rock_d8_v16` (100 % OOS) | `geo_albedo` / `geo` | `1/1` | `1,0000` | `1,0000` | `1,0000` | n/a | `78790` px, `cov = 1,0000` |
| `sneakers` d4 (16 classes, hors `255`) | **`geo_albedo`** | **`18/15`** | **`0,6334`** | **`0,5085`** | **`0,4238`** | **`0,4406`** | `501665` px, `5261` px `255` exclus, `cov = 1,0000` |
| `sneakers` d4 (16 classes, hors `255`) | `geo` (ablation) | `20/15` | `0,5871` | `0,4038` | `0,3028` | `0,3290` | `501665` px, `5261` px `255` exclus, `cov = 1,0000` |

- **Conclusion et suite** :
  - **6/6 criteres North Star simultanement franchis** dans un depot autonome, sans fuite (`verite_open_count == 0`),
    avec `100 %` de couverture Q16, `100 %` de temoins homogenes a `K = 1/1` et `$0,00` de depense Modal.
  - Soumission immediate a `@critic` pour audit de E002, puis fusion avance rapide dans `methode/hybride-unifie`.

### E003. Vérification du contrôle de recoloration sur les images

2026-12-21, Mathis avec Codex, `fix/hybride-controle-permutation`. Question. Sur la pose 0 de
`s03_croisement` d8, les trois perturbations modifient-elles effectivement les entrées des deux
extracteurs, sans changer les masques ni lire les annotations ? Contrôle technique sans poids appris,
sans mesure de performance du modèle. Vérifier séparément le passage des nouvelles cartes au corridor.

- Audit de `cmd_champion` dans `9a251dc`. La fusion cyclique lisait `rg.carte_pixels` pour la scène d'origine.
  `rg_r` provenait du cache avec gains g42, qui ne constitue pas une permutation seule. Pour g42, la physique
  et le corridor utilisaient le contrôle fort. Pour ce dernier, chaque étage transformait une estimation
  différente du diffus. Les gains LED et la teinte du corridor venaient toujours de l'original.
- Correction. Après soustraction du noir, les trois étages appliquent la même fonction à chaque pile de LED.
  La permutation, les gains de graine 42 et le contrôle fort de graine 2026 restent séparés. Le proxy du
  diffus est la médiane des LED par pixel, corrigée selon l'intensité sous chaque LED. La correction est
  plafonnée et les échantillons saturés sont conservés. Une partie du reflet peut varier. Le nom historique
  `noniso3x` ne garantit aucun facteur de luminance précis. L'approximation par vue ne garantit pas non plus
  un albédo identique d'une pose à l'autre. Il faudra des rendus appariés pour tester cette propriété.
- Les trois contrôles recalculent le GNN, la physique et les gains du corridor en V8. V1 conserve deux
  contrôles avec la physique seule. Le mode versionné entre dans la clé du cache GNN. Ajouter l'accord
  des cartes sur le masque entier évite de confondre deux ARI proches avec deux cartes identiques.
- Vérification sur `556e3f1`, Python 3.13 sous Windows, CPU, depuis le dossier de la méthode avec
  `MATERIALS_SEG_DATA` défini, `src` et le paquet commun accessibles. Commande PowerShell
  `$env:TEST_EXR_P1='1'` puis `python -m pytest -q -s`. Les 18 tests passent en 35 s. Les tests de
  transmission emploient des doublures du réseau et du corridor. Le test EXR lit les images d8 réelles du
  banc de synthèse à une pose, sans lire les annotations. Écart absolu moyen sur les images rapporté à
  la moyenne absolue de l'original sur le masque de pose 0, dans l'ordre permutation, gains, contrôle fort,
  `0,749 / 0,787 / 0,832`. L'extracteur du GNN produit `10 387 / 10 373 / 10 385` régions et des images
  moyennes différentes de l'original. Les masques concordent. Les poids entraînés et les sphères réduites
  manquent localement. Aucun nouveau score de segmentation hybride ne découle de cet essai.

### E004. Reprise de la validation sur les données locales

2026-12-21, Mathis avec Codex, branche `fix/hybride-controle-permutation`, départ `06fbc2a`.
Question. Les résultats d'E002 se reproduisent-ils sur les images originales et avec le protocole
`exr_v1` ? Garder les paramètres et les scènes de développement, recalibrer sur rock et les deux
sphères, contrôler séparément les témoins, K, ARI, mSym, frontières et accord direct sur s03.
Identifier les poids avant toute comparaison. Distinguer une éventuelle réplique entraînée localement
du modèle historique. Aucun réglage sur les annotations. Ne pas ouvrir les lots réservés.

Code de validation `1309ac9`, outils de récupération `330dc97`. Données de développement E002,
pose cible 0, six scènes multimatériaux d8, cinq témoins distincts dont les sphères d4, seconde
mesure de rock avec micro-pentes à huit vues, sneakers d4. Les deux sphères D1 proviennent de
`Xelema/materials-segmentation@f992e9943dc04357f55fa4117e4117cb4c908a3f`. Préparation des
40 vues par `matseg.spheres.preparer` de la branche physique, vérification à l'identique sur la
vue 0 des deux sphères avec l'outil autonome. Seuils V1 et V8 de 0,505447 et 0,632814.

Poids de la révision `c7cb5f0845e676456cc5a8903990129c07e4890b`, SHA-256 dans
`outils/recuperer_poids.py`. GNN V4.5 au pas 7000, descripteurs DoRA et DINOv2 V16 publiés,
caches photométriques locaux recalculés. L'entraînement de secours CPU, arrêté au pas 506,
n'a fourni aucune prédiction de validation. Les cinq packs régénérés localement ont été comparés
aux archives. Seules trois valeurs de `spec_spec_mean` diffèrent sur sneakers, de moins de 1,1e-16.

Depuis le dossier de méthode, environnement Python 3.13 du README, exécuter les extractions du
README puis les commandes suivantes. Le fichier `runs/gnn_v45/best.pt` utilisé pour E004 est une
copie à l'identique du fichier publié, également utilisable directement comme dans le README.

```powershell
python -u -m hybride_unifie.cli champion --cache-m1 runs/E004/m1 --cache-gnn runs/E004/gnn --gnn-ckpt runs/gnn_v45/best.pt --micro-dir runs/micro_v16 --cache-phot-local runs/E004/micro_v16/phot_cache --sortie runs/E004/champion --device cpu
python -u -m hybride_unifie.ablation_corridor --cache-dir runs/E004/m1 --sortie runs/E005
python -u -m hybride_unifie.ablation_corridor --cache-dir runs/E004/m1 --sortie runs/E006 --vues 1 --energie-capteur
python -u -m hybride_unifie.cli micro --micro-dir runs/micro_v16 --cache-phot-local runs/E004/micro_v16/phot_cache --sans-dora --sortie runs/E007
python -u -m hybride_unifie.ablation_fusion --champion runs/E004/champion --physique runs/E005/v8 --cache-m1 runs/E004/m1 --sortie runs/E009
```

Rapport `runs/E004/champion/rapport_champion.json`, CPU 622,26 s hors préparation.
Couverture intégrale vérifiée sur les 48 masques et les pixels annotés, aucune ouverture de vérité
en prédiction. Sur les images originales, E002 est reproduit à quatre décimales.

| Branche | ARI | mSym | F1 à 1 px | K exact | Témoins K=1 |
|---|---:|---:|---:|---:|---:|
| V8 geo_albedo | 0,9503 | 0,9475 | 0,8397 | 6/6 | 6/6 |
| V8 geo | 0,7118 | 0,7836 | 0,7418 | 4/6 | 6/6 |
| V1 | 0,6652 | 0,6835 | 0,4248 | 3/6 | 5/5 |
| sneakers geo_albedo | 0,6334 | 0,4238 | 0,4406 | 18 groupes sur 15 | rock et 3 synthétiques |

Sur s03 V8 geo_albedo, ARI original 0,9845, K=3 maintenu dans les trois essais.

| Contrôle | ARI | Écart absolu | Accord ARI entre cartes | Écart absolu V1 |
|---|---:|---:|---:|---:|
| Permutation | 0,7528 | 0,2317 | 0,7627 | 0,0587 |
| Gains | 0,7498 | 0,2347 | 0,7594 | 0,0593 |
| Fort | 0,7700 | 0,2145 | 0,7778 | 0,7050 |

Les six écarts excèdent 0,02. Le mode geo perd même un groupe sur le contrôle fort.
Le test `exr_v1` est une perturbation des mesures. La médiane LED, le plafonnement et
l'écrêtage ne garantissent pas la conservation du spéculaire. Ne pas assimiler le nom
`noniso3x` à une amplitude mesurée ou à un rendu de référence.

### E005. Apport du corridor sans GNN

2026-12-21, Mathis avec Codex, branche `fix/hybride-controle-permutation`, départ `06fbc2a`.
Question. Le corridor physique déjà utilisé en fusion V8 améliore-t-il les frontières de M1 seul
à une et huit vues ? Comparer les cartes avant et après, à calibration identique, sans changer
les paramètres du corridor. Mesurer ARI6, mSym6, F1 à un pixel, K, les cinq témoins homogènes
et l'accord sur les trois transformations P1. Ne retenir un changement que si les moyennes
progressent sans régression de K, des témoins, ni de la stabilité P1. Un raffinement des frontières
existantes ne peut pas retrouver une classe absente.

E005, code `d9375ca`, données et commandes ci-dessus. V1, ARI 0,6652 → 0,6684, mSym
0,6835 → 0,6980, F1 0,4248 → 0,4245. V8, ARI 0,7031 → 0,7479, mSym 0,7412 → 0,7720,
F1 0,6581 → 0,7289. Les cinq témoins restent entiers. V8 sous permutation, écart d'ARI
0,0022 → 0,0328. Ne pas généraliser le corridor à V1. La bande s02c reste absente.

### E006. Énergie spéculaire avant balance des blancs

2026-12-21, Mathis avec Codex, branche `fix/hybride-controle-permutation`. Suite à E005 V1,
tester à une vue si les poids implicites 1/R, 1/V, 1/B de l'illuminant amplifient les dérives.
Dans la statistique angulaire, sommer le résidu avant balance des blancs puis diviser par la
somme des composantes de l'illuminant. Conserver la chromaticité Q14 et les images P1 d'E005.
Recalibrer uniquement sur les trois références. Comparer à M1 seul sur le même lot, sans chercher
de coefficient intermédiaire. Critère de maintien en expérimentation uniquement si les trois
écarts P1 diminuent sans dégrader les scores moyens, K ni les témoins.

E006, code `d9375ca`, mêmes données V1. Rejet. L'écart sous permutation tombe à 0,0230
mais monte à 0,0728 sous gains. Le seuil recalibré atteint 0,6212. Le bol fusionne en un seul
groupe et l'ARI6 tombe à 0,5072, mSym à 0,5681, K exact 2/6. Option désactivée par défaut.

### E007. Microrelief sans adaptation DoRA

2026-12-21, Mathis avec Codex. Évaluer séparément la branche avec uniquement DINOv2 public
blanchi et la photométrie E002, en l'absence des poids adaptés. Mêmes trois témoins synthétiques,
seize vues réelles, huit vues photométriques, deux découpages, seuils et paramètres inchangés.
Mesurer K, ARI, mIoU, mSym et les témoins. Le témoin rock reste exclu du blanchiment mais
participe au seuil micro et à la calibration photométrique. Les trois contrôles synthétiques
sont exclus à tour de rôle du blanchiment, pas du seuil. Ne pas revendiquer une validation indépendante.

E007, code `1309ac9`. Après publication, ablation réalisée avec les mêmes packs et DINOv2 que
E004. Sans DoRA, le seuil passe de 0,05650 à 0,17270, les deux découpages fusionnent sneakers en
deux groupes. ARI 0,0030 en geo_albedo et 0,0610 en geo. Les témoins restent entiers.
Avec DoRA, ARI 0,6334, mIoU 0,5085 et mSym 0,4238 en geo_albedo, 501 665 pixels, 5 261 exclus.
Conserver l'adaptateur. Cette ablation mesure aussi l'effet du recalibrage du seuil.

### E008. Localiser la sensibilité et contrôler le déplacement des frontières

2026-12-21, Mathis avec Codex. L'ablation E005 à huit vues montre une dégradation de la
stabilité après raffinement. Sur le GNN V4.5 original, comparer GNN, fusion et corridor gelés,
puis tester une seule règle sans seuil appris. Conserver un changement du corridor geo_albedo
uniquement si le découpage geo final confirme la nouvelle étiquette après appariement par
recouvrement maximal sur le masque entier. Si les nombres de groupes diffèrent, garder la
sortie habituelle. Comparer les six scènes et les trois contrôles. Retenir la règle seulement
si ARI6 et mSym6 ne baissent pas, K et témoins sont préservés et la pire dérive P1 diminue.
Les annotations ne servent ni à l'appariement ni au choix des pixels.

E008, code `d9375ca`, rejoué conjointement à E009 dans `d6f6b56`. ARI6 du GNN seul 0,8793,
après fusion 0,9242, après corridor 0,9503. Le gain de fusion vient de s06a, K=4 → 5 et ARI
0,6106 → 0,8799. Sur s03 le GNN seul dérive déjà de 0,2118 sous permutation. Le consensus
géométrique réduit la pire dérive à 0,2303 mais baisse ARI6 à 0,9490 et mSym6 à 0,9460. Rejet.

### E009. Réconcilier deux partitions de granularités différentes

2026-12-21, Mathis avec Codex. Essai exploratoire motivé par la zone inférieure droite de s03.
E005 et E004 y divergent par milliers de pixels sous permutation et gains. Lorsque la physique
trouve moins de groupes que l'hybride, identifier les paires majoritaires dans les deux sens.
Garder intacts les groupes non appariés et les écarts fins. Pour chaque paire de groupes appariés
en désaccord, transférer vers la classe désignée par la physique les composantes dont le rayon
intérieur dépasse le corridor existant de 3,2 mm. Comparer à l'hybride complet, sans modification
de ses prédictions enregistrées. Exiger une amélioration des trois contrôles et aucune baisse
d'ARI6, mSym6, K ni des témoins pour proposer son adoption. Seul s03 a des contrôles P1,
donc un gain isolé reste une hypothèse.

E009, code `d6f6b56`, commandes E004, E005 et ablation de fusion ci-dessus. Les onze cartes
originales restent identiques pixel par pixel, dont les cinq témoins physiques. Le second
passage rock_mr n'entre pas dans cette comparaison. ARI6 0,9503 et mSym6 0,9475.
Permutation et gains changent respectivement 3 134 et 3 142 pixels, ARI 0,9691 et 0,9667,
écarts **0,0154 et 0,0178**, accords directs **0,9804 et 0,9774**. Le contrôle fort reste
à **0,2145** d'écart, les deux branches font la même erreur. Ne pas activer par défaut.
Sorties `runs/E009/rapport.json` et `runs/E009/controle_s03.png`.

### E010. Choisir les vues par couverture des reflets

2026-12-21, Mathis, branche `exp/E010-vues-informatives`, départ `6cbe4b6`.
Question. À huit vues, choisir les poses qui multiplient les mesures proches du reflet sur la surface
visible améliore-t-il la segmentation par rapport à la règle qui écarte les caméras ? Le choix utilise
le maillage, les caméras et les LED, sans image ni annotation. Comparer sur la pose cible 0 des scènes
habituelles, puis sur les poses cibles 20, 40 et 60 et sur trois scènes jamais utilisées
(`s02a_tache_3`, `s02b_tache_10`, `s05_rock`), fixées avant le calcul. Recalibrer sur rock et les deux
sphères pour chaque choix. Adoption par défaut seulement si l'ARI moyen de l'ensemble élargi progresse
et si aucun témoin homogène ne se divise.

Commandes, pour `ST` parmi `reparties`, `reflets` et `mixte`, `MATERIALS_SEG_DATA` défini. Les caches
d'E004 servent de départ à `reparties` (copie de `runs/E004/m1` et `runs/E004/gnn`).

```powershell
python -m hybride_unifie.essai_vues calibrer --strategie ST --cache runs/E010/ST/cache --sortie runs/E010/ST
python -m hybride_unifie.essai_vues predire --strategie ST --cache runs/E010/ST/cache --sortie runs/E010/ST --sans-verification --scenes s01_sphere_coupee s03_croisement --poses-cibles 0 20 40 60
python -m hybride_unifie.essai_vues noter --sortie runs/E010/ST
```

**Résultat principal, indépendant du choix des vues.** Le banc `essai_vues` redonne E004 à quatre
décimales sur la pose cible 0, mais l'ARI moyen tombe à **0,829** sur 25 cas à plusieurs matériaux (poses
0, 20, 40 et 60), contre 0,950 sur les six cas d'E004. L'étage du réseau seul vaut 0,734. La pose 0 est
donc un tirage favorable. Trois échecs viennent d'un second matériau presque invisible ou d'une bande
absorbée (`s01` p40, `s02b` p0, `s02c` p40).

Une vue par reflets couvre mieux les zones pauvres. Pour le bloc de `s03` qui bascule sous recoloration, huit
vues par reflets atteignent la couverture des 84 poses (12,5 % des points mesurés entre 12 et 19 degrés,
contre 7,6 % avec huit ou seize vues réparties). Mais le score final baisse.

| Vues | ARI, 25 cas | mSym | K exacts | ARI du réseau | ARI de la physique |
|---|---:|---:|---:|---:|---:|
| réparties | 0,829 | 0,858 | 21 | 0,734 | 0,691 |
| par reflets | 0,801 | 0,815 | 18 | 0,668 | 0,801 |

Rejet comme choix commun. La physique y gagne, le réseau y perd, surtout sur `moka_pot` (0,944 à 0,256).
Constat de protocole. Les deux étages choisissent leurs vues séparément. Les « huit vues » mobilisent en
réalité 13 poses distinctes sur `s03`, `s06a` et `moka_pot`.

### E011. Couper un groupe du réseau quand ses noyaux diffèrent

2026-12-21, Mathis, branche `exp/E010-vues-informatives`.
Question. RAG-1 fusionne sur les seules frontières et ne revient jamais en arrière. Là où une frontière
n'est pas vue près du reflet, il réunit deux matériaux (`s01` p20, `s03` p40 et p60, bloc de `s03` sous
recoloration). Relancer RAG-1 à des seuils plus fins dans chaque groupe et couper si deux noyaux bien
observés dépassent un score calibré sur les témoins corrige-t-il ces cas ?

Le réseau seul coupe `moka_pot` à tort (0,926 à 0,232). La distance physique sépare les cas, de 0,20 à
0,41 pour ces fausses coupes et de 0,84 à 2,17 pour les vraies, seuil 0,61 à 0,63. Avec cette double
condition, option `--descente`, l'étage du réseau passe de 0,734 à **0,802** sur les 25 cas, `s03` p40 de
0,164 à 0,925 et p60 de 0,600 à 0,979. Le résultat final ne progresse pas, 0,829 à 0,824, car la fusion
physique rattrapait déjà ces cas. `s01` p20 recule de 0,781 à 0,581, frontière moins bien placée.
Aucun effet sur les trois recolorations de `s03` à l'étage du réseau. Rejet.
Commandes d'E010 sur le commit `87b853f`, avec `--descente` ajouté à `predire` et la sortie `runs/E011/ST`.

### E012. Exiger une preuve pour chaque groupe et choisir les vues de la physique par reflets

2026-12-21, Mathis, branche `exp/E010-vues-informatives`, à la suite d'E010 et E011.
Question. Trois changements ensemble améliorent-ils la chaîne à huit vues par étage ?
(1) La physique prend les vues choisies par reflets, le réseau garde les vues réparties.
(2) Un groupe que la physique ajoute contre l'avis du réseau doit le prouver sur son intérieur, avec
un seuil à mi-chemin entre `tau_merge` et la distance des deux sphères. (3) Un groupe plus petit que le
noyau minimal ne survit que par sa signature métallique colorée. Les règles 2 et 3 ont été conçues
après examen des poses 0, 20, 40 et 60. Le jugement porte donc sur les poses 10, 30 et 50, fixées avant
le calcul et jamais regardées. Adoption si l'ARI moyen y progresse sans baisse du nombre de K exacts
ni des témoins, et sans régression moyenne sur les poses déjà vues.

Résultats sur les 18 cas à plusieurs matériaux des poses neuves 10, 30 et 50, trois règles ensemble.

| Chaîne | ARI | mSym | F1 à 1 px | K exacts |
|---|---:|---:|---:|---:|
| E004 | 0,832 | 0,824 | 0,764 | 15 |
| Règles 2 et 3, vues réparties | 0,828 | 0,894 | 0,779 | 17 |
| Règles 1, 2 et 3 | 0,820 | 0,891 | 0,774 | 17 |

Le critère n'est pas rempli par les trois règles ensemble. Lecture règle par règle. La règle 2 retire le
faux groupe de `s07` sur les trois poses (ARI 0,896, 0,916 et 0,935 à 1,000, 1,000 et 0,999) sans refuser
de vrai ajout. La règle 3 ne corrige aucun cas neuf et efface un vrai croissant de `s01` p50 (0,338 à 0).
La règle 1 n'apporte rien en moyenne et dégrade `s03` p50 (0,987 à 0,865). Rejet des règles 1 et 3.

Validation de la règle 2 seule, code `7bfcedc`, vues réparties, seuils `tau_merge` 0,633 et `tau_ajout` 1,192.

```powershell
python -m hybride_unifie.banc_poses calibrer --cache runs/E010/reparties/cache --sortie runs/E012/final
python -m hybride_unifie.banc_poses predire --cache runs/E010/reparties/cache --sortie runs/E012/final --scenes s01_sphere_coupee s02a_tache_3 s02b_tache_10 s02c_bande s03_croisement s04_facettes s05_rock s06b_rugosite_variable s07_bol --poses-cibles 0 10 20 30 40 50 60
python -m hybride_unifie.banc_poses predire --cache runs/E010/reparties/cache --sortie runs/E012/final --scenes s06a_reflets moka_pot rock sphere_lambertian sphere_specular
python -m hybride_unifie.banc_poses noter --sortie runs/E012/final
```

| Poses cibles | Cas | ARI | mSym | F1 à 1 px | K exacts |
|---|---:|---:|---:|---:|---:|
| 0, 20, 40, 60, déjà vues | 25 | 0,829 → 0,832 | 0,858 → 0,878 | 0,746 → 0,757 | 21 → 22 |
| 10, 30, 50, neuves | 18 | 0,832 → **0,846** | 0,824 → **0,900** | 0,764 → **0,808** | 15 → **18** |
| Ensemble | 43 | 0,831 → 0,838 | 0,844 → 0,887 | 0,754 → 0,778 | 36 → 40 |

Critère rempli. Seuls quatre cas changent, `s07` p10, p30, p40 et p50, tous vers un ARI d'au moins 0,999.
Les témoins homogènes ne changent pas, 23 sur 25, `s04` se divise encore aux poses 10 et 20 à cause du réseau.
Réserves. Tout le gain vient d'une seule scène. Les faux ajouts vont de 0,63 à 1,13 et les vrais de 1,52 à 2,69,
sur une dizaine de cas. Les poses neuves montrent les mêmes objets, ce n'est pas un test sur des scènes neuves.

Première version, `bab599e`. Un groupe sans intérieur suffisant était refusé d'office. `champion` a montré une
régression de `s02c` dans l'ablation `geo` (0,646 à 0,317), vrai ajout de 42 surfels refusé. La version `7bfcedc`
applique alors le même seuil au groupe entier. Cette correction vient d'un seul cas, à une distance de 1,24
pour un seuil de 1,19. Commande `champion` d'E004 rejouée avec la sortie `runs/E012/champion`. Synthèses V8
`geo_albedo` et `geo`, V1 et microrelief identiques à E004, aucune lecture de vérité en prédiction. La
recoloration de `s03` ne change donc pas, écarts de 0,2317, 0,2347 et 0,2145.

### E013. Donner les micro-pentes au réseau dans la chaîne à huit vues

2026-12-21, Mathis, branche `exp/E013-micro-pentes`, départ `f989d2a`.
Question. Le réseau V4.5 accepte huit mesures de relief fin, que la chaîne à huit vues ne lui donne pas.
Les activer améliore-t-il les objets à relief sans abîmer les objets lisses ? Calibrer sur rock avec
micro-pentes et les deux sphères, comme pour `rock_mr` dans `champion`. Comparer à E012 sur `sneakers` d4 et sur
les 68 cas du banc multi-poses. Adoption par défaut seulement si l'ARI de `sneakers` progresse, si l'ARI moyen et
le nombre de K exacts du banc ne baissent pas, et si aucun témoin homogène de plus ne se divise. Si seul
`sneakers` progresse, chercher un critère de choix mesurable sans la vérité avant toute adoption.

Code `cae8abc`. Seuils inchangés par la calibration (0,248, 0,633 et 1,192). Régions de 1,4 mm en d8, 2,0 mm en d4.

```powershell
python -m hybride_unifie.banc_poses calibrer --micro-pentes --cache runs/E013/avec/cache --sortie runs/E013/avec
python -m hybride_unifie.banc_poses predire --micro-pentes --cache runs/E013/avec/cache --sortie runs/E013/avec --scenes s01_sphere_coupee s02a_tache_3 s02b_tache_10 s02c_bande s03_croisement s04_facettes s05_rock s06b_rugosite_variable s07_bol --poses-cibles 0 10 20 30 40 50 60
python -m hybride_unifie.banc_poses predire --micro-pentes --cache runs/E013/avec/cache --sortie runs/E013/avec --scenes sneakers s06a_reflets moka_pot rock sphere_lambertian sphere_specular
python -m hybride_unifie.banc_poses noter --sortie runs/E013/avec
```

`sneakers` sans micro-pentes, mêmes commandes sans l'option, sortie `runs/E013/sans`.

| Micro-pentes | ARI, 43 cas | mSym | K exacts | Témoins K=1 | ARI du réseau seul |
|---|---:|---:|---:|---:|---:|
| Jamais, E012 | **0,838** | **0,887** | **40** | **23/25** | 0,743 |
| Partout | 0,548 | 0,641 | 22 | 14/25 | 0,353 |
| Objets à relief selon le sélecteur | 0,825 | 0,872 | 39 | 22/25 | non calculé |

`sneakers` d4 passe de 0,005 à 0,125 (K 3 à 6 pour 15), loin des 0,633 de la branche microrelief.
Sélecteur essayé. Médiane de la pente fine de l'objet, seuil 0,0228, moyenne géométrique entre la sphère la plus
bruitée (0,0088) et rock (0,0589). Il écarte les scènes lisses (0,005 à 0,019) et garde `sneakers` (0,169), mais
retient aussi `moka_pot` (0,052), dont les reflets de métal imitent des pentes et qui tombe de 0,944 à 0,380.
Ces chiffres combinent les cartes déjà calculées, le sélecteur n'a pas été branché dans la chaîne.

Rejet, les deux critères de non-régression échouent. Le code reste dans le commit `cae8abc`.
Réserve. Le banc est en d8, sauf `sneakers`. Le bilan `docs/eval-realistes-s09-s15.md` du socle montre un
gain sur `s09` et `s10` en d4 et une baisse bien plus faible sur les objets lisses. La résolution d8 est
peut-être trop grossière pour ces mesures. Supposition non vérifiée, à tester en d4.

### E014. Refaire la mesure des micro-pentes en d4 sur des scènes réalistes

2026-12-21, Mathis, branche `exp/E013-micro-pentes`, départ `7c5f05f`.
Question. Le rejet d'E013 vient-il de la résolution d8 ? Comparer la chaîne avec et sans micro-pentes en d4 sur
deux scènes à relief, `s09_relief` et `s10_sneaker`, et une scène lisse, `s15_tore_croisement`, pose cible 0.
Scènes publiées, révision `c7cb5f0`, jamais lues par cette branche avant l'essai. Les huit poses rendues sont
imposées aux deux étages, comme dans `docs/eval-realistes-s09-s15.md`. Calibrations d'E012 et d'E013 sans changement.
Relever aussi le relief médian d'E013, avec son seuil de 0,0228. Adoption limitée au d4 seulement si l'ARI moyen
des trois scènes progresse et si `s15` ne perd pas plus de 0,02.

Scènes dans le dossier `essai-d4-s09-s10-s15` sous `MATERIALS_SEG_DATA`. Même commande sans `--micro-pentes` vers
`runs/E014/sans`. Les calibrations sont copiées de `runs/E012/final` et `runs/E013/avec`.

```powershell
python -m hybride_unifie.banc_poses predire --micro-pentes --jeu essai-d4-s09-s10-s15 --tier d4 --poses-disponibles 0 24 73 8 10 77 83 13 --cache runs/E014/cache --sortie runs/E014/avec --scenes s09_relief s10_sneaker s15_tore_croisement
python -m hybride_unifie.banc_poses noter --sortie runs/E014/avec
```

| Scène | K vrai | Sans, K | Sans, ARI | Sans, mSym | Avec, K | Avec, ARI | Avec, mSym |
|---|---:|---:|---:|---:|---:|---:|---:|
| `s09_relief` | 4 | 1 | 0,000 | 0,125 | 2 | **0,505** | 0,405 |
| `s10_sneaker` | 6 | 2 | 0,162 | 0,180 | 4 | **0,559** | 0,308 |
| `s15_tore_croisement` | 3 | 3 | **0,991** | 0,993 | 3 | 0,674 | 0,534 |
| Moyenne | | | 0,384 | 0,433 | | 0,579 | 0,416 |

Rejet par défaut, `s15` perd 0,317. La résolution n'explique donc pas seule E013. En d4, les micro-pentes aident
nettement les deux objets à relief mais rendent `s15` instable. L'ARI du réseau y passe de 0,910 à 0,660 quand le
seuil de fusion passe de 0,240 à 0,248, contre 0,996 à 0,997 sans micro-pentes pour tout seuil essayé de 0,10 à
0,40. Le bilan du socle donne 0,981 et quatre groupes sur cette scène. L'écart n'est pas expliqué, les réglages
annoncés sont les mêmes et le solveur du commit `323d036` donne aussi 0,660 ici.
Le sélecteur d'E013 aurait échoué. Relief médian de 0,0095 sur `s09`, sous le seuil, et de 0,0154 sur `s15`.
Limites. Une seule pose cible et trois scènes. `s15` contient un tissu tissé, elle n'est pas entièrement lisse
comme le supposait la question.

Constat annexe. La copie du réseau dans cette méthode (`ac55f86`) est en retard sur `methode/reseau-regions`
(`323d036`). Sur les régions du banc, étage du réseau seul, ce solveur retrouve les cinq matériaux de `s06a`
(ARI 0,611 à 0,846) et fait passer
la moyenne des 43 cas de 0,743 à 0,748, ou à 0,763 avec son raffinement de pixels. Effet sur la chaîne complète non mesuré.

### E015. Décider une seule fois par objet, sur la surface

2026-12-22, Mathis, branche `exp/E015-decision-3d`, départ `b138cdb`.
Question. Le même objet passe de 0,99 à 0,00 d'ARI selon la pose cible (`s01`, E012). Toutes les méthodes du dépôt
décident pose par pose. Réunir les cartes de plusieurs poses sur la surface, décider un seul partage pour
l'objet, puis le reprojeter, corrige-t-il ces erreurs ? Aucun réentraînement, aucun seuil réglé sur les scores.

Méthode fixée avant le calcul. Points de surface de 1,4 mm en d8 et 2 mm en d4 (la taille des régions du réseau).
Deux points vus ensemble par une pose reçoivent un vote pour s'ils y ont la même étiquette, contre sinon.
Le partage maximise la somme des votes (regroupement par corrélation). Le nombre de matériaux en sort sans être donné.

Mesures fixées avant le calcul.

1. Régime A, cartes d'E012 déjà calculées, poses cibles 0 à 60, 43 cas. Référence 0,838 d'ARI, 0,887 de mSym, 23 témoins sur 25.
2. Régime B, contrôle à images égales. Les huit poses 0, 10, 20, 30, 40, 50, 60 et 70 sont les seules images, pour les deux
   étages et pour toutes les cibles. La référence est la chaîne pose par pose sur ces mêmes images.
3. Scènes réalistes `s09`, `s10` et `s15` en d4, huit images d'E014, huit poses cibles.

Adoption si, dans le régime B, l'ARI moyen gagne au moins 0,05, si aucun témoin de plus ne se divise et si aucune scène
ne perd plus de 0,02 d'ARI moyen. Un gain dans le seul régime A viendrait du nombre d'images et ne suffirait pas.

Résultats, méthode figée au commit `db7be66`. Dans le régime A, deux choix ont été faits en regardant les scores,
l'affinage des bords au pixel et la règle des deux poses. Le régime B n'a servi à aucun choix.

| Régime | Cas | ARI | mSym | F1 à 1 px | K exacts | Témoins |
|---|---:|---:|---:|---:|---:|---:|
| A, cartes d'E012, sans `moka_pot` | 42 | 0,836 → 0,912 | 0,885 → 0,941 | 0,788 → 0,876 | 39 → 42 | 20/22 → 22/22 |
| B, huit images en tout, cibles 0 à 60 | 49 | 0,633 → 0,673 | 0,748 → 0,792 | 0,565 → 0,620 | 34 → 35 | 21/22 → 22/22 |

**Critère non rempli, pas d'adoption.** Le gain en B est de 0,040 pour 0,05 demandé, et deux scènes régressent, `s02c`
(0,154 à 0,000) et `moka_pot` (0,236 à 0,103). Les autres montent, `s01` de 0,548 à 0,679, `s02b` de 0,710 à 0,966 et `s03`
de 0,851 à 0,987. Cause relevée sur `s02c`. Une pose qui n'a rien mesuré près du reflet rend un seul groupe, et ce vote
pour compte autant que celui d'une pose qui a vu la bande. Réunir des cartes finies perd cette information.
Constat à garder. L'accord entre les cartes de deux poses, mesuré sans la vérité, est plus bas avec micro-pentes que sans
sur les six scènes d8 essayées (`s04`, 0,03 contre 0,51), là où elles dégradent l'ARI (E013).

Contrôle ajouté après ces résultats et fixé avant son calcul. Le régime A lit 47 à 56 images par objet. La chaîne pose
par pose reçoit donc 48 images par cible sur `s01`, `s02c` et `s03`, 21 cas. Si la décision 3D reste devant d'au moins
0,05 d'ARI, son gain en A vient de la décision commune. Sinon, il vient du nombre d'images.

**Contrôle à 48 images, 21 cas de `s01`, `s02c` et `s03`.** ARI, puis K exacts.

| | 8 images par pose | 48 images par pose |
|---|---:|---:|
| Pose par pose | 0,740, 20 sur 21 | 0,807, 18 sur 21 |
| Décision 3D, 47 à 50 images par objet pour la première colonne | **0,840**, 21 sur 21 | **0,850**, 21 sur 21 |

Critère du contrôle non rempli non plus. À nombre d'images comparable, la décision 3D vaut 0,03 à 0,04 d'ARI, comme en B.
L'autre moitié du gain du régime A vient des images. Sans décision commune, passer à 48 images perd des K exacts
et coûte 140 à 270 s par pose, contre 25 à 45 s à 8 images.

**Recoloration de `s03`, mêmes images que le régime A, sept poses.** Écart absolu d'ARI à l'original.

| | Permutation | Gains | Forte |
|---|---:|---:|---:|
| Pose 0 seule, comme E004 | 0,232 | 0,235 | 0,215 |
| Pose 0 après décision 3D | **0,007** | 0,044 | **0,014** |
| Moyenne des sept poses après décision 3D | **0,005** | 0,031 | **0,014** |

L'échec d'E004 est propre à la pose 0. Les six autres poses le corrigent. Les gains restent au-dessus de 0,02.
Une seule scène, celle qui avait servi à E009, et des images recolorées, pas de nouveaux rendus.

**Scènes réalistes en d4, mêmes huit images pour tout.** ARI moyen sur ces huit poses.

| Scène | Micro-pentes | Pose par pose | Décision 3D |
|---|---|---:|---:|
| `s15` | sans | 0,993 | 0,994 |
| `s15` | avec | 0,891 | 0,964 |
| `s09` | avec | 0,495 | 0,506 |
| `s10` | avec | 0,319 | 0,338 |

`s10` reste mal segmentée. La décision 3D monte cinq poses et en baisse trois, dont la pose 0 (0,559 à 0,390).
**Le 0,559 d'E014 à la pose 0 est un tirage favorable**, la moyenne des huit poses est de 0,319. Ce n'est pas
général. Sur `s11` à `s14`, la moyenne à la pose 0 (0,604) est celle des huit poses (0,605, E017).
Sans micro-pentes, `s09` et `s10` n'ont été calculées que sur une ou deux poses, donc pas de comparaison.

À la pose 0, `s15` avec micro-pentes passe de 0,674 à 0,961. C'est cette chute qui avait motivé leur rejet en E014.
Mais K reste faux, 5 pour 3, et l'accord entre poses ne dit pas quand s'en servir. Il vaut 0,51 sur `s09` où elles aident
et 0,83 sur `s15` où elles gênent. L'idée d'un sélecteur fondé sur cet accord est réfutée.

Commandes. Les réglages de chaque régime sont dans les options, la calibration est copiée de `runs/E012/final`
(`runs/E014/sans` et `runs/E014/avec` en d4). La recoloration lit les vues habituelles avec `--recoloration`.

```powershell
python -m hybride_unifie.banc_poses predire --cache runs/E015/cache --sortie runs/E015/B/pose --poses-disponibles 0 10 20 30 40 50 60 70 --poses-cibles 0 10 20 30 40 50 60 70 --scenes s03_croisement
python -m hybride_unifie.banc_poses predire --cache runs/E015/cache --n-vues 48 --sortie runs/E015/C/pose --poses-cibles 0 10 20 30 40 50 60 --scenes s03_croisement
python -m hybride_unifie.decision_3d --entree runs/E015/B/pose --sortie runs/E015/B/objet
python -m hybride_unifie.banc_poses noter --sortie runs/E015/B/objet
```

Dans les sorties de `decision_3d`, `gnn` et `physique` portent la carte de la pose seule et `carte` la décision 3D.

### E016. Un seul graphe de régions pour tout l'objet

2026-12-22, Mathis, branche `exp/E015-decision-3d`, à la suite d'E015.
Question. Réunir les mesures au lieu des cartes évite-t-il les régressions d'E015 ? Le réseau V4.5, sans réentraînement,
reçoit un graphe de régions de toute la surface vue. Chaque région réunit les mesures de toutes les images.
Mêmes réglages et mêmes seuils que la chaîne actuelle, sans l'étage physique. Un seul partage par objet, puis reprojection.

Mesure fixée avant le calcul. Régime B d'E015, mêmes huit images, mêmes 49 cas, référence pose par pose de 0,633.
Mêmes critères. Gain d'au moins 0,05 d'ARI moyen, aucun témoin perdu, aucune scène à plus de 0,02 sous la référence.
Ensuite seulement, effet du nombre d'images, avec 24 poses réparties autour de l'objet.

Code `b1dd746`, module `graphe_3d.py`, commande `python -m hybride_unifie.graphe_3d --reference runs/E015/B/pose
--sortie runs/E016/B --images 0 10 20 30 40 50 60 70 --scenes s01_sphere_coupee`.

**Rejet net.** Sur 56 cas, ARI de 0,463 contre 0,626 pose par pose, et 16 témoins sur 25 (`s04` coupé en trois). L'essai à
24 poses n'a pas été lancé. Diagnostic utile sur `s01`. Le réseau ne voit nettement la différence que sur 5 % des arêtes
de la vraie frontière, et RAG-1 moyenne les scores sur toute la frontière. Au seuil de 0,10, les deux matériaux sont
presque parfaits (ARI de 0,826), au seuil calibré de 0,248 ils fusionnent. Baisser ce seuil corrige aussi `s06a` à
0,06 mais ni `s02c`, ni `s03`, ni `s04`, et dégrade `s07`. Ce n'est donc pas un simple réglage. Le réseau n'a appris que des
graphes d'une vue. Une décision sur la preuve la plus forte d'une frontière plutôt que sur sa moyenne reste à essayer,
de préférence dans l'entraînement.

### E017. Valider la décision 3D sur quatre scènes neuves

2026-12-22, Mathis, branche `exp/E015-decision-3d`.
Question. La règle d'E015, figée au commit `db7be66`, aide-t-elle sur `s11` à `s14`, jamais lues par cette branche ?
Seuls les scores publiés à la pose 0 sont connus (`docs/eval-realistes-s09-s15.md`). Révision `c7cb5f0`, d4, sommes SHA-256
vérifiées. Réglage par défaut, sans micro-pentes, calibration d'E012 (`runs/E014/sans`). Aucun réglage après lecture
des scores.

Correction faite avant le calcul. Les archives contiennent 30 images pour chacune des 84 poses, sur `s11` à `s15`, alors
que `docs/eval-realistes-s09-s15.md` parle de huit poses rendues et qu'E014 et E015 l'ont repris. Deux régimes donc.

- **A.** Vues choisies par la chaîne pour chaque cible, poses cibles 0, 10, 20, 30, 40, 50 et 60 comme en E012, 28 cas.
  Règle confirmée si l'ARI moyen gagne au moins 0,05, si le mSym moyen ne baisse pas et si aucune scène ne perd plus de 0,02.
- **B.** Mêmes huit images que l'évaluation gelée pour tout, huit poses cibles, 32 cas. C'est le régime où E015 n'a pas
  rempli son critère.

Critères de B. Règle confirmée si l'ARI moyen gagne au moins 0,03, la valeur retrouvée
deux fois en E015, si le mSym moyen ne baisse pas et si aucune scène ne perd plus de 0,02 d'ARI moyen.

```powershell
python -m hybride_unifie.banc_poses predire --jeu validation-d4-s11-s14 --tier d4 --cache runs/E017/cache_A --sortie runs/E017/A/pose --scenes s11_camera_cinema s12_montre s13_moulin_cafe s14_polaroid --poses-cibles 0 10 20 30 40 50 60
python -m hybride_unifie.banc_poses predire --jeu validation-d4-s11-s14 --tier d4 --cache runs/E017/cache_B --poses-disponibles 0 24 73 8 10 77 83 13 --sortie runs/E017/B/pose --scenes s11_camera_cinema s12_montre s13_moulin_cafe s14_polaroid --poses-cibles 0 24 73 8 10 77 83 13
python -m hybride_unifie.decision_3d --entree runs/E017/A/pose --sortie runs/E017/A/objet
python -m hybride_unifie.banc_poses noter --sortie runs/E017/A/objet
```

Prédictions sur le commit `9c258a4`. ARI moyen, pose par pose puis décision 3D.

| Scène | A, 7 poses | B, 8 poses |
|---|---:|---:|
| `s11` | 0,204 → 0,176 | 0,175 → 0,164 |
| `s12` | 0,372 → 0,379 | 0,340 → 0,290 |
| `s13` | 0,968 → 0,984 | 0,980 → 0,994 |
| `s14` | 0,705 → 0,773 | 0,925 → 0,946 |
| Moyenne | 0,562 → 0,578 | 0,605 → 0,599 |
| mSym moyen | 0,370 → 0,324 | 0,435 → 0,428 |
| K exacts | 5 → 0 sur 28 | 7 → 5 sur 32 |

**Non confirmé dans les deux régimes.** Le gain de 0,076 du régime A d'E015 ne se transfère pas aux scènes réalistes.
À la pose 0 du régime B, la chaîne redonne les scores du socle à 0,015 près.

Cause. La décision commune corrige les erreurs qui changent d'une pose à l'autre. Sur ces scènes, l'erreur est la même
dans presque toutes les poses. Diagnostic avec la vérité, régime A, groupes de la décision 3D.

- `s12`, le caoutchouc noir (26 % des pixels) et la fibre de carbone (27 %) sont dans le même groupe. Même en fusionnant
  parfaitement les groupes, l'ARI plafonne à 0,389. Il manque le relief fin, que `dino-microrelief` sépare (0,569 à la pose 0).
- `s11`, la bakélite est coupée en deux groupes, 53 et 29 % des pixels. La fusion parfaite donnerait 0,460.
- `s14`, le plastique mat noir est coupé en 44 et 8,5 %. La fusion parfaite donnerait 0,866 au lieu de 0,773.

**L'usure n'explique pas ces deux coupures.** La vraie rugosité est la même de part et d'autre, médianes de 0,478 et 0,486
sur `s11`, de 0,648 et 0,640 sur `s14` (poses 0, 20, 40 et 60). Sur `s14`, les deux morceaux diffèrent surtout par leur
orientation. Piste à vérifier, des faces ou des pièces qui n'ont pas été mesurées aux mêmes angles, ou des reflets entre pièces.

### E018. Pourquoi un même matériau est-il coupé en deux ?

2026-12-22, Mathis, branche `exp/E018-coupures`, partie de `exp/E015-decision-3d`.
Question. Sur `s11` (bakélite) et `s14` (plastique mat noir), qu'est-ce qui déclenche la coupure à rugosité égale ? Les
cartes d'E017 montrent des coupures qui suivent des faces planes ou des pièces entières, dans le réseau et dans la physique.

Méthode. On intervient sur une cause à la fois et on relance la chaîne sans la modifier. La vérité sert ici à fabriquer des
images de diagnostic, jamais à la prédiction livrée. Cas : poses 0, 20, 40 et 60 des deux scènes, vues d'E017 régime A.

| Essai | Images | Normales de la chaîne | Ce qui est enlevé |
|---|---|---|---|
| R | rendues | maillage | rien, référence |
| N | rendues | vraies | l'erreur de normale du maillage |
| D | lumière directe recalculée, vraies normales et rugosités | maillage | la lumière indirecte |
| DN | comme D | vraies | indirecte et erreur de normale |
| DNU | comme D, rugosité constante par matériau | vraies | tout sauf la couverture des angles |

Mesure. Unité du matériau, c'est-à-dire la probabilité que deux de ses pixels soient dans le même groupe (1 si jamais
coupé), et ARI de la carte finale. L'unité seule ne suffit pas, un groupe unique l'obtient aussi.

Critères fixés avant calcul. Une cause est retenue si l'enlever gagne en moyenne au moins 0,10 d'ARI et 0,10 d'unité sur les
huit cas. Si DNU reste coupé, la cause est dans la couverture ou dans la chaîne. Le calcul direct n'est utilisable que s'il
reproduit le rendu à 15 % près (médiane) sur les pixels loin de toute autre pièce. Un correctif, s'il y en a un, sera jugé
sur `s11` à `s14`, puis sans régression de plus de 0,01 d'ARI moyen sur les 42 cas du banc et 22 témoins sur 22.
Budget : processeur seul, une demi-journée.

Critère du correctif, ajouté le 2026-12-22 après le diagnostic et avant toute segmentation corrigée. Le correctif masque,
dans le résumé d'un groupe, les tranches d'angle vues par moins de 25 % de sa surface, avec ou sans médiane des régions.
Seuils recalibrés sur `rock` et les sphères. Sur les 28 cas d'E017 (régime A), gagner au moins 0,05 d'ARI moyen sans qu'une
scène perde plus de 0,02. Puis les deux conditions déjà écrites sur le banc. `s11` à `s14` ont servi au diagnostic et au choix
des 25 %, elles ne valident donc plus. Le contrôle final se fait sur `s09`, `s10` et `s15`, non utilisées ici.

Essai 1, rejeté. Le masque appliqué partout gagne 0,088 d'ARI sur le réseau seul des scènes réalistes, mais fait tomber `s07_bol` de
0,995 à 0,132. L'intérieur du bol n'est vu près du reflet que par peu de régions, qui sont pourtant légitimes.

Essai 2, règle retenue avant le contrôle final. Le regroupement normal ne change pas. Une étape de rattrapage compare ensuite les
groupes avec le résumé masqué à 25 %, et ne fusionne que deux groupes qui se touchent et dont la frontière directe reste sous
0,9. Contrôle final, critère écrit avant calcul : sur `s09`, `s10` et `s15` (24 cas avec micro-pentes, 8 cas de `s15` sans),
l'ARI moyen du réseau ne baisse pas de plus de 0,01 et aucune scène ne perd plus de 0,02. Un gain n'est pas exigé, ces scènes
n'ont pas été choisies pour ce défaut.

Contrôle final de l'essai 2, **non rempli**. `s09` 0,500 inchangé, `s15` 0,889 → 0,891, mais `s10` 0,226 → 0,192 et moyenne
0,538 → 0,528. La semelle en caoutchouc de `s10` forme un groupe pur, vu près du reflet par 10 à 21 % de ses régions, que le seuil
de 25 % prive d'une vraie preuve. Même cause pour deux cas du banc (`s01` p50, `s02c` p40). Les groupes contaminés de `s11` ne
sont vus que par 4 à 6 %.

Essai 3, seule révision autorisée, écrite avant calcul. Seuil de 10 % au lieu de 25 %, choisi après lecture des erreurs, donc
non prouvé par les scènes ci-dessus. Il est jugé sur des images que la règle n'a pas encore lues : régime B d'E017 (32 cas de
`s11` à `s14`) et régime B d'E015 (banc avec huit images en tout). Retenu si, sur le réseau seul, l'ARI moyen de `s11` à `s14`
gagne au moins 0,03, si aucune scène des deux lots ne perd plus de 0,02, si le banc ne perd pas plus de 0,01 en moyenne et si
aucun témoin n'est perdu. Sinon, pas de quatrième essai sur ces données.

**Résultat du diagnostic, la cause est dans la chaîne.** Le rendu direct recalculé reproduit les vraies images (rapport médian de
0,99 à 1,07 selon la matière opaque diélectrique, poses `s11` p0 et `s14` p40). ARI et unité de la carte finale, moyenne des huit cas.

| Essai | ARI | Unité | Écart à R |
|---|---:|---:|---:|
| R, images rendues | 0,487 | 0,625 | |
| N, vraies normales | 0,433 | 0,700 | -0,054 et +0,075 |
| D, sans lumière indirecte | 0,501 | 0,649 | +0,013 et +0,024 |
| DN | 0,477 | 0,701 | -0,010 et +0,077 |
| DNU, scène idéale | 0,472 | 0,651 | -0,015 et +0,027 |

Aucune cause venant de la scène n'atteint 0,10 d'ARI et 0,10 d'unité. La bakélite et le plastique noir restent coupés dans une
scène idéale. Ni les normales, ni les reflets entre pièces, ni l'usure n'expliquent donc la coupure.

Mécanisme. Le regroupement résume chaque groupe par un seul profil moyen. Quand la matière principale d'un groupe n'est presque
jamais vue près du reflet, ces tranches d'angle sont remplies par les régions mal rangées, ici de l'acier. Le réseau compare un
profil composite et répond « différent » avec un score de 0,93 à 1,00. Sur 38 paires du même matériau et 109 paires différentes,
l'AUC de ce score passe de 0,727 à 0,894 si l'on purifie les groupes avec la vérité, et à 0,940 si l'on masque en plus les
tranches vues par moins de 25 % du groupe. Ces paires sont celles que la chaîne n'a pas fusionnées, donc les plus difficiles.

Le code d'entraînement l'explique. `_construire_superclusters_entrainement` ne fabrique que des groupes purs, le réseau n'a jamais
vu de mélange. Il y apprend aussi qu'un groupe vu près du reflet et un groupe qui ne l'est pas sont le même matériau.
Masquer une tranche pousse donc à fusionner.

**Correctifs, tous rejetés.** ARI moyen du réseau seul.

| Lot | Départ | Essai 1 | Essai 2, 25 % | Essai 3, 10 % |
|---|---:|---:|---:|---:|
| `s11` à `s14`, régime A, 27 cas | 0,548 | 0,636 | 0,628 | 0,631 |
| dont `s11` | 0,198 | 0,501 | 0,486 | 0,497 |
| Banc, régime A, 42 cas | 0,733 | 0,583 | 0,720 | 0,726 |
| `s09`, `s10`, `s15`, micro-pentes, 24 cas | 0,538 | | 0,528 | 0,527 |
| `s11` à `s14`, régime B, 32 cas | 0,602 | | | 0,620 |
| dont `s11` | 0,164 | | | 0,307 |
| dont `s12` | 0,340 | | | 0,260 |
| Banc, régime B, 47 cas | 0,531 | | | 0,499 |

`s14` p0 manque au premier lot, faute de mémoire. L'essai 3 échoue sur trois de ses quatre conditions (gain de 0,018 au lieu de
0,03, perte de 0,080 sur `s12`, 0,105 sur `s07` et 0,082 sur `s01`, banc à -0,032). Avec l'essai 2, la chaîne complète passe de 0,204
à 0,508 sur `s11`, ce qui montre ce qu'il y a à gagner. Code dans le commit `e376f06`, retiré ensuite.

Non testé. Sur les images DNU de `s14`, dont les LED ont exactement l'intensité calibrée, la chaîne estime pourtant des
gains de 0,92 à 1,07 (0,83 à 1,09 sur les images rendues). L'effet de cette erreur sur les cartes n'a pas été mesuré.

Commandes. Les outils sont dans `outils/diagnostics/`, mis au propre le 2026-12-22 et vérifiés sur `s11` p0 et `s14` p40. Pour DNU, ajouter
`--rugosite-constante`. Pour N, garder les vraies images. Pour D, lancer `banc_poses` directement sur les images refaites. Il faut
refaire toutes les poses lues par la chaîne pour la cible, celles du réseau et celles de la physique (champ `poses` des caches).

```powershell
python outils/diagnostics/rendu_direct.py --comparer --scene s14_polaroid --poses 40
python outils/diagnostics/rendu_direct.py --sortie runs/E018/donnees_D --scene s14_polaroid --poses 40 57 18 26 43 51 25 34 56 32 42
python outils/diagnostics/vraies_normales.py runs/E018/donnees_D/normales/s14_polaroid_40.npz predire --jeu validation-d4-s11-s14 --tier d4 --cache runs/E018/cache_N --sortie runs/E018/N --scenes s14_polaroid --poses-cibles 40
python outils/diagnostics/reseau_seul.py --cache runs/E017/cache_A --calibration runs/E017/A/pose/calibration.json --sortie runs/E018/depart.jsonl s11_camera_cinema:0
python outils/diagnostics/reseau_seul.py --comparer runs/E018/depart.jsonl runs/E018/essai.jsonl
```

Le dossier de sortie de `banc_poses` doit contenir la `calibration.json` d'E017. Les essais 2 et 3 se rejouent sur le commit
`e376f06`, avec `--part-min-vue 0.25` ou `0.1`. Les mesures d'AUC par paires viennent de scripts jetables restés dans `runs/`.

Suite. Réentraîner la tête qui compare les groupes avec des groupes contaminés et des couvertures inégales, sur le simulateur.

### E019. Réentraîner la comparaison des groupes sur des groupes imparfaits

2026-12-22, Mathis, branche `exp/E019-tete-comparaison`, partie de `exp/E018-coupures`.
Question. En montrant à la tête qui compare les groupes des mélanges et des couvertures d'angles inégales, évite-t-on les
coupures d'E018 sans dégrader les autres scènes ?

Méthode. Tout le réseau est gelé sauf `nonlocal_head` (103 595 paramètres sur 4,7 millions). Les données viennent du simulateur seul,
aucune scène du banc n'est lue à l'entraînement ni pour choisir le modèle. Chaque matériau simulé est coupé en morceaux. Un morceau
peut recevoir de 1 à 35 % de régions d'une autre matière, et ne garder les tranches proches du reflet que sur une partie de sa
surface. La cible est « matières principales différentes ». Deux variantes, comparées sur une validation simulée :

- **A.** Mêmes entrées qu'aujourd'hui. Seuls les poids changent.
- **B.** En plus, par tranche, la part du groupe qui l'a vue et la dispersion entre ses régions.

B n'est retenue que si elle gagne au moins 0,01 d'AUC simulée sur les groupes imparfaits. Une seule variante est ensuite jugée sur les
scènes, une fois, seuils recalibrés sur `rock` et les deux sphères.

Critères fixés avant calcul, sur la carte du réseau seul, face au départ mesuré en E018.

| Lot | Départ | Exigé |
|---|---:|---:|
| `s11` à `s14`, régime A, 28 cas | 0,548 sur 27 cas | +0,05 |
| `s11` à `s14`, régime B, 32 cas | 0,602 | +0,03 |
| Banc, régime A, 42 cas | 0,733 | -0,01 au pire |
| Banc, régime B, 47 cas | 0,531 | -0,01 au pire |
| `s09`, `s10`, `s15`, micro-pentes, 24 cas | 0,538 | -0,01 au pire |

En plus, aucune scène ne perd plus de 0,02 dans un lot et aucun témoin homogène n'est perdu. Si tout est rempli, la chaîne complète
est rejouée sur les mêmes cas avant toute adoption. Budget : ce PC, sans GPU, deux heures de calcul.

Données : 108 fichiers d'entraînement et 4 de validation, 700 objets simulés chacun. Commit `09a5e5c`.

```powershell
python -m hybride_unifie.gnn.comparaison generer --sortie runs/E019/appr --graine 100 --graphes 700
python -m hybride_unifie.gnn.comparaison entrainer --donnees runs/E019 --sortie runs/E019/A --variante A --epoques 15
python -m hybride_unifie.banc_poses calibrer --poids runs/E019/A/best.pt --cache runs/E010/reparties/cache --sortie runs/E019/A/cal
```

Validation simulée, AUC sur les groupes imparfaits : 0,894 au départ, 0,939 pour A, 0,949 pour B. Groupes purs : 0,978, 0,980 et
0,981. B gagne 0,0097, sous les 0,01 demandés, donc A est jugée. Son seuil recalibré passe de 0,248 à 0,15.

| Lot, réseau seul | Départ | A | Exigé |
|---|---:|---:|---|
| `s11` à `s14`, régime A, 27 cas | 0,548 | 0,544 | non rempli |
| `s11` à `s14`, régime B, 32 cas | 0,602 | 0,575 | non rempli |
| Banc, régime A, 42 cas | 0,733 | 0,669 | non rempli, `s07` 0,995 → 0,567 |
| Banc, régime B, 47 cas | 0,531 | 0,619 | rempli, mais un témoin perdu |
| Micro-pentes, 24 cas | 0,538 | 0,542 | rempli |

**Rejetée.** Le seuil n'est pas seul en cause. Sur les paires réelles d'E018, sans aucun seuil, l'AUC ne passe que de 0,727 à 0,783, et
sur les groupes locaux du banc elle baisse de 0,966 à 0,809. Les défauts simulés sont plus faciles que les vrais. Code retiré.

Diagnostic pour la suite, avec la tête d'origine. On découpe chaque groupe en morceaux d'environ 40 régions voisines et on prend la
médiane des scores entre morceaux. L'AUC réelle passe de 0,727 à 0,895, autant qu'en purifiant avec la vérité, et les paires
différentes de `s07` gardent un score médian de 0,99. Quelques régions intruses déplacent une moyenne, pas une médiane.

### E020. Comparer deux groupes morceau par morceau

2026-12-22, Mathis, branche `exp/E020-morceaux`, partie de `exp/E019-tete-comparaison`.
Question. Remplacer le profil moyen de chaque groupe par la médiane des comparaisons entre morceaux corrige-t-il les coupures
d'E018 sans dégrader les autres scènes ?

Règle, fixée avant toute segmentation. Seule l'étape non locale change. Chaque groupe local est coupé en morceaux de 40 régions
voisines au plus. Le réseau d'origine note chaque paire de morceaux une seule fois. Le score de deux groupes est la médiane,
pondérée par les surfaces, des scores entre leurs morceaux. Mêmes poids du réseau, même procédure de calibration.
La taille de 40 vient du diagnostic d'E019 sur `s11` à `s14` et le banc, régime A. Une taille de 12 y donnait 0,890.

Critères, ceux d'E019 sans changement. Les lots de régime B et de micro-pentes n'ont pas servi au diagnostic, ils comptent
donc davantage. Contrôle de sensibilité à titre indicatif : morceaux de 20 et 80. Budget : ce PC, une heure.

Essai 1, la médiane, **rejeté** (commit `2fa36ed`). ARI du réseau seul.

| Lot | Départ | Médiane, 40 |
|---|---:|---:|
| `s11` à `s14`, régime A, 27 cas | 0,548 | 0,626 |
| `s11` à `s14`, régime B, 32 cas | 0,602 | 0,641 |
| Micro-pentes, 24 cas | 0,538 | 0,555 |
| Banc, régime A, 42 cas | 0,733 | 0,576, `s07` 0,995 → 0,132 |
| Banc, régime B, 47 cas | 0,531 | 0,387, `s07` 0,853 → 0,000 |

Dans `s07`, le rebord et l'extérieur sont deux groupes purs. Leur différence n'apparaît que dans les rares morceaux vus près
du reflet. La moyenne la garde (0,91), la médiane l'efface (0,04). La minorité est donc parfois un intrus, parfois la seule preuve.

Essai 2, **dernier de cette fiche**, écrit avant toute segmentation. Un intrus ne ressemble pas au reste de son propre groupe.
Avant l'étape non locale, chaque groupe est coupé en morceaux de 12 régions. Un morceau dont le score médian avec les autres
morceaux du même groupe atteint 0,5 ne compte plus dans le profil moyen. Si moins de la moitié de la surface reste, le groupe n'est pas
touché. Le reste ne change pas, un groupe jugé cohérent garde donc exactement son profil. Taille et seuil choisis parmi neuf couples
sur les paires de `s11` à `s14` et du banc, régime A. AUC des groupes locaux de 0,809 à 0,848 en réaliste, 0,966 inchangée
sur le banc, aucune fusion à tort sur `s07`. Mêmes critères que l'essai 1.

```powershell
python -m hybride_unifie.banc_poses calibrer --morceaux 12 --cache runs/E010/reparties/cache --sortie runs/E020/m12/cal
python outils/diagnostics/couverture_reflets.py validation-d4-s11-s14 d4 s11_camera_cinema 0 20 40 60
```

La calibration se lance sur le commit `184c734` (essai 2) ou `2fa36ed` avec `--morceaux 40` (essai 1). Les cartes du réseau seul sont
notées comme en E018, avec `regions_par_morceau` dans `ConfigSolveur`.

| Lot, réseau seul | Départ | Intrus ôtés | Exigé |
|---|---:|---:|---|
| `s11` à `s14`, régime A, 27 cas | 0,548 | 0,556 | +0,05, non rempli |
| `s11` à `s14`, régime B, 32 cas | 0,602 | 0,596 | +0,03, non rempli, `s12` 0,340 → 0,272 |
| Micro-pentes, 24 cas | 0,538 | 0,563 | rempli |
| Banc, régime A, 42 cas | 0,733 | 0,733 | rempli |
| Banc, régime B, 47 cas | 0,531 | 0,531 | rempli |

**Rejeté**, sans danger mais presque sans effet là où il le fallait. `s14` p0 manque au régime A, sans valeur de départ. Code
dans le commit `184c734`, retiré ensuite. Le contrôle de sensibilité prévu n'a pas été fait, les deux essais étant rejetés.

**Bilan d'E018 à E020.** Quand un angle proche du reflet n'est vu que par quelques régions, elles sont tantôt des intruses (`s11`),
tantôt la seule preuve (`s07`). Les règles qui les ignorent réparent `s11` et cassent `s07`. Celles qui les gardent font l'inverse.
Le profil moyen, la médiane et une tête réentraînée butent tous là-dessus.

La mesure manque donc à la source. Part de la surface visible vue à moins de 7 degrés du reflet, calcul géométrique avec ombres
(maillage, caméras et LED seulement, `outils/diagnostics/couverture_reflets.py`).

| Cible | 8 vues actuelles du réseau | 8 vues choisies par reflets | 84 vues |
|---|---:|---:|---:|
| `s11` p0 | 0,40 | 0,51 | 0,52 |
| `s11` p20 | 0,23 | 0,44 | 0,47 |
| `s11` p40 | 0,44 | 0,59 | 0,63 |
| `s11` p60 | 0,53 | 0,72 | 0,74 |
| `s14` p20 | 0,30 | 0,45 | 0,47 |
| `s14` p40 | 0,39 | 0,48 | 0,52 |
| `s12` p0 | 0,19 | 0,24 | 0,25 |
| `s12` p40 | 0,55 | 0,59 | 0,63 |
| `s07` p0 | 0,50 | 0,57 | 0,57 |
| `s07` p30 | 0,68 | 0,73 | 0,75 |

Remplacer les vues réparties par ces vues a déjà été rejeté sur le banc (E010, réseau de 0,734 à 0,668). Les ajouter aux
huit vues réparties n'a pas été essayé. Une part de la surface, jusqu'à la moitié, reste hors de portée même avec 84 poses.

## Bibliographie

- [x] Grady (2006), *Random Walks for Image Segmentation*, IEEE TPAMI : diffusion harmonique exacte sur graphe a partir d'ancres certifiees, principe du maximum et solution globale unique.
- [x] Golub et Pereyra (1973), *The Differentiation of Pseudo-Inverses and Nonlinear Least Squares Problems Whose Variables Separate*, SIAM J. Numer. Anal. : projection variable analytique.
- [x] Oquab et al. (2023), *DINOv2 : Learning Robust Visual Features without Supervision*, TMLR : representation visuelle auto-supervisee utilisee en mode gele + adaptation DoRA dans la branche micro-relief.

## Prochaines etapes

Priorité après E020. Les erreurs qui dominent sur les scènes réalistes sont communes à toutes les poses.

1. Même matériau coupé en deux à rugosité égale (`s11`, `s14`). Cause trouvée (E018), trois familles de correctifs rejetées
   (E018 à E020). Essayer d'ajouter 4 à 8 vues choisies par reflets aux huit vues réparties, en comparant à autant de
   vues ajoutées sans ce choix. À décider d'abord, le nombre d'images admis.
2. Matériaux que seul le relief fin sépare (`s09`, `s10`, `s12`), sans dégrader les objets lisses (E013, E014).
3. Juger toute nouvelle règle sur les poses de `s09` à `s15`, dont les 84 poses sont rendues, et plus sur la seule pose 0.
4. Ne reprendre la pondération des votes d'E015 qu'une fois ces erreurs réduites.

Priorité après E012.

1. Rejouer la règle d'E012 sur `s11` à `s14` de `docs/eval-realistes-s09-s15.md`. Elle ne change rien sur `s09`, `s10` et
   `s15`, où la physique n'ajoute aucun groupe (E014).
2. Mettre à jour la copie du réseau au commit `323d036` et mesurer la chaîne complète sur le banc multi-poses.
3. Ajouter au simulateur des frontières situées dans des zones jamais vues près du reflet, cause commune des
   échecs de `s01` p20 et de la recoloration de `s03`.

Priorité après E009. Geler la règle et la vérifier sur d'autres scènes de développement avec
des rendus appariés à géométrie, éclairage et spéculaire constants. Séparer la sensibilité à
l'albédo de celle à l'erreur de reconstruction du diffus. Les étapes ci-dessous datent d'E002.

1. Faire auditer E002 (`feat/v2-grand-unifie`) par `@critic`.
2. Apres validation, fusionner `feat/v2-grand-unifie` en avance rapide dans `methode/hybride-unifie`, pousser et supprimer la branche de tache.
3. Executer la campagne de confirmation hors ligne sur Vulcan via `cluster/download_weights_login.sh` et `sbatch cluster/hybride_unifie_vulcan.sbatch`.
