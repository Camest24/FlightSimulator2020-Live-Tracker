// ---- Pasajeros: humor, puntaje y reseña (Etapa E del plan de cabina) ----
// El servidor (server/pasajeros.py, vía server/cabina.py) lleva el humor y el puntaje;
// acá se muestran: puntito de color en el botón del modo aerolínea (#aero-btn), pestaña
// Pasajeros de su panel (#pax-body) y los comentarios en el globito de la esquina
// (aeroAviso de despacho.js; nada de showToast: el modo no se mezcla con el mapa). Pide
// /api/cabina cada 2,5 s con desde= muy alto para no traer los anuncios (esos los pide
// cabina.js).
//
// Va último (usa aeroAviso/aeroAbierto/dspPestana de despacho.js y calificarAterrizaje de tools-ui.js).
// paxHtml/paxColor/paxEstrellas son puras para las pruebas (tests_js/pasajeros.test.js).

let paxDatos = null;           // último resumen de pasajeros
// Pines en el mapa (plan 3.7): dónde se dijo cada comentario y cada anuncio. Opcional y
// apagado por defecto (el modo no se mete en el mapa si no lo pides); el interruptor va
// en la pestaña Pasajeros. Solo en memoria: al recargar la página se van.
let aeroPines = (() => { try { return localStorage.getItem('aero.pines') === '1'; } catch (e) { return false; } })();
let aeroMarcas = [];
const AERO_MAX_PINES = 40;
function aeroPin(tipo, texto) {
  if (!aeroPines || !cur || typeof map === 'undefined' || !map || typeof mapboxgl === 'undefined') return;
  const el = document.createElement('div');
  el.className = 'aero-pin aero-pin-' + tipo;
  el.textContent = tipo === 'anuncio' ? '📢' : '💬';
  const m = new mapboxgl.Marker({ element: el, anchor: 'bottom' }).setLngLat([cur.lng, cur.lat])
    .setPopup(new mapboxgl.Popup({ offset: 18, closeButton: false, maxWidth: '280px' })
      .setHTML('<div class="aero-pin-txt">' + paxEsc(tipo === 'anuncio' ? texto : '«' + texto + '»') + '</div>'))
    .addTo(map);
  aeroMarcas.push(m);
  while (aeroMarcas.length > AERO_MAX_PINES) aeroMarcas.shift().remove();
}
function aeroQuitarPines() {
  aeroMarcas.forEach(m => m.remove());
  aeroMarcas = [];
}

let paxUltimoCom = null;       // null = no mostrar los comentarios viejos al cargar
let paxAsiento = null;         // pasajero escogido en la pantalla Cabina (puestos.js)
let paxTocando = false;        // dedo sobre .pax-visor, o el avión todavía deslizando: pospone el refresco
let paxPintarPendiente = false;
let paxResenaVista = null;     // puntaje+humor de la reseña ya avisada

const PAX_MODOS = [['auto', 'Auto'], ['chill', 'Chill'], ['estandar', 'Estándar'], ['exigente', 'Exigente']];
// Mismos arquetipos que server/pasajeros.py (PERSONALIDADES)
const PAX_PERFILES = {
  frecuente: 'Viajero frecuente',
  turista: 'Turista',
  ejecutivo: 'Ejecutivo',
  nervioso: 'Nervioso',
  exigente: 'Exigente',
  durmiente: 'Durmiente',
  impaciente: 'Impaciente',
  medico: 'Médico a bordo',
  familia: 'Familia con niños',
  chistoso: 'Relajado / chistoso',
  esceptico: 'Escéptico / quejumbroso',
  fanatico: 'Entusiasta de aviación'
};
const PAX_GENEROS = { F: 'Mujer', M: 'Hombre' };

function paxColor(h) {
  return h >= 70 ? '#4ade80' : h >= 55 ? '#a3e635' : h >= 40 ? '#fbbf24' : h >= 20 ? '#fb923c' : '#ef4444';
}

// Zonas de la cabina que manda el servidor (business, económica); "_" es un pasillo.
function paxZonas(p) {
  if (p.zonas && p.zonas.length) return p.zonas;
  const l = p.letras || 'ABCDEF', m = Math.ceil(l.length / 2);
  return [{ filas: p.filas || 30, letras: l.slice(0, m) + '_' + l.slice(m), clase: 'y' }];
}
// ---- Mapa de asientos: el avión cargado dibujado de verdad (2026-12-21) ----
// Vista desde arriba con la nariz arriba, como el mapa de asientos de una aerolínea (lo pidió el
// usuario con fotos de referencia). La forma (alas, motores, salidas, cocinas) sale de
// /api/cabina/plano (server/datos/cabinas.json, una por avión instalado); los asientos y su
// humor, de /api/cabina. Reemplaza al mapa horizontal con zoom de pellizco, que se trababa en el
// iPad: el avión va a lo ancho del panel, y se mueve y se acerca con los gestos de paxVisor* (abajo).
let paxPlano = null;        // último plano bueno: si falla la red se sigue dibujando este
let paxPlanoDe = null;      // nombre de cabina (p.cabina) del plano ya pedido

function paxTotalZonas(zonas) {
  return (zonas || []).reduce((a, z) => a + (Number(z.filas) || 0) * String(z.letras || '').replace(/_/g, '').length, 0);
}
// El plano a dibujar: el del servidor si es de esta cabina (mismos asientos); si no (avión
// recién cambiado, o sin red), uno genérico armado con las zonas que manda /api/cabina.
function paxPlanoPara(p) {
  const zonas = paxZonas(p);
  if (paxPlano && paxPlano.zonas && paxTotalZonas(paxPlano.zonas) === paxTotalZonas(zonas)) return paxPlano;
  const filas = zonas.reduce((a, z) => a + (Number(z.filas) || 0), 0);
  const ancho = zonas.some(z => String(z.letras).split('_').length > 2) ? 1.45 : 1;
  return { familia: 'narrowbody', fuselaje: { ancho: ancho, nariz: 'jet', cola: 'normal' },
    alas: { tipo: 'baja', desde_fila: Math.max(1, Math.round(filas * 0.35)), hasta_fila: Math.max(1, Math.round(filas * 0.55)) },
    motores: { donde: 'ala', n: 2, helice: false }, zonas: zonas, salidas: ['proa', 'popa'], servicios: [], pasajeros: true };
}
function paxPedirPlano(nombre) {
  paxPlanoDe = nombre;
  return fetch('/api/cabina/plano').then(r => (r.ok ? r.json() : null)).then(d => {
    if (!d || !d.plano) { paxPlanoDe = null; return; }   // !r.ok: se queda el último bueno
    paxPlano = d.plano;
    paxPintar(true);
  }).catch(() => { paxPlanoDe = null; });
}

