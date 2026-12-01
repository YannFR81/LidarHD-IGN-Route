"""Prépare le dossier « livraison/ » à emporter sur un autre PC (non versionné dans git).

    python fabriquer_livraison.py

Contenu :
- lidarhd_ign_route-<version>.zip : l'extension QGIS (« Installer depuis un ZIP ») ;
- LiDAR-HD-IGN-Telechargement.exe : le programme de téléchargement (s'il a été fabriqué, voir
  telechargeur/fabriquer_exe.py) ;
- INSTALLATION.txt : la notice.
"""

import base64
import os
import re
import shutil
import zipfile

RACINE = os.path.dirname(os.path.abspath(__file__))
EXTENSION = os.path.join(RACINE, "lidarhd_ign_route")
EXE = os.path.join(RACINE, "telechargeur", "dist", "LiDAR-HD-IGN-Telechargement.exe")
SORTIE = os.path.join(RACINE, "livraison")
TUTORIEL = os.path.join(RACINE, "docs", "tutoriel", "tutoriel.html")

NOTICE = """LiDAR HD IGN Route {version} — installation sur un autre PC (YannFR81)
=====================================================================

Contenu du dossier
------------------
- {zip}                         : l'extension QGIS
- LiDAR-HD-IGN-Telechargement.exe  : le programme de téléchargement des dalles
- INSTALLATION.txt                 : cette notice
- TUTORIEL.html                    : tutoriel illustré (ouvrir dans le navigateur)

1. Prérequis
------------
- Windows 10 ou 11, 64 bits (le .exe ne fonctionne pas sous Windows 32 bits).
- QGIS 3.34 ou plus récent (LTR conseillée), installateur OSGeo4W ou installateur classique : PDAL,
  pdal_wrench et GDAL sont fournis avec QGIS.
- Facultatif : le module Python de PDAL (paquet OSGeo4W « python3-pdal »). Il sert à l'éclaircissement du
  nuage et au contrôle par le sol LiDAR (dévers réel) du recalage de l'axe ; sans lui, ces deux options ne
  fonctionnent pas, le reste oui.
- Google Chrome ou Microsoft Edge (fenêtre du programme de téléchargement).
- Accès à internet vers data.geopf.fr (Géoplateforme IGN) ; derrière un proxy d'entreprise, régler le proxy
  dans QGIS (Préférences > Options > Réseau) ; le programme de téléchargement utilise celui de Windows.
- Un dossier pour les dalles, avec de la place (une dalle ≈ 100 à 300 Mo), par exemple D:\\LidarHD.

2. Installer l'extension dans QGIS
----------------------------------
1. QGIS > menu Extensions > Installer/Gérer les extensions > « Installer depuis un ZIP ».
2. Choisir {zip}, cliquer sur « Installer l'extension ».
3. Si elle n'apparaît pas dans le menu : onglet « Installées » du gestionnaire, cocher la case devant
   « LiDAR HD IGN Route ».
4. Elle apparaît dans le menu Extensions et dans la barre d'outils : « LiDAR HD IGN Route ».
Mise à jour plus tard : refaire « Installer depuis un ZIP » avec le nouveau zip.

3. Installer le programme de téléchargement
-------------------------------------------
Copier LiDAR-HD-IGN-Telechargement.exe où l'on veut (ex. dans le dossier des dalles), puis double-clic.
Au premier lancement, Windows SmartScreen peut afficher « Windows a protégé votre ordinateur » : « Informations
complémentaires » > « Exécuter quand même » (programme non signé). Si l'antivirus ou le service informatique le
bloque, il faut leur demander de l'autoriser.

4. Utilisation
--------------
1. Programme de téléchargement : département, RD, délimitation (route entière, PR, communes ou deux clics),
   largeur (300 m), dossier des dalles > « Chercher les dalles » > « Télécharger ». Il écrit un fichier de
   tronçon dans <dossier des dalles>\\troncons\\.
2. QGIS > LiDAR HD IGN Route > onglet « Tronçon » > « Ouvrir un tronçon… » > choisir ce fichier ;
   onglet « Sources et sorties » : dossier des dalles, dossier de sortie, système de coordonnées (CC44…) ;
   « Lancer ».
3. Recalage et axe en plan (onglet « Recalage de l'axe ») : « Recaler l'axe » (ortho IGN 20 cm), puis
   « Calculer et prévisualiser l'axe en plan » : droites (rouge), arcs (bleu, R = … m), clothoïdes (violet) et
   points douteux (orange, exclus du contrôle de tolérance) s'affichent dans QGIS ; barre de progression et
   bouton Annuler. Ensuite « Exporter LandXML 1.2 (COVADIS) » ou « Exporter DXF axe en plan ». Exports du
   recalage brut : KML et DXF.

Données IGN – LiDAR HD, Licence Ouverte Etalab 2.0.
"""


def version():
    with open(os.path.join(EXTENSION, "metadata.txt"), encoding="utf-8") as f:
        return re.search(r"^version=(.+)$", f.read(), re.M).group(1).strip()


def tutoriel_unique(sortie):
    """Copie du tutoriel avec les images intégrées (un seul fichier à ouvrir dans le navigateur)."""
    base = os.path.dirname(TUTORIEL)
    with open(TUTORIEL, encoding="utf-8") as f:
        html = f.read()

    def integrer(m):
        with open(os.path.join(base, m.group(1)), "rb") as img:
            return 'src="data:image/jpeg;base64,%s"' % base64.b64encode(img.read()).decode("ascii")
    html = re.sub(r'src="(images/[^"]+\.jpg)"', integrer, html)
    with open(sortie, "w", encoding="utf-8") as f:
        f.write(html)


def main():
    v = version()
    os.makedirs(SORTIE, exist_ok=True)
    nom_zip = "lidarhd_ign_route-%s.zip" % v
    chemin_zip = os.path.join(SORTIE, nom_zip)
    with zipfile.ZipFile(chemin_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for dossier, sous, fichiers in os.walk(EXTENSION):
            sous[:] = [s for s in sous if s != "__pycache__"]
            for f in sorted(fichiers):
                if f.endswith((".pyc", ".pyo")):
                    continue
                complet = os.path.join(dossier, f)
                z.write(complet, os.path.join("lidarhd_ign_route", os.path.relpath(complet, EXTENSION)))
    if os.path.isfile(EXE):
        shutil.copy2(EXE, SORTIE)
    else:
        print("ATTENTION : .exe absent, lancer d'abord telechargeur/fabriquer_exe.py")
    with open(os.path.join(SORTIE, "INSTALLATION.txt"), "w", encoding="utf-8-sig") as f:
        f.write(NOTICE.format(version=v, zip=nom_zip))
    if os.path.isfile(TUTORIEL):
        tutoriel_unique(os.path.join(SORTIE, "TUTORIEL.html"))
    print("Livraison prête : %s" % SORTIE)
    for f in sorted(os.listdir(SORTIE)):
        print("  %-40s %8.1f Mo" % (f, os.path.getsize(os.path.join(SORTIE, f)) / 1e6))


if __name__ == "__main__":
    main()
