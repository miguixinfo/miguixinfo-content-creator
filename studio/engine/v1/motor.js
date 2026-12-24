const W=window.ANCHO||1080,H=window.ALTO||1920,AP=W>H,C=document.getElementById("c"),g=C.getContext("2d");
const cl=(x,a=0,b=1)=>Math.min(b,Math.max(a,x)),ez=x=>{x=cl(x);return x*x*(3-2*x)},out=x=>1-Math.pow(1-cl(x),3),mix=(a,b,k)=>a+(b-a)*k;
const h2=(x,y)=>{let n=Math.imul(x,374761393)+Math.imul(y,668265263);n=Math.imul(n^(n>>>13),1274126177);return((n^(n>>>16))>>>0)/4294967296};
function noise(x,y,p){const xi=Math.floor(x),yi=Math.floor(y),u=ez(x-xi),v=ez(y-yi),m=a=>((a%p)+p)%p;
 return mix(mix(h2(m(xi),yi),h2(m(xi+1),yi),u),mix(h2(m(xi),yi+1),h2(m(xi+1),yi+1),u),v)}
function fbm(x,y,p){let s=0,a=.5;for(let i=0;i<5;i++){s+=a*noise(x,y,p);x*=2;y*=2;p*=2;a*=.5}return s/.97}
const TW=768,TH=384;
function tex(f){const d=new Uint8ClampedArray(TW*TH*3);for(let y=0;y<TH;y++)for(let x=0;x<TW;x++){const c=f(x/TW,y/TH);d.set(c,(y*TW+x)*3)}return d}
const lerp3=(a,b,k)=>[mix(a[0],b[0],k),mix(a[1],b[1],k),mix(a[2],b[2],k)];
const venus=tex((u,v)=>{const q=fbm(u*6,v*7,6);const n=fbm(u*8+0,v*16+q*3+Math.abs(v-.5)*3,8);const k=cl((n-.25)*1.9);return k<.5?lerp3([150,74,32],[222,146,66],k*2):lerp3([222,146,66],[255,226,168],k*2-1)});
const earth=tex((u,v)=>{const n=fbm(u*5,v*4+3,5),c=fbm(u*8,v*10+9,8);let b=n>.53?lerp3([64,122,74],[186,160,98],cl((n-.53)*6)):lerp3([14,48,112],[38,112,176],cl(n*1.7));if(v<.09||v>.92)b=[235,243,250];return lerp3(b,[250,252,255],cl((c-.54)*5)*.9)});
const S=AP?640:440,sc=document.createElement("canvas");sc.width=sc.height=S;const sg=sc.getContext("2d"),im=sg.createImageData(S,S);
function mapa(lx,ly,lz,am){const M=[];for(let y=0;y<S;y++)for(let x=0;x<S;x++){const X=(x+.5)/S*2-1,Y=(y+.5)/S*2-1,r=X*X+Y*Y;if(r>1)continue;const Z=Math.sqrt(1-r);
 const l=cl((X*lx+Y*ly+Z*lz)*1.15+am,.035,1.1);M.push([(y*S+x)*4,Math.atan2(X,Z)/6.28318,Math.acos(-Y*-1>1?1:cl(-Y,-1,1))/3.14159,l,cl((1-Math.sqrt(r))*S/2.2)])}return M}
const LUZ=mapa(-.62,-.42,.66,.06);
function planet(t,cx,cy,R,rot,glow,M=LUZ){let q=g.createRadialGradient(cx,cy,R*.95,cx,cy,R*1.28);q.addColorStop(0,glow+"66");q.addColorStop(1,glow+"00");g.fillStyle=q;g.beginPath();g.arc(cx,cy,R*1.28,0,7);g.fill();
 const D=im.data;for(const m of M){let u=m[1]-rot;u-=Math.floor(u);const o=((m[2]*TH|0)*TW+(u*TW|0))*3,i=m[0];D[i]=t[o]*m[3];D[i+1]=t[o+1]*m[3];D[i+2]=t[o+2]*m[3];D[i+3]=m[4]*255}
 sg.putImageData(im,0,0);g.imageSmoothingQuality="high";g.drawImage(sc,cx-R,cy-R,2*R,2*R)}
// punto fijo sobre la superficie, para ver el giro
function pin(cx,cy,R,rot,lat=.25){const a=((rot%1)+1)%1*6.28318,x=Math.sin(a)*Math.cos(lat),z=Math.cos(a)*Math.cos(lat);if(z<0)return;g.fillStyle="#fff";g.beginPath();g.arc(cx+x*R,cy-Math.sin(lat)*R,Math.max(7,R*.035),0,7);g.fill();g.strokeStyle="#0d0a14";g.lineWidth=R*.014;g.stroke()}
const ST=[...Array(170)].map((_,i)=>[h2(i,1)*W,h2(i,2)*H,.6+h2(i,3)*1.9,h2(i,4)]);
function txt(s,x,y,sz,c="#fff6e6",w=700,al="center"){g.font=w+" "+sz+"px Bri";g.textAlign=al;g.textBaseline="alphabetic";g.fillStyle=c;g.fillText(s,x,y)}
function sun(x,y,r){let q=g.createRadialGradient(x,y,r*.5,x,y,r*2.8);q.addColorStop(0,"#ffd27acc");q.addColorStop(1,"#ff9a3c00");g.fillStyle=q;g.beginPath();g.arc(x,y,r*2.8,0,7);g.fill();g.fillStyle="#fff0c2";g.beginPath();g.arc(x,y,r,0,7);g.fill()}
function turn(cx,cy,R,dir,k,c){const n=1.15*k,ry=R*.2;g.strokeStyle=c;g.lineWidth=12;g.lineCap="round";g.beginPath();for(let i=0;i<=40;i++){const a=dir*mix(-n,n,i/40);g[i?"lineTo":"moveTo"](cx+Math.sin(a)*R,cy+Math.cos(a)*ry)}g.stroke();
 const a=dir*n,x=cx+Math.sin(a)*R,y=cy+Math.cos(a)*ry;g.beginPath();g.moveTo(x-dir*34,y-26);g.lineTo(x,y);g.lineTo(x-dir*22,y+34);g.stroke()}
