// Voz del PC y micrófono que nunca se queda escuchando (static/js/cabina.js y copiloto.js).
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const espera = () => new Promise(r => setTimeout(r, 15));
const AUDIO = `cabFuentes = []; cabAudio = { state: 'running', destination: {}, resume() {},
  decodeAudioData: (b, ok) => ok({ duration: 1 }),
  createGain: () => ({ gain: {}, connect() {} }),
  createBufferSource: () => { const s = { connect() {}, start() { cabFuentes.push(s); }, stop() { s.parada = true; } }; return s; } };
  cabCadenaRadio = () => ({});`;
const wav = () => Promise.resolve({ ok: true, arrayBuffer: () => Promise.resolve(new ArrayBuffer(4)) });

test('la voz sale del PC: hombre el capitán, mujer la tripulación, y avisa al terminar', async () => {
  const { js, setFetch } = cargarApp();
  const cuerpos = [];
  js('var cabFuentes; var fines = 0;' + AUDIO);
  setFetch((u, o) => { cuerpos.push([u, JSON.parse(o.body)]); return wav(); });
  js("cabDecir('Hola', 'es-MX', 'capitan', () => { fines++; }); cabDecir('Hola', 'es-MX', 'tripulacion', () => { fines++; })");
  await espera();
  assert.deepEqual(cuerpos.map(c => [c[0], c[1].genero]), [['/api/voz', 'Male'], ['/api/voz', 'Female']]);
  js('cabFuentes[0].onended()');
  assert.equal(js('fines'), 1);
});

test('si el PC no puede hablar, habla el navegador', async () => {
  const { js, setFetch } = cargarApp();
  js('var cabFuentes; var dicho = [];' + AUDIO + 'cabDecirNavegador = (t, l, q, fin) => { dicho.push(t); fin(); }; var fines = 0;');
  setFetch(() => Promise.resolve({ ok: false, status: 404 }));
  js("cabDecir('Hola', 'es-MX', 'capitan', () => { fines++; })");
  await espera();
  assert.equal(js('dicho.join()'), 'Hola.');
  assert.equal(js('fines'), 1);
});

test('callar mientras se baja: ya no suena ni avisa', async () => {
  const { js, setFetch } = cargarApp();
  js('var cabFuentes; var fines = 0;' + AUDIO);
  setFetch(wav);
  js("cabDecir('Hola', 'es-MX', 'capitan', () => { fines++; }); cabCortarVoz()");
  await espera();
  assert.equal(js('cabFuentes.length'), 0);
  assert.equal(js('fines'), 0);
});

const MIC = `cabOrigenSeguro = () => true; cabCampana = (n, f) => f(); cabClick = f => f(); cabDesbloquear = () => {}; cabAsegurarAudio = () => {};
  var preguntas = []; copPreguntar = t => { preguntas.push(t); };`;

test('segundo toque antes de que abra el micrófono: no se queda escuchando ni graba a escondidas', async () => {
  const { js } = cargarApp();
  js(MIC + `var soltar, paradas = 0; globalThis.MediaRecorder = function () { throw new Error('grabó'); };
    globalThis.navigator = { mediaDevices: { getUserMedia: () => new Promise(r => { soltar = r; }) } };`);
  js('copHablar(); copHablar()');
  assert.equal(js('copMic || cabEscuchando'), false);
  js('soltar({ getTracks: () => [{ stop() { paradas++; } }] })');
  await espera();
  assert.equal(js('paradas'), 1);
});

test('en VS Code oye el PC, y el segundo toque lo manda', async () => {
  const { js, setFetch } = cargarApp();
  const urls = [];
  let contestar;
  js(MIC + "globalThis.navigator = { userAgent: 'Mozilla Code/1.99 Electron/34' }; window.location = { hostname: 'localhost' };");
  setFetch(u => {
    urls.push(u);
    return u === '/api/oir' ? new Promise(r => { contestar = r; }) : Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true }) });
  });
  js('copHablar()');
  assert.equal(js('copMic'), true);
  js('copHablar()');
  contestar({ ok: true, json: () => Promise.resolve({ ok: true, texto: 'cómo vamos' }) });
  await espera();
  assert.deepEqual(urls, ['/api/oir', '/api/oir/parar']);
  assert.equal(js('preguntas.join()'), 'cómo vamos');
  assert.equal(js('copMic || cabEscuchando'), false);
});

