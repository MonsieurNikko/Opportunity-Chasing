// La salle en 3D. Elle ne décide de rien : app.js lui dit qui travaille, qui parle et qui vote.
import * as T from './vendor/three.module.js';

export const EQUIPES = {
  veille:    { nom: 'Radar', role: 'cherche les news', couleur: '#a86379', angle: 248 },
  controle:  { nom: 'Veto', role: 'traque les erreurs', couleur: '#a8432f', angle: 180 },
  quant:     { nom: 'Alpha', role: 'analyse les prix', couleur: '#3f7690', angle: 112 },
  prevision: { nom: 'Oracle', role: 'estime la suite', couleur: '#4d8763', angle: 48 },
  trading:   { nom: 'Vault', role: 'calcule la mise', couleur: '#69538f', angle: 312 },
};
const ENCRE = '#0c1f1a', BLANC = '#f3f7f5', SOLEIL = '#d8b15c', NOYER = '#4a2f1f', CUIR = '#7d4a2c';
const PEAUX = ['#f3c9a5', '#8d5a3b', '#e0a878', '#5e3a28', '#f6d7bd'];
const CHEVEUX = ['#2b1a14', '#111118', '#5a3520', '#8c6238', '#5b5650'];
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

  scene.add(new T.HemisphereLight('#fff4de', '#24403a', .85));
  const soleil = new T.DirectionalLight('#ffe9c4', 1.75);
  soleil.position.set(7, 13, 8);
  soleil.castShadow = true;
  soleil.shadow.mapSize.set(2048, 2048);
  Object.assign(soleil.shadow.camera, { left: -10, right: 10, top: 10, bottom: -10, near: 1, far: 34 });
  soleil.shadow.radius = 4;
  soleil.shadow.normalBias = 0.03;
  scene.add(soleil);
  // Quelques panneaux lumineux, vus seulement dans les reflets : le métal et le marbre brillent vraiment.
  const studio = new T.Scene(), pmrem = new T.PMREMGenerator(rendu);
  studio.background = new T.Color('#1c2a25');
  for (const [x, y, z, l, h, c, i] of [[0, 6, 0, 7, 7, '#fff3da', 5], [-6, 2, 3, 3, 6, '#ffe2b0', 4], [6, 3, 2, 2, 6, '#dfeaff', 3], [0, 1, 7, 8, 2, '#ffd9a0', 1.5]]) {
    const p = new T.Mesh(new T.PlaneGeometry(l, h), new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(i), side: T.DoubleSide }));
    p.position.set(x, y, z); p.lookAt(0, 0, 0); studio.add(p);
  }
  scene.environment = pmrem.fromScene(studio, .03).texture; scene.environmentIntensity = .55;
  pmrem.dispose();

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
  function parquet() {                                              // pointe de Hongrie, dessinée une fois puis répétée
    const { c, x, t } = affiche(512, 512), tons = ['#5a3925', '#64412b', '#523321', '#6b472f'];
    for (const cote of [0, 1]) for (let i = -5; i < 9; i++) {
      const y = i * 64, a = cote * 256, [g, d] = cote ? [0, 200] : [200, 0];
      x.fillStyle = tons[((i + 8) % 8 * 3 + cote * 2) % 4]; x.strokeStyle = '#2f1d13'; x.lineWidth = 2.5;
      x.beginPath(); x.moveTo(a, y + g); x.lineTo(a + 256, y + d); x.lineTo(a + 256, y + d + 64); x.lineTo(a, y + g + 64); x.closePath(); x.fill(); x.stroke();
    }
    t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(.5, .5);
    return t;
  }
  const plan = new T.Shape();                                       // droit contre le mur, arrondi devant
  plan.moveTo(-6, 5.8); plan.lineTo(6, 5.8); plan.lineTo(6, 0); plan.absarc(0, 0, 6, 0, -PI, true); plan.closePath();
  const sol = objet(new T.ExtrudeGeometry(plan, { depth: .22, bevelEnabled: false, curveSegments: 64 }), [new T.MeshStandardMaterial({ map: parquet(), roughness: .38 }), mat('#2e1c12')], 0, -.22, 0);
  sol.rotation.x = -PI / 2;
  objet(new T.CylinderGeometry(4.95, 4.95, .02, 72), '#17493a', 0, .01, 0);   // tapis vert billet, bordé de laiton
  objet(new T.TorusGeometry(4.62, .035, 8, 96), SOLEIL, 0, .02, 0, scene, false).rotation.x = PI / 2;
  objet(new T.TorusGeometry(4.42, .012, 6, 96), SOLEIL, 0, .02, 0, scene, false).rotation.x = PI / 2;
  const H = 4.6;
  const MARBRE = new T.MeshStandardMaterial({ map: marbre('#d8ccb4', '#a8977a'), roughness: .35 });
  objet(boite(12, H, .2), MARBRE, 0, H / 2, -5.7);
  objet(boite(12, 1.05, .07), NOYER, 0, .53, -5.57);                // soubassement en noyer
  for (let i = 0; i < 8; i++) objet(boite(1.22, .62, .03), '#5a3a27', -5.25 + i * 1.5, .56, -5.52);
  objet(boite(12, .05, .1), SOLEIL, 0, 1.08, -5.55);
  objet(boite(12.2, .22, .34), NOYER, 0, H + .02, -5.64);           // corniche
  objet(boite(12.2, .05, .38), SOLEIL, 0, H - .1, -5.62);
  function marbre(fond, veine) {
    const { c, x, t } = affiche(1024, 512);
    x.fillStyle = fond; x.fillRect(0, 0, 1024, 512); x.strokeStyle = veine; x.lineCap = 'round';
    for (let i = 0; i < 15; i++) {
      let px = (i * 173) % 1024, py = -20; x.globalAlpha = .12 + (i % 4) * .07; x.lineWidth = 1 + (i % 3) * 1.6; x.beginPath(); x.moveTo(px, py);
      while (py < 530) { px += 16 + 22 * Math.sin(i * 3 + py * .02); py += 17 + 9 * Math.cos(i + px * .01); x.lineTo(px, py); }
      x.stroke();
    }
    x.globalAlpha = 1; t.wrapS = t.wrapT = T.RepeatWrapping;
    return t;
  }
  // ---------- La richesse : du décor, jamais un résultat ----------
  const OR = new T.MeshStandardMaterial({ color: '#f0bd55', roughness: .27, metalness: .62, emissive: '#7a4a08', emissiveIntensity: .35 });
  const OR_FONCE = new T.MeshStandardMaterial({ color: '#d39a3c', roughness: .34, metalness: .6, emissive: '#5e3606', emissiveIntensity: .3 });
  const ACIER = new T.MeshStandardMaterial({ color: '#8f9a97', roughness: .3, metalness: .85 });
  const rond = (rayon, ep) => new T.CylinderGeometry(rayon, rayon, ep, 36);
  const PIECE = rond(.17, .055), TRANCHE = new T.TorusGeometry(.17, .012, 6, 28);
  // Colonnes, baie vitrée sur la ville, appliques, taureau en or.
  for (const x of [-5.8, -3.98, 2.62, 5.8]) {
    objet(boite(.34, H - 1.3, .16), '#e6dcc6', x, 1.1 + (H - 1.3) / 2, -5.52);
    objet(boite(.42, .1, .22), OR, x, H - .24, -5.5); objet(boite(.42, .1, .22), OR, x, 1.16, -5.5);
  }
  const ville = affiche(384, 768), v_ = ville.x, nuit = v_.createLinearGradient(0, 0, 0, 768);
  [[0, '#0b1a2e'], [.55, '#2a3f5c'], [.8, '#b0764a'], [1, '#e0a55e']].forEach(([k, c]) => nuit.addColorStop(k, c));
  v_.fillStyle = nuit; v_.fillRect(0, 0, 384, 768);
  for (const [plan2, ton] of [[0, '#22344b'], [1, '#101d2c']]) for (let i = 0; i < 9; i++) {
    const l = 38 + (i * 29 + plan2 * 17) % 34, h = 170 + (i * 97 + plan2 * 61) % 260 - plan2 * 40, x = i * 46 - 14 + plan2 * 18;
    v_.fillStyle = ton; v_.fillRect(x, 768 - h, l, h);
    v_.fillStyle = '#ffd58a';
    for (let a = 0; a * 13 + 10 < l - 6; a++) for (let b = 0; b * 17 + 16 < h; b++) if ((a * 7 + b * 5 + i * 3) % 4 === plan2) v_.fillRect(x + 6 + a * 13, 768 - h + 10 + b * 17, 6, 8);
  }
  objet(new T.PlaneGeometry(1.4, 2.95), new T.MeshBasicMaterial({ map: ville.t, toneMapped: false }), -4.89, 2.68, -5.56, scene, false);
  for (const x of [-5.6, -4.89, -4.18]) objet(boite(.05, 3, .08), OR_FONCE, x, 2.68, -5.52);
  for (const y of [1.2, 3.1, 4.17]) objet(boite(1.46, .05, .08), OR_FONCE, -4.89, y, -5.52);
  const LUEUR = new T.MeshBasicMaterial({ color: '#ffe3ab', toneMapped: false }), halo = affiche(256, 256), h_ = halo.x.createRadialGradient(128, 128, 8, 128, 128, 126);
  h_.addColorStop(0, 'rgba(255,214,140,.62)'); h_.addColorStop(1, 'rgba(255,214,140,0)'); halo.x.fillStyle = h_; halo.x.fillRect(0, 0, 256, 256);
  const HALO = new T.MeshBasicMaterial({ map: halo.t, transparent: true, depthWrite: false, toneMapped: false });
  for (const x of [-3.98, 2.62]) {
    objet(new T.CylinderGeometry(.1, .15, .42, 20), LUEUR, x, 3.15, -5.3, scene, false);
    for (const y of [2.92, 3.38]) objet(new T.CylinderGeometry(.16, .16, .04, 20), OR, x, y, -5.3);
    objet(new T.PlaneGeometry(1.9, 2.3), HALO, x, 3.15, -5.4, scene, false);
  }
  const taureau = groupe(scene, 5.2, 0, -2.75); taureau.rotation.y = -1.05;
  objet(boite(.95, .62, 1.5), MARBRE, 0, .31, 0, taureau); objet(boite(1.03, .06, 1.58), OR_FONCE, 0, .65, 0, taureau);
  const or = (forme, x, y, z, rx = 0, rz = 0, e = [1, 1, 1]) => { const o = objet(forme, OR, x, y, z, taureau); o.rotation.set(rx, 0, rz); o.scale.set(...e); return o; };
  or(new T.CapsuleGeometry(.25, .5, 8, 20), 0, 1.24, -.05, PI / 2); or(new T.SphereGeometry(.32, 22, 16), 0, 1.36, .27);          // corps, bosse
  or(new T.SphereGeometry(.16, 20, 14), 0, 1.2, .66, .6, 0, [.9, .9, 1.4]); or(new T.SphereGeometry(.09, 16, 12), 0, 1.07, .83);  // tête baissée, museau
  for (const c of [-1, 1]) {
    const arcCorne = new T.QuadraticBezierCurve3(new T.Vector3(c * .1, 1.3, .62), new T.Vector3(c * .42, 1.3, .66), new T.Vector3(c * .36, 1.62, .8));
    objet(new T.TubeGeometry(arcCorne, 12, .035, 8), MARBRE, 0, 0, 0, taureau); objet(new T.ConeGeometry(.035, .1, 8), MARBRE, c * .355, 1.66, .815, taureau);
    or(new T.CapsuleGeometry(.075, .32, 6, 12), c * .16, .92, .32, -.22); or(new T.CapsuleGeometry(.08, .32, 6, 12), c * .16, .92, -.4, .2);
  }
  or(new T.CapsuleGeometry(.028, .42, 4, 8), .04, 1.42, -.72, -.7);
  const pile = (x, z, n, parent = scene, y0 = 0) => {
    for (let i = 0; i < n; i++) {
      const dx = Math.sin(i * 2.1 + x) * .018, dz = Math.cos(i * 1.7 + z) * .018, y = y0 + .028 + i * .06;
      objet(PIECE, i % 2 ? OR_FONCE : OR, x + dx, y, z + dz, parent);
    }
  };
  // Lingots en pyramide
  const profilLingot = new T.Shape([[-.2, 0], [.2, 0], [.14, .17], [-.14, .17]].map(p => new T.Vector2(...p)));
  const LINGOT = new T.ExtrudeGeometry(profilLingot, { depth: .72, bevelEnabled: true, bevelSize: .015, bevelThickness: .015, bevelSegments: 2 });
  const tas = groupe(scene, 3.3, 0, -4.95);
  tas.rotation.y = -.12;
  [[0, [-.66, -.22, .22, .66]], [1, [-.44, 0, .44]], [2, [-.22, .22]], [3, [0]]].forEach(([etage, xs]) => xs.forEach(x => objet(LINGOT, (etage + Math.round(x * 5)) % 2 ? OR : OR_FONCE, x, .02 + etage * .2, 0, tas)));
  // Coffre-fort ouvert dans le mur
  const coffre = groupe(scene, 4.22, 2.75, -5.54);
  const face = (forme, m, z, x = 0, y = 0) => { const o = objet(forme, m, x, y, z, coffre); o.rotation.x = PI / 2; return o; };
  face(rond(1.12, .12), ENCRE, 0); face(rond(1, .2), ACIER, .06); face(rond(.78, .1), '#3a4a45', .16); face(rond(.62, .1), ACIER, .2);
  for (let i = 0; i < 12; i++) { const a = i / 12 * 2 * PI; face(rond(.055, .1), OR, .18, Math.cos(a) * .89, Math.sin(a) * .89); }
  const volant = groupe(coffre, 0, 0, .34);
  objet(new T.TorusGeometry(.36, .05, 10, 40), OR, 0, 0, 0, volant);
  for (let i = 0; i < 3; i++) objet(boite(.07, .84, .06), OR, 0, 0, 0, volant).rotation.z = i * PI / 3;
  objet(new T.SphereGeometry(.12, 16, 12), OR, 0, 0, .03, volant);
  // Arbre à pièces
  const arbre = (x, z, e) => {
    const g = groupe(scene, x, 0, z); g.scale.setScalar(e);
    objet(new T.CylinderGeometry(.34, .26, .5, 24), BLANC, 0, .25, 0, g);
    objet(new T.CylinderGeometry(.05, .075, 1, 10), '#3c2417', 0, .9, 0, g);
    for (const [bx, by, bz, br] of [[0, 1.75, 0, .5], [-.36, 1.45, .08, .36], [.36, 1.5, .06, .38]]) objet(new T.SphereGeometry(br, 22, 16), '#2b6b4c', bx, by, bz, g);
    for (let i = 0; i < 13; i++) {
      const a = i * 2.4, h = 1.25 + (i % 6) * .19, l = .74 - Math.abs(h - 1.62) * .42;
      const p = objet(rond(.115, .035), OR, Math.sin(a) * l, h, Math.abs(Math.cos(a)) * l * .75 + .12, g);
      p.rotation.set(PI / 2, 0, -a * .2); 
    }
  };
  arbre(-5.2, -4.75, .95);
  for (const [x, z, n] of [[4.45, -4.9, 9], [4.85, -4.7, 6], [4.5, -4.45, 3], [5.3, -5.0, 12], [2.1, -4.95, 4], [-4.25, -4.75, 5], [-4.0, -4.45, 2]]) pile(x, z, n);
  // ---------- La télé : elle montre le vrai prix, jamais une courbe inventée ----------
  const TX = -.68, TY = 2.72;
  objet(boite(6.02, 2.66, .1), OR_FONCE, TX, TY, -5.52); objet(boite(5.94, 2.58, .16), '#0a0f0e', TX, TY, -5.5);
  objet(boite(4.6, .1, .2), '#0a0f0e', TX, TY - 1.45, -5.5); objet(boite(4.4, .02, .02), LUEUR, TX, TY - 1.45, -5.39, scene, false);
  const mural = affiche(1536, 660);
  objet(new T.PlaneGeometry(5.8, 2.44), new T.MeshBasicMaterial({ map: mural.t, toneMapped: false }), TX, TY, -5.415, scene, false);
  const POLICE = '"Bricolage Grotesque", sans-serif';
  let tele = {}, trace = 1;
  function ecrireMur(options) {
    const memeCourbe = options.courbe && options.courbe === tele.courbe;
    tele = options; trace = options.courbe?.length > 1 && !calme && !memeCourbe ? 0 : 1;
    dessinerTele(); besoin = true; relancer();
  }
  function dessinerTele() {
    const { haut = '', gros = '', bas = '', droite = '', sousDroite = '', fond = '#0b211b', encre = BLANC, courbe, lignes = [], bornes = [], montee } = tele, { x, c, t } = mural;
    x.fillStyle = fond; x.fillRect(0, 0, c.width, c.height);
    x.fillStyle = encre; x.textBaseline = 'middle'; x.textAlign = 'left';
    const ligne = (texte, taille, X, y, poids, large, cote = 'left') => {
      do x.font = `${poids} ${taille}px ${POLICE}`; while (x.measureText(texte).width > large && (taille -= 4) > 26);
      x.textAlign = cote; x.fillText(texte, X, y, large); x.textAlign = 'left';
    };
    if (!(courbe?.length > 1)) {
      if (haut) ligne(haut, 66, 70, 120, 500, 1390);
      if (gros) ligne(gros, 230, 70, 335, 800, 1390);
      if (bas) ligne(bas, 66, 70, 550, 500, 1390);
    } else {
      ligne(gros, 104, 64, 92, 800, 860); ligne(haut, 46, 64, 176, 500, 860);
      ligne(droite, 92, 1472, 92, 700, 520, 'right');
      x.fillStyle = montee ? '#8fd3a6' : '#e39a80'; ligne(sousDroite, 46, 1472, 176, 600, 600, 'right');
      const G = 64, D = 1290, HAUT = 262, BAS = 590, valeurs = [...courbe, ...lignes.map(l => l.v)];
      const min = Math.min(...valeurs), max = Math.max(...valeurs), X = i => G + i / (courbe.length - 1) * (D - G), Y = v => BAS - (v - min) / (max - min || 1) * (BAS - HAUT);
      x.strokeStyle = '#ffffff1f'; x.lineWidth = 2;
      for (let i = 0; i < 5; i++) { const y = HAUT + i * (BAS - HAUT) / 4; x.beginPath(); x.moveTo(G, y); x.lineTo(D, y); x.stroke(); }
      const n = Math.max(1, trace * (courbe.length - 1)), entier = Math.floor(n), pts = courbe.slice(0, entier + 1).map((v, i) => [X(i), Y(v)]);
      if (entier < courbe.length - 1) pts.push([X(n), Y(courbe[entier] + (courbe[entier + 1] - courbe[entier]) * (n - entier))]);
      x.strokeStyle = SOLEIL; x.lineWidth = 9; x.lineJoin = x.lineCap = 'round'; x.beginPath(); pts.forEach(p => x.lineTo(...p)); x.stroke();
      x.fillStyle = BLANC; x.beginPath(); x.arc(...pts.at(-1), 14, 0, 7); x.fill();
      if (lignes.length) for (const l of lignes) {
        x.strokeStyle = x.fillStyle = l.couleur; x.lineWidth = 5; x.setLineDash([18, 14]); x.beginPath(); x.moveTo(G, Y(l.v)); x.lineTo(D, Y(l.v)); x.stroke(); x.setLineDash([]);
        ligne(l.texte, 42, 1310, Y(l.v) - 24, 700, 215); ligne(l.prix, 42, 1310, Y(l.v) + 24, 700, 215);
      } else { x.fillStyle = '#bccabf'; ligne(bornes[0] ?? '', 40, 1310, HAUT, 500, 215); ligne(bornes[1] ?? '', 40, 1310, BAS, 500, 215); }
    }
    t.needsUpdate = true;
  }

  // ---------- Table ronde ouverte devant : le décideur passe par là ----------
  const OUVERTURE = 22 * RAD, INT = 1.95, EXT = 3.35;
  const plateau = marbre('#e4dac5', '#8f8063'); plateau.repeat.set(5, 1);
  const profil = [[INT, .74], [EXT - .05, .74], [EXT, .78], [EXT, .84], [EXT - .05, .88], [INT + .05, .88], [INT, .84], [INT, .74]].map(p => new T.Vector2(...p));
  objet(new T.LatheGeometry(profil, 96, OUVERTURE / 2, 2 * PI - OUVERTURE), new T.MeshStandardMaterial({ map: plateau, color: '#d9d0bd', roughness: .2, side: T.DoubleSide }));
  for (const s of [-1, 1]) {
    const b = objet(boite(.05, .14, EXT - INT), BLANC, 0, .81, 0);
    b.position.copy(surCercle(s * 11, (INT + EXT) / 2)).setY(.81);
    b.rotation.y = s * 11 * RAD;
  }
  for (const a of [28, 80, 146, 214, 280, 332]) {
    const p = surCercle(a, 2.65);
    objet(new T.CylinderGeometry(.09, .15, .74, 16), ENCRE, p.x, .37, p.z);
  }
  objet(new T.CylinderGeometry(1.42, 1.46, .12, 64), OR_FONCE, 0, .06, 0);
  objet(new T.CylinderGeometry(1.3, 1.3, .02, 64), OR, 0, .13, 0);
  const euro = affiche(512, 512), e_ = euro.x;                      // le € frappé sur la pièce
  e_.strokeStyle = '#7a5218'; e_.lineWidth = 12; e_.beginPath(); e_.arc(256, 256, 226, 0, 7); e_.stroke();
  e_.lineWidth = 46; e_.beginPath(); e_.arc(286, 256, 128, .75, 2 * PI - .75); e_.stroke();
  e_.lineWidth = 30; for (const y of [226, 288]) { e_.beginPath(); e_.moveTo(104, y); e_.lineTo(300, y); e_.stroke(); }
  const frappe = objet(new T.PlaneGeometry(2.5, 2.5), new T.MeshBasicMaterial({ map: euro.t, transparent: true, toneMapped: false }), 0, .145, 0, scene, false);
  frappe.rotation.x = -PI / 2;
  for (const [r_, y] of [[EXT, .81], [INT, .81]]) objet(new T.TorusGeometry(r_, .03, 8, 110, 2 * PI - OUVERTURE), OR, 0, y, 0, scene, false).rotation.set(PI / 2, 0, PI / 2 + OUVERTURE / 2);

  // ---------- Écrans d'ordinateur : chaque métier a le sien ----------
  const dessins = {
    quant(x, t) {                                                   // bougies
      for (let i = 0; i < 12; i++) {
        const h = 26 + 22 * Math.sin(i * 1.7 + t), y = 80 + 26 * Math.sin(i * .6 + t * .7);
        x.fillStyle = Math.sin(i * 1.7 + t) > 0 ? '#8fd3a6' : '#d98a72';
        x.fillRect(14 + i * 19, y - h / 2, 11, h); x.fillRect(18 + i * 19, y - h / 2 - 9, 3, h + 18);
      }
    },
    veille(x, t) {                                                  // articles qui défilent
      for (let i = -1; i < 5; i++) {
        const y = i * 42 - (t * 26) % 42 + 20;
        x.fillStyle = '#e3c3cb'; x.fillRect(14, y, 34, 28);
        x.fillStyle = BLANC; x.fillRect(58, y, 150 - (i + 1) % 3 * 22, 9); x.fillRect(58, y + 16, 110 + (i + 1) % 2 * 40, 7);
      }
    },
    trading(x, t) {                                                 // balance mise / perte
      const h = 60 + 28 * Math.sin(t * 1.3);
      x.fillStyle = SOLEIL; x.fillRect(46, 140 - h, 60, h);
      x.fillStyle = '#d98a72'; x.fillRect(136, 140 - h * .9, 60, h * .9);
      x.fillStyle = BLANC; x.fillRect(24, 142, 194, 5);
    },
    prevision(x, t) {                                               // éventail de trajectoires
      x.lineWidth = 4;
      for (let k = -3; k <= 3; k++) {
        x.strokeStyle = k ? '#a8cfb5' : BLANC; x.beginPath(); x.moveTo(14, 84);
        for (let i = 1; i < 12; i++) x.lineTo(14 + i * 19, 84 + k * i * 1.9 + 7 * Math.sin(i + t * 2 + k));
        x.stroke();
      }
    },
    controle(x, t) {                                                // liste vérifiée
      const fait = Math.floor(t * 1.2) % 5;
      for (let i = 0; i < 4; i++) {
        x.fillStyle = i < fait ? '#d98a72' : '#ffffff55'; x.fillRect(18, 16 + i * 34, 22, 22);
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
    o.x.fillStyle = mode === 'panne' ? '#7d2a1e' : mode === 'eteint' ? '#0a1613' : '#0f2a23';
    o.x.fillRect(0, 0, 240, 156);
    if (mode === 'travaille') dessins[cle](o.x, o.t += dt);
    else if (mode === 'repos') { o.x.globalAlpha = .45; dessins[cle](o.x, o.t); o.x.globalAlpha = 1; }
    o.logo.emissiveIntensity = mode === 'travaille' ? .9 : 0;
    o.matiere.map.needsUpdate = true;
  }

  function chaise(pos, cap, couleur = CUIR) {
    const g = groupe(scene, pos.x, pos.y, pos.z);
    g.rotation.y = cap;
    objet(boite(.62, .09, .58), couleur, 0, .47, 0, g);
    objet(boite(.6, .66, .08), couleur, 0, .92, -.31, g);
    objet(new T.CylinderGeometry(.045, .045, .4, 10), OR_FONCE, 0, .25, 0, g);
    objet(new T.CylinderGeometry(.27, .3, .05, 20), OR_FONCE, 0, .05, 0, g);
    return g;
  }

  // ---------- Personnages ----------
  const capsule = (r, l) => new T.CapsuleGeometry(r, l, 5, 14);
  const F = { cuisse: capsule(.1, .2), tibia: capsule(.085, .2), bras: capsule(.075, .17), torse: capsule(.235, .3), tete: new T.SphereGeometry(.27, 28, 22),
    calotte: new T.SphereGeometry(.292, 28, 16, 0, 2 * PI, 0, 1.75), oeil: new T.SphereGeometry(.034, 10, 8), main: new T.SphereGeometry(.082, 12, 10), pied: boite(.17, .1, .3), chignon: new T.SphereGeometry(.14, 14, 12), col: new T.ConeGeometry(.13, .32, 3) };
  function personnage(i, pull, chef) {
    const g = groupe(), corps = groupe(g, 0, .68, 0), peau = PEAUX[i % 5], poil = CHEVEUX[(i * 2 + 1) % 5], pantalon = chef ? ENCRE : ['#23302d', '#34322f'][i % 2];
    const membre = (parent, x, y, z, forme, c, l) => { const p = groupe(parent, x, y, z); objet(forme, c, 0, -l / 2, 0, p); return p; };
    const jambes = [-1, 1].map(s => {
      const cuisse = membre(corps, s * .125, 0, 0, F.cuisse, pantalon, .32), genou = membre(cuisse, 0, -.32, 0, F.tibia, pantalon, .3);
      objet(F.pied, '#2a1a12', 0, -.31, .06, genou);
      return { cuisse, genou };
    });
    const buste = groupe(corps);
    objet(F.torse, pull, 0, .32, 0, buste);
    const col = objet(F.col, BLANC, 0, .47, .165, buste, false); col.rotation.set(-.16, 0, PI); col.scale.set(1, 1, .5);
    const cravate = objet(boite(.055, .27, .02), chef ? SOLEIL : ENCRE, 0, .4, .246, buste, false); cravate.rotation.x = -.1;
    const bras = [-1, 1].map(s => {
      const epaule = membre(buste, s * .285, .54, 0, F.bras, pull, .24), coude = membre(epaule, 0, -.26, 0, F.bras, pull, .22);
      epaule.rotation.z = s * .12;
      objet(F.main, peau, 0, -.29, 0, coude);
      return { epaule, coude };
    });
    objet(new T.CylinderGeometry(.075, .085, .16, 14), peau, 0, .68, 0, buste);
    const tete = groupe(buste, 0, .91, 0); tete.scale.setScalar(.8);
    objet(F.tete, peau, 0, 0, 0, tete);
    const h = objet(F.calotte, poil, 0, .015, -.02, tete);
    h.rotation.x = -.42;
    if (i % 3 === 1) objet(F.chignon, poil, 0, .27, -.16, tete);
    if (i % 3 === 2) { const l = objet(F.chignon, poil, 0, -.12, -.2, tete); l.scale.set(1.7, 2, .9); }
    const yeux = [-1, 1].map(s => objet(F.oeil, ENCRE, s * .095, .01, .252, tete, false));
    const bouche = objet(F.oeil, '#6d2b25', 0, -.105, .243, tete, false); bouche.scale.set(1.5, .28, .5);
    g.visible = false;
    return { g, corps, buste, tete, yeux, bouche, jambes, bras, phase: i * 1.3, chemin: [], attente: 0, assis: 0, cap: 0, capAssis: 0, vitesse: 0, regard: 0, geste: 0 };
  }

  const VERRE = new T.MeshStandardMaterial({ color: '#1f7a56', roughness: .15, emissive: '#0f5a3c', emissiveIntensity: .7, side: T.DoubleSide });
  const gens = [], parEquipe = {};
  let n = 0;
  for (const [cle, e] of Object.entries(EQUIPES)) {
    parEquipe[cle] = [];
    const lampe = groupe(scene, ...surCercle(e.angle, 3.02).setY(.88).toArray()); lampe.rotation.y = e.angle * RAD;   // lampe de banquier, une par équipe
    objet(new T.CylinderGeometry(.1, .12, .03, 20), OR, 0, .015, 0, lampe); objet(new T.CylinderGeometry(.016, .016, .34, 8), OR, 0, .19, 0, lampe);
    const abat = objet(new T.CylinderGeometry(.085, .085, .36, 18, 1, false, PI / 2, PI), VERRE, 0, .33, 0, lampe); abat.rotation.set(0, 0, PI / 2);
    objet(new T.CylinderGeometry(.025, .025, .3, 10), LUEUR, 0, .335, 0, lampe, false).rotation.z = PI / 2;
    for (const d of [-13, 13]) {
      const a = e.angle + d, place = surCercle(a, 3.78), p = personnage(n++, e.couleur);
      Object.assign(p, { cle, angle: a, place, capAssis: (a + 180) * RAD });
      chaise(place, p.capAssis);
      const o = groupe(scene, ...surCercle(a, 2.98).setY(.88).toArray());
      o.rotation.y = a * RAD;
      objet(boite(.56, .03, .38), '#aab3ae', 0, .015, 0, o);
      objet(boite(.48, .01, .2), '#3b4642', 0, .034, .04, o, false);
      const couvercle = groupe(o, 0, .03, -.19);
      couvercle.rotation.x = -.28;
      objet(boite(.56, .38, .025), '#aab3ae', 0, .19, 0, couvercle);
      objet(new T.PlaneGeometry(.51, .33), ordis[cle].matiere, 0, .19, .014, couvercle, false);
      const rond = objet(new T.CircleGeometry(.055, 20), ordis[cle].logo, 0, .19, -.014, couvercle, false);
      rond.rotation.y = PI;
      if (d < 0) { const t = surCercle(a - 6.5, 2.75); objet(new T.CylinderGeometry(.07, .06, .14, 16), e.couleur, t.x, .95, t.z); }
      gens.push(p); parEquipe[cle].push(p);
    }
  }
  const chef = personnage(3, '#1b2a3a', true);
  Object.assign(chef, { cle: 'decideur', angle: 0, place: new T.Vector3(0, .1, 0), capAssis: 0 });
  const siege = chaise(chef.place, 0, SOLEIL);
  gens.push(chef); parEquipe.decideur = [chef];

  // Pancartes de vote.
  const pancartes = {};
  const textures = Object.fromEntries([['oui', '#2f7a54'], ['non', '#9c3b2a']].map(([v, c]) => {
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
  const etats = {}; let presents = false, orateur = null, cible = null, finEntree = null, verdictVu = false, montrer = false, besoin = true, horlogeEcran = 0;
  const LARGE = { d: 1, x: 0, y: 1.25, z: 0, h: .52, a: .2 }, camCible = { ...LARGE }, cam = { ...LARGE }, souris = { x: 0, y: 0 };
  function chemin(p) {
    const depart = Math.atan2(-4.3, 2.55) / RAD, R = 5;
    const but = p === chef ? 0 : p.angle;
    let ecart = ((but - depart + 540) % 360) - 180;
    const pts = [new T.Vector3(-5.3, 0, 2.3)];
    const pas = Math.max(2, Math.ceil(Math.abs(ecart) / 8));
    for (let i = 0; i <= pas; i++) pts.push(surCercle(depart + ecart * i / pas, R));
    if (p !== chef) pts.push(surCercle(p.angle, 4.35));
    pts.push(p.place.clone());
    return pts;
  }
  function asseoir(p) { p.g.visible = true; p.g.scale.setScalar(1); p.g.position.copy(p.place); p.cap = p.capAssis; p.assis = 1; p.chemin = []; p.attente = 0; }

  const api = {
    /** Les équipes entrent et s'assoient. La promesse est tenue quand tout le monde est assis. */
    entrer(instantane = false) {
      if (instantane) { presents = true; gens.forEach(asseoir); finirEntree(); relancer(); return Promise.resolve(); }
      if (presents) return finEntree ?? Promise.resolve();
      presents = true;
      if (calme) { gens.forEach(asseoir); relancer(); return Promise.resolve(); }
      const ordre = [chef, ...['prevision', 'quant', 'controle', 'veille', 'trading'].flatMap(c => parEquipe[c])];
      ordre.forEach((p, i) => { p.chemin = chemin(p); p.g.position.copy(p.chemin.shift()); p.attente = .25 + i * .42; p.assis = 0; p.cap = PI / 2; p.g.visible = true; p.g.scale.setScalar(.001); });
      finEntree = new Promise(r => { api._assis = r; });
      relancer();
      return finEntree;
    },
    /** Prépare la réunion suivante : la vue recule, le Boss retourne s'asseoir, les équipes restent à leur poste. */
    nettoyer() {
      for (const cle of Object.keys(EQUIPES)) { etats[cle] = 'eteint'; dessiner(cle, 'eteint'); }
      for (const v of Object.values(pancartes)) { scene.remove(v); v.material.dispose(); }
      for (const k of Object.keys(pancartes)) delete pancartes[k];
      etats.decideur = 'eteint'; orateur = cible = null; tendreFil(); verdictVu = false; Object.assign(camCible, LARGE); montrer = false;
      if (chef.devant) {
        chef.devant = false; chef.arrive?.(); chef.arrive = null;
        if (calme) asseoir(chef); else { chef.chemin = [...(chef.g.position.z > 1.75 ? [new T.Vector3(0, 0, 1.75)] : []), new T.Vector3(0, .1, 1.25), chef.place.clone()]; chef.attente = 0; }
      }
      relancer();
    },
    etat(cle, e) { etats[cle] = e; if (EQUIPES[cle]) dessiner(cle, e === 'absent' ? 'eteint' : e); relancer(); },
    parler(cle, a = null) { orateur = cle; cible = a; tendreFil(); relancer(); },
    voter(cle, vote, instantane = false) {
      const p = parEquipe[cle]?.[0];
      if (!p) return;
      if (pancartes[cle]) { scene.remove(pancartes[cle]); pancartes[cle].material.dispose(); }
      const s = new T.Sprite(new T.SpriteMaterial({ map: textures[vote].t, depthTest: false, toneMapped: false }));
      s.position.copy(p.place).setY(2.5); s.renderOrder = 5; s.scale.setScalar(instantane ? .92 : .01);
      pancartes[cle] = s; p.vote = true; scene.add(s); relancer();
    },
    verdict(instantane = false) {
      verdictVu = true; orateur = 'decideur'; cible = null; tendreFil(); camCible.d = marge() ? .97 : .9; camCible.y = 1.4;
      if (instantane) { chef.assis = 0; Object.assign(cam, camCible); }
      relancer();
    },
    /** Le Boss quitte la table et vient parler devant nous. La promesse est tenue quand il est arrivé. */
    avancer() {
      if (!presents) return Promise.resolve();
      const but = new T.Vector3(0, 0, 4.35);
      chef.devant = true; orateur = null;
      for (const v of Object.values(pancartes)) v.visible = false;
      cadrerBoss();
      if (calme) { chef.g.position.copy(but); chef.assis = 0; relancer(); return Promise.resolve(); }
      chef.chemin = [new T.Vector3(0, .1, 1.25), new T.Vector3(0, 0, 1.75), but]; chef.attente = .45;
      relancer();
      return new Promise(r => { chef.arrive = r; });
    },
    /** Il montre la télé derrière lui, ou il nous regarde. */
    montrer(oui) { montrer = oui; relancer(); },
    mur: ecrireMur,
    /** L'image de la télé, courbe entière, pour la montrer aussi en grand à côté du Boss. */
    ecran() { trace = 1; dessinerTele(); besoin = true; relancer(); return mural.c; },
    /** Position à l'écran d'une équipe, au-dessus des têtes. */
    point(cle, hauteur = 2.2) {
      // Après le vote, le nom descend sur la table pour laisser voir la pancarte.
      const v = cle === 'decideur' ? chef.g.position.clone().setY(hauteur + .1) : pancartes[cle] && hauteur < 2.25 ? surCercle(EQUIPES[cle].angle, 2.6).setY(.55) : surCercle(EQUIPES[cle].angle, 3.78).setY(hauteur);
      v.project(camera);
      return { x: (v.x + 1) / 2 * toile.clientWidth, y: (1 - v.y) / 2 * toile.clientHeight };
    },
    mesurer: () => ({ images: rendu.info.render.frame, ...rendu.info.memory, appels: rendu.info.render.calls, triangles: rendu.info.render.triangles, msParImage: +moyenne.toFixed(2), densite }),
    renduUnique: () => { besoin = true; relancer(); },
  };

  function cadrerBoss() {
    const etroit = !marge();
    Object.assign(camCible, { d: etroit ? .27 : .235, x: etroit ? 0 : 1.12, y: etroit ? 1.2 : 1.32, z: 4.35, h: .07, a: .05 });
  }
  function finirEntree() { api._assis?.(); api._assis = null; finEntree = null; }

  // ---------- Fil entre deux équipes : des perles vont de celui qui parle à celui qui écoute ----------
  const perles = Array.from({ length: 11 }, () => objet(new T.SphereGeometry(.075, 12, 10), new T.MeshBasicMaterial({ color: BLANC, toneMapped: false }), 0, 0, 0, scene, false));
  let arc = null;
  const place = cle => cle === 'decideur' ? new T.Vector3(0, 1.75, 0) : surCercle(EQUIPES[cle].angle, 3.5).setY(1.5);
  function tendreFil() {
    arc = null;
    if (orateur && cible && orateur !== cible) {
      const a = place(orateur), b = place(cible), m = a.clone().add(b).multiplyScalar(.5); m.y = 2.5;
      arc = new T.QuadraticBezierCurve3(a, m, b);
      perles.forEach(p => p.material.color.set(orateur === 'decideur' ? SOLEIL : EQUIPES[orateur].couleur));
    }
    perles.forEach(p => { p.visible = !!arc; });
  }
  function animerFil(t) {
    if (arc) perles.forEach((p, i) => { const k = (i / perles.length + (calme ? 0 : t * .28)) % 1; arc.getPoint(k, p.position); p.scale.setScalar(.5 + Math.sin(k * PI) * .9); });
  }

  // ---------- Animation ----------
  const V = new T.Vector3();
  const ecartVers = (p, c, cap) => { const y = Math.atan2(c.x - p.g.position.x, c.z - p.g.position.z) - cap; return Math.atan2(Math.sin(y), Math.cos(y)); };
  function bouger(p, dt, t) {
    const e = etats[p.cle] ?? 'eteint', second = parEquipe[p.cle][1] === p;
    let marche = 0;
    if (p.chemin.length) {
      p.assis = vers(p.assis, 0, dt, 9);
      if ((p.attente -= dt) <= 0) {
        p.g.scale.setScalar(vers(p.g.scale.x, 1, dt, 9));
        let reste = 2.9 * dt;
        while (reste > 0 && p.chemin.length) {
          V.subVectors(p.chemin[0], p.g.position);
          const d = V.length();
          if (d <= reste) { p.g.position.copy(p.chemin.shift()); reste -= d; } else { p.g.position.addScaledVector(V, reste / d); p.cap = tourner(p.cap, Math.atan2(V.x, V.z), dt, 11); reste = 0; }
        }
        marche = 1; p.phase += dt * 9.5;
        if (!p.chemin.length && p.arrive) { p.arrive(); p.arrive = null; }
      }
    } else if (p.g.visible) {
      let but = p.capAssis;                                          // celui qui parle tourne aussi les épaules
      if (cible && orateur === p.cle && p !== chef && p.assis > .9) { const c = place(cible); but += Math.max(-.6, Math.min(.6, ecartVers(p, c, p.capAssis))) ; }
      p.cap = tourner(p.cap, but, dt, 8);
      if (Math.abs(Math.sin((p.cap - p.capAssis) / 2)) < .2 || p.assis > .05) p.assis = vers(p.assis, p === chef && verdictVu ? 0 : 1, dt, 6);
    }
    p.vitesse = vers(p.vitesse, marche, dt, 10);
    const s = p.assis, m = p.vitesse, parle = orateur === p.cle && !second, tape = !calme && s > .9 && e === 'travaille';
    if (p === chef && !p.chemin.length) {                            // le décideur se tourne vers celui qui parle
      const cible = orateur && EQUIPES[orateur] ? EQUIPES[orateur].angle * RAD : 0;
      p.capAssis = tourner(p.capAssis, cible, dt, 3.5); siege.rotation.y = p.capAssis;
    }
    if (p === chef && !p.devant && !p.chemin.length && p.g.visible) p.g.position.set(p.place.x + Math.sin(p.cap) * .55 * (1 - p.assis), p.place.y, p.place.z + Math.cos(p.cap) * .55 * (1 - p.assis));  // debout, il quitte la chaise
    p.g.rotation.y = p.cap;
    p.corps.position.y = .68 - s * .06 + m * Math.abs(Math.sin(p.phase)) * .045 + (calme ? 0 : Math.sin(t * 1.6 + p.phase) * .006);
    p.jambes.forEach((j, i) => {
      const o = Math.sin(p.phase + i * PI);
      j.cuisse.rotation.x = -s * 1.5 + m * o * .62;
      j.genou.rotation.x = s * 1.5 + m * Math.max(0, -Math.cos(p.phase + i * PI)) * .85;
    });
    p.buste.rotation.x = vers(p.buste.rotation.x, tape ? .13 : 0, dt);
    p.geste = vers(p.geste, parle ? 1 : 0, dt, 6);
    const m0 = p.vitesse > .2, leve = p.vote && pancartes[p.cle]?.visible ? 1 : 0;
    p.bras.forEach((b, i) => {
      const o = Math.sin(p.phase + (i + 1) * PI);
      let ep = -s * .72 + m * o * .55, co = -s * .85 - m * .3;
      if (tape) { ep += Math.sin(t * 13 + i * 2 + p.phase) * .035; co += Math.sin(t * 17 + i * 3 + p.phase) * .09; }
      if (e === 'absent' && s > .5) { ep = -.35; co = -1.75; }
      if (i === 1 && p.geste > .01) { ep = ep * (1 - p.geste) + p.geste * (-1.15 + (calme ? 0 : Math.sin(t * 5) * .22)); co = co * (1 - p.geste) + p.geste * (-.9 + (calme ? 0 : Math.sin(t * 5 + 1) * .3)); }
      if (p.devant && !m0 && parle && !calme) {                      // devant nous, il parle avec les deux mains
        const k = Math.sin(t * 2.3 + i * 2.1) * .5 + Math.sin(t * 3.7 + i) * .5;
        ep = -.5 - .28 * k; co = -1.25 - .35 * Math.sin(t * 3.1 + i * 1.4);
      }
      const ouvre = p.devant && montrer && i === 0 ? 1 : 0;           // un bras tendu vers la télé
      if (ouvre) { ep = -.55; co = -.15; }
      b.epaule.rotation.z = vers(b.epaule.rotation.z, (i ? .12 : -.12) - ouvre * 1.75, dt, 6);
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
    } else if (orateur === p.cle && cible && p !== chef) yaw = Math.max(-1, Math.min(1, ecartVers(p, place(cible), p.cap)));
    else if (tape && second) yaw = Math.sin(t * .5 + p.phase) > .75 ? .7 : 0;   // un coup d'œil au voisin
    if (p.devant) yaw = montrer && !calme && Math.sin(t * .9) > .55 ? -.75 : .06 + (parle && !calme ? Math.sin(t * 1.3) * .12 : 0);
    if (!calme) {
      const ferme = (t * .31 + p.phase) % 1 < .03;
      p.yeux.forEach(o => o.scale.setY(ferme ? .12 : 1));
      p.bouche.scale.y = parle ? .3 + Math.abs(Math.sin(t * 11) * Math.sin(t * 4.3 + 1)) * 1.25 : .28;
      if (p.devant) p.buste.rotation.z = parle ? Math.sin(t * 1.7) * .035 : 0;
    }
    p.tete.rotation.y = vers(p.tete.rotation.y, yaw, dt, 5);
    p.tete.rotation.x = vers(p.tete.rotation.x, pitch + (parle && !calme ? Math.sin(t * 6) * .05 : 0), dt, 6);
  }

  let eveil = 0, tacTele = 0, avant = 0, boucle = 0, moyenne = 0, images = 0, lent = 0;
  function image_(ms) {
    boucle = 0;
    if (document.hidden) return;
    const dt = Math.min(.05, avant ? (ms - avant) / 1000 : .016), t = ms / 1000;
    if (avant && ms - avant < 200) { const reel = ms - avant; if (++images > 30) { lent = reel > 24 ? lent + 1 : Math.max(0, lent - 1); } }
    avant = ms;
    if (lent > 50 && densite > 1) { densite = Math.max(1, densite - .5); lent = 0; tailler(); }   // PC occupé : moins de pixels, même fluidité
    const debut = performance.now();
    if (presents) {
      for (const p of gens) bouger(p, dt, t);
      animerFil(t);
      if (api._assis && gens.every(p => !p.chemin.length && p.assis > .92)) finirEntree();
      if ((horlogeEcran += dt) > .11) {
        for (const cle of Object.keys(EQUIPES)) if (etats[cle] === 'travaille') dessiner(cle, calme ? 'repos' : 'travaille', horlogeEcran);
        horlogeEcran = 0;
      }
      for (const s of Object.values(pancartes)) s.scale.setScalar(vers(s.scale.x, .92, dt, calme ? 60 : 9));
    }
    if (presents && !calme) volant.rotation.z = Math.sin(t * .35) * .9;
    for (const k in cam) cam[k] = calme ? camCible[k] : vers(cam[k], camCible[k], dt, 1.9);
    if (trace < 1 && (tacTele += dt) > .04) { trace = Math.min(1, trace + tacTele / 1.8); tacTele = 0; dessinerTele(); }
    placerCamera();
    rendu.render(scene, camera);
    moyenne = moyenne * .95 + (performance.now() - debut) * .05;
    image?.();
    besoin = false;
    // Au repos, la salle s'arrête de dessiner. Un geste, un événement ou la souris la réveille.
    const vivante = !calme && (orateur || gens.some(p => p.chemin.length) || Object.values(etats).includes('travaille'));
    eveil = vivante ? VEILLE : eveil - dt;
    if (eveil > 0 || trace < 1 || Object.keys(cam).some(k => Math.abs(cam[k] - camCible[k]) > .002)) suivante(); else avant = 0;
  }
  const VEILLE = calme ? 1.5 : 20;
  function suivante() { if (!boucle && !document.hidden) boucle = requestAnimationFrame(image_); }
  function relancer() { eveil = VEILLE; suivante(); }
  let recul = 21;
  function placerCamera() {
    const d = recul * cam.d, a = cam.a + souris.x * .05, h = cam.h + souris.y * .03;
    camera.position.set(cam.x + Math.sin(a) * Math.cos(h) * d, cam.y + Math.sin(h) * d, cam.z + Math.cos(a) * Math.cos(h) * d);
    camera.lookAt(cam.x, cam.y, cam.z);
    camera.updateMatrixWorld();
  }
  function tailler() {
    const l = toile.clientWidth, h = toile.clientHeight;
    if (!l || !h) return;
    rendu.setPixelRatio(densite); rendu.setSize(l, h, false);
    const m = marge();                                              // place prise par le texte, à gauche
    camera.aspect = l / h;
    camera.setViewOffset(l, h, -m / 2, 0, l, h);
    recul = m ? Math.max(20.5, 27.5 / ((l - m) / h)) : 23 / Math.min(1, l / h);   // téléphone : on se rapproche de la table
    if (chef.devant) cadrerBoss();
    camera.updateProjectionMatrix(); besoin = true; relancer();
  }
  new ResizeObserver(tailler).observe(toile);
  document.addEventListener('visibilitychange', () => { avant = 0; relancer(); });
  if (!calme && matchMedia('(pointer: fine)').matches) addEventListener('pointermove', e => { if (presents) { souris.x = e.clientX / innerWidth * 2 - 1; souris.y = e.clientY / innerHeight * 2 - 1; relancer(); } }, { passive: true });
  api.nettoyer();
  document.fonts.load(`800 90px ${POLICE}`).finally(() => { lettres(); api.pret?.(); besoin = true; relancer(); });
  tailler();
  return api;
}
