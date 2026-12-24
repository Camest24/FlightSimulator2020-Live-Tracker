// Avisos de vistas para tomar fotos (2026-12-23): el copiloto dice con unos minutos de tiempo cuándo empieza
// el atardecer o el amanecer, y si vas a pasar al lado de un volcán, un nevado o algo que valga la pena.
// Todo sale de la hora del simulador y de cuentas; no sabe si hay nubes, y por eso no promete nada.
// Las esperas y los minutos valen en tu reloj: a x4 se perdían lugares porque 10 minutos eran 40 de vuelo.
const VIS_CADA_MS = 15000, VIS_ENTRE_MS = 10 * 60000, VIS_LUGARES_MAX = 3, VIS_MIN_SOL = 10;
const VIS_LUGARES = [
  ['el Nevado del Ruiz', 4.892, -75.324], ['el Nevado del Tolima', 4.658, -75.33], ['el Nevado del Huila', 2.93, -76.03],
  ['la Sierra Nevada de Santa Marta', 10.838, -73.687], ['la Sierra Nevada del Cocuy', 6.41, -72.3], ['el volcán Galeras', 1.22, -77.36],
  ['la represa de Guatapé', 6.23, -75.17], ['el Canal de Panamá', 9.12, -79.75], ['el volcán Cotopaxi', -0.684, -78.437],
  ['el Chimborazo', -1.469, -78.817], ['el Huascarán', -9.122, -77.604], ['Machu Picchu', -13.163, -72.545], ['el lago Titicaca', -15.8, -69.4],
  ['el volcán Misti', -16.294, -71.409], ['el Salar de Uyuni', -20.13, -67.49], ['el Aconcagua', -32.653, -70.011],
  ['el volcán Villarrica', -39.42, -71.93], ['el cerro Fitz Roy', -49.271, -73.043], ['el glaciar Perito Moreno', -50.49, -73.05],
  ['las cataratas del Iguazú', -25.695, -54.437], ['Río de Janeiro', -22.93, -43.2], ['el volcán de Fuego', 14.473, -90.88],
  ['el Popocatépetl', 19.022, -98.628], ['el Pico de Orizaba', 19.03, -97.268], ['el Gran Cañón', 36.1, -112.1], ['las cataratas del Niágara', 43.08, -79.07],
  ['el monte Rainier', 46.853, -121.76], ['el Mont Blanc', 45.833, 6.865], ['el Cervino', 45.976, 7.658], ['el Etna', 37.751, 14.993],
  ['el Vesubio', 40.821, 14.426], ['el Teide', 28.272, -16.642], ['el Kilimanjaro', -3.076, 37.353], ['el monte Fuji', 35.361, 138.727], ['el Everest', 27.988, 86.925],
];
let vis = { sol: {}, lugares: {}, n: 0, ultimo: 0 };

// Altura del sol sobre el horizonte y hacia dónde está, en grados. t: segundos zulu; d: día del año
function visSol(t, d, lat, lon) {
  const r = Math.PI / 180, g = 2 * Math.PI / 365 * (d - 1 + (t / 3600 - 12) / 24);
  const dec = .006918 - .399912 * Math.cos(g) + .070257 * Math.sin(g) - .006758 * Math.cos(2 * g) + .000907 * Math.sin(2 * g);
  const eq = 229.18 * (.000075 + .001868 * Math.cos(g) - .032077 * Math.sin(g) - .014615 * Math.cos(2 * g) - .040849 * Math.sin(2 * g));
  const ha = ((t / 60 + eq + 4 * lon) / 4 - 180) * r, la = lat * r;
  const alt = Math.asin(Math.sin(la) * Math.sin(dec) + Math.cos(la) * Math.cos(dec) * Math.cos(ha));
  const az = Math.atan2(-Math.cos(dec) * Math.sin(ha), Math.sin(dec) * Math.cos(la) - Math.cos(dec) * Math.sin(la) * Math.cos(ha));
  return { alt: alt / r, az: (az / r + 360) % 360 };
}
// Dónde vas a estar dentro de `min` minutos si sigues derecho
function visAdelante(s, min) {
  const nm = (s.gs || 0) * min / 60, h = (s.heading || 0) * Math.PI / 180;
  return [s.lat + nm / 60 * Math.cos(h), s.lon + nm / 60 * Math.sin(h) / Math.max(.05, Math.cos(s.lat * Math.PI / 180))];
}
// Arriba el horizonte está más abajo: a 35.000 pies el sol se esconde unos 3 grados más tarde
const visHundido = alt => .0293 * Math.sqrt(Math.max(0, alt || 0) * .3048);

