// Los avisos de la página con el tiempo acelerado (2026-12-24, el miedo del usuario: que a x4 algo falle).
// El vuelo pasa cuatro veces más rápido, pero uno oye y reacciona en segundos de reloj: cada aviso tiene que
// llegar con el mismo tiempo a cualquier velocidad, y ninguno perderse.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const espera = () => new Promise(r => setTimeout(r, 15));

// ---------------------------------------------------------------------------
// Altura mínima (tierra.js)
// ---------------------------------------------------------------------------
// Baja parejo a 1.800 pies por minuto con el reloj de la página andando y se nivela en `fondo`; la telemetría
// llega cada 0,4 s, como la de verdad. Devuelve las alturas a las que avisó. La mínima ahí es de 13.000 pies
function bajar(rate, fondo) {
  const app = cargarApp({ relojControlado: true });
  app.js(`dspDatos = { estado: { tramo: 0, viaje: { tramos: [{ vuelo: 'AV1', origen: 'SKCL', destino: 'SKRG', origen_lat: 3, origen_lon: -76, destino_lat: 6, destino_lon: -75, plan: null }] } } };
    cur = { lat: 6, lng: -75.3 }; lastState = { connected: true, on_ground: false, gs: 250, alt: 15000, vs: -1800, sim_rate: ${rate} };
    tie = { k: 'llegada|0|AV1||aire', modo: 'llegada', i: 0, pedido: Date.now(), d: { seguridad: { anio: 2018, elev: 7000, finales: [[6, -75, 0]], esperas: [],
      msa: [{ de: 'RNG', lat: 6, lon: -75, nm: 25, sectores: [{ de: 0, ft: 12000 }, { de: 180, ft: 13000 }] }] } } };
    __alt = []; aeroAviso = () => {}; copDecir = () => __alt.push(__real);`);
  let alt = 15000;
  for (let ms = 0; ms < 150000 / rate; ms += 100) {
    alt = Math.max(fondo, alt - 1800 / 60 * rate / 10);
    app.js(`__real = ${alt};` + (ms % 400 ? '' : `lastState.alt = ${alt}; lastState.vs = ${alt > fondo ? -1800 : 0};`));
    app.timers.avanzar(100);
  }
  return JSON.parse(app.js('JSON.stringify(__alt)'));
}

for (const rate of [1, 2, 4]) {
  test(`a x${rate} avisa la altura mínima antes de ir 250 pies por debajo`, () => {
    const a = bajar(rate, 9000);
    assert.equal(a.length, 1, 'avisó ' + a.length + ' veces');
    assert.ok(a[0] >= 12750 && a[0] <= 13000, 'avisó a ' + Math.round(a[0]) + ' pies');
  });
  test(`a x${rate} no dice nada si te nivelas justo en la mínima`, () => assert.deepEqual(bajar(rate, 13000), []));
}

// ---------------------------------------------------------------------------
// «Ya toca bajar» (flight-progress.js y copiloto.js)
// ---------------------------------------------------------------------------
// Se acerca al punto de bajar a 440 nudos. Devuelve [[qué dijo, cuántos segundos de reloj faltaban]…]
function acercar(rate, copiloto) {
  const { js } = cargarApp();
  js(`routeTarget = { icao: 'SKBO', lat: 4.7, lon: -74.15 }; lastState = { on_ground: false, vs: 0, alt: 35000, sim_rate: ${rate} };
    copAvisa = ${copiloto}; var dichos = [], seg = 0; copAvisar = showToast = t => dichos.push([t, seg]);
    for (seg = 400; seg > 0; seg -= .5) { const min = seg * ${rate} / 60; avisoTod({ tod: min * 440 / 60, todMin: min, techo: 35000 }); }`);
  return JSON.parse(js('JSON.stringify(dichos)'));
}
for (const rate of [1, 2, 4]) {
  test(`a x${rate} el copiloto avisa la bajada 3 minutos de reloj antes, y otra vez con 24 segundos`, () => {
    const d = acercar(rate, true);
    assert.equal(d.length, 2);
    assert.ok(Math.abs(d[0][1] - 180) <= 1, 'faltaban ' + d[0][1] + ' s');
    assert.ok(Math.abs(d[1][1] - 24.5) <= 1, 'faltaban ' + d[1][1] + ' s');
  });
}
test('los minutos que dice son los tuyos, y a x4 lo aclara', () => {
  assert.deepEqual(acercar(1, true).map(d => d[0]), ['Capi, en unos 3 minutos empezamos a bajar.', 'Capi, ya toca bajar.']);
  assert.deepEqual(acercar(4, true).map(d => d[0]), ['Capi, a x4, en unos 3 minutos empezamos a bajar.', 'Capi, a x4, ya toca bajar.']);
  assert.match(acercar(4, false)[0][0], /^A x4, en ~3 min/);          // el aviso de siempre, con el copiloto callado
  assert.match(acercar(1, false)[0][0], /^En ~3 min/);
});

