// Rejoue le journal de la réunion : en direct, en différé ou en démo. Tout texte reçu passe par textContent.
import { creerSalle, EQUIPES } from './salle.js';
import { lireLot, euros, montantsVerdict, perteHaute, ecarter, insecable, minutesDepuis, DEVISES } from './lecture.js';

const $ = id => document.getElementById(id);
// Windows peut demander moins de mouvement : la page obéit, sauf si le lecteur choisit ici le contraire.
const systemeCalme = matchMedia('(prefers-reduced-motion: reduce)').matches;
const calme = systemeCalme && localStorage.getItem('animations') !== 'oui';
const jeton = document.querySelector('meta[name=jeton]').content;
// Tous les textes viennent de langues/<langue>.json. Le serveur écrit la langue choisie dans <html lang>.
const racine = document.documentElement;
let langue = racine.lang, abimee = racine.dataset?.langueAbimee;
const lireLangue = async code => (await fetch(`langues/${code}.json`)).json();
let TEXTES;
try { TEXTES = await lireLangue(langue); if (!TEXTES?.page || !TEXTES.journal || !TEXTES.equipes) throw new Error(); }
catch { abimee = langue; langue = racine.lang = 'fr'; TEXTES = await lireLangue(langue); }
const propre = texte => langue === 'fr' && typeof texte === 'string' ? insecable(texte) : texte;
const devise = DEVISES.includes(racine.dataset?.devise) ? racine.dataset.devise : 'EUR';
let deviseReunion = devise;   // une réunion passée garde la sienne
const argent = valeur => euros(valeur, langue, deviseReunion);
const remplir = (modele, params = {}) => modele.replace(/\{(\w+)\}/g, (m, k) => params[k] ?? m);
const t = (cle, params) => propre(remplir(TEXTES.page[cle], params));
for (const e of document.querySelectorAll('[data-t]')) e.textContent = t(e.dataset.t);
for (const a of ['aria-label', 'placeholder']) for (const e of document.querySelectorAll(`[data-t-${a}]`)) e.setAttribute(a, t(e.getAttribute(`data-t-${a}`)));
if (abimee) { $('avis-langue').textContent = remplir(TEXTES.journal.langue_abimee, { langue: abimee }); $('avis-langue').hidden = false; }
$('unite').textContent = new Intl.NumberFormat(langue, { style: 'currency', currency: devise, currencyDisplay: 'narrowSymbol' }).formatToParts(0).find(p => p.type === 'currency').value;
const NOMS = Object.fromEntries(Object.entries(TEXTES.equipes).map(([k, e]) => [k, e.nom]));
const ACTEURS = Object.keys(NOMS);
// Une phrase fixe porte un code, traduit ici. Les phrases des IA et les anciennes réunions n'ont que `texte`.
const phrase = ({ code, params, texte = '' }) => propre(Object.hasOwn(TEXTES.journal, code)
  ? remplir(TEXTES.journal[code], { ...params, ...Object.fromEntries(['mise', 'perte'].filter(k => params?.[k] != null).map(k => [k, argent(k === 'perte' ? perteHaute(Number(params[k])) : Number(params[k]))])), equipes: Array.isArray(params?.equipes) ? params.equipes.map(k => NOMS[k] ?? k).join(', ') : undefined }) : texte);
const COULEURS = { ...Object.fromEntries(Object.entries(EQUIPES).map(([k, e]) => [k, e.couleur])), decideur: '#d8b15c' };
const element = (nom, texte, parent) => { const e = document.createElement(nom); if (texte) e.textContent = propre(texte); parent?.append(e); return e; };
// GBp : des pence, pas des livres. Intl les lirait comme des livres.
const prixLocal = (prix, devise) => { if (devise === 'GBp') { prix /= 100; devise = 'GBP'; } try { return new Intl.NumberFormat(langue, { style: 'currency', currency: devise, currencyDisplay: 'narrowSymbol' }).format(prix); } catch { return `${prix.toLocaleString(langue)} ${devise ?? ''}`.trim(); } };

// ---------- Salle ----------
const etiquettes = {};
for (const [cle, nom] of Object.entries(NOMS)) {
  const e = element('div', '', $('etiquettes'));
  e.className = 'etiquette'; e.dataset.acteur = cle; e.style.setProperty('--c', COULEURS[cle]);
  element('span', nom, e); etiquettes[cle] = { e, note: element('small', '', e) };
}
const petit = matchMedia('(max-width: 820px)');
let orateur = null, salle = null, devant = false;
try { salle = creerSalle($('toile'), { calme, mots: { oui: t('oui'), non: t('non') }, image: placer, marge: () => petit.matches ? 0 : document.querySelector('.panneau').offsetWidth }); } catch (e) { console.warn(e); $('sans3d').hidden = false; $('toile').hidden = $('etiquettes').hidden = true; }
window.salle = salle;

