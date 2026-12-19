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
let dspModo = 'dia_normal';   // 'vuelo_rapido' (1 tramo) | 'dia_normal' (jornada realista)
let dspMinutos = '';          // compatibilidad interna ('' = sin límite)
let dspAerolinea = null;      // slug elegido en el selector
let dspTipo = '';             // tipo de avión elegido ('' = cualquiera de la aerolínea)
let dspAlcance = '';          // '' = todos, 'nacional' o 'internacional' (idea del usuario)
let dspCancelarArmado = false;  // "Cancelar viaje" pide un segundo toque (sin confirm())
let dspPestana = 'viaje';     // pestaña del panel: viaje | pasajeros | anuncios | hoja | prueba
let dspHoja = null;           // última respuesta de /api/servicio

try {
  const mGuardado = localStorage.getItem('dsp-modo');
  if (mGuardado === 'vuelo_rapido' || mGuardado === 'dia_normal') dspModo = mGuardado;
  dspMinutos = localStorage.getItem('dsp-minutos') || '';
  dspAerolinea = localStorage.getItem('dsp-aerolinea');
  dspAlcance = localStorage.getItem('dsp-alcance') || '';
  dspTipo = localStorage.getItem('dsp-tipo') || '';
} catch (e) { /* sin almacenamiento: se usan los valores por defecto */ }

