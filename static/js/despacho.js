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
let dspOrigen = '';           // origen elegido explícitamente (p. ej. "Usar como origen" en mapa)
let dspDestino = '';          // destino opcional elegido desde el mapa de red de rutas
let dspCancelarArmado = false;  // "Cancelar viaje" pide un segundo toque (sin confirm())
let dspTipoViaje = 'aerolinea';  // ¿Qué vuelas hoy?: aerolinea | charter | carga | evento | libre (2026-12-21)
// Evento especial (server/eventos.py): cuál, y lo que cambiaste a mano. Lo que no tocas sale de sus valores
let dspEvento = { clave: 'entrega', mio: {} };
let dspPestana = 'viaje';     // contenido que se pinta: viaje | pasajeros | anuncios | hoja | carrera | prueba
let dspHoja = null;           // última respuesta de /api/servicio
let dspUltimoError = null;    // último motivo de error en Viaje (persiste al cambiar a Viaje tras fallo del Hub)
let dspUltimaRev = null;      // última despacho_rev vista en /api/state

function dspSincronizarRev(rev) {
  if (rev == null) return false;
  if (dspUltimaRev === null) {
    dspUltimaRev = rev;
    return false;
  }
  if (dspUltimaRev !== rev) {
    dspUltimaRev = rev;
    dspPedir('/api/despacho');
    return true;
  }
  return false;
}

// Cada orden dice con qué piloto está esta pantalla. Si otra cambió de piloto mientras esta dormía, el servidor no
// toca el viaje del que no es (_pantalla_al_dia en app.py) y la pantalla se pone al día (2026-12-24).
function dspCabeceras() {
  const p = dspDatos && dspDatos.perfil && dspDatos.perfil.id;
  return Object.assign({ 'Content-Type': 'application/json' }, p ? { 'X-Piloto': p } : {});
}
function dspOtroPiloto(d) {
  if (!d || d.codigo !== 'otro_piloto') return false;
  dspAlCambiarPiloto();
  aeroAviso('Cambió el piloto', d.motivo, 6000);
  return true;
}

function dspCambiarVueloLibre(activo) {
  return dspPedir('/api/despacho/vuelo_libre', { activo: !!activo });
}

try {
  const mGuardado = localStorage.getItem('dsp-modo');
  // 2026-12-21: sin selector de Jornada (el usuario nunca usa el vuelo rápido): siempre día normal,
  // que ya trae días cortos de 1-2 tramos. El chárter pide su vuelo rápido aparte.
  void mGuardado;
  dspMinutos = localStorage.getItem('dsp-minutos') || '';
  dspAerolinea = localStorage.getItem('dsp-aerolinea');
  dspAlcance = localStorage.getItem('dsp-alcance') || '';
  dspTipo = localStorage.getItem('dsp-tipo') || '';
  // Al recargar volvía a Aerolínea sin que se notara y el viaje salía a un destino al azar
  const tv = localStorage.getItem('dsp-tipo-viaje');
  if (['charter', 'carga', 'evento', 'libre'].includes(tv)) dspTipoViaje = tv;
} catch (e) { /* sin almacenamiento: se usan los valores por defecto */ }

// ---- Logos de aerolínea (static/logos, /api/logos): en la página van en vez del nombre
// (lo pidió el usuario el 2026-12-17). El nombre queda en alt/title. Sin logo, un avioncito
// genérico con el nombre al lado (solo el ícono no dejaba saber cuál era).
let AERO_LOGOS = {};
fetch('/api/logos').then(r => r.json()).then(d => {
  AERO_LOGOS = d || {};
  if (typeof dspPintar === 'function') dspPintar();
}).catch(() => {});
// ---- Tema de la aerolínea ----
// [sobre papel, sobre el vidrio]. Salen del logo (tools/colores_logos.py); a mano, las de la red propia
// que no tienen logo o cuyo logo no es del color por el que se las conoce.
let AERO_COLORES = {};
const AERO_COLOR_MANO = { avianca: ['#d4002a', '#f36c72'], latam: ['#1b0088', '#9d92f2'], jetsmart: ['#c8102e', '#ef6d79'], satena: ['#0a3d91', '#5b9be8'] };
fetch('/static/logos/colores.json').then(r => r.json()).then(d => { AERO_COLORES = d || {}; aeroTema(); }).catch(() => {});
function aeroColor(slug, nombre) {
  const c = AERO_COLOR_MANO[aeroSlug(slug)] || AERO_COLOR_MANO[aeroSlug(nombre)];
  if (c) return c;
  const m = /\/([^/]+)\.png/.exec(aeroLogoUrl(slug, nombre) || '');
  return (m && AERO_COLORES[m[1]]) || null;
}
// El panel toma el color de la aerolínea del viaje; sin viaje, el de siempre
function aeroTema() {
  const el = document.querySelector('#aero-modal .aero-card');
  if (!el) return;
  const v = dspDatos && dspDatos.estado && dspDatos.estado.viaje, c = v ? aeroColor(v.aerolinea, v.aerolinea_nombre) : null;
  el.classList.toggle('con-tema', !!c);
  if (c) { el.style.setProperty('--al', c[0]); el.style.setProperty('--al-luz', c[1]); }
}
function aeroSlug(s) {
  return String(s || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, ' ').trim().replace(/ /g, '_');
}
function aeroLogoUrl(slug, nombre) {
  return AERO_LOGOS[slug] || AERO_LOGOS[aeroSlug(nombre)] || AERO_LOGOS[aeroSlug(slug)] || null;
}
// Estos logos son de letras muy oscuras: sobre el vidrio no se leen y va su versión clara.
// Sobre papel blanco (`papel`) va el de siempre.
const AERO_LOGO_LUZ = { LA: 1, JA: 1 };
function aeroLogo(slug, nombre, grande, papel) {
  const n = String(nombre || slug || '');
  const t = n.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
  let url = aeroLogoUrl(slug, nombre);
  if (url && !papel) url = url.replace(/logos\/(\w+)\.png$/, (t0, c) => (AERO_LOGO_LUZ[c] ? 'logos/luz/' + c + '.png' : t0));
  if (url) return '<img class="aero-logo' + (grande ? ' grande' : '') + '" src="' + url + '" alt="' + t + '" title="' + t + '">';
  return '<span class="aero-logo-gen' + (grande ? ' grande' : '') + '" title="' + t + '"><svg viewBox="0 0 24 24" aria-hidden="true">'
    + '<path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></svg>' + t + '</span>';
}

function dspEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// Segundos desde medianoche (hora del sim) -> "07:05"
// Terminado un tramo, no hay que esperar en la puerta a que se haga la hora del siguiente
function dspHtmlAdelantar(d) {
  if (!d || d.adelanto == null) return '';
  return '<button type="button" class="dsp-btn dsp-sec" data-acc="adelantar">Adelantar la hora a las ' + dspHora(d.adelanto) + '</button>';
}
// A qué hora se llega, en la del destino (`llega_h` la pone el servidor solo si allá es otra hora)
const dspLlega = t => dspHora(t.llega_h != null ? t.llega_h : t.sta);
const dspLlegaDe = (t, sep) => (t.llega_de ? (sep || ', ') + dspEsc(t.llega_de) : '');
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

function dspResumenViajeActivo(d) {
  const est = d && d.estado;
  const v = est && est.viaje;
  const tramos = v && Array.isArray(v.tramos) ? v.tramos : [];
  const actual = Number((est && est.tramo) || 0);
  const activo = tramos.length > 0 && actual < tramos.length;
  if (!activo) {
    return { activo: false, texto: 'Guardar jornada', title: 'Sin viaje activo', tramoActual: 0, totalTramos: 0 };
  }
  return {
    activo: true,
    texto: 'Guardar jornada (Tramo ' + (actual + 1) + '/' + tramos.length + ')',
    title: 'Guardar jornada actual (Tramo ' + (actual + 1) + ' de ' + tramos.length + ')',
    tramoActual: actual + 1,
    totalTramos: tramos.length,
  };
}

// Solo entre tramos: antes del primero no hay nadie que baje ni avión que despachar
function dspHtmlTurnaroundEnViaje(est) {
  const v = est && est.viaje;
  if (est && (!v || !(est.tramo > 0) || est.tramo >= (v.tramos || []).length)) return '';
  if (typeof cabHtmlTurnaround === 'function' && typeof cabTurnaroundEstado !== 'undefined' && cabTurnaroundEstado) {
    return cabHtmlTurnaround(cabTurnaroundEstado);
  }
  if (typeof cabTrError !== 'undefined' && cabTrError) {
    return '<div class="dsp-tr-error" role="status"><span>' + dspEsc(cabTrError) + '</span>'
      + '<button type="button" class="dsp-btn dsp-sec" data-cab-tr-reintentar="1">Reintentar</button></div>';
  }
  return '';
}
// "Repuestos · 1 t"; sin peso, solo el nombre ("Avión vacío")
function dspTxtCarga(c, sep) {
  return dspEsc(c.nombre) + (c.kg ? sep + (c.kg / 1000).toLocaleString('es', { maximumFractionDigits: 1 }) + ' t' : '');
}
// El viaje del día (icono Viaje): avión y librea arriba, y los tramos en la tarjeta "Tu día"
function dspHtmlViaje(est, avionAjeno) { return dspHtmlViajeDia(est, avionAjeno); }
function dspHtmlViajeDia(est, avionAjeno) {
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
  const avisoAjenoHtml = avionAjeno && avionAjeno.cargado && avionAjeno.viaje
    ? '<div class="dsp-aviso-ajeno" role="status">Tienes cargado ' + dspEsc(avionAjeno.cargado)
      + '; este viaje es en ' + dspEsc(avionAjeno.viaje)
      + '. Lo que vueles con ese avión no cuenta como tramo.</div>' : '';
  let h = '<div class="dsp-viaje">'
    + '<div class="dsp-quien">Piloto de ' + aeroLogo(v.aerolinea, v.aerolinea_nombre, true)
    + (v.sin_red ? '<span class="dsp-etq">sin red: vuelos de la región</span>' : '') + '</div>'
    + '<div class="dsp-avion"><b>' + dspEsc(v.tipo_nombre) + '</b><span>Carga en MSFS: ' + librea + '</span></div>'
    + avisoAjenoHtml
    + resumenJornadaHtml + avisoCompHtml
    + '<div class="aero-sec"><div class="aero-sec-t">Tu día' + (v.tipo_dia && DSP_TIPO_DIA[v.tipo_dia] ? '<em>' + dspEsc(DSP_TIPO_DIA[v.tipo_dia]) + '</em>' : '')
    + '</div><div class="dsp-tramos">';
  v.tramos.forEach((t, i) => {
    const hecho = i < actual || t.estado !== 'pendiente';
    h += '<div class="dsp-tramo' + (i === actual && !terminado ? ' dsp-actual' : '') + (hecho ? ' dsp-hecho' : '') + '">'
      + dspIconoTramo(t, i, actual)
      + '<span class="dsp-t-main"><span class="dsp-t-ruta">' + dspEsc(t.vuelo) + ' · ' + dspEsc(t.origen) + ' → ' + dspEsc(t.destino) + '</span>'
      + '<span class="dsp-t-sub">' + dspEsc(t.origen_nombre) + ' → ' + dspEsc(t.destino_nombre) + ' · '
      + t.dist_nm + ' NM · ' + dspDuracion(t.bloque_min)
      + (t.carga ? ' · 📦 ' + dspTxtCarga(t.carga, ' ') : '')
      + '</span></span>'
      + '<span class="dsp-t-hora">' + (hecho ? dspPuntualidad(t)
        : '<b>' + dspHora(t.std) + '</b><span>llega ' + dspLlega(t) + dspLlegaDe(t) + '</span>') + '</span>'
      + '</div>';
  });
  h += '</div></div>';
  if (terminado) {
    h += '<div class="dsp-fin">Viaje terminado. Pide el siguiente cuando quieras.</div>';
  } else {
    const t = v.tramos[actual];
    h += '<div class="dsp-acciones">'
      + '<button type="button" class="dsp-btn dsp-prim" data-acc="ruta">' + (planConRuta(t) ? 'Ver mi ruta en el mapa' : 'Trazar ruta a ' + dspEsc(t.destino)) + '</button>'
      + '<button type="button" class="dsp-btn dsp-sec' + (dspCancelarArmado ? ' dsp-peligro' : '') + '" data-acc="cancelar">'
      + (dspCancelarArmado ? '¿Seguro? Toca otra vez' : 'Cancelar viaje') + '</button>' + dspHtmlOtraCosa(est)
      + '</div>'
      + '<div class="dsp-nota">El tramo queda hecho solo al aterrizar en ' + dspEsc(t.destino)
      + ' y quedarte quieto. A tiempo = llegar hasta 15 min después de la hora.</div>'
      + dspHtmlCabinaAntes();
  }
  h += dspHtmlTurnaroundEnViaje(est);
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
function dspHtmlForm(d, tipoViaje) {
  const est = d.estado || {};
  // El piloto contratado solo vuela para su aerolínea (Etapa F): el selector ofrece esa.
  // Un chárter va por fuera del contrato: ahí salen todas (lo pidió el usuario, 2026-12-23).
  const suya = tipoViaje !== 'charter' && d.perfil && d.perfil.aerolinea;
  const aero = suya && d.flota.aerolineas.some(a => a.slug === suya)
    ? d.flota.aerolineas.filter(a => a.slug === suya) : d.flota.aerolineas;
  const elegida = aero.some(a => a.slug === dspAerolinea) ? dspAerolinea
    : (est.aerolinea && aero.some(a => a.slug === est.aerolinea) ? est.aerolinea : (aero[0] && aero[0].slug));
  const activo = est.viaje && (est.tramo || 0) < est.viaje.tramos.length;
  // Lo que escribiste manda: antes el tramo pendiente lo tapaba al repintar
  const posicion = dspOrigen || (activo ? est.viaje.tramos[est.tramo].origen : null)
    || d.posicion_detectada || est.posicion || '';
  const quedan = Math.max(0, (est.limite_cambios || 0) - (est.cambios_usados || 0));
  const hora = d.hora_sim != null ? '<em>Hora del sim ' + dspHora(d.hora_sim) + '</em>' : '';
  let h = '<div class="aero-sec"><div class="aero-sec-t">' + (activo ? 'Pedir otro viaje' : 'Nuevo viaje') + hora + '</div>'
    + '<div class="dsp-form">'
    + '<div class="dsp-campo"><label for="dsp-aero">Aerolínea <i class="dsp-logo-sel" id="dsp-aero-logo">' + (elegida ? aeroLogo(elegida, (aero.find(a => a.slug === elegida) || {}).nombre) : '') + '</i></label><div class="dsp-aero-row"><select id="dsp-aero">';
  let separado = false;
  aero.forEach(a => {
    if (!a.red && !separado) { h += '<option disabled>── sin red de rutas ──</option>'; separado = true; }
    h += '<option value="' + dspEsc(a.slug) + '"' + (a.slug === elegida ? ' selected' : '') + '>'
      + dspEsc(a.nombre) + '</option>';
  });
  h += '</select><button class="dsp-btn dsp-sec dsp-rutas-btn" type="button" data-acc="ver-rutas"' + (elegida ? '' : ' disabled')
    + ' aria-label="Ver red de rutas" title="Ver red de rutas">'
    + '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    + '<polygon points="3 6 9 3 15 6 21 3 21 18 15 21 9 18 3 21"/><line x1="9" y1="3" x2="9" y2="18"/><line x1="15" y1="6" x2="15" y2="21"/>'
    + '</svg></button></div></div>'
    + '<label class="dsp-campo"><span>Avión</span><select id="dsp-tipo">'
    + dspOpcionesTipo(aero.find(a => a.slug === elegida)) + '</select></label>'
    + '<label class="dsp-campo dsp-pos"><span>Estás en' + (d.posicion_detectada ? ' <i>(detectado)</i>' : '') + '</span>'
    // autocorrect off: el corrector del iPad cambia los códigos (SKRG) por lo que le parece
    + '<input id="dsp-pos" maxlength="4" autocapitalize="characters" autocomplete="off" autocorrect="off" spellcheck="false" value="' + dspEsc(posicion) + '"></label>'
    // Destino: en Aerolínea y Carga lo pone la app (lo pidió el usuario); en Chárter lo eliges
    // tú; en el icono Viaje (sin tipoViaje) queda opcional como antes.
    + (tipoViaje === 'charter'
      ? '<label class="dsp-campo dsp-pos"><span>Destino</span><input id="dsp-dest" maxlength="4" autocapitalize="characters" autocomplete="off" autocorrect="off" spellcheck="false" value="' + dspEsc(dspDestino) + '" placeholder="ICAO"></label>'
      : tipoViaje ? '' : '<label class="dsp-campo dsp-pos"><span>Destino (opcional)</span>'
      + '<input id="dsp-dest" maxlength="4" autocapitalize="characters" autocomplete="off" autocorrect="off" spellcheck="false" value="' + dspEsc(dspDestino) + '" placeholder="Auto"></label>')
    + '</div>'
    // En un chárter la red de la aerolínea no pinta nada: ni aviso ni nacional/internacional
    + (tipoViaje === 'charter' ? '' : dspHtmlPrevalidacionPar(elegida, posicion, dspDestino));
  if (d.perfil) {
    h += '<div class="dsp-nota car-quien">' + (tipoViaje === 'charter'
      ? 'Un chárter lo vuelas con cualquier aerolínea de tu flota. Tu contrato no cambia.' : suya
      ? 'Como piloto de ' + aeroLogo(suya, d.perfil.aerolinea_nombre) + ' solo vuelas para ella. Para cambiar, ve a <b>Carrera</b>.'
      : 'El primer viaje que pidas te deja contratado por esa aerolínea.') + '</div>';
  }
  // Sin selector de Jornada (2026-12-21): siempre día normal, que ya varía (corto, típico, pesado...)
  if (tipoViaje !== 'charter') {
    h += '<div class="dsp-tiempos"><div class="dsp-tiempo"><span>Vuelos</span><div class="seg">';
    [['', 'Todos'], ['nacional', 'Nacionales'], ['internacional', 'Internacionales']].forEach(([v, txt]) => {
      h += '<button type="button" class="dsp-chip' + (dspAlcance === v ? ' on' : '') + '" data-acc="alcance" data-alc="' + v + '">' + txt + '</button>';
    });
    h += '</div></div></div>';
  }
  h += '<button type="button" class="dsp-btn dsp-prim dsp-asignar" data-acc="asignar">'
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
      + '<button type="button" class="dsp-btn dsp-prim" data-acc="flota">Buscar mis aviones</button></div>';
  }
  const gj = dspResumenViajeActivo(d);
  const sugHtml = dspHtmlSugerencias(d);
  // Sin nada pendiente también se elige aquí qué volar: antes solo se podía en Antes de salir, y al
  // terminar un vuelo no había cómo cambiar de modo
  return err + sugHtml + dspHtmlViaje(d.estado, d.avion_ajeno) + (gj.activo ? dspHtmlForm(d) : dspHtmlElegir(d))
    // Guardar jornada solo con un viaje que guardar (deshabilitado era una fila más para bajar)
    + '<div class="dsp-hub-bar">'
    + (gj.activo ? '<button type="button" class="dsp-chip" data-acc="guardar-jornada" title="' + dspEsc(gj.title) + '">' + dspEsc(gj.texto) + '</button>' : '')
    + '<button type="button" class="dsp-chip" data-acc="abrir-hub">Volver al Hub</button>'
    + '</div>'
    + (d.flota.errores && d.flota.errores.length
      ? '<div class="dsp-nota">flota.txt: ' + d.flota.errores.length + ' línea(s) no entendidas — ' + dspEsc(d.flota.errores[0]) + '</div>' : '');
}

// Avisos de arriba (plan de MSFS para usar, vuelo libre activo): en Viaje y en Antes de salir
// Lo que pide Operaciones entre dos tramos (server/imprevistos.py). Sale en Antes de salir y en la
// Llegada; decir que no deja el viaje como estaba.
let dspImprevistoVisto = '';
// Cambio de copiloto en la escala: solo se avisa, no hay nada que decidir
function dspHtmlRelevo(d) {
  const r = d && d.relevo;
  return r ? '<div class="aero-sec dsp-imprevisto" role="status"><div class="aero-sec-t">Operaciones</div><b>Cambio de copiloto</b><p>'
    + dspEsc(r.sale) + ' termina su jornada aquí. Sigues con ' + dspEsc(r.entra) + '.</p></div>' : '';
}
function dspHtmlImprevisto(d) {
  const p = d && d.imprevisto;
  if (!p) return dspHtmlRelevo(d);
  return dspHtmlRelevo(d) + '<div class="aero-sec dsp-imprevisto" role="status"><div class="aero-sec-t">Operaciones</div><b>' + dspEsc(p.titulo) + '</b><p>'
    + dspEsc(p.texto) + '</p><div class="dsp-acciones"><button type="button" class="dsp-btn dsp-prim" data-acc="imprevisto" data-si="1">' + dspEsc(p.si)
    + '</button><button type="button" class="dsp-btn dsp-sec" data-acc="imprevisto" data-si="0">' + dspEsc(p.no) + '</button></div></div>';
}
function dspAvisarImprevisto(d) {
  const p = d && d.imprevisto, id = p ? p.viaje + '|' + p.tramo + '|' + p.clave : '';
  if (id && id !== dspImprevistoVisto) aeroAviso('Operaciones', p.titulo + '. Respóndeles en el modo aerolínea.', 8000);
  dspImprevistoVisto = id;
}

