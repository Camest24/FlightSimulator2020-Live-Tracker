// La pantalla del asiento (static/vista/ife.js): textos y juegos
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const I = require('../static/vista/ife.js');
const dado = (n = 7) => () => (n = n * 16807 % 2147483647) / 2147483647;

test('todos los idiomas de la hojita tienen todas las palabras', () => {
  const F = require('../static/vista/folleto.js'); assert.deepEqual(Object.keys(I.T).sort(), F.IDIOMAS.slice().sort());
  for (const [k, t] of Object.entries(I.T)) { const l = t.split('|'); assert.equal(l.length, I.PAL.length, k); assert.ok(l.every(x => x.trim()), k); }
});
test('parejas: dos iguales se quedan, dos distintas se tapan', () => {
  const j = I.juegos.parejas(dado()), par = j.l.indexOf(j.l[0], 1), otra = j.l.findIndex(x => x !== j.l[0]);
  j.tocar(0); j.tocar(otra); assert.equal(j.vistas.size, 0); j.tocar(0); assert.deepEqual(j.abiertas, [0]); j.tocar(par); assert.equal(j.vistas.size, 2); assert.equal(j.tocar(0), false);
  for (let v = 0; v < 8; v++) j.l.forEach((x, i) => { if (x === v) j.tocar(i); }); assert.ok(j.fin);
});
test('buscaminas: el primer toque nunca explota, y sin minas se gana', () => {
  for (let s = 1; s < 60; s++) { const j = I.juegos.minas(dado(s)), i = s % 54; j.tocar(i); assert.equal(j.minas.size, 9); assert.ok(!j.perdio); assert.equal(j.num(i), 0); for (let k = 0; k < 54; k++) if (!j.minas.has(k)) j.tocar(k); assert.ok(j.gano && !j.perdio); }
  const j = I.juegos.minas(dado()); j.tocar(0); const m = [...j.minas][0]; j.tocar(m, true); assert.equal(j.tocar(m), false); j.tocar(m, true); j.tocar(m); assert.ok(j.perdio && j.fin);
});
test('cuatro en línea: la pantalla gana si puede y tapa si vas a ganar', () => {
  let j = I.juegos.cuatro(dado()); for (const c of [0, 1, 2]) j.t[35 + c] = 1; j.responder(); assert.equal(j.t[38], 2);
  j = I.juegos.cuatro(dado()); for (const c of [0, 1, 2]) { j.t[35 + c] = 2; } j.responder(); assert.equal(j.gano, 2); assert.equal(j.tocar(5), false);
  for (let s = 1; s < 40; s++) { const a = dado(s), p = I.juegos.cuatro(a); for (let n = 0; n < 60 && !p.fin; n++) if (p.tocar(Math.floor(a() * 7))) p.responder(); assert.ok(p.fin); const u = p.t.filter(x => x === 1).length, d = p.t.filter(x => x === 2).length; assert.ok(u - d === 0 || u - d === 1); }
});
test('preguntas: la respuesta buena sigue siendo la buena al revolverlas', () => {
  for (const id of ['es', 'en', 'ja']) { const j = I.juegos.preguntas(dado(), id), b = I.PREGUNTAS[id] || I.PREGUNTAS.en; assert.equal(j.l.length, 6); for (const q of j.l) assert.equal(q.o[q.bien], b.find(x => x[0] === q.q)[1]); while (!j.fin) { j.tocar(j.l[j.i].bien); j.seguir(); } assert.equal(j.puntos, 6); }
});
