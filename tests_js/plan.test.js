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
  assert.ok(Math.abs(c.tod - 34000 / 300 - 5) < 1, 'con las 5 millas para frenar, como el menú en vuelo');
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
  assert.equal(alturas(app, corto).crucero, 13000);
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
  assert.match(h, /Alineas a 20 km, a 3\.000 ft/); assert.match(app.js("planTxtPista('llegada', '27')"), /Das la vuelta y alineas/);
  assert.match(h, /data-plan-mapa/); assert.match(h, /data-plan-ruta="usar:app0"/, 'el mapa y las rutas están en el mismo paso');
  assert.match(app.js('planMapaRoto = true; planHtmlPistas()'), /plan-llegada/, 'sin WebGL queda el dibujo');
  assert.match(app.js('planHtmlAlturas()'), /Final 20 km/);
});

// Aerovía W1 de A a C pasando por B, y D suelto más al norte por la W2
const RED = "planRed = { clave: '0|AV2248|SKRG-MMUN', puntos: [['A', 0, 0.8], ['B', 0, 1.4], ['C', 0, 2], ['D', 0.6, 1.4]], tramos: [[0, 1, 'W1'], [1, 2, 'W1'], [0, 3, 'W2']] };";
const R3 = "planRutas = []; planPonerOpcion({ id: 'app0', tit: 'App', txt: '', wps: [{ name: 'A', lat: 0, lon: .8 }, { name: 'C', lat: 0, lon: 2 }] }, true); planPaso = 2;";

test('la ruta se cambia en el mapa punto por punto y se puede deshacer', () => {
  const app = cargarApp();
  conPlan(app); app.js(RED + R3);
  const wps = () => app.js("planRutaElegida().wps.map(w => w.name || '?').join(' ')");
  assert.equal(app.js('planTextoRuta()'), 'A W1 C', 'la aerovía une A con C aunque no se nombre B');
  assert.ok(app.js("planSumarPunto({ name: 'D', lat: .6, lon: 1.4 })"));
  assert.equal(wps(), 'A D C'); assert.equal(app.js('planRutaId'), 'mia');
  assert.equal(app.js('planTextoRuta()'), 'A W2 D DCT C');
  assert.equal(app.js("planSumarPunto({ name: 'D', lat: .6, lon: 1.4 })"), false, 'el que ya está no se repite');
  app.js('planQuitarPunto(planRutaElegida().wps[0])'); assert.equal(wps(), 'D C');
  app.js('planDeshacer()'); assert.equal(wps(), 'A D C');
  app.js('planDeshacer()'); assert.equal(wps(), 'A C');
  assert.equal(app.js('planRutaId'), 'app0'); assert.ok(!app.js("planRutas.some(r => r.id === 'mia')"));
  assert.equal(app.js('planEditando()'), true);
  app.js('planD.plan.firmado = true; lastState = { connected: true, on_ground: false }');
  assert.equal(app.js('planEditando()'), false, 'volando aquí solo se cambia la pista');
});

test('un pin arrastrado cae en el punto de aerovía cercano, y lejos de todos queda suelto', () => {
  const app = cargarApp();
  conPlan(app); app.js(RED + R3);
  app.js('planMapa = { project: q => (Array.isArray(q) ? { x: q[0] * 100, y: -q[1] * 100 } : { x: q.lng * 100, y: -q.lat * 100 }), resize() {}, remove() {}, getSource: () => ({ setData() {} }), fitBounds() {} }');
  app.js('planMoverPunto(planRutaElegida().wps[1], { lng: 1.45, lat: .5 })');
  assert.equal(app.js('planRutaElegida().wps[1].name'), 'D');
  app.js('planMoverPunto(planRutaElegida().wps[1], { lng: 1.4, lat: -1 })');
  assert.equal(app.js('planRutaElegida().wps[1].name'), ''); assert.match(app.js('planMapaNota'), /movido/);
  app.js('planMoverPunto(planRutaElegida().wps[1], { lng: .8, lat: .01 })');
  assert.equal(app.js('planRutaElegida().wps.length'), 1, 'soltado encima de otro, sobra');
});

