// Pasaporte del piloto (icono del modo aerolínea, #aero-p-pasaporte): sellos de los aeropuertos
// donde aterrizó y los países en un globo que se gira con el dedo. Datos de /api/pasaporte.
//
// El globo se dibuja a mano en un canvas y no con otro mapa de Mapbox: un segundo mapa WebGL
// abierto a la vez que el principal pesa demasiado en el iPad. El contorno de los países
// (Natural Earth, 110m) se baja una sola vez y solo al abrir el pasaporte.
const PAS_MUNDO_URL = 'https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/countries-110m.json';
let pasDatos = null;
let pasError = '';
let pasFiltro = null;        // país elegido (ISO de dos letras) o null = todos
let pasMundo = null;         // [{iso, anillos:[[[lon,lat]...]]}]
let pasGiro = { lon: -72, lat: 12 };
let pasAnim = 0;
let pasNuevo = null;         // sello recién ganado, para la Llegada
const PAS_TINTAS = ['#1d4e89', '#1b6e45', '#8a2b3a', '#5b3a8c', '#8a5a12', '#1f6f78', '#7a2f66'];

// El mapa trae los países con el número ISO y OurAirports con las dos letras
const PAS_ISO = (() => {
  const t = '004AF008AL010AQ012DZ024AO031AZ032AR036AU040AT044BS050BD051AM056BE064BT068BO070BA072BW076BR084BZ090SB096BN100BG'
    + '104MM108BI112BY116KH120CM124CA140CF144LK148TD152CL156CN158TW170CO178CG180CD188CR191HR192CU196CY203CZ204BJ208DK214DO'
    + '218EC222SV226GQ231ET232ER233EE238FK242FJ246FI250FR260TF262DJ266GA268GE270GM275PS276DE288GH300GR304GL320GT324GN328GY'
    + '332HT340HN348HU352IS356IN360ID364IR368IQ372IE376IL380IT384CI388JM392JP398KZ400JO404KE408KP410KR414KW417KG418LA422LB'
    + '426LS428LV430LR434LY440LT442LU450MG454MW458MY466ML478MR484MX496MN498MD499ME504MA508MZ512OM516NA524NP528NL540NC548VU'
    + '554NZ558NI562NE566NG578NO586PK591PA598PG600PY604PE608PH616PL620PT624GW626TL630PR634QA642RO643RU646RW682SA686SN688RS'
    + '694SL703SK704VN705SI706SO710ZA716ZW724ES728SS729SD732EH740SR748SZ752SE756CH760SY762TJ764TH768TG780TT784AE788TN792TR'
    + '795TM800UG804UA807MK818EG826GB834TZ840US854BF858UY860UZ862VE887YE894ZM';
  const m = {};
  for (let i = 0; i < t.length; i += 5) m[t.slice(i, i + 3)] = t.slice(i + 3, i + 5);
  return m;
})();

function pasPais(iso) {
  try { return new Intl.DisplayNames(['es'], { type: 'region' }).of(iso) || iso; } catch (e) { return iso; }
}
function pasFecha(t) {
  return t ? new Date(t * 1000).toLocaleDateString('es-CO', { day: 'numeric', month: 'short', year: 'numeric' }).replace(/ de /g, ' ').replace('.', '') : '';
}
function pasTinta(iso) {
  return PAS_TINTAS[iso ? (iso.charCodeAt(0) * 7 + iso.charCodeAt(1)) % PAS_TINTAS.length : 0];
}
function pasPaises(sellos) {
  const n = {};
  sellos.forEach(s => { if (s.pais) n[s.pais] = (n[s.pais] || 0) + 1; });
  return Object.keys(n).map(iso => ({ iso, n: n[iso] })).sort((a, b) => b.n - a.n || pasPais(a.iso).localeCompare(pasPais(b.iso)));
}

// ---- Contorno de los países ----
// TopoJSON -> anillos de [lon, lat]. Cada arco va en diferencias enteras; un índice negativo
// es el mismo arco al revés.
function pasLeerMundo(topo) {
  const [ex, ey] = topo.transform.scale, [dx, dy] = topo.transform.translate;
  const arcos = topo.arcs.map(a => { let x = 0, y = 0; return a.map(p => { x += p[0]; y += p[1]; return [x * ex + dx, y * ey + dy]; }); });
  const anillo = idx => {
    let r = [];
    idx.forEach(i => { const a = i < 0 ? arcos[~i].slice().reverse() : arcos[i]; r = r.concat(r.length ? a.slice(1) : a); });
    return r;
  };
  return topo.objects.countries.geometries.map(g => ({
    iso: PAS_ISO[String(g.id).padStart(3, '0')] || null,
    anillos: (g.type === 'Polygon' ? [g.arcs] : g.type === 'MultiPolygon' ? g.arcs : []).reduce((t, pol) => t.concat(pol.map(anillo)), []),
  }));
}