// SVG del avión con sus asientos. `p` (los datos de /api/cabina) puede ser null: todos libres.
function paxSvgCabina(c, p, elegido) {
  c = c || {};
  const asientos = (p && p.asientos) || {}, humorG = p ? (Number(p.humor) || 0) : 0;
  const ultimo = {}, fuera = {};
  ((p && p.todos) || []).forEach(x => { if (x.asiento) ultimo[x.asiento] = x; });
  ((p && p.desembarque && p.desembarque.asientos_fuera) || []).forEach(a => { fuera[a] = true; });
  const reciente = p && p.todos && p.todos.length ? (p.todos[p.todos.length - 1].asiento || null) : null;
  const fu = c.fuselaje || {}, fam = c.familia || '', anchoF = Number(fu.ancho) || 1;
  const chico = fam === 'avioneta' || fam === 'privado' || anchoF < 0.6;
  const tandem = /t[aá]ndem/i.test(c.nota || '');
  const FW = Math.max(70, 190 * anchoF);
  const dos = (c.zonas || []).some(z => z.desde), anchoTot = Math.max(FW + (dos ? 290 : 200), 330), cx = anchoTot / 2, L = cx - FW / 2, R = cx + FW / 2;
  const PASO = { j: 36, w: 30, y: 25 }, ALTO = { j: 28, w: 23, y: 20 };
  const sal = c.salidas || [], filaY = {};
  let body = '', f = 0;
  const txt = (x, y, t, sz, col) => '<text x="' + x + '" y="' + y + '" font-family="JetBrains Mono,monospace" font-size="' + (sz || 9)
    + '" fill="' + (col || 'rgba(255,255,255,0.45)') + '" text-anchor="middle">' + t + '</text>';
  const resp = (x, y, w, h) => '<rect class="pax-resp" x="' + (x + 1.5) + '" y="' + (y + h - 5) + '" width="' + (w - 3) + '" height="4" rx="2" fill="rgba(0,0,0,0.28)" pointer-events="none"/>';
  const piloto = (x, y, w, h) => '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="4" fill="rgba(148,163,184,0.45)"/>' + resp(x, y, w, h);
  function asiento(id, x, y, w, h) {
    const car = asientos[id];
    if (car == null) {
      return '<rect class="pax-libre" x="' + (x + 0.75) + '" y="' + (y + 0.75) + '" width="' + (w - 1.5) + '" height="' + (h - 1.5)
        + '" rx="4" fill="rgba(255,255,255,0.03)" stroke="rgba(255,255,255,0.28)" stroke-width="1.5"/>';
    }
    const humor = Math.max(0, Math.min(100, humorG + car));
    const vip = !!(p && p.recurrentes && p.recurrentes[id]);
    const cls = 'pax-ocupado' + (id === elegido ? ' sel' : '') + (id === reciente ? ' habla' : '') + (ultimo[id] ? ' dijo' : '') + (fuera[id] ? ' bajo' : '') + (vip ? ' vip' : '')
      + (p && p.especial && (p.especial.asientos || []).includes(id) ? ' grupo' : '');
    return '<rect class="' + cls + '" data-asiento="' + id + '" x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="4" fill="' + paxColor(humor) + '"/>' + resp(x, y, w, h);
  }
  function servicios(lista, y) {
    if (!lista.length) return 0;
    const w = Math.min(48, (FW - 24) / 3);
    lista.forEach(sv => {
      const x = sv.lado === 'izq' ? L + 10 : sv.lado === 'der' ? R - 10 - w : cx - w / 2;
      body += '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="24" rx="5" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.12)"/>'
        + txt(x + w / 2, y + 15.5, sv.tipo === 'wc' ? 'WC' : 'COCINA', 8);
    });
    return 32;
  }
  const salida = y => '<path d="M' + (L + 3) + ' ' + y + ' l7 -5 v3 h6 v4 h-6 v3 z" fill="#f87171"/><path d="M' + (R - 3) + ' ' + y + ' l-7 -5 v3 h-6 v4 h6 v3 z" fill="#f87171"/>';
  const srv = d => (c.servicios || []).filter(q => q.donde === d);
  const top = chico ? 70 : (anchoF > 1.2 ? 130 : 110);
  let y = top + (chico ? 6 : 30);
  if (sal.indexOf('proa') >= 0 && !chico) body += salida(top + 8);
  y += servicios(srv('proa'), y - 14);
  let zonas = (c.zonas || []).filter(z => !z.desde);
  const arriba = (c.zonas || []).filter(z => z.desde);     // el segundo piso del 747: se dibuja aparte, al lado de la nariz
  // Pilotos solo en los chicos (en los jets van tras la puerta). Un biplaza lado a lado con la
  // fila "B" lleva al pasajero junto al piloto, en la misma fila; en tándem, detrás.
  if (chico && c.pasajeros !== false) {
    const pw = Math.min(28, (FW - 30) / 2);
    if (zonas.length === 1 && zonas[0].filas === 1 && zonas[0].letras === 'B') {
      body += piloto(cx - pw - 5, y, pw, 26) + asiento('1B', cx + 5, y, pw, 26);
      zonas = []; filaY[1] = y; y += 36;
    } else if (tandem) {
      body += piloto(cx - pw / 2, y, pw, 26); y += 36;
    } else {
      body += piloto(cx - pw - 5, y, pw, 26) + piloto(cx + 5, y, pw, 26); y += 36;
    }
  }
  zonas.forEach((z, zi) => {
    // Las filas angostas de la cola son otra zona, pero la misma clase: sin segundo letrero
    const nueva = zi === 0 || zonas[zi - 1].clase !== z.clase;
    if (zi > 0 && (nueva || chico)) y += 8;
    if (!chico && nueva) {
      body += txt(cx, y, { j: 'BUSINESS', w: 'PREMIUM', y: 'ECONÓMICA' }[z.clase] || '', 8, z.clase === 'j' ? 'rgba(251,191,36,0.75)' : 'rgba(255,255,255,0.4)');
      y += 10;
    }
    const blo = String(z.letras).split('_'), nAs = blo.join('').length, nPas = blo.length - 1;
    const pas = chico ? 14 : Math.min(24, FW * 0.12), gap = 3;
    const w = Math.min(z.clase === 'j' ? 32 : chico ? 28 : 21, (FW - 16 - nPas * pas - Math.max(0, nAs - nPas - 1) * gap) / nAs);
    const h = chico ? 26 : ALTO[z.clase] || 20, paso = chico ? 34 : PASO[z.clase] || 25;
    const anchoFila = nAs * w + (nAs - blo.length) * gap + nPas * pas, x0 = cx - anchoFila / 2;
    for (let i = 0; i < z.filas; i++) {
      f++; filaY[f] = y;
      let x = x0;
      blo.forEach((b, bi) => {
        if (bi > 0) x += pas - gap;
        b.split('').forEach(l => { body += asiento(f + l, x, y, w, h); x += w + gap; });
      });
      if (!chico && nPas > 0) body += txt(x0 + blo[0].length * (w + gap) - gap + pas / 2, y + h / 2 + 3, f, 8);
      y += paso;
      if (sal.indexOf(f) >= 0) { body += salida(y + 2); y += 12; }
      y += servicios(srv('entre:' + f), y);
    }
  });
  if (arriba.length) {
    const w = 21, gap = 3, pas = 22, m = 8, an = 4 * w + 2 * gap + pas, x0 = m + 9;
    let yy = 46, r = '';
    arriba.forEach(z => { for (let i = 0; i < z.filas; i++) {
      let x = x0;
      z.letras.split('_').forEach((b, bi) => { if (bi) x += pas - gap; b.split('').forEach(l => { r += asiento((z.desde + i) + l, x, yy, w, 26); x += w + gap; }); });
      r += txt(x0 + 2 * w + gap + pas / 2, yy + 16, z.desde + i, 8); yy += 32;
    } });
    body += '<rect class="pax-arriba" x="' + m + '" y="8" width="' + (an + 18) + '" height="' + (yy + 6) + '" rx="26" fill="rgba(255,255,255,0.06)" stroke="rgba(255,255,255,0.26)" stroke-width="1.4"/>'
      + txt(x0 + an / 2, 27, 'PISO DE ARRIBA', 8, 'rgba(255,255,255,0.6)') + txt(x0 + an / 2, 39, 'BUSINESS', 8, 'rgba(251,191,36,0.75)') + r;
  }
  if (c.pasajeros === false) {
    const largo = Math.max(160, 260 * anchoF);
    body += txt(cx, y + largo / 2, 'SIN PASAJEROS', 10, 'rgba(255,255,255,0.5)');
    y += largo;
  }
  if (sal.indexOf('popa') >= 0 && !chico) { body += salida(y + 6); y += 16; }
  y += servicios(srv('popa'), y);
  const fin = y + (chico ? 10 : 20), H = fin + (chico ? 130 : 120);
  // Alas: de la fila desde_fila a la hasta_fila; en los chicos, a la altura de la cabina
  const a = c.alas || {};
  let y1 = filaY[a.desde_fila] || filaY[1] || top + 30;
  let cuerda = Math.max(40, (filaY[a.hasta_fila] || y1) + 30 - y1);
  if (chico || !filaY[1]) { y1 = top + 10 + (c.pasajeros === false ? 30 : 0); cuerda = Math.max(46, FW * 0.5); }
  const span = anchoTot / 2 - 4, flecha = chico || a.tipo === 'alta' ? 6 : cuerda * 1.1;
  const ala = d => {
    const xr = cx + d * FW / 2 * 0.95, xt = cx + d * span;
    return '<path d="M' + xr + ' ' + y1 + ' L' + xt + ' ' + (y1 + flecha) + ' L' + xt + ' ' + (y1 + flecha + Math.max(16, cuerda * 0.28))
      + ' L' + xr + ' ' + (y1 + cuerda) + ' Z" fill="url(#paxGAla)" stroke="rgba(255,255,255,0.16)"/>';
  };
  const alas = ala(-1) + ala(1);
  const m = c.motores || {}, n = Number(m.n) || 0;
  const pod = (ex, ey, helice) => '<ellipse cx="' + ex + '" cy="' + ey + '" rx="' + (9 * Math.max(0.75, Math.min(1.3, anchoF))) + '" ry="' + (helice ? 15 : 23)
    + '" fill="rgba(255,255,255,0.09)" stroke="rgba(255,255,255,0.2)"/>'
    + (helice ? '<line x1="' + (ex - 24) + '" y1="' + (ey - 17) + '" x2="' + (ex + 24) + '" y2="' + (ey - 17) + '" stroke="rgba(255,255,255,0.45)" stroke-width="2.5" stroke-linecap="round"/>' : '');
  let mot = '';
  if (m.donde === 'ala' && n > 0) {
    const porLado = Math.max(1, Math.round(n / 2));
    for (let k = 0; k < porLado; k++) {
      const kk = porLado === 1 ? 0.42 : 0.28 + 0.5 * k / (porLado - 1);
      [-1, 1].forEach(d => { mot += pod(cx + d * (FW / 2 + (span - FW / 2) * kk), y1 + flecha * kk + (a.tipo === 'alta' ? 4 : 20), m.helice); });
    }
  }
  if (m.donde === 'nariz') mot += '<line x1="' + (cx - 34) + '" y1="10" x2="' + (cx + 34) + '" y2="10" stroke="rgba(255,255,255,0.5)" stroke-width="3" stroke-linecap="round"/><circle cx="' + cx + '" cy="12" r="4" fill="rgba(255,255,255,0.4)"/>';
  if (m.donde === 'cola') [-1, 1].forEach(d => { mot += pod(cx + d * (FW / 2 + 12), fin - 10, false); });
  if (m.donde === 'fuselaje_alto') mot += pod(cx, y1 + cuerda + 10, true);
  // Cola (en T: el estabilizador más chico, arriba de la deriva)
  const ty = fin + (chico ? 38 : 30), es = fu.cola === 'T' ? 0.75 : 1, tsp = (chico ? 70 : 110) * es * Math.max(0.7, Math.min(1.4, anchoF));
  let cola = '<path d="M' + (cx - 12) + ' ' + ty + ' L' + (cx - tsp) + ' ' + (ty + 48) + ' L' + (cx - tsp) + ' ' + (ty + 60) + ' L' + (cx - 8) + ' ' + (ty + 50)
    + ' Z M' + (cx + 12) + ' ' + ty + ' L' + (cx + tsp) + ' ' + (ty + 48) + ' L' + (cx + tsp) + ' ' + (ty + 60) + ' L' + (cx + 8) + ' ' + (ty + 50)
    + ' Z" fill="url(#paxGAla)" stroke="rgba(255,255,255,0.16)"/>';
  if (fu.cola === 'T') cola += '<rect x="' + (cx - 2) + '" y="' + (ty - 10) + '" width="4" height="70" rx="2" fill="rgba(255,255,255,0.18)"/>';
  const nz = chico ? 40 : (fu.nariz === 'turbohelice' ? 70 : 90), pico = chico ? 18 : 6;
  let fus = '<path d="M' + cx + ' ' + pico + ' C ' + (cx + FW * 0.34) + ' 8, ' + R + ' ' + (top - nz * 0.55) + ', ' + R + ' ' + top + ' L ' + R + ' ' + (fin - 10)
    + ' C ' + R + ' ' + (fin + 50) + ', ' + (cx + FW * 0.13) + ' ' + (H - 14) + ', ' + cx + ' ' + (H - 6) + ' C ' + (cx - FW * 0.13) + ' ' + (H - 14) + ', ' + L + ' ' + (fin + 50)
    + ', ' + L + ' ' + (fin - 10) + ' L ' + L + ' ' + top + ' C ' + L + ' ' + (top - nz * 0.55) + ', ' + (cx - FW * 0.34) + ' 8, ' + cx + ' ' + pico
    + ' Z" fill="url(#paxGFus)" stroke="rgba(255,255,255,0.26)" stroke-width="1.4"/>';
  fus += chico
    ? '<path d="M' + (L + 6) + ' ' + (top + 2) + ' Q ' + cx + ' ' + (top - 14) + ' ' + (R - 6) + ' ' + (top + 2) + '" fill="none" stroke="rgba(147,197,253,0.45)" stroke-width="3"/>'
    : '<path d="M' + (cx - FW * 0.14) + ' 52 Q ' + cx + ' 38 ' + (cx + FW * 0.14) + ' 52 L ' + (cx + FW * 0.12) + ' 60 Q ' + cx + ' 50 ' + (cx - FW * 0.12) + ' 60 Z" fill="rgba(147,197,253,0.30)"/>';
  const defs = '<defs><linearGradient id="paxGAla" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="rgba(255,255,255,0.11)"/><stop offset="1" stop-color="rgba(255,255,255,0.03)"/></linearGradient>'
    + '<linearGradient id="paxGFus" x1="0" x2="1"><stop offset="0" stop-color="rgba(255,255,255,0.05)"/><stop offset=".5" stop-color="rgba(255,255,255,0.11)"/><stop offset="1" stop-color="rgba(255,255,255,0.05)"/></linearGradient></defs>';
  // Ala alta: encima y semitransparente, para que se vean los asientos de abajo
  const orden = a.tipo === 'alta' ? (cola + fus + body + '<g opacity=".55" pointer-events="none">' + alas + '</g>' + mot) : (alas + mot + cola + fus + body);
  return '<svg class="pax-avion" viewBox="0 0 ' + anchoTot + ' ' + H + '" xmlns="http://www.w3.org/2000/svg">' + defs + orden + '</svg>';
}
// El avión con sus asientos, para mover y acercar. Lo que se sabe del pasajero va aparte (paxHtmlPersona): antes
// salía debajo, en lugar del total, y ya no había cómo volver a ver cuántos iban
function paxHtmlAsientos(p, elegido) {
  if (!p || !p.asientos || p.sin_pasajeros) return '';
  return '<div class="pax-visor">' + paxSvgCabina(paxPlanoPara(p), p, elegido) + '</div>'
    + '<div class="plan-flota pax-zoom"><button type="button" data-pax-todo="1">Todo</button><button type="button" data-pax-zoom="0.6" aria-label="Alejar">−</button><button type="button" data-pax-zoom="1.7" aria-label="Acercar">+</button></div>';
}
function paxHumorDe(p, id) { return Math.max(0, Math.min(100, (Number(p.humor) || 0) + (Number(p.asientos[id]) || 0))); }
function paxUltimoDe(p, id) { return (p.todos || []).filter(c => c.asiento === id).pop() || null; }
function paxHtmlPersona(p, id) {
  if (!p || !p.asientos || p.asientos[id] == null) return '';
  const humor = paxHumorDe(p, id), car = p.asientos[id], nom = p.nombres && p.nombres[id];
  const perf = p.perfiles && p.perfiles[id], edad = p.edades && p.edades[id], gen = p.generos && p.generos[id];
  const etiq = edad < 13 ? 'Va con su familia' : perf ? (PAX_PERFILES[perf] || perf) : '';
  const demo = [edad != null ? (edad + ' años') : '', gen ? (PAX_GENEROS[gen] || gen) : ''].filter(Boolean).join(' · ');
  const mem = p.memoria && p.memoria[id], rec = p.recurrentes && p.recurrentes[id], partes = [];
  if (p.evento_raro && p.evento_raro.asiento === id) partes.push('Incidente en este vuelo');
  else if (mem) {
    if (mem.malas) partes.push(mem.malas + (mem.malas === 1 ? ' queja previa' : ' quejas previas'));
    if (mem.buenas) partes.push(mem.buenas + (mem.buenas === 1 ? ' reacción positiva' : ' reacciones positivas'));
  }
  if (p.especial && (p.especial.asientos || []).includes(id)) partes.push(p.especial.etiqueta);
  if (rec && rec.ultimo_destino) partes.push('Voló contigo a ' + (rec.ultimo_destino_ciudad || rec.ultimo_destino));
  (p.hechos_confirmados || []).filter(hc => hc && hc.asiento === id && hc.valor).forEach(hc => {
    partes.push((hc.tipo === 'estatus' ? 'Estatus: ' : '') + hc.valor);
  });
  if (((p.desembarque && p.desembarque.asientos_fuera) || []).includes(id)) partes.push('Ya desembarcó');
  const dijo = paxUltimoDe(p, id);
  return '<div class="pax-asiento-cab"><b>' + (nom ? paxEsc(nom) + '</b> · ' + paxEsc(id) : paxEsc(id) + '</b>')
    + paxBandera(p.paises && p.paises[id], true) + (rec ? '<span class="pax-vip-badge">Ya voló contigo</span>' : '') + '</div>'
    + (etiq || demo ? '<div class="pax-asiento-perfil">' + paxEsc([etiq, demo].filter(Boolean).join(' · ')) + '</div>' : '')
    + (partes.length ? '<div class="pax-asiento-mem">' + paxEsc(partes.join(' · ')) + '</div>' : '')
    + '<div class="pax-asiento-det">' + paxEsc(paxEstadoDe(humor)) + (car <= -10 ? ' · de los nerviosos' : car >= 10 ? ' · de los relajados' : '')
    + (dijo ? ' · «' + paxEsc(dijo.texto) + '»' : ' · no ha dicho nada') + '</div>';
}
// Tira del avión acostado (nariz a la izquierda, la A abajo): el ánimo de todos de un vistazo, en la tarjeta de cada momento
function paxSvgTira(p) {
  const zonas = paxZonas(p), abajo = zonas.filter(z => !z.desde), arriba = zonas.filter(z => z.desde), as = p.asientos || {}, fuera = new Set((p.desembarque && p.desembarque.asientos_fuera) || []);
  const peso = z => (z.clase === 'j' ? 1.45 : z.clase === 'w' ? 1.2 : 1), largo = l => l.reduce((a, z) => a + z.filas * peso(z), 0) + (l.length - 1) * .6;
  const u = Math.min(30, 616 / Math.max(1, largo(abajo.length ? abajo : arriba))), AL = 62;
  let r = '';
  const piso = (l, x, y, alto) => { let f = 0; l.forEach(z => {
    const blo = String(z.letras).split('_'), n = blo.join('').length, t = alto / (n + (blo.length - 1) * .8), w = u * peso(z);
    for (let i = 0; i < z.filas; i++) { f++; let yy = y + alto; blo.forEach((b, k) => { if (k) yy -= t * .8; b.split('').forEach(q => { yy -= t; const id = (z.desde ? z.desde + i : f) + q;
      r += '<rect x="' + (x + w * .1).toFixed(1) + '" y="' + (yy + t * .1).toFixed(1) + '" width="' + (w * .8).toFixed(1) + '" height="' + (t * .8).toFixed(1) + '" rx="1.6" '
        + (as[id] == null ? 'fill="rgba(255,255,255,.1)"' : 'fill="' + paxColor(paxHumorDe(p, id)) + '"' + (fuera.has(id) ? ' opacity=".3"' : '')) + '/>'; }); }); x += w; }
    x += u * .6; }); return x; };
  const y0 = arriba.length ? 42 : 7, fin = piso(abajo, 52, y0 + 5, AL) + 2, H = y0 + AL + 17;
  if (arriba.length) piso(arriba, 60, 6, 30);
  const y1 = y0, y2 = y0 + AL + 10, m = (y1 + y2) / 2;
  return '<svg class="pax-tira" viewBox="0 0 ' + (fin + 34).toFixed(0) + ' ' + H + '" aria-hidden="true"><path d="M4 ' + m + ' C8 ' + (y1 + 9) + ',30 ' + y1 + ',52 ' + y1 + ' H' + (fin - 4) + ' C' + (fin + 14) + ' ' + y1 + ',' + (fin + 30) + ' ' + (m - 9) + ',' + (fin + 30) + ' ' + m
    + ' C' + (fin + 30) + ' ' + (m + 9) + ',' + (fin + 14) + ' ' + y2 + ',' + (fin - 4) + ' ' + y2 + ' H52 C30 ' + y2 + ',8 ' + (y2 - 9) + ',4 ' + m + ' Z" fill="rgba(255,255,255,.05)" stroke="rgba(255,255,255,.2)"/>' + r + '</svg>';
}
// ---- Mover y acercar el avión (2026-12-22) ----
// Antes lo movía el navegador: al soltar el dedo seguía deslizando, llegaban datos nuevos, se rehacía el
// dibujo y el avión saltaba. Ahora la vista vive aquí, fuera del dibujo, así que rehacerlo no la mueve; y
// mientras hay dedos o el avión desliza no se rehace nada.
const PAX_ZOOM_MAX = 4, PAX_ANCHO = 420;
let paxVista = { z: 1, x: 0, y: 0 };      // zoom, y esquina del avión en píxeles del visor
let paxDe = null;                         // {dedos, toque, movio, ult, rastro} mientras hay dedos
let paxCuadro = 0, paxMovioHasta = 0, paxToqueAntes = null;
// La vista dentro de los bordes. m = {W, H: el visor; w, h: el avión a zoom 1}
function paxVisorLimitar(v, m) {
  const min = Math.min(1, m.H / m.h), z = Math.max(min, Math.min(PAX_ZOOM_MAX, v.z)), w = m.w * z, h = m.h * z;
  const eje = (p, a, t) => (t <= a ? (a - t) / 2 : Math.max(a - t, Math.min(0, p)));
  return { z: z, x: eje(v.x, m.W, w), y: eje(v.y, m.H, h) };
}
// Acerca dejando quieto el punto (px, py) que está bajo los dedos
function paxVisorAcercar(v, m, k, px, py) {
  const z = Math.max(Math.min(1, m.H / m.h), Math.min(PAX_ZOOM_MAX, v.z * k)), r = z / v.z;
  return paxVisorLimitar({ z: z, x: px - (px - v.x) * r, y: py - (py - v.y) * r }, m);
}
function paxVisorEl() {
  const modal = document.getElementById('aero-modal'), vs = modal && modal.querySelectorAll ? [...modal.querySelectorAll('.pax-visor')] : [];
  return vs.find(v => v.clientWidth > 0) || null;
}
function paxVisorMedidas(el) {
  const svg = el && el.querySelector('.pax-avion'), vb = svg && svg.viewBox && svg.viewBox.baseVal;
  if (!vb || !vb.width || !el.clientWidth) return null;
  const w = Math.min(el.clientWidth, PAX_ANCHO);
  return { svg: svg, W: el.clientWidth, H: el.clientHeight, w: w, h: w * vb.height / vb.width };
}
// `quieto` rehace el dibujo a su tamaño real: moviéndose solo se estira la imagen (rápido pero borroso)
function paxVisorAplicar(quieto) {
  const el = paxVisorEl(), m = paxVisorMedidas(el);
  if (!m) return null;
  paxVista = paxVisorLimitar(paxVista, m);
  const v = paxVista, s = m.svg;
  if (quieto || !s.__z) { s.__z = v.z; s.style.width = (m.w * v.z).toFixed(1) + 'px'; }
  s.style.transform = 'translate(' + v.x.toFixed(1) + 'px,' + v.y.toFixed(1) + 'px) scale(' + (v.z / s.__z).toFixed(4) + ')';
  return m;
}
function paxVisorMontar(el) {
  const m = paxVisorMedidas(el);
  if (!m) return;
  el.style.height = Math.round(m.h) + 'px';        // el CSS le pone el tope; un avión chiquito no deja hueco
  paxVisorAplicar(true);
}
function paxVisorParar() { paxCuadro += 1; }
function paxVisorQuieto() {
  paxVisorAplicar(true);
  paxTocando = false;
  if (paxPintarPendiente) paxPintar();
}
// Lo lleva hasta donde diga paso(t en ms); termina cuando devuelve false
function paxVisorAnimar(paso) {
  const yo = ++paxCuadro;
  let t0 = null, antes = null;
  paxTocando = true;
  requestAnimationFrame(function va(t) {
    if (yo !== paxCuadro) return;
    if (t0 == null) { t0 = t; antes = t - 16; }
    const sigue = paso(t - t0, Math.min(50, t - antes));
    antes = t;
    if (!sigue || !paxVisorAplicar()) { paxVisorQuieto(); return; }
    requestAnimationFrame(va);
  });
}
function paxVisorSoltar(vx, vy) {
  if (Math.hypot(vx, vy) < .06) { paxVisorQuieto(); return; }
  paxVisorAnimar((t, dt) => {
    const antes = paxVista, f = Math.exp(-dt / 325);
    paxVista = Object.assign({}, antes, { x: antes.x + vx * dt, y: antes.y + vy * dt });
    const m = paxVisorMedidas(paxVisorEl());
    if (!m) return false;
    paxVista = paxVisorLimitar(paxVista, m);
    // En el borde se detiene ese eje
    if (Math.abs(paxVista.x - antes.x) < .05) vx = 0;
    if (Math.abs(paxVista.y - antes.y) < .05) vy = 0;
    vx *= f; vy *= f;
    return Math.hypot(vx, vy) > .02;
  });
}
function paxVisorIr(k, px, py) {
  const m = paxVisorMedidas(paxVisorEl());
  if (!m) return;
  paxVisorHacia(paxVisorAcercar(paxVista, m, k, px == null ? m.W / 2 : px, py == null ? m.H / 2 : py));
}
function paxVisorHacia(a) {
  const de = paxVista;
  paxVisorAnimar(t => {
    const p = Math.min(1, t / 220), s = 1 - Math.pow(1 - p, 3), z = de.z * Math.pow(a.z / de.z, s), q = a.z === de.z ? s : (z - de.z) / (a.z - de.z);
    paxVista = { z: z, x: de.x + (a.x - de.x) * q, y: de.y + (a.y - de.y) * q };
    return p < 1;
  });
}
const paxMedirDedos = d => { const l = [...d.values()], a = l[0], b = l[1] || a; return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, l: Math.hypot(a.x - b.x, a.y - b.y) }; };
// Lo que sobra al llegar al borde mueve el panel de afuera: si no, sobre el avión no se podría bajar
function paxVisorSobra(el, dy) {
  for (let p = el.parentElement; p && dy; p = p.parentElement) {
    if (p.scrollHeight > p.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(p).overflowY)) { p.scrollTop -= dy; return; }
  }
}
function paxVisorBajar(e) {
  const el = e.target.closest && e.target.closest('.pax-visor');
  if (!el || (e.pointerType === 'mouse' && e.button !== 0)) return;
  if (e.isPrimary || !paxDe) paxDe = { dedos: new Map(), movio: false, rastro: [], x0: e.clientX, y0: e.clientY };
  if (paxDe.dedos.size >= 2) return;
  paxVisorParar();
  paxTocando = true;
  paxDe.dedos.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (paxDe.dedos.size === 2) paxDe.movio = true;
  paxDe.rastro = [];
}
function paxVisorMover(e) {
  if (!paxDe || !paxDe.dedos.has(e.pointerId)) return;
  if (e.pointerType === 'mouse' && e.buttons === 0) { paxVisorLevantar(e); return; }       // se soltó afuera
  // Un dedo nunca está del todo quieto: hasta 8 px es un toque a un asiento
  if (!paxDe.movio && Math.hypot(e.clientX - paxDe.x0, e.clientY - paxDe.y0) < 8) return;
  if (!paxDe.movio) { paxDe.movio = true; paxDe.dedos.set(e.pointerId, { x: e.clientX, y: e.clientY }); return; }      // sin brinco al arrancar
  const a = paxMedirDedos(paxDe.dedos);
  paxDe.dedos.set(e.pointerId, { x: e.clientX, y: e.clientY });
  const b = paxMedirDedos(paxDe.dedos), el = paxVisorEl(), m = paxVisorMedidas(el);
  if (!m) return;
  const r = el.getBoundingClientRect(), quiere = { z: paxVista.z, x: paxVista.x + b.x - a.x, y: paxVista.y + b.y - a.y };
  paxVista = a.l > 10 && b.l > 10 ? paxVisorAcercar(quiere, m, b.l / a.l, b.x - r.left, b.y - r.top) : paxVisorLimitar(quiere, m);
  if (paxDe.dedos.size === 1) {
    paxVisorSobra(el, m.h * paxVista.z > m.H ? quiere.y - paxVista.y : b.y - a.y);
    paxDe.rastro.push([e.timeStamp, b.x, b.y]);
    while (paxDe.rastro.length > 2 && e.timeStamp - paxDe.rastro[0][0] > 90) paxDe.rastro.shift();
  }
  if (!paxDe.cuadro) { const d = paxDe; d.cuadro = requestAnimationFrame(() => { d.cuadro = 0; if (paxTocando) paxVisorAplicar(); }); }
}
function paxVisorLevantar(e) {
  if (!paxDe || !paxDe.dedos.delete(e.pointerId)) return;
  if (paxDe.dedos.size) { paxDe.rastro = []; return; }           // quedó un dedo del pellizco: sigue arrastrando desde ahí
  const d = paxDe, r = d.rastro, u = r[r.length - 1], p = r[0];
  paxDe = null;
  if (d.movio) {
    paxMovioHasta = Date.now() + 350; paxToqueAntes = null;       // el clic que manda el navegador al soltar no es un toque
    const dt = u && p ? u[0] - p[0] : 0, vivo = dt > 0 && e.timeStamp - u[0] < 60;
    paxVisorSoltar(vivo ? (u[1] - p[1]) / dt : 0, vivo ? (u[2] - p[2]) / dt : 0);
    return;
  }
  if (e.type === 'pointerup') {
    const el = paxVisorEl(), q = paxToqueAntes, ya = Date.now();
    if (el && q && ya - q.t < 320 && Math.hypot(e.clientX - q.x, e.clientY - q.y) < 30) {
      const c = el.getBoundingClientRect();
      paxToqueAntes = null;
      paxVisorIr(paxVista.z > 1.3 ? 1 / paxVista.z : 2.4, e.clientX - c.left, e.clientY - c.top);
      return;
    }
    paxToqueAntes = { t: ya, x: e.clientX, y: e.clientY };
  }
  // El clic del asiento llega un instante después de soltar: si se rehace antes, el toque se pierde
  const yo = ++paxCuadro;
  setTimeout(() => { if (yo === paxCuadro && !paxDe) paxVisorQuieto(); }, 60);
}
(function paxVisorEnganchar() {
  const modal = document.getElementById('aero-modal');
  if (!modal) return;
  modal.addEventListener('pointerdown', paxVisorBajar);
  // En la ventana y no en el dibujo: si se rehace con el dedo puesto, el gesto sigue
  window.addEventListener('pointermove', paxVisorMover);
  window.addEventListener('pointerup', paxVisorLevantar);
  window.addEventListener('pointercancel', paxVisorLevantar);
  modal.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-pax-zoom]');
    if (b) { e.stopPropagation(); paxVisorIr(+b.dataset.paxZoom); return; }
    if (Date.now() < paxMovioHasta && e.target.closest && e.target.closest('.pax-visor')) { e.stopPropagation(); e.preventDefault(); }
  }, true);
  modal.addEventListener('wheel', e => {
    const el = e.target.closest && e.target.closest('.pax-visor'), m = paxVisorMedidas(el);
    if (!m) return;
    const c = el.getBoundingClientRect(), antes = paxVista;
    paxVisorParar();
    // Pellizco del trackpad (llega con ctrl) o Ctrl + rueda acerca; la rueda sola mueve
    paxVista = e.ctrlKey ? paxVisorAcercar(antes, m, Math.exp(-e.deltaY * .01), e.clientX - c.left, e.clientY - c.top)
      : paxVisorLimitar({ z: antes.z, x: antes.x - e.deltaX, y: antes.y - e.deltaY }, m);
    if (!e.ctrlKey && paxVista.x === antes.x && paxVista.y === antes.y) return;       // en el borde baja el panel
    e.preventDefault();
    paxVisorAplicar(true);
  }, { passive: false });
  // Cada vez que se rehace el panel, el dibujo nuevo toma la vista antes de que se vea
  const montar = () => modal.querySelectorAll('.pax-visor').forEach(el => {
    if (el.__listo || !el.clientWidth) return;
    el.__listo = true;
    paxVisorMontar(el);
    if (typeof ResizeObserver === 'function') new ResizeObserver(() => { if (!paxTocando && el.clientWidth) paxVisorMontar(el); }).observe(el);
  });
  if (typeof MutationObserver === 'function') new MutationObserver(montar).observe(modal, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
})();
// Mismos cortes que server/pasajeros.py (ESTADOS)
function paxEstadoDe(h) {
  return h < 20 ? 'Furioso' : h < 40 ? 'Molesto' : h < 55 ? 'Inquieto' : h < 70 ? 'Tranquilo' : h < 85 ? 'Contento' : 'Encantado';
}

