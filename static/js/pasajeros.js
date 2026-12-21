// ---- Pasajeros: humor, puntaje y reseña (Etapa E del plan de cabina) ----
// El servidor (server/pasajeros.py, vía server/cabina.py) lleva el humor y el puntaje;
// acá se muestran: puntito de color en el botón del modo aerolínea (#aero-btn), pestaña
// Pasajeros de su panel (#pax-body) y los comentarios en el globito de la esquina
// (aeroAviso de despacho.js; nada de showToast: el modo no se mezcla con el mapa). Pide
// /api/cabina cada 2,5 s con desde= muy alto para no traer los anuncios (esos los pide
// cabina.js).
//
// Va último (usa aeroAviso/aeroAbierto/dspPestana de despacho.js y calificarAterrizaje de tools-ui.js).
// paxHtml/paxColor/paxEstrellas son puras para las pruebas (tests_js/pasajeros.test.js).

let paxDatos = null;           // último resumen de pasajeros
// Pines en el mapa (plan 3.7): dónde se dijo cada comentario y cada anuncio. Opcional y
// apagado por defecto (el modo no se mete en el mapa si no lo pides); el interruptor va
// en la pestaña Pasajeros. Solo en memoria: al recargar la página se van.
let aeroPines = (() => { try { return localStorage.getItem('aero.pines') === '1'; } catch (e) { return false; } })();
let aeroMarcas = [];
const AERO_MAX_PINES = 40;
function aeroPin(tipo, texto) {
  if (!aeroPines || !cur || typeof map === 'undefined' || !map || typeof mapboxgl === 'undefined') return;
  const el = document.createElement('div');
  el.className = 'aero-pin aero-pin-' + tipo;
  el.textContent = tipo === 'anuncio' ? '📢' : '💬';
  const m = new mapboxgl.Marker({ element: el, anchor: 'bottom' }).setLngLat([cur.lng, cur.lat])
    .setPopup(new mapboxgl.Popup({ offset: 18, closeButton: false, maxWidth: '280px' })
      .setHTML('<div class="aero-pin-txt">' + paxEsc(tipo === 'anuncio' ? texto : '«' + texto + '»') + '</div>'))
    .addTo(map);
  aeroMarcas.push(m);
  while (aeroMarcas.length > AERO_MAX_PINES) aeroMarcas.shift().remove();
}
function aeroQuitarPines() {
  aeroMarcas.forEach(m => m.remove());
  aeroMarcas = [];
}

let paxUltimoCom = null;       // null = no mostrar los comentarios viejos al cargar
let paxAsiento = null;         // asiento tocado en el mapa de la cabina
let paxZoom = 1;               // nivel de zoom del mapa de cabina (1..2.6)
let paxScroll = { left: 0, top: 0 };   // posición del visor táctil (no volver a la nariz al redibujar)
let paxTocando = false;        // dedo sobre .pax-visor: pospone el refresco de 2,5 s
let paxPintarPendiente = false;
let paxPinch = null;           // { dist, zoom } durante gesto de dos dedos
let paxDilemaVisto = null;     // id del último dilema avisado en el globito
let paxResenaVista = null;     // puntaje+humor de la reseña ya avisada

const PAX_ZOOM_MIN = 1;
const PAX_ZOOM_MAX = 2.6;
const PAX_ZOOM_PASO = 0.35;
const PAX_ZOOM_CODIGOS = 1.35; // desde este zoom se muestra el código (25C, 24C...) dentro de cada asiento

function paxAjustarZoom(z) {
  const n = Number(z);
  if (!Number.isFinite(n)) return PAX_ZOOM_MIN;
  return Math.round(Math.max(PAX_ZOOM_MIN, Math.min(PAX_ZOOM_MAX, n)) * 100) / 100;
}

function paxDistToques(t1, t2) {
  return Math.hypot((t2.clientX || 0) - (t1.clientX || 0), (t2.clientY || 0) - (t1.clientY || 0));
}

function paxZoomPorPinch(zoomBase, distIni, distActual) {
  if (!distIni || distIni <= 0 || !distActual || distActual <= 0) return paxAjustarZoom(zoomBase);
  return paxAjustarZoom(zoomBase * (distActual / distIni));
}

const PAX_MODOS = [['auto', 'Auto'], ['chill', 'Chill'], ['estandar', 'Estándar'], ['exigente', 'Exigente']];
// Mismos arquetipos que server/pasajeros.py (PERSONALIDADES)
const PAX_PERFILES = {
  frecuente: 'Viajero frecuente',
  turista: 'Turista',
  ejecutivo: 'Ejecutivo',
  nervioso: 'Nervioso',
  exigente: 'Exigente',
  durmiente: 'Durmiente',
  impaciente: 'Impaciente',
  medico: 'Médico a bordo',
  familia: 'Familia con niños',
  chistoso: 'Relajado / chistoso',
  esceptico: 'Escéptico / quejumbroso',
  fanatico: 'Entusiasta de aviación'
};
const PAX_GENEROS = { F: 'Mujer', M: 'Hombre' };

function paxColor(h) {
  return h >= 70 ? '#4ade80' : h >= 55 ? '#a3e635' : h >= 40 ? '#fbbf24' : h >= 20 ? '#fb923c' : '#ef4444';
}

