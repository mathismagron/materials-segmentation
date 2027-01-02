"""La place des flashs de Bonn 2011 (E278).

    python -m labo.jumeaux.lampes_bonn table <objet> <xml des appareils> <sortie.json>       sans carte : la place de chaque flash pour les quatre combinaisons de signes
    python -m labo.jumeaux.lampes_bonn juger <table.json> <objet> [pose,...]                 un mat pur contre les photos, pour chaque combinaison

`donnees.bonn2011` pose chaque flash à (+x, +y) du centre de son appareil, dans un repère OpenCV où y descend. La notice donne des mesures prises sur l'appareil, sans dire le sens des axes.
Le juge ne lit aucune vérité : par pixel un albédo, par photo rien d'autre, et l'écart médian en logarithme entre la photo et ce mat.
"""

import json
import sys
from pathlib import Path

import numpy as np

SIGNES = {"+x+y": (1, 1), "+x-y": (1, -1), "-x+y": (-1, 1), "-x-y": (-1, -1)}


def table(objet, xml, sortie):
    from donnees.bonn2011 import FLASH, cameras

    cams = cameras(Path(xml).read_text(encoding="utf-8", errors="replace"))
    d = json.loads((Path(__import__("os").environ["MATERIALS_SEG_DATA"]) / "bonn2011" / objet / "objet.json").read_text(encoding="utf-8"))
    num = list(cams)
    F = np.array([cams[n]["flash"] for n in num])
    T = {s: [] for s in SIGNES}
    Q, pires = [], 0.0
    for p in d["poses"]:
        L = np.array(p["lumieres"])
        e = np.linalg.norm(L[:, None] - F[None], axis=2)
        j = e.argmin(1)
        pires = max(pires, float(e.min(1).max()))
        Q.append([num[i] for i in j])
        for s, (a, b) in SIGNES.items():
            T[s].append([(cams[num[i]]["C"] + cams[num[i]]["R"] @ (FLASH * (a, b, 1) * 10)).tolist() for i in j])
    sortie.write_text(json.dumps({"flashs": Q, "places": T}))
    g = Path(__file__).parents[1] / "reel" / "flashs_bonn2011.json"  # ce que lit `labo.reel.bonn` : la bonne place de tous les flashs de cet objet
    tous = json.loads(g.read_text()) if g.exists() else {}
    tous[objet] = {str(n): np.round(c["C"] + c["R"] @ (FLASH * (-1, -1, 1) * 10), 2).tolist() for n, c in sorted(cams.items())}
    g.write_text(json.dumps(tous, separators=(",", ":")))
    print(objet, len(Q), "poses, écart le plus grand entre la place rangée et celle recalculée :", round(pires, 3), "mm")


def juger(f, objet, poses=None):
    import torch

    from labo.jumeaux.objet import DEV, Objet
    from labo.jumeaux.residu import rob

    T = json.loads(Path(f).read_text())
    o = Objet("bonn2011", objet, "d8", 0.3, lire_verite=False)
    ancien, R = o.s.leds_monde, {}
    with torch.no_grad():
        for k in poses or range(len(T["flashs"])):
            for s in SIGNES:
                o.s.leds_monde = lambda q, s=s: (np.array(T["places"][s][q]), ancien(q)[1])
                v = o.vue(k, 20_000)
                I, cos = v["I"].mean(-1), (v["l"] * v["N"][:, None]).sum(2)
                ok = v["ok"] & (cos > 0.25)
                for e, n in enumerate(T["flashs"][k]):
                    if n == 40:
                        ok[:, e] = False
                r = torch.where(ok, torch.log(I.clamp_min(1e-6) / (v["E"] * cos.clamp_min(0.05))), torch.nan)
                bon = ok.sum(1) >= 6
                a = torch.nanmedian(r[bon], 1, keepdim=True).values
                d = r[bon] - a
                R.setdefault(s, []).append(rob(d, torch.isfinite(d)))
            print(objet, k, " ".join(f"{s} {R[s][-1]:.3f}" for s in SIGNES), flush=True)
    print(objet, "moyenne", " ".join(f"{s} {np.mean(R[s]):.4f}" for s in SIGNES), "| poses où -x-y est la meilleure :", sum(min(SIGNES, key=lambda s: R[s][i]) == "-x-y" for i in range(len(R["+x+y"]))), "sur", len(R["+x+y"]))


if __name__ == "__main__":
    if sys.argv[1] == "table":
        table(sys.argv[2], sys.argv[3], Path(sys.argv[4]))
    else:
        juger(sys.argv[2], sys.argv[3], [int(x) for x in sys.argv[4].split(",")] if len(sys.argv) > 4 else None)
