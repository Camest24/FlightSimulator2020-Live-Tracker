// La vista del suelo dentro de la app (2027-01-01, el usuario: «tengo que constantemente meterme y salirme para ver mi
// ruta»). Antes «Poner cámara aquí» abría otra página con un mapa propio; ahora va en el mismo marco y con la misma
// raya que la cabina (ventanilla.js y partir.js): a un lado lo que se ve desde el suelo y al otro el mapa de siempre,
// con su ruta y sus botones. La página es static/vista/prueba-spotting.html?marco=1, y habla con esta por mensajes.
// En el mapa se pintan tu cámara y lo que está mirando. La dirección se saca acá, con el avión del mapa: así el cono
// va pegado a él y la otra página solo avisa cuando cambia el zoom o mueves la cámara con el dedo.
let suelo = null;             // {obs, abre, corre, sigue, yaw, pin, reloj, antes} mientras hay una cámara puesta
const SUELO_MS = 100, SUELO_FRANJAS = 14, SUELO_CAPAS = ['suelo-cono', 'suelo-orilla', 'suelo-punto'];

function sueloAbrir(lat, lng) {
  const obs = [+lat.toFixed(6), +lng.toFixed(6)];
  if (suelo && ven && ven.suelo) { sueloMover(obs); if (par.modo === 'mapa') parPoner({ modo: 'partida' }); return; }
  if (ven) venQuitar();                       // había una cabina: es un marco u otro, nunca las dos vistas prendidas
  venDespertar();
  cerrarDespacho();
  suelo = { obs, abre: 50, corre: 0, sigue: true, yaw: 0, pin: null, antes: '', reloj: setInterval(sueloPintar, SUELO_MS) };
  const modo = parVuelve;                     // la cabina se acuerda de cómo la abres tú: esto no se lo cambia
  venMarco('/static/vista/prueba-spotting.html?marco=1&v=En%20vivo&obs=' + obs.join(), 'Vista desde el suelo', { suelo: true, vuelve: modo });
  parPoner({ modo: 'partida' });
  sueloPin();
  sueloPintar();
}
function sueloMover(obs) {
  suelo.obs = obs;
  sueloDecir({ obs });
  if (suelo.pin) suelo.pin.setLngLat([obs[1], obs[0]]);
  sueloPintar();
}
function sueloDecir(mas) {
  if (ven && ven.suelo && ven.marco.contentWindow) ven.marco.contentWindow.postMessage(Object.assign({ para: 'suelo', modo: par.modo }, mas), location.origin);
}
function sueloSoltar() {
  if (!suelo) return;
  clearInterval(suelo.reloj);
  if (suelo.pin) suelo.pin.remove();
  suelo = null;
  sueloDatos([], []);
}

