// Por tierra: la puerta que te toca, por dónde ruedas y en qué frecuencia hablas (server/tierra.py, con lo
// que trae tu juego). La línea de rodaje sale sola en el mapa: al salir, de tu puerta a la pista del plan;
// al llegar, de la pista a tu puerta. Sin la base de Little Navmap aquí no aparece nada.
let tie = null;              // {k, modo, i, d, dicho, fin, pedido}
let tieOcupado = false;
let tieEsperaId = null;      // la espera dibujada en el mapa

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
// ---- Altura mínima del sector (MSA) ----
const tieRumbo = (a, b, c, d) => (bearingTo(a, b, c, d) + 360) % 360;
// La del sector donde está ese punto (igual que tierra.minima en el servidor), o null fuera de los círculos
const tieMinima = (s, lat, lon, pista) => { const x = tieSector(s, lat, lon, pista); return x && x.ft; };
function tieSector(s, lat, lon, pista) {
  const todos = (s && s.msa) || [], dePista = c => /^\d\d[LCR]?$/.test(c.de);
  let cs = todos.filter(c => pista && c.de === pista);
  if (!cs.length) cs = todos.filter(c => !dePista(c));
  if (!cs.length) cs = todos;
  return cs.reduce((max, c) => {
    const nm = haversineNM(c.lat, c.lon, lat, lon);
    if (nm > c.nm) return max;
    const b = tieRumbo(c.lat, c.lon, lat, lon), s0 = c.sectores.filter(q => q.de <= b).pop() || c.sectores[c.sectores.length - 1];
    // Cerca del centro la carta deja bajar más: anillos [hasta tantas millas, altura]
    const an = (s0.anillos || []).find(q => nm <= q[0]), x = an ? { de: s0.de, ft: an[1] } : s0;
    return !max || x.ft > max.ft ? x : max;
  }, null);
}
// Bajar de esa altura es normal en la final o siguiendo el plan: solo se avisa cuando no hay con qué explicarlo
function tieBajoConRazon(d, t, s) {
  const seg = d.seguridad, alt = s.alt, xy = (la, lo) => [(lo - cur.lng) * 60 * Math.cos(cur.lat * Math.PI / 180), (la - cur.lat) * 60];
  if ((s.vs || 0) > 300) return true;                                    // ya vas subiendo
  if (seg.finales.some(f => {
    const nm = haversineNM(cur.lat, cur.lng, f[0], f[1]);
    if (nm < 5) return true;                                             // en el circuito, viendo la pista
    const x = Math.abs(((tieRumbo(cur.lat, cur.lng, f[0], f[1]) - f[2] + 540) % 360) - 180);
    return nm < 15 && x < 10 && alt >= seg.elev + nm * 250 - 300;
  })) return true;
  const p = t.plan && t.plan.par === t.origen + '-' + t.destino && t.plan.puntos;
  for (let i = 1; p && i < p.length; i++) {
    const a = xy(p[i - 1].lat, p[i - 1].lon), b = xy(p[i].lat, p[i].lon), dx = b[0] - a[0], dy = b[1] - a[1], l = dx * dx + dy * dy;
    const k = l ? Math.max(0, Math.min(1, -(a[0] * dx + a[1] * dy) / l)) : 0;
    if (Math.hypot(a[0] + k * dx, a[1] + k * dy) < 3 && alt >= p[i - 1].ft + (p[i].ft - p[i - 1].ft) * k - 500) return true;
  }
  return false;
}
// Se mira la altura que vas a tener en 2 segundos de reloj: a x4, bajando a 1.800, son 240 pies más. Con la de
// ahora, el aviso salía hasta 800 pies por debajo de la mínima (2026-12-24)
function tieVigilarMinima(c, s) {
  const d = tie.d, t = dspDatos.estado.viaje.tramos[c.i], ft = d.seguridad && tieMinima(d.seguridad, cur.lat, cur.lng, tiePista(c));
  const pronto = s.alt == null ? null : s.alt + Math.min(0, s.vs || 0) / 60 * ritmoSim() * 2;
  if (!ft || pronto == null || pronto >= ft - 200 || tieBajoConRazon(d, t, s)) { tie.bajo = 0; return; }
  tie.bajo = (tie.bajo || 0) + 1;
  // Dos lecturas seguidas (al nivelarte justo en la mínima, la segunda ya no baja), y como mucho un aviso cada
  // tres minutos de vuelo, sin pasar de uno cada 45 segundos tuyos
  if (tie.bajo < 2 || Date.now() - (tie.avisoMin || 0) < Math.max(45000, 180000 / ritmoSim())) return;
  tie.avisoMin = Date.now();
  const txt = 'Vas bajo: aquí la altura mínima es de ' + planN(ft) + ' pies. Sube, o confirma que ves el terreno.';
  aeroAviso('Altura mínima', txt, 12000); copDecir(txt);
}
const tieAnio = s => (s && s.anio ? 'de ' + s.anio : 'sin fecha');
// ---- Esperas ----
const tieEsperas = () => (tie && tie.d && tie.d.seguridad && tie.d.seguridad.esperas) || [];
const tieEspera = () => tieEsperas().find(e => e.id === tieEsperaId) || null;
const tieMover = (la, lo, rumbo, nm) => [la + nm * Math.cos(rumbo * Math.PI / 180) / 60, lo + nm * Math.sin(rumbo * Math.PI / 180) / 60 / Math.cos(la * Math.PI / 180)];
// El hipódromo a su medida real: dos medias vueltas con 25° de banqueo y dos tramos rectos
function tieHipodromo(e) {
  const kt = (e.kt || 210) * (1 + (e.ft || 8000) / 1000 * .017), r = kt * kt / (11.26 * Math.tan(25 * Math.PI / 180)) / 6076, largo = e.nm || kt * (e.min || 1) / 60;
  const lado = e.giro === 'L' ? -1 : 1, fuera = e.cierto + 180, arco = (la, lo, de) => { const o = [], c = tieMover(la, lo, de + 90 * lado, r); for (let i = 0; i <= 12; i++) o.push(tieMover(c[0], c[1], de - 90 * lado + 15 * i * lado, r)); return o; };
  const a = arco(e.lat, e.lon, e.cierto), f = tieMover(a[12][0], a[12][1], fuera, largo);
  return a.concat(arco(f[0], f[1], fuera), [[e.lat, e.lon]]);
}
function tieEntrada(e) {
  if (!cur || !lastState || lastState.on_ground || haversineNM(cur.lat, cur.lng, e.lat, e.lon) < .5) return '';
  const x = ((e.cierto + 180 - tieRumbo(cur.lat, cur.lng, e.lat, e.lon) + 540) % 360) - 180, d = e.giro === 'L' ? -x : x;
  return d >= 0 && d <= 70 ? 'Entras en gota' : d >= -110 && d < 0 ? 'Entras en paralelo' : 'Entras directo';
}
function tieTxtEspera(e) {
  const largo = e.nm ? String(e.nm).replace('.', ',') + ' millas' : (e.min === 1 ? '1 minuto' : String(e.min).replace('.', ',') + ' minutos');
  return ['Rumbo ' + String(e.rumbo).padStart(3, '0'), 'virajes a la ' + (e.giro === 'L' ? 'izquierda' : 'derecha'), 'tramos de ' + largo, e.ft ? 'a ' + planN(e.ft) + ' ft o más' : '', e.kt ? 'máximo ' + e.kt + ' kt' : '', tieEntrada(e).toLowerCase()].filter(Boolean).join(' · ');
}
function tieVerEspera(id) {
  tieEsperaId = tieEsperaId === id ? null : id;
  tiePintar();
  const e = tieEspera();
  if (e && typeof map !== 'undefined' && map && map.fitBounds) {
    const ps = tieHipodromo(e).concat(cur && haversineNM(cur.lat, cur.lng, e.lat, e.lon) < 80 ? [[cur.lat, cur.lng]] : []), la = ps.map(p => p[0]), lo = ps.map(p => p[1]);
    unfollow(); map.fitBounds([[Math.min(...lo), Math.min(...la)], [Math.max(...lo), Math.max(...la)]], { padding: 140, maxZoom: 11, duration: 900 });
  }
}
function tieDibujarEspera() {
  if (typeof map === 'undefined' || !map || !map.getSource) return;
  const e = tieEspera();
  try {
    if (!map.getSource('espera')) {
      if (!e) return;
      map.addSource('espera', { type: 'geojson', data: { type: 'FeatureCollection', features: [] } });
      map.addLayer({ id: 'espera-sombra', type: 'line', source: 'espera', filter: ['==', '$type', 'LineString'], paint: { 'line-color': '#1e1b4b', 'line-opacity': .55, 'line-width': 9, 'line-blur': 4 } });
      map.addLayer({ id: 'espera', type: 'line', source: 'espera', filter: ['==', '$type', 'LineString'], layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#c4b5fd', 'line-width': 3 } });
      map.addLayer({ id: 'espera-pt', type: 'circle', source: 'espera', filter: ['==', '$type', 'Point'], paint: { 'circle-radius': 6, 'circle-color': '#c4b5fd', 'circle-stroke-color': '#fff', 'circle-stroke-width': 2 } });
      map.addLayer({ id: 'espera-txt', type: 'symbol', source: 'espera', filter: ['==', '$type', 'Point'], layout: { 'text-field': ['get', 'n'], 'text-size': 13, 'text-offset': [0, 1.2], 'text-anchor': 'top', 'text-allow-overlap': true }, paint: { 'text-color': '#ede9fe', 'text-halo-color': '#1e1b4b', 'text-halo-width': 1.5 } });
    }
    ponerDatos(map.getSource('espera'), { type: 'FeatureCollection', features: !e ? [] : [
      { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: tieHipodromo(e).map(p => [p[1], p[0]]) } },
      { type: 'Feature', properties: { n: e.id }, geometry: { type: 'Point', coordinates: [e.lon, e.lat] } }] });
  } catch (x) { /* el mapa todavía está cargando: se dibuja en la próxima vuelta */ }
}
function tieHtmlSeguridad(d) {
  const s = d.seguridad, t = lastState;
  if (!s || !t || t.on_ground || !cur || (!s.msa.length && !s.esperas.length)) return '';
  const x = tieSector(s, cur.lat, cur.lng, tiePista({ modo: tie.modo, i: tie.i })), ft = x && x.ft, todas = [].concat(...s.msa.map(c => c.sectores.map(x => x.ft))), a = Math.min(...todas), b = Math.max(...todas), e = tieEspera();
  return (todas.length ? '<div class="tie-min"><span>' + (ft ? 'Altura mínima donde vas' : 'Altura mínima al llegar') + '<small>' + dspEsc((s.msa_dato || 'Dato ' + tieAnio(s)) + (x && x.cerro ? ' · cerro más alto de este lado: ' + planN(x.cerro) + ' ft' : '')) + '</small></span><b>' + (ft ? planN(ft) : a === b ? planN(a) : planN(a) + ' a ' + planN(b)) + ' ft</b></div>' : '')
    + (s.esperas.length ? '<div class="tie-esperas"><small>Si te toca esperar</small><div>' + s.esperas.map(x => '<button type="button" class="' + (x === e ? 'on' : '') + '" data-tie-espera="' + dspEsc(x.id) + '" aria-pressed="' + (x === e) + '">' + dspEsc(x.id) + '</button>').join('') + '</div>'
      + (e ? '<p>' + dspEsc(tieTxtEspera(e)) + (e.vieja ? ' · dato ' + tieAnio(s) : '') + '</p>' : '') + '</div>' : '');
}
// Cada 3 s y casi siempre sin pedir nada: solo al cambiar de momento, de pista, o si te sales de la línea
function tieVigilar() {
  const c = tieContexto(), s = lastState;
  if (!c) { tieEsperaId = null; if (tie) { tie = null; tiePintar(); } return Promise.resolve(false); }
  const k = [c.modo, c.i, dspDatos.estado.viaje.tramos[c.i].vuelo, tiePista(c), s.on_ground ? 'suelo' : 'aire'].join('|');
  if (!tie || tie.k !== k) { if (tie && tie.modo !== c.modo) tie = null; return tiePedir(c, k); }
  const d = tie.d, ps = d && d.puntos;
  if (!d) return Date.now() - tie.pedido > 60000 ? tiePedir(c, k) : Promise.resolve(false);
  if (!s.on_ground && d.seguridad && d.seguridad.calculando && Date.now() - tie.pedido > 8000) return tiePedir(c, k);   // el relieve se calcula aparte
  if (!s.on_ground) { tiePintar(); return Promise.resolve(false); }      // la altura mínima va aparte: tieVigilarAltura
  if (tieEsperaId) { tieEsperaId = null; tiePintar(); }                  // ya aterrizaste
  if (tie.fin) return Promise.resolve(false);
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
    ponerDatos(map.getSource('rodaje'), { type: 'FeatureCollection', features: ver ? [{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: [[cur.lng, cur.lat]].concat(ps.slice(en + 1).map(p => [p[1], p[0]])) } }] : [] });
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
    + (d.frustrada && lastState && !lastState.on_ground ? '<p class="plan-nota"><b>Si te vas al aire:</b> ' + dspEsc(d.frustrada) + '</p>' : '')
    + (modo === 'llegada' ? tieHtmlSeguridad(d) : '');
}
// Vacío también se deja el hueco: los datos llegan después de pintar la pantalla
function tieHtml(modo) { const h = tieHtmlDentro(modo); return '<div class="aero-sec tie-caja' + (h ? '' : ' hidden') + '" data-tie="' + modo + '">' + h + '</div>'; }
function tiePintar() {
  document.querySelectorAll('.tie-caja').forEach(el => {
    const h = tieHtmlDentro(el.dataset.tie);
    if (el.dataset.h === h) return;
    el.dataset.h = h; el.innerHTML = h; el.classList.toggle('hidden', !h);
  });
  tieDibujar(); tieDibujarEspera();
}
document.addEventListener('click', e => { const b = e.target.closest && e.target.closest('[data-tie-espera]'); if (b) tieVerEspera(b.dataset.tieEspera); });
setInterval(tieVigilar, 3000);
// La altura mínima no puede esperar la vuelta de 3 s: a x4 son 12 segundos de vuelo
function tieVigilarAltura() {
  const s = lastState, c = tie && tie.d && s && !s.on_ground ? tieContexto() : null;
  if (c && c.modo === 'llegada' && tie.modo === 'llegada' && tie.i === c.i) tieVigilarMinima(c, s);
}
setInterval(tieVigilarAltura, 1000);
