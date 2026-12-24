import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { lireLot, euros, montantsVerdict, perteHaute } from '../frontend/lecture.js';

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
