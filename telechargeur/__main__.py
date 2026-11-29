"""Lancement : « python -m telechargeur » depuis la racine du dépôt, ou le .exe compilé."""

import os
import sys

if __package__ in (None, ""):                         # .exe (PyInstaller) ou lancement direct du fichier
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from telechargeur.serveur import lancer
else:
    from .serveur import lancer


def _journal():
    """Programme sans console (.exe) : messages dans %LOCALAPPDATA%/LidarHD-IGN-Route/telechargeur.log."""
    if sys.stderr is not None and sys.stdout is not None:
        return
    dossier = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "LidarHD-IGN-Route")
    os.makedirs(dossier, exist_ok=True)
    f = open(os.path.join(dossier, "telechargeur.log"), "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or f
    sys.stderr = sys.stderr or f


if __name__ == "__main__":
    _journal()
    # LIDARHD_SANS_FENETRE=1 : serveur seul, adresse écrite dans le journal (essais)
    lancer(ouvrir=os.environ.get("LIDARHD_SANS_FENETRE") != "1")
