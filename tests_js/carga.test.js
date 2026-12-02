// La página tiene que poder cargarse entera: si un script tira error al cargar, en el iPad
// queda todo lo que viene después sin funcionar.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp, scriptsDeLaPagina } = require('./entorno');

test('todos los scripts de la página cargan sin errores, en su orden', () => {
  assert.doesNotThrow(() => cargarApp());
});

test('la página carga al menos los 8 scripts principales', () => {
  const s = scriptsDeLaPagina();
  for (const f of ['map-setup.js', 'plane-3d.js', 'geo-utils.js', 'flight-progress.js',
    'flightplan.js', 'telemetry.js', 'graph-panel.js', 'tools-ui.js']) {
    assert.ok(s.includes(f), f + ' no está en templates/index.html');
  }
});

for (const fn of ['etaMinutes', 'calcVnav', 'enDescenso', 'perfilPorIcao', 'perfilPorTitulo',
  'perfilPorPeso', 'haversineNM', 'fmtDist', 'km', 'cardinal', 'toMag', 'altEnNm', 'flapsEnNm',
  'velEnNm', 'lerpAngle', 'tiltTo', 'poll', 'handleState']) {
  test('existe la función ' + fn, () => {
    const { js } = cargarApp();
    assert.equal(js('typeof ' + fn), 'function');
  });
}
