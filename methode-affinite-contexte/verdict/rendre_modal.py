"""Rend les scènes du verdict gelé dans un seul conteneur Modal (L40S), puis rapatrie les rendus bruts. Adapté de
`banc-synthese/modal_rendre.py`, avec le même Blender officiel 4.2.8 et le même `blender/rendre.py`.

Lancer après `fabriquer.py preparer`, avec MATERIALS_SEG_DATA posée :
    modal run methode-affinite-contexte/verdict/rendre_modal.py [--scenes v01_corne,v02_etoile]
Sans `--scenes`, les neuf scènes préparées sont rendues. Le nombre d'échantillons est celui de `scene.json` : 4096, et
16384 pour la cavité. Chaque scène finie est écrite au Volume. Une relance saute ce qui y est déjà, et n'ouvre aucun
GPU s'il ne reste qu'à rapatrier. La clé d'une scène contient l'empreinte de ses entrées : une scène préparée à nouveau
avec un autre contenu est rendue à nouveau.
"""

import hashlib
import json
import os
import subprocess
import tarfile
import threading
import time
import uuid
from pathlib import Path

import modal

VERSION, BRANCHE = "4.2.8", "4.2"
SHA = "238812c5be9ac53e69c833eaf8b6d78990a6d6b1e50a5300db20782581015167"
ARCHIVE = f"blender-{VERSION}-linux-x64"
POSES = [0, 8, 10, 13, 24, 73, 77, 83]
ENTREES = ("scene.json", "geometrie.npz")
LIMITE_S = 40 * 60
MARGE_S = 90
# Dans le conteneur, ce fichier est à la racine de /root : le dépôt n'existe que sur le PC.
DEPOT = Path(__file__).resolve().parents[2] if modal.is_local() else Path("/root")

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("wget", "xz-utils", "libxrender1", "libxi6", "libxkbcommon0", "libsm6", "libxxf86vm1",
                 "libxfixes3", "libgl1", "libegl1", "libglib2.0-0", "libx11-6", "libxext6")
    .run_commands(
        f"wget -q https://download.blender.org/release/Blender{BRANCHE}/{ARCHIVE}.tar.xz -O /tmp/b.tar.xz",
        f"echo '{SHA}  /tmp/b.tar.xz' | sha256sum -c -",
        "tar -xJf /tmp/b.tar.xz -C /opt && rm /tmp/b.tar.xz",
        f"/opt/{ARCHIVE}/blender -b --factory-startup --version",
    )
    .add_local_file(DEPOT / "banc-synthese" / "blender" / "rendre.py", "/root/rendre.py")
)
app = modal.App("affinite-verdict")
volume = modal.Volume.from_name("affinite-verdict", create_if_missing=True)


def debut_session(session):
    """Heure du premier démarrage, gardée au Volume : si Modal relance le conteneur, la borne de temps court toujours."""
    repere = Path("/vol/sessions") / session
    if not repere.exists():
        repere.parent.mkdir(parents=True, exist_ok=True)
        repere.write_text(str(time.time()), encoding="utf-8")
        volume.commit()
    return float(repere.read_text(encoding="utf-8"))


