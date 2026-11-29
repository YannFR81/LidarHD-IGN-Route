"""Construction de l'axe d'une route à partir des tronçons BD TOPO. Module sans dépendance à QGIS.

Les tronçons forment un graphe (nœuds = extrémités, arêtes = tronçons). On en tire une polyligne ordonnée :
- chemin le plus long (« double balayage ») pour la route entière ;
- chemin entre deux communes, deux PR ou deux points cliqués.
Puis on localise des points sur cette polyligne (abscisse curviligne) et on en extrait un morceau.

Coordonnées en mètres (Lambert 93), sous forme de listes de tuples (x, y).
"""

import heapq
import math

from .geoplateforme import cle_section

PRECISION = 0.01  # m : deux extrémités plus proches sont le même nœud
TOLERANCE_PR = 15.0       # m : au-delà, alerte (cahier des charges §2)
TOLERANCE_POINT = 100.0   # m : au-delà, erreur


class ErreurAxe(Exception):
    """Axe impossible à construire (route discontinue, point trop loin…)."""


def _cle(p):
    return (round(p[0] / PRECISION), round(p[1] / PRECISION))


def longueur(ligne):
    return sum(math.dist(a, b) for a, b in zip(ligne, ligne[1:]))


class Graphe:
    """Graphe non orienté des tronçons ; chaque arête garde sa géométrie."""

    def __init__(self, lignes):
        self.coord = {}       # nœud → (x, y)
        self.voisins = {}     # nœud → [(voisin, n° d'arête)]
        self.aretes = []      # (n1, n2, géométrie de n1 vers n2, longueur)
        for ligne in lignes:
            ligne = [(float(p[0]), float(p[1])) for p in ligne]
            if len(ligne) < 2:
                continue
            n1, n2 = _cle(ligne[0]), _cle(ligne[-1])
            if n1 == n2 and longueur(ligne) == 0:
                continue
            self.coord.setdefault(n1, ligne[0])
            self.coord.setdefault(n2, ligne[-1])
            i = len(self.aretes)
            self.aretes.append((n1, n2, ligne, longueur(ligne)))
            self.voisins.setdefault(n1, []).append((n2, i))
            self.voisins.setdefault(n2, []).append((n1, i))

    def __len__(self):
        return len(self.aretes)

    def composantes(self):
        """Ensembles de nœuds connexes, du plus long (somme des tronçons) au plus court."""
        vus, comps = set(), []
        for depart in self.voisins:
            if depart in vus:
                continue
            pile, comp = [depart], set()
            while pile:
                n = pile.pop()
                if n in comp:
                    continue
                comp.add(n)
                pile.extend(v for v, _ in self.voisins[n] if v not in comp)
            vus |= comp
            comps.append(comp)
        long_ = lambda c: sum(a[3] for a in self.aretes if a[0] in c)
        return sorted(comps, key=long_, reverse=True)

    def dijkstra(self, sources):
        """Distances et prédécesseurs depuis un ou plusieurs nœuds sources."""
        dist, pred = {}, {}
        tas = [(0.0, s) for s in sources]
        for s in sources:
            dist[s] = 0.0
        heapq.heapify(tas)
        while tas:
            d, n = heapq.heappop(tas)
            if d > dist.get(n, math.inf):
                continue
            for v, i in self.voisins[n]:
                nd = d + self.aretes[i][3]
                if nd < dist.get(v, math.inf):
                    dist[v], pred[v] = nd, (n, i)
                    heapq.heappush(tas, (nd, v))
        return dist, pred

    def chemin(self, depart, arrivee):
        """Polyligne du plus court chemin entre deux nœuds ; ErreurAxe si non reliés."""
        dist, pred = self.dijkstra([depart])
        if arrivee not in dist:
            raise ErreurAxe("Les deux extrémités ne sont pas reliées par la route (axe discontinu).")
        return self._polyligne(pred, depart, arrivee)

    def _polyligne(self, pred, depart, arrivee):
        etapes, n = [], arrivee
        while n != depart:
            p, i = pred[n]
            etapes.append((p, n, i))
            n = p
        ligne = [self.coord[depart]]
        for p, n, i in reversed(etapes):
            n1, _n2, geom, _l = self.aretes[i]
            morceau = geom if n1 == p else list(reversed(geom))
            ligne.extend(morceau[1:])
        return ligne

    def chemin_principal(self, noeuds=None):
        """Chemin le plus long (approché par double balayage) dans une composante."""
        noeuds = noeuds or self.composantes()[0]
        depart = next(iter(noeuds))
        dist, _ = self.dijkstra([depart])
        a = max((n for n in noeuds if n in dist), key=dist.get)
        dist, pred = self.dijkstra([a])
        b = max((n for n in noeuds if n in dist), key=dist.get)
        return self._polyligne(pred, a, b)

    def arete_proche(self, p):
        """N° du tronçon le plus proche d'un point."""
        return min(range(len(self.aretes)), key=lambda i: localiser(self.aretes[i][2], p)[1])

    def chemin_par_aretes(self, ia, ib):
        """Polyligne couvrant entièrement les tronçons ia et ib, reliés par le plus court chemin."""
        a1, a2, ga, _ = self.aretes[ia]
        if ia == ib:
            return list(ga)
        b1, b2, gb, _ = self.aretes[ib]
        meilleur = None
        for geom_a, fin_a in ((ga, a2), (list(reversed(ga)), a1)):
            dist, pred = self.dijkstra([fin_a])
            for geom_b, debut_b in ((gb, b1), (list(reversed(gb)), b2)):
                if debut_b not in dist:
                    continue
                total = dist[debut_b]
                if meilleur is None or total < meilleur[0]:
                    milieu = self._polyligne(pred, fin_a, debut_b) if debut_b != fin_a else [self.coord[fin_a]]
                    meilleur = (total, geom_a + milieu[1:] + geom_b[1:])
        if meilleur is None:
            raise ErreurAxe("Les deux extrémités ne sont pas reliées par la route (axe discontinu).")
        return meilleur[1]

    def noeud_proche(self, p):
        """Nœud le plus proche d'un point, et sa distance."""
        n = min(self.coord, key=lambda k: math.dist(self.coord[k], p))
        return n, math.dist(self.coord[n], p)

    def plus_loin(self, candidats, sources):
        """Parmi les candidats, le nœud le plus éloigné (le long de la route) des sources."""
        dist, _ = self.dijkstra(list(sources))
        joignables = [n for n in candidats if n in dist]
        if not joignables:
            raise ErreurAxe("Les communes choisies ne sont pas reliées par la route (axe discontinu).")
        return max(joignables, key=dist.get)


