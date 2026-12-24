// «Experiencias reales», el globo, el avioncito y la TV de la pantalla del asiento (static/vista)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const R = require('../static/vista/ratos.js'), G = require('../static/vista/globo.js'), A = require('../static/vista/avioncito.js'), I = require('../static/vista/ife.js'), U = require('../static/vista/tubo.js');
const cerca = (a, b, e) => assert.ok(Math.abs(a - b) < e, a + ' ≠ ' + b);

test('el cielo: Sirio alta a medianoche en diciembre desde Bogotá y la Polar siempre al norte, a la altura de la latitud', () => {
  const s = R.cielo(6.752, -16.72, 4.7, -74.1, 5 * 3600, 355); assert.ok(s[1] > 55 && s[1] < 75);
  for (const h of [0, 6, 12, 18]) { const [az, al] = R.cielo(2.53, 89.26, 40, -74, h * 3600, 100); cerca(al, 40, 1.2); assert.ok(az < 2 || az > 358); }
  for (const [, l] of R.FIGURAS) for (const p of l) for (const i of p) assert.ok(R.ESTRELLAS[i], 'estrella ' + i);
  for (const [n, l] of R.FIGURAS) for (const [a, b] of l) { const p = R.ESTRELLAS[a], q = R.ESTRELLAS[b], d = Math.hypot((((p[1] - q[1] + 36) % 24) - 12) * 15 * Math.cos(p[2] * Math.PI / 180), p[2] - q[2]); assert.ok(d < 24, n + ' ' + a + '-' + b + ' ' + d); }
});
test('a qué lado queda, a qué hora del reloj, y los minutos de verdad a x4', () => {
  assert.equal(R.lado(10, 350), 20); assert.equal(R.lado(350, 10), -20); assert.equal(Math.abs(R.lado(180, 0)), 180);
  assert.deepEqual([0, 90, -90, 180, -60].map(R.reloj12), [12, 3, 9, 6, 10]);
  assert.equal(R.reales(60, 4), 15); assert.equal(R.reales(60, 1), 60); assert.equal(R.reales(60, undefined), 60); assert.equal(R.reales(null, 4), null);
});
test('las palabras son las del destino, y nunca el idioma que ya lees', () => {
  assert.equal(R.otroIdioma('JP', 'es'), 'ja'); assert.equal(R.otroIdioma('CO', 'es'), 'en'); assert.equal(R.otroIdioma('US', 'en'), 'es'); assert.equal(R.otroIdioma(null, 'es'), 'en');
  for (const [k, l] of Object.entries(R.FRASES)) { assert.equal(l.length, 8, k); assert.ok(I.T[k], k); } assert.deepEqual(Object.keys(R.ES).sort(), Object.keys(R.EN).sort()); assert.equal(R.EJERCICIOS.es.length, R.EJERCICIOS.en.length);
});
test('el sol del globo cae donde lo ve el avión', () => {
  let [la, lo] = G.subsolar(10, -75, 0, 90); cerca(la, 10, .01); cerca(lo, -75, .01); [la, lo] = G.subsolar(0, 0, 90, 0); cerca(la, 0, .01); cerca(lo, 90, .01); [la] = G.subsolar(50, 20, 0, 0); cerca(la, 40, .01);
  const v = G.ver([5, -75], [5, -75]); cerca(v[0], 0, 1e-9); cerca(v[1], 0, 1e-9); cerca(v[2], 1, 1e-9); assert.ok(G.ver([5, 105], [5, -75])[2] < 0); assert.ok(G.ver([20, -75], [5, -75])[1] < 0 && G.ver([5, -60], [5, -75])[0] > 0);
  const p = G.deMerc([.5, .5]); cerca(p[0], 0, 1e-9); cerca(p[1], 0, 1e-9);
});
test('hay un avioncito para cada avión de la vista, con sus motores', () => {
  const html = require('node:fs').readFileSync(__dirname + '/../static/vista/index.html', 'utf8'), l = [...new Set([...html.matchAll(/data-v="(a?\d{3}|e170|atr)"/g)].map(m => m[1]))]; for (const t of ['a320', '737', '787', '777', 'a330', '747', 'e170', 'atr']) assert.ok(A.TIPOS[t], t); for (const t of l) assert.ok(A.TIPOS[t] || t === '320', t);
  assert.equal(A.TIPOS['747'].motores.length, 2); assert.ok(A.TIPOS.atr.helice);
});
test('la TV y Spotify usan el reproductor oficial de cada uno', () => {
  assert.match(U.direccion({ vivo: 'UCabc' }, 'x'), /^https:\/\/www\.youtube\.com\/embed\/live_stream\?channel=UCabc&autoplay=1/);
  assert.equal(U.direccion({ spotify: 'playlist-37i9dQZF1DX10zKzsJ2jva' }, 'x'), 'https://open.spotify.com/embed/playlist/37i9dQZF1DX10zKzsJ2jva?theme=0');
});