// Viaje en pausa (2026-12-23): sale donde se elige vuelo y en la Llegada. Pueden ser varios (el día
// de aerolínea y uno de carga): el último es `pausado` y el de antes va dentro, en `antes`
function dspHtmlPausado(est) {
  if (!est || !est.pausado || (est.viaje && (est.tramo || 0) < est.viaje.tramos.length)) return '';
  let h = '';
  for (let p = est.pausado, i = 0; p; p = p.antes, i++) {
    const t = p.viaje.tramos[p.tramo];
    h += '<div class="dsp-plan-sugerido"><span>En pausa: tu viaje de ' + (p.viaje.tipo_viaje === 'carga' ? 'carga de ' : '')
      + dspEsc(p.viaje.aerolinea_nombre || '') + (p.viaje.evento_nombre ? ' (' + dspEsc(p.viaje.evento_nombre.toLowerCase()) + ')' : '') + '. Sigue <b>' + dspEsc(t.origen) + ' → ' + dspEsc(t.destino) + '</b></span>'
      + '<button type="button" class="dsp-btn dsp-sec" data-acc="seguir-viaje" data-cual="' + i + '">Seguir ese viaje</button></div>';
  }
  return h;
}
// Un chárter no se pausa: se cancela (se vuelve a pedir en un momento)
function dspHtmlOtraCosa(est) {
  const v = est && est.viaje, activo = v && (est.tramo || 0) < v.tramos.length;
  if (activo && v.tipo_viaje === 'charter') return '';
  return '<button type="button" class="dsp-btn dsp-sec" data-acc="otra-cosa">Volar otra cosa</button>';
}

function dspHtmlSugerencias(d) {
  let sugHtml = dspHtmlPausado(d.estado);
  if (d.plan_msfs_sugerido && d.plan_msfs_sugerido.origen && d.plan_msfs_sugerido.destino) {
    sugHtml += '<div class="dsp-plan-sugerido"><span>Plan en MSFS: <b>'
      + dspEsc(d.plan_msfs_sugerido.origen) + ' → ' + dspEsc(d.plan_msfs_sugerido.destino) + '</b></span>'
      + '<button type="button" class="dsp-btn dsp-sec" data-acc="usar-plan-msfs">Usar plan de MSFS</button></div>';
  }
  if (d.vuelo_libre) {
    sugHtml += '<div class="dsp-plan-sugerido"><span>Modo vuelo libre activo (MSFS no crea viajes solo).</span>'
      + '<button type="button" class="dsp-btn dsp-sec" data-acc="salir-vuelo-libre">Salir de vuelo libre</button></div>';
  }
  return sugHtml;
}

// ---- Antes de salir (2026-12-21): lo único que hace falta en la puerta ----
// El tramo que toca con sus horas, el día con un "Ver ruta" por tramo y, sin viaje, "¿Qué
// vuelas hoy?". Sin "Escuchar" (no servía) ni cancelar (está en el icono Viaje).
const DSP_TIPOS_VIAJE = [['aerolinea', 'Aerolínea', 'Lo que te asigne tu aerolínea'],
  ['charter', 'Chárter', 'Tú eliges el destino'], ['carga', 'Carga', 'Sin pasajeros, con manifiesto'],
  ['evento', 'Eventos', 'Entregas y vuelos especiales'],
  ['libre', 'Libre', 'Sin viaje ni aerolínea']];
const DSP_TIPO_DIA = { corto: 'Día corto', tipico: 'Día típico', pesado: 'Día pesado', ida_vuelta: 'Ida y vuelta',
  largo_radio: 'Largo radio' };
// El avión con sus asientos también antes de salir (ahí se ve el embarque): el usuario lo
// extrañaba fuera del crucero. Sin pasajeros (carga) o sin plano todavía, no se muestra.
function dspHtmlCabinaAntes() {
  if (typeof paxHtmlCabinaSec !== 'function' || typeof paxDatos === 'undefined' || !paxDatos || paxDatos.sin_pasajeros) return '';
  return paxHtmlCabinaSec(paxDatos);
}
function dspHtmlAntes(d, avionAjeno, error) {
  if (!d || !d.flota || !d.flota.existe || !d.flota.aerolineas.length) return dspHtml(d, error);
  const est = d.estado || {}, v = est.viaje, actual = est.tramo || 0;
  let h = (error ? '<div class="dsp-error">' + dspEsc(error) + '</div>' : '') + dspHtmlSugerencias(d) + dspHtmlImprevisto(d);
  if (planHayPapel(est)) return h + planHtmlPapel(d);     // asignación sin firmar (plan.js)
  if (v && actual < v.tramos.length) {
    const t = v.tramos[actual];
    const librea = v.librea ? dspEsc(v.librea) : 'cualquier librea';
    h += '<div class="aero-sec dsp-antes">'
      + '<div class="dsp-antes-cab">' + aeroLogo(v.aerolinea, v.aerolinea_nombre, true)
      + '<span><b>' + dspEsc(v.tipo_nombre || '') + '</b><small>Carga en MSFS: ' + librea + '</small></span></div>'
      + (avionAjeno && avionAjeno.cargado && avionAjeno.viaje
        ? '<div class="dsp-aviso-ajeno" role="status">Tienes cargado ' + dspEsc(avionAjeno.cargado) + '; este viaje es en '
          + dspEsc(avionAjeno.viaje) + '. Lo que vueles con ese avión no cuenta como tramo.</div>' : '')
      + (d.especial ? '<div class="dsp-especial" role="status"><i>' + dspEsc(d.especial.icono) + '</i><span><b>' + dspEsc(d.especial.titulo)
        + '</b><small>' + dspEsc(d.especial.detalle) + '</small></span></div>' : '')
      + '<div class="dsp-antes-ruta"><div><b>' + dspEsc(t.origen) + '</b><small>' + dspEsc(t.origen_nombre || '') + '</small><em>sale ' + dspHora(t.std) + '</em></div>'
      + '<div class="dsp-antes-linea"><span>' + dspEsc(t.vuelo) + '</span><i></i><small>' + t.dist_nm + ' NM · ' + dspDuracion(t.bloque_min) + '</small></div>'
      + '<div><b>' + dspEsc(t.destino) + '</b><small>' + dspEsc(t.destino_nombre || '') + '</small><em>llega ' + dspLlega(t) + dspLlegaDe(t) + '</em></div></div>'
      + (t.carga || t.pax_evento ? '<div class="dsp-nota">' + [t.pax_evento ? '👥 ' + t.pax_evento + ' pasajeros' : '', t.carga ? '📦 ' + dspTxtCarga(t.carga, ' · ') : '',
        t.crucero_ft ? 'Crucero FL' + t.crucero_ft / 100 + (t.escalones || []).map(x => ' → ' + x[1] / 100).join('') : ''].filter(Boolean).join(' · ') + '</div>' : '')
      + planHtmlCarga(t)
      + (planCargadoDe(t) || (t.plan && t.plan.firmado && routeTarget) ? pilHtml() : '')
      + '<div class="dsp-acciones"><button type="button" class="dsp-btn dsp-sec" data-acc="ruta">' + (planConRuta(t) ? 'Ver mi ruta en el mapa' : 'Trazar ruta a ' + dspEsc(t.destino)) + '</button>'
      + '<button type="button" class="dsp-btn dsp-prim" data-acc="pestana" data-p="plan">'
      + (t.plan && t.plan.firmado && t.plan.par === t.origen + '-' + t.destino ? 'Ver el plan firmado' : 'Preparar el vuelo') + '</button>' + dspHtmlAdelantar(d) + dspHtmlOtraCosa(est) + '</div>'
      + '</div>' + (typeof tieHtml === 'function' ? tieHtml('salida') : '');
    const linea = [v.evento_nombre || DSP_TIPO_DIA[v.tipo_dia] || (v.tramos.length > 1 ? 'Día normal' : 'Vuelo rápido'),
      'Tramo ' + (actual + 1) + ' de ' + v.tramos.length];
    if (v.pernocta) linea.push('Duermes fuera de base');
    h += '<div class="aero-sec"><div class="aero-sec-t">Tu día<em>' + dspEsc(linea.join(' · ')) + '</em></div><div class="dsp-tramos">';
    v.tramos.forEach((x, i) => {
      const hecho = i < actual || x.estado !== 'pendiente';
      h += '<div class="dsp-tramo' + (i === actual ? ' dsp-actual' : '') + (hecho ? ' dsp-hecho' : '') + '">' + dspIconoTramo(x, i, actual)
        + '<span class="dsp-t-main"><span class="dsp-t-ruta">' + dspEsc(x.vuelo) + ' · ' + dspEsc(x.origen) + ' → ' + dspEsc(x.destino) + '</span>'
        + '<span class="dsp-t-sub">' + (hecho ? dspPuntualidad(x) : dspHora(x.std) + ' → ' + dspLlega(x) + dspLlegaDe(x) + ' · ' + dspDuracion(x.bloque_min)) + '</span></span>'
        + '<button type="button" class="dsp-chip dsp-ver-ruta" data-ver-ruta="' + i + '">Ver ruta</button></div>';
    });
    return h + '</div></div>' + avionHtml(d.ficha_avion) + dspHtmlCabinaAntes() + dspHtmlTurnaroundEnViaje(d && d.estado);
  }
  return h + dspHtmlElegir(d) + avionHtml(d.ficha_avion);
}
function dspHtmlElegir(d) {
  let h = '<div class="aero-sec"><div class="aero-sec-t">¿Qué vuelas hoy?</div><div class="dsp-tipos-viaje">';
  DSP_TIPOS_VIAJE.forEach(([k, txt, sub]) => {
    h += '<button type="button" class="dsp-tipo-viaje' + (dspTipoViaje === k ? ' on' : '') + '" data-acc="tipo-viaje" data-tipo-viaje="' + k + '">'
      + '<b>' + txt + '</b><small>' + sub + '</small></button>';
  });
  h += '</div></div>';
  if (dspTipoViaje === 'libre') {
    return h + '<div class="aero-sec"><p class="dsp-nota">Vuela lo que quieras: sin viaje, sin aerolínea y sin que el plan de MSFS arme nada solo.</p>'
      + (d.vuelo_libre ? '' : '<button type="button" class="dsp-btn dsp-prim" data-acc="entrar-vuelo-libre">Volar libre</button>') + '</div>';
  }
  return h + (dspTipoViaje === 'evento' && d.eventos ? dspHtmlEvento(d) : dspHtmlForm(d, dspTipoViaje));
}

// ---- Eventos especiales (2026-12-31): entrega de un avión nuevo, inaugural... ----
// Todo llega lleno con lo normal de ese evento; lo que cambies manda hasta que elijas otro.
function dspEventoValores(d) {
  const x = d.eventos, e = x.lista.find(q => q.clave === dspEvento.clave) || x.lista[0], mio = dspEvento.mio;
  const aeros = d.flota.aerolineas, a = aeros.find(q => q.slug === dspAerolinea)
    || aeros.find(q => q.slug === ((d.perfil && d.perfil.aerolinea) || (d.estado || {}).aerolinea)) || aeros[0];
  const tipos = (a.tipos || []).map(t => t.tipo);
  let tipo = tipos.includes(dspTipo) ? dspTipo : '';
  if (!tipo && e.clave === 'entrega') tipo = tipos.includes(x.preferido[a.slug]) ? x.preferido[a.slug] : tipos[0] || '';
  if (!tipo) tipo = tipos[0] || '';
  const fab = x.fabricas[tipo], base = x.bases[a.slug] || '', caben = x.asientos[tipo + '/' + a.slug] || x.asientos[tipo] || 0;
  const lugar = k => k === 'fabrica' ? (fab ? fab.icao : '') : k === 'base' ? base : k === 'aqui' || !k ? '' : k;
  const aqui = d.posicion_detectada || (d.estado || {}).posicion || '';
  const o = (n, v) => (mio[n] != null ? mio[n] : v == null ? '' : String(v));
  const pax = e.pasajeros > 0 && e.pasajeros < 1 ? Math.round(caben * e.pasajeros) : Math.min(e.pasajeros, caben || e.pasajeros);
  const desde = o('desde', e.desde === 'fabrica' ? lugar('fabrica') : aqui);
  let hasta = lugar(e.hasta);
  if (hasta === desde) hasta = '';
  return { e: e, a: a, tipo: tipo, fab: fab, caben: caben, desde: desde, hasta: o('hasta', hasta), vuelo: o('vuelo', e.vuelo), pax: o('pax', pax),
    carga: o('carga', e.carga_t), nivel: o('nivel', e.nivel_ancho && x.anchos.includes(tipo) ? e.nivel_ancho : '') };
}
function dspHtmlEvento(d) {
  const x = d.eventos, v = dspEventoValores(d), est = d.estado || {}, activo = est.viaje && (est.tramo || 0) < est.viaje.tramos.length;
  let h = '<div class="aero-sec"><div class="dsp-eventos">' + x.lista.map(q => '<button type="button" class="dsp-tipo-viaje' + (q === v.e ? ' on' : '')
    + '" data-acc="evento" data-evento="' + dspEsc(q.clave) + '"><b><i>' + q.icono + '</i>' + dspEsc(q.corto) + '</b></button>').join('') + '</div></div>';
  const cas = (n, tit, val, mas) => '<label class="dsp-campo"><span>' + tit + '</span><input data-ev="' + n + '" autocomplete="off" autocorrect="off" spellcheck="false" value="' + dspEsc(val) + '"' + mas + '></label>';
  const icao = ' maxlength="4" autocapitalize="characters" placeholder="ICAO"', num = (m, p) => ' inputmode="' + (m || 'numeric') + '" maxlength="5"' + (p ? ' placeholder="' + p + '"' : '');
  let separado = false;
  const ops = d.flota.aerolineas.map(a => {
    const raya = !a.red && !separado ? '<option disabled>── sin red de rutas ──</option>' : '';
    if (!a.red) separado = true;
    return raya + '<option value="' + dspEsc(a.slug) + '"' + (a === v.a ? ' selected' : '') + '>' + dspEsc(a.nombre) + '</option>';
  }).join('');
  const nota = v.e.detalle + (v.e.clave === 'entrega' && v.fab && v.desde === v.fab.icao ? ' Este se entrega en ' + v.fab.nombre + ': carga el juego en ' + v.fab.icao + '.' : '');
  h += '<div class="aero-sec"><div class="aero-sec-t">' + dspEsc(v.e.nombre) + (d.hora_sim != null ? '<em>Hora del sim ' + dspHora(d.hora_sim) + '</em>' : '') + '</div>'
    + '<p class="dsp-ev-nota">' + dspEsc(nota) + '</p>'
    + '<div class="dsp-form"><label class="dsp-campo"><span>Aerolínea</span><select id="dsp-aero">' + ops + '</select></label>'
    + '<label class="dsp-campo"><span>Avión</span><select id="dsp-tipo">' + (v.a.tipos || []).map(t => '<option value="' + dspEsc(t.tipo) + '"' + (t.tipo === v.tipo ? ' selected' : '') + '>' + dspEsc(t.nombre) + '</option>').join('') + '</select></label></div>'
    + '<div class="dsp-form dsp-ev-datos">' + cas('desde', 'Sale de', v.desde, icao) + cas('hasta', 'Llega a', v.hasta, icao) + cas('vuelo', 'Vuelo', v.vuelo, num())
    + cas('pax', 'Pasajeros <i>máx. ' + v.caben + '</i>', v.pax, num()) + cas('carga', 'Carga (t)', String(v.carga).replace('.', ','), num('decimal')) + cas('nivel', 'Nivel (FL)', v.nivel, num('', 'Auto')) + '</div>'
    + '<button type="button" class="dsp-btn dsp-prim dsp-asignar" data-acc="armar-evento">' + (activo ? 'Armar este vuelo y dejar el otro en pausa' : 'Armar el vuelo') + '</button></div>';
  return h;
}
function dspPedirEvento(btn) {
  const v = dspEventoValores(dspDatos), t = s => String(s == null ? '' : s).trim(), n = s => (t(s) === '' ? null : t(s).replace(',', '.'));
  if (!t(v.hasta)) { dspPintar('Escribe a dónde llega.'); return; }
  dspPedir('/api/despacho/asignar', { aerolinea: v.a.slug, tipo: v.tipo || null, posicion: t(v.desde).toUpperCase(), destino: t(v.hasta).toUpperCase(), tipo_viaje: 'evento',
    evento: { clave: v.e.clave, pasajeros: n(v.pax), carga_t: n(v.carga), vuelo: n(v.vuelo), nivel: n(v.nivel) } }, btn).then(d => { if (d && d.ok) dspEvento.mio = {}; });
}

// "Ver ruta" de un tramo: la línea en el mapa (capa aero-tramo, aparte de la ruta del usuario).
// Se cierra el panel para verla; se borra al volver a abrirlo.
function dspVerRuta(i, m) {
  m = m || (typeof map !== 'undefined' ? map : null);
  const v = dspDatos && dspDatos.estado && dspDatos.estado.viaje;
  const t = v && v.tramos && v.tramos[i];
  if (!t || !m || typeof m.addSource !== 'function') return false;
  const prev = i > 0 ? v.tramos[i - 1] : null;
  const o = t.origen_lat != null ? [t.origen_lon, t.origen_lat]
    : (prev && prev.destino_lat != null ? [prev.destino_lon, prev.destino_lat] : null);
  if (!o || t.destino_lat == null) return false;
  const dd = [t.destino_lon, t.destino_lat];
  dspQuitarRuta(m);
  m.addSource('aero-tramo', { type: 'geojson', data: { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: [o, dd] } } });
  m.addLayer({ id: 'aero-tramo', type: 'line', source: 'aero-tramo',
    paint: { 'line-color': '#fbbf24', 'line-width': 3, 'line-dasharray': [2, 1.5] } });
  m.fitBounds([[Math.min(o[0], dd[0]), Math.min(o[1], dd[1])], [Math.max(o[0], dd[0]), Math.max(o[1], dd[1])]],
    { padding: 120, duration: 800 });
  return true;
}
function dspQuitarRuta(m) {
  m = m || (typeof map !== 'undefined' ? map : null);
  if (!m || typeof m.getLayer !== 'function') return;
  if (m.getLayer('aero-tramo')) m.removeLayer('aero-tramo');
  if (m.getSource('aero-tramo')) m.removeSource('aero-tramo');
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
  let html = '<div class="aero-sec dsp-rango"><span>' + (h.piloto ? 'Rango de ' + dspEsc(h.piloto) : 'Tu rango') + '</span><b>' + dspEsc(r.nombre) + '</b>'
    + '<i><em style="width:' + pct.toFixed(0) + '%"></em></i>'
    + '<small>' + (r.siguiente ? 'Faltan ' + r.faltan_h + ' h para ' + dspEsc(r.siguiente) : 'El rango más alto') + '</small></div>';
  if (h.reputacion) {
    const rep = h.reputacion;
    const repColor = rep.bajo_revision ? '#ef4444' : rep.indice >= 88 ? '#4ade80' : rep.indice >= 72 ? '#38bdf8' : rep.indice >= 52 ? '#a3e635' : '#fbbf24';
    html += '<div class="aero-sec dsp-rango dsp-rep-global"><span>Reputación acumulada · ' + rep.tasa_sin_emergencias + '% sin emergencias</span>'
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
  html += '<div class="aero-sec"><div class="aero-sec-t">Por aerolínea</div>';
  h.aerolineas.forEach(a => {
    const repTxt = a.reputacion ? (' · ' + a.reputacion.indice + '/100 ' + dspEsc(a.reputacion.rango)) : '';
    html += '<div class="dsp-fila"><b>' + aeroLogo(a.slug, a.nombre) + '</b><span>' + a.vuelos + ' vuelo' + (a.vuelos > 1 ? 's' : '')
      + ' · ' + String(a.horas).replace('.', ',') + ' h' + (a.puntualidad_pct != null ? ' · ' + a.puntualidad_pct + '% a tiempo' : '') + repTxt + '</span></div>';
  });
  html += '</div><div class="aero-sec"><div class="aero-sec-t">Por avión</div>';
  h.aviones.forEach(a => {
    html += '<div class="dsp-fila"><b>' + dspEsc(a.nombre) + '</b><span>' + a.vuelos + ' · ' + String(a.horas).replace('.', ',') + ' h</span></div>';
  });
  html += '</div><div class="aero-sec"><div class="aero-sec-t">Últimos vuelos</div>';
  h.ultimos.forEach(v => {
    const punt = v.desviado ? '<b class="dsp-mal">desviado</b>'
      : v.a_tiempo == null ? '' : v.a_tiempo ? '<b class="dsp-bien">a tiempo</b>' : '<b class="dsp-mal">+' + v.retraso_min + ' min</b>';
    const toque = v.fpm != null ? '<span style="color:' + calificarAterrizaje(v.fpm).color + '">' + v.fpm + ' ft/min</span>' : '';
    html += '<div class="dsp-tramo"><span class="dsp-t-main"><span class="dsp-t-ruta">' + dspEsc(v.vuelo) + ' · '
      + dspEsc(v.origen || '?') + ' → ' + dspEsc(v.destino || '?') + '</span><span class="dsp-t-sub">' + (v.evento ? dspEsc(v.evento) + ' · ' : '')
      + dspEsc(dspFecha(v.fecha)) + (v.aerolinea ? ' · ' + aeroLogo(null, v.aerolinea) : '') + (v.min ? ' · ' + dspDuracion(Math.round(v.min)) : '')
      + '</span></span><span class="dsp-t-hora">' + punt + toque
      + (v.estrellas ? '<span style="color:#fbbf24">' + '★'.repeat(v.estrellas) + ' ' + dspEsc(v.nota || '') + '</span>' : '')
      + '</span></div>';
  });
  return html + '</div>';
}

// ---- DOM ----
function dspPintar(error) {
  const body = document.getElementById('desp-body');
  if (!body) return;
  const errMostrar = error !== undefined ? error : dspUltimoError;
  body.innerHTML = dspPestana === 'hoja' ? dspHtmlHoja(dspHoja)
    : aeroVista === 'momento' ? dspHtmlAntes(dspDatos, dspDatos && dspDatos.avion_ajeno, errMostrar)
    : dspHtml(dspDatos, errMostrar);
  aeroTema();
}

function dspPedirHoja() {
  fetch('/api/servicio').then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) throw new Error('HTTP');
    return r.json();
  }).then(h => { dspHoja = h; if (dspPestana === 'hoja') dspPintar(); })
    .catch(() => { if (dspPestana === 'hoja') document.getElementById('desp-body').innerHTML = '<div class="dsp-error">Sin conexión con la app</div>'; });
}

