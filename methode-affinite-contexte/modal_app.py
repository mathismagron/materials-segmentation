"""Lanceur Modal de la méthode : préparation des caches (CPU), entraînement (L40S), prédiction (T4).

Entraînement : `modal deploy modal_app.py`, puis `python modal_app.py t01 '{"minutes": 60}'`.

Le Volume garde les archives téléchargées de Hugging Face, les caches, les poids et les prédictions. Les archives
`verite.tar` ne sont jamais téléchargées : la notation se fait ailleurs, à partir des cartes prédites.
"""

import subprocess
from pathlib import Path

import modal

ICI = Path(__file__).resolve().parent
app = modal.App("affinite-contexte")
volume = modal.Volume.from_name("affinite-contexte", create_if_missing=True)
base = modal.Image.debian_slim(python_version="3.13").uv_pip_install(
    "torch==2.16.0", "numpy==2.5.5", "scipy==1.18.1", "trimesh==5.2.6", "embreex", "openexr", "pillow",
    "huggingface_hub[hf_xet]")
image = base.add_local_dir(str(ICI / "affinite_contexte"), "/app/affinite_contexte", ignore=["__pycache__"])
DEPOT = "Xelema/materials-segmentation"


def _archive(chemin):
    from affinite_contexte.garde import chemin_ferme
    from huggingface_hub import hf_hub_download

    local = Path("/vol/hf") / chemin
    assert not chemin_ferme(local), chemin
    if not local.exists():
        hf_hub_download(DEPOT, chemin, repo_type="dataset", local_dir="/vol/hf")
        volume.commit()
    return local


@app.function(image=image, cpu=8, memory=(8192, 32768), timeout=3600, volumes={"/vol": volume},
              env={"PYTHONPATH": "/app", "MATERIALS_SEG_DATA": "/tmp/donnees"})
def preparer(objet, refaire=False):
    from affinite_contexte.garde import scene_fermee
    from affinite_contexte.plan import OBJETS

    assert not scene_fermee(objet)
    jeu, tier, poses, recolorations = OBJETS[objet]
    voulus = [f"{objet}_{tier}_p{p:02d}_v8" for p in poses]
    if not refaire and all((Path("/vol/caches") / f"{v}.npz").exists() for v in voulus):
        return f"{objet} : déjà fait"
    racine = Path("/tmp/donnees") / jeu
    racine.mkdir(parents=True, exist_ok=True)
    archives = ([f"martine/{objet}/mvps/{tier}.tar", f"martine/{objet}/gt.tar", "martine/calibration/lights.tar",
                 "martine/docs.tar"] if jeu == "martine" else [f"synthetic/{objet}/{tier}.tar", "synthetic/commun.tar"])
    for a in archives:
        subprocess.run(["tar", "-xf", str(_archive(a)), "-C", str(racine)], check=True)
    sorties = []
    if recolorations:
        subprocess.run(["python", "-m", "affinite_contexte.extraction", jeu, objet, tier, "--poses", "0",
                        "--recolorations", *recolorations, "--sortie", "/vol/caches"], check=True)
        poses = [p for p in poses if p]
    if poses:
        r = subprocess.run(["python", "-m", "affinite_contexte.extraction", jeu, objet, tier, "--poses",
                            *map(str, poses), "--sortie", "/vol/caches"], check=True, capture_output=True, text=True)
        sorties.append(r.stdout[-300:])
    volume.commit()
    return f"{objet} : fait {sorties}"


@app.local_entrypoint()
def caches(objets: str = "", refaire: bool = False):
    from affinite_contexte.plan import OBJETS

    liste = objets.split(",") if objets else [o for o, v in OBJETS.items() if v[0] != "sphere" and
                                              not (v[0] == "synthetic" and v[1] == "d4")]
    for r in preparer.map(liste, kwargs={"refaire": refaire}, return_exceptions=True):
        print(r, flush=True)


GPU_ENV = {"PYTHONPATH": "/app", "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"}
image_gpu = base.add_local_dir(str(ICI / "affinite_contexte"), "/app/affinite_contexte", ignore=["__pycache__"]) \
                .add_local_dir(str(ICI.parent / "donnees" / "donnees"), "/app/donnees", ignore=["__pycache__"])


