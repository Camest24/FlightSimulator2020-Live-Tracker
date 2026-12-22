// Anuncios de cabina (static/js/cabina.js): voz elegida, cola y subtítulo.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const app = cargarApp();
const js = app.js;

const VOCES = [
  { name: 'Samantha', lang: 'en-US' }, { name: 'Mónica', lang: 'es-ES' },
  { name: 'Paulina', lang: 'es-MX' }, { name: 'Juan', lang: 'es-MX' }, { name: 'Eddy', lang: 'es_US' },
];

test('cabVoz: Paulina para es-MX, Mónica para es-ES, y algo en el idioma si no está la exacta', () => {
  app.ctx.__v = VOCES;
  assert.equal(js('cabVoz(__v, "es-MX").name'), 'Paulina');
  assert.equal(js('cabVoz(__v, "es-ES").name'), 'Mónica');
  assert.equal(js('cabVoz(__v, "es-US").name'), 'Eddy');     // es_US de Safari
  assert.equal(js('cabVoz(__v, "en-GB").name'), 'Samantha'); // sin inglés británico
  assert.equal(js('cabVoz([], "es-MX")'), null);
});

test('cabEncolar: descarta los viejos y no deja amontonar (sim rate 4x)', () => {
  app.ctx.__n = [{ id: 1, t: 100 }, { id: 2, t: 900 }, { id: 3, t: 950 }, { id: 4, t: 990 }];
  assert.equal(js('cabEncolar([], __n, 1000).map(a => a.id).join()'), '3,4');
  assert.equal(js('cabEncolar([], [{id: 9, t: 500}], 1000).length'), 0);
});

test('cabTexto: quién habla y el texto', () => {
  assert.equal(js('cabTexto({quien: "capitan", texto: "Hola"})'), 'Capitán · Hola');
  assert.equal(js('cabTexto({quien: "tripulacion", texto: "Hola"})'), 'Tripulación · Hola');
});

test('aerolínea e idioma a mano: selector y chips', () => {
  const h = js(`cabHtmlManual({ ok: true, aerolinea: 'latam', idioma: 'en',
    opciones: [{ slug: 'avianca', nombre: 'Avianca' }, { slug: 'latam', nombre: 'LATAM' }] })`);
  assert.ok(h.includes('value="latam" selected') && h.includes('Automática'));
  assert.ok(h.includes('class="dsp-chip on" data-idioma="en"'));
  assert.equal(js(`cabHtmlManual(null)`), '');
});

test('micrófono del capitán: HTML con soporte de voz y fallback manual sin voz', () => {
  const sinVoz = js(`cabHtmlVoz(false, false, '')`);
  assert.ok(sinVoz.includes('cab-voz-txt') && sinVoz.includes('data-cab-enviar') && !sinVoz.includes('data-cab-mic'));
  assert.ok(sinVoz.includes('no soporta voz'));

  // 2026-12-21: el micrófono del capitán solo es el botón de afuera (#aero-mic-btn), no en el panel
  // y la voz no tiene ajustes (automática): ni texto, ni idioma, ni modo, ni tono, ni intensidad, ni tipo de brief
  const conVoz = js(`cabHtmlVoz(true, false, '')`);
  assert.ok(!conVoz.includes('data-cab-mic') && !conVoz.includes('cab-mic-btn') && !conVoz.includes('cab-voz-txt'));
  ['data-cab-voz-lang', 'data-cab-voz-modo', 'data-cab-int', 'data-cab-tono', 'data-cab-brief', '<details'].forEach(x => assert.ok(!conVoz.includes(x), x));
  assert.ok(conVoz.includes('id="cab-mute-btn"') && conVoz.includes('Voz de la cabina'));
  js(`cabFaseActual = 'rodaje_salida'`); assert.equal(js('cabBriefAuto()'), 'salida');
  js(`cabFaseActual = 'descenso'`); assert.equal(js('cabBriefAuto()'), 'aproximacion');
  js(`cabFaseActual = 'crucero'`); assert.equal(js('cabBriefAuto()'), null);
  js(`cabFaseActual = null`);
  assert.ok(!js(`cabHtmlVoz(true, true, 'Escuchando…')`).includes('Detener micrófono'));

  // CAB_RADIO sigue intacto
  assert.equal(js('CAB_RADIO.activo'), true);
  assert.equal(js('CAB_RADIO.sonidosAmbiente'), true);
});

test('cabIniciarMic usa webkitSpeechRecognition con idioma ES/EN y entrega el texto capturado', () => {
  assert.equal(js('cabLangVoz("es")'), 'es-CO');
  assert.equal(js('cabLangVoz("en")'), 'en-US');
  js(`
    globalThis.__langUsado = '';
    window.webkitSpeechRecognition = function FakeSR() {
      this.start = () => {
        globalThis.__langUsado = this.lang;
        if (this.onresult) this.onresult({ results: [[{ transcript: 'Light turbulence ahead' }]] });
        if (this.onend) this.onend();
      };
      this.stop = () => {};
    };
    globalThis.__capturado = '';
    globalThis.__okMic = cabIniciarMic(t => { globalThis.__capturado = t; }, null, 'en');
  `);
  assert.equal(js('cabSoportaVoz()'), true);
  assert.equal(js('__okMic'), true);
  assert.equal(js('__langUsado'), 'en-US');
  assert.equal(js('__capturado'), 'Light turbulence ahead');
  assert.equal(js('cabEscuchando'), false);
  js('delete window.webkitSpeechRecognition;');
});

test('cabEnviarVoz programa reacción de pasajeros a 1000 ms refrescando pasajeros en canal único #aero-reacciones', async () => {
  js(`
    cabLimpiarReacciones();
    globalThis.__avisos = [];
    globalThis.__pedirN = 0;
    globalThis.__delayMs = null;
    globalThis.__cbReac = null;
    globalThis.__origFetch = globalThis.fetch;
    globalThis.__origTimeout = globalThis.setTimeout;
    globalThis.__origAviso = aeroAviso;
    globalThis.__origPedir = typeof paxPedir === 'function' ? paxPedir : null;
    aeroAviso = (t, x) => { globalThis.__avisos.push([t, x]); };
    paxPedir = () => { globalThis.__pedirN++; };
    globalThis.setTimeout = (fn, ms) => { if (ms === 1000) { globalThis.__delayMs = ms; globalThis.__cbReac = fn; } return 1; };
    globalThis.fetch = () => Promise.resolve({ json: () => Promise.resolve({
      ok: true, intencion: 'turbulencia', delta_humor: -4,
      reacciones: [{ id: 77, asiento: '12A', texto: 'Ya me abroché el cinturón.' }]
    }) });
  `);
  await app.ctx.cabEnviarVoz('Ligera turbulencia', 'local');
  assert.equal(js('__delayMs'), 1000);
  assert.equal(js('__pedirN'), 0);
  js('__cbReac()');
  assert.equal(js('__pedirN'), 1);
  // Canal único: aparece en cabReacVisibles (#aero-reacciones) y NO se duplica en aeroAviso
  assert.equal(js('cabReacVisibles.length'), 1);
  assert.ok(js('cabReacVisibles[0].titulo').includes('turbulencia') && js('cabReacVisibles[0].texto').includes('12A'));
  assert.equal(js('__avisos.length'), 1); // solo el aviso de "Anuncio enviado", no la reacción
  js(`
    cabLimpiarReacciones();
    globalThis.fetch = globalThis.__origFetch;
    globalThis.setTimeout = globalThis.__origTimeout;
    aeroAviso = globalThis.__origAviso;
    if (globalThis.__origPedir) paxPedir = globalThis.__origPedir;
  `);
});

