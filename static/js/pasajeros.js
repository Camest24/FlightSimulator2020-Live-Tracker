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
let paxDilemaVisto = null;     // id del último dilema avisado en el globito
let paxResenaVista = null;     // puntaje+humor de la reseña ya avisada

const PAX_MODOS = [['auto', 'Auto'], ['chill', 'Chill'], ['estandar', 'Estándar'], ['exigente', 'Exigente']];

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
function paxHtmlAsientos(p, elegido) {
  if (!p || !p.asientos || p.sin_pasajeros) return '';
  const zonas = paxZonas(p);
  const ultimo = {};
  (p.todos || []).forEach(c => { if (c.asiento) ultimo[c.asiento] = c; });
  const reciente = (p.todos || []).length ? (p.todos[p.todos.length - 1].asiento || null) : null;
  const altoMax = Math.max.apply(null, zonas.map(z => paxAltoZona(z.letras)));
  const H = altoMax + 20, mid = H / 2, k = H / 122;
  let largo = 0, total = 0;
  zonas.forEach(z => { largo += z.filas * (z.clase === 'j' ? PAX_PASO_J : PAX_PASO); });
  const ancho = PAX_X0 + largo + 34 + 8 * (zonas.length - 1);
  let h = '<svg class="pax-avion" viewBox="0 0 ' + ancho + ' ' + H + '" xmlns="http://www.w3.org/2000/svg">'
    + '<path class="pax-fuselaje" d="M8 ' + mid + ' C 8 ' + (mid - 39 * k) + ', 40 3, 70 3 L ' + (ancho - 30) + ' 3 Q ' + (ancho - 4) + ' 3, ' + (ancho - 4) + ' ' + mid + ' Q '
    + (ancho - 4) + ' ' + (H - 3) + ', ' + (ancho - 30) + ' ' + (H - 3) + ' L 70 ' + (H - 3) + ' C 40 ' + (H - 3) + ', 8 ' + (mid + 39 * k) + ', 8 ' + mid + ' Z"/>'
    + '<path class="pax-cabina" d="M14 ' + mid + ' C 14 ' + (mid - 21) + ', 26 ' + (mid - 33) + ', 40 ' + (mid - 33) + ' L 40 ' + (mid + 33)
    + ' C 26 ' + (mid + 33) + ', 14 ' + (mid + 21) + ', 14 ' + mid + ' Z"/>';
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
          } else {
            const humor = Math.max(0, Math.min(100, p.humor + car));
            const cls = 'pax-ocupado' + (id === elegido ? ' sel' : '') + (id === reciente ? ' habla' : '') + (ultimo[id] ? ' dijo' : '');
            h += '<rect class="' + cls + '" data-asiento="' + id + '" x="' + x + '" y="' + y + '" width="' + w + '" height="' + alto + '" rx="3" fill="'
              + paxColor(humor) + '"/>';
          }
          y += alto + 2;
        });
      });
      x += paso;
    }
  });
  h += '</svg>';
  const n = Object.keys(p.asientos).length;
  let info = n + ' pasajeros a bordo de ' + total + '. Toca un asiento.';
  if (elegido && p.asientos[elegido] != null) {
    const humor = Math.max(0, Math.min(100, p.humor + p.asientos[elegido]));
    const car = p.asientos[elegido];
    const nom = p.nombres && p.nombres[elegido];
    info = '<b>' + (nom ? paxEsc(nom) + '</b> · ' + paxEsc(elegido) : paxEsc(elegido) + '</b>') + ' · ' + paxEsc(paxEstadoDe(humor)) + (car <= -10 ? ' · de los nerviosos' : car >= 10 ? ' · de los relajados' : '')
      + (ultimo[elegido] ? ' · «' + paxEsc(ultimo[elegido].texto) + '»' : ' · no ha dicho nada');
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

function paxHtml(p) {
  if (!p) return '<div class="hist-empty">Cargando…</div>';
  let h = paxHtmlDilema(p.dilema);
  if (p.resena) h += paxHtmlResena(p.resena);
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
  if (!p.sin_pasajeros && p.asientos) {
    h += '<div class="aero-sec"><div class="aero-sec-t">Cabina<em>' + paxEsc(p.cabina || 'A320') + ' · ' + paxZonas(p).reduce((a, z) => a + z.filas, 0) + ' filas</em></div>' + paxHtmlAsientos(p, paxAsiento) + '</div>';
  }
  const coms = (p.todos || []).slice().reverse();
  h += '<div class="aero-sec"><div class="aero-sec-t">Lo que dicen</div>';
  if (!coms.length) h += '<div class="pax-vacio">Todavía nada. Los pasajeros hablan cuando algo pasa.</div>';
  coms.forEach(c => {
    h += '<div class="pax-com ' + (c.tono === 'bien' ? 'pax-bien' : 'pax-mal') + '"' + (c.asiento ? ' data-asiento="' + paxEsc(c.asiento) + '"' : '') + '>'
      + (c.asiento ? '<span class="pax-quien">' + paxEsc(paxCorto(c.nombre) || c.asiento) + (c.nombre ? ' · ' + paxEsc(c.asiento) : '') + '</span>' : '')
      + '«' + paxEsc(c.texto) + '»</div>';
  });
  h += '</div><div class="aero-sec"><div class="aero-sec-t">Ajustes</div>';
  h += '<div class="dsp-tiempo pax-modos"><span>Exigencia</span><div class="seg">';
  PAX_MODOS.forEach(([v, txt]) => {
    const auto = v === 'auto' && p.modo === 'auto' ? ' (' + (PAX_MODOS.find(m => m[0] === p.modo_efectivo) || [0, ''])[1] + ')' : '';
    h += '<button class="dsp-chip' + (p.modo === v ? ' on' : '') + '" data-pax-modo="' + v + '">' + txt + auto + '</button>';
  });
  h += '</div></div>';
  h += '<div class="cab-sw pax-pines"><div><b>Pines en el mapa</b><span>Marca dónde dijeron cada cosa los pasajeros y la tripulación. '
    + 'Tócalos para leerlos.</span></div>'
    + '<button class="cab-toggle' + (aeroPines ? ' on' : '') + '" data-pax-pines="1" title="Prender o apagar los pines"><i></i></button></div></div>';
  return h;
}

// ---- DOM ----
function paxPintar() {
  const body = document.getElementById('pax-body');
  if (body && aeroAbierto() && dspPestana === 'pasajeros') body.innerHTML = paxHtml(paxDatos);
  const punto = document.getElementById('pax-punto');
  if (punto && paxDatos) {
    punto.style.background = paxDatos.sin_pasajeros ? 'transparent' : paxColor(paxDatos.humor);
  }
}

function paxPedir() {
  const url = '/api/cabina?desde=999999999' + (paxUltimoCom == null ? '' : '&desde_com=' + paxUltimoCom);
  fetch(url).then(r => r.json()).then(d => {
    const p = d.pasajeros;
    if (!p) return;
    const previos = (paxDatos && paxDatos.todos) || [];
    if (paxUltimoCom == null) {
      p.todos = p.comentarios;                 // al cargar: la lista sí, los avisos no
    } else {
      if (p.ultimo_comentario < paxUltimoCom) { p.todos = p.comentarios; }   // reinició el server
      else p.todos = previos.concat(p.comentarios).slice(-20);
      p.comentarios.forEach(c => { aeroAviso(c.nombre ? paxCorto(c.nombre) + ' · ' + c.asiento : c.asiento ? 'Pasajero del ' + c.asiento : 'Pasajeros', '«' + c.texto + '»', 6000); aeroPin(c.tono === 'bien' ? 'bien' : 'mal', c.texto); });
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
    paxDatos = p;
    paxPintar();
  }).catch(() => {});
}

function paxModo(modo) {
  fetch('/api/cabina/modo', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ modo }) }).then(r => r.json()).then(d => {
    if (d.ok && paxDatos) { Object.assign(paxDatos, { modo: d.pasajeros.modo, modo_efectivo: d.pasajeros.modo_efectivo }); paxPintar(); }
  }).catch(() => {});
}

(function paxEnganchar() {
  const body = document.getElementById('pax-body');
  if (!body) return;
  document.addEventListener('aero-pestana', e => { if (e.detail === 'pasajeros') { paxPintar(); paxPedir(); } });
  body.addEventListener('click', e => {
    const m = e.target.closest && e.target.closest('[data-pax-modo]');
    if (m) paxModo(m.dataset.paxModo);
    const dil = e.target.closest && e.target.closest('[data-dilema]');
    if (dil) {
      dil.disabled = true;
      fetch('/api/cabina/dilema', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: +dil.dataset.dilema, opcion: dil.dataset.op }) })
        .then(r => r.json()).then(r => { if (!r.ok) aeroAviso('Pasajeros', r.motivo || 'No se pudo'); paxPedir(); })
        .catch(() => {});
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
  setInterval(paxPedir, 2500);
})();
