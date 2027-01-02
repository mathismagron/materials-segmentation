"""Réunit les deux ajustements d'E263 dans `matieres_mesurees.json` : python -m labo.sim2.fusionner_mesures <ajuste_btf.json> <ajuste_merl.json>

Ce sont nos sept nombres par matière, pas les mesures elles-mêmes. Les métaux de MERL sont laissés de côté : leur teinte ne tient pas dans un seul F0."""
import json
import sys
from pathlib import Path

if __name__ == "__main__":
    T = json.loads(Path(sys.argv[1]).read_text())
    for n, x in json.loads(Path(sys.argv[2]).read_text()).items():
        if x["classe"] not in ("metal", "autre") and x["erreur"] < 0.1:
            T[f"merl-{n}"] = {**x, "classe": f"merl-{x['classe']}"}
    Path(__file__).with_name("matieres_mesurees.json").write_text(json.dumps(T, indent=0))
    print(len(T), "matières")
