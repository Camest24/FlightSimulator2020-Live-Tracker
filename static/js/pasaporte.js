// Pasaporte del piloto (icono del modo aerolínea, #aero-p-pasaporte): sellos de los aeropuertos
// donde aterrizó y los países en un globo: un dedo lo gira, dos lo acercan y un toque en un país
// visitado muestra sus ciudades. Datos de /api/pasaporte.
//
// El globo se dibuja a mano en un canvas y no con otro mapa de Mapbox: un segundo mapa WebGL
// abierto a la vez que el principal pesa demasiado en el iPad. El contorno de los países
// (Natural Earth, 110m) se baja una sola vez y solo al abrir el pasaporte; el detallado (50m), la
// primera vez que se acerca, porque de cerca el otro se ve de palo y no trae las islas chicas.
const PAS_MUNDO_URL = 'https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/countries-110m.json';
const PAS_DETALLE_URL = 'https://cdn.jsdelivr.net/npm/world-atlas@2.0.2/countries-50m.json';
const PAS_ZOOM_MAX = 14;
let pasDatos = null;
let pasError = '';
let pasFiltro = null;        // país elegido (ISO de dos letras) o null = todos
let pasMundo = null;         // [{iso, anillos:[[[lon,lat]...]], cajas}]
let pasDetalle = null;       // lo mismo, del mapa detallado
let pasPidiendo = false;
let pasGiro = { lon: -72, lat: 12, z: 1 };
let pasCuadro = 0;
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
  return topo.objects.countries.geometries.map(g => {
    const anillos = (g.type === 'Polygon' ? [g.arcs] : g.type === 'MultiPolygon' ? g.arcs : []).reduce((t, pol) => t.concat(pol.map(anillo)), []);
    return { iso: PAS_ISO[String(g.id).padStart(3, '0')] || null, anillos, cajas: anillos.map(pasCaja) };
  });
}
// Centro de un anillo y cuántos grados abarca desde ahí: para saltarse lo que no se ve de cerca
function pasCaja(an) {
  let a = 180, b = -180, c = 90, d = -90;
  an.forEach(p => { a = Math.min(a, p[0]); b = Math.max(b, p[0]); c = Math.min(c, p[1]); d = Math.max(d, p[1]); });
  const lon = (a + b) / 2, lat = (c + d) / 2;
  return { lon, lat, radio: an.reduce((m, p) => Math.max(m, pasGrados(lon, lat, p[0], p[1])), 0) };
}
function pasGrados(lon1, lat1, lon2, lat2) {
  const k = Math.PI / 180, s = Math.sin((lat2 - lat1) * k / 2), t = Math.sin((lon2 - lon1) * k / 2);
  return 2 * Math.asin(Math.min(1, Math.sqrt(s * s + Math.cos(lat1 * k) * Math.cos(lat2 * k) * t * t))) / k;
}

// Proyección de globo: [x, y, visible] en radios desde el centro
function pasProyectar(lon, lat, giro) {
  const k = Math.PI / 180, l = (lon - giro.lon) * k, f = lat * k, f0 = giro.lat * k;
  const cosc = Math.sin(f0) * Math.sin(f) + Math.cos(f0) * Math.cos(f) * Math.cos(l);
  return [Math.cos(f) * Math.sin(l), -(Math.cos(f0) * Math.sin(f) - Math.sin(f0) * Math.cos(f) * Math.cos(l)), cosc >= 0];
}

