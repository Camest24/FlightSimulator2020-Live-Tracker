// ---- Despacho de aerolínea (Etapa A del plan de cabina) ----
// "Soy piloto de X y estoy en Y": el servidor (server/despacho.py) asigna el viaje del día
// por la red de esa aerolínea, con un avión de tu flota. Acá solo se muestra y se piden
// cosas (/api/despacho*). El avión y la librea los cargas tú en MSFS: la app te dice cuál.
//
// TODO el modo aerolínea vive en un solo botón en la esquina (#aero-btn) y su panel
// (#aero-modal), aparte de la interfaz de siempre: el usuario no quiere que se mezcle con
// la barra, el engranaje ni los avisos del mapa. Este archivo maneja ese panel y sus
// pestañas (Viaje, Pasajeros, Anuncios, Hoja de servicio, y Prueba si la agrega
// tools/prueba_cabina.py); pasajeros.js y cabina.js pintan en la suya. Los avisos del modo
// van al globito #aero-aviso pegado al botón (aeroAviso), nunca a showToast.
//
// Va antes de cabina.js y pasajeros.js: usa genRoute() (flightplan.js) y cur (telemetry.js). Las funciones dsp* que arman el HTML son puras (no tocan
// el DOM), así se prueban en Node (tests_js/despacho.test.js).

let dspDatos = null;          // última respuesta de /api/despacho
let dspMinutos = '';          // tiempo disponible elegido ('' = sin límite)
let dspAerolinea = null;      // slug elegido en el selector
let dspAlcance = '';          // '' = todos, 'nacional' o 'internacional' (idea del usuario)
let dspCancelarArmado = false;  // "Cancelar viaje" pide un segundo toque (sin confirm())
let dspPestana = 'viaje';     // pestaña del panel: viaje | pasajeros | anuncios | hoja | prueba
let dspHoja = null;           // última respuesta de /api/servicio

try {
  dspMinutos = localStorage.getItem('dsp-minutos') || '';
  dspAerolinea = localStorage.getItem('dsp-aerolinea');
  dspAlcance = localStorage.getItem('dsp-alcance') || '';
} catch (e) { /* sin almacenamiento: se usan los valores por defecto */ }

function dspEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// Segundos desde medianoche (hora del sim) -> "07:05"
function dspHora(seg) {
  if (seg == null || !isFinite(seg)) return '—';
  const m = Math.round(((seg % 86400) + 86400) % 86400 / 60);
  return String(Math.floor(m / 60) % 24).padStart(2, '0') + ':' + String(m % 60).padStart(2, '0');
}

function dspDuracion(min) {
  if (min == null) return '—';
  const h = Math.floor(min / 60), m = min % 60;
  return h ? (h + ' h' + (m ? ' ' + String(m).padStart(2, '0') : '')) : (m + ' min');
}

// Lo que dice la columna de la derecha de un tramo ya hecho
function dspPuntualidad(t) {
  if (t.estado === 'desviado') return '<b class="dsp-mal">desviado</b>';
  if (t.estado === 'cancelado') return '<b class="dsp-gris">cancelado</b>';
  if (t.a_tiempo == null) return '<b class="dsp-bien">hecho</b>';
  if (t.a_tiempo) return '<b class="dsp-bien">a tiempo</b>' + (t.retraso_min < -5 ? '<span>' + (-t.retraso_min) + ' min antes</span>' : '');
  return '<b class="dsp-mal">+' + t.retraso_min + ' min</b>';
}

function dspIconoTramo(t, i, actual) {
  if (t.estado === 'hecho') return '<i class="dsp-ic dsp-ic-ok">✓</i>';
  if (t.estado === 'desviado' || t.estado === 'cancelado') return '<i class="dsp-ic dsp-ic-no">✕</i>';
  if (i === actual) return '<i class="dsp-ic dsp-ic-ya">✈</i>';
  return '<i class="dsp-ic">' + (i + 1) + '</i>';
}

