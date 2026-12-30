/* asientos.js — Perfil real de asiento por aerolínea y avión (Fase 6). Lógica pura.

   En vez de modelar una silla distinta por cada una de las 152 aerolíneas, combina 4 bases geométricas
   (bajo_costo, estandar, largo_recorrido, ejecutiva) con material (cuero vs tela), desgaste en 3 niveles
   (0 nuevo, 1 usado, 2 viejo), pantalla, soporte móvil, USB, apoyacabezas con aletas y variación
   determinista de tarjetas/revistas por silla para que ninguna fila se vea clonada. */
(function (raiz) {
'use strict';

const BASES = ['bajo_costo', 'estandar', 'largo_recorrido', 'ejecutiva'];
const DESGASTE_NOMBRES = ['nuevo', 'usado', 'viejo'];

// Aerolíneas europeas/internacionales que mayoritariamente usan tela en económica incluso sin bloque Plus
const TELA_SLUGS = new Set([
  'aces', 'sam', 'iberia', 'air_france', 'klm', 'lufthansa', 'emirates', 'qatar_airlines', 'qatar',
  'turkish_airlines', 'turkish', 'air_canada', 'air_europa', 'edelweiss_air', 'plus_ultra',
  'british_airways', 'swiss', 'austrian_airlines', 'finnair', 'singapore_airlines', 'cathay_pacific',
  'japan_airlines', 'all_nippon_airways', 'korean_air', 'etihad_airways', 'tap_air_portugal',
  'scandinavian_airlines', 'ita_airways', 'virgin_atlantic', 'qantas', 'air_new_zealand',
]);

// Aerolíneas históricas o de flotas veteranas que por defecto lucen desgaste nivel 2 (viejo)
const HISTORICAS = new Set([
  'aces', 'sam', 'viva_air', 'avior_airlines', 'laser_airlines', 'boliviana_de_aviacion',
  'conviasa', 'lloyd_aereo_boliviano', 'eastern_air_lines', 'northwest_airlines',
]);

// Flotas nuevas o recién renovadas que por defecto lucen desgaste nivel 0 (nuevo)
const FLOTA_NUEVA = new Set([
  'arajet', 'world2fly', 'jetsmart', 'jetsmart_colombia', 'qatar_airlines', 'emirates',
  'air_france', 'singapore_airlines', 'turkish_airlines', 'jetblue', 'azul',
]);

function resolverMaterial(aeroObj, slug) {
  const m = aeroObj && aeroObj.material ? String(aeroObj.material).toLowerCase() : '';
  if (m) return /tela|fabric|textil/.test(m) ? 'tela' : 'cuero';
  const k = String(slug || '').toLowerCase();
  if (TELA_SLUGS.has(k)) return 'tela';
  return 'cuero';
}

function resolverBase(aeroObj, { ancho = false, chico = false, clase = 'y', grande = false } = {}) {
  if (clase === 'j' || clase === 'f') return 'ejecutiva';
  if (ancho || grande) return 'largo_recorrido';
  if (aeroObj && aeroObj.fina === false && !chico) return 'largo_recorrido';
  // Aerolíneas híbridas con soporte móvil o pantalla (p. ej. Avianca A320 Recaro BL3710) usan base estándar, no ULCC rígida
  if (aeroObj && aeroObj.bajoCosto && aeroObj.ifeTipo !== 'soporte_movil' && aeroObj.ifeTipo !== 'pantalla') return 'bajo_costo';
  return 'estandar';
}

function resolverDesgaste(slug, { avion = 'a320', tipo = '', forzado = null } = {}) {
  if (forzado !== null && forzado !== undefined && forzado !== '') {
    const n = parseInt(forzado, 10);
    if (!Number.isNaN(n)) return Math.max(0, Math.min(2, n));
  }
  const k = String(slug || '').toLowerCase();
  const t = String(tipo || '').toUpperCase();
  if (HISTORICAS.has(k)) return 2;
  if (avion === '747' || avion === '747s') return /^B748/.test(t) ? 1 : 2;
  if (avion === '787' || /^A(20|21|19|33[89]|35)/.test(t) || /^B3[789]M/.test(t)) {
    return FLOTA_NUEVA.has(k) ? 0 : (avion === '787' ? 0 : 1);
  }
  if (FLOTA_NUEVA.has(k)) return 0;
  return 1;
}

/* Devuelve el perfil completo de asiento para la combinación aerolínea + avión.
   Todo lo que el motor 3D necesita para armar la geometría y el shader sale de aquí. */
function perfil(aeroObj, { slug = '', avion = 'a320', tipo = '', ancho = false, chico = false, grande = false, desgasteForzado = null } = {}) {
  const a = aeroObj || {};
  const base = resolverBase(a, { ancho, chico, grande, clase: 'y' });
  const material = resolverMaterial(a, slug);
  const desgaste = resolverDesgaste(slug, { avion, tipo, forzado: desgasteForzado });
  const ifeTipo = a.ifeTipo || (base === 'largo_recorrido' ? 'pantalla' : (base === 'bajo_costo' ? 'ninguno' : 'soporte_movil'));
  const pantalla = base === 'largo_recorrido';
  const soporteMovil = base === 'estandar' && !pantalla && ifeTipo === 'soporte_movil' && !chico;
  const enchufe = a.enchufe || (base === 'bajo_costo' || chico ? 'ninguno' : (base === 'largo_recorrido' ? 'ac_usb_a' : 'usb_a'));
  const usb = enchufe !== 'ninguno' && base !== 'bajo_costo';
  const pano = base !== 'bajo_costo' && a.cabeceraTipo !== 'ninguno';
  // Aletas del apoyacabezas: 0 en bajo costo, medianas en estándar, prominentes en largo recorrido
  const aletas = base === 'bajo_costo' ? 0 : (base === 'largo_recorrido' ? 1 : 0.55);
  // Grosor relativo del acolchado: más rígido en bajo costo, más mullido en largo recorrido
  const acolchado = base === 'bajo_costo' ? 0.72 : (base === 'largo_recorrido' ? 1.18 : 1.0);
  // Nivel de trama/brillo para el shader
  const esTela = material === 'tela';
  const trama = a.textura || (esTela ? 'trama_moderna' : 'liso');

  return {
    base,
    material,
    esTela,
    trama,
    desgaste,
    desgasteNombre: DESGASTE_NOMBRES[desgaste],
    pantalla,
    soporteMovil,
    usb,
    enchufe,
    pano,
    aletas,
    acolchado,
    specularHex: esTela ? 0x0b0c0e : (desgaste === 2 ? 0x38383d : 0x2c2d32),
    shininess: esTela ? 11 : (desgaste === 2 ? 32 : 25),
  };
}

/* Pequeña variación determinista por silla para tarjetas de seguridad (cual=0) y revistas (cual=1).
   Devuelve desplazamientos en metros (dx, dy) y giro en radianes (rz) dentro del plano del respaldo. */
function variarPapel(claveSilla, cual) {
  const h1 = Math.sin((claveSilla + 1) * 12.9898 + (cual + 1) * 78.233) * 43758.5453;
  const h2 = Math.sin((claveSilla + 1) * 39.3468 + (cual + 1) * 11.135) * 24634.6345;
  const h3 = Math.sin((claveSilla + 1) * 73.1561 + (cual + 1) * 52.719) * 18371.9123;
  const f1 = h1 - Math.floor(h1) - 0.5;
  const f2 = h2 - Math.floor(h2) - 0.5;
  const f3 = h3 - Math.floor(h3) - 0.5;
  return {
    dx: +(f1 * 0.024).toFixed(4),       // ±1.2 cm lateral
    dy: +(f2 * 0.018).toFixed(4),       // ±0.9 cm altura en el bolsillo
    rz: +(f3 * 0.14).toFixed(4),        // ±4 grados de inclinación natural
  };
}

const API = { BASES, DESGASTE_NOMBRES, resolverMaterial, resolverBase, resolverDesgaste, perfil, variarPapel };
raiz.Asientos = API;
if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