test('cabIniciarMic detecta origen no seguro (HTTPS requerido) sin abrir teclado', () => {
  js(`
    window.isSecureContext = false;
    globalThis.__est = '';
    globalThis.__avisosHttps = [];
    globalThis.__origAvisoH = aeroAviso;
    aeroAviso = (t, x) => { globalThis.__avisosHttps.push([t, x]); };
    globalThis.__okHttps = cabIniciarMic(() => {}, m => { globalThis.__est = m; }, 'es');
    aeroAviso = globalThis.__origAvisoH;
    delete window.isSecureContext;
  `);
  assert.equal(js('__okHttps'), false);
  assert.ok(js('__est').includes('HTTPS requerido'));
  assert.ok(js('__avisosHttps[0][1]').includes('HTTPS requerido'));
});

test('cabIniciarMic usa MediaRecorder -> /api/stt cuando no hay SpeechRecognition y cae limpio en 501', async () => {
  js(`
    globalThis.__sttEstados = [];
    globalThis.__sttAvisos = [];
    globalThis.__origFetchStt = globalThis.fetch;
    globalThis.__origAvisoStt = aeroAviso;
    aeroAviso = (t, x) => { globalThis.__sttAvisos.push([t, x]); };
    globalThis.FormData = function FakeFD() { this.append = () => {}; };
    globalThis.Blob = function FakeBlob(c, o) { this.size = 4; this.type = (o && o.type) || 'audio/webm'; };
    globalThis.navigator = { mediaDevices: { getUserMedia: () => Promise.resolve({ getTracks: () => [{ stop() {} }] }) } };
    globalThis.MediaRecorder = function FakeMR() {
      this.state = 'recording';
      this.mimeType = 'audio/webm';
      this.start = () => {
        if (this.ondataavailable) this.ondataavailable({ data: { size: 4 } });
        this.state = 'inactive';
        if (this.onstop) this.onstop();
      };
      this.stop = () => {};
    };
    globalThis.fetch = () => Promise.resolve({ status: 501, json: () => Promise.resolve({ ok: false, motivo: 'STT no configurado; escribe manual.' }) });
    globalThis.__okMR = cabIniciarMic(() => {}, m => { globalThis.__sttEstados.push(m); }, 'es');
  `);
  await new Promise(r => setTimeout(r, 20));
  assert.equal(js('__okMR'), true);
  assert.ok(js('__sttEstados.join("|")').includes('STT no configurado'));
  assert.ok(js('__sttAvisos[0][0]').includes('STT'));
  js(`
    globalThis.fetch = globalThis.__origFetchStt;
    aeroAviso = globalThis.__origAvisoStt;
    delete globalThis.MediaRecorder;
    delete globalThis.navigator;
  `);
});

test('VAD por silencio: ignora silencio inicial, corta tras ~1.7 s post-voz y limpia AudioContext', () => {
  // RMS en silencio (bytes en 128) = 0; con señal != 128 > umbral
  assert.equal(js('cabRms(new Uint8Array([128, 128, 128, 128]))'), 0);
  assert.ok(js('cabRms(new Uint8Array([128, 200, 56, 200]))') > 0.2);

  js(`
    const est = { hablo: false, silencioDesde: null };
    // Silencio inicial prolongado: NO debe cortar antes de que el usuario hable
    globalThis.__s0 = cabVadPaso(est, 0.0, 0);
    globalThis.__s1 = cabVadPaso(est, 0.0, 5000);
    // Empieza a hablar
    globalThis.__v1 = cabVadPaso(est, 0.08, 5200);
    // Silencio corto (< 1700 ms): todavía no corta
    globalThis.__s2 = cabVadPaso(est, 0.0, 5500);
    globalThis.__s3 = cabVadPaso(est, 0.0, 6800);
    // Vuelve a hablar: reinicia contador de silencio
    globalThis.__v2 = cabVadPaso(est, 0.05, 6900);
    globalThis.__s4 = cabVadPaso(est, 0.0, 7000);
    // Silencio continuo >= 1700 ms: dispara corte automático
    globalThis.__s5 = cabVadPaso(est, 0.0, 8700);
  `);
  assert.equal(js('__s0'), false);
  assert.equal(js('__s1'), false);
  assert.equal(js('__v1'), false);
  assert.equal(js('__s2'), false);
  assert.equal(js('__s3'), false);
  assert.equal(js('__v2'), false);
  assert.equal(js('__s4'), false);
  assert.equal(js('__s5'), true);

  // Limpieza de AudioContext y timer al llamar cabDetenerMic(true)
  js(`
    globalThis.__cerrado = false;
    cabVadAudio = { close() { globalThis.__cerrado = true; } };
    cabVadTimer = setInterval(() => {}, 10000);
    cabDetenerMic(true);
  `);
  assert.equal(js('__cerrado'), true);
  assert.equal(js('cabVadTimer'), null);
  assert.equal(js('cabVadAudio'), null);
  js('cabCancelarEnvio = false;');
});

test('botón PA principal y delay de 1000 ms con cancelación sin duplicados', () => {
  assert.equal(js('CAB_REACCION_DELAY_MS'), 1000);
  // Sincronización de estado aria-pressed y clase .on en #aero-mic-btn y #cab-mic-btn
  js(`
    const mkBtn = () => ({
      cls: new Set(), attrs: {}, title: '',
      classList: { toggle(c, v) { if (v) this._s.add(c); else this._s.delete(c); }, _s: null },
      setAttribute(k, v) { this.attrs[k] = v; }
    });
    const bExt = mkBtn(); bExt.classList._s = bExt.cls;
    const bInt = mkBtn(); bInt.classList._s = bInt.cls;
    const origGet = document.getElementById;
    document.getElementById = id => id === 'aero-mic-btn' ? bExt : id === 'cab-mic-btn' ? bInt : origGet.call(document, id);
    cabEscuchando = true;
    cabSincronizarMicUI();
    globalThis.__extOn = bExt.cls.has('on') && bExt.attrs['aria-pressed'] === 'true';
    globalThis.__intOn = bInt.cls.has('on') && bInt.attrs['aria-pressed'] === 'true';
    cabEscuchando = false;
    cabSincronizarMicUI();
    globalThis.__extOff = !bExt.cls.has('on') && bExt.attrs['aria-pressed'] === 'false';
    document.getElementById = origGet;
  `);
  assert.equal(js('__extOn'), true);
  assert.equal(js('__intOn'), true);
  assert.equal(js('__extOff'), true);

  // Cancelación de timer pendiente si llega un nuevo anuncio o se cierra/cancela antes de 1 s
  js(`
    const origST = globalThis.setTimeout, origCT = globalThis.clearTimeout;
    let nextId = 10;
    globalThis.__cleared = [];
    globalThis.__delays = [];
    globalThis.setTimeout = (fn, ms) => { globalThis.__delays.push(ms); return ++nextId; };
    globalThis.clearTimeout = id => { globalThis.__cleared.push(id); };
    const id1 = cabProgramarReaccionVoz({ ok: true, intencion: 'saludo_calma', delta_humor: 5, reacciones: [] });
    const id2 = cabProgramarReaccionVoz({ ok: true, intencion: 'turbulencia', delta_humor: -4, reacciones: [] });
    cabCancelarReaccionPendiente();
    globalThis.__id1 = id1; globalThis.__id2 = id2;
    globalThis.setTimeout = origST; globalThis.clearTimeout = origCT;
  `);
  assert.equal(js('__delays.join(",")'), '1000,1000');
  assert.equal(js('__cleared.includes(__id1) && __cleared.includes(__id2)'), true);
  assert.equal(js('cabReaccionTimer'), null);
});

