// Copiloto (static/js/copiloto.js): lo que manda, qué hace si falla y el micrófono compartido.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const resp = (d, ok = true) => Promise.resolve({ ok, status: ok ? 200 : 500, json: () => Promise.resolve(d) });
const EN_RUTA = "routeTarget = {icao:'SKBO', lat:4.7, lon:-74.15}; lastNmLeft = 116;"
  + " lastState = {lat:6.16, lon:-75.42, alt:9000, vs:1800, on_ground:false, magvar:-8}; lastGs = 280;";

test('sin ruta la guía va en null y no revienta', () => {
  const { js } = cargarApp();
  js('routeTarget = null; lastState = null');
  assert.deepEqual([js('copGuia().destino'), js('copGuia().techo_ft'), js('copGuia().tod_nm')], [null, null, null]);
});

test('con ruta manda el mismo cálculo de la pantalla', () => {
  const { js } = cargarApp();
  js(EN_RUTA);
  assert.equal(js('copGuia().destino'), 'SKBO');
  assert.equal(js('copGuia().techo_ft'), js('calcVnav(116).techo'));
  assert.equal(js('copGuia().tod_nm'), js('calcVnav(116).tod'));
  assert.equal(js('copGuia().vel_sug_kt'), null);       // subiendo no hay velocidad de la tabla
});

test('pregunta por su ruta, nunca por la de los pasajeros, y escapa lo que se escribe', async () => {
  const urls = [];
  const app = cargarApp();                              // al arrancar la página pide otras cosas
  app.setFetch((u, o) => { urls.push([u, o]); return resp({ ok: true, texto: 'Claro.', voz: 'Claro.' }); });
  await app.js("copPreguntar('<b>hola</b>')");
  assert.deepEqual(urls.map(u => u[0]), ['/api/copiloto']);
  assert.equal(JSON.parse(urls[0][1].body).texto, '<b>hola</b>');
  assert.ok(!app.js('copHtmlCharla()').includes('<b>hola'));
  assert.equal(app.js('copCharla.length'), 2);
});

for (const [nombre, f] of [['error del servidor', () => resp({ ok: false, motivo: 'Se cayó' }, false)],
  ['respuesta que no es JSON', () => Promise.resolve({ ok: false, json: () => Promise.reject(new Error('no')) })],
  ['sin red', () => Promise.reject(new Error('red'))]]) {
  test('si falla, la charla queda como estaba: ' + nombre, async () => {
    const { js, setFetch } = cargarApp();
    setFetch(f);
    js("copCharla = [{de:'copiloto', texto:'antes'}]");
    await js("copPreguntar('hola')");
    assert.equal(js('copCharla.length'), 1);
    assert.equal(js('copEsperando'), false);
    assert.ok(js('copEstado').length > 3);
  });
}

function conVoz(js) {
  js(`var recs = []; window.SpeechRecognition = function () { recs.push(this); this.start = () => {}; this.stop = () => { this.parado = true; }; };
    cabOrigenSeguro = () => true; cabCampana = (n, f) => f(); cabClick = f => f(); cabDesbloquear = () => {};
    var alCopiloto = [], aPasajeros = []; copPreguntar = t => { alCopiloto.push(t); }; `);
}
const oye = (i, t) => `recs[${i}].onresult({results:[[{transcript:'${t}'}]]}); recs[${i}].onend();`;

test('si estaba abierto el de los pasajeros, el copiloto lo descarta', () => {
  const { js } = cargarApp();
  conVoz(js);
  js("cabIniciarMic(t => aPasajeros.push(t), () => {}, 'es'); copHablar();");
  js(oye(0, 'damas y caballeros'));                    // el viejo entrega tarde lo que oyó
  assert.equal(js('aPasajeros.length'), 0);
  assert.equal(js('cabEscuchando && copMic'), true);   // y no apaga al nuevo
  js(oye(1, 'a que altura'));
  assert.deepEqual([js('alCopiloto[0]'), js('copMic'), js('cabEscuchando')], ['a que altura', false, false]);
});

test('avisa una sola vez cada cosa, y con el interruptor apagado queda el aviso de siempre', () => {
  const { js } = cargarApp();
  js(EN_RUTA + " lastState.vs = 0; var toasts = []; showToast = t => toasts.push(t); copDecir = () => {};");
  js("for (let i = 0; i < 4; i++) { avisoTod({tod:15, todMin:3, techo:21000}); }");
  js("for (let i = 0; i < 4; i++) { avisoTod({tod:2, todMin:1, techo:21000}); }");
  assert.deepEqual([js('copCharla.length'), js('toasts.length')], [2, 0]);
  js("copAvisa = false; todAviso = {clave:null, previo:false, ahora:false}; avisoTod({tod:2, todMin:1, techo:21000});");
  assert.deepEqual([js('copCharla.length'), js('toasts.length')], [2, 1]);
});

test('no habla encima de la tripulación y la deja seguir después', () => {
  const app = cargarApp({ relojControlado: true });
  const { js } = app;
  js("var dicho = []; var soltar = null; cabDecir = (t, l, q, fin) => { dicho.push(t); soltar = fin; }; cabHablando = true; copDecir('hola')");
  assert.equal(js('dicho.length'), 0);
  js('cabHablando = false');
  app.timers.avanzar(600);
  assert.deepEqual([js('dicho.length'), js('cabHablando')], [1, true]);
  js('soltar()');
  assert.equal(js('cabHablando'), false);
});

