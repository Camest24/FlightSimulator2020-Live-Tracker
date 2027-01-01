// Copiloto: el botón de audífonos (#aero-cop-btn) y su panel (#aero-cop). Se le pregunta por
// voz, por texto o con un botón rápido y contesta en el panel y en voz alta.
//
// La página manda junto con la pregunta lo que ya calcula para la guía (calcVnav, llegada):
// así el copiloto nunca dice otra altura que la de la pantalla. Responde server/copiloto.py.
// Va por /api/copiloto, nunca por /api/anuncio_voz: eso lo oyen los pasajeros.

let copCharla = [];          // [{de:'tu'|'copiloto', texto, raw}] de esta sesión
let copQuien = null;         // {nombre, iniciales, vuelos_juntos}
let copMic = false;          // el micrófono abierto es del copiloto y no el de los pasajeros
let copEstado = '';          // "Escuchando…", un error, etc.
let copEsperando = false;    // pregunta enviada, sin respuesta todavía
let copHablando = false;     // suena la voz del copiloto (cabHablando también es de la tripulación)
let copHablaSeq = 0;         // para que una respuesta nueva reemplace a la que está esperando turno
let copTurno = 0;            // sube al callarlo: lo que venía sonando ya no suelta el turno de otro
const COP_MAX_CHARLA = 30;
let copAvisa = (() => { try { return localStorage.getItem('copiloto.avisa') !== '0'; } catch (e) { return true; } })();
let copVozOn = (() => { try { return localStorage.getItem('copiloto.voz') !== '0'; } catch (e) { return true; } })();

let copManeja = (() => { try { return localStorage.getItem('copiloto.maneja') !== '0'; } catch (e) { return true; } })();

const COP_ICONO_MIC = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
  + 'stroke-linecap="round" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg>';

// Lo que la página sabe de la guía ahora mismo. null = no se sabe (el servidor lo dice, no lo inventa)
function copGuia() {
  const g = { destino: null, nm_restantes: null, techo_ft: null, fuente_techo: null, recortado: false, tod_nm: null,
    tod_min: null, tod_dest_nm: null, eta_min: null, rumbo_mag: null, vel_sug_kt: null };
  if (!routeTarget) return g;
  if (routeTarget.icao && routeTarget.icao !== 'PUNTO') g.destino = routeTarget.icao;
  const nm = lastNmLeft;
  if (!(nm > 0)) return g;
  const s = lastState || {}, v = calcVnav(nm);
  g.nm_restantes = nm;
  g.eta_min = etaMinutes(nm);
  const llega = copLlegada();
  if (llega) { g.llega = llega.txt; g.llega_de = llega.de; g.tarde_min = llega.tarde; }
  if (s.lat != null && s.lon != null) g.rumbo_mag = toMag(bearingTo(s.lat, s.lon, routeTarget.lat, routeTarget.lon));
  if (v) {
    g.techo_ft = v.techo; g.fuente_techo = v.fuente; g.recortado = !!v.recortado;
    g.tod_nm = v.tod != null ? v.tod : null;
    g.tod_min = v.todMin != null ? v.todMin : null;
    g.tod_dest_nm = v.todDest != null ? v.todDest : null;
  }
  // La tabla de velocidades es de la bajada: antes de eso no hay una cifra honesta que dar
  if (v && v.tod == null && s.on_ground === false) {
    const kt = parseFloat(String(velEnNm(perfilActivo(), nm)).split('-').pop());
    if (isFinite(kt)) g.vel_sug_kt = kt;
    const b = bajadaAhora(nm);            // el mismo ritmo que dice el menú
    if (b.fpm >= 100) g.vs_rec = b.fpm;
    if (b.por) g.vs_por = b.por.id;
  }
  return g;
}

// ---- ¿A qué hora llegamos? ----
// Segundos desde medianoche -> "4:20 de la tarde"
function copHora(seg) {
  const m = Math.round((((seg % 86400) + 86400) % 86400) / 60) % 1440, h = Math.floor(m / 60);
  return (h % 12 || 12) + ':' + String(m % 60).padStart(2, '0') + (h < 6 ? ' de la madrugada' : h < 12 ? ' de la mañana' : h < 19 ? ' de la tarde' : ' de la noche');
}

function copTramo() {
  const e = dspDatos && !dspDatos.avion_ajeno ? dspDatos.estado : null, v = e && e.viaje;
  return (v && v.tramos && v.tramos[e.tramo || 0]) || null;
}

function copDifReloj(a, b) {                    // minutos de b a a, por el lado corto del reloj
  const d = (((a - b) % 86400) + 86400) % 86400;
  return Math.round((d > 43200 ? d - 86400 : d) / 60);
}