@app.function(image=image, cpu=4, memory=(4096, 16384), timeout=1800, volumes={"/vol": volume}, max_containers=30,
              env={"PYTHONPATH": "/app", "HF_HUB_DISABLE_PROGRESS_BARS": "1"})
def decors(lot, tailles):
    """Décors de quelques modèles d'Objaverse. Rend, par modèle, le nombre de décors écrits ou l'erreur."""
    from affinite_contexte.maillages import DEPOT as OBJAVERSE
    from affinite_contexte.maillages import fabriquer
    from huggingface_hub import get_hf_file_metadata, hf_hub_download, hf_hub_url

    faits = {}
    for uid, chemin in lot:
        try:
            if (get_hf_file_metadata(hf_hub_url(OBJAVERSE, chemin, repo_type="dataset")).size or 0) > 25e6:
                faits[uid] = "trop gros"
                continue
            f = hf_hub_download(OBJAVERSE, chemin, repo_type="dataset", local_dir="/tmp/glb")
            faits[uid] = fabriquer(uid, f, "/vol/decors", tailles)
            Path(f).unlink()
        except Exception as e:  # un modèle illisible ne doit pas arrêter le lot
            faits[uid] = f"{type(e).__name__} : {e}"[:120]
    volume.commit()
    return faits


@app.function(image=image, cpu=1, memory=4096, timeout=600, env={"PYTHONPATH": "/app"})
def choisir_modeles(n, graine):
    from affinite_contexte.maillages import choisir

    return choisir(n, graine)


@app.function(image=image, cpu=8, memory=(8192, 32768), timeout=1800, volumes={"/vol": volume}, env={"PYTHONPATH": "/app"})
def reunir_banque(taille):
    from affinite_contexte.maillages import reunir

    n = reunir("/vol/decors", taille)
    volume.commit()
    return taille, n


@app.local_entrypoint()
def banque(n: int = 40, graine: int = 0, par_lot: int = 20, tailles: str = "176:2"):
    """`tailles` : côté de grille, pixels par cellule s'ils sont imposés, et points de vue par modèle (176:2,176q4:1)."""
    import json

    t = []
    for x in tailles.split(","):
        cote, k = x.split(":")
        R, _, q = cote.partition("q")
        t.append((int(R), int(q) if q else None, int(k)))
    modeles = choisir_modeles.remote(n, graine)
    faits = {}
    for r in decors.map([modeles[i:i + par_lot] for i in range(0, n, par_lot)], kwargs={"tailles": t}, return_exceptions=True):
        faits.update(r if isinstance(r, dict) else {str(len(faits)): repr(r)[:200]})
    bons = {k: v for k, v in faits.items() if isinstance(v, int) and v}
    print(len(bons), "modèles utiles sur", n, "décors", sum(bons.values()))
    print("échecs", json.dumps([v for v in faits.values() if not isinstance(v, int)][:8]))
    print("réunis", list(reunir_banque.map([f"R{R}" + (f"q{q}" if q else "") for R, q, _ in t])))
    Path("runs/banque").mkdir(parents=True, exist_ok=True)
    Path(f"runs/banque/modeles_{graine}_{n}.json").write_text(json.dumps(faits, indent=0), encoding="utf-8")


def _sauver_souvent(secondes=180):
    """Valide le Volume à intervalles réguliers, pour ne rien perdre si le conteneur s'arrête."""
    import threading

    fini = threading.Event()

    def boucle():
        while not fini.wait(secondes):
            volume.commit()

    threading.Thread(target=boucle, daemon=True).start()
    return fini


@app.function(image=image_gpu, gpu="L40S", cpu=4, memory=(16384, 49152), timeout=4 * 3600, volumes={"/vol": volume}, env=GPU_ENV)
def entrainer(nom, options, porte="rapide"):
    from affinite_contexte import plan
    from affinite_contexte.entrainement import entrainer as boucle
    from affinite_contexte.prediction import principal

    sortie = Path("/vol/runs") / nom
    if (sortie / "fini").exists():
        return "déjà fini"
    if options.get("depart"):
        options["depart"] = f"/vol/runs/{options['depart']}/dernier.pt"
    fini = _sauver_souvent()
    boucle(sortie, **options)  # reprend tout seul où il en était si Modal a relancé le conteneur
    fini.set()
    volume.commit()
    if porte:
        volume.reload()
        cas = [c for c in getattr(plan, porte)() if (Path("/vol/caches") / f"{c[0]}.npz").exists()]
        principal(sortie / "dernier.pt", "/vol/caches", sortie / "pred", cas)
    (sortie / "fini").write_text("ok")
    volume.commit()


