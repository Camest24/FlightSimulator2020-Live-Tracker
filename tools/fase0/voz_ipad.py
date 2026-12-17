"""Fase 0, prueba 0.7: ¿sirve la voz del navegador en el iPad para los anuncios?

Mini servidor APARTE de la app (otro puerto, solo librería estándar): no importa app.py
ni toca data/. Se abre desde el iPad por la red local y responde:
  - qué voces en español trae Safari del iPad,
  - si hace falta tocar "Activar sonido" antes de hablar (iOS lo exige),
  - si la voz y un sonido <audio> siguen con la pantalla bloqueada,
  - si el volumen de la voz se puede controlar desde la página.

Uso:   python tools/fase0/voz_ipad.py [--puerto 5002]
El informe que manda la página se guarda en tools/fase0/salidas/ (fuera de git).
"""

import argparse
import io
import json
import math
import os
import socket
import struct
import sys
import wave
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDAS = os.path.join(AQUI, "salidas")


# ----------------------------------------------------------------------------
# Sonidos generados acá mismo
# ----------------------------------------------------------------------------
# Se generan en memoria para no traer ningún audio de afuera (los de aerolíneas
# reales, si algún día se usan, son del usuario y van en data/, nunca al repo).

def _wav(muestras, frecuencia=22050):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(frecuencia)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, m)) * 32000))
                               for m in muestras))
    return buf.getvalue()


def campanita_wav():
    """Ding-dong de dos tonos, parecido al de cabina (sin copiar ninguno real)."""
    fs = 22050
    muestras = []
    for f, dur in ((880.0, 0.9), (698.5, 1.3)):
        n = int(fs * dur)
        for i in range(n):
            t = i / fs
            env = math.exp(-3.0 * t)  # campana: ataque seco y caída lenta
            muestras.append(0.5 * env * (math.sin(2 * math.pi * f * t)
                                         + 0.3 * math.sin(2 * math.pi * 2 * f * t)))
    return _wav(muestras, fs)


def silencio_wav(segundos=2):
    # Para la prueba "con audio de fondo": un <audio> en bucle a veces mantiene viva
    # la página en iOS con la pantalla bloqueada. Hay que verlo, no se asume.
    return _wav([0.0] * int(22050 * segundos))


# ----------------------------------------------------------------------------
# Página
# ----------------------------------------------------------------------------