// La llegada en la hora del destino: `txt` sola, `de` («hora de Japón», si allá es otra), `lugar`, `dicho` (las dos juntas,
// para hablar) y `tarde`, los minutos de retraso (null: sin horario)
function copLlegada() {
  const s = lastState || {};
  if (!routeTarget || !(lastNmLeft > 0) || s.local_time == null) return null;
  const eta = etaMinutes(lastNmLeft) * 60, t = copTramo();
  let tarde = null;
  if (t && t.sta != null && routeTarget.icao === t.destino) {
    // El horario va en la hora de donde se salió: cruzando husos, el reloj local ya es otro
    const huso = s.despegue && s.despegue.huso_s;
    const ahora = huso != null && s.zulu_time != null ? s.zulu_time + huso : s.local_time;
    tarde = copDifReloj(ahora + eta, t.sta);
  }
  const l = llegadaAlla(eta / 60), txt = copHora(l.seg);
  return { txt, tarde, de: l.de, lugar: l.lugar, dicho: txt + (l.de ? ', ' + l.de : '') };
}

// Lo dice solo: al llegar a crucero, y otra vez si la cuenta se corre 10 minutos. En la puerta, una vez
// si se pasó la hora de salir. Sin viaje con horario no hay a quién llegarle tarde.
let copHoraDicha = { clave: null, tarde: null, puerta: false, t: 0 };
function copVigilarHora() {
  const s = lastState || {}, t = copTramo();
  if (!copAvisa || !t || t.sta == null || !s.connected || s.local_time == null) return;
  const clave = [t.vuelo, t.origen, t.destino, t.std].join('|');
  if (copHoraDicha.clave !== clave) copHoraDicha = { clave, tarde: null, puerta: false, t: 0 };
  if (cabFaseActual === 'puerta' && s.on_ground) {
    const pasada = t.std == null ? 0 : copDifReloj(s.local_time, t.std);
    if (copHoraDicha.puerta || pasada < 5 || pasada > 120) return;
    copHoraDicha.puerta = true;
    copAvisar('Capi, salíamos a las ' + copHora(t.std) + ' y aquí seguimos. Cuando quieras, yo no digo nada.');
    return;
  }
  if (cabFaseActual !== 'crucero' || s.on_ground !== false) return;
  const l = copLlegada();
  if (!l || l.tarde == null || Math.abs(l.tarde) > 300) return;
  const antes = copHoraDicha.tarde;
  if (antes != null && (Math.abs(l.tarde - antes) < 10 || Date.now() - copHoraDicha.t < 300000)) return;
  copHoraDicha.tarde = l.tarde;
  copHoraDicha.t = Date.now();
  const n = Math.abs(l.tarde), mins = n + ' minutos';
  copAvisar(l.tarde > 15 ? 'Capi, vamos ' + mins + ' tarde: llegamos a eso de las ' + l.dicho + '. Ve pensando la excusa.'
    : l.tarde >= 5 ? 'Vamos ' + mins + ' tarde, llegamos a eso de las ' + l.dicho + '. Todavía cuenta como a tiempo.'
    : l.tarde <= -5 ? 'Vamos ' + mins + ' adelantados: llegamos a eso de las ' + l.dicho + '. Que no se acostumbren.'
    : 'Vamos a la hora, capi. Llegamos a eso de las ' + l.dicho + '.');
}

// Preguntas rápidas según lo que se está haciendo. "Mira mi pantalla" manda una foto del juego a Gemini
// (server/vista.py): solo al tocarlo o pedirlo
function copRapidas() {
  return copRapidasMomento().concat('Mira mi pantalla');
}
function copRapidasMomento() {
  const s = lastState || {}, hay = !!(routeTarget && routeTarget.icao && routeTarget.icao !== 'PUNTO');
  if (s.on_ground !== false) {
    // La clase del MCDU se hace en la puerta; el servidor dice si el avión cargado no es un A320
    if (/A3(19|20|21)|A2[01]N/.test((s.ac_icao || '') + ' ' + String(s.aircraft || '').toUpperCase())) {
      return ['Enséñame el MCDU', 'Enséñame el FCU', '¿Cómo cargo simBrief en el avión?', '¿Cómo enciendo los motores?', '¿A qué altura me recomiendas ir?', 'METAR de esta zona', '¿Cómo está el avión?'];
    }
    return hay ? ['¿A qué altura me recomiendas ir?', '¿Cómo está el avión?', '¿Cómo enciendo los motores?', 'METAR de esta zona', 'METAR del destino']
      : ['¿Cómo está el avión?', '¿Cómo enciendo los motores?', 'METAR de esta zona', '¿Cómo está el combustible?'];
  }
  if (!hay) return ['¿Cómo activo el autopiloto?', 'METAR de esta zona', '¿Cómo está el combustible?'];
  if (s.vs != null && s.vs < -500) return ['¿Qué velocidad llevo?', '¿Cómo preparo el ILS?', 'METAR del destino', '¿Cómo vamos?'];
  if (s.vs != null && s.vs > 500) return ['¿Cómo activo el autopiloto?', '¿A qué altura me recomiendas ir?', '¿Cuándo empiezo a bajar?', '¿Cómo vamos?', 'METAR del destino'];
  return ['¿Cuándo empiezo a bajar?', '¿Cómo vamos?', 'METAR del destino', '¿A qué altura me recomiendas ir?', '¿Cómo está el combustible?'];
}

