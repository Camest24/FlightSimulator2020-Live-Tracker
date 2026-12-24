/* tubo.js — El reproductor de YouTube encima de la pantalla del asiento (vista de pasajero).

   Un video de YouTube no se puede pintar en el lienzo: solo se deja ver en su propio reproductor. Así que el reproductor
   es una ventana de la página que se deforma en cada cuadro para calzar justo en las cuatro esquinas de la pantalla 3D
   (`matriz`, lógica pura). De lejos se ve pero no recibe toques; de cerca se usa con los controles de siempre. */
(function (raiz) {
'use strict';
const SITIO = 'https://www.youtube.com', SPOTIFY = 'https://open.spotify.com';
/* La transformación que lleva un rectángulo de w × h a cuatro puntos de la pantalla, desde arriba a la izquierda y en el
   sentido del reloj. null si alguno queda detrás de la cámara o el cuadro está al revés o casi de canto */
function matriz(w, h, p) {
  if (!p || p.length !== 4 || p.some(q => !q || !Number.isFinite(q[0]) || !Number.isFinite(q[1]))) return null;
  const [a, b, c, d] = p, area = ((b[0] - a[0]) * (d[1] - a[1]) - (b[1] - a[1]) * (d[0] - a[0])) / 2 + ((d[0] - c[0]) * (b[1] - c[1]) - (d[1] - c[1]) * (b[0] - c[0])) / 2; if (area < 400) return null;
  const sx = a[0] - b[0] + c[0] - d[0], sy = a[1] - b[1] + c[1] - d[1], x1 = b[0] - c[0], y1 = b[1] - c[1], x2 = d[0] - c[0], y2 = d[1] - c[1], e = x1 * y2 - x2 * y1; if (Math.abs(e) < 1e-9) return null;
  const g = (sx * y2 - x2 * sy) / e, k = (x1 * sy - sx * y1) / e, n = v => +v.toFixed(9);
  return [(b[0] - a[0] + g * b[0]) / w, (b[1] - a[1] + g * b[1]) / w, 0, g / w, (d[0] - a[0] + k * d[0]) / h, (d[1] - a[1] + k * d[1]) / h, 0, k / h, 0, 0, 1, 0, a[0], a[1], 0, 1].map(n);
}
// La dirección del reproductor oficial para un video, una lista o un video dentro de su lista
function direccion(v, origen) {
  if (v.spotify) return SPOTIFY + '/embed/' + v.spotify.split('-').map(encodeURIComponent).join('/') + '?theme=0';      // «playlist-37i9…»
  const q = ['autoplay=1', 'playsinline=1', 'rel=0', 'enablejsapi=1', 'origin=' + encodeURIComponent(origen)]; if (v.vivo) return SITIO + '/embed/live_stream?channel=' + encodeURIComponent(v.vivo) + '&' + q.join('&'); if (v.lista) q.push('list=' + encodeURIComponent(v.lista));
  return SITIO + '/embed/' + (v.video ? encodeURIComponent(v.video) : 'videoseries') + '?' + q.join('&');
}
function crear(w, h) {
  let f = null, cual = null, antes = '', estado = -1, seguia = false, titulo = '', saltos = 0; const yo = {};
  const manda = (func, args = []) => { if (!f || !f.contentWindow) return; if (cual.spotify) { const c = { playVideo: 'resume', pauseVideo: 'pause' }[func]; if (c) f.contentWindow.postMessage({ command: c }, SPOTIFY); return; } f.contentWindow.postMessage(JSON.stringify({ event: 'command', func, args }), SITIO); };
  addEventListener('message', e => { if (f && e.source === f.contentWindow && e.origin === SPOTIFY) { const d = e.data; if (d && d.type === 'playback_update' && d.payload) estado = d.payload.isPaused ? 2 : 1; return; } if (!f || e.source !== f.contentWindow || e.origin !== SITIO) return; try { const d = typeof e.data === 'string' ? JSON.parse(e.data) : e.data, i = d && d.info; if (i && i.videoData && i.videoData.title) titulo = String(i.videoData.title).slice(0, 120); if (i && typeof i.playerState === 'number') estado = i.playerState; else if (d && d.event === 'onError' && cual && cual.lista && saltos++ < 6) manda('nextVideo');      // uno que su dueño no deja ver aquí: sigue el otro
    else if (d && d.event === 'onStateChange' && typeof i === 'number') estado = i; } catch (x) { /* otro mensaje */ } });
  const quitar = () => { if (f) f.remove(); f = null; cual = null; antes = ''; estado = -1; seguia = false; titulo = ''; saltos = 0; };
  const abrir = v => { quitar(); cual = v; f = document.createElement('iframe'); f.id = 'tubo'; f.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen'; f.referrerPolicy = 'strict-origin-when-cross-origin'; f.title = v.titulo || 'YouTube'; f.style.cssText = 'position:fixed;left:0;top:0;border:0;background:#000;transform-origin:0 0;z-index:1;visibility:hidden;width:' + w + 'px;height:' + h + 'px';
    // El reproductor solo cuenta si está andando o en pausa a quien le dice que lo escucha
    f.onload = () => { if (f && f.contentWindow && !v.spotify) f.contentWindow.postMessage(JSON.stringify({ event: 'listening', id: 1 }), SITIO); }; f.src = direccion(v, location.origin); document.body.append(f); };
  yo.toca = () => (estado === 1 || estado === 3 ? manda('pauseVideo') : manda('playVideo'));
  // En una lista (o un canal), el que sigue o el de antes
  yo.otro = n => { saltos = 0; manda(n > 0 ? 'nextVideo' : 'previousVideo'); };
  Object.defineProperty(yo, 'titulo', { get: () => titulo });
  yo.callar = si => { if (!f) return; if (si) { seguia = estado === 1 || estado === 3; if (seguia) manda('pauseVideo'); } else if (seguia) { seguia = false; manda('playVideo'); } };
  Object.defineProperty(yo, 'sonando', { get: () => !!f && (estado === 1 || estado === 3) });
  // Una vez por cuadro: qué video, dónde están las esquinas (null: no se ve) y si recibe los toques
  yo.poner = (v, puntos, toques) => {
    if (v !== cual) { if (v) abrir(v); else quitar(); } if (!f) return;
    const m = matriz(w, h, puntos), s = m ? 'matrix3d(' + m.join(',') + ')' : '', k = s + toques; if (k === antes) return; antes = k;
    f.style.visibility = m ? 'visible' : 'hidden'; f.style.pointerEvents = m && toques ? 'auto' : 'none'; if (m) f.style.transform = s;
  };
  return yo;
}
const API = { crear, matriz, direccion };
raiz.Tubo = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