// {k, texto} del sol, o null. Avisa cuando dentro de 10 minutos empieza lo bonito y ahora todavía no. Acelerado
// mira hasta 20 de vuelo: más lejos ya no se sabe por dónde vas a ir
function visAvisoSol(s) {
  if (s.zulu_time == null || !s.zulu_dia) return null;
  const min = VIS_MIN_SOL * Math.min(2, ritmoSim()), h = visHundido(s.alt), p = visAdelante(s, min);
  const ya = visSol(s.zulu_time, s.zulu_dia, s.lat, s.lon), va = visSol(s.zulu_time + min * 60, s.zulu_dia, p[0], p[1]);
  const lado = asiLado(s.heading || 0, va.az);
  if (ya.alt + h > 4 && va.alt + h <= 4) return { k: 'tarde', texto: 'Capi, ' + copEnMinutos(min) + ' empieza el atardecer, ' + lado + '. Si quieres foto, ve alistando la cámara.' };
  if (ya.alt + h < -4 && va.alt + h >= -4) return { k: 'alba', texto: 'Capi, ' + copEnMinutos(min) + ' empieza a amanecer, ' + lado + '. Vale la pena la foto.' };
  return null;
}
// Lo que se va a ver por una ventana en 2 a 8 minutos (nunca menos de uno tuyo): ni debajo del avión ni
// demasiado lejos, y de día
function visAvisoLugar(s) {
  if (!(s.alt > 12000) || (s.zulu_time != null && s.zulu_dia && visSol(s.zulu_time, s.zulu_dia, s.lat, s.lon).alt < 3)) return null;
  for (const [nombre, la, lo] of VIS_LUGARES) {
    if (vis.lugares[nombre] || Math.abs(la - s.lat) > 3) continue;
    const nm = haversineNM(s.lat, s.lon, la, lo), rel = ((bearingTo(s.lat, s.lon, la, lo) - (s.heading || 0) + 540) % 360) - 180;
    const min = nm * Math.cos(rel * Math.PI / 180) / s.gs * 60, aparte = Math.abs(nm * Math.sin(rel * Math.PI / 180));
    if (min < Math.max(2, ritmoSim()) || min > 8 * Math.max(1, ritmoSim() / 4) || aparte < 3 || aparte > 35) continue;
    return { k: nombre, texto: ('Capi, ' + copEnMinutos(min) + ' pasamos al lado de ' + nombre + ', ' + (rel > 0 ? 'por la derecha' : 'por la izquierda') + '.').replace(' de el ', ' del ') };
  }
  return null;
}
function visVigilar() {
  const s = lastState || {};
  if (!copAvisa || !s.connected || s.lat == null) return;
  if (s.on_ground) { vis.lugares = {}; vis.sol = {}; vis.n = 0; return; }        // el próximo vuelo empieza de cero
  // Rápido, bajito o girando no: en la aproximación nadie está para fotos
  if (!(s.gs > 120) || !(s.alt > 8000) || Math.abs(s.vs || 0) > 2500 || Math.abs(s.bank || 0) > 12) return;
  const t = Date.now(), sol = visAvisoSol(s);
  if (sol && !vis.sol[sol.k]) { vis.sol[sol.k] = true; vis.ultimo = t; copAvisar(sol.texto); return; }
  if (vis.n >= VIS_LUGARES_MAX || t - vis.ultimo < VIS_ENTRE_MS / ritmoSim()) return;
  const l = visAvisoLugar(s);
  if (l) { vis.lugares[l.k] = true; vis.n += 1; vis.ultimo = t; copAvisar(l.texto); }
}
setInterval(visVigilar, VIS_CADA_MS);