function copSubtitulo(q) {
  if (!q) return 'Tu copiloto';
  return 'Tu copiloto hoy · ' + (q.vuelos_juntos ? 'vuelo ' + (q.vuelos_juntos + 1) + ' juntos' : 'primer vuelo juntos');
}

function copHtmlCharla() {
  if (!copCharla.length && !copEsperando) return '<div class="cop-m el">Aquí estoy, capi. Pregúntame algo o dame una orden, como «sube a 12.000 pies».</div>';
  // Los botones de "¿Lo hago?" solo en el último mensaje: contestar uno viejo movería el avión por algo ya pasado
  return copCharla.map((m, i) => '<div class="cop-m ' + (m.de === 'tu' ? 'yo' : 'el') + '">'
    + (m.raw ? '<code>' + dspEsc(m.raw) + '</code>' : '') + dspEsc(m.texto)
    + (m.confirmar && i === copCharla.length - 1 && !copEsperando
      ? '<div class="cop-conf"><button type="button" data-cop-p="No">No</button><button type="button" class="si" data-cop-p="Sí">Sí, hazlo</button></div>' : '')
    + (m.botones && i === copCharla.length - 1 && !copEsperando
      ? '<div class="cop-conf cop-clase">' + m.botones.map((b, n) => '<button type="button"' + (n ? '' : ' class="si"')
        + ' data-cop-p="' + dspEsc(b) + '">' + dspEsc(b) + '</button>').join('') + '</div>' : '')
    + '</div>').join('')
    + (copEsperando ? '<div class="cop-m el cop-pensando" aria-label="Pensando"><i></i><i></i><i></i></div>' : '');
}

function copAbierto() {
  const p = document.getElementById('aero-cop');
  return !!p && !p.classList.contains('hidden');
}

function copPintar() {
  const p = document.getElementById('aero-cop');
  if (!p || p.classList.contains('hidden')) return;
  const q = copQuien;
  document.getElementById('cop-av').textContent = q ? q.iniciales : '';
  document.getElementById('cop-nombre').textContent = q ? q.nombre : 'Copiloto';
  document.getElementById('cop-sub').textContent = copSubtitulo(q);
  const ch = document.getElementById('cop-charla');
  ch.innerHTML = copHtmlCharla();
  ch.scrollTop = ch.scrollHeight;
  document.getElementById('cop-rapidas').innerHTML = copRapidas()
    .map(t => '<button type="button" data-cop-p="' + dspEsc(t) + '">' + dspEsc(t) + '</button>').join('');
  copPintarMic();
}

function copPintarMic() {
  const b = document.getElementById('cop-hablar');
  if (b) {
    b.classList.toggle('on', copMic);
    b.innerHTML = COP_ICONO_MIC + '<span>' + (copMic ? 'Te escucho…' : 'Toca y pregunta') + '</span>';
  }
  const e = document.getElementById('cop-estado');
  if (e) { e.textContent = copEstado; e.classList.toggle('hidden', !copEstado); }
}

// Voz: espera a que terminen los anuncios de cabina y mientras habla los hace esperar a ellos
// (cabHablando), para que nunca suenen dos voces a la vez.
function copDecir(texto, intentos) {
  if (!copVozOn || cabMute || !texto) return;
  const n = intentos || 0;
  if (n === 0) copHablaSeq += 1;
  const seq = copHablaSeq;
  if (cabHablando || cabPaxHablando || cabEscuchando) {
    if (n < 60) setTimeout(() => { if (seq === copHablaSeq) copDecir(texto, n + 1); }, 500);
    return;
  }
  cabHablando = true;
  copHablando = true;
  const turno = copTurno;
  cabDecir(texto, 'es-MX', 'copiloto', () => {
    // Con `seq`, otra frase en espera dejaba la voz ocupada para siempre: ni esa ni la tripulación volvían a hablar
    if (turno !== copTurno) return;        // ya lo callaron: no soltar el turno de otro
    copHablando = false;
    cabHablando = false;
    setTimeout(cabSiguiente, 600);
  });
}