// ---- Mapa de asientos (idea del usuario): la cabina del tipo de avión del vuelo ----
// Vista desde arriba con la nariz a la izquierda: mirando hacia la nariz, la ventanilla A
// queda abajo y la última letra arriba. El servidor manda las zonas (business, económica)
// con sus letras; "_" es un pasillo. Cada asiento con el color del humor de quien va
// sentado (el del grupo más su carácter); el que habló hace poco brilla, y tocarlo muestra qué dijo.
const PAX_PASO = 15.5, PAX_PASO_J = 23, PAX_X0 = 58, PAX_FILA = 14, PAX_PASILLO = 20;
function paxZonas(p) {
  if (p.zonas && p.zonas.length) return p.zonas;
  const l = p.letras || 'ABCDEF', m = Math.ceil(l.length / 2);
  return [{ filas: p.filas || 30, letras: l.slice(0, m) + '_' + l.slice(m), clase: 'y' }];
}
function paxAltoZona(letras) {
  let h = -2;
  letras.split('').forEach(c => { h += c === '_' ? PAX_PASILLO : PAX_FILA; });
  return h;
}
// Centros (y) de los bloques de asientos de unas letras, de arriba hacia abajo, con la
// cabina empezando en y=10; si se da `alto`, la zona se centra en esa altura.
function paxCentros(letras, alto) {
  const off = alto ? (alto - paxAltoZona(letras)) / 2 : 0;
  const out = [];
  let y = 10 + off;
  letras.split('_').reverse().forEach((b, i) => {
    if (i) y += PAX_PASILLO;
    out.push(y + (b.length * PAX_FILA - 2) / 2);
    y += b.length * PAX_FILA;
  });
  return out;
}
function paxHtmlAsientos(p, elegido, zoom) {
  if (!p || !p.asientos || p.sin_pasajeros) return '';
  const z = paxAjustarZoom(zoom == null ? paxZoom : zoom);
  const mostrarCod = z >= PAX_ZOOM_CODIGOS;
  const zonas = paxZonas(p);
  const ultimo = {};
  (p.todos || []).forEach(c => { if (c.asiento) ultimo[c.asiento] = c; });
  const fuera = {};
  ((p.desembarque && p.desembarque.asientos_fuera) || []).forEach(a => { fuera[a] = true; });
  const reciente = (p.todos || []).length ? (p.todos[p.todos.length - 1].asiento || null) : null;
  const altoMax = Math.max(PAX_FILA, Math.max.apply(null, zonas.map(z => paxAltoZona(z.letras || 'A_B'))));
  const H = altoMax + 20, mid = H / 2, k = H / 122;
  const c1 = Math.max(4, Math.min(21 * k, mid - 5));
  const c2 = Math.max(6, Math.min(33 * k, mid - 5));
  let largo = 0, total = 0;
  zonas.forEach(z => { largo += (Number(z.filas) || 0) * (z.clase === 'j' ? PAX_PASO_J : PAX_PASO); });
  const ancho = Math.max(112, PAX_X0 + largo + 34 + 8 * Math.max(0, zonas.length - 1));
  const pct = Math.round(z * 100);
  let h = '<div class="pax-zoom-bar">'
    + '<button type="button" class="dsp-chip" data-pax-zoom="-" title="Alejar">−</button>'
    + '<span class="pax-zoom-pct">' + pct + '%</span>'
    + '<button type="button" class="dsp-chip" data-pax-zoom="+" title="Acercar">+</button>'
    + '<button type="button" class="dsp-chip" data-pax-zoom="reset" title="Restablecer zoom">Reset</button>'
    + '</div><div class="pax-visor' + (z > 1 ? ' zoomed' : '') + '">'
    + '<svg class="pax-avion" style="width:' + pct + '%" viewBox="0 0 ' + ancho + ' ' + H + '" xmlns="http://www.w3.org/2000/svg">'
    + '<path class="pax-fuselaje" d="M8 ' + mid + ' C 8 ' + (mid - 39 * k) + ', 40 3, 70 3 L ' + (ancho - 30) + ' 3 Q ' + (ancho - 4) + ' 3, ' + (ancho - 4) + ' ' + mid + ' Q '
    + (ancho - 4) + ' ' + (H - 3) + ', ' + (ancho - 30) + ' ' + (H - 3) + ' L 70 ' + (H - 3) + ' C 40 ' + (H - 3) + ', 8 ' + (mid + 39 * k) + ', 8 ' + mid + ' Z"/>'
    + '<path class="pax-cabina" d="M14 ' + mid + ' C 14 ' + (mid - c1) + ', 26 ' + (mid - c2) + ', 40 ' + (mid - c2) + ' L 40 ' + (mid + c2)
    + ' C 26 ' + (mid + c2) + ', 14 ' + (mid + c1) + ', 14 ' + mid + ' Z"/>';
  // Centro de cada bloque de asientos (entre pasillos) de la zona más ancha: los bloques
  // de las otras zonas (business) se centran ahí. Un 787 tiene business 1-2-1 sobre una
  // económica 3-3-3: cada asiento de business queda sobre su bloque, no estirado (antes
  // se estiraban a todo el ancho y parecía un error).
  const centros = paxCentros(zonas.find(z => paxAltoZona(z.letras) === altoMax).letras);
  let x = PAX_X0, f = 0;
  zonas.forEach((z, zi) => {
    const j = z.clase === 'j', paso = j ? PAX_PASO_J : PAX_PASO, w = j ? 18 : 12, alto = j ? 16 : 12;
    if (zi > 0) x += 8;   // cocina / separación entre clases
    const bloques = z.letras.split('_').map(b => b.split('').reverse()).reverse();   // de arriba hacia abajo
    const misCentros = bloques.length === centros.length ? centros : paxCentros(z.letras, altoMax);
    // Número de fila en el primer pasillo de arriba
    const yNum = centros.length > 1 ? (centros[0] + centros[1]) / 2 + 3 : mid + 3;
    for (let i = 0; i < z.filas; i++) {
      f++;
      if (f === 1 || f % 5 === 0) h += '<text class="pax-fila-n" x="' + (x + 6) + '" y="' + yNum + '">' + f + '</text>';
      bloques.forEach((cols, bi) => {
        let y = misCentros[bi] - (cols.length * (alto + 2) - 2) / 2;
        cols.forEach(l => {
          const id = f + l, car = p.asientos[id];
          total++;
          if (car == null) {
            h += '<rect class="pax-libre" x="' + x + '" y="' + y + '" width="' + w + '" height="' + alto + '" rx="3"/>';
            if (mostrarCod) {
              h += '<text class="pax-asiento-cod pax-cod-libre" x="' + (x + w / 2) + '" y="' + (y + alto / 2 + 1.6) + '">' + id + '</text>';
            }
          } else {
            const humor = Math.max(0, Math.min(100, p.humor + car));
            const esVip = !!(p.recurrentes && p.recurrentes[id]);
            const cls = 'pax-ocupado' + (id === elegido ? ' sel' : '') + (id === reciente ? ' habla' : '') + (ultimo[id] ? ' dijo' : '') + (fuera[id] ? ' bajo' : '') + (esVip ? ' vip' : '');
            h += '<rect class="' + cls + '" data-asiento="' + id + '" x="' + x + '" y="' + y + '" width="' + w + '" height="' + alto + '" rx="3" fill="'
              + paxColor(humor) + '"/>';
            if (mostrarCod) {
              h += '<text class="pax-asiento-cod" x="' + (x + w / 2) + '" y="' + (y + alto / 2 + 1.6) + '">' + id + '</text>';
            }
          }
          y += alto + 2;
        });
      });
      x += paso;
    }
  });
  h += '</svg></div>';
  const n = Object.keys(p.asientos).length;
  let info = n + ' pasajeros a bordo de ' + total + '. Toca un asiento.';
  if (elegido && p.asientos[elegido] != null) {
    const humor = Math.max(0, Math.min(100, p.humor + p.asientos[elegido]));
    const car = p.asientos[elegido];
    const nom = p.nombres && p.nombres[elegido];
    const perf = p.perfiles && p.perfiles[elegido];
    const etiq = perf ? (PAX_PERFILES[perf] || perf) : '';
    const edad = p.edades && p.edades[elegido];
    const gen = p.generos && p.generos[elegido];
    const demo = [edad != null ? (edad + ' años') : '', gen ? (PAX_GENEROS[gen] || gen) : ''].filter(Boolean).join(' · ');
    const mem = p.memoria && p.memoria[elegido];
    const esEv = p.evento_raro && p.evento_raro.asiento === elegido;
    const memPartes = [];
    if (esEv) memPartes.push('Incidente en este vuelo');
    else if (mem && ((mem.malas || 0) + (mem.buenas || 0) > 0)) {
      if (mem.malas) memPartes.push(mem.malas + (mem.malas === 1 ? ' queja previa' : ' quejas previas'));
      if (mem.buenas) memPartes.push(mem.buenas + (mem.buenas === 1 ? ' reacción positiva' : ' reacciones positivas'));
    }
    const rec = p.recurrentes && p.recurrentes[elegido];
    if (rec && rec.ultimo_destino) memPartes.push('Vuelo previo a ' + rec.ultimo_destino);
    const hechosAs = (p.hechos_confirmados || []).filter(hc => hc && hc.asiento === elegido && hc.valor);
    hechosAs.forEach(hc => {
      memPartes.push((hc.tipo === 'estatus' ? 'Estatus: ' : '') + hc.valor);
    });
    if (fuera[elegido]) memPartes.push('Ya desembarcó');
    const memTxt = memPartes.join(' · ');
    const vipBadge = rec ? '<span class="pax-vip-badge">VIP · Recurrente</span>' : '';
    const cab = '<b>' + (nom ? paxEsc(nom) + '</b> · ' + paxEsc(elegido) : paxEsc(elegido) + '</b>') + vipBadge;
    const det = paxEsc(paxEstadoDe(humor)) + (car <= -10 ? ' · de los nerviosos' : car >= 10 ? ' · de los relajados' : '')
      + (ultimo[elegido] ? ' · «' + paxEsc(ultimo[elegido].texto) + '»' : ' · no ha dicho nada');
    if (etiq || demo || memTxt) {
      info = '<div class="pax-asiento-cab">' + cab + '</div>'
        + (etiq ? '<div class="pax-asiento-perfil">' + paxEsc(etiq) + '</div>' : '')
        + (demo ? '<div class="pax-asiento-demo">' + paxEsc(demo) + '</div>' : '')
        + (memTxt ? '<div class="pax-asiento-mem">' + paxEsc(memTxt) + '</div>' : '')
        + '<div class="pax-asiento-det">' + det + '</div>';
    } else {
      info = cab + ' · ' + det;
    }
  }
  return '<div class="pax-mapa">' + h + '<div class="pax-asiento-info">' + info + '</div></div>';
}
// Mismos cortes que server/pasajeros.py (ESTADOS)
function paxEstadoDe(h) {
  return h < 20 ? 'Furioso' : h < 40 ? 'Molesto' : h < 55 ? 'Inquieto' : h < 70 ? 'Tranquilo' : h < 85 ? 'Contento' : 'Encantado';
}

