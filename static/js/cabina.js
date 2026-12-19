// ---- Anuncios de cabina (Etapa B del plan de cabina) ----
// El servidor (server/cabina.py) detecta las fases del vuelo y arma los anuncios; acá se
// piden a /api/cabina y se dicen con la voz del navegador, con campanita antes.
//
// iPad (Safari): el sonido y la voz solo arrancan después de un toque del usuario. Por eso
// el interruptor de la pestaña Anuncios del modo aerolínea (botón de la esquina) los
// desbloquea al tocarlo, y si quedó prendido
// de antes, se desbloquean con el primer toque en cualquier parte de la pantalla.
// Voces probadas en la Fase 0: Paulina (es-MX) y Mónica (es-ES).
//
// Va después de despacho.js (usa su aeroAviso: el subtítulo va al globito de la esquina,
// no al mapa). cabTexto/cabVoz/cabCola son
// puras para probarlas en Node (tests_js/cabina.test.js).

let cabPrendido = (() => { try { return localStorage.getItem('cabina.anuncios') === '1'; } catch (e) { return false; } })();
let cabDesbloqueado = false;
let cabUltimoId = null;       // null = todavía no se sabe desde dónde (no repetir viejos)
let cabCola = [];             // anuncios por decir
let cabHablando = false;
let cabAudio = null;          // AudioContext para la campanita
let cabTimer = null;
let cabFuente = null;          // audio propio sonando (para cortarlo)

const CAB_MAX_EDAD = 120;     // s: un anuncio más viejo ya no tiene sentido (p. ej. a 4x)
const CAB_MAX_COLA = 2;       // a sim rate alto se juntan: solo quedan los últimos

// Qué se muestra en el subtítulo
function cabTexto(a) {
  return (a.quien === 'capitan' ? 'Capitán' : 'Tripulación') + ' · ' + a.texto;
}

// La mejor voz para "es-MX" / "es-ES" / "en-US" entre las que tiene el aparato
function cabVoz(voces, lang) {
  if (!voces || !voces.length) return null;
  const pref = { 'es-MX': /paulina/i, 'es-ES': /m[oó]nica/i, 'en-US': /samantha/i, 'en-GB': /daniel/i }[lang];
  const norm = v => (v.lang || '').replace('_', '-');
  return (pref && voces.find(v => norm(v) === lang && pref.test(v.name)))
    || voces.find(v => norm(v) === lang)
    || voces.find(v => norm(v).slice(0, 2) === lang.slice(0, 2))
    || null;
}