test('colaReacciones FIFO: sin solapamiento, apilado vertical, tope visible y persistencia pausable', () => {
  assert.ok(js('CAB_REAC_TTL_MS >= 6000 && CAB_REAC_MAX >= 3 && CAB_REAC_MAX <= 5'));
  js(`{
    cabLimpiarReacciones();
    const origST = globalThis.setTimeout, origCT = globalThis.clearTimeout;
    let seq = 100;
    globalThis.__timers = [];
    globalThis.__clearedR = [];
    globalThis.setTimeout = (fn, ms) => { const id = ++seq; globalThis.__timers.push({ id, ms, fn }); return id; };
    globalThis.clearTimeout = id => { globalThis.__clearedR.push(id); };

    // 1) Mientras cabina habla, las reacciones quedan en cola FIFO sin pisar el DOM
    cabHablando = true;
    cabEncolarReaccion({ titulo: 'Pasajeros', texto: 'Primera reacción', tono: 'bien' });
    cabEncolarReaccion({ titulo: 'Pasajeros', texto: 'Segunda reacción', tono: 'mal' });
    globalThis.__enColaMientrasHabla = colaReacciones.length;
    globalThis.__visMientrasHabla = cabReacVisibles.length;

    // 2) Al terminar TTS, se procesan en orden FIFO sin solaparse (esperando el turno)
    cabHablando = false;
    cabProcesarColaReacciones();
    globalThis.__vis1 = cabReacVisibles.map(r => r.texto).join('|');
    globalThis.__quedaCola = colaReacciones.length;
    // Ejecutar el timer de turno (CAB_REAC_PASO_MS) para sacar la segunda
    const turno = globalThis.__timers.find(t => t.ms === CAB_REAC_PASO_MS);
    turno.fn();
    globalThis.__vis2 = cabReacVisibles.map(r => r.texto).join('|');
    globalThis.__html = cabHtmlReacciones(cabReacVisibles);

    // 3) TTL de persistencia (>= 6 s) y pausa al abrir modal
    const ttlT = globalThis.__timers.find(t => t.ms === CAB_REAC_TTL_MS);
    globalThis.__tieneTtl = !!ttlT;
    cabPausarReacciones(true);
    globalThis.__pausadoOk = cabReacPausado && globalThis.__clearedR.includes(ttlT.id);
    cabPausarReacciones(false);

    // 4) Tope máximo visible (CAB_REAC_MAX = 4)
    for (let i = 3; i <= 6; i++) {
      colaReacciones.push({ id: 900 + i, titulo: 'Pasajeros', texto: 'R' + i, tono: 'bien' });
      cabProcesarColaReacciones();
    }
    globalThis.__maxVis = cabReacVisibles.length;

    cabLimpiarReacciones();
    globalThis.setTimeout = origST; globalThis.clearTimeout = origCT;
  }`);
  assert.equal(js('__enColaMientrasHabla'), 2);
  assert.equal(js('__visMientrasHabla'), 0);
  assert.equal(js('__vis1'), 'Primera reacción');
  assert.equal(js('__quedaCola'), 1);
  assert.equal(js('__vis2'), 'Primera reacción|Segunda reacción');
  assert.ok(js('__html').indexOf('Primera reacción') < js('__html').indexOf('Segunda reacción'));
  assert.equal(js('__tieneTtl'), true);
  assert.equal(js('__pausadoOk'), true);
  assert.equal(js('__maxVis'), 4);
  assert.equal(js('cabReacVisibles.length'), 0);
});

test('micro-charla entre pasajeros: muestra encabezado asiento -> asiento y respeta tono propio', () => {
  js(`{
    cabLimpiarReacciones();
    const origST = globalThis.setTimeout, origCT = globalThis.clearTimeout;
    let t = null;
    globalThis.setTimeout = (fn, ms) => { if (ms === CAB_REAC_PASO_MS) t = fn; return 1; };
    globalThis.clearTimeout = () => {};
    cabAplicarReaccionVoz({
      ok: true, intencion: 'broma_casual_random', tono: 'bien', delta_humor: 4, micro_charla: true,
      reacciones: [
        { asiento: '14A', tono: 'bien', texto: 'Jaja, buen chiste capitán.', responde_a: null },
        { asiento: '18C', tono: 'mal', texto: 'Me despertó para eso…', responde_a: '14A' },
      ],
    });
    if (t) t();
    globalThis.__mcTitulos = cabReacVisibles.map(r => r.titulo).join('|');
    globalThis.__mcTonos = cabReacVisibles.map(r => r.tono).join('|');
    cabLimpiarReacciones();
    globalThis.setTimeout = origST; globalThis.clearTimeout = origCT;
  }`);
  assert.equal(js('__mcTitulos'), 'Pasajeros · broma_casual_random|18C → 14A');
  assert.equal(js('__mcTonos'), 'bien|mal');
});

test('VAD activo pospone comentarios espontáneos y prioriza anuncio del piloto sobre ambiental', () => {
  js(`{
    cabLimpiarReacciones();
    const origST = globalThis.setTimeout, origCT = globalThis.clearTimeout;
    globalThis.setTimeout = () => 1;
    globalThis.clearTimeout = () => {};
    // Micrófono/VAD abierto: nada se muestra mientras el usuario habla
    cabEscuchando = true;
    cabEncolarReaccion({ titulo: 'Espontáneo', texto: 'Qué linda ciudad', tono: 'bien', prioridad: 0 });
    cabEncolarReaccion({ titulo: 'Piloto', texto: 'Reacción al capitán', tono: 'bien', prioridad: 2 });
    globalThis.__visMientrasMic = cabReacVisibles.length;
    globalThis.__ordenCola = colaReacciones.map(r => r.texto).join('|');
    // Al cerrar el micrófono, drena automáticamente empezando por la mayor prioridad
    cabDetenerMic(false);
    globalThis.__primeroTrasMic = cabReacVisibles[0] && cabReacVisibles[0].texto;
    cabLimpiarReacciones();
    globalThis.setTimeout = origST; globalThis.clearTimeout = origCT;
  }`);
  assert.equal(js('__visMientrasMic'), 0);
  assert.equal(js('__ordenCola'), 'Reacción al capitán|Qué linda ciudad');
  assert.equal(js('__primeroTrasMic'), 'Reacción al capitán');
});

