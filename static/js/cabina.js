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

// Agrega los nuevos a la cola: descarta los viejos y, si se amontonan, deja los últimos
function cabEncolar(cola, nuevos, ahora) {
  const frescos = nuevos.filter(a => ahora == null || ahora - a.t <= CAB_MAX_EDAD);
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
  if (!n || !cabAudio || !CAB_RADIO.sonidosAmbiente) { luego(); return; }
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
  if (!ss || typeof SpeechSynthesisUtterance === 'undefined') { fin(); return; }
  const u = new SpeechSynthesisUtterance(texto);
  u.lang = lang;
  const v = cabVoz(ss.getVoices(), lang);
  if (v) u.voice = v;
  u.rate = 0.97;
  u.pitch = quien === 'capitan' ? 0.9 : 1.08;
  let listo = false;
  const terminar = () => { if (!listo) { listo = true; fin(); } };
  u.onend = terminar; u.onerror = terminar;
  // Safari a veces no avisa el final: por las dudas, según el largo del texto
  setTimeout(terminar, 4000 + texto.length * 95);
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
  // Archivos opcionales; si no existen, se generan con Web Audio
  archivoChime1: '/static/audio/chime1.mp3',   // ding (un toque)
  archivoChime2: '/static/audio/chime2.mp3',   // ding-dong
  archivoClick: '/static/audio/click.mp3',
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
  if (cabHablando || !cabCola.length || !cabDesbloqueado) return;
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
function cabPedir() {
  const url = '/api/cabina' + (cabUltimoId == null ? '' : '?desde=' + cabUltimoId);
  fetch(url).then(r => r.json()).then(d => {
    if (cabUltimoId == null) { cabUltimoId = d.ultimo_id; return; }   // los viejos no
    if (d.ultimo_id < cabUltimoId) cabUltimoId = 0;                    // reinició el server
    if (d.anuncios && d.anuncios.length) {
      cabUltimoId = d.anuncios[d.anuncios.length - 1].id;
      if (typeof aeroPin === 'function') d.anuncios.forEach(a => aeroPin('anuncio', a.texto));   // pasajeros.js
      cabCola = cabEncolar(cabCola, d.anuncios, d.ahora);
      cabSiguiente();
    }
  }).catch(() => {});
}

function cabArrancar() {
  if (cabTimer) return;
  cabUltimoId = null;
  cabPedir();
  cabTimer = setInterval(cabPedir, 1500);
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

// Para los botones de la pestaña Anuncios: el servidor arma el anuncio y llega por la cola
function cabProbar(clave) {
  if (!cabPrendido) { aeroAviso('Anuncios', 'Primero prende el interruptor de arriba'); return; }
  fetch('/api/cabina/probar', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ clave }) }).then(r => r.json()).then(d => {
    if (!d.ok) aeroAviso('Anuncios', d.motivo || 'No se pudo');
    else cabPedir();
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
