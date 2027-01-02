#!/bin/bash
# Les 100 matières de MERL (Zenodo, CC BY-SA 4.0), puis l'ajustement d'E263.   bash cluster/merl.sh <dossier> <sortie.json>
set -e; d=$1; mkdir -p $d
[ -f $d/ok ] || { curl -sfL --retry 3 https://zenodo.org/api/records/8101681/files/BRDFDatabase.zip/content -o /tmp/merl.zip
python - $d <<'PY'
import sys, zipfile
z = zipfile.ZipFile("/tmp/merl.zip")
n = [x for x in z.namelist() if x.endswith(".binary") and ".." not in x and not x.startswith("/")]
print(len(n), n[:3])
for x in n:
    z.extract(x, sys.argv[1])
PY
touch $d/ok; rm -f /tmp/merl.zip; }
python -m labo.jumeaux.ajuster merl $d $2