// Normaliza texto para TTS y lectura limpia en iPad: sin dobles espacios, paréntesis vacíos
// ni símbolos sueltos, y con puntuación final limpia para pausas naturales.
function cabNormalizarTts(texto) {
  let s = String(texto == null ? '' : texto)
    .replace(/[«»*_#|]/g, ' ')
    .replace(/\(\s*\)/g, '')
    .replace(/\s+([.,!?;:])/g, '$1')
    .replace(/\s{2,}/g, ' ')
    .trim();
  if (!s) return '';
  if (!/[.!?…]$/.test(s)) s += '.';
  return s;
}

// Agrega los nuevos a la cola: descarta obsoletos, vencidos por ttl_ms/CAB_MAX_EDAD, fuera de fase
// y duplicados consecutivos con el mismo texto normalizado.
function cabEncolar(cola, nuevos, ahora, faseActual) {
  let ultTxt = cola.length ? cabNormalizarTts(cola[cola.length - 1].texto) : '';
  const frescos = [];
  (nuevos || []).forEach(a => {
    if (!a || a.obsoleto) return;
    if (a.invalidar_en_cambio_fase && faseActual && a.fase && a.fase !== faseActual) return;
    if (ahora != null && a.t != null) {
      const maxS = a.ttl_ms ? (a.ttl_ms / 1000) : CAB_MAX_EDAD;
      if (ahora - a.t > maxS) return;
    }
    const norm = cabNormalizarTts(a.texto);
    if (norm && norm === ultTxt) return;
    ultTxt = norm;
    frescos.push(a);
  });
  return cola.concat(frescos).slice(-CAB_MAX_COLA);
}

// ---- Sonido ----
// Sonidos de cabina alrededor de cada locución, limpios (sin el filtro de radio): la
// campanita antes (1 = ding, 2 = ding-dong, según el anuncio) y un clic de micrófono al
// final. Ajustes en CAB_RADIO (sonidosAmbiente, volChime, volClick, archivos). Si hay un
// archivo, suena ese; si no existe o no carga, se genera con Web Audio.
const cabSonidos = {};   // url -> AudioBuffer | false (falló: no se vuelve a pedir)
function cabCargarSonido(url) {
  if (!url || !cabAudio) return Promise.resolve(null);
  if (url in cabSonidos) return Promise.resolve(cabSonidos[url] || null);
  return fetch(url).then(r => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
    .then(b => new Promise((ok, mal) => cabAudio.decodeAudioData(b, ok, mal)))
    .then(buf => (cabSonidos[url] = buf))
    .catch(() => { cabSonidos[url] = false; return null; });
}
// Suena un buffer a cierto volumen; devuelve cuánto dura (ms)
function cabSonarBuffer(buf, vol) {
  const src = cabAudio.createBufferSource(), g = cabAudio.createGain();
  src.buffer = buf; g.gain.value = vol;
  src.connect(g); g.connect(cabAudio.destination);
  src.start();
  return buf.duration * 1000;
}
function cabChimeSintetico(n, vol) {
  const t0 = cabAudio.currentTime + 0.05;
  // Ding (agudo) y, si son dos, dong (más grave): como las campanitas de cabina
  const notas = n >= 2 ? [[1046.5, 0], [784, 0.62]] : [[880, 0]];
  notas.forEach(([f, d]) => {
    const o = cabAudio.createOscillator(), g = cabAudio.createGain();
    o.type = 'sine'; o.frequency.value = f;
    g.gain.setValueAtTime(0.0001, t0 + d);
    g.gain.exponentialRampToValueAtTime(Math.max(0.0002, vol), t0 + d + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, t0 + d + 1.4);
    o.connect(g); g.connect(cabAudio.destination);
    o.start(t0 + d); o.stop(t0 + d + 1.5);
  });
  return n >= 2 ? 1900 : 1300;
}
function cabClickSintetico(vol) {
  // Clic + cola de squelch: 60 ms de ruido agudo que se apaga rápido
  const t0 = cabAudio.currentTime + 0.02, dur = 0.06;
  const buf = cabAudio.createBuffer(1, Math.ceil(cabAudio.sampleRate * dur), cabAudio.sampleRate);
  const d = buf.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * Math.exp(-i / (d.length / 6));
  const src = cabAudio.createBufferSource(), hp = cabAudio.createBiquadFilter(), g = cabAudio.createGain();
  src.buffer = buf; hp.type = 'highpass'; hp.frequency.value = 1500; g.gain.value = vol;
  src.connect(hp); hp.connect(g); g.connect(cabAudio.destination);
  src.start(t0);
  return 120;
}
function cabCampana(n, luego) {
  if (!n || !cabAudio || !CAB_RADIO.sonidosAmbiente || (cabModoNocturno && n === 1)) { luego(); return; }
  let hecho = false;
  const seguir = ms => setTimeout(() => { if (!hecho) { hecho = true; luego(); } }, ms);
  cabCargarSonido(n >= 2 ? CAB_RADIO.archivoChime2 : CAB_RADIO.archivoChime1).then(buf => {
    try {
      seguir((buf ? cabSonarBuffer(buf, CAB_RADIO.volChime) : cabChimeSintetico(n, CAB_RADIO.volChime)) + 250);
    } catch (e) { seguir(0); }
  });
}
// Clic de micrófono al soltar el botón, después de cortar el ruido de radio
function cabClick(luego) {
  if (!cabAudio || !CAB_RADIO.sonidosAmbiente || !CAB_RADIO.volClick) { luego(); return; }
  cabCargarSonido(CAB_RADIO.archivoClick).then(buf => {
    let ms = 0;
    try { ms = buf ? cabSonarBuffer(buf, CAB_RADIO.volClick) : cabClickSintetico(CAB_RADIO.volClick); } catch (e) {}
    setTimeout(luego, ms);
  });
}

function cabDecir(texto, lang, quien, fin) {
  const ss = window.speechSynthesis;
  const limpio = cabNormalizarTts(texto);
  if (!ss || typeof SpeechSynthesisUtterance === 'undefined' || !limpio) { fin(); return; }
  const u = new SpeechSynthesisUtterance(limpio);
  u.lang = lang;
  const v = cabVoz(ss.getVoices(), lang);
  if (v) u.voice = v;
  u.rate = 0.97;
  u.pitch = quien === 'capitan' ? 0.9 : 1.08;
  let listo = false;
  const terminar = () => { if (!listo) { listo = true; fin(); } };
  u.onend = terminar; u.onerror = terminar;
  // Safari a veces no avisa el final: por las dudas, según el largo del texto
  setTimeout(terminar, 4000 + limpio.length * 95);
  ss.speak(u);
}

// ---- Efecto de radio / intercomunicador de cabina (idea del usuario, 2026-12-17) ----
// Solo para las locuciones. La campanita no pasa por acá. Ajustes en CAB_RADIO; con
// activo:false todo suena como antes. La voz del navegador (speechSynthesis) no se puede
// meter en Web Audio: a ella solo le llega el ruidito de fondo, no el filtro.
const CAB_RADIO = {
  activo: true,
  centro: 1300,     // Hz, frecuencia central del pasabanda (1000-1500)
  q: 0.9,           // ancho de banda: más alto = más "telefónico"
  saturacion: 12,   // 0 = limpio; ~10-20 = saturación leve de micrófono
  ruido: 0.012,     // volumen del ruido de fondo mientras habla (0 = sin ruido)
  // Sonidos de cabina alrededor de la locución (limpios, sin el filtro): ver cabCampana
  sonidosAmbiente: true,
  volChime: 0.35,
  volClick: 0.08,   // muy sutil
  // Archivos opcionales (ej. '/static/audio/chime1.mp3'); null = Web Audio sintético sin 404
  archivoChime1: null,
  archivoChime2: null,
  archivoClick: null,
};
function cabCurva(k) {
  const n = 1024, c = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const x = i * 2 / n - 1;
    c[i] = (1 + k) * x / (1 + k * Math.abs(x));
  }
  return c;
}
// Devuelve el nodo de entrada de la cadena (fuente -> pasabanda -> saturación ->
// compresor -> salida); sin el efecto, la salida directa.
function cabCadenaRadio(ctx) {
  if (!CAB_RADIO.activo) return ctx.destination;
  const bp = ctx.createBiquadFilter();
  bp.type = 'bandpass'; bp.frequency.value = CAB_RADIO.centro; bp.Q.value = CAB_RADIO.q;
  const ws = ctx.createWaveShaper();
  ws.curve = cabCurva(CAB_RADIO.saturacion); ws.oversample = '2x';
  const comp = ctx.createDynamicsCompressor();
  comp.threshold.value = -24; comp.knee.value = 10; comp.ratio.value = 6;
  comp.attack.value = 0.003; comp.release.value = 0.2;
  const sube = ctx.createGain();
  sube.gain.value = 1.6;   // el pasabanda le quita volumen
  bp.connect(ws); ws.connect(comp); comp.connect(sube); sube.connect(ctx.destination);
  return bp;
}
// Ruido de fondo de la radio (blanco filtrado), mientras suena la locución. Devuelve la
// función que lo apaga.
let cabRuidoBuf = null;
function cabRuido(ctx) {
  if (!CAB_RADIO.activo || !CAB_RADIO.ruido || !ctx) return () => {};
  try {
    if (!cabRuidoBuf) {
      cabRuidoBuf = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate);
      const d = cabRuidoBuf.getChannelData(0);
      for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    }
    const src = ctx.createBufferSource();
    src.buffer = cabRuidoBuf; src.loop = true;
    const bp = ctx.createBiquadFilter();
    bp.type = 'bandpass'; bp.frequency.value = 2000; bp.Q.value = 0.7;
    const g = ctx.createGain();
    g.gain.value = 0;
    g.gain.setTargetAtTime(CAB_RADIO.ruido, ctx.currentTime, 0.05);
    src.connect(bp); bp.connect(g); g.connect(ctx.destination);
    src.start();
    return () => {
      try { g.gain.setTargetAtTime(0, ctx.currentTime, 0.05); src.stop(ctx.currentTime + 0.3); } catch (e) {}
    };
  } catch (e) { return () => {}; }
}

// Audio propio de la aerolínea (data/audio/<slug>/, ver cabina.audio_para). Va por el
// mismo AudioContext de la campanita, que ya quedó desbloqueado con el toque. Si no se
// puede bajar o decodificar, se dice con la voz del navegador.
function cabReproducir(url, siFalla, fin) {
  if (!cabAudio || !url) { siFalla(); return; }
  let listo = false;
  const terminar = () => { if (!listo) { listo = true; fin(); } };
  fetch(url).then(r => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
    .then(b => new Promise((ok, mal) => cabAudio.decodeAudioData(b, ok, mal)))
    .then(buf => {
      const src = cabAudio.createBufferSource();
      src.buffer = buf; src.connect(cabCadenaRadio(cabAudio));
      src.onended = terminar;
      cabFuente = src;
      setTimeout(terminar, buf.duration * 1000 + 2000);   // por si no avisa el final
      src.start();
    })
    .catch(() => { if (!listo) { listo = true; siFalla(); } });
}

function cabSubtitulo(a) {
  if (!a) { aeroAviso(null); return; }
  aeroAviso(a.quien === 'capitan' ? 'Capitán' : 'Tripulación', a.texto, 0);
}

function cabSiguiente() {
  if (cabHablando || !cabCola.length || !cabDesbloqueado || cabMute) return;
  const a = cabCola.shift();
  cabHablando = true;
  cabSubtitulo(a);
  let apagarRuido = () => {};
  const fin = () => {
    apagarRuido();
    // Clic de micrófono cuando ya se cortó el ruido, y después el siguiente anuncio
    setTimeout(() => cabClick(() => {
      cabHablando = false;
      cabSubtitulo(null);
      if (typeof cabProcesarColaReacciones === 'function' && colaReacciones.length && cabReacTurnoTimer == null) {
        cabProcesarColaReacciones();
      }
      setTimeout(cabSiguiente, 1200);
    }), 250);
  };
  const voz = () => cabDecir(a.texto, a.voz || 'es-MX', a.quien, fin);
  cabCampana(a.campana, () => {
    apagarRuido = cabRuido(cabAudio);   // el ruido de la radio, solo mientras habla
    return a.audio ? cabReproducir(a.audio, voz, fin) : voz();
  });
}

function cabCallar() {
  cabCola = [];
  try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch (e) {}
  try { if (cabFuente) cabFuente.stop(); } catch (e) {}
  cabFuente = null;
  cabHablando = false;
  cabSubtitulo(null);
}

// ---- Pedir al servidor ----
let cabFaseActual = null;
function cabCambiarFase(nuevaFase) {
  if (!nuevaFase || nuevaFase === cabFaseActual) return;
  const previa = cabFaseActual;
  cabFaseActual = nuevaFase;
  // Invalida anuncios de cabCola marcados como dependientes de fase previa
  cabCola = cabCola.filter(a => !a.invalidar_en_cambio_fase || !a.fase || a.fase === nuevaFase);
  // Invalida timers pendientes de 1 s y reacciones ambientales obsoletas de la fase anterior
  cabReacGen += 1;
  cabCancelarReaccionPendiente();
  colaReacciones = colaReacciones.filter(r => (r.prioridad || 0) >= 2);
  // Paso 6: al detectar aterrizaje o entrada a escala/tierra tras vuelo, hidrata Turnaround en vivo
  if (previa && /^(llegada|rodaje_llegada|tierra|en_tierra|escala|aterrizaje)$/.test(String(nuevaFase).toLowerCase())) {
    if (typeof cabPedirTurnaround === 'function') cabPedirTurnaround();
  }
}

let cabPedirSeq = 0;
let cabPedirAplicado = 0;
function cabPedir() {
  const seq = ++cabPedirSeq;
  const qs = [];
  if (cabUltimoId != null) qs.push('desde=' + cabUltimoId);
  if (typeof paxUltimoCom !== 'undefined' && paxUltimoCom != null) qs.push('desde_com=' + paxUltimoCom);
  const url = '/api/cabina' + (qs.length ? '?' + qs.join('&') : '');
  fetch(url).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) return null;
    return r.json();
  }).then(d => {
    if (!d) return;
    if (seq < cabPedirAplicado) return;   // respuesta vieja fuera de orden: descartar
    cabPedirAplicado = seq;
    if (d.fase) cabCambiarFase(d.fase);
    if (d.pasajeros) {
      cabModoNocturno = !!d.pasajeros.modo_nocturno_silencio;
      cabModoRelax = !!d.pasajeros.modo_relax_crucero;
      if (d.pasajeros.desembarque && d.pasajeros.desembarque.completado && !cabTurnaroundEstado && typeof cabPedirTurnaround === 'function') {
        cabPedirTurnaround();
      }
      if (typeof paxProcesarDatos === 'function') paxProcesarDatos(d.pasajeros);
    }
    if (cabUltimoId == null) { cabUltimoId = d.ultimo_id; return; }   // los viejos no
    if (d.ultimo_id < cabUltimoId) cabUltimoId = 0;                    // reinició el server
    if (d.anuncios && d.anuncios.length) {
      cabUltimoId = d.anuncios[d.anuncios.length - 1].id;
      if (typeof aeroPin === 'function') d.anuncios.forEach(a => aeroPin('anuncio', a.texto));   // pasajeros.js
      cabCola = cabEncolar(cabCola, d.anuncios, d.ahora, d.fase || cabFaseActual);
      cabSiguiente();
    }
  }).catch(() => {});
}

function cabArrancar() {
  if (cabTimer) return;
  cabUltimoId = null;
  cabPedir();
  cabTimer = setInterval(cabPedir, 2500);
}
function cabParar() {
  if (cabTimer) clearInterval(cabTimer);
  cabTimer = null;
  cabCallar();
}

// Dentro de un toque: crea/reanuda el audio y dice algo corto (Safari lo exige)
function cabDesbloquear(aviso) {
  try {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (AC && !cabAudio) cabAudio = new AC();
    if (cabAudio && cabAudio.state === 'suspended') cabAudio.resume();
  } catch (e) {}
  try {
    const u = new SpeechSynthesisUtterance(aviso || ' ');
    u.lang = 'es-MX'; u.volume = aviso ? 1 : 0;
    const v = cabVoz(window.speechSynthesis.getVoices(), 'es-MX');
    if (v) u.voice = v;
    window.speechSynthesis.speak(u);
  } catch (e) {}
  cabDesbloqueado = true;
}

// Para los botones de la pestaña Anuncios: el servidor arma el anuncio, acopla con Pasajeros y llega por la cola
function cabProbar(clave) {
  if (!cabPrendido) { aeroAviso('Anuncios', 'Primero prende el interruptor de arriba'); return; }
  fetch('/api/cabina/probar', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ clave }) }).then(r => r.json()).then(d => {
    if (!d.ok) { aeroAviso('Anuncios', d.motivo || 'No se pudo'); return; }
    cabPedir();
    if (d.pasajeros && typeof paxPintar === 'function' && typeof paxDatos !== 'undefined') {
      paxDatos = d.pasajeros;
      paxPintar();
    }
    if (d.reaccion && d.reaccion.texto) {
      const r = d.reaccion;
      const titulo = r.asiento ? ('Asiento ' + r.asiento) : 'Pasajeros';
      cabEncolarReaccion({
        turno_id: r.id != null ? ('com_' + r.id) : ('anuncio_' + clave),
        titulo, texto: '«' + r.texto + '»', asiento: r.asiento,
        personalidad: r.perfil || null, tono: r.tono, prioridad: 1,
        cue: (clave === 'turbulencia' || clave === 'motor_y_al_aire') ? 'alerta' : null,
      });
    }
  }).catch(() => {});
}

