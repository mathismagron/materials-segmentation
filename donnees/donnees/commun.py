"""Racine des données, marqueurs de ce qui a été téléchargé, extraction et suppression sûres."""

import hashlib
import json
import os
import shutil
import tarfile
import time
from pathlib import Path

INTERNE = ".donnees"


def racine():
    return Path(os.environ["MATERIALS_SEG_DATA"])


def interne(*parties):
    chemin = racine().joinpath(INTERNE, *parties)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    return chemin


def _fichier_marqueur(cle, suffixe=".json"):
    return interne("marqueurs", cle.replace("/", "__") + suffixe)


def marqueur(cle):
    chemin = _fichier_marqueur(cle)
    return json.loads(chemin.read_text(encoding="utf-8")) if chemin.exists() else None


def marqueurs():
    dossier = interne("marqueurs", "x").parent
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(dossier.glob("*.json"))]


def present(cle, temoin):
    """Vrai si `cle` a été téléchargée en entier, ou si `temoin` existe d'avant ce module (données locales)."""
    if _fichier_marqueur(cle, ".en_cours").exists():
        return False
    contenu = marqueur(cle)
    if contenu is not None:
        return contenu["source"].get("complet", True)
    return temoin.exists()


def extraire(archive, destination, cle, source):
    """Extrait `archive` dans `destination` et note la liste exacte des fichiers écrits dans le marqueur de `cle`."""
    en_cours = _fichier_marqueur(cle, ".en_cours")
    en_cours.touch()
    with tarfile.open(archive) as tar:
        fichiers = [m.name for m in tar.getmembers() if m.isfile()]
        tar.extractall(destination, filter="data")
    anciens = (marqueur(cle) or {}).get("fichiers", [])
    ecrire_marqueur(cle, destination, sorted(set(anciens) | set(fichiers)), source)
    en_cours.unlink()
    return fichiers


def ecrire_marqueur(cle, destination, fichiers, source):
    contenu = {
        "cle": cle,
        "destination": str(Path(destination).relative_to(racine())),
        "source": source,
        "date": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fichiers": fichiers,
    }
    _fichier_marqueur(cle).write_text(json.dumps(contenu, indent=1, ensure_ascii=False), encoding="utf-8")


def oublier(cle):
    """Supprime les fichiers listés dans le marqueur de `cle`, puis les dossiers devenus vides. Rien d'autre."""
    contenu = marqueur(cle)
    if contenu is None:
        return 0
    base = racine() / contenu["destination"]
    dossiers = set()
    for nom in contenu["fichiers"]:
        chemin = base / nom
        if chemin.is_file():
            chemin.unlink()
        dossiers.update(chemin.parents)
    for dossier in sorted(dossiers, key=lambda d: len(d.parts), reverse=True):
        if dossier.is_relative_to(base) and dossier != base and dossier.is_dir() and not any(dossier.iterdir()):
            dossier.rmdir()
    _fichier_marqueur(cle).unlink()
    return len(contenu["fichiers"])


def empreinte(chemins):
    """Date et taille de chaque fichier, résumées en une ligne : change dès qu'un fichier change, sans les lire."""
    resume = hashlib.sha256()
    for chemin in chemins:
        etat = Path(chemin).stat()
        resume.update(f"{Path(chemin).name}|{etat.st_mtime_ns}|{etat.st_size}\n".encode())
    return resume.hexdigest()


def remplacer(chemin, ecrire):
    """Écrit par `ecrire(fichier)` à côté, puis remplace `chemin` d'un coup : une coupure laisse l'ancien intact."""
    provisoire = chemin.with_name(f"{chemin.name}.{os.getpid()}.tmp")
    try:
        with open(provisoire, "wb") as f:
            ecrire(f)
            f.flush()
            os.fsync(f.fileno())
        provisoire.replace(chemin)
    finally:
        provisoire.unlink(missing_ok=True)


class Verrou:
    """Fichier tenu par un seul programme à la fois. Le système le libère même si le programme plante."""

    def __init__(self, chemin):
        self.chemin, self.fichier = chemin, None

    def prendre(self):
        """Vrai si le verrou est pris, faux si un autre programme le tient."""
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        fichier = open(self.chemin, "a+b")
        try:
            if os.name == "nt":
                import msvcrt

                fichier.seek(0)
                msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fichier.close()
            return False
        self.fichier = fichier
        return True

    def rendre(self):
        if self.fichier:
            self.fichier.close()
            self.fichier = None


def taille(chemins):
    return sum(p.stat().st_size for p in chemins if p.is_file())


def vider_temporaire():
    shutil.rmtree(interne("tmp", "x").parent, ignore_errors=True)
