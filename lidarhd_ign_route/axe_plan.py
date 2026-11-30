"""Axe en plan fidèle (droites, arcs, clothoïdes) et diagnostic ARP 2022 (Phase 4, §17).

Module pur Python + numpy, sans dépendance à QGIS.
L'axe colle aux points recalés fiables (écart ≤ 0,20 m) ; l'ARP sert uniquement de diagnostic.
"""

from dataclasses import dataclass, field
import math
from typing import Optional
import numpy as np


# Paramètres ARP (Cerema, édition août 2022, tableaux 10 et 11, p. 57-58)
CATEGORIES_ARP = {
    "R1": {"rm": 240.0, "rdn": 400.0, "nom": "R1 (relief faible, 80/90 km/h)"},
    "R2": {"rm": 125.0, "rdn": 400.0, "nom": "R2 (relief vallonné)"},
    "A110": {"rm": 400.0, "rdn": 650.0, "nom": "Artère interurbaine 110 km/h"},
}


@dataclass
class ParametresARP:
    categorie: str = "R1"
    v85: float = 90.0
    largeur_voie: float = 3.5
    nb_voies: int = 2


@dataclass
class ElementAxe:
    type_elem: str  # "droite", "arc", "clothoide"
    abscisse_debut: float
    abscisse_fin: float
    longueur: float
    x_debut: float
    y_debut: float
    theta_debut: float  # cap trigonométrique (rad, 0 = Est, +pi/2 = Nord)
    x_fin: float
    y_fin: float
    theta_fin: float
    k_debut: float = 0.0  # courbure signée (1/R, >0 à gauche / ccw, <0 à droite / cw)
    k_fin: float = 0.0
    rayon: Optional[float] = None  # valeur positive (m) pour arc
    x_centre: Optional[float] = None
    y_centre: Optional[float] = None
    param_a: Optional[float] = None  # paramètre A = sqrt(R * L) pour clothoïde
    ecart_maxi: float = 0.0
    controle: bool = True
    diagnostic: str = "conforme"  # "conforme", "hors règle", "non contrôlé"
    details_arp: str = ""
    devers_arp: Optional[float] = None
    devers_mesure: Optional[float] = None


@dataclass
class ResultatAxePlan:
    elements: list[ElementAxe] = field(default_factory=list)
    ecart_maxi: float = 0.0
    ecart_moyen: float = 0.0


def evaluer_element(type_elem, x0, y0, theta0, longueur, k0, k1, s):
    """Évalue (x, y, theta) à l'abscisse locale s ∈ [0, longueur] sur un élément."""
    if longueur <= 0 or s <= 0:
        return x0, y0, theta0
    s = min(s, longueur)
    if type_elem == "droite" or (abs(k0) < 1e-9 and abs(k1) < 1e-9):
        return x0 + s * math.cos(theta0), y0 + s * math.sin(theta0), theta0

    if type_elem == "arc" or abs(k1 - k0) < 1e-9:
        k = 0.5 * (k0 + k1)
        if abs(k) < 1e-9:
            return x0 + s * math.cos(theta0), y0 + s * math.sin(theta0), theta0
        theta = theta0 + k * s
        x = x0 + (math.sin(theta) - math.sin(theta0)) / k
        y = y0 - (math.cos(theta) - math.cos(theta0)) / k
        return x, y, theta

    # Clothoïde : intégration par quadrature de Simpson composite (précision < 1e-9 m)
    dk = (k1 - k0) / longueur
    n_sous = max(8, int(math.ceil(s / 1.0)) * 2)
    if n_sous % 2 == 1:
        n_sous += 1
    h = s / n_sous
    sx = 0.0
    sy = 0.0
    for i in range(n_sous + 1):
        u = i * h
        w = 1.0 if (i == 0 or i == n_sous) else (4.0 if i % 2 == 1 else 2.0)
        th = theta0 + k0 * u + 0.5 * dk * u * u
        sx += w * math.cos(th)
        sy += w * math.sin(th)
    x = x0 + (h / 3.0) * sx
    y = y0 + (h / 3.0) * sy
    theta = theta0 + k0 * s + 0.5 * dk * s * s
    return x, y, theta