// Al revés: de un punto del globo (en radios) a [lon, lat], o null si cae fuera
function pasDesproyectar(x, y, giro) {
  const ro = Math.hypot(x, y), k = Math.PI / 180, f0 = giro.lat * k;
  if (ro > 1) return null;
  if (ro < 1e-9) return [giro.lon, giro.lat];
  const c = Math.asin(ro), lat = Math.asin(Math.cos(c) * Math.sin(f0) - y * Math.sin(c) * Math.cos(f0) / ro);
  const lon = giro.lon + Math.atan2(x * Math.sin(c), ro * Math.cos(f0) * Math.cos(c) + y * Math.sin(f0) * Math.sin(c)) / k;
  return [((lon + 540) % 360 + 360) % 360 - 180, lat / k];
}
function pasDentro(lon, lat, anillos) {
  let d = false;
  anillos.forEach(an => {
    for (let i = 0, j = an.length - 1; i < an.length; j = i++) {
      const a = an[i], b = an[j];
      if ((a[1] > lat) !== (b[1] > lat) && lon < (b[0] - a[0]) * (lat - a[1]) / (b[1] - a[1]) + a[0]) d = !d;
    }
  });
  return d;
}
// País tocado (x, y en píxeles desde el centro). Primero los aeropuertos: a una isla chica no
// se le atina con el dedo
function pasTocado(x, y, R) {
  const e = R * pasGiro.z;
  let mejor = null, dist = 18;
  pasDatos.sellos.forEach(s => {
    if (s.lat == null || s.lon == null || !s.pais) return;
    const q = pasProyectar(s.lon, s.lat, pasGiro), d = Math.hypot(q[0] * e - x, q[1] * e - y);
    if (q[2] && d < dist) { dist = d; mejor = s.pais; }
  });
  if (mejor) return mejor;
  const ll = pasDesproyectar(x / e, y / e, pasGiro);
  const p = ll && (pasDetalle || pasMundo || []).find(m => pasDentro(ll[0], ll[1], m.anillos));
  return p ? p.iso : null;
}
// Hacia dónde girar y cuánto acercar para que quepan los aeropuertos de un país
function pasEncuadre(iso) {
  const s = pasDatos.sellos.filter(x => x.pais === iso && x.lat != null && x.lon != null);
  if (!s.length) return null;
  // Las longitudes, relativas a la primera: un país puede cruzar el meridiano 180
  const lon = s.map(x => s[0].lon + ((x.lon - s[0].lon + 540) % 360) - 180), lat = s.map(x => x.lat);
  const c = { lon: (Math.min(...lon) + Math.max(...lon)) / 2, lat: (Math.min(...lat) + Math.max(...lat)) / 2 };
  const lejos = Math.max(7, ...s.map(x => pasGrados(c.lon, c.lat, x.lon, x.lat)));
  c.z = Math.max(1, Math.min(6, 0.72 / Math.sin(Math.min(90, lejos) * Math.PI / 180)));
  return c;
}
function pasPedirDetalle() {
  if (pasDetalle || pasPidiendo) return;
  pasPidiendo = true;
  // Si falla se queda el mapa sencillo, y se vuelve a intentar la próxima vez que se acerque
  fetch(PAS_DETALLE_URL).then(r => r.json()).then(t => { pasDetalle = pasLeerMundo(t); pasDibujar(); }).catch(() => {}).then(() => { pasPidiendo = false; });
}
// Nombres de las ciudades: con un país elegido, los suyos; de cerca, todos. El que no cabe se
// salta y aparece al acercar más.
function pasNombres(g, puntos, R) {
  const puestos = [];
  g.font = '600 11.5px Roboto, sans-serif'; g.textBaseline = 'middle'; g.lineJoin = 'round';
  puntos.forEach(p => {
    const w = g.measureText(p.t).width;
    const lugar = [[p.x + 7, p.y], [p.x - 7 - w, p.y], [p.x - w / 2, p.y - 13], [p.x - w / 2, p.y + 13]].find(([x, y]) =>
      [[x, y - 6], [x + w, y - 6], [x, y + 6], [x + w, y + 6]].every(q => Math.hypot(q[0], q[1]) < R - 2)
      && !puestos.some(o => x < o.x + o.w + 3 && x + w + 3 > o.x && Math.abs(y - o.y) < 13)
      && !puntos.some(o => o !== p && o.x > x - 4 && o.x < x + w + 4 && Math.abs(o.y - y) < 9));
    if (!lugar) return;
    puestos.push({ x: lugar[0], y: lugar[1], w });
    g.lineWidth = 3; g.strokeStyle = 'rgba(8,20,34,0.85)'; g.strokeText(p.t, lugar[0], lugar[1]);
    g.fillStyle = '#fff'; g.fillText(p.t, lugar[0], lugar[1]);
  });
}
// Varios movimientos del dedo caen en el mismo cuadro: se dibuja una sola vez
function pasPedirCuadro() {
  if (pasCuadro) return;
  pasCuadro = requestAnimationFrame(() => { pasCuadro = 0; pasDibujar(); });
}

