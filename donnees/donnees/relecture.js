// Mode relecture de l'atelier : doutes, paires et retouches en 3D. Chargé par atelier.html quand la session est une
// relecture. Les outils de dessin, le zoom et les calques restent ceux de l'atelier. Ce fichier remplace les fonctions
// de l'atelier qui changent de sens ici : allerA, dessinerEtiquettes, dessinerMateriaux, appliquerHors, seau, pipette,
// annuler, retablir, enregistrer. Ici, S.etiquettes contient le numéro de zone de chaque pixel, et chaque trait part
// aussitôt au serveur, qui l'écrit sur le disque avant de répondre.
const R = { mode: null, q: 0, p: 0, choix: 0, zones: new Map(), cadres: {}, file: Promise.resolve(), enCours: 0, images: new Map(),
  lecture: null, avis: false, sur: true, chargement: 0 };
const el = (balise, attributs = {}, ...enfants) => { const e = document.createElement(balise);
  for (const [c, v] of Object.entries(attributs)) c.startsWith("on") ? e[c] = v : (c === "class" ? e.className = v : e.setAttribute(c, v));
  e.append(...enfants.filter(x => x !== null && x !== undefined)); return e; };
const remplir = (e, ...enfants) => e.replaceChildren(...enfants.filter(x => x !== null && x !== undefined));
const lisible = nom => (nom || "").replace(/_/g, " ");
const titre = z => z.titre || lisible(z.nom);
const RAISON_VIDE = "Doute du relecteur, raison à préciser.";
const REPONSES = [["meme", "Pareil", "même matière"], ["meme_finition_differente", "Pareil, finition différente", "même matière, l'une plus polie ou plus lisse"],
  ["differente", "Différent", "deux matières"], ["ne_sait_pas", "Je ne sais pas", "la paire ne comptera pas"]];
const nomReponse = r => (REPONSES.find(x => x[0] === r) || [0, "?"])[1];
const IMAGES = [["maximum", "Toutes les lampes"], ["mediane", "Sans les reflets"], ["ecart", "Reflets seuls"], ["led", "Une seule lampe"]];

// ---------- Échanges avec le serveur : un geste à la fois, jamais perdu en silence ----------
const pause = ms => new Promise(ok => setTimeout(ok, ms));
function envoyer(url, corps) {
  const cle = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;  // un geste renvoyé après une coupure ne compte qu'une fois
  R.enCours++; afficherSauvegarde();
  const suite = R.file.then(async () => {
    for (;;) {
      let reponse, r;
      try { reponse = await fetch(url, { method: "POST", body: corps, headers: { "X-Geste": cle, "X-Relecture": encodeURIComponent(S.session.identite) } }); r = await reponse.json(); }
      catch { $("panne").style.display = "block"; await pause(1500); continue; }
      $("panne").style.display = "none";
      if (reponse.status === 409) { voile(el("h2", {}, "Cette page n'est plus la bonne"), el("p", {}, `Elle montre ${S.session.objet}, mais ${r.erreur}. Votre dernier geste n'a pas été enregistré.`), el("p", {}, `Fermez-la, puis relancez la commande pour ${S.session.objet}.`)); throw new Error(r.erreur); }
      if (!reponse.ok) throw new Error(r.erreur);
      R.derniere = new Date(); if (r.etat) recevoir(r.etat); return r;
    }
  });
  R.file = suite.catch(() => {}).then(() => { R.enCours--; afficherSauvegarde(); });
  return suite.catch(e => { toast("Refusé : " + e.message, 6000); throw e; });
}
const geste = (nom, corps = {}) => envoyer("/api/geste/" + nom, JSON.stringify(corps));
function afficherSauvegarde() {
  const e = $("sauve"); e.classList.toggle("attente", R.enCours > 0);
  e.textContent = R.enCours ? "Enregistrement…" : (R.derniere ? `✓ Enregistré à ${R.derniere.toLocaleTimeString("fr")}` : (S.etat.gestes ? "✓ Reprise de votre travail" : "Rien à enregistrer"));
}
function recevoir(etat) {
  S.etat = etat; R.zones = new Map(etat.zones.map(z => [z.id, z])); styles();
  $("bAnnuler").disabled = !etat.annulable; $("bRetablir").disabled = !etat.retablissable; compteurs();
}
window.addEventListener("beforeunload", ev => { if (R.enCours > 0) { ev.preventDefault(); ev.returnValue = ""; } });
document.addEventListener("visibilitychange", async () => {  // un autre onglet a pu avancer pendant ce temps
  if (document.hidden || R.enCours) return; const s = await json("/api/session").catch(() => null);
  if (s && s.identite === S.session.identite && s.etat.gestes !== S.etat.gestes) { recevoir(s.etat); if (S.info) await rafraichir(); redessiner(); }
});
const redessiner = () => ({ doutes: panneauDoute, paires: () => paire() && panneauPaire(), peindre: () => { matieres(); dessinerMateriaux(); } })[R.mode]?.();
let minuterie;
function toast(texte, duree = 2200) { const t = $("toast"); t.textContent = texte; t.style.display = "block"; clearTimeout(minuterie); minuterie = setTimeout(() => t.style.display = "none", duree); }

// ---------- Couleurs des zones ----------
function styles() {
  R.style = new Array(256).fill(null); const noms = S.etat.materiaux.map(m => m.nom), teintes = [];
  // Une matière peut donner sa couleur dans la légende. Les autres prennent la première teinte assez loin de celles déjà prises.
  const loin = c => [...teintes, ...S.etat.materiaux.map(m => m.couleur)].every(t => !t || Math.hypot(...t.map((x, i) => x - c[i])) > 90);
  for (const [i, m] of S.etat.materiaux.entries()) teintes.push(m.couleur ?? COULEURS.slice(1).find(loin) ?? COULEURS[(i % (COULEURS.length - 1)) + 1]);
  for (const z of R.zones.values()) {
    const base = teintes[Math.max(noms.indexOf(z.matiere), 0)] ?? COULEURS[1];
    R.style[z.id] = z.statut === "incertain" ? { hachure: true, c: [255, 60, 215] } : { hachure: false, c: z.finition ? base.map(x => Math.round(x + (255 - x) * .5)) : base };
  }
}
dessinerEtiquettes = function (ctx, E, contours) {
  // Limites fines : quatre morceaux par pixel, sauf là où la carte a changé depuis le chargement de la pose.
  const n = S.fines && E === S.etiquettes ? 2 : 1;
  if (n > 1) {
    const F = S.fines.slice(), l = 2 * S.w;
    for (let i = 0; i < E.length; i++) if (E[i] !== S.initiales[i]) { const x = i % S.w, p = 2 * ((i - x) / S.w) * l + 2 * x; F[p] = F[p + 1] = F[p + l] = F[p + l + 1] = E[i]; }
    E = F;
  }
  if (ctx.canvas.width !== n * S.w || ctx.canvas.height !== n * S.h) { ctx.canvas.width = n * S.w; ctx.canvas.height = n * S.h; }
  ctx.canvas.style.width = S.w + "px"; ctx.canvas.style.height = S.h + "px";
  const w = n * S.w, h = n * S.h, img = ctx.createImageData(w, h), d = img.data, pas = Math.max(6, Math.round(w / 70)), doute = R.mode === "doutes" ? question()?.id : null;
  for (let i = 0, p = 0; i < E.length; i++, p += 4) {
    const e = E[i], s = R.style[e]; if (!s) continue; const x = i % w, y = (i - x) / w;
    const bord = (x < w - 1 && E[i + 1] !== e) || (y < h - 1 && E[i + w] !== e);
    let a = 0, c = s.c;
    if (bord) { a = 255; if (e === doute) c = [255, 255, 0]; }
    else if (contours) continue;
    else if (s.hachure) a = (x + y) % pas < pas * .45 ? 255 : 0;
    else a = 170;
    // Pendant une question, les autres zones gardent leurs vraies couleurs : seul leur contour reste, en léger.
    if (doute && e !== doute && !(bord && E[i + 1] === doute)) a *= bord ? .35 : s.hachure ? .4 : 0;
    d[p] = c[0]; d[p + 1] = c[1]; d[p + 2] = c[2]; d[p + 3] = a;
  }
  ctx.putImageData(img, 0, 0);
};
rendre = () => { if (S.etiquettes) dessinerEtiquettes(cCalque, S.etiquettes, $("contours").checked); };
function pastille(z) { const s = R.style[z.id]; const c = `rgb(${s.c})`; return el("span", { class: "pastille", style: s.hachure ? `background:repeating-linear-gradient(135deg,${c} 0 3px,#222 3px 6px)` : `background:${c}` }); }