// "María Gómez" -> "María G."
// Banderas como imagen (static/img/banderas): Windows no dibuja las banderas emoji y el
// usuario también mira desde la PC. Solo los países que tienen archivo.
const PAX_BANDERAS = { co: 'Colombia', ar: 'Argentina', mx: 'México', es: 'España', cl: 'Chile', pe: 'Perú',
  ve: 'Venezuela', ec: 'Ecuador', us: 'Estados Unidos', br: 'Brasil', fr: 'Francia', it: 'Italia',
  de: 'Alemania', nl: 'Países Bajos', ie: 'Irlanda', be: 'Bélgica', at: 'Austria', pl: 'Polonia',
  jp: 'Japón', pt: 'Portugal', gb: 'Reino Unido', ca: 'Canadá', pa: 'Panamá' };
// conNombre: el país escrito al lado (en el iPad no hay "pasar el mouse" para ver el title)
function paxBandera(pais, conNombre) {
  const iso = String(pais || '').toLowerCase();
  if (!PAX_BANDERAS[iso]) return '';
  return '<img class="pax-bandera" src="/static/img/banderas/' + iso + '.svg" alt="' + PAX_BANDERAS[iso] + '" title="' + PAX_BANDERAS[iso] + '">'
    + (conNombre ? '<span class="pax-pais">' + PAX_BANDERAS[iso] + '</span>' : '');
}
function paxCorto(nombre) {
  if (!nombre) return '';
  const partes = String(nombre).split(' ');
  return partes.length > 1 ? partes[0] + ' ' + partes[partes.length - 1].charAt(0) + '.' : nombre;
}

