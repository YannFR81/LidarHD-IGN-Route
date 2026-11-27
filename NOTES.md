# Notes de suivi

## 2026-11-27 — Claude
- **Fait :** création du dépôt ; cahier des charges v0 (`CAHIER_DES_CHARGES.md`) issu de la discussion avec YannFR81.
- **Décidé :** extension QGIS avec une fenêtre ; délimitation route entière / communes / deux clics / axe
  utilisateur (PR en v2) ; sorties nuage LAZ sol, MNT GeoTIFF, courbes de niveau ; Lambert 93 ou CC44 au choix.
- **Vérifié sur la Géoplateforme :**
  - WFS `BDTOPO_V3:route_numerotee_ou_nommee` : filtre `numero='D84' AND gestionnaire='Tarn'` → 1 route
    (une autre D84 existe en Tarn-et-Garonne).
  - WFS `IGNF_LIDAR-HD_METADONNEE:metadata` : `url_npl`, `url_mnt`, `nombre_points`, `procede_classement`.
  - Serveur de téléchargement : requêtes Range acceptées (206 Partial Content).
  - Dalles du bloc JP (2022, édition 2025-04-09) : COPC LAS 1.4 format 6, compresseur LAZ 3, **sans Extra Bytes**
    (donc pas de `DTM_Marker`), WKT Lambert-93 sans système vertical, 22 à 43 M points par dalle.
- **Ajouté au cahier :** choix département → route → communes par listes déroulantes ; tableau des champs
  BD TOPO / ADMIN EXPRESS utilisés (vérifiés sur le WFS, 273 RD gérées par le Tarn).
- **Mode PR passé en v1 :** PR de la BD TOPO (`point_de_repere`, source CD81) ; RD84 Tarn = 60 PR sur
  4 sections, numérotation reprise à chaque section.
- **Dépôt GitHub :** `YannFR81/LidarHD-IGN-Route`, **privé tant que l'extension n'est pas aboutie**
  (décision YannFR81). Dossier local : `Documents\Projets\lidar-routes`.
- **Données locales :** 24 dalles RD84 Graulhet–Damiatte dans `D:\LidarHD` (4,3 Go).
- **En suspens :** installation QGIS / PDAL (OSGeo4W) en cours chez YannFR81 ; questions ouvertes §10 du cahier.
