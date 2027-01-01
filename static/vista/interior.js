/* interior.js — Lo que hace que la cabina parezca una de verdad (vista de pasajero): los letreros de fila, las salidas, las
   cortinas entre clases, el panel de cada puesto, los altavoces, la franja que brilla en el piso y las luces de lectura.

   Regla de la casa: nada de esto puede bajar los cuadros por segundo. Lo quieto va en una sola malla, lo que se repite se
   dibuja solo cerca de ti y lo que casi nunca pasa no existe mientras no pasa. */
(function (raiz) {
'use strict';
const lim = (x, a, b) => Math.max(a, Math.min(b, x)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
/* ¿Va cerrada la cortina? Solo arriba y sin cinturones: para despegar y aterrizar van recogidas, que la salida se vea.
   `pasan`: a cuántos metros está quien viene más cerca; se abre antes de que llegue, más si el tiempo corre rápido */
const cortina = (d, pasan, ritmo = 1) => !!d && !d.suelo && !d.cinturones && !(d.agl < 10000) && !(pasan < .8 + .35 * Math.min(6, ritmo));
/* Entre qué dos z se ve algo desde `ojo`: una cortina de clase cerrada del todo tapa lo que hay detrás. Apenas empieza a
   abrirse (`meta` 0) ya no tapa, para que la gente esté ahí antes de que se vea el hueco */
const tapado = (telas, ojo) => { const z0 = {}; for (const c of telas) if (!c.atras) z0[c.z] = z0[c.z] !== false && c.u === 1 && c.meta === 1; let a = -1e3, b = 1e3; for (const k in z0) if (z0[k]) { const z = +k; if (ojo > z + .4) a = Math.max(a, z); else if (ojo < z - .4) b = Math.min(b, z); } return [a, b]; };
// En qué parte del panel queda la luz de cada puesto de un bloque: el de la izquierda la de la izquierda
const luzDe = (i, n, pasos) => (n < 2 ? 0 : (i / (n - 1) * 2 - 1) * pasos);

function crear(k) {
  const { T, pieza, unir, juntar, cojin, tejido, M, marca, mate, matCab, CAR, PARED, ANCHO, CHICO, Z0, Z1, ZF, FILAS, CALLES, ROTULO, SILLAS, hay, PASILLOS, PANEL, REJA, PUERTAS, SALIDAS, VENT, VY, WH, WX, mx, my, DT, DY, TRAMOS, muroZ, marcaC, seVe, rot, recorte, popa, taller, proaZ, azar } = k;
  const G = new T.Group(), est = [], dec = [], V3 = (x, y, z) => new T.Vector3(x, y, z), base = (o, r, u) => new T.Matrix4().makeBasis(r, u, r.clone().cross(u)).setPosition(o), en = B => (geo, c, x, y, z, rx = 0, ry = 0, rz = 0) => est.push(pieza(geo, c, B.clone().multiply(M(x, y, z, rx, ry, rz)), false));
  const caja = (x0, x1, y0, y1, z0, z1, c, t) => pieza(new T.BoxGeometry(x1 - x0, y1 - y0, z1 - z0), c, M((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2), false, t);

  // ---- Fila y letras debajo de cada maletero
  { const cel = [], de = new Map(), W = 160, H = 40;
    for (let f = 1; f <= FILAS; f++) { const [n, l] = ROTULO[f] || [f, 'ABC_DEF']; l.split('_').forEach((b, i, todos) => { const s = n + ' ' + b.split('').join(''); if (!de.has(s)) { de.set(s, cel.length); cel.push([n, b]); } const lado = i === 0 ? -1 : i === todos.length - 1 ? 1 : 0, z = ZF(f) + .02;
      const pon = (x, yy, sx, inc) => { const r = V3(0, 0, sx > 0 ? 1 : -1), u = V3(-sx * Math.cos(inc), Math.sin(inc), 0); dec.push([s, base(V3(x, yy, z), r, u)]); };
      if (lado) pon(lado * mx(1.075), my(1.706) - .004, lado, .24); else for (const l_ of [-1, 1]) pon(l_ * .47, 1.803 + DT, -l_, .08); }); }
    const cols = 6, fil = Math.ceil(cel.length / cols) || 1, c = document.createElement('canvas'); c.width = 1024; c.height = Math.min(2048, Math.pow(2, Math.ceil(Math.log2(fil * H)))); const x = c.getContext('2d'); x.fillStyle = '#eeece6'; x.fillRect(0, 0, c.width, c.height);
    cel.forEach(([n, b], i) => { const a = i % cols * 170, y = (i / cols | 0) * H; x.fillStyle = '#23272e'; x.textBaseline = 'middle'; x.textAlign = 'left'; x.font = '800 30px system-ui,sans-serif'; x.fillText(n, a + 8, y + H / 2 + 1); const w0 = x.measureText(String(n)).width + 16; x.fillStyle = '#5b626c'; x.font = '700 24px system-ui,sans-serif'; const p = Math.min(26, (W - w0 - 6) / b.length); [...b].forEach((q, j) => x.fillText(q, a + w0 + 4 + j * p, y + H / 2 + 1)); });
    const t = new T.CanvasTexture(c); t.encoding = T.sRGBEncoding; t.anisotropy = 8; const m = new T.Mesh(juntar(dec.map(([s, B]) => { const i = de.get(s), g = recorte(.17, .0425, i % cols * 170 / c.width, 1 - ((i / cols | 0) + 1) * H / c.height, (i % cols * 170 + W) / c.width, 1 - (i / cols | 0) * H / c.height); g.applyMatrix4(B); return g; })), marca(new T.MeshLambertMaterial({ map: t, side: T.DoubleSide, emissive: 0x2a2a28, emissiveMap: t }))); m.renderOrder = 4; G.add(m); }

  // ---- Salidas: el letrero prendido sobre cada paso y, colgando del techo, uno en cada fila de emergencia
  const EXIT = CAR.exit === 'rojo' ? 'exit' : 'verde', luces = [], AW = CHICO ? .2 : .25, letrero = (x, y, z, ry, dos) => { const B = M(x, y, z, 0, ry); en(B)(cojin(AW + .03, AW * .375 + .03, .035, .012, .006), '#d9dade', 0, 0, -.019); luces.push(rot.quad(EXIT, AW, B.clone().multiply(M(0, 0, .0015)))); if (dos) luces.push(rot.quad(EXIT, AW, B.clone().multiply(M(0, 0, -.0395, 0, Math.PI)))); };
  const ya = CHICO ? my(2.18) - .1 : ANCHO ? 2.12 + DT : 2.06; for (const x of PASILLOS) { letrero(x, ya, Z0 + .07, 0); letrero(x, ya, Z1 - .065, Math.PI); for (const f of SALIDAS) { const z = ANCHO ? ZF(f) - .75 : ZF(f) - .2, ALT = ANCHO ? 2.24 + DT : my(2.2); letrero(x, ALT, z, 0, 1); en(M(x, ALT + .1, z - .019))(new T.BoxGeometry(.06, .12, .02), '#c9c6bf', 0, 0, 0); } }
  // El dibujo del baño, verde o rojo, al lado: se ve desde la silla si vale la pena pararse
  const wc = []; for (const [z, ry, i] of [[Z0 + .07, 0, 0], [Z1 - .065, Math.PI, 1]]) { const x = PASILLOS[0] + -(AW * .5 + .08), B = M(x, ya, z, 0, ry); en(B)(cojin(.115, .115, .03, .012, .006), '#d9dade', 0, 0, -.017); wc.push(['wcv', 'wcr'].map(n => { const q = new T.Mesh(rot.quad(n, .095, B.clone().multiply(M(0, 0, .0015))), popa.matL); q.renderOrder = 5; G.add(q); return q; })); }
  { const q = new T.Mesh(juntar(luces), popa.matL); q.renderOrder = 5; G.add(q); }

  // ---- Las salidas de emergencia: sobre el ala, la compuerta con su manija tapada; en los grandes, una puerta entera
  const letras = []; if (ANCHO) for (const z of PUERTAS) for (const l of [-1, 1]) { const B = M(l * (PARED - .13), 0, z, 0, -l * Math.PI / 2), d = []; raiz.Popa.puerta(taller, en(B), d, { alto: my(1.6) }); en(B)(cojin(.9, my(1.66), .12, .04, .012), CAR.pared, 0, my(1.66) / 2, -.075); for (const [n, w, [x, y, zz, rz]] of d) letras.push(rot.quad(n, w, B.clone().multiply(M(x, y, zz + .002, 0, 0, rz || 0)))); }
  else for (const f of SALIDAS) for (const l of [-1, 1]) { const z = VENT.reduce((a, b) => (Math.abs(b - ZF(f) + .2) < Math.abs(a - ZF(f) + .2) ? b : a)), B = M(l * PARED, VY, z, 0, -l * Math.PI / 2), q = en(B), h = .38 * WH, w = .247; // la junta alrededor y, arriba, la manija con su tapa roja
      for (const s of [-1, 1]) { q(cojin(.016, h * 2, .014, .005, .004), '#8f8d88', s * w, 0, .004); q(cojin(w * 2 + .016, .016, .014, .005, .004), '#8f8d88', 0, s * h, .004); } q(cojin(.25, .062, .034, .016, .008), '#e7e4dd', 0, h - .056, .016); q(cojin(.19, .034, .012, .01, .004), '#d5262c', 0, h - .056, .034); q(cojin(.2, .05, .03, .018, .01), '#cfccc4', 0, -h + .05, .012);
      letras.push(rot.quad('halar', .072, B.clone().multiply(M(-.172, h - .054, .016)))); }
  if (letras.length) { const q = new T.Mesh(juntar(letras), popa.matR); q.renderOrder = 6; G.add(q); }

  // ---- Entre una clase y otra: medio mamparo a cada lado del pasillo y una cortina
  const telas = [], MP = CHICO ? .27 : .32, ALTA = CHICO ? my(1.98) : my(2.0); const cuerpo = (pts, z) => { const s = new T.Shape(pts.map(p => new T.Vector2(p[0], p[1]))), g = new T.ExtrudeGeometry(s, { depth: .036, bevelEnabled: false }); est.push(pieza(g, CAR.mampara, M(0, 0, z - .018), false)); };
  const NUBE = [[1.7, 1.695], [1.16, 1.685], [1.0, 1.725], [.9, 1.825], [.87, 1.95], [.89, 2.0]].map(([a, b]) => [mx(a), my(b)]);
  if (CAR.cortina) for (const f of REJA.muro) { const z = muroZ(f), a = PASILLOS[0] - MP, b = PASILLOS[PASILLOS.length - 1] + MP;
    for (const l of [-1, 1]) { const e = l < 0 ? -a : b, p = [[e, 0], [mx(1.62), 0], [mx(1.76), .22], [mx(1.84), .5], [PARED - .004, .8], [PARED - .004, my(1.5)], [mx(1.78), my(1.655)]].concat(NUBE.filter(q => q[0] > e + .02)); p.push([e, ALTA]); const r = p.map(([x, y]) => [l * x, y]); cuerpo(l > 0 ? r : r.reverse(), z);
      const q = en(M(l * (e + .012), ALTA / 2, z)); q(cojin(.034, ALTA, .07, .012, .008), CAR.veta || '#8d9096', 0, 0, 0); const xm = l * (e + mx(1.6)) / 2, w = mx(1.6) - e; q(cojin(w * .8, .008, .042, .002, .001), CAR.veta || '#8d9096', xm - l * (e + .012), my(1.24) - ALTA / 2, 0); }
    if (ANCHO) { const e0 = PASILLOS[0] + MP, e1 = PASILLOS[PASILLOS.length - 1] - MP, c = [[-.66, 2.0], [-.7, 1.95], [-.58, 1.835], [-.4, 1.795], [.4, 1.795], [.58, 1.835], [.7, 1.95], [.66, 2.0]].filter(q => q[0] > e0 + .02 && q[0] < e1 - .02).map(([x, y]) => [x, y + DT]); cuerpo([[e0, ALTA], [e0, 0], [e1, 0], [e1, ALTA]].concat(c.slice().reverse()), z); for (const x of [e0 + .012, e1 - .012]) en(M(x, ALTA / 2, z))(cojin(.034, ALTA, .07, .012, .008), CAR.veta || '#8d9096', 0, 0, 0); }
    for (const x of PASILLOS) { est.push(caja(x - MP, x + MP, ALTA - .03, ALTA, z - .02, z + .02, '#b9bdc2')); telas.push({ x, z, u: 0, meta: 0 }); } }
  // La de la cocina de atrás: de noche, para que la luz no despierte a nadie
  for (const x of PASILLOS) telas.push({ x, z: Z1 - .09, u: 0, meta: 0, atras: 1 }); if (!CAR.cortina) telas.length = 0;
  { const n = 13, filas = [0, .5, 1].map(v => Array.from({ length: n * 4 + 1 }, (_, i) => [i / (n * 4), -v, Math.sin(i / 4 * Math.PI * 2) * (.024 + .006 * v)])), g = pieza(tejido(filas, false), marcaC, null, false, 1), mt = mate({ side: T.DoubleSide }, 'gente'); for (const c of telas) { c.m = new T.Mesh(g, mt); c.m.position.set(c.x - MP + .02, ALTA - .02, c.z); c.m.receiveShadow = true; c.m.renderOrder = 4; G.add(c.m); } }
  const colgar = c => { const w = 2 * MP - .04; c.m.scale.set(w * (.2 + .8 * c.u), ALTA - .14, 1.5 - .6 * c.u); }; telas.forEach(colgar);

  // ---- El piso: una franja a cada lado del pasillo que guarda la luz del día y brilla cuando se apagan; antes eran bombillitos
  const matPiso = marca(new T.MeshBasicMaterial({ color: 0xffffff })), piso = []; for (const [x, A0, B0] of PASILLOS.flatMap((p, i) => CALLES.tramos.map(t => { const c = Math.abs(t.x[i] - p) > .04; return [c ? t.x[i] : p, t.z0 + (c ? .62 : t.z0 === Z0 ? .1 : 0), t.z1 - (c ? .62 : t.z1 === Z1 ? .1 : 0)]; }))) for (const l of [-1, 1]) { const a = x + l * (ANCHO || CHICO ? .185 : .225); if (CAR.camino === 'franja') { piso.push(caja(a - .011, a + .011, .008, .012, A0, B0, '#fff')); est.push(caja(a - .017, a + .017, .003, .0098, A0, B0, '#6d7078')); } else for (let z = A0 + .2; z < B0 - .1; z += .5) { piso.push(caja(a - .008, a + .008, .008, .014, z - .02, z + .02, '#fff')); est.push(caja(a - .014, a + .014, .003, .0105, z - .032, z + .032, '#5d6068')); } }
  { const q = new T.Mesh(unir(piso), matPiso); q.renderOrder = 5; G.add(q); }

  // ---- El panel de cada puesto. Todo va dibujado a ras sobre la placa, como el de verdad: luces de lectura, un botón para cada
  // una, el timbre, la rejilla del altavoz, las tapas de las máscaras y el vidrio negro de los avisos. Antes eran bolas y tapas
  // sueltas, con los avisos colgando torcidos del borde (2026-12-31). De relieve quedan solo las boquillas, y solo cerca.
  // Medidas en metros desde el centro de la placa; +z es hacia atrás, que al mirar para arriba es lo de arriba
  const w3 = CHICO ? .1 : .16, xs = CHICO ? [-w3, w3] : [-w3, 0, w3], PZ = { luz: .092, boton: .049, timbre: .07, aire: -.018, aviso: -.1 }, XT = CHICO ? 0 : .08, det = [], placa = { w: CHICO ? .37 : .57, h: .28 };
  const lienzo = (w, h, W, H, f) => { const c = document.createElement('canvas'); c.width = w; c.height = h; const x = c.getContext('2d'); x.setTransform(w / W, 0, 0, -h / H, w / 2, h / 2); f(x); const t = new T.CanvasTexture(c); t.encoding = T.sRGBEncoding; t.anisotropy = 8; return t; };
  const cuadro = (x, cx, cy, w, h, q) => { const a = cx - w / 2, b = cy - h / 2; x.beginPath(); x.moveTo(a + q, b); x.arcTo(a + w, b, a + w, b + h, q); x.arcTo(a + w, b + h, a, b + h, q); x.arcTo(a, b + h, a, b, q); x.arcTo(a, b, a + w, b, q); x.closePath(); }, bola = (x, cx, cy, q) => { x.beginPath(); x.arc(cx, cy, q, 0, 7); };
  const matPlaca = marca(new T.MeshLambertMaterial({ transparent: true, depthWrite: false, map: lienzo(1024, 512, placa.w, placa.h, x => {
    const junta = () => { x.lineWidth = .0022; x.strokeStyle = 'rgba(40,42,46,.55)'; x.stroke(); }, tinta = '#4b5058';
    // Las piezas de la placa: dos juntas de lado a lado
    for (const y of [.024, -.058]) { x.beginPath(); x.moveTo(-placa.w / 2, y); x.lineTo(placa.w / 2, y); junta(); }
    xs.forEach(cx => { // La luz: aro, vidrio con brillo y, debajo, su botón con el bombillo
      bola(x, cx, PZ.luz, .0235); x.fillStyle = '#a5a6a7'; x.fill(); bola(x, cx, PZ.luz, .0205); x.fillStyle = '#55585d'; x.fill(); const g = x.createRadialGradient(cx - .005, PZ.luz + .006, .001, cx, PZ.luz, .018); g.addColorStop(0, '#fffdf6'); g.addColorStop(.55, '#d9d5c9'); g.addColorStop(1, '#8f8d86'); bola(x, cx, PZ.luz, .0175); x.fillStyle = g; x.fill();
      cuadro(x, cx, PZ.boton, .03, .019, .004); x.fillStyle = '#eeeeec'; x.fill(); junta(); x.fillStyle = x.strokeStyle = tinta; x.lineWidth = .0012; bola(x, cx, PZ.boton + .0012, .0032); x.stroke(); x.fillRect(cx - .0016, PZ.boton - .0052, .0032, .0026); for (const a of [.5, 1.2, 1.94, 2.64]) { x.beginPath(); x.moveTo(cx + Math.cos(a) * .0052, PZ.boton + .0012 + Math.sin(a) * .0052); x.lineTo(cx + Math.cos(a) * .007, PZ.boton + .0012 + Math.sin(a) * .007); x.stroke(); }
      // La boquilla de lejos; de cerca la tapa la de relieve
      bola(x, cx, PZ.aire, .031); x.fillStyle = '#bfc0c0'; x.fill(); junta(); bola(x, cx, PZ.aire, .022); x.fillStyle = '#8b8e92'; x.fill(); bola(x, cx, PZ.aire, .012); x.fillStyle = '#33363a'; x.fill(); });
    // El timbre: azul claro, con la personita
    { const y = PZ.timbre; if (CAR.boton === 'redondo') bola(x, XT, y, .0185); else cuadro(x, XT, y, .036, .036, .006); x.fillStyle = '#dfe9f3'; x.fill(); junta(); x.fillStyle = '#2f6db0'; bola(x, XT, y + .0072, .0042); x.fill(); x.beginPath(); x.moveTo(XT - .0085, y - .0105); x.quadraticCurveTo(XT - .0085, y + .0015, XT, y + .0015); x.quadraticCurveTo(XT + .0085, y + .0015, XT + .0085, y - .0105); x.closePath(); x.fill(); }
    // El altavoz: huequitos en círculo. En los chicos no cabe al lado del timbre y va entre las boquillas
    { const cx = -XT, y = CHICO ? PZ.aire : PZ.timbre; x.fillStyle = '#3d4045'; for (let k = 0; k < 5; k++) for (let i = 0, n = k ? k * 6 : 1; i < n; i++) { const a = i / n * 6.2832; bola(x, cx + Math.cos(a) * k * .0066, y + Math.sin(a) * k * .0066, .0016); x.fill(); } }
    // Las tapas de las máscaras, a los lados de los avisos
    { const a = .098, e = placa.w / 2 - .012; for (const l of [-1, 1]) { cuadro(x, l * (a + e) / 2, PZ.aviso, e - a, .062, .008); x.fillStyle = 'rgba(255,255,255,.12)'; x.fill(); junta(); bola(x, l * (e - .012), PZ.aviso, .0022); x.fillStyle = '#3d4045'; x.fill(); } }
    cuadro(x, 0, PZ.aviso, .168, .066, .009); x.fillStyle = '#8d8f92'; x.fill(); cuadro(x, 0, PZ.aviso, .16, .058, .006); x.fillStyle = '#0c0d0f'; x.fill(); }) })); matPlaca.emissive.setHex(0x222221); matPlaca.emissiveMap = matPlaca.map;      // multiplicado por el dibujo, para que el vidrio negro siga negro
  { const l = []; for (let f = 1; f <= FILAS; f++) for (const [x, y] of PANEL) { const g = new T.PlaneGeometry(placa.w, placa.h); g.applyMatrix4(M(x, y - .0306, ZF(f) - .08, Math.PI / 2)); l.push(g); } const q = new T.Mesh(juntar(l), matPlaca); q.renderOrder = 4; G.add(q); }
  // La boquilla: aro fijo, bola apenas girada, el anillo que se tuerce para abrirla y el cono del centro
  { const g = [], gi = [[.16, .1], [-.08, -.15], [.13, -.06]]; xs.forEach((x, i) => { const [a, b] = gi[i], B = M(x, -.029, PZ.aire).multiply(M(0, 0, 0, a, 0, b)), q = (geo, c, y) => g.push(pieza(geo, c, B.clone().multiply(M(0, y, 0)), false)); g.push(pieza(new T.TorusGeometry(.0275, .0042, 6, 24), '#c6c6c4', M(x, -.031, PZ.aire, Math.PI / 2), false));
      q(new T.SphereGeometry(.0235, 18, 6, 0, 6.2832, Math.PI * .55, Math.PI * .45).scale(1, .55, 1), '#c2c3c4', 0); q(new T.CylinderGeometry(.0155, .0135, .011, 18, 1, true), '#a9abae', -.0145); q(new T.TorusGeometry(.0122, .0016, 5, 18).rotateX(Math.PI / 2), '#cccdce', -.0198); q(new T.CylinderGeometry(.0118, .0118, .001, 16), '#2a2c30', -.0165); q(new T.CylinderGeometry(.0058, .0022, .006, 10), '#9b9ea2', -.0188); });
    det.push(unir(g)); }
  const N = 26, panel = new T.InstancedMesh(det[0], matCab, N); panel.frustumCulled = false; G.add(panel); const puestos = []; for (let f = 1; f <= FILAS; f++) for (const [x, y] of PANEL) puestos.push({ x, y, z: ZF(f) - .08 });
  // Timbre prendido, lamparitas que alumbran a quien lee y la luz que les cae en las piernas
  const disco = (r, c) => { const m = new T.InstancedMesh(new T.CircleGeometry(r, 18).rotateX(Math.PI / 2), c, 24); m.frustumCulled = false; m.count = 0; m.visible = false; m.renderOrder = 5; G.add(m); return m; };
  const timbre = disco(.021, marca(new T.MeshBasicMaterial({ color: 0xffa62b, side: T.DoubleSide }))), foco = disco(.021, marca(new T.MeshBasicMaterial({ color: 0xfff0cf, side: T.DoubleSide })));
  // El haz: un cono apenas visible, sumado encima. Son pocos triángulos y solo de noche
  const haz = new T.InstancedMesh(new T.CylinderGeometry(.02, .19, 1, 18, 1, true).translate(0, -.5, 0), marca(new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, side: T.DoubleSide, uniforms: { k: { value: 0 } }, vertexShader: 'varying float h;varying vec3 n,v;void main(){h=-position.y;mat4 m=modelViewMatrix*instanceMatrix;vec4 p=m*vec4(position,1.);n=normalize(mat3(m)*vec3(normal.x,0.,normal.z));v=normalize(-p.xyz);gl_Position=projectionMatrix*p;}', fragmentShader: 'uniform float k;varying float h;varying vec3 n,v;void main(){float b=pow(abs(dot(normalize(n),normalize(v))),1.6);gl_FragColor=vec4(vec3(1.,.86,.62)*k*b*(1.-h)*(1.-.4*h),1.);}' })), 24); haz.frustumCulled = false; haz.count = 0; haz.visible = false; haz.renderOrder = 8; G.add(haz);
  // El altavoz: aros que se abren mientras alguien anuncia. No existe si no hay nadie hablando
  const uO = { t: { value: 0 }, k: { value: 0 } }, onda = new T.InstancedMesh(new T.PlaneGeometry(.17, .17).rotateX(Math.PI / 2), marca(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: uO, vertexShader: 'varying vec2 u;void main(){u=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*instanceMatrix*vec4(position,1.);}', fragmentShader: 'uniform float t,k;varying vec2 u;void main(){float r=length(u),a=0.;for(int i=0;i<3;i++){float f=fract(t*.8+float(i)/3.);a+=smoothstep(.09,0.,abs(r-.2-f*.75))*(1.-f);}a+=smoothstep(.36,.2,r)*(.35+.3*sin(t*17.)*sin(t*7.3));gl_FragColor=vec4(.42,.72,1.,min(1.,a)*k*.8);}' })), 14); onda.frustumCulled = false; onda.count = 0; onda.visible = false; onda.renderOrder = 7; G.add(onda);

  // ---- Los avisos de cada fila: el de fumar o el de los aparatos siempre prendido; el del cinturón, según la señal
  const avisos = lienzo(256, 128, 2, 1, x => { x.fillStyle = '#0c0d0f'; x.fillRect(-1, -.5, 2, 1); x.lineCap = x.lineJoin = 'round'; const luz = '#ffe9c4'; x.strokeStyle = x.fillStyle = luz;
    if (CAR.aviso === 'disp') { x.lineWidth = .045; cuadro(x, -.6, .02, .2, .36, .03); x.stroke(); x.fillRect(-.635, -.12, .07, .03); cuadro(x, -.36, -.03, .16, .26, .03); x.stroke(); }
    else { x.fillRect(-.76, -.07, .3, .085); x.fillRect(-.44, -.07, .04, .085); x.fillRect(-.38, -.07, .04, .085); x.lineWidth = .035; for (const u of [-.42, -.36]) { x.beginPath(); x.moveTo(u, .07); x.bezierCurveTo(u - .05, .13, u + .05, .16, u, .22); x.stroke(); } }
    x.strokeStyle = '#ff4b3e'; x.lineWidth = .06; bola(x, -.5, 0, .38); x.stroke(); x.beginPath(); x.moveTo(-.768, .268); x.lineTo(-.232, -.268); x.stroke();
    // El cinturón: las dos correas anchas que bajan a la hebilla, y la lengüeta entrando
    x.strokeStyle = luz; x.lineCap = 'butt'; x.lineWidth = .15; for (const l of [-1, 1]) { x.beginPath(); x.moveTo(.5 + l * .43, .17); x.quadraticCurveTo(.5 + l * .33, -.02, .5 + l * .19, -.06); x.stroke(); } cuadro(x, .47, -.06, .32, .3, .05); x.fillStyle = '#0c0d0f'; x.fill(); x.lineWidth = .05; cuadro(x, .47, -.06, .26, .24, .04); x.stroke(); x.fillStyle = luz; cuadro(x, .46, -.06, .11, .11, .02); x.fill(); x.fillRect(.6, -.1, .1, .08); });
  const [matA, matC] = [0, 1].map(() => marca(new T.MeshBasicMaterial({ map: avisos, side: T.DoubleSide }))), av = [[], []]; for (let f = 1; f <= FILAS; f++) for (const [x, y] of PANEL) for (const i of [0, 1]) { const g = recorte(.052, .052, i * .5, 0, .5 + i * .5, 1); g.applyMatrix4(M(x + (i ? .037 : -.037), y - .0312, ZF(f) - .08 + PZ.aviso, Math.PI / 2)); av[i].push(g); } [matA, matC].forEach((m, i) => { const q = new T.Mesh(juntar(av[i]), m); q.renderOrder = 5; G.add(q); });

  // Lo quieto, por tramos, para que la tarjeta se salte lo que no se ve
  { const tr = new Map(); for (const g of est) { g.computeBoundingBox(); const b = g.boundingBox, n = b.max.z - b.min.z > 6 ? 'largo' : Math.floor((b.min.z + b.max.z) / 2 / 5); (tr.get(n) || tr.set(n, []).get(n)).push(g); } for (const g of tr.values()) { const m = new T.Mesh(unir(g), mate({ side: T.DoubleSide }, 'gente')); m.receiveShadow = true; m.renderOrder = 3; G.add(m); } }

  // ---- Qué se mueve. `s`: {d, ojo: z, rumbo, zs: [z de quien anda por el pasillo], ritmo, habla, llaman: [{x, z}], leen: [{x, z, s}], ocupa: [adelante, atrás], noche}
  const I = new T.Matrix4(), P0 = PANEL.map(p => p[0]), cercaP = x => P0.reduce((a, b, i) => (Math.abs(b - x) < Math.abs(P0[a] - x) ? i : a), 0), donde = p => { const i = cercaP(p.x), b = SILLAS.map((x, s) => s).filter(s => cercaP(SILLAS[s]) === i), n = b.indexOf(p.s); return [PANEL[i][0] + luzDe(Math.max(0, n), b.length, w3), PANEL[i][1]]; };
  let u = 0, voz = 0, brillo = 0; const llenar = (m, l, f) => { m.count = Math.min(24, l.length); m.visible = m.count > 0; for (let i = 0; i < m.count; i++) m.setMatrixAt(i, f(l[i])); m.instanceMatrix.needsUpdate = true; };
  const yo = { grupo: G, telas,
    senal(si) { matC.color.setScalar(si ? 1 : .16); },
    // `o`: qué tan oscura está la cabina; `pen`: en penumbra para despegar o llegar
    luz(o, pen = 0) { brillo = lim(o * .8 + pen * .35, 0, 1); if (CAR.camino === 'franja') matPiso.color.setRGB(.42 - .2 * brillo, .47 + .33 * brillo, .36 - .02 * brillo); else matPiso.color.setRGB(.5 + .5 * brillo, .47 + .4 * brillo, .4 + .18 * brillo); haz.material.uniforms.k.value = .16 * o; },
    paso(dt, t, s) {
      for (const c of telas) { const cer = s.zs.reduce((a, z) => Math.min(a, Math.abs(z - c.z)), 99); c.meta = cortina(s.d, cer, s.ritmo) && (!c.atras || s.noche > .5 && !s.sirven) ? 1 : 0; if (c.u !== c.meta) { c.u += lim(c.meta - c.u, -dt * 2.2 * Math.max(1, s.ritmo * .6), dt * .8); colgar(c); } }
      voz += ((s.habla ? 1 : 0) - voz) * (1 - Math.exp(-dt * 6)); uO.t.value = t; uO.k.value = voz; onda.visible = voz > .02;
      if (t < u) return; u = t + .25; const l = puestos.filter(p => Math.abs(p.z - s.ojo) < (CHICO ? 5 : 4.4) && seVe(p.x, p.z)); panel.count = Math.min(N, l.length); panel.visible = panel.count > 0; for (let i = 0; i < panel.count; i++) panel.setMatrixAt(i, I.makeTranslation(l[i].x, l[i].y, l[i].z)); panel.instanceMatrix.needsUpdate = true;
      if (onda.visible) { onda.count = Math.min(14, l.length); for (let i = 0; i < onda.count; i++) onda.setMatrixAt(i, I.makeTranslation(l[i].x - XT, l[i].y - .041, l[i].z + (CHICO ? PZ.aire : PZ.timbre))); onda.instanceMatrix.needsUpdate = true; }
      llenar(timbre, s.llaman, p => { const i = cercaP(p.x); return I.makeTranslation(PANEL[i][0] + XT, PANEL[i][1] - .032, p.z - .08 + PZ.timbre); }); const v = s.leen.filter(p => seVe(p.x, p.z)); llenar(foco, v, p => { const [x, y] = donde(p); return I.makeTranslation(x, y - .032, p.z - .08 + PZ.luz); });
      llenar(haz, v.filter(p => Math.abs(p.z - s.ojo) < 9), p => { const [x, y] = donde(p), a = V3(x, y - .034, p.z - .08 + PZ.luz), d = V3(p.x, .78, p.z - .22).sub(a), n = d.length(); return I.compose(a, new T.Quaternion().setFromUnitVectors(V3(0, -1, 0), d.normalize()), V3(1, n, 1)); });
      for (const [i, q] of wc.entries()) { q[0].visible = !s.ocupa[i]; q[1].visible = !!s.ocupa[i]; } } };
  return yo;
}
const API = { crear, cortina, luzDe, tapado };
raiz.Interior = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
