import json

import pytest

from lidarhd_ign_route.parametres import Parametres
from lidarhd_ign_route.troncon import (
    ErreurTroncon, chemin_defaut, contenu, ecrire, lire, nom_troncon, valeurs_parametres,
)


def p_pr():
    return Parametres(route="D84", gestionnaire="Tarn", mode="pr", section_debut="81-D84-U-4", pr_debut="23",
                      abscisse_debut=0, section_fin="81-D84-U-4", pr_fin="25", abscisse_fin=150)


def test_nom_et_chemin(tmp_path):
    assert nom_troncon(p_pr()) == "D84_PR81-D84-U-4_23+0_a_81-D84-U-4_25+150.json"
    assert nom_troncon(Parametres(route="D84", mode="entiere")) == "D84_entiere.json"
    assert nom_troncon(Parametres(route="D84", mode="communes", commune_debut="81187", commune_fin="81078")) == \
        "D84_81187_a_81078.json"
    assert nom_troncon(Parametres(route="D84", mode="clics")).startswith("D84_clics_2")
    assert chemin_defaut(str(tmp_path), p_pr()).startswith(str(tmp_path / "troncons"))


def test_aller_retour(tmp_path):
    p = Parametres(route="D84", gestionnaire="Tarn", mode="clics", points_clics=[(619000.5, 6291000.0), (620000, 6292000)],
                   scr_clics="EPSG:2154", marge_extremites=50)
    chemin = ecrire(str(tmp_path / "troncons" / "t.json"), contenu(p, 300, {"0620-6292", "0619-6292"}, r"D:\LidarHD"))
    brut = json.loads(open(chemin, encoding="utf-8").read())
    assert brut["dalles"] == ["0619-6292", "0620-6292"] and brut["largeur_telechargement"] == 300
    d = lire(chemin)
    q = Parametres(**valeurs_parametres(d))
    assert q.mode == "clics" and q.points_clics == [(619000.5, 6291000.0), (620000, 6292000)]
    assert q.scr_clics == "EPSG:2154" and q.route == "D84" and q.gestionnaire == "Tarn"
    assert Parametres(**valeurs_parametres(lire(ecrire(str(tmp_path / "pr.json"), contenu(p_pr(), 300, []))))) \
        .abscisse_fin == 150


def test_fichiers_refuses(tmp_path):
    f = tmp_path / "x.json"
    f.write_text("pas du json", encoding="utf-8")
    with pytest.raises(ErreurTroncon):
        lire(str(f))
    f.write_text(json.dumps({"format": "autre"}), encoding="utf-8")
    with pytest.raises(ErreurTroncon):
        lire(str(f))
    f.write_text(json.dumps({"format": "lidarhd-ign-route/troncon", "version": 1, "parametres": {"mode": "pr"}}),
                 encoding="utf-8")
    with pytest.raises(ErreurTroncon):
        lire(str(f))
    with pytest.raises(ErreurTroncon):
        contenu(Parametres(route="D84", mode="axe"), 300, [])
