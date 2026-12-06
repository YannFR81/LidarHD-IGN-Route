"""Tests unitaires pour le lecteur WMTS en mémoire et le recalage d'axe sur l'ortho (Phase 1)."""

import math
import numpy as np
import pytest

from lidarhd_ign_route.ortho_wmts import (
    LecteurOrthoWMTS,
    coord_vers_pixel,
    coord_vers_tuile,
    X0_L93,
    Y0_L93,
    TAILLE_TUILE_L93,
    RES_L93,
)
from lidarhd_ign_route.recalage_axe import (
    analyser_profil_ortho,
    demi_largeur_recherche,
    detecter_bords_lidar,
    echantillonner_axe,
    mesurer_devers_lidar,
    recaler_axe,
)


def _tuile_route_synthetique(col, row, x_axe=635000.0, largeur_route=6.5,
                             med_offset=0.0, tirets=False, rives=False,
                             sans_mediane=False, ombre_y_min=None, ombre_y_max=None,
                             passage_pieton_y=None):
    """Génère une tuile RGB (256, 256, 3) simulant une route nord-sud centrée sur x_axe + med_offset."""
    # Fond végétation / accotement (vert/brun moyen)
    img = np.zeros((256, 256, 3), dtype=np.float32)
    img[:, :, 0] = 75.0
    img[:, :, 1] = 95.0
    img[:, :, 2] = 60.0

    xs = X0_L93 + col * TAILLE_TUILE_L93 + (np.arange(256) + 0.5) * RES_L93
    ys = Y0_L93 - row * TAILLE_TUILE_L93 - (np.arange(256) + 0.5) * RES_L93
    xx, yy = np.meshgrid(xs, ys)

    centre = x_axe + med_offset
    enrobe = np.abs(xx - centre) <= (largeur_route / 2.0)
    img[enrobe] = [85.0, 85.0, 88.0]  # enrobé sombre neutre

    if not sans_mediane:
        trait = np.abs(xx - centre) <= 0.15
        if tirets:
            # T1 : 3 m plein, 10 m vide (période 13 m)
            trait = trait & ((yy % 13.0) < 3.0)
        img[trait] = [225.0, 225.0, 225.0]

    if rives:
        rive_g = np.abs(xx - (centre - largeur_route / 2.0 + 0.3)) <= 0.15
        rive_d = np.abs(xx - (centre + largeur_route / 2.0 - 0.3)) <= 0.15
        img[rive_g | rive_d] = [220.0, 220.0, 220.0]

    if passage_pieton_y is not None:
        zone_pp = (np.abs(yy - passage_pieton_y) <= 1.5) & enrobe
        bandes = ((np.floor((xx - centre) / 0.5) % 2) == 0)
        img[zone_pp & bandes] = [230.0, 230.0, 230.0]

    if ombre_y_min is not None and ombre_y_max is not None:
        ombre = (yy >= ombre_y_min) & (yy <= ombre_y_max)
        img[ombre] = [25.0, 28.0, 25.0]  # ombre très sombre uniforme

    return img


def test_indexation_wmts_l93():
    col, row = coord_vers_tuile(635000.0, 6313500.0)
    assert col == int(math.floor(635000.0 / TAILLE_TUILE_L93))
    assert row == int(math.floor((Y0_L93 - 6313500.0) / TAILLE_TUILE_L93))
    i, j = coord_vers_pixel(635000.0, 6313500.0, col, row)
    assert 0 <= i < 256
    assert 0 <= j < 256


def test_cache_lru_borne():
    appels = []

    def fake_fetch(url):
        appels.append(url)
        return b"fake"

    def fake_decode(data):
        return np.zeros((256, 256, 3), dtype=np.float32)

    lecteur = LecteurOrthoWMTS(fetch=fake_fetch, decode=fake_decode, max_tuiles=3)
    for c in (1, 2, 3, 1, 4):
        lecteur.tuile(c, 10)
    # 1 a été re-consulté donc 2 a été évincé ; total 4 téléchargements
    assert len(appels) == 4
    assert len(lecteur._cache) == 3
    assert (1, 10) in lecteur._cache
    assert (2, 10) not in lecteur._cache


def test_demi_largeur_recherche():
    assert demi_largeur_recherche(2.5) == 7.5
    assert demi_largeur_recherche(1.0) == 6.0  # plancher 6 m
    assert demi_largeur_recherche(10.0) == 15.0  # plafond 15 m
    assert demi_largeur_recherche(9999.0) == 10.0
    assert demi_largeur_recherche(None) == 10.0


