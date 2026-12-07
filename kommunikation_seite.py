#!/usr/bin/env python3
"""kommunikation_seite.py – Seite „Kommunikation“ der Live-Ansicht.

„ich will auch sehen, was er hört; wenn er Seiten im Internet öffnet, um zu recherchieren, will
ich das auch wissen … in einem anderen Tab Kommunikation“.

Links das Gespräch: alles, was Momo gehört hat (beantwortet, ohne „Momo“ nicht beantwortet, verworfen mit Grund) und was er
gesagt hat, mit dem Modell, das gedacht hat. Rechts das Internet: Suchbegriffe, Treffer mit Adresse, gelesene Seiten,
Musik-Abrufe. Darunter das Protokoll des Programms (dieselben Zeilen wie `journalctl -u momo`), mit Filter.

Ablauf (wie gehört, warum es ihm galt, welche Stimme, Suche und gelesene Seiten, Werkzeuge, welches Gehirn, Zeiten). Eine
Recherche steht rechts als ein Block: Anfrage, gelesene Seiten mit der gelesenen Stelle, Treffer, Antwort. Der Merkzettel
zeigt Timer, Wecker, Erinnerungen, Listen und wartende Nachrichten (nur wer für wen, nie den Wortlaut).

Daten: /ereignisse (laufender Strom, wie die Seite „Live“), /alltag.json und /log.json?ab=<nr>. Gespeichert wird nichts: Ereignisse und
Protokollzeilen liegen nur im Arbeitsspeicher von gespraech.py. Nur über Tailscale und nach Anmeldung."""

SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Kommunikation</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#f2f1ec;--karte:#fff;--rand:#e4e2db;--text:#1d1d1f;--leise:#6e6e73;--stumm:#898781;--gitter:#e1e0d9;--akzent:#138f8b;--gut:#2b8a4a;--warn:#b1621a;--krit:#c4472d;--tuerkis:#169c98}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,-apple-system,sans-serif}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--rand)}h1{font-size:17px;margin:0;font-weight:600}
.chip{padding:3px 10px;border-radius:99px;background:var(--karte);border:1px solid var(--rand);font-size:13px;color:var(--leise)}.chip b{color:var(--text)}
main{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:16px;padding:16px}@media(max-width:1000px){main{grid-template-columns:1fr}}
.breit{grid-column:1/-1}.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;min-width:0;display:flex;flex-direction:column}
.karte h2{font-size:13px;margin:0;padding:12px 14px 8px;color:var(--leise);display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.filter{display:flex;gap:6px;flex-wrap:wrap;margin-left:auto}@media(max-width:1000px){.karte h2 .filter{margin-left:0;flex:1 0 100%}.karte h2 input{flex:1 1 100%;width:100%!important}}.filter button{background:transparent;color:var(--leise);border:1px solid var(--rand);border-radius:8px;padding:3px 10px;font:inherit;font-size:12.5px;cursor:pointer;text-transform:none;letter-spacing:0}
.filter button[aria-pressed=true]{color:var(--text);border-color:var(--akzent);background:color-mix(in srgb,var(--akzent) 10%,transparent)}
#gespraech{height:min(62vh,640px);overflow-y:auto;padding:6px var(--pk,14px) var(--pk,14px);display:flex;flex-direction:column;gap:8px;scrollbar-width:thin}
.b{max-width:86%;padding:8px 12px;border-radius:14px;border:1px solid var(--rand);position:relative;animation:rein .35s cubic-bezier(.2,.8,.2,1)}
@keyframes rein{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.b .k{display:flex;gap:8px;align-items:center;font-size:11.5px;color:var(--stumm);margin-bottom:2px}.b .k i{font-style:normal;padding:0 7px;border-radius:99px;border:1px solid currentColor}
.b.mensch{align-self:flex-start;border-top-left-radius:4px;background:color-mix(in srgb,var(--text) 4%,transparent)}
.b.momo{align-self:flex-end;border-top-right-radius:4px;border-color:color-mix(in srgb,var(--akzent) 45%,var(--rand));background:color-mix(in srgb,var(--akzent) 10%,transparent)}
.b.ignoriert{align-self:flex-start;border-style:dashed;color:var(--leise)}.b.ignoriert .k i{color:var(--warn)}
.b.verworfen{align-self:flex-start;border-style:dashed;color:var(--stumm);font-size:13.5px}.b.verworfen .k i{color:var(--krit)}
.b.mensch .k i{color:var(--gut)}.b.momo .k i{color:var(--akzent)}
.notiz{align-self:center;font-size:12px;color:var(--stumm);padding:0 8px}
#netz{max-height:min(62vh,640px);overflow-y:auto;padding:0 var(--pk,14px) var(--pk,14px);scrollbar-width:thin}#netz:empty{display:none}
.n{padding:10px 0;border-bottom:1px solid var(--rand);animation:rein .35s cubic-bezier(.2,.8,.2,1)}.n .k{font-size:11.5px;color:var(--stumm);display:flex;gap:8px}.n .k i{font-style:normal;color:var(--warn)}
.n a{color:var(--akzent);text-decoration:none;word-break:break-all;font-size:12.5px}.n a:hover{text-decoration:underline}.n .x{font-size:14px}
.leer{padding:4px var(--pk,14px) var(--pk,14px);color:var(--stumm);font-size:14px}
#log{height:min(46vh,460px);overflow:auto;margin:0;padding:4px var(--pk,14px) var(--pk,14px);font:12px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;white-space:pre-wrap;word-break:break-word;color:var(--leise)}
#log .du{color:var(--text)}#log .mo{color:var(--akzent)}#log .vw{color:var(--stumm)}#log .fe{color:var(--krit)}#log .zt{color:var(--stumm)}
input{background:transparent;color:var(--text);border:1px solid var(--rand);border-radius:8px;padding:4px 10px;font:inherit;font-size:13px;min-width:0;width:220px}
details.abl{margin-top:6px;font-size:12.5px;color:inherit}details.abl summary{opacity:.85}details.abl summary{cursor:pointer;min-height:24px}details.abl ol{margin:4px 0 0;padding-left:18px}details.abl li{margin:2px 0}details.abl li b{font-weight:600}
.rech{padding:10px 0;border-bottom:1px solid var(--rand)}.rech h3{font-size:14px;margin:0 0 4px;font-weight:600}.rech .k{font-size:11.5px;color:var(--stumm);display:flex;gap:8px}.rech .k i{font-style:normal;color:var(--warn)}
.rech .seite{margin:6px 0 0;padding-left:10px;border-left:2px solid color-mix(in srgb,var(--akzent) 45%,var(--rand))}.rech .seite b{font-size:13.5px}.rech a{color:var(--akzent);text-decoration:none;word-break:break-all;font-size:12.5px;display:block}
.rech details,.n details{font-size:12.5px;color:var(--leise);margin-top:3px}.rech details summary,.n details summary{cursor:pointer;min-height:24px}.rech details div,.n details div{padding:4px 0}
.rech .antw{margin-top:8px;font-size:14px}.rech .antw b{color:var(--akzent);font-weight:600}
details.karte>summary{padding:12px var(--pk,14px);cursor:pointer;display:flex;gap:6px 14px;align-items:baseline;flex-wrap:wrap;min-height:48px}details.karte>summary h2{padding:0;margin:0;display:inline-flex}
details.karte>summary small{color:var(--leise);font-size:13px}details.karte>summary:focus-visible{outline:2px solid var(--akzent);outline-offset:-2px;border-radius:10px}h2.leiste{padding-top:0}
#merk{padding:0 var(--pk,14px) var(--pk,14px);display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}#merk h3{font-size:12.5px;color:var(--leise);margin:0 0 4px;font-weight:600}
#merk ul{margin:0;padding:0;list-style:none;font-size:14px}#merk li{padding:3px 0;border-bottom:1px solid var(--rand)}#merk li small{color:var(--stumm)}#merk .nix{color:var(--stumm);font-size:13.5px}
@media (prefers-reduced-motion:reduce){.b,.n{animation:none}}
</style></head><body>
<header><h1>Momo – Kommunikation</h1><span class="chip">Zustand <b id="zst">–</b></span><span class="chip">Gehört <b id="zg">0</b></span><span class="chip">Beantwortet <b id="zb">0</b></span><span class="chip">Internet <b id="zi">0</b></span></header>
<main>
<section class="karte"><h2>Gespräch
<span class="filter" role="group" aria-label="Anzeigen"><button data-f="alle" aria-pressed="true">Alles</button><button data-f="mensch" aria-pressed="false">Beantwortet</button><button data-f="ignoriert" aria-pressed="false">Ohne „Momo“</button><button data-f="verworfen" aria-pressed="false">Verworfen</button></span></h2>
<div id="gespraech"></div></section>
<section class="karte"><h2>Recherche und Internet <small>Anfrage, gelesene Seiten, Antwort; Musik</small></h2><div id="netz"></div><div class="leer" id="netzleer">Noch kein Zugriff auf das Internet.</div></section>
<details class="karte breit" id="merk-klappe" open><summary><h2>Merkzettel</h2><small id="merk-kurz">Timer, Wecker, Erinnerungen, Listen</small></summary><div id="merk"></div></details>
<details class="karte breit" id="log-klappe"><summary><h2>Protokoll des Programms</h2><small>dieselben Zeilen wie im Journal des Geräts</small></summary>
<h2 class="leiste"><input id="suche" placeholder="Filter, z. B. Musik oder verworfen" aria-label="Protokoll filtern"><span class="filter"><button id="halt" aria-pressed="false">Anhalten</button></span></h2><pre id="log" aria-live="off"></pre></details>
</main>
<script>
const G=document.getElementById('gespraech'),N=document.getElementById('netz');let filter='alle',zg=0,zb=0,zi=0,letzteMomo=null;
/* Ablauf je Äußerung: Schritte seit dem letzten Satz des Menschen; mit der Antwort hängen sie aufklappbar an Momos Sprechblase */
let vor=[],hoerPuffer=[],ablaufListe=null,rech=null;
const SCHRITT={hoert:'gehört',ablauf:'',suche:'Suche',web:'Internet',werkzeug:'Werkzeug',musik:'Musik',alltag:'Merkzettel',merken:'gemerkt',sieht:'gesehen',info:'Info'};
function schrittDazu(art,zeit,text){const s={art,zeit,text};if(ablaufListe){schrittMalen(ablaufListe,s);const d=ablaufListe.parentNode;d.hidden=false;d.querySelector('summary').textContent='So entstand die Antwort ('+ablaufListe.children.length+(ablaufListe.children.length===1?' Schritt)':' Schritte)');}else vor.push(s);}
function schrittMalen(ol,s){const li=el('li');if(SCHRITT[s.art])li.appendChild(el('b','',SCHRITT[s.art]+': '));li.appendChild(document.createTextNode(s.text+'  '));li.appendChild(el('small','',s.zeit));ol.appendChild(li);}
function el(t,k,x){const d=document.createElement(t);if(k)d.className=k;if(x!=null)d.textContent=x;return d;}
/* Text markieren: Solange jemand in den Gesprächen oder im Protokoll markiert, springt nichts und nichts wird neu aufgebaut. */
let zieht=false;window.addEventListener('pointerdown',()=>{zieht=true;});window.addEventListener('pointerup',()=>{zieht=false;});window.addEventListener('pointercancel',()=>{zieht=false;});
const markiert=k=>{const a=window.getSelection();return zieht||!!(a&&!a.isCollapsed&&a.anchorNode&&k.contains(a.anchorNode));};
let hing=false;   /* stand die Liste am Ende, als das Markieren begann? Dann folgt sie danach wieder */
function blase(art,zeit,marke,text){const b=el('div','b '+art),k=el('div','k');k.appendChild(el('span','zeit',zeit));k.appendChild(el('i','',marke));b.appendChild(k);b.appendChild(el('div','x',text));
 b.dataset.art=art;b.style.display=(filter==='alle'||filter===art||(filter==='mensch'&&art==='momo'))?'':'none';const ruhe=markiert(G),amEnde=G.scrollTop+G.clientHeight>=G.scrollHeight-40,unten=!ruhe&&(amEnde||hing);if(ruhe){if(amEnde)hing=true;}else hing=false;G.appendChild(b);
 while(!ruhe&&G.children.length>400)G.firstChild.remove();if(unten)G.scrollTop=G.scrollHeight;return b;}
function netz(zeit,marke,text,url,stelle){const n=el('div','n'),k=el('div','k');k.appendChild(el('span','zeit',zeit));k.appendChild(el('i','',marke));n.appendChild(k);n.appendChild(el('div','x',text));
 if(url&&/^https?:\/\//.test(url)){const a=el('a','',url);a.href=url;a.target='_blank';a.rel='noopener noreferrer';n.appendChild(a);}
 if(stelle){const d=el('details','stelle'),su=el('summary','','gelesene Stelle');d.appendChild(su);d.appendChild(el('div','',stelle));n.appendChild(d);}   /* Recherche: woraus die Antwort stammt */
 N.insertBefore(n,N.firstChild);while(N.children.length>150)N.lastChild.remove();document.getElementById('netzleer').style.display='none';zi++;document.getElementById('zi').textContent=zi;}
/* Recherche als ein Block: Anfrage, gelesene Seiten mit Stelle, Treffer (eingeklappt), Antwort */
function rechNeu(zeit,t){const i=t.indexOf('“: '),anfrage=(i>0?t.slice(0,i+1):t).replace(/^„|“$/g,''),r=el('div','rech'),k=el('div','k');k.appendChild(el('span','zeit',zeit));k.appendChild(el('i','','Suche'));r.appendChild(k);
 r.appendChild(el('h3','','„'+anfrage+'“'));const tr=el('details'),su=el('summary','','0 Treffer');tr.appendChild(su);tr.hidden=true;r.appendChild(tr);
 N.insertBefore(r,N.firstChild);while(N.children.length>150)N.lastChild.remove();document.getElementById('netzleer').style.display='none';zi++;document.getElementById('zi').textContent=zi;
 rech={dom:r,treffer:tr,n:0,ms:Date.now(),fertig:false};}
function rechDazu(p){const url=p[2]&&/^https?:\/\//.test(p[2])?p[2]:null;
 if(p[0]==='Treffer'){rech.n++;rech.treffer.hidden=false;rech.treffer.querySelector('summary').textContent=rech.n+' Treffer';const d=el('div','',p[1]||'');if(url){const a=el('a','',url);a.href=url;a.target='_blank';a.rel='noopener noreferrer';d.appendChild(a);}rech.treffer.appendChild(d);return;}
 const s=el('div','seite');s.appendChild(el('b','','gelesen: '+(p[1]||'')));if(url){const a=el('a','',url);a.href=url;a.target='_blank';a.rel='noopener noreferrer';s.appendChild(a);}
 if(p[3]){const d=el('details'),su=el('summary','','gelesene Stelle');d.appendChild(su);d.appendChild(el('div','',p[3]));s.appendChild(d);}
 rech.dom.insertBefore(s,rech.treffer);}
/* Merkzettel */
function merkHolen(){fetch('/alltag.json').then(r=>r.ok?r.json():null).then(d=>{const M=document.getElementById('merk');if(!d||d.fehlt||d.fehler){M.textContent='';M.appendChild(el('div','nix','Der Merkzettel ist auf diesem Gerät nicht eingerichtet.'));return;}
 M.textContent='';const block=(titel,zeilen,leer)=>{const b=el('div'),ul=el('ul');b.appendChild(el('h3','',titel));if(!zeilen.length)b.appendChild(el('div','nix',leer));zeilen.forEach(z=>{const li=el('li','',z[0]+' ');if(z[1])li.appendChild(el('small','',z[1]));ul.appendChild(li);});b.appendChild(ul);M.appendChild(b);};
 const art={timer:'Timer',wecker:'Wecker',erinnerung:'Erinnerung'},rest=s=>s<=0?'fällig':s<90?s+' s':s<5400?Math.round(s/60)+' min':Math.round(s/360)/10+' h';
 block('Timer, Wecker, Erinnerungen',d.termine.map(t=>[(art[t.art]||t.art)+(t.fuer?' für '+t.fuer:'')+(t.text?': '+t.text:''),t.wann+(t.gemeldet?' · gesagt, wartet auf '+(t.fuer||'den Menschen'):' · in '+rest(t.in_s))]),'Nichts gestellt.');
 block('Wartende Nachrichten',d.nachrichten.map(n=>['für '+n.an+' von '+n.von,'seit '+n.seit]),'Keine.');
 block('Einkaufsliste',(d.listen.einkauf||[]).map(x=>[x,'']),'Leer.');block('Aufgabenliste',(d.listen.aufgaben||[]).map(x=>[x,'']),'Leer.');
 block('Musikgeschmack',Object.keys(d.musik||{}).map(p=>[p+': '+d.musik[p].map(x=>x.name).join(', '),'']),'Noch nichts gelernt.');
 document.getElementById('merk-kurz').textContent=d.termine.length+' Termine · '+d.nachrichten.length+' Nachrichten · '+((d.listen.einkauf||[]).length+(d.listen.aufgaben||[]).length)+' Einträge auf Listen';}).catch(()=>{});}
merkHolen();setInterval(()=>{if(!document.hidden)merkHolen();},10000);
/* eingeklappt oder offen merkt sich der Browser (nur Bequemlichkeit) */
['merk-klappe','log-klappe'].forEach(id=>{const k=document.getElementById(id);try{const w=localStorage.getItem('momo_'+id);if(w!==null)k.open=w==='1';}catch(e){}
 k.addEventListener('toggle',()=>{try{localStorage.setItem('momo_'+id,k.open?'1':'0');}catch(e){}});});
function zaehler(){document.getElementById('zg').textContent=zg;document.getElementById('zb').textContent=zb;}
const es=new EventSource('/ereignisse');window.momoES=es;es.onerror=()=>fetch('/ereignisse',{method:'HEAD'}).then(r=>{if(r.status===401)location.href='/anmelden';}).catch(()=>{});
es.onmessage=e=>{const d=JSON.parse(e.data);if(d.zustand){document.getElementById('zst').textContent=d.zustand;return;}
 const t=d.text||'';
 if(d.art==='sagt'){zg++;zb++;blase('mensch',d.zeit,'gehört · beantwortet',t);vor=hoerPuffer.filter(x=>Date.now()-x.ms<8000).map(x=>x.s);hoerPuffer=[];ablaufListe=null;}
 else if(d.art==='info'&&t.startsWith('gehört, aber ohne')){zg++;blase('ignoriert',d.zeit,'gehört · ohne „Momo“ nicht beantwortet',t.replace(/^gehört, aber ohne „Momo“:\s*/,''));}
 else if(d.art==='verworfen'){zg++;const i=t.lastIndexOf(' – ');blase('verworfen',d.zeit,'verworfen · '+(i>0?t.slice(i+3):'unsicher'),i>0?t.slice(0,i):t);}
 else if(d.art==='antwort'){letzteMomo=blase('momo',d.zeit,'Momo',t);
  const kl=el('details','abl'),su=el('summary','','So entstand die Antwort ('+vor.length+(vor.length===1?' Schritt)':' Schritte)')),ol=el('ol');kl.appendChild(su);kl.appendChild(ol);vor.forEach(x=>schrittMalen(ol,x));kl.hidden=!vor.length;
  letzteMomo.appendChild(kl);ablaufListe=ol;vor=[];
  if(rech&&!rech.fertig&&Date.now()-rech.ms<90000&&!/^(Moment|Sekunde)\b/.test(t)){const a=el('div','antw');a.appendChild(el('b','','Antwort: '));a.appendChild(document.createTextNode(t.replace(/\s+\(erster Satz nach [^)]*\)$/,'')));rech.dom.appendChild(a);rech.fertig=true;}}
 else if(d.art==='gehirn'){if(letzteMomo)letzteMomo.querySelector('.k i').textContent='Momo · gedacht mit '+t;}
 else if(d.art==='ablauf'){schrittDazu('ablauf',d.zeit,t);}
 else if(d.art==='hoert'&&!/jemand spricht/.test(t)){const n=el('div','notiz',d.zeit+' · '+t);G.appendChild(n);hoerPuffer.push({ms:Date.now(),s:{art:'hoert',zeit:d.zeit,text:t}});hoerPuffer=hoerPuffer.slice(-6);}
 else if(d.art==='suche'){rechNeu(d.zeit,t);schrittDazu('suche',d.zeit,t.split(':')[0]);}
 else if(d.art==='web'){const p=t.split('|');if(rech&&Date.now()-rech.ms<60000&&(p[0]==='Treffer'||p[0]==='Seite gelesen'))rechDazu(p);else netz(d.zeit,p[0],p[1]||'',p[2],p[3]);
  if(p[0]!=='Treffer')schrittDazu('web',d.zeit,p[0]+': '+(p[1]||''));}
 else if(d.art==='musik'){netz(d.zeit,'Musik',t);schrittDazu('musik',d.zeit,t);}
 else if(d.art==='werkzeug'||d.art==='alltag'||d.art==='merken'){schrittDazu(d.art,d.zeit,t);if(d.art==='alltag')merkHolen();}
 else if(d.art==='sieht'&&/auf Zuruf|großes Gehirn|schaut für die Antwort/.test(t)){schrittDazu('sieht',d.zeit,t);}
 else if(d.art==='info'&&/Antwortbeginn|Großes Gehirn|Dolmetschen|Lautstärke|Stumm-Modus/.test(t)){schrittDazu('info',d.zeit,t);}
 zaehler();};
document.querySelectorAll('button[data-f]').forEach(b=>b.addEventListener('click',()=>{filter=b.dataset.f;document.querySelectorAll('button[data-f]').forEach(x=>x.setAttribute('aria-pressed',x===b));
 G.querySelectorAll('.b').forEach(x=>{x.style.display=(filter==='alle'||filter===x.dataset.art||(filter==='mensch'&&x.dataset.art==='momo'))?'':'none';});}));
/* Protokoll */
const L=document.getElementById('log');let ab=0,halt=false,zeilen=[];
function klasse(z){return /^\s*Du[ (:]/.test(z)?'du':/Momo \(/.test(z)?'mo':/verworfen|ignoriert|gehört:/.test(z)?'vw':/Traceback|Error|Fehler|!!|antwortet nicht|kein Ton/.test(z)?'fe':'';}
let malenOffen=false;document.addEventListener('selectionchange',()=>{if(malenOffen&&!markiert(L)){malenOffen=false;malen();}});window.addEventListener('pointerup',()=>setTimeout(()=>{if(malenOffen&&!markiert(L)){malenOffen=false;malen();}},50));
function malen(){if(markiert(L)){malenOffen=true;return;}   /* erst neu aufbauen, wenn nichts mehr markiert ist: sonst geht die Markierung alle 2 s verloren */
 const f=document.getElementById('suche').value.trim().toLowerCase(),unten=L.scrollTop+L.clientHeight>=L.scrollHeight-40;L.textContent='';
 zeilen.filter(z=>!f||z[1].toLowerCase().includes(f)).slice(-600).forEach(z=>{const s=el('span',klasse(z[1]));s.appendChild(el('span','zt',z[0]+'  '));s.appendChild(document.createTextNode(z[1]+'\n'));L.appendChild(s);});
 if(unten)L.scrollTop=L.scrollHeight;}
function holen(){if(halt)return;fetch('/log.json?ab='+ab).then(r=>r.ok?r.json():null).then(d=>{if(!d)return;if(d.zeilen.length){d.zeilen.forEach(z=>zeilen.push([z[1],z[2]]));zeilen=zeilen.slice(-1500);ab=d.bis;malen();}}).catch(()=>{});}
document.getElementById('suche').addEventListener('input',malen);
document.getElementById('halt').addEventListener('click',e=>{halt=!halt;e.target.setAttribute('aria-pressed',halt);e.target.textContent=halt?'Weiter':'Anhalten';});
holen();setInterval(holen,2000);
</script></body></html>""".encode()
