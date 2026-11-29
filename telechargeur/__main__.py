"""Lancement : « python -m telechargeur » depuis la racine du dépôt, ou le .exe compilé."""

import os
import sys

if __package__ in (None, ""):                         # .exe (PyInstaller) ou lancement direct du fichier
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from telechargeur.serveur import lancer
else:
    from .serveur import lancer


if __name__ == "__main__":
    lancer()
