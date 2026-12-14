"""Téléchargement de MARTINE depuis Harvard Dataverse, version figée, avec vérification des MD5.

Les archives de Dataverse ont des chemins relatifs à la racine du jeu (`rock/mvps/d8/...`). Elles s'extraient donc
telles quelles dans `MATERIALS_SEG_DATA/martine/`. Les deux fichiers de `docs/` ne sont pas sur Dataverse : ils
viennent du dépôt GitHub de MARTINE, à un commit fixé.
"""

import hashlib
import json
import os
import time
import urllib.error
import urllib.request

from . import commun

SERVEUR = "https://dataverse.harvard.edu"
DOI = "doi:10.7910/DVN/2BEPEH"
VERSION = "4.0"
GITHUB = "https://raw.githubusercontent.com/martine-benchmark/martine-dataset"
COMMIT = "97cdb2f90faecca609d1c765a05326ad1a41f40b"
DOCS = ["docs/mvps_led_exclusions.json", "docs/DATA_FORMAT.md"]
JEU = "martine"
ENTETES = {"User-Agent": "matseg-donnees/0.1"}
ESSAIS = 4


def _ouvrir(url, entetes=None):
    requete = urllib.request.Request(url, headers={**ENTETES, **(entetes or {})})
    return urllib.request.urlopen(requete, timeout=120)


def catalogue():
    """Archives de la version figée : une entrée par fichier, gardée en cache sous `.donnees/`."""
    cache = commun.interne(f"martine-dataverse-{VERSION}.json")
    if not cache.exists():
        url = f"{SERVEUR}/api/datasets/:persistentId/versions/{VERSION}?persistentId={DOI}"
        with _ouvrir(url) as reponse:
            fichiers = json.load(reponse)["data"]["files"]
        entrees = [
            {
                "element": f.get("directoryLabel") or "",
                "nom": f["dataFile"]["filename"],
                "taille": f["dataFile"]["filesize"],
                "id": f["dataFile"]["id"],
                "md5": f["dataFile"].get("md5") or f["dataFile"]["checksum"]["value"],
            }
            for f in fichiers
        ]
        cache.write_text(json.dumps(entrees, indent=1), encoding="utf-8")
    return json.loads(cache.read_text(encoding="utf-8"))


def archives(element):
    return sorted((a for a in catalogue() if a["element"] == element and a["nom"].endswith(".tar")), key=lambda a: a["nom"])


def md5(chemin):
    h = hashlib.md5()
    with open(chemin, "rb") as f:
        while bloc := f.read(1 << 22):
            h.update(bloc)
    return h.hexdigest()


def telecharger(url, chemin, taille, empreinte):
    """Télécharge `url` dans `chemin`, reprend un téléchargement coupé, vérifie la taille et le MD5."""
    partiel = chemin.with_name(chemin.name + ".part")
    for essai in range(ESSAIS):
        debut = partiel.stat().st_size if partiel.exists() else 0
        if debut > taille:
            partiel.unlink()
            debut = 0
        try:
            if debut < taille:
                with _ouvrir(url, {"Range": f"bytes={debut}-"} if debut else None) as reponse:
                    mode = "ab" if debut and reponse.status == 206 else "wb"
                    with open(partiel, mode) as f:
                        while bloc := reponse.read(1 << 22):
                            f.write(bloc)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as erreur:
            if essai == ESSAIS - 1:
                raise
            print(f"  coupure ({erreur}), reprise dans {5 * (essai + 1)} s")
            time.sleep(5 * (essai + 1))
            continue
        if partiel.stat().st_size == taille and md5(partiel) == empreinte:
            partiel.replace(chemin)
            return chemin
        partiel.unlink()
    raise RuntimeError(f"{url} : taille ou MD5 faux après {ESSAIS} essais")


def source():
    """`auto` (défaut) : copie du dépôt Hugging Face du groupe si elle existe, sinon Dataverse. Ou `dataverse`,
    `huggingface`. Variable d'environnement `MATSEG_MARTINE_SOURCE`."""
    return os.environ.get("MATSEG_MARTINE_SOURCE", "auto")


