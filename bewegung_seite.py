#!/usr/bin/env python3
"""bewegung_seite.py – Dashboard-Seite „Bewegung“: Einstellungen fürs Laufen und Zustand des Rückenmarks.

Ablauf in bewegung_werkstatt.py. Jeder Wert zeigt, was gilt, was die Vorgabe ist und ob er geändert wurde (wie Microduck
`robotctl configure`); ein Klick setzt ihn zurück. Gespeichert wird alles auf einmal, danach startet das Rückenmark neu
(nur stromlos). Technik steht unter „Für Fortgeschrittene“.

Eingebunden in momo_blick.py: Seite /bewegung, Daten /bewegung.json, Aktionen POST /bewegung/<aktion> (JSON), nur nach Anmeldung.
"""

SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Bewegung</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#f2f1ec;--karte:#fff;--mulde:#f1f3f6;--rand:#e4e2db;--text:#1d1d1f;--leise:#6e6e73;--akzent:#138f8b;--momo:#12a8a1;--gut:#2b8a4a;--warn:#b1621a;--krit:#c4472d;--linie:#c9c7bf}
@media (prefers-color-scheme:dark){:root:not([data-design=hell]){--bg:#141516;--karte:#1d1f21;--mulde:#25282b;--rand:#2e3134;--text:#ecebe6;--leise:#a3a29c;--linie:#45484c}}
:root[data-design=dunkel]{--bg:#141516;--karte:#1d1f21;--mulde:#25282b;--rand:#2e3134;--text:#ecebe6;--leise:#a3a29c;--linie:#45484c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--rand)}h1{font-size:17px;margin:0;font-weight:600}
.chip{padding:3px 10px;border-radius:99px;background:var(--karte);border:1px solid var(--rand);font-size:13px;color:var(--leise)}.chip.an{color:var(--gut);border-color:var(--gut)}
main{max-width:980px;margin:0 auto;padding:16px 16px 96px;display:grid;gap:16px}
.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;padding:14px 16px}.karte h2{font-size:16px;margin:0 0 6px}
.leise{color:var(--leise);font-size:14px}
button{background:transparent;color:var(--text);border:1px solid var(--linie);border-radius:8px;padding:9px 14px;font:inherit;cursor:pointer}
button.haupt{background:var(--akzent);border-color:var(--akzent);color:#fff;font-weight:600}button.klein{padding:4px 10px;font-size:13px}
button:disabled{opacity:.45;cursor:default}button:focus-visible,input:focus-visible{outline:2px solid var(--akzent);outline-offset:2px}
input[type=number],input[type=text],input[type=search]{font:inherit;color:var(--text);background:var(--mulde);border:1px solid var(--rand);border-radius:8px;padding:7px 10px;width:96px;font-variant-numeric:tabular-nums}
input[type=search]{width:220px}input.falsch{border-color:var(--krit)}
.kacheln{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin-top:8px}
.kachel{background:var(--mulde);border-radius:8px;padding:10px 12px}.kachel b{display:block;font-size:22px;font-variant-numeric:tabular-nums}.kachel .leise{font-size:13px}
.kachel.warn b{color:var(--warn)}.kachel.krit b{color:var(--krit)}
.temps{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin-top:10px}
.temp{border:1px solid var(--rand);border-radius:8px;padding:8px 10px;font-size:13px}.temp b{font-size:17px;font-variant-numeric:tabular-nums;display:block}
.temp.warn{border-color:var(--warn)}.temp.krit{border-color:var(--krit);background:color-mix(in srgb,var(--krit) 10%,transparent)}
.zeile{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px 16px;align-items:center;padding:12px 0;border-top:1px solid var(--rand)}
.zeile:first-of-type{border-top:0}.zeile .titel{font-weight:600}.zeile .hilfe{color:var(--leise);font-size:13px}
.zeile .rechts{display:flex;gap:8px;align-items:center;flex-wrap:wrap;justify-content:flex-end}
.zeile .vg{font-size:12px;color:var(--leise);grid-column:1/-1}
.marke{font-size:12px;border-radius:99px;padding:1px 8px;border:1px solid var(--warn);color:var(--warn)}
.marke.offen{border-color:var(--akzent);color:var(--akzent)}
.einheit{color:var(--leise);font-size:13px;min-width:34px}
.schalter{position:relative;width:46px;height:26px;flex:none}.schalter input{opacity:0;width:100%;height:100%;margin:0;cursor:pointer}
.schalter span{position:absolute;inset:0;border-radius:99px;background:var(--linie);pointer-events:none;transition:background .15s}
.schalter span::after{content:"";position:absolute;top:3px;left:3px;width:20px;height:20px;border-radius:50%;background:#fff;transition:transform .15s}
.schalter input:checked+span{background:var(--akzent)}.schalter input:checked+span::after{transform:translateX(20px)}
.leiste{position:fixed;left:0;right:0;bottom:0;padding:12px 16px;background:var(--karte);border-top:1px solid var(--rand);display:flex;gap:10px;align-items:center;justify-content:center;flex-wrap:wrap;z-index:5}
.hinweis{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--warn) 12%,transparent);font-size:14px}
.fehler-box{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--krit) 12%,transparent);font-size:14px}
details>summary{cursor:pointer;font-weight:600;font-size:16px}
[hidden]{display:none!important}
@media (max-width:720px){.kacheln{grid-template-columns:repeat(2,minmax(0,1fr))}.temps{grid-template-columns:repeat(2,minmax(0,1fr))}.zeile{grid-template-columns:1fr}.zeile .rechts{justify-content:flex-start}}
@media (prefers-reduced-motion:reduce){.schalter span,.schalter span::after{transition:none}}
</style></head><body>
<header><h1>Bewegung</h1><span class="chip" id="chip">verbinde …</span><span style="flex:1"></span><input type="search" id="suche" placeholder="Einstellung suchen" aria-label="Einstellung suchen"></header>
<main>
<p class="fehler-box" id="fehler" hidden></p>
<p class="hinweis" id="neustart" hidden>Es gibt gespeicherte Änderungen, die erst nach einem Neustart des Rückenmarks gelten. <button class="klein" id="b_neustart">Jetzt neu starten</button></p>

