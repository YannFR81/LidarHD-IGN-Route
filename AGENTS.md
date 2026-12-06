# LiDAR Routes — consignes pour les agents (Claude, Gemini / Antigravity)

Extension QGIS qui extrait le nuage de points du sol LiDAR HD IGN dans un corridor autour d'une route
départementale, puis produit un MNT et des courbes de niveau. Voir `CAHIER_DES_CHARGES.md`.

## Règles
- **Propriétaire :** YannFR81, projeteur routier. Il tranche les choix métier et de terminologie.
- **Crédit :** uniquement sous le pseudo **YannFR81**, jamais de nom réel.
- **Langue :** français pour la documentation, les messages de commit et l'interface ; apostrophe typographique ’
  dans les textes d'interface.
- **Binôme :** un agent écrit, l'autre relit ; aucun agent ne valide seul son propre travail.
- **Suivi :** lire `NOTES.md` avant de commencer ; y ajouter une entrée en tête à la fin de chaque session
  (date, agent, fait / vérifié / en suspens / question pour YannFR81).
- **Données IGN :** Licence Ouverte Etalab 2.0 ; citer « IGN – LiDAR HD » dans les sorties. Limiter les requêtes
  simultanées vers la Géoplateforme (4 au plus).
- Ne pas commencer le code avant validation du cahier des charges par YannFR81.

## Mistral (troisième agent)
- **Mistral** (Le Chat / Mistral Code) rejoint Claude et Gemini / Antigravity. Toutes les règles ci-dessus s'appliquent à lui.
  Il ne lit pas ce fichier tout seul : YannFR81 le lui donne en début de session.
- **Binôme à trois :** chaque travail a un auteur et un relecteur différent, désigné par YannFR81.
- **Dépôt privé :** Mistral n'y accède que si YannFR81 lui en donne l'accès ; ne pas rendre le dépôt public pour lui.
- **Journal :** ses entrées dans `NOTES.md` portent l'agent « Mistral ».
- **Pont MCP (`pont-mcp-agents`) :** branchement avec `PONT_AGENT=Mistral` s'il peut lancer un serveur MCP stdio ;
  sinon, YannFR81 transmet ses messages.