// ---- Aerolínea e idioma a mano (/api/cabina/manual) ----
function cabHtmlManual(d) {
  if (!d || !d.opciones) return '';
  let h = '<div class="aero-sec-t">Aerolínea e idioma</div><div class="dsp-form">'
    + '<label class="dsp-campo"><span>Aerolínea de los anuncios <i class="dsp-logo-sel">' + (d.aerolinea ? aeroLogo(d.aerolinea, (d.opciones.find(o => o.slug === d.aerolinea) || {}).nombre) : '') + '</i></span><select id="cab-aero">'
    + '<option value="">Automática (viaje o librea)</option>';
  d.opciones.forEach(o => {
    h += '<option value="' + dspEsc(o.slug) + '"' + (o.slug === d.aerolinea ? ' selected' : '') + '>' + dspEsc(o.nombre) + '</option>';
  });
  h += '</select></label></div><div class="dsp-tiempo"><span>Idioma</span><div class="seg">';
  [['', 'Automático'], ['es', 'Español'], ['en', 'English']].forEach(([v, t]) => {
    h += '<button class="dsp-chip' + ((d.idioma || '') === v ? ' on' : '') + '" data-idioma="' + v + '">' + t + '</button>';
  });
  return h + '</div></div><div class="dsp-nota">Con un viaje del despacho, la aerolínea es la del viaje.</div>'
    + '<details class="cab-audio"><summary>Usar mis propias grabaciones</summary><p>Pon archivos '
    + '<code>data/audio/&lt;aerolínea&gt;/&lt;anuncio&gt;.mp3</code> (por ejemplo <code>avianca/despegue.mp3</code>, '
    + 'y <code>despegue_2.mp3</code> para alternar) y suenan en vez de la voz del iPad.</p></details>';
}

// ---- Micrófono del capitán (ES/EN → /api/anuncio_voz, con fallback /api/stt) ----
// Flujo unificado: si el navegador tiene SpeechRecognition / webkitSpeechRecognition, usa
// reconocimiento nativo en ES o EN; si no (p. ej. iPadOS Safari/WebKit), graba con
// MediaRecorder y envía el audio + lang a POST /api/stt (con fallback limpio a texto manual).
// No toca CAB_RADIO ni la cola de TTS actual.
let cabRec = null;
let cabMediaRec = null;
let cabMediaStream = null;
let cabVadTimer = null;
let cabVadAudio = null;        // AudioContext dedicado al VAD (se cierra al parar/cerrar modal)
let cabCancelarEnvio = false;  // true al cerrar el modal: detiene sin enviar audio
let cabReaccionTimer = null;   // setTimeout de 1 s para mostrar reacciones de pasajeros
let cabEscuchando = false;
let cabVozModo = (() => { try { return localStorage.getItem('cabina.voz_modo') === 'local' ? 'local' : 'ia'; } catch (e) { return 'ia'; } })();
let cabVozLang = (() => { try { return localStorage.getItem('cabina.voz_lang') === 'en' ? 'en' : 'es'; } catch (e) { return 'es'; } })();
let cabBriefTipo = null;       // null | 'salida' | 'aproximacion'
let cabUltimoBrief = null;     // último resultado {puntaje_brief, checklist_brief, ...}

const CAB_REACCION_DELAY_MS = 1000; // retraso realista (~1 s) antes de mostrar reacciones de pasajeros
const CAB_REAC_MAX = 4;             // máximo de tarjetas visibles apiladas en pantalla
const CAB_REAC_TTL_MS = 7000;       // permanencia mínima visible por tarjeta (~7 s)
const CAB_REAC_PASO_MS = 900;       // separación secuencial FIFO entre reacciones
const CAB_REAC_DEDUP_MS = 12000;    // ventana de deduplicación para evitar ráfagas repetidas
const CAB_VAD_UMBRAL = 0.02;        // RMS mínimo para considerar voz activa (0..1)
const CAB_VAD_SILENCIO_MS = 1700;   // silencio continuo tras hablar antes de enviar (~1.7 s)
const CAB_VAD_INTERVALO_MS = 100;   // muestreo del AnalyserNode

let colaReacciones = [];            // cola FIFO de reacciones pendientes
let cabReacVisibles = [];           // tarjetas visibles apiladas verticalmente
let cabReacTurnoTimer = null;       // timer secuencial entre ítems de colaReacciones
let cabReacTtlTimers = {};          // id -> { timer, restante, desde }
let cabReacVistos = {};             // firma -> timestamp ms (deduplicación)
let cabReacPausado = false;         // true al interactuar o abrir #aero-modal
let cabReacSeq = 0;
let cabReacGen = 0;                 // token de generación: invalida timers al cambiar fase/cerrar
let cabPaxHablando = false;         // true mientras suena TTS de un pasajero (exclusión con VAD)
let cabMute = false;                // panic mute instantáneo
let cabModoNocturno = false;        // true en crucero nocturno estable (reduce volumen TTS)
let cabModoRelax = false;           // true en crucero largo / 4x (espacia ruido)
const CAB_NOCTURNO_VOL_FACTOR = 0.65;
let cabIntensidad = (() => {
  try {
    const v = localStorage.getItem('cabina.intensidad');
    return (v === 'suave' || v === 'realista' || v === 'dramatico') ? v : 'realista';
  } catch (e) { return 'realista'; }
})();

const CAB_TONOS_HUMOR = ['familiar', 'broma_cabina', 'crudo_controlado'];
let cabTonoHumor = (() => {
  try {
    const v = localStorage.getItem('cabina.tono_humor');
    return CAB_TONOS_HUMOR.includes(v) ? v : 'broma_cabina';
  } catch (e) { return 'broma_cabina'; }
})();

function cabCambiarTono(nuevo) {
  const t = String(nuevo || '').trim().toLowerCase();
  if (!CAB_TONOS_HUMOR.includes(t)) return Promise.resolve({ ok: false, motivo: 'Tono inválido' });
  return fetch('/api/cabina/tono', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ tono: t }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo guardar el tono.' }))
        : { ok: false, motivo: 'No se pudo guardar el tono.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      if (typeof aeroAviso === 'function') aeroAviso('Tono de cabina', (d && d.motivo) || 'No se pudo cambiar el tono', 3500);
      return d || { ok: false };
    }
    cabTonoHumor = d.tono_humor || t;
    try { localStorage.setItem('cabina.tono_humor', cabTonoHumor); } catch (e) {}
    return d;
  }).catch(() => {
    if (typeof aeroAviso === 'function') aeroAviso('Tono de cabina', 'Sin conexión; el tono no cambió.', 3500);
    return { ok: false, motivo: 'Sin conexión' };
  });
}

const CAB_INTENSIDAD_GAIN = { suave: 0.0, realista: 0.22, dramatico: 0.40 };

// Perfil vocal determinista por asiento/arquetipo/género (distinto del capitán 0.90 y tripulación 1.08)
function cabPerfilVozPasajero(asiento, personalidad, genero) {
  const mapa = {
    nervioso:   { pitch: 1.24, rate: 1.14 },
    durmiente:  { pitch: 0.82, rate: 0.86 },
    ejecutivo:  { pitch: 0.88, rate: 1.04 },
    frecuente:  { pitch: 0.96, rate: 1.02 },
    turista:    { pitch: 1.12, rate: 1.05 },
    exigente:   { pitch: 1.04, rate: 1.08 },
    medico:     { pitch: 0.98, rate: 0.95 },
    impaciente: { pitch: 1.10, rate: 1.16 },
    familia:    { pitch: 1.18, rate: 1.03 },
    chistoso:   { pitch: 1.14, rate: 1.07 },
    esceptico:  { pitch: 0.86, rate: 0.94 },
    fanatico:   { pitch: 1.06, rate: 1.09 },
  };
  const base = mapa[personalidad] || { pitch: 1.02, rate: 1.02 };
  const gOff = genero === 'F' ? 0.09 : (genero === 'M' ? -0.08 : 0);
  let h = 0;
  const s = String(asiento || '');
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) % 17;
  const sOff = ((h % 7) - 3) * 0.015;
  const volBase = cabIntensidad === 'suave' ? 0.65 : (cabIntensidad === 'dramatico' ? 0.95 : 0.82);
  return {
    pitch: Math.max(0.7, Math.min(1.5, +(base.pitch + gOff + sOff).toFixed(3))),
    rate: Math.max(0.8, Math.min(1.25, +(base.rate + sOff * 0.5).toFixed(3))),
    volume: +(volBase * (cabModoNocturno ? CAB_NOCTURNO_VOL_FACTOR : 1.0)).toFixed(3),
  };
}

// Cues cortos de pánico / alerta / alivio con limitador de picos (sin clipping ni saturación)
function cabSonarCue(tipo) {
  if (cabMute || cabEscuchando || !cabAudio) return false;
  const gain = CAB_INTENSIDAD_GAIN[cabIntensidad] || 0;
  if (gain <= 0) return false;
  try {
    const t0 = cabAudio.currentTime + 0.01;
    const comp = cabAudio.createDynamicsCompressor();
    comp.threshold.value = -12; comp.knee.value = 6; comp.ratio.value = 12;
    comp.attack.value = 0.002; comp.release.value = 0.12;
    comp.connect(cabAudio.destination);
    const osc = cabAudio.createOscillator();
    const g = cabAudio.createGain();
    if (tipo === 'panico') {
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(620, t0);
      osc.frequency.exponentialRampToValueAtTime(980, t0 + 0.14);
      osc.frequency.exponentialRampToValueAtTime(520, t0 + 0.34);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(gain, t0 + 0.03);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.36);
      osc.connect(g); g.connect(comp);
      osc.start(t0); osc.stop(t0 + 0.38);
    } else if (tipo === 'alerta') {
      osc.type = 'sine';
      osc.frequency.setValueAtTime(740, t0);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(gain * 0.8, t0 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.25);
      osc.connect(g); g.connect(comp);
      osc.start(t0); osc.stop(t0 + 0.28);
    } else {
      osc.type = 'sine';
      osc.frequency.setValueAtTime(523.25, t0);
      osc.frequency.exponentialRampToValueAtTime(659.25, t0 + 0.22);
      g.gain.setValueAtTime(0.0001, t0);
      g.gain.exponentialRampToValueAtTime(gain * 0.6, t0 + 0.03);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.28);
      osc.connect(g); g.connect(comp);
      osc.start(t0); osc.stop(t0 + 0.3);
    }
    return true;
  } catch (e) { return false; }
}