// ---- Logos de aerolínea (static/logos, /api/logos): en la página van en vez del nombre
// (lo pidió el usuario el 2026-12-17). El nombre queda en alt/title. Sin logo, un avioncito
// genérico con el nombre al lado (solo el ícono no dejaba saber cuál era).
let AERO_LOGOS = {};
fetch('/api/logos').then(r => r.json()).then(d => {
  AERO_LOGOS = d || {};
  if (typeof dspPintar === 'function') dspPintar();
}).catch(() => {});
function aeroSlug(s) {
  return String(s || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ').trim().replace(/ /g, '_');
}
function aeroLogoUrl(slug, nombre) {
  return AERO_LOGOS[slug] || AERO_LOGOS[aeroSlug(nombre)] || AERO_LOGOS[aeroSlug(slug)] || null;
}
function aeroLogo(slug, nombre, grande) {
  const n = String(nombre || slug || '');
  const t = n.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
  const url = aeroLogoUrl(slug, nombre);
  if (url) return '<img class="aero-logo' + (grande ? ' grande' : '') + '" src="' + url + '" alt="' + t + '" title="' + t + '">';
  return '<span class="aero-logo-gen' + (grande ? ' grande' : '') + '" title="' + t + '"><svg viewBox="0 0 24 24" aria-hidden="true">'
    + '<path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></svg>' + t + '</span>';
}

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
  const librea = v.librea ? dspEsc(v.librea) : 'cualquier librea de ' + aeroLogo(v.aerolinea, v.aerolinea_nombre);
  const resJ = v.resumen_jornada || {};
  const modoJ = v.modo_jornada || resJ.modo || (v.tramos.length > 1 ? 'dia_normal' : 'vuelo_rapido');
  const hrsSrv = resJ.horas_servicio_estimadas;
  const idxVis = Math.min(actual + 1, Math.max(1, v.tramos.length));
  const esMenuAero = v.origen_plan === 'menu_aerolinea';
  const avisoComp = (v.tramos[actual] && v.tramos[actual].aviso_compatibilidad) || v.aviso_compatibilidad || null;
  const resumenJornadaHtml = modoJ === 'vuelo_rapido'
    ? '<div class="dsp-nota dsp-jornada-resumen">' + (esMenuAero ? 'Vuelo rápido · Asignado por aerolínea' : 'Vuelo rápido · 1 tramo')
      + (hrsSrv != null ? ' · Servicio est. ~' + hrsSrv + ' h' : '') + '</div>'
    : '<div class="dsp-nota dsp-jornada-resumen">Día normal · Tramo ' + idxVis + ' de ' + v.tramos.length
      + (hrsSrv != null ? ' · Servicio est. ~' + hrsSrv + ' h' : '') + '</div>';
  const avisoCompHtml = avisoComp && avisoComp.detalle
    ? '<div class="dsp-nota dsp-aviso-compat">' + dspEsc(avisoComp.detalle) + '</div>' : '';
  let h = '<div class="dsp-viaje">'
    + '<div class="dsp-quien">Piloto de ' + aeroLogo(v.aerolinea, v.aerolinea_nombre, true)
    + (v.sin_red ? '<span class="dsp-etq">sin red: vuelos de la región</span>' : '') + '</div>'
    + '<div class="dsp-avion"><b>' + dspEsc(v.tipo_nombre) + '</b><span>Carga en MSFS: ' + librea + '</span></div>'
    + resumenJornadaHtml + avisoCompHtml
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

// Opciones del selector de avión: los tipos de la aerolínea elegida
function dspOpcionesTipo(a) {
  const tipos = (a && a.tipos) || [];
  let h = '<option value="">Cualquiera</option>';
  tipos.forEach(t => {
    h += '<option value="' + dspEsc(t.tipo) + '"' + (t.tipo === dspTipo ? ' selected' : '') + '>'
      + dspEsc(t.nombre) + (t.libreas ? ' (' + t.libreas + ')' : '') + '</option>';
  });
  return h;
}

// Formulario: aerolínea, avión, dónde estás y cuánto tiempo tienes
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
    + '<label class="dsp-campo"><span>Aerolínea <i class="dsp-logo-sel" id="dsp-aero-logo">' + (elegida ? aeroLogo(elegida, (aero.find(a => a.slug === elegida) || {}).nombre) : '') + '</i></span><select id="dsp-aero">';
  let separado = false;
  aero.forEach(a => {
    if (!a.red && !separado) { h += '<option disabled>── sin red de rutas ──</option>'; separado = true; }
    h += '<option value="' + dspEsc(a.slug) + '"' + (a.slug === elegida ? ' selected' : '') + '>'
      + dspEsc(a.nombre) + '</option>';
  });
  h += '</select></label>'
    + '<label class="dsp-campo"><span>Avión</span><select id="dsp-tipo">'
    + dspOpcionesTipo(aero.find(a => a.slug === elegida)) + '</select></label>'
    + '<label class="dsp-campo dsp-pos"><span>Estás en' + (d.posicion_detectada ? ' <i>(detectado)</i>' : '') + '</span>'
    + '<input id="dsp-pos" maxlength="4" autocapitalize="characters" autocomplete="off" value="' + dspEsc(posicion) + '"></label>'
    + '</div>';
  if (d.perfil) {
    h += '<div class="dsp-nota car-quien">' + (suya
      ? 'Como piloto de ' + aeroLogo(suya, d.perfil.aerolinea_nombre) + ' solo vuelas para ella. Para cambiar, ve a <b>Carrera</b>.'
      : 'El primer viaje que pidas te deja contratado por esa aerolínea.') + '</div>';
  }
  h += '<div class="dsp-tiempo"><span>Jornada</span><div class="seg">';
  [['vuelo_rapido', 'Vuelo rápido'], ['dia_normal', 'Día normal']].forEach(([v, txt]) => {
    h += '<button class="dsp-chip' + (dspModo === v ? ' on' : '') + '" data-acc="modo" data-modo="' + v + '">' + txt + '</button>';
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
    + (p.aerolinea ? 'Piloto de ' + aeroLogo(p.aerolinea, p.aerolinea_nombre) : 'Sin aerolínea') + '</small></div></div>';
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
  if (h.reputacion) {
    const rep = h.reputacion;
    const repColor = rep.bajo_revision ? '#ef4444' : rep.indice >= 88 ? '#4ade80' : rep.indice >= 72 ? '#38bdf8' : rep.indice >= 52 ? '#a3e635' : '#fbbf24';
    html += '<div class="dsp-rango dsp-rep-global"><span>Reputación acumulada · ' + rep.tasa_sin_emergencias + '% sin emergencias</span>'
      + '<b style="color:' + repColor + '">' + rep.indice + '/100 · ' + dspEsc(rep.rango) + '</b>'
      + '<i><em style="width:' + Math.max(4, rep.indice) + '%;background:' + repColor + '"></em></i>'
      + '<small>' + (rep.accidentes ? (rep.accidentes + ' accidente(s) · ') : '')
      + (rep.incidentes_graves ? (rep.incidentes_graves + ' emergencia(s) · ') : '')
      + (rep.satisfaccion_media != null ? ('Satisfacción media ' + rep.satisfaccion_media + '/100') : 'Carrera activa')
      + '</small></div>';
  }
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
    const repTxt = a.reputacion ? (' · ' + a.reputacion.indice + '/100 ' + dspEsc(a.reputacion.rango)) : '';
    html += '<div class="dsp-fila"><b>' + aeroLogo(a.slug, a.nombre) + '</b><span>' + a.vuelos + ' vuelo' + (a.vuelos > 1 ? 's' : '')
      + ' · ' + String(a.horas).replace('.', ',') + ' h' + (a.puntualidad_pct != null ? ' · ' + a.puntualidad_pct + '% a tiempo' : '') + repTxt + '</span></div>';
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
      + dspEsc(dspFecha(v.fecha)) + (v.aerolinea ? ' · ' + aeroLogo(null, v.aerolinea) : '') + (v.min ? ' · ' + dspDuracion(Math.round(v.min)) : '')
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
  } else if (acc === 'modo') {
    dspModo = btn.dataset.modo === 'vuelo_rapido' ? 'vuelo_rapido' : 'dia_normal';
    try { localStorage.setItem('dsp-modo', dspModo); } catch (e) {}
    document.querySelectorAll('#desp-body [data-acc="modo"]').forEach(b => b.classList.toggle('on', b === btn));
  } else if (acc === 'min') {
    dspMinutos = btn.dataset.min;
    try { localStorage.setItem('dsp-minutos', dspMinutos); } catch (e) {}
    document.querySelectorAll('#desp-body [data-acc="min"]').forEach(b => b.classList.toggle('on', b === btn));
  } else if (acc === 'alcance') {
    dspAlcance = btn.dataset.alc;
    try { localStorage.setItem('dsp-alcance', dspAlcance); } catch (e) {}
    document.querySelectorAll('#desp-body [data-acc="alcance"]').forEach(b => b.classList.toggle('on', b === btn));
  } else if (acc === 'asignar') {
    const sel = document.getElementById('dsp-aero');
    dspAerolinea = sel ? sel.value : null;
    try { localStorage.setItem('dsp-aerolinea', dspAerolinea || ''); } catch (e) {}
    const pos = (document.getElementById('dsp-pos').value || '').trim().toUpperCase();
    const st = document.getElementById('dsp-tipo');
    dspTipo = st ? st.value : '';
    try { localStorage.setItem('dsp-tipo', dspTipo); } catch (e) {}
    dspPedir('/api/despacho/asignar', { aerolinea: dspAerolinea, tipo: dspTipo || null, posicion: pos, modo: dspModo, alcance: dspAlcance || null }, btn);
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
  // Lo elegido se guarda al momento (si no, un repintado volvía a lo de antes). Al cambiar
  // de aerolínea, el avión vuelve a "Cualquiera": antes quedaba el tipo de la otra
  // aerolínea si esta también lo tenía (bug: E170 de Satena → Aeroméxico salía en E170).
  if (modal) modal.addEventListener('change', e => {
    if (e.target.id === 'dsp-tipo') {
      dspTipo = e.target.value;
      try { localStorage.setItem('dsp-tipo', dspTipo); } catch (err) {}
      return;
    }
    if (e.target.id !== 'dsp-aero' || !dspDatos || !dspDatos.flota) return;
    dspAerolinea = e.target.value;
    dspTipo = '';
    const lg = document.getElementById('dsp-aero-logo');
    if (lg) lg.innerHTML = aeroLogo(dspAerolinea, e.target.selectedOptions[0] && e.target.selectedOptions[0].textContent);
    try { localStorage.setItem('dsp-aerolinea', dspAerolinea); localStorage.setItem('dsp-tipo', ''); } catch (err) {}
    const st = document.getElementById('dsp-tipo');
    if (st) st.innerHTML = dspOpcionesTipo(dspDatos.flota.aerolineas.find(a => a.slug === e.target.value));
  });
})();

// ---- Bento Hub, Preparativo en menú y Save States (Paso 5) ----
let bentoEstado = {
  visible: false,
  vueloLibreActivo: false,
  estadoSim: 'Sin enlace SimConnect',
  perfil: 'carrera',
  slots: [],
  ultimoSlotAbierto: null,
  preparativo: null,
  conflictoAvion: null,
  confirmarEliminarSlot: null,
};
const BENTO_LONGPRESS_MS = 700;
const BENTO_LONGPRESS_MOVE_PX = 10;
let bentoLp = { timer: null, slotId: null, x: 0, y: 0, el: null, disparado: false };

function bentoCancelarLongPress() {
  if (bentoLp.timer != null) { clearTimeout(bentoLp.timer); bentoLp.timer = null; }
  if (bentoLp.el && bentoLp.el.classList) bentoLp.el.classList.remove('lp-activo');
  bentoLp.slotId = null;
  bentoLp.el = null;
}

function bentoIniciarLongPress(slotId, x, y, el) {
  bentoCancelarLongPress();
  bentoLp.disparado = false;
  bentoLp.slotId = Number(slotId);
  bentoLp.x = Number(x || 0);
  bentoLp.y = Number(y || 0);
  bentoLp.el = el || null;
  if (bentoLp.el && bentoLp.el.classList) bentoLp.el.classList.add('lp-activo');
  bentoLp.timer = setTimeout(() => {
    bentoLp.timer = null;
    if (bentoLp.el && bentoLp.el.classList) bentoLp.el.classList.remove('lp-activo');
    bentoLp.disparado = true;
    bentoEstado.confirmarEliminarSlot = bentoLp.slotId;
    bentoPintar();
  }, BENTO_LONGPRESS_MS);
}

function bentoMoverLongPress(x, y) {
  if (bentoLp.timer == null) return;
  const dx = Number(x || 0) - bentoLp.x;
  const dy = Number(y || 0) - bentoLp.y;
  if (Math.hypot(dx, dy) > BENTO_LONGPRESS_MOVE_PX) {
    bentoCancelarLongPress();
  }
}

function bentoHtmlHub(st) {
  const s = st || bentoEstado;
  const prep = s.preparativo;
  const slots = s.slots || [];
  let h = '';

  const svgAvion = '<svg class="bento-icon" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></svg>';
  const svgGlobo = '<svg class="bento-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>';

  // Barra superior compacta centrada con estado real integrado
  h += '<nav class="bento-topbar" aria-label="Accesos del hub">'
    + '<button class="bento-pill on" type="button" data-bento-nav="inicio">Inicio</button>'
    + '<button class="bento-pill" type="button" data-bento-acc="guardar">Guardar jornada</button>'
    + '<span class="bento-pill-estado">' + dspEsc(s.estadoSim || 'Sin enlace SimConnect') + '</span>'
    + '</nav>';

  // 2 paneles principales centrados horizontal y verticalmente, misma altura
  h += '<div class="bento-grid-2">';

  // Panel izquierdo — Vuelo libre (exclusivo: icono avión, título, descripción exacta y botón amarillo)
  h += '<article class="bento-card bento-hero bento-hero-libre" data-bento-card="libre">'
    + '<div class="bento-head">'
    + svgAvion
    + '<h3>Vuelo libre</h3>'
    + '<p class="bento-desc">Acceso directo a mapa, telemetría y cabina sin turno, sin límite de servicio ni penalizaciones.</p>'
    + '</div>'
    + '<button class="bento-cta" type="button" data-bento-acc="libre"><span>Entrar a vuelo libre</span><span class="bento-arr">→</span></button>'
    + '</article>';

  // Panel derecho — Vuelo en línea (Preparativo en menú + checklist)
  h += '<article class="bento-card bento-hero bento-hero-linea" data-bento-card="linea">'
    + '<div class="bento-head">'
    + '<div class="bento-head-row">' + svgGlobo + '<span class="bento-badge-prep">Preparativo en menú</span></div>'
    + '<h3>Vuelo en línea</h3>'
    + '</div>'
    + '<div class="bento-prep-grid">'
    + '<label class="dsp-campo"><span>Origen</span><input id="bento-orig" maxlength="4" value="' + dspEsc((prep && prep.origen_icao) || 'SKBO') + '"></label>'
    + '<label class="dsp-campo"><span>Destino</span><input id="bento-dest" maxlength="4" value="' + dspEsc((prep && prep.destino_icao) || 'SKRG') + '"></label>'
    + '<label class="dsp-campo"><span>Aerolínea</span><select id="bento-aero">';
  [['AVA', 'Avianca (AVA)'], ['ARE', 'LATAM (ARE)'], ['RPB', 'Wingo (RPB)'], ['JEC', 'JetSMART (JEC)'],
   ['CMP', 'Copa (CMP)'], ['EFY', 'Clic (EFY)'], ['NSE', 'SATENA (NSE)']].forEach(([c, n]) => {
    const sel = ((prep && prep.aerolinea_icao) || 'AVA') === c ? ' selected' : '';
    h += '<option value="' + c + '"' + sel + '>' + n + '</option>';
  });
  h += '</select></label>'
    + '<label class="dsp-campo"><span>Avión</span><input id="bento-avion" maxlength="6" value="' + dspEsc((prep && prep.avion_icao) || 'A320') + '"></label>'
    + '<label class="dsp-campo"><span>Jornada</span><select id="bento-modo">'
    + '<option value="dia_normal"' + (!prep || prep.modo_jornada !== 'vuelo_rapido' ? ' selected' : '') + '>Día normal</option>'
    + '<option value="vuelo_rapido"' + (prep && prep.modo_jornada === 'vuelo_rapido' ? ' selected' : '') + '>Vuelo rápido</option>'
    + '</select></label>'
    + '<label class="dsp-campo"><span>Combustible (kg)</span><input id="bento-comb" type="number" value="' + dspEsc((prep && prep.combustible_objetivo_kg) || '') + '" placeholder="Estimado"></label>'
    + '<label class="dsp-campo"><span>Carga de combustible (kg)</span><input id="bento-carga" type="number" value="' + dspEsc((prep && prep.peso_carga_borrador_kg) || 12000) + '"></label>'
    + '</div>';
  if (prep && prep.checklist && prep.checklist.length) {
    h += '<div class="bento-check">';
    prep.checklist.forEach(item => {
      h += '<div>' + (item.ok ? '☑ ' : '☐ ') + dspEsc(item.titulo) + '</div>';
    });
    h += '</div>';
  }
  h += '<button class="bento-cta" type="button" data-bento-acc="preparativo"><span>Preparar vuelo</span><span class="bento-arr">→</span></button>'
    + '</article>';

  h += '</div>';

  // Cajón compacto fuera del marco principal de los 2 paneles — Continuar guardado (5 slots)
  if (slots.length) {
    h += '<article class="bento-card bento-saves-tray" data-bento-card="saves">'
      + '<h3><span>Continuar guardado</span><small>' + slots.length + '/5 slots · ' + dspEsc(s.perfil) + '</small></h3>';
    if (s.conflictoAvion) {
      h += '<div class="bento-conflicto"><b>Conflicto de avión:</b> ' + dspEsc(s.conflictoAvion.motivo || 'Cambia al mismo avión en MSFS para continuar.') + '</div>';
    }
    h += '<div class="bento-slots-grid">';
    slots.slice(0, 5).forEach(sl => {
      const esUlt = sl.es_ultimo_abierto || sl.slot_id === s.ultimoSlotAbierto;
      const deltaTxt = sl.delta_combustible_kg != null
        ? ((sl.delta_combustible_kg >= 0 ? '+' : '') + sl.delta_combustible_kg + ' kg')
        : 'Sin dato';
      const modoTxt = sl.modo_jornada === 'vuelo_rapido' ? 'Vuelo rápido' : 'Día normal';
      const tramoTxt = 'Tramo ' + (sl.indice_tramo_jornada || 1) + ' de ' + (sl.total_tramos_jornada || 1)
        + (sl.tramo_pendiente && sl.tramo_pendiente > (sl.indice_tramo_jornada || 1)
          ? ' · Continuar en Tramo ' + sl.tramo_pendiente : '');
      h += '<div class="bento-slot' + (esUlt ? ' ultimo' : '') + '" data-slot-id="' + sl.slot_id + '">'
        + '<div><b>' + dspEsc(sl.etiqueta || ('Slot ' + sl.slot_id)) + '</b>'
        + (esUlt ? ' <span class="dsp-etq">Último abierto</span>' : '') + '</div>'
        + '<div class="dsp-nota">' + modoTxt + ' · ' + tramoTxt + '</div>'
        + '<div class="dsp-nota">' + dspEsc(sl.avion_icao || '—') + ' · ' + dspEsc(sl.aerolinea_icao || '—')
        + ' · ' + dspEsc(sl.origen_icao || '?') + ' → ' + dspEsc(sl.destino_icao || '?') + '</div>'
        + '<div class="dsp-nota">Servicio: ' + (sl.horas_servicio_estimadas != null ? sl.horas_servicio_estimadas + ' h' : '—')
        + ' · Fatiga: ' + (sl.nivel_fatiga_final != null ? Math.round(sl.nivel_fatiga_final * 100) + '%' : '—')
        + ' · Delta comb.: ' + dspEsc(deltaTxt) + '</div>'
        + '<div class="dsp-acciones">'
        + '<button class="dsp-btn dsp-prim" data-bento-cargar="' + sl.slot_id + '">Continuar</button>'
        + '<button class="dsp-btn dsp-sec" data-bento-inspeccionar="' + sl.slot_id + '">Inspeccionar</button>'
        + '</div>'
        + (s.confirmarEliminarSlot === sl.slot_id
          ? '<div class="bento-del-confirm"><span>¿Eliminar este guardado?</span><div class="dsp-acciones">'
            + '<button class="dsp-btn dsp-peligro" data-bento-confirmar-del="' + sl.slot_id + '">Eliminar slot</button>'
            + '<button class="dsp-btn dsp-sec" data-bento-cancelar-del="1">Cancelar</button>'
            + '</div></div>'
          : '')
        + '</div>';
    });
    h += '</div></article>';
  }
  return h;
}

function bentoPintar() {
  if (typeof document !== 'undefined' && document.body && document.body.classList) {
    document.body.classList.toggle('bento-activo', !!bentoEstado.visible);
  }
  const el = document.getElementById('bento-hub');
  if (!el) return;
  el.classList.toggle('hidden', !bentoEstado.visible);
  if (bentoEstado.visible) el.innerHTML = bentoHtmlHub(bentoEstado);
}

function bentoActualizarEstado(enEspera, connected, paused) {
  bentoEstado.estadoSim = !enEspera
    ? (paused ? 'Pausa en simulador' : 'En vuelo')
    : (connected ? 'En menú / Permanencia' : 'Sin enlace SimConnect');
  bentoEstado.visible = !!enEspera && !bentoEstado.vueloLibreActivo;
  bentoPintar();
}

function bentoCargarListaSaves(perfil) {
  const p = perfil || bentoEstado.perfil || 'carrera';
  return fetch('/api/jornada/saves?perfil=' + encodeURIComponent(p)).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) return null;
    return r.json();
  }).then(d => {
    if (d && d.ok) {
      bentoEstado.perfil = d.perfil || p;
      bentoEstado.slots = d.slots || [];
      bentoEstado.ultimoSlotAbierto = d.ultimo_slot_abierto;
      bentoPintar();
      return d;
    }
    return null;
  }).catch(() => null);
}

