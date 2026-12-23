// Rejoue le journal de la réunion : en direct, en différé ou en démo. Tout texte reçu passe par textContent.
import { creerSalle, EQUIPES } from './salle.js';
import { lireLot, euros, montantsVerdict } from './lecture.js';

const $ = id => document.getElementById(id);
const calme = matchMedia('(prefers-reduced-motion: reduce)').matches;
const jeton = document.querySelector('meta[name=jeton]').content;
// Tous les textes viennent de langues/<langue>.json. Le serveur écrit la langue choisie dans <html lang>.
const langue = document.documentElement.lang;
const TEXTES = await (await fetch(`langues/${langue}.json`)).json();
const remplir = (modele, params = {}) => modele.replace(/\{(\w+)\}/g, (m, k) => params[k] ?? m);
const t = (cle, params) => remplir(TEXTES.page[cle], params);
for (const e of document.querySelectorAll('[data-t]')) e.textContent = t(e.dataset.t);
for (const a of ['aria-label', 'placeholder']) for (const e of document.querySelectorAll(`[data-t-${a}]`)) e.setAttribute(a, t(e.getAttribute(`data-t-${a}`)));
const NOMS = Object.fromEntries(Object.entries(TEXTES.equipes).map(([k, e]) => [k, e.nom]));
const ACTEURS = Object.keys(NOMS);
// Une phrase fixe porte un code, traduit ici. Les phrases des IA et les anciennes réunions n'ont que `texte`.
const phrase = ({ code, params, texte = '' }) => Object.hasOwn(TEXTES.journal, code)
  ? remplir(TEXTES.journal[code], { ...params, equipes: Array.isArray(params?.equipes) ? params.equipes.map(k => NOMS[k] ?? k).join(', ') : undefined }) : texte;
const COULEURS = { ...Object.fromEntries(Object.entries(EQUIPES).map(([k, e]) => [k, e.couleur])), decideur: '#ffc629' };
const element = (nom, texte, parent) => { const e = document.createElement(nom); if (texte) e.textContent = texte; parent?.append(e); return e; };
const prixLocal = (prix, devise) => `${prix.toLocaleString(langue)} ${devise ?? ''}`.trim();

// ---------- Salle ----------
const etiquettes = {};
for (const [cle, nom] of Object.entries(NOMS)) {
  const e = element('div', '', $('etiquettes'));
  e.className = 'etiquette'; e.style.setProperty('--c', COULEURS[cle]);
  element('i', '', e); element('span', nom, e); etiquettes[cle] = { e, note: element('small', '', e) };
}
const petit = matchMedia('(max-width: 820px)');
let orateur = null, salle = null;
try { salle = creerSalle($('toile'), { calme, image: placer, marge: () => petit.matches ? 0 : document.querySelector('.panneau').offsetWidth }); } catch (e) { console.warn(e); $('sans3d').hidden = false; $('toile').hidden = $('etiquettes').hidden = true; }
window.salle = salle;

function placer() {
  if (!salle) return;
  const l = $('toile').clientWidth, g = petit.matches ? 8 : document.querySelector('.panneau').offsetWidth + 16;
  for (const [cle, { e }] of Object.entries(etiquettes)) {
    const p = salle.point(cle), demi = e.offsetWidth / 2;
    e.style.transform = `translate(${Math.min(l - demi * 2 - 8, Math.max(g, p.x - demi))}px, ${Math.max(6, p.y - e.offsetHeight)}px)`;
  }
  if (orateur && !petit.matches) {
    const b = $('bulle'), p = salle.point(orateur, 2.3);
    b.style.transform = `translate(${Math.min(l - b.offsetWidth - 16, Math.max(g, p.x - b.offsetWidth / 2))}px, ${Math.max(16, p.y - b.offsetHeight)}px)`;
  }
}
function dire(acteur, texte) {
  if (!salle) return;
  if (orateur) etiquettes[orateur].e.classList.remove('parle');
  orateur = acteur;
  $('bulle').hidden = !acteur;
  if (acteur) { $('bulle').children[0].textContent = NOMS[acteur]; $('bulle').children[1].textContent = texte; etiquettes[acteur].e.classList.add('parle'); }
  salle?.parler(acteur);
  placer();
}
let entreePrix = null;
function noter(acteur, texte, gardePrix = false) {
  const li = document.createElement('li');
  li.style.setProperty('--c', COULEURS[acteur] ?? '#fff');
  element('i', '', li); element('b', NOMS[acteur] ?? t('reunion'), li); element('span', texte, li);
  $('journal').prepend(li);
  if (gardePrix) entreePrix = li;
  if ($('journal').children.length > 7) {
    const journal = $('journal');
    (journal.lastChild === entreePrix ? journal.children[6] : journal.lastChild).remove();
  }
}
const note = (acteur, texte) => { if (etiquettes[acteur]) etiquettes[acteur].note.textContent = texte; };

