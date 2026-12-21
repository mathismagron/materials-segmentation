# Methode `hybride-unifie` (Diffusion harmonique certifiee V=1 et V=8 + Fusion modulaire)

Solveur hybride unifie en deux etapes sur graphe de surfels `1,6 mm` (prototype CPU zero jeu
d'entrainement, zero depense GPU Modal, strictement P8, invariance algebrique P1 a la recoloration
diffuse, couverture Q16 de 100 % et garde anti-fuite `GARDE_VERITE` permanente).

## Principe

1. **Etape 1 : Decouverte photometrique certifiee des coeurs par profils angulaires apparies** :
   - Soustraction du diffus Lambertien direct hors-reflet (`rho_dir * nl`, avec repli pole avant en
     `V = 1`) et compensation douce de raccourcissement (`0,5 + 0,5 * nv`).
   - Statistiques suffisantes de l'exces speculaire logarithmique (`log1p(exc / 0,015)`, plafond
     dynamique `1,00`) sur 8 tranches `theta_h` appariees (`[0, 2, 4, 7, 11, 16, 22, 29, 37] deg`).
   - Chromaticite speculaire Q14 strictement non saturee (`I_max < 0,80`, `sat_frac <= 0,001`,
     `exc < 0,75`), symetrique en `(R, V, B)` (`||chroma||_2`, 100 % P1) et protegee par une garde
     de coherence multi-LED (`cc / n >= 1,30`) eliminant les artefacts sur une seule LED tout en
     preservant l'or (`s06a`) et la valve en laiton (`moka_pot`).
   - RAG spatial net suivi d'une consolidation macroscopique par decalage angulaire rigide 1D
     (`+-1,9 deg`, absorbant la discretisation de normale des facettes `s04` et surfaces courbes)
     et test de continuite de frontiere sur bande lisse exigeant la tranche discriminante `b_star`
     (absorbe les rampes continues `sphere_lambertian` et veines `s06b` en `K = 1` sans effacer les
     sauts discrets de materiaux).
   - Seuil unique `tau_merge` calibre strictement hors banc sur `{rock, sphere_lambertian, sphere_specular}`.
2. **Etape 2 : Diffusion harmonique de Dirichlet exacte dans la bande aveugle (`gamma == 0`)** :
   - Resout `(L_W + diag(gamma + 1e-7)) U = diag(gamma + 1e-7) P_anc` en quelques millisecondes sur CPU.
   - Ancrage fort (`gamma = 40`) sur les coeurs photometriques certifies et `gamma == 0` strict dans
     la bande aveugle (zero ecran de Yukawa, propagation harmonique exacte jusqu'aux plis geometriques
     et frontieres de contraste P1 symetrique en RVB).
   - Interface modulaire `fusion.py` (`ext_edge_prob`, `ext_anchor_logits`) prete pour la Partie B
     (`RegionPhysGNN` + `dino_relief.api` sur `sneakers` d4).

## Etat (2026-12-21, branche `feat/v1-hybride-unifie`)

- **Ce qui marche (Jalon 1 Partie A CPU, `verite_open_count == 0`, `$0,00` Modal, `7/7` pytest PASS)** :
  - **Vue unique `V = 1` (tous les objectifs North Star `V = 1` depasses)** : `ARI6 = 0,665`
    (`>= 0,65`), `mIoU6 = 0,684`, `mSym6 = 0,684`, `moka_pot K = 3/3 ARI = 0,967` (`>= 0,82`,
    `alu = 0,994`, `plastique = 0,959`, `laiton = 0,645`), `s01 K = 2/2 ARI = 0,934` (`>= 0,85`),
    `s07_bol K = 2/2 ARI = 0,919`, `s03 ARI = 0,705` (`|Delta ARI| = 0,0000` apres recoloration),
    `5/5` homogenes `K = 1/1` (`sep_spheres = 2,163 = 4,28 * tau_merge`).
  - **Multi-vues `V = 8` (sans aucun entrainement)** : `ARI6 = 0,703`, `mIoU6 = 0,741`,
    `mSym6 = 0,741`, `F1_b1 = 0,658`, `5/5` homogenes `K = 1/1` (`sep_spheres = 1,752 = 2,77 * tau_merge`),
    `moka_pot K = 3/3 ARI = 0,941` (`mSym = 0,964`, `alu = 0,989`, `plastique = 0,918`,
    `laiton = 0,986`), `s06a K = 5/5 ARI = 0,786` (`acier = 0,726`, `or = 0,745`),
    `s01 K = 2/2 ARI = 0,912`, `s03 ARI = 0,945` (`|Delta ARI| = 0,0000` apres recoloration).
  - Script SLURM Vulcan hors ligne `cluster/hybride_unifie_vulcan.sbatch` pret (LF force, sans `uv`,
    sans `rtree`, sans `eigvalsh` GPU).
- **Ce qui reste a faire (Partie B)** :
  - `s07_bol` en `V = 8` (`ARI = 0,071`, la paroi exterieure fusionnant avec l'interieur au seuil
    `tau_merge = 0,633`), `s02c_bande` (`bande = 0,410` en `V = 8`, 100 % dans la bande aveugle en `V = 1`)
    et bande minoritaire `g1` de `s03` (`K = 2/3`).
  - Fusion modulaire Partie B avec `RegionPhysGNN` (`methode/reseau-regions`) et `dino_relief.api`
    (`methode/dino-microrelief`) pour fermer `sneakers` d4 (actuellement `ARI = 0,124` en photometrie
    seule) et les derniers ecarts `V = 8`.

## Commandes

Depuis `methode-hybride-unifie/` (avec `MATERIALS_SEG_DATA` defini, par exemple `D:\materials-seg-data`) :

```powershell
uv sync --python 3.13
uv run pytest -v
uv run python -u -m hybride_unifie.cli extraire --cache-dir runs/cache --n-vues 8 --avec-recoloration --avec-sneakers
uv run python -u -m hybride_unifie.cli extraire --cache-dir runs/cache --n-vues 1 --avec-recoloration --avec-sneakers
uv run python -u -m hybride_unifie.cli tout --cache-dir runs/cache --sortie runs/m1_final --vues 8 1
```

Sur Vulcan (noeud de calcul hors ligne, depuis `methode-hybride-unifie/`) :

```bash
sbatch cluster/hybride_unifie_vulcan.sbatch runs/vulcan_m1
```
