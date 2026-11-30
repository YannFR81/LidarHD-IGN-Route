"""Logique du programme de téléchargement, sans interface (testable) : listes, recherche des dalles, suivi.

La fenêtre (page web, voir serveur.py) appelle ces méthodes ; tout est en Lambert 93 en interne, converti en
latitude / longitude seulement pour la carte.
"""

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from lidarhd_ign_route.axe import ErreurAxe, construire_axe, coords_geojson, points_extraction
from lidarhd_ign_route.dalles import blocs, dalles_locales, dalles_proches, emprise_dalle
from lidarhd_ign_route.departements import DEPARTEMENTS, EMPRISES
from lidarhd_ign_route.geoplateforme import ErreurGeoplateforme, Geoplateforme, libelle_pr
from lidarhd_ign_route.parametres import Parametres
from lidarhd_ign_route import kml, troncon as T

from . import telechargement as TL
from lidarhd_ign_route.lambert import depuis_lambert93, ligne_vers_gps, vers_lambert93

LARGEUR_DEFAUT = 300.0     # m de chaque côté de l'axe (décision YannFR81 du 2026-11-29)
MARGE_DEFAUT = 50.0
OCTETS_PAR_POINT = 6.5     # dalles COPC du Tarn : 5,9 à 6,9 octets par point (25 dalles mesurées le 2026-11-29)
REGLAGES = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "LidarHD-IGN-Route",
                        "telechargeur.json")


class ErreurApplication(Exception):
    pass


def bloc_ign(url):
    """Bloc de diffusion IGN d'une dalle : dossier parent dans son URL (ex. « …_LAMB93_JP_2025-04-09 »)."""
    chemin = url.split("?", 1)[0].rstrip("/")
    return chemin.rsplit("/", 2)[-2] if chemin.count("/") >= 2 else ""


def taille_lisible(octets):
    if octets is None:
        return "taille inconnue"
    for unite, n in (("Go", 1 << 30), ("Mo", 1 << 20), ("ko", 1 << 10)):
        if octets >= n:
            return ("%.1f %s" % (octets / n, unite)).replace(".", ",")
    return "%d octets" % octets


