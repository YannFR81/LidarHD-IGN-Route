"""Fenêtre du programme de téléchargement : petite page web servie en local, ouverte dans Chrome (ou Edge)
en mode application (sans barre d'adresse). Bibliothèque standard seule.

- le serveur n'écoute que sur 127.0.0.1, sur un port libre, et exige un jeton tiré au hasard ;
- les boîtes « Parcourir » utilisent tkinter (fournies avec Python) ;
- le programme s'arrête quand la fenêtre est fermée (téléchargement arrêté proprement : reprise possible).
"""

import glob
import http.server
import json
import mimetypes
import os
import secrets
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser

from .application import Application, ErreurApplication
from lidarhd_ign_route.axe import ErreurAxe
from lidarhd_ign_route.geoplateforme import ErreurGeoplateforme

ERREURS_PREVUES = (ErreurApplication, ErreurAxe, ErreurGeoplateforme, ValueError)
SILENCE_MAX = 20.0        # s sans nouvelles de la page (fenêtre fermée) → arrêt
DELAI_DEMARRAGE = 120.0   # s laissées au navigateur pour ouvrir la page la première fois


def dossier_web():
    base = getattr(sys, "_MEIPASS", None)          # programme compilé (PyInstaller)
    if base:
        return os.path.join(base, "telechargeur", "web")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


# ----------------------------------------------------------------------------------------------- boîtes tkinter
_verrou_tk = threading.Lock()


def _tk(fonction, **options):
    with _verrou_tk:
        import tkinter
        from tkinter import filedialog
        racine = tkinter.Tk()
        racine.withdraw()
        racine.attributes("-topmost", True)
        try:
            return getattr(filedialog, fonction)(parent=racine, **options) or ""
        finally:
            racine.destroy()


def choisir_dossier(initial=""):
    return _tk("askdirectory", title="Dossier des dalles LiDAR HD", initialdir=initial or None, mustexist=False)


def choisir_fichier_liens(initial=""):
    return _tk("askopenfilename", title="Fichier de liens (une adresse par ligne)", initialdir=initial or None,
               filetypes=[("Liens", "*.txt"), ("Tous les fichiers", "*.*")])


# ----------------------------------------------------------------------------------------------- serveur
class Gestionnaire(http.server.BaseHTTPRequestHandler):
    app = None
    jeton = ""
    contact = [time.time()]

    def log_message(self, *a):
        pass

    def _envoyer(self, code, corps, type_="application/json; charset=utf-8"):
        if isinstance(corps, (dict, list)):
            corps = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(corps)

    def _jeton_ok(self):
        return secrets.compare_digest(self.headers.get("X-Jeton", ""), self.jeton)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        if url.path.startswith("/api/"):
            return self._api(url.path[5:], dict(urllib.parse.parse_qsl(url.query)))
        chemin = "index.html" if url.path in ("", "/") else url.path.lstrip("/")
        base = os.path.realpath(dossier_web())
        fichier = os.path.realpath(os.path.join(base, chemin))
        if not fichier.startswith(base + os.sep) or not os.path.isfile(fichier):
            return self._envoyer(404, b"introuvable", "text/plain")
        type_ = mimetypes.guess_type(fichier)[0] or "application/octet-stream"
        if type_.startswith("text/") or type_ in ("application/javascript",):
            type_ += "; charset=utf-8"
        with open(fichier, "rb") as f:
            self._envoyer(200, f.read(), type_)

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        try:
            donnees = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except ValueError:
            return self._envoyer(400, {"erreur": "requête illisible"})
        if not url.path.startswith("/api/"):
            return self._envoyer(404, {"erreur": "introuvable"})
        return self._api(url.path[5:], donnees)

    def _api(self, nom, d):
        if not self._jeton_ok():
            return self._envoyer(403, {"erreur": "jeton invalide"})
        type(self).contact[0] = time.time()   # liste propre à la classe créée par lancer()
        app = self.app
        try:
            if nom == "init":
                res = {"departements": app.departements(), "reglages": app.reglages()}
            elif nom == "routes":
                res = app.routes(d["departement"])
            elif nom == "details":
                res = app.details(d["departement"], d["route"])
            elif nom == "trace":
                res = app.trace(d["departement"], d["route"])
            elif nom == "chercher":
                res = _sans_parametres(app.chercher(d))
            elif nom == "liens":
                chemin = choisir_fichier_liens(d.get("dossier", ""))
                res = {"annule": True} if not chemin else _sans_parametres(app.chercher_liens(chemin, d.get("dossier", "")))
            elif nom == "dossier":
                res = {"dossier": choisir_dossier(d.get("dossier", "")).replace("/", "\\")}
            elif nom == "telecharger":
                app.telecharger(d.get("nom_troncon"), set(d["seulement"]) if d.get("seulement") else None)
                res = {"ok": True}
            elif nom == "arreter":
                app.arreter()
                res = {"ok": True}
            elif nom == "etat":
                res = app.etat()
            elif nom == "ouvrir_dossier":
                dossier = d.get("dossier", "")
                if dossier and os.path.isdir(dossier):
                    os.startfile(dossier)          # Explorateur Windows
                res = {"ok": True}
            elif nom == "kml":
                res = {"chemin": app.exporter_kml(d.get("nom"))}
            elif nom == "ping":
                res = {"ok": True}
            else:
                return self._envoyer(404, {"erreur": "inconnu : %s" % nom})
        except ERREURS_PREVUES as e:
            return self._envoyer(200, {"erreur": str(e)})
        except KeyError as e:
            return self._envoyer(400, {"erreur": "champ manquant : %s" % e})
        except Exception as e:
            traceback.print_exc()
            return self._envoyer(200, {"erreur": "Erreur inattendue : %s" % e})
        return self._envoyer(200, res)


