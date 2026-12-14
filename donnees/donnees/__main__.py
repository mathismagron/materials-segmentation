"""Ligne de commande : `uv run python -m donnees <commande>`. Exemples dans `docs/donnees-partagees.md`."""

import argparse

from . import acces, martine, paquets


def main():
    parser = argparse.ArgumentParser(prog="donnees")
    commandes = parser.add_subparsers(dest="commande", required=True)

    p = commandes.add_parser("assurer", help="télécharge ce qui manque pour lire des objets")
    p.add_argument("jeu")
    p.add_argument("objets", nargs="+")
    p.add_argument("--tiers", nargs="+", default=["d8"])
    p.add_argument("--sans-verite", action="store_true")

    p = commandes.add_parser("spheres", help="télécharge les deux sphères de calibration de MARTINE")

    p = commandes.add_parser("publier", help="empaquète et envoie sur le dépôt Hugging Face")
    p.add_argument("jeu")
    p.add_argument("objets", nargs="*", help="scènes ou objets, tous par défaut pour le banc")
    p.add_argument("--quoi", nargs="+", default=["d8", "verite"], help="résolutions, verite, commun")

    p = commandes.add_parser("vider", help="supprime ce qui a été téléchargé par ce module")
    p.add_argument("jeu", nargs="?")
    p.add_argument("objet", nargs="?")

    commandes.add_parser("etat", help="liste ce qui a été téléchargé")

    args = parser.parse_args()
    if args.commande == "assurer":
        for objet in args.objets:
            for tier in args.tiers:
                acces.assurer(args.jeu, objet, tier, verite=not args.sans_verite)
    elif args.commande == "spheres":
        martine.assurer_spheres()
    elif args.commande == "publier":
        objets = args.objets or scenes(args.jeu)
        if "commun" in args.quoi:
            print(acces.publier(args.jeu, None, "commun"))
        for objet in objets:
            for quoi in (q for q in args.quoi if q != "commun"):
                print(acces.publier(args.jeu, objet, quoi))
    elif args.commande == "vider":
        print(f"{acces.vider(args.jeu, args.objet)} fichiers supprimés")
    elif args.commande == "etat":
        for cle, source, origine, n, octets in acces.etat():
            print(f"{cle:45} {source:12} {origine:12} {n:6d} fichiers {octets / 1e9:7.2f} Go")


def scenes(jeu):
    base = acces.commun.racine() / jeu
    return sorted(p.name for p in base.iterdir() if (p / "mvps").is_dir() and not paquets.EXCLUS & {p.name})


if __name__ == "__main__":
    main()
