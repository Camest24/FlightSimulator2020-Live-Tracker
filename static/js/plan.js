// El papel de la asignación y el plan de vuelo del tramo que toca (2026-12-22, dibujo aprobado en
// design/plan-de-vuelo.html). Cinco pasos: Clima, Peso, Pistas, Alturas y Firmar. Las cuentas de
// peso las hace el usuario, que quiere aprender, y server/plan_vuelo.py dice cuáles están bien.
// La ruta vive en el plan y no en el mapa, para poder planear desde el menú del juego, sin avión. Cada
// pista tiene la suya: la misma ruta con otra salida y otra aproximación. Al mapa pasa sola cuando el
// avión aparece en la puerta (planAlMapa), y en vuelo se puede cambiar de pista con un toque.
// Firmado, el servidor pone el combustible y la carga en el avión (server/cargar_avion.py). Nada de
// aquí mueve el avión ni impide volar sin plan.
const PLAN_PASOS = ['Clima', 'Peso', 'Pistas', 'Alturas', 'Firmar'];
const PLAN_COMBUSTIBLE = [['viaje', 'Viaje'], ['impr', 'Imprevistos'], ['alt', 'Ir al alterno'], ['res', 'Reserva final'], ['tot', 'Total']];
const PLAN_PESOS = [['zfw', 'Sin combustible'], ['tow', 'Al despegar'], ['ldw', 'Al aterrizar']];
const PLAN_SUMAS = ['impr', 'tot', 'tow', 'ldw'];      // las hace la app: dependen de las otras cuatro
const PLAN_COLOR = { avianca: '#e4002b', latam: '#1b0088', jetsmart: '#c8102e', satena: '#0a3d91' };
let planD = null;            // última respuesta de /api/despacho/plan
let planPaso = 0;
let planValores = {};        // lo que hay escrito en las casillas
let planEditados = {};       // {"lat,lon": {ft, kt}}: lo que cambiaste a mano
let planClima = {}, planAps = {};
let planError = null, planOcupado = false, planCambiarRuta = false;
let planRutas = [], planRutaId = null;      // [{id, tit, txt, wps:[{name,lat,lon,alt}], crucero}]
let planPasoPedido = null;

const planN = x => Math.round(x).toLocaleString('es', { useGrouping: 'always' });
const planClavePunto = w => (+w.lat).toFixed(3) + ',' + (+w.lon).toFixed(3);
function planTramo() {
  const est = dspDatos && dspDatos.estado, v = est && est.viaje;
  return (v && v.tramos && v.tramos[est.tramo || 0]) || null;
}

// ---- El plan puesto en el avión ----
const planCargadoDe = t => (t && t.plan && t.plan.firmado && t.plan.par === t.origen + '-' + t.destino && t.plan.cargado) || null;
function planTxtCargado(c) {
  const comb = planN(c.comb_kg) + ' kg de combustible', carga = planN(c.carga_kg) + ' kg de carga';
  if (c.comb === 'bien' && c.carga === 'bien') return 'Tu avión ya tiene ' + comb + ' y ' + carga + '.';
  if (c.comb === 'sin_cdu') return 'No veo la pantalla del CDU del PMDG: ponle corriente al avión y toca «Cargar el avión ya», o escribe tú ' + comb + ' y ' + carga + '.';
  const mal = [];
  if (c.comb !== 'bien') mal.push(c.comb === 'no_cabe' ? comb + ' no caben en este avión.' : 'Este avión no me deja poner el combustible: pon tú ' + comb + '.');
  if (c.carga !== 'bien') mal.push((c.carga === 'balance' ? 'La carga quedaba mal repartida y la quité' : 'Este avión no me deja poner la carga') + ': pon tú ' + carga + '.');
  return (c.comb === 'bien' ? 'Puse ' + comb + '. ' : c.carga === 'bien' ? 'Puse ' + carga + '. ' : '') + mal.join(' ');
}
// En la puerta: qué puso la app y, si el avión tiene otra cosa, cuánto falta o sobra
function planHtmlCarga(t) {
  const c = planCargadoDe(t);
  if (!c) return '';
  const s = typeof lastState !== 'undefined' && lastState, hay = s && s.connected && !s.sin_posicion && s.on_ground && s.fuel_gal != null ? s.fuel_gal * 3.04 : null;
  const dif = hay == null ? 0 : hay - c.comb_kg;
  // Con margen: el rodaje también gasta
  if (Math.abs(dif) > Math.max(300, c.comb_kg * .06)) {
    return '<div class="dsp-aviso-ajeno" role="status">Tu plan dice ' + planN(c.comb_kg) + ' kg de combustible y el avión tiene ' + planN(hay) + ': te ' + (dif < 0 ? 'faltan ' : 'sobran ') + planN(Math.abs(dif)) + '.</div>';
  }
  return '<p class="plan-nota">' + planTxtCargado(c) + '</p>';
}
let planCargaVista;          // undefined hasta la primera respuesta: al abrir la app no se avisa lo viejo
function planRevisarCarga() {
  const c = planCargadoDe(planTramo()), t = c ? c.t : null;
  if (planCargaVista !== undefined && c && t !== planCargaVista) {
    aeroAviso('Carga del avión', planTxtCargado(c), 9000);
    if (planD && planPaso === 4) planPintar();
  }
  planCargaVista = t;
}

