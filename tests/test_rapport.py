from lidarhd_ign_route.parametres import Parametres
from lidarhd_ign_route.rapport import html_rapport, nom_dossier


def _params(**kw):
    base = dict(route="D84", dossier_sortie="D:/sorties")
    base.update(kw)
    return Parametres(**base)


def test_nom_dossier_modes():
    assert nom_dossier(_params(mode="entiere"), "20261128-0015") == "D84_entiere_20261128-0015"
    assert nom_dossier(_params(mode="communes", commune_debut="81105", commune_fin="81078"), "20261128") == (
        "D84_81105_a_81078_20261128"
    )
    assert nom_dossier(
        _params(
            mode="pr",
            section_debut="81-D84-U-1",
            pr_debut="5",
            abscisse_debut=200,
            section_fin="81-D84-U-2",
            pr_fin="12",
            abscisse_fin=0,
        ),
        "20261128",
    ) == "D84_PR81-D84-U-1_5+200_a_81-D84-U-2_12+0_20261128"
    assert nom_dossier(_params(mode="axe", route=""), "20261128") == "axe_axe_20261128"


def test_nom_dossier_remplace_caracteres_speciaux():
    nom = nom_dossier(_params(route="D 84/bis:1"), "2026-11-28")
    assert "/" not in nom and ":" not in nom and " " not in nom
    assert nom == "D_84_bis_1_entiere_2026-11-28"


def test_html_rapport_stats_et_formats():
    html_out = html_rapport(
        _params(),
        {
            "stats": {
                "longueur_axe": 1234.6,
                "surface_corridor": 250000.0,
                "points": 1234567,
                "densite": 4.94,
                "duree": 12.3,
            }
        },
    )
    assert "<!doctype html>" in html_out
    assert "1235 m" in html_out
    assert "25.00 ha" in html_out
    assert "1 234 567" in html_out
    assert "4.9 points/m²" in html_out
    assert "12 s" in html_out
    assert "IGN – LiDAR HD" in html_out
    assert "Licence Ouverte Etalab 2.0" in html_out
    assert "YannFR81" in html_out


def test_html_rapport_dalles_fichiers_et_alertes():
    html_out = html_rapport(
        _params(),
        {
            "alertes": ["PR 12 calculé"],
            "dalles": [
                {
                    "coordonnees_nw": "0619-6292",
                    "date_debut_acquisition": "2022-03-01Z",
                    "date_edition": "2025-04-09Z",
                    "procede_classement": "IGN_AUTO_V1",
                    "nombre_points": 24500000,
                    "fichier": r"D:\LidarHD\LHD_FXX_0619_6292_PTS_C_LAMB93_IGN69.copc.laz",
                }
            ],
            "fichiers": {
                "Nuage de sol": r"D:\sorties\D84\sol.laz",
                "Ignoré": "",
            },
        },
    )
    assert "Points d’attention" in html_out
    assert "PR 12 calculé" in html_out
    assert "0619-6292" in html_out
    assert "2022-03-01" in html_out and "2022-03-01Z" not in html_out
    assert "2025-04-09" in html_out and "2025-04-09Z" not in html_out
    assert "24 500 000" in html_out
    assert "LHD_FXX_0619_6292_PTS_C_LAMB93_IGN69.copc.laz" in html_out
    assert r"D:\LidarHD" not in html_out
    assert "Nuage de sol : sol.laz" in html_out
    assert "Ignoré" not in html_out


def test_html_rapport_echappement_html():
    html_out = html_rapport(
        _params(route="D84<script>"),
        {
            "alertes": ["Attention <img src=x onerror=alert(1)> & test"],
            "dalles": [{"coordonnees_nw": "<b>0619</b>", "fichier": "a&b.laz"}],
            "fichiers": {"<MNT>": "mnt<1>.tif"},
        },
    )
    assert "<script>" not in html_out
    assert "<img " not in html_out
    assert "<b>0619</b>" not in html_out
    assert "<MNT>" not in html_out
    assert "&lt;script&gt;" in html_out
    assert "&lt;img src=x onerror=alert(1)&gt; &amp; test" in html_out
    assert "&lt;b&gt;0619&lt;/b&gt;" in html_out
    assert "a&amp;b.laz" in html_out
    assert "&lt;MNT&gt; : mnt&lt;1&gt;.tif" in html_out
