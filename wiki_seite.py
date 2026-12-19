#!/usr/bin/env python3
"""wiki_seite.py – Seite „Gedächtnis“ der Live-Ansicht: Momos Wiki als Netz (Knoten = Momo, Menschen, Themen, Einträge)
und als Liste, mit Suche und Löschen einzelner Einträge. Daten: GET /wiki.json (wiki.Wiki.graph + alle), Löschen:
POST /wiki/loeschen {"id": n}. Eingebunden in momo_blick.py, also nur über Tailscale und nach Anmeldung.
Kein Fremdcode, keine Schrift oder Bibliothek von außen: Zeichnung und Kräfte-Anordnung stehen hier.

- Die Zeichenfläche wurde einmal beim Laden vermessen, bevor momo.js die Leiste einfügt. Danach war sie schmaler als ihr
  Bild: alles gestaucht, rechts blieb ein Streifen stehen, der nie gelöscht wurde. Jetzt misst ein ResizeObserver mit.
- Namen überdeckten sich. Jetzt wird ein Name nur geschrieben, wenn sein Platz frei ist (Momo und Menschen zuerst, dann
  Themen nach Zahl ihrer Einträge); beim Vergrößern kommen die übrigen dazu.
- Am Handy: zwei Finger vergrößern, Knöpfe + / − / „alles zeigen“, Fläche nur so hoch, dass man an ihr vorbeiscrollen kann.
- Klick auf ein Thema oder einen Menschen zeigt rechts nur dessen Einträge.
  Linien und Momos Pulsieren sind wieder da; die Ringe und das stehende Bild der Zwischenfassung entfallen.
  unübersichtlich“), sondern als Aufklapper am Netz beim Klick auf Momo, einen Menschen oder ein Tier."""

SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Gedächtnis</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#eef0f3;--karte:#fff;--mulde:#f1f3f6;--rand:#dde1e7;--text:#0f1114;--leise:#555c68;--stumm:#6b7280;--akzent:#0b7f79;--momo:#12a8a1;--gut:#1e8a4a;--warn:#a86008;--krit:#c2341d;--netz:#f6f7f9;--achse:#c3c8d1}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,-apple-system,sans-serif}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 16px}
h1{font-size:17px;margin:0;font-weight:600}
.chip{font-size:13px;color:var(--leise)}.chip b{color:var(--text)}
main{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(300px,1fr);gap:16px;padding:16px;align-items:stretch}
.karte{background:var(--karte);border-radius:14px;overflow:hidden;min-width:0;display:flex;flex-direction:column}
.karte h2{font-size:15px;margin:0;padding:14px 16px 10px}
.feld{position:relative;flex:1;min-height:0;background:var(--netz)}
#netz{display:block;width:100%;height:clamp(420px,calc(100vh - 290px),820px);touch-action:none;cursor:grab}
.steuer{position:absolute;right:12px;top:12px;display:flex;flex-direction:column;gap:6px}
.steuer button{width:44px;height:44px;min-height:0;padding:0;display:grid;place-items:center;border-radius:12px;border:1px solid var(--rand);background:var(--karte);color:var(--text);font:600 20px/1 system-ui;cursor:pointer}
.leg{display:flex;gap:8px 18px;flex-wrap:wrap;padding:12px var(--pk,16px);font-size:13.5px;color:var(--leise);align-items:center}
.leg i{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:7px;vertical-align:-1px}
.leg i.ring{background:var(--karte)!important;border:2.5px solid var(--akzent)}
.leg .tipp{flex:1 1 220px;text-align:right}
.such{padding:0 var(--pk,16px) 10px}
.such input{width:100%;padding:9px 12px;border:1px solid var(--rand);border-radius:12px;background:var(--mulde);color:var(--text);font:inherit;outline:none}
#wahlzeile{margin:0 var(--pk,16px) 10px;padding:8px 8px 8px 12px;border-radius:12px;background:color-mix(in srgb,var(--momo) 14%,var(--karte));font-size:14px;display:flex;gap:10px;align-items:center}
#wahlzeile b{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#wahlzeile button{flex:none;font:inherit;font-size:13.5px;padding:0 12px;min-height:36px;border-radius:10px;border:1px solid var(--rand);background:var(--karte);color:var(--text);cursor:pointer}
#liste{flex:1 1 0;min-height:240px;overflow-y:auto;border-top:1px solid var(--rand);scrollbar-width:thin}
.e{padding:12px var(--pk,16px);border-bottom:1px solid var(--rand);cursor:pointer;display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 10px;align-items:start}
.e:hover,.e.an{background:color-mix(in srgb,var(--momo) 10%,transparent)}.e button:hover{background:color-mix(in srgb,var(--krit) 12%,transparent)}
.e b{font-weight:600;overflow-wrap:anywhere}.e .x{grid-column:1;overflow-wrap:anywhere}
.e small{grid-column:1/-1;color:var(--leise);font-size:13px;margin-top:2px}
.e .unb{font-weight:400;font-size:12.5px;color:var(--warn);border:1px solid currentColor;border-radius:99px;padding:0 8px;margin-left:6px;white-space:nowrap}
.e.blass .x{color:var(--leise)}
.e button{grid-column:2;grid-row:1/span 2;border:0;background:transparent;color:var(--stumm);border-radius:10px;font:inherit;font-size:13px;padding:0;width:40px;height:40px;min-height:0!important;display:grid;place-items:center;cursor:pointer;margin:-6px -8px 0 0}
.e button:hover{color:var(--krit);border-color:var(--krit)}.vf .e button{display:none}
#sbpop{position:absolute;z-index:3;width:min(320px,calc(100% - 16px));max-height:calc(100% - 16px);overflow-y:auto;scrollbar-width:thin;box-shadow:0 12px 32px rgba(0,0,0,.18)}
.sb{border:1px solid var(--rand);border-radius:14px;padding:14px;display:flex;flex-direction:column;gap:10px;min-width:0;background:var(--karte)}
.sb.momo .bild{background:color-mix(in srgb,var(--momo) 20%,var(--karte));color:var(--akzent)}
.sb .zu{margin-left:auto;align-self:flex-start;flex:none;width:36px;height:36px;min-height:0!important;padding:0;display:grid;place-items:center;border:0;border-radius:10px;background:transparent;color:var(--leise);cursor:pointer}
.sb .zu:hover{background:var(--mulde);color:var(--text)}
.sb .kopf{display:flex;gap:12px;align-items:center;min-width:0}
.sb .bild{flex:none;width:46px;height:46px;border-radius:50%;display:grid;place-items:center;background:color-mix(in srgb,var(--warn) 18%,var(--karte));color:var(--warn);font:700 19px/1 "Momo Titel",system-ui,sans-serif}
.sb.tier .bild{background:color-mix(in srgb,var(--gut) 18%,var(--karte));color:var(--gut)}
.sb h3{margin:0;font-size:17px;line-height:1.2;overflow-wrap:anywhere}
.sb .art{font-size:13px;color:var(--leise)}
.sb .marken{display:flex;flex-wrap:wrap;gap:6px}
.sb .marken span{font-size:12.5px;line-height:1;padding:5px 9px;border-radius:99px;background:var(--mulde);color:var(--leise);white-space:nowrap}
.sb .marken span.ja{background:color-mix(in srgb,var(--gut) 14%,var(--karte));color:var(--gut)}
.sb dl{margin:0;display:grid;grid-template-columns:minmax(0,1fr);gap:8px}
.sb dt{font-size:12.5px;color:var(--leise);margin:0}.sb dd{margin:1px 0 0;overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:4;line-clamp:4;overflow:hidden}
.sb .nix{color:var(--stumm);font-size:14px}
.sb .zuletzt{font-size:13px;color:var(--leise);border-top:1px solid var(--rand);padding-top:9px}
#mehr{display:block;margin:12px auto;font:inherit;padding:0 16px;cursor:pointer}
.leer{padding:28px var(--pk,16px);color:var(--stumm);text-align:center}
@media(max-width:560px){#sbpop{width:calc(100% - 16px)}}
@media(max-width:1000px){main{grid-template-columns:1fr}#netz{height:min(58vh,460px)}#liste{flex:none;max-height:none;overflow:visible}.leg .tipp{text-align:left;flex-basis:100%}}
</style></head><body>
<header><h1>Momo · Gedächtnis</h1>
<span class="chip" id="beispiel" hidden></span>
<span class="chip">Einträge <b id="n">–</b></span><span class="chip">überholt <b id="u">–</b></span><span class="chip">Gespräche <b id="g">–</b></span></header>
<main>
<section class="karte"><h2>Wissensnetz</h2>
<div class="feld"><canvas id="netz" role="img" aria-label="Momos Wissen als Netz: Momo in der Mitte, darum Menschen, Themen und Einträge"></canvas>
<article class="sb" id="sbpop" hidden aria-live="polite"></article>
<div class="steuer"><button type="button" id="gr" aria-label="Vergrößern" title="Vergrößern">+</button><button type="button" id="kl" aria-label="Verkleinern" title="Verkleinern">−</button><button type="button" id="alles" aria-label="Alles zeigen" title="Alles zeigen"></button></div></div>
<div class="leg"><span><i style="background:var(--momo)"></i>Momo</span><span><i style="background:var(--warn)"></i>Menschen und Tiere</span>
<span><i style="background:var(--gut)"></i>Themen</span><span><i style="background:var(--leise)"></i>Einträge</span><span class="tipp" id="tipp"></span></div></section>
<section class="karte"><h2>Was Momo gelernt hat</h2><div class="such"><input id="suche" type="search" placeholder="Suchen …" aria-label="Im Gedächtnis suchen" autocomplete="off"></div>
<div id="wahlzeile" hidden><b id="wahlname"></b><button type="button" id="wahlweg">alle zeigen</button></div><div id="liste"></div></section>
</main>
<script>
window.addEventListener('DOMContentLoaded',()=>{
const C=document.getElementById('netz'),X=C.getContext('2d'),L=document.getElementById('liste'),S=document.getElementById('suche'),ic=window.momoIcon||(()=>'');
const ruhig=matchMedia('(prefers-reduced-motion: reduce)').matches,finger=matchMedia('(pointer: coarse)').matches;
document.getElementById('alles').innerHTML=ic('maximize',20)||'◻';document.getElementById('gr').innerHTML=ic('zoom-in',20)||'+';document.getElementById('kl').innerHTML=ic('zoom-out',20)||'−';
document.getElementById('tipp').textContent=finger?'Ziehen verschiebt, zwei Finger vergrößern. Tippen auf Momo, einen Menschen oder ein Tier zeigt den Steckbrief.':'Ziehen verschiebt, das Mausrad vergrößert. Ein Klick auf Momo, einen Menschen oder ein Tier zeigt den Steckbrief.';
const SEITE_N=matchMedia('(max-width:1000px)').matches?12:40;
let SB=[];let K=[],E=[],EIN=[],grad={},wahl=null,zoom=1,ox=0,oy=0,warm=1,W=0,H=0,neu=true,passt=false,zeige=SEITE_N,t0=performance.now();
const F={};const farben=()=>{const st=getComputedStyle(document.documentElement);for(const n of ['momo','warn','akzent','gut','achse','text','leise','netz','karte','rand'])F[n]=st.getPropertyValue('--'+n).trim();neu=true;};
const R={momo:19,person:13,thema:9,eintrag:5.5};
/* Radius in der Zeichnung: beim Verkleinern schrumpfen die Punkte langsamer als die Abstände, sonst sieht man sie nicht mehr */
const rad=k=>(R[k.art]+(k.art==='thema'?Math.min(5,(grad[k.id]||1)-1):0))/Math.sqrt(Math.min(1,zoom));

/* Zeichenfläche: Größe folgt dem Feld (auch wenn die Leiste dazukommt oder das Handy gedreht wird) */
function groesse(){const r=C.getBoundingClientRect(),d=Math.min(devicePixelRatio||1,2),w=Math.round(r.width),h=Math.round(r.height);if(!w||!h)return;
  if(C.width!==Math.round(w*d)||C.height!==Math.round(h*d)){C.width=Math.round(w*d);C.height=Math.round(h*d);}
  W=w;H=h;X.setTransform(d,0,0,d,0,0);neu=true;if(!passt)einpassen();}
if(window.ResizeObserver)new ResizeObserver(groesse).observe(C);addEventListener('resize',groesse);

function einpassen(){if(!K.length||!W)return;let a=1e9,b=-1e9,c=1e9,d=-1e9;for(const k of K){a=Math.min(a,k.x);b=Math.max(b,k.x);c=Math.min(c,k.y);d=Math.max(d,k.y);}
  /* Rand in Bildschirm-Punkten: Platz für die Namen links und rechts (halbe Namensbreite) und unter den untersten Punkten */
  const bw=Math.max(120,b-a),bh=Math.max(120,d-c);zoom=Math.max(.2,Math.min(1.6,Math.min((W-120)/bw,(H-76)/bh)));ox=-(a+b)/2*zoom;oy=-(c+d)/2*zoom-8;neu=true;}

async function laden(){
  let r;try{r=await fetch('/wiki.json');}catch(e){return;}if(r.status===401){location.href='/anmelden';return;}
  const d=await r.json(),alt=Object.fromEntries(K.map(k=>[k.id,k])),erst=!K.length;
  K=d.graph.knoten.map((k,i)=>Object.assign(k,alt[k.id]?{x:alt[k.id].x,y:alt[k.id].y}:{x:Math.cos(i*2.4)*(40+i*6),y:Math.sin(i*2.4)*(40+i*6)},{vx:0,vy:0}));
  const idx=Object.fromEntries(K.map(k=>[k.id,k]));
  E=d.graph.kanten.map((e,i)=>({a:idx[e.von],b:idx[e.nach],art:e.art,ph:(i*0.618)%1})).filter(e=>e.a&&e.b);
  grad={};for(const e of E){grad[e.a.id]=(grad[e.a.id]||0)+1;grad[e.b.id]=(grad[e.b.id]||0)+1;}
  if(wahl&&!idx[wahl])wahl=null;
  const bs=document.getElementById('beispiel');bs.hidden=!d.beispiel;bs.textContent=d.beispiel||'';document.body.classList.toggle('vf',!!d.beispiel);
  EIN=d.eintraege;SB=d.steckbriefe||[];if(sbId){const k=K.find(x=>x.id===sbId);if(k)sbAuf(k);else sbZu();}
  if(erst||K.some(k=>!alt[k.id])){warm=1;if(erst){for(let i=0;i<260;i++)schritt();einpassen();}}
  for(const [i,w] of [['n','eintraege'],['u','ueberholt'],['g','gespraeche']])document.getElementById(i).textContent=d.graph.zahlen[w];liste();neu=true;}

const datum=t=>{const m=/^(\d{4})-(\d\d)-(\d\d)[ T](\d\d:\d\d)/.exec(t||'');return m?m[3]+'.'+m[2]+'.'+m[1]+', '+m[4]:(t||'');};
function nachbarn(id){const n=new Set([id]);for(const e of E){if(e.a.id===id)n.add(e.b.id);if(e.b.id===id)n.add(e.a.id);}return n;}
function liste(){
  const q=S.value.trim().toLowerCase();L.textContent='';
  let z=EIN;const wk=wahl&&K.find(k=>k.id===wahl),zeile=document.getElementById('wahlzeile');
  if(wk&&wk.art!=='eintrag'&&wk.art!=='momo'){const n=nachbarn(wahl);z=z.filter(e=>n.has('e:'+e.id));zeile.hidden=false;document.getElementById('wahlname').textContent=(wk.art==='person'?'Mensch: ':'Thema: ')+wk.name+' ('+z.length+')';}
  else zeile.hidden=true;
  z=z.filter(e=>!q||(e.thema+' '+e.text+' '+e.ueber.join(' ')).toLowerCase().includes(q));
  if(!z.length){const d=document.createElement('div');d.className='leer';d.textContent=EIN.length?'Kein Treffer.':'Momo hat noch nichts gelernt. Sprich mit ihm, nach einer Gesprächspause legt er das Gelernte hier ab.';L.appendChild(d);return;}
  for(const e of z.slice(0,zeige)){const d=document.createElement('div');d.className='e'+(wahl==='e:'+e.id?' an':'')+(e.sicher<0.6?' blass':'');d.dataset.id='e:'+e.id;
    const t=document.createElement('b');t.textContent=e.thema;if(e.sicher<0.6){const u=document.createElement('span');u.className='unb';u.textContent='einmal gesehen';t.appendChild(u);}
    const b=document.createElement('button');b.type='button';b.innerHTML=ic('trash-2',17)||'löschen';b.title='Eintrag löschen';b.setAttribute('aria-label','Eintrag löschen: '+e.thema);b.onclick=async v=>{v.stopPropagation();if(!confirm('Eintrag löschen?\n'+e.text))return;
      await fetch('/wiki/loeschen',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:e.id})});laden();};
    const x=document.createElement('div');x.className='x';x.textContent=e.text;
    const s=document.createElement('small');s.textContent=[e.ueber.length?'über '+e.ueber.join(', '):'',e.von.length?'von '+e.von.join(', '):'',datum(e.bestaetigt),e.n_bestaetigt>1?e.n_bestaetigt+'-mal bestätigt':''].filter(Boolean).join(' · ');
    d.append(t,b,x,s);d.onclick=()=>{wahl=wahl==='e:'+e.id?null:'e:'+e.id;liste();neu=true;};L.appendChild(d);}
  if(z.length>zeige){const m=document.createElement('button');m.id='mehr';m.type='button';m.textContent='Weitere '+Math.min(SEITE_N,z.length-zeige)+' von '+(z.length-zeige)+' zeigen';m.onclick=()=>{zeige+=SEITE_N;liste();};L.appendChild(m);}}

/* Steckbrief: klappt am Netz auf, wenn man Momo, einen Menschen oder ein Tier anklickt („Steckbrief
   nur, wenn man auf den jeweiligen Namen oder Mensch, Momo selbst oder erkannte Tiere klickt … sonst wird das zu
   unübersichtlich“). Schließt mit ×, Esc, Klick ins Leere oder beim Verschieben. */
const kern=t=>(t||'').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g,'').replace(/ß/g,'ss').replace(/[^a-z0-9 ]/g,'').trim();
const tag=t=>{const m=/^(\d{4})-(\d\d)-(\d\d)/.exec(t||'');return m?m[3]+'.'+m[2]+'.'+m[1]:'';};
const P=document.getElementById('sbpop');let sbId=null;
function sbZu(){P.hidden=true;sbId=null;}
function sbAuf(k){
  const b=SB.find(x=>(x.art==='Roboter'?'momo':'p:'+kern(x.name))===k.id);if(!b){sbZu();return;}
  const el=(n,c,t)=>{const e=document.createElement(n);if(c)e.className=c;if(t!=null)e.textContent=t;return e;};
  const tier=b.art==='Tier',ich=b.art==='Roboter';P.textContent='';P.className='sb'+(tier?' tier':'')+(ich?' momo':'');sbId=k.id;
  const kopf=el('div','kopf'),bild=el('div','bild',b.name.slice(0,1).toUpperCase());bild.setAttribute('aria-hidden','true');
  const tx=el('div');tx.append(el('h3','',b.name),el('div','art',tier?'Tier'+(b.tierart?' ('+b.tierart+')':''):ich?'Roboter, das bin ich':'Mensch'));
  const zu=el('button','zu');zu.type='button';zu.innerHTML=ic('x',18)||'×';zu.title='Schließen';zu.setAttribute('aria-label','Steckbrief schließen');zu.onclick=sbZu;kopf.append(bild,tx,zu);
  const m=el('div','marken');
  if(ich){m.append(el('span','',b.eintraege+' Einträge im Gedächtnis'),el('span','',b.gespraeche+(b.gespraeche===1?' Gespräch':' Gespräche')));if(b.kennt.length)m.append(el('span','ja','kennt '+b.kennt.join(', ')));}
  else{if(!tier)m.append(el('span',b.gesicht?'ja':'',b.gesicht?'Gesicht bekannt':'Gesicht nicht gespeichert'),el('span',b.stimme?'ja':'',b.stimme?'Stimme bekannt':'Stimme nicht gespeichert'));
    m.append(el('span','',b.n+(b.n===1?' Eintrag':' Einträge')));if(b.erzaehlt)m.append(el('span','',b.erzaehlt+' von '+b.name+' gelernt'));
    for(const z of (b.profil||[]))m.append(el('span','ja',z));}
  P.append(kopf,m);
  if(b.wichtig.length){const dl=el('dl');for(const w of b.wichtig){const z=el('div');z.append(el('dt','',w.thema+(w.n>1?' · '+w.n+'-mal bestätigt':'')),el('dd','',w.text));dl.appendChild(z);}P.appendChild(dl);}
  else P.appendChild(el('div','nix',ich?'Über sich selbst hat Momo noch nichts gelernt.':'Momo erkennt '+b.name+', weiß aber noch nichts über '+(tier?'das Tier':'diesen Menschen')+'.'));
  const zl=[b.seit?(ich?'lernt seit ':'kennt Momo seit ')+tag(b.seit):'',b.gespraech?'zuletzt gesprochen am '+tag(b.gespraech.ende):''].filter(Boolean).join(' · ');
  if(zl){const z=el('div','zuletzt',zl);if(b.gespraech&&b.gespraech.text)z.appendChild(el('div','','Letztes Gespräch: '+b.gespraech.text));P.appendChild(z);}
  /* Platz: links oben im Feld (Handy: unten, ganze Breite). Läge der angeklickte Punkt darunter, rückt das Netz zur Seite,
     so bleibt er neben dem Steckbrief sichtbar. */
  P.hidden=false;P.scrollTop=0;P.style.left='8px';P.style.top=P.style.bottom='';
  const sx=W/2+ox+k.x*zoom,sy=H/2+oy+k.y*zoom,r=rad(k)*zoom+28;
  if(W<560){P.style.bottom='8px';P.style.maxHeight=Math.round(H*.6)+'px';const g=H-8-P.offsetHeight-r;if(sy>g){oy-=sy-g;passt=true;}}
  else{P.style.top='8px';P.style.maxHeight='';const g=8+P.offsetWidth+r;if(sx<g){ox+=g-sx;passt=true;}}
  neu=true;}