// ---- El papel ----
function planHayPapel(est) {
  const v = est && est.viaje;
  return !!(v && v.papel && !v.papel.firmado && !(est.tramo || 0) && v.tramos.length && v.tramos[0].estado === 'pendiente');
}
function planHtmlHoja(v, titulo, numero, cuerpo) {
  return '<div class="plan-papel" style="--al:' + (PLAN_COLOR[aeroSlug(v.aerolinea)] || '#1f3a5f') + '"><div class="plan-papel-m">'
    + aeroLogo(v.aerolinea, v.aerolinea_nombre, true) + '<span>' + titulo + '</span><em>' + dspEsc(numero) + '</em></div>' + cuerpo + '</div>';
}
function planFirma(nombre, quien) {
  return '<span><i>' + dspEsc(nombre || '') + '</i>' + quien + '</span>';
}
function planHtmlPapel(d) {
  const v = d.estado.viaje, uno = v.tramos.length === 1, ult = v.tramos[v.tramos.length - 1];
  const piloto = String((d.perfil && d.perfil.nombre) || 'piloto').trim().split(/\s+/)[0];
  const fecha = new Date().toLocaleDateString('es', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
  let h = '<h3>Hola, ' + dspEsc(piloto) + '</h3><p>Te asignamos ' + (uno ? 'este vuelo' : 'estos vuelos') + ' en el ' + dspEsc(v.tipo_nombre || v.tipo)
    + (d.copiloto ? ', con ' + dspEsc(d.copiloto) + ' de copiloto' : '') + '. Si estás de acuerdo, firma y ' + (uno ? 'prepáralo' : 'prepara el primero') + '.</p>';
  v.tramos.forEach((t, i) => {
    h += '<div class="plan-vue' + (i ? ' gris' : '') + '"><div class="a"><b>' + dspEsc(t.vuelo) + '</b>' + dspEsc(fecha) + '<i>' + (i ? 'Después' : uno ? 'Nuevo vuelo' : 'Primer vuelo')
      + '</i></div><div class="h"><div><b>' + dspHora(t.std) + '</b>' + dspEsc(t.origen) + '<small>' + dspEsc(t.origen_nombre || '') + '</small></div><span><em>✈</em>' + dspDuracion(t.bloque_min)
      + (t.carga ? ' · ' + dspEsc(t.carga.nombre) : '') + '</span><div><b>' + dspHora(t.sta) + '</b>' + dspEsc(t.destino) + '<small>' + dspEsc(t.destino_nombre || '') + '</small></div></div></div>';
  });
  h += '<div class="plan-firma">' + planFirma('', 'Firma del piloto') + '<span>' + (v.pernocta ? 'Duermes en ' : 'Terminas en ') + dspEsc(ult.destino_nombre || ult.destino) + '</span></div>';
  return (planError ? '<div class="dsp-error">' + dspEsc(planError) + '</div>' : '')
    + planHtmlHoja(v, 'Asignación de vuelo', 'Nº ' + v.papel.numero, h)
    + '<div class="dsp-acciones"><button type="button" class="dsp-btn dsp-sec' + (dspCancelarArmado ? ' dsp-peligro' : '') + '" data-acc="cancelar">'
    + (dspCancelarArmado ? '¿Seguro? Toca otra vez' : 'Rechazar') + '</button><button type="button" class="dsp-btn dsp-prim" data-plan="papel">Firmar y aceptar</button></div>';
}

// ---- Pistas: viento de frente y de lado con el METAR ----
function planViento(metar) {
  for (const p of (metar && metar.ok && metar.partes) || []) {
    const m = /^(\d{3}|VRB)(\d{2,3})(?:G\d{2,3})?(KT|MPS)$/.exec(p.t);
    if (m) return { dir: m[1] === 'VRB' ? null : +m[1], kt: Math.round(+m[2] * (m[3] === 'MPS' ? 1.944 : 1)) };
  }
  return null;
}
// Cada cabecera es una opción. La mejor: la de más viento de frente entre las que alcanzan de largo;
// sin viento o sin METAR, la más larga.
function planPistas(ap, viento, minimo) {
  const ops = [];
  ((ap && ap.runways) || []).forEach((r, i) => String(r.name || '/').split('/').forEach((n, fin) => {
    if (!n || r.hdg == null) return;
    const hdg = (r.hdg + (fin ? 180 : 0)) % 360, a = viento && viento.dir != null ? (viento.dir - hdg) * Math.PI / 180 : null;
    const kt = viento ? viento.kt : 0;
    ops.push({ n: n, i: i, fin: fin, largo: Math.round(r.len_m || 0), corta: (r.len_m || 0) < minimo,
      frente: a == null ? null : Math.round(Math.cos(a) * kt), lado: a == null ? null : Math.abs(Math.round(Math.sin(a) * kt)) });
  }));
  ops.sort((a, b) => (a.corta - b.corta) || ((b.frente || 0) - (a.frente || 0)) || (b.largo - a.largo));
  if (ops.length && !ops[0].corta) ops[0].mejor = true;
  return ops;
}
function planTxtViento(o) {
  if (o.frente == null) return 'sin dato de viento';
  return (o.frente < 0 ? -o.frente + ' kt de cola' : o.frente + ' kt de frente') + ' · ' + o.lado + ' de lado';
}

// ---- Alturas por punto ----
// Velocidad indicada que da ese Mach a esa altura (atmósfera estándar): en crucero el avión va por
// Mach, y 290 nudos a 38.000 pies ya sería pasarse.
function planKtMach(mach, ft) {
  const p = ft < 36089 ? Math.pow(1 - 6.8756e-6 * ft, 5.2559) : .22336 * Math.exp((36089 - ft) / 20806);
  const q = p * (Math.pow(1 + .2 * mach * mach, 3.5) - 1);
  return 661.47 * Math.sqrt(5 * (Math.pow(q + 1, 2 / 7) - 1));
}
function planKt(p, ft, falta, bajando) {
  let kt = bajando ? parseInt(velEnNm(p, falta), 10) : (p.iasCrucero && ft >= p.crucero ? p.iasCrucero : (p.velSube || [250])[0]);
  if (isNaN(kt)) kt = p.iasCrucero || 110;
  if (p.mach && ft > 25000) kt = Math.min(kt, planKtMach(p.mach, ft));
  if (ft < 10000) kt = Math.min(kt, 250);
  return Math.round(kt / 10) * 10;
}
// r: {origen:{lat,lon,elev}, destino:{lat,lon,elev}, wps, crucero, perfil, editados}. Sube a unos
// 250 pies por milla y baja a 300 (la regla 3:1 de la app); la altura del juego o de simBrief manda
// si el punto la trae y no obliga a bajar más empinado. Devuelve los puntos y dónde se empieza a bajar.
function planAlturas(r) {
  const ps = r.wps.map(w => ({ id: w.name || w.id || '', lat: w.lat, lon: w.lon, alt: w.alt }));
  let d = 0, prev = r.origen;
  ps.forEach(p => { d += haversineNM(prev.lat, prev.lon, p.lat, p.lon); p.nm = d; prev = p; });
  const total = d + haversineNM(prev.lat, prev.lon, r.destino.lat, r.destino.lon);
  // En un tramo corto no da para subir a la altura típica del avión y volver a bajar
  const cabe = Math.max(3000, Math.floor((total * 130 + Math.max(r.origen.elev, r.destino.elev)) / 1000) * 1000);
  const crucero = r.fijo ? r.crucero : Math.min(r.crucero, cabe);
  const redondo = ft => ft >= 10000 ? Math.floor(ft / 1000) * 1000 : Math.floor(ft / 500) * 500;
  let n = 0;
  ps.forEach(p => {
    p.falta = total - p.nm;
    const sube = r.origen.elev + p.nm * 250, baja = r.destino.elev + p.falta * 300;
    p.bajando = baja < crucero && baja <= sube;
    const tope = Math.min(crucero, sube, baja);
    let ft = tope >= crucero ? crucero : Math.max(redondo(tope), Math.ceil((Math.min(r.origen.elev, r.destino.elev) + 500) / 500) * 500);
    if (p.alt >= 1000 && p.alt < ft) { ft = Math.round(p.alt / 100) * 100; p.fuente = true; }
    p.ftAuto = ft; p.ktAuto = planKt(r.perfil, ft, p.falta, p.bajando);
    const e = (r.editados || {})[planClavePunto(p)];
    p.ft = e ? e.ft : p.ftAuto; p.kt = e ? e.kt : p.ktAuto;
    p.tuyo = !!e && (e.ft !== p.ftAuto || e.kt !== p.ktAuto);
    if (!p.id) p.id = 'Punto ' + (++n);
  });
  // Dónde empezar a bajar: a 3:1 desde el primer punto que ya no va en crucero en la segunda mitad
  const baja = ps.filter(p => p.falta < total / 2 && p.ft < crucero);
  const nodo = baja[0] || { falta: 0, ft: r.destino.elev };
  const antes = baja[0] ? ps[ps.indexOf(baja[0]) - 1] : ps[ps.length - 1];
  const tod = Math.min(nodo.falta + (crucero - nodo.ft) / 300, antes ? antes.falta : total);
  let a = { falta: tod, ft: crucero };
  baja.forEach(p => {
    if (p.ft > a.ft) p.mal = 'vuelve a subir';
    else if ((a.ft - p.ft) / Math.max(.1, a.falta - p.falta) > 390) p.mal = 'muy empinado';
    a = p;
  });
  // El último tramo hasta la pista, si queda más empinado que un ILS normal
  if (baja.length && !a.mal && (a.ft - r.destino.elev) / Math.max(.1, a.falta) > 390) a.mal = 'muy alto para la pista';
  return { puntos: ps, crucero: crucero, total: total, tod: tod, baja: baja };
}
// ---- La ruta, y lo que cambia con cada pista ----
const PLAN_DE_PISTA = /^(SALIDA|BASE|FINAL) /;
function planRutaElegida() { return planRutas.find(r => r.id === planRutaId) || planRutas[0] || null; }
function planRutaLista() { return !!planRutaElegida(); }
function planPonerOpcion(o, elegir) {
  planRutas = planRutas.filter(r => r.id !== o.id).concat([o]);
  const orden = ['guardada', 'simbrief', 'mapa', 'msfs'], peso = r => { const i = orden.indexOf(r.id); return i < 0 ? 9 : i; };
  planRutas.sort((a, b) => peso(a) - peso(b));
  if (elegir) planRutaId = o.id;
}
// Umbral de una cabecera: donde se toca tierra. dest() devuelve [lng, lat].
function planUmbral(ap, n) {
  const o = n && planPistas(ap, null, 0).find(x => x.n === n), r = o && ap.runways[o.i];
  if (!r || !r.center) return null;
  const hdg = (r.hdg + (o.fin ? 180 : 0)) % 360, t = dest(r.center[0], r.center[1], (hdg + 180) % 360, r.len_m / 2);
  return { lat: t[1], lon: t[0], hdg: hdg, n: n, largo: r.len_m };
}
// Los puntos de verdad para despegar por `sal` y aterrizar por `lle`: 10 km derecho al salir, y al llegar
// una final recta de 20 y 10 km (el mismo "Aproximar" del mapa). Si se llega de frente, un punto BASE al
// lado parte la media vuelta en dos giros de 90°.
function planPuntosPara(wps, apS, sal, apL, lle) {
  const us = planUmbral(apS, sal), ul = planUmbral(apL, lle), out = [];
  const p = (lat, lon, hdg, m, name) => { const q = dest(lat, lon, (hdg + 360) % 360, m); return { name: name, lat: q[1], lon: q[0], pista: true }; };
  const corto = haversineNM(apS.lat, apS.lon, apL.lat, apL.lon) < 40;
  if (us && !corto) out.push(p(us.lat, us.lon, us.hdg, us.largo + 10000, 'SALIDA ' + sal));
  // Un punto pegado al aeropuerto obligaría a pasar por encima y devolverse
  (wps || []).forEach(w => {
    if (haversineNM(w.lat, w.lon, apS.lat, apS.lon) > (us ? 8 : 2) && haversineNM(w.lat, w.lon, apL.lat, apL.lon) > (ul ? 13 : 2)) out.push(w);
  });
  if (!ul) return out;
  const lejos = corto ? 10 : 20, f = p(ul.lat, ul.lon, ul.hdg + 180, lejos * 1000, 'FINAL ' + lle + ' · ' + lejos + ' km');
  const de = out[out.length - 1] || apS, viene = bearingTo(de.lat, de.lon, f.lat, f.lon), giro = ((ul.hdg - viene + 540) % 360) - 180;
  if (!corto && Math.abs(giro) > 110) out.push(p(f.lat, f.lon, ul.hdg + (((bearingTo(ul.lat, ul.lon, de.lat, de.lon) - ul.hdg + 540) % 360) - 180 > 0 ? 90 : -90), 9000, 'BASE ' + lle));
  out.push(f);
  if (!corto) out.push(p(ul.lat, ul.lon, ul.hdg + 180, 10000, 'FINAL ' + lle + ' · 10 km'));
  return out;
}
function planCalcular(cual) {
  const t = planTramo(), o = planAps.salida, d = planAps.llegada, r = planRutaElegida();
  if (!t || !r || !o || o.lat == null || !d || d.lat == null) return null;
  const p = PERFILES[perfilPorIcao(planD && planD.datos && planD.datos.tipo)] || perfilActivo();
  const mia = (planD && planD.plan && planD.plan.crucero) || r.crucero;
  const sal = (cual && cual.salida) || planPistaElegida('salida'), lle = (cual && cual.llegada) || planPistaElegida('llegada');
  const u = planUmbral(d, lle) || d;
  return planAlturas({ origen: { lat: o.lat, lon: o.lon, elev: +o.elev_ft || 0 }, destino: { lat: u.lat, lon: u.lon, elev: +d.elev_ft || 0 },
    wps: planPuntosPara(r.wps, o, sal, d, lle), crucero: mia || p.crucero, fijo: !!mia, perfil: p, editados: planEditados });
}
// Lo que propone el plan para una pista, en una línea
function planTxtPista(cual, n) {
  const c = planCalcular({ [cual]: n });
  if (!c) return '';
  if (cual === 'salida') {
    const sig = c.puntos.find(q => !PLAN_DE_PISTA.test(q.id));
    return c.puntos.some(q => /^SALIDA /.test(q.id)) ? 'Derecho 10 km' + (sig ? ' y luego ' + sig.id : '') : '';
  }
  const f = c.puntos.find(q => /^FINAL /.test(q.id));
  if (!f) return '';
  return (c.puntos.some(q => /^BASE /.test(q.id)) ? 'Das la vuelta y alineas' : 'Alineas') + ' a ' + planN(km(f.falta)) + ' km, a ' + planN(f.ft) + ' ft · ' + planN(km(c.total)) + ' km de ruta';
}
// La llegada vista desde arriba: la elegida en azul y las otras apagadas, listas por si cambia el viento
function planSvgPistas(ops, sel) {
  const ap = planAps.llegada, W = 330, H = 250, e = 4.2, cos = Math.cos(ap.lat * Math.PI / 180);
  const xy = q => [W / 2 + (q.lon - ap.lon) * 111.32 * cos * e, H / 2 - (q.lat - ap.lat) * 110.57 * e];
  const linea = n => {
    const c = planCalcular({ llegada: n }), u = planUmbral(ap, n);
    if (!c || !u) return '';
    const i = c.puntos.findIndex(q => /^(BASE|FINAL) /.test(q.id)), ps = c.puntos.slice(Math.max(0, i - 1)).concat([u]).map(xy), on = n === sel;
    return '<g class="' + (on ? 'on' : '') + '"><polyline points="' + ps.map(q => q.map(v => v.toFixed(1)).join(',')).join(' ') + '"/>'
      + (on ? c.puntos.slice(i).map(q => { const [x, y] = xy(q), der = x > W - 70; return '<circle cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="4.5"/>' + (/^FINAL /.test(q.id) ? '<text x="' + (x + (der ? -8 : 8)).toFixed(1) + '" y="' + (y - 7).toFixed(1) + '"' + (der ? ' text-anchor="end"' : '') + '>' + q.id.replace(/^.* · /, '') + '</text>' : ''); }).join('') : '') + '</g>';
  };
  const pista = (ap.runways || []).filter(r => r.center && r.hdg != null).map(r => {
    const a = dest(r.center[0], r.center[1], r.hdg, Math.max(1500, r.len_m / 2)), b = dest(r.center[0], r.center[1], (r.hdg + 180) % 360, Math.max(1500, r.len_m / 2));
    const [x, y] = xy({ lat: a[1], lon: a[0] }), [x2, y2] = xy({ lat: b[1], lon: b[0] });
    return '<line x1="' + x.toFixed(1) + '" y1="' + y.toFixed(1) + '" x2="' + x2.toFixed(1) + '" y2="' + y2.toFixed(1) + '"/>';
  }).join('');
  return '<svg class="plan-svg plan-llegada" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true">' + ops.filter(o => o.n !== sel).map(o => linea(o.n)).join('') + linea(sel) + pista + '</svg>';
}
function planSvg(c) {
  const W = 690, H = 140, ini = Math.max(c.tod * 1.12, 10), elev = +(planAps.llegada && planAps.llegada.elev_ft) || 0;
  const x = nm => 24 + (ini - nm) / ini * (W - 60), y = ft => H - 22 - Math.max(0, ft - elev) / Math.max(1000, c.crucero - elev) * (H - 48);
  const nodos = [[ini, c.crucero], [c.tod, c.crucero], ...c.baja.map(p => [p.falta, p.ft]), [0, elev]];
  let s = '<polyline points="' + nodos.map(q => x(q[0]).toFixed(1) + ',' + y(q[1]).toFixed(1)).join(' ') + '" class="' + (c.baja.some(p => p.mal) ? 'mal' : '') + '"/>'
    + '<circle cx="' + x(c.tod).toFixed(1) + '" cy="' + y(c.crucero).toFixed(1) + '" r="5" class="tod"/><text x="' + x(c.tod).toFixed(1) + '" y="' + (y(c.crucero) - 10).toFixed(1) + '">Empieza a bajar · ' + planN(km(c.tod)) + ' km</text>';
  // Con muchos puntos juntos los números se pisan: se escribe solo el que cabe
  let ult = x(c.tod) - 40;
  c.baja.forEach(p => {
    const px = x(p.falta), cabe = px - ult > 58;
    s += '<circle cx="' + px.toFixed(1) + '" cy="' + y(p.ft).toFixed(1) + '" r="5.5" class="' + (p.mal ? 'mal' : '') + '"/>';
    if (cabe && px < W - 30) {
      ult = px;
      s += '<text x="' + (px + 6).toFixed(1) + '" y="' + (y(p.ft) - 9).toFixed(1) + '">' + planN(p.ft) + '</text><text class="km" text-anchor="middle" x="' + px.toFixed(1) + '" y="' + (H - 4) + '">' + planN(km(p.falta)) + ' km</text>';
    }
  });
  return '<svg class="plan-svg" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true">' + s + '</svg>';
}

// ---- Los pasos ----
function planHtmlClima() {
  const t = planTramo();
  return metarHtmlTarjeta('salida', 'Salida · ' + dspEsc(t.origen), planClima.salida) + metarHtmlTarjeta('llegada', 'Llegada · ' + dspEsc(t.destino), planClima.llegada);
}
// Lo que dice una casilla. Vacía, explica para qué es y cómo se saca; llena, si es mucho o poco.
function planCasilla(k) {
  const r = planD.revision && planD.revision.casillas[k];
  if (!r || r.estado === 'falta') return { c: '', txt: (planD.ayudas && planD.ayudas[k]) || (r && r.texto) || '' };
  return { c: r.estado === 'bien' ? 'bien' : 'mal', txt: r.texto };
}
function planTxtPeso() {
  const d = planD.datos, r = planD.revision;
  if (r && r.todo_bien) return '<b class="dsp-bien">Todo está bien.</b> Son ' + planN(planD.plan.valores.tot) + ' kg de combustible y ' + planN(d.carga_kg) + ' kg de carga. Al firmar, la app se los pone al avión.';
  const e = r ? Object.entries(r.casillas) : [], mal = e.filter(x => x[1].estado !== 'falta' && x[1].estado !== 'bien').length;
  const faltan = r ? e.filter(x => x[1].estado === 'falta' && PLAN_SUMAS.indexOf(x[0]) < 0).length : 4;
  return faltan === 4 ? 'Calcula tú las cuatro casillas. Ninguna cambia a otra, y la app suma el resto.'
    : (mal ? 'Corrige ' + (mal === 1 ? 'la roja' : 'las ' + mal + ' rojas') + '. ' : '') + (faltan ? 'Te ' + (faltan === 1 ? 'falta una' : 'faltan ' + faltan) + '.' : '');
}
function planPiePeso() {
  const btn = (acc, txt, prim) => '<button type="button" class="dsp-btn ' + (prim ? 'dsp-prim' : 'dsp-sec') + '" data-plan="' + acc + '">' + txt + '</button>';
  return planD.revision && planD.revision.todo_bien ? '<button type="button" class="dsp-btn dsp-prim" data-plan-paso="2">Sigue: Pistas</button>'
    : btn('respuesta', 'Ver respuesta') + btn('revisar', 'Revisar mis cuentas', true);
}
// Al salir de una casilla: guarda y revisa sin repintar, porque ya estás escribiendo en la otra
function planRevisarSuave() {
  if (planOcupado) { setTimeout(planRevisarSuave, 250); return Promise.resolve(false); }
  const escrito = planValores;
  return planEnviar({ valores: planValores }, true).then(ok => {
    planValores = escrito;       // lo que escribiste mientras respondía no se pisa
    const el = document.getElementById('aero-p-plan');
    if (!ok || planPaso !== 1 || dspPestana !== 'plan') { planPintar(); return ok; }
    el.querySelectorAll('.plan-cas').forEach(c => {
      const i = c.querySelector('[data-plan-val],[data-plan-suma]'), k = i.dataset.planVal || i.dataset.planSuma, r = planCasilla(k);
      if (i.dataset.planSuma) i.textContent = planSuma(k);
      // La que estás escribiendo ahora no se juzga hasta que salgas
      if (i === document.activeElement) return;
      c.classList.toggle('bien', r.c === 'bien'); c.classList.toggle('mal', r.c === 'mal');
      c.querySelector('small').textContent = r.txt;
    });
    document.getElementById('plan-peso-nota').innerHTML = planTxtPeso();
    document.getElementById('plan-pie').innerHTML = planPiePeso();
    return ok;
  });
}
function planSuma(k) {
  const v = planD.plan && planD.plan.valores;
  return planD.revision && v && v[k] != null ? planN(v[k]) : '—';
}
function planHtmlPeso() {
  const d = planD.datos;
  const casilla = ([k, nom]) => {
    const r = planCasilla(k);
    if (PLAN_SUMAS.indexOf(k) >= 0) return '<div class="plan-cas plan-suma ' + r.c + '"><span>' + nom + '<small>' + dspEsc(r.txt) + '</small></span><output data-plan-suma="' + k + '">' + planSuma(k) + '</output></div>';
    return '<label class="plan-cas ' + r.c + '"><span>' + nom + '<small>' + dspEsc(r.txt) + '</small></span><input inputmode="numeric" autocomplete="off" maxlength="9" placeholder="kg" data-plan-val="' + k
      + '" value="' + dspEsc(planValores[k] == null ? '' : planValores[k]) + '"></label>';
  };
  const dato = (n, v) => '<span>' + n + ' <b>' + v + '</b></span>';
  return '<div class="aero-sec"><div class="aero-sec-t">Tus datos<em>Cifras típicas del ' + dspEsc(d.tipo_nombre) + '</em></div><div class="plan-datos">'
    + dato('Distancia por la ruta', planN(d.nm) + ' NM') + dato('Gasta', String(d.kg_nm).replace('.', ',') + ' kg por milla') + dato('Subida', planN(d.subida_kg) + ' kg') + dato('Rodaje', planN(d.rodaje_kg) + ' kg')
    + dato('En espera', planN(d.kg_h) + ' kg por hora') + (d.alterno ? dato('Alterno', dspEsc(d.alterno.nombre) + ', a ' + planN(d.alterno.nm) + ' NM') : dato('Alterno', 'no hay cerca'))
    + dato('Avión vacío', planN(d.vacio_kg) + ' kg') + (d.pax != null ? dato('Pasajeros', d.pax + ' de ' + planN(d.carga_kg / Math.max(1, d.pax)) + ' kg') : dato('Carga', planN(d.carga_kg) + ' kg')) + '</div></div>'
    + '<div class="aero-2col"><div class="aero-sec"><div class="aero-sec-t">Combustible</div>' + PLAN_COMBUSTIBLE.map(casilla).join('') + '</div>'
    + '<div class="aero-sec"><div class="aero-sec-t">Peso del avión</div>' + PLAN_PESOS.map(casilla).join('') + '<p class="plan-nota" id="plan-peso-nota" role="status">' + planTxtPeso() + '</p></div></div>';
}
function planHtmlPistas() {
  const t = planTramo(), min = (planD.datos && planD.datos.pista_m) || 0;
  const lado = (cual, icao, tit) => {
    const ap = planAps[cual], ops = planPistas(ap, planViento(planClima[cual]), min).slice(0, 8);
    const sel = planPistaElegida(cual, ops);
    return '<div class="aero-sec"><div class="aero-sec-t">' + tit + '<em>' + dspEsc(icao) + '</em></div>' + (!ap ? '<div class="pax-vacio">Buscando…</div>'
      : !ops.length ? '<div class="pax-vacio">No tengo las pistas de este aeropuerto.</div>'
        : ops.map(o => '<button type="button" class="plan-pista' + (o.n === sel ? ' on' : '') + '" data-plan-pista="' + cual + '|' + dspEsc(o.n) + '"><b>' + dspEsc(o.n) + '</b><span>' + planTxtViento(o)
          + '<small>' + planN(o.largo) + ' m' + (o.corta ? ' · corta para tu avión' : '') + '</small>' + (pr => pr ? '<small>' + dspEsc(pr) + '</small>' : '')(planTxtPista(cual, o.n)) + '</span>' + (o.mejor ? '<em>Mejor</em>' : '') + '</button>').join('')) + '</div>';
  };
  const ops = planPistas(planAps.llegada, planViento(planClima.llegada), min).slice(0, 8);
  return '<div class="aero-2col"><div class="plan-col">' + lado('salida', t.origen, 'Despegue')
    + (ops.length && planCalcular() ? '<div class="aero-sec"><div class="aero-sec-t">Cómo llegas a ' + dspEsc(t.destino_nombre || t.destino) + '</div>' + planSvgPistas(ops, planPistaElegida('llegada', ops))
      + '<p class="plan-nota">Cada pista ya tiene su ruta. Si cambia el viento tocas la otra, también en vuelo, y la ruta del mapa se corrige sola.</p></div>' : '') + '</div>' + lado('llegada', t.destino, 'Aterrizaje') + '</div>';
}
// La que elegiste o, si no has tocado ninguna, la mejor
function planPistaElegida(cual, ops) {
  const mia = planD && planD.plan && planD.plan['pista_' + cual];
  if (mia) return mia;
  ops = ops || planPistas(planAps[cual], planViento(planClima[cual]), (planD && planD.datos && planD.datos.pista_m) || 0);
  return ops.length ? ops[0].n : null;
}
function planHtmlRuta() {
  const t = planTramo(), sel = planRutaElegida();
  const op = (acc, tit, txt, on) => '<button type="button" class="plan-op' + (on ? ' on' : '') + '" data-plan-ruta="' + dspEsc(acc) + '"><b>' + dspEsc(tit) + '</b><small>' + dspEsc(txt) + '</small></button>';
  return '<div class="aero-sec"><div class="aero-sec-t">¿Qué ruta vas a volar?</div>'
    + (planRutas.length ? planRutas.map(r => op('usar:' + r.id, r.tit, r.txt, r === sel)).join('') : '<div class="pax-vacio">Buscando rutas…</div>')
    + (planRutas.some(r => r.id === 'simbrief') ? '' : op('simbrief', 'La de simBrief', 'Tu último plan guardado'))
    + (planRutas.some(r => r.id === 'msfs') ? '' : '<p class="plan-nota">Si armas ' + dspEsc(t.origen) + ' → ' + dspEsc(t.destino) + ' en el mapa del mundo de MSFS, también sale aquí.</p>') + '</div>';
}
function planHtmlAlturas() {
  if (!planRutaLista() || planCambiarRuta) return planHtmlRuta();
  const c = planCalcular();
  if (!c) return '<div class="pax-vacio">Buscando los aeropuertos…</div>';
  const ctl = (k, campo, paso, v, u) => '<span class="plan-ctl"><button type="button" data-plan-mas="' + k + '|' + campo + '|' + (-paso) + '" aria-label="Menos">−</button><input inputmode="numeric" autocomplete="off" maxlength="6" data-plan-pt="' + k + '|' + campo
    + '" value="' + planN(v) + '"><em>' + u + '</em><button type="button" data-plan-mas="' + k + '|' + campo + '|' + paso + '" aria-label="Más">+</button></span>';
  return '<div class="aero-sec"><div class="aero-sec-t">Bajada a ' + dspEsc(planTramo().destino_nombre || planTramo().destino) + '<em><button type="button" class="dsp-chip" data-plan-ruta="cambiar">Cambiar ruta</button></em></div>' + planSvg(c) + '<p class="plan-nota">' + dspEsc(planRutaElegida().tit) + '. Las alturas no miran las montañas: compáralas con el terreno.</p></div>'
    + '<div class="aero-sec plan-pts"><div class="plan-pt"><span><b>Crucero</b></span>' + ctl('crucero', 'ft', 1000, c.crucero, 'ft') + '<span></span></div>'
    + (c.puntos.length ? c.puntos.map(p => {
      const k = planClavePunto(p);
      return '<div class="plan-pt"><span><b>' + dspEsc(p.id) + '</b><small class="' + (p.mal ? 'dsp-mal' : '') + '">' + (p.mal || 'a ' + planN(km(p.falta)) + ' km de la pista') + '</small>'
        + (p.tuyo ? '<button type="button" class="plan-tuyo" data-plan-auto="' + k + '" title="Volver a lo sugerido">TUYO ↺</button>' : '<i>' + (p.fuente ? 'DE LA RUTA' : 'AUTO') + '</i>') + '</span>'
        + ctl(k, 'ft', 500, p.ft, 'ft') + ctl(k, 'kt', 10, p.kt, 'kt') + '</div>';
    }).join('') : '<p class="plan-nota">La ruta va directa, sin puntos.</p>') + '</div>';
}
function planHtmlFirmar() {
  const v = dspDatos.estado.viaje, t = planTramo(), p = planD.plan || {}, c = planCalcular(), d = planD.datos;
  const bien = planD.revision && planD.revision.todo_bien, fir = !!p.firmado;
  const cargado = planCargadoDe(Object.assign({}, t, { plan: p })) || (fir ? planCargadoDe(t) : null);
  const piloto = String((dspDatos.perfil && dspDatos.perfil.nombre) || '').trim().split(/\s+/)[0];
  const tab = (tits, vals) => '<table><tr>' + tits.map(x => '<th>' + x + '</th>').join('') + '</tr><tr>' + vals.map(x => '<td>' + x + '</td>').join('') + '</tr></table>';
  let h = tab(['Combustible', d.pax != null ? 'Pasajeros' : 'Carga', 'Pistas', 'Crucero', 'Alterno'],
    [bien ? planN(p.valores.tot) + ' kg' : '—', d.pax != null ? d.pax : planN(d.carga_kg) + ' kg', dspEsc(planPistaElegida('salida') || '—') + ' → ' + dspEsc(planPistaElegida('llegada') || '—'),
      c ? planN(c.crucero) + ' ft' : '—', d.alterno ? dspEsc(d.alterno.icao) : '—']);
  // De a seis puntos por fila: una ruta larga no cabe en una sola
  for (let i = 0; c && i < c.puntos.length; i += 6) {
    const g = c.puntos.slice(i, i + 6);
    h += tab(g.map(q => dspEsc(q.id)), g.map(q => planN(q.ft) + '<br>' + q.kt + ' kt'));
  }
  h += '<div class="plan-firma">' + planFirma(fir ? piloto : '', 'Capitán') + planFirma(fir ? String(planD.copiloto || '').split(' ')[0] : '', 'Copiloto') + '</div>';
  const falta = [bien ? null : 'el peso', planPistaElegida('salida') && planPistaElegida('llegada') ? null : 'las pistas'].filter(Boolean);
  return planHtmlHoja(v, 'Plan de vuelo', t.vuelo + ' · ' + t.origen + ' → ' + t.destino, h) + '<p class="plan-nota">'
    + (fir ? '<b class="dsp-bien">Plan firmado.</b> ' + (cargado ? planTxtCargado(cargado) : 'Cuando el avión esté en la puerta le pongo ' + planN(p.valores.tot) + ' kg de combustible y ' + planN(d.carga_kg) + ' kg de carga, y la ruta pasa al mapa.')
      : falta.length ? 'Te falta ' + falta.join(' y ') + '.' : c ? 'Todo listo para firmar.' : 'Puedes firmar sin ruta, pero el plan queda sin alturas.') + '</p>';
}
function planHtml() {
  const t = planTramo();
  if (!t) return '<div class="aero-vacio">' + AERO_ICONO_AVION + '<b>Sin vuelo asignado</b><p>Pide un viaje y aquí lo preparas.</p></div>';
  if (!planD) return (planError ? '<div class="dsp-error">' + dspEsc(planError) + '</div>' : '<div class="hist-empty">Cargando…</div>');
  if (!planD.datos) return '<div class="aero-vacio">' + AERO_ICONO_AVION + '<b>No puedo preparar este vuelo</b><p>No tengo los pesos de este avión.</p></div>';
  const fir = planD.plan && planD.plan.firmado, bien = planD.revision && planD.revision.todo_bien;
  const listo = [!!(planClima.salida && planClima.llegada), !!bien, !!(planD.plan && planD.plan.pista_salida && planD.plan.pista_llegada), planRutaLista(), !!fir];
  const sig = '<button type="button" class="dsp-btn dsp-prim" data-plan-paso="' + (planPaso + 1) + '">Sigue: ' + PLAN_PASOS[planPaso + 1] + '</button>';
  const btn = (acc, txt, prim) => '<button type="button" class="dsp-btn ' + (prim ? 'dsp-prim' : 'dsp-sec') + '" data-plan="' + acc + '"' + (planOcupado ? ' disabled' : '') + '>' + txt + '</button>';
  const pie = planPaso === 1 ? '<span id="plan-pie">' + planPiePeso() + '</span>'
    : planPaso === 3 ? (Object.keys(planEditados).length && planRutaLista() ? btn('auto', 'Todo en auto') : '') + sig
      : planPaso === 4 ? (fir ? btn('cargar', planOcupado ? 'Cargando…' : 'Cargar el avión ya') + '<button type="button" class="dsp-btn dsp-prim" data-acc="pestana" data-p="momento">Listo</button>' : btn('firmar', 'Firmar el plan', true)) : sig;
  return '<div class="plan-cab"><b>' + dspEsc(t.vuelo) + ' · ' + dspEsc(t.origen_nombre || t.origen) + ' → ' + dspEsc(t.destino_nombre || t.destino) + '</b><small>Sale ' + dspHora(t.std) + '</small></div>'
    + '<div class="plan-pasos">' + PLAN_PASOS.map((p, i) => '<button type="button" class="' + (i === planPaso ? 'on' : listo[i] ? 'ya' : '') + '" data-plan-paso="' + i + '">' + (listo[i] && i !== planPaso ? '✓ ' : '') + p + '</button>').join('') + '</div>'
    + (planError ? '<div class="dsp-error">' + dspEsc(planError) + '</div>' : '')
    + [planHtmlClima, planHtmlPeso, planHtmlPistas, planHtmlAlturas, planHtmlFirmar][planPaso]()
    + '<div class="dsp-acciones">' + (planPaso ? '<button type="button" class="dsp-btn dsp-sec" data-plan-paso="' + (planPaso - 1) + '">Atrás</button>' : '') + pie + '</div>';
}
// En la Llegada: lo que calculaste contra lo que gastó el avión
function planHtmlContra(est) {
  const v = est && est.viaje, t = v && v.tramos && v.tramos[(est.tramo || 0) - 1], c = t && t.plan_contra;
  if (!c || c.gastado_kg == null) return '';
  const dif = c.gastado_kg - c.viaje_kg;
  return '<div class="aero-sec"><div class="aero-sec-t">Tu plan contra lo que pasó</div><div class="plan-contra"><span>Calculaste <b>' + planN(c.viaje_kg) + ' kg</b></span><span>Gastaste <b>' + planN(c.gastado_kg)
    + ' kg</b></span><span class="' + (dif > c.viaje_kg * .1 ? 'dsp-mal' : 'dsp-bien') + '">' + (dif > 0 ? planN(dif) + ' kg más' : dif < 0 ? planN(-dif) + ' kg menos' : 'exacto') + '</span></div></div>';
}

// ---- DOM y pedidos ----
function planPintar() {
  const el = document.getElementById('aero-p-plan');
  if (!el || dspPestana !== 'plan') return;
  // Al repintar se pierden el cursor y el desplazamiento: quedan donde estaban
  const y = el.scrollTop;
  el.innerHTML = planHtml();
  el.scrollTop = y;
}
const planTxtPuntos = ids => !ids.length ? 'Directa, sin puntos' : ids.length > 7 ? ids.slice(0, 3).join(' → ') + ' … ' + ids.slice(-2).join(' → ') + ' · ' + ids.length + ' puntos' : ids.join(' → ');
function planRecibir(d) {
  const otro = !planD || planD.clave !== d.clave;
  planD = d;
  if (d.plan && d.plan.valores) planValores = Object.fromEntries(Object.entries(d.plan.valores).filter(e => e[1] != null).map(e => [e[0], planN(e[1])]));
  else if (otro) planValores = {};
  if (otro) {
    planEditados = {}; planClima = {}; planAps = {}; planCambiarRuta = false; planPaso = 0; planRutas = []; planRutaId = null;
    const mios = ((d.plan && d.plan.puntos) || []).filter(p => !PLAN_DE_PISTA.test(p.id));
    if (d.plan && d.plan.puntos) planPonerOpcion({ id: 'guardada', tit: 'La que guardaste', txt: planTxtPuntos(mios.map(p => p.id)), wps: mios.map(p => ({ name: p.id, lat: p.lat, lon: p.lon, alt: p.alt })) });
    ((d.plan && d.plan.puntos) || []).filter(p => p.tuyo).forEach(p => { planEditados[planClavePunto(p)] = { ft: p.ft, kt: p.kt }; });
  }
  return otro;
}
// Guarda en el servidor. Si falla, no se da nada por hecho: queda el aviso y lo escrito.
function planEnviar(cambios, callado, cargar) {
  if (planOcupado) return Promise.resolve(false);
  planOcupado = true;
  if (cargar) planPintar();            // tarda unos 10 s: el botón lo dice
  return fetch(cargar ? '/api/despacho/cargar' : '/api/despacho/plan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ clave: planD && planD.clave }, cambios)) })
    .then(r => r.json().catch(() => null).then(d => {
      planOcupado = false;
      if (!r.ok || !d || !d.ok) { planError = (d && d.motivo) || 'No se pudo guardar.'; planPintar(); return false; }
      planError = null; planRecibir(d); if (!callado) planPintar(); return true;
    })).catch(() => { planOcupado = false; planError = 'Sin conexión con la app.'; planPintar(); return false; });
}
function planPedir() {
  planError = null; planPintar();
  const pedir = url => fetch(url).then(r => (r && r.ok ? r.json() : null)).catch(() => null);
  return pedir('/api/despacho/plan').then(d => {
    if (!d) { planD = null; planError = 'Sin conexión con la app.'; planPintar(); return; }
    planRecibir(d); planPintar();
    const t = planTramo();
    if (planPasoPedido != null) { planPaso = planPasoPedido; planPasoPedido = null; planPintar(); }
    if (!t || !d.datos) return;
    const k = d.clave, si = fn => x => { if (planD && planD.clave === k) { fn(x); planPintar(); } };
    const nada = { ok: false, motivo: 'Sin conexión con la app.' };
    [['salida', t.origen], ['llegada', t.destino]].forEach(([c, icao]) => {
      pedir('/api/metar?icao=' + encodeURIComponent(icao)).then(si(x => { planClima[c] = x || nada; }));
      if (!planAps[c]) pedir('/api/airport?icao=' + encodeURIComponent(icao)).then(si(x => { planAps[c] = x || {}; planBuscarRutas(k); }));
    });
    planBuscarRutas(k);
    pedir('/api/msfs_plan').then(si(x => {
      if (!x || !x.ok || x.departure !== t.origen || x.destination !== t.destino) return;
      const w = (x.waypoints || []).filter(q => q.lat != null && q.lon != null && q.id !== x.departure && q.id !== x.destination);
      planPonerOpcion({ id: 'msfs', tit: 'La que armaste en MSFS', txt: planTxtPuntos(w.map(q => q.id)), wps: w.map(q => ({ name: q.id, lat: q.lat, lon: q.lon, alt: q.alt_ft })), crucero: x.cruise_alt || null });
    }));
  });
}
// Las rutas que calcula la app, de aeropuerto a aeropuerto: no hace falta que el avión esté cargado
let planRutasPedidas = null;
function planBuscarRutas(k) {
  const o = planAps.salida, d = planAps.llegada, t = planTramo();
  if (!t || !o || !d || o.lat == null || d.lat == null || (planRutasPedidas === k && planRutas.some(r => /^app/.test(r.id)))) return;
  if (planRutasPedidas === k + '…') return;
  planRutasPedidas = k + '…';
  // La del mapa también sirve si ya la tenías puesta (con tus puntos de «Añadir puntos»)
  const mapa = routeTarget && routeTarget.icao === t.destino ? routeWaypoints.filter(w => !w.app && !PLAN_DE_PISTA.test(w.name || '')) : [];
  if (mapa.length && cur && haversineNM(cur.lat, cur.lng, o.lat, o.lon) < 10) planPonerOpcion({ id: 'mapa', tit: 'La que tienes en el mapa', txt: planTxtPuntos(mapa.map((w, i) => w.name || 'Punto ' + (i + 1))), wps: mapa.map(w => ({ name: w.name, lat: w.lat, lon: w.lon, alt: w.alt })) });
  const q = 'lat=' + o.lat + '&lon=' + o.lon + '&dlat=' + d.lat + '&dlon=' + d.lon, pedir = u => fetch(u + q).then(r => (r && r.ok ? r.json() : null)).catch(() => null);
  const poner = (i, tit, w, nm) => planPonerOpcion({ id: 'app' + i, tit: tit, txt: (nm ? planN(km(nm)) + ' km · ' : '') + planTxtPuntos(w.map(x => x.id)), wps: w.map(x => ({ name: x.id, lat: x.lat, lon: x.lon })) });
  return pedir('/api/genroute_awy?').then(a => (a && a.ok ? a.options : pedir('/api/genroute?').then(v => (v && v.ok ? [{ waypoints: v.waypoints, distance_nm: v.distance_nm, vor: true }] : [])))).then(ops => {
    planRutasPedidas = k;
    if (!planD || planD.clave !== k) return;
    (ops || []).forEach((x, i) => poner(i, x.vor ? 'Por radioayudas' : (x.airways || []).length ? 'Por aerovías ' + x.airways.slice(0, 4).join(' · ') : 'Por la app', x.waypoints || [], x.distance_nm));
    if (!(ops || []).length) poner(0, 'Directa', [], null);
    planPintar();
  });
}
function planPuntosGuardar() { return planPuntosDe(planCalcular()); }
function planPuntosDe(c) {
  if (!c) return {};
  return { crucero: c.crucero, puntos: c.puntos.map(p => ({ id: p.id, lat: p.lat, lon: p.lon, ft: p.ft, kt: p.kt, tuyo: p.tuyo, alt: p.alt || null })) };
}
// ---- La ruta del plan, en el mapa ----
// En tierra va entera. En vuelo solo se cambia la aproximación: lo que falta de la ruta se queda.
function planAlMapa(plan, t, soloLlegada) {
  const n = plan.pista_llegada, icao = t.destino;
  const poner = ap => {
    const u = ap && planUmbral(ap, n);
    if (!u || !cur) return false;
    const antes = soloLlegada && routeTarget && routeTarget.icao === icao ? routeWaypoints.filter(w => !w.app).map(w => ({ id: w.name, lat: w.lat, lon: w.lon, ft: w.alt })) : null;
    const lista = antes ? antes.concat(plan.puntos.filter(p => /^(BASE|FINAL) /.test(p.id))) : plan.puntos;
    pistasCache[icao] = ap.runways;
    aplicarRuta(icao, u.lat, u.lon, lista.map(p => ({ id: p.id, lat: p.lat, lon: p.lon, alt_ft: p.ft })));
    // «Aproximar» del mapa reemplaza estos, como si los hubiera puesto él
    routeWaypoints.forEach(w => { if (/^(BASE|FINAL) /.test(w.name || '')) w.app = true; });
    routeTarget.pista = n; routeTarget.hdg = u.hdg;
    if (plan.crucero) cruceroManual = plan.crucero;
    drawRoute(); syncProgressButton();
    return true;
  };
  if (planAps.llegada && planAps.llegada.runways && planD && planD.plan && planD.clave.indexOf(plan.par) >= 0) return Promise.resolve(poner(planAps.llegada));
  return fetch('/api/airport?icao=' + encodeURIComponent(icao)).then(r => (r.ok ? r.json() : null)).then(poner).catch(() => false);
}
// Cada 5 s, sin pedir nada: firmado y con el avión en su puerta, la ruta pasa al mapa una sola vez. Si
// después la cambias en el mapa, se queda la tuya.
let planMapaOcupado = false, planVientoVisto = null;
function planVigilar() {
  const t = planTramo(), p = t && t.plan, s = lastState;
  if (!p || !p.firmado || p.par !== t.origen + '-' + t.destino || !p.puntos || !s || !s.connected || s.sin_posicion || !cur || planMapaOcupado) return Promise.resolve(false);
  if (!s.on_ground) return planVigilarViento(t, p);
  if (t.origen_lat == null || haversineNM(cur.lat, cur.lng, t.origen_lat, t.origen_lon) > 5) return Promise.resolve(false);
  const firma = p.par + '|' + t.vuelo + '|' + p.pista_llegada + '|' + p.puntos.map(q => q.lat + ',' + q.lon + ',' + q.ft).join(';');
  let ya = null;
  try { ya = localStorage.getItem('planEnMapa'); } catch (e) { /* sin memoria: se repite al recargar y no pasa nada */ }
  if (ya === firma || planVigilar.ultima === firma) return Promise.resolve(false);
  planMapaOcupado = true;
  return planAlMapa(p, t).then(ok => {
    planMapaOcupado = false;
    if (!ok) return false;
    planVigilar.ultima = firma;
    try { localStorage.setItem('planEnMapa', firma); } catch (e) { /* ídem */ }
    aeroAviso('Plan de vuelo', 'Tu ruta ya está en el mapa, con llegada a la pista ' + p.pista_llegada + '.', 7000);
    return true;
  });
}
// Un solo METAR por tramo, llegando: si la pista del plan quedó con viento de cola, avisa a tiempo
function planVigilarViento(t, p) {
  const k = t.vuelo + '|' + p.par;
  if (planVientoVisto === k || !routeTarget || routeTarget.icao !== t.destino || haversineNM(cur.lat, cur.lng, routeTarget.lat, routeTarget.lon) > 120) return Promise.resolve(false);
  planVientoVisto = k;
  const pedir = u => fetch(u + encodeURIComponent(t.destino)).then(r => (r.ok ? r.json() : null)).catch(() => null);
  return Promise.all([pedir('/api/metar?icao='), pedir('/api/airport?icao=')]).then(([m, ap]) => {
    const ops = planPistas(ap, planViento(m), (planD && planD.datos && planD.datos.pista_m) || 1500), mia = ops.find(o => o.n === p.pista_llegada);
    if (!mia || mia.frente == null || mia.frente > -5 || !ops[0].mejor || ops[0].n === mia.n) return false;
    aeroAviso('Plan de vuelo', 'En ' + (t.destino_nombre || t.destino) + ' la ' + mia.n + ' tiene ' + -mia.frente + ' kt de cola. Te conviene la ' + ops[0].n + ': cámbiala en el modo aerolínea.', 12000);
    return true;
  });
}
// En vuelo: por dónde vas a aterrizar y el botón para cambiarla
function planHtmlVuelo() {
  const t = planTramo(), p = t && t.plan;
  const pil = routeTarget || pilEstado() ? pilHtml() : '';
  if (!p || !p.firmado || p.par !== t.origen + '-' + t.destino) return pil;
  return pil + '<div class="dsp-plan-sugerido"><span>Aterrizas por la pista <b>' + dspEsc(p.pista_llegada) + '</b></span><button type="button" class="dsp-btn dsp-sec" data-plan="pista">Cambiar pista</button></div>';
}
// ---- Piloto automático: sigue la ruta del mapa (server/piloto.py) ----
// La página solo le pasa los puntos y le avisa si cambian; vuela el servidor. Solo los manda la pantalla
// que lo activó: otra abierta con otro mapa le cambiaría la ruta.
let pilMio = (() => { try { return localStorage.getItem('piloto.mio') === '1'; } catch (e) { return false; } })();
let pilEnviada = '', pilVisto = null, pilOcupado = false, pilMotivo = '';
function pilSerMio(si) { pilMio = si; try { localStorage.setItem('piloto.mio', si ? '1' : '0'); } catch (e) { /* sin memoria: al recargar no sigue los cambios */ } }
function pilEstado() { const p = typeof lastState !== 'undefined' && lastState && lastState.piloto; return p && p.estado !== 'fin' ? p : null; }
function pilRuta() {
  if (!routeTarget) return null;
  const t = planTramo(), p = t && t.plan, vale = p && p.firmado && p.par === t.origen + '-' + t.destino && routeTarget.icao === t.destino && p.puntos;
  const alturas = {};
  if (vale) {
    // De bajada = en la segunda mitad y por debajo del crucero; las demás alturas son de la subida
    const ps = p.puntos.concat([routeTarget]), falta = [0];
    for (let i = ps.length - 2; i >= 0; i--) falta.unshift(falta[0] + haversineNM(ps[i].lat, ps[i].lon, ps[i + 1].lat, ps[i + 1].lon));
    p.puntos.forEach((q, i) => { alturas[planClavePunto(q)] = { ft: q.ft, tuyo: !!q.tuyo, baja: falta[i] < falta[0] / 2 && q.ft < p.crucero }; });
  }
  const puntos = routeWaypoints.map(w => Object.assign({ id: w.name || 'el punto', lat: w.lat, lon: w.lon, ft: null }, alturas[planClavePunto(w)]));
  puntos.push({ id: 'la pista' + (routeTarget.pista ? ' ' + routeTarget.pista : ''), lat: routeTarget.lat, lon: routeTarget.lon, ft: null });
  return { puntos: puntos, crucero: vale ? cruceroManual || p.crucero : null };
}
function pilPedir(cuerpo) {
  return fetch('/api/piloto', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(cuerpo) })
    .then(r => r.json().catch(() => null).then(d => (r.ok && d && d.ok ? d : { ok: false, motivo: (d && d.motivo) || 'La app no contestó. Intenta otra vez.' })))
    .catch(() => ({ ok: false, motivo: 'Sin conexión con la app.' }));
}
function pilPrender(si) {
  if (pilOcupado) return Promise.resolve(false);
  const r = si ? pilRuta() : null;
  if (si && !r) { pilMotivo = 'Primero pon una ruta en el mapa.'; pilPintar(); aeroAviso('Piloto automático', pilMotivo, 6000); return Promise.resolve(false); }
  pilOcupado = true; pilMotivo = ''; pilPintar();
  return pilPedir(si ? Object.assign({ prender: true, control: copManeja }, r) : { prender: false }).then(d => {
    pilOcupado = false;
    if (!d.ok) { pilMotivo = d.motivo; aeroAviso('Piloto automático', d.motivo, 7000); }
    else {
      if (lastState) lastState.piloto = d.piloto;
      if (si) { pilSerMio(true); pilEnviada = JSON.stringify(r); pilVisto = d.piloto ? d.piloto.n - (d.piloto.texto ? 1 : 0) : null; }
      pilVigilar();
    }
    pilPintar();
    return d.ok;
  });
}
// Una vez por segundo: cuenta lo que pasó, quita del mapa los puntos ya volados y pasa los cambios
function pilVigilar() {
  const s = typeof lastState !== 'undefined' && lastState, p = s && s.piloto;
  if (!s) return Promise.resolve(false);
  if (!p) {
    if (pilMio && s.connected && pilVisto !== null) {
      pilSerMio(false); pilVisto = null;
      aeroAviso('Piloto automático', 'La app se reinició y dejé de seguir la ruta. Actívame otra vez si quieres.', 9000);
    }
    pilPintar();
    return Promise.resolve(false);
  }
  if (pilVisto !== null && p.n !== pilVisto && p.texto) {
    aeroAviso('Piloto automático', p.texto, 9000);
    if (pilMio) copDecir(p.texto);
  }
  pilVisto = p.n;
  if (p.estado === 'fin') { if (pilMio) pilSerMio(false); pilPintar(); return Promise.resolve(false); }
  pilPintar();
  if (!pilMio || pilOcupado) return Promise.resolve(false);
  // Un giro anticipado pasa lejos del punto y el mapa solo quita los que se sobrevuelan
  const ya = routeWaypoints.filter(w => (p.hechos || []).indexOf(planClavePunto(w)) >= 0);
  if (ya.length) {
    ya.forEach(w => w.marker.remove());
    routeWaypoints = routeWaypoints.filter(w => ya.indexOf(w) < 0);
    drawRoute();
  }
  const r = pilRuta(), firma = JSON.stringify(r);
  if (!r || firma === pilEnviada) return Promise.resolve(false);
  pilOcupado = true;
  return pilPedir(r).then(d => { pilOcupado = false; if (d.ok) pilEnviada = firma; return d.ok; });
}
function pilHtmlDentro() {
  const p = pilEstado(), n = x => (+x).toLocaleString('es', { useGrouping: 'always' });
  let txt = pilMotivo || 'Sigue la ruta del mapa girando el rumbo y la altura. La velocidad, los flaps y el tren son tuyos.';
  if (p && p.estado === 'armado') txt = 'Listo. Despega tú y a 1.000 pies del suelo tomo la ruta.';
  else if (p) {
    const alt = lastState.alt, mov = p.alt == null || alt == null ? '' : Math.abs(p.alt - alt) < 250 ? ' · ' + n(p.alt) + ' ft' : (p.alt > alt ? ' · subiendo a ' : ' · bajando a ') + n(p.alt) + ' ft';
    txt = 'Voy a ' + p.a + (p.nm != null ? ', a ' + n(Math.round(km(p.nm))) + ' km' : '') + (p.rumbo ? ' · rumbo ' + String(p.rumbo).padStart(3, '0') : '') + (p.alturas ? mov : ' · la altura es tuya');
  }
  return '<span><b>Piloto automático</b><small>' + dspEsc(txt) + '</small></span><button type="button" class="dsp-btn ' + (p ? 'dsp-sec' : 'dsp-prim') + '" data-plan="' + (p ? 'soltar' : 'seguir') + '"'
    + (pilOcupado ? ' disabled' : '') + '>' + (p ? 'Soltar' : 'Activar') + '</button>';
}
function pilHtml() { return '<div class="dsp-plan-sugerido pil-caja" role="status">' + pilHtmlDentro() + '</div>'; }
// Solo si cambió: repintar cada segundo se comería un toque a medias
function pilPintar() {
  const h = pilHtmlDentro();
  document.querySelectorAll('.pil-caja').forEach(el => { if (el.dataset.h !== h) { el.dataset.h = h; el.innerHTML = h; } });
}
function planElegirPista(cual, n) {
  const firmado = !!planD.plan.firmado, c = planCalcular({ [cual]: n });
  // Cambiar de pista no cambia el peso: un plan firmado sigue firmado, con sus puntos nuevos
  const cambios = { pistas: { salida: planPistaElegida('salida'), llegada: planPistaElegida('llegada'), [cual]: n } };
  if (firmado && c) Object.assign(cambios, planPuntosDe(c), { cambio_pista: true });
  return planEnviar(cambios).then(ok => {
    if (!ok || !firmado) return ok;
    dspPedir('/api/despacho');
    return lastState && lastState.on_ground === false && cual === 'llegada' ? planAlMapa(planD.plan, planTramo(), true) : ok;
  });
}
function planCambiarPunto(k, campo, v) {
  if (!isFinite(v)) { planPintar(); return; }
  const c = planCalcular();
  if (!c) return;
  if (k === 'crucero') planD.plan = Object.assign({}, planD.plan, { crucero: Math.max(3000, Math.min(60000, Math.round(v / 500) * 500)) });
  else {
    const p = c.puntos.find(x => planClavePunto(x) === k);
    if (!p) return;
    const e = { ft: p.ft, kt: p.kt };
    e[campo] = campo === 'ft' ? Math.max(0, Math.min(60000, Math.round(v / 100) * 100)) : Math.max(40, Math.min(600, Math.round(v)));
    if (e.ft === p.ftAuto && e.kt === p.ktAuto) delete planEditados[k]; else planEditados[k] = e;
  }
  planPintar(); planGuardarLuego();
}
// Varios toques seguidos en + son un solo guardado
let planTimer = null;
function planGuardarLuego() {
  clearTimeout(planTimer);
  planTimer = setTimeout(function va() {
    if (planOcupado) { planTimer = setTimeout(va, 400); return; }
    planEnviar(planPuntosGuardar());
  }, 700);
}
function planTraerRuta(acc) {
  if (acc === 'cambiar') { planCambiarRuta = true; planPintar(); return Promise.resolve(true); }
  planError = null;
  if (acc.indexOf('usar:') === 0) return planUsarRuta(acc.slice(5));
  const t = planTramo();
  return fetch('/api/simbrief', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ usuario: '' }) }).then(r => r.json().catch(() => null)).then(d => {
    const p = d && d.ok && d.plan;
    if (!p) planError = (d && d.motivo) || 'No pude traer el plan de simBrief. Revisa el usuario en el engranaje.';
    else if (p.origen !== t.origen || p.destino !== t.destino) planError = 'Tu plan de simBrief es ' + p.origen + ' → ' + p.destino + ', no este vuelo.';
    else {
      planPonerOpcion({ id: 'simbrief', tit: 'La de simBrief', txt: planTxtPuntos(p.waypoints.map(w => w.id)), wps: p.waypoints.map(w => ({ name: w.id, lat: w.lat, lon: w.lon, alt: w.alt_ft })), crucero: p.crucero_ft || null });
      return planUsarRuta('simbrief');
    }
    planPintar(); return false;
  }).catch(() => { planError = 'Sin conexión con la app.'; planPintar(); return false; });
}
// Otra ruta trae su propio crucero; el que habías puesto era para la anterior
function planUsarRuta(id) {
  const r = planRutas.find(x => x.id === id);
  if (!r) return Promise.resolve(false);
  planRutaId = id; planCambiarRuta = false;
  if (r.crucero) planD.plan = Object.assign({}, planD.plan, { crucero: r.crucero });
  planPintar(); planGuardarLuego();
  return Promise.resolve(true);
}
function planAccion(acc) {
  if (acc === 'papel') {
    return planEnviar({ papel: true }).then(ok => {
      if (!ok) { dspPintar(); return; }
      return dspPedir('/api/despacho').then(() => aeroPestana('plan'));
    });
  }
  if (acc === 'seguir' || acc === 'soltar') return pilPrender(acc === 'seguir');
  if (acc === 'pista') { planPasoPedido = 2; aeroPestana('plan'); return Promise.resolve(true); }
  if (acc === 'revisar') return planEnviar({ valores: planValores });
  if (acc === 'cargar') return planEnviar({}, false, true).then(ok => { if (ok) dspPedir('/api/despacho'); return ok; });
  if (acc === 'respuesta') return planEnviar({ respuesta: true });
  if (acc === 'auto') { planEditados = {}; planPintar(); planGuardarLuego(); return Promise.resolve(true); }
  if (acc === 'firmar') {
    clearTimeout(planTimer);
    return planEnviar(Object.assign({ firmar: true, pistas: { salida: planPistaElegida('salida'), llegada: planPistaElegida('llegada') } }, planPuntosGuardar())).then(ok => {
      if (ok) dspPedir('/api/despacho').then(planVigilar);
      return ok;
    });
  }
  return Promise.resolve(false);
}
(function planEnganchar() {
  const modal = document.getElementById('aero-modal');
  if (!modal) return;
  setInterval(planVigilar, 5000);
  setInterval(pilVigilar, 1000);
  document.addEventListener('aero-pestana', e => { if (e.detail === 'plan') planPedir(); });
  modal.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-plan],[data-plan-paso],[data-plan-pista],[data-plan-ruta],[data-plan-mas],[data-plan-auto]');
    const plan = document.getElementById('aero-p-plan');
    if (!b) {
      const tok = e.target.closest && e.target.closest('#aero-p-plan [data-metar-tok]');
      if (tok) { metarSel = metarSel === tok.dataset.metarTok ? null : tok.dataset.metarTok; planPintar(); }
      return;
    }
    const s = b.dataset;
    if (s.plan) planAccion(s.plan);
    else if (s.planPaso) {
      // Las pistas recomendadas quedan elegidas al pasar por el paso, no solo al tocarlas
      const elegir = planPaso === 2 && planD && !(planD.plan.pista_salida && planD.plan.pista_llegada);
      planPaso = Math.max(0, Math.min(4, +s.planPaso)); planError = null; planPintar();
      if (plan) plan.scrollTop = 0;
      if (elegir) planEnviar({ pistas: { salida: planPistaElegida('salida'), llegada: planPistaElegida('llegada') } });
    } else if (s.planPista) {
      const [cual, n] = s.planPista.split('|');
      planElegirPista(cual, n);
    } else if (s.planRuta) planTraerRuta(s.planRuta);
    else if (s.planAuto) { delete planEditados[s.planAuto]; planPintar(); planGuardarLuego(); }
    else if (s.planMas) {
      const [k, campo, paso] = s.planMas.split('|'), c = planCalcular();
      const p = c && (k === 'crucero' ? { ft: c.crucero } : c.puntos.find(x => planClavePunto(x) === k));
      if (p) planCambiarPunto(k, campo, p[campo] + +paso);
    }
  });
  modal.addEventListener('input', e => {
    const k = e.target.dataset && e.target.dataset.planVal;
    if (!k) return;
    // Sin repintar: se perdería el cursor. Solo se apaga el color de la casilla, que ya no vale.
    planValores[k] = e.target.value;
    const c = e.target.closest('.plan-cas');
    if (c) c.classList.remove('bien', 'mal');
  });
  modal.addEventListener('change', e => {
    if (e.target.dataset && e.target.dataset.planVal) { planRevisarSuave(); return; }
    const k = e.target.dataset && e.target.dataset.planPt;
    if (!k) return;
    const [punto, campo] = k.split('|'), txt = e.target.value.replace(/\D/g, '');
    planCambiarPunto(punto, campo, txt ? +txt : NaN);
  });
  modal.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || !e.target.dataset) return;
    if (e.target.dataset.planVal) planAccion('revisar');
    else if (e.target.dataset.planPt) e.target.blur();
  });
})();
