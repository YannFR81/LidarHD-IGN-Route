# LiDAR HD IGN Route

Deux outils pour le terrain naturel autour d’une route départementale, à partir des dalles LiDAR HD de l’IGN :

1. **Programme de téléchargement** (`telechargeur/`, `.exe` autonome) : trouve **toutes** les dalles nuage de la route ou du tronçon choisi et les télécharge dans le dossier local ;
2. **Extension QGIS** (`lidarhd_ign_route/`) : extrait le **nuage de points du sol** de ces dalles dans un corridor autour de l’axe, puis produit un **MNT** et des **courbes de niveau** directement exploitables en conception routière (QGIS, CivilCraft, COVADIS / AutoCAD).

Auteur : **YannFR81**

Tutoriel illustré (vraies captures) : [`docs/tutoriel/tutoriel.html`](docs/tutoriel/tutoriel.html), aussi copié en fichier unique `TUTORIEL.html` dans le dossier `livraison/`.

---

## 1. Prérequis et installation

### Environnement QGIS / OSGeo4W
- **QGIS ≥ 3.34 LTR** (compatible QGIS 4.x / Qt6).
- Sous Windows, utiliser une installation **OSGeo4W** propre incluant :
  - `qgis-ltr-full` (avec GDAL / OGR)
  - `pdal` (≥ 2.5 / 2.10) et `python3-pdal`
  - `pdal_wrench` (triangulation TIN du MNT) est fourni avec `qgis-ltr` : pas de paquet séparé à cocher

### Installer l’extension
- **Depuis un fichier ZIP** : dans QGIS, menu *Extensions → Installer/Gérer les extensions → Installer depuis un ZIP*, puis sélectionner l’archive de l’extension.
- **Préparer le zip et le `.exe` à emporter** : `python fabriquer_livraison.py` crée le dossier `livraison/` (zip de l’extension, programme de téléchargement, notice `INSTALLATION.txt`).
- **En développement (jonction Windows)** : lier le dossier `lidarhd_ign_route` dans `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\lidarhd_ign_route`.

---

## 2. Programme de téléchargement

- **Lancer** : double-clic sur `LiDAR-HD-IGN-Telechargement.exe` (la fenêtre s’ouvre dans Chrome, à défaut Edge, sans barre d’adresse), ou `python -m telechargeur` depuis la racine du dépôt. Au premier lancement, Windows SmartScreen peut demander « Exécuter quand même » (programme non signé).
- **Choisir** : département, RD, puis route entière, entre deux PR, entre deux communes ou deux clics sur la carte (fonds OpenStreetMap ou photos IGN).
- **Largeur** : `300 m` de chaque côté de l’axe par défaut, pour pouvoir élargir ensuite le corridor dans QGIS jusqu’à 300 m.
- **Chercher les dalles** : grille sur la carte (vert = déjà dans le dossier, rouge = à télécharger, gris = pas encore publiée par l’IGN) et bilan avec la taille estimée.
- **Télécharger** : 4 dalles à la fois au plus, reprise d’une dalle interrompue (fichier `.part`), contrôle de la taille, attente si le serveur IGN est saturé, bouton « Relancer les échecs ». Les dalles complètes restent dans le dossier pour les routes suivantes.
- **Fichier de tronçon** : à la fin, `<dossier des dalles>\troncons\<route>_<début>_<fin>.json` garde les choix (route, délimitation, largeur, dalles) ; l’extension QGIS le rouvre.
- **Exporter en KML (Google Earth)** : après « Chercher les dalles », écrit `<dossier des dalles>\troncons\<tronçon>.kml` (axe, points de début et de fin, dalles colorées selon leur état).
- **Ouvrir un fichier de liens…** : télécharge aussi un fichier de liens (cartes.gouv.fr ou `liens_dalles_manquantes.txt` de l’extension) ; les liens autres que nuage sont écartés.
- **Fabriquer le `.exe`** : voir `telechargeur/fabriquer_exe.py` (PyInstaller).

---

## 3. Extension QGIS pas à pas

Ouvrir l’extension depuis le menu ou la barre d’outils (**LiDAR HD IGN Route**).

L’extension **ne choisit pas la route** : le département, la RD et la délimitation (route entière, PR, communes, deux clics) se choisissent dans le programme de téléchargement. L’extension lit les dalles déjà téléchargées et fait le découpage.

### Onglet « Tronçon »
1. **Tronçon à découper**, au choix :
   - **Fichier de tronçon du programme de téléchargement** : bouton **Ouvrir un tronçon…** (dossier `troncons` du dossier des dalles). La fenêtre résume la route, la délimitation, la largeur téléchargée et indique si toutes les dalles sont dans le dossier. Le dernier tronçon ouvert est repris à l’ouverture suivante.
   - **Mon axe (couche ligne du projet)** : export COVADIS DXF/SHP/GPKG ou toute couche ligne ; si des entités sont sélectionnées, seules celles-ci sont utilisées.
2. **Carte** :
   - **Ajouter** : ajoute OpenStreetMap ou les photographies aériennes IGN sous les couches du projet.
   - **Voir le tronçon et ses dalles sur la carte** : axe (rouge), corridor et grille des dalles (vert = dans le dossier, rouge = à télécharger) ; signale les dalles pas encore publiées par l’IGN.