function dspPedir(url, cuerpo, btn) {
  if (btn) { btn.disabled = true; btn.textContent = 'Un momento…'; }
  const op = cuerpo === undefined ? fetch(url)
    : fetch(url, { method: 'POST', headers: dspCabeceras(), body: JSON.stringify(cuerpo) });
  return op.then(r => {
    if (!r) return { ok: false, motivo: 'Sin respuesta del servidor.' };
    const status = typeof r.status === 'number' ? r.status : (r.ok ? 200 : 500);
    const parse = typeof r.json === 'function'
      ? r.json().catch(() => ({ ok: false, motivo: 'Error del servidor (HTTP ' + status + ').' }))
      : Promise.resolve({ ok: false, motivo: 'Error del servidor (HTTP ' + status + ').' });
    return parse.then(d => {
      if (typeof r.ok === 'boolean' && !r.ok) {
        return Object.assign({ ok: false, motivo: (d && d.motivo) || ('Error del servidor (HTTP ' + status + ').') }, d || {}, { ok: false });
      }
      return d;
    });
  }).then(d => {
    dspCancelarArmado = false;
    if (d && d.ok) {
      dspUltimoError = null;
      if (url === '/api/despacho/asignar') {
        dspOrigen = '';
        dspDestino = '';
        if (d.aviso) aeroAviso('Aviso de flota', d.aviso, 5500);
      }
      dspDatos = d; dspPintar(null);
      dspAvisarImprevisto(d);
      if (typeof copRevisarQuien === 'function') copRevisarQuien(d.copiloto);
      if (typeof planRevisarCarga === 'function') planRevisarCarga();
      const pil = document.getElementById('aero-piloto');
      if (pil && d.perfil) pil.innerHTML = aeroHtmlPiloto(d.perfil);
      // El botón de la esquina en ámbar mientras hay un viaje asignado
      const ab = document.getElementById('aero-btn');
      if (ab) ab.classList.toggle('on', !!(d.estado && d.estado.viaje));
    } else if (!dspOtroPiloto(d)) {
      let msg = (d && d.motivo) || 'No se pudo';
      if (d && d.codigo === 'avion_no_disponible' && Array.isArray(d.tipos_disponibles) && d.tipos_disponibles.length && !msg.includes(d.tipos_disponibles[0])) {
        msg += ' Disponibles: ' + d.tipos_disponibles.join(', ') + '.';
      }
      dspUltimoError = msg;
      dspPintar(msg);
    }
    return d;
  }).catch(() => {
    dspUltimoError = 'Sin conexión con la app';
    dspPintar(dspUltimoError);
    return null;
  });
}

// Globito del modo pegado al botón de la esquina. ms = 0: queda hasta que lo saquen
// (aeroAviso(null)), como el subtítulo mientras suena un anuncio.
let aeroAvisoTimer = null;
let aeroAvisoFijo = false;
// Un colorcito según quién habla (lo pidió el usuario, 2026-12-23): el capitán, la tripulación y el copiloto tienen el
// suyo fijo, y cada pasajero uno propio que sale de su asiento. Los avisos de la app van sin color.
function aeroTono(titulo, asiento) {
  const t = String(titulo || '');
  if (/^Capit/.test(t)) return 42;
  if (/^Tripulaci/.test(t)) return 328;
  if (t === 'Copiloto' || (typeof copQuien !== 'undefined' && copQuien && t && t === copQuien.nombre)) return 206;
  const a = asiento || (/\b\d{1,3}[A-K]\b/.exec(t) || [])[0];
  if (!a) return null;
  let h = 7;
  for (const c of a) h = (h * 31 + c.charCodeAt(0)) % 9973;
  return [96, 128, 158, 178, 232, 262, 288, 14, 70][h % 9];      // lejos de los tres fijos
}
function aeroAviso(titulo, texto, ms) {
  const el = document.getElementById('aero-aviso');
  if (!el) return;
  clearTimeout(aeroAvisoTimer);
  if (titulo === null) { aeroAvisoFijo = false; el.classList.add('hidden'); return; }
  if (aeroAvisoFijo && ms !== 0) return;          // no pisar el subtítulo que está sonando
  aeroAvisoFijo = ms === 0;
  el.innerHTML = (titulo ? '<small>' + dspEsc(titulo) + '</small>' : '') + dspEsc(texto);
  const tono = aeroTono(titulo);
  el.classList.toggle('quien', tono !== null);
  if (tono !== null) el.style.setProperty('--qh', tono);
  el.classList.remove('hidden');
  if (ms !== 0) aeroAvisoTimer = setTimeout(() => el.classList.add('hidden'), ms || 5000);
}

// ---- Un panel por momento del vuelo (2026-12-21) ----
// El usuario se saturaba con seis pestañas y en vuelo solo miraba Pasajeros: el panel muestra
// lo que toca según la fase (cabFaseActual, de cabina.js) y el resto son iconos de la cabecera.
let aeroVista = 'momento';        // 'momento' o el icono abierto: viaje | hoja | carrera | ajustes | prueba
let aeroMomentoActual = 'antes';  // antes | vuelo | llegada
const AERO_MOMENTOS = { antes: 'Antes de salir', vuelo: 'En vuelo', llegada: 'Llegada' };
const AERO_VISTAS = { cabina: 'Cabina', viaje: 'Viaje', hoja: 'Hoja de servicio', carrera: 'Carrera', metar: 'METAR', plan: 'Plan de vuelo', pasaporte: 'Pasaporte', ajustes: 'Ajustes', prueba: 'Prueba' };
const AERO_FASES_VUELO = ['despegue', 'ascenso', 'crucero', 'descenso', 'aproximacion', 'aterrizaje'];
function aeroMomento(fase) {
  if (AERO_FASES_VUELO.indexOf(fase) >= 0) return 'vuelo';
  if (fase === 'rodaje_llegada' || fase === 'llegada') return 'llegada';
  return 'antes';
}
// Cambió la fase: si se está viendo el momento, se pasa al nuevo; un icono abierto se deja
// abierto (al volver se ve el momento nuevo).
function aeroAlCambiarFase() {
  const m = aeroMomento(typeof cabFaseActual !== 'undefined' ? cabFaseActual : null);
  if (m === aeroMomentoActual) return;
  aeroMomentoActual = m;
  try { document.dispatchEvent(new CustomEvent('aero-momento', { detail: m })); } catch (e) {}
  if (aeroAbierto() && aeroVista === 'momento') aeroPestana('momento');
}
// Qué cuerpo muestra cada contenido (los de afuera usan #aero-p-<nombre>)
const AERO_CUERPOS = { viaje: 'desp-body', hoja: 'desp-body', pasajeros: 'pax-body', anuncios: 'cab-body' };
function aeroPestana(p) {
  // Nombres de antes: "pasajeros" es el momento en vuelo, "anuncios" vive en Ajustes
  if (p === 'anuncios') p = 'ajustes';
  aeroVista = (p === 'momento' || p === 'pasajeros') ? 'momento' : p;
  aeroMomentoActual = aeroMomento(typeof cabFaseActual !== 'undefined' ? cabFaseActual : null);
  p = p === 'pasajeros' ? 'pasajeros'
    : aeroVista === 'momento' ? (aeroMomentoActual === 'antes' ? 'viaje' : 'pasajeros')
    : aeroVista === 'ajustes' ? 'anuncios' : aeroVista;
  dspPestana = p;
  const visible = AERO_CUERPOS[p] || ('aero-p-' + p);
  const tit = document.getElementById('aero-titulo');
  if (tit) tit.textContent = aeroVista === 'momento' ? AERO_MOMENTOS[aeroMomentoActual] : (AERO_VISTAS[aeroVista] || 'Modo aerolínea');
  const volver = document.getElementById('aero-volver');
  if (volver) volver.classList.toggle('hidden', aeroVista === 'momento');
  document.querySelectorAll('#aero-iconos [data-vista]').forEach(b => b.classList.toggle('on', b.dataset.vista === aeroVista));
  document.querySelectorAll('#aero-modal .aero-panel').forEach(el => {
    // Solo al cambiar de panel: los repintados de cada rato no deben volver a animarlo
    el.classList.toggle('aero-entra', el.id === visible && el.classList.contains('hidden'));
    el.classList.toggle('hidden', el.id !== visible);
  });
  if (p === 'viaje' || p === 'hoja') dspPintar();
  if (p === 'viaje' && dspResumenViajeActivo(dspDatos).activo && typeof cabPedirTurnaround === 'function') {
    cabPedirTurnaround();
  }
  if (p === 'hoja') dspPedirHoja();
  document.dispatchEvent(new CustomEvent('aero-pestana', { detail: p }));
}
function aeroAbierto() {
  const m = document.getElementById('aero-modal');
  return !!m && !m.classList.contains('hidden');
}

let aeroUltimoFoco = null;
let bentoRutasUltimoFoco = null;
let bentoSavesUltimoFoco = null;

function bentoEnfocarModal(modal) {
  if (!modal || typeof modal.querySelector !== 'function') return;
  const f = modal.querySelector('button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])');
  if (f && typeof f.focus === 'function') { try { f.focus(); } catch (e) {} }
}

function bentoRestaurarFoco(el) {
  if (el && typeof el.focus === 'function') { try { el.focus(); } catch (e) {} }
}

function bentoAtraparTabModal(e, modal) {
  if (!e || e.key !== 'Tab' || !modal || typeof modal.querySelectorAll !== 'function') return;
  const lista = Array.from(modal.querySelectorAll('button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'))
    .filter(x => !x.classList || !x.classList.contains('hidden'));
  if (!lista.length) return;
  const primero = lista[0];
  const ultimo = lista[lista.length - 1];
  const act = typeof document !== 'undefined' ? document.activeElement : null;
  if (e.shiftKey && (act === primero || !modal.contains(act))) {
    e.preventDefault();
    if (typeof ultimo.focus === 'function') ultimo.focus();
  } else if (!e.shiftKey && act === ultimo) {
    e.preventDefault();
    if (typeof primero.focus === 'function') primero.focus();
  }
}

function abrirDespacho() {
  aeroUltimoFoco = typeof document !== 'undefined' ? document.activeElement : null;
  const m = document.getElementById('aero-modal');
  m.classList.remove('hidden');
  dspQuitarRuta();          // la línea de "Ver ruta" se va al volver al panel
  aeroPestana('momento');   // al abrir, siempre lo que toca en este momento del vuelo
  dspPedir('/api/despacho');
  bentoEnfocarModal(m);
}
function cerrarDespacho() {
  dspCancelarArmado = false;
  document.getElementById('aero-modal').classList.add('hidden');
  try {
    if (typeof document !== 'undefined' && typeof document.dispatchEvent === 'function' && typeof CustomEvent === 'function') {
      document.dispatchEvent(new CustomEvent('aero-cerrar'));
    }
  } catch (e) {}
  bentoRestaurarFoco(aeroUltimoFoco);
  aeroUltimoFoco = null;
}

function dspAlCambiarPiloto() {
  dspHoja = null;
  dspUltimoError = null;
  dspOrigen = '';
  dspDestino = '';
  dspAerolinea = null;
  dspTipo = '';
  try {
    localStorage.removeItem('dsp-aerolinea');
    localStorage.removeItem('dsp-tipo');
  } catch (e) {}
  if (typeof cabTurnaroundEstado !== 'undefined') cabTurnaroundEstado = null;
  if (typeof cabTurnaroundOcultoClave !== 'undefined') cabTurnaroundOcultoClave = null;
  if (typeof cabTrError !== 'undefined') cabTrError = null;
  if (typeof cabTrUltimoFetchMs !== 'undefined') cabTrUltimoFetchMs = 0;
  bentoEstado.preparativo = null;
  bentoEstado.borrador = null;
  bentoEstado.slotInspeccionado = null;
  bentoEstado.conflictoAvion = null;
  bentoEstado.avisoSaves = null;
  bentoEstado.menuSlotId = null;
  bentoEstado.confirmarEliminarSlot = null;
  bentoEstado.confirmarReemplazarSlot = null;
  bentoEstado.hubManual = false;
  dspPedir('/api/despacho');
  if (typeof bentoInicializarPerfilSaves === 'function') bentoInicializarPerfilSaves();
  if (typeof paxPedir === 'function') paxPedir();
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
  } else if (acc === 'ver-rutas') {
    const sel = document.getElementById('dsp-aero');
    const aeroVal = (sel && sel.value) || dspAerolinea || '';
    if (!aeroVal) {
      aeroAviso('Rutas', 'Selecciona una aerolínea primero.', 3000);
      return;
    }
    bentoAbrirMapaRutas(aeroVal);
  } else if (acc === 'asignar') {
    const sel = document.getElementById('dsp-aero');
    dspAerolinea = sel ? sel.value : null;
    try { localStorage.setItem('dsp-aerolinea', dspAerolinea || ''); } catch (e) {}
    const posEl = document.getElementById('dsp-pos');
    const pos = ((posEl && posEl.value) || dspOrigen || '').trim().toUpperCase();
    const destEl = document.getElementById('dsp-dest');
    // Con la casilla a la vista manda lo que dice: vacía es sin destino. Antes volvía el último
    // que se había escrito y el viaje salía para allá.
    const dest = (destEl ? destEl.value || '' : dspDestino || '').trim().toUpperCase();
    dspDestino = dest;
    // Desde el icono Viaje no se elige el tipo: con destino escrito es un vuelo directo ahí (un
    // chárter; antes el día seguía a otra ciudad al azar), y sin destino, lo que asigne la aerolínea.
    const eligeTipo = document.querySelector('#desp-body [data-acc="tipo-viaje"]');
    const tipoViaje = eligeTipo || dspTipoViaje === 'carga' ? dspTipoViaje : dest ? 'charter' : 'aerolinea';
    const st = document.getElementById('dsp-tipo');
    dspTipo = st ? st.value : '';
    try { localStorage.setItem('dsp-tipo', dspTipo); } catch (e) {}
    dspPedir('/api/despacho/asignar', {
      aerolinea: dspAerolinea,
      tipo: dspTipo || null,
      posicion: pos,
      destino: dest || null,
      modo: dspModo,
      alcance: dspAlcance || null,
      tipo_viaje: tipoViaje,
    }, btn);
  } else if (acc === 'cancelar') {
    if (!dspCancelarArmado) { dspCancelarArmado = true; dspPintar(); return; }
    dspPedir('/api/despacho/cancelar', {}, btn);
  } else if (acc === 'flota') {
    dspPedir('/api/despacho/flota', {}, btn).then(d => {
      if (d && d.ok && d.generada) aeroAviso('Flota', 'Armada: ' + d.generada + ' libreas de ' + d.flota.aerolineas.length + ' aerolíneas');
    });
  } else if (acc === 'otra-cosa') {
    const est = (dspDatos && dspDatos.estado) || {};
    const elegir = () => { if (aeroMomentoActual !== 'antes') aeroPestana('viaje'); };   // en la Llegada no se elige
    if (!est.viaje || (est.tramo || 0) >= est.viaje.tramos.length) { elegir(); return; }
    dspPedir('/api/despacho/pausa', { seguir: false }, btn).then(d => {
      if (d && d.ok) elegir(); else if (typeof paxPintar === 'function') paxPintar(true);
    });
  } else if (acc === 'seguir-viaje') {
    dspPedir('/api/despacho/pausa', { seguir: true, cual: +btn.dataset.cual || 0 }, btn).then(() => { if (typeof paxPintar === 'function') paxPintar(true); });
  } else if (acc === 'adelantar') {
    dspPedir('/api/despacho/adelantar', {}, btn).then(d => {
      if (d && d.ok) aeroAviso('Hora', 'Son las ' + dspHora(d.hora_nueva) + '. Tu vuelo sale en unos minutos.', 6000);
      if (typeof paxPintar === 'function') paxPintar(true);
    });
  } else if (acc === 'usar-plan-msfs') {
    dspPedir('/api/despacho/usar_plan_msfs', {}, btn);
  } else if (acc === 'imprevisto') {
    dspPedir('/api/despacho/imprevisto', { acepta: btn.dataset.si === '1' }, btn)
      .then(() => { if (typeof paxPintar === 'function') paxPintar(true); });   // en la Llegada, también si falló
  } else if (acc === 'tipo-viaje') {
    // El destino del chárter no se queda escondido en Aerolínea, donde no hay casilla para verlo
    if (dspTipoViaje === 'charter' && btn.dataset.tipoViaje !== 'charter') dspDestino = '';
    dspTipoViaje = btn.dataset.tipoViaje || 'aerolinea';
    try { localStorage.setItem('dsp-tipo-viaje', dspTipoViaje); } catch (e) {}
    dspPintar();
  } else if (acc === 'evento') {
    dspEvento = { clave: btn.dataset.evento, mio: {} };
    dspPintar(null);
  } else if (acc === 'armar-evento') {
    dspPedirEvento(btn);
  } else if (acc === 'entrar-vuelo-libre') {
    dspCambiarVueloLibre(true);
  } else if (acc === 'salir-vuelo-libre') {
    dspCambiarVueloLibre(false);
  } else if (acc === 'guardar-jornada') {
    if (!dspResumenViajeActivo(dspDatos).activo) {
      aeroAviso('Guardado', 'Sin viaje activo para guardar.', 3000);
      return;
    }
    bentoGuardarJornada();
  } else if (acc === 'abrir-hub') {
    cerrarDespacho();
    bentoEstado.hubManual = true;
    bentoEstado.vueloLibreActivo = false;
    bentoEstado.visible = true;
    bentoPintar();
    bentoCargarListaSaves(bentoEstado.perfil);
  } else if (acc === 'ruta') {
    const est = dspDatos && dspDatos.estado;
    const t = est && est.viaje && est.viaje.tramos[est.tramo];
    if (!t) return;
    cerrarDespacho();
    if (bentoEstado.visible || bentoEstado.hubManual) {
      bentoEstado.hubManual = false;
      bentoEstado.vueloLibreActivo = true;
      bentoEstado.visible = false;
      bentoPintar();
    }
    // Si ya la hiciste en el plan, esa es la ruta: no se pregunta otra vez
    if (planConRuta(t)) { planVerRuta(t); return; }
    // Misma ruta que "Generar ruta" desde el popup de un aeropuerto: por aerovías si se
    // puede, si no por radioayudas. Sale desde donde está el avión ahora.
    genRoute(null, t.destino_lat, t.destino_lon, t.destino);
  }
}

