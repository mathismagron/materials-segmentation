"""Téléchargement reproductible des assets externes des scènes réalistes : modèles 3D et cartes de relief.

Tout est écrit hors dépôt, sous `MATERIALS_SEG_DATA/sources/`, avec à côté de chaque fichier un
`<fichier>.licence.json` (source, auteur, licence, attribution, empreinte). Un fichier présent dont l'empreinte est
juste n'est pas retéléchargé. Les empreintes attendues sont figées ici.

    uv run python -m banc.sources_3d                 # tout
    uv run python -m banc.sources_3d bluehills leather_white
"""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

from banc.commun import racine

AGENT = "banc-synthese (BE PBI 3D)"
MODELES = {
    "bluehills": {
        "uid": "9b2d0dcb628e4457a709d52817eda679",
        "chemin_objaverse": "glbs/000-029/9b2d0dcb628e4457a709d52817eda679.glb",
        "sha256": "f451b5429d6f7d00f1dd1007da6c0894cf4c98f59e3b9bc0f582d0bc54dda068",
    },
}
TEXTURES = {
    "leather_white": "22be5703093d5f11e12b5db634ec0ed5",
    "waffle_pique_cotton": "e8244fc9e4ede64cc42670e52f8124cb",
    "cotton_jersey": "2cc7b452e1a386fcffb4b21607bb9778",
    "hessian_230": "bf186005106d58e29d9015194c662641",
    "scuba_suede": "fb78a86eb1bd6460c067dde9783335c4",
    "bi_stretch": "7a1986c4a0aa9405fafc782c11ff7116",
}
RESOLUTION_TEXTURE = "4k"
MODELES_POLYHAVEN = {
    "Camera_01": "7f7960da2d59aa9652794e1558576b61",
    "alarm_clock_01": "a3b0c38d2567920cdd13d6a2747bd574",
    "spray_paint_bottles": "41926490d5b7e4e1ec7f38b0b499adb7",
    "portable_searchlight": "263d24bb6851007353871bf3b6e9cf65",
}
RESOLUTION_MODELE = "4k"


def dossier_sources():
    return racine() / "sources"


def lire_json(url):
    requete = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(requete, timeout=120) as r:
        return json.loads(r.read())


def empreinte(chemin, algorithme):
    h = hashlib.new(algorithme)
    with open(chemin, "rb") as f:
        for bloc in iter(lambda: f.read(1 << 20), b""):
            h.update(bloc)
    return h.hexdigest()


def telecharger(url, chemin, algorithme, attendu):
    if chemin.exists() and empreinte(chemin, algorithme) == attendu:
        print(f"déjà là : {chemin}")
        return
    chemin.parent.mkdir(parents=True, exist_ok=True)
    partiel = chemin.with_name(chemin.name + ".part")
    requete = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(requete, timeout=600) as r, open(partiel, "wb") as f:
        for bloc in iter(lambda: r.read(1 << 20), b""):
            f.write(bloc)
    obtenu = empreinte(partiel, algorithme)
    if obtenu != attendu:
        partiel.unlink()
        raise RuntimeError(f"{url} : {algorithme} {obtenu}, attendu {attendu}")
    partiel.replace(chemin)
    print(f"téléchargé : {chemin} ({chemin.stat().st_size / 1e6:.1f} Mo)")


def ecrire_licence(chemin, contenu):
    Path(str(chemin) + ".licence.json").write_text(json.dumps(contenu, indent=1, ensure_ascii=False),
                                                    encoding="utf-8")


