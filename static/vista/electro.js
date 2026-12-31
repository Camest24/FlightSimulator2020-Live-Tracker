/* electro.js — Ventanas electrocrómicas del Boeing 787 (Fase 4 / IDEA 5). Lógica pura.

   Cinco niveles reales (0 clara a 4 azul profundo donde aún se distingue el sol), transición gradual
   asimétrica (en modo tiempo real tarda ~60 s en oscurecer y ~120 s en aclarar; en modo rápido ~8 s),
   estado individual por ventana, cambios ocasionales de los vecinos y control maestro de la tripulación
   en vuelos largos (oscurece para descansar y aclara antes de aterrizar). */
(function (raiz) {
'use strict';

const NIVELES = [0, 0.28, 0.56, 0.81, 0.965];
const NOMBRES = ['Ventana 1/5 · Clara', 'Ventana 2/5 · Suave', 'Ventana 3/5 · Media', 'Ventana 4/5 · Oscura', 'Ventana 5/5 · Máxima'];
// Segundos para recorrer el rango completo (0..1): en el 787 real aclarar tarda más que oscurecer
const VELOCIDADES = {
  rapido: { oscurecer: 8, aclarar: 8 },
  real: { oscurecer: 60, aclarar: 120 },
};

const lim = (v, a, b) => Math.max(a, Math.min(b, v));

function crear({ nVentanas = 24, idxMia = 0, semilla = 7, vel = 'rapido', inicial = 0, guardadas = null, ocupado = null } = {}) {
  const n = Math.max(1, nVentanas | 0);
  const meta = new Uint8Array(n);
  const val = new Float32Array(n);
  let sem = (semilla >>> 0) || 7;
  const azar = () => (sem = (sem * 16807) % 2147483647) / 2147483647;

  // Cada ventana arranca con un nivel creíble (la tuya en `inicial`, vecinos variados sin tapar toda la cabina)
  const ini = lim(inicial | 0, 0, 4);
  for (let i = 0; i < n; i++) {
    let nv = ini;
    if (guardadas && guardadas[i] != null) {
      nv = lim(guardadas[i] | 0, 0, 4);
    } else if (i !== idxMia) {
      const r = azar();
      nv = r < .52 ? 0 : r < .74 ? 1 : r < .88 ? 2 : r < .96 ? 3 : 4;
    }
    meta[i] = nv;
    val[i] = NIVELES[nv];
  }

  let velocidad = vel === 'real' ? 'real' : 'rapido';
  let bloqueo = false;
  let modoTripu = 'libre';      // 'libre' | 'dormir' | 'aterrizar'
  let tVecino = 28 + azar() * 32;
  let tCrucero = 0;
  let cambio = true;

  function ponerVelocidad(v) {
    velocidad = v === 'real' ? 'real' : 'rapido';
  }

  function tocar(idx, delta) {
    const i = lim(idx | 0, 0, n - 1);
    if (bloqueo) return { ok: false, bloqueada: true, nivel: meta[i] };
    const ant = meta[i];
    const sig = lim(ant + (delta || 0), 0, 4);
    meta[i] = sig;
    if (sig !== ant) cambio = true;
    return { ok: sig !== ant, bloqueada: false, nivel: sig };
  }

  function ciclar(idx) {
    const i = lim(idx | 0, 0, n - 1);
    if (bloqueo) return { ok: false, bloqueada: true, nivel: meta[i] };
    meta[i] = (meta[i] + 1) % 5;
    cambio = true;
    return { ok: true, bloqueada: false, nivel: meta[i] };
  }

  function fijar(idx, nivel, instantaneo) {
    const i = lim(idx | 0, 0, n - 1);
    const nv = lim(nivel | 0, 0, 4);
    meta[i] = nv;
    if (instantaneo) val[i] = NIVELES[nv];
    cambio = true;
  }

  function aplicarTripu(modo, instantaneo) {
    if (modo === modoTripu) return null;
    modoTripu = modo;
    if (modo === 'dormir') {
      bloqueo = true;
      for (let i = 0; i < n; i++) {
        meta[i] = 4;
        if (instantaneo) val[i] = NIVELES[4];
      }
      cambio = true;
      return 'La tripulación oscureció las ventanas del 787 para descansar.';
    }
    if (modo === 'aterrizar') {
      bloqueo = false;
      for (let i = 0; i < n; i++) {
        meta[i] = 0;
        if (instantaneo) val[i] = NIVELES[0];
      }
      cambio = true;
      return 'La tripulación aclaró las ventanas para el aterrizaje.';
    }
    bloqueo = false;
    return null;
  }

  function paso(dt, ctx = {}) {
    let aviso = null;
    const ritmo = Math.max(1, ctx.ritmo || 1);
    const dtSim = dt * ritmo;

    // Control maestro de la tripulación en vuelos largos (o forzado en pruebas con ctx.forzarTripu)
    if (ctx.forzarTripu) {
      aviso = aplicarTripu(ctx.forzarTripu, !!ctx.instantaneo);
    } else if (ctx.largo) {
      const enAire = !ctx.suelo && (ctx.agl == null || ctx.agl > 18000);
      const bajando = !ctx.suelo && ((ctx.agl != null && ctx.agl < 15000 && (ctx.vs || 0) < -250) || (ctx.min != null && ctx.min < 35));
      if (enAire && !bajando) {
        tCrucero += dtSim;
        if (modoTripu === 'libre' && (ctx.postComida || tCrucero > 1800)) {
          aviso = aplicarTripu('dormir', !!ctx.instantaneo);
        }
      } else if (bajando && modoTripu === 'dormir') {
        aviso = aplicarTripu('aterrizar', !!ctx.instantaneo);
      } else if (ctx.suelo && modoTripu !== 'libre') {
        modoTripu = 'libre';
        bloqueo = false;
      }
    }

    // Otros pasajeros ajustan su ventana de vez en cuando (nunca la tuya ni cuando está bloqueada)
    if (!bloqueo && !ctx.pausado && n > 1) {
      tVecino -= dtSim;
      if (tVecino <= 0) {
        tVecino = 45 + azar() * 75;
        const cand = (azar() * n) | 0;
        if (cand !== idxMia && (!ocupado || ocupado(cand))) {
          const pref = ctx.noche > .5 ? 0 : (ctx.solFuerte ? 3 : 1);
          const dir = meta[cand] < pref ? 1 : meta[cand] > pref ? -1 : (azar() < .5 ? 1 : -1);
          meta[cand] = lim(meta[cand] + dir, 0, 4);
          cambio = true;
        }
      }
    }

    // Transición gradual por ventana (respetando modo rápido o tiempo real asimétrico)
    const v = VELOCIDADES[velocidad];
    let movio = false;
    for (let i = 0; i < n; i++) {
      const obj = NIVELES[meta[i]];
      const dif = obj - val[i];
      if (Math.abs(dif) < 1e-4) {
        if (val[i] !== obj) { val[i] = obj; movio = true; }
        continue;
      }
      if (ctx.instantaneo) {
        val[i] = obj;
        movio = true;
      } else {
        const pasoMax = dt / (dif > 0 ? v.oscurecer : v.aclarar);
        val[i] = Math.abs(dif) <= pasoMax ? obj : val[i] + Math.sign(dif) * pasoMax;
        movio = true;
      }
    }
    if (movio) cambio = true;
    return { aviso, movio };
  }

  // Oscuridad media de la cabina (0 clara .. 1 todas cerradas), pesando más la zona alrededor de tu silla
  function oscuridadCabina(mia = idxMia) {
    let suma = 0, peso = 0;
    for (let i = 0; i < n; i++) {
      const d = Math.abs(i - mia);
      const w = d === 0 ? 4 : d <= 2 ? 2 : 1;
      suma += val[i] * w;
      peso += w;
    }
    return peso ? suma / peso : 0;
  }

  function serializar(mia = idxMia) {
    const mapa = {};
    for (let i = 0; i < n; i++) if (meta[i] > 0) mapa[i] = meta[i];
    return { mio: meta[lim(mia | 0, 0, n - 1)], vel: velocidad, mapa };
  }

  return {
    get n() { return n; },
    get velocidad() { return velocidad; },
    get bloqueo() { return bloqueo; },
    get modoTripu() { return modoTripu; },
    get cambio() { return cambio; },
    limpiarCambio() { cambio = false; },
    // Cambiaste de pasajero: la ventana que nadie más toca es la nueva
    mudar(i) { idxMia = lim(i | 0, 0, n - 1); },
    meta,
    val,
    nivelDe(i) { return meta[lim(i | 0, 0, n - 1)]; },
    valorDe(i) { return val[lim(i | 0, 0, n - 1)]; },
    nombreDe(i) {
      const nv = meta[lim(i | 0, 0, n - 1)];
      return (bloqueo ? '🔒 ' : '') + NOMBRES[nv];
    },
    ponerVelocidad,
    tocar,
    ciclar,
    fijar,
    aplicarTripu,
    paso,
    oscuridadCabina,
    serializar,
  };
}

const API = { NIVELES, NOMBRES, VELOCIDADES, crear };
raiz.Electro = API;
if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
