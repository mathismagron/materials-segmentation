import math

import torch

from affinite_contexte.descripteurs import N_CANAUX, regrouper
from affinite_contexte.modele import N_ENTREE, Rasters, Reseau, _bords, _perte_partition, rasteriser, reduire, transformer
from affinite_contexte.partition import _arbre, en_deux_temps, optimiser, partitionner, plongements, rattacher
from affinite_contexte.geometrie_sim import Forme
from affinite_contexte.melange import melanger
from affinite_contexte.simulateur import _photographier, creer_decor, habiller


def _raster(H=32, W=40, q=2):
    g = torch.Generator().manual_seed(0)
    m = torch.zeros(H, W)
    m[4:28, 6:33] = 1
    mp = m.repeat_interleave(q, 0).repeat_interleave(q, 1)
    return Rasters(torch.randn(N_ENTREE, H, W, generator=g) * m, torch.randn(6, H * q, W * q, generator=g) * mp, m, mp, q)


def test_transposition_coherente_avec_la_geometrie():
    """Transposer l'image échange x et y : la pente vers le haut devient l'opposé de la pente vers la droite."""
    r = _raster()
    t = transformer(r, 4)
    assert torch.equal(t.relief[0], -r.relief[1].T) and torch.equal(t.relief[1], -r.relief[0].T)
    deux = transformer(t, 4)
    assert torch.allclose(deux.x, r.x) and torch.allclose(deux.relief, r.relief)


def test_plongements_dans_l_ordre_du_masque():
    r = _raster()
    reseau = Reseau(c1=16, c2=16, d=48, couches=1, tetes=3, dim_z=4).eval()
    zs = plongements(reseau, r, essais=8)
    assert all(z.shape == (int(r.masque.sum()), 4) for z, _ in zs)


def test_echelle_reduite_couvre_toutes_les_cellules():
    r = _raster()
    petit = reduire(r, 2)
    assert petit.masque.shape == (16, 20) and petit.q == 2 * r.q
    attendu = r.x[:, 10:12, 10:12].mean((1, 2))
    attendu[N_CANAUX - 1] += math.log(2)  # une cellule deux fois plus grande
    assert torch.allclose(petit.x[:, 5, 5], attendu.clamp(max=1) if attendu[N_CANAUX - 1] > 1 else attendu, atol=1e-5)
    reseau = Reseau(c1=16, c2=16, d=48, couches=1, tetes=3, dim_z=4).eval()
    zs = plongements(reseau, r, essais=2, cote=20)
    assert all(z.shape == (int(r.masque.sum()), 4) for z, _ in zs)


def test_partition_retrouve_des_groupes_francs():
    m = torch.ones(60, 60)
    vrai = torch.zeros(60, 60, dtype=torch.long)
    vrai[:, 40:] = 1
    vrai[5:12, 5:12] = 2  # petit matériau de 49 cellules
    z = torch.eye(3)[vrai.flatten()] * 3 + 0.2 * torch.randn(3600, 3, generator=torch.Generator().manual_seed(1))
    e, _ = partitionner([(z, torch.tensor(3.0))], m)
    assert e.max() + 1 == 3
    for k in range(3):
        assert len(set(e[(vrai.flatten() == k).numpy()])) == 1


def test_simulateur_reproductible_et_dispositif_libre():
    a, b = creer_decor(5, "cpu", 48, n_vues=2), creer_decor(6, "cpu", 48, n_vues=2)
    assert len(a.lot.mu) != len(b.lot.mu)
    x, _, ex = habiller(a, 3)
    y, _, ey = habiller(a, 3)
    assert torch.equal(x.Y, y.Y) and torch.equal(ex, ey)
    assert torch.isfinite(x.Y).all() and len(ex) == len(x.grille)


def test_bords_autour_des_frontieres_seulement():
    e = torch.full((20, 20), -1)
    e[2:18, 2:18] = 0
    e[2:18, 10:18] = 1
    b = _bords(e)
    assert b[5, 9] and b[5, 11] and not b[5, 4] and not b[5, 16] and not b[0, 0]
    assert not _bords(torch.where(e >= 0, 0, -1)).any()


def test_nouveau_rendu_garde_les_materiaux():
    d = creer_decor(7, "cpu", 48, n_vues=2)
    a, _, ea = habiller(d, 11)
    b, _, eb = habiller(d, 11, palette_autre=3)
    assert torch.equal(ea, eb) and torch.equal(a.ok, b.ok) and not torch.equal(a.Y, b.Y)


