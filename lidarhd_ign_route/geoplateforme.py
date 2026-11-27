"""Accès aux services WFS de la Géoplateforme IGN (BD TOPO, ADMIN EXPRESS, métadonnées LiDAR HD).

Module sans dépendance à QGIS : le téléchargement est délégué à une fonction ``fetch(url) -> bytes``
fournie par l'appelant (``fetch_urllib`` par défaut ; l'extension passe une fonction qui utilise le
réseau de QGIS, pour respecter son proxy).

Couches et champs vérifiés sur le WFS le 2026-11-27 (voir CAHIER_DES_CHARGES.md §2).
"""

import json
import re
import urllib.parse
import urllib.request

WFS_URL = "https://data.geopf.fr/wfs/ows"

ROUTES = "BDTOPO_V3:route_numerotee_ou_nommee"
TRONCONS = "BDTOPO_V3:troncon_de_route"
PR = "BDTOPO_V3:point_de_repere"
COMMUNES = "ADMINEXPRESS-COG.LATEST:commune"
DALLES = "IGNF_LIDAR-HD_METADONNEE:metadata"

PAGE = 1000  # objets par requête (le serveur pagine)
TYPES_PR = {"PR0": "PR 0", "PR": "PR", "PRF": "PR de fin", "DS": "début de section", "FS": "fin de section"}


class ErreurGeoplateforme(Exception):
    """Réponse inattendue du WFS (erreur serveur, réseau, JSON illisible)."""


def fetch_urllib(url, timeout=60):
    """Téléchargement simple, hors QGIS (tests, ligne de commande)."""
    req = urllib.request.Request(url, headers={"User-Agent": "lidarhd-ign-route"})
    with urllib.request.urlopen(req, timeout=timeout) as rep:
        return rep.read()


def cql_texte(valeur):
    """Littéral texte CQL : apostrophes doublées (« Côtes-d'Armor » → 'Côtes-d''Armor')."""
    return "'" + str(valeur).replace("'", "''") + "'"


def url_getfeature(typename, cql=None, proprietes=None, count=PAGE, start=0, srs=None, bbox=None):
    params = {
        "SERVICE": "WFS",
        "VERSION": "2.0.0",
        "REQUEST": "GetFeature",
        "TYPENAMES": typename,
        "OUTPUTFORMAT": "application/json",
        "COUNT": str(count),
        "STARTINDEX": str(start),
    }
    if cql:
        params["CQL_FILTER"] = cql
    if proprietes:
        params["PROPERTYNAME"] = ",".join(proprietes)
    if srs:
        params["SRSNAME"] = srs
    if bbox:  # (xmin, ymin, xmax, ymax) dans srs ; exclusif de CQL_FILTER côté serveur
        params["BBOX"] = "%f,%f,%f,%f,%s" % (tuple(bbox) + ("urn:ogc:def:crs:" + (srs or "EPSG:2154").replace(":", "::"),))
    return WFS_URL + "?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)


def cle_route(numero):
    """Tri naturel des numéros : D1 < D2 < D10 < D84 < D84A < D112."""
    m = re.match(r"^([A-Za-z]*)(\d*)(.*)$", numero or "")
    prefixe, chiffres, suite = m.groups()
    return (prefixe, int(chiffres) if chiffres else -1, suite)


