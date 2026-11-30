/* Fenêtre du programme de téléchargement LiDAR HD IGN (YannFR81). Parle au serveur local (serveur.py). */
"use strict";

const JETON = new URLSearchParams(location.search).get("jeton") || "";
const $ = (id) => document.getElementById(id);
const ETATS = { "présente": "present", "à télécharger": "manque", "non publiée": "absent",
                "téléchargée": "present", "en cours": "manque", "échec": "manque", "arrêtée": "manque" };

async function api(nom, donnees, get) {
  const opts = { headers: { "X-Jeton": JETON } };
  let url = "/api/" + nom;
  if (get) {
    url += "?" + new URLSearchParams(donnees || {});
  } else {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(donnees || {});
  }
  const r = await fetch(url, opts);
  const d = await r.json();
  if (d && d.erreur) throw new Error(d.erreur);
  return d;
}

function message(texte, erreur) {
  const m = $("message");
  m.textContent = texte || "";
  m.className = erreur ? "erreur" : "";
}

function remplir(select, elements, texteVide) {
  select.innerHTML = "";
  if (texteVide !== undefined) select.add(new Option(texteVide, ""));
  for (const [valeur, texte] of elements) select.add(new Option(texte, valeur));
}

async function occupe(bouton, travail) {
  const avant = bouton.textContent;
  bouton.disabled = true;
  document.body.style.cursor = "progress";
  try { return await travail(); }
  catch (e) { message(e.message, true); }
  finally { bouton.disabled = false; bouton.textContent = avant; document.body.style.cursor = ""; }
}

/* ------------------------------------------------------------------ carte */
const carte = L.map("carte", { zoomControl: true }).setView([43.8, 2.1], 9);
const fonds = {
  "OpenStreetMap": L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "© contributeurs OpenStreetMap" }),
  "Photos aériennes IGN": L.tileLayer(
    "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=ORTHOIMAGERY.ORTHOPHOTOS" +
    "&STYLE=normal&TILEMATRIXSET=PM&FORMAT=image/jpeg&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}", {
      maxZoom: 19, attribution: "© IGN" }),
};
fonds["OpenStreetMap"].addTo(carte);
L.control.layers(fonds, null, { position: "topright" }).addTo(carte);
L.control.scale({ imperial: false }).addTo(carte);

const coucheTrace = L.layerGroup().addTo(carte);
const coucheDalles = L.layerGroup().addTo(carte);
const coucheAxe = L.layerGroup().addTo(carte);
const coucheClics = L.layerGroup().addTo(carte);
const rectangles = {};   // fichier IGN → rectangle

const legende = L.control({ position: "bottomright" });
legende.onAdd = () => {
  const div = L.DomUtil.create("div", "legende");
  div.innerHTML = '<i style="background:#2e9a55"></i>déjà dans le dossier<br>' +
    '<i style="background:#d23a2a"></i>à télécharger<br><i style="background:#8d948f"></i>pas encore publiée' +
    '<br><i style="background:#d00;height:3px"></i>route';
  return div;
};
legende.addTo(carte);

function couleur(etat) {
  return { present: "#2e9a55", manque: "#d23a2a", absent: "#8d948f" }[ETATS[etat] || "absent"];
}

/* ------------------------------------------------------------------ listes */
let details = { communes: [], sections: [] };

let emprises = {};   // nom du département → [[lat min, lon min], [lat max, lon max]]

function cadrerDepartement(essai = 0) {
  const e = emprises[$("departement").value];
  if (!e) return;
  carte.invalidateSize();
  // carte pas encore affichée (taille nulle) : Leaflet calculerait le zoom maximal ; on réessaie un peu plus tard
  if (carte.getSize().x < 50 || carte.getSize().y < 50) {
    if (essai < 20) setTimeout(() => cadrerDepartement(essai + 1), 250);
    return;                           // toujours pas affichée après 5 s : on ne cadre pas (anti #154)
  }
  carte.fitBounds(e, { padding: [10, 10], maxZoom: 11 });
}