// ---------- Poses et images ----------
const adresse = (k, nom) => `/api/pose/${k}/vue/${nom}.jpg?s=${S.session.jeton}`;
function image(k, nom) {
  const cle = k + "/" + nom;
  if (!R.images.has(cle)) {
    if (R.images.size > 700) for (const c of [...R.images.keys()].slice(0, 200)) R.images.delete(c);
    R.images.set(cle, new Promise((ok, non) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => { R.images.delete(cle); non(new Error("image " + cle)); }; i.src = adresse(k, nom); }));
  }
  return R.images.get(cle);
}
const precharger = k => { for (let i = 0; i < S.session.n_led; i++) image(k, "led" + i).catch(() => {}); };
chargerImage = (img, nom) => image(S.poses[S.index], nom).then(i => { img.src = i.src; return img.decode().catch(() => {}); });

allerA = async function (k, vue = {}) {
  const numero = ++R.chargement; abandonnerTrait(); R.charge = true; const preparation = setTimeout(() => { if (numero !== R.chargement) return; $("chargement").style.display = "flex"; $("chargement").textContent = `Préparation de la pose ${k}…`; }, 250);
  try {
    const [info, zones, fines] = await Promise.all([json(`/api/pose/${k}/info`), lireZones(k), lireZones(k, "fines"), image(k, S.vue === "led" ? "led" + S.led : S.vue)]);
    if (numero !== R.chargement) return;
    S.index = k; S.info = info; S.w = info.largeur; S.h = info.hauteur; S.etiquettes = zones; S.polygone = [];
    S.initiales = zones.slice(); S.fines = fines.length === 4 * zones.length ? fines : null;
    S.masque = zones.map(z => z > 0 ? 1 : 0); S.touche = null;
    for (const c of [calque, trace, hors]) { c.width = S.w; c.height = S.h; }
    await Promise.all([changerVue(S.vue), $("voirFond2").checked ? changerVue2(S.vue2) : null]);
    if (numero !== R.chargement) return;
    if (vue.cadre) cadrer(vue.cadre); else if (vue.point) centrer(vue.point, vue.zoom || S.zoom); else ajuster();
    rendre(); affichage(); film(); precharger(k); $("infoPose").textContent = `Pose ${k}, ${S.w} × ${S.h} pixels`;
  } finally { clearTimeout(preparation); if (numero === R.chargement) { R.charge = false; $("chargement").style.display = "none"; } }
};
// Un trait commencé sur une photo ne doit jamais finir sur une autre.
function abandonnerTrait() { if (S.trace || S.polygone.length) toast("Trait abandonné : la pose change."); S.trace = null; S.polygone = []; cHors.clearRect(0, 0, S.w, S.h); }
toile.addEventListener("mousedown", ev => { if (R.charge && R.mode === "peindre") { ev.stopImmediatePropagation(); toast("La pose se charge, un instant."); } }, true);
const lireZones = (k, quoi = "zones") => fetch(`/api/pose/${k}/${quoi}`).then(r => r.arrayBuffer()).then(b => new Uint8Array(b));
async function rafraichir() { const k = S.poses[S.index], z = await lireZones(k); if (k === S.poses[S.index] && z.length === S.w * S.h) { S.etiquettes = z; rendre(); } }
function cadrer([u0, v0, u1, v1]) {
  const r = toile.getBoundingClientRect(), l = Math.max(u1 - u0, S.w * .12), h = Math.max(v1 - v0, S.h * .12), marge = 1.7;
  S.zoom = Math.min(r.width / (l * marge), r.height / (h * marge), 14); S.zoom = Math.max(S.zoom, Math.min(r.width / S.w, r.height / S.h) * .95); centrer([(u0 + u1) / 2, (v0 + v1) / 2], S.zoom);
}
function centrer([u, v], zoom) { const r = toile.getBoundingClientRect(); S.zoom = zoom; S.dx = r.width / 2 - u * zoom; S.dy = r.height / 2 - v * zoom; transformer(); }
async function memePoint(k) {
  if (!S.info || k === S.poses[S.index]) return allerA(k);
  const r = toile.getBoundingClientRect(), u = (r.width / 2 - S.dx) / S.zoom, v = (r.height / 2 - S.dy) / S.zoom, ajuste = Math.min(r.width / S.w, r.height / S.h) * .95;
  if (S.zoom < ajuste * 1.15) return allerA(k);
  const p = await json(`/api/suivre?pose=${S.poses[S.index]}&u=${u}&v=${v}&vers=${k}`); return allerA(k, { point: [p.u, p.v], zoom: S.zoom });
}
async function changerPose(k) {
  if (R.mode === "paires") { const i = paire().choix.findIndex(c => c.a.pose === k || c.b.pose === k); if (i >= 0) return montrerPaire(i); return toast("Cette pose ne montre pas les deux points."); }
  if (R.mode === "doutes") { const c = (await cadres(question().id)).find(x => x.pose === k); if (c) return allerA(k, { cadre: c.cadre }); }
  return memePoint(k);
}
const cadres = async id => R.cadres[id] ??= await json(`/api/zone/${id}`);

function film() {
  const f = $("film"); if (!f.children.length) for (const k of S.poses) {
    const img = el("img", { alt: "" }); f.append(el("div", { class: "vue", "data-k": k, onclick: () => changerPose(k) }, img, el("span", {}, k)));
  }
  let actives = [S.poses[S.index]], bonnes = null, premieres = [];
  if (R.mode === "doutes" && question()) { const c = R.cadres[question().id]; if (c?.length) { const seuil = c[0].pixels * .25; bonnes = new Set(c.filter(x => x.pixels > seuil).map(x => x.pose)); premieres = c.slice(0, 4).map(x => x.pose); } }
  if (R.mode === "paires" && paire()) { const c = paire().choix; bonnes = new Set(c.flatMap(x => [x.a.pose, x.b.pose])); actives = c[R.choix] ? [c[R.choix].a.pose, c[R.choix].b.pose] : []; }
  for (const v of f.children) { const k = +v.dataset.k; v.classList.toggle("actif", actives.includes(k)); v.classList.toggle("loin", !!bonnes && !bonnes.has(k)); v.classList.toggle("bonne", premieres.includes(k)); v.title = `Pose ${k}` + (premieres.includes(k) ? " : une des meilleures pour cette zone" : bonnes && !bonnes.has(k) ? (R.mode === "paires" ? " : ne montre pas cette paire" : " : montre mal cette zone") : ""); }
  const a = f.querySelector(".actif"); if (a && (a.offsetLeft < f.scrollLeft || a.offsetLeft + 80 > f.scrollLeft + f.clientWidth)) f.scrollLeft = a.offsetLeft - f.clientWidth / 2;
}
async function vignettes() {
  for (;;) {
    let manque = 0;
    for (const v of $("film").children) { const i = v.firstChild; if (!i.dataset.ok) { manque++; const t = new Image(); t.onload = () => { i.src = t.src; i.dataset.ok = 1; }; t.src = adresse(v.dataset.k, "vignette") + (i.dataset.essai ? "&e=" + i.dataset.essai : ""); i.dataset.essai = (+i.dataset.essai || 0) + 1; } }
    const a = await json("/api/avancement").catch(() => null);
    $("message").textContent = a?.erreur ? "Préparation des photos : " + a.erreur : (a && a.pretes < a.total ? `Photos prêtes : ${a.pretes} poses sur ${a.total}` : "");
    if (!manque) return; await pause(4000);
  }
}

