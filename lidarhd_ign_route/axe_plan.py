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
    nb_douteux: int = 0


@dataclass
class ResultatAxePlan:
    elements: list[ElementAxe] = field(default_factory=list)
    ecart_maxi: float = 0.0
    ecart_moyen: float = 0.0
    points_douteux: list[dict] = field(default_factory=list)
    est_g2: bool = True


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


def _ecart_droite_svd(arr):
    """Ajuste une droite SVD libre sur ``arr`` et renvoie ``(x0, y0, xf, yf, theta, ecart_max)``."""
    c = np.mean(arr, axis=0)
    _, _, vt = np.linalg.svd(arr - c, full_matrices=False)
    tx, ty = float(vt[0, 0]), float(vt[0, 1])
    if tx * (arr[-1, 0] - arr[0, 0]) + ty * (arr[-1, 1] - arr[0, 1]) < 0:
        tx, ty = -tx, -ty
    nx, ny = -ty, tx
    rel = arr - c
    u = rel[:, 0] * tx + rel[:, 1] * ty
    v = rel[:, 0] * nx + rel[:, 1] * ny
    x0, y0 = float(c[0] + u[0] * tx), float(c[1] + u[0] * ty)
    xf, yf = float(c[0] + u[-1] * tx), float(c[1] + u[-1] * ty)
    return x0, y0, xf, yf, math.atan2(ty, tx), float(np.max(np.abs(v)))


def _ecart_cercle(arr, max_rayon=5000.0):
    """Ajuste un cercle Taubin sur ``arr`` et renvoie ``(xc, yc, R, ecart_max)`` ou ``None``."""
    cercle = _ajuster_cercle_taubin(arr)
    if cercle is None:
        return None
    xc, yc, R = cercle
    if R > max_rayon or R < 5.0:
        return None
    ec = float(np.max(np.abs(np.hypot(arr[:, 0] - xc, arr[:, 1] - yc) - R)))
    return xc, yc, R, ec


def _detecter_points_douteux(arr, seuil_ecart, k=3):
    """Détecte les points s'écartant de plus de ``seuil_ecart`` d'un modèle local (droite ou cercle) sur leurs voisins."""
    n = len(arr)
    masque_fiables = np.ones(n, dtype=bool)
    ec_locaux = np.zeros(n, dtype=np.float64)
    if n < 6:
        return masque_fiables, ec_locaux

    for i in range(n):
        i0 = max(0, i - k)
        i1 = min(n - 1, i + k)
        vois = [j for j in range(i0, i1 + 1) if j != i]
        if len(vois) < 4:
            continue
        sub = arr[vois]
        # 1) Meilleure droite SVD sur les voisins
        c = np.mean(sub, axis=0)
        _, _, vt = np.linalg.svd(sub - c, full_matrices=False)
        tx, ty = float(vt[0, 0]), float(vt[0, 1])
        ec_d = abs((arr[i, 0] - c[0]) * (-ty) + (arr[i, 1] - c[1]) * tx)
        # 2) Cercle Taubin sur les voisins (prendre le meilleur des deux modèles)
        cercle = _ajuster_cercle_taubin(sub)
        if cercle is not None and 5.0 <= cercle[2] <= 50_000.0:
            ec_c = abs(math.hypot(arr[i, 0] - cercle[0], arr[i, 1] - cercle[1]) - cercle[2])
            ec_loc = min(ec_d, ec_c)
        else:
            ec_loc = ec_d
        ec_locaux[i] = ec_loc
        if ec_loc > seuil_ecart:
            masque_fiables[i] = False
    return masque_fiables, ec_locaux


def _partitionner_droites_et_courbes(arr, seuil_ecart):
    """Partitionne ``arr`` en blocs maximaux ``('droite', i0, i1)`` ou ``('courbe', i0, i1)``.

    Priorise les alignements droits (évite de découper une droite bruitée en S).
    """
    n = len(arr)
    seuil_d = 0.80 * seuil_ecart
    seuil_c = 0.85 * seuil_ecart
    blocs = []
    i = 0
    while i < n - 1:
        # 1) Chercher la plus longue droite SVD depuis i
        j_d = i + 1
        while j_d + 1 < n:
            if _ecart_droite_svd(arr[i:j_d + 2])[5] <= seuil_d:
                j_d += 1
            else:
                break
        # 2) Chercher le plus long arc circulaire depuis i
        j_c = i + 1
        if i + 3 < n:
            k = i + 2
            while k + 1 < n:
                res_c = _ecart_cercle(arr[i:k + 2])
                if res_c is not None and res_c[3] <= seuil_c:
                    j_c = k + 1
                    k += 1
                else:
                    break

        if j_d >= j_c or (j_d - i) >= 4:
            blocs.append(("droite", i, j_d))
            i = j_d
        elif j_c > i + 2:
            blocs.append(("courbe", i, j_c))
            i = j_c
        else:
            blocs.append(("courbe", i, min(n - 1, i + 2)))
            i = min(n - 1, i + 2)
    return blocs


