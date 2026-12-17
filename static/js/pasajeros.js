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
let paxResenaVista = null;     // puntaje+humor de la reseña ya avisada

const PAX_MODOS = [['auto', 'Auto'], ['chill', 'Chill'], ['estandar', 'Estándar'], ['exigente', 'Exigente']];

function paxColor(h) {
  return h >= 70 ? '#4ade80' : h >= 55 ? '#a3e635' : h >= 40 ? '#fbbf24' : h >= 20 ? '#fb923c' : '#ef4444';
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

function paxHtml(p) {
  if (!p) return '<div class="hist-empty">Cargando…</div>';
  let h = '';
  if (p.resena) h += paxHtmlResena(p.resena);
  if (p.sin_pasajeros) {
    h += '<div class="hist-empty">Vuelo de carga: no hay pasajeros a bordo.</div>';
  } else {
    h += '<div class="pax-humor"><div class="pax-fila"><span>Pasajeros</span><b style="color:' + paxColor(p.humor) + '">'
      + paxEsc(p.estado) + (p.nervios ? ' · nerviosos' : '') + '</b></div>'
      + '<i><em style="width:' + Math.max(3, p.humor) + '%;background:' + paxColor(p.humor) + '"></em></i></div>';
  }
  h += '<div class="pax-fila pax-puntaje"><span>Puntaje del vuelo</span><b>' + p.puntaje + ' · ' + paxEsc(p.nota) + '</b></div>';
  h += '<div class="dsp-tiempo pax-modos"><span>Exigencia</span>';
  PAX_MODOS.forEach(([v, txt]) => {
    const auto = v === 'auto' && p.modo === 'auto' ? ' (' + (PAX_MODOS.find(m => m[0] === p.modo_efectivo) || [0, ''])[1] + ')' : '';
    h += '<button class="dsp-chip' + (p.modo === v ? ' on' : '') + '" data-pax-modo="' + v + '">' + txt + auto + '</button>';
  });
  h += '</div>';
  const coms = (p.todos || []).slice().reverse();
  h += '<div class="hn-titulo">Lo que dicen</div>';
  if (!coms.length) h += '<div class="pax-vacio">Todavía nada. Los pasajeros hablan cuando algo pasa.</div>';
  coms.forEach(c => {
    h += '<div class="pax-com ' + (c.tono === 'bien' ? 'pax-bien' : 'pax-mal') + '">«' + paxEsc(c.texto) + '»</div>';
  });
  h += '<div class="cab-sw pax-pines"><div><b>Pines en el mapa</b><span>Marca dónde dijeron cada cosa los pasajeros y la tripulación. '
    + 'Tócalos para leerlos.</span></div>'
    + '<button class="cab-toggle' + (aeroPines ? ' on' : '') + '" data-pax-pines="1" title="Prender o apagar los pines"><i></i></button></div>';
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
      p.comentarios.forEach(c => { aeroAviso('Pasajeros', '«' + c.texto + '»', 6000); aeroPin(c.tono === 'bien' ? 'bien' : 'mal', c.texto); });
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