function cabHablarPasajero(item, fin) {
  const ss = typeof window !== 'undefined' && window.speechSynthesis;
  if (cabMute || cabEscuchando || cabHablando || !cabPrendido || !cabDesbloqueado
      || !ss || typeof SpeechSynthesisUtterance === 'undefined') {
    if (fin) fin();
    return false;
  }
  const limpio = cabNormalizarTts(item.texto);
  if (!limpio) { if (fin) fin(); return false; }
  const perf = cabPerfilVozPasajero(item.asiento, item.personalidad, item.genero);
  const u = new SpeechSynthesisUtterance(limpio);
  u.lang = cabVozLang === 'en' ? 'en-US' : 'es-MX';
  const v = cabVoz(ss.getVoices(), u.lang);
  if (v) u.voice = v;
  u.pitch = perf.pitch;
  u.rate = perf.rate;
  u.volume = perf.volume;
  cabPaxHablando = true;
  item.hablando = true;
  cabPintarReacciones();
  let listo = false;
  const terminar = () => {
    if (listo) return;
    listo = true;
    cabPaxHablando = false;
    item.hablando = false;
    cabPintarReacciones();
    if (fin) fin();
  };
  u.onend = terminar; u.onerror = terminar;
  setTimeout(terminar, 2500 + limpio.length * 80);
  ss.speak(u);
  return true;
}

function cabPanicMute(forzar) {
  cabMute = forzar == null ? !cabMute : !!forzar;
  if (cabMute) {
    cabCallar();
    cabPaxHablando = false;
    cabReacVisibles.forEach(r => { r.hablando = false; });
    cabPintarReacciones();
  }
  const btn = typeof document !== 'undefined' && document.getElementById('cab-mute-btn');
  if (btn) {
    btn.classList.toggle('on', cabMute);
    btn.setAttribute('aria-pressed', cabMute ? 'true' : 'false');
    btn.textContent = cabMute ? '🔇 Silenciado' : '🔊 Silenciar todo';
  }
  return cabMute;
}

function cabHtmlReacciones(lista) {
  if (!lista || !lista.length) return '';
  return lista.map(r => (
    '<div class="aero-reac-item glass' + (r.tono === 'mal' ? ' mal' : ' bien')
    + (r.hablando ? ' hablando' : '')
    + '" data-reac-id="' + r.id + '">'
    + (r.titulo ? '<small>' + (r.hablando ? '🔊 ' : '') + dspEsc(r.titulo) + '</small>' : '')
    + '<div>' + dspEsc(r.texto) + '</div></div>'
  )).join('');
}

function cabPintarReacciones() {
  const el = typeof document !== 'undefined' && document.getElementById('aero-reacciones');
  if (!el) return;
  el.innerHTML = cabHtmlReacciones(cabReacVisibles);
  el.classList.toggle('hidden', !cabReacVisibles.length);
}

function cabQuitarReaccion(id) {
  const rec = cabReacTtlTimers[id];
  if (rec && rec.timer != null) clearTimeout(rec.timer);
  delete cabReacTtlTimers[id];
  cabReacVisibles = cabReacVisibles.filter(r => r.id !== id);
  cabPintarReacciones();
}

function cabIniciarTtlReaccion(id, ms) {
  const dur = ms == null ? CAB_REAC_TTL_MS : ms;
  const entry = { timer: null, restante: dur, desde: Date.now() };
  cabReacTtlTimers[id] = entry;
  if (!cabReacPausado) {
    entry.timer = setTimeout(() => cabQuitarReaccion(id), dur);
  }
}

function cabPausarReacciones(pausar) {
  const p = !!pausar;
  if (p === cabReacPausado) return;
  cabReacPausado = p;
  const ahora = Date.now();
  Object.keys(cabReacTtlTimers).forEach(k => {
    const entry = cabReacTtlTimers[k];
    if (!entry) return;
    if (p) {
      if (entry.timer != null) clearTimeout(entry.timer);
      entry.timer = null;
      entry.restante = Math.max(1000, entry.restante - Math.max(0, ahora - entry.desde));
    } else if (entry.timer == null) {
      entry.desde = ahora;
      entry.timer = setTimeout(() => cabQuitarReaccion(Number(k)), entry.restante);
    }
  });
}

function cabLimpiarReacciones() {
  cabReacGen += 1;
  colaReacciones = [];
  if (cabReacTurnoTimer != null) {
    clearTimeout(cabReacTurnoTimer);
    cabReacTurnoTimer = null;
  }
  Object.keys(cabReacTtlTimers).forEach(k => {
    const entry = cabReacTtlTimers[k];
    if (entry && entry.timer != null) clearTimeout(entry.timer);
  });
  cabReacTtlTimers = {};
  cabReacVistos = {};
  cabReacVisibles = [];
  cabReacPausado = false;
  cabPaxHablando = false;
  cabPintarReacciones();
}

function cabProcesarColaReacciones() {
  // Prioridad: no solapar ni interrumpir anuncio activo (cabHablando) ni micrófono/VAD abierto (cabEscuchando)
  if (cabHablando || cabEscuchando || !colaReacciones.length) return false;
  const item = colaReacciones.shift();
  cabReacVisibles.push(item);
  while (cabReacVisibles.length > CAB_REAC_MAX) {
    const viejo = cabReacVisibles.shift();
    if (viejo && cabReacTtlTimers[viejo.id]) {
      if (cabReacTtlTimers[viejo.id].timer != null) clearTimeout(cabReacTtlTimers[viejo.id].timer);
      delete cabReacTtlTimers[viejo.id];
    }
  }
  cabPintarReacciones();
  cabIniciarTtlReaccion(item.id, CAB_REAC_TTL_MS);
  if (item.cue) cabSonarCue(item.cue);
  // Canal único: si existe la pila #aero-reacciones, NO duplicar el mismo turno en aeroAviso()
  const hayPila = typeof document !== 'undefined' && !!document.getElementById('aero-reacciones');
  if (!hayPila && typeof aeroAviso === 'function') {
    aeroAviso(item.titulo, item.texto, CAB_REAC_TTL_MS);
  }
  const gen = cabReacGen;
  const avanzar = () => {
    if (gen !== cabReacGen) return;
    if (colaReacciones.length && cabReacTurnoTimer == null) {
      cabReacTurnoTimer = setTimeout(() => {
        cabReacTurnoTimer = null;
        if (gen === cabReacGen) cabProcesarColaReacciones();
      }, CAB_REAC_PASO_MS);
    }
  };
  cabHablarPasajero(item, avanzar);
  return true;
}

function cabFirmaTextoReac(asiento, texto) {
  let limpio = String(texto || '').replace(/\s*\([+-]?\d+\)\s*$/, '').replace(/[«»]/g, '').trim().toLowerCase();
  if (asiento) {
    const pref = String(asiento).trim().toLowerCase() + ':';
    if (limpio.indexOf(pref) === 0) limpio = limpio.slice(pref.length).trim();
  }
  return 'tx:' + String(asiento || '').trim().toLowerCase() + '|' + limpio;
}

function cabEncolarReaccion(item) {
  if (!item || !item.texto) return null;
  const ahora = Date.now();
  const firmaId = item.turno_id ? ('id:' + item.turno_id) : null;
  const firmaTx = cabFirmaTextoReac(item.asiento, item.texto);
  Object.keys(cabReacVistos).forEach(k => { if (ahora - cabReacVistos[k] > CAB_REAC_DEDUP_MS) delete cabReacVistos[k]; });
  if ((firmaId && cabReacVistos[firmaId] && (ahora - cabReacVistos[firmaId]) < CAB_REAC_DEDUP_MS)
      || (cabReacVistos[firmaTx] && (ahora - cabReacVistos[firmaTx]) < CAB_REAC_DEDUP_MS)) {
    return null;
  }
  if (firmaId) cabReacVistos[firmaId] = ahora;
  cabReacVistos[firmaTx] = ahora;
  const prio = typeof item.prioridad === 'number' ? item.prioridad : 1;
  const nuevo = {
    id: ++cabReacSeq,
    turno_id: item.turno_id || null,
    titulo: item.titulo || 'Pasajeros',
    texto: String(item.texto),
    asiento: item.asiento || null,
    personalidad: item.personalidad || null,
    genero: item.genero || null,
    cue: item.cue || null,
    tono: item.tono === 'mal' ? 'mal' : 'bien',
    prioridad: prio,
    hablando: false,
  };
  // FIFO dentro de la misma prioridad; tope de cola pendiente (12) para evitar backlog en tormentas de 20+ msgs
  const idx = colaReacciones.findIndex(x => (x.prioridad || 0) < prio);
  if (idx === -1) colaReacciones.push(nuevo);
  else colaReacciones.splice(idx, 0, nuevo);
  if (colaReacciones.length > 12) colaReacciones.length = 12;
  if (cabReacTurnoTimer == null && !cabHablando && !cabEscuchando && !cabPaxHablando) {
    cabProcesarColaReacciones();
  }
  return nuevo;
}

function cabAsegurarAudio() {
  try {
    const AC = typeof window !== 'undefined' && (window.AudioContext || window.webkitAudioContext);
    if (AC && !cabAudio) cabAudio = new AC();
    if (cabAudio && cabAudio.state === 'suspended') cabAudio.resume();
  } catch (e) {}
}

function cabSincronizarMicUI() {
  const on = !!cabEscuchando;
  const ext = typeof document !== 'undefined' && document.getElementById('aero-mic-btn');
  if (ext) {
    ext.classList.toggle('on', on);
    ext.setAttribute('aria-pressed', on ? 'true' : 'false');
    ext.title = on ? 'PA activo — habla o toca para cerrar' : 'Hablar a pasajeros (PA)';
  }
  const intBtn = typeof document !== 'undefined' && document.getElementById('cab-mic-btn');
  if (intBtn) {
    intBtn.classList.toggle('on', on);
    intBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
  }
}

