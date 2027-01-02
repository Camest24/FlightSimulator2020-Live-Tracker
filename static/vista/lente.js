/* lente.js — Que se vea como por una cámara en la mano (solo la cámara en tierra): el pulso, el aire caliente y el grano de noche.
   Se apaga en las opciones («Cámara de verdad»). El aire caliente necesita una copia de la imagen, así que solo trabaja cuando se nota:
   con zoom, y de día mirando cerca del horizonte o detrás de los motores. De lejos y sin zoom no cuesta nada. */
(function (raiz) {
'use strict';
const lim = (v, a, b) => Math.max(a, Math.min(b, v)), suave = (a, b, x) => { x = lim((x - a) / (b - a), 0, 1); return x * x * (3 - 2 * x); };
/* El pulso de una persona de pie, en grados {x, y}: se va despacio para un lado y la corrige (menos de 1 Hz), y por encima un temblor fino de
   8 a 10 Hz. El estabilizador del lente se come más mientras más zoom: por eso los grados bajan, aunque en la pantalla se note más.
   Depende solo de la hora, no de los cuadros */
function pulso(t, fov) {
  const s = (f, a) => Math.sin(t * f * 6.28318 + a), calma = .75 + .25 * s(.043, 1), a = .046 * Math.pow(lim(fov, .8, 50) / 12.5, .42) * calma;
  return { x: a * (.62 * s(.13, 0) + .42 * s(.37, 2.1) + .2 * s(.83, 4) + .09 * s(1.9, 1) + .035 * s(8.3, 0) + .025 * s(9.7, 3)), y: a * (.5 * s(.17, 1.3) + .38 * s(.43, .4) + .24 * s(1.07, 2.2) + .1 * s(2.3, 5) + .04 * s(8.9, 1) + .025 * s(10.3, 2)) };
}
/* Cuánto hierve el aire pegado al suelo, de 0 a 1: manda el sol alto sobre pavimento seco. Con nubes o lluvia, casi nada; de noche, nada */
const calor = (sol, tapado, agua, noche) => suave(6, 42, sol) * (1 - .85 * lim(tapado, 0, 1)) * (1 - lim(agua * 3, 0, 1)) * (1 - lim(noche, 0, 1));

function crear({ T, render: R, ruido }) {
  const gl = R.getContext(), u = { tx: { value: null }, ruido: { value: ruido }, res: { value: new T.Vector2(1, 1) }, abre: { value: new T.Vector2(50, 50) }, mira: { value: new T.Vector2() }, t: { value: 0 }, hierve: { value: 0 }, grano: { value: 0 }, lado: { value: 1 }, ch: { value: [new T.Vector4(), new T.Vector4()] }, cf: { value: new T.Vector2() } };
  const m = new T.ShaderMaterial({ depthTest: false, depthWrite: false, uniforms: u, vertexShader: 'varying vec2 p;void main(){p=uv;gl_Position=vec4(position.xy,0.,1.);}', fragmentShader: `uniform sampler2D tx,ruido;uniform vec2 res,abre,mira,cf;uniform vec4 ch[2];uniform float t,hierve,grano,lado;varying vec2 p;
float tira(vec2 q,vec4 c){vec2 a=c.xy,b=c.zw-a;q=(q-a)*vec2(lado,1.);b.x*=lado;float h=clamp(dot(q,b)/max(dot(b,b),1e-6),0.,1.);float r=mix(.35,1.,h)*cf.y;return exp(-dot(q-b*h,q-b*h)/(r*r))*(1.-h*.75);}
void main(){vec2 g=mira+(p-.5)*abre;float e=(g.y-.3)/(g.y<.3?.95:2.4),k=hierve*(.03*exp(-e*e)+.0014);          // por debajo del horizonte el suelo ya está cerca y no alcanza a temblar
vec2 s=vec2(g.x*.75,g.y*1.6);
 if(cf.x>.01)k+=cf.x*(tira(p,ch[0])+tira(p,ch[1]));
 vec2 d=vec2(0.);if(k>.0004){vec2 a=s*.55+vec2(t*.021,-t*.047),b=s*1.7+vec2(-t*.05,-t*.11);d=(vec2(texture2D(ruido,a).r,texture2D(ruido,a+.37).r)-.47)*1.5+(vec2(texture2D(ruido,b).r,texture2D(ruido,b+.61).r)-.47)*1.1;d*=k*vec2(.75,1.)/abre;}
 vec3 c=texture2D(tx,p+d).rgb;if(k>.0004)c=(c*2.+texture2D(tx,p+d*1.6).rgb+texture2D(tx,p+d*.45).rgb)*.25;
 if(grano>.001){vec2 q=floor(p*res/1.5);float n=fract(sin(dot(q+fract(t*7.)*91.,vec2(12.9898,78.233)))*43758.5453)-.5;c+=n*grano*(1.-.6*dot(c,vec3(.33)));}
 gl_FragColor=vec4(c,1.);}` });
  const E = new T.Scene(), C = new T.Camera(), q = new T.Mesh(new T.PlaneGeometry(2, 2), m); q.frustumCulled = false; E.add(q); let tx = null, w = 0, h = 0; const a = new T.Vector3(), b = new T.Vector3();
  const yo = { escena: E, camara: C, va: false,
    /* `o`: {hierve, noche, fov, yaw, pit, asp, t, dist (km), chorros: [[desde, hasta], …] en el mundo, potencia, cam} */
    paso(o) { const zo = suave(2.5, 7, 50 / o.fov), alt = Math.atan(Math.tan(o.fov * Math.PI / 360)) * 360 / Math.PI, H = o.hierve * zo * suave(alt / 2 + 9, alt / 2 + 3, Math.abs(o.pit)), gr = .03 * lim(o.noche, 0, 1) * zo; let ch = 0;
      if (o.chorros && o.potencia > .05) { const gra = .05 / o.dist / Math.PI * 180 / o.fov; ch = .05 * suave(.03, .22, gra) * lim(o.potencia * 1.2, 0, 1) * (1 - .5 * o.noche); if (ch > .0005) o.chorros.forEach(([p, r], i) => { a.copy(p).project(o.cam); b.copy(r).project(o.cam); if (a.z > 1 || b.z > 1) ch = 0; u.ch.value[i].set(a.x * .5 + .5, a.y * .5 + .5, b.x * .5 + .5, b.y * .5 + .5); }); u.cf.value.set(ch, .0045 / o.dist / Math.PI * 180 / o.fov); } else u.cf.value.x = 0;
      yo.va = H > .02 || gr > .008 || ch > .0005; if (!yo.va) return false; if (ch <= .0005) u.cf.value.x = 0;
      const W = gl.drawingBufferWidth, A = gl.drawingBufferHeight; if (!tx || W !== w || A !== h) { if (tx) tx.dispose(); w = W; h = A; tx = new T.DataTexture(null, w, h, T.RGBFormat); tx.minFilter = tx.magFilter = T.LinearFilter; tx.generateMipmaps = false; tx.needsUpdate = true; R.initTexture(tx); u.tx.value = tx; u.res.value.set(w, h); }
      R.state.activeTexture(gl.TEXTURE0); R.state.bindTexture(gl.TEXTURE_2D, R.properties.get(tx).__webglTexture); gl.copyTexSubImage2D(gl.TEXTURE_2D, 0, 0, 0, 0, 0, w, h);
      u.abre.value.set(o.fov * o.asp, o.fov); u.mira.value.set(o.yaw, o.pit); u.t.value = o.t % 1000; u.hierve.value = H; u.grano.value = gr; u.lado.value = o.asp; const au = R.autoClear, sh = R.shadowMap.needsUpdate; R.autoClear = false; R.shadowMap.needsUpdate = false; R.render(E, C); R.autoClear = au; R.shadowMap.needsUpdate = sh; return true; } };
  return yo;
}
const API = { pulso, calor, crear };
raiz.Lente = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
