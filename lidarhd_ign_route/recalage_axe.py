"""Cœur algorithmique du recalage d'axe BD TOPO sur l'ortho HR 20 cm (Phase 1).

Module pur Python + numpy, sans dépendance à l'interface QGIS.
Conforme à CAHIER_DES_CHARGES.md §16 :
- profils perpendiculaires tous les 10 m,
- bande longitudinale ± 6 m (adaptée aux pointillés T1 : 3 m plein / 10 m vide),
- chaîne de priorité : médiane peinte → rives peintes → bords d'enrobé → bords LiDAR,
- suivi continu des candidats par programmation dynamique (évite de sauter sur les lignes de rive),
- contrôle LiDAR (seuil 1,5 m) et contrôle de saut sur la tendance locale (0,5 m),
- aucun remplissage en silence : les zones non fiables restent vides sur l'axe recalé.
"""

from dataclasses import dataclass, field
import math
from typing import Optional
import numpy as np


PAS_DEFAUT = 10.0
DEMI_BANDE_LONGI = 6.0
PAS_LONGI = 0.5
PAS_TRANS = 0.2
SEUIL_CONTROLE_LIDAR = 1.5
SEUIL_SAUT_LOCAL = 0.85


@dataclass
class Profil:
    abscisse: float
    x: float
    y: float
    tx: float
    ty: float
    nx: float
    ny: float


@dataclass
class ResultatProfil:
    abscisse: float
    x_bd: float
    y_bd: float
    x_recale: Optional[float]
    y_recale: Optional[float]
    decalage: Optional[float]
    methode: str  # "mediane", "rives", "enrobe", "lidar", "non_recale"
    confiance: float
    fiable: bool
    raison: str = ""
    ecart_lidar: Optional[float] = None
    devers_mesure: Optional[float] = None


@dataclass
class ResultatRecalage:
    profils: list[ResultatProfil] = field(default_factory=list)
    portions: list[list[tuple[float, float]]] = field(default_factory=list)


def demi_largeur_recherche(precision_planimetrique):
    """Calcule la demi-largeur de recherche transversale (m) selon BD TOPO."""
    if precision_planimetrique is None or precision_planimetrique <= 0 or precision_planimetrique >= 9999:
        return 10.0
    return max(6.0, min(15.0, 3.0 * float(precision_planimetrique)))


def _longueurs_cumulees(sommets):
    cum = [0.0]
    for (x0, y0), (x1, y1) in zip(sommets, sommets[1:]):
        cum.append(cum[-1] + math.hypot(x1 - x0, y1 - y0))
    return cum


def _interpoler_polyligne(sommets, cum, s):
    s = max(0.0, min(cum[-1], s))
    for i in range(len(sommets) - 1):
        if cum[i + 1] >= s or i == len(sommets) - 2:
            ds = cum[i + 1] - cum[i]
            t = 0.0 if ds == 0 else (s - cum[i]) / ds
            x = sommets[i][0] + t * (sommets[i + 1][0] - sommets[i][0])
            y = sommets[i][1] + t * (sommets[i + 1][1] - sommets[i][1])
            return x, y
    return sommets[-1]