function cabCancelarReaccionPendiente() {
  if (cabReaccionTimer != null) {
    clearTimeout(cabReaccionTimer);
    cabReaccionTimer = null;
  }
}

function cabProgramarReaccionVoz(d, delayMs) {
  cabCancelarReaccionPendiente();
  if (!d || !d.ok) return null;
  const gen = cabReacGen;
  const ms = delayMs == null ? CAB_REACCION_DELAY_MS : delayMs;
  cabReaccionTimer = setTimeout(() => {
    cabReaccionTimer = null;
    if (gen === cabReacGen) cabAplicarReaccionVoz(d);
  }, ms);
  return cabReaccionTimer;
}

function cabRms(buf) {
  if (!buf || !buf.length) return 0;
  const esBytes = typeof Uint8Array !== 'undefined' && buf instanceof Uint8Array;
  let suma = 0;
  for (let i = 0; i < buf.length; i++) {
    const v = esBytes ? (buf[i] - 128) / 128 : buf[i];
    suma += v * v;
  }
  return Math.sqrt(suma / buf.length);
}

// Máquina de estados del VAD: solo cuenta silencio después de detectar voz.
function cabVadPaso(est, rms, ahora) {
  if (rms >= CAB_VAD_UMBRAL) {
    est.hablo = true;
    est.silencioDesde = null;
    return false;
  }
  if (!est.hablo) return false;
  if (est.silencioDesde == null) {
    est.silencioDesde = ahora;
    return false;
  }
  return (ahora - est.silencioDesde) >= CAB_VAD_SILENCIO_MS;
}

function cabLimpiarVad() {
  if (cabVadTimer != null) {
    clearInterval(cabVadTimer);
    cabVadTimer = null;
  }
  if (cabVadAudio) {
    try { cabVadAudio.close(); } catch (e) {}
    cabVadAudio = null;
  }
}

function cabIniciarVad(stream, alSilencio) {
  cabLimpiarVad();
  const AC = typeof window !== 'undefined' && (window.AudioContext || window.webkitAudioContext);
  if (!AC || !stream) return false;
  try {
    const ctx = new AC();
    if (typeof ctx.createMediaStreamSource !== 'function' || typeof ctx.createAnalyser !== 'function') {
      try { ctx.close(); } catch (e) {}
      return false;
    }
    const src = ctx.createMediaStreamSource(stream);
    const an = ctx.createAnalyser();
    an.fftSize = 512;
    src.connect(an);
    cabVadAudio = ctx;
    const buf = new Uint8Array(an.fftSize);
    const est = { hablo: false, silencioDesde: null };
    cabVadTimer = setInterval(() => {
      try {
        an.getByteTimeDomainData(buf);
        if (cabVadPaso(est, cabRms(buf), Date.now())) {
          cabLimpiarVad();
          if (alSilencio) alSilencio();
        }
      } catch (e) {
        cabLimpiarVad();
      }
    }, CAB_VAD_INTERVALO_MS);
    return true;
  } catch (e) {
    cabLimpiarVad();
    return false;
  }
}

function cabSoportaVoz() {
  return !!(typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition));
}

function cabSoportaGrabacion() {
  return !!(typeof MediaRecorder !== 'undefined' && typeof navigator !== 'undefined'
    && navigator.mediaDevices && typeof navigator.mediaDevices.getUserMedia === 'function');
}

function cabOrigenSeguro() {
  if (typeof window === 'undefined') return true;
  if (typeof window.isSecureContext === 'boolean') return window.isSecureContext;
  const p = window.location && window.location.protocol;
  const h = window.location && window.location.hostname;
  if (typeof p !== 'string' || typeof h !== 'string' || !p || !h) return true;
  return p === 'https:' || h === 'localhost' || h === '127.0.0.1';
}

function cabLangVoz(lang) {
  return lang === 'en' ? 'en-US' : 'es-CO';
}

function cabHtmlBriefFeedback(brief) {
  if (!brief || !brief.checklist_brief) return '';
  const items = brief.checklist_brief.map(c => (
    '<span class="cab-brief-item">' + (c.ok ? '✅ ' : '⚠️ ') + dspEsc(String(c.item || '').replace(/_/g, ' ')) + '</span>'
  )).join(' ');
  return '<div class="cab-brief-res"><b>Brief ' + dspEsc(brief.tipo_brief) + ': ' + (brief.puntaje_brief || 0)
    + '/100</b>' + (brief.destino_contradicho ? ' · ⚠️ Destino distinto' : '')
    + '<div class="cab-brief-lista">' + items + '</div></div>';
}

function cabHtmlVoz(soporta, escuchando, estado, modo, lang) {
  const m = modo === 'ia' ? 'ia' : 'local';
  const l = lang === 'en' ? 'en' : 'es';
  let h = '<div class="aero-sec-t">Micrófono del capitán</div>';
  // Paso 6: acciones principales arriba (Hablar a cabina + Silenciar) para alcance inmediato en iPad
  h += '<div class="cab-voz-ctrl cab-voz-primarios">';
  if (soporta) {
    h += '<button type="button" id="cab-mic-btn" class="dsp-btn dsp-prim' + (escuchando ? ' on' : '')
      + '" aria-pressed="' + (escuchando ? 'true' : 'false') + '" data-cab-mic="1">'
      + (escuchando ? '⏹️ Detener micrófono' : '🎙️ Hablar a cabina (' + l.toUpperCase() + ')') + '</button>';
  }
  h += '<button type="button" id="cab-mute-btn" class="dsp-btn dsp-sec' + (cabMute ? ' on' : '')
    + '" aria-pressed="' + (cabMute ? 'true' : 'false') + '" data-cab-mute="1">'
    + (cabMute ? '🔇 Silenciado' : '🔊 Silenciar todo') + '</button>';
  if (soporta && estado) h += '<span class="cab-voz-estado">' + dspEsc(estado) + '</span>';
  h += '</div>';
  if (!soporta) {
    h += '<div class="dsp-nota">Este navegador no soporta voz; escribe tu anuncio manualmente:</div>';
  }
  h += '<div class="cab-voz-manual"><input id="cab-voz-txt" type="text" maxlength="240" '
    + 'placeholder="Ej: Señores pasajeros, ligera turbulencia, abrochen cinturones…">'
    + '<button type="button" class="dsp-btn" data-cab-enviar="1">Anunciar</button></div>';
  if (!soporta && estado) h += '<div class="cab-voz-estado">' + dspEsc(estado) + '</div>';
  h += '<details class="cab-detalles-voz"><summary>Ajustes de voz/IA</summary>'
    + '<div class="dsp-tiempo cab-voz-modo"><span>Idioma voz</span><div class="seg">'
    + '<button type="button" class="dsp-chip' + (l === 'es' ? ' on' : '') + '" data-cab-voz-lang="es">ES</button>'
    + '<button type="button" class="dsp-chip' + (l === 'en' ? ' on' : '') + '" data-cab-voz-lang="en">EN</button>'
    + '</div></div>'
    + '<div class="dsp-tiempo cab-voz-modo"><span>Reacción</span><div class="seg">'
    + '<button type="button" class="dsp-chip' + (m === 'local' ? ' on' : '') + '" data-cab-voz-modo="local">Local</button>'
    + '<button type="button" class="dsp-chip' + (m === 'ia' ? ' on' : '') + '" data-cab-voz-modo="ia">IA (fallback local)</button>'
    + '</div></div>'
    + '<div class="dsp-tiempo cab-voz-modo"><span>Intensidad</span><div class="seg">'
    + '<button type="button" class="dsp-chip' + (cabIntensidad === 'suave' ? ' on' : '') + '" data-cab-int="suave">Suave</button>'
    + '<button type="button" class="dsp-chip' + (cabIntensidad === 'realista' ? ' on' : '') + '" data-cab-int="realista">Realista</button>'
    + '<button type="button" class="dsp-chip' + (cabIntensidad === 'dramatico' ? ' on' : '') + '" data-cab-int="dramatico">Dramático</button>'
    + '</div></div>'
    + '<div class="dsp-tiempo cab-voz-modo"><span>Tono</span><div class="seg">'
    + '<button type="button" class="dsp-chip' + (cabTonoHumor === 'familiar' ? ' on' : '') + '" data-cab-tono="familiar">Familiar</button>'
    + '<button type="button" class="dsp-chip' + (cabTonoHumor === 'broma_cabina' ? ' on' : '') + '" data-cab-tono="broma_cabina">Broma</button>'
    + '<button type="button" class="dsp-chip' + (cabTonoHumor === 'crudo_controlado' ? ' on' : '') + '" data-cab-tono="crudo_controlado">Crudo</button>'
    + '</div></div>'
    + '<div class="dsp-tiempo cab-voz-modo"><span>Tipo PA</span><div class="seg">'
    + '<button type="button" class="dsp-chip' + (!cabBriefTipo ? ' on' : '') + '" data-cab-brief="">Normal</button>'
    + '<button type="button" class="dsp-chip' + (cabBriefTipo === 'salida' ? ' on' : '') + '" data-cab-brief="salida">Brief salida</button>'
    + '<button type="button" class="dsp-chip' + (cabBriefTipo === 'aproximacion' ? ' on' : '') + '" data-cab-brief="aproximacion">Brief aprox</button>'
    + '</div></div></details>';
  h += cabHtmlBriefFeedback(cabUltimoBrief);
  return h;
}

let cabUltimoComandoVoz = null;
let cabTurnaroundEstado = null;
let cabTurnaroundOcultoClave = null;
let cabTrUltimoFetchMs = 0;
let cabTrEnVuelo = false;
let cabTrError = null;

function cabTurnaroundClave(tr) {
  if (!tr || typeof tr !== 'object') return '';
  return [tr.etapa || '', tr.tramo_actual || tr.indice_tramo || 0, tr.fin_jornada ? '1' : '0', tr.origen_siguiente || tr.origen || ''].join('|');
}

const CAB_ETAPAS_TR_LABELS = {
  llegada_cerrada: 'Llegada',
  desembarque: 'Desembarque',
  carga_y_pesos: 'Carga y pesos',
  embarque: 'Embarque',
  listo_despacho: 'Listo',
};

