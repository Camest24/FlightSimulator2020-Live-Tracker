// Anuncios de cabina (static/js/cabina.js): voz elegida, cola y subtítulo.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { cargarApp } = require('./entorno');

const app = cargarApp();
const js = app.js;

const VOCES = [
  { name: 'Samantha', lang: 'en-US' }, { name: 'Mónica', lang: 'es-ES' },
  { name: 'Paulina', lang: 'es-MX' }, { name: 'Juan', lang: 'es-MX' }, { name: 'Eddy', lang: 'es_US' },
];

test('cabVoz: Paulina para es-MX, Mónica para es-ES, y algo en el idioma si no está la exacta', () => {
  app.ctx.__v = VOCES;
  assert.equal(js('cabVoz(__v, "es-MX").name'), 'Paulina');
  assert.equal(js('cabVoz(__v, "es-ES").name'), 'Mónica');
  assert.equal(js('cabVoz(__v, "es-US").name'), 'Eddy');     // es_US de Safari
  assert.equal(js('cabVoz(__v, "en-GB").name'), 'Samantha'); // sin inglés británico
  assert.equal(js('cabVoz([], "es-MX")'), null);
});

test('cabEncolar: descarta los viejos y no deja amontonar (sim rate 4x)', () => {
  app.ctx.__n = [{ id: 1, t: 100 }, { id: 2, t: 900 }, { id: 3, t: 950 }, { id: 4, t: 990 }];
  assert.equal(js('cabEncolar([], __n, 1000).map(a => a.id).join()'), '3,4');
  assert.equal(js('cabEncolar([], [{id: 9, t: 500}], 1000).length'), 0);
});

test('cabTexto: quién habla y el texto', () => {
  assert.equal(js('cabTexto({quien: "capitan", texto: "Hola"})'), 'Capitán · Hola');
  assert.equal(js('cabTexto({quien: "tripulacion", texto: "Hola"})'), 'Tripulación · Hola');
});

test('aerolínea e idioma a mano: selector y chips', () => {
  const h = js(`cabHtmlManual({ ok: true, aerolinea: 'latam', idioma: 'en',
    opciones: [{ slug: 'avianca', nombre: 'Avianca' }, { slug: 'latam', nombre: 'LATAM' }] })`);
  assert.ok(h.includes('value="latam" selected') && h.includes('Automática'));
  assert.ok(h.includes('class="dsp-chip on" data-idioma="en"'));
  assert.equal(js(`cabHtmlManual(null)`), '');
});
