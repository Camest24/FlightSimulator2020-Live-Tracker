// Los juegos de la revista de a bordo (static/vista/revista.js): se juegan con el dedo
const { test } = require('node:test');
const assert = require('node:assert');
const V = require('../static/vista/revista.js');

const N = 15, M = 17;
const pasos = (c, q) => [[1, -N], [2, 1], [4, N], [8, -1]].filter(([s]) => c[q] & s).map(([, d]) => q + d);
const solucion = c => { const v = new Map([[0, null]]), l = [0]; for (const q of l) for (const p of pasos(c, q)) if (!v.has(p)) { v.set(p, q); l.push(p); } const r = []; for (let q = N * M - 1; q !== null; q = v.get(q)) r.unshift(q); return r; };

test('el laberinto se resuelve siguiendo el camino, y se puede devolver', () => {
  const c = V.laberinto(N, M, V.dado('x')), e = {}, j = V.jugarLaberinto(c, N, M, e), s = solucion(c);
  for (const q of s.slice(1)) assert.ok(j.mueve(q));
  assert.ok(j.gano()); assert.deepEqual(e.camino, s);
  assert.ok(j.mueve(s[3])); assert.equal(e.camino.length, 4); assert.ok(!j.gano());
});

test('el avión no atraviesa paredes ni salta a la pista', () => {
  const c = V.laberinto(N, M, V.dado('y')), e = {}, j = V.jugarLaberinto(c, N, M, e);
  assert.equal(j.mueve(N * M - 1), false); assert.deepEqual(e.camino, [0]);
  let r = 7; for (let i = 0; i < 3000; i++) { r = r * 1103515245 + 12345 & 0x7fffffff; j.mueve(r % (N * M)); }
  for (let i = 1; i < e.camino.length; i++) assert.ok(pasos(c, e.camino[i - 1]).includes(e.camino[i]));
  assert.equal(new Set(e.camino).size, e.camino.length);
});

test('la sopa acepta cada palabra al derecho y al revés, y ninguna otra cosa', () => {
  const so = V.sopa(['Medellín', ...V.TX.es.palabras], 13, V.dado('z')), e = {}, j = V.jugarSopa(so, e);
  so.puestas.forEach((w, i) => { const a = w.y * 13 + w.x, b = a + (w.p.length - 1) * (w.b * 13 + w.a), [p, q] = i % 2 ? [b, a] : [a, b]; j.baja(p); j.mueve(q); assert.ok(j.suelta()); assert.equal(e.halladas.length, i + 1); });
  assert.ok(j.gano());
  j.baja(0); j.mueve(1); j.suelta(); assert.equal(e.halladas.length, so.puestas.length);
});

test('lo que llevas sigue ahí al volver a sacar la revista', () => {
  const c = V.laberinto(N, M, V.dado('x')), e = {}, s = solucion(c); V.jugarLaberinto(c, N, M, e).mueve(s[1]);
  const o = JSON.parse(JSON.stringify(e)); V.jugarLaberinto(c, N, M, o); assert.deepEqual(o.camino, [0, s[1]]);
});
