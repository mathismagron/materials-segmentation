# Relais, 31 décembre 2026 au soir

Pour l'agent qui prend la suite sur `exp/E230-autres-appareils`. Partir de `exp/E111-vers-sneakers`, pas fusionnée. Lire ensuite [`BILAN_NUIT5.md`](BILAN_NUIT5.md), les fiches E223 à E226 de [`TRACKER.md`](TRACKER.md), et l'étape 0 de [`VULCAN.md`](VULCAN.md).

**Où nous en sommes.** La chaîne figée `chaine_p9zq` marche sur les photos de MARTINE et sur des rendus qui les imitent. Sur un autre appareil elle échoue (`obj_18` à -0,01, t13 à 0,61). Deux causes trouvées, rien de réparé : des lampes derrière l'objet, que nos réseaux n'ont presque jamais vues, et des têtes DINOv3 qui disent trop facilement « même matière ».

## Rejouer la chaîne

```bash
git clone -b exp/E111-vers-sneakers https://github.com/mathismagron/materials-segmentation ~/depot && cd ~/depot/methode-affinite-contexte
export S=$HOME/s M=$HOME/s SIM2=$HOME/s W=$HOME/s/W P=$PWD/.venv/bin/python HF_HOME=$HOME/hf MATERIALS_SEG_DATA=$HOME/donnees PYTHONPATH=.:../donnees
uv sync -q --python 3.13   # puis les versions exactes : nuit5-e111/refaire_P9/versions.txt
$P -c "from huggingface_hub import snapshot_download as d; d('Xelema/materials-segmentation', repo_type='dataset', allow_patterns='nuit5-e111/chaine_figee/*', local_dir='$HOME/figee')"
mkdir -p $S/ok $S/journaux $S/e102/refs && ln -sfn $HOME/figee/nuit5-e111/chaine_figee/W $S/W
# les données de ces deux exemples
prendre() { mkdir -p $2; curl -sfL https://huggingface.co/datasets/Xelema/materials-segmentation/resolve/main/$1 | tar xf - -C $2; }; D=$MATERIALS_SEG_DATA
for x in commun d06_lanterne/d8 d06_lanterne/verite; do prendre dev2-affinite/$x.tar $D/dev2-affinite; done
prendre nuit5-e111/openillum_libre/obj_05_hedgehog.tar $D/openillum_libre; prendre openillumination/obj_05_hedgehog/verite.tar $D/openillumination
# des photos à la carte
GARDER=1 bash labo/reel/chaine.sh d06_lanterne labo/reel/chaine_p9zq.env dev2-affinite:d8:0,8,10,13,24,73,77,83:d06_lanterne
GARDER=1 bash labo/reel/chaine.sh obj_05_hedgehog labo/reel/chaine_p9zq.env openillum_libre:d8:$(seq -s, 0 21):obj_05_hedgehog
$P -m labo.reel.bilan_cartes essai=<dossier qui contient obj_05_hedgehog/3d> --objets obj_05_hedgehog --json note.json
```

Cinq à dix minutes par objet sur une L40S, avec un jeton Hugging Face qui a accepté la licence DINOv3. Poses de MARTINE et de Bonn : `labo/reel/poses.json`. `obj_18` demande `PREUVES_OUVERTES="chaine figee"`, et `--preuve` pour la note. **Sans carte graphique**, les avis gardés dans `nuit5-e111/mesures/` permettent de rejouer niveau, poids, zéro des têtes et vetos en quelques secondes. Commencer par là.

## Où sont les choses

Dépôt de données `Xelema/materials-segmentation`, sauf mention contraire.

