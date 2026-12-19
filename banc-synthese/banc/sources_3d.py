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
    "movie_camera_1930": {
        "uid": "9310aa5cc17043949589a4eee7d08164",
        "chemin_objaverse": "glbs/000-025/9310aa5cc17043949589a4eee7d08164.glb",
        "sha256": "48f9b022816499ff45fd42d9ff881d5452b5ea8291a087ff65ca447e46016801",
    },
    "coffee_grinder": {
        "uid": "2aff2683d357453ab534dc55f3edf735",
        "chemin_objaverse": "glbs/000-144/2aff2683d357453ab534dc55f3edf735.glb",
        "sha256": "ba436c5acbd4ded832f0b558899721df3f93dbcd816e2b012bb4cd801af31d67",
    },
    "polaroid_camera": {
        "uid": "920ad62faa9d4aa48bc6e9535f3d07fe",
        "chemin_objaverse": "glbs/000-130/920ad62faa9d4aa48bc6e9535f3d07fe.glb",
        "sha256": "198c5cd70e38e0bd466783062e8f1f4b887fe74203546fe16e89247ea6ba8f13",
    },
}
MODELES_KHRONOS = {
    "chronograph_watch": {
        "modele": "ChronographWatch",
        "url": "https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/main/Models/ChronographWatch/glTF-Binary/ChronographWatch.glb",
        "page": "https://github.com/KhronosGroup/glTF-Sample-Assets/tree/main/Models/ChronographWatch",
        "auteur": "Darmstadt Graphics Group GmbH (d'après Chronograph Watch Mudmaster de graphiccompressor)",
        "licence": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "sha256": "8e875fcd83efb433afed9ef1c18b2c2b2e075e2bf48371cadfd2a3cf529f1aef",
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


def modele_khronos(nom):
    """Modèle Khronos glTF-Sample-Assets (GLB) sous `sources/khronos/<modele>.glb`."""
    m = MODELES_KHRONOS[nom]
    chemin = dossier_sources() / "khronos" / f"{m['modele']}.glb"
    telecharger(m["url"], chemin, "sha256", m["sha256"])
    ecrire_licence(chemin, {
        "nom": nom, "titre": m["modele"], "auteur": m["auteur"], "page": m["page"],
        "licence": m["licence"], "licence_url": m["licence_url"],
        "source_fichier": "KhronosGroup/glTF-Sample-Assets (GitHub), GLB", "sha256": m["sha256"],
        "attribution": f"« {m['modele']} » par {m['auteur']} ({m['page']}), {m['licence']}. "
                       "Modifié pour le banc : mis à l'échelle, étiquettes par slot et matériaux Cycles réalistes.",
    })
    return chemin


def principal():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("noms", nargs="*", default=[*MODELES, *MODELES_KHRONOS, *TEXTURES])
    for nom in ap.parse_args().noms:
        if nom in MODELES:
            modele(nom)
        elif nom in MODELES_KHRONOS:
            modele_khronos(nom)
        elif nom in TEXTURES:
            texture(nom)
        else:
            raise SystemExit(f"inconnu : {nom}")


if __name__ == "__main__":
    principal()
