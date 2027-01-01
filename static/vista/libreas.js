/* libreas.js — Resuelve las 152 aerolíneas (y las 40 Plus) de datos/aerolineas_3d_plus.json. Lógica pura.

   Mantiene compatibilidad con los slugs cortos de server/flota.py (ej. american -> american_airlines,
   latam -> latam_colombia, clic -> clic_air) y respeta los acabados exteriores afinados con fotos reales
   para las 9 aerolíneas colombianas (base.fijoExt). */
(function (raiz) {
'use strict';

// Equivalencias entre los slugs que entrega server/flota.py / flota.txt y los 152 slugs de aerolineas_3d_plus.json
const ALIAS = {
  acey: 'united_express',
  air_crete: 'sky_express',
  air_portugal: 'tap_air_portugal',
  alaska: 'alaska_airlines',
  all_nippon: 'all_nippon_airways',
  aloha: 'aloha_airlines',
  american: 'american_airlines',
  asiana: 'asiana_airlines',
  atlantic: 'atlantic_airways',
  austrian: 'austrian_airlines',
  azal: 'azerbaijan_airlines',
  bangla_airlines: 'biman_bangladesh_airlines',
  bauhinia: 'hong_kong_airlines',
  cathay: 'cathay_pacific',
  china_eastern_airlines: 'china_eastern',
  china_southern_airlines: 'china_southern',
  clic: 'clic_air',
  copa: 'copa_airlines',
  corsair: 'corsair_international',
  delta: 'delta_air_lines',
  eastern: 'eastern_air_lines',
  estonian: 'estonian_air',
  ethiopian: 'ethiopian_airlines',
  etihad: 'etihad_airways',
  eva: 'eva_air',
  fda: 'fuji_dream_airlines',
  fiji: 'fiji_airways',
  flying_bulgaria: 'bulgaria_air',
  french_blue: 'french_bee',
  frontier: 'frontier_airlines',
  frontier_flight: 'frontier_airlines',
  hifly: 'hi_fly',
  hifly_malta: 'hi_fly',
  iranair: 'iran_air',
  japan_air: 'japan_airlines',
  jetsmart: 'jetsmart_colombia',
  latam: 'latam_colombia',
  lituanica: 'air_lituanica',
  lloydaereo: 'lloyd_aereo_boliviano',
  lot: 'lot_polish_airlines',
  mahanair: 'mahan_air',
  new_zealand: 'air_new_zealand',
  newzealand: 'air_new_zealand',
  nh: 'all_nippon_airways',
  northwest: 'northwest_airlines',
  pegasus: 'pegasus_airlines',
  saint_pierre: 'air_saint_pierre',
  scandinavian: 'scandinavian_airlines',
  singapore: 'singapore_airlines',
  sky: 'sky_airline',
  skywest: 'skywest_airlines',
  south_african: 'south_african_airways',
  southafrican: 'south_african_airways',
  southwest: 'southwest_airlines',
  spirit: 'spirit_airlines',
  springbock: 'south_african_airways',
  springbok: 'south_african_airways',
  sva: 'saudia',
  t_way_air: 'tway_air',
  tap: 'tap_air_portugal',
  thai: 'thai_airways',
  united: 'united_airlines',
  viet_nam_airlines: 'vietnam_airlines',
  vietnam: 'vietnam_airlines',
  virgin: 'virgin_atlantic',
  wizzair: 'wizz_air',
};

const HEX = /^#[0-9a-f]{6}$/i;
const hexOk = (v, def) => (typeof v === 'string' && HEX.test(v) ? v : def);
const hexNum = (h, def) => (typeof h === 'string' && HEX.test(h) ? parseInt(h.slice(1), 16) : def);

function mezclaHex(a, b, t) {
  const n1 = hexNum(a, 0x333844), n2 = hexNum(b, 0x333844);
  const r = Math.round(((n1 >> 16) & 255) * (1 - t) + ((n2 >> 16) & 255) * t);
  const g = Math.round(((n1 >> 8) & 255) * (1 - t) + ((n2 >> 8) & 255) * t);
  const bl = Math.round((n1 & 255) * (1 - t) + (n2 & 255) * t);
  return '#' + ((1 << 24) + (r << 16) + (g << 8) + bl).toString(16).slice(1);
}

function normalizar(s) {
  return String(s || '').trim().toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
}

function resolverSlug(s, mapa) {
  const k = normalizar(s);
  if (!k) return null;
  if (mapa && mapa[k]) return k;
  const al = ALIAS[k];
  if (al && (!mapa || mapa[al])) return al;
  return mapa && mapa[k] ? k : al || null;
}

function buscar(s, mapa) {
  if (!mapa) return null;
  const k = resolverSlug(s, mapa);
  return k && mapa[k] ? mapa[k] : null;
}

function validarAros(aros) {
  if (!Array.isArray(aros)) return [];
  return aros.filter(a => Array.isArray(a) && a.length >= 3 && HEX.test(a[0]) && Number.isFinite(+a[1]) && Number.isFinite(+a[2]))
    .map(a => [a[0], +a[1], +a[2]]);
}

/* Arma el objeto de estilo que consume static/vista/index.html combinando:
   1. Datos reales del JSON (152 base + 40 con `plus`)
   2. Sobrescritura manual (`base`) para nuestras 9 aerolíneas colombianas afinadas con fotos reales
   3. Respaldo por color de logo (`colores`) si la aerolínea no está en el JSON */
function armar(slug, mapa, base, logoArchivo, colores, conPantalla = []) {
  const h = base || {};
  const raw = buscar(slug, mapa);
  const plus = raw && raw.plus ? raw.plus : null;
  const as = plus && plus.asiento ? plus.asiento : null;
  const arq = plus && plus.arquitectura ? plus.arquitectura : null;
  const srv = plus && plus.servicio ? plus.servicio : null;
  const ext = plus && plus.exterior ? plus.exterior : null;
  const mood = plus && plus.moodLighting ? plus.moodLighting : null;
  const duda = !!(raw && raw.duda);

  const marca = hexOk(h.marca, hexOk(raw && raw.marca, (colores && colores[0]) || '#4a6078'));
  const cuero = hexOk(h.cuero, hexOk(as && as.cuero, hexOk(raw && raw.cuero, mezclaHex(marca, '#262932', .7))));
  const cuero2 = hexOk(h.cuero2, mezclaHex(cuero, '#0e1016', .28));
  const borde = hexOk(h.borde, hexOk(as && as.cabeceraColor, hexOk(raw && raw.cabecera, marca)));
  const espalda = hexOk(h.espalda, hexOk(as && as.respaldoPlastico, '#cfd1d4'));
  const espalda2 = hexOk(h.espalda2, mezclaHex(espalda, '#14171d', .14));
  const mesa = hexOk(h.mesa, hexOk(as && as.mesitaColor, '#c2c5c9'));
  const piso = hexOk(h.piso, hexOk(arq && arq.alfombraColor, hexOk(raw && raw.alfombra, mezclaHex(marca, '#343843', .8))));
  const pasillo = hexOk(h.pasillo, mezclaHex(piso, '#d4d9e2', .12));

  // Exterior: si base.fijoExt (9 colombianas revisadas con fotos reales), manda base; si no, manda el JSON
  const fija = !!h.fijoExt;
  const patronRaw = raw && raw.puntaPatron || 'solido';
  const puntaPatron = fija ? null : (duda ? (patronRaw === 'ninguno' ? 'ninguno' : 'solido') : patronRaw);
  const motor = fija ? hexOk(h.motor, '#e3e7ea') : hexOk(ext && ext.motor, hexOk(raw && raw.motor, hexOk(h.motor, '#e3e7ea')));
  const labioMotor = hexOk(h.labioMotor, hexOk(ext && ext.labioMotor, hexOk(raw && raw.labioMotor, '#eaedf2')));
  const alaDef = puntaPatron === 'ninguno' ? '#b6bec6' : marca;
  const ala = fija ? hexOk(h.ala, alaDef) : hexOk(ext && ext.ala, hexOk(raw && raw.ala, hexOk(h.ala, alaDef)));
  const alaSecundario = fija ? null : hexOk(ext && ext.alaSecundario, hexOk(raw && raw.alaSecundario, null));
  const aros = fija ? (h.aros || []) : (duda ? [] : validarAros(ext && ext.aros || raw && raw.aros || h.aros));
  const canoaPunta = fija ? (h.canoaPunta || null) : hexOk(ext && ext.canoaPunta, hexOk(raw && raw.canoaPunta, h.canoaPunta || null));

  // IFE y detalles de asiento para Fase 6 (cuero vs tela, soporte móvil, enchufe, cabecera)
  const ifeTipo = (plus && plus.ife && plus.ife.tipo) || (raw && raw.ife) || null;
  const fina = h.fina !== undefined ? !!h.fina : (ifeTipo ? ifeTipo !== 'pantalla' : !conPantalla.includes(slug));
  const material = h.material || (as && as.material) || null;
  const textura = h.textura || (as && as.textura) || null;
  const enchufe = h.enchufe || (plus && plus.ife && plus.ife.enchufe) || null;
  const cabeceraTipo = h.cabeceraTipo || (as && as.cabeceraTipo) || null;

  // Luces LED y uniforme de tripulación
  const ledHex = hexOk(mood && mood.cruceroNoche, hexOk(raw && raw.moodLighting, null));
  const led = h.led !== undefined ? h.led : hexNum(ledHex, 0x8f7bff);
  const techo = h.techo !== undefined ? h.techo : hexNum(ledHex ? mezclaHex(ledHex, '#ffffff', .35) : null, 0xa3aee6);
  const uniforme = srv && srv.uniforme ? { principal: hexOk(srv.uniforme.principal, '#232838'), detalle: hexOk(srv.uniforme.detalle, marca) } : null;
  const carrito = hexOk(srv && srv.carritoColor, '#c4c8ce');

  const nM = hexNum(marca, 0x4a6078);
  const cr = ((nM >> 16) & 255) / 255, cg = ((nM >> 8) & 255) / 255, cb = (nM & 255) / 255;
  const lg = logoArchivo || h.logo || null;

  return {
    fina,
    logo: lg,
    sinLogo: !lg,
    letrero: h.sinLetrero ? 0 : 1,
    nombre: h.nombre || (plus && plus.identidad && plus.identidad.nombre) || null,
    puntaDis: h.puntaDis || null,
    puntaPatron,
    alaSecundario,
    canoaPunta,
    labioMotor,
    duda,
    plus: !!plus,
    mood,
    uniforme,
    carrito,
    bajoCosto: !!(raw && raw.perfilServicio === 'low_cost'),
    material,
    textura,
    ifeTipo,
    enchufe,
    cabeceraTipo,
    cuero,
    cuero2,
    borde,
    borde2: h.borde2 || null,
    espalda,
    espalda2,
    mesa,
    marca,
    piso,
    pasillo,
    costura: h.costura || [cr * .6 + .1, cg * .6 + .1, cb * .6 + .1],
    ala,
    motor,
    aros,
    led,
    techo,
    asi: h.asi || null,
    tela: h.tela || null,
  };
}

const API = { ALIAS, normalizar, resolverSlug, buscar, armar, mezclaHex };
raiz.Libreas = API;
if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