def _sans_parametres(res):
    return {k: v for k, v in res.items() if k not in ("parametres", "urls")}


# ----------------------------------------------------------------------------------------------- navigateur
def navigateurs():
    """Chrome d'abord (navigateur de YannFR81), puis Edge."""
    pf = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    motifs = []
    for base in filter(None, pf):
        motifs.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
    for base in filter(None, pf):
        motifs.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
        motifs.append(os.path.join(base, "Microsoft", "EdgeCore", "*", "msedge.exe"))
    res = []
    for m in motifs:
        res.extend(sorted(glob.glob(m), reverse=True))
    return list(dict.fromkeys(res))


def ouvrir_fenetre(url):
    """Ouvre la page en mode application ; renvoie le processus (None si navigateur par défaut)."""
    profil = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "LidarHD-IGN-Route", "fenetre")
    for exe in navigateurs():
        try:
            return subprocess.Popen([exe, "--app=" + url, "--user-data-dir=" + profil, "--window-size=1350,880",
                                     "--no-first-run", "--no-default-browser-check"])
        except OSError:
            continue
    webbrowser.open(url)
    return None


def lancer(app=None, ouvrir=True, port=0):
    app = app or Application()
    jeton = secrets.token_urlsafe(24)
    # premier contact attendu au plus tard DELAI_DEMARRAGE s après le lancement
    classe = type("G", (Gestionnaire,), {"app": app, "jeton": jeton,
                                          "contact": [time.time() + DELAI_DEMARRAGE - SILENCE_MAX]})
    serveur = http.server.ThreadingHTTPServer(("127.0.0.1", port), classe)
    serveur.daemon_threads = True
    url = "http://127.0.0.1:%d/?jeton=%s" % (serveur.server_address[1], jeton)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    print("Programme de téléchargement LiDAR HD : %s" % url, flush=True)
    proc = ouvrir_fenetre(url) if ouvrir else None
    try:
        while True:
            time.sleep(1)
            silence = time.time() - classe.contact[0]
            if silence > SILENCE_MAX and (proc is None or proc.poll() is not None):
                break
    except KeyboardInterrupt:
        pass
    app.arreter()
    if app.fil is not None:
        app.fil.join(timeout=10)
    serveur.shutdown()
    return None, url