function pasDibujar() {
  const c = document.getElementById('pas-globo');
  if (!c || !c.getContext || !pasDatos) return;
  const lado = c.clientWidth || 320, dpr = Math.min(2, window.devicePixelRatio || 1);
  if (c.width !== Math.round(lado * dpr)) { c.width = c.height = Math.round(lado * dpr); }
  const g = c.getContext('2d'), R = lado / 2 - 4, E = R * pasGiro.z;   // R: la ventana redonda; E: el globo acercado
  if (pasGiro.z > 2) pasPedirDetalle();
  const veo = Math.asin(Math.min(1, 1 / pasGiro.z)) * 180 / Math.PI;
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, lado, lado);
  g.translate(lado / 2, lado / 2);
  g.beginPath(); g.arc(0, 0, R, 0, 7); g.fillStyle = '#0d2f4f'; g.fill();
  g.save(); g.clip();
  const visto = {};
  pasDatos.sellos.forEach(s => { if (s.pais) visto[s.pais] = true; });
  ((pasGiro.z > 2 && pasDetalle) || pasMundo || []).forEach(p => {
    g.beginPath();
    let algo = false;
    p.anillos.forEach((an, n) => {
      const k = p.cajas[n];
      if (pasGrados(pasGiro.lon, pasGiro.lat, k.lon, k.lat) > veo + k.radio) return;
      const q = an.map(pt => pasProyectar(pt[0], pt[1], pasGiro));
      if (!q.some(x => x[2])) return;
      algo = true;
      q.forEach((x, i) => {
        // Lo que queda detrás del globo se pega al borde, para que el relleno no lo cruce
        const m = x[2] ? 1 : 1 / (Math.hypot(x[0], x[1]) || 1);
        if (i) g.lineTo(x[0] * m * E, x[1] * m * E); else g.moveTo(x[0] * m * E, x[1] * m * E);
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
  const nombres = [];
  pasDatos.sellos.forEach(s => {
    if (s.lat == null || s.lon == null) return;
    const q = pasProyectar(s.lon, s.lat, pasGiro), x = q[0] * E, y = q[1] * E, suyo = !pasFiltro || s.pais === pasFiltro;
    if (!q[2] || Math.hypot(x, y) > R) return;
    g.globalAlpha = suyo ? 1 : 0.45;
    g.beginPath(); g.arc(x, y, 3.4, 0, 7);
    g.fillStyle = '#fff'; g.fill(); g.lineWidth = 1.2; g.strokeStyle = '#1a1204'; g.stroke();
    if (pasFiltro ? suyo : pasGiro.z >= 3) nombres.push({ x, y, t: s.ciudad });
  });
  g.globalAlpha = 1;
  pasNombres(g, nombres, R);
}

// Gira hasta un punto por el lado corto y acerca o aleja
function pasIrA(lon, lat, z) {
  const a = Object.assign({}, pasGiro), dl = ((lon - a.lon + 540) % 360) - 180, t0 = performance.now(), id = ++pasAnim;
  const paso = () => {
    if (id !== pasAnim) return;
    const k = Math.min(1, (performance.now() - t0) / 600), e = 1 - Math.pow(1 - k, 3);
    pasGiro = { lon: a.lon + dl * e, lat: a.lat + (lat - a.lat) * e, z: a.z * Math.pow(z / a.z, e) };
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
    + '<div class="pas-dos"><div><canvas id="pas-globo" role="img" aria-label="Globo con los países donde aterrizaste. Un toque en un país muestra sus ciudades"></canvas>'
    + '<div class="pas-paises" id="pas-paises">' + pasHtmlPaises(d) + '</div></div><div class="pas-hoja" id="pas-hoja">' + pasHtmlHoja(d) + '</div></div>';
}
function pasPintar() {
  const el = document.getElementById('aero-p-pasaporte');
  if (!el) return;
  el.innerHTML = '<div class="fot-pest" role="group" aria-label="Pasaporte o fotos">' + [['sellos', 'Sellos'], ['fotos', 'Fotos']].map(([k, n]) => '<button type="button" class="dsp-chip'
    + (pasVista === k ? ' on' : '') + '" aria-pressed="' + (pasVista === k) + '" data-pas-vista="' + k + '">' + n + '</button>').join('') + '</div>' + (pasVista === 'fotos' ? fotHtml() : pasHtml(pasDatos, pasError));
  if (pasVista === 'sellos') pasDibujar();
}

// ---- Fotos: las que tomas desde tu silla (botón de la cámara en la vista de pasajero) y las de la cabina de mando,
// que son de la ventana del simulador y se toman desde aquí. Se guardan en este PC (server/fotos.py)
let pasVista = 'sellos';     // 'sellos' | 'fotos'
let fotLista = null, fotError = '', fotFiltro = 'todas', fotAbierta = null, fotBorra = null, fotPide = false, fotPostal = null;     // fotPostal: { id, url, b } de la foto que se está viendo como postal

function fotPie(f) {
  const h = f.hora == null ? '' : String(Math.floor(f.hora / 3600) % 24).padStart(2, '0') + ':' + String(Math.floor(f.hora / 60) % 60).padStart(2, '0');
  const alto = f.suelo ? 'en tierra' : f.alt != null ? 'a ' + Math.round(f.alt).toLocaleString('es-CO') + ' pies' : '';
  return { donde: (f.lugar ? (f.suelo ? '' : 'Cerca de ') + f.lugar : f.tipo === 'piloto' ? 'Cabina de mando' : 'En vuelo'), cuando: [f.momento, h, alto].filter(Boolean).join(' · '),
    vuelo: [f.aerolinea, f.vuelo, f.origen && f.destino ? f.origen + ' a ' + f.destino : '', f.asiento ? 'silla ' + f.asiento : ''].filter(Boolean).join(' · ') };
}
const fotVisibles = () => (fotLista || []).filter(f => fotFiltro === 'todas' || f.tipo === fotFiltro);
function fotHtml() {
  if (!fotLista) return '<div class="hist-empty">' + dspEsc(fotError || 'Cargando…') + '</div>';
  const abierta = fotAbierta && fotLista.find(f => f.id === fotAbierta);
  if (abierta) {
    const p = fotPie(abierta), l = fotVisibles(), i = l.indexOf(abierta), po = fotPostal && fotPostal.id === abierta.id ? fotPostal : null;
    return '<div class="fot-ver"><img src="' + (po && po.url ? dspEsc(po.url) : '/api/fotos/' + dspEsc(abierta.id) + '.jpg') + '" alt="' + dspEsc(p.donde + ', ' + p.cuando) + '">'
      + '<div class="fot-datos"><span><b>' + dspEsc(p.donde) + '</b>' + dspEsc(p.cuando) + (p.vuelo ? '<br>' + dspEsc(p.vuelo) : '') + '</span>'
      + '<button type="button" class="dsp-chip" data-fot="antes"' + (i > 0 ? '' : ' disabled') + ' aria-label="Foto anterior">‹</button><button type="button" class="dsp-chip" data-fot="sigue"' + (i < l.length - 1 ? '' : ' disabled') + ' aria-label="Foto siguiente">›</button></div>'
      + '<div class="fot-bot"><button type="button" class="dsp-chip" data-fot="lista">Todas las fotos</button><button type="button" class="dsp-chip' + (po ? ' on' : '') + '" aria-pressed="' + !!po + '" data-fot="postal"' + (po && !po.url ? ' disabled' : '') + '>Postal</button><button type="button" class="dsp-chip" data-fot="compartir">Compartir</button>'
      + '<button type="button" class="dsp-chip fot-quita" data-fot="borrar">' + (fotBorra === abierta.id ? 'Toca otra vez para borrarla' : 'Borrar') + '</button></div></div>';
  }
  const chip = (k, n) => '<button type="button" class="dsp-chip' + (fotFiltro === k ? ' on' : '') + '" aria-pressed="' + (fotFiltro === k) + '" data-fot-tipo="' + k + '">' + n + '</button>', l = fotVisibles();
  return '<div class="fot-tope">' + chip('todas', 'Todas') + chip('pasajero', 'De pasajero') + chip('piloto', 'De piloto')
    + '<button type="button" class="dsp-chip fot-toma" data-fot="piloto"' + (fotPide ? ' disabled' : '') + '>' + (fotPide ? 'Tomando…' : 'Foto del simulador') + '</button></div>'
    + (fotError ? '<p class="pas-vacio">' + dspEsc(fotError) + '</p>' : '')
    + (l.length ? '<div class="fot-lista">' + l.map(f => { const p = fotPie(f); return '<button type="button" data-fot-ver="' + dspEsc(f.id) + '"><img loading="lazy" src="/api/fotos/' + dspEsc(f.id) + '.jpg?mini=1" alt=""><span><b>' + dspEsc(p.donde) + '</b>' + dspEsc(p.cuando) + '</span></button>'; }).join('') + '</div>'
      : '<div class="aero-sec"><b>' + (fotFiltro === 'piloto' ? 'Todavía no hay fotos de piloto' : 'Tu álbum está vacío') + '</b><p class="pas-vacio">' + (fotFiltro === 'piloto' ? 'Con el simulador abierto, toca «Foto del simulador» y queda guardado lo que ves en tu cabina.'
        : 'En la vista desde tu silla, toca la cámara de arriba. Cada foto queda aquí con el lugar y la hora del vuelo.') + '</p></div>');
}
function fotCargar() {
  return fetch('/api/fotos').then(r => (r.ok ? r.json() : Promise.reject(new Error('servidor')))).then(d => { fotLista = d.fotos; fotError = ''; })
    .catch(() => { fotError = 'No pude abrir las fotos. Revisa la conexión con la app.'; }).then(() => { if (pasVista === 'fotos') pasPintar(); });
}
const fotPost = (url, cuerpo) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo || {}) });
function fotHacer(que) {
  const l = fotVisibles(), i = l.findIndex(f => f.id === fotAbierta), f = l[i];
  if (que !== 'borrar') fotBorra = null;
  if (que === 'lista') fotAbierta = null;
  if (que === 'antes' && i > 0) fotAbierta = l[i - 1].id;
  if (que === 'sigue' && i < l.length - 1) fotAbierta = l[i + 1].id;
  if (que === 'piloto' && !fotPide) {
    fotPide = true;
    fotPost('/api/fotos/piloto').then(r => r.json().catch(() => ({})).then(d => { if (!r.ok || !d.ok) throw new Error(d.motivo || ''); fotFiltro = fotFiltro === 'pasajero' ? 'todas' : fotFiltro; return fotCargar(); }))
      .catch(e => { fotError = e.message && !/fetch|network|load failed/i.test(e.message) ? e.message : 'No pude tomar la foto. Revisa la conexión con la app.'; }).then(() => { fotPide = false; if (pasVista === 'fotos') pasPintar(); });
  }
  // Borrar es para siempre: pide un segundo toque, y la foto solo se va de la pantalla cuando el PC dice que la borró
  if (que === 'borrar' && f) {
    if (fotBorra !== f.id) fotBorra = f.id;
    else { fotBorra = null; fotPost('/api/fotos/borrar', { id: f.id }).then(r => { if (!r.ok) throw new Error(); fotAbierta = null; return fotCargar(); }).catch(() => { fotAbierta = null; fotError = 'No pude borrar la foto.'; pasPintar(); }); return; }
  }
  if (que === 'postal' && f) { if (fotPostal && fotPostal.id === f.id) fotSoltarPostal(); else fotHacerPostal(f); }
  else if (que !== 'compartir') fotSoltarPostal();
  if (que === 'compartir' && f) { fotCompartir(f); return; }
  pasPintar();
}
// En el iPad abre la hoja de compartir (ahí está «Guardar imagen»); donde no exista, la baja
function fotCompartir(f) {
  const po = fotPostal && fotPostal.id === f.id && fotPostal.b ? fotPostal : null, nombre = (po ? 'postal-' : 'vuelo-') + f.id + '.jpg', bajar = () => { const a = document.createElement('a'); a.href = po ? po.url : '/api/fotos/' + f.id + '.jpg'; a.download = nombre; document.body.appendChild(a); a.click(); a.remove(); };
  return (po ? Promise.resolve(po.b) : fetch('/api/fotos/' + f.id + '.jpg').then(r => (r.ok ? r.blob() : Promise.reject(new Error('servidor'))))).then(b => {
    const files = [new File([b], nombre, { type: 'image/jpeg' })];
    if (!navigator.canShare || !navigator.canShare({ files })) return bajar();
    return navigator.share({ files }).catch(e => { if (e.name !== 'AbortError') bajar(); });
  }).catch(() => { fotError = 'No pude abrir la foto. Revisa la conexión con la app.'; fotAbierta = null; pasPintar(); });
}

// ---- Postal: la misma foto impresa, con la estampilla de la aerolínea y el matasellos de ese vuelo. Todo sale de los datos
// de la foto; lo que no se sabe no se pone. Se arma en la página: no se guarda ni se le manda a nadie hasta compartirla
function postalTextos(f) {
  const hora = f.hora == null ? '' : String(Math.floor(f.hora / 3600) % 24).padStart(2, '0') + ':' + String(Math.floor(f.hora / 60) % 60).padStart(2, '0');
  return { antes: f.lugar && !f.suelo ? 'Volando cerca de' : 'Un saludo desde', lugar: f.lugar || 'las nubes', hora,
    ruta: f.origen && f.destino ? f.origen + ' a ' + f.destino : '', vuelo: f.vuelo && f.vuelo !== f.aerolinea ? f.vuelo : '', aerolinea: f.aerolinea || '',
    fecha: f.t ? new Date(f.t * 1000).toLocaleDateString('es-CO', { day: 'numeric', month: 'short', year: 'numeric' }).replace(/ de /g, ' ').replace('.', '') : '',
    pie: [f.aerolinea, f.vuelo !== f.aerolinea && f.vuelo, f.origen && f.destino ? f.origen + ' a ' + f.destino : '', f.asiento ? 'silla ' + f.asiento : '', f.suelo || f.alt == null ? '' : Math.round(f.alt).toLocaleString('es-CO') + ' pies'].filter(Boolean).join('  ·  ') };
}
// `im`: la foto; `logo`: el de la aerolínea o null; `color`: el suyo
function postalPintar(x, W, H, im, logo, f, color) {
  const t = postalTextos(f), m = 46, abajo = 104, w = W - m * 2, h = H - m - abajo, LE = 'system-ui,-apple-system,"Segoe UI",sans-serif';
  const letra = (n, p = 600) => { x.font = p + ' ' + n + 'px ' + LE; }, cabe = (s, n, p, max) => { letra(n, p); while (n > 14 && x.measureText(s).width > max) letra(n -= 2, p); return n; };
  x.fillStyle = '#f7f2e7'; x.fillRect(0, 0, W, H); x.textBaseline = 'alphabetic';
  // La foto llena el marco sin deformarse
  const k = Math.max(w / im.width, h / im.height), a = w / k, b = h / k; x.save(); x.beginPath(); x.rect(m, m, w, h); x.clip(); x.drawImage(im, (im.width - a) / 2, (im.height - b) / 2, a, b, m, m, w, h);
  const g = x.createLinearGradient(0, m + h * .5, 0, m + h); g.addColorStop(0, 'rgba(8,14,26,0)'); g.addColorStop(1, 'rgba(8,14,26,.68)'); x.fillStyle = g; x.fillRect(m, m, w, h); x.restore();
  x.textAlign = 'left'; x.fillStyle = 'rgba(255,255,255,.94)'; const n = cabe(t.lugar, Math.round(H * .15), 800, w - 110); x.fillText(t.lugar, m + 52, m + h - 58); letra(Math.round(H * .034), 500); x.fillText(t.antes, m + 56, m + h - 82 - n * .78);
  // Franjas de correo aéreo en el borde de abajo, y el pie
  x.save(); x.beginPath(); x.rect(0, H - 16, W, 16); x.clip(); for (let i = 0; i * 34 < W + 40; i++) { x.fillStyle = i % 2 ? '#2a4d86' : color; x.beginPath(); x.moveTo(i * 34, H); x.lineTo(i * 34 + 20, H); x.lineTo(i * 34 + 34, H - 16); x.lineTo(i * 34 + 14, H - 16); x.fill(); } x.restore();
  x.fillStyle = '#4a4438'; cabe(t.pie, 30, 500, w); x.fillText(t.pie, m, H - 46);
  // La estampilla: papel blanco con los bordes picados
  const ew = 236, eh = 286, ex = W - m - 44 - ew, ey = m + 40, c = [ex + ew / 2, ey + eh / 2];
  x.save(); x.translate(...c); x.rotate(.035); x.shadowColor = 'rgba(0,0,0,.35)'; x.shadowBlur = 16; x.shadowOffsetY = 5; x.fillStyle = '#fffdf7'; x.beginPath();
  { const r = 7, p = (x0, y0, dx, dy, l) => { const q = Math.round(l / 22), s = l / q, an = Math.atan2(dy, dx); for (let i = 0; i < q; i++) { const u = (i + .5) * s; x.lineTo(x0 + dx * (u - r), y0 + dy * (u - r)); x.arc(x0 + dx * u, y0 + dy * u, r, an + Math.PI, an, true); } x.lineTo(x0 + dx * l, y0 + dy * l); }; x.moveTo(-ew / 2, -eh / 2); p(-ew / 2, -eh / 2, 1, 0, ew); p(ew / 2, -eh / 2, 0, 1, eh); p(ew / 2, eh / 2, -1, 0, ew); p(-ew / 2, eh / 2, 0, -1, eh); x.closePath(); x.fill(); }
  x.shadowColor = 'transparent'; const iw = ew - 40, ih = eh - 40; x.fillStyle = color; x.fillRect(-iw / 2, -ih / 2, iw, ih); x.textAlign = 'center';
  if (logo) { x.fillStyle = '#fffdf7'; x.fillRect(-iw / 2 + 10, -ih / 2 + 10, iw - 20, 92); const e = Math.min((iw - 44) / logo.width, 68 / logo.height); x.drawImage(logo, -logo.width * e / 2, -ih / 2 + 56 - logo.height * e / 2, logo.width * e, logo.height * e); }
  else { x.fillStyle = '#fff'; const s = t.aerolinea || 'Correo aéreo'; cabe(s, 34, 700, iw - 24); x.fillText(s, 0, -ih / 2 + 66); }
  // Un avioncito subiendo, y las dos ciudades
  x.save(); x.translate(0, 28); x.rotate(-.32); x.fillStyle = '#fff'; x.beginPath(); for (const [i, q] of [[62, 0], [50, -6], [14, -7], [-16, -46], [-30, -46], [-14, -7], [-44, -6], [-56, -20], [-65, -20], [-58, 0], [-65, 20], [-56, 20], [-44, 6], [-14, 7], [-30, 46], [-16, 46], [14, 7], [50, 6]].entries()) i ? x.lineTo(...q) : x.moveTo(...q); x.closePath(); x.fill(); x.restore();
  x.fillStyle = '#fff'; const r_ = t.ruta || (t.aerolinea ? 'Correo aéreo' : ''); cabe(r_, 22, 600, iw - 18); x.fillText(r_, 0, ih / 2 - 14); x.restore();
  // El matasellos, medio encima de la estampilla
  x.save(); x.textAlign = 'center'; x.translate(ex - 72, ey + eh - 58); x.rotate(-.2); x.globalAlpha = .84; x.strokeStyle = x.fillStyle = '#fff'; x.shadowColor = 'rgba(0,0,0,.45)'; x.shadowBlur = 5; x.lineWidth = 4; const R = 88; x.beginPath(); x.arc(0, 0, R, 0, 7); x.stroke(); x.lineWidth = 2; x.beginPath(); x.arc(0, 0, R - 9, 0, 7); x.stroke();
  cabe(t.fecha, 25, 700, R * 1.6); x.fillText(t.fecha, 0, 9); if (t.vuelo) { cabe(t.vuelo, 23, 600, R * 1.25); x.fillText(t.vuelo, 0, -28); } if (t.hora) { letra(23); x.fillText(t.hora, 0, 44); }
  x.lineWidth = 3.5; for (let i = -2; i < 3; i++) { x.beginPath(); for (let j = 0; j <= 40; j++) { const u = -R - 8 - j * 5, v = i * 22 + Math.sin(j / 40 * 12.5) * 7; j ? x.lineTo(u, v) : x.moveTo(u, v); } x.stroke(); } x.restore();
}
const fotImagen = u => new Promise((si, no) => { const i = new Image(); i.onload = () => si(i); i.onerror = () => no(new Error('imagen')); i.src = u; });
function fotSoltarPostal() { if (fotPostal && fotPostal.url) URL.revokeObjectURL(fotPostal.url); fotPostal = null; }
function fotHacerPostal(f) {
  fotSoltarPostal(); const yo = fotPostal = { id: f.id, url: '', b: null }, lu = f.aerolinea ? aeroLogoUrl('', f.aerolinea) : null;
  return Promise.all([fotImagen('/api/fotos/' + f.id + '.jpg'), lu ? fotImagen(lu).catch(() => null) : null]).then(([im, logo]) => {
    const c = document.createElement('canvas'), alta = im.height > im.width; c.width = alta ? 1200 : 1800; c.height = alta ? 1800 : 1200;
    postalPintar(c.getContext('2d'), c.width, c.height, im, logo, f, ((f.aerolinea && aeroColor('', f.aerolinea)) || ['#c0392b'])[0]);
    return new Promise((si, no) => c.toBlob(b => (b ? si(b) : no(new Error('imagen'))), 'image/jpeg', .92));
  }).then(b => { if (fotPostal !== yo) return; yo.b = b; yo.url = URL.createObjectURL(b); pasPintar(); })
    .catch(() => { if (fotPostal !== yo) return; fotPostal = null; fotAbierta = null; fotError = 'No pude armar la postal. Revisa la conexión con la app.'; pasPintar(); });
}

function pasCargar() {
  return fetch('/api/pasaporte').then(r => (r.ok ? r.json() : Promise.reject(new Error('servidor'))));
}
function pasAbrir() {
  fotAbierta = fotBorra = null; fotSoltarPostal();
  if (pasVista === 'fotos') fotCargar();
  pasPintar();
  pasCargar().then(d => { pasDatos = d; pasError = ''; if (pasFiltro && !d.sellos.some(s => s.pais === pasFiltro)) pasFiltro = null; if (pasVista === 'sellos') pasPintar(); })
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

// Elegir un país (en el globo o en las fichas); el mismo otra vez, o null, vuelve al mundo
function pasElegir(iso) {
  pasFiltro = iso && pasFiltro !== iso ? iso : null;
  document.getElementById('pas-paises').innerHTML = pasHtmlPaises(pasDatos);
  const h = document.getElementById('pas-hoja');
  h.innerHTML = pasHtmlHoja(pasDatos);
  h.scrollTop = 0;
  const e = pasFiltro ? pasEncuadre(pasFiltro) : { lon: pasGiro.lon, lat: pasGiro.lat, z: 1 };
  if (e) pasIrA(e.lon, e.lat, e.z); else pasDibujar();
}
// Un toque en el globo: país visitado lo elige; mar o país sin visitar suelta el elegido
function pasToque(x, y, R) {
  const iso = Math.hypot(x, y) <= R ? pasTocado(x, y, R) : null;
  if (iso && pasDatos.sellos.some(s => s.pais === iso)) pasElegir(iso);
  else if (pasFiltro) pasElegir(null);
}
function pasMover(dx, dy, escala) {
  const z = Math.max(1, Math.min(PAS_ZOOM_MAX, pasGiro.z * escala));
  pasGiro = { lon: pasGiro.lon - dx * 0.4 / z, lat: Math.max(-80, Math.min(80, pasGiro.lat + dy * 0.4 / z)), z };
  pasPedirCuadro();
}

(function pasEnganchar() {
  const el = document.getElementById('aero-p-pasaporte');
  if (!el) return;
  document.addEventListener('aero-pestana', e => { if (e.detail === 'pasaporte') pasAbrir(); });
  // Vuelo nuevo en marcha: el sello de la llegada anterior ya no es noticia
  document.addEventListener('aero-momento', e => { if (e.detail === 'vuelo') pasNuevo = null; });
  el.addEventListener('click', e => {
    const t = e.target.closest && e.target.closest('[data-pas-vista],[data-fot],[data-fot-ver],[data-fot-tipo]');
    if (t) {
      if (t.dataset.pasVista) { pasVista = t.dataset.pasVista; fotAbierta = null; pasPintar(); if (pasVista === 'fotos') fotCargar(); }
      else if (t.dataset.fotTipo) { fotFiltro = t.dataset.fotTipo; pasPintar(); }
      else if (t.dataset.fotVer) { fotSoltarPostal(); fotAbierta = t.dataset.fotVer; pasPintar(); }
      else fotHacer(t.dataset.fot);
      return;
    }
    const b = e.target.closest && e.target.closest('[data-pas-pais]');
    if (!b || !pasDatos) return;
    pasElegir(b.dataset.pasPais);
  });
  const dedos = new Map();
  let toque = null;          // el dedo que bajó, mientras no se mueva ni llegue otro
  // Centro de los dedos y separación, para girar y acercar a la vez
  const medir = () => {
    const d = [...dedos.values()], a = d[0], b = d[1] || a;
    return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, l: Math.hypot(a.x - b.x, a.y - b.y) };
  };
  el.addEventListener('pointerdown', e => {
    if (e.target.id !== 'pas-globo') return;
    // Si el panel se repintó con un dedo puesto, ese dedo nunca se soltó: primer dedo, cuenta nueva
    if (e.isPrimary) dedos.clear();
    if (dedos.size >= 2) return;
    pasAnim += 1;
    dedos.set(e.pointerId, { x: e.clientX, y: e.clientY });
    toque = dedos.size === 1 ? { x: e.clientX, y: e.clientY } : null;
    try { e.target.setPointerCapture(e.pointerId); } catch (err) {}
  });
  el.addEventListener('pointermove', e => {
    if (!dedos.has(e.pointerId)) return;
    if (toque && Math.hypot(e.clientX - toque.x, e.clientY - toque.y) < 8) return;   // el dedo siempre tiembla un poco
    toque = null;
    const a = medir();
    dedos.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const b = medir();
    pasMover(b.x - a.x, b.y - a.y, a.l > 10 && b.l > 10 ? b.l / a.l : 1);
  });
  const soltar = e => {
    if (!dedos.delete(e.pointerId)) return;
    if (toque && e.type === 'pointerup' && pasDatos) {
      const r = e.target.getBoundingClientRect();
      pasToque(e.clientX - r.left - r.width / 2, e.clientY - r.top - r.height / 2, r.width / 2 - 4);
    }
    toque = null;
  };
  el.addEventListener('pointerup', soltar);
  el.addEventListener('pointercancel', soltar);
  el.addEventListener('wheel', e => {
    if (e.target.id !== 'pas-globo') return;
    e.preventDefault();
    pasAnim += 1;
    pasMover(0, 0, Math.exp(-e.deltaY * 0.0015));
  }, { passive: false });
})();