<section class="karte" id="stufen" hidden>
 <h2>Schritt für Schritt in Betrieb nehmen</h2>
 <p class="leise">Erst im Ständer hinstellen, dann stehen, dann balancieren, erst danach auf dem Boden laufen. Jede Stufe prüft selbst, was fehlt, und stellt es mit einem Knopf richtig ein.</p>
 <ol class="stufen" id="st_liste"></ol>
 <p class="leise" id="st_m" role="status"></p>
</section>

<section class="karte" id="lauf" hidden>
 <h2>Hinstellen und laufen</h2>
 <p><span class="chip" id="l_art"></span> <span id="l_m" role="status"></span></p>
 <div class="knoepfe"><button class="haupt" id="l_ein">Einschalten und hinstellen</button><button id="l_stehen">Nur hinstellen, ohne Controller</button><button id="l_bal">Balancieren üben, ohne Schritte</button></div>
 <div class="knoepfe halt"><button id="l_aus">Anhalten und ausschalten</button><button class="rot" id="l_stromlos">Aus: Beine stromlos machen</button></div>
 <details class="mehr"><summary>So funktioniert es</summary><p class="leise">Am Controller wie im Studio: <b>Menü</b> schaltet scharf, die Beine bekommen Strom und er stellt sich hin. Dann läuft er mit dem <b>linken Knüppel</b> (wenig Ausschlag langsam, viel schnell) und dreht mit dem rechten. Knüppel loslassen: er hält an und steht nach etwa 2 Sekunden. <b>Menü</b> noch einmal: Pause, noch einmal: weiter. <b>Ansicht</b> 1 Sekunde halten: Beine stromlos. A, B, X, Y spielen die vier Lieblingsgesten. Hinstellen geht auch ohne Controller.</p></details>
 <div class="zeile"><div><div class="titel">Höchstes Tempo</div><div class="hilfe">Nach jedem Neustart wieder 0,05.</div></div><div class="rechts" id="l_stufen" role="group" aria-label="Höchstes Tempo"></div></div>
 <div class="zeile"><div><div class="titel">Alle Richtungen</div><div class="hilfe">Aus: nur vorwärts. An: auch rückwärts, seitwärts und drehen (rechter Knüppel).</div></div><div class="rechts"><label class="schalter"><input type="checkbox" id="l_alle" aria-label="Alle Richtungen"><span></span></label></div></div>
 <div class="hinweis" id="l_hoch" hidden></div>
</section>

<section class="karte" id="live">
 <h2>So steht Momo gerade</h2>
 <p class="leise">Winkel jedes Gelenks in Grad wie auf der Seite „Gelenke“, jede Sekunde neu. Beine werden beim Laufen nicht gelesen.</p>
 <div id="live_gruppen"></div>
<div class="knoepfe"><button id="arme_ruhe">Arme in Grundstellung (Ellbogen 45°)</button></div>
 <p class="leise" id="arme_m"></p>
</section>

<section class="karte">
 <h2>Zustand des Rückenmarks</h2>
 <p class="leise">Wie gleichmäßig der Pi rechnet. Aktualisiert alle 2 Sekunden.</p>
 <div class="kacheln" id="kacheln"></div>
 <div class="temps" id="temps"></div>
 <p class="hinweis" id="temps_fehlt" hidden>Servo-Temperaturen sind hier nicht verfügbar: Das Rückenmark kann sie nicht lesen, er warnt also auch nicht vor heißen Servos. Nach dem Laufen Dienst stoppen und mit servo_ping.py nachmessen.</p>
 <p class="leise" id="teile"></p>
</section>

