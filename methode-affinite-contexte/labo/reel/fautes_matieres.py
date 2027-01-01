"""Les fautes d'une version, couple de matières par couple, sur n'importe quels objets notés, rangées par cause possible et non par objet (E236).

    python -m labo.reel.fautes_matieres <dossier de cartes> [<dossier> ...] --objets e01_basket_basse,Shoe [--json f.json] [--md f.md]

`<dossier>/<objet>/3d` contient les cartes par vue. Chaque pixel jugé hors de sa place compte une fois, en % de la surface vue de l'objet :
- **réunie** : la matière est dans un groupe surtout fait d'une autre
- **coupée** : la matière est dans un groupe à elle, mais pas dans son plus gros
Le genre d'un couple vient du nom des matières (`GENRES`) : deux tissus, cuir et synthétique, mousse et caoutchouc... Un nom inconnu reste « autre », jamais deviné.
"""

import argparse
import json
import re
from pathlib import Path

import numpy as np

GENRES = (("tissu", r"maille|mesh|toile|tissu|nylon|doublure|textile|lacet|sangle|ruban|coton|laine|feutr|satin|filet|sergé|polyester|velours|tricot|fil_|elastique|canvas|bouclette"), ("cuir", r"cuir|box|nubuck|daim|suede|microfibre"),
          ("synthetique", r"simili|synthe|verni|enduit|film|laque|paillette"), ("mousse", r"mousse|eva|foam"), ("caoutchouc", r"caoutchouc|gomme|semelle|crepe"), ("plastique", r"tpu|plastique|abs|resine|nylon_moule"),
          ("metal", r"acier|laiton|metal|cuivre|nickel|alu|bronze|chrome|fer|zinc|or_|dore"), ("liege_bois", r"liege|bois|noyer|chene"))


def genre(nom):
    n = nom.lower().replace("è", "e").replace("é", "e").replace("ï", "i")
    return next((g for g, r in GENRES if re.search(r, n)), "autre")


def fautes(C, noms):
    """[(sorte, matière, avec, part en %)] d'une table (matières, groupes). `noms` : nom de chaque ligne."""
    P = 100 * C / C.sum()
    surtout, chez = C.argmax(0), np.array([np.where(C.argmax(0) == m, C[m], -1).argmax() if (C.argmax(0) == m).any() else -1 for m in range(len(C))])
    L = {}
    for m in range(len(C)):
        for g in range(C.shape[1]):
            if P[m, g] <= 0:
                continue
            if surtout[g] != m:
                L["réunie", noms[m], noms[surtout[g]]] = L.get(("réunie", noms[m], noms[surtout[g]]), 0) + P[m, g]
            elif g != chez[m]:
                L["coupée", noms[m], ""] = L.get(("coupée", noms[m], ""), 0) + P[m, g]
    return sorted(((*k, float(v)) for k, v in L.items()), key=lambda x: -x[3])


def noms_des_lignes(objet, C_lignes):
    from labo.reel.couples_tetes import noms_de
    from labo.visuel import juge230

    if juge230(objet):
        import os

        # dans les cartes du juge, la matière `id` porte l'étiquette `id` + 1
        f = Path(os.environ["MATERIALS_SEG_DATA"]) / f"juge230{objet[-1]}" / objet / "verite/materiaux.json"
        d = {m["id"] + 1: m["nom"] for m in json.loads(f.read_text(encoding="utf-8"))["materiaux"]}
    else:
        d = noms_de(objet)
    return [str(d.get(int(i), i)) for i in C_lignes]


def principal(argv=None):
    from labo.reel import bilan_cartes as B

    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cartes", nargs="+", type=Path)
    p.add_argument("--objets", required=True)
    p.add_argument("--json", type=Path)
    p.add_argument("--seuil", type=float, default=0.3, help="fautes plus petites, en %% de la surface : ajoutées au total seulement")
    a = p.parse_args(argv)
    T, par = {}, {}
    for o in a.objets.split(","):
        d = next((x / o / "3d" for x in a.cartes if (x / o / "3d").exists()), None)
        if d is None:
            print(o, "sans carte")
            continue
        C, lignes = B.table(o, d, avec_lignes=True)
        noms = noms_des_lignes(o, lignes)
        T[o] = F = fautes(C, noms)
        print(f"\n{o} : {sum(x[3] for x in F):.1f} % mal rangés, {len(C)} matières")
        for s, m, k, v in F:
            cle = (s, " / ".join(sorted((genre(m), genre(k)))) if k else genre(m))
            par.setdefault(cle, []).append((v, o, m, k))
            if v >= a.seuil:
                print(f"  {v:5.1f} %  {s} {m}" + (f" avec {k}" if k else ""))
    print("\nPar genre, somme des % sur les objets, nombre d'objets touchés")
    for (s, g), L in sorted(par.items(), key=lambda x: -sum(v for v, *_ in x[1])):
        print(f"  {sum(v for v, *_ in L):6.1f}  {len({o for v, o, *_ in L if v >= a.seuil}):2d} objets  {s} {g}")
    if a.json:
        a.json.write_text(json.dumps(T, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    principal()
