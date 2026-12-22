"""Gestion du Volume Modal CPU persistant `matseg-spectral-cpu` sur `--profile xelema`.

Regles strictes :
- Profil Modal autorise UNIQUEMENT : `xelema` (interdiction absolue d'utiliser un autre profil).
- Calcul 100 % CPU (0 GPU demande).
- Plafond dur : 27,00 $ consommes sur `xelema` (garde avant lancement).
- Objets strictement fermes : plate, straw_hat, lot S30 (30001..30999).
- Zero dossier `verite/` envoye sur Modal pour `s09..s15`.
- Les archives `verite.tar` eventuelles de `s00..s07` / MARTINE ne sont JAMAIS extraites dans les
  chemins d'entree des predictions (`_verite_eval_only/` strictement separe).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

from spectral_physique.garde import verifier_scene_autorisee

PROFIL_AUTORISE = "xelema"
NOM_VOLUME = "matseg-spectral-cpu"
DEPOT_HF = "Xelema/materials-segmentation"
PLAFOND_CREDITS_USD = 26.50

SCENES_HF_D8 = (
    "s00_sphere_brillante",
    "s00_sphere_mate",
    "s01_sphere_coupee",
    "s02a_tache_3",
    "s02b_tache_10",
    "s02c_bande",
    "s03_croisement",
    "s04_facettes",
    "s05_rock",
    "s06a_reflets",
    "s06b_rugosite_variable",
    "s07_bol",
)

SCENES_LOCALES_D4 = (
    "s09_relief",
    "s10_sneaker",
    "s11_camera_cinema",
    "s12_montre",
    "s13_moulin_cafe",
    "s14_polaroid",
    "s15_tore_croisement",
)

ELEMENTS_MARTINE_HF = (
    "docs",
    "calibration/lights",
    "calibration/spheres/lambertian",
    "calibration/spheres/specular",
    "rock/gt",
    "rock/mvps/d8",
    "moka_pot/gt",
    "moka_pot/mvps/d8",
    "sneakers/gt",
    "sneakers/mvps/d4",
    "lego/gt",
    "lego/mvps/d8",
    "lego/mvps/d4",
)

OBJETS_MARTINE_VERITE = ("rock", "moka_pot", "sneakers", "lego")


def verifier_profil_et_budget(profil: str = PROFIL_AUTORISE) -> float:
    """Verifie que le profil est strictement `xelema` et que le budget reste sous 27,00 $."""
    if profil != PROFIL_AUTORISE:
        raise PermissionError(f"Profil Modal interdit : {profil!r} (seul {PROFIL_AUTORISE!r} est autorise).")
    proc = subprocess.run(
        ["modal", "billing", "summary", "--profile", PROFIL_AUTORISE, "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout)
    credits = abs(float(data.get("adjustments", {}).get("credits", 0.0)))
    if credits >= PLAFOND_CREDITS_USD:
        raise RuntimeError(f"Budget xelema trop proche du plafond dur 27,00 $ : {credits:.2f} $")
    return credits


def _archives_hf_autorisees(inclure_verite_eval: bool = False) -> list[tuple[str, str, str]]:
    """Retourne la liste (cle_done, chemin_hf, sous_dossier_volume) sans aucun objet ferme."""
    items: list[tuple[str, str, str]] = [
        ("synthetic__commun", "synthetic/commun.tar", "synthetic"),
    ]
    for scene in SCENES_HF_D8:
        verifier_scene_autorisee(scene)
        items.append((f"synthetic__{scene}__d8", f"synthetic/{scene}/d8.tar", "synthetic"))
        if inclure_verite_eval:
            items.append((f"verite__synthetic__{scene}", f"synthetic/{scene}/verite.tar", "_verite_eval_only/synthetic"))
    for elem in ELEMENTS_MARTINE_HF:
        verifier_scene_autorisee(elem)
        cle = "martine__" + elem.replace("/", "__")
        items.append((cle, f"martine/{elem}.tar", "martine"))
    if inclure_verite_eval:
        for obj in OBJETS_MARTINE_VERITE:
            verifier_scene_autorisee(obj)
            items.append((f"verite__martine__{obj}", f"martine/{obj}/verite.tar", "_verite_eval_only/martine"))
    for _, chemin_hf, _ in items:
        verifier_scene_autorisee(chemin_hf)
    return items


def _empaqueter_scene_locale_sans_verite(racine_sc: Path, scene: str, sortie_tar: Path) -> tuple[int, int]:
    """Archive `mvps/d4/` et `gt/` d'une scene locale en excluant strictement `verite/`."""
    verifier_scene_autorisee(scene)
    dossier_scene = racine_sc / scene
    if not dossier_scene.is_dir():
        raise FileNotFoundError(f"Scene locale introuvable : {dossier_scene}")
    n_fichiers = 0
    octets = 0
    with tarfile.open(sortie_tar, "w") as tar:
        for sous in ("mvps/d4", "gt"):
            cible = dossier_scene / sous
            if not cible.is_dir():
                raise FileNotFoundError(f"Dossier requis absent : {cible}")
            for p in sorted(cible.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(racine_sc).as_posix()
                verifier_scene_autorisee(rel)
                if "/verite/" in f"/{rel.lower()}/":
                    raise PermissionError(f"Refus d'archiver un fichier verite/ : {rel}")
                tar.add(p, arcname=rel, recursive=False)
                n_fichiers += 1
                octets += p.stat().st_size
    return n_fichiers, octets


def _verifier_tar_propre(chemin_tar: Path) -> None:
    """Verifie qu'aucun membre d'une archive ne contient `verite/` ni un objet ferme."""
    with tarfile.open(chemin_tar, "r") as tar:
        for m in tar.getmembers():
            nom = m.name.replace("\\", "/")
            verifier_scene_autorisee(nom)
            if "/verite/" in f"/{nom.lower()}/" or nom.lower().startswith("verite/"):
                raise PermissionError(f"Archive contaminée par verite/ : {nom}")


def _executer_populate_hf(inclure_verite_eval: bool = False) -> None:
    import modal

    os.environ["MODAL_PROFILE"] = PROFIL_AUTORISE
    credits = verifier_profil_et_budget(PROFIL_AUTORISE)
    print(f"Budget initial xelema : {credits:.2f} $ / 27,00 $", flush=True)

    vol = modal.Volume.from_name(NOM_VOLUME, create_if_missing=True)
    image = (
        modal.Image.debian_slim(python_version="3.13")
        .pip_install("huggingface_hub[hf_xet]")
        .env({"HF_XET_HIGH_PERFORMANCE": "1"})
    )
    app = modal.App("matseg-spectral-populate-hf")
    items = _archives_hf_autorisees(inclure_verite_eval=inclure_verite_eval)

    @app.function(image=image, cpu=4, memory=16384, timeout=3600, volumes={"/vol": vol}, serialized=True)
    def telecharger_et_extraire(liste_items: list[tuple[str, str, str]], depot_hf: str) -> dict[str, str]:
        from pathlib import Path as _Path
        import re as _re
        import shutil as _shutil
        import tarfile as _tarfile
        from huggingface_hub import hf_hub_download

        motif_ferme = _re.compile(
            r"(^|[/_\-\.\s])(plate|straw[_\-\s]?hat|s30)($|[/_\-\.\s])|(^|[^0-9])30[0-9]{3}([^0-9]|$)",
            _re.I,
        )
        done_dir = _Path("/vol/.done")
        done_dir.mkdir(parents=True, exist_ok=True)
        tmp_dir = _Path("/tmp/hf_dl")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        etat: dict[str, str] = {}
        for cle, chemin_hf, dest_rel in liste_items:
            if motif_ferme.search(chemin_hf):
                raise PermissionError(f"Objet ferme interdit : {chemin_hf}")
            marqueur = done_dir / f"{cle}.done"
            if marqueur.exists():
                etat[cle] = "skip"
                continue
            dest = _Path("/vol") / dest_rel
            dest.mkdir(parents=True, exist_ok=True)
            print(f"[HF] Telechargement {chemin_hf} -> {dest}", flush=True)
            local_tar = hf_hub_download(repo_id=depot_hf, filename=chemin_hf, repo_type="dataset", local_dir=str(tmp_dir))
            with _tarfile.open(local_tar, "r") as tf:
                membres = tf.getmembers()
                for m in membres:
                    if motif_ferme.search(m.name):
                        raise PermissionError(f"Membre ferme detecte dans {chemin_hf}: {m.name}")
                    if dest_rel != "_verite_eval_only/synthetic" and dest_rel != "_verite_eval_only/martine":
                        if "/verite/" in f"/{m.name.lower()}/":
                            raise PermissionError(f"verite/ inattendu dans {chemin_hf}: {m.name}")
                tf.extractall(path=dest, members=membres)
            _Path(local_tar).unlink(missing_ok=True)
            marqueur.write_text(chemin_hf, encoding="utf-8")
            etat[cle] = "ok"
            # Partager calibration/ et docs/ avec synthetic-cluster sans dupliquer les scenes
            if cle == "synthetic__commun":
                for sub in ("calibration", "docs"):
                    src_sub = _Path("/vol/synthetic") / sub
                    dst_sub = _Path("/vol/synthetic-cluster") / sub
                    if src_sub.is_dir():
                        dst_sub.parent.mkdir(parents=True, exist_ok=True)
                        _shutil.copytree(src_sub, dst_sub, dirs_exist_ok=True)
            vol.commit()
        return etat

    with modal.enable_output():
        with app.run():
            res = telecharger_et_extraire.remote(items, DEPOT_HF)
    print(json.dumps(res, indent=2))
    credits_apres = verifier_profil_et_budget(PROFIL_AUTORISE)
    print(f"Budget apres populate-hf xelema : {credits_apres:.2f} $ / 27,00 $", flush=True)


def _executer_upload_local_realistes(inclure_spheres_reduites: bool = True) -> None:
    import modal

    os.environ["MODAL_PROFILE"] = PROFIL_AUTORISE
    credits = verifier_profil_et_budget(PROFIL_AUTORISE)
    print(f"Budget initial xelema : {credits:.2f} $ / 27,00 $", flush=True)

    root = Path(os.environ["MATERIALS_SEG_DATA"])
    racine_sc = root / "synthetic-cluster"
    if not racine_sc.is_dir():
        raise FileNotFoundError(f"Dossier absent : {racine_sc}")

    vol = modal.Volume.from_name(NOM_VOLUME, create_if_missing=True)
    with tempfile.TemporaryDirectory(prefix="matseg_upload_") as tmp:
        tmp_path = Path(tmp)
        archives: list[tuple[str, Path]] = []
        total_bytes = 0
        for scene in SCENES_LOCALES_D4:
            tar_path = tmp_path / f"{scene}.tar"
            n_f, octets = _empaqueter_scene_locale_sans_verite(racine_sc, scene, tar_path)
            _verifier_tar_propre(tar_path)
            archives.append((scene, tar_path))
            total_bytes += tar_path.stat().st_size
            print(f"[TAR] {scene}: {n_f} fichiers, {octets / 1e6:.1f} Mo (verite/ exclu)", flush=True)
        print(f"Total a envoyer (s09..s15 d4 sans verite/) : {total_bytes / 1e9:.2f} Go", flush=True)

        with vol.batch_upload(force=True) as batch:
            for scene, tar_path in archives:
                batch.put_file(str(tar_path), f"/_incoming/{scene}.tar")
            if inclure_spheres_reduites:
                for cas in ("lambertian", "specular"):
                    d_sph = root / "derived" / "spheres" / f"{cas}_d4"
                    if d_sph.is_dir():
                        batch.put_directory(str(d_sph), f"/derived/spheres/{cas}_d4")

    image = modal.Image.debian_slim(python_version="3.13")
    app = modal.App("matseg-spectral-extract-local")

    @app.function(image=image, cpu=4, memory=8192, timeout=1800, volumes={"/vol": vol}, serialized=True)
    def extraire_incoming(scenes: list[str]) -> dict[str, int]:
        from pathlib import Path as _Path
        import re as _re
        import tarfile as _tarfile

        motif_ferme = _re.compile(
            r"(^|[/_\-\.\s])(plate|straw[_\-\s]?hat|s30)($|[/_\-\.\s])|(^|[^0-9])30[0-9]{3}([^0-9]|$)",
            _re.I,
        )
        dest = _Path("/vol/synthetic-cluster")
        dest.mkdir(parents=True, exist_ok=True)
        comptes: dict[str, int] = {}
        for scene in scenes:
            tar_p = _Path("/vol/_incoming") / f"{scene}.tar"
            if not tar_p.is_file():
                continue
            with _tarfile.open(tar_p, "r") as tf:
                membres = tf.getmembers()
                for m in membres:
                    if motif_ferme.search(m.name) or "/verite/" in f"/{m.name.lower()}/":
                        raise PermissionError(f"Membre interdit dans {tar_p}: {m.name}")
                tf.extractall(path=dest, members=membres)
            comptes[scene] = len(membres)
            tar_p.unlink(missing_ok=True)
            vol.commit()
        incoming = _Path("/vol/_incoming")
        if incoming.is_dir() and not any(incoming.iterdir()):
            incoming.rmdir()
        vol.commit()
        return comptes

    with modal.enable_output():
        with app.run():
            res = extraire_incoming.remote(list(SCENES_LOCALES_D4))
    print(json.dumps(res, indent=2))
    credits_apres = verifier_profil_et_budget(PROFIL_AUTORISE)
    print(f"Budget apres upload-local xelema : {credits_apres:.2f} $ / 27,00 $", flush=True)


def _executer_verify() -> None:
    import modal

    os.environ["MODAL_PROFILE"] = PROFIL_AUTORISE
    vol = modal.Volume.from_name(NOM_VOLUME, create_if_missing=False)
    image = modal.Image.debian_slim(python_version="3.13")
    app = modal.App("matseg-spectral-verify-vol")

    @app.function(image=image, cpu=2, memory=4096, timeout=300, volumes={"/vol": vol}, serialized=True)
    def verifier() -> dict[str, object]:
        from pathlib import Path as _Path
        import re as _re

        motif_ferme = _re.compile(
            r"(^|[/_\-\.\s])(plate|straw[_\-\s]?hat|s30)($|[/_\-\.\s])|(^|[^0-9])30[0-9]{3}([^0-9]|$)",
            _re.I,
        )
        vol_root = _Path("/vol")
        fermes: list[str] = []
        verite_sc: list[str] = []
        poses_sc: dict[str, list[str]] = {}
        for p in sorted((vol_root / "synthetic-cluster").rglob("*")) if (vol_root / "synthetic-cluster").is_dir() else []:
            rel = p.relative_to(vol_root).as_posix()
            if motif_ferme.search(rel):
                fermes.append(rel)
            if p.name.lower() == "verite":
                verite_sc.append(rel)
        for s in SCENES_LOCALES_D4:
            img_dir = vol_root / "synthetic-cluster" / s / "mvps" / "d4" / "images"
            poses_sc[s] = sorted(p.name for p in img_dir.iterdir() if p.is_dir()) if img_dir.is_dir() else []
        synth_dirs = sorted(p.name for p in (vol_root / "synthetic").iterdir() if p.is_dir()) if (vol_root / "synthetic").is_dir() else []
        mart_dirs = sorted(p.name for p in (vol_root / "martine").iterdir() if p.is_dir()) if (vol_root / "martine").is_dir() else []
        for nom in synth_dirs + mart_dirs:
            if motif_ferme.search(nom):
                fermes.append(nom)
        return {
            "objets_fermes_detectes": fermes,
            "verite_dans_synthetic_cluster": verite_sc,
            "poses_synthetic_cluster": poses_sc,
            "dossiers_synthetic": synth_dirs,
            "dossiers_martine": mart_dirs,
            "derived_spheres": sorted(p.name for p in (vol_root / "derived" / "spheres").iterdir()) if (vol_root / "derived" / "spheres").is_dir() else [],
        }

    with modal.enable_output():
        with app.run():
            info = verifier.remote()
    print(json.dumps(info, indent=2))
    if info["objets_fermes_detectes"] or info["verite_dans_synthetic_cluster"]:
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Gestion du Volume Modal CPU matseg-spectral-cpu (xelema).")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_hf = sub.add_parser("populate-hf", help="Telecharge s00..s07 + MARTINE autorises depuis Hugging Face.")
    p_hf.add_argument("--with-verite-eval-only", action="store_true")
    p_loc = sub.add_parser("upload-local-realistes", help="Upload s09..s15 d4 locaux SANS verite/.")
    p_loc.add_argument("--no-spheres", action="store_true")
    sub.add_parser("verify", help="Verifie l'integrite et l'absence de verite/ sur synthetic-cluster.")
    args = parser.parse_args()
    if args.cmd == "populate-hf":
        _executer_populate_hf(inclure_verite_eval=args.with_verite_eval_only)
    elif args.cmd == "upload-local-realistes":
        _executer_upload_local_realistes(inclure_spheres_reduites=not args.no_spheres)
    elif args.cmd == "verify":
        _executer_verify()


if __name__ == "__main__":
    main()
