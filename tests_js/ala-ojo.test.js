const test = require('node:test'), assert = require('node:assert');
const A = require('../static/vista/ala.js'), O = require('../static/vista/ojo.js');

test('el ala: el cuerpo y la cola quietos, la punta es la que más sube y los dos lados igual', () => {
  const m = A.medidas([[-30.1, -4, -28.3], [30.1, 12.5, 28.5]]);
  assert.equal(A.sube(m, 2, 0), 0); assert.equal(A.sube(m, 8, -25), 0, 'la cola no dobla');
  assert.ok(Math.abs(A.sube(m, 30.1, -8) - 1) < 1e-9); assert.equal(A.sube(m, -20, -5), A.sube(m, 20, -5)); assert.ok(A.sube(m, 9.8, 12) < .05, 'el motor apenas se mueve');
  assert.ok(A.ala('b788-avianca').sube > A.ala('at76-satena').sube * 4); assert.ok(A.ala('otro').sube > 0);
});
test('la carga: nada parado, todo volando, más en el planchazo, y los frenos de aire la quitan', () => {
  const v = { v: 70, vz: -3, suelo: false, banqueo: 0, frenos: 0 };
  assert.equal(A.carga({ ...v, v: 0, suelo: true }, 71, 0), 0); assert.ok(Math.abs(A.carga(v, 71, 0) - 1) < 1e-9);
  assert.ok(A.carga(v, 71, 3) > 1.25); assert.ok(A.carga({ ...v, banqueo: 60 }, 71, 0) > 1.7); assert.ok(A.carga({ ...v, suelo: true, frenos: 1 }, 71, 0) < .3);
  assert.ok(A.carga(v, 71, 99) <= 1.8 && A.carga(v, 71, -99) >= .35, 'una lectura loca no parte el ala');
});
test('el resorte se pasa, se calma y va igual a 40 cuadros que a 180', () => {
  const vuela = fps => { const r = A.resorte(1.1), q = { v: 70, vz: -3, suelo: false }; r.quieto({ ...q, v: 0, suelo: true }, 71); const l = []; for (let i = 0; i < fps * 6; i++) l.push(r.paso(q, 71, 1 / fps, 0)); return l; };
  const a = vuela(40), b = vuela(180); assert.ok(Math.max(...a) > 1.2 && Math.max(...a) < 1.8); assert.ok(Math.abs(a.at(-1) - 1) < .05); assert.ok(Math.abs(Math.max(...a) - Math.max(...b)) < .06);
  const r = A.resorte(2); for (let i = 0; i < 500; i++) assert.ok(Number.isFinite(r.paso({ v: 70, vz: i % 2 ? 40 : -40, suelo: false }, 71, i % 7 ? .1 : 0, i)));
});
test('el vapor: solo con aire húmedo, volando y con flaps', () => {
  const a = { v: 68, flaps: 1, suelo: false };
  assert.equal(A.vapor(a, 1, A.humedo(0, 7, false)).hilo, 0); assert.ok(A.vapor(a, 1, A.humedo(0, 1, false)).hilo > .6); assert.equal(A.humedo(0, null, false), 0, 'sin dato no se inventa');
  assert.equal(A.vapor({ ...a, suelo: true }, 1, 1).hilo, 0); assert.equal(A.vapor({ ...a, flaps: 0 }, 1, 1).hilo, 0); assert.ok(A.vapor(a, 1.3, 1).manto > .5 && A.vapor(a, 1, 1).manto === 0);
});
test('el arcoíris: lluvia fina y sol bajo; nunca de noche, con el cielo cerrado, seco o a mediodía', () => {
  assert.ok(O.arco(.3, 0, 12, .3, 0) > .9); assert.ok(O.arco(0, .8, 12, .3, 0) > .4, 'recién pasada');
  for (const q of [[0, 0, 12, .3, 0], [.3, 0, 46, .3, 0], [.3, 0, 12, 1, 0], [.3, 0, 12, .3, 1], [1, 1, 12, .3, 0], [.3, 0, -2, .3, 0]]) assert.equal(O.arco(...q), 0, String(q));
});
test('las PAPI: cuatro rojas a ras de piso, dos y dos en la senda de 3 grados, cuatro blancas de más arriba', () => {
  const blancas = g => [0, 1, 2, 3].filter(i => O.papi(i, 2000, 2000 * Math.tan(g * Math.PI / 180), 1).c[1] > .6).length;
  assert.deepEqual([.1, 2.7, 3, 3.3, 4].map(blancas), [0, 1, 2, 3, 4]); assert.ok(O.papi(0, 2000, 100, 1).cd > 50 * O.papi(0, 2000, 100, .7).cd); assert.equal(O.papi(0, 2000, 100, -.5).cd, 0);
  const d = O.dondePapi([{ luz: 1, w: 45, cab: [{ p: [0, 0], corr: 0 }, { p: [0, -2000], corr: 0 }] }, { luz: 1, w: 20, cab: [{ p: [0, 0] }, { p: [0, -500] }] }]);
  assert.equal(d.length, 2); assert.ok(d[0].l[0][0] < -30 && d[0].l[0][1] === -300, 'a la izquierda del que llega'); assert.ok(d[1].l[0][0] > 30);
});
test('el lente: oscurece mirando al sol y no con nubes, de noche ni de espaldas', () => {
  assert.ok(O.encandila(5, 8, 0, 0) > .9); for (const q of [[120, 8, 0, 0], [5, 8, .9, 0], [5, 8, 0, 1], [5, -3, 0, 0]]) assert.equal(O.encandila(...q), 0, String(q));
});