// Proyección de globo: [x, y, visible] en radios desde el centro
function pasProyectar(lon, lat, giro) {
  const k = Math.PI / 180, l = (lon - giro.lon) * k, f = lat * k, f0 = giro.lat * k;
  const cosc = Math.sin(f0) * Math.sin(f) + Math.cos(f0) * Math.cos(f) * Math.cos(l);
  return [Math.cos(f) * Math.sin(l), -(Math.cos(f0) * Math.sin(f) - Math.sin(f0) * Math.cos(f) * Math.cos(l)), cosc >= 0];
}

function pasDibujar() {
  const c = document.getElementById('pas-globo');
  if (!c || !c.getContext || !pasDatos) return;
  const lado = c.clientWidth || 320, dpr = Math.min(2, window.devicePixelRatio || 1);
  if (c.width !== Math.round(lado * dpr)) { c.width = c.height = Math.round(lado * dpr); }
  const g = c.getContext('2d'), R = lado / 2 - 4;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, lado, lado);
  g.translate(lado / 2, lado / 2);
  g.beginPath(); g.arc(0, 0, R, 0, 7); g.fillStyle = '#0d2f4f'; g.fill();
  g.save(); g.clip();
  const visto = {};
  pasDatos.sellos.forEach(s => { if (s.pais) visto[s.pais] = true; });
  (pasMundo || []).forEach(p => {
    g.beginPath();
    let algo = false;
    p.anillos.forEach(an => {
      const q = an.map(pt => pasProyectar(pt[0], pt[1], pasGiro));
      if (!q.some(x => x[2])) return;
      algo = true;
      q.forEach((x, i) => {
        // Lo que queda detrás del globo se pega al borde, para que el relleno no lo cruce
        const m = x[2] ? 1 : 1 / (Math.hypot(x[0], x[1]) || 1);
        if (i) g.lineTo(x[0] * m * R, x[1] * m * R); else g.moveTo(x[0] * m * R, x[1] * m * R);
      });
      g.closePath();
    });
    if (!algo) return;
    g.fillStyle = visto[p.iso] ? (pasFiltro && pasFiltro !== p.iso ? '#a8842c' : '#fbbf24') : '#3d5a56';
    g.fill('evenodd');
    g.lineWidth = 0.6; g.strokeStyle = '#0d2f4f'; g.stroke();
  });
  g.restore();
  g.beginPath(); g.arc(0, 0, R, 0, 7); g.lineWidth = 1; g.strokeStyle = 'rgba(255,255,255,0.35)'; g.stroke();
  pasDatos.sellos.forEach(s => {
    if (s.lat == null || s.lon == null) return;
    const q = pasProyectar(s.lon, s.lat, pasGiro);
    if (!q[2]) return;
    g.beginPath(); g.arc(q[0] * R, q[1] * R, 3.4, 0, 7);
    g.fillStyle = '#fff'; g.fill(); g.lineWidth = 1.2; g.strokeStyle = '#1a1204'; g.stroke();
  });
}

// Gira hasta un punto por el lado corto
function pasIrA(lon, lat) {
  const a = Object.assign({}, pasGiro), dl = ((lon - a.lon + 540) % 360) - 180, t0 = performance.now(), id = ++pasAnim;
  const paso = () => {
    if (id !== pasAnim) return;
    const k = Math.min(1, (performance.now() - t0) / 600), e = 1 - Math.pow(1 - k, 3);
    pasGiro = { lon: a.lon + dl * e, lat: a.lat + (lat - a.lat) * e };
    pasDibujar();
    if (k < 1) requestAnimationFrame(paso);
  };
  paso();
}

// ---- Panel ----
function pasHtmlSello(s, i) {
  return '<div class="pas-sello' + (i % 3 === 1 ? ' o' : '') + (s.duro ? ' duro' : '') + '" style="--c:' + pasTinta(s.pais)
    + ';--r:' + [-4, 3, 2, -2, 5, -3][i % 6] + 'deg"><span>' + dspEsc(s.ciudad) + '</span><b>' + dspEsc(s.icao) + '</b><small>'
    + dspEsc(pasFecha(s.primera)) + (s.veces > 1 ? ' · ' + s.veces + ' veces' : '') + '</small><small>'
    + Math.round(s.mejor_fpm) + ' ft/min</small>' + (s.duro ? '<em>Aterrizaje duro</em>' : '') + '</div>';
}
function pasHtmlHoja(d) {
  return d.sellos.filter(s => !pasFiltro || s.pais === pasFiltro).map(pasHtmlSello).join('');
}
function pasHtmlPaises(d) {
  return pasPaises(d.sellos).map(p => '<button type="button" class="dsp-chip' + (pasFiltro === p.iso ? ' on' : '') + '" aria-pressed="'
    + (pasFiltro === p.iso) + '" data-pas-pais="' + dspEsc(p.iso) + '">' + dspEsc(pasPais(p.iso)) + ' ' + p.n + '</button>').join('');
}
function pasHtml(d, error) {
  if (!d) return '<div class="hist-empty">' + dspEsc(error || 'Cargando…') + '</div>';
  if (!d.sellos.length) {
    return '<div class="aero-sec"><b>Tu pasaporte está en blanco</b><p class="pas-vacio">Aterriza en cualquier aeropuerto y aquí queda tu primer sello.</p></div>';
  }
  const cifra = (n, t) => '<div class="aero-sec"><b>' + dspEsc(n) + '</b><span>' + t + '</span></div>';
  const pl = (n, uno, mas) => (n === 1 ? uno : mas);
  return '<div class="pas-num">' + cifra(d.sellos.length, pl(d.sellos.length, 'aeropuerto', 'aeropuertos')) + cifra(d.paises, pl(d.paises, 'país', 'países'))
    + cifra(d.continentes, pl(d.continentes, 'continente', 'continentes')) + cifra(d.sellos[0].ciudad, 'último sello') + '</div>'
    + '<div class="pas-dos"><div><canvas id="pas-globo" role="img" aria-label="Globo con los países donde aterrizaste"></canvas>'
    + '<div class="pas-paises" id="pas-paises">' + pasHtmlPaises(d) + '</div></div><div class="pas-hoja" id="pas-hoja">' + pasHtmlHoja(d) + '</div></div>';
}
function pasPintar() {
  const el = document.getElementById('aero-p-pasaporte');
  if (!el) return;
  el.innerHTML = pasHtml(pasDatos, pasError);
  pasDibujar();
}

