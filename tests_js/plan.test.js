// El papel de la asignación y el plan de vuelo (static/js/plan.js).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const T = { vuelo: 'AV2248', origen: 'SKRG', origen_nombre: 'Rionegro', destino: 'MMUN', destino_nombre: 'Cancún <b>x</b>', std: 55200, sta: 64500, bloque_min: 155, dist_nm: 1110, estado: 'pendiente' };
const D = papel => ({ ok: true, perfil: { nombre: 'Esteban Ruiz' }, copiloto: 'Mónica Díaz', flota: { existe: true, aerolineas: [{ slug: 'avianca' }] },
  estado: { tramo: 0, viaje: { aerolinea: 'avianca', aerolinea_nombre: 'Avianca', tipo: 'A20N', tipo_nombre: 'Airbus A320neo', tramos: [T], papel } } });
// Ruta de norte a sur: un grado de latitud son 60 NM
const R = extra => Object.assign({ origen: { lat: 20, lon: 0, elev: 0 }, destino: { lat: 0, lon: 0, elev: 0 }, crucero: 34000, editados: {},
  wps: [15, 2.5, 1, 0.4].map((lat, i) => ({ name: 'P' + i, lat, lon: 0 })) }, extra);
function alturas(app, extra) { app.ctx.__r = R(extra); return app.js('__r.perfil = PERFILES.narrow; JSON.parse(JSON.stringify(planAlturas(__r)))'); }

test('el papel sale mientras no se firma y después vuelve la pantalla de siempre', () => {
  const app = cargarApp();
  app.ctx.__d = D({ numero: 1234, firmado: false });
  let h = app.js('dspHtmlAntes(__d)');
  assert.match(h, /Hola, Esteban/); assert.match(h, /Mónica Díaz/); assert.match(h, /AV2248/); assert.match(h, /data-plan="papel"/);
  assert.ok(!h.includes('<b>x</b>'));
  for (const p of [{ numero: 1, firmado: true }, undefined]) {
    app.ctx.__d = D(p);
    h = app.js('dspHtmlAntes(__d)');
    assert.match(h, /Preparar el vuelo/); assert.ok(!h.includes('Hola, '));
  }
  app.ctx.__d = D({ numero: 1, firmado: false }); app.ctx.__d.estado.viaje.tramos = [Object.assign({}, T, { estado: 'hecho' }), T]; app.ctx.__d.estado.tramo = 1;
  assert.equal(app.js('planHayPapel(__d.estado)'), false);
});

test('las alturas suben, se quedan en crucero y bajan a 3 por 1', () => {
  const c = alturas(cargarApp());
  assert.deepEqual(c.puntos.map(p => p.ft), [34000, 34000, 18000, 7000]);
  assert.ok(Math.abs(c.tod - 34000 / 300) < 1);
  assert.ok(c.puntos.every(p => !p.mal && !p.tuyo));
  assert.ok(c.puntos[0].kt < 290 && c.puntos[0].kt >= 260, 'a 34.000 pies manda el Mach');
  assert.equal(c.puntos[3].kt, 250);
});

test('un punto tuyo manda, y avisa si la bajada queda imposible', () => {
  const app = cargarApp();
  let c = alturas(app, { editados: { '0.400,0.000': { ft: 14000, kt: 200 } } });
  assert.equal(c.puntos[3].ft, 14000); assert.equal(c.puntos[3].kt, 200); assert.ok(c.puntos[3].tuyo);
  assert.equal(c.puntos[3].mal, 'muy alto para la pista');
  c = alturas(app, { editados: { '1.000,0.000': { ft: 3000, kt: 250 } } });
  assert.equal(c.puntos[3].mal, 'vuelve a subir');
  c = alturas(app, { editados: { '0.400,0.000': { ft: 2000, kt: 250 } } });
  assert.equal(c.puntos[3].mal, 'muy empinado');
});