// "María Gómez" -> "María G."
function paxCorto(nombre) {
  if (!nombre) return '';
  const partes = String(nombre).split(' ');
  return partes.length > 1 ? partes[0] + ' ' + partes[partes.length - 1].charAt(0) + '.' : nombre;
}

function paxEstrellas(n) {
  return '★★★★★'.slice(0, n) + '☆☆☆☆☆'.slice(0, 5 - n);
}

function paxEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function paxHtmlResena(r) {
  if (!r) return '';
  let h = '<div class="pax-resena"><div class="pax-est">' + paxEstrellas(r.estrellas) + '</div>'
    + '<div class="pax-nota"><b>' + paxEsc(r.nota) + '</b><span>' + r.puntaje + ' puntos</span></div>'
    + (r.texto ? '<p>' + paxEsc(r.texto) + '</p>' : '');
  if (r.motivos && r.motivos.length) {
    h += '<div class="pax-motivos">';
    r.motivos.forEach(m => {
      h += '<div><span>' + paxEsc(m.motivo) + '</span><b class="' + (m.puntos > 0 ? 'dsp-bien' : 'dsp-mal') + '">'
        + (m.puntos > 0 ? '+' : '') + String(m.puntos).replace('.', ',') + '</b></div>';
    });
    h += '</div>';
  }
  return h + '</div>';
}