addEventListener('keydown',v=>{if(v.key==='Escape'&&!P.hidden)sbZu();});
window.momoNetz={knoten:()=>K.map(k=>({id:k.id,art:k.art,x:W/2+ox+k.x*zoom,y:H/2+oy+k.y*zoom}))};      /* für die Prüfung: wo liegt welcher Punkt */

function schritt(){
  if(warm<0.02)return false;
  const gx=W>H*1.15?0.004:0.007,gy=W>H*1.15?0.009:W<H*.9?0.004:0.007;      /* breite Fläche: breites Netz; Handy hochkant: hohes Netz */
  for(const a of K){a.fx=-a.x*gx;a.fy=-a.y*gy;}
  for(let i=0;i<K.length;i++)for(let j=i+1;j<K.length;j++){const a=K[i],b=K[j];let dx=a.x-b.x,dy=a.y-b.y,q=dx*dx+dy*dy+0.01;
    const f=Math.min(3000/q,10),l=Math.sqrt(q);dx/=l;dy/=l;a.fx+=dx*f;a.fy+=dy*f;b.fx-=dx*f;b.fy-=dy*f;}
  for(const e of E){const z=e.art==='thema'?46:e.art==='ueber'?70:e.art==='kennt'?150:120;let dx=e.b.x-e.a.x,dy=e.b.y-e.a.y,l=Math.hypot(dx,dy)||1,f=(l-z)*0.03;
    dx/=l;dy/=l;e.a.fx+=dx*f;e.a.fy+=dy*f;e.b.fx-=dx*f;e.b.fy-=dy*f;}
  for(const a of K){if(a.id==='momo'||a===(zieh&&zieh.k)){if(a.id==='momo'){a.x=0;a.y=0;}continue;}
    a.vx=(a.vx+a.fx)*0.82;a.vy=(a.vy+a.fy)*0.82;a.x+=a.vx*warm;a.y+=a.vy*warm;}
  warm*=0.99;return true;}

