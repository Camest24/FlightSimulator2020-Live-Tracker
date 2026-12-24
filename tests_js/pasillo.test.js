// Embarque, desembarque y caminar por el avión (static/vista/pasillo.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const P = require('../static/vista/pasillo.js');
const G = { pasillos: [0], puertaZ: -11, puertaX: -1.86, afuera: 5, bano: { x: -.6, z: -12.4 } }, ANCHO = Object.assign({}, G, { pasillos: [-1.3, 1.3], puertaX: -2.7 });
const correr = (p, s, k = 1) => { const fin = []; for (let t = 0; t < s; t += 1 / 30) { fin.push(...p.paso(1 / 30, k)); const a = p.l.filter(q => q.lado === 1); for (const q of a) for (const o of a) if (q !== o && q.sube === o.sube && q.pasillo === o.pasillo) assert.ok(Math.abs(q.r - o.r) > P.HUECO - .06 * k, 'se pisan ' + q.r + ' ' + o.r); } return fin; };

test('todos suben, guardan la maleta y quedan en su fila, sin pisarse', () => {
  const p = P.crear(G); for (let i = 0; i < 150; i++) p.meter({ id: i, silla: -8 + (i * 37 % 30) * .8, pasillo: 0, sube: true, guarda: i % 3 ? 2 : 0 });
  const f = correr(p, 900); assert.equal(f.length, 150); assert.ok(f.every(q => Math.abs(p.sitio(q).z - q.silla) < 1e-6 && q.lado === 0)); assert.equal(p.l.length + p.cola.length, 0);
});
test('todos bajan y salen por la puerta de la izquierda, también con dos pasillos', () => {
  const p = P.crear(ANCHO); for (let i = 0; i < 150; i++) p.meter({ id: i, silla: -8 + (i / 5 | 0) * .8, pasillo: i % 2, sube: false });
  const f = correr(p, 500); assert.equal(f.length, 150); assert.ok(f.every(q => { const s = p.sitio(q); return Math.abs(s.x + 7.7) < 1e-6 && s.z === -11; }));
});
test('en la puerta los dos pasillos hacen una sola fila', () => {
  const p = P.crear(ANCHO); for (let i = 0; i < 40; i++) p.meter({ id: i, silla: -8 + (i / 2 | 0) * .8, pasillo: i % 2, sube: false });
  for (let t = 0; t < 120; t += 1 / 30) { p.paso(1 / 30); const a = p.l.filter(q => q.lado === 1 && q.r < 6); for (const q of a) for (const o of a) if (q !== o) assert.ok(Math.abs(q.r - o.r) > .3, q.r + ' ' + o.r); }
});
test('dobla en la puerta mirando para donde camina', () => {
  const p = P.crear(G), q = p.meter({ id: 1, silla: 0, pasillo: 0, sube: true });
  assert.deepEqual([p.sitio(q, 0).x, p.sitio(q, 0).z], [-6.86, -11]); assert.equal(p.sitio(q, 0).gira, -Math.PI / 2); assert.equal(p.sitio(q, 12).gira, -Math.PI); assert.equal(p.sitio(q, 12).x, 0);
  assert.ok(p.sitio(q, 0).afuera > 4.9 && p.sitio(q, 5.1).afuera === 0); q.sube = false; assert.equal(p.sitio(q, 12).gira, 0); assert.equal(p.sitio(q, 0).gira, Math.PI / 2);
});
test('quien va al baño no sale del avión', () => {
  const p = P.crear(G), q = p.meter({ id: 1, silla: 3, pasillo: 0, sube: false, bano: true }); let x = 0; for (let t = 0; t < 60 && p.l.length; t += 1 / 30) { p.paso(1 / 30); x = Math.min(x, p.sitio(q).x); } assert.equal(p.l.length, 0); assert.ok(x > -.7); assert.equal(p.sitio(q).z, -12.4);
});
test('quien limpia para en sus filas y se va', () => {
  const p = P.crear(G), q = p.meter({ id: 'l', silla: 0, pasillo: 0, sube: true, visitas: [-6, -2, 4], rato: 3 }); let lejos = -99, s = 0; for (; s < 200 && (p.l.length || p.cola.length); s += 1 / 30) { p.paso(1 / 30); lejos = Math.max(lejos, p.sitio(q).z); }
  assert.equal(lejos, 4); assert.ok(s > 9 + 38 && s < 80); assert.equal(q.r, 0);
});
test('si te atraviesas esperan, y al rato pasan como puedan', () => {
  const p = P.crear(G); p.estorba = (q, s) => Math.hypot(s.x, s.z + 5) < .6; const q = p.meter({ id: 1, silla: 0, pasillo: 0, sube: true });
  correr(p, 14); const r = q.r; assert.ok(q.espera > 0); correr(p, 1); assert.equal(q.r, r); correr(p, 25); assert.ok(p.sitio(q).z > -2);
});
test('con el tiempo acelerado terminan antes', () => {
  const uno = k => { const p = P.crear(G); p.meter({ id: 1, silla: 10, pasillo: 0, sube: true }); let t = 0; while (!p.paso(1 / 30, k).length && t < 100) t += 1 / 30; return t; };
  assert.ok(uno(4) < uno(1) / 3);
});
test('quien viene en la fila de la entrada también cuenta como que va a pie', () => {
  const p = P.crear(G); p.meter({ id: 'a', silla: 5, pasillo: 0, sube: true }); assert.ok(p.quien('a')); assert.equal(p.quien('b'), null); p.vaciar(); assert.equal(p.quien('a'), null);
});
test('caminando no se atraviesan paredes, se resbala y se emboca el pasillo', () => {
  const zonas = [[-1.4, .4, -12, -10], [-.12, .12, -10.1, 10]], y = P.pies(() => zonas, [0]), p = { x: -1, z: -11 };
  y.mover(p, -3, 0); assert.ok(p.x >= -1.4); for (let i = 0; i < 200; i++) y.mover(p, 0, .05); assert.ok(p.z > -5 && Math.abs(p.x) <= .12); y.mover(p, 1, 0); assert.ok(p.x <= .12); y.mover(p, .5, .5); assert.ok(p.z > -4);
});
test('al que espera para salir de su fila le dan paso', () => {
  const p = P.crear(G); for (let i = 0; i < 90; i++) p.meter({ id: i, silla: -4 + (i / 6 | 0) * .8, pasillo: 0, sube: false }); correr(p, 25); const yo = p.meter({ id: 'yo', silla: -6, pasillo: 0, sube: false, mio: true });
  let t = 0; for (; t < 30 && yo.lado < 1; t += 1 / 30) p.paso(1 / 30); assert.ok(t < 12, 'tardó ' + t); correr(p, 200); assert.equal(p.l.length, 0);
});
test('cuando te levantas tú, el vecino no te hace esperar más de dos segundos', () => {
  for (const k of [1, 4]) { const p = P.crear(G), yo = p.meter({ id: 'yo', silla: 10, x: 1.4, pasillo: 0, mio: true, agil: 2, tapado: () => true });
    let t = 0; for (; t < 12 && yo.lado < 1; t += 1 / 30) p.paso(1 / 30, k); assert.ok(t < 3, 'tardó ' + t); }
});
test('en cada lado de la fila entra primero el de la ventana, y para salir espera al del pasillo', () => {
  const P = require('../static/vista/pasillo.js'), f = P.crear({ pasillos: [0], puertaZ: -12, puertaX: -1.86, afuera: 3 }); for (const [id, x, z] of [['1C', -.6, 0], ['1A', -1.6, 0], ['1B', -1.1, 0], ['1D', .6, 0], ['5C', -.6, 4]]) f.meter({ id, x, silla: z, pasillo: 0, sube: true }); f.ordenar(() => 0);
  const o = f.cola.map(q => q.id); assert.equal(o[0], '5C'); assert.ok(o.indexOf('1A') < o.indexOf('1B') && o.indexOf('1B') < o.indexOf('1C'));
  f.vaciar(); let c; const a = f.meter({ id: 'A', silla: 0, pasillo: 0, sube: false, tapado: () => c.lado < .6 }); c = f.meter({ id: 'C', silla: 0, pasillo: 0, sube: false }); f.paso(.1); assert.equal(a.lado, 0); for (let i = 0; i < 200 && a.lado < .5; i++) f.paso(.1); assert.ok(a.lado >= .5 && c.r < a.r);
});
test('al bajarse unos sacan su maleta del maletero, y nadie se queda trancado ni pisa la del otro, tampoco a x4', () => {
  for (const k of [1, 4]) { const p = P.crear(G); for (let i = 0; i < 180; i++) p.meter({ id: i, silla: -8 + (i / 6 | 0) * .8, pasillo: 0, sube: false, saca: i % 5 < 3 ? 1.3 + i % 4 * .7 : 0, arrastra: i % 5 < 2 ? .3 : 0 });
    let n = 0, sacando = 0, t = 0; for (; t < 900 && n < 180; t += .05) { n += p.paso(.05, k).length; const v = p.l.filter(q => q.lado === 1).sort((a, b) => a.r - b.r);
      for (const q of v) if (q.saca > 0 && q.alza > 0) { sacando++; assert.ok(Math.abs(q.r - q.hasta) < 1e-9 && q.alza <= 1); } }
    assert.equal(n, 180); assert.ok(sacando > 100); assert.ok(t < 700 / k + 60, k + ': ' + t); }
});
test('quien va atrás deja lugar para la maleta de ruedas del de adelante', () => {
  const p = P.crear(G); p.meter({ id: 0, silla: 0, pasillo: 0, sube: false, arrastra: .3, vel: .6 }); p.meter({ id: 1, silla: 4, pasillo: 0, sube: false });
  let m = 9; for (let i = 0; i < 400; i++) { p.paso(.05); const [a, b] = [p.quien(0), p.quien(1)]; if (a && b && a.lado === 1 && b.lado === 1) m = Math.min(m, b.r - a.r); } assert.ok(m >= .82 - 1e-9 && m < 1, String(m));
});
test('al baño nadie va con la maleta', () => { const p = P.crear(G), q = p.meter({ id: 0, silla: 3, pasillo: 0, sube: true, saca: 2 }); assert.equal(q.saca, 0); });
test('en ejecutiva se camina por todo el hueco que dejan las sillas, y la gente va por el medio', () => {
  // Un 787: turista 3-3-3 y ejecutiva 1-2-1. El pasillo de turista está en 0,955; el hueco de ejecutiva va de 0,84 a 2,05
  const w = .353, j = z => ({ z, ocupa: [[-2.4 - w, -2.4 + w], [-.49 - w, .49 + w], [2.4 - w, 2.4 + w]] }), y = z => ({ z, ocupa: [-2.4, -1.91, -1.42, -.49, 0, .49, 1.42, 1.91, 2.4].map(x => [x - .27, x + .27]) });
  const pas = [-.955, .955], c = P.calles({ pasillos: pas, pared: 2.58, muros: [-10, -5, 5], filas: [j(-9), j(-7.7), j(-6.4), y(-4.3), y(-3.5), y(-2.7)] }), pi = P.pies(() => c.zonas.concat(pas.map(x => [x - .13, x + .13, -11, 6])), pas);
  for (const x of [1.05, 1.45, 1.85]) assert.ok(pi.cabe(x, -8), 'x ' + x); assert.ok(!pi.cabe(2.4, -8) && !pi.cabe(.49, -8) && !pi.cabe(1.42, -3.5));
  assert.ok(Math.abs(c.centro(1, -7.5) - 1.445) < .02); for (const z of [-10, -5, -3]) assert.ok(Math.abs(c.centro(1, z) - .955) < 1e-9);
  for (let z = -10.5; z < 5; z += .05) for (const i of [0, 1]) assert.ok(pi.cabe(c.centro(i, z), z), 'se sale en ' + z);
  const p = { x: 1.8, z: -8 }; for (let i = 0; i < 300; i++) pi.mover(p, 0, .04); assert.ok(p.z > 0, 'quedó en ' + p.z);
});