test('Fase 3: ráfaga de 12 mensajes con deduplicación estricta y tope visible de 4', () => {
  js(`{
    cabLimpiarReacciones();
    cabEscuchando = false; cabHablando = false; cabPaxHablando = false;
    const origST = globalThis.setTimeout, origCT = globalThis.clearTimeout;
    const fns = [];
    globalThis.setTimeout = (fn, ms) => { fns.push({ fn, ms }); return fns.length; };
    globalThis.clearTimeout = () => {};
    // Encola 10 mensajes distintos + 2 duplicados exactos (uno por turno_id, otro por asiento+texto)
    for (let i = 1; i <= 10; i++) {
      cabEncolarReaccion({ turno_id: 't_' + i, titulo: 'Asiento ' + i + 'A', texto: 'Mensaje ' + i, asiento: i + 'A', tono: 'bien', prioridad: 1 });
    }
    const dup1 = cabEncolarReaccion({ turno_id: 't_3', titulo: 'Asiento 3A', texto: 'Otro', asiento: '3A', tono: 'bien', prioridad: 1 });
    const dup2 = cabEncolarReaccion({ titulo: 'Asiento 5A', texto: 'Mensaje 5', asiento: '5A', tono: 'bien', prioridad: 1 });
    const dup3 = cabEncolarReaccion({ titulo: 'Asiento 5A', texto: 'Mensaje 5', asiento: '5A', tono: 'bien', prioridad: 1 });
    // Drena todos los turnos programados de paso (900 ms)
    for (let step = 0; step < 30; step++) {
      const next = fns.find(f => !f.done && f.ms === CAB_REAC_PASO_MS);
      if (!next) break;
      next.done = true;
      next.fn();
    }
    globalThis.__dup1 = dup1;
    globalThis.__dup3 = dup3;
    globalThis.__visCount = cabReacVisibles.length;
    globalThis.__visUlt = cabReacVisibles.map(r => r.texto).join('|');
    cabLimpiarReacciones();
    globalThis.setTimeout = origST; globalThis.clearTimeout = origCT;
  }`);
  assert.equal(js('__dup1'), null);
  assert.equal(js('__dup3'), null);
  assert.equal(js('__visCount'), 4);
  assert.ok(js('__visUlt').includes('Mensaje 10'));
});

test('Fase 3: cambio de fase invalida cabCola obsoleta, timer 1 s y ambientales previos', () => {
  js(`{
    cabLimpiarReacciones();
    cabFaseActual = 'puerta';
    cabCola = [
      { id: 1, clave: 'embarque', fase: 'puerta', invalidar_en_cambio_fase: true, t: 100 },
      { id: 2, clave: 'turbulencia', fase: 'puerta', invalidar_en_cambio_fase: false, t: 100 },
    ];
    const origST = globalThis.setTimeout, origCT = globalThis.clearTimeout;
    let pendienteFn = null;
    globalThis.setTimeout = (fn, ms) => { if (ms === 1000) pendienteFn = fn; return 99; };
    globalThis.clearTimeout = () => {};
    cabEscuchando = true;
    cabEncolarReaccion({ titulo: 'Amb', texto: 'En puerta', tono: 'bien', prioridad: 0 });
    cabEncolarReaccion({ titulo: 'Piloto', texto: 'Del capitán', tono: 'bien', prioridad: 2 });
    cabProgramarReaccionVoz({ ok: true, intencion: 'saludo_despedida', reacciones: [{ asiento: '1A', texto: 'Hola' }] }, 1000);
    // Cambia de fase a ascenso: debe purgar embarque de cabCola, ambientales de colaReacciones e invalidar timer 1 s
    cabCambiarFase('ascenso');
    if (pendienteFn) pendienteFn(); // incluso si disparase tarde, cabReacGen lo descarta
    globalThis.__colaRest = cabCola.map(a => a.clave).join(',');
    globalThis.__reacRest = colaReacciones.map(r => r.texto).join(',');
    globalThis.__visTrasCambio = cabReacVisibles.length;
    // cabEncolar también descarta obsoleto=true y fuera de fase
    const filtrados = cabEncolar([], [
      { id: 3, clave: 'seguridad', fase: 'rodaje_salida', invalidar_en_cambio_fase: true, t: 100 },
      { id: 4, clave: 'embarque', fase: 'puerta', obsoleto: true, t: 100 },
      { id: 5, clave: 'cinturones', fase: 'ascenso', invalidar_en_cambio_fase: true, t: 100 },
    ], 105, 'ascenso');
    globalThis.__filtrados = filtrados.map(a => a.clave).join(',');
    cabEscuchando = false;
    cabLimpiarReacciones();
    globalThis.setTimeout = origST; globalThis.clearTimeout = origCT;
  }`);
  assert.equal(js('__colaRest'), 'turbulencia');
  assert.equal(js('__reacRest'), 'Del capitán');
  assert.equal(js('__visTrasCambio'), 0);
  assert.equal(js('__filtrados'), 'cinturones');
});

test('Fase 4: TTS multi-pasajero diferenciado, selector de intensidad, cue limitado y panic mute', () => {
  js(`{
    const pNervF = cabPerfilVozPasajero('12A', 'nervioso', 'F');
    const pDurmM = cabPerfilVozPasajero('14C', 'durmiente', 'M');
    const pAsiento2 = cabPerfilVozPasajero('22F', 'nervioso', 'F');
    globalThis.__distintos = (pNervF.pitch > pDurmM.pitch) && (pNervF.rate > pDurmM.rate) && (pNervF.pitch !== pAsiento2.pitch);

    // Selector de intensidad + panic mute en HTML
    cabIntensidad = 'dramatico';
    cabMute = false;
    const htmlVoz = cabHtmlVoz(true, false, '', 'local', 'es');
    // 2026-12-21: la intensidad ya no se elige (queda la guardada o realista); el panic mute sigue
    globalThis.__tieneControles = !htmlVoz.includes('data-cab-int=') && htmlVoz.includes('id="cab-mute-btn"');

    // Cue en modo suave no suena (gain 0); en modo realista suena con compresor limitador; mute lo bloquea
    let oscStart = 0, compCreado = 0;
    cabAudio = {
      currentTime: 0,
      destination: {},
      createDynamicsCompressor: () => { compCreado++; return { threshold: {}, knee: {}, ratio: {}, attack: {}, release: {}, connect: () => {} }; },
      createOscillator: () => ({ type: '', frequency: { setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} }, connect: () => {}, start: () => { oscStart++; }, stop: () => {} }),
      createGain: () => ({ gain: { setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} }, connect: () => {} }),
    };
    cabEscuchando = false;
    cabIntensidad = 'suave';
    globalThis.__cueSuave = cabSonarCue('panico');
    cabIntensidad = 'realista';
    globalThis.__cueRealista = cabSonarCue('panico');
    // Con VAD/mic abierto no debe sonar cue
    cabEscuchando = true;
    globalThis.__cueConVad = cabSonarCue('panico');
    cabEscuchando = false;
    // Panic mute silencia todo
    cabPanicMute(true);
    globalThis.__cueMute = cabSonarCue('panico');
    cabPanicMute(false);
    globalThis.__compCreado = compCreado;
    globalThis.__oscStart = oscStart;
    cabAudio = null;
  }`);
  assert.equal(js('__distintos'), true);
  assert.equal(js('__tieneControles'), true);
  assert.equal(js('__cueSuave'), false);
  assert.equal(js('__cueRealista'), true);
  assert.equal(js('__cueConVad'), false);
  assert.equal(js('__cueMute'), false);
  assert.equal(js('__compCreado'), 1);
  assert.equal(js('__oscStart'), 1);
});

