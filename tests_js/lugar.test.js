// lugar.js: a qué suena el sitio donde estás parado viendo pasar el avión
const { test } = require('node:test'), assert = require('node:assert'), fs = require('fs'), path = require('path');
const L = require('../static/vista/lugar.js');
const mayor = c => Object.entries(c).sort((a, b) => b[1] - a[1])[0][0];

test('ciudad, pueblo y campo, con la luz medida en sitios de verdad', () => {
  for (const [uno, cuatro, es] of [[1, 1, 'ciudad'], [1, .87, 'ciudad'], [.66, .2, 'pueblo'], [.87, .56, 'pueblo'], [.51, .05, 'pueblo'], [0, .01, 'campo'], [0, 0, 'campo']]) {
    const c = L.clase(uno, cuatro); assert.equal(mayor(c), es, uno + ' y ' + cuatro); assert.ok(Math.abs(c.ciudad + c.pueblo + c.campo - 1) < 1e-9); }
});

test('de día no suena lo de noche ni al revés, y cada grabación existe', () => {
  const c = L.clase(.66, .2), d = L.mezcla(c, 0), n = L.mezcla(c, 1);
  assert.ok(d.pueblo > 0 && d['pueblo-noche'] === 0 && n.pueblo === 0 && n['pueblo-noche'] > 0);
  for (const k of Object.keys(L.VOZ)) assert.ok(fs.existsSync(path.join(__dirname, '../static/vista/audio', k + '.mp3')), k);
});

test('sin mapa de luces no se inventa dónde estás; con él promedia solo lo cercano', async () => {
  assert.equal(await L.medir(6.1, -75.4, async () => null), null);
  const m = await L.medir(6.1, -75.4, async () => new Uint8ClampedArray(256 * 256 * 4).fill(255)); assert.ok(m[0] > .99 && m[1] > .99);
  const mar = await L.medir(0.01, 179.999, async u => { assert.match(u, /\/8\/(\d|\d\d|1\d\d|2[0-4]\d|25[0-5])\/\d+\.png$/); return new Uint8ClampedArray(256 * 256 * 4); }); assert.deepEqual(mar, [0, 0]);
});