// Desembarque simple en puerta tras llegada normal (bloqueado si no hay parking confirmado)
function paxHtmlDesembarque(d) {
  if (!d || d.parking_confirmado === false) return '';
  const btnResp = '<div class="pax-desembarque-resp"><button type="button" class="dsp-btn dsp-sec cab-desembarque-btn" data-cab-desembarcar="1">Desembarcar ahora (respaldo)</button></div>';
  const txt = d.completado
    ? ('Desembarque completo · ' + d.inicial + ' pasajeros')
    : ('Desembarcando · ' + d.bajados + ' / ' + d.inicial + ' pasajeros');
  const pct = Math.max(0, Math.min(100, d.progreso || 0));
  const meta = d.completado ? '100%' : (pct + '%' + (d.fila_actual ? (' · Fila ' + d.fila_actual) : ''));
  return '<div class="pax-desembarque' + (d.completado ? ' listo' : '') + '"><div class="pax-desembarque-head"><span>'
    + paxEsc(txt) + '</span><small>' + paxEsc(meta) + '</small></div><i><em style="width:' + pct + '%"></em></i>'
    + (d.completado ? '' : btnResp) + '</div>';
}

// Evento raro en cabina (desmayo, crisis de pánico, pasajero conflictivo)
function paxHtmlEventoRaro(ev) {
  if (!ev) return '';
  return '<div class="pax-evento-raro' + (ev.requiere_desvio ? ' desvio' : '') + '"><small>'
    + paxEsc(ev.titulo || 'Incidente en cabina')
    + (ev.requiere_desvio ? ' · Desvío recomendado' : '') + '</small>'
    + '<p>' + paxEsc(ev.mensaje) + '</p>'
    + (ev.medico_a_bordo ? '<span class="pax-ev-med">Médico a bordo asistiendo</span>' : '')
    + '</div>';
}

// Dilema pendiente (Fase 5): la pregunta y un botón por opción
function paxHtmlDilema(d) {
  if (!d) return '';
  const min = Math.max(0, Math.round((d.quedan_s || 0) / 60));
  let h = '<div class="pax-dilema"><small>Decisión del capitán' + (min ? ' · quedan ' + min + ' min de vuelo' : '') + '</small>'
    + '<p>' + paxEsc(d.texto) + '</p><div class="pax-dil-btns">';
  (d.opciones || []).forEach(o => {
    h += '<button class="dsp-btn" data-dilema="' + d.id + '" data-op="' + paxEsc(o.id) + '">' + paxEsc(o.texto) + '</button>';
  });
  return h + '</div></div>';
}

// Vuelo de carga (Fase 5): el manifiesto del tramo y cómo va llegando
function paxHtmlCarga(p) {
  const c = p.carga;
  if (!c) return '<div class="aero-sec-t">Carga a bordo</div><div class="pax-vacio">Vuelo de carga: no hay pasajeros a bordo.</div>';
  const t = (c.kg / 1000).toLocaleString('es', { maximumFractionDigits: 1 });
  const flags = [c.fragil ? 'frágil: cuidado con los golpes' : '', c.perecedero ? 'perecedera: no llegues tarde' : ''].filter(Boolean);
  const color = p.puntaje >= 95 ? '#4ade80' : p.puntaje >= 80 ? '#a3e635' : p.puntaje >= 60 ? '#fbbf24' : '#ef4444';
  return '<div class="aero-sec-t">Carga a bordo</div><div class="pax-carga"><b>' + paxEsc(c.nombre) + '</b><span>' + t + ' t'
    + (flags.length ? ' · ' + paxEsc(flags.join(' · ')) : '') + '</span></div>'
    + '<div class="pax-fila"><span>Estado de la carga</span><b style="color:' + color + '">' + paxEsc(p.estado_carga || '—') + '</b></div>';
}

// Estado de emergencia, alternos reales de desvío y consecuencias de accidente/incidente
function paxHtmlEmergencia(p) {
  const est = p && p.estado_emergencia;
  const cons = p && p.consecuencias;
  const alts = (p && p.alternos) || [];
  const desv = p && p.desvio;
  if ((!est || est === 'NORMAL') && !cons && !alts.length && !desv) return '';
  const etq = {
    PRECAUCION: '⚠️ Precaución en cabina',
    EMERGENCIA_ACTIVA: '🚨 Emergencia activa',
    EVACUACION_IMPACTO: '🆘 Impacto / Evacuación',
  }[est] || ('⚠️ ' + (est || 'Emergencia'));
  const sevCls = est === 'EVACUACION_IMPACTO' ? ' crit' : (est === 'EMERGENCIA_ACTIVA' ? ' alerta' : '');
  const ultAl = p && p.ultima_alerta;
  let h = '<div class="pax-emergencia' + sevCls + '"><small>' + paxEsc(etq) + '</small>';
  if (ultAl && ultAl.causa) {
    const accTxt = ultAl.accion === 'desviar' ? 'Evaluar desvío' : 'Manejar en cabina';
    h += '<div class="pax-alerta-motivo"><b>[' + paxEsc(ultAl.codigo || 'ALT') + ']</b> '
      + paxEsc(ultAl.causa) + ' · <small>' + paxEsc(accTxt) + '</small></div>';
  }
  if (desv && desv.destino_alterno) {
    const origTxt = desv.destino_original ? (' (antes ' + paxEsc(desv.destino_original) + ')') : '';
    h += '<div class="pax-desvio-activo">✈️ Desviando a <b>' + paxEsc(desv.destino_alterno)
      + '</b> · ' + paxEsc(desv.nombre_alterno || '') + origTxt
      + '<small> · Actualiza el destino en MSFS 2020</small></div>';
  }
  if (alts.length) {
    h += '<div class="pax-alternos"><span class="pax-alt-tit">Aeropuertos alternos cercanos:</span><div class="pax-alt-btns">';
    alts.forEach(a => {
      h += '<button class="dsp-btn pax-alt-btn" data-pax-desviar="' + paxEsc(a.icao) + '">'
        + '<b>' + paxEsc(a.icao) + '</b> ' + paxEsc(a.nombre)
        + ' · ' + a.distancia_nm + ' NM · ' + String(a.rumbo_deg).padStart(3, '0') + '° · ~' + a.eta_min + ' min</button>';
    });
    h += '</div></div>';
  }
  if (cons) {
    h += '<div class="pax-cons">'
      + '<span>Ilesos: <b>' + (cons.ilesos || 0) + '</b></span>'
      + '<span>Heridos leves: <b>' + (cons.heridos_leves || 0) + '</b></span>'
      + '<span>Heridos graves: <b>' + (cons.heridos_graves || 0) + '</b></span>'
      + '<span>Fallecidos: <b>' + (cons.fallecidos || 0) + '</b></span>'
      + '</div>';
  }
  return h + '</div>';
}