function bentoEnviarPreparativo(payload) {
  return fetch('/api/jornada/preparativo', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload || {}),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo crear el preparativo.' }))
        : { ok: false, motivo: 'No se pudo crear el preparativo.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      aeroAviso('Preparativo', (d && d.motivo) || 'No se pudo preparar el vuelo.', 3500);
      return d || null;
    }
    bentoEstado.preparativo = d.preparativo;
    bentoPintar();
    return d;
  }).catch(() => {
    aeroAviso('Preparativo', 'Sin conexión; no se modificó el estado.', 3500);
    return null;
  });
}

function bentoGuardarJornada(etiqueta, slotId) {
  return fetch('/api/jornada/guardar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ perfil: bentoEstado.perfil, etiqueta: etiqueta || null, slot_id: slotId || null }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo guardar la jornada.' }))
        : { ok: false, motivo: 'No se pudo guardar la jornada.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      aeroAviso('Guardado', (d && d.motivo) || 'No se pudo guardar la jornada.', 3500);
      return d || null;
    }
    aeroAviso('Guardado', 'Jornada guardada en slot ' + d.slot_id + '.', 3500);
    bentoCargarListaSaves(bentoEstado.perfil);
    return d;
  }).catch(() => {
    aeroAviso('Guardado', 'Sin conexión; no se modificó el estado.', 3500);
    return null;
  });
}