function paxEstrellas(n) {
  return '★★★★★'.slice(0, n) + '☆☆☆☆☆'.slice(0, 5 - n);
}

function paxEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}


// Desembarque simple en puerta tras llegada normal (bloqueado si no hay parking confirmado)
function paxHtmlDesembarque(d) {
  if (!d || d.parking_confirmado === false) return '';
  const btnResp = '<div class="pax-desembarque-resp"><button type="button" class="dsp-chip" data-cab-desembarcar="1">Desembarcar</button></div>';
  const txt = d.completado
    ? ('Desembarque completo · ' + d.inicial + ' pasajeros')
    : ('Desembarcando · ' + d.bajados + ' / ' + d.inicial + ' pasajeros');
  const pct = Math.max(0, Math.min(100, d.progreso || 0));
  const meta = d.completado ? '100%' : (pct + '%' + (d.fila_actual ? (' · Fila ' + d.fila_actual) : ''));
  return '<div class="pax-desembarque' + (d.completado ? ' listo' : '') + '"><div class="pax-desembarque-head"><span>'
    + paxEsc(txt) + '</span><small>' + paxEsc(meta) + '</small></div><i><em style="width:' + pct + '%"></em></i>'
    + (d.completado ? '' : btnResp) + '</div>';
}

// Evento raro en cabina (desmayo, crisis de pánico, pasajero conflictivo)
function paxHtmlEventoRaro(ev) {
  if (!ev) return '';
  return '<div class="pax-evento-raro' + (ev.requiere_desvio ? ' desvio' : '') + '"><small>'
    + paxEsc(ev.titulo || 'Incidente en cabina')
    + (ev.requiere_desvio ? ' · Desvío recomendado' : '') + '</small>'
    + '<p>' + paxEsc(ev.mensaje) + '</p>'
    + (ev.medico_a_bordo ? '<span class="pax-ev-med">Médico a bordo asistiendo</span>' : '')
    + '</div>';
}


