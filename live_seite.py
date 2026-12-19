#!/usr/bin/env python3
"""live_seite.py – Seite „Live“ der Live-Ansicht.

Von oben nach unten, so wie man es bei einer Vorführung erklärt:
  Das sieht er            Kamerabild mit Rahmen um das erkannte Gesicht
  Gespräch                Sprechblasen (Mensch links, Momo rechts), Eingabe per Tastatur oder Mikrofon des Handys
  So entsteht eine Antwort  Hören → Denken → Nachschlagen → Sprechen: welches Modell, wo es rechnet; der Schritt, der gerade
                          arbeitet, leuchtet. Darunter, was sonst noch mitläuft (Gesichter, Gegenstände, Merken …)
  So geht es ihm          Leistung, Arbeitsspeicher, Wärme, WLAN (Kurzfassung der Seite „Körper“)
  Im Internet             was er sucht, öffnet und abspielt
  Gedanken                alle Ereignisse der Reihe nach (aufklappbar)
Daten: /ereignisse (Ereignis-Strom), /vital.json. Aussehen und Rahmen: web/momo.css, web/momo.js.
Spracheingabe: der Browser nimmt auf (nur über HTTPS erlaubt), schickt die Aufnahme an /sprache; verstanden wird sie auf
dem Jetson mit demselben Whisper wie das Mikrofon. Nichts geht an einen Sprachdienst im Internet.
"""

SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Live</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#eef0f3;--karte:#fff;--mulde:#f1f3f6;--rand:#dde1e7;--text:#0f1114;--leise:#555c68;--stumm:#6b7280;--akzent:#0b7f79;--momo:#12a8a1;--auf:#001b1a;--gold:#8a5d00;--gut:#1e8a4a;--warn:#a86008;--krit:#c2341d;--v-momo:#5fe3df}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}
header{padding:16px}h1{margin:0}
main{display:flex!important;flex-direction:column;gap:22px}
main h2{margin:0;font-size:15px}main h2 small{margin-left:auto;text-align:right;font-weight:400}
.zwei{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(0,1fr);gap:var(--luecke,22px);align-items:stretch}
.karte{display:flex;flex-direction:column;min-width:0}
.innen{padding:0 var(--pk,20px) var(--pk,20px);display:flex;flex-direction:column;gap:12px;flex:1;min-height:0}
.bild{position:relative;border-radius:14px;overflow:hidden;aspect-ratio:16/9;width:100%;background:#101418;margin-top:auto;margin-bottom:auto}
.bild img{display:block;width:100%;height:100%;object-fit:contain;background:#101418;border:0}
#box{position:absolute;border:2px solid var(--v-momo);border-radius:12px;display:none}
.wbox{position:absolute;border:2px solid var(--v-momo);border-radius:12px;pointer-events:none}
.tvbox{position:absolute;border:2px dashed #f2b544;border-radius:10px;pointer-events:none}
.tvbox span{position:absolute;left:-2px;top:-26px;background:#f2b544;color:#1c1400;font-weight:600;font-size:12.5px;padding:2px 8px;border-radius:8px;white-space:nowrap}
#box span,.wbox span{position:absolute;left:-2px;top:-28px;background:var(--v-momo);color:#001b1a;font-weight:600;font-size:13px;padding:2px 9px;border-radius:8px;white-space:nowrap}
#merkfrage{background:color-mix(in srgb,var(--momo) 14%,var(--karte));border-radius:14px;padding:12px 14px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:14px}
#merkfrage b{flex:1 1 180px;font-weight:600}#merkfrage button{padding:0 14px;cursor:pointer;font:inherit}
#verlauf{flex:1 1 0;min-height:220px;max-height:46vh;overflow-y:auto;display:flex;flex-direction:column;gap:8px;scrollbar-width:thin;padding-right:2px}
#verlauf>:first-child{margin-top:auto}
.blase{max-width:88%;padding:9px 13px;border-radius:16px;font-size:15px;line-height:1.4;overflow-wrap:anywhere;-webkit-user-select:text;user-select:text;cursor:text}
.blase small{display:block;font-size:12px;opacity:.75;margin-bottom:1px;font-variant-numeric:tabular-nums}
.blase.mensch{align-self:flex-start;background:var(--mulde);border-bottom-left-radius:5px}
.blase.momo{align-self:flex-end;background:var(--momo);color:var(--auf);border-bottom-right-radius:5px}
.blase.tat{align-self:center;max-width:100%;background:none;color:var(--leise);font-size:13.5px;padding:2px 0;display:flex;gap:7px;align-items:center}
.sagen{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;padding:0;border:0;margin:0}
.sagen input{grid-column:1;min-width:0;width:100%;padding:10px 12px;font:inherit}
.sagen #mikro{grid-column:2}
.sagen .stumm{grid-column:1/-1;display:flex;align-items:center;gap:10px;min-height:44px;cursor:pointer;color:var(--leise)}
.sagen .stumm input{flex:none;appearance:none;-webkit-appearance:none;width:44px;height:24px;min-width:0;min-height:0!important;padding:0;border:1px solid var(--rand)!important;border-radius:99px!important;background:var(--mulde);position:relative;cursor:pointer;margin:0;transition:background .2s}
.sagen .stumm input::after{content:"";position:absolute;left:2px;top:2px;width:18px;height:18px;border-radius:50%;background:var(--text);transition:transform .2s}
.sagen .stumm input:checked{background:var(--momo);border-color:var(--momo)!important}.sagen .stumm input:checked::after{transform:translateX(20px);background:var(--auf,#fff)}
.sagen .stumm b{color:var(--text);font-weight:600}.sagen .stumm small{font-size:13px}
@media(prefers-reduced-motion:reduce){.sagen .stumm input,.sagen .stumm input::after{transition:none}}
.sagen .tun{grid-column:1/-1;display:flex;gap:8px}.sagen .tun button{flex:1 1 0}
.sagen button{min-width:44px;height:44px;display:grid;place-items:center;padding:0 14px;white-space:nowrap;font:inherit;cursor:pointer}
#mikro[aria-pressed=true]{background:var(--momo);color:var(--auf);border-color:var(--momo)}
#mikro-hinweis{margin:0;font-size:13px;color:var(--leise)}#mikro-hinweis:empty{display:none}
/* So entsteht eine Antwort: vier Schritte, verbunden durch eine Linie. Der Schritt, der gerade arbeitet, leuchtet türkis. */
.ablauf{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:0 var(--pk,20px)}
.schritt{position:relative;display:flex;flex-direction:column;gap:12px;min-width:0}
.schritt::before{content:"";position:absolute;left:60px;right:calc(-1*var(--pk,20px) + 8px);top:25px;height:2px;border-radius:1px;background:var(--rand)}
.schritt:last-child::before{display:none}
.schritt .lauf{position:absolute;left:60px;top:21px;width:10px;height:10px;border-radius:50%;background:var(--momo);opacity:0}
.knopf{flex:none;width:52px;height:52px;border-radius:17px;display:grid;place-items:center;background:var(--mulde);color:var(--leise);position:relative;z-index:1;transition:background-color .3s,color .3s,box-shadow .3s}
.schritt.an .knopf{background:var(--momo);color:var(--auf);box-shadow:0 0 0 6px color-mix(in srgb,var(--momo) 22%,transparent)}
.schritt .name{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font:500 14px/1.3 var(--kopf,inherit)}
.schritt .jetzt{font:600 12px/1 var(--lese,inherit);color:var(--auf);background:var(--v-momo);border-radius:99px;padding:4px 8px;display:none}.schritt.an .jetzt{display:inline-block}
.schritt p{margin:4px 0 0;font-size:14px;color:var(--leise);line-height:1.4}
.schritt p strong{color:var(--text);font-weight:600;display:block;overflow-wrap:anywhere}
.schritt p span{display:block;font-size:13px}
.ort{display:inline-flex!important;align-items:center;gap:6px;font-size:13px;margin-top:2px}.ort.selbst{color:var(--gut)}.ort.fern{color:var(--gold)}
.auch{display:grid;grid-template-columns:repeat(auto-fill,minmax(270px,1fr));gap:8px var(--pk,20px);font-size:13.5px;color:var(--leise);border-top:1px solid var(--rand);padding-top:14px;margin-top:6px}
.auch:empty{display:none}
.auch span{display:grid;grid-template-columns:18px minmax(0,1fr);gap:1px 8px;align-items:start}.auch span .ic{margin-top:2px}.auch b{color:var(--text);font-weight:600;grid-column:2}.auch em{font-style:normal;grid-column:2;overflow-wrap:anywhere}.auch .an .ic,.auch .an b{color:var(--akzent)}
.werte{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px}
.wert{min-width:0}.wert b{display:block;font:700 24px/1.15 var(--kopf,inherit);letter-spacing:-.02em;font-variant-numeric:tabular-nums;white-space:nowrap}
.wert b u{text-decoration:none;font:400 13.5px var(--lese,inherit);letter-spacing:0;color:var(--leise);margin-left:4px}
.wert>span{font-size:13.5px;line-height:1.35;color:var(--leise);display:block}
.wert .strich{margin:8px 0 6px}.strich i.gold{background:var(--warn)}
.neben{font-size:14px;color:var(--leise);display:flex;gap:8px;align-items:center;margin:0;border-top:1px solid var(--rand);padding-top:12px}
.netz{list-style:none;margin:0;padding:0;display:flex;flex-direction:column}
.netz li{display:grid;grid-template-columns:20px minmax(0,1fr) auto;gap:10px;padding:10px 0;border-bottom:1px solid var(--rand);font-size:14px;align-items:center}
.netz li:first-child{padding-top:0}.netz li:last-child{border-bottom:0;padding-bottom:0}.netz li .ic{color:var(--leise)}
.netz li span,.netz li a{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:inherit;text-decoration:none}.netz li a:hover{text-decoration:underline}
.netz li time{color:var(--leise);font-variant-numeric:tabular-nums;font-size:13px}
.leer{color:var(--stumm);font-size:14px}
details.gedanken{padding:0;display:block}details.gedanken summary{cursor:pointer;padding:16px var(--pk,20px);font-weight:600;list-style-position:inside}
#log{max-height:46vh;overflow-y:auto;padding:0 var(--pk,20px) 14px}
#log .z{padding:5px 0;border-bottom:1px solid var(--rand);display:grid;grid-template-columns:70px 96px minmax(0,1fr);gap:8px;font-size:13.5px}
#log .t,#log .a{color:var(--leise);font-variant-numeric:tabular-nums}#log .x{overflow-wrap:anywhere}
@media(max-width:1280px){.werte{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:1000px){.zwei{grid-template-columns:1fr}.ablauf{grid-template-columns:1fr;gap:18px}
 .schritt{flex-direction:row;gap:14px;align-items:flex-start}.schritt::before{left:25px;right:auto;top:56px;bottom:-14px;width:2px;height:auto}.schritt .lauf{display:none}
 .schritt p{margin-top:2px}main h2 small{flex:1 0 100%;margin:0;text-align:left}#verlauf{max-height:52vh}
 #log .z{grid-template-columns:62px minmax(0,1fr)}#log .a{display:none}}
@media(min-width:600px) and (max-width:1000px){.ablauf{grid-template-columns:repeat(2,minmax(0,1fr))}.schritt::before{display:none}.werte{grid-template-columns:repeat(4,minmax(0,1fr))}}
#musikzeile .innen{display:flex;flex-direction:row;align-items:center;gap:14px;padding:10px var(--pk,20px)}#musikzeile[hidden]{display:none}.mz-icon{color:var(--akzent);display:flex;flex:none}
.mz-text{min-width:0;flex:1;display:flex;flex-direction:column;text-align:left}.mz-text b{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.mz-text small{color:var(--leise);font-size:12.5px}
.mz-tasten{display:flex;gap:8px;flex:none}.mz-tasten button:disabled{opacity:.35;cursor:default}.mz-tasten button{width:44px;height:44px;display:grid;place-items:center;border-radius:12px;border:1px solid var(--rand);background:transparent;color:var(--text);cursor:pointer}
.mz-tasten button:hover{border-color:var(--akzent);color:var(--akzent)}.mz-tasten button:focus-visible{outline:2px solid var(--akzent);outline-offset:2px}
details.mehr{margin-top:2px}details.mehr summary{cursor:pointer;color:var(--leise);font-size:13px;padding:2px 0;min-height:28px}details.mehr[open] summary{margin-bottom:6px}
.schritt p span.alt{display:none}
</style></head><body>
<header><h1>Momo – was er sieht und denkt</h1></header>
<main>
<div class="zwei">
 <section class="karte"><h2>Das sieht er</h2><div class="innen"><div class="bild"><img src="/strom" alt="Kamerabild von Momo"><div id="box"><span></span></div></div></div></section>
 <section class="karte"><h2>Gespräch</h2><div class="innen rede"><div id="verlauf" aria-live="polite"><div class="blase tat" id="verlauf-leer">Noch still. Sag „Momo“ oder schreib ihm unten.</div></div>
  <div id="merkfrage" hidden><b id="merkfrage-text"></b><button type="button" class="haupt" id="merk-ja">Ja, einverstanden</button><button type="button" id="merk-nein">Nein</button></div>
  <form class="sagen" id="konsole"><input id="eingabe" maxlength="500" aria-label="Momo etwas sagen" placeholder="Momo etwas sagen …" autocomplete="off" enterkeyhint="send">
   <button type="button" id="mikro" aria-pressed="false" aria-label="Sprechen: die Aufnahme geht an Momo" title="Sprechen"></button>
   <div class="tun"><button type="submit" class="haupt" data-art="sagen">Sagen</button><button type="submit" data-art="recherche" title="Momo sucht im Internet und antwortet">Nachschlagen</button></div>
   <label class="stumm" title="An: Momo antwortet nur hier als Text. Aus: Momo antwortet über den Lautsprecher."><input type="checkbox" id="stumm" role="switch"><span><b>Stumm-Modus</b> <small id="stumm-text">aus: Momo antwortet über den Lautsprecher</small></span></label></form>
  <p id="mikro-hinweis" role="status"></p></div></section>
</div>
<section class="karte musikzeile" id="musikzeile" hidden aria-label="Musik"><div class="innen"><span class="mz-icon" id="mz-icon"></span>
 <div class="mz-text"><b id="mz-titel"></b><small id="mz-neben"></small></div>
 <div class="mz-tasten"><button type="button" data-m="zurueck" aria-label="Voriger Titel" title="Voriger Titel"></button><button type="button" data-m="stopp" aria-label="Musik aus" title="Musik aus"></button><button type="button" data-m="weiter" aria-label="Nächster Titel" title="Nächster Titel"></button></div></div></section>
<section class="karte"><h2>So entsteht eine Antwort <small>Grün rechnet Momo selbst, Gold ein anderer Rechner</small></h2>
 <div class="innen"><div class="ablauf" id="ablauf"></div><details class="mehr" id="auch-klappe"><summary><span id="auch-zahl">Weitere Modelle</span></summary><div class="auch" id="auch"></div></details></div></section>
</main>
<script>
window.addEventListener('DOMContentLoaded',()=>{
const $=i=>document.getElementById(i),ic=window.momoIcon||(()=>''),ruhig=matchMedia('(prefers-reduced-motion: reduce)').matches;
const el=(t,k,x)=>{const d=document.createElement(t);if(k)d.className=k;if(x!=null)d.textContent=x;return d;};
const NAMEN={web:"Internet",verworfen:"verworfen",musik:"Musik",sieht:"sieht",hoert:"hört",sagt:"Mensch",denkt:"denkt",antwort:"Momo",gesicht:"Gesicht",werkzeug:"tut",merken:"merkt sich",zustand:"Zustand",info:"Info",suche:"sucht",beruehrt:"Berührung",leerlauf:"Leerlauf"};
$('mikro').innerHTML=ic('mic',20);

/* ---- Gespräch ---- */
const verlauf=$('verlauf');
/* Text markieren: Solange jemand im Verlauf markiert, springt die Liste nicht nach unten und verliert oben nichts. */
let zieht=false;verlauf.addEventListener('pointerdown',()=>{zieht=true;});window.addEventListener('pointerup',()=>{zieht=false;});window.addEventListener('pointercancel',()=>{zieht=false;});
const markiert=k=>{const a=window.getSelection();return zieht||!!(a&&!a.isCollapsed&&a.anchorNode&&k.contains(a.anchorNode));};
let hing=false;   /* stand die Liste am Ende, als das Markieren begann? Dann folgt sie danach wieder */
function blase(art,kopf,text,icon){const ruhe=markiert(verlauf),amEnde=verlauf.scrollTop+verlauf.clientHeight>=verlauf.scrollHeight-40,unten=!ruhe&&(amEnde||hing),b=el('div','blase '+art);
 if(ruhe){if(amEnde)hing=true;}else hing=false;
 if(icon)b.insertAdjacentHTML('afterbegin',ic(icon,15));if(kopf)b.appendChild(el('small','',kopf));b.appendChild(document.createTextNode(text));
 const leer=$('verlauf-leer');if(leer)leer.remove();verlauf.appendChild(b);while(!ruhe&&verlauf.children.length>60)verlauf.firstChild.remove();if(unten)verlauf.scrollTop=verlauf.scrollHeight;
 if(!ruhig&&window.gsap&&performance.now()-start>1500)gsap.from(b,{y:12,opacity:0,duration:.3,ease:'power2.out'});}
const start=performance.now();
/* Stumm-Modus: an = Momo antwortet nur als Text (hier und unter „Gespräche“), aus = über den Lautsprecher. Der Stand liegt bei
   Momo und kommt mit jeder Zustandsmeldung; so zeigen alle offenen Fenster dasselbe. */
let stummT=0;const stummZeigen=an=>{$('stumm').checked=an;$('stumm-text').textContent=an?'an: Momo antwortet nur hier als Text, kein Ton':'aus: Momo antwortet über den Lautsprecher';};
$('stumm').addEventListener('change',e=>{const an=e.target.checked;stummT=Date.now();stummZeigen(an);
 fetch('/frage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:an?'an':'aus',art:'stumm'})}).then(r=>{if(r.status===401)location.href='/anmelden';if(!r.ok){stummT=0;}}).catch(()=>{stummT=0;});});
$('konsole').addEventListener('submit',e=>{e.preventDefault();const i=$('eingabe'),t=i.value.trim();if(!t)return;
 fetch('/frage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:t,art:e.submitter?e.submitter.dataset.art:'sagen'})}).then(r=>{if(r.status===401)location.href='/anmelden';});i.value='';});

const sagJaNein=t=>fetch('/frage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:t,art:'sagen'})}).then(r=>{if(r.status===401)location.href='/anmelden';});
$('merk-ja').addEventListener('click',()=>sagJaNein('Ja'));$('merk-nein').addEventListener('click',()=>sagJaNein('Nein'));

/* ---- Spracheingabe: aufnehmen im Browser, verstehen auf dem Jetson ---- */
(function(){const k=$('mikro'),h=$('mikro-hinweis');let rec=null,teile=[],halt=null;
 const sag=t=>{h.textContent=t;};
 k.addEventListener('click',()=>{
  if(rec){rec.stop();return;}
  if(!window.isSecureContext||!navigator.mediaDevices||!window.MediaRecorder){sag('Spracheingabe geht nur über die sichere Adresse (https). Wie du sie einschaltest, steht in den Einstellungen unter Netz. Bis dahin: die Diktier-Taste deiner Handy-Tastatur.');return;}
  navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}}).then(strom=>{teile=[];rec=new MediaRecorder(strom);
   rec.ondataavailable=e=>{if(e.data.size)teile.push(e.data);};
   rec.onstop=()=>{clearTimeout(halt);strom.getTracks().forEach(t=>t.stop());const blob=new Blob(teile,{type:rec.mimeType||'audio/webm'});rec=null;k.setAttribute('aria-pressed','false');
    if(blob.size<800){sag('Das war zu kurz.');return;}sag('Momo hört sich das an …');
    fetch('/sprache',{method:'POST',headers:{'Content-Type':blob.type||'audio/webm'},body:blob}).then(r=>r.status===401?(location.href='/anmelden',null):r.json()).then(d=>{if(!d)return;sag(d.fehler?d.fehler:'Verstanden: „'+d.text+'“');}).catch(()=>sag('Die Aufnahme kam nicht an.'));};
   rec.start();k.setAttribute('aria-pressed','true');sag('Aufnahme läuft. Noch einmal tippen zum Senden.');halt=setTimeout(()=>{if(rec)rec.stop();},30000);
  }).catch(()=>sag('Der Browser gibt das Mikrofon nicht frei. Bitte in den Einstellungen des Browsers für diese Seite erlauben.'));});})();

/* ---- Ablauf: wer gerade arbeitet ----
   Jeder Schritt zeigt, über welches Modell er im Moment laufen würde (meldet gespraech.py alle 2 s: fällt der Server aus oder
   lädt Momo ein anderes Modell, steht es sofort hier), darunter den letzten Gebrauch. Der Schritt, der gerade arbeitet,
   leuchtet: nach Momos Zustand (hört, denkt, sucht, spricht) und kurz nach jedem Gebrauch. */
const KETTE=[['Hören (Sprache → Text)','mic','Hören',/versteht/],['Denken (Antwort)','brain','Denken',/denkt|überlegt/],['Internetsuche','search','Nachschlagen',/sucht|schlägt nach/],['Sprechen (Text → Stimme)','volume-2','Sprechen',/spricht/]];
const AUCH={'Wetter':'sun','Namen „Momo“ im Ton hören':'ear','Gesichter finden und wiedererkennen':'scan-eye','Gegenstände erkennen':'camera','Bild verstehen (Frage zum Kamerabild)':'eye','Merken (Gespräch auswerten)':'database','Musik suchen':'music','Denken (eigene Worte statt fester Sätze)':'sparkles'};
const zahl={},leucht={};let zst='',bauart='';
const wo=o=>o==='Jetson'?'auf Momo':o;
const ort=o=>{const s=el('span','ort '+(o==='Jetson'?'selbst':'fern'));s.innerHTML=ic(o==='Jetson'?'bot':o==='Internet'?'globe':'server',15);s.appendChild(document.createTextNode(wo(o)));return s;};
function modelle(m){const A=$('ablauf'),jetzt=performance.now();
 Object.keys(m).forEach(k=>{if(zahl[k]!=null&&m[k].n>zahl[k])leucht[k]=jetzt;zahl[k]=m[k].n;});
 const an=KETTE.map(([k,,,re])=>re.test(zst)||(leucht[k]&&jetzt-leucht[k]<2600));
 /* nur neu bauen, wenn sich etwas geändert hat: sonst flackert die Auswahl und ein Screenreader liest alles neu vor */
 const art=JSON.stringify([m,an]);if(art===bauart)return;bauart=art;
 A.textContent='';KETTE.forEach(([k,i,name],nr)=>{const v=m[k],s=el('div','schritt'+(an[nr]?' an':''));s.dataset.k=k;
  const kn=el('span','knopf');kn.innerHTML=ic(i,24);s.appendChild(kn);s.appendChild(el('i','lauf'));const d=el('div'),p=el('p'),nm=el('div','name');nm.appendChild(document.createTextNode(name));nm.appendChild(el('span','jetzt','arbeitet'));d.appendChild(nm);
  if(v){const b=v.bereit||[v.modell,v.ort];p.appendChild(el('strong','',b[0]));p.appendChild(ort(b[1]));
   if(v.n){p.appendChild(el('span','',v.n+'-mal, zuletzt '+v.zuletzt));if(v.modell!==b[0])s.title='zuletzt mit '+v.modell+' ('+wo(v.ort)+')';}
   else p.appendChild(el('span','','noch nicht gebraucht'));}
  else p.textContent='noch nicht gebraucht';
  d.appendChild(p);s.appendChild(d);A.appendChild(s);
  if(nr>0&&leucht[k]&&jetzt-leucht[k]<200&&!ruhig&&window.gsap){const vor=A.children[nr-1],pu=vor.querySelector('.lauf');if(pu.offsetParent)gsap.fromTo(pu,{x:0,opacity:1},{x:vor.offsetWidth-52,opacity:0,duration:.7,ease:'power2.in'});}});
 const U=$('auch'),weitere=Object.keys(m).filter(k=>!KETTE.some(x=>x[0]===k));$('auch-klappe').hidden=!weitere.length;$('auch-zahl').textContent=weitere.length+' weitere Modelle (Sehen, Wetter, Merken …)';
 U.textContent='';weitere.forEach(k=>{const v=m[k],s=el('span',leucht[k]&&jetzt-leucht[k]<2600?'an':'');s.innerHTML=ic(AUCH[k]||'cpu',16);
  s.appendChild(el('b','',k.replace(/\s*\(.*\)$/,'')+(k.indexOf('eigene Worte')>=0?' in eigenen Worten':'')));s.appendChild(el('em','',v.modell+' · '+wo(v.ort)));U.appendChild(s);});}
let letzte={};modelle({});setInterval(()=>modelle(letzte),700);

/* ---- Musik-Zeile: nur wenn Musik läuft; Tasten wirken wie die Sprachbefehle (Soll S-M8) ---- */
const MZ=$('musikzeile');$('mz-icon').innerHTML=ic('music',22);
MZ.querySelectorAll('button[data-m]').forEach(b=>{b.innerHTML=ic({zurueck:'skip-back',stopp:'square',weiter:'skip-forward'}[b.dataset.m],20)||{zurueck:'⏮',stopp:'■',weiter:'⏭'}[b.dataset.m];
 b.addEventListener('click',()=>fetch('/frage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:b.dataset.m,art:'musik'})}).then(r=>{if(r.status===401)location.href='/anmelden';}).catch(()=>{}));});
function musikZeile(m){if(!m||!m.laeuft){MZ.hidden=true;return;}MZ.hidden=false;$('mz-titel').textContent=m.titel||'Musik';
 const art={radio:'Radio',titel:'aus dem Netz',lokal:'eigene Datei'}[m.art]||m.art||'';
 $('mz-neben').textContent=[art,m.liste?'Playlist „'+m.liste+'“':'',m.n>1&&m.liste?'Titel '+m.pos+' von '+m.n:'',m.ton?'':'lädt …'].filter(Boolean).join(' · ');
 MZ.querySelector('[data-m=zurueck]').disabled=MZ.querySelector('[data-m=weiter]').disabled=!(m.n>1);}
const es=new EventSource('/ereignisse');window.momoES=es;
es.onerror=()=>fetch('/ereignisse',{method:'HEAD'}).then(r=>{if(r.status===401)location.href='/anmelden';}).catch(()=>{});
es.onmessage=e=>{const d=JSON.parse(e.data);
 if(d.zustand){zst=String(d.zustand).toLowerCase();if(d.modelle){letzte=d.modelle;}modelle(letzte);
   const b=$('box'),im=document.querySelector('.bild img');
   if(d.rahmen&&im.naturalWidth){const W=im.clientWidth,H=im.clientHeight,s=Math.min(W/im.naturalWidth,H/im.naturalHeight),w=im.naturalWidth*s,h=im.naturalHeight*s,ox=(W-w)/2,oy=(H-h)/2;
     b.firstChild.textContent=d.person==='?'?'noch unbekannt':(d.person||'Gesicht');
     b.style.left=(ox+d.rahmen[0]*w)+'px';b.style.top=(oy+d.rahmen[1]*h)+'px';b.style.width=(d.rahmen[2]*w)+'px';b.style.height=(d.rahmen[3]*h)+'px';b.style.display='block';}
   else b.style.display='none';
   /* Gesichter im Fernseher: gestrichelter goldener Rahmen, damit man sieht, dass er sie wahrnimmt, aber nicht als Besucher zählt */
   const bild=document.querySelector('.bild');bild.querySelectorAll('.tvbox,.wbox').forEach(x=>x.remove());
   /* alle weiteren Menschen im Bild, jeder mit eigenem Rahmen */
   if((d.tv||[]).length+(d.leute||[]).length&&im.naturalWidth){const W=im.clientWidth,H=im.clientHeight,s=Math.min(W/im.naturalWidth,H/im.naturalHeight),w=im.naturalWidth*s,h=im.naturalHeight*s,ox=(W-w)/2,oy=(H-h)/2;
    (d.leute||[]).forEach(p=>{const r=p.rahmen,t=el('div','wbox');t.appendChild(el('span','',p.name==='?'?'noch unbekannt':(p.name||'Gesicht')));t.style.left=(ox+r[0]*w)+'px';t.style.top=(oy+r[1]*h)+'px';t.style.width=(r[2]*w)+'px';t.style.height=(r[3]*h)+'px';bild.appendChild(t);});
    (d.tv||[]).forEach((r,i)=>{const t=el('div','tvbox');if(!i)t.appendChild(el('span','','im Fernseher'));t.style.left=(ox+r[0]*w)+'px';t.style.top=(oy+r[1]*h)+'px';t.style.width=(r[2]*w)+'px';t.style.height=(r[3]*h)+'px';bild.appendChild(t);});}
   /* Momo fragt um Erlaubnis, ein Gesicht zu merken: Antwort auch per Knopf (wenn das „Ja“ im Lärm untergeht) */
   if(Date.now()-stummT>2500)stummZeigen(!!d.stumm);
   musikZeile(d.musik);
   $('merkfrage').hidden=!d.merken;if(d.merken)$('merkfrage-text').textContent='Momo fragt: Darf er sich das Gesicht von '+d.merken+' merken?';
   return;}
 if(d.art==='gehirn'||d.art==='ablauf')return;
 if(d.art==='sagt')blase('mensch',d.zeit,d.text);else if(d.art==='antwort')blase('momo','Momo · '+d.zeit,d.text);
 else if(d.art==='suche')blase('tat','', 'sucht: '+d.text.split(':')[0].replace(/[„“"]/g,''),'search');
 else if(d.art==='musik')blase('tat','',d.text,'music');
 else if(d.art==='alltag')blase('tat','',d.text,'bell');
 else if(d.art==='merken')blase('tat','','merkt sich: '+d.text,'database');};
});
</script></body></html>""".encode()
