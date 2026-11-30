from lidarhd_ign_route.parametres import Parametres


def ok(**kw):
    base = dict(route="D84", dossier_sortie="D:/sorties", dossier_dalles="D:/LidarHD")
    base.update(kw)
    return Parametres(**base)


def test_parametres_par_defaut_valides_avec_route_et_dossier():
    assert ok().erreurs() == []


def test_route_et_dossier_obligatoires():
    e = Parametres().erreurs()
    assert "Choisis une route." in e
    assert "Choisis le dossier de sortie." in e


def test_largeur_hors_limites():
    assert any("gauche" in m for m in ok(largeur_gauche=2).erreurs())
    assert any("droite" in m for m in ok(largeur_droite=1500).erreurs())
    assert ok(largeur_gauche=5, largeur_droite=1000).erreurs() == []


def test_mode_communes():
    assert ok(mode="communes").erreurs() == ["Choisis les communes de début et de fin."]
    assert ok(mode="communes", commune_debut="81105", commune_fin="81105").erreurs() == [
        "Les communes de début et de fin sont identiques."]
    assert ok(mode="communes", commune_debut="81105", commune_fin="81078").erreurs() == []


def test_mode_pr():
    p = ok(mode="pr", section_debut="81-D84-U-1", pr_debut="5", abscisse_debut=200,
           section_fin="81-D84-U-2", pr_fin="12")
    assert p.erreurs() == []
    assert ok(mode="pr").erreurs() == ["Choisis les PR de début et de fin (section et PR)."]


def test_mode_axe_sans_route():
    assert ok(mode="axe", route="", couche_axe="").erreurs() == ["Choisis la couche de ton axe."]
    assert ok(mode="axe", route="", couche_axe="axe_123").erreurs() == []


def test_mode_clics():
    assert ok(mode="clics").erreurs() == ["Clique deux points sur la carte (début et fin)."]
    assert ok(mode="clics", points_clics=[(0, 0), (1, 1)]).erreurs() == []


def test_sorties_et_courbes():
    assert ok(sortie_nuage=False, sortie_mnt=False, sortie_courbes=False).erreurs() == ["Coche au moins une sortie."]
    assert ok(equidistance=5, maitresse=1).erreurs() == [
        "L’équidistance des courbes maîtresses doit être ≥ celle des courbes."]


def test_classes_obligatoires_pour_le_nuage_complet():
    assert ok(classes=()).erreurs() == []                      # nuage complet non demandé
    assert ok(classes=(), sortie_complet=True).erreurs() == ["Coche au moins une classe pour le nuage complet."]


def test_classes_lidar_hd_et_preselections():
    from lidarhd_ign_route.parametres import CLASSES, CLASSES_DEFAUT, CLASSES_SOL, PRESETS
    assert sorted(CLASSES) == [1, 2, 3, 4, 5, 6, 9, 17, 64, 65, 66, 67]
    assert CLASSES_SOL == (2, 66) and 65 not in CLASSES_DEFAUT and len(CLASSES_DEFAUT) == 11
    assert all(set(v) <= set(CLASSES) for v in PRESETS.values())
    assert "nuage complet 2+66" in ok(classes=(66, 2), sortie_complet=True).resume()


def test_resume_largeur_symetrique_ou_non():
    assert "100 m de part et d’autre" in ok().resume()
    assert "50 m à gauche, 120 m à droite" in ok(largeur_gauche=50, largeur_droite=120).resume()
