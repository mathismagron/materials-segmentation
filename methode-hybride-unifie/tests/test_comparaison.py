import numpy as np
import torch

from hybride_unifie.gnn.comparaison import TeteQualite, _donnees, composer_groupes, qualite_groupes
from hybride_unifie.gnn.modele import RegionPhysGNN
from hybride_unifie.gnn.simulateur import generer_graphe_entrainement


def _cas(graine):
    g = generer_graphe_entrainement(torch.device("cpu"), R=300, scenario=4, avec_recoloration=False,
                                    gen=torch.Generator().manual_seed(graine))
    return _donnees(g["entrees"]["raw_pool"]), g["mat_id"].numpy()


def test_groupes_disjoints_et_matiere_principale_exacte():
    for graine in range(6):
        d, matiere = _cas(graine)
        lab, mats, impur = composer_groupes(d, matiere, np.random.default_rng(graine))
        for g in np.unique(lab[lab >= 0]):
            aire = np.bincount(matiere[lab == g], d.poids_px[lab == g])
            assert mats[g] == aire.argmax()
            assert np.isclose(impur[g], 1 - aire.max() / aire.sum(), atol=1e-6)


def test_la_couverture_n_enleve_que_des_tranches_proches_du_reflet():
    d, matiere = _cas(3)
    avant = d.poids_ang.copy()
    composer_groupes(d, matiere, np.random.default_rng(3))
    large = np.asarray(d.tranches_centres_deg) >= 15
    assert np.array_equal(d.poids_ang[..., large], avant[..., large])
    assert (d.poids_ang <= avant).all()


def test_qualite_mesure_la_part_vue():
    d, _ = _cas(1)
    d.poids_ang[:150, :, 0] = 0
    d.compte_sature[:150, :, 0] = 0
    lab = np.repeat([0, 1], 150)
    q = qualite_groupes(d, lab, 2)
    assert q[0, 0] == 0
    assert (q[:, : d.n_tranches] <= 1 + 1e-6).all() and np.isfinite(q).all()


def test_la_tete_enrichie_part_des_memes_scores():
    tete = RegionPhysGNN().nonlocal_head
    x = torch.randn(5, tete[1].in_features + 28)
    assert torch.allclose(TeteQualite(tete, 28)(x), tete(x[:, :-28]), atol=1e-6)