// ---------- Onglets ----------
function question() { return S.session.questions[R.q]; }
function paire() { return S.session.paires[R.p]; }
const douteFait = z => S.etat.doutes[z.id], paireFaite = p => S.etat.reponses[p.id];
function compteurs() {
  const q = S.session.questions, p = S.session.paires;
  $("cDoutes").textContent = `${q.filter(douteFait).length} / ${q.length}`; $("cPaires").textContent = `${p.filter(paireFaite).length} / ${p.length}`;
  $("bValider").textContent = S.etat.valide ? "✓ Objet validé" : "Valider l'objet";
}
async function changerMode(mode) {
  arreterLecture(); R.mode = mode; document.body.classList.remove("mode-doutes", "mode-paires", "mode-peindre"); document.body.classList.add("mode-" + mode);
  for (const m of ["doutes", "paires", "peindre"]) { $("m-" + m).classList.toggle("actif", m === mode); $("panneau-" + m).style.display = m === mode ? "" : "none"; }
  $("bulle").style.display = $("toast").style.display = "none"; choisirOutil(mode === "peindre" ? "pinceau" : "main");
  if (mode === "doutes") return montrerDoute(R.q);
  if (mode === "paires") { S.vue = "maximum"; boutonsImage(); return montrerPaire(0); }
  dessinerMateriaux(); if (S.info) { await changerVue(S.vue); affichage(); rendre(); film(); } else await allerA(S.poses[S.index]);
}

// ---------- Doutes ----------
async function montrerDoute(i) {
  const n = S.session.questions.length; if (!n) { $("panneau-doutes").replaceChildren(el("p", {}, "Aucun doute à trancher.")); return S.info || allerA(0); }
  R.q = (i + n) % n; const z = question(); panneauDoute(); $("droite").scrollTop = 0; if (!$("voirEtiquettes").checked) cacherZones(false);
  // La photo d'avant ne montre pas forcément cette zone : la voiler tant que la bonne n'est pas là.
  if (S.info) rendre(); const attente = setTimeout(() => { if (z === question()) { $("chargement").style.display = "flex"; $("chargement").textContent = "Recherche de la zone…"; } }, 120);
  const v = (z.vues || [])[0], liste = await cadres(z.id).finally(() => { clearTimeout(attente); $("chargement").style.display = "none"; }); if (z !== question()) return;
  if (v) return voirConseil(v); if (liste.length) return allerA(liste[0].pose, { cadre: liste[0].cadre });
}
async function voirConseil(v) {
  const c = v.cadre || (await cadres(question().id)).find(x => x.pose === v.pose)?.cadre; let vue = v.vue || "maximum"; if (v.led !== undefined && v.led !== null) { vue = "led"; S.led = v.led; }
  S.vue = vue; await allerA(v.pose, c ? { cadre: c } : {}); boutonsImage();
}
function options(z) {
  const o = (z.reponses || []).map(r => typeof r === "string" ? { texte: "C'est : " + lisible(r), matiere: r } : r);
  // « La même matière » garde la finition proposée : la perdre effacerait la zone de la variante des finitions.
  return o.map((r, i) => ({ ...r, finition: r.finition ?? (r.matiere === z.matiere ? z.finition : null), statut: "sur", cle: String(i + 1) })).concat([{ texte: "Je laisse incertain", detail: "la zone ne sera pas notée", statut: "incertain", cle: "0" }]);
}
const estProposee = (z, o) => z.statut === "incertain" ? o.statut === "incertain" : o.statut === "sur" && o.matiere === z.matiere && (o.finition || null) === (z.finition || null);
function panneauDoute() {
  const z = question(), fait = douteFait(z), p = $("panneau-doutes"), n = S.session.questions.length, commentaire = el("textarea", { id: "commentaire", rows: 1, placeholder: "Commentaire (facultatif), à écrire avant de répondre" });
  commentaire.value = fait?.commentaire || "";
  commentaire.onchange = async () => { const f = douteFait(z), c = commentaire.value.trim(); if (f && c !== (f.commentaire || "") && !R.bloque) { await geste("doute", { zone: z.id, statut: f.statut, matiere: f.matiere || null, finition: f.finition || null, texte: f.texte, commentaire: c }).catch(() => {}); toast("Commentaire enregistré"); } };
  remplir(p, navigation(`${z.statut === "incertain" ? "Doute" : "À confirmer"} ${R.q + 1} sur ${n}`, () => montrerDoute(R.q - 1), () => montrerDoute(R.q + 1)), el("span", { class: "badge" + (z.statut === "sur" ? " sur" : "") }, z.statut === "sur" ? "proposé sûr : " + lisible(z.matiere) : "proposé incertain"),
    el("h2", {}, titre(z)), el("p", {}, z.question || z.raison), z.question && z.raison ? el("p", {}, z.raison) : null, z.indices ? el("p", { style: "color:var(--doux)" }, "Indices : " + z.indices) : null,
    z.vues?.length ? el("div", { class: "conseils" }, ...z.vues.map(v => el("span", { class: "conseil", title: v.note || "", onclick: () => voirConseil(v) }, `Pose ${v.pose}` + (v.led !== undefined && v.led !== null ? `, lampe ${v.led}` : "") + (v.note ? ` : ${v.note}` : "")))) : null,
    ...options(z).map(o => el("button", { class: "reponse" + (fait && (fait.texte === o.texte) ? " choisie" : ""), "data-cle": o.cle, onclick: () => repondreDoute(o) }, el("kbd", {}, o.cle),
      el("span", {}, o.texte, estProposee(z, o) ? el("small", {}, `avis de ${S.session.auteur_proposition} (Entrée)`) : null, o.detail ? el("small", {}, o.detail) : null))),
    el("div", { class: "deux" }, el("input", { type: "text", id: "autreMatiere", placeholder: "Autre matière…", onkeydown: ev => { if (ev.key === "Enter" && ev.target.value.trim()) autreMatiere(ev.target.value); } }), el("button", { onclick: () => autreMatiere($("autreMatiere").value) }, "C'est celle-ci")),
    commentaire, el("button", { style: "width:100%", onclick: () => { S.materiau = z.id; changerMode("peindre"); } }, "Repeindre cette zone (P)"));
  remplir($("liste-doutes"), ...S.session.questions.map((x, i) => el("div", { class: "item" + (i === R.q ? " actif" : "") + (douteFait(x) ? " fait" : ""), onclick: () => montrerDoute(i) }, pastille(R.zones.get(x.id) || x), titre(x),
      el("span", { class: "etatrep" }, douteFait(x) ? "✓ " + (douteFait(x).statut === "incertain" ? "incertain" : lisible(douteFait(x).matiere)) : "à voir"))));
}
const navigation = (texte, avant, apres) => el("div", { class: "rang nav" }, el("button", { onclick: avant, title: "Page préc." }, "‹"), el("b", {}, texte), el("button", { onclick: apres, title: "Page suiv." }, "›"));
function autreMatiere(texte) { const nom = texte.trim().toLowerCase().replace(/\s+/g, "_"); if (!nom) { $("autreMatiere").focus(); return toast("Écrivez d'abord le nom de la matière."); } repondreDoute({ texte: "Autre : " + lisible(nom), matiere: nom, statut: "sur" }); }
async function repondreDoute(o) {
  if (R.bloque) return; R.bloque = true; const z = question();
  try {
    await geste("doute", { zone: z.id, statut: o.statut, matiere: o.matiere || null, finition: o.finition || null, texte: o.texte, commentaire: $("commentaire").value.trim() });
    toast(`Enregistré. ${titre(z)} : ${o.statut === "incertain" ? "reste incertain" : lisible(o.matiere)}`); panneauDoute(); await rafraichir();
    const reste = suivant(S.session.questions, R.q, x => !douteFait(x));
    if (reste >= 0) { await pause(350); await montrerDoute(reste); } else toast("Tous les doutes ont une réponse. Il reste les paires, puis la validation.", 5000);
  } catch { /* le message est déjà affiché */ } finally { R.bloque = false; }
}
function suivant(liste, depart, garder) { for (let i = 1; i <= liste.length; i++) { const j = (depart + i) % liste.length; if (garder(liste[j])) return j; } return -1; }

