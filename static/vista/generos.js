/* generos.js — Qué nubes hay según el METAR (lógica pura; las dibuja nubes2.js).

   El METAR dice cuánto tapa cada capa y a qué altura, y solo nombra dos nubes: CB (cumulonimbo) y TCU (cúmulo en torre).
   El género de las demás se DEDUCE como lo haría un observador: por la altura de la base, cuánto cubre, si llueve parejo o
   a chubascos y qué tan húmedo está el aire. `seguro` dice si lo nombra el METAR o si es deducido. El techo casi nunca
   se sabe: es el normal de cada nube. Lo que el METAR no trae no se inventa: CAVOK es cielo sin nubes. */
(function (raiz) {
'use strict';
const lim = (v, a, b) => Math.max(a, Math.min(b, v)), KM = .0003048;
const CUBRE = { FEW: .2, SCT: .45, BKN: .8, OVC: 1, VV: 1 };
const NOMBRE = { humilis: 'Cúmulos chicos', mediocris: 'Cúmulos', congestus: 'Cúmulos en torre', cb: 'Cumulonimbos', sc: 'Estratocúmulos', st: 'Estratos', ns: 'Nimbostratos', fractus: 'Jirones', ac: 'Altocúmulos', as: 'Altostratos', ci: 'Cirros', cc: 'Cirrocúmulos', cs: 'Cirrostratos', yunque: 'Yunque de la tormenta' };
const CUANTO = c => c >= 1 ? 'todo cubierto' : c >= .8 ? 'casi cubierto' : c >= .45 ? 'dispersas' : 'pocas';

// {capas: [{cubre, pies (sobre la pista), nombrada: 'CB'|'TCU'|null}], temp, rocio, vis (m o null), y qué está pasando}
function leer(raw) {
  // Lo que viene después de BECMG, TEMPO o RMK es pronóstico o notas, no el cielo de ahora
  const s = ' ' + String(raw || '').toUpperCase().split(/\s(?:RMK|BECMG|TEMPO|NOSIG)\b/)[0].replace(/=/g, ' ').replace(/\s+/g, ' ') + ' ', capas = [];
  for (const m of s.matchAll(/ (FEW|SCT|BKN|OVC|VV)(\d{3})(CB|TCU)?(?:\/\/\/)?(?= )/g)) capas.push({ cubre: CUBRE[m[1]], pies: +m[2] * 100, nombrada: m[3] || null, vv: m[1] === 'VV' });
  const t = s.match(/ (M?\d{2})\/(M?\d{2})? /), n = x => x == null ? null : +x.replace('M', '-'), sm = s.match(/ (M)?(?:(\d+) )?(\d+)(?:\/(\d+))?SM /), v = s.match(/ (\d{4})(?:NDV)? (?!\d{4}Z)/);
  const w = s.match(/ (\d{3}|VRB)P?(\d{2,3})(?:G\d+)?(KT|MPS|KMH) /);
  const vis = / CAVOK /.test(s) ? 9999 : sm ? Math.round(((+sm[2] || 0) + sm[3] / (sm[4] || 1)) * 1609) : v ? +v[1] : null, hay = r => r.test(s);
  return { capas: capas.sort((a, b) => a.pies - b.pies), temp: t ? n(t[1]) : null, rocio: t ? n(t[2]) : null, vis, viento: w ? { de: w[1] === 'VRB' ? null : +w[1], kt: +w[2] * ({ KT: 1, MPS: 1.944, KMH: .54 })[w[3]] } : null,
    lejos: hay(/ VCTS[A-Z]* /) && !hay(/ [-+]?TS[A-Z]* /), tormenta: hay(/ [-+]?(?:VC)?TS[A-Z]* /), chubasco: hay(/ [-+]?(?:VC)?(?:TS|SH)(?:RA|SN|GS|GR|PL|DZ)*[A-Z]* /), lluvia: hay(/ [-+]?(?:RA|SN|FZRA|RASN|SNRA|DZRA|RADZ|PL|SG)[A-Z]* /), llovizna: hay(/ [-+]?(?:FZ)?DZ[A-Z]* /), niebla: hay(/ (?:FZ|MI|BC|PR|VC)?FG /), fuerte: hay(/ \+(?:TS|SH|RA|SN)[A-Z]* /),
    claro: hay(/ (?:CAVOK|SKC|CLR|NSC|NCD) /), dice: capas.length > 0 || hay(/ (?:CAVOK|SKC|CLR|NSC|NCD) /) };
}

// Desde qué alturas se cuentan medias y altas (pies): en el trópico todo pasa más arriba que en los polos
const pisos = lat => { const a = Math.abs(lat || 0); return a < 25 ? [6500, 22000, 50000] : a < 60 ? [6500, 18000, 39000] : [6500, 12000, 27000]; };

/* `o`: {elev (pies), lat, noche}. Devuelve las capas de abajo a arriba: {g, nombre, seguro, cubre, base y techo (km sobre el
   mar), pies (sobre la pista), lluvia (0 a 1)} */
function capas(m, o) {
  if (!m || typeof m === 'string') m = leer(m); o = o || {}; const elev = o.elev || 0, [medio, alto, tope] = pisos(o.lat), seco = m.temp != null && m.rocio != null ? m.temp - m.rocio : 5, r = [];
  const mete = (g, c, gruesoKm, seguro, x) => { const base = (elev + c.pies) * KM; r.push(Object.assign({ g, nombre: NOMBRE[g], seguro: !!seguro, cubre: c.cubre, pies: c.pies, base, techo: base + gruesoKm, lluvia: 0 }, x)); };
  const hayCb = m.capas.some(c => c.nombrada === 'CB'), agua = m.fuerte ? 1 : .6;
  m.capas.forEach((c, i) => {
    const p = c.pies, tapa = c.cubre >= .8;
    if (c.nombrada === 'CB') return mete('cb', c, Math.max(5, tope * KM * .92 - (elev + p) * KM), true, { lluvia: m.chubasco || m.tormenta || m.lluvia ? agua : 0 });
    if (c.nombrada === 'TCU') return mete('congestus', c, 3.2, true, { lluvia: m.chubasco ? agua * .6 : 0 });
    // Arriba: con la tormenta encima, lo que tapa es el yunque regado. Los cirrocúmulos son los más raros de todos: salen del
    // mismo aire movido que hace altocúmulos, así que se deducen solo si los hay debajo
    if (p >= alto) return m.tormenta && !m.lejos && tapa ? mete('yunque', c, 1.6) : mete(c.cubre >= .8 ? 'cs' : m.capas.some(q => q.pies >= medio && q.pies < alto && q.cubre < .8) ? 'cc' : 'ci', c, .5);
    if (p >= medio) return m.lluvia && c.cubre >= 1 ? mete('ns', c, 3, false, { lluvia: agua }) : mete(tapa ? 'as' : 'ac', c, tapa ? 1.4 : .5);
    if (c.vv || m.niebla && p < 1000 && tapa) return mete('st', c, .35);
    // Tapado abajo: con lluvia pareja es nimbostrato; muy bajo, húmedo o con llovizna es estrato; lo demás, estratocúmulo
    if (c.cubre >= 1 && m.lluvia && !m.chubasco) return mete('ns', c, 3.5, false, { lluvia: agua });
    if (tapa && (m.llovizna && p < 2500 || p < 1000 || p < 1500 && seco <= 2)) return mete('st', c, .45);
    if (tapa) return mete('sc', c, .9);
    // Suelto abajo: con mal tiempo son jirones; sin calor (de noche o aire húmedo y bajo) panes de estratocúmulo; con sol, cúmulos
    if (p < 1200 && (m.lluvia || m.niebla || m.capas.slice(i + 1).some(q => q.cubre >= .8 && q.pies < medio))) return mete('fractus', c, .35);
    if (m.chubasco && !hayCb) return mete('congestus', c, 2.8, false, { lluvia: agua * .6 });
    if (o.noche && seco <= 4 || p < 1500 && seco <= 2) return mete('sc', c, .6);
    if (c.cubre < .4 && !m.tormenta && !hayCb) return mete('humilis', c, .55);
    return mete('mediocris', c, m.tormenta || hayCb ? 1.9 : lim(.8 + seco * .05, .9, 1.6)); });
  // Truenos sin CB en la lista: la nube existe aunque la estación no la haya nombrado. Sale de la capa más baja que no sea jirón
  if (m.tormenta && !hayCb) { const c = m.capas.find(q => q.pies >= 1200) || m.capas[0] || { pies: 3000 }; mete('cb', { pies: c.pies, cubre: .2 }, Math.max(5, tope * KM * .92 - (elev + c.pies) * KM), false, { lluvia: agua }); }
  // Está lloviendo y ninguna de la lista llueve: a chubascos el agua cae de torres metidas entre las otras; pareja, sale de la
  // capa más alta que tape, que entonces es nimbostrato
  if (!r.some(c => c.lluvia)) {
    if (m.chubasco && m.capas.length) { const c = m.capas.find(q => q.pies >= 1200) || m.capas[0]; if (c.pies < medio) mete('congestus', { pies: c.pies, cubre: .2 }, 2.8, false, { lluvia: agua * .6 }); }
    else if (m.lluvia) { const c = r.filter(q => q.cubre >= .8 && q.pies < alto).sort((a, b) => b.base - a.base)[0]; if (c) Object.assign(c, { g: 'ns', nombre: NOMBRE.ns, techo: c.base + 3, lluvia: agua }); }
  }
  // Una tormenta sobre la pista siempre lleva su yunque encima, lo nombre o no el informe
  if (m.tormenta && !m.lejos && !r.some(c => c.g === 'yunque')) { const t = r.find(c => c.g === 'cb').techo - .9; mete('yunque', { pies: t / KM - elev, cubre: .8 }, 1.6); }
  return r.sort((a, b) => a.base - b.base);
}
// Cuánta luz se come el mal tiempo (0 a 1), además de lo que tape cada capa. Con la tormenta encima, al mediodía parece tarde
const penumbra = m => !m ? 0 : m.tormenta ? (m.lejos ? .45 : m.fuerte ? .95 : .8) : m.capas.some(c => c.nombrada === 'CB') ? .35 : m.fuerte ? .55 : m.chubasco ? .3 : m.lluvia ? .25 : 0;
// De qué número nace el cielo: otro informe, otras nubes; el mismo informe, siempre las mismas
const semilla = raw => { let h = 2166136261; for (const c of String(raw || '')) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; };
// Hacia dónde y qué tan rápido va una nube (m/s; x al este, z al sur). `vi`: el viento de la pista; `suelo` y `alt` en km. Sin
// rozar el suelo sopla más y gira unos 25° a la derecha (en el sur, a la izquierda); hacia los 10 km manda el del oeste
function viento(vi, suelo, alt, sur) {
  const h = Math.max(0, alt - suelo), kt = vi ? vi.kt : 6, de = vi && vi.de != null ? vi.de : 270, k = lim(h / 1.2, 0, 1), a = (de + (sur ? -25 : 25) * k + 180) * Math.PI / 180, v = Math.max(4, kt) * (1 + .7 * k) * .5144, o = lim((h - 3) / 7, 0, 1);
  return { x: Math.sin(a) * v * (1 - o) + 24 * o, z: -Math.cos(a) * v * (1 - o) + 4 * o };
}
// El METAR y lo que el avión vivió de verdad, juntos. `c`: lo que manda server/cielo.py (`raw` solo llega si el juego lleva el
// clima real); `o`: {lat, noche, llueve}. Manda el juego: la capa que cruzó, o la lluvia que le cae, quita a las del METAR
// que estén en ese lugar. Devuelve {capas, met, raw}, o null si no se sabe nada
function delJuego(c, o) {
  if (!c || c.cubre == null && !c.raw) return null; o = o || {};
  const met = leer(c.raw || ''); let l = c.raw ? capas(met, { elev: c.elev, lat: o.lat, noche: o.noche }) : [];
  if (c.base != null && c.cubre > 0 && (c.fuente === 'juego' || !c.raw) && !(o.llueve && l.some(q => q.lluvia))) {
    const base = c.base * KM, techo = Math.max(base + .35, (c.techo || 0) * KM), g = o.llueve ? 'ns' : c.cubre >= .7 ? 'sc' : 'mediocris';
    l = l.filter(q => q.techo < base - .2 || q.base > techo + .2); l.push({ g, nombre: NOMBRE[g], seguro: false, cubre: c.cubre, pies: c.base - (c.elev || 0), base, techo, lomo: techo, lluvia: o.llueve ? .6 : 0 }); l.sort((p, q) => p.base - q.base); }
  return { capas: l, met, raw: c.raw || 'JUEGO' };
}
// Sin saber nada del cielo quedan unos cúmulos sueltos, a poco más de un kilómetro del suelo. Se quedan a su altura aunque
// abajo pasen montañas: solo se mudan si el suelo casi las toca o quedó muy abajo
function sueltas() {
  let base = null; return piso => { if (base === null || piso > base - .45 || piso < base - 2.6) base = piso + 1.1;
    return { capas: [{ g: 'mediocris', nombre: NOMBRE.mediocris, seguro: false, cubre: .3, pies: 3600, base, techo: base + 1.2, lluvia: 0 }], met: leer(''), raw: 'SUELTAS' }; };
}
// Dos informes con el mismo cielo son el mismo cielo, aunque cambie la hora: no hay que volver a sembrar
const firma = (l, m) => l.map(c => c.g + Math.round(c.cubre * 5) + '@' + Math.round(c.base * 4) + (c.lluvia ? 'r' : '')).join(' ') + (m && m.tormenta ? m.lejos ? ' lejos' : ' truena' : '');
const API = { leer, capas, delJuego, sueltas, firma, viento, pisos, penumbra, semilla, NOMBRE, CUANTO };
raiz.Generos = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