const V="#f0a04b",E="#5fb0ea",CR="#fff6e6",AM="#ffd27a";
function cap(i,t){const L=T[i],ws=L[2].split(" "),n=ws.reduce((a,w)=>a+w.length+1.5,0),dur=L[1]-L[0];let ac=0,at=L[4]||ws.map(w=>{const a=ac/n*dur;ac+=w.length+1.5;return a}); // L[4]: inicio real de cada palabra (ElevenLabs)
 // grupos de hasta 4 palabras
 const G=[];for(let j=0;j<ws.length;){let e=Math.min(ws.length,j+4);for(let m=j;m<e;m++)if(/[.,:?!]$/.test(ws[m])){e=m+1;break}if(ws.length-e===1)e=ws.length;G.push([j,e]);j=e}
 let c=G[0];for(const q of G)if(t>=at[q[0]])c=q;g.font=AP?"800 58px Bri":"800 82px Bri";g.textBaseline="alphabetic";const sp=AP?15:20,lines=[[]];let lw=0;for(let j=c[0];j<c[1];j++){const w=g.measureText(ws[j]).width;if(lw+w>(AP?1600:860)&&lines.at(-1).length){lines.push([]);lw=0}lines.at(-1).push([ws[j],w,at[j]]);lw+=w+sp}
 lines.forEach((l,r)=>{let x=W/2-(l.reduce((a,w)=>a+w[1]+sp,0)-sp)/2;for(const[w,ww,a]of l){g.textAlign="left";g.lineJoin="round";g.lineWidth=18;g.strokeStyle="#0d0a14";const y=AP?1010+r*66:1500+r*98;g.strokeText(w,x,y);g.fillStyle=t>=a?"#ffd27a":"#fff6e6";g.fillText(w,x,y);x+=ww+sp}})}
function estrellas(){g.fillStyle="#0d0a14";g.fillRect(0,0,W,H);for(const p of ST){g.globalAlpha=.25+.6*p[3];g.fillStyle="#fff";g.beginPath();g.arc(p[0],p[1],p[2],0,7);g.fill()}g.globalAlpha=1}
function alfa(a,f){if(a<=0)return;g.save();g.globalAlpha=cl(a);f();g.restore()}
// escenas: [indiceDeFrase, funcion(tiempoDeEscena, t, empieza)]; empieza(i) = segundo en que arranca la frase i
function montar(ESC){const ini=i=>T[i][0],s=ESC.map((e,k)=>k?ini(e[0])-.1:0);
 const draw=t=>{let i=0;while(i<s.length-1&&t>=s[i+1])i++;g.globalAlpha=1;estrellas();ESC[i][1](t-s[i],t,ini);g.globalAlpha=1;let c=0;while(c<T.length-1&&t>=T[c+1][0]-.06)c++;cap(c,t-T[c][0])};
 const o={t:0},tl=gsap.timeline({paused:true});tl.to(o,{t:FIN,duration:FIN,ease:"none",onUpdate:()=>draw(o.t)},0);window.__timelines=window.__timelines||{};window.__timelines["main"]=tl;document.fonts.load("800 82px Bri").then(()=>draw(o.t));draw(0)}
function paisaje(arriba="#5a2a12",abajo="#f3b25c"){let q=g.createLinearGradient(0,0,0,AP?760:1150);q.addColorStop(0,arriba);q.addColorStop(1,abajo);g.fillStyle=q;g.fillRect(0,0,W,H);
 for(let L=0;L<3;L++){g.fillStyle=["#a8571f","#6d3315","#331609"][L];g.beginPath();g.moveTo(0,H);for(let x=0;x<=W;x+=8)g.lineTo(x,(AP?700:1080)+L*85-(fbm(x/260+L*9,L*7+1,64)-.4)*(230-L*50));g.lineTo(W,H);g.fill()}}
function persona(x,y,h,c="#fff6e6",sx=1){g.save();g.translate(x,y);g.scale(h/100*sx,h/100);g.strokeStyle=g.fillStyle=c;g.lineCap=g.lineJoin="round";g.beginPath();g.arc(0,-88,12,0,7);g.fill();g.lineWidth=20;g.beginPath();g.moveTo(0,-62);g.lineTo(0,-42);g.stroke();g.lineWidth=9;g.beginPath();g.moveTo(-5,-38);g.lineTo(-9,-5);g.moveTo(5,-38);g.lineTo(9,-5);g.moveTo(-9,-64);g.lineTo(-20,-40);g.moveTo(9,-64);g.lineTo(20,-40);g.stroke();g.restore()}
function flecha(x,y,a,l,c,w=14){g.save();g.translate(x,y);g.rotate(a);g.strokeStyle=c;g.lineWidth=w;g.lineCap=g.lineJoin="round";g.beginPath();g.moveTo(-l,0);g.lineTo(0,0);g.moveTo(-30,-26);g.lineTo(0,0);g.lineTo(-30,26);g.stroke();g.restore()}