// ---------- Paires ----------
async function montrerPaire(choix = 0) {
  $("toast").style.display = "none"; const p = paire(); if (!p) { $("panneau-paires").replaceChildren(el("p", {}, "Aucune paire pour cet objet.")); return; }
  const n = p.choix.length; R.choix = n ? (choix + n) % n : 0; panneauPaire(); film(); if (!n) return toast("Aucune pose ne montre ces deux points.");
  const c = p.choix[R.choix]; await dessinerPaire(); if (p !== paire()) return; await bandes(); precharger(c.a.pose); if (c.b.pose !== c.a.pose) precharger(c.b.pose);
}
const nomVue = () => S.vue === "led" ? "led" + S.led : S.vue;
async function dessinerPaire() {
  const c = paire().choix[R.choix], ensemble = c.a.pose === c.b.pose, numero = R.dessin = (R.dessin || 0) + 1, [ia, ib] = await Promise.all([image(c.a.pose, nomVue()), image(c.b.pose, nomVue())]);
  if (numero !== R.dessin) return; $("paire").classList.toggle("ensemble", ensemble);
  const gros = Math.max(ia.width / 95, 2.5) * (R.grossir || 1), t = `pose ${c.a.pose}`;
  if (ensemble) photo("photoTout", ia, null, [["A", c.a], ["B", c.b]], `Pose ${c.a.pose} (↑ ↓ : autre pose)`);
  photo("photoA", ia, [c.a, gros], [["A", c.a]].concat(ensemble ? [["B", c.b]] : []), `Point A, ${t}`); photo("photoB", ib, [c.b, gros], [["B", c.b]].concat(ensemble ? [["A", c.a]] : []), `Point B, pose ${c.b.pose}` + (ensemble ? "" : " (aucune photo ne montre A et B ensemble. ↑ ↓ : autres poses)"));
  document.querySelectorAll(".bande i").forEach(e => e.classList.toggle("actif", S.vue === "led" && +e.dataset.led === S.led));
}
function photo(id, img, centre, marques, titre) {
  const d = $(id), r = d.getBoundingClientRect(), c = d.querySelector("canvas"), x = c.getContext("2d"); c.width = r.width; c.height = r.height; c.style.filter = filtre();
  let z = Math.min(r.width / img.width, r.height / img.height), dx = (r.width - img.width * z) / 2, dy = (r.height - img.height * z) / 2;
  if (centre) { const base = z; z = base * centre[1]; dx = r.width / 2 - centre[0].u * z; dy = r.height / 2 - centre[0].v * z; }
  x.imageSmoothingEnabled = z < 6; x.drawImage(img, dx, dy, img.width * z, img.height * z); d.querySelectorAll(".marque").forEach(m => m.remove()); d.querySelector(".titre").textContent = titre;
  for (const [nom, p] of marques) { const m = el("div", { class: "marque " + nom, style: `left:${dx + (p.u + .5) * z}px;top:${dy + (p.v + .5) * z}px` }, el("span", {}, nom)); d.append(m); }
  if (centre && !$("paire").classList.contains("ensemble")) {  // pas de photo commune : la pose entière en médaillon, pour situer le point
    const e = Math.min(r.width * .32 / img.width, r.height * .42 / img.height), w = img.width * e, h = img.height * e, x0 = 8, y0 = r.height - h - 8;
    x.fillStyle = "#000"; x.fillRect(x0 - 2, y0 - 2, w + 4, h + 4); x.drawImage(img, x0, y0, w, h); x.strokeStyle = "#888"; x.strokeRect(x0 - 1, y0 - 1, w + 2, h + 2);
    const [nom, p] = marques[0]; d.append(el("div", { class: "marque petite " + nom, style: `left:${x0 + (p.u + .5) * e}px;top:${y0 + (p.v + .5) * e}px` }));
  }
}
async function bandes() {
  const p = paire(), c = p.choix[R.choix], petit = el("canvas", { width: 3, height: 3 }).getContext("2d", { willReadFrequently: true }), lampes = [...Array(S.session.n_led).keys()];
  const lignes = await Promise.all(["a", "b"].map(async q => { const images = await Promise.all(lampes.map(i => image(c[q].pose, "led" + i)));
    return images.map(i => { petit.clearRect(0, 0, 3, 3); petit.drawImage(i, Math.round(c[q].u) - 1, Math.round(c[q].v) - 1, 3, 3, 0, 0, 3, 3); const d = petit.getImageData(0, 0, 3, 3).data, s = [0, 0, 0]; for (let j = 0; j < 36; j++) if (j % 4 < 3) s[j % 4] += d[j] / 9; return s; }); }));
  if (p !== paire() || c !== p.choix[R.choix]) return; const l = $("lumi").value / 100;
  $("reaction").replaceChildren(...lignes.map((s, i) => el("div", { class: "bande", title: "Couleur du point sous chacune des lampes. Un clic montre la lampe." }, el("b", { class: "AB"[i] }, "AB"[i]), ...s.map((v, j) => el("i", { "data-led": j, title: `Lampe ${j}`, class: S.vue === "led" && S.led === j ? "actif" : "", style: `background:rgb(${v.map(y => Math.min(255, y * l))})`, onclick: () => choisirLampe(j) })))));
}
function panneauPaire() {
  const p = paire(), fait = paireFaite(p), avis = p.proposition, d = $("panneau-paires"), n = S.session.paires.length, desaccord = fait && fait.reponse !== avis.reponse;
  remplir(d, navigation(`Paire ${R.p + 1} sur ${n}`, () => allerPaire(R.p - 1), () => allerPaire(R.p + 1)), el("h2", {}, "A et B sont-ils faits de la même matière ?"),
    ...REPONSES.map(([r, texte, detail], i) => el("button", { class: "reponse" + (fait?.reponse === r ? " choisie" : ""), "data-cle": i + 1, onclick: () => repondrePaire(r) }, el("kbd", {}, i + 1), el("span", {}, texte + (fait?.reponse === r && fait.confiance === "moyenne" ? " (pas très sûr)" : ""), el("small", {}, detail)))),
    el("label", { class: "ligne", title: "Vaut pour la prochaine réponse" }, el("input", { type: "checkbox", id: "pasSur", ...(R.pasSur ? { checked: "" } : {}), onchange: ev => { R.pasSur = ev.target.checked; ev.target.blur(); } }), el("span", { style: "flex:1" }, "Pas très sûr de ma prochaine réponse (D)")),
    el("p", { class: "note" }, `Vue ${p.choix.length ? R.choix + 1 : 0} sur ${p.choix.length} (↑ ↓). La bande sous les photos montre la couleur de A et de B sous chaque lampe.`),
    fait || R.avis ? el("p", { style: desaccord ? "border-left:3px solid #ffb02e;padding-left:8px" : "" }, `Avis de ${avis.auteur || S.session.auteur_proposition} : ${nomReponse(avis.reponse)}${avis.confiance === "moyenne" ? " (pas très sûr)" : ""}. ${avis.raison || ""}`)
      : el("button", { style: "width:100%", onclick: () => { R.avis = true; panneauPaire(); } }, `Voir l'avis de ${S.session.auteur_proposition} (T)`),
);
  remplir($("liste-paires"), el("div", { style: "display:flex;flex-wrap:wrap;gap:3px" }, ...S.session.paires.map((x, i) => { const f = paireFaite(x); return el("span", { class: "conseil", style: `min-width:30px;text-align:center;${i === R.p ? "border-color:var(--accent);" : ""}${f ? (f.reponse === x.proposition.reponse ? "background:#1f4630" : "background:#5c4212") : ""}`, title: f ? nomReponse(f.reponse) + (f.confiance === "moyenne" ? " (pas très sûr)" : "") : "sans réponse", onclick: () => allerPaire(i) }, i + 1 + (f?.confiance === "moyenne" ? "~" : "")); })),
    el("p", { class: "note" }, "Vert : même avis que la proposition. Orange : avis différent, un clic montre sa raison. ~ : pas très sûr."));
}
function allerPaire(i) { const n = S.session.paires.length; if (!n) return; R.p = (i + n) % n; R.avis = false; return montrerPaire(0); }
async function repondrePaire(reponse) {
  if (R.bloque) return; R.bloque = true; const p = paire();
  try {
    const doute = R.pasSur, numero = R.p + 1; R.pasSur = false; await geste("paire", { paire: p.id, reponse, confiance: doute ? "moyenne" : "sure" }); panneauPaire();
    const reste = suivant(S.session.paires, R.p, x => !paireFaite(x)), avis = reponse === p.proposition.reponse ? "" : `. La proposition disait « ${nomReponse(p.proposition.reponse).toLowerCase()} »`;
    const texte = `Paire ${numero} : ${nomReponse(reponse).toLowerCase()}${doute ? ", pas très sûr" : ""}${avis}`;
    if (reste >= 0) { await pause(250); allerPaire(reste); toast(texte, avis ? 4000 : 1800); }
    else { const n = S.session.paires.filter(x => paireFaite(x).reponse !== x.proposition.reponse).length; toast(`${texte}. Toutes les paires ont une réponse` + (n ? `, dont ${n} différentes de la proposition, en orange.` : "."), 7000); }
  } catch { /* le message est déjà affiché */ } finally { R.bloque = false; }
}