function bentoRestaurarSlot(slotId, avionActual, soloLectura) {
  return fetch('/api/jornada/cargar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      perfil: bentoEstado.perfil,
      slot_id: Number(slotId),
      avion_icao_actual: avionActual || null,
      solo_lectura: !!soloLectura,
    }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo cargar el guardado.' }))
        : { ok: false, motivo: 'No se pudo cargar el guardado.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      if (d && d.conflicto_avion) {
        bentoEstado.conflictoAvion = d;
        bentoPintar();
      }
      aeroAviso('Guardado', (d && d.motivo) || 'No se pudo restaurar el slot.', 4500);
      return d || null;
    }
    bentoEstado.conflictoAvion = null;
    if (!soloLectura) {
      bentoEstado.ultimoSlotAbierto = d.ultimo_slot_abierto || Number(slotId);
      bentoEstado.visible = false;
      aeroAviso('Jornada', 'Guardado restaurado sin penalizaciones.', 3500);
    }
    bentoPintar();
    return d;
  }).catch(() => {
    aeroAviso('Guardado', 'Sin conexión; no se modificó el estado.', 3500);
    return null;
  });
}

function bentoEliminarSlot(slotId) {
  const sid = Number(slotId);
  return fetch('/api/jornada/eliminar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ perfil: bentoEstado.perfil, slot_id: sid }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo eliminar el guardado.' }))
        : { ok: false, motivo: 'No se pudo eliminar el guardado.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      aeroAviso('Guardado', (d && d.motivo) || 'No se pudo eliminar el slot.', 3500);
      return d || null;
    }
    bentoEstado.confirmarEliminarSlot = null;
    bentoEstado.slots = (bentoEstado.slots || []).filter(sl => Number(sl.slot_id) !== sid);
    bentoEstado.ultimoSlotAbierto = d.ultimo_slot_abierto != null ? d.ultimo_slot_abierto : null;
    bentoPintar();
    aeroAviso('Guardado', 'Slot ' + sid + ' eliminado.', 3000);
    return d;
  }).catch(() => {
    aeroAviso('Guardado', 'Sin conexión; no se eliminó el slot.', 3500);
    return null;
  });
}

