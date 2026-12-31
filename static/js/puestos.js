// Pantalla Cabina del modo aerolínea (2026-12-30, la pidió el usuario: entrar al avión era un toque largo escondido, el
// dibujo quedaba cortado al fondo de «En vuelo» y al tocar a alguien ya no se veía cuántos iban). El avión a un lado; al
// otro, siempre a la vista: el total, el pasajero escogido con su botón para entrar, y la lista de todos con filtros.
// Siempre hay alguien escogido (el último que usaste): así no hay nada que «deseleccionar».
// El dibujo y sus gestos (paxSvgCabina, paxVisor*) están en pasajeros.js; abrir la vista, en ventanilla.js.
let pstFiltro = 'todos';
let pstDedo = false;          // dedo sobre la lista o los botones: rehacerla en ese instante se comería el toque
const PST_FILTROS = [['todos', 'Todos'], ['ventana', 'Ventana'], ['ala', 'Sobre el ala'], ['pasillo', 'Pasillo'], ['ejecutiva', 'Ejecutiva'],
  ['molestos', 'Molestos'], ['hablaron', 'Han hablado'], ['conocidos', 'Ya volaron contigo']];

function pstOrden(a, b) { return parseInt(a, 10) - parseInt(b, 10) || (a < b ? -1 : 1); }
// Dónde queda cada silla: {ventana, pasillo, clase, fila}
function pstPuestos(p) {
  const r = {}; let f = 0;
  paxZonas(p).forEach(z => {
    const l = String(z.letras), limpio = l.replace(/_/g, '');
    for (let i = 0; i < z.filas; i++) {
      if (!z.desde) f++;
      const fila = z.desde ? z.desde + i : f;
      l.split('').forEach((c, k) => {
        if (c === '_') return;
        r[fila + c] = { fila, clase: z.clase, ventana: c === limpio[0] || c === limpio[limpio.length - 1], pasillo: l[k - 1] === '_' || l[k + 1] === '_' };
      });
    }
  });
  return r;
}
function pstSeVe(p, id, filtro, puestos, ala) {
  const q = puestos[id] || {};
  if (filtro === 'ventana') return !!q.ventana;
  if (filtro === 'ala') return !!q.ventana && q.fila >= ala.desde_fila && q.fila <= ala.hasta_fila;
  if (filtro === 'pasillo') return !!q.pasillo;
  if (filtro === 'ejecutiva') return q.clase === 'j';
  if (filtro === 'molestos') return paxHumorDe(p, id) < 40;
  if (filtro === 'hablaron') return !!paxUltimoDe(p, id);
  if (filtro === 'conocidos') return !!(p.recurrentes && p.recurrentes[id]);
  return true;
}
// Los que pasan cada filtro; el que no deja a nadie no se ofrece
function pstListas(p) {
  const ids = Object.keys(p.asientos || {}).sort(pstOrden), puestos = pstPuestos(p), ala = (paxPlanoPara(p) || {}).alas || {}, r = {};
  PST_FILTROS.forEach(([k]) => { const l = ids.filter(id => pstSeVe(p, id, k, puestos, ala)); if (l.length || k === 'todos') r[k] = l; });
  return r;
}
function pstElegido(p) {
  if (!p || !p.asientos) return null;
  return [paxAsiento, par.silla].find(id => id && p.asientos[id] != null) || parSilla() || Object.keys(p.asientos).sort(pstOrden)[0] || null;
}

