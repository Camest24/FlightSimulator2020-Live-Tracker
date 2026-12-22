// Vuelos especiales en la página: etiqueta en Antes de salir y en vuelo.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const TRAMO = { vuelo: 'AV 1', origen: 'SKRG', destino: 'SKBO', std: 36000, sta: 40000, dist_nm: 120, bloque_min: 50, estado: 'pendiente' };

test('Antes de salir muestra el especial, escapado, y nada si no hay', () => {
  const app = cargarApp();
  app.ctx.__d = { flota: { existe: true, aerolineas: [{ slug: 'avianca', nombre: 'Avianca', tipos: [] }] },
    estado: { tramo: 0, viaje: { aerolinea: 'avianca', aerolinea_nombre: 'Avianca', tramos: [TRAMO] } },
    especial: { clave: 'primer_vuelo', icono: '✨', titulo: 'Tu primer vuelo a <b>X</b>', detalle: 'Te ganas el sello.' } };
  const h = app.js('dspHtmlAntes(__d)');
  assert.match(h, /dsp-especial/); assert.match(h, /Te ganas el sello/); assert.ok(!h.includes('a <b>X</b>'));
  app.ctx.__d.especial = null;
  assert.ok(!app.js('dspHtmlAntes(__d)').includes('dsp-especial'));
});

test('en vuelo sale el título', () => {
  const app = cargarApp();
  app.ctx.__p = { sin_pasajeros: true, especial: { icono: '🎄', titulo: 'Vuelo de Navidad', asientos: [] }, puntaje: 100, humor: 70 };
  assert.match(app.js('paxHtmlVuelo(__p)'), /🎄 Vuelo de Navidad/);
});
