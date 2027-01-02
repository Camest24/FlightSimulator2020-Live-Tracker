/* nubes3d.js — BETA (2027-01-01): nubes de verdad, con volumen y luz por dentro, para quien mira sin moverse (prueba-spotting.html).

   En la ventana del avión las nubes se dibujan 60 veces por segundo porque uno avanza; eso obliga a hacerlas con imágenes. Desde el
   suelo uno está quieto: el cielo entero se calcula UNA vez, de a pedacitos, con todas las cuentas de luz que haga falta, y queda en
   una imagen (el «domo»). Después solo se corre esa imagen con el viento, que no cuesta nada, mientras se va haciendo la siguiente.

   Las capas son las de generos.js: las mismas del METAR y de la ventana. Los cirros siguen siendo mantos de nubes2.js. */
(function (raiz) {
'use strict';
const lim = (v, a, b) => Math.max(a, Math.min(b, v)), RT = 6371;
// Lo que distingue a cada nube. f: km que mide una; a: cuánto crece hacia arriba la más gorda (1: llega al techo); d: qué tan densa;
// r: cuánto la muerde el detalle; p: 0 con base plana y copa (cúmulos), 1 en capa
const TIPO = { humilis: { f: 2.3, d: 30, r: .62, p: 0 }, mediocris: { f: 3.3, d: 36, r: .62, p: 0 }, congestus: { f: 5.5, d: 50, r: .56, p: 0 }, cb: { f: 13, d: 80, r: .36, p: 0 }, fractus: { f: 1.3, d: 34, r: .55, p: 0 }, sc: { f: 3, d: 30, r: .42, p: 1 }, ac: { f: 3.4, d: 19, r: .26, p: .75 }, as: { f: 9, d: 16, r: .1, p: 1 }, st: { f: 5, d: 26, r: .14, p: 1 }, ns: { f: 8, d: 34, r: .12, p: 1 } };
const GROSOR = { humilis: .75, mediocris: 1.5, ac: .26, sc: .65 };

// La «masa» de la que salen: un cubo de ruido de 128³ que se repite. R: bultos redondos; G, B: bultos cada vez más chicos; A: parejo, para saber dónde hay nube
const MASA = `precision highp float;varying vec2 u;uniform float z;
 vec3 az3(vec3 p){p=fract(p*vec3(.1031,.1030,.0973));p+=dot(p,p.yxz+33.33);return fract((p.xxy+p.yxx)*p.zyx);}
 float va(vec3 p,float P){vec3 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);float r=0.;for(int k=0;k<8;k++){vec3 o=vec3(mod(float(k),2.),mod(floor(float(k)/2.),2.),floor(float(k)/4.));vec3 g=az3(mod(i+o,P))*2.-1.;vec3 w=mix(1.-f,f,o);r+=w.x*w.y*w.z*dot(g,f-o);}return r;}
 float wo(vec3 p,float P){vec3 i=floor(p),f=fract(p);float m=9.;for(int x=-1;x<2;x++)for(int y=-1;y<2;y++)for(int k=-1;k<2;k++){vec3 o=vec3(x,y,k),q=o+az3(mod(i+o,P)+.5)-f;m=min(m,dot(q,q));}return 1.-min(1.,sqrt(m));}
 void main(){vec3 p=vec3(u,z);float pe=va(p*4.,4.)+va(p*8.,8.)*.5+va(p*16.,16.)*.25+va(p*32.,32.)*.12;pe=clamp(pe*.62+.5,0.,1.);
  float w1=wo(p*4.,4.),w2=wo(p*8.,8.),w3=wo(p*16.,16.),w4=wo(p*32.,32.);float wg=w1*.625+w2*.25+w3*.125;
  gl_FragColor=vec4(clamp((pe-(1.-wg)*.55)/(.62),0.,1.),w2*.625+w3*.25+w4*.125,w3*.65+w4*.35,clamp(va(p*3.,3.)*.5+va(p*6.,6.)*.3+va(p*12.,12.)*.2+.5,0.,1.));}`;

// Cuánta nube hay en un punto. Lo usan el domo, la sombra del suelo y el avión cuando se mete en una
const NUBE = `precision highp sampler3D;uniform sampler3D masa;uniform vec4 capa[4],trae[4];uniform float mez[4];uniform vec2 deriva;uniform float nCapas,vida;
 vec3 tx3(float i){return vec3(i);}
 float sitio(vec2 p,float f){p=mat2(.819,.574,-.574,.819)*p;p+=(texture(masa,vec3(p.y,.13*f,p.x)/(f*2.3)).ra-.5)*f*.42;return          // girado y torcido: derecho, los lados seguían la cuadrícula del ruido y salían nubes cuadradas
  texture(masa,vec3(p.x/(f*4.1),.37+vida*.02,p.y/(f*4.1))).a*.72+texture(masa,vec3(p.y/(f*1.5)+.3,.71,p.x/(f*1.5))).a*.28;}
 // c: base, techo, umbral, tipo (0 copa, 1 capa). r: tamaño, densidad, mordida, cubre
 float nube(vec3 w,vec4 c,vec4 r,float fino){float h=(w.y-c.x)/(c.y-c.x);if(h<0.||h>1.)return 0.;float hb=(w.y-c.x)/min(c.y-c.x,1.3),rd=min(r.x,4.5);          // hb: lo mismo pero en km para la base: si fuera porcentaje, a una tormenta de 12 km le colgarían hilachas de 2
 vec2 p=w.xz-deriva;float s=sitio(p,r.x),m=(s-c.z)/max(.02,.72-c.z);if(c.w<.5&&r.x<10.)m+=(texture(masa,vec3(p.x,2.1*r.x,p.y)/(r.x*10.)).a-.5)*1.7;if(m<-.35)return 0.;          // por grupos, con pedazos de cielo libre: repartidas parejo se veían como una banda
 
  vec3 q=vec3(p.x,w.y*1.15+vida*.05,p.y)/(r.x*1.25);float b=texture(masa,q).r,d;
  if(c.w<.5){          // cúmulo: base plana, y hacia arriba se va cerrando en copas; la gorda sube más. La de tormenta se abre arriba en yunque
   float yu=step(10.,r.x)*smoothstep(.66,.86,h);m+=yu*.42;b=mix(b,.6,yu*.6);
   float to=texture(masa,vec3(p.x,.23*r.x,p.y)/(r.x*1.7)).g*.65+texture(masa,vec3(p.x,.6*r.x,p.y)/(r.x*.8)).g*.35,tope=mix(.26,1.,smoothstep(0.,.8,m))*clamp(.74+(to-.45)*3.4,.4,1.08),k=h/mix(tope,1.,yu);d=m*1.45+(b-.5)*mix(.55,1.25,smoothstep(0.,.45,m))-k*k*.78*(1.-yu*.85)-.08-smoothstep(mix(.72,.9,yu),1.,h)*.9;float pa=texture(masa,vec3(p.x,0.,p.y)/(rd*.95)).g*.6+texture(masa,vec3(p.x,.4*rd,p.y)/(rd*.34)).g*.4;d*=smoothstep(0.,.1,hb-clamp(.11+(.45-pa)*1.1,0.,.28)*(1.-.5*smoothstep(.3,.9,m)));}
  else if(c.w<.9){     // altocúmulo: montones de bolitas en hileras, por manchas (así sale en las fotos)
   float k=abs(h-.4)/.6,ce=texture(masa,vec3(p.x,w.y*1.3+vida*.05,p.y)/(r.x*.42)).g,on=sin(6.283*(dot(p,vec2(.78,.62))/(r.x*.17)+texture(masa,vec3(p.x,.6,p.y)/(r.x*2.6)).a*7.));
   float vel=smoothstep(.36,.66,texture(masa,vec3(p.x,.45*r.x*6.,p.y)/(r.x*6.)).a);d=min(m*.95,.24)+(ce-.52)*1.35+on*.2-k*k*.5-.02-(1.-vel)*.3;r.y*=.3+.7*vel;}
  else{float k=abs(h-.38)/.62;d=m*1.1*step(r.w,.96)+step(.96,r.w)*.9+(b-.5)*(r.w>.96?.5:1.)-k*k*.75;}
  if(d<=0.)return 0.;
  if(fino>0.){vec3 e=vec3(p.x,w.y,p.y);float g=texture(masa,e/(rd*.9)+.6).g*.45+texture(masa,e/(rd*.3)).g*.33+texture(masa,e/(rd*.11)+.3).g*.22;g=clamp((g-.45)*4.6+.5,0.,1.);          // tres tamaños mezclados casi se cancelan (±.06): sin estirarlo la nube queda lisa como yeso
  g=mix(g,1.-g,smoothstep(.22,0.,hb)*.6);d-=(1.-g)*r.z*(1.25-smoothstep(0.,1.1,d))*fino;if(fino>1.01)d-=(fino-1.)*(1.-texture(masa,e/(rd*.045)).g)*r.z*.32*(1.-smoothstep(0.,.35,d));}
  // la orilla no es igual en toda la nube: por partes se deshace y por partes es nítida (comparado con fotos)
  float sv=fino>0.?mix(.62,2.5,smoothstep(.36,.64,texture(masa,vec3(p.y,w.y*1.4,p.x)/(rd*2.6)).a+(h-.5)*.16)):2.4;d=clamp(d*(c.w>.6&&c.w<.9?sv*.6:sv),0.,1.);return d*d*(3.-2.*d)*r.y;}
 float cruza(float H,float y0,float dy){float a=dy*dy+2.*(H-y0)/${RT}.;return a<0.?-1.:${RT}.*(sqrt(a)-dy);}          // a cuántos km corta el rayo esa altura, con la Tierra redonda
 // Cuánto se ve a través, desde el ojo hasta un punto: así el avión se pierde de a poco al entrar en una nube
 float deja(vec3 o,vec3 w){vec3 d=w-o;float L=length(d);d/=L;float t=0.;for(int i=0;i<4;i++){if(float(i)>=nCapas)break;vec4 c=capa[i];float a=max(0.,cruza(c.x,o.y,d.y)),b=min(L,cruza(c.y,o.y,d.y));if(b<=a)continue;float s=(b-a)/22.;for(int j=0;j<22;j++){vec3 q=o+d*(a+(float(j)+.5)*s);q.y+=dot(q.xz-o.xz,q.xz-o.xz)/${2 * RT}.;t+=nube(q,c,trae[i],1.)*s;}}return exp(-t);}`;

/* El domo. Cada punto camina su rayo por las capas; en cada paso mira cuánta nube hay hacia el sol. La luz rebota muchas veces
   adentro: se imita sumando tres veces la misma cuenta, cada una menos tapada y más pareja. Por eso las copas son blancas, la
   orilla contra el sol se prende y la panza es gris y no negra */
const DOMO = `varying vec2 u;uniform vec3 ojoD,lSol,lCie,lPis;uniform vec2 cual,punta;uniform float pasos,pase,parte,fina;
 float hg(float c,float g){return (1.-g*g)/pow(1.+g*g-2.*g*c,1.5);}
 vec2 alD(vec3 e){float el=asin(clamp(e.y,-1.,1.))*57.29578;return vec2(fract(atan(e.x,-e.z)/6.28318+1.),pow(max(0.,el+1.)/91.,.8));}
 vec3 delD(vec2 v){float a=v.x*6.28318,el=(pow(v.y,1.25)*91.-1.)*.0174533;return vec3(sin(a)*cos(el),sin(el),-cos(a)*cos(el));}
 void main(){vec3 d=delD(cual+u*tam+punta);if(d.y<-.012){gl_FragColor=vec4(0.);return;}vec4 ca[4];float le[4];for(int i=0;i<4;i++){ca[i]=vec4(0.);le[i]=-1.;}float co=dot(d,sol),j=fract(52.9829*fract(dot(mod(pase,2.)<.5?gl_FragCoord.xy:gl_FragCoord.yx*vec2(1.,-1.)+pase*5.3,vec2(.06711,.00584)))+pase*.618);
  float f0=mix(hg(co,.62),hg(co,-.25),.35),f1=mix(hg(co,.34),hg(co,-.12),.4),f2=mix(hg(co,.14),1.,.4);
  for(int i=0;i<4;i++){if(float(i)>=nCapas)break;float T=1.,Lm=0.,pm=0.;vec3 c=vec3(0.);vec4 k=capa[i],r=trae[i];float a=cruza(k.x,ojoD.y,d.y),b=cruza(k.y,ojoD.y,d.y);if(a<0.)a=0.;b=min(b,120.);if(b<=a)continue;
   float s=min(max((b-a)/(pasos*1.5),r.x*.02),r.x*.05+a*.012),sf=clamp(r.x*.0045,.004,.07)+a*.0012,t=a+s*j,gr=k.y-k.x,va=0.,tv=a;sf=min(sf,s)*fina;bool den=false;float fi=1.+smoothstep(26.,9.,a);          // poco a poco: cortado de golpe a 14 km se veía una raya en el cielo
  
   for(int m=0;m<220;m++){if(t>=b||T<.02)break;vec3 p=ojoD+d*t;float al=dot(d.xz,d.xz)*t*t/${2 * RT}.;p.y+=al;float de=nube(p,k,r,fi);if(!den&&de>.001){den=true;va=0.;t=max(t-s,tv)+sf*j;continue;}float ds=den?(sf+max(0.,t-a)*.0022*fina)*(1.+1.6*smoothstep(.5,.1,T)):s;          // lejos un pixel ya cubre decenas de metros, y lo que queda tapado casi no se ve: pasos más largos

    if(de>.001){bool ca1=T*de*ds>.004;float ta=0.,an=0.;for(int q=0;q<6;q++){if(!ca1&&q>3)break;if(ta>60.)break;float h=gr*.03*pow(2.05,float(q));vec3 pl=p+sol*(an+h*(.4+.2*j));ta+=nube(pl,k,r,q<3?1.:0.)*h;an+=h;}
     float h=clamp((p.y-k.x)/gr,0.,1.),ab=1.-exp(-de*ds);ta*=.62;
     vec3 lu=lSol*(exp(-ta)*f0*.5+exp(-ta*.28)*f1*.3+exp(-ta*.07)*f2*.24)*(1.-.45*exp(-de*.06-ta*2.)*step(0.,co+.2)*.6);
     float ar=exp(-nube(p+vec3(0.,gr*.07,0.),k,r,1.)*gr*.03)*.55+exp(-nube(p+vec3(0.,gr*.22,0.),k,r,0.)*gr*.045)*.45,aj=exp(-nube(p-vec3(0.,gr*.06,0.),k,r,1.)*gr*.035);lu+=lCie*(mix(.3,.5,h)+.75*ar*mix(.5,1.,h))+lPis*(1.-h*.7)*(.15+.6*aj);
     // la panza no es pareja: más oscura donde la nube es gorda, y con ondas grandes
     float go=smoothstep(.05,1.,(sitio(p.xz-deriva,r.x)-k.z)/max(.02,.72-k.z)),on=texture(masa,vec3(p.x-deriva.x,.2*r.x,p.z-deriva.y)/(r.x*1.1)).g*.6+texture(masa,vec3(p.x-deriva.x,.7*r.x,p.z-deriva.y)/(r.x*.4)).g*.4;lu*=mix(1.,clamp(1.12-.42*go+(on-.55)*1.1,r.x>10.?.3:.45,1.25),pow(1.-h,1.5)*(1.-.5*step(.96,r.w)));
     c+=T*ab*lu;Lm+=T*ab*t;pm+=T*ab;T*=1.-ab;va=0.;}else if(den){va+=1.;if(va>10.)den=false;}
    tv=t+ds*.5;t+=ds;}
   float A=1.-T;if(A<.003)continue;c/=A;Lm/=max(pm,1e-4);vec3 g=pow(max(c,0.),vec3(1./2.2));g=niebla(g,d,Lm,ojoD.y+d.y*Lm);if(k.w>.6&&k.w<.9)A*=.4;          // al usuario le chocan los puntitos blancos del altocúmulo: apenas un velo
   A*=mix(1.-smoothstep(84.,119.,Lm),1.-.94*smoothstep(14.,62.,Lm),step(r.x,10.));ca[i]=vec4(aces_(g)*A,A);le[i]=Lm;}
  vec4 o=vec4(0.);for(int v=0;v<4;v++){int q=0;float l=-1.;for(int i=0;i<4;i++)if(le[i]>l){l=le[i];q=i;}if(l<0.)break;o=ca[q]+o*(1.-ca[q].a);le[q]=-1.;}gl_FragColor=o*parte;}`;

function crear({ T, U, CIELO, ACES, mundo, render, ancho, pasadas, ligero }) {
  /* Idea del usuario (2027-01-01): quien mira no se mueve y la escena dura un par de minutos, así que el cielo se calcula una vez y queda como
     una foto. Antes se rehacía cada 26 segundos y en el iPad nunca acababa: ahí se iba más de la mitad de los fps. El viento la corre (mover una
     imagen no cuesta) y solo se hace otra si ya la corrió mucho: DERIVA, en km.
     ligero (el iPad): un domo más grande de una pasada y, cuando está listo, ninguna lente más: con zoom lo que se mira es el avión */
  const DERIVA = 2.5;
  const PA = pasadas || 4, W = ancho || 4096, H = W / 4, CH = ligero ? 1024 : W / 2, TE = 64;          // 8192 no se alcanzaba a notar: lo que se mira lo hace la lente, y costaba 20 s de espera
  const v4 = () => Array.from({ length: 4 }, () => new T.Vector4()), u = { masa: { value: null }, capa: { value: v4() }, trae: { value: v4() }, deriva: { value: new T.Vector2() }, nCapas: { value: 0 }, vida: { value: 0 } };
  const yo = { uniforms: u, NUBE, lista: false, hechos: 0, va: true, mapa: null, zona: { value: new T.Vector4(0, 0, 1 / 80, 0) }, media: 0, hasta: 0, ms: 0 };
  const pantalla = (fs, un) => { const e = new T.Scene(), m = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({ depthTest: false, depthWrite: false, uniforms: un, vertexShader: 'varying vec2 u;void main(){u=uv;gl_Position=vec4(position.xy,0.,1.);}', fragmentShader: fs })); m.frustumCulled = false; e.add(m); return { e, m: m.material }; }, CA = new T.Camera();
  const op = (w, h, x) => Object.assign(new T.WebGLRenderTarget(w, h, { depthBuffer: false, stencilBuffer: false, generateMipmaps: false, minFilter: T.LinearFilter, magFilter: T.LinearFilter, wrapS: T.RepeatWrapping, ...x }));
  // `v`: qué rectángulo se pinta; con null, todo
  const pintar = (p, rt, v) => { const antes = render.getRenderTarget(), ac = render.autoClear; render.autoClear = false; rt.scissorTest = !!v; if (v) { rt.viewport.set(...v); rt.scissor.set(...v); } else { rt.viewport.set(0, 0, rt.width, rt.height); } render.setRenderTarget(rt); render.render(p.e, CA); render.setRenderTarget(antes); render.autoClear = ac; };

  // ---- La masa, una rebanada a la vez, en una hoja de 16×8 rebanadas; después pasa a un cubo
  const N = 128, hoja = op(N * 16, N * 8), pM = pantalla(MASA, { z: { value: 0 } }); let reb = 0;
  const amasar = n => { for (; n-- && reb < N; reb++) { pM.m.uniforms.z.value = (reb + .5) / N; pintar(pM, hoja, [(reb % 16) * N, (reb >> 4) * N, N, N]); } if (reb < N) return; const fila = new Uint8Array(N * 16 * N * 8 * 4), d = new Uint8Array(N * N * N * 4); render.readRenderTargetPixels(hoja, 0, 0, N * 16, N * 8, fila);
    for (let z = 0; z < N; z++) for (let y = 0; y < N; y++) { const o = (((z >> 4) * N + y) * N * 16 + (z % 16) * N) * 4; d.set(fila.subarray(o, o + N * 4), (z * N + y) * N * 4); } const t = new T.DataTexture3D(d, N, N, N); t.format = T.RGBAFormat; t.type = T.UnsignedByteType; t.minFilter = t.magFilter = T.LinearFilter; t.wrapS = t.wrapT = t.wrapR = T.RepeatWrapping; t.unpackAlignment = 1; t.needsUpdate = true; u.masa.value = t; hoja.dispose(); yo.masa = d; };
  // Dónde hay nube, en el PC: para saber qué umbral deja tapado justo lo que dice el METAR (FEW, SCT, BKN)
  const A = (x, y, z, ch = 3) => { const e = v => { v = (v - Math.floor(v)) * N - .5; const i = Math.floor(v); return [(i + N) % N, (i + 1) % N, v - i]; }, [x0, x1, a] = e(x), [y0, , b] = e(y), [z0, z1, c] = e(z), g = (i, j, k) => yo.masa[((k * N + j) * N + i) * 4 + ch] / 255; void b; return (g(x0, y0, z0) * (1 - a) + g(x1, y0, z0) * a) * (1 - c) + (g(x0, y0, z1) * (1 - a) + g(x1, y0, z1) * a) * c; };
  const umbral = (f, cubre) => { const l = []; for (let i = 0; i < 48; i++) for (let j = 0; j < 48; j++) { const x0 = i * f * .31, y0 = j * f * .31, a = .819 * x0 - .574 * y0, b = .574 * x0 + .819 * y0, e = [b / (f * 2.3), .13 / 2.3, a / (f * 2.3)], x = a + (A(...e, 0) - .5) * f * .42, y = b + (A(...e) - .5) * f * .42; l.push(A(x / (f * 4.1), .37, y / (f * 4.1)) * .72 + A(y / (f * 1.5) + .3, .71, x / (f * 1.5)) * .28); } l.sort((a, b) => b - a); return l[Math.min(l.length - 1, Math.floor(cubre * l.length))]; };

  // ---- Los domos: uno chico que sale de una vez y dos grandes que se turnan
  const un = Object.assign({ ojoD: { value: new T.Vector3() }, lSol: { value: new T.Vector3() }, lCie: { value: new T.Vector3() }, lPis: { value: new T.Vector3() }, cual: { value: new T.Vector2() }, tam: { value: new T.Vector2(1, 1) }, pasos: { value: 64 }, punta: { value: new T.Vector2() }, pase: { value: 0 }, parte: { value: 1 }, fina: { value: 1 } }, U, u, { deriva: { value: new T.Vector2() }, vida: { value: 0 } });
  const pD = pantalla('uniform vec2 tam;' + ACES + CIELO + NUBE + DOMO, un), domos = [op(CH, CH / 4), op(W, H), op(W, H)].map(rt => ({ rt, lleno: false, corrido: new T.Vector2(), nace: 0 }));
  // La lente: el pedazo que se está mirando, a la resolución de la pantalla. Son dos que se turnan; sin ella, con zoom se veían los cuadritos del domo
  let LW = 64, LH = 64; const lentes = [op(LW, LH, { wrapS: T.ClampToEdgeWrapping }), op(LW, LH, { wrapS: T.ClampToEdgeWrapping })].map(rt => ({ rt, lente: true, corrido: new T.Vector2() })), le_ = { lnA: { value: lentes[0].rt.texture }, lnB: { value: lentes[1].rt.texture }, lnRa: { value: new T.Vector4(0, 0, 1, 1) }, lnRb: { value: new T.Vector4(0, 0, 1, 1) }, lnKa: { value: 0 }, lnKb: { value: 0 }, lnCa: { value: new T.Vector2() }, lnCb: { value: new T.Vector2() }, lnPx: { value: new T.Vector2(1, 1) }, lnE: { value: new T.Vector2(1, 1) } };
  const dom = { dmA: { value: domos[0].rt.texture }, dmB: { value: domos[0].rt.texture }, dmK: { value: 0 }, dmCa: { value: new T.Vector2() }, dmCb: { value: new T.Vector2() }, dmAlza: { value: 1 }, dmAlzo: { value: 1 }, dmHay: { value: 0 }, dmSe: { value: 0 } };
  // Para mover la imagen con el viento: se busca qué punto de la capa se ve en esa dirección y dónde estaba cuando se hizo
  const LEER = `uniform sampler2D dmA,dmB;uniform float dmK,dmAlza,dmAlzo,dmHay;uniform vec2 dmCa,dmCb;
   vec2 dmUv(vec2 p,float y){float el=atan(y,length(p))*57.29578;return vec2(fract(atan(p.x,-p.y)/6.28318+1.),pow(max(0.,el+1.)/91.,.8));}
   vec4 domo(vec3 e){if(dmHay<.5||e.y<-.015)return vec4(0.);float a=e.y*e.y+2.*dmAlza/${RT}.,t=${RT}.*(sqrt(a)-e.y);vec2 p=e.xz*t,q0=e.xz*(${RT}.*(sqrt(e.y*e.y+2.*dmAlzo/${RT}.)-e.y))-dmCa,q1=p-dmCb;float y0=dmAlzo-dot(q0,q0)/${2 * RT}.,y1=dmAlza-dot(q1,q1)/${2 * RT}.;return mix(texture2D(dmA,dmUv(q0,y0)),texture2D(dmB,dmUv(q1,y1)),dmK);}`;
  const M = new T.Mesh(new T.SphereGeometry(1, 64, 40), new T.ShaderMaterial({ side: T.BackSide, depthWrite: false, transparent: true, blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneMinusSrcAlphaFactor, uniforms: Object.assign({ ruido: U.ruido }, dom, le_), vertexShader: 'varying vec3 d;void main(){d=position;gl_Position=projectionMatrix*viewMatrix*vec4(position+cameraPosition,1.);gl_Position.z=gl_Position.w*.999999;}', fragmentShader: LEER + `uniform sampler2D lnA,lnB;uniform vec4 lnRa,lnRb;uniform float lnKa,lnKb;uniform vec2 lnCa,lnCb;
   float enL(vec3 e,vec2 co,vec4 r,out vec2 q){float a=e.y*e.y+2.*dmAlza/${RT}.;vec2 p=e.xz*(${RT}.*(sqrt(a)-e.y))-co,v=dmUv(p,dmAlza-dot(p,p)/${2 * RT}.);q=vec2(fract(v.x-r.x)/r.z,(v.y-r.y)/r.w);vec2 b=smoothstep(vec2(0.),vec2(.04),q)*smoothstep(vec2(1.),vec2(.96),q);return b.x*max(b.y,step(r.y,.001)*step(q.y,.5)*step(0.,q.y));}
   uniform vec2 lnPx,lnE;vec4 li(sampler2D m,vec2 q,float e){vec2 x=lnPx*.8;q=min(q*e,vec2(e)-lnPx*1.5);return (texture2D(m,q+x*vec2(1.,.4))+texture2D(m,q+x*vec2(-.4,1.))+texture2D(m,q+x*vec2(-1.,-.4))+texture2D(m,q+x*vec2(.4,-1.)))*.25;}
   varying vec3 d;uniform sampler2D ruido;uniform float dmSe;vec4 fondo(vec3 e);
   /* Con mucho zoom se veían como humo: la nube está hecha para verse entera y de cerca no hay más que mostrar. Aquí se le ponen los
      grumos que faltan: corren un poco el sitio donde se mira y le comen la orilla. Van pegados a la nube, no a la pantalla */
   float gr(vec2 x){return texture2DLodEXT(ruido,x,0.).r-.47;}
   void main(){vec3 e=normalize(d);vec2 q;float zo=smoothstep(.55,.12,length(fwidth(e))*${(W / 6.2832).toFixed(1)}*${(5120 / W).toFixed(3)}),gf=0.;vec3 e0=e;
   if(zo>0.&&dmHay>.5&&e.y>-.01){float a=e.y*e.y+2.*dmAlza/${RT}.;vec2 p=e.xz*(${RT}.*(sqrt(a)-e.y))-dmCb,v=dmUv(p,dmAlza-dot(p,p)/${2 * RT}.);v=vec2(v.x*360.*max(.2,sqrt(1.-e.y*e.y)),pow(v.y,1.25)*91.);
    float a1=gr(v*.16),a2=gr(v*.16+.37),b1=gr(v*.47+.11),b2=gr(v*.47+.63),c1=gr(v*1.5+.21),c2=gr(v*4.3+.55);gf=(b1*1.1+c1*.9+c2*.55)*zo;
    vec3 x=normalize(vec3(-e.z,0.,e.x)+1e-5),y=cross(e,x);e=normalize(e+(x*(a1*.5+b1*.32+c1*.12)+y*(a2*.5+b2*.32+c2*.08))*.017*zo);}
   vec4 o=fondo(e);if(dmHay>.5&&e.y>-.015){if(lnKa>0.){float w=enL(e,lnCa,lnRa,q)*lnKa;if(w>0.)o=mix(o,li(lnA,q,lnE.x),w);}if(lnKb>0.){float w=enL(e,lnCb,lnRb,q)*lnKb;if(w>0.)o=mix(o,li(lnB,q,lnE.y),w);}}if(zo>0.&&o.a>.002){float al=o.a,or=4.*al*(1.-al),n=clamp(al+gf*or*.75,0.,1.);o.rgb*=n/al*(1.+gf*.16*al);o.a=n;}gl_FragColor=o*dmSe;}
   vec4 fondo(vec3 e){float px=length(fwidth(e))*${(W / 6.2832).toFixed(1)},k=smoothstep(.95,.5,px);if(k<=0.)return domo(e);          // con zoom se ve el grano de la cuenta: se promedia con los vecinos
   vec3 a=normalize(vec3(-e.z,0.,e.x)+1e-5)*${(6.2832 / W * .8).toFixed(7)}*k,b=cross(e,a);return (domo(e+a+b*.4)+domo(e-a*.4+b)+domo(e-a-b*.4)+domo(e+a*.4-b))*.25;}` })); M.frustumCulled = false; M.renderOrder = 5.5;          // después de los cirros, que van más arriba
  mundo.add(M); yo.malla = M; yo.LEER = LEER; Object.assign(u, dom);

  // ---- La sombra en el suelo, en el mismo mapa que lee paisaje2.js
  const sm = op(512, 512, { wrapS: T.ClampToEdgeWrapping }), pS = pantalla(CIELO + NUBE + `varying vec2 u;uniform vec2 cen;void main(){vec3 o=vec3(cen.x+(u.x-.5)*80.,piso,cen.y+(u.y-.5)*80.),d=normalize(vec3(sol.x,max(sol.y,.16),sol.z));float t=0.;for(int i=0;i<4;i++){if(float(i)>=nCapas)break;vec4 c=capa[i];float a=max(0.,(c.x-piso)/d.y),s=(c.y-c.x)/d.y/14.;for(int j=0;j<14;j++)t+=nube(o+d*(a+(float(j)+.5)*s),c,trae[i],0.)*s;}gl_FragColor=vec4(vec3((1.-exp(-t*.5))*.94),1.);}`, Object.assign({ cen: { value: new T.Vector2() } }, U, un)); yo.mapa = sm.texture;

  let clave = '', capas = [], ojo = new T.Vector3(), cola = [], haciendo = null, turno = 1, hizo = -1e9, mueve = new T.Vector2(), cenS = new T.Vector2(), derS = new T.Vector2(), sombraHecha = false, mira = 0, espera = null, carga = 12, normal = 17, pasado = 0, aviso = null, apura = true; const gl = render.getContext();
  const poner = l => { capas = l.filter(c => TIPO[c.g]).slice(0, 4); capas.forEach((c, i) => { const t = TIPO[c.g], techo = Math.max(c.base + .2, GROSOR[c.g] ? c.base + GROSOR[c.g] : c.techo), cubre = lim(c.cubre, 0, 1); u.capa.value[i].set(c.base, techo, cubre > .96 ? 0 : umbral(t.f, t.p === .75 ? cubre * .8 : t.p ? cubre * .95 : cubre * .8 + .03), t.p); u.trae.value[i].set(t.f, t.d, t.r, cubre); }); u.nCapas.value = capas.length; const g = capas.reduce((m, c) => (!m || c.cubre > m.cubre ? c : m), null); yo.gris = 1 - .5 * capas.reduce((m, c) => Math.max(m, c.g === 'cb' ? .5 + c.cubre * .5 : c.g === 'ns' ? .7 : 0), 0);          // debajo de una tormenta todo es más oscuro
    yo.ref = g ? g.base + (GROSOR[g.g] || .5) * .3 : 3; yo.media = capas.reduce((m, c) => Math.max(m, c.cubre * (TIPO[c.g].p ? .8 : .45)), 0); yo.hasta = capas.reduce((m, c) => Math.max(m, c.base + .15), 0); };
  const TODO = new T.Vector4(0, 0, 1, 1), alV = el => Math.pow(Math.max(0, el + 1) / 91, .8);
  /* Qué pedazo cubre la lente: lo que se ve y la mitad más a cada lado, corrido hacia donde va girando la cámara. Devuelve null si
     la que hay todavía sirve */
  let turnoL = 0, viL = null, azA = 0, elA = 0, giA = 0, giE = 0;
  const encuadre = (vi, az, dt, ya_) => { let da = az - azA; da -= Math.round(da); if (dt > 0) { const f = Math.min(1, dt * 3); giA += (lim(da / dt, -.2, .2) - giA) * f; giE += (lim((vi.pit - elA) / dt, -30, 30) - giE) * f; } azA = az; elA = vi.pit;
    const cs = Math.max(.25, Math.cos(vi.pit / 57.3)), hw = vi.fov * vi.asp / 360 / cs, sirve = L => { if (!L || !L.hecha || L.clave !== clave || L.e < 1 || Math.hypot(mueve.x - L.corrido.x, mueve.y - L.corrido.y) > DERIVA * .25) return false; let x = az - L.az; x -= Math.round(x); return Math.abs(x) + Math.min(hw * .5, L.r.z * .5 - .2) < L.r.z * .5 && (vi.pit + vi.fov / 2 < L.el1 || L.el1 >= 90) && (vi.pit - vi.fov / 2 > L.el0 || L.el0 <= -1) && hw > L.hw * .55; };
    if (sirve(viL)) return null; const gz = Math.min(.9, hw * 1.7), a0 = az + lim(giA * 1.2, -hw * .3, hw * .3), ec = vi.pit + lim(giE * 1.2, -vi.fov * .3, vi.fov * .3), e0 = Math.max(-1, ec - vi.fov * .85), e1 = Math.min(90, ec + vi.fov * .85); if (e1 < e0 + 1 || (e1 >= 90 && gz * W > Math.min(3072, vi.alto * vi.asp * 1.7) * 1.1)) return null;          // casi derecho arriba se ve la vuelta entera: ahí el domo ya es más fino que la lente, y la lente se rehacía sin parar
    return { r: new T.Vector4(((a0 - gz / 2) % 1 + 1) % 1, alV(e0), gz, alV(e1) - alV(e0)), az: a0, el0: e0, el1: e1, hw }; };
  const lente = (L, vi) => { const D = lentes[turnoL]; (turnoL ? le_.lnKb : le_.lnKa).value = 0; Object.assign(D, L, { hecha: false, clave });
    // Del tamaño de la pantalla, no más. La primera va a la mitad y de una pasada, para que haya nubes de una vez; enseguida viene la buena encima
    { const w = Math.min(3072, Math.ceil(vi.alto * vi.asp * 1.7 / TE) * TE), h = Math.min(2048, Math.ceil(vi.alto * 1.7 / TE) * TE); if (Math.abs(w - LW) > LW * .1 || Math.abs(h - LH) > LH * .1) { LW = w; LH = h; le_.lnPx.value.set(1 / w, 1 / h); } if (D.rt.width !== LW || D.rt.height !== LH) D.rt.setSize(LW, LH); }
    const rapida = !(viL && viL.clave === clave); if (!rapida) carga = Math.min(carga, 3); D.e = rapida ? .5 : 1; le_.lnE.value[turnoL ? 'y' : 'x'] = D.e; D.corrido.copy(mueve); const n = rapida ? 1 : PA; const H1 = { D, cual: 3, n, l: [] }; un.deriva.value.copy(u.deriva.value); un.vida.value = u.vida.value; for (let k = n; k--;) for (let y = 0; y < LH * D.e; y += TE) for (let x = 0; x < LW * D.e; x += TE) H1.l.push([x, y, TE, TE, k]); if (haciendo && haciendo.cual && haciendo.cual < 3) { espera = haciendo; espera.der = espera.der || [espera.dx, espera.dy, espera.vida]; } haciendo = H1; };
  const empezar = (cual, ya) => { yo.cielos = (yo.cielos || 0) + (cual ? 1 : 0); const D = domos[cual], g = D.rt.width, te = TE; haciendo = { D, cual, l: [] }; D.corrido.copy(mueve); D.alza = Math.max(.05, yo.ref - ojo.y); espera = null; haciendo.dx = u.deriva.value.x; haciendo.dy = u.deriva.value.y; haciendo.vida = u.vida.value; un.deriva.value.copy(u.deriva.value); un.vida.value = u.vida.value; const n = cual ? (ligero ? 1 : Math.min(3, PA)) : 1; haciendo.n = n; for (let y = 0; y < D.rt.height; y += te) for (let x = 0; x < g; x += te) for (let k = 0; k < n; k++) haciendo.l.push([x, y, te, te, k]);
    // Lo que se está mirando va de primero. Se ordena una vez (de atrás para adelante, porque se saca del final)
    const le = q => { let x = Math.abs((q[0] + te / 2) / g - mira); x = Math.min(x, 1 - x); return x + q[1] / D.rt.height * .08 + q[4] * 1e-6; }; haciendo.l.forEach(q => { q[5] = le(q); }); haciendo.l.sort((a, b) => b[5] - a[5]); hizo = ya; };
  /* Una vez por cuadro. `l`: las capas; `p`: dónde está el ojo; `vi`: viento (km/s); `az`: para dónde mira (0 a 1), lo que se ve se
     hace primero; `luz`: si cambia, se vuelve a hacer todo */
  // En vivo el clima llega cada dos segundos con cambios mínimos, y cada uno hacía empezar el cielo de cero: solo cuenta si de verdad cambió
  /* Si ya hay un cielo terminado y cambia el clima o la luz, ese se queda puesto mientras se hace el otro, y se mezclan. Antes se botaba y
     salía uno borroso de emergencia: las nubes desaparecían y volvían de golpe (2027-01-01) */
  let cambia = false, capasV = []; const casi = (a, b) => a.length === b.length && a.every((c, i) => c.g === b[i].g && Math.abs(c.cubre - b[i].cubre) < .09 && Math.abs(c.base - b[i].base) < .2 && Math.abs(c.techo - b[i].techo) < .5);
  yo.paso = (l, p, dt, v, az, luz, ya, rapido, vi) => { if (casi(l, capasV)) l = capasV; else capasV = l; yo.cielos = yo.cielos || 0; M.visible = yo.va; mira = az; if (!yo.va) return; if (!u.masa.value) { amasar(rapido ? 32 : 8); return; }
    mueve.x += v.x * dt; mueve.y += v.z * dt; u.deriva.value.x += v.x * dt; u.deriva.value.y += v.z * dt;
    const k = l.map(c => [c.g, c.cubre, c.base.toFixed(2), c.techo.toFixed(2)]).join() + '|' + luz + '|' + Math.round(p.x * 20) + ',' + Math.round(p.z * 20);
    if (k !== clave && !(cambia && haciendo && l.some(c => TIPO[c.g]))) { const lejos = ojo.distanceTo(p) > 3, suave = yo.lista && !lejos && !rapido && dom.dmHay.value > 0 && l.some(c => TIPO[c.g]); clave = k; poner(l); ojo.copy(p); u.vida.value += lejos ? .37 : 0;
      if (suave) { cambia = true; empezar(turno, ya); }
      else if (!capas.length && !lejos) { cambia = false; haciendo = espera = null; }          // se acabaron las nubes: lo que se ve se queda quieto y se desvanece entero (la lente también)
      else { cambia = false; sombraHecha = false; le_.lnKa.value = le_.lnKb.value = 0; viL = null; apura = true; if (lejos) { dom.dmHay.value = dom.dmSe.value = 0; } if (capas.length) empezar(0, ya); else haciendo = null; } }
    { const va = capas.length && dom.dmHay.value ? 1 : 0, q = dom.dmSe; q.value = rapido ? va : q.value + lim(va - q.value, -dt / 2.5, dt / 1.2); }
    if (!capas.length) { yo.lista = false; if (dom.dmSe.value <= 0) { dom.dmHay.value = le_.lnKa.value = le_.lnKb.value = 0; viL = null; sombraHecha = false; } return; }
    if (!(cambia && haciendo && haciendo.tono)) { if (haciendo) haciendo.tono = true; /* con un cielo a medio hacer la luz no cambia: saldrían cuadros de otro color */ const s = U.cSol.value, c = U.cAmb.value, a = U.cAlto.value, o = U.cHor.value, li = x => Math.pow(Math.max(0, x), 2.2), bajo = lim(1 - Math.abs(U.sol.value.y - .03) / .22, 0, 1); un.lSol.value.set(li(s.x), li(s.y), li(s.z)).multiplyScalar((yo.sol || 1.3) * yo.gris * (1 + 1.1 * bajo)); un.lSol.value.y *= 1 - .22 * bajo; un.lSol.value.z *= 1 - .45 * bajo; un.lCie.value.set(li(c.x * .9 + a.x * .3 + o.x * .22), li(c.y * .9 + a.y * .3 + o.y * .22), li(c.z * .9 + a.z * .3 + o.z * .22)).multiplyScalar((yo.cie || .58) * yo.gris * (1 - .25 * bajo)); { const q = un.lCie.value, g = q.x * .3 + q.y * .5 + q.z * .2; q.lerp(new T.Vector3(g * 1.01, g, g * 1.04), .5 * (1 - bajo * .6)); } un.lPis.value.set(.3, .3, .24).multiplyScalar(li(c.y + s.y * Math.max(0, U.sol.value.y)) * .5); { const k = U.noche.value * (U.conta ? U.conta.value : 0); un.lPis.value.x += .07 * k; un.lPis.value.y += .05 * k; un.lPis.value.z += .032 * k; un.lCie.value.x += .012 * k; un.lCie.value.y += .0095 * k; un.lCie.value.z += .0075 * k; }          // de noche, sobre una ciudad, las nubes se ven más claras que el cielo: las alumbra por debajo
    }
    un.ojoD.value.copy(ojo);
    if (vi && dom.dmHay.value && !cambia && !(ligero && yo.lista && dom.dmK.value >= 1 && yo.ultimo) && (!haciendo || (haciendo.cual && haciendo.cual < 3))) { const L = encuadre(vi, az, dt, ya); if (L) lente(L, vi); }
    if (!haciendo && espera) { haciendo = espera; espera = null; un.deriva.value.set(haciendo.dx, haciendo.dy); un.vida.value = haciendo.vida; }
    if (!haciendo && domos[3 - turno] && Math.hypot(mueve.x - domos[3 - turno].corrido.x, mueve.y - domos[3 - turno].corrido.y) > DERIVA) { u.vida.value += .012; empezar(turno, ya); }
    if (haciendo) { const H1 = haciendo, D = H1.D; /* Hay pedazos de cielo que cuestan cien veces más que otros (una tormenta al ras del horizonte): con cuadritos fijos salían
         tirones de medio segundo. El freno mira cuánto duró el cuadro anterior: si se pasó, la mitad; si sobró, un poco más */
      const aq = performance.now(), du = aq - pasado; pasado = aq; if (du < 200) normal = Math.min(normal * 1.01, Math.max(5, du)); const urge = apura, listo_ = !aviso || gl.getSyncParameter(aviso, gl.SYNC_STATUS) === gl.SIGNALED; if (listo_ && aviso) { gl.deleteSync(aviso); aviso = null; } const pesa = du > (urge ? 30 : Math.max(11, normal * 1.35)); carga = !listo_ || pesa ? Math.max(1, carga * (pesa ? .5 : urge ? 1 : .9)) : Math.min(urge ? 160 : 24, carga * (urge ? 1.25 : 1.05) + .2);          // mientras no hay nubes nítidas se le puede pedir más a la tarjeta: nadie ve un cuadro de 30 ms en un cielo que apenas está apareciendo
      yo.carga = carga;
      for (let n = rapido ? 220 : listo_ || urge ? Math.floor(carga) : 0; n-- > 0 && H1.l.length;) { const q = H1.l.pop(); const r = D.lente ? D.r : TODO, pw = r.z / D.rt.width / (D.e || 1), ph = r.w / D.rt.height / (D.e || 1); un.cual.value.set(r.x + q[0] * pw, r.y + q[1] * ph); un.tam.value.set(q[2] * pw, q[3] * ph); un.pasos.value = H1.cual ? 84 : 40; { const k = q[4], m = pD.m; un.pase.value = k; un.fina.value = D.lente && D.e === 1 ? .6 : H1.cual ? 1 : 1.5; un.parte.value = 1 / H1.n; un.punta.value.set(H1.n > 1 ? ((k * .5 + .25) % 1 - .5) * pw : 0, H1.n > 1 ? ((k + .5) / H1.n - .5) * ph : 0); m.blending = k ? T.CustomBlending : T.NoBlending; m.blendSrc = m.blendDst = T.OneFactor; m.blendEquation = T.AddEquation; } pintar(pD, D.rt, q.slice(0, 4)); yo.hechos++; }
      // `aviso`: la tarjeta dice cuándo acabó lo que se le mandó. Mientras no, no se le manda más: sin eso cada cambio de zoom trababa hasta 190 ms
      if (!aviso && gl.fenceSync) { aviso = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0); }
      if (!H1.l.length && H1.cual === 3) { haciendo = null; D.hecha = true; const b = turnoL; (b ? le_.lnRb : le_.lnRa).value.copy(D.r); D.nace = ya; viL = D; if (D.e === 1) apura = false; turnoL = 1 - turnoL; yo.lentes = (yo.lentes || 0) + 1; }
      else if (!H1.l.length) { haciendo = null; D.lleno = true; yo.ultimo = H1.cual; // el que se veía pasa a ser el de antes y este entra de a poco
        dom.dmA.value = dom.dmHay.value && H1.cual ? dom.dmB.value : D.rt.texture; yo.c0 = dom.dmHay.value && H1.cual ? yo.c1 : D.corrido.clone(); dom.dmB.value = D.rt.texture; yo.c1 = D.corrido.clone(); dom.dmK.value = dom.dmHay.value && H1.cual ? 0 : 1; dom.dmAlzo.value = dom.dmHay.value && H1.cual ? dom.dmAlza.value : D.alza; dom.dmAlza.value = D.alza; dom.dmHay.value = 1; if (cambia) { cambia = false; viL = null; sombraHecha = false; } if (!H1.cual) { empezar(turno, ya); } else { turno = 3 - turno; yo.lista = true; apura = false; } } }
    // la lente nueva entra de a poco encima de la de antes, y la de antes se va después
    if (viL) { const b = viL === lentes[1], su = b ? le_.lnKb : le_.lnKa, otra = b ? le_.lnKa : le_.lnKb; su.value = Math.min(1, su.value + dt / .5); if (su.value >= 1 || rapido) { su.value = 1; otra.value = Math.max(0, otra.value - dt / .5); } } else for (const q of [le_.lnKa, le_.lnKb]) q.value = Math.max(0, q.value - dt / 2.5);
    lentes.forEach((D, i) => { (i ? le_.lnCb : le_.lnCa).value.copy(mueve).sub(D.corrido); });
    dom.dmK.value = Math.min(1, dom.dmK.value + dt / (yo.ultimo ? 2.5 : .1)); if (yo.c0) { dom.dmCa.value.copy(mueve).sub(yo.c0); dom.dmCb.value.copy(mueve).sub(yo.c1); }
    if (!sombraHecha || Math.hypot(p.x - cenS.x, p.z - cenS.y) > 12) { sombraHecha = true; cenS.set(p.x, p.z); derS.copy(mueve); pS.m.uniforms.cen.value.copy(cenS); pintar(pS, sm); } yo.zona.value.set(cenS.x + mueve.x - derS.x, cenS.y + mueve.y - derS.y, 1 / 80, 1); };
  yo.escenas = [[pM.e, hoja], [pD.e, domos[0].rt], [pS.e, sm]];          // para compilarlas antes de necesitarlas
  yo.correr = (dx, dz) => { viL = null; u.deriva.value.x += dx; u.deriva.value.y += dz; cenS.x += dx; cenS.y += dz; ojo.x += dx; ojo.z += dz; clave = ''; };
  return yo;
}
const API = { crear, TIPO, GROSOR };
raiz.Nubes3D = API; if (typeof module !== 'undefined') module.exports = API;
})(typeof window !== 'undefined' ? window : globalThis);