test('la salida, la base y la final también se mueven, y con otra pista vuelve a ponerlas la app', () => {
  const app = cargarApp();
  conPlan(app); app.js(RED + R3);
  const pto = n => app.js(`planLista().findIndex(p => p.name.indexOf('${n}') === 0)`);
  app.js(`planMoverPunto(planLista()[${pto('FINAL 09 · 20')}], { lng: 2.7, lat: 0 })`);
  assert.deepEqual(ids(app), ['SALIDA 09', 'A', 'C', 'FINAL 09 · 32 km', 'FINAL 09 · 10 km'].map(x => x === 'FINAL 09 · 32 km' ? ids(app)[3] : x));
  assert.match(ids(app)[3], /^FINAL 09 · 3\d km$/, 'el nombre dice la distancia nueva');
  // Un punto entre las dos finales, pegado al aeropuerto: es tuyo y se queda
  app.js("planSumarPunto({ name: '', lat: .02, lon: 2.85 })");
  assert.deepEqual(ids(app).slice(-2), ['Punto 1', 'FINAL 09 · 10 km']);
  app.js(`planMoverPunto(planLista()[${pto('FINAL 09 · 10')}], { lng: 2.9, lat: .1 })`);
  assert.match(app.js('planMapaNota'), /torcido/);
  assert.deepEqual(ids(app, "{ llegada: '27' }"), ['SALIDA 09', 'A', 'C', 'BASE 27', 'FINAL 27 · 20 km', 'FINAL 27 · 10 km']);
  // Lo guardado vuelve igual al reabrir
  const antes = ids(app);
  app.js("__g = JSON.parse(JSON.stringify(planPuntosGuardar())); planD = null; planRecibir({ clave: '0|AV2248|SKRG-MMUN', datos: { tipo: 'A20N', pista_m: 1900 }, plan: { pista_salida: '09', pista_llegada: '09', puntos: __g.puntos } });" + APS);
  assert.deepEqual(ids(app), antes);
  assert.equal(app.js("planQuitarPunto(planLista()[0])"), false, 'la salida no se quita');
});

test('las rutas se buscan para las pistas elegidas y otra pista las busca de nuevo', async () => {
  const app = cargarApp();
  conPlan(app); app.js("planRutas = []; planRutaId = null; planD.plan.firmado = false");
  app.js("__urls = []; fetch = u => { __urls.push(String(u)); return Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true, options: [{ waypoints: [{ id: 'ATRAS', lat: 0, lon: -1 }], airways: ['W9'] }, { waypoints: [{ id: 'B', lat: 0, lon: 1.4 }], airways: ['W1'] }] }) }); }");
  await app.js('planBuscarRutas(planD.clave)');
  assert.equal(app.js('planRutaElegida().tit'), 'Por aerovías W1', 'la que obliga a devolverse no es la mejor');
  assert.ok(app.js('planRutaElegida().mejor'));
  const lon = u => [+/[&?]lon=([^&]+)/.exec(u)[1], +/dlon=([^&]+)/.exec(u)[1]];
  const a = lon(app.js('__urls[0]')); assert.ok(a[0] > .1 && a[1] < 3, 'de la salida 09 a su final: ' + a);
  app.js('planBuscarRutas(planD.clave)'); assert.equal(app.js('__urls.length'), 1, 'la misma pista no se pide dos veces');
  app.js("planRutaId = 'app1'; planD.plan.pista_llegada = '27'");
  await app.js('planBuscarRutas(planD.clave)');
  assert.ok(lon(app.js('__urls[1]'))[1] > 3); assert.equal(app.js('planRutaElegida().tit'), 'Por aerovías W9', 'la que elegiste se queda');
  app.js("planD.plan.firmado = true; planD.plan.pista_llegada = '09'; planBuscarRutas(planD.clave)");
  assert.equal(app.js('__urls.length'), 2, 'firmado, la aerovía no cambia sola');
});