| Quoi | Où |
|---|---|
| Poids et réglages de la chaîne | `nuit5-e111/chaine_figee/`. Autres versions : `nuit4-e111/poids`, `nuit5-e111/poids`, `*/tetes` |
| Scènes simulées | effacées, elles se refont : [`REFAIRE_P9.md`](REFAIRE_P9.md) |
| OpenIllumination, prêt à lire | `nuit5-e111/openillum_libre/`, et `openillum_libre_lampes_proches/`. Autre choix de lampes : `labo.reel.openillum libre <objet> --proches` |
| Trois scènes de `dev2` à lampes tout autour | `nuit5-e111/dev2_lampes_autour/` |
| Objets annotés | `dev2-affinite/`, `dev3-affinite/`, `martine/`, `openillumination/`, par le paquet `donnees/` |
| Scripts de la machine, tels quels | `nuit5-e111/scripts/scripts_machine.tar` |
| **Annotations privées d'`obj_16` et `obj_18`** | VPS, `~/matseg/preuves_privees/`. Aucun détail en ligne |
| Bonn, **interdit de publier** : UBO2014, UBOFAB19 | VPS, `~/matseg/donnees/{ubo2014,ubofab19,axf,axf_propre}`. Sinon `labo.sim2.mesurees telecharger`, `labo.sim2.tissus_axf telecharger` |
| `minotaur`, `buddha`, `Shoe`, `Moulage`, **interdit de publier** | VPS, `~/matseg/donnees/bonn2011` et `bonn2012`. Sinon `donnees.bonn2011`, `labo.reel.btf2012` |
| `d11_bougeoir`, licence à vérifier | VPS, `~/matseg/donnees/dev2-affinite` |

## Remonter une machine

Scripts dans `~/matseg/ovh111/` sur le VPS, récit dans son `ovhcloud.md`. **Les accès OVH expirent le 31 à 20:00 UTC, en demander de neufs.** `creer.py <heures> l40s` crée la machine et sa garde. Écrire la même heure dans `echeance.txt` et lancer `garde_vps.py`, seconde garde. Mettre l'adresse dans `ssh.sh`. Puis `installer.sh`, `donnees_machine.sh`, `base_machine.sh`, et `usine_machine.sh` pour fabriquer des scènes. `sync.sh <nom>` copie le code, un dossier par chantier. `fin.py` supprime et vérifie : une machine arrêtée reste facturée, 1,40 € HT de l'heure.

## Les pièges

- **Toujours un témoin rejoué de bout en bout.** Ne jamais comparer une carte neuve à une carte gardée en cours de mission.
- **Laisser toutes les poses sur le disque**, même pour n'en lire que huit : les vues voisines y sont choisies.
- **Le veto des métaux (`PIC=1`) coupe parfois un émail coloré** : la lanterne rejouée fait 0,54, et 0,87 sans lui.
- **Une bonne aire ne fait pas une bonne carte.** Juger sur les cartes, critère écrit avant.
- `straw_hat`, `dev3`, `obj_18` et `sneakers` sont lus, ils ne prouvent plus rien. Ne jamais ouvrir `verdict-affinite`, `verdict2-affinite`, ni les graines 30001 à 30999. Les cinq objets gardés d'OpenIllumination (04, 05, 13, 16, 18) ne vont jamais à l'entraînement.
- La chaîne écrit dans `$HOME/s` : deux essais en même temps demandent deux `HOME`. `sauver.sh` recopie les cartes sur le VPS et l'a rempli une fois, il est arrêté.

## Ce que j'essaierais en premier

1. **Recentrer les têtes et choisir les lampes, ensemble, sans rien apprendre.** Sur processeur : une même constante retirée à l'avis des têtes tient-elle nos objets et les peluches à lampes proches ? Un niveau commun, lui, ne marche pas (-1,5 fait perdre 0,05 chez nous).
2. **Trouver la preuve avant de régler** : un objet à plusieurs matières, d'un autre appareil, jamais lu.
3. **Vérifier que nos rendus reproduisent l'échec** avant de fabriquer 12 000 scènes. Ils ne le font qu'une fois sur trois. Je parierais sur de vraies fibres éclairées par derrière.
4. **Finir trois essais coupés** : la baleine à lampes proches, un second tirage de lampes tout autour sur `obj_18`, et le maillage reconstruit (ma première imitation était fausse).