def test_les_recipients_ont_un_fond():
    """Vu d'en haut, un rayon vertical au centre d'un récipient doit toucher son fond, pas passer au travers."""
    import random

    trouves = 0
    for s in range(400):
        f = Forme(random.Random(s), torch.Generator("cpu").manual_seed(s), "cpu")
        if f.genre != "revolution" or not f.pieces[0][3][2] or len(f.pieces) > 1:
            continue
        h, coque = f.pieces[0][3][1], f.pieces[0][3][2]
        axe = torch.tensor([[0.0, 0.0, 0.0], [0.0, 0.0, -h + coque / 2], [0.0, 0.0, h - coque / 2]])
        d = f.distances(axe)[0]
        assert d[0] > 0 and d[1] < 0 and d[2] > 0, s
        trouves += 1
    assert trouves > 5


def test_la_perte_entre_regions_juge_la_moyenne():
    """Une erreur commune à toute une région coûte. Quelques cellules isolées qui se trompent ne coûtent presque rien."""
    from affinite_contexte.modele import _perte_regions

    pos = torch.stack(torch.meshgrid(torch.arange(40.0), torch.arange(40.0), indexing="ij"), -1).view(-1, 2)
    e = (pos[:, 1] >= 20).long()
    z = torch.zeros(len(e), 4)
    z[:, 0] = 3.0 * e
    biais, g = torch.tensor(3.0), torch.Generator().manual_seed(0)
    juste = float(_perte_regions(z, e, pos, biais, g))
    bruite = z.clone()
    bruite[torch.randperm(len(e), generator=g)[:80], 0] = 1.5
    assert juste < 0.1
    assert float(_perte_regions(bruite, e, pos, biais, g)) < 2 * juste + 0.05
    assert float(_perte_regions(torch.zeros_like(z), e, pos, biais, g)) > 1.0
    assert float(_perte_regions(z, torch.zeros_like(e), pos, biais, g)) > 0.5


def test_une_arete_ne_fonde_pas_de_materiau():
    """Deux faces d'équerre : les cellules de l'arête et de la silhouette ne sont pas fiables, le reste l'est."""
    from affinite_contexte.descripteurs import N_CANAUX
    from affinite_contexte.modele import I_NORMALE
    from affinite_contexte.partition import fiables

    x = torch.zeros(N_ENTREE, 24, 24)
    x[N_CANAUX - 9] = 0.8
    x[I_NORMALE, :, :12] = 1.0
    x[I_NORMALE + 1, :, 12:] = 1.0
    x[N_CANAUX - 9, :, 20:] = 0.1  # vue rasante
    b = fiables(Rasters(x, None, torch.ones(24, 24), None, 1)).reshape(24, 24)
    assert not b[:, 11:13].any() and not b[:, 20:].any()
    assert b[1:23, 1:11].all() and b[1:23, 13:19].all()


def test_arbre_partage_entre_decalages():
    """Un arbre calculé une fois donne la même partition qu'un calcul complet à chaque décalage."""
    g = torch.Generator().manual_seed(3)
    z = torch.randn(400, 6, generator=g) * 0.9 + torch.eye(6)[torch.arange(400) % 4] * 2
    S = (4 - torch.cdist(z, z) ** 2).clamp(-8, 8)
    for d in (0.0, 1.25, 2.5):
        assert (optimiser(S, 3, d, _arbre(S.numpy())) == optimiser(S + d, 3)).all()


def test_defauts_de_photo_decalent_sans_changer_la_scene():
    """Les défauts de prise de vue gardent la scène et ses étiquettes, et restent éteints par défaut."""
    d = creer_decor(5, "cpu", 48, n_vues=2)
    x, _, ex = habiller(d, 3)
    y, _, ey = habiller(d, 3, photo=True)
    assert torch.equal(ex, ey) and torch.isfinite(y.Y).all() and torch.isfinite(y.Ya).all()
    assert not torch.equal(x.Y, y.Y) and float((x.Y - y.Y).abs().median()) < 0.2 * float(x.Y.abs().median())


def test_photographier_decale_du_bon_cote():
    H = W = 20
    rampe = torch.arange(H * W, dtype=torch.float32) % W  # vaut la colonne
    v = _photographier(rampe[:, None, None].expand(-1, 1, 3), torch.ones(H * W, dtype=torch.bool), torch.arange(H * W), H, W, 0.0, 0.5, 0.5)
    assert torch.allclose(v.view(H, W, 3)[5:15, 5:15, 0], rampe.view(H, W)[5:15, 5:15] + 0.5, atol=0.02)


