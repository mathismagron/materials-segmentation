"""Point d'entrée des méthodes : `assurer` avant de lire un objet. Publication et vidage du cache."""

import json

from . import commun, hub, martine, paquets


def _assurer_hub(jeu, objet, quoi, temoin, obligatoire=True):
    cle = f"{jeu}/{objet}/{quoi}" if quoi != "commun" else f"{jeu}/commun"
    if commun.present(cle, temoin):
        return True
    chemin = paquets.chemin_hub(jeu, objet, quoi)
    if not obligatoire and not hub.existe(chemin):
        return False
    print(f"Hugging Face : {chemin}")
    local, commit = hub.telecharger(chemin)
    commun.extraire(local, commun.racine() / jeu, cle,
                    {"type": "huggingface", "depot": hub.depot(), "chemin": chemin, "commit": commit})
    hub.nettoyer()
    return True


def assurer(jeu, objet, tier="d8", verite=True):
    """Rend disponible sous `MATERIALS_SEG_DATA/<jeu>/` tout ce qu'il faut pour lire `objet` à la résolution `tier`.

    `jeu` : `martine`, `bonn2011`, `openillumination`, ou le dossier du banc de synthèse (`synthetic`, `synthetic-cluster`...). Ne télécharge que ce
    qui manque. Les données déjà présentes avant ce module sont reconnues et gardées. `verite` : labels des
    matériaux, à ne pas lire par une méthode, seulement par l'évaluation.
    """
    base = commun.racine() / jeu
    if jeu == "martine":
        martine.assurer(objet, tier)
        if verite and not hub.configure():
            print("Hugging Face : MATSEG_HF_DEPOT non défini, labels non cherchés")
        elif verite and not _assurer_hub(jeu, objet, "verite", base / objet / "verite/materiaux.json", obligatoire=False):
            print(f"Hugging Face : pas encore de labels pour {objet}")
        return base
    if jeu == paquets.BONN:
        return _assurer_bonn(base, objet, verite)
    if jeu == paquets.OPENILLUMINATION:
        return _assurer_openillumination(base, objet, verite)
    _assurer_hub(jeu, None, "commun", base / "calibration/lights/anisotropic.json")
    _assurer_hub(jeu, objet, tier, base / objet / "mvps" / tier / "sfm.json")
    if verite:
        _assurer_hub(jeu, objet, "verite", base / objet / "verite/materiaux.json")
    return base


def _assurer_bonn(base, objet, verite):
    """Calibration recalée et masques, puis labels, depuis notre dépôt. Les photos et le maillage restent chez leurs auteurs."""
    _assurer_hub(paquets.BONN, objet, "calibration", base / objet / "objet.json")
    if verite:
        _assurer_hub(paquets.BONN, objet, "verite", base / objet / "verite/materiaux.json")
    contenu = json.loads((base / objet / "objet.json").read_text(encoding="utf-8"))
    poses = contenu["poses"]
    if not all((base / objet / nom).exists() for nom in [contenu["maillage"], *(n for p in poses for n in p["images"])]):
        print(f"{objet} : photos ou maillage absents. Ils se prennent chez leurs auteurs, au même cadrage que les labels :\n"
              f"  python -m donnees.bonn2011 {contenu['source'].rsplit('/', 1)[-1]} --vues {len(poses)} --flashs {len(poses[0]['images'])}")
    return base


def _assurer_openillumination(base, objet, verite):
    """Caméras recalées et masques, puis labels, depuis notre dépôt. Les photos viennent de celui des auteurs, au même cadrage."""
    from . import openillumination

    _assurer_hub(paquets.OPENILLUMINATION, objet, "calibration", base / objet / "objet.json", obligatoire=False)
    if verite:
        _assurer_hub(paquets.OPENILLUMINATION, objet, "verite", base / objet / "verite/materiaux.json", obligatoire=False)
    if not openillumination.complet(objet):
        openillumination.preparer(objet)
    return base


def publier(jeu, objet, quoi, message=None):
    """Empaquète `quoi` (`d8`, `verite`, `commun`) et l'envoie sur le dépôt. Rend le commit créé."""
    chemin = paquets.chemin_hub(jeu, objet, quoi)
    local = paquets.empaqueter(jeu, objet, quoi, commun.interne("tmp", "envoi", chemin))
    try:
        taille = local.stat().st_size / 1e9
        print(f"Envoi de {chemin} ({taille:.2f} Go)")
        return hub.envoyer(local, chemin, message or f"ajoute {chemin}")
    finally:
        local.unlink()


def elements_martine_locaux():
    """Éléments de MARTINE présents en local, dans les noms de Dataverse. Les images MVS ne sont pas prises."""
    base = commun.racine() / "martine"
    elements = [e for e in ("docs", "calibration/lights", "calibration/color_checker", "calibration/spheres/lambertian",
                            "calibration/spheres/specular") if (base / e).is_dir()]
    for objet in sorted(p.name for p in base.iterdir() if p.is_dir() and (p / "mvps").is_dir()):
        if (base / objet / "gt" / "gt.ply").exists():
            elements.append(f"{objet}/gt")
        for tier in sorted(t.name for t in (base / objet / "mvps").iterdir() if (t / "sfm.json").exists()):
            elements.append(f"{objet}/mvps/{tier}")
    return elements


def deja_sur_hub(elements):
    from huggingface_hub import HfApi

    presents = {f.path for f in HfApi().list_repo_tree(hub.depot(), path_in_repo="martine", repo_type=hub.TYPE,
                                                        recursive=True) if hasattr(f, "size")}
    return {e for e in elements if paquets.chemin_hub("martine", None, e) in presents}


def vider(jeu=None, objet=None):
    """Supprime ce que ce module a téléchargé (fichiers listés dans les marqueurs), pour un jeu ou un objet."""
    prefixe = "/".join(p for p in (jeu, objet) if p)
    total = 0
    for contenu in commun.marqueurs():
        if contenu["cle"] == prefixe or contenu["cle"].startswith(prefixe + "/") or not prefixe:
            total += commun.oublier(contenu["cle"])
    commun.vider_temporaire()
    return total


def etat():
    lignes = []
    for contenu in commun.marqueurs():
        base = commun.racine() / contenu["destination"]
        octets = commun.taille(base / f for f in contenu["fichiers"])
        source = contenu["source"]
        origine = source.get("commit") or source.get("version") or ""
        lignes.append((contenu["cle"], source["type"], str(origine)[:12], len(contenu["fichiers"]), octets))
    return lignes