// ---------- Peindre ----------
function ordreZones() { const noms = S.etat.materiaux.map(m => m.nom); return [...R.zones.values()].sort((a, b) => (a.statut === "incertain") - (b.statut === "incertain") || noms.indexOf(a.matiere) - noms.indexOf(b.matiere) || a.id - b.id); }
dessinerMateriaux = function () {
  if (!R.zones.size) return; const zones = ordreZones(), liste = $("materiaux"); if (!R.zones.has(S.materiau)) S.materiau = zones[0].id; liste.replaceChildren(); let groupe = null;
  zones.forEach((z, i) => {
    const g = z.statut === "incertain" ? "Incertain (hachuré, hors de la note)" : lisible(z.matiere); if (g !== groupe) { liste.append(el("div", { class: "groupe" }, g)); groupe = g; }
    liste.append(el("div", { class: "materiau" + (z.id === S.materiau && S.outil !== "gomme" ? " actif" : ""), title: z.raison || "", onclick: () => prendre(z.id) }, el("span", { class: "num" }, i < 9 ? i + 1 : ""), pastille(z),
      el("span", { class: "nom" }, titre(z), z.finition ? el("small", {}, "finition " + lisible(z.finition)) : null), el("span", { class: "part" }, (100 * (S.etat.parts[z.id] || 0)).toFixed(1) + " %")));
  });
  if ($("zoneChoisie").contains(document.activeElement)) return; const z = R.zones.get(S.materiau), t = el("textarea", { rows: 2, placeholder: "Pourquoi ce doute ?" }); t.value = z.raison === RAISON_VIDE ? "" : z.raison || "";
  const changer = changements => geste("modifier_zone", { zone: z.id, changements }).then(async () => { document.activeElement?.blur(); matieres(); dessinerMateriaux(); await rafraichir(); toast(`« ${titre(z)} » : ${changements.statut === "incertain" ? "incertaine" : changements.matiere ? lisible(changements.matiere) : "raison enregistrée"}`); }).catch(() => {});
  t.onchange = () => t.value.trim() && changer({ raison: t.value.trim() });
  const choix = el("select", { onchange: ev => ev.target.value === "?" ? changer({ statut: "incertain" }) : changer({ statut: "sur", matiere: ev.target.value }) }, ...S.etat.materiaux.map(m => el("option", { value: m.nom }, lisible(m.nom))), el("option", { value: "?" }, "incertaine")); choix.value = z.statut === "incertain" ? "?" : z.matiere;
  remplir($("zoneChoisie"), el("div", { class: "ligne", title: "Change toute la zone, dans toutes les poses" }, el("label", {}, `Toute la zone « ${titre(z)} »`), choix), z.statut === "incertain" ? t : null);
};
const choisirOutilAtelier = choisirOutil; choisirOutil = function (o) { choisirOutilAtelier(o); if (R.mode === "peindre") dessinerMateriaux(); };
function prendre(id) { S.materiau = id; if (["gomme", "pipette", "main"].includes(S.outil)) choisirOutil("pinceau"); dessinerMateriaux(); }
async function nouvelleZone(statut) {
  const nom = $("nomZone").value.trim().toLowerCase().replace(/\s+/g, "_"); if (!nom) { $("nomZone").focus(); return toast("Donnez d'abord un nom à la zone."); }
  const connue = S.etat.materiaux.some(m => m.nom === $("matiereZone").value), matiere = $("matiereZone").value === "+" ? nom : $("matiereZone").value;
  await geste("nouvelle_zone", { nom, statut, matiere: statut === "sur" ? matiere : null, raison: "" });
  S.materiau = [...R.zones.values()].find(z => z.nom === nom).id; $("nomZone").value = ""; choisirOutil("pinceau"); dessinerMateriaux(); matieres(); toast(`Zone « ${lisible(nom)} » créée${connue || statut !== "sur" ? "" : ", avec sa nouvelle matière"}. Peignez-la.`);
}
function matieres() { $("matiereZone").replaceChildren(...S.etat.materiaux.map(m => el("option", { value: m.nom }, lisible(m.nom))), el("option", { value: "+" }, "nouvelle matière, du même nom")); }
async function peindre(pixels, valeur) {
  let u0 = S.w, v0 = S.h, u1 = -1, v1 = -1;
  for (let i = 0; i < pixels.length; i++) if (pixels[i]) { const x = i % S.w, y = (i - x) / S.w; if (x < u0) u0 = x; if (x > u1) u1 = x; if (y < v0) v0 = y; if (y > v1) v1 = y; }
  if (u1 < 0) return; const w = u1 - u0 + 1, h = v1 - v0 + 1, corps = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) corps.set(pixels.subarray((v0 + y) * S.w + u0, (v0 + y) * S.w + u0 + w), y * w);
  if (valeur) { for (let i = 0; i < pixels.length; i++) if (pixels[i]) S.etiquettes[i] = valeur; rendre(); }
  const r = await envoyer(`/api/pose/${S.poses[S.index]}/peindre?zone=${valeur}&boite=${v0},${u0},${h},${w}`, corps).catch(() => null); R.cadres = {};
  if (r && !r.peintes) toast("Rien à changer ici."); if (R.enCours <= 1) await rafraichir(); if (R.mode === "peindre") dessinerMateriaux();
}
appliquerHors = function (valeur) {
  const px = cHors.getImageData(0, 0, S.w, S.h).data, pixels = new Uint8Array(S.w * S.h); cHors.clearRect(0, 0, S.w, S.h);
  for (let i = 0, p = 3; i < pixels.length; i++, p += 4) if (px[p] >= 128 && S.masque[i]) pixels[i] = 1;
  return peindre(pixels, valeur);
};
seau = function (x, y) {
  x = Math.floor(x); y = Math.floor(y); if (x < 0 || y < 0 || x >= S.w || y >= S.h) return; const E = S.etiquettes, w = S.w, depart = E[y * w + x]; if (!depart || depart === 255 || depart === S.materiau) return;
  const vu = new Uint8Array(E.length), pile = [y * w + x]; vu[pile[0]] = 1;
  while (pile.length) { const i = pile.pop(), xi = i % w; for (const j of [xi > 0 ? i - 1 : -1, xi < w - 1 ? i + 1 : -1, i - w, i + w]) if (j >= 0 && j < E.length && !vu[j] && E[j] === depart) { vu[j] = 1; pile.push(j); } }
  return peindre(vu, S.materiau);
};
pipette = function (x, y) { const e = S.etiquettes[Math.floor(y) * S.w + Math.floor(x)]; if (R.zones.has(e)) { prendre(e); toast("Zone : " + titre(R.zones.get(e))); } };
enregistrer = async function () { await R.file; toast("Tout est déjà enregistré, au fur et à mesure."); };
async function reculer(nom) {
  const r = await geste(nom).catch(() => null), g = r?.geste; if (!g) return toast(nom === "annuler" ? "Rien à annuler." : "Rien à rétablir."); R.cadres = {}; const verbe = nom === "annuler" ? "Annulé" : "Rétabli";
  if (g.action === "paire") { R.p = S.session.paires.findIndex(p => p.id === g.paire); toast(`${verbe} : paire ${R.p + 1}`); if (R.mode !== "paires") await changerMode("paires"); else await montrerPaire(0); }
  else if (g.action === "doute") { const i = S.session.questions.findIndex(z => z.id === g.zone); toast(`${verbe} : réponse sur « ${titre(S.session.questions[i])} »`); R.q = i; if (R.mode !== "doutes") await changerMode("doutes"); else await montrerDoute(i); }
  else { toast(`${verbe} : ${g.action === "peindre" ? "trait en pose " + g.pose : lisible(g.action)}`); if (g.action === "peindre" && R.mode !== "paires" && g.pose !== S.poses[S.index]) await memePoint(g.pose); }
  if (S.info) await rafraichir(); if (R.mode === "peindre") { matieres(); dessinerMateriaux(); }
}
annuler = () => reculer("annuler"); retablir = () => reculer("retablir");