### Onglet « Corridor et points »
- **Largeur du corridor** : de `5` à `1 000 m` de part et d’autre de l’axe (`100 m` par défaut), symétrique ou avec largeurs gauche / droite distinctes (dans le sens de l’axe).
- **Marge aux extrémités** : prolongation aux bouts du tronçon (`50 m` par défaut).
- **Nuages de points** : le **nuage de sol** garde toujours les classes **2 (Sol)** et **66 (Points virtuels)** ; le MNT et les courbes en sont tirés. En option, un **nuage complet** avec les classes cochées parmi les 12 du LiDAR HD (1 non classé, 2 sol, 3-4-5 végétation basse / moyenne / haute, 6 bâtiment, 9 eau, 17 tablier de pont, 64 sursol pérenne, 65 artefacts, 66 points virtuels, 67 divers bâtis), avec des boutons de préréglage (Tout sauf artefacts — par défaut —, Tout, Terrain + ouvrages, Végétation, Bâti, Aucune).
- **Découpage CivilCraft / éclaircissement** : chaque nuage produit peut être découpé en fichiers d’au plus `N` points (ex. `500 000` pour CivilCraft) ; l’éclaircissement par maille (point le plus bas) ne concerne que le nuage de sol.

### Onglet « Sources et sorties »
- **Dalles locales** : dossier contenant les dalles `.copc.laz` déjà téléchargées (sous-dossiers parcourus). *L’extension ne télécharge rien* (c’est le rôle du programme de téléchargement) : si des dalles manquent, elle génère un fichier `liens_dalles_manquantes.txt` (une URL par ligne, format `cartes.gouv.fr`), à ouvrir avec le programme de téléchargement, et s’arrête proprement.
- **MNT** : toujours calculé à partir du nuage de sol (triangulation) ; l’option « MNT IGN » a été retirée le 2026-11-29.
- **Dossier de sortie** et formats cochables (nuage LAZ, MNT GeoTIFF, courbes de niveau), en **Lambert 93 (`EPSG:2154`)** ou **CC44 (`EPSG:3944`)**.
- **Axe en KML (Google Earth)** : case décochée par défaut ; cochée, l’extraction écrit aussi `axe.kml`.
- **Exporter seulement l’axe en DXF / en KML (Google Earth)** : axe, points de début et de fin et corridor, sans extraction ; le KML est toujours en longitude / latitude (WGS84).

Cliquer sur **Lancer** : le calcul s’exécute en tâche de fond (annulable) et ajoute automatiquement les couches produites au projet QGIS.

---

## 4. Fichiers produits

Chaque extraction crée un sous-dossier horodaté (ex. `D84_PR81-D84-U-4_23+0_a_81-D84-U-4_25+0_20261128-0020`) contenant :

| Fichier | Contenu |
|---|---|
| `nuage_sol.laz` | Nuage de sol, classes 2 + 66 (LAZ 1.4), et dossier `nuage_sol_decoupe_*` si découpage activé |
| `nuage_complet.laz` | Nuage complet, classes cochées (option), et dossier `nuage_complet_decoupe_*` si découpage activé |
| `mnt_<pas>m.tif` | MNT GeoTIFF découpé exactement sur le corridor |
| `courbes.gpkg` | Courbes de niveau 3D avec attribut `altitude` et indicateur `maitresse` |
| `courbes.dxf` | Courbes de niveau 3D réparties sur les calques `COURBES` et `COURBES_MAITRESSES` |
| `axe.gpkg` / `corridor.gpkg` | Axe retenu et polygone du corridor |
| `axe.dxf` | Export DAO sur les calques `AXE`, `POINTS_EXTRACTION` (points + libellés) et `CORRIDOR` |
| `rapport.html` | Compte-rendu détaillé (statistiques, dalles, dates de vol, points d’attention) |

*(Un bouton dédié permet également d’exporter uniquement `axe.dxf` sans lancer l’extraction LiDAR.)*

---

## 5. Limites et mises en garde

- **Classement automatique IGN (`IGN_AUTO_*`)** : certaines dalles n’ont pas fait l’objet d’un contrôle manuel ; vérifier les profils avant usage en conception détaillée.
- **MNT interpolé** : le MNT reste une grille régulière qui adoucit les ruptures de pente nettes (bordures, fossés, fils d’eau) ; prévoir des lignes de rupture si nécessaire.
- **Altitudes** : altitudes **NGF-IGN69** issues des dalles, sans conversion altimétrique.
- **Précision de l’axe BD TOPO** : métrique (suffisante pour placer un corridor, pas un axe de projet).

---

## 6. Données et licence

- Données géographiques IGN (**LiDAR HD**, **BD TOPO**, **ADMIN EXPRESS**) diffusées sous **Licence Ouverte Etalab 2.0**.
- Mention à conserver sur les sorties : **IGN – LiDAR HD**.
- **Code** (extension QGIS et programme de téléchargement) : © YannFR81, sous licence **GNU GPL version 2 ou ultérieure** (fichier [`LICENSE`](LICENSE)).
- **Leaflet 1.9.4** (carte du programme de téléchargement) : licence BSD-2-Clause, voir `telechargeur/web/leaflet/LISEZMOI.txt`.
