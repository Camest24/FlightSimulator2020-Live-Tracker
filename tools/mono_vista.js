/* El mono de la vista de pasajero: toca, arrastra, pellizca, camina, abre paneles y cambia de asiento al azar, como lo haría
   alguien aburrido en un vuelo largo. No sabe qué debe pasar; solo revisa lo que nunca puede pasar: un error de la página, la cámara
   fuera del avión, la pantalla en negro, quedarse de pie sin poder volver a la silla o que la memoria crezca sin parar.
   probar_toques.js mira que cada cosa funcione; este, que ninguna combinación rompa nada.

   node tools/mono_vista.js avión[:silla] [http://localhost:5001] [puerto de depuración] [semilla] [segundos] [vuelo.json]
   Con la misma semilla hace lo mismo. `vuelo.json` es una respuesta guardada de /api/ventanilla?cabina=1: con ella prueba el vuelo
   en vivo y le cambia las fases (en tierra, subida, emergencia, pausa, x4, se bajan todos). Nunca toca el vuelo de verdad. */
const { spawn } = require('child_process'), os = require('os'), fs = require('fs'), path = require('path');
const [, , CUAL = 'a320:14A', BASE = 'http://localhost:5001', PTO = '9556', SEM = '1', SEG = '40', VUELO = ''] = process.argv;
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe', d = ms => new Promise(r => setTimeout(r, ms));
const c = spawn(CHROME, ['--headless=new', '--mute-audio', '--ignore-certificate-errors', '--remote-debugging-port=' + PTO, '--user-data-dir=' + fs.mkdtempSync(path.join(os.tmpdir(), 'mono-')), '--window-size=1180,820', 'about:blank'], { stdio: 'ignore' });
process.on('SIGTERM', () => process.exit(1)); process.on('exit', () => c.kill());
let x0 = (+SEM * 48271 + 11) % 2147483647; const az = () => (x0 = x0 * 48271 % 2147483647) / 2147483647, en = (a, b) => a + az() * (b - a), elige = l => l[az() * l.length | 0];
const [av, silla = '14A'] = CUAL.split(':'), nombre = CUAL + (VUELO ? ' en vivo' : '') + ' semilla ' + SEM;
// Lo que corre dentro de la página. Con el vuelo guardado, `__V` es lo que contesta el servidor y el mono lo va cambiando
const FALSO = V => '{const V=window.__V=' + JSON.stringify(V) + ',f0=window.fetch,t0=performance.now();window.fetch=(u,o)=>{const s=String(u);if(s.startsWith("/api/ventanilla")){const v=Object.assign({},V,{t:performance.now()/1000});if(!s.includes("cabina"))delete v.cabina;return Promise.resolve(new Response(JSON.stringify(v),{headers:{"Content-Type":"application/json"}}))}if(s.startsWith("/api/"))return Promise.resolve(new Response("{}",{status:404}));return f0(u,o)}}';
const REVISA = `(()=>{const P=window.PRUEBA;if(!P)return'la página se recargó';const m=P.medidas,c=P.camara,o=c.position,q=c.quaternion,r=[];
  if(![o.x,o.y,o.z,q.x,q.y,q.z,q.w,c.fov].every(Number.isFinite))r.push('cámara con un número imposible');
  else{if(Math.abs(o.x)>m.PARED+.35&&!(P.andar().on&&o.z<m.Z0+.5))r.push('cámara fuera de la pared: x '+o.x.toFixed(2)+' z '+o.z.toFixed(2)+' '+P.andar().modo);if(o.y<.3||o.y>2.6)r.push('cámara a una altura rara: '+o.y.toFixed(2)+' '+P.andar().modo);if(o.z<m.Z0-14||o.z>m.Z1+6)r.push('cámara fuera del avión: z '+o.z.toFixed(1))}
  const e=P.getContext().getError();if(e)r.push('error de la tarjeta gráfica '+e);
  if(window.__fantasma){r.push('un toque en la ventana le cayó a '+__fantasma);__fantasma=''}
  if(P.gente.some(p=>!Number.isFinite(p.animo)&&p.animo!=null))r.push('ánimo imposible');return r.join('; ')})()`;
