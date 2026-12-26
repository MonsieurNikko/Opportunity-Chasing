import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { lireLot, euros, montantsVerdict, perteHaute, ecarter, insecable, minutesDepuis } from '../frontend/lecture.js';

const acteurs = ['quant', 'decideur', 'veille', 'controle', 'prevision', 'trading'];
const parole = (n, acteur = 'quant') => ({ n, t: 1, type: 'parole', acteur, texte: 'Un avis.' });

test('lit chaque événement valide une fois, dans l’ordre du journal', () => {
  const lot = lireLot([
    parole(7), parole(3), parole(5, 'inconnue'), parole(6), parole(6),
    { ...parole(8), type: 'verdict' }, null
  ], 3, acteurs);
  assert.deepEqual(lot.valides.map(e => e.n), [6, 7]);
  assert.equal(lot.ignores.length, 3);
  assert.equal(lot.dernier, 8);
  assert.deepEqual(lireLot([parole(8), parole(9)], lot.dernier, acteurs).valides, [parole(9)]);
});

test('lit tous les événements de la démo, dans chaque langue', () => {
  for (const fichier of ['demo.jsonl', 'demo.en.jsonl']) {
    const demo = readFileSync(new URL(`../frontend/${fichier}`, import.meta.url), 'utf8').trim().split('\n').map(JSON.parse);
    const lot = lireLot(demo, 0, acteurs);
    assert.deepEqual(lot.ignores, []);
    assert.deepEqual(lot.valides, demo);
  }
});

test('garde les centimes sous dix euros et signale les fractions de centime', () => {
  assert.match(euros(0, 'fr'), /^0\s€$/);
  assert.match(euros(0.004, 'fr'), /^< 0,01\s€$/);
  assert.match(euros(0.3, 'fr'), /^0,30\s€$/);
  assert.match(euros(9.95, 'fr'), /^9,95\s€$/);
  assert.match(euros(10.3, 'fr'), /^10\s€$/);
});

test('distingue une perte inconnue d’une perte nulle', () => {
  const achat = { verdict: 'acheter', montant_donne: true, mise_eur: 1.5 };
  assert.deepEqual(montantsVerdict(achat), { mise: 1.5, perte: null });
  assert.deepEqual(montantsVerdict({ ...achat, perte_max_eur: 0 }), { mise: 1.5, perte: 0 });
  assert.equal(montantsVerdict({ ...achat, perte_max_eur: 102.25 }).perte, 103);
  assert.deepEqual([5.124, 5.4, 110].map(perteHaute), [5.13, 5.4, 110]);
  assert.deepEqual(montantsVerdict({ ...achat, montant_donne: false }), { mise: null, perte: null });
});

test('n’accepte une réponse sans vote que complète', () => {
  const reponse = { n: 1, t: 1, type: 'reponse', acteur: 'decideur', texte: 'x', genre: 'marche', explication: [] };
  const lot = lireLot([reponse, { ...reponse, n: 2, genre: 'achat' }, { ...reponse, n: 3, explication: 'x' }, { ...reponse, n: 4, texte: 3 }], 0, acteurs);
  assert.deepEqual(lot.valides, [reponse]);
});

test('écarte les étiquettes qui se touchent, sans bouger les autres', () => {
  const b = (x, y, w = 60) => ({ x, y, w, h: 20 });
  const r = ecarter([b(100, 10), b(110, 15), b(120, 20), b(300, 12), b(100, 10, 0)]);
  assert.deepEqual(r.map(e => e.y), [10, 33, 56, 12, 10]);
});

test('accepte un rapport Radar et une étape « recherche », refuse une piste sans ticker', () => {
  const piste = { entreprise: 'Sanofi', ticker: 'SAN.PA', pourquoi: 'x', risque: 'y', date: '', evenement: '', sources: [], chiffres: { prix: 100.8, devise: 'EUR' } };
  const radar = { n: 6, t: 1, type: 'radar', acteur: 'veille', texte: 'Réponse.', faits: [{ texte: 'Fait', sources: ['https://a.fr/x'] }], pistes: [piste], limites: ['Limite'] };
  const appel = { n: 10, t: 1, type: 'appel', acteur: 'veille', texte: '', etape: 'recherche', ia: 'claude/sonnet', ok: true, duree: 2, entree: null, sortie: null };
  const lot = lireLot([radar, { ...radar, n: 7, pistes: [{ ...piste, ticker: '' }] }, { ...radar, n: 8, faits: [null] }, { ...radar, n: 9, limites: [3] }, appel], 0, acteurs);
  assert.deepEqual(lot.valides.map(e => e.n), [6, 10]);
  assert.equal(lot.ignores.length, 3);
});

test('valide les champs facultatifs Radar seulement quand ce sont des textes', () => {
  const base = { n: 1, t: 1, type: 'radar', acteur: 'veille', texte: '\u0052\u00e9ponse', faits: [{ texte: '\u00c9v\u00e9nement', sources: [], titre: 'D\u00e9cision', correction: 'Date modifiée.' }], pistes: [{ entreprise: 'A', ticker: 'A', cause: 'D\u00e9cision', correction: 'Chiffre corrigé.' }], limites: [], corrections: [{ sujet: 'A', texte: 'Chiffre corrigé.', sources: [] }] };
  assert.equal(lireLot([base], 0, acteurs).valides.length, 1);
  for (const change of [{ avis: 2 }, { preuve: false }, { corrections: 'x' }, { corrections: [{ sujet: 'A' }] }, { faits: [{ texte: 'x', futur: [] }] }, { faits: [{ texte: 'x', correction: 3 }] }, { pistes: [{ entreprise: 'A', ticker: 'A', cause: {} }] }, { pistes: [{ entreprise: 'A', ticker: 'A', correction: false }] }])
    assert.equal(lireLot([{ ...base, ...change }], 0, acteurs).valides.length, 0);
});

test('la ponctuation française reste avec son mot, les adresses ne changent pas', () => {
  assert.equal(insecable('Tout petit : 110 €. « Oui » ? +5 % !'), 'Tout petit\u00a0: 110\u00a0€. «\u00a0Oui\u00a0»\u00a0? +5\u00a0%\u00a0!');
  assert.equal(insecable('https://exemple.fr/a?b=1:2'), 'https://exemple.fr/a?b=1:2');
});

test('la durée vient de l’heure de départ de la réunion', () => {
  const depart = new Date(2026, 11, 26, 12, 0, 0).getTime();
  assert.equal(minutesDepuis('20261226-120000', depart + 59_000), 0);
  assert.equal(minutesDepuis('20261226-120000', depart + 6.5 * 60_000), 6);
  assert.equal(minutesDepuis('20261226-120000', depart - 5_000), 0);
  assert.equal(minutesDepuis('demo'), null);
});