test('la altura del juego se usa si es más baja que la calculada, y un vuelo corto no sube a 34.000', () => {
  const app = cargarApp(), wps = R().wps;
  wps[2].alt = 11000; wps[3].alt = 20000;
  const c = alturas(app, { wps });
  assert.equal(c.puntos[2].ft, 11000); assert.ok(c.puntos[2].fuente); assert.equal(c.puntos[3].ft, 7000);
  const corto = { origen: { lat: 2, lon: 0, elev: 0 }, wps: [{ name: 'A', lat: 1, lon: 0 }] };
  assert.equal(alturas(app, corto).crucero, 15000);
  assert.equal(alturas(app, Object.assign({ fijo: true, crucero: 20000 }, corto)).crucero, 20000);
  assert.deepEqual(alturas(app, { wps: [] }).puntos, []);
});

test('recomienda la pista con viento de frente que alcanza de largo', () => {
  const app = cargarApp();
  app.ctx.__ap = { runways: [{ name: '01/19', hdg: 10, len_m: 3500 }, { name: '09/27', hdg: 90, len_m: 900 }] };
  app.ctx.__m = { ok: true, partes: [{ t: 'SKRG' }, { t: '19012G20KT' }] };
  const o = app.js('JSON.parse(JSON.stringify(planPistas(__ap, planViento(__m), 1900)))');
  assert.equal(o[0].n, '19'); assert.equal(o[0].frente, 12); assert.equal(o[0].lado, 0); assert.ok(o[0].mejor);
  assert.ok(o[2].corta && o[3].corta);
  assert.equal(app.js('planPistas(__ap, null, 1900)[0].frente'), null);
  assert.equal(app.js('planPistas({}, null, 1900).length'), 0);
  assert.equal(app.js("planViento({ ok: true, partes: [{ t: '05005MPS' }] }).kt"), 10);
});

test('la casilla vacía explica y la llena dice qué tal va', () => {
  const app = cargarApp();
  app.js("planD = { ayudas: { viaje: 'Cómo se saca', impr: '5 %' }, datos: { carga_kg: 1 }, revision: { todo_bien: false, casillas: { viaje: { estado: 'alto', texto: 'Muchísimo' }, alt: { estado: 'falta', texto: '-' } } } }");
  assert.equal(app.js("planCasilla('viaje').c + planCasilla('viaje').txt"), 'malMuchísimo');
  assert.equal(app.js("planCasilla('impr').c + planCasilla('impr').txt"), '5 %');
  assert.equal(app.js('planTxtPeso()'), 'Corrige la roja. Te falta una.');
  assert.match(app.js('planPiePeso()'), /Ver respuesta/);
});

test('si el servidor falla, no se da nada por firmado', async () => {
  const app = cargarApp();
  app.ctx.__d = D({ numero: 1, firmado: true });
  app.js("dspDatos = __d; planD = { clave: 'k', plan: {}, datos: { tipo: 'A20N' }, revision: null }; planValores = { viaje: '5' };");
  app.js("fetch = () => Promise.resolve({ ok: false, json: () => Promise.resolve({ ok: false, motivo: 'Ese ya no es el vuelo que toca.' }) })");
  assert.equal(await app.js("planEnviar({ firmar: true })"), false);
  assert.equal(app.js('planError'), 'Ese ya no es el vuelo que toca.');
  assert.equal(app.js('planD.plan.firmado'), undefined); assert.equal(app.js('planValores.viaje'), '5'); assert.equal(app.js('planOcupado'), false);
  app.js("fetch = () => Promise.reject(new Error('red'))");
  assert.equal(await app.js("planEnviar({ firmar: true })"), false);
  assert.equal(app.js('planOcupado'), false);
});

