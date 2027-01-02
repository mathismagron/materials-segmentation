#!/bin/bash
# Le juge de ressemblance sur nos objets de réglage : copies à une vue, puis `labo.jumeaux.juger`.   bash labo/jumeaux/ressemblance.sh <copies, ex A,D1,S1> <sortie.json>
c=$1; s=$2; L=$S/sonde_lu
$P - <<'PY'
import os, tarfile
from huggingface_hub import hf_hub_download as h
d = os.environ["MATERIALS_SEG_DATA"] + "/openillum_libre"
os.makedirs(d, exist_ok=True)
for o in ("obj_01_egg", "obj_09_ball", "obj_14_basketball"):
    if not os.path.exists(f"{d}/{o}"):
        tarfile.open(h("Xelema/materials-segmentation", f"nuit5-e111/openillum_libre/{o}.tar", repo_type="dataset", local_dir="/tmp/h")).extractall(d, filter="data")
        print(o)
PY
un() { o=$2; bash labo/jumeaux/sonder.sh "$@" --essais 200 > $S/journaux/ress_$o.txt 2>&1; grep "^ECHEC" $S/journaux/ress_$o.txt; }
un martine moka_pot d8 0,43,69,30,59,15,83,42 $c --pas 0.2
un martine rock d8 0,24,40,12,52,70 $c --pas 0.2
un martine plate d8 0,43,69,30,59,15 $c --pas 0.2
un bonn2012 Shoe d8 0,3,6,9,12,15,18,21 $c --pas 0.15
un bonn2011 minotaur d8 0,27,9,11,18,14,28,29 $c
for o in obj_01_egg obj_09_ball obj_14_basketball; do un openillum_libre $o d8 0,4,8,12,16,20 $c; done
$P -W ignore -m labo.jumeaux.juger $s --objets moka_pot,rock,plate,Shoe,minotaur,obj_01_egg,obj_09_ball,obj_14_basketball --copies $c --racine $L