async function chargerRoutes() {
  const dep = $("departement").value;
  coucheTrace.clearLayers();          // le tracé de l’ancienne route n’a plus de sens
  cadrerDepartement();
  remplir($("route"), [], "Chargement des routes…");
  $("route").disabled = true;
  try {
    const routes = await api("routes", { departement: dep }, true);
    remplir($("route"), routes.map((r) => [r, r]), routes.length ? "Choisis une route" : "Aucune route");
    $("route").disabled = !routes.length;
    message(routes.length + " routes départementales pour " + dep + ".");
  } catch (e) { message(e.message, true); }
  $("voir").disabled = true;
}

async function chargerDetails() {
  const dep = $("departement").value, route = $("route").value;
  $("voir").disabled = !route;
  details = { communes: [], sections: [] };
  remplirDelimitation();
  if (!route) return;
  message("Chargement des communes et des PR de la " + route + "…");
  try {
    details = await api("details", { departement: dep, route }, true);
    remplirDelimitation();
    await voirRoute();
    message(route + " : " + details.communes.length + " communes, " + details.sections.length + " section(s) de PR.");
  } catch (e) { message(e.message, true); }
}

function remplirDelimitation() {
  const communes = details.communes.map((c) => [c.code, c.nom + " (" + c.code + ")"]);
  remplir($("commune_debut"), communes);
  remplir($("commune_fin"), communes);
  if (communes.length > 1) $("commune_fin").selectedIndex = communes.length - 1;
  const sections = details.sections.map((s) => [s.section, s.section]);
  remplir($("section_debut"), sections);
  remplir($("section_fin"), sections);
  if (sections.length) $("section_fin").selectedIndex = sections.length - 1;
  remplirPR("debut");
  remplirPR("fin");
}

function remplirPR(cote) {
  const sec = details.sections.find((s) => s.section === $("section_" + cote).value);
  const prs = sec ? sec.pr.map((p) => [p.libelle, p.texte]) : [];
  remplir($("pr_" + cote), prs);
  if (cote === "fin" && prs.length) $("pr_fin").selectedIndex = prs.length - 1;
}

function changerMode() {
  for (const m of ["pr", "communes", "clics"]) {
    $("page-" + m).classList.toggle("visible", $("mode").value === m);
  }
  majAideClics();
}

/* ------------------------------------------------------------------ route et clics */
async function voirRoute() {
  const dep = $("departement").value, route = $("route").value;
  if (!route) return;
  message("Chargement du tracé de la " + route + " (le serveur IGN peut mettre une vingtaine de secondes)…");
  try {
    const lignes = await api("trace", { departement: dep, route }, true);
    coucheTrace.clearLayers();
    const l = L.polyline(lignes, { color: "#d00", weight: 3 }).addTo(coucheTrace);
    carte.fitBounds(l.getBounds(), { padding: [20, 20] });
    message(route + " affichée en rouge sur la carte.");
  } catch (e) { message(e.message, true); }
}

let clics = [];
function majAideClics() {
  const textes = ["Clique le point de début sur la carte (près de la route).",
                  "Clique maintenant le point de fin.", "Deux points choisis : tu peux chercher les dalles."];
  $("aide-clics").textContent = textes[Math.min(clics.length, 2)];
}
carte.on("click", (e) => {
  if ($("mode").value !== "clics") return;
  if (clics.length >= 2) clics = [];
  clics.push([e.latlng.lat, e.latlng.lng]);
  coucheClics.clearLayers();
  clics.forEach((c, i) => L.marker(c, { title: i ? "Fin" : "Début" })
    .bindTooltip(i ? "FIN" : "DÉBUT", { permanent: true, direction: "top", offset: [0, -30] }).addTo(coucheClics));
  majAideClics();
});
$("effacer-clics").onclick = () => { clics = []; coucheClics.clearLayers(); majAideClics(); };

/* ------------------------------------------------------------------ recherche */
function choix() {
  const texte = (id) => { const s = $(id); return s.selectedIndex >= 0 ? s.options[s.selectedIndex].text : ""; };
  return {
    departement: $("departement").value, route: $("route").value, mode: $("mode").value,
    section_debut: $("section_debut").value, pr_debut: $("pr_debut").value, abscisse_debut: $("abscisse_debut").value,
    section_fin: $("section_fin").value, pr_fin: $("pr_fin").value, abscisse_fin: $("abscisse_fin").value,
    commune_debut: $("commune_debut").value, commune_fin: $("commune_fin").value,
    libelles: { commune_debut: texte("commune_debut"), commune_fin: texte("commune_fin") },
    clics, largeur: $("largeur").value, dossier: $("dossier").value.trim(),
  };
}