// Vuelo de carga (Fase 5): el manifiesto del tramo y cómo va llegando
function paxHtmlCarga(p) {
  const c = p.carga;
  if (!c) return '<div class="aero-sec-t">Carga a bordo</div><div class="pax-vacio">Vuelo de carga: no hay pasajeros a bordo.</div>';
  if (!c.kg) return '<div class="aero-sec-t">A bordo</div><div class="pax-carga"><b>' + paxEsc(c.nombre) + '</b><span>Solo va la tripulación</span></div>';
  const t = (c.kg / 1000).toLocaleString('es', { maximumFractionDigits: 1 });
  const flags = [c.fragil ? 'frágil: cuidado con los golpes' : '', c.perecedero ? 'perecedera: no llegues tarde' : ''].filter(Boolean);
  const color = p.puntaje >= 95 ? '#4ade80' : p.puntaje >= 80 ? '#a3e635' : p.puntaje >= 60 ? '#fbbf24' : '#ef4444';
  return '<div class="aero-sec-t">Carga a bordo</div><div class="pax-carga"><b>' + paxEsc(c.nombre) + '</b><span>' + t + ' t'
    + (flags.length ? ' · ' + paxEsc(flags.join(' · ')) : '') + '</span></div>'
    + '<div class="pax-fila"><span>Estado de la carga</span><b style="color:' + color + '">' + paxEsc(p.estado_carga || '—') + '</b></div>';
}

// Estado de emergencia, alternos reales de desvío y consecuencias de accidente/incidente
function paxHtmlEmergencia(p) {
  const est = p && p.estado_emergencia;
  const cons = p && p.consecuencias;
  const alts = (p && p.alternos) || [];
  const desv = p && p.desvio;
  if ((!est || est === 'NORMAL') && !cons && !alts.length && !desv) return '';
  const etq = {
    PRECAUCION: '⚠️ Precaución en cabina',
    EMERGENCIA_ACTIVA: '🚨 Emergencia activa',
    EVACUACION_IMPACTO: '🆘 Impacto / Evacuación',
    NORMAL: '✈️ Desvío',
  }[est] || (est ? '⚠️ ' + est : desv ? '✈️ Desvío' : '⚠️ Emergencia');
  const sevCls = est === 'EVACUACION_IMPACTO' ? ' crit' : (est === 'EMERGENCIA_ACTIVA' ? ' alerta' : '');
  const ultAl = p && p.ultima_alerta;
  let h = '<div class="pax-emergencia' + sevCls + '"><small>' + paxEsc(etq) + '</small>';
  if (ultAl && ultAl.causa) {
    const accTxt = ultAl.accion === 'desviar' ? 'Evaluar desvío' : 'Manejar en cabina';
    h += '<div class="pax-alerta-motivo"><b>[' + paxEsc(ultAl.codigo || 'ALT') + ']</b> '
      + paxEsc(ultAl.causa) + ' · <small>' + paxEsc(accTxt) + '</small></div>';
  }
  if (desv && desv.destino_alterno) {
    const origTxt = desv.destino_original ? (' (antes ' + paxEsc(desv.destino_original) + ')') : '';
    h += '<div class="pax-desvio-activo">✈️ Desviando a <b>' + paxEsc(desv.destino_alterno)
      + '</b> · ' + paxEsc(desv.nombre_alterno || '') + origTxt
      + '<small> · Actualiza el destino en MSFS 2020</small></div>';
    if (paxEnElAire()) h += '<button type="button" class="vb pax-desv-volver" data-pax-desvio="volver">Volver al destino original</button>';
  }
  if (alts.length) {
    h += '<div class="pax-alternos"><span class="pax-alt-tit">Aeropuertos alternos cercanos:</span><div class="pax-alt-btns">';
    alts.forEach(a => {
      h += '<button class="dsp-btn pax-alt-btn" data-pax-desviar="' + paxEsc(a.icao) + '">'
        + '<b>' + paxEsc(a.icao) + '</b> ' + paxEsc(a.nombre)
        + ' · ' + a.distancia_nm + ' NM · ' + String(a.rumbo_deg).padStart(3, '0') + '° · ~' + a.eta_min + ' min</button>';
    });
    h += '</div></div>';
  }
  if (cons) {
    h += '<div class="pax-cons">'
      + '<span>Ilesos: <b>' + (cons.ilesos || 0) + '</b></span>'
      + '<span>Heridos leves: <b>' + (cons.heridos_leves || 0) + '</b></span>'
      + '<span>Heridos graves: <b>' + (cons.heridos_graves || 0) + '</b></span>'
      + '<span>Fallecidos: <b>' + (cons.fallecidos || 0) + '</b></span>'
      + '</div>';
  }
  return h + '</div>';
}

// Desvío por decisión del capitán (2026-12-22): antes los alternos solo salían en una
// emergencia. Dos toques (elegir y confirmar), porque cambia el destino del viaje.
const PAX_MOTIVOS_DESVIO = [['clima', 'Clima'], ['combustible', 'Combustible'], ['tecnico', 'Técnico'], ['', 'Otro']];
let paxDesv = { abierto: false, lista: null, motivo: 'clima', elegido: null };
function paxEnElAire() { return typeof lastState !== 'undefined' && !!lastState && lastState.on_ground === false; }
function paxHtmlDesvio(p) {
  if (!paxEnElAire() || !p || p.desvio || (p.alternos && p.alternos.length)) return '';
  if (!paxDesv.abierto) {
    return '<button type="button" class="vb pax-desv-abrir" data-pax-desvio="abrir">Desviar a otro aeropuerto</button>';
  }
  let h = '<div class="aero-sec pax-desv"><div class="aero-sec-t">Desviar a otro aeropuerto</div>';
  if (!paxDesv.lista) h += '<div class="hist-empty">Buscando aeropuertos cerca…</div>';
  else if (!paxDesv.lista.length) h += '<div class="hist-empty">No encontré aeropuertos cerca.</div>';
  else {
    h += '<div class="seg pax-desv-mot">' + PAX_MOTIVOS_DESVIO.map(([v, t]) =>
      '<button type="button" class="dsp-chip' + (paxDesv.motivo === v ? ' on' : '') + '" data-pax-desvio-motivo="' + v + '">' + t + '</button>').join('') + '</div>';
    h += '<div class="pax-alt-btns">' + paxDesv.lista.map(a =>
      '<button type="button" class="vb pax-alt-btn' + (paxDesv.elegido === a.icao ? ' on' : '') + '" data-pax-desvio-elegir="' + paxEsc(a.icao) + '">'
      + '<b>' + paxEsc(a.icao) + '</b> ' + paxEsc(a.nombre) + '<small>' + Math.round(a.distancia_nm) + ' NM · '
      + String(a.rumbo_deg).padStart(3, '0') + '° · ~' + a.eta_min + ' min</small></button>').join('') + '</div>';
  }
  h += '<div class="pax-desv-acc"><button type="button" class="vb" data-pax-desvio="cerrar">Cancelar</button>'
    + (paxDesv.elegido ? '<button type="button" class="vb vb-prim" data-pax-desviar="' + paxEsc(paxDesv.elegido) + '" data-motivo="'
      + paxEsc(paxDesv.motivo) + '">Desviar a ' + paxEsc(paxDesv.elegido) + '</button>' : '') + '</div>';
  return h + '</div>';
}
function paxDesvioAccion(que) {
  if (que === 'volver') return paxVolverDelDesvio();
  paxDesv = { abierto: que === 'abrir', lista: null, motivo: paxDesv.motivo, elegido: null };
  paxPintar(true);
  if (que !== 'abrir') return Promise.resolve();
  return fetch('/api/cabina/alternos').then(r => { if (!r.ok) throw 0; return r.json(); })
    .then(d => { paxDesv.lista = d.alternos || []; paxPintar(true); })
    .catch(() => { paxDesv.abierto = false; paxPintar(true); aeroAviso('Desvío', 'Sin conexión: no se cambió nada', 3500); });
}
function paxVolverDelDesvio() {
  return fetch('/api/cabina/desvio_cancelar', { method: 'POST' }).then(r => r.json()).then(r => {
    if (!r || !r.ok) { aeroAviso('Desvío', (r && r.motivo) || 'No se pudo volver al destino', 4000); return; }
    paxPedirAplicado = ++paxPedirSeq;
    paxDatos = Object.assign({}, paxDatos || {}, r.pasajeros);
    paxPintar(true);
    paxRutaDirecta(r);
    aeroAviso('Desvío cancelado', 'Seguimos a ' + r.nombre + '. Revisa también el plan en MSFS.', 5000);
  }).catch(() => aeroAviso('Desvío', 'Sin conexión: no se cambió nada', 3500));
}
// La línea del mapa sigue al destino nuevo, sin los puntos de la ruta vieja
function paxRutaDirecta(d) {
  if (d.lat == null || d.lon == null || typeof aplicarRuta !== 'function') return;
  aplicarRuta(d.icao, d.lat, d.lon, []);
}

