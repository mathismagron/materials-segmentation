"""`minotaur` et `buddha` relus sous des flashs répartis TOUT AUTOUR, jusqu'à 175 degrés de la caméra : nos propres objets, leur vérité, un autre appareil.

    python -m labo.reel.bonn_loin Minotaur Buddha [--flashs 30] [--angle 175] [--plan]      sur la machine louée : 7 Go par objet à télécharger chez Bonn, 0,7 Go gardés
    python -m labo.reel.bonn_loin Minotaur Buddha --verifier                                sans réseau : ce qui est là est-il complet, et de même cadre que les photos ordinaires ?

La lecture ordinaire (`donnees/donnees/bonn2011.py`) ne prend que des flashs à moins de 80 degrés de la caméra, 56 en médiane. Ici le premier est le plus proche de la caméra, puis chacun est le plus éloigné des déjà pris.

Tout s'écrit sous une autre racine, `$DONNEES_LOIN` ou à défaut `<MATERIALS_SEG_DATA>_loin`, dans un dossier qui s'appelle encore `bonn2011` : c'est ce nom qui remet les photos à la bonne clarté (`labo/reel/bonn.py`).
L'existant n'est que lu : `objet.json` recalé, masques, maillage et vérité sont copiés, une photo déjà prise est reprise. Mêmes vues, dans le même ordre, donc mêmes numéros de pose que dans `poses.json` et que la vérité.
Se relance sans rien perdre après une coupure. `labo.reel.juge_complet --lots appareils_loin` lit ensuite les deux objets.
"""

import argparse
import functools
import json
import os
import re
import shutil
from contextlib import contextmanager
from pathlib import Path

import numpy as np

OBJETS = ("Minotaur", "Buddha")
JEU, FLASHS, ANGLE = "bonn2011", 30, 175.0


def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"])


def racine_loin():
    return Path(os.environ.get("DONNEES_LOIN") or f"{str(racine()).rstrip('/')}_loin")


def vues_de(contenu):
    """Numéros des vues d'un `objet.json`, dans l'ordre des poses."""
    return [int(re.search(r"vue_(\d+)", p["masque"]).group(1)) for p in contenu["poses"]]


def angles(contenu, centre):
    """[poses, flashs] : degrés entre le flash et la caméra, vus du centre de l'objet."""
    dire = lambda v: v / np.linalg.norm(v, axis=-1, keepdims=True)
    return np.array([np.degrees(np.arccos(np.clip(dire(np.array(p["lumieres"]) - centre) @ dire(np.array(p["C"]) - centre), -1, 1))) for p in contenu["poses"]])


def copier(source, but):
    """Ce que la nouvelle lecture partage avec l'ancienne. Ce qui est déjà copié reste."""
    assert source.resolve() != but.resolve(), f"les deux racines sont la même : {source}"
    assert (source / "objet.json").exists(), f"objet ordinaire absent : {source}. Le préparer d'abord (python -m donnees.bonn2011), avec son recalage et sa vérité"
    assert (source / "verite").exists(), f"vérité absente : {source / 'verite'}"
    but.mkdir(parents=True, exist_ok=True)
    for x in ("maillage.ply", "objet.json", "masques", "verite", "source"):
        if (source / x).is_dir():
            shutil.copytree(source / x, but / x, dirs_exist_ok=True)
        elif (source / x).exists() and not (but / x).exists():
            shutil.copy2(source / x, but / x)


@contextmanager
def tout_autour(vues, angle):
    """Le téléchargeur commun, sans y toucher : autre racine, mêmes vues dans le même ordre, flashs jusqu'à `angle` degrés."""
    from donnees import bonn2011 as B

    avant = B.choisir_vues, B.choisir_flashs, os.environ["MATERIALS_SEG_DATA"]
    os.environ["MATERIALS_SEG_DATA"] = str(racine_loin())
    B.choisir_vues, B.choisir_flashs = lambda mesh, cams, n: (list(vues), float("nan")), functools.partial(avant[1], angle_max=angle)
    try:
        yield B
    finally:
        B.choisir_vues, B.choisir_flashs, os.environ["MATERIALS_SEG_DATA"] = avant