function cabSiguienteEtapaTr(actual) {
  const orden = ['llegada_cerrada', 'desembarque', 'carga_y_pesos', 'embarque', 'listo_despacho'];
  const i = orden.indexOf(actual);
  return (i >= 0 && i + 1 < orden.length) ? orden[i + 1] : null;
}

function cabHtmlTurnaround(tr) {
  if (!tr) return '';
  const etapas = tr.etapas || ['llegada_cerrada', 'desembarque', 'carga_y_pesos', 'embarque', 'listo_despacho'];
  const idxAct = Math.max(0, etapas.indexOf(tr.etapa));
  const pax = tr.pasajeros || {};
  const comb = tr.combustible || {};
  const lst = tr.listas_verificacion || {};
  const esHermano = tr.perfil_vuelo === 'casual_hermano';

  let h = '<div class="cab-turnaround" id="cab-turnaround"><div class="aero-sec-t">Turnaround y despacho</div>';
  if (tr.fin_jornada && !esHermano) {
    const rj = tr.resumen_jornada || {};
    h += '<div class="cab-tr-fin"><b>Fin de jornada alcanzado</b>'
      + '<div class="dsp-nota">Servicio est.: ' + (rj.horas_servicio_estimadas != null ? rj.horas_servicio_estimadas + ' h' : '—')
      + (rj.nivel_fatiga_final != null ? ' · Fatiga final: ' + Math.round(rj.nivel_fatiga_final * 100) + '%' : '') + '</div>'
      + '<div class="dsp-acciones">'
      + '<button class="dsp-btn dsp-sec" data-cab-tr-cerrar="1">Cerrar turno</button>'
      + '<button class="dsp-btn dsp-prim" data-cab-tr-nuevo-dia="1">Iniciar nuevo día</button>'
      + '</div></div></div>';
    return h;
  }

  h += '<div class="cab-tr-pasos">';
  etapas.forEach((et, i) => {
    const cls = i < idxAct ? ' ok' : (i === idxAct ? ' on' : '');
    h += '<span class="cab-tr-paso' + cls + '" data-etapa="' + dspEsc(et) + '">' + dspEsc(CAB_ETAPAS_TR_LABELS[et] || et) + '</span>';
  });
  h += '</div>';

  h += '<div class="cab-tr-contadores">'
    + '<span>Bajan: <b>' + (pax.pasajeros_desembarcan != null ? pax.pasajeros_desembarcan : 0) + '</b></span>'
    + '<span>Conexión: <b>' + (pax.pasajeros_conexion != null ? pax.pasajeros_conexion : 0) + '</b></span>'
    + '<span>Suben: <b>' + (pax.pasajeros_embarcan_nuevos != null ? pax.pasajeros_embarcan_nuevos : 0) + '</b></span>'
    + '<span>Manifiesto: <b>' + (pax.total_manifiesto_siguiente != null ? pax.total_manifiesto_siguiente : 0) + '</b></span>'
    + '</div>';

  const deltaTxt = comb.delta_combustible_kg != null
    ? ((comb.delta_combustible_kg >= 0 ? '+' : '') + comb.delta_combustible_kg + ' kg')
    : 'N/D';
  h += '<div class="cab-tr-comb">'
    + '<label>Combustible objetivo (kg): <input id="cab-tr-fuel" type="number" value="' + (comb.combustible_objetivo_kg || 0) + '"></label>'
    + '<small>Delta: ' + dspEsc(deltaTxt)
    + (comb.peso_estimado_kg != null ? ' · Peso est.: ' + comb.peso_estimado_kg + ' kg' : '')
    + (comb.estimado ? ' · estimado' : '') + '</small></div>';

  h += '<div class="cab-tr-listas">';
  [['puertas_ok', 'Puertas'], ['combustible_ok', 'Combustible'], ['manifiesto_ok', 'Manifiesto'], ['meteorologia_ok', 'Meteorología']].forEach(([k, lbl]) => {
    h += '<label><input type="checkbox" data-cab-tr-check="' + k + '"' + (lst[k] ? ' checked' : '') + '> ' + lbl + '</label>';
  });
  h += '</div>';

  if (tr.advertencia) {
    h += '<div class="dsp-nota cab-tr-adv">' + dspEsc(tr.advertencia) + '</div>';
  }

  const sig = cabSiguienteEtapaTr(tr.etapa);
  const puedeDespachar = (tr.etapa === 'listo_despacho' || esHermano);
  h += '<div class="dsp-acciones">';
  if (sig) {
    h += '<button type="button" class="dsp-btn dsp-sec" data-cab-tr-avanzar="' + dspEsc(sig) + '">Siguiente etapa: ' + dspEsc(CAB_ETAPAS_TR_LABELS[sig] || sig) + '</button>';
  }
  h += '<button type="button" class="dsp-btn dsp-prim" data-cab-tr-despachar="1"' + (puedeDespachar ? '' : ' disabled') + '>Despachar siguiente tramo</button>';
  h += '</div></div>';
  return h;
}

function cabPedirTurnaround(opts) {
  const o = opts || {};
  const ahora = Date.now();
  if (!o.forzar && (cabTrEnVuelo || (ahora - cabTrUltimoFetchMs) < 2500)) {
    return Promise.resolve(cabTurnaroundEstado);
  }
  cabTrEnVuelo = true;
  cabTrUltimoFetchMs = ahora;
  return fetch('/api/cabina/turnaround').then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      cabTrError = 'No se pudo consultar el turnaround.';
      if (o.forzar && typeof aeroAviso === 'function') aeroAviso('Turnaround', 'Sin respuesta al consultar escala.', 3500);
      if (typeof dspPintar === 'function' && typeof dspPestana !== 'undefined' && dspPestana === 'viaje') dspPintar();
      return null;
    }
    return r.json();
  }).then(d => {
    cabTrEnVuelo = false;
    if (d && d.ok && d.turnaround) {
      cabTrError = null;
      const clave = cabTurnaroundClave(d.turnaround);
      if (cabTurnaroundOcultoClave && clave === cabTurnaroundOcultoClave && d.turnaround.fin_jornada) {
        cabTurnaroundEstado = null;
        if (typeof dspPintar === 'function' && typeof dspPestana !== 'undefined' && dspPestana === 'viaje') dspPintar();
        return null;
      }
      if (clave !== cabTurnaroundOcultoClave) cabTurnaroundOcultoClave = null;
      cabTurnaroundEstado = d.turnaround;
      if (typeof dspPintar === 'function' && typeof dspPestana !== 'undefined' && dspPestana === 'viaje') dspPintar();
      return d.turnaround;
    }
    return null;
  }).catch(() => {
    cabTrEnVuelo = false;
    cabTrError = 'Sin conexión al consultar turnaround.';
    if (o.forzar && typeof aeroAviso === 'function') aeroAviso('Turnaround', cabTrError, 3500);
    if (typeof dspPintar === 'function' && typeof dspPestana !== 'undefined' && dspPestana === 'viaje') dspPintar();
    return null;
  });
}

function cabAvanzarTurnaround(etapa, opts) {
  const payload = Object.assign({ etapa }, opts || {});
  return fetch('/api/cabina/turnaround/avanzar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo avanzar etapa.' }))
        : { ok: false, motivo: 'No se pudo avanzar etapa.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      aeroAviso('Turnaround', cabNormalizarTts((d && d.motivo) || 'No se pudo avanzar etapa.'), 4000);
      return d || null;
    }
    cabTurnaroundEstado = d.turnaround;
    if (typeof paxPedir === 'function') paxPedir();
    return d;
  }).catch(() => {
    aeroAviso('Turnaround', 'Sin conexión con la cabina; no se modificó el estado.', 3500);
    return null;
  });
}

function cabDespacharTurnaround() {
  return fetch('/api/cabina/turnaround/despachar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo despachar el siguiente tramo.' }))
        : { ok: false, motivo: 'No se pudo despachar el siguiente tramo.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      aeroAviso('Turnaround', cabNormalizarTts((d && d.motivo) || 'No se pudo despachar el siguiente tramo.'), 4000);
      return d || null;
    }
    cabTurnaroundEstado = d.turnaround;
    if (typeof paxPedir === 'function') paxPedir();
    aeroAviso('Despacho', 'Siguiente tramo despachado.', 4000);
    return d;
  }).catch(() => {
    aeroAviso('Turnaround', 'Sin conexión con la cabina; no se modificó el estado.', 3500);
    return null;
  });
}

function cabForzarDesembarque() {
  return fetch('/api/cabina/desembarcar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ motivo: 'manual_respaldo' }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, respuesta_tts: 'No se pudo iniciar el desembarque.' }))
        : { ok: false, respuesta_tts: 'No se pudo iniciar el desembarque.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      const msg = cabNormalizarTts((d && (d.respuesta_tts || d.motivo)) || 'No se pudo iniciar el desembarque.');
      aeroAviso('Cabina', msg, 4000);
      return d || null;
    }
    const msg = cabNormalizarTts(d.respuesta_tts || 'Puertas liberadas e iniciando desembarque de pasajeros.');
    cabUltimoComandoVoz = { intencion: 'DESEMBARCAR', aceptado: true, motivo_rechazo: null, respuesta_tts: msg };
    if (typeof paxPedir === 'function') paxPedir();
    aeroAviso('Desembarque', msg, 4000);
    return d;
  }).catch(() => {
    aeroAviso('Cabina', 'Sin conexión con la cabina; no se modificó el estado.', 3500);
    return null;
  });
}