// Servicio a bordo interactivo (Fase 1): visible en crucero en vuelos >= 40 min
function paxHtmlServicio(s) {
  if (!s) return '';
  const est = s.estado || 'NO_INICIADO';
  const etq = {
    NO_INICIADO: 'Servicio a bordo',
    OFRECIENDO_BEBIDA_SNACK: 'Sirviendo bebidas y snacks · ' + (s.progreso || 0) + '%',
    SERVICIO_COMPLETADO: 'Servicio a bordo completado',
    SUSPENDIDO_TURBULENCIA: 'Servicio suspendido por turbulencia',
  }[est] || 'Servicio a bordo';
  const btnTxt = est === 'SUSPENDIDO_TURBULENCIA' ? 'Reanudar servicio' : 'Iniciar servicio';
  const cls = est === 'SUSPENDIDO_TURBULENCIA' ? ' susp' : (est === 'SERVICIO_COMPLETADO' ? ' listo' : '');
  let h = '<div class="pax-servicio' + cls + '"><div class="pax-servicio-head"><span>🍽️ ' + paxEsc(etq) + '</span>';
  if (s.disponible) {
    h += '<button class="dsp-btn" data-pax-servicio="1">' + btnTxt + '</button>';
  } else {
    h += '<small>' + paxEsc(s.motivo || '') + '</small>';
  }
  h += '</div>';
  if (est === 'OFRECIENDO_BEBIDA_SNACK') {
    const pct = Math.max(0, Math.min(100, s.progreso || 0));
    h += '<i><em style="width:' + pct + '%"></em></i>';
  }
  return h + '</div>';
}

// ---- El panel según el momento (2026-12-21): En vuelo y Llegada ----
// En vuelo: la cabina del avión arriba y una fila con ánimo, puntaje y servicio. Sin "Lo que
// dicen" (los comentarios salen en el globito #aero-aviso) ni Ajustes (van al icono Ajustes).
function paxHtml(p) {
  if (!p) return '<div class="hist-empty">Cargando…</div>';
  // Si ya están bajando, es la llegada aunque el detector de fases todavía no lo haya dicho
  const bajando = p.desembarque && p.desembarque.activo && !p.desembarque.completado;
  return bajando || (typeof aeroMomentoActual !== 'undefined' && aeroMomentoActual === 'llegada') ? paxHtmlLlegada(p) : paxHtmlVuelo(p);
}

function paxHtmlAnimo(p) {
  return '<div class="aero-sec pax-humor"><div class="aero-sec-t">Ánimo a bordo</div><div class="pax-cifra"><b style="color:' + paxColor(p.humor) + '">'
    + paxEsc(p.estado) + (p.nervios ? ' · nerviosos' : '') + '</b></div>'
    + '<i><em style="width:' + Math.max(3, p.humor) + '%;background:' + paxColor(p.humor) + '"></em></i></div>';
}
function paxHtmlPuntaje(p) {
  return '<div class="aero-sec pax-puntaje"><div class="aero-sec-t">Puntaje del vuelo</div><div class="pax-cifra"><b>'
    + p.puntaje + ' · ' + paxEsc(p.nota) + '</b><small>Suavidad, horario y procedimientos</small></div></div>';
}

// La tarjeta de la cabina en cada momento: el ánimo de todos y dos botones. Lo demás está en su pantalla (puestos.js)
function paxHtmlCabinaSec(p) {
  if (!p.asientos) return '';
  const id = typeof parSilla === 'function' ? parSilla() : null, n = Object.keys(p.asientos).length;
  return '<div class="aero-sec pax-cabina-sec"><div class="aero-sec-t">Cabina<em>' + paxEsc(p.cabina || 'A320') + '</em></div>'
    + '<button type="button" class="pax-tira-b" data-cabina="1" aria-label="Ver la cabina">' + paxSvgTira(p) + '</button>'
    + '<div class="pax-cabina-pie"><span><b>' + n + '</b> de ' + paxTotalZonas(paxZonas(p)) + ' a bordo</span>'
    + '<button type="button" class="dsp-btn" data-cabina="1">Ver pasajeros</button>'
    + (id ? '<button type="button" class="dsp-btn dsp-prim" data-ven="' + paxEsc(id) + '">Entrar al avión</button>' : '') + '</div></div>';
}

function paxHtmlVuelo(p) {
  if (!p) return '<div class="hist-empty">Cargando…</div>';
  let h = paxHtmlEmergencia(p) + paxHtmlEventoRaro(p.evento_raro) + (typeof planHtmlVuelo === 'function' ? planHtmlVuelo() : '');
  const llegar = typeof tieHtml === 'function' ? tieHtml('llegada') : '';
  if (p.tramo_encadenado > 0 || (p.numero_tramo && p.numero_tramo >= 2)) {
    const numT = p.numero_tramo || (p.tramo_encadenado + 1);
    const fatPct = p.nivel_fatiga != null ? Math.round(Math.max(0, Math.min(1, p.nivel_fatiga)) * 100) : null;
    const prev = p.resumen_tramo_anterior;
    const propCon = p.proporcion_conexion != null ? Math.round(Math.max(0, Math.min(1, p.proporcion_conexion)) * 100) : null;
    const destPrev = prev && (prev.destino_icao || prev.destino);
    let conTxt = '';
    if (propCon != null) {
      if (propCon > 0) conTxt = ' · Conexión ' + propCon + '%';
      else if (p.categoria_ruta_previa === 'regional_terminal') conTxt = ' · Sin escala' + (destPrev ? (' en ' + paxEsc(destPrev)) : '');
    }
    const rec = (propCon == null || propCon > 0)
      ? (prev && prev.toque_duro ? ' · Recuerdan toque duro' : (prev && prev.hubo_desvio ? ' · Recuerdan desvío previo' : ''))
      : '';
    h += '<div class="pax-tramo-encadenado">🔁 Tramo encadenado #' + (p.tramo_encadenado || (numT - 1))
      + ' (Salto ' + numT + ')' + conTxt + (fatPct != null ? (' · Fatiga ' + fatPct + '%') : '') + rec + '</div>';
  }
  if (p.escala_cumplida && p.ultima_escala_min != null) {
    h += '<div class="pax-escala-badge">⏱️ Escala cumplida · +' + Math.round(p.ultima_escala_min) + ' min</div>';
  }
  if (p.especial) h += '<div class="pax-especial">' + paxEsc(p.especial.icono) + ' ' + paxEsc(p.especial.titulo)
    + ((p.especial.asientos || []).length ? ' <small>' + p.especial.asientos.length + ' ' + paxEsc(p.especial.grupo_txt || 'hinchas') + ', con borde blanco</small>' : '') + '</div>';
  if (p.modo_relax_crucero) {
    h += '<div class="pax-relax-badge">😌 Crucero relax' + (p.modo_nocturno_silencio ? ' · 🌙 Silencio nocturno' : '') + '</div>';
  }
  if (p.sin_pasajeros) {
    return h + llegar + paxHtmlDesvio(p) + '<div class="aero-2col"><div class="aero-sec">' + paxHtmlCarga(p) + '</div>' + paxHtmlPuntaje(p) + '</div>';
  }
  // Primero la cabina: antes iba debajo de la llegada y del piloto, y el avión quedaba cortado al fondo (2026-12-30)
  h += paxHtmlCabinaSec(p);
  // Cerrado es un botón más; abierto, la lista va a lo ancho
  if (paxDesv.abierto) h += paxHtmlDesvio(p);
  h += '<div class="pax-vuelo-datos">' + paxHtmlAnimo(p) + paxHtmlPuntaje(p) + paxHtmlServicio(p.servicio) + (paxDesv.abierto ? '' : paxHtmlDesvio(p))
    + (typeof asiBoton === 'function' ? asiBoton() : '') + '</div>';
  return h + llegar;
}