# --- opérations sur une polyligne -----------------------------------------------------------------
def localiser(ligne, p):
    """(abscisse curviligne du projeté de p sur la ligne, distance de p à la ligne)."""
    meilleur, cumul = (0.0, math.inf), 0.0
    for a, b in zip(ligne, ligne[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
        q = (a[0] + t * dx, a[1] + t * dy)
        d = math.dist(p, q)
        if d < meilleur[1]:
            meilleur = (cumul + t * math.sqrt(l2), d)
        cumul += math.sqrt(l2)
    return meilleur


def point_a(ligne, s):
    """Point situé à l'abscisse s (bornée à la ligne)."""
    cumul = 0.0
    for a, b in zip(ligne, ligne[1:]):
        l = math.dist(a, b)
        if cumul + l >= s and l > 0:
            t = (s - cumul) / l
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        cumul += l
    return ligne[-1] if s > 0 else ligne[0]


def morceau(ligne, s0, s1):
    """Partie de la ligne entre les abscisses s0 et s1 (bornées, s0 < s1)."""
    total = longueur(ligne)
    s0, s1 = max(0.0, min(s0, total)), max(0.0, min(s1, total))
    if s1 < s0:
        s0, s1 = s1, s0
    res, cumul = [point_a(ligne, s0)], 0.0
    for a, b in zip(ligne, ligne[1:]):
        cumul += math.dist(a, b)
        if s0 < cumul < s1:
            res.append(b)
    fin = point_a(ligne, s1)
    if math.dist(res[-1], fin) > 1e-9:
        res.append(fin)
    return res


def prolonger(ligne, avant, apres):
    """Prolonge la ligne en ligne droite de « avant » m au début et « apres » m à la fin."""
    def ext(p, q, d):  # point au-delà de p, dans la direction q → p
        l = math.dist(p, q)
        if l == 0 or d <= 0:
            return None
        return (p[0] + (p[0] - q[0]) * d / l, p[1] + (p[1] - q[1]) * d / l)
    res = list(ligne)
    debut, fin = ext(ligne[0], ligne[1], avant), ext(ligne[-1], ligne[-2], apres)
    if debut:
        res.insert(0, debut)
    if fin:
        res.append(fin)
    return res


def troncon_entre_points(graphe, pa, pb, marge=0.0, decalage_a=0.0, decalage_b=0.0, tolerance=100.0):
    """Axe entre deux points (PR ou clics) proches de la route.

    Chaque point est rattaché au tronçon le plus proche ; l'axe enchaîne ces deux tronçons par le plus court
    chemin, est prolongé d'un tronçon de chaque côté (pour la marge), puis découpé aux projetés des points
    décalés de « decalage_* » m le long de l'axe (abscisse depuis le PR), plus la marge.
    Renvoie (polyligne, infos) ; infos = {'ecart_a', 'ecart_b'} distances des points à l'axe.
    """
    ia, ib = graphe.arete_proche(pa), graphe.arete_proche(pb)
    ligne = graphe.chemin_par_aretes(ia, ib)
    ligne = _ajouter_voisin(graphe, ligne, _cle(ligne[0]), au_debut=True)
    ligne = _ajouter_voisin(graphe, ligne, _cle(ligne[-1]), au_debut=False)
    sa, ea = localiser(ligne, pa)
    sb, eb = localiser(ligne, pb)
    if sb < sa:  # chemin parcouru à l'envers (cas des deux points sur un même tronçon)
        ligne = list(reversed(ligne))
        sa, ea = localiser(ligne, pa)
        sb, eb = localiser(ligne, pb)
    for nom, e in (("début", ea), ("fin", eb)):
        if e > tolerance:
            raise ErreurAxe("Le point de %s est à %.0f m de la route (tolérance %.0f m)." % (nom, e, tolerance))
    s0, s1 = sa + decalage_a, sb + decalage_b
    if s1 <= s0:
        raise ErreurAxe("Le point de fin est avant le point de début le long de la route.")
    # abscisse ou marge au-delà du tronçon voisin : on continue de suivre la route tant qu'elle existe
    for _ in range(50):
        total = longueur(ligne)
        if s1 + marge <= total:
            break
        plus = _ajouter_voisin(graphe, ligne, _cle(ligne[-1]), au_debut=False)
        if len(plus) == len(ligne):
            break
        ligne = plus
    for _ in range(50):
        if s0 - marge >= 0:
            break
        plus = _ajouter_voisin(graphe, ligne, _cle(ligne[0]), au_debut=True)
        if len(plus) == len(ligne):
            break
        ajout = longueur(plus) - longueur(ligne)
        ligne, s0, s1 = plus, s0 + ajout, s1 + ajout
    total = longueur(ligne)
    res = morceau(ligne, s0 - marge, s1 + marge)
    manque_avant, manque_apres = max(0.0, marge - s0), max(0.0, s1 + marge - total)
    return prolonger(res, manque_avant, manque_apres), {"ecart_a": ea, "ecart_b": eb}


def _ajouter_voisin(graphe, ligne, noeud, au_debut):
    """Ajoute à l'extrémité le tronçon voisin le plus dans l'alignement (pour couvrir un point au-delà du nœud)."""
    if len(ligne) < 2:
        return ligne
    bout, avant = (ligne[0], ligne[1]) if au_debut else (ligne[-1], ligne[-2])
    direction = (bout[0] - avant[0], bout[1] - avant[1])
    meilleur, score = None, -2.0
    for v, i in graphe.voisins.get(noeud, []):
        n1, _n2, geom, _l = graphe.aretes[i]
        g = geom if n1 == noeud else list(reversed(geom))
        vec = (g[1][0] - g[0][0], g[1][1] - g[0][1])
        nd, nv = math.hypot(*direction), math.hypot(*vec)
        if nd == 0 or nv == 0:
            continue
        cos = (direction[0] * vec[0] + direction[1] * vec[1]) / (nd * nv)
        if cos > score and math.dist(g[-1], avant) > 1e-6:
            meilleur, score = g, cos
    if meilleur is None or score < 0:
        return ligne
    if au_debut:
        return list(reversed(meilleur))[:-1] + ligne
    return ligne + meilleur[1:]


def points_extraction(p, lignes):
    """Points de début et de fin de l'extraction (Lambert 93) avec leur libellé : [(x, y, texte)].

    Modes PR et clics : la ligne porte la marge à chaque bout, les points sont à « marge » mètres des extrémités
    (c'est-à-dire aux PR + abscisses ou aux projetés des clics). Autres modes : extrémités de l'axe s'il est d'un
    seul tenant.
    """
    if len(lignes) != 1 or len(lignes[0]) < 2:
        return []
    ligne = lignes[0]
    total = longueur(ligne)
    if p.mode in ("pr", "clics"):
        m = min(p.marge_extremites, total / 2)
        a, b = point_a(ligne, m), point_a(ligne, total - m)
    else:
        a, b = ligne[0], ligne[-1]
    if p.mode == "pr":
        textes = ("DEBUT %s PR %s+%g" % (p.section_debut, p.pr_debut, p.abscisse_debut),
                  "FIN %s PR %s+%g" % (p.section_fin, p.pr_fin, p.abscisse_fin))
    elif p.mode == "clics":
        textes = ("DEBUT (clic)", "FIN (clic)")
    elif p.mode == "communes":
        textes = ("DEBUT commune %s" % p.commune_debut, "FIN commune %s" % p.commune_fin)
    else:
        textes = ("DEBUT", "FIN")
    return [(a[0], a[1], textes[0]), (b[0], b[1], textes[1])]


# ----------------------------------------------------------------------------------------------- choix de l'axe
def coords_geojson(geom):
    """Lignes [(x, y)] d'une géométrie GeoJSON LineString / MultiLineString."""
    if not geom:
        return []
    if geom["type"] == "LineString":
        return [[tuple(c[:2]) for c in geom["coordinates"]]]
    if geom["type"] == "MultiLineString":
        return [[tuple(c[:2]) for c in partie] for partie in geom["coordinates"]]
    return []


def construire_axe(p, gp, entrees, alertes):
    """Polylignes de l'axe en Lambert 93 selon le mode de délimitation de ``p`` (``parametres.Parametres``).

    ``gp`` : ``geoplateforme.Geoplateforme`` ; ``entrees`` : {"clics": [(x, y)…], "axe": [lignes]} en Lambert 93
    (préparées dans QGIS par ``moteur.preparer_entrees``, ou par le programme de téléchargement). Les mises en
    garde sont ajoutées à ``alertes``. Partagé par l'extension QGIS et le programme de téléchargement.
    """
    if p.mode == "axe":
        lignes = entrees["axe"]
        if len(lignes) > 1 and p.largeur_gauche != p.largeur_droite:
            g = Graphe(lignes)
            lignes = [g.chemin_principal()]
            alertes.append("Axe en plusieurs morceaux : chemin principal retenu pour les largeurs gauche/droite.")
        return lignes

    tron = gp.troncons(p.route, p.gestionnaire)
    if not tron:
        raise ErreurAxe("Aucun tronçon en service trouvé pour %s (%s) dans la BD TOPO." % (p.route, p.gestionnaire))
    lignes_tron = [l for t in tron for l in coords_geojson(t["geom"])]
    graphe = Graphe(lignes_tron)
    comps = graphe.composantes()
    if len(comps) > 1 and p.mode == "entiere":
        alertes.append("La route est en %d morceaux non reliés dans la BD TOPO : tous sont couverts par le "
                       "corridor (sauf largeurs gauche/droite : morceau principal seul)." % len(comps))

    if p.mode == "entiere":
        if p.largeur_gauche != p.largeur_droite:
            return [graphe.chemin_principal(comps[0])]
        return lignes_tron

    if p.mode == "communes":
        def noeuds(code):
            res = set()
            for t in tron:
                if code in (t["props"].get("insee_commune_gauche"), t["props"].get("insee_commune_droite")):
                    for l in coords_geojson(t["geom"]):
                        res |= {_cle(l[0]), _cle(l[-1])}
            return [n for n in res if n in graphe.coord]
        debut, fin = noeuds(p.commune_debut), noeuds(p.commune_fin)
        if not debut or not fin:
            raise ErreurAxe("La route ne traverse pas l’une des communes choisies.")
        a = graphe.plus_loin(debut, fin)
        b = graphe.plus_loin(fin, [a])
        return [graphe.chemin(a, b)]

    if p.mode == "pr":
        prs = gp.points_de_repere(p.route, p.gestionnaire)

        def trouver(section, libelle):
            for e in prs:
                pr = e["props"]
                nom = str(pr.get("libelle") or pr.get("numero") or "")   # même repli que geoplateforme.sections_pr
                if pr.get("identifiant_de_section") == section and nom == str(libelle) \
                        and pr.get("type_de_pr") in ("PR", "PR0", "PRF") and e["geom"]:
                    if pr.get("statut") == "Calculé":
                        alertes.append("PR %s de %s : position calculée (non confirmée par le Département)." % (libelle, section))
                    return pr, tuple(e["geom"]["coordinates"][:2])
            raise ErreurAxe("PR %s introuvable dans la section %s." % (libelle, section))
        pr_a, pa = trouver(p.section_debut, p.pr_debut)
        pr_b, pb = trouver(p.section_fin, p.pr_fin)
        da, db = p.abscisse_debut, p.abscisse_fin
        if (cle_section(p.section_fin), pr_b.get("ordre") or 0) < (cle_section(p.section_debut), pr_a.get("ordre") or 0):
            pa, pb, da, db = pb, pa, db, da
            alertes.append("PR de fin avant le PR de début dans le sens de la route : inversés.")
        ligne, infos = troncon_entre_points(graphe, pa, pb, p.marge_extremites, da, db, TOLERANCE_POINT)
        for nom, e in (("début", infos["ecart_a"]), ("fin", infos["ecart_b"])):
            if e > TOLERANCE_PR:
                alertes.append("PR de %s à %.0f m de l’axe BD TOPO (seuil %.0f m) : vérifie la coupe." % (nom, e, TOLERANCE_PR))
        return [ligne]

    if p.mode == "clics":
        pa, pb = entrees["clics"]
        ligne, _ = troncon_entre_points(graphe, pa, pb, p.marge_extremites, 0, 0, TOLERANCE_POINT)
        return [ligne]

    raise ErreurAxe("Mode de délimitation inconnu : %s" % p.mode)