// Tarjeta del viaje del día
function dspHtmlViaje(est) {
  const v = est && est.viaje;
  if (!v) return '';
  const actual = est.tramo || 0;
  const terminado = actual >= v.tramos.length;
  const librea = v.librea ? dspEsc(v.librea) : 'cualquier librea de ' + dspEsc(v.aerolinea_nombre);
  let h = '<div class="dsp-viaje">'
    + '<div class="dsp-quien">Piloto de <b>' + dspEsc(v.aerolinea_nombre) + '</b>'
    + (v.sin_red ? '<span class="dsp-etq">sin red: vuelos de la región</span>' : '') + '</div>'
    + '<div class="dsp-avion"><b>' + dspEsc(v.tipo_nombre) + '</b><span>Carga en MSFS: ' + librea + '</span></div>'
    + '<div class="dsp-tramos">';
  v.tramos.forEach((t, i) => {
    const hecho = i < actual || t.estado !== 'pendiente';
    h += '<div class="dsp-tramo' + (i === actual && !terminado ? ' dsp-actual' : '') + (hecho ? ' dsp-hecho' : '') + '">'
      + dspIconoTramo(t, i, actual)
      + '<span class="dsp-t-main"><span class="dsp-t-ruta">' + dspEsc(t.vuelo) + ' · ' + dspEsc(t.origen) + ' → ' + dspEsc(t.destino) + '</span>'
      + '<span class="dsp-t-sub">' + dspEsc(t.origen_nombre) + ' → ' + dspEsc(t.destino_nombre) + ' · '
      + t.dist_nm + ' NM · ' + dspDuracion(t.bloque_min)
      + (t.carga ? ' · 📦 ' + dspEsc(t.carga.nombre) + ' ' + (t.carga.kg / 1000).toLocaleString('es', { maximumFractionDigits: 1 }) + ' t' : '')
      + '</span></span>'
      + '<span class="dsp-t-hora">' + (hecho ? dspPuntualidad(t)
        : '<b>' + dspHora(t.std) + '</b><span>llega ' + dspHora(t.sta) + '</span>') + '</span>'
      + '</div>';
  });
  h += '</div>';
  if (terminado) {
    h += '<div class="dsp-fin">Viaje terminado. Pide el siguiente cuando quieras.</div>';
  } else {
    const t = v.tramos[actual];
    h += '<div class="dsp-acciones">'
      + '<button class="dsp-btn dsp-prim" data-acc="ruta">Trazar ruta a ' + dspEsc(t.destino) + '</button>'
      + '<button class="dsp-btn dsp-sec' + (dspCancelarArmado ? ' dsp-peligro' : '') + '" data-acc="cancelar">'
      + (dspCancelarArmado ? '¿Seguro? Toca otra vez' : 'Cancelar viaje') + '</button>'
      + '<button class="dsp-btn dsp-sec dsp-oir" data-acc="oir" title="Ir a la pestaña Anuncios para escucharlos">🔊 Escuchar</button></div>'
      + '<div class="dsp-nota">El tramo queda hecho solo al aterrizar en ' + dspEsc(t.destino)
      + ' y quedarte quieto. A tiempo = llegar hasta 15 min después de la hora.</div>';
  }
  return h + '</div>';
}

