const test = require('node:test'), assert = require('node:assert'), fs = require('fs'), os = require('os'), path = require('path');
const { spawn } = require('child_process'), L = require('../tools/limpio.js'), T = os.tmpdir();

test('solo se borra un perfil de prueba suelto en la carpeta temporal', () => {
  assert.ok(L.sePuede(path.join(T, 'mono-aB3xY9')));
  for (const x of [T, path.join(T, 'claude'), path.join(T, 'claude', 'mono-aB3xY9'), path.join(T, 'mono-aB3xY9', '..', '..'), path.join(T, 'scoped_dir1234'), path.join(os.homedir(), 'mono-aB3xY9')]) assert.ok(!L.sePuede(x), x);
});
test('el perfil desaparece aunque maten la prueba de golpe', async () => {
  const c = spawn(process.execPath, ['-e', `const f=require('fs'),p=require(${JSON.stringify(path.resolve(__dirname, '../tools/limpio.js'))}).perfil('zzlimpio-');f.mkdirSync(p+'/Default');f.writeFileSync(p+'/Default/x','1');console.log(p);setInterval(()=>{},1e3)`]);
  const dir = (await new Promise(r => c.stdout.once('data', r))).toString().trim(); assert.ok(fs.existsSync(dir)); c.kill('SIGKILL');
  for (let i = 0; i < 80 && fs.existsSync(dir); i++) await new Promise(r => setTimeout(r, 250));
  assert.ok(!fs.existsSync(dir));
});
test('las pruebas con Chrome piden su perfil al vigilante', () => {
  const dir = path.resolve(__dirname, '../tools');
  for (const f of fs.readdirSync(dir).filter(x => x.endsWith('.js') && x !== 'limpio.js')) { const s = fs.readFileSync(path.join(dir, f), 'utf8'); if (s.includes('--user-data-dir')) assert.ok(s.includes("require('./limpio.js').perfil(") && !s.includes('mkdtempSync'), f); }
});