def _estimer_courbures(pts, fenetre=35.0):
    """Estime la courbure signée κ(s) le long des points par ajustement de cercle local."""
    arr = np.asarray(pts, dtype=np.float64)
    n = len(arr)
    ds = np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1]))
    s_cum = np.concatenate([[0.0], np.cumsum(ds)])
    kappas = np.zeros(n, dtype=np.float64)

    for i in range(n):
        masque = np.abs(s_cum - s_cum[i]) <= fenetre
        if np.sum(masque) < 3:
            i0 = max(0, i - 1)
            i1 = min(n, i + 2)
            loc = arr[i0:i1]
        else:
            loc = arr[masque]
        if len(loc) < 3:
            continue

        # Repère local centré sur le point i orienté selon la corde locale
        p_deb, p_fin = loc[0], loc[-1]
        vx, vy = p_fin[0] - p_deb[0], p_fin[1] - p_deb[1]
        norm = math.hypot(vx, vy)
        if norm < 1e-6:
            continue
        tx, ty = vx / norm, vy / norm
        nx, ny = -ty, tx  # normale à gauche

        dx = loc[:, 0] - arr[i, 0]
        dy = loc[:, 1] - arr[i, 1]
        u = dx * tx + dy * ty
        v = dx * nx + dy * ny
        # Parabole v(u) = a*u^2 + b*u + c -> courbure signée ≈ 2*a / (1 + b^2)^1.5
        if np.ptp(u) < 2.0:
            continue
        coef = np.polyfit(u, v, 2)
        a, b = coef[0], coef[1]
        kappas[i] = (2.0 * a) / ((1.0 + b * b) ** 1.5)
    return s_cum, kappas


def _ajuster_cercle_taubin(pts):
    """Ajuste un cercle (xc, yc, R) par moindres carrés algébriques centrés."""
    arr = np.asarray(pts, dtype=np.float64)
    xm, ym = np.mean(arr[:, 0]), np.mean(arr[:, 1])
    u = arr[:, 0] - xm
    v = arr[:, 1] - ym
    z = u * u + v * v
    M = np.column_stack([u, v, np.ones(len(arr))])
    try:
        sol, _, _, _ = np.linalg.lstsq(M, z, rcond=None)
    except np.linalg.LinAlgError:
        return None
    uc = 0.5 * sol[0]
    vc = 0.5 * sol[1]
    r2 = uc * uc + vc * vc + sol[2]
    if r2 <= 0:
        return None
    return float(xm + uc), float(ym + vc), float(math.sqrt(r2))


def _ajuster_droite_svd(pts):
    """Ajuste une droite passant par le centroïde avec direction unitaire (tx, ty)."""
    arr = np.asarray(pts, dtype=np.float64)
    c = np.mean(arr, axis=0)
    _, _, vt = np.linalg.svd(arr - c, full_matrices=False)
    tx, ty = float(vt[0, 0]), float(vt[0, 1])
    # Orienter dans le sens premier -> dernier point
    if tx * (arr[-1, 0] - arr[0, 0]) + ty * (arr[-1, 1] - arr[0, 1]) < 0:
        tx, ty = -tx, -ty
    return float(c[0]), float(c[1]), math.atan2(ty, tx)