// Formulario: aerolínea, dónde estás y cuánto tiempo tienes
function dspHtmlForm(d) {
  const est = d.estado || {};
  // El piloto contratado solo vuela para su aerolínea (Etapa F): el selector ofrece esa.
  const suya = d.perfil && d.perfil.aerolinea;
  const aero = suya && d.flota.aerolineas.some(a => a.slug === suya)
    ? d.flota.aerolineas.filter(a => a.slug === suya) : d.flota.aerolineas;
  const elegida = aero.some(a => a.slug === dspAerolinea) ? dspAerolinea
    : (est.aerolinea && aero.some(a => a.slug === est.aerolinea) ? est.aerolinea : (aero[0] && aero[0].slug));
  const activo = est.viaje && (est.tramo || 0) < est.viaje.tramos.length;
  const posicion = (activo ? est.viaje.tramos[est.tramo].origen : null)
    || d.posicion_detectada || est.posicion || '';
  const quedan = Math.max(0, (est.limite_cambios || 0) - (est.cambios_usados || 0));
  const hora = d.hora_sim != null ? '<em>Hora del sim ' + dspHora(d.hora_sim) + '</em>' : '';
  let h = '<div class="aero-sec"><div class="aero-sec-t">' + (activo ? 'Pedir otro viaje' : 'Nuevo viaje') + hora + '</div>'
    + '<div class="dsp-form">'
    + '<label class="dsp-campo"><span>Aerolínea</span><select id="dsp-aero">';
  let separado = false;
  aero.forEach(a => {
    if (!a.red && !separado) { h += '<option disabled>── sin red de rutas ──</option>'; separado = true; }
    h += '<option value="' + dspEsc(a.slug) + '"' + (a.slug === elegida ? ' selected' : '') + '>'
      + dspEsc(a.nombre) + ' · ' + a.tipos.map(t => dspEsc(t.nombre.replace(/^(Airbus|Boeing|Embraer) /, ''))).join(', ')
      + '</option>';
  });
  h += '</select></label>'
    + '<label class="dsp-campo dsp-pos"><span>Estás en' + (d.posicion_detectada ? ' <i>(detectado)</i>' : '') + '</span>'
    + '<input id="dsp-pos" maxlength="4" autocapitalize="characters" autocomplete="off" value="' + dspEsc(posicion) + '"></label>'
    + '</div>';
  if (d.perfil) {
    h += '<div class="dsp-nota car-quien">' + (suya
      ? 'Como piloto de ' + dspEsc(d.perfil.aerolinea_nombre || suya) + ' solo vuelas para ella. Para cambiar, ve a <b>Carrera</b>.'
      : 'El primer viaje que pidas te deja contratado por esa aerolínea.') + '</div>';
  }
  h += '<div class="dsp-tiempo"><span>Tiempo</span><div class="seg">';
  [['', 'Sin límite'], ['60', '1 h'], ['120', '2 h'], ['180', '3 h'], ['300', '5 h']].forEach(([v, txt]) => {
    h += '<button class="dsp-chip' + (dspMinutos === v ? ' on' : '') + '" data-acc="min" data-min="' + v + '">' + txt + '</button>';
  });
  h += '</div></div><div class="dsp-tiempo"><span>Vuelos</span><div class="seg">';
  [['', 'Todos'], ['nacional', 'Nacionales'], ['internacional', 'Internacionales']].forEach(([v, txt]) => {
    h += '<button class="dsp-chip' + (dspAlcance === v ? ' on' : '') + '" data-acc="alcance" data-alc="' + v + '">' + txt + '</button>';
  });
  h += '</div></div><button class="dsp-btn dsp-prim dsp-asignar" data-acc="asignar">'
    + (activo ? 'Pedir otro viaje (te ' + (quedan === 1 ? 'queda 1 cambio' : 'quedan ' + quedan + ' cambios') + ' hoy)' : 'Asignar vuelo')
    + '</button></div>';
  return h;
}

function dspHtml(d, error) {
  if (!d) return '<div class="hist-empty">Cargando…</div>';
  const err = error ? '<div class="dsp-error">' + dspEsc(error) + '</div>' : '';
  if (!d.flota.existe || !d.flota.aerolineas.length) {
    return err + '<div class="aero-vacio dsp-vacio">' + AERO_ICONO_AVION + '<b>Primero, tu flota</b><p>Para asignarte vuelos, la app necesita saber qué aviones y '
      + 'aerolíneas tienes. Los busca en tus libreas de MSFS (Community y oficiales) y los guarda '
      + 'en <code>data/flota.txt</code>, que puedes corregir a mano.</p>'
      + '<button class="dsp-btn dsp-prim" data-acc="flota">Buscar mis aviones</button></div>';
  }
  return err + dspHtmlViaje(d.estado) + dspHtmlForm(d)
    + (d.flota.errores && d.flota.errores.length
      ? '<div class="dsp-nota">flota.txt: ' + d.flota.errores.length + ' línea(s) no entendidas — ' + dspEsc(d.flota.errores[0]) + '</div>' : '');
}

// Iconos de los estados vacíos (mismo trazo que los de la columna de secciones)
const AERO_ICONO_AVION = '<svg viewBox="0 0 24 24"><path d="M3 11.5 21 3l-8.5 18-2.2-7.3z"/><path d="m10.3 13.7 4-4"/></svg>';
const AERO_ICONO_HOJA = '<svg viewBox="0 0 24 24"><rect x="5" y="4.5" width="14" height="16.5" rx="2.2"/><path d="M9 4.5V3h6v1.5M8.5 10.5h7M8.5 14.5h7M8.5 18h4"/></svg>';