// Llegada: la reseña en tarjetas (lo mejor y lo peor), el desembarque con un botón normal (antes
// era gigante) y el siguiente tramo del día.
function paxHtmlLlegada(p, est) {
  if (!p) return '<div class="hist-empty">Cargando…</div>';
  est = est || (typeof dspDatos !== 'undefined' && dspDatos && dspDatos.estado) || {};
  let h = paxHtmlEmergencia(p) + paxHtmlEventoRaro(p.evento_raro) + (typeof pasHtmlNuevo === 'function' ? pasHtmlNuevo() : '') + (typeof tieHtml === 'function' ? tieHtml('llegada') : '');
  const r = p.resena;
  if (r) {
    const mot = r.motivos || [];
    const lista = arr => arr.map(m => '<div><span>' + paxEsc(m.motivo) + '</span><b class="' + (m.puntos > 0 ? 'dsp-bien' : 'dsp-mal') + '">'
      + (m.puntos > 0 ? '+' : '') + String(m.puntos).replace('.', ',') + '</b></div>').join('');
    h += '<div class="aero-sec pax-resena"><div class="pax-est">' + paxEstrellas(r.estrellas) + '</div>'
      + '<div class="pax-cifra"><b>' + r.puntaje + ' · ' + paxEsc(r.nota) + '</b></div>'
      + (r.texto ? '<p>' + paxEsc(r.texto) + '</p>' : '') + '</div>';
    if (mot.length) {
      h += '<div class="aero-2col"><div class="aero-sec pax-motivos"><div class="aero-sec-t">Lo mejor</div>'
        + (lista(mot.filter(m => m.puntos > 0)) || '<div class="pax-vacio">—</div>') + '</div>'
        + '<div class="aero-sec pax-motivos"><div class="aero-sec-t">Lo peor</div>'
        + (lista(mot.filter(m => m.puntos < 0)) || '<div class="pax-vacio">Nada</div>') + '</div></div>';
    }
  } else {
    h += '<div class="aero-2col">' + (p.sin_pasajeros ? '<div class="aero-sec">' + paxHtmlCarga(p) + '</div>' : paxHtmlAnimo(p))
      + paxHtmlPuntaje(p) + '</div><div class="pax-vacio">La reseña llega cuando estés en la puerta.</div>';
  }
  if (typeof planHtmlContra === 'function') h += planHtmlContra(est);
  // El avión se ve toda la llegada, no solo mientras desembarcan (el usuario lo extrañaba)
  if (!p.sin_pasajeros) h += paxHtmlCabinaSec(p);
  if (!p.sin_pasajeros) {
    h += paxHtmlDesembarque(p.evacuacion_activa ? null : p.desembarque)
      || '<div class="pax-desembarque-resp"><button type="button" class="dsp-chip" data-cab-desembarcar="1">Desembarcar</button></div>';
  }
  const v = est.viaje, i = est.tramo || 0, sig = v && v.tramos ? v.tramos[i] : null;
  if (typeof dspHtmlImprevisto === 'function') h += dspHtmlImprevisto(dspDatos);
  if (sig) {
    h += '<div class="aero-sec pax-siguiente"><div class="aero-sec-t">Siguiente tramo</div><div class="pax-siguiente-fila"><b>'
      + paxEsc(sig.vuelo) + ' → ' + paxEsc(sig.destino) + '</b>'
      + '<button type="button" class="dsp-btn dsp-prim" data-siguiente-tramo="1">Ver el tramo</button>'
      + (typeof dspHtmlAdelantar === 'function' ? dspHtmlAdelantar(dspDatos) : '') + '</div></div>';
  }
  // Al terminar un vuelo se puede cambiar de plan; el viaje a medias queda en pausa
  if (typeof dspHtmlOtraCosa === 'function') h += dspHtmlPausado(est) + '<div class="dsp-acciones">' + dspHtmlOtraCosa(est) + '</div>';
  return h;
}

// Ajustes de los pasajeros (icono Ajustes, #pax-ajustes): exigencia, perfil de vuelo y pines
const PAX_ORDENES_VOZ = [
  ['Pueden desembarcar', 'Abre puertas y empieza el desembarque'],
  ['Cabina vacía', 'Da por terminado el desembarque'],
  ['Cancela eso', 'Frena un desembarque recién pedido'],
  ['Cómo van los pasajeros', 'Te cuenta el ánimo y los cinturones'],
  ['Cuántos vuelos faltan', 'Te dice cómo va tu día'],
];
function paxHtmlAjustes(p) {
  p = p || {};
  let h = '';
  h += '<div class="aero-sec-t">Pasajeros</div>';
  h += '<div class="dsp-tiempo pax-modos"><span>Exigencia</span><div class="seg">';
  PAX_MODOS.forEach(([v, txt]) => {
    const auto = v === 'auto' && p.modo === 'auto' ? ' (' + (PAX_MODOS.find(m => m[0] === p.modo_efectivo) || [0, ''])[1] + ')' : '';
    h += '<button type="button" class="dsp-chip' + (p.modo === v ? ' on' : '') + '" data-pax-modo="' + v + '">' + txt + auto + '</button>';
  });
  h += '</div></div>';
  const pv = p.perfil_vuelo === 'casual_hermano' ? 'casual_hermano' : 'carrera';
  h += '<div class="dsp-tiempo pax-perfil-vuelo"><span>Perfil de vuelo</span><div class="seg">'
    + '<button type="button" class="dsp-chip' + (pv === 'carrera' ? ' on' : '') + '" data-pax-perfil="carrera">Carrera</button>'
    + '<button type="button" class="dsp-chip' + (pv === 'casual_hermano' ? ' on' : '') + '" data-pax-perfil="casual_hermano">Casual / Hermano</button>'
    + '</div></div>';
  h += '<div class="cab-sw pax-pines"><div><b>Pines en el mapa</b><span>Marca dónde dijeron cada cosa los pasajeros y la tripulación. '
    + 'Tócalos para leerlos.</span></div>'
    + '<button type="button" class="cab-toggle' + (aeroPines ? ' on' : '') + '" data-pax-pines="1" title="Prender o apagar los pines"><i></i></button></div>';
  // Las órdenes por voz ya funcionaban, pero nada decía cuáles eran (comandos_voz.txt)
  h += '<div class="aero-sec-t" style="margin-top:14px">Órdenes con el micrófono</div><div class="pax-voz-ay">'
    + PAX_ORDENES_VOZ.map(([f, q]) => '<div><b>«' + f + '»</b><span>' + q + '</span></div>').join('')
    + '</div><small class="pax-voz-nota">Lo demás que digas lo oyen los pasajeros como anuncio del capitán.</small>';
  return h;
}

// ---- DOM ----
function paxPintarAjustes() {
  const aj = document.getElementById('pax-ajustes');
  if (aj) aj.innerHTML = paxHtmlAjustes(paxDatos);
}
function paxPintar(forzar) {
  if (dspPestana === 'anuncios') paxPintarAjustes();
  const body = document.getElementById('pax-body');
  if (body && aeroAbierto() && dspPestana === 'pasajeros') {
    // Cada 2,5 s llegan datos nuevos, pero casi siempre sale igual, y rehacerlo cortaba el toque. Solo si
    // cambió algo (o si otro pintó encima de #pax-body mientras tanto).
    const html = paxHtml(paxDatos);
    if (forzar || body.__paxHtml !== html || !body.firstElementChild || body.firstElementChild !== body.__paxNodo) {
      body.innerHTML = html;
      body.__paxHtml = html; body.__paxNodo = body.firstElementChild;
    }
  }
  paxPintarResto();
}
// Lo que se actualiza siempre, se haya rehecho o no la cabina del panel
function paxPintarResto() {
  paxPintarCabinaAntes();
  if (typeof pstPintar === 'function') pstPintar();
  const punto = document.getElementById('pax-punto');
  if (punto && paxDatos) {
    punto.style.background = paxDatos.sin_pasajeros ? 'transparent' : paxColor(paxDatos.humor);
  }
}

// En "Antes de salir" la cabina vive dentro de #desp-body (la pinta despacho.js): se
// refresca solo ese recuadro, para ver el embarque sin rehacer el resto del panel.
function paxPintarCabinaAntes() {
  const db = document.getElementById('desp-body');
  if (!db || !paxDatos || !aeroAbierto() || dspPestana !== 'viaje') return;
  const sec = db.querySelector('.pax-cabina-sec');
  if (!sec) return;
  const html = paxDatos.sin_pasajeros ? '' : paxHtmlCabinaSec(paxDatos);
  if (sec.__paxHtml === html) return;          // igual que la que ya está: no se toca
  const tmp = document.createElement('div');
  tmp.innerHTML = html;
  const nueva = tmp.firstElementChild;
  if (nueva) nueva.__paxHtml = html;
  if (nueva) sec.replaceWith(nueva); else sec.remove();
}

function paxProcesarDatos(p) {
  if (!p) return;
  if (typeof cabModoNocturno !== 'undefined') cabModoNocturno = !!p.modo_nocturno_silencio;
  const previos = (paxDatos && paxDatos.todos) || [];
  if (paxUltimoCom == null) {
    p.todos = p.comentarios;                 // al cargar: la lista sí, los avisos no
  } else {
    if (p.ultimo_comentario < paxUltimoCom) { p.todos = p.comentarios; }   // reinició el server
    else p.todos = previos.concat(p.comentarios).slice(-20);
    p.comentarios.forEach(c => {
      const quien = c.responde_a
        ? ((c.asiento || 'Pasajero') + ' → ' + c.responde_a)
        : (c.nombre ? paxCorto(c.nombre) + ' · ' + c.asiento : c.asiento ? 'Pasajero del ' + c.asiento : 'Pasajeros')
          + (!c.responde_a && c.pais && PAX_BANDERAS[String(c.pais).toLowerCase()] ? ' · ' + PAX_BANDERAS[String(c.pais).toLowerCase()] : '');
      const clave = String(c.clave || '');
      const esEsp = clave.indexOf('esp_') === 0;
      const esEmerg = clave.indexOf('emerg_') === 0;
      const esVoz = clave.indexOf('voz_') === 0 || clave.indexOf('pide_') === 0;
      if (typeof cabEncolarReaccion === 'function') {
        const cue = esEmerg
          ? (clave === 'emerg_toque_duro' ? 'alerta' : 'panico')
          : null;
        cabEncolarReaccion({
          turno_id: c.id != null ? ('com_' + c.id) : null,
          titulo: quien + (clave.indexOf('pide_') === 0 ? ' · te pregunta' : ''), texto: '«' + c.texto + '»', asiento: c.asiento,
          personalidad: (p.perfiles && c.asiento) ? p.perfiles[c.asiento] : null,
          genero: (p.generos && c.asiento) ? p.generos[c.asiento] : null,
          tono: c.tono, prioridad: esVoz ? 2 : (esEmerg ? 1 : (esEsp ? 0 : 1)), cue,
        });
      } else {
        aeroAviso(quien, '«' + c.texto + '»', 6000);
      }
      aeroPin(c.tono === 'bien' ? 'bien' : 'mal', c.texto);
    });
  }
  paxUltimoCom = p.ultimo_comentario;
  // Alguien espera que le contestes: el micrófono respira hasta que hables o se le pase
  const mic = document.getElementById('aero-mic-btn');
  if (mic) mic.classList.toggle('te-hablan', !!p.peticion);
  if (p.resena) {
    const clave = p.resena.puntaje + '/' + p.resena.humor + '/' + p.resena.estrellas;
    if (paxResenaVista !== null && paxResenaVista !== clave) {
      aeroAviso('Reseña del vuelo', paxEstrellas(p.resena.estrellas) + ' · ' + p.resena.nota, 10000);
    }
    paxResenaVista = clave;
  } else if (paxResenaVista === null) {
    paxResenaVista = '';
  }
  if (paxDatos && paxDatos.vuelo_n !== p.vuelo_n) paxAsiento = null;   // otro vuelo, otra gente
  if (paxDatos && paxDatos.cabina !== p.cabina && !paxTocando) paxVista = { z: 1, x: 0, y: 0 };       // otro avión: desde la nariz
  if (p.perfil_vuelo && typeof bentoSincronizarPerfil === 'function'
      && typeof bentoEstado !== 'undefined' && bentoEstado && bentoEstado.perfil !== p.perfil_vuelo) {
    bentoSincronizarPerfil(p.perfil_vuelo, { sinRecargar: false });
  }
  // La forma del avión se pide solo cuando cambia la cabina (otro avión), no en cada vuelta
  if (!p.sin_pasajeros && p.cabina && p.cabina !== paxPlanoDe) paxPedirPlano(p.cabina);
  paxDatos = p;
  paxPintar();
}

