import pytest

from lidarhd_ign_route.axe import points_extraction
from lidarhd_ign_route.parametres import Parametres


def _params(**kw):
    base = dict(route="D84", dossier_sortie="D:/sorties")
    base.update(kw)
    return Parametres(**base)


def test_points_extraction_cas_vides_ou_multi_lignes():
    p = _params()
    assert points_extraction(p, []) == []
    assert points_extraction(p, [[(0, 0)]]) == []
    assert points_extraction(p, [[(0, 0), (10, 0)], [(20, 0), (30, 0)]]) == []


def test_points_extraction_mode_pr_avec_marge_et_libelles():
    p = _params(
        mode="pr",
        section_debut="81-D84-U-1",
        pr_debut="5",
        abscisse_debut=200,
        section_fin="81-D84-U-2",
        pr_fin="12",
        abscisse_fin=50,
        marge_extremites=50.0,
    )
    pts = points_extraction(p, [[(0.0, 0.0), (500.0, 0.0)]])
    assert len(pts) == 2
    assert pts[0][0] == pytest.approx(50.0) and pts[0][1] == pytest.approx(0.0)
    assert pts[0][2] == "DEBUT 81-D84-U-1 PR 5+200"
    assert pts[1][0] == pytest.approx(450.0) and pts[1][1] == pytest.approx(0.0)
    assert pts[1][2] == "FIN 81-D84-U-2 PR 12+50"


def test_points_extraction_mode_clics_et_marge_plafonnee():
    p = _params(mode="clics", marge_extremites=80.0)
    # Ligne de 100 m < 2 * 80 m : marge plafonnée à total / 2 = 50 m
    pts = points_extraction(p, [[(0.0, 10.0), (100.0, 10.0)]])
    assert pts == [
        (50.0, 10.0, "DEBUT (clic)"),
        (50.0, 10.0, "FIN (clic)"),
    ]


def test_points_extraction_modes_extremites():
    ligne = [[(10.0, 20.0), (100.0, 20.0), (200.0, 50.0)]]

    pts_com = points_extraction(_params(mode="communes", commune_debut="81105", commune_fin="81078"), ligne)
    assert pts_com == [
        (10.0, 20.0, "DEBUT commune 81105"),
        (200.0, 50.0, "FIN commune 81078"),
    ]

    pts_ent = points_extraction(_params(mode="entiere", marge_extremites=50.0), ligne)
    assert pts_ent == [(10.0, 20.0, "DEBUT"), (200.0, 50.0, "FIN")]

    pts_axe = points_extraction(_params(mode="axe", marge_extremites=50.0), ligne)
    assert pts_axe == [(10.0, 20.0, "DEBUT"), (200.0, 50.0, "FIN")]
