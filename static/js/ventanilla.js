// Vista de pasajero dentro de la app (2026-12-23): «Entrar al avión», en la cabina del modo aerolínea (puestos.js),
// abre la ventanilla del pasajero escogido a pantalla completa (static/vista, en su propio marco:
// no comparte nada con estos scripts). Mientras está abierta el mapa se detiene, y al salir el marco se
// borra entero: cerrada no gasta nada. Los datos del vuelo los toma ella del servidor (/api/ventanilla);
// desde acá solo se le pasa lo que falta por la ruta del mapa.
let ven = null;               // {marco, reloj, pintar} mientras está abierta; cuánto se ve de cada cosa lo decide partir.js
const VEN_SIN_VISTA = ['avioneta', 'privado', 'carga', 'sin_pasajeros'];

function venSePuede(id) {
  if (repEstado) return !!id && !!repEstado.silla;      // la cabina es la grabada, no la de los pasajeros de ahora
  const p = paxDatos;
  if (!id || !p || p.sin_pasajeros || !p.asientos || p.asientos[id] == null) return false;
  const c = paxPlanoPara(p);
  return !(c && VEN_SIN_VISTA.includes(c.familia));
}
// Lo que falta según la ruta del mapa: más exacto que la línea recta del servidor
function venViaje() {
  if (!routeTarget || !(lastNmLeft > 0)) return null;
  const min = etaMinutes(lastNmLeft), ll = copLlegada(), n = document.getElementById('pg-to-name');
  const v = { ruta: routeWaypoints.map(w => [w.lat, w.lon]).concat([[routeTarget.lat, routeTarget.lon]]), nm: Math.round(lastNmLeft), destino: (n && typeof n.textContent === 'string' && n.textContent.trim()) || routeTarget.icao };
  if (min != null && isFinite(min)) v.min = Math.round(min);
  if (ll) { v.llega = ll.txt; v.llega_de = ll.lugar; }
  return v;
}
function venContar() {
  if (ven && ven.suelo) return sueloDecir();
  if (ven && ven.marco.contentWindow) ven.marco.contentWindow.postMessage({ para: 'ventanilla', viaje: venViaje(), modo: par.modo, quien: (paxDatos && paxDatos.nombres && paxDatos.nombres[ven.silla]) || '', hablan: !!(cabHablando || cabPaxHablando), anuncio: !!cabHablando && !copHablando }, location.origin);
}
// El navegador solo deja sonar lo que empieza con un toque, y el toque es este: el marco nace callado y antes había que
// tocar adentro otra vez. Se despierta aquí y la vista lo usa (window.venAudio)
function venDespertar() {
  if (window.venAudio) return;
  const A = window.AudioContext || window.webkitAudioContext;
  try { window.venAudio = A ? new A() : null; if (window.venAudio) window.venAudio.resume().catch(() => {}); } catch (e) { window.venAudio = null; }
}
// Tapado, el mapa se seguía dibujando entre 7 y 11 veces por segundo: lo despiertan la ruta volada, el plan y el
// círculo, y cada dibujo le cuesta a la tarjeta gráfica el doble que un cuadro de la vista (2026-12-24). Los datos le
// siguen llegando; lo que se detiene es pintarlos, y al salir se pinta una vez con lo último.
function venPintarMapa(si) {
  if (!ven || si === !ven.pintar) return;
  if (!si) { ven.pintar = map.triggerRepaint; map.triggerRepaint = () => {}; return; }
  map.triggerRepaint = ven.pintar;
  ven.pintar = null;
  map.triggerRepaint();
}
function venDormir() {
  try { if (window.venAudio) window.venAudio.close().catch(() => {}); } catch (e) { /* ya estaba cerrado */ }
  window.venAudio = null;
}
function venAbrir(id) {
  if (!venSePuede(id) || (ven && ven.silla === id && par.modo !== 'mapa')) return;
  if (ven && ven.suelo) venQuitar();
  venDespertar();
  cerrarDespacho();
  const src = '/static/vista/index.html?vivo&silla=' + encodeURIComponent(id) + (/[?&]perf\b/.test(location.search) ? '&perf' : '');
  par.silla = id;
  if (ven) {                  // ya había una abierta al lado del mapa: solo se cambia de silla
    if (ven.silla !== id) { ven.silla = id; ven.marco.src = src; }
    parPoner({ modo: parVuelve });
    return;
  }
  venMarco(src, 'Vista desde el asiento ' + id, { silla: id });
  parPoner({ modo: parVuelve });
}
// El marco es uno solo: la cabina o la vista del suelo (suelo.js)
function venMarco(src, titulo, mas) {
  const marco = document.createElement('iframe');
  marco.id = 'ven-marco';
  marco.title = titulo;
  marco.src = src;
  document.documentElement.appendChild(marco);
  ven = Object.assign({ marco, silla: null, reloj: setInterval(venContar, 1000), pintar: null }, mas);
}
function venQuitar() {
  const era = ven;
  clearInterval(ven.reloj);
  ven.marco.remove();
  venPintarMapa(true);
  ven = null;
  venDormir();
  if (era.suelo) { sueloSoltar(); parVuelve = era.vuelve; parGuardar(); }
  return era;
}
function venCerrar() {
  if (!ven) return;
  if (venQuitar().suelo) return parAplicar();
  const sola = par.modo === 'cabina';
  paxAsiento = par.silla;
  parAplicar();
  if (sola) { abrirDespacho(); aeroPestana('cabina'); }  // de vuelta a los pasajeros; partida, ya estabas viendo el mapa
}

// Desde adentro cambiaron de puesto: la app se acuerda, para volver a ese pasajero y abrir en esa silla la próxima vez
function venCambio(id) {
  if (!ven || ven.suelo || !/^\d{1,2}[A-K]$/.test(id)) return;
  ven.silla = id;
  if (venSePuede(id)) par.silla = id;      // en un asiento donde no va nadie te puedes sentar, pero no es un pasajero al que volver
  ven.marco.title = 'Vista desde el asiento ' + id;
  parGuardar();
  venContar();
}
// Si el avión trae cabina en el propio juego, el piloto puede meterse allá: se lo cuenta la pantalla Cabina. El
// servidor lo mira en el modelo instalado; la primera vez se demora unos segundos y se pregunta de nuevo.
function venInterior(m, veces) {
  fetch('/api/interior').then(r => (r.ok ? r.json() : null)).then(d => {
    if (!d || !m.isConnected) return;
    if (!d.listo) { if (veces > 0) setTimeout(() => venInterior(m, veces - 1), 1500); return; }
    const t = m.querySelector('.ven-juego');
    if (t && d.cabina !== null) t.textContent = d.cabina ? 'También tiene cabina en el simulador' : 'En el simulador no tiene cabina';
  }).catch(() => {});
}
document.addEventListener('click', e => {
  const b = e.target && e.target.closest && e.target.closest('[data-ven]');
  if (b) venAbrir(b.dataset.ven);
});
window.addEventListener('message', e => {
  if (!ven || e.origin !== location.origin || !e.data || e.data.de !== 'ventanilla') return;
  if (e.data.que === 'cerrar') venCerrar();
  else if (e.data.que === 'listo') venContar();
  else if (e.data.que === 'partir') parDesdeCabina();
  else if (e.data.que === 'silla') venCambio(e.data.id);
});
document.addEventListener('keydown', e => { if (e.key === 'Escape' && ven) venCerrar(); });
