// Vista de pasajero dentro de la app (2026-12-23): en el dibujo del avión, mantener pulsado un pasajero
// → «Ver vista» abre la ventanilla de ese asiento a pantalla completa (static/vista, en su propio marco:
// no comparte nada con estos scripts). Mientras está abierta el mapa se detiene, y al salir el marco se
// borra entero: cerrada no gasta nada. Los datos del vuelo los toma ella del servidor (/api/ventanilla);
// desde acá solo se le pasa lo que falta por la ruta del mapa.
let ven = null;               // {marco, reloj, pintar} mientras está abierta; cuánto se ve de cada cosa lo decide partir.js
let venPulso = null;          // reloj del toque largo
const VEN_PULSO_MS = 450;
const VEN_SIN_VISTA = ['avioneta', 'privado', 'carga', 'sin_pasajeros'];

function venSePuede(id) {
  const p = paxDatos;
  if (!id || !p || p.sin_pasajeros || !p.asientos || p.asientos[id] == null) return false;
  const c = paxPlanoPara(p);
  return !(c && VEN_SIN_VISTA.includes(c.familia));
}
function venBoton(id) {
  return venSePuede(id) ? '<button type="button" class="ven-ver" data-ven="' + dspEsc(id) + '">Ver vista</button>' : '';
}
// Lo que falta según la ruta del mapa: más exacto que la línea recta del servidor
function venViaje() {
  if (!routeTarget || !(lastNmLeft > 0)) return null;
  const min = etaMinutes(lastNmLeft), ll = copLlegada(), n = document.getElementById('pg-to-name');
  const v = { ruta: routeWaypoints.map(w => [w.lat, w.lon]).concat([[routeTarget.lat, routeTarget.lon]]), nm: Math.round(lastNmLeft), destino: (n && typeof n.textContent === 'string' && n.textContent.trim()) || routeTarget.icao };
  if (min != null && isFinite(min)) v.min = Math.round(min);
  if (ll) v.llega = ll.txt;
  return v;
}
function venContar() {
  if (ven && ven.marco.contentWindow) ven.marco.contentWindow.postMessage({ para: 'ventanilla', viaje: venViaje(), modo: par.modo, hablan: !!(cabHablando || cabPaxHablando), anuncio: !!cabHablando && !copHablando }, location.origin);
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
  venDespertar();
  venMenuCerrar();
  cerrarDespacho();
  const src = '/static/vista/index.html?vivo&silla=' + encodeURIComponent(id) + (/[?&]perf\b/.test(location.search) ? '&perf' : '');
  par.silla = id;
  if (ven) {                  // ya había una abierta al lado del mapa: solo se cambia de silla
    if (ven.silla !== id) { ven.silla = id; ven.marco.src = src; }
    parPoner({ modo: parVuelve });
    return;
  }
  const marco = document.createElement('iframe');
  marco.id = 'ven-marco';
  marco.title = 'Vista desde el asiento ' + id;
  marco.src = src;
  document.documentElement.appendChild(marco);
  ven = { marco, silla: id, reloj: setInterval(venContar, 1000), pintar: null };
  parPoner({ modo: parVuelve });
}
function venCerrar() {
  if (!ven) return;
  clearInterval(ven.reloj);
  ven.marco.remove();
  venPintarMapa(true);
  ven = null;
  venDormir();
  const sola = par.modo === 'cabina';
  parAplicar();
  if (sola) abrirDespacho();  // de vuelta al avión, para elegir otro asiento; partida, ya estabas viendo el mapa
}

// ---- Toque largo sobre un pasajero ----
function venMenuCerrar() { const m = document.getElementById('ven-menu'); if (m) m.remove(); }
// Si el avión trae cabina en el propio juego, el piloto puede meterse allá: se lo cuenta el menú. El
// servidor lo mira en el modelo instalado; la primera vez se demora unos segundos y se pregunta de nuevo.
function venInterior(m, veces) {
  fetch('/api/interior').then(r => (r.ok ? r.json() : null)).then(d => {
    if (!d || !m.isConnected) return;
    if (!d.listo) { if (veces > 0) setTimeout(() => venInterior(m, veces - 1), 1500); return; }
    const t = m.querySelector('.ven-juego');
    if (t && d.cabina !== null) t.textContent = d.cabina ? 'También tiene cabina en el simulador' : 'En el simulador no tiene cabina';
  }).catch(() => {});
}
function venMenu(id, x, y) {
  venMenuCerrar();
  const m = document.createElement('div'), nom = paxDatos.nombres && paxDatos.nombres[id];
  m.id = 'ven-menu';
  m.className = 'glass';
  m.innerHTML = '<small>' + (nom ? dspEsc(nom) + ' · ' : '') + dspEsc(id) + '</small>' + venBoton(id) + '<small class="ven-juego"></small>';
  const c = panelCaja();
  m.style.left = Math.max(90, Math.min(c.width - 90, x - c.left)) + 'px';
  m.style.top = Math.max(96, y - c.top - 14) + 'px';
  document.body.appendChild(m);
  venInterior(m, 6);
}
function venSoltar() { clearTimeout(venPulso); venPulso = null; }
document.addEventListener('pointerdown', e => {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t || !t.closest('#ven-menu')) venMenuCerrar();
  venSoltar();
  const as = t && t.closest('.pax-visor [data-asiento]');
  if (!as || !venSePuede(as.dataset.asiento)) return;
  const id = as.dataset.asiento, x = e.clientX, y = e.clientY;
  venPulso = setTimeout(() => {
    venPulso = null;
    // paxDe es el gesto del dibujo: si ya se está moviendo o hay dos dedos, no era un toque largo
    if (!paxDe || paxDe.movio || paxDe.dedos.size !== 1) return;
    paxDe.movio = true;       // al soltar no cuenta como toque ni como doble toque
    venMenu(id, x, y);
  }, VEN_PULSO_MS);
});
document.addEventListener('pointerup', venSoltar);
document.addEventListener('pointercancel', venSoltar);
document.addEventListener('click', e => {
  const b = e.target && e.target.closest && e.target.closest('[data-ven]');
  if (b) venAbrir(b.dataset.ven);
});
window.addEventListener('message', e => {
  if (!ven || e.origin !== location.origin || !e.data || e.data.de !== 'ventanilla') return;
  if (e.data.que === 'cerrar') venCerrar();
  else if (e.data.que === 'listo') venContar();
  else if (e.data.que === 'partir') parDesdeCabina();
});
document.addEventListener('keydown', e => { if (e.key === 'Escape' && ven) venCerrar(); });