def _raccorder_droite_cercle_clothoide(xd, yd, thd, xc, yc, R, sens):
    """Calcule ``(u_deb, L_clo)`` pour raccorder en G2 une droite ``(xd, yd, thd)`` à un cercle ``(xc, yc, R, sens)``."""
    tx, ty = math.cos(thd), math.sin(thd)
    nx, ny = -ty, tx
    dx, dy = xc - xd, yc - yd
    u_c = dx * tx + dy * ty
    v_c = dx * nx + dy * ny
    ripage = sens * v_c - R
    if ripage < -0.25:
        return None
    if ripage <= 0.02:
        return u_c, 0.0
    L_max = min(300.0, 2.5 * R)

    def _ecart_y(L):
        xl, yl, tau = evaluer_element("clothoide", 0.0, 0.0, 0.0, L, 0.0, sens / R, L)
        return sens * (yl + sens * R * math.cos(tau)) - sens * v_c

    if _ecart_y(0.5) > 0 or _ecart_y(L_max) < 0:
        return None
    lo, hi = 0.5, L_max
    for _ in range(30):
        mid = 0.5 * (lo + hi)
        if _ecart_y(mid) < 0:
            lo = mid
        else:
            hi = mid
    L = 0.5 * (lo + hi)
    xl, _, tau = evaluer_element("clothoide", 0.0, 0.0, 0.0, L, 0.0, sens / R, L)
    u_deb = u_c - (xl - sens * R * math.sin(tau))
    return u_deb, L


