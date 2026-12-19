#!/usr/bin/env python3
"""bewegung_seite.py – Dashboard-Seite „Bewegung“: Einstellungen fürs Laufen und Zustand des Rückenmarks.

Ablauf in bewegung_werkstatt.py. Jeder Wert zeigt, was gilt, was die Vorgabe ist und ob er geändert wurde (wie Microduck
`robotctl configure`); ein Klick setzt ihn zurück. Gespeichert wird alles auf einmal, danach startet das Rückenmark neu
(nur stromlos). Technik steht unter „Für Fortgeschrittene“.

Bedient wird Momo nur in der Karte „Momo steuern“ („die komplette Settings oben macht keinen Sinn, die Buttons
drunter aktivieren das auch, hier muss aufgeräumt werden“): ein Zustand, Schalter, die sofort gelten, eine Reihe Knöpfe, und nur
das, was gerade fehlt. Die Schutzschalter stehen darum nicht noch einmal unter „Sicherheit“.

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
.kacheln{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:8px}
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
.lage{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;padding:12px 14px;border-radius:8px;background:var(--mulde);margin:8px 0}.lage b{font-size:20px}
.lage.an{background:color-mix(in srgb,var(--gut) 14%,transparent)}.lage.scharf{background:color-mix(in srgb,var(--krit) 16%,transparent);outline:2px solid var(--krit)}.lage.scharf b{color:var(--krit)}
.fehlt{margin:8px 0;padding:10px 12px 10px 30px;border-radius:8px;background:color-mix(in srgb,var(--warn) 12%,transparent);font-size:14px}
.hinweis{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--warn) 12%,transparent);font-size:14px}
.fehler-box{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--krit) 12%,transparent);font-size:14px}
details>summary{cursor:pointer;font-weight:600;font-size:16px}
.gruppe>summary::after{content:"";width:8px;height:8px;margin:0 4px 4px auto;border:solid var(--leise);border-width:0 2px 2px 0;transform:rotate(45deg);flex:none}.gruppe[open]>summary::after{transform:rotate(-135deg);margin-bottom:-4px}
[hidden]{display:none!important}
@media (max-width:720px){.kacheln{grid-template-columns:repeat(2,minmax(0,1fr))}.temps{grid-template-columns:repeat(2,minmax(0,1fr))}.zeile{grid-template-columns:1fr}.zeile .rechts{justify-content:flex-start}}
@media (prefers-reduced-motion:reduce){.schalter span,.schalter span::after{transition:none}}
</style></head><body>
<header><h1>Bewegung</h1><span class="chip" id="chip">verbinde …</span><span style="flex:1"></span><input type="search" id="suche" placeholder="Einstellung suchen" aria-label="Einstellung suchen"></header>
<main>
<p class="fehler-box" id="fehler" hidden></p>
<p class="hinweis" id="neustart" hidden>Es gibt gespeicherte Änderungen, die erst nach einem Neustart des Rückenmarks gelten. <button class="klein" id="b_neustart">Jetzt neu starten</button></p>

<section class="karte" id="lauf" hidden>
 <h2>Momo steuern</h2>
 <div class="lage" id="l_lage" role="status"><b id="l_art"></b><span id="l_m"></span></div>
 <div class="zeile"><div><div class="titel">Wo ist Momo?</div><div class="hilfe" id="l_ort_h"></div></div><div class="rechts wahl" id="l_ort" role="group" aria-label="Wo ist Momo?"><button data-ort="staender">Im Ständer</button><button data-ort="boden">Auf dem Boden</button></div></div>
 <div id="l_schalter"></div>
 <ul class="fehlt" id="l_fehlt"></ul>
 <div class="knoepfe"><button class="haupt" id="l_hin">Hinstellen</button><button id="l_bal">Balancieren üben</button><button id="l_scharf">Laufen einschalten</button></div>
 <div class="knoepfe halt"><button id="l_halt">Anhalten</button><button class="rot" id="l_stromlos">Beine aus</button></div>
 <div class="knoepfe" id="l_neu" hidden><button class="haupt" id="l_neustart">Rückenmark neu starten</button></div>
 <p class="leise" id="l_f" role="status"></p>
 <div class="zeile"><div><div class="titel">Höchstes Tempo</div><div class="hilfe">Nach jedem Neustart wieder 0,05.</div></div><div class="rechts" id="l_stufen" role="group" aria-label="Höchstes Tempo"></div></div>
 <div class="zeile"><div><div class="titel">Alle Richtungen</div><div class="hilfe">Aus: nur vorwärts. An: auch rückwärts, seitwärts und drehen (rechter Knüppel). Bleibt nach einem Neustart so.</div></div><div class="rechts"><label class="schalter"><input type="checkbox" id="l_alle" aria-label="Alle Richtungen"><span></span></label></div></div>
 <details class="mehr"><summary>Prüfablauf zum Auswerten</summary>
  <p class="leise">Momo läuft von selbst 25 Sekunden mit festen Befehlen: je 5 Sekunden stehen, hin, stehen, zurück, stehen. Zuerst im Ständer mit freien Füßen. Knüppel, jede Taste am Controller und „Anhalten“ brechen ab. „Laufen erlauben“ und „Läufe mitschreiben“ müssen an sein.</p>
  <div class="knoepfe"><button id="l_pa">A: vor und zurück</button><button id="l_pb">B: links und rechts</button><button id="l_pc">C: drehen</button></div></details>
 <details class="mehr" id="l_mess"><summary>Servos vermessen</summary>
  <p class="leise">Momo hängt im Ständer, beide Füße frei, Akku voll. „Im Ständer“ wählen, „Hinstellen“, dann einen Bereich starten. Er bewegt jedes Gelenk einzeln, die anderen halten still: Beine und Arme etwa drei Minuten, Kopf gut eine, Antennen eine halbe. Hände weg, rund um Kopf und Arme frei. Knüppel, jede Taste am Controller und „Anhalten“ brechen ab. Klemmt ein Gelenk, wird sein Bereich stromlos. Für die Beine muss „Läufe mitschreiben“ an sein.</p>
  <div class="knoepfe"><button id="l_vermessen" data-mess="beine">Beine vermessen</button><button id="l_vkopf" data-mess="kopf">Kopf vermessen</button><button id="l_varme" data-mess="arme">Arme vermessen</button><button id="l_vantennen" data-mess="antennen">Antennen vermessen</button></div>
  <ol class="leise" id="l_mess_liste" hidden></ol></details>
 <details class="mehr"><summary>So geht es Schritt für Schritt</summary><ol class="leise">
  <li><b>Im Ständer anfangen:</b> „Im Ständer“ wählen, Beine fast gestreckt, dann „Hinstellen“.</li>
  <li><b>Balancieren:</b> „Auf dem Boden“ wählen und Momo mit einem Seil sichern, vor allem gegen Umfallen nach hinten. „Hinstellen“, dann „Balancieren üben“. Nur leicht anstupsen, nach hinten am wenigsten.</li>
  <li><b>Laufen:</b> 1 m rundum frei, Momo am Seil, Tempo 0,05 und „Alle Richtungen“ aus. Am Controller die <b>Menü-Taste</b> drücken (drei Striche). Momo sagt, dass er scharf ist. Dann den <b>linken Knüppel</b> nach vorn. Klappt das sauber, 0,10. Rückwärts und seitwärts vorerst nicht.</li>
  <li><b>Anhalten:</b> Knüppel loslassen, er steht nach etwa 2 Sekunden. <b>Menü</b> noch einmal schaltet das Laufen aus. <b>Ansicht-Taste</b> 1 Sekunde halten macht die Beine stromlos.</li></ol></details>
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
function feld(f){return (D.felder||[]).find(x=>x.name===f);}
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
const OBEN=['laufen_frei','stop_leitung','hochgehoben_halt','mitschrift'];      // stehen in „Momo steuern“, gelten sofort
function zeichnen(){if(!D)return;
 $('#fehler').hidden=D.verbunden;$('#fehler').textContent=D.fehler||'';
 $('#chip').textContent=D.verbunden?`Rückenmark ${D.fw} verbunden`:'nicht verbunden';$('#chip').className='chip'+(D.verbunden?' an':'');
 $('#neustart').hidden=!D.neu_starten;
 if(!D.verbunden){$('#gruppen').innerHTML='';return;}
 const q=suche.toLowerCase(), passt=f=>!q||(f.titel+' '+f.hilfe+' '+f.name).toLowerCase().includes(q);
 const gruppen=[...new Set(D.felder.map(f=>f.gruppe))];
 $('#gruppen').innerHTML=gruppen.map(g=>{const fs=D.felder.filter(f=>f.gruppe===g&&!OBEN.includes(f.name)&&passt(f));if(!fs.length)return '';
  const inhalt=fs.map(zeileHtml).join('');
  return g==='Für Fortgeschrittene'?`<section class="karte"><details ${q?'open':''}><summary>Für Fortgeschrittene</summary><p class="leise">Werte für Policy und Servos. Werte mit „wie trainiert“ muss die Policy genau so gesehen haben; sie sind hier nur zur Ansicht. Die übrigen lassen sich mit „Vorgabe“ zurückholen.</p>${inhalt}</details></section>`
   :`<section class="karte"><h2>${esc(g)}</h2>${inhalt}</section>`;}).join('');
 const n=Object.keys(neu).length;$('#leiste').hidden=!n;$('#anzahl').textContent=n===1?'1 Änderung':n+' Änderungen';}
function akkuKachel(a){/* 18.12.2026: ab 30 % gelb, ab 15 % rot (wie Momos Ansagen); läuft nur über dem eingestellten Wert */
 if(!a||a.prozent==null)return ['Akku',a&&a.volt!=null?`${zahl(a.volt)} V`:'–','kein Ladestand',''];
 const p=a.prozent,u=(a.volt!=null?`${zahl(a.volt)} V`:'')+(a.laedt?' · wird geladen':p<=15?' · bitte laden':p<=30?' · wird schwach':'');
 return ['Akku',`${p} %`,u,a.laedt?'':p<=15?'krit':p<=30?'warn':''];}
function gesundheit(){const g=G&&G.gesundheit;
 if(!g){$('#kacheln').innerHTML='<div class="kachel"><span class="leise">keine Antwort</span><b>–</b></div>';$('#temps').innerHTML='';return;}
 const ist=g.takt_ist_hz, warnTakt=ist!=null&&ist<g.takt_soll_hz*0.9;
 const k=[['Takt',ist==null?'–':`${zahl(ist)} Hz`,`Soll ${g.takt_soll_hz} Hz`,warnTakt?'warn':''],
  ['größte Schwankung',g.abweichung_ms==null?'–':`${zahl(g.abweichung_ms)} ms`,'letzte 5 s',g.abweichung_ms>10?'warn':''],
  ['verspätete Takte',g.verspaetet,'letzte 5 s',g.verspaetet>0?'warn':''],
  ...(g.lauf_takte?[['spät beim Laufen',`${zahl(Math.round(1000*g.lauf_spaet/g.lauf_takte)/10)} %`,`${g.lauf_spaet} von ${g.lauf_takte} Takten`,g.lauf_spaet>g.lauf_takte*0.01?'warn':'']]:[]),
  ['Busfehler',g.bus_fehler,'seit dem Start',g.bus_fehler>0?'krit':''],
  ['Zustand',MODUS[g.modus]||g.modus||'–',g.sperre?`gesperrt: ${g.sperre}`:'',''],
  akkuKachel(G.akku)];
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
 const gleich=aktion==='speichern'&&Object.keys(neu).every(n=>(D.sofort||[]).includes(n));      // gilt sofort, kein Neustart
 if(!gleich&&neuFrage!==aktion){neuFrage=aktion;setTimeout(()=>{if(neuFrage===aktion)neuFrage=null;},6000);
  $('#m_speichern').textContent='Alle Servos werden stromlos und das Rückenmark startet neu (etwa 10 Sekunden). Momo festhalten oder hinsetzen, dann denselben Knopf noch einmal drücken.';return;}
 neuFrage=null;
 $('#m_speichern').textContent=gleich?'Speichere …':'Speichere und starte neu …';document.querySelectorAll('.leiste button,#b_neustart').forEach(b=>b.disabled=true);
 const r=await post(aktion,daten);document.querySelectorAll('.leiste button,#b_neustart').forEach(b=>b.disabled=false);
 $('#m_speichern').textContent=r.ok?(r.neu_gestartet?'Gespeichert, Rückenmark läuft wieder.':(r.hinweis||'Gespeichert.')):r.fehler;
 if(r.ok){neu={};await alles();}}
$('#b_speichern').onclick=()=>neustartMit('speichern',{werte:neu});
$('#b_neustart').onclick=()=>neustartMit('neustart',{});
const LART={aus:'Beine aus',aufstehen:'Stellt sich hin',bereit:'Steht',vorbereiten:'Macht sich bereit',laufen:'Läuft',auslaufen:'Hält an',balancieren:'Balanciert',vermessen:'Vermessung läuft'};
const GEHT=['vorbereiten','laufen','auslaufen','balancieren','vermessen'];
let LZ=null, meld=null;                    // meld: Antwort auf den letzten Druck, sonst überschreibt sie der nächste Puls
const wirkt=n=>{const f=D&&D.felder&&feld(n);return f?f.wirksam:null;};
const vNum=v=>String(v||'0').split('.').map(Number).reduce((a,x)=>a*1000+(x||0),0);
function sagen(t){meld={t:Date.now(),text:t||''};$('#l_f').textContent=meld.text;}
function fehltListe(l,s){const p=[],ort=D.ort,neu=(D.sofort||[]).length>0;
 if(!neu)p.push(`Das Rückenmark ${esc(D.fw||'?')} ist zu alt, nötig ist ${esc(s.fw_stufen)}. Bis zum Update gehen diese Schalter nur bei ausgeschalteten Beinen.`);
 if(s.beine_offen)p.push('Die Beine sind noch nicht eingerichtet: <a href="/gelenke">Gelenke</a>.');
 if(s.einrichtung_laeuft)p.push('Die Einrichtung auf der Seite Gelenke läuft noch. „Hinstellen“ beendet sie.');
 if(!ort)p.push('Wähle, ob Momo im Ständer hängt oder auf dem Boden steht.');
 if(wirkt('laufen_frei')===false)p.push('Für Balancieren und Laufen „Laufen erlauben“ einschalten.');
 if(wirkt('stop_leitung')&&s.stop_meldet)p.push('Der Hindernis-Sensor vorn meldet „Hindernis“. Ist vorn frei: Kabel prüfen, oder ausschalten, wenn keiner eingebaut ist.');
 const w=mitFehler();if(w||wirkt('mitschrift')===false)p.push(w?`<b>„Läufe mitschreiben“ hat sich selbst ausgeschaltet.</b> ${esc(w)}. Schalter wieder einschalten.`:'<b>Mitschrift ist aus.</b> Von diesem Versuch bleibt nichts zum Auswerten.');
 if(D.ort==='boden'&&l.fuesse&&l.fuesse.length===2&&!l.fuesse.every(Boolean)&&l.modus!=='torque_off')p.push(`Kein Bodenkontakt: ${l.fuesse.some(Boolean)?(l.fuesse[0]?'rechter Fuß':'linker Fuß'):'beide Füße'}. ${l.fuesse.some(Boolean)?'':'Auf dem Boden hält er dann an. '}Steht er doch, die Fußschalter prüfen.`);
 if(s.nur_stehen)p.push('Das aufgespielte Paket kann nur stehen und balancieren, noch nicht laufen.');
 if(!l.controller)p.push('Zum Laufen fehlt der <a href="/controller">Controller</a>. Hinstellen und Balancieren gehen ohne.');
 return p;}
const gelenkName=n=>(D&&D.gelenke_namen||{})[n]||n;
const MESS={beine:'Beine',kopf:'Kopf',arme:'Arme',antennen:'Antennen'};
function messungZeigen(l,steht,ohneBus){const m=l.messung,an=l.art==='vermessen',teil=m&&m.teil||'beine',L=$('#l_mess_liste');
 document.querySelectorAll('[data-mess]').forEach(k=>{const t=k.dataset.mess,dies=an&&t===teil;if(!k.dataset.frage)k.textContent=dies?'Vermessung abbrechen':MESS[t]+' vermessen';
  k.disabled=an?!dies:!steht||l.scharf||ohneBus||(t==='beine'?wirkt('mitschrift')!==true:D.ort!=='staender');});
 const z=m?Object.entries(m.ergebnis||{}).map(([n,t])=>`<li>${esc(gelenkName(n))}: ${esc(t)}</li>`):[];if(an&&m&&m.gelenk)z.push(`<li>${esc(gelenkName(m.gelenk))}: läuft</li>`);
 const h=z.join('');L.hidden=!h;if(L.dataset.h!==h){L.innerHTML=h;L.dataset.h=h;}}
const mitFehler=()=>((G&&G.gesundheit&&G.gesundheit.fehler)||{}).Mitschrift;
function steuernZeigen(){const l=LZ;$('#lauf').hidden=!l||!D;if(!l||!D)return;
 const s=D.stufen||{},geht=GEHT.includes(l.art),steht=l.art==='bereit',frei=wirkt('laufen_frei')===true,strom=l.modus==='stand'||l.modus==='walk',ohneBus=l.bus===false,aus=l.art==='aus';
 $('#l_lage').className='lage'+(l.scharf?' scharf':strom&&!ohneBus?' an':'');
 $('#l_neu').hidden=!ohneBus;
 $('#l_art').textContent=!l.modus?'Keine Verbindung':ohneBus?'Beinservos nicht erreichbar':l.ablauf?'Prüfablauf '+l.ablauf:l.scharf&&!geht?'Scharf':aus&&strom?'Steht':l.art==='laufen'?`Läuft · ${l.cmd[0].toFixed(2).replace('.',',')} m/s`:LART[l.art];
 $('#l_m').textContent=!l.modus?'Das Rückenmark antwortet nicht. Ob die Beine Strom haben, ist unbekannt.':ohneBus?'Ob die Beine noch Kraft haben, ist unbekannt. Momo in den Ständer, dann neu starten.':l.scharf&&!geht?'Mit dem linken Knüppel läuft er los.':l.wartet_mitte?'Knüppel kurz loslassen, dann ist er scharf.':l.meldung&&l.meldung!=='Steht'?l.meldung:'';
 document.querySelectorAll('[data-ort]').forEach(b=>{const an=b.dataset.ort===D.ort;b.classList.toggle('haupt',an);b.setAttribute('aria-pressed',an);b.disabled=geht||!D.verbunden;});
 $('#l_ort_h').textContent=D.ort==='staender'?'Er darf üben, obwohl die Füße keinen Boden haben. Arme gehen auch bei ausgeschalteten Beinen.':D.ort==='boden'?'Hebt ihn jemand hoch, hält er an. Steht er wieder, ist das Laufen von selbst wieder an. Arme gehen nur, wenn er steht.':'';
 const h=['laufen_frei','stop_leitung','mitschrift'].map(n=>feld(n)).filter(Boolean).map(f=>`<div class="zeile"><div><div class="titel">${esc(f.titel)}</div><div class="hilfe">${esc(f.hilfe)}</div></div><div class="rechts"><label class="schalter"><input type="checkbox" data-sofort="${f.name}" ${f.wirksam?'checked':''} ${geht?'disabled':''} aria-label="${esc(f.titel)}"><span></span></label></div></div>`).join('');
 const S=$('#l_schalter');if(S.dataset.h!==h){S.innerHTML=h;S.dataset.h=h;}
 const p=D.verbunden?fehltListe(l,s).map(x=>`<li>${x}</li>`).join(''):'';const F=$('#l_fehlt');F.hidden=!p;if(F.dataset.h!==p){F.innerHTML=p;F.dataset.h=p;}
 $('#l_hin').disabled=!aus||ohneBus||!l.modus;['a','b','c'].forEach(x=>{$('#l_p'+x).disabled=!steht||l.scharf||!frei||wirkt('mitschrift')!==true||ohneBus;});$('#l_bal').disabled=!steht||!frei;$('#l_halt').disabled=!geht&&!l.scharf&&!l.wieder;
 messungZeigen(l,steht,ohneBus);
 $('#l_scharf').disabled=!l.controller||!frei||l.art==='aufstehen'||l.art==='vermessen';if(!$('#l_scharf').dataset.frage)$('#l_scharf').textContent=l.scharf||l.wartet_mitte?'Laufen ausschalten':'Laufen einschalten';
 if(!meld||Date.now()-meld.t>15000)$('#l_f').textContent='';
 const stufen=l.stufen.map(x=>`<button class="klein${x===l.stufe?' haupt':''}" data-stufe="${x}" aria-pressed="${x===l.stufe}" ${geht?'disabled':''}>${x.toFixed(2).replace('.',',')}</button>`).join('')+'<span class="einheit">m/s</span>';
 if($('#l_stufen').dataset.h!==stufen){$('#l_stufen').innerHTML=stufen;$('#l_stufen').dataset.h=stufen;}
 $('#l_alle').checked=l.alle_richtungen;$('#l_alle').disabled=geht;}
async function laufTun(d){let r;try{r=await post('laufen',d);}catch(e){r={fehler:'keine Antwort vom Jetson'};}sagen(r.fehler);if(r.laufen)LZ=r.laufen;steuernZeigen();}
// Alles, was Momo bewegt, braucht einen zweiten Druck. Auf der Seite statt confirm(): Chrome zeigte den Dialog nicht (17.12.2026).
function zweimal(id,frage,tun,ohne){const k=$(id);let uhr=null;const zurueck=()=>{clearTimeout(uhr);uhr=null;k.textContent=k.dataset.text;delete k.dataset.frage;};
 k.onclick=()=>{if(ohne&&ohne())return tun();if(uhr){zurueck();return tun();}k.dataset.text=k.textContent;k.dataset.frage='1';k.textContent=frage;uhr=setTimeout(zurueck,6000);};}
zweimal('#l_hin','Momo aufrecht und festgehalten? Noch einmal drücken',()=>laufTun({tun:'stehen'}));
zweimal('#l_bal','Gesichert? Noch einmal drücken',()=>laufTun({tun:'balancieren'}));
for(const x of 'abc')zweimal('#l_p'+x,'Füße frei oder gesichert? Noch einmal drücken',()=>laufTun({tun:'ablauf',name:x.toUpperCase()}));
document.querySelectorAll('[data-mess]').forEach(k=>zweimal('#'+k.id,k.dataset.mess==='beine'?'Momo im Ständer, Füße frei? Noch einmal drücken':'Momo im Ständer, Hände weg? Noch einmal drücken',()=>laufTun({tun:'vermessen',teil:k.dataset.mess}),()=>LZ&&LZ.art==='vermessen'));
zweimal('#l_neustart','Momo im Ständer? Beine werden schlaff. Noch einmal drücken',async()=>{sagen('Startet neu, etwa 10 Sekunden …');let r;try{r=await post('neustart',{});}catch(e){r={fehler:'keine Antwort vom Jetson'};}await alles();sagen(r.ok?(r.neu_gestartet?'Rückenmark läuft wieder.':r.hinweis):r.fehler);});
zweimal('#l_scharf','Platz frei und Momo gesichert? Noch einmal drücken',()=>laufTun({tun:'scharf'}),()=>LZ&&(LZ.scharf||LZ.wartet_mitte));
$('#l_halt').onclick=()=>laufTun({tun:'anhalten'});$('#l_stromlos').onclick=()=>laufTun({tun:'stromlos'});
async function umlegen(aktion,daten){sagen('Speichere …');let r;try{r=await post(aktion,daten);}catch(e){r={fehler:'keine Antwort vom Jetson'};}await alles();sagen(r.ok?r.hinweis||'Gespeichert.':r.fehler||'nicht gespeichert');}
$('#l_ort').onclick=e=>{const b=e.target.closest('[data-ort]');if(b)umlegen('ort',{ort:b.dataset.ort});};
$('#l_schalter').onchange=e=>{const el=e.target.closest('[data-sofort]');if(!el)return;$('#l_schalter').dataset.h='';
 if(!(D.sofort||[]).includes(el.dataset.sofort)&&LZ&&LZ.modus!=='torque_off'){steuernZeigen();return sagen('Dieses Rückenmark ist zu alt: erst „Beine aus“, dann umlegen.');}
 umlegen('speichern',{werte:{[el.dataset.sofort]:el.checked}});};
$('#l_stufen').onclick=e=>{const b=e.target.closest('[data-stufe]');if(b)laufTun({tun:'einstellen',stufe:+b.dataset.stufe,alle_richtungen:LZ.alle_richtungen});};
$('#l_alle').onchange=e=>laufTun({tun:'einstellen',stufe:LZ.stufe,alle_richtungen:e.target.checked});
async function laufPuls(){if(document.hidden)return;try{LZ=(await (await fetch('/bewegung.json?teil=laufen',{cache:'no-store'})).json()).laufen;steuernZeigen();}catch(e){}}
laufPuls();setInterval(laufPuls,500);
function gradText(x){return x==null?'–':(Math.round(x*10)/10).toFixed(1).replace('.',',')+'°';}
const liveOffen=new Set(matchMedia('(min-width:900px)').matches?['Beine','Kopf','Arme','Antennen']:['Arme']);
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
async function alles(){try{D=await (await fetch('/bewegung.json?teil=alles',{cache:'no-store'})).json();G=D;trimmZeigen(D.trimm);}catch(e){}zeichnen();gesundheit();steuernZeigen();}
async function puls(){if(document.hidden)return;try{G=await (await fetch('/bewegung.json?teil=gesundheit',{cache:'no-store'})).json();}catch(e){}gesundheit();
 if(mitFehler()&&D&&wirkt('mitschrift')===true&&LZ&&['stand','torque_off'].includes(LZ.modus))alles();}      // Schalterstellung nachladen
alles();setInterval(puls,2000);
</script></body></html>""".encode()