test('con ruido de motores de fondo igual nota el silencio', () => {
  const { js } = cargarApp();
  assert.equal(js(`(() => { const e = {}; let t = 0, corto = false;
    for (const [n, v] of [[10, 0.06], [10, 0.3], [30, 0.06]]) for (let i = 0; i < n; i++) corto = cabVadPaso(e, v, t += 100) || corto;
    return corto; })()`), true);
});

test('la clase trae botones, solo en el último mensaje', () => {
  const { js } = cargarApp();
  js("copCharla = [{de:'copiloto', texto:'a', botones:['Siguiente']}, {de:'copiloto', texto:'b', botones:['Siguiente','Salir']}]");
  assert.equal(js('copHtmlCharla()').match(/data-cop-p="Siguiente"/g).length, 1);
});

const COLA = `cabDesbloqueado = true; cabPrendido = true; cabMute = false; cabCampana = (n, f) => f(); cabClick = f => f();
  cabRuido = () => () => {}; var dicho = [], avisos = []; aeroAviso = (q, t) => { avisos.push(t); };
  cabDecir = (t, l, q, fin) => { dicho.push(t); };`;

test('con la app en dos pantallas, la que no tiene el turno muestra el texto y no habla', () => {
  const { js } = cargarApp();
  js(COLA + "cabMeToca = false; cabCola = [{ quien: 'capitan', texto: 'Hola' }]; cabSiguiente();");
  assert.equal(js('dicho.length'), 0);
  assert.equal(js('avisos.join()'), 'Hola');
  assert.equal(js('cabHablando'), false);
  assert.equal(js("cabHablarPasajero({ texto: 'Uy', asiento: '3A' })"), false);
});

test('un anuncio espera a que el pasajero termine, y si lo callan no se queda esperando', () => {
  const { js } = cargarApp();
  js(COLA + "cabMeToca = true; cabPaxHablando = true; cabCola = [{ quien: 'capitan', texto: 'Hola' }]; cabSiguiente();");
  assert.equal(js('dicho.length'), 0);
  js('cabCortarVoz(); cabSiguiente();');
  assert.equal(js('dicho.join()'), 'Hola');
});

// ---- Voces dobles (2026-12-23): nunca dos a la vez en la misma pantalla ----
test('una voz nueva calla la anterior, y la que no avisó el final no queda esperando', async () => {
  const { js, setFetch } = cargarApp();
  js('var cabFuentes; var fines = 0;' + AUDIO + 'var vencen = []; setTimeout = f => { vencen.push(f); return 0; };');
  setFetch(wav);
  js("cabDecir('Uno', 'es-MX', 'capitan', () => { fines++; })");
  await espera();
  js('vencen.forEach(f => f())');
  assert.equal(js('cabFuentes[0].parada'), true);   // audio dormido: se cancela, no suena al despertar
  assert.equal(js('fines'), 1);
  js("cabDecir('Dos', 'es-MX', 'capitan', () => {})");
  await espera();
  js("cabDecir('Tres', 'es-MX', 'capitan', () => {})");
  await espera();
  assert.deepEqual([js('cabFuentes[1].parada'), js('cabFuentes[2].parada')], [true, undefined]);
});

test('el mismo anuncio que llega en dos pedidos se dice una vez', async () => {
  const { js, setFetch } = cargarApp();
  js('cabUltimoId = 4; cabSiguiente = () => {}; cabCola = []');
  setFetch(() => Promise.resolve({ ok: true, json: () => Promise.resolve({ ultimo_id: 5, ahora: 0, anuncios: [{ id: 5, texto: 'Hola', t: 0 }] }) }));
  js('cabPedir(); cabPedir()');
  await espera();
  assert.equal(js('cabCola.length'), 1);
});

test('dos pasajeros no hablan encima, y callar durante la campanita no lo dice después', async () => {
  const { js } = cargarApp();
  js(`var dichos = 0, soltar; cabVozPc = () => { dichos++; }; cabPrendido = cabDesbloqueado = cabMeToca = true; cabMute = false;
    cabHablarPasajero({ texto: 'Uno', asiento: '1A' }, () => {}); cabHablarPasajero({ texto: 'Dos', asiento: '2A' }, () => {});`);
  assert.equal(js('dichos'), 1);
  js(`cabPaxHablando = false; cabCampana = (n, f) => { soltar = f; }; cabDecir = () => { dichos++; }; cabRuido = () => () => {};
    cabCola = [{ texto: 'Bienvenidos', quien: 'capitan' }]; cabSiguiente(); cabCallar(); soltar();`);
  assert.equal(js('dichos'), 1);
});