(async () => {
  let l; for (let i = 0; i < 60 && !l; i++) { await d(250); l = await fetch('http://127.0.0.1:' + PTO + '/json').then(r => r.json()).catch(() => 0); }
  const w = new WebSocket(l.find(x => x.type === 'page').webSocketDebuggerUrl); await new Promise(r => { w.onopen = r; }); let n = 0; const p = {}, males = new Map(), pasos = [];
  const mal = t => { if (!males.has(t)) males.set(t, pasos.slice(-6).join(' → ')); };
  w.onmessage = e => { const m = JSON.parse(e.data), x = m.params; if (m.id) { p[m.id](m.result || {}); delete p[m.id]; } else if (m.method === 'Runtime.exceptionThrown') mal('error: ' + (x.exceptionDetails.exception?.description || x.exceptionDetails.text).slice(0, 260)); else if (m.method === 'Runtime.consoleAPICalled' && x.type === 'error') mal('consola: ' + x.args.map(a => a.value || a.description || '').join(' ').slice(0, 260)); };
  const q = (method, params = {}) => new Promise(r => { p[++n] = r; w.send(JSON.stringify({ id: n, method, params })); });
  const js = async s => { const r = await q('Runtime.evaluate', { expression: s, awaitPromise: true, returnByValue: true, userGesture: true }); if (r.exceptionDetails) { mal('al pedir ' + s.slice(0, 60) + ': ' + (r.exceptionDetails.exception?.description || '').slice(0, 200)); return undefined; } return r.result && r.result.value; };
  const dedo = (type, l) => q('Input.dispatchTouchEvent', { type, touchPoints: l.map(([x, y], i) => ({ x, y, id: i })) });
  const espera = async (s, ms) => { for (let t = 0; t < ms; t += 120) { if (await js(s)) return true; await d(120); } return false; };
  await q('Runtime.enable'); await q('Page.enable'); await q('Emulation.setDeviceMetricsOverride', { width: 1180, height: 820, deviceScaleFactor: 1, mobile: false }); await q('Emulation.setTouchEmulationEnabled', { enabled: true, maxTouchPoints: 3 });
  const V = VUELO ? JSON.parse(fs.readFileSync(VUELO, 'utf8')) : null; if (V) await q('Page.addScriptToEvaluateOnNewDocument', { source: FALSO(V) });
  await q('Page.navigate', { url: BASE + '/static/vista/index.html?' + (V ? 'vivo&silla=' + silla : 'foto&modo=crucero&hora=dia&avion=' + av + '&aero=' + (av === '737' ? 'latam' : 'avianca') + '&silla=' + silla) });
  const LISTA = '!!window.PRUEBA&&!!PRUEBA.camara&&!document.getElementById("carga")'; let pisos = 0; if (!await espera(LISTA, 25000)) { console.log('✗ ' + nombre + ': no cargó'); process.exit(1); } await d(1500);
  await js(`document.head.insertAdjacentHTML('beforeend','<style>#mio,#app,#salir,#vpartir{display:none!important}</style>');1`);
  // Un toque que empieza en la ventana no puede acabar en un botón (pasó: abría las sillas al sacar los botones escondidos)
  await js(`{let de=0;window.__fantasma='';document.addEventListener('pointerdown',e=>{de=e.target},true);document.addEventListener('click',e=>{if(e.detail&&de.tagName==='CANVAS'&&e.target!==de)__fantasma=e.target.id||e.target.tagName})}1`);
  // Un punto donde se puede tocar sin salirse de la página ni partir la pantalla
  const sirve = (x, y) => js(`(()=>{const e=document.elementFromPoint(${x},${y});return !!e&&!e.closest('#salir,#volver,#vpartir,#ver,#vfoto,a,[data-v],[data-g]')})()`);
  const memoria = () => js('JSON.stringify(Object.assign({prog:PRUEBA.info.programs.length},PRUEBA.info.memory))').then(s => JSON.parse(s || '{}'));
  // Sentado, sin nada en la mano y mirando al frente: el mismo punto siempre, para comparar la memoria
  const volver = async () => { await js('PRUEBA.mano.fuera&&PRUEBA.mano.guardar();PRUEBA.asomar(0);PRUEBA.acercar(0);1');
    if (await js('PRUEBA.andar().on')) { for (let i = 0; i < 3 && await js('PRUEBA.andar().on'); i++) { await js('PRUEBA.andar().sentarse();1'); if (await espera('!PRUEBA.andar().on', 14000)) break; } if (await js('PRUEBA.andar().on')) { mal('no vuelve a la silla: modo ' + await js('PRUEBA.andar().modo') + ' en z ' + await js('PRUEBA.andar().z.toFixed(1)')); await js('PRUEBA.andar().sentado();1'); } }
    await js('PRUEBA.maletero.cerrar();PRUEBA.mirar(0,-5,1);1'); await d(900); };
  const HACE = {
    toque: async () => { const x = en(20, 1160), y = en(20, 800); if (!await sirve(x, y)) return 0; await dedo('touchStart', [[x, y]]); await d(elige([30, 60, 120, 600, 950])); await dedo('touchEnd', []); return 'toque ' + (x | 0) + ',' + (y | 0); },
    doble: async () => { const x = en(20, 1160), y = en(100, 700); if (!await sirve(x, y)) return 0; for (let i = 0; i < 2; i++) { await dedo('touchStart', [[x, y]]); await d(40); await dedo('touchEnd', []); await d(70); } return 'doble ' + (x | 0) + ',' + (y | 0); },
    jalar: async () => { const a = en(100, 1080), b = en(150, 700), x = en(0, 1180), y = en(0, 820); if (!await sirve(a, b)) return 0; await dedo('touchStart', [[a, b]]); for (let i = 1; i <= 8; i++) { await dedo('touchMove', [[a + (x - a) * i / 8, b + (y - b) * i / 8]]); await d(14); } await dedo(az() < .1 ? 'touchCancel' : 'touchEnd', []); return 'jalar'; },
    pellizco: async () => { const s = en(40, 200), f = en(.3, 2.5); await dedo('touchStart', [[590 - s, 400], [590 + s, 400]]); for (let i = 1; i <= 6; i++) { const k = s * (1 + (f - 1) * i / 6); await dedo('touchMove', [[590 - k, 400], [590 + k, 400]]); await d(14); } await dedo('touchEnd', []); return 'pellizco ' + f.toFixed(1); },
    boton: async () => js(`(()=>{const l=[...document.querySelectorAll('button')].filter(b=>b.offsetParent&&!b.disabled&&!b.closest('#salir,#volver,#vpartir,#ver,#vfoto')&&!b.matches('[data-v],[data-g]'));const b=l[${az()}*l.length|0];if(!b)return 0;b.click();return'botón '+(b.id||b.dataset.k||b.textContent.trim().slice(0,20))})()`),
    pararse: async () => (await js('PRUEBA.andar().on') ? 0 : (await js('PRUEBA.andar().pararse();1'), await d(700), 'pararse')),
    andar: async () => { if (await js('PRUEBA.andar().modo') !== 'libre') return 0; await js(`PRUEBA.mirar(${en(-180, 180)},-5,1);Object.assign(PRUEBA.andar().palo,{x:${en(-1, 1)},y:${en(-1, .4)}});1`); await d(en(300, 1400)); await js('Object.assign(PRUEBA.andar().palo,{x:0,y:0});1'); return 'andar'; },
    ir: async () => { if (await js('PRUEBA.andar().modo') !== 'libre') return 0; const u = az(); await js(`(()=>{const m=PRUEBA.medidas,A=PRUEBA.andar();A.x=m.PASILLOS[0];A.z=m.Z0+(m.Z1-m.Z0)*${u}})()`); return 'aparecer al ' + (u * 100 | 0) + ' %'; },
    mudarse: async () => { const s = await js(`(()=>{const l=PRUEBA.gente.abordo();return l.length?l[${az()}*l.length|0].id:0})()`); if (!s) return 0; await js('PRUEBA.mudarse("' + s + '");1'); return 'mudarse a ' + s; },
    persiana: async () => { const s = await js('[PRUEBA.ventana()[0]>0?1:-1,PRUEBA.andar().on]'); if (s[1]) return 0; await js('PRUEBA.mirar(' + -75 * s[0] + ',-4,1);1'); await d(200); await dedo('touchStart', [[590, 300]]); for (let i = 1; i < 8; i++) { await dedo('touchMove', [[590, 300 + i * en(-20, 45)]]); await d(14); } await dedo('touchEnd', []); return 'persiana'; },
    sentarse: async () => (await js('PRUEBA.andar().on') ? (await js('PRUEBA.andar().sentarse();1'), 'sentarse') : 0),
    girar: async () => { const g = elige([[820, 1180], [1180, 820], [590, 820], [1180, 760]]); await q('Emulation.setDeviceMetricsOverride', { width: g[0], height: g[1], deviceScaleFactor: 1, mobile: false }); await d(250); await q('Emulation.setDeviceMetricsOverride', { width: 1180, height: 820, deviceScaleFactor: 1, mobile: false }); return 'cambiar tamaño ' + g; },
    fase: async () => { if (!V) return 0; const f = elige(['tierra', 'subida', 'crucero', 'cinturones', 'emergencia', 'pausa', 'x4', 'bajan', 'nulos']);
      await js(`(()=>{const V=window.__V,f='${f}';Object.assign(V,{pausado:false,ritmo:1,emergencia:null});if(f==='tierra')Object.assign(V,{suelo:true,gs:0,agl:0,cinturones:false});if(f==='subida')Object.assign(V,{suelo:false,gs:250,agl:4000,cinturones:true});if(f==='crucero')Object.assign(V,{suelo:false,gs:450,agl:33000,cinturones:false});if(f==='cinturones')V.cinturones=!V.cinturones;if(f==='emergencia')V.emergencia={tipo:'humo'};if(f==='pausa')V.pausado=true;if(f==='x4')V.ritmo=4;if(f==='nulos')Object.assign(V,{agl:null,luces:null,aire:null});if(f==='bajan'&&V.cabina)V.cabina.fuera=V.cabina.gente.slice(0,20+Math.random()*120|0).map(g=>g[0]);return 1})()`); await d(600); return 'fase ' + f; },
  };
  const PESO = ['toque', 'toque', 'toque', 'toque', 'doble', 'jalar', 'jalar', 'pellizco', 'boton', 'boton', 'boton', 'pararse', 'andar', 'andar', 'ir', 'mudarse', 'persiana', 'sentarse', 'girar', 'fase', 'fase'];
  await volver(); await js(`PRUEBA.mudarse('${silla}');1`); await d(900); const m0 = await memoria(), fin = Date.now() + SEG * 1000, mem = []; let hechos = 0, t1 = Date.now() + SEG * 250;
  while (Date.now() < fin) {
    const k = elige(PESO), r = await HACE[k](); if (!r) continue; pasos.push(r); hechos++; await d(elige([0, 30, 120, 300])); const v = await js(REVISA); if (v && /recargó/.test(v)) {      // la escalera del 747 cambia de piso cargando otra vez la página; cualquier otra recarga es que algo se rompió
      if (!await espera(LISTA, 25000)) { mal('se recargó y no volvió'); break; } const r = await js('[sessionStorage.getItem("vista-r"),location.search]'); if (r && r[0]) { mal('se recargó porque la tarjeta gráfica falló'); break; } if (!/^747/.test(av)) { mal('se recargó: ' + (r && r[1])); break; } pisos++; await d(1500);
    } else if (v) mal(v.replace(/-?\d+\.\d+/g, 'N'));
    if (Date.now() > t1) { t1 = Date.now() + SEG * 250; await volver(); await js(`PRUEBA.mudarse('${silla}');1`); await d(700); mem.push(await memoria()); }
  }
  await volver(); await js(`PRUEBA.mudarse('${silla}');1`); await d(900); const m1 = await memoria(), claro = await espera('+getComputedStyle(document.getElementById("negro")).opacity<.05', 6000); if (!claro) mal('se quedó en negro: ' + await js('document.getElementById("negro").className'));
  const px = await js('(()=>{const g=PRUEBA.getContext(),b=new Uint8Array(4*64);return new Promise(r=>requestAnimationFrame(()=>{let s=0;for(let i=0;i<8;i++){g.readPixels(g.drawingBufferWidth*(i+.5)/8|0,g.drawingBufferHeight/2|0,1,1,g.RGBA,g.UNSIGNED_BYTE,b);s+=b[0]+b[1]+b[2]}r(s)}))})()');
  if (mem.length > 2 && !V && !pisos) { const a = mem[0], z = m1; for (const q of ['geometries', 'textures']) if (z[q] > a[q] * 1.35 + 12) mal('memoria: ' + q + ' ' + [m0, ...mem, m1].map(x => x[q]).join(' → ')); }
  console.log((males.size ? '✗ ' : '✓ ') + nombre + ': ' + hechos + ' cosas; formas ' + [m0, ...mem, m1].map(x => x.geometries).join('→') + ', imágenes ' + [m0, ...mem, m1].map(x => x.textures).join('→')); for (const [t, h] of males) console.log('    ' + t + '\n      después de: ' + h);
  process.exit(males.size ? 1 : 0);
})().catch(e => { console.log('✗ ' + nombre + ': el mono se cayó: ' + e.stack); process.exit(1); });