function pstHtmlTotal(p) {
  return '<b>' + Object.keys(p.asientos).length + '</b> de ' + paxTotalZonas(paxZonas(p)) + ' a bordo<em style="color:' + paxColor(p.humor) + '">' + paxEsc(p.estado || '') + '</em>';
}
function pstHtmlFicha(p, id) {
  if (!id) return '';
  const q = pstPuestos(p)[id] || {}, donde = q.ventana ? ', ventana' : q.pasillo ? ', pasillo' : '';
  return '<div class="pst-quien"><i style="background:' + paxColor(paxHumorDe(p, id)) + '"></i><div>' + paxHtmlPersona(p, id) + '</div></div>'
    + (venSePuede(id) ? '<button type="button" class="dsp-btn dsp-prim pst-entrar" data-ven="' + paxEsc(id) + '">Entrar al avión<small>en la ' + paxEsc(id) + donde + '</small></button>'
      : '<div class="dsp-nota">Este avión no tiene vista por dentro.</div>');
}
function pstHtmlFiltros(listas) {
  return PST_FILTROS.filter(([k]) => listas[k]).map(([k, t]) => '<button type="button" class="dsp-chip' + (k === pstFiltro ? ' on' : '') + '" data-pst-filtro="' + k + '">' + t + '<small>' + listas[k].length + '</small></button>').join('');
}
function pstHtmlFila(p, id, elegido) {
  const dijo = paxUltimoDe(p, id), nom = p.nombres && p.nombres[id], perf = p.perfiles && p.perfiles[id];
  const bajo = ((p.desembarque && p.desembarque.asientos_fuera) || []).includes(id);
  const sub = bajo ? 'Ya bajó' : dijo ? '«' + dijo.texto + '»' : p.edades && p.edades[id] < 13 ? 'Va con su familia' : perf ? PAX_PERFILES[perf] || perf : paxEstadoDe(paxHumorDe(p, id));
  return '<button type="button" class="pst-fila' + (id === elegido ? ' on' : '') + (bajo ? ' bajo' : '') + '" data-asiento="' + paxEsc(id) + '"><i style="background:' + paxColor(paxHumorDe(p, id)) + '"></i><b>' + paxEsc(id)
    + '</b><span>' + paxEsc(nom || 'Pasajero') + '<small>' + paxEsc(sub) + '</small></span></button>';
}

