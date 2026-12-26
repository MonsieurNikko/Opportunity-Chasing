import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

const page = readFileSync(new URL('../frontend/index.html', import.meta.url), 'utf8');
const langue = JSON.parse(readFileSync(new URL('../frontend/langues/fr.json', import.meta.url), 'utf8'));
const anglais = JSON.parse(readFileSync(new URL('../frontend/langues/en.json', import.meta.url), 'utf8'));
const id = '20260101-000001';
const debut = { n: 1, t: 0, type: 'debut', acteur: null, texte: 'Question test' };
const verdict = { n: 4, t: 200, type: 'verdict', acteur: 'decideur', texte: 'Raison test',
  nom: 'Société test', verdict: 'acheter', montant_donne: true, mise_eur: .3, votes: {} };
const fin = { n: 5, t: 201, type: 'fin', acteur: null, texte: 'Fin test' };
const lot = (evenements, en_cours = null) => ({ evenements, en_cours });
const etat = (depuis = 0) => `/etat?id=${id}&depuis=${depuis}`;
const laisserRepondre = () => new Promise(setImmediate);
let chargements = 0;

test('les réglages envoient le choix de chaque équipe', async contexte => {
  const choix = ['qwen', 'claude/sonnet', 'claude/opus'], equipe = (ia, relais) => ({ ia, relais, choix });
  const equipes = { decideur: equipe('qwen', 'claude/sonnet'), quant: equipe('qwen', ''), veille: equipe('claude/sonnet', ''), controle: equipe('claude/opus', '') };
  const reglages = { ...equipes, langue: 'fr', langues: { en: 'English', fr: 'Français' }, devises: ['EUR', 'USD'], compte: { devise: 'EUR', courtier: 'Trade Republic' } };
  const { ids, appels, recharges } = await ouvrir(contexte, { '/reglages': reglages });
  let ouvert = false;
  ids.reglages.showModal = () => { ouvert = true; };
  ids.reglages.close = () => { ouvert = false; };
  await ids.regler.cliquer();
  assert.ok(ouvert);
  assert.match(ids.famille.textContent, /Radar et Veto/);
  assert.doesNotMatch(ids.famille.textContent, /remplaçant/);
  const relaisAlpha = ids.equipes.children[1].children[2].children[0];
  relaisAlpha.value = 'claude/opus'; relaisAlpha.cliquer('change');
  assert.match(ids.famille.textContent, /Alpha passe à son remplaçant.*que Radar/);
  const [ia, relais] = ids.equipes.children[0].children.slice(1).map(label => label.children[0]);
  ia.value = 'claude/sonnet'; ia.cliquer('change');
  assert.equal(relais.value, '');   // une IA ne se remplace pas elle-même
  await ids.choix.cliquer('submit');
  assert.ok(!ouvert && !ids.regle.hidden);
  assert.equal(appels.filter(url => url === '/reglages').length, 2);
  assert.equal(recharges.length, 0);
  await ids.regler.cliquer();
  ids['choix-langue'].value = 'en';
  await ids.choix.cliquer('submit');
  assert.equal(recharges.length, 1);   // la page repart dans la nouvelle langue
});

async function ouvrir(contexte, reponses = {}, memoire = null, racine = { lang: 'fr' }) {
  const recharges = [], ids = {}, appels = [], minuteries = new Map(), alertes = [];
  let prochain = 0;
  const classe = () => ({ add() {}, remove() {}, toggle() {} });
  class Element {
    children = [];
    dataset = {};
    style = { setProperty() {} };
    classList = classe();
    ecouteurs = {};
    hidden = false;
    value = '';
    textContent = '';
    get lastChild() { return this.children.at(-1); }
    append(e) { this.children.push(e); e.parent = this; }
    prepend(e) { this.children.unshift(e); e.parent = this; }
    replaceChildren(...e) { this.children = []; e.forEach(x => this.append(x)); }
    remove() { this.parent.children.splice(this.parent.children.indexOf(this), 1); }
    add(e) { this.append(e); }
    setAttribute() {}
    focus() { document.activeElement = this; }
    scrollIntoView(options) { this.scrollOptions = options; }
    addEventListener(type, fn) { this.ecouteurs[type] = fn; }
    cliquer(type = 'click') { if (!this.disabled) return this.ecouteurs[type]?.({ target: this, preventDefault() {} }); }
  }
  for (const [, id, attributs] of page.matchAll(/\bid="([^"]+)"([^>]*?)>/g)) {
    ids[id] = new Element();
    ids[id].hidden = /\bhidden\b/.test(attributs);
  }
  ids.bulle.replaceChildren(new Element(), new Element());
  const fonts = Promise.withResolvers();
  const globals = {
    document: {
      getElementById: id => ids[id], documentElement: racine, body: new Element(),
      createElement: () => new Element(), querySelectorAll: () => [],
      querySelector: () => ({ content: 'jeton' }),
      fonts: { ready: fonts.promise }
    },
    Option: class extends Element { constructor(texte, valeur) { super(); this.textContent = texte; this.value = valeur; } },
    location: { reload: () => recharges.push(1) },
    window: {}, matchMedia: () => ({ matches: false }), scrollTo() {},
    sessionStorage: { getItem: () => memoire, setItem: (_, valeur) => { memoire = valeur; }, removeItem: () => { memoire = null; } },
    setTimeout: fn => { minuteries.set(++prochain, fn); return prochain; },
    clearTimeout: id => minuteries.delete(id),
    fetch: async (url, options) => {
      appels.push(url);
      const defaut = { 'langues/fr.json': langue, 'langues/en.json': anglais, '/passees': [], '/discussions': [], '/etat': lot([]) };
      const reponse = await (reponses[options?.method === 'POST' ? `POST ${url}` : url] ?? reponses[url] ?? defaut[url] ?? lot([]));
      return reponse instanceof Response ? reponse : Response.json(reponse);
    }
  };
  for (const [cle, valeur] of Object.entries(globals)) {
    const avant = Object.getOwnPropertyDescriptor(globalThis, cle);
    Object.defineProperty(globalThis, cle, { value: valeur, configurable: true, writable: true });
    contexte.after(() => avant ? Object.defineProperty(globalThis, cle, avant) : delete globalThis[cle]);
  }
  contexte.mock.method(console, 'warn', (...args) => alertes.push(args));
  await import(`../frontend/app.js?test=${++chargements}`);
  await laisserRepondre();
  return { ids, appels, alertes, fonts, recharges, horloge: async () => {
    const taches = [...minuteries.values()];
    minuteries.clear();
    taches.forEach(fn => fn());
    await laisserRepondre();
  } };
}