PAGINA = r"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prueba de voz (Fase 0.7)</title>
<style>
  body { font: 17px -apple-system, system-ui, sans-serif; margin: 0; padding: 16px;
         background: #10141a; color: #e8edf3; }
  h1 { font-size: 22px; margin: 0 0 4px; } h2 { font-size: 18px; margin: 22px 0 8px; }
  .nota { color: #9aa7b5; font-size: 15px; }
  button { font: inherit; padding: 12px 16px; margin: 4px 6px 4px 0; border: 0;
           border-radius: 10px; background: #2c3a4b; color: #fff; }
  button.grande { background: #1f7a4d; font-size: 20px; padding: 16px 22px; }
  button:disabled { opacity: .4; }
  .caja { background: #18202a; border-radius: 12px; padding: 12px 14px; margin: 8px 0; }
  table { border-collapse: collapse; width: 100%; font-size: 15px; }
  td, th { padding: 6px 4px; border-bottom: 1px solid #263240; text-align: left; }
  label { display: block; margin: 8px 0; }
  input[type=range] { width: 60%; vertical-align: middle; }
  #log { font: 13px ui-monospace, Menlo, monospace; white-space: pre-wrap; color: #b8c4d0;
         max-height: 220px; overflow: auto; }
  .si { color: #5fd38d; } .no { color: #ff7b7b; }
</style></head><body>
<h1>Prueba de voz para los anuncios</h1>
<div class="nota">Fase 0.7 del plan de cabina. Nada de esto toca la app ni el simulador.</div>

<h2>1. Activar sonido</h2>
<div class="caja">
  <button id="activar" class="grande">🔊 Activar sonido</button>
  <div class="nota">iOS no deja hablar ni sonar hasta que tocas algo. Prueba primero
  "Hablar" SIN tocar este botón (debería no sonar) y después tócalo.</div>
  <button id="sinActivar">Hablar sin activar</button>
  <div>Estado: <b id="estado">sin activar</b></div>
</div>

<h2>2. Voces en español</h2>
<div class="caja">
  <div class="nota">Toca ▶ en cada una y marca las que suenan bien para un anuncio.</div>
  <table><thead><tr><th>Voz</th><th>Idioma</th><th>Local</th><th></th><th>¿Sirve?</th></tr></thead>
  <tbody id="voces"><tr><td colspan="5">Cargando voces…</td></tr></tbody></table>
  <div class="nota" id="totalVoces"></div>
</div>

<h2>3. Volumen, velocidad y tono</h2>
<div class="caja">
  <label>Volumen <input id="vol" type="range" min="0" max="1" step="0.1" value="1"> <span id="volV">1</span></label>
  <label>Velocidad <input id="vel" type="range" min="0.5" max="1.5" step="0.05" value="1"> <span id="velV">1</span></label>
  <label>Tono <input id="ton" type="range" min="0.5" max="1.5" step="0.05" value="1"> <span id="tonV">1</span></label>
  <button id="probarVol">Probar con volumen 0.2 y luego 1</button>
  <div class="nota">¿Se nota la diferencia de volumen? (en iOS a veces se ignora).</div>
</div>

<h2>4. Campanita</h2>
<div class="caja">
  <button id="campWebAudio">Campanita (Web Audio)</button>
  <button id="campAudio">Campanita (&lt;audio&gt;)</button>
  <button id="campYVoz">Campanita + anuncio</button>
</div>

<h2>5. Pantalla bloqueada</h2>
<div class="caja">
  <div class="nota">Toca un botón y bloquea el iPad enseguida. A los 15 s debería sonar.
  Anota si sonó. Repite con "audio de fondo" activado.</div>
  <label><input type="checkbox" id="fondo"> Audio de fondo (silencio en bucle)</label>
  <button id="bloqVoz">Voz en 15 s</button>
  <button id="bloqCamp">Campanita en 15 s</button>
  <button id="bloqAmbos">Campanita + voz en 15 s</button>
  <div>Programado: <b id="cuenta">—</b></div>
</div>

<h2>6. Informe</h2>
<div class="caja">
  <label><input type="checkbox" class="r" data-k="sin_activar_sono"> "Hablar sin activar" SÍ sonó</label>
  <label><input type="checkbox" class="r" data-k="volumen_funciona"> El volumen 0.2 se oyó más bajo</label>
  <label><input type="checkbox" class="r" data-k="campanita_webaudio"> Campanita Web Audio sonó</label>
  <label><input type="checkbox" class="r" data-k="campanita_audio"> Campanita &lt;audio&gt; sonó</label>
  <label><input type="checkbox" class="r" data-k="bloq_voz"> Voz con pantalla bloqueada sonó</label>
  <label><input type="checkbox" class="r" data-k="bloq_campanita"> Campanita con pantalla bloqueada sonó</label>
  <label><input type="checkbox" class="r" data-k="bloq_voz_con_fondo"> Voz bloqueada CON audio de fondo sonó</label>
  <label><input type="checkbox" class="r" data-k="bloq_campanita_con_fondo"> Campanita bloqueada CON audio de fondo sonó</label>
  <label>Comentarios<br><textarea id="coment" rows="3" style="width:100%;font:inherit"></textarea></label>
  <button id="enviar" class="grande">Enviar informe al PC</button> <span id="enviado"></span>
</div>

<h2>Registro</h2>
<div class="caja" id="log"></div>

<script>
  'use strict';
  const ANUNCIO = 'Señoras y señores, les habla el capitán. Estamos iniciando el descenso ' +
    'hacia nuestro destino. Por favor regresen a sus asientos y abróchense el cinturón.';
  const $ = (id) => document.getElementById(id);
  let voces = [];
  let activado = false;
  let ctx = null;
  const sirve = {};
  const eventos = [];

  function log(msg) {
    const linea = new Date().toLocaleTimeString() + '  ' + msg;
    eventos.push(linea);
    $('log').textContent = eventos.slice(-80).join('\n');
    $('log').scrollTop = 1e9;
  }

  function cargarVoces() {
    voces = speechSynthesis.getVoices();
    const es = voces.filter((v) => /^es/i.test(v.lang));
    const tb = $('voces');
    tb.innerHTML = '';
    if (!es.length) {
      tb.innerHTML = '<tr><td colspan="5">Sin voces en español todavía (se cargan tarde en iOS; toca Activar sonido).</td></tr>';
    }
    es.forEach((v) => {
      const tr = document.createElement('tr');
      const id = v.voiceURI;
      tr.innerHTML = '<td>' + v.name + '</td><td>' + v.lang + '</td><td>' + (v.localService ? 'sí' : 'no') +
        '</td><td><button>▶</button></td><td><input type="checkbox"></td>';
      tr.querySelector('button').onclick = () => hablar(ANUNCIO, v);
      const cb = tr.querySelector('input');
      cb.checked = !!sirve[id];
      cb.onchange = () => { sirve[id] = cb.checked; };
      tb.appendChild(tr);
    });
    $('totalVoces').textContent = 'Voces en total: ' + voces.length + ' · en español: ' + es.length;
    log('voces cargadas: ' + voces.length + ' (español: ' + es.length + ')');
  }
  if ('speechSynthesis' in window) {
    speechSynthesis.onvoiceschanged = cargarVoces;
    cargarVoces();
  } else {
    $('voces').innerHTML = '<tr><td colspan="5" class="no">Este navegador no tiene speechSynthesis.</td></tr>';
  }

  function vozElegida() {
    const es = voces.filter((v) => /^es/i.test(v.lang));
    const marcada = es.find((v) => sirve[v.voiceURI]);
    return marcada || es.find((v) => /es-(CO|MX|US|419)/i.test(v.lang)) || es[0] || null;
  }

  function hablar(texto, voz, volumen) {
    if (!('speechSynthesis' in window)) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(texto);
    const v = voz || vozElegida();
    if (v) { u.voice = v; u.lang = v.lang; } else { u.lang = 'es-CO'; }
    u.volume = volumen != null ? volumen : parseFloat($('vol').value);
    u.rate = parseFloat($('vel').value);
    u.pitch = parseFloat($('ton').value);
    u.onstart = () => log('voz empezó (' + (v ? v.name : 'por defecto') + ', vol ' + u.volume + ')');
    u.onend = () => log('voz terminó');
    u.onerror = (e) => log('voz error: ' + e.error);
    speechSynthesis.speak(u);
  }

  function campanitaWebAudio() {
    if (!ctx) { log('Web Audio sin activar'); return; }
    const t0 = ctx.currentTime;
    [[880, 0], [698.5, 0.6]].forEach(([f, d]) => {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.frequency.value = f;
      g.gain.setValueAtTime(0.0001, t0 + d);
      g.gain.exponentialRampToValueAtTime(0.5, t0 + d + 0.01);
      g.gain.exponentialRampToValueAtTime(0.0001, t0 + d + 1.4);
      o.connect(g).connect(ctx.destination);
      o.start(t0 + d); o.stop(t0 + d + 1.5);
    });
    log('campanita Web Audio');
  }

  const audioCamp = new Audio('/campanita.wav');
  const audioFondo = new Audio('/silencio.wav');
  audioFondo.loop = true;

  function campanitaAudio() {
    audioCamp.currentTime = 0;
    audioCamp.play().then(() => log('campanita <audio>')).catch((e) => log('campanita <audio> falló: ' + e.name));
  }

  $('activar').onclick = () => {
    try {
      ctx = ctx || new (window.AudioContext || window.webkitAudioContext)();
      ctx.resume();
    } catch (e) { log('Web Audio no disponible: ' + e); }
    // Desbloquear <audio> y voz dentro del toque, que es lo que pide iOS.
    audioCamp.muted = true;
    audioCamp.play().then(() => { audioCamp.pause(); audioCamp.muted = false; }).catch(() => {});
    hablar('Sonido activado.');
    activado = true;
    $('estado').textContent = 'activado';
    $('estado').className = 'si';
    cargarVoces();
  };
  $('sinActivar').onclick = () => { log('hablar sin activar (activado=' + activado + ')'); hablar(ANUNCIO); };

  ['vol', 'vel', 'ton'].forEach((k) => {
    $(k).oninput = () => { $(k + 'V').textContent = $(k).value; };
  });
  $('probarVol').onclick = () => {
    hablar('Volumen bajo.', null, 0.2);
    setTimeout(() => hablar('Volumen alto.', null, 1), 2500);
  };

  $('campWebAudio').onclick = campanitaWebAudio;
  $('campAudio').onclick = campanitaAudio;
  $('campYVoz').onclick = () => { campanitaAudio(); setTimeout(() => hablar(ANUNCIO), 2200); };

  let timer = null;
  function programar(que) {
    clearTimeout(timer);
    if ($('fondo').checked) {
      audioFondo.play().then(() => log('audio de fondo sonando')).catch((e) => log('audio de fondo falló: ' + e.name));
    } else {
      audioFondo.pause();
    }
    const t0 = Date.now();
    $('cuenta').textContent = que + ' a las ' + new Date(t0 + 15000).toLocaleTimeString();
    log('programado: ' + que + (($('fondo').checked) ? ' (con fondo)' : ''));
    timer = setTimeout(() => {
      log('disparó ' + que + ' tras ' + Math.round((Date.now() - t0) / 1000) + ' s');
      if (que !== 'voz') campanitaAudio();
      if (que !== 'campanita') setTimeout(() => hablar(ANUNCIO), que === 'ambos' ? 2200 : 0);
    }, 15000);
  }
  document.addEventListener('visibilitychange', () => log('página ' + document.visibilityState));
  $('bloqVoz').onclick = () => programar('voz');
  $('bloqCamp').onclick = () => programar('campanita');
  $('bloqAmbos').onclick = () => programar('ambos');

  $('enviar').onclick = () => {
    const r = {};
    document.querySelectorAll('.r').forEach((cb) => { r[cb.dataset.k] = cb.checked; });
    const informe = {
      navegador: navigator.userAgent,
      pantalla: screen.width + 'x' + screen.height,
      voces: voces.map((v) => ({ nombre: v.name, idioma: v.lang, local: v.localService,
        uri: v.voiceURI, sirve: !!sirve[v.voiceURI] })),
      resultados: r,
      comentarios: $('coment').value,
      registro: eventos,
    };
    fetch('/informe', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(informe) })
      .then((res) => res.json())
      .then((j) => { $('enviado').textContent = 'Guardado: ' + j.archivo; $('enviado').className = 'si'; })
      .catch((e) => { $('enviado').textContent = 'No se pudo enviar: ' + e; $('enviado').className = 'no'; });
  };
</script>
</body></html>
"""


# ----------------------------------------------------------------------------
# Servidor
# ----------------------------------------------------------------------------

class Manejador(BaseHTTPRequestHandler):
    sonidos = {}

    def _enviar(self, codigo, tipo, cuerpo):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        ruta = self.path.split("?")[0]
        if ruta in ("/", "/index.html"):
            self._enviar(200, "text/html; charset=utf-8", PAGINA.encode("utf-8"))
        elif ruta == "/campanita.wav":
            self._enviar(200, "audio/wav", self.sonidos["campanita"])
        elif ruta == "/silencio.wav":
            self._enviar(200, "audio/wav", self.sonidos["silencio"])
        else:
            self._enviar(404, "text/plain; charset=utf-8", b"no existe")

    def do_POST(self):
        if self.path != "/informe":
            self._enviar(404, "text/plain; charset=utf-8", b"no existe")
            return
        largo = int(self.headers.get("Content-Length") or 0)
        if largo > 2_000_000:
            self._enviar(413, "text/plain; charset=utf-8", b"muy grande")
            return
        try:
            datos = json.loads(self.rfile.read(largo).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            self._enviar(400, "text/plain; charset=utf-8", b"json invalido")
            return
        os.makedirs(SALIDAS, exist_ok=True)
        nombre = "voz-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".json"
        with open(os.path.join(SALIDAS, nombre), "w", encoding="utf-8") as f:
            json.dump(datos, f, ensure_ascii=False, indent=2)
        print("Informe guardado:", os.path.join(SALIDAS, nombre))
        self._enviar(200, "application/json", json.dumps({"archivo": nombre}).encode())

    def log_message(self, format, *args):  # noqa: A002 (mismo nombre que la clase base)
        sys.stderr.write("  " + (format % args) + "\n")


def ip_local():
    """IP del PC en la red de la casa (la que el iPad tiene que escribir)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        # connect() en UDP no manda nada: solo elige la interfaz de salida.
        s.connect(("192.168.0.1", 9))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--puerto", type=int, default=5002,
                   help="5002 por defecto (la app usa 5001)")
    args = p.parse_args()
    Manejador.sonidos = {"campanita": campanita_wav(), "silencio": silencio_wav()}
    srv = ThreadingHTTPServer(("0.0.0.0", args.puerto), Manejador)
    print("Prueba de voz lista. Desde el iPad abre:  http://%s:%d" % (ip_local(), args.puerto))
    print("(Ctrl+C para cerrar)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