def modele(nom):
    m = MODELES[nom]
    chemin = dossier_sources() / "objaverse" / f"{m['uid']}.glb"
    telecharger(f"https://huggingface.co/datasets/allenai/objaverse/resolve/main/{m['chemin_objaverse']}", chemin,
                "sha256", m["sha256"])
    fiche = lire_json(f"https://api.sketchfab.com/v3/models/{m['uid']}")
    licence = fiche.get("license") or {}
    auteur = fiche["user"]
    ecrire_licence(chemin, {
        "nom": nom, "titre": fiche["name"], "auteur": auteur.get("displayName") or auteur["username"],
        "compte": auteur["username"], "page": fiche["viewerUrl"], "licence": licence.get("label"),
        "licence_url": licence.get("url") or "https://creativecommons.org/licenses/by/4.0/",
        "source_fichier": "Objaverse 1.0 (allenai/objaverse sur Hugging Face), copie du GLB de Sketchfab",
        "sha256": m["sha256"],
        "attribution": f"« {fiche['name']} » par {auteur.get('displayName') or auteur['username']} "
                       f"({fiche['viewerUrl']}), {licence.get('label')}. Modifié pour le banc : matériaux d'origine "
                       "remplacés, maillage mis à l'échelle, subdivisé et déplacé.",
    })
    return chemin


def texture(nom):
    fichiers = lire_json(f"https://api.polyhaven.com/files/{nom}")
    exr = fichiers["Displacement"][RESOLUTION_TEXTURE]["exr"]
    if exr["md5"] != TEXTURES[nom]:
        raise RuntimeError(f"{nom} : Poly Haven annonce le md5 {exr['md5']}, figé ici {TEXTURES[nom]}")
    chemin = dossier_sources() / "polyhaven" / nom / Path(exr["url"]).name
    telecharger(exr["url"], chemin, "md5", TEXTURES[nom])
    info = lire_json(f"https://api.polyhaven.com/info/{nom}")
    ecrire_licence(chemin, {
        "nom": nom, "titre": info.get("name"), "auteurs": list(info.get("authors", {})),
        "page": f"https://polyhaven.com/a/{nom}", "licence": "CC0 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "taille_mm": info.get("dimensions"), "carte": f"Displacement {RESOLUTION_TEXTURE} EXR", "md5": TEXTURES[nom],
        "usage": "carte de hauteur seule, pour un déplacement géométrique. Couleur, AO et rugosité non utilisées",
    })
    return chemin


def modele_polyhaven(nom):
    """Modèle Poly Haven en glTF avec ses textures, sous `sources/polyhaven_modeles/<nom>/`. Le md5 du .gltf est figé
    ici, ceux des fichiers qu'il inclut (géométrie, textures) sont lus dans l'API et vérifiés."""
    entree = lire_json(f"https://api.polyhaven.com/files/{nom}")["gltf"][RESOLUTION_MODELE]["gltf"]
    if entree["md5"] != MODELES_POLYHAVEN[nom]:
        raise RuntimeError(f"{nom} : Poly Haven annonce le md5 {entree['md5']}, figé ici {MODELES_POLYHAVEN[nom]}")
    dossier = dossier_sources() / "polyhaven_modeles" / nom
    chemin = dossier / Path(entree["url"]).name
    telecharger(entree["url"], chemin, "md5", entree["md5"])
    for relatif, fichier in entree["include"].items():
        telecharger(fichier["url"], dossier / relatif, "md5", fichier["md5"])
    info = lire_json(f"https://api.polyhaven.com/info/{nom}")
    ecrire_licence(chemin, {
        "nom": nom, "titre": info.get("name"), "auteurs": list(info.get("authors", {})),
        "page": f"https://polyhaven.com/a/{nom}", "licence": "CC0 1.0",
        "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/", "taille_mm": info.get("dimensions"),
        "fichier": f"glTF {RESOLUTION_MODELE}", "md5": entree["md5"],
        "inclus": {k: v["md5"] for k, v in entree["include"].items()},
        "usage": "géométrie, UV, couleur, rugosité et normales des textures. Étiquettes de matériau et métallicité "
                 "fixées par le banc, par zone",
    })
    return chemin


def principal():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("noms", nargs="*", default=[*MODELES, *TEXTURES, *MODELES_POLYHAVEN])
    for nom in ap.parse_args().noms:
        if nom in MODELES:
            modele(nom)
        elif nom in TEXTURES:
            texture(nom)
        elif nom in MODELES_POLYHAVEN:
            modele_polyhaven(nom)
        else:
            raise SystemExit(f"inconnu : {nom}")


if __name__ == "__main__":
    principal()