test('reprend le résultat déjà fini dès le premier lot', async contexte => {
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, verdict, fin]) }, id);
  assert.equal(ids.resultat.hidden, false);
  assert.equal(ids.verdict.textContent, 'Acheter');
  assert.equal(document.activeElement, ids.verdict);
  assert.match(ids.chiffres.children[1].textContent, /0,30\s€/);
  assert.equal(ids.chiffres.children[3].textContent, 'toute ta mise');
  assert.equal(ids.detail.children.length, 0);
});

test('le détail distingue la tentative ratée du relais, même sans vote', async contexte => {
  const appel = { n: 2, t: 1, type: 'appel', acteur: 'decideur', texte: '', etape: 'tri', ia: 'qwen',
    ok: false, duree: 1.5, entree: null, sortie: null };
  const relais = { ...appel, n: 3, ok: true, ia: 'claude/opus', entree: 350, sortie: 24 };
  for (const resultat of [verdict, { ...verdict, type: 'reponse', genre: 'definition', explication: [] }, null]) {
    const evenements = [debut, appel, relais, resultat, fin].filter(Boolean);
    const { ids } = await ouvrir(contexte, { [etat()]: lot(evenements) }, id);
    assert.equal(ids.details.hidden, false);
    const lignes = ids.detail.lastChild.lastChild.children;
    assert.deepEqual(lignes.map(l => l.children.map(e => e.textContent)), [
      ['Boss, tri', '1,5 s', 'Inconnu', 'Inconnu'], ['Boss, tri', '1,5 s', '350', '24']
    ]);
    assert.match(lignes[0].children[0].lastChild.textContent, /Qwen.*échec/);
    assert.equal(lignes[1].children[0].lastChild.textContent, 'Claude Opus');
  }
});

test('reprend le direct après une ligne ignorée et garde le prix sans 3D', async contexte => {
  const invalide = { n: 2, t: 1, type: 'parole', acteur: 'inconnu', texte: 'À ignorer' };
  const entreprise = { n: 3, t: 2, type: 'entreprise', acteur: 'quant', texte: 'Société test', ticker: 'TEST', prix: 2.45, devise: 'EUR' };
  const { ids, alertes, horloge } = await ouvrir(contexte, {
    '/etat': lot([debut, invalide, entreprise, verdict], id), [etat(4)]: lot([entreprise, fin])
  });
  assert.equal(ids.resultat.hidden, false);
  assert.equal(ids.etiquettes.hidden, true);
  assert.equal(ids.bulle.hidden, true);
  assert.ok(ids.journal.children.some(li => /2,45\s€/.test(li.children[1].textContent)));
  assert.ok(alertes.some(args => args.some(ev => ev?.acteur === 'inconnu')));
  await horloge();
  assert.equal(ids.phase.textContent, 'Fin test');
  assert.equal(ids.journal.children.filter(li => /2,45\s€/.test(li.children[1].textContent)).length, 1);
});

test('l’explication du Boss s’écrit, même pour une ancienne réunion ou un contenu abîmé', async contexte => {
  const lire = async v => {
    const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, { ...verdict, risque: 'Tout perdre', ...v }, fin]) }, id);
    return ids.explication.children.map(li => li.children.slice(0, 2).map(e => e.textContent));
  };
  const ancienne = [['Ma décision', 'On tente Société test, avec une petite somme.'], ['Pourquoi', 'Raison test'], ['Ce qui peut mal tourner', 'Tout perdre']];
  assert.deepEqual(await lire({}), ancienne);
  assert.deepEqual(await lire({ explication: [null, { cle: 'inconnue', texte: 'x' }, { cle: 'agir', texte: 3 }] }), ancienne);
  assert.deepEqual(await lire({ explication: [{ cle: 'agir', texte: 'Tu attends.', sources: 'x' }] }), [['Ce que tu fais', 'Tu attends.']]);
  assert.deepEqual(await lire({ risque: { a: 1 }, sortie: 12, liens: 'x' }), ancienne.slice(0, 2));
});