/* Zeichnen wie in der ersten Fassung, die Steffen besser gefiel (14.11.2026 10:59: „sah vorher besser aus, mit Animationen“):
   gefüllte Punkte mit Lichthof, Momo pulsiert, auf den Linien laufen kleine Punkte. Neu bleibt, was die Fehler behoben hat:
   Fläche misst mit, Namen nur wo Platz ist, Zoom per Knopf und zwei Fingern. Mit „weniger Bewegung“ steht das Bild still. */
function malen(){
  requestAnimationFrame(malen);
  const bewegt=schritt();if(ruhig&&!bewegt&&!neu)return;if(document.hidden)return;neu=false;if(!W)return;
  const t=(performance.now()-t0)/1000;
  X.clearRect(0,0,W,H);X.save();X.translate(W/2+ox,H/2+oy);X.scale(zoom,zoom);
  const nah=wahl?nachbarn(wahl):null,pr=1.7/Math.sqrt(zoom);
  for(const e of E){const an=nah&&(e.a.id===wahl||e.b.id===wahl);X.strokeStyle=an?F.akzent:F.achse;X.globalAlpha=nah?(an?.9:.16):.5;X.lineWidth=(an?1.8:1)/zoom;
    X.beginPath();X.moveTo(e.a.x,e.a.y);X.lineTo(e.b.x,e.b.y);X.stroke();
    if(!ruhig){const p=(t*.22+e.ph)%1;X.fillStyle=F.akzent;X.globalAlpha=(nah&&!an?.12:.8)*Math.sin(p*Math.PI);X.beginPath();X.arc(e.a.x+(e.b.x-e.a.x)*p,e.a.y+(e.b.y-e.a.y)*p,pr,0,7);X.fill();}}
  for(const k of K){const rr=rad(k),an=!nah||nah.has(k.id),f=k.art==='momo'?F.momo:k.art==='person'?F.warn:k.art==='thema'?F.gut:F.leise;
    if(k.art!=='eintrag'||an&&nah){const hof=rr*2.6,g=X.createRadialGradient(k.x,k.y,rr*.3,k.x,k.y,hof);g.addColorStop(0,f);g.addColorStop(1,'rgba(0,0,0,0)');
      X.fillStyle=g;X.globalAlpha=(an?.3:.06)*(k.art==='momo'&&!ruhig?1+.3*Math.sin(t*2):1);X.beginPath();X.arc(k.x,k.y,hof,0,7);X.fill();}
    X.globalAlpha=an?1:.22;X.fillStyle=f;X.beginPath();X.arc(k.x,k.y,rr,0,7);X.fill();
    if(k.id===wahl){X.strokeStyle=F.text;X.lineWidth=2.5/zoom;X.beginPath();X.arc(k.x,k.y,rr+3/zoom,0,7);X.stroke();}}
  X.restore();X.globalAlpha=1;
  /* Namen in Bildschirm-Größe: immer gleich gut lesbar; nur wo Platz ist. Reihenfolge: Momo, Auswahl, Menschen, Themen nach Größe */
  const voll=[],frei=(x,y,w,h)=>{for(const v of voll)if(x<v[0]+v[2]&&x+w>v[0]&&y<v[1]+v[3]&&y+h>v[1])return false;voll.push([x,y,w,h]);return true;};
  const rang=k=>k.art==='momo'?0:k.id===wahl?1:(nah&&nah.has(k.id)&&k.art!=='eintrag')?2:k.art==='person'?3:k.art==='thema'?4-Math.min(.9,(grad[k.id]||0)/20):9;
  const mit=K.filter(k=>k.art!=='eintrag'||k.id===wahl).sort((a,b)=>rang(a)-rang(b));
  X.textAlign='center';X.textBaseline='top';X.lineJoin='round';
  for(const k of mit){const sx=W/2+ox+k.x*zoom,sy=H/2+oy+k.y*zoom;if(sx<-60||sx>W+60||sy<-30||sy>H+30)continue;
    const gross=k.art==='momo'||k.art==='person';X.font=(gross?'600 13.5px ':'12.5px ')+'"Momo Text",system-ui,sans-serif';
    const name=k.name.length>26?k.name.slice(0,25)+'…':k.name,tw=X.measureText(name).width,ty=sy+rad(k)*zoom+5;
    if(nah&&!nah.has(k.id))continue;
    if(!frei(sx-tw/2-4,ty-2,tw+8,18)&&rang(k)>=3)continue;
    X.strokeStyle=F.netz;X.lineWidth=4;X.strokeText(name,sx,ty);X.fillStyle=gross||k.id===wahl?F.text:F.leise;X.fillText(name,sx,ty);}}

