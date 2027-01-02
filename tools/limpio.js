/* Borra el perfil de Chrome de una prueba cuando la prueba termina, también si falla o la matan de golpe.
   Nació el 2027-01-02: las pruebas habían dejado unas 1.500 carpetas y 105 GB en %TEMP%. Borrar dentro de la misma prueba no alcanza:
   en Windows un proceso matado no llega a limpiar, y Chrome suelta los archivos un rato después de cerrarse. Por eso lo hace un
   vigilante aparte: espera a que muera la prueba, cierra el Chrome de ESE perfil (nunca el del usuario) y borra con reintentos.

   const perfil = require('./limpio.js').perfil('mono-'); */
const fs = require('fs'), os = require('os'), path = require('path'), { spawn, execFileSync } = require('child_process');
const d = ms => new Promise(r => setTimeout(r, ms));

function perfil(prefijo) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), prefijo));
  spawn(process.execPath, [__filename, '--vigila', String(process.pid), dir], { detached: true, stdio: 'ignore', windowsHide: true }).unref();
  return dir;
}

// Solo una carpeta suelta de %TEMP% con nombre de perfil de prueba: lo demás no se toca aunque lo pidan
const sePuede = dir => path.dirname(path.resolve(dir)).toLowerCase() === path.resolve(os.tmpdir()).toLowerCase() && /^[a-z]+-[A-Za-z0-9]{6}$/.test(path.basename(dir));

function vivo(pid) { try { process.kill(pid, 0); return true; } catch (e) { return false; } }

function chromeDe(nombre) {
  try { return execFileSync('powershell', ['-NoProfile', '-c', `Get-CimInstance Win32_Process -Filter "Name='chrome.exe'" | ? { $_.CommandLine -clike '*${nombre}*' } | % { $_.ProcessId }`], { windowsHide: true }).toString().split(/\s+/).filter(Boolean).map(Number); } catch (e) { return []; }
}

async function vigila(pid, dir) {
  if (!sePuede(dir)) return false;
  while (vivo(pid)) await d(500);
  for (let i = 0; i < 8 && fs.existsSync(dir); i++) {
    for (const p of chromeDe(path.basename(dir))) try { process.kill(p); } catch (e) { /* ya salió */ }
    await d(400); try { fs.rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }); } catch (e) { /* Chrome aún lo suelta: otra vuelta */ }
  }
  return !fs.existsSync(dir);
}

module.exports = { perfil, sePuede, vigila };
if (require.main === module && process.argv[2] === '--vigila') vigila(+process.argv[3], process.argv[4]).then(bien => process.exit(bien ? 0 : 1));
