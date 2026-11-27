import math

import pytest

from lidarhd_ign_route.axe import (
    ErreurAxe, Graphe, localiser, longueur, morceau, point_a, prolonger, troncon_entre_points,
)


def route_droite():
    """Route est-ouest de 0 à 3000 m en 3 tronçons, plus une bretelle de 200 m vers le nord à x=1000."""
    return [
        [(0, 0), (500, 0), (1000, 0)],
        [(1000, 0), (2000, 0)],
        [(3000, 0), (2000, 0)],          # tronçon saisi à l'envers
        [(1000, 0), (1000, 200)],        # bretelle
    ]


def test_graphe_et_chemin_principal():
    g = Graphe(route_droite())
    assert len(g) == 4
    ligne = g.chemin_principal()
    assert longueur(ligne) == pytest.approx(3000)
    assert {ligne[0], ligne[-1]} == {(0.0, 0.0), (3000.0, 0.0)}


def test_composantes_triees_par_longueur():
    g = Graphe(route_droite() + [[(10000, 0), (10100, 0)]])
    comps = g.composantes()
    assert len(comps) == 2
    assert len(comps[0]) == 5


def test_chemin_discontinu():
    g = Graphe([[(0, 0), (100, 0)], [(500, 0), (600, 0)]])
    a, _ = g.noeud_proche((0, 0))
    b, _ = g.noeud_proche((600, 0))
    with pytest.raises(ErreurAxe, match="discontinu"):
        g.chemin(a, b)


def test_localiser_point_a_et_morceau():
    ligne = [(0, 0), (100, 0), (100, 100)]
    assert localiser(ligne, (50, 10)) == (pytest.approx(50), pytest.approx(10))
    assert localiser(ligne, (110, 60)) == (pytest.approx(160), pytest.approx(10))
    assert point_a(ligne, 150) == pytest.approx((100, 50))
    m = morceau(ligne, 50, 150)
    assert m == [pytest.approx((50, 0)), (100, 0), pytest.approx((100, 50))]
    assert longueur(m) == pytest.approx(100)


def test_prolonger():
    p = prolonger([(0, 0), (10, 0)], 5, 20)
    assert p[0] == pytest.approx((-5, 0)) and p[-1] == pytest.approx((30, 0))


def test_troncon_entre_deux_pr_avec_abscisses_et_marge():
    g = Graphe(route_droite())
    # PR à 2 m de l'axe, en x=600 et x=2400 ; « PR + 100 m » au début, « PR + 0 » à la fin, marge 50 m
    ligne, infos = troncon_entre_points(g, (600, 2), (2400, -2), marge=50, decalage_a=100)
    assert ligne[0] == pytest.approx((650, 0))
    assert ligne[-1] == pytest.approx((2450, 0))
    assert infos["ecart_a"] == pytest.approx(2) and infos["ecart_b"] == pytest.approx(2)


def test_abscisse_au_dela_du_troncon_voisin_suit_la_route():
    # route en L : 0→1000 vers l'est en 4 tronçons de 250 m, puis 1000 m vers le nord en 4 tronçons
    lignes = [[(x, 0), (x + 250, 0)] for x in range(0, 1000, 250)]
    lignes += [[(1000, y), (1000, y + 250)] for y in range(0, 1000, 250)]
    g = Graphe(lignes)
    # « PR » en (100, 0) + 50 m → fin en (900, 0) + 700 m : la fin doit tourner au nord, pas filer à l'est
    ligne, _ = troncon_entre_points(g, (100, 0), (900, 0), decalage_a=50, decalage_b=700)
    assert ligne[0] == pytest.approx((150, 0))
    assert ligne[-1] == pytest.approx((1000, 600))


def test_troncon_prolonge_au_dela_du_bout_de_route():
    g = Graphe(route_droite())
    ligne, _ = troncon_entre_points(g, (10, 0), (2990, 0), marge=50)
    assert ligne[0] == pytest.approx((-40, 0))
    assert ligne[-1] == pytest.approx((3040, 0))


def test_point_trop_loin_de_la_route():
    g = Graphe(route_droite())
    with pytest.raises(ErreurAxe, match="à 500 m"):
        troncon_entre_points(g, (600, 500), (2400, 0), tolerance=100)


def test_fin_avant_debut():
    g = Graphe(route_droite())
    with pytest.raises(ErreurAxe, match="avant"):
        troncon_entre_points(g, (600, 0), (2400, 0), decalage_a=2000)


def test_deux_points_proches_du_meme_noeud():
    g = Graphe(route_droite())
    ligne, _ = troncon_entre_points(g, (600, 0), (700, 0))
    assert ligne[0] == pytest.approx((600, 0)) and ligne[-1] == pytest.approx((700, 0))
    ligne, _ = troncon_entre_points(g, (1300, 0), (1200, 0))   # même tronçon, saisi à rebours de l'axe
    assert ligne[0] == pytest.approx((1300, 0)) and ligne[-1] == pytest.approx((1200, 0))


def test_plus_loin_pour_les_communes():
    g = Graphe(route_droite())
    debut = [g.noeud_proche((0, 0))[0], g.noeud_proche((1000, 0))[0]]   # commune A : x de 0 à 1000
    fin = [g.noeud_proche((2000, 0))[0], g.noeud_proche((3000, 0))[0]]  # commune B : x de 2000 à 3000
    a = g.plus_loin(debut, fin)
    b = g.plus_loin(fin, [a])
    assert g.coord[a] == (0.0, 0.0) and g.coord[b] == (3000.0, 0.0)
    assert math.isclose(longueur(g.chemin(a, b)), 3000)
