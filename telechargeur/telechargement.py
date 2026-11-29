"""Téléchargement des dalles nuage LiDAR HD (cahier des charges §11). Module sans QGIS, bibliothèque standard seule.

- dalles entières, une requête suivie par dalle, 4 à la fois au plus (règle de la Géoplateforme) ;
- fichier en cours nommé « .part », renommé seulement quand sa taille égale celle annoncée par le serveur ;
- reprise d'une dalle interrompue (en-tête Range ; le serveur IGN répond 206) ;
- arrêt à la demande : les « .part » restent, la prochaine fois le téléchargement reprend.
"""

import os
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SIMULTANES = 4
BLOC = 1 << 20            # 1 Mo lu à la fois
ESSAIS = 3                # tentatives par dalle (avec reprise)
ATTENTES_429 = 12         # « trop de requêtes » (429) : attentes successives avant d'abandonner
PAUSE_429 = 3.0           # s, si le serveur ne donne pas Retry-After
ENTETES = {"User-Agent": "LidarHD-IGN-Route-telechargeur/0.1"}

# états d'une dalle
PRESENTE, A_FAIRE, EN_COURS, OK, ECHEC, ARRETEE = "présente", "à télécharger", "en cours", "téléchargée", "échec", "arrêtée"


class Arret(Exception):
    pass


def nom_fichier(url):
    """Nom IGN de la dalle depuis son lien (dernier élément du chemin)."""
    return os.path.basename(urllib.parse.unquote(urllib.parse.urlparse(url).path))


def est_lien_nuage(url):
    """Vrai pour un lien de dalle nuage LiDAR HD (…_PTS_….laz) ; MNT, MNS, MNH… sont écartés."""
    nom = nom_fichier(url)
    return nom.startswith("LHD_FXX_") and "_PTS_" in nom and nom.lower().endswith(".laz")


def lire_liens(chemin):
    """(liens nuage, liens écartés) d'un fichier texte (une URL par ligne : cartes.gouv.fr ou extension QGIS)."""
    nuage, ecartes = [], []
    with open(chemin, encoding="utf-8-sig") as f:
        for ligne in f:
            url = ligne.strip()
            if not url or url.startswith("#"):
                continue
            (nuage if est_lien_nuage(url) else ecartes).append(url)
    return list(dict.fromkeys(nuage)), ecartes


def est_429(e):
    return isinstance(e, urllib.error.HTTPError) and e.code in (429, 503)


def attente_429(e, rang):
    """Secondes à attendre après un 429 / 503 : Retry-After du serveur, sinon de plus en plus long (≤ 30 s)."""
    valeur = (getattr(e, "headers", None) or {}).get("Retry-After", "")
    if str(valeur).strip().isdigit():
        return min(float(valeur), 60.0)
    return min(PAUSE_429 * (1 + rang), 30.0)


def taille_distante(url, ouvrir=urllib.request.urlopen, timeout=60, arret=None, pause_429=None):
    """Taille en octets annoncée par le serveur (requête HEAD), None si inconnue.

    Le serveur IGN limite le nombre de requêtes (429 « Too Many Requests », vérifié le 2026-11-29) : on attend
    et on réessaie.
    """
    req = urllib.request.Request(url, method="HEAD", headers=ENTETES)
    for rang in range(ATTENTES_429 + 1):
        try:
            with ouvrir(req, timeout=timeout) as r:
                n = r.headers.get("Content-Length")
            return int(n) if n and n.isdigit() else None
        except Exception as e:
            if not est_429(e) or rang == ATTENTES_429:
                raise
            delai = attente_429(e, rang) if pause_429 is None else pause_429
            if arret is not None:
                if arret.wait(delai):
                    return None
            else:
                time.sleep(delai)


def place_libre(dossier):
    os.makedirs(dossier, exist_ok=True)
    return shutil.disk_usage(dossier).free