test('un solo turno de pasajero genera exactamente 1 notificación (sin doble aviso ni duplicado en polling)', () => {
  js(`{
    cabLimpiarReacciones();
    cabEscuchando = false; cabHablando = false; cabPaxHablando = false;
    const origAviso = aeroAviso, origST = globalThis.setTimeout, origCT = globalThis.clearTimeout;
    const avisos = [];
    aeroAviso = (t, x) => avisos.push([t, x]);
    globalThis.setTimeout = () => 1;
    globalThis.clearTimeout = () => {};
    // 1) Llega respuesta directa de /api/anuncio_voz (con id=55 y prefijo de asiento)
    cabAplicarReaccionVoz({
      ok: true, intencion: 'broma_casual_random', delta_humor: 2,
      reacciones: [{ id: 55, asiento: '8C', texto: 'Azul cielo, capitán.' }],
    });
    // 2) En el polling siguiente de paxPedir llega el MISMO comentario (mismo id y/o mismo asiento+texto entre comillas)
    const dupPorId = cabEncolarReaccion({ turno_id: 'com_55', titulo: 'Ana · 8C', texto: '«Azul cielo, capitán.»', asiento: '8C', tono: 'bien', prioridad: 2 });
    const dupSinId = cabEncolarReaccion({ titulo: 'Ana · 8C', texto: '«Azul cielo, capitán.»', asiento: '8C', tono: 'bien', prioridad: 1 });
    globalThis.__unaSolaVis = cabReacVisibles.length;
    globalThis.__unaSolaCola = colaReacciones.length;
    globalThis.__avisosDup = avisos.length;
    globalThis.__dupPorId = dupPorId;
    globalThis.__dupSinId = dupSinId;
    cabLimpiarReacciones();
    aeroAviso = origAviso; globalThis.setTimeout = origST; globalThis.clearTimeout = origCT;
  }`);
  assert.equal(js('__unaSolaVis'), 1);
  assert.equal(js('__unaSolaCola'), 0);
  assert.equal(js('__avisosDup'), 0);
  assert.equal(js('__dupPorId'), null);
  assert.equal(js('__dupSinId'), null);
});

test('Fase 4: feedback compacto de brief (✅/⚠️) y envío de tipo_brief sin bloquear #aero-reacciones', () => {
  const html = js(`cabHtmlBriefFeedback({
    tipo_brief: 'salida', puntaje_brief: 75, destino_contradicho: false,
    checklist_brief: [{ item: 'saludo', ok: true }, { item: 'destino', ok: true }, { item: 'clima', ok: false }],
  })`);
  assert.ok(html.includes('Brief salida: 75/100'));
  assert.ok(html.includes('✅ saludo') && html.includes('⚠️ clima'));
  const voz = js(`cabHtmlVoz(true, false, '', 'ia', 'es')`);
  assert.ok(!voz.includes('data-cab-brief='));   // el tipo de brief sale de la fase (cabBriefAuto)
});

test('Fase 6: modo nocturno reduce volumen TTS de pasajeros (0.65x) y lo restaura al salir', () => {
  js(`{
    cabIntensidad = 'realista';
    cabModoNocturno = false;
    globalThis.__vDia = cabPerfilVozPasajero('10A', 'frecuente', 'M').volume;
    cabModoNocturno = true;
    globalThis.__vNoche = cabPerfilVozPasajero('10A', 'frecuente', 'M').volume;
    cabModoNocturno = false;
    globalThis.__vRestaurado = cabPerfilVozPasajero('10A', 'frecuente', 'M').volume;
  }`);
  assert.ok(js('__vNoche') < js('__vDia'));
  assert.equal(js('__vNoche'), Number((js('__vDia') * 0.65).toFixed(3)));
  assert.equal(js('__vRestaurado'), js('__vDia'));
});

test('Caos Vectores 1 y 6: fetch fuera de orden descartado, mic en micro-charla y tormenta de 20 msgs', async () => {
  js(`{
    cabLimpiarReacciones();
    cabFaseActual = 'crucero';
    const origFetch = globalThis.fetch, origST = globalThis.setTimeout, origCT = globalThis.clearTimeout;
    const resolvers = [];
    globalThis.fetch = () => new Promise(res => resolvers.push(res));
    globalThis.setTimeout = () => 77;
    globalThis.clearTimeout = () => {};
    // Dispara fetch #1 (viejo, fase 'puerta') y fetch #2 (nuevo, fase 'descenso')
    cabPedir();
    cabPedir();
    // Llega primero fetch #2 (más reciente) y después fetch #1 (viejo fuera de orden)
    resolvers[1]({ json: () => Promise.resolve({ fase: 'descenso', ultimo_id: 5, anuncios: [] }) });
    globalThis.__p1 = resolvers[0];
    globalThis.__origFetch = origFetch;
    globalThis.__origST = origST;
    globalThis.__origCT = origCT;
  }`);
  await new Promise(r => setImmediate(r));
  js(`__p1({ json: () => Promise.resolve({ fase: 'puerta', ultimo_id: 1, anuncios: [] }) });`);
  await new Promise(r => setImmediate(r));
  assert.equal(js('cabFaseActual'), 'descenso');

  // Vector 6: tormenta de 20 mensajes en 1 s + apertura de mic a mitad de micro-charla
  js(`{
    cabLimpiarReacciones();
    cabEscuchando = false; cabHablando = false; cabPaxHablando = false;
    for (let i = 1; i <= 20; i++) {
      cabEncolarReaccion({ turno_id: 'tormenta_' + i, titulo: 'Asiento ' + i + 'A', texto: 'Msg ' + i, asiento: i + 'A', tono: 'bien', prioridad: 1 });
    }
    globalThis.__colaTope = colaReacciones.length;
    globalThis.__visTope = cabReacVisibles.length;
    // Abrir mic a mitad de micro-charla limpia cabReacTurnoTimer
    cabReacTurnoTimer = 77;
    cabEscuchando = false;
    window.isSecureContext = false; // evita getUserMedia real, pero ya limpió timer antes
    cabIniciarMic(null, () => {});
    globalThis.__timerTrasMic = cabReacTurnoTimer;
    window.isSecureContext = true;
    cabLimpiarReacciones();
    globalThis.fetch = globalThis.__origFetch;
    globalThis.setTimeout = globalThis.__origST;
    globalThis.clearTimeout = globalThis.__origCT;
  }`);
  assert.ok(js('__colaTope') <= 12);
  assert.ok(js('__visTope') <= 4);
  assert.equal(js('__timerTrasMic'), null);
});