def _trouver_elements_porteurs(arr, seuil_ecart, masque_fiables=None):
    """Identifie les grands alignements droits (>= 100 m) et les cercles porteurs (1 par arche de virage)."""
    n = len(arr)
    if masque_fiables is None:
        masque_fiables = np.ones(n, dtype=bool)
    seuil_d = max(0.15, 0.95 * seuil_ecart)
    # 1) Isoler les vrais alignements droits (>= 100 m et >= 5 pts)
    droites_brutes = []
    i = 0
    while i < n - 4:
        j = i + 4
        ok = False
        while j < n:
            sub = arr[i:j + 1][masque_fiables[i:j + 1]]
            if len(sub) < 3:
                j += 1
                continue
            _, _, _, _, _, ec = _ecart_droite_svd(sub)
            if ec <= seuil_d:
                ok = True
                j += 1
            else:
                break
        if ok:
            j -= 1
            lg = math.hypot(arr[j, 0] - arr[i, 0], arr[j, 1] - arr[i, 1])
            sub = arr[i:j + 1][masque_fiables[i:j + 1]]
            if lg >= 100.0 and len(sub) >= 3:
                x0, y0, xf, yf, th, _ = _ecart_droite_svd(sub)
                droites_brutes.append((i, j, x0, y0, xf, yf, th))
                i = j
                continue
        i += 1

    # Fusionner les droites consécutives quasi-colinéaires (< 1.5 deg)
    droites = []
    for d in droites_brutes:
        if droites and d[0] - droites[-1][1] <= 3:
            ang = abs((d[6] - droites[-1][6] + math.pi) % (2 * math.pi) - math.pi)
            if ang < math.radians(1.5):
                i0 = droites[-1][0]
                j1 = d[1]
                sub = arr[i0:j1 + 1][masque_fiables[i0:j1 + 1]]
                x0, y0, xf, yf, th, _ = _ecart_droite_svd(sub if len(sub) >= 3 else arr[i0:j1 + 1])
                droites[-1] = (i0, j1, x0, y0, xf, yf, th)
                continue
        droites.append(d)

    # 2) Dans chaque zone courbe entre droites, découper aux inflexions (changements de signe de courbure)
    _, kappas = _estimer_courbures(arr, fenetre=35.0)
    porteurs = []
    cur = 0
    for (i_d, j_d, x0, y0, xf, yf, th) in droites + [(n - 1, n - 1, 0, 0, 0, 0, 0)]:
        if i_d - cur >= 6:
            # Trouver les arches de même signe de courbure dans [cur .. i_d]
            arches = []
            deb_a = cur
            signe_cur = 0
            for idx in range(cur, i_d + 1):
                if not masque_fiables[idx]:
                    continue
                k = kappas[idx]
                s = 1 if k > 1.0 / 2500.0 else (-1 if k < -1.0 / 2500.0 else 0)
                if s != 0:
                    if signe_cur == 0:
                        signe_cur = s
                    elif s != signe_cur and idx - deb_a >= 5:
                        arches.append((deb_a, idx - 1, signe_cur))
                        deb_a = idx - 1
                        signe_cur = s
            if signe_cur != 0 and i_d - deb_a >= 5:
                arches.append((deb_a, i_d, signe_cur))

            for a0, a1, s_a in arches:
                # Ajuster le cercle porteur sur le cœur central de l'arche (hors clothoïdes d'entrée/sortie)
                m = a1 - a0 + 1
                c0 = a0 + max(1, m // 4)
                c1 = a1 - max(1, m // 4)
                if c1 - c0 < 3:
                    c0, c1 = a0, a1
                sub_c = arr[c0:c1 + 1][masque_fiables[c0:c1 + 1]]
                rc = _ecart_cercle(sub_c if len(sub_c) >= 3 else arr[c0:c1 + 1])
                if rc is not None:
                    xc, yc, R, _ = rc
                    porteurs.append(("cercle", a0, a1, xc, yc, R, float(s_a)))

        if i_d < j_d:
            porteurs.append(("droite", i_d, j_d, x0, y0, xf, yf, th))
        cur = j_d
    return porteurs


def _construire_schema_depuis_porteurs(arr, porteurs):
    """Construit ``(specs_init, vec_init, n_longs)`` pour optimiser une chaîne G2 générique."""
    s_pts = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1])))])
    L_tot = float(s_pts[-1])

    # Estimer (x0, y0, th0) sur le premier porteur
    p0 = porteurs[0]
    if p0[0] == "droite":
        x0, y0, th0 = p0[3], p0[4], p0[7]
    else:
        _, g0, _, xc0, yc0, R0, s0 = p0
        phi0 = math.atan2(arr[g0, 1] - yc0, arr[g0, 0] - xc0)
        x0 = xc0 + R0 * math.cos(phi0)
        y0 = yc0 + R0 * math.sin(phi0)
        th0 = phi0 + s0 * 0.5 * math.pi

    # Construire la séquence symbolique (type, k_deb_idx, k_fin_idx, L_init)
    # k_idx = -1 signifie courbure 0 (droite) ; >= 0 est l'indice du cercle dans k_inits
    k_inits = []
    schema = []  # liste de (type_elem, idx_k0, idx_k1, L_init)
    cercle_idx = {}
    for idx_p, p in enumerate(porteurs):
        if p[0] == "cercle":
            cercle_idx[idx_p] = len(k_inits)
            k_inits.append(p[6] / p[5])

    # Longueurs initiales des clothoïdes de raccord entre porteurs consécutifs
    l_clos = []
    u_deb_0 = None
    for idx_p in range(len(porteurs) - 1):
        p, p_suiv = porteurs[idx_p], porteurs[idx_p + 1]
        if p[0] == "droite" and p_suiv[0] == "cercle":
            rac = _raccorder_droite_cercle_clothoide(p[3], p[4], p[7], p_suiv[3], p_suiv[4], p_suiv[5], p_suiv[6])
            if rac is not None:
                if idx_p == 0:
                    u_deb_0 = rac[0]
                l_clos.append(max(0.5, rac[1]))
            else:
                l_clos.append(55.0)
        elif p[0] == "cercle" and p_suiv[0] == "droite":
            rac = _raccorder_droite_cercle_clothoide(p_suiv[3], p_suiv[4], p_suiv[7] + math.pi, p[3], p[4], p[5], -p[6])
            l_clos.append(max(0.5, rac[1]) if rac is not None else 55.0)
        elif p[0] == "cercle" and p_suiv[0] == "cercle":
            ka = p[6] / p[5]
            kb = p_suiv[6] / p_suiv[5]
            l_clos.append(120.0 if (ka * kb < 0) else 50.0)
        else:
            return None

    for idx_p, p in enumerate(porteurs):
        lg_brute = u_deb_0 if (idx_p == 0 and u_deb_0 is not None and u_deb_0 > 20.0) else float(s_pts[p[2]] - s_pts[p[1]])
        retrait_g = 0.5 * l_clos[idx_p - 1] if idx_p > 0 else 0.0
        retrait_d = 0.0 if (idx_p == 0 and u_deb_0 is not None) else (0.5 * l_clos[idx_p] if idx_p < len(porteurs) - 1 else 0.0)
        lg_nette = max(15.0, lg_brute - retrait_g - retrait_d)
        if p[0] == "droite":
            if idx_p < len(porteurs) - 1:
                schema.append(("droite", -1, -1, lg_nette))
            else:
                schema.append(("droite_fin", -1, -1, lg_nette))
        else:
            ki = cercle_idx[idx_p]
            schema.append(("arc", ki, ki, lg_nette))

        if idx_p < len(porteurs) - 1:
            p_suiv = porteurs[idx_p + 1]
            ik0 = -1 if p[0] == "droite" else cercle_idx[idx_p]
            ik1 = -1 if p_suiv[0] == "droite" else cercle_idx[idx_p + 1]
            schema.append(("clothoide", ik0, ik1, l_clos[idx_p]))

    # Vecteur de paramètres : [x0, y0, th0, L_0, ..., L_{m-1}, k_0, ..., k_{c-1}]
    longs_init = [sp[3] for sp in schema if sp[0] != "droite_fin"]
    vec = np.array([x0, y0, th0] + longs_init + k_inits, dtype=np.float64)
    return schema, vec, len(longs_init), L_tot