@app.function(image=image_gpu, gpu="L40S", cpu=4, memory=(16384, 49152), timeout=3 * 3600, volumes={"/vol": volume}, env=GPU_ENV)
def loi_echelle(nom, options):
    from affinite_contexte.echelle import comparer

    fini = _sauver_souvent()
    r = comparer(f"/vol/runs/{nom}", "/vol/decors", **options)
    fini.set()
    volume.commit()
    return r[-1]


@app.function(image=image_gpu, gpu="L40S:2", cpu=8, memory=(32768, 98304), timeout=1800, volumes={"/vol": volume}, env=GPU_ENV)
def deux_gpu(nom, arguments, coupures=(5.0, None)):
    """Répète l'entraînement de Vulcan sur deux L40S : même `torchrun`, coupé une première fois, puis repris."""
    sorties = []
    for arret in coupures:
        commande = ["torchrun", "--standalone", "--nproc_per_node=2", "-m", "affinite_contexte.entrainement", "--sortie",
                    f"/vol/runs/{nom}", *arguments] + (["--arret", str(arret)] if arret else [])
        r = subprocess.run(commande, capture_output=True, text=True, cwd="/app")
        sorties.append(r.stdout[-1500:] if r.returncode == 0 else "ECHEC " + r.stderr[-3000:])
        volume.commit()
    return sorties


@app.function(image=image_gpu, gpu="T4", cpu=2, memory=12288, timeout=3600, volumes={"/vol": volume}, env=GPU_ENV)
def predire(nom, cas, essais=8, regle=None, dossier="pred"):
    from affinite_contexte.prediction import principal

    cas = [tuple(c) for c in cas if (Path("/vol/caches") / f"{c[0]}.npz").exists()]
    b = principal(f"/vol/runs/{nom}/dernier.pt", "/vol/caches", f"/vol/runs/{nom}/{dossier}", cas, essais, regle)
    volume.commit()
    return b


@app.function(image=image_gpu, cpu=8, memory=16384, timeout=3600, volumes={"/vol": volume},
              env={"PYTHONPATH": "/app", "OMP_NUM_THREADS": "8"})
def sans_gpu(module, arguments):
    """Lance un module de la méthode sur processeur, avec le Volume comme dossier de travail."""
    r = subprocess.run(["python", "-m", f"affinite_contexte.{module}", *arguments], cwd="/vol", capture_output=True, text=True)
    volume.commit()
    if r.returncode:
        raise RuntimeError(r.stderr[-2000:])
    return r.stdout[-4000:]


@app.function(image=image_gpu, gpu="A10", cpu=8, memory=24576, timeout=2400, volumes={"/vol": volume}, env=GPU_ENV)
def porte_gpu(nom, lectures, cas, decalages=None):
    """Plusieurs lectures notées d'un coup (`porte.py`). Les cartes se notent ensuite sur le PC (`noter_porte.py`)."""
    from affinite_contexte.porte import DECALAGES, principal

    presents = [tuple(c) for c in cas if (Path("/vol/caches") / f"{c[0]}.npz").exists()]
    b = principal("/vol/runs", "/vol/caches", f"/vol/portes/{nom}", lectures, presents, decalages or DECALAGES)
    volume.commit()
    return {"cas": len(presents), "manquants": [c[0] for c in cas if tuple(c) not in presents], **b}


@app.function(image=image_gpu, gpu="A10", cpu=4, memory=24576, timeout=2400, volumes={"/vol": volume}, env=GPU_ENV)
def mesurer_gpu(noms, n=40, taille=176, essais=2):
    from affinite_contexte.entrainement import charger_reseau, mesurer

    reseaux = {x: charger_reseau(f"/vol/runs/{x}/dernier.pt", "cuda")[0] for x in noms}
    return mesurer(reseaux, "cuda", "/vol/decors", n, taille, essais)


@app.function(image=image_gpu, gpu="A10", cpu=8, memory=24576, timeout=2400, volumes={"/vol": volume}, env=GPU_ENV)
def caler_gpu(lectures, n=120):
    from affinite_contexte.porte import caler_en_simulation

    return caler_en_simulation("/vol/runs", lectures, "/vol/decors", n)