// Cabecera del panel: el piloto activo con su foto (o inicial) y su aerolínea
function aeroHtmlPiloto(p) {
  if (!p) return '';
  const cara = p.con_foto ? '<img src="/api/perfiles/avatar/' + encodeURIComponent(p.id) + '" alt="">'
    : dspEsc((p.nombre || '?').trim().charAt(0).toUpperCase());
  return '<div class="aero-quien"><div class="aero-cara">' + cara + '</div><div><b>' + dspEsc(p.nombre) + '</b><small>'
    + (p.aerolinea ? 'Piloto de ' + dspEsc(p.aerolinea_nombre || p.aerolinea) : 'Sin aerolínea') + '</small></div></div>';
}

// ---- Hoja de servicio (Etapa D) ----
function dspFecha(epoch) {
  if (!epoch) return '';
  const d = new Date(epoch * 1000);
  return d.getDate() + ' ' + ['ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic'][d.getMonth()];
}

function dspHtmlHoja(h) {
  if (!h) return '<div class="hist-empty">Cargando…</div>';
  const t = h.totales;
  if (!t.vuelos) {
    return '<div class="aero-vacio">' + AERO_ICONO_HOJA + '<b>Todavía no hay vuelos de aerolínea</b>Pide un viaje en '
      + '<b style="display:inline;font-size:inherit">Viaje</b> y vuela el primer tramo: al aterrizar y quedarte quieto, queda acá.</div>';
  }
  const r = h.rango;
  const pct = r.siguiente ? Math.max(4, Math.min(100, 100 * (1 - r.faltan_h / (t.horas + r.faltan_h)))) : 100;
  let html = '<div class="dsp-rango"><span>' + (h.piloto ? 'Rango de ' + dspEsc(h.piloto) : 'Tu rango') + '</span><b>' + dspEsc(r.nombre) + '</b>'
    + '<i><em style="width:' + pct.toFixed(0) + '%"></em></i>'
    + '<small>' + (r.siguiente ? 'Faltan ' + r.faltan_h + ' h para ' + dspEsc(r.siguiente) : 'El rango más alto') + '</small></div>';
  const celda = (tit, val, sub, color) => '<div><span>' + tit + '</span><b' + (color ? ' style="color:' + color + '"' : '')
    + '>' + val + '</b><small>' + (sub || '') + '</small></div>';
  const c = t.fpm_prom != null ? calificarAterrizaje(t.fpm_prom) : null;
  html += '<div class="rs-grid hn-grid">'
    + celda('Vuelos', t.vuelos, t.desviados ? t.desviados + ' desviado' + (t.desviados > 1 ? 's' : '') : '')
    + celda('Horas', String(t.horas).replace('.', ','), Math.round(t.nm * 1.852).toLocaleString('es') + ' km')
    + celda('Puntualidad', t.puntualidad_pct != null ? t.puntualidad_pct + '%' : '—',
      t.con_horario ? t.a_tiempo + ' de ' + t.con_horario + ' a tiempo' : '')
    + celda('Racha a tiempo', h.racha_a_tiempo, h.racha_a_tiempo === 1 ? 'vuelo seguido' : 'vuelos seguidos')
    + celda('Aterrizaje promedio', t.fpm_prom != null ? t.fpm_prom + ' ft/min' : '—',
      t.aterrizajes ? t.suaves + ' suaves · ' + t.duros + ' duros' : '', c && c.color)
    + celda('Aeropuertos', t.aeropuertos, 'distintos')
    + (t.estrellas_prom != null ? celda('Reseña promedio', String(t.estrellas_prom).replace('.', ',') + ' ★', 'de los pasajeros', '#fbbf24') : '')
    + '</div>';
  html += '<div class="hn-titulo">Por aerolínea</div>';
  h.aerolineas.forEach(a => {
    html += '<div class="dsp-fila"><b>' + dspEsc(a.nombre) + '</b><span>' + a.vuelos + ' vuelo' + (a.vuelos > 1 ? 's' : '')
      + ' · ' + String(a.horas).replace('.', ',') + ' h' + (a.puntualidad_pct != null ? ' · ' + a.puntualidad_pct + '% a tiempo' : '') + '</span></div>';
  });
  html += '<div class="hn-titulo">Por avión</div>';
  h.aviones.forEach(a => {
    html += '<div class="dsp-fila"><b>' + dspEsc(a.nombre) + '</b><span>' + a.vuelos + ' · ' + String(a.horas).replace('.', ',') + ' h</span></div>';
  });
  html += '<div class="hn-titulo">Últimos vuelos</div>';
  h.ultimos.forEach(v => {
    const punt = v.desviado ? '<b class="dsp-mal">desviado</b>'
      : v.a_tiempo == null ? '' : v.a_tiempo ? '<b class="dsp-bien">a tiempo</b>' : '<b class="dsp-mal">+' + v.retraso_min + ' min</b>';
    const toque = v.fpm != null ? '<span style="color:' + calificarAterrizaje(v.fpm).color + '">' + v.fpm + ' ft/min</span>' : '';
    html += '<div class="dsp-tramo"><span class="dsp-t-main"><span class="dsp-t-ruta">' + dspEsc(v.vuelo) + ' · '
      + dspEsc(v.origen || '?') + ' → ' + dspEsc(v.destino || '?') + '</span><span class="dsp-t-sub">'
      + dspEsc(dspFecha(v.fecha)) + ' · ' + dspEsc(v.aerolinea || '') + (v.min ? ' · ' + dspDuracion(Math.round(v.min)) : '')
      + '</span></span><span class="dsp-t-hora">' + punt + toque
      + (v.estrellas ? '<span style="color:#fbbf24">' + '★'.repeat(v.estrellas) + ' ' + dspEsc(v.nota || '') + '</span>' : '')
      + '</span></div>';
  });
  return html;
}

