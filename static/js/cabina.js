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
function cabCampana(n, luego) {
  if (!n || !cabAudio) { luego(); return; }
  try {
    const t0 = cabAudio.currentTime + 0.05;
    // Ding (agudo) y, si son dos, dong (más grave): como las campanitas de cabina
    const notas = n >= 2 ? [[1046.5, 0], [784, 0.62]] : [[880, 0]];
    notas.forEach(([f, d]) => {
      const o = cabAudio.createOscillator(), g = cabAudio.createGain();
      o.type = 'sine'; o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t0 + d);
      g.gain.exponentialRampToValueAtTime(0.35, t0 + d + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + d + 1.4);
      o.connect(g); g.connect(cabAudio.destination);
      o.start(t0 + d); o.stop(t0 + d + 1.5);
    });
    setTimeout(luego, (n >= 2 ? 1900 : 1300));
  } catch (e) { luego(); }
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
      src.buffer = buf; src.connect(cabAudio.destination);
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
  const fin = () => {
    cabHablando = false;
    cabSubtitulo(null);
    setTimeout(cabSiguiente, 1200);
  };
  const voz = () => cabDecir(a.texto, a.voz || 'es-MX', a.quien, fin);
  cabCampana(a.campana, () => (a.audio ? cabReproducir(a.audio, voz, fin) : voz()));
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
    + '<label class="dsp-campo"><span>Aerolínea de los anuncios</span><select id="cab-aero">'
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