function cabAplicarReaccionVoz(d) {
  if (!d || !d.ok) return;
  if (typeof paxPedir === 'function') paxPedir();
  else if (typeof paxPintar === 'function') paxPintar();
  const dh = (d.delta_humor > 0 ? '+' : '') + (d.delta_humor || 0);
  const tgt = d.target_pasajero || null;
  const tituloBase = 'Pasajeros · ' + (d.intencion || 'cabina');
  const tonoBase = (d.tono === 'mal' || (d.delta_humor || 0) < 0) ? 'mal' : 'bien';
  const lista = (d.reacciones && d.reacciones.length) ? d.reacciones : [null];
  lista.forEach((r, idx) => {
    const esRespuesta = !!(r && r.responde_a);
    let titulo = tituloBase;
    if (esRespuesta) {
      titulo = (r.asiento ? r.asiento + ' → ' : 'Respuesta → ') + r.responde_a;
    } else if (idx === 0 && tgt && (tgt.estado === 'exacto' || tgt.estado === 'ambiguo') && r && r.asiento === tgt.asiento) {
      titulo = (tgt.nombre ? tgt.nombre + ' · ' : '') + r.asiento;
    } else if (idx === 0 && tgt && tgt.estado === 'sin_coincidencia' && r && r.asiento) {
      titulo = (r.nombre ? r.nombre + ' · ' : 'Asiento ') + r.asiento;
    }
    const yaTieneAsiento = idx === 0 && tgt && r && r.asiento && (
      ((tgt.estado === 'exacto' || tgt.estado === 'ambiguo') && r.asiento === tgt.asiento)
      || tgt.estado === 'sin_coincidencia'
    );
    const txt = r
      ? ((r.asiento && !esRespuesta && !yaTieneAsiento ? r.asiento + ': ' : '') + '«' + r.texto + '»' + (idx === 0 ? ' (' + dh + ')' : ''))
      : ('Cabina reaccionó (' + d.intencion + ', ' + dh + ')');
    const tono = (r && (r.tono === 'bien' || r.tono === 'mal')) ? r.tono : tonoBase;
    cabEncolarReaccion({
      turno_id: r && r.id != null ? ('com_' + r.id) : null,
      titulo, texto: txt, asiento: r && r.asiento,
      personalidad: r && (r.personalidad || r.perfil),
      tono, prioridad: 2,
      cue: d.intencion === 'emergencia_incidente' ? 'panico' : (d.intencion === 'turbulencia_mal_clima' ? 'alerta' : null),
    });
  });
}

function cabEnviarVoz(texto, modo, tipoBrief) {
  const limpio = String(texto || '').trim();
  if (!limpio) return Promise.resolve(null);
  cabCancelarReaccionPendiente();
  const m = (modo || cabVozModo) === 'ia' ? 'ia' : 'local';
  const tb = tipoBrief !== undefined ? tipoBrief : cabBriefTipo;
  const payload = tb
    ? { texto: limpio, modo: m, tipo_brief: tb, tono_humor: cabTonoHumor }
    : { texto: limpio, modo: m, tono_humor: cabTonoHumor };
  return fetch('/api/anuncio_voz', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'Error del servidor al enviar anuncio.' }))
        : { ok: false, motivo: 'Error del servidor al enviar anuncio.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      aeroAviso('Micrófono', (d && d.motivo) || 'No se pudo enviar', 4000);
      return d || null;
    }
    if (d.es_comando_voz && d.comando) {
      const respTts = cabNormalizarTts(d.comando.respuesta_tts || '');
      const cmdNorm = Object.assign({}, d.comando, { respuesta_tts: respTts });
      if (cmdNorm.aceptado) {
        cabUltimoComandoVoz = cmdNorm;
        if (typeof paxPedir === 'function') paxPedir();
        aeroAviso('Cabina', respTts || 'Comando ejecutado.', 4000);
      } else {
        aeroAviso('Cabina', respTts || 'Comando bloqueado por seguridad.', 4000);
      }
      return Object.assign({}, d, { comando: cmdNorm, texto_normalizado: respTts });
    }
    if (d.brief) cabUltimoBrief = d.brief;
    aeroAviso('Capitán', d.texto_normalizado || limpio, 4000);
    cabProgramarReaccionVoz(d);
    return d;
  }).catch(() => {
    aeroAviso('Micrófono', 'Sin conexión con la cabina; no se modificó el estado.', 3500);
    return null;
  });
}

function cabEnviarStt(blob, lang) {
  const fd = new FormData();
  fd.append('audio', blob, 'anuncio.webm');
  fd.append('lang', lang === 'en' ? 'en' : 'es');
  return fetch('/api/stt', { method: 'POST', body: fd })
    .then(r => r.json().then(d => Object.assign({ status: r.status }, d)))
    .catch(() => ({ ok: false, motivo: 'No se pudo transcribir el audio; usa el texto manual.' }));
}

function cabDetenerMic(cancelar) {
  const estabaActivo = cabEscuchando || (cabMediaRec && cabMediaRec.state !== 'inactive');
  cabCancelarEnvio = !!cancelar;
  cabLimpiarVad();
  if (cancelar) cabCancelarReaccionPendiente();
  if (cabRec) {
    try { cabRec.stop(); } catch (e) {}
  }
  if (cabMediaRec && cabMediaRec.state !== 'inactive') {
    try { cabMediaRec.stop(); } catch (e) {}
  }
  if (cabMediaStream) {
    try { cabMediaStream.getTracks().forEach(t => t.stop()); } catch (e) {}
    cabMediaStream = null;
  }
  cabEscuchando = false;
  cabSincronizarMicUI();
  if (estabaActivo) cabClick(() => {});
  if (colaReacciones.length && cabReacTurnoTimer == null && !cabHablando) {
    cabProcesarColaReacciones();
  }
}

function cabIniciarMic(alTexto, alEstado, lang) {
  const l = (lang || cabVozLang) === 'en' ? 'en' : 'es';
  if (cabEscuchando) {
    cabDetenerMic();
    return false;
  }
  if (cabReacTurnoTimer != null) {
    clearTimeout(cabReacTurnoTimer);
    cabReacTurnoTimer = null;
  }
  if (cabPaxHablando) {
    try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch (e) {}
    cabPaxHablando = false;
    cabReacVisibles.forEach(r => { r.hablando = false; });
    cabPintarReacciones();
  }
  cabCancelarReaccionPendiente();
  // En Safari/iPadOS sobre http:// de red local (origen no seguro), el navegador bloquea
  // getUserMedia/SpeechRecognition: avisamos la causa exacta sin abrir el teclado manual.
  if (!cabOrigenSeguro()) {
    const msg = 'HTTPS requerido para el micrófono en red local (usa iniciar-prueba.bat --https o el texto manual).';
    if (alEstado) alEstado(msg);
    if (typeof aeroAviso === 'function') aeroAviso('Micrófono', 'HTTPS requerido en red local', 4500);
    return false;
  }
  // Reutiliza el chime de cabina existente al abrir el canal de PA
  cabAsegurarAudio();
  const SR = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition);
  if (SR) {
    const rec = new SR();
    rec.lang = cabLangVoz(l);
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    cabRec = rec;
    cabEscuchando = true;
    cabSincronizarMicUI();
    cabCampana(1, () => {});
    if (alEstado) alEstado('Escuchando (' + l.toUpperCase() + ')…');
    rec.onresult = e => {
      const res = e && e.results && e.results[0] && e.results[0][0];
      const txt = res && res.transcript ? res.transcript.trim() : '';
      if (txt && alTexto) alTexto(txt);
    };
    rec.onerror = err => {
      cabEscuchando = false;
      cabSincronizarMicUI();
      const perm = err && (err.error === 'not-allowed' || err.error === 'service-not-allowed');
      if (alEstado) alEstado(perm ? 'Permiso de micrófono denegado; usa el texto manual.' : 'No se pudo capturar el audio; usa el texto manual.');
    };
    rec.onend = () => {
      cabEscuchando = false;
      cabSincronizarMicUI();
      cabClick(() => {});
      if (alEstado) alEstado('');
    };
    try {
      rec.start();
      return true;
    } catch (e) {
      cabEscuchando = false;
      cabSincronizarMicUI();
      if (alEstado) alEstado('No se pudo iniciar el micrófono; usa el texto manual.');
      return false;
    }
  }
  if (cabSoportaGrabacion()) {
    cabCancelarEnvio = false;
    cabEscuchando = true;
    cabSincronizarMicUI();
    cabCampana(1, () => {});
    if (alEstado) alEstado('Grabando (' + l.toUpperCase() + ')… envía al callar o toca para enviar');
    navigator.mediaDevices.getUserMedia({ audio: true }).then(stream => {
      cabMediaStream = stream;
      const chunks = [];
      const mr = new MediaRecorder(stream);
      cabMediaRec = mr;
      mr.ondataavailable = ev => { if (ev.data && ev.data.size) chunks.push(ev.data); };
      mr.onstop = () => {
        cabLimpiarVad();
        cabEscuchando = false;
        cabSincronizarMicUI();
        if (cabMediaStream) {
          try { cabMediaStream.getTracks().forEach(t => t.stop()); } catch (e) {}
          cabMediaStream = null;
        }
        if (cabCancelarEnvio) {
          cabCancelarEnvio = false;
          if (alEstado) alEstado('');
          return;
        }
        const blob = new Blob(chunks, { type: mr.mimeType || 'audio/webm' });
        if (alEstado) alEstado('Transcribiendo…');
        cabEnviarStt(blob, l).then(d => {
          if (d && d.ok && d.texto) {
            if (alTexto) alTexto(d.texto);
          } else {
            const motivo = (d && d.motivo) || 'STT no configurado; usa el texto manual.';
            if (alEstado) alEstado(motivo);
            if (typeof aeroAviso === 'function') aeroAviso('Micrófono · STT', motivo, 4500);
          }
        });
      };
      mr.start();
      // VAD automático: si el usuario ya habló y luego calla ~1.7 s, detiene con clic y envía solo
      cabIniciarVad(stream, () => {
        if (cabMediaRec === mr && mr.state !== 'inactive') {
          cabClick(() => {});
          try { mr.stop(); } catch (e) {}
        }
      });
    }).catch(err => {
      cabLimpiarVad();
      cabEscuchando = false;
      cabSincronizarMicUI();
      const perm = err && (err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError');
      const motivo = perm ? 'Permiso de micrófono denegado; habilítalo en Safari o usa el texto manual.'
        : 'No se pudo abrir el micrófono; usa el texto manual.';
      if (alEstado) alEstado(motivo);
      if (typeof aeroAviso === 'function') aeroAviso('Micrófono', motivo, 4500);
    });
    return true;
  }
  if (alEstado) alEstado('Voz no disponible en este navegador; usa el texto manual.');
  return false;
}

