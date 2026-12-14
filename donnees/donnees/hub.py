"""Dépôt de données du groupe sur Hugging Face : téléchargement et envoi d'archives.

Le dépôt se choisit par `MATSEG_HF_DEPOT` et sa révision par `MATSEG_HF_REVISION` (branche, étiquette ou commit).
Le jeton vient de `hf auth login` ou de `HF_TOKEN`, jamais du code.
"""

import os
import shutil

from . import commun

DEPOT_DEFAUT = "Xelema/materials-segmentation"
TYPE = "dataset"


def configure():
    return bool(os.environ.get("MATSEG_HF_DEPOT", DEPOT_DEFAUT))


def depot():
    nom = os.environ.get("MATSEG_HF_DEPOT", DEPOT_DEFAUT)
    if not nom:
        raise RuntimeError("Dépôt Hugging Face inconnu : définir MATSEG_HF_DEPOT (organisation/nom)")
    return nom


def revision():
    return os.environ.get("MATSEG_HF_REVISION", "main")


def existe(chemin_hub):
    from huggingface_hub import HfApi

    return HfApi().file_exists(depot(), chemin_hub, repo_type=TYPE, revision=revision())


def telecharger(chemin_hub):
    """Télécharge une archive du dépôt dans `.donnees/tmp/`. Rend son chemin local et le commit qui la porte."""
    from huggingface_hub import get_hf_file_metadata, hf_hub_download, hf_hub_url

    dossier = commun.interne("tmp", "hub", "x").parent
    url = hf_hub_url(depot(), chemin_hub, repo_type=TYPE, revision=revision())
    commit = get_hf_file_metadata(url).commit_hash
    chemin = hf_hub_download(depot(), chemin_hub, repo_type=TYPE, revision=commit, local_dir=dossier)
    return chemin, commit


def nettoyer():
    shutil.rmtree(commun.interne("tmp", "hub", "x").parent, ignore_errors=True)


def envoyer(local, chemin_hub, message):
    from huggingface_hub import HfApi

    info = HfApi().upload_file(path_or_fileobj=str(local), path_in_repo=chemin_hub, repo_id=depot(), repo_type=TYPE,
                               commit_message=message)
    return info.oid
