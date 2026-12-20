# Tracker de la methode reseau-voisinage

Suivi de la methode `Shared-PyrStencil-Multicut` (Blueprint 1 V1) : questions, decisions datees, journal, experiences,
bibliographie et prochaines etapes. Le socle commun est dans `PROJET.md` a la racine du depot et les regles dans
`AGENTS.md`. Les chemins locaux partent de `methode-reseau-voisinage/`.

## Etat au 2026-12-20

Initialisation de la branche `methode/reseau-voisinage` et de la branche de tache `feat/v1-socle-et-simu` pour
implementer et valider une V1 epuree sur CPU puis un smoke test court sur 1 L40S (Modal), afin de preparer le lancement
sur Vulcan (L40S).

## Questions ouvertes

- [ ] **S01.** Le debit du micro-simulateur F2 sur 1 L40S atteint-il le seuil minimal de 50 chartes/s (cible 150+) sans
      ecrire d'EXR sur disque ?
- [ ] **S02.** Un seul membre V1 entraine brièvement sur F2 depasse-t-il 0,85 d'AUC sur veines contre marche (T1) tout
      en gardant moins de 10 % de faux `J` sur imprimes vernis et trame noir/blanc (T2) et moins de 5 % de faux `J`/`C`
      haute confiance en bande aveugle (T3) ?
- [ ] **S03.** Sur `rock` d8 reel (T6 sur Vulcan), la calibration globale retrouve-t-elle le biais de 8 a 16 % des LED
      basses a 3 points pres ?
- [ ] **S04.** Quel gain apporte l'ajout des BRDF mesurees MERL `fp16` et d'un ensemble de 3 membres sur Vulcan par
      rapport a la V1 analytique a 1 membre ?

## Decisions

| Date | Decision | Raison |
|---|---|---|
| 2026-12-20 | Creation de la methode `reseau-voisinage` sur la branche `methode/reseau-voisinage`, implementant une V1 epuree du Blueprint 1 (`Shared-PyrStencil-Multicut`) | Eviter une architecture trop lourde au premier jet (1 membre `SetConv2D`, pas de RGL-EPFL, pas d'atlas `d4` complexe) tout en validant toutes les garanties physiques et mathematiques (F1, F2, oracle `D^2`, garde d'albedo en 2 temps) avant Vulcan |
| 2026-12-20 | Repli analytique propre dans `merl.py` lorsque les fichiers MERL ne sont pas encore presents sous `MATERIALS_SEG_DATA/materials/merl/`, et repli CPU GAEC + Kernighan-Lin dans `multicut.py` si `nifty` n'est pas installable sur Windows | Permettre tous les tests CPU sur Windows et le smoke test GPU sans dependance C++ bloquante, tout en restant extensible vers MERL et `RAMA`/`nifty` sur Linux/Vulcan |
| 2026-12-20 | Verification GPU courte et bornee sur Modal (1 L40S, max 30 min cumulees) uniquement pour mesurer le debit F2 et executer un mini-smoke test T1/T2/T3, le gros entrainement restant strictement reserve a Vulcan | Detecter et corriger tout defaut numerique ou physique avant l'acces au cluster Vulcan sans consommer le budget Modal en entrainement long |

## Journal

- **2026-12-20** (branche `feat/v1-socle-et-simu`) : creation de la branche de methode `methode/reseau-voisinage` depuis
  `main`, creation de la branche de tache `feat/v1-socle-et-simu`, mise en place du squelette (`pyproject.toml`,
  `types.py`, `README.md`, `TRACKER.md`, `runs/v1-socle-et-simu/PLAN.md`). En cours : implementation parallele des
  modules F1/modele/multicut, F2/donnees, evaluation/CLI/SLURM, puis revue croisee et verifications CPU et Modal.

## Experiences

### E001 : Validation CPU V1 (pytest, T0, overfit, T4, dry-run `rock` et `s03_croisement`)

- **Question** : la chaine V1 respecte-t-elle toutes les contraintes physiques (T0 : fuite diffuse <= 0,5 %, gains LED
  <= 2 %, zero etiquette double dans l'oracle `D^2`, Lemme F1-4 < 5 % sur imprimes vernis), optimise-t-elle sans NaN
  sur 1 mini-lot CPU, verifie-t-elle T4 (garde d'albedo en 2 temps + Multicut) et lit-elle `rock` et `s03_croisement`
  sans fuite `verite/` ?
- **Statut** : en preparation.

### E002 : Smoke test GPU borne sur Modal (1 L40S, debit F2 + T1/T2/T3)

- **Question** : quel est le debit reel et la VRAM du micro-simulateur GPU F2 sur 1 L40S, et un mini-entrainement
  (15 a 20 min max) valide-t-il les seuils T1 (AUC > 0,85 veines contre marche), T2 (< 10 % faux `J` imprimes vernis
  et trame noir/blanc) et T3 (< 5 % faux `J`/`C` haute confiance en bande aveugle) ?
- **Statut** : en preparation.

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

1. Terminer l'implementation et la revue croisee de la V1 sur `feat/v1-socle-et-simu`.
2. Valider E001 sur CPU et E002 sur 1 L40S Modal (<= 30 min cumulees).
3. Mettre a jour ce tracker et `README.md`, fusionner `feat/v1-socle-et-simu` dans `methode/reseau-voisinage`.
4. Demain sur Vulcan : telecharger `donnees/` sur le noeud de connexion vers `$SCRATCH`, soumettre
   `cluster/smoke_t0_t6.sbatch` puis `cluster/train_v1.sbatch`.
5. Proposer separement sur une branche `docs/...` partie de `main` l'ajout de `methode-reseau-voisinage/` dans le
   tableau Methodes de `PROJET.md`.
