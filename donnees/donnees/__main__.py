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

    p = commandes.add_parser("copier-martine", help="copie sur le dépôt Hugging Face les éléments de MARTINE présents")
    p.add_argument("elements", nargs="*", help="par défaut, tout ce qui est présent en local (images MVPS, gt, calibration)")
    p.add_argument("--tous", action="store_true", help="renvoie aussi ce qui est déjà sur le dépôt")

    p = commandes.add_parser("vider", help="supprime ce qui a été téléchargé par ce module")
    p.add_argument("jeu", nargs="?")
    p.add_argument("objet", nargs="?")

    commandes.add_parser("etat", help="liste ce qui a été téléchargé")

    p = commandes.add_parser("vignettes", help="images d'exemple de la fiche du jeu sur Hugging Face")
    p.add_argument("--sortie", default="vignettes")

    def objet_annotateur(nom, aide):
        p = commandes.add_parser(nom, help=aide)
        p.add_argument("objet")
        p.add_argument("annotateur")
        p.add_argument("--jeu", default="martine")
        p.add_argument("--tier", default="d8")
        return p

    p = commandes.add_parser("vues", help="propose les poses à peindre, qui couvrent le plus de surface")
    p.add_argument("objet")
    p.add_argument("--jeu", default="martine")
    p.add_argument("--tier", default="d8")
    p.add_argument("-n", type=int, default=8)

    p = objet_annotateur("annoter", "ouvre l'interface de peinture (napari)")
    p.add_argument("--poses", nargs="+", type=int, required=True)
    p.add_argument("--materiaux", nargs="+", help="noms des matériaux, ajoutés à la suite de ceux déjà connus")
    p.add_argument("--depuis-3d", nargs="?", const=True, default=False, metavar="SOURCE",
                   help="projette les faces de SOURCE (par défaut, cet annotateur) sur les poses non peintes")

    p = objet_annotateur("peindre", "ouvre l'atelier de peinture dans le navigateur")
    p.add_argument("--poses", nargs="+", type=int, help="par défaut, les 4 poses qui voient le plus de surface")
    p.add_argument("--depuis", help="pré-annotation 3D projetée au départ des poses jamais enregistrées")
    p.add_argument("--port", type=int, default=8765)

    p = commandes.add_parser("relire", help="ouvre l'atelier de relecture d'une proposition : doutes, paires, retouches")
    p.add_argument("objet")
    p.add_argument("--jeu", default="martine")
    p.add_argument("--proposition", help="dossier de la proposition, par défaut la plus récente")
    p.add_argument("--relecteur", help="par défaut, le nom d'utilisateur de git, sinon celui de la session")
    p.add_argument("--tier", help="par défaut, la résolution de la proposition")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--sans-navigateur", action="store_true")

    p = objet_annotateur("revue-preparer", "découpe les désaccords entre la peinture et la pré-annotation")
    p.add_argument("--depuis", required=True, help="pré-annotation 3D à comparer")
    p = objet_annotateur("revue-vignette", "agrandit une région de désaccord, sous plusieurs éclairages")
    p.add_argument("region", help="identifiant de la région, par exemple 50-3")
    p = objet_annotateur("revue-appliquer", "applique les décisions de revue/decisions.json à la pré-annotation")
    p.add_argument("--sortie", help="annotateur où écrire le résultat, par défaut <annotateur>_revu")

    objet_annotateur("relever", "passe des masques peints au maillage")
    p = objet_annotateur("uniforme", "un seul matériau sur tout l'objet")
    p.add_argument("nom")
    p = objet_annotateur("controle", "superpositions pour relire à l'œil")
    p.add_argument("--poses", nargs="+", type=int)
    p = objet_annotateur("finaliser", "écrit la vérité publiable de l'objet")
    p.add_argument("--tiers", nargs="+", default=["d8"])
    p.add_argument("--relecteur")
    p.add_argument("--version", type=int, default=1)
    p.add_argument("--complement", help="réponses données après la validation (`cloture.py`), par exemple donnees/complements/sneakers.json")
    p = objet_annotateur("accord", "compare deux annotateurs, ou un annotateur à la vérité déjà écrite")
    p.add_argument("--autre", help="second annotateur. Sans lui, comparaison à la vérité")

    args = parser.parse_args()
    if args.commande == "vignettes":
        from . import vignettes

        return vignettes.generer(args.sortie) and None
    if args.commande == "peindre":
        from . import annotation, atelier

        poses = args.poses or annotation.choisir_vues(args.jeu, args.objet, args.tier, 4)[0]
        return atelier.lancer(args.jeu, args.objet, args.annotateur, args.tier, poses, args.depuis, args.port)
    if args.commande == "relire":
        from . import atelier_relecture

        proposition = args.proposition or atelier_relecture.proposition_par_defaut(args.jeu, args.objet)
        return atelier_relecture.lancer(args.jeu, args.objet, proposition, nom_simple(args.relecteur or "") or nom_relecteur(), args.tier,
                                        args.port, not args.sans_navigateur)
    if args.commande.startswith("revue-"):
        import json

        from . import revue

        if args.commande == "revue-preparer":
            resultat = revue.preparer(args.jeu, args.objet, args.annotateur, args.depuis, args.tier)
        elif args.commande == "revue-vignette":
            resultat = str(revue.vignette(args.jeu, args.objet, args.annotateur, args.region))
        else:
            resultat = revue.appliquer(args.jeu, args.objet, args.annotateur, args.sortie)
        print(json.dumps(resultat, indent=1, ensure_ascii=False))
        return
    if args.commande in {"vues", "annoter", "relever", "uniforme", "controle", "finaliser", "accord"}:
        return annoter(args)
    if args.commande == "assurer":
        for objet in args.objets:
            for tier in args.tiers:
                acces.assurer(args.jeu, objet, tier, verite=not args.sans_verite)
    elif args.commande == "spheres":
        martine.assurer_spheres()
    elif args.commande == "copier-martine":
        elements = args.elements or acces.elements_martine_locaux()
        deja = set() if args.tous else acces.deja_sur_hub(elements)
        for element in elements:
            if element in deja:
                print(f"déjà sur le dépôt : {element}")
                continue
            print(acces.publier("martine", None, element, f"copie de MARTINE 4.0 : {element}"), flush=True)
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


