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

// Encendidos por defecto (2026-12-21, lo pidió el usuario): solo apagados si los apagó a mano
let cabPrendido = (() => { try { return localStorage.getItem('cabina.anuncios') !== '0'; } catch (e) { return true; } })();
let cabDesbloqueado = false;
let cabUltimoId = null;       // null = todavía no se sabe desde dónde (no repetir viejos)
let cabCola = [];             // anuncios por decir
let cabHablando = false;
let cabAudio = null;          // AudioContext para la campanita
let cabTimer = null;
let cabFuente = null;          // audio propio sonando (para cortarlo)
// Con la app abierta en dos pantallas habla una sola, la última que se tocó: lo decide el
// servidor (cabina.turno_de_voz). Las demás muestran el texto y se quedan calladas.
const cabPagina = Math.random().toString(36).slice(2) + Date.now().toString(36);
let cabMeToca = true;
let cabUltimoToque = null;

const CAB_MAX_EDAD = 120;     // s: un anuncio más viejo ya no tiene sentido (p. ej. a 4x)
const CAB_MAX_COLA = 2;       // a sim rate alto se juntan: solo quedan los últimos

// Sin pasajeros (una entrega) no hay anuncios: el que comenta es el copiloto
function cabQuienDice(a) { return a.quien === 'capitan' ? 'Capitán' : a.quien === 'copiloto' ? 'Copiloto' : 'Tripulación'; }
// Qué se muestra en el subtítulo
function cabTexto(a) {
  return cabQuienDice(a) + ' · ' + a.texto;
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

// ¿Este anuncio todavía va en esa fase? `fases` son las que permite el servidor (GUARDAS_ANUNCIOS): «ya pueden
// soltarse el cinturón» nace subiendo y sigue valiendo en crucero
function cabValeEn(a, fase) {
  return !a.invalidar_en_cambio_fase || !fase || !a.fase || a.fase === fase || (a.fases || []).includes(fase);
}

// Agrega los nuevos a la cola: descarta obsoletos, vencidos por ttl_ms/CAB_MAX_EDAD, fuera de fase
// y duplicados consecutivos con el mismo texto normalizado.
function cabEncolar(cola, nuevos, ahora, faseActual) {
  let ultTxt = cola.length ? cabNormalizarTts(cola[cola.length - 1].texto) : '';
  const frescos = [];
  (nuevos || []).forEach(a => {
    if (!a || a.obsoleto) return;
    if (!cabValeEn(a, faseActual)) return;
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

// La voz la hace el PC (/api/voz, voces de Windows): el navegador de VS Code se queda mudo con
// speechSynthesis (2026-12-22, "los bots no hablan"), y así además pasa por el efecto de radio.
// Si el PC no puede (404), habla el navegador como antes.
let cabVozPcNo = 0;          // hasta cuándo no volver a intentarlo (ms)
let cabVozGen = 0;           // sube al callar: lo que se estaba bajando ya no suena
const CAB_VOZ_PC = { capitan: { genero: 'Male', tono: 0.9, ritmo: 1 }, copiloto: { genero: 'Male', tono: 1, ritmo: 0.95 },
  tripulacion: { genero: 'Female', tono: 1.05, ritmo: 1 } };

function cabVozPc(texto, lang, voz, op, siFalla, fin) {
  if (!cabAudio || Date.now() < cabVozPcNo) { siFalla(); return; }
  const pide = fetch('/api/voz', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(Object.assign({ texto, lang }, voz)) });
  cabSonarRespuesta(pide, op, () => { cabVozPcNo = Date.now() + 60000; siFalla(); }, fin);
}

function cabDecir(texto, lang, quien, fin) {
  const limpio = cabNormalizarTts(texto);
  if (!limpio) { fin(); return; }
  const voz = Object.assign({}, CAB_VOZ_PC[quien] || CAB_VOZ_PC.tripulacion);
  if (quien === 'copiloto' && copQuien && copQuien.voz) voz.genero = copQuien.voz;   // Mónica no habla como Raúl
  cabVozPc(limpio, lang, voz, { radio: quien !== 'copiloto' },
    () => cabDecirNavegador(limpio, lang, quien, fin), fin);
}

function cabDecirNavegador(limpio, lang, quien, fin) {
  const ss = window.speechSynthesis;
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
  q: 0.55,          // ancho de banda: más alto = más "telefónico"
  saturacion: 4,    // 0 = limpio; con 12 a veces no se entendía lo que decían (2026-12-23)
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
// Presets DSP de altavoz de cabina (de static/vista/datos/audio_cabina.json). Se cargan en vivo
// desde ese JSON al abrir la página; estos 6 quedan como respaldo inmediato si aún no llegó.
const CAB_PA_PRESETS = {
  moderno_digital: { highpassHz: 320, lowpassHz: 3600, midBoostHz: 1800, midGainDb: 4.5, compresionThresholdDb: -22, compresionRatio: 6, distorsion: 0.08, reverbCabina: 0.18, ruidoEstatica: 0.015 },
  lujo_widebody: { highpassHz: 260, lowpassHz: 4400, midBoostHz: 1600, midGainDb: 3.0, compresionThresholdDb: -20, compresionRatio: 4.5, distorsion: 0.04, reverbCabina: 0.22, ruidoEstatica: 0.008 },
  airbus_clasico: { highpassHz: 360, lowpassHz: 3300, midBoostHz: 1900, midGainDb: 5.5, compresionThresholdDb: -24, compresionRatio: 7, distorsion: 0.11, reverbCabina: 0.19, ruidoEstatica: 0.02 },
  boeing_clasico: { highpassHz: 350, lowpassHz: 3400, midBoostHz: 1750, midGainDb: 5.0, compresionThresholdDb: -24, compresionRatio: 6.5, distorsion: 0.12, reverbCabina: 0.2, ruidoEstatica: 0.022 },
  turboprop_regional: { highpassHz: 420, lowpassHz: 3000, midBoostHz: 2100, midGainDb: 6.5, compresionThresholdDb: -26, compresionRatio: 8, distorsion: 0.16, reverbCabina: 0.12, ruidoEstatica: 0.032 },
  retro_analogico: { highpassHz: 450, lowpassHz: 2800, midBoostHz: 2000, midGainDb: 7.5, compresionThresholdDb: -28, compresionRatio: 9, distorsion: 0.22, reverbCabina: 0.15, ruidoEstatica: 0.045 },
};
const CAB_PA_ALIAS_AERO = {
  latam: 'latam_colombia', jetsmart: 'jetsmart_colombia', clic: 'clic_air',
  american: 'american_airlines', delta: 'delta_air_lines', united: 'united_airlines',
  copa: 'copa_airlines', tap: 'tap_air_portugal', spirit: 'spirit_airlines',
  alaska: 'alaska_airlines', southwest: 'southwest_airlines',
};
let cabAudioBd = null;
if (typeof fetch === 'function' && typeof window !== 'undefined' && window.location && /^https?:/.test(window.location.protocol)) {
  fetch('/static/vista/datos/audio_cabina.json').then(r => (r && r.ok ? r.json() : null)).then(d => {
    if (d && d.filtrosPA) cabAudioBd = d;
  }).catch(() => {});
}

// Elige el preset DSP de PA según el avión activo y la aerolínea (lógica pura, sin tocar diálogos)
function cabElegirFiltroPA(tipoAvion, slugAero, bd) {
  const presets = (bd && bd.filtrosPA) || CAB_PA_PRESETS;
  const t = String(tipoAvion || '').trim().toUpperCase();
  const s0 = String(slugAero || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
  const s = CAB_PA_ALIAS_AERO[s0] || s0;
  let clave = null;
  if (/^AT[47]|ATR|DH8|Q400/.test(t)) clave = 'turboprop_regional';
  if (!clave && bd && bd.overridesAerolinea) {
    const ov = bd.overridesAerolinea[s] || bd.overridesAerolinea[s0];
    if (ov && ov.filtroPA && presets[ov.filtroPA]) clave = ov.filtroPA;
  }
  if (!clave && bd && bd.aviones) {
    const al = bd.aliasAviones && (bd.aliasAviones[tipoAvion] || bd.aliasAviones[t]);
    const av = (al && bd.aviones[al]) || bd.aviones[t.toLowerCase()];
    if (av && av.filtroPA && presets[av.filtroPA]) clave = av.filtroPA;
  }
  if (!clave) {
    if (/^B78|^A35|^A38|^B77/.test(t)) clave = 'lujo_widebody';
    else if (/^A(19|20|21|03)N|^A22|^B3[789]M|^E1[79]|^E75/.test(t)) clave = 'moderno_digital';
    else if (/^A3[1234]/.test(t)) clave = 'airbus_clasico';
    else if (/^B7[3456]/.test(t)) clave = 'boeing_clasico';
    else if (/^B7[02]|^MD8|^DC9/.test(t)) clave = 'retro_analogico';
    else clave = 'moderno_digital';
  }
  return Object.assign({ nombre: clave }, CAB_PA_PRESETS[clave] || CAB_PA_PRESETS.moderno_digital, presets[clave] || {});
}
function cabFiltroActual() {
  const tipo = (typeof lastState !== 'undefined' && lastState && (lastState.ac_icao || lastState.aircraft)) || '';
  const slug = (typeof dspDatos !== 'undefined' && dspDatos && dspDatos.estado && dspDatos.estado.aerolinea)
    || (typeof dspAerolinea !== 'undefined' && dspAerolinea) || '';
  return cabElegirFiltroPA(tipo, slug, cabAudioBd);
}

// Devuelve el nodo de entrada de la cadena PA (pasa-altos -> pasa-bajos -> realce de medios ->
// saturación suave -> compresor -> reflexión corta de cabina -> salida); sin el efecto, salida directa.
function cabCadenaRadio(ctx, preset) {
  if (!CAB_RADIO.activo) return ctx.destination;
  const p = preset || cabFiltroActual();
  const hp = ctx.createBiquadFilter();
  hp.type = 'highpass'; hp.frequency.value = p.highpassHz || 320; hp.Q.value = 0.7;
  const lp = ctx.createBiquadFilter();
  lp.type = 'lowpass'; lp.frequency.value = p.lowpassHz || 3600; lp.Q.value = 0.7;
  const mid = ctx.createBiquadFilter();
  mid.type = 'peaking'; mid.frequency.value = p.midBoostHz || CAB_RADIO.centro; mid.Q.value = 1.1; mid.gain.value = p.midGainDb || 4.5;
  const ws = ctx.createWaveShaper();
  // Tope suave para que nunca se pierda claridad (lección de 2026-12-23)
  ws.curve = cabCurva(Math.min(6, (p.distorsion != null ? p.distorsion * 32 : CAB_RADIO.saturacion))); ws.oversample = '2x';
  const comp = ctx.createDynamicsCompressor();
  comp.threshold.value = p.compresionThresholdDb || -22; comp.knee.value = 10; comp.ratio.value = p.compresionRatio || 6;
  comp.attack.value = 0.003; comp.release.value = 0.2;
  const sube = ctx.createGain();
  sube.gain.value = 1.25;
  hp.connect(lp); lp.connect(mid); mid.connect(ws); ws.connect(comp); comp.connect(sube); sube.connect(ctx.destination);
  if (p.reverbCabina > 0.02 && typeof ctx.createDelay === 'function') {
    const del = ctx.createDelay(0.1), rlp = ctx.createBiquadFilter(), rg = ctx.createGain();
    del.delayTime.value = 0.028;
    rlp.type = 'lowpass'; rlp.frequency.value = 1800;
    rg.gain.value = Math.min(0.16, p.reverbCabina * 0.22);
    comp.connect(del); del.connect(rlp); rlp.connect(rg); rg.connect(ctx.destination);
  }
  return hp;
}
// Ruido de fondo de la radio (blanco filtrado), mientras suena la locución. Devuelve la
// función que lo apaga.
let cabRuidoBuf = null;
function cabRuido(ctx) {
  if (!CAB_RADIO.activo || !CAB_RADIO.ruido || !ctx) return () => {};
  try {
    const p = cabFiltroActual();
    const vol = Math.min(0.025, p.ruidoEstatica != null ? p.ruidoEstatica * 0.7 : CAB_RADIO.ruido);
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
    g.gain.setTargetAtTime(vol, ctx.currentTime, 0.05);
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
  cabSonarRespuesta(fetch(url), { radio: true }, siFalla, fin);
}
// op: {radio: pasa por el intercomunicador, volumen}
function cabSonarRespuesta(pide, op, siFalla, fin) {
  const gen = cabVozGen;
  let listo = false;
  const terminar = () => { if (!listo) { listo = true; if (gen === cabVozGen) fin(); } };
  cabAsegurarAudio();
  pide.then(r => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
    .then(b => new Promise((ok, mal) => cabAudio.decodeAudioData(b, ok, mal)))
    .then(buf => {
      if (gen !== cabVozGen) return;            // lo callaron mientras se bajaba
      const src = cabAudio.createBufferSource(), g = cabAudio.createGain();
      g.gain.value = op.volumen == null ? 1 : op.volumen;
      src.buffer = buf; src.connect(g);
      g.connect(op.radio ? cabCadenaRadio(cabAudio) : cabAudio.destination);
      src.onended = terminar;
      // Una sola voz a la vez. Y si no avisó el final, se para: con el audio del iPad dormido las
      // voces quedaban esperando y al despertar sonaban todas juntas (las «voces dobles»).
      const parar = () => { try { src.stop(); } catch (e) {} };
      if (cabFuente) { try { cabFuente.stop(); } catch (e) {} }
      cabFuente = src;
      setTimeout(() => { if (!listo) { parar(); terminar(); } }, buf.duration * 1000 + 2000);
      src.start();
    })
    .catch(() => { if (!listo) { listo = true; if (gen === cabVozGen) siFalla(); } });
}
// Corta la voz que suene, venga del PC, de un archivo o del navegador. Y el ruidito de la radio que la
// acompaña: solo se apagaba al terminar de hablar, y al callarla quedaba sonando para siempre
let cabRuidoApagar = null;
function cabApagarRuido() { const f = cabRuidoApagar; cabRuidoApagar = null; if (f) f(); }
function cabCortarVoz() {
  cabVozGen += 1;
  cabApagarRuido();
  try { window.speechSynthesis && window.speechSynthesis.cancel(); } catch (e) {}
  try { if (cabFuente) cabFuente.stop(); } catch (e) {}
  cabFuente = null;
  cabPaxHablando = false;      // al callarlo no avisa que terminó, y los anuncios lo esperarían siempre
}

function cabSubtitulo(a) {
  if (!a) { aeroAviso(null); return; }
  aeroAviso(cabQuienDice(a), a.texto, 0);
}

let cabDiciendo = null;          // el anuncio que suena ahora
// Lo que se está diciendo ya es de otro momento y espera algo que no puede esperar: se corta, como cuando la
// cabina de mando toma los altavoces. Si no, a x4 la demostración de seguridad seguía en plena carrera, y
// «preparados para el despegue» se vencía en la cola sin que nadie lo oyera (2026-12-24)
function cabCeder() {
  if (!cabDiciendo || cabValeEn(cabDiciendo, cabFaseActual) || !cabCola.some(a => (a.prioridad || 0) >= 2)) return;
  cabDiciendo = null;
  cabCortarVoz();
  const gen = cabVozGen;
  cabClick(() => {
    if (gen !== cabVozGen) return;          // lo callaron todo mientras sonaba el clic
    cabHablando = false;
    cabSubtitulo(null);
    cabSiguiente();
  });
}

function cabSiguiente() {
  // Si habla un pasajero, el anuncio espera: cabHablarPasajero llama de nuevo al terminar
  if (cabHablando || cabPaxHablando || !cabCola.length || !cabDesbloqueado || cabMute) return;
  const a = cabCola.shift();
  if (!cabMeToca) {              // lo está diciendo la otra pantalla: aquí solo el texto
    aeroAviso(cabQuienDice(a), a.texto, 8000);
    cabSiguiente();
    return;
  }
  cabHablando = true;
  cabDiciendo = a;
  cabSubtitulo(a);
  const gen = cabVozGen;
  const fin = () => {
    if (gen !== cabVozGen) return;          // lo cortaron: su final atrasado no suelta el turno del que habla ahora
    cabDiciendo = null;
    cabApagarRuido();
    // Clic de micrófono cuando ya se cortó el ruido, y después el siguiente anuncio
    setTimeout(() => cabClick(() => {
      if (gen !== cabVozGen) return;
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
    if (gen !== cabVozGen) return;      // lo callaron durante la campanita: ya puede estar hablando otro
    cabApagarRuido();
    cabRuidoApagar = cabRuido(cabAudio);   // el ruido de la radio, solo mientras habla
    return a.audio ? cabReproducir(a.audio, voz, fin) : voz();
  });
}

function cabCallar() {
  cabCola = [];
  cabDiciendo = null;
  if (typeof copCallar === 'function') copCallar();     // si era el copiloto, que su final atrasado no suelte el turno de otro
  cabCortarVoz();
  cabHablando = false;
  cabSubtitulo(null);
}

// ---- Pedir al servidor ----
let cabFaseActual = null;
function cabCambiarFase(nuevaFase) {
  if (!nuevaFase || nuevaFase === cabFaseActual) return;
  const previa = cabFaseActual;
  cabFaseActual = nuevaFase;
  if (typeof aeroAlCambiarFase === 'function') aeroAlCambiarFase();   // el panel muestra el momento nuevo
  // Invalida anuncios de cabCola marcados como dependientes de fase previa
  cabCola = cabCola.filter(a => cabValeEn(a, nuevaFase));
  cabCeder();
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
// El reloj de 2,5 s no larga otro pedido si el anterior sigue en el aire: en Wi-Fi lenta se
// apilaban y ocupaban las conexiones que necesitan los botones (la app parecía trabada).
let cabPedirEnCurso = false;
let cabEnRepeticion = false;
function cabPedir() {
  const seq = ++cabPedirSeq;
  cabPedirEnCurso = true;
  const qs = [];
  if (cabUltimoId != null) qs.push('desde=' + cabUltimoId);
  if (typeof paxUltimoCom !== 'undefined' && paxUltimoCom != null) qs.push('desde_com=' + paxUltimoCom);
  qs.push('pagina=' + cabPagina, 'voz=' + (cabPrendido && cabDesbloqueado && !cabMute ? 1 : 0));
  if (cabUltimoToque != null) qs.push('toque=' + ((Date.now() - cabUltimoToque) / 1000).toFixed(1));
  const url = '/api/cabina?' + qs.join('&');
  fetch(url).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) return null;
    return r.json();
  }).then(d => {
    if (!d) return;
    if (seq < cabPedirAplicado) return;   // respuesta vieja fuera de orden: descartar
    cabPedirAplicado = seq;
    cabMeToca = d.habla !== false;        // un servidor sin reiniciar no lo manda: habla como antes
    if (d.fase) cabCambiarFase(d.fase);
    if (d.pasajeros) {
      cabModoNocturno = !!d.pasajeros.modo_nocturno_silencio;
      cabModoRelax = !!d.pasajeros.modo_relax_crucero;
      if (d.pasajeros.desembarque && d.pasajeros.desembarque.completado && !cabTurnaroundEstado && typeof cabPedirTurnaround === 'function') {
        cabPedirTurnaround();
      }
      if (typeof paxProcesarDatos === 'function') paxProcesarDatos(d.pasajeros);
    }
    // Al entrar o salir de una repetición los números son de otro vuelo: se calla lo que quedaba y, de vuelta, los
    // anuncios que ya sonaron no se repiten
    if (!!d.repeticion !== cabEnRepeticion) {
      cabEnRepeticion = !!d.repeticion;
      cabCallar();
      cabUltimoId = cabEnRepeticion ? 0 : d.ultimo_id;
      if (!cabEnRepeticion) return;
    }
    if (cabUltimoId == null) { cabUltimoId = d.ultimo_id; return; }   // los viejos no
    if (d.ultimo_id < cabUltimoId) cabUltimoId = 0;                    // reinició el server
    // Dos pedidos a la vez traen el mismo anuncio: el segundo ya no lo encola de nuevo
    if (d.anuncios) d.anuncios = d.anuncios.filter(a => !(a.id <= cabUltimoId));
    if (d.anuncios && d.anuncios.length) {
      cabUltimoId = d.anuncios[d.anuncios.length - 1].id;
      if (typeof aeroPin === 'function') d.anuncios.forEach(a => aeroPin('anuncio', a.texto));   // pasajeros.js
      cabCola = cabEncolar(cabCola, d.anuncios, d.ahora, d.fase || cabFaseActual);
      cabCeder();
      cabSiguiente();
    }
  }).catch(() => {}).finally(() => { cabPedirEnCurso = false; });
}

function cabArrancar() {
  if (cabTimer) return;
  cabUltimoId = null;
  cabPedir();
  cabTimer = setInterval(() => { if (!cabPedirEnCurso) cabPedir(); }, 2500);
}
function cabParar() {
  if (cabTimer) clearInterval(cabTimer);
  cabTimer = null;
  cabCallar();
}

// En iPad, para que suene aunque el botón de silencio esté puesto (como un video). Mientras se
// graba tiene que quedar en automático o Safari no abre el micrófono.
function cabSesionAudio(tipo) {
  try { if (navigator.audioSession) navigator.audioSession.type = tipo; } catch (e) {}
}

// Dentro de un toque: crea/reanuda el audio y dice algo corto (Safari lo exige)
function cabDesbloquear(aviso) {
  if (!cabEscuchando) cabSesionAudio('playback');
  cabAsegurarAudio();
  if (!cabDesbloqueado) {      // una sola vez: cada frase vacía ocupa la cola de voz del navegador
    try {
      const u = new SpeechSynthesisUtterance(' ');
      u.volume = 0;
      window.speechSynthesis.speak(u);
    } catch (e) {}
  }
  cabDesbloqueado = true;
  if (aviso) cabDecir(aviso, 'es-MX', 'tripulacion', () => {});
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
let cabMicPc = false;          // está oyendo el micrófono del PC (/api/oir)
let cabMicSinStt = false;      // el servidor no transcribe (501): queda el reconocimiento del navegador
let cabMicTurno = 0;           // cada vez que se abre o se cierra: lo que llega tarde se descarta
let cabMicLimite = null;       // setTimeout que lo cierra solo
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
const CAB_MIC_MAX_MS = 40000;       // un anuncio largo del capitán; nada se queda grabando para siempre
const CAB_MIC_PERMISO_MS = 12000;   // sin respuesta al permiso del micrófono
const CAB_MIC_SIN_VOZ_MS = 8000;    // nadie habló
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
  if (cabMute || cabEscuchando || !cabAudio || !cabMeToca) return false;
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
  if (cabMute || cabEscuchando || cabHablando || cabPaxHablando || !cabPrendido || !cabDesbloqueado || !cabMeToca) {
    if (fin) fin();
    return false;
  }
  const limpio = cabNormalizarTts(item.texto);
  if (!limpio) { if (fin) fin(); return false; }
  const perf = cabPerfilVozPasajero(item.asiento, item.personalidad, item.genero);
  const lang = cabVozLang === 'en' ? 'en-US' : 'es-MX';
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
    setTimeout(cabSiguiente, 300);   // el anuncio que lo estaba esperando
  };
  const conNavegador = () => {
    const ss = typeof window !== 'undefined' && window.speechSynthesis;
    if (!ss || typeof SpeechSynthesisUtterance === 'undefined') { terminar(); return; }
    const u = new SpeechSynthesisUtterance(limpio);
    u.lang = lang;
    const v = cabVoz(ss.getVoices(), lang);
    if (v) u.voice = v;
    u.pitch = perf.pitch; u.rate = perf.rate; u.volume = perf.volume;
    u.onend = terminar; u.onerror = terminar;
    setTimeout(terminar, 2500 + limpio.length * 80);
    ss.speak(u);
  };
  cabVozPc(limpio, lang, { genero: item.genero === 'M' ? 'Male' : 'Female', tono: perf.pitch, ritmo: perf.rate },
    { radio: false, volumen: perf.volume }, conNavegador, terminar);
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
  return lista.map(r => { const q = aeroTono(r.titulo, r.asiento); return (
    '<div class="aero-reac-item glass' + (r.tono === 'mal' ? ' mal' : ' bien')
    + (r.hablando ? ' hablando' : '')
    + (q === null ? '' : ' quien" style="--qh:' + q) + '" data-reac-id="' + r.id + '">'
    + (r.titulo ? '<small>' + (r.hablando ? '🔊 ' : '') + dspEsc(r.titulo) + '</small>' : '')
    + '<div>' + dspEsc(r.texto) + '</div></div>'
  ); }).join('');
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
  // Prioridad: no solapar ni interrumpir anuncio activo (cabHablando), otro pasajero ni micrófono/VAD abierto (cabEscuchando)
  if (cabHablando || cabEscuchando || cabPaxHablando || !colaReacciones.length) return false;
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
    // 'interrupted' es de Safari: una llamada, Siri o cambiar de app
    if (cabAudio && (cabAudio.state === 'suspended' || cabAudio.state === 'interrupted')) cabAudio.resume();
  } catch (e) {}
}

function cabSincronizarMicUI() {
  // El copiloto usa este mismo micrófono: entonces se enciende su botón y no el de los pasajeros
  const delCopiloto = typeof copMic !== 'undefined' && copMic;
  if (typeof copPintarMic === 'function') copPintarMic();
  const on = !!cabEscuchando && !delCopiloto;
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
// El ruido de fondo es lo más bajo de los últimos ~2,5 s: con los motores del simulador sonando,
// el umbral fijo nunca oía silencio y el micrófono se quedaba escuchando.
function cabVadPaso(est, rms, ahora) {
  est.niveles = (est.niveles || []).concat(rms).slice(-25);
  est.pico = Math.max(est.pico || 0, rms);
  if (rms >= Math.max(CAB_VAD_UMBRAL, Math.min(0.2, Math.min(...est.niveles) * 2))) {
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

function cabIniciarVad(stream, alSilencio, alNadie) {
  cabLimpiarVad();
  const AC = typeof window !== 'undefined' && (window.AudioContext || window.webkitAudioContext);
  if (!AC || !stream) return false;
  try {
    // El audio que ya desbloqueó el toque: uno nuevo, creado después del permiso, nace suspendido
    // en Safari y solo mide ceros
    const propio = !(cabAudio && cabAudio.state === 'running' && typeof cabAudio.createMediaStreamSource === 'function');
    const ctx = propio ? new AC() : cabAudio;
    if (typeof ctx.createMediaStreamSource !== 'function' || typeof ctx.createAnalyser !== 'function') {
      if (propio) { try { ctx.close(); } catch (e) {} }
      return false;
    }
    const src = ctx.createMediaStreamSource(stream);
    const an = ctx.createAnalyser();
    an.fftSize = 512;
    src.connect(an);
    if (propio) {
      cabVadAudio = ctx;
      if (ctx.state === 'suspended') ctx.resume();
    }
    const t0 = Date.now();
    const buf = new Uint8Array(an.fftSize);
    const est = { hablo: false, silencioDesde: null };
    cabVadTimer = setInterval(() => {
      try {
        an.getByteTimeDomainData(buf);
        if (cabVadPaso(est, cabRms(buf), Date.now())) {
          cabLimpiarVad();
          if (alSilencio) alSilencio();
        } else if (alNadie && !est.hablo && ctx.state === 'running' && Date.now() - t0 > CAB_MIC_SIN_VOZ_MS) {
          cabLimpiarVad();
          alNadie(est.pico);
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

// Voz de la cabina (2026-12-21, lo pidió el usuario): nada que configurar. Solo Silenciar; el
// tono, la intensidad y el idioma quedan en lo normal, y el tipo de anuncio del capitán (brief de
// salida o de aproximación) sale de la fase (cabBriefAuto). Hablar es el botón de afuera
// (#aero-mic-btn); el texto queda solo de respaldo si el navegador no puede usar el micrófono.
function cabHtmlVoz(soporta, escuchando, estado, modo, lang) {
  let h = '<div class="cab-voz-fila"><div><b>Voz de la cabina</b><span>Automática: responde a lo que dices con el micrófono de arriba.</span></div>'
    + '<button type="button" id="cab-mute-btn" class="dsp-chip' + (cabMute ? ' on' : '')
    + '" aria-pressed="' + (cabMute ? 'true' : 'false') + '" data-cab-mute="1">'
    + (cabMute ? '🔇 Silenciado' : '🔊 Silenciar todo') + '</button></div>';
  if (estado) h += '<div class="cab-voz-estado">' + dspEsc(estado) + '</div>';
  if (!soporta) {
    h += '<div class="dsp-nota">Este navegador no soporta voz; escribe tu anuncio manualmente:</div>'
      + '<div class="cab-voz-manual"><input id="cab-voz-txt" type="text" maxlength="240" '
      + 'placeholder="Ej: Señores pasajeros, ligera turbulencia, abrochen cinturones…">'
      + '<button type="button" class="dsp-btn" data-cab-enviar="1">Anunciar</button></div>';
  }
  h += cabHtmlBriefFeedback(cabUltimoBrief);
  return h;
}

// Tipo de anuncio del capitán según la fase: en tierra antes de salir, brief de salida; bajando, de aproximación
function cabBriefAuto() {
  const f = typeof cabFaseActual !== 'undefined' ? cabFaseActual : null;
  if (f === null || f === 'puerta' || f === 'rodaje_salida') return 'salida';
  if (f === 'descenso' || f === 'aproximacion') return 'aproximacion';
  return null;
}

let cabUltimoComandoVoz = null;
let cabTurnaroundEstado = null;
let cabTurnaroundOcultoClave = null;
let cabTrUltimoFetchMs = 0;
let cabTrEnVuelo = false;
let cabTrError = null;

function cabTurnaroundClave(tr) {
  if (!tr || typeof tr !== 'object') return '';
  if (tr.clave) return String(tr.clave);
  return [tr.etapa || '', tr.fin_jornada ? '1' : '0'].join('|');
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

  let h = '<div class="aero-sec cab-turnaround" id="cab-turnaround"><div class="aero-sec-t">Turnaround y despacho'
    + (tr.fin_jornada && !esHermano ? '' : '<em>Etapa ' + (idxAct + 1) + ' de ' + etapas.length + '</em>') + '</div>';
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

  // 2026-12-21: rehecho en tarjeta (antes salía sin estilo): pasos numerados con progreso,
  // cuatro cifras, combustible con lo que falta cargar y los chequeos como chips
  h += '<ol class="cab-tr-pasos">';
  etapas.forEach((et, i) => {
    const cls = i < idxAct ? ' ok' : (i === idxAct ? ' on' : '');
    h += '<li class="cab-tr-paso' + cls + '" data-etapa="' + dspEsc(et) + '"><i>' + (i < idxAct ? '✓' : (i + 1)) + '</i><span>'
      + dspEsc(CAB_ETAPAS_TR_LABELS[et] || et) + '</span></li>';
  });
  h += '</ol>';

  const cifra = (tit, n) => '<div><small>' + tit + '</small><b>' + (n != null ? n : 0) + '</b></div>';
  h += '<div class="cab-tr-contadores">'
    + cifra('Bajan', pax.pasajeros_desembarcan) + cifra('Siguen', pax.pasajeros_conexion)
    + cifra('Suben', pax.pasajeros_embarcan_nuevos) + cifra('A bordo al salir', pax.total_manifiesto_siguiente)
    + '</div>';

  const delta = comb.delta_combustible_kg;
  const kg = n => Math.round(n).toLocaleString('es') + ' kg';
  const deltaTxt = delta == null ? 'N/D' : ((delta >= 0 ? '+' : '−') + kg(Math.abs(delta)));
  h += '<div class="cab-tr-comb"><label><small>Combustible para el tramo</small>'
    + '<span class="cab-tr-input"><input id="cab-tr-fuel" type="number" inputmode="numeric" value="' + (comb.combustible_objetivo_kg || 0) + '"><em>kg</em></span></label>'
    + '<div class="cab-tr-delta"><b class="' + (delta == null ? '' : delta >= 0 ? 'sube' : 'baja') + '">' + dspEsc(deltaTxt) + '</b><small>'
    + (delta == null ? '' : delta >= 0 ? 'por cargar' : 'de más a bordo')
    + (comb.peso_estimado_kg != null ? ' · peso ' + kg(comb.peso_estimado_kg) : '')
    + (comb.estimado ? ' · estimado' : '') + '</small></div></div>';

  h += '<div class="cab-tr-listas">';
  [['puertas_ok', 'Puertas'], ['combustible_ok', 'Combustible'], ['manifiesto_ok', 'Manifiesto'], ['meteorologia_ok', 'Meteorología']].forEach(([k, lbl]) => {
    h += '<label class="cab-tr-chk"><input type="checkbox" data-cab-tr-check="' + k + '"' + (lst[k] ? ' checked' : '') + '><span>' + lbl + '</span></label>';
  });
  h += '</div>';

  if (tr.advertencia) {
    h += '<div class="dsp-nota cab-tr-adv">' + dspEsc(tr.advertencia) + '</div>';
  }

  const sig = cabSiguienteEtapaTr(tr.etapa);
  const puedeDespachar = (tr.etapa === 'listo_despacho' || esHermano);
  h += '<div class="dsp-acciones cab-tr-acciones">';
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
  const tb = tipoBrief !== undefined ? tipoBrief : (cabBriefTipo || cabBriefAuto());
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
  // El nombre dice el formato: Safari graba mp4, y mandarlo como .webm hacía fallar la transcripción
  const ext = /mp4|m4a|aac/.test(blob.type || '') ? 'mp4' : (/ogg/.test(blob.type || '') ? 'ogg' : 'webm');
  fd.append('audio', blob, 'anuncio.' + ext);
  fd.append('lang', lang === 'en' ? 'en' : 'es');
  return fetch('/api/stt', { method: 'POST', body: fd })
    .then(r => r.json().then(d => Object.assign({ status: r.status }, d)))
    .catch(() => ({ ok: false, motivo: 'No se pudo transcribir el audio; usa el texto manual.' }));
}

function cabDetenerMic(cancelar) {
  const estabaActivo = cabEscuchando || (cabMediaRec && cabMediaRec.state !== 'inactive');
  cabCancelarEnvio = !!cancelar;
  cabLimpiarVad();
  if (cabMicLimite != null) { clearTimeout(cabMicLimite); cabMicLimite = null; }
  if (cabMicPc) {
    fetch('/api/oir/parar', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ descartar: !!cancelar }) }).catch(() => {});
    // Sin cancelar, el pedido sigue vivo: contesta con lo que alcanzó a oír
    if (!cancelar) return;
    cabMicPc = false;
  }
  if (cancelar || !cabMediaRec || cabMediaRec.state === 'inactive') cabMicTurno += 1;
  if (cancelar) cabCancelarReaccionPendiente();
  // Al cancelar se suelta cabRec: stop() todavía entrega lo que oyó, y con dos botones de
  // micrófono una pregunta al copiloto podía terminar dicha a los pasajeros (o al revés)
  if (cabRec) {
    const rec = cabRec;
    if (cancelar) cabRec = null;
    try { rec.stop(); } catch (e) {}
  }
  if (cabMediaRec && cancelar) cabMediaRec._descartado = true;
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

// VS Code (el usuario abre la app ahí) no le presta el micrófono a la página: oye el PC
function cabMicEsDelPc() {
  const ua = typeof navigator !== 'undefined' && navigator.userAgent, h = window.location && window.location.hostname;
  return typeof ua === 'string' && /Electron|Code\//.test(ua) && (h === 'localhost' || h === '127.0.0.1');
}

function cabIniciarMicPc(alTexto, alEstado, l) {
  const turno = ++cabMicTurno;
  cabMicPc = true;
  cabEscuchando = true;
  cabSincronizarMicUI();
  cabCampana(1, () => {});
  if (alEstado) alEstado('Escuchando (' + l.toUpperCase() + ')…');
  const cerrar = () => {
    cabMicPc = false;
    cabEscuchando = false;
    cabSincronizarMicUI();
    cabClick(() => {});
    if (colaReacciones.length && cabReacTurnoTimer == null && !cabHablando) cabProcesarColaReacciones();
  };
  fetch('/api/oir', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lang: l }) })
    .then(r => r.json().catch(() => null).then(d => ({ r, d }))).then(({ r, d }) => {
      if (turno !== cabMicTurno) return;
      cerrar();
      if (r.ok && d && d.ok && d.texto) { if (alEstado) alEstado(''); if (alTexto) alTexto(d.texto); return; }
      if (alEstado) alEstado((d && d.motivo) || 'Cierra y vuelve a abrir la app para usar el micrófono.');
    }).catch(() => {
      if (turno !== cabMicTurno) return;
      cerrar();
      if (alEstado) alEstado('Sin conexión con el servidor.');
    });
  return true;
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
    cabCortarVoz();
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
  if (cabMicEsDelPc()) return cabIniciarMicPc(alTexto, alEstado, l);
  // Primero grabar y que transcriba el servidor: el reconocimiento del navegador a veces no
  // contesta nunca. Queda para cuando no se puede grabar o el servidor no tiene clave.
  const SR = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition);
  if (SR && (cabMicSinStt || !cabSoportaGrabacion())) {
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
      if (cabRec !== rec) return;               // descartado: ver cabDetenerMic
      const res = e && e.results && e.results[0] && e.results[0][0];
      const txt = res && res.transcript ? res.transcript.trim() : '';
      if (txt && alTexto) alTexto(txt);
    };
    rec.onerror = err => {
      if (cabRec !== rec) return;
      cabEscuchando = false;
      cabSincronizarMicUI();
      const perm = err && (err.error === 'not-allowed' || err.error === 'service-not-allowed');
      if (alEstado) alEstado(perm ? 'Permiso de micrófono denegado; usa el texto manual.' : 'No se pudo capturar el audio; usa el texto manual.');
    };
    rec.onend = () => {
      if (cabRec !== rec) return;               // ya hay otro escuchando: no apagarlo
      cabEscuchando = false;
      cabSincronizarMicUI();
      cabClick(() => {});
      if (alEstado) alEstado('');
    };
    try {
      rec.start();
      cabMicLimite = setTimeout(() => {
        cabMicLimite = null;
        if (cabRec !== rec || !cabEscuchando) return;
        cabDetenerMic(true);
        if (alEstado) alEstado('No te oí. Prueba otra vez o escríbelo.');
      }, CAB_MIC_MAX_MS);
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
    cabSesionAudio('auto');
    const turno = ++cabMicTurno;
    const rendirse = motivo => { cabDetenerMic(true); if (alEstado) alEstado(motivo); };
    cabMicLimite = setTimeout(() => {
      if (turno === cabMicTurno) rendirse('El navegador no dio permiso para el micrófono. Acéptalo y toca otra vez.');
    }, CAB_MIC_PERMISO_MS);
    navigator.mediaDevices.getUserMedia({ audio: true }).then(stream => {
      if (turno !== cabMicTurno) {               // lo cerraron antes de que abriera: no grabar a escondidas
        stream.getTracks().forEach(t => t.stop());
        return;
      }
      clearTimeout(cabMicLimite);
      cabMediaStream = stream;
      const chunks = [];
      const mr = new MediaRecorder(stream);
      cabMediaRec = mr;
      mr.ondataavailable = ev => { if (ev.data && ev.data.size) chunks.push(ev.data); };
      mr.onstop = () => {
        cabSesionAudio('playback');
        if (mr._descartado) return;             // el que canceló ya dejó todo cerrado
        cabLimpiarVad();
        if (cabMicLimite != null) { clearTimeout(cabMicLimite); cabMicLimite = null; }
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
          if (d && d.status === 501) cabMicSinStt = true;
          if (d && d.ok && d.texto) {
            if (alEstado) alEstado('');
            if (alTexto) alTexto(d.texto);
          } else {
            const motivo = (d && d.motivo) || 'STT no configurado; usa el texto manual.';
            if (alEstado) alEstado(motivo);
            // El copiloto ya lo escribe en su panel
            if (typeof aeroAviso === 'function' && !(typeof copAbierto === 'function' && copAbierto())) aeroAviso('Micrófono · STT', motivo, 4500);
          }
        });
      };
      mr.start();
      cabMicLimite = setTimeout(() => {
        cabMicLimite = null;
        if (cabMediaRec === mr && mr.state !== 'inactive') { try { mr.stop(); } catch (e) {} }
      }, CAB_MIC_MAX_MS);
      // VAD automático: si el usuario ya habló y luego calla ~1.7 s, detiene con clic y envía solo
      cabIniciarVad(stream, () => {
        if (cabMediaRec === mr && mr.state !== 'inactive') {
          cabClick(() => {});
          try { mr.stop(); } catch (e) {}
        }
      }, pico => {
        if (cabMediaRec !== mr || mr.state === 'inactive') return;
        // Hubo sonido pero no se distinguió del fondo: que decida la transcripción
        if (pico >= CAB_VAD_UMBRAL) { try { mr.stop(); } catch (e) {} }
        else rendirse('No te oí. Revisa el micrófono y toca otra vez.');
      });
    }).catch(err => {
      if (turno !== cabMicTurno) return;
      if (cabMicLimite != null) { clearTimeout(cabMicLimite); cabMicLimite = null; }
      cabSesionAudio('playback');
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
      if (typeof copMic !== 'undefined' && copMic) { cabDetenerMic(true); copMic = false; }   // estaba con el copiloto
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
  ['touchend', 'click'].forEach(ev => document.addEventListener(ev, () => { cabUltimoToque = Date.now(); }, true));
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