test('un replay quitté ne remplace jamais le direct lancé ensuite', async contexte => {
  const passe = '20260101-000002', enAttente = Promise.withResolvers();
  const { ids, appels } = await ouvrir(contexte, {
    '/passees': [{ id: passe, nom: 'Ancienne réunion', verdict: 'acheter' }],
    [`/etat?id=${passe}&depuis=0`]: enAttente.promise, '/lancer': { id },
    [etat()]: lot([{ ...debut, texte: 'Nouveau sujet' }], id)
  });
  ids.passees.value = passe;
  ids.passees.cliquer('change');
  assert.ok(!appels.some(url => url.includes(passe)));
  ids.ouvrir.cliquer();
  ids.ouvrir.cliquer();
  assert.equal(appels.filter(url => url.includes(passe)).length, 1);
  assert.equal(ids.quitter.hidden, false);
  ids.quitter.cliquer();
  ids.question.value = 'Question';
  await ids.demande.cliquer('submit');
  enAttente.resolve(lot([debut, verdict, fin]));
  await laisserRepondre();
  assert.equal(ids.sujet.textContent, 'Nouveau sujet');
});

test('un replay inaccessible affiche une erreur et peut être quitté', async contexte => {
  const { ids } = await ouvrir(contexte, { 'demo.jsonl': new Response('', { status: 503 }) });
  await ids.demo.cliquer();
  assert.equal(ids.phase.textContent, 'Impossible de charger la réunion. Réessaie.');
  assert.equal(ids.nouvelle.hidden, false);
  ids.nouvelle.cliquer();
  assert.equal(ids.demande.hidden, false);
  assert.equal(document.activeElement, ids.titre);
});

test('un arrêt qui échoue laisse la réunion continuer à l’écran', async contexte => {
  const { ids, horloge } = await ouvrir(contexte, {
    '/etat': lot([debut], id), [etat(0)]: lot([debut], id), [etat(1)]: lot([verdict, fin]), '/arreter': new Response('{"erreur":"x"}', { status: 500 })
  });
  await ids.arreter.cliquer();
  await laisserRepondre();
  assert.equal(ids.phase.textContent, 'Impossible d’arrêter la réunion. Réessaie.');
  assert.equal(ids.arreter.hidden || ids.arreter.disabled, false);
  await horloge();
  await laisserRepondre();
  assert.equal(ids.resultat.hidden, false);
});

test('arrêter écarte les réponses du direct dès le clic', async contexte => {
  const prochain = Promise.withResolvers(), arret = Promise.withResolvers();
  const { ids, horloge } = await ouvrir(contexte, {
    '/etat': lot([debut], id), [etat(1)]: prochain.promise, '/arreter': arret.promise
  });
  await horloge();
  const clic = ids.arreter.cliquer();
  assert.equal(ids.phase.textContent, 'Réunion arrêtée.');
  prochain.resolve(lot([verdict, fin]));
  arret.resolve({ ok: true });
  await clic;
  await laisserRepondre();
  assert.equal(ids.resultat.hidden, true);
  assert.equal(ids.phase.textContent, 'Réunion arrêtée.');
});

test('une réponse sans vote n’affiche ni « Acheter » ni mise, et dit que ce n’est pas un conseil', async contexte => {
  const garde = 'Ce n’est pas un conseil d’achat.';
  const reponse = { n: 2, t: 1, type: 'reponse', acteur: 'decideur', texte: 'Un stop est un seuil.', genre: 'definition',
    explication: [{ cle: 'reponse', texte: 'Un stop est un seuil.' }, { cle: 'a_savoir', texte: garde }] };
  const hors = { ...reponse, genre: 'hors_sujet', explication: [{ cle: 'reponse', texte: 'Je ne parle que de bourse.' }] };
  const lire = async ev => (await ouvrir(contexte, { [etat()]: lot([debut, ev, fin]), '/passees': [{ id, nom: 'N', genre: ev.genre }] }, id)).ids;
  let ids = await lire(reponse);
  assert.equal(ids.verdict.textContent, 'Réponse du Boss');
  assert.equal(ids.resultat.hidden, false);
  assert.equal(document.activeElement, ids.verdict);
  assert.equal(ids.annonce.textContent, `Réponse du Boss. ${garde}`);
  assert.equal(ids.note.textContent, garde);
  assert.equal(ids.note.hidden, false);
  assert.equal(ids['mise-en-garde'].textContent, garde);
  assert.equal(ids.details.hidden, true);
  assert.equal(ids.chiffres.children.length, 0);
  assert.deepEqual(ids.explication.children.map(li => li.children.slice(0, 2).map(e => e.textContent)), [['Ma réponse', 'Un stop est un seuil.']]);
  assert.equal(ids.passees.children.at(-1).textContent, 'N\u00a0: Réponse du Boss');
  ids = await lire(hors);
  assert.equal(ids.verdict.textContent, 'Hors sujet');
  assert.equal(ids.note.hidden, true);
  ids = await lire({ ...reponse, explication: [null, { cle: 'agir', texte: 'x' }] });
  assert.equal(ids.explication.children[0].children[1].textContent, 'Un stop est un seuil.');
});