def _construire_element_entre(pts_seg, absc_deb, x0, y0, theta0, k_debut, autoriser_clothoides=True):
    """Construit un élément (droite, arc ou clothoïde) raccordé en (x0, y0, theta0, k_debut)."""
    arr = np.asarray(pts_seg, dtype=np.float64)
    p_fin = arr[-1]
    corde = math.hypot(p_fin[0] - x0, p_fin[1] - y0)
    if corde < 1e-6:
        return None

    # Tester d'abord si une droite depuis (x0, y0, theta0) respecte l'écart
    # Ou si le segment est droit / courbe
    dx_pts = arr[:, 0] - x0
    dy_pts = arr[:, 1] - y0
    tx, ty = math.cos(theta0), math.sin(theta0)
    nx, ny = -ty, tx

    # Projection dans le repère tangent au départ
    u = dx_pts * tx + dy_pts * ty
    v = dx_pts * nx + dy_pts * ny
    ecart_droite = float(np.max(np.abs(v)))

    # Estimer k_fin optimal (arc si k_fin == k_debut ou si droite ne suffit pas)
    # Pour un arc partant tangent en (x0, y0, theta0), y_loc ≈ 0.5 * k * x_loc^2
    # Pour une clothoïde partant de k_debut vers k_fin : y_loc ≈ 0.5 * k_debut * u^2 + (k_fin - k_debut)/(6*L) * u^3
    u_fin = max(1.0, float(u[-1]))

    # 1) Essayer droite pure si très faible écart
    if ecart_droite <= 0.12:
        longueur = max(corde, u_fin)
        xf, yf, thf = evaluer_element("droite", x0, y0, theta0, longueur, 0.0, 0.0, longueur)
        return ElementAxe(
            type_elem="droite", abscisse_debut=absc_deb, abscisse_fin=absc_deb + longueur,
            longueur=longueur, x_debut=x0, y_debut=y0, theta_debut=theta0,
            x_fin=xf, y_fin=yf, theta_fin=thf, k_debut=0.0, k_fin=0.0,
            ecart_maxi=ecart_droite,
        )

    # 2) Essayer arc pur tangent en (x0, y0, theta0)
    # Courbure optimale par moindres carrés : minimise distance au cercle passant par (x0,y0) tangent à theta0
    denom = float(np.sum((u * u + v * v) ** 2))
    k_arc = (2.0 * float(np.sum(v * (u * u + v * v))) / denom) if denom > 1e-9 else 0.0
    if abs(k_arc) > 1e-5:
        R = 1.0 / abs(k_arc)
        xc = x0 - math.sin(theta0) / k_arc
        yc = y0 + math.cos(theta0) / k_arc
        a0 = math.atan2(y0 - yc, x0 - xc)
        af = math.atan2(p_fin[1] - yc, p_fin[0] - xc)
        da = af - a0
        if k_arc > 0:
            while da <= 0:
                da += 2 * math.pi
            while da > 2 * math.pi:
                da -= 2 * math.pi
        else:
            while da >= 0:
                da -= 2 * math.pi
            while da < -2 * math.pi:
                da += 2 * math.pi
        L_arc = abs(da) * R
        ecarts_arc = np.abs(np.hypot(arr[:, 0] - xc, arr[:, 1] - yc) - R)
        ec_arc = float(np.max(ecarts_arc))
    else:
        L_arc = corde
        ec_arc = ecart_droite

    # 3) Essayer clothoïde (k_debut -> k_fin) si l'arc ne suffit pas ou pour transition
    if ec_arc <= 0.16 and abs(k_arc) > 1e-5:
        xf, yf, thf = evaluer_element("arc", x0, y0, theta0, L_arc, k_arc, k_arc, L_arc)
        return ElementAxe(
            type_elem="arc", abscisse_debut=absc_deb, abscisse_fin=absc_deb + L_arc,
            longueur=L_arc, x_debut=x0, y_debut=y0, theta_debut=theta0,
            x_fin=xf, y_fin=yf, theta_fin=thf, k_debut=k_arc, k_fin=k_arc,
            rayon=1.0 / abs(k_arc), x_centre=xc, y_centre=yc, ecart_maxi=ec_arc,
        )

    # Ajustement clothoïde : chercher (L, k_fin) minimisant la distance aux points
    if autoriser_clothoides:
        L_c = corde * 1.02
        v_res = v - 0.5 * k_debut * (u * u)
        denom_c = float(np.sum((u ** 3) ** 2))
        dk_est = (6.0 * L_c * float(np.sum(v_res * (u ** 3))) / denom_c) if denom_c > 1e-9 else 0.0
        k_fin_c = k_debut + dk_est

        for _ in range(3):
            xf, yf, thf = evaluer_element("clothoide", x0, y0, theta0, L_c, k_debut, k_fin_c, L_c)
            err_long = (p_fin[0] - xf) * math.cos(thf) + (p_fin[1] - yf) * math.sin(thf)
            L_c = max(1.0, L_c + err_long)

        ss_eval = np.linspace(0.0, L_c, max(20, len(arr) * 3))
        pts_eval = np.array([evaluer_element("clothoide", x0, y0, theta0, L_c, k_debut, k_fin_c, s)[:2] for s in ss_eval])
        dists = np.min(np.hypot(arr[:, 0:1] - pts_eval[:, 0][None, :], arr[:, 1:2] - pts_eval[:, 1][None, :]), axis=1)
        ec_clotho = float(np.max(dists))

        if ec_clotho <= ec_arc and abs(k_fin_c - k_debut) > 1e-5:
            xf, yf, thf = evaluer_element("clothoide", x0, y0, theta0, L_c, k_debut, k_fin_c, L_c)
            dk = abs(k_fin_c - k_debut)
            param_a = math.sqrt(L_c / dk) if dk > 1e-9 else None
            return ElementAxe(
                type_elem="clothoide", abscisse_debut=absc_deb, abscisse_fin=absc_deb + L_c,
                longueur=L_c, x_debut=x0, y_debut=y0, theta_debut=theta0,
                x_fin=xf, y_fin=yf, theta_fin=thf, k_debut=k_debut, k_fin=k_fin_c,
                param_a=param_a, ecart_maxi=ec_clotho,
            )

    if abs(k_arc) > 1e-5:
        xf, yf, thf = evaluer_element("arc", x0, y0, theta0, L_arc, k_arc, k_arc, L_arc)
        return ElementAxe(
            type_elem="arc", abscisse_debut=absc_deb, abscisse_fin=absc_deb + L_arc,
            longueur=L_arc, x_debut=x0, y_debut=y0, theta_debut=theta0,
            x_fin=xf, y_fin=yf, theta_fin=thf, k_debut=k_arc, k_fin=k_arc,
            rayon=1.0 / abs(k_arc), x_centre=xc, y_centre=yc, ecart_maxi=ec_arc,
        )

    longueur = max(corde, u_fin)
    xf, yf, thf = evaluer_element("droite", x0, y0, theta0, longueur, 0.0, 0.0, longueur)
    return ElementAxe(
        type_elem="droite", abscisse_debut=absc_deb, abscisse_fin=absc_deb + longueur,
        longueur=longueur, x_debut=x0, y_debut=y0, theta_debut=theta0,
        x_fin=xf, y_fin=yf, theta_fin=thf, k_debut=0.0, k_fin=0.0,
        ecart_maxi=ecart_droite,
    )


