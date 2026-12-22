// El avión con historia (static/js/avion.js): ficha en Antes de salir y aviso al aterrizar duro.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const FICHA = { avion: 'ATR <b>SATENA</b>', matricula: 'HK-5190', vuelos: 3, minutos: 65, cerrados: 0,
  ultimo: { id: 7, de: 'SKMD', a: 'SKUI', fpm: -627 },
  reporte: { nivel: 'revision', texto: 'Revisión visual.', fpm: -627, vuelo: 7, donde: 'SKUI', faltan: 2 } };

test('ficha con reporte, sin reporte, nueva y sin avión', () => {
  const app = cargarApp();
  app.ctx.__f = FICHA;
  const h = app.js('avionHtml(__f)');
  assert.match(h, /HK-5190/); assert.match(h, /Revisión pendiente/); assert.match(h, /-627 ft\/min en SKUI/); assert.match(h, /1 h/);
  assert.ok(!h.includes('<b>SATENA'));
  app.ctx.__f = Object.assign({}, FICHA, { reporte: null });
  assert.match(app.js('avionHtml(__f)'), /Sin reportes/);
  app.ctx.__f = Object.assign({}, FICHA, { reporte: null, vuelos: 0, ultimo: null });
  assert.match(app.js('avionHtml(__f)'), /Primera vez/);
  assert.equal(app.js('avionHtml(null)'), '');
});

test('avisa solo si el último aterrizaje abrió el reporte', async () => {
  const app = cargarApp();
  app.js('var avisos = []; aeroAviso = (t, x) => avisos.push(t + ": " + x)');
  const con = f => app.setFetch(() => Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true, ficha: f }) }));
  con(FICHA); await app.js('avionRevisar()');
  con(Object.assign({}, FICHA, { ultimo: { id: 8 } })); await app.js('avionRevisar()');
  con(null); await app.js('avionRevisar()');
  assert.equal(app.js('avisos.length'), 1);
  assert.match(app.js('avisos[0]'), /Mantenimiento: HK-5190/);
});