def echantillonner_axe(sommets, pas=PAS_DEFAUT, angle_sommet_deg=5.0):
    """Échantillonne une polyligne [(x, y), ...] tous les ``pas`` mètres et aux sommets ≥ ``angle_sommet_deg``."""
    if len(sommets) < 2:
        return []
    cum = _longueurs_cumulees(sommets)
    longueur = cum[-1]
    if longueur <= 0:
        return []

    abscisses = list(np.arange(0.0, longueur, pas, dtype=float))
    if not abscisses or longueur - abscisses[-1] > 0.5:
        abscisses.append(float(longueur))

    if angle_sommet_deg is not None and len(sommets) >= 3:
        sommets_courbe = []
        for i in range(1, len(sommets) - 1):
            dx1, dy1 = sommets[i][0] - sommets[i - 1][0], sommets[i][1] - sommets[i - 1][1]
            dx2, dy2 = sommets[i + 1][0] - sommets[i][0], sommets[i + 1][1] - sommets[i][1]
            n1, n2 = math.hypot(dx1, dy1), math.hypot(dx2, dy2)
            if n1 > 0 and n2 > 0:
                cos_a = max(-1.0, min(1.0, (dx1 * dx2 + dy1 * dy2) / (n1 * n2)))
                if math.degrees(math.acos(cos_a)) >= angle_sommet_deg:
                    sommets_courbe.append(i)
                    s_v = cum[i]
                    if all(abs(s_v - s0) >= 1.0 for s0 in abscisses):
                        abscisses.append(float(s_v))
        # Entre deux sommets consécutifs >= angle_sommet_deg (courbe), densifier à pas / 2
        for a, b in zip(sommets_courbe, sommets_courbe[1:]):
            if b == a + 1 and (cum[b] - cum[a]) > 0.6 * pas:
                for s_m in np.arange(cum[a] + 0.5 * pas, cum[b], 0.5 * pas):
                    if all(abs(float(s_m) - s0) >= 1.0 for s0 in abscisses):
                        abscisses.append(float(s_m))
        abscisses.sort()

    profils = []
    for s in abscisses:
        x, y = _interpoler_polyligne(sommets, cum, s)
        x1, y1 = _interpoler_polyligne(sommets, cum, max(0.0, s - 1.0))
        x2, y2 = _interpoler_polyligne(sommets, cum, min(longueur, s + 1.0))
        tx, ty = x2 - x1, y2 - y1
        norme = math.hypot(tx, ty)
        if norme == 0:
            continue
        tx, ty = tx / norme, ty / norme
        nx, ny = ty, -tx  # normale à droite du sens de parcours
        profils.append(Profil(abscisse=float(s), x=x, y=y, tx=tx, ty=ty, nx=nx, ny=ny))
    return profils


def _pics_locaux(signal, seuil):
    """Indices des maxima locaux dépassant ``seuil``."""
    pics = []
    n = len(signal)
    for j in range(1, n - 1):
        if signal[j] >= seuil and signal[j] >= signal[j - 1] and signal[j] >= signal[j + 1]:
            if signal[j] > signal[j - 1] or signal[j] > signal[j + 1]:
                pics.append(j)
    return pics


def _largeur_pic(signal, idx):
    """Largeur à mi-hauteur (en nombre de pas transversaux) autour de ``idx``."""
    h = signal[idx]
    if h <= 0:
        return 999
    demi = 0.5 * h
    g = idx
    while g > 0 and signal[g - 1] >= demi:
        g -= 1
    d = idx
    while d < len(signal) - 1 and signal[d + 1] >= demi:
        d += 1
    return d - g + 1


