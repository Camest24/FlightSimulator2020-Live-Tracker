/* medidor.js — Qué traba la prueba de spotting en el equipo del usuario (lo pidió el 2027-01-01).

   Cada cuadro se parte en pedazos (`marca`) y se sabe cuánto tardó cada uno; lo que tarda la tarjeta gráfica se pregunta aparte, uno de
   cada doce cuadros. Un «tirón» es un cuadro que duró más del doble de lo normal: se anota qué estaba haciendo la página en ese momento.
   Cada 10 segundos va un resumen a data/spotting/fps.jsonl (/api/spotting/medida). Solo números de la pantalla: nada del usuario. */
(function (raiz) {
'use strict';
const r1 = v => Math.round(v * 10) / 10, pct = (l, p) => l[Math.min(l.length - 1, Math.floor(l.length * p))] || 0;
function resumen(dts) { const l = [...dts].sort((a, b) => a - b), s = l.reduce((a, b) => a + b, 0), peor = l.slice(-Math.max(1, Math.ceil(l.length / 100))); return { cuadros: l.length, fps: l.length ? Math.round(l.length * 1000 / s) : 0, bajo1: l.length ? Math.round(1000 * peor.length / peor.reduce((a, b) => a + b, 0)) : 0, medio: r1(pct(l, .5)), p95: r1(pct(l, .95)), peor: r1(l[l.length - 1] || 0) }; }
// De qué fue el tirón: el pedazo más demorado si la página fue la lenta; si no, la tarjeta (o el navegador recogiendo memoria)
function causa(dt, partes, cuenta) { const n = Object.keys(partes).sort((a, b) => partes[b] - partes[a])[0], js = Object.values(partes).reduce((a, b) => a + b, 0); const q = js > dt * .45 ? n : 'tarjeta'; return q + (cuenta.programas ? ' + dibujo nuevo' : cuenta.cuadros ? ' + suelo nuevo' : cuenta.fotos ? ' + foto nueva' : ''); }
function crear({ gl, info, enviar, ahora = () => performance.now() }) {
  const ext = gl && gl.getExtension && gl.getExtension('EXT_disjoint_timer_query_webgl2'), dbg = gl && gl.getExtension && gl.getExtension('WEBGL_debug_renderer_info');
  const yo = { ver: [], tarjeta: 0, partes: {}, gpu: dbg ? gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) : '' }, colas = []; let t0 = 0, ant = null, antes = {}, dts = [], sum = {}, js = 0, tirones = [], gp = [], abre = null, nq = 0, prox = 0, marcaT = 0, nace = 0;
  yo.ini = () => { const ya = ahora(); if (!nace) { nace = ya; prox = ya + 10000; } const oculto = typeof document !== 'undefined' && document.hidden;
    if (ant && !oculto) { const dt = ya - ant.t; if (dt < 3000) { dts.push(dt); yo.ver.push([dt, ant.js]); if (yo.ver.length > 260) yo.ver.shift(); const medio = yo.medio || 16; yo.medio = medio + (Math.min(dt, medio * 3) - medio) * .03; if (dt > Math.max(13, medio * 2.1)) tirones.push({ s: r1((ya - nace) / 1000), ms: r1(dt), js: r1(ant.js), de: causa(dt, ant.partes, ant.cuenta), ...ant.cuenta }); } }
    t0 = marcaT = ya; yo.partes = {};
    if (ext && !abre && nq++ % 12 === 0 && colas.length < 4) { abre = gl.createQuery(); gl.beginQuery(ext.TIME_ELAPSED_EXT, abre); } };
  yo.marca = n => { const ya = ahora(); yo.partes[n] = (yo.partes[n] || 0) + ya - marcaT; marcaT = ya; };
  yo.fin = (cuenta, estado) => { if (abre) { gl.endQuery(ext.TIME_ELAPSED_EXT); colas.push(abre); abre = null; } while (colas.length && gl.getQueryParameter(colas[0], gl.QUERY_RESULT_AVAILABLE)) { const q = colas.shift(); if (!gl.getParameter(ext.GPU_DISJOINT_EXT)) { const ms = gl.getQueryParameter(q, gl.QUERY_RESULT) / 1e6; gp.push(ms); yo.tarjeta += (ms - yo.tarjeta) * (yo.tarjeta ? .2 : 1); } gl.deleteQuery(q); }
    const ya = ahora(), d = {}; for (const k in cuenta) { const v = cuenta[k] - (antes[k] === undefined ? cuenta[k] : antes[k]); if (v > 0) d[k] = v; } antes = cuenta; const ms = ya - t0; js += ms; for (const k in yo.partes) sum[k] = (sum[k] || 0) + yo.partes[k]; ant = { t: t0, js: ms, partes: yo.partes, cuenta: d };
    if (ya > prox) { prox = ya + 10000; yo.enviar(estado()); } };
  yo.enviar = estado => { if (dts.length < 20) return; const n = dts.length, a = { s: Math.round((ahora() - nace) / 1000), ...resumen(dts), pagina: r1(js / n), tarjeta: r1(gp.length ? gp.reduce((x, y) => x + y, 0) / gp.length : 0), tarjetaPeor: r1(Math.max(0, ...gp)), partes: Object.fromEntries(Object.entries(sum).map(([k, v]) => [k, Math.round(v / n * 100) / 100])), ntirones: tirones.length, tirones: tirones.sort((x, y) => y.ms - x.ms).slice(0, 8), ...estado, ...info }; yo.ultimo = a; dts = []; sum = {}; js = 0; tirones = []; gp = []; if (enviar) enviar(a); };
  return yo;
}
const API = { crear, resumen, causa }; raiz.Medidor = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
