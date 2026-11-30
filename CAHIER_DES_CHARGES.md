# LiDAR Routes — cahier des charges (v0.4 du 2026-11-29, à valider par YannFR81 ; v0.3 validée le 2026-11-29)

Deux programmes qui travaillent ensemble autour d'une route départementale :

1. un **programme de téléchargement** (fenêtre autonome, `.exe`) qui trouve et télécharge **toutes** les dalles
   nuage LiDAR HD de la route ou du tronçon choisi (§11) ;
2. une **extension QGIS** qui découpe ces dalles locales et en extrait le **nuage de points du sol**, puis en tire
   un **MNT** et des **courbes de niveau**.

Les deux partagent les mêmes choix (département → RD → délimitation) et un **fichier de tronçon** (§12) : ce qui
est choisi au téléchargement se rouvre dans QGIS sans ressaisie.

Besoin d'origine : récupérer 100 m de part et d'autre d'une RD (exemple : RD84 entre Graulhet et Damiatte, Tarn),
sans la végétation, pour modéliser le terrain naturel — et pouvoir le refaire pour n'importe quelle route du
département sans manipulation manuelle.

## 1. Forme

- **Extension QGIS** (Python, QGIS ≥ 3.34 LTR), installée depuis un fichier zip.
- Une **fenêtre** (dialogue) : route, mode de délimitation, largeur, sorties, bouton « Lancer ».
- Le même moteur est aussi exposé comme **algorithme de traitement** (boîte à outils, modeleur graphique, lot).
- Le calcul tourne en tâche de fond (barre de progression, annulation) : QGIS reste utilisable.

## 2. Choisir la route et le tronçon

| Mode | Entrée | Source de l'axe |
|---|---|---|
| Route entière | numéro (`D84`) + gestionnaire (`Tarn`) | BD TOPO `route_numerotee_ou_nommee` (WFS Géoplateforme) |
| Entre deux communes | + commune de début, commune de fin | idem, axe coupé aux limites communales |
| Entre deux points | deux clics sur la carte QGIS | idem, axe coupé aux projetés des clics |
| Entre deux PR | section, PR de début + abscisse, PR de fin + abscisse | idem + BD TOPO `point_de_repere` (PR fournis par le Département) |
| Mon axe | une couche ligne (DXF/SHP/GPKG exporté de COVADIS) ou la sélection courante | l'utilisateur |

- Les tronçons BD TOPO sont fusionnés en une seule ligne ordonnée ; un axe discontinu ou ramifié est signalé
  (carte + message), jamais « réparé » en silence.
- Le gestionnaire distingue les homonymes (la D84 du Tarn n'est pas celle du Tarn-et-Garonne : vérifié sur le WFS).

### Choix par listes déroulantes

Rien à taper : la fenêtre enchaîne trois listes remplies depuis la BD TOPO (WFS Géoplateforme).

1. **Département** (gestionnaire) — défaut : le dernier utilisé (Tarn).
2. **Route** — les routes de ce gestionnaire, filtrables par classement (Départementale par défaut ;
   273 RD gérées par le Tarn au 2026-11-27), triées par numéro.
3. **Délimitation** — « route entière » par défaut, sinon :
   - communes de début et de fin, dans l'ordre de l'axe ;
   - **PR** : section de repérage (ex. `81-D84-U-2`), PR de début + abscisse, PR de fin + abscisse
     (ex. PR 5 + 200 → PR 12 + 0). Les numéros de PR repartent à chaque section : un PR se désigne toujours
     avec sa section.

Listes mises en cache (rafraîchissables) pour ne pas interroger le WFS à chaque ouverture.

### Données BD TOPO utilisées (vérifiées sur le WFS le 2026-11-27)

| Couche | Champ | Rôle |
|---|---|---|
| `BDTOPO_V3:route_numerotee_ou_nommee` | `numero`, `type_de_route`, `gestionnaire`, `cleabs` | liste des routes d'un département |
| `BDTOPO_V3:troncon_de_route` | `cpx_numero`, `cpx_classement_administratif`, `cpx_gestionnaire` | tronçons d'une route |
| | `liens_vers_route_nommee` | lien tronçon → route (`cleabs`) |
| | `insee_commune_gauche`, `insee_commune_droite` | communes traversées, coupe par commune |
| | `nature`, `fictif`, `position_par_rapport_au_sol`, `etat_de_l_objet` | exclure les tronçons fictifs ou hors service ; repérer ponts et tunnels |
| | `precision_planimetrique` | affichée dans le rapport |
| `ADMINEXPRESS-COG.<année>:commune` | nom, code INSEE, contour | noms des communes, coupe aux limites |
| `BDTOPO_V3:point_de_repere` | `route`, `gestionnaire`, `identifiant_de_section` | PR d'une route, par section |
| | `libelle`, `numero`, `ordre`, `abscisse` (m, cumulée dans la section) | numéro et position du PR |
| | `type_de_pr` (`PR`, `PR0`, `PRF`, `DS`, `FS`), `statut` (`PR valide`, `Calculé`), `cote` | type, fiabilité, côté |
| | `sources` (`CD81`), `date_de_confirmation` | origine, affichées dans le rapport |
| `BDTOPO_V3:section_de_points_de_repere` | `identifiant_de_section`, `numero_de_route`, `cote` | liste des sections d'une route |

La précision planimétrique de l'axe BD TOPO est métrique (2,5 m sur l'exemple vérifié) : suffisante pour
placer un corridor, pas un axe de projet.

