/* Se sienta en cada avión de la vista de pasajero y toca de verdad, con el puntero, todo lo que se puede tocar: mesita,
   papeles, juegos de la revista, pantalla, reclinar, persiana, asomarse, maleteros, pararse, baños y puertas.
   Nació el 2026-12-24: la mesita se abría por dentro y en la pantalla seguía cerrada, y ninguna prueba se dio cuenta. Por eso
   aquí se toca donde se VE la cosa y se exige que cambie lo que se dibuja.

   node tools/probar_toques.js [avión,avión...] [http://localhost:5001] [puerto de depuración]
   Usa la muestra, no el vuelo en curso. Necesita Chrome, Node 22 y la app (o cualquier servidor de `static/`) andando. */
const { spawn } = require('child_process'), os = require('os'), fs = require('fs'), path = require('path');
// Un avión entero o una sola silla: a320, a320:14A
const [, , CUALES = 'a320,737,787,777,a330,747,747s,atr,e170', BASE = 'http://localhost:5001', PTO = '9555'] = process.argv;
const CHROME = process.env.CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe', d = ms => new Promise(r => setTimeout(r, ms));
const perfil = fs.mkdtempSync(path.join(os.tmpdir(), 'toques-'));
const c = spawn(CHROME, ['--headless=new', '--mute-audio', '--ignore-certificate-errors', '--remote-debugging-port=' + PTO, '--user-data-dir=' + perfil, '--window-size=1180,820', 'about:blank'], { stdio: 'ignore' });
let mal = 0; process.on('SIGTERM', () => { c.kill(); process.exit(1); }); process.on('exit', () => c.kill());
(async () => {
  let l; for (let i = 0; i < 60 && !l; i++) { await d(250); l = await fetch('http://127.0.0.1:' + PTO + '/json').then(r => r.json()).catch(() => 0); }
  const w = new WebSocket(l.find(x => x.type === 'page').webSocketDebuggerUrl); await new Promise(r => { w.onopen = r; }); let n = 0, errores = []; const p = {};
  w.onmessage = e => { const m = JSON.parse(e.data); if (m.id) p[m.id](m.result); else if (m.method === 'Runtime.exceptionThrown') errores.push((m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text).slice(0, 300)); };
  const q = (method, params = {}) => new Promise(r => { p[++n] = r; w.send(JSON.stringify({ id: n, method, params })); }), raton = (type, x, y) => q('Input.dispatchMouseEvent', { type, x, y, button: 'left', buttons: type === 'mouseReleased' ? 0 : 1, clickCount: 1 });
  const js = async s => { const r = await q('Runtime.evaluate', { expression: s, awaitPromise: true, returnByValue: true, userGesture: true }); if (r.exceptionDetails) throw Error(s.slice(0, 80) + ' → ' + (r.exceptionDetails.exception?.description || '').slice(0, 200)); return r.result.value; };
  const toque = async (x, y, ms = 50) => { await raton('mousePressed', x, y); await d(ms); await raton('mouseReleased', x, y); }, jala = async (a, b, x, y) => { await raton('mousePressed', a, b); for (let i = 1; i <= 14; i++) { await raton('mouseMoved', a + (x - a) * i / 14, b + (y - b) * i / 14); await d(12); } await raton('mouseReleased', x, y); };
  const espera = async (s, ms = 3500) => { for (let t = 0; t < ms; t += 80) { if (await js(s)) return true; await d(80); } return false; };
  await q('Runtime.enable'); await q('Page.enable');
  const AYUDA = `window.P=PRUEBA;window.S=P.sillas;window.ver=v=>{const t=v.clone().project(P.camara);return[(t.x+1)/2*innerWidth,(1-t.y)/2*innerHeight,t.z]};
    window.mira=v=>{const o=P.camara.position,x=v.x-o.x,y=v.y-o.y,z=v.z-o.z;P.mirar(Math.atan2(-x,-z)*57.2958,Math.atan2(y,Math.hypot(x,z))*57.2958,1)};
    window.fijo=()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(1)))));1`;
  for (const [av, una] of CUALES.split(',').map(q => q.split(':'))) for (const si of una ? [una] : av === '747s' ? ['3A', '6D'] : ['3A', '14A', '14C']) {
    const aero = { 737: 'latam', e170: 'avianca' }[av] || 'avianca', bien = [], fallas = []; errores = [];
    const di = (que, ok, nota) => { if (ok) bien.push(que); else fallas.push(que + (nota ? ' (' + nota + ')' : '')); };
    try {
      await q('Page.navigate', { url: BASE + '/static/vista/index.html?foto&modo=crucero&hora=dia&avion=' + av + '&aero=' + aero + '&silla=' + si });
      if (!await espera('!!window.PRUEBA && !!PRUEBA.camara && !document.getElementById("carga")', 15000)) throw Error('no cargó');
      await js(AYUDA); await d(600); const hay = async k => js('!!S.puntos().' + k);
      // Lo primero que ves al sentarte: lo que está a la vista tiene que ser lo que se toca
      const alEntrar = await js('S.puntos&&JSON.stringify(Object.entries(S.puntos()).map(([k,v])=>[k,...ver(v)]).filter(([,x,y,z])=>z<1&&x>4&&y>4&&x<innerWidth-4&&y<innerHeight-4).map(([k,x,y])=>[k,S.toque(x,y)]))');
      for (const [k, r] of JSON.parse(alEntrar)) di('a la vista: ' + k, r === (k === 'seguro' ? 'mesa' : k), 'responde ' + r);
      const a = async (k, ms) => { await js('mira(S.puntos().' + k + ');fijo()'); const [x, y] = await js('ver(S.puntos().' + k + ')'); await toque(x, y, ms); };
      if (await hay('mesa')) {
        for (const k of ['mesa', 'seguro']) if (await hay(k)) { const v = await js('S.seVio()'); await a(k); di('abrir la mesita por ' + k, await espera('S.mio.u>.97') && await js('fijo().then(()=>S.seVio())') !== v); const o = await js('S.seVio()'); await a('mesa'); di('cerrarla', await espera('S.mio.u<.03') && await js('fijo().then(()=>S.seVio())') !== o); }
        for (const [k, i] of [['hoja', 0], ['revista', 1]]) {
          await a(k); di('sacar ' + k, await espera('P.mano.fuera&&P.mano.u>.98&&P.mano.cual===' + i)); di(k + ': el otro papel sigue en el bolsillo', await js('fijo().then(()=>S.papeles())') === 1 + i);
          await d(700); const caras = new Set(), cen = await js('ver(P.mano.papeles[' + i + '].getWorldPosition(new THREE.Vector3()))'), alto = await js('(()=>{const g=P.mano.papeles[' + i + '],v=new THREE.Vector3(0,-.13,0);return ver(g.localToWorld(v))[1]})()');
          for (let v = 0; v < (i ? 6 : 2); v++) {
            const pag = await js('(p=>p.lados[Math.round(p.meta/Math.PI)&1].pag)(P.mano.papeles[' + i + '])'); caras.add(pag); const j = await js('P.mano.jugable()');
            if (j) { const o = await js('JSON.stringify(P.mano.juego)'); if (j === 'laberinto') { const r = await js('P.mano.resuelve()'); await raton('mousePressed', ...r[0]); for (const o of r) { await raton('mouseMoved', ...o); await d(8); } await raton('mouseReleased', ...r[r.length - 1]); } else for (const [x, y] of await js('P.mano.resuelve()')) await jala(...x, ...y);
              di('jugar ' + j + ' hasta ganar', await js('JSON.stringify(P.mano.juego)') !== o && await js('P.mano.gano()')); await d(120); }
            await toque(cen[0], alto); await espera('(p=>Math.abs(p.ang-p.meta)<.01)(P.mano.papeles[' + i + '])', 6000);
          }
          di(k + ': todas sus páginas', caras.size === await js('P.mano.cuantas()'), caras.size + ' de ' + await js('P.mano.cuantas()'));
          await toque(cen[0] > 700 ? 60 : 1120, 60); di('guardar ' + k, await espera('!P.mano.fuera') && await js('fijo().then(()=>S.papeles())') === 0);
        }
      }
      if (await hay('pantalla')) { await a('pantalla'); await d(200); di('la pantalla responde', await js('!!P.ife()')); await a('pantalla', 650); di('acercarse a la pantalla', await espera('!document.getElementById("volver").hidden')); await d(900); await js('document.getElementById("volver").click()'); di('volver de la pantalla', await espera('document.getElementById("volver").hidden')); await d(700);
        // Cada botón de cada parte de la pantalla: lo que se busca es que ninguno la tumbe
        const roto = await js(`(()=>{const I=P.ife(),r=[];let n=0;const pinta=v=>{I.vista=v;I.repintar();I.pintar(performance.now())};for(const v of I.paginas){if(v==='reproductor')continue;try{pinta(v);const l=I.botones();for(const [x,y] of l){n++;pinta(v);I.toque(x,y);I.repintar();I.pintar(performance.now())}}catch(e){r.push(v+': '+e.message)}}pinta('inicio');return r.concat(n)})()`), nb = roto.pop(); for (const r of roto) di('pantalla, ' + r, false); di(nb + ' botones de la pantalla', nb > 20); await js('S.mio.meta=0;document.getElementById("volver").hidden||document.getElementById("volver").click();P.andar().q=null;1'); await d(500);
      }
      if (await hay('reclinar')) { const v = await js('S.mio.recl'); await a('reclinar'); await d(250); di('reclinar', await js('S.mio.recl') !== v || await js('!!S.mio.propia.fijo')); }
      if (/A$/.test(si)) { const ven = await js('P.ventana()'); await js('mira(new THREE.Vector3(' + ven + '));fijo()'); const [x, y] = await js('ver(new THREE.Vector3(' + ven + '))');
        await toque(x, y); await d(60); await toque(x, y); di('asomarse', await espera('P.asoma()>.9')); await d(400); await toque(590, 410); await d(60); await toque(590, 410); if (!await espera('P.asoma()<.1', 2500)) { await js('P.asomar(0)'); di('dejar de asomarse', false); } await d(300);
        if (await js('P.persiana.visible')) { await js('mira(P.persiana.getWorldPosition(new THREE.Vector3()));fijo()'); const [u, v] = await js('ver(P.persiana.getWorldPosition(new THREE.Vector3()))'); await jala(u, v, u, v + 190); di('bajar la persiana', await js('P.persiana.baja') > .02); } }
      // De pie: baños, puertas y vuelta a la silla
      await js('P.andar().pararse();1'); di('levantarse', await espera('P.andar().modo==="libre"', 9000)); await d(200); const boton = k => js('(b=>b?(b.click(),true):false)(document.querySelector("#pasos [data-k=' + k + ']"))');
      const M = 'P.medidas', ir = async (x, z) => { await js('P.andar().poner({x:' + x + ',z:' + z + ',y:0});1'); await d(350); };
      if (!/^747/.test(av)) { await ir(0, M + '.zc+.45'); di('puerta de mando', await boton('mando') && await espera('P.proa.A.mando>.97')); await boton('mando'); await espera('P.proa.A.mando<.03'); }
      await ir('-' + M + '.pa+.2', M + '.bano.z'); di('baño de adelante: abrir', await boton('bano') && await espera('P.proa.A.bano>.97')); await js('P.andar().x=-' + M + '.pa-.32;1'); await d(300); di('baño de adelante: cerrar por dentro', await boton('bano') && await espera('P.proa.A.bano<.03')); di('lavarse las manos', await boton('manos')); di('vaciar', await boton('descarga')); di('salir', await boton('bano') && await espera('P.proa.A.bano>.97'));
      for (const i of await js('P.popa.banos.map((b,i)=>i)')) { await ir('P.popa.banos[' + i + '].x-P.popa.banos[' + i + '].l*.3', 'P.popa.banos[' + i + '].zm'); await espera('!P.popa.banos[' + i + '].letra[1].visible', 1500); const libre = await js('!P.popa.banos[' + i + '].letra[1].visible'); if (!libre) { bien.push('baño de atrás ' + i + ' ocupado'); continue; } di('baño de atrás ' + i + ': entrar', await boton('atras') && await espera('!!P.andar().atras&&!!P.andar().dentro')); await d(400); di('baño de atrás ' + i + ': salir', await boton('sale') && await espera('!P.andar().atras&&P.andar().modo==="libre"')); }
      { const antes = await js('P.maletero.abiertos.length'); await ir('P.medidas.PASILLOS[0]', 'P.medidas.ZF(Math.min(12,P.medidas.FILAS-3))'); await js('mira(new THREE.Vector3(...P.maletero.asa,P.andar().z-.4));fijo()'); const [x, y] = await js('ver(new THREE.Vector3(...P.maletero.asa,P.andar().z-.4))'); await toque(x, y); await d(500); di('abrir un maletero', await js('P.maletero.abiertos.length') > antes); }
      { // Nadie se ve, pero quien va en el asiento contesta; y el dedo que no cae en un asiento ocupado no le habla a nadie
        await ir('P.medidas.PASILLOS[0]', 'P.medidas.ZF(Math.max(3,P.medidas.FILAS-6))'); await js('P.mirar(-35,-28,1);fijo()'); const r = await js('(()=>{const ids=new Set(P.gente.abordo().map(p=>p.id));let va=null,no=null;for(let y=780;y>40;y-=20)for(let x=200;x<1000;x+=40){const s=S.bajoDedo(x,y,3.4);if(s&&ids.has(s))va=va||[x,y];else if(!s)no=no||[x,y]}return[va&&P.andar().toque(...va),no?P.andar().toque(...no):false]})()');
        di('hablarle a un pasajero', r[0] === true); di('tocar fuera de los asientos no le habla a nadie', r[1] === false, String(r)); }
      { // De pie, dejar el dedo sobre un asiento te sienta ahí; si lo mueves para mirar, no
        await ir('P.medidas.PASILLOS[0]', 'P.medidas.ZF(Math.max(3,P.medidas.FILAS-6))'); await js('P.mirar(-35,-28,1);fijo()'); const sitio = await js('(()=>{for(let y=780;y>300;y-=20)for(let x=200;x<1000;x+=40)if(document.elementFromPoint(x,y)===document.querySelector("canvas")){const s=S.bajoDedo(x,y);if(s&&s!==P.donde())return[x,y,s]}return null})()');
        if (!sitio) di('asiento bajo el dedo', false); else { const [x, y, s] = sitio; await raton('mousePressed', x, y); await d(150); await raton('mouseMoved', x + 40, y); await d(800); await raton('mouseReleased', x + 40, y); di('mirar con el dedo no sienta', await js('P.andar().on')); await js('P.mirar(-35,-28,1);fijo()');
          await raton('mousePressed', x, y); await espera('!P.andar().on', 3000); await raton('mouseReleased', x, y); di('sentarse en otro asiento', await espera('!P.andar().on&&P.donde()==="' + s + '"', 4000), s + ', quedó en ' + await js('P.donde()')); await d(500); await js('P.andar().pararse();1'); await espera('P.andar().modo==="libre"', 9000); await d(200); } }
      await boton('silla'); di('volver a la silla', await espera('!P.andar().on', 25000));
    } catch (e) { fallas.push('SE CORTÓ: ' + e.message); }
    for (const e of new Set(errores)) fallas.push('ERROR ' + e); mal += fallas.length;
    console.log((fallas.length ? '✗ ' : '✓ ') + av + ' ' + si + ': ' + bien.length + ' bien' + (fallas.length ? ', ' + fallas.length + ' mal\n    ' + fallas.join('\n    ') : ''));
  }
})().catch(e => { mal++; console.log('No se pudo probar: ' + e.message); }).finally(async () => { c.kill(); await d(500); try { fs.rmSync(perfil, { recursive: true, force: true }); } catch (e) { /* Chrome aún lo suelta */ } process.exit(mal ? 1 : 0); });