function ort(v){const r=C.getBoundingClientRect();return{x:(v.clientX-r.left-W/2-ox)/zoom,y:(v.clientY-r.top-H/2-oy)/zoom,sx:v.clientX-r.left,sy:v.clientY-r.top};}
function treffer(v){const o=ort(v),rand=(finger?16:7)/zoom;let b=null,bd=1e9;for(const k of K){const d=Math.hypot(k.x-o.x,k.y-o.y);if(d<rad(k)+rand&&d<bd){b=k;bd=d;}}return{k:b,x:o.x,y:o.y};}
function zoomen(f,sx,sy){sbZu();const z=Math.max(.25,Math.min(5,zoom*f));if(sx==null){sx=W/2;sy=H/2;}const wx=(sx-W/2-ox)/zoom,wy=(sy-H/2-oy)/zoom;zoom=z;ox=sx-W/2-wx*z;oy=sy-H/2-wy*z;passt=true;neu=true;}
let zieh=null;const zeiger=new Map();let kneif=null;
C.onpointerdown=v=>{zeiger.set(v.pointerId,[v.clientX,v.clientY]);C.setPointerCapture(v.pointerId);
  if(zeiger.size===2){const p=[...zeiger.values()];kneif={d:Math.hypot(p[0][0]-p[1][0],p[0][1]-p[1][1]),zoom};zieh=null;return;}
  const t=treffer(v);zieh={k:finger?null:t.k,tk:t.k,sx:v.clientX,sy:v.clientY,ox,oy,weg:0};C.style.cursor='grabbing';};