(function bentoEnganchar() {
  const el = document.getElementById('bento-hub');
  if (!el) return;
  bentoCargarListaSaves();
  el.addEventListener('pointerdown', e => {
    if (e.target && e.target.closest && e.target.closest('button')) return;
    const slotEl = e.target && e.target.closest && e.target.closest('.bento-slot[data-slot-id]');
    if (!slotEl) return;
    bentoIniciarLongPress(slotEl.dataset.slotId, e.clientX, e.clientY, slotEl);
  });
  el.addEventListener('pointermove', e => bentoMoverLongPress(e.clientX, e.clientY));
  el.addEventListener('pointerup', () => bentoCancelarLongPress());
  el.addEventListener('pointerleave', () => bentoCancelarLongPress());
  el.addEventListener('pointercancel', () => bentoCancelarLongPress());
  el.addEventListener('contextmenu', e => {
    if (e.target && e.target.closest && e.target.closest('.bento-slot[data-slot-id]')) e.preventDefault();
  });
  el.addEventListener('click', e => {
    if (bentoLp.disparado) { bentoLp.disparado = false; e.preventDefault(); return; }
    const confDel = e.target.closest && e.target.closest('[data-bento-confirmar-del]');
    if (confDel) { bentoEliminarSlot(confDel.dataset.bentoConfirmarDel); return; }
    if (e.target.closest && e.target.closest('[data-bento-cancelar-del]')) {
      bentoEstado.confirmarEliminarSlot = null;
      bentoPintar();
      return;
    }
    const accEl = e.target.closest && e.target.closest('[data-bento-acc]');
    if (accEl) {
      const acc = accEl.dataset.bentoAcc;
      if (acc === 'libre') {
        bentoEstado.vueloLibreActivo = true;
        bentoEstado.visible = false;
        bentoPintar();
      } else if (acc === 'preparativo') {
        const orig = (document.getElementById('bento-orig') || {}).value || '';
        const dest = (document.getElementById('bento-dest') || {}).value || '';
        const aero = (document.getElementById('bento-aero') || {}).value || 'AVA';
        const avion = (document.getElementById('bento-avion') || {}).value || 'A320';
        const modo = (document.getElementById('bento-modo') || {}).value || 'dia_normal';
        const combRaw = (document.getElementById('bento-comb') || {}).value;
        const cargaRaw = (document.getElementById('bento-carga') || {}).value;
        bentoEnviarPreparativo({
          perfil: bentoEstado.perfil,
          origen_icao: orig, destino_icao: dest,
          aerolinea_icao: aero, avion_icao: avion, modo_jornada: modo,
          combustible_objetivo_kg: combRaw ? Number(combRaw) : null,
          peso_carga_borrador_kg: cargaRaw ? Number(cargaRaw) : null,
        });
      } else if (acc === 'guardar') {
        bentoGuardarJornada();
      }
      return;
    }
    const loadEl = e.target.closest && e.target.closest('[data-bento-cargar]');
    if (loadEl) { bentoRestaurarSlot(loadEl.dataset.bentoCargar, null, false); return; }
    const inspEl = e.target.closest && e.target.closest('[data-bento-inspeccionar]');
    if (inspEl) { bentoRestaurarSlot(inspEl.dataset.bentoInspeccionar, null, true); }
  });
})();