function pasCargar() {
  return fetch('/api/pasaporte').then(r => (r.ok ? r.json() : Promise.reject(new Error('servidor'))));
}
function pasAbrir() {
  pasPintar();
  pasCargar().then(d => { pasDatos = d; pasError = ''; if (pasFiltro && !d.sellos.some(s => s.pais === pasFiltro)) pasFiltro = null; pasPintar(); })
    .catch(() => { pasError = 'No se pudo abrir el pasaporte. Revisa la conexión con la app.'; if (!pasDatos) pasPintar(); });
  if (!pasMundo) {
    // Sin internet queda el globo con los puntos, sin los países
    fetch(PAS_MUNDO_URL).then(r => r.json()).then(t => { pasMundo = pasLeerMundo(t); pasDibujar(); }).catch(() => {});
  }
}

// ---- Sello recién ganado: lo llama avisarGuardado (tools-ui.js) al archivar el vuelo ----
function pasRevisar() {
  return pasCargar().then(d => {
    pasDatos = d;
    pasNuevo = d.nuevo || null;
    if (pasNuevo) aeroAviso('Sello nuevo', pasNuevo.ciudad + (pasNuevo.pais_nuevo ? ' · primer sello de ' + pasPais(pasNuevo.pais) : ''), 8000);
  }).catch(() => {});
}
function pasHtmlNuevo() {
  if (!pasNuevo || !pasDatos) return '';
  const s = pasDatos.sellos.find(x => x.icao === pasNuevo.icao);
  if (!s) return '';
  return '<button type="button" class="aero-sec pas-nuevo" data-acc="pestana" data-p="pasaporte">' + pasHtmlSello(s, 0) + '<span><b>Sello nuevo en tu pasaporte</b>'
    + dspEsc(pasNuevo.pais_nuevo ? 'Primera vez que aterrizas en ' + pasPais(s.pais) + '.' : 'Primera vez que aterrizas en ' + s.ciudad + '.') + '</span></button>';
}

(function pasEnganchar() {
  const el = document.getElementById('aero-p-pasaporte');
  if (!el) return;
  document.addEventListener('aero-pestana', e => { if (e.detail === 'pasaporte') pasAbrir(); });
  // Vuelo nuevo en marcha: el sello de la llegada anterior ya no es noticia
  document.addEventListener('aero-momento', e => { if (e.detail === 'vuelo') pasNuevo = null; });
  el.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-pas-pais]');
    if (!b || !pasDatos) return;
    pasFiltro = pasFiltro === b.dataset.pasPais ? null : b.dataset.pasPais;
    document.getElementById('pas-paises').innerHTML = pasHtmlPaises(pasDatos);
    const h = document.getElementById('pas-hoja');
    h.innerHTML = pasHtmlHoja(pasDatos);
    h.scrollTop = 0;
    const s = pasFiltro && pasDatos.sellos.find(x => x.pais === pasFiltro && x.lat != null);
    if (s) pasIrA(s.lon, s.lat); else pasDibujar();
  });
  let dedo = null;
  el.addEventListener('pointerdown', e => {
    if (e.target.id !== 'pas-globo') return;
    pasAnim += 1;
    dedo = { id: e.pointerId, x: e.clientX, y: e.clientY };
    try { e.target.setPointerCapture(e.pointerId); } catch (err) {}
  });
  el.addEventListener('pointermove', e => {
    if (!dedo || e.pointerId !== dedo.id) return;
    pasGiro = { lon: pasGiro.lon - (e.clientX - dedo.x) * 0.4, lat: Math.max(-80, Math.min(80, pasGiro.lat + (e.clientY - dedo.y) * 0.4)) };
    dedo.x = e.clientX; dedo.y = e.clientY;
    requestAnimationFrame(pasDibujar);
  });
  const soltar = () => { dedo = null; };
  el.addEventListener('pointerup', soltar);
  el.addEventListener('pointercancel', soltar);
})();
