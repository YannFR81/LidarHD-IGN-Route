# LiDAR Routes — cahier des charges (v0, à valider par YannFR81)

Extension QGIS qui extrait, autour d'une route départementale, le **nuage de points du sol** issu des dalles
LiDAR HD de l'IGN, et en tire un **MNT** et des **courbes de niveau**.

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

- Classes par défaut : **2 (sol) + 66 (points virtuels sous les ponts)**. Cochables : 9 (eau), 17 (tablier de pont),
  6 (bâti).
- Éclaircissement optionnel : un point par maille de X m (point le plus bas) — utile pour CivilCraft
  (500 000 points max par import) ou pour alléger.
- Contrôle de densité : carte des zones du corridor où la densité de sol est sous un seuil (bois denses, bâti),
  dans le rapport.

## 5. Sources de données

- Dalles nécessaires trouvées par le WFS `IGNF_LIDAR-HD_METADONNEE:metadata` (champs `url_npl`, `url_mnt`,
  `nombre_points`, `procede_classement`, dates de vol) : celles dont le carré de 1 km recoupe le corridor.
- **Aucun téléchargement par l'extension** (décision YannFR81 du 2026-11-28 : les serveurs IGN sont trop lents ;
  un essai de lecture à distance d'un carré de 200 m n'avait pas abouti en 5 min, contre 3 s en local).
  Les dalles sont lues **uniquement dans le dossier local** (ex. `D:\LidarHD`, sous-dossiers compris), champ
  obligatoire.
- **Dalles manquantes :** l'extension s'arrête, écrit `liens_dalles_manquantes.txt` (une URL par ligne, même
  format que le fichier de cartes.gouv.fr) dans le dossier de sortie, et affiche la liste. YannFR81 télécharge
  ces dalles avec son outil habituel, puis relance.
- Option « MNT IGN » : découper le MNT LiDAR HD 0,5 m déjà calculé par l'IGN au lieu de trianguler soi-même ;
  mêmes règles (dalles `LHD_FXX_XXXX_YYYY_MNT_*.tif` dans le dossier local, liens `url_mnt` si manquantes).

## 6. Sorties

Toutes dans un dossier par tronçon, nommé par défaut `RD84_<début>_<fin>_<date>` :

| Fichier | Format | Défaut |
|---|---|---|
| Nuage de sol | LAZ (COPC en option) | oui |
| MNT | GeoTIFF, pas 0,5 m (1 m en option) | oui |
| Courbes de niveau | GeoPackage + DXF, équidistance 1 m (maîtresses tous les 5 m) | oui |
| Axe et corridor | GeoPackage | toujours |
| Rapport | texte/HTML : dalles, dates de vol, procédé de classement, nombre de points, densité de sol, zones faibles | toujours |

Les couches produites sont ajoutées au projet QGIS ouvert.

## 7. Système de coordonnées

- **Lambert 93 (EPSG:2154)** ou **CC44 (EPSG:3944)**, au choix ; reprojection en fin de chaîne.
- Altitudes NGF-IGN69 : celles des dalles, aucune conversion.

## 8. Mises en garde affichées

- Classement IGN automatique non contrôlé (`IGN_AUTO_*`) : à vérifier sur profils avant usage en conception.
- MNT = grille interpolée : les ruptures nettes (bordures, fil d'eau) sont adoucies ; prévoir des lignes de rupture.

## 9. Hors périmètre v1

- Mode lot sur tout le réseau départemental (le moteur le permet, la liste des routes existe déjà ;
  l'interface viendra ensuite).
- Extraction automatique des lignes de rupture.
- Export direct LandXML / semis COVADIS (non retenu pour l'instant).

## 10. Questions ouvertes pour YannFR81

1. Valeurs par défaut ci-dessus (100 m, classes 2 + 66, MNT 0,5 m, courbes 1 m / 5 m, alerte PR à 15 m) : OK ?
2. Dossier de sortie par défaut ?
3. Faut-il publier l'extension (dépôt GitHub, catalogue QGIS) ou la garder pour usage personnel ?