test('Caos Ronda 2: error HTTP 500/abort en cabPedir no traba cabPedirAplicado y cabPanicMute persiste', async () => {
  js(`{
    cabFaseActual = 'crucero';
    const origFetch = globalThis.fetch;
    let n = 0;
    globalThis.fetch = () => {
      n++;
      if (n === 1) return Promise.reject(new Error('AbortError'));
      return Promise.resolve({ json: () => Promise.resolve({ fase: 'aproximacion', ultimo_id: 9, anuncios: [] }) });
    };
    globalThis.__origF2 = origFetch;
    cabPanicMute(true);
    cabPedir(); // falla (AbortError) -> no debe trabar el contador
    cabPedir(); // siguiente fetch sí debe aplicarse
  }`);
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  assert.equal(js('cabFaseActual'), 'aproximacion');
  assert.equal(js('cabMute'), true);
  js(`cabPanicMute(false); globalThis.fetch = globalThis.__origF2;`);
});

test('Caos Ronda 3: cabPanicMute bloquea también cabSiguiente() aunque lleguen anuncios nuevos', () => {
  js(`{
    cabPanicMute(true);
    cabDesbloqueado = true;
    cabHablando = false;
    cabCola = [{ id: 99, clave: 'crucero', texto: 'No debe sonar en mute', quien: 'capitan', campana: 1, voz: 'es-MX' }];
    cabSiguiente();
    globalThis.__habloEnMute = cabHablando;
    globalThis.__colaQuedo = cabCola.length;
    cabCola = [];
    cabPanicMute(false);
  }`);
  assert.equal(js('__habloEnMute'), false);
  assert.equal(js('__colaQuedo'), 1);
});

test('Fase 1: cabAplicarReaccionVoz respeta target_pasajero y cabEnviarVoz no muta ante error de red', async () => {
  js(`{
    cabLimpiarReacciones();
    cabAplicarReaccionVoz({
      ok: true,
      intencion: 'broma_casual_random',
      tono: 'bien',
      delta_humor: 2,
      target_pasajero: { estado: 'exacto', asiento: '3A', nombre: 'Óscar Gómez' },
      reacciones: [{ id: 801, asiento: '3A', nombre: 'Óscar Gómez', texto: 'Tranquilo, capitán.', tono: 'bien', perfil: 'esceptico' }],
    });
  }`);
  assert.equal(js('cabReacVisibles.length'), 1);
  assert.ok(js('cabReacVisibles[0].titulo').includes('Óscar Gómez') && js('cabReacVisibles[0].titulo').includes('3A'));

  // Error de red/API en cabEnviarVoz -> no muta cabUltimoBrief ni encola reacciones nuevas
  js(`{
    globalThis.__briefAntes = cabUltimoBrief = { tipo_brief: 'salida', puntaje_brief: 80, checklist_brief: [] };
    globalThis.__visAntes = cabReacVisibles.length;
    globalThis.__origFetchF1 = globalThis.fetch;
    globalThis.fetch = () => Promise.reject(new Error('NetworkError'));
  }`);
  const r = await app.ctx.cabEnviarVoz('Hola cabina', 'ia');
  assert.equal(r, null);
  assert.equal(js('cabUltimoBrief.puntaje_brief'), 80);
  assert.equal(js('cabReacVisibles.length'), js('__visAntes'));
  js(`globalThis.fetch = globalThis.__origFetchF1; cabLimpiarReacciones();`);
});

test('Fase 2: selector de tono en UI, envío en cabEnviarVoz y no-mutación ante error de red', async () => {
  const html = js('cabHtmlVoz(true, false, "", "ia", "es")');
  assert.ok(!html.includes('data-cab-tono='));   // 2026-12-21: sin selector; el tono sigue viajando en cabEnviarVoz

  // Cambio exitoso actualiza cabTonoHumor
  js(`{
    globalThis.__origFetchF2 = globalThis.fetch;
    globalThis.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({ ok: true, tono_humor: 'crudo_controlado' }) });
  }`);
  const okRes = await app.ctx.cabCambiarTono('crudo_controlado');
  assert.equal(okRes.ok, true);
  assert.equal(js('cabTonoHumor'), 'crudo_controlado');

  // Error de red NO muta cabTonoHumor
  js(`globalThis.fetch = () => Promise.reject(new Error('Offline'));`);
  const errRes = await app.ctx.cabCambiarTono('familiar');
  assert.equal(errRes.ok, false);
  assert.equal(js('cabTonoHumor'), 'crudo_controlado');

  // Restaurar estado limpio
  js(`globalThis.fetch = globalThis.__origFetchF2; cabTonoHumor = 'broma_cabina';`);
});

test('Fase 6 E2E: crucero relax sincroniza cabModoRelax, no desborda colaReacciones y no muta en error HTTP', async () => {
  js(`{
    cabLimpiarReacciones();
    cabModoRelax = false;
    cabFaseActual = 'crucero';
    globalThis.__origFetchF6 = globalThis.fetch;
    globalThis.fetch = () => Promise.resolve({
      ok: true,
      json: () => Promise.resolve({
        fase: 'crucero', ultimo_id: 50, anuncios: [],
        pasajeros: { modo_relax_crucero: true, modo_nocturno_silencio: true, humor: 80, comentarios: [] },
      }),
    });
    cabPedir();
  }`);
  await new Promise(r => setImmediate(r));
  assert.equal(js('cabModoRelax'), true);
  assert.equal(js('cabModoNocturno'), true);

  // Ráfaga de 10 hitos/reacciones en modo relax -> nunca desborda CAB_REAC_MAX (4)
  js(`{
    for (let i = 0; i < 10; i++) {
      cabEncolarReaccion({ turno_id: 'hito_' + i, titulo: 'Hito ' + i, texto: 'Avance ' + i + '.', tono: 'bien', prioridad: 1 });
    }
  }`);
  assert.ok(js('cabReacVisibles.length') <= js('CAB_REAC_MAX'));

  // Error HTTP 503 en cabPedir NO muta cabModoRelax ni cabFaseActual
  js(`{
    globalThis.fetch = () => Promise.resolve({ ok: false, status: 503, json: () => Promise.resolve({ ok: false }) });
    cabPedir();
  }`);
  await new Promise(r => setImmediate(r));
  assert.equal(js('cabModoRelax'), true);
  assert.equal(js('cabFaseActual'), 'crucero');
  js(`globalThis.fetch = globalThis.__origFetchF6; cabLimpiarReacciones(); cabModoRelax = false; cabModoNocturno = false;`);
});

