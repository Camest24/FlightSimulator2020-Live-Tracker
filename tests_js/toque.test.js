// El aviso del aterrizaje espera el dato bueno: el juego lo anota un momento después de tocar.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

test('sin el régimen todavía no avisa, y cuando llega lo dice una vez', () => {
  const app = cargarApp(), t = Date.now() / 1000;
  app.js('var dichos=[]; showToast=t=>dichos.push(t); ultimoToquePista=0;');
  app.js(`avisarAterrizaje({aterrizaje:{fpm:null, ias:138, t:${t}, rebotes:0}})`);
  assert.equal(app.js('dichos.length'), 0);
  app.js(`avisarAterrizaje({aterrizaje:{fpm:-160, ias:138, t:${t}, rebotes:0}})`);
  app.js(`avisarAterrizaje({aterrizaje:{fpm:-160, ias:138, t:${t}, rebotes:1}})`);
  assert.equal(app.js('dichos.length'), 1);
  assert.match(app.js('dichos[0]'), /160 ft\/min · suave/);
});