test('la Llegada compara el combustible solo si había plan', () => {
  const app = cargarApp();
  app.ctx.__e = { tramo: 1, viaje: { tramos: [{ plan_contra: { viaje_kg: 5018, gastado_kg: 4970 } }] } };
  assert.match(app.js('planHtmlContra(__e)'), /48 kg menos/);
  assert.equal(app.js('planHtmlContra({ tramo: 1, viaje: { tramos: [{}] } })'), '');
  assert.equal(app.js('planHtmlContra({})'), '');
});

test('las sumas no se escriben: las muestra la app', () => {
  const app = cargarApp();
  app.js("planD = { plan: { valores: { viaje: 5000, impr: 250 } }, ayudas: {}, datos: { nm: 1, kg_nm: 1, kg_h: 1, subida_kg: 1, rodaje_kg: 1, vacio_kg: 1, carga_kg: 1, tipo_nombre: 'A' }, revision: { todo_bien: false, casillas: { viaje: { estado: 'bien', texto: 'Bien' }, impr: { estado: 'bien', texto: 'Bien' }, tot: { estado: 'falta', texto: '-' } } } }; planValores = {}");
  const h = app.js('planHtmlPeso()');
  assert.equal((h.match(/<input/g) || []).length, 4);
  assert.match(h, /data-plan-suma="impr">250</); assert.match(h, /data-plan-suma="tot">—</);
});

test('dice qué quedó cargado en el avión y cuánto falta', () => {
  const app = cargarApp();
  const t = c => Object.assign({}, T, { plan: { firmado: true, par: 'SKRG-MMUN', cargado: Object.assign({ comb_kg: 7000, carga_kg: 15000, comb: 'bien', carga: 'bien', t: 1 }, c) } });
  const ver = (c, s) => { app.ctx.__t = t(c); app.ctx.__s = s || null; return app.js('lastState = __s; planHtmlCarga(__t)'); };
  assert.match(ver({}), /ya tiene 7\.000 kg de combustible y 15\.000 kg de carga/);
  assert.match(ver({ comb: 'no' }), /Puse 15\.000 kg de carga\. Este avión no me deja poner el combustible: pon tú 7\.000/);
  assert.match(ver({ carga: 'balance' }), /mal repartida/);
  const s = { connected: true, on_ground: true, fuel_gal: 5000 / 3.04 };
  assert.match(ver({}, s), /el avión tiene 5\.000: te faltan 2\.000/);
  assert.ok(!/faltan/.test(ver({}, Object.assign({}, s, { on_ground: false }))));
  assert.equal(app.js("planHtmlCarga({ origen: 'A', destino: 'B', plan: { firmado: true, par: 'A-B' } })"), '');
});

// Origen y destino en el ecuador, a 180 NM; pistas este-oeste (09/27)
const APS = "planAps = { salida: { lat: 0, lon: 0, elev_ft: '0', runways: [{ name: '09/27', hdg: 90, len_m: 3000, center: [0, 0] }] }, llegada: { lat: 0, lon: 3, elev_ft: '0', runways: [{ name: '09/27', hdg: 90, len_m: 3000, center: [0, 3] }] } };";
function conPlan(app, plan) {
  const d = D({ numero: 1, firmado: true });
  d.estado.viaje.tramos = [Object.assign({}, T, { origen_lat: 0, origen_lon: 0, plan })];
  app.ctx.__d = d;
  app.js(APS + "dspDatos = __d; planD = { clave: '0|AV2248|SKRG-MMUN', datos: { tipo: 'A20N', pista_m: 1900 }, plan: { pista_salida: '09', pista_llegada: '09' } }; planClima = {}; planEditados = {}; planRutas = []; planRutaId = null; planPonerOpcion({ id: 'app0', tit: 'App', txt: '', wps: [{ name: 'MED', lat: 0.1, lon: 1.5 }, { name: 'PEGADO', lat: 0, lon: 2.95 }] })");
}
const ids = (app, x) => JSON.parse(app.js('JSON.stringify(planCalcular(' + (x || '') + ').puntos.map(p => p.id))'));