(function dspEnganchar() {
  const btn = document.getElementById('aero-btn');
  if (btn) btn.onclick = abrirDespacho;
  const cerrar = document.getElementById('aero-close');
  if (cerrar) {
    cerrar.onclick = cerrarDespacho;
    cerrar.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); cerrarDespacho(); } });
  }
  if (btn) dspPedir('/api/despacho');   // para el color del botón al cargar
  document.addEventListener('keydown', e => {
    if (e.key === 'Tab') {
      const mRutas = document.getElementById('bento-rutas-modal');
      if (bentoMapaEstado && bentoMapaEstado.abierto && mRutas) { bentoAtraparTabModal(e, mRutas); return; }
      const mSaves = document.getElementById('bento-saves-modal');
      if (bentoEstado && bentoEstado.savesAbierto && mSaves) { bentoAtraparTabModal(e, mSaves); return; }
      const mAero = document.getElementById('aero-modal');
      if (aeroAbierto() && mAero) { bentoAtraparTabModal(e, mAero); return; }
      return;
    }
    if (e.key !== 'Escape') return;
    if (bentoMapaEstado && bentoMapaEstado.abierto) {
      e.stopImmediatePropagation();
      bentoCerrarMapaRutas();
      return;
    }
    if (bentoEstado && bentoEstado.savesAbierto) {
      e.stopImmediatePropagation();
      bentoEstado.savesAbierto = false;
      bentoEstado.menuSlotId = null;
      bentoEstado.confirmarEliminarSlot = null;
      bentoEstado.confirmarReemplazarSlot = null;
      bentoEstado.avisoSaves = null;
      bentoPintarSavesModal();
      bentoRestaurarFoco(bentoSavesUltimoFoco);
      bentoSavesUltimoFoco = null;
      return;
    }
    if (aeroAbierto()) {
      e.stopImmediatePropagation();
      cerrarDespacho();
    }
  }, true);
  const modal = document.getElementById('aero-modal');
  if (modal) modal.addEventListener('click', e => {
    if (e.target.id === 'aero-modal') { cerrarDespacho(); return; }
    // Controles de Turnaround ahora viven dentro de Viaje (#desp-body)
    const trAv = e.target.closest && e.target.closest('[data-cab-tr-avanzar]');
    if (trAv && typeof cabAvanzarTurnaround === 'function') {
      const fuelEl = document.getElementById('cab-tr-fuel');
      const listas = {};
      modal.querySelectorAll('[data-cab-tr-check]').forEach(cb => { listas[cb.dataset.cabTrCheck] = !!cb.checked; });
      const fuelVal = fuelEl && fuelEl.value !== '' ? Number(fuelEl.value) : undefined;
      cabAvanzarTurnaround(trAv.dataset.cabTrAvanzar, {
        combustible_objetivo_kg: isFinite(fuelVal) ? fuelVal : undefined,
        listas_verificacion: listas,
      }).then(() => dspPintar());
      return;
    }
    if (e.target.closest && e.target.closest('[data-cab-tr-despachar]') && typeof cabDespacharTurnaround === 'function') {
      cabDespacharTurnaround().then(() => { dspPedir('/api/despacho'); dspPintar(); });
      return;
    }
    if (e.target.closest && e.target.closest('[data-cab-tr-cerrar]')) {
      if (typeof cabTurnaroundClave === 'function' && typeof cabTurnaroundEstado !== 'undefined') {
        cabTurnaroundOcultoClave = cabTurnaroundClave(cabTurnaroundEstado);
        cabTurnaroundEstado = null;
      }
      dspPintar();
      return;
    }
    if (e.target.closest && e.target.closest('[data-cab-tr-nuevo-dia]')) {
      aeroPestana('viaje');
      return;
    }
    if (e.target.closest && e.target.closest('[data-cab-tr-reintentar]') && typeof cabPedirTurnaround === 'function') {
      cabPedirTurnaround({ forzar: true });
      return;
    }
    const vr = e.target.closest && e.target.closest('[data-ver-ruta]');
    if (vr) {
      if (dspVerRuta(+vr.dataset.verRuta)) cerrarDespacho();   // para ver la línea en el mapa
      return;
    }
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
      // Otro avión es otra fábrica y otros asientos
      if (document.querySelector('#desp-body [data-ev]')) { delete dspEvento.mio.desde; delete dspEvento.mio.pax; dspPintar(); }
      return;
    }
    if (e.target.id !== 'dsp-aero' || !dspDatos || !dspDatos.flota) return;
    dspAerolinea = e.target.value;
    dspTipo = '';
    const lg = document.getElementById('dsp-aero-logo');
    if (lg) lg.innerHTML = aeroLogo(dspAerolinea, e.target.selectedOptions[0] && e.target.selectedOptions[0].textContent);
    try { localStorage.setItem('dsp-aerolinea', dspAerolinea); localStorage.setItem('dsp-tipo', ''); } catch (err) {}
    if (document.querySelector('#desp-body [data-ev]')) { dspEvento.mio = {}; dspPintar(); return; }
    const st = document.getElementById('dsp-tipo');
    if (st) st.innerHTML = dspOpcionesTipo(dspDatos.flota.aerolineas.find(a => a.slug === e.target.value));
    dspActualizarPrevalidacion();
  });
  if (modal) modal.addEventListener('input', e => {
    if (e.target.dataset && e.target.dataset.ev) {
      dspEvento.mio[e.target.dataset.ev] = e.target.value;
    } else if (e.target.id === 'dsp-dest') {
      dspDestino = (e.target.value || '').trim().toUpperCase();
      dspActualizarPrevalidacion();
    } else if (e.target.id === 'dsp-pos') {
      dspOrigen = (e.target.value || '').trim().toUpperCase();
      dspActualizarPrevalidacion();
    }
  });
})();

// ---- Bento Hub, Preparativo en menú y Save States (Paso 5) ----
let bentoEstado = {
  visible: false,
  hubManual: false,
  vueloLibreActivo: false,
  estadoSim: 'Sin enlace SimConnect',
  perfil: 'carrera',
  slots: [],
  ultimoSlotAbierto: null,
  preparativo: null,
  borrador: null,
  conflictoAvion: null,
  avisoSaves: null,
  slotInspeccionado: null,
  savesAbierto: false,
  menuSlotId: null,
  confirmarEliminarSlot: null,
  confirmarReemplazarSlot: null,
};

function bentoSincronizarPerfil(perfil, opts) {
  const pv = String(perfil || '').trim().toLowerCase();
  if (pv !== 'carrera' && pv !== 'casual_hermano') return false;
  const cambio = bentoEstado.perfil !== pv;
  bentoEstado.perfil = pv;
  if (cambio) {
    bentoEstado.conflictoAvion = null;
    bentoEstado.avisoSaves = null;
    bentoEstado.menuSlotId = null;
    bentoEstado.confirmarEliminarSlot = null;
  }
  if (!(opts && opts.sinRecargar)) {
    bentoCargarListaSaves(pv);
  } else {
    bentoPintar();
  }
  return true;
}

function bentoCapturarBorradorDom() {
  const el = document.getElementById('bento-hub');
  if (!el) return bentoEstado.borrador;
  const val = id => {
    const n = document.getElementById(id);
    return n && typeof n.value === 'string' ? n.value : null;
  };
  const vOrig = val('bento-orig');
  const vDest = val('bento-dest');
  const vAero = val('bento-aero');
  const vAv = val('bento-avion');
  const vModo = val('bento-modo');
  const vComb = val('bento-comb');
  const vCarga = val('bento-carga');
  if (vOrig === null && vDest === null && vAero === null && vAv === null) return bentoEstado.borrador;
  const prev = bentoEstado.borrador || bentoEstado.preparativo || {};
  const combPrevManual = bentoEstado.borrador && bentoEstado.borrador.combustible_objetivo_kg != null
    ? bentoEstado.borrador.combustible_objetivo_kg : '';
  bentoEstado.borrador = {
    origen_icao: vOrig !== null ? vOrig : (prev.origen_icao || 'SKBO'),
    destino_icao: vDest !== null ? vDest : (prev.destino_icao || 'SKRG'),
    aerolinea_icao: vAero !== null ? vAero : (prev.aerolinea_icao || 'AVA'),
    avion_icao: vAv !== null ? vAv : (prev.avion_icao || 'A320'),
    modo_jornada: vModo !== null ? vModo : (prev.modo_jornada || 'dia_normal'),
    combustible_objetivo_kg: vComb !== null ? vComb : combPrevManual,
    peso_carga_borrador_kg: vCarga !== null ? vCarga : (prev.peso_carga_borrador_kg != null ? prev.peso_carga_borrador_kg : 12000),
  };
  return bentoEstado.borrador;
}
const BENTO_LONGPRESS_MS = 600;
const BENTO_LONGPRESS_MOVE_PX = 10;
const BENTO_LONGPRESS_GHOST_MS = 450;
let bentoLp = { timer: null, slotId: null, x: 0, y: 0, el: null, disparado: false, bloquearClickHasta: 0 };

function bentoCancelarLongPress() {
  if (bentoLp.timer != null) { clearTimeout(bentoLp.timer); bentoLp.timer = null; }
  if (bentoLp.el && bentoLp.el.classList) bentoLp.el.classList.remove('lp-activo');
  bentoLp.slotId = null;
  bentoLp.el = null;
}

function bentoIniciarLongPress(slotId, x, y, el) {
  bentoCancelarLongPress();
  bentoLp.disparado = false;
  bentoLp.bloquearClickHasta = 0;
  bentoLp.slotId = Number(slotId);
  bentoLp.x = Number(x || 0);
  bentoLp.y = Number(y || 0);
  bentoLp.el = el || null;
  if (bentoLp.el && bentoLp.el.classList) bentoLp.el.classList.add('lp-activo');
  bentoLp.timer = setTimeout(() => {
    bentoLp.timer = null;
    if (bentoLp.el && bentoLp.el.classList) bentoLp.el.classList.remove('lp-activo');
    bentoLp.disparado = true;
    bentoLp.bloquearClickHasta = Date.now() + BENTO_LONGPRESS_GHOST_MS;
    bentoEstado.menuSlotId = bentoLp.slotId;
    bentoEstado.confirmarEliminarSlot = bentoLp.slotId;
    bentoPintarSavesModal();
  }, BENTO_LONGPRESS_MS);
}

function bentoDebeBloquearClickPostLp(ahora) {
  if (!bentoLp.disparado) return false;
  const t = ahora != null ? ahora : Date.now();
  const dentro = !bentoLp.bloquearClickHasta || t <= bentoLp.bloquearClickHasta;
  bentoLp.disparado = false;
  bentoLp.bloquearClickHasta = 0;
  return dentro;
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

  // Barra superior compacta centrada con perfil Carrera|Casual, Guardar jornada y estado real integrado
  const gjHub = dspResumenViajeActivo(dspDatos);
  const esCasual = s.perfil === 'casual_hermano';
  h += '<nav class="bento-topbar" aria-label="Accesos del hub">'
    + '<button class="bento-pill on" type="button" data-bento-nav="inicio">Inicio</button>'
    + '<div class="bento-perfil-seg" role="group" aria-label="Perfil de vuelo">'
    + '<button class="bento-pill' + (!esCasual ? ' on' : '') + '" type="button" data-bento-perfil="carrera">Carrera</button>'
    + '<button class="bento-pill' + (esCasual ? ' on' : '') + '" type="button" data-bento-perfil="casual_hermano">Casual</button>'
    + '</div>'
    + '<button class="bento-pill" type="button" data-bento-acc="guardar"'
    + (gjHub.activo ? '' : ' disabled') + ' title="' + dspEsc(gjHub.title) + '">'
    + dspEsc(gjHub.texto) + '</button>'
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

  // Panel derecho — Modo Aerolínea / Carrera (Preparativo sincronizado con Viaje + checklist)
  const bor = s.borrador || {};
  const valOrig = bor.origen_icao != null ? bor.origen_icao : ((prep && prep.origen_icao) || 'SKBO');
  const valDest = bor.destino_icao != null ? bor.destino_icao : ((prep && prep.destino_icao) || 'SKRG');
  const valAero = bor.aerolinea_icao != null ? bor.aerolinea_icao : ((prep && prep.aerolinea_icao) || 'AVA');
  const valAvion = bor.avion_icao != null ? bor.avion_icao : ((prep && prep.avion_icao) || 'A320');
  const valModo = bor.modo_jornada != null ? bor.modo_jornada : ((prep && prep.modo_jornada) || 'dia_normal');
  const valComb = bor.combustible_objetivo_kg != null ? bor.combustible_objetivo_kg : '';
  const phComb = prep && prep.combustible_objetivo_kg ? ('Estimado: ' + prep.combustible_objetivo_kg + ' kg') : 'Estimado';
  const valCarga = bor.peso_carga_borrador_kg != null ? bor.peso_carga_borrador_kg : ((prep && prep.peso_carga_borrador_kg) || 12000);
  h += '<article class="bento-card bento-hero bento-hero-linea" data-bento-card="linea">'
    + '<div class="bento-head">'
    + '<div class="bento-head-row">' + svgGlobo + '<span class="bento-badge-prep">Preparativo en menú</span></div>'
    + '<h3>Modo Aerolínea / Carrera</h3>'
    + '</div>'
    + '<div class="bento-prep-grid">'
    + '<label class="dsp-campo"><span>Origen</span><input id="bento-orig" maxlength="4" autocapitalize="characters" autocomplete="off" autocorrect="off" spellcheck="false" value="' + dspEsc(valOrig) + '"></label>'
    + '<label class="dsp-campo"><span>Destino</span><input id="bento-dest" maxlength="4" autocapitalize="characters" autocomplete="off" autocorrect="off" spellcheck="false" value="' + dspEsc(valDest) + '"></label>'
    + '<label class="dsp-campo"><span>Aerolínea</span><select id="bento-aero">';
  const opcionesAero = [
    ['AVA', 'Avianca (AVA)'], ['ARE', 'LATAM (ARE)'], ['RPB', 'Wingo (RPB)'], ['JEC', 'JetSMART (JEC)'],
    ['CMP', 'Copa (CMP)'], ['EFY', 'Clic (EFY)'], ['NSE', 'SATENA (NSE)'],
  ];
  const vistasAero = new Set(opcionesAero.map(([, n]) => aeroSlug(n.split('(')[0])));
  if (dspDatos && dspDatos.flota && Array.isArray(dspDatos.flota.aerolineas)) {
    dspDatos.flota.aerolineas.forEach(a => {
      const k = aeroSlug(a.nombre || a.slug);
      if (!k || vistasAero.has(k)) return;
      vistasAero.add(k);
      opcionesAero.push([a.slug, a.nombre || a.slug]);
    });
  }
  opcionesAero.forEach(([c, n]) => {
    const sel = valAero === c ? ' selected' : '';
    h += '<option value="' + dspEsc(c) + '"' + sel + '>' + dspEsc(n) + '</option>';
  });
  h += '</select></label>'
    + '<label class="dsp-campo"><span>Avión</span><input id="bento-avion" maxlength="6" value="' + dspEsc(valAvion) + '"></label>'
    + '<label class="dsp-campo"><span>Jornada</span><select id="bento-modo">'
    + '<option value="dia_normal"' + (valModo !== 'vuelo_rapido' ? ' selected' : '') + '>Día normal</option>'
    + '<option value="vuelo_rapido"' + (valModo === 'vuelo_rapido' ? ' selected' : '') + '>Vuelo rápido</option>'
    + '</select></label>'
    + '<label class="dsp-campo"><span>Combustible (kg)</span><input id="bento-comb" type="number" value="' + dspEsc(valComb) + '" placeholder="' + dspEsc(phComb) + '"></label>'
    + '<label class="dsp-campo"><span>Carga / Payload (kg)</span><input id="bento-carga" type="number" value="' + dspEsc(valCarga) + '"></label>'
    + '</div>';
  if (prep && prep.checklist && prep.checklist.length) {
    h += '<div class="bento-check">';
    prep.checklist.forEach(item => {
      h += '<div>' + (item.ok ? '☑ ' : '☐ ') + dspEsc(item.titulo) + '</div>';
    });
    h += '</div>'
      + '<button class="dsp-btn dsp-sec bento-entrar-linea" type="button" data-bento-acc="entrar-linea">Entrar al mapa con este preparativo →</button>';
  }
  h += '<button class="bento-cta" type="button" data-bento-acc="preparativo"><span>Preparar vuelo</span><span class="bento-arr">→</span></button>'
    + '</article>';

  h += '</div>';

  // Botón propio e independiente fuera del grid de 2 paneles cuando existan slots guardados
  if (slots.length) {
    const ultTxt = s.ultimoSlotAbierto ? (' · Slot ' + s.ultimoSlotAbierto) : '';
    h += '<button class="bento-saves-btn" type="button" data-bento-acc="abrir-saves">'
      + '<span>Continuar guardado</span>'
      + '<span class="bento-saves-badge">' + slots.length + '/5' + dspEsc(ultTxt) + '</span>'
      + '</button>';
  }
  return h;
}

function bentoHtmlSavesModal(st) {
  const s = st || bentoEstado;
  const slots = s.slots || [];
  let h = '<div class="bento-rutas-box" data-bento-card="saves">'
    + '<div class="bento-rutas-head"><h3>Continuar guardado · ' + slots.length + '/5 slots · ' + dspEsc(s.perfil) + '</h3>'
    + '<button class="dsp-btn dsp-sec" type="button" data-bento-saves-cerrar="1">✕ Cerrar</button></div>';
  if (s.conflictoAvion) {
    h += '<div class="bento-conflicto"><b>Conflicto de avión:</b> ' + dspEsc(s.conflictoAvion.motivo || 'Cambia al mismo avión en MSFS para continuar.') + '</div>';
  }
  if (s.avisoSaves) {
    h += '<div class="bento-modal-aviso" role="status">' + dspEsc(s.avisoSaves) + '</div>';
  }
  if (s.slotInspeccionado) {
    const det = s.slotInspeccionado;
    const ar = det.aeronave_y_ruta || {};
    const jor = det.jornada || {};
    const tp = det.turnaround_y_pesos || {};
    const cp = det.cabina_y_pasajeros || {};
    const origD = ar.origen_icao || det.origen_icao || '?';
    const destD = ar.destino_icao || det.destino_icao || '?';
    const avD = ar.avion_icao || det.avion_icao || '—';
    const aeroD = ar.aerolinea_icao || det.aerolinea_icao || '—';
    const etapaD = tp.etapa_turnaround || '—';
    const combD = tp.combustible_objetivo_kg != null ? (tp.combustible_objetivo_kg + ' kg') : 'Sin dato';
    const animoD = cp.animo_promedio != null ? (Math.round(cp.animo_promedio) + '/100') : '—';
    h += '<div class="bento-slot-detalle" data-bento-detalle="' + dspEsc(det.slot_id || '') + '">'
      + '<div class="bento-rutas-head"><b>Inspección · ' + dspEsc(det.etiqueta || ('Slot ' + (det.slot_id || ''))) + '</b>'
      + '<button class="dsp-btn dsp-sec" type="button" data-bento-cerrar-detalle="1">Cerrar detalle</button></div>'
      + '<div class="dsp-nota">Avión: <b>' + dspEsc(avD) + '</b> · Aerolínea: <b>' + dspEsc(aeroD) + '</b> · Ruta: <b>' + dspEsc(origD) + ' → ' + dspEsc(destD) + '</b></div>'
      + '<div class="dsp-nota">Tramo ' + dspEsc(jor.indice_tramo_jornada || 1) + ' de ' + dspEsc(jor.total_tramos_jornada || 1)
      + ' · Etapa: ' + dspEsc(etapaD) + ' · Combustible: ' + dspEsc(combD) + ' · Ánimo cabina: ' + dspEsc(animoD) + '</div>'
      + '</div>';
  }
  if (!slots.length) {
    h += '<div class="dsp-nota">No hay jornadas guardadas para este perfil.</div></div>';
    return h;
  }
  h += '<div class="dsp-nota">Mantén pulsado un guardado para abrir el menú (Continuar / Borrar).</div>'
    + '<div class="bento-slots-grid">';
  slots.slice(0, 5).forEach(sl => {
    const esUlt = sl.es_ultimo_abierto || sl.slot_id === s.ultimoSlotAbierto;
    const deltaTxt = sl.delta_combustible_kg != null
      ? ((sl.delta_combustible_kg >= 0 ? '+' : '') + sl.delta_combustible_kg + ' kg')
      : 'Sin dato';
    const modoTxt = sl.modo_jornada === 'vuelo_rapido' ? 'Vuelo rápido' : 'Día normal';
    const tramoTxt = 'Tramo ' + (sl.indice_tramo_jornada || 1) + ' de ' + (sl.total_tramos_jornada || 1)
      + (sl.tramo_pendiente && sl.tramo_pendiente > (sl.indice_tramo_jornada || 1)
        ? ' · Continuar en Tramo ' + sl.tramo_pendiente : '');
    const menuAbierto = (s.menuSlotId === sl.slot_id || s.confirmarEliminarSlot === sl.slot_id);
    h += '<div class="bento-slot' + (esUlt ? ' ultimo' : '') + '" data-slot-id="' + sl.slot_id + '">'
      + '<div><b>' + dspEsc(sl.etiqueta || ('Slot ' + sl.slot_id)) + '</b>'
      + (esUlt ? ' <span class="dsp-etq">Último abierto</span>' : '') + '</div>'
      + '<div class="dsp-nota">' + modoTxt + ' · ' + tramoTxt + '</div>'
      + '<div class="dsp-nota">' + dspEsc(sl.avion_icao || '—') + ' · ' + dspEsc(sl.aerolinea_icao || '—')
      + ' · ' + dspEsc(sl.origen_icao || '?') + ' → ' + dspEsc(sl.destino_icao || '?') + '</div>'
      + '<div class="dsp-nota">Servicio: ' + (sl.horas_servicio_estimadas != null ? sl.horas_servicio_estimadas + ' h' : '—')
      + ' · Fatiga: ' + (sl.nivel_fatiga_final != null ? Math.round(sl.nivel_fatiga_final * 100) + '%' : '—')
      + ' · Delta comb.: ' + dspEsc(deltaTxt) + '</div>'
      + (menuAbierto
        ? '<div class="bento-del-confirm" data-bento-slot-menu="' + sl.slot_id + '"><span>Acción del slot:</span><div class="dsp-acciones">'
          + '<button class="dsp-btn dsp-prim" type="button" data-bento-cargar="' + sl.slot_id + '">Continuar</button>'
          + '<button class="dsp-btn dsp-peligro" type="button" data-bento-confirmar-del="' + sl.slot_id + '">Borrar</button>'
          + '<button class="dsp-btn dsp-sec" type="button" data-bento-cancelar-del="1">Cancelar</button>'
          + '</div></div>'
        : '<div class="dsp-acciones">'
          + '<button class="dsp-btn dsp-prim" type="button" data-bento-cargar="' + sl.slot_id + '">Continuar</button>'
          + '<button class="dsp-btn dsp-sec" type="button" data-bento-inspeccionar="' + sl.slot_id + '">Inspeccionar</button>'
          + '<button class="dsp-btn ' + (s.confirmarReemplazarSlot === sl.slot_id ? 'dsp-peligro' : 'dsp-sec')
          + '" type="button" data-bento-reemplazar="' + sl.slot_id + '">'
          + (s.confirmarReemplazarSlot === sl.slot_id ? '¿Reemplazar? Toca otra vez' : 'Reemplazar') + '</button>'
          + '</div>')
      + '</div>';
  });
  return h + '</div></div>';
}