test('le panneau dit si le titre est dans la liste de Trade Republic, et rien pour une ancienne réunion', async contexte => {
  const lire = async v => (await ouvrir(contexte, { [etat()]: lot([debut, { ...verdict, ...v }, fin]) }, id)).ids.disponible;
  const cas = async statut => (await lire({ disponible: { statut, date: '2026-12-23' } })).textContent;
  assert.equal(await cas('oui'), 'Disponible sur Trade Republic, liste du 23/12/2026');
  assert.equal(await cas('introuvable'), 'Introuvable dans la liste de Trade Republic');
  assert.equal(await cas('inconnu'), 'Disponibilité non vérifiée\u00a0: regarde dans l’appli');
  assert.equal((await lire({ disponible: { statut: 'oui', date: null } })).textContent, 'Disponibilité non vérifiée\u00a0: regarde dans l’appli');
  assert.equal((await lire({})).hidden, true);
});

test('la réunion arrêtée faute de titre s’affiche comme une réponse, sans décision', async contexte => {
  const texte = 'Aucun titre dans la liste.';
  const arret = { n: 2, t: 1, type: 'reponse', acteur: 'decideur', texte, genre: 'aucun_titre', explication: [{ cle: 'reponse', texte }] };
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, arret, fin]) }, id);
  assert.equal(ids.resultat.hidden, false);
  assert.equal(ids.verdict.textContent, 'Réponse du Boss');
  assert.equal(ids.disponible.hidden, true);
  assert.equal(ids.explication.children[0].children[1].textContent, texte);
});

test('une réunion passée garde sa devise, une ancienne reste en euros', async contexte => {
  const lire = async (d, racine) => (await ouvrir(contexte, { [etat()]: lot([{ ...debut, ...d }, { ...verdict, mise_eur: 90, perte_max_eur: 92 }, fin]) }, id, racine)).ids;
  let ids = await lire({ devise: 'USD' }, { lang: 'fr', dataset: { devise: 'CHF' } });
  assert.match(ids.chiffres.children[1].textContent, /^90\s\$$/);
  assert.match(ids.unite.textContent, /CHF/);
  ids = await lire({}, { lang: 'en', dataset: { devise: 'USD' } });
  assert.equal(ids.chiffres.children[1].textContent, '€90');
  assert.equal(ids.verdict.textContent, 'Buy');
});

test('une ancienne phrase de mise reçoit sa devise, et le courtier est à vérifier', async contexte => {
  const absent = { n: 2, t: 1, type: 'panne', acteur: 'trading', texte: 'x', code: 'mise_calculee', params: { mise: '90', perte: '92' } };
  const autre = { ...verdict, disponible: { statut: 'courtier', courtier: 'DEGIRO' } };
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, absent, autre, fin]) }, id);
  assert.ok(ids.journal.children.some(li => /Mise 90\s€\. Perte possible\s: 92\s€\./.test(li.children[1].textContent)));
  assert.equal(ids.disponible.textContent, 'Vérifie chez DEGIRO que tu peux acheter ce titre.');
});

test('un fichier de langue abîmé ramène au français avec un message, jamais une page blanche', async contexte => {
  for (const [racine, reponses] of [
    [{ lang: 'en' }, { 'langues/en.json': new Response('{abîmé') }],
    [{ lang: 'en' }, { 'langues/en.json': new Response('', { status: 404 }) }],
    [{ lang: 'fr', dataset: { langueAbimee: 'en' } }, {}],
  ]) {
    const { ids } = await ouvrir(contexte, reponses, null, racine);
    assert.equal(racine.lang, 'fr');
    assert.equal(ids['avis-langue'].hidden, false);
    assert.match(ids['avis-langue'].textContent, /« en ».*français/);
  }
});

test('la démo suit la langue, avec repli sur le français', async contexte => {
  for (const [reponses, attendu] of [[{}, 'demo.en.jsonl'], [{ 'demo.en.jsonl': new Response('', { status: 404 }) }, 'demo.jsonl']]) {
    const { ids, appels } = await ouvrir(contexte, reponses, null, { lang: 'en' });
    await ids.demo.cliquer();
    assert.ok(appels.includes(attendu));
  }
});

const rapportRadar = { n: 2, t: 1, type: 'radar', acteur: 'veille', texte: 'Sanofi semble le meilleur choix.', sources: ['https://www.reuters.com/a'], faits: [{ texte: 'Un fait', sources: ['https://www.lemonde.fr/a'] }],
  pistes: [{ entreprise: 'Sanofi', ticker: 'SAN.PA', pourquoi: 'Bonne santé', risque: 'Procès', date: '2027-01-28', evenement: 'Résultats', sources: ['https://www.lemonde.fr/a', 'http://mauvais.fr'],
    chiffres: { prix: 100.8, devise: 'EUR', multiple_benefices: 10.64, variation_1an_pct: 23.34, objectif_analystes: 156.5, nb_analystes: 19, ecart_objectif_pct: 55.7, source: 'https://finance.yahoo.com/q' } }],
  limites: ['Pas de cours du jour'] };