// Servicio a bordo interactivo (Fase 1): visible en crucero en vuelos >= 40 min
function paxHtmlServicio(s) {
  if (!s) return '';
  const est = s.estado || 'NO_INICIADO';
  const etq = {
    NO_INICIADO: 'Servicio a bordo',
    OFRECIENDO_BEBIDA_SNACK: 'Sirviendo bebidas y snacks · ' + (s.progreso || 0) + '%',
    SERVICIO_COMPLETADO: 'Servicio a bordo completado',
    SUSPENDIDO_TURBULENCIA: 'Servicio suspendido por turbulencia',
  }[est] || 'Servicio a bordo';
  const btnTxt = est === 'SUSPENDIDO_TURBULENCIA' ? 'Reanudar servicio' : 'Iniciar servicio';
  const cls = est === 'SUSPENDIDO_TURBULENCIA' ? ' susp' : (est === 'SERVICIO_COMPLETADO' ? ' listo' : '');
  let h = '<div class="pax-servicio' + cls + '"><div class="pax-servicio-head"><span>🍽️ ' + paxEsc(etq) + '</span>';
  if (s.disponible) {
    h += '<button class="dsp-btn" data-pax-servicio="1">' + btnTxt + '</button>';
  } else {
    h += '<small>' + paxEsc(s.motivo || '') + '</small>';
  }
  h += '</div>';
  if (est === 'OFRECIENDO_BEBIDA_SNACK') {
    const pct = Math.max(0, Math.min(100, s.progreso || 0));
    h += '<i><em style="width:' + pct + '%"></em></i>';
  }
  return h + '</div>';
}

function paxHtml(p) {
  if (!p) return '<div class="hist-empty">Cargando…</div>';
  let h = paxHtmlEmergencia(p) + paxHtmlEventoRaro(p.evento_raro) + paxHtmlDilema(p.dilema);
  if (p.resena) h += paxHtmlResena(p.resena);
  if (!p.sin_pasajeros) {
    h += paxHtmlServicio(p.servicio);
    const desHtml = paxHtmlDesembarque(p.evacuacion_activa ? null : p.desembarque);
    h += desHtml || '<div class="pax-desembarque-resp"><button type="button" class="dsp-btn dsp-sec cab-desembarque-btn" data-cab-desembarcar="1">Desembarcar ahora (respaldo)</button></div>';
  }
  if (p.tramo_encadenado > 0 || (p.numero_tramo && p.numero_tramo >= 2)) {
    const numT = p.numero_tramo || (p.tramo_encadenado + 1);
    const fatPct = p.nivel_fatiga != null ? Math.round(Math.max(0, Math.min(1, p.nivel_fatiga)) * 100) : null;
    const prev = p.resumen_tramo_anterior;
    const propCon = p.proporcion_conexion != null ? Math.round(Math.max(0, Math.min(1, p.proporcion_conexion)) * 100) : null;
    const destPrev = prev && (prev.destino_icao || prev.destino);
    let conTxt = '';
    if (propCon != null) {
      if (propCon > 0) conTxt = ' · Conexión ' + propCon + '%';
      else if (p.categoria_ruta_previa === 'regional_terminal') conTxt = ' · Sin escala' + (destPrev ? (' en ' + paxEsc(destPrev)) : '');
    }
    const rec = (propCon == null || propCon > 0)
      ? (prev && prev.toque_duro ? ' · Recuerdan toque duro' : (prev && prev.hubo_desvio ? ' · Recuerdan desvío previo' : ''))
      : '';
    h += '<div class="pax-tramo-encadenado">🔁 Tramo encadenado #' + (p.tramo_encadenado || (numT - 1))
      + ' (Salto ' + numT + ')' + conTxt + (fatPct != null ? (' · Fatiga ' + fatPct + '%') : '') + rec + '</div>';
  }
  if (p.escala_cumplida && p.ultima_escala_min != null) {
    h += '<div class="pax-escala-badge">⏱️ Escala cumplida · +' + Math.round(p.ultima_escala_min) + ' min</div>';
  }
  if (p.modo_relax_crucero) {
    h += '<div class="pax-relax-badge">😌 Crucero relax' + (p.modo_nocturno_silencio ? ' · 🌙 Silencio nocturno' : '') + '</div>';
  }
  // Arriba, lado a lado: cómo van (o la carga) y el puntaje del vuelo
  h += '<div class="aero-2col">';
  if (p.sin_pasajeros) {
    h += '<div class="aero-sec">' + paxHtmlCarga(p) + '</div>';
  } else {
    h += '<div class="aero-sec pax-humor"><div class="aero-sec-t">Ánimo a bordo</div><div class="pax-cifra"><b style="color:' + paxColor(p.humor) + '">'
      + paxEsc(p.estado) + (p.nervios ? ' · nerviosos' : '') + '</b></div>'
      + '<i><em style="width:' + Math.max(3, p.humor) + '%;background:' + paxColor(p.humor) + '"></em></i></div>';
  }
  h += '<div class="aero-sec pax-puntaje"><div class="aero-sec-t">Puntaje del vuelo</div><div class="pax-cifra"><b>'
    + p.puntaje + ' · ' + paxEsc(p.nota) + '</b><small>Sale de cómo vuelas: suavidad, horario y procedimientos</small></div></div></div>';
  if (!p.sin_pasajeros) {
    if (p.asientos) {
      const totalFilas = paxZonas(p).reduce((a, z) => a + (Number(z.filas) || 0), 0);
      h += '<div class="aero-sec"><div class="aero-sec-t">Cabina<em>' + paxEsc(p.cabina || 'A320') + ' · ' + totalFilas + (totalFilas === 1 ? ' fila' : ' filas') + '</em></div>' + paxHtmlAsientos(p, paxAsiento) + '</div>';
    }
    const coms = (p.todos || []).slice().reverse();
    h += '<div class="aero-sec"><div class="aero-sec-t">Lo que dicen</div>';
    if (!coms.length) h += '<div class="pax-vacio">Todavía nada. Los pasajeros hablan cuando algo pasa.</div>';
    coms.forEach(c => {
      h += '<div class="pax-com ' + (c.tono === 'bien' ? 'pax-bien' : 'pax-mal') + '"' + (c.asiento ? ' data-asiento="' + paxEsc(c.asiento) + '"' : '') + '>'
        + (c.asiento ? '<span class="pax-quien">' + paxEsc(paxCorto(c.nombre) || c.asiento) + (c.nombre ? ' · ' + paxEsc(c.asiento) : '') + '</span>' : '')
        + '«' + paxEsc(c.texto) + '»</div>';
    });
    h += '</div>';
  }
  h += '<div class="aero-sec"><div class="aero-sec-t">Ajustes</div>';
  h += '<div class="dsp-tiempo pax-modos"><span>Exigencia</span><div class="seg">';
  PAX_MODOS.forEach(([v, txt]) => {
    const auto = v === 'auto' && p.modo === 'auto' ? ' (' + (PAX_MODOS.find(m => m[0] === p.modo_efectivo) || [0, ''])[1] + ')' : '';
    h += '<button type="button" class="dsp-chip' + (p.modo === v ? ' on' : '') + '" data-pax-modo="' + v + '">' + txt + auto + '</button>';
  });
  h += '</div></div>';
  const pv = p.perfil_vuelo === 'casual_hermano' ? 'casual_hermano' : 'carrera';
  h += '<div class="dsp-tiempo pax-perfil-vuelo"><span>Perfil de vuelo</span><div class="seg">'
    + '<button type="button" class="dsp-chip' + (pv === 'carrera' ? ' on' : '') + '" data-pax-perfil="carrera">Carrera</button>'
    + '<button type="button" class="dsp-chip' + (pv === 'casual_hermano' ? ' on' : '') + '" data-pax-perfil="casual_hermano">Casual / Hermano</button>'
    + '</div></div>';
  h += '<div class="cab-sw pax-pines"><div><b>Pines en el mapa</b><span>Marca dónde dijeron cada cosa los pasajeros y la tripulación. '
    + 'Tócalos para leerlos.</span></div>'
    + '<button type="button" class="cab-toggle' + (aeroPines ? ' on' : '') + '" data-pax-pines="1" title="Prender o apagar los pines"><i></i></button></div></div>';
  return h;
}