test('cada pista tiene su ruta, con final de 20 y 10 km, y sin avión cargado', () => {
  const app = cargarApp();
  conPlan(app);
  app.js('cur = null; routeTarget = null');
  assert.deepEqual(ids(app), ['SALIDA 09', 'MED', 'FINAL 09 · 20 km', 'FINAL 09 · 10 km'], 'el punto pegado al aeropuerto sobra');
  assert.deepEqual(ids(app, "{ llegada: '27' }"), ['SALIDA 09', 'MED', 'BASE 27', 'FINAL 27 · 20 km', 'FINAL 27 · 10 km']);
  const c = JSON.parse(app.js("JSON.stringify(planCalcular({ llegada: '27' }))"));
  const f = c.puntos.find(p => /20 km/.test(p.id));
  assert.ok(Math.abs(f.falta * 1.852 - 20) < .3 && f.ft === 3000, 'a 3 por 1 sobre la pista: ' + f.falta + ' ' + f.ft);
  assert.ok(c.puntos.every(p => !p.mal));
  const h = app.js('planHtmlPistas()');
  assert.match(h, /Alineas a 20 km, a 3\.000 ft/); assert.match(h, /Das la vuelta y alineas/); assert.match(h, /plan-llegada/);
  assert.match(app.js('planHtmlAlturas()'), /FINAL 09/);
});

test('en un salto corto solo cabe la final de 10 km', () => {
  const app = cargarApp();
  conPlan(app);
  app.js('planAps.llegada.lon = 0.5; planAps.llegada.runways[0].center = [0, 0.5]; planRutas[0].wps = []');
  assert.deepEqual(ids(app), ['FINAL 09 · 10 km']);
});

test('la ruta firmada pasa al mapa una vez en la puerta, y en vuelo solo cambia la aproximación', async () => {
  const app = cargarApp();
  const pt = (id, lon, lat) => ({ id, lat: lat || 0, lon, ft: 5000, kt: 250 });
  const plan = { firmado: true, par: 'SKRG-MMUN', pista_llegada: '09', crucero: 20000, puntos: [pt('SALIDA 09', .1), pt('MED', 1.5, .1), pt('FINAL 09 · 20 km', 2.8), pt('FINAL 09 · 10 km', 2.9)] };
  conPlan(app, plan);
  app.js("planD.plan = dspDatos.estado.viaje.tramos[0].plan; cur = { lat: 0, lng: 0 }; planVigilar.ultima = null; localStorage.removeItem('planEnMapa'); lastState = { connected: true, sin_posicion: true, on_ground: true }");
  assert.equal(await app.js('planVigilar()'), false, 'en el menú no');
  app.js('lastState.sin_posicion = false');
  assert.equal(await app.js('planVigilar()'), true);
  const mapa = () => JSON.parse(app.js('JSON.stringify([routeTarget.icao, routeTarget.pista, cruceroManual, routeWaypoints.map(w => w.name)])'));
  assert.deepEqual(mapa(), ['MMUN', '09', 20000, plan.puntos.map(p => p.id)]);
  assert.equal(await app.js('planVigilar()'), false, 'una sola vez');
  // Ya pasaste la salida y cambias a la 27
  app.js('routeWaypoints.shift(); cur = { lat: 0, lng: .5 }; lastState.on_ground = false');
  app.ctx.__p = Object.assign({}, plan, { pista_llegada: '27', puntos: [pt('SALIDA 09', .1), pt('MED', 1.5, .1), pt('BASE 27', 3.2, .08), pt('FINAL 27 · 20 km', 3.2)] });
  await app.js('planAlMapa(__p, planTramo(), true)');
  assert.deepEqual(mapa(), ['MMUN', '27', 20000, ['MED', 'BASE 27', 'FINAL 27 · 20 km']]);
  assert.match(app.js('planHtmlVuelo()'), /pista <b>09<\/b>.*Cambiar pista/);
});
