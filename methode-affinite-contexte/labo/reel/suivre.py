"""Où en est un entraînement, en trois lignes : python labo/reel/suivre.py <journal.jsonl ou son dossier>

Lit le journal de `labo.apprendre` : la première ligne porte les options, puis une ligne tous les 100 pas."""

import json
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path


def lire(chemin):
    chemin = Path(chemin)
    if chemin.is_dir():
        chemin = chemin / "journal.jsonl"
    options, points, fini = {}, [], False
    for ligne in chemin.read_text(encoding="utf-8").splitlines():
        try:
            d = json.loads(ligne)
        except json.JSONDecodeError:  # ligne en cours d'écriture
            continue
        if "options" in d:  # une reprise repart d'ici
            options, fini = d["options"], False
        elif d.get("fin"):
            fini = True
        elif "perte" in d and "pas" in d:
            points = [p for p in points if p["pas"] < d["pas"]] + [d]
    return options, points, fini, datetime.fromtimestamp(chemin.stat().st_mtime)


if __name__ == "__main__":
    options, points, fini, quand = lire(sys.argv[1])
    total = int(options.get("pas_total", 0))
    if not points:
        print(f"pas 0/{total or '?'}\nperte : rien encore\nfin : inconnue (journal écrit à {quand:%H:%M:%S})")
        sys.exit()
    dernier, fenetre = points[-1], points[-10:]
    s = statistics.median(p["s_par_pas"] for p in fenetre) if "s_par_pas" in dernier else float("nan")
    perte = statistics.mean(p["perte"] for p in fenetre)
    avant = statistics.mean(p["perte"] for p in points[-20:-10]) if len(points) >= 20 else None
    if fini:
        fin = f"terminé à {quand:%H:%M}"
    elif total and s == s:
        heure = quand + timedelta(seconds=(total - dernier["pas"]) * s)
        fin = f"fin prévue à {heure:%H:%M}"
    else:
        reste = float(options.get("minutes", 0)) - dernier.get("min", 0)
        fin = f"fin prévue à {quand + timedelta(minutes=reste):%H:%M}"
    retard = (datetime.now() - quand).total_seconds()
    if not fini and s == s and retard > max(600, 300 * s):
        fin += f" MAIS rien d'écrit depuis {retard / 60:.0f} min"
    print(f"pas {dernier['pas']}/{total or '?'}")
    print(f"perte lissée {perte:.4f}" + (f" (avant {avant:.4f})" if avant is not None else ""))
    print(f"{s:.3f} s par pas, {fin}")
