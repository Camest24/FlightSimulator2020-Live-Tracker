// Seguir al avión (static/js/telemetry.js): el centro que se le pide al mapa.
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

function centro(app, px, vuelta) {
  app.js(`offsetActual = () => -33; map.getContainer = () => ({ clientWidth: 1180, clientHeight: 820 });
    map.project = () => (${JSON.stringify(px)}); map.unproject = ([x, y]) => { __y = y; return ${vuelta}; };`);
  return JSON.parse(app.js('JSON.stringify(centroSeguir(-76, 5))'));
}

test('con el avión en pantalla el centro se corre para que el dock no lo tape', () => {
  const app = cargarApp();
  assert.deepEqual(centro(app, { x: 590, y: 400 }, '{ lng: -76, lat: 4.9 }'), [-76, 4.9]);
  assert.equal(app.js('__y'), 433);
});

// Con el avión detrás del horizonte Mapbox contesta 1.8e308 píxeles; el centro salía en -22
// billones de grados y setCenter dejaba la página trabada entera (2026-12-22).
test('si el avión salta lejos, el mapa va directo a él y nunca a un centro imposible', () => {
  const app = cargarApp();
  assert.deepEqual(centro(app, { x: 1.7976931348623157e308, y: 1.7976931348623157e308 }, '{ lng: -22183196237641.56, lat: 90 }'), [-76, 5]);
  assert.deepEqual(centro(app, { x: 590, y: 400 }, '{ lng: -22183196237641.56, lat: 90 }'), [-76, 5]);
  assert.deepEqual(centro(app, { x: 590, y: 400 }, '{ lng: NaN, lat: NaN }'), [-76, 5]);
});
