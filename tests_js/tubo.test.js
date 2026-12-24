// YouTube sobre la pantalla del asiento (static/vista/tubo.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const U = require('../static/vista/tubo.js');
const lleva = (m, x, y) => { const w = m[3] * x + m[7] * y + m[15]; return [(m[0] * x + m[4] * y + m[12]) / w, (m[1] * x + m[5] * y + m[13]) / w]; };

test('las cuatro esquinas del reproductor caen en las de la pantalla, también de lado', () => {
  for (const p of [[[100, 80], [500, 80], [500, 300], [100, 300]], [[120, 90], [480, 130], [470, 330], [100, 360]], [[-300, 20], [900, -40], [1100, 700], [-250, 640]]]) {
    const m = U.matriz(1164, 674, p); [[0, 0], [1164, 0], [1164, 674], [0, 674]].forEach(([x, y], i) => { const q = lleva(m, x, y); assert.ok(Math.hypot(q[0] - p[i][0], q[1] - p[i][1]) < .05, JSON.stringify([q, p[i]])); }); }
});
test('de espaldas, de canto o detrás de la cámara no se pinta', () => {
  assert.equal(U.matriz(10, 10, [[500, 80], [100, 80], [100, 300], [500, 300]]), null);
  assert.equal(U.matriz(10, 10, [[100, 80], [101, 80], [101, 300], [100, 300]]), null);
  assert.equal(U.matriz(10, 10, [[1, 1], null, [2, 2], [1, 2]]), null); assert.equal(U.matriz(10, 10, null), null);
});
test('la dirección es la del reproductor oficial', () => {
  assert.match(U.direccion({ video: 'dQw4w9WgXcQ' }, 'https://a:5001'), /^https:\/\/www\.youtube\.com\/embed\/dQw4w9WgXcQ\?.*origin=https%3A%2F%2Fa%3A5001$/);
  assert.match(U.direccion({ lista: 'PLabc' }, 'x'), /embed\/videoseries\?.*list=PLabc$/);
});
