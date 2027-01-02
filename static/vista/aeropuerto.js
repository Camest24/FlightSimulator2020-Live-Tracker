/* aeropuerto.js — El aeropuerto de cerca, para la vista de pasajero (solo con el vuelo real).

   La foto satelital sirve desde el aire, pero parado en la plataforma es una mancha. Aquí se dibuja encima
   lo que el juego sabe de ese aeropuerto (server/planos.py, `planta`): pavimento, pistas con sus marcas y
   números, líneas de rodaje, puntos de espera, luces de noche y aviones parqueados en los puestos.
   Los aviones parqueados son de adorno: el juego no dice cuáles hay. Los edificios sí son los reales, con su contorno de
   OpenStreetMap (server/edificios.py); la altura que el mapa no trae se calcula por el tipo.

   Para que no cueste: todo el piso es UNA malla y las marcas las pinta la tarjeta; de lejos se desvanece y
   queda la foto; solo existen los dos aeropuertos más cercanos y nada a más de 7 km. */
(function (raiz) {
'use strict';
const CERCA = 7, SUELTA = 13;                        // km al contorno: se arma y se borra
// Tipos de piso (atributo `tp`). `q` lleva medidas en metros; qué es cada una depende del tipo
const HORMIGON = 0, ASFALTO = 1, CALLE = 2, PISTA = 3, LINEA = 4, NUMERO = 5, PUESTO = 6;

/* El juego trae como losas hasta las carreteras de afuera, y todo esto se pinta a la altura de la pista: desde abajo del morro se veía
   una raya gris cruzando el cielo. `cerco`: el contorno del aeropuerto en metros, que es convexo; pasando MARGEN ya no hay plano */
const MARGEN = 25;
function alRas(d, cerco) {
  if (!cerco || cerco.length < 3) return d;
  let ar = 0; cerco.forEach((p, i) => { const s = cerco[(i + 1) % cerco.length]; ar += p[0] * s[1] - s[0] * p[1]; }); const g = ar < 0 ? -1 : 1, lados = [];
  cerco.forEach((p, i) => { const s = cerco[(i + 1) % cerco.length], dx = s[0] - p[0], dz = s[1] - p[1], L = Math.hypot(dx, dz); if (L > .01) { const a = -dz / L * g, b = dx / L * g; lados.push(q => a * (q[0] - p[0]) + b * (q[1] - p[1]) + MARGEN); } });
  const corte = (p, s, u, v) => { const k = u / (u - v); return [p[0] + (s[0] - p[0]) * k, p[1] + (s[1] - p[1]) * k]; };
  const losas = d.losas.map(([as, c]) => { let P = []; for (let i = 0; i < c.length; i += 2) P.push([c[i], c[i + 1]]);
    for (const f of lados) { const r = []; P.forEach((p, i) => { const s = P[(i + 1) % P.length], u = f(p), v = f(s); if (u >= 0) r.push(p); if (u >= 0 !== v >= 0) r.push(corte(p, s, u, v)); }); P = r; if (P.length < 3) return null; } return [as, P.flat()]; }).filter(Boolean);
  const calles = d.calles.map(c => { let a = [c[0], c[1]], b = [c[2], c[3]]; for (const f of lados) { const u = f(a), v = f(b); if (u < 0 && v < 0) return null; if (u < 0) a = corte(a, b, u, v); else if (v < 0) b = corte(a, b, u, v); } return [...a, ...b, ...c.slice(4)]; }).filter(Boolean);
  return { ...d, losas, calles };
}

// Todo el piso en listas planas, en el orden en que se pinta: lo último queda encima
function armarPiso(d, triangular) {
  const P = [], Q = [], K = [], I = [];
  const v = (x, z, q, t) => { P.push(x / 1000, 0, z / 1000); Q.push(...q); K.push(t); return K.length - 1; };
  const cinta = (a, b, h, q, t) => {                 // cinta de a hasta b con medio ancho h; `q(largo, lado)` da las medidas. En tramos, por la curva de la Tierra
    const dx = b[0] - a[0], dz = b[1] - a[1], L = Math.hypot(dx, dz); if (L < .05) return; const ux = dx / L, uz = dz / L, n = Math.max(1, Math.ceil(L / 150)); let p = null;
    for (let i = 0; i <= n; i++) { const s = L * i / n, x = a[0] + ux * s, z = a[1] + uz * s, c = [v(x + uz * h, z - ux * h, q(s, -h), t), v(x - uz * h, z + ux * h, q(s, h), t)]; if (p) I.push(p[0], p[1], c[0], c[0], p[1], c[1]); p = c; } };
  const disco = (x, z, r, q, t, n = 10) => { const c = v(x, z, q(0, 0), t); for (let i = 0; i < n; i++) { const a = i / n * 6.28319; v(x + Math.cos(a) * r, z + Math.sin(a) * r, q(Math.cos(a), Math.sin(a)), t); I.push(c, c + 1 + (i + 1) % n, c + 1 + i); } };
  for (const [as, c] of d.losas) { const o = K.length, pts = []; for (let i = 0; i < c.length; i += 2) pts.push([c[i], c[i + 1]]); if (pts.length > 3 && pts[0][0] === pts[pts.length - 1][0] && pts[0][1] === pts[pts.length - 1][1]) pts.pop(); if (pts.length < 3) continue;
    pts.forEach(p => v(p[0], p[1], [0, 0, 0, 0], as ? ASFALTO : HORMIGON)); for (const f of triangular(pts)) I.push(o + f[0], o + f[1], o + f[2]); }
  for (const [x, z, , r] of d.puestos) disco(x, z, r * 1.25, (a, b) => [a, b, 0, 0], PUESTO, 14);
  const calles = d.calles.filter(c => c[4] > 0), nudos = new Set();
  for (const c of calles) { const h = c[4] / 2 + 1.5; cinta([c[0], c[1]], [c[2], c[3]], h, (s, l) => [s, l, h, 0], CALLE); for (const [x, z] of [[c[0], c[1]], [c[2], c[3]]]) { const k = Math.round(x) + ',' + Math.round(z); if (!nudos.has(k)) { nudos.add(k); disco(x, z, h, (a, b) => [0, Math.hypot(a, b) * h, h, 0], CALLE); } } }
  nudos.clear();
  for (const c of d.calles) { cinta([c[0], c[1]], [c[2], c[3]], .9, (s, l) => [s, l, .16, 0], LINEA); { const k = Math.round(c[2]) + ',' + Math.round(c[3]); if (!nudos.has(k)) { nudos.add(k); disco(c[2], c[3], .165, () => [0, 0, .16, 0], LINEA, 6); } }      // el disco tapa la muesca de los dobleces
   
    if (c[5]) { const a = c[5] === 1, x = a ? c[0] : c[2], z = a ? c[1] : c[3], L = Math.hypot(c[2] - c[0], c[3] - c[1]) || 1, ux = (c[2] - c[0]) / L, uz = (c[3] - c[1]) / L;      // espera antes de la pista: dos rayas de lado a lado
      for (const o of [-.7, .7]) cinta([x + ux * o + uz * 11, z + uz * o - ux * 11], [x + ux * o - uz * 11, z + uz * o + ux * 11], .8, (s, l) => [s, l, .2, 0], LINEA); } }
  d.pistas.forEach((r, i) => { const [a, b] = r.cab, L = Math.hypot(b.p[0] - a.p[0], b.p[1] - a.p[1]); if (L < 60) return; const h = r.w / 2 + 3, util = L - a.corr - b.corr;
    cinta(a.p, b.p, h, (s, l) => [s - a.corr, l, util, r.w], PISTA);
    const ux = (b.p[0] - a.p[0]) / L, uz = (b.p[1] - a.p[1]) / L, t = Math.min(9, r.w * .28);
    [[a, ux, uz], [b, -ux, -uz]].forEach(([c, x, z], k) => { const n = i * 2 + k; if (n > 15) return; const ox = c.p[0] + x * (c.corr + 54), oz = c.p[1] + z * (c.corr + 54), u0 = (n % 4) / 4, v0 = (n >> 2) / 4;
      const e = [[-1, 1], [1, 1], [1, -1], [-1, -1]].map(([l, f]) => v(ox + x * f * t - z * l * t, oz + z * f * t + x * l * t, [u0 + (l + 1) / 8, v0 + (1 - f) / 8, 0, 0], NUMERO)); I.push(e[0], e[2], e[1], e[0], e[3], e[2]); }); });
  return { P, Q, K, I };
}

// Luces de noche: [x, z, color] en metros. Borde de pista cada 60 m (ámbar al final), umbrales, aproximación y rodaje azul. Las de
// aproximación quedan fuera de lo plano y llevan además el centro de su fila: la fila entera va a la altura del suelo que hay ahí
function luces(d, tope = 9000) {
  const l = [], BL = [1, .93, .8], AM = [1, .7, .25], VE = [.2, 1, .45], RO = [1, .15, .1], AZ = [.15, .35, 1];
  for (const r of d.pistas) { const [a, b] = r.cab, L = Math.hypot(b.p[0] - a.p[0], b.p[1] - a.p[1]); if (!r.luz || L < 60) continue; const ux = (b.p[0] - a.p[0]) / L, uz = (b.p[1] - a.p[1]) / L, h = r.w / 2 + 1.5, n = Math.round(L / 60);
    for (let i = 0; i <= n; i++) for (const s of [-1, 1]) { const k = L * i / n; l.push([a.p[0] + ux * k + uz * h * s, a.p[1] + uz * k - ux * h * s, L > 1500 && Math.min(k, L - k) < 600 && i % 2 ? AM : BL]); }
    for (const [c, x, z] of [[a, ux, uz], [b, -ux, -uz]]) { for (let i = -5; i <= 5; i++) { const o = i / 5 * r.w / 2; l.push([c.p[0] + x * c.corr + z * o, c.p[1] + z * c.corr - x * o, VE], [c.p[0] - x * 2 + z * o, c.p[1] - z * 2 - x * o, RO]); }
      if (c.als) for (let k = 30; k <= 900; k += 30) for (const o of k === 300 ? [-12, -9, -6, -3, 0, 3, 6, 9, 12] : [-1.5, 0, 1.5]) l.push([c.p[0] - x * (k - c.corr) + z * o, c.p[1] - z * (k - c.corr) - x * o, BL, ...(k > c.corr + 5 ? [c.p[0] - x * (k - c.corr), c.p[1] - z * (k - c.corr)] : [])]); } }
  for (const c of d.calles) { if (!c[4] || c[4] > 24) continue; const L = Math.hypot(c[2] - c[0], c[3] - c[1]), h = c[4] / 2 + 1; if (L < 12) continue; const ux = (c[2] - c[0]) / L, uz = (c[3] - c[1]) / L, n = Math.max(1, Math.round(L / 45));
    for (let i = 0; i < n && l.length < tope; i++) for (const s of [-1, 1]) { const k = L * (i + .5) / n; l.push([c[0] + ux * k + uz * h * s, c[1] + uz * k - ux * h * s, AZ]); } }
  return l;
}
// Las filas de aproximación, cada una con sus luces, para apoyarlas juntas: en la vida real cada barra va a nivel
function filasDe(l) {
  const m = new Map(); l.forEach((p, i) => { if (p.length < 5) return; const k = p[3].toFixed(1) + ',' + p[4].toFixed(1); if (!m.has(k)) m.set(k, { x: p[3], z: p[4], y: 0, l: [] }); m.get(k).l.push(i); }); return [...m.values()];
}
// A qué altura va una fila, en metros desde la pista. `h`: el suelo ahí, o null si no ha llegado
const ENTERRADA = -3000, alturaLuz = h => (h === null ? ENTERRADA : h + .6);
// Los edificios, en una sola malla: `l` es [[tipo, alto, [x, z, ...]], ...] en metros. Cada punto lleva `q`: en las paredes,
// metros a lo largo y hacia arriba; en los techos, dónde está. Después el alto, y el tipo con la semilla de su color (+100: techo)
const GENERAL = 0, TERMINAL = 1, HANGAR = 2, TORRE = 3, VIVERO = 4, PASARELA = 5, HUNDE = 9, ALERO = 1.1, FAJA = 1.5;
// El contorno corrido hacia afuera `m` metros, para el alero (en las puntas muy cerradas se recorta: si no, salían agujas)
function afueraDe(pts, m) {
  const n = pts.length, nor = pts.map((p, i) => { const s = pts[(i + 1) % n], L = Math.hypot(s[0] - p[0], s[1] - p[1]) || 1; return [(s[1] - p[1]) / L, -(s[0] - p[0]) / L]; });
  return pts.map((p, i) => { const a = nor[(i + n - 1) % n], b = nor[i], x = a[0] + b[0], z = a[1] + b[1], k = m * Math.min(2, 2 / Math.max(.3, x * x + z * z)); return [p[0] + x * k, p[1] + z * k]; });
}
// El punto de la pared de una terminal más cercano a `q`: [distancia, x, z]
function paredCerca(l, q) {
  let r = null;
  for (const [tipo, , c] of l) if (tipo === TERMINAL) for (let i = 0; i < c.length; i += 2) { const j = (i + 2) % c.length, dx = c[j] - c[i], dz = c[j + 1] - c[i + 1], t = Math.max(0, Math.min(1, ((q[0] - c[i]) * dx + (q[1] - c[i + 1]) * dz) / (dx * dx + dz * dz || 1))), x = c[i] + t * dx, z = c[i + 1] + t * dz, h = Math.hypot(q[0] - x, q[1] - z); if (!r || h < r[0]) r = [h, x, z]; }
  return r;
}
// Las pasarelas: el juego dice qué puestos son de puerta (`p[4]`) y el mapa dónde está la terminal; van de la puerta de adelante a
// la pared, y quedan a un par de metros del avión. [x de la punta, z, altura de la puerta, x de la pared, z]
function pasarelas(l, puestos) {
  const r = [];
  for (const p of puestos || []) { if (!p[4] || p[3] < 14) continue; const e = Math.max(.6, Math.min(1.75, p[3] / 21)), h = p[2] * Math.PI / 180, c = Math.cos(h), s = Math.sin(h), en = (x, z) => [p[0] + x * c - z * s, p[1] + x * s + z * c], a = en(-2 * e - 2.2, -12.5 * e), w = paredCerca(l, en(-2 * e - 9, -12.5 * e - 9)); if (w && w[0] < 46 && Math.hypot(w[1] - a[0], w[2] - a[1]) > 8) r.push([a[0], a[1], 3.1 * e, w[1], w[2]]); }
  return r;
}
function armarEdificios(l, triangular, puestos) {
  const P = [], N = [], Q = [], I = [], E = [], v = (x, y, z, n, q) => { P.push(x / 1000, y / 1000, z / 1000); N.push(...n); Q.push(...q); return P.length / 3 - 1; };      // E: dónde empieza y termina cada edificio, para asentarlo
  const pared = (p, s, b0, b1, t0, t1, H, id, u) => { const dx = s[0] - p[0], dz = s[1] - p[1], L = Math.hypot(dx, dz); if (L < .05) return 0; const n = [dz / L, 0, -dx / L], a = v(p[0], b0, p[1], n, [u, b0, H, id]), b = v(s[0], b1, s[1], n, [u + L, b1, H, id]), d = v(s[0], t1, s[1], n, [u + L, t1, H, id]), e = v(p[0], t0, p[1], n, [u, t0, H, id]); I.push(a, d, b, a, e, d); return L; };
  for (const [tipo, H, c] of l) {
    let pts = []; for (let i = 0; i < c.length; i += 2) pts.push([c[i], c[i + 1]]); if (pts.length < 3) continue; const ini = P.length / 3;
    let ar = 0; pts.forEach((p, i) => { const s = pts[(i + 1) % pts.length]; ar += p[0] * s[1] - s[0] * p[1]; }); if (ar < 0) pts.reverse();
    const id = tipo * 2 + Math.floor(Math.abs(Math.sin(pts[0][0] * 1.37 + pts[0][1] * 2.11) * 4375.85) % 1 * 62) / 64, n = pts.length; let u = 0;
    // Las paredes siguen bajo tierra: donde el piso no es del todo plano no pueden quedar en el aire
    pts.forEach((p, i) => { u += pared(p, pts[(i + 1) % n], -HUNDE, -HUNDE, H, H, H, id, u); });
    // La terminal termina en un alero: sin él era una caja
    let te = pts; if (tipo === TERMINAL && H > 7) { te = afueraDe(pts, ALERO); u = 0; te.forEach((p, i) => { const s = te[(i + 1) % n], a = pts[i], b = pts[(i + 1) % n], y = H - FAJA; u += pared(p, s, y, y, H, H, H, id, u); const k = [p, s, b, a].map(q => v(q[0], y, q[1], [0, -1, 0], [0, y - .3, H, id])); I.push(k[0], k[1], k[2], k[0], k[2], k[3]); }); }
    const o = P.length / 3; for (const p of te) v(p[0], H, p[1], [0, 1, 0], [p[0], p[1], H, id + 100]); for (const f of triangular(pts)) I.push(o + f[0], o + f[1], o + f[2]); E.push({ ini, fin: P.length / 3, pts, H, tipo });
  }
  for (const [x, z, y, X, Z] of pasarelas(l, puestos)) { const L = Math.hypot(X - x, Z - z), dx = (X - x) / L, dz = (Z - z) / L, id = PASARELA * 2 + .5;
    const caja = (a, b, m, y0, y1, h) => { const A = [[x + dx * a + dz * m, z + dz * a - dx * m], [x + dx * b + dz * m, z + dz * b - dx * m], [x + dx * b - dz * m, z + dz * b + dx * m], [x + dx * a - dz * m, z + dz * a + dx * m]], B = [y0, y1, y1, y0]; A.forEach((p, i) => pared(p, A[(i + 1) % 4], B[i], B[(i + 1) % 4], B[i] + h, B[(i + 1) % 4] + h, 3, id, 0)); const t = A.map((p, i) => v(p[0], B[i] + h, p[1], [0, 1, 0], [p[0], p[1], 3, id + 100])), f = A.map((p, i) => v(p[0], B[i], p[1], [0, -1, 0], [0, .2, 3, id])); I.push(t[0], t[1], t[2], t[0], t[2], t[3], f[0], f[2], f[1], f[0], f[3], f[2]); };
    const y1 = 4.6, en = a => y + (y1 - y) * a / L; caja(-1.4, 2.4, 2.1, y - .2, y - .2, 3.1); caja(2.4, L + .6, 1.45, en(2.4), y1, 2.7); caja(L * .28, L * .28 + 1, 1.5, -HUNDE, -HUNDE, HUNDE + en(L * .28)); caja(L - 3.2, L - .4, 1.9, -HUNDE, -HUNDE, HUNDE + y1 + 3); }
  return { P, N, Q, I, E };
}
/* El aeropuerto es plano, pero lo de alrededor no: en Pereira las casas de la barranca quedaban 40 m en el aire. `h`: metros del suelo bajo
   cada esquina, contados desde la pista. Contesta cuánto sube o baja el edificio y cuánto más hondas van sus paredes. El que pisa la
   plataforma no se mueve: la terminal tiene que seguir a la altura de sus pasarelas */
function asentar(h, H, tipo) {
  const lo = Math.min(...h), hi = Math.max(...h), planas = h.filter(v => Math.abs(v) < .6).length, quieto = tipo === TERMINAL ? planas > 0 : planas * 2 >= h.length;
  const base = quieto ? 0 : Math.max(h.reduce((a, v) => a + v, 0) / h.length, hi - H * .7);
  return [base, Math.max(0, base - lo - HUNDE + 3)];
}
// Qué puestos salen ocupados: siempre los mismos por aeropuerto, y nunca los de avioneta
const ocupados = d => d.puestos.filter((p, i) => p[3] >= 14 && (Math.abs(Math.sin(p[0] * 12.99 + p[1] * 78.23 + i) * 43758.5) % 1) < (p[4] ? .6 : .3));

function crear({ T, U, CIELO, afuera, mundo }) {
  const hechos = new Map(), yo = { hay: 0 };
  const NIEBLA = 'float h=max(1.-exp(-pow(L/bruma,1.35)),smoothstep(40.,56.,L));';
  const PISO = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, extensions: { derivatives: true }, uniforms: Object.assign({ letras: { value: null } }, U),
    // Se levanta un poco más cuanto más lejos: de lejos la tarjeta no distingue 4 cm y el piso parpadeaba con la foto
    vertexShader: 'attribute vec4 q;attribute float tp;varying vec3 w;varying vec2 m;varying vec4 Q;varying float t0;void main(){vec3 p=position;m=p.xz*1000.;Q=q;t0=tp;w=(modelMatrix*vec4(p,1.)).xyz;vec2 k=w.xz-cameraPosition.xz;float d2=dot(k,k),a=.00004+.0007*sqrt(d2)-d2/12742.;w.y+=a;p.y+=a;gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);}',
    fragmentShader: CIELO + `uniform sampler2D letras;varying vec3 w;varying vec2 m;varying vec4 Q;varying float t0;
float cj(float x,float a,float b,float f){return clamp((x-a)/f+.5,0.,1.)*clamp((b-x)/f+.5,0.,1.);}
float marcas(float a,float v,float W,float f,float g){float y=abs(v),c=cj(a,6.,36.,f)*cj(y,1.2,W*.5-2.,g)*mix(.5,cj(fract(y/3.6),.25,.75,g/3.6),step(g,2.4));
 c=max(c,cj(a,150.,172.5,f)*(cj(y,9.,10.8,g)+cj(y,12.3,14.1,g)+cj(y,15.6,17.4,g)));c=max(c,cj(a,300.,345.,f)*cj(y,9.,17.,g));c=max(c,cj(a,450.,472.5,f)*(cj(y,9.,10.8,g)+cj(y,12.3,14.1,g)));c=max(c,cj(a,600.,622.5,f)*cj(y,9.,10.8,g));return c;}
void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L;float cerca=1.-smoothstep(.2,1.5,L),lejos=1.-smoothstep(1.5,6.,L);if(lejos<.004)discard;
 float g1=fb(m*.85),g2=fb(m*.045+3.),fx=max(length(vec2(dFdx(m.x),dFdy(m.x))),length(vec2(dFdx(m.y),dFdy(m.y))));
 vec3 asf=vec3(.41,.41,.415)*(.72+.34*g2+.3*(g1-.5)*exp(-L*7.)),hor=vec3(.6,.59,.555)*(.76+.3*g2+.16*(g1-.5)*exp(-L*7.));
 vec2 j=abs(fract(m/7.5)-.5)*7.5;hor*=1.-.3*(1.-smoothstep(.02,.02+fx,3.75-max(j.x,j.y)))*(1.-smoothstep(.1,1.2,fx));
 vec3 b=asf;float a=0.;
 if(t0<.5){b=hor;a=mix(.12,.94,cerca);}else if(t0<1.5)a=mix(.12,.94,cerca);
 else if(t0<2.5){float y=abs(Q.y);a=mix(.1,.95,cerca)*smoothstep(Q.z,Q.z-2.2,y);b*=1.-.12*smoothstep(5.,2.,abs(y-4.));}
 else if(t0<3.5){float f=max(fwidth(Q.x),.02),g=max(fwidth(Q.y),.02),y=abs(Q.y),e=min(Q.x,Q.z-Q.x);b*=.82;b*=1.-.42*smoothstep(9.,2.,y)*smoothstep(90.,260.,e)*smoothstep(800.,420.,e);
  float c=cj(y,Q.w*.5-1.5,Q.w*.5-.6,g)*step(0.,e+60.);c=max(c,cj(y,-.5,.45,g)*step(84.,e)*cj(fract((Q.x-84.)/50.),0.,.6,f/50.));if(Q.z>1500.)c=max(c,marcas(e,Q.y,Q.w,f,g));else c=max(c,cj(e,6.,30.,f)*cj(y,1.2,Q.w*.5-2.,g)*mix(.5,cj(fract(y/3.6),.25,.75,g/3.6),step(g,2.4)));
  c*=.72+.28*smoothstep(.32,.5,g1);b=mix(b,vec3(.86,.86,.84),min(c,1.)*.92);a=max(mix(.12,.97,cerca)*smoothstep(Q.w*.5+3.,Q.w*.5+.6,y),min(c,1.)*lejos*.8);}
 else if(t0<4.5){float f=max(fwidth(Q.y),.004);a=clamp((Q.z-abs(Q.y))/f+.5,0.,1.)*min(1.,2.*Q.z/f*1.6)*(1.-smoothstep(.5,1.6,L))*.95;b=vec3(.88,.66,.09)*(.78+.3*g1);}
 else if(t0<5.5){a=texture2D(letras,Q.xy).r*lejos*.9;b=vec3(.86,.86,.84);}
 else{float r=length(Q.xy);b=mix(hor,asf,.35);b*=1.-.3*smoothstep(.35,.05,r)*g2;a=.8*cerca*smoothstep(1.,.72,r);}
 if(a<.01)discard;float nub=smoothstep(.5,.72,fb(w.xz*.23+sol.xz*2.))*.42*(1.-noche);
 vec3 c=b*(cAmb+cSol*max(sol.y,0.)*1.05*(1.-nub))*(1.-.25*noche);if(t0<1.5||t0>5.5)c+=noche*b*vec3(1.,.8,.55)*.3;else c+=noche*b*vec3(1.,.87,.68)*.16;if(noche>.02)c+=noche*b*faros(w);
  gl_FragColor=vec4(niebla(c,d,L,w.y),a*lejos);}` }));
  const LUZ = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, uniforms: Object.assign({ alto: { value: 800 } }, U),
    vertexShader: 'uniform float alto,noche;attribute vec3 cl;varying vec3 c;varying float a;void main(){vec3 p=position;vec3 w=(modelMatrix*vec4(p,1.)).xyz;vec2 k=w.xz-cameraPosition.xz;float d2=dot(k,k);p.y+=.0004+.0007*sqrt(d2)-d2/12742.;gl_Position=projectionMatrix*modelViewMatrix*vec4(p,1.);float L=max(gl_Position.w,.001);c=cl;a=noche*exp(-L/9.)*1.25*mix(1.,exp(-L/1.1),step(cl.r*2.,cl.b));float le=smoothstep(.4,2.2,L);gl_PointSize=clamp(alto*.0022/L,alto*mix(.0085,.0046,le),alto*.03);}',
    fragmentShader: 'varying vec3 c;varying float a;void main(){float r=length(gl_PointCoord-.5)*2.;float k=exp(-r*r*7.)*1.5+exp(-r*r*30.);gl_FragColor=vec4(c*k*a,1.);}' }));
  const AVION = afuera(new T.ShaderMaterial({ side: T.DoubleSide, uniforms: U,
    vertexShader: 'attribute vec3 cl;varying vec3 w,n,c;void main(){vec4 q=instanceMatrix*vec4(position,1.);w=(modelMatrix*q).xyz;n=normalize(mat3(instanceMatrix)*normal);c=cl.r<0.?instanceColor:cl;vec2 k=w.xz-cameraPosition.xz;q.y-=dot(k,k)/12742.;gl_Position=projectionMatrix*modelViewMatrix*q;}',
    fragmentShader: CIELO + `varying vec3 w,n,c;void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L,N=normalize(n);if(dot(N,d)>0.)N=-N;vec3 o=c*(cAmb*(1.15+.4*N.y)+cSol*max(dot(N,sol),0.)*.95)*(1.-.1*noche)+noche*c*vec3(1.,.8,.55)*.22;  gl_FragColor=vec4(niebla(o,d,L,w.y),1.);}` }));
  AVION.defines = { USE_INSTANCING_COLOR: '' };
  // La sombra es el mismo avión aplastado contra el piso en la dirección del sol: exacta a cualquier hora y casi
  // gratis (nada de mapas de sombra). Las piezas se enciman; el esténcil deja pasar solo la primera, o saldría a parches
  const SOMBRA = afuera(new T.ShaderMaterial({ transparent: true, depthWrite: false, side: T.DoubleSide, uniforms: Object.assign({ fuerza: { value: 1 } }, U),
    vertexShader: 'uniform vec3 sol;varying vec3 w;void main(){vec4 q=instanceMatrix*vec4(position,1.);q.xz-=sol.xz/max(sol.y,.09)*max(q.y,0.);w=(modelMatrix*vec4(q.x,0.,q.z,1.)).xyz;vec2 k=w.xz-cameraPosition.xz;float d2=dot(k,k);q.y=.0001+.0008*sqrt(d2)-d2/12742.;gl_Position=projectionMatrix*modelViewMatrix*q;}',
    fragmentShader: CIELO + `uniform float fuerza;varying vec3 w;void main(){float L=length(w-cameraPosition),s=cSol.g*max(sol.y,0.)*1.05;${NIEBLA}gl_FragColor=vec4(cAmb*.12,s/(s+cAmb.g)*.86*fuerza*(1.-noche)*(1.-clamp(h,0.,1.)));}` }));
  // Cada punto se oscurece una sola vez. La marca es un bit propio (4): la cabina usa el 1 y el ala el 2, y al invertirlos todos
  // las nubes y la niebla creían que ahí había avión y no se pintaban (los edificios salían por encima de las nubes, 2026-12-31)
  SOMBRA.stencilRef = 0; SOMBRA.stencilFunc = T.EqualStencilFunc; SOMBRA.stencilFuncMask = 7; SOMBRA.stencilZPass = T.InvertStencilOp; SOMBRA.stencilWriteMask = 4;
  const soltarBit = r => r.state.buffers.stencil.setMask(255);      // si no, el siguiente borrado solo limpia ese bit

  // Los edificios. La terminal es de vidrio y refleja el cielo; de noche se prenden las ventanas
  const EDIF = afuera(new T.ShaderMaterial({ side: T.DoubleSide, extensions: { derivatives: true }, uniforms: U,
    vertexShader: 'attribute vec4 q;attribute vec2 b;varying vec3 w,n;varying vec4 Q;void main(){vec4 p=vec4(position,1.);Q=q;float hondo=step(Q.y,-8.)*step(Q.w,99.)*b.y;Q.y-=hondo*1000.;p.y+=b.x-hondo;n=normal;w=(modelMatrix*p).xyz;vec2 k=w.xz-cameraPosition.xz;p.y-=dot(k,k)/12742.;gl_Position=projectionMatrix*modelViewMatrix*p;}',
    fragmentShader: CIELO + `varying vec3 w,n;varying vec4 Q;
float ra(float x,float a,float b,float f){return clamp((x-a)/f+.5,0.,1.)*clamp((b-x)/f+.5,0.,1.);}
// Una raya de ancho h cada p metros; de lejos se vuelve su promedio y no titila
float raya(float x,float p,float h,float f){return mix(ra(fract(x/p)*p,0.,h,f),h/p,smoothstep(.25,.7,f/p));}
void main(){vec3 v=w-cameraPosition;float L=length(v);vec3 d=v/L,N=normalize(n);if(dot(N,d)>0.)N=-N;float te=step(100.,Q.w),k=Q.w-100.*te,ti=floor(k*.5+.005),se=floor((k-2.*ti)*64.+.5)/64.,H=Q.z;vec3 b,pa=vec3(0.);float vi=0.,lu=0.,som=1.;
 if(te>.5){float gx=max(fwidth(Q.x),fwidth(Q.y)),r=1.-smoothstep(.4,2.4,gx),g=fb(Q.xy*.09+se*9.),g2=fb(Q.xy*.7+se*3.);
  b=ti>4.5?vec3(.66,.67,.68):ti>3.5?vec3(.72,.74,.72):ti>.5?vec3(.6,.61,.61):se>.72?vec3(.47,.31,.24):mix(vec3(.47,.46,.45),vec3(.66,.65,.62),fract(se*7.3));
  b*=(.74+.36*g+.14*g2)*(1.-.1*r*raya(Q.x,ti>1.5&&ti<2.5?1.2:6.,.14,max(fwidth(Q.x),.02)));
  // Los aires acondicionados y los ductos del techo, con su sombra
  if(ti<2.5&&H>7.5){vec2 q=Q.xy/11.,i=floor(q),f=(fract(q)-.5)*11.;float h=az(i+se*50.);if(h>.66){vec2 m=vec2(1.+2.*az(i+7.),.9+1.3*az(i+3.)),o=(vec2(az(i+1.),az(i+5.))-.5)*4.,a=abs(f-o)-m,c=abs(f-o-vec2(.7,.6))-m;float fw=max(gx,.05),e=1.-smoothstep(-fw,fw,max(a.x,a.y)),x=1.-smoothstep(-fw,fw*2.,max(c.x,c.y));b=mix(b*(1.-.4*x),vec3(.78,.79,.79)*(.85+.15*h),e);}}}
 else{float x=Q.x,y=Q.y,f=max(fwidth(x),.02),g=max(fwidth(y),.02),de=1.-smoothstep(.8,2.6,max(f,g)),mu=fb(vec2(x*.13,y*.3)+se*20.),ch=fb(vec2(x*1.3,y*.06)+se*7.);b=(se<.4?vec3(.69,.66,.6):se<.75?vec3(.6,.57,.52):vec3(.74,.73,.71))*(.84+.3*mu);
  if(ti<.5){float pi=floor(y/3.4),py=y-pi*3.4,px=fract(x/3.2)*3.2,c=ra(px,.7,2.5,f)*ra(py,1.,2.4,g);vi=mix(.23,c,de)*step(0.,y)*step(y,H-.9)*step(5.5,H);lu=mix(.35,step(.62,az(vec2(floor(x/3.2),pi)+se*40.)),de);b*=1.-.25*de*ra(px,.6,2.6,f)*ra(py,.86,1.,g);som=1.-.45*de*c*smoothstep(2.05,2.4,py);}
  else if(ti<1.5){          // la terminal: abajo, concreto con portones para las maletas; arriba, vidrio con piso y perfiles delgados; y su alero
   float bajo=H>8.?4.3:.6,al=step(H-${FAJA.toFixed(1)}-.02,y),z=y-bajo,pi=floor(z/4.5),pz=z-pi*4.5,cel=floor(x/7.8),cx=fract(x/7.8)*7.8;b=vec3(.62,.61,.585)*(.82+.3*mu);
   if(al>.5){b=vec3(.74,.745,.75)*(.95+.07*mu)*(1.-.12*raya(x,3.9,.05,f));}
   else if(z<0.){float po=step(.42,az(vec2(cel,se*30.)))*ra(cx,1.4,6.,f)*ra(y,-9.,3.5,g),hu=step(.8,az(vec2(cel,se*30.)));b=mix(b*(1.-.1*raya(x,7.8,.12,f)),mix(vec3(.47,.48,.49)*(1.-.16*raya(y,.42,.1,g)),vec3(.07,.07,.075),hu),po);som=mix(1.,.72,smoothstep(1.4,0.,-z));}
   else{float mx=raya(x,1.5,.07,f),mg=raya(x,7.8,.34,f),tr=raya(pz-2.75,4.5,.06,g),an=ra(pz,0.,.75,g);vi=ra(y,bajo,H-${FAJA.toFixed(1)},g)*(1.-max(max(mx,mg),max(tr,an)));b=mix(vec3(.5,.515,.53),vec3(.68,.675,.66),max(an,mg))*(.9+.16*mu);
    vec2 i=vec2(floor(x/1.5),floor(z/2.25));pa=vec3(az(i+se*11.)-.5,az(i+4.)-.5,0.)*de;lu=(.34+.36*az(vec2(cel,pi+se*9.))+.1*az(i))*(.72+.5*smoothstep(1.,4.,pz));som=mix(.5,1.,smoothstep(0.,3.,H-${FAJA.toFixed(1)}-y));}}
  else if(ti<2.5){b=mix(vec3(.6,.615,.625),vec3(.66,.65,.62),step(.5,fract(se*5.)))*(1.-.15*raya(x,.9,.34,f))*(.8+.2*mu+.2*ch);float p=ra(fract(x/22.+se)*22.,2.,20.,f)*ra(y,-9.,H*.74,g);b=mix(b,vec3(.5,.515,.53)*(1.-.24*raya(x,4.5,.22,f))*(1.-.1*raya(y,1.6,.08,g)),p);b=mix(b,mix(vec3(.16,.25,.38),vec3(.42,.15,.13),step(.6,se)),ra(y,H-1.3,H-.5,g)*step(.55,se));}
  else if(ti<3.5){b=vec3(.68,.675,.66)*(.84+.3*mu);vi=ra(y,H-5.5,H-1.2,g)*(1.-raya(x,1.6,.1,f));lu=.25;}
  else if(ti<4.5){b=vec3(.72,.75,.73)*(1.-.12*raya(x,3.,.12,f));}
  else{b=vec3(.7,.705,.71)*(1.-.07*raya(x,.55,.2,f))*(1.-.2*raya(x,6.,.12,f))*(.88+.2*mu);}
  // El agua escurre y el piso mancha: sin mugre parecían recién sacados de la caja
  b*=(1.-.16*smoothstep(.5,.85,ch)*smoothstep(H,H*.3,y))*(.66+.34*smoothstep(-.4,2.6,y));}
 vec3 lz=cAmb*(1.06+.34*N.y)*mix(.72,1.,som)+cSol*max(dot(N,sol),0.)*.95*som;
 vec3 c=b*lz*(1.-.35*noche)+noche*b*vec3(1.,.78,.5)*(te>.5?.03:.2*exp(-max(Q.y,0.)/7.));
 // El vidrio: por dentro está oscuro y por fuera es un espejo del horizonte, con cada hoja apenas torcida
 if(vi>.01){vec3 r=reflect(d,normalize(N+vec3(pa.x,pa.y,pa.x)*.05)),ce=cielo(normalize(vec3(r.x,max(r.y,.015)+.05,r.z)));ce=mix(ce,vec3(dot(ce,vec3(.3,.55,.15))),.38);vec3 su=vec3(.3,.31,.28)*(cAmb+cSol*max(sol.y,0.)*.6),re=mix(su,ce,smoothstep(-.1,.14,r.y+pa.y*.05));float fr=.3+.7*pow(1.-abs(dot(N,d)),3.);
  vec3 gl=vec3(.075,.085,.088)*(.35+.65*cAmb)*(1.+pa.x*.5)+re*fr*.82*(.6+.4*som);gl+=vec3(1.,.84,.6)*lu*(noche*.8+.05);c=mix(c,gl,vi);}
 gl_FragColor=vec4(niebla(c,d,L,w.y),1.);}` }));
  const SOMBRA_ED = SOMBRA.clone(); SOMBRA_ED.uniforms = SOMBRA.uniforms; SOMBRA_ED.vertexShader = SOMBRA.vertexShader.replace('instanceMatrix*vec4(position,1.)', 'vec4(position*step(abs(b.x),.003),1.)').replace('uniform vec3 sol;', 'attribute vec2 b;uniform vec3 sol;');      // la sombra cae en el plano del aeropuerto: el que quedó más abajo o más arriba va sin ella

  // Un avión de pasajeros sencillo (metros; nariz hacia -z), de unos 500 triángulos
  const avion = (() => {
    const P = [], N = [], C = [], pon = (g, col, m) => { if (m) g.applyMatrix4(m); const q = g.index ? g.toNonIndexed() : g; P.push(...q.attributes.position.array); N.push(...q.attributes.normal.array); for (let i = 0; i < q.attributes.position.count; i++) C.push(...col); };
    const bl = [.86, .87, .88], gr = [.5, .53, .57], os = [.09, .1, .12], cola = [-1, 0, 0], tr = (x, y, z) => new T.Matrix4().makeTranslation(x, y, z);
    const cu = new T.LatheGeometry([[0, -18.4], [.75, -17.9], [1.4, -16.8], [1.85, -15.2], [1.98, -13], [1.98, 9], [1.6, 13], [.85, 17], [.25, 19]].map(p => new T.Vector2(...p)), 14); cu.rotateX(Math.PI / 2); pon(cu, bl, tr(0, 3.6, 0));
    const placa = (l, col) => { const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute([...l[0], ...l[1], ...l[2], ...l[0], ...l[2], ...l[3]], 3)); g.computeVertexNormals(); pon(g, col); };
    for (const s of [-1, 1]) { placa([[s * 1.6, 2.7, -4.6], [s * 16.6, 4.3, 3.6], [s * 16.6, 4.3, 5.1], [s * 1.6, 2.7, 3]], gr); placa([[s * 16.6, 4.3, 3.6], [s * 17.3, 6.5, 5.1], [s * 17.3, 6.5, 5.9], [s * 16.6, 4.3, 5.1]], cola); placa([[s * .7, 4.6, 14], [s * 6.2, 5, 17], [s * 6.2, 5, 18.3], [s * .7, 4.6, 17.4]], gr);
      const mo = new T.CylinderGeometry(1.05, .8, 4, 12); mo.rotateX(-Math.PI / 2); pon(mo, gr, tr(s * 5.7, 1.75, -4.2)); const bo = new T.CircleGeometry(.9, 12); bo.rotateY(Math.PI); pon(bo, os, tr(s * 5.7, 1.75, -6.23)); pon(new T.BoxGeometry(.5, 2.2, 1.1), os, tr(s * 3.6, 1.1, 1.8));
      pon(new T.PlaneGeometry(25, .34).rotateY(s * Math.PI / 2), os, tr(s * 1.975, 4.2, -1.5)); }
    placa([[0, 5.3, 11.6], [0, 11.4, 16.7], [0, 11.4, 18.9], [0, 5, 17.8]], cola); pon(new T.BoxGeometry(.3, 1.8, .7), os, tr(0, .9, -13)); pon(new T.BoxGeometry(1.9, .55, .7), os, tr(0, 4.35, -17));
    const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(P, 3)); g.setAttribute('normal', new T.Float32BufferAttribute(N, 3)); g.setAttribute('cl', new T.Float32BufferAttribute(C, 3)); return g; })();
  yo.avion = { geometria: avion, material: AVION };
  const COLAS = ['#c4182a', '#1b0088', '#12305c', '#d2323c', '#0a5fa8', '#e8b10e', '#17406b', '#1f7a4d', '#e9edf0', '#5a2a82'].map(c => new T.Color(c).convertSRGBToLinear());

  const numeros = d => { const c = document.createElement('canvas'); c.width = c.height = 512; const x = c.getContext('2d'); x.fillStyle = '#000'; x.fillRect(0, 0, 512, 512); x.fillStyle = '#fff'; x.textAlign = 'center'; x.textBaseline = 'middle';
    d.pistas.flatMap(r => r.cab).slice(0, 16).forEach((q, i) => { const m = /^(\d+)([A-Z]?)/.exec(q.n || ''); if (!m) return; const X = (i % 4) * 128 + 64, Y = (i >> 2) * 128 + 64; x.font = 'bold ' + (m[2] ? 62 : 104) + 'px Arial,sans-serif'; x.fillText(m[1], X, Y + (m[2] ? 30 : 4), 118); if (m[2]) x.fillText(m[2], X, Y - 28, 118); });
    const t = new T.CanvasTexture(c); t.flipY = false; t.anisotropy = 8; return t; };

  // La sombra de tu propio avión: se ve al rodar, y crece y se acerca justo antes de tocar la pista
  const mia = new T.InstancedMesh(avion, SOMBRA.clone(), 1), mm = new T.Matrix4(), mq = new T.Quaternion(), mv = new T.Vector3(), me = new T.Vector3(), ARRIBA = new T.Vector3(0, 1, 0); mia.material.uniforms = Object.assign({ fuerza: { value: 0 } }, U);
  mia.frustumCulled = false; mia.renderOrder = 1.5; mia.onAfterRender = soltarBit; mia.visible = false; mundo.add(mia);
  yo.propia = (x, z, piso, agl, rum, talla, ojo) => {      // `ojo`: dónde va la cabeza dentro del avión [x, z] en metros; el centro queda detrás o delante
    const f = piso === null || agl > .35 || U.noche.value > .95 ? 0 : 1 - agl / .35; mia.visible = f > 0; if (!f) return; mia.material.uniforms.fuerza.value = f;
    const c = Math.cos(rum), s = Math.sin(rum), a = -ojo[0], b = .8 - ojo[1]; mia.position.set(x + (a * c - b * s) / 1000, piso, z + (a * s + b * c) / 1000);
    mia.setMatrixAt(0, mm.compose(mv.set(0, Math.max(0, agl - .0035), 0), mq.setFromAxisAngle(ARRIBA, -rum), me.setScalar(talla / 1000))); mia.instanceMatrix.needsUpdate = true;
  };

  function armar(a, d) {
    const mx = (d.lon + 180) / 360 * 16384, mz = (raiz.Paisaje2 || raiz.Paisaje).mercY(d.lat); d = alRas(d, a.cerco && a.cerco.map(p => [(p[0] - mx) * a.esc * 1000, (p[1] - mz) * a.esc * 1000]));
    const g = new T.Group(), s = armarPiso(d, pts => T.ShapeUtils.triangulateShape(pts.map(p => new T.Vector2(...p)), [])), geo = new T.BufferGeometry();
    geo.setAttribute('position', new T.Float32BufferAttribute(s.P, 3)); geo.setAttribute('q', new T.Float32BufferAttribute(s.Q, 4)); geo.setAttribute('tp', new T.Float32BufferAttribute(s.K, 1)); geo.setIndex(s.I);
    const mat = PISO.clone(); mat.uniforms = Object.assign({ letras: { value: numeros(d) } }, U); const piso = new T.Mesh(geo, mat); piso.renderOrder = 1; piso.frustumCulled = false; g.add(piso);
    const l = luces(d), gl = new T.BufferGeometry(); gl.setAttribute('position', new T.Float32BufferAttribute(l.flatMap(p => [p[0] / 1000, 0, p[1] / 1000]), 3)); gl.setAttribute('cl', new T.Float32BufferAttribute(l.flatMap(p => p[2]), 3)); const lz = new T.Points(gl, LUZ); lz.renderOrder = 2; lz.frustumCulled = false; g.add(lz); a.filas = filasDe(l); a.luzT = 0;
    a.puestos = ocupados(d); a.av = new T.InstancedMesh(avion, AVION, Math.max(1, a.puestos.length)); a.av.frustumCulled = false; a.av.setColorAt(0, COLAS[0]);      // aunque no haya ninguno parqueado (Cali): sin colores, Three falla y la vista se congelaba
    const m = new T.Matrix4(), q = new T.Quaternion(), Y = new T.Vector3(0, 1, 0);
    a.puestos.forEach((p, i) => { const e = Math.max(.6, Math.min(1.75, p[3] / 21)) / 1000; m.compose(new T.Vector3(p[0] / 1000, 0, p[1] / 1000), q.setFromAxisAngle(Y, -p[2] * Math.PI / 180), new T.Vector3(e, e, e)); p.m = m.clone(); a.av.setMatrixAt(i, m); a.av.setColorAt(i, COLAS[Math.abs(Math.round(p[0] * 7 + p[1] * 3)) % COLAS.length]); });
    a.av.count = a.puestos.length; g.add(a.av); a.so = new T.InstancedMesh(avion, SOMBRA, 1); a.so.instanceMatrix = a.av.instanceMatrix; a.so.count = a.av.count; a.so.frustumCulled = false; a.so.renderOrder = 1.5; a.so.onAfterRender = soltarBit; g.add(a.so); a.piso = piso; a.lz = lz; a.g = g; a.mx = (d.lon + 180) / 360 * 16384; a.mz = (raiz.Paisaje2 || raiz.Paisaje).mercY(d.lat); mundo.add(g);
  }
  // Llegan aparte: la primera vez que se va a un aeropuerto el servidor los baja y puede demorarse. Si no se pudo, prueba otra vez
  const pedirEdificios = (a, veces = 3) => fetch('/api/edificios/' + encodeURIComponent(a.id)).then(r => (r.ok ? r.json() : null)).catch(() => null).then(l => { if (hechos.get(a.id) !== a) return; if (!l) { if (veces > 1) setTimeout(() => hechos.get(a.id) === a && pedirEdificios(a, veces - 1), 95000); return; } if (!l.length) return;
    const s = armarEdificios(l, pts => T.ShapeUtils.triangulateShape(pts.map(p => new T.Vector2(...p)), []), a.d.puestos), e = new T.BufferGeometry(); e.setAttribute('position', new T.Float32BufferAttribute(s.P, 3)); e.setAttribute('normal', new T.Float32BufferAttribute(s.N, 3)); e.setAttribute('q', new T.Float32BufferAttribute(s.Q, 4)); e.setAttribute('b', new T.Float32BufferAttribute(new Float32Array(s.P.length / 3 * 2), 2)); e.setIndex(s.I); a.casas = s.E; a.turno = 0;
    a.ed = new T.Mesh(e, EDIF); a.ed.frustumCulled = false; a.es = new T.Mesh(e, SOMBRA_ED); a.es.frustumCulled = false; a.es.renderOrder = 1.5; a.es.onAfterRender = soltarBit; a.es.visible = false; a.g.add(a.ed, a.es); yo.edificios = l.length; });
  const soltar = a => { hechos.delete(a.id); if (!a.g) return; if (a.ed) a.ed.geometry.dispose(); mundo.remove(a.g); a.piso.geometry.dispose(); a.piso.material.uniforms.letras.value.dispose(); a.piso.material.dispose(); a.lz.geometry.dispose(); a.av.dispose(); };
  const CERO = new T.Matrix4().makeScale(0, 0, 0); let prox = 0;

  // Unos pocos por vez, y solo si el suelo dibujado cambió: los cuadros llegan de a poco y de cerca traen más detalle
  const apoyar = (a, alturaDe) => { const at = a.ed.geometry.attributes.b, n = a.casas.length; let toco = false;
    for (let i = Math.min(n, 60); i--;) { const c = a.casas[a.turno++ % n], h = []; for (const [x, z] of c.pts) { const v = alturaDe(a.g.position.x + x / 1000, a.g.position.z + z / 1000); if (v === null) break; h.push((v - a.alt) * 1000); } if (h.length < c.pts.length) continue;
      const [s, f] = asentar(h, c.H, c.tipo); if (Math.abs(at.array[c.ini * 2] * 1000 - s) < .4 && Math.abs(at.array[c.ini * 2 + 1] * 1000 - f) < 1) continue; for (let k = c.ini; k < c.fin; k++) at.setXY(k, s / 1000, f / 1000); toco = true; }
    if (toco) at.needsUpdate = true; };
  /* Todas las luces salían a la altura de la pista, y donde el terreno cae las de aproximación quedaban colgadas en el cielo (Rionegro, captura
     del usuario). Ahora cada fila se apoya en el suelo dibujado. Mientras ese suelo no llega van escondidas bajo tierra, no en el aire */
  const apoyarLuces = (a, alturaDe) => { const at = a.lz.geometry.attributes.position; let toco = false;
    for (const f of a.filas) { const v = alturaDe(a.g.position.x + f.x / 1000, a.g.position.z + f.z / 1000), y = alturaLuz(v === null ? null : (v - a.alt) * 1000) / 1000; if (Math.abs(f.y - y) < .0003) continue; f.y = y; for (const i of f.l) at.setY(i, y); toco = true; }
    if (toco) at.needsUpdate = true; };
  // `lista`: aeropuertos con su distancia (paisaje.aeropuertos). `O`: el origen de ahora. `alturaDe`: el suelo dibujado (el paisaje viejo no lo tiene)
  yo.paso = (lista, O, x, y, z, agl, ahora, alturaDe) => {
    for (const a of hechos.values()) if (a.g) a.g.position.set((a.mx - O.x) * O.esc, a.alt, (a.mz - O.z) * O.esc);
    if (ahora < prox) return; prox = ahora + 400; LUZ.uniforms.alto.value = raiz.innerHeight * Math.min(raiz.devicePixelRatio || 1, 2);
    for (const q of lista.filter(q => q.d < CERCA && q.id && agl < 3).slice(0, 2)) if (!hechos.has(q.id)) { const a = { id: q.id, alt: q.alt, d: q.d, cerco: q.cerco, esc: O.esc }; hechos.set(q.id, a);
      fetch('/api/planta/' + encodeURIComponent(q.id)).then(r => (r.ok ? r.json() : null)).then(d => { if (d && hechos.get(q.id) === a) { a.d = d; armar(a, d); pedirEdificios(a); } }).catch(() => hechos.delete(q.id)); }
    yo.hay = 0;
    for (const a of [...hechos.values()]) { const q = lista.find(l => l.id === a.id); if (!q || q.d > SUELTA) { soltar(a); continue; } if (!a.g) continue; yo.hay++;
      a.g.visible = q.d < CERCA && agl < 4; a.av.visible = q.d < 4; a.so.visible = q.d < 2.5 && U.noche.value < .95; a.lz.visible = U.noche.value > .03; if (a.es) a.es.visible = q.d < 4 && U.noche.value < .95; if (a.ed && alturaDe && a.g.visible) apoyar(a, alturaDe); if (a.lz.visible && a.filas.length && alturaDe && ahora > a.luzT) { a.luzT = ahora + 1200; apoyarLuces(a, alturaDe); }
      // El puesto donde te metes queda libre
      const px = x - a.g.position.x, pz = z - a.g.position.z; a.puestos.forEach((p, i) => { if (!p.fuera && agl < .1 && Math.hypot(p.m.elements[12] - px, p.m.elements[14] - pz) < .034) { p.fuera = true; a.av.setMatrixAt(i, CERO); a.av.instanceMatrix.needsUpdate = true; } }); }
  };
  // El pavimento de los aeropuertos armados, para que en él no nazca pasto (la cámara en tierra). Sin mirar `visible`: quien lo pide los tiene escondidos
  yo.pisos = () => [...hechos.values()].filter(a => a.g).map(a => ({ forma: a.piso.geometry, sitio: a.g.position }));
  // Las PAPI las pinta solo la cámara en tierra (ojo.js): aquí se dice dónde van
  yo.cabeceras = () => [...hechos.values()].filter(a => a.g && a.g.visible && raiz.Ojo).map(a => ({ sitio: a.g.position, papi: a.papi || (a.papi = raiz.Ojo.dondePapi(a.d.pistas)) }));
  return yo;
}
const API = { crear, alRas, armarPiso, armarEdificios, asentar, pasarelas, luces, filasDe, alturaLuz, ocupados };
raiz.Aeropuerto = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