// ---- Lo que se pinta en el mapa ----
// Hasta dónde llega el cono, en metros: un poco más allá del avión, para que se vea que lo está mirando a él
function sueloLargo(m) { return Math.max(500, Math.min(30000, m * 1.18 + 150)); }
// El cono acostado en el mapa, en franjas que se apagan con la distancia y tres anchos encimados: así la orilla sale
// suave. Son pedazos del suelo y no un dibujo de la pantalla, y por eso con el mapa inclinado (3D) cae bien
function sueloCono(obs, yaw, abre, largo) {
  const medio = Math.max(1.4, Math.min(38, abre / 2)), caras = [], pto = (a, d) => dest(obs[0], obs[1], yaw + a, d);
  const pasos = medio > 12 ? 6 : 3;
  for (const [ancho, fuerza] of [[1, .2], [.72, .17], [.42, .15]]) {
    const m = medio * ancho, arco = (d, rev) => Array.from({ length: pasos + 1 }, (_, i) => pto((rev ? 1 - i / pasos * 2 : i / pasos * 2 - 1) * m, d));
    for (let i = 0; i < SUELO_FRANJAS; i++) {
      const a = Math.pow(i / SUELO_FRANJAS, 1.25) * largo, b = Math.pow((i + 1) / SUELO_FRANJAS, 1.25) * largo;
      const aro = arco(Math.max(1, a), false).concat(arco(b, true));
      aro.push(aro[0]);
      caras.push({ type: 'Feature', properties: { o: +(fuerza * Math.pow(1 - i / SUELO_FRANJAS, .8)).toFixed(3) }, geometry: { type: 'Polygon', coordinates: [aro] } });
    }
  }
  const raya = s => ({ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: [pto(s * medio, 1), pto(s * medio, largo)] } });
  return { caras, rayas: [raya(-1), raya(1)] };
}
function sueloDatos(caras, rayas, punto) {
  if (!map.getSource || !map.getSource('suelo-cono')) return;
  const geo = l => ({ type: 'FeatureCollection', features: l });
  map.getSource('suelo-cono').setData(geo(caras));
  map.getSource('suelo-orilla').setData(geo(rayas));
  map.getSource('suelo-punto').setData(geo(punto ? [{ type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: punto } }] : []));
}
function sueloCapas() {
  if (map.getSource('suelo-cono')) return true;
  if (!map.isStyleLoaded || !map.getLayer('flown')) return false;       // el mapa todavía está llegando: se prueba en el próximo paso
  const nada = { type: 'FeatureCollection', features: [] };
  map.addSource('suelo-cono', { type: 'geojson', data: nada });
  map.addSource('suelo-orilla', { type: 'geojson', data: nada, lineMetrics: true });
  map.addSource('suelo-punto', { type: 'geojson', data: nada });
  map.addLayer({ id: 'suelo-cono', type: 'fill', source: 'suelo-cono', paint: { 'fill-color': '#7dd3fc', 'fill-opacity': ['get', 'o'], 'fill-antialias': false } }, 'flown');
  map.addLayer({ id: 'suelo-orilla', type: 'line', source: 'suelo-orilla', layout: { 'line-cap': 'round' },
    paint: { 'line-width': 1.6, 'line-gradient': ['interpolate', ['linear'], ['line-progress'], 0, 'rgba(186,230,253,.95)', .55, 'rgba(125,211,252,.4)', 1, 'rgba(125,211,252,0)'] } }, 'flown');
  map.addLayer({ id: 'suelo-punto', type: 'circle', source: 'suelo-punto', paint: { 'circle-pitch-alignment': 'map', 'circle-radius': 15,
    'circle-color': 'rgba(12,17,26,.35)', 'circle-stroke-width': 2, 'circle-stroke-color': '#7dd3fc' } }, 'flown');
  return true;
}
// La cámara: en 2D es una ficha sobre el punto y en 3D se para en un palito. Se arrastra para cambiarla de sitio, y
// tocarla vuelve a abrir la vista si la habías guardado
function sueloPin() {
  const el = document.createElement('div');
  el.className = 'suelo-pin';
  el.title = 'Tu cámara en el suelo. Arrástrala para moverla';
  el.innerHTML = '<i></i><b><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 8h3l1.600-2.500h6.800L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.300"/></svg></b>';
  const pin = new mapboxgl.Marker({ element: el, anchor: 'center', draggable: true }).setLngLat([suelo.obs[1], suelo.obs[0]]).addTo(map);
  suelo.pin = pin;
  let movio = 0;
  pin.on('dragstart', () => { suelo.lleva = true; cancelLongPress(); });
  pin.on('drag', () => { cancelLongPress(); const g = pin.getLngLat(); suelo.obs = [g.lat, g.lng]; sueloPintar(); });
  pin.on('dragend', () => { movio = Date.now(); suelo.lleva = false; const g = pin.getLngLat(); sueloMover([+g.lat.toFixed(6), +g.lng.toFixed(6)]); });
  el.addEventListener('click', e => { e.stopPropagation(); if (Date.now() - movio > 300 && par.modo === 'mapa') parPoner({ modo: 'partida' }); });
}
function sueloPintar() {
  if (!suelo || (ven && par.modo === 'cabina')) return;       // con el suelo a pantalla completa el mapa no se ve
  if (suelo.pin) suelo.pin.getElement().classList.toggle('alto', map.getPitch() > 20);
  if (!cur || !sueloCapas()) return;
  const [la, lo] = suelo.obs, m = haversineNM(la, lo, cur.lat, cur.lng) * 1852;
  const yaw = suelo.sigue && m > 15 ? bearingTo(la, lo, cur.lat, cur.lng) + suelo.corre : suelo.yaw, largo = sueloLargo(m);
  // Cada cambio hace dibujar el mapa entero: menos de medio grado o de un 2 % de largo no se nota
  const firma = [la, lo, Math.round(yaw * 2), Math.round(Math.log(largo) * 50), Math.round(suelo.abre)].join();
  if (firma === suelo.antes) return;
  suelo.antes = firma;
  const c = sueloCono(suelo.obs, yaw, suelo.abre, largo);
  sueloDatos(c.caras, c.rayas, [lo, la]);
}
window.addEventListener('message', e => {
  const d = e.data;
  if (!suelo || !ven || !ven.suelo || e.origin !== location.origin || !d || d.de !== 'suelo') return;
  if (d.que === 'cerrar') venCerrar();
  else if (d.que === 'partir') parDesdeCabina();
  else if (d.que === 'listo') sueloDecir({ obs: suelo.obs });
  else if (d.que === 'mira') {
    Object.assign(suelo, { abre: d.abre, corre: d.corre, sigue: d.sigue, yaw: d.yaw });
    // Los botones de «Dónde te paras» de la otra página también mueven la cámara
    if (!suelo.lleva && d.obs && Math.hypot(d.obs[0] - suelo.obs[0], d.obs[1] - suelo.obs[1]) > 1e-6) { suelo.obs = d.obs; if (suelo.pin) suelo.pin.setLngLat([d.obs[1], d.obs[0]]); }
    sueloPintar();
  }
});
