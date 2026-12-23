// La salle en 3D. Elle ne décide de rien : app.js lui dit qui travaille, qui parle et qui vote.
import * as T from './vendor/three.module.js';

export const EQUIPES = {
  veille:    { couleur: '#ff7fb0', angle: 248 },
  controle:  { couleur: '#e8402f', angle: 180 },
  quant:     { couleur: '#37a8ff', angle: 112 },
  prevision: { couleur: '#2fa866', angle: 48 },
  trading:   { couleur: '#8450e0', angle: 312 },
};
const ENCRE = '#14205c', BLANC = '#ffffff', SOLEIL = '#ffc629';
const PEAUX = ['#f3c9a5', '#8d5a3b', '#e0a878', '#5e3a28', '#f6d7bd'];
const CHEVEUX = ['#2b1a14', '#111118', '#7a4320', '#c98a3a', '#3b2a55'];
const RAD = Math.PI / 180, PI = Math.PI;
const surCercle = (deg, r) => new T.Vector3(Math.sin(deg * RAD) * r, 0, Math.cos(deg * RAD) * r);
const vers = (a, b, dt, v = 7) => a + (b - a) * (1 - Math.exp(-dt * v));
const tourner = (a, b, dt, v) => a + (((b - a + PI) % (2 * PI) + 2 * PI) % (2 * PI) - PI) * (1 - Math.exp(-dt * v));

