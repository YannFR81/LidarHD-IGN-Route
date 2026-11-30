"""telechargeur.application : recherche des dalles et téléchargement, avec une fausse Géoplateforme."""

import io
import time

import pytest

from lidarhd_ign_route.dalles import emprise_dalle
from lidarhd_ign_route.troncon import lire
from telechargeur.application import Application, ErreurApplication, taille_lisible
from lidarhd_ign_route.lambert import depuis_lambert93


def nom_ign(nom):
    x, y = nom.split("-")
    return "LHD_FXX_%s_%s_PTS_LAMB93_IGN69.copc.laz" % (x, y)


class FausseGeoplateforme:
    """Route de 2 km au milieu de la rangée 6292 ; la dalle 0621-6292 n'est pas publiée."""

    def troncons(self, route, gestionnaire):
        return [{"geom": {"type": "LineString", "coordinates": [[619500, 6291500], [621500, 6291500]]},
                 "props": {}}]

    def dalles(self, bbox):
        res = []
        for i in range(int(bbox[0] // 1000), int(bbox[2] // 1000) + 1):
            for j in range(int(bbox[1] // 1000) + 1, int(bbox[3] // 1000) + 2):
                nom = "%04d-%04d" % (i, j)
                if nom != "0621-6292":
                    res.append({"coordonnees_nw": nom, "url_npl": "https://ign.test/" + nom_ign(nom),
                                "nombre_points": 1000})
        return res


class Reponse(io.BytesIO):
    def __init__(self, data, code=200):
        super().__init__(data)
        self.status = code
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def ouvrir(req, timeout=None):
    return Reponse(b"" if req.get_method() == "HEAD" else b"x" * 1000) if req.get_method() != "HEAD" else \
        type("H", (), {"headers": {"Content-Length": "1000"}, "__enter__": lambda s: s,
                       "__exit__": lambda s, *a: None})()


@pytest.fixture
def app(tmp_path):
    return Application(gp=FausseGeoplateforme(), chemin_reglages=str(tmp_path / "reglages.json"), ouvrir=ouvrir)


def test_taille_lisible():
    assert taille_lisible(None) == "taille inconnue"
    assert taille_lisible(1536 * 1024 * 1024) == "1,5 Go"
    assert taille_lisible(500) == "500 octets"


def test_parametres_controles(app):
    with pytest.raises(ErreurApplication):
        app.parametres({"departement": "Tarn"})
    with pytest.raises(ErreurApplication):
        app.parametres({"departement": "Tarn", "route": "D84", "mode": "pr", "section_debut": "x"})
    with pytest.raises(ErreurApplication):
        app.parametres({"departement": "Tarn", "route": "D84", "mode": "clics", "clics": [[43.7, 2.0]]})
    lon, lat = depuis_lambert93(619600, 6291500)
    p = app.parametres({"departement": "Tarn", "route": "D84", "mode": "clics",
                        "clics": [[lat, lon], [lat, lon + 0.01]]})
    assert p.scr_clics == "EPSG:2154" and p.points_clics[0] == pytest.approx((619600, 6291500), abs=0.01)


def test_chercher_puis_telecharger(app, tmp_path):
    dossier = tmp_path / "LidarHD"
    (dossier / "bloc").mkdir(parents=True)
    (dossier / "bloc" / nom_ign("0619-6292")).write_bytes(b"deja")
    res = app.chercher({"departement": "Tarn", "route": "D84", "mode": "entiere", "largeur": 300,
                        "dossier": str(dossier)})
    etats = {d["nom"]: d["etat"] for d in res["dalles"]}
    assert etats == {"0619-6292": "présente", "0620-6292": "à télécharger", "0621-6292": "non publiée"}
    # estimation calée sur la taille réelle (HEAD : 1000 octets pour 1000 points → 1 octet par point)
    assert res["bilan"]["a_telecharger"] == 1 and res["bilan"]["octets"] == 1000
    assert any("pas encore publiée" in a for a in res["alertes"])
    assert len(res["dalles"][0]["coins"]) == 4 and res["axe"]
    assert app.reglages()["dossier"] == str(dossier)

    app.telecharger()
    for _ in range(200):
        if not app.en_cours():
            break
        time.sleep(0.02)
    e = app.etat()
    assert not e["en_cours"] and e["compte"] == {"téléchargée": 1}
    assert (dossier / nom_ign("0620-6292")).read_bytes() == b"x" * 1000
    d = lire(e["troncon"])
    assert d["parametres"]["route"] == "D84" and d["largeur_telechargement"] == 300
    assert d["dalles"] == ["0619-6292", "0620-6292"]          # 0621-6292 pas publiée : pas attendue dans QGIS
    assert e["troncon"].startswith(str(dossier / "troncons"))
    assert app.recherche["urls"] == []


def test_chercher_liens(app, tmp_path):
    f = tmp_path / "liens.txt"
    f.write_text("https://ign.test/%s\nhttps://ign.test/LHD_FXX_0619_6292_MNT_O_0M50_LAMB93_IGN69.tif\n"
                 % nom_ign("0620-6292"), encoding="utf-8")
    res = app.chercher_liens(str(f), str(tmp_path))
    assert [d["nom"] for d in res["dalles"]] == ["0620-6292"] and res["bilan"]["a_telecharger"] == 1
    assert any("écartés" in a for a in res["alertes"])
    x0, y0, x1, y1 = emprise_dalle("0620-6292")
    assert x1 > x0


def test_relance_partielle_progression(app, tmp_path):
    """« Relancer les échecs » : l'attendu ne compte que les dalles relancées (relecture Antigravity #136)."""
    res = app.chercher({"departement": "Tarn", "route": "D84", "mode": "entiere", "largeur": 900,
                        "dossier": str(tmp_path)})
    fichiers = [d["fichier"] for d in res["dalles"] if d["etat"] == "à télécharger"]
    assert len(fichiers) > 2
    app.telecharger(seulement={fichiers[0]})
    for _ in range(200):
        if not app.en_cours():
            break
        time.sleep(0.02)
    e = app.etat()
    assert list(e["dalles"]) == [fichiers[0]]
    assert e["attendu"] == e["recus"] == 1000


def test_estimation_par_bloc(tmp_path):
    """Octets par point calés bloc par bloc (JP ≈ 6,6, JQ ≈ 5 : mesuré sur la D84 le 2026-11-29)."""
    from telechargeur.application import bloc_ign
    tailles = {"JP": 66, "JQ": 50}          # octets pour 10 points

    class Tete:
        def __init__(self, n):
            self.headers = {"Content-Length": str(n)}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

    def ouvrir_tete(req, timeout=None):
        return Tete(tailles["JP" if "_JP_" in req.full_url else "JQ"])
    app = Application(gp=FausseGeoplateforme(), chemin_reglages=str(tmp_path / "r.json"), ouvrir=ouvrir_tete)
    jp = ["https://ign.test/NUALHD_LAMB93_JP_2025-04-09/%s" % nom_ign("06%02d-6284" % i) for i in range(5)]
    jq = ["https://ign.test/NUALHD_LAMB93_JQ_2025-03-14/%s" % nom_ign("06%02d-6266" % i) for i in range(3)]
    assert bloc_ign(jp[0]) == "NUALHD_LAMB93_JP_2025-04-09"
    ratios = app._octets_par_point({u: 10 for u in jp + jq})
    assert all(ratios[u] == pytest.approx(6.6) for u in jp)
    assert all(ratios[u] == pytest.approx(5.0) for u in jq)
    # au plus « maximum » requêtes : un bloc non mesuré prend la moyenne des blocs mesurés
    ratios = app._octets_par_point({u: 10 for u in jp + jq}, maximum=2)
    assert all(ratios[u] == pytest.approx(6.6) for u in jq)
    assert app._octets_par_point({}) == {}


def test_exporter_kml(app, tmp_path):
    import xml.etree.ElementTree as ET
    with pytest.raises(ErreurApplication):
        app.exporter_kml()
    dossier = tmp_path / "LidarHD"
    app.chercher({"departement": "Tarn", "route": "D84", "mode": "entiere", "largeur": 300, "dossier": str(dossier)})
    chemin = app.exporter_kml()
    assert chemin == str(dossier / "troncons" / "D84_entiere.kml")
    racine = ET.parse(chemin).getroot()
    noms = [e.text for e in racine.iter("{http://www.opengis.net/kml/2.2}name")]
    assert "Axe" in noms and "0620-6292" in noms and "DEBUT" in noms and "FIN" in noms
    assert app.exporter_kml("mon export.json").endswith("mon export.kml")
    import os
    assert os.path.basename(app.exporter_kml("..")) == "troncon.kml"


def test_departements_avec_emprise(app):
    deps = {d["code"]: d for d in app.departements()}
    assert len(deps) == 96 and all(d["emprise"] for d in deps.values())
    (lat0, lon0), (lat1, lon1) = deps["81"]["emprise"]
    assert 43.3 < lat0 < lat1 < 44.3 and 1.5 < lon0 < lon1 < 3.0       # Tarn
    (lat0, lon0), (lat1, lon1) = deps["2A"]["emprise"]
    assert 41.3 < lat0 < lat1 < 42.5 and 8.5 < lon0 < lon1 < 9.5        # Corse-du-Sud