// ---------- Un événement du journal devient un geste ----------
const PAROLES = new Set(['avis', 'vote', 'parole']);

async function jouer(l, ev, instantane) {
  const { type, acteur } = ev, texte = phrase(ev);
  if (type === 'debut') {
    $('drapeau').hidden = !ev.demo;
    $('sujet').textContent = texte;
    $('phase').textContent = t('arrivent');
    salle?.mur({ haut: t('question_du_jour'), gros: texte });
    if (salle) {
      if (instantane || l.rapide) salle.entrer(true);
      else {
        await Promise.race([salle.entrer(), attendre(l, 16000)]);
        if (!active(l)) return;
        l.couper?.();
        if (l.rapide) salle.entrer(true);
      }
      $('etiquettes').classList.add('la');
    }
    $('phase').textContent = t('tous_la');
  } else if (type === 'travaille') {
    if (etiquettes[acteur]) { etiquettes[acteur].e.classList.remove('panne'); note(acteur, texte); }
    salle?.etat(acteur, 'travaille');
    $('phase').textContent = t('travaillent');
    if (!salle) noter(acteur, texte);
  } else if (type === 'repos') {
    salle?.etat(acteur, 'repos'); note(acteur, '');
  } else if (type === 'absent') {
    salle?.etat(acteur, 'absent'); note(acteur, t('sans_vote')); noter(acteur, texte);
  } else if (type === 'panne') {
    salle?.etat(acteur, 'panne'); note(acteur, t('en_panne')); etiquettes[acteur]?.e.classList.add('panne'); noter(acteur, texte);
  } else if (type === 'sujet') {
    $('sujet').textContent = ev.ticker; noter('decideur', t('sujet_du_jour', { ticker: ev.ticker }));
  } else if (type === 'entreprise') {
    $('sujet').textContent = texte;
    const prix = ev.prix == null ? '' : prixLocal(ev.prix, ev.devise);
    if (salle) salle.mur({ haut: ev.ticker, gros: texte, bas: prix, courbe: ev.courbe });
    else noter(acteur, prix ? t('entreprise_prix', { nom: texte, prix }) : texte, Boolean(prix));
  } else if (PAROLES.has(type)) {
    if (type === 'vote') { salle?.voter(acteur, ev.vote, instantane); note(acteur, ''); $('phase').textContent = t('votent'); }
    else if (type === 'avis') { note(acteur, t(`avis_${ev.position}`)); $('phase').textContent = t('donnent_avis'); }
    noter(acteur, type === 'vote' ? `${t(ev.vote).toUpperCase()}. ${texte}` : texte);
    if (!instantane && !l.rapide) {
      dire(acteur, texte);
      await attendre(l, Math.min(5200, 1700 + texte.length * 26));
      if (!active(l)) return;
      dire(null);
    }
  } else if (type === 'verdict') montrerVerdict(ev, texte, instantane);
  else if (type === 'fin') terminer(texte);
}