def test_echantillonner_axe_pas_10m():
    axe = [(0.0, 0.0), (0.0, 100.0)]
    profils = echantillonner_axe(axe, pas=10.0)
    assert len(profils) == 11
    assert profils[0].abscisse == pytest.approx(0.0)
    assert profils[-1].abscisse == pytest.approx(100.0)
    # Vers le nord : tangente (0, 1), normale droite (1, 0)
    assert profils[5].tx == pytest.approx(0.0)
    assert profils[5].ty == pytest.approx(1.0)
    assert profils[5].nx == pytest.approx(1.0)
    assert profils[5].ny == pytest.approx(0.0)


def test_recalage_ligne_mediane_decalee():
    """Route nord-sud avec peinture médiane décalée de +1,8 m par rapport à l'axe BD TOPO."""
    lecteur = LecteurOrthoWMTS(
        fetch=lambda u: b"",
        decode=lambda d: np.zeros((256, 256, 3), dtype=np.float32),
    )
    # Injection directe d'un générateur de tuiles synthétiques
    lecteur.tuile = lambda col, row: _tuile_route_synthetique(col, row, x_axe=635000.0, med_offset=1.8)

    axe = [(635000.0, 6313000.0), (635000.0, 6313200.0)]
    res = recaler_axe(axe, lecteur, precision_planimetrique=2.5, pas=10.0)

    fiables = [p for p in res.profils if p.fiable]
    assert len(fiables) == len(res.profils)
    for p in fiables:
        assert p.methode == "mediane"
        assert abs(p.decalage - 1.8) <= 0.15
    assert len(res.portions) == 1


def test_recalage_pointilles_t1():
    """Pointillés T1 (3 m plein / 10 m vide) : la bande ±6 m doit retrouver l'axe sur tous les profils."""
    lecteur = LecteurOrthoWMTS(fetch=lambda u: b"", decode=lambda d: None)
    lecteur.tuile = lambda col, row: _tuile_route_synthetique(
        col, row, x_axe=635000.0, med_offset=-1.4, tirets=True
    )

    axe = [(635000.0, 6313000.0), (635000.0, 6313200.0)]
    res = recaler_axe(axe, lecteur, precision_planimetrique=2.5, pas=10.0)

    fiables = [p for p in res.profils if p.fiable]
    assert len(fiables) == len(res.profils)
    for p in fiables:
        assert abs(p.decalage - (-1.4)) <= 0.15


def test_recalage_rives_sans_mediane():
    """Sans ligne médiane mais avec deux lignes de rive : méthode 'rives', milieu retrouvé."""
    lecteur = LecteurOrthoWMTS(fetch=lambda u: b"", decode=lambda d: None)
    lecteur.tuile = lambda col, row: _tuile_route_synthetique(
        col, row, x_axe=635000.0, med_offset=1.2, sans_mediane=True, rives=True
    )

    axe = [(635000.0, 6313000.0), (635000.0, 6313150.0)]
    res = recaler_axe(axe, lecteur, precision_planimetrique=2.5, pas=10.0)

    fiables = [p for p in res.profils if p.fiable]
    assert len(fiables) >= len(res.profils) - 2
    for p in fiables:
        assert p.methode == "rives"
        assert abs(p.decalage - 1.2) <= 0.25


def test_recalage_ombre_discontinuite_sans_remplissage():
    """Une zone d'ombre totale doit être marquée non recalée et couper l'axe en 2 portions."""
    lecteur = LecteurOrthoWMTS(fetch=lambda u: b"", decode=lambda d: None)
    lecteur.tuile = lambda col, row: _tuile_route_synthetique(
        col, row, x_axe=635000.0, med_offset=1.0,
        ombre_y_min=6313080.0, ombre_y_max=6313120.0,
    )

    axe = [(635000.0, 6313000.0), (635000.0, 6313200.0)]
    res = recaler_axe(axe, lecteur, precision_planimetrique=2.5, pas=10.0)

    non_recales = [p for p in res.profils if not p.fiable]
    assert len(non_recales) >= 3
    # Aucun remplissage par les voisins sur l'axe recalé : deux portions distinctes
    assert len(res.portions) == 2