// ---------------------------------------------------------------------------
// Lugares para la foto (vistas.js)
// ---------------------------------------------------------------------------
// De Rionegro hacia el sur, derecho a 440 nudos y mirando cada 15 s de reloj, como la página
function alSur(rate) {
  const { js } = cargarApp();
  js(`var __ms = 1e12, dichos = []; Date = { now: () => __ms }; copAvisa = true; copAvisar = t => dichos.push(t);
    lastState = { connected: true, on_ground: false, lat: 6, lon: -75.35, alt: 33000, gs: 440, vs: 0, bank: 0, heading: 196, zulu_dia: 357, zulu_time: 15 * 3600, sim_rate: ${rate} };
    for (let i = 0; i < 240 / ${rate}; i++) {
      visVigilar();
      const s = lastState, nm = 440 / 3600 * 15 * ${rate}, h = s.heading * Math.PI / 180;
      s.lat += nm / 60 * Math.cos(h); s.lon += nm / 60 * Math.sin(h) / Math.cos(s.lat * Math.PI / 180); s.zulu_time += 15 * ${rate}; __ms += 15000;
    }`);
  return JSON.parse(js('JSON.stringify(dichos)'));
}
const LUGAR = /pasamos al lado del? (.+), por la/;
test('a x4 no se pierde ningún lugar que a x1 sí se avisa', () => {
  const uno = alSur(1).map(t => LUGAR.exec(t)[1]);
  assert.ok(uno.length >= 2, uno.join());
  for (const rate of [2, 4]) assert.deepEqual(alSur(rate).map(t => LUGAR.exec(t)[1]), uno, 'a x' + rate);
});
test('a x4 cuenta los minutos en tu reloj y siempre deja al menos uno', () => {
  for (const t of alSur(1)) assert.match(t, /^Capi, en unos [2-8] minutos pasamos/);
  for (const t of alSur(4)) assert.match(t, /^Capi, a x4, en (1 minuto|unos 2 minutos) pasamos/);
  assert.ok(![...alSur(1), ...alSur(4)].some(t => / de el /.test(t)), 'se dice «del»');
});
test('el atardecer se avisa a x4 con unos 5 minutos de reloj, y lo dice', () => {
  const { js } = cargarApp();
  js(`var dichos = []; copAvisa = true; copAvisar = t => dichos.push(t);
    lastState = { connected: true, on_ground: false, lat: -2, lon: -88, alt: 30000, gs: 420, vs: 0, bank: 0, heading: 0, zulu_dia: 357, sim_rate: 4 };
    for (let t = 21 * 3600; t < 24 * 3600; t += 60) { lastState.zulu_time = t; visVigilar(); }`);
  assert.equal(js('dichos.length'), 1);
  assert.match(js('dichos[0]'), /^Capi, a x4, en unos 5 minutos empieza el atardecer, por la izquierda/);
});

// ---------------------------------------------------------------------------
// Tu altura como crucero, cuando no hay plan (flight-progress.js)
// ---------------------------------------------------------------------------
function nivelar(rate) {
  const { js } = cargarApp();
  js(`var __ms = 1e12; Date = { now: () => __ms }; lastState = { on_ground: false, alt: 24000, vs: 0, sim_rate: ${rate} }; segundosNivelado()`);
  for (let s = 1; s <= 300; s++) if (js('__ms += 1000; segundosNivelado()') >= 60) return s;
  return null;
}
test('un minuto de vuelo nivelado alcanza a cualquier velocidad, con 15 segundos de reloj como mínimo', () => {
  assert.deepEqual([1, 2, 4, 16].map(nivelar), [60, 30, 15, 15]);
});

// ---------------------------------------------------------------------------
// «Preparados para el despegue» detrás de una demostración larga (cabina.js)
// ---------------------------------------------------------------------------
const VOZ = `cabDesbloqueado = cabPrendido = cabMeToca = true; cabMute = false; cabUltimoId = 1; cabFaseActual = 'rodaje_salida';
  cabCampana = (n, f) => f(); cabClick = f => f(); aeroAviso = () => {}; cabRuido = () => { ruido++; return () => { ruido--; }; };
  var ruido = 0, dicho = [], fines = [], cortes = 0; cabDecir = (t, l, q, fin) => { dicho.push(t); fines.push(fin); };
  speechSynthesis = { cancel() { cortes++; }, getVoices: () => [] };
  cabCola = [{ id: 1, clave: 'seguridad', texto: 'La demostración, que es larga.', fase: 'rodaje_salida', fases: ['puerta', 'rodaje_salida'], prioridad: 2, invalidar_en_cambio_fase: true, t: 0 }]; cabSiguiente();`;