def depuis_hub(element):
    """Prend l'élément sur le dépôt Hugging Face du groupe (`martine/<element>.tar`). Rend vrai si c'est fait."""
    from . import hub

    if source() == "dataverse" or not hub.configure():
        return False
    chemin = f"{JEU}/{element}.tar"
    try:
        trouve = hub.existe(chemin)
    except Exception as erreur:
        if source() == "huggingface":
            raise
        print(f"Hugging Face injoignable ({erreur}), repli sur Dataverse")
        return False
    if not trouve:
        if source() == "huggingface":
            raise FileNotFoundError(f"{chemin} absent du dépôt {hub.depot()}")
        return False
    print(f"Hugging Face : {chemin}")
    local, commit = hub.telecharger(chemin)
    commun.extraire(local, commun.racine() / JEU, f"{JEU}/{element}",
                    {"type": "huggingface", "depot": hub.depot(), "chemin": chemin, "commit": commit,
                     "copie_de": f"MARTINE {VERSION}, {DOI}"})
    hub.nettoyer()
    return True


def assurer_element(element, obligatoire=True):
    """Télécharge et extrait toutes les archives d'un élément (`rock/mvps/d8`, `rock/gt`, `calibration/lights`)."""
    cle = f"{JEU}/{element}"
    if depuis_hub(element):
        return True
    liste = archives(element)
    if not liste:
        if obligatoire:
            raise ValueError(f"{element} n'existe pas dans MARTINE {VERSION}")
        return False
    destination = commun.racine() / JEU
    deja = {a["nom"] for a in (commun.marqueur(cle) or {}).get("source", {}).get("archives", [])}
    for archive in liste:
        if archive["nom"] in deja:
            continue
        debut = time.time()
        print(f"MARTINE : {archive['nom']} ({archive['taille'] / 1e9:.2f} Go)")
        chemin = telecharger(f"{SERVEUR}/api/access/datafile/{archive['id']}", commun.interne("tmp", archive["nom"]),
                             archive["taille"], archive["md5"])
        duree = time.time() - debut
        print(f"  {archive['taille'] / 1e6 / duree:.1f} Mo/s, extraction")
        faites = [a for a in liste if a["nom"] in deja | {archive["nom"]}]
        source = {"type": "dataverse", "doi": DOI, "version": VERSION, "archives": faites,
                  "complet": len(faites) == len(liste)}
        commun.extraire(chemin, destination, cle, source)
        chemin.unlink()
        deja.add(archive["nom"])
    return True


def assurer_docs():
    cle = f"{JEU}/docs"
    if commun.present(cle, commun.racine() / JEU / DOCS[0]):
        return
    if depuis_hub("docs"):
        return
    destination = commun.racine() / JEU
    for nom in DOCS:
        with _ouvrir(f"{GITHUB}/{COMMIT}/{nom}") as reponse:
            contenu = reponse.read()
        (destination / nom).parent.mkdir(parents=True, exist_ok=True)
        (destination / nom).write_bytes(contenu)
    commun.ecrire_marqueur(cle, destination, DOCS, {"type": "github", "commit": COMMIT})


def assurer(objet, tier="d8"):
    """Images MVPS d'un objet à une résolution, sa vérité terrain, la calibration des LED et les exclusions."""
    base = commun.racine() / JEU
    assurer_docs()
    if not commun.present(f"{JEU}/calibration/lights", base / "calibration/lights/anisotropic.json"):
        assurer_element("calibration/lights")
    if not commun.present(f"{JEU}/{objet}/gt", base / objet / "gt/gt.ply"):
        if not assurer_element(f"{objet}/gt", obligatoire=False):
            print(f"MARTINE : {objet} n'a pas de vérité terrain")
    if not commun.present(f"{JEU}/{objet}/mvps/{tier}", base / objet / "mvps" / tier / "sfm.json"):
        assurer_element(f"{objet}/mvps/{tier}")


def assurer_spheres():
    base = commun.racine() / JEU
    for nom in ("lambertian", "specular"):
        element = f"calibration/spheres/{nom}"
        if not commun.present(f"{JEU}/{element}", base / element / "sphere.json"):
            assurer_element(element)