test('el baño de atrás se camina hacia la cola y se vuelve a la silla, también a x4 y con otro que va al de adelante', () => {
  for (const k of [1, 4]) for (const lado of [-1.2, 1.2]) { const p = P.crear(G), wc = { x: lado, z: 14, atras: true }, q = p.meter({ id: 1, silla: 9, pasillo: 0, sube: false, bano: wc }), o = p.meter({ id: 2, silla: 5, pasillo: 0, sube: false, bano: true }); let z = 0;
    for (let t = 0; t < 60 && p.l.length; t += 1 / 30) { p.paso(1 / 30, k); if (p.l.includes(q)) { assert.ok(p.sitio(q).z >= z - 1e-6); z = p.sitio(q).z; } } assert.equal(p.l.length, 0); assert.ok(Math.abs(p.sitio(q).x - lado) < .05 && Math.abs(z - 14) < 1e-6); assert.ok(p.sitio(o).z < -11);
    const v = p.meter({ id: 3, silla: 9, pasillo: 0, sube: true, bano: wc }); for (let t = 0; t < 60 && p.l.length + p.cola.length; t += 1 / 30) p.paso(1 / 30, k); assert.equal(p.l.length, 0); assert.ok(Math.abs(p.sitio(v).z - 9) < 1e-6); }
});