let resultat = null;
function afficherResultat(r) {
  resultat = r;
  coucheDalles.clearLayers();
  coucheAxe.clearLayers();
  for (const k in rectangles) delete rectangles[k];
  const groupe = [];
  for (const d of r.dalles) {
    const rect = L.polygon(d.coins, { color: couleur(d.etat), weight: 1, fillOpacity: 0.25 })
      .bindTooltip(d.nom + " — " + d.etat).addTo(coucheDalles);
    if (d.fichier) rectangles[d.fichier] = rect;
    groupe.push(rect);
  }
  for (const l of r.axe) groupe.push(L.polyline(l, { color: "#d00", weight: 4 }).addTo(coucheAxe));
  for (const p of r.points) {
    L.circleMarker([p.lat, p.lon], { radius: 6, color: "#000", fillColor: "#ff0", fillOpacity: 1 })
      .bindTooltip(p.texte, { permanent: true, direction: "right" }).addTo(coucheAxe);
  }
  if (groupe.length) carte.fitBounds(L.featureGroup(groupe).getBounds(), { padding: [20, 20] });

  const b = r.bilan;
  $("resultat").hidden = false;
  $("titre-resultat").textContent = r.titre;
  $("bilan").innerHTML = "<b>" + b.total + " dalle(s)</b> : " + b.presentes + " déjà dans le dossier, <b>" +
    b.a_telecharger + " à télécharger</b>" + (b.a_telecharger ? " (environ " + b.taille + ", estimation)" : "") +
    (b.non_publiees ? ", " + b.non_publiees + " pas encore publiée(s)" : "") + "." +
    (b.place_libre ? "<br><span class='note'>Place libre sur le disque : " + b.place_libre + ".</span>" : "");
  const ul = $("alertes");
  ul.innerHTML = "";
  for (const a of r.alertes) { const li = document.createElement("li"); li.textContent = a; ul.appendChild(li); }
  $("bloc-troncon").hidden = !r.nom_troncon;
  $("nom_troncon").value = r.nom_troncon || "";
  $("telecharger").disabled = !b.a_telecharger;
  $("telecharger").textContent = b.a_telecharger ? "Télécharger " + b.a_telecharger + " dalle(s)" : "Rien à télécharger";
  $("fin").hidden = true;
  $("relancer").hidden = true;
  $("progression").hidden = true;
  $("ouvrir-dossier").hidden = false;
  $("kml").hidden = false;
  message("");
}

$("chercher").onclick = () => occupe($("chercher"), async () => {
  $("chercher").textContent = "Recherche…";
  message("Recherche des dalles (axe, grille, tailles sur le serveur IGN)…");
  afficherResultat(await api("chercher", choix()));
});

$("liens").onclick = () => occupe($("liens"), async () => {
  const r = await api("liens", { dossier: $("dossier").value.trim() });
  if (!r.annule) afficherResultat(r);
});

$("parcourir").onclick = () => occupe($("parcourir"), async () => {
  const r = await api("dossier", { dossier: $("dossier").value.trim() });
  if (r.dossier) $("dossier").value = r.dossier;
});

$("kml").onclick = () => occupe($("kml"), async () => {
  const r = await api("kml", { nom: $("nom_troncon").value.trim() });
  message("KML écrit (à ouvrir dans Google Earth) : " + r.chemin);
});

$("ouvrir-dossier").onclick = () => api("ouvrir_dossier", { dossier: $("dossier").value.trim() }).catch((e) => message(e.message, true));

/* ------------------------------------------------------------------ téléchargement */
let suivi = null;
function duree(s) {
  if (s === null || s === undefined) return "";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? h + " h " + String(m).padStart(2, "0") : m ? m + " min " + String(s % 60).padStart(2, "0") + " s" : s + " s";
}