test('el perfil va de pista a pista y un punto arrastrado cambia de altura', () => {
  const app = cargarApp();
  conPlan(app); app.js(RED + R3 + 'planPaso = 3;');
  const n = JSON.parse(app.js('JSON.stringify(planNodos(planCalcular()))'));
  assert.equal(n.nodos[0][0], 0); assert.ok(Math.abs(n.nodos[n.nodos.length - 1][0] - app.js('planCalcular().total')) < .01);
  assert.ok(n.nodos.every((q, i) => !i || q[0] >= n.nodos[i - 1][0] - .01), 'nunca vuelve atrás: ' + JSON.stringify(n.nodos));
  const svg = app.js('planPerfilSvg(planCalcular(), 800, 360)');
  assert.ok(!/NaN|undefined/.test(svg)); assert.equal((svg.match(/data-pf=/g) || []).length, app.js('planCalcular().puntos.length'));
  for (const v of ['sube', 'baja']) assert.ok(!/NaN/.test(app.js(`planPerfilVista = '${v}'; planPerfilSvg(planCalcular(), 800, 360)`)));
  const h = app.js('planHtmlAlturas()');
  assert.match(h, /id="plan-perfil"/); assert.equal((h.match(/<input/g) || []).length, 1, 'solo el que tocaste muestra controles');
  // Arrastrar: el punto sigue al dedo y se guarda redondeado a 500
  app.js("__h = { clientWidth: 800, clientHeight: 360, innerHTML: '' }; planPerfilVista = 'todo'; planPintar = () => {}; planMostrarFila = () => {}; __guardo = 0; planGuardarLuego = () => { __guardo++; }; document = { getElementById: () => __h }");
  app.js("__p = planCalcular().puntos.find(p => p.id === 'C'); __k = planClavePunto(__p); __e = planPerfilEscala(planCalcular(), 800, 360)");
  app.js("planPerfilTocar({ target: { closest: () => ({ dataset: { pf: __k } }) }, clientY: __e.y(__p.ft) }); planPerfilMover({ clientY: __e.y(4000) }); planPerfilSoltar()");
  assert.equal(app.js("planCalcular().puntos.find(p => p.id === 'C').ft"), 4000); assert.equal(app.js('__guardo'), 1); assert.equal(app.js('planPunto'), app.js('__k'));
  app.js("planPerfilTocar({ target: { closest: () => ({ dataset: { pf: __k } }) }, clientY: 100 }); planPerfilSoltar()");
  assert.equal(app.js('__guardo'), 1, 'un toque solo elige');
  app.js("planEditados = {}; planPonerPunto(planCalcular(), planClavePunto(planCalcular().puntos[1]), 'ft', 40000)");
  assert.equal(app.js('planCalcular().puntos[1].mal'), 'muy empinado', 'ni un cohete');
});

test('avisa si la ruta pasa pegada a una montaña, y no junto a los aeropuertos', () => {
  const app = cargarApp();
  conPlan(app); app.js(RED + R3 + 'planPaso = 3;');
  const suelo = f => app.js(`(() => { const c = planCalcular(), p = []; for (let nm = 0; nm <= c.total; nm += 2) p.push([nm, (${f})(nm, c)]); planTerreno = { clave: planTerrenoClave(c), pts: p }; const s = planSueloCerca(c); return s && s.libre; })()`);
  assert.equal(suelo('() => 0'), null);
  assert.equal(suelo('(nm, c) => (nm < 6 || nm > c.total - 6 ? 9000 : 0)'), null, 'pegado a la pista no cuenta');
  assert.ok(suelo('(nm, c) => (Math.abs(nm - c.total / 2) < 6 ? c.crucero - 500 : 0)') <= 500);
  assert.match(app.js('planTxtAlturas(planCalcular())'), /Pasas a solo/);
  assert.ok(!/NaN/.test(app.js('planPerfilSvg(planCalcular(), 800, 360)')));
  // Con otra ruta ese suelo ya no vale
  app.js("planSumarPunto({ name: 'D', lat: .6, lon: 1.4 })"); assert.equal(app.js('planTerrenoDe(planCalcular())'), null);
  const m = JSON.parse(app.js("JSON.stringify(planMosaico(6.1645, -75.4231, 9))")); assert.equal(m.k, '9/148/247');
  const c = app.js('planCurva([[0, 100], [50, 20], [90, 20], [140, 90]])'); assert.ok(!/NaN/.test(c)); assert.match(c, /63\.3,20\.0 76\.7,20\.0 90\.0,20\.0/, 'el crucero queda plano');
});