test('le rapport Radar affiche réponse, piste, risque et sources', async contexte => {
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapportRadar, fin]) }, id);
  assert.equal(ids.radar.hidden, false);
  assert.equal(ids['radar-reponse'].textContent, 'Sanofi semble le meilleur choix.');
  assert.equal(ids['radar-sources'].children[1].children[0].textContent, 'reuters.com');
  const [piste] = ids['radar-pistes'].children;
  assert.equal(piste.children[0].textContent, 'Sanofi');
  assert.match(piste.children[2].textContent, /^100,80\s€ · 10,6 fois les bénéfices attendus · \+23\s% sur 1 an$/);
  assert.match(piste.children[3].textContent, /^Ce que les analystes attendent\s: 156,50\s€.*, soit \+55,7\s%.*19 avis/);
  assert.equal(piste.children[4].textContent, 'Bonne santé');
  assert.equal(piste.children[5].textContent, 'Risque\u00a0: Procès');
  assert.equal(piste.children[6].textContent, 'Prochaine date\u00a0: 28 janvier 2027. Résultats');
  assert.deepEqual(piste.children[7].children.slice(1).map(p => p.children[0].textContent), ['lemonde.fr', 'Yahoo']);
  assert.equal(ids['radar-faits'].children[0].children[0].textContent, 'Un fait');
  assert.equal(ids['radar-limites'].children[0].textContent, 'Pas de cours du jour');
});

const echangeRadar = { question: 'Pourquoi pas Nvidia ?', texte: 'Le prix est élevé.', sources: ['https://www.reuters.com/b'], date: '2026-01-01', modele: 'sonnet' };

test('Radar affiche les échanges déjà enregistrés', async contexte => {
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapportRadar, fin]), [`/suite?id=${id}`]: { modele: 'opus', echanges: [echangeRadar] } }, id);
  assert.equal(ids['radar-suite'].hidden, false);
  const [echange] = ids['radar-echanges'].children;
  assert.equal(echange.children[0].textContent, 'Pourquoi pas Nvidia\u00a0?');
  assert.equal(echange.children[1].textContent, echangeRadar.texte);
  assert.equal(echange.children[2].textContent, 'Réponse de Claude Sonnet');
  assert.equal(echange.children[3].children[1].children[0].textContent, 'reuters.com');
  assert.equal(ids['radar-modele'].textContent, 'Recherche faite par Claude Opus.');
});

test('une ancienne discussion s\'ouvre depuis l\'accueil, avec son modèle', async contexte => {
  const { ids } = await ouvrir(contexte, {
    '/discussions': [{ id, question: "J'investis dans quoi ?", modele: 'opus', echanges: 2 }],
    [`/etat?id=${id}&depuis=0`]: lot([debut, rapportRadar, fin]), [`/suite?id=${id}`]: { modele: 'opus', echanges: [echangeRadar] }
  });
  assert.equal(ids.discussions.hidden, false);
  const [bouton, infos] = ids['liste-discussions'].children[0].children;
  assert.equal(bouton.children[0].textContent, "J'investis dans quoi\u00a0?");
  assert.match(infos.textContent, /Claude Opus, 2 questions$/);
  await bouton.cliquer();
  await new Promise(setImmediate); // les échanges se chargent après le rapport
  assert.equal(ids.radar.hidden, false);
  assert.equal(ids['radar-echanges'].children.length, 1);
  assert.deepEqual(ids['radar-suite'].scrollOptions, { block: 'start', behavior: 'instant' });
  assert.equal(document.activeElement, ids['radar-suite']);
});

test('les discussions affichent cinq questions puis un lien pour les autres', async contexte => {
  const discussions = Array.from({ length: 6 }, (_, i) => ({ id: `2026010${i + 1}-000001`, question: `Q${i}`, modele: 'opus', echanges: i === 0 ? 1 : 0 }));
  const { ids } = await ouvrir(contexte, { '/discussions': discussions });
  assert.equal(ids['liste-discussions'].children.filter(li => !li.hidden).length, 5);
  assert.equal(ids['autres-discussions'].textContent, 'Voir les autres');
  ids['autres-discussions'].cliqueur;
  await ids['autres-discussions'].cliquer();
  assert.equal(ids['liste-discussions'].children.filter(li => !li.hidden).length, 6);
  assert.equal(ids['autres-discussions'].hidden, true);
  assert.match(ids['liste-discussions'].children[0].children[1].textContent, /1 question$/);
});

test('cache la réponse Radar répétée et la réaffiche après vidage', async contexte => {
  const rapport = { ...rapportRadar, texte: 'Réponse identique.' };
  const boss = { n: 3, t: 2, type: 'reponse', acteur: 'decideur', texte: rapport.texte, genre: 'marche', explication: [{ cle: 'reponse', texte: rapport.texte }] };
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapport, boss, fin]) }, id);
  assert.equal(ids['radar-reponse'].hidden, true);
  assert.equal(ids['radar-sources'].children.length, 2);
  ids['radar-reponse'].hidden = false;
  ids['radar-reponse'].textContent = 'x';
  ids.ouvrir?.cliquer();
});

test('Radar ajoute sa réponse et vide la question après envoi', async contexte => {
  const reponse = Promise.withResolvers();
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapportRadar, fin]), [`/suite?id=${id}`]: { modele: 'opus', echanges: [] }, 'POST /suite': reponse.promise }, id);
  ids['radar-question'].value = echangeRadar.question;
  const attente = ids['radar-formulaire'].cliquer('submit');
  assert.equal(ids['radar-demander'].disabled, true);
  assert.match(ids['radar-statut'].textContent, /2 minutes/);
  reponse.resolve(echangeRadar);
  await attente;
  assert.equal(ids['radar-question'].value, '');
  assert.equal(ids['radar-echanges'].children[0].children[1].textContent, echangeRadar.texte);
  assert.equal(ids['radar-demander'].disabled, false);
});

