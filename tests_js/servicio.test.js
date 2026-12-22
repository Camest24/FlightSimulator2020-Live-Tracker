// Hoja de servicio (pestaña del despacho, static/js/despacho.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const app = cargarApp();
const js = app.js;

test('sin vuelos de aerolínea: explica cómo empezar', () => {
  app.ctx.__h = { totales: { vuelos: 0 }, rango: {}, aerolineas: [], aviones: [], ultimos: [] };
  assert.match(js('dspHtmlHoja(__h)'), /Todavía no hay vuelos de aerolínea/);
});

test('con vuelos: rango, números, por aerolínea y últimos', () => {
  app.ctx.__h = {
    totales: { vuelos: 3, horas: 4.5, nm: 600, puntualidad_pct: 67, a_tiempo: 2, con_horario: 3, desviados: 0,
      fpm_prom: -210, aterrizajes: 3, suaves: 2, duros: 1, aeropuertos: 3 },
    racha_a_tiempo: 1, rango: { nombre: 'Primer oficial', siguiente: 'Primer oficial sénior', faltan_h: 20.5 },
    aerolineas: [{ nombre: 'Satena', vuelos: 3, horas: 4.5, puntualidad_pct: 67 }],
    aviones: [{ nombre: 'ATR 72-600', vuelos: 3, horas: 4.5 }],
    ultimos: [{ vuelo: '9R 1003', origen: 'SKBO', destino: 'SKUI', fecha: 1800000000, aerolinea: 'Satena',
      min: 62, fpm: -480, a_tiempo: false, retraso_min: 22, desviado: false }],
  };
  const h = js('dspHtmlHoja(__h)');
  assert.match(h, /Primer oficial<\/b>/);
  assert.match(h, /Faltan 20.5 h para Primer oficial sénior/);
  assert.match(h, /67%/);
  assert.match(h, /4,5/);
  assert.match(h, /9R 1003 · SKBO → SKUI/);
  assert.match(h, /\+22 min/);
  assert.match(h, /-480 ft\/min/);
});

test('2026-12-21: la hoja va en tarjetas (rango, números, por aerolínea, por avión, últimos)', () => {
  const h = js('dspHtmlHoja(__h)');
  ['Por aerolínea', 'Por avión', 'Últimos vuelos'].forEach(t => assert.ok(h.includes('<div class="aero-sec-t">' + t + '</div>'), t));
  assert.ok(!h.includes('hn-titulo'));
  assert.ok(h.includes('class="aero-sec dsp-rango"'));
});