function bentoPintarSavesModal() {
  const modal = document.getElementById('bento-saves-modal');
  if (!modal) return;
  modal.classList.toggle('hidden', !bentoEstado.savesAbierto);
  if (!bentoEstado.savesAbierto) {
    modal._bentoUltimoHtml = null;
    return;
  }
  if (bentoLp && bentoLp.timer != null) return;
  const html = bentoHtmlSavesModal(bentoEstado);
  if (modal._bentoUltimoHtml !== html) {
    modal.innerHTML = html;
    modal._bentoUltimoHtml = html;
  }
}

function bentoHtmlSavesBtn(st) {
  const s = st || bentoEstado;
  const slots = s.slots || [];
  if (!slots.length) return '';
  const ultTxt = s.ultimoSlotAbierto ? (' · Slot ' + s.ultimoSlotAbierto) : '';
  return '<button class="bento-saves-btn" type="button" data-bento-acc="abrir-saves">'
    + '<span>Continuar guardado</span>'
    + '<span class="bento-saves-badge">' + slots.length + '/5' + dspEsc(ultTxt) + '</span>'
    + '</button>';
}

function bentoPintar() {
  if (typeof document !== 'undefined' && document.body && document.body.classList) {
    document.body.classList.toggle('bento-activo', !!bentoEstado.visible);
  }
  const el = document.getElementById('bento-hub');
  if (el) {
    el.classList.toggle('hidden', !bentoEstado.visible);
    if (!bentoEstado.visible) {
      el._bentoUltimoHtml = null;
      el._bentoUltimoSavesBtnHtml = null;
    } else {
      const act = typeof document !== 'undefined' ? document.activeElement : null;
      const editandoEnHub = !!(act && el.contains && el.contains(act) && (act.tagName === 'INPUT' || act.tagName === 'SELECT'));
      if (editandoEnHub) {
        bentoCapturarBorradorDom();
        const nuevoEst = bentoEstado.estadoSim || 'Sin enlace SimConnect';
        const pillEst = el.querySelector && el.querySelector('.bento-pill-estado');
        if (pillEst && pillEst.textContent !== nuevoEst) pillEst.textContent = nuevoEst;
        const nuevoHtml = bentoHtmlSavesBtn(bentoEstado);
        if (el._bentoUltimoSavesBtnHtml !== nuevoHtml) {
          const btnExist = el.querySelector && el.querySelector('.bento-saves-btn');
          if (nuevoHtml) {
            if (btnExist) btnExist.outerHTML = nuevoHtml;
            else if (typeof el.insertAdjacentHTML === 'function') el.insertAdjacentHTML('beforeend', nuevoHtml);
          } else if (btnExist && typeof btnExist.remove === 'function') {
            btnExist.remove();
          }
          el._bentoUltimoSavesBtnHtml = nuevoHtml;
        }
      } else {
        bentoCapturarBorradorDom();
        const html = bentoHtmlHub(bentoEstado);
        if (el._bentoUltimoHtml !== html) {
          el.innerHTML = html;
          el._bentoUltimoHtml = html;
          el._bentoUltimoSavesBtnHtml = bentoHtmlSavesBtn(bentoEstado);
        }
      }
    }
  }
  bentoPintarSavesModal();
}

let bentoPermUltClave = null;
let bentoPermEstado = null;

function bentoSincronizarPermanencia(opts) {
  if (typeof fetch !== 'function') return Promise.resolve(null);
  const o = opts || {};
  const editado = o.editado_en_menu != null ? !!o.editado_en_menu : undefined;
  const campos = Array.isArray(o.campos_editados) ? o.campos_editados : undefined;
  const clave = [bentoEstado.perfil, editado ? 1 : 0, (campos || []).join(',')].join('|');
  if (!o.forzar && !editado && clave === bentoPermUltClave) {
    return Promise.resolve(bentoPermEstado);
  }
  bentoPermUltClave = clave;
  const body = { perfil: bentoEstado.perfil };
  if (editado !== undefined) body.editado_en_menu = editado;
  if (campos !== undefined) body.campos_editados = campos;
  return fetch('/api/jornada/permanencia', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) return null;
    return typeof r.json === 'function' ? r.json().catch(() => null) : null;
  }).then(d => {
    if (d && d.ok && d.permanencia) {
      bentoPermEstado = d.permanencia;
      return d.permanencia;
    }
    return null;
  }).catch(() => null);
}

const BENTO_ICAO_A_SLUG = {
  AVA: 'avianca', ARE: 'latam', RPB: 'wingo', JEC: 'jetsmart',
  CMP: 'copa', EFY: 'clic', NSE: 'satena',
};

function bentoAeroIcaoASlug(cod) {
  const raw = String(cod || '').trim();
  const up = raw.toUpperCase();
  if (BENTO_ICAO_A_SLUG[up]) return BENTO_ICAO_A_SLUG[up];
  return aeroSlug(raw);
}

function bentoCambiarPerfilVuelo(perfil) {
  const pv = String(perfil || '').trim().toLowerCase();
  if (pv !== 'carrera' && pv !== 'casual_hermano') return Promise.resolve({ ok: false, motivo: 'Perfil inválido' });
  if (typeof paxCambiarPerfilVuelo === 'function') {
    return paxCambiarPerfilVuelo(pv);
  }
  return fetch('/api/cabina/perfil_vuelo', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ perfil: pv }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function' ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo cambiar el perfil.' })) : { ok: false, motivo: 'No se pudo cambiar el perfil.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      aeroAviso('Perfil de vuelo', (d && d.motivo) || 'No se pudo cambiar el perfil.', 3500);
      return d || { ok: false };
    }
    bentoSincronizarPerfil(d.perfil_vuelo || pv);
    return d;
  }).catch(() => {
    aeroAviso('Perfil de vuelo', 'Sin conexión; el perfil no cambió.', 3500);
    return { ok: false, motivo: 'Sin conexión' };
  });
}

function bentoEntrarModoAerolineaDesdeHub() {
  const bor = bentoCapturarBorradorDom() || bentoEstado.borrador || null;
  const prep = Object.assign({}, bentoEstado.preparativo || {}, bor || {});
  const orig = String(prep.origen_icao || '').trim().toUpperCase();
  const dest = String(prep.destino_icao || '').trim().toUpperCase();
  const aeroRaw = String(prep.aerolinea_icao || 'AVA').trim();
  const slug = bentoAeroIcaoASlug(aeroRaw);
  const avion = String(prep.avion_icao || '').trim().toUpperCase();
  const modo = prep.modo_jornada === 'vuelo_rapido' ? 'vuelo_rapido' : 'dia_normal';
  const combRaw = bor && bor.combustible_objetivo_kg != null ? String(bor.combustible_objetivo_kg).trim() : '';
  const combNum = combRaw !== '' ? Number(combRaw) : null;
  const cargaRaw = prep.peso_carga_borrador_kg != null ? prep.peso_carga_borrador_kg : prep.peso_carga_kg;
  const cargaNum = cargaRaw !== '' && cargaRaw != null ? Number(cargaRaw) : null;
  if (orig) dspOrigen = orig;
  if (dest) dspDestino = dest;
  if (slug) dspAerolinea = slug;
  dspTipo = avion;
  dspModo = modo;
  try {
    localStorage.setItem('dsp-aerolinea', dspAerolinea || '');
    localStorage.setItem('dsp-tipo', dspTipo || '');
    localStorage.setItem('dsp-modo', dspModo);
  } catch (e) {}
  const body = {
    aerolinea: slug || aeroRaw,
    tipo: avion || null,
    posicion: orig,
    destino: dest || null,
    modo,
    alcance: null,
  };
  if (combNum != null && isFinite(combNum) && combNum > 0) body.combustible_objetivo_kg = combNum;
  if (cargaNum != null && isFinite(cargaNum) && cargaNum > 0) body.peso_carga_kg = cargaNum;
  return dspPedir('/api/despacho/asignar', body).then(d => {
    if (d && d.ok) {
      bentoEstado.hubManual = false;
      bentoEstado.vueloLibreActivo = true;
      bentoEstado.visible = false;
      bentoPintar();
      if (dspDatos && dspDatos.vuelo_libre) dspCambiarVueloLibre(false);
      if (!d.aviso) {
        aeroAviso('Modo Aerolínea', (orig && dest) ? ('Viaje despachado: ' + orig + ' → ' + dest) : 'Viaje despachado.', 3500);
      }
      return d;
    }
    // Si no se pudo despachar automático (HTTP !ok u ok:false), abre Viaje conservando aerolínea, avión, origen, destino y el motivo
    bentoEstado.hubManual = false;
    bentoEstado.vueloLibreActivo = true;
    bentoEstado.visible = false;
    bentoPintar();
    if (typeof abrirDespacho === 'function') {
      dspPestana = 'viaje';
      const m = document.getElementById('aero-modal');
      if (m) m.classList.remove('hidden');
      aeroPestana('viaje');
      if (dspUltimoError) dspPintar(dspUltimoError);
    }
    return d || null;
  });
}

function bentoActualizarEstado(enEspera, connected, paused) {
  bentoEstado.estadoSim = !enEspera
    ? (paused ? 'Pausa en simulador' : 'En vuelo')
    : (connected ? 'En menú / Permanencia' : 'Sin enlace SimConnect');
  bentoEstado.visible = !!bentoEstado.hubManual || (!!enEspera && !bentoEstado.vueloLibreActivo);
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
    const combManual = payload && payload.combustible_objetivo_kg != null && Number(payload.combustible_objetivo_kg) > 0
      ? String(payload.combustible_objetivo_kg) : '';
    bentoEstado.borrador = combManual ? { combustible_objetivo_kg: combManual } : null;
    bentoPintar();
    bentoSincronizarPermanencia({
      editado_en_menu: true,
      campos_editados: Object.keys(payload || {}),
    });
    return d;
  }).catch(() => {
    aeroAviso('Preparativo', 'Sin conexión; no se modificó el estado.', 3500);
    return null;
  });
}

function bentoGuardarJornada(etiqueta, slotId) {
  return fetch('/api/jornada/guardar', {
    method: 'POST', headers: dspCabeceras(),
    body: JSON.stringify({ perfil: bentoEstado.perfil, etiqueta: etiqueta || null, slot_id: slotId || null }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo guardar la jornada.' }))
        : { ok: false, motivo: 'No se pudo guardar la jornada.' };
    }
    return r.json();
  }).then(d => {
    if (dspOtroPiloto(d)) return d;
    if (!d || !d.ok) {
      const msg = (d && d.motivo) || 'No se pudo guardar la jornada.';
      if (d && d.codigo === 'slots_llenos') {
        bentoEstado.savesAbierto = true;
        bentoEstado.avisoSaves = msg;
        bentoEstado.confirmarReemplazarSlot = null;
        bentoPintarSavesModal();
      } else if (bentoEstado.savesAbierto) {
        bentoEstado.avisoSaves = msg;
        bentoPintarSavesModal();
      }
      aeroAviso('Guardado', msg, 4500);
      return d || null;
    }
    bentoEstado.avisoSaves = null;
    bentoEstado.confirmarReemplazarSlot = null;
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
    method: 'POST', headers: dspCabeceras(),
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
    if (dspOtroPiloto(d)) return d;
    if (!d || !d.ok) {
      const msg = (d && d.motivo) || 'No se pudo restaurar el slot.';
      if (d && d.conflicto_avion) {
        bentoEstado.conflictoAvion = d;
        bentoEstado.avisoSaves = null;
      } else if (bentoEstado.savesAbierto) {
        bentoEstado.avisoSaves = msg;
      }
      bentoPintar();
      aeroAviso('Guardado', msg, 4500);
      return d || null;
    }
    bentoEstado.conflictoAvion = null;
    bentoEstado.avisoSaves = null;
    if (soloLectura) {
      bentoEstado.slotInspeccionado = d.slot || d;
      bentoPintarSavesModal();
      return d;
    }
    bentoEstado.slotInspeccionado = null;
    bentoEstado.ultimoSlotAbierto = d.ultimo_slot_abierto || Number(slotId);
    bentoEstado.savesAbierto = false;
    bentoEstado.menuSlotId = null;
    bentoEstado.confirmarEliminarSlot = null;
    bentoEstado.hubManual = false;
    bentoEstado.vueloLibreActivo = true;
    bentoEstado.visible = false;
    aeroAviso('Jornada', 'Guardado restaurado sin penalizaciones.', 3500);
    bentoPintar();
    dspPedir('/api/despacho');
    if (typeof cabPedirTurnaround === 'function') cabPedirTurnaround({ forzar: true });
    if (typeof paxPedir === 'function') paxPedir();
    return d;
  }).catch(() => {
    if (bentoEstado.savesAbierto) {
      bentoEstado.avisoSaves = 'Sin conexión; no se modificó el estado.';
      bentoPintarSavesModal();
    }
    aeroAviso('Guardado', 'Sin conexión; no se modificó el estado.', 3500);
    return null;
  });
}

function bentoEliminarSlot(slotId) {
  const sid = Number(slotId);
  return fetch('/api/jornada/eliminar', {
    method: 'POST', headers: dspCabeceras(),
    body: JSON.stringify({ perfil: bentoEstado.perfil, slot_id: sid }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo eliminar el guardado.' }))
        : { ok: false, motivo: 'No se pudo eliminar el guardado.' };
    }
    return r.json();
  }).then(d => {
    if (dspOtroPiloto(d)) return d;
    if (!d || !d.ok) {
      const msg = (d && d.motivo) || 'No se pudo eliminar el slot.';
      if (bentoEstado.savesAbierto) {
        bentoEstado.avisoSaves = msg;
        bentoPintarSavesModal();
      }
      aeroAviso('Guardado', msg, 3500);
      return d || null;
    }
    bentoEstado.menuSlotId = null;
    bentoEstado.confirmarEliminarSlot = null;
    bentoEstado.avisoSaves = 'Slot ' + sid + ' eliminado.';
    bentoEstado.slots = (bentoEstado.slots || []).filter(sl => Number(sl.slot_id) !== sid);
    bentoEstado.ultimoSlotAbierto = d.ultimo_slot_abierto != null ? d.ultimo_slot_abierto : null;
    bentoPintar();
    aeroAviso('Guardado', 'Slot ' + sid + ' eliminado.', 3000);
    return d;
  }).catch(() => {
    if (bentoEstado.savesAbierto) {
      bentoEstado.avisoSaves = 'Sin conexión; no se eliminó el slot.';
      bentoPintarSavesModal();
    }
    aeroAviso('Guardado', 'Sin conexión; no se eliminó el slot.', 3500);
    return null;
  });
}

const BENTO_MAPA_W = 640;
const BENTO_MAPA_H = 360;
const BENTO_MAPA_MIN_ZOOM = 1;
const BENTO_MAPA_MAX_ZOOM = 16;
const BENTO_MUNDO_URL = '/static/data/mundo_continentes.json';
const BENTO_RUTAS_CACHE_KEY = 'bento.rutas_cache.v1';

// Asset offline desacoplado en static/data/mundo_continentes.json (carga única y cacheada)
let bentoMundoContinentes = null;
let bentoMundoPolisHtml = null;
let bentoMundoPromesa = null;

function bentoProyectarMundo(lat, lon) {
  const lonC = Math.max(-180, Math.min(180, Number(lon || 0)));
  const latC = Math.max(-65, Math.min(85, Number(lat || 0)));
  return {
    x: ((lonC + 180) / 360) * BENTO_MAPA_W,
    y: ((85 - latC) / 150) * BENTO_MAPA_H,
  };
}

function bentoEstablecerMundoOffline(datos) {
  const lista = Array.isArray(datos)
    ? datos
    : (datos && Array.isArray(datos.continentes) ? datos.continentes : null);
  if (!lista || !lista.length) return null;
  bentoMundoContinentes = lista;
  let polis = '';
  lista.forEach(poly => {
    if (!Array.isArray(poly) || poly.length < 3) return;
    const pts = poly.map(([lon, lat]) => {
      const p = bentoProyectarMundo(lat, lon);
      return p.x.toFixed(1) + ',' + p.y.toFixed(1);
    }).join(' ');
    polis += '<polygon class="bento-mundo-tierra" points="' + pts + '"/>';
  });
  bentoMundoPolisHtml = polis;
  return bentoMundoContinentes;
}

function bentoCargarMundoOffline() {
  if (bentoMundoContinentes && bentoMundoPolisHtml) return Promise.resolve(bentoMundoContinentes);
  if (bentoMundoPromesa) return bentoMundoPromesa;
  if (typeof fetch !== 'function') return Promise.resolve(null);
  const baseUrl = (typeof window !== 'undefined' && window.location && window.location.origin && window.location.origin !== 'null')
    ? window.location.origin : '';
  bentoMundoPromesa = fetch(baseUrl + BENTO_MUNDO_URL, { headers: { Accept: 'application/json' } })
    .then(r => (r && (typeof r.ok !== 'boolean' || r.ok) && typeof r.json === 'function' ? r.json() : null))
    .then(d => {
      bentoMundoPromesa = null;
      const res = bentoEstablecerMundoOffline(d);
      if (res && bentoMapaEstado.abierto && bentoMapaMotor !== 'mapbox') {
        const modal = document.getElementById('bento-rutas-modal');
        const capa = modal && modal.querySelector && modal.querySelector('[data-capa="mapamundi"]');
        if (capa) capa.innerHTML = bentoMundoPolisHtml;
      }
      return res;
    })
    .catch(() => {
      bentoMundoPromesa = null;
      return null;
    });
  return bentoMundoPromesa;
}

let bentoMapaCache = {};
let bentoMapaGL = null;
let bentoMapaMotor = 'svg';
let bentoMapaResizeRaf = null;
let bentoMapaEstado = {
  abierto: false,
  cargando: false,
  error: null,
  desdeCache: false,
  cacheTs: null,
  avisoCache: null,
  mapaBase: 'offline_mundo',
  aerolinea_icao: null,
  aerolinea_nombre: '',
  aeropuertos: [],
  rutas: [],
  filtroOrigen: null,
  zoom: 1,
  panX: 0,
  panY: 0,
  baseZoom: 1,
  basePanX: 0,
  basePanY: 0,
};
let bentoMapaDrag = { activo: false, movido: false, movidoHasta: 0, x: 0, y: 0, panX0: 0, panY0: 0, pinchDist: 0, zoom0: 1 };
let bentoMapaReqGen = 0;

function bentoNormalizarEntradaCache(raw) {
  if (!raw || typeof raw !== 'object') return null;
  if (raw.data && typeof raw.data === 'object' && raw.data.ok) {
    return { ts: Number(raw.ts) || Date.now(), data: raw.data };
  }
  if (raw.ok) {
    return { ts: Number(raw.ts) || Date.now(), data: raw };
  }
  return null;
}