class Application:
    def __init__(self, gp=None, chemin_reglages=REGLAGES, ouvrir=None):
        self.gp = gp or Geoplateforme()
        self.chemin_reglages = chemin_reglages
        self.ouvrir = ouvrir          # urlopen de remplacement (tests)
        self.recherche = None         # dernier résultat de chercher()
        self.tache = None             # Telechargement en cours
        self.fil = None
        self.suivi = {}               # nom → {etat, recus, total}
        self.debut = None
        self.fin = None
        self.troncon_ecrit = None
        self._mesures = []            # (instant, octets reçus) des 10 dernières secondes, pour le débit
        self._verrou = threading.Lock()

    # --- réglages -------------------------------------------------------------------------------
    def reglages(self):
        try:
            with open(self.chemin_reglages, encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            r = {}
        r.setdefault("departement", "Tarn")
        r.setdefault("dossier", r"D:\LidarHD" if os.path.isdir("D:\\") else "")
        r.setdefault("largeur", LARGEUR_DEFAUT)
        return r

    def enregistrer_reglages(self, **valeurs):
        r = self.reglages()
        r.update({k: v for k, v in valeurs.items() if v is not None})
        try:
            os.makedirs(os.path.dirname(self.chemin_reglages), exist_ok=True)
            with open(self.chemin_reglages, "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    # --- listes ---------------------------------------------------------------------------------
    def departements(self):
        """Départements avec leur emprise [[lat min, lon min], [lat max, lon max]] pour cadrer la carte."""
        res = []
        for c, n in DEPARTEMENTS:
            e = EMPRISES.get(c)
            res.append({"code": c, "nom": n, "emprise": [[e[1], e[0]], [e[3], e[2]]] if e else None})
        return res

    def routes(self, departement):
        return [r["numero"] for r in self.gp.routes(departement)]

    def details(self, departement, route):
        """Communes traversées et PR par section, pour les listes de la fenêtre."""
        communes = [{"code": c, "nom": n} for c, n in self.gp.communes_traversees(route, departement)]
        sections = []
        for sec, prs in self.gp.sections_pr(route, departement).items():
            sections.append({"section": sec, "pr": [
                {"libelle": pr["libelle"], "texte": libelle_pr(pr)} for pr in prs if pr["type"] in ("PR", "PR0", "PRF")]})
        return {"communes": communes, "sections": sections}

    def trace(self, departement, route):
        """Tracé de toute la route en latitude / longitude, pour cadrer la carte."""
        tron = self.gp.troncons(route, departement)
        if not tron:
            raise ErreurApplication("Aucun tronçon en service pour %s (%s)." % (route, departement))
        return [ligne_vers_gps(l) for t in tron for l in coords_geojson(t["geom"])]

    # --- recherche ------------------------------------------------------------------------------
    def parametres(self, choix):
        """Parametres (module de l'extension) depuis les choix de la fenêtre."""
        largeur = float(choix.get("largeur") or LARGEUR_DEFAUT)
        mode = choix.get("mode") or "entiere"
        clics = []
        if mode == "clics":
            pts = choix.get("clics") or []
            if len(pts) != 2:
                raise ErreurApplication("Clique deux points sur la carte (début et fin).")
            clics = [tuple(round(v, 2) for v in vers_lambert93(lon, lat)) for lat, lon in pts]
        p = Parametres(
            gestionnaire=choix.get("departement") or "", route=choix.get("route") or "", mode=mode,
            commune_debut=choix.get("commune_debut") or "", commune_fin=choix.get("commune_fin") or "",
            section_debut=choix.get("section_debut") or "", pr_debut=str(choix.get("pr_debut") or ""),
            abscisse_debut=float(choix.get("abscisse_debut") or 0),
            section_fin=choix.get("section_fin") or "", pr_fin=str(choix.get("pr_fin") or ""),
            abscisse_fin=float(choix.get("abscisse_fin") or 0),
            points_clics=clics, scr_clics="EPSG:2154" if clics else "",
            largeur_gauche=largeur, largeur_droite=largeur,
            marge_extremites=float(choix.get("marge", MARGE_DEFAUT)),
        )
        if not p.route or not p.gestionnaire:
            raise ErreurApplication("Choisis un département et une route.")
        if mode == "pr" and not (p.section_debut and p.pr_debut and p.section_fin and p.pr_fin):
            raise ErreurApplication("Choisis la section et le PR de début et de fin.")
        if mode == "communes" and not (p.commune_debut and p.commune_fin):
            raise ErreurApplication("Choisis la commune de début et la commune de fin.")
        if not 5 <= largeur <= 1000:
            raise ErreurApplication("Largeur hors limites (5 à 1 000 m).")
        return p

    def chercher(self, choix):
        """Axe, dalles à moins de « largeur » de l'axe, état local et taille à télécharger."""
        if self.en_cours():
            raise ErreurApplication("Un téléchargement est en cours : arrête-le avant une nouvelle recherche.")
        dossier = (choix.get("dossier") or "").strip()
        if not dossier:
            raise ErreurApplication("Choisis le dossier des dalles (ex. D:\\LidarHD).")
        p = self.parametres(choix)
        alertes = []
        lignes = construire_axe(p, self.gp, {"clics": p.points_clics, "axe": []}, alertes)
        largeur = p.largeur_gauche
        noms = dalles_proches(lignes, largeur)
        meta = self._metadonnees(noms)
        res = self._resultat(noms, meta, dossier, alertes)
        res["axe"] = [ligne_vers_gps(l) for l in lignes]
        res["points"] = self._points(p, lignes)
        res["titre"] = self._titre(p, choix)
        self.recherche = dict(res, parametres=p, largeur=largeur, dossier=dossier,
                              libelles=choix.get("libelles") or {}, lignes_l93=lignes,
                              points_l93=points_extraction(p, lignes))
        self.enregistrer_reglages(departement=p.gestionnaire, dossier=dossier, largeur=largeur)
        res["nom_troncon"] = T.nom_troncon(p)
        return res

    def chercher_liens(self, chemin, dossier):
        """Même chose depuis un fichier de liens (cartes.gouv.fr ou extension) : pas d'axe, pas de tronçon."""
        if self.en_cours():
            raise ErreurApplication("Un téléchargement est en cours.")
        if not dossier:
            raise ErreurApplication("Choisis le dossier des dalles (ex. D:\\LidarHD).")
        try:
            urls, ecartes = TL.lire_liens(chemin)
        except OSError as e:
            raise ErreurApplication("Fichier de liens illisible : %s" % e) from e
        meta, alertes = {}, []
        for url in urls:
            n = TL.nom_fichier(url).split("_")
            meta["%s-%s" % (n[2], n[3])] = {"coordonnees_nw": "%s-%s" % (n[2], n[3]), "url_npl": url}
        if ecartes:
            alertes.append("%d lien(s) autres que des dalles nuage écartés (MNT, MNS…)." % len(ecartes))
        if not urls:
            raise ErreurApplication("Aucun lien de dalle nuage LiDAR HD dans ce fichier.")
        res = self._resultat(set(meta), meta, dossier, alertes)
        res["axe"], res["points"] = [], []
        res["titre"] = os.path.basename(chemin)
        self.recherche = dict(res, parametres=None, largeur=None, dossier=dossier, libelles={}, lignes_l93=[],
                              points_l93=[])
        res["nom_troncon"] = ""
        return res

    def exporter_kml(self, nom=None):
        """KML (Google Earth) de la dernière recherche : axe, points de début et de fin, dalles colorées selon
        leur état. Écrit dans <dossier des dalles>\\troncons\\ ; renvoie le chemin."""
        r = self.recherche
        if r is None:
            raise ErreurApplication("Cherche d’abord les dalles.")
        p = r.get("parametres")
        base = (nom or "").strip() or (T.nom_troncon(p) if p is not None else os.path.splitext(r["titre"])[0])
        base = "".join(c if c.isalnum() or c in "+-_. " else "_" for c in base)
        if base.lower().endswith(".json"):
            base = base[:-5]
        base = base.strip(". ") or "troncon"            # « .json », « .. » : nom par défaut (anti #152)
        if not base.lower().endswith(".kml"):
            base += ".kml"
        description = "%s — largeur %s — IGN – LiDAR HD, BD TOPO (Licence Ouverte Etalab 2.0)" % (
            r["titre"], ("%g m de chaque côté" % r["largeur"]) if r.get("largeur") else "fichier de liens")
        return kml.ecrire(os.path.join(r["dossier"], T.DOSSIER, base), r["titre"], r.get("lignes_l93") or [],
                          r.get("points_l93") or [], dalles=[(d["nom"], d["etat"]) for d in r["dalles"]],
                          description=description)

    def _metadonnees(self, noms):
        meta = {}
        for bbox, membres in blocs(noms):
            for d in self.gp.dalles(bbox):
                if d.get("coordonnees_nw") in membres:
                    meta[d["coordonnees_nw"]] = d
        return meta

    def _resultat(self, noms, meta, dossier, alertes):
        dalles, a_faire = [], []
        locales = dalles_locales(dossier)        # un seul parcours du dossier (sous-dossiers compris)
        for nom in sorted(noms):
            d = meta.get(nom)
            x0, y0, x1, y1 = emprise_dalle(nom)
            coins = [ligne_vers_gps([c])[0] for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
            local = locales.get(nom)
            if local:
                etat = TL.PRESENTE
            elif d and d.get("url_npl"):
                etat = TL.A_FAIRE
                a_faire.append(d["url_npl"])
            else:
                etat = "non publiée"
            dalles.append({"nom": nom, "etat": etat, "coins": coins, "url": (d or {}).get("url_npl", ""),
                           "fichier": TL.nom_fichier(d["url_npl"]) if d and d.get("url_npl") else "",
                           "local": local or ""})
        # taille estimée par le nombre de points (métadonnées IGN) : demander la taille de chaque dalle au
        # serveur IGN prenait 90 s pour la D84 entière (réponses 429) ; sinon (fichier de liens) requête HEAD
        par_url = {d["url_npl"]: d for d in meta.values() if d.get("url_npl")}
        points = {}
        for url in a_faire:
            n = par_url.get(url, {}).get("nombre_points")
            if isinstance(n, (int, float)) and n > 0:
                points[url] = n
        ratios = self._octets_par_point(points)
        tailles = {url: int(n * ratios[url]) for url, n in points.items()}
        sans_points = [u for u in a_faire if u not in points]
        tailles.update(self._tailles(sans_points))
        total = sum(t for t in tailles.values() if t) if tailles else 0
        inconnues = sum(1 for t in tailles.values() if t is None)
        if inconnues:
            alertes.append("Taille inconnue pour %d dalle(s) (serveur IGN muet)." % inconnues)
        non_publiees = sum(1 for d in dalles if d["etat"] == "non publiée")
        if non_publiees:
            alertes.append("%d dalle(s) pas encore publiée(s) par l’IGN : le LiDAR HD n’y est pas disponible."
                           % non_publiees)
        place = None
        try:
            place = TL.place_libre(dossier)
        except OSError as e:
            alertes.append("Dossier %s inaccessible : %s" % (dossier, e))
        if place is not None and total * 1.15 > place:      # marge pour l'estimation
            alertes.append("Place insuffisante sur le disque : %s à télécharger, %s libres."
                           % (taille_lisible(total), taille_lisible(place)))
        for d in dalles:
            if d["url"] in tailles:
                d["taille"] = tailles[d["url"]]
        bilan = {"total": len(dalles), "presentes": sum(1 for d in dalles if d["etat"] == TL.PRESENTE),
                 "a_telecharger": len(a_faire), "non_publiees": non_publiees, "octets": total,
                 "taille": taille_lisible(total), "place_libre": taille_lisible(place) if place is not None else ""}
        return {"dalles": dalles, "bilan": bilan, "alertes": alertes, "urls": a_faire}

    def _octets_par_point(self, points, par_bloc=2, maximum=10):
        """Octets par point de chaque dalle {url: rapport}, calés bloc IGN par bloc.

        Le rapport varie d'un bloc à l'autre (JP ≈ 6,6 ; JQ ≈ 5, mesuré le 2026-11-29) : pour chaque bloc
        (dossier de l'URL, ex. « NUALHD_1-0__LAZ_LAMB93_JP_2025-04-09 »), la taille réelle de ``par_bloc``
        dalles est demandée au serveur, une à la fois (au plus ``maximum`` requêtes en tout). Bloc non mesuré :
        rapport moyen des blocs mesurés, sinon 6,5.
        """
        if not points:
            return {}
        blocs_ = {}
        for url in sorted(points):
            blocs_.setdefault(bloc_ign(url), []).append(url)
        kw = {"ouvrir": self.ouvrir} if self.ouvrir else {}
        mesures, restant = {}, maximum          # bloc → (octets, points)
        for bloc, urls in sorted(blocs_.items(), key=lambda kv: -len(kv[1])):    # gros blocs d'abord
            pas = max(1, len(urls) // par_bloc)
            for url in urls[::pas][:par_bloc]:
                if restant <= 0:
                    break
                restant -= 1
                try:
                    t = TL.taille_distante(url, timeout=20, **kw)
                except Exception:
                    t = None
                if t:
                    o, n = mesures.get(bloc, (0, 0))
                    mesures[bloc] = (o + t, n + points[url])
        tot_o = sum(o for o, _n in mesures.values())
        tot_n = sum(n for _o, n in mesures.values())
        defaut = tot_o / tot_n if tot_n else OCTETS_PAR_POINT
        ratio_bloc = {b: o / n for b, (o, n) in mesures.items() if n}
        return {url: ratio_bloc.get(bloc_ign(url), defaut) for url in points}

    def _tailles(self, urls):
        if not urls:
            return {}
        kw = {"ouvrir": self.ouvrir} if self.ouvrir else {}

        def une(url):
            try:
                return url, TL.taille_distante(url, **kw)
            except Exception:
                return url, None
        # 2 requêtes à la fois seulement : le serveur IGN répond vite 429 « trop de requêtes »
        with ThreadPoolExecutor(max_workers=2) as pool:
            return dict(pool.map(une, urls))

    @staticmethod
    def _points(p, lignes):
        res = []
        for x, y, texte in points_extraction(p, lignes):
            lon, lat = depuis_lambert93(x, y)
            res.append({"lat": lat, "lon": lon, "texte": texte})
        return res

    @staticmethod
    def _titre(p, choix):
        lib = choix.get("libelles") or {}
        if p.mode == "pr":
            return "%s : %s PR %s+%g → %s PR %s+%g" % (p.route, p.section_debut, p.pr_debut, p.abscisse_debut,
                                                     p.section_fin, p.pr_fin, p.abscisse_fin)
        if p.mode == "communes":
            return "%s : %s → %s" % (p.route, lib.get("commune_debut", p.commune_debut),
                                     lib.get("commune_fin", p.commune_fin))
        if p.mode == "clics":
            return "%s : entre deux points cliqués" % p.route
        return "%s : route entière" % p.route

    # --- téléchargement -------------------------------------------------------------------------
    def en_cours(self):
        return self.fil is not None and self.fil.is_alive()

    def telecharger(self, nom_troncon=None, seulement=None):
        """Lance le téléchargement des dalles de la dernière recherche (en tâche de fond)."""
        if self.recherche is None:
            raise ErreurApplication("Cherche d’abord les dalles.")
        if self.en_cours():
            raise ErreurApplication("Téléchargement déjà en cours.")
        r = self.recherche
        urls = [u for u in r["urls"] if seulement is None or TL.nom_fichier(u) in seulement]
        self.suivi = {TL.nom_fichier(u): {"etat": TL.A_FAIRE, "recus": 0, "total": None} for u in urls}
        self.debut, self.fin, self.troncon_ecrit = time.time(), None, None
        with self._verrou:
            self._mesures = []

        def rappel(nom, etat, recus, total):
            with self._verrou:
                self.suivi[nom] = {"etat": etat, "recus": recus, "total": total}

        kw = {"ouvrir": self.ouvrir} if self.ouvrir else {}
        self.tache = TL.Telechargement(urls, r["dossier"], rappel=rappel, **kw)

        def travail():
            try:
                self.tache.lancer()
            finally:
                self.fin = time.time()
                self._apres(nom_troncon)
        self.fil = threading.Thread(target=travail, daemon=True)
        self.fil.start()

    def _apres(self, nom_troncon):
        """Fin du téléchargement : met à jour l'état des dalles et écrit le fichier de tronçon."""
        r = self.recherche
        for d in r["dalles"]:
            s = self.suivi.get(d["fichier"])
            if s and s["etat"] == TL.OK:
                d["etat"] = TL.PRESENTE
                d["local"] = os.path.join(r["dossier"], d["fichier"])
        r["urls"] = [d["url"] for d in r["dalles"] if d["etat"] == TL.A_FAIRE]
        if r.get("parametres") is not None:
            nom = (nom_troncon or "").strip() or T.nom_troncon(r["parametres"])
            if not nom.lower().endswith(".json"):
                nom += ".json"
            nom = "".join(c if c.isalnum() or c in "+-_. " else "_" for c in nom)
            chemin = os.path.join(r["dossier"], T.DOSSIER, nom)
            try:
                T.ecrire(chemin, T.contenu(r["parametres"], r["largeur"],
                                           [d["nom"] for d in r["dalles"] if d["etat"] != "non publiée"],
                                           r["dossier"], r.get("libelles")))
                self.troncon_ecrit = chemin
            except (OSError, T.ErreurTroncon) as e:
                self.troncon_ecrit = "ERREUR : %s" % e

    def arreter(self):
        if self.tache is not None:
            self.tache.arreter()

    def etat(self):
        """Progression pour la fenêtre."""
        with self._verrou:
            suivi = {n: dict(s) for n, s in self.suivi.items()}
        recus = sum(s["recus"] or 0 for s in suivi.values())
        # attendu : seulement les dalles de CE téléchargement (« Relancer les échecs » n'en reprend qu'une
        # partie, relecture Antigravity #136) ; taille annoncée par le serveur, sinon taille estimée
        estimees = {d["fichier"]: d.get("taille") for d in (self.recherche or {}).get("dalles", []) if d.get("fichier")}
        attendu = sum(s["total"] or estimees.get(n) or 0 for n, s in suivi.items())
        maintenant = time.time()
        with self._verrou:
            mes = self._mesures
            mes.append((maintenant, recus))
            while mes and maintenant - mes[0][0] > 10:
                mes.pop(0)
            debit = (mes[-1][1] - mes[0][1]) / (mes[-1][0] - mes[0][0]) if len(mes) > 1 and mes[-1][0] > mes[0][0] else 0
        compte = {}
        for s in suivi.values():
            compte[s["etat"]] = compte.get(s["etat"], 0) + 1
        reste = max(attendu - recus, 0)
        return {
            "en_cours": self.en_cours(),
            "dalles": suivi,
            "compte": compte,
            "recus": recus, "attendu": attendu,
            "texte_recus": taille_lisible(recus), "texte_attendu": taille_lisible(attendu),
            "debit": debit, "texte_debit": taille_lisible(debit) + "/s" if debit else "",
            "restant_s": int(reste / debit) if debit > 0 else None,
            "duree_s": int((self.fin or maintenant) - self.debut) if self.debut else 0,
            "erreurs": self.tache.erreurs_copie() if self.tache else {},
            "troncon": self.troncon_ecrit,
        }


__all__ = ["Application", "ErreurApplication", "ErreurAxe", "ErreurGeoplateforme", "taille_lisible"]
