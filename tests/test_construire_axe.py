"""axe.construire_axe : choix de l'axe selon le mode, sans QGIS (partagé avec le programme de téléchargement)."""

import pytest

from lidarhd_ign_route.axe import ErreurAxe, construire_axe, coords_geojson, longueur
from lidarhd_ign_route.parametres import Parametres


class FausseGeoplateforme:
    """Route est-ouest de 0 à 3000 m : 3 tronçons sur 3 communes, PR 0 à x=0, PR 1 à x=1000, PR 2 à x=2000."""

    def troncons(self, route, gestionnaire):
        def t(coords, insee):
            return {"geom": {"type": "LineString", "coordinates": coords},
                    "props": {"insee_commune_gauche": insee, "insee_commune_droite": insee}}
        return [t([[0, 0], [1000, 0]], "81001"), t([[1000, 0], [2000, 0]], "81002"),
                t([[3000, 0], [2000, 0]], "81003")]

    def points_de_repere(self, route, gestionnaire):
        def pr(libelle, ordre, x, statut="PR valide"):
            return {"geom": {"type": "Point", "coordinates": [x, 5]},
                    "props": {"identifiant_de_section": "81-D1-U-1", "libelle": libelle, "ordre": ordre,
                              "type_de_pr": "PR", "statut": statut}}
        return [pr("0", 1, 0), pr("1", 2, 1000), pr("2", 3, 2000, "Calculé")]


def p(**k):
    return Parametres(route="D1", gestionnaire="Tarn", marge_extremites=0, **k)


def test_coords_geojson():
    assert coords_geojson(None) == []
    assert coords_geojson({"type": "LineString", "coordinates": [[1, 2, 3], [4, 5, 6]]}) == [[(1, 2), (4, 5)]]
    assert coords_geojson({"type": "MultiLineString", "coordinates": [[[0, 0], [1, 1]], [[2, 2], [3, 3]]]}) == \
        [[(0, 0), (1, 1)], [(2, 2), (3, 3)]]
    assert coords_geojson({"type": "Point", "coordinates": [0, 0]}) == []


def test_route_entiere():
    lignes = construire_axe(p(mode="entiere"), FausseGeoplateforme(), {}, [])
    assert sum(longueur(l) for l in lignes) == pytest.approx(3000)


def test_communes():
    lignes = construire_axe(p(mode="communes", commune_debut="81001", commune_fin="81002"),
                            FausseGeoplateforme(), {}, [])
    assert len(lignes) == 1 and longueur(lignes[0]) == pytest.approx(2000)
    with pytest.raises(ErreurAxe):
        construire_axe(p(mode="communes", commune_debut="81001", commune_fin="99999"), FausseGeoplateforme(), {}, [])


def test_pr_avec_abscisse_et_alerte_calcule():
    alertes = []
    lignes = construire_axe(p(mode="pr", section_debut="81-D1-U-1", pr_debut="0", abscisse_debut=200,
                              section_fin="81-D1-U-1", pr_fin="2", abscisse_fin=0),
                            FausseGeoplateforme(), {}, alertes)
    assert longueur(lignes[0]) == pytest.approx(1800)
    assert any("calculée" in a for a in alertes)
    with pytest.raises(ErreurAxe):
        construire_axe(p(mode="pr", section_debut="81-D1-U-1", pr_debut="9", section_fin="81-D1-U-1", pr_fin="2"),
                       FausseGeoplateforme(), {}, [])


def test_clics_et_mode_inconnu():
    lignes = construire_axe(p(mode="clics"), FausseGeoplateforme(), {"clics": [(500, 20), (2500, -20)]}, [])
    assert longueur(lignes[0]) == pytest.approx(2000)
    with pytest.raises(ErreurAxe):
        construire_axe(p(mode="autre"), FausseGeoplateforme(), {}, [])