def _echantillonner_element_rapide(te, x0, y0, th0, lg, k0, k1, pas=2.5):
    """Échantillonne un élément en une seule passe O(N) et renvoie ``(pts_xy, xf, yf, thf)``."""
    if lg <= 0:
        return np.empty((0, 2), dtype=np.float64), x0, y0, th0
    if te == "droite" or (abs(k0) < 1e-9 and abs(k1) < 1e-9):
        xf = x0 + lg * math.cos(th0)
        yf = y0 + lg * math.sin(th0)
        ts = np.linspace(0.0, 1.0, max(2, int(math.ceil(lg / pas))) + 1)[1:]
        pts = np.column_stack([x0 + ts * (xf - x0), y0 + ts * (yf - y0)])
        return pts, xf, yf, th0
    if te == "arc" or abs(k1 - k0) < 1e-9:
        k = 0.5 * (k0 + k1)
        if abs(k) < 1e-9:
            return _echantillonner_element_rapide("droite", x0, y0, th0, lg, 0.0, 0.0, pas)
        n = max(4, int(math.ceil(lg / pas)))
        ss = np.linspace(0.0, lg, n + 1)[1:]
        ths = th0 + k * ss
        xs = x0 + (np.sin(ths) - math.sin(th0)) / k
        ys = y0 - (np.cos(ths) - math.cos(th0)) / k
        return np.column_stack([xs, ys]), float(xs[-1]), float(ys[-1]), float(ths[-1])

    # Clothoïde vectorisée en une passe (pas fin <= 0.5 m)
    dk = (k1 - k0) / lg
    n_sous = max(8, int(math.ceil(lg / min(0.5, pas))))
    h = lg / n_sous
    us = np.linspace(0.0, lg, n_sous + 1)
    ths = th0 + k0 * us + 0.5 * dk * (us * us)
    cx_s = np.cos(ths)
    sy_s = np.sin(ths)
    dx = 0.5 * h * (cx_s[:-1] + cx_s[1:])
    dy = 0.5 * h * (sy_s[:-1] + sy_s[1:])
    xs = x0 + np.cumsum(dx)
    ys = y0 + np.cumsum(dy)
    stride = max(1, int(round(pas / h)))
    pts = np.column_stack([xs[stride - 1::stride], ys[stride - 1::stride]])
    if len(pts) == 0 or (pts[-1, 0] != xs[-1] or pts[-1, 1] != ys[-1]):
        pts = np.vstack([pts, [xs[-1], ys[-1]]]) if len(pts) else np.array([[xs[-1], ys[-1]]])
    return pts, float(xs[-1]), float(ys[-1]), float(ths[-1])


def _dist_points_polyligne(arr, poly):
    """Distance minimale exacte (m) de chaque point de ``arr`` ``(N, 2)`` aux segments de ``poly`` ``(M, 2)``."""
    a = poly[:-1]  # (S, 2)
    b = poly[1:]   # (S, 2)
    ab = b - a
    l2 = np.sum(ab * ab, axis=1)  # (S,)
    l2_safe = np.where(l2 > 1e-12, l2, 1.0)
    # Projection de chaque point (N, 1, 2) sur chaque segment (1, S, 2)
    ap = arr[:, None, :] - a[None, :, :]
    t = np.sum(ap * ab[None, :, :], axis=2) / l2_safe[None, :]
    t = np.clip(t, 0.0, 1.0)
    proj = a[None, :, :] + t[:, :, None] * ab[None, :, :]
    d2 = np.sum((arr[:, None, :] - proj) ** 2, axis=2)
    return np.sqrt(np.min(d2, axis=1))