// ---- DOM ----
function paxPintar(forzar) {
  const body = document.getElementById('pax-body');
  if (body && aeroAbierto() && dspPestana === 'pasajeros') {
    // Mientras el usuario desliza o hace pinch en el iPad, posponemos el refresco de 2,5 s
    // para no cortar el gesto táctil ni devolver el scroll a la nariz del avión.
    if (paxTocando && !forzar) {
      paxPintarPendiente = true;
    } else {
      paxPintarPendiente = false;
      const visor = body.querySelector('.pax-visor');
      if (visor) { paxScroll.left = visor.scrollLeft; paxScroll.top = visor.scrollTop; }
      body.innerHTML = paxHtml(paxDatos);
      const visor2 = body.querySelector('.pax-visor');
      if (visor2 && (paxScroll.left || paxScroll.top)) {
        // Restaurar en seco (sin scroll-behavior: smooth) para no animar desde 0
        visor2.style.scrollBehavior = 'auto';
        visor2.scrollLeft = paxScroll.left;
        visor2.scrollTop = paxScroll.top;
        visor2.style.scrollBehavior = '';
      }
    }
  }
  const punto = document.getElementById('pax-punto');
  if (punto && paxDatos) {
    punto.style.background = paxDatos.sin_pasajeros ? 'transparent' : paxColor(paxDatos.humor);
  }
}

function paxProcesarDatos(p) {
  if (!p) return;
  if (typeof cabModoNocturno !== 'undefined') cabModoNocturno = !!p.modo_nocturno_silencio;
  const previos = (paxDatos && paxDatos.todos) || [];
  if (paxUltimoCom == null) {
    p.todos = p.comentarios;                 // al cargar: la lista sí, los avisos no
  } else {
    if (p.ultimo_comentario < paxUltimoCom) { p.todos = p.comentarios; }   // reinició el server
    else p.todos = previos.concat(p.comentarios).slice(-20);
    p.comentarios.forEach(c => {
      const quien = c.responde_a
        ? ((c.asiento || 'Pasajero') + ' → ' + c.responde_a)
        : (c.nombre ? paxCorto(c.nombre) + ' · ' + c.asiento : c.asiento ? 'Pasajero del ' + c.asiento : 'Pasajeros');
      const clave = String(c.clave || '');
      const esEsp = clave.indexOf('esp_') === 0;
      const esEmerg = clave.indexOf('emerg_') === 0;
      const esVoz = clave.indexOf('voz_') === 0;
      if (typeof cabEncolarReaccion === 'function') {
        const cue = esEmerg
          ? (clave === 'emerg_toque_duro' ? 'alerta' : 'panico')
          : null;
        cabEncolarReaccion({
          turno_id: c.id != null ? ('com_' + c.id) : null,
          titulo: quien, texto: '«' + c.texto + '»', asiento: c.asiento,
          personalidad: (p.perfiles && c.asiento) ? p.perfiles[c.asiento] : null,
          genero: (p.generos && c.asiento) ? p.generos[c.asiento] : null,
          tono: c.tono, prioridad: esVoz ? 2 : (esEmerg ? 1 : (esEsp ? 0 : 1)), cue,
        });
      } else {
        aeroAviso(quien, '«' + c.texto + '»', 6000);
      }
      aeroPin(c.tono === 'bien' ? 'bien' : 'mal', c.texto);
    });
  }
  paxUltimoCom = p.ultimo_comentario;
  if (p.resena) {
    const clave = p.resena.puntaje + '/' + p.resena.humor + '/' + p.resena.estrellas;
    if (paxResenaVista !== null && paxResenaVista !== clave) {
      aeroAviso('Reseña del vuelo', paxEstrellas(p.resena.estrellas) + ' · ' + p.resena.nota, 10000);
    }
    paxResenaVista = clave;
  } else if (paxResenaVista === null) {
    paxResenaVista = '';
  }
  if (paxDatos && paxDatos.vuelo_n !== p.vuelo_n) paxAsiento = null;   // otro vuelo, otra gente
  if (p.dilema && p.dilema.id !== paxDilemaVisto) {
    if (paxDilemaVisto !== null || paxUltimoCom !== null) aeroAviso('Decisión · abre Pasajeros', p.dilema.texto, 12000);
    paxDilemaVisto = p.dilema.id;
  }
  const ab = document.getElementById('aero-btn');
  if (ab) ab.classList.toggle('dilema', !!p.dilema);
  if (p.perfil_vuelo && typeof bentoSincronizarPerfil === 'function'
      && typeof bentoEstado !== 'undefined' && bentoEstado && bentoEstado.perfil !== p.perfil_vuelo) {
    bentoSincronizarPerfil(p.perfil_vuelo, { sinRecargar: false });
  }
  paxDatos = p;
  paxPintar();
}