def nom_relecteur():
    import getpass
    import subprocess

    try:
        sortie = subprocess.run(["git", "config", "user.name"], capture_output=True, check=True).stdout
        nom = sortie.decode("utf-8", errors="replace").strip()
    except (OSError, subprocess.CalledProcessError):
        nom = ""
    return nom_simple(nom) or nom_simple(getpass.getuser()) or "relecteur"


def nom_simple(nom):
    """Nom utilisable comme dossier : minuscules sans accents, chiffres et tirets."""
    import re
    import unicodedata

    sans_accents = unicodedata.normalize("NFKD", nom).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", sans_accents.lower()).strip("-")


def annoter(args):
    import json

    from . import annotation

    if args.commande == "vues":
        poses, part = annotation.choisir_vues(args.jeu, args.objet, args.tier, args.n)
        print(f"poses {' '.join(map(str, poses))} : {part:.1%} de la surface vue")
    elif args.commande == "annoter":
        from . import peinture

        if isinstance(args.depuis_3d, str):
            peinture.reprendre_legende(args.jeu, args.objet, args.annotateur, args.depuis_3d)
        annotation.materiaux(args.jeu, args.objet, args.annotateur, args.materiaux or [])
        peinture.lancer(args.jeu, args.objet, args.annotateur, args.tier, args.poses, args.depuis_3d)
    elif args.commande == "relever":
        print(json.dumps(annotation.relever(args.jeu, args.objet, args.annotateur, args.tier), indent=1))
    elif args.commande == "uniforme":
        annotation.uniforme(args.jeu, args.objet, args.annotateur, args.nom)
    elif args.commande == "controle":
        print(annotation.controle(args.jeu, args.objet, args.annotateur, args.tier, args.poses))
    elif args.commande == "finaliser":
        complement = None
        if args.complement:
            with open(args.complement, encoding="utf-8") as f:
                complement = json.load(f)
        print(annotation.finaliser(args.jeu, args.objet, args.annotateur, args.tiers, args.relecteur, args.version, complement))
    elif args.commande == "accord":
        if args.autre:
            resultat = annotation.accord(args.jeu, args.objet, args.annotateur, args.autre, args.tier)
        else:
            resultat = annotation.comparer(args.jeu, args.objet, args.tier,
                                           annotation.faces_annotateur(args.jeu, args.objet, args.annotateur))
        print(json.dumps(resultat, indent=1))


def scenes(jeu):
    base = acces.commun.racine() / jeu
    return sorted(p.name for p in base.iterdir() if (p / "mvps").is_dir() and not paquets.EXCLUS & {p.name})


if __name__ == "__main__":
    main()