<section class="karte" id="trimm" hidden>
 <h2>Geradeaus laufen</h2>
 <p class="leise">Zieht Momo beim Vorwärtslaufen zur Seite, lenkt dieser Ausgleich dagegen. Läuft er nach rechts weg: Wert um 0,01 erhöhen, nach links: um 0,01 verringern. 0 = aus. Im Stand, rückwärts und beim Drehen auf der Stelle wirkt er nicht.</p>
 <p class="fehler-box" id="t_fehler" hidden></p>
 <div id="t_felder"></div>
 <p><button class="haupt" id="t_ok">Übernehmen</button> <button id="t_start">Startwerte eintragen</button> <button id="t_aus">Ausschalten</button> <span class="leise" id="t_m" role="status"></span></p>
 <p class="leise">Gilt sofort, ohne Neustart. Braucht es mehr als 0,10 oder wackelt er dabei: abbrechen, dann liegt es an etwas anderem.</p>
</section>

<div id="gruppen"></div>
</main>
<div class="leiste" id="leiste" hidden><span id="anzahl"></span><button id="b_verwerfen">Verwerfen</button><button class="haupt" id="b_speichern">Speichern und Rückenmark neu starten</button><span class="leise" id="m_speichern"></span></div>
<script>
const $=s=>document.querySelector(s), esc=t=>String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let D=null, G=null, neu={}, suche='';
const GELENK={right_hip_yaw:'Hüfte drehen R',right_hip_roll:'Hüfte seitlich R',right_hip_pitch:'Hüfte vor R',right_knee:'Knie R',right_ankle:'Knöchel R',
 left_hip_yaw:'Hüfte drehen L',left_hip_roll:'Hüfte seitlich L',left_hip_pitch:'Hüfte vor L',left_knee:'Knie L',left_ankle:'Knöchel L'};
