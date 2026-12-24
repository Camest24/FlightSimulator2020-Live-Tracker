/* sonido.js — El sonido de ir sentado en el avión (vista de pasajero con el vuelo real).

   El ambiente es una cabina de A320 de verdad (audio/, grabaciones de dominio público) y encima va lo que cambia con
   el vuelo, fabricado con ruido filtrado. Si las grabaciones no llegan, alcanza con lo fabricado.
   El simulador no nos da la potencia de los motores: se estima de lo que el avión está haciendo (`niveles`). */
(function (raiz) {
'use strict';
const lim = (x, a, b) => Math.max(a, Math.min(b, x)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };

// Cuánto suena cada cosa, de 0 a 1. `acel`: nudos por segundo. Lógica pura
function niveles(d, acel) {
  const gs = d.gs || 0, vs = d.vs || 0, suelo = !!d.suelo, prendidos = !suelo || gs > 3 || (d.motores == null ? !!(d.luces && d.luces.beacon) : d.motores > 0);      // sin saber de los motores, la baliza roja quiere decir que andan
  let potencia = 0;
  if (prendidos) potencia = suelo ? (gs > 25 && acel > .8 ? 1 : .16 + .1 * suave(0, 15, gs)) : vs > 1200 ? .86 : vs > 300 ? .72 : vs > -300 ? .55 : (d.flaps || 0) > .25 ? .4 : .24;
  const reversa = suelo && gs > 55 && acel < -1 ? suave(55, 90, gs) : 0;
  return { potencia: Math.max(potencia, reversa * .8), viento: suelo ? suave(60, 160, gs) * .35 : lim(.25 + gs / 700 + (d.tren || 0) * .16 + (d.frenos || 0) * .35, 0, 1), ruedas: suelo ? suave(1, 130, gs) : 0, reversa, aire: 1 };
}

// ¿El avión se está cayendo? De 0 (normal) a 1. Un viraje fuerte, una bajada de emergencia o un avión en pausa no
// asustan a nadie: hace falta algo que de verdad se vea mal por la ventana. Lógica pura
function peligro(d) {
  if (!d || d.pausado || d.suelo) return 0;
  const vs = d.vs || 0, agl = d.agl == null ? Infinity : d.agl, cae = vs < -2500 ? agl / -vs * 60 : Infinity;      // segundos para tocar el suelo
  return Math.max(suave(52, 72, Math.abs(d.banqueo || 0)), suave(24, 40, Math.abs(d.cabeceo || 0)), suave(-6500, -9500, vs), suave(22, 11, cae), d.g == null ? 0 : Math.max(suave(2.2, 3, d.g), suave(.1, -.4, d.g)));
}

// Un dato suelto malo no asusta a nadie: el susto sube en un par de segundos y se queda un rato. Se llama cada 0,3 s
function nervios() { let m = 0, hasta = 0; return (d, ahora) => { m += (peligro(d) - m) * .3; if (m > .5) hasta = ahora + 4; return !d || d.pausado ? 0 : ahora < hasta ? Math.max(m, .6) : m; }; }

/* Lo que se oye en la puerta al prender y apagar motores. Devuelve qué pasa ahora: 'arranca' (prende uno y el aire
   acondicionado se calla un rato) y 'ptu', el «perro» de los A320: la bomba que pasa presión de un lado al otro mientras
   solo trabaja un motor. Suena al prender el segundo y al apagar el primero, nunca en otros aviones. Lógica pura */
function puerta() {
  let n = null;
  return d => { const m = d.motores, a = n; if (m == null || d.pausado) return []; n = m; if (a === null || !d.suelo || (d.gs || 0) > 30 || a === m) return [];
    const r = []; if (m > a) r.push('arranca'); if (d.ptu && (m > a ? m === 2 : m === 1)) r.push('ptu'); return r; };
}
// Al pasar por 10.000 pies la cabina de mando avisa con dos campanas a la tripulación: ya se puede trabajar, o hay que alistar
function diezMil() { let a = null; return d => { const h = d.alt_cabina, x = a; if (h == null || d.suelo) { a = null; return false; } a = h > 10150 ? 1 : h < 9850 ? 0 : a; return x !== null && a !== x; }; }
// Las campanas de cada fabricante, en Hz: [aguda, grave]
const CAMPANAS = { airbus: [587, 494], boeing: [659, 523], otro: [622, 466] };

const GRABADOS = ['vuelo', 'murmullo', 'gritos', 'timbre'];
// `carpeta`: de dónde bajar las grabaciones (audio/CREDITOS.txt). Mientras llegan, o sin ellas, suena lo fabricado
function crear(ctx, salida, carpeta) {
  const S = ctx.sampleRate, n = S * 4;
  // El final se funde con el principio: sin eso, un chasquido en cada vuelta
  const coser = (b, seg) => { const m = Math.min(b.length >> 2, S * seg | 0); for (let c = 0; c < b.numberOfChannels; c++) { const x = b.getChannelData(c); for (let i = 0; i < m; i++) { const k = i / m; x[i] = x[i] * Math.sqrt(k) + x[b.length - m + i] * Math.sqrt(1 - k); } } b.fin = (b.length - m) / b.sampleRate; return b; };
  const ruido = pardo => { const b = ctx.createBuffer(1, n, S), x = b.getChannelData(0); let a = 0; for (let i = 0; i < n; i++) { const w = Math.random() * 2 - 1; if (pardo) { a = (a + .02 * w) / 1.02; x[i] = a * 3.5; } else x[i] = w; } return coser(b, .25); };
  const blanco = ruido(false), pardo = ruido(true), total = ctx.createGain(), va = (p, v, s = .6) => p.setTargetAtTime(v, ctx.currentTime, s); total.gain.value = 0; total.connect(salida);
  // Lo que suena en vuelta, sin parar solo. Se anota para poder apagarlo: el audio es de la app y sigue vivo cuando la
  // vista se recarga (otro tramo, otro piso del 747), y el sonido viejo quedaba debajo del nuevo, sumándose
  const andando = []; let muerto = false; const prende = (s, ...a) => { if (muerto) return; s.start(...a); andando.push(s); };
  const capa = (buf, tipo, hz, q) => { const f = ctx.createBufferSource(), fi = ctx.createBiquadFilter(), g = ctx.createGain(); f.buffer = buf; f.loop = true; f.loopEnd = buf.fin; fi.type = tipo; fi.frequency.value = hz; fi.Q.value = q || .7; g.gain.value = 0; f.connect(fi); fi.connect(g); g.connect(total); prende(f, 0, Math.random() * 2); return { f: fi.frequency, g: g.gain }; };
  const motor = capa(pardo, 'lowpass', 160), cuerpo = capa(pardo, 'bandpass', 480, .3), soplo = capa(pardo, 'bandpass', 420, .5), viento = capa(blanco, 'bandpass', 900, .35), aire = capa(blanco, 'bandpass', 2300, .4), ruedas = capa(pardo, 'lowpass', 95), rev = capa(blanco, 'bandpass', 520, .6), bomba = capa(pardo, 'bandpass', 640, 1.2);
  const zumba = (tipo, hz) => { const o = ctx.createOscillator(), g = ctx.createGain(); o.type = tipo; o.frequency.value = hz; g.gain.value = 0; o.connect(g); g.connect(total); prende(o); return { f: o.frequency, g: g.gain }; };
  const t1 = zumba('sine', 180), t2 = zumba('sine', 372), flap = zumba('triangle', 310), flap2 = zumba('triangle', 634), sierra = zumba('sawtooth', 105), helice = zumba('triangle', 98), helice2 = zumba('triangle', 99.3);
  const nota = (hz, cuando, dura, v) => { const o = ctx.createOscillator(), g = ctx.createGain(), t = ctx.currentTime + cuando; o.frequency.value = hz; g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(v, t + .012); g.gain.exponentialRampToValueAtTime(.0004, t + dura); o.connect(g); g.connect(total); o.start(t); o.stop(t + dura + .05); };
  const golpe = v => { const f = ctx.createBufferSource(), fi = ctx.createBiquadFilter(), g = ctx.createGain(), t = ctx.currentTime; f.buffer = pardo; fi.type = 'lowpass'; fi.frequency.value = 130; g.gain.setValueAtTime(v, t); g.gain.exponentialRampToValueAtTime(.001, t + .5); f.connect(fi); fi.connect(g); g.connect(total); f.start(t, Math.random() * 2, .6); };
  const G = {}; if (carpeta) GRABADOS.forEach(q => fetch(carpeta + q + '.mp3').then(r => { if (!r.ok) throw r; return r.arrayBuffer(); }).then(b => new Promise((si, no) => ctx.decodeAudioData(b, si, no)))
    .then(b => { G[q] = q === 'timbre' ? { b } : capa(coser(b, q === 'gritos' ? .6 : 2.5), 'lowpass', 16000); }).catch(() => {}));
  // Una campana de avión: la nota y dos armónicos que se apagan antes
  let casa = 'airbus'; const campana = (hz, c, v = .11) => { nota(hz, c, 1.7, v); nota(hz * 2, c, .7, v * .22); nota(hz * 3.01, c, .3, v * .1); };
  // El «perro» del A320: un gruñido que sube y baja, dos veces por segundo, cada vez más espaciado. Sale del piso, cerca del ala
  const ladrar = v => { const t0 = ctx.currentTime + .4; let t = t0; for (let i = 0; i < 17; i++) { const o = ctx.createOscillator(), o2 = ctx.createOscillator(), am = ctx.createOscillator(), ag = ctx.createGain(), fi = ctx.createBiquadFilter(), g = ctx.createGain(), du = .34 + .03 * Math.random(); o.type = 'sawtooth'; o2.type = 'square';
      for (const [q, k] of [[o, 1], [o2, .503]]) { q.frequency.setValueAtTime(205 * k, t); q.frequency.linearRampToValueAtTime(385 * k, t + du * .42); q.frequency.exponentialRampToValueAtTime(150 * k, t + du); }
      am.frequency.value = 47; ag.gain.value = v * .35; fi.type = 'bandpass'; fi.frequency.setValueAtTime(420, t); fi.frequency.linearRampToValueAtTime(760, t + du * .42); fi.frequency.linearRampToValueAtTime(330, t + du); fi.Q.value = 1.1; g.gain.setValueAtTime(.0004, t); g.gain.linearRampToValueAtTime(v, t + .07); g.gain.setValueAtTime(v, t + du * .55); g.gain.exponentialRampToValueAtTime(.0004, t + du + .05);
      o.connect(fi); o2.connect(fi); am.connect(ag); ag.connect(g.gain); fi.connect(g); g.connect(total); for (const q of [o, o2, am]) { q.start(t); q.stop(t + du + .07); } t += .5 + i * .022 + Math.random() * .03; } };
  const timbre = () => { if (!G.timbre) { nota(587, 0, 1.5, .11); nota(494, .32, 1.8, .11); return; } const f = ctx.createBufferSource(), g = ctx.createGain(); f.buffer = G.timbre.b; g.gain.value = .5; f.connect(g); g.connect(total); f.start(); };
  // Lo que suena una sola vez. Un chasquido es un pedacito de ruido; `lado`, por qué oído entra
  const chasquido = (t, hz, q, v, dura, lado) => { const f = ctx.createBufferSource(), fi = ctx.createBiquadFilter(), g = ctx.createGain(); f.buffer = blanco; fi.type = 'bandpass'; fi.frequency.value = hz; fi.Q.value = q; g.gain.setValueAtTime(v * 3, t); g.gain.exponentialRampToValueAtTime(.0005, t + dura); f.connect(fi); fi.connect(g); if (ctx.createStereoPanner) { const p = ctx.createStereoPanner(); p.pan.value = lado; g.connect(p); p.connect(total); } else g.connect(total); f.start(t, Math.random() * 3, dura + .02); };
  // Un aplauso de cabina: cada quien a su ritmo, empiezan unos pocos y se apaga solo. Se arma entero una vez, en estéreo
  const aplaudir = cuantos => { const s = 6.5, b = ctx.createBuffer(2, S * s | 0, S), L = b.getChannelData(0), D = b.getChannelData(1); for (let p = 0; p < cuantos; p++) { const ini = Math.pow(Math.random(), 1.5) * 1.3, fin = 3.2 + Math.random() * 2.8, paso = .2 + Math.random() * .1, pan = Math.random(), lejos = .25 + Math.random() * .75, tono = .25 + Math.random() * .4;
      for (let t = ini; t < fin; t += paso * (.92 + Math.random() * .16)) { const o = t * S | 0, n_ = S * .022 | 0, v = lejos * (.6 + Math.random() * .4) * Math.min(1, (fin - t) / 1.2) * .16; let y = 0, z = 0; for (let i = 0; i < n_ && o + i < L.length; i++) { const w = Math.random() * 2 - 1; y += (w - y) * tono; z += (y - z) * .12; const q = (y - z) * v * Math.exp(-i / n_ * 5.5); L[o + i] += q * (1 - pan * .7); D[o + i] += q * (.3 + pan * .7); } } }
    const f = ctx.createBufferSource(), g = ctx.createGain(); f.buffer = b; g.gain.value = 4; f.connect(g); g.connect(total); f.start(); };
  const suena = (que, llena = .8) => { const t = ctx.currentTime + .05, r = Math.random;
    const [ag, gr] = CAMPANAS[casa] || CAMPANAS.otro;
    if (que === 'timbre') timbre();
    // Un pasajero que llama: una sola, aguda. La tripulación entre ella: aguda y grave. Los pilotos: dos graves
    if (que === 'llama') campana(ag, 0); if (que === 'tripu') { campana(ag, 0); campana(gr, .42); } if (que === 'mando') { campana(gr, 0, .13); campana(gr, .95, .13); }
    if (que === 'ptu') ladrar(.2);
    if (que === 'foto') { chasquido(t - .04, 2600, 2.5, .13, .03, 0); chasquido(t + .05, 1700, 2, .1, .045, 0); }
    if (que === 'paso') { chasquido(t - .05, 170 + r() * 60, 1.2, .05, .07, r() * .3 - .15); }
    if (que === 'puerta') { golpe(.45); chasquido(t + .02, 900, 2, .12, .08, 0); chasquido(t + 1.45, 500, 1.4, .16, .12, 0); }
    if (que === 'compuerta') { chasquido(t, 1900, 3, .16, .04, .2); chasquido(t + .05, 700, 1.6, .1, .09, .2); setTimeout(() => golpe(.22), 420); }
    if (que === 'toc') for (const c of [0, .22, .44]) setTimeout(() => golpe(.35), c * 1000);
    // El baño: el chorrito de la llave y la descarga, que chupa de golpe y se corta
    const soplar = (h0, h1, v, dura, sube) => { const f = ctx.createBufferSource(), fi = ctx.createBiquadFilter(), g = ctx.createGain(); f.buffer = blanco; f.loop = true; fi.type = 'bandpass'; fi.Q.value = .6; fi.frequency.setValueAtTime(h0, t); fi.frequency.exponentialRampToValueAtTime(h1, t + dura); g.gain.setValueAtTime(.0005, t); g.gain.exponentialRampToValueAtTime(v, t + sube); g.gain.setValueAtTime(v, t + dura - .5); g.gain.exponentialRampToValueAtTime(.0005, t + dura); f.connect(fi); fi.connect(g); g.connect(total); f.start(t, r() * 2); f.stop(t + dura + .1); };
    if (que === 'agua') soplar(3200, 2700, .16, 3, .12);
    if (que === 'descarga') { chasquido(t, 700, 2, .2, .06, 0); soplar(420, 1500, .85, 2.3, .35); setTimeout(() => golpe(.7), 2150); }
    if (que === 'sorbo') soplar(1500, 2600, .05, .62, .08);
    if (que === 'mordisco') for (let i = 0; i < 4; i++) chasquido(t + i * .13 + r() * .03, 650 + r() * 900, 2, .05 - .008 * i, .06, .05);
    if (que === 'vaso') for (let i = 0; i < 9; i++) chasquido(t + i * .11 + r() * .03, 1200 + i * 90 + r() * 300, 5, .03, .1, .2);
    if (que === 'aplauso') aplaudir(Math.round(10 + 34 * llena));
    if (que === 'hebillas') for (let i = 0, n_ = 8 + 34 * llena; i < n_; i++) { const c = t + .15 + Math.pow(r(), 1.7) * 4.5, v = .08 + r() * r() * .3, l = r() * 1.6 - .8; chasquido(c, 2600 + r() * 1400, 3, v, .035, l); chasquido(c + .045 + r() * .03, 1500 + r() * 700, 4, v * .8, .05, l); }
    if (que === 'mensajes') for (let i = 0, n_ = Math.round(4 + 9 * llena); i < n_; i++) { const c = i ? 2 + r() * 38 : .2, v = .05 + r() * r() * .14, h = [880, 988, 1175, 1319, 1568][r() * 5 | 0], q = r(); if (q < .35) { nota(h, c, .5, v); nota(h * 1.335, c + .11, .7, v); } else if (q < .6) nota(h * 1.5, c, .9, v); else if (q < .8) { nota(h, c, .25, v); nota(h * .75, c + .14, .25, v); nota(h * 1.5, c + .28, .6, v); } else for (const k of [0, .3]) for (let j = 0; j < 9; j++) chasquido(t + c + k + j * .018, 190, 6, v * 2.2, .02, r() * 1.4 - .7); }
    if (que === 'mascaras') { golpe(.9); for (let i = 0; i < 26; i++) chasquido(t + r() * .7, 900 + r() * 1600, 2, .08 + r() * .16, .07, r() * 1.6 - .8); for (const k of [.9, 2.3, 3.7]) setTimeout(timbre, k * 1000); } };
  let ant = null, tAnt = 0, acel = 0, mueveFlap = 0, mueveTren = 0, vueltas = 0, callado = 0, movio = false, arr = null; const enPuerta = puerta(), sterile = diezMil();
  // Para dormir (la pantalla del asiento): lluvia, mar o brisa. El mar sube y baja con dos olas que nunca coinciden
  const arrullo = que => { if (!arr) { if (!que) return; arr = { l: capa(blanco, 'bandpass', 2600, .35), g: capa(pardo, 'bandpass', 700, .4), m: capa(blanco, 'lowpass', 620, .3), b: capa(pardo, 'lowpass', 420, .5) }; for (const [hz, v] of [[.093, .05], [.061, .04]]) { const o = ctx.createOscillator(), g = ctx.createGain(); o.frequency.value = hz; g.gain.value = 0; o.connect(g); g.connect(arr.m.g); prende(o); (arr.ola = arr.ola || []).push([g.gain, v]); } }
    va(arr.l.g, que === 'lluvia' ? .1 : 0, 1.5); va(arr.g.g, que === 'lluvia' ? .16 : 0, 1.5); va(arr.m.g, que === 'mar' ? .1 : 0, 1.5); arr.ola.forEach(([g, v]) => va(g, que === 'mar' ? v : 0, 1.5)); va(arr.b.g, que === 'brisa' ? .5 : 0, 1.5); };
  // Baja en un tercio de segundo, sin chasquido. Los finales quedan programados: la página ya se está yendo
  const apagar = () => { muerto = true; const t = ctx.currentTime; total.gain.cancelScheduledValues(t); total.gain.setTargetAtTime(0, t, .07); for (const s of andando.splice(0)) { try { s.stop(t + .35); } catch (e) { /* ya había parado */ } } };
  return { suena, arrullo, apagar,
    // `atras`: 0 adelante del ala, 1 detrás; `calla`: el volumen, menos si alguien habla, 0 en silencio;
    // `gente`: qué tan llena va la cabina, de 0 a 1; `susto`: lo que da `nervios`
    paso(d, ahora, atras, calla, gente = .8, susto = 0, sacude = 0) {
      // El traqueteo: plásticos y compuertas que suenan solos cuando la cabina tiembla de verdad
      if (calla > 0 && !d.pausado && sacude > .22) for (let i = 0; i < 3; i++) if (Math.random() < sacude * .75) chasquido(ctx.currentTime + .02 + Math.random() * .28, 700 + Math.random() * 1700, 2.5, (.012 + .05 * sacude * Math.random()) * calla, .03 + Math.random() * .03, Math.random() * 1.6 - .8);
      if (ant && ahora - tAnt > .25) { const a = ((d.gs || 0) - (ant.gs || 0)) / (ahora - tAnt) / Math.max(1, d.ritmo || 1); acel += (lim(a, -8, 8) - acel) * .4;
        if (ant.cinturones !== d.cinturones) timbre();
        if (!ant.suelo && d.suelo) golpe(lim(.5 + Math.abs(ant.vs || 0) / 700, .5, 1.5));
        // El tren: mientras se mueve, la bomba; al llegar arriba o abajo, el golpe. Está debajo del ala, así que ahí se siente en
        // los pies; adelante se oye el de la nariz, más seco
        const a0 = ant.tren == null ? d.tren : ant.tren, a1 = d.tren, cerca = 1 - Math.abs(atras - .55) * 1.1; if (a1 != null && a0 != null && Math.abs(a1 - a0) > .004) { if (ahora > mueveTren) { golpe(.3 + .35 * cerca); chasquido(ctx.currentTime + .03, 240, 1.4, .12, .16, 0); } mueveTren = ahora + 1.2; if (a1 <= .004 || a1 >= .996) { golpe(.45 + .65 * cerca); setTimeout(() => golpe(.3 + .5 * cerca), 330); if (atras < .35) chasquido(ctx.currentTime + .02, 420, 1.6, .16, .14, 0); } }
        for (const q of enPuerta(d)) { if (q === 'arranca') callado = ahora + 28; else suena(q); } if (sterile(d)) suena('mando'); if (!d.suelo) movio = false; else if (!movio && (ant.gs || 0) <= 2 && (d.gs || 0) > 2) { movio = true; suena('tripu'); }      // puertas armadas
        mueveFlap = Math.abs((ant.flaps || 0) - (d.flaps || 0)) > .004 ? ahora + 2.5 : mueveFlap; ant = d; tAnt = ahora; } else if (!ant) { ant = d; tAnt = ahora; }
      casa = d.casa || 'airbus';
      // Las luces del eje de la pista, cada 15 metros: la rueda de la nariz las pisa y adelante se cuentan una por una
      if (d.suelo && !d.pausado && (d.gs || 0) > 28 && calla > 0) for (let i = 0, n_ = Math.min(4, Math.round(d.gs * .514 * .3 / 15 + Math.random() * .6)); i < n_; i++) chasquido(ctx.currentTime + .02 + i * .3 / n_, 82, 1.1, (.05 + .13 * (1 - atras)) * calla * Math.min(1, d.gs / 90), .055, 0);
      // Los motores no saltan: prender y apagar toma sus segundos
      const k = niveles(d, acel); vueltas += lim(k.potencia - vueltas, -.09, vueltas < .15 && d.suelo ? .006 : .09); const p = d.suelo && (d.gs || 0) < 25 ? vueltas : (vueltas = k.potencia), real = !!G.vuelo, f = real ? .4 : 1, T = d.tam === undefined ? 1 : d.tam; va(total.gain, d.pausado ? 0 : calla * .8, .35);
      // La grabación de la cabina hace casi todo; lo fabricado pone lo que cambia: despegue, reversa, ruedas, tren
      if (G.vuelo) { va(G.vuelo.g, d.suelo ? .3 + .6 * k.viento + .15 * p : .8 + .55 * k.viento, 1.2); va(G.vuelo.f, d.suelo ? 1500 + 9000 * k.viento : 12000, 1.5); }
      if (G.murmullo) va(G.murmullo.g, susto > .4 ? 0 : gente * (d.suelo ? 1.5 : 1), 1.5);
      if (G.gritos) va(G.gritos.g, susto > .7 ? .75 * gente * susto : 0, susto > .5 ? .5 : 1.4);
      // `tam`: 0 avión chico, 1 de un pasillo, 2 de dos pasillos: mientras más grande, más lejos y más grave el motor
      // Sentado adentro no se oye «el motor»: se oye un soplido parejo de aire, y el motor queda de fondo (lo dijo el usuario)
      va(cuerpo.g, (.035 + k.viento * .2 + (d.suelo ? 0 : .05)) * (real ? .15 : 1), 1); va(motor.g, p * (.17 + .16 * atras) * (real ? .55 : 1) * [1.35, 1, .85][T], 1.2); va(motor.f, (90 + p * 110) * [1.1, 1, .85][T], 1.2); va(soplo.g, p * p * (.1 + .12 * atras) * f, 1.2); va(viento.g, k.viento * .06 * f); va(viento.f, 500 + k.viento * 900); va(aire.g, (ahora < callado ? .003 : .02) * k.aire * f, ahora < callado ? .5 : 2); va(ruedas.g, k.ruedas * .5, .3); va(rev.g, k.reversa * .1, .5);
      va(t1.f, (95 + p * 150) * [1.2, 1, .8][T], 1.6); va(t2.f, (210 + p * 330) * [1.2, 1, .8][T], 1.6); va(t1.g, p * .005, 1); va(t2.g, p * (p > .9 ? .003 : .0012) * (1.4 - atras), 1);
      // Turbohélice: seis palas a 1.200 vueltas por minuto (menos en crucero) son un ronroneo grave, y no hay silbido de turbina
      if (d.helice) { va(helice.f, k.potencia > .8 ? 118 : 98, 2); va(helice.g, p * .026, 1.2); va(helice2.f, k.potencia > .8 ? 119.5 : 99.3, 2); va(helice2.g, p * .02, 1.2);      // las dos hélices nunca van iguales: de ahí el vaivén
      va(t1.g, 0, 1); va(t2.g, p * .0008, 1); }
      // En los de motor grande, a toda potencia, adelante se oye un zumbido como de sierra
      va(sierra.g, T && !d.helice && p > .8 && (d.gs || 0) > 40 ? .0065 * (1 - atras) * suave(.8, 1, p) : 0, .8); va(sierra.f, 88 + 22 * p, 1.5);
      { const ala = 1 - Math.abs(atras - .5) * 1.3, mo = ahora < mueveFlap, tr = ahora < mueveTren; va(flap.g, mo ? .004 + .013 * ala : tr ? .006 : 0, .2); va(flap2.g, mo ? .002 + .007 * ala : 0, .2); va(flap.f, tr && !mo ? 236 : d.casa === 'airbus' ? 318 : 262, .15); va(flap2.f, d.casa === 'airbus' ? 641 : 529, .15); va(bomba.g, mo || tr ? .02 + .05 * ala : 0, .25); }
    } };
}
const API = { niveles, peligro, nervios, puerta, diezMil, CAMPANAS, crear };
raiz.Sonido = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