def rendre_scene(nom, cle, reste_s):
    """Rend une scène sur le disque du conteneur, puis écrit son archive au Volume."""
    dossier = Path("/vol") / cle
    verite = Path("/tmp") / cle
    brut = verite / "brut"
    verite.mkdir(parents=True, exist_ok=True)
    for f in ENTREES:
        (verite / f).write_bytes((dossier / "entree" / f).read_bytes())
    commande = [f"/opt/{ARCHIVE}/blender", "-b", "--factory-startup", "--python-exit-code", "1", "-P",
                "/root/rendre.py", "--", str(verite), "--gpu", "--sortie", str(brut), "--poses", *map(str, POSES)]
    debut = time.time()
    with subprocess.Popen(commande, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as p:
        minuterie = threading.Timer(reste_s, p.kill)
        minuterie.start()
        for ligne in p.stdout:
            if ligne.startswith(("pose", "GPU", "Traceback")) or "rror" in ligne:
                print(f"{nom} | {ligne.rstrip()}", flush=True)
        p.wait()
        minuterie.cancel()
    if p.returncode:
        raise RuntimeError(f"blender a échoué ou a été arrêté, code {p.returncode}")
    provisoire = dossier / "brut.tar.partiel"
    with tarfile.open(provisoire, "w") as a:
        a.add(brut, arcname="brut")
    provisoire.replace(dossier / "brut.tar")
    duree = time.time() - debut
    (dossier / "fait.json").write_text(json.dumps({"scene": nom, "poses": POSES, "duree_s": round(duree, 1)}),
                                       encoding="utf-8")
    volume.commit()
    return duree


@app.function(image=image, gpu="L40S", cpu=8, memory=16384, timeout=LIMITE_S, retries=0, max_containers=1,
              volumes={"/vol": volume})
def rendre(scenes: dict, session: str) -> list:
    volume.reload()
    fin = debut_session(session) + LIMITE_S - MARGE_S
    subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"])
    bilan = []
    for nom, cle in scenes.items():
        if (Path("/vol") / cle / "fait.json").exists():
            bilan.append(f"{nom} : déjà rendue")
            continue
        if time.time() > fin - 30:
            bilan.append(f"{nom} : pas commencée, borne de {LIMITE_S // 60} minutes atteinte")
            continue
        try:
            bilan.append(f"{nom} : rendue en {rendre_scene(nom, cle, fin - time.time()):.0f} s")
        except Exception as e:
            bilan.append(f"{nom} : échec, {e}")
        print(bilan[-1], flush=True)
    return bilan


def cle_scene(nom, verite):
    """Nom de la scène et empreinte de ses entrées. La version du code n'y compte pas."""
    desc = json.loads((verite / "scene.json").read_text(encoding="utf-8"))
    desc.pop("version_code", None)
    h = hashlib.sha256(json.dumps([desc, POSES], sort_keys=True).encode())
    h.update((verite / "geometrie.npz").read_bytes())
    return f"{nom}-{h.hexdigest()[:12]}"


def finie_au_volume(cle):
    try:
        return any(Path(e.path).name == "fait.json" for e in volume.listdir(f"/{cle}"))
    except (FileNotFoundError, modal.exception.NotFoundError):
        return False


def brut_complet(verite):
    return all((verite / "brut" / f"pose_{k:02d}" / "b" / "fait").exists() for k in POSES)


@app.local_entrypoint()
def main(scenes: str = ""):
    banc = Path(os.environ["MATERIALS_SEG_DATA"]) / "verdict-affinite"
    noms = scenes.split(",") if scenes else sorted(p.parents[1].name for p in banc.glob("v0*/verite/scene.json"))
    a_faire = {}
    for nom in noms:
        verite = banc / nom / "verite"
        if (banc / nom / "mvps").exists() or brut_complet(verite):
            print(f"{nom} : déjà rapatriée")
        else:
            a_faire[nom] = cle_scene(nom, verite)
    a_rendre = {nom: cle for nom, cle in a_faire.items() if not finie_au_volume(cle)}
    if a_rendre:
        with volume.batch_upload(force=True) as envoi:
            for nom, cle in a_rendre.items():
                for f in ENTREES:
                    envoi.put_file(str(banc / nom / "verite" / f), f"/{cle}/entree/{f}")
        print(f"à rendre : {', '.join(a_rendre)}")
        print("\n".join(rendre.remote(a_rendre, uuid.uuid4().hex)))
    manquantes = []
    for nom, cle in a_faire.items():
        if not finie_au_volume(cle):
            manquantes.append(nom)
            continue
        verite = banc / nom / "verite"
        archive = verite / "brut.tar"
        with open(archive, "wb") as f:
            for morceau in volume.read_file(f"/{cle}/brut.tar"):
                f.write(morceau)
        with tarfile.open(archive) as t:
            t.extractall(verite, filter="data")
        archive.unlink()
        print(f"{nom} : brut rapatrié, {'complet' if brut_complet(verite) else 'INCOMPLET'}")
    if manquantes:
        raise SystemExit(f"scènes à relancer : {', '.join(manquantes)}")
