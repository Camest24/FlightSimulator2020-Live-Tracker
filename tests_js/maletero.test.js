// Los maleteros de la vista de pasajero, y los avisos y la barra de la página principal
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs'), lee = f => fs.readFileSync(__dirname + '/../' + f, 'utf8');
const M = require('../static/vista/maletero.js');

test('cada quien abre el maletero que le queda encima', () => {
  assert.deepEqual(M.cual(0, 1, false), { centro: false, l: 1 }); assert.deepEqual(M.cual(0, -1, false), { centro: false, l: -1 });
  assert.deepEqual(M.cual(-1.4, 1, true), { centro: true, l: -1 }); assert.deepEqual(M.cual(-1.4, -1, true), { centro: false, l: -1 }); assert.deepEqual(M.cual(1.4, -1, true), { centro: true, l: 1 });
});
test('la vista carga todo lo que usa, y cada archivo existe', () => {
  const l = [...lee('static/vista/index.html').matchAll(/<script src="([\w-]+\.js)"/g)].map(m => m[1]); for (const f of l) assert.ok(fs.existsSync(__dirname + '/../static/vista/' + f), f);
  const i = f => l.indexOf(f); for (const f of ['avioncito.js', 'globo.js', 'ajedrez.js', 'ratos.js', 'hoja.js']) assert.ok(i(f) >= 0 && i(f) < i('ife.js'), f); assert.ok(i('maletero.js') > i('proa.js'));
});
test('el subtítulo y los comentarios van en una sola columna, uno debajo del otro', () => {
  const h = lee('templates/index.html'), a = h.indexOf('id="aero-globos"'), b = h.indexOf('id="aero-aviso"'), c = h.indexOf('id="aero-reacciones"'); assert.ok(a > 0 && a < b && b < c); assert.match(lee('static/css/main.css'), /#aero-globos\s*\{[^}]*flex-direction:\s*column/);
});
test('la barra guarda su sitio como parte del ancho: en otra pantalla sigue centrada', () => { assert.match(lee('static/js/tools-ui.js'), /\bfx\b/); });