function placer() {
  if (!salle) return;
  const l = $('toile').clientWidth, g = petit.matches ? 8 : document.querySelector('.panneau').offsetWidth + 16;
  const bas = $('toile').clientHeight - 6, noms = Object.entries(etiquettes).map(([cle, { e }]) => {
    const p = salle.point(cle), w = e.offsetWidth, h = e.offsetHeight;
    return { e, w, h, x: Math.min(l - w - 8, Math.max(g, p.x - w / 2)), y: Math.max(6, p.y - h) };
  });
  for (const { e, h, x, y } of ecarter(noms)) e.style.transform = `translate(${x}px, ${Math.min(bas - h, y)}px)`;
  if (devant && !petit.matches) {   // le Boss est devant nous : la bulle se met à côté de sa tête
    const b = $('bulle'), x = Math.max(g + 260, salle.point('decideur', 1.45).x + 150);
    b.style.transform = `translate(${Math.min(l - b.offsetWidth - 24, x)}px, ${Math.max(24, ($('toile').clientHeight - b.offsetHeight) / 2)}px)`;
  } else if (orateur && !petit.matches) {
    const b = $('bulle'), p = salle.point(orateur, 2.3);
    b.style.transform = `translate(${Math.min(l - b.offsetWidth - 16, Math.max(g, p.x - b.offsetWidth / 2))}px, ${Math.max(16, p.y - b.offsetHeight)}px)`;
  }
}
function dire(acteur, texte, cible = null) {
  if (!salle) return;
  if (orateur) etiquettes[orateur].e.classList.remove('parle');
  orateur = acteur;
  $('bulle').hidden = !acteur;
  if (!Object.hasOwn(NOMS, cible ?? '') || cible === acteur) cible = null;
  if (acteur) { $('bulle').children[0].textContent = cible ? t('repond_a', { qui: NOMS[acteur], cible: NOMS[cible] }) : NOMS[acteur]; $('bulle').children[1].textContent = texte; etiquettes[acteur].e.classList.add('parle'); }
  salle.parler(acteur, cible);
  for (const [k, { e }] of Object.entries(etiquettes)) e.classList.toggle('ecoute', !!acteur && k === cible);
  placer();
}
let entreePrix = null;
function noter(acteur, texte, gardePrix = false) {
  const li = document.createElement('li');
  li.style.setProperty('--c', COULEURS[acteur] ?? '#fff');
  element('b', NOMS[acteur] ?? t('reunion'), li); element('span', texte, li);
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
  const { type, acteur } = ev;
  if (type === 'debut') deviseReunion = DEVISES.includes(ev.devise) ? ev.devise : 'EUR';
  const texte = phrase(ev);
  if (type === 'debut') {
    $('drapeau').hidden = !ev.demo;
    $('sujet').textContent = question = texte;
    salle?.mur({ haut: t('question_du_jour'), gros: texte });
    if (salle) {
      for (const c of ACTEURS) if (!etiquettes[c].note.textContent) note(c, TEXTES.equipes[c].role);   // qui fait quoi
      $('etiquettes').classList.add('la');
    }
    $('phase').textContent = t('tous_la');
  } else if (type === 'travaille') {
    if (etiquettes[acteur]) { etiquettes[acteur].e.classList.remove('panne'); etiquettes[acteur].e.classList.add('pense'); note(acteur, texte); }
    salle?.etat(acteur, 'travaille');
    $('phase').textContent = t('travaillent');
    if (!salle) noter(acteur, texte);
  } else if (type === 'repos') {
    salle?.etat(acteur, 'repos'); etiquettes[acteur]?.e.classList.remove('pense'); note(acteur, '');
  } else if (type === 'absent') {
    if (ev.code === 'pas_besoin' || ev.code === 'rien_a_calculer') $('passer').textContent = t('aller_reponse');   // pas de verdict à attendre
    salle?.etat(acteur, 'absent'); note(acteur, t('sans_vote')); noter(acteur, texte);
  } else if (type === 'panne') {
    salle?.etat(acteur, 'panne'); note(acteur, t('en_panne')); etiquettes[acteur]?.e.classList.add('panne'); noter(acteur, texte);
  } else if (type === 'sujet') {
    $('sujet').textContent = ev.ticker; noter('decideur', t('sujet_du_jour', { ticker: ev.ticker }));
  } else if (type === 'entreprise') {
    $('sujet').textContent = texte;
    const prix = ev.prix == null ? '' : prixLocal(ev.prix, ev.devise);
    entreprise = { ...ev, texte };
    if (salle) salle.mur(ecranPrix());
    else noter(acteur, prix ? t('entreprise_prix', { nom: texte, prix }) : texte, Boolean(prix));
  } else if (PAROLES.has(type)) {
    if (type === 'vote') { salle?.voter(acteur, ev.vote, instantane); note(acteur, ''); $('phase').textContent = t('votent'); }
    else if (type === 'avis') { note(acteur, t(`avis_${ev.position}`)); $('phase').textContent = t('donnent_avis'); }
    noter(acteur, type === 'vote' ? `${t(ev.vote).toUpperCase()}. ${texte}` : texte);
    if (!await parler(l, acteur, texte, instantane, ev.cible)) return;
  } else if (type === 'radar') {
    montrerRadar(l, ev, texte);
    noter(acteur, texte);
    if (!await parler(l, acteur, texte, instantane)) return;
  } else if (type === 'verdict') await montrerVerdict(l, ev, texte, instantane);
  else if (type === 'reponse') await montrerReponse(l, ev, texte, instantane);
  else if (type === 'fin') terminer(texte);
}

// Une parole reste dans la bulle le temps de la lire. Faux si la lecture a changé entre-temps.
async function parler(l, acteur, texte, instantane, cible) {
  if (instantane || l.rapide) return true;
  dire(acteur, texte, cible);
  await attendre(l, Math.min(5200, 1700 + texte.length * 26));
  if (!active(l)) return false;
  dire(null);
  return true;
}

