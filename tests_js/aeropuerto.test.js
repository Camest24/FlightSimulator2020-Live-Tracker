// El aeropuerto dibujado de cerca en la vista de pasajero (static/vista/aeropuerto.js).
const test = require('node:test');
const assert = require('node:assert');
const A = require('../static/vista/aeropuerto.js');

const D = { pistas: [{ w: 45, luz: true, cab: [{ n: '01', corr: 0, als: true, p: [0, 1500] }, { n: '19', corr: 300, als: false, p: [0, -1500] }] }],
  losas: [[0, [100, 0, 200, 0, 200, 100, 100, 100, 100, 0]], [1, [1, 1]]],
  calles: [[50, 0, 50, 90, 23, 2], [50, 90, 150, 90, 36, 0], [9, 9, 9, 9, 23, 0]], puestos: [[150, 60, 90, 22, 1], [170, 60, 90, 8, 0]] };
const abanico = p => p.slice(2).map((_, i) => [0, i + 1, i + 2]);

test('todo el piso queda en una sola malla, con lo de encima al final', () => {
  const s = A.armarPiso(D, abanico), n = s.K.length;
  assert.equal(s.P.length, n * 3); assert.equal(s.Q.length, n * 4); assert.ok(s.I.length % 3 === 0 && s.I.every(i => i >= 0 && i < n));
  assert.ok([...s.P, ...s.Q].every(Number.isFinite));                      // una calle sin largo no rompe nada
  assert.deepEqual([...new Set(s.K)], [0, 6, 2, 4, 3, 5]);                 // losa, puestos, calles, líneas, pista y sus números
  assert.equal(s.K.filter(t => t === 5).length, 8);
});

test('luces: verdes en el umbral, corrido si la pista lo tiene, y azules en las calles', () => {
  const l = A.luces(D), es = (p, r, g) => Math.abs(p[2][0] - r) < .1 && Math.abs(p[2][1] - g) < .1;
  assert.ok(l.filter(p => es(p, .2, 1)).every(p => p[1] === 1500 || p[1] === -1200));
  assert.ok(l.some(p => p[1] === 2400)); assert.ok(!l.some(p => p[1] < -1510));      // aproximación solo del lado que la tiene
  assert.ok(l.some(p => p[2][2] === 1)); assert.ok(A.luces({ ...D, pistas: [] }, 1).length <= 2);
});

test('cada fila de luces de aproximación va al suelo que tiene debajo, y escondida mientras no se sabe', () => {
  const l = A.luces(D), f = A.filasDe(l); assert.equal(f.length, 30); assert.equal(f.find(x => x.l.length === 9).l.length, 9);
  for (const x of f) for (const i of x.l) assert.ok(Math.hypot(l[i][0] - x.x, l[i][1] - x.z) < 12.1);
  assert.ok(Math.abs(A.alturaLuz(-35) + 34.4) < 1e-9); assert.ok(A.alturaLuz(null) < -1000);      // en Rionegro el suelo baja 35 m y flotaban
});

test('en los puestos de avioneta no se parquean aviones de aerolínea, y siempre salen los mismos', () => {
  const d = { puestos: Array.from({ length: 200 }, (_, i) => [i * 40, 7, 0, i % 2 ? 22 : 9, 1]) }, o = A.ocupados(d);
  assert.ok(o.every(p => p[3] === 22)); assert.ok(o.length > 40 && o.length < 80); assert.deepEqual(A.ocupados(d), o);
});

test('un aeropuerto sin aviones parqueados (Cali) también lleva color: sin él la vista se congelaba', () => {
  const s = require('node:fs').readFileSync(require('node:path').join(__dirname, '../static/vista/aeropuerto.js'), 'utf8');
  assert.deepEqual(A.ocupados({ puestos: [] }), []); assert.ok(s.indexOf('a.av.setColorAt(0,') > 0 && s.indexOf('a.av.setColorAt(0,') < s.indexOf('a.puestos.forEach((p, i)'));
});

// Con el terreno nuevo solo se carga paisaje2.js: `Paisaje` no existe. armar() lo usaba, fallaba y se reintentaba sin parar, y
// la vista se quedaba sin pista, sin luces y sin aviones parqueados
test('el aeropuerto se arma con cualquiera de los dos terrenos', () => {
  const s = require('node:fs').readFileSync(require.resolve('../static/vista/aeropuerto.js'), 'utf8');
  assert.ok(!/raiz\.Paisaje\.mercY/.test(s) && /\(raiz\.Paisaje2 \|\| raiz\.Paisaje\)\.mercY/.test(s));
  assert.equal(typeof require('../static/vista/paisaje2.js').mercY, 'function'); assert.equal(typeof require('../static/vista/paisaje.js').mercY, 'function');
});