def detecter_bords_lidar(offsets_trans, zs, demi_largeur=10.0):
    """Détecte les bords de chaussée (bord_g, bord_d) par cassure de pente dans le sol LiDAR.

    ``offsets_trans`` et ``zs`` sont les décalages transversaux (m) et altitudes (m) des points
    sol (classes 2 et 66) dans une bande longitudinale autour du profil.
    Retourne ``(bord_g, bord_d)`` ou ``None`` si aucune cassure nette n'encadre la chaussée.
    """
    if len(offsets_trans) < 12:
        return None
    offsets_trans = np.asarray(offsets_trans, dtype=np.float64)
    zs = np.asarray(zs, dtype=np.float64)

    pas_bin = 0.5
    bords_bins = np.arange(-demi_largeur, demi_largeur + pas_bin, pas_bin)
    centres = 0.5 * (bords_bins[:-1] + bords_bins[1:])
    z_prof = np.full(len(centres), np.nan, dtype=np.float64)
    for idx in range(len(centres)):
        m = (offsets_trans >= bords_bins[idx]) & (offsets_trans < bords_bins[idx + 1])
        if np.sum(m) >= 2:
            z_prof[idx] = float(np.median(zs[m]))

    valides = np.where(~np.isnan(z_prof))[0]
    if len(valides) < 8:
        return None
    # Interpolation des petits trous (≤ 1,5 m) uniquement
    z_interp = np.interp(np.arange(len(centres)), valides, z_prof[valides])
    for idx in range(len(centres)):
        if np.isnan(z_prof[idx]):
            dist_v = np.min(np.abs(valides - idx))
            if dist_v > 3:
                z_interp[idx] = np.nan

    # Pente locale sur 1,0 m (2 pas de 0,5 m)
    pente = np.full(len(centres), np.nan, dtype=np.float64)
    for idx in range(1, len(centres) - 1):
        if not np.isnan(z_interp[idx - 1]) and not np.isnan(z_interp[idx + 1]):
            pente[idx] = (z_interp[idx + 1] - z_interp[idx - 1]) / (2.0 * pas_bin)

    # Partir du centre le plus plat (dans ±2,5 m) et s'étendre jusqu'aux cassures (|pente| > 0,16)
    zone_c = np.where((np.abs(centres) <= 2.5) & (~np.isnan(pente)))[0]
    if len(zone_c) == 0:
        return None
    c_idx = int(zone_c[np.argmin(np.abs(pente[zone_c]))])

    seuil_pente = 0.16
    g = c_idx
    while g > 1 and not np.isnan(pente[g - 1]) and abs(pente[g - 1]) <= seuil_pente:
        g -= 1
    d = c_idx
    while d < len(centres) - 2 and not np.isnan(pente[d + 1]) and abs(pente[d + 1]) <= seuil_pente:
        d += 1

    # Exiger une vraie cassure détectée des deux côtés (pas un simple bord de fenêtre)
    if g <= 1 or d >= len(centres) - 2:
        return None
    if abs(pente[g - 1]) <= seuil_pente or abs(pente[d + 1]) <= seuil_pente:
        return None

    largeur = centres[d] - centres[g]
    if not (4.5 <= largeur <= 10.5):
        return None
    return float(centres[g]), float(centres[d])


def _detecter_enrobe(lum, chroma, offs):
    """Estime la luminance de l'enrobé et les bords probables [bord_g, bord_d]."""
    masque_neutre = (chroma < 30.0) & (lum >= 45.0) & (lum <= 155.0)
    prop_neutre = np.mean(masque_neutre, axis=0)
    cols_route = prop_neutre >= 0.45
    if not np.any(cols_route):
        return None, None, None

    meilleur_g, meilleur_d, meilleur_score = None, None, -1e9
    j = 0
    n = len(offs)
    while j < n:
        if cols_route[j]:
            k = j
            while k + 1 < n and cols_route[k + 1]:
                k += 1
            largeur = offs[k] - offs[j]
            if largeur >= 3.0:
                centre = 0.5 * (offs[j] + offs[k])
                score = largeur - 0.5 * abs(centre)
                if score > meilleur_score:
                    meilleur_g, meilleur_d, meilleur_score = offs[j], offs[k], score
            j = k + 1
        else:
            j += 1

    if meilleur_g is None:
        return None, None, None

    masque_zone = (offs >= meilleur_g) & (offs <= meilleur_d)
    lum_enrobe = float(np.nanmedian(lum[:, masque_zone]))
    return lum_enrobe, float(meilleur_g), float(meilleur_d)


def _a_enrobe_des_deux_cotes(lum, chroma, offs, j):
    """Vrai si la colonne ``j`` est encadrée d'enrobé des deux côtés (0,4 à 1,8 m)."""
    c = offs[j]
    gauche = (offs >= c - 1.8) & (offs <= c - 0.4)
    droite = (offs >= c + 0.4) & (offs <= c + 1.8)
    if not np.any(gauche) or not np.any(droite):
        return False
    neutre = (chroma < 32.0) & (lum >= 40.0) & (lum <= 165.0)
    return float(np.mean(neutre[:, gauche])) >= 0.45 and float(np.mean(neutre[:, droite])) >= 0.45