### Coupe de l'axe aux PR

- Le PR est projeté sur l'axe ; le point « PR n + a » est placé à `a` mètres de ce projeté, mesurés le long de
  l'axe dans le sens de la section.
- L'écart entre le PR et l'axe (distance de projection) est contrôlé : au-delà d'un seuil (défaut 15 m), alerte.
- Les PR au statut « Calculé » sont signalés dans la fenêtre et dans le rapport.
- Exemple vérifié le 2026-11-27 : RD84 du Tarn = 68 objets (60 PR, 1 PR0, 1 PRF, 3 DS, 3 FS) sur 4 sections,
  62 valides et 6 calculés, confirmés en 2021. La BD TOPO peut être en retard sur le référentiel routier du
  Département.

## 3. Corridor

- **Largeur paramétrable** dans la fenêtre, de part et d'autre de l'axe (défaut **100 m**) :
  - un seul champ par défaut (même largeur des deux côtés) ;
  - case « largeurs différentes à gauche et à droite » qui ouvre deux champs (gauche / droite, dans le sens de
    l'axe) ;
  - plage admise 5 à 1 000 m, au mètre près ; la dernière valeur utilisée est mémorisée ;
  - la fenêtre affiche la surface du corridor et une estimation du nombre de points de sol avant de lancer.
- Marge aux extrémités (défaut 50 m).
- Option : inclure les branches de carrefour sur N m (défaut : non).
- Le corridor est un polygone qui suit l'axe (tampon), pas une boîte englobante.

## 4. Points extraits

- **Deux nuages** (§15) : **nuage de sol** (classes 2 + 66, fixe, base du MNT et des courbes) et, en option,
  **nuage complet** avec les classes cochées parmi les 12 du LiDAR HD (défaut : toutes sauf 65 artefacts).
- Découpage optionnel du nuage en fichiers de N points au plus (500 000 pour CivilCraft) : nuage complet conservé,
  aucun point perdu (choix YannFR81 du 2026-11-28, préféré à l'éclaircissement).
- Éclaircissement optionnel : un point par maille de X m (point le plus bas), pour alléger.
- Contrôle de densité : carte des zones du corridor où la densité de sol est sous un seuil (bois denses, bâti),
  dans le rapport.

## 5. Sources de données

- Dalles nécessaires trouvées par le WFS `IGNF_LIDAR-HD_METADONNEE:metadata` (champs `url_npl`, `url_mnt`,
  `nombre_points`, `procede_classement`, dates de vol) : celles dont le carré de 1 km recoupe le corridor.
- **Seules les dalles nuage LiDAR HD** (`.copc.laz`) sont utilisées. Les autres produits IGN (MNT 0,5 m, MNS, MNH)
  ne servent pas.
- **L'extension QGIS ne télécharge rien** : elle lit les dalles **uniquement dans le dossier local**
  (ex. `D:\LidarHD`, sous-dossiers compris), champ obligatoire. La lecture à distance est écartée (essai du
  2026-11-28 : un carré de 200 m non obtenu en 5 min, contre 3 s en local).
- **Le téléchargement est fait par le programme de téléchargement** (§11), avant de passer dans QGIS. Il
  télécharge des dalles entières, en une requête suivie par dalle, ce qui n'a pas la lenteur de la lecture à
  distance.
- **Dalles manquantes dans QGIS** (par exemple corridor plus large que celui du téléchargement) : l'extension
  s'arrête, écrit `liens_dalles_manquantes.txt` (une URL par ligne, même format que cartes.gouv.fr) dans le
  dossier de sortie, et invite à ouvrir ce fichier avec le programme de téléchargement, puis à relancer.
- **Option « MNT IGN » retirée** (décision YannFR81 du 2026-11-29) : le MNT est toujours calculé à partir du
  nuage de sol (contrôle du 2026-11-28 : écart-type 6 cm avec le MNT IGN sur la D84).

## 6. Sorties

Toutes dans un dossier par tronçon, nommé par défaut `RD84_<début>_<fin>_<date>` :

| Fichier | Format | Défaut |
|---|---|---|
| Nuage de sol | LAZ (COPC en option) | oui |
| MNT (triangulé à partir du nuage de sol) | GeoTIFF, pas 0,5 m (1 m en option) | oui |
| Courbes de niveau | GeoPackage + DXF, équidistance 1 m (maîtresses tous les 5 m) | oui |
| Axe et corridor | GeoPackage | toujours |
| Rapport | texte/HTML : dalles, dates de vol, procédé de classement, nombre de points, densité de sol, zones faibles | toujours |

Les couches produites sont ajoutées au projet QGIS ouvert.

## 7. Système de coordonnées

- **Lambert 93 (EPSG:2154)** ou une **zone conique conforme CC42 à CC50 (EPSG:3942 à 3950)** ; reprojection en
  fin de chaîne. La zone CC du tronçon est proposée d'office (§13) ; CC44 reste le choix habituel dans le Tarn.
- Altitudes : celles des dalles, aucune conversion — **NGF-IGN69** sur le continent, **NGF-IGN78 en Corse**
  (dalles `…_LAMB93_IGN78.copc.laz`, vérifié le 2026-11-29). Le système d'altitude est écrit dans le rapport.

## 8. Mises en garde affichées

- Classement IGN automatique non contrôlé (`IGN_AUTO_*`) : à vérifier sur profils avant usage en conception.
- MNT = grille interpolée : les ruptures nettes (bordures, fil d'eau) sont adoucies ; prévoir des lignes de rupture.

## 9. Hors périmètre v1

- Mode lot sur tout le réseau départemental (le moteur le permet, la liste des routes existe déjà ;
  l'interface viendra ensuite).
- Extraction automatique des lignes de rupture.
- Export direct LandXML / semis COVADIS (non retenu pour l'instant).
- **Outre-mer** (Guadeloupe, Martinique, Guyane, Réunion, Mayotte, Saint-Pierre-et-Miquelon…) : autres systèmes
  de coordonnées (UTM), autres noms de dalles, couverture différente. Décision YannFR81 du 2026-11-29 : France
  métropolitaine seulement.
- Routes nationales, autoroutes, voies communales (gestionnaires DIR, sociétés d'autoroutes, communes).

## 10. Questions ouvertes pour YannFR81

1. Valeurs par défaut ci-dessus (100 m, classes 2 + 66, MNT 0,5 m, courbes 1 m / 5 m, alerte PR à 15 m) : OK ?
2. Dossier de sortie par défaut ?
3. Faut-il publier l'extension (dépôt GitHub, catalogue QGIS) ou la garder pour usage personnel ?
4. Dossier des fichiers de tronçon : `D:\LidarHD\troncons\` par défaut, OK ?
5. Nom du programme de téléchargement (proposition : « LiDAR HD IGN Téléchargement ») ?

## 11. Programme de téléchargement

Objectif : trouver **toutes** les dalles nuage d'une route ou d'un tronçon, sans en oublier, et les télécharger
dans le dossier local, avant de passer dans QGIS. Il remplace la recherche manuelle des dalles.

### Forme

- Script Python avec une petite fenêtre, livré aussi en **`.exe` compilé** (PyInstaller) qui se lance sans
  installer Python. Rangé dans le même dépôt, dossier `telechargeur/`.
- Fenêtre = page web locale affichée dans une fenêtre Windows (moteur Edge WebView2 de Windows 11), avec une
  carte **Leaflet fournie avec le programme** (aucune bibliothèque chargée depuis internet).
- Fonds de carte : **OpenStreetMap et photos aériennes IGN seulement**, comme dans l'extension.
- Un `.exe` non signé peut déclencher l'avertissement SmartScreen au premier lancement (« Exécuter quand même »).

### Choix de la route (mêmes listes que dans QGIS)

1. **Département** (gestionnaire) — défaut : le dernier utilisé.
2. **RD** — les routes de ce gestionnaire, triées par numéro.
3. **Délimitation** :
   - route entière ;
   - entre deux PR (section, PR + abscisse de début et de fin) ;
   - entre deux communes ;
   - deux clics sur la carte.
4. **Largeur de téléchargement : 300 m de part et d'autre de l'axe** (décision YannFR81 du 2026-11-29), plus
   la marge aux extrémités. Le corridor choisi ensuite dans QGIS (100 m par défaut) peut donc aller jusqu'à 300 m
   sans qu'il manque de dalle.
5. **Dossier local** (ex. `D:\LidarHD`), le même que dans l'extension.

Le calcul de l'axe est **le même code que l'extension** : `geoplateforme.py` (requêtes WFS), `axe.py`
(assemblage des tronçons, coupe aux PR, chemin entre deux clics) et `dalles.py` (noms, liens), qui
fonctionnent sans QGIS. La partie de `moteur.py` qui choisit l'axe selon le mode sera déplacée dans `axe.py` pour
être partagée. Les dalles retenues sont les carrés de 1 km dont la distance à l'axe est au plus « largeur +
marge » (calcul en Python pur, sans QGIS), contrôlé contre la grille de l'extension sur la D84.

### Recherche des dalles

- Bouton **« Chercher les dalles »** : la route (en rouge), les points de début et de fin et la grille des
  dalles s'affichent sur la carte, **vert = déjà présente dans le dossier local, rouge = à télécharger**.
- Bilan affiché, par exemple : « D84 PR 23 → PR 25 : 12 dalles, 9 présentes, 3 à télécharger, environ 540 Mo ».
- Les liens viennent du WFS `IGNF_LIDAR-HD_METADONNEE:metadata` (champ `url_npl`) ; seuls les liens nuage sont
  gardés.
- Il accepte aussi un fichier de liens (celui de cartes.gouv.fr ou `liens_dalles_manquantes.txt` de
  l'extension) ; les liens autres que nuage y sont ignorés et signalés dans le journal.

### Téléchargement

- Bouton **« Télécharger »** : dalles entières, enregistrées sous leur nom IGN dans le dossier local.
- **4 dalles à la fois au plus** (règle de la Géoplateforme).
- Dalle déjà présente et complète → passée ; dalle incomplète → **reprise** là où elle s'était arrêtée (requêtes
  Range, acceptées par le serveur IGN : vérifié le 2026-11-27) ; fichier en cours nommé `.part` jusqu'à la fin.
- Contrôle : taille du fichier égale à celle annoncée par le serveur.
- Place disque vérifiée avant de commencer.
- Progression par dalle et totale (débit, temps restant), bouton **« Arrêter »** (reprise possible ensuite).
- Journal des dalles réussies et en échec, bouton « Relancer les échecs ».
- Les dalles complètes sont **gardées** dans le dossier local : elles resservent pour les routes suivantes, et
  c'est QGIS qui les découpe.

## 12. Fichier de tronçon et bouton « Ouvrir un tronçon »

- À la fin du téléchargement, le programme enregistre un **fichier de tronçon** (texte JSON, lisible au Bloc-notes),
  par défaut `D:\LidarHD\troncons\<RD>_<début>_<fin>.json` (nom modifiable). Il garde les **choix** : département,
  RD, délimitation (section et PR, communes ou coordonnées des deux clics), largeur de téléchargement, liste des
  dalles, date. Il ne contient aucune donnée LiDAR.
- Dans l'extension QGIS, bouton **« Ouvrir un tronçon… »** : la fenêtre se remplit avec ces choix ; il reste à
  régler le corridor et les sorties, puis « Lancer ».
- À l'ouverture, l'extension vérifie que toutes les dalles du tronçon sont dans le dossier local et le signale
  sinon.
- Les choix restent modifiables dans QGIS (portion plus courte, corridor plus étroit…). Tant que le corridor
  reste dans les 300 m téléchargés, aucune dalle ne manque.
- Le fichier de tronçon est facultatif : dans QGIS, tout peut encore être choisi à la main.
- Le dossier `troncons\` sert d'historique des routes traitées.

## 13. France métropolitaine (v0.4)

Objectif : les deux programmes servent pour **toutes les routes départementales de France métropolitaine**
(Corse comprise), pas seulement dans le Tarn. Outre-mer hors périmètre (§9).

### Constats du 2026-11-29

- **BD TOPO :** 39 825 RD réparties entre 104 gestionnaires. En métropole, le gestionnaire est le nom du
  département, sauf : **Collectivité européenne d'Alsace** (870 RD du Bas-Rhin et du Haut-Rhin) ; aucune RD
  sous le nom « Paris ». La Corse garde « Corse-du-Sud » et « Haute-Corse ».
- **Couverture LiDAR HD : incomplète.** Sur des RD de 12 départements : Bretagne très lacunaire (D1 du Morbihan :
  219 dalles non publiées sur 246 ; D1 des Côtes-d'Armor : 78 sur 99 ; Ille-et-Vilaine : jusqu'à 45 %) ;
  Ardennes, Meuse, Moselle, Bas-Rhin, Essonne, Finistère, Hautes-Alpes, Tarn : couverts ; Haute-Corse : 1 dalle
  manquante sur 137. La carte de cartes.gouv.fr (IGNF_NUAGES-DE-POINTS-LIDAR-HD) montre les mêmes trous.
- **Limites de la Géoplateforme** (cartes.gouv.fr, « Limites d'usage des API ») : téléchargement LiDAR COPC
  10 requêtes/s par adresse IP, WFS 30 requêtes/s et 5 000 objets par requête ; au-delà, erreur 429 et blocage
  de 5 s indiqué par l'en-tête Retry-After. Le programme respecte déjà ces règles (4 dalles à la fois, attente
  sur 429, pages WFS de 1 000 objets).

### Évolutions

1. **Liste des départements lue sur la Géoplateforme** (gestionnaires des routes départementales), au lieu de la
   liste écrite à la main ; affichée avec le numéro du département quand il est connu, et l'Alsace sous
   « 67-68 — Collectivité européenne d'Alsace ». Liste mise en cache, rafraîchissable. Outre-mer écarté.
   Commun au programme de téléchargement et à l'extension.
2. **Dalles pas encore publiées :**
   - programme de téléchargement : déjà grises sur la carte ; ajouter un message clair avec la part du tronçon
     non couverte (ex. « 89 % du tronçon sans LiDAR HD publié : nuage très incomplet ») ;
   - **extension QGIS** : aujourd'hui elle extrait seulement les dalles publiées, sans prévenir → elle doit
     comparer les dalles du corridor aux dalles publiées, afficher la liste des trous, les dessiner en gris sur
     la grille et les écrire dans le rapport ; si tout le corridor est sans LiDAR, arrêt avec un message.
3. **Zones CC42 à CC50** dans la liste des systèmes de sortie de l'extension, avec la zone du tronçon proposée
   d'office (zone dont la latitude d'origine est la plus proche du centre du tronçon) ; Lambert 93 toujours
   disponible.
4. **Corse :** altitudes NGF-IGN78 signalées dans le rapport et dans la fenêtre ; le reste ne change pas.
5. **Longues routes :** au-delà de 20 Go à télécharger (seuil modifiable), le programme demande confirmation
   avant de commencer (ordre de grandeur : une RD de 150 km à 300 m de chaque côté ≈ 400 dalles ≈ 40 Go).
6. **PR :** fournis à la BD TOPO par chaque Département, absents ou incomplets dans certains ; le mode PR
   l'indique déjà (« Pas de PR dans la BD TOPO pour… ») ; à vérifier dans les départements d'essai.

### Essais avant de dire « France métropolitaine »

Recherche des dalles (sans téléchargement) puis extraction d'un court tronçon déjà téléchargé, dans des
départements choisis pour leurs différences : **Bas-Rhin** (Collectivité européenne d'Alsace), **Haute-Corse**
(IGN78, relief, PR), **Hautes-Alpes** (montagne), **Essonne** (réseau dense), **Finistère** (zone CC48),
**Morbihan** (couverture lacunaire : messages de trous). Le Tarn reste le cas de référence.

## 14. Extension QGIS allégée (v0.4, demande YannFR81 du 2026-11-29)

Constat de YannFR81 : l'extension et le programme de téléchargement faisaient doublon (département → RD →
délimitation, carte, grille des dalles, liens). Décision : **le programme de téléchargement est le seul endroit
où l'on choisit la route ; l'extension QGIS lit les dalles déjà téléchargées et fait le découpage.**

- Onglet « Tronçon » (ex-« Route ») :
  - **Fichier de tronçon** (bouton « Ouvrir un tronçon… ») : route, délimitation et marge reprises du fichier ;
    résumé (route, délimitation, date, largeur téléchargée, dalles présentes ou absentes) ; dernier tronçon
    rouvert automatiquement ;
  - **Mon axe (couche ligne du projet)** : conservé, c'est le seul mode qui a besoin d'une couche QGIS ;
  - **Carte** : ajout d'un fond (OSM, photos IGN) et « Voir le tronçon et ses dalles sur la carte » (axe,
    corridor, grille verte / rouge, dalles non publiées signalées).
- Retirés de l'extension : listes département / RD / délimitation, PR, communes, deux clics sur la carte
  (`outil_carte.py`), « Zoomer sur la route », « Dalles de la route ».
- Inchangés : onglets « Corridor et points » et « Sources et sorties » (largeur ≤ largeur téléchargée,
  classes, éclaircissement, découpage en fichiers de 500 000 points, sorties, système de coordonnées,
  export DXF de l'axe seul), moteur d'extraction.
- §1 et §2 : la fenêtre de l'extension décrite au §2 (choix par listes déroulantes) est désormais celle du
  programme de téléchargement (§11).
- À voir ensuite : importer aussi un axe COVADIS (DXF) dans le programme de téléchargement, pour que
  « Mon axe » passe lui aussi par un fichier de tronçon.
- **Export KML (demande YannFR81 du 2026-11-29)** : axe, points de début et de fin, corridor (QGIS) ou dalles
  colorées (programme), en longitude / latitude WGS84 pour Google Earth. Extension : bouton « … en KML » à côté
  de « Exporter seulement l'axe en DXF » et case « Axe en KML (Google Earth) », décochée par défaut, qui écrit
  `axe.kml` à l'extraction ; programme de téléchargement : bouton
  « Exporter en KML (Google Earth) » après la recherche (`<dossier des dalles>\troncons\<tronçon>.kml`).
  Module commun `kml.py` (Python pur) ; conversion Lambert 93 → WGS84 `lambert.py`, identique à PROJ.

## 15. Deux nuages : sol et complet (demande YannFR81 du 2026-11-30)

Besoin : charger les dalles avec toute la classification, ou choisir chaque classe, en plus du nuage de sol.

- **Nuage de sol** `nuage_sol.laz` : classes **2 + 66**, comme avant ; case « Nuage de sol (2 + 66) ». Le **MNT et
  les courbes sont toujours calculés sur le sol** (2 + 66), quelles que soient les classes du nuage complet.
- **Nuage complet** `nuage_complet.laz` : case « Nuage complet », **décochée par défaut** ; classes choisies parmi
  les 12 classes LiDAR HD, classification conservée dans le fichier (affichage par classe dans QGIS) :

  | Code | Classe | Code | Classe |
  |---|---|---|---|
  | 1 | Non classé | 9 | Eau |
  | 2 | Sol | 17 | Tablier de pont |
  | 3 | Végétation basse (< 0,5 m) | 64 | Sursol pérenne |
  | 4 | Végétation moyenne (0,5–1,5 m) | 65 | Artefacts |
  | 5 | Végétation haute (> 1,5 m) | 66 | Points virtuels |
  | 6 | Bâtiment | 67 | Divers bâtis |

  Préréglages en boutons : **Tout sauf artefacts** (défaut), **Tout**, **Terrain + ouvrages** (2, 66, 9, 17),
  **Végétation** (3, 4, 5), **Bâti** (6, 64, 67), **Aucune**. Choix mémorisé.
- **Découpage CivilCraft** (fichiers de N points au plus) : appliqué à chacun des deux nuages produits
  (`nuage_sol_decoupe_500k/`, `nuage_complet_decoupe_500k/`).
- **Éclaircissement** : seulement pour le nuage de sol (point le plus bas par maille n'a de sens que pour le sol).
- **Rapport** : nombre de points par classe du nuage complet ; alerte si une classe cochée n'a aucun point dans le
  corridor (ex. pas de pont → pas de classe 17).
- Lecture de chaque dalle **une seule fois** (pipeline PDAL à deux sorties) pour ne pas doubler le temps.
- Hors périmètre : **MNS** (fait dans COVADIS / CivilCraft ; à revoir plus tard) ; un fichier par groupe de classes.
- Volume : le nuage complet compte environ 2 à 3 fois plus de points que le sol seul.
