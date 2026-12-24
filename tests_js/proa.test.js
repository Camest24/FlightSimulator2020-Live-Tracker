// La entrada, la cocina y la cabina de mando (static/vista/proa.js): que se pueda llegar caminando en todos los aviones
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const Proa = require('../static/vista/proa.js');
const Pasillo = require('../static/vista/pasillo.js');
const AVIONES = { a320: [1.86, 0, 0, [0]], atr: [1.285, 0, 1, [0]], e170: [1.37, 0, 1, [0]], 787: [2.72, 1, 0, [-1.2, 1.2]], 747: [3.05, 1, 0, [-1.4, 1.4]] };
const armar = n => { const [PARED, ANCHO, CHICO, PASILLOS] = AVIONES[n], g = { PARED, ANCHO, CHICO, PASILLOS, Z0: -11.7, Z1: 13, mando: n !== '747', techo: 2.2 }, m = Proa.medidas(g), A = { puerta: 0, mando: 0 }; return { g, m, A, p: Pasillo.pies(() => Proa.zonas(m, g, A), PASILLOS) }; };
const camina = (p, x, z, pasos) => { const y = { x, z }; for (const [dx, dz, n] of pasos) for (let i = 0; i < n; i++) p.mover(y, dx * .04, dz * .04); return y; };

for (const n of Object.keys(AVIONES)) {
  test(n + ': del pasillo a la entrada, y con las puertas cerradas de ahí no se pasa', () => {
    const { g, m, p } = armar(n), y = camina(p, g.PASILLOS[0], 0, [[0, -1, 700]]); assert.ok(y.z < g.Z0 && y.z > m.zc, 'z ' + y.z);
    const c = camina(p, 0, m.zp, [[0, -1, 300]]); assert.ok(c.z > m.zc + .2); const q = camina(p, 0, m.zp, [[-1, 0, 300]]); assert.ok(q.x > -g.PARED);
  });
  test(n + ': con las puertas abiertas se sale y se entra a mando', () => {
    const { g, m, A, p } = armar(n); A.puerta = A.mando = 1; const q = camina(p, 0, m.zp, [[-1, 0, 400]]); assert.ok(q.x < -g.PARED - m.largo + 2.2, 'afuera ' + q.x);
    const c = camina(p, 0, m.zp - .3, [[0, -1, 300]]); if (g.mando) assert.ok(c.z < m.zc - .4); else assert.ok(c.z > m.zc);
  });
  test(n + ': desde la entrada se emboca el pasillo aunque no le apuntes bien', () => { const { g, m, p } = armar(n), y = camina(p, g.PASILLOS[0] + .5, m.zp, [[0, 1, 400]]); assert.ok(y.z > 0, 'z ' + y.z); });
  test(n + ': quien espera de tripulación no le tapa el paso a la fila', () => { const { m, p } = armar(n); assert.ok(p.cabe(0, m.zp - .66) || p.cabe(0, m.zp - .6)); });
}
test('el tablero pone raya en lo que el simulador no manda', () => {
  const l = [], x = new Proxy({}, { get: (o, k) => (k === 'fillText' ? s => l.push(String(s)) : k in o ? o[k] : () => {}), set: (o, k, v) => { o[k] = v; return true; } });
  Proa.tablero(x, {}); assert.ok(l.includes('---') && !l.some(s => /NaN|undefined|null/.test(s))); l.length = 0;
  Proa.tablero(x, { ias: 250, alt_cabina: 12000, rumbo: 90, tren: 1, flaps: .5, g: 1, viaje: { destino: 'Bogotá', min: 20 }, aire: {} }); assert.ok(l.includes('250') && l.includes('12000') && l.includes('ABAJO') && l.includes('HDG 090'));
});
for (const n of Object.keys(AVIONES)) test(n + ': al baño solo se entra con la puerta abierta, y adentro se cabe', () => {
  const { m, A, p } = armar(n), entra = () => camina(p, 0, m.bano.z, [[-1, 0, 200]]); assert.ok(entra().x > -m.pa, 'cerrada'); A.bano = 1; const y = entra(); assert.ok(y.x < -m.pa - .15, 'x ' + y.x); assert.ok(camina(p, y.x, y.z, [[1, 0, 200]]).x > -m.pa + .1, 'y se sale');
});
test('747: la escalera sube hasta el otro piso, y la de arriba baja lo mismo', () => {
  const g = { PARED: 3.05, ANCHO: 1, CHICO: 0, PASILLOS: [-1.4, 1.4], Z0: -11.7, Z1: 13, mando: false, techo: 2.3, escalera: 'sube' }, m = Proa.medidas(g), A = { puerta: 0, mando: 0 }, p = Pasillo.pies(() => Proa.zonas(m, g, A), g.PASILLOS);
  const y = camina(p, 0, m.zp, [[0, -1, 400]]); assert.ok(Proa.llego(m, y.x, y.z, g.PARED)); assert.ok(Math.abs(Proa.subida(m, y.z) - 2.65) < .01); assert.equal(Proa.subida(m, m.zc + .2), 0);
  const h = Object.assign({}, g, { PARED: 1.76, ANCHO: 0, PASILLOS: [0], mando: true, escalera: 'baja' }), n = Proa.medidas(h), q = Pasillo.pies(() => Proa.zonas(n, h, { puerta: 1, mando: 0 }), h.PASILLOS), z = camina(q, 0, n.zp, [[-1, 0, 400]]); assert.ok(Proa.llego(n, z.x, z.z, h.PARED)); assert.equal(Proa.subida(n, n.zc - 2), 0);
});
