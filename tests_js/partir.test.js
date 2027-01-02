// Pantalla partida: cabina y mapa a la vez (static/js/partir.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const A_BORDO = `paxDatos = { asientos: { '3A': 1, '14A': 2, '14C': 3, '20A': 1 }, humor: 70 }; paxPlanoPara = () => ({ familia: 'narrowbody', zonas: [] });
  __abiertos = 0; abrirDespacho = () => { __abiertos += 1; }; cerrarDespacho = () => {}; __pinta = 0; map.triggerRepaint = () => { __pinta += 1; };`;

test('al soltar el divisor va al tope más cercano, y en el borde cierra ese panel', () => {
  const { js } = cargarApp(), s = p => JSON.parse(js(`JSON.stringify(parSoltar(${p}))`));
  assert.deepEqual([.2, .39, .41, .59, .62, .8].map(p => s(p).parte), [.3, .3, .5, .5, .7, .7]);
  assert.equal(s(.05).modo, 'mapa'); assert.equal(s(.95).modo, 'cabina');
});

test('la parte de la cabina sale del dedo, también del otro lado y en vertical', () => {
  const { js } = cargarApp();
  js(`window.innerWidth = 1000; window.innerHeight = 800; par.lado = 'izq'`); assert.equal(js('parParteEn(700, 10)'), .7);
  js(`par.lado = 'der'`); assert.equal(js('parParteEn(250, 10)'), .75);
  js(`par.lado = 'izq'; window.innerHeight = 2000`); assert.equal(js('parParteEn(10, 1000)'), .5);
});

test('pasar de un estado a otro no recarga la cabina, y el mapa solo se detiene tapado', () => {
  const { js } = cargarApp(); js(A_BORDO);
  js(`parDesdeMapa(); __m = ven.marco`);
  assert.equal(js('par.modo'), 'partida'); assert.equal(js('ven.silla'), '14A', 'ventana, hacia la mitad');
  js('__pinta = 0; map.triggerRepaint()'); assert.equal(js('__pinta'), 1, 'partida, el mapa se dibuja');
  js('parDesdeCabina()'); assert.equal(js('par.modo'), 'cabina'); js('__pinta = 0; map.triggerRepaint()'); assert.equal(js('__pinta'), 0, 'tapado, no');
  js('parDesdeCabina(); parDesdeMapa()'); assert.equal(js('par.modo'), 'mapa'); js('__pinta = 0; map.triggerRepaint()'); assert.equal(js('__pinta'), 1);
  js('parDesdeMapa()'); assert.equal(js('par.modo'), 'partida'); assert.ok(js('ven.marco === __m'));
  js(`venAbrir('3A')`); assert.ok(js('ven.marco === __m')); assert.match(js('ven.marco.src'), /silla=3A/);
  js('venCerrar()'); assert.equal(js('__abiertos'), 0, 'partida, ya se veía el mapa'); assert.equal(js('parSilla()'), '3A', 'recuerda la silla');
});

test('sin pasajeros lo dice y no abre nada', () => {
  const { js } = cargarApp(); js(A_BORDO + `paxDatos = { asientos: {}, sin_pasajeros: true }; __av = ''; aeroAviso = (a, b) => { __av = b; }; parDesdeMapa()`);
  assert.equal(js('ven'), null); assert.match(js('__av'), /no hay cabina/);
});

// Mapa angosto (2026-12-31): arriba una fila y abajo una tira; lo demás detrás de ⋯ y •••
test('Con el mapa angosto lo de siempre queda a la vista y nada se pierde', () => {
  const fs = require('fs'), path = require('path'), leer = p => fs.readFileSync(path.join(__dirname, '..', p), 'utf8');
  const html = leer('templates/index.html'), css = leer('static/css/main.css'), js = leer('static/js/tools-ui.js');
  const extra = [...html.matchAll(/class="[^"]*barra-extra[^"]*" id="([^"]+)"/g)].map(m => m[1]);
  assert.deepEqual(extra, ['btn-progress', 'btn-hist', 'btn-rebobinar', 'btn-search', 'btn-msfsplan'], 'el 3D, centrar y partir nunca se esconden');
  assert.match(html, /id="btn-barra-mas"/); assert.match(css, /#toolbar:not\(\.abierta\) \.barra-extra\{ display:none; \}/);
  assert.match(js, /dock\.estante\.angosto/, 'cada forma recuerda si el tablero estaba abierto');
});
