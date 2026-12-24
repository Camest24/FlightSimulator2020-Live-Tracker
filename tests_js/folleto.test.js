// La hojita del asiento (static/vista/folleto.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const F = require('../static/vista/folleto.js');
const SAI = { icao: 'SKSP', nombre: 'Gustavo Rojas Pinilla', ciudad: 'San Andrés', pais: 'CO', elev_m: 6 }, V = { tipo: 'A20N', modelo: 'Airbus A320neo', sillas: 174, km: 960 };

test('todos los idiomas tienen todos los textos', () => {
  for (const [k, t] of Object.entries(F.T)) { assert.equal(t.length, 26, k); assert.ok(t.every(x => x.trim()), k); }
});
test('Avianca habla en español, con lo suyo y su destino', () => {
  const h = F.html({ idioma: 'es', slug: 'avianca', aerolinea: 'Avianca', matricula: 'N567AV', destino: SAI }, V, 2), a = F.html({ idioma: 'es', slug: 'avianca', aerolinea: 'Avianca', destino: SAI }, V, 3);
  assert.match(h, /Siete tonos de azul/); assert.match(h, /San Andrés/); assert.match(h, /960 km/); assert.match(a, /SCADTA/); assert.match(a, /1919/);
});
test('un avión chino habla en chino y uno árabe se lee al revés', () => {
  const h = F.html({ idioma: 'zh', matricula: 'B-1234', destino: SAI }, V, 0); assert.match(h, /系好安全带/); assert.ok(!/cintur/.test(h));
  assert.ok(!/Siete tonos/.test(F.html({ idioma: 'zh', destino: SAI }, V, 2)));
  assert.match(F.html({ idioma: 'ar', slug: 'emirates', aerolinea: 'Emirates' }, V, 0), /dir="rtl"/);
});
test('lo que no se sabe no aparece, y un nombre raro no rompe la página', () => {
  const h = F.paginas({ idioma: 'xx' }, { tipo: 'ZZZZ', modelo: 'Raro' });
  assert.equal(h.idioma, 'en'); assert.deepEqual(h.paginas.map(p => p.que), ['seguridad', 'avion']); assert.deepEqual(h.paginas[1].filas, [['Model', 'Raro']]);
  assert.ok(!/<b>x/.test(F.html({ idioma: 'es', aerolinea: '<b>x' }, V, 3)));
});
test('cada aerolínea de pasajeros conocida tiene su toque, en su idioma', () => {
  const todas = JSON.parse(fs.readFileSync(path.join(__dirname, '../server/datos/aerolineas.json'), 'utf8')), l = todas.aerolineas || todas;
  for (const [k, a] of Object.entries(l)) if (a && a.estilo && a.estilo !== 'carga') assert.ok(F.CASA[k], k);
});