test('Fase 9: cabNormalizarTts limpia puntuación/símbolos y cabEncolar evita repetición consecutiva', () => {
  assert.equal(js('cabNormalizarTts("  Hola  ()  *cabina*  ,  todo bien  ")'), 'Hola cabina, todo bien.');
  assert.equal(js('cabNormalizarTts("«Listos para despegar»")'), 'Listos para despegar.');
  assert.equal(js('cabNormalizarTts("   ")'), '');

  // Anti-repetición consecutiva en cabEncolar
  const cola = js('cabEncolar([{ id: 1, texto: "Crucero estable.", t: 100 }], [{ id: 2, texto: "Crucero estable", t: 101 }, { id: 3, texto: "Descenso iniciado.", t: 102 }], 105, "crucero")');
  assert.equal(cola.length, 2);
  assert.equal(cola[0].id, 1);
  assert.equal(cola[1].id, 3);
});

test('Paso 3: botón de desembarque manual, normalización TTS y no-mutación ante fallo HTTP/red', async () => {
  const html = js('cabHtmlVoz(true, false, "", "local", "es")');
  // En Paso 6, el botón de desembarque manual fue reubicado a la pestaña Pasajeros
  assert.ok(!html.includes('data-cab-desembarcar="1"'));

  js(`{
    globalThis.__origFetchP3 = globalThis.fetch;
    cabUltimoComandoVoz = null;
  }`);

  // 1. Fallo HTTP 400 (en el aire) NO muta cabUltimoComandoVoz
  js(`globalThis.fetch = () => Promise.resolve({
    ok: false, status: 400,
    json: () => Promise.resolve({ ok: false, motivo_rechazo: 'condicion_insegura_desembarque', respuesta_tts: 'No es posible desembarcar en vuelo' }),
  });`);
  const rBlq = await app.ctx.cabForzarDesembarque();
  assert.equal(rBlq.ok, false);
  assert.equal(js('cabUltimoComandoVoz'), null);

  // 2. Error de red NO muta cabUltimoComandoVoz
  js(`globalThis.fetch = () => Promise.reject(new Error('NetworkDown'));`);
  const rNet = await app.ctx.cabForzarDesembarque();
  assert.equal(rNet, null);
  assert.equal(js('cabUltimoComandoVoz'), null);

  // 3. Éxito en tierra actualiza cabUltimoComandoVoz con TTS normalizado
  js(`globalThis.fetch = () => Promise.resolve({
    ok: true, status: 200,
    json: () => Promise.resolve({ ok: true, motivo_desembarque: 'manual_respaldo', respuesta_tts: '  Recibido, puertas liberadas  ' }),
  });`);
  const rOk = await app.ctx.cabForzarDesembarque();
  assert.equal(rOk.ok, true);
  assert.equal(js('cabUltimoComandoVoz && cabUltimoComandoVoz.respuesta_tts'), 'Recibido, puertas liberadas.');

  // 4. Comando por voz bloqueado vía cabEnviarVoz no pisa cabUltimoComandoVoz
  js(`globalThis.fetch = () => Promise.resolve({
    ok: true, status: 200,
    json: () => Promise.resolve({
      ok: true, es_comando_voz: true,
      comando: { intencion: 'DESEMBARCAR', aceptado: false, motivo_rechazo: 'condicion_insegura_desembarque', respuesta_tts: 'Estamos en el aire' },
    }),
  });`);
  const rCmd = await app.ctx.cabEnviarVoz('ya pueden desembarcar', 'local', null);
  assert.equal(rCmd.comando.aceptado, false);
  assert.equal(rCmd.comando.respuesta_tts, 'Estamos en el aire.');
  assert.equal(js('cabUltimoComandoVoz && cabUltimoComandoVoz.aceptado'), true);

  js(`globalThis.fetch = globalThis.__origFetchP3; cabUltimoComandoVoz = null;`);
});

