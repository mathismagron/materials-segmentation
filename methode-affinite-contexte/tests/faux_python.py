"""Un faux python pour `labo/reel/chaine.sh` : il note ses arguments dans `$NOTE` et pose les fichiers que l'étape aurait écrits. Ni carte, ni données, ni torch."""

import json
import os
import re
import sys
from pathlib import Path

A = sys.argv[1:]
if "-c" in A:
    i = A.index("-c")
    sys.argv = ["-c", *A[i + 2:]]
    exec(A[i + 1])
    sys.exit()
S, objet, poses = os.environ["S"], os.environ["OBJET"], os.environ["POSES"].split(",")
with open(os.environ["NOTE"], "a", encoding="utf-8") as f:
    f.write(json.dumps({"args": A, "env": {k: os.environ[k] for k in ("LAMPES_ANGLE", "LAMPES_MIN", "JETONS") if k in os.environ}}) + "\n")
if os.environ.get("CASSER") and os.environ["CASSER"] in A:
    sys.exit("panne voulue")
A = A[A.index("-m") + 1:]
module, cas = A[0], [f"{objet}_d8_p{int(p):02d}_v8" for p in poses]
option = lambda n, d=None: next((A[i + 1] if x == n else x.split("=", 1)[1] for i, x in enumerate(A) if x == n or x.startswith(n + "=")), d)


def poser(dossier, noms):
    Path(dossier).mkdir(parents=True, exist_ok=True)
    for n in noms:
        (Path(dossier) / n).write_text("x")


carte = lambda racine: poser(Path(racine) / objet / "3d", [f"{c}.npz" for c in cas] + [f"{objet}_surface.npz"])
niveau = lambda x: f"@{float(x):g}" if float(x) else ""
if module == "labo.refs":
    poser(A[1], [f"{c}__0.pt" for c in cas])
elif module == "labo.lampes" or module == "labo.pbr_lampes" and A[1] == "lire":
    poser(A[3], [f"{c}__0.npz" for c in cas])
elif module == "labo.envers":
    poser(A[3] if A[1] == "mesurer" else A[4], [f"{c}__0.{'npy' if A[1] == 'mesurer' else 'pt'}" for c in cas])
elif module in ("labo.tete_lampes", "labo.tete_fine"):
    poser(A[3], [f"{c}__0.npz" for c in cas])
elif module == "labo.gpu":
    poser(Path(A[1]) / "lectures", [f"{c}.pt" for c in cas])
elif module == "labo.exporter_z":
    poser(A[2], [f"{c}__0.npz" for c in cas])
elif module == "labo.pieces3d":
    {"masques": lambda: poser(A[2], [f"{c}_base.npz" for c in cas]), "preparer": lambda: poser(A[2], [f"{objet}.pt"]), "decouper": lambda: poser(Path(A[4]) / objet / "3d", [f"{objet}_surface.npz"])}[A[1]]()
elif module == "labo.sombre":
    poser(*(A[3], [f"{c}__0.npz" for c in cas]) if A[1] == "photos" else (A[4], [f"{objet}.npz"]))
elif module == "labo.pbr_lampes":
    poser(A[4], [f"{objet}.npz"])
elif module in ("labo.trame", "labo.pic"):
    poser(A[3], [f"{objet}.npz"])
elif module == "labo.reunir":
    plus = "".join((f"_contact{float(option('--contact', 0)):g}" if float(option("--contact", 0)) else "", f"_trame{float(option('--trame').rpartition(':')[2]):g}" if option("--trame") else "", f"_plus{float(option('--plus').rpartition(':')[2]):g}" if option("--plus") else "", "_pic" if "--pic" in A else "", "_lisse" if "--lisse" in A else "", "_serre" if "--serre" in A else ""))
    poser(Path(A[4]) / "mesures" / option("--essai"), [f"{objet}.pt"])
    poser(option("--nappes"), [f"{objet}.pt"])
    carte(Path(A[4]) / (option("--essai") + plus + niveau(option("--niveaux"))))
elif module == "labo.reel.pile":
    r = json.loads(Path(A[1]).read_text(encoding="utf-8"))[option("--essais")]
    assert set(r) == {"poids", "zero"}
    carte(Path(A[2]) / (option("--essais") + niveau(option("--decalages"))))
elif module == "labo.reel.frontieres":
    source = Path(S) / "cartes" / re.sub(":", "/", A[2], count=1)
    assert (source / objet / "3d").exists(), source
    carte(Path(S) / "cartes" / A[3] / source.name)
elif module == "labo.reflets":
    source = Path(S) / "cartes" / re.sub(":", "/", A[1], count=1)
    assert (source / objet / "3d").exists(), source
    carte(Path(S) / "cartes" / A[2] / source.name)
else:
    sys.exit(f"étape inconnue du faux python : {A}")
