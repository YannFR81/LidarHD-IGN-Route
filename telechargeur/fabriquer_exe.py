"""Fabrique « LiDAR-HD-IGN-Telechargement.exe » (un seul fichier, sans console) avec PyInstaller.

Depuis la racine du dépôt :
    python -m venv .venv-exe
    .venv-exe\\Scripts\\python -m pip install pyinstaller
    .venv-exe\\Scripts\\python telechargeur\\fabriquer_exe.py

Résultat : telechargeur\\dist\\LiDAR-HD-IGN-Telechargement.exe (non versionné dans git).
"""

import os
import sys

import PyInstaller.__main__

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICI = os.path.join(RACINE, "telechargeur")


def main():
    os.chdir(RACINE)
    PyInstaller.__main__.run([
        os.path.join(ICI, "__main__.py"),
        "--name", "LiDAR-HD-IGN-Telechargement",
        "--onefile", "--windowed", "--noconfirm", "--clean",
        "--paths", RACINE,
        "--add-data", "%s%stelechargeur/web" % (os.path.join(ICI, "web"), os.pathsep),
        "--distpath", os.path.join(ICI, "dist"),
        "--workpath", os.path.join(ICI, "build"),
        "--specpath", os.path.join(ICI, "build"),
        # modules de l'extension utilisés sans QGIS
        "--hidden-import", "lidarhd_ign_route.axe",
        "--hidden-import", "lidarhd_ign_route.dalles",
        "--hidden-import", "lidarhd_ign_route.geoplateforme",
        "--hidden-import", "lidarhd_ign_route.parametres",
        "--hidden-import", "lidarhd_ign_route.troncon",
        "--hidden-import", "lidarhd_ign_route.lambert",
        "--hidden-import", "lidarhd_ign_route.kml",
        "--exclude-module", "qgis",
        "--exclude-module", "PyQt5",
    ])
    print("Programme : %s" % os.path.join(ICI, "dist", "LiDAR-HD-IGN-Telechargement.exe"))


if __name__ == "__main__":
    sys.exit(main())