// ---- DOM ----
function dspPintar(error) {
  const body = document.getElementById('desp-body');
  if (!body) return;
  body.innerHTML = dspPestana === 'hoja' ? dspHtmlHoja(dspHoja) : dspHtml(dspDatos, error);
}

function dspPedirHoja() {
  fetch('/api/servicio').then(r => r.json()).then(h => { dspHoja = h; if (dspPestana === 'hoja') dspPintar(); })
    .catch(() => { if (dspPestana === 'hoja') document.getElementById('desp-body').innerHTML = '<div class="dsp-error">Sin conexión con la app</div>'; });
}

function dspPedir(url, cuerpo, btn) {
  if (btn) { btn.disabled = true; btn.textContent = 'Un momento…'; }
  const op = cuerpo === undefined ? fetch(url)
    : fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) });
  return op.then(r => r.json()).then(d => {
    dspCancelarArmado = false;
    if (d.ok) {
      dspDatos = d; dspPintar();
      const pil = document.getElementById('aero-piloto');
      if (pil && d.perfil) pil.innerHTML = aeroHtmlPiloto(d.perfil);
      // El botón de la esquina en ámbar mientras hay un viaje asignado
      const ab = document.getElementById('aero-btn');
      if (ab) ab.classList.toggle('on', !!(d.estado && d.estado.viaje));
    }
    else dspPintar(d.motivo || 'No se pudo');
    return d;
  }).catch(() => dspPintar('Sin conexión con la app'));
}

// Globito del modo pegado al botón de la esquina. ms = 0: queda hasta que lo saquen
// (aeroAviso(null)), como el subtítulo mientras suena un anuncio.
let aeroAvisoTimer = null;
let aeroAvisoFijo = false;
function aeroAviso(titulo, texto, ms) {
  const el = document.getElementById('aero-aviso');
  if (!el) return;
  clearTimeout(aeroAvisoTimer);
  if (titulo === null) { aeroAvisoFijo = false; el.classList.add('hidden'); return; }
  if (aeroAvisoFijo && ms !== 0) return;          // no pisar el subtítulo que está sonando
  aeroAvisoFijo = ms === 0;
  el.innerHTML = (titulo ? '<small>' + dspEsc(titulo) + '</small>' : '') + dspEsc(texto);
  el.classList.remove('hidden');
  if (ms !== 0) aeroAvisoTimer = setTimeout(() => el.classList.add('hidden'), ms || 5000);
}