// ---------- Image affichée ----------
function cacherZones(caches) { $("voirEtiquettes").checked = !caches; affichage(); $("bZones").textContent = caches ? "Montrer les zones (X)" : "Cacher les zones (X)"; }
const filtre = (vue = S.vue) => `brightness(${$("lumi").value / 100 * (vue === "mediane" ? S.session.reglages.gain_mediane ?? 1 : 1)}) contrast(${$("contraste").value / 100})`;
const affichageCommun = affichage; affichage = function () { affichageCommun(); fond.style.filter = filtre(); fond2.style.filter = filtre(S.vue2); };
async function choisirVue(v) { S.vue = v; boutonsImage(); if (R.mode === "paires") return dessinerPaire(); await changerVue(v); affichage(); }
function choisirLampe(i, garder) { if (!garder) arreterLecture(); S.led = (i + S.session.n_led) % S.session.n_led; $("led").value = S.led; return choisirVue("led"); }
function boutonsImage() { document.querySelectorAll("#image .boutons button").forEach(b => b.classList.toggle("actif", b.dataset.vue === S.vue)); $("lampe").value = S.led; $("lampeNum").textContent = S.vue === "led" ? `lampe ${S.led}` : "—"; if (R.mode === "paires") document.querySelectorAll(".bande i").forEach(e => e.classList.toggle("actif", S.vue === "led" && +e.dataset.led === S.led)); }
function arreterLecture() { clearInterval(R.lecture); R.lecture = null; if ($("bLire")) $("bLire").textContent = "▶ Faire défiler les lampes (L)"; }
function lire() { if (R.lecture) return arreterLecture(); $("bLire").textContent = "■ Arrêter"; R.lecture = setInterval(() => choisirLampe(S.led + 1, true), 220); }