function copCallar() {
  copHablaSeq += 1;
  if (!copHablando) return;
  copTurno += 1;
  copHablando = false;
  cabCortarVoz();
  cabHablando = false;
}

function copSumar(m) {
  copCharla.push(m);
  if (copCharla.length > COP_MAX_CHARLA) copCharla = copCharla.slice(-COP_MAX_CHARLA);
}

function copPreguntar(texto) {
  const t = String(texto || '').trim();
  if (!t || copEsperando) return Promise.resolve(null);
  const antes = copCharla.slice(-6).map(m => ({ de: m.de, texto: m.texto }));
  copEsperando = true;
  copEstado = '';
  copSumar({ de: 'tu', texto: t });
  copPintar();
  // Si falla, la pregunta se quita de la charla: queda todo como estaba y el motivo se ve abajo
  const fallo = motivo => {
    copEsperando = false;
    copCharla.pop();
    copEstado = motivo;
    copPintar();
    return null;
  };
  return fetch('/api/copiloto', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ texto: t, guia: copGuia(), charla: antes, control: copManeja }) })
    .then(r => r.json().catch(() => null).then(d => (r.ok && d && d.ok) ? d : { ok: false, motivo: d && d.motivo }))
    .then(d => {
      if (!d.ok) return fallo(d.motivo || 'El copiloto no pudo contestar. Intenta otra vez.');
      // Primero se cambia y después se contesta: así dice cómo quedó, no lo que va a intentar
      if (d.accion === 'pista') return pistaCambiar(d.pista).then(txt => { copEsperando = false; copSumar({ de: 'copiloto', texto: txt }); copPintar(); copDecir(txt); return d; });
      copEsperando = false;
      copSumar({ de: 'copiloto', texto: d.texto, raw: d.raw || null, confirmar: !!d.confirmar, botones: d.botones || null });
      copPintar();
      copDecir(d.voz || d.texto);
      if (d.accion === 'piloto_on' || d.accion === 'piloto_off') pilPrender(d.accion === 'piloto_on');
      if (d.accion === 'espera' && tieEsperaId !== d.espera) tieVerEspera(d.espera);
      if (d.accion === 'simbrief') {
        traerSimbrief('').then(ok => {
          copSumar({ de: 'copiloto', texto: ok ? 'Listo, ya está en el mapa. Si quieres te lo dicto para el MCDU.'
            : 'No pude traerlo. Mira tu usuario de simBrief en el engranaje.', botones: ok ? ['Díctame la ruta'] : null });
          copPintar();
        });
      }
      return d;
    })
    .catch(() => fallo('Sin conexión con el servidor.'));
}

function copHablar() {
  if (copMic) {                                 // segundo toque: listo, enviar
    cabDetenerMic();
    // Si el micrófono todavía no había abierto no hay nada que enviar, y nadie más avisa
    if (!cabEscuchando) { copMic = false; cabSincronizarMicUI(); }
    return;
  }
  if (cabEscuchando) cabDetenerMic(true);       // estaba abierto el de los pasajeros: se descarta
  copCallar();
  cabDesbloquear();
  copMic = true;
  const abrio = cabIniciarMic(
    txt => { copMic = false; copPreguntar(txt); },
    est => {
      copEstado = /^(Escuchando|Grabando)/.test(est) ? '' : est;
      if (!cabEscuchando) copMic = false;
      cabSincronizarMicUI();
    }, 'es');
  if (!abrio) copMic = false;
  cabSincronizarMicUI();
}

function copAbrir(abrir) {
  const p = document.getElementById('aero-cop'), b = document.getElementById('aero-cop-btn');
  if (!p) return;
  p.classList.toggle('hidden', !abrir);
  document.body.classList.toggle('cop-abierto', abrir);
  if (b) { b.classList.toggle('on', abrir); b.setAttribute('aria-expanded', abrir ? 'true' : 'false'); }
  if (!abrir) {
    if (copMic) { cabDetenerMic(true); copMic = false; cabSincronizarMicUI(); }
    copCallar();
    return;
  }
  cabDesbloquear();     // Safari solo deja sonar la voz después de un toque
  copPintar();
  fetch('/api/copiloto').then(r => r.ok ? r.json() : null)
    .then(d => { if (d && d.ok) { copQuien = d; copPintar(); } }).catch(() => {});
}

