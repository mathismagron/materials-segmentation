# Refaire P9 ailleurs

P9 est la tête visuelle la plus utile de la chaîne figée (`chaine_p9zq`). Ce document dit de quoi elle est faite, où c'est rangé, et ce qui a été vérifié le 2026-12-31. Il vaut aussi pour P9b, qui ne change que la graine (22 au lieu de 21).

## Ce qui a été vérifié

- **Les listes de modèles 3D se refont à l'identique.** `python -m labo.sim2.modeles <dossier> --n 3000`, relancé depuis zéro sur Objaverse, redonne les 3 000 mêmes modèles que la liste gardée.
- **Aucun modèle ne manque.** Les 1 742 modèles cités par les recettes de P9 sont tous dans les trois listes.
- **Le code de chaque lot est retrouvé.** Chaque recette porte l'empreinte du code qui l'a faite. Les huit empreintes correspondent à huit commits du dépôt, tous poussés (tableau plus bas). Le code d'apprentissage de P9 et de P9b est celui du commit `9f1cc71`, fichier pour fichier.
- **Trente scènes refaites, 29 identiques à leur recette** : trois par lot, avec le code du commit de ce lot. Même modèle, mêmes matières, mêmes tuiles, même taille de pixel, même nombre de lampes. La trentième (vD1, graine 20008) prend un autre modèle 3D qu'à l'époque. Sans doute un fichier absent de la machine ce jour-là, non vérifié. Sur dix lots, il faut donc s'attendre à quelques pour cent de scènes différentes.
- **Ce que ce test ne compare pas** : les pixels. Les photos simulées d'origine ont été effacées faute de place, seules leurs recettes restent.
- **Un piège trouvé en le faisant** : le tirage lit les modèles 3D en route. Il faut les 3 000 fichiers d'Objaverse sur le disque (environ 20 Go) avant de lancer un lot, et avant `labo.sim2.banque --imprimes 500`, sinon les tirages changent ou les motifs manquent.
- **Pas vérifié** : un réapprentissage complet. Il prend 6 h 30 de L40S, et la carte ne rend pas deux fois exactement les mêmes nombres. Il faut s'attendre à une tête équivalente, pas identique : P9 et P9b, qui ne diffèrent que par la graine, donnent ensemble la chaîne figée, et une troisième graine fait baisser la note de développement (E192).

## Les ingrédients

Sur Hugging Face, dépôt `Xelema/materials-segmentation`. Les chemins partent de sa racine.

| Quoi | Où | Peut se republier |
|---|---|---|
| Poids de P9, P9b | `nuit5-e111/chaine_figee/W/fines/`. Empreintes : P9 `e10886ed291a71ba`, P9b `bdcb1435317b64a7` | oui, usage non commercial (DMS) |
| Poids de départ | L12 : `nuit5-e111/tetes/L12_coloris.pt`. Relief : `nuit4-e111/trame/mm1_prototype.pt` | oui, même réserve |
| Recettes des scènes, une ligne par scène | `nuit5-e111/scenes/<lot>_recettes.jsonl` | oui |
| Liste exacte des 18 733 lectures apprises | `nuit5-e111/scenes/liste_P9.json` | oui |
| Lectures écartées (modèles interdits) | `nuit5-e111/reglages/scenes_ecartees_v3.json` | oui |
| Modèles 3D d'Objaverse | listes avec auteur, page et licence : `surface-e085/modeles/decoupes_modeles.json` et `pieces_modeles.json` (CC BY et CC0). Se retéléchargent d'Objaverse | la liste oui, les modèles sous leur licence |
| Chaussures de TexVerse | `nuit5-e111/refaire_P9/chaussures_modeles.json`, 100 modèles, rôles des pièces dans `labo/sim2/texverse.json` | la liste oui |
| Tuiles de texture (ambientCG, CC0) | `simulateur-e076/textures/tuiles.tar.zst` | oui |
| Banque de tuiles | se refait par `python -m labo.sim2.banque`, puis `--imprimes 500` | oui |
| Listes d'images de DMS et de DuMaS | `nuit5-e111/refaire_P9/dms_liste.json`, `dumas_liste.json`, `dumas_validation.json` | les noms oui, pas les images |
| Séries de coloris de RoboCloth | `resultats/series_coloris.json` | oui (CC BY 4.0) |
| Versions des bibliothèques | `nuit5-e111/refaire_P9/versions.txt`. Python 3.13.18, torch 2.16.0, transformers 4.57.6, mitsuba 3.10.0, pilote 580.178.04 | oui |

## Ce qui ne se republie pas, et comment le redemander