C.onpointermove=v=>{if(!zeiger.has(v.pointerId))return;zeiger.set(v.pointerId,[v.clientX,v.clientY]);
  if(kneif&&zeiger.size===2){const p=[...zeiger.values()],d=Math.hypot(p[0][0]-p[1][0],p[0][1]-p[1][1]),r=C.getBoundingClientRect();
    zoomen(kneif.zoom*d/kneif.d/zoom,(p[0][0]+p[1][0])/2-r.left,(p[0][1]+p[1][1])/2-r.top);return;}
  if(!zieh)return;zieh.weg=Math.max(zieh.weg,Math.hypot(v.clientX-zieh.sx,v.clientY-zieh.sy));
  if(zieh.k){const o=ort(v);zieh.k.x=o.x;zieh.k.y=o.y;warm=Math.max(warm,.3);}else{ox=zieh.ox+v.clientX-zieh.sx;oy=zieh.oy+v.clientY-zieh.sy;passt=true;if(zieh.weg>6)sbZu();}neu=true;};
const los=v=>{zeiger.delete(v.pointerId);if(zeiger.size<2)kneif=null;
  if(zieh&&zieh.weg<6){const k=zieh.tk;const offen=sbId;wahl=k&&k.id!==wahl&&k.art!=='momo'?k.id:null;zeige=SEITE_N;liste();
    if(k&&(k.art==='person'||k.art==='momo')&&offen!==k.id)sbAuf(k);else sbZu();const an=L.querySelector('.an');if(an&&L.scrollHeight>L.clientHeight)an.scrollIntoView({block:'nearest'});neu=true;}
  zieh=null;C.style.cursor='grab';};
C.onpointerup=los;C.onpointercancel=los;
C.addEventListener('wheel',v=>{v.preventDefault();const r=C.getBoundingClientRect();zoomen(v.deltaY<0?1.12:0.89,v.clientX-r.left,v.clientY-r.top);},{passive:false});
document.getElementById('gr').onclick=()=>zoomen(1.3);document.getElementById('kl').onclick=()=>zoomen(1/1.3);
document.getElementById('alles').onclick=()=>{passt=false;wahl=null;sbZu();liste();einpassen();};
document.getElementById('wahlweg').onclick=()=>{wahl=null;sbZu();liste();neu=true;};
S.oninput=()=>{zeige=SEITE_N;liste();};
addEventListener('momo-design',()=>setTimeout(farben,30));matchMedia('(prefers-color-scheme: dark)').addEventListener('change',farben);
farben();addEventListener('load',()=>{farben();groesse();});groesse();laden();setInterval(()=>{if(!document.hidden&&!zieh)laden();},15000);requestAnimationFrame(malen);
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(()=>{neu=true;});
});
</script></body></html>""".encode()
