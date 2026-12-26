const DECISIONS = ['acheter', 'attendre', 'eviter'];
const VOTES = ['oui', 'non'];
const GENRES = ['definition', 'marche', 'montant', 'hors_sujet', 'aucun_titre'];
const objet = valeur => valeur && typeof valeur === 'object' && !Array.isArray(valeur);
const texte = valeur => typeof valeur === 'string';
const montant = valeur => Number.isFinite(valeur) && valeur >= 0;
const numero = ev => Number.isSafeInteger(ev?.n) && ev.n > 0;

function complet(ev, acteurs) {
  if (!numero(ev) || !Number.isFinite(ev.t) || !texte(ev.texte)) return false;
  if (ev.type === 'debut' || ev.type === 'fin') return ev.acteur === null;
  if (!acteurs.includes(ev.acteur)) return false;
  switch (ev.type) {
    case 'travaille': case 'repos': case 'panne': case 'absent': case 'parole':
      return true;
    case 'appel':
      return ['recherche', 'tri', 'debat', 'avis', 'vote', 'explication'].includes(ev.etape) && texte(ev.ia) && Boolean(ev.ia)
        && typeof ev.ok === 'boolean' && montant(ev.duree)
        && [ev.entree, ev.sortie].every(n => n == null || (Number.isSafeInteger(n) && n > 0));
    case 'sujet':
      return texte(ev.ticker) && Boolean(ev.ticker);
    case 'entreprise':
      return texte(ev.ticker) && Boolean(ev.ticker)
        && (ev.prix == null || montant(ev.prix))
        && (ev.courbe == null || (Array.isArray(ev.courbe) && ev.courbe.every(Number.isFinite)));
    case 'avis':
      return DECISIONS.includes(ev.position);
    case 'vote':
      return VOTES.includes(ev.vote);
    case 'radar':
      return ['avis', 'preuve'].every(k => ev[k] == null || texte(ev[k]))
        && ['relations', 'signaux'].every(k => ev[k] == null || (Array.isArray(ev[k]) && ev[k].every(x => objet(x) && texte(x.titre))))
        && (ev.monde == null || (Array.isArray(ev.monde) && ev.monde.every(x => objet(x) && texte(x.domaine) && texte(x.texte))))
        && (ev.investisseurs == null || (Array.isArray(ev.investisseurs) && ev.investisseurs.every(x => objet(x) && texte(x.entreprise) && texte(x.ticker))))
        && (ev.corrections == null || (Array.isArray(ev.corrections) && ev.corrections.every(x => objet(x) && texte(x.sujet) && texte(x.texte))))
        && Array.isArray(ev.faits) && ev.faits.every(f => objet(f) && texte(f.texte) && ['titre', 'passe', 'futur', 'effets', 'preuve', 'correction'].every(k => f[k] == null || texte(f[k])))
        && Array.isArray(ev.pistes) && ev.pistes.every(p => objet(p) && texte(p.entreprise) && Boolean(p.entreprise) && texte(p.ticker) && Boolean(p.ticker) && (p.cause == null || texte(p.cause)) && (p.correction == null || texte(p.correction)))
        && Array.isArray(ev.limites) && ev.limites.every(texte);
    case 'reponse':
      return GENRES.includes(ev.genre) && Array.isArray(ev.explication);
    case 'verdict':
      return DECISIONS.includes(ev.verdict) && texte(ev.nom) && Boolean(ev.nom) && objet(ev.votes)
        && Object.entries(ev.votes).every(([acteur, vote]) =>
          acteurs.includes(acteur) && (vote === null || (objet(vote) && VOTES.includes(vote.vote))));
    default:
      return false;
  }
}

export function lireLot(evenements, dernier, acteurs) {
  const valides = [], ignores = [], numeros = new Set();
  for (const ev of evenements) {
    if (numero(ev) && (ev.n <= dernier || numeros.has(ev.n))) continue;
    if (!complet(ev, acteurs)) { ignores.push(ev); continue; }
    numeros.add(ev.n);
    valides.push(ev);
  }
  for (const ev of evenements) if (numero(ev)) dernier = Math.max(dernier, ev.n);
  valides.sort((a, b) => a.n - b.n);
  return { valides, ignores, dernier };
}

export function euros(valeur, langue, devise = 'EUR') {
  const sousCentime = valeur > 0 && valeur < .01;
  const decimales = valeur > 0 && valeur < 10 ? 2 : 0;
  const format = new Intl.NumberFormat(langue, {
    style: 'currency', currency: devise, currencyDisplay: 'narrowSymbol', minimumFractionDigits: decimales, maximumFractionDigits: decimales
  });
  return (sousCentime ? '< ' : '') + format.format(sousCentime ? .01 : valeur);
}

// Une perte affichée sans centimes s'arrondit vers le haut : 102,25 € donne 103 €.
export const perteHaute = perte => perte < 10 ? Math.ceil(Math.round(perte * 1e4) / 100) / 100 : Math.ceil(perte);

// En français, la ponctuation double, « % » et les guillemets ne se séparent jamais de leur mot.
export const insecable = texte => texte.replace(/ (?=[:;?!%»€$£]|CHF)/g, '\u00a0').replace(/« /g, '«\u00a0');

// L'identifiant d'une réunion est son heure de départ : AAAAMMJJ-HHMMSS, à l'heure du PC.
export function minutesDepuis(id, maintenant = Date.now()) {
  const m = /^(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)$/.exec(id);
  if (!m) return null;
  const [a, mois, j, h, min, s] = m.slice(1).map(Number);
  return Math.max(0, Math.floor((maintenant - new Date(a, mois - 1, j, h, min, s)) / 60000));
}

export const DEVISES = ['EUR', 'USD', 'GBP', 'CHF'];

export function montantsVerdict(ev) {
  if (ev.verdict !== 'acheter') return { mise: 0, perte: null };
  if (ev.montant_donne !== true) return { mise: null, perte: null };
  return {
    mise: montant(ev.mise_eur) ? ev.mise_eur : null,
    perte: montant(ev.perte_max_eur) ? perteHaute(ev.perte_max_eur) : null
  };
}

// Descend une étiquette qui en touche une autre. Une étiquette cachée (largeur 0) ne compte pas.
export function ecarter(boites, ecart = 3) {
  const posees = [];
  for (const b of boites.filter(b => b.w > 0).sort((a, b) => a.y - b.y)) {
    for (const p of posees) if (b.x < p.x + p.w && p.x < b.x + b.w && b.y < p.y + p.h + ecart && p.y < b.y + b.h + ecart) b.y = p.y + p.h + ecart;
    posees.push(b);
    posees.sort((a, b) => a.y - b.y);
  }
  return boites;
}