def _analyser_geometrie_pic(exces, offs, j):
    """Analyse la géométrie longitudinale d'un pic ``j`` pour filtrer les flèches IISR.

    Une flèche de rabattement (6 m, pointe incurvée 2,5 m) ou directionnelle présente
    sur une partie de sa longueur une pointe élargie/décalée d'un côté par rapport à
    une droite (contrairement à une ligne axiale en courbe douce).
    Retourne ``(est_fleche, malus_score)``.
    """
    n_cols = len(offs)
    j0, j1 = max(0, j - 4), min(n_cols, j + 5)
    sous = exces[:, j0:j1]
    if sous.size == 0:
        return False, 0.0

    max_par_ligne = np.max(sous, axis=1)
    actives = np.where(max_par_ligne > 5.0)[0]
    if len(actives) < 4:
        return False, 0.0

    largeurs = []
    centres = []
    ls = []
    sub_offs = offs[j0:j1]
    for l_idx in actives:
        ligne = sous[l_idx]
        seuil_l = 0.45 * max_par_ligne[l_idx]
        cols = ligne >= seuil_l
        largeurs.append(int(np.sum(cols)))
        poids = np.where(cols, ligne, 0.0)
        somme = float(np.sum(poids))
        if somme > 0:
            centres.append(float(np.sum(poids * sub_offs) / somme))
            ls.append(float(l_idx))

    if len(centres) < 4:
        return False, 0.0

    # Écart résiduel par rapport à une droite (filtre les courbes douces qui sont quasi linéaires sur 6-12 m)
    ls_arr = np.asarray(ls, dtype=np.float64)
    c_arr = np.asarray(centres, dtype=np.float64)
    a, b = np.polyfit(ls_arr, c_arr, 1)
    residus = np.abs(c_arr - (a * ls_arr + b))
    max_residu = float(np.max(residus))

    longueur_m = len(actives) * PAS_LONGI
    nb_larges = sum(1 for w in largeurs if w >= 4)
    if longueur_m <= 7.5 and (max_residu >= 0.22 or (nb_larges >= 2 and min(largeurs) <= 2)):
        return True, 3.5
    return False, 0.0


def _est_zebra_entre_pics(lum, chroma, offs, j, k):
    """Vrai si la zone entre deux pics ``j`` et ``k`` (0,65..2,2 m) contient des hachures."""
    g, d = min(j, k), max(j, k)
    ecart = offs[d] - offs[g]
    if not (0.65 < ecart <= 2.20) or d - g < 3:
        return False
    inter = lum[:, g + 1:d]
    inter_ch = chroma[:, g + 1:d]
    if inter.size == 0:
        return False
    flanc_g = lum[:, max(0, g - 5):max(1, g - 1)]
    flanc_d = lum[:, min(len(offs) - 1, d + 2):min(len(offs), d + 6)]
    if flanc_g.size == 0 or flanc_d.size == 0:
        return False
    ref_enrobe = 0.5 * (float(np.nanmedian(flanc_g)) + float(np.nanmedian(flanc_d)))
    prop_blanc_inter = float(np.mean((inter > ref_enrobe + 25.0) & (inter_ch < 45.0)))
    return prop_blanc_inter >= 0.25