// Viaje nuevo o relevo en la escala: el panel y la voz pasan a ser de quien vuela ahora
function copRevisarQuien(nombre) {
  if (!copQuien || !nombre || copQuien.nombre === nombre) return;
  fetch('/api/copiloto').then(r => r.ok ? r.json() : null)
    .then(d => { if (d && d.ok) { copQuien = d; copPintar(); } }).catch(() => {});
}

// Los minutos que avisa son los de tu reloj: a x4, «en 3 minutos» del vuelo eran 45 segundos. Y dice la
// velocidad, para que no choque con la cuenta del vuelo que está en pantalla.
const copAx = () => (ritmoSim() > 1 ? 'a x' + ritmoSim() + ', ' : '');
function copEnMinutos(deVuelo) {
  const n = Math.max(1, Math.round(deVuelo / ritmoSim()));
  return copAx() + 'en ' + (n === 1 ? '1 minuto' : 'unos ' + n + ' minutos');
}

// Aviso de descenso (avisoTod en flight-progress.js). Devuelve true si lo dio el copiloto; con
// el interruptor apagado queda el aviso de siempre. `minutos`: de vuelo
function copAvisoDescenso(ahora, minutos) {
  if (!copAvisa) return false;
  copAvisar(ahora ? 'Capi, ' + copAx() + 'ya toca bajar.' : 'Capi, ' + copEnMinutos(minutos) + ' empezamos a bajar.');
  return true;
}

// Algo que dice sin que le pregunten
function copAvisar(t) {
  copSumar({ de: 'copiloto', texto: t });
  copPintar();
  if (!copAbierto()) aeroAviso(copQuien ? copQuien.nombre : 'Copiloto', t, 8000);
  if (cabMeToca) copDecir(t);              // con dos pantallas abiertas lo dice una sola
}

function copHtmlAjustes() {
  const sw = (acc, on, tit, sub) => '<div class="cab-sw"><div><b>' + tit + '</b><span>' + sub + '</span></div>'
    + '<button type="button" class="cab-toggle' + (on ? ' on' : '') + '" role="switch" aria-checked="' + on + '" data-cop-sw="'
    + acc + '" aria-label="' + tit + '"><i></i></button></div>';
  return '<div class="aero-sec-t">Copiloto</div>'
    + sw('avisa', copAvisa, 'El copiloto avisa', 'Te dice cuándo toca bajar, a qué hora llegan y si van tarde.')
    + sw('maneja', copManeja, 'El copiloto maneja el avión', 'Hace caso a órdenes como «activa el piloto automático» o «rumbo 270».')
    + sw('voz', copVozOn, 'Contesta en voz alta', 'Si lo apagas, solo escribe la respuesta.');
}

(function copEnganchar() {
  const btn = document.getElementById('aero-cop-btn'), p = document.getElementById('aero-cop');
  if (!btn || !p) return;
  setInterval(copVigilarHora, 10000);
  btn.addEventListener('click', () => copAbrir(!copAbierto()));
  p.addEventListener('click', e => {
    const x = s => e.target.closest && e.target.closest(s);
    if (x('#cop-cerrar')) copAbrir(false);
    else if (x('#cop-hablar')) copHablar();
    else if (x('[data-cop-p]')) copPreguntar(x('[data-cop-p]').dataset.copP);
  });
  document.getElementById('cop-form').addEventListener('submit', e => {
    e.preventDefault();
    const i = document.getElementById('cop-txt'), t = i.value;
    if (copEsperando || !t.trim()) return;
    i.value = '';
    i.blur();                                   // esconde el teclado del iPad para ver la respuesta
    copPreguntar(t);
  });
  const aj = document.getElementById('cop-ajustes');
  if (aj) {
    aj.innerHTML = copHtmlAjustes();
    aj.addEventListener('click', e => {
      const s = e.target.closest && e.target.closest('[data-cop-sw]');
      if (!s) return;
      if (s.dataset.copSw === 'avisa') copAvisa = !copAvisa; else if (s.dataset.copSw === 'maneja') copManeja = !copManeja; else copVozOn = !copVozOn;
      if (!copVozOn) copCallar();
      try { localStorage.setItem('copiloto.maneja', copManeja ? '1' : '0'); localStorage.setItem('copiloto.avisa', copAvisa ? '1' : '0'); localStorage.setItem('copiloto.voz', copVozOn ? '1' : '0'); } catch (err) {}
      aj.innerHTML = copHtmlAjustes();
    });
  }
})();
