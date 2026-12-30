/* celular.js — Lógica pura del celular en la silla (Fase 7).

   Mensajes de familia y amigos en español colombiano natural, sin llamadas a IA,
   sin repetir entre vuelos seguidos, con modo avión, cola "Enviando..." sin señal
   en crucero, ráfaga al aterrizar reaccionando a retraso / turbulencia / desvío /
   aterrizaje duro, y galería de fotos del vuelo con ruta, altitud y hora. */
(function (raiz) {
'use strict';

const CONTACTOS = [
  { id: 'mama', nombre: 'Mamá', inicial: 'M', color: '#c44b6c' },
  { id: 'santi', nombre: 'Santi', inicial: 'S', color: '#2b7a78' },
  { id: 'mateo', nombre: 'Mateo', inicial: 'M', color: '#3b6ea5' },
  { id: 'familia', nombre: 'Familia', inicial: 'F', color: '#8a5a30' },
];

// Bancos por momento y evento — cortos, naturales, sin sonar a IA. Cada vuelo elige una variante distinta al vuelo anterior.
const BANCO = {
  embarque: [
    [
      { de: 'mama', txt: '¿Ya te subiste al avión?', respuestas: ['Sí ma, ya sentado', 'Todavía en fila', 'Ya casi cerramos puertas'] },
      { de: 'santi', txt: 'Ey, ¿te tocó ventana o pasillo?', respuestas: ['Ventana obvio', 'Pasillo, tocó', 'En toda el ala'] },
    ],
    [
      { de: 'mama', txt: 'Avisa apenas vayas a despegar, buen viaje', respuestas: ['Dale ma, te escribo al bajar', 'Listo, ya casi salimos', 'Gracias ma'] },
      { de: 'mateo', txt: 'Manda foto del ala si se ve chévere', respuestas: ['Ahorita tomo una', 'Cuando estemos arriba te paso', 'De una'] },
    ],
    [
      { de: 'familia', txt: 'Mamá: ¿ya abordaron?', respuestas: ['Sí, ya en mi silla', 'Apenas cerrando puerta', 'Todo listo por acá'] },
      { de: 'santi', txt: '¿Salió a tiempo ese vuelo o qué?', respuestas: ['Por ahora sí', 'Ahí vamos rodando', 'Un poquito lento pero bien'] },
    ],
    [
      { de: 'mama', txt: 'Que te vaya súper bien, pon modo avión ahorita', respuestas: ['Sí ma, ya lo pongo', 'Listo, te aviso al llegar', 'Un abrazo'] },
      { de: 'mateo', txt: '¿Qué avión te tocó hoy?', respuestas: ['Está bonito, ahorita mando foto', 'Acá cómodo en ventana', 'Ya casi despegamos'] },
    ],
  ],
  aterrizaje_normal: [
    [
      { de: 'mama', txt: '¿Ya bajaste? En la app ya salía que aterrizaste', respuestas: ['Sí ma, todo súper bien', 'Ya en tierra, bajando', 'Apenas llegando a la puerta'] },
      { de: 'santi', txt: '¿Cómo estuvo el vuelo?', respuestas: ['Suavecito, todo bien', 'Chévere, tomé unas fotos', 'Bien parcero, ya acá'] },
    ],
    [
      { de: 'mama', txt: 'Avísame cuando tengas maleta y salgas', respuestas: ['De una ma', 'Ya estamos parqueando', 'Todo en orden'] },
      { de: 'mateo', txt: '¿Llegaron bien a {dest}?', respuestas: ['Sí, aterrizaje limpio', 'Ya en {dest}, todo bien', 'Súper bien'] },
    ],
    [
      { de: 'familia', txt: 'Mamá: gracias a Dios ya llegaste a {dest}', respuestas: ['Sí, ya en tierra', 'Todo tranquilo', 'Les mando foto ahorita'] },
      { de: 'santi', txt: 'Listo pues, ¿cómo está el clima por allá?', respuestas: ['Se ve tranquilo desde acá', 'Apenas vamos a bajar', 'Todo bien por acá'] },
    ],
  ],
  retraso: [
    { de: 'mama', txt: 'Vi que salieron tarde, ¿todo bien?', respuestas: ['Sí ma, solo nos demoramos un rato', 'Ya recuperamos algo en el aire', 'Ya por fin en tierra'] },
    { de: 'santi', txt: 'Uy qué demora ese vuelo jajaja, ¿ya aterrizaste?', respuestas: ['Por fin jajaja', 'Nos tuvieron esperando pero ya llegamos', 'Sí, ya en puerta'] },
    { de: 'mateo', txt: 'Qué eterno estuvo ese retraso, ¿cómo te fue?', respuestas: ['Toco tener paciencia', 'Bien, ya llegamos a {dest}', 'Al menos aterrizamos bien'] },
  ],
  turbulencia: [
    { de: 'mama', txt: '¿Hubo mucho movimiento? Por acá vi nubes feas en el mapa', respuestas: ['Un poquito movido pero normal', 'Sí se sacudió un rato, ya pasó', 'Nada grave ma, todo bien'] },
    { de: 'santi', txt: 'Dizque había clima pesado por esa ruta, ¿se movió mucho?', respuestas: ['Sí se sintió duro un pedazo', 'Un par de sacudidas pero bien', 'Estuvo movidito pero ya en tierra'] },
    { de: 'mateo', txt: '¿Te tocó turbulencia arriba?', respuestas: ['Sí, prendieron cinturones y todo', 'Un poco, pero el avión ni se inmutó', 'Todo tranquilo ya'] },
  ],
  desvio: [
    { de: 'mama', txt: 'Oye, me salió que aterrizaron en otro lado, ¿qué pasó?', respuestas: ['Nos desviaron por clima, todo bien', 'Estamos seguros en tierra ma', 'Ahorita nos dicen qué sigue'] },
    { de: 'santi', txt: '¿Cómo así que terminaron en {dest}?? ¿Todo bien?', respuestas: ['Nos tocó alterno, todo tranquilo', 'Sí parcero, pura precaución', 'Acá esperando noticias'] },
  ],
  aterrizaje_duro: [
    { de: 'santi', txt: 'Jajaja ¿ese toque de pista se sintió duro o qué?', respuestas: ['Uy sí, nos despertó a todos jajaja', 'Pegó fuerte pero frenó bien', 'Aterrizaje con carácter'] },
    { de: 'mateo', txt: '¿Aterrizaron suave o con totazo?', respuestas: ['Con totazo incluido jajaja', 'Se sintió fuertecito pero todo bien', 'Ya estamos enteros en tierra'] },
    { de: 'mama', txt: '¿Aterrizaron bien? Me pareció que bajaron rapidito', respuestas: ['Sí ma, pegó un poquito duro pero todo bien', 'Ya en tierra, tranquila', 'Todo en orden por acá'] },
  ],
};

function hashStr(s) {
  let h = 2166136261 >>> 0;
  const txt = String(s || 'vuelo');
  for (let i = 0; i < txt.length; i++) {
    h ^= txt.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return h;
}

function elegirIndice(n, clave, ultimoIdx) {
  if (n <= 1) return 0;
  let idx = hashStr(clave) % n;
  if (ultimoIdx !== undefined && ultimoIdx !== null && idx === ultimoIdx) {
    idx = (idx + 1) % n;
  }
  return idx;
}

function fmtHora(segundos) {
  const s = ((Math.round(segundos || 0) % 86400) + 86400) % 86400;
  const hh = String(Math.floor(s / 3600)).padStart(2, '0');
  const mm = String(Math.floor((s % 3600) / 60)).padStart(2, '0');
  return hh + ':' + mm;
}

function reemplazar(txt, dest) {
  return String(txt || '').replace(/\{dest\}/g, dest || 'destino');
}

/* Decide si el celular tiene señal: solo en tierra o muy bajo (<1500 ft AGL) y con modo avión apagado. */
function haySenal(estado) {
  if (!estado) return true;
  if (estado.modoAvion) return false;
  if (estado.suelo) return true;
  if (estado.agl != null && estado.agl < 1500) return true;
  return false;
}

/* Crea un estado limpio de celular para un vuelo dado, evitando repetir las variantes del vuelo anterior. */
function crear(opts) {
  const o = opts || {};
  const clave = String(o.claveVuelo || 'demo');
  const prev = o.previo || {};
  const idxEmb = elegirIndice(BANCO.embarque.length, clave + ':e', prev.idxEmb);
  const idxAte = elegirIndice(BANCO.aterrizaje_normal.length, clave + ':a', prev.idxAte);
  const dest = o.destino || 'destino';
  const horaInicial = o.hora != null ? o.hora : 10 * 3600;

  const hilos = {};
  for (const c of CONTACTOS) {
    hilos[c.id] = { contacto: c, mensajes: [], respuestas: [], sinLeer: 0 };
  }

  const st = {
    clave,
    destino: dest,
    ruta: o.ruta || '',
    idxEmb,
    idxAte,
    modoAvion: false,
    recordatorioDado: false,
    fase: 'embarque',
    despego: false,
    aterrizo: false,
    rafagaEntregada: false,
    eventos: {
      retraso: !!o.retraso,
      turbulencia: false,
      desvio: false,
      aterrizajeDuro: false,
    },
    hilos,
    colaEntrante: [],
    fotos: [],
    hora: horaInicial,
    senal: true,
    sonidosPendientes: 0,
    seq: 1,
  };

  // Mensajes iniciales de embarque (antes de despegar)
  const lote = BANCO.embarque[idxEmb];
  for (let i = 0; i < lote.length; i++) {
    const m = lote[i];
    _empujarEntrante(st, m.de, reemplazar(m.txt, dest), m.respuestas, horaInicial - (lote.length - i) * 180);
  }
  return st;
}

function _empujarEntrante(st, contactoId, texto, respuestas, hora) {
  const h = st.hilos[contactoId];
  if (!h) return;
  h.mensajes.push({
    id: st.seq++,
    mio: false,
    texto,
    hora: fmtHora(hora),
    estado: 'recibido',
  });
  h.respuestas = Array.isArray(respuestas) ? respuestas.slice(0, 3) : [];
  h.sinLeer += 1;
  st.sonidosPendientes += 1;
}

/* El usuario toca una respuesta rápida o escribe un texto. Si no hay señal, queda en "Enviando...". */
function enviar(st, contactoId, texto) {
  const h = st.hilos[contactoId];
  const limpio = String(texto || '').trim();
  if (!h || !limpio) return null;
  const msg = {
    id: st.seq++,
    mio: true,
    texto: limpio,
    hora: fmtHora(st.hora),
    estado: st.senal ? 'enviado' : 'enviando',
  };
  h.mensajes.push(msg);
  h.respuestas = [];
  h.sinLeer = 0;
  return msg;
}

function marcarLeido(st, contactoId) {
  const h = st.hilos[contactoId];
  if (h) h.sinLeer = 0;
}

function sinLeerTotal(st) {
  let n = 0;
  for (const id of Object.keys(st.hilos)) n += st.hilos[id].sinLeer;
  return n;
}

function _prepararRafaga(st) {
  if (st.rafagaEntregada) return;
  const dest = st.destino || 'destino';
  const lote = BANCO.aterrizaje_normal[st.idxAte];
  for (const m of lote) {
    st.colaEntrante.push({ de: m.de, txt: reemplazar(m.txt, dest), respuestas: m.respuestas });
  }
  // Reacciones reales a lo que pasó durante el vuelo
  if (st.eventos.retraso) {
    const r = BANCO.retraso[hashStr(st.clave + ':ret') % BANCO.retraso.length];
    st.colaEntrante.push({ de: r.de, txt: reemplazar(r.txt, dest), respuestas: r.respuestas });
  }
  if (st.eventos.turbulencia) {
    const r = BANCO.turbulencia[hashStr(st.clave + ':turb') % BANCO.turbulencia.length];
    st.colaEntrante.push({ de: r.de, txt: reemplazar(r.txt, dest), respuestas: r.respuestas });
  }
  if (st.eventos.desvio) {
    const r = BANCO.desvio[hashStr(st.clave + ':desv') % BANCO.desvio.length];
    st.colaEntrante.push({ de: r.de, txt: reemplazar(r.txt, dest), respuestas: r.respuestas });
  }
  if (st.eventos.aterrizajeDuro) {
    const r = BANCO.aterrizaje_duro[hashStr(st.clave + ':duro') % BANCO.aterrizaje_duro.length];
    st.colaEntrante.push({ de: r.de, txt: reemplazar(r.txt, dest), respuestas: r.respuestas });
  }
  st.rafagaEntregada = true;
}

/* Cuando vuelve la señal, salen los mensajes en "Enviando..." y entra la ráfaga acumulada. */
function _vaciarColas(st) {
  let entregados = 0;
  for (const id of Object.keys(st.hilos)) {
    for (const m of st.hilos[id].mensajes) {
      if (m.mio && m.estado === 'enviando') {
        m.estado = 'enviado';
        m.hora = fmtHora(st.hora);
      }
    }
  }
  while (st.colaEntrante.length) {
    const m = st.colaEntrante.shift();
    _empujarEntrante(st, m.de, m.txt, m.respuestas, st.hora);
    entregados += 1;
  }
  return entregados;
}

function alternarModoAvion(st, valor) {
  st.modoAvion = valor === undefined ? !st.modoAvion : !!valor;
  const tenia = st.senal;
  st.senal = haySenal({ modoAvion: st.modoAvion, suelo: st.fase !== 'aire', agl: st.fase === 'aire' ? 20000 : 0 });
  let rafaga = 0;
  if (!tenia && st.senal) {
    rafaga = _vaciarColas(st);
  }
  return { modoAvion: st.modoAvion, senal: st.senal, rafaga };
}

/* Actualiza el celular con la telemetría viva (o de prueba).
   Devuelve { recordatorioModoAvion: bool, rafaga: number, senalCambio: bool } */
function actualizar(st, datos) {
  const d = datos || {};
  if (d.hora != null) st.hora = d.hora;
  if (d.destino) st.destino = d.destino;
  if (d.ruta) st.ruta = d.ruta;
  if (d.retraso) st.eventos.retraso = true;
  if (d.desvio) st.eventos.desvio = true;
  if ((d.turb != null && d.turb >= 0.55) || d.turbulencia) st.eventos.turbulencia = true;
  if (d.aterrizajeFpm != null && d.aterrizajeFpm <= -380) st.eventos.aterrizajeDuro = true;
  if (d.aterrizajeDuro) st.eventos.aterrizajeDuro = true;

  const suelo = !!d.suelo;
  const gs = Number(d.gs || 0);
  const agl = d.agl != null ? Number(d.agl) : (suelo ? 0 : 30000);

  let recordatorioModoAvion = false;
  // Antes de despegar (rodaje rápido o motores arriba): la tripulación recuerda activar modo avión
  if (!st.despego && suelo && gs > 10 && !st.modoAvion && !st.recordatorioDado) {
    st.recordatorioDado = true;
    recordatorioModoAvion = true;
  }

  if (!suelo && agl > 200) {
    st.despego = true;
    st.fase = 'aire';
  } else if (suelo && st.despego) {
    st.aterrizo = true;
    st.fase = 'aterrizado';
    _prepararRafaga(st);
  } else if (suelo) {
    st.fase = 'embarque';
  }

  const senalAntes = st.senal;
  st.senal = haySenal({ modoAvion: st.modoAvion, suelo, agl });
  let rafaga = 0;
  if (st.senal && (st.colaEntrante.length > 0 || !senalAntes)) {
    rafaga = _vaciarColas(st);
  }
  return { recordatorioModoAvion, rafaga, senalCambio: senalAntes !== st.senal };
}

function agregarFoto(st, foto) {
  const f = foto || {};
  const item = {
    id: st.seq++,
    dataUrl: f.dataUrl || '',
    ruta: f.ruta || st.ruta || 'Vuelo',
    alt: f.alt != null ? Math.round(f.alt) : 0,
    hora: f.hora || fmtHora(st.hora),
    zoom: f.zoom || 1,
    ts: Date.now(),
  };
  st.fotos.unshift(item);
  if (st.fotos.length > 40) st.fotos.length = 40;
  return item;
}

const API = {
  CONTACTOS,
  BANCO,
  haySenal,
  crear,
  enviar,
  marcarLeido,
  sinLeerTotal,
  alternarModoAvion,
  actualizar,
  agregarFoto,
  fmtHora,
};
raiz.Celular = API;
if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
