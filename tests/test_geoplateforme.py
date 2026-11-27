import json
import urllib.parse

import pytest

from lidarhd_ign_route.geoplateforme import (
    ErreurGeoplateforme, Geoplateforme, cle_route, cle_section, cql_texte, libelle_pr, url_getfeature,
)


def reponse(props, total=None):
    feats = [{"type": "Feature", "geometry": None, "properties": p} for p in props]
    d = {"type": "FeatureCollection", "features": feats}
    if total is not None:
        d["numberMatched"] = total
    return json.dumps(d).encode()


class FauxWfs:
    """Répond selon la couche demandée ; garde les URL appelées."""

    def __init__(self, donnees):
        self.donnees = donnees
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
        props = self.donnees[q["TYPENAMES"]]
        start, count = int(q["STARTINDEX"]), int(q["COUNT"])
        return reponse(props[start:start + count], total=len(props))


def test_cql_texte_double_les_apostrophes():
    assert cql_texte("Côtes-d'Armor") == "'Côtes-d''Armor'"


def test_url_getfeature_encode_le_filtre():
    url = url_getfeature("BDTOPO_V3:route_numerotee_ou_nommee", "gestionnaire='Tarn'", ["numero", "cleabs"])
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert q["CQL_FILTER"] == "gestionnaire='Tarn'"
    assert q["PROPERTYNAME"] == "numero,cleabs"
    assert q["OUTPUTFORMAT"] == "application/json"


def test_tri_naturel_des_routes_et_sections():
    assert sorted(["D112", "D84A", "D2", "D84", "D10"], key=cle_route) == ["D2", "D10", "D84", "D84A", "D112"]
    assert sorted(["81-D84-U-10", "81-D84-U-2"], key=cle_section) == ["81-D84-U-2", "81-D84-U-10"]


def test_routes_triees_et_pagination(monkeypatch):
    monkeypatch.setattr("lidarhd_ign_route.geoplateforme.PAGE", 2)
    wfs = FauxWfs({"BDTOPO_V3:route_numerotee_ou_nommee": [
        {"numero": "D84", "cleabs": "a"}, {"numero": "D2", "cleabs": "b"},
        {"numero": "D112", "cleabs": "c"}, {"numero": None, "cleabs": "d"}, {"numero": "D10", "cleabs": "e"},
    ]})
    routes = Geoplateforme(wfs).routes("Tarn")
    assert [r["numero"] for r in routes] == ["D2", "D10", "D84", "D112"]
    assert len(wfs.urls) == 3  # 5 objets par pages de 2


def test_cache_evite_une_seconde_requete():
    wfs = FauxWfs({"BDTOPO_V3:route_numerotee_ou_nommee": [{"numero": "D84", "cleabs": "a"}]})
    gp = Geoplateforme(wfs)
    gp.routes("Tarn")
    gp.routes("Tarn")
    assert len(wfs.urls) == 1


def test_communes_traversees_avec_noms():
    wfs = FauxWfs({
        "BDTOPO_V3:troncon_de_route": [
            {"insee_commune_gauche": "81105", "insee_commune_droite": "81105"},
            {"insee_commune_gauche": "81219", "insee_commune_droite": "81078"},
        ],
        "ADMINEXPRESS-COG.LATEST:commune": [
            {"code_insee": "81105", "nom_officiel": "Graulhet"},
            {"code_insee": "81219", "nom_officiel": "Puylaurens"},
            {"code_insee": "81078", "nom_officiel": "Damiatte"},
        ],
    })
    assert Geoplateforme(wfs).communes_traversees("D84", "Tarn") == [
        ("81078", "Damiatte"), ("81105", "Graulhet"), ("81219", "Puylaurens")]


def test_sections_pr_triees_par_ordre():
    wfs = FauxWfs({"BDTOPO_V3:point_de_repere": [
        {"identifiant_de_section": "81-D84-U-2", "libelle": "2", "ordre": 2, "abscisse": 2001, "type_de_pr": "PR", "statut": "PR valide"},
        {"identifiant_de_section": "81-D84-U-2", "libelle": "1", "ordre": 1, "abscisse": 1000, "type_de_pr": "PR", "statut": "PR valide"},
        {"identifiant_de_section": "81-D84-U-1", "libelle": "0", "ordre": 0, "abscisse": 0, "type_de_pr": "PR0", "statut": "PR0 valide"},
        {"identifiant_de_section": None, "libelle": "X", "ordre": 9},
    ]})
    s = Geoplateforme(wfs).sections_pr("D84", "Tarn")
    assert list(s) == ["81-D84-U-1", "81-D84-U-2"]
    assert [pr["libelle"] for pr in s["81-D84-U-2"]] == ["1", "2"]


def test_libelle_pr():
    assert libelle_pr({"type": "PR", "libelle": "12", "statut": "PR valide"}) == "PR 12"
    assert libelle_pr({"type": "PRF", "libelle": "36", "statut": "Calculé"}) == "PR 36 (fin) — calculé"
    assert libelle_pr({"type": "DS", "libelle": "", "statut": ""}) == "début de section"


def test_reponse_illisible_donne_une_erreur_claire():
    gp = Geoplateforme(lambda url: b"<ows:ExceptionReport>")
    with pytest.raises(ErreurGeoplateforme, match="illisible"):
        gp.routes("Tarn")


def test_reseau_injoignable():
    def panne(url):
        raise OSError("délai dépassé")
    with pytest.raises(ErreurGeoplateforme, match="injoignable"):
        Geoplateforme(panne).routes("Tarn")