test('Paso 4: cabHtmlTurnaround renderiza etapas, contadores, combustible, fin de jornada y no muta en error HTTP/red', async () => {
  const tr = {
    etapa: 'carga_y_pesos',
    etapas: ['llegada_cerrada', 'desembarque', 'carga_y_pesos', 'embarque', 'listo_despacho'],
    pasajeros: { pasajeros_desembarcan: 90, pasajeros_conexion: 20, pasajeros_embarcan_nuevos: 85, total_manifiesto_siguiente: 105 },
    combustible: { combustible_actual_kg: 3000, combustible_objetivo_kg: 4500, delta_combustible_kg: 1500, peso_estimado_kg: 57500, estimado: true },
    listas_verificacion: { puertas_ok: true, combustible_ok: false, manifiesto_ok: true, meteorologia_ok: true },
    fin_jornada: false,
    perfil_vuelo: 'carrera',
  };
  app.ctx.__tr4 = tr;
  const h = js('cabHtmlTurnaround(__tr4)');
  assert.ok(h.includes('Turnaround y despacho') && h.includes('data-etapa="carga_y_pesos"'));
  assert.ok(h.includes('<small>Bajan</small><b>90</b>') && h.includes('<small>Siguen</small><b>20</b>') && h.includes('<small>Suben</small><b>85</b>') && h.includes('<small>A bordo al salir</small><b>105</b>'));
  assert.ok(h.includes('id="cab-tr-fuel"') && h.includes('+1500 kg') && h.includes('por cargar') && h.includes('estimado'));
  assert.ok(h.includes('class="aero-sec cab-turnaround"') && h.includes('Etapa 3 de 5') && h.includes('class="cab-tr-paso ok"'));
  app.ctx.__trMenos = Object.assign({}, tr, { combustible: { combustible_objetivo_kg: 5842, delta_combustible_kg: -12398, peso_estimado_kg: 61942 } });
  assert.ok(js('cabHtmlTurnaround(__trMenos)').includes('−12.398 kg') && js('cabHtmlTurnaround(__trMenos)').includes('de más a bordo'));
  assert.ok(h.includes('data-cab-tr-avanzar="embarque"') && h.includes('data-cab-tr-despachar="1" disabled'));

  // Fin de jornada -> muestra Cerrar turno e Iniciar nuevo día
  app.ctx.__trFin = Object.assign({}, tr, {
    fin_jornada: true,
    resumen_jornada: { horas_servicio_estimadas: 9.2, nivel_fatiga_final: 0.78 },
  });
  const hFin = js('cabHtmlTurnaround(__trFin)');
  assert.ok(hFin.includes('Fin de jornada alcanzado') && hFin.includes('Cerrar turno') && hFin.includes('Iniciar nuevo día'));

  // No-mutación ante fallo HTTP 400 o error de red
  js(`{ globalThis.__origFetchP4 = globalThis.fetch; cabTurnaroundEstado = __tr4; }`);
  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 400, json: () => Promise.resolve({ ok: false, motivo: 'Transición inválida' }) });`);
  const rBad = await app.ctx.cabAvanzarTurnaround('listo_despacho', {});
  assert.equal(rBad.ok, false);
  assert.equal(js('cabTurnaroundEstado.etapa'), 'carga_y_pesos');

  js(`globalThis.fetch = () => Promise.reject(new Error('Offline'));`);
  const rNet = await app.ctx.cabDespacharTurnaround();
  assert.equal(rNet, null);
  assert.equal(js('cabTurnaroundEstado.etapa'), 'carga_y_pesos');

  js(`globalThis.fetch = globalThis.__origFetchP4; cabTurnaroundEstado = null;`);
});

test('Paso 6: Anuncios reorganizado (<details>, sin desembarque/turnaround) y turnaround en vivo con debounce y reintento', async () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const htmlIdx = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
  // 2026-12-21: los anuncios salen solos; se fueron los botones manuales (lo pidió el usuario)
  assert.ok(htmlIdx.includes('id="cab-voz"') && !htmlIdx.includes('Probar anuncios manuales'));

  // En cabHtmlVoz: Hablar + Silenciar arriba, Ajustes de voz/IA colapsado en <details>, sin desembarque ni turnaround
  const hVoz = js('cabHtmlVoz(true, false, "", "local", "es")');
  assert.ok(!hVoz.includes('id="cab-mic-btn"') && hVoz.includes('id="cab-mute-btn"') && !hVoz.includes('Ajustes de voz/IA'));
  assert.ok(!hVoz.includes('data-cab-desembarcar="1"'), 'Desembarcar ahora no debe duplicarse en Anuncios');
  assert.ok(!hVoz.includes('cab-turnaround'), 'Turnaround no debe duplicarse en Anuncios');

  // Turnaround en vivo: cabCambiarFase('llegada') dispara cabPedirTurnaround() con debounce y maneja error sin borrar estado
  js(`{
    globalThis.__origFetchP6Cab = globalThis.fetch;
    globalThis.__trCallsP6 = 0;
    cabTrUltimoFetchMs = 0;
    cabTrEnVuelo = false;
    cabTrError = null;
    cabTurnaroundEstado = null;
    cabFaseActual = 'aproximacion';
    globalThis.fetch = (url) => {
      if (String(url).includes('/api/cabina/turnaround')) {
        globalThis.__trCallsP6 += 1;
        return Promise.resolve({
          ok: true, status: 200,
          json: () => Promise.resolve({ ok: true, turnaround: { etapa: 'desembarque', etapas: ['llegada_cerrada', 'desembarque', 'listo_despacho'], fin_jornada: false } }),
        });
      }
      return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve({ ok: true }) });
    };
  }`);
  js(`cabCambiarFase('llegada');`);
  await new Promise(r => setTimeout(r, 15));
  assert.equal(js('__trCallsP6'), 1);
  assert.equal(js('cabTurnaroundEstado && cabTurnaroundEstado.etapa'), 'desembarque');

  // Debounce (< 2500 ms) evita doble fetch sin forzar
  await app.ctx.cabPedirTurnaround();
  assert.equal(js('__trCallsP6'), 1);

  // Error HTTP con forzar: true marca cabTrError pero conserva cabTurnaroundEstado previo
  js(`globalThis.fetch = () => Promise.resolve({ ok: false, status: 503, json: () => Promise.resolve({ ok: false }) });`);
  const rFail = await app.ctx.cabPedirTurnaround({ forzar: true });
  assert.equal(rFail, null);
  assert.equal(js('cabTurnaroundEstado && cabTurnaroundEstado.etapa'), 'desembarque');
  assert.ok(js('cabTrError') && js('cabTrError').includes('No se pudo consultar'));

  js(`{
    globalThis.fetch = globalThis.__origFetchP6Cab;
    cabTurnaroundEstado = null;
    cabTrError = null;
    cabTrUltimoFetchMs = 0;
    cabTrEnVuelo = false;
    cabFaseActual = '';
  }`);
});

test('Corrección #8: cabina.js no conserva listeners muertos de escala ni desembarque en #cab-voz', () => {
  const fs = require('node:fs');
  const path = require('node:path');
  const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'cabina.js'), 'utf8');
  const idxVoz = src.indexOf("const vozBox = document.getElementById('cab-voz')");
  assert.ok(idxVoz > 0);
  const bloqueVoz = src.slice(idxVoz);
  assert.ok(!bloqueVoz.includes('[data-cab-tr-avanzar]'));
  assert.ok(!bloqueVoz.includes('[data-cab-tr-despachar]'));
  assert.ok(!bloqueVoz.includes('[data-cab-tr-cerrar]'));
  assert.ok(!bloqueVoz.includes('[data-cab-tr-nuevo-dia]'));
  assert.ok(!bloqueVoz.includes('[data-cab-desembarcar]'));
});

test('Corrección #7: cabTurnaroundClave usa turnaround.clave para ocultar fin de jornada y reaparecer en clave nueva', async () => {
  const { cargarApp } = require('./entorno');
  const iso = cargarApp({ relojControlado: true });
  assert.equal(iso.js('cabTurnaroundClave({ clave: "v1:2:listo_despacho", etapa: "listo_despacho", fin_jornada: true })'), 'v1:2:listo_despacho');

  // Si el usuario cerró esa clave de fin de jornada, un fetch con la misma clave la mantiene oculta
  iso.js(`cabTurnaroundOcultoClave = 'v1:2:fin'; cabTurnaroundEstado = null;`);
  iso.setFetch(() => Promise.resolve({
    ok: true, status: 200,
    json: () => Promise.resolve({ ok: true, turnaround: { clave: 'v1:2:fin', etapa: 'listo_despacho', fin_jornada: true } }),
  }));
  await iso.ctx.cabPedirTurnaround({ forzar: true });
  assert.equal(iso.js('cabTurnaroundEstado'), null);

  // Con una clave distinta (nuevo viaje/tramo), vuelve a mostrarse
  iso.setFetch(() => Promise.resolve({
    ok: true, status: 200,
    json: () => Promise.resolve({ ok: true, turnaround: { clave: 'v2:0:desembarque', etapa: 'desembarque', fin_jornada: false } }),
  }));
  await iso.ctx.cabPedirTurnaround({ forzar: true });
  assert.equal(iso.js('cabTurnaroundEstado && cabTurnaroundEstado.clave'), 'v2:0:desembarque');

  // Avanzar/despachar escala en vuelo (HTTP 400) no muta cabTurnaroundEstado
  iso.setFetch(() => Promise.resolve({ ok: false, status: 400, json: () => Promise.resolve({ ok: false, motivo: 'Aterriza antes de avanzar la escala.' }) }));
  const rAv = await iso.ctx.cabAvanzarTurnaround('embarque', {});
  assert.equal(rAv.ok, false);
  assert.equal(iso.js('cabTurnaroundEstado.etapa'), 'desembarque');
});