| Données | Licence | Comment les reprendre |
|---|---|---|
| UBOFAB19, 377 tissus mesurés à Bonn | recherche seulement | `python -m labo.sim2.tissus_axf telecharger`, depuis https://cg.cs.uni-bonn.de/data/bonn-svbrdf-database, puis `nettoyer` et `fiches` |
| UBO2014, matières mesurées à Bonn | recherche seulement | `python -m labo.sim2.mesurees telecharger`, depuis https://cg.cs.uni-bonn.de/btf/UBO2014/ |
| DMS, 8 000 photos | étiquettes CC BY-NC 4.0, photos d'Open Images CC BY 2.0 | `python -m labo.tete_visuelle donnees <dossier> --images 8000 --validation 400` |
| DuMaS, 8 000 images | Adobe Research, non commerciale | `python -m labo.dumas <dossier> --images 8000 --validation 400` |
| RoboCloth, 500 tissus | CC BY 4.0, mais 3 à 8 Go par tissu | `python -m labo.robocloth telecharger <dossier> --ids train --photos 14` ne prend que les photos utiles |
| DINOv3 ViT-H+/16 et ViT-L/16 | licence de Meta à accepter sur Hugging Face | se télécharge tout seul avec un jeton qui l'a acceptée |

Si l'un de ces sites ferme, P9 ne se refait plus à l'identique. Les poids, eux, restent.

## Les lots, et le code de chacun

Le dossier `labo/` à prendre est celui du commit indiqué. Un autre commit peut tirer d'autres scènes avec les mêmes graines.

| Lot | Poids dans le tirage | Commande de `labo.sim2.produire` | Commit |
|---|---|---|---|
| rcS | 3 | montages de vrais tissus : `labo.robocloth monter <robocloth> <sortie> --n 4000 --lampes 6 --graine 5 --blancs 0.2 --origine 0.6 --series series_coloris.json` | `16c4dd2` |
| vR3 | 2 | `--loi v4 --graines 10500-11699 --famille chaussure_vraie` | `56de659` |
| vB2 | 1,5 | `--loi v4 --graines 14000-14399 --refs 4 --famille chaussure_vraie` | `491f853` |
| vM2 | 1 | `--loi v4+vrais/A --graines 8000-8899 --famille chaussure_vraie` | `ebe26d3` |
| vS1 | 1,5 | `--loi v4+souples/A --graines 9000-9599 --famille chaussure_vraie` | `aec20d7` |
| vN1 | 1,5 | `--loi v5 --graines 20000-20599` | `0c95739` |
| vD1 | 2 | `--loi v4-chaussures --graines 20000-20599` | `8071497` |
| vA1 | 1 | `--loi v4 --graines 6000-7499` | `78d3df9` |
| vB1 | 1 | `--loi v4+mesurees/B --graines 12000-12699 --refs 4` | `491f853` |
| sB1 | 1 | `--loi v3+souples/B --graines 50000-51199` | `5680111` |
| mB1 | 2,5 | `--loi v3+mesurees/B --graines 53000-54499` | `5680111` |

Options communes : `--refs 2 --tasser --brut 0 --lampes 6 --spp 64,48`, sauf pour sB1 et mB1, sans `--spp`. Certains lots se sont arrêtés avant la fin de leurs graines : la recette, et non la plage, dit quelles scènes ont servi. Environ 1 500 à 3 000 scènes par heure sur une L40S.

## Dans l'ordre

```bash
# 1. les ressources du simulateur, dans $S (voir l'entête de chaque module)
python -m labo.sim2.modeles $S/glb --n 3000            # ou les listes gardées, puis télécharger
python -m labo.sim2.mesurees telecharger; python -m labo.sim2.tissus_axf telecharger
python -m labo.sim2.banque; python -m labo.sim2.banque --imprimes 500
# 2. les photos vraies
python -m labo.tete_visuelle donnees $D/dms --images 8000 --validation 400
python -m labo.dumas $D/dumas --images 8000 --validation 400
python -m labo.robocloth telecharger $D/robocloth --ids train --photos 14
# 3. les lots du tableau, chacun avec son commit, dans $S/scenes/<lot>, puis leur liste
python -m labo.lampes lister $S/fine/P9.liste.json $S/scenes/rcS $S/scenes/vR3 ...
# 4. l'apprentissage, au commit 9f1cc71, 12 000 pas, 6 h 30 : commande entière dans VULCAN.md, section « Commandes »
```

**À corriger avant de refaire** (« Avant tout calcul : l'audit des formes » dans `VULCAN.md`) : des scènes de chaussures de la marque de `sneakers` étaient dans ces lots. Elles sont écartées par `scenes_ecartees_v3.json`, qu'il faut donner à `--sans_reserve`.
