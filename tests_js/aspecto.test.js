// Cómo se ve cada pasajero en la vista 3D (static/vista/aspecto.js): como dice su ficha.
const test = require('node:test');
const assert = require('node:assert');
const { aspecto, semilla, LARGO, MONO, CALVO } = require('../static/vista/aspecto.js');
const muchos = (s, e, n = 400) => Array.from({ length: n }, (_, i) => aspecto(s, e, semilla('p' + i))), parte = (l, f) => l.filter(f).length / l.length;

test('José, de 35 años, nunca parece una abuela', () => {
  assert.ok(muchos('M', 35).every(p => p.canas === 0 && p.pelo !== LARGO && p.pelo !== MONO));
  assert.ok(muchos('F', 35).every(p => p.canas === 0 && !p.barba && p.pelo !== CALVO && p.pelo !== 0));
});
test('las canas llegan con la edad', () => {
  const c = [39, 50, 60, 74].map(e => muchos('M', e).reduce((a, p) => a + p.canas, 0) / 400);
  assert.equal(c[0], 0); assert.ok(c[1] < .3 && c[1] < c[2] && c[2] < c[3] && c[3] > .9, String(c));
});
test('la niñez se nota en el tamaño, y sin barba ni calva', () => {
  const n = muchos('M', 7); assert.ok(n.every(p => p.nino && p.talla < .9 && !p.barba && p.pelo !== CALVO && p.canas === 0));
  assert.ok(muchos('M', 17).every(p => !p.barba)); assert.ok(aspecto('F', 4, 9).talla < aspecto('F', 12, 9).talla);
});
test('cada persona se ve siempre igual, y distinta de las demás', () => {
  assert.deepEqual(aspecto('F', 40, 77), aspecto('F', 40, 77)); assert.ok(new Set(muchos('F', 40).map(p => p.piel.toFixed(3))).size > 300);
  const g = parte(muchos('M', 30), p => p.barba); assert.ok(g > .2 && g < .45, String(g));
});
test('sin sexo ni edad no se inventa nada raro', () => {
  assert.ok(muchos(null, null).every(p => p.canas < .3 && !p.barba && Number.isFinite(p.talla)));
});
test('la cara sigue a cómo se siente cada uno', () => {
  const { gesto } = require('../static/vista/aspecto.js'), ve = a => { const s = new Set(); for (let t = 0; t < 120; t++) s.add(gesto(a, 0, false, t, 1)); return s; };
  assert.ok(ve(90).has('feliz') && !ve(90).has('triste')); assert.ok(ve(20).has('triste') && !ve(20).has('feliz')); assert.deepEqual([...ve(50)], ['normal']);
  assert.equal(gesto(90, .8, true, 0, 0), 'susto'); assert.equal(gesto(90, .8, false, 0, 0, .9), 'triste'); assert.equal(gesto(90, 0, true, 0, 0), 'normal'); assert.ok(ve(null).size);
});
test('no todo el mundo viaja con maleta, y cada quien trae siempre lo mismo', () => {
  const { equipaje } = require('../static/vista/aspecto.js'), n = {}; let arriba = 0; for (let i = 0; i < 4000; i++) { const e = equipaje(i * 7919, false); assert.deepEqual(e, equipaje(i * 7919, false)); n[e.es] = (n[e.es] || 0) + 1; if (e.arriba) arriba++; if (e.es === 'maleta') assert.ok(e.arriba); if (e.es === 'bolso' || !e.es) assert.ok(!e.arriba); }
  const de = k => n[k] / 4000; assert.ok(Math.abs(de('maleta') - .4) < .04 && Math.abs(de('morral') - .26) < .04 && Math.abs(de('bolso') - .2) < .04 && Math.abs(de('') - .14) < .04, JSON.stringify(n)); assert.ok(arriba < 2400);
  for (let i = 0; i < 50; i++) assert.equal(equipaje(i, true).es, '');
});
test('cada quien va en lo suyo, siempre igual, y de noche duermen más', () => {
  const A = require('../static/vista/aspecto.js'), c = {}; let d = 0, n = 0, al = 0; for (let s = 1; s < 1500; s++) { const sem = s * 48271, { po, fase } = A.propio(sem); assert.deepEqual(A.propio(sem), { po, fase }); d += A.duerme(po, 0, false); n += A.duerme(po, 1, false); assert.equal(A.duerme(po, 1, true), false); const p = A.pose(sem, po, { duerme: A.duerme(po, 0, false), ventana: s % 3 === 0 }); c[p.hace] = (c[p.hace] || 0) + 1; al += p.almohada; }
  assert.ok(n > d * 2 && al > 40); for (const k of ['duerme', 'libro', 'celu', 'ventana', 'nada']) assert.ok(c[k] > 60, k + ' ' + c[k]);
});
test('la cabeza escoge un punto y se queda, sin saltos ni vueltas raras', () => {
  const A = require('../static/vista/aspecto.js'); for (const s of [77, 1234567]) { let a = A.mirada(s, 0), quieto = 0, n = 0; for (let t = 1 / 60; t < 120; t += 1 / 60) { const b = A.mirada(s, t); assert.ok(Math.abs(b.y - a.y) < .13 && Math.abs(b.y) < 1); quieto += Math.abs(b.y - a.y) < 1e-9; n++; a = b; } assert.ok(quieto / n > .7); }
});
test('la pantalla alumbra la cara solo con la cabina oscura', () => {
  const A = require('../static/vista/aspecto.js'); assert.equal(A.resplandor('cine', 0, 1, 1), null); assert.equal(A.resplandor('', 1, 1, 1), null); const r = A.resplandor('mapa', 1, 1, 1); assert.ok(r[2] > r[0] && r[0] > 1);
});
