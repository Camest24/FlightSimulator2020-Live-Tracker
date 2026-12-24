/* tramo.js — Qué cambia en la vista de pasajero cuando cambia el vuelo (transbordos, desvíos y rutas del mapa).

   Lógica pura. Todo lo que habla del destino (los papeles, sus fotos, la pantalla del asiento, el mapa, la comida) sale
   de una sola verdad, lo que dice el servidor en `folleto` y `viaje`. La ruta del mapa de la app solo lo completa. */
(function (raiz) {
'use strict';
const RAD = Math.PI / 180, LEJOS_NM = 40;       // la ruta del mapa termina en el aeropuerto o en su final: más lejos es otro viaje
const millas = (a, b) => 3440.065 * 2 * Math.asin(Math.min(1, Math.sqrt(Math.sin((b[0] - a[0]) * RAD / 2) ** 2 + Math.cos(a[0] * RAD) * Math.cos(b[0] * RAD) * Math.sin((b[1] - a[1]) * RAD / 2) ** 2)));

// Lo que se sabe del viaje. El mapa puede seguir con la ruta del tramo anterior (se borra a mano): si no termina en el
// destino de este vuelo no se usa nada suyo, ni la hora ni lo que falta ni el nombre
function viaje(servidor, mapa) {
  const s = servidor || {}, r = mapa && mapa.ruta;
  if (!mapa) return Object.assign({}, s);
  if (s.destino_pos && r && r.length && millas(r[r.length - 1], s.destino_pos) > LEJOS_NM) return Object.assign({}, s);
  const v = Object.assign({}, s, mapa); if (s.destino) v.destino = s.destino; return v;
}
/* `a` y `b`: {cabina, folleto} de antes y de ahora. 'todo': es otro vuelo, con otra gente u otro avión, y la vista se
   arma de nuevo. 'destino': la misma gente va para otro lado (un desvío, o el plan que cambió). 'papel': otro dato */
function cambio(a, b) {
  const c = a.cabina || {}, d = b.cabina || {}, f = a.folleto || {}, g = b.folleto || {}, i = x => (x && x.icao) || null;
  if (c.vuelo_n !== d.vuelo_n || c.tipo !== d.tipo || c.slug !== d.slug) return 'todo';
  if (i(f.destino) !== i(g.destino)) return 'destino';
  return JSON.stringify(f) !== JSON.stringify(g) ? 'papel' : '';
}
// Las fotos del destino que toca. `traer(icao)` promete la lista (vacía si no hay o falló) y `listo()` avisa que hay que
// repintar. Si no llegan se prueba otra vez, cada vez más espaciado; las de un destino viejo nunca pisan al nuevo
function fotos(traer, listo, luego = setTimeout) {
  const yo = { icao: null, fotos: [] }; let turno = 0;
  const pedir = async (n, mio) => {
    let l = []; try { l = await traer(yo.icao) || []; } catch (e) { /* sin internet: más tarde */ }
    if (mio !== turno) return; if (l.length) { yo.fotos = l; listo(); } else if (n < ESPERAS.length) luego(() => { if (mio === turno) pedir(n + 1, mio); }, ESPERAS[n] * 1000);
  };
  yo.poner = icao => { icao = icao || null; if (icao === yo.icao) return false; yo.icao = icao; yo.fotos = []; turno++; listo(); if (icao) pedir(0, turno); return true; };
  return yo;
}
const ESPERAS = [15, 40, 120, 300, 600, 600, 600];
const API = { viaje, cambio, fotos, millas, ESPERAS };
raiz.Tramo = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