// Qué cuerpo muestra cada pestaña (las de afuera usan #aero-p-<nombre>)
const AERO_CUERPOS = { viaje: 'desp-body', hoja: 'desp-body', pasajeros: 'pax-body', anuncios: 'cab-body' };
function aeroPestana(p) {
  dspPestana = p;
  const visible = AERO_CUERPOS[p] || ('aero-p-' + p);
  document.querySelectorAll('#aero-tabs .hist-tab').forEach(b => b.classList.toggle('on', b.dataset.p === p));
  document.querySelectorAll('#aero-modal .aero-panel').forEach(el => el.classList.toggle('hidden', el.id !== visible));
  if (p === 'viaje' || p === 'hoja') dspPintar();
  if (p === 'hoja') dspPedirHoja();
  document.dispatchEvent(new CustomEvent('aero-pestana', { detail: p }));
}
function aeroAbierto() {
  const m = document.getElementById('aero-modal');
  return !!m && !m.classList.contains('hidden');
}

function abrirDespacho() {
  document.getElementById('aero-modal').classList.remove('hidden');
  if (!document.querySelector('#aero-tabs .hist-tab[data-p="' + dspPestana + '"]')) dspPestana = 'viaje';
  aeroPestana(dspPestana);
  dspPedir('/api/despacho');
}
function cerrarDespacho() {
  dspCancelarArmado = false;
  document.getElementById('aero-modal').classList.add('hidden');
}

function dspAccion(btn) {
  const acc = btn.dataset.acc;
  if (acc === 'pestana') {
    aeroPestana(btn.dataset.p);
  } else if (acc === 'min') {
    dspMinutos = btn.dataset.min;
    try { localStorage.setItem('dsp-minutos', dspMinutos); } catch (e) {}
    document.querySelectorAll('#desp-body .dsp-chip').forEach(b => b.classList.toggle('on', b === btn));
  } else if (acc === 'alcance') {
    dspAlcance = btn.dataset.alc;
    try { localStorage.setItem('dsp-alcance', dspAlcance); } catch (e) {}
    document.querySelectorAll('#desp-body [data-acc="alcance"]').forEach(b => b.classList.toggle('on', b === btn));
  } else if (acc === 'asignar') {
    const sel = document.getElementById('dsp-aero');
    dspAerolinea = sel ? sel.value : null;
    try { localStorage.setItem('dsp-aerolinea', dspAerolinea || ''); } catch (e) {}
    const pos = (document.getElementById('dsp-pos').value || '').trim().toUpperCase();
    dspPedir('/api/despacho/asignar', { aerolinea: dspAerolinea, posicion: pos, minutos: dspMinutos || null, alcance: dspAlcance || null }, btn);
  } else if (acc === 'cancelar') {
    if (!dspCancelarArmado) { dspCancelarArmado = true; dspPintar(); return; }
    dspPedir('/api/despacho/cancelar', {}, btn);
  } else if (acc === 'flota') {
    dspPedir('/api/despacho/flota', {}, btn).then(d => {
      if (d && d.ok && d.generada) aeroAviso('Flota', 'Armada: ' + d.generada + ' libreas de ' + d.flota.aerolineas.length + ' aerolíneas');
    });
  } else if (acc === 'oir') {
    aeroPestana('anuncios');     // ahí se eligen uno por uno y se prenden
  } else if (acc === 'ruta') {
    const est = dspDatos && dspDatos.estado;
    const t = est && est.viaje && est.viaje.tramos[est.tramo];
    if (!t) return;
    cerrarDespacho();
    // Misma ruta que "Generar ruta" desde el popup de un aeropuerto: por aerovías si se
    // puede, si no por radioayudas. Sale desde donde está el avión ahora.
    genRoute(null, t.destino_lat, t.destino_lon, t.destino);
  }
}

(function dspEnganchar() {
  const btn = document.getElementById('aero-btn');
  if (btn) btn.onclick = abrirDespacho;
  const cerrar = document.getElementById('aero-close');
  if (cerrar) cerrar.onclick = cerrarDespacho;
  if (btn) dspPedir('/api/despacho');   // para el color del botón al cargar
  const modal = document.getElementById('aero-modal');
  if (modal) modal.addEventListener('click', e => {
    if (e.target.id === 'aero-modal') { cerrarDespacho(); return; }
    const b = e.target.closest && e.target.closest('[data-acc]');
    if (b) dspAccion(b);
  });
})();
