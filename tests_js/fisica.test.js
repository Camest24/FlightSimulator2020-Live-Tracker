// Cómo se mueve el avión y cómo está el cielo en la vista de pasajero (static/vista/fisica.js, clima.js, memoria.js)
'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), F = require('../static/vista/fisica.js'), C = require('../static/vista/clima.js'), M = require('../static/vista/memoria.js');
const AIRE = { suelo: false, g: 1, ias: 250, gs: 420, peso: .75 };

test('una curva pareja no es turbulencia; un sacudón sí', () => {
  assert.equal(F.turbulencia({ g: 1 / Math.cos(30 * Math.PI / 180), banqueo: 30 }), 0); assert.equal(F.turbulencia({ g: 1.01 }), 0);
  assert.ok(F.turbulencia({ g: 1.25 }) > .5 && F.turbulencia({ g: .75 }) > .5); assert.equal(F.turbulencia({ g: 1.4, suelo: true }), 0); assert.equal(F.turbulencia({}), 0);
});
const asienta = (d, blanda = 1, mueve = 0, s = 12) => { const a = F.ala(blanda); let lo = 9, hi = -9; for (let t = 0; t < s; t += 1 / 60) { const f = a(1 / 60, t, d, mueve); if (t > s / 2) { lo = Math.min(lo, f); hi = Math.max(hi, f); } } return { m: (lo + hi) / 2, r: hi - lo }; };
test('el ala cuelga en la puerta, sube con la velocidad y se dobla más con el avión lleno', () => {
  const puerta = asienta({ suelo: true, ias: 0, gs: 0 }), corre = asienta({ suelo: true, ias: 130, gs: 130 }), vuela = asienta(AIRE), lleno = asienta({ ...AIRE, peso: 1 }), vacio = asienta({ ...AIRE, peso: .5 }), gira = asienta({ ...AIRE, g: 1.3 });
  assert.ok(puerta.m < -.08 && corre.m > puerta.m + .2 && vuela.m > corre.m && lleno.m > vacio.m + .08 && gira.m > vuela.m + .08); assert.ok(asienta({ suelo: true, ias: 120, gs: 120, frenos: 1 }).m < corre.m - .15);
});
test('con turbulencia el ala se mece más, sin volverse loca ni a pocos cuadros', () => {
  for (const b of [1, 4]) assert.ok(asienta(AIRE, b, 1).r > asienta(AIRE, b, 0).r * 2); const a = F.ala(1); for (let t = 0; t < 60; t += .25) { const f = a(.25, t, { ...AIRE, g: 2 }, 1); assert.ok(f >= -.4 && f <= .95); }
});
const rms = (e, q) => { let s = 0, n = 0; for (let t = 0; t < 40; t += 1 / 120) { s += F.vibra(t, e)[q] ** 2; n++; } return Math.sqrt(s / n); };
test('la vibración queda en lo medido: milímetros en crucero, cerca de un centímetro en turbulencia', () => {
  const y = rms({}, 'y'), f = rms({ aire: 1 }, 'y'), p = rms({ tierra: 1 }, 'y'), r = rms({ tierra: .8, reversa: 1 }, 'y'); assert.ok(y > .0004 && y < .0015, y); assert.ok(f > .004 && f < .012, f); assert.ok(p > y * 2 && r > p); assert.ok(rms({ aire: 1 }, 'ban') < .006);
  const g = { golpe: { hace: .1, k: 1 } }; assert.ok(F.vibra(1, g).y < F.vibra(1, {}).y - .008); assert.equal(F.vibra(1, { golpe: { hace: 5, k: 1 } }).y, F.vibra(1, {}).y);
});
test('la frenada se nota igual a x1 y a x4', () => {
  for (const k of [1, 4]) { const f = F.frenada(); let u = 0; for (let t = 0, v = 140; v > 60; t += .5, v -= 2.5 * k) u = f({ suelo: true, gs: v, ritmo: k }, t); assert.ok(u > .6, k + ' ' + u); } const g = F.frenada(); let u = 0; for (let t = 0; t < 20; t += .5) u = g({ suelo: true, gs: 60 }, t); assert.equal(u, 0);
});
test('a la derecha baja el alerón izquierdo, sube el derecho y ayuda el freno de aire de ese lado', () => {
  const m = F.mandos({ aleron: 1 }); assert.ok(m.izq.ale > 0 && m.der.ale < 0 && m.der.spo > .3 && m.izq.spo === 0); const s = F.mandos({ suelo: true, frenos: 1, aleron: .1 }); assert.ok(s.izq.spo === 1 && s.der.spo === 1); const n = F.mandos({}); assert.ok(n.izq.ale === 0 && n.der.spo === 0);
});
test('sin saber del cielo quedan las nubes de siempre; despejado, ninguna; cubierto, la capa', () => {
  const n = C.cielo({}, 5); assert.ok(n.racimos === 1 && n.capa === 0 && n.sombra === 0 && n.lluvia === 0); assert.equal(C.cielo({ cielo: { cubre: 0, base: null, techo: null } }, 5).racimos, 0);
  const o = { cielo: { cubre: 1, base: 10000, techo: 14000 }, precip: 4 }, ab = C.cielo(o, 2.2), ar = C.cielo(o, 9); assert.ok(ab.capa === 1 && ab.sombra === 1 && !ab.arriba && Math.abs(ab.nivel - 3.048) < 1e-6 && ab.lluvia === 1); assert.ok(ar.arriba && ar.sombra === 0 && ar.nivel > 4);
  const p = C.cielo({ cielo: { cubre: .45, base: 6000, techo: 8500 } }, 1); assert.ok(p.capa === 0 && p.sombra === 0 && p.racimos > .5 && p.sube > 1.8); assert.ok(C.cielo({ vis_m: 1200 }, 1).sombra > .5);
});
test('las gotas bajan en la puerta y se acuestan hacia atrás con la velocidad', () => {
  const q = C.gotas(0), v = C.gotas(200); assert.ok(q.ang > 1.2 && v.ang < .2 && v.ang > 0 && v.vel > q.vel * 10 && q.pega === 1 && v.pega === 0); assert.ok(C.gotas(undefined).vel > 0);
});
test('el vapor de los flaps pide aire húmedo, flaps y estar volando', () => {
  const d = { ...AIRE, ias: 150, flaps: 1, agl: 2000, alt: 3000, aire: { precip: 4 } }; assert.ok(C.vapor(d) > .4); assert.equal(C.vapor({ ...d, aire: {} }), 0); assert.equal(C.vapor({ ...d, flaps: 0 }), 0); assert.equal(C.vapor({ ...d, suelo: true }), 0); assert.ok(C.vapor({ ...d, aire: { cielo: { cubre: 1, base: 3500, techo: 8000 } } }) > .2); assert.equal(C.vapor(null), 0);
});
test('tu puesto se recuerda por vuelo y por silla, y solo escribe si algo cambió', () => {
  const m = {}, a = { getItem: k => m[k] || null, setItem: (k, v) => { m[k] = v; } }; let r = M.crear(a, 'v1'); assert.deepEqual(r.leer('8A'), {}); assert.equal(r.guardar('8A', { mesa: 1 }), true); assert.equal(r.guardar('8A', { mesa: 1 }), false); r.guardar('9C', { mesa: 0 });
  r = M.crear(a, 'v1'); assert.deepEqual(r.leer('8A'), { mesa: 1 }); assert.deepEqual(M.crear(a, 'v2').leer('8A'), {}); assert.deepEqual(M.crear({ getItem() { throw 1; }, setItem() { throw 1; } }, 'x').leer('8A'), {}); m[M.LLAVE] = '{malo'; assert.deepEqual(M.crear(a, 'v1').leer('8A'), {});
});

