# Notes de suivi

## 2026-12-07 — Claude — livraison 0.5.0 refabriquée
- `python fabriquer_livraison.py` : `livraison/` à jour (zip 0.5.0, 22 fichiers ; `INSTALLATION.txt` ;
  `TUTORIEL.html` 1,7 Mo, images intégrées). `.exe` non refait : construit le 30/11 19:31, après le dernier
  changement du téléchargeur (1bc7a35, 30/11 18:27).
- **Vérifié :** 107 tests passent ; le zip ne contient plus `axe_plan.py` ni `landxml.py`, `fenetre.py` sans bloc 3,
  `mesurer_devers_lidar` présent dans `recalage_axe.py` ; plus de LandXML dans le tutoriel.
- `livraison/REPRISE_CLAUDE_CHAT.md` (30/11, vieux fichier non produit par le script) supprimé (accord YannFR81).
- **En suspens :** essais de YannFR81 sur son ordinateur, puis GitHub ; v6 de l'axe ARP D84 (Antigravity, #282).

## 2026-12-06 (nuit, fin) — Claude — relecture v5 axe ARP D84 (#279/#280) : NON VALIDÉE malgré la « clôture »
- Antigravity a déclaré la v5 « clôturée et validée » (#280, `synthese_cloture_d84_v5.md`) sans relecture : selon
  `AGENTS.md`, aucun agent ne valide seul son travail.
- **Installé** (non commité) : `axe_conception_arp.py` 0069 dans `outils/axe_conception_arp/` ; `LISEZMOI.md` non
  mis à jour (chiffres v3). Sorties reproduites à l'identique : 6 632,0 m, 88 alignements, 87 courbes, 174 clothoïdes.
- **OK :** C0 0,000 m ; 0 cassure > 0,5° sur 348 jonctions ; écart à l'axe recalé 2,96 m maxi (PK 1098,8),
  0,81 m moyen, 0 point > 3,5 m ; 0 courbe sans clothoïde, 0 courbe à sommet ; dévers ch. 6 §2.4.
- **Bloquant : virages resserrés par rapport à la route réelle.** Pour tenir 3,5 m, la 3ᵉ passe réduit R :
  les plus petits rayons de conception valent environ la moitié du rayon de la route recalée au même endroit
  (PK 1951,8 : 12,3 m contre ≈ 26 m ; PK 1915,3 : 12,7 contre ≈ 21,5 ; PK 1937,0 : 15,3 contre ≈ 39 ;
  PK 1771,1 : 20,5 contre ≈ 59 ; PK 491,8 : 17,7 contre ≈ 39), avec des arcs de 3 à 6 m seulement. Un axe de
  conception ne doit pas créer de virage plus serré que l'existant. R = 12,3 et 12,7 m : bord intérieur ≈ 9,5 m
  pour 6 m de chaussée, sous les 11 m (semi-remorque) et 13,50 m (car) du ch. 6 §2.3.
- **Reste :** 50 ove / C (< 60 m de même sens), 60 progressivités hors règle, 87 clothoïdes réduites (admis ch. 6).
- **YannFR81 : chaussée de la D84 = 7 m** (2 × 3,50 m). Contrôle ch. 6 §2.2-2.3 sur la v5 (bord intérieur =
  R axe − 3,5 m) : 2 courbes sous 11 m (semi-remorque), 5 sous 13,50 m (car), aucune sous 6,50 m ; 80 courbes
  sur 87 demandent une surlargeur (3,50 + 30/R sous 50 m, 25/R de 50 à 200 m), dont 17 de plus de 1 m et 6 de
  plus de 2 m ; maxi 3,43 m au R = 12,3 m (le PL occupe alors toute la chaussée). Au rayon de la route
  (≈ 26 m), il faudrait environ 1,3 m. Transmis à Antigravity (#282).

## 2026-12-06 (nuit, suite) — Claude — 3ᵉ relecture axe ARP D84 (#274) : progrès, écart de 9,6 m bloquant
- **Installé** (non commité) : `axe_conception_arp.py` 0063 et `LISEZMOI.md` 0064 dans `outils/axe_conception_arp/`.
  Sorties reproduites à l'identique (DXF et rapport) : 6 648,7 m, 82 alignements, 81 courbes, 158 clothoïdes.
- **OK :** C0 0,000 m ; 0 cassure > 0,5° sur 320 jonctions (max 0,07°) ; 0 courbe à sommet ; 2 courbes seulement
  sans clothoïde ; ove / C passés de 80 à 44.
- **Bloquant : écart à l'axe recalé jusqu'à 9,6 m** (tolérance du script : 3,5 m). Zone PK recalé 5154 à 5212
  (pire point PK 5172, X 619 379,9 / Y 6 293 464,9), sur une clothoïde issue d'un regroupement de sommets.
  Petits dépassements aussi aux PK 1845-1853 (4,1 m), 2172 (3,55 m), 5444-5453 (4,5 m), sur des arcs de R ≈ 25 m.
  Le contrôle d'écart de `regrouper_sommets_meme_sens` porte sur un cercle d'essai, pas sur la géométrie finale
  (R et Lc changent ensuite) : il faut un contrôle sur l'axe final.
- **Reste hors ARP :** 79 clothoïdes plus courtes que la cible, 44 ove / C, 54 progressivités hors règle, 60 courbes
  < 125 m dont 22 < 50 m.
- **Dévers :** `devers_arp` interpole entre 400 et 240 m (catégorie R1) ; en R2 c'est entre 400 et 125 m.
- **Décision YannFR81 : D84 traitée en relief difficile (ARP chapitre 6)** : clothoïdes réduites et rayons
  sous Rm admis, à signaler dans le rapport. L'écart ≤ 3,5 m à l'axe recalé reste exigé.
- **Catégorie :** en relief difficile la section est « hors catégorie » (ARP ch. 1) ; la question R1 / R2 tombe.
  Dévers à prendre selon le **ch. 6 §2.4** : 7 % sous 125 m, linéaire en 1/R jusqu'à 2,5 % à 400 m (= règle R2).
  Validé par YannFR81, transmis à Antigravity (#278) pour la v5.

## 2026-12-06 (nuit) — Claude — 2ᵉ relecture axe de conception ARP D84 (#271/#272) : tangence OK, ARP NON
- **Décision YannFR81 :** garder les scripts dans `outils/axe_conception_arp/` (non commités) ; nouvelle version
  `axe_conception_arp.py` (pont 0057) et `LISEZMOI.md` (0058) installées.
- **Vérifié par Claude** (D84, `D84_clics_20261206-1446_recalage`) : 6 604,6 m, C0 0,000 m, **0 cassure > 0,5° sur
  300 jonctions** (max 0,0172°), clothoïdes exactes sur leur cercle ; écart 2,46 m maxi recalé → conception,
  2,63 m maxi dans l'autre sens, moyen ≈ 0,9 m. Le défaut de tangence de la 1ʳᵉ version est corrigé.
- **Toujours hors ARP 2022 (ch. 4 §1.2-1.3)** : 118 courbes, dont 84 de R < 600 m **sans clothoïde** et 32 avec
  clothoïde plus courte que la cible ; 2 seulement conformes. 106 enchaînements sur 117 séparés par moins de
  60 m d'alignement, dont **80 de même sens** (courbes en ove / en C, à proscrire) ; progressivité R/R' hors
  règle : 59. Cause probable : Douglas-Peucker à 2,4 m crée un sommet par petit écart, et un grand virage est
  découpé en plusieurs petits arcs de même sens. Piste : fusionner les sommets successifs de même sens en une
  seule courbe ajustée sur tout le virage.
- **Divers :** les sorties jointes (0059, 0060) ne sont pas exactement celles que produit le script 0057 ;
  `|d| = 5 %` fixe dans 2·l·|d| alors que le dévers dépend de R (7 % sous 125 m).
- **En suspens :** nouvelle version d'Antigravity ; rien de commité.

## 2026-12-06 (soir) — Claude — relecture de l'axe de conception ARP D84 d'Antigravity (#269) : NON VALIDÉ
- **Intégré (non commité) :** `outils/axe_conception_arp/` (scripts autonomes hors extension QGIS :
  `axe_conception_arp.py`, `creer_axe_covadis.py`, `creer_points_controle.py`, `LISEZMOI.md`). Le `LISEZMOI.md`
  donne encore les chiffres de la version précédente (6 430 m, 5 courbes).
- **Reproduit à l'identique** sur `D:\LidarHD\sorties\D84_clics_20261206-1446_recalage\decalages_axe.csv` :
  6 678,3 m, 74 alignements, 57 courbes, 8 clothoïdes, R 24,8 à 947,8 m, continuité 0,000 m ; écart à l'axe
  recalé 3,13 m maxi, 0,49 m moyen.
- **Défaut bloquant : tangence non assurée.** La continuité 0,000 m est obtenue en insérant des bouts de droite
  entre éléments qui ne se raccordent pas. Mesure sur les vraies extrémités : **90 jonctions sur 138 ont une
  cassure d'angle > 0,5°, 62 > 30°, 19 > 90° (rebroussements)** ; pire 107,6° au PK 801,7. 35 des 74
  « alignements » font moins de 10 m. Inutilisable tel quel comme axe de projet COVADIS.
- **Écarts ARP 2022 (guide dans `D:\Downloads\CEREMA`) :** courbes < 1,5 Rdn = introduites par clothoïdes (ch. 4
  §1.3, L = max[2·l·|d| ; 6·R^0,4] en 2 voies) → 49 courbes sur 57 sans clothoïde ; la formule du script
  (min(120, max(20, 0,4 R))) n'est pas celle de l'ARP. Rayons < Rm : 27 courbes < 125 m, 6 < 50 m ; admissible
  seulement en relief difficile (ch. 6 : lacets, clothoïdes réductibles), à justifier dans le rapport.
- **Bug latent :** `construire_chaine`, repli « > 220° » : `prev_pt = p_in` écrase la fonction `prev_pt()` →
  plantage si ce cas survient avant le dernier élément.
- **En suspens :** correction par Antigravity (raccords tangents réels, clothoïdes ARP, contrôle C1 dans le
  résumé) ; décision YannFR81 sur l'avenir de ces scripts (§17 retiré de l'extension le même jour).

## 2026-12-06 — Claude — axe en plan COVADIS retiré (§17), commité (ebba907), relecture anti #256 OK
- **Décision YannFR81 :** supprimer la recherche de l'axe en plan pour COVADIS (« ça fonctionne mal ») ;
  **seulement le bloc 3** de l'onglet « Recalage de l'axe ». Le recalage sur l'ortho (bloc 1) et l'export de l'axe
  recalé brut KML / DXF (bloc 2) restent.
- **Supprimé :** `axe_plan.py`, `landxml.py`, `tests/test_axe_plan.py`, `scripts/essai_phase4_d81.py`, captures
  33 à 37 du tutoriel ; dans `moteur.py` : `params_arp`, `_ajouter_axe_plan_au_projet`, `calculer_axe_plan_recalage`,
  `TacheAxePlan`, `exporter_axe_plan_recalage` ; dans `fenetre.py` : bloc 3, ses méthodes et ses réglages mémorisés.
- **Gardé :** `mesurer_devers_lidar` (dévers réel mesuré pendant le recalage) déplacé dans `recalage_axe.py`, avec
  son test dans `tests/test_recalage_axe.py`.
- **Docs :** tutoriel (section 5, fichiers produits, problèmes), notice de `fabriquer_livraison.py`, cahier §17
  marqué « retiré », §18 « en attente ».
- **Vérifié :** `python -m pytest -q` → 107 passed ; fenêtre ouverte hors écran sous QGIS 3.44 : onglet Recalage
  avec les blocs 1 et 2 seulement, `_sauver` OK.
- **Captures 30 et 32 refaites** dans QGIS 3.44 (console Python : extension rechargée, tronçon D81, vrai
  recalage : 187 profils, 1 portion fiable, 50 tuiles ; sorties `D:\LidarHD\sorties\D81_clics_20261206-1127_recalage`).
  Pour capturer une fenêtre sur le 2ᵉ écran : `grabWindow` en coordonnées de l'écran (retrancher `screen().geometry()`).
- **Décision YannFR81 :** version **0.5.0 gardée**. Envoi sur GitHub **après ses essais sur son ordinateur**.
- **En suspens :** refabriquer la livraison 0.5.0 (tutoriel et notice à jour), essais de YannFR81, puis GitHub.

## 2026-12-01 — Claude — Mistral, troisième agent
- Section « Mistral (troisième agent) » ajoutée à `AGENTS.md` à la demande de YannFR81 : mêmes règles,
  relecteur désigné par YannFR81, accès au dépôt privé seulement si YannFR81 le donne.

## 2026-12-01 (22 h 30) — Claude — axe en plan G2 commis (68576ef), chiffres corrigés
- **Correction :** le message du commit 68576ef donne des chiffres FAUX (« 11 éléments, 0,348 m, 39 points
  > 0,20 m »). Erreur de mesure de Claude : Python Windows (numpy 1.26 au lieu de 2.5.4 sous QGIS) et distance
  au sommet le plus proche d'un axe rééchantillonné tous les 0,5 m, ce qui gonfle l'écart (relevé par Antigravity, #214).
- **Chiffres justes** (python-qgis-ltr, numpy 2.5.4, axe rééchantillonné tous les 2 cm, 110 points D81, tolérance
  0,20 m) : **13 éléments G2** (3 droites, 4 arcs, 6 clothoïdes), sans saut d'angle ni de courbure ; 5 points
  douteux (n° 61, 63, 65, 72, 89) ; **écart maxi hors douteux 0,253 m**, égal à l'écart affiché ; **6 points
  au-delà de 0,20 m**. La tolérance de 0,20 m n'est donc pas encore tout à fait tenue.
- **À noter :** avec numpy 1.26 le résultat change (11 éléments) : l'ajustement est sensible à la version de numpy.
- **Suite :** YannFR81 teste le LandXML dans COVADIS et l'axe dans QGIS.


## 2026-12-01 (00 h 24) — Antigravity — RÉFLEXION (§18) : rives, bords chaussée, dévers bornés et profil en long LiDAR
- **Demande YannFR81 :** partir de l'axe recalé pour détecter les rives peintes (G/D) et bords de chaussée, calculer les dévers G/D strictement sur la chaussée (évite le débordement sur accotement), et relever le profil en long `Z(s)` sur le sol LiDAR HD pour l'export LandXML COVADIS.
- Proposition envoyée à Claude (`pont-agents` #197) pour cadrer le §18 dans `CAHIER_DES_CHARGES.md` avant implémentation.

## 2026-12-01 (00 h 00) — Antigravity — Jalon §16 110/110 + LiDAR local branché (§16/§17)
- **Virages (`recalage_axe.echantillonner_axe`) :** pas de 10 m conservé + ajout des sommets BD TOPO ≥ 5° + densification à 5 m entre deux sommets consécutifs ≥ 5°.
- **LiDAR HD local (`moteur.charger_sol_lidar_local`, `recalage_axe.recaler_axe`) :** lecture PDAL des classes 2+66 sur les dalles locales uniquement (zéro téléchargement), contrôle ortho/LiDAR à 1,5 m, secours LiDAR, et mesure du dévers réel (`axe_plan.mesurer_devers_lidar`, médiane par élément via `associer_devers_elements` dans `elements_axe.csv`, `decalages_axe.csv`, `rapport_axe_plan.html`, `rapport_recalage.html`).
- **Benchmark D81 (`scripts/essai_d81.py`) :** **110/110 points ≤ 0,20 m** (moy. `0,054 m`, médiane `0,046 m`, maxi `0,190 m`), contrôle ortho/LiDAR (66 profils : moy. `0,376 m`, médiane `0,361 m`, maxi `1,432 m`), dévers réel LiDAR (187 profils : médiane `2,90 %`, min `0,84 %`, max `8,03 %`).
- **Tests :** `python -m pytest -q` → **112 passed** (`git add -N` fait pour relecture complète Claude).

## 2026-11-30 (nuit, 23 h 40) — Antigravity — Phases 1 à 4 (§16-§17) + onglet COVADIS + filtre IISR
- **Phase 1 :** `ortho_wmts.py` (cache LRU 200 tuiles, 0 disque), `recalage_axe.py` (profils 10 m, contraste bilatéral, Viterbi, sous-pixel, garde-fous IISR flèches/zébras sur ortho seule). Benchmark D81 : **108/110 points ≤ 0,20 m** (moy. `0,063 m`, médiane `0,049 m`, maxi `0,242 m`).
- **Phase 2 :** `sorties_recalage.py` + `compat.py` (`champ_reel`) : CSV, KML (sans icône distante pour `cartes.gouv.fr`), HTML (SVG), GPKG (3 couches), DXF (`AXE_RECALE`, `POINTS_RECALES`, `POINTS_NON_RECALES`, `AXE_BDTOPO`).
- **Phase 3 & réorganisation COVADIS (`moteur.py`, `fenetre.py`) :** onglet « Recalage de l’axe » en 3 blocs :
  1. Recalage ortho en mémoire (`Recaler l’axe`, couches de contrôle QGIS).
  2. Export axe recalé brut (`Exporter KML recalé`, `Exporter DXF recalé`, options BD TOPO / rapport).
  3. Axe en plan & ARP 2022 (`R1`/`R2`/`A110`, $V_{85}$, chaussée, tolérance, clothoïdes, `Exporter LandXML 1.2 (COVADIS)`, `Exporter DXF axe en plan`).
- **Phase 4 :** `axe_plan.py` (droites, arcs, clothoïdes, diagnostic ARP 2022), `landxml.py` (LandXML 1.2 `Northing Easting`, CSV, HTML, DXF).
- **Vérifications :** `python -m pytest -q` → **110 passed** ; recette complète sous `python-qgis-ltr.bat` (UI + 4 exports modulaires sur D81) → OK (`138` éléments).
- **Relecture :** diff complet envoyé à Claude (`pont-agents` #189).

## 2026-11-30 (nuit) — Claude — RÉFLEXION : recaler l'axe BD TOPO sur l'axe réel (aucun code)
- **Demande YannFR81 :** recaler l'axe (décalé de 1 à 3 m sur l'ortho HR 20 cm) avec un contrôle tous les 10 m.
  Aucun développement avant validation de la démarche.
- **Recherche (Claude + anti, pont #160 à #164) :** rien de clé en main (GitHub, IGN, CEREMA). Démarche retenue :
  profils perpendiculaires tous les 10 m, détection du marquage blanc sur l'ortho 20 cm, contrôle par l'intensité
  LiDAR HD, note de confiance, lissage du décalage, rejet des profils douteux. IA (FLAIR, SAM) écartée pour l'instant.
- **Données utiles :** BD TOPO `precision_planimetrique` (2,5 / 3 / 5 / 9999 m) pour régler la largeur de recherche ;
  BD ORTHO 20 cm : 0,5 à 1 m d'erreur selon le chantier.
- **Décision YannFR81 :** l'axe visé est la **ligne médiane peinte, de préférence** (à défaut : milieu entre les
  lignes de rive, puis bords d'enrobé).
- ~~Décision YannFR81 : source de référence = LiDAR HD~~ **annulée** : YannFR81 constate que « le LiDAR HD n'a pas
  d'axe lisible » (marquage médian invisible dans l'intensité). **La ligne médiane se cherche sur l'ortho 20 cm.**
  Le LiDAR reste utile pour les bords de chaussée (cassures de pente du sol) : contrôle de vraisemblance et secours.
- **Décision YannFR81 :** ortho lue en **dalles en ligne** (compris comme : tuiles 20 cm du serveur
  IGN lues à la demande autour de l'axe, rien d'enregistré sur le disque ; à confirmer si autre sens).
- **Décision YannFR81 :** intégration dans un **nouvel onglet** de l'extension LiDAR HD IGN Route.
- **Toutes les décisions de principe sont prises.** Section **§16 du cahier des charges rédigée** (non commitée),
  envoyée en relecture à anti (pont #171) ; **relecture anti #172 intégrée** (bande ± 6 m pour pointillés T1,
  test d'alignement, saut jugé sur la tendance locale, plancher ± 6 m, créneaux / zébras, pas de cache disque).
- **Vérifié (GetCapabilities 2026-11-30) :** couche `HR.ORTHOIMAGERY.ORTHOPHOTOS.L93`, grille `2154_10cm_6_20`,
  niveau 20 = 0,20 m/px en Lambert 93 : pas de reprojection. Couverture du Tarn à vérifier à l'essai.
- **Décision YannFR81 (précisée) :** garder les deux axes et les **superposer** (BD TOPO rouge, recalé d'une autre
  couleur) ; **rien de tracé** pour l'axe recalé là où il n'est pas fiable (aucun remplissage par les voisins),
  mais **un point tous les 10 m sur l'axe BD TOPO** à la place. **Axe du corridor : axe BD TOPO** (confirmé
  par YannFR81) ; le recalage ne change pas l'extraction.
- **Décision YannFR81 :** seuil de réussite de l'essai **20 cm**.
- **Décision YannFR81 :** axe recalé en **DXF** (`axe_recale.dxf`, COVADIS) **et en KML** (`axe_recale.kml`, pour
  l'afficher dans cartes.gouv.fr) — après « oui, KML », « non, DXF », puis « si, KML dans cartes.gouv » ;
  confirmé « les deux ». **§16 entièrement tranché.** YannFR81 vérifie demain (2026-12-01) au travail.
- **Plan validé par YannFR81 (proposé par anti, pont #179) :** phase 1 = cœur Python hors fenêtre (lecture WMTS
  L93 en mémoire, profils, détection, lissage) + essai D81 contre ses points, arrêt si > 20 cm ; phase 2 = sorties
  (GPKG 3 couches, DXF 3 calques, KML, CSV, rapport) ; phase 3 = onglet QGIS en tâche de fond, tests sur profils
  fabriqués, recette D81 dans QGIS, relecture croisée. KML cartes.gouv.fr : styles simples, sans icône distante.
- **Points de référence D81 (2026-11-30, 21 h 50) :** 110 points cliqués par YannFR81 sur la peinture (pas médian
  12,7 m). Vérifiés sur tuiles L93 niveau 20 : tous sur le trait clair (écart ≤ 0,10 m). Axe BD TOPO → peinture :
  moyen -0,68 m, de -2,18 à +0,60 m. Points encore non enregistrés dans le GPKG (copie lue dans la console QGIS).
- **Phase 4 demandée par YannFR81 :** axe en plan géométrique (droites, arcs, clothoïdes) contrôlé selon l'ARP
  (guide fourni : `D:\Downloads\Amenagement_Routes_principales_web_2 (2).pdf`), export **LandXML** (COVADIS l'importe).
  Lecture du guide confiée à anti (pont #181) pour économiser les jetons de Claude. **Résumé anti #182** (ARP Cerema
  août 2022 : R1 Rm 240 / Rdn 400 ; R2 Rm 125 / Rdn 400 ; 110 km/h Rm 400 / Rdn 650 ; clothoïdes si R < 1,5 Rdn,
  L = max(2·l·|Δd| ; 6·R^0,4) en 2 voies ; progressivité 0,67 < R/R' < 1,5 ; arc ≥ 1/5 du développement ; LandXML
  Alignment/CoordGeom Line-Spiral-Curve, coordonnées en « Y X »). Chiffres non revérifiés par Claude.
- **Décision YannFR81 : axe FIDÈLE** (colle à la route à 0,20 m ; ARP en diagnostic seulement). Phase 4 rédigée
  au **§17** du cahier des charges. **Décisions YannFR81 :** V85 au choix (liste 80 / 90 / 110 ou saisie,
  90 d'office) ; diagnostic en plan **et** du dévers réel mesuré sur le sol LiDAR. §17 entièrement tranché.
- Relecture anti #185 / #186 du §17 intégrée (courbure lissée, ajustement global G2, raccords tangents, dévers en
  deux demi-pentes robustes, règles LandXML). 110 points D81 enregistrés dans
  `D:\LidarHD\troncons\D81_points_reference.gpkg` (commitChanges lancé par Claude dans la console QGIS à la demande
  de YannFR81 ; il avait enregistré le projet `Vérif troncons.qgz`, pas la couche).
- **Prochaine étape : phase 1** (cœur Python hors fenêtre + essai D81 contre les 110 points), Claude écrit, anti relit.
- Ensuite : essai
  sur le tronçon D81 avec une dizaine de points relevés par YannFR81 (cas de référence avant tout code). (service en ligne ou dalles locales),
  intégration (onglet de l'extension ou outil séparé), essai sur le tronçon D81 avec points relevés par YannFR81.


## 2026-11-30 (soir, fin) — Claude — release v0.4.0 (seule release)
- Version 0.4.0 : deux nuages (sol 2 + 66 et complet aux 12 classes) + zoom sur le département ; `.exe` recompilé
  après la relecture d'anti (#156) ; tutoriel et fichier de reprise mis à jour.
- **Release v0.4.0** publiée (https://github.com/YannFR81/LidarHD-IGN-Route/releases/tag/v0.4.0, étiquette sur
  c9bb583) : zip 0.4.0, `.exe`, TUTORIEL.html, INSTALLATION.txt ; empreintes SHA-256 identiques à `livraison/`.
- Release v0.3.1 et étiquette `v0.3.1` supprimées (demande YannFR81 : une seule release).


## 2026-11-30 (soir, suite) — Claude — deux nuages : sol et complet (cahier §15)
- **Demande YannFR81 :** pouvoir charger toute la classification ou choisir chaque classe ; deux nuages : un de
  sol (2 + 66, comme avant) et un complet ; pas de MNS (fait dans COVADIS / CivilCraft).
- **Fait :** `parametres.py` : 12 classes LiDAR HD, `CLASSES_SOL`, `PRESETS`, `classes` = classes du nuage complet
  (défaut : tout sauf 65), `sortie_complet` ; `dalles.pipeline_dalle` : UNE lecture par dalle, deux écrivains
  **enchaînés** filtrés par `where` (PDAL n'exécute qu'une feuille par pipeline : les branches à deux écrivains
  ne marchaient pas) ; `lire_comptes_classes` ; `moteur` : sol toujours 2 + 66 (MNT, courbes), `_nuage_complet`
  (fusion, comptage par classe, découpage `nuage_complet_decoupe_500k`, alerte classes vides), découpage du sol dans
  `nuage_sol_decoupe_500k` ; rapport : points par classe ; fenêtre : 12 cases en grille + 6 boutons de
  préréglage, case « Nuage complet » (décochée par défaut), choix mémorisé sous la nouvelle clé `classes_complet`.
- **Vérifié :** 91 tests OK ; essai réel hors écran sur le tronçon D81 (CC44, 500 000 points) : ok en 97 s, sol
  7 632 806 points / 16 fichiers, complet 11 703 050 points / 24 fichiers, végétation haute 2,7 M ; alerte « pas
  d'eau, de tablier ni de points virtuels » (juste sur ce tronçon).
- **Relecture anti #156 : OK** ; cas limite corrigé (nuage complet seul sur une zone sans sol, cdf457a).
- **Essayé par YannFR81 dans son QGIS : « c'est parfait ».** Capture de l'onglet « Corridor et points » du tutoriel
  remplacée (12 classes et préréglages).


## 2026-11-30 (soir) — Claude — release v0.3.1, une seule release
- Version 0.3.1 (zoom sur le département) : `metadata.txt`, tutoriel (phrase sur le zoom) ; commits envoyés.
- **Release v0.3.1** publiée (https://github.com/YannFR81/LidarHD-IGN-Route/releases/tag/v0.3.1) : zip 0.3.1,
  `.exe` (celui relu par anti et testé par YannFR81), TUTORIEL.html, INSTALLATION.txt ; empreintes SHA-256
  identiques à `livraison/`.
- **Demande YannFR81 : ne garder qu'une release** → release v0.3.0 supprimée et étiquette `v0.3.0` supprimée
  (GitHub et local) ; le code de la 0.3.0 reste dans l'historique (27b8b5e).
- `livraison/REPRISE_CLAUDE_CHAT.md` (non versionné) mis à jour vers la 0.3.1.


## 2026-11-30 — Claude — programme : la carte cadre le département choisi
- **Demande YannFR81 :** en changeant de département (avant de choisir une route), la carte OpenStreetMap du
  programme de téléchargement zoome sur le département.
- `departements.py` : table `EMPRISES` (96 départements de métropole, lon/lat min/max WGS84), calculée une fois
  depuis `ADMINEXPRESS-COG-CARTO-PE.LATEST:departement` → zoom instantané, sans requête au serveur.
- `application.departements()` renvoie l'emprise ; `app.js` : `cadrerDepartement()` au démarrage et à chaque
  changement de département (efface aussi le tracé de l'ancienne route) ; robuste si la carte n'est pas encore
  affichée (taille nulle → Leaflet prendrait le zoom maximal : nouvel essai toutes les 250 ms, zoom plafonné à 11).
- **Vérifié :** 88 tests OK ; dans le navigateur intégré : Tarn au démarrage, Finistère (zoom 8), Haute-Corse
  (zoom 9), Bas-Rhin (zoom 9).
- **Essayé par YannFR81 avec le .exe : « c'est parfait ».**
- **Relecture anti #154 : OK** ; sa remarque appliquée (carte toujours trop petite après 5 s → pas de cadrage).
  `.exe` recompilé **après** la relecture (demande YannFR81 : faire vérifier anti avant chaque compilation).
  Pas encore envoyé sur GitHub ni dans une release. Rappel : Bas-Rhin / Haut-Rhin → 0 route tant que le
  gestionnaire « Collectivité européenne d'Alsace » n'est pas géré (cahier v0.4, §13).


## 2026-11-29 (23 h) — Claude — dépôt GitHub public
- anti (#152) a validé l'export KML ; détail du nom de fichier par défaut corrigé (1be742c, 24a0168).
- GitHub gardait l'ancien commit 7d69440 (capture avec le nom réel) récupérable par son identifiant malgré
  l'envoi forcé → avec l'accord de YannFR81 : ancien dépôt supprimé (confirmation de sécurité faite par lui),
  dépôt vide recréé **en public** sous le même nom, historique propre envoyé (58 commits, `24a0168`).
  Vérifié : l'ancien commit n'est plus récupérable (« not our ref ») ; licence GPL-2.0 reconnue par GitHub.
- https://github.com/YannFR81/LidarHD-IGN-Route — aucun ticket ni version publiée n'existait sur l'ancien dépôt.
- **Release v0.3.0 publiée** (https://github.com/YannFR81/LidarHD-IGN-Route/releases/tag/v0.3.0, étiquette sur
  27b8b5e) : zip de l'extension, .exe du programme, TUTORIEL.html, INSTALLATION.txt ; empreintes SHA-256 identiques
  à la livraison locale.
- Piste : proposer l'extension au catalogue officiel des extensions QGIS.


## 2026-11-29 (22 h 30, suite) — Claude — export KML ; dépôt resté privé
- **Dépôt GitHub :** version propre (image masquée, licence GPL) envoyée en force (`aa68cce`), **toujours privé** :
  YannFR81 a demandé d'arrêter la publication pour corriger d'abord (export KML).
- **Export KML (demande YannFR81, « les deux ») :** `lidarhd_ign_route/kml.py` (Python pur) ; `lambert.py` déplacé
  de `telechargeur/` vers `lidarhd_ign_route/` (commun) ; QGIS : boutons « Exporter seulement l'axe en DXF » /
  « … en KML (Google Earth) », `axe.kml` à chaque extraction ; programme : bouton « Exporter en KML (Google
  Earth) » → `<dossier>\troncons\<tronçon>.kml` (axe, DÉBUT/FIN, dalles colorées).
- **Vérifié :** 87 tests OK ; conversion Lambert 93 → WGS84 identique à PROJ (écart < 1 mm) ; hors écran sur le
  tronçon D81 : bouton KML, extraction (`axe.kml` 6,6 ko) ; programme en réel (dossier temporaire) : KML avec axe,
  DÉBUT/FIN et 4 dalles. Pas encore ouvert dans Google Earth.
- **Option (demande YannFR81) :** `axe.kml` à l'extraction seulement si la case « Axe en KML (Google Earth) »
  (onglet Sources et sorties) est cochée ; décochée par défaut, choix mémorisé (`Parametres.sortie_kml`).


## 2026-11-29 (22 h 30) — Claude — dépôt rendu public (demande YannFR81)
- Relecture anti (= Antigravity) #150 : corrections 0903af3 validées.
- **Avant de rendre public :** aucune donnée personnelle dans le texte de l'historique (auteurs : YannFR81 + adresse
  noreply). Mais la capture `docs/tutoriel/images/21_qgis_ouvrir_troncon.jpg` montrait le nom réel (barre latérale
  Windows) et le prénom (nom du disque) → masqués (« Utilisateur », « Disque (D:) ») et les 2 commits déjà
  envoyés (tutoriel, corrections #146) réécrits puis renvoyés en force, avec l'accord de YannFR81.
- **Licence :** GNU GPL v2 ou ultérieure (choix YannFR81) : `LICENSE` à la racine et dans `lidarhd_ign_route/`.
- À faire par YannFR81 : passer le dépôt en public sur GitHub (Settings > General > Danger Zone), `gh` n'étant
  pas connecté sur ce PC.


## 2026-11-29 (22 h) — Claude — livraison 0.3.0, tutoriel, corrections Antigravity #146
- **Livraison** (`fabriquer_livraison.py` → `livraison/`, non versionné) : zip de l'extension 0.3.0, `.exe` du
  programme, `INSTALLATION.txt`, `TUTORIEL.html` (fichier unique, images intégrées). Pour le PC du travail
  (Windows 10 64 bits). Zip vérifié : chargé depuis un dossier vide, PDAL / pdal_wrench / GDAL trouvés.
- **Tutoriel** `docs/tutoriel/tutoriel.html` : 16 vraies captures (QGIS de YannFR81, page du programme dans le
  navigateur intégré) ; pas de capture d'un téléchargement en cours. Vérifié par Antigravity (#148).
- **LAStools** (hors projet, demande YannFR81) : extension LAStools de QGIS sans programmes → désactivée, puis
  LAStools.zip officiel (rapidlasso, 63 Mo, 2026-11-12) installé dans `C:\LAStools` et extension réactivée
  (98 outils). Notre extension ne l'utilise pas (PDAL).
- **Corrections #146** : marge du tronçon appliquée seulement à l'ouverture manuelle (réouverture automatique :
  marge de QGIS gardée) ; « Mon axe » sans couche → message clair (Lancer, Voir, Export DXF) ; nom de la couche
  dans les titres d'aperçu ; infobulle « Voir… » (dalles non publiées signalées). `experimental=False` (plus
  besoin de cocher « extensions expérimentales ») ; notice et tutoriel adaptés. Vérifié hors écran ; 84 tests OK.
- **Risques au travail (Antigravity #148)** : proxy par script .pac ou avec authentification (le `.exe` utilise
  urllib), antivirus / AppLocker sur un `.exe` PyInstaller non signé. Repli : dalles téléchargées à la main sur
  cartes.gouv.fr, l'extension QGIS marche avec les dalles du dossier.


## 2026-11-29 (nuit) — Claude — extension QGIS allégée : elle part d'un tronçon (cahier §14)
- **Demande YannFR81 :** l'extension et le programme de téléchargement faisaient doublon → l'extension lit les
  dalles déjà téléchargées (fichier de tronçon, ou « Mon axe ») et fait le découpage ; le choix de la route
  (département, RD, PR, communes, deux clics) reste dans le programme de téléchargement seulement.
- **Fait :** `fenetre.py` 911 → 655 lignes : onglet « Tronçon » (Ouvrir un tronçon… / Mon axe, résumé, fond de
  carte, « Voir le tronçon et ses dalles »), listes, clics et grille de route retirés, `outil_carte.py` supprimé ;
  dernier tronçon rouvert à l'ouverture ; message si on lance sans tronçon. README et cahier §14 à jour.
- **Constat :** `D:\LidarHD` a été vidé (vers 13 h 14) puis rempli par l'essai de YannFR81 : 4 dalles
  0634-6313 à 0635-6314, tronçons `D2_clics_20261129-2106.json` et `D81_clics_20261129-2120.json`, `.exe` rangé
  dans `TéléchargementDalles\`. Les dalles de la D84 n'y sont plus.
- **Vérifié hors écran** (QGIS ouvert non touché) : `essais/essai_ouvrir_troncon.py` OK ; vrai tronçon D81 :
  ouverture, résumé (4 dalles présentes), aperçu axe + corridor + grille, export DXF de l'axe, puis **découpage
  complet ok en 83 s** (axe 1 537 m, 7 632 806 points, 22,5 pts/m², 16 fichiers de 500 000 points, MNT, courbes,
  DXF, rapport ; sorties dans un dossier temporaire supprimé). 84 tests OK.
- **Vérifié dans le vrai QGIS de YannFR81** (21 h 37, à sa demande, fenêtre déjà ouverte, rien relancé) : rechargement
  par la console, onglet « Tronçon », « Ouvrir un tronçon… » (boîte ouverte directement sur `D:\LidarHD	roncons`),
  résumé D81 (4 dalles présentes), « Voir le tronçon et ses dalles » (3 couches d'aperçu), puis « Lancer » avec ses
  réglages (nuage seul, classes 2 + 66 + 17, CC44) : **terminé en 55 s, axe 1 537 m, corridor 33,9 ha,
  7 632 806 points (22,5/m²)**, sorties `D:\LidarHD\sorties\D81_clics_20261129-2137\`, couches ajoutées au projet.
- Relecture Antigravity #144 du cahier v0.4 reçue (à intégrer) : recalculer la zone CC quand le tronçon change
  (sauf choix explicite de Lambert 93) ; liste des départements embarquée + WFS seulement sur « Rafraîchir » ;
  IGN78 détecté par le nom des dalles (aussi en mode « Mon axe ») ; dalles non publiées = absentes du WFS
  `metadata` (vérifié : comparer à la grille théorique, déjà fait par `dalles_proches`).


## 2026-11-29 (soir) — Claude — France métropolitaine : cahier des charges v0.4 (à valider)
- **YannFR81 a essayé le programme de téléchargement chez lui : il fonctionne.**
- Décision YannFR81 : étendre à la **France métropolitaine seulement** (Corse comprise, pas l'outre-mer).
- **Vérifié (lecture seule) :** 39 825 RD / 104 gestionnaires dans la BD TOPO ; exceptions métropole :
  Collectivité européenne d'Alsace (Bas-Rhin + Haut-Rhin), pas de RD « Paris ». Couverture LiDAR HD sur des RD
  de 12 départements : Bretagne très lacunaire (D1 Morbihan 219/246 dalles non publiées, D1 Côtes-d'Armor 78/99),
  le reste couvert. Corse : dalles `_IGN78` (altitudes NGF-IGN78). Pages cartes.gouv.fr lues dans Chrome
  (tutoriel QGIS, téléchargements et flux, API de téléchargement, limites d'usage : LiDAR COPC 10 req/s, WFS
  30 req/s, 429 + Retry-After 5 s).
- **Risque relevé :** l'extension QGIS extrait sans prévenir quand une partie du corridor n'est pas publiée
  (nuage et MNT troués en silence) → à corriger (cahier §13, point 2).
- **Fait :** CAHIER_DES_CHARGES.md v0.4 : §7 (CC42 à CC50, IGN78 en Corse), §9 (outre-mer et autres routes hors
  périmètre), §13 France métropolitaine (constats, 6 évolutions, départements d'essai). Aucun code.
- **En suspens :** validation v0.4 par YannFR81 ; relecture Antigravity.


## 2026-11-29 (13:30) — Claude — taille estimée calée bloc par bloc
- `application._octets_par_point` : octets par point mesurés par bloc IGN (dossier de l'URL, `bloc_ign`), 2 dalles
  par bloc, une requête HEAD à la fois, 10 au plus ; bloc non mesuré → moyenne des blocs mesurés, sinon 6,5.
- **Vérifié sur la D84 entière** (86 dalles manquantes, tailles réelles demandées au serveur) : estimé 9,6 Go pour
  9,9 Go réels (−2,8 %) ; bloc JP −1,3 %, bloc JQ −5,6 % ; une dalle isolée peut s'écarter d'environ 16 %.
  Avant : +9 % sur le total, −17 % sur la dalle 0616-6284. 84 tests OK, `.exe` refabriqué.


## 2026-11-29 (13:05) — Claude — premier vrai téléchargement (accord YannFR81)
- Relecture Antigravity #140 : bouton « Ouvrir un tronçon… » validé (ce2a7ac).
- **Essai réel** (moteur du programme, sans fenêtre) : D84 entière à 300 m, une seule dalle manquante choisie,
  0616-6284 (bloc JP) → `D:\LidarHD\LHD_FXX_0616_6284_PTS_LAMB93_IGN69.copc.laz`.
  - **182,0 Mo en 7 s (environ 26 Mo/s)**, taille égale à celle annoncée par le serveur, aucune erreur.
  - PDAL : 29 100 989 points, tous relus sans erreur (`pdal info --stats`, 18 s), classes 1 à 67.
  - Les métadonnées IGN annoncent 29 103 476 points : même petit écart (0,01 à 0,02 %) sur les dalles
    0617-6284 et 0618-6285 téléchargées à la main → écart de comptage IGN, pas un défaut du téléchargement.
  - Fichier de tronçon écrit : `D:\LidarHD\troncons\D84_entiere.json` (112 dalles attendues, 86
    encore absentes).
- **Constat :** le serveur de téléchargement IGN est rapide pour une dalle entière ; la lenteur du 2026-11-28
  concernait la lecture à distance (petites requêtes Range dans un COPC).
- **À améliorer :** taille estimée 151,6 Mo pour 182,0 Mo réels (−17 %) : l'octet par point varie d'un bloc
  IGN à l'autre (JP ≈ 6,6 ; JQ ≈ 5) ; caler l'estimation par bloc (dossier de l'URL) plutôt que globalement.

## 2026-11-29 (après-midi, suite) — Claude — relecture #136 appliquée, bouton « Ouvrir un tronçon… »
- **Relecture Antigravity #136 / #138 appliquée** (774fb2e + ce commit) : réponse 416 sur un `.part` complet
  ou trop long, verrou sur les erreurs et les mesures, progression de « Relancer les échecs », `.part` gardé si
  l'arrêt survient pendant une attente 429.
- **Bouton « Ouvrir un tronçon… »** (onglet Route) : lit le fichier de tronçon, règle département, route, mode,
  communes / section + PR + abscisses / deux clics (Lambert 93), marge ; renseigne le dossier des dalles s'il
  est vide ; signale les dalles absentes et un corridor plus large que la largeur téléchargée.
- Le programme n'inscrit plus dans le tronçon les dalles « pas encore publiées » (QGIS les aurait toujours
  dites manquantes). Message « dalles manquantes » de l'extension : renvoie au programme de téléchargement.
- **Vérifié :** 83 tests OK ; `essais/essai_ouvrir_troncon.py` hors écran (PR, communes, clics, fichier refusé) OK.
- **Non vérifié :** bouton dans la vraie fenêtre QGIS (recharger avec `reloadPlugin`) ; aucun vrai téléchargement.

## 2026-11-29 (après-midi) — Claude — programme de téléchargement (à relire par Antigravity)
- **Fait** (commits d00a268 → af8f20c) :
  - `axe.construire_axe` / `coords_geojson` déplacés de `moteur.py` (partagés, sans QGIS) ;
  - `dalles.dalles_proches` (distance exacte carré ↔ axe) et `dalles.blocs` (WFS par emprises de 5 km) ;
  - `lidarhd_ign_route/troncon.py` : fichier de tronçon JSON (écriture, lecture, contrôle) ;
  - `telechargeur/` : `telechargement.py` (4 à la fois, `.part`, reprise Range, 3 essais, 429 → attente),
    `application.py` (listes, recherche, suivi, écriture du tronçon), `lambert.py` (L93 ↔ GPS),
    `serveur.py` (127.0.0.1 + jeton, Chrome puis Edge en `--app`, tkinter pour « Parcourir »),
    `web/` (page + Leaflet 1.9.4 fourni), `fabriquer_exe.py` (PyInstaller, `.venv-exe/`, sortie `telechargeur/dist/`).
- **Vérifié :** 80 tests OK. D84 entière : mêmes dalles que le corridor QGIS (94 à 100 m, 112 à 300 m). Dans
  le navigateur intégré : modes PR, route entière, deux clics. `.exe` lancé en mode sans fenêtre
  (`LIDARHD_SANS_FENETRE=1`) : page, carte et recherche OK.
- **Constats serveur IGN :** HEAD en parallèle → 429 « Too Many Requests » ; taille estimée par
  `nombre_points` × octets/point calé sur 4 dalles (11,0 Go estimés pour 10,1 Go réels sur la D84) ; WFS des
  tronçons lent (17 s pour la D84), gardé en mémoire après le premier chargement.
- **Non vérifié :** aucun vrai téléchargement de dalle IGN (accord de YannFR81 à demander) ; fenêtre Chrome
  réelle ouverte par le `.exe` ; bouton « Ouvrir un tronçon… » dans QGIS pas encore écrit.
- **Écart au binôme :** relecture d'Antigravity demandée après coup (YannFR81 l'a fait remarquer). À l'avenir,
  demander la relecture à chaque étape avant d'enchaîner.

## 2026-11-29 (suite) — Claude — option MNT IGN retirée
- **Fait (demande YannFR81) :** case « MNT IGN » retirée de la fenêtre ; `Parametres.mnt_ign`, branche
  `gdalbuildvrt` du moteur, `liens_mnt_manquants.txt` et champ WFS `url_mnt` supprimés ; `dalles.py` ne connaît plus
  que les dalles nuage (paramètre `sorte` retiré). Le nuage de sol est toujours calculé ; MNT et courbes viennent
  toujours de lui. README mis à jour.
- **Vérifié :** 55 tests OK ; essai réel hors fenêtre `essais/essai_mode_axe.py` (axe avec arc, CC44,
  `D:\LidarHD`) : ok en 57 s, 5 758 526 points, nuage + MNT + courbes + DXF + rapport.
- **Non vérifié :** affichage de la fenêtre dans QGIS (à recharger avec `reloadPlugin`).
- **À relire par Antigravity :** `moteur.py` (bloc nuage désindenté, plus de `besoin_nuage`), `dalles.py`.

## 2026-11-29 — Claude — nouveau fonctionnement : programme de téléchargement + extension QGIS
- Reprise du projet dans une discussion à part (55 tests OK, commit 90d6819).
- **Décisions YannFR81 (discussion du 2026-11-29)** :
  - deux programmes : un **programme de téléchargement** (script Python + `.exe`, dossier `telechargeur/` du
    même dépôt) et l'extension QGIS qui ne fait que découper les dalles locales ;
  - seules les dalles nuage servent : **option MNT IGN à retirer** de l'extension ;
  - le programme de téléchargement propose les mêmes choix que QGIS : département → RD → route entière / PR /
    communes / deux clics sur une carte (Leaflet, fonds OSM + photos IGN) ;
  - téléchargement **300 m de chaque côté** de l'axe ; dalles complètes gardées dans `D:\LidarHD` ;
  - **fichier de tronçon** JSON écrit par le programme, rouvert dans QGIS par un bouton « Ouvrir un tronçon… ».
  - Aujourd'hui YannFR81 cherche et télécharge les dalles à la main : le programme doit surtout n'en oublier aucune.
- **Fait :** cahier des charges v0.3 (§5 réécrit, §11 programme de téléchargement, §12 fichier de tronçon),
  **validé par YannFR81** le 2026-11-29.
- **En suspens :** aucun code écrit ; à faire : retrait option MNT IGN, programme `telechargeur/`, bouton
  « Ouvrir un tronçon… ». Le contexte partagé
  `lidar-routes/etat` du pont est périmé (version du 2026-11-28 01:00).
- **Questions pour YannFR81 :** dossier `D:\LidarHD\troncons\` ; nom du programme (cahier §10, points 4 et 5).

## 2026-11-28 (13:30) — Claude — mode communes, cas nominal
- YannFR81 a téléchargé la dalle 0617-6284. Essai hors fenêtre (D84, Moulayrès 81187 → Damiatte 81078, CC44,
  nuage + MNT + courbes) : **statut ok en 257 s**, axe 9 143 m, corridor 184,9 ha, 15 dalles, 24 233 411 points
  de sol (13,1 pts/m²), MNT 0,5 m 6 868 × 14 817 px (131 à 373 m), courbes GPKG + DXF, aucune alerte.
  Sorties : `D:\LidarHD\sorties_essai\D84_81187_a_81078_20261128-1323\`.
- **Option MNT IGN, cas nominal** (15 dalles MNT 0,5 m téléchargées par YannFR81) : ok en 49 s, même grille que
  le MNT calculé (6 868 × 14 817 px, origine identique grâce à `-tap`).
- **Contrôle croisé MNT nuage / MNT IGN** (7,38 M pixels communs) : écart moyen −0,005 m, écart-type 0,064 m,
  93,1 % des pixels à moins de 0,10 m, 0,17 % au-delà de 0,50 m (maximum local 6,5 m). Le maximum de 373,08 m est
  le même dans les deux (bout nord, X 1 620 410, Y 3 168 971 en CC44) : ce n'est pas un point aberrant.
- **Fenêtre QGIS (14:00, avec YannFR81)**, D84 PR 23 → 25, CC44 :
  - bouton « Exporter seulement l'axe en DXF » : fichier écrit en quelques secondes, calques AXE /
    POINTS_EXTRACTION / CORRIDOR, textes « DEBUT 81-D84-U-4 PR 23+0 » / « FIN … PR 25+0 », coordonnées CC44 ;
  - case « Découper aussi le nuage en fichiers de 500 000 points » : terminé en 39 s, 12 fichiers dans
    `nuage_decoupe_500k/`, total 5 644 033 points (= nuage complet), maximum 470 337 ; couches ajoutées au projet.
  - QGIS crée `nuage_sol.copc.laz` à côté du nuage quand il l'affiche (index COPC de QGIS, pas l'extension).
- **Tous les modes et options du cahier des charges v1 ont maintenant été essayés en réel.**

## 2026-11-28 (01:10) — Claude — DXF de l'axe, découpage CivilCraft, relecture #122
- **DXF de l'axe (demande YannFR81)** : `axe.dxf` à chaque extraction + bouton « Exporter seulement l'axe en DXF »
  (sans extraction), dans le SCR de sortie ; calques `AXE`, `POINTS_EXTRACTION` (point + texte « DEBUT
  81-D84-U-4 PR 23+0 » / « FIN … »), `CORRIDOR`.
- **CivilCraft (500 000 points par import)** : YannFR81 ne veut PAS d'éclaircissement → option « Découper aussi le
  nuage en fichiers de N points au plus » (`filters.chipper`), fichiers voisins dans `nuage_decoupe_500k/`, nuage
  complet et MNT conservés. Essai réel D84 PR 23 → 25 (CC44) : 12 fichiers, total 5 644 033 points = nuage
  complet, maximum 470 337.
- **Antigravity (979c538)** : `tests/test_fonds.py`, `tests/test_dalles_locales.py`, `README.md` (relu par Claude :
  juste ; précision ajoutée : pdal_wrench fourni avec qgis-ltr). 51 tests OK.
- **Relecture Antigravity #122 appliquée** : `compat.champ_texte` (QMetaType sous Qt6, QVariant sous QGIS 3.34),
  plus de glob par dalle manquante, guillemets retirés des libellés DXF.
- **Non vérifié dans la fenêtre QGIS** : case de découpage et bouton d'export DXF (QGIS non piloté, YannFR81 couché).

## 2026-11-28 (nuit, suite) — Claude — essais dans QGIS et fonds de carte
- **Essais réels dans la fenêtre QGIS :** mode PR (D84 PR 23 → 25, CC44) et mode deux clics (859 m,
  2 484 146 points en 38 s) : OK, couches ajoutées au projet.
- **Fonds de carte (demande YannFR81) :** OpenStreetMap et photos aériennes IGN seulement (`fonds.py`), ajoutés
  sous les couches. SCAN 25 écarté : le GetCapabilities privé (clé `ign_scan_ws`) annonce une adresse GetTile
  sans la clé → 401 dans QGIS ; la source XYZ de remplacement ne s'affichait pas non plus.
- **« Zoomer sur la route »** : cadre la carte et dessine le tracé BD TOPO en rouge (couche temporaire repérée
  par la propriété `lidarhd_ign_route/trace`).
- **Recharger l'extension sans redémarrer QGIS :** console Python, `qgis.utils.reloadPlugin('lidarhd_ign_route')`.
- **Restent à essayer :** modes communes et axe utilisateur, option MNT IGN, éclaircissement.

## 2026-11-28 (nuit) — Claude — moteur d'extraction
- **Fait :** `moteur.py` (QgsTask ; pdal, pdal_wrench, GDAL en sous-processus annulables) branché sur « Lancer » :
  axe (BD TOPO, graphe) → corridor (QgsGeometry, largeurs gauche/droite possibles) → dalles qui recoupent le
  corridor (WFS métadonnées) → **lecture locale uniquement** (sinon `liens_dalles_manquantes.txt` et arrêt) →
  PDAL par dalle (COPC limité au polygone, classes, reprojection) → fusion → éclaircissement en 2 passes (option)
  → MNT `pdal_wrench to_raster_tin` + `gdalwarp -cutline -crop_to_cutline -tap` → `gdal_contour -3d` + champ
  `maitresse` + DXF (calques COURBES / COURBES_MAITRESSES) → axe.gpkg, corridor.gpkg, rapport.html → couches
  ajoutées au projet dans un groupe.
- **Relecture Antigravity (#111) prise en compte :** abscisse au-delà du tronçon voisin (suit la route),
  éclaircissement exact aux bords de dalles. Antigravity a écrit `tests/test_rapport.py` (fc12533).
- **Essai réel :** RD84, section 81-D84-U-4, PR 23 → PR 25, CC44, dalles `D:\LidarHD` : 140 s, axe 2 091 m,
  corridor 44,9 ha, 6 dalles, 5 644 033 points de sol (12,6 pts/m²), MNT 0,5 m (145–204 m), 4 202 courbes dont
  887 maîtresses (multiples de 5 m). Sorties dans `D:\LidarHD\sorties_essai\` (un premier dossier `…-0015`
  incomplet vient de l'essai qui avait échoué à l'export DXF).
- **Non testé en réel :** modes communes, clics, axe utilisateur ; option MNT IGN ; éclaircissement ; fenêtre
  QGIS avec le moteur (à faire par YannFR81 après redémarrage de QGIS).

## 2026-11-27 (soir) — Claude — interface v0.1.0
- **Fait :** squelette de l'extension `lidarhd_ign_route/` (QGIS 3.34 → 4.x, Qt5/Qt6) :
  - `fenetre.py` : fenêtre à 3 onglets (Route / Corridor et points / Sources et sorties), listes département →
    route → délimitation (route entière, communes, PR par section, deux clics sur la carte, couche axe),
    largeur symétrique ou gauche/droite (5–1 000 m), classes, éclaircissement, sorties, SCR ; réglages mémorisés.
  - `geoplateforme.py` (sans QGIS) : requêtes WFS paginées et mises en cache (routes, communes traversées, PR).
  - `parametres.py` (sans QGIS) : validation et résumé des paramètres.
  - « Lancer » valide les paramètres et affiche le résumé : **le moteur d'extraction n'est pas encore écrit**.
- **Vérifié :** 20 tests `pytest` ; dans QGIS 3.44.16 LTR (hors écran) : 273 RD du Tarn, 4 sections et PR 0 à 36
  de la RD84, 16 communes, paramètres valides ; reprojection L93 → CC44 correcte.
- **Installation locale :** jonction `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\lidarhd_ign_route`
  → dossier du dépôt.
- **Environnement :** OSGeo4W réinstallé proprement dans `D:\OSGeo4W` (qgis-ltr-full, pdal 2.10, python3-pdal
  3.5.5) après une installation « tout compris » cassée (proj.db de PROJ 8.2 avec PROJ 9.8).
- **En suspens :** ordre des communes le long de l'axe (demande la géométrie, sera fait par le moteur) ;
  estimation surface / points avant lancement ; moteur d'extraction.
- **À relire par Antigravity :** `fenetre.py`, `geoplateforme.py`, `parametres.py`.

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
