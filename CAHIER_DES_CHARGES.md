# LiDAR Routes — cahier des charges (v0.4 du 2026-11-29, à valider par YannFR81 ; v0.3 validée le 2026-11-29 ; §16 recalage de l’axe tranché le 2026-11-30)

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

## 16. Recalage de l'axe sur la ligne médiane (projet, à valider par YannFR81 — réflexion du 2026-11-30)

Constat de YannFR81 : l'axe BD TOPO, superposé à l'ortho HR 20 cm de l'IGN, est parfois décalé de la route réelle.
C'est attendu : la BD TOPO donne pour chaque tronçon une `precision_planimetrique` de 2,5 m (5 m pour les
tronçons peu précis, 9999 si inconnue). Besoin : **recaler l'axe sur la route réelle, avec un contrôle tous les
10 m**. Recherche faite avec Antigravity (pont #160 à #170) : **aucun outil existant** (GitHub, IGN, CEREMA) ne
recale un axe existant sur l'ortho ; les outils d'IA (FLAIR de l'IGN, SAM) donnent des surfaces et non un axe,
et demandent une carte graphique. L'outil est donc à écrire.

### Décisions de YannFR81 (2026-11-30)

| Question | Décision |
|---|---|
| Axe recherché | **Ligne médiane peinte**, de préférence ; à défaut milieu entre les lignes de rive, puis milieu entre les bords d'enrobé |
| Source qui donne l'axe | **Ortho HR 20 cm** (le marquage y montre la position exacte de la route) |
| Rôle du LiDAR HD | **Contrôle et secours seulement** : le marquage n'est pas lisible dans le LiDAR HD ; il donne les bords de chaussée par les cassures de pente du sol |
| Accès à l'ortho | **Dalles (tuiles) en ligne** du serveur IGN, lues à la demande autour de l'axe, rien enregistré sur le disque |
| Emplacement | **Nouvel onglet** de l'extension QGIS |
| Affichage | **Garder les deux axes et les superposer** : axe BD TOPO (rouge) et axe recalé (autre couleur) |
| Zones non fiables | **Rien n'est tracé pour l'axe recalé** (pas de remplissage par les voisins) ; à la place, **un point tous les 10 m sur l'axe BD TOPO** montre la zone non recalée |
| Axe du corridor | **Axe BD TOPO** (continu) ; l'axe recalé ne sert qu'à l'affichage et aux sorties |

Conséquence à connaître : l'axe recalé aura la précision de l'ortho, **0,5 à 1 m** selon le chantier (plus en
relief et près des raccords entre prises de vue). C'est bien mieux que les 2,5 m de la BD TOPO, sans être un
levé topographique.

### Entrée

- L'axe du tronçon déjà défini dans l'onglet « Tronçon » (fichier de tronçon ou « Mon axe »), en Lambert 93.
- Les dalles LiDAR HD locales du tronçon (déjà présentes pour l'extraction).
- Une connexion internet pour l'ortho. **Exception assumée au §5** (« l'extension ne télécharge rien ») : les
  tuiles d'ortho sont lues en mémoire et jamais enregistrées ; les dalles LiDAR restent lues en local seulement.

### Lecture de l'ortho

- Service WMTS de la Géoplateforme (`data.geopf.fr/wmts`), couche **`HR.ORTHOIMAGERY.ORTHOPHOTOS.L93`**, grille
  **Lambert 93** `2154_10cm_6_20`, **niveau 20 = 0,20 m par pixel** (vérifié dans le GetCapabilities le
  2026-11-30) : même système que le LiDAR et l'axe, aucune reprojection. Secours : couche
  `HR.ORTHOIMAGERY.ORTHOPHOTOS` en Web Mercator (`PM_6_19`, niveau 19 ≈ 0,21 m au sol dans le Tarn).
  **Couverture réelle du niveau 20 dans le Tarn à vérifier au premier essai.**
- Requêtes `GetTile` directes ; tuiles JPEG décodées en mémoire par Qt (aucune bibliothèque à ajouter) ; cache
  en mémoire (environ 200 tuiles, 40 Mo) pour ne demander chaque tuile qu'une fois ; **tout cache disque
  désactivé** (ni cache GDAL, ni cache réseau Qt sur disque).
- Réseau par les réglages de QGIS (proxy compris) ; limites d'usage de la Géoplateforme respectées (§13) ;
  arrêt propre avec message si le réseau ou le service manque.
- Date de prise de vue de l'ortho écrite dans le rapport quand le service la donne (une route refaite après la
  prise de vue ne peut pas être recalée).

### Principe

1. **Profils** perpendiculaires à l'axe BD TOPO **tous les 10 m** (pas réglable), sur une largeur de recherche
   de ± 3 × `precision_planimetrique` du tronçon (± 7,5 m pour 2,5 m ; au moins ± 6 m, au plus ± 15 m ; ± 10 m
   si la précision est inconnue).
2. **Recherche de la ligne médiane sur l'ortho** : la peinture est claire et peu colorée sur un enrobé sombre.
   Pour ne pas manquer les pointillés (ligne axiale courante T1 : traits de 3 m, vides de 10 m), chaque profil
   regarde une bande le long de la route d'environ **± 6 m** autour du profil, pas une seule ligne de pixels.
   Une peinture d'axe est **fine en travers et alignée dans le sens de la route** : ce test écarte passages
   piétons, flèches, écritures et tranchées rebouchées claires. On garde la ligne qui passe ce test la plus
   proche du milieu de la chaussée vue sur l'ortho.
3. **À défaut de ligne médiane** : deux lignes de rive trouvées → milieu ; sinon les deux bords d'enrobé sur
   l'ortho → milieu ; sinon les bords de chaussée du LiDAR → milieu.
4. **Contrôle par le LiDAR HD** : les bords de chaussée sont cherchés sur le même profil dans le sol (classes 2
   et 66) par cassure de pente (accotement, fossé, talus, bordure). Une ligne médiane trouvée trop loin du milieu
   de ces bords (seuil de départ 1,5 m, à régler à l'essai) est marquée douteuse.
5. **Note de confiance** pour chaque profil (contraste de la peinture, accord avec le LiDAR, accord avec les
   profils voisins).
6. **Lissage et rejet** : un profil est douteux s'il s'écarte de plus de 0,5 m (valeur de départ) de la droite
   joignant ses deux voisins à 10 m ; on compare ainsi à la **tendance locale**, car en virage l'axe BD TOPO
   coupe la courbe et le décalage peut changer vite sans erreur (seuil brut d'environ 1 m en courbe serrée, à
   régler à l'essai) ; les profils douteux sont écartés et **jamais remplacés** (décision YannFR81) : ils restent
   dans le tableau.
7. **Axe recalé** : les profils fiables qui se suivent (tous les 10 m) sont reliés en ligne ; l'axe recalé est
   donc **interrompu** là où il n'est pas fiable (une ligne par portion fiable). Une portion d'un seul profil
   isolé n'est pas tracée.
8. **Zones non fiables** : un **point tous les 10 m posé sur l'axe BD TOPO**, à l'abscisse de chaque profil non
   fiable, avec la raison (carrefour, ombre, pas de marquage, désaccord LiDAR…).

### Cas particuliers (signalés, jamais traités en silence)

- **Carrefours, giratoires, îlots, zones de tourne-à-gauche** : la ligne médiane n'est plus au centre ;
  profils marqués « carrefour », non recalés (points sur l'axe BD TOPO).
- **Double ligne continue ou ligne mixte** : milieu des deux traits.
- **Créneaux de dépassement, routes à 3 voies, zébras** : marquage complexe au centre, signalé comme les
  carrefours.
- **Ombres d'arbres, véhicules, marquage effacé** : note faible → recours aux lignes de rive ou au LiDAR ; sinon non recalé.
- **Ponts et sous-bois denses** : pas de LiDAR de sol fiable ; ortho seule, signalé.
- **Route sans marquage** (étroite) : milieu des bords, signalé dans le tableau pour chaque profil.
- **Longue zone sans aucun profil fiable** (plus de 100 m, valeur de départ) : listée dans le rapport.

### Onglet « Recalage de l'axe »

- Case **« Recaler l'axe sur la ligne médiane (ortho IGN 20 cm) »**, décochée par défaut.
- Réglages : pas des profils (10 m), largeur de recherche (automatique d'après la BD TOPO, ou en mètres).
- Bouton **« Recaler l'axe »** indépendant de l'extraction, pour voir le résultat sur la carte avant de lancer.
- Le corridor de l'extraction reste sur l'**axe BD TOPO** (décision YannFR81) : le recalage ne change pas
  l'extraction.

### Sorties (dans le dossier du tronçon)

| Fichier | Contenu |
|---|---|
| `axe_recale.gpkg` | couche **axe recalé** (portions fiables seulement) + couche **points recalés** tous les 10 m + couche **points non recalés** (sur l'axe BD TOPO, tous les 10 m, avec la raison) |
| `axe_recale.dxf` | mêmes trois éléments, chacun sur son calque, distincts du calque de l'axe BD TOPO |
| `axe_recale.kml` | axe recalé (portions fiables) et points non recalés, en WGS84, pour l'afficher dans cartes.gouv.fr |
| `decalages_axe.csv` | un profil par ligne : abscisse, X et Y BD TOPO, X et Y recalés (vides si non fiable), décalage (+ à droite), méthode (médiane / rives / enrobé / LiDAR / non recalé), note de confiance, raison |
| Rapport HTML | décalage moyen et maximal, part des profils par méthode, carte des écarts, points à vérifier à l'œil, écart ortho / LiDAR mesuré sur les parties droites |

Les couches sont ajoutées au projet QGIS, **superposées** : axe BD TOPO en rouge (comme aujourd'hui), axe recalé
d'une autre couleur (vert par défaut), points non recalés en orange sur l'axe BD TOPO.

### Essai de référence avant tout développement de l'onglet

- Tronçon **D81 (Tarn, mode clics, `D81_clics_20261129-2120.json`, environ 1,35 km, environ 135 profils)**.
- **YannFR81 relève sur l'ortho une dizaine de points de la ligne médiane** (dont un en courbe, un à l'ombre,
  un près d'un carrefour s'il y en a).
- L'essai est un script hors fenêtre ; il est réussi si l'outil retrouve ces points **à 20 cm près** (seuil
  validé par YannFR81) et signale bien les profils douteux. Un écart sur un point de référence = arrêt et
  analyse avant d'écrire l'onglet.
- Le même essai mesure l'écart entre la ligne médiane de l'ortho et le milieu des bords LiDAR.

### Hors périmètre

- Détection par IA (FLAIR, SAM) : écartée pour l'instant (carte graphique, pas de classe « route »).
- Recalage en altitude : l'axe recalé reste en plan ; le profil en long se fait comme aujourd'hui sur le MNT.
- Mise à jour de la BD TOPO à l'IGN (signalement possible par l'utilisateur, hors outil).

### Questions ouvertes pour YannFR81

1. ~~Axe du corridor~~ **Tranché : axe BD TOPO.** Axe recalé en sortie à part, superposé, rien de tracé là où il
   n'est pas fiable, points tous les 10 m sur l'axe BD TOPO à la place.
2. ~~Seuil de réussite de l'essai~~ **Tranché : 20 cm** (un pixel de l'ortho).
3. ~~Export KML~~ **Tranché : DXF et KML** (précisé par YannFR81) : `axe_recale.dxf` pour COVADIS, et
   `axe_recale.kml` pour **l'afficher dans cartes.gouv.fr** sur l'ortho IGN (portions fiables de l'axe recalé,
   points non recalés, en WGS84, module commun `kml.py` du §14). Import du KML dans cartes.gouv.fr à vérifier à
   l'essai.

**Toutes les questions du §16 sont tranchées.** Prochaine étape : YannFR81 relève une dizaine de points de la
ligne médiane sur la D81, puis essai de référence (script hors fenêtre).

Relecture Antigravity du 2026-11-30 (pont #172) intégrée : plancher de largeur, bande de ± 6 m pour les
pointillés T1, test d'alignement contre les faux blancs, contrôle du saut par rapport à la tendance locale,
créneaux et zébras, couche Lambert 93, cache disque désactivé.

## 17. Axe en plan fidèle et contrôle ARP, export LandXML (phase 4, demande YannFR81 du 2026-11-30)

> **Retiré le 2026-12-06 (décision YannFR81 : « ça fonctionne mal »).** Le bloc 3 de l’onglet « Recalage de l’axe »
> (axe en plan, diagnostic ARP, exports LandXML et DXF axe en plan) et les modules `axe_plan.py` / `landxml.py` sont
> supprimés ; le recalage (§16) et ses exports KML / DXF restent. Texte gardé pour mémoire.

But : transformer les points recalés (§16) en un **vrai axe en plan** — alignements droits, arcs, clothoïdes —
importable dans **COVADIS par LandXML**, et le contrôler selon l'**ARP** (Cerema, *Aménagement des routes
principales*, édition août 2022, résumé par Antigravity, pont #182 ; chiffres à revérifier dans le guide).

### Décision YannFR81 : axe fidèle

- L'axe **colle à la route existante** : écart à chaque point recalé fiable **≤ 0,20 m** (même seuil que l'essai).
- L'ARP sert de **diagnostic** : les éléments hors règles sont listés, jamais corrigés en déformant l'axe.

### Entrée

- Les points recalés fiables du §16 (ou des points cliqués par l'utilisateur, comme pour l'essai D81).
- Catégorie ARP choisie par l'utilisateur : **R1**, **R2** ou **artère 110 km/h** ; largeur des voies à basculer
  (3,50 / 3,25 / 3,00 m) pour le calcul des longueurs de clothoïde.

### Ajustement

1. Courbure estimée sur une **fenêtre lissée** (cercle local ou spline régularisée sur 50 à 70 m) : une dérivée
   seconde calculée point à point avec 10 à 20 cm de bruit découperait l'axe en trop d'éléments.
2. Découpage en zones droites, courbes et transitions ; premières valeurs des droites et cercles principaux.
3. **Ajustement global** de la chaîne d'éléments de bout en bout (point et cap de départ, puis longueurs de
   droites, rayons et longueurs d'arcs, longueurs de clothoïdes, A = √(R·L)) par moindres carrés : continuité de
   position, de direction et de courbure **garantie par construction**, et non par raccord après coup.
4. Courbes en S : deux clothoïdes de sens contraire directement enchaînées (rayon infini au point d'inflexion).
5. Contrôle : écart de chaque point fiable à l'axe ≤ 0,20 m ; sinon découpage plus fin, et signalement si
   l'écart persiste.
6. Les zones sans points fiables (carrefours, ombres, trous jusqu'à 55 m sur la D81…) sont franchies en gardant la
   tangence des deux côtés (tangentes prolongées jusqu'au sommet + arc, ou bi-arc), et **marquées « non
   contrôlé »** dans le tableau.

### Diagnostic ARP (rapport et tableau, rien n'est modifié)

Pour la catégorie choisie (valeurs ARP 2022 relevées par Antigravity) :

| Contrôle | Règle |
|---|---|
| Rayon minimal | R ≥ Rm (R1 240 m, R2 125 m, 110 km/h 400 m) |
| Dévers | R ≥ Rdn (400 m ; 650 m à 110 km/h) : toit 2,5 % ; sinon dévers calculé (2,5 % à Rdn → 7 % à Rm, linéaire en 1/R), pour information |
| Clothoïdes | présentes si R < 1,5 Rdn ; L ≥ max(2·l·\|Δd\| ; 6·R^0,4) en 2 voies (12·R^0,4 en 3 voies et 2 × 2 voies) ; en 2 voies avec rotation à l'axe, l = largeur d'une voie |
| Progressivité | 0,67 < R/R′ < 1,5 entre courbes successives si l'une est < 1,5 Rdn |
| Arc circulaire | ≥ 1/5 du développement de la courbe |
| Alignement entre courbes | même sens : ≥ 3 s × V85 toujours ; sens contraire : ≥ 3 s × V85, 2 s si une clothoïde, 0 pour un S à deux clothoïdes |
| Rayon en bout d'alignement | alignement 0,5–1 km : éviter R < 200 m ; > 1 km : éviter R < 300 m |

Chaque élément reçoit « conforme », « hors règle » (avec la règle et l'écart) ou « non contrôlé ».

### Sorties

| Fichier | Contenu |
|---|---|
| `axe_plan.xml` | **LandXML 1.2** : `<Alignment>` / `<CoordGeom>` avec `<Line>`, `<Spiral>` (clothoïde), `<Curve>` ; coordonnées Lambert 93 dans l'ordre **« Y X »** (Northing Easting) ; abscisse de départ 0 |
| `axe_plan.dxf` | axe dessiné (droites, arcs, clothoïdes en polylignes fines), calque distinct |
| `elements_axe.csv` | un élément par ligne : type, abscisses début / fin, longueur, rayon, A et L des clothoïdes, écart maxi aux points, diagnostic ARP |
| Rapport HTML | carte des éléments, diagnostic ARP, écarts aux points |

### Essai de référence

- D81 : les 110 points cliqués par YannFR81 le 2026-11-30 (tous sur la peinture, écart ≤ 0,10 m) : axe ajusté à
  0,20 m près partout, puis **import du LandXML dans COVADIS par YannFR81** (contrôle des éléments et du sens).

### Questions ouvertes pour YannFR81

1. ~~V85~~ **Tranché : plusieurs choix** dans l'onglet (liste : 80, 90, 110 km/h, ou valeur saisie), 90 km/h
   proposé d'office.
2. ~~Dévers~~ **Tranché : les deux.** Diagnostic de la géométrie en plan **et** du **dévers réel** : pente
   transversale de la chaussée mesurée sur le sol LiDAR (classes 2 et 66) à chaque profil de 10 m, comparée au
   dévers ARP attendu pour le rayon de l'élément (toit 2,5 % si R ≥ Rdn, sinon 2,5 → 7 % linéaire en 1/R,
   **plafonné à 7 %** si R < Rm ; sur une clothoïde, interpolé entre les deux éléments raccordés) ; écart
   signalé par élément ; colonnes « dévers mesuré » et « dévers ARP » dans `elements_axe.csv` et le tableau des
   profils. Mesure (relecture anti #186) : **deux demi-pentes séparées** (sinon un toit donne 0 %), en laissant
   ± 0,3 m autour de l'axe ; seulement **dans les voies** (de 0,3 m à la largeur de voie, ou bords LiDAR moins
   0,5 m), jamais sur bermes, bandes dérasées ni fossés ; ajustement **robuste** (médiane, RANSAC) ; points pris
   sur ± 2,5 m le long du profil ; diagnostic sur la **médiane par élément** (5 cm de bruit sur 3 m = 1,7 %).

Relecture Antigravity du 2026-11-30 (pont #185, #186) intégrée : chiffres ARP conformes au guide (tableaux 10 et
11) ; courbure lissée et ajustement global ; raccords tangents dans les trous ; S à deux clothoïdes ; règle des
alignements selon le sens ; dévers plafonné à 7 % ; mesure du dévers en deux demi-pentes. **LandXML** :
attributs calculés analytiquement à 6 décimales, `Start` d'un élément = `End` du précédent et abscisses
enchaînées ; angles en grades si `angleUnit="grads"` ; `rot` : `ccw` = virage à gauche, `cw` = à droite
(à confirmer au premier import COVADIS).

---

## 18. Rives, bords de chaussée, dévers bornés et profil en long LiDAR (réflexion — aucun développement avant retour COVADIS §17)

> **En attente (2026-12-06) :** le §17 a été retiré ; cette réflexion s’appuyait sur l’axe en plan et doit être revue.

### Préalable
Aucun développement de cette section ne démarre avant le retour de YannFR81 sur l'import COVADIS de `axe_plan.xml` (§17 : sens des virages, rayons, clothoïdes).

### Principe général
À partir de l'**axe recalé exact** (§16) pris comme origine transversale (`0 m`), extraire les bords de chaussée, les dévers par voie et le profil en long pour fournir à COVADIS l'ensemble de la géométrie existante de la route.

### 1. Rives peintes et bords de chaussée
- **Rives peintes (gauche et droite)** : détectées exclusivement sur l'**ortho 20 cm** (comme la ligne médiane), en recherchant séparément dans deux couloirs latéraux autour de l'axe recalé (par défaut `[-5,5 ; -1,8 m]` à gauche et `[+1,8 ; +5,5 m]` à droite pour une route à 2 voies ; **couloirs réglables** pour les 3 voies, 2 × 2 voies ou chaussées étroites < 5 m), avec bande longitudinale ± 6 m (couvrant aussi bien les lignes continues que les pointillés type T2 `3 m / 3,5 m` ou autres, **sans présupposer le type de marquage** : constaté sur l'ortho) et suivi continu **Viterbi** indépendant à gauche et à droite.
- **Zones sans rive peinte** : aucune géométrie inventée ni interpolée ; les profils sans rive peinte restent marqués « non détecté » (pas de tracé sur la couche rive). Pour la largeur et le dévers, repli possible sur le bord d'enrobé ortho s'il est fiable, sinon valeurs laissées vides.
- **Bords physiques de chaussée / plateforme** : détectés sur le sol LiDAR HD (`classes 2 + 66`, cassure de pente et/ou intensité à l'extérieur des rives). **Attention :** un décalage systématique entre l'ortho et le LiDAR ayant été mesuré (`~0,36 m` médian sur la D81), toute largeur mixte (rive ortho / bord LiDAR) doit être interprétée avec prudence et signalée comme telle dans le rapport.

### 2. Dévers gauche et droite bornés aux rives
- Remplace la fenêtre fixe `± 3,0 m` du §17 (susceptible de mordre sur l'accotement ou le fossé sur chaussée étroite).
- Mesure par **deux demi-pentes robustes** (gauche et droite) sur les points sol LiDAR (`classes 2 + 66`), strictement bornées entre l'axe recalé et chaque rive détectée (`[0,2 m ; |d_rive| - 0,2 m]`), ou à défaut jusqu'au bord d'enrobé fiable moins `0,2 m`. Jamais de mesure sur bermes ou fossés.

### 3. Profil en long sur l'axe recalé (LiDAR HD)
- **Altitude de la chaussée existante sur l'axe `Z(s)`** : médiane des points sol (`classes 2 + 66`) dans un rayon `~0,8 m` autour de `(x_recale, y_recale)` à chaque profil.
- **Abscisses rattachées à l'axe en plan §17** : dans LandXML, `<Profile>` étant enfant de `<Alignment>` (`axe_plan.xml`), chaque point est projeté sur **l'axe en plan ajusté (§17)** pour utiliser exactement son abscisse curviligne (`staStart` de l'`Alignment`), jamais celle de la polyligne recalée ni de l'axe BD TOPO.
- **Aucune altitude inventée** : exiger une densité minimale (`>= 5` points sol dans le rayon) ; en dessous, laisser `Z` vide. Signaler explicitement les **ponts (`classe 17`)** et les zones sous **végétation dense**.
- **Export LandXML 1.2 en deux temps (validé par YannFR81)** :
  1. **(a) D'abord — altitude brute fidèle de la chaussée** : `<Profile><ProfSurf>` contenant les points `(s, Z)` le long de l'axe en plan ;
  2. **(b) Ensuite — ligne rouge ajustée** : `<ProfAlign>` en pentes + raccordements paraboliques (`<PVI>` / `<ParaCurve>`) avec diagnostic ARP 2022 (déclivités, rayons saillants et rentrants).
  - Format exact accepté par COVADIS à confirmer par YannFR81 au premier import.

### Sorties prévues
| Fichier | Contenu |
|---|---|
| `rives_et_bords.dxf` / `.gpkg` | calques / couches `RIVE_GAUCHE`, `RIVE_DROITE`, `BORD_CHAUSSEE` |
| `profil_long_travers.csv` | `abscisse ; Z_axe ; larg_g ; larg_d ; devers_g ; devers_d ; source_largeur ; nb_pts_sol` |
| `axe_plan.xml` (enrichi) | `<Alignment>` avec `<CoordGeom>` + `<Profile>` (`<ProfSurf>`, puis `<ProfAlign>`) |
| Rapport HTML | largeurs, dévers G/D, couverture Z (ponts / couvert végétal), avertissement écart ortho/LiDAR |

### Essai de référence attendu
- Quelques points de rive cliqués par YannFR81 (seuil **`≤ 0,20 m`**) ;
- Si disponible, quelques altitudes connues (levé terrain ou repère NGF) pour contrôler le profil en long `Z(s)`.