(function cabEnganchar() {
  const b = document.getElementById('btn-anuncios');
  if (b) {
    b.classList.toggle('on', cabPrendido);
    b.addEventListener('click', () => {
      cabPrendido = !cabPrendido;
      b.classList.toggle('on', cabPrendido);
      try { localStorage.setItem('cabina.anuncios', cabPrendido ? '1' : '0'); } catch (e) {}
      if (cabPrendido) {
        cabDesbloquear('Anuncios de cabina activados');
        cabArrancar();
      } else {
        cabParar();
        aeroAviso('Anuncios', 'Apagados', 2500);
      }
    });
  }
  const sub = document.getElementById('aero-aviso');
  if (sub) sub.addEventListener('click', () => { if (cabHablando) cabCallar(); else aeroAviso(null); });   // tocar el globito lo corta
  const oir = document.querySelector('#cab-body .cab-oir');
  if (oir) oir.addEventListener('click', e => {
    const x = e.target.closest && e.target.closest('[data-oir]');
    if (x) cabProbar(x.dataset.oir);
  });
  const man = document.getElementById('cab-manual');
  if (man) {
    let datos = null;
    const pintar = d => { if (d && d.ok) { datos = d; man.innerHTML = cabHtmlManual(d); } };
    const guardar = cambio => fetch('/api/cabina/manual', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.assign({ aerolinea: datos.aerolinea || '', idioma: datos.idioma || '' }, cambio)) })
      .then(r => r.json()).then(pintar).catch(() => {});
    document.addEventListener('aero-pestana', e => {
      if (e.detail === 'anuncios') fetch('/api/cabina/manual').then(r => r.json()).then(pintar).catch(() => {});
    });
    man.addEventListener('change', e => { if (e.target.id === 'cab-aero' && datos) guardar({ aerolinea: e.target.value }); });
    man.addEventListener('click', e => {
      const x = e.target.closest && e.target.closest('[data-idioma]');
      if (x && datos) guardar({ idioma: x.dataset.idioma });
    });
  }
  const vozBox = document.getElementById('cab-voz');
  const micExt = document.getElementById('aero-mic-btn');
  if (vozBox || micExt) {
    let estadoVoz = '';
    const pintarVoz = () => {
      if (vozBox) {
        // Mostramos el botón del micrófono también si el origen no es seguro para explicar
        // al tocarlo que se requiere HTTPS (sin abrir el teclado del input manual).
        vozBox.innerHTML = cabHtmlVoz(cabSoportaVoz() || cabSoportaGrabacion() || !cabOrigenSeguro(), cabEscuchando, estadoVoz, cabVozModo, cabVozLang);
      }
      cabSincronizarMicUI();
    };
    const resumenVoz = d => {
      if (!d || !d.ok) return '';
      const f = d.fuente === 'ia' ? ('IA' + (d.proveedor ? ' · ' + d.proveedor : '')) : 'local';
      const dh = (d.delta_humor > 0 ? '+' : '') + (d.delta_humor || 0);
      return 'Enviado · ' + d.intencion + ' (' + f + ', ' + dh + ')';
    };
    const togglePa = () => {
      // Evitar que el input manual robe foco y abra el teclado en iPadOS
      try { if (document.activeElement && document.activeElement.blur) document.activeElement.blur(); } catch (err) {}
      if (cabEscuchando) {
        const eraGrab = !!(cabMediaRec && cabMediaRec.state !== 'inactive');
        cabDetenerMic();
        estadoVoz = eraGrab ? 'Transcribiendo…' : '';
        pintarVoz();
      } else {
        cabIniciarMic(
          txt => {
            estadoVoz = 'Enviando…';
            pintarVoz();
            cabEnviarVoz(txt, cabVozModo).then(d => {
              estadoVoz = resumenVoz(d);
              pintarVoz();
            });
          },
          est => { estadoVoz = est; pintarVoz(); },
          cabVozLang
        );
      }
    };
    const enviarInput = () => {
      if (!vozBox) return;
      const inp = vozBox.querySelector('#cab-voz-txt');
      if (!inp || !inp.value.trim()) return;
      const txt = inp.value.trim();
      inp.value = '';
      estadoVoz = 'Enviando…';
      pintarVoz();
      cabEnviarVoz(txt, cabVozModo).then(d => {
        estadoVoz = resumenVoz(d);
        pintarVoz();
      });
    };
    pintarVoz();
    document.addEventListener('aero-pestana', e => { if (e.detail === 'anuncios') pintarVoz(); });
    if (micExt) micExt.addEventListener('click', togglePa);
    if (vozBox) {
      vozBox.addEventListener('click', e => {
        const vl = e.target.closest && e.target.closest('[data-cab-voz-lang]');
        if (vl) {
          cabVozLang = vl.dataset.cabVozLang === 'en' ? 'en' : 'es';
          try { localStorage.setItem('cabina.voz_lang', cabVozLang); } catch (err) {}
          pintarVoz();
          return;
        }
        const vm = e.target.closest && e.target.closest('[data-cab-voz-modo]');
        if (vm) {
          cabVozModo = vm.dataset.cabVozModo === 'ia' ? 'ia' : 'local';
          try { localStorage.setItem('cabina.voz_modo', cabVozModo); } catch (err) {}
          pintarVoz();
          return;
        }
        const vi = e.target.closest && e.target.closest('[data-cab-int]');
        if (vi) {
          const val = vi.dataset.cabInt;
          if (val === 'suave' || val === 'realista' || val === 'dramatico') {
            cabIntensidad = val;
            try { localStorage.setItem('cabina.intensidad', cabIntensidad); } catch (err) {}
            pintarVoz();
          }
          return;
        }
        const vt = e.target.closest && e.target.closest('[data-cab-tono]');
        if (vt) {
          cabCambiarTono(vt.dataset.cabTono).then(() => pintarVoz());
          return;
        }
        const vb = e.target.closest && e.target.closest('[data-cab-brief]');
        if (vb) {
          const val = vb.dataset.cabBrief;
          cabBriefTipo = (val === 'salida' || val === 'aproximacion') ? val : null;
          pintarVoz();
          return;
        }
        if (e.target.closest && e.target.closest('[data-cab-mute]')) { cabPanicMute(); return; }
        if (e.target.closest && e.target.closest('[data-cab-desembarcar]')) { cabForzarDesembarque(); return; }
        const trAv = e.target.closest && e.target.closest('[data-cab-tr-avanzar]');
        if (trAv) {
          const fuelEl = document.getElementById('cab-tr-fuel');
          const listas = {};
          vozBox.querySelectorAll('[data-cab-tr-check]').forEach(cb => { listas[cb.dataset.cabTrCheck] = !!cb.checked; });
          const fuelVal = fuelEl && fuelEl.value !== '' ? Number(fuelEl.value) : undefined;
          cabAvanzarTurnaround(trAv.dataset.cabTrAvanzar, {
            combustible_objetivo_kg: isFinite(fuelVal) ? fuelVal : undefined,
            listas_verificacion: listas,
          }).then(() => pintarVoz());
          return;
        }
        if (e.target.closest && e.target.closest('[data-cab-tr-despachar]')) {
          cabDespacharTurnaround().then(() => pintarVoz());
          return;
        }
        if (e.target.closest && e.target.closest('[data-cab-tr-cerrar]')) {
          cabTurnaroundOcultoClave = cabTurnaroundClave(cabTurnaroundEstado);
          cabTurnaroundEstado = null;
          pintarVoz();
          return;
        }
        if (e.target.closest && e.target.closest('[data-cab-tr-nuevo-dia]')) {
          if (typeof aeroPestana === 'function') aeroPestana('viaje');
          return;
        }
        if (e.target.closest && e.target.closest('[data-cab-enviar]')) { enviarInput(); return; }
        if (e.target.closest && e.target.closest('[data-cab-mic]')) { togglePa(); }
      });
      vozBox.addEventListener('keydown', e => {
        if (e.key === 'Enter' && e.target && e.target.id === 'cab-voz-txt') {
          e.preventDefault();
          enviarInput();
        }
      });
    }
    // Al cerrar el modal, detener grabación, cancelar reacción pendiente, reanudar TTL y limpiar timers/AudioContext
    const limpiarAlCerrar = () => {
      cabCancelarReaccionPendiente();
      cabPausarReacciones(false);
      if (cabEscuchando || cabVadTimer != null || cabVadAudio) {
        cabDetenerMic(true);
        estadoVoz = '';
        pintarVoz();
      }
    };
    const aeroBtn = document.getElementById('aero-btn');
    if (aeroBtn) aeroBtn.addEventListener('click', () => {
      const m = document.getElementById('aero-modal');
      cabPausarReacciones(!!(m && !m.classList.contains('hidden')));
    });
    const reacBox = document.getElementById('aero-reacciones');
    if (reacBox) {
      reacBox.addEventListener('pointerenter', () => cabPausarReacciones(true));
      reacBox.addEventListener('pointerleave', () => cabPausarReacciones(false));
      reacBox.addEventListener('touchstart', () => cabPausarReacciones(true), { passive: true });
    }
    const aeroClose = document.getElementById('aero-close');
    if (aeroClose) aeroClose.addEventListener('click', limpiarAlCerrar);
    const aeroModal = document.getElementById('aero-modal');
    if (aeroModal) aeroModal.addEventListener('click', e => {
      if (e.target === aeroModal) limpiarAlCerrar();
    });
    document.addEventListener('aero-cerrar', limpiarAlCerrar);
  }
  if (cabPrendido) {
    cabArrancar();
    // Quedó prendido de antes: el primer toque en la pantalla desbloquea el sonido
    const unaVez = () => {
      document.removeEventListener('touchend', unaVez, true);
      document.removeEventListener('click', unaVez, true);
      if (!cabDesbloqueado) { cabDesbloquear(); cabSiguiente(); }
    };
    document.addEventListener('touchend', unaVez, true);
    document.addEventListener('click', unaVez, true);
  }
  // Las voces de Safari llegan tarde
  try { window.speechSynthesis.addEventListener('voiceschanged', () => {}); } catch (e) {}
})();
