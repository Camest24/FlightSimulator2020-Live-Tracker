// ---- Pasajeros: humor, puntaje y reseña (Etapa E del plan de cabina) ----
// El servidor (server/pasajeros.py, vía server/cabina.py) lleva el humor y el puntaje;
// acá se muestran: puntito de color en el botón de la barra, panel #pax-modal y los
// comentarios como aviso corto (showToast). Pide /api/cabina cada 2,5 s con desde= muy
// alto para no traer los anuncios (esos los pide cabina.js).
//
// Va último (usa showToast de flightplan.js y calificarAterrizaje de tools-ui.js).
// paxHtml/paxColor/paxEstrellas son puras para las pruebas (tests_js/pasajeros.test.js).

let paxDatos = null;           // último resumen de pasajeros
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
  return h;
}

// ---- DOM ----
function paxPintar() {
  const body = document.getElementById('pax-body');
  const modal = document.getElementById('pax-modal');
  if (body && modal && !modal.classList.contains('hidden')) body.innerHTML = paxHtml(paxDatos);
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
      p.comentarios.forEach(c => showToast('💬 «' + c.texto + '»'));
    }
    paxUltimoCom = p.ultimo_comentario;
    if (p.resena) {
      const clave = p.resena.puntaje + '/' + p.resena.humor + '/' + p.resena.estrellas;
      if (paxResenaVista !== null && paxResenaVista !== clave) {
        showToast('Reseña del vuelo: ' + paxEstrellas(p.resena.estrellas) + ' · ' + p.resena.nota);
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
  const b = document.getElementById('btn-pasajeros');
  const modal = document.getElementById('pax-modal');
  if (!b || !modal) return;
  const cerrar = () => modal.classList.add('hidden');
  b.onclick = () => { modal.classList.remove('hidden'); paxPintar(); paxPedir(); };
  document.getElementById('pax-close').onclick = cerrar;
  modal.addEventListener('click', e => {
    if (e.target.id === 'pax-modal') { cerrar(); return; }
    const m = e.target.closest && e.target.closest('[data-pax-modo]');
    if (m) paxModo(m.dataset.paxModo);
  });
  paxPedir();
  setInterval(paxPedir, 2500);
})();