def _segmenter_et_ajuster(pts, seuil_ecart=0.20, autoriser_clothoides=True):
    """Découpe récursivement une polyligne de points en éléments G1/G2 respectant ``seuil_ecart``."""
    n = len(pts)
    if n < 2:
        return []

    # 1) Découpage initial grossier selon les changements de courbure (droite vs courbe)
    _, kappas = _estimer_courbures(pts)
    seuil_k = 1.0 / 1500.0
    etats = []
    for k in kappas:
        if abs(k) < seuil_k:
            etats.append(0)
        else:
            etats.append(1 if k > 0 else -1)

    frontieres = [0]
    for i in range(1, n - 1):
        if etats[i] != etats[i - 1] and i - frontieres[-1] >= 3:
            frontieres.append(i)
    frontieres.append(n - 1)

    # 2) Ajuster en chaîne G1 en subdivisant si l'écart dépasse seuil_ecart
    elements = []
    _, _, theta_courant = _ajuster_droite_svd(pts[:min(4, n)])
    x_courant, y_courant = float(pts[0][0]), float(pts[0][1])
    absc_courante = 0.0
    k_courant = 0.0

    pile = [(frontieres[j], frontieres[j + 1]) for j in range(len(frontieres) - 1)]
    while pile:
        i0, i1 = pile.pop(0)
        seg = pts[i0:i1 + 1]
        if len(seg) < 2:
            continue
        elem = _construire_element_entre(
            seg, absc_courante, x_courant, y_courant, theta_courant, k_courant,
            autoriser_clothoides=autoriser_clothoides,
        )
        if elem is None:
            continue
        if elem.ecart_maxi > seuil_ecart and (i1 - i0) >= 2:
            mid = (i0 + i1) // 2
            if mid == i0:
                mid = i0 + 1
            pile.insert(0, (mid, i1))
            pile.insert(0, (i0, mid))
            continue
        elements.append(elem)
        x_courant, y_courant, theta_courant = elem.x_fin, elem.y_fin, elem.theta_fin
        absc_courante = elem.abscisse_fin
        k_courant = elem.k_fin if elem.type_elem == "clothoide" else 0.0

    return elements


