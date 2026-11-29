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
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

SIMULTANES = 4
BLOC = 1 << 20            # 1 Mo lu à la fois
ESSAIS = 3                # tentatives par dalle (avec reprise)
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


def taille_distante(url, ouvrir=urllib.request.urlopen, timeout=60):
    """Taille en octets annoncée par le serveur (requête HEAD), None si inconnue."""
    req = urllib.request.Request(url, method="HEAD", headers=ENTETES)
    with ouvrir(req, timeout=timeout) as r:
        n = r.headers.get("Content-Length")
    return int(n) if n and n.isdigit() else None


def place_libre(dossier):
    os.makedirs(dossier, exist_ok=True)
    return shutil.disk_usage(dossier).free


class Telechargement:
    """Télécharge une liste de liens dans ``dossier``.

    ``rappel(nom, etat, recus, total)`` est appelé depuis les fils de téléchargement (à chaque Mo et à chaque
    changement d'état). ``ouvrir`` remplace ``urllib.request.urlopen`` dans les tests.
    """

    def __init__(self, urls, dossier, simultanes=SIMULTANES, rappel=None, ouvrir=urllib.request.urlopen,
                 timeout=120, essais=ESSAIS, pause=2.0):
        self.urls = list(dict.fromkeys(urls))
        self.dossier = dossier
        self.simultanes = max(1, min(int(simultanes), SIMULTANES))
        self.rappel = rappel or (lambda *a: None)
        self.ouvrir = ouvrir
        self.timeout = timeout
        self.essais = essais
        self.pause = pause
        self._arret = threading.Event()
        self.etats = {}       # nom → état
        self.erreurs = {}     # nom → message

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
        for essai in range(1, self.essais + 1):
            if self._arret.is_set():
                self._signaler(nom, ARRETEE)
                return
            try:
                self._telecharger(url, nom)
                self.erreurs.pop(nom, None)
                self._signaler(nom, OK, *self._taille_finale(url))
                return
            except Arret:
                self._signaler(nom, ARRETEE)
                return
            except Exception as e:   # réseau, délai, taille fausse : on retente en reprenant le .part
                self.erreurs[nom] = "%s (essai %d/%d)" % (e, essai, self.essais)
                if essai < self.essais and not self._arret.wait(self.pause * essai):
                    continue
        self._signaler(nom, ARRETEE if self._arret.is_set() else ECHEC)

    def _taille_finale(self, url):
        n = os.path.getsize(self.chemin(url))
        return n, n

    def _telecharger(self, url, nom):
        final = self.chemin(url)
        part = final + ".part"
        deja = os.path.getsize(part) if os.path.isfile(part) else 0
        entetes = dict(ENTETES)
        if deja:
            entetes["Range"] = "bytes=%d-" % deja
        req = urllib.request.Request(url, headers=entetes)
        with self.ouvrir(req, timeout=self.timeout) as r:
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
