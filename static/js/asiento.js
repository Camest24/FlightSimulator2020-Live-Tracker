// Pantalla de pasajero (2026-12-23, la pidió el usuario): como la del respaldo del asiento. Esconde los
// controles y deja el mapa, que se mueve solo entre la ruta entera, la región y el avión de cerca, con lo
// que falta y por dónde vas. Usa el mapa de siempre: otro más pesaría demasiado en el iPad.
let asi = null;               // {reloj, vista, desde, quieto, seguia, lugar, lugarT, frase}
const ASI_VISTA_MS = 22000;   // cada cuánto cambia de vista
const ASI_LUGAR_MS = 30000;   // cada cuánto pregunta por dónde vas
const ASI_QUIETO_MS = 40000;  // si mueves el mapa con el dedo, te deja mirar

function asiTiempo(min) {
  if (min == null || !isFinite(min)) return null;
  const m = Math.max(0, Math.round(min));
  return m < 60 ? m + ' min' : Math.floor(m / 60) + ' h ' + String(m % 60).padStart(2, '0');
}
// Hacia qué ventana queda un punto, sentado mirando al frente
function asiLado(rumboAvion, rumboLugar) {
  const d = ((rumboLugar - rumboAvion + 540) % 360) - 180, a = Math.abs(d);
  return a < 25 ? 'al frente' : a > 155 ? 'ya atrás' : d > 0 ? 'por la derecha' : 'por la izquierda';
}
// Frases que se turnan arriba de los datos. Solo con lo que se sabe: sin dato no hay frase.
function asiFrases(s, lugar, nm, eta) {
  const out = [], km = nm > 0 ? Math.round(nm * 1.852) : null;
  if (lugar && s && !s.on_ground) {
    const lado = asiLado(s.heading || 0, bearingTo(s.lat, s.lon, lugar.lat, lugar.lon));
    out.push(lugar.nm < 6 ? 'Estamos pasando sobre ' + lugar.ciudad : 'Pasamos cerca de ' + lugar.ciudad + ', ' + lado + ', a ' + Math.round(lugar.nm * 1.852) + ' km');
  }
  if (km && s && !s.on_ground) out.push(eta != null && eta < 30 ? 'Ya casi llegamos: quedan ' + km + ' km' : 'Quedan ' + km.toLocaleString('es-CO') + ' km de viaje');
  if (s && !s.on_ground && s.temp_c != null && s.temp_c <= -10) out.push('Afuera hace ' + Math.round(-s.temp_c) + ' grados bajo cero');
  return out;
}
function asiHtml() {
  const s = lastState || {}, nm = routeTarget && lastNmLeft > 0 ? lastNmLeft : null, eta = nm ? etaMinutes(nm) : null;
  const txt = id => { const e = document.getElementById(id); return (e && typeof e.textContent === 'string' && e.textContent.trim()) || ''; };
  const total = nm ? (s.distance_nm || 0) + nm : 0, pct = total ? Math.max(0, Math.min(100, 100 * (s.distance_nm || 0) / total)) : 0;
  const llega = nm && s.gs > 60 && typeof copLlegada === 'function' ? copLlegada() : null;
  const dato = (k, v, u) => '<div><small>' + k + '</small><b>' + v + (u ? '<i>' + u + '</i>' : '') + '</b></div>';
  const fr = asiFrases(s, asi && asi.lugar, nm, eta), dice = fr.length ? fr[(asi ? asi.frase : 0) % fr.length] : '';
  let h = '';
  if (dice) h += '<p class="asi-dice">' + dspEsc(dice) + '</p>';
  if (nm) {
    h += '<div class="asi-ruta"><span>' + dspEsc(txt('pg-from-name') || 'Salida') + '</span><div class="asi-linea"><i style="width:' + pct.toFixed(1)
      + '%"></i><em style="left:' + pct.toFixed(1) + '%">✈\uFE0E</em></div><span>' + dspEsc(txt('pg-to-name') || routeTarget.icao) + '</span></div>';
  }
  h += '<div class="asi-datos">';
  if (nm && s.gs > 60 && asiTiempo(eta)) h += dato('Faltan', asiTiempo(eta));
  if (llega) h += dato(llega.lugar ? 'Llegamos · ' + dspEsc(llega.lugar) : 'Llegamos', dspEsc(llega.txt));
  if (s.alt != null) h += dato('Altura', Math.round(s.alt * 0.3048 / 10) * 10 >= 1000 ? (s.alt * 0.0003048).toFixed(1).replace('.', ',') : Math.round(s.alt * 0.3048), s.alt * 0.3048 >= 995 ? 'km' : 'm');
  if (s.gs != null) h += dato('Velocidad', Math.round(s.gs * 1.852), 'km/h');
  return h + '</div>';
}
function asiPintar() {
  const el = document.getElementById('asi-cuerpo');   // la ✕ queda fuera: rehacerla cada segundo se tragaba el toque
  if (el && asi) el.innerHTML = asiHtml();
}

