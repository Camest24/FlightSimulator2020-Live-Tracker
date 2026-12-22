// Pasaporte (static/js/pasaporte.js): sellos, globo y sello nuevo en la Llegada.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const SELLO = { icao: 'SKBO', ciudad: 'Bogotá', pais: 'CO', continente: 'SA', lat: 4.7, lon: -74.1, primera: 1797000000, veces: 2, mejor_fpm: -120.4, duro: false };
const datos = (...s) => ({ sellos: s, paises: 1, continentes: 1, nuevo: null });

test('panel: cifras, países y sellos; los textos van escapados', () => {
  const app = cargarApp();
  app.ctx.__d = datos(SELLO, Object.assign({}, SELLO, { icao: 'ZZZZ', ciudad: '<b>x</b>', pais: null, duro: true, veces: 1 }));
  const h = app.js('pasHtml(__d)');
  assert.match(h, /Bogotá/); assert.match(h, /Colombia 1/); assert.match(h, /-120 ft\/min/); assert.match(h, /2 veces/);
  assert.match(h, /Aterrizaje duro/);
  assert.ok(!h.includes('<b>x</b>'));
  app.js("pasFiltro = 'CO'");
  assert.ok(!app.js('pasHtmlHoja(__d)').includes('ZZZZ'));
});

test('sin sellos, sin datos y con error', () => {
  const app = cargarApp();
  app.ctx.__d = datos();
  assert.match(app.js('pasHtml(__d)'), /en blanco/);
  assert.match(app.js("pasHtml(null, 'Sin red')"), /Sin red/);
});

test('la proyección pone el centro en el centro y esconde el otro lado', () => {
  const { js } = cargarApp();
  const c = js('pasProyectar(-74, 4, {lon:-74, lat:4})');
  assert.ok(Math.abs(c[0]) < 1e-9 && Math.abs(c[1]) < 1e-9 && c[2]);
  assert.equal(js('pasProyectar(106, -4, {lon:-74, lat:4})[2]'), false);
  assert.ok(js('pasProyectar(-60, 4, {lon:-74, lat:4})[0]') > 0 && js('pasProyectar(-74, 20, {lon:-74, lat:4})[1]') < 0);
});

test('lee el TopoJSON, con arcos al revés', () => {
  const app = cargarApp();
  app.ctx.__t = { transform: { scale: [1, 1], translate: [10, 20] }, arcs: [[[0, 0], [1, 0], [0, 1]], [[0, 0], [0, 1], [1, 0]]],
    objects: { countries: { geometries: [{ type: 'Polygon', id: '170', arcs: [[0, -2]] }, { type: 'Polygon', id: '999', arcs: [[0, -2]] }] } } };
  app.js('var m = pasLeerMundo(__t)');
  assert.equal(app.js('m[0].iso'), 'CO');
  assert.equal(app.js('m[1].iso'), null);
  assert.equal(app.js('JSON.stringify(m[0].anillos[0])'), '[[10,20],[11,20],[11,21],[10,21],[10,20]]');
});

test('sello nuevo: avisa y sale en la Llegada; si falla no cambia nada', async () => {
  const app = cargarApp();
  app.js('var avisos = []; aeroAviso = (t, x) => avisos.push(t + ": " + x)');
  app.setFetch(() => Promise.resolve({ ok: true, json: () => Promise.resolve(Object.assign(datos(SELLO), { nuevo: { icao: 'SKBO', ciudad: 'Bogotá', pais: 'CO', pais_nuevo: true } })) }));
  await app.js('pasRevisar()');
  assert.equal(app.js('avisos[0]'), 'Sello nuevo: Bogotá · primer sello de Colombia');
  assert.match(app.js('pasHtmlNuevo()'), /Primera vez que aterrizas en Colombia/);
  app.setFetch(() => Promise.resolve({ ok: false }));
  await app.js('pasRevisar()');
  assert.equal(app.js('pasDatos.sellos.length'), 1);
});