class Telechargement:
    """Télécharge une liste de liens dans ``dossier``.

    ``rappel(nom, etat, recus, total)`` est appelé depuis les fils de téléchargement (à chaque Mo et à chaque
    changement d'état). ``ouvrir`` remplace ``urllib.request.urlopen`` dans les tests.
    """

    def __init__(self, urls, dossier, simultanes=SIMULTANES, rappel=None, ouvrir=urllib.request.urlopen,
                 timeout=120, essais=ESSAIS, pause=2.0, pause_429=None):
        self.urls = list(dict.fromkeys(urls))
        self.dossier = dossier
        self.simultanes = max(1, min(int(simultanes), SIMULTANES))
        self.rappel = rappel or (lambda *a: None)
        self.ouvrir = ouvrir
        self.timeout = timeout
        self.essais = essais
        self.pause = pause
        self.pause_429 = pause_429
        self._arret = threading.Event()
        self.etats = {}       # nom → état
        self.erreurs = {}     # nom → message ; écrit par les fils : passer par _erreur / erreurs_copie
        self._verrou = threading.Lock()

    def _erreur(self, nom, message=None):
        with self._verrou:
            if message is None:
                self.erreurs.pop(nom, None)
            else:
                self.erreurs[nom] = message

    def erreurs_copie(self):
        with self._verrou:
            return dict(self.erreurs)

    def arreter(self):
        self._arret.set()

    def chemin(self, url):
        return os.path.join(self.dossier, nom_fichier(url))

    def _signaler(self, nom, etat, recus=0, total=None):
        self.etats[nom] = etat
        try:
            self.rappel(nom, etat, recus, total)
        except Exception:
            pass

    def lancer(self):
        """Télécharge tout (bloquant) ; renvoie {état: [noms]}."""
        os.makedirs(self.dossier, exist_ok=True)
        a_faire = []
        for url in self.urls:
            nom = nom_fichier(url)
            if os.path.isfile(self.chemin(url)):
                self._signaler(nom, PRESENTE)
            else:
                self._signaler(nom, A_FAIRE)
                a_faire.append(url)
        with ThreadPoolExecutor(max_workers=self.simultanes) as pool:
            list(pool.map(self._une, a_faire))
        bilan = {}
        for nom, etat in self.etats.items():
            bilan.setdefault(etat, []).append(nom)
        return bilan

    def _une(self, url):
        nom = nom_fichier(url)
        essai, attentes = 1, 0
        while essai <= self.essais:
            if self._arret.is_set():
                self._signaler(nom, ARRETEE)
                return
            try:
                self._telecharger(url, nom)
                self._erreur(nom)
                self._signaler(nom, OK, *self._taille_finale(url))
                return
            except Arret:
                self._signaler(nom, ARRETEE)
                return
            except Exception as e:
                if est_429(e) and attentes < ATTENTES_429:
                    # serveur saturé : on patiente sans compter un essai
                    self._erreur(nom, "serveur IGN saturé (%s), nouvel essai" % e.code)
                    self._signaler(nom, A_FAIRE, *self._partiel(url))
                    self._arret.wait(attente_429(e, attentes) if self.pause_429 is None else self.pause_429)
                    attentes += 1
                    continue
                # réseau, délai, taille fausse : on retente en reprenant le .part
                self._erreur(nom, "%s (essai %d/%d)" % (e, essai, self.essais))
                if essai < self.essais:
                    self._arret.wait(self.pause * essai)
                essai += 1
        self._signaler(nom, ARRETEE if self._arret.is_set() else ECHEC)

    def _partiel(self, url):
        part = self.chemin(url) + ".part"
        return (os.path.getsize(part) if os.path.isfile(part) else 0), None

    def _taille_finale(self, url):
        n = os.path.getsize(self.chemin(url))
        return n, n

    def _regler_part(self, url, nom, part, final, deja):
        """.part refusé par le serveur (416) : renommé s'il a la taille de la dalle, sinon supprimé et recommencé."""
        taille = taille_distante(url, ouvrir=self.ouvrir, timeout=self.timeout, arret=self._arret,
                                 pause_429=self.pause_429)
        if self._arret.is_set():          # arrêt pendant une attente 429 : on garde le .part (Antigravity #138)
            raise Arret()
        if taille is not None and taille == deja:
            os.replace(part, final)
            return
        os.remove(part)
        self._erreur(nom, "fichier partiel incohérent (%d octets) : téléchargement recommencé" % deja)
        self._telecharger(url, nom)

    def _telecharger(self, url, nom):
        final = self.chemin(url)
        part = final + ".part"
        deja = os.path.getsize(part) if os.path.isfile(part) else 0
        entetes = dict(ENTETES)
        if deja:
            entetes["Range"] = "bytes=%d-" % deja
        req = urllib.request.Request(url, headers=entetes)
        try:
            reponse = self.ouvrir(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            if e.code == 416 and deja:
                # « Range Not Satisfiable » : le .part est déjà complet (coupure juste avant le renommage)
                # ou plus long que la dalle distante (relecture Antigravity #136)
                self._regler_part(url, nom, part, final, deja)
                return
            raise
        with reponse as r:
            code = getattr(r, "status", None) or r.getcode()
            longueur = r.headers.get("Content-Length")
            longueur = int(longueur) if longueur and longueur.isdigit() else None
            if deja and code == 206:
                total = _total_content_range(r.headers.get("Content-Range")) or (
                    deja + longueur if longueur is not None else None)
                mode = "ab"
            else:                       # 200 : le serveur renvoie tout, on repart de zéro
                deja, total, mode = 0, longueur, "wb"
            recus = deja
            self._signaler(nom, EN_COURS, recus, total)
            dernier = time.monotonic()
            with open(part, mode) as f:
                while True:
                    if self._arret.is_set():
                        raise Arret()
                    bloc = r.read(BLOC)
                    if not bloc:
                        break
                    f.write(bloc)
                    recus += len(bloc)
                    if time.monotonic() - dernier > 0.25:
                        self._signaler(nom, EN_COURS, recus, total)
                        dernier = time.monotonic()
        if total is not None and os.path.getsize(part) != total:
            raise IOError("taille reçue %d au lieu de %d octets" % (os.path.getsize(part), total))
        os.replace(part, final)


def _total_content_range(valeur):
    """Taille totale depuis « bytes 100-999/1000 »."""
    if valeur and "/" in valeur:
        t = valeur.rsplit("/", 1)[1].strip()
        if t.isdigit():
            return int(t)
    return None
