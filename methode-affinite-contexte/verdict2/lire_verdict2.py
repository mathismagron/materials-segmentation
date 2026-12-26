"""Lit les 24 cas du second verdict gelé avec une des deux versions déjà figées, sans rien noter (E071).

Depuis `methode-affinite-contexte/`, avec `M` et `W` de `runs/env.sh` :
    python -m verdict2.lire_verdict2 t09|actuelle <sortie>
    python -m verdict2.lire_verdict2 t09|actuelle <sortie> --banc s14_polaroid_d4_p00_v8,...   contrôle sur des cas du banc
La version finale se lit avec `labo.gpu`. Le journal donne des nombres de groupes : il ne se montre pas.
"""

import argparse
import os
from pathlib import Path

from affinite_contexte import prediction
from affinite_contexte.entrainement import charger_reseau, empreinte

SCENES = [f"w{i:02d}" for i in range(1, 9)]
CAS = [f"{s}_d8_p{k:02d}_v8" for s in SCENES for k in (0, 24, 77)]
# poids, empreinte des seuls poids, puis la lecture attendue : décalage, côté de grille, décision, règle
VERSIONS = {
    "t09": ("M", "t09/champion.pt", "df4a2412a1c1", (1.5, None, "ancienne", "brut")),
    "actuelle": ("W", "retenu/poids.pt", "afc6183dab67", (0.5, 176, "deux_temps", "brut")),
}

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("version", choices=list(VERSIONS))
    p.add_argument("sortie", type=Path)
    p.add_argument("--banc", type=lambda x: x.split(","))
    a = p.parse_args()
    racine, fichier, somme, attendu = VERSIONS[a.version]
    poids = Path(os.environ[racine]) / fichier
    r = charger_reseau(poids)
    assert empreinte(poids) == somme and (r.decalage, r.cote, r.decision, r.regle) == attendu, "ce ne sont pas les poids figés"
    caches = Path(os.environ["M"]) / "caches" if a.banc else Path("runs/caches_verdict2")
    assert not a.sortie.exists(), f"{a.sortie} existe déjà"
    prediction.principal(poids, caches, a.sortie, [(c, 8) for c in a.banc or CAS])
