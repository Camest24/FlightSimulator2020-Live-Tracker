// Vista de pasajero dentro de la app (static/js/ventanilla.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const A_BORDO = `paxDatos = { asientos: { '14C': 3 }, nombres: { '14C': 'Ana <i>' }, humor: 70 }; paxPlanoPara = () => ({ familia: 'narrowbody', zonas: [] });
  __abiertos = 0; __cerrados = 0; abrirDespacho = () => { __abiertos += 1; }; cerrarDespacho = () => { __cerrados += 1; }; aeroPestana = () => {};`;

test('solo hay vista donde va alguien y el avión tiene cabina', () => {
  const { js } = cargarApp(); js(A_BORDO);
  assert.equal(js(`venSePuede('14C')`), true); assert.equal(js(`venSePuede('1A')`), false);
  js(`paxPlanoPara = () => ({ familia: 'avioneta' })`); assert.equal(js(`venSePuede('14C')`), false);
  js(`paxPlanoPara = () => ({ familia: 'narrowbody' }); paxDatos.sin_pasajeros = true`); assert.equal(js(`venSePuede('14C')`), false);
});

test('abre una sola vez, detiene el mapa y al salir vuelve a la Cabina', () => {
  const { js } = cargarApp(); js(A_BORDO + `__pest = ''; aeroPestana = p => { __pest = p; };`);
  js(`venAbrir('14C'); venAbrir('14C')`);
  assert.equal(js('!!ven'), true); assert.equal(js('__cerrados'), 1);
  assert.match(js('ven.marco.src'), /\?vivo&silla=14C$/);
  js(`__movio = 0; meMarker = { setLngLat() { __movio += 1; }, setRotation() {} }; buf.push({ lng: -75, lat: 6, hdg: 0, t: 0 }); followMode = false; planeFramePaso(5000)`);
  assert.equal(js('__movio'), 0);
  js('venCerrar(); venCerrar()');
  assert.equal(js('ven'), null); assert.equal(js('__abiertos'), 1); assert.equal(js('__pest'), 'cabina'); assert.equal(js('paxAsiento'), '14C');
  js('planeFramePaso(5100)'); assert.equal(js('__movio'), 1);
});

test('le pasa lo que falta según la ruta, y sin ruta nada', () => {
  const { js } = cargarApp();
  js(`routeTarget = { icao: 'SKCG', lat: 10.4, lon: -75.5 }; lastNmLeft = 200; lastState = { local_time: 36000, gs: 400 }; etaMinutes = () => 30`);
  const v = js('venViaje()');
  assert.equal(v.nm, 200); assert.equal(v.min, 30); assert.match(v.llega, /^10:30/);
  js(`routeWaypoints = [{ lat: 8, lon: -75 }]`);
  assert.equal(JSON.stringify(js('venViaje().ruta')), '[[8,-75],[10.4,-75.5]]');
  assert.equal(js('routeTarget = null; venViaje()'), null);
});

test('el sonido se despierta con el toque de «Ver vista» y se cierra al salir', () => {
  const { js } = cargarApp(); js(A_BORDO);
  js(`__au = ''; window.AudioContext = function () { this.resume = () => { __au += 'r'; return Promise.resolve(); }; this.close = () => { __au += 'c'; return Promise.resolve(); }; }; venAbrir('14C')`);
  assert.equal(js('__au'), 'r'); assert.ok(js('!!window.venAudio'));
  js('venCerrar()'); assert.equal(js('__au'), 'rc'); assert.equal(js('window.venAudio'), null);
});

test('cada quien habla con su color y los avisos de la app van sin color', () => {
  const { js } = cargarApp();
  assert.equal(js(`aeroTono('Capitán')`), 42); assert.equal(js(`aeroTono('Tripulación')`), 328); assert.equal(js(`aeroTono('Guardado')`), null); assert.equal(js(`aeroTono(null)`), null);
  assert.equal(js(`aeroTono('Ana Ruiz · 14C')`), js(`aeroTono('', '14C')`)); assert.ok(js(`new Set(['1A','2B','3C','14F','20D','7E'].map(a => aeroTono('', a))).size`) >= 4);
  assert.match(js(`cabHtmlReacciones([{ id: 1, titulo: 'Ana · 14C', texto: 'x', tono: 'bien', asiento: '14C' }])`), /quien" style="--qh:\d+" data-reac-id="1"/);
});

test('el menú cuenta si el avión trae cabina en el simulador, y si no se sabe calla', async () => {
  const { js } = cargarApp();
  const pinta = async d => {
    js(`__t = { textContent: '' }; __d = ${JSON.stringify(d)}; fetch = () => Promise.resolve({ ok: !!__d, json: () => Promise.resolve(__d) }); venInterior({ isConnected: true, querySelector: () => __t }, 0)`);
    await new Promise(r => setTimeout(r, 5));
    return js('__t.textContent');
  };
  assert.match(await pinta({ listo: true, cabina: true }), /También tiene cabina/);
  assert.match(await pinta({ listo: true, cabina: false }), /no tiene cabina/);
  assert.equal(await pinta({ listo: true, cabina: null }), '');
  assert.equal(await pinta({ listo: false, cabina: null }), '');
  assert.equal(await pinta(null), '');
});

test('tapado por la vista el mapa no se dibuja, llegue lo que llegue, y al salir se pinta con lo último', () => {
  const { js } = cargarApp(); js(A_BORDO);
  js(`__pinta = 0; map.triggerRepaint = () => { __pinta += 1; }; venAbrir('14C'); map.triggerRepaint(); map.triggerRepaint()`);
  assert.equal(js('__pinta'), 0);
  js('venCerrar()'); assert.equal(js('__pinta'), 1, 'al salir');
  js('map.triggerRepaint()'); assert.equal(js('__pinta'), 2, 'y sigue como siempre');
  js(`venAbrir('14C'); venCerrar(); map.triggerRepaint()`); assert.equal(js('__pinta'), 4, 'también la segunda vez');
});

test('cambiar de puesto desde adentro no recarga la vista y la app se acuerda', () => {
  const { js } = cargarApp(); js(A_BORDO); js(`paxDatos.asientos['3A'] = 0; paxDatos.nombres['3A'] = 'Leo Paz'; venAbrir('14C')`);
  const src = js('ven.marco.src');
  js(`__m = null; ven.marco.contentWindow = { postMessage: m => { __m = m; } }; venCambio('3A')`);
  assert.equal(js('ven.marco.src'), src); assert.equal(js('ven.silla'), '3A'); assert.equal(js('par.silla'), '3A'); assert.equal(js('__m.quien'), 'Leo Paz');
  js(`venCambio('99Z')`); assert.equal(js('ven.silla'), '3A', 'un asiento que no existe, nada');
  js(`venCambio('28B')`); assert.equal(js('ven.silla'), '28B'); assert.equal(js('par.silla'), '3A', 'sentado donde no va nadie, se recuerda al último pasajero'); js(`venCambio('3A')`);
});
