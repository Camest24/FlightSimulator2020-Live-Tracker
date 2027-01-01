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
let planD = null;            // última respuesta de /api/despacho/plan
let planPaso = 0;
let planValores = {};        // lo que hay escrito en las casillas
let planEditados = {};       // {"lat,lon": {ft, kt}}: lo que cambiaste a mano
let planClima = {}, planAps = {};
let planCartas = {};         // {salida, llegada}: lo que publica cada aeropuerto (/api/procedimientos)
let planError = null, planOcupado = false;
let planRutas = [], planRutaId = null;      // [{id, tit, txt, wps:[{name,lat,lon,alt}], crucero}]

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
  return '<div class="plan-papel" style="--al:' + ((aeroColor(v.aerolinea, v.aerolinea_nombre) || ['#1f3a5f'])[0]) + '"><div class="plan-papel-m">'
    + aeroLogo(v.aerolinea, v.aerolinea_nombre, true, true) + '<span>' + titulo + '</span><em>' + dspEsc(numero) + '</em></div>' + cuerpo + '</div>';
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
      + (t.carga ? ' · ' + dspEsc(t.carga.nombre) : '') + '</span><div><b>' + dspLlega(t) + '</b>' + dspEsc(t.destino) + '<small>' + dspEsc(t.destino_nombre || '') + dspLlegaDe(t, ' · ') + '</small></div></div></div>';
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
  const ps = r.wps.map(w => ({ id: w.name || w.id || '', lat: w.lat, lon: w.lon, alt: w.alt, mio: !!w.mio, proc: w.proc, min: w.min, max: w.max, lim: w.kt }));
  let d = 0, prev = r.origen;
  ps.forEach(p => { d += haversineNM(prev.lat, prev.lon, p.lat, p.lon); p.nm = d; prev = p; });
  const total = d + haversineNM(prev.lat, prev.lon, r.destino.lat, r.destino.lon);
  // En un tramo corto no da para subir a la altura típica del avión y volver a bajar. Con 136 pies por
  // milla sería pura punta (250 subiendo, 300 bajando); con 110 queda un rato nivelado, como en la vida real
  const cabe = Math.max(3000, Math.floor((total * 110 + Math.max(r.origen.elev, r.destino.elev)) / 1000) * 1000);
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
    // Lo que dice la carta publicada manda sobre la cuenta de la app
    if (p.max && ft > p.max) ft = p.max;
    if (p.min && ft < p.min) ft = Math.min(p.min, crucero);
    p.ftAuto = ft;
  });
  planCuadrarCarta(ps, total);
  ps.forEach(p => {
    p.ktAuto = planKt(r.perfil, p.ftAuto, p.falta, p.bajando);
    if (p.lim) p.ktAuto = Math.min(p.ktAuto, p.lim);
    const e = (r.editados || {})[planClavePunto(p)];
    p.ft = e ? e.ft : p.ftAuto; p.kt = e ? e.kt : p.ktAuto;
    p.tuyo = !!e && (e.ft !== p.ftAuto || e.kt !== p.ktAuto);
    if (!p.id) p.id = 'Punto ' + (++n);
  });
  // Dónde empezar a bajar: a 3:1 desde el primer punto que ya no va en crucero en la segunda mitad
  const baja = ps.filter(p => p.falta < total / 2 && p.ft < crucero);
  const nodo = baja[0] || { falta: 0, ft: r.destino.elev };
  const antes = baja[0] ? ps[ps.indexOf(baja[0]) - 1] : ps[ps.length - 1];
  // Y nunca más tarde de lo que después dirá el menú en vuelo (calcVnav): 3:1 a la pista más las millas para frenar
  const tod = Math.min(total, Math.max(Math.min(nodo.falta + (crucero - nodo.ft) / 300, antes ? antes.falta : total), (crucero - r.destino.elev) / 300 + ((r.perfil && r.perfil.margenTod) || 0)));
  let a = { falta: tod, ft: crucero };
  baja.forEach(p => {
    if (p.ft > a.ft) p.mal = 'vuelve a subir';
    else if ((a.ft - p.ft) / Math.max(.1, a.falta - p.falta) > 390) p.mal = 'muy empinado';
    a = p;
  });
  // El último tramo hasta la pista, si queda más empinado que un ILS normal
  if (baja.length && !a.mal && (a.ft - r.destino.elev) / Math.max(.1, a.falta) > 390) a.mal = 'muy alto para la pista';
  // Y subiendo: la app cuenta 250 pies por milla; a más de 600 no sube ningún avión de aerolínea cargado
  let s = { nm: 0, ft: r.origen.elev };
  ps.filter(p => p.falta >= tod && baja.indexOf(p) < 0).forEach(p => {
    if (p.tuyo && (p.ft - s.ft) / Math.max(.1, p.nm - s.nm) > 600) p.mal = 'muy empinado';
    s = p;
  });
  if (s.tuyo && !s.mal && (crucero - s.ft) / Math.max(.1, total - tod - s.nm) > 600) s.mal = 'muy bajo para alcanzar el crucero';
  return { puntos: ps, crucero: crucero, total: total, tod: tod, baja: baja };
}
// La carta pide alturas sueltas; entre ellas no se baja para volver a subir, y antes de un «máximo» hay que
// haber empezado a bajar. Sin alturas de carta no toca nada.
function planCuadrarCarta(ps, total) {
  if (!ps.some(p => p.min || p.max)) return;
  const llega = p => p.falta < total / 2;
  for (let i = 1; i < ps.length; i++) if (!llega(ps[i]) && ps[i].ftAuto < ps[i - 1].ftAuto) ps[i].ftAuto = ps[i].max ? Math.min(ps[i].max, ps[i - 1].ftAuto) : ps[i - 1].ftAuto;
  let techo = false;
  for (let i = ps.length - 2; i >= 0 && llega(ps[i]); i--) {
    const p = ps[i], q = ps[i + 1];
    techo = techo || !!q.max;
    if (techo) p.ftAuto = Math.max(p.min || 0, Math.min(p.ftAuto, Math.floor((q.ftAuto + 330 * (p.falta - q.falta)) / 100) * 100));
    if (p.ftAuto < q.ftAuto) p.ftAuto = q.ftAuto;
  }
  // Y sin caídas de golpe entre dos puntos pegados: se baja a 3 por 1 si la carta deja ir más alto
  for (let i = 1; i < ps.length; i++) {
    const p = ps[i], a = ps[i - 1];
    if (llega(p) && p.ftAuto < a.ftAuto) p.ftAuto = Math.min(p.max || Infinity, Math.max(p.ftAuto, Math.ceil((a.ftAuto - 320 * (a.falta - p.falta)) / 100) * 100));
  }
}
// ---- La ruta, y lo que cambia con cada pista ----
const PLAN_DE_PISTA = /^(SALIDA|BASE|FINAL) /;
// Puntos que pone la pista y no la ruta: los nuestros (SALIDA, BASE, FINAL) o los de la carta publicada
const planEsSal = w => w.proc === 's' || /^SALIDA /.test(w.name || w.id || '');
const planEsLle = w => w.proc === 'l' || /^(BASE|FINAL) /.test(w.name || w.id || '');
const planDePista = w => planEsSal(w) || planEsLle(w);
function planRutaElegida() { return planRutas.find(r => r.id === planRutaId) || planRutas[0] || null; }
function planRutaLista() { return !!planRutaElegida(); }
function planPonerOpcion(o, elegir) {
  planRutas = planRutas.filter(r => r.id !== o.id).concat([o]);
  const orden = ['mia', 'guardada', 'simbrief', 'mapa', 'msfs'], peso = r => { const i = orden.indexOf(r.id); return i < 0 ? 9 : i; };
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
// ---- Salidas, llegadas y aproximaciones publicadas ----
// Las lee el servidor de la base que arma Little Navmap con los archivos del juego. Para cada pista la app
// escoge las que mejor cuadran con la ruta, y se pueden cambiar a mano (plan.cartas; «no» es sin carta).
const planNumPista = n => String(n || '').replace(/^0+/, '');
function planCartasPara(cual, lista, pista) {
  const c = planCartas[cual];
  return ((c && c.ok && c[lista]) || []).filter(x => !x.pistas.length || x.pistas.some(p => planNumPista(p) === planNumPista(pista)));
}
const planNomCarta = x => x.nombre + (x.trans ? ' por ' + x.trans : '');
const planCartaFija = campo => ((planD && planD.plan && planD.plan.cartas) || {})[campo] || '';
// La elegida a mano, si sirve para esta pista; si no, todas
function planCandidatas(cual, lista, pista, campo) {
  const f = planCartaFija(campo), todas = planCartasPara(cual, lista, pista);
  if (f === 'no') return [];
  const mia = todas.filter(x => planNomCarta(x) === f);
  return mia.length ? mia : todas;
}
// Sin los puntos pegados a la pista: a 3 millas el piloto automático ya soltó, y saliendo aún no engancha
const planSinPegados = (ps, u, nm) => ps.filter(p => haversineNM(p.lat, p.lon, u.lat, u.lon) > nm);
const PLAN_RANGO = { ILS: 0, GLS: 0, RNAV: 6, LOC: 12, LDA: 12, VOR: 25 };
function planEscogerSalida(us, sal, hacia) {
  let mejor = null, min = Infinity;
  planCandidatas('salida', 'salidas', sal, 'sal').forEach(x => {
    const ps = planSinPegados(x.puntos, us, 1.5), v = ps.length ? planLargoGiros([us].concat(ps, [hacia])) : Infinity;
    if (v < min) { min = v; mejor = { x: x, ps: ps }; }
  });
  // Una salida hacia el otro lado del mundo no la da ninguna torre: mejor sin carta. A mano, sí.
  const sola = haversineNM(us.lat, us.lon, hacia.lat, hacia.lon);
  return mejor && (planCartaFija('sal') === planNomCarta(mejor.x) || min < sola + 60) ? mejor : null;
}
function planEscogerLlegada(ul, lle, de) {
  const apps = planCandidatas('llegada', 'aproximaciones', lle, 'app').map(x => ({ x: x, ps: planSinPegados(x.puntos, ul, 3) })).filter(a => a.ps.length);
  const stars = planCandidatas('llegada', 'llegadas', lle, 'star').map(x => ({ x: x, ps: planSinPegados(x.puntos, ul, 3) })).filter(s => s.ps.length);
  const fija = c => !!planCartaFija(c) && planCartaFija(c) !== 'no';
  // Sin llegada publicada también se entra directo a la aproximación, pero es lo menos parecido a la vida real
  const as = apps.length ? apps : [{ ps: [] }], ss = fija('star') && stars.length ? stars : stars.concat([{ ps: [] }]);
  let mejor = null, min = Infinity;
  ss.forEach(s => as.forEach(a => {
    if (!s.ps.length && !a.ps.length) return;
    const ps = planPegar(s.ps, a.ps), v = planLargoGiros([de].concat(ps, [ul])) + (s.x ? 0 : 60) + (a.x ? (PLAN_RANGO[a.x.tipo] == null ? 30 : PLAN_RANGO[a.x.tipo]) : 0);
    if (v < min) { min = v; mejor = { star: s.x || null, app: a.x || null, ps: ps }; }
  }));
  const sola = haversineNM(de.lat, de.lon, ul.lat, ul.lon);
  return mejor && (fija('star') || fija('app') || min < sola + 120) ? mejor : null;
}
// La llegada acaba donde empieza la aproximación: ese punto va una sola vez, con las condiciones de las dos
function planPegar(a, b) {
  const u = a[a.length - 1], p = b[0];
  if (!u || !p || u.id !== p.id || !planMismo(u, p)) return a.concat(b);
  return a.slice(0, -1).concat([Object.assign({}, u, p, { min: Math.max(u.min || 0, p.min || 0) || undefined, max: Math.min(u.max || Infinity, p.max || Infinity) }, u.max || p.max ? {} : { max: undefined })], b.slice(1));
}
// Se pregunta por cada pista en cada repintada: se recuerda hasta que cambien las cartas o lo elegido
let planCartasMemo = new Map();
function planCartasDe(wps, apS, sal, apL, lle) {
  const us = planUmbral(apS, sal), ul = planUmbral(apL, lle), r = { sal: null, lle: null };
  if (!us && !ul) return r;
  if (haversineNM(apS.lat, apS.lon, apL.lat, apL.lon) < 40) return r;
  const e = (wps || []).filter(w => !planDePista(w)), a = e[0] || apL, k = [sal, lle, a.lat, a.lon, JSON.stringify((planD && planD.plan && planD.plan.cartas) || {})];
  const memo = (id, f) => { if (!planCartasMemo.has(id)) planCartasMemo.set(id, f()); return planCartasMemo.get(id); };
  if (us) r.sal = memo('s|' + k.join('|'), () => planEscogerSalida(us, sal, a));
  const z = e[e.length - 1] || (r.sal && r.sal.ps[r.sal.ps.length - 1]) || apS;
  if (ul) r.lle = memo('l|' + [lle, z.lat, z.lon, k[4]].join('|'), () => planEscogerLlegada(ul, lle, z));
  return r;
}
const planDeCarta = proc => p => ({ name: p.id, lat: p.lat, lon: p.lon, pista: true, proc: proc, min: p.min, max: p.max, kt: p.kt });
// Los puntos de verdad para despegar por `sal` y aterrizar por `lle`: 10 km derecho al salir, y al llegar
// una final recta de 20 y 10 km (el mismo "Aproximar" del mapa). Si se llega de frente, un punto BASE al
// lado parte la media vuelta en dos giros de 90°. Si el aeropuerto publica salida o llegada para esa pista,
// van esos puntos y los nuestros solo rellenan lo que la carta no dice.
function planPuntosPara(wps, apS, sal, apL, lle) {
  const us = planUmbral(apS, sal), ul = planUmbral(apL, lle), out = [];
  const p = (lat, lon, hdg, m, name) => { const q = dest(lat, lon, (hdg + 360) % 360, m); return { name: name, lat: q[1], lon: q[0], pista: true }; };
  const corto = haversineNM(apS.lat, apS.lon, apL.lat, apL.lon) < 40;
  // Lo que moviste a mano para estas dos pistas manda; con otra pista vuelve a ponerlo la app
  const par = sal + '|' + lle;
  const miaS = (wps || []).some(w => w.mio === par && planEsSal(w)), miaL = (wps || []).some(w => w.mio === par && planEsLle(w));
  const cartas = planCartasDe(wps, apS, sal, apL, lle);
  let s = !miaS && cartas.sal ? cartas.sal.ps.map(planDeCarta('s')) : [], l = !miaL && cartas.lle ? cartas.lle.ps.map(planDeCarta('l')) : [];
  // Las que dicen «sube derecho y luego gira» no tienen ahí un punto: sin el nuestro se giraría sobre la pista
  if (us && !corto && !miaS && (!s.length || Math.abs(((bearingTo(us.lat, us.lon, s[0].lat, s[0].lon) - us.hdg + 540) % 360) - 180) > 45)) out.push(p(us.lat, us.lon, us.hdg, us.largo + 10000, 'SALIDA ' + sal));
  let e = [];
  // Un punto pegado al aeropuerto obligaría a pasar por encima y devolverse, salvo que lo hayas puesto tú
  (wps || []).forEach(w => {
    if (w.mio === par ? true : !planDePista(w) && haversineNM(w.lat, w.lon, apS.lat, apS.lon) > (us ? 8 : 2) && haversineNM(w.lat, w.lon, apL.lat, apL.lon) > (ul ? 13 : 2)) e.push(w.une ? Object.assign({}, w, { une: null, min: null, max: null, kt: null }) : w);
  });
  // La ruta empieza donde acaba la salida y termina donde empieza la llegada. simBrief y MSFS a veces traen
  // también los puntos de la carta: donde se encuentran, se sigue de una a otra sin repetir.
  const igual = (a, b) => a.name === b.name && Math.abs(a.lat - b.lat) < .02 && Math.abs(a.lon - b.lon) < .02;
  const con = (w, c, une) => Object.assign({}, w, { une: une, min: c.min, max: c.max, kt: c.kt });
  for (let i = e.length - 1; i >= 0; i--) {
    const j = s.findIndex(q => igual(q, e[i]));
    if (j >= 0) { e = [con(e[i], s[j], 's')].concat(e.slice(i + 1)); s = s.slice(0, j); break; }
  }
  for (let i = 0; i < e.length; i++) {
    const j = l.findIndex(q => igual(q, e[i]));
    if (j >= 0) { e = e.slice(0, i).concat([con(e[i], l[j], 'l')]); l = l.slice(j + 1); break; }
  }
  out.push(...s, ...e, ...l);
  if (miaL || !ul) return out;
  if (cartas.lle && cartas.lle.app) {
    // Una aproximación que no llega derecha a la pista (un VOR de lado) se endereza con nuestra final
    const u = out[out.length - 1], tuerce = Math.abs(((bearingTo(u.lat, u.lon, ul.lat, ul.lon) - ul.hdg + 540) % 360) - 180), nm = haversineNM(u.lat, u.lon, ul.lat, ul.lon);
    if (nm > 7 && (tuerce > 8 || nm > 14)) out.push(p(ul.lat, ul.lon, ul.hdg + 180, 10000, 'FINAL ' + lle + ' · 10 km'));
    return out;
  }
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
function planCartasActuales(cual) {
  const r = planRutaElegida(), o = planAps.salida, d = planAps.llegada;
  if (!r || !o || !d || o.lat == null || d.lat == null) return { sal: null, lle: null };
  return planCartasDe(r.wps, o, (cual && cual.salida) || planPistaElegida('salida'), d, (cual && cual.llegada) || planPistaElegida('llegada'));
}
// Lo que propone el plan para una pista, en una línea
function planTxtPista(cual, n) {
  const c = planCalcular({ [cual]: n });
  if (!c) return '';
  const k = planCartasActuales({ [cual]: n });
  if (cual === 'salida') {
    const sig = c.puntos.find(q => !planEsSal(q));
    if (k.sal && c.puntos.some(q => q.proc === 's')) return 'Sales por ' + c.puntos.filter(q => q.proc === 's').slice(0, 3).map(q => q.id).join(', ') + (sig ? ' y luego ' + sig.id : '');
    return c.puntos.some(q => /^SALIDA /.test(q.id)) ? 'Derecho 10 km' + (sig ? ' y luego ' + sig.id : '') : '';
  }
  if (k.lle && k.lle.app) {
    const i = k.lle.app.ils;
    return (i ? 'ILS en ' + i.frec + ', curso ' + String(i.curso).padStart(3, '0') + '. ' : '') + planN(km(c.total)) + ' km de ruta';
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
    const i = c.puntos.findIndex(planEsLle), ps = c.puntos.slice(Math.max(0, i - 1)).concat([u]).map(xy), on = n === sel;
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
// ---- El perfil: el vuelo de lado, con cada punto a su altura ----
let planPerfilVista = 'todo', planPunto = 'crucero', planArrastre = null;
// Por dónde pasa el avión, de pista a pista: [millas voladas, altura]
function planNodos(c) {
  const eS = +(planAps.salida && planAps.salida.elev_ft) || 0, eL = +(planAps.llegada && planAps.llegada.elev_ft) || 0;
  const sube = c.puntos.filter(p => p.falta >= c.tod && p.ft < c.crucero && c.baja.indexOf(p) < 0).map(p => [c.total - p.falta, p.ft]);
  const u = sube[sube.length - 1] || [0, eS], sig = c.puntos.find(p => p.ft >= c.crucero), td = c.total - c.tod;
  const tc = Math.min(u[0] + Math.max(0, c.crucero - u[1]) / 250, sig ? c.total - sig.falta : td, td);
  return { nodos: [[0, eS]].concat(sube, [[Math.max(u[0], tc), c.crucero], [td, c.crucero]], c.baja.map(p => [c.total - p.falta, p.ft]), [[c.total, eL]]), tc: tc, td: td, eS: eS, eL: eL };
}
const planCorto = id => { const m = /^FINAL .* · (.*)$/.exec(id); return m ? 'Final ' + m[1] : /^(SALIDA|BASE) /.test(id) ? id[0] + id.slice(1).replace(/ .*/, '').toLowerCase() : id; };
const planPaso5 = (max, pasos) => pasos.find(p => max / p <= 8) || pasos[pasos.length - 1];
function planPerfilEscala(c, W, H) {
  const n = planNodos(c), alto = Math.max(c.crucero, ...c.puntos.map(p => p.ft));
  // Subida y Bajada acercan ese pedazo: en un vuelo largo los puntos de la llegada quedarían uno encima de otro
  const [a, b] = planPerfilVista === 'sube' ? [0, Math.max(n.tc * 1.15, 15)] : planPerfilVista === 'baja' ? [Math.max(0, Math.min(n.td - c.tod * .1, c.total - 15)), c.total] : [0, c.total];
  const paso = planPaso5(alto, [1000, 2000, 5000, 10000]), tope = alto * 1.07, x0 = 70, x1 = W - 22, y0 = 70, y1 = H - 52;
  return { n: n, a: a, b: b, paso: paso, tope: tope, x0: x0, x1: x1, y0: y0, y1: y1, x: nm => x0 + (nm - a) / Math.max(1, b - a) * (x1 - x0), y: ft => y1 - ft / tope * (y1 - y0), ft: y => (y1 - y) / (y1 - y0) * tope };
}
// Curva suave que no se pasa de ningún punto (monótona, Fritsch-Carlson): el crucero queda plano de verdad
function planCurva(ps) {
  const q = ps.filter((p, i) => !i || p[0] - ps[i - 1][0] > .05), n = q.length, f = v => v.toFixed(1);
  if (n < 2) return '';
  const d = [], m = [];
  for (let i = 0; i < n - 1; i++) d.push((q[i + 1][1] - q[i][1]) / (q[i + 1][0] - q[i][0]));
  for (let i = 0; i < n; i++) m.push(i === 0 ? d[0] : i === n - 1 ? d[n - 2] : d[i - 1] * d[i] <= 0 ? 0 : (d[i - 1] + d[i]) / 2);
  for (let i = 0; i < n - 1; i++) {
    if (!d[i]) { m[i] = m[i + 1] = 0; continue; }
    const h = Math.hypot(m[i] / d[i], m[i + 1] / d[i]);
    if (h > 3) { m[i] *= 3 / h; m[i + 1] *= 3 / h; }
  }
  let s = 'M' + f(q[0][0]) + ',' + f(q[0][1]);
  for (let i = 0; i < n - 1; i++) { const t = (q[i + 1][0] - q[i][0]) / 3; s += 'C' + f(q[i][0] + t) + ',' + f(q[i][1] + m[i] * t) + ' ' + f(q[i + 1][0] - t) + ',' + f(q[i + 1][1] - m[i + 1] * t) + ' ' + f(q[i + 1][0]) + ',' + f(q[i + 1][1]); }
  return s;
}
// De azul al salir a rosado al llegar, pasando por violeta en crucero
// (separados al menos un quinto: con un crucero muy corto se veía un corte en vez de un degradado)
function planColores(n, total) {
  const m = Math.max(.2, Math.min(.8, (n.tc + n.td) / 2 / total)), h = Math.max(.12, (n.td - n.tc) / 2 / total);
  return [[0, [56, 182, 240]], [Math.max(.05, m - h), [147, 197, 253]], [Math.min(.95, m + h), [167, 139, 250]], [1, [240, 130, 190]]];
}
function planColorEn(cs, x) {
  const i = Math.max(1, cs.findIndex(c => c[0] >= x)), a = cs[i - 1], b = cs[i], t = Math.max(0, Math.min(1, (x - a[0]) / Math.max(.001, b[0] - a[0])));
  return 'rgb(' + a[1].map((v, k) => Math.round(v + (b[1][k] - v) * t)).join(',') + ')';
}
function planAlturaEn(nodos, nm) {
  const i = nodos.findIndex(q => q[0] >= nm);
  if (i <= 0) return nodos[i < 0 ? nodos.length - 1 : 0][1];
  const a = nodos[i - 1], b = nodos[i];
  return a[1] + (b[1] - a[1]) * (nm - a[0]) / Math.max(.001, b[0] - a[0]);
}
function planPerfilSvg(c, W, H) {
  const e = planPerfilEscala(c, W, H), f = v => v.toFixed(1), n = e.n, t = planTramo(), cs = planColores(n, c.total), base = e.y1;
  const px = n.nodos.map(q => [e.x(q[0]), e.y(q[1])]), curva = planCurva(px);
  let s = '<defs><linearGradient id="perf-l" gradientUnits="userSpaceOnUse" x1="' + f(e.x(0)) + '" x2="' + f(e.x(c.total)) + '" y1="0" y2="0">' + cs.map(q => '<stop offset="' + q[0].toFixed(3) + '" stop-color="rgb(' + q[1].join(',') + ')"/>').join('')
    + '</linearGradient><linearGradient id="perf-v" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".30"/><stop offset="1" stop-color="#fff" stop-opacity=".07"/></linearGradient><mask id="perf-m"><rect width="' + W + '" height="' + H + '" fill="url(#perf-v)"/></mask>'
    + '<linearGradient id="perf-t" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5b6b7c"/><stop offset="1" stop-color="#263340"/></linearGradient><clipPath id="perf-c"><rect x="' + e.x0 + '" y="0" width="' + (e.x1 - e.x0) + '" height="' + H + '"/></clipPath></defs>';
  // La cuadrícula: alturas a la izquierda, kilómetros volados abajo
  for (let ft = 0; ft <= e.tope; ft += e.paso) s += '<line class="perf-red" x1="' + e.x0 + '" x2="' + e.x1 + '" y1="' + f(e.y(ft)) + '" y2="' + f(e.y(ft)) + '"/><text class="perf-eje" text-anchor="end" x="' + (e.x0 - 9) + '" y="' + f(e.y(ft) + 4) + '">' + planN(ft) + ' ft</text>';
  const ka = km(e.a), kb = km(e.b), pk = planPaso5(kb - ka, [5, 10, 20, 50, 100, 200, 500, 1000, 2000]);
  for (let k = Math.ceil(ka / pk) * pk; k <= kb; k += pk) { const x = e.x(k / km(1)); s += '<line class="perf-red" x1="' + f(x) + '" x2="' + f(x) + '" y1="' + e.y0 + '" y2="' + base + '"/>' + (x < e.x1 - 12 ? '<text class="perf-eje" text-anchor="middle" x="' + f(x) + '" y="' + (base + 17) + '">' + planN(k) + ' km</text>' : ''); }
  s += '<g clip-path="url(#perf-c)"><path mask="url(#perf-m)" fill="url(#perf-l)" d="' + curva + 'L' + f(px[px.length - 1][0]) + ',' + base + 'L' + f(px[0][0]) + ',' + base + 'Z"/>';
  if (c.crucero > 12000) s += '<rect class="perf-lento" x="' + e.x0 + '" width="' + (e.x1 - e.x0) + '" y="' + f(e.y(10000)) + '" height="' + f(base - e.y(10000)) + '"/><line class="perf-diez" x1="' + e.x0 + '" x2="' + e.x1 + '" y1="' + f(e.y(10000)) + '" y2="' + f(e.y(10000)) + '"/>';
  // El suelo de verdad debajo de la ruta
  const suelo = planTerrenoDe(c), sp = suelo && suelo.filter(q => q[0] >= e.a - 5 && q[0] <= e.b + 5).map(q => [e.x(q[0]), e.y(Math.max(0, q[1]))]);
  if (sp && sp.length > 1) {
    const l = k => 'M' + sp.map(q => f(q[0]) + ',' + f(base - (base - q[1]) * k)).join('L');
    s += '<path class="perf-suelo" d="' + l(1) + 'L' + f(sp[sp.length - 1][0]) + ',' + base + 'L' + f(sp[0][0]) + ',' + base + 'Z"/>' + [.82, .64, .46, .28].map(k => '<path class="perf-capa" d="' + l(k) + '"/>').join('') + '<path class="perf-cresta" d="' + l(1) + '"/>';
  }
  s += '<path class="perf-linea" stroke="url(#perf-l)" d="' + curva + '"/>';
  c.puntos.forEach(p => {                 // el tramo que queda mal, en rojo
    if (!p.mal) return;
    const nm = c.total - p.falta, k = n.nodos.findIndex(q => q[0] === nm && q[1] === p.ft), otro = /^muy (alto|bajo) para/.test(p.mal) ? n.nodos[k + 1] : n.nodos[k - 1];
    if (otro) s += '<line class="perf-mal" x1="' + f(e.x(otro[0])) + '" y1="' + f(e.y(otro[1])) + '" x2="' + f(e.x(nm)) + '" y2="' + f(e.y(p.ft)) + '"/>';
  });
  const cerca = planSueloCerca(c);
  // Altura mínima de cada aeropuerto, por donde pasa la ruta (el año lo dice la etiqueta)
  const min = planMinimas(c);
  min.forEach(m => { s += '<path class="perf-min" d="' + m.pts.map((q, i) => (i ? 'L' : 'M') + f(e.x(q[0])) + ',' + f(e.y(q[1]))).join('') + '"/>'; });
  if (cerca) s += '<path class="perf-mal" d="M' + cerca.tramo.map(q => f(e.x(q)) + ',' + f(e.y(planAlturaEn(n.nodos, q)))).join('L') + '"/>';
  s += '</g>';

  // Las etiquetas: cada una busca un sitio que no tape a otra, ni un punto, ni la línea. Si no cabe, está en la lista.
  const cajas = [[0, 225, 0, 58], [W - 130, W, 0, 58]], choca = (b, l) => l.some(q => !(b[0] > q[1] || b[1] < q[0] || b[2] > q[3] || b[3] < q[2]));
  const lista = c.puntos.map(p => ({ p: p, k: planClavePunto(p), nm: c.total - p.falta, x: e.x(c.total - p.falta), y: e.y(p.ft) })).filter(q => q.x > e.x0 - 4 && q.x < e.x1 + 4);
  const linea = [];
  for (let x = e.x0; x <= e.x1; x += 7) { const y = e.y(planAlturaEn(n.nodos, e.a + (x - e.x0) / (e.x1 - e.x0) * (e.b - e.a))); linea.push([x - 1, x + 1, y - 3, y + 3]); }
  const nudos = lista.map(z => [z.x - 9, z.x + 9, z.y - 9, z.y + 9]);
  const donde = (x, y, w, h, fase, siempre) => {
    const o = { ia: [x - w - 13, y - h - 5], i: [x - w - 15, y - h / 2], a: [x - w / 2, y - h - 13], d: [x + 15, y - h / 2], da: [x + 13, y - h - 5], b: [x - w / 2, y + 14], db: [x + 13, y + 6], ib: [x - w - 13, y + 6] };
    const cand = (fase === 'sube' ? ['ia', 'i', 'a', 'db', 'd'] : fase === 'baja' ? ['da', 'd', 'a', 'ib', 'i'] : fase === 'tc' ? ['ia', 'a', 'b'] : fase === 'td' ? ['da', 'a', 'b'] : ['a', 'b', 'ia', 'da']).map(k => { const q = o[k], bx = Math.max(e.x0 + 3, Math.min(e.x1 + 14 - w, q[0])); return [bx, bx + w, q[1], q[1] + h]; });
    const dentro = b => b[2] > 4 && b[3] < base - 2;
    const b = cand.find(q => dentro(q) && !choca(q, cajas) && !choca(q, nudos) && !choca(q, linea)) || cand.find(q => dentro(q) && !choca(q, cajas) && !choca(q, nudos)) || (siempre ? cand.find(q => dentro(q) && !choca(q, cajas)) || cand[0] : null);
    if (b) cajas.push(b);
    return b;
  };
  const ancho = x => x.length * 6.5 + 20, pill = (b, txt, c2) => '<rect class="perf-pill ' + (c2 || '') + '" x="' + f(b[0]) + '" y="' + f(b[2]) + '" width="' + f(b[1] - b[0]) + '" height="22" rx="11"/><text class="perf-pill-t ' + (c2 || '') + '" text-anchor="middle" x="' + f((b[0] + b[1]) / 2) + '" y="' + f(b[2] + 15.2) + '">' + txt + '</text>';
  const fase = q => q.nm < n.tc - .1 ? 'sube' : q.nm > n.td + .1 ? 'baja' : 'cru', letras = {}, extra = [];
  const el = lista.find(q => q.k === planPunto);
  if (el) {
    const a = planCorto(el.p.id) + ' · ' + planN(el.p.ft) + ' ft', w = a.length * 7.4 + 24, b = donde(el.x, el.y, w, 50, fase(el), true), der = b[0] >= el.x, wk = 62, xk = der ? b[0] : b[1] - wk;
    letras[el.k] = '<rect class="perf-pill on" x="' + f(b[0]) + '" y="' + f(b[2]) + '" width="' + f(w) + '" height="26" rx="13"/><text class="perf-pill-t on" text-anchor="middle" x="' + f(b[0] + w / 2) + '" y="' + f(b[2] + 17.8) + '">' + dspEsc(a) + '</text><rect class="perf-pill on" x="' + f(xk) + '" y="' + f(b[2] + 30) + '" width="' + wk + '" height="20" rx="10"/><text class="perf-pill-t on kt" text-anchor="middle" x="' + f(xk + wk / 2) + '" y="' + f(b[2] + 44.2) + '">' + el.p.kt + ' kt</text>';
    s += '<line class="perf-plomo" x1="' + f(el.x) + '" x2="' + f(el.x) + '" y1="' + f(el.y + 10) + '" y2="' + base + '"/>';
  }
  const marca = (nm, txt, fase) => {
    const x = e.x(nm), y = e.y(c.crucero);
    if (x < e.x0 || x > e.x1) return;
    const w = ancho(txt), b = donde(x, y, w, 22, fase);
    extra.push('<circle class="perf-tcd" cx="' + f(x) + '" cy="' + f(y) + '" r="4.5"/>' + (b ? pill(b, txt, 'suave') : ''));
  };
  marca(n.td, 'T/D · baja a ' + planN(km(c.tod)) + ' km', 'td');
  if (n.td - n.tc > .5) marca(n.tc, 'T/C · en crucero', 'tc');
  lista.forEach(q => { if (q !== el) { const nom = planCorto(q.p.id), b = donde(q.x, q.y, ancho(nom + ' · ' + planN(q.p.ft) + ' ft'), 22, fase(q)); letras[q.k] = b ? pill(b, '<tspan class="perf-n">' + dspEsc(nom) + '</tspan> · ' + planN(q.p.ft) + ' ft') : ''; } });
  if (c.crucero > 12000) {
    const txt = 'Bajo 10.000 ft · máx. 250 kt', w = 185, y = e.y(10000), x = [(e.x0 + e.x1) / 2, e.x1 - w / 2 - 6, e.x0 + w / 2 + 6].find(m => !choca([m - w / 2, m + w / 2, y + 3, y + 22], cajas.concat(nudos, linea)));
    if (x) s += '<text class="perf-lento-t" text-anchor="middle" x="' + f(x) + '" y="' + f(y + 17) + '">' + txt + '</text>';
  }
  s += extra.join('');
  min.forEach(m => {
    const v = m.pts.filter(q => q[0] >= e.a && q[0] <= e.b), a = v[0], z = v[v.length - 1], w = 132;
    if (!a || e.x(z[0]) - e.x(a[0]) < 40) return;
    // En la punta que quede libre, encima o debajo de la raya
    for (const [q, dy] of [[a, -7], [z, -7], [a, 15], [z, 15]]) {
      const x = Math.max(e.x0 + w / 2, Math.min(e.x1 - w / 2, e.x(q[0]))), y = e.y(q[1]) + dy, b = [x - w / 2, x + w / 2, y - 12, y + 3];
      if (b[2] < 4 || choca(b, cajas.concat(nudos, linea))) continue;
      cajas.push(b); s += '<text class="perf-min-t" text-anchor="middle" x="' + f(x) + '" y="' + f(y) + '">Mínima ' + planN(q[1]) + ' ft' + (m.anio ? ' · ' + m.anio : '') + '</text>';
      break;
    }
  });
  lista.forEach(q => {
    const on = q.k === planPunto;
    s += '<g class="perf-p' + (on ? ' on' : '') + (q.p.mal ? ' mal' : '') + '" data-pf="' + q.k + '"><circle class="perf-dedo" cx="' + f(q.x) + '" cy="' + f(q.y) + '" r="22"/>' + (on ? '<circle class="perf-halo" cx="' + f(q.x) + '" cy="' + f(q.y) + '" r="14"/>' : '') + '<circle class="perf-punto" cx="' + f(q.x) + '" cy="' + f(q.y) + '" r="' + (on ? 8 : 6.5) + '" fill="' + planColorEn(cs, q.nm / c.total) + '"/>' + (letras[q.k] || '') + '</g>';
  });
  const pie = (x, a, icao, pista, ft) => '<text class="perf-pie" text-anchor="' + a + '" x="' + f(x) + '" y="' + (H - 11) + '"><tspan class="perf-n">' + dspEsc(icao + ' ' + (pista || '')) + '</tspan> · a ' + planN(ft) + ' ft</text>';
  if (planPerfilVista !== 'baja') s += pie(e.x0, 'start', t.origen, planPistaElegida('salida'), n.eS);
  if (planPerfilVista !== 'sube') s += pie(e.x1, 'end', t.destino, planPistaElegida('llegada'), n.eL);
  return '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true">' + s + '</svg>';
}
// [{fin, pts: [[milla, pies]]}]: la altura mínima del sector en cada pedazo de la ruta cerca de los dos aeropuertos
function planMinimas(c) {
  const cam = planTerrenoCamino(c), out = [];
  ['salida', 'llegada'].forEach(cual => {
    const seg = planCartas[cual] && planCartas[cual].seguridad;
    if (!seg || !seg.msa || !seg.msa.length) return;
    let d = 0, pts = [];
    for (let i = 1; i < cam.length; i++) {
      const a = cam[i - 1], b = cam[i], nm = haversineNM(a.lat, a.lon, b.lat, b.lon), n = Math.max(1, Math.ceil(nm));
      // Tramos largos en crucero: no hace falta mirarlos milla por milla
      for (let k = 0; k < n; k++) {
        const x = d + nm * k / n;
        if (cual === 'salida' ? x > 60 : c.total - x > 60) continue;
        const ft = tieMinima(seg, a.lat + (b.lat - a.lat) * k / n, a.lon + (b.lon - a.lon) * k / n, planPistaElegida(cual));
        if (ft) pts.push([x, ft]);
      }
      d += nm;
    }
    // En escalón: la altura cambia de golpe al pasar de un sector a otro
    pts = pts.reduce((l, p) => { const u = l[l.length - 1]; if (u && u[1] !== p[1]) l.push([p[0], u[1]]); l.push(p); return l; }, []);
    if (pts.length > 1) out.push({ fin: cual === 'llegada', pts: pts, anio: seg.msa_corto || seg.anio });
  });
  return out;
}
// ---- El terreno debajo de la ruta ----
// Relieve mundial abierto (mosaicos «terrarium» de AWS, sin clave): el color de cada píxel es la altura. Se lee
// una vez por ruta; sin internet, el perfil sale sin montañas y la nota lo dice.
let planTerreno = { clave: null, pts: null };
function planTerrenoCamino(c) { const u = planUmbral(planAps.llegada, planPistaElegida('llegada')) || planAps.llegada; return [planAps.salida].concat(c.puntos, [u]); }
const planTerrenoClave = c => planTerrenoCamino(c).map(p => (+p.lat).toFixed(3) + ',' + (+p.lon).toFixed(3)).join(';');
function planTerrenoDe(c) { return planTerreno.pts && planTerreno.clave === planTerrenoClave(c) ? planTerreno.pts : null; }
// Muestras parejas por la ruta: [millas, lat, lon, zoom del mosaico]. Fino cerca de los aeropuertos, que es donde se va bajo
function planTerrenoMuestras(cam) {
  const xy = planUnir(cam), l = [];
  let d = 0;
  const total = planLargo(cam), paso = Math.max(.6, total / 420);
  for (let i = 1; i < xy.length; i++) {
    const nm = haversineNM(cam[i - 1].lat, cam[i - 1].lon, cam[i].lat, cam[i].lon), n = Math.max(1, Math.round(nm / paso));
    for (let k = i === 1 ? 0 : 1; k <= n; k++) { const x = d + nm * k / n; l.push([x, xy[i - 1][1] + (xy[i][1] - xy[i - 1][1]) * k / n, planLon(xy[i - 1][0] + (xy[i][0] - xy[i - 1][0]) * k / n), Math.min(x, total - x) < 130 ? 9 : total > 900 ? 6 : 8]); }
    d += nm;
  }
  return l;
}
function planMosaico(lat, lon, z) {
  const n = Math.pow(2, z), s = Math.sin(Math.max(-85, Math.min(85, lat)) * Math.PI / 180), x = (lon + 180) / 360 * n, y = (.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n;
  return { k: z + '/' + Math.floor(x) + '/' + Math.floor(y), px: Math.floor((x % 1) * 256), py: Math.floor((y % 1) * 256) };
}
function planBajarMosaico(k) {
  return new Promise(si => {
    const im = new Image();
    im.crossOrigin = 'anonymous';
    im.onload = () => { try { const cv = document.createElement('canvas'); cv.width = cv.height = 256; const x = cv.getContext('2d'); x.drawImage(im, 0, 0); si(x.getImageData(0, 0, 256, 256).data); } catch (e) { si(null); } };
    im.onerror = () => si(null);
    im.src = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/' + k + '.png';
  });
}
// En la costa el relieve trae puntos dañados (junto a Cartagena, un «cerro» de 7.700 pies pegado a un hueco bajo
// el mar): lo que sube más de 450 metros al lado de algo bajo el mar no cuenta. Igual en server/relieve.py
function planAltoCerca(d, px, py) {
  const v = [];
  for (let y = Math.max(0, py - 3); y <= Math.min(255, py + 3); y++) for (let x = Math.max(0, px - 3); x <= Math.min(255, px + 3); x++) { const i = (y * 256 + x) * 4; v.push([d[i] * 256 + d[i + 1] + d[i + 2] / 256 - 32768, Math.max(Math.abs(x - px), Math.abs(y - py)) < 3]); }
  const bajo = Math.min(...v.map(q => q[0]));
  return Math.max(-500, ...v.filter(q => q[1]).map(q => (bajo < -45 && q[0] - bajo > 450 ? 0 : q[0])));
}
function planTerrenoPedir(c) {
  const clave = planTerrenoClave(c);
  if (planTerreno.clave === clave) return Promise.resolve(false);
  planTerreno = { clave: clave, pts: null };
  const ms = planTerrenoMuestras(planTerrenoCamino(c)).map(m => ({ nm: m[0], q: planMosaico(m[1], m[2], m[3]) })), ks = [...new Set(ms.map(m => m.q.k))];
  return Promise.all(ks.map(planBajarMosaico)).then(ds => {
    if (planTerreno.clave !== clave) return false;
    if (ds.some(d => !d)) { planTerreno.falla = true; planNotaAlturas(); return false; }
    // Lo más alto alrededor del punto (unos 600 m a cada lado), no solo lo que queda justo debajo
    planTerreno.pts = ms.map(m => {
      return [m.nm, planAltoCerca(ds[ks.indexOf(m.q.k)], m.q.px, m.q.py) * 3.28084];
    });
    planPerfilPintar();
    return true;
  });
}
// Dónde pasas a menos de 1.000 pies del suelo. Junto a los dos aeropuertos no cuenta: ahí se va bajo a propósito.
function planSueloCerca(c) {
  const pts = planTerrenoDe(c);
  if (!pts) return null;
  const nodos = planNodos(c).nodos, mal = pts.filter(q => q[0] > 8 && q[0] < c.total - 11).map(q => ({ nm: q[0], libre: planAlturaEn(nodos, q[0]) - q[1] })).filter(q => q.libre < 1000);
  if (!mal.length) return null;
  const peor = mal.reduce((a, b) => (b.libre < a.libre ? b : a)), i = mal.indexOf(peor);
  let a = i, b = i;
  while (a > 0 && mal[a].nm - mal[a - 1].nm < 4) a--;
  while (b < mal.length - 1 && mal[b + 1].nm - mal[b].nm < 4) b++;
  return { falta: c.total - peor.nm, libre: peor.libre, tramo: a === b ? [peor.nm - .5, peor.nm + .5] : mal.slice(a, b + 1).map(q => q.nm) };
}
function planTxtAlturas(c) {
  const malo = c.puntos.find(p => p.mal), s = planSueloCerca(c);
  if (s) return '<b class="dsp-mal">' + (s.libre < 0 ? 'Hay una montaña en tu camino' : 'Pasas a solo ' + planN(Math.max(100, Math.round(s.libre / 100) * 100)) + ' ft del suelo') + ', a ' + planN(km(s.falta)) + ' km de la pista.</b> Sube el punto de al lado.';
  if (malo) return '<b class="dsp-mal">' + dspEsc(planCorto(malo.id)) + ': ' + malo.mal + '.</b> Arrástralo hasta que se quite el rojo.';
  return 'Arrastra un punto para subirlo o bajarlo.' + (planMinimas(c).length ? ' Bajo la raya amarilla, solo siguiendo la carta.' : '') + (planTerrenoDe(c) ? '' : planTerreno.falla ? ' No pude traer las montañas: compáralas tú.' : '');
}
function planNotaAlturas() { const n = document.getElementById('plan-alt-nota'), c = n && planCalcular(); if (c) n.innerHTML = planTxtAlturas(c); }
// Se dibuja a la medida real del hueco: estirado, las letras saldrían deformes
function planPerfilPintar() {
  const h = document.getElementById('plan-perfil'), c = h && planCalcular();
  if (!c) return;
  h.innerHTML = planPerfilSvg(c, +h.clientWidth || 800, +h.clientHeight || 360);
  planNotaAlturas();
  if (!planArrastre) planTerrenoPedir(c);
}
function planPerfilTocar(e) {
  const g = e.target.closest && e.target.closest('[data-pf]');
  if (!g || planArrastre) return;
  const h = document.getElementById('plan-perfil');
  planArrastre = { k: g.dataset.pf, y: e.clientY, movio: false };
  if (h.setPointerCapture) h.setPointerCapture(e.pointerId);
  planPunto = planArrastre.k; planPerfilPintar();
}
function planPerfilMover(e) {
  const a = planArrastre, h = document.getElementById('plan-perfil');
  if (!a || !h || (!a.movio && Math.abs(e.clientY - a.y) < 5)) return;
  // La escala del comienzo: si cambiara mientras arrastras, el punto se te escaparía del dedo
  const c = planCalcular();
  if (!a.movio) { a.movio = true; a.e = planPerfilEscala(c, +h.clientWidth || 800, +h.clientHeight || 360); a.dy = a.e.y(c.puntos.find(p => planClavePunto(p) === a.k).ft) - a.y; }
  const ft = Math.max(500, Math.min(c.crucero, Math.round(a.e.ft(e.clientY + a.dy) / 500) * 500));
  if (planPonerPunto(c, a.k, 'ft', ft)) planPerfilPintar();
}
function planPerfilSoltar() {
  const a = planArrastre;
  if (!a) return;
  planArrastre = null;
  planPintar(); planMostrarFila();
  if (a.movio) planGuardarLuego(true);
}
function planMostrarFila() { const f = document.querySelector('#aero-p-plan .plan-fila.on'); if (f && f.scrollIntoView) f.scrollIntoView({ block: 'nearest' }); }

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
    + dato('Avión vacío', planN(d.vacio_kg) + ' kg') + (d.pax != null ? dato('Pasajeros', d.pax + ' de ' + planN((d.carga_kg - (d.extra_kg || 0)) / Math.max(1, d.pax)) + ' kg') + (d.extra_kg ? dato('Carga', planN(d.extra_kg) + ' kg') : '') : dato('Carga', planN(d.carga_kg) + ' kg')) + '</div></div>'
    + '<div class="aero-2col"><div class="aero-sec"><div class="aero-sec-t">Combustible</div>' + PLAN_COMBUSTIBLE.map(casilla).join('') + '</div>'
    + '<div class="aero-sec"><div class="aero-sec-t">Peso del avión</div>' + PLAN_PESOS.map(casilla).join('') + '<p class="plan-nota" id="plan-peso-nota" role="status">' + planTxtPeso() + '</p></div></div>';
}
// El paso Pistas es el mapa: a la izquierda la ruta, que se mueve ahí mismo; a la derecha la pista que te dio la torre
function planHtmlPistas() {
  const t = planTramo(), min = (planD.datos && planD.datos.pista_m) || 0, sirve = planMapaSirve(), c = planCalcular();
  const lado = (cual, tit, nom) => {
    const ap = planAps[cual], ops = planPistas(ap, planViento(planClima[cual]), min).slice(0, 8), sel = planPistaElegida(cual, ops), o = ops.find(x => x.n === sel);
    return '<div class="plan-lado"><div class="aero-sec-t">' + tit + '<em>' + dspEsc(nom) + '</em></div>' + (!ap ? '<div class="pax-vacio">Buscando…</div>'
      : !ops.length ? '<div class="pax-vacio">No tengo las pistas de este aeropuerto.</div>'
        : '<div class="plan-cabs">' + ops.map(x => '<button type="button" class="plan-pista' + (x.n === sel ? ' on' : '') + '" data-plan-pista="' + cual + '|' + dspEsc(x.n) + '"><b>' + dspEsc(x.n) + '</b><small>'
          + (x.corta ? 'corta' : x.frente == null ? planN(x.largo) + ' m' : x.frente < 0 ? -x.frente + ' kt de cola' : x.frente + ' kt de frente') + '</small></button>').join('') + '</div>'
          + planHtmlCartas(cual, sel)
          + (o ? '<p class="plan-nota">' + (o.mejor ? '<b class="dsp-bien">La mejor.</b> ' : '') + dspEsc(planTxtPista(cual, sel) || planN(o.largo) + ' m de largo') + '</p>' : '')) + '</div>';
  };
  const chip = v => '<button type="button" class="' + (planMapaVista === v[0] ? 'on' : '') + '" data-plan-vista="' + v[0] + '">' + v[1] + '</button>';
  const falta = ['salida', 'llegada'].map(x => planAps[x] && planAps[x].falta).filter(Boolean);
  const mapa = !c ? '<div class="pax-vacio">' + (falta.length ? 'No pude traer los datos de ' + dspEsc(falta.join(' ni ')) + ', y sin ellos no puedo buscar la ruta. Cierra este menú y ábrelo otra vez.' : 'Buscando la ruta…') + '</div>'
    : !sirve ? planSvgPistas(planPistas(planAps.llegada, planViento(planClima.llegada), min).slice(0, 8), planPistaElegida('llegada'))
      : '<div class="plan-mapa" data-plan-mapa></div><div class="plan-flota plan-vistas">' + [['salida', 'Salida'], ['todo', 'Toda'], ['llegada', 'Llegada']].map(chip).join('') + '</div>'
        + (planAtras.length ? '<div class="plan-flota plan-atras"><button type="button" data-plan-ruta="deshacer">Deshacer</button></div>' : '')
        + '<div class="plan-pie-mapa" id="plan-mapa-nota" role="status">' + planTxtEditor() + '</div>';
  return '<div class="plan-editor"><div class="plan-marco">' + mapa + '</div><div class="plan-lateral"><div class="plan-rollo">' + lado('salida', 'Despegas', t.origen_nombre || t.origen) + lado('llegada', 'Aterrizas', t.destino_nombre || t.destino)
    + (planPuedeCambiar() ? '<div class="plan-lado">' + planHtmlRuta() + '</div>' : '') + '</div><button type="button" class="dsp-btn dsp-prim" data-plan-paso="3">Sigue: Alturas</button></div></div>';
}
// Las cartas publicadas de esa pista. «Automática» dice cuál escogió la app para esta ruta.
function planHtmlCartas(cual, pista) {
  const k = planCartasActuales();
  const sel = (campo, tit, lista, puesta, sin) => {
    const noms = [...new Set(planCartasPara(cual, lista, pista).map(planNomCarta))], f = planCartaFija(campo);
    if (!noms.length || (campo !== 'app' && !planPuedeCambiar() && cual === 'salida')) return '';
    const op = (v, t) => '<option value="' + dspEsc(v) + '"' + (v === f || (!v && f !== 'no' && noms.indexOf(f) < 0) ? ' selected' : '') + '>' + dspEsc(t) + '</option>';
    return '<label class="plan-carta"><span>' + tit + '</span><select data-plan-carta="' + campo + '">' + op('', puesta ? planNomCarta(puesta) + ' · la mejor' : sin || 'Ninguna cuadra') + noms.map(n => op(n, n)).join('') + op('no', 'Sin carta') + '</select></label>';
  };
  // Con una puesta a mano, la primera opción vuelve a dejarle la elección a la app
  const auto = (campo, x) => (planCartaFija(campo) ? { nombre: 'Que elija la app' } : x);
  return cual === 'salida' ? sel('sal', 'Salida', 'salidas', auto('sal', k.sal && k.sal.x))
    : sel('star', 'Llegada', 'llegadas', auto('star', k.lle && k.lle.star), k.lle && 'Directo a la aproximación') + sel('app', 'Aproximación', 'aproximaciones', auto('app', k.lle && k.lle.app));
}
// Otra carta cambia los puntos de ese lado, también los que hubieras movido a mano. Como con otra pista,
// el peso es el mismo: un plan firmado sigue firmado.
function planElegirCarta(campo, v) {
  const deLado = campo === 'sal' ? planEsSal : planEsLle, cartas = Object.assign({ sal: '', star: '', app: '' }, planD.plan && planD.plan.cartas, { [campo]: v });
  planRutas.forEach(r => { r.wps = r.wps.filter(w => !(w.pista && deLado(w))); });
  planD.plan = Object.assign({}, planD.plan, { cartas: cartas });
  planMapaEncuadre = '';
  const firmado = !!planD.plan.firmado;
  return planEnviar(Object.assign({ cartas: cartas }, firmado ? Object.assign({ cambio_pista: true }, planPuntosGuardar()) : {})).then(ok => {
    if (ok && !firmado) planBuscarRutas(planD.clave);
    if (!ok || !firmado) return ok;
    dspPedir('/api/despacho');
    return lastState && lastState.on_ground === false && campo !== 'sal' ? planAlMapa(planD.plan, planTramo(), true) : ok;
  });
}
// La que elegiste o, si no has tocado ninguna, la mejor
function planPistaElegida(cual, ops) {
  const mia = planD && planD.plan && planD.plan['pista_' + cual];
  if (mia) return mia;
  ops = ops || planPistas(planAps[cual], planViento(planClima[cual]), (planD && planD.datos && planD.datos.pista_m) || 0);
  return ops.length ? ops[0].n : null;
}
// Volando, la ruta que falta se cambia en el mapa grande; aquí solo se cambia la aproximación
function planPuedeCambiar() { return !(planD && planD.plan && planD.plan.firmado && lastState && lastState.connected && lastState.on_ground === false); }
function planHtmlRuta() {
  const t = planTramo(), sel = planRutaElegida();
  const op = (acc, tit, txt, on, mejor) => '<button type="button" class="plan-op' + (on ? ' on' : '') + '" data-plan-ruta="' + dspEsc(acc) + '"><b>' + dspEsc(tit) + (mejor ? '<em>Mejor</em>' : '') + '</b><small>' + dspEsc(txt) + '</small></button>';
  return '<div class="aero-sec-t">Ruta</div>'
    + (planRutas.length ? planRutas.map(r => op('usar:' + r.id, r.tit, r.txt, r === sel, r.mejor)).join('') : '<div class="pax-vacio">Buscando rutas…</div>')
    + (planRutas.some(r => r.id === 'simbrief') ? '' : op('simbrief', 'La de simBrief', 'Tu último plan guardado'))
    + (planRutas.some(r => r.id === 'msfs') ? '' : '<p class="plan-nota">Si armas ' + dspEsc(t.origen) + ' → ' + dspEsc(t.destino) + ' en el mapa del mundo de MSFS, también sale aquí.</p>')
    + (planCartas.salida && planCartas.salida.falta ? '<p class="plan-nota">Las salidas y llegadas publicadas aparecen cuando Little Navmap lea tu juego.</p>' : '');
}
function planHtmlAlturas() {
  if (!planRutaLista()) return '<div class="aero-sec">' + planHtmlRuta() + '</div>';
  const c = planCalcular();
  if (!c) return '<div class="pax-vacio">Buscando los aeropuertos…</div>';
  const ctl = (k, campo, paso, v, u) => '<span class="plan-ctl"><button type="button" data-plan-mas="' + k + '|' + campo + '|' + (-paso) + '" aria-label="Menos">−</button><input inputmode="numeric" autocomplete="off" maxlength="6" data-plan-pt="' + k + '|' + campo
    + '" value="' + planN(v) + '"><em>' + u + '</em><button type="button" data-plan-mas="' + k + '|' + campo + '|' + paso + '" aria-label="Más">+</button></span>';
  const fila = (k, nom, sub, mal, der, ctls) => '<div class="plan-fila' + (k === planPunto ? ' on' : '') + '"><button type="button" data-plan-pto="' + k + '"><span><b>' + dspEsc(nom) + '</b><small class="' + (mal ? 'dsp-mal' : '') + '">' + dspEsc(sub) + '</small></span><span class="plan-der">' + der + '</span></button>' + (k === planPunto ? ctls : '') + '</div>';
  const chip = v => '<button type="button" class="' + (planPerfilVista === v[0] ? 'on' : '') + '" data-plan-perfil="' + v[0] + '">' + v[1] + '</button>';
  return '<div class="plan-editor plan-alturas"><div class="plan-marco"><div id="plan-perfil"></div><div class="plan-flota plan-vistas">' + [['sube', 'Subida'], ['todo', 'Toda'], ['baja', 'Bajada']].map(chip).join('') + '</div>'
    + (c.puntos.some(p => p.tuyo) ? '<div class="plan-flota plan-atras"><button type="button" data-plan="auto">Todo en auto</button></div>' : '') + '</div>'
    + '<div class="plan-lateral"><div class="plan-rollo">' + fila('crucero', 'Crucero', 'Toda la ruta', false, planN(c.crucero) + ' ft', ctl('crucero', 'ft', 1000, c.crucero, 'ft'))
    + c.puntos.map(p => {
      const k = planClavePunto(p);
      return fila(k, planCorto(p.id), p.mal || 'a ' + planN(km(p.falta)) + ' km de la pista', p.mal, planN(p.ft) + ' ft<small>' + p.kt + ' kt' + (p.tuyo ? ' · tuyo' : '') + '</small>',
        ctl(k, 'ft', 500, p.ft, 'ft') + ctl(k, 'kt', 10, p.kt, 'kt') + (p.tuyo ? '<button type="button" class="plan-tuyo" data-plan-auto="' + k + '">Volver a lo sugerido</button>' : ''));
    }).join('') + '</div><p class="plan-nota" id="plan-alt-nota" role="status">' + planTxtAlturas(c) + '</p><button type="button" class="dsp-btn dsp-prim" data-plan-paso="4">Sigue: Firmar</button></div></div>';
}
// ---- Tus cuentas contra las de simBrief ----
// simBrief no calcula nada por su cuenta: hay que pedirle el plan de este vuelo. El enlace lo abre ya llenado.
let planSbEspera = false, planSbOcupado = false, planSbError = '';
function planHtmlContraSb() {
  const sb = planD.simbrief, v = planD.plan && planD.plan.valores;
  if (!sb || !(planD.revision && planD.revision.todo_bien)) return '';
  const c = sb.cuentas, err = planSbError ? '<div class="dsp-error">' + dspEsc(planSbError) + '</div>' : '';
  const traer = '<button type="button" class="dsp-btn dsp-sec" data-plan="sb-traer"' + (planSbOcupado ? ' disabled' : '') + '>' + (planSbOcupado ? 'Trayendo…' : c ? 'Actualizar' : 'Ya lo generé') + '</button>';
  if (!c) {
    return '<div class="aero-sec plan-sb"><div class="aero-sec-t">Compárate con simBrief</div><p class="plan-nota">Abre simBrief con este vuelo ya llenado, toca «Generate» y vuelve. Aquí ves tus cuentas al lado de las suyas.</p>' + err
      + (sb.usuario ? '' : '<input class="plan-sb-usuario" autocomplete="off" autocapitalize="off" maxlength="60" placeholder="Tu usuario de simBrief" aria-label="Tu usuario de simBrief">')
      + '<div class="plan-sb-pie"><a class="dsp-btn dsp-sec" href="' + dspEsc(sb.enlace) + '" target="_blank" rel="noopener" data-plan="sb-abrir">Abrir simBrief</a>' + traer + '</div></div>';
  }
  const fila = ([k, nom]) => {
    if (c[k] == null || v[k] == null) return '';
    const d = v[k] - c[k], cerca = Math.abs(d) <= Math.max(50, c[k] * .1);
    return '<tr><th>' + nom + '</th><td>' + planN(v[k]) + '</td><td>' + planN(c[k]) + '</td><td class="' + (cerca ? 'dsp-bien' : 'dsp-ojo') + '">' + (d ? (d > 0 ? '+' : '−') + planN(Math.abs(d)) : 'igual') + '</td></tr>';
  };
  return '<div class="aero-sec plan-sb"><div class="aero-sec-t">Tus cuentas contra simBrief<em>en kg</em></div>' + err + '<table><tr><td></td><td>Tú</td><td>simBrief</td><td>Diferencia</td></tr>' + PLAN_COMBUSTIBLE.concat(PLAN_PESOS).map(fila).join('') + '</table><p class="plan-nota">' + dspEsc(planTxtContraSb(v, c)) + '</p>'
    + '<div class="plan-sb-pie">' + (planD.plan.firmado ? '' : '<button type="button" class="dsp-btn dsp-sec" data-plan-ruta="simbrief">Usar también su ruta</button>') + traer + '</div></div>';
}
// La razón más probable de la diferencia, en una frase
function planTxtContraSb(v, c) {
  const d = planD.datos, dt = v.tot - c.tot, r = Math.abs(dt) / c.tot;
  if (d.alterno && c.alterno && d.alterno.icao !== c.alterno) return 'simBrief usó otro alterno, ' + c.alterno + ', y tú ' + d.alterno.icao + '. Por eso cambia el combustible.';
  if (c.zfw && Math.abs(v.zfw - c.zfw) > c.zfw * .03) return 'El peso sin combustible no es igual: simBrief conoce el peso vacío de su avión y le pone otra carga por pasajero.';
  if (r <= .1) return 'Muy cerca de un despacho de verdad. Lo que falta es el viento, que simBrief sí cuenta.';
  return 'Llevas ' + planN(Math.abs(dt)) + ' kg ' + (dt > 0 ? 'más' : 'menos') + '. simBrief cuenta el viento de hoy y su propia ruta; tú usas cifras típicas del avión.';
}
function planTraerCuentas(callado) {
  if (planSbOcupado || !planD) return Promise.resolve(false);
  const i = document.querySelector('.plan-sb-usuario'), usuario = i ? i.value.trim() : '', t = planTramo(), clave = planD.clave;
  if (!(planD.simbrief && planD.simbrief.usuario) && !usuario) { if (!callado) { planSbError = 'Escribe tu usuario de simBrief.'; planPintar(); } return Promise.resolve(false); }
  planSbOcupado = true; planSbError = '';
  const fin = (e, ok) => { planSbOcupado = false; planSbError = callado ? '' : e; planPintar(); return ok; };
  return fetch('/api/simbrief', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ usuario: usuario }) }).then(r => r.json().catch(() => null)).then(d => {
    const p = d && d.ok && d.plan;
    if (!planD || planD.clave !== clave) { planSbOcupado = false; return false; }
    if (!p) return fin((d && d.motivo) || 'No pude traer el plan de simBrief.', false);
    planD.simbrief.usuario = true;
    if (p.origen !== t.origen || p.destino !== t.destino) return fin('Tu último plan de simBrief es ' + p.origen + ' → ' + p.destino + '. Genera el de este vuelo y vuelve a tocar.', false);
    if (!p.cuentas) return fin('Ese plan de simBrief no trae el combustible ni los pesos.', false);
    planD.simbrief.cuentas = p.cuentas; planSbEspera = false;
    return fin('', true);
  }).catch(() => fin('Sin conexión con la app.', false));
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
      : falta.length ? 'Te falta ' + falta.join(' y ') + '.' : c ? 'Todo listo para firmar.' : 'Puedes firmar sin ruta, pero el plan queda sin alturas.') + '</p>' + planHtmlContraSb();
}
function planEsAncho() { return planPaso === 2 || (planPaso === 3 && !!planCalcular()); }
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
    : planPaso === 4 ? (fir ? btn('cargar', planOcupado ? 'Cargando…' : 'Cargar el avión ya') + '<button type="button" class="dsp-btn dsp-prim" data-acc="pestana" data-p="momento">Listo</button>' : btn('firmar', 'Firmar el plan', true)) : sig;
  // En Pistas y Alturas el nombre del vuelo va en la fila de los pasos y el botón en la columna: ese alto es para el dibujo
  const ancho = planEsAncho();
  return (ancho ? '' : '<div class="plan-cab"><b>' + dspEsc(t.vuelo) + ' · ' + dspEsc(t.origen_nombre || t.origen) + ' → ' + dspEsc(t.destino_nombre || t.destino) + '</b><small>Sale ' + dspHora(t.std) + '</small></div>')
    + '<div class="plan-pasos">' + (ancho ? '<b>' + dspEsc(t.vuelo) + '<small>' + dspEsc(t.origen) + ' → ' + dspEsc(t.destino) + '</small></b>' : '') + PLAN_PASOS.map((p, i) => '<button type="button" class="' + (i === planPaso ? 'on' : listo[i] ? 'ya' : '') + '" data-plan-paso="' + i + '">' + (listo[i] && i !== planPaso ? '✓ ' : '') + p + '</button>').join('') + '</div>'
    + (planError ? '<div class="dsp-error">' + dspEsc(planError) + '</div>' : '')
    + [planHtmlClima, planHtmlPeso, planHtmlPistas, planHtmlAlturas, planHtmlFirmar][planPaso]()
    + (ancho ? '' : '<div class="dsp-acciones">' + (planPaso ? '<button type="button" class="dsp-btn dsp-sec" data-plan-paso="' + (planPaso - 1) + '">Atrás</button>' : '') + pie + '</div>');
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
  const y = el.scrollTop, rollo = () => el.querySelector('.plan-rollo'), y2 = (rollo() || {}).scrollTop;
  el.innerHTML = planHtml();
  // El ancho va antes que el mapa: si se crea con el panel angosto, se queda pintando solo ese pedazo
  document.getElementById('aero-modal').classList.toggle('plan-ancho', !!(planD && planD.datos && planEsAncho()));
  planMapaPoner(el);
  planPerfilPintar();
  el.scrollTop = y;
  if (rollo() && y2) rollo().scrollTop = y2;
}
const planTxtPuntos = ids => !ids.length ? 'Directa, sin puntos' : ids.length > 7 ? ids.slice(0, 3).join(' → ') + ' … ' + ids.slice(-2).join(' → ') + ' · ' + ids.length + ' puntos' : ids.join(' → ');
function planRecibir(d) {
  const otro = !planD || planD.clave !== d.clave;
  planD = d;
  if (otro) { planSbEspera = false; planSbError = ''; }
  if (d.plan && d.plan.valores) planValores = Object.fromEntries(Object.entries(d.plan.valores).filter(e => e[1] != null).map(e => [e[0], planN(e[1])]));
  else if (otro) planValores = {};
  if (otro) {
    planEditados = {}; planClima = {}; planAps = {}; planPaso = 0; planRutas = []; planCartas = {}; planCartasMemo = new Map(); planRutaId = null; planRed = null; planAtras = []; planMapaNota = ''; planPunto = 'crucero';
    // Si moviste a mano la salida o la llegada, sus puntos vuelven tal cual; si no, los pone la pista
    const ptos = (d.plan && d.plan.puntos) || [], aMano = ptos.some(p => p.mio), par = aMano ? d.plan.pista_salida + '|' + d.plan.pista_llegada : null;
    const mios = ptos.filter(p => p.mio || !planDePista(p));
    if (d.plan && d.plan.puntos) planPonerOpcion({ id: 'guardada', tit: 'La que guardaste', txt: planTxtPuntos(mios.map(p => p.id)), wps: mios.map(p => Object.assign({ name: p.id, lat: p.lat, lon: p.lon, alt: p.alt }, p.mio ? { mio: par, pista: planDePista(p), proc: p.proc } : {})) });
    ((d.plan && d.plan.puntos) || []).filter(p => p.tuyo).forEach(p => { planEditados[planClavePunto(p)] = { ft: p.ft, kt: p.kt }; });
  }
  return otro;
}
// Guarda en el servidor. Si falla, no se da nada por hecho: queda el aviso y lo escrito.
function planEnviar(cambios, callado, cargar) {
  if (planOcupado) return Promise.resolve(false);
  planOcupado = true;
  if (cargar) planPintar();            // tarda unos 10 s: el botón lo dice
  return fetch(cargar ? '/api/despacho/cargar' : '/api/despacho/plan', { method: 'POST', headers: dspCabeceras(), body: JSON.stringify(Object.assign({ clave: planD && planD.clave }, cambios)) })
    .then(r => r.json().catch(() => null).then(d => {
      planOcupado = false;
      if (!r.ok || !d || !d.ok) { planError = (d && d.motivo) || 'No se pudo guardar.'; planPintar(); dspOtroPiloto(d); return false; }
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
      pedir('/api/metar?icao=' + encodeURIComponent(icao)).then(si(x => { planClima[c] = x || nada; planBuscarRutas(k); }));
      pedir('/api/procedimientos?icao=' + encodeURIComponent(icao)).then(si(x => { planCartas[c] = x || {}; planCartasMemo = new Map(); planBuscarRutas(k); }));
      // Recién abierta, la app todavía está leyendo los aeropuertos y contesta vacío: se pregunta otra vez, y si
      // de verdad no lo tiene se dice, en vez de quedarse en «Buscando la ruta…» para siempre
      const traer = quedan => pedir('/api/airport?icao=' + encodeURIComponent(icao)).then(x => {
        if (!planD || planD.clave !== k) return;
        if ((!x || x.lat == null) && quedan) { setTimeout(() => traer(quedan - 1), 2000); return; }
        planAps[c] = x && x.lat != null ? x : { falta: icao }; planBuscarRutas(k); planPintar();
      });
      if (!planAps[c] || planAps[c].lat == null) traer(7);
    });
    planBuscarRutas(k);
    pedir('/api/msfs_plan').then(si(x => {
      if (!x || !x.ok || x.departure !== t.origen || x.destination !== t.destino) return;
      const w = (x.waypoints || []).filter(q => q.lat != null && q.lon != null && q.id !== x.departure && q.id !== x.destination);
      planPonerOpcion({ id: 'msfs', tit: 'La que armaste en MSFS', txt: planTxtPuntos(w.map(q => q.id)), wps: w.map(q => ({ name: q.id, lat: q.lat, lon: q.lon, alt: q.alt_ft })), crucero: x.cruise_alt || null });
    }));
  });
}
// Las rutas que calcula la app: del punto donde quedas al salir por esa pista al punto donde alineas con la
// otra. Si la torre te da otra pista se buscan de nuevo, porque la aerovía que conviene puede ser distinta.
let planRutasPedidas = null, planRutasYa = null;
function planBuscarRutas(k) {
  const o = planAps.salida, d = planAps.llegada, t = planTramo();
  if (!t || !o || !d || o.lat == null || d.lat == null) return;
  const sal = planPistaElegida('salida'), lle = planPistaElegida('llegada'), hay = planRutas.some(r => /^app/.test(r.id));
  // De donde acaba la salida publicada a donde empieza la llegada; sin cartas, de nuestra salida a la final
  const extremos = planPuntosPara([], o, sal, d, lle), a0 = extremos.filter(planEsSal).pop() || o, b0 = extremos.find(planEsLle) || d;
  const c = [k, sal, lle, a0.lat, a0.lon, b0.lat, b0.lon].join('|');
  if (planRutasPedidas === c || (planRutasYa === c && hay)) return;
  // Un plan firmado no cambia de aerovía solo
  if (hay && planD && planD.plan && planD.plan.firmado) return;
  planRutasPedidas = c;
  // La del mapa también sirve si ya la tenías puesta (con tus puntos de «Añadir puntos»)
  const mapa = routeTarget && routeTarget.icao === t.destino ? routeWaypoints.filter(w => !w.app && !w.carta && !PLAN_DE_PISTA.test(w.name || '')) : [];
  if (mapa.length && cur && haversineNM(cur.lat, cur.lng, o.lat, o.lon) < 10) planPonerOpcion({ id: 'mapa', tit: 'La que tienes en el mapa', txt: planTxtPuntos(mapa.map((w, i) => w.name || 'Punto ' + (i + 1))), wps: mapa.map(w => ({ name: w.name, lat: w.lat, lon: w.lon, alt: w.alt })) });
  const q = 'lat=' + a0.lat + '&lon=' + a0.lon + '&dlat=' + b0.lat + '&dlon=' + b0.lon, pedir = u => fetch(u + q).then(r => (r && r.ok ? r.json() : null)).catch(() => null);
  return pedir('/api/genroute_awy?').then(a => (a && a.ok ? a.options : pedir('/api/genroute?').then(v => (v && v.ok ? [{ waypoints: v.waypoints, vor: true }] : [])))).then(ops => {
    if (planRutasPedidas !== c) return;      // ya se pidió para otra pista
    planRutasPedidas = null;
    if (!planD || planD.clave !== k) return;
    planRutasYa = c;
    if (!(ops || []).length && hay) return;
    const antes = planRutas.find(r => r.id === planRutaId && /^app/.test(r.id));
    planRutas = planRutas.filter(r => !/^app/.test(r.id));
    (ops && ops.length ? ops : [{ waypoints: [], directa: true }]).map(x => {
      const w = (x.waypoints || []).map(y => ({ name: y.id, lat: y.lat, lon: y.lon }));
      return { tit: x.oceano ? 'Océano por lo directo' : x.directa ? 'Directa' : x.vor ? 'Por radioayudas' : (x.airways || []).length ? 'Por aerovías ' + x.airways.slice(0, 4).join(' · ') : 'Por la app', txt: planTxtRuta(w, o, sal, d, lle), wps: w, costo: planCosto(w, o, sal, d, lle) };
    }).sort((a, b) => a.costo - b.costo).forEach((x, i, l) => planPonerOpcion(Object.assign(x, { id: 'app' + i, mejor: i === 0 && l.length > 1 })));
    // La que habías tocado sigue siendo la tuya si todavía existe; si no, la mejor para la pista nueva
    if (antes) planRutaId = (planRutas.find(r => /^app/.test(r.id) && r.tit === antes.tit) || { id: 'app0' }).id;
    planPintar();
  });
}
function planCamino(w, o, sal, d, lle) { return [o].concat(planPuntosPara(w, o, sal, d, lle), [planUmbral(d, lle) || d]); }
function planLargo(ps) { let nm = 0; for (let i = 1; i < ps.length; i++) nm += haversineNM(ps[i - 1].lat, ps[i - 1].lon, ps[i].lat, ps[i].lon); return nm; }
function planTxtRuta(w, o, sal, d, lle) { return planN(km(planLargo(planCamino(w, o, sal, d, lle)))) + ' km · ' + planTxtPuntos(planNombres(w)); }
function planNombres(w) { let n = 0; return w.map(x => x.name || 'Punto ' + (++n)).filter(x => !PLAN_DE_PISTA.test(x) && x !== 'ARCO'); }
// Qué tan bien cuadra una ruta con las dos pistas: lo que mide, y castigo por cada giro cerrado, que es lo
// que pasa cuando el primer punto queda a la espalda de la pista
function planCosto(w, o, sal, d, lle) { return planLargoGiros(planCamino(w, o, sal, d, lle)); }
function planLargoGiros(ps) {
  let c = planLargo(ps);
  for (let i = 2; i < ps.length; i++) {
    const g = Math.abs(((bearingTo(ps[i - 1].lat, ps[i - 1].lon, ps[i].lat, ps[i].lon) - bearingTo(ps[i - 2].lat, ps[i - 2].lon, ps[i - 1].lat, ps[i - 1].lon) + 540) % 360) - 180);
    if (g > 60) c += (g - 60) / 6;
  }
  return c;
}
// ---- El mapa del plan ----
// El mismo mapa de siempre (fotos y nombres), en otra instancia que vive solo mientras se ven las pistas o se
// cambia la ruta: dos mapas a la vez le pesan al iPad. planPintar rehace el HTML, así que el mapa vive en un
// elemento propio que se vuelve a colgar en su hueco.
let planMapa = null, planMapaEl = null, planMapaListo = false, planMapaRoto = false;
let planMapaVista = 'todo', planMapaEncuadre = '', planMapaNota = '', planPines = [], planPinMovido = 0, planMapaOjo = null;
let planRed = null;          // {clave, puntos:[[id,lat,lon]], tramos:[[i,j,aerovía]]} de /api/aerovias
let planAtras = [];          // rutas anteriores, para Deshacer
function planMapaSirve() { return !planMapaRoto && typeof mapboxgl !== 'undefined' && !!mapboxgl.Map && typeof mapboxgl.accessToken === 'string' && !!mapboxgl.accessToken; }
function planMapaQuitar() {
  const m = planMapa;
  planPines.forEach(p => p.remove()); planPines = [];
  planMapa = null; planMapaListo = false; planMapaEncuadre = '';
  if (planMapaOjo) { planMapaOjo.disconnect(); planMapaOjo = null; }
  if (m) m.remove();
  if (planMapaEl) planMapaEl.remove();
  planMapaEl = null;
}
function planMapaPoner(el) {
  if (!planMapaSirve()) return;
  const hueco = el.querySelector('[data-plan-mapa]');
  if (!hueco) { if (planMapa) planMapaQuitar(); return; }
  if (planMapa) { hueco.appendChild(planMapaEl); planMapa.resize(); planMapaDibujar(); return; }
  planMapaEl = document.createElement('div');
  planMapaEl.className = 'plan-mapa-gl';
  hueco.appendChild(planMapaEl);
  planPedirRed();
  try {
    // Sin las capas de noche: son mosaicos que arma el servidor y aquí se planea, no se vuela
    const e = JSON.parse(JSON.stringify(style)), d = planAps.llegada;
    Object.keys(e.sources).forEach(k => { if (/^noche/.test(k)) delete e.sources[k]; });
    e.layers = e.layers.filter(l => !/^noche/.test(l.id)); delete e.fog;
    const m = planMapa = new mapboxgl.Map({ container: planMapaEl, style: e, projection: 'mercator', center: [d.lon, d.lat], zoom: 8, attributionControl: false, dragRotate: false, pitchWithRotate: false });
    m.addControl(new mapboxgl.AttributionControl({ compact: true }), 'bottom-right');
    m.touchZoomRotate.disableRotation();
    // Y si el hueco cambia de tamaño por lo que sea (girar la pantalla, abrir el estante), el mapa lo sigue
    planMapaOjo = new ResizeObserver(() => { if (planMapa === m && planMapaEl.clientWidth) m.resize(); });
    planMapaOjo.observe(planMapaEl);
    m.on('load', () => { if (planMapa !== m) return; planMapaCapas(m); planMapaListo = true; planMapaDibujar(); });
    m.on('click', e2 => { if (planMapa === m && planEditando()) planTocarMapa(e2.point); });
  } catch (err) {
    // Sin WebGL queda el dibujo de siempre
    planMapaQuitar(); planMapaRoto = true; planPintar();
  }
}
const planEditando = () => planPaso === 2 && planPuedeCambiar();
const planGeo = f => ({ type: 'FeatureCollection', features: f });
const planLinea = (ps, props) => ({ type: 'Feature', properties: props || {}, geometry: { type: 'LineString', coordinates: planUnir(ps) } });
// Cruzando el Pacífico, la línea sigue por el lado corto en vez de darle la vuelta al mundo
function planUnir(ps) {
  let ant = null;
  return ps.map(p => { let x = p.lon; if (ant != null) x += Math.round((ant - x) / 360) * 360; ant = x; return [x, p.lat]; });
}
function planMapaCapas(m) {
  const txt = (id, src, campo, tam, extra, pinta) => m.addLayer({ id: id, type: 'symbol', source: src, layout: Object.assign({ 'text-field': ['get', campo], 'text-font': FUENTE_MEDIA, 'text-size': tam }, extra), paint: Object.assign({ 'text-color': '#fff', 'text-halo-color': 'rgba(0,0,0,.75)', 'text-halo-width': 1.4 }, pinta) });
  ['red', 'red-pt', 'otras', 'pistas', 'ruta', 'ruta-pt', 'cab'].forEach(k => m.addSource('plan-' + k, { type: 'geojson', data: planGeo([]) }));
  m.addLayer({ id: 'plan-red', type: 'line', source: 'plan-red', paint: { 'line-color': '#dbeafe', 'line-opacity': .22, 'line-width': 1.1 } });
  txt('plan-red-txt', 'plan-red', 'via', 10.5, { 'symbol-placement': 'line', 'symbol-spacing': 260 }, { 'text-color': 'rgba(219,234,254,.6)', 'text-halo-width': 1 });
  m.addLayer({ id: 'plan-red-pt', type: 'circle', source: 'plan-red-pt', paint: { 'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 2, 7, 3.6], 'circle-color': 'rgba(219,234,254,.28)', 'circle-stroke-color': 'rgba(219,234,254,.7)', 'circle-stroke-width': 1 } });
  txt('plan-red-pt-txt', 'plan-red-pt', 'id', 11, { 'text-offset': [0, 1], 'text-anchor': 'top', 'text-optional': true }, { 'text-color': 'rgba(219,234,254,.72)', 'text-halo-width': 1 });
  m.addLayer({ id: 'plan-otras', type: 'line', source: 'plan-otras', paint: { 'line-color': '#fff', 'line-opacity': .55, 'line-width': 1.6, 'line-dasharray': [2, 2.5] } });
  m.addLayer({ id: 'plan-pistas', type: 'line', source: 'plan-pistas', layout: { 'line-cap': 'round' }, paint: { 'line-color': '#fff', 'line-width': 4 } });
  // La línea de la ruta: el morado del mapa grande, más suave, con una sombra que la despega de la foto
  m.addLayer({ id: 'plan-ruta-sombra', type: 'line', source: 'plan-ruta', layout: { 'line-cap': 'round', 'line-join': 'round' }, paint: { 'line-color': '#1e1033', 'line-opacity': .45, 'line-width': 7, 'line-blur': 4 } });
  m.addLayer({ id: 'plan-ruta', type: 'line', source: 'plan-ruta', layout: { 'line-cap': 'round' }, paint: { 'line-color': '#c9a7fb', 'line-width': 3, 'line-dasharray': [1.6, 2] } });
  txt('plan-ruta-txt', 'plan-ruta-pt', 'id', 12, { 'text-font': FUENTE_NEGRITA, 'text-variable-anchor': ['left', 'right', 'top', 'bottom'], 'text-radial-offset': 1.1, 'text-justify': 'auto' });
  txt('plan-cab', 'plan-cab', 'n', 13, { 'text-font': FUENTE_NEGRITA, 'text-allow-overlap': true }, { 'text-color': '#fcd98a' });
}
function planMapaDibujar() {
  const m = planMapa, r = planRutaElegida(), o = planAps.salida, d = planAps.llegada;
  if (!m || !planMapaListo || !r || !o || !d) return;
  const sal = planPistaElegida('salida'), lle = planPistaElegida('llegada'), edita = planEditando();
  const camino = (a, b) => { const c = planCamino(r.wps, o, a, d, b), u = planUmbral(o, a); return u ? [u].concat(c.slice(1)) : c; };
  const ps = camino(sal, lle), dato = (k, f) => m.getSource('plan-' + k).setData(planGeo(f)), pto = (p, props) => ({ type: 'Feature', properties: props, geometry: { type: 'Point', coordinates: [p.lon, p.lat] } });
  dato('ruta', [planLinea(ps)]);
  let n = 0;
  const medio = ps.slice(1, -1).map(p => ({ p: p, id: p.name || 'Punto ' + (++n) }));
  dato('ruta-pt', medio.map(x => pto(x.p, { id: x.id, pista: !!x.p.pista })));
  // Las otras pistas, apagadas: solo el pedazo que cambia
  const pistasDe = ap => planPistas(ap, null, 0).slice(0, 8).map(x => x.n);
  const otras = pistasDe(d).filter(x => x !== lle).map(x => { const c = camino(sal, x), i = c.findIndex(planEsLle); return i < 0 ? null : planLinea(c.slice(Math.max(0, i - 1))); })
    .concat(pistasDe(o).filter(x => x !== sal).map(x => { const c = camino(x, lle); const n = c.slice(1).findIndex(q => !planEsSal(q)); return n > 0 ? planLinea(c.slice(0, n + 2)) : null; })).filter(Boolean);
  dato('otras', otras);
  const rws = [], cab = [];
  [[o, sal], [d, lle]].forEach(([ap, sel]) => pistasDe(ap).forEach(x => {
    const u = planUmbral(ap, x), f = u && dest(u.lat, u.lon, u.hdg, u.largo);
    if (!u) return;
    rws.push(planLinea([u, { lat: f[1], lon: f[0] }]));
    if (x === sel) cab.push(pto(u, { n: x }));
  }));
  dato('pistas', rws); dato('cab', cab);
  const red = edita && planRed && planRed.puntos;
  dato('red', red ? planRed.tramos.map(t => planLinea([t[0], t[1]].map(i => ({ lat: red[i][1], lon: red[i][2] })), { via: t[2] })) : []);
  dato('red-pt', red ? red.map((p, i) => pto({ lat: p[1], lon: p[2] }, { id: p[0], i: i })) : []);
  planPines.forEach(p => p.remove());
  planPines = medio.map(x => {
    // Propios y no los pines de Mapbox: vidrio con aro lila en ruta y ámbar en la pista, con aire para el dedo
    const nudo = document.createElement('div');
    nudo.className = 'plan-nudo' + (x.p.pista ? ' de-pista' : '');
    const pin = new mapboxgl.Marker({ element: nudo, draggable: edita }).setLngLat([x.p.lon, x.p.lat]).addTo(m);
    if (edita) {
      const el = pin.getElement();
      el.setAttribute('aria-label', x.id + ': arrástralo o tócalo para quitarlo');
      pin.on('dragend', () => { planPinMovido = Date.now(); planMoverPunto(x.p, pin.getLngLat()); });
      // Al soltar un arrastre el navegador también manda un clic, y ese no es para quitarlo
      el.addEventListener('click', e => { e.stopPropagation(); if (Date.now() - planPinMovido > 400) planQuitarPunto(x.p); });
    }
    return pin;
  });
  const v = [planMapaVista, sal, lle].join('|');
  if (planMapaEncuadre === v) return;
  const iL = ps.findIndex(planEsLle), iS = Math.max(3, ps.slice(1).findIndex(q => !planEsSal(q)) + 1);
  const de = planMapaVista === 'todo' || iL < 0 ? ps : planMapaVista === 'salida' ? ps.slice(0, iS) : ps.slice(ps[iL].proc || /^BASE /.test(ps[iL].name) ? iL : Math.max(0, iL - 1));
  const ul = planUmbral(d, lle), fin = ul && dest(ul.lat, ul.lon, ul.hdg, ul.largo);
  const cs = planUnir(planMapaVista === 'llegada' && fin ? de.concat([{ lat: fin[1], lon: fin[0] }]) : de), xs = cs.map(c => c[0]), ys = cs.map(c => c[1]);
  m.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: { top: 66, bottom: 74, left: 60, right: 60 }, maxZoom: 11, duration: planMapaEncuadre ? 500 : 0 });
  planMapaEncuadre = v;
}
// ---- Cambiar la ruta tocando el mapa ----
function planPedirRed() {
  const o = planAps.salida, d = planAps.llegada, k = planD && planD.clave;
  if (!o || !d || o.lat == null || d.lat == null || (planRed && planRed.clave === k)) return Promise.resolve(false);
  return fetch('/api/aerovias?lat=' + o.lat + '&lon=' + o.lon + '&dlat=' + d.lat + '&dlon=' + d.lon).then(r => (r && r.ok ? r.json() : null)).catch(() => null).then(x => {
    if (!planD || planD.clave !== k) return false;
    if (x && x.ok) planRed = { clave: k, puntos: x.puntos, tramos: x.tramos };
    else planMapaNota = 'No pude traer las aerovías. Puedes mover los pines, pero quedan en puntos sueltos.';
    planMapaDibujar(); planNotaEditor();
    return !!planRed;
  });
}
function planIndiceRed(p) { return planRed ? planRed.puntos.findIndex(q => q[0] === p.name && Math.abs(q[1] - p.lat) < .02 && Math.abs(q[2] - p.lon) < .02) : -1; }
// La aerovía que une dos puntos, aunque haya otros en medio. Sin ninguna, el tramo es directo (DCT).
function planVia(a, b) {
  const i = planIndiceRed(a), j = planIndiceRed(b);
  if (i < 0 || j < 0) return null;
  const deI = new Set(), deJ = new Set();
  planRed.tramos.forEach(t => { if (t[0] === i || t[1] === i) deI.add(t[2]); if (t[0] === j || t[1] === j) deJ.add(t[2]); });
  // Dos aerovías pueden ir por la misma línea: primero la que dice la ruta que elegiste
  const tit = ((planRutaElegida() || {}).tit || '').split(' ');
  for (const via of [...deI].sort((x, y) => tit.includes(y) - tit.includes(x))) {
    if (!deJ.has(via)) continue;
    const ts = planRed.tramos.filter(t => t[2] === via), visto = new Set([i]), cola = [i];
    while (cola.length) {
      const k = cola.pop();
      if (k === j) return via;
      ts.forEach(t => { const x = t[0] === k ? t[1] : t[1] === k ? t[0] : -1; if (x >= 0 && !visto.has(x)) { visto.add(x); cola.push(x); } });
    }
  }
  return null;
}
// La ruta escrita como en un plan de verdad: RNG UG438 ULQ. Un punto en medio de la misma aerovía no se escribe.
function planTextoRuta() {
  const r = planRutaElegida(), o = planAps.salida, d = planAps.llegada;
  if (!r || !o || !d) return '';
  const todos = planPuntosPara(r.wps, o, planPistaElegida('salida'), d, planPistaElegida('llegada')), k = planCartasActuales();
  // Con carta, como en un plan de verdad: DABID1A VULRI W37 PEI ... AKPEK1C. La salida acaba en su último punto
  // (que ya puede ser el primero de la ruta) y la llegada empieza igual
  const une = x => todos.some(p => p.une === x), deS = todos.filter(p => p.proc === 's' && p.name !== 'ARCO').pop(), deL = todos.find(p => p.proc === 'l'), junto = x => x.nombre.replace(' ', '');
  const ps = (deS && !une('s') ? [deS] : []).concat(todos.filter(p => !p.pista), k.lle && k.lle.star && deL && !une('l') ? [deL] : []);
  const antes = deS && k.sal ? [junto(k.sal.x)] : [], despues = deL && k.lle && k.lle.star ? [junto(k.lle.star)] : [];
  if (!ps.length) return antes.concat(['DCT'], despues).join(' ');
  const nombres = planNombres(ps), out = antes.concat([nombres[0]]);
  let ant = null;
  for (let i = 1; i < ps.length; i++) {
    const v = planVia(ps[i - 1], ps[i]) || 'DCT';
    if (v !== 'DCT' && v === ant) out.pop(); else out.push(v);
    out.push(nombres[i]); ant = v;
  }
  return out.concat(despues).join(' ');
}
function planTxtEditor() {
  return '<b class="plan-texto">' + dspEsc(planTextoRuta()) + '</b>' + dspEsc(planMapaNota || (planEditando() ? 'Arrastra cualquier punto. Toca el mapa para agregar uno, o toca un punto para quitarlo.' : 'Volando, aquí solo cambias la pista.'));
}
function planNotaEditor() { const n = document.getElementById('plan-mapa-nota'); if (n) n.innerHTML = planTxtEditor(); }
function planCercaDe(pt, px) {
  let mejor = null, dm = px;
  ((planRed && planRed.puntos) || []).forEach(p => {
    const q = planMapa.project([p[2], p[1]]), x = Math.hypot(q.x - pt.x, q.y - pt.y);
    if (x < dm) { dm = x; mejor = { name: p[0], lat: p[1], lon: p[2] }; }
  });
  return mejor;
}
// Cerca de un punto de aerovía entra ese; en cualquier otra parte, un punto suelto justo ahí
function planTocarMapa(pt) {
  const n = planCercaDe(pt, 22), ll = n ? null : planMapa.unproject([pt.x, pt.y]);
  return planSumarPunto(n || { name: '', lat: ll.lat, lon: planLon(ll.lng) });
}
// El mapa cuenta de largo al cruzar el Pacífico (185° es -175°)
const planLon = x => ((x + 540) % 360 + 360) % 360 - 180;
const planMismo = (a, b) => Math.abs(a.lat - b.lat) < .001 && Math.abs(a.lon - b.lon) < .001;
const planPar = () => planPistaElegida('salida') + '|' + planPistaElegida('llegada');
// Los puntos que se vuelan de verdad, con los de la pista: sobre esos se edita
function planLista() { return planPuntosPara(planRutaElegida().wps, planAps.salida, planPistaElegida('salida'), planAps.llegada, planPistaElegida('llegada')); }
// Los puntos de la pista se calculan de nuevo en cada vuelta: el del pin ya no es el mismo objeto
function planEnLista(l, p) { return l.find(w => w === p) || l.find(w => (w.name || '') === (p.name || '') && planMismo(w, p)); }
// Entra donde menos alarga la ruta, también entre la base y la final
function planSumarPunto(p) {
  const l = planLista(), d = planAps.llegada, h = (a, b) => haversineNM(a.lat, a.lon, b.lat, b.lon);
  if (l.some(w => planMismo(w, p))) return false;
  const ps = [planAps.salida].concat(l, [planUmbral(d, planPistaElegida('llegada')) || d]);
  let en = 0, min = Infinity;
  for (let i = 0; i < ps.length - 1; i++) { const x = h(ps[i], p) + h(p, ps[i + 1]) - h(ps[i], ps[i + 1]); if (x < min) { min = x; en = i; } }
  // Metido entre los puntos de la pista, esos quedan fijos: si no, la app volvería a ponerlos a su manera
  const fijar = (en < l.length && l[en].pista && planEsSal(l[en])) || (en > 0 && planEsLle(l[en - 1]));
  return planPonerMia(l.slice(0, en).concat([Object.assign({}, p, { mio: planPar() })], l.slice(en)), fijar, p.name ? 'Ahora pasas por ' + p.name + '.' : 'Punto agregado.');
}
function planQuitarPunto(p) {
  const l = planLista(), n = p.name || '';
  p = planEnLista(l, p);
  if (/^SALIDA /.test(n) || (planEsLle(p) && !/^BASE /.test(n) && l.filter(w => planEsLle(w) && !/^BASE /.test(w.name || '')).length < 2)) {
    planMapaNota = (/^SALIDA/.test(n) ? 'La salida' : 'La última final') + ' no se quita: arrástrala adonde la quieras.';
    planNotaEditor();
    return false;
  }
  return planPonerMia(l.filter(w => w !== p), !!p.pista, 'Quité ' + (n || 'el punto') + '.');
}
// Un pin azul soltado junto a un punto de aerovía cae en él; en otra parte se queda donde lo dejaste
function planMoverPunto(p, ll) {
  const l = planLista();
  p = planEnLista(l, p);
  const aqui = { lat: ll.lat, lon: planLon(ll.lng) };
  // Un punto de la carta movido ya no es ese punto: pierde el nombre y las alturas publicadas
  if (p.proc) {
    const c = planCercaDe(planMapa.project(ll), 26) || Object.assign({ name: '' }, aqui);
    return planPonerMia(l.map(w => (w === p ? Object.assign({ pista: true, proc: p.proc }, c) : w)), true, 'Cambiaste ' + (p.name || 'el punto') + ': ya no vas por la carta publicada.');
  }
  if (p.pista) {
    const lle = planPistaElegida('llegada'), u = planUmbral(planAps.llegada, lle), final = /^FINAL /.test(p.name);
    const nm = u && haversineNM(aqui.lat, aqui.lon, u.lat, u.lon), corre = u && Math.abs(((bearingTo(aqui.lat, aqui.lon, u.lat, u.lon) - u.hdg + 540) % 360) - 180);
    const name = final ? 'FINAL ' + lle + ' · ' + Math.round(km(nm)) + ' km' : p.name;
    return planPonerMia(l.map(w => (w === p ? Object.assign({}, p, aqui, { name: name }) : w)), true, final && corre > 4 ? 'Ojo: desde ahí llegas torcido, a ' + Math.round(corre) + '° de la pista.' : 'Moviste ' + name + '.');
  }
  const n = planCercaDe(planMapa.project(ll), 26) || Object.assign({ name: '' }, aqui);
  if (l.some(w => w !== p && planMismo(w, n))) return planQuitarPunto(p);
  return planPonerMia(l.map(w => (w === p ? Object.assign(n, { mio: planPar() }) : w)), false, n.name ? 'Ahora pasas por ' + n.name + '.' : 'Punto movido.');
}
// `fijar`: los puntos de la pista quedan como están. Si no, los sigue poniendo la app.
function planPonerMia(lista, fijar, nota) {
  const r = planRutaElegida(), o = planAps.salida, d = planAps.llegada, sal = planPistaElegida('salida'), lle = planPistaElegida('llegada'), par = planPar();
  const wps = lista.filter(w => fijar || !w.pista || w.mio === par).map(w => (w.pista ? Object.assign({}, w, { mio: par }) : w));
  planAtras.push(r);
  planPonerOpcion({ id: 'mia', tit: 'La tuya', txt: planTxtRuta(wps, o, sal, d, lle), wps: wps, crucero: r.crucero }, true);
  planMapaNota = nota + (planD.plan && planD.plan.firmado ? ' Tendrás que firmar el plan otra vez.' : '');
  planPintar(); planGuardarLuego(true);     // callado: repintar te quitaría el pin de la mano
  return true;
}
function planDeshacer() {
  const r = planAtras.pop();
  if (!r) return Promise.resolve(false);
  if (r.id !== 'mia') planRutas = planRutas.filter(x => x.id !== 'mia');
  planPonerOpcion(r, true);
  planMapaNota = '';
  planPintar(); planGuardarLuego(true);
  return Promise.resolve(true);
}
function planPuntosGuardar() { return planPuntosDe(planCalcular()); }
function planPuntosDe(c, cual) {
  if (!c) return {};
  // Con qué aproximación llegas: de ahí sale la frustrada que dice el copiloto
  const a = planCartasActuales(cual).lle;
  return { aprox: a && a.app ? planNomCarta(a.app) : '', crucero: c.crucero, puntos: c.puntos.map(p => ({ id: p.id, lat: p.lat, lon: p.lon, ft: p.ft, kt: p.kt, tuyo: p.tuyo, alt: p.alt || null, max: p.max, min: p.min, mio: p.mio, proc: p.proc })) };
}
// ---- La ruta del plan, en el mapa ----
// En tierra va entera. En vuelo solo se cambia la aproximación: lo que falta de la ruta se queda.
function planAlMapa(plan, t, soloLlegada) {
  const n = plan.pista_llegada, icao = t.destino;
  const poner = ap => {
    const u = ap && planUmbral(ap, n);
    if (!u || !cur) return false;
    const antes = soloLlegada && routeTarget && routeTarget.icao === icao ? routeWaypoints.filter(w => !w.app && w.carta !== 'l').map(w => ({ id: w.name, proc: w.carta, lat: w.lat, lon: w.lon, ft: w.alt })) : null;
    const lista = antes ? antes.concat(plan.puntos.slice(Math.max(0, plan.puntos.findIndex(planEsLle)))) : plan.puntos;
    pistasCache[icao] = ap.runways;
    aplicarRuta(icao, u.lat, u.lon, lista.map(p => ({ id: p.id, lat: p.lat, lon: p.lon, alt_ft: p.ft })));
    // «Aproximar» del mapa reemplaza estos, como si los hubiera puesto él
    routeWaypoints.forEach(w => { if (/^(BASE|FINAL) /.test(w.name || '')) w.app = true; });
    // Los de una carta se marcan aparte: otra pista en vuelo cambia la llegada entera
    const carta = {}; lista.forEach(p => { if (p.proc) carta[planClavePunto(p)] = p.proc; });
    routeWaypoints.forEach(w => { const x = carta[planClavePunto(w)]; if (x) w.carta = x; });
    routeTarget.pista = n; routeTarget.hdg = u.hdg;
    if (plan.crucero) cruceroManual = plan.crucero;
    drawRoute(); syncProgressButton();
    return true;
  };
  if (planAps.llegada && planAps.llegada.runways && planD && planD.plan && planD.clave.indexOf(plan.par) >= 0) return Promise.resolve(poner(planAps.llegada));
  return fetch('/api/airport?icao=' + encodeURIComponent(icao)).then(r => (r.ok ? r.json() : null)).then(poner).catch(() => false);
}
// La ruta que ya hiciste en el plan de este tramo, si la hay
function planConRuta(t) { const p = t && t.plan; return p && p.puntos && p.pista_llegada && p.par === t.origen + '-' + t.destino ? p : null; }
// «Ver mi ruta»: la del plan, sin volver a preguntar cuál. Volando, lo que ya pasaste no vuelve.
function planVerRuta(t) {
  const p = planConRuta(t);
  if (!p || !cur) { aeroAviso('Plan de vuelo', 'Tu ruta sale en el mapa cuando sepa dónde está el avión.', 6000); return Promise.resolve(false); }
  const aire = lastState && lastState.on_ground === false, lejos = q => haversineNM(q.lat, q.lon, t.destino_lat, t.destino_lon);
  const plan = aire ? Object.assign({}, p, { puntos: p.puntos.filter(q => lejos(q) < lejos({ lat: cur.lat, lon: cur.lng })) }) : p;
  const puesta = aire && routeTarget && routeTarget.icao === t.destino;
  return (puesta ? Promise.resolve(true) : planAlMapa(plan, t)).then(ok => {
    if (!ok) { aeroAviso('Plan de vuelo', 'No pude poner tu ruta en el mapa. Intenta otra vez.', 6000); return false; }
    const b = new mapboxgl.LngLatBounds([cur.lng, cur.lat], [cur.lng, cur.lat]);
    routeWaypoints.concat([routeTarget]).forEach(q => b.extend([q.lon, q.lat]));
    // Un rato para verla entera; después el mapa vuelve a seguir al avión, si lo estaba siguiendo
    const seguia = followMode && autoRecentrar;
    unfollow(); encuadrar(b);
    if (seguia) { autoRecentrar = false; setTimeout(() => { if (!autoRecentrar) { autoRecentrar = true; follow(); } }, 12000); }
    return true;
  });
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
    aeroAviso('Plan de vuelo', 'En ' + (t.destino_nombre || t.destino) + ' la ' + mia.n + ' tiene ' + -mia.frente + ' kt de cola. Te conviene la ' + ops[0].n + ': tócala en el modo aerolínea.', 12000);
    return true;
  });
}
// ---- Otra pista en pleno vuelo ----
// La torre te puede dar una distinta a la del plan: se cambia con un toque, por voz, o el aviso sale solo
// cuando el ATC del juego la asigna (state.pista_atc trae su rumbo y a cuánto está, no su nombre).
let pistaAps = {}, pistaPidiendo = null, pistaTorre = null, pistaAvisada = null, pistaOcupada = false;
const pistaFirmado = t => !!(t && t.plan && t.plan.firmado && t.plan.par === t.origen + '-' + t.destino);
const pistaPedir = url => fetch(url).then(r => (r && r.ok ? r.json() : null)).catch(() => null);
function pistaAp(icao) {
  if (pistaAps[icao]) return Promise.resolve(pistaAps[icao]);
  return pistaPedir('/api/airport?icao=' + encodeURIComponent(icao)).then(a => (a && a.runways && a.runways.length ? (pistaAps[icao] = a) : null));
}
// Todo lo que hace falta para recalcular el plan sin haber abierto el menú
function pistaTraerPlan(t) {
  const listo = () => !!(planD && planD.plan && planD.clave.indexOf(t.origen + '-' + t.destino) >= 0 && ['salida', 'llegada'].every(c => planAps[c] && planAps[c].runways && planCartas[c]));
  if (listo()) return Promise.resolve(true);
  return pistaPedir('/api/despacho/plan').then(d => {
    if (!d || !d.plan) return false;
    planRecibir(d);
    return Promise.all([['salida', t.origen], ['llegada', t.destino]].map(([c, icao]) => Promise.all([pistaAp(icao), pistaPedir('/api/procedimientos?icao=' + encodeURIComponent(icao))]).then(([ap, pr]) => {
      if (planD === d || (planD && planD.clave === d.clave)) { planAps[c] = ap || {}; planCartas[c] = pr || {}; }
    }))).then(() => { planCartasMemo = new Map(); return listo(); });
  });
}
// De donde estás a la final de esa pista, sin la llegada publicada: así te llevaría la torre
function pistaDirecta(ap, n, limpiar) {
  const u = planUmbral(ap, n), elev = parseFloat(ap.elev_ft) || 0;
  if (!u || !cur) return false;
  const p = (la, lo, h, m, id) => { const q = dest(la, lo, (h + 360) % 360, m); return { id: id, lat: q[1], lon: q[0] }; };
  const giro = (a, b) => ((a - b + 540) % 360) - 180;
  const antes = limpiar ? [] : routeWaypoints.filter(w => !w.app && w.carta !== 'l' && !/^(BASE|FINAL) /.test(w.name || '')).map(w => ({ id: w.name, lat: w.lat, lon: w.lon, alt_ft: w.alt }));
  const de = antes[antes.length - 1] || { lat: cur.lat, lon: cur.lng }, nm = haversineNM(de.lat, de.lon, u.lat, u.lon);
  let fin = [20, 10].map(k => p(u.lat, u.lon, u.hdg + 180, k * 1000, 'FINAL ' + n + ' · ' + k + ' km'));
  if (Math.abs(giro(bearingTo(de.lat, de.lon, u.lat, u.lon), u.hdg)) < 20) fin = fin.filter((f, i) => nm > [20, 10][i] / 1.852 + 1);      // ya vienes alineado: solo lo que queda por delante
  else {
    if (nm < 25) fin.shift();
    const f = fin[0];
    if (Math.abs(giro(u.hdg, bearingTo(de.lat, de.lon, f.lat, f.lon))) > 110) fin.unshift(p(f.lat, f.lon, u.hdg + (giro(bearingTo(u.lat, u.lon, de.lat, de.lon), u.hdg) > 0 ? 90 : -90), 9000, 'BASE ' + n));
  }
  let d = 0, sig = u;
  for (let i = fin.length - 1; i >= 0; i--) { d += haversineNM(fin[i].lat, fin[i].lon, sig.lat, sig.lon); sig = fin[i]; fin[i].alt_ft = Math.round((elev + 50 + d * 300) / 100) * 100; }
  const manual = cruceroManual, delPlan = cruceroPlan;
  pistasCache[ap.icao] = ap.runways;
  aplicarRuta(ap.icao, u.lat, u.lon, antes.concat(fin));
  cruceroManual = manual; cruceroPlan = delPlan;
  routeWaypoints.forEach(w => { if (/^(BASE|FINAL) /.test(w.name || '')) w.app = true; });
  routeTarget.pista = n; routeTarget.hdg = u.hdg;
  drawRoute(); syncProgressButton();
  return true;
}
// Devuelve lo que dice el copiloto: qué cambió, o por qué no se pudo
function pistaCambiar(pide) {
  const t = planTramo(), s = lastState, firmado = pistaFirmado(t), suelo = !s || s.on_ground !== false, igual = x => String(x).replace(/^0/, '');
  const icao = suelo ? (t ? t.origen : null) : routeTarget ? routeTarget.icao : firmado ? t.destino : null;
  if (!icao) return Promise.resolve(suelo ? 'Todavía no tienes un viaje: elige la pista cuando armes el plan.' : 'Primero pon un destino en el mapa.');
  if (suelo && !firmado) return Promise.resolve('El plan todavía no está firmado: elige la pista en el paso Pistas.');
  if (pistaOcupada) return Promise.resolve('Espera, todavía estoy cambiando la pista.');
  pistaOcupada = true;
  const fin = txt => { pistaOcupada = false; pistaPintar(); return txt; };
  const nombre = t && icao === t.destino ? t.destino_nombre || icao : t && icao === t.origen ? t.origen_nombre || icao : icao;
  return pistaAp(icao).then(ap => {
    if (!ap) return 'No pude leer las pistas de ' + nombre + '. Intenta otra vez.';
    const ops = planPistas(ap, null, 0).map(o => o.n), iguales = ops.filter(n => igual(n) === igual(pide) || (/\d$/.test(pide) && igual(n).replace(/[LRC]$/, '') === igual(pide)));
    if (!iguales.length) return 'En ' + nombre + ' no hay pista ' + pide + '. Hay: ' + ops.slice().sort().join(', ') + '.';
    if (iguales.length > 1) return '¿Cuál de las dos: ' + iguales.sort().join(' o ') + '?';
    const n = iguales[0], delPlan = firmado && (suelo || icao === t.destino);
    return (delPlan ? pistaTraerPlan(t).then(si => si && planElegirPista(suelo ? 'salida' : 'llegada', n)) : Promise.resolve(true)).then(ok => {
      if (!ok) return 'No pude cambiar la pista. Intenta otra vez.';
      if (suelo) return 'Listo, sales por la ' + n + '. Cámbiala también en el avión.';
      // De cerca la llegada publicada empieza detrás de ti: se va directo a la final
      const cerca = cur && haversineNM(cur.lat, cur.lng, ap.lat, ap.lon) < 40;
      if ((!delPlan || cerca) && !pistaDirecta(ap, n, cerca)) return 'No pude armar la llegada a la ' + n + '.';
      return 'Listo, llegamos por la ' + n + ' y la ruta del mapa ya cambió. Cámbiala también en el avión.';
    });
  }).then(fin, () => fin('No pude cambiar la pista. Intenta otra vez.'));
}
// Cuál de las pistas del destino es la que dio la torre: mismo rumbo y a la misma distancia
function pistaDeTorre(ap, atc) {
  if (!ap || !atc || !cur) return null;
  const l = planPistas(ap, null, 0).map(o => { const u = planUmbral(ap, o.n), r = ap.runways[o.i]; return u && { n: o.n, giro: Math.abs(((u.hdg - atc.rumbo + 540) % 360) - 180), m: Math.abs(haversineNM(cur.lat, cur.lng, r.center[0], r.center[1]) * 1852 - atc.m) }; })
    .filter(x => x && x.giro < 8 && x.m < 2500).sort((a, b) => a.m - b.m);
  // Dos paralelas que de lejos quedan igual de cerca: mejor callar que decir la que no es
  return !l.length || (l[1] && l[1].m - l[0].m < 600) ? null : l[0].n;
}
function pistaVigilar() {
  const s = lastState;
  if (!s || !s.connected || s.on_ground !== false || !routeTarget || !routeTarget.icao || !cur) { pistaTorre = null; return Promise.resolve(false); }
  const icao = routeTarget.icao;
  if (!pistaAps[icao]) {
    if (pistaPidiendo === icao) return Promise.resolve(false);
    pistaPidiendo = icao;
    return pistaAp(icao).then(() => { pistaPidiendo = null; pistaPintar(); return false; });
  }
  const n = pistaDeTorre(pistaAps[icao], s.pista_atc);
  if (n !== pistaTorre) { pistaTorre = n; pistaPintar(); }
  const k = icao + '|' + n;
  if (!n || !routeTarget.pista || n === routeTarget.pista || pistaAvisada === k || pistaOcupada) return Promise.resolve(false);
  pistaAvisada = k;
  const txt = 'La torre te dio la pista ' + n + ' y tu ruta va a la ' + routeTarget.pista + '.';
  aeroAviso('Otra pista', txt + ' Cámbiala en el botón del avión o pídesela al copiloto.', 14000);
  copSumar({ de: 'copiloto', texto: txt + ' ¿La cambio?', botones: ['Cambia a la pista ' + n] }); copPintar(); copDecir(txt + ' ¿La cambio?');
  return Promise.resolve(true);
}
function pistaHtmlDentro() {
  const ap = routeTarget && pistaAps[routeTarget.icao], mia = routeTarget && routeTarget.pista;
  if (!ap) return '';
  const otra = pistaTorre && pistaTorre !== mia;
  return '<span><b>' + (mia ? 'Aterrizas por la pista ' + dspEsc(mia) : '¿Por qué pista llegas?') + '</b><small>' + (otra ? 'La torre te dio la ' + dspEsc(pistaTorre) + ': tócala.' : '¿La torre te dio otra? Tócala.') + '</small></span><span class="pista-ops">'
    + planPistas(ap, null, 0).map(o => o.n).sort().map(n => '<button type="button" class="' + (n === mia ? 'on' : n === pistaTorre ? 'torre' : '') + '" data-plan="pista-' + dspEsc(n) + '" aria-pressed="' + (n === mia) + '"' + (pistaOcupada ? ' disabled' : '') + '>' + dspEsc(n) + '</button>').join('') + '</span>';
}
function pistaPintar() {
  const h = pistaHtmlDentro();
  document.querySelectorAll('.pista-caja').forEach(el => { if (el.dataset.h !== h) { el.dataset.h = h; el.innerHTML = h; el.classList.toggle('hidden', !h); } });
}
// En vuelo: por dónde vas a aterrizar y las otras pistas a un toque
function planHtmlVuelo() {
  const h = pistaHtmlDentro();
  return (routeTarget || pilEstado() ? pilHtml() : '') + '<div class="dsp-plan-sugerido pista-caja' + (h ? '' : ' hidden') + '" role="status">' + h + '</div>';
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
  let final = 300;
  if (vale) {
    // De bajada = en la segunda mitad y por debajo del crucero; las demás alturas son de la subida
    const ps = p.puntos.concat([routeTarget]), falta = [0];
    for (let i = ps.length - 2; i >= 0; i--) falta.unshift(falta[0] + haversineNM(ps[i].lat, ps[i].lon, ps[i + 1].lat, ps[i + 1].lon));
    p.puntos.forEach((q, i) => { alturas[planClavePunto(q)] = { ft: q.ft, tuyo: !!q.tuyo, max: q.max || null, min: q.min || null, baja: falta[i] < falta[0] / 2 && (q.ft < p.crucero || !!q.min) }; });
    // Pies por milla de la final: 3 grados, o más si el último mínimo de la carta deja más alto (hasta 4)
    p.puntos.forEach((q, i) => { if (q.min && !q.tuyo && falta[i] > 3 && falta[i] <= 15) final = Math.max(300, Math.min(400, (q.min - destElevFt() - 50) / falta[i])); });
  }
  const puntos = routeWaypoints.map(w => Object.assign({ id: w.name || 'el punto', lat: w.lat, lon: w.lon, ft: null }, alturas[planClavePunto(w)]));
  puntos.push({ id: 'la pista' + (routeTarget.pista ? ' ' + routeTarget.pista : ''), lat: routeTarget.lat, lon: routeTarget.lon, ft: null });
  // `margen`: millas para frenar, las mismas con las que el menú dice cuándo bajar
  return { puntos: puntos, destino: routeTarget.icao || null, crucero: vale ? cruceroManual || p.crucero : null, margen: perfilActivo().margenTod || 0, final: Math.round(final) };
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
  const tuyo = (p && p.tuyo) || [];     // lo que moviste en el avión: se respeta hasta «Volver a la ruta»
  let txt = pilMotivo || 'Sigue la ruta del mapa girando el rumbo y la altura. La velocidad, los flaps y el tren son tuyos.';
  if (p && p.estado === 'armado') txt = 'Listo. Despega tú y a 1.000 pies del suelo tomo la ruta.';
  else if (tuyo.indexOf('rumbo') >= 0) txt = 'El rumbo y la altura son tuyos: no los toco. Sigo pendiente de la ruta por si quieres volver.';
  else if (p) {
    const alt = lastState.alt, mov = p.alt == null || alt == null ? '' : Math.abs(p.alt - alt) < 250 ? ' · ' + n(p.alt) + ' ft' : (p.alt > alt ? ' · subiendo a ' : ' · bajando a ') + n(p.alt) + ' ft';
    txt = 'Voy a ' + p.a + (p.nm != null ? ', a ' + n(Math.round(km(p.nm))) + ' km' : '') + (p.rumbo ? ' · rumbo ' + String(p.rumbo).padStart(3, '0') : '') + (p.alturas ? mov : ' · la altura es tuya');
    if (p.vuelta) txt = (p.vuelta.dando ? 'Dando vueltas en ' : 'Vamos altos: voy a dar vueltas en ') + p.vuelta.en + ' hasta bajar a ' + n(p.vuelta.ft) + ' ft';
  }
  return '<span><b>Piloto automático</b><small>' + dspEsc(txt) + '</small></span>' + (tuyo.length ? '<button type="button" class="dsp-btn dsp-prim" data-plan="seguir"' + (pilOcupado ? ' disabled' : '') + '>Volver a la ruta</button>' : '')
    + (p && p.vuelta ? '<button type="button" class="dsp-btn dsp-sec" data-plan="sinvueltas">No des vueltas</button>' : '')
    + '<button type="button" class="dsp-btn ' + (p ? 'dsp-sec' : 'dsp-prim') + '" data-plan="' + (p ? 'soltar' : 'seguir') + '"'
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
  if (firmado && c) Object.assign(cambios, planPuntosDe(c, { [cual]: n }), { cambio_pista: true });
  return planEnviar(cambios).then(ok => {
    if (ok && !firmado) planBuscarRutas(planD.clave);
    if (!ok || !firmado) return ok;
    dspPedir('/api/despacho');
    return lastState && lastState.on_ground === false && cual === 'llegada' ? planAlMapa(planD.plan, planTramo(), true) : ok;
  });
}
function planPonerPunto(c, k, campo, v) {
  const p = c.puntos.find(x => planClavePunto(x) === k);
  if (!p) return false;
  const e = { ft: p.ft, kt: p.kt };
  e[campo] = campo === 'ft' ? Math.max(0, Math.min(60000, Math.round(v / 100) * 100)) : Math.max(40, Math.min(600, Math.round(v)));
  if (e.ft === p.ftAuto && e.kt === p.ktAuto) delete planEditados[k]; else planEditados[k] = e;
  return true;
}
function planCambiarPunto(k, campo, v) {
  if (!isFinite(v)) { planPintar(); return; }
  const c = planCalcular();
  if (!c) return;
  if (k === 'crucero') planD.plan = Object.assign({}, planD.plan, { crucero: Math.max(3000, Math.min(60000, Math.round(v / 500) * 500)) });
  else if (!planPonerPunto(c, k, campo, v)) return;
  planPintar(); planGuardarLuego(true);
}
// Varios toques seguidos en + son un solo guardado
let planTimer = null;
function planGuardarLuego(callado) {
  clearTimeout(planTimer);
  planTimer = setTimeout(function va() {
    if (planOcupado) { planTimer = setTimeout(va, 400); return; }
    const fir = !!(planD && planD.plan && planD.plan.firmado);
    // Guardar puede quitar la firma, y eso sí hay que mostrarlo
    planEnviar(planPuntosGuardar(), callado).then(ok => { if (ok && callado && fir && !planD.plan.firmado && !planArrastre) planPintar(); });
  }, 700);
}
function planTraerRuta(acc) {
  if (acc === 'cambiar') { planPaso = 2; planPintar(); return Promise.resolve(true); }
  if (acc === 'deshacer') return planDeshacer();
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
  planRutaId = id; planMapaEncuadre = ''; planMapaNota = ''; planAtras = [];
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
  if (acc === 'sinvueltas') return pilPedir({ vueltas: false }).then(d => { if (!d.ok) aeroAviso('Piloto automático', d.motivo, 6000); return !!d.ok; });
  if (acc.indexOf('pista-') === 0) {
    if (routeTarget && acc.slice(6) === routeTarget.pista) return Promise.resolve(false);
    const p = pistaCambiar(acc.slice(6)); pistaPintar();
    return p.then(txt => { aeroAviso('Pista', txt, 8000); return /^Listo/.test(txt); });
  }
  if (acc === 'sb-abrir') { planSbEspera = true; return Promise.resolve(true); }       // el enlace se abre solo
  if (acc === 'sb-traer') return planTraerCuentas();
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
  setInterval(pistaVigilar, 5000);
  setInterval(pilVigilar, 1000);
  // El panel ancho es solo del plan: si no, se queda ancho en las otras pantallas
  const salir = () => { planMapaQuitar(); modal.classList.remove('plan-ancho'); };
  document.addEventListener('aero-pestana', e => { if (e.detail === 'plan') planPedir(); else salir(); });
  document.addEventListener('aero-cerrar', salir);
  // Al volver de simBrief se traen solas; si todavía no lo generó, queda el botón
  document.addEventListener('visibilitychange', () => { if (planSbEspera && document.visibilityState === 'visible' && dspPestana === 'plan') planTraerCuentas(true); });
  modal.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('[data-plan],[data-plan-paso],[data-plan-pista],[data-plan-ruta],[data-plan-vista],[data-plan-perfil],[data-plan-pto],[data-plan-mas],[data-plan-auto]');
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
    } else if (s.planVista) { planMapaVista = s.planVista; planMapaEncuadre = ''; planPintar(); }
    else if (s.planPerfil) { planPerfilVista = s.planPerfil; planPintar(); }
    else if (s.planPto) { planPunto = s.planPto; planPintar(); planMostrarFila(); }
    else if (s.planRuta) planTraerRuta(s.planRuta);
    else if (s.planAuto) { delete planEditados[s.planAuto]; planPintar(); planGuardarLuego(); }
    else if (s.planMas) {
      const [k, campo, paso] = s.planMas.split('|'), c = planCalcular();
      const p = c && (k === 'crucero' ? { ft: c.crucero } : c.puntos.find(x => planClavePunto(x) === k));
      if (p) planCambiarPunto(k, campo, p[campo] + +paso);
    }
  });
  modal.addEventListener('pointerdown', planPerfilTocar);
  modal.addEventListener('pointermove', planPerfilMover);
  modal.addEventListener('pointerup', planPerfilSoltar);
  modal.addEventListener('pointercancel', planPerfilSoltar);
  window.addEventListener('resize', planPerfilPintar);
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
    if (e.target.dataset && e.target.dataset.planCarta) { planElegirCarta(e.target.dataset.planCarta, e.target.value); return; }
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