const DESPEGUE = { id: 2, clave: 'despegue', texto: 'Tripulación, preparados para el despegue.', fase: 'despegue', fases: ['rodaje_salida', 'despegue'], prioridad: 2, ttl_ms: 25000, invalidar_en_cambio_fase: true, t: 100 };
async function llega(app, fase, a) {
  app.setFetch(() => Promise.resolve({ ok: true, json: () => Promise.resolve({ ultimo_id: a ? a.id : 1, ahora: 101, fase: fase, anuncios: a ? [a] : [] }) }));
  app.js('cabPedir()'); await espera();
}

test('la demostración cede el turno a «preparados para el despegue», que no puede esperar', async () => {
  const app = cargarApp({ relojControlado: true }); app.js(VOZ);
  await llega(app, 'despegue', DESPEGUE);
  app.timers.avanzar(100);
  assert.deepEqual([app.js('dicho.length'), app.js('dicho[1]'), app.js('cortes')], [2, DESPEGUE.texto, 1]);
  assert.equal(app.js('ruido'), 1, 'el ruido de la radio de la que se cortó sigue sonando');
  // La voz del navegador avisa tarde que la callaron: eso no puede soltar el turno de la nueva
  app.js('fines[0]()'); app.timers.avanzar(3000);
  assert.equal(app.js('cabHablando'), true);
  app.js('fines[1]()'); app.timers.avanzar(3000);
  assert.deepEqual([app.js('cabHablando'), app.js('ruido')], [false, 0]);
});

test('no se corta lo que todavía vale, ni por algo que puede esperar', async () => {
  const app = cargarApp({ relojControlado: true }); app.js(VOZ);
  await llega(app, 'rodaje_salida', Object.assign({}, DESPEGUE, { fase: 'rodaje_salida' }));   // sigue rodando: espera su turno
  assert.deepEqual([app.js('dicho.length'), app.js('cortes'), app.js('cabCola.length')], [1, 0, 1]);
  await llega(app, 'despegue', null);                                                          // y ahí ya no puede esperar
  assert.deepEqual([app.js('dicho.length'), app.js('cortes')], [2, 1]);
  const otra = cargarApp({ relojControlado: true }); otra.js(VOZ);
  await llega(otra, 'crucero', { id: 2, clave: 'crucero', texto: 'Ya en crucero.', fase: 'crucero', fases: ['crucero'], prioridad: 1, invalidar_en_cambio_fase: true, t: 100 });
  assert.deepEqual([otra.js('dicho.length'), otra.js('cortes')], [1, 0]);
});

test('en la cola se queda lo que el servidor todavía permite en la fase nueva', () => {
  const { js } = cargarApp();
  js(`cabFaseActual = 'ascenso'; cabCola = [{ clave: 'cinturones', fase: 'ascenso', fases: ['despegue', 'ascenso', 'crucero'], invalidar_en_cambio_fase: true },
    { clave: 'despegue', fase: 'despegue', fases: ['rodaje_salida', 'despegue'], invalidar_en_cambio_fase: true }]; cabCambiarFase('crucero');`);
  assert.equal(js("cabCola.map(a => a.clave).join()"), 'cinturones');
  assert.equal(js(`cabEncolar([], [{ clave: 'bienvenida_aire', texto: 'Hola', fase: 'ascenso', fases: ['ascenso', 'crucero'], invalidar_en_cambio_fase: true }], 0, 'crucero').length`), 1);
});

test('callar la voz también apaga el ruidito de la radio', () => {
  const app = cargarApp({ relojControlado: true }); app.js(VOZ);
  assert.equal(app.js('ruido'), 1);
  app.js('cabCallar()');
  assert.equal(app.js('ruido'), 0);
});

test('en un vuelo cortico, mientras subes, «ya toca bajar» no se adelanta', () => {
  const { js } = cargarApp();
  js(`routeTarget = { icao: 'SKPE', lat: 4.8, lon: -75.7 }; lastState = { on_ground: false, vs: 2200, alt: 9000, sim_rate: 4 }; copAvisa = true;
    var dichos = []; copAvisar = t => dichos.push(t); avisoTod({ tod: 10, todMin: 2.5, toc: 4, tocMin: 1.2, techo: 12000 });`);
  assert.deepEqual(JSON.parse(js('JSON.stringify(dichos)')), ['Capi, a x4, en 1 minuto empezamos a bajar.']);
  js('avisoTod({ tod: 2.5, todMin: .6, toc: 1, tocMin: .3, techo: 12000 })');
  assert.equal(js('dichos[1]'), 'Capi, a x4, ya toca bajar.');
});