@app.local_entrypoint()
def calage(lectures: str, n: int = 120, noms: str = ""):
    """Décalage réglé en simulation, sur de vrais maillages jamais vus. Écrit `runs/calage/<lecture>.json`."""
    import json

    l = json.loads(Path(lectures).read_text(encoding="utf-8"))
    l = {k: v for k, v in l.items() if not noms or k in noms.split(",")}
    Path("runs/calage").mkdir(parents=True, exist_ok=True)
    for k, b in caler_gpu.remote(l, n).items():
        Path(f"runs/calage/{k}.json").write_text(json.dumps(b), encoding="utf-8")
        print(f"{k:14s} décalage {b['decalage']}  ARI {b['ari']}  multi {b['multi']}  homogènes ({b['n_homogenes']}) {b['homogenes']}")


@app.local_entrypoint()
def lois(noms: str, n: int = 40, taille: int = 176):
    """Perte et scores en simulation, sur les trois lois."""
    for k, v in mesurer_gpu.remote(noms.split(","), n, taille).items():
        d = {w: (x["ari_v8"], x["k_exact_v8"], x["homogene_v8"]) for w, x in v.items() if w != "perte"}
        print(f"{k:28s} perte {v['perte']:.3f}  (ARI, K exact, homogènes) {d}")


@app.function(image=image_gpu, cpu=2, memory=4096, timeout=600, volumes={"/vol": volume}, env=GPU_ENV)
def melanger(sortie, noms, parts):
    """Moyenne pondérée des poids de réseaux issus les uns des autres (E032)."""
    import torch

    lus = [torch.load(f"/vol/runs/{n}/dernier.pt", map_location="cpu", weights_only=False) for n in noms]
    ema = {k: sum(p * e["ema"][k].float() for p, e in zip(parts, lus)) for k in lus[0]["ema"]}
    Path(f"/vol/runs/{sortie}").mkdir(parents=True, exist_ok=True)
    torch.save({"config": lus[0]["config"], "ema": ema, "pas": lus[-1]["pas"], "melange": dict(zip(noms, parts))},
               f"/vol/runs/{sortie}/dernier.pt")
    volume.commit()


@app.local_entrypoint()
def soupe(sortie: str, noms: str, parts: str):
    melanger.remote(sortie, noms.split(","), [float(x) for x in parts.split(",")])


@app.local_entrypoint()
def porte(nom: str, lectures: str, lot: str = "complet"):
    """`lectures` : fichier JSON {nom de lecture: réglages}. `lot` : fonction de `plan.py` qui liste les cas."""
    import json

    from affinite_contexte import plan

    print(json.dumps(porte_gpu.remote(nom, json.loads(Path(lectures).read_text(encoding="utf-8")), getattr(plan, lot)())))


@app.local_entrypoint()
def fusion(nom: str, objets: str = ""):
    """Calage puis cartes à plusieurs poses, un conteneur par objet, sur processeur."""
    from affinite_contexte.plan import OBJETS, REALISTES

    poids = f"runs/{nom}/poids.pt"
    print(sans_gpu.remote("fusion", [poids, "--caler"]))
    liste = objets.split(",") if objets else [o for o, v in OBJETS.items() if len(v[2]) > 1 and o not in REALISTES]
    taches = [("fusion", [poids, "--sortie", f"runs/{nom}/pred_poses", "--objets", o]) for o in liste]
    for r in sans_gpu.starmap(taches, return_exceptions=True):
        print(r, flush=True)


def lancer(nom, options, porte="rapide"):
    """Lance un entraînement sur l'application déployée : il survit à une coupure de la connexion locale."""
    appel = modal.Function.from_name("affinite-contexte", "entrainer").spawn(nom, options, porte)
    print(appel.object_id)


@app.local_entrypoint()
def pred(nom: str, porte: str = "complet", paquets: int = 4, regle: str = "", dossier: str = "pred"):
    from affinite_contexte import plan

    cas = getattr(plan, porte)()
    for b in predire.starmap([(nom, cas[i::paquets], 8, regle or None, dossier) for i in range(paquets)]):
        print({k: v["K"] for k, v in b.items()})


if __name__ == "__main__":
    # python modal_app.py <nom> '<options json>' [porte], après `modal deploy modal_app.py`
    import json
    import sys

    lancer(sys.argv[1], json.loads(sys.argv[2]), *sys.argv[3:])
