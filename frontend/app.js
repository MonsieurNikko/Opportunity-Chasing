// Rejoue le journal de la réunion : en direct, en différé ou en démo. Tout texte reçu passe par textContent.
import { creerSalle, EQUIPES } from './salle.js';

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
// Une phrase fixe porte un code, traduit ici. Les phrases des IA et les anciennes réunions n'ont que `texte`.
const phrase = ({ code, params = {}, texte = '' }) => TEXTES.journal[code]
  ? remplir(TEXTES.journal[code], { ...params, equipes: params.equipes?.map(k => NOMS[k] ?? k).join(', ') }) : texte;
const COULEURS = { ...Object.fromEntries(Object.entries(EQUIPES).map(([k, e]) => [k, e.couleur])), decideur: '#ffc629' };
const attendre = ms => new Promise(r => setTimeout(r, ms));
const euros = n => new Intl.NumberFormat(langue, { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(n);
const element = (nom, texte, parent) => { const e = document.createElement(nom); if (texte) e.textContent = texte; parent?.append(e); return e; };

// ---------- Salle ----------
const etiquettes = {};
for (const [cle, nom] of Object.entries(NOMS)) {
  const e = element('div', '', $('etiquettes'));
  e.className = 'etiquette'; e.style.setProperty('--c', COULEURS[cle]);
  element('i', '', e); element('span', nom, e); etiquettes[cle] = { e, note: element('small', '', e) };
}
const petit = matchMedia('(max-width: 820px)');
let orateur = null, salle = null;
try { salle = creerSalle($('toile'), { calme, image: placer, marge: () => petit.matches ? 0 : document.querySelector('.panneau').offsetWidth }); } catch (e) { console.warn(e); $('sans3d').hidden = false; $('toile').hidden = true; }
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
  if (orateur) etiquettes[orateur].e.classList.remove('parle');
  orateur = acteur;
  $('bulle').hidden = !acteur;
  if (acteur) { $('bulle').children[0].textContent = NOMS[acteur]; $('bulle').children[1].textContent = texte; etiquettes[acteur].e.classList.add('parle'); }
  salle?.parler(acteur);
  placer();
}
function noter(acteur, texte) {
  const li = document.createElement('li');
  li.style.setProperty('--c', COULEURS[acteur] ?? '#fff');
  element('i', '', li); element('b', NOMS[acteur] ?? t('reunion'), li); element('span', texte, li);
  $('journal').prepend(li);
  while ($('journal').children.length > 7) $('journal').lastChild.remove();
}
const note = (acteur, texte) => { if (etiquettes[acteur]) etiquettes[acteur].note.textContent = texte; };

// ---------- Un événement du journal devient un geste ----------
let file = [], lecture = 0, mode = null, dernier = null, vitesse = 1;
const PAROLES = new Set(['avis', 'vote', 'parole']);

async function jouer(ev) {
  const { type, acteur } = ev, texte = phrase(ev);
  if (type === 'debut') {
    $('drapeau').hidden = !ev.demo;
    $('sujet').textContent = texte;
    $('phase').textContent = t('arrivent');
    salle?.mur({ haut: t('question_du_jour'), gros: texte });
    await Promise.race([salle?.entrer(), attendre(vitesse ? 16000 : 0)]);
    $('etiquettes').classList.add('la');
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
    salle?.mur({ haut: ev.ticker, gros: texte, bas: ev.prix ? `${ev.prix.toLocaleString(langue)} ${ev.devise ?? ''}` : '', courbe: ev.courbe });
  } else if (PAROLES.has(type)) {
    if (type === 'vote') { salle?.voter(acteur, ev.vote); note(acteur, ''); $('phase').textContent = t('votent'); }
    else if (type === 'avis') { note(acteur, t(`avis_${ev.position}`)); $('phase').textContent = t('donnent_avis'); }
    noter(acteur, type === 'vote' ? `${t(ev.vote).toUpperCase()}. ${texte}` : texte);
    dire(acteur, texte);
    await pause(Math.min(5200, 1700 + texte.length * 26));
    dire(null);
  } else if (type === 'verdict') montrerVerdict(ev, texte);
  else if (type === 'fin') terminer(texte);
}
// Un saut vers le verdict (vitesse 0) coupe la pause en cours.
let couper = null;
const pause = ms => vitesse ? new Promise(r => { const m = setTimeout(r, ms); couper = () => { clearTimeout(m); r(); }; }) : Promise.resolve();

async function derouler() {
  const moi = ++lecture;
  let avant = null;
  while (moi === lecture) {
    const ev = file.shift();
    if (!ev) { if (mode !== 'direct') return; await attendre(120); continue; }
    if (mode !== 'direct' && avant !== null) await pause(Math.min(2600, Math.max(0, (ev.t - avant) * 1000)));
    if (moi !== lecture) return;
    avant = ev.t;
    await jouer(ev);
  }
}

function montrerVerdict(ev, raison) {
  document.body.dataset.etat = 'verdict';
  dire(null);
  const achat = ev.verdict === 'acheter';
  $('sujet').textContent = ev.nom;
  $('phase').textContent = t('decision');
  $('verdict').textContent = t(ev.verdict);
  $('raison').textContent = raison;
  const dl = $('chiffres'); dl.replaceChildren();
  const ligne = (a, b) => { element('dt', a, dl); element('dd', b, dl); };
  if (achat && ev.montant_donne) { ligne(t('mise'), euros(ev.mise_eur)); ligne(t('peut_perdre'), euros(ev.perte_max_eur)); }
  else if (achat) ligne(t('peut_perdre'), t('toute_mise'));
  else ligne(t('mise'), euros(0));
  const d = $('detail'); d.replaceChildren();
  const bloc = (titre, texte) => { if (texte) { element('h3', titre, d); element('p', texte, d); } };
  for (const [r, v] of Object.entries(ev.votes)) bloc(`${NOMS[r]} : ${v ? t(v.vote) : t('pas_de_vote')}`, v?.phrase || (v ? '' : t('aucun_vote')));
  bloc(t('risque'), ev.risque);
  bloc(t('evenement'), ev.evenement);
  if (ev.stop_prix) bloc('Prix de sortie', t('stop', { prix: `${ev.stop_prix.toLocaleString(langue)} ${ev.devise ?? ''}` }));
  bloc(t('annule'), ev.sortie);
  if (ev.liens?.length) {
    element('h3', t('sources'), d);
    for (const l of ev.liens) if (/^https:\/\//.test(l.url)) { const a = element('a', l.titre || l.url, element('p', '', d)); a.href = l.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; }
  }
  $('resultat').hidden = false;
  salle?.mur({ haut: ev.nom, gros: t(ev.verdict), bas: achat ? (ev.montant_donne ? t('mur_mise', { mise: euros(ev.mise_eur), perte: euros(ev.perte_max_eur) }) : t('mur_toute_mise')) : t('mur_rien'), fond: achat ? '#ffc629' : ev.verdict === 'eviter' ? '#a31f14' : '#ffffff', encre: ev.verdict === 'eviter' ? '#ffffff' : '#14205c' });
  salle?.verdict();
}

function terminer(texte) {
  if (texte) { $('phase').textContent = texte; noter(null, texte); }
  for (const c of Object.keys(NOMS)) salle?.etat(c, 'repos');
  mode = null;
  $('arreter').hidden = $('passer').hidden = true;
  $('nouvelle').hidden = $('revoir').hidden = false;
  chargerPassees();
}

// ---------- Commandes ----------
async function poster(chemin, corps = {}) {
  const r = await fetch(chemin, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jeton': jeton }, body: JSON.stringify(corps) });
  const d = await r.json();
  if (!r.ok) throw new Error(d.erreur);
  return d;
}
function preparer(m, source) {
  lecture++; file = []; mode = m; vitesse = 1; orateur = null; dernier = source;
  salle?.nettoyer(); $('bulle').hidden = true;
  $('etiquettes').classList.remove('la');
  for (const { e, note } of Object.values(etiquettes)) { e.className = 'etiquette'; note.textContent = ''; }
  $('journal').replaceChildren(); $('resultat').hidden = true; $('drapeau').hidden = true;
  $('sujet').textContent = ''; $('phase').textContent = '';
  $('demande').hidden = true; $('suivi').hidden = false;
  $('arreter').hidden = m !== 'direct'; $('passer').hidden = m === 'direct';
  $('nouvelle').hidden = $('revoir').hidden = true;
  document.body.dataset.etat = 'reunion';
  scrollTo({ top: 0 });
}
async function suivre(id) {
  preparer('direct', id);
  derouler();
  let vus = 0, fini = false, rate = 0;
  while (mode === 'direct' && dernier === id && !fini) {
    try {
      const d = await (await fetch(`/etat?id=${id}&depuis=${vus}`)).json();
      vus += d.evenements.length; file.push(...d.evenements); rate = 0;
      fini = d.evenements.some(e => e.type === 'fin');
      if (!fini && d.en_cours !== id && !d.evenements.length) { file.push({ type: 'fin', code: 'interrompue' }); fini = true; }
    } catch { if (++rate === 4) $('phase').textContent = t('programme_muet'); }
    await attendre(700);
  }
}
async function rejouer(source) {
  const demo = source === 'demo';
  const evs = demo ? (await (await fetch('demo.jsonl')).text()).trim().split('\n').map(x => JSON.parse(x)) : (await (await fetch(`/etat?id=${source}&depuis=0`)).json()).evenements;
  salle?.vider();
  preparer('replay', source);
  file = evs; derouler();
}
async function chargerPassees() {
  try {
    const l = await (await fetch('/passees')).json(), s = $('passees');
    s.replaceChildren(new Option(t('choisir'), ''));
    for (const r of l) s.add(new Option(`${r.nom} : ${t(r.verdict)}`, r.id));
    $('bloc-passees').hidden = !l.length;
  } catch { /* la liste est un plus : la page marche sans elle */ }
}
$('demande').addEventListener('submit', async e => {
  e.preventDefault();
  const b = e.submitter ?? document.querySelector('.principal'), montant = $('montant').value;
  b.disabled = true; $('erreur').hidden = true;
  try { const { id } = await poster('/lancer', { question: $('question').value, montant: montant ? Number(montant) : null }); suivre(id); }
  catch (x) { $('erreur').textContent = x instanceof TypeError ? t('programme_ferme') : x.message; $('erreur').hidden = false; }
  b.disabled = false;
});
$('question').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('demande').requestSubmit(); } });
$('demo').addEventListener('click', () => rejouer('demo'));
$('passees').addEventListener('change', e => { if (e.target.value) rejouer(e.target.value); });
$('revoir').addEventListener('click', () => rejouer(dernier));
$('passer').addEventListener('click', () => { vitesse = 0; couper?.(); });
$('arreter').addEventListener('click', async () => { $('arreter').disabled = true; try { await poster('/arreter'); } catch (x) { $('phase').textContent = x.message; } $('arreter').disabled = false; });
$('nouvelle').addEventListener('click', () => {
  lecture++; mode = null; $('suivi').hidden = true; $('demande').hidden = false; document.body.dataset.etat = 'attente';
  salle?.vider(); $('etiquettes').classList.remove('la'); accueil(); $('question').focus();
});
const accueil = () => salle?.mur({ haut: t('salle_prete'), gros: t('a_toi'), bas: t('pose_question') });

chargerPassees();
document.fonts.ready.then(accueil);
fetch('/etat').then(r => r.json()).then(d => { if (d.en_cours) suivre(d.en_cours); }).catch(() => {});
