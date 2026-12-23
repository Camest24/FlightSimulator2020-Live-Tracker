// «Bajar a»: el ritmo que recomienda la app es el mismo del piloto automático (server/piloto.py).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

test('recomienda llegar a la senda, más suave cerca del suelo', () => {
  const app = cargarApp(), r = (...a) => app.js('vsRecomendado(' + a.join(',') + ')');
  assert.equal(r(9950, 0, 33, 300).fpm, 1500);      // 9.000 pies en 30 millas a 5 por minuto
  assert.equal(r(1000, 0, 3, 140).fpm, 750);        // en la final, los 3 grados
  assert.equal(r(500, 0, 60, 300).fpm, 0);
  const alto = r(2900, 0, 5, 200);
  assert.equal(alto.fpm, 1200); assert.equal(alto.tarde, true);
});