def _extraire_candidats_profil(rgb_bande, offs, lidar_bords=None):
    """Extrait tous les candidats (decalage, methode, confiance, score_suivi, raison) d'un profil."""
    if rgb_bande.size == 0 or np.all(np.isnan(rgb_bande)):
        if lidar_bords is not None:
            return [(0.5 * (lidar_bords[0] + lidar_bords[1]), "lidar", 0.4, 1.0, "ortho absente")], "ortho absente"
        return [], "tuile ortho manquante"

    r = rgb_bande[:, :, 0]
    g = rgb_bande[:, :, 1]
    b = rgb_bande[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    chroma = np.nanmax(rgb_bande, axis=2) - np.nanmin(rgb_bande, axis=2)

    if np.nanpercentile(lum, 90) < 55.0:
        if lidar_bords is not None:
            return [(0.5 * (lidar_bords[0] + lidar_bords[1]), "lidar", 0.45, 1.0, "ombre sur ortho")], "ombre sur ortho"
        return [], "ombre ou sous-exposition"

    _, bord_g, bord_d = _detecter_enrobe(lum, chroma, offs)
    centre_route = 0.5 * (bord_g + bord_d) if bord_g is not None else 0.0

    # Contraste bilatéral par rapport aux deux flancs (0,4..1,2 m de chaque côté)
    n_cols = len(offs)
    exces = np.zeros_like(lum)
    for j in range(2, n_cols - 2):
        g0, g1 = max(0, j - 6), j - 2
        d0, d1 = j + 3, min(n_cols, j + 7)
        if g1 <= g0 or d1 <= d0:
            continue
        ref_g = np.nanmedian(lum[:, g0:g1], axis=1)
        ref_d = np.nanmedian(lum[:, d0:d1], axis=1)
        exces[:, j] = np.maximum(0.0, np.minimum(lum[:, j] - ref_g, lum[:, j] - ref_d))
    exces = np.where(chroma < 45.0, np.nan_to_num(exces, nan=0.0), 0.0)

    # Top 28 % des lignes longitudinales (fenêtre ±3 m prioritaire en courbe, sinon ±6 m pour T1)
    def _signal_fenetre(masque_l):
        sub = exces[masque_l, :]
        k_top = max(3, int(math.ceil(0.28 * sub.shape[0])))
        tries = np.sort(sub, axis=0)[-k_top:, :]
        sig = np.mean(tries, axis=0)
        nbl = np.sum(sub > 4.0, axis=0)
        return np.where(nbl >= 3, sig, 0.0)

    n_l = exces.shape[0]
    mid_l = n_l // 2
    masque_3m = np.zeros(n_l, dtype=bool)
    masque_3m[max(0, mid_l - 6):min(n_l, mid_l + 7)] = True
    sig_3m = _signal_fenetre(masque_3m)
    sig_6m = _signal_fenetre(np.ones(n_l, dtype=bool))
    # Privilégier ±3 m (net en courbe) tout en gardant ±6 m pour les trous T1
    signal_filtre = np.maximum(sig_3m, 0.85 * sig_6m)
    pics = _pics_locaux(signal_filtre, 5.5)
    pics_fins = [j for j in pics if _largeur_pic(signal_filtre, j) <= 6]

    # Fusionner les pics adjacents (double trait sur 0,25..0,65 m -> milieu)
    candidats = []
    utilises = set()
    for j in pics_fins:
        if j in utilises:
            continue
        if not _a_enrobe_des_deux_cotes(lum, chroma, offs, j):
            continue
        compagnons = [
            k for k in pics_fins
            if k != j and k not in utilises and 0.25 <= abs(offs[k] - offs[j]) <= 0.65
            and _a_enrobe_des_deux_cotes(lum, chroma, offs, k)
        ]
        compagnons_zebra = [] if compagnons else [
            k for k in pics_fins
            if k != j and k not in utilises
            and _a_enrobe_des_deux_cotes(lum, chroma, offs, k)
            and _est_zebra_entre_pics(lum, chroma, offs, j, k)
        ]
        malus = 0.0
        raison_cand = ""
        if compagnons:
            j2 = min(compagnons, key=lambda k: abs(offs[k] - offs[j]))
            utilises.add(j)
            utilises.add(j2)
            d_est = 0.5 * (offs[j] + offs[j2])
            contraste = 0.5 * (signal_filtre[j] + signal_filtre[j2])
            conf = min(1.0, 0.5 + contraste / 80.0)
        elif compagnons_zebra:
            j2 = min(compagnons_zebra, key=lambda k: abs(offs[k] - offs[j]))
            utilises.add(j)
            utilises.add(j2)
            d_est = 0.5 * (offs[j] + offs[j2])
            contraste = 0.5 * (signal_filtre[j] + signal_filtre[j2])
            conf = min(0.75, 0.45 + contraste / 100.0)
            raison_cand = "zebra/ilot"
        else:
            utilises.add(j)
            d_est = float(offs[j])
            if 0 < j < len(signal_filtre) - 1:
                y0, y1, y2 = float(signal_filtre[j - 1]), float(signal_filtre[j]), float(signal_filtre[j + 1])
                denom = y0 - 2.0 * y1 + y2
                if denom < -1e-6:
                    delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
                    d_est += delta * PAS_TRANS
            contraste = float(signal_filtre[j])
            est_fleche, malus = _analyser_geometrie_pic(exces, offs, j)
            conf = min(0.55 if est_fleche else 1.0, 0.5 + contraste / 80.0)
            if est_fleche:
                raison_cand = "fleche possible"
        # Bonus si proche du centre de l'enrobé et de l'axe BD TOPO (évite les rives et flèches)
        score = 12.0 + min(contraste, 40.0) * 0.15 - 2.5 * abs(d_est - centre_route) - 1.5 * abs(d_est) - malus
        candidats.append((d_est, "mediane", conf, score, raison_cand))

    # Candidat rives uniquement si aucun candidat médian, ou en secours (paire proche de l'enrobé)
    if len(pics_fins) >= 2:
        meilleure_paire = None
        meilleur_sc = -1e9
        for a in range(len(pics_fins)):
            for b_idx in range(a + 1, len(pics_fins)):
                ja, jb = pics_fins[a], pics_fins[b_idx]
                ecart = abs(offs[jb] - offs[ja])
                if 4.8 <= ecart <= 8.5:
                    milieu = 0.5 * (offs[ja] + offs[jb])
                    sc = signal_filtre[ja] + signal_filtre[jb] - 6.0 * abs(milieu - centre_route) - 3.0 * abs(milieu)
                    if sc > meilleur_sc:
                        meilleur_sc = sc
                        meilleure_paire = (ja, jb)
        if meilleure_paire is not None:
            ja, jb = meilleure_paire
            milieu_rives = 0.5 * (offs[ja] + offs[jb])
            candidats.append((float(milieu_rives), "rives", 0.65, 8.0, "sans ligne médiane"))

    if not candidats and bord_g is not None and 4.5 <= (bord_d - bord_g) <= 10.0:
        candidats.append((float(centre_route), "enrobe", 0.5, 4.0, "sans marquage"))

    if not candidats and lidar_bords is not None:
        candidats.append((0.5 * (lidar_bords[0] + lidar_bords[1]), "lidar", 0.45, 3.0, "secours LiDAR"))

    if not candidats:
        return [], "marquage et chaussée non détectés"
    return candidats, ""


def analyser_profil_ortho(rgb_bande, offs, lidar_bords=None):
    """Analyse une bande ortho ``(L, K, 3)`` autour d'un profil (interface unitaire)."""
    cands, raison = _extraire_candidats_profil(rgb_bande, offs, lidar_bords=lidar_bords)
    if not cands:
        return None, "non_recale", 0.0, raison
    meilleur = max(cands, key=lambda c: c[3])
    return meilleur[0], meilleur[1], meilleur[2], meilleur[4]


def _choisir_trajectoire_viterbi(tous_candidats):
    """Sélectionne la trajectoire continue optimale à travers les candidats de chaque profil.

    Connecte chaque profil aux profils précédents ayant des candidats (même au-delà d'une
    zone d'ombre) pour ne pas perdre la continuité latérale, tout en laissant les profils
    sans candidat à ``None`` (aucun remplissage).
    """
    n = len(tous_candidats)
    if n == 0:
        return []

    dp = [[c[3] for c in ci] for ci in tous_candidats]
    parent = [[(-1, -1) for _ in ci] for ci in tous_candidats]

    indices_non_vides = [i for i, ci in enumerate(tous_candidats) if ci]
    if not indices_non_vides:
        return [None] * n

    for pos in range(1, len(indices_non_vides)):
        i = indices_non_vides[pos]
        ci = tous_candidats[i]
        # Regarder jusqu'aux 4 derniers profils non vides
        predecesseurs = indices_non_vides[max(0, pos - 4):pos]
        for k, cand in enumerate(ci):
            d_k, sc_k = cand[0], cand[3]
            best_val = -1e18
            best_prev = (-1, -1)
            for j in predecesseurs:
                gap = i - j
                for p_idx, cand_p in enumerate(tous_candidats[j]):
                    saut = abs(d_k - cand_p[0]) / (1.0 + 0.25 * (gap - 1))
                    if saut <= 0.7:
                        pen = 2.0 * saut
                    elif saut <= 1.3:
                        pen = 4.0 + 12.0 * (saut - 0.7)
                    else:
                        pen = 500.0 * saut
                    pen_gap = 12.0 * (gap - 1)
                    val = dp[j][p_idx] + sc_k - pen - pen_gap
                    if val > best_val:
                        best_val = val
                        best_prev = (j, p_idx)
            dp[i][k] = best_val
            parent[i][k] = best_prev

    last_i = indices_non_vides[-1]
    best_k = int(np.argmax(dp[last_i]))
    sortie = [None] * n
    cur_i, cur_k = last_i, best_k
    while cur_i >= 0 and cur_k >= 0:
        sortie[cur_i] = tous_candidats[cur_i][cur_k]
        cur_i, cur_k = parent[cur_i][cur_k]
    return sortie


def _filtrer_sauts_locaux(resultats, seuil_saut=SEUIL_SAUT_LOCAL):
    """Écarte les profils dont le décalage saute de plus de ``seuil_saut`` vs la droite des voisins."""
    while True:
        indices_fiables = [i for i, r in enumerate(resultats) if r.fiable]
        if len(indices_fiables) < 3:
            break
        pire_i = None
        pire_ecart = seuil_saut
        for pos in range(1, len(indices_fiables) - 1):
            i0 = indices_fiables[pos - 1]
            i1 = indices_fiables[pos]
            i2 = indices_fiables[pos + 1]
            s0, s1, s2 = resultats[i0].abscisse, resultats[i1].abscisse, resultats[i2].abscisse
            if s2 <= s0:
                continue
            t = (s1 - s0) / (s2 - s0)
            d_interp = resultats[i0].decalage + t * (resultats[i2].decalage - resultats[i0].decalage)
            ecart = abs(resultats[i1].decalage - d_interp)
            if ecart > pire_ecart:
                pire_ecart = ecart
                pire_i = i1
        if pire_i is None:
            break
        r = resultats[pire_i]
        r.fiable = False
        r.methode = "non_recale"
        r.x_recale = None
        r.y_recale = None
        r.raison = f"saut local ({pire_ecart:.2f} m > {seuil_saut:.2f} m)"



def mesurer_devers_lidar(offsets_trans, zs, demi_largeur_voie=3.0):
    """Mesure le dévers réel (%) par deux demi-pentes robustes sur les points sol LiDAR.

    ``offsets_trans`` (m, positif à droite) et ``zs`` (m) couvrent la largeur de chaussée.
    Retourne ``(pente_gauche_pct, pente_droite_pct, devers_moyen_pct)`` ou ``None``.
    """
    offs = np.asarray(offsets_trans, dtype=np.float64)
    z = np.asarray(zs, dtype=np.float64)
    mg = (offs >= -demi_largeur_voie) & (offs <= -0.3)
    md = (offs >= 0.3) & (offs <= demi_largeur_voie)
    if np.sum(mg) < 4 or np.sum(md) < 4:
        return None
    pg, _ = np.polyfit(offs[mg], z[mg], 1)
    pd, _ = np.polyfit(offs[md], z[md], 1)
    return float(round(pg * 100.0, 2)), float(round(pd * 100.0, 2)), float(round(0.5 * (abs(pg) + abs(pd)) * 100.0, 2))


def recaler_axe(sommets, lecteur_ortho, precision_planimetrique=2.5,
                pas=PAS_DEFAUT, lidar_bords_par_abscisse=None, lidar_points_sol=None):
    """Recale un axe BD TOPO sur l'ortho 20 cm tous les ``pas`` mètres.

    Retourne un ``ResultatRecalage`` contenant tous les profils (fiables et non recalés)
    et la liste des portions continues fiables (aucun remplissage sur zones douteuses).
    """
    profils = echantillonner_axe(sommets, pas=pas)
    demi_w = demi_largeur_recherche(precision_planimetrique)
    offs = np.arange(-demi_w, demi_w + 1e-9, PAS_TRANS)
    l_offs = np.arange(-DEMI_BANDE_LONGI, DEMI_BANDE_LONGI + 1e-9, PAS_LONGI)

    sol_x = sol_y = sol_z = None
    if lidar_points_sol is not None:
        sol_x = np.asarray(lidar_points_sol[0], dtype=np.float64)
        sol_y = np.asarray(lidar_points_sol[1], dtype=np.float64)
        sol_z = np.asarray(lidar_points_sol[2], dtype=np.float64)

    tous_candidats = []
    raisons_brutes = []
    lidar_list = []
    devers_list = []

    for p in profils:
        ll, oo = np.meshgrid(l_offs, offs, indexing="ij")
        xs = p.x + oo * p.nx + ll * p.tx
        ys = p.y + oo * p.ny + ll * p.ty
        rgb = lecteur_ortho.echantillonner_grille(xs, ys)

        lidar_bords = None
        devers_p = None
        if sol_x is not None and sol_x.size > 0:
            m_box = (np.abs(sol_x - p.x) <= demi_w + 8.0) & (np.abs(sol_y - p.y) <= demi_w + 8.0)
            if np.any(m_box):
                dx = sol_x[m_box] - p.x
                dy = sol_y[m_box] - p.y
                s_loc = dx * p.tx + dy * p.ty
                d_loc = dx * p.nx + dy * p.ny
                m_bande = (np.abs(s_loc) <= DEMI_BANDE_LONGI) & (np.abs(d_loc) <= demi_w)
                if np.sum(m_bande) >= 12:
                    d_b = d_loc[m_bande]
                    z_b = sol_z[m_box][m_bande]
                    lidar_bords = detecter_bords_lidar(d_b, z_b, demi_largeur=demi_w)
                    centre_ref = 0.5 * (lidar_bords[0] + lidar_bords[1]) if lidar_bords is not None else 0.0
                    dev_res = mesurer_devers_lidar(d_b - centre_ref, z_b)
                    if dev_res is not None:
                        devers_p = dev_res[2]
        if lidar_bords is None and lidar_bords_par_abscisse is not None:
            lidar_bords = lidar_bords_par_abscisse(p)
        lidar_list.append(lidar_bords)
        devers_list.append(devers_p)

        cands, raison = _extraire_candidats_profil(rgb, offs, lidar_bords=lidar_bords)
        tous_candidats.append(cands)
        raisons_brutes.append(raison)

    selection = _choisir_trajectoire_viterbi(tous_candidats)

    resultats = []
    for p, choix, raison_b, lidar_bords, devers_p in zip(profils, selection, raisons_brutes, lidar_list, devers_list):
        if choix is None:
            resultats.append(ResultatProfil(
                abscisse=p.abscisse, x_bd=p.x, y_bd=p.y,
                x_recale=None, y_recale=None, decalage=None,
                methode="non_recale", confiance=0.0, fiable=False,
                raison=raison_b or "discontinu",
                devers_mesure=devers_p,
            ))
            continue

        d_est, methode, conf, _, raison = choix
        ecart_lidar = None
        if lidar_bords is not None:
            milieu_lidar = 0.5 * (lidar_bords[0] + lidar_bords[1])
            ecart_lidar = abs(d_est - milieu_lidar)
        fiable = True
        if lidar_bords is not None and methode != "lidar":
            if ecart_lidar > SEUIL_CONTROLE_LIDAR:
                fiable = False
                methode = "non_recale"
                raison = f"écart ortho/LiDAR ({ecart_lidar:.2f} m > {SEUIL_CONTROLE_LIDAR:.2f} m)"
                d_est = None

        if fiable:
            xr = p.x + d_est * p.nx
            yr = p.y + d_est * p.ny
        else:
            xr, yr, d_est = None, None, None

        resultats.append(ResultatProfil(
            abscisse=p.abscisse, x_bd=p.x, y_bd=p.y,
            x_recale=xr, y_recale=yr, decalage=d_est,
            methode=methode, confiance=conf, fiable=fiable, raison=raison,
            ecart_lidar=ecart_lidar, devers_mesure=devers_p,
        ))

    _filtrer_sauts_locaux(resultats)

    portions = []
    courante = []
    for r in resultats:
        if r.fiable and r.x_recale is not None:
            courante.append((r.x_recale, r.y_recale))
        else:
            if len(courante) >= 2:
                portions.append(courante)
            courante = []
    if len(courante) >= 2:
        portions.append(courante)

    return ResultatRecalage(profils=resultats, portions=portions)