def _assembler_porteurs_lm(arr, porteurs, masque_fiables=None):
    """Optimise globalement une chaîne G2 (droites, arcs, clothoïdes) par Levenberg-Marquardt + IRLS minimax."""
    if masque_fiables is None:
        masque_fiables = np.ones(len(arr), dtype=bool)
    prep = _construire_schema_depuis_porteurs(arr, porteurs)
    if prep is None:
        return [], 1e9, 0
    schema, vec, n_longs, L_tot = prep
    n_longs_val = n_longs
    n_k = len(vec) - 3 - n_longs_val
    if n_k == 0:
        return [], 1e9, 0
    x0_ref, y0_ref, th0_ref = float(vec[0]), float(vec[1]), float(vec[2])
    nx0_ref, ny0_ref = -math.sin(th0_ref), math.cos(th0_ref)
    vec_red = np.concatenate([[0.0, th0_ref], vec[3:]])

    def _unpack_start(v):
        dn0 = float(v[0])
        return x0_ref + dn0 * nx0_ref, y0_ref + dn0 * ny0_ref, float(v[1])

    def _eval(v):
        vx0, vy0, vth0 = _unpack_start(v)
        longs = v[2:2 + n_longs_val]
        ks = v[2 + n_longs_val:]
        specs = []
        li = 0
        cx, cy, cth = vx0, vy0, vth0
        pts_e = [np.array([[cx, cy]], dtype=np.float64)]
        for idx_s, (te, ik0, ik1, _) in enumerate(schema):
            ka = 0.0 if ik0 < 0 else float(ks[ik0])
            kb = 0.0 if ik1 < 0 else float(ks[ik1])
            if te == "droite_fin":
                lg = max(5.0, (arr[-1, 0] - cx) * math.cos(cth) + (arr[-1, 1] - cy) * math.sin(cth))
                specs.append(("droite", lg, 0.0, 0.0))
            else:
                min_s = 0.0 if (te == "droite" and idx_s > 0) else (0.5 if te == "clothoide" else 5.0)
                lg = max(min_s, float(longs[li]))
                li += 1
                if lg < 0.5 and te == "droite" and idx_s > 0:
                    continue
                specs.append((te, lg, ka, kb))
            pts_el, cx, cy, cth = _echantillonner_element_rapide(specs[-1][0], cx, cy, cth, specs[-1][1], ka, kb, pas=1.5)
            pts_e.append(pts_el)
        return np.vstack(pts_e), specs

    def _residus(v):
        pe, _ = _eval(v)
        d_all = np.hypot(arr[:, 0:1] - pe[:, 0][None, :], arr[:, 1:2] - pe[:, 1][None, :])
        idx = np.argmin(d_all, axis=1)
        res = np.zeros(len(arr), dtype=np.float64)
        for m in range(len(arr)):
            j = int(idx[m])
            best_d2 = 1e18
            best_sd = 0.0
            for s_idx in (max(0, j - 1), min(len(pe) - 2, j)):
                ax, ay = pe[s_idx]
                bx, by = pe[s_idx + 1]
                dx, dy = bx - ax, by - ay
                l2 = dx * dx + dy * dy
                if l2 == 0:
                    continue
                t = max(0.0, min(1.0, ((arr[m, 0] - ax) * dx + (arr[m, 1] - ay) * dy) / l2))
                px, py = ax + t * dx, ay + t * dy
                d2 = (arr[m, 0] - px) ** 2 + (arr[m, 1] - py) ** 2
                if d2 < best_d2:
                    best_d2 = d2
                    nm = math.sqrt(l2)
                    nx, ny = -dy / nm, dx / nm
                    best_sd = (arr[m, 0] - px) * nx + (arr[m, 1] - py) * ny
            res[m] = best_sd
        return res

    v = vec_red.copy()
    eps = np.array([1e-3, 1e-5] + [0.02] * n_longs_val + [1e-6] * n_k, dtype=np.float64)
    k_inits = vec_red[2 + n_longs_val:].copy()
    w = np.where(masque_fiables, 1.0, 0.05)

    def _run_lm(v_start, poids, max_it):
        vv = v_start.copy()
        lam = 1e-2
        r0 = _residus(vv)
        cost0 = float(np.sum(poids * (r0 ** 2)))
        for _ in range(max_it):
            J = np.zeros((len(r0), len(vv)), dtype=np.float64)
            for j in range(len(vv)):
                vp = vv.copy()
                vp[j] += eps[j]
                J[:, j] = (_residus(vp) - r0) / eps[j]
            Jw = J * poids[:, None]
            A = J.T @ Jw + lam * np.eye(len(vv))
            b = -(J.T @ (poids * r0))
            dv = np.linalg.lstsq(A, b, rcond=None)[0]
            v_new = vv + dv
            for li_b, (te_b, _, _, _) in enumerate([sp for sp in schema if sp[0] != "droite_fin"]):
                min_l = 0.0 if (te_b == "droite" and li_b > 0) else (0.5 if te_b == "clothoide" else 5.0)
                v_new[2 + li_b] = max(min_l, v_new[2 + li_b])
            for ik in range(n_k):
                ki0 = k_inits[ik]
                sgn = 1.0 if ki0 >= 0 else -1.0
                mag = max(0.20 * abs(ki0), min(4.0 * abs(ki0), abs(v_new[2 + n_longs_val + ik])))
                v_new[2 + n_longs_val + ik] = sgn * mag
            r_new = _residus(v_new)
            cost_new = float(np.sum(poids * (r_new ** 2)))
            if cost_new < cost0:
                vv, r0, cost0 = v_new, r_new, cost_new
                lam = max(1e-6, lam * 0.5)
                if np.max(np.abs(dv[2:2 + n_longs_val])) < 1e-3 and abs(dv[0]) < 1e-4:
                    break
            else:
                lam *= 5.0
        return vv, r0

    # Passe 1 : L2 standard
    v, r0 = _run_lm(v, w, 45)
    best_v = v.copy()
    best_max = float(np.max(np.abs(r0[masque_fiables]))) if np.any(masque_fiables) else float(np.max(np.abs(r0)))
    # Passe 2 : IRLS de Lawson (minimax monotone sur les points fiables uniquement)
    for _ in range(3):
        abs_r = np.abs(r0)
        max_f = float(np.max(abs_r[masque_fiables])) if np.any(masque_fiables) else float(np.max(abs_r))
        if max_f <= 0.10:
            break
        w_f = w[masque_fiables] * (0.25 + abs_r[masque_fiables] / (max_f + 1e-6))
        w_f = w_f / float(np.mean(w_f))
        w = np.where(masque_fiables, 1.0, 0.05)
        w[masque_fiables] = w_f
        v_ir, r_ir = _run_lm(v, w, 15)
        max_ir = float(np.max(np.abs(r_ir[masque_fiables]))) if np.any(masque_fiables) else float(np.max(np.abs(r_ir)))
        if max_ir < best_max:
            best_v, best_max = v_ir.copy(), max_ir
        v, r0 = v_ir, r_ir
    v = best_v

    _, specs = _eval(v)
    dists_par_el = []
    cx, cy, cth = _unpack_start(v)
    geom_els = []
    for te, lg, ka, kb in specs:
        pas_el = lg if te == "droite" else 1.0
        pts_el, xf, yf, thf = _echantillonner_element_rapide(te, cx, cy, cth, lg, ka, kb, pas=pas_el)
        pts_el = np.vstack([[[cx, cy]], pts_el])
        d_el = _dist_points_polyligne(arr, pts_el)
        dists_par_el.append(d_el)
        geom_els.append((cx, cy, cth, xf, yf, thf))
        cx, cy, cth = xf, yf, thf
    mat_d = np.stack(dists_par_el, axis=1)
    meilleur_el = np.argmin(mat_d, axis=1)
    ec_par_pt = np.min(mat_d, axis=1)
    ec_pour_pire = np.where(masque_fiables, ec_par_pt, -1.0)
    m_pire = int(np.argmax(ec_pour_pire))
    ec_max = float(ec_par_pt[m_pire]) if np.any(masque_fiables) else float(np.max(ec_par_pt))

    elements = []
    absc = 0.0
    for idx_e, ((te, lg, ka, kb), (cx, cy, cth, xf, yf, thf)) in enumerate(zip(specs, geom_els)):
        m_e_f = (meilleur_el == idx_e) & masque_fiables
        ec_el = float(np.max(mat_d[m_e_f, idx_e])) if np.any(m_e_f) else 0.0
        nb_dout_el = int(np.sum((meilleur_el == idx_e) & (~masque_fiables)))

        rayon = (1.0 / abs(ka)) if (te == "arc" and abs(ka) > 1e-7) else None
        xc_el = (cx - math.sin(cth) / ka) if rayon is not None else None
        yc_el = (cy + math.cos(cth) / ka) if rayon is not None else None
        dk = abs(kb - ka)
        param_a = math.sqrt(lg / dk) if (te == "clothoide" and dk > 1e-9) else None

        elements.append(ElementAxe(
            type_elem=te, abscisse_debut=absc, abscisse_fin=absc + lg,
            longueur=lg, x_debut=cx, y_debut=cy, theta_debut=cth,
            x_fin=xf, y_fin=yf, theta_fin=thf, k_debut=ka, k_fin=kb,
            rayon=rayon, x_centre=xc_el, y_centre=yc_el, param_a=param_a,
            ecart_maxi=ec_el, nb_douteux=nb_dout_el,
        ))
        absc += lg
    return elements, ec_max, m_pire