let paxPedirSeq = 0;
let paxPedirAplicado = 0;
function paxPedir() {
  const seq = ++paxPedirSeq;
  const url = '/api/cabina?desde=999999999' + (paxUltimoCom == null ? '' : '&desde_com=' + paxUltimoCom);
  fetch(url).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) return null;
    return r.json();
  }).then(d => {
    if (!d || !d.pasajeros) return;
    if (seq < paxPedirAplicado) return;   // descarta respuesta vieja fuera de orden
    paxPedirAplicado = seq;
    paxProcesarDatos(d.pasajeros);
  }).catch(() => {});
}

function paxModo(modo) {
  return fetch('/api/cabina/modo', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ modo }) }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) throw new Error('HTTP');
    return r.json();
  }).then(d => {
    if (d && d.ok && paxDatos) { Object.assign(paxDatos, { modo: d.pasajeros.modo, modo_efectivo: d.pasajeros.modo_efectivo }); paxPintar(); }
    return d;
  }).catch(() => {
    if (typeof aeroAviso === 'function') aeroAviso('Pasajeros', 'Sin conexión; no cambió el modo.', 3000);
    return null;
  });
}

function paxCambiarPerfilVuelo(perfil) {
  const pv = String(perfil || '').trim().toLowerCase();
  if (pv !== 'carrera' && pv !== 'casual_hermano') return Promise.resolve({ ok: false, motivo: 'Perfil inválido' });
  return fetch('/api/cabina/perfil_vuelo', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ perfil: pv }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo cambiar el perfil.' }))
        : { ok: false, motivo: 'No se pudo cambiar el perfil.' };
    }
    return r.json();
  }).then(d => {
    if (!d || !d.ok) {
      if (typeof aeroAviso === 'function') aeroAviso('Perfil de vuelo', (d && d.motivo) || 'No se pudo cambiar', 3500);
      return d || { ok: false };
    }
    const pvFinal = d.perfil_vuelo || pv;
    if (paxDatos) {
      paxDatos.perfil_vuelo = pvFinal;
      paxPintar();
    }
    if (typeof bentoSincronizarPerfil === 'function') {
      bentoSincronizarPerfil(pvFinal);
    }
    return d;
  }).catch(() => {
    if (typeof aeroAviso === 'function') aeroAviso('Perfil de vuelo', 'Sin conexión; el perfil no cambió.', 3500);
    return { ok: false, motivo: 'Sin conexión' };
  });
}

function paxDesviarAlterno(icao, motivo) {
  const cod = String(icao || '').trim().toUpperCase();
  if (!cod) return Promise.resolve({ ok: false, motivo: 'Indica un alterno.' });
  return fetch('/api/cabina/desviar', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(motivo ? { icao: cod, motivo } : { icao: cod }),
  }).then(r => {
    if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
      return r && typeof r.json === 'function'
        ? r.json().catch(() => ({ ok: false, motivo: 'No se pudo desviar.' }))
        : { ok: false, motivo: 'No se pudo desviar.' };
    }
    return r.json();
  }).then(r => {
    if (!r || !r.ok) {
      if (typeof aeroAviso === 'function') aeroAviso('Desvío', (r && r.motivo) || 'No se pudo desviar', 4000);
      return r || { ok: false };
    }
    paxDesv = { abierto: false, lista: null, motivo: 'clima', elegido: null };
    paxRutaDirecta(r);
    if (r.pasajeros) {
      paxPedirAplicado = ++paxPedirSeq;
      paxDatos = Object.assign({}, paxDatos || {}, r.pasajeros);
      paxPintar();
    }
    if (r.aviso_plan && typeof aeroAviso === 'function') {
      aeroAviso('Desvío · MSFS', r.aviso_plan, 5500);
    }
    if (r.reaccion && r.reaccion.texto && typeof cabEncolarReaccion === 'function') {
      cabEncolarReaccion({
        turno_id: r.reaccion.id != null ? ('com_' + r.reaccion.id) : null,
        titulo: 'Desvío · ' + r.icao, texto: '«' + r.reaccion.texto + '»',
        asiento: r.reaccion.asiento, tono: 'mal', prioridad: 2, cue: 'alerta',
      });
    }
    return r;
  }).catch(() => {
    if (typeof aeroAviso === 'function') aeroAviso('Desvío', 'Sin conexión; el destino no cambió.', 4000);
    return { ok: false, motivo: 'Sin conexión' };
  });
}

(function paxEnganchar() {
  const body = document.getElementById('pax-body');
  if (!body) return;
  document.addEventListener('aero-pestana', e => { if (e.detail === 'pasajeros') { paxPintar(); paxPedir(); } });
  const alTocar = e => {
    if (e.target.closest && e.target.closest('[data-siguiente-tramo]')) { aeroPestana('viaje'); return; }
    const m = e.target.closest && e.target.closest('[data-pax-modo]');
    if (m) paxModo(m.dataset.paxModo);
    const pvBtn = e.target.closest && e.target.closest('[data-pax-perfil]');
    if (pvBtn) { paxCambiarPerfilVuelo(pvBtn.dataset.paxPerfil); return; }
    if (e.target.closest && e.target.closest('[data-cab-desembarcar]')) {
      if (typeof cabForzarDesembarque === 'function') cabForzarDesembarque();
      return;
    }
    const desvBtn = e.target.closest && e.target.closest('[data-pax-desvio],[data-pax-desvio-elegir],[data-pax-desvio-motivo]');
    if (desvBtn) {
      const d = desvBtn.dataset;
      if (d.paxDesvio) { paxDesvioAccion(d.paxDesvio); return; }
      if (d.paxDesvioElegir) paxDesv.elegido = d.paxDesvioElegir; else paxDesv.motivo = d.paxDesvioMotivo;
      paxPintar(true);
      return;
    }
    const altBtn = e.target.closest && e.target.closest('[data-pax-desviar]');
    if (altBtn) {
      if (altBtn.disabled) return;
      altBtn.disabled = true;
      paxDesviarAlterno(altBtn.dataset.paxDesviar, altBtn.dataset.motivo).finally(() => { altBtn.disabled = false; });
      return;
    }
    const srvBtn = e.target.closest && e.target.closest('[data-pax-servicio]');
    if (srvBtn) {
      if (srvBtn.disabled) return;
      srvBtn.disabled = true;
      fetch('/api/cabina/servicio', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
        .then(r => {
          if (!r || (typeof r.ok === 'boolean' && !r.ok)) {
            return r && typeof r.json === 'function' ? r.json().catch(() => ({ ok: false, motivo: 'No disponible' })) : { ok: false, motivo: 'No disponible' };
          }
          return r.json();
        }).then(r => {
          if (r && r.pasajeros) { paxPedirAplicado = ++paxPedirSeq; paxDatos = Object.assign({}, paxDatos || {}, r.pasajeros); paxPintar(); }
          if (!r || !r.ok) { if (typeof aeroAviso === 'function') aeroAviso('Servicio a bordo', (r && r.motivo) || 'No disponible'); return; }
          if (r.reacciones && r.reacciones.length && typeof cabEncolarReaccion === 'function') {
            r.reacciones.forEach(c => {
              const titulo = c.responde_a ? ((c.asiento || 'Pasajero') + ' → ' + c.responde_a) : ('Asiento ' + (c.asiento || ''));
              cabEncolarReaccion({ turno_id: c.id != null ? ('com_' + c.id) : null, titulo, texto: '«' + c.texto + '»', asiento: c.asiento, personalidad: c.perfil || null, tono: c.tono, prioridad: 1 });
            });
          }
        }).catch(() => {
          if (typeof aeroAviso === 'function') aeroAviso('Servicio a bordo', 'Sin conexión; no se pudo iniciar el servicio.', 3500);
        }).finally(() => { srvBtn.disabled = false; });
      return;
    }
    if (e.target.closest && e.target.closest('[data-pax-pines]')) {
      aeroPines = !aeroPines;
      try { localStorage.setItem('aero.pines', aeroPines ? '1' : '0'); } catch (err) {}
      if (!aeroPines) aeroQuitarPines();
      paxPintar();
    }
  };
  body.addEventListener('click', alTocar);
  // Los ajustes de los pasajeros viven en el icono Ajustes (#pax-ajustes, dentro de #cab-body)
  const aj = document.getElementById('pax-ajustes');
  if (aj) aj.addEventListener('click', alTocar);
  document.addEventListener('aero-pestana', e => { if (e.detail === 'anuncios') paxPintarAjustes(); });
  paxPedir();
  // Si cabTimer ya está consultando /api/cabina (con pasajeros incluidos), evita el segundo polling duplicado
  setInterval(() => { if (typeof cabTimer === 'undefined' || !cabTimer) paxPedir(); }, 3500);
})();
