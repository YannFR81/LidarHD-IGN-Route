import pytest

from lidarhd_ign_route.lambert import depuis_lambert93, ligne_vers_gps, vers_lambert93


def test_point_origine_lambert93():
    # 3° E, 46,5° N : point d'origine de la projection Lambert 93
    x, y = vers_lambert93(3.0, 46.5)
    assert x == pytest.approx(700000.0, abs=0.01) and y == pytest.approx(6600000.0, abs=0.01)


def test_aller_retour_tarn():
    # environs de Graulhet (dalle 0619-6292) : aller-retour au millimètre près
    for x, y in ((619500.0, 6291500.0), (1242000.0, 7110000.0), (150000.0, 6200000.0)):
        lon, lat = depuis_lambert93(x, y)
        x2, y2 = vers_lambert93(lon, lat)
        assert x2 == pytest.approx(x, abs=0.001) and y2 == pytest.approx(y, abs=0.001)
    lon, lat = depuis_lambert93(619500.0, 6291500.0)
    assert 1.9 < lon < 2.1 and 43.7 < lat < 43.8


def test_ligne_vers_gps_ordre_leaflet():
    (lat, lon), = ligne_vers_gps([(700000.0, 6600000.0)])
    assert lat == pytest.approx(46.5, abs=1e-6) and lon == pytest.approx(3.0, abs=1e-6)