def _raffiner_porteurs(arr, porteurs, m_pire):
    """Scinde le porteur cercle contenant ``m_pire`` en deux (courbe en ove) ou ajuste la droite intermédiaire."""
    # Trouver le porteur qui couvre m_pire (ou le plus proche)
    cible = None
    for idx_p, p in enumerate(porteurs):
        if p[1] <= m_pire <= p[2]:
            cible = idx_p
            break
    if cible is None:
        cible = min(range(len(porteurs)), key=lambda i: min(abs(m_pire - porteurs[i][1]), abs(m_pire - porteurs[i][2])))

    # Si cible est une courte droite intermédiaire entre deux cercles -> la supprimer (S direct)
    p = porteurs[cible]
    if p[0] == "droite" and 0 < cible < len(porteurs) - 1:
        nouv = list(porteurs)
        nouv.pop(cible)
        return nouv

    # Si cible est une droite d'extrémité qui dépasse encore la tolérance -> arc de très grand rayon
    if p[0] == "droite":
        _, d0, d1, *_ = p
        if d1 - d0 >= 5:
            rc_gd = _ecart_cercle(arr[d0:d1 + 1], max_rayon=60_000.0)
            if rc_gd is not None and rc_gd[3] <= 0.16:
                p0m, pmm, p1m = arr[d0], arr[(d0 + d1) // 2], arr[d1]
                cr = (pmm[0] - p0m[0]) * (p1m[1] - pmm[1]) - (pmm[1] - p0m[1]) * (p1m[0] - pmm[0])
                sens_gd = 1.0 if cr >= 0 else -1.0
                return porteurs[:cible] + [("cercle", d0, d1, rc_gd[0], rc_gd[1], rc_gd[2], sens_gd)] + porteurs[cible + 1:]

    # Chercher le cercle cible (ou le cercle voisin le plus proche si m_pire est dans une transition)
    if p[0] != "cercle":
        cercles = [i for i, pp in enumerate(porteurs) if pp[0] == "cercle"]
        if not cercles:
            return None
        cible = min(cercles, key=lambda i: min(abs(m_pire - porteurs[i][1]), abs(m_pire - porteurs[i][2])))
        p = porteurs[cible]

    _, a0, a1, xc, yc, R, sens = p
    if a1 - a0 < 6:
        return None
    mid = max(a0 + 3, min(a1 - 3, m_pire if (a0 + 3 <= m_pire <= a1 - 3) else (a0 + a1) // 2))
    rc1 = _ecart_cercle(arr[a0:mid + 1])
    rc2 = _ecart_cercle(arr[mid:a1 + 1])
    c1 = ("cercle", a0, mid, rc1[0], rc1[1], rc1[2], sens) if rc1 else ("cercle", a0, mid, xc, yc, R, sens)
    c2 = ("cercle", mid, a1, rc2[0], rc2[1], rc2[2], sens) if rc2 else ("cercle", mid, a1, xc, yc, R, sens)
    return porteurs[:cible] + [c1, c2] + porteurs[cible + 1:]


def _segmenter_et_ajuster(pts, seuil_ecart=0.20, autoriser_clothoides=True, masque_fiables=None,
                          progres=None, annule=None):
    """Construit l'axe en plan G2 par éléments porteurs (droites, cercles, clothoïdes) avec raffinement."""
    arr = np.asarray(pts, dtype=np.float64)
    n = len(arr)
    if n < 2:
        return [], True
    if masque_fiables is None:
        masque_fiables = np.ones(n, dtype=bool)

    if progres:
        progres(10, "Détection des éléments porteurs")
    porteurs = _trouver_elements_porteurs(arr, seuil_ecart, masque_fiables=masque_fiables)
    meilleur_els, meilleur_ec = None, 1e9
    if autoriser_clothoides and len(porteurs) >= 2 and any(p[0] == "cercle" for p in porteurs):
        p_cur = list(porteurs)
        for it_r in range(4):
            if annule and annule():
                return (meilleur_els, True) if meilleur_els is not None else ([], True)
            if progres:
                progres(20 + it_r * 18, f"Ajustement G2 (passe {it_r + 1}/4)")
            elements, ec_max, m_pire = _assembler_porteurs_lm(arr, p_cur, masque_fiables=masque_fiables)
            if elements and ec_max < meilleur_ec:
                meilleur_els, meilleur_ec = elements, ec_max
            if ec_max <= seuil_ecart:
                return elements, True
            p_suiv = _raffiner_porteurs(arr, p_cur, m_pire)
            if p_suiv is None:
                break
            p_cur = p_suiv

    els_g1 = _segmenter_et_ajuster_g1(arr, seuil_ecart, autoriser_clothoides)
    if els_g1:
        ec_g1 = max(e.ecart_maxi for e in els_g1)
        if ec_g1 <= seuil_ecart and (meilleur_els is None or len(els_g1) <= max(20, len(arr) // 3)):
            return els_g1, False
    if meilleur_els is not None:
        return meilleur_els, True
    return els_g1, False


def _segmenter_et_ajuster_g1(arr, seuil_ecart, autoriser_clothoides):
    """Découpe une polyligne en alignements droits purs et courbes G1 respectant ``seuil_ecart``."""
    n = len(arr)

    blocs = _partitionner_droites_et_courbes(arr, seuil_ecart)
    elements = []

    # Initialisation sur le premier bloc
    type0, i0_0, i1_0 = blocs[0]
    if type0 == "droite":
        x0, y0, _, _, theta0, _ = _ecart_droite_svd(arr[i0_0:i1_0 + 1])
    else:
        _, _, theta0 = _ajuster_droite_svd(arr[:min(4, n)])
        x0, y0 = float(arr[0, 0]), float(arr[0, 1])

    x_courant, y_courant, theta_courant = x0, y0, theta0
    absc_courante = 0.0
    k_courant = 0.0

    for idx_b, (tb, i0, i1) in enumerate(blocs):
        seg = arr[i0:i1 + 1]
        if len(seg) < 2:
            continue

        if tb == "droite":
            _, _, xf_d, yf_d, th_d, _ = _ecart_droite_svd(seg)
            # Écart si l'on part de (x_courant, y_courant) vers (xf_d, yf_d)
            vx, vy = xf_d - x_courant, yf_d - y_courant
            lg = math.hypot(vx, vy)
            if lg > 1e-6:
                th_ligne = math.atan2(vy, vx)
                tx, ty = math.cos(th_ligne), math.sin(th_ligne)
                nx, ny = -ty, tx
                rel = seg - np.array([x_courant, y_courant])
                ec_ligne = float(np.max(np.abs(rel[:, 0] * nx + rel[:, 1] * ny)))
                dth = abs((th_ligne - theta_courant + math.pi) % (2 * math.pi) - math.pi)
                # Si aligné (ou premier bloc) : 1 seule droite pure sans aucun zigzag !
                if (idx_b == 0 or dth <= math.radians(1.2)) and ec_ligne <= seuil_ecart:
                    xf, yf, thf = evaluer_element("droite", x_courant, y_courant, th_ligne, lg, 0.0, 0.0, lg)
                    elements.append(ElementAxe(
                        type_elem="droite", abscisse_debut=absc_courante, abscisse_fin=absc_courante + lg,
                        longueur=lg, x_debut=x_courant, y_debut=y_courant, theta_debut=th_ligne,
                        x_fin=xf, y_fin=yf, theta_fin=thf, k_debut=0.0, k_fin=0.0, ecart_maxi=ec_ligne,
                    ))
                    x_courant, y_courant, theta_courant = xf, yf, thf
                    absc_courante += lg
                    k_courant = 0.0
                    continue
                # Sinon, petit raccord courbe sur les 2 premiers pas pour rejoindre l'alignement droit
                if len(seg) >= 5 and ec_ligne <= seuil_ecart:
                    mid = min(i0 + 2, i1 - 2)
                    elem_rac = _construire_element_entre(
                        arr[i0:mid + 1], absc_courante, x_courant, y_courant, theta_courant, k_courant,
                        autoriser_clothoides=autoriser_clothoides,
                    )
                    if elem_rac is not None and elem_rac.ecart_maxi <= seuil_ecart:
                        elements.append(elem_rac)
                        x_courant, y_courant, theta_courant = elem_rac.x_fin, elem_rac.y_fin, elem_rac.theta_fin
                        absc_courante = elem_rac.abscisse_fin
                        k_courant = 0.0
                        seg2 = arr[mid:i1 + 1]
                        _, _, xf2, yf2, _, _ = _ecart_droite_svd(seg2)
                        lg2 = math.hypot(xf2 - x_courant, yf2 - y_courant)
                        if lg2 > 1e-6:
                            th2 = math.atan2(yf2 - y_courant, xf2 - x_courant)
                            rel2 = seg2 - np.array([x_courant, y_courant])
                            ec2 = float(np.max(np.abs(rel2[:, 0] * (-math.sin(th2)) + rel2[:, 1] * math.cos(th2))))
                            if ec2 <= seuil_ecart:
                                xf, yf, thf = evaluer_element("droite", x_courant, y_courant, th2, lg2, 0.0, 0.0, lg2)
                                elements.append(ElementAxe(
                                    type_elem="droite", abscisse_debut=absc_courante, abscisse_fin=absc_courante + lg2,
                                    longueur=lg2, x_debut=x_courant, y_debut=y_courant, theta_debut=th2,
                                    x_fin=xf, y_fin=yf, theta_fin=thf, k_debut=0.0, k_fin=0.0, ecart_maxi=ec2,
                                ))
                                x_courant, y_courant, theta_courant = xf, yf, thf
                                absc_courante += lg2
                                continue

        # Bloc courbe (ou droite nécessitant subdivision locale)
        pile = [(i0, i1)]
        while pile:
            a, b = pile.pop(0)
            sub = arr[a:b + 1]
            if len(sub) < 2:
                continue
            elem = _construire_element_entre(
                sub, absc_courante, x_courant, y_courant, theta_courant, k_courant,
                autoriser_clothoides=autoriser_clothoides,
            )
            if elem is None:
                continue
            if elem.ecart_maxi > seuil_ecart and (b - a) >= 2:
                mid = (a + b) // 2
                if mid == a:
                    mid = a + 1
                pile.insert(0, (mid, b))
                pile.insert(0, (a, mid))
                continue
            elements.append(elem)
            x_courant, y_courant, theta_courant = elem.x_fin, elem.y_fin, elem.theta_fin
            absc_courante = elem.abscisse_fin
            k_courant = elem.k_fin if elem.type_elem == "clothoide" else 0.0

    return elements


def ajuster_axe_plan(points, seuil_ecart=0.20, autoriser_clothoides=True, progres=None, annule=None):
    """Construit un axe en plan fidèle (droites, arcs, clothoïdes) sur ``points`` [(x, y), ...]."""
    if len(points) < 2:
        return ResultatAxePlan()
    arr = np.asarray(points, dtype=np.float64)
    if progres:
        progres(5, "Détection des points douteux")
    masque_fiables, ec_locaux = _detecter_points_douteux(arr, seuil_ecart=seuil_ecart, k=3)
    elements, est_g2 = _segmenter_et_ajuster(
        arr, seuil_ecart=seuil_ecart, autoriser_clothoides=autoriser_clothoides,
        masque_fiables=masque_fiables, progres=progres, annule=annule,
    )
    ecarts = [e.ecart_maxi for e in elements] if elements else [0.0]

    # Calculer l'écart réel à l'axe des points douteux pour le rapport
    douteux = []
    if elements and not np.all(masque_fiables):
        s_cum = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(arr[:, 0]), np.diff(arr[:, 1])))])
        pts_axe = []
        for el in elements:
            pas_el = el.longueur if el.type_elem == "droite" else 0.5
            pts_el, *_ = _echantillonner_element_rapide(
                el.type_elem, el.x_debut, el.y_debut, el.theta_debut, el.longueur, el.k_debut, el.k_fin, pas=pas_el
            )
            pts_axe.append(np.vstack([[[el.x_debut, el.y_debut]], pts_el]))
        poly_axe = np.vstack(pts_axe)
        ec_axe_all = _dist_points_polyligne(arr, poly_axe)
        for i in range(len(arr)):
            if not masque_fiables[i]:
                douteux.append({
                    "index": i + 1,
                    "abscisse": round(float(s_cum[i]), 1),
                    "x": float(arr[i, 0]),
                    "y": float(arr[i, 1]),
                    "ecart_local": round(float(ec_locaux[i]), 3),
                    "ecart_axe": round(float(ec_axe_all[i]), 3),
                })

    return ResultatAxePlan(
        elements=elements,
        ecart_maxi=max(ecarts),
        ecart_moyen=float(np.mean(ecarts)),
        points_douteux=douteux,
        est_g2=est_g2,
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
        return resultat_plan
    for el in resultat_plan.elements:
        vals = [
            pr.devers_mesure for pr in profils
            if pr.devers_mesure is not None and el.abscisse_debut - 5.0 <= pr.abscisse <= el.abscisse_fin + 5.0
        ]
        if vals:
            el.devers_mesure = round(float(np.median(vals)), 2)
    return resultat_plan
