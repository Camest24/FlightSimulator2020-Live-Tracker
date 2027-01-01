// Al tocar tierra la cámara de la ventana quedaba enterrada y se veía el cielo por debajo del terreno (2026-12-31). El suavizador se
// adelanta a la última lectura: la altura sobre el suelo pasa por debajo de cero y eso se leía como «no hay dato».
const test = require('node:test'), assert = require('node:assert/strict'), fs = require('fs'), path = require('path');
const s = fs.readFileSync(path.join(__dirname, '../static/vista/index.html'), 'utf8');
const i = s.indexOf('function suavizador(n) {'), cuerpo = s.slice(i, s.indexOf('\n}', i) + 2);
const suavizador = new Function('const ATRASO = .75;' + cuerpo + ';return suavizador')();
const linea = /agl = (TU\.d\.agl == null \? -1 : Math\.max\(0, agl\));/.exec(s);

test('el suavizador sí se pasa de largo al tocar tierra, y por eso se acota antes de usar la altura', () => {
  const q = suavizador(1); let peor = 1; for (let k = 0; k < 8; k++) q.llega(k * .3, [.03 - k * .004]);          // baja a 800 pies por minuto, va a 2 metros y la lectura que sigue se demora
  for (let t = 0; t < 6; t += 1 / 60) { const v = q.en(t, 1 / 60); if (v) peor = Math.min(peor, v[0]); }
  assert.ok(peor < 0, 'si ya no se pasa, esta prueba sobra: ' + peor); assert.ok(linea, 'falta acotar la altura sobre el suelo en leerVivo');
  const acota = new Function('TU', 'agl', 'return ' + linea[1]); assert.equal(acota({ d: { agl: 3 } }, peor), 0); assert.equal(acota({ d: { agl: 3 } }, .2), .2); assert.equal(acota({ d: {} }, .2), -1);
  const f = s.indexOf('function leerVivo('); assert.ok(s.indexOf(linea[0]) > f && s.indexOf(linea[0]) < s.indexOf('if (agl >= 0) {', f), 'tiene que ir antes de mirar el piso');
});
