// La llegada se dice en la hora del destino (/api/huso), en el mapa, el copiloto, las tarjetas y la pantalla del asiento.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const CV = { s: -3600, lugar: 'Cabo Verde', hora_de: 'hora de Cabo Verde', en: 'Cape Verde time' };
const JP = { s: 32400, lugar: 'Japón', hora_de: 'hora de Japón', en: 'Japan time' };
// Madrid (Zulu + 1) a mitad de camino: 13:20 Zulu y faltan 130 minutos → 15:30 Zulu
const VUELO = `routeTarget = { icao: 'GVAC', lat: 16.74, lon: -22.95 }; lastNmLeft = 900; lastGs = 450; etaMinutes = () => 130;
  lastState = { connected: true, on_ground: false, lat: 29, lon: -13, alt: 36000, gs: 450, vs: 0, zulu_time: 48000, local_time: 48000, zulu_dia: 10, despegue: { huso_s: 3600 } };
  copDecir = () => {}; cabFaseActual = 'crucero';`;
const con = (d, extra) => {
  const app = cargarApp(), pedidos = [];
  app.setFetch(u => { if (/\/api\/huso/.test(u)) pedidos.push(u); return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(/\/api\/huso/.test(u) ? d : {}) }); });
  app.js(VUELO + (extra || '')); return Object.assign(app, { pedidos });
};
const llega = async app => { app.js('husoDestino()'); await new Promise(r => setImmediate(r)); };

test('de España a Cabo Verde y a Japón: la hora de allá, y dice de dónde es', async () => {
  for (const [d, mapa, dicho] of [[CV, '14:30', '2:30 de la tarde, hora de Cabo Verde'], [JP, '00:30', '12:30 de la madrugada, hora de Japón']]) {
    const app = con(d); await llega(app);
    assert.equal(app.js('horaLlegada(130).txt'), mapa); assert.equal(app.js('horaLlegada(130).de'), d.hora_de);
    const l = app.js('copLlegada()'); assert.equal(l.dicho.endsWith(', ' + d.hora_de), true, l.dicho); assert.equal(l.lugar, d.lugar);
    assert.equal(l.dicho, dicho);
    assert.equal(app.js('copGuia().llega_de'), d.hora_de); assert.equal(app.js('venViaje().llega_de'), d.lugar);
  }
});

test('se pide una sola vez por destino, otra si cambia, y un punto va con sus coordenadas', async () => {
  const app = con(CV); await llega(app);
  for (let i = 0; i < 50; i++) app.js('horaLlegada(100)');
  assert.equal(app.pedidos.length, 1); assert.match(app.pedidos[0], /icao=GVAC&lat=16\.74&lon=-22\.95/);
  app.js("routeTarget = { icao: 'PUNTO', lat: 10, lon: 20 }"); await llega(app);
  assert.equal(app.pedidos.length, 2); assert.doesNotMatch(app.pedidos[1], /icao/);
});

test('dentro del país no estorba con etiquetas, y sin saber el huso queda el reloj del avión', async () => {
  const igual = con({ s: 3600, lugar: 'España', hora_de: 'hora de España' }); await llega(igual);
  assert.equal(igual.js('horaLlegada(130).txt'), '16:30'); assert.equal(igual.js('horaLlegada(130).de'), null);
  assert.doesNotMatch(igual.js('copLlegada().dicho'), /hora/);
  const nada = con({}); await llega(nada);
  assert.equal(nada.js('horaLlegada(130).txt'), '15:30'); assert.equal(nada.js('horaLlegada(130).de'), null);
  for (let i = 0; i < 20; i++) nada.js('horaLlegada(100)');
  assert.equal(nada.pedidos.length, 1);                     // no insiste en cada cuadro
});

test('ya en la hora de allá sigue diciendo de dónde es: cuenta la de donde saliste', async () => {
  const app = con(CV, ' lastState.local_time = 44400;'); await llega(app);
  assert.equal(app.js('horaLlegada(130).de'), 'hora de Cabo Verde'); assert.equal(app.js('horaLlegada(130).txt'), '14:30');
});

test('el copiloto lo dice solo con la hora de allá, y el retraso sale del horario de salida', async () => {
  // Programado 16:20 en Madrid; llega a las 16:30 de Madrid, 14:30 de Cabo Verde
  const app = con(CV, " dspDatos = { estado: { tramo: 0, viaje: { tramos: [{ vuelo: 'IB1', origen: 'LEMD', destino: 'GVAC', std: 39600, sta: 58800 }] } } };");
  await llega(app); app.js('copVigilarHora()');
  assert.match(app.js('copCharla[0].texto'), /10 minutos tarde, llegamos a eso de las 2:30 de la tarde, hora de Cabo Verde\./);
});

test('en las tarjetas del viaje la llegada va en la hora de allá', () => {
  const { js } = cargarApp();
  js("__t = { std: 39600, sta: 56700, llega_h: 49500, llega_de: 'hora de <Cabo> Verde' }");
  assert.equal(js('dspLlega(__t) + dspLlegaDe(__t)'), '13:45, hora de &lt;Cabo&gt; Verde');
  js('__t = { std: 39600, sta: 56700 }');
  assert.equal(js('dspLlega(__t) + dspLlegaDe(__t)'), '15:45');
});
