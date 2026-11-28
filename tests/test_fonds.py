import urllib.parse

from lidarhd_ign_route.fonds import FONDS, WMTS_PUBLIC


def _params_uri(uri):
    return dict(urllib.parse.parse_qsl(uri, keep_blank_values=True))


def test_fonds_disponibles():
    assert set(FONDS) == {"osm", "ortho"}
    for nom, uri, fournisseur in FONDS.values():
        assert nom
        assert uri
        assert fournisseur == "wms"


def test_uri_osm_xyz():
    _nom, uri, fournisseur = FONDS["osm"]
    assert fournisseur == "wms"
    p = _params_uri(uri)
    assert p["type"] == "xyz"
    assert p["zmin"] == "0"
    assert p["zmax"] == "19"
    assert "{z}/{x}/{y}.png" in p["url"]
    assert p["url"].startswith("https://tile.openstreetmap.org/")


def test_uri_ortho_ign_wmts():
    _nom, uri, fournisseur = FONDS["ortho"]
    assert fournisseur == "wms"
    p = _params_uri(uri)
    assert p["layers"] == "ORTHOIMAGERY.ORTHOPHOTOS"
    assert p["tileMatrixSet"] == "PM_0_19"
    assert p["crs"] == "EPSG:3857"
    assert p["format"] == "image/jpeg"
    assert p["url"] == WMTS_PUBLIC
    # Le '?' et '&' de l'URL WMTS doivent être encodés dans l'URI QGIS
    assert "url=https://data.geopf.fr/wmts%3FSERVICE%3DWMTS%26REQUEST%3DGetCapabilities" in uri