test('los edificios: paredes hacia afuera, cimientos bajo tierra y un techo por edificio', () => {
  const { armarEdificios } = require('../static/vista/aeropuerto.js'), abanico = p => p.slice(2).map((_, i) => [0, i + 1, i + 2]);
  const caja = [0, 0, 40, 0, 40, 20, 0, 20], alreves = [0, 20, 40, 20, 40, 0, 0, 0];
  for (const c of [caja, alreves]) { const s = armarEdificios([[2, 13, c]], abanico); assert.equal(s.I.length, 4 * 6 + 2 * 3);
    for (let i = 0; i < 16; i++) { const x = s.P[i * 3] * 1000 - 20, z = s.P[i * 3 + 2] * 1000 - 10; assert.ok(x * s.N[i * 3] + z * s.N[i * 3 + 2] > 0); assert.equal(s.N[i * 3 + 1], 0); }
    const y = s.P.filter((_, i) => i % 3 === 1); assert.ok(Math.min(...y) < 0); assert.ok(Math.abs(Math.max(...y) - .013) < 1e-9); }
  const dos = armarEdificios([[0, 6, caja], [2, 9, caja], [0, 5, [1, 1]]], abanico); assert.equal(dos.P.length, 2 * 20 * 3); assert.ok(dos.I.every(i => i < 40));
});

test('la terminal lleva alero y pasarelas, solo en los puestos de puerta que tiene cerca', () => {
  const { armarEdificios, pasarelas } = require('../static/vista/aeropuerto.js'), abanico = p => p.slice(2).map((_, i) => [0, i + 1, i + 2]), t = [1, 13, [-60, -40, 60, -40, 60, -20, -60, -20]];
  const s = armarEdificios([t], abanico), x = s.P.filter((_, i) => i % 3 === 0), y = s.P.filter((_, i) => i % 3 === 1); assert.ok(Math.max(...x) > .0608 && Math.max(...x) < .0623); assert.ok(Math.abs(Math.max(...y) - .013) < 1e-9); assert.ok(s.P.every(Number.isFinite) && s.N.every(Number.isFinite));
  const puerta = [0, 15, 0, 21, 1], p = pasarelas([t], [puerta, [0, 15, 0, 21, 0], [0, 400, 0, 21, 1], [30, 15, 0, 10, 1]]); assert.equal(p.length, 1);
  assert.ok(p[0][0] < -2 && p[0][1] < 5 && Math.abs(p[0][4] + 20) < .01, 'sale de la puerta izquierda de adelante y llega a la pared: ' + p[0]);
  assert.ok(armarEdificios([t], abanico, [puerta]).P.length > s.P.length); assert.equal(pasarelas([], [puerta]).length, 0);
});

test('la sombra marca su propio bit: las nubes y la niebla se pintan encima', () => {
  const s = require('fs').readFileSync(require('path').join(__dirname, '../static/vista/aeropuerto.js'), 'utf8');
  assert.ok(/SOMBRA\.stencilWriteMask = 4/.test(s) && /SOMBRA\.stencilFuncMask = 7/.test(s)); assert.equal((s.match(/onAfterRender = soltarBit/g) || []).length, 3);
});

test('con el morro, cada edificio se apoya en su suelo y ninguno queda en el aire ni tapado', () => {
  const { armarEdificios, asentar } = require('../static/vista/aeropuerto.js'), abanico = p => p.slice(2).map((_, i) => [0, i + 1, i + 2]);
  assert.deepEqual(asentar([0, 0, .1, -4], 12, 2), [0, 0]); assert.deepEqual(asentar([0, -14, -14, -14], 12, 1), [0, 8], 'la terminal sigue a la altura de las pasarelas, con paredes más hondas');
  for (const h of [[-40, -38, -35, -41], [-5, -30, -28, -3], [20, 22, 31, 24]]) { const [b, f] = asentar(h, 8, 0); assert.ok(b - 9 - f <= Math.min(...h) - 2, 'en el aire'); assert.ok(b + 8 > Math.max(...h), 'tapado'); }
  const s = armarEdificios([[0, 6, [0, 0, 40, 0, 40, 20, 0, 20]], [2, 9, [100, 0, 140, 0, 140, 20, 100, 20]]], abanico); assert.deepEqual(s.E.map(c => [c.ini, c.fin]), [[0, 20], [20, 40]]);
});

test('el asfalto que el juego trae por fuera del aeropuerto se recorta: en el morro quedaba como una raya en el cielo', () => {
  const { alRas } = require('../static/vista/aeropuerto.js'), d = { losas: [[1, [-500, 300, 500, 300, 500, 310, -500, 310]], [0, [-50, -50, 200, -50, 200, 50, -50, 50]], [0, [-10, -10, 10, -10, 10, 10]]], calles: [[0, 0, 300, 0, 20, 1], [0, 200, 50, 200, 20, 0], [0, 0, 50, 0, 20, 2]], pistas: [], puestos: [] };
  for (const cerco of [[[-100, -100], [100, -100], [100, 100], [-100, 100]], [[-100, 100], [100, 100], [100, -100], [-100, -100]]]) { const r = alRas(d, cerco);
    assert.equal(r.losas.length, 2, 'la carretera se va'); assert.equal(Math.max(...r.losas[0][1].filter((_, i) => i % 2 === 0)), 125); assert.deepEqual(r.losas[1], d.losas[2]); assert.deepEqual(r.calles, [[0, 0, 125, 0, 20, 1], [0, 0, 50, 0, 20, 2]]); }
  assert.equal(alRas(d, null), d, 'con el paisaje viejo no cambia nada'); assert.equal(d.losas.length, 3);
});
