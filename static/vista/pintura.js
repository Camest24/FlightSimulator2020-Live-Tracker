/* pintura.js — Lo que las sillas llevan pintado: costuras, letreros, malla del bolsillo y la sombra que ya viene puesta.

   El usuario comparó la cabina con la del Fenix (2026-12-31). La diferencia no eran los triángulos: allá las sombras y los
   detalles están pintados en la textura, y aquí todo eran piezas de color liso. Esta imagen se pinta una vez y la comparten
   todas las sillas (`pin` en el material); no suma ni una pieza ni una luz. El dibujo es propio, no sale de ningún addon.

   Izquierda (512 px): el espaldar por detrás. Centro (1024 px), arriba: la mesita cerrada; abajo, la canasta y los letreros del
   mamparo. Derecha (512 px): el espaldar por delante. Lo transparente deja ver el color de la silla, así que sirve para
   cualquier aerolínea; el frente cambia con el patrón de cada una (`PATRONES`). */
(function (raiz) {
'use strict';
// Medidas en metros sobre el espaldar: x al centro, y desde la bisagra. Las usa también el shader (index.html)
const ESP = { x: .24, y0: -.04, y1: .84 }, MESA = { x: .19, y0: 0, y1: .24 }, W = 2048, H = 1024, CORTE = 512, FRENTE = 1536, ALTO = 640;
// El mamparo: la canasta (de .42 a .705 m del piso) y los letreros (de .80 a 1.085), una al lado de los otros
const MURO = { x: .19, y: [.42, .8], alto: .285 };
const AVISOS = {
  es: [['Abróchese el cinturón', 'mientras esté sentado', 'Fasten seat belt', 'while seated'], ['El chaleco salvavidas', 'está debajo del asiento', 'The life vest is', 'under your seat']],
  pt: [['Mantenha o cinto afivelado', 'enquanto estiver sentado', 'Fasten seat belt', 'while seated'], ['O colete salva-vidas', 'está sob o assento', 'The life vest is', 'under your seat']],
  en: [['Fasten seat belt', 'while seated'], ['Life vest', 'under your seat']] };
const avisos = idioma => AVISOS[String(idioma || 'es').slice(0, 2)] || AVISOS.en;
const enEsp = (x, y) => [(x / ESP.x * .5 + .5) * CORTE, (1 - (y - ESP.y0) / (ESP.y1 - ESP.y0)) * H];
const enMesa = (x, y) => [CORTE + (x / MESA.x * .5 + .5) * (FRENTE - CORTE), (1 - (y - MESA.y0) / (MESA.y1 - MESA.y0)) * ALTO];

const enFrente = (x, y) => { const [u, v] = enEsp(x, y); return [u + FRENTE, v]; };
const enMuro = k => (x, y) => [CORTE + 256 + k * 512 + x / MURO.x * 256, H - (y - MURO.y[k]) / MURO.alto * (H - ALTO)];

/* `fina`: silla delgada, con el bolsillo de los papeles arriba. `mesa`: ancho y alto de la mesita. `centro`: a qué altura va */
function pintar(x, { fina = true, idioma = 'es', mesa = [.35, .22], centro = .395, correa = false, frente = null, logo = null, nombre = '' } = {}) {
  x.setTransform(1, 0, 0, 1, 0, 0); x.clearRect(0, 0, W, H);
  const caja = (en, a, b, c, d, r) => { const [u0, v0] = en(a, d), [u1, v1] = en(c, b), k = r * (u1 - u0) / (c - a), w = u1 - u0, h = v1 - v0; x.beginPath(); x.moveTo(u0 + k, v0); x.arcTo(u0 + w, v0, u0 + w, v0 + h, k); x.arcTo(u0 + w, v0 + h, u0, v0 + h, k); x.arcTo(u0, v0 + h, u0, v0, k); x.arcTo(u0, v0, u0 + w, v0, k); x.closePath(); };
  // Sombra blanda alrededor de una caja: varias rayas cada vez más anchas y más tenues. `filter` no existe en Safari
  const halo = (en, a, b, c, d, r, ancho, fuerza, col = '0,0,0') => { for (let i = 8; i > 0; i--) { x.lineWidth = ancho * i / 4; x.strokeStyle = 'rgba(' + col + ',' + (fuerza / 8).toFixed(3) + ')'; caja(en, a, b, c, d, r); x.stroke(); } };
  const raya = (en, pts, ancho, col, corta) => { x.setLineDash(corta || []); x.lineWidth = ancho; x.strokeStyle = col; x.beginPath(); pts.forEach((p, i) => { const [u, v] = en(...p); x[i ? 'lineTo' : 'moveTo'](u, v); }); x.stroke(); x.setLineDash([]); };
  x.lineJoin = 'round'; x.lineCap = 'butt';

  // ---- El espaldar por detrás
  x.save(); x.beginPath(); x.rect(0, 0, CORTE, H); x.clip();
  // La concha se oscurece hacia los bordes y hacia abajo, donde no le llega la luz del techo
  halo(enEsp, -.205, .055, .205, .72, .06, 40, .5);
  { const g = x.createLinearGradient(0, 0, 0, H); g.addColorStop(.12, 'rgba(255,255,255,.1)'); g.addColorStop(.35, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,.5)'); x.fillStyle = g; x.fillRect(0, 0, CORTE, H); }
  raya(enEsp, [[-.2, .528], [.2, .528]], 2, 'rgba(0,0,0,.3)'); raya(enEsp, [[-.2, .525], [.2, .525]], 1.4, 'rgba(255,255,255,.28)');      // la junta de las dos tapas
  // Ryanair: por detrás la cabecera también es del color, y la concha se vuelve del azul de la silla debajo de la mesita
  if (frente && frente.atras) { const [u0, v0] = enEsp(-.24, .84), [u1, v1] = enEsp(.24, .7); x.globalCompositeOperation = 'destination-over'; x.fillStyle = frente.atras; x.fillRect(u0, v0, u1 - u0, v1 - v0); const [, w0] = enEsp(0, .27); if (frente.atras === frente.silla.espalda) { x.fillStyle = frente.silla.cuero; x.fillRect(u0, w0, u1 - u0, H - w0); } x.globalCompositeOperation = 'source-over'; }
  const [mw, mh] = mesa; halo(enEsp, -mw / 2, centro - mh / 2, mw / 2, centro + mh / 2, .024, 26, .85);
  // Con correa (Avianca): un hueco hundido donde van los papeles; la correa negra es una pieza aparte
  if (fina && correa) { halo(enEsp, -.15, .545, .15, .7, .03, 20, .6); caja(enEsp, -.15, .545, .15, .7, .03); x.fillStyle = 'rgba(0,0,0,.16)'; x.fill(); raya(enEsp, [[-.2, .57], [.2, .57]], 9, 'rgba(0,0,0,.4)'); raya(enEsp, [[-.2, .534], [.2, .534]], 8, 'rgba(0,0,0,.35)'); }
  else if (fina) { halo(enEsp, -.155, .54, .155, .66, .022, 22, .8);
    // El bolsillo de arriba: tela negra con su ribete y dos costuras
    for (const y of [.55, .65]) raya(enEsp, [[-.15, y], [.15, y]], 1.6, 'rgba(190,192,198,.5)', [5, 4]); { const [u0, v0] = enEsp(-.155, .662), [u1, v1] = enEsp(.155, .643), g = x.createLinearGradient(0, v0, 0, v1); g.addColorStop(0, 'rgba(255,255,255,.2)'); g.addColorStop(1, 'rgba(255,255,255,0)'); x.fillStyle = g; x.fillRect(u0, v0, u1 - u0, v1 - v0); } }
  // El bolsillo de abajo: malla, con los papeles que se adivinan por detrás
  { const a = -.17, b = .058, c = .17, d = .225; halo(enEsp, a, b, c, d, .02, 24, .8); caja(enEsp, a, b, c, d, .02); x.fillStyle = '#232429'; x.fill(); x.save(); caja(enEsp, a, b, c, d, .02); x.clip();
    const hoja = (q, h, w, al, col) => { const [u, v] = enEsp(q, h); x.fillStyle = col; x.fillRect(u - w / 2, v, w, al); }; hoja(-.065, .205, 92, 150, '#74757a'); hoja(-.065, .205, 92, 22, '#7c2a30'); hoja(.07, .195, 104, 150, '#5d6068'); hoja(.07, .165, 84, 9, '#42618a'); hoja(.07, .14, 84, 9, '#4a4d55'); hoja(.07, .12, 60, 9, '#4a4d55');
    const [u0, v0] = enEsp(a, d), [u1, v1] = enEsp(c, b); x.lineWidth = 1.5; x.strokeStyle = 'rgba(9,10,12,.7)'; for (let i = -40; i < 100; i++) { const u = u0 + i * 6.5; x.beginPath(); x.moveTo(u, v0); x.lineTo(u + (v1 - v0) * .58, v1); x.moveTo(u + (v1 - v0) * .58, v0); x.lineTo(u, v1); x.stroke(); }
    const g = x.createLinearGradient(0, v0, 0, v1); g.addColorStop(0, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,.45)'); x.fillStyle = g; x.fillRect(u0, v0, u1 - u0, v1 - v0); x.restore();
    x.lineWidth = 13; x.strokeStyle = '#0d0e11'; caja(enEsp, a + .003, b + .003, c - .003, d - .003, .018); x.stroke(); raya(enEsp, [[0, b], [0, d]], 9, '#0d0e11'); raya(enEsp, [[a + .01, d - .004], [c - .01, d - .004]], 1.5, 'rgba(180,182,190,.45)', [5, 4]); }
  x.restore();

  // ---- La mesita cerrada: borde, hundido del seguro y los dos letreros que llevan todas
  x.save(); x.beginPath(); x.rect(CORTE, 0, FRENTE - CORTE, ALTO); x.clip();
  { const [u0, v0] = enMesa(-mw / 2, mh), [u1, v1] = enMesa(mw / 2, 0), g = x.createLinearGradient(0, v0, 0, v1); g.addColorStop(0, 'rgba(255,255,255,.12)'); g.addColorStop(.45, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,.2)'); x.fillStyle = g; x.fillRect(u0, v0, u1 - u0, v1 - v0); }
  halo(enMesa, -mw / 2, 0, mw / 2, mh, .024, 34, .42); x.lineWidth = 3; x.strokeStyle = 'rgba(0,0,0,.2)'; caja(enMesa, -mw / 2 + .011, .011, mw / 2 - .011, mh - .011, .018); x.stroke(); x.lineWidth = 2; x.strokeStyle = 'rgba(255,255,255,.4)'; caja(enMesa, -mw / 2 + .0125, .0095, mw / 2 - .0095, mh - .0125, .018); x.stroke();
  { const [u, v] = enMesa(0, mh), r = 104, g = x.createRadialGradient(u, v, 8, u, v, r); g.addColorStop(0, 'rgba(0,0,0,.5)'); g.addColorStop(.8, 'rgba(0,0,0,.2)'); g.addColorStop(1, 'rgba(0,0,0,.04)'); x.fillStyle = g; x.beginPath(); x.arc(u, v, r, 0, Math.PI); x.fill(); x.lineWidth = 3; x.strokeStyle = 'rgba(255,255,255,.4)'; x.beginPath(); x.arc(u, v, r, .1, Math.PI - .1); x.stroke(); }
  avisos(idioma).forEach((l, i) => { const s = i ? 1 : -1, cx = s * (mw / 2 - .062), [u0, v0] = enMesa(cx - .039, mh - .022), [u1, v1] = enMesa(cx + .039, mh - .022 - .0105 * l.length - .006); x.lineWidth = 2.5; x.strokeStyle = 'rgba(40,42,48,.7)'; caja(enMesa, cx - .039, mh - .022 - .0105 * l.length - .006, cx + .039, mh - .022, .006); x.stroke();
    x.textAlign = 'center'; x.textBaseline = 'middle'; const p = (v1 - v0) / (l.length + .4); l.forEach((t, k) => { x.fillStyle = 'rgba(30,32,38,.85)'; let n = p * .74; do x.font = (k < l.length / 2 ? '700 ' : '500 ') + n + 'px system-ui,sans-serif'; while (x.measureText(t).width > (u1 - u0) * .92 && (n -= .5) > 6); x.fillText(t, (u0 + u1) / 2, v0 + p * (k + .7)); }); });
  x.restore();

  // ---- El mamparo de las sillas delgadas: canasta de malla de metal con papeles, y los dos letreros en su placa
  { const en = enMuro(0), a = -.178, b = .425, c = .178, d = .668; x.save(); x.beginPath(); x.rect(CORTE, ALTO, 512, H - ALTO); x.clip(); x.fillStyle = '#b9bbbf'; x.fillRect(CORTE, ALTO, 512, H - ALTO);
    caja(en, a + .012, b + .012, c - .012, d - .008, .016); x.save(); x.fillStyle = '#2a2b2f'; x.fill(); x.clip();
    const hoja = (q, w, al, col, k) => { const [u, v] = en(q, d); x.save(); x.translate(u, v); x.rotate(k); x.fillStyle = col; x.fillRect(-w / 2, -30, w, al); x.fillStyle = 'rgba(0,0,0,.22)'; for (let i = 0; i < 6; i++) x.fillRect(-w / 2 + 8, 60 + i * 22, w * .7, 5); x.restore(); }; hoja(-.09, 150, 270, '#d9d8d2', .04); hoja(-.05, 120, 170, '#c02330', -.05); hoja(.08, 160, 280, '#c4c9cd', -.03); hoja(.1, 110, 200, '#8d9aa0', .05);
    // La malla: rombos acostados, con su filo claro y su sombra
    const [u0, v0] = en(a, d), [u1, v1] = en(c, b), pu = 25, pv = 14; for (const [dx, col, an] of [[2, 'rgba(0,0,0,.6)', 5], [0, '#8f9297', 4], [-1, 'rgba(235,238,242,.6)', 1.3]]) { x.lineWidth = an; x.strokeStyle = col; x.beginPath(); for (let i = 0; v0 + (i - 1) * pv < v1; i++) for (const s of [1, -1]) { const y0 = v0 + i * pv + dx; for (let u = u0 - pu, n = i & 1; u < u1 + pu; u += pu, n ^= 1) { const up = n ? -s : s; x.moveTo(u + dx, y0 + up * pv * .5); x.lineTo(u + pu + dx, y0 - up * pv * .5); } } x.stroke(); }
    const g = x.createLinearGradient(0, v0, 0, v1); g.addColorStop(0, 'rgba(0,0,0,.25)'); g.addColorStop(.2, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,.4)'); x.fillStyle = g; x.fillRect(u0, v0, u1 - u0, v1 - v0); x.restore();
    x.lineWidth = 2.5; x.strokeStyle = 'rgba(0,0,0,.45)'; caja(en, a + .012, b + .012, c - .012, d - .008, .016); x.stroke(); x.restore(); }
  { const en = enMuro(1); x.save(); x.beginPath(); x.rect(CORTE + 512, ALTO, 512, H - ALTO); x.clip(); avisos(idioma).forEach((l, i) => { const cx = i ? .09 : -.09, [u0, v0] = en(cx - .056, .9), [u1, v1] = en(cx + .056, .83); x.fillStyle = '#e4e5e6'; x.fillRect(u0, v0, u1 - u0, v1 - v0); x.lineWidth = 3; x.strokeStyle = '#6f737a'; caja(en, cx - .054, .832, cx + .054, .898, .008); x.stroke();
    x.textAlign = 'center'; x.textBaseline = 'middle'; const p = (v1 - v0) / (l.length + .6); l.forEach((t, k) => { x.fillStyle = '#2a2d33'; let n = p * .86; do x.font = '600 ' + n + 'px system-ui,sans-serif'; while (x.measureText(t).width > (u1 - u0) * .88 && (n -= .5) > 6); x.fillText(t, (u0 + u1) / 2, v0 + p * (k + .8)); }); if (l.length > 2) { x.fillStyle = '#6f737a'; x.fillRect(u0 + 3, (v0 + v1) / 2 - 1, u1 - u0 - 6, 2); } }); x.restore(); }

  // ---- El espaldar por delante: el cuerpo es igual para todas; la cabecera va según el patrón de la aerolínea
  if (!frente) return; const F = frente, en = enFrente, hilo = F.hilo || 'rgba(214,212,208,.7)', medio = '#808080', color = F.color || medio;
  x.save(); x.beginPath(); x.rect(FRENTE, 0, W - FRENTE, H); x.clip();
  // El cuerpo: se hunde hacia el centro y se marca donde se dobla con la silla
  { const [u0, v0] = en(-.24, .53), [u1, v1] = en(.24, 0), g = x.createLinearGradient(u0, 0, u1, 0); g.addColorStop(0, 'rgba(0,0,0,.45)'); g.addColorStop(.2, 'rgba(255,255,255,.07)'); g.addColorStop(.5, 'rgba(0,0,0,.12)'); g.addColorStop(.8, 'rgba(255,255,255,.07)'); g.addColorStop(1, 'rgba(0,0,0,.45)'); x.fillStyle = g; x.fillRect(u0, v0, u1 - u0, v1 - v0);
    const h = x.createLinearGradient(0, v0, 0, v1); h.addColorStop(0, 'rgba(0,0,0,.55)'); h.addColorStop(.09, 'rgba(0,0,0,0)'); h.addColorStop(.65, 'rgba(0,0,0,0)'); h.addColorStop(1, 'rgba(0,0,0,.5)'); x.fillStyle = h; x.fillRect(u0, v0, u1 - u0, v1 - v0); }
  const raya2 = (en, pts) => { x.beginPath(); pts.forEach((p, i) => { const [u, v] = en(...p); x[i ? 'lineTo' : 'moveTo'](u, v); }); x.stroke(); };
  const cose = (f, claro = hilo) => { x.lineWidth = 9; x.strokeStyle = 'rgba(0,0,0,.4)'; f(0); x.lineWidth = 2; x.strokeStyle = claro; x.setLineDash([7, 4]); f(.004); x.setLineDash([]); };
  if (F.cuerpo === 'barras') for (const [y, w] of [[.42, .1], [.34, .1], [.17, .15]]) for (const [an, col, o] of [[12, 'rgba(0,0,0,.3)', 0], [4, 'rgba(255,255,255,.12)', -.006]]) raya(en, [[-w, y + o], [w, y + o]], an, col);
  else if (F.cuerpo === 'canales') for (const q of [-.13, -.065, 0, .065, .13]) { raya(en, [[q, .5], [q, .05]], 9, 'rgba(0,0,0,.28)'); raya(en, [[q + .005, .5], [q + .005, .05]], 3, 'rgba(255,255,255,.09)'); }
  if (F.cuerpo !== 'canales') for (const l of [-1, 1]) cose(dx => { const [a, b] = en(l * (.215 + dx), .47), [c, d] = en(l * (.128 + dx), .43), [e, f] = en(l * (.132 + dx), .26), [g, h] = en(l * (.15 + dx), .06); x.beginPath(); x.moveTo(a, b); x.bezierCurveTo(c, d - 20, c, d + 30, e, f); x.quadraticCurveTo(e, h - 60, g, h); x.stroke(); });

  // La cabecera, recortada a su alto
  const [ci, ct] = en(-.24, .84), [cd, cb] = en(.24, .528), todo = q => { x.fillStyle = q; x.fillRect(ci, ct, cd - ci, cb - ct); }; x.save(); x.beginPath(); x.rect(ci, ct, cd - ci, cb - ct); x.clip();
  if (F.tipo === 'avianca') {
    // El borde rojo la rodea toda; adentro, los costados negros acolchados en rombos y el centro rojo
    todo(color); x.save(); caja(en, -.2, .54, .2, .764, .092); x.clip(); todo('#26272b');
    const q = 34; for (const [an, col, o] of [[7, 'rgba(0,0,0,.5)', 0], [2, 'rgba(255,255,255,.13)', 3], [1.3, 'rgba(205,204,200,.5)', 0]]) { x.lineWidth = an; x.strokeStyle = col; x.beginPath(); for (let i = -20; i < 30; i++) { x.moveTo(ci + i * q, ct + o); x.lineTo(ci + i * q + (cb - ct) * .8, cb + o); x.moveTo(ci + i * q + (cb - ct) * .8, ct + o); x.lineTo(ci + i * q, cb + o); } x.stroke(); } x.restore();
    x.lineWidth = 4; x.strokeStyle = 'rgba(0,0,0,.35)'; caja(en, -.2, .54, .2, .764, .092); x.stroke(); x.lineWidth = 1.8; x.strokeStyle = hilo; x.setLineDash([6, 4]); caja(en, -.206, .534, .206, .77, .096); x.stroke(); x.setLineDash([]);
    const [u0] = en(-.106, 0), [u1] = en(.106, 0), g = x.createLinearGradient(u0, 0, u1, 0); g.addColorStop(0, '#9d1020'); g.addColorStop(.1, color); g.addColorStop(.5, '#dc2436'); g.addColorStop(.9, color); g.addColorStop(1, '#9d1020'); x.fillStyle = g; x.fillRect(u0, ct, u1 - u0, cb - ct); for (const u of [u0, u1]) { x.fillStyle = 'rgba(0,0,0,.45)'; x.fillRect(u - 2, ct, 4, cb - ct); } for (const l of [-.1, .1]) raya(en, [[l, .765], [l, .535]], 1.8, hilo, [6, 4]); }
  else if (F.tipo === 'entera') { todo(color); cose(dx => { caja(en, -.198 - dx, .548 - dx, .198 + dx, .762 + dx, .085); x.stroke(); }); }
  else if (F.tipo === 'cojin') { // Un cojín aparte sobre el espaldar, con su filo claro por debajo
    if (F.filo) { const f = [[-.225, .6], [-.19, .572], [0, .562], [.19, .572], [.225, .6]]; raya(en, f, 30, 'rgba(0,0,0,.35)'); raya(en, f, 17, F.filo); } halo(en, -.192, .588, .192, .772, .06, 26, .6); for (const l of [-1, 1]) { raya(en, [[l * .12, .755], [l * .135, .605]], 10, 'rgba(0,0,0,.3)'); raya(en, [[l * .125, .755], [l * .14, .605]], 3, 'rgba(255,255,255,.12)'); } }
  else if (F.tipo === 'lisa') { // Del mismo cuero de la silla: dos costuras paradas, una acostada donde empieza el cuerpo y, si lleva, el filo de arriba
    if (F.color) todo(color); if (F.ribete) { x.save(); caja(en, -.215, .4, .215, .757, .1); x.rect(ci, ct, cd - ci, cb - ct); x.clip('evenodd'); x.fillStyle = F.ribete; x.fillRect(ci, ct, cd - ci, en(0, .7)[1] - ct); x.restore(); }
    raya(en, [[-.24, .545], [.24, .545]], 13, 'rgba(0,0,0,.45)'); raya(en, [[-.24, .555], [.24, .555]], 2, hilo, [7, 4]); for (const l of [-1, 1]) cose(dx => raya2(en, [[l * (.13 + dx), .775], [l * (.142 + dx), .55]])); }
  else if (F.tipo === 'pano') { // La funda de tela: cuelga desde arriba y deja ver el cuero a los lados
    const an = F.ancho || .158; halo(en, -an, .575, an, .9, .012, 20, .55); caja(en, -an, .575, an, .9, .012); x.fillStyle = color; x.fill(); x.save(); x.clip(); x.lineWidth = 1; for (const [a, b, col] of [[4, 0, 'rgba(0,0,0,.09)'], [0, 4, 'rgba(255,255,255,.09)']]) { x.strokeStyle = col; x.beginPath(); for (let i = 0; i < 128; i++) { x.moveTo(a ? ci + i * a : ci, a ? ct : ct + i * b); x.lineTo(a ? ci + i * a : cd, a ? cb : ct + i * b); } x.stroke(); } x.restore(); raya(en, [[.006 - an, .583], [an - .006, .583]], 1.6, 'rgba(0,0,0,.35)', [6, 4]);
    if (F.parche) { const [u0, v0] = en(-.02, .652), [u1, v1] = en(an - .008, .592); x.fillStyle = F.parche; x.fillRect(u0, v0, u1 - u0, v1 - v0); x.fillStyle = '#fff'; x.textAlign = 'center'; x.textBaseline = 'middle'; x.font = '600 20px system-ui,sans-serif'; x.fillText(nombre, (u0 + u1) / 2, (v0 + v1) / 2, (u1 - u0) * .86); } }
  else { // 'banda': el centro de color, cosido, y los costados del mismo cuero de la silla
    halo(en, -.205, .55, .205, .77, .09, 18, .4); const c = en(-.135, 0)[0], d = en(.135, 0)[0], g = x.createLinearGradient(c, 0, d, 0); x.fillStyle = color; x.fillRect(c, ct, d - c, cb - ct); g.addColorStop(0, 'rgba(0,0,0,.35)'); g.addColorStop(.1, 'rgba(0,0,0,0)'); g.addColorStop(.5, 'rgba(255,255,255,.08)'); g.addColorStop(.9, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,.35)'); x.fillStyle = g; x.fillRect(c, ct, d - c, cb - ct); for (const u of [c, d]) { x.fillStyle = 'rgba(0,0,0,.45)'; x.fillRect(u - 2, ct, 4, cb - ct); } for (const l of [-.129, .129, -.141, .141]) raya(en, [[l, .775], [l, .532]], 1.8, hilo, [6, 4]); }
  // La luz del techo le pega arriba; abajo se mete contra el espaldar
  { const [, v0] = en(0, .785), g = x.createLinearGradient(0, v0, 0, cb); g.addColorStop(0, 'rgba(255,255,255,.2)'); g.addColorStop(.3, 'rgba(255,255,255,0)'); g.addColorStop(.7, 'rgba(0,0,0,0)'); g.addColorStop(1, 'rgba(0,0,0,.42)'); x.fillStyle = g; x.fillRect(FRENTE, v0 - 60, 512, cb - v0 + 60); }
  // El grano del cuero: puntos fijos, para que todas las sillas queden iguales al repintar
  for (let i = 0, s = 7; i < 5200; i++) { s = (s * 16807) % 2147483647; const u = 60 + s % 392; s = (s * 16807) % 2147483647; x.fillStyle = i & 1 ? 'rgba(255,255,255,.05)' : 'rgba(0,0,0,.09)'; x.fillRect(FRENTE + u, 92 + s % 270, 2, 2); }
  // El logo, en blanco sobre los colores fuertes y con los suyos sobre la tela clara. Si no hay, o es un cuadro sin transparencia, el nombre
  const oscuro = luz(color) < .6, tinta = oscuro ? '#f7f3ee' : null, pone = (sx, sw, cx, cy, w, alto) => { const [u, v] = en(cx, cy), k = Math.min(w / ESP.x * CORTE / 2 / sw, alto ? alto / .88 * H / logo.height : 9), c = document.createElement('canvas'); c.width = Math.ceil(sw * k); c.height = Math.ceil(logo.height * k); const y = c.getContext('2d'); y.imageSmoothingQuality = 'high'; y.drawImage(logo, sx, 0, sw, logo.height, 0, 0, c.width, c.height); if (tinta) { y.globalCompositeOperation = 'source-in'; y.fillStyle = tinta; y.fillRect(0, 0, c.width, c.height); } x.drawImage(c, u - c.width / 2, v - c.height / 2); };
  if (F.tipo === 'avianca') { if (logo) { pone(0, logo.width * .77, 0, .7, .152); pone(logo.width * .77, logo.width * .23, 0, .608, .05); } }
  else if (F.tipo === 'lisa' ? F.logo : F.tipo !== 'cojin' && F.tipo !== 'entera' && !F.parche) { const chico = F.tipo === 'lisa' ? .5 : F.ancho ? .85 : 1; if (logo && calado(logo)) pone(0, logo.width, 0, .68, .2 * chico, .075 * chico); else if (nombre) { const [u, v] = en(0, .68); let n = 46; x.textAlign = 'center'; x.textBaseline = 'middle'; do x.font = '700 ' + n + 'px system-ui,sans-serif'; while (x.measureText(nombre).width > 215 * chico && (n -= 1) > 12); x.fillStyle = tinta || F.marca || '#23304a'; x.fillText(nombre, u, v); } }
  x.restore(); x.restore();
}
// Qué tan claro es un color, de 0 a 1
const luz = c => { const m = /^#(..)(..)(..)$/.exec(c || ''); return m ? (.3 * parseInt(m[1], 16) + .59 * parseInt(m[2], 16) + .11 * parseInt(m[3], 16)) / 255 : .5; };
const calado = im => { if (im.calado === undefined) { const c = document.createElement('canvas'); c.width = 40; c.height = 20; const y = c.getContext('2d'); y.drawImage(im, 0, 0, 40, 20); const d = y.getImageData(0, 0, 40, 20).data; let n = 0; for (let i = 3; i < d.length; i += 4) if (d[i] < 60) n++; im.calado = n > 80; } return im.calado; };

/* El patrón de cada aerolínea. Aquí solo van las que se miraron en fotos de verdad; las demás salen solas de sus colores
   (datos/aerolineas_3d_plus.json). `silla`: lo que cambia del color de la silla. Para agregar una: fotos con fotos-cabina.bat. */
const tono = (a, b, k) => '#' + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - k) + parseInt(b.slice(i, i + 2), 16) * k).toString(16).padStart(2, '0')).join('');
// Los colores de la silla que se ven en la foto; los de al lado (costados, sombra de la concha) salen de ellos. `concha`: la de las sillas con pantalla.
// `fina: true`: sin pantallas en los de un pasillo (los de dos siempre las llevan)
const silla = (cuero, espalda, mesa, mas) => Object.assign({ cuero, cuero2: tono(cuero, '#0e1016', .28) }, espalda ? { espalda, concha: espalda, espalda2: tono(espalda, '#14171d', .14), mesa: mesa || espalda } : null, mas);
const GRIS = 'rgba(205,205,205,.55)', FUERTE = 'rgba(226,222,212,.75)';
const PATRONES = {
  avianca: { tipo: 'avianca', color: '#d3182b', hilo: 'rgba(232,230,226,.8)', correa: true },                         // A320 del Fenix (2026-12-31)
  ryanair: { tipo: 'entera', color: '#f0be1c', hilo: 'rgba(120,88,0,.7)', cuerpo: 'barras', correa: true, atras: '#f0be1c', silla: { cuero: '#1b2c6b', cuero2: '#16245a', espalda: '#f0be1c', mesa: '#22347a' } },      // el espaldar amarillo con la tarjeta pegada; abajo, azul
  southwest_airlines: { tipo: 'cojin', color: '#2a489f', filo: '#e8eaee', hilo: 'rgba(20,34,90,.8)', cuerpo: 'barras', silla: { cuero: '#2a489f', cuero2: '#25408f', espalda: '#e3e6ea', mesa: '#dfe2e6', piso: '#4a505c', pasillo: '#565d6b' } },      // todo azul, con el filo blanco debajo del cojín
  // Las de abajo, de las fotos que bajó fotos-cabina.bat (2026-12-31). Casi ninguna lleva color en la cabecera: es del mismo cuero
  satena: { tipo: 'lisa', hilo: FUERTE, cuerpo: 'barras', silla: silla('#89847a', '#8f8b82', '#a5a199', { piso: '#262b35', pasillo: '#2f3541' }) },      // el ATR 42, gris arena
  british_airways: { tipo: 'lisa', hilo: FUERTE, silla: silla('#1b2333', '#dedbd6', '#d6d3ce', { fina: true }) },      // azul casi negro con costura clara; concha crema
  lufthansa: { tipo: 'lisa', hilo: GRIS, cuerpo: 'barras', silla: silla('#34383d', '#c4c3bf', '#b9b8b4') },
  klm: { tipo: 'lisa', color: '#18202c', logo: true, hilo: 'rgba(90,130,175,.6)', cuerpo: 'canales', silla: silla('#1f4f86', '#b4afa6', '#a9a49b', { piso: '#33302f', pasillo: '#3d3937', fina: true }) },      // cabecera negra con la corona sobre la silla azul
  aerolineas_argentinas: { tipo: 'pano', color: '#1b78c2', ancho: .11, hilo: GRIS, cuerpo: 'canales', silla: silla('#666a70', '#d3d5d6', '#c6c8ca') },      // funda azul angosta sobre tela gris
  air_greenland: { tipo: 'pano', color: '#e9e8e4', parche: '#c8303a', hilo: GRIS, cuerpo: 'canales', silla: silla('#41444b') },      // la funda blanca con el parche rojo en la esquina
  air_canada: { tipo: 'lisa', hilo: GRIS, silla: silla('#26292e', '#c9c8c4', '#bebdb9') },
  united_airlines: { tipo: 'lisa', hilo: GRIS, cuerpo: 'barras', silla: silla('#27335a', '#c6c7cc', '#babbc1') },
  copa_airlines: { tipo: 'lisa', hilo: GRIS, silla: silla('#23262d') },      // la única foto está oscura: la concha no se ve y se queda la de antes
  aeromexico: { tipo: 'lisa', hilo: GRIS, silla: silla('#2a2d37', '#dfe0e0', '#d3d4d5') },
  american_airlines: { tipo: 'lisa', ribete: '#a3262e', hilo: GRIS, cuerpo: 'curva', silla: silla('#2c2d32', '#93949a', '#a3a4a9') },      // el filo rojo de arriba
  turkish_airlines: { tipo: 'entera', color: '#a51d2b', hilo: 'rgba(90,8,16,.7)', atras: '#a51d2b', silla: silla('#a51d2b', '#54565c', '#6a6c72') },      // roja, con la concha gris oscura
  air_france: { tipo: 'pano', color: '#e8e5df', ancho: .12, hilo: GRIS, cuerpo: 'canales', silla: silla('#30323c', '#585a62', '#a9a9ad', { fina: true }) },
  delta_air_lines: { tipo: 'lisa', hilo: GRIS, cuerpo: 'barras', silla: silla('#1e2c47', '#d2d6da', '#c5c9ce') },
  iberia: { tipo: 'pano', color: '#e6e2df', ancho: .12, hilo: GRIS, cuerpo: 'canales', silla: silla('#665b60', '#dadad8', '#cdcdcb', { fina: true }) } };      // tela topo con la funda blanca
const patron = (A, slug) => { const p = PATRONES[slug]; if (p) return p; const c = A.costura || [.8, .8, .78], h = 'rgba(' + c.map(v => Math.round(Math.min(1, v * .7 + .3) * 255)).join() + ',.75)', tela = /tela/.test(A.material || '') || A.cabeceraTipo === 'antimacassar_tela';
  return { tipo: tela ? 'pano' : 'banda', color: tela && !A.cabeceraTipo ? '#ece8df' : A.borde || A.marca, marca: A.marca, hilo: h, cuerpo: tela ? 'canales' : A.bajoCosto ? 'barras' : 'curva' }; };
const API = { PATRONES, patron, ESP, MESA, MURO, W, H, CORTE, FRENTE, ALTO, enFrente, enMuro, avisos, enEsp, enMesa, pintar };
raiz.Pintura = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