test('con la ruta hecha en el plan, el botón la usa y no vuelve a preguntar', async () => {
  const app = cargarApp();
  const p = { par: 'SKRG-MMUN', pista_salida: '09', pista_llegada: '09', puntos: [{ id: 'A', lat: 0, lon: .8, ft: 9000, kt: 250 }, { id: 'C', lat: 0, lon: 2, ft: 9000, kt: 250 }] };
  conPlan(app, p);
  app.js("cur = { lat: 0, lng: 0 }; lastState = { connected: true, on_ground: true }; dspDatos.estado.viaje.tramos[0].destino_lat = 0; dspDatos.estado.viaje.tramos[0].destino_lon = 3; __gen = 0; genRoute = () => { __gen++; }; __puesto = null; planAlMapa = q => { __puesto = q.puntos.map(x => x.id).join(' '); routeTarget = { lat: 0, lon: 3, icao: 'MMUN' }; return Promise.resolve(true); }; unfollow = () => {}; encuadrar = () => { __vista = true; }");
  assert.match(app.js('dspHtml(dspDatos)'), /Ver mi ruta en el mapa/);
  assert.equal(await app.js('planVerRuta(planTramo())'), true);
  assert.equal(app.js('__puesto'), 'A C'); assert.equal(app.js('__vista'), true);
  app.js("__puesto = null; routeTarget = null; cur = { lat: 0, lng: 1 }; lastState.on_ground = false");
  await app.js('planVerRuta(planTramo())'); assert.equal(app.js('__puesto'), 'C', 'volando, lo que ya pasaste no vuelve');
  app.js("__puesto = null"); await app.js('planVerRuta(planTramo())'); assert.equal(app.js('__puesto'), null, 'si ya está puesta solo la muestra');
  assert.equal(app.js('__gen'), 0);
  app.js("dspDatos.estado.viaje.tramos[0].plan = null"); assert.match(app.js('dspHtml(dspDatos)'), /Trazar ruta a MMUN/);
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
  app.js("pistaAps.MMUN = { icao: 'MMUN', lat: 0, lon: 3, runways: [{ name: '09/27', hdg: 90, len_m: 3000, center: [0, 3] }] }");
  assert.match(app.js('planHtmlVuelo()'), /Aterrizas por la pista 27.*data-plan="pista-09"/);
});

// ---- Cartas publicadas (server/lnm.py) ----
const CARTAS = `planCartas = {
  salida: { ok: true, aproximaciones: [], llegadas: [], salidas: [
    { nombre: 'NORTE 1A', pistas: ['09'], puntos: [{ id: 'NN', lat: .9, lon: .3, min: 9000 }] },
    { nombre: 'ESTE 1A', pistas: ['09'], puntos: [{ id: 'E1', lat: 0, lon: .15, min: 6000, kt: 200 }, { id: 'A', lat: 0, lon: .8, min: 9000 }] }] },
  llegada: { ok: true, salidas: [], llegadas: [{ nombre: 'CICLO 1B', pistas: [], puntos: [{ id: 'C', lat: 0, lon: 2, max: 12000 }, { id: 'IF09', lat: 0, lon: 2.7, min: 4000 }] }],
    aproximaciones: [{ nombre: 'ILS 09', tipo: 'ILS', pistas: ['09'], ils: { id: 'X', frec: '110.90', curso: 90 }, puntos: [{ id: 'IF09', lat: 0, lon: 2.7, min: 4000 }, { id: 'FF09', lat: 0, lon: 2.86, min: 2500 }, { id: 'MAP', lat: 0, lon: 2.985 }] }] } };
  planCartasMemo = new Map();`;

