# Suivi de la methode spectral-physique

Conformement a `AGENTS.md`, ce fichier suit les decisions, questions, sources bibliographiques, experiences, journal et prochaines etapes de `methode/spectral-physique`.

## Objectifs et invariants

- Methode 100 % CPU, 0 GPU, 0 reseau neuronal entraine, 0 VFM (pas de DINOv2 ni SAM).
- Conformite stricte au socle (`PROJET.md`) : P1, P4, P8, Q14, Q15, Q16 (100 % des pixels etiquetes).
- Zero routeur par nom de scene, zero constante liee au nombre ou a la position des 30 LED.
- Calibration hors banc uniquement sur `rock` et les deux spheres de calibration (`lambertian`, `specular`).
- Objets strictement fermes : `plate`, `straw_hat` et le lot `S30` (`30001..30999`).
- Anti-triche : `verite_open_count == 0` pendant la calibration et la prediction (`GARDE_VERITE`).
- Evaluation via `donnees.evaluation` (`gt_annote = (gt > 0) & (gt < 255)`, `f1_frontieres` sans filtre `purete.png`, `miou_symetrique`, `ari`).
- Modal CPU uniquement sur le profil `xelema` (plafond dur : 27,00 $ consommes, jamais `xelemasmurf2` ni `xelemasmurf`, jamais de GPU).

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-22 | Creation de la branche `methode/spectral-physique` depuis `main` (`1c22e9c`) avec trois briques decouplees (`decoupage`, `descripteurs`, `solveur`) | Garantir la modularite, la testabilite independante et la reutilisation du module de decoupage invariant `exr_v1` |
| 2026-12-22 | Lancer de rayons CPU via `embreex` uniquement et normales float32 par blocs | Eviter les OOM de `rtree` sur les maillages denses (8M a 28M de faces) |

## Questions

- [ ] Definition exacte de la transformation `exr_v1` sur `origin/fix/hybride-controle-permutation` et compatibilite avec la chromaticite speculaire Q14 (a confirmer par `scout-biblio`).
- [ ] Format et poses exactes de `banc_poses` (43 cas, 7 poses) sur `origin/exp/E010-vues-informatives`.
- [ ] Meilleur compromis entre sensibilite au micro-relief (`s09`, `s10`, `s12`, `sneakers`) et invariance sur les surfaces homogenes/usees (`rock`, `s04`, `s06b`, `s11`, `s12`).
- [ ] Calibration hors banc de la selection de K (P4) pour eliminer l'eclatement `K = 35..62` observe sur `ajustement-physique` (`s11`, `s12`, `s13`).

## Bibliographie

A completer par la veille `scout-biblio` (arXiv, CVPR, ICCV, SIGGRAPH, 3DV, EGSR, SIAM, TPAMI) sur :
- invariants photometriques multi-eclairages sans albedo et decoupage superpixels,
- factorisation BRDF non parametrique (NMF, VarPro, bases GGX/Rusinkiewicz) et micro-relief 2,5D spectral/anisotrope,
- clustering spectral tolerants a l'usure spatiale, cartes de diffusion, barrieres geodesiques, selection de K (MDL/BIC/eigengap) et diffusion harmonique.

## Experiences

(Les fiches E001, E002... sont ecrites avant chaque lancement avec hypothese falsifiable, critere de reussite/refutation, budget et liens bibliographiques.)

## Journal

### 2026-12-22 - coordinateur - `methode/spectral-physique`
- Fait : creation de la branche `methode/spectral-physique` depuis `main` (`1c22e9c`), creation du squelette `methode-spectral-physique/` (`pyproject.toml`, `README.md`, `TRACKER.md`, `src/spectral_physique/{__init__,types,garde}.py`, `tests/test_garde.py`).
- Verification Modal `xelema` : `credits = -14.08`, 0 conteneur actif.
- Reste : veille biblio et synthese des branches `origin/*`, plomberie OpenEXR/`embreex` + Volume Modal CPU `xelema`, implementation des 3 percees mathematiques, tests et Fast Dev Gate E001.

## Prochaines etapes

1. Veille bibliographique et extraction des briques exactes (`exr_v1`, `banc_poses`, plomberie `ajustement-physique`, `GARDE_VERITE`) depuis les branches `origin/*`.
2. Creation du Volume Modal CPU `matseg-spectral-cpu` sur `xelema` (HF `s00..s07` d8 + MARTINE autorises, caches/poses `s09..s15` d4 sans `verite/`).
3. Implementation des 3 percees : `decoupage.py`, `descripteurs.py`, `solveur.py` + `calibration.py` + `pipeline.py`.
4. E001 : Fast Dev Gate (validation Tier 0 prioritaire).
