"""Recalculer le bilan apparié d'E005 et E006 à partir des deux rapports locaux."""

import json
from pathlib import Path
from statistics import mean

from reseau_regions.contraste import BASES, ECARTS, SEUILS, SHA256, bilan


def lire(nom: str, vues: int) -> dict:
    rapport = json.loads((Path("runs") / nom / "contraste.json").read_text(encoding="utf-8"))
    if (rapport["sha256"] != SHA256 or rapport["verite_open_count"] != 0
            or rapport["seuils"][str(vues)] != SEUILS[vues]
            or rapport.get("file_locale_complete", False) != (nom == "E006")):
        raise ValueError(f"Protocole incompatible dans {nom}")
    lignes = [e for e in rapport["essais"] if e["vues"] == vues]
    index = {(e["graine"], e["base"], e["ecart"]): e for e in lignes}
    attendu = {(g, b, d) for g in range(40001, 40025) for b in BASES for d in ECARTS}
    if set(index) != attendu or len(lignes) != len(attendu):
        raise ValueError(f"Essais manquants ou dupliqués dans {nom}")
    return index


def comparer(vues: int) -> None:
    print(f"V = {vues}")
    reference = lire("E005", vues)
    variante = lire("E006", vues)
    for cle, a in reference.items():
        b = variante[cle]
        if any(a["marche"][k] != b["marche"][k] for k in ("p_bord", "p_interieur", "frontiere_observee")):
            raise ValueError(f"Scores moyens ou couverture différents pour {cle}")

    def resumer(nom: str, index: dict) -> set:
        essais = list(index.values())
        stats = bilan(essais)
        temoins = {(g, b): e["constant"] for (g, b, _), e in index.items()}
        k_local = mean(e["marche"]["k_local"] for e in essais)
        k_final = mean(e["marche"]["k"] for e in essais)
        print(f"{nom}  K local {k_local:.2f}  K final {k_final:.2f}  "
              f"ARI {stats['ari']:.3f}  mSym {stats['msym']:.3f}  "
              f"marches {stats['marche_ok']}  rampes {stats['rampe_ok']}  "
              f"constants {sum(t['k'] == 1 for t in temoins.values())}/{len(temoins)}  "
              f"ensemble {stats['succes']}/{len(essais)}")
        return {cle for cle, e in index.items() if bilan([e])["succes"]}

    avant = resumer("E005", reference)
    apres = resumer("E006", variante)
    print(f"Gains {len(apres - avant)}  pertes {len(avant - apres)}")


if __name__ == "__main__":
    for vues in SEUILS:
        comparer(vues)
