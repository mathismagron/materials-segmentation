# Relais, 31 décembre 2026 au soir

Pour l'agent qui prend la suite sur `exp/E230-autres-appareils`. Partir de `exp/E111-vers-sneakers`, pas encore fusionnée. Lire ensuite [`BILAN_NUIT5.md`](BILAN_NUIT5.md), puis E223 à E226 dans [`TRACKER.md`](TRACKER.md), puis l'étape 0 de [`VULCAN.md`](VULCAN.md).

**Où nous en sommes.** La chaîne figée `chaine_p9zq` marche sur les photos de MARTINE et sur des rendus qui les imitent. Sur un autre appareil elle échoue (`obj_18` à -0,01, t13 à 0,61). Deux causes : des lampes derrière l'objet, que nos réseaux n'ont presque jamais vues, et des têtes DINOv3 qui disent trop facilement « même matière ». Rien n'est réparé.

## Rejouer la chaîne

```bash
git clone -b exp/E111-vers-sneakers https://github.com/mathismagron/materials-segmentation ~/depot && cd ~/depot/methode-affinite-contexte
uv sync -q --python 3.13 && uv pip install -q -r <versions.txt, voir le tableau>
export S=$HOME/s P=$PWD/.venv/bin/python W=$HOME/s/W M=$HOME/s SIM2=$HOME/s HF_HOME=$HOME/hf MATERIALS_SEG_DATA=$HOME/donnees PYTHONPATH=.:../donnees
$P -c "from huggingface_hub import snapshot_download as d; d('Xelema/materials-segmentation', repo_type='dataset', allow_patterns='nuit5-e111/chaine_figee/*', local_dir='$HOME/figee')"
mkdir -p $S/ok $S/journaux $S/e102/refs && ln -sfn $HOME/figee/nuit5-e111/chaine_figee/W $S/W
# un objet, de ses photos à sa carte, sans vérité. Jeton Hugging Face avec la licence DINOv3 acceptée
GARDER=1 bash labo/reel/chaine.sh d06_lanterne labo/reel/chaine_p9zq.env dev2-affinite:d8:0,8,10,13,24,73,77,83:d06_lanterne
GARDER=1 bash labo/reel/chaine.sh obj_18_fabric_hat labo/reel/chaine_p9zq.env openillum_libre:d8:$(seq -s, 0 21):obj_18_fabric_hat
# noter une ou plusieurs cartes, chacune dans <dossier>/<objet>/3d
$P -m labo.reel.bilan_cartes nom=<dossier> --objets d06_lanterne --json note.json
```

Cinq à dix minutes par objet sur une L40S. Les poses des objets de MARTINE et de Bonn sont dans `labo/reel/poses.json`. `obj_16` et `obj_18` demandent `PREUVES_OUVERTES="chaine figee"`, et `--preuve` pour la note.

