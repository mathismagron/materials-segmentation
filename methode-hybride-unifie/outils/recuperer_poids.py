"""Télécharge les artefacts publiés pour E002 et vérifie les empreintes avant extraction."""

import argparse
import hashlib
from pathlib import Path
import shutil
import tarfile
from tempfile import TemporaryDirectory

from huggingface_hub import hf_hub_download

DEPOT = "Xelema/materials-segmentation"
REVISION = "c7cb5f0845e676456cc5a8903990129c07e4890b"
PREFIXE = "poids/hybride-unifie"
FICHIERS = {
    "phase4b_l40s_v45/best.pt": "a815ccf285f5b71a8a95b70f628c182caf9d30f2abb527cda27a6c791aca1c9e",
    "duel_v4/dora_dino_weights.pt": "a6cee484271eebfd9afac0769438c0617f3e9ae489c9a91492efa138b352b977",
    "micro_v16.tar": "b5cb478b65328e835a485b6d1f3ace098a63e59c78199ebf72940d94b05a71e4",
}


def verifier(chemin: Path, attendu: str):
    with chemin.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != attendu:
            raise ValueError(f"Empreinte SHA-256 incorrecte pour {chemin}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sortie", type=Path, default=Path("runs/E004"))
    args = parser.parse_args()
    racine = args.sortie
    for nom, sha in FICHIERS.items():
        chemin = racine / PREFIXE / nom
        if not chemin.is_file():
            hf_hub_download(DEPOT, f"{PREFIXE}/{nom}", repo_type="dataset", revision=REVISION, local_dir=racine)
        verifier(chemin, sha)
        print(f"SHA-256 vérifié pour {nom}")
    # Installer uniquement les données numériques. Le code recalcule les caches pickle.
    dest = racine.parent / "micro_v16"
    with tarfile.open(racine / PREFIXE / "micro_v16.tar") as archive, TemporaryDirectory(dir=racine) as tmp:
        for membre in archive:
            path = Path(membre.name)
            if not membre.isfile() or path.suffix not in (".npz", ".json"):
                continue
            if (len(path.parts) != 3 or path.parts[0] != "micro_v16"
                    or path.parts[1] not in ("packs", "zeroshot_v16", "dora_v16")):
                raise ValueError(f"Chemin inattendu {path}")
            cible = dest / path.parts[1] / path.name
            extrait = Path(tmp) / path.name
            with archive.extractfile(membre) as source, extrait.open("wb") as sortie:
                shutil.copyfileobj(source, sortie)
            if cible.exists():
                with extrait.open("rb") as f:
                    verifier(cible, hashlib.file_digest(f, "sha256").hexdigest())
            else:
                cible.parent.mkdir(parents=True, exist_ok=True)
                extrait.rename(cible)
    print(f"Données vérifiées dans {dest}")


if __name__ == "__main__":
    main()
