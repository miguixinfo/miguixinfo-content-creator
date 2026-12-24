// Piezas comunes de noche: luna con sus mares, cielo y pueblo nevado. Anteponer con cat a N.body.js
// Luna con sus mares en su sitio (cara visible), dibujada una vez
const LS=900,lunaC=document.createElement("canvas");lunaC.width=lunaC.height=LS;(()=>{const q=lunaC.getContext("2d"),I=q.createImageData(LS,LS);
 const MA=[[-.27,-.5,.3,.27],[.27,-.43,.19,.17],[.46,-.14,.25,.19],[.83,-.28,.11,.13],[.74,.08,.14,.2],[.53,.27,.12,.12],[-.7,-.1,.27,.5],[-.62,.42,.13,.13],[-.24,.35,.24,.2],[-.38,.1,.3,.2],[0,-.83,.5,.055],[.06,-.05,.13,.1]];
 const CR=[[-.14,.69,.05,.95],[-.33,-.17,.045,.8],[-.6,-.14,.03,.7],[-.68,-.4,.022,.9]];
 for(let y=0;y<LS;y++)for(let x=0;x<LS;x++){const X=(x+.5)/LS*2-1,Y=(y+.5)/LS*2-1,r=Math.hypot(X,Y);if(r>1)continue;const w1=fbm(X*4+9,Y*4+9,64)-.5,w2=fbm(X*4+29,Y*4+3,64)-.5,x1=X+w1*.22,y1=Y+w2*.22;let m=0;
  for(const a of MA){const d=Math.hypot((x1-a[0])/a[2],(y1-a[1])/a[3]);m=Math.max(m,ez((1.3-d)/.6))}
  let v=.88+(fbm(X*11+5,Y*11+5,64)-.5)*.34+(fbm(X*34+5,Y*34+7,128)-.5)*.2-m*.34;
  for(const c of CR){const dx=X-c[0],dy=Y-c[1],d=Math.hypot(dx,dy),an=Math.atan2(dy,dx),ra=Math.pow(noise(an*4.5+20,c[0]*9+9,64),3);v+=c[3]*(.32*ez((c[2]*2.2-d)/(c[2]*2))+ra*.5*Math.max(0,1-d/(c[2]*16)))}
  v*=.8+.2*Math.sqrt(1-r*r);const i=(y*LS+x)*4;v=cl(v,0,1.04);I.data[i]=255*Math.min(1,v);I.data[i+1]=248*Math.min(1,v);I.data[i+2]=228*Math.min(1,v);I.data[i+3]=255*cl((1-r)*LS/2.4)}q.putImageData(I,0,0)})();
const mil=n=>Math.round(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g,".");
function luna(x,y,R,br=1,glow=1,rot=0){let q=g.createRadialGradient(x,y,R*.9,x,y,R*1.9);q.addColorStop(0,`rgba(255,238,196,${.38*glow})`);q.addColorStop(1,"rgba(255,238,196,0)");g.fillStyle=q;g.beginPath();g.arc(x,y,R*1.9,0,7);g.fill();
 g.save();g.translate(x,y);g.rotate(rot);g.imageSmoothingQuality="high";g.drawImage(lunaC,-R,-R,2*R,2*R);if(br<1){g.globalAlpha*=1-br;g.fillStyle="#0d0a14";g.beginPath();g.arc(0,0,R+.5,0,7);g.fill()}g.restore()}
function cielo(){let q=g.createLinearGradient(0,0,0,1250);q.addColorStop(0,"#0b1030");q.addColorStop(.6,"#2b2a5e");q.addColorStop(1,"#8a5a78");g.globalAlpha=.88;g.fillStyle=q;g.fillRect(0,0,W,H);g.globalAlpha=1}
function pueblo(t,y=1180){g.fillStyle="#241f45";g.beginPath();g.moveTo(0,H);for(let x=0;x<=W;x+=10)g.lineTo(x,y-20-(fbm(x/300+3,2,64)-.4)*260);g.lineTo(W,H);g.fill();
 for(let i=0;i<11;i++){const w=92+h2(i,61)*50,h=70+h2(i,62)*90,x=i*104-30,b=y+70;if(i===5){g.fillStyle="#15102a";g.fillRect(x+20,b-250,70,260);g.beginPath();g.moveTo(x+8,b-245);g.lineTo(x+55,b-350);g.lineTo(x+102,b-245);g.fill();g.fillStyle="#ffc861";g.beginPath();g.arc(x+55,b-200,14,0,7);g.fill();continue}
  g.fillStyle="#15102a";g.fillRect(x,b-h,w,h+10);g.beginPath();g.moveTo(x-12,b-h+2);g.lineTo(x+w/2,b-h-48);g.lineTo(x+w+12,b-h+2);g.fill();g.fillStyle="#e9ecff";g.beginPath();g.moveTo(x-12,b-h+2);g.lineTo(x+w/2,b-h-48);g.lineTo(x+w+12,b-h+2);g.lineTo(x+w/2,b-h-28);g.fill();
  for(let k=0;k<2;k++){g.globalAlpha=.75+.25*Math.sin(t*2+i*3+k);g.fillStyle="#ffc861";g.fillRect(x+18+k*(w-58),b-h+28,24,30);g.globalAlpha=1}}
 let q=g.createLinearGradient(0,y+40,0,H);q.addColorStop(0,"#c9cff2");q.addColorStop(.35,"#5c5f96");q.addColorStop(1,"#171332");g.fillStyle=q;g.beginPath();g.moveTo(0,H);for(let x=0;x<=W;x+=10)g.lineTo(x,y+74-Math.sin(x/170)*16-Math.sin(x/61+2)*5);g.lineTo(W,H);g.fill()}
