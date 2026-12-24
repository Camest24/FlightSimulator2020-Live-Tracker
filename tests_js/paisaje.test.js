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