test('arrêter la réunion ne perd pas la réponse attendue de Radar', async contexte => {
  const reponse = Promise.withResolvers();
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapportRadar]), [`/suite?id=${id}`]: { modele: 'opus', echanges: [] }, 'POST /suite': reponse.promise, 'POST /arreter': { ok: true } }, id);
  ids['radar-question'].value = echangeRadar.question;
  const attente = ids['radar-formulaire'].cliquer('submit');
  await ids.arreter.cliquer();
  assert.equal(ids['radar-demander'].disabled, true);
  assert.match(ids['radar-statut'].textContent, /2 minutes/);
  reponse.resolve(echangeRadar);
  await attente;
  assert.equal(ids['radar-echanges'].children.length, 1);
  assert.equal(ids['radar-demander'].disabled, false);
});

test('une erreur de Radar conserve la question', async contexte => {
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapportRadar, fin]), [`/suite?id=${id}`]: { modele: 'opus', echanges: [] }, 'POST /suite': Response.json({ erreur: 'Erreur test' }, { status: 400 }) }, id);
  ids['radar-question'].value = echangeRadar.question;
  await ids['radar-formulaire'].cliquer('submit');
  assert.equal(ids['radar-question'].value, echangeRadar.question);
  assert.equal(ids['radar-statut'].textContent, 'Erreur test');
  assert.equal(ids['radar-demander'].disabled, false);
});

test('la démo masque la discussion Radar', async contexte => {
  const { ids, appels, horloge } = await ouvrir(contexte, { 'demo.jsonl': new Response([debut, rapportRadar, fin].map(e => JSON.stringify(e)).join('\n')) });
  const rejeu = ids.demo.cliquer();
  await laisserRepondre();
  ids.passer.cliquer();
  await horloge();
  await rejeu;
  assert.equal(ids.radar.hidden, false);
  assert.equal(ids['radar-suite'].hidden, true);
  assert.ok(!appels.some(url => url.startsWith('/suite')));
});

test('un rapport Radar sans limites ni vraie date reste propre', async contexte => {
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, { ...rapportRadar, limites: [], pistes: [{ ...rapportRadar.pistes[0], date: '2027-99-99' }] }, fin]) }, id);
  assert.equal(ids['radar-titre-limites'].hidden, true);
  assert.equal(ids['radar-pistes'].children[0].children[6].textContent, 'Prochaine date\u00a0: inconnue');
});

test('une autre lecture vide le bloc Radar', async contexte => {
  const passe = '20260101-000002';
  const reponse = Promise.withResolvers();
  const { ids } = await ouvrir(contexte, {
    '/passees': [{ id: passe, nom: 'Ancienne' }], [etat()]: lot([debut, rapportRadar, fin]), [`/etat?id=${passe}&depuis=0`]: lot([fin]),
    [`/suite?id=${id}`]: { modele: 'opus', echanges: [echangeRadar] }, 'POST /suite': reponse.promise
  }, id);
  assert.equal(ids.radar.hidden, false);
  ids['radar-question'].value = 'Autre question';
  const attente = ids['radar-formulaire'].cliquer('submit');
  ids.passees.value = passe;
  ids.passees.cliquer('change');
  await ids.ouvrir.cliquer();
  reponse.resolve(echangeRadar);
  await attente;
  assert.equal(ids.radar.hidden, true);
  assert.equal(ids['radar-pistes'].children.length, 0);
  assert.equal(ids['radar-suite'].hidden, true);
  assert.equal(ids['radar-echanges'].children.length, 0);
  assert.equal(ids['radar-question'].value, '');
});

test('la raison d’une entreprise déjà montrée par Radar reste sous sa piste', async contexte => {
  const etudiees = [{ ticker: 'SAN.PA', nom: 'Sanofi', raison: 'Déjà vue' }, { ticker: 'AIR.PA', nom: 'Airbus', raison: 'Autre' }];
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapportRadar, { ...verdict, etudiees }, fin]) }, id);
  assert.equal(ids['radar-pistes'].children[0].children[1].textContent, 'Déjà vue');
  assert.deepEqual(ids['liste-etudiees'].children.map(li => li.children[0].textContent), ['Airbus']);
  assert.equal(ids['radar-portee'].textContent, 'La décision ci-dessus porte seulement sur Société test.');
  const sansRadar = await ouvrir(contexte, { [etat()]: lot([debut, { ...verdict, etudiees }, fin]) }, id);
  assert.equal(sansRadar.ids['liste-etudiees'].children.length, 2);
  assert.equal(sansRadar.ids.etudiees.hidden, false);
});

test('un prix en pence (GBp) s’affiche en livres', async contexte => {
  const pence = { n: 2, t: 1, type: 'entreprise', acteur: 'quant', texte: 'Lloyds', ticker: 'LLOY.L', prix: 13916, devise: 'GBp' };
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, pence, fin]) }, id);
  assert.ok(ids.journal.children.some(li => /^Lloyds\s: 139,16\s£$/.test(li.children[1].textContent)));
});