def reprendre(source, but, choix):
    """Les photos déjà prises à l'ordinaire ont le même cadre : on les relie au lieu de les télécharger. Rend leur nombre."""
    n = 0
    for v, F in choix.items():
        for f in F:
            nom = Path("images") / f"vue_{v:03d}" / f"flash_{f:03d}.exr"
            if (source / nom).exists() and not (but / nom).exists():
                (but / nom).parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link((source / nom).resolve(), but / nom)
                except OSError:  # deux disques différents
                    shutil.copy2(source / nom, but / nom)
                n += 1
    return n


def verifier(source, but):
    """Arrête sur la première différence avec la lecture ordinaire, sinon rend les angles [poses, flashs]."""
    from PIL import Image

    from affinite_contexte.lecture import lire_exr, lire_ply

    a, b = (json.loads((d / "objet.json").read_text(encoding="utf-8")) for d in (source, but))
    assert vues_de(a) == vues_de(b), "les vues ou leur ordre ont changé : la vérité et poses.json ne valent plus"
    for k, (p, q) in enumerate(zip(a["poses"], b["poses"])):
        for c in ("K", "R", "C"):
            assert np.allclose(p[c], q[c]), f"pose {k} : {c} a changé"
        manque = [x for x in q["images"] if not (but / x).exists()]
        assert not manque, f"pose {k} : {len(manque)} photos manquent, dont {manque[0]}. Relancer sans --verifier"
        with Image.open(but / q["masque"]) as im, Image.open(source / p["masque"]) as avant:
            assert im.size == avant.size and im.size[::-1] == lire_exr(but / q["images"][-1]).shape[:2], f"pose {k} : photo et masque n'ont pas la même taille"
    assert len({len(q["images"]) for q in b["poses"]}) == 1, "toutes les poses doivent avoir le même nombre de flashs"
    return angles(b, lire_ply(but / "maillage.ply")[0].mean(0, dtype=np.float64))


def preparer(objet, flashs=FLASHS, angle=ANGLE, plan=False, fils=4):
    source, but = (r / JEU / objet.lower() for r in (racine(), racine_loin()))
    copier(source, but)
    vues = vues_de(json.loads((source / "objet.json").read_text(encoding="utf-8")))
    with tout_autour(vues, angle) as B:
        choix = B.preparer(objet, len(vues), flashs, plan=True)
        assert list(choix) == vues and all(len(f) == flashs for f in choix.values())
        if plan:
            return choix
        print(f"{objet} : {reprendre(source, but, choix)} photos déjà prises, reprises", flush=True)
        B.preparer(objet, len(vues), flashs, fils=fils)
    return choix


def dire(objet, A):
    print(f"{objet} : {A.shape[0]} poses de {A.shape[1]} flashs, à {A.min():.0f} degrés de la caméra au moins, {np.median(A):.0f} en médiane, {A.max():.0f} au plus, {(A > 60).mean():.0%} au-delà de 60 et {(A > 90).mean():.0%} au-delà de 90", flush=True)


def principal(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("objets", nargs="+", choices=OBJETS)
    p.add_argument("--flashs", type=int, default=FLASHS)
    p.add_argument("--angle", type=float, default=ANGLE, help="angle le plus grand entre le flash et la caméra, en degrés")
    p.add_argument("--fils", type=int, default=4, help="photos téléchargées en même temps")
    p.add_argument("--plan", action="store_true", help="dit ce qui serait téléchargé. Ne prend que le maillage, les caméras et l'index de l'archive")
    p.add_argument("--verifier", action="store_true")
    a = p.parse_args(argv)
    for o in a.objets:
        if not a.verifier:
            preparer(o, a.flashs, a.angle, a.plan, a.fils)
        if not a.plan:
            dire(o, verifier(*(r / JEU / o.lower() for r in (racine(), racine_loin()))))


if __name__ == "__main__":
    principal()