const MODUS={torque_off:'stromlos',stand:'steht',walk:'läuft',pause:'Pause',sit:'sitzt',crouch:'hockt'};
const zahl=v=>v==null?'leer':(typeof v==='number'?String(+v.toFixed(3)).replace('.',','):Array.isArray(v)?v.map(zahl).join(' … '):v===true?'an':v===false?'aus':String(v));
async function post(a,d){const r=await fetch('/bewegung/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d||{})});return r.json();}
function feld(f){return D.felder.find(x=>x.name===f);}
function aktuell(f){return f.name in neu?(neu[f.name]&&neu[f.name].vorgabe?f.vorgabe:neu[f.name]):f.wert;}
function eingabe(f){const s=f.schema,v=aktuell(f),id='e_'+f.name.replace(/\W/g,'_');
 if(s.art==='fest')return `<span class="zahl">${v==null?'aus':esc(zahl(v))}</span> <span class="marke">wie trainiert</span>`;
 if(s.art==='schalter')return `<label class="schalter"><input type="checkbox" data-n="${f.name}" ${v?'checked':''} aria-label="${esc(f.titel)}"><span></span></label>`;
 if(s.art==='achsen')return `<span class="zahl">${esc((v||[]).join(', '))}</span> <a href="/lage">Lagesensor</a>`;
 if(s.art==='bereich')return `<input type="number" step="0.01" data-n="${f.name}" data-i="0" value="${v?v[0]:''}" min="${s.min}" max="0" aria-label="${esc(f.titel)} von"> … <input type="number" step="0.01" data-n="${f.name}" data-i="1" value="${v?v[1]:''}" min="0" max="${s.max}" aria-label="${esc(f.titel)} bis">`;
 if(s.art==='liste')return `<input type="text" data-n="${f.name}" value="${v?v.join(', '):''}" aria-label="${esc(f.titel)}">`;
 const schritt=s.ganz?1:(s.max<=2?0.01:0.1);
 return `<input type="number" step="${schritt}" data-n="${f.name}" value="${v==null?'':v}" min="${s.min}" max="${s.max}" ${s.leer?'placeholder="leer"':''} aria-label="${esc(f.titel)}">`;}
function zeileHtml(f){const offen=f.name in neu, geaendert=offen?!(neu[f.name]&&neu[f.name].vorgabe):f.eigen;
 const s=f.schema, bereich=s.art==='zahl'||s.art==='bereich'||s.art==='liste'?` · erlaubt ${zahl(s.min)} bis ${zahl(s.max)}`:'';
 return `<div class="zeile" data-z="${f.name}"><div><div class="titel">${esc(f.titel)}</div>${f.hilfe?`<div class="hilfe">${esc(f.hilfe)}</div>`:''}</div>
  <div class="rechts">${offen?'<span class="marke offen">nicht gespeichert</span>':geaendert?'<span class="marke">geändert</span>':''}${eingabe(f)}<span class="einheit">${esc(f.einheit)}</span>
  ${geaendert&&s.art!=='achsen'&&s.art!=='fest'?`<button class="klein" data-vg="${f.name}" title="Zurück auf die Vorgabe">Vorgabe</button>`:''}</div>
  <div class="vg">Vorgabe ${esc(zahl(f.vorgabe))}${bereich}${f.wirksam!==undefined&&JSON.stringify(f.wirksam)!==JSON.stringify(f.wert)?` · gilt gerade noch: ${esc(zahl(f.wirksam))}`:''}</div></div>`;}
function hochZeigen(){const f=D.felder&&feld('hochgehoben_halt'),h=$('#l_hoch');h.hidden=!f;if(!f)return;const an=f.wirksam??f.wert;
 h.innerHTML=an?'<b>Hochheben stoppt das Laufen: an.</b> Aufgebockt läuft er so nicht.'
  :'<b>Vor dem ersten Lauf am Boden einschalten: „Hochheben stoppt das Laufen“ ist aus.</b> Nur aufgebockt gehört es aus. <button class="klein" id="l_hoch_b">Zur Einstellung</button>';
 const b=$('#l_hoch_b');if(b)b.onclick=()=>{suche='';$('#suche').value='';zeichnen();document.querySelector('[data-z="hochgehoben_halt"]').scrollIntoView({block:'center'});};}
function zeichnen(){if(!D)return;hochZeigen();
 $('#fehler').hidden=D.verbunden;$('#fehler').textContent=D.fehler||'';
 $('#chip').textContent=D.verbunden?`Rückenmark ${D.fw} verbunden`:'nicht verbunden';$('#chip').className='chip'+(D.verbunden?' an':'');
 $('#neustart').hidden=!D.neu_starten;
 if(!D.verbunden){$('#gruppen').innerHTML='';return;}
 const q=suche.toLowerCase(), passt=f=>!q||(f.titel+' '+f.hilfe+' '+f.name).toLowerCase().includes(q);
 const gruppen=[...new Set(D.felder.map(f=>f.gruppe))];
 $('#gruppen').innerHTML=gruppen.map(g=>{const fs=D.felder.filter(f=>f.gruppe===g&&passt(f));if(!fs.length)return '';
  const inhalt=fs.map(zeileHtml).join('');
  return g==='Für Fortgeschrittene'?`<section class="karte"><details ${q?'open':''}><summary>Für Fortgeschrittene</summary><p class="leise">Werte für Policy und Servos. Werte mit „wie trainiert“ muss die Policy genau so gesehen haben; sie sind hier nur zur Ansicht. Die übrigen lassen sich mit „Vorgabe“ zurückholen.</p>${inhalt}</details></section>`
   :`<section class="karte"><h2>${esc(g)}</h2>${inhalt}</section>`;}).join('');
 const n=Object.keys(neu).length;$('#leiste').hidden=!n;$('#anzahl').textContent=n===1?'1 Änderung':n+' Änderungen';}
function gesundheit(){const g=G&&G.gesundheit;
 if(!g){$('#kacheln').innerHTML='<div class="kachel"><span class="leise">keine Antwort</span><b>–</b></div>';$('#temps').innerHTML='';return;}
 const ist=g.takt_ist_hz, warnTakt=ist!=null&&ist<g.takt_soll_hz*0.9;
 const k=[['Takt',ist==null?'–':`${zahl(ist)} Hz`,`Soll ${g.takt_soll_hz} Hz`,warnTakt?'warn':''],
  ['größte Schwankung',g.abweichung_ms==null?'–':`${zahl(g.abweichung_ms)} ms`,'letzte 5 s',g.abweichung_ms>10?'warn':''],
  ['verspätete Takte',g.verspaetet,'letzte 5 s',g.verspaetet>0?'warn':''],
  ['Busfehler',g.bus_fehler,'seit dem Start',g.bus_fehler>0?'krit':''],
  ['Zustand',MODUS[g.modus]||g.modus||'–',g.sperre?`gesperrt: ${g.sperre}`:'','']];
 $('#kacheln').innerHTML=k.map(([t,w,u,c])=>`<div class="kachel ${c}"><span class="leise">${esc(t)}</span><b>${esc(w)}</b><span class="leise">${esc(u)}</span></div>`).join('');
 const t=g.temp||{}, namen=Object.keys(t).length?Object.keys(GELENK):[];$('#temps_fehlt').hidden=namen.length>0;
 $('#temps').innerHTML=namen.map(n=>{const v=t[n];const c=v==null?'':v>=60?'krit':v>=50?'warn':'';return `<div class="temp ${c}"><span class="leise">${GELENK[n]}</span><b>${v==null?'–':v+' °C'}</b></div>`;}).join('');
 const f=Object.entries(g.fehler||{});$('#teile').textContent=f.length?'Fehlt oder gestört: '+f.map(([n,x])=>n+' ('+x+')').join(' · '):'Alle Teile des Rückenmarks antworten.';}
function lesen(f,el){const s=f.schema;
 if(s.art==='schalter')return el.checked;
 if(s.art==='bereich'){const a=[...document.querySelectorAll(`input[data-n="${f.name}"]`)].map(x=>parseFloat(x.value));return a;}
 if(s.art==='liste')return el.value.split(/[,;\s]+/).filter(Boolean).map(x=>parseFloat(x.replace(',','.')));
 if(el.value===''&&s.leer)return null;return s.ganz?parseInt(el.value,10):parseFloat(el.value);}
function gueltig(f,v){const s=f.schema;const z=x=>typeof x==='number'&&isFinite(x);
 if(s.art==='schalter')return true;if(s.art==='bereich')return v.length===2&&v.every(z)&&s.min<=v[0]&&v[0]<v[1]&&v[1]<=s.max&&v[0]<=0&&v[1]>=0;
 if(s.art==='liste')return v.length>=1&&v.length<=s.anzahl&&v.every(x=>z(x)&&x>=s.min&&x<=s.max);
 if(v===null)return !!s.leer;return z(v)&&v>=s.min&&v<=s.max;}
$('#gruppen').addEventListener('change',e=>{const el=e.target.closest('[data-n]');if(!el)return;const f=feld(el.dataset.n),v=lesen(f,el);
 const ok=gueltig(f,v);document.querySelectorAll(`[data-n="${f.name}"]`).forEach(x=>x.classList.toggle('falsch',!ok));if(!ok)return;
 if(JSON.stringify(v)===JSON.stringify(f.wert))delete neu[f.name];else neu[f.name]=v;zeichnen();});
$('#gruppen').addEventListener('click',e=>{const b=e.target.closest('[data-vg]');if(!b)return;const f=feld(b.dataset.vg);
 if(f.eigen)neu[f.name]={vorgabe:true};else delete neu[f.name];zeichnen();});
$('#suche').addEventListener('input',e=>{suche=e.target.value;zeichnen();});
$('#b_verwerfen').onclick=()=>{neu={};zeichnen();};
let neuFrage=null;
async function neustartMit(aktion,daten){
 if(neuFrage!==aktion){neuFrage=aktion;setTimeout(()=>{if(neuFrage===aktion)neuFrage=null;},6000);
  $('#m_speichern').textContent='Alle Servos werden stromlos und das Rückenmark startet neu (etwa 10 Sekunden). Momo festhalten oder hinsetzen, dann denselben Knopf noch einmal drücken.';return;}
 neuFrage=null;
 $('#m_speichern').textContent='Speichere und starte neu …';document.querySelectorAll('.leiste button,#b_neustart').forEach(b=>b.disabled=true);
 const r=await post(aktion,daten);document.querySelectorAll('.leiste button,#b_neustart').forEach(b=>b.disabled=false);
 $('#m_speichern').textContent=r.ok?(r.neu_gestartet?'Gespeichert, Rückenmark läuft wieder.':(r.hinweis||'Gespeichert.')):r.fehler;
 if(r.ok){neu={};await alles();}}
$('#b_speichern').onclick=()=>neustartMit('speichern',{werte:neu});
$('#b_neustart').onclick=()=>neustartMit('neustart',{});
const LART={aus:'aus',aufstehen:'stellt sich hin',bereit:'steht bereit',vorbereiten:'macht sich bereit',laufen:'läuft',auslaufen:'hält an',balancieren:'balanciert mit der Policy'};let LZ=null;
function laufZeigen(l){LZ=l;try{stufenZeigen();}catch(e){}$('#lauf').hidden=!l;if(!l)return;const an=l.art!=='aus',geht=['vorbereiten','laufen','auslaufen','balancieren'].includes(l.art);
 $('#l_art').textContent=LART[l.art]+(l.art==='laufen'?' · '+l.cmd[0].toFixed(2).replace('.',',')+' m/s':'');$('#l_art').className='chip'+(an?' an':'');
 $('#l_m').textContent=laufFehler&&Date.now()-laufFehler.t<15000?laufFehler.text:(l.meldung||(l.controller?'':'Kein Controller verbunden'));
 const stufen=l.stufen.map(s=>`<button class="klein${s===l.stufe?' haupt':''}" data-stufe="${s}" aria-pressed="${s===l.stufe}" ${geht?'disabled':''}>${s.toFixed(2).replace('.',',')}</button>`).join('')+'<span class="einheit">m/s</span>';
 if($('#l_stufen').dataset.h!==stufen){$('#l_stufen').innerHTML=stufen;$('#l_stufen').dataset.h=stufen;}
 $('#l_alle').checked=l.alle_richtungen;$('#l_alle').disabled=geht;$('#l_ein').disabled=an||!l.controller;$('#l_ein').hidden=!l.controller;$('#l_stehen').disabled=an;$('#l_stehen').classList.toggle('haupt',!l.controller);$('#l_aus').disabled=!an;$('#l_bal').disabled=l.art!=='bereit';}
let laufFehler=null;   // sonst überschreibt laufPuls die Ablehnung nach 0,5 s und man sieht nie, warum nichts passiert
async function laufTun(d){let r;try{r=await post('laufen',d);}catch(e){r={fehler:'keine Antwort vom Jetson'};}laufFehler=r.fehler?{t:Date.now(),text:r.fehler}:null;if(r.laufen)laufZeigen(r.laufen);}
// 17.12.2026: confirm() kam in Chrome nicht, der Knopf tat still nichts. Bestätigen wie bei „Nur hinstellen“ mit zweitem Druck.
let einFrage=null;$('#l_ein').onclick=()=>{const k=$('#l_ein');
 if(einFrage){clearTimeout(einFrage);einFrage=null;k.textContent='Einschalten und hinstellen';laufTun({tun:'ein'});return;}
 k.textContent='Momo aufrecht und festgehalten? Dann noch einmal drücken';$('#l_m').textContent='Die Beinservos bekommen Strom und Momo stellt sich hin. Laufen danach mit dem linken Knüppel.';
 einFrage=setTimeout(()=>{einFrage=null;k.textContent='Einschalten und hinstellen';},6000);};
// Bestätigen auf der Seite statt confirm(): manche Browser zeigen den Dialog nicht und liefern still „Abbrechen“ (16.12.2026)
let stehenFrage=null;$('#l_stehen').onclick=()=>{const k=$('#l_stehen');
 if(stehenFrage){clearTimeout(stehenFrage);stehenFrage=null;k.textContent='Nur hinstellen, ohne Controller';laufTun({tun:'stehen'});return;}
 k.textContent='Momo aufrecht und festgehalten? Dann noch einmal drücken';$('#l_m').textContent='Die Beinservos bekommen Strom, er stellt sich hin, ohne zu laufen.';
 stehenFrage=setTimeout(()=>{stehenFrage=null;k.textContent='Nur hinstellen, ohne Controller';},6000);};
let balFrage=null;$('#l_bal').onclick=()=>{const k=$('#l_bal');
 if(balFrage){clearTimeout(balFrage);balFrage=null;k.textContent='Balancieren üben, ohne Schritte';laufTun({tun:'balancieren'});return;}
 k.textContent='Halteseil dran, Hand am Akku? Dann noch einmal drücken';$('#l_m').textContent='Die Policy gleicht im Stand aus, macht aber keine Schritte. Braucht „Laufen freigeben“. Ende mit „Anhalten und ausschalten“.';
 balFrage=setTimeout(()=>{balFrage=null;k.textContent='Balancieren üben, ohne Schritte';},6000);};
$('#l_aus').onclick=()=>laufTun({tun:'aus'});$('#l_stromlos').onclick=()=>laufTun({tun:'stromlos'});
$('#l_stufen').onclick=e=>{const b=e.target.closest('[data-stufe]');if(b)laufTun({tun:'einstellen',stufe:+b.dataset.stufe,alle_richtungen:LZ.alle_richtungen});};
$('#l_alle').onchange=e=>laufTun({tun:'einstellen',stufe:LZ.stufe,alle_richtungen:e.target.checked});
async function laufPuls(){if(document.hidden)return;try{laufZeigen((await (await fetch('/bewegung.json?teil=laufen',{cache:'no-store'})).json()).laufen);}catch(e){}}
laufPuls();setInterval(laufPuls,500);
function gradText(x){return x==null?'–':(Math.round(x*10)/10).toFixed(1).replace('.',',')+'°';}
const liveOffen=new Set(matchMedia('(min-width:900px)').matches?['Beine','Kopf','Arme']:['Arme']);
function liveZeigen(d){const Z=$('#live_gruppen');if(!d||!d.gruppen){Z.textContent='keine Daten';return;}
 Z.innerHTML=d.gruppen.map(g=>{const arm=g.name==='Arme',bein=g.name==='Beine';
  return `<details class="gruppe" data-g="${esc(g.name)}" ${liveOffen.has(g.name)?'open':''}><summary>${esc(g.name)} <span class="chip${g.strom?' an':''}">${g.strom?'haben Strom':'stromlos'}</span>${g.grund?' <span class="leise">'+esc(g.grund)+'</span>':''}</summary>
  <table><tr><th>Gelenk</th><th>jetzt</th>${arm?'<th>soll</th>':''}${bein?'<th>Wärme</th>':''}</tr>`+
  g.gelenke.map(j=>`<tr><td>${esc(j.titel)}</td><td>${gradText(j.grad)}</td>${arm?'<td>'+gradText(j.ziel)+'</td>':''}${bein?'<td>'+(j.temp==null?'–':j.temp+' °C')+'</td>':''}</tr>`).join('')+'</table></details>';}).join('');
 Z.querySelectorAll('details').forEach(x=>x.addEventListener('toggle',()=>{x.open?liveOffen.add(x.dataset.g):liveOffen.delete(x.dataset.g);}));}
async function livePuls(){if(document.hidden)return;try{liveZeigen(await (await fetch('/bewegung.json?teil=gelenke',{cache:'no-store'})).json());}catch(e){}}
livePuls();setInterval(livePuls,1000);
$('#arme_ruhe').onclick=async()=>{let r;try{r=await post('arme',{});}catch(e){r={fehler:'keine Antwort vom Jetson'};}$('#arme_m').textContent=r.ok?'Arme fahren langsam in die Grundstellung und halten sie.':r.fehler;};
function trimmZeigen(t){$('#trimm').hidden=!t;if(!t)return;$('#t_fehler').hidden=!t.fehler;$('#t_fehler').textContent=t.fehler||'';
 $('#t_felder').innerHTML=t.vx.map((v,i)=>`<div class="zeile"><div class="titel">Bei ${v.toFixed(2).replace('.',',')} m/s</div><div class="rechts"><input type="number" step="0.01" min="${-t.grenze}" max="${t.grenze}" value="${t.wz[i]}" data-t aria-label="Ausgleich bei ${v} m/s"><span class="einheit">rad/s</span></div></div>`).join('');}
const trimmFelder=()=>[...document.querySelectorAll('[data-t]')];
async function trimmSetzen(wz){$('#t_m').textContent='';let r;try{r=await post('trimm',{wz});}catch(e){r={ok:false,fehler:'keine Antwort vom Jetson'};}
 if(r.ok){D.trimm=r.trimm;trimmZeigen(r.trimm);}$('#t_m').textContent=r.ok?(r.trimm.an?'Übernommen, gilt ab jetzt.':'Ausgleich ist aus.'):r.fehler;}
$('#t_ok').onclick=()=>{const f=trimmFelder();f.forEach(x=>x.classList.toggle('falsch',x.value===''||!x.checkValidity()&&!x.validity.stepMismatch));
 if(f.some(x=>x.classList.contains('falsch'))){$('#t_m').textContent='Erlaubt ist −0,10 bis 0,10.';return;}trimmSetzen(f.map(x=>parseFloat(x.value)));};
$('#t_aus').onclick=()=>trimmSetzen(D.trimm.vx.map(()=>0));
$('#t_start').onclick=()=>{trimmFelder().forEach((x,i)=>{x.value=D.trimm.start[i];x.classList.remove('falsch');});$('#t_m').textContent='Eingetragen, gilt erst nach „Übernehmen“.';};
/* Teststufen: Voraussetzungen prüfen, in Alltagssprache sagen, was fehlt, mit einem Knopf einstellen.
   Einstellungen speichern startet das Rückenmark neu (Beine stromlos): darum Bestätigung mit zweitem Druck auf der Seite. */
const vNum=v=>String(v||'0').split('.').map(Number).reduce((a,x)=>a*1000+(x||0),0);
function wertVon(n){const f=D&&D.felder?D.felder.find(x=>x.name===n):null;return f?f.wert:null;}
function wirkt(n){const f=D&&D.felder?D.felder.find(x=>x.name===n):null;return f?f.wirksam:null;}
let stFrage=null;
function stKnopf(id,text){return `<button data-st="${id}">${esc(stFrage===id?'Momo festhalten? Dann noch einmal drücken':text)}</button>`;}
const ST_TUN={};
function stufenZeigen(){const K=$('#stufen');if(!D||!D.verbunden){K.hidden=true;return;}K.hidden=false;
 const s=D.stufen||{},l=LZ||{},art=l.art||'aus',fw=D.fw||'?',aktuell=vNum(fw)>=vNum(s.fw_stufen||'1.3.17');
 const steht=['bereit','vorbereiten','laufen','auslaufen','balancieren'].includes(art);
 const P=[];  // je Stufe: {titel, punkte:[[ok,text,knopf?]], fertig}
 const hoch=wirkt('hochgehoben_halt'), frei=wirkt('laufen_frei'), stop=wirkt('stop_leitung');
 Object.keys(ST_TUN).forEach(k=>delete ST_TUN[k]);
 const k=(id,text,f)=>{ST_TUN[id]=f;return stKnopf(id,text);};
 const v1=[[aktuell,aktuell?`Rückenmark ${fw} ist aktuell.`:`Rückenmark ${fw} ist zu alt, nötig ist ${s.fw_stufen}. Das Rückenmark-Update aufspielen (Anleitung „Rückenmark aktualisieren“).`],
  [!s.beine_offen,s.beine_offen?'Die Beine sind noch nicht fertig eingerichtet. Erst auf der Seite <a href="/gelenke">Gelenke</a> die Beine fertig machen.':'Die Beine sind eingerichtet und gespeichert.'+((s.gelenke_offen||[]).length?` Noch offen, fürs Stehen aber nicht nötig: ${esc((s.gelenke_offen||[]).join(', '))}.`:'')],
  [!s.einrichtung_laeuft,s.einrichtung_laeuft?'Die Einrichtung auf der Seite Gelenke läuft noch. Hinstellen beendet sie.':'Keine Einrichtung offen.'],
  [hoch===false,hoch===false?'„Hochheben stoppt das Laufen“ ist aus: richtig für den Ständer.':'„Hochheben stoppt das Laufen“ ist an. Im Ständer haben die Füße keinen Boden, er würde sofort anhalten.',hoch===false?'':k('hoch_aus','Für den Ständer ausschalten',()=>setzen({hochgehoben_halt:false}))],
  // Ab Werk ist der Sensor vorn an. Ausschalten nur anbieten, wenn er gerade
  // dauernd „Hindernis“ meldet, obwohl vorn frei ist: dann fehlt er oder sein Kabel.
  stop?(s.stop_meldet?[false,'Der Hindernis-Sensor vorn meldet gerade „Hindernis“. Ist vorn wirklich frei, dann ist er nicht angeschlossen oder nicht eingebaut. Kabel prüfen. Hast du keinen eingebaut:',k('stop_aus','Ich habe keinen Sensor vorn: ausschalten',()=>setzen({stop_leitung:false}))]
   :[true,'Hindernis-Sensor vorn ist an und meldet freie Bahn.'])
   :[true,'Hindernis-Sensor vorn ist ausgeschaltet. Momo hält dann nicht von selbst vor Hindernissen.',k('stop_an','Sensor ist eingebaut: einschalten',()=>setzen({stop_leitung:true}))]];
 P.push({titel:'Vorbereiten im Ständer',punkte:v1,fertig:aktuell&&!s.beine_offen&&hoch===false&&!(stop&&s.stop_meldet)});
 P.push({titel:'Hinstellen',punkte:[[steht,steht?'Er steht in der Stehpose, die Beine haben Strom.':'Momo in den Ständer hängen, Beine fast gestreckt. Dann:',steht?'':k('hin','Hinstellen',()=>laufTun({tun:'stehen'}))]],fertig:steht});
 const v3=[[frei===true,frei===true?'Laufen ist freigegeben.':'Zum Balancieren muss „Laufen freigeben“ an sein. Das Rückenmark startet dabei neu, danach noch einmal hinstellen.',frei===true?'':k('frei','Laufen freigeben',()=>setzen({laufen_frei:true}))]];
 if(s.nur_stehen===false)v3.push([true,`Achtung: Das Paket ${s.modell||''} kann auch gehen. Im Ständer laufen die Beine in der Luft mit.`]);
 v3.push([art==='balancieren',art==='balancieren'?'Balanciert gerade. Ende mit „Anhalten und ausschalten“.':(steht&&frei===true?'Dann:':'Danach kommt hier der Knopf „Balancieren üben“.'),art==='balancieren'||!steht||frei!==true?'':k('bal','Balancieren üben',()=>laufTun({tun:'balancieren'}))]);
 P.push({titel:'Balancieren',punkte:v3,fertig:art==='balancieren'});
 const kann=s.nur_stehen===false;
 P.push({titel:'Laufen auf dem Boden',punkte:[[kann,kann?'Das Paket kann gehen.':s.nur_stehen==null?'Ob das aufgespielte Paket gehen kann, meldet erst das aktuelle Rückenmark.':`Das aufgespielte Paket${s.modell?' ('+s.modell+')':''} ist nur fürs Stehen und Balancieren trainiert. Laufen kommt mit einem Lauf-Paket.`],
  ...(kann?[[hoch===true,hoch===true?'„Hochheben stoppt das Laufen“ ist an: richtig für den Boden.':'Auf dem Boden gehört „Hochheben stoppt das Laufen“ wieder an.',hoch===true?'':k('hoch_an','Für den Boden einschalten',()=>setzen({hochgehoben_halt:true}))],
   [true,'Auf den Boden stellen, Menü-Taste am Controller, dann linker Knüppel.']]:[])],fertig:false});
 let erste=P.findIndex(x=>!x.fertig);
 $('#st_liste').innerHTML=P.map((x,i)=>`<li class="${x.fertig?'fertig':i===erste?'jetzt':''}"><b>${i+1}. ${esc(x.titel)}</b>${x.fertig?' <span class="chip an">erledigt</span>':''}<ul>`+
  x.punkte.map(p=>`<li class="${p[0]?'gut':'fehlt'}">${p[1]}${p[2]?' '+p[2]:''}</li>`).join('')+'</ul></li>').join('');}
$('#st_liste').addEventListener('click',e=>{const b=e.target.closest('[data-st]');if(!b)return;const id=b.dataset.st,f=ST_TUN[id];if(!f)return;
 if(stFrage!==id){stFrage=id;b.textContent='Momo festhalten? Dann noch einmal drücken';setTimeout(()=>{if(stFrage===id){stFrage=null;stufenZeigen();}},6000);return;}
 stFrage=null;b.disabled=true;f();});
async function setzen(werte){$('#st_m').textContent='Speichere, das Rückenmark startet neu (etwa 10 Sekunden) …';let r;
 try{r=await post('speichern',{werte});}catch(e){r={fehler:'keine Antwort vom Jetson'};}
 $('#st_m').textContent=r.ok?'Gespeichert. Das Rückenmark läuft wieder, die Beine sind stromlos.':(r.fehler||'nicht gespeichert');await alles();}
async function alles(){try{D=await (await fetch('/bewegung.json?teil=alles',{cache:'no-store'})).json();G=D;trimmZeigen(D.trimm);}catch(e){}zeichnen();gesundheit();stufenZeigen();}
async function puls(){if(document.hidden)return;try{G=await (await fetch('/bewegung.json?teil=gesundheit',{cache:'no-store'})).json();}catch(e){}gesundheit();}
alles();setInterval(puls,2000);
</script></body></html>""".encode()