let paxPedirSeq = 0;
let paxPedirAplicado = 0;
function paxPedir() {
  const seq = ++paxPedirSeq;
  const url = '/api/cabina?desde=999999999' + (paxUltimoCom == null ? '' : '&desde_com=' + paxUltimoCom);
  fetch(url).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) return null;
    return r.json();
  }).then(d => {
    if (!d || !d.pasajeros) return;
    if (seq < paxPedirAplicado) return;   // descarta respuesta vieja fuera de orden
    paxPedirAplicado = seq;
    paxProcesarDatos(d.pasajeros);
  }).catch(() => {});
}

function paxModo(modo) {
  return fetch('/api/cabina/modo', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ modo }) }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) throw new Error('HTTP');
    return r.json();
  }).then(d => {
    if (d && d.ok && paxDatos) { Object.assign(paxDatos, { modo: d.pasajeros.modo, modo_efectivo: d.pasajeros.modo_efectivo }); paxPintar(); }
    return d;
  }).catch(() => {
    if (typeof aeroAviso === 'function') aeroAviso('Pasajeros', 'Sin conexión; no cambió el modo.', 3000);
    return null;
  });
}

function paxCambiarPerfilVuelo(perfil) {
  const pv = String(perfil || '').trim().toLowerCase();
  if (pv !== 'carrera' && pv !== 'casual_hermano') return Promise.resolve({ ok: false, motivo: 'Perfil inválido' });
  return fetch('/api/cabina/perfil_vuelo', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ perfil: pv }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo cambiar el perfil.' }))
        : { ok: false, motivo: 'No se pudo cambiar el perfil.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      if (typeof aeroAviso === 'function') aeroAviso('Perfil de vuelo', (d && d.motivo) || 'No se pudo cambiar', 3500);
      return d || { ok: false };
    }
    const pvFinal = d.perfil_vuelo || pv;
    if (paxDatos) {
      paxDatos.perfil_vuelo = pvFinal;
      paxPintar();
    }
    if (typeof bentoSincronizarPerfil === 'function') {
      bentoSincronizarPerfil(pvFinal);
    }
    return d;
  }).catch(() => {
    if (typeof aeroAviso === 'function') aeroAviso('Perfil de vuelo', 'Sin conexión; el perfil no cambió.', 3500);
    return { ok: false, motivo: 'Sin conexión' };
  });
}

function paxDesviarAlterno(icao) {
  const cod = String(icao || '').trim().toUpperCase();
  if (!cod) return Promise.resolve({ ok: false, motivo: 'Indica un alterno.' });
  return fetch('/api/cabina/desviar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ icao: cod }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo desviar.' }))
        : { ok: false, motivo: 'No se pudo desviar.' };
    }
    return r.json();
  }).then(r => {
    if (!r || !r.ok) {
      if (typeof aeroAviso === 'function') aeroAviso('Desvío', (r && r.motivo) || 'No se pudo desviar', 4000);
      return r || { ok: false };
    }
    if (r.pasajeros) {
      paxPedirAplicado = ++paxPedirSeq;
      paxDatos = Object.assign({}, paxDatos || {}, r.pasajeros);
      paxPintar();
    }
    if (r.aviso_plan && typeof aeroAviso === 'function') {
      aeroAviso('Desvío · MSFS', r.aviso_plan, 5500);
    }
    if (r.reaccion && r.reaccion.texto && typeof cabEncolarReaccion === 'function') {
      cabEncolarReaccion({
        turno_id: r.reaccion.id != null ? ('com_' + r.reaccion.id) : null,
        titulo: 'Desvío · ' + r.icao, texto: '«' + r.reaccion.texto + '»',
        asiento: r.reaccion.asiento, tono: 'mal', prioridad: 2, cue: 'alerta',
      });
    }
    return r;
  }).catch(() => {
    if (typeof aeroAviso === 'function') aeroAviso('Desvío', 'Sin conexión; el destino no cambió.', 4000);
    return { ok: false, motivo: 'Sin conexión' };
  });
}