const A = require('../static/vista/aire.js');
const corre = (y, c, alt, s) => { let r; for (let t = 0; t < s; t += 1 / 30) r = y(1 / 30, c, alt); return r; };
test('las nubes cambian de a poco, y si se van a otra altura primero se borran', () => {
  const y = A.pausado(), c = { racimos: .5, sube: 1, capa: 1, nivel: 2, base: 1.4, techo: 2, arriba: false, sombra: 1, lluvia: 0 }; let r = y(.03, c, 0); assert.equal(r.racimos, .5); assert.equal(r.capa, 1);
  r = y(.03, { ...c, sube: 3, nivel: 5, base: 4.4, techo: 5 }, 0); assert.ok(r.sube === 1 && r.racimos < .5 && r.capa < 1); r = corre(y, { ...c, sube: 3, nivel: 5, base: 4.4, techo: 5 }, 0, 8); assert.ok(r.sube === 3 && Math.abs(r.racimos - .5) < 1e-6 && r.nivel === 5 && r.capa === 1);
  assert.ok(corre(y, { ...c, sube: 3, nivel: 5, base: 4.4, techo: 5 }, 4.7, 4).capa < .01);
});
test('con el cielo tapado se va el sol y queda todo gris; despejado no cambia nada', () => {
  const h = { hor: [.6, .75, .95], op: [.6, .7, .9], alto: [.2, .4, .9], cSol: [1, .95, .8], cAmb: [.5, .6, .8], halo: [1, 1, 1], di: ['#fff', 3], franja: 1, gris: 0, claro: 1, ala: 1, he: ['a', 'b', 1] };
  assert.equal(A.nublar(h, 0), h); const r = A.nublar(h, 1), v = c => Math.max(...c) - Math.min(...c); assert.ok(r.di[1] < .2 && r.cSol[0] < .1 && v(r.hor) < v(h.hor) / 3); assert.equal(h.di[1], 3);
});
test('baja a 30 cuadros solo sentado y quieto en crucero; cualquier otra cosa lo devuelve a 60', () => {
  const e = { ahorro: true, crucero: true, ocupado: false, quieto: 20, mueve: 0 }; assert.equal(F.ritmoCuadros(e), 30); for (const c of [{ ahorro: false }, { crucero: false }, { ocupado: true }, { quieto: 2 }, { mueve: .6 }]) assert.equal(F.ritmoCuadros({ ...e, ...c }), 60, JSON.stringify(c));
});
test('en la puerta, quieto y sin nadie caminando, también baja a 30; con gente subiendo o rodando no', () => {
  const e = { ahorro: true, puerta: true, ocupado: false, quieto: 20, mueve: 0 }; assert.equal(F.ritmoCuadros(e), 30);
  for (const c of [{ ahorro: false }, { puerta: false }, { andan: true }, { ocupado: true }, { quieto: 2 }]) assert.equal(F.ritmoCuadros({ ...e, ...c }), 60, JSON.stringify(c));
});
test('la nitidez: 1,5 alcanza para mirar; para leer y para las fotos, todo lo que dé la pantalla', () => {
  const n = (pantalla, m) => F.nitidez({ pantalla, baja: 1, ...m }); assert.equal(n(2), 1.5); assert.equal(n(2, { lee: true }), 2); assert.equal(n(2, { foto: true }), 2);
  assert.equal(n(3), 1.5, 'el celular'); assert.equal(n(3, { lee: true }), 2); assert.equal(n(1), 1, 'el computador no cambia'); assert.equal(n(1, { lee: true }), 1); assert.equal(n(1.25), 1.25);
});
test('si el aparato va lento baja la nitidez de a poco, pero nunca la de la foto ni por debajo de lo legible', () => {
  let b = 1; for (let i = 0; i < 20; i++) b = F.masBaja(b, 40, 2); assert.ok(Math.abs(F.nitidez({ pantalla: 2, baja: b }) - .9) < 1e-9); assert.equal(F.nitidez({ pantalla: 2, baja: b, foto: true }), 2); assert.ok(F.nitidez({ pantalla: 2, baja: b, lee: true }) > F.nitidez({ pantalla: 2, baja: b }));
  assert.ok(F.masBaja(1, 20, 2) < F.masBaja(1, 40, 2), 'más lento, baja más'); assert.equal(F.masBaja(1, 20, .8), 1, 'una pantalla chica ya no tiene de dónde');
});
test('abrir la vista siempre es lento: esos segundos no cuentan, ni la vuelta de otra pestaña', () => {
  const s = m => ({ fps: 30, tope: 60, abierto: 60, paso: 1, ...m }); assert.equal(F.lento(0, s()), 1); assert.equal(F.lento(1, s()), 2); assert.equal(F.lento(5, s({ fps: 55 })), 0);
  assert.equal(F.lento(3, s({ fps: .3, abierto: 0 })), 0, 'el primer cuadro'); assert.equal(F.lento(0, s({ abierto: 4 })), 0, 'bajando el paisaje'); assert.equal(F.lento(1, s({ fps: .1, paso: 40 })), 0, 'estaba en otra pestaña');
  assert.equal(F.lento(0, s({ fps: 29, tope: 30 })), 0, 'a 30 por ahorrar no es que vaya lento'); assert.equal(F.lento(0, s({ fps: 20, tope: 30 })), 1);
});
