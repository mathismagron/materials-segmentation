"""Affiche les dernières validations du Transformer E055 sur Vulcan, sans PyTorch."""
import argparse
import json
import os
from pathlib import Path


def bilan(dossier, lot, total=100_000):
    journal = dossier / "journal.jsonl"
    if not journal.is_file():
        return f"En attente du premier bilan dans {journal}. Vérifier la file et le log SLURM."
    with journal.open(encoding="utf-8") as f:
        # L'écrivain peut être en train d'ajouter la dernière ligne.
        lignes = [json.loads(ligne) for ligne in f if ligne.endswith("\n") and ligne.strip()]
    if not lignes:
        return "En attente de la première validation complète."
    fin = lignes[-1]
    pas = fin["pas"]
    record = max(lignes, key=lambda x: x["marge"])
    texte = [
        f"{pas:,} / {total:,} pas ({pas/total:.1%})   |   Meilleure marge "
        f"{record['marge']:.4f} au pas {record['pas']}".replace(",", " "),
        "    pas    perte    marge    ordre   couleur     même    autre     paires/s",
    ]
    for x in lignes[-6:]:
        texte.append(f"{x['pas']:7d} {x['perte']:8.4f} {x['marge']:8.4f} {x['ordre']:8.1%} "
                     f"{x['couleur']:9.4f} {x['meme']:8.4f} {x['autre']:8.4f} {x['paires_s']:12.1f}")
    texte.append(f"Taux d'apprentissage {fin['lr']:.3g}")
    if "octets_max" in fin:
        texte[-1] += f"   |   Pic alloué par PyTorch {fin['octets_max']/2**30:.2f} Gio"
    if pas >= total:
        texte.append("Objectif atteint.")
    elif fin["paires_s"] > 0:
        heures = (total-pas)*lot/fin["paires_s"]/3600
        texte.append(f"Il reste environ {heures:.2f} h de calcul au dernier débit moyen, hors attente.")
    if not (dossier / "dernier.pt").is_file():
        texte.append("Attention, dernier.pt absent. Reprise impossible depuis ce dossier.")
    return "\n".join(texte)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("taille", choices=["moyen", "grand"], nargs="?", default="moyen")
    args = parser.parse_args()
    if not os.environ.get("SCRATCH"):
        parser.error("Variable SCRATCH absente")
    dossier = Path(os.environ["SCRATCH"]) / "matseg" / "E055" / f"{args.taille}-g55"
    print(bilan(dossier, 256 if args.taille == "moyen" else 128))