function montrerVerdict(ev, raison, instantane) {
  document.body.dataset.etat = 'verdict';
  dire(null);
  const achat = ev.verdict === 'acheter';
  $('sujet').textContent = ev.nom;
  $('phase').textContent = t('decision');
  const decision = t(ev.verdict);
  $('verdict').textContent = decision;
  $('annonce').textContent = decision;
  $('verdict').classList.toggle('sans-animation', instantane);
  $('raison').textContent = raison;
  const dl = $('chiffres'); dl.replaceChildren();
  const ligne = (a, b) => { element('dt', a, dl); element('dd', b, dl); };
  const { mise, perte } = montantsVerdict(ev);
  const miseAffichee = mise === null ? null : euros(mise, langue);
  const perteAffichee = perte === null ? t('toute_mise') : euros(perte, langue);
  if (miseAffichee !== null) ligne(t('mise'), miseAffichee);
  if (achat) ligne(t('peut_perdre'), perteAffichee);
  const d = $('detail'); d.replaceChildren();
  const bloc = (titre, texte) => { if (texte) { element('h3', titre, d); element('p', texte, d); } };
  for (const [r, v] of Object.entries(ev.votes)) bloc(`${NOMS[r]} : ${v ? t(v.vote) : t('pas_de_vote')}`, v?.phrase || (v ? '' : t('aucun_vote')));
  bloc(t('risque'), ev.risque);
  bloc(t('evenement'), ev.evenement);
  if (Number.isFinite(ev.stop_prix) && ev.stop_prix > 0) bloc(t('prix_sortie'), t('stop', { prix: prixLocal(ev.stop_prix, ev.devise) }));
  bloc(t('annule'), ev.sortie);
  if (Array.isArray(ev.liens) && ev.liens.length) {
    element('h3', t('sources'), d);
    for (const l of ev.liens) if (typeof l?.url === 'string' && /^https:\/\//.test(l.url)) { const a = element('a', l.titre || l.url, element('p', '', d)); a.href = l.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; }
  }
  $('resultat').hidden = false;
  $('verdict').focus();
  const bas = !achat ? t('mur_rien') : miseAffichee === null ? t('mur_toute_mise') : t('mur_mise', { mise: miseAffichee, perte: perteAffichee });
  salle?.mur({ haut: ev.nom, gros: decision, bas, fond: achat ? '#ffc629' : ev.verdict === 'eviter' ? '#a31f14' : '#ffffff', encre: ev.verdict === 'eviter' ? '#ffffff' : '#14205c' });
  salle?.verdict(instantane);
}

function terminer(texte) {
  dire(null);
  if (texte) { $('phase').textContent = texte; noter(null, texte); }
  for (const c of ACTEURS) salle?.etat(c, 'repos');
  const focus = document.activeElement;
  $('arreter').hidden = $('passer').hidden = $('quitter').hidden = true;
  $('nouvelle').hidden = $('revoir').hidden = false;
  if ([$('arreter'), $('passer'), $('quitter')].includes(focus)) ($('resultat').hidden ? $('sujet') : $('verdict')).focus();
}

// ---------- Commandes ----------
let lecture;
const active = l => lecture === l;
function remplacer(mode, source) {
  const ancienne = lecture;
  lecture = { mode, source, controle: new AbortController(), dernier: 0 };
  ancienne?.controle.abort();
  ancienne?.couper?.();
  return lecture;
}
function attendre(l, ms) {
  return new Promise(resolve => {
    const minuterie = setTimeout(() => l.couper(), ms);
    l.couper = () => { clearTimeout(minuterie); l.couper = null; resolve(); };
  });
}
const etat = (id, depuis = 0) => `/etat?id=${encodeURIComponent(id)}&depuis=${depuis}`;
async function demander(l, chemin, { brut = false, corps } = {}) {
  const options = { signal: l.controle.signal };
  if (corps) Object.assign(options, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jeton': jeton }, body: JSON.stringify(corps)
  });
  const r = await fetch(chemin, options);
  if (!active(l)) return;
  if (brut && !r.ok) throw new Error();
  const d = await (brut ? r.text() : r.json());
  if (!active(l)) return;
  if (!r.ok) throw new Error(d?.erreur || t('programme_ferme'));
  return d;
}
function preparer(l) {
  dire(null);
  salle?.vider();
  entreePrix = null;
  $('suivi').classList.remove('instantane');
  $('annonce').textContent = '';
  $('etiquettes').classList.remove('la');
  for (const { e, note } of Object.values(etiquettes)) { e.className = 'etiquette'; note.textContent = ''; }
  $('journal').replaceChildren(); $('resultat').hidden = true; $('drapeau').hidden = true;
  $('sujet').textContent = t('reunion');
  $('phase').textContent = l.mode === 'replay' ? t('replay_charge') : '';
  $('demande').hidden = true; $('suivi').hidden = false;
  $('arreter').hidden = l.mode !== 'direct';
  $('arreter').disabled = false;
  $('passer').hidden = $('quitter').hidden = l.mode !== 'replay';
  $('nouvelle').hidden = $('revoir').hidden = true;
  document.body.dataset.etat = 'reunion';
  scrollTo({ top: 0 });
  $('sujet').focus();
}
async function derouler(l, evenements, instantane = false) {
  const lot = lireLot(evenements, l.dernier, ACTEURS);
  l.dernier = lot.dernier;
  for (const ev of lot.ignores) console.warn(t('evenement_ignore'), ev);
  if (lot.valides.length) $('suivi').classList.toggle('instantane', instantane);
  let avant = null;
  for (const ev of lot.valides) {
    if (l.mode === 'replay' && !l.rapide && avant !== null) {
      await attendre(l, Math.min(2600, Math.max(0, (ev.t - avant) * 1000)));
      if (!active(l)) return;
    }
    avant = ev.t;
    await jouer(l, ev, instantane);
    if (!active(l)) return;
    if (ev.type === 'fin') return true;
  }
}
async function suivre(id, { premierLot, reprise = false, message } = {}) {
  const l = remplacer('direct', id);
  sessionStorage.setItem('reunion', id);
  preparer(l);
  let vus = 0, echecs = 0, inactive = false;
  while (active(l)) {
    let d;
    try {
      d = premierLot ?? await demander(l, etat(id, vus));
      if (!active(l)) return;
      premierLot = undefined;
      if (!Array.isArray(d?.evenements)) throw new Error();
      echecs = 0;
    } catch {
      if (!active(l)) return;
      if (++echecs === 4) $('phase').textContent = t('programme_muet');
      await attendre(l, 700);
      continue;
    }
    vus += d.evenements.length;
    const fini = await derouler(l, d.evenements, reprise);
    if (!active(l) || fini) return;
    reprise = false;
    if (message) { $('phase').textContent = message; $('arreter').focus(); message = null; }
    // Le processus peut s'arrêter juste avant l'écriture de la dernière ligne.
    const sansSuite = d.en_cours !== id && d.evenements.length === 0;
    if (inactive && sansSuite) { terminer(phrase({ code: 'interrompue' })); return; }
    inactive = sansSuite;
    await attendre(l, 700);
  }
}
async function rejouer(source) {
  if (!source || $('lancer').disabled || (lecture.mode === 'replay' && lecture.source === source && $('revoir').hidden)) return;
  const l = remplacer('replay', source);
  preparer(l);
  const demo = source === 'demo';
  try {
    const d = await demander(l, demo ? 'demo.jsonl' : etat(source), { brut: demo });
    if (!active(l)) return;
    const evs = demo ? d.split('\n').filter(x => x.trim()).map(x => {
      try { return JSON.parse(x); } catch { return x; }
    }) : d.evenements;
    if (!Array.isArray(evs)) throw new Error();
    $('phase').textContent = '';
    const fini = await derouler(l, evs);
    if (!active(l) || fini) return;
    terminer(t('replay_incomplet'));
  } catch {
    if (active(l)) terminer(t('replay_echoue'));
  }
}
async function chargerPassees(l) {
  try {
    const passees = await demander(l, '/passees');
    if (!active(l)) return;
    const s = $('passees'), choix = s.value;
    s.replaceChildren(new Option(t('choisir'), ''));
    for (const r of passees) s.add(new Option(`${r.nom} : ${t(r.verdict)}`, r.id));
    if (passees.some(r => r.id === choix)) s.value = choix;
    $('ouvrir').disabled = !s.value;
    $('bloc-passees').hidden = !passees.length;
  } catch { /* la liste est un plus : la page marche sans elle */ }
}
$('demande').addEventListener('submit', async e => {
  e.preventDefault();
  const b = $('lancer'), montant = $('montant').value;
  if (b.disabled || $('demande').hidden) return;
  const l = remplacer('accueil');
  b.disabled = $('demo').disabled = $('ouvrir').disabled = true;
  $('erreur').hidden = true;
  try {
    const d = await demander(l, '/lancer', { corps: { question: $('question').value, montant: montant ? Number(montant) : null } });
    if (!active(l)) return;
    if (!d.id) throw new Error(t('programme_ferme'));
    b.disabled = $('demo').disabled = false;
    suivre(d.id);
  } catch (x) {
    if (!active(l)) return;
    $('erreur').textContent = x instanceof TypeError ? t('programme_ferme') : x.message;
    $('erreur').hidden = false;
    b.disabled = $('demo').disabled = false;
    $('ouvrir').disabled = !$('passees').value;
    chargerPassees(l);
  }
});
$('question').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('demande').requestSubmit(); } });
$('demo').addEventListener('click', () => rejouer('demo'));
$('passees').addEventListener('change', e => { $('ouvrir').disabled = $('lancer').disabled || !e.target.value; });
$('ouvrir').addEventListener('click', () => rejouer($('passees').value));
$('revoir').addEventListener('click', () => rejouer(lecture.source));
$('passer').addEventListener('click', () => { lecture.rapide = true; lecture.couper?.(); });
$('arreter').addEventListener('click', async () => {
  if ($('arreter').disabled) return;
  const l = remplacer('direct', lecture.source);
  $('arreter').disabled = true;
  $('phase').textContent = t('reunion_arretee');
  ($('resultat').hidden ? $('sujet') : $('verdict')).focus();
  dire(null);
  for (const c of ACTEURS) salle?.etat(c, 'repos');
  try {
    await demander(l, '/arreter', { corps: {} });
    if (!active(l)) return;
    terminer(t('reunion_arretee'));
  } catch {
    if (!active(l)) return;
    suivre(l.source, { reprise: true, message: t('arret_echoue') });   // la réunion continue : on la relit
  }
});
const accueil = () => salle?.mur({ haut: t('salle_prete'), gros: t('a_toi'), bas: t('pose_question') });
function revenirAccueil() {
  const l = remplacer('accueil');
  sessionStorage.removeItem('reunion');
  $('suivi').hidden = true; $('demande').hidden = false; document.body.dataset.etat = 'attente';
  $('annonce').textContent = '';
  dire(null); salle?.vider(); $('etiquettes').classList.remove('la');
  accueil(); $('titre').focus();
  chargerPassees(l);
}
$('nouvelle').addEventListener('click', revenirAccueil);
$('quitter').addEventListener('click', revenirAccueil);

const initiale = remplacer('accueil');
chargerPassees(initiale);
document.fonts.ready.then(() => { if (active(initiale)) accueil(); });
async function reprendre() {
  const memoire = sessionStorage.getItem('reunion');
  try {
    const d = await demander(initiale, memoire ? etat(memoire) : '/etat');
    if (!active(initiale)) return;
    const id = d.en_cours ?? memoire;
    if (id) suivre(id, { reprise: true, premierLot: memoire && memoire !== id ? undefined : d });
  } catch { /* l'accueil reste utilisable */ }
}
reprendre();