function bentoLeerMapaStorage() {
  try {
    const raw = localStorage.getItem(BENTO_RUTAS_CACHE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch (e) {
    return {};
  }
}

function bentoLeerCacheRutas(aero) {
  const key = String(aero || '').trim().toUpperCase();
  if (!key) return null;
  const mem = bentoNormalizarEntradaCache(bentoMapaCache[key]);
  if (mem) return mem;
  const slugBuscado = aeroSlug(aero);
  if (slugBuscado) {
    for (const k of Object.keys(bentoMapaCache)) {
      const entry = bentoNormalizarEntradaCache(bentoMapaCache[k]);
      if (entry && (aeroSlug(k) === slugBuscado || aeroSlug(entry.data.aerolinea_nombre) === slugBuscado)) {
        return entry;
      }
    }
  }
  const store = bentoLeerMapaStorage();
  let found = bentoNormalizarEntradaCache(store[key]);
  if (!found && slugBuscado) {
    for (const k of Object.keys(store)) {
      const entry = bentoNormalizarEntradaCache(store[k]);
      if (entry && (aeroSlug(k) === slugBuscado || aeroSlug(entry.data.aerolinea_nombre) === slugBuscado)) {
        found = entry;
        break;
      }
    }
  }
  if (found) bentoMapaCache[key] = found;
  return found;
}

function bentoGuardarCacheRutas(aero, d) {
  if (!d || !d.ok) return null;
  const key = String(aero || '').trim().toUpperCase();
  const icao = String(d.aerolinea_icao || '').trim().toUpperCase();
  const entry = { ts: Date.now(), data: d };
  if (key) bentoMapaCache[key] = entry;
  if (icao) bentoMapaCache[icao] = entry;
  try {
    const store = bentoLeerMapaStorage();
    if (key) store[key] = entry;
    if (icao) store[icao] = entry;
    const keys = Object.keys(store);
    if (keys.length > 20) {
      keys.sort((a, b) => ((store[a] && store[a].ts) || 0) - ((store[b] && store[b].ts) || 0));
      keys.slice(0, keys.length - 20).forEach(k => { delete store[k]; });
    }
    localStorage.setItem(BENTO_RUTAS_CACHE_KEY, JSON.stringify(store));
  } catch (e) { /* cuota o storage no disponible */ }
  return entry;
}

function bentoLimpiarCacheRutas() {
  bentoMapaCache = {};
  try { localStorage.removeItem(BENTO_RUTAS_CACHE_KEY); } catch (e) {}
}

function bentoFormatearHoraCache(ts) {
  if (!ts || !isFinite(ts)) return '';
  const d = new Date(Number(ts));
  if (isNaN(d.getTime())) return '';
  return String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
}

function dspValidarParEnRed(aero, origen, destino) {
  const o = String(origen || '').trim().toUpperCase();
  const d = String(destino || '').trim().toUpperCase();
  if (o.length !== 4 || d.length !== 4 || o === d) {
    return { estado: 'pendiente', origen: o, destino: d, texto: '' };
  }
  let red = bentoLeerCacheRutas(aero);
  if (!red && bentoMapaEstado && Array.isArray(bentoMapaEstado.rutas) && bentoMapaEstado.rutas.length) {
    const slugA = aeroSlug(aero);
    if (!slugA || aeroSlug(bentoMapaEstado.aerolinea_icao) === slugA || aeroSlug(bentoMapaEstado.aerolinea_nombre) === slugA) {
      red = { ts: bentoMapaEstado.cacheTs || Date.now(), data: bentoMapaEstado };
    }
  }
  if (!red || !red.data || !Array.isArray(red.data.rutas) || !red.data.rutas.length) {
    return { estado: 'sin_red', origen: o, destino: d, texto: '' };
  }
  const existe = red.data.rutas.some(r => r.origen_icao === o && r.destino_icao === d);
  const nom = red.data.aerolinea_nombre || red.data.aerolinea_icao || aero || 'la aerolínea';
  if (existe) {
    return { estado: 'valida', origen: o, destino: d, texto: 'Ruta ' + o + ' → ' + d + ' en la red de ' + nom + '.' };
  }
  return { estado: 'no_valida', origen: o, destino: d, texto: 'Par ' + o + ' → ' + d + ' fuera de la red de ' + nom + ' (puedes enviarlo igual).' };
}

function dspHtmlPrevalidacionPar(aero, origen, destino) {
  const res = dspValidarParEnRed(aero, origen, destino);
  if (res.estado === 'valida') {
    return '<div id="dsp-par-estado" class="dsp-par-estado valida" data-par-estado="valida">✓ ' + dspEsc(res.texto) + '</div>';
  }
  if (res.estado === 'no_valida') {
    return '<div id="dsp-par-estado" class="dsp-par-estado no-valida" data-par-estado="no_valida">⚠ ' + dspEsc(res.texto) + '</div>';
  }
  return '<div id="dsp-par-estado" class="dsp-par-estado hidden" data-par-estado="' + dspEsc(res.estado) + '"></div>';
}

function dspActualizarPrevalidacion() {
  const el = document.getElementById('dsp-par-estado');
  if (!el) return;
  const sel = document.getElementById('dsp-aero');
  const posEl = document.getElementById('dsp-pos');
  const destEl = document.getElementById('dsp-dest');
  const aero = (sel && sel.value) || dspAerolinea || '';
  const orig = (posEl && posEl.value) || '';
  const dest = (destEl && destEl.value) || dspDestino || '';
  const res = dspValidarParEnRed(aero, orig, dest);
  el.dataset.parEstado = res.estado;
  el.className = 'dsp-par-estado' + (res.estado === 'valida' ? ' valida' : (res.estado === 'no_valida' ? ' no-valida' : ' hidden'));
  el.textContent = res.estado === 'valida' ? ('✓ ' + res.texto) : (res.estado === 'no_valida' ? ('⚠ ' + res.texto) : '');
}

function bentoMapaCalcularEncuadre(aps) {
  if (!aps || !aps.length) return { zoom: 1, panX: 0, panY: 0 };
  const pts = aps.map(a => bentoProyectarMundo(a.lat, a.lon));
  const xs = pts.map(p => p.x);
  const ys = pts.map(p => p.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const spanX = Math.max(24, (maxX - minX) * 1.45);
  const spanY = Math.max(18, (maxY - minY) * 1.45);
  const z = Math.min(BENTO_MAPA_MAX_ZOOM, Math.max(BENTO_MAPA_MIN_ZOOM, Math.round(Math.min(BENTO_MAPA_W / spanX, BENTO_MAPA_H / spanY) * 100) / 100));
  const cx = (minX + maxX) / 2;
  const cy = (minY + maxY) / 2;
  return { zoom: z, panX: (BENTO_MAPA_W / 2) - cx, panY: (BENTO_MAPA_H / 2) - cy };
}

function bentoMapaViewBox(st) {
  const m = st || bentoMapaEstado;
  const z = Math.min(BENTO_MAPA_MAX_ZOOM, Math.max(BENTO_MAPA_MIN_ZOOM, Number(m.zoom || 1)));
  const vw = BENTO_MAPA_W / z;
  const vh = BENTO_MAPA_H / z;
  const maxPanX = Math.max(0, (BENTO_MAPA_W - vw) / 2);
  const maxPanY = Math.max(0, (BENTO_MAPA_H - vh) / 2);
  const px = Math.min(maxPanX, Math.max(-maxPanX, Number(m.panX || 0)));
  const py = Math.min(maxPanY, Math.max(-maxPanY, Number(m.panY || 0)));
  const vx = (BENTO_MAPA_W - vw) / 2 - px;
  const vy = (BENTO_MAPA_H - vh) / 2 - py;
  return { vx, vy, vw, vh, z, px, py, str: vx.toFixed(2) + ' ' + vy.toFixed(2) + ' ' + vw.toFixed(2) + ' ' + vh.toFixed(2) };
}

function bentoMapaAjustarZoom(factor) {
  if (bentoMapaGL && bentoMapaMotor === 'mapbox') {
    const curZ = typeof bentoMapaGL.getZoom === 'function' ? bentoMapaGL.getZoom() : 4;
    const nextZ = curZ + (factor >= 1 ? 0.8 : -0.8);
    if (typeof bentoMapaGL.easeTo === 'function') bentoMapaGL.easeTo({ zoom: Math.max(1, Math.min(12, nextZ)), duration: 180 });
  }
  const actual = Number(bentoMapaEstado.zoom || 1);
  const nuevo = Math.min(BENTO_MAPA_MAX_ZOOM, Math.max(BENTO_MAPA_MIN_ZOOM, Math.round(actual * factor * 100) / 100));
  bentoMapaEstado.zoom = nuevo;
  const vb = bentoMapaViewBox(bentoMapaEstado);
  bentoMapaEstado.panX = vb.px;
  bentoMapaEstado.panY = vb.py;
  bentoMapaAplicarViewBoxDom();
  return nuevo;
}

function bentoMapaResetVista() {
  bentoMapaEstado.zoom = bentoMapaEstado.baseZoom || 1;
  bentoMapaEstado.panX = bentoMapaEstado.basePanX || 0;
  bentoMapaEstado.panY = bentoMapaEstado.basePanY || 0;
  if (bentoMapaGL && bentoMapaMotor === 'mapbox' && bentoMapaEstado.aeropuertos.length) {
    bentoMapaGlAjustarBounds(bentoMapaGL, bentoMapaEstado.aeropuertos);
  }
  bentoMapaAplicarViewBoxDom();
}

function bentoMapaPanear(dxPx, dyPx, anchoVisor, altoVisor) {
  const vb = bentoMapaViewBox(bentoMapaEstado);
  const escX = vb.vw / Math.max(1, Number(anchoVisor || BENTO_MAPA_W));
  const escY = vb.vh / Math.max(1, Number(altoVisor || BENTO_MAPA_H));
  bentoMapaEstado.panX = vb.px + Number(dxPx || 0) * escX;
  bentoMapaEstado.panY = vb.py + Number(dyPx || 0) * escY;
  const clamped = bentoMapaViewBox(bentoMapaEstado);
  bentoMapaEstado.panX = clamped.px;
  bentoMapaEstado.panY = clamped.py;
  bentoMapaAplicarViewBoxDom();
  return clamped;
}

function bentoMapaAplicarViewBoxDom() {
  const modal = document.getElementById('bento-rutas-modal');
  if (!modal) return;
  const svg = modal.querySelector && modal.querySelector('.bento-rutas-svg');
  const vb = bentoMapaViewBox(bentoMapaEstado);
  if (svg && typeof svg.setAttribute === 'function') {
    svg.setAttribute('viewBox', vb.str);
    // Escala acoplada: pines y textos nunca se vuelven gigantes ni microscópicos al hacer zoom
    const rPin = Math.max(1.2, Math.min(4.8, 4.4 / Math.pow(vb.z, 0.78)));
    const rHit = Math.max(rPin * 2.5, Math.min(26, 22 * (vb.vw / 640)));
    const fTxt = Math.max(2.6, Math.min(9.5, 8.8 / Math.pow(vb.z, 0.78)));
    if (svg.querySelectorAll) {
      svg.querySelectorAll('.bento-ap-pin circle.bento-ap-dot').forEach(c => c.setAttribute('r', rPin.toFixed(2)));
      svg.querySelectorAll('.bento-ap-pin circle.bento-ap-hit').forEach(c => c.setAttribute('r', rHit.toFixed(2)));
      svg.querySelectorAll('.bento-ap-pin text').forEach(t => t.setAttribute('font-size', fTxt.toFixed(2)));
    }
  }
  const lbl = modal.querySelector && modal.querySelector('[data-mapa-zoom="reset"]');
  if (lbl) lbl.textContent = Math.round(vb.z * 100) + '%';
}

function bentoMapaRedimensionar() {
  if (!bentoMapaEstado.abierto) return;
  if (bentoMapaResizeRaf != null && typeof cancelAnimationFrame === 'function') {
    cancelAnimationFrame(bentoMapaResizeRaf);
  }
  const raf = typeof requestAnimationFrame === 'function' ? requestAnimationFrame : (fn => { fn(); return null; });
  bentoMapaResizeRaf = raf(() => {
    bentoMapaResizeRaf = null;
    if (bentoMapaGL && typeof bentoMapaGL.resize === 'function') bentoMapaGL.resize();
    bentoMapaAplicarViewBoxDom();
  });
}

function bentoMapaDestruirGL() {
  if (bentoMapaGL && typeof bentoMapaGL.remove === 'function') {
    try { bentoMapaGL.remove(); } catch (e) {}
  }
  bentoMapaGL = null;
  bentoMapaMotor = 'svg';
}

function bentoMapaGlGeoJson(m) {
  const aps = m.aeropuertos || [];
  const rutas = m.rutas || [];
  const orig = m.filtroOrigen;
  const apBy = {};
  aps.forEach(a => { apBy[a.icao] = a; });
  const destSet = new Set(orig ? rutas.filter(r => r.origen_icao === orig).map(r => r.destino_icao) : []);

  const featRutas = [];
  rutas.forEach(r => {
    const a = apBy[r.origen_icao], b = apBy[r.destino_icao];
    if (!a || !b) return;
    const estado = !orig ? 'normal' : (r.origen_icao === orig ? 'activa' : 'atenuada');
    const coords = [];
    for (let i = 0; i <= 16; i++) {
      const t = i / 16;
      const lon = a.lon + (b.lon - a.lon) * t;
      const lat = a.lat + (b.lat - a.lat) * t + Math.sin(Math.PI * t) * Math.min(2.2, Math.hypot(b.lon - a.lon, b.lat - a.lat) * 0.08);
      coords.push([lon, lat]);
    }
    featRutas.push({ type: 'Feature', properties: { origen: r.origen_icao, destino: r.destino_icao, estado }, geometry: { type: 'LineString', coordinates: coords } });
  });

  const featAps = aps.map(a => ({
    type: 'Feature',
    properties: { icao: a.icao, nombre: a.nombre || a.icao, rol: a.icao === orig ? 'origen' : (destSet.has(a.icao) ? 'destino' : 'normal') },
    geometry: { type: 'Point', coordinates: [a.lon, a.lat] },
  }));
  return {
    rutas: { type: 'FeatureCollection', features: featRutas },
    aps: { type: 'FeatureCollection', features: featAps },
  };
}

function bentoMapaGlAjustarBounds(map, aps) {
  if (!map || !aps || !aps.length || typeof map.fitBounds !== 'function') return;
  const lons = aps.map(a => a.lon), lats = aps.map(a => a.lat);
  map.fitBounds([[Math.min(...lons), Math.min(...lats)], [Math.max(...lons), Math.max(...lats)]], { padding: 48, maxZoom: 7, duration: 0 });
}

function bentoAplicarTapAeropuertoMapa(cod) {
  if (!cod) return false;
  if (bentoMapaEstado.filtroOrigen && bentoMapaEstado.filtroOrigen !== cod) {
    const existe = (bentoMapaEstado.rutas || []).some(r => r.origen_icao === bentoMapaEstado.filtroOrigen && r.destino_icao === cod);
    if (existe) {
      bentoMapaEstado.selOrigen = bentoMapaEstado.filtroOrigen;
      bentoMapaEstado.selDestino = cod;
      const ok = bentoAplicarParRuta(bentoMapaEstado.filtroOrigen, cod, { cerrar: false });
      bentoActualizarBarraMapaDom();
      return ok;
    }
  }
  bentoFiltrarMapaOrigen(cod);
  return true;
}

function bentoElegirAeropuertoMasCercanoSvg(clientX, clientY, svgEl, st) {
  const m = st || bentoMapaEstado;
  const aps = m.aeropuertos || [];
  if (!aps.length || !svgEl || typeof svgEl.getBoundingClientRect !== 'function') return null;
  const rect = svgEl.getBoundingClientRect();
  if (!rect || !(rect.width > 0) || !(rect.height > 0)) return null;
  const vb = bentoMapaViewBox(m);
  const escala = Math.min(rect.width / vb.vw, rect.height / vb.vh);
  if (!(escala > 0)) return null;
  const offX = rect.left + (rect.width - vb.vw * escala) / 2;
  const offY = rect.top + (rect.height - vb.vh * escala) / 2;
  const xVb = vb.vx + (clientX - offX) / escala;
  const yVb = vb.vy + (clientY - offY) / escala;
  const radioMax = 22 / escala;
  let mejor = null;
  let mejorDist = Infinity;
  for (let i = 0; i < aps.length; i++) {
    const a = aps[i];
    const p = bentoProyectarMundo(a.lat, a.lon);
    const d = Math.hypot(p.x - xVb, p.y - yVb);
    if (d <= radioMax && d < mejorDist) {
      mejorDist = d;
      mejor = a.icao;
    }
  }
  return mejor;
}

function bentoElegirAeropuertoMasCercanoMapbox(point, map, st) {
  const m = st || bentoMapaEstado;
  const aps = m.aeropuertos || [];
  if (!point || !map || typeof map.project !== 'function' || !aps.length) return null;
  let mejor = null;
  let mejorDist = Infinity;
  for (let i = 0; i < aps.length; i++) {
    const a = aps[i];
    const pt = map.project([a.lon, a.lat]);
    if (!pt || !isFinite(pt.x) || !isFinite(pt.y)) continue;
    const d = Math.hypot(pt.x - point.x, pt.y - point.y);
    if (d <= 22 && d < mejorDist) {
      mejorDist = d;
      mejor = a.icao;
    }
  }
  return mejor;
}

function bentoMapaMontarGL() {
  const modal = document.getElementById('bento-rutas-modal');
  const cont = modal && modal.querySelector && modal.querySelector('#bento-rutas-mapbox');
  if (!cont || typeof mapboxgl === 'undefined' || !mapboxgl.Map) return false;
  const tok = mapboxgl.accessToken || (typeof window !== 'undefined' && window.MAPBOX_TOKEN) || '';
  if (!tok) return false;
  mapboxgl.accessToken = tok;
  bentoMapaDestruirGL();
  try {
    const map = new mapboxgl.Map({
      container: cont,
      style: 'mapbox://styles/mapbox/dark-v11',
      center: [-74.15, 4.7],
      zoom: 4.5,
      attributionControl: false,
    });
    bentoMapaGL = map;
    bentoMapaMotor = 'mapbox';
    bentoMapaEstado.mapaBase = 'mapbox_dark';
    const svgFallback = modal.querySelector && modal.querySelector('.bento-rutas-svg');
    if (svgFallback) svgFallback.style.display = 'none';
    cont.style.display = 'block';

    map.on('error', () => {
      // Fallback limpio al mapamundi offline SVG si fallan tiles/red/certificado
      bentoMapaDestruirGL();
      bentoMapaEstado.mapaBase = 'offline_mundo';
      cont.style.display = 'none';
      if (svgFallback) svgFallback.style.display = 'block';
      bentoMapaAplicarViewBoxDom();
    });
    map.on('load', () => {
      const geo = bentoMapaGlGeoJson(bentoMapaEstado);
      map.addSource('bento-rutas', { type: 'geojson', data: geo.rutas });
      map.addSource('bento-aps', { type: 'geojson', data: geo.aps });
      map.addLayer({
        id: 'bento-rutas-line', type: 'line', source: 'bento-rutas',
        paint: {
          'line-color': ['match', ['get', 'estado'], 'activa', '#f5b800', 'atenuada', 'rgba(148,163,184,0.16)', 'rgba(148,163,184,0.55)'],
          'line-width': ['match', ['get', 'estado'], 'activa', 2.6, 'atenuada', 1, 1.5],
        },
      });
      map.addLayer({
        id: 'bento-aps-hit', type: 'circle', source: 'bento-aps',
        paint: { 'circle-radius': 22, 'circle-opacity': 0, 'circle-stroke-opacity': 0 },
      });
      map.addLayer({
        id: 'bento-aps-circle', type: 'circle', source: 'bento-aps',
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 2, 4, 7, 7],
          'circle-color': ['match', ['get', 'rol'], 'origen', '#f5b800', 'destino', '#38bdf8', '#cbd5e1'],
          'circle-stroke-color': '#0b111e', 'circle-stroke-width': 1.5,
        },
      });
      map.addLayer({
        id: 'bento-aps-label', type: 'symbol', source: 'bento-aps',
        layout: { 'text-field': ['get', 'icao'], 'text-size': 11, 'text-offset': [0, 1.1], 'text-anchor': 'top' },
        paint: { 'text-color': '#e2e8f0', 'text-halo-color': '#0b111e', 'text-halo-width': 1.2 },
      });
      map.on('click', ev => {
        const cod = bentoElegirAeropuertoMasCercanoMapbox(ev && ev.point, map, bentoMapaEstado);
        if (cod) bentoAplicarTapAeropuertoMapa(cod);
      });
      bentoMapaGlAjustarBounds(map, bentoMapaEstado.aeropuertos);
      map.resize();
    });
    return true;
  } catch (e) {
    bentoMapaDestruirGL();
    bentoMapaEstado.mapaBase = 'offline_mundo';
    return false;
  }
}

function bentoHtmlMapaRutas(st) {
  const m = st || bentoMapaEstado;
  const aps = m.aeropuertos || [];
  const rutas = m.rutas || [];
  const orig = m.filtroOrigen;
  const vb = bentoMapaViewBox(m);
  const apByIcao = {};
  aps.forEach(a => { apByIcao[a.icao] = a; });

  const destsDesdeOrig = orig
    ? Array.from(new Set(rutas.filter(r => r.origen_icao === orig).map(r => r.destino_icao))).sort()
    : [];
  const destSet = new Set(destsDesdeOrig);

  // Capa base cartográfica offline del mapamundi (asset desacoplado en static/data/mundo_continentes.json)
  const mundoPolis = '<g class="bento-mundo-capa" data-capa="mapamundi">' + (bentoMundoPolisHtml || '') + '</g>';

  let graticula = '';
  for (let gx = 80; gx < BENTO_MAPA_W; gx += 80) {
    graticula += '<line class="bento-ruta-grid" x1="' + gx + '" y1="0" x2="' + gx + '" y2="' + BENTO_MAPA_H + '"/>';
  }
  for (let gy = 60; gy < BENTO_MAPA_H; gy += 60) {
    graticula += '<line class="bento-ruta-grid" x1="0" y1="' + gy + '" x2="' + BENTO_MAPA_W + '" y2="' + gy + '"/>';
  }

  let arcos = '<g class="bento-red-capa" data-capa="rutas">';
  rutas.forEach(r => {
    const a = apByIcao[r.origen_icao];
    const b = apByIcao[r.destino_icao];
    if (!a || !b) return;
    const p1 = bentoProyectarMundo(a.lat, a.lon);
    const p2 = bentoProyectarMundo(b.lat, b.lon);
    const mx = (p1.x + p2.x) / 2;
    const my = (p1.y + p2.y) / 2 - Math.min(18, Math.hypot(p2.x - p1.x, p2.y - p1.y) * 0.14);
    const cls = !orig ? '' : (r.origen_icao === orig ? ' activa' : ' atenuada');
    arcos += '<path class="bento-ruta-arco' + cls + '" data-ruta-orig="' + dspEsc(r.origen_icao)
      + '" data-ruta-dest="' + dspEsc(r.destino_icao) + '" d="M' + p1.x.toFixed(2) + ',' + p1.y.toFixed(2)
      + ' Q' + mx.toFixed(2) + ',' + my.toFixed(2) + ' ' + p2.x.toFixed(2) + ',' + p2.y.toFixed(2) + '"/>';
  });
  arcos += '</g>';

  const rPin = Math.max(1.2, Math.min(4.8, 4.4 / Math.pow(vb.z, 0.78)));
  const rHit = Math.max(rPin * 2.5, Math.min(26, 22 * (vb.vw / 640)));
  const fTxt = Math.max(2.6, Math.min(9.5, 8.8 / Math.pow(vb.z, 0.78)));
  let pines = '<g class="bento-pines-capa" data-capa="aeropuertos">';
  aps.forEach(a => {
    const p = bentoProyectarMundo(a.lat, a.lon);
    const cls = a.icao === orig ? ' origen' : (destSet.has(a.icao) ? ' destino' : '');
    pines += '<g class="bento-ap-pin' + cls + '" data-mapa-ap="' + dspEsc(a.icao) + '">'
      + '<circle class="bento-ap-hit" cx="' + p.x.toFixed(2) + '" cy="' + p.y.toFixed(2) + '" r="' + rHit.toFixed(2) + '"/>'
      + '<circle class="bento-ap-dot" cx="' + p.x.toFixed(2) + '" cy="' + p.y.toFixed(2) + '" r="' + rPin.toFixed(2) + '"/>'
      + '<text x="' + (p.x + rPin * 1.4).toFixed(2) + '" y="' + (p.y + fTxt * 0.35).toFixed(2) + '" font-size="' + fTxt.toFixed(2) + '">' + dspEsc(a.icao) + '</text></g>';
  });
  pines += '</g>';

  let h = '<div class="bento-rutas-box">'
    + '<div class="bento-rutas-head"><h3>Red de rutas · ' + dspEsc(m.aerolinea_nombre || m.aerolinea_icao || 'Aerolínea')
    + (m.desdeCache ? ' <small>(caché local)</small>' : '') + '</h3>'
    + '<div class="dsp-acciones">'
    + '<button class="dsp-btn dsp-sec" type="button" data-mapa-acc="ver-todas">Ver todas</button>'
    + '<button class="dsp-btn dsp-sec" type="button" data-mapa-acc="cerrar">✕ Cerrar</button>'
    + '</div></div>';
  if (m.cargando) {
    return h + '<div class="dsp-nota">Cargando red de rutas…</div></div>';
  }
  if (m.avisoCache) {
    const horaC = bentoFormatearHoraCache(m.cacheTs);
    h += '<div class="bento-cache-aviso" role="status">' + dspEsc(m.avisoCache)
      + (horaC ? ' · guardado ' + dspEsc(horaC) : '') + '</div>';
  }
  if (m.error && !rutas.length) {
    return h + '<div class="bento-conflicto">' + dspEsc(m.error) + '</div></div>';
  }
  if (!rutas.length) {
    return h + '<div class="dsp-nota">No hay rutas cargadas en el catálogo para esta aerolínea.</div></div>';
  }
  const selO = m.selOrigen || '—';
  const selD = m.selDestino || '—';
  h += '<div class="bento-rutas-barra" data-mapa-barra="1">'
    + '<span class="bento-rutas-sel">Origen: <b data-mapa-sel-orig="1">' + dspEsc(selO) + '</b> · Destino: <b data-mapa-sel-dest="1">' + dspEsc(selD) + '</b></span>'
    + '<div class="dsp-acciones">'
    + '<button class="dsp-btn dsp-sec" type="button" data-mapa-acc="limpiar">Limpiar</button>'
    + '<button class="dsp-btn dsp-prim" type="button" data-mapa-acc="aplicar">Aplicar y cerrar</button>'
    + '</div></div>';
  h += '<div class="bento-rutas-visor">'
    + '<div class="bento-rutas-zoom">'
    + '<button type="button" data-mapa-zoom="out" aria-label="Alejar">−</button>'
    + '<button type="button" data-mapa-zoom="reset" aria-label="Restablecer zoom">' + Math.round(vb.z * 100) + '%</button>'
    + '<button type="button" data-mapa-zoom="in" aria-label="Acercar">+</button>'
    + '</div>'
    + '<div id="bento-rutas-mapbox" class="bento-rutas-mapbox" style="display:none"></div>'
    + '<svg class="bento-rutas-svg" viewBox="' + vb.str + '" role="img" aria-label="Mapa mundial de rutas">'
    + graticula + mundoPolis + arcos + pines + '</svg></div>';

  h += '<div class="bento-rutas-pie">' + bentoHtmlMapaRutasPie(m) + '</div>';
  return h + '</div>';
}

function bentoHtmlMapaRutasPie(st) {
  const m = st || bentoMapaEstado;
  const aps = m.aeropuertos || [];
  const rutas = m.rutas || [];
  const orig = m.filtroOrigen;
  const apByIcao = {};
  aps.forEach(a => { apByIcao[a.icao] = a; });
  const destsDesdeOrig = orig
    ? Array.from(new Set(rutas.filter(r => r.origen_icao === orig).map(r => r.destino_icao))).sort()
    : [];
  if (orig && apByIcao[orig]) {
    let p = '<div class="bento-rutas-dests">'
      + '<b>' + dspEsc(orig) + ' (' + dspEsc(apByIcao[orig].nombre) + ')</b>'
      + '<button class="dsp-btn dsp-prim" type="button" data-mapa-usar-origen="' + dspEsc(orig) + '">Usar como origen</button>'
      + '<button class="dsp-btn dsp-sec" type="button" data-mapa-usar-destino="' + dspEsc(orig) + '">Usar como destino</button>';
    if (destsDesdeOrig.length) {
      p += '<span class="bento-dest-lbl">Destinos desde ' + dspEsc(orig) + ':</span>';
      destsDesdeOrig.forEach(d => {
        const nom = (apByIcao[d] && apByIcao[d].nombre) || d;
        p += '<button class="bento-dest-chip" type="button" data-mapa-dest="' + dspEsc(d) + '">' + dspEsc(d) + ' · ' + dspEsc(nom) + '</button>';
      });
    }
    return p + '</div>';
  }
  return '<div class="dsp-nota">Pellizca o usa +/- para hacer zoom, arrastra para mover y toca un aeropuerto para elegirlo como origen o destino.</div>';
}

function bentoPintarMapaRutas() {
  const modal = document.getElementById('bento-rutas-modal');
  if (!modal) return;
  modal.classList.toggle('hidden', !bentoMapaEstado.abierto);
  if (!bentoMapaEstado.abierto) {
    bentoMapaDestruirGL();
    return;
  }
  modal.innerHTML = bentoHtmlMapaRutas(bentoMapaEstado);
  bentoMapaMontarGL();
  bentoMapaRedimensionar();
}

let bentoMapaUltimoError = null;

function bentoCerrarMapaRutas() {
  bentoMapaReqGen++;
  bentoMapaDrag.activo = false;
  bentoMapaDrag.movido = false;
  bentoMapaDrag.movidoHasta = 0;
  bentoMapaEstado.abierto = false;
  bentoPintarMapaRutas();
  bentoRestaurarFoco(bentoRutasUltimoFoco);
  bentoRutasUltimoFoco = null;
}

function bentoAplicarEstadoMapa(d, opts) {
  const o = opts || {};
  const enc = bentoMapaCalcularEncuadre(d.aeropuertos || []);
  let filtroInicial = o.preservarFiltro ? bentoMapaEstado.filtroOrigen : null;
  const posEl = typeof document !== 'undefined' ? document.getElementById('dsp-pos') : null;
  const posVal = posEl && typeof posEl.value === 'string' ? posEl.value : '';
  const origAct = String(posVal || dspOrigen || '').trim().toUpperCase();
  const destEl = typeof document !== 'undefined' ? document.getElementById('dsp-dest') : null;
  const destVal = destEl && typeof destEl.value === 'string' ? destEl.value : '';
  const destAct = String(destVal || dspDestino || '').trim().toUpperCase();
  if (!filtroInicial && !o.sinPreFiltro) {
    if (origAct && (d.aeropuertos || []).some(a => a.icao === origAct)) {
      filtroInicial = origAct;
    }
  }
  bentoMapaEstado = {
    abierto: true,
    cargando: false,
    error: null,
    desdeCache: !!o.desdeCache,
    cacheTs: o.cacheTs || Date.now(),
    avisoCache: o.avisoCache || null,
    mapaBase: 'offline_mundo',
    aerolinea_icao: d.aerolinea_icao,
    aerolinea_nombre: d.aerolinea_nombre || d.aerolinea_icao,
    aeropuertos: d.aeropuertos || [],
    rutas: d.rutas || [],
    filtroOrigen: filtroInicial,
    selOrigen: (o.preservarFiltro && bentoMapaEstado.selOrigen) || origAct || filtroInicial || null,
    selDestino: (o.preservarFiltro && bentoMapaEstado.selDestino) || destAct || null,
    zoom: enc.zoom,
    panX: enc.panX,
    panY: enc.panY,
    baseZoom: enc.zoom,
    basePanX: enc.panX,
    basePanY: enc.panY,
  };
  bentoPintarMapaRutas();
}

function bentoAbrirMapaRutas(aeroIcao) {
  const aero = String(aeroIcao || '').trim();
  if (!aero) {
    bentoMapaUltimoError = 'Selecciona una aerolínea primero.';
    aeroAviso('Rutas', bentoMapaUltimoError, 3000);
    return Promise.resolve(null);
  }
  if (!bentoMapaEstado.abierto && typeof document !== 'undefined') {
    bentoRutasUltimoFoco = document.activeElement || null;
  }
  const reqGen = ++bentoMapaReqGen;
  bentoCargarMundoOffline();
  const cached = bentoLeerCacheRutas(aero);
  if (cached && cached.data && cached.data.ok) {
    bentoAplicarEstadoMapa(cached.data, { desdeCache: true, cacheTs: cached.ts, avisoCache: null });
  }
  const baseUrl = (typeof window !== 'undefined' && window.location && window.location.origin && window.location.origin !== 'null')
    ? window.location.origin : '';
  const url = baseUrl + '/api/despacho/rutas_aerolinea?aerolinea=' + encodeURIComponent(aero);
  const usarFallbackCache = () => {
    const aviso = 'Mostrando caché (sin conexión)';
    if (reqGen === bentoMapaReqGen) {
      bentoAplicarEstadoMapa(cached.data, { desdeCache: true, cacheTs: cached.ts, avisoCache: aviso, preservarFiltro: true });
    }
    aeroAviso('Rutas', aviso, 4000);
    return cached.data;
  };
  return fetch(url, { headers: { Accept: 'application/json' } }).then(r => {
    if (!r) {
      return { ok: false, status: 0, motivo: 'Sin respuesta del servidor al consultar la red de rutas.' };
    }
    const status = typeof r.status === 'number' ? r.status : (r.ok ? 200 : 500);
    const parseJson = typeof r.json === 'function'
      ? r.json().catch(() => ({ __parse_err: true }))
      : Promise.resolve({ __parse_err: true });
    return parseJson.then(d => {
      if (d && d.__parse_err) {
        return { ok: false, status, motivo: 'Respuesta inválida del servidor al leer la red de rutas.' };
      }
      if (typeof r.ok === 'boolean' && !r.ok) {
        let fallback = 'Error al consultar la red de rutas.';
        if (status === 400) fallback = 'Parámetro de aerolínea inválido.';
        else if (status === 404) fallback = 'Esta aerolínea no tiene red de rutas registrada.';
        else if (status >= 500) fallback = 'Error del servidor (HTTP ' + status + ') al consultar la red de rutas.';
        return Object.assign({ ok: false, status, motivo: (d && d.motivo) || fallback }, d || {}, { ok: false, status });
      }
      return d;
    });
  }).then(d => {
    if (!d || !d.ok) {
      bentoMapaUltimoError = (d && d.motivo) || 'Error al consultar la red de rutas.';
      if (cached && cached.data && cached.data.ok) return usarFallbackCache();
      aeroAviso('Rutas', bentoMapaUltimoError, 4000);
      return d || null;
    }
    bentoMapaUltimoError = null;
    const saved = bentoGuardarCacheRutas(aero, d);
    if (reqGen === bentoMapaReqGen) {
      bentoAplicarEstadoMapa(d, { desdeCache: false, cacheTs: (saved && saved.ts) || Date.now(), avisoCache: null, preservarFiltro: !!cached });
    }
    dspActualizarPrevalidacion();
    return d;
  }).catch(() => {
    bentoMapaUltimoError = 'Sin conexión con el servidor; no se pudo cargar la red de rutas.';
    if (cached && cached.data && cached.data.ok) return usarFallbackCache();
    aeroAviso('Rutas', bentoMapaUltimoError, 4000);
    return null;
  });
}

function bentoFiltrarMapaOrigen(icao) {
  bentoMapaEstado.filtroOrigen = icao ? String(icao).trim().toUpperCase() : null;
  if (bentoMapaGL && bentoMapaMotor === 'mapbox') {
    try {
      const geo = bentoMapaGlGeoJson(bentoMapaEstado);
      const sr = bentoMapaGL.getSource && bentoMapaGL.getSource('bento-rutas');
      const sa = bentoMapaGL.getSource && bentoMapaGL.getSource('bento-aps');
      if (sr && sr.setData) sr.setData(geo.rutas);
      if (sa && sa.setData) sa.setData(geo.aps);
      const modal = document.getElementById('bento-rutas-modal');
      const pie = modal && modal.querySelector && modal.querySelector('.bento-rutas-pie');
      if (pie) pie.innerHTML = bentoHtmlMapaRutasPie(bentoMapaEstado);
      return;
    } catch (e) {}
  }
  bentoPintarMapaRutas();
}

function bentoDispararEventosCampo(el) {
  if (!el || typeof el.dispatchEvent !== 'function') return;
  ['input', 'change'].forEach(tipo => {
    try {
      if (typeof Event === 'function') el.dispatchEvent(new Event(tipo, { bubbles: true }));
      else el.dispatchEvent({ type: tipo, target: el, bubbles: true });
    } catch (e) {
      try { el.dispatchEvent({ type: tipo, target: el, bubbles: true }); } catch (e2) {}
    }
  });
}

function bentoAplicarParRuta(orig, dest, opts) {
  const o = String(orig || '').trim().toUpperCase();
  const d = dest ? String(dest).trim().toUpperCase() : null;
  const opciones = opts || {};
  if (!o) return false;
  // Rellena y sincroniza el campo real de Origen en Nuevo viaje (#dsp-pos)
  dspOrigen = o;
  const dspPos = document.getElementById('dsp-pos');
  if (dspPos) {
    dspPos.value = o;
    bentoDispararEventosCampo(dspPos);
  }
  const dspDest = document.getElementById('dsp-dest');
  if (d) {
    dspDestino = d;
    if (dspDest) {
      dspDest.value = d;
      bentoDispararEventosCampo(dspDest);
    }
  } else {
    // Si Destino coincidía con el nuevo origen, limpiarlo para evitar par inválido SKBO -> SKBO
    const destActual = String((dspDest && dspDest.value) || dspDestino || '').trim().toUpperCase();
    if (destActual && destActual === o) {
      dspDestino = '';
      if (dspDest) {
        dspDest.value = '';
        bentoDispararEventosCampo(dspDest);
      }
    }
  }
  // Activa filtro de rutas salientes desde el aeropuerto elegido
  bentoMapaEstado.filtroOrigen = o;
  // Sincroniza el borrador de preparativo local si existe (sin POST /api/jornada/preparativo ni mutar slots)
  if (bentoEstado.preparativo) {
    const base = Object.assign({}, bentoEstado.preparativo);
    base.origen_icao = o;
    if (d) base.destino_icao = d;
    else if (String(base.destino_icao || '').trim().toUpperCase() === o) base.destino_icao = '';
    if (bentoMapaEstado.aerolinea_icao) base.aerolinea_icao = bentoMapaEstado.aerolinea_icao;
    bentoEstado.preparativo = base;
  }
  const origEl = document.getElementById('bento-orig');
  if (origEl) {
    origEl.value = o;
    bentoDispararEventosCampo(origEl);
  }
  const destEl = document.getElementById('bento-dest');
  if (destEl) {
    if (d) {
      destEl.value = d;
      bentoDispararEventosCampo(destEl);
    } else if (String(destEl.value || '').trim().toUpperCase() === o) {
      destEl.value = '';
      bentoDispararEventosCampo(destEl);
    }
  }
  dspActualizarPrevalidacion();
  if (opciones.cerrar !== false) {
    bentoCerrarMapaRutas();
  } else {
    bentoFiltrarMapaOrigen(o);
  }
  if (bentoEstado.preparativo) bentoPintar();
  aeroAviso(d ? 'Ruta' : 'Origen', d ? (o + ' → ' + d + ' aplicado.') : ('Origen fijado en ' + o + '.'), 2500);
  return true;
}

function bentoActualizarBarraMapaDom() {
  const modal = document.getElementById('bento-rutas-modal');
  if (!modal || typeof modal.querySelector !== 'function') return;
  const oEl = modal.querySelector('[data-mapa-sel-orig]');
  const dEl = modal.querySelector('[data-mapa-sel-dest]');
  if (oEl) oEl.textContent = bentoMapaEstado.selOrigen || '—';
  if (dEl) dEl.textContent = bentoMapaEstado.selDestino || '—';
}

function bentoUsarComoOrigen(orig) {
  // Paso 6: actualiza Origen, resalta salidas y NO cierra el modal para permitir elegir Destino en el siguiente toque
  const o = String(orig || '').trim().toUpperCase();
  if (!o) return false;
  bentoMapaEstado.selOrigen = o;
  if (bentoMapaEstado.selDestino === o) bentoMapaEstado.selDestino = null;
  const ok = bentoAplicarParRuta(o, null, { cerrar: false });
  bentoActualizarBarraMapaDom();
  return ok;
}

function bentoUsarComoDestino(dest, opts) {
  const d = String(dest || '').trim().toUpperCase();
  if (!d) return false;
  const opciones = opts || {};
  const dspPos = document.getElementById('dsp-pos');
  const posVal = dspPos && typeof dspPos.value === 'string' ? dspPos.value : '';
  const origActual = String(bentoMapaEstado.selOrigen || posVal || dspOrigen || '').trim().toUpperCase();
  if (origActual && origActual === d) {
    aeroAviso('Destino', 'El destino no puede ser igual al origen (' + d + ').', 3000);
    return false;
  }
  bentoMapaEstado.selDestino = d;
  dspDestino = d;
  const dspDest = document.getElementById('dsp-dest');
  if (dspDest) {
    dspDest.value = d;
    bentoDispararEventosCampo(dspDest);
  }
  if (bentoEstado.preparativo) {
    const base = Object.assign({}, bentoEstado.preparativo);
    base.destino_icao = d;
    if (bentoMapaEstado.aerolinea_icao) base.aerolinea_icao = bentoMapaEstado.aerolinea_icao;
    bentoEstado.preparativo = base;
  }
  const destEl = document.getElementById('bento-dest');
  if (destEl) {
    destEl.value = d;
    bentoDispararEventosCampo(destEl);
  }
  dspActualizarPrevalidacion();
  bentoActualizarBarraMapaDom();
  if (opciones.cerrar === true) {
    bentoCerrarMapaRutas();
  }
  if (bentoEstado.preparativo) bentoPintar();
  aeroAviso('Destino', origActual ? (origActual + ' → ' + d + ' seleccionado.') : ('Destino fijado en ' + d + '.'), 2500);
  return true;
}

function bentoAplicarYCerrarMapa() {
  const o = bentoMapaEstado.selOrigen || bentoMapaEstado.filtroOrigen || null;
  const d = bentoMapaEstado.selDestino || null;
  if (o) {
    bentoAplicarParRuta(o, d, { cerrar: true });
    return true;
  }
  if (d) {
    bentoUsarComoDestino(d, { cerrar: true });
    return true;
  }
  bentoCerrarMapaRutas();
  return true;
}

function bentoLimpiarSeleccionMapa() {
  bentoMapaEstado.selOrigen = null;
  bentoMapaEstado.selDestino = null;
  dspOrigen = '';
  dspDestino = '';
  const dspPos = document.getElementById('dsp-pos');
  if (dspPos) { dspPos.value = ''; bentoDispararEventosCampo(dspPos); }
  const dspDestEl = document.getElementById('dsp-dest');
  if (dspDestEl) { dspDestEl.value = ''; bentoDispararEventosCampo(dspDestEl); }
  bentoFiltrarMapaOrigen(null);
  dspActualizarPrevalidacion();
  bentoActualizarBarraMapaDom();
  return true;
}

function bentoManejarClickMapa(e, modalRef) {
  const modal = modalRef || document.getElementById('bento-rutas-modal');
  const tgt = e && e.target;
  if (!tgt) return false;
  // Los botones de acción nunca quedan bloqueados por drag previo ni por bentoDebeBloquearClickPostLp()
  const usarO = tgt.closest && tgt.closest('[data-mapa-usar-origen]');
  if (usarO) {
    const cod = (usarO.dataset && usarO.dataset.mapaUsarOrigen) || (usarO.getAttribute && usarO.getAttribute('data-mapa-usar-origen')) || bentoMapaEstado.filtroOrigen;
    return bentoUsarComoOrigen(cod);
  }
  const usarD = tgt.closest && tgt.closest('[data-mapa-usar-destino]');
  if (usarD) {
    const cod = (usarD.dataset && usarD.dataset.mapaUsarDestino) || (usarD.getAttribute && usarD.getAttribute('data-mapa-usar-destino')) || bentoMapaEstado.filtroOrigen;
    return bentoUsarComoDestino(cod, { cerrar: false });
  }
  const destEl = tgt.closest && tgt.closest('[data-mapa-dest]');
  if (destEl && bentoMapaEstado.filtroOrigen) {
    const codD = (destEl.dataset && destEl.dataset.mapaDest) || (destEl.getAttribute && destEl.getAttribute('data-mapa-dest'));
    bentoMapaEstado.selOrigen = bentoMapaEstado.filtroOrigen;
    bentoMapaEstado.selDestino = codD;
    const ok = bentoAplicarParRuta(bentoMapaEstado.filtroOrigen, codD, { cerrar: false });
    bentoActualizarBarraMapaDom();
    return ok;
  }
  const zEl = tgt.closest && tgt.closest('[data-mapa-zoom]');
  if (zEl) {
    const zv = (zEl.dataset && zEl.dataset.mapaZoom) || (zEl.getAttribute && zEl.getAttribute('data-mapa-zoom'));
    if (zv === 'in') bentoMapaAjustarZoom(1.35);
    else if (zv === 'out') bentoMapaAjustarZoom(1 / 1.35);
    else bentoMapaResetVista();
    return true;
  }
  const accEl = tgt.closest && tgt.closest('[data-mapa-acc]');
  if (accEl) {
    const av = (accEl.dataset && accEl.dataset.mapaAcc) || (accEl.getAttribute && accEl.getAttribute('data-mapa-acc'));
    if (av === 'cerrar') { bentoCerrarMapaRutas(); }
    else if (av === 'ver-todas') { bentoFiltrarMapaOrigen(null); }
    else if (av === 'limpiar') { bentoLimpiarSeleccionMapa(); }
    else if (av === 'aplicar') { bentoAplicarYCerrarMapa(); }
    return true;
  }
  if (tgt === modal) {
    bentoCerrarMapaRutas();
    return true;
  }
  // Solo ignorar click residual inmediatamente tras arrastrar dentro del visor del mapa
  if (bentoMapaDrag.movido || (bentoMapaDrag.movidoHasta && Date.now() <= bentoMapaDrag.movidoHasta)) {
    bentoMapaDrag.movido = false;
    bentoMapaDrag.movidoHasta = 0;
    return false;
  }
  const svgEl = (tgt.closest && tgt.closest('.bento-rutas-svg'))
    || (modal && modal.querySelector && modal.querySelector('.bento-rutas-svg'));
  const tieneCoords = typeof e.clientX === 'number' && typeof e.clientY === 'number' && isFinite(e.clientX) && isFinite(e.clientY);
  if (tieneCoords && svgEl) {
    const cercano = bentoElegirAeropuertoMasCercanoSvg(e.clientX, e.clientY, svgEl, bentoMapaEstado);
    if (cercano) return bentoAplicarTapAeropuertoMapa(cercano);
  }
  const apEl = tgt.closest && tgt.closest('[data-mapa-ap]');
  if (apEl) {
    const cod = (apEl.dataset && apEl.dataset.mapaAp) || (apEl.getAttribute && apEl.getAttribute('data-mapa-ap'));
    return bentoAplicarTapAeropuertoMapa(cod);
  }
  return false;
}

(function bentoEngancharMapa() {
  const modal = document.getElementById('bento-rutas-modal');
  if (!modal) return;
  if (typeof window !== 'undefined' && window.addEventListener) {
    window.addEventListener('resize', bentoMapaRedimensionar);
    window.addEventListener('orientationchange', bentoMapaRedimensionar);
  }
  modal.addEventListener('wheel', e => {
    if (!e.target || !e.target.closest || !e.target.closest('.bento-rutas-visor')) return;
    e.preventDefault();
    bentoMapaAjustarZoom(e.deltaY < 0 ? 1.2 : 0.83);
  }, { passive: false });
  modal.addEventListener('pointerdown', e => {
    if (e.target && e.target.closest && e.target.closest('button')) return;
    const visor = e.target && e.target.closest && e.target.closest('.bento-rutas-visor');
    if (!visor) return;
    bentoMapaDrag.activo = true;
    bentoMapaDrag.movido = false;
    bentoMapaDrag.movidoHasta = 0;
    bentoMapaDrag.x = e.clientX;
    bentoMapaDrag.y = e.clientY;
    bentoMapaDrag.panX0 = bentoMapaEstado.panX || 0;
    bentoMapaDrag.panY0 = bentoMapaEstado.panY || 0;
    visor.classList.add('arrastrando');
  });
  modal.addEventListener('pointermove', e => {
    if (!bentoMapaDrag.activo) return;
    const dx = e.clientX - bentoMapaDrag.x;
    const dy = e.clientY - bentoMapaDrag.y;
    if (!bentoMapaDrag.movido && Math.hypot(dx, dy) > 6) bentoMapaDrag.movido = true;
    if (!bentoMapaDrag.movido) return;
    const visor = modal.querySelector('.bento-rutas-visor');
    const rect = visor && visor.getBoundingClientRect ? visor.getBoundingClientRect() : { width: BENTO_MAPA_W, height: BENTO_MAPA_H };
    bentoMapaEstado.panX = bentoMapaDrag.panX0;
    bentoMapaEstado.panY = bentoMapaDrag.panY0;
    bentoMapaPanear(dx, dy, rect.width, rect.height);
  });
  const finDrag = () => {
    const huboDrag = bentoMapaDrag.movido;
    bentoMapaDrag.activo = false;
    bentoMapaDrag.movido = false;
    bentoMapaDrag.movidoHasta = huboDrag ? (Date.now() + 250) : 0;
    const visor = modal.querySelector && modal.querySelector('.bento-rutas-visor');
    if (visor) visor.classList.remove('arrastrando');
  };
  modal.addEventListener('pointerup', finDrag);
  modal.addEventListener('pointercancel', finDrag);
  modal.addEventListener('touchstart', e => {
    if (e.touches && e.touches.length === 2 && e.target && e.target.closest && e.target.closest('.bento-rutas-visor')) {
      const a = e.touches[0], b = e.touches[1];
      bentoMapaDrag.pinchDist = Math.hypot(b.clientX - a.clientX, b.clientY - a.clientY);
      bentoMapaDrag.zoom0 = bentoMapaEstado.zoom || 1;
      bentoMapaDrag.activo = false;
    }
  }, { passive: true });
  modal.addEventListener('touchmove', e => {
    if (e.touches && e.touches.length === 2 && bentoMapaDrag.pinchDist > 0) {
      e.preventDefault();
      const a = e.touches[0], b = e.touches[1];
      const dist = Math.hypot(b.clientX - a.clientX, b.clientY - a.clientY);
      const ratio = dist / bentoMapaDrag.pinchDist;
      bentoMapaEstado.zoom = Math.min(BENTO_MAPA_MAX_ZOOM, Math.max(BENTO_MAPA_MIN_ZOOM, Math.round(bentoMapaDrag.zoom0 * ratio * 100) / 100));
      bentoMapaAplicarViewBoxDom();
    }
  }, { passive: false });
  modal.addEventListener('touchend', () => { bentoMapaDrag.pinchDist = 0; });
  modal.addEventListener('click', e => bentoManejarClickMapa(e, modal));
})();

function bentoManejarClickSavesModal(e, modalRef) {
  if (bentoDebeBloquearClickPostLp()) {
    if (e && typeof e.preventDefault === 'function') e.preventDefault();
    if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
    return false;
  }
  const modal = modalRef || document.getElementById('bento-saves-modal');
  const tgt = e && e.target;
  if (tgt === modal || (tgt && tgt.closest && tgt.closest('[data-bento-saves-cerrar]'))) {
    bentoEstado.savesAbierto = false;
    bentoEstado.menuSlotId = null;
    bentoEstado.confirmarEliminarSlot = null;
    bentoEstado.confirmarReemplazarSlot = null;
    bentoEstado.avisoSaves = null;
    bentoEstado.slotInspeccionado = null;
    bentoPintarSavesModal();
    bentoRestaurarFoco(bentoSavesUltimoFoco);
    bentoSavesUltimoFoco = null;
    return true;
  }
  if (tgt && tgt.closest && tgt.closest('[data-bento-cerrar-detalle]')) {
    bentoEstado.slotInspeccionado = null;
    bentoPintarSavesModal();
    return true;
  }
  const confDel = tgt && tgt.closest && tgt.closest('[data-bento-confirmar-del]');
  if (confDel) { bentoEliminarSlot(confDel.dataset.bentoConfirmarDel); return true; }
  if (tgt && tgt.closest && tgt.closest('[data-bento-cancelar-del]')) {
    bentoEstado.menuSlotId = null;
    bentoEstado.confirmarEliminarSlot = null;
    bentoPintarSavesModal();
    return true;
  }
  const reempEl = tgt && tgt.closest && tgt.closest('[data-bento-reemplazar]');
  if (reempEl) {
    const sid = Number(reempEl.dataset.bentoReemplazar);
    if (bentoEstado.confirmarReemplazarSlot !== sid) {
      bentoEstado.confirmarReemplazarSlot = sid;
      bentoPintarSavesModal();
      return true;
    }
    bentoEstado.confirmarReemplazarSlot = null;
    bentoGuardarJornada(null, sid);
    return true;
  }
  const loadEl = tgt && tgt.closest && tgt.closest('[data-bento-cargar]');
  if (loadEl) { bentoRestaurarSlot(loadEl.dataset.bentoCargar, null, false); return true; }
  const inspEl = tgt && tgt.closest && tgt.closest('[data-bento-inspeccionar]');
  if (inspEl) { bentoRestaurarSlot(inspEl.dataset.bentoInspeccionar, null, true); return true; }
  return true;
}

(function bentoEngancharSavesModal() {
  const modal = document.getElementById('bento-saves-modal');
  if (!modal) return;
  modal.addEventListener('pointerdown', e => {
    if (e.target && e.target.closest && e.target.closest('button')) return;
    const slotEl = e.target && e.target.closest && e.target.closest('.bento-slot[data-slot-id]');
    if (!slotEl) return;
    bentoIniciarLongPress(slotEl.dataset.slotId, e.clientX, e.clientY, slotEl);
  });
  modal.addEventListener('pointermove', e => bentoMoverLongPress(e.clientX, e.clientY));
  modal.addEventListener('pointerup', () => bentoCancelarLongPress());
  modal.addEventListener('pointerleave', () => bentoCancelarLongPress());
  modal.addEventListener('pointercancel', () => bentoCancelarLongPress());
  modal.addEventListener('scroll', () => bentoCancelarLongPress(), true);
  modal.addEventListener('contextmenu', e => {
    if (e.target && e.target.closest && e.target.closest('.bento-slot[data-slot-id]')) e.preventDefault();
  });
  modal.addEventListener('click', e => bentoManejarClickSavesModal(e, modal));
})();

function bentoInicializarPerfilSaves() {
  if (typeof fetch !== 'function') return Promise.resolve(null);
  return fetch('/api/cabina?desde=999999999').then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) return null;
    return typeof r.json === 'function' ? r.json() : null;
  }).then(d => {
    const pv = d && d.pasajeros && d.pasajeros.perfil_vuelo;
    if (pv === 'carrera' || pv === 'casual_hermano') {
      bentoEstado.perfil = pv;
    }
    return bentoCargarListaSaves(bentoEstado.perfil);
  }).catch(() => bentoCargarListaSaves(bentoEstado.perfil));
}