(function paxEnganchar() {
  const body = document.getElementById('pax-body');
  if (!body) return;
  document.addEventListener('aero-pestana', e => { if (e.detail === 'pasajeros') { paxPintar(); paxPedir(); } });
  body.addEventListener('scroll', e => {
    if (e.target && e.target.classList && e.target.classList.contains('pax-visor')) {
      paxScroll.left = e.target.scrollLeft;
      paxScroll.top = e.target.scrollTop;
    }
  }, true);
  body.addEventListener('touchstart', e => {
    const visor = e.target.closest && e.target.closest('.pax-visor');
    if (!visor) return;
    paxTocando = true;
    if (e.touches && e.touches.length === 2) {
      paxPinch = { dist: paxDistToques(e.touches[0], e.touches[1]), zoom: paxZoom };
      e.preventDefault();
    }
  }, { passive: false });
  body.addEventListener('touchmove', e => {
    if (!paxPinch || !e.touches || e.touches.length !== 2) return;
    e.preventDefault();
    const antes = paxZoom;
    const nuevo = paxZoomPorPinch(paxPinch.zoom, paxPinch.dist, paxDistToques(e.touches[0], e.touches[1]));
    if (nuevo === antes) return;
    paxZoom = nuevo;
    const cruzoUmbral = (antes < PAX_ZOOM_CODIGOS) !== (nuevo < PAX_ZOOM_CODIGOS);
    if (cruzoUmbral) {
      paxPintar(true);
    } else {
      const pct = Math.round(nuevo * 100) + '%';
      const svg = body.querySelector('.pax-avion');
      if (svg) svg.style.width = pct;
      const visor = body.querySelector('.pax-visor');
      if (visor) visor.classList.toggle('zoomed', nuevo > 1);
      const lbl = body.querySelector('.pax-zoom-pct');
      if (lbl) lbl.textContent = pct;
    }
  }, { passive: false });
  const finToque = e => {
    const n = e.touches ? e.touches.length : 0;
    if (n < 2) paxPinch = null;
    if (n === 0) {
      const habiaPend = paxPintarPendiente;
      paxTocando = false;
      if (habiaPend) paxPintar(true);
    }
  };
  body.addEventListener('touchend', finToque, { passive: true });
  body.addEventListener('touchcancel', finToque, { passive: true });
  body.addEventListener('click', e => {
    const zm = e.target.closest && e.target.closest('[data-pax-zoom]');
    if (zm) {
      const acc = zm.dataset.paxZoom;
      paxZoom = acc === '+' ? paxAjustarZoom(paxZoom + PAX_ZOOM_PASO)
        : acc === '-' ? paxAjustarZoom(paxZoom - PAX_ZOOM_PASO)
        : PAX_ZOOM_MIN;
      if (acc === 'reset' || paxZoom === PAX_ZOOM_MIN) paxScroll = { left: 0, top: 0 };
      paxPintar(true);
      return;
    }
    const m = e.target.closest && e.target.closest('[data-pax-modo]');
    if (m) paxModo(m.dataset.paxModo);
    const pvBtn = e.target.closest && e.target.closest('[data-pax-perfil]');
    if (pvBtn) { paxCambiarPerfilVuelo(pvBtn.dataset.paxPerfil); return; }
    if (e.target.closest && e.target.closest('[data-cab-desembarcar]')) {
      if (typeof cabForzarDesembarque === 'function') cabForzarDesembarque();
      return;
    }
    const altBtn = e.target.closest && e.target.closest('[data-pax-desviar]');
    if (altBtn) {
      if (altBtn.disabled) return;
      altBtn.disabled = true;
      paxDesviarAlterno(altBtn.dataset.paxDesviar).finally(() => { altBtn.disabled = false; });
      return;
    }
    const srvBtn = e.target.closest && e.target.closest('[data-pax-servicio]');
    if (srvBtn) {
      if (srvBtn.disabled) return;
      srvBtn.disabled = true;
      fetch('/api/cabina/servicio', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
        .then(r => {
          if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
            return r && typeof r.json === 'function' ? r.json().catch(() => ({ ok: false, motivo: 'No disponible' })) : { ok: false, motivo: 'No disponible' };
          }
          return r.json();
        }).then(r => {
          if (r && r.pasajeros) { paxPedirAplicado = ++paxPedirSeq; paxDatos = Object.assign({}, paxDatos || {}, r.pasajeros); paxPintar(); }
          if (!r || !r.ok) { if (typeof aeroAviso === 'function') aeroAviso('Servicio a bordo', (r && r.motivo) || 'No disponible'); return; }
          if (r.reacciones && r.reacciones.length && typeof cabEncolarReaccion === 'function') {
            r.reacciones.forEach(c => {
              const titulo = c.responde_a ? ((c.asiento || 'Pasajero') + ' → ' + c.responde_a) : ('Asiento ' + (c.asiento || ''));
              cabEncolarReaccion({ turno_id: c.id != null ? ('com_' + c.id) : null, titulo, texto: '«' + c.texto + '»', asiento: c.asiento, personalidad: c.perfil || null, tono: c.tono, prioridad: 1 });
            });
          }
        }).catch(() => {
          if (typeof aeroAviso === 'function') aeroAviso('Servicio a bordo', 'Sin conexión; no se pudo iniciar el servicio.', 3500);
        }).finally(() => { srvBtn.disabled = false; });
      return;
    }
    const dil = e.target.closest && e.target.closest('[data-dilema]');
    if (dil) {
      if (dil.disabled) return;
      dil.disabled = true;
      fetch('/api/cabina/dilema', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: +dil.dataset.dilema, opcion: dil.dataset.op }) })
        .then(r => {
          if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
            return r && typeof r.json === 'function' ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo enviar la decisión.' })) : { ok: false, motivo: 'No se pudo enviar la decisión.' };
          }
          return r.json();
        }).then(r => {
          if (!r || !r.ok) aeroAviso('Pasajeros', (r && r.motivo) || 'No se pudo');
          paxPedir();
        }).catch(() => {
          if (typeof aeroAviso === 'function') aeroAviso('Pasajeros', 'Sin conexión; no se envió la decisión.', 3500);
        }).finally(() => { dil.disabled = false; });
      return;
    }
    const as = e.target.closest && e.target.closest('[data-asiento]');
    if (as) { paxAsiento = as.dataset.asiento === paxAsiento ? null : as.dataset.asiento; paxPintar(); }
    if (e.target.closest && e.target.closest('[data-pax-pines]')) {
      aeroPines = !aeroPines;
      try { localStorage.setItem('aero.pines', aeroPines ? '1' : '0'); } catch (err) {}
      if (!aeroPines) aeroQuitarPines();
      paxPintar();
    }
  });
  paxPedir();
  // Si cabTimer ya está consultando /api/cabina (con pasajeros incluidos), evita el segundo polling duplicado
  setInterval(() => { if (typeof cabTimer === 'undefined' || !cabTimer) paxPedir(); }, 3500);
})();