// ---- DOM ----
const PST_ARMAZON = '<div class="pst"><div class="pst-avion"></div><div class="pst-total"></div><div class="aero-sec pst-ficha"></div><div class="pst-filtros"></div><div class="pst-lista"></div><small class="ven-juego"></small></div>';
function pstPoner(el, html) { if (!el || el.__html === html) return false; el.innerHTML = el.__html = html; return true; }
function pstPintar() {
  const cont = document.getElementById('aero-p-cabina'), p = paxDatos;
  if (!cont || dspPestana !== 'cabina' || !aeroAbierto()) return;
  if (!p || p.sin_pasajeros || !p.asientos) {
    cont.__listo = false;
    pstPoner(cont, !p ? '<div class="hist-empty">Cargando…</div>' : p.sin_pasajeros ? '<div class="aero-sec">' + paxHtmlCarga(p) + '</div>' : '<div class="hist-empty">Todavía no hay nadie a bordo.</div>');
    return;
  }
  if (paxTocando || pstDedo) { paxPintarPendiente = true; return; }
  paxPintarPendiente = false;
  const nuevo = !cont.__listo;
  if (nuevo) { cont.innerHTML = PST_ARMAZON; cont.__html = null; cont.__listo = true; venInterior(cont, 6); }
  const en = c => cont.querySelector('.' + c), id = pstElegido(p), listas = pstListas(p);
  if (!listas[pstFiltro]) pstFiltro = 'todos';
  const avion = en('pst-avion');
  if (pstPoner(avion, paxHtmlAsientos(p, id))) { const v = avion.querySelector('.pax-visor'); if (v) { v.__listo = true; if (nuevo) pstCentrar(id, true); else paxVisorAplicar(true); } }
  pstPoner(en('pst-total'), pstHtmlTotal(p));
  pstPoner(en('pst-ficha'), pstHtmlFicha(p, id));
  pstPoner(en('pst-filtros'), pstHtmlFiltros(listas));
  pstPoner(en('pst-lista'), listas[pstFiltro].map(q => pstHtmlFila(p, q, id)).join(''));
  if (nuevo) pstSeguirLista();
}
// El avión se corre hasta la silla, con el fuselaje a lo ancho (las alas no hacen falta para tocar a alguien)
function pstCentrar(id, ya) {
  const el = paxVisorEl(), m = paxVisorMedidas(el), as = m && [...el.querySelectorAll('.pax-ocupado')], r = as && as.find(a => a.dataset.asiento === id);
  if (!r) return;
  const k = m.w / m.svg.viewBox.baseVal.width, n = (e, a) => +e.getAttribute(a), xs = as.filter(a => Math.abs(n(a, 'y') - n(r, 'y')) < 60 && (n(a, 'y') > 300 || n(a, 'x') < 105 === n(r, 'x') < 105)).map(a => n(a, 'x'));      // las filas de cerca: el piso de arriba del 747 va dibujado a un lado
  const z = Math.max(ya ? 1 : paxVista.z, Math.min(2.2, m.W / ((Math.max(...xs) - Math.min(...xs) + 70) * k)));
  // Si el fuselaje cabe, el avión queda derecho en la mitad; ya acercado, manda la silla
  const medio = (Math.min(...xs) + Math.max(...xs) + n(r, 'width')) / 2, cabe = (Math.max(...xs) - Math.min(...xs) + 40) * k * z <= m.W;
  const v = paxVisorLimitar({ z, x: m.W / 2 - (cabe ? medio : n(r, 'x') + n(r, 'width') / 2) * k * z, y: m.H / 2 - (n(r, 'y') + n(r, 'height') / 2) * k * z }, m);
  if (ya) { paxVista = v; paxVisorAplicar(true); } else paxVisorHacia(v);
}
function pstTodo() {
  const m = paxVisorMedidas(paxVisorEl());
  if (m) paxVisorHacia(paxVisorLimitar({ z: 0, x: 0, y: 0 }, m));
}
// Con el avión entero en pantalla una silla mide menos que un dedo: cuenta la más cercana al toque
function pstCerca(el, x, y) {
  let mejor = null, d = 30;
  el.querySelectorAll('.pax-ocupado').forEach(a => { const r = a.getBoundingClientRect(), q = Math.hypot(r.left + r.width / 2 - x, r.top + r.height / 2 - y); if (q < d) { d = q; mejor = a.dataset.asiento; } });
  return mejor;
}
function pstElegir(id, centrar) {
  if (!id) return;
  paxAsiento = id;
  pstPintar();
  if (centrar) pstCentrar(id); else pstSeguirLista();
}
// La lista acompaña a lo que tocas en el avión. Solo mueve la lista, nunca el panel entero
function pstSeguirLista() {
  const l = document.querySelector('#aero-p-cabina .pst-lista'), f = l && l.querySelector('.pst-fila.on');
  if (f && l.scrollHeight > l.clientHeight + 2) l.scrollTop += f.getBoundingClientRect().top - l.getBoundingClientRect().top - l.clientHeight / 2 + 24;
}
(function pstEnganchar() {
  const cont = document.getElementById('aero-p-cabina'), modal = document.getElementById('aero-modal');
  if (!cont || !modal) return;
  const tarjeta = modal.querySelector && modal.querySelector('.aero-card');
  document.addEventListener('aero-pestana', e => {
    if (tarjeta) tarjeta.classList.toggle('ancha', e.detail === 'cabina');
    if (e.detail !== 'cabina') return;
    cont.__listo = false;          // al entrar, el avión empieza en la silla escogida
    pstDedo = paxTocando = false;
    pstPintar(); paxPedir();
  });
  modal.addEventListener('click', e => { const b = e.target.closest && e.target.closest('[data-cabina]'); if (b) aeroPestana('cabina'); });
  const suelta = () => { if (!pstDedo) return; setTimeout(() => { pstDedo = false; if (paxPintarPendiente && !paxTocando) pstPintar(); }, 60); };
  cont.addEventListener('pointerdown', e => { if (e.target.closest && !e.target.closest('.pst-avion')) pstDedo = true; });
  window.addEventListener('pointerup', suelta);
  window.addEventListener('pointercancel', suelta);
  cont.addEventListener('click', e => {
    const t = e.target, en = s => t.closest && t.closest(s), f = en('[data-pst-filtro]'), fila = en('.pst-fila'), visor = en('.pax-visor');
    pstDedo = false;
    if (en('[data-pax-todo]')) pstTodo();
    else if (f) { pstFiltro = f.dataset.pstFiltro; pstPintar(); const l = cont.querySelector('.pst-lista'); if (l) l.scrollTop = 0; }
    else if (fila) pstElegir(fila.dataset.asiento, true);
    else if (visor) { paxTocando = false; pstElegir(pstCerca(visor, e.clientX, e.clientY)); }
  });
})();