test('Radar affiche les ' + '\u00e9v\u00e9nements titr\u00e9s, avis, preuves et causes', async contexte => {
  const evenement = { titre: 'Décision', passe: 'Après le vote.', texte: 'Le port ferme.', futur: 'Il pourrait rouvrir.', effets: 'Le fret ralentit.', preuve: 'officiel', sources: ['https://www.lemonde.fr/a'] };
  const rapport = { ...rapportRadar, avis: 'Je reste prudente.', faits: [evenement], pistes: [{ ...rapportRadar.pistes[0], cause: 'Décision' }] };
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapport, fin]) }, id);
  assert.equal(ids['radar-avis'].hidden, false);
  assert.equal(ids['radar-avis-texte'].textContent, 'Je reste prudente.');
  assert.equal(ids['radar-volet-evenements'].hidden, false);
  assert.equal(ids['radar-volet-evenements'].open, false);   // le détail s'ouvre au clic
  assert.match(ids['radar-nombre-evenements'].textContent, /^\(\d+\)$/);
  assert.equal(ids['radar-titre-pistes'].hidden, false);
  assert.equal(ids['radar-evenements'].children[0].children[0].textContent, 'Décision');
  assert.equal(ids['radar-evenements'].children[0].children[1].textContent, 'Avant\u00a0: Après le vote.');
  assert.equal(ids['radar-evenements'].children[0].children[5].textContent, 'Confirm\u00e9 par un document officiel');
  assert.equal(ids['radar-pistes'].children[0].children[1].textContent, 'Li\u00e9 \u00e0\u00a0: Décision');
});

test('supprimer une discussion demande confirmation, gère annulation, suppression et erreur', async contexte => {
  const disc = [{ id, question: 'Question à supprimer', modele: 'opus', echanges: 0 }];
  const { ids, appels } = await ouvrir(contexte, {
    '/discussions': disc,
    'POST /supprimer': { ok: true }
  });
  const li = ids['liste-discussions'].children[0];
  const actions = li.children[2];
  const sup = actions.children[0];
  assert.equal(sup.textContent, 'Supprimer');
  // Premier clic : confirmation, focus sur Annuler
  sup.cliquer();
  const [texte, oui, annuler] = actions.children;
  assert.equal(texte.textContent, 'Supprimer définitivement\u00a0?');
  assert.equal(oui.textContent, 'Oui, supprimer');
  assert.equal(annuler.textContent, 'Annuler');
  assert.equal(document.activeElement, annuler);
  // Annulation : retour sur Supprimer et focus
  annuler.cliquer();
  assert.equal(actions.children[0], sup);
  assert.equal(document.activeElement, sup);
  // Suppression réussie : POST /supprimer puis recharge /discussions et /passees
  sup.cliquer();
  const avantD = appels.filter(u => u === '/discussions').length;
  const avantP = appels.filter(u => u === '/passees').length;
  await actions.children[1].cliquer();
  await laisserRepondre();
  assert.ok(appels.includes('/supprimer'));
  assert.equal(appels.filter(u => u === '/discussions').length, avantD + 1);
  assert.equal(appels.filter(u => u === '/passees').length, avantP + 1);
  // Erreur affichée dans la ligne
  const cas = await ouvrir(contexte, {
    '/discussions': disc,
    'POST /supprimer': Response.json({ erreur: 'Fichier ouvert' }, { status: 400 })
  });
  const liErr = cas.ids['liste-discussions'].children[0];
  liErr.children[2].children[0].cliquer();
  await liErr.children[2].children[1].cliquer();
  assert.equal(liErr.children[3].hidden, false);
  assert.equal(liErr.children[3].textContent, 'Fichier ouvert');
});

test('un ancien événement radar sans signaux ni relations ne plante pas', async contexte => {
  const ancien = { ...rapportRadar, faits: [], limites: [] };
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, ancien, fin]) }, id);
  assert.equal(ids.radar.hidden, false);
  assert.equal(ids['radar-tout'].hidden, true);
  assert.equal(ids['radar-preuve'].hidden, true);
  assert.equal(ids['radar-volet-monde'].hidden, true);
  assert.equal(ids['radar-titre-corrections'].hidden, true);
  assert.equal(ids['radar-volet-investisseurs'].hidden, true);
  assert.equal(ids['radar-investisseurs-note'].hidden, true);
  assert.equal(ids['radar-investisseurs-suite'].hidden, true);
});