def ajuster_axe_plan(points, seuil_ecart=0.20, autoriser_clothoides=True):
    """Construit un axe en plan fidèle (droites, arcs, clothoïdes) sur ``points`` [(x, y), ...]."""
    if len(points) < 2:
        return ResultatAxePlan()
    elements = _segmenter_et_ajuster(points, seuil_ecart=seuil_ecart, autoriser_clothoides=autoriser_clothoides)
    ecarts = [e.ecart_maxi for e in elements] if elements else [0.0]
    return ResultatAxePlan(
        elements=elements,
        ecart_maxi=max(ecarts),
        ecart_moyen=float(np.mean(ecarts)),
    )


def devers_arp_attendu(rayon, categorie="R1"):
    """Dévers ARP attendu (%) : toit 2,5 % si R ≥ Rdn, sinon linéaire en 1/R jusqu'à 7 % à Rm."""
    cat = CATEGORIES_ARP.get(categorie, CATEGORIES_ARP["R1"])
    rm, rdn = cat["rm"], cat["rdn"]
    if rayon is None or rayon >= rdn:
        return 2.5
    if rayon <= rm:
        return 7.0
    t = (1.0 / rayon - 1.0 / rdn) / (1.0 / rm - 1.0 / rdn)
    return 2.5 + t * (7.0 - 2.5)


def longueur_clothoide_arp(rayon, categorie="R1", largeur_voie=3.5, nb_voies=2):
    """Longueur minimale de clothoïde (m) selon ARP 2022 Tableau 11 (p. 58)."""
    if rayon is None or rayon <= 0:
        return 0.0
    devers = devers_arp_attendu(rayon, categorie)
    delta_d = devers + 2.5  # basculement depuis -2,5 % (versant extérieur) jusqu'à +devers
    coef = 6.0 if nb_voies <= 2 else 12.0
    return max(2.0 * largeur_voie * delta_d, coef * (rayon ** 0.4))