// Las tres vistas se turnan. Sin ruta no hay «ruta entera»: solo región y cerca.
function asiVista(v) {
  if (!cur) return;
  const base = { duration: 5000, bearing: 0, essential: true };
  if (v === 0 && routeTarget) {
    const p = [[cur.lng, cur.lat], [routeTarget.lon, routeTarget.lat]], r = (lastState && lastState.route) || [];
    if (r.length) p.push([r[0][1], r[0][0]]);
    // Por el antimeridiano, el lado corto
    p.forEach(q => { while (q[0] - cur.lng > 180) q[0] -= 360; while (q[0] - cur.lng < -180) q[0] += 360; });
    const lo = p.map(q => q[0]), la = p.map(q => q[1]);
    map.fitBounds([[Math.min(...lo), Math.min(...la)], [Math.max(...lo), Math.max(...la)]],
      Object.assign({ padding: { top: 70, left: 90, right: 90, bottom: 250 }, maxZoom: 9, pitch: 0 }, base));
    return;
  }
  map.easeTo(Object.assign({ center: [cur.lng, cur.lat], zoom: v === 2 ? 9.5 : 6, pitch: v === 2 ? 45 : 0, offset: [0, -70] }, base));
}
function asiPedirLugar() {
  const s = lastState;
  if (!asi || !s || s.lat == null || s.on_ground) { if (asi) asi.lugar = null; return Promise.resolve(); }
  const mio = asi;
  mio.lugarT = Date.now();
  return fetch('/api/lugar?lat=' + s.lat.toFixed(3) + '&lon=' + s.lon.toFixed(3)).then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(d => { mio.lugar = d && d.ok ? d : null; });      // sin respuesta no se deja un lugar viejo
}
function asiPaso() {
  if (!asi) return;
  const t = Date.now();
  if (t - asi.lugarT > ASI_LUGAR_MS) asiPedirLugar();
  if (t >= asi.quieto && t - asi.desde > ASI_VISTA_MS) {
    asi.desde = t;
    asi.vista = (asi.vista + 1) % 3;
    if (asi.vista === 0 && !routeTarget) asi.vista = 1;
    asiVista(asi.vista);
  }
  if (++asi.pasos % 9 === 0) asi.frase += 1;
  asiPintar();
}
function asiAbrir() {
  if (asi) return;
  cerrarDespacho();
  asi = { vista: routeTarget ? 0 : 1, desde: Date.now(), quieto: 0, lugar: null, lugarT: 0, frase: 0, pasos: 0,
    seguia: followMode, recentra: autoRecentrar, zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing() };
  unfollow(); autoRecentrar = false;        // el mapa lo mueve esta pantalla, no el seguimiento
  document.body.classList.add('asiento-on');
  asiVista(asi.vista);
  asiPedirLugar().then(asiPintar);
  asiPintar();
  asi.reloj = setInterval(asiPaso, 1000);
}
// Deja el mapa como estaba: el mismo zoom y siguiendo al avión, si lo seguía
function asiCerrar() {
  if (!asi) return;
  const a = asi;
  asi = null;
  clearInterval(a.reloj);
  document.body.classList.remove('asiento-on');
  map.jumpTo({ zoom: a.zoom, pitch: a.pitch, bearing: a.bearing, center: cur ? [cur.lng, cur.lat] : map.getCenter() });
  autoRecentrar = a.recentra;
  if (a.seguia) follow();
}
function asiBoton() {
  return '<button type="button" class="dsp-btn dsp-sec asi-abrir" data-asi="abrir">Pantalla de pasajero</button>';
}

document.addEventListener('click', e => {
  const b = e.target && e.target.closest && e.target.closest('[data-asi]');
  if (b) (b.dataset.asi === 'abrir' ? asiAbrir : asiCerrar)();
});
map.on('dragstart', () => { if (asi) asi.quieto = Date.now() + ASI_QUIETO_MS; });