def test_detecter_bords_lidar_et_secours():
    """Chaussée de 6,5 m décalée de +1,6 m bordée de fossés : milieu LiDAR retrouvé."""
    rng = np.random.default_rng(42)
    offs = rng.uniform(-9.0, 9.0, size=400)
    centre = 1.6
    rel = offs - centre
    # Chaussée en toit ±2,5 % sur [-3,25 ; +3,25], puis fossés à 35 %
    zs = np.where(
        np.abs(rel) <= 3.25,
        100.0 - 0.025 * np.abs(rel),
        100.0 - 0.025 * 3.25 - 0.35 * (np.abs(rel) - 3.25),
    )
    zs += rng.normal(0.0, 0.02, size=len(offs))
    bords = detecter_bords_lidar(offs, zs, demi_largeur=9.0)
    assert bords is not None
    milieu = 0.5 * (bords[0] + bords[1])
    assert abs(milieu - 1.6) <= 0.5

    # Secours LiDAR quand l'ortho est totalement dans l'ombre
    lecteur = LecteurOrthoWMTS(fetch=lambda u: b"", decode=lambda d: None)
    lecteur.tuile = lambda col, row: np.full((256, 256, 3), 20.0, dtype=np.float32)
    axe = [(635000.0, 6313000.0), (635000.0, 6313050.0)]
    res = recaler_axe(axe, lecteur, precision_planimetrique=2.5, pas=10.0,
                      lidar_bords_par_abscisse=lambda p: (-1.65, 4.85))
    assert all(p.fiable and p.methode == "lidar" for p in res.profils)
    assert all(abs(p.decalage - 1.6) <= 0.01 for p in res.profils)


def _bande_enrobe(offs, bord_g=-3.6, bord_d=3.6):
    bande = np.full((25, len(offs), 3), [75.0, 95.0, 55.0], dtype=np.float32)  # herbe autour
    enrobe = (offs >= bord_g) & (offs <= bord_d)
    bande[:, enrobe] = [92.0, 92.0, 92.0]
    return bande


def test_fleche_rabattement_dans_voie_ignoree():
    offs = np.arange(-8.0, 8.01, 0.2)
    bande = _bande_enrobe(offs, -5.2, 5.2)
    # Ligne médiane continue en -0.4 m
    bande[:, np.abs(offs - (-0.4)) <= 0.12] = [230.0, 230.0, 230.0]
    # Flèche de rabattement (6 m = 12 pas) dans la voie supprimée autour de +1.8 m, pointe incurvée
    for li in range(6, 18):
        decal = 0.0 if li < 13 else 0.25 * (li - 12)
        bande[li, np.abs(offs - (1.8 + decal)) <= 0.18] = [240.0, 240.0, 240.0]
    d, meth, _, _ = analyser_profil_ortho(bande, offs)
    assert meth == "mediane"
    assert abs(d - (-0.4)) <= 0.15


def test_fleche_rabattement_sur_t3():
    offs = np.arange(-8.0, 8.01, 0.2)
    bande = _bande_enrobe(offs, -3.6, 3.6)
    # T3 sur 0.0 m (traits de 3 m = 6 pas, trou 1.33 m = 3 pas)
    for li in list(range(0, 6)) + list(range(9, 15)) + list(range(18, 25)):
        bande[li, np.abs(offs - 0.0) <= 0.12] = [225.0, 225.0, 225.0]
    # Pointe incurvée de flèche de rabattement à cheval sur l'axe (2,5 m)
    for li in range(13, 18):
        decal = 0.18 * (li - 12)
        bande[li, np.abs(offs - decal) <= 0.20] = [235.0, 235.0, 235.0]
    d, meth, _, _ = analyser_profil_ortho(bande, offs)
    assert meth == "mediane"
    assert abs(d - 0.0) <= 0.25


def test_zebra_axial_centre():
    offs = np.arange(-8.0, 8.01, 0.2)
    bande = _bande_enrobe(offs, -4.5, 4.5)
    # Deux bordures continues d'îlot peint à -0.70 m et +0.70 m (écart 1,40 m)
    bande[:, np.abs(offs - (-0.70)) <= 0.12] = [225.0, 225.0, 225.0]
    bande[:, np.abs(offs - 0.70) <= 0.12] = [225.0, 225.0, 225.0]
    # Hachures obliques entre -0.6 et +0.6 m
    for li in range(0, 25, 3):
        for k in range(2):
            if li + k < 25:
                centre_h = -0.4 + 0.4 * ((li // 3) % 3)
                bande[li + k, (offs >= -0.5) & (offs <= 0.5) & (np.abs(offs - centre_h) <= 0.25)] = [220.0, 220.0, 220.0]
    d, meth, _, _ = analyser_profil_ortho(bande, offs)
    assert meth == "mediane"
    assert abs(d - 0.0) <= 0.20


def test_mesurer_devers_lidar():
    offs = np.linspace(-3.0, 3.0, 25)
    # Toit symétrique -2,5 % de chaque côté depuis l'axe (z = 100 - 0.025 * |off|)
    zs = 100.0 - 0.025 * np.abs(offs)
    res = mesurer_devers_lidar(offs, zs, demi_largeur_voie=3.0)
    assert res is not None
    pg, pd, moy = res
    assert abs(pg - 2.5) < 0.05
    assert abs(pd - (-2.5)) < 0.05
    assert abs(moy - 2.5) < 0.05
