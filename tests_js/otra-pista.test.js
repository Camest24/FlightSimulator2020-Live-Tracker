// La torre da otra pista en pleno vuelo (static/js/plan.js)
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

// Cali: 02 hacia el norte, 20 hacia el sur
function llegando(app, lat, lng) {
  app.js(`pistaAps = { SKCL: { icao: 'SKCL', lat: 3.54, lon: -76.38, elev_ft: 3162, runways: [{ name: '02/20', hdg: 12, len_m: 3000, center: [3.54, -76.38] }] } };
    __voz = []; __av = []; aeroAviso = (a, b) => __av.push(b); copDecir = x => __voz.push(x); dspDatos = { estado: { tramo: 0, viaje: null } };
    cur = { lat: ${lat}, lng: ${lng} }; lastState = { connected: true, on_ground: false, gs: 280, alt: 15000 };
    aplicarRuta('SKCL', 3.55, -76.377, [{ id: 'ULQ', lat: 4.4, lon: -76, alt_ft: 18000 }, { id: 'FINAL 20 · 10 km', lat: 3.64, lon: -76.36, alt_ft: 5000 }]);
    routeWaypoints[1].app = true; routeTarget.pista = '20'; cruceroManual = 24000;`);
}
const ruta = app => JSON.parse(app.js('JSON.stringify(routeWaypoints.map(w => [w.name, w.lat, w.alt]))'));

test('sin plan firmado también se cambia: queda la ruta y se rehace solo la llegada', async () => {
  const app = cargarApp(); llegando(app, 5.5, -75.6);
  assert.match(await app.js("pistaCambiar('02')"), /^Listo, llegamos por la 02/);
  const r = ruta(app);
  assert.deepEqual(r.map(p => p[0]), ['ULQ', 'BASE 02', 'FINAL 02 · 20 km', 'FINAL 02 · 10 km']);
  assert.ok(r[2][1] < r[3][1] && r[3][1] < 3.54, 'la final de la 02 viene del sur');
  assert.ok(r[1][2] > r[2][2] && r[2][2] > r[3][2] && r[3][2] > 3162 + 1000, 'bajando 300 pies por milla');
  assert.deepEqual(JSON.parse(app.js('JSON.stringify([routeTarget.pista, cruceroManual])')), ['02', 24000]);
});

test('de cerca va directo a la final, y alineado no se devuelve', async () => {
  const app = cargarApp(); llegando(app, 3.9, -76.3);
  await app.js("pistaCambiar('2')"); assert.deepEqual(ruta(app).map(p => p[0]), ['BASE 02', 'FINAL 02 · 10 km']);
  llegando(app, 3.37, -76.415); await app.js("pistaCambiar('02')"); assert.deepEqual(ruta(app).map(p => p[0]), ['FINAL 02 · 10 km']);
});

test('una pista que no existe no toca nada y dice cuáles hay', async () => {
  const app = cargarApp(); llegando(app, 5.5, -75.6); const antes = ruta(app);
  assert.match(await app.js("pistaCambiar('01')"), /no hay pista 01\. Hay: 02, 20/); assert.deepEqual(ruta(app), antes);
  app.js("pistaAps.SKCL.runways = [{ name: '14L/32R', hdg: 140, len_m: 3000, center: [3.54, -76.38] }, { name: '14R/32L', hdg: 140, len_m: 3000, center: [3.53, -76.39] }]");
  assert.match(await app.js("pistaCambiar('14')"), /¿Cuál de las dos: 14L o 14R\?/);
});

test('si la torre del juego da otra, avisa una sola vez', async () => {
  const app = cargarApp(); llegando(app, 4.2, -76.2);
  const m = app.js('haversineNM(cur.lat, cur.lng, 3.54, -76.38) * 1852');
  app.js(`lastState.pista_atc = { rumbo: 192, m: ${m} }`); assert.equal(await app.js('pistaVigilar()'), false, 'la misma: nada que decir');
  app.js(`lastState.pista_atc = { rumbo: 12, m: ${m + 500} }`);
  assert.equal(await app.js('pistaVigilar()'), true); assert.match(app.js("__voz.join('|')"), /te dio la pista 02 y tu ruta va a la 20/);
  assert.match(app.js('pistaHtmlDentro()'), /class="torre" data-plan="pista-02"/);
  assert.equal(await app.js('pistaVigilar()'), false);
  app.js('pistaAvisada = null; lastState.pista_atc.m = 90000'); assert.equal(await app.js('pistaVigilar()'), false, 'la de otro aeropuerto (la de salida) no');
});