// ---------- Validation, aide ----------
function voile(...contenu) { $("voile").firstChild.replaceChildren(...contenu); $("voile").style.display = "flex"; }
const fermerVoile = () => { $("voile").style.display = "none"; };
function demanderValidation() {
  const q = S.session.questions.filter(z => !douteFait(z)), p = S.session.paires.filter(x => !paireFaite(x));
  voile(el("h2", {}, `Valider ${S.session.objet} ?`), q.length ? el("p", {}, `${q.length} question(s) sans réponse : ${q.map(titre).join(", ")}. La proposition sera gardée telle quelle pour elles.`) : el("p", {}, "Toutes les zones douteuses ont une réponse."),
    p.length ? el("p", {}, `${p.length} paire(s) sans réponse : l'avis de la proposition sera gardé, à son nom.`) : el("p", {}, "Toutes les paires ont une réponse."), el("p", {}, "Rien n'est publié. Vous pourrez encore corriger, puis valider de nouveau."),
    el("div", { class: "deux" }, el("button", { onclick: fermerVoile }, "Continuer la relecture"), el("button", { class: "principal", id: "bOui", onclick: valider }, "Valider l'objet")));
}
async function valider() {
  $("bOui").disabled = true; $("bOui").textContent = "Écriture…"; const r = await geste("valider").catch(() => null); if (!r) return fermerVoile();
  voile(el("h2", {}, "Objet validé"), el("p", {}, `${r.bilan.doutes} doutes et ${r.bilan.paires} paires tranchés par vous, ${(100 * r.bilan.part_repeinte).toFixed(2)} % de la surface repeinte.`), el("p", {}, "Écrit dans " + r.dossier), el("p", {}, "Vous pouvez fermer cette page et le dire à Claude."), el("button", { class: "principal", onclick: fermerVoile }, "Fermer"));
}
basculerAide = function () {
  if ($("voile").style.display === "flex") return fermerVoile(); const k = t => `<kbd>${t}</kbd>`, d = el("div");
  d.innerHTML = `<h2>Relire ${S.session.objet}</h2><p>Une zone pleine est sûre. Une zone <b style="color:#ff6fe0">hachurée</b> est incertaine et sort de la note. Tout s'enregistre à chaque geste. Vous pouvez fermer et reprendre plus tard.</p>
  <p><b>1. Doutes.</b> Une question par zone. ${k("1")} ${k("2")}… répondent, ${k("0")} laisse incertain, ${k("Entrée")} suit la proposition. La question suivante vient toute seule. ${k("↑")} ${k("↓")} : autre pose qui voit la zone.</p>
  <p><b>2. Paires.</b> A et B, même matière ou non : ${k("1")} pareil, ${k("2")} pareil mais finition différente, ${k("3")} différent, ${k("4")} je ne sais pas. ${k("D")} avant de répondre : pas très sûr. Sur un clavier français, les touches du haut marchent sans Maj.</p>
  <p><b>3. Peindre.</b> Choisir une zone à droite, puis peindre sur la photo : ${k("B")} pinceau, ${k(",")} ${k(";")} taille, ${k("L")} lasso, ${k("G")} pot, ${k("E")} gomme (remet la proposition), ${k("I")} pipette. La retouche se voit dans toutes les poses. La liste sous les zones change la matière de toute une zone, ou la rend incertaine.</p>
  <p><b>Lire les indices.</b> Reflet : ce qu'une lampe ajoute quand elle se reflète comme dans un miroir. 0 : aucun reflet, 1 : autant de lumière qu'un papier blanc parfait. Relief : hauteur moyenne des bosses autour de chaque point, en millièmes de millimètre (µm). Les annotateurs cités sont des agents, pas des personnes : ils ont travaillé sans se voir.</p>
  <p><b>Partout.</b> Molette : zoom. ${k("Espace")} ou glisser : déplacer. ${k("0")} en mode Peindre, ou double-clic : tout voir. ${k("←")} ${k("→")} : lampe. ${k("V")} : autre image. ${k("X")} : cacher les zones. ${k("Ctrl Z")} ${k("Ctrl Y")} : annuler, rétablir. ${k("Page suiv.")} : question, paire ou pose suivante. Dans la bande du bas, un point rose marque les poses qui montrent le mieux la zone, les pâles la montrent mal.</p>`;
  voile(d, el("button", { class: "principal", onclick: fermerVoile }, "Commencer"));
};

window.addEventListener("unhandledrejection", ev => toast("Erreur : " + (ev.reason?.message || ev.reason), 8000));

// ---------- Clavier : passe avant celui de l'atelier ----------
window.addEventListener("keydown", ev => {
  const k = ev.key, texte = /^(TEXTAREA|SELECT)$/.test(ev.target.tagName) || (ev.target.tagName === "INPUT" && ev.target.type === "text"), pris = f => { ev.preventDefault(); ev.stopImmediatePropagation(); f(); };
  if ($("voile").style.display === "flex") { if (k === "Escape") pris(fermerVoile); else if (k !== "Enter" && k !== "Tab") pris(() => {}); return; }
  if (texte) {
    ev.stopImmediatePropagation(); if (k === "Escape") ev.target.blur();
    if (k === "Enter" && ev.target.id === "autreMatiere") { ev.preventDefault(); autreMatiere(ev.target.value); }
    return;
  }
  if (R.mode === "peindre" && (k === "[" || k === "]")) return;  // AltGr + 5 et AltGr + ) sur un clavier français : la taille, pas la zone 5
  if (ev.ctrlKey || ev.metaKey || ev.altKey || ev.getModifierState("AltGraph")) return;
  if (k.toLowerCase() === "x") return pris(() => cacherZones($("voirEtiquettes").checked));
  if (k === "?") return pris(basculerAide); if (k === "ArrowRight") return pris(() => choisirLampe(S.led + 1)); if (k === "ArrowLeft") return pris(() => choisirLampe(S.led - 1));
  if (k.toLowerCase() === "v") return pris(() => { const v = IMAGES.map(x => x[0]); choisirVue(v[(v.indexOf(S.vue) + 1) % v.length]); });
  const chiffre = /^(Digit|Numpad)([0-9])$/.exec(ev.code)?.[2] ?? (/^[0-9]$/.test(k) ? k : null);
  if (ev.repeat && R.mode !== "peindre" && (chiffre !== null || k === "Enter")) return pris(() => {});  // touche tenue : une seule réponse
  if (R.mode === "doutes") {
    if (chiffre !== null) return pris(() => { const o = options(question()).find(x => x.cle === chiffre); if (o) repondreDoute(o); });
    if (k === "Enter") return pris(() => { const z = question(), o = options(z).find(x => estProposee(z, x)); if (o) repondreDoute(o); });
    if (k === "ArrowDown" || k === "ArrowUp") return pris(async () => { const c = await cadres(question().id); if (!c.length) return; const i = c.findIndex(x => x.pose === S.poses[S.index]), j = (i + (k === "ArrowDown" ? 1 : c.length - 1)) % c.length; allerA(c[j].pose, { cadre: c[j].cadre }); });
    if (k === "PageDown") return pris(() => montrerDoute(R.q + 1)); if (k === "PageUp") return pris(() => montrerDoute(R.q - 1));
    if (k.toLowerCase() === "p") return pris(() => { S.materiau = question().id; changerMode("peindre"); }); if (k.toLowerCase() === "l") return pris(lire); if ("beogihr".includes(k.toLowerCase())) return pris(() => {});
  } else if (R.mode === "paires") {
    if (chiffre >= "1" && chiffre <= "4") return pris(() => repondrePaire(REPONSES[chiffre - 1][0])); if (k.toLowerCase() === "d") return pris(() => { R.pasSur = !R.pasSur; panneauPaire(); });
    if (k === "Enter" || k === "PageDown") return pris(() => { const vide = !paireFaite(paire()); allerPaire(R.p + 1); if (vide) toast("Paire passée sans réponse."); }); if (k === "PageUp") return pris(() => allerPaire(R.p - 1));
    if (k === "ArrowDown") return pris(() => montrerPaire(R.choix + 1)); if (k === "ArrowUp") return pris(() => montrerPaire(R.choix - 1)); if (k.toLowerCase() === "t") return pris(() => { R.avis = !R.avis; panneauPaire(); });
    if (k.toLowerCase() === "l") return pris(lire); if (k !== "Tab") return pris(() => {});
  } else if (R.mode === "peindre") {
    if (k === "," || k === ";") return pris(() => { S.taille = Math.min(80, Math.max(1, S.taille + (k === ";" ? 1 : -1) * (S.taille > 10 ? 3 : 1))); $("taille").value = S.taille; $("tailleNum").textContent = S.taille; dessinerTrace(); });
    if (chiffre !== null) return pris(() => { if (chiffre === "0") return ajuster(); const z = ordreZones()[chiffre - 1]; if (z) prendre(z.id); });
    if (k === "PageDown" || k === "ArrowDown") return pris(() => changerPose(S.poses[(S.index + 1) % S.poses.length])); if (k === "PageUp" || k === "ArrowUp") return pris(() => changerPose(S.poses[(S.index + S.poses.length - 1) % S.poses.length]));
  }
}, true);

