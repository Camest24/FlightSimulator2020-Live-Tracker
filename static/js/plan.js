// El papel de la asignación y el plan de vuelo del tramo que toca (2026-12-22, dibujo aprobado en
// design/plan-de-vuelo.html). Cinco pasos: Clima, Peso, Pistas, Alturas y Firmar. Las cuentas de
// peso las hace el usuario, que quiere aprender, y server/plan_vuelo.py dice cuáles están bien.
// Las alturas salen de la ruta que ya está en el mapa: una por punto, y cada una se puede cambiar.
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
let planClima = {}, planAps = {}, planMsfs = null;
let planError = null, planOcupado = false, planCambiarRuta = false;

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
function planRutaLista() {
  const t = planTramo();
  return !!(t && typeof routeTarget !== 'undefined' && routeTarget && routeTarget.icao === t.destino);
}
function planCalcular() {
  const t = planTramo(), o = planAps.salida, d = planAps.llegada;
  if (!t || !planRutaLista() || !o || o.lat == null) return null;
  const p = PERFILES[perfilPorIcao(planD && planD.datos && planD.datos.tipo)] || perfilActivo();
  const mia = cruceroManual || (planD && planD.plan && planD.plan.crucero) || cruceroPlan;
  return planAlturas({ origen: { lat: o.lat, lon: o.lon, elev: +o.elev_ft || 0 },
    destino: { lat: routeTarget.lat, lon: routeTarget.lon, elev: +(d && d.elev_ft) || 0 },
    wps: routeWaypoints, crucero: mia || p.crucero, fijo: !!mia, perfil: p, editados: planEditados });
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
          + '<small>' + planN(o.largo) + ' m' + (o.corta ? ' · corta para tu avión' : '') + '</small></span>' + (o.mejor ? '<em>Mejor</em>' : '') + '</button>').join('')) + '</div>';
  };
  return '<div class="aero-2col">' + lado('salida', t.origen, 'Despegue') + lado('llegada', t.destino, 'Aterrizaje') + '</div>';
}
// La que elegiste o, si no has tocado ninguna, la mejor
function planPistaElegida(cual, ops) {
  const mia = planD && planD.plan && planD.plan['pista_' + cual];
  if (mia) return mia;
  ops = ops || planPistas(planAps[cual], planViento(planClima[cual]), (planD && planD.datos && planD.datos.pista_m) || 0);
  return ops.length ? ops[0].n : null;
}
function planHtmlRuta() {
  const t = planTramo(), m = planMsfs;
  const juego = m && m.ok && m.departure === t.origen && m.destination === t.destino;
  const op = (acc, tit, txt, prim) => '<button type="button" class="plan-op' + (prim ? ' on' : '') + '" data-plan-ruta="' + acc + '"><b>' + tit + '</b><small>' + txt + '</small></button>';
  return '<div class="aero-sec"><div class="aero-sec-t">¿Qué ruta vas a volar?</div>'
    + (juego ? op('msfs', 'La que armaste en MSFS', m.waypoints.filter(w => w.id !== m.departure && w.id !== m.destination).length + ' puntos' + (m.cruise_alt ? ' · crucero ' + planN(m.cruise_alt) + ' ft' : ''), true)
      : '<p class="plan-nota">Si armas ' + dspEsc(t.origen) + ' → ' + dspEsc(t.destino) + ' en el mapa del mundo de MSFS, sale aquí con sus puntos.</p>')
    + op('app', 'Una que calcule la app', 'Por aerovías o radioayudas; la escoges en el mapa y vuelves', !juego) + op('simbrief', 'La de simBrief', 'Tu último plan guardado') + '</div>';
}
function planHtmlAlturas() {
  if (!planRutaLista() || planCambiarRuta) return planHtmlRuta();
  const c = planCalcular();
  if (!c) return '<div class="pax-vacio">Buscando los aeropuertos…</div>';
  const ctl = (k, campo, paso, v, u) => '<span class="plan-ctl"><button type="button" data-plan-mas="' + k + '|' + campo + '|' + (-paso) + '" aria-label="Menos">−</button><input inputmode="numeric" autocomplete="off" maxlength="6" data-plan-pt="' + k + '|' + campo
    + '" value="' + planN(v) + '"><em>' + u + '</em><button type="button" data-plan-mas="' + k + '|' + campo + '|' + paso + '" aria-label="Más">+</button></span>';
  return '<div class="aero-sec"><div class="aero-sec-t">Bajada a ' + dspEsc(planTramo().destino_nombre || planTramo().destino) + '<em><button type="button" class="dsp-chip" data-plan-ruta="cambiar">Cambiar ruta</button></em></div>' + planSvg(c) + '</div>'
    + '<div class="aero-sec plan-pts"><div class="plan-pt"><span><b>Crucero</b></span>' + ctl('crucero', 'ft', 1000, c.crucero, 'ft') + '<span></span></div>'
    + (c.puntos.length ? c.puntos.map(p => {
      const k = planClavePunto(p);
      return '<div class="plan-pt"><span><b>' + dspEsc(p.id) + '</b><small class="' + (p.mal ? 'dsp-mal' : '') + '">' + (p.mal || 'a ' + planN(km(p.falta)) + ' km de la pista') + '</small>'
        + (p.tuyo ? '<button type="button" class="plan-tuyo" data-plan-auto="' + k + '" title="Volver a lo sugerido">TUYO ↺</button>' : '<i>' + (p.fuente ? 'DE LA RUTA' : 'AUTO') + '</i>') + '</span>'
        + ctl(k, 'ft', 500, p.ft, 'ft') + ctl(k, 'kt', 10, p.kt, 'kt') + '</div>';
    }).join('') : '<p class="plan-nota">La ruta va directa, sin puntos. Con «Añadir puntos» del engranaje pones los tuyos en el mapa.</p>') + '</div>';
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
    + (fir ? '<b class="dsp-bien">Plan firmado.</b> ' + (cargado ? planTxtCargado(cargado) : 'Cuando el avión esté en la puerta le pongo ' + planN(p.valores.tot) + ' kg de combustible y ' + planN(d.carga_kg) + ' kg de carga.')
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
function planRecibir(d) {
  const otro = !planD || planD.clave !== d.clave;
  planD = d;
  if (d.plan && d.plan.valores) planValores = Object.fromEntries(Object.entries(d.plan.valores).filter(e => e[1] != null).map(e => [e[0], planN(e[1])]));
  else if (otro) planValores = {};
  if (otro) {
    planEditados = {}; planClima = {}; planAps = {}; planCambiarRuta = false; planPaso = 0;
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
    if (!t || !d.datos) return;
    const k = d.clave, si = fn => x => { if (planD && planD.clave === k) { fn(x); planPintar(); } };
    const nada = { ok: false, motivo: 'Sin conexión con la app.' };
    [['salida', t.origen], ['llegada', t.destino]].forEach(([c, icao]) => {
      pedir('/api/metar?icao=' + encodeURIComponent(icao)).then(si(x => { planClima[c] = x || nada; }));
      if (!planAps[c]) pedir('/api/airport?icao=' + encodeURIComponent(icao)).then(si(x => { planAps[c] = x || {}; }));
    });
    pedir('/api/msfs_plan').then(si(x => { planMsfs = x; }));
  });
}
function planPuntosGuardar() {
  const c = planCalcular();
  if (!c) return {};
  return { crucero: c.crucero, puntos: c.puntos.map(p => ({ id: p.id, lat: p.lat, lon: p.lon, ft: p.ft, kt: p.kt, tuyo: p.tuyo })) };
}
// La ruta del mapa termina en la cabecera elegida. irAPista borra el crucero del plan: se repone.
function planPonerPista() {
  const t = planTramo(), n = planPistaElegida('llegada'), ap = planAps.llegada;
  if (!planRutaLista() || !n || !ap || !ap.runways || routeTarget.pista === n) return;
  const o = planPistas(ap, null, 0).find(x => x.n === n);
  if (!o) return;
  const cru = cruceroPlan;
  pistasCache[t.destino] = ap.runways;
  irAPista(t.destino, o.i, o.fin);
  cruceroPlan = cru;
}
function planCambiarPunto(k, campo, v) {
  if (!isFinite(v)) { planPintar(); return; }
  const c = planCalcular();
  if (!c) return;
  if (k === 'crucero') { cruceroManual = Math.max(3000, Math.min(60000, Math.round(v / 500) * 500)); drawRoute(); }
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
  const t = planTramo();
  if (acc === 'cambiar') { planCambiarRuta = true; planPintar(); return; }
  if (!cur) { planError = 'Entra primero al vuelo en MSFS: la ruta sale desde tu avión.'; planPintar(); return; }
  planError = null;
  if (acc === 'app') {
    planCambiarRuta = false;
    cerrarDespacho();
    genRoute(null, t.destino_lat, t.destino_lon, t.destino);
    aeroAviso('Plan de vuelo', 'Cuando tengas la ruta en el mapa, vuelve al plan.', 6000);
    return;
  }
  (acc === 'msfs' ? checkMsfsPlan(true) : traerSimbrief('')).then(ok => {
    if (!ok) planError = acc === 'msfs' ? 'No pude leer la ruta de MSFS.' : 'No pude traer el plan de simBrief. Revisa el usuario en el engranaje.';
    else if (!planRutaLista()) planError = 'Ese plan va a otro aeropuerto.';
    else { planCambiarRuta = false; planPonerPista(); }
    planPintar();
  });
}
function planAccion(acc) {
  if (acc === 'papel') {
    return planEnviar({ papel: true }).then(ok => {
      if (!ok) { dspPintar(); return; }
      return dspPedir('/api/despacho').then(() => aeroPestana('plan'));
    });
  }
  if (acc === 'revisar') return planEnviar({ valores: planValores });
  if (acc === 'cargar') return planEnviar({}, false, true).then(ok => { if (ok) dspPedir('/api/despacho'); return ok; });
  if (acc === 'respuesta') return planEnviar({ respuesta: true });
  if (acc === 'auto') { planEditados = {}; planPintar(); planGuardarLuego(); return Promise.resolve(true); }
  if (acc === 'firmar') {
    clearTimeout(planTimer);
    return planEnviar(Object.assign({ firmar: true, pistas: { salida: planPistaElegida('salida'), llegada: planPistaElegida('llegada') } }, planPuntosGuardar())).then(ok => {
      if (ok) { planPonerPista(); dspPedir('/api/despacho'); }
      return ok;
    });
  }
  return Promise.resolve(false);
}
(function planEnganchar() {
  const modal = document.getElementById('aero-modal');
  if (!modal) return;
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
      planEnviar({ pistas: { [cual]: n } }).then(ok => { if (ok && cual === 'llegada') { planPonerPista(); planPintar(); } });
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
