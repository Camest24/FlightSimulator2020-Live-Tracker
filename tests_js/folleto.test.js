// La hojita del asiento (static/vista/folleto.js)
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const F = require('../static/vista/folleto.js');
const SAI = { icao: 'SKSP', nombre: 'Gustavo Rojas Pinilla', ciudad: 'San Andrés', pais: 'CO', elev_m: 6 }, V = { tipo: 'A20N', modelo: 'Airbus A320neo', sillas: 174, km: 960 };

test('todos los idiomas tienen todos los textos', () => {
  for (const [k, t] of Object.entries(F.T)) { assert.equal(t.length, 26, k); assert.ok(t.every(x => x.trim()), k); }
});
const junto = (f, v = V) => JSON.stringify(F.paginas(f, v));
test('Avianca habla en español, con lo suyo y su destino', () => {
  const h = junto({ idioma: 'es', slug: 'avianca', aerolinea: 'Avianca', matricula: 'N567AV', destino: SAI });
  for (const q of [/Siete tonos de azul/, /San Andrés/, /960 km/, /SCADTA/, /1919/, /N567AV/]) assert.match(h, q);
});
test('un avión chino habla en chino y uno árabe se lee al revés', () => {
  const h = junto({ idioma: 'zh', matricula: 'B-1234', destino: SAI }); assert.match(h, /系好安全带/); assert.ok(!/cintur|Siete tonos/.test(h));
  assert.equal(F.paginas({ idioma: 'ar', slug: 'emirates', aerolinea: 'Emirates' }, V).derecha, true);
});
test('lo que no se sabe no aparece', () => {
  const h = F.paginas({ idioma: 'xx' }, { tipo: 'ZZZZ', modelo: 'Raro' });
  assert.equal(h.idioma, 'en'); assert.deepEqual(h.paginas.map(p => p.que), ['seguridad', 'avion']); assert.deepEqual(h.paginas[1].filas, [['Model', 'Raro']]);
});
test('cada aerolínea de pasajeros conocida tiene su toque, en su idioma', () => {
  const todas = JSON.parse(fs.readFileSync(path.join(__dirname, '../server/datos/aerolineas.json'), 'utf8')), l = todas.aerolineas || todas;
  for (const [k, a] of Object.entries(l)) if (a && a.estilo && a.estilo !== 'carga') assert.ok(F.CASA[k], k);
});
test('cada familia de avión tiene sus salidas', () => {
  const n = t => F.salidas(t).length; assert.deepEqual([n('A20N'), n('B738'), n('AT76'), n('B789'), n('B744'), n('A319')], [4, 4, 2, 4, 5, 3]);
});

// Los papeles pintados (hoja.js), con un lienzo de mentira que anota lo que se escribe
const H = require('../static/vista/hoja.js');
const lienzo = () => { const dicho = []; return { dicho, x: new Proxy({}, { get: (o, k) => k in o ? o[k] : k === 'measureText' ? t => ({ width: String(t).length * 12 }) : k === 'fillText' ? t => dicho.push(String(t)) : /Gradient/.test(k) ? () => ({ addColorStop() {} }) : k === 'drawImage' ? () => dicho.push('IMAGEN') : () => {}, set: (o, k, v) => { o[k] = v; return true; } }) }; };
const pinta = f => { const l = lienzo(); f(l.x); return l.dicho.join(' '); };
test('son dos papeles con dos caras, y la portada lleva la foto con su autor', () => {
  const f = { idioma: 'es', slug: 'latam', aerolinea: 'LATAM', destino: SAI }, v = { marca: '#1b0088', aerolinea: 'LATAM', modelo: 'A320', tipo: 'A20N', silla: [.8, -.9], fotos: [{ im: { width: 1200, height: 800 }, autor: 'Ana', licencia: 'CC BY 4.0' }] }, c = H.caras(F.paginas(f, V), v);
  assert.match(pinta(c.seguridad[0]), /Abróchate/); assert.match(pinta(c.seguridad[1]), /salida más cercana/); const p = pinta(c.revista[0]); assert.match(p, /IMAGEN/); assert.match(p, /San Andrés/); assert.match(p, /Ana · CC BY 4.0/); assert.match(pinta(c.revista[1]), /LATAM/);
  assert.ok(!/IMAGEN/.test(pinta(H.caras(F.paginas(f, V), { ...v, fotos: [] }).revista[0]))); assert.equal(H.caras(F.paginas({ idioma: 'es' }, V), v).revista, null);
});
test('la letra se lee sobre cualquier color de aerolínea', () => { assert.equal(H.sobre('#ffd200'), '#17202b'); assert.equal(H.sobre('#0a3a86'), '#ffffff'); });