(function bentoEnganchar() {
  const el = document.getElementById('bento-hub');
  if (!el) return;
  bentoInicializarPerfilSaves();
  el.addEventListener('input', () => bentoCapturarBorradorDom());
  el.addEventListener('change', e => {
    bentoCapturarBorradorDom();
    if (e && e.target && e.target.id && e.target.id.startsWith('bento-')) {
      bentoSincronizarPermanencia({
        editado_en_menu: true,
        campos_editados: [e.target.id],
      });
    }
  });
  el.addEventListener('click', e => {
    const perfEl = e.target.closest && e.target.closest('[data-bento-perfil]');
    if (perfEl) {
      bentoCambiarPerfilVuelo(perfEl.dataset.bentoPerfil);
      return;
    }
    const navEl = e.target.closest && e.target.closest('[data-bento-nav]');
    if (navEl && navEl.dataset.bentoNav === 'inicio') {
      bentoEstado.savesAbierto = false;
      bentoEstado.slotInspeccionado = null;
      bentoEstado.conflictoAvion = null;
      bentoEstado.avisoSaves = null;
      if (bentoMapaEstado.abierto) bentoCerrarMapaRutas();
      bentoPintar();
      if (typeof el.scrollTo === 'function') el.scrollTo({ top: 0, behavior: 'smooth' });
      return;
    }
    const accEl = e.target.closest && e.target.closest('[data-bento-acc]');
    if (accEl) {
      const acc = accEl.dataset.bentoAcc;
      if (acc === 'libre') {
        bentoEstado.hubManual = false;
        bentoEstado.vueloLibreActivo = true;
        bentoEstado.visible = false;
        bentoPintar();
        dspCambiarVueloLibre(true);
      } else if (acc === 'entrar-linea') {
        bentoEntrarModoAerolineaDesdeHub();
      } else if (acc === 'abrir-saves') {
        bentoSavesUltimoFoco = typeof document !== 'undefined' ? document.activeElement : null;
        bentoEstado.savesAbierto = true;
        bentoEstado.avisoSaves = null;
        bentoEstado.slotInspeccionado = null;
        bentoEstado.menuSlotId = null;
        bentoEstado.confirmarEliminarSlot = null;
        bentoPintarSavesModal();
        bentoEnfocarModal(document.getElementById('bento-saves-modal'));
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

// ---- METAR (pedido del usuario el 2026-12-21: verlo y aprender a leerlo) ----
// Dos tarjetas: el aeropuerto con METAR más cercano al avión y el destino (el tramo del viaje
// o, si no hay, el destino de la ruta trazada). Cada pedacito del código se puede tocar para
// resaltar su explicación. Se pide solo al abrir el icono (server/metar.py, /api/metar).
let metarDatos = { cerca: null, destino: null, destIcao: null };
let metarSel = null;          // "cerca:3" = pedacito tocado
function metarDestino() {
  const est = typeof dspDatos !== 'undefined' && dspDatos && dspDatos.estado;
  const v = est && est.viaje, i = (est && est.tramo) || 0;
  if (v && v.tramos && i < v.tramos.length) return v.tramos[i].destino;
  return (typeof routeTarget !== 'undefined' && routeTarget && routeTarget.icao) || null;
}
function metarHtmlTarjeta(clave, titulo, r, boton) {
  let h = '<div class="aero-sec metar-sec"><div class="aero-sec-t">' + titulo;
  if (r && r.ok) {
    const extra = [r.nombre, r.dist_nm != null ? (r.dist_nm < 1 ? 'aquí mismo' : 'a ' + r.dist_nm + ' NM') : null,
      r.hace_min != null ? (r.hace_min < 1 ? 'recién' : 'hace ' + dspDuracion(r.hace_min)) : null].filter(Boolean);
    h += '<em>' + dspEsc(extra.join(' · ')) + '</em>';
  }
  h += (boton || '') + '</div>';
  if (!r) return h + '<div class="pax-vacio">Buscando…</div></div>';
  if (!r.ok) return h + '<div class="pax-vacio">' + dspEsc(r.motivo || 'Sin datos') + '</div></div>';
  h += '<div class="metar-raw">' + r.partes.map((p, i) => '<button type="button" class="metar-tok' + (p.d ? '' : ' sin')
    + (metarSel === clave + ':' + i ? ' on' : '') + '" data-metar-tok="' + clave + ':' + i + '">' + dspEsc(p.t) + '</button>').join('') + '</div>';
  h += '<div class="metar-lista">' + r.partes.map((p, i) => p.d ? '<div class="metar-fila' + (metarSel === clave + ':' + i ? ' on' : '')
    + '"><code>' + dspEsc(p.t) + '</code><span>' + dspEsc(p.d) + '</span></div>' : '').join('') + '</div>';
  return h + '</div>';
}
function metarHtml() {
  const d = metarDatos;
  // Actualizar va en la cabecera de la primera tarjeta: al final quedaba cortado abajo
  const act = ' <button type="button" class="dsp-chip metar-act" data-metar-actualizar="1">↻ Actualizar</button>';
  return metarHtmlTarjeta('cerca', 'Aeropuerto más cercano', d.cerca, act)
    + (d.destIcao ? metarHtmlTarjeta('destino', 'Destino · ' + dspEsc(d.destIcao), d.destino)
      : '<div class="aero-sec metar-sec"><div class="aero-sec-t">Destino</div><div class="pax-vacio">Sin destino: pide un viaje o traza una ruta.</div></div>');
}
function metarPintar() {
  const el = document.getElementById('aero-p-metar');
  if (el) el.innerHTML = metarHtml();
}
function metarPedir() {
  const s = typeof lastState !== 'undefined' ? lastState : null;
  const dest = metarDestino();
  metarDatos = { cerca: null, destino: null, destIcao: dest };
  metarSel = null;
  metarPintar();
  const pedir = url => fetch(url).then(r => (r && r.ok ? r.json() : { ok: false, motivo: 'Error del servidor.' }))
    .catch(() => ({ ok: false, motivo: 'Sin conexión con la app.' }));
  const cercaUrl = s && s.lat != null ? '/api/metar?lat=' + s.lat + '&lon=' + s.lon : null;
  (cercaUrl ? pedir(cercaUrl) : Promise.resolve({ ok: false, motivo: 'Sin posición del avión.' }))
    .then(r => { metarDatos.cerca = r; metarPintar(); });
  if (dest) pedir('/api/metar?icao=' + encodeURIComponent(dest)).then(r => { metarDatos.destino = r; metarPintar(); });
}
(function metarEnganchar() {
  const el = document.getElementById('aero-p-metar');
  if (!el) return;
  document.addEventListener('aero-pestana', e => { if (e.detail === 'metar') metarPedir(); });
  el.addEventListener('click', e => {
    const t = e.target.closest && e.target.closest('[data-metar-tok]');
    if (t) { metarSel = metarSel === t.dataset.metarTok ? null : t.dataset.metarTok; metarPintar(); return; }
    if (e.target.closest && e.target.closest('[data-metar-actualizar]')) metarPedir();
  });
})();
