"""Essai hors écran du bouton « Ouvrir un tronçon… » (fichiers PR, communes, deux clics).

Lancement (ne touche pas au QGIS ouvert) :
    set QT_QPA_PLATFORM=offscreen
    D:\\OSGeo4W\\bin\\python-qgis-ltr.bat essais\\essai_ouvrir_troncon.py
"""

import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RACINE not in sys.path:
    sys.path.insert(0, RACINE)

from qgis.core import QgsApplication, QgsSettings
from qgis.gui import QgsMapCanvas

app = QgsApplication([], True)
app.initQgis()

from lidarhd_ign_route import troncon as T
from lidarhd_ign_route.fenetre import CLE, FenetreLidarRoute
from lidarhd_ign_route.parametres import Parametres


class FausseIface:
    def __init__(self):
        self.canvas = QgsMapCanvas()

    def mainWindow(self):
        return None

    def mapCanvas(self):
        return self.canvas


def main():
    dossier = tempfile.mkdtemp(prefix="essai_troncon_")
    QgsSettings().setValue(CLE + "dossier_dalles", r"D:\LidarHD")
    cas = {
        "pr": Parametres(gestionnaire="Tarn", route="D84", mode="pr", section_debut="81-D84-U-4", pr_debut="23",
                         abscisse_debut=120, section_fin="81-D84-U-4", pr_fin="25", abscisse_fin=0,
                         marge_extremites=40),
        "communes": Parametres(gestionnaire="Tarn", route="D84", mode="communes", commune_debut="81187",
                               commune_fin="81078"),
        "clics": Parametres(gestionnaire="Tarn", route="D84", mode="clics", scr_clics="EPSG:2154",
                            points_clics=[(619700.0, 6283600.0), (620500.0, 6285200.0)]),
    }
    fen = FenetreLidarRoute(FausseIface())
    fen.fw_dalles.setFilePath(r"D:\LidarHD")
    ok = True
    for nom, p in cas.items():
        chemin = T.ecrire(os.path.join(dossier, nom + ".json"),
                          T.contenu(p, 300, ["0617-6284", "0999-9999"] if nom == "clics" else ["0617-6284"],
                                    r"D:\LidarHD"))
        assert fen.ouvrir_troncon(chemin), fen.message.text()
        q = fen.lire_parametres()
        champs = ("gestionnaire", "route", "mode") + {
            "pr": ("section_debut", "pr_debut", "abscisse_debut", "section_fin", "pr_fin", "abscisse_fin"),
            "communes": ("commune_debut", "commune_fin"),
            "clics": ("points_clics", "scr_clics")}[nom]
        ecarts = [(c, getattr(p, c), getattr(q, c)) for c in champs if getattr(p, c) != getattr(q, c)]
        if nom == "pr" and q.marge_extremites != 40:
            ecarts.append(("marge_extremites", 40, q.marge_extremites))
        print("%-9s %s | %s" % (nom, "OK" if not ecarts else "ÉCARTS %s" % ecarts,
                                fen.message.text().replace("\n", " / ")))
        ok &= not ecarts
    # fichier qui n'est pas un tronçon
    faux = os.path.join(dossier, "faux.json")
    open(faux, "w").write("{}")
    assert not fen.ouvrir_troncon(faux)
    print("faux      refusé |", fen.message.text())
    print("ESSAI OUVRIR TRONÇON", "OK" if ok else "ÉCHEC")


main()
app.exitQgis()
