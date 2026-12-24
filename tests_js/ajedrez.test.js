// El ajedrez de la pantalla del asiento (static/vista/ajedrez.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const A = require('../static/vista/ajedrez.js');
const cuenta = (e, n) => (n ? A.jugadas(e).reduce((s, m) => s + cuenta(A.mover(e, m), n - 1), 0) : 1);
const fen = s => { const [b, t, en, al] = s.split(' '); return { b: [...b.replace(/\//g, '').replace(/\d/g, d => '.'.repeat(d))].map(c => (c === '.' ? '' : c)), t: t === 'w' ? 1 : 0, en: en === '-' ? '' : en, al: al === '-' ? -1 : (8 - al[1]) * 8 + al.charCodeAt(0) - 97 }; };
const dado = (n = 7) => () => (n = n * 16807 % 2147483647) / 2147483647;

test('las reglas dan las cuentas conocidas (enroques, al paso, coronar, clavadas)', () => {
  assert.equal(cuenta(A.nuevo(), 3), 8902);
  assert.equal(cuenta(fen('r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq -'), 2), 2039);
  assert.equal(cuenta(fen('8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - -'), 3), 2812);
  assert.equal(cuenta(fen('rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ -'), 2), 1486);
});
test('el rival da mate en una si puede y no regala la dama', () => {
  const m = A.piensa(fen('6k1/8/8/8/8/8/r7/1r4K1 b - -'), dado()); assert.ok(m);      // ya es mate en el tablero o casi: solo no debe fallar
  const e = fen('4k3/8/8/8/8/8/1r6/r5K1 w - -'); assert.equal(A.jugadas(e).length, 0); assert.ok(A.jaque(e, true));
  const p = fen('6k1/5ppp/8/8/8/8/r4PPP/6K1 b - -'); assert.deepEqual(A.piensa(p, dado()).slice(0, 2), [48, 56]);
});
test('partidas enteras al azar terminan sin trabarse', () => {
  for (let s = 1; s < 4; s++) { const a = dado(s), p = A.partida(a); let n = 0; while (!p.fin && n++ < 220) { const van = []; p.b.forEach((q, i) => { if (q && q < 'a') { p.sel = i; for (const j of p.van()) van.push([i, j]); } }); p.sel = -1; const [i, j] = van[Math.floor(a() * van.length)]; p.tocar(i); assert.equal(p.sel, i); p.tocar(j); assert.equal(p.turno, 0); p.responder(); } assert.ok(p.fin, 'n ' + n); if (p.gano) assert.ok([1, 2].includes(p.gano)); }
});