test('con cartas, la salida, la llegada y la aproximación publicadas reemplazan nuestros puntos', () => {
  const app = cargarApp();
  conPlan(app); app.js(APS); app.js(R3); app.js(CARTAS);
  app.js("planD.plan.pista_salida = '09'; planD.plan.pista_llegada = '09'");
  assert.deepEqual(ids(app), ['E1', 'A', 'C', 'IF09', 'FF09'], 'A y C son de la ruta y de la carta: van una vez; el MAP está pegado a la pista');
  const c = JSON.parse(app.js('JSON.stringify(planCalcular().puntos)'));
  assert.ok(c[0].ft >= 6000 && c[0].kt <= 200, 'altura mínima y velocidad de la carta');
  assert.ok(c[2].ft <= 12000 && c[3].ft >= 4000);
  assert.ok(c.every(p => !p.mal), JSON.stringify(c.map(p => p.mal)));
  assert.equal(app.js('planTextoRuta()').replace(/ (DCT|W1) /, ' x '), 'ESTE1A A x C CICLO1B');
  assert.match(app.js("planTxtPista('llegada', '09')"), /ILS en 110\.90, curso 090/);
  // La otra pista no tiene nada publicado: vuelve lo nuestro
  assert.ok(ids(app, "{ llegada: '27', salida: '27' }").some(x => /^SALIDA 27/.test(x)));
});

test('la carta se elige a mano, también ninguna, y se guarda sin romper la firma', async () => {
  const app = cargarApp();
  conPlan(app); app.js(APS); app.js(R3); app.js(CARTAS);
  app.js("planD.plan.pista_salida = '09'; planD.plan.pista_llegada = '09'; planD.plan.firmado = true; __c = []; planEnviar = x => { __c.push(x); return Promise.resolve(false); }");
  await app.js("planElegirCarta('sal', 'NORTE 1A')");
  assert.equal(ids(app)[1], 'NN', 'primero derecho y luego gira');
  assert.match(ids(app)[0], /^SALIDA 09/);
  const g = JSON.parse(app.js('JSON.stringify(__c[0])'));
  assert.equal(g.cambio_pista, true); assert.equal(g.cartas.sal, 'NORTE 1A'); assert.equal(g.puntos[1].proc, 's');
  await app.js("planElegirCarta('sal', 'no')"); await app.js("planElegirCarta('star', 'no')"); await app.js("planElegirCarta('app', 'no')");
  assert.deepEqual(ids(app).filter(x => !/^(SALIDA|FINAL)/.test(x)), ['A', 'C']);
  assert.match(app.js("planHtmlCartas('salida', '09')"), /value="no" selected/);
});

test('al reabrir, los puntos de la carta los pone la carta y no se repiten', () => {
  const app = cargarApp();
  conPlan(app); app.js(APS); app.js(R3); app.js(CARTAS);
  app.js("planD.plan.pista_salida = '09'; planD.plan.pista_llegada = '09'");
  const antes = ids(app);
  app.js("__p = planPuntosGuardar().puntos; __d = Object.assign({}, planD, { clave: 'otra', plan: { pista_salida: '09', pista_llegada: '09', puntos: __p } }); __a = planAps; __k = planCartas; planRecibir(__d); planAps = __a; planCartas = __k");
  assert.deepEqual(ids(app), antes);
  assert.equal(app.js("planRutaElegida().wps.map(w => w.name).join()"), 'A,C');
});