def diagnostiquer_arp(resultat, params_arp=None):
    """Évalue chaque élément de ``resultat`` selon l'ARP 2022 sans modifier la géométrie."""
    p = params_arp or ParametresARP()
    cat = CATEGORIES_ARP.get(p.categorie, CATEGORIES_ARP["R1"])
    rm, rdn = cat["rm"], cat["rdn"]
    v_ms = p.v85 / 3.6
    elems = resultat.elements

    for i, el in enumerate(elems):
        if not el.controle:
            el.diagnostic = "non contrôlé"
            el.details_arp = "zone sans point fiable"
            continue

        anomalies = []
        if el.type_elem == "droite":
            el.devers_arp = 2.5
            # Alignement entre deux courbes
            if 0 < i < len(elems) - 1:
                prec, suiv = elems[i - 1], elems[i + 1]
                if prec.type_elem == "arc" and suiv.type_elem == "arc":
                    l_min = 3.0 * v_ms
                    if el.longueur < l_min:
                        anomalies.append(f"alignement {el.longueur:.0f} m < 3×V85 ({l_min:.0f} m)")
            # Rayon en bout d'alignement
            if i + 1 < len(elems) and elems[i + 1].rayon is not None:
                r_suiv = elems[i + 1].rayon
                if el.longueur > 1000.0 and r_suiv < 300.0:
                    anomalies.append(f"bout d'alignement >1 km : R={r_suiv:.0f} m < 300 m")
                elif 500.0 <= el.longueur <= 1000.0 and r_suiv < 200.0:
                    anomalies.append(f"bout d'alignement 0,5-1 km : R={r_suiv:.0f} m < 200 m")

        elif el.type_elem == "arc" and el.rayon is not None:
            r = el.rayon
            el.devers_arp = round(devers_arp_attendu(r, p.categorie), 2)
            if r < rm:
                anomalies.append(f"R={r:.0f} m < Rm ({rm:.0f} m)")

            # Clothoïdes requises si R < 1,5 Rdn
            l_clo_entree = elems[i - 1].longueur if (i > 0 and elems[i - 1].type_elem == "clothoide") else 0.0
            l_clo_sortie = elems[i + 1].longueur if (i + 1 < len(elems) and elems[i + 1].type_elem == "clothoide") else 0.0
            if r < 1.5 * rdn:
                l_min_c = longueur_clothoide_arp(r, p.categorie, p.largeur_voie, p.nb_voies)
                if l_clo_entree == 0.0 and l_clo_sortie == 0.0:
                    anomalies.append(f"clothoïde absente (R={r:.0f} m < {1.5*rdn:.0f} m)")
                elif max(l_clo_entree, l_clo_sortie) < l_min_c:
                    anomalies.append(f"clothoïde courte ({max(l_clo_entree, l_clo_sortie):.0f} m < {l_min_c:.0f} m)")

            # Arc >= 1/5 du développement total
            dev_tot = el.longueur + l_clo_entree + l_clo_sortie
            if dev_tot > 0 and el.longueur < 0.2 * dev_tot:
                anomalies.append(f"arc < 1/5 développement ({el.longueur:.0f}/{dev_tot:.0f} m)")

            # Progressivité avec l'arc suivant (si au moins un < 1,5 Rdn)
            for j in range(i + 1, min(len(elems), i + 3)):
                if elems[j].type_elem == "arc" and elems[j].rayon is not None:
                    r2 = elems[j].rayon
                    if min(r, r2) < 1.5 * rdn:
                        ratio = r / r2
                        if not (0.67 < ratio < 1.5):
                            anomalies.append(f"progressivité R/R'={ratio:.2f} hors ]0,67 ; 1,5[")
                    break

        elif el.type_elem == "clothoide":
            r_cible = min((1.0 / abs(k) for k in (el.k_debut, el.k_fin) if abs(k) > 1e-6), default=None)
            el.devers_arp = round(devers_arp_attendu(r_cible, p.categorie), 2) if r_cible else 2.5

        if anomalies:
            el.diagnostic = "hors règle"
            el.details_arp = " ; ".join(anomalies)
        else:
            el.diagnostic = "conforme"
            el.details_arp = ""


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


def associer_devers_elements(resultat_plan, profils):
    """Associe à chaque élément la médiane du dévers LiDAR mesuré sur ses profils."""
    if not profils:
        return
    for el in resultat_plan.elements:
        vals = [
            pr.devers_mesure for pr in profils
            if pr.devers_mesure is not None and el.abscisse_debut - 5.0 <= pr.abscisse <= el.abscisse_fin + 5.0
        ]
        if vals:
            el.devers_mesure = round(float(np.median(vals)), 2)
    return resultat