test('Radar affiche preuve principale, monde et achats de dirigeants (5 visibles puis details)', async contexte => {
  const achat = i => ({
    ticker: `T${i}`, entreprise: `Societe ${i}`, industrie: 'Tech', personnes: 2, montant_usd: 1250000,
    date_operation: '2026-12-20', date_publique: '2026-12-22',
    noms: [{ nom: `Alice ${i}`, poste: 'CEO', montant_usd: 1250000, date: '2026-12-20' }],
    url: `https://sec.gov/t${i}`
  });
  const rapport = {
    ...rapportRadar, preuve: 'deux_sources',
    monde: [{ domaine: 'energie', texte: 'Le petrole monte.', sources: ['https://www.reuters.com/e'] }],
    investisseurs: Array.from({ length: 6 }, (_, i) => achat(i + 1))
  };
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapport, fin]) }, id);
  assert.equal(ids['radar-preuve'].hidden, false);
  assert.equal(ids['radar-preuve'].textContent, 'Confirmé par deux sources');
  assert.equal(ids['radar-volet-monde'].hidden, false);
  assert.equal(ids['radar-monde'].children[0].children[0].textContent, 'Energie');
  assert.equal(ids['radar-monde'].children[0].children[1].textContent, 'Le petrole monte.');
  assert.equal(ids['radar-volet-investisseurs'].hidden, false);
  assert.equal(ids['radar-investisseurs-note'].hidden, false);
  assert.equal(ids['radar-investisseurs'].children.length, 5);
  assert.equal(ids['radar-investisseurs-suite'].hidden, false);
  assert.equal(ids['radar-investisseurs-plus'].textContent, 'Voir les 1 autres achats');
  assert.equal(ids['radar-investisseurs-autres'].children.length, 1);
  const premier = ids['radar-investisseurs'].children[0];
  assert.equal(premier.children[0].textContent, 'Societe 1 (T1)');
  assert.match(premier.children[1].textContent, /Au moins 2 personnes ont acheté pour 1[\s\u202f]250[\s\u202f]000 dollars\. Dernier achat le 20 décembre 2026, rendu public le 22 décembre 2026\./);
  assert.equal(premier.children[2].textContent, 'Alice 1 (CEO)');
  assert.equal(premier.children[3].children[1].children[0].textContent, 'sec.gov');
});

test('Radar affiche les corrections globales et dans les événements et pistes', async contexte => {
  const rapport = {
    ...rapportRadar,
    faits: [{ titre: 'Hausse', texte: 'En cours.', correction: 'Chiffre révisé.', sources: ['https://a.fr/1'] }],
    pistes: [{ entreprise: 'Sanofi', ticker: 'SAN.PA', pourquoi: 'Solide', risque: 'Brevet', correction: 'Date reportée.', date: '', evenement: '', sources: ['https://a.fr/1'] }],
    corrections: [{ sujet: 'Sanofi', texte: 'Date reportée.', sources: ['https://www.reuters.com/c'] }]
  };
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut, rapport, fin]) }, id);
  assert.equal(ids['radar-titre-corrections'].hidden, false);
  const corr = ids['radar-corrections'].children[0];
  assert.equal(corr.children[0].textContent, 'Sanofi');
  assert.equal(corr.children[1].textContent, 'Date reportée.');
  assert.equal(corr.children[2].children[1].children[0].textContent, 'reuters.com');
  assert.ok(ids['radar-evenements'].children[0].children.some(e => e.textContent === 'Correction\u00a0: Chiffre révisé.'));
  assert.ok(ids['radar-pistes'].children[0].children.some(e => e.textContent === 'Correction\u00a0: Date reportée.'));
});

test('après suppression, le focus suit la position de la ligne puis le titre', async contexte => {
  let liste = [
    { id: '20260101-000001', question: 'Q1', modele: 'opus', echanges: 0 },
    { id: '20260102-000001', question: 'Q2', modele: 'opus', echanges: 0 },
    { id: '20260103-000001', question: 'Q3', modele: 'opus', echanges: 0 },
  ];
  const { ids } = await ouvrir(contexte, {
    get '/discussions'() { return liste; },
    'POST /supprimer': { ok: true }
  });
  // Supprime Q2 (position 1) -> focus sur le bouton Supprimer de Q3 qui prend la position 1
  liste = [liste[0], liste[2]];
  ids['liste-discussions'].children[1].children[2].children[0].cliquer();
  await ids['liste-discussions'].children[1].children[2].children[1].cliquer();
  assert.equal(document.activeElement, ids['liste-discussions'].children[1].children[2].children[0]);
  // Supprime la dernière ligne (position 1) -> focus sur la nouvelle dernière (position 0)
  liste = [liste[0]];
  ids['liste-discussions'].children[1].children[2].children[0].cliquer();
  await ids['liste-discussions'].children[1].children[2].children[1].cliquer();
  assert.equal(document.activeElement, ids['liste-discussions'].children[0].children[2].children[0]);
  // Supprime la dernière restante -> focus sur le titre
  liste = [];
  ids['liste-discussions'].children[0].children[2].children[0].cliquer();
  await ids['liste-discussions'].children[0].children[2].children[1].cliquer();
  assert.equal(document.activeElement, ids['titre-discussions']);
});

test('en direct, la page dit depuis quand la réunion dure, jamais pour une réunion finie', async contexte => {
  const { ids } = await ouvrir(contexte, { [etat()]: lot([debut], id) }, id);
  assert.equal(ids.depuis.hidden, false);
  assert.match(ids.depuis.textContent, /^Commencée il y a \d+ min$/);
  const finie = await ouvrir(contexte, { [etat()]: lot([debut, verdict, fin]) }, id);
  assert.equal(finie.ids.depuis.hidden, true);
});

test('le style cache une étiquette par son équipe, jamais par sa position', () => {
  const style = readFileSync(new URL('../frontend/style.css', import.meta.url), 'utf8');
  assert.doesNotMatch(style, /\.etiquette:(first|last|nth)/);
  assert.match(style, /\.etiquette\[data-acteur="decideur"\]/);
});