// «Voy.» y enseguida «Piloto automático puesto»: la segunda se perdía y la voz quedaba ocupada todo el vuelo
test('dos frases seguidas se dicen en orden y al final la voz queda libre', () => {
  const app = cargarApp({ relojControlado: true });
  const { js } = app;
  js("var dicho = [], fines = []; cabDecir = (t, l, q, fin) => { dicho.push(t); fines.push(fin); };"
    + " copDecir('uno'); copDecir('dos')");
  assert.equal(js("dicho.join()"), 'uno');
  js('fines[0]()');
  app.timers.avanzar(1500);
  assert.equal(js("dicho.join()"), 'uno,dos');
  js('fines[1]()');
  app.timers.avanzar(1500);
  assert.deepEqual([js('cabHablando'), js('copHablando')], [false, false]);
});

test('al callarlo no sigue con lo que tenía en espera', () => {
  const app = cargarApp({ relojControlado: true });
  const { js } = app;
  js("var dicho = [], fines = []; cabCortarVoz = () => {}; cabDecir = (t, l, q, fin) => { dicho.push(t); fines.push(fin); };"
    + " copDecir('uno'); copDecir('dos'); copCallar(); fines[0]()");
  app.timers.avanzar(5000);
  assert.deepEqual([js("dicho.join()"), js('cabHablando')], ['uno', false]);
});

test('las preguntas rápidas cambian con el momento', () => {
  const { js } = cargarApp();
  js(EN_RUTA);
  assert.match(js('copRapidas()[0]'), /autopiloto/);   // subiendo
  js('lastState.vs = 0');
  assert.match(js('copRapidas()[0]'), /bajar/);
  js('lastState.vs = -1500');
  assert.match(js('copRapidas()[0]'), /velocidad/);
  js('lastState.on_ground = true');
  assert.match(js('copRapidas()[0]'), /altura/);
});

test('"¿Lo hago?" muestra Sí y No solo mientras es el último mensaje', async () => {
  const app = cargarApp();
  const cuerpos = [];
  app.setFetch((u, o) => { if (o) cuerpos.push(JSON.parse(o.body));
    return resp({ ok: true, texto: '¿Lo hago?', voz: '¿Lo hago?', confirmar: true }); });
  await app.js("copPreguntar('quita el piloto')");
  assert.ok(app.js('copHtmlCharla()').includes('data-cop-p="Sí"'));
  app.js("copSumar({de:'copiloto', texto:'Capi, ya toca bajar.'})");
  assert.ok(!app.js('copHtmlCharla()').includes('data-cop-p'));
  assert.equal(cuerpos[0].control, true);
});

const VIAJE = " dspDatos = {estado:{tramo:0, viaje:{tramos:[{vuelo:'AV1', origen:'SKRG', destino:'SKBO', std:50000, sta:57600}]}}};"
  + " copDecir = () => {}; cabFaseActual = 'crucero'; etaMinutes = () => 20;"
  + " Object.assign(lastState, {connected:true, local_time:57000, zulu_time:75000, vs:0});";

test('en crucero dice solo la hora de llegada y el retraso, una vez, y otra si cambia', () => {
  const { js } = cargarApp();
  js(EN_RUTA + VIAJE + ' for (let i = 0; i < 5; i++) copVigilarHora();');
  assert.equal(js('copCharla.length'), 1);
  assert.match(js('copCharla[0].texto'), /10 minutos tarde, llegamos a eso de las 4:10 de la tarde/);
  js('etaMinutes = () => 45; copVigilarHora()');
  assert.equal(js('copCharla.length'), 1);                  // recién lo dijo
  js('copHoraDicha.t = 0; copVigilarHora()');
  assert.match(js('copCharla[1].texto'), /35 minutos tarde/);
  assert.deepEqual([js('copGuia().tarde_min'), js('copGuia().llega')], [35, '4:35 de la tarde']);
});

test('cruzando husos el retraso va con la hora de donde se salió', () => {
  const { js } = cargarApp();
  js(EN_RUTA + VIAJE + ' lastState.local_time += 3600; lastState.despegue = {huso_s:-18000};');
  assert.deepEqual([js('copLlegada().tarde'), js('copLlegada().txt')], [10, '5:10 de la tarde']);
});

test('sin viaje, sin horario o con los avisos apagados no dice nada; en la puerta avisa una vez', () => {
  const { js } = cargarApp();
  js(EN_RUTA + VIAJE + ' dspDatos.estado.viaje.tramos[0].sta = null; copVigilarHora(); dspDatos = null; copVigilarHora();');
  js(VIAJE + ' copAvisa = false; copVigilarHora();');
  assert.equal(js('copCharla.length'), 0);
  js("copAvisa = true; cabFaseActual = 'puerta'; lastState.on_ground = true; lastState.local_time = 50400; copVigilarHora(); copVigilarHora();");
  assert.equal(js('copCharla.length'), 1);
  assert.match(js('copCharla[0].texto'), /salíamos a las 1:53 de la tarde/);
});