export function creerSalle(toile, { calme = false, image, marge = () => 0 } = {}) {
  const rendu = new T.WebGLRenderer({ canvas: toile, antialias: true, alpha: true, powerPreference: 'high-performance' });
  rendu.shadowMap.enabled = true;
  rendu.shadowMap.type = T.PCFShadowMap;
  let densite = Math.min(devicePixelRatio, 2);
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(30, 1, 1, 80);

  scene.add(new T.HemisphereLight('#ffffff', '#7f8fe8', 2.1));
  const soleil = new T.DirectionalLight('#fff1d6', 2.6);
  soleil.position.set(7, 13, 8);
  soleil.castShadow = true;
  soleil.shadow.mapSize.set(2048, 2048);
  Object.assign(soleil.shadow.camera, { left: -10, right: 10, top: 10, bottom: -10, near: 1, far: 34 });
  soleil.shadow.radius = 4;
  soleil.shadow.normalBias = 0.03;
  scene.add(soleil);

  // Matières et formes partagées : peu d'objets différents, donc un rendu léger.
  const matieres = new Map();
  const mat = (c, brille = 0) => {
    const k = c + brille;
    if (!matieres.has(k)) matieres.set(k, new T.MeshStandardMaterial({ color: c, roughness: .78, emissive: brille ? c : '#000', emissiveIntensity: brille }));
    return matieres.get(k);
  };
  const objet = (forme, matiere, x = 0, y = 0, z = 0, parent = scene, ombre = true) => {
    const m = new T.Mesh(forme, typeof matiere === 'string' ? mat(matiere) : matiere);
    m.position.set(x, y, z);
    m.castShadow = m.receiveShadow = ombre;
    parent.add(m);
    return m;
  };
  const boite = (l, h, p) => new T.BoxGeometry(l, h, p);
  const groupe = (parent = scene, x = 0, y = 0, z = 0) => { const g = new T.Group(); g.position.set(x, y, z); parent.add(g); return g; };
  const affiche = (l, h) => {
    const c = document.createElement('canvas');
    c.width = l; c.height = h;
    const t = new T.CanvasTexture(c);
    t.colorSpace = T.SRGBColorSpace;
    t.anisotropy = 8;
    return { c, x: c.getContext('2d'), t };
  };

  // ---------- La pièce ----------
  objet(boite(15.4, .5, 12.6), '#0f1c66', 0, -.52, 0);
  objet(boite(15, .3, 12.2), SOLEIL, 0, -.15, 0);
  objet(new T.CylinderGeometry(5.3, 5.3, .02, 72), '#ffd75e', 0, .01, 0);
  const MUR = '#e9edff', H = 4.5;
  objet(boite(15, H, .24), MUR, 0, H / 2, -6);
  objet(boite(.24, H, 7.3), MUR, -7.4, H / 2, -2.35);
  objet(boite(.24, H, 2.3), MUR, -7.4, H / 2, 4.95);
  objet(boite(.24, H - 2.5, 2.5), MUR, -7.4, 2.5 + (H - 2.5) / 2, 2.55);
  objet(boite(15, .14, .3), ENCRE, 0, H + .05, -6);
  objet(boite(.3, .14, 12.2), ENCRE, -7.4, H + .05, 0);
  objet(boite(15, .16, .06), ENCRE, 0, .08, -5.86);
  const porte = groupe(scene, -7.3, 0, 1.32);
  objet(boite(.09, 2.46, 2.42), '#e8402f', 0, 1.23, 1.21, porte);
  objet(new T.SphereGeometry(.07, 12, 10), BLANC, .1, 1.15, 2.2, porte);
  for (const z of [-4.3, -1.5]) {                                   // fenêtres
    objet(boite(.08, 1.9, 2.1), BLANC, -7.26, 2.05, z);
    objet(boite(.04, 1.66, .9), mat('#9fd4ff', .55), -7.2, 2.05, z - .48, scene, false);
    objet(boite(.04, 1.66, .9), mat('#9fd4ff', .55), -7.2, 2.05, z + .48, scene, false);
  }
  const plante = (x, z, e) => {
    const g = groupe(scene, x, 0, z);
    g.scale.setScalar(e);
    objet(new T.CylinderGeometry(.34, .26, .56, 20), BLANC, 0, .28, 0, g);
    for (let i = 0; i < 9; i++) {
      const f = objet(new T.SphereGeometry(.2, 10, 8), i % 2 ? '#1f7d4a' : '#2fa866', Math.sin(i * 2.4) * .3, 1 + (i % 4) * .22, Math.cos(i * 2.4) * .3, g);
      f.scale.set(.62, 1.9, .3);
      f.rotation.set(Math.cos(i * 2.4) * .55, i * 2.4, -Math.sin(i * 2.4) * .55);
    }
  };
  plante(6.5, -5, 1.25); plante(-6.6, 5.4, .95);
  const etagere = groupe(scene, 5.1, 0, -5.55);
  for (const y of [.5, 1.15, 1.8]) objet(boite(1.7, .07, .46), BLANC, 0, y, 0, etagere);
  for (const x of [-.82, .82]) objet(boite(.07, 1.85, .46), BLANC, x, .92, 0, etagere);
  ['#e8402f', '#2348d6', '#2fa866', '#ff7fb0', '#8450e0', '#14205c', '#37a8ff', '#e8402f', '#2fa866', '#2348d6'].forEach((c, i) =>
    objet(boite(.12, .34 + (i % 3) * .06, .3), c, -.62 + (i % 5) * .15 + (i > 4 ? .5 : 0), (i > 4 ? 1.36 : .72) + (i % 3) * .03, 0, etagere));

  // Horloge : l'heure du PC.
  const horloge = groupe(scene, 5.1, 3.3, -5.84);
  objet(new T.CylinderGeometry(.42, .42, .07, 40), ENCRE, 0, 0, 0, horloge).rotation.x = PI / 2;
  objet(new T.CylinderGeometry(.36, .36, .08, 40), BLANC, 0, 0, .01, horloge).rotation.x = PI / 2;
  const aiguilles = [.2, .29].map((l, i) => {
    const g = groupe(horloge, 0, 0, .07);
    objet(boite(.045 - i * .015, l, .02), i ? '#e8402f' : ENCRE, 0, l / 2, 0, g, false);
    return g;
  });

  // Grand écran au mur.
  objet(boite(6.2, 2.75, .12), ENCRE, -.9, 2.95, -5.8);
  const mural = affiche(1536, 660);
  objet(new T.PlaneGeometry(5.95, 2.55), new T.MeshBasicMaterial({ map: mural.t, toneMapped: false }), -.9, 2.95, -5.73, scene, false);
  const POLICE = '"Bricolage Grotesque", sans-serif';
  function ecrireMur({ haut = '', gros = '', bas = '', fond = '#1b37b8', encre = BLANC, courbe }) {
    const { x, c, t } = mural;
    x.fillStyle = fond; x.fillRect(0, 0, c.width, c.height);
    x.fillStyle = encre; x.textBaseline = 'middle';
    const ligne = (texte, taille, y, poids) => {
      do x.font = `${poids} ${taille}px ${POLICE}`; while (x.measureText(texte).width > c.width - 140 && (taille -= 4) > 26);
      x.fillText(texte, 70, y, c.width - 140);
    };
    if (haut) ligne(haut, 66, 120, 500);
    if (gros) ligne(gros, courbe ? 190 : 230, courbe ? 290 : 335, 800);
    if (bas) ligne(bas, 66, 550, 500);
    if (courbe?.length > 1) {                                       // le prix des derniers mois, sous le nom
      const min = Math.min(...courbe), max = Math.max(...courbe), X = i => 620 + i / (courbe.length - 1) * 830, Y = v => 590 - (v - min) / (max - min || 1) * 150;
      x.strokeStyle = SOLEIL; x.lineWidth = 11; x.lineJoin = x.lineCap = 'round'; x.beginPath();
      courbe.forEach((v, i) => x.lineTo(X(i), Y(v)));
      x.stroke();
      x.fillStyle = SOLEIL; x.beginPath(); x.arc(X(courbe.length - 1), Y(courbe.at(-1)), 17, 0, 7); x.fill();
    }
    t.needsUpdate = true;
    besoin = true; relancer();
  }

  // ---------- Table ronde ouverte devant : le décideur passe par là ----------
  const OUVERTURE = 22 * RAD, INT = 1.95, EXT = 3.35;
  const profil = [[INT, .74], [EXT - .05, .74], [EXT, .78], [EXT, .84], [EXT - .05, .88], [INT + .05, .88], [INT, .84], [INT, .74]].map(p => new T.Vector2(...p));
  objet(new T.LatheGeometry(profil, 96, OUVERTURE / 2, 2 * PI - OUVERTURE), new T.MeshStandardMaterial({ color: BLANC, roughness: .4, side: T.DoubleSide }));
  for (const s of [-1, 1]) {
    const b = objet(boite(.05, .14, EXT - INT), BLANC, 0, .81, 0);
    b.position.copy(surCercle(s * 11, (INT + EXT) / 2)).setY(.81);
    b.rotation.y = s * 11 * RAD;
  }
  for (const a of [28, 80, 146, 214, 280, 332]) {
    const p = surCercle(a, 2.65);
    objet(new T.CylinderGeometry(.09, .15, .74, 16), ENCRE, p.x, .37, p.z);
  }
  objet(new T.CylinderGeometry(1.15, 1.2, .1, 56), '#2348d6', 0, .05, 0);

  // ---------- Écrans d'ordinateur : chaque métier a le sien ----------
  const dessins = {
    quant(x, t) {                                                   // bougies
      for (let i = 0; i < 12; i++) {
        const h = 26 + 22 * Math.sin(i * 1.7 + t), y = 80 + 26 * Math.sin(i * .6 + t * .7);
        x.fillStyle = Math.sin(i * 1.7 + t) > 0 ? '#5ff0a5' : '#ff8d80';
        x.fillRect(14 + i * 19, y - h / 2, 11, h); x.fillRect(18 + i * 19, y - h / 2 - 9, 3, h + 18);
      }
    },
    veille(x, t) {                                                  // articles qui défilent
      for (let i = -1; i < 5; i++) {
        const y = i * 42 - (t * 26) % 42 + 20;
        x.fillStyle = '#ffd0e2'; x.fillRect(14, y, 34, 28);
        x.fillStyle = BLANC; x.fillRect(58, y, 150 - (i + 1) % 3 * 22, 9); x.fillRect(58, y + 16, 110 + (i + 1) % 2 * 40, 7);
      }
    },
    trading(x, t) {                                                 // balance mise / perte
      const h = 60 + 28 * Math.sin(t * 1.3);
      x.fillStyle = SOLEIL; x.fillRect(46, 140 - h, 60, h);
      x.fillStyle = '#ff8d80'; x.fillRect(136, 140 - h * .9, 60, h * .9);
      x.fillStyle = BLANC; x.fillRect(24, 142, 194, 5);
    },
    prevision(x, t) {                                               // éventail de trajectoires
      x.lineWidth = 4;
      for (let k = -3; k <= 3; k++) {
        x.strokeStyle = k ? '#a9f5c9' : BLANC; x.beginPath(); x.moveTo(14, 84);
        for (let i = 1; i < 12; i++) x.lineTo(14 + i * 19, 84 + k * i * 1.9 + 7 * Math.sin(i + t * 2 + k));
        x.stroke();
      }
    },
    controle(x, t) {                                                // liste vérifiée
      const fait = Math.floor(t * 1.2) % 5;
      for (let i = 0; i < 4; i++) {
        x.fillStyle = i < fait ? '#ff9a90' : '#ffffff55'; x.fillRect(18, 16 + i * 34, 22, 22);
        x.fillStyle = BLANC; x.fillRect(54, 22 + i * 34, 160 - i % 2 * 42, 9);
      }
    },
  };
  const ordis = {};
  for (const [cle, e] of Object.entries(EQUIPES)) {
    const a = affiche(240, 156);
    ordis[cle] = { ...a, matiere: new T.MeshBasicMaterial({ map: a.t, toneMapped: false }), logo: new T.MeshStandardMaterial({ color: e.couleur, emissive: e.couleur, emissiveIntensity: 0 }), t: Math.random() * 9 };
    dessiner(cle, 'eteint');
  }
  function dessiner(cle, mode, dt = 0) {
    const o = ordis[cle];
    o.x.fillStyle = mode === 'panne' ? '#a31f14' : mode === 'eteint' ? '#0b1238' : '#14205c';
    o.x.fillRect(0, 0, 240, 156);
    if (mode === 'travaille') dessins[cle](o.x, o.t += dt);
    else if (mode === 'repos') { o.x.globalAlpha = .45; dessins[cle](o.x, o.t); o.x.globalAlpha = 1; }
    o.logo.emissiveIntensity = mode === 'travaille' ? .9 : 0;
    o.matiere.map.needsUpdate = true;
  }

  function chaise(pos, cap, couleur = ENCRE) {
    const g = groupe(scene, pos.x, pos.y, pos.z);
    g.rotation.y = cap;
    objet(boite(.62, .09, .58), couleur, 0, .47, 0, g);
    objet(boite(.6, .66, .08), couleur, 0, .92, -.31, g);
    objet(new T.CylinderGeometry(.045, .045, .4, 10), '#8d99d6', 0, .25, 0, g);
    objet(new T.CylinderGeometry(.27, .3, .05, 20), '#8d99d6', 0, .05, 0, g);
    return g;
  }

  // ---------- Personnages ----------
  const capsule = (r, l) => new T.CapsuleGeometry(r, l, 5, 14);
  const F = { cuisse: capsule(.1, .2), tibia: capsule(.085, .2), bras: capsule(.075, .17), torse: capsule(.235, .3), tete: new T.SphereGeometry(.27, 28, 22),
    calotte: new T.SphereGeometry(.292, 28, 16, 0, 2 * PI, 0, 1.75), oeil: new T.SphereGeometry(.034, 10, 8), main: new T.SphereGeometry(.082, 12, 10), pied: boite(.17, .1, .3), chignon: new T.SphereGeometry(.14, 14, 12) };
  function personnage(i, pull, chef) {
    const g = groupe(), corps = groupe(g, 0, .68, 0), peau = PEAUX[i % 5], poil = CHEVEUX[(i * 2 + 1) % 5], pantalon = chef ? ENCRE : ['#2b3a86', '#3d3f52'][i % 2];
    const membre = (parent, x, y, z, forme, c, l) => { const p = groupe(parent, x, y, z); objet(forme, c, 0, -l / 2, 0, p); return p; };
    const jambes = [-1, 1].map(s => {
      const cuisse = membre(corps, s * .125, 0, 0, F.cuisse, pantalon, .32), genou = membre(cuisse, 0, -.32, 0, F.tibia, pantalon, .3);
      objet(F.pied, BLANC, 0, -.31, .06, genou);
      return { cuisse, genou };
    });
    const buste = groupe(corps);
    objet(F.torse, pull, 0, .32, 0, buste);
    if (chef) { objet(boite(.09, .34, .03), SOLEIL, 0, .36, .235, buste); }
    const bras = [-1, 1].map(s => {
      const epaule = membre(buste, s * .285, .54, 0, F.bras, pull, .24), coude = membre(epaule, 0, -.26, 0, F.bras, pull, .22);
      epaule.rotation.z = s * .12;
      objet(F.main, peau, 0, -.29, 0, coude);
      return { epaule, coude };
    });
    const tete = groupe(buste, 0, .92, 0);
    objet(F.tete, peau, 0, 0, 0, tete);
    const h = objet(F.calotte, poil, 0, .015, -.02, tete);
    h.rotation.x = -.42;
    if (i % 3 === 1) objet(F.chignon, poil, 0, .27, -.16, tete);
    if (i % 3 === 2) { const l = objet(F.chignon, poil, 0, -.12, -.2, tete); l.scale.set(1.7, 2, .9); }
    for (const s of [-1, 1]) objet(F.oeil, ENCRE, s * .095, .01, .252, tete, false);
    g.visible = false;
    return { g, corps, buste, tete, jambes, bras, phase: i * 1.3, chemin: [], attente: 0, assis: 0, cap: 0, capAssis: 0, vitesse: 0, regard: 0, geste: 0 };
  }

  const gens = [], parEquipe = {};
  let n = 0;
  for (const [cle, e] of Object.entries(EQUIPES)) {
    parEquipe[cle] = [];
    for (const d of [-13, 13]) {
      const a = e.angle + d, place = surCercle(a, 3.78), p = personnage(n++, e.couleur);
      Object.assign(p, { cle, angle: a, place, capAssis: (a + 180) * RAD });
      chaise(place, p.capAssis);
      const o = groupe(scene, ...surCercle(a, 2.98).setY(.88).toArray());
      o.rotation.y = a * RAD;
      objet(boite(.56, .03, .38), '#c5cdf2', 0, .015, 0, o);
      objet(boite(.48, .01, .2), '#8d99d6', 0, .034, .04, o, false);
      const couvercle = groupe(o, 0, .03, -.19);
      couvercle.rotation.x = -.28;
      objet(boite(.56, .38, .025), '#c5cdf2', 0, .19, 0, couvercle);
      objet(new T.PlaneGeometry(.51, .33), ordis[cle].matiere, 0, .19, .014, couvercle, false);
      const rond = objet(new T.CircleGeometry(.055, 20), ordis[cle].logo, 0, .19, -.014, couvercle, false);
      rond.rotation.y = PI;
      if (d < 0) { const t = surCercle(a - 6.5, 2.75); objet(new T.CylinderGeometry(.07, .06, .14, 16), e.couleur, t.x, .95, t.z); }
      gens.push(p); parEquipe[cle].push(p);
    }
  }
  const chef = personnage(3, ENCRE, true);
  Object.assign(chef, { cle: 'decideur', angle: 0, place: new T.Vector3(0, .1, 0), capAssis: 0 });
  const siege = chaise(chef.place, 0, SOLEIL);
  gens.push(chef); parEquipe.decideur = [chef];

  // Pancartes de vote.
  const pancartes = {};
  const textures = Object.fromEntries([['oui', '#17804a'], ['non', '#c92c1c']].map(([v, c]) => {
    const a = affiche(256, 256);
    a.x.fillStyle = BLANC; a.x.beginPath(); a.x.arc(128, 128, 127, 0, 7); a.x.fill();
    a.x.fillStyle = c; a.x.beginPath(); a.x.arc(128, 128, 114, 0, 7); a.x.fill();
    return [v, a];
  }));
  function lettres() {
    for (const [v, a] of Object.entries(textures)) {
      a.x.fillStyle = BLANC; a.x.font = `800 94px ${POLICE}`; a.x.textAlign = 'center'; a.x.textBaseline = 'middle';
      a.x.fillText(v.toUpperCase(), 128, 136); a.t.needsUpdate = true;
    }
  }

  // ---------- État ----------
  const etats = {}; let presents = false, orateur = null, finEntree = null, verdictVu = false, besoin = true, horlogeEcran = 0;
  const camCible = { d: 1, x: 0, y: .9 }, cam = { d: 1, x: 0, y: .9 }, souris = { x: 0, y: 0 };
  function chemin(p) {
    const depart = Math.atan2(-4.3, 2.55) / RAD, R = 5;
    const but = p === chef ? 0 : p.angle;
    let ecart = ((but - depart + 540) % 360) - 180;
    const pts = [new T.Vector3(-8.8, 0, 2.55), new T.Vector3(-6.2, 0, 2.55)];
    const pas = Math.max(2, Math.ceil(Math.abs(ecart) / 8));
    for (let i = 0; i <= pas; i++) pts.push(surCercle(depart + ecart * i / pas, R));
    if (p !== chef) pts.push(surCercle(p.angle, 4.35));
    pts.push(p.place.clone());
    return pts;
  }
  function asseoir(p) { p.g.visible = true; p.g.position.copy(p.place); p.cap = p.capAssis; p.assis = 1; p.chemin = []; p.attente = 0; }

  const api = {
    /** Les équipes entrent et s'assoient. La promesse est tenue quand tout le monde est assis. */
    entrer(instantane = false) {
      if (instantane) {
        presents = true; gens.forEach(asseoir); finirEntree(); relancer();
        return Promise.resolve();
      }
      if (presents) return finEntree ?? Promise.resolve();
      presents = true;
      if (calme) { gens.forEach(asseoir); relancer(); return Promise.resolve(); }
      const ordre = [chef, ...['prevision', 'quant', 'controle', 'veille', 'trading'].flatMap(c => parEquipe[c])];
      ordre.forEach((p, i) => { p.chemin = chemin(p); p.g.position.copy(p.chemin.shift()); p.attente = .25 + i * .42; p.assis = 0; p.cap = PI / 2; p.g.visible = true; });
      finEntree = new Promise(r => { api._assis = r; });
      relancer();
      return finEntree;
    },
    vider() {
      gens.forEach(p => { p.g.visible = false; p.assis = 0; });
      presents = false; finirEntree(); api.nettoyer();
    },
    nettoyer() {
      for (const cle of Object.keys(EQUIPES)) { etats[cle] = 'eteint'; dessiner(cle, 'eteint'); }
      for (const v of Object.values(pancartes)) scene.remove(v);
      for (const k of Object.keys(pancartes)) delete pancartes[k];
      etats.decideur = 'eteint'; orateur = null; verdictVu = false; camCible.d = 1; camCible.x = 0; camCible.y = .9; besoin = true; relancer();
    },
    etat(cle, e) { etats[cle] = e; if (EQUIPES[cle]) dessiner(cle, e === 'absent' ? 'eteint' : e); relancer(); },
    parler(cle) { orateur = cle; relancer(); },
    voter(cle, vote, instantane = false) {
      const p = parEquipe[cle]?.[0];
      if (!p) return;
      if (pancartes[cle]) scene.remove(pancartes[cle]);
      const s = new T.Sprite(new T.SpriteMaterial({ map: textures[vote].t, depthTest: false, toneMapped: false }));
      s.position.copy(p.place).setY(2.5); s.renderOrder = 5; s.scale.setScalar(instantane ? .92 : .01);
      pancartes[cle] = s; p.vote = true; scene.add(s); relancer();
    },
    verdict(instantane = false) {
      verdictVu = true; orateur = 'decideur'; camCible.d = marge() ? .97 : .9; camCible.y = 1.2;
      if (instantane) { chef.assis = 0; Object.assign(cam, camCible); }
      relancer();
    },
    mur: ecrireMur,
    /** Position à l'écran d'une équipe, au-dessus des têtes. */
    point(cle, hauteur = 2.2) {
      // Après le vote, le nom descend sur la table pour laisser voir la pancarte.
      const v = cle === 'decideur' ? new T.Vector3(0, hauteur + .1, 0) : pancartes[cle] && hauteur < 2.25 ? surCercle(EQUIPES[cle].angle, 2.6).setY(.55) : surCercle(EQUIPES[cle].angle, 3.78).setY(hauteur);
      v.project(camera);
      return { x: (v.x + 1) / 2 * toile.clientWidth, y: (1 - v.y) / 2 * toile.clientHeight };
    },
    mesurer: () => ({ appels: rendu.info.render.calls, triangles: rendu.info.render.triangles, msParImage: +moyenne.toFixed(2), densite }),
    renduUnique: () => { besoin = true; relancer(); },
  };
  function finirEntree() {
    api._assis?.();
    api._assis = null;
    finEntree = null;
  }

  // ---------- Animation ----------
  const V = new T.Vector3();
  function bouger(p, dt, t) {
    const e = etats[p.cle] ?? 'eteint', second = parEquipe[p.cle][1] === p;
    let marche = 0;
    if (p.chemin.length) {
      if ((p.attente -= dt) <= 0) {
        let reste = 2.9 * dt;
        while (reste > 0 && p.chemin.length) {
          V.subVectors(p.chemin[0], p.g.position);
          const d = V.length();
          if (d <= reste) { p.g.position.copy(p.chemin.shift()); reste -= d; } else { p.g.position.addScaledVector(V, reste / d); p.cap = tourner(p.cap, Math.atan2(V.x, V.z), dt, 11); reste = 0; }
        }
        marche = 1; p.phase += dt * 9.5;
      }
    } else if (p.g.visible) {
      p.cap = tourner(p.cap, p.capAssis, dt, 8);
      if (Math.abs(Math.sin((p.cap - p.capAssis) / 2)) < .2 || p.assis > .05) p.assis = vers(p.assis, p === chef && verdictVu ? 0 : 1, dt, 6);
    }
    p.vitesse = vers(p.vitesse, marche, dt, 10);
    const s = p.assis, m = p.vitesse, parle = orateur === p.cle && !second, tape = !calme && s > .9 && e === 'travaille';
    if (p === chef && !p.chemin.length) {                            // le décideur se tourne vers celui qui parle
      const cible = orateur && EQUIPES[orateur] ? EQUIPES[orateur].angle * RAD : 0;
      p.capAssis = tourner(p.capAssis, cible, dt, 3.5); siege.rotation.y = p.capAssis;
    }
    if (p === chef && !p.chemin.length && p.g.visible) p.g.position.set(p.place.x + Math.sin(p.cap) * .55 * (1 - p.assis), p.place.y, p.place.z + Math.cos(p.cap) * .55 * (1 - p.assis));  // debout, il quitte la chaise
    p.g.rotation.y = p.cap;
    p.corps.position.y = .68 - s * .06 + m * Math.abs(Math.sin(p.phase)) * .045 + (calme ? 0 : Math.sin(t * 1.6 + p.phase) * .006);
    p.jambes.forEach((j, i) => {
      const o = Math.sin(p.phase + i * PI);
      j.cuisse.rotation.x = -s * 1.5 + m * o * .62;
      j.genou.rotation.x = s * 1.5 + m * Math.max(0, -Math.cos(p.phase + i * PI)) * .85;
    });
    p.buste.rotation.x = vers(p.buste.rotation.x, tape ? .13 : 0, dt);
    p.geste = vers(p.geste, parle ? 1 : 0, dt, 6);
    const leve = p.vote && pancartes[p.cle] ? 1 : 0;
    p.bras.forEach((b, i) => {
      const o = Math.sin(p.phase + (i + 1) * PI);
      let ep = -s * .72 + m * o * .55, co = -s * .85 - m * .3;
      if (tape) { ep += Math.sin(t * 13 + i * 2 + p.phase) * .035; co += Math.sin(t * 17 + i * 3 + p.phase) * .09; }
      if (e === 'absent' && s > .5) { ep = -.35; co = -1.75; }
      if (i === 1 && p.geste > .01) { ep = ep * (1 - p.geste) + p.geste * (-1.15 + (calme ? 0 : Math.sin(t * 5) * .22)); co = co * (1 - p.geste) + p.geste * (-.9 + (calme ? 0 : Math.sin(t * 5 + 1) * .3)); }
      if (i === 1 && leve) { ep = -2.85; co = -.12; }
      b.epaule.rotation.x = vers(b.epaule.rotation.x, ep, dt, m > .1 || tape ? 30 : 9);
      b.coude.rotation.x = vers(b.coude.rotation.x, co, dt, m > .1 || tape ? 30 : 9);
    });
    // Regard : vers l'orateur, sinon l'écran.
    let yaw = 0, pitch = tape ? .24 : .04;
    if (orateur && orateur !== p.cle && !tape && s > .9) {
      const c = orateur === 'decideur' ? V.set(0, 0, 0) : V.copy(surCercle(EQUIPES[orateur].angle, 3.78));
      yaw = Math.atan2(c.x - p.g.position.x, c.z - p.g.position.z) - p.cap;
      yaw = Math.max(-1.1, Math.min(1.1, Math.atan2(Math.sin(yaw), Math.cos(yaw))));
      if (p === chef) yaw = 0;
    } else if (tape && second) yaw = Math.sin(t * .5 + p.phase) > .75 ? .7 : 0;   // un coup d'œil au voisin
    p.tete.rotation.y = vers(p.tete.rotation.y, yaw, dt, 5);
    p.tete.rotation.x = vers(p.tete.rotation.x, pitch + (parle && !calme ? Math.sin(t * 6) * .05 : 0), dt, 6);
  }

  let avant = 0, boucle = 0, moyenne = 0, images = 0, lent = 0;
  function image_(ms) {
    boucle = 0;
    if (document.hidden) return;
    const dt = Math.min(.05, avant ? (ms - avant) / 1000 : .016), t = ms / 1000;
    if (avant && ms - avant < 200) { const reel = ms - avant; if (++images > 30) { lent = reel > 24 ? lent + 1 : Math.max(0, lent - 1); } }
    avant = ms;
    if (lent > 50 && densite > 1) { densite = Math.max(1, densite - .5); lent = 0; tailler(); }   // PC occupé : moins de pixels, même fluidité
    const debut = performance.now();
    if (presents) {
      let dehors = false;
      for (const p of gens) { bouger(p, dt, t); if (p.chemin.length > 1 && p.g.position.x < -5.4) dehors = true; }
      porte.rotation.y = vers(porte.rotation.y, dehors ? 1.75 : 0, dt, 5);
      if (api._assis && gens.every(p => !p.chemin.length && p.assis > .92)) finirEntree();
      if ((horlogeEcran += dt) > .11) {
        for (const cle of Object.keys(EQUIPES)) if (etats[cle] === 'travaille') dessiner(cle, calme ? 'repos' : 'travaille', horlogeEcran);
        horlogeEcran = 0;
      }
      for (const s of Object.values(pancartes)) s.scale.setScalar(vers(s.scale.x, .92, dt, calme ? 60 : 9));
    }
    const h = new Date();
    aiguilles[0].rotation.z = -(h.getHours() % 12 + h.getMinutes() / 60) / 12 * 2 * PI;
    aiguilles[1].rotation.z = -h.getMinutes() / 60 * 2 * PI;
    for (const k of ['d', 'x', 'y']) cam[k] = calme ? camCible[k] : vers(cam[k], camCible[k], dt, 1.9);
    placerCamera();
    rendu.render(scene, camera);
    moyenne = moyenne * .95 + (performance.now() - debut) * .05;
    image?.();
    besoin = false;
    if (presents || Math.abs(cam.d - camCible.d) > .002) relancer(); else avant = 0;
  }
  function relancer() { if (!boucle && !document.hidden) boucle = requestAnimationFrame(image_); }
  let recul = 21;
  function placerCamera() {
    const d = recul * cam.d, a = .36 + souris.x * .05, h = .6 + souris.y * .03;
    camera.position.set(cam.x + Math.sin(a) * Math.cos(h) * d, cam.y + Math.sin(h) * d, Math.cos(a) * Math.cos(h) * d);
    camera.lookAt(cam.x, cam.y, 0);
    camera.updateMatrixWorld();
  }
  function tailler() {
    const l = toile.clientWidth, h = toile.clientHeight;
    if (!l || !h) return;
    rendu.setPixelRatio(densite); rendu.setSize(l, h, false);
    const m = marge();                                              // place prise par le texte, à gauche
    camera.aspect = l / h;
    camera.setViewOffset(l, h, -m / 2, 0, l, h);
    recul = m ? Math.max(27, 39.5 / ((l - m) / h)) : 27 / Math.min(1, l / h);   // téléphone : on se rapproche de la table
    camera.updateProjectionMatrix(); besoin = true; relancer();
  }
  new ResizeObserver(tailler).observe(toile);
  document.addEventListener('visibilitychange', () => { avant = 0; relancer(); });
  if (!calme && matchMedia('(pointer: fine)').matches) addEventListener('pointermove', e => { if (presents) { souris.x = e.clientX / innerWidth * 2 - 1; souris.y = e.clientY / innerHeight * 2 - 1; } }, { passive: true });
  api.nettoyer();
  document.fonts.load(`800 90px ${POLICE}`).finally(() => { lettres(); api.pret?.(); besoin = true; relancer(); });
  tailler();
  return api;
}
