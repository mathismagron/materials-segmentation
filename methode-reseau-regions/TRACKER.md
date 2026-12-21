# Suivi de la methode `reseau-regions`

Ce fichier suit les questions, decisions, experiences, journal et prochaines etapes de `methode-reseau-regions/` selon les regles de [`AGENTS.md`](../AGENTS.md). Le socle commun est dans [`PROJET.md`](../PROJET.md).

## Questions

- [ ] **S1.** Un reseau neuronal physique sur graphe de regions de 2 mm (`RegionPhysGNN`) entraine sur un simulateur GPU a la volee leve-t-il le mur topologique de la V1 (`reseau-voisinage`) tout en depassant la fusion analytique E084 (`ARI moy = 0,537` a `V = 8`) sur les 6 scenes multi-materiaux et les 3 temoins homogenes ?
- [ ] **S2.** L'aveuglement strict de l'encodeur neuronal a l'albedo diffus (couple a une perte de coherence par recoloration) assure-t-il `|Delta ARI| <= 0,02` et `K = 3/3` sur `s03_croisement` recolore, meme avec un decoupage initial `geo_albedo` ?
- [ ] **S3.** Quel gain apporte l'hybridation explicite (affinites neuronales + divergence VarPro/Student-t4) par rapport au reseau purement neuronal ?
- [ ] **S4.** L'ajout des canaux de micro-pentes multi-echelles F1-4 (aveugles a la couleur) permet-il de segmenter `sneakers` en `d4` (`ARI >= 0,55`, `mIoU >= 0,50`, `mSym >= 0,40`, classe `255` exclue) sans degrader les surfaces lisses ni les imprimes ?

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-21 | Travailler directement sur un graphe de super-regions compactes de 2 mm (plutot que sur des tuiles 2D `64 x 64`) avec un encodeur par tranches angulaires (`B = 7` tranches de `theta_h`) et un GNN d'aretes sur le RAG | Evite tous les defauts de l'autopsie V1 (`geom_film` moyenne, perte de couverture angulaire par pixel, mur topologique du Multicut a garde positive) et exploite le plafond `A_max > 0,99` mesure en E084 |
| 2026-12-21 | Garder l'encodeur neuronal et le GNN strictement aveugles a l'albedo diffus, tout en testant `geo` et `geo_albedo` pour le decoupage initial des regions de 2 mm | Assure l'invariance exacte par recoloration P1 sur les scores de fusion tout en preservant la nettete des frontieres fines (`s02c`, `s03`, `s07_bol`) |
| 2026-12-21 | Simuler des graphes RAG 3D complets a la volee sur GPU avec les memes equations de mise en tranches a deux plis que l'extracteur reel (`0 Go` d'EXR Blender, aucune lecture de `banc-synthese/`) | Elimine l'ecart de representation entre entrainement et inference (biais d'estimation du diffus, censure par saturation, bande aveugle `V = 1`, derive continue `s06b`, cavites `s07_bol`) |
| 2026-12-21 | Remplacer le Multicut a garde positive par une agglomeration hierarchique RAG-1 ponderee par confiance + fusion non locale RAG-2 calibree uniquement sur `rock`, les deux spheres de calibration et des graphes homogenes synthetiques | Supprime le seuil topologique de 50 % d'aretes certifiees et stabilise la calibration dans `[0, 1]` |

## Journal

- **2026-12-21** (`feat/v1-neural-regions`, `neural-regions`) : creation de la branche `methode/reseau-regions` depuis `main` et de la branche de tache `feat/v1-neural-regions`. Initialisation de l'architecture et du paquet Python `reseau-regions`. Reste : implementer substrat photometrique, simulateur GPU, modele, solveur, tests, extraire les caches d8, entrainer la phase 1 sur Modal L40S et evaluer.

## Experiences

### E001 — Test de fumee Phase 1 (`RegionPhysGNN` V1, d8, `V = 8` et `V = 1`, ablation pur neuronal contre hybride)

- **Question** : un premier entrainement rapide (15 a 30 min sur L40S) du modele `RegionPhysGNN` sur graphes RAG 3D simules donne-t-il un signal fort sur les 6 scenes multi-materiaux d8 (`s01`, `s02c`, `s03`, `s06a`, `s07_bol`, `moka_pot`), les 3 temoins homogenes (`rock`, `s04`, `s06b`), les 2 spheres de calibration et la recoloration de `s03`, avec `verite_open_count = 0` ?
- **Statut** : en preparation.

## Bibliographie

- [x] `autopsie-v1.md` (`methode/reseau-voisinage`, commit `c562f01`) : liste des defauts V1 a ne pas repeter (mur Multicut, ombres portees, gains LED, dropout en inference, `geom_film`, double carre du bruit).
- [x] `e084-fusion-regions-denses.md` (`methode/ajustement-physique`, commit `9552ec7`) : validation du substrat 2 mm (`A_max > 0,99`) et limites du seuil calibre sur le maximum brut de `rock`.
- [x] `DEEP_DIVE_BLUEPRINTS.md` : barriere physique F1, micro-pentes lineaires F1-4, amortissement multi-rebonds noir/blanc, selection sous defaut de modele.

## Prochaines etapes

1. Implementer le substrat 2 mm, le garde `verite/`, le simulateur GPU, `RegionPhysGNN` et le solveur RAG-1/RAG-2.
2. Valider par tests unitaires (`pytest`) et verifier l'absence de fuite `verite/` et l'invariance P8.
3. Extraire les caches `.npz` d8 localement, les televerser sur le volume Modal `matseg-regions-data` et lancer le debug T4 puis l'entrainement Phase 1 L40S.
4. Evaluer la phase 1 (pur neuronal contre hybride VarPro, `geo` contre `geo_albedo`, `V = 8`, `V = 1`, recoloration `s03`, spheres de calibration) et soumettre a revue.