// ---------- Mise en place ----------
async function demarrerRelecture() {
  document.body.classList.add("relecture"); const s = S.session; S.poses = s.poses; S.etat = s.etat; S.vue = "maximum"; $("titre").textContent = s.objet; $("onglets").remove();
  const barre = el("div", { class: "modes" }, ...[["doutes", "1. Doutes", "cDoutes"], ["paires", "2. Paires", "cPaires"], ["peindre", "3. Peindre", null]].map(([m, t, c]) => el("div", { class: "mode", id: "m-" + m, onclick: () => changerMode(m) }, t, c ? el("span", { class: "fait", id: c }) : null)));
  $("titre").after(barre); $("enregistrer").remove(); $("aideBouton").before(el("span", { id: "sauve" }), el("button", { id: "bAnnuler", title: "Ctrl+Z", onclick: () => annuler() }, "↶ Annuler"), el("button", { id: "bRetablir", title: "Ctrl+Y", onclick: () => retablir() }, "↷"));
  $("aideBouton").onclick = basculerAide; $("aideBouton").after(el("button", { class: "principal", id: "bValider", onclick: demanderValidation }));
  document.body.append(el("div", { id: "toast" }), el("div", { id: "panne" }, "L'atelier ne répond plus : votre dernier geste n'est pas encore enregistré. Ne fermez pas cette page. Relancez la commande dans le terminal, elle réessaie toute seule."), el("div", { id: "voile" }, el("div")));
  toile.append(el("div", { id: "bulle" }), el("div", { id: "paire" }, ...["photoTout", "photoA", "photoB"].map(i => el("div", { class: "photo", id: i }, el("canvas"), el("span", { class: "titre" }))), el("div", { id: "reaction" }))); $("droite").before(el("div", { id: "film" }));
  $("voirTouche").closest(".ligne").remove();
  const d = $("droite"), anciens = [...d.children], reglages = el("details", {}, el("summary", {}, "Plus de réglages")); reglages.append(...anciens.filter(e => e.classList.contains("calque") && e.id !== "calqueRef"), $("infoPose"));
  const taille = $("taille").closest(".ligne"), materiaux = $("materiaux"); for (const e of anciens) if (e.parentNode === d) e.style.display = "none";
  d.prepend(el("section", { class: "panneau", id: "panneau-doutes" }), el("section", { class: "panneau", id: "panneau-paires" }), el("section", { class: "panneau", id: "panneau-peindre" }, el("div", { class: "note" }, "Choisir une zone, puis peindre sur la photo."), materiaux, el("div", { id: "zoneChoisie" }), taille,
    el("details", {}, el("summary", {}, "Créer une zone"), el("input", { type: "text", id: "nomZone", placeholder: "nom de la zone", style: "width:100%" }), el("div", { class: "deux" }, el("select", { id: "matiereZone" }), el("button", { onclick: () => nouvelleZone("sur") }, "Zone sûre")), el("button", { style: "width:100%", onclick: () => nouvelleZone("incertain") }, "Zone incertaine"))));
  document.querySelector('[data-outil="gomme"]').title = "Gomme : remet la proposition (E)"; const liste = (m, t) => el("section", { class: "liste-" + m }, el("h3", {}, t), el("div", { id: "liste-" + m }));
  d.append(el("section", { id: "image" }, el("h3", {}, "Image affichée"), el("button", { id: "bZones", style: "width:100%;margin-bottom:4px", onclick: () => cacherZones($("voirEtiquettes").checked) }, "Cacher les zones (X)"), el("div", { class: "boutons" }, ...IMAGES.map(([v, t]) => el("button", { "data-vue": v, onclick: () => choisirVue(v) }, t))),
    el("div", { class: "ligne" }, el("input", { type: "range", id: "lampe", min: 0, max: s.n_led - 1, style: "flex:1", oninput: ev => choisirLampe(+ev.target.value) }), el("span", { id: "lampeNum", style: "width:60px" })), el("button", { id: "bLire", style: "width:100%", onclick: lire }), el("div", { class: "ligne", id: "ligneLumi" }, el("label", {}, "Luminosité")), reglages), liste("doutes", "Toutes les questions"), liste("paires", "Toutes les paires"));
  materiaux.style.display = taille.style.display = ""; $("ligneLumi").append($("lumi")); $("lumi").value = s.reglages.luminosite; for (const id of ["opacite", "voirEtiquettes", "voirFond", "opFond", "voirFond2", "opFond2", "mode2", "contraste", "opTrace"]) $(id).oninput = () => affichage(); $("led").max = $("led2").max = s.n_led - 1; $("opacite").value = 45;
  $("lumi").oninput = () => { affichage(); if (R.mode === "paires") { dessinerPaire(); clearTimeout(R.retard); R.retard = setTimeout(bandes, 200); } };
  $("vue").onchange = () => choisirVue($("vue").value === "led" ? "led" : $("vue").value); $("led").oninput = () => choisirLampe(+$("led").value);
  recevoir(s.etat); arreterLecture(); matieres(); boutonsImage(); afficherSauvegarde(); film(); vignettes();
  $("paire").addEventListener("wheel", ev => { ev.preventDefault(); ev.stopPropagation(); R.grossir = Math.min(4, Math.max(.4, (R.grossir || 1) * Math.exp(-ev.deltaY * .0015))); dessinerPaire(); }, { passive: false });
  toile.addEventListener("dblclick", () => { if (R.mode !== "paires" && S.outil === "main") ajuster(); });
  toile.addEventListener("mousemove", ev => { if (R.mode === "paires" || !S.etiquettes) return; const [x, y] = point(ev).map(Math.floor), e = x >= 0 && y >= 0 && x < S.w && y < S.h ? S.etiquettes[y * S.w + x] : 0, z = R.zones.get(e), b = $("bulle"); $("message").textContent = e === 255 ? "trou du scan : pixel hors de la note" : "";
    if (!z || S.trace || glisse || (z.statut === "sur" && R.mode === "peindre" && S.outil !== "main")) { b.style.display = "none"; return; }
    b.textContent = `${titre(z)} : ${z.statut === "incertain" ? "incertain. " + (z.raison || "") : lisible(z.matiere) + (z.finition ? ", finition " + lisible(z.finition) : "")}`; const r = toile.getBoundingClientRect(); b.style.display = "block"; b.style.left = Math.min(ev.clientX - r.left + 16, r.width - 330) + "px"; b.style.top = Math.min(ev.clientY - r.top + 18, r.height - 90) + "px"; });
  toile.addEventListener("mouseleave", () => $("bulle").style.display = "none"); redimensionner();
  const q = s.questions.findIndex(z => !douteFait(z)), p = s.paires.findIndex(x => !paireFaite(x)); R.q = Math.max(q, 0); R.p = Math.max(p, 0);
  await changerMode(q >= 0 || p < 0 ? (s.questions.length ? "doutes" : "peindre") : "paires"); if (!s.etat.gestes) basculerAide(); else toast(`Reprise : ${s.etat.gestes} gestes déjà enregistrés.`, 4000);
}
redimensionner = function () {  // garde le zoom et le point du milieu, au lieu de tout recadrer
  const r = toile.getBoundingClientRect();
  if (R.taille && S.info) { S.dx += (r.width - R.taille[0]) / 2; S.dy += (r.height - R.taille[1]) / 2; transformer(); }
  R.taille = [r.width, r.height]; if (R.mode === "paires") dessinerPaire();
};
const transformerAtelier = transformer; transformer = function () { transformerAtelier(); scene.classList.toggle("pixels", S.zoom > 5); };
