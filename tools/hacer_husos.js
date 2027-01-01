/* Escribe server/datos/husos.json: la hora de cada zona del mundo con sus cambios de verano e invierno, y los nombres de los
   países. Sale de la base oficial de husos (IANA) que trae Node; así la app no necesita instalar nada ni internet.
   Solo hay que correrlo si un país cambia su hora:   node tools/hacer_husos.js   (con un Node reciente)
   Qué aeropuerto cae en qué zona lo decide server/husos.py. */
const fs = require('fs'), path = require('path');
const DESDE = Date.UTC(2015, 0, 1), HASTA = Date.UTC(2041, 0, 1), HORA = 3600e3;
const A = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', es = new Intl.DisplayNames(['es'], { type: 'region', fallback: 'none' }), en = new Intl.DisplayNames(['en'], { type: 'region', fallback: 'none' });
function reloj(zona) {
  const f = new Intl.DateTimeFormat('en-US', { timeZone: zona, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric' });
  return t => { const p = {}; for (const x of f.formatToParts(t)) p[x.type] = +x.value; return (Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - t) / 1000; };
}
function cambios(zona) {
  const de = reloj(zona); let antes = de(DESDE); const l = [[DESDE / 1000, antes]];
  for (let t = DESDE + 24 * HORA * 5; t <= HASTA; t += 24 * HORA * 5) { const h = de(t); if (h === antes) continue;
    let a = t - 24 * HORA * 5, b = t; while (b - a > 60e3) { const m = Math.round((a + b) / 2 / 60e3) * 60e3; if (de(m) === antes) a = m; else b = m; }
    l.push([b / 1000, h]); antes = h; }
  return l;
}
const pais = {}, zonas = {}, nombres = {};
for (const a of A) for (const b of A) { const c = a + b, n = es.of(c); let z = []; try { const l = new Intl.Locale('und-' + c); z = (l.getTimeZones ? l.getTimeZones() : l.timeZones) || []; } catch (e) { /* no es un país */ }
  if (!n || !z.length) continue; nombres[c] = [n, en.of(c)]; pais[c] = z; for (const q of z) zonas[q] = zonas[q] || cambios(q); }
const fila = o => '{\n' + Object.keys(o).sort().map(k => JSON.stringify(k) + ':' + JSON.stringify(o[k])).join(',\n') + '\n}';
fs.writeFileSync(path.join(__dirname, '../server/datos/husos.json'), '{"version":' + JSON.stringify(process.versions.tz) + ',\n"paises":' + fila(pais) + ',\n"nombres":' + fila(nombres) + ',\n"zonas":' + fila(zonas) + '}\n');
console.log(Object.keys(pais).length + ' países, ' + Object.keys(zonas).length + ' zonas, base ' + process.versions.tz);