async function demarrer(seulement) {
  try {
    await api("telecharger", { nom_troncon: $("nom_troncon").value.trim(), seulement });
  } catch (e) { message(e.message, true); return; }
  $("telecharger").disabled = true;
  $("chercher").disabled = $("liens").disabled = true;
  $("arreter").hidden = false;
  $("relancer").hidden = true;
  $("progression").hidden = false;
  $("fin").hidden = true;
  message("Téléchargement en cours : la fenêtre peut rester ouverte en arrière-plan.");
  suivi = setInterval(majEtat, 1000);
  majEtat();
}

async function majEtat() {
  let e;
  try { e = await api("etat", {}, true); } catch (err) { message(err.message, true); return; }
  const pc = e.attendu ? Math.min(100, (100 * e.recus) / e.attendu) : 0;
  $("barre").style.width = pc.toFixed(1) + "%";
  const c = e.compte, faites = (c["téléchargée"] || 0), total = Object.keys(e.dalles).length;
  $("texte-progression").textContent = faites + " / " + total + " dalle(s) — " + e.texte_recus + " sur " +
    e.texte_attendu + (e.texte_debit ? " — " + e.texte_debit : "") +
    (e.en_cours && e.restant_s !== null ? " — reste environ " + duree(e.restant_s) : "");
  const ul = $("en-cours");
  ul.innerHTML = "";
  for (const [nom, s] of Object.entries(e.dalles)) {
    if (rectangles[nom]) rectangles[nom].setStyle({ color: couleur(s.etat) });
    if (s.etat !== "en cours" && s.etat !== "échec") continue;
    const li = document.createElement("li");
    const pcs = s.total ? Math.round((100 * s.recus) / s.total) + " %" : "";
    li.innerHTML = "<span></span><span></span>";
    li.firstChild.textContent = nom.replace(/^LHD_FXX_(\d+)_(\d+)_.*/, "$1-$2");
    li.lastChild.textContent = s.etat === "échec" ? "échec" : pcs;
    ul.appendChild(li);
  }
  if (!e.en_cours) {
    clearInterval(suivi);
    $("arreter").hidden = true;
    $("chercher").disabled = $("liens").disabled = false;
    const echecs = Object.entries(e.dalles).filter(([, s]) => s.etat === "échec" || s.etat === "arrêtée").map(([n]) => n);
    let texte = faites + " dalle(s) téléchargée(s) en " + duree(e.duree_s) + ".";
    if (echecs.length) texte += " " + echecs.length + " non terminée(s) : tu peux relancer (reprise là où elles s’étaient arrêtées).";
    if (e.troncon) texte += e.troncon.startsWith("ERREUR") ? "\n" + e.troncon : "\nFichier de tronçon pour QGIS : " + e.troncon;
    $("fin").textContent = texte;
    $("fin").hidden = false;
    $("relancer").hidden = !echecs.length;
    $("relancer").onclick = () => demarrer(echecs);
    const erreurs = Object.entries(e.erreurs || {});
    const ulA = $("alertes");
    for (const [nom, err] of erreurs) {
      const li = document.createElement("li"); li.textContent = nom + " : " + err; ulA.appendChild(li);
    }
    message(echecs.length ? "Téléchargement terminé avec des dalles manquantes." : "Téléchargement terminé.", echecs.length > 0);
  }
}

$("telecharger").onclick = () => demarrer(null);
$("arreter").onclick = () => api("arreter").then(() => message("Arrêt demandé : les dalles en cours seront reprises la prochaine fois."));

/* ------------------------------------------------------------------ démarrage */
$("departement").onchange = chargerRoutes;
$("route").onchange = chargerDetails;
$("voir").onclick = voirRoute;
$("mode").onchange = changerMode;
$("section_debut").onchange = () => remplirPR("debut");
$("section_fin").onchange = () => remplirPR("fin");
setInterval(() => api("ping", {}, true).catch(() => {}), 5000);

(async () => {
  changerMode();
  try {
    const init = await api("init", {}, true);
    remplir($("departement"), init.departements.map((d) => [d.nom, d.code + " — " + d.nom]));
    for (const d of init.departements) if (d.emprise) emprises[d.nom] = d.emprise;
    $("departement").value = init.reglages.departement || "Tarn";
    $("dossier").value = init.reglages.dossier || "";
    $("largeur").value = init.reglages.largeur || 300;
    await chargerRoutes();
  } catch (e) { message(e.message, true); }
})();