class Geoplateforme:
    def __init__(self, fetch=fetch_urllib):
        self.fetch = fetch
        self._cache = {}

    # --- bas niveau -------------------------------------------------------------------------
    def _page(self, url):
        try:
            brut = self.fetch(url)
        except Exception as e:  # réseau, délai dépassé…
            raise ErreurGeoplateforme("Géoplateforme injoignable : %s" % e) from e
        try:
            return json.loads(brut)
        except ValueError as e:
            debut = brut[:200].decode("utf-8", "replace") if isinstance(brut, bytes) else str(brut)[:200]
            raise ErreurGeoplateforme("Réponse WFS illisible : %s" % debut) from e

    def objets(self, typename, cql=None, proprietes=None):
        """Tous les objets d'une requête, page par page (propriétés seules)."""
        return [e["props"] for e in self.entites(typename, cql, proprietes, srs=None)]

    def entites(self, typename, cql=None, proprietes=None, srs="EPSG:2154", bbox=None):
        """Tous les objets, avec leur géométrie GeoJSON : [{'props': {...}, 'geom': {...} | None}]."""
        cle = (typename, cql, tuple(proprietes or ()), srs, tuple(bbox) if bbox else None)
        if cle in self._cache:
            return self._cache[cle]
        tout, start = [], 0
        while True:
            d = self._page(url_getfeature(typename, cql, proprietes, PAGE, start, srs, bbox))
            feats = d.get("features") or []
            tout.extend({"props": f.get("properties") or {}, "geom": f.get("geometry")} for f in feats)
            total = d.get("numberMatched")
            start += len(feats)
            if not feats or len(feats) < PAGE or (isinstance(total, int) and start >= total):
                break
        self._cache[cle] = tout
        return tout

    # --- données du moteur (géométries en Lambert 93) ------------------------------------------
    def troncons(self, numero, gestionnaire):
        """Tronçons en service de la route : [{'props', 'geom'}] (LineString, Lambert 93)."""
        cql = "cpx_numero=%s AND cpx_gestionnaire=%s AND etat_de_l_objet=%s" % (
            cql_texte(numero), cql_texte(gestionnaire), cql_texte("En service"))
        return self.entites(TRONCONS, cql, ["geometrie", "insee_commune_gauche", "insee_commune_droite",
                                             "nature", "fictif", "precision_planimetrique"])

    def points_de_repere(self, numero, gestionnaire):
        cql = "route=%s AND gestionnaire=%s" % (cql_texte(numero), cql_texte(gestionnaire))
        return self.entites(PR, cql, ["geometrie", "identifiant_de_section", "libelle", "numero", "ordre", "abscisse",
                                       "type_de_pr", "statut", "sources", "date_de_confirmation"])

    def dalles(self, bbox):
        """Métadonnées des dalles LiDAR HD dont l'emprise touche la boîte (Lambert 93)."""
        champs = ["coordonnees_nw", "url_npl", "url_mnt", "nombre_points", "procede_classement",
                  "date_debut_acquisition", "date_fin_acquisition", "date_edition", "code_mission"]
        return [e["props"] for e in self.entites(DALLES, None, champs, "EPSG:2154", bbox)]

    # --- listes de la fenêtre ---------------------------------------------------------------
    def routes(self, gestionnaire, classement="Départementale"):
        """Routes d'un gestionnaire : [{'numero': 'D84', 'cleabs': 'ROUTNOMM…'}], triées."""
        cql = "gestionnaire=%s" % cql_texte(gestionnaire)
        if classement:
            cql += " AND type_de_route=%s" % cql_texte(classement)
        props = self.objets(ROUTES, cql, ["numero", "cleabs"])
        routes = [{"numero": p["numero"], "cleabs": p["cleabs"]} for p in props if p.get("numero")]
        return sorted(routes, key=lambda r: cle_route(r["numero"]))

    def communes_traversees(self, numero, gestionnaire):
        """Communes touchées par la route : [(code_insee, nom)], triées par nom.

        L'ordre le long de l'axe demande la géométrie : il sera calculé par le moteur.
        """
        cql = "cpx_numero=%s AND cpx_gestionnaire=%s" % (cql_texte(numero), cql_texte(gestionnaire))
        tron = self.objets(TRONCONS, cql, ["insee_commune_gauche", "insee_commune_droite"])
        codes = sorted({c for t in tron for c in (t.get("insee_commune_gauche"), t.get("insee_commune_droite")) if c})
        noms = {}
        for i in range(0, len(codes), 50):
            lot = codes[i:i + 50]
            cql_c = "code_insee IN (%s)" % ",".join(cql_texte(c) for c in lot)
            for p in self.objets(COMMUNES, cql_c, ["code_insee", "nom_officiel"]):
                noms[p["code_insee"]] = p["nom_officiel"]
        return sorted(((c, noms.get(c, c)) for c in codes), key=lambda cn: cn[1])

    def sections_pr(self, numero, gestionnaire):
        """PR de la route, par section : {'81-D84-U-1': [pr, …]} triés par ordre.

        Chaque pr : {'libelle', 'ordre', 'abscisse', 'type', 'statut', 'cote'}.
        """
        cql = "route=%s AND gestionnaire=%s" % (cql_texte(numero), cql_texte(gestionnaire))
        champs = ["identifiant_de_section", "libelle", "numero", "ordre", "abscisse", "type_de_pr", "statut", "cote"]
        sections = {}  # libellé : « libelle », à défaut « numero » (même repli dans moteur.construire_axe)
        for p in self.objets(PR, cql, champs):
            sec = p.get("identifiant_de_section")
            if not sec:
                continue
            sections.setdefault(sec, []).append({
                "libelle": p.get("libelle") or p.get("numero") or "",
                "ordre": p.get("ordre"),
                "abscisse": p.get("abscisse"),
                "type": p.get("type_de_pr") or "",
                "statut": p.get("statut") or "",
                "cote": p.get("cote") or "",
            })
        for liste in sections.values():
            liste.sort(key=lambda pr: (pr["ordre"] if isinstance(pr["ordre"], int) else 10 ** 9))
        return dict(sorted(sections.items(), key=lambda kv: cle_section(kv[0])))


def cle_section(identifiant):
    """'81-D84-U-10' après '81-D84-U-9'."""
    parties = identifiant.split("-")
    return [int(x) if x.isdigit() else x for x in parties]


def libelle_pr(pr):
    """Texte d'un PR dans une liste : « PR 12 », « PR 0 », « PR 36 (fin) — calculé »."""
    t = pr.get("type", "")
    if t in ("DS", "FS"):
        texte = TYPES_PR[t]
    else:
        texte = "PR %s" % pr.get("libelle", "")
        if t == "PRF":
            texte += " (fin)"
    if pr.get("statut") == "Calculé":
        texte += " — calculé"
    return texte
