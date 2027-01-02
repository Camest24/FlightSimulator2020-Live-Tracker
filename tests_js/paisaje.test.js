// El paisaje de la vista de pasajero (static/vista/paisaje.js): qué cuadros se piden y qué altura pisa el avión.
const test = require('node:test');
const assert = require('node:assert');
const P = require('../static/vista/paisaje.js');

const merc = (lat, lon) => { const l = lat * Math.PI / 180; return [(lon + 180) / 360 * 16384, (1 - Math.log(Math.tan(l) + 1 / Math.cos(l)) / Math.PI) / 2 * 16384]; };
const avion = (lat, lon, agl, mas) => { const [mx, mz] = merc(lat, lon); return { mx, mz, esc: P.escala(mz), agl, zmax: 17, ...mas }; };
const volar = (a, no = () => false) => {                    // baja todo lo que haga falta, como lo haría la página
  const hay = new Map(); let r, n = 0;
  do { r = P.elegir(a, k => hay.get(k) || ''); r.pedir.forEach(q => hay.set(q.k, no(q) ? 'no' : 'listo')); } while (r.pedir.length && ++n < 30);
  return { ...r, pedidos: hay.size };
};
const area = ver => ver.reduce((s, k) => s + Math.pow(4, -parseInt(k, 10)), 0);

test('de lejos a cerca: cubre todo sin huecos ni cuadros encima de otros, y sin pedir de más', () => {
  for (const [lat, agl] of [[4.7, .004], [6.2, 2], [40.4, 11], [-33.4, 5]]) {
    const a = avion(lat, -74, agl), r = volar(a), zs = r.ver.map(k => parseInt(k, 10));
    assert.ok(r.entero); assert.equal(new Set(r.ver).size, r.ver.length);
    for (const k of r.ver) { let [z, x, y] = k.split('/').map(Number); while (z-- > P.ZR) { x >>= 1; y >>= 1; assert.ok(!r.ver.includes(z + '/' + x + '/' + y)); } }
    assert.ok(area(r.ver) * Math.pow(4, 14) * a.esc * a.esc > Math.PI * P.RADIO * P.RADIO);
    assert.ok(r.pedidos < 620, String(r.pedidos)); if (agl > 10) assert.ok(Math.max(...zs) <= 14); else if (agl < .01) assert.equal(Math.max(...zs), 17);
  }
});

test('mirar por una ventana pide menos que mirar a todos lados', () => {
  assert.ok(volar(avion(4.7, -74, 1, { dir: [1, 0] })).pedidos < volar(avion(4.7, -74, 1)).pedidos * .8);
});

test('mientras bajan los finos, y donde no hay foto fina, se queda el cuadro grande', () => {
  const a = avion(10, -80, 1), r = volar(a, q => q.z > 12);
  assert.ok(r.entero); assert.ok(r.ver.every(k => parseInt(k, 10) <= 12));
  const nada = P.elegir(a, () => ''); assert.equal(nada.entero, false); assert.equal(nada.ver.length, 0);
  assert.equal(nada.pedir[0].z, P.ZR);                       // primero lo grande, para tener algo que ver ya
});

test('las alturas: el fondo del mar queda negativo y un cerro falso en la costa se quita', () => {
  const d = new Uint8ClampedArray(65536 * 4), pon = (i, m) => { const v = m + 32768; d[i * 4] = v >> 8; d[i * 4 + 1] = v & 255; };
  for (let i = 0; i < 65536; i++) pon(i, i % 256 < 100 ? -200 : 30); pon(50 * 256 + 101, 2300); pon(50 * 256 + 200, 2300);
  const h = P.leerAlturas(d); assert.ok(h[50 * 256 + 10] < 0); assert.equal(h[50 * 256 + 101], 0); assert.ok(Math.abs(h[50 * 256 + 200] - 2.3) < 1e-4);
});

test('el avión pisa el mismo suelo que se dibuja', () => {
  const h = new Float32Array(65536); for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) h[y * 256 + x] = 1 + x * .001 + y * .002;
  const r = P.rejilla(h, .25, .5, .25); assert.equal(r.length, (P.N + 1) ** 2);
  for (const [u, v] of [[0, 0], [.3, .7], [.99, .4]]) assert.ok(Math.abs(P.alturaEn(r, u, v) - (1 + ((.25 + u * .25) * 256 - .5) * .001 + ((.5 + v * .25) * 256 - .5) * .002)) < 1e-4);
});

