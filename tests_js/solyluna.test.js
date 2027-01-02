// solyluna.js: el sol, la luna y el aire de la cámara en tierra
const { test } = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path');
const S = require('../static/vista/solyluna.js'), N = require('../static/vista/nocturno.js'), Luz = require('../static/vista/luz.js'), html = fs.readFileSync(path.join(__dirname, '../static/vista/index.html'), 'utf8');

test('con el sol ya escondido abajo, al avión en crucero todavía le da, y cada vez más naranja', () => {
  assert.equal(S.arriba(-1.2, 8.6).f, 1); assert.ok(S.arriba(-3, 8.6).f > .4); assert.equal(S.arriba(-5, 8.6).f, 0);
  assert.ok(S.arriba(-1.2, 0).f < .01, 'parado en el suelo ya no le da'); assert.equal(S.arriba(40, 8.6).peso, 0);      // de día no cambia nada
  const a = S.arriba(3, 8.6).c, b = S.arriba(-3, 8.6).c; assert.ok(b[1] < a[1] && b[2] < a[2]);
});

test('el disco: blanco arriba, dorado y achatado abajo', () => {
  const alto = S.disco(46), bajo = S.disco(1); assert.equal(alto.dora, 0); assert.ok(bajo.dora === 1 && bajo.alto < .9 && alto.alto === 1 && alto.fuerza > bajo.fuerza * 10);
  for (let e = -10; e <= 90; e += 2) for (const v of S.disco(e).tinte) assert.ok(v >= 0 && v <= 1);
});

test('el destello del fuselaje pasa una vez y dura pocos segundos', () => {
  const eje = [0, 0, -1], s = [Math.cos(.8) * .8, Math.sin(.8), -Math.cos(.8) * .6];      // el sol de lado: justo detrás del avión no hay destello
  let n = 0, veces = 0, antes = false;
  for (let t = -60; t < 60; t += .5) { const z = t * .237, l = Math.hypot(z, 8.6), f = S.destello(s, [0, -8.6 / l, z / l], eje) > .3; n += f; if (f && !antes) veces++; antes = f; }
  assert.equal(veces, 1); assert.ok(n * .5 > 1 && n * .5 < 15, 'dura ' + n * .5);
});

test('en vivo la luz pasa de una hora a otra sin saltos', () => {
  const H = Function('return ' + html.match(/^const HORAS = (\{[\s\S]*?\} \});/m)[1])(); assert.deepEqual(S.deHora(H, -20).alto, H.noche.alto); assert.deepEqual(S.deHora(H, 80).alto, H.dia.alto);
  for (let e = -12; e < 40; e += .2) { const a = S.deHora(H, e), b = S.deHora(H, e + .2); for (const k of ['alto', 'op', 'hor', 'cSol', 'cAmb']) a[k].forEach((v, i) => assert.ok(Math.abs(v - b[k][i]) < .05, k + ' a ' + e)); assert.ok(Math.abs(a.noche - b.noche) < .05); }
});

test('para probar la luna se encuentra un día con esa fase y la luna alta', () => {
  const luna = (d, z, y) => N.astros(Luz, 6.16, -75.42, { dia: d, zulu: z, anio: y }).luna; for (const mes of [0, 4, 8]) for (const [f, a, b] of [['Llena', .96, 1.01], ['Creciente', .25, .7], ['Menguante', .2, .75]]) { const q = S.cuando(f, luna, -75.42, new Date(Date.UTC(2027, mes, 2))), l = luna(q.dia, q.zulu, q.anio); assert.ok(l.llena >= a && l.llena <= b && l.el >= 20, f + ' ' + mes + ' ' + JSON.stringify(l)); }
});

test('el aire se cambia solo si index.html sigue como se espera, y la foto de la luna está', () => {
  assert.match(S.aireDe(html), /\.0075,\.0155,\.0335/); assert.throws(() => S.aireDe('nada')); assert.ok(fs.statSync(path.join(__dirname, '../static/vista/luna.webp')).size < 90000);
});
