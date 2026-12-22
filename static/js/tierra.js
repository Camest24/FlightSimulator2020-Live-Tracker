// Por tierra: la puerta que te toca, por dónde ruedas y en qué frecuencia hablas (server/tierra.py, con lo
// que trae tu juego). La línea de rodaje sale sola en el mapa: al salir, de tu puerta a la pista del plan;
// al llegar, de la pista a tu puerta. Sin la base de Little Navmap aquí no aparece nada.
let tie = null;              // {k, modo, i, d, dicho, fin, pedido}
let tieOcupado = false;

// Qué toca ahora: rodar a la pista, ir llegando o rodar a la puerta
function tieContexto() {
  const est = typeof dspDatos !== 'undefined' && dspDatos && dspDatos.estado, v = est && est.viaje, s = lastState;
  if (!v || !v.tramos || !s || !s.connected || s.sin_posicion || !cur) return null;
  const cerca = (la, lo) => la != null && lo != null && haversineNM(cur.lat, cur.lng, la, lo) < 5;
  // Al detenerse, el vuelo se archiva y el tramo avanza aunque falte rodar: la puerta sigue siendo la de antes
  if (tie && tie.modo === 'llegada' && !tie.fin && s.on_ground && v.tramos[tie.i] && cerca(v.tramos[tie.i].destino_lat, v.tramos[tie.i].destino_lon)) return { modo: 'llegada', i: tie.i };
  const i = est.tramo || 0, t = v.tramos[i];
  if (!t) return null;
  if (!s.on_ground) return { modo: 'llegada', i: i };
  if (cerca(t.destino_lat, t.destino_lon)) return { modo: 'llegada', i: i };
  return cerca(t.origen_lat, t.origen_lon) ? { modo: 'salida', i: i } : null;
}
function tiePista(c) {
  const t = dspDatos.estado.viaje.tramos[c.i], p = t.plan;
  return (p && p.par === t.origen + '-' + t.destino && p['pista_' + c.modo]) || '';
}
function tiePedir(c, k) {
  if (tieOcupado) return Promise.resolve(false);
  tieOcupado = true;
  const antes = tie && tie.k === k ? tie : null;
  return fetch('/api/tierra?modo=' + c.modo + '&tramo=' + c.i).then(r => (r.ok ? r.json() : null)).catch(() => null).then(d => {
    tieOcupado = false;
    // Sin respuesta se vuelve a intentar en un rato; con «no hay datos» no se insiste
    tie = Object.assign({ dicho: false, fin: false }, antes, { k: k, modo: c.modo, i: c.i, d: d && d.ok ? d : antes && antes.d, pedido: Date.now() });
    tiePintar();
    return !!(d && d.ok);
  });
}
// Metros del avión a la línea de rodaje, y desde qué punto falta
function tieLejos(ps) {
  let min = Infinity, en = 0;
  const kx = 111320 * Math.cos(cur.lat * Math.PI / 180), xy = p => [(p[1] - cur.lng) * kx, (p[0] - cur.lat) * 110570];
  for (let i = 0; i < ps.length - 1; i++) {
    const a = xy(ps[i]), b = xy(ps[i + 1]), dx = b[0] - a[0], dy = b[1] - a[1], l = dx * dx + dy * dy;
    const t = l ? Math.max(0, Math.min(1, -(a[0] * dx + a[1] * dy) / l)) : 0, m = Math.hypot(a[0] + t * dx, a[1] + t * dy);
    if (m < min) { min = m; en = i; }
  }
  return { m: min, en: en };
}
// Cada 3 s y casi siempre sin pedir nada: solo al cambiar de momento, de pista, o si te sales de la línea
function tieVigilar() {
  const c = tieContexto(), s = lastState;
  if (!c) { if (tie) { tie = null; tiePintar(); } return Promise.resolve(false); }
  const k = [c.modo, c.i, dspDatos.estado.viaje.tramos[c.i].vuelo, tiePista(c), s.on_ground ? 'suelo' : 'aire'].join('|');
  if (!tie || tie.k !== k) { if (tie && tie.modo !== c.modo) tie = null; return tiePedir(c, k); }
  const d = tie.d, ps = d && d.puntos;
  if (!d) return Date.now() - tie.pedido > 60000 ? tiePedir(c, k) : Promise.resolve(false);
  if (!s.on_ground || tie.fin) return Promise.resolve(false);
  const gs = s.gs || 0;
  // A la puerta: ya no hay nada que mostrar
  if (c.modo === 'llegada' && d.sitio && gs < 1 && haversineNM(cur.lat, cur.lng, d.sitio[0], d.sitio[1]) * 1852 < 45) { tie.fin = true; tiePintar(); return Promise.resolve(true); }
  if (!ps) return Date.now() - tie.pedido > 20000 && gs > 2 && gs < 45 ? tiePedir(c, k) : Promise.resolve(false);
  if (gs > 2 && gs < 45 && tieLejos(ps).m > 90 && Date.now() - tie.pedido > 12000) return tiePedir(c, k);
  if (!tie.dicho && gs > 2 && gs < 45) {
    tie.dicho = true;
    const torre = c.modo === 'salida' && (d.radio || []).find(r => r.que === 'Torre'), txt = d.dice + (torre ? ' Torre en ' + torre.frec[0] + '.' : '');
    aeroAviso(c.modo === 'salida' ? 'Rodaje' : d.puesto || 'Rodaje', txt, 10000); copDecir(txt);
  }
  tieDibujar();
  return Promise.resolve(false);
}
function tieDibujar() {
  if (typeof map === 'undefined' || !map || !map.getSource) return;
  const s = lastState, d = tie && tie.d, ps = d && d.puntos, ver = ps && !tie.fin && s && s.on_ground && cur && (s.gs || 0) < 45;
  try {
    if (!map.getSource('rodaje')) {
      if (!ver) return;
      map.addSource('rodaje', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
      const forma = { 'line-cap': 'round', 'line-join': 'round' };
      map.addLayer({ id: 'rodaje-sombra', type: 'line', source: 'rodaje', layout: forma, paint: { 'line-color': '#052e2b', 'line-opacity': .5, 'line-width': 10, 'line-blur': 4 } });
      map.addLayer({ id: 'rodaje', type: 'line', source: 'rodaje', layout: forma, paint: { 'line-color': '#86efac', 'line-width': 4, 'line-opacity': .95 } });
    }
    const en = ver ? tieLejos(ps).en : 0;
    map.getSource('rodaje').setData({ type: 'FeatureCollection', features: ver ? [{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: [[cur.lng, cur.lat]].concat(ps.slice(en + 1).map(p => [p[1], p[0]])) } }] : [] });
  } catch (e) { /* el mapa todavía está cargando: se dibuja en la próxima vuelta */ }
}
function tieHtmlDentro(modo) {
  const d = tie && tie.modo === modo && tie.d;
  if (!d) return '';
  const km = d.metros ? (d.metros / 1000).toLocaleString('es', { maximumFractionDigits: 1 }) + ' km' : '';
  const txt = tie.fin ? 'Llegaste.' : d.dice || (modo === 'salida' ? 'Firma el plan con la pista y te digo por dónde rodar.' : 'Al aterrizar te digo por dónde rodar.');
  return '<div class="aero-sec-t">' + dspEsc(modo === 'salida' ? d.puesto || 'En ' + d.nombre : 'Llegas a ' + (d.puesto || d.nombre)) + '<em>' + dspEsc(d.puesto && modo === 'salida' ? d.nombre : km) + '</em></div>'
    + '<p class="tie-dice">' + dspEsc(txt) + '</p>'
    + (d.radio && d.radio.length ? '<div class="tie-radio">' + d.radio.map(r => '<span><small>' + dspEsc(r.que) + '</small><b>' + dspEsc(r.frec.slice(0, 2).join(' · ')) + '</b></span>').join('') + '</div>' : '')
    + (d.frustrada && lastState && !lastState.on_ground ? '<p class="plan-nota"><b>Si te vas al aire:</b> ' + dspEsc(d.frustrada) + '</p>' : '');
}
// Vacío también se deja el hueco: los datos llegan después de pintar la pantalla
function tieHtml(modo) { const h = tieHtmlDentro(modo); return '<div class="aero-sec tie-caja' + (h ? '' : ' hidden') + '" data-tie="' + modo + '">' + h + '</div>'; }
function tiePintar() {
  document.querySelectorAll('.tie-caja').forEach(el => {
    const h = tieHtmlDentro(el.dataset.tie);
    if (el.dataset.h === h) return;
    el.dataset.h = h; el.innerHTML = h; el.classList.toggle('hidden', !h);
  });
  tieDibujar();
}
setInterval(tieVigilar, 3000);