**Sans carte graphique** : les avis sont gardés (`nuit5-e111/mesures/`, mode d'emploi dans son `README.md`). Niveau, poids, zéro des têtes et vetos se rejouent en quelques secondes. Commencer par là.

## Où sont les choses

Dépôt de données `Xelema/materials-segmentation`, sauf mention contraire.

| Quoi | Où |
|---|---|
| Poids de la chaîne, réglages, empreintes | `nuit5-e111/chaine_figee/`. Autres versions : `nuit4-e111/poids`, `nuit5-e111/poids`, `*/tetes` |
| Scènes simulées | effacées, elles se refont : [`REFAIRE_P9.md`](REFAIRE_P9.md), recettes dans `nuit5-e111/scenes/` |
| Objets d'OpenIllumination, prêts à lire | `nuit5-e111/openillum_libre/`, et avec leurs lampes proches `openillum_libre_lampes_proches/`. À refaire pour un autre choix de lampes : `labo.reel.openillum libre <objet> --proches` |
| Trois scènes de `dev2` à lampes tout autour | `nuit5-e111/dev2_lampes_autour/` |
| Objets de développement | `dev2-affinite/`, `dev3-affinite/` (lu, usé), `martine/`. Paquet `donnees/` du dépôt pour les prendre |
| Annotations publiques | avec chaque objet, `verite.tar`. Peluches : `openillumination/` |
| **Annotations d'`obj_16` et `obj_18`, privées** | sur le VPS, `~/matseg/preuves_privees/`. Ni GitHub, ni Hugging Face, aucun détail en ligne |
| Scripts de la machine, tels quels | `nuit5-e111/scripts/scripts_machine.tar`, versions des bibliothèques `nuit5-e111/refaire_P9/versions.txt` |

**Ce que la licence interdit de publier** :

- Matières mesurées de Bonn (UBO2014, UBOFAB19) : copie sur le VPS, `~/matseg/donnees/{ubo2014,ubofab19,axf,axf_propre}`. Sinon `labo.sim2.mesurees telecharger` et `labo.sim2.tissus_axf telecharger`.
- `minotaur`, `buddha` (photos) : `donnees.bonn2011`. `Shoe`, `Moulage` : `labo.reel.btf2012`. Copies sur le VPS, `~/matseg/donnees/bonn2011` et `bonn2012`.
- `d11_bougeoir` (licence du modèle à vérifier) : `~/matseg/donnees/dev2-affinite` sur le VPS.
- DMS, DuMaS et DINOv3 : commandes dans `REFAIRE_P9.md`.

## Remonter une machine

Tout est dans `~/matseg/ovh111/` sur le VPS (`ovhcloud.md` raconte les essais). **Les accès OVH de cette mission expirent le 31 à 20:00 UTC : en demander de neufs.**

1. `creer.py <heures> l40s` : une L40S `l40s-90`, avec une garde qui la supprime à l'heure dite. Mettre la même heure dans `echeance.txt` et lancer `garde_vps.py` en service utilisateur : seconde garde.
2. Mettre l'adresse de la machine dans `ssh.sh` et `hf.sh`. Puis `installer.sh`, `donnees_machine.sh`, `base_machine.sh`, et `usine_machine.sh` seulement pour fabriquer des scènes. Environ une heure en tout.
3. `sync.sh <nom>` copie le code vers `~/a_<nom>`. Une copie par chantier, jamais deux chantiers dans la même.
4. À la fin, `fin.py` supprime et vérifie. **Une machine arrêtée reste facturée.** 1,40 € HT de l'heure.

## Les pièges

- **Laisser toutes les poses sur le disque**, même pour n'en lire que huit : les vues voisines sont choisies parmi elles. J'ai tiré une fausse conclusion sur la finesse pour l'avoir oublié.
- **Toujours un témoin rejoué de bout en bout.** Ne jamais comparer une carte neuve à une carte gardée en cours de mission.
- **Le veto des métaux (`PIC=1`) est fragile.** Sur une relecture neuve, il coupe l'émail peint de la lanterne en deux (0,54 au lieu de 0,87 sans lui).
- **Une bonne aire ne fait pas une bonne carte.** Juger sur les cartes, avec un critère écrit avant.
- `straw_hat`, `dev3`, `obj_18` et `sneakers` sont lus : aucun ne prouvera plus rien. Ne jamais ouvrir `verdict-affinite`, `verdict2-affinite`, ni les graines 30001 à 30999.
- Rien à l'entraînement qui ressemble à un objet annoté. Les cinq objets d'OpenIllumination gardés n'y vont jamais.
- `labo.reel.moyenner` peut remplir la mémoire. Le découpage de `chaine.sh` lit `$HOME/s` : deux essais en même temps demandent deux `HOME`.
- Commits en minuscules, sans mention d'outil. Seul `methode-affinite-contexte/` change. `sauver.sh` recopie les cartes sur le VPS toutes les 30 minutes : il l'a rempli une fois.

## Ce que j'essaierais en premier

1. **Recentrer les têtes et choisir les lampes, ensemble, sans rien apprendre.** Sur processeur d'abord, avec les mesures gardées : une constante retirée à l'avis des têtes, la même partout, tient-elle nos objets **et** les trois peluches à lampes proches ? Le niveau, lui, ne peut pas être commun (-1,5 fait perdre 0,05 chez nous).
2. **Trouver la preuve avant de régler** : un objet à plusieurs matières, d'un autre appareil, jamais lu. Sans lui, tout ce qui suit n'est que du développement.
3. **Vérifier que nos rendus reproduisent l'échec** avant de fabriquer 12 000 scènes. Aujourd'hui ils ne le font qu'une fois sur trois. Je parierais sur de vraies fibres éclairées par derrière.
4. **Deux essais restés sans réponse** : la baleine à lampes proches, et un second tirage de lampes tout autour sur `obj_18`. Aussi le maillage reconstruit, dont ma première imitation était fausse.