def test_perte_de_partition_vise_le_niveau():
    """Nulle quand la vraie partition gagne avec la marge. Positive, et corrigée par le biais, quand le niveau est faux."""
    g = torch.Generator().manual_seed(1)
    e = torch.arange(900) % 30 // 10
    pos = torch.stack([torch.arange(900) // 30, torch.arange(900) % 30], 1).float()
    z = torch.eye(3)[e] * 3 + 0.05 * torch.randn(900, 3, generator=g)  # écart au carré de 18 entre matières
    assert float(_perte_partition(z, e, pos, torch.tensor(5.0), g)) == 0
    trop = torch.tensor(24.0, requires_grad=True)  # tout fusionne
    p = _perte_partition(z, e, pos, trop, g)
    p.backward()
    assert float(p) > 0.5 and float(trop.grad) > 0
    peu = torch.tensor(-3.0, requires_grad=True)  # tout se coupe
    p = _perte_partition(z, e, pos, peu, g)
    p.backward()
    assert float(p) > 0.1 and float(peu.grad) < 0


def test_deux_temps_retrouve_des_groupes_et_garde_un_objet_entier():
    g = torch.Generator().manual_seed(4)
    vrai = torch.arange(600) % 3
    z = torch.eye(3)[vrai] * 3 + 0.3 * torch.randn(600, 3, generator=g)
    S = (5 - torch.cdist(z, z) ** 2).clamp(-8, 8)
    regions, (un, trois) = en_deux_temps(S, 3, [40.0, 0.0])
    un, trois = un[regions], trois[regions]
    assert un.max() == 0 and trois.max() == 2
    assert all(len(set(trois[(vrai == k).numpy()])) == 1 for k in range(3))


def test_rattachement_coherent_avec_la_partition():
    """Reclasser les appuis eux-mêmes ne change pas une partition optimale, à une et à deux étapes."""
    g = torch.Generator().manual_seed(5)
    vrai = torch.multinomial(torch.tensor([0.8, 0.15, 0.05]), 500, replacement=True, generator=g)
    zs = [(torch.eye(3)[vrai] * 1.6 + 0.45 * torch.randn(500, 3, generator=g), torch.tensor(2.0)) for _ in range(2)]
    ia = torch.arange(500)
    S = sum((b - torch.cdist(z, z) ** 2).clamp(-8, 8) for z, b in zs) / 2
    e = optimiser(S, 3, 0.5)
    (f,), _ = rattacher(zs, ia, [(e, 0.5)])
    assert (f == e).mean() > 0.995


def test_blocs_decales_restent_alignes_sur_les_cellules():
    """Un réseau qui recopie un canal : la moyenne par bloc décalé doit revenir aux bonnes cellules."""
    r = _raster()

    class Copie(torch.nn.Module):
        biais = torch.tensor(1.0)

        def forward(self, rs):
            return (torch.stack([x.x[:3] for x in rs]),)

    seul = r.x[:3, r.masque > 0].T
    fixes = torch.stack([z for z, _ in plongements(Copie(), r, 4, cote=20, tous=True)])
    decales = torch.stack([z for z, _ in plongements(Copie(), r, 4, cote=20, tous=True, phases=True)])
    ecart = lambda z: float((z.mean(0) - seul).pow(2).mean())
    assert ecart(decales) < 0.9 * ecart(fixes)  # chaque cellule pèse plus dans sa propre moyenne que ses voisines


def test_regrouper_somme_les_mesures_avant_les_descripteurs():
    d = creer_decor(5, "cpu", 48, n_vues=3)
    lot, _, e = habiller(d, 3)
    gros, vers = regrouper(lot, 2)
    assert gros.H == 24 and gros.q == 2 * lot.q and len(vers) == len(lot.grille)
    assert torch.equal(vers[lot.cellule], gros.cellule)  # un pixel reste dans la même nouvelle cellule par les deux chemins
    assert torch.equal(gros.cellule[gros.rep], torch.arange(len(gros.grille)))
    assert int(gros.touchees.max()) < len(gros.grille) and gros.touchees.shape[1] == lot.touchees.shape[1]
    assert torch.isfinite(rasteriser(gros).x).all()
    meme, v = regrouper(lot, 1)
    assert meme is lot and torch.equal(v, torch.arange(len(lot.grille)))


def test_melange_de_poids(tmp_path):
    petit = dict(c1=8, c2=8, d=24, couches=1, tetes=3, dim_z=4, c_relief=4)
    rs = [Reseau(**petit) for _ in range(2)]
    for i, r in enumerate(rs):
        torch.save({"config": r.config, "ema": r.state_dict(), "pas": i}, tmp_path / f"{i}.pt")
    m = melanger([tmp_path / "0.pt", tmp_path / "1.pt"], [0.25, 0.75])
    k = "entree.weight"
    assert torch.allclose(m["ema"][k], 0.25 * rs[0].state_dict()[k] + 0.75 * rs[1].state_dict()[k])