test('los aeropuertos quedan planos, se unen suave con el terreno y no tapan el mar', () => {
  const [mx, mz] = merc(6.16, -75.42), z = 15, l = .5, x = Math.floor(mx / l), y = Math.floor(mz / l), e = P.escala(mz), n = P.N + 1;
  const en = (u, v) => [(x + u) * l, (y + v) * l], pista = { alt: 2.127, p: [en(.45, .3), en(.55, .3), en(.55, .7), en(.45, .7)] };
  const r = P.aplanar(Float32Array.from({ length: n * n }, (_, k) => 2.1 + (k % 5) * .02), z, x, y, [pista]), H = (u, v) => r[Math.round(v * P.N) * n + Math.round(u * P.N)];
  for (const [u, v] of [[.5, .5], [.46, .31], [.5, .68]]) assert.ok(Math.abs(H(u, v) - 2.127) < 1e-6);
  assert.equal(P.alContorno(pista.p, ...en(.5, .5)), 0); assert.ok(Math.abs(P.alContorno(pista.p, ...en(.75, .5)) * e - .2 * l * e) < 1e-6);
  for (let i = 0; i < P.N; i++) assert.ok(Math.abs(r[16 * n + i + 1] - r[16 * n + i]) < .09);
  const mar = P.aplanar(new Float32Array(n * n).fill(-.02), z, x, y, [{ ...pista, alt: .003 }]); assert.ok(mar[16 * n + 16] > 0); assert.ok(mar[0] < 0);
  const lejos = new Float32Array(n * n).fill(2); assert.ok(P.aplanar(lejos, z, x + 40, y, [pista]).every(v => v === 2));
});

// Vuelo MPTO-SKRG, 2026-12-31: en los paralelos enteros el dato trae una o dos filas a -6.000 m y quedaba un hueco en el suelo
test('una zanja o un muro de una o dos filas se repara; un cañón y un pico de verdad no se tocan', () => {
  const P2 = require('../static/vista/paisaje2.js'), base = (x, y) => 2000 + x * 3 + y * 2, llano = () => Float32Array.from({ length: 65536 }, (_, i) => base(i % 256, i >> 8));
  for (const filas of [[100], [100, 101], [0], [255]]) for (const m of [-6078, 9000]) for (const parada of [false, true]) { const h = llano(); for (const f of filas) for (let j = 0; j < 256; j++) h[parada ? j * 256 + f : f * 256 + j] = m; P2.sinRayas(h, 60);
    for (let i = 0; i < 65536; i++) assert.ok(Math.abs(h[i] - base(i % 256, i >> 8)) < 20, filas + ' ' + m + ' ' + h[i]); }
  const c = llano(); for (let j = 0; j < 256; j++) for (let k = -6; k <= 6; k++) c[(120 + k) * 256 + j] -= 900 - Math.abs(k) * 130; const antes = c.slice(); P2.sinRayas(c, 200); assert.deepEqual(c, antes);
});

test('el terreno nuevo aplana el aeropuerto sin borrar el morro donde está', () => {
  const P = require('../static/vista/paisaje2.js'), [mx, mz] = merc(6.16, -75.42), z = 15, l = .5, x = Math.floor(mx / l), y = Math.floor(mz / l), e = P.escala(mz), n = P.N + 1;
  const en = (u, v) => [(x + u) * l, (y + v) * l], r = P.aplanar(new Float32Array(n * n).fill(2), z, x, y, [{ alt: 2.1, p: [en(.1, .1), en(.3, .1), en(.3, .9), en(.1, .9)] }]), H = u => r[(P.N >> 1) * n + Math.round(u * P.N)];
  assert.ok(Math.abs(H(.2) - 2.1) < 1e-6 && Math.abs(H(.3 + .02 / (l * e)) - 2.1) < 1e-6, 'la pista y su orilla, planas'); assert.ok(Math.abs(H(.3 + .3 / (l * e)) - 2) < 1e-6, 'a 300 m ya es el cerro de verdad');
});
