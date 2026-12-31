"""Une seule commande pour lire et noter n'importe quelle version sur n'importe quel objet, des photos à la note.

    python -m labo.reel.juge_complet lire noter tableau --version labo/reel/chaine_t13.env --version labo/reel/chaine_p9zq.env --lots chaussures_photo,chaussures_mesurees [--ensemble 2]
        Les trois verbes se donnent ensemble ou séparément. `--lots tous` : tous les lots. `--objets a,b` : ces objets seulement. `--sec` : dit ce qui serait lu, sans rien lancer. `--lots liste` : ce que contient chaque lot.

- `lire` : lance `labo/reel/chaine.sh` objet par objet, dans l'ordre des versions données. Une carte finie ne se refait pas (`--refaire`), un objet en échec n'arrête pas les autres. Deux versions du même objet ne tournent jamais ensemble.
  Si une version prend ses pièces à une autre (`PIECES_DE`), donner aussi cette autre version, avant elle : ses pièces sont alors gardées, et refaites si elles manquent.
- `noter` : un JSON par version, `$S/juge/<version>.json`. Toutes les notes se calculent de la même façon, par les mesures de `labo.reel.bilan_cartes` : pixels jugés de toutes les vues, `note.txt` jamais lu. L'ARI d'un objet d'une seule
  matière est la part de sa surface restée d'un seul tenant. `sneakers` : cellules de la zone de réglage seulement, jamais celle de contrôle. Ses notes ne sont donc pas les notes officielles sur les points de surface (`labo.reel.zones`).
- `tableau` : `$S/juge/tableau.md`. Vraies photos et synthèse à part, chaque lot à part, la moyenne et la pire note. Une moyenne ne compare que les objets notés pour toutes les versions montrées.

À lancer depuis le dossier de la méthode. Variables : celles de `chaine.sh` (`S=$HOME/s`, `P`, `W`, `M`, `MATERIALS_SEG_DATA`, `PYTHONPATH=.:../donnees`, `HF_TOKEN`). `labo.reel.bonn_loin` prépare le lot `appareils_loin`.
Les deux objets de preuve (`obj_16_friends_cup`, `obj_18_fabric_hat`) ne se lisent et ne se notent que si `PREUVES_OUVERTES="chaine figee"` est donné, comme partout ailleurs. Leurs vérités ne sont que des copies locales.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

METHODE = Path(__file__).resolve().parents[2]
CHAINE = METHODE / "labo/reel/chaine.sh"
PREUVES = ("obj_16_friends_cup", "obj_18_fabric_hat")
HUIT, BANC = "0,8,10,13,24,73,77,83", "0,24,73,8,10,77,83,13"  # les poses de `dev2` et `dev3`, et celles du banc réaliste
DEV2 = "d01_masque d02_theiere d03_perceuse d04_sac d05_bouilloire d06_lanterne d07_montre d08_tambour d09_radio d10_manette d11_bougeoir d12_jarre".split()


@dataclass(frozen=True)
class Cas:
    objet: str
    jeu: str = None      # rien : jeu, finesse et poses viennent de `poses.json`
    tier: str = "d8"
    poses: str = None    # rien : toutes celles d'`objet.json`
    part: str = ""       # A_PART de `chaine.sh` : le même nom d'objet sur d'autres photos
    envers: str = "1"
    pres: bool = False   # la vérité par pixel est rangée avec les photos, `<jeu>/<objet>/verite/d8`


@dataclass(frozen=True)
class Lot:
    genre: str  # "photo" ou "synthese"
    dit: str
    verite: str
    cas: tuple


serie = lambda noms, *x, **y: tuple(Cas(o, *x, **y) for o in noms.split())
VERITE_DEV3 = "exacte, `dev3-affinite`"
LOTS = {
    "chaussures_photo": Lot("photo", "`sneakers` de MARTINE, zone de réglage seulement", "annotation du groupe, version 2 (`labels-v6`)", serie("sneakers")),
    "chaussures_mesurees": Lot("synthese", "`Shoe` de Bonn 2012 : matières mesurées sur une vraie chaussure, vues et lampes calculées", "annotation par faces, validation du groupe à faire", serie("Shoe", "bonn2012")),
    "chaussures_synthese": Lot("synthese", "une chaussure du banc réaliste et les quatre de `dev3`", "exacte, `synthetic` et `dev3-affinite`",
                               serie("s10_sneaker", "synthetic", "d4", BANC) + serie("e01_basket_basse e02_bottine e03_running e04_montante_toile", "dev3-affinite", "d8", HUIT)),
    "chaussures_juge_a": Lot("synthese", "`juge230a`, c01 à c12, appareil de MARTINE", "exacte, `juge230a`", (Cas("c*", "juge230a", envers="0", pres=True),)),
    "chaussures_juge_b": Lot("synthese", "`juge230b`, c01 à c12, lampes tout autour, photos 8 bits, maillage reconstruit", "exacte, `juge230b`", (Cas("c*", "juge230b", envers="0", pres=True),)),
    "autres_photo": Lot("photo", "autres objets réels de MARTINE et de Bonn 2011", "annotation du groupe (`labels-v6` : `moka_pot` version 2, les autres version 1)", serie("moka_pot minotaur buddha plate")),
    "autres_synthese": Lot("synthese", "`Moulage` (matières mesurées), `dev2`, six objets de `dev3` et trois du banc réaliste", "exacte, sauf `Moulage` (annotation par faces, validation du groupe à faire)",
                           serie("Moulage", "bonn2012") + serie(" ".join(DEV2), "dev2-affinite", "d8", HUIT)
                           + serie("e05_metre_ruban e06_besace e07_balance e08_appareil_photo e09_jeep e10_lampe", "dev3-affinite", "d8", HUIT) + serie("s12_montre s13_moulin_cafe s14_polaroid", "synthetic", "d4", BANC)),
    "appareils_photo": Lot("photo", "OpenIllumination : lampes tout autour, photos 8 bits, maillage reconstruit", "annotation du groupe (`labels-v8` pour les trois peluches, copies locales jamais publiées pour les deux objets de preuve)",
                           serie("obj_13_mushroom obj_05_hedgehog obj_04_dolphin obj_16_friends_cup obj_18_fabric_hat", "openillum_libre")),
    "appareils_loin": Lot("photo", "`minotaur` et `buddha` relus sous trente flashs répartis tout autour (`labo.reel.bonn_loin`)", "annotation du groupe, version 1 (`labels-v6`), la même que pour `autres_photo`", serie("minotaur buddha", part="loin")),
}


# ------------------------------------------------------------------------------------------------ les objets et les versions


def racine(cas):
    from labo.reel.bonn_loin import racine_loin

    return racine_loin() if cas.part == "loin" else Path(os.environ["MATERIALS_SEG_DATA"])


def etendre(cas):
    """`c*` devient les chaussures c01 à c12 présentes sur la machine (`c01a` sous un appareil, `c01b` sous l'autre, `labo.juge230`). Les scellées, c13 et au-delà, ne sont jamais listées."""
    if cas.objet != "c*":
        return [cas]
    noms = sorted(d.name for d in (racine(cas) / cas.jeu).glob("c[01][0-9]*") if re.match(r"c(0[1-9]|1[0-2])(?!\d)", d.name))
    return [Cas(**{**vars(cas), "objet": n}) for n in noms] or [cas]


def ligne(cas):
    """`jeu:finesse:poses:objet`, le troisième argument de `chaine.sh`."""
    if cas.jeu is None:
        t = json.loads((METHODE / "labo/reel/poses.json").read_text(encoding="utf-8"))["objets"][cas.objet]
        return ":".join([t["jeu"], t["tier"], ",".join(map(str, t["poses"])), cas.objet])
    poses = cas.poses or ",".join(map(str, range(len(json.loads((racine(cas) / cas.jeu / cas.objet / "objet.json").read_text(encoding="utf-8"))["poses"]))))
    return ":".join([cas.jeu, cas.tier, poses, cas.objet])


def empeche(cas):
    """Pourquoi cet objet ne peut pas être lu ici, ou rien."""
    if cas.objet in PREUVES and os.environ.get("PREUVES_OUVERTES") != "chaine figee":
        return 'objet de preuve, fermé sans PREUVES_OUVERTES="chaine figee"'
    if cas.objet == "c*":
        return f"aucune chaussure c01 à c12 dans {racine(cas) / cas.jeu}"
    jeu, tier = (cas.jeu, cas.tier) if cas.jeu else ligne(cas).split(":")[:2]
    d = racine(cas) / jeu / cas.objet
    if (d / "objet.json").exists():
        P = json.loads((d / "objet.json").read_text(encoding="utf-8"))["poses"]
        n = sum(not (d / x).exists() for p in P for x in p["images"])
        return f"{n} photos manquent dans {d}" if n else None
    return None if (d / "mvps" / tier / "sfm.json").exists() else f"photos absentes : {d}"


class Version:
    """Ce qu'un `chaine_*.env` dit de lui-même, demandé à bash et à `chaine.sh` : rien n'est deviné ici."""

    def __init__(self, env):
        self.env = str(env)
        assert (METHODE / self.env).exists(), f"version inconnue : {self.env}"
        self.nom = self.ou(Cas("x"))[0]
        r = subprocess.run(["bash", "-c", 'unset PIECES_DE; . "$1"; echo "${PIECES_DE:-}"', "-", self.env], cwd=METHODE, capture_output=True, text=True)
        self.pieces_de = r.stdout.strip()

    def ou(self, cas):
        """(nom entier de la chaîne, son dossier pour cet objet)."""
        r = subprocess.run(["bash", str(CHAINE), cas.objet, self.env], cwd=METHODE, env=os.environ | {"NOMMER": "1", "A_PART": cas.part}, capture_output=True, text=True)
        assert not r.returncode and r.stdout.strip(), f"{self.env} : {r.stderr.strip() or r.stdout.strip()}"
        nom, _, dossier = r.stdout.strip().partition(" ")
        return nom, Path(dossier)

    def carte(self, cas):
        """Le dossier de la carte finie, ou rien."""
        f = self.ou(cas)[1] / "carte.txt"
        d = Path(f.read_text().strip()) if f.exists() else None
        return d if d and len(list(d.glob(f"{cas.objet}_*_v8.npz"))) == len(ligne(cas).split(":")[2].split(",")) else None


def choisir(a):
    """[(lot, cas)] demandés et lisibles, et {objet: raison} pour les autres."""
    L, non = [], {}
    for lot in a.lots:
        for c in (x for c in LOTS[lot].cas for x in etendre(c)):
            if a.objets and c.objet not in a.objets:
                continue
            if raison := empeche(c):
                non[f"{lot}/{c.objet}"] = raison
            else:
                L.append((lot, c))
    return L, non


# ------------------------------------------------------------------------------------------------ lire


def lire_un(version, cas, a, servie):
    """Une carte, de ses photos à ses matières. `servie` : ses pièces serviront à une autre version. Rend rien, ou la raison d'un échec."""
    nom, dossier = version.ou(cas)
    if not a.refaire and version.carte(cas) and (not servie or (dossier / f"{cas.objet}.pt").exists()):
        print(f"{nom:20s} {cas.objet:22s} déjà lue", flush=True)
        return None
    env = os.environ | {"P": os.environ.get("P", sys.executable), "MATERIALS_SEG_DATA": str(racine(cas)), "A_PART": cas.part, "ENVERS": cas.envers} | ({"GARDER": "pieces"} if servie and not os.environ.get("GARDER") else {})
    if a.ensemble > 1:
        env.setdefault("CARTE", f"{0.9 / a.ensemble:.2f}")
    commande = ["bash", str(CHAINE), cas.objet, version.env, ligne(cas)]
    if a.sec:
        print(" ".join([*(f"{k}={env[k]}" for k in ("A_PART", "ENVERS", "GARDER", "CARTE") if env.get(k)), *commande]), flush=True)
        return None
    t, journal = time.time(), Path(os.environ["S"]) / "journaux" / f"juge_{nom}_{cas.objet}.log"
    journal.parent.mkdir(parents=True, exist_ok=True)
    with open(journal, "w", encoding="utf-8") as f:
        code = subprocess.run(commande, cwd=METHODE, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
    if code or not version.carte(cas):
        fin = " | ".join(journal.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-4:])
        print(f"{nom:20s} {cas.objet:22s} ECHEC, voir {journal} : {fin}", flush=True)
        return fin or f"code {code}"
    print(f"{nom:20s} {cas.objet:22s} lue en {time.time() - t:.0f} s", flush=True)
    return None


def lire(a, L):
    """Un fil par objet : ses versions l'une après l'autre, car elles partagent ses mesures. Rend les échecs."""
    if not a.sec:
        assert os.environ.get("S") == str(Path.home() / "s"), "S doit valoir $HOME/s : le code y range ses cartes"
        manque = [x for x in ("W", "M") if not os.environ.get(x)]
        assert not manque, f"variables absentes : {', '.join(manque)} (W : dossier des poids, M : lu par labo.commun, $HOME/s convient)"
    servies, par_objet, rates = {v.pieces_de for v in a.version}, {}, {}
    for _, c in L:
        if c not in par_objet.setdefault(c.objet, []):
            par_objet[c.objet].append(c)

    def un(objet):
        for c in par_objet[objet]:
            for v in a.version:
                if r := lire_un(v, c, a, v.nom in servies):
                    rates[f"{v.nom}/{c.part + ':' if c.part else ''}{objet}"] = r

    with ThreadPoolExecutor(a.ensemble) as ex:
        list(ex.map(un, par_objet))
    return rates


# ------------------------------------------------------------------------------------------------ noter


def noter_un(tache):
    """Toutes les mesures d'une carte, sur les pixels jugés de toutes ses vues. Les mesures brutes de la version servent à toutes : le nettoyage de l'envers ne change pas la zone notée."""
    import torch
    from PIL import Image

    from labo.reel import bilan_cartes as B
    from labo.reel import frontieres as F
    from labo.reel.zones import ari_table, separation

    cle, cas, carte, brut, donnees = tache
    torch.set_num_threads(1)
    os.environ["MATERIALS_SEG_DATA"] = donnees
    verite, F.raster_de = getattr(F.verite_pixels, "ordinaire", F.verite_pixels), lambda c: torch.load(Path(brut) / f"{c}__0.pt", weights_only=False)

    def lire_verite(c):  # la vérité des chaussures du juge est rangée avec leurs photos
        return np.asarray(Image.open(Path(donnees) / cas.jeu / cas.objet / "verite/d8" / f"pose_{int(c.rsplit('_', 2)[1][1:]):02d}" / "materiau.png")).astype(np.int64) if cas.pres else verite(c)

    lire_verite.ordinaire = verite
    B.verite_pixels = F.verite_pixels = lire_verite
    carte, vues = Path(carte), sorted(Path(carte).glob(f"{cas.objet}_*_v8.npz"))
    C = B.table(cas.objet, carte)
    assert C.size, f"{cle} : aucun pixel jugé"
    seule = len(C) == 1
    f = F.mesurer_un((cas.objet, {"x": carte.parents[1]}, "reglage"))[1]["x"]
    h = hashlib.sha256()
    for v in vues:
        h.update(lire_verite(v.stem).astype(np.uint8).tobytes())
    precision, rappel = B.paires(C)
    return cle, {"ari": float(C.max() / C.sum()) if seule else ari_table(C), "matieres": len(C), "groupes": int((C.sum(0) / C.sum() > 0.01).sum()), **separation(C), "precision": precision, "rappel": rappel, "f": f[:2] if f else None,
                 "vues": len(vues), "pixels": int(C.sum()), "zone": "reglage" if cas.objet == "sneakers" else "tout", **({} if cas.objet in PREUVES else {"verite": h.hexdigest()[:12]})}


def fichier(version):
    return Path(os.environ["S"]) / "juge" / f"{version.nom}.json"


def noter(a, L):
    """Écrit `$S/juge/<version>.json`. Une carte déjà notée ne se relit que si elle a été refaite. Rend les échecs."""
    commit, rates = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=METHODE, capture_output=True, text=True).stdout.strip(), {}
    for v in a.version:
        f = fichier(v)
        f.parent.mkdir(parents=True, exist_ok=True)
        J = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"objets": {}}
        T = []
        for lot, c in L:
            cle, d = f"{lot}/{c.objet}", v.carte(c)
            if not d:
                rates[f"{v.nom}/{cle}"] = "pas de carte finie"
                continue
            age = (d / f"{c.objet}_surface.npz").stat().st_mtime
            if a.refaire or J["objets"].get(cle, {}).get("age") != age:
                T.append((age, (cle, c, str(d), str(v.ou(c)[1].parent / "brut"), str(racine(c)))))
        with ProcessPoolExecutor(a.fils) as ex:
            for (age, t), r in zip(T, [ex.submit(noter_un, t) for _, t in T]):
                try:
                    J["objets"][t[0]] = r.result()[1] | {"age": age, "carte": t[2]}
                except Exception as erreur:  # une vérité absente ne doit pas cacher les autres notes
                    rates[f"{v.nom}/{t[0]}"] = f"{type(erreur).__name__} : {erreur}"
        J |= {"version": v.nom, "env": Path(v.env).name, "recette": hashlib.sha256((METHODE / v.env).read_bytes()).hexdigest()[:12], "commit": commit}
        f.write_text(json.dumps(J, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"{v.nom} : {len(T)} cartes à noter, {len(J['objets'])} notes dans {f}", flush=True)
    return rates


# ------------------------------------------------------------------------------------------------ tableau


virgule = lambda x: "" if x is None else f"{x:.3f}".replace(".", ",")


def resumer(notes):
    """Moyenne et pire note d'un ensemble d'objets. `notes` : {"lot/objet": note}. Un nom présent dans deux lots se dit avec son lot."""
    noms = [c.split("/", 1)[1] for c in notes]
    dire = lambda c: c if noms.count(c.split("/", 1)[1]) > 1 else c.split("/", 1)[1]
    pire = lambda g: min(((g(n), dire(c)) for c, n in notes.items() if g(n) is not None), default=(None, ""))
    F = [n["f"][0] for n in notes.values() if n["f"]]
    return {"ari": float(np.mean([n["ari"] for n in notes.values()])), "pire": pire(lambda n: n["ari"]), "pures": sum(n["pures"] for n in notes.values()), "matieres": sum(n["matieres"] for n in notes.values()),
            "f": float(np.mean(F)) if F else None, "pire_f": pire(lambda n: n["f"] and n["f"][0])}


def tableau(J, lots=tuple(LOTS)):
    """Le tableau en markdown. `J` : {version: {"lot/objet": note}}."""
    entete = "| Version | Objets | ARI moyen | Pire ARI | Matières pures | F à 0,5 mm, moyen | Pire F à 0,5 mm |\n|---|---|---|---|---|---|---|"

    def bloc(cles):
        """Une ligne par version, sur les objets notés pour toutes celles qui en ont au moins un."""
        la = {v: {c for c in cles if c in N} for v, N in J.items()}
        communs = [c for c in cles if all(c in x for x in la.values() if x)]
        L = [entete]
        for v, N in J.items():
            if not la[v] or not communs:
                L.append(f"| {v} | {len(la[v])}, aucun en commun | | | | | |" if la[v] else f"| {v} | pas noté | | | | | |")
                continue
            r = resumer({c: N[c] for c in communs})
            L.append(f"| {v} | {len(communs)}{f' (sur {len(la[v])} notés)' if len(la[v]) > len(communs) else ''} | {virgule(r['ari'])} | {virgule(r['pire'][0])} `{r['pire'][1]}` | {r['pures']} sur {r['matieres']} | {virgule(r['f'])} | "
                     + (f"{virgule(r['pire_f'][0])} `{r['pire_f'][1]}` |" if r["pire_f"][1] else "|"))
        return "\n".join(L)

    S = ["# Notes de toutes les versions", "Toutes les notes viennent du même calcul : pixels jugés de toutes les vues. `sneakers` ne compte que sa zone de réglage. L'ARI d'un objet d'une seule matière est la part de sa surface restée d'un seul tenant. "
         "Une matière pure est entière à 80 % dans un groupe fait d'elle à 80 %. Chaque ligne d'un même tableau porte sur les mêmes objets."]
    for genre, titre in (("photo", "Vraies photos"), ("synthese", "Synthèse et matières mesurées")):
        ici = [l for l in lots if LOTS[l].genre == genre and any(c.startswith(f"{l}/") for N in J.values() for c in N)]
        if not ici:
            continue
        cles = {l: list(dict.fromkeys(c for N in J.values() for c in N if c.startswith(f"{l}/"))) for l in ici}
        S += [f"## {titre}", "Tous les lots réunis.", bloc([c for l in ici for c in cles[l]])]
        for l in ici:
            S += [f"### {l}", f"{LOTS[l].dit[0].upper() + LOTS[l].dit[1:]}. Vérité : {LOTS[l].verite}.", bloc(cles[l])]
            D = [f"| Objet | {' | '.join(J)} | Vérité lue |", "|---" * (len(J) + 2) + "|"]
            for c in cles[l]:
                n = [N.get(c) for N in J.values()]
                lues = {x.get("verite", "copie locale") for x in n if x}
                D.append(f"| `{c.split('/', 1)[1]}` | " + " | ".join("" if x is None else f"{virgule(x['ari'])}, {x['pures']} sur {x['matieres']}{', F ' + virgule(x['f'][0]) if x['f'] else ''}" for x in n)
                         + f" | {' et '.join(sorted(lues))}{' : **vérités différentes, notes non comparables**' if len(lues) > 1 else ''} |")
            S += ["Objet par objet : ARI, matières pures, F à 0,5 mm, et l'empreinte de la vérité lue.", "\n".join(D)]
    return "\n\n".join(S) + "\n"


# ------------------------------------------------------------------------------------------------ commande


def lots_de(t):
    L = list(LOTS) if t in ("tous", "liste") else t.split(",")
    if inconnus := [x for x in L if x not in LOTS]:
        raise argparse.ArgumentTypeError(f"lot inconnu : {', '.join(inconnus)}. Lots : {', '.join(LOTS)}")
    return L


def principal(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "liste" in argv:
        for n, l in LOTS.items():
            print(f"{n:22s} {'vraies photos' if l.genre == 'photo' else 'synthèse':14s} {', '.join(c.objet for c in l.cas)}")
        return
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("verbes", nargs="+", choices=("lire", "noter", "tableau"))
    p.add_argument("--version", action="append", required=True, help="un fichier chaine_*.env, autant de fois que de versions")
    p.add_argument("--lots", type=lots_de, required=True)
    p.add_argument("--objets", type=lambda t: t.split(","))
    p.add_argument("--ensemble", type=int, choices=(1, 2), default=1, help="objets lus à la fois sur la carte")
    p.add_argument("--fils", type=int, default=2, help="cartes notées à la fois")
    p.add_argument("--refaire", action="store_true", help="refait les cartes et les notes déjà là. Les étapes complètes de chaine.sh restent")
    p.add_argument("--sec", action="store_true", help="dit les commandes de lecture, sans rien lancer")
    p.add_argument("--sortie", type=Path, help="$S/juge/tableau.md par défaut")
    a = p.parse_args(argv)
    a.version = [Version(x) for x in a.version]
    assert len({v.nom for v in a.version}) == len(a.version), "deux versions ont le même NOM : leurs cartes se recouvriraient"
    L, rates = choisir(a)
    for o, r in rates.items():
        print(f"laissé de côté : {o}, {r}", flush=True)
    if "lire" in a.verbes:
        rates |= lire(a, L)
    if a.sec:
        return
    if "noter" in a.verbes:
        rates |= noter(a, L)
    if "tableau" in a.verbes:
        J = {v.nom: {c: n for c, n in json.loads(fichier(v).read_text(encoding="utf-8"))["objets"].items() if c.split("/")[0] in a.lots and (not a.objets or c.split("/")[1] in a.objets)} for v in a.version if fichier(v).exists()}
        t = tableau(J, a.lots)
        sortie = a.sortie or Path(os.environ["S"]) / "juge" / "tableau.md"
        sortie.parent.mkdir(parents=True, exist_ok=True)
        sortie.write_text(t, encoding="utf-8")
        print(t + f"\n{sortie}", flush=True)
    if rates:
        print(f"\n{len(rates)} manques ou échecs :\n" + "\n".join(f"  {o} : {r}" for o, r in rates.items()), flush=True)
        sys.exit(1)


if __name__ == "__main__":
    principal()
