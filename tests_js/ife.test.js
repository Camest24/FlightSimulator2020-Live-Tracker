// La pantalla del asiento (static/vista/ife.js): textos y juegos
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const I = require('../static/vista/ife.js');
const dado = (n = 7) => () => (n = n * 16807 % 2147483647) / 2147483647;

// Un lienzo de mentira: solo importa que cada página se pinte y deje dónde tocar
const pantalla = (extra = {}) => {
  const nada = () => {}, grad = { addColorStop: nada }, ctx = new Proxy({}, { get: (o, k) => (k in o ? o[k] : k === 'measureText' ? s => ({ width: String(s).length * 12 }) : /^create/.test(String(k)) ? () => grad : nada), set: (o, k, v) => { o[k] = v; return true; } });
  global.document = { createElement: q => (q === 'canvas' ? { getContext: () => ctx } : { play: () => Promise.resolve(), pause: nada, getAttribute: () => null, removeAttribute: nada, setAttribute: nada, load: nada, paused: true }) }; global.Path2D = function () {}; global.Image = function () {}; global.Hoja = require('../static/vista/hoja.js'); global.Ratos = require('../static/vista/ratos.js'); global.Ajedrez = require('../static/vista/ajedrez.js'); global.Avioncito = { pintar: nada };
  const aj = { luz: false, llamar: false, molestar: false, brillo: 1 }, dicho = [];
  const p = I.crear(Object.assign({ idioma: 'es', marca: '#cc0000', logo: () => null, fotos: () => [], lugar: () => 'Cali', texto: () => 'La salsa', plato: () => null, carta: () => [{ nombre: 'arepa' }], mapa: nada, datos: () => ({ alt: '', vel: '', parte: .5, origen: 'Medellín', destino: 'Cali', ban: 0, cab: 0, rumbo: 0, pies: 0, gsKmh: 0 }), clima: () => null, ajustes: aj, ajustar: (k, v) => { aj[k] = v; }, pedir: () => Promise.resolve(null), agregar: () => dicho.push('agregar'), abrir: v => dicho.push(v.id), quitar: id => dicho.push('-' + id), tubo: () => dicho.push('toca') }, extra)); let n = 0;
  return { p, aj, dicho, toca: (x, y) => { const r = p.toque(x / I.W, y / I.H); p.pintar(n += 5000); return r; }, pinta: () => p.pintar(n += 5000) };
};
test('todas las páginas se pintan, también sin datos del viaje', () => {
  for (const id of ['es', 'ar', 'ja']) { const { p, pinta } = pantalla({ idioma: id, datos: () => ({ alt: '', vel: '', ban: 0, cab: 0, rumbo: 0, pies: 0, gsKmh: 0 }), lugar: () => null, texto: () => null });
    for (const v of ['inicio', 'mapa', 'destino', 'cine', 'musica', 'juegos', 'comida', 'vuelo', 'silla', 'youtube', 'tv', 'reales', 'sueno', 'apagada']) { p.vista = v; assert.ok(pinta(), v); } }
});
test('desde el menú se juega cada juego: el tablero sale y responde', () => {
  for (const k of ['minas', 'parejas', 'cuatro', 'preguntas', 'ajedrez', 'sudoku']) { const { p, toca, pinta } = pantalla(); p.jugar(k); pinta(); assert.ok(toca(700, 420) || toca(470, 200), k); if (k === 'minas') assert.ok(p.juego.n === 9 && p.juego.abiertas.size > 0); }
});
test('YouTube: agregar, abrir, pausar desde la silla, volver a la lista y quitar', () => {
  const { p, toca, pinta, dicho } = pantalla(); p.vista = 'youtube'; p.videos = [{ id: 'a', titulo: 'Uno', de: 'x', mini: '', video: 'a' }, { id: 'b', titulo: 'Dos', de: 'x', mini: '', lista: 'b' }]; pinta();
  toca(250, 200); toca(520, 200); assert.equal(p.tubo.id, 'a'); toca(700, 420); toca(180, 40); assert.equal(p.tubo, null); toca(970, 150); assert.deepEqual(dicho, ['agregar', 'a', 'toca', '-b']);
  toca(520, 200); assert.ok(p.tubo); toca(58, 300); assert.equal(p.vista, 'mapa'); assert.equal(p.tubo, null);
});
test('las experiencias se pintan todas, con y sin datos, y vuelven al menú', () => {
  const EX = { lat: 5, lon: -75, rumbo: 90, zulu: 18000, dia: 355, sol: { az: 1, el: -30 }, ritmo: 4, min: 40, lado: -1, pais: 'US' };
  for (const extra of [() => EX, () => ({}), undefined]) for (const id of ['es', 'ja']) { const { p, toca, pinta } = pantalla({ extra, idioma: id, pedir: u => Promise.resolve(u.includes('lugares') ? { lista: [{ ciudad: 'Honda', km: 20, hacia: 10 }] } : null) }); for (const k of ['', 'camaras', 'ventana', 'cielo', 'pedir', 'dormir', 'respirar', 'estirar', 'frases']) { p.vista = 'reales'; p.ratos.en = k; assert.ok(pinta(), k); if (k) { assert.ok(toca(180, 50), k); assert.equal(p.ratos.en, '', k); } } }
});
test('dormir: la pantalla se apaga y despierta antes de llegar, también si no se mira', () => {
  let min = 80; const dicho = []; const { p, toca, pinta } = pantalla({ extra: () => ({ min, ritmo: 4 }), despertar: s => dicho.push(s), arrullo: k => dicho.push(k) }); p.vista = 'reales'; p.ratos.en = 'dormir'; pinta();
  toca(250, 220); toca(698, 640); assert.equal(p.vista, 'sueno'); assert.equal(p.ratos.paso(), false); min = 29; assert.equal(p.ratos.paso(), true); assert.equal(p.vista, 'mapa'); assert.deepEqual(dicho, ['lluvia', '', 'Ya casi llegas']); assert.equal(p.ratos.paso(), false);
});
test('Spotify sigue sonando al salir a otra página; la tele y YouTube se cierran', () => {
  const { p, toca, pinta } = pantalla(); p.vista = 'musica'; p.musica = 'spotify'; p.spotify = [{ id: 'playlist-1', titulo: 'Mía' }]; pinta(); toca(440, 200); assert.ok(p.tuboVe); toca(58, 100); assert.equal(p.vista, 'inicio'); assert.ok(p.tubo && !p.tuboVe);
  p.vista = 'tv'; pinta(); toca(300, 250); assert.ok(p.tuboVe && p.tubo.vivo); toca(58, 300); assert.equal(p.tubo, null); p.vista = 'musica'; p.spotify = [{ id: 'playlist-1', titulo: 'Mía' }]; pinta(); toca(440, 200); toca(58, 660); assert.equal(p.tubo, null);
});
test('el mapa da la vuelta solo en tu pantalla y se queda quieto si escoges', () => {
  const { p, pinta, toca } = pantalla({ auto: true }); p.vista = 'mapa'; const v = new Set(); for (let i = 0; i < 40; i++) { pinta(); v.add(p.modo); } assert.deepEqual([...v].sort(), ['cerca', 'datos', 'ruta']); toca(360, 60); const q = p.modo; for (let i = 0; i < 20; i++) pinta(); assert.equal(p.modo, q);
  const o = pantalla(); o.p.vista = 'mapa'; for (let i = 0; i < 30; i++) o.pinta(); assert.equal(o.p.modo, 'ruta');
});
test('en la puerta saluda, y al llegar vuelve a saludar', () => {
  let d = { alt: '', vel: '', ban: 0, cab: 0, rumbo: 0, pies: 0, gsKmh: 0, suelo: true, parte: 0 }, fotos = 0; const { p, pinta, toca } = pantalla({ auto: true, datos: () => d, mapa: () => { fotos++; } }); pinta(); assert.equal(fotos, 0); toca(700, 400); assert.equal(p.vista, 'inicio'); p.vista = 'mapa'; pinta(); const n = fotos; assert.ok(n > 0); d = { ...d, suelo: false, parte: .5 }; pinta(); const m = fotos; d = { ...d, suelo: true, parte: 1 }; pinta(); assert.equal(fotos, m); toca(700, 400); assert.equal(p.vista, 'inicio');
});
test('sudoku: siempre tiene solución, no deja tocar lo dado y marca lo repetido', () => {
  for (let s = 1; s < 20; s++) { const r = I.juegos.sudoku(dado(s), 0); assert.ok(r.fin); } const j = I.juegos.sudoku(dado()), da = [...Array(81).keys()].find(i => !j.libres.has(i)), li = [...j.libres][0]; j.tocar(da); assert.equal(j.sel, -1); assert.equal(j.poner(3), false); j.tocar(li); const v = j.t.find((q, i) => q && (i / 9 | 0) === (li / 9 | 0)); j.poner(v); assert.ok(j.choca(li)); j.poner(v); assert.equal(j.t[li], 0);
});
test('tu silla: luz, tripulación, no molestar y brillo', () => {
  const { p, aj, toca, pinta } = pantalla(); p.vista = 'silla'; pinta(); toca(400, 250); toca(960, 250); toca(400, 560); assert.deepEqual([aj.luz, aj.llamar, aj.molestar], [true, true, true]); toca(400, 250); assert.equal(aj.luz, false); toca(890, 508); assert.ok(aj.brillo < .5 && aj.brillo >= .25);
});
test('el clima del destino sale del METAR de verdad', () => {
  const r = { ok: true, hace_min: 20, partes: [{ t: 'METAR', d: 'x' }, { t: '240400Z', d: 'Día' }, { t: '06004KT', d: 'Viento' }, { t: '9999', d: 'Vis' }, { t: '-RA', d: 'Lluvia ligera' }, { t: 'FEW070', d: 'Pocas nubes (1 a 2 octavos del cielo) a 7.000 ft sobre el aeropuerto' }, { t: 'M02/M05', d: 'T' }] };
  assert.deepEqual(I.clima(r, true), { temp: -2, lineas: ['Lluvia ligera', 'Pocas nubes a 7.000 ft', 'Viento de 7 km/h'] }); assert.deepEqual(I.clima(r, false).lineas, ['60° · 7 km/h', '-RA FEW070']);
  assert.equal(I.clima({ ...r, hace_min: 400 }, true), null); assert.equal(I.clima(null, true), null); assert.deepEqual(I.clima({ ok: true, partes: [] }, true), { temp: null, lineas: [] });
});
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
test('radio y TV por zona: la emisora lejana se calla, el canal se corta sin señal y vuelve solo', async () => {
  const est = { lat: 6.2, lon: -75.6 }, r = { ok: true, ciudad: 'Medellín', satelite: true, alcance: 300, tv: [{ id: 'live_stream?channel=UCx', nombre: 'Uno', pais: 'CO', bandera: 'co' }], radios: [{ id: 'a', titulo: 'Cerca', url: 'https://x/a', lat: 6.2, lon: -75.5, km: 11, pais: 'CO', bandera: 'co', que: '', lugar: 'Antioquia' }] }, pedidas = [];
  const { p, toca, pinta } = pantalla({ extra: () => est, datos: () => ({ alt: '', vel: '', ban: 0, cab: 0, rumbo: 0, pies: 30000, gsKmh: 0 }), pedir: u => { if (!u.startsWith('/api/ondas')) return Promise.resolve(null); pedidas.push(u); return Promise.resolve(JSON.parse(JSON.stringify(r))); } }), sigue = async () => { for (let i = 0; i < 7; i++) { pinta(); await new Promise(s => setImmediate(s)); } pinta(); };
  p.vista = 'musica'; p.musica = 'radio'; await sigue(); assert.equal(p.onda.ciudad, 'Medellín'); toca(400, 210); assert.ok(p.ocupada, 'suena la emisora');
  est.lat = 11; await sigue(); assert.ok(!p.ocupada, 'quedó fuera de alcance');
  p.vista = 'tv'; await sigue(); toca(300, 250); assert.ok(p.tubo); r.satelite = false; await sigue(); assert.equal(p.tubo, null); assert.ok(p.corte); r.satelite = true; await sigue(); assert.ok(p.tubo, 'vuelve solo'); assert.ok(pedidas.every(u => /lat=.+&lon=.+&alt=30000/.test(u)));
});