// ---------- Radar : le rapport de recherche ----------
let pisteParTicker = new Map();
const site = url => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; } };
const pourcent = v => new Intl.NumberFormat(langue, { style: 'percent', signDisplay: 'always', maximumFractionDigits: 0 }).format(v / 100);
const dateCourte = d => /^\d{4}-\d\d-\d\d$/.test(d) && !Number.isNaN(Date.parse(d))
  ? new Date(d).toLocaleDateString(langue, { timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric' }) : '';
// Une source par site. Les chiffres viennent de Yahoo, ajouté en dernier.
function sourcesRadar(urls, yahoo) {
  const candidates = (Array.isArray(urls) ? urls : []).map(url => ({ url, titre: site(url) }));
  if (typeof yahoo === 'string') candidates.push({ url: yahoo, titre: 'Yahoo' });
  const vus = new Set();
  return candidates.filter(s => {
    const nom = site(s.url);
    if (typeof s.url !== 'string' || !/^https:\/\//.test(s.url) || !nom || vus.has(nom)) return false;
    vus.add(nom); return true;
  });
}
// Une partie longue du rapport : fermée, avec son nombre dans le titre, cachée si elle est vide.
function ouvrirVolet(cle, nombre) {
  const volet = $(`radar-volet-${cle}`);
  volet.hidden = !nombre; volet.open = false;
  $(`radar-nombre-${cle}`).textContent = nombre ? `(${nombre})` : '';
}
function montrerRadar(l, ev, reponse) {
  $('radar-reponse').textContent = reponse;
  const preuve = ['officiel', 'deux_sources', 'non_confirme'].includes(ev.preuve) ? t(`radar_preuve_${ev.preuve}`) : '';
  $('radar-preuve').textContent = preuve; $('radar-preuve').hidden = !preuve;
  ecrireSources(sourcesRadar(ev.sources), $('radar-sources'));
  for (const id of ['radar-pistes', 'radar-corrections', 'radar-monde', 'radar-evenements', 'radar-relations', 'radar-investisseurs', 'radar-investisseurs-autres', 'radar-signaux', 'radar-faits', 'radar-limites']) $(id).replaceChildren();
  const avis = $('radar-avis'); $('radar-avis-texte').textContent = typeof ev.avis === 'string' ? propre(ev.avis) : ''; avis.hidden = !$('radar-avis-texte').textContent;
  for (const c of ev.corrections ?? []) {
    const li = element('li', '', $('radar-corrections'));
    element('b', c.sujet, li);
    element('p', c.texte, li);
    const sources = element('div', '', li); sources.className = 'sources';
    ecrireSources(sourcesRadar(c.sources), sources);
  }
  $('radar-titre-corrections').hidden = !ev.corrections?.length;
  for (const m of ev.monde ?? []) {
    const li = element('li', '', $('radar-monde'));
    element('b', m.domaine ? m.domaine[0].toUpperCase() + m.domaine.slice(1) : '', li);
    element('p', m.texte, li);
    const sources = element('div', '', li); sources.className = 'sources';
    ecrireSources(sourcesRadar(m.sources), sources);
  }
  ouvrirVolet('monde', ev.monde?.length);
  const achats = ev.investisseurs ?? [];
  for (const [i, a] of achats.entries()) {
    const li = element('li', '', $(i < 5 ? 'radar-investisseurs' : 'radar-investisseurs-autres'));
    element('b', `${a.entreprise} (${a.ticker})`, li);
    const montant = Number.isFinite(a.montant_usd) ? new Intl.NumberFormat(langue, { maximumFractionDigits: 0 }).format(a.montant_usd) : '';
    element('p', t('radar_achat_phrase', { personnes: a.personnes ?? '', montant, date: dateCourte(a.date_operation), publique: dateCourte(a.date_publique) }), li);
    const noms = Array.isArray(a.noms) ? a.noms.map(n => n?.poste ? `${n.nom} (${n.poste})` : n?.nom).filter(Boolean).join(', ') : '';
    if (noms) element('p', noms, li);
    const sources = element('div', '', li); sources.className = 'sources';
    ecrireSources(sourcesRadar(a.url ? [a.url] : []), sources);
  }
  ouvrirVolet('investisseurs', achats.length);
  $('radar-investisseurs-note').hidden = !achats.length;
  $('radar-investisseurs-suite').hidden = achats.length <= 5;
  if (achats.length > 5) $('radar-investisseurs-plus').textContent = t('radar_investisseurs_plus', { n: achats.length - 5 });
  pisteParTicker = new Map();
  for (const p of ev.pistes) {
    const li = element('li', '', $('radar-pistes')), c = p.chiffres && typeof p.chiffres === 'object' ? p.chiffres : {};
    element('b', p.entreprise, li);
    if (typeof p.cause === 'string' && p.cause) element('p', t('radar_cause', { cause: p.cause }), li);
    const raison = element('p', '', li); raison.className = 'raison';  // vide jusqu'au choix des équipes
    const chiffres = [
      Number.isFinite(c.prix) && prixLocal(c.prix, c.devise),
      Number.isFinite(c.multiple_benefices) && t('radar_benefices', { n: c.multiple_benefices.toLocaleString(langue, { maximumFractionDigits: 1 }) }),
      Number.isFinite(c.variation_1an_pct) && t('radar_variation', { n: pourcent(c.variation_1an_pct) })
    ].filter(Boolean);
    if (chiffres.length) element('p', chiffres.join(' · '), li);
    if (Number.isFinite(c.objectif_analystes) && Number.isInteger(c.nb_analystes) && c.nb_analystes >= 3 && Number.isFinite(c.ecart_objectif_pct))
      element('p', t('radar_objectif_analystes', { objectif: prixLocal(c.objectif_analystes, c.devise), ecart: new Intl.NumberFormat(langue, { style: 'percent', signDisplay: 'always', minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(c.ecart_objectif_pct / 100), avis: c.nb_analystes.toLocaleString(langue) }), li);
    if (typeof p.pourquoi === 'string' && p.pourquoi) element('p', p.pourquoi, li);
    if (typeof p.risque === 'string' && p.risque) element('p', t('radar_risque', { risque: p.risque }), li);
    if (typeof p.correction === 'string' && p.correction) element('p', t('radar_correction', { texte: p.correction }), li);
    const jour = dateCourte(p.date);
    element('p', jour ? [t('radar_date', { date: jour }), typeof p.evenement === 'string' ? p.evenement : ''].filter(Boolean).join('. ') : t('radar_date_inconnue'), li);
    const sources = element('div', '', li); sources.className = 'sources';
    ecrireSources(sourcesRadar(p.sources, c.source), sources);
    pisteParTicker.set(p.ticker, raison);
  }
  const titres = ev.faits.some(f => typeof f.titre === 'string' && f.titre);
  ouvrirVolet('evenements', ev.faits.filter(f => typeof f.titre === 'string' && f.titre).length); $('radar-titre-pistes').hidden = !titres;
  for (const f of ev.faits) {
    const titre = typeof f.titre === 'string' && f.titre;
    const li = element('li', '', titre ? $('radar-evenements') : $('radar-faits'));
    if (titre) element('b', f.titre, li);
    for (const [cle, champ] of [['passe', 'avant'], ...(titre ? [['texte', 'maintenant']] : []), ['futur', 'futur'], ['effets', 'effets']]) {
      if (typeof f[cle] === 'string' && f[cle]) element('p', t(`radar_${champ}`, { texte: f[cle] }), li);
    }
    if (!titre) element('p', f.texte, li);
    if (titre && ['officiel', 'deux_sources', 'non_confirme'].includes(f.preuve)) element('p', t(`radar_preuve_${f.preuve}`), li);
    if (typeof f.correction === 'string' && f.correction) element('p', t('radar_correction', { texte: f.correction }), li);
    const sources = element('div', '', li); sources.className = 'sources';
    ecrireSources(sourcesRadar(f.sources), sources);
  }
  for (const r of ev.relations ?? []) {
    const li = element('li', '', $('radar-relations'));
    element('b', r.titre, li);
    for (const [cle, champ] of [['mecanisme', 'mecanisme'], ['prevision', 'futur'], ['touches', 'touches']]) {
      if (typeof r[cle] === 'string' && r[cle]) element('p', t(`radar_${champ}`, { texte: r[cle] }), li);
    }
    element('p', t(r.statut === 'prouve' ? 'radar_lien_prouve' : 'radar_lien_hypothese'), li);
    const sources = element('div', '', li); sources.className = 'sources';
    ecrireSources(sourcesRadar(r.sources), sources);
  }
  ouvrirVolet('relations', ev.relations?.length);
  for (const s of ev.signaux ?? []) {
    const li = element('li', '', $('radar-signaux'));
    element('p', s.titre, li);
    const sources = element('div', '', li); sources.className = 'sources';
    ecrireSources(sourcesRadar(s.sources), sources);
  }
  $('radar-lus').hidden = !ev.signaux?.length;
  $('radar-lus-titre').textContent = t('radar_lus', { n: ev.signaux?.length ?? 0 });
  for (const limite of ev.limites) element('li', limite, $('radar-limites'));
  $('radar-titre-limites').hidden = !ev.limites.length;
  $('radar-tout').hidden = !(ev.faits.length || ev.limites.length || ev.signaux?.length);
  $('radar').hidden = false;
  chargerSuiteRadar(l);
}
const nomModele = m => `Claude ${m[0].toUpperCase()}${m.slice(1)}`;
function ajouterEchangeRadar(echange) {
  const li = element('li', '', $('radar-echanges'));
  element('b', echange.question, li);
  element('p', echange.texte, li);
  if (echange.modele) element('div', t('modele_reponse', { modele: nomModele(echange.modele) }), li).className = 'modele';
  const sources = element('div', '', li); sources.className = 'sources';
  ecrireSources(sourcesRadar(echange.sources), sources);
}
async function chargerSuiteRadar(l) {
  $('radar-suite').hidden = l.source === 'demo';
  if ($('radar-suite').hidden) return;
  $('radar-demander').disabled = true;
  $('radar-question').readOnly = false;
  $('radar-statut').textContent = '';
  try {
    const d = await demander(l, `/suite?id=${encodeURIComponent(l.source)}`);
    if (!active(l)) return;
    if (!Array.isArray(d.echanges)) throw new Error(t('programme_ferme'));
    $('radar-modele').textContent = d.modele ? t('modele_recherche', { modele: nomModele(d.modele) }) : '';
    $('radar-echanges').replaceChildren();
    for (const echange of d.echanges) ajouterEchangeRadar(echange);
    if (l.depuisDiscussion && active(l)) {
      const cible = $(d.echanges.length ? 'radar-suite' : 'radar');
      cible.scrollIntoView({ block: 'start', behavior: 'instant' });
      cible.focus({ preventScroll: true });
      if (innerWidth > 820) scrollTo({ top: 0, behavior: 'instant' });   // sur PC, seul le panneau défile
    }
  } catch (x) {
    if (active(l)) $('radar-statut').textContent = x instanceof TypeError ? t('programme_ferme') : x.message;
  } finally {
    if (active(l)) $('radar-demander').disabled = false;
  }
}
let questionRadar = null;   // la question en attente ; « Arrêter » coupe la réunion, pas elle
function viderRadar() {
  questionRadar = null;
  $('radar').hidden = true; $('radar-portee').textContent = ''; $('radar-reponse').textContent = '';
  $('radar-reponse').hidden = false; $('radar-preuve').textContent = ''; $('radar-preuve').hidden = true;
  for (const id of ['radar-sources', 'radar-pistes', 'radar-corrections', 'radar-monde', 'radar-evenements', 'radar-relations', 'radar-investisseurs', 'radar-investisseurs-autres', 'radar-signaux', 'radar-faits', 'radar-limites']) $(id).replaceChildren();
  $('radar-avis').hidden = $('radar-titre-corrections').hidden = $('radar-lus').hidden = $('radar-investisseurs-note').hidden = $('radar-investisseurs-suite').hidden = $('radar-titre-pistes').hidden = true; $('radar-avis-texte').textContent = ''; $('radar-titre-limites').hidden = true; $('radar-tout').hidden = true;
  for (const cle of ['monde', 'evenements', 'relations', 'investisseurs']) ouvrirVolet(cle, 0);
  $('radar-suite').hidden = true; $('radar-modele').textContent = '';
  $('radar-echanges').replaceChildren(); $('radar-question').value = ''; $('radar-statut').textContent = '';
  $('radar-demander').disabled = $('radar-question').readOnly = false;
  pisteParTicker = new Map();
}

// ---------- La télé et l'explication du Boss ----------
let entreprise = null, question = '';
function ecranPrix(lignes) {
  const { ticker, texte, prix, devise, courbe } = entreprise ?? {}, montant = prix == null ? '' : prixLocal(prix, devise);
  if (!(courbe?.length > 1 && courbe[0] > 0)) return { haut: ticker, gros: texte, bas: montant };
  const ecart = courbe.at(-1) / courbe[0] - 1;
  return { haut: t('sur_6_mois', { ticker }), gros: texte, droite: montant, courbe, lignes, montee: ecart >= 0,
    sousDroite: t('ecart_6_mois', { ecart: new Intl.NumberFormat(langue, { style: 'percent', signDisplay: 'always' }).format(ecart) }),
    bornes: [prixLocal(Math.max(...courbe), devise), prixLocal(Math.min(...courbe), devise)] };
}
const ETAPES = ['decision', 'comparaison', 'entreprise', 'pourquoi', 'risque', 'argent', 'agir'];
// Une réunion d'avant l'explication du Boss n'a que des champs courts : on en tire les mêmes étapes.
function etapes(ev, raison) {
  const lues = Array.isArray(ev.explication) ? ev.explication.filter(e => ETAPES.includes(e?.cle) && typeof e.texte === 'string' && e.texte) : [];
  return lues.length ? lues : [
    { cle: 'decision', texte: t(`decision_${ev.verdict}`, { nom: ev.nom }) },
    { cle: 'pourquoi', texte: raison, sources: ev.liens }, { cle: 'risque', texte: ev.risque },
    { cle: 'agir', texte: typeof ev.sortie === 'string' && ev.sortie && t('change_avis', { sortie: ev.sortie }) },
  ].filter(e => typeof e.texte === 'string' && e.texte);
}
function ecranEtape(cle, ev) {
  const { mise, perte } = montantsVerdict(ev);
  if (cle === 'argent' && mise && perte !== null) return { haut: t('perte_maximum'), gros: argent(perte), bas: t('ta_mise', { mise: argent(mise) }) };
  if (!(entreprise?.courbe?.length > 1)) return null;
  if (cle === 'agir' && ev.verdict === 'acheter' && ev.stop_prix > 0 && ev.prix > 0) return ecranPrix([
    { v: ev.prix, texte: t('tu_achetes'), prix: prixLocal(ev.prix, ev.devise), couleur: '#8fd3a6' }, { v: ev.stop_prix, texte: t('tu_vends'), prix: prixLocal(ev.stop_prix, ev.devise), couleur: '#e39a80' }]);
  return ['entreprise', 'pourquoi', 'reponse'].includes(cle) ? ecranPrix() : null;
}
function ecrireSources(sources, parent) {
  parent.replaceChildren();
  const bonnes = Array.isArray(sources) ? sources.filter(s => s?.titre || s?.url) : [];
  if (bonnes.length) element('b', t(bonnes.length > 1 ? 'sources' : 'source'), parent);
  for (const s of bonnes) {
    const p = element('p', '', parent);
    if (/^https:\/\//.test(s.url ?? '')) { const a = element('a', s.titre || s.url, p); a.href = s.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; } else p.textContent = s.titre ?? '';
  }
}
let silence;
function parlerDevant(titre, texte, bouton) {
  devant = true;
  $('boss').hidden = false; $('bulle').ariaHidden = null;
  $('suite').textContent = bouton;
  dire('decideur', texte);
  $('bulle').children[0].textContent = titre;
  // Il parle le temps de sa phrase, puis attend : la salle peut alors se reposer.
  clearTimeout(silence);
  silence = setTimeout(() => { if (devant) salle.parler(null); }, 1500 + texte.length * 45);
  $('suite').focus({ preventScroll: true });
}
async function expliquer(l, ev, lues, instantane, ecranVerdict) {
  const toutes = lues.map(e => ({ ...e, texte: propre(e.texte) })), liste = $('explication');
  const toutEcrire = () => {
    liste.replaceChildren();
    for (const e of toutes) { const li = element('li', '', liste); element('h3', t(`etape_${e.cle}`), li); element('p', e.texte, li); const d = element('div', '', li); d.className = 'sources'; ecrireSources(e.sources, d); }
    $('explique').hidden = false;
  };
  if (!salle || instantane) return toutEcrire();
  l.rapide = false;   // « Aller au verdict » mène à l'explication, il ne la saute pas
  $('arreter').hidden = true; $('passer').hidden = false; $('passer').textContent = t('tout_afficher');
  await attendre(l, 2200);   // le temps de voir les votes
  if (!active(l)) return;
  document.body.dataset.etat = 'boss';
  salle.approcher();
  if (!calme) await attendre(l, 900);   // il se lève, la vue s'approche
  if (!active(l)) return;
  l.couper?.();
  for (const [i, e] of toutes.entries()) {
    if (l.rapide) break;
    const ecran = ecranEtape(e.cle, ev), copie = $('copie');
    salle.mur(ecran ?? ecranVerdict); salle.montrer(!!ecran);
    copie.hidden = !ecran;
    if (ecran) copie.getContext('2d').drawImage(salle.ecran(), 0, 0);
    ecrireSources(e.sources, $('sources'));
    parlerDevant(t(`etape_${e.cle}`), e.texte, i < toutes.length - 1 ? t('suite', { n: i + 1, total: toutes.length }) : t('compris'));
    // Rien ne défile tout seul : le Boss attend que le lecteur ait fini.
    await new Promise(r => { l.couper = () => { l.couper = null; r(); }; });
    if (!active(l)) return;
  }
  // On reste sur le Boss jusqu'à la question suivante.
  l.explique = true;
  $('passer').hidden = $('copie').hidden = true; ecrireSources([], $('sources'));
  salle.mur(ecranVerdict); salle.montrer(false);
  toutEcrire();
  parlerDevant(t('autre_titre'), t('autre_texte'), t('nouvelle'));
}

// Une ancienne réunion n'a pas ce champ : la ligne reste cachée.
function montrerDisponible(d) {
  let texte = '';
  if (d?.statut === 'courtier') texte = t(d.courtier ? 'verifie_courtier' : 'verifie_courtier_vide', { courtier: d.courtier });
  else if (d) {
    const jour = /^\d{4}-\d\d-\d\d$/.test(d.date) ? new Date(d.date) : null;
    if (d.statut === 'oui' && jour) texte = t('tr_oui', { date: jour.toLocaleDateString(langue, { timeZone: 'UTC', day: '2-digit', month: '2-digit', year: 'numeric' }) });
    else texte = t(d.statut === 'introuvable' ? 'tr_introuvable' : 'tr_inconnu');
  }
  $('disponible').textContent = texte;
  $('disponible').hidden = !texte;
}
// Absent d'une ancienne réunion ou quand l'entreprise est nommée dans la question.
function montrerEtudiees(etudiees) {
  const liste = $('liste-etudiees'), lues = Array.isArray(etudiees) ? etudiees.filter(e => typeof e?.nom === 'string' && typeof e.raison === 'string') : [];
  liste.replaceChildren();
  // Une entreprise que Radar a déjà montrée garde sa raison sous sa piste, sans deuxième liste.
  const restantes = [];
  for (const e of lues) { const piste = pisteParTicker.get(e.ticker); if (piste) piste.textContent = propre(e.raison); else restantes.push(e); }
  for (const e of restantes) { const li = element('li', '', liste); element('b', e.nom, li); element('p', e.raison, li); }
  $('etudiees').hidden = !restantes.length;
}
function montrerAppels(appels) {
  if (!appels.length) return;
  const table = element('table', '', $('detail'));
  element('caption', t('appels_ia'), table);
  const titres = element('tr', '', element('thead', '', table));
  for (const titre of ['appel', 'duree', 'entree', 'sortie']) element('th', t(titre), titres).scope = 'col';
  const corps = element('tbody', '', table);
  for (const a of appels) {
    const ligne = element('tr', '', corps);
    const nom = element('th', t('appel_equipe', { equipe: NOMS[a.acteur], etape: t(a.etape) }), ligne);
    nom.scope = 'row';
    const ia = nomIA(a.ia).split(',')[0];
    element('span', a.ok ? ia : t('appel_echec', { ia }), nom);
    const n = a.duree.toLocaleString(langue, { maximumFractionDigits: a.duree < 1 ? 3 : 1 });
    element('td', t('secondes', { n }), ligne);
    for (const n of [a.entree, a.sortie]) element('td', n?.toLocaleString(langue) ?? t('inconnu'), ligne);
  }
  $('details').hidden = false;
}

async function montrerVerdict(l, ev, raison, instantane) {
  document.body.dataset.etat = 'verdict'; $('depuis').hidden = true;
  dire(null);
  const achat = ev.verdict === 'acheter';
  $('sujet').textContent = ev.nom;
  $('phase').textContent = '';
  const decision = t(ev.verdict);
  $('verdict').textContent = decision;
  $('annonce').textContent = decision;
  $('verdict').classList.toggle('sans-animation', instantane);
  const dl = $('chiffres'); dl.replaceChildren();
  const ligne = (a, b) => { element('dt', a, dl); element('dd', b, dl); };
  const { mise, perte } = montantsVerdict(ev);
  const miseAffichee = mise === null ? null : argent(mise);
  const perteAffichee = perte === null ? t('toute_mise') : argent(perte);
  if (miseAffichee !== null) ligne(t('mise'), miseAffichee);
  if (achat) ligne(t('peut_perdre'), perteAffichee);
  const d = $('detail');
  const bloc = (titre, texte) => { if (texte) { element('h3', titre, d); element('p', texte, d); } };
  for (const [r, v] of Object.entries(ev.votes)) bloc(t('entreprise_prix', { nom: NOMS[r], prix: v ? t(v.vote) : t('pas_de_vote') }), v?.phrase || (v ? '' : t('aucun_vote')));
  bloc(t('risque'), ev.risque);
  bloc(t('evenement'), ev.evenement);
  if (Number.isFinite(ev.stop_prix) && ev.stop_prix > 0) bloc(t('prix_sortie'), t('stop', { prix: prixLocal(ev.stop_prix, ev.devise) }));
  bloc(t('annule'), ev.sortie);
  if (Array.isArray(ev.liens) && ev.liens.length) {
    element('h3', t('sources'), d);
    for (const l of ev.liens) if (typeof l?.url === 'string' && /^https:\/\//.test(l.url)) { const a = element('a', l.titre || l.url, element('p', '', d)); a.href = l.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; }
  }
  $('resultat').classList.remove('reponse');
  montrerAppels(l.appels);
  $('details').hidden = false;
  montrerDisponible(ev.disponible);
  montrerEtudiees(ev.etudiees);
  $('radar-portee').textContent = t('radar_portee', { nom: ev.nom });
  montrerNote('');
  $('resultat').hidden = false;
  $('verdict').focus();
  const bas = !achat ? t('mur_rien') : miseAffichee === null ? t('mur_toute_mise') : t('mur_mise', { mise: miseAffichee, perte: perteAffichee });
  const ecran = { haut: ev.nom, gros: decision, bas, fond: achat ? '#d8b15c' : ev.verdict === 'eviter' ? '#7d2a1e' : '#f3f7f5', encre: ev.verdict === 'eviter' ? '#f3f7f5' : '#0c1f1a' };
  salle?.mur(ecran);
  salle?.verdict(instantane);
  await expliquer(l, ev, etapes(ev, raison), instantane, ecran);
}

// « Pas un conseil d'achat » se lit sans cliquer : dans le panneau et dans chaque bulle du Boss.
function montrerNote(texte) {
  for (const e of [$('note'), $('mise-en-garde')]) { e.textContent = propre(texte); e.hidden = !texte; }
}
// Une question sans achat : pas de vote, pas de décision, pas de mise.
async function montrerReponse(l, ev, raison, instantane) {
  document.body.dataset.etat = 'verdict'; $('depuis').hidden = true;
  dire(null);
  const titre = t(ev.genre === 'hors_sujet' ? 'hors_sujet' : 'reponse_boss');
  const lues = ev.explication.filter(e => ['reponse', 'a_savoir'].includes(e?.cle) && typeof e.texte === 'string' && e.texte);
  $('radar-reponse').hidden = ev.genre === 'marche' && lues.some(e => e.cle === 'reponse' && propre(e.texte) === $('radar-reponse').textContent);
  const note = lues.at(-1)?.cle === 'a_savoir' ? lues.pop().texte : '';
  if (!lues.length) lues.push({ cle: 'reponse', texte: raison });
  $('phase').textContent = '';
  $('verdict').textContent = titre;
  $('verdict').classList.toggle('sans-animation', instantane);
  $('annonce').textContent = note ? `${titre}. ${note}` : titre;
  $('chiffres').replaceChildren();
  montrerAppels(l.appels);
  montrerDisponible();
  montrerEtudiees(ev.etudiees);
  montrerNote(note);
  $('resultat').classList.add('reponse');
  $('resultat').hidden = false;
  $('verdict').focus();
  const ecran = entreprise?.courbe?.length > 1 ? ecranPrix() : { haut: t('question_du_jour'), gros: question };
  salle?.mur(ecran);
  salle?.verdict(instantane);
  await expliquer(l, ev, lues, instantane, ecran);
}

function terminer(texte) {
  $('depuis').hidden = true;
  if ($('resultat').hidden) montrerAppels(lecture.appels);
  if (!lecture.explique) dire(null);
  if (texte) { $('phase').textContent = texte; noter(null, texte); }
  for (const c of ACTEURS) { salle?.etat(c, 'repos'); etiquettes[c].e.classList.remove('pense'); }
  const focus = document.activeElement;
  $('arreter').hidden = $('passer').hidden = $('quitter').hidden = true;
  $('nouvelle').hidden = $('revoir').hidden = false;
  if ([$('arreter'), $('passer'), $('quitter')].includes(focus)) ($('resultat').hidden ? $('sujet') : $('verdict')).focus();
}

// ---------- Commandes ----------
let lecture;
const active = l => lecture === l;
function remplacer(mode, source, appels = []) {
  const ancienne = lecture;
  lecture = { mode, source, controle: new AbortController(), dernier: 0, appels };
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
// La vue recule et le Boss se rassoit.
function ranger() {
  devant = false; $('boss').hidden = true; $('bulle').ariaHidden = 'true';
  dire(null); salle?.nettoyer();
}
function preparer(l) {
  ranger();
  entreprise = null; question = ''; montrerNote(''); $('explique').hidden = true; $('passer').textContent = t('aller_verdict');
  entreePrix = null; viderRadar();
  $('suivi').classList.remove('instantane');
  $('annonce').textContent = '';
  $('etiquettes').classList.remove('la');
  for (const { e, note } of Object.values(etiquettes)) { e.className = 'etiquette'; note.textContent = ''; }
  $('journal').replaceChildren(); $('resultat').hidden = true; $('drapeau').hidden = true;
  $('detail').replaceChildren(); $('details').hidden = true;
  $('sujet').textContent = t('reunion'); $('depuis').hidden = true;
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
    if (ev.type === 'appel') { l.appels.push(ev); continue; }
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
// La boucle du direct la rafraîchit : pas de minuterie de plus.
function montrerDepuis(id) {
  const n = minutesDepuis(id), visible = n !== null && document.body.dataset.etat === 'reunion';
  $('depuis').hidden = !visible;
  if (visible) $('depuis').textContent = n ? t('depuis', { n }) : t('depuis_peu');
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
    if (d.en_cours === id) montrerDepuis(id);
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
async function rejouer(source, instantane = false, depuisDiscussion = false) {
  if (!source || $('lancer').disabled || (lecture.mode === 'replay' && lecture.source === source && $('revoir').hidden)) return;
  const l = remplacer('replay', source);
  l.rapide = instantane;
  l.depuisDiscussion = depuisDiscussion;
  preparer(l);
  const demo = source === 'demo';
  try {
    // La démo traduite, sinon la française.
    const d = await (demo && langue !== 'fr' ? demander(l, `demo.${langue}.jsonl`, { brut: true }).catch(() => demander(l, 'demo.jsonl', { brut: true }))
      : demander(l, demo ? 'demo.jsonl' : etat(source), { brut: demo }));
    if (!active(l)) return;
    const evs = demo ? d.split('\n').filter(x => x.trim()).map(x => {
      try { return JSON.parse(x); } catch { return x; }
    }) : d.evenements;
    if (!Array.isArray(evs)) throw new Error();
    $('phase').textContent = '';
    const fini = await derouler(l, evs, instantane);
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
    for (const r of passees) s.add(new Option(t('entreprise_prix', { nom: r.nom, prix: t(r.verdict ?? (r.genre === 'hors_sujet' ? 'hors_sujet' : 'reponse_boss')) }), r.id));
    if (passees.some(r => r.id === choix)) s.value = choix;
    $('ouvrir').disabled = !s.value;
    $('bloc-passees').hidden = !passees.length;
  } catch { /* la liste est un plus : la page marche sans elle */ }
}
async function chargerDiscussions(l, focusIndex = null) {
  try {
    const liste = await demander(l, '/discussions');
    if (!active(l)) return;
    $('liste-discussions').replaceChildren();
    const ul = $('liste-discussions'), boutonAutres = $('autres-discussions'), cibles = [];
    boutonAutres.hidden = liste.length <= 5;
    boutonAutres.textContent = t('voir_autres');
    for (const [index, d] of liste.entries()) {
      const li = element('li', '', ul); li.hidden = index >= 5;
      const b = element('button', '', li);
      element('span', d.question, b).className = 'question';
      b.type = 'button'; b.className = 'lien';
      const jour = new Date(d.id.slice(0, 8).replace(/(\d{4})(\d\d)(\d\d)/, '$1-$2-$3')).toLocaleDateString(langue, { timeZone: 'UTC', day: 'numeric', month: 'long' });
      element('span', [jour, d.modele && nomModele(d.modele), d.echanges > 0 && t(d.echanges === 1 ? 'nb_question' : 'nb_questions', { n: d.echanges })].filter(Boolean).join(', '), li);
      b.addEventListener('click', () => rejouer(d.id, true, true));
      const actions = element('div', '', li); actions.className = 'discussion-actions';
      const err = element('p', '', li); err.className = 'erreur'; err.setAttribute('role', 'alert'); err.hidden = true;
      const sup = element('button', t('supprimer'), actions);
      sup.type = 'button'; sup.className = 'lien';
      sup.setAttribute('aria-label', t('supprimer_discussion', { question: d.question }));
      cibles.push(sup);
      sup.addEventListener('click', () => {
        err.hidden = true; err.textContent = '';
        const texte = element('span', t('supprimer_confirmer'));
        const oui = element('button', t('supprimer_oui')); oui.type = 'button'; oui.className = 'lien';
        const annuler = element('button', t('annuler')); annuler.type = 'button'; annuler.className = 'lien';
        annuler.addEventListener('click', () => { err.hidden = true; err.textContent = ''; actions.replaceChildren(sup); sup.focus(); });
        oui.addEventListener('click', async () => {
          oui.disabled = annuler.disabled = true; err.hidden = true; err.textContent = '';
          try {
            await demander(l, '/supprimer', { corps: { id: d.id } });
            if (!active(l)) return;
            await chargerDiscussions(l, index); chargerPassees(l);
          } catch (x) {
            if (!active(l)) return;
            err.textContent = x instanceof TypeError ? t('programme_ferme') : x.message;
            err.hidden = false;
            oui.disabled = annuler.disabled = false;
          }
        });
        actions.replaceChildren(texte, oui, annuler);
        annuler.focus();
      });
    }
    $('discussions').hidden = !liste.length;
    if (focusIndex !== null && active(l)) {
      if (cibles.length) cibles[Math.min(focusIndex, cibles.length - 1)].focus();
      else $('titre-discussions').focus();
    }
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
    chargerPassees(l); chargerDiscussions(l);
  }
});
$('question').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('demande').requestSubmit(); } });
$('radar-formulaire').addEventListener('submit', async e => {
  e.preventDefault();
  const champ = $('radar-question'), b = $('radar-demander'), statut = $('radar-statut');
  if (b.disabled || $('radar-suite').hidden || !champ.value.trim()) return;
  const moi = questionRadar = {};
  b.disabled = champ.readOnly = true;
  statut.textContent = t('radar_suite_attente');
  try {
    // Hors de la lecture : son signal annulerait la réponse à l'arrêt de la réunion.
    const r = await fetch('/suite', {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Jeton': jeton }, body: JSON.stringify({ id: lecture.source, question: champ.value })
    });
    const d = await r.json();
    if (questionRadar !== moi) return;
    if (!r.ok || d.erreur) throw new Error(d.erreur || t('programme_ferme'));
    ajouterEchangeRadar(d);
    champ.value = ''; statut.textContent = '';
  } catch (x) {
    if (questionRadar === moi) statut.textContent = x instanceof TypeError || x instanceof SyntaxError ? t('programme_ferme') : x.message;
  } finally {
    if (questionRadar === moi) { questionRadar = null; b.disabled = champ.readOnly = false; }
  }
});
$('autres-discussions').addEventListener('click', () => { for (const li of $('liste-discussions').children) li.hidden = false; $('autres-discussions').hidden = true; });
$('radar-question').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('radar-formulaire').requestSubmit(); } });
$('demo').addEventListener('click', () => rejouer('demo'));
$('passees').addEventListener('change', e => { $('ouvrir').disabled = $('lancer').disabled || !e.target.value; });
$('ouvrir').addEventListener('click', () => rejouer($('passees').value));
$('revoir').addEventListener('click', () => rejouer(lecture.source));
$('suite').addEventListener('click', () => lecture.explique ? revenirAccueil() : lecture.couper?.());
$('animer').hidden = !systemeCalme;
$('animer').textContent = t(calme ? 'animations_oui' : 'animations_non');
$('animer').addEventListener('click', () => { localStorage.setItem('animations', calme ? 'oui' : 'non'); location.reload(); });
$('passer').addEventListener('click', () => { lecture.rapide = true; lecture.couper?.(); });
$('arreter').addEventListener('click', async () => {
  if ($('arreter').disabled) return;
  const l = remplacer('direct', lecture.source, lecture.appels);
  if (!$('radar').hidden && !questionRadar) chargerSuiteRadar(l);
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
// ---------- Réglages : langue, compte, et quelle IA pour quelle équipe ----------
const VOTANTS = ['quant', 'veille', 'controle'];
const nomIA = ia => Object.hasOwn(TEXTES.ias, ia) ? TEXTES.ias[ia] : ia;
let selections = {}, general = '';
const lireGeneral = () => ({ langue: $('choix-langue').value, compte: { devise: $('choix-devise').value, courtier: $('choix-courtier').value.trim() } });
function ajusterChoix() {
  for (const { ia, relais } of Object.values(selections)) {   // une IA ne se remplace pas elle-même
    if (relais.value === ia.value) relais.value = '';
    for (const o of relais.children) o.disabled = o.value === ia.value;
  }
  const famille = (r, cle) => selections[r][cle].value.split('/')[0];
  const parFamille = Map.groupBy(VOTANTS, r => famille(r, 'ia'));
  const memes = [...parFamille.values()].find(roles => roles.length > 1);
  const phrases = memes ? [t('meme_famille', { equipes: memes.map(r => NOMS[r]).join(t('et')) })] : [];
  for (const r of VOTANTS) {   // le remplaçant rejoint la famille d'une autre équipe
    if (famille(r, 'relais') === famille(r, 'ia')) continue;
    const autre = VOTANTS.find(a => a !== r && famille(a, 'ia') === famille(r, 'relais'));
    if (autre) phrases.push(t('meme_famille_relais', { equipe: NOMS[r], autre: NOMS[autre] }));
  }
  $('famille').hidden = !phrases.length;
  $('famille').textContent = phrases.join(' ');
}
$('regler').addEventListener('click', async () => {
  $('erreur').hidden = $('regle').hidden = $('erreur-reglages').hidden = true;
  try {
    const d = await demander(lecture, '/reglages');
    if (!d) return;
    selections = {};
    $('choix-langue').replaceChildren(...Object.entries(d.langues).map(([code, nom]) => new Option(nom, code)));
    $('choix-devise').replaceChildren(...d.devises.map(x => new Option(x, x)));
    $('choix-langue').value = d.langue; $('choix-devise').value = d.compte.devise; $('choix-courtier').value = d.compte.courtier;
    general = JSON.stringify(lireGeneral());
    $('equipes').replaceChildren();
    for (const role of ['decideur', ...VOTANTS]) {
      const bloc = element('fieldset', '', $('equipes'));
      element('legend', `${NOMS[role]}, ${TEXTES.equipes[role].role}`, bloc);
      selections[role] = {};
      for (const cle of ['ia', 'relais']) {
        const label = element('label', t(cle === 'ia' ? 'ia_principale' : 'ia_relais'), bloc), s = element('select', '', label);
        if (cle === 'relais') s.add(new Option(t('aucun_relais'), ''));
        for (const ia of d[role].choix) s.add(new Option(nomIA(ia), ia));
        s.value = d[role][cle];
        s.addEventListener('change', ajusterChoix);
        selections[role][cle] = s;
      }
    }
    ajusterChoix();
    $('reglages').showModal();
  } catch (x) {
    $('erreur').textContent = x instanceof TypeError || x instanceof SyntaxError ? t('programme_ferme') : x.message;
    $('erreur').hidden = false;
  }
});
$('fermer').addEventListener('click', () => $('reglages').close());
$('choix').addEventListener('submit', async e => {
  e.preventDefault();
  if ($('enregistrer').disabled) return;
  $('enregistrer').disabled = true; $('erreur-reglages').hidden = true;
  try {
    const corps = Object.fromEntries(Object.entries(selections).map(([r, s]) => [r, { ia: s.ia.value, relais: s.relais.value }]));
    const choisi = lireGeneral();
    if (!await demander(lecture, '/reglages', { corps: { ...corps, ...choisi } })) return;
    $('reglages').close();
    if (JSON.stringify(choisi) !== general) return location.reload();   // la page repart dans la nouvelle langue
    $('regle').textContent = t('reglages_ok'); $('regle').hidden = false;
  } catch (x) {
    $('erreur-reglages').textContent = x instanceof TypeError ? t('programme_ferme') : x.message;
    $('erreur-reglages').hidden = false;
  } finally { $('enregistrer').disabled = false; }
});

const accueil = () => salle?.mur({ haut: t('salle_prete'), gros: t('a_toi'), bas: t('pose_question') });
function revenirAccueil() {
  const l = remplacer('accueil');
  sessionStorage.removeItem('reunion');
  $('suivi').hidden = $('regle').hidden = true; $('demande').hidden = false; document.body.dataset.etat = 'attente';
  $('annonce').textContent = '';
  ranger(); $('etiquettes').classList.remove('la');
  accueil(); $('titre').focus();
  chargerPassees(l); chargerDiscussions(l);
}
$('nouvelle').addEventListener('click', revenirAccueil);
$('quitter').addEventListener('click', revenirAccueil);

const initiale = remplacer('accueil');
chargerPassees(initiale); chargerDiscussions(initiale);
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
