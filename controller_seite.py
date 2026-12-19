#!/usr/bin/env python3
"""controller_seite.py – Seite „Controller“ der Live-Ansicht: Xbox-Controller koppeln, jede Taste belegen, live mitsehen.

„eher so hier, und dann auch alle Tasten belegen bzw. belegbar sein, wie im
Tasten und Bezeichnungen sollten zum Controller gehören … designe einen Controller mit den Knöpfen, die wir an unserem haben“.

Aufbau wie eine Belegungs-Ansicht: das Gamepad groß von vorn, links und rechts je eine Kachel pro Taste mit Linie zur Taste,
Klick auf Kachel oder Taste öffnet die Belegung, darunter „Auf Vorgabe zurücksetzen“. Reiter: Belegung, Knüppel und
Schultertasten (live, Achsen anlernen), Verbinden, Tabelle.

Das Gamepad ist ein eigenes Modell (three.js r134 aus web/): eigene Form, Momos Gesicht auf der mittleren Taste, kein Abbild
und LT/RT entstehen aus dem Umriss des Gehäuses, damit sie zur Form gehören, und tragen ihre Bezeichnung.
Fassungen (Ringe 0,02 bis 0,03), Fuge an der Kante, Haarlinie auf der Vorderseite. Leitlinie:
genoppte Griffflächen, geriffelte Knüppelkappen. Effekte: Tasten federn nach, eine Welle läuft um die gedrückte oder gewählte
Taste, ein Lichtpunkt läuft die Fuge entlang, die Lichtlinie atmet, am Handy ein kurzer Stoß beim Wählen. Bei „weniger Bewegung“
(Einstellung des Geräts) bleiben nur Leuchten und Tastenhub.
Darum breitere Griffe, die nach unten außen laufen, Gehäuse 1,9 dick (an den Griffen bis 3,2), Deck aus dunklem Metall mit
Zierlinie, Lichtring unter den Knüppeln. Die Schultertasten sind jetzt Teile der Gehäuseform: ein Querschnitt wird an der
Oberkante entlanggeführt (fegen()); LB/RB liegen als Schale um die obere Ecke, LT/RT schließen dahinter als Abzüge an.
Glanz und Spiegelungen kommen aus einer gerechneten Studio-Umgebung, nicht aus
Bilddateien. Ein verbundener Controller bewegt das Modell live mit. Ohne WebGL bleibt der Reiter „Tabelle“.

Eingebunden in momo_blick.py: Seite /controller, Daten /controller.json. Speichern und Koppeln laufen über die Aktionen der
Einstellungen (einstellungen.aktion: werte, bt_*). Nur über Tailscale, nur nach Anmeldung.
"""

SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Controller</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#f2f1ec;--karte:#fff;--mulde:#f1f3f6;--rand:#e4e2db;--text:#1d1d1f;--leise:#6e6e73;--stumm:#898781;--gitter:#e1e0d9;--akzent:#138f8b;--momo:#12a8a1;--gut:#2b8a4a;--warn:#b1621a;--krit:#c4472d;--linie:#c9c7bf}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--rand)}h1{font-size:17px;margin:0;font-weight:600}
.chip{padding:3px 10px;border-radius:99px;background:var(--karte);border:1px solid var(--rand);font-size:13px;color:var(--leise)}
main{display:grid;grid-template-columns:minmax(0,1fr);gap:var(--luecke,16px);padding:16px}
.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;min-width:0;padding:0 var(--pk,14px) var(--pk,14px)}.karte>h2{font-size:14px;font-weight:600;margin:0;padding:12px 0 4px}
.hinweis{font-size:13.5px;line-height:1.45;color:var(--leise);margin:8px 0 0}
button,select{background:transparent;color:var(--text);border:1px solid var(--linie);padding:8px 14px;font:inherit;font-size:14px;cursor:pointer}select{padding:8px 10px;max-width:100%}
button.haupt{background:var(--akzent);border-color:var(--akzent);color:var(--karte);font-weight:600}button.rot{color:var(--krit);border-color:var(--krit)}
button:disabled{opacity:.5;cursor:default}button:focus-visible,input:focus,select:focus{outline:2px solid var(--akzent);outline-offset:1px}
.knoepfe{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center}
.meld{font-size:13px;min-height:1.3em}.meld.ok{color:var(--gut)}.meld.fehler{color:var(--krit)}
input[type=text]{width:100%;min-width:0;background:transparent;color:var(--text);border:1px solid var(--linie);padding:8px 10px;font:inherit;font-size:14px}
[hidden]{display:none!important}
/* Reiter */
.reiter{display:flex;gap:2px;flex-wrap:wrap;border-bottom:1px solid var(--rand);margin:0 calc(-1*var(--pk,14px));padding:0 var(--pk,14px)}
.reiter button{border:0;border-bottom:3px solid transparent;color:var(--leise);font-weight:600;padding:12px 14px;margin-bottom:-1px;border-radius:0;background:none}
.reiter button[aria-selected=true]{color:var(--text);border-bottom-color:var(--momo)}
/* Bühne: Gamepad in der Mitte, je Seite eine Spalte Kacheln, Linien von der Kachel zur Taste */
.buehne{position:relative;height:min(600px,74vh);min-height:470px;margin:0 calc(-1*var(--pk,14px));overflow:hidden;touch-action:pan-y;
 background:radial-gradient(ellipse 58% 56% at 50% 48%,color-mix(in srgb,var(--momo) 16%,var(--karte)),var(--karte) 74%)}
.buehne canvas{position:absolute;inset:0;width:100%;height:100%;display:block;cursor:grab}.buehne canvas.zieht{cursor:grabbing}
.buehne svg.linien{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.linien polyline{fill:none;stroke:var(--momo);stroke-width:1.5;opacity:.55;stroke-linejoin:round}.linien polyline.an{stroke-width:2.5;opacity:1}
.linien circle{fill:var(--momo);opacity:.7}.linien circle.an{opacity:1}
.frage{position:absolute;left:var(--pk,14px);top:12px;margin:0;font-size:14px;color:var(--leise);z-index:1}
.sp{position:absolute;top:34px;bottom:8px;width:min(260px,29%);display:flex;flex-direction:column;justify-content:center;gap:6px;z-index:1}.sp.li{left:var(--pk,14px)}.sp.re{right:var(--pk,14px)}
.kt{display:flex;align-items:center;gap:10px;padding:0;border:0;background:none;text-align:left;min-width:0;border-radius:8px}.sp.li .kt{flex-direction:row-reverse;text-align:right}
.kt i{flex:none;width:42px;height:42px;display:grid;place-items:center;border:1px solid var(--rand);border-radius:8px;background:var(--karte);font:600 13px system-ui,sans-serif;font-style:normal;color:var(--text);transition:border-color .2s,background-color .2s,transform .2s}
.kt i svg{width:22px;height:22px;display:block}
.kt span{min-width:0;flex:1 1 auto;line-height:1.25}.kt b{display:block;font-size:13px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.kt small{display:block;font-size:12px;color:var(--leise);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.kt:hover i,.kt.an i{border-color:var(--momo)}.kt[aria-pressed=true] i{border-color:var(--momo);background:var(--momo);color:var(--karte)}.kt.live i{transform:scale(1.12);border-color:var(--momo);box-shadow:0 0 0 3px color-mix(in srgb,var(--momo) 30%,transparent)}
.kt.ob,.kt.un{position:absolute;left:50%;top:38px;transform:translateX(-50%);flex-direction:column;gap:2px;z-index:1}.kt.un{top:auto;bottom:10px}.kt.ob span,.kt.un span{display:none}
.akku{position:absolute;right:var(--pk,14px);top:8px;z-index:2;display:flex;gap:8px;align-items:center;font-size:13.5px;color:var(--text);background:var(--karte);border:1px solid var(--rand);border-radius:99px;padding:4px 12px 4px 8px}
.akku svg{width:30px;height:16px;flex:none}.akku .huelle{fill:none;stroke:var(--leise);stroke-width:1.5}.akku .pol{fill:var(--leise)}.akku .fuell{fill:var(--gut)}.akku.mittel .fuell{fill:var(--warn)}.akku.leer .fuell{fill:var(--krit)}.akku small{color:var(--leise)}
@media(max-width:620px){.akku{position:static;display:inline-flex;margin:10px 0 0}}
.ohne3d{display:none;position:absolute;left:0;right:0;top:45%;text-align:center;color:var(--leise);padding:0 30%}
.zurueck{display:flex;justify-content:center;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center}
@media(max-width:1000px){.kt span{display:none}.sp{width:42px}}
@media(max-width:620px){.sp,.kt.ob,.kt.un,.buehne svg.linien,.frage{display:none}.buehne{height:min(340px,52vh);min-height:250px}}
.teile{display:none;flex-wrap:wrap;gap:6px;margin-top:10px}.teile button{padding:5px 10px;font-size:13px}.teile button[aria-pressed=true]{border-color:var(--momo);color:var(--akzent)}
@media(max-width:620px){.teile{display:flex}}
/* Belegung des gewählten Teils */
#teil{border-top:1px solid var(--rand);margin-top:14px;padding-top:14px;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:10px 28px}@media(max-width:820px){#teil{grid-template-columns:1fr}}
#teil h3{grid-column:1/-1;margin:0;font-size:16px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}#teil p{margin:0;font-size:14px}#teil small.t{display:block;color:var(--leise);font-size:12.5px}
#teil .wahl{display:flex;flex-direction:column;gap:8px}#teil .zeile{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.marke{font-size:12px;padding:1px 8px;border:1px solid currentColor;border-radius:99px;white-space:nowrap;font-weight:400}.marke.fest{color:var(--warn)}.marke.eigen{color:var(--akzent)}.marke.vor{color:var(--stumm)}.marke.geht{color:var(--gut)}
/* Knüppel und Schultertasten */
.achsen{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:22px 32px;margin-top:12px;align-items:start}.achsen>*{min-width:0}
.kn{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.kn>div{flex:1 1 170px;min-width:0}.kn svg{width:120px;height:120px;flex:none;margin:0}.kn .ring{fill:none;stroke:var(--rand);stroke-width:2}.kn .kreuz{stroke:var(--gitter);stroke-width:1}.kn .punkt{fill:var(--momo)}
.balken{height:12px;border-radius:6px;background:var(--gitter);overflow:hidden;margin:4px 0 10px}.balken i{display:block;height:100%;width:0;background:var(--momo);border-radius:6px}
.az{display:grid;grid-template-columns:minmax(0,1fr) 3.2em auto;gap:8px;align-items:center;font-size:13.5px;padding:3px 0}.az button{padding:3px 10px;font-size:12.5px;white-space:nowrap}.az code{font:13px ui-monospace,monospace;text-align:right;background:none;padding:0}
/* Verbinden, Tabelle */
.liste{border:1px solid var(--rand);border-radius:12px;margin-top:10px;overflow:hidden}.liste:empty{display:none}.liste>div{display:flex;flex-wrap:wrap;gap:8px 10px;align-items:center;padding:10px 12px;border-bottom:1px solid var(--gitter);font-size:14px}.liste>div:last-child{border-bottom:0}
.liste .n{flex:1 1 160px;min-width:0}.liste .n b{display:block}.liste small{color:var(--leise)}.liste button{padding:5px 12px;font-size:13px}
.tw{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13.5px;margin-top:6px}th,td{text-align:left;padding:7px 10px 7px 0;border-bottom:1px solid var(--gitter);vertical-align:top}th{color:var(--stumm);font-weight:500;white-space:nowrap}
.diag{margin-top:10px;font-size:13.5px}.diag div{display:flex;gap:10px;padding:5px 0;border-bottom:1px solid var(--gitter)}.diag b{flex:0 0 150px}.diag .ok{color:var(--gut)}.diag .nein{color:var(--krit)}
@media (prefers-reduced-motion:reduce){.kt i{transition:none}}
</style></head><body>
<header><h1>Momo – Controller</h1><span class="chip" id="lage">–</span></header>
<main>
<section class="karte">
 <div class="reiter" role="tablist" aria-label="Controller"><button role="tab" data-r="belegung" aria-selected="true">Belegung</button><button role="tab" data-r="achsen" aria-selected="false">Knüppel und Schultertasten</button><button role="tab" data-r="verbinden" aria-selected="false">Verbinden</button><button role="tab" data-r="tabelle" aria-selected="false">Tabelle</button></div>
 <div data-tafel="belegung">
  <div class="buehne" id="buehne"><p class="frage">Wähle eine Taste, um sie zu belegen.</p>
   <div class="akku" id="akku" hidden><svg viewBox="0 0 30 16" aria-hidden="true"><rect class="huelle" x="1" y="1.5" width="24" height="13" rx="3"/><rect class="pol" x="26.5" y="5" width="2.5" height="6" rx="1"/><rect class="fuell" id="akku-f" x="3" y="3.5" width="20" height="9" rx="1.5"/></svg><span id="akku-t"></span></div>
   <canvas id="c3" aria-label="Gamepad in 3D, jede Taste mit einer Kachel verbunden" role="img"></canvas><svg class="linien" id="linien" aria-hidden="true"></svg>
   <div class="sp li" id="sp-li"></div><div class="sp re" id="sp-re"></div><div id="sp-ob"></div><div id="sp-un"></div>
   <p class="ohne3d" id="ohne3d">Die 3D-Ansicht geht in diesem Browser nicht (kein WebGL). Belegen geht trotzdem über die Kacheln; alles steht auch im Reiter „Tabelle“.</p></div>
  <div class="teile" id="teile" role="group" aria-label="Tasten des Controllers"></div>
  <div class="zurueck"><button id="alle-vor">Auf Vorgabe zurücksetzen</button><button id="sicht-v" aria-pressed="true">Von vorn</button><button id="sicht-s" aria-pressed="false">Von oben</button><span class="meld" id="live-m"></span></div>
  <div id="teil" aria-live="polite"></div>
 </div>
 <div data-tafel="achsen" hidden>
  <p class="hinweis">Was der Controller gerade meldet. Stimmt eine Achse nicht (der falsche Balken bewegt sich), „anlernen“ drücken und den Knüppel ganz in die genannte Richtung drücken oder die Schultertaste ganz durchziehen.</p>
  <div class="achsen" id="achsen"></div>
 </div>
 <div data-tafel="verbinden" hidden>
  <div class="hinweis" id="bt-jetzt">–</div>
  <p class="hinweis">Xbox-Controller einschalten und die Koppeltaste oben am Controller drei Sekunden halten, bis die Leuchte schnell blinkt. Dann suchen.</p>
  <div class="knoepfe"><button id="bt-suchen" class="haupt">Controller suchen</button><button id="bt-alle" aria-pressed="false">Andere Geräte zeigen</button><button id="bt-diag">Diagnose</button><span class="meld" id="bt-m"></span></div>
  <div class="liste" id="bt"></div><p class="hinweis" id="bt-rest"></p>
  <div class="diag" id="diag" hidden></div>
 </div>
 <div data-tafel="tabelle" hidden>
  <div class="tw"><table><thead><tr><th>Taste</th><th>Nr.</th><th>Im Original</th><th>Bei Momo</th><th></th></tr></thead><tbody id="tab"></tbody></table></div>
  <p class="hinweis">„Nr.“ ist die Nummer, die der Controller über Bluetooth meldet. Zuletzt gedrückt: <b id="bt-taste">noch keine</b>.</p>
 </div>
</section>
</main>
<script>
const $=i=>document.getElementById(i);
function el(t,k,x){const d=document.createElement(t);if(k)d.className=k;if(x!=null)d.textContent=x;return d;}
function meld(i,t,ok){const m=$(i);if(!m)return;m.textContent=t;m.className='meld '+(ok?'ok':'fehler');if(ok)setTimeout(()=>{if(m.textContent===t)m.textContent='';},4000);}
function post(aktion,daten){return fetch('/einstellungen/'+aktion,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(daten||{})}).then(r=>{if(r.status===401){location.href='/anmelden';throw 0;}return r.json();});}
const SPALTE={li:['LT','LB','LS','L3','VW','DU','DL','DR','DD'],re:['RT','RB','Y','B','X','MN','A','R3','RS'],ob:['HM'],un:[]};      /* Reihenfolge so, dass sich die Linien von vorn gesehen nicht kreuzen (nachgerechnet an den Ankerpunkten) */
const KURZ={LS:'Knüppel links',RS:'Knüppel rechts',L3:'L3',R3:'R3',DU:'Kreuz hoch',DD:'Kreuz runter',DL:'Kreuz links',DR:'Kreuz rechts',VW:'Ansicht',MN:'Menü',HM:'Mitte',SH:'Teilen'};
const ACHSE_ZU={LT:'LT',RT:'RT',DU:'KY',DD:'KY',DL:'KX',DR:'KX'};
let L=null,wahl=null,kacheln={},lern=null,ruhig=matchMedia('(prefers-reduced-motion: reduce)').matches;
/* Zeichen auf den Kacheln: Buchstaben, sonst kleine eigene Bilder (fester Text, keine fremden Daten) */
function zeichen(t){const s=(i)=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+i+'</svg>';
 const kreuz=r=>s('<path d="M9 3h6v6h6v6h-6v6H9v-6H3V9h6z" opacity=".45"/>'+{DU:'<path d="M9.5 3.5h5v5h-5z" fill="currentColor"/>',DD:'<path d="M9.5 15.5h5v5h-5z" fill="currentColor"/>',DL:'<path d="M3.5 9.5h5v5h-5z" fill="currentColor"/>',DR:'<path d="M15.5 9.5h5v5h-5z" fill="currentColor"/>'}[r]);
 if(t[0]==='D'&&t.length===2)return kreuz(t);
 if(t==='LS'||t==='RS')return s('<circle cx="12" cy="12" r="5"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/>');
 if(t==='L3'||t==='R3')return s('<circle cx="12" cy="12" r="8" opacity=".45"/><circle cx="12" cy="12" r="3.5" fill="currentColor"/>');
 if(t==='VW')return s('<rect x="4" y="8" width="11" height="11" rx="2"/><path d="M9 8V6a1 1 0 0 1 1-1h9a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-4"/>');
 if(t==='MN')return s('<path d="M4 7h16M4 12h16M4 17h16"/>');
 if(t==='SH')return s('<path d="M12 15V4M8 8l4-4 4 4M5 13v6h14v-6"/>');
 if(t==='HM')return s('<rect x="3" y="5" width="18" height="14" rx="4" opacity=".45"/><rect x="7" y="10" width="3.4" height="4" rx="1.2" fill="currentColor" stroke="none"/><rect x="13.6" y="10" width="3.4" height="4" rx="1.2" fill="currentColor" stroke="none"/>');
 return t;}
/* ---- Kacheln, Tabelle, Auswahl ---- */
function aufbauen(){if(!L)return;const tb=$('tab');tb.textContent='';$('teile').textContent='';['li','re','ob','un'].forEach(s=>$('sp-'+s).textContent='');kacheln={};
 L.teile.forEach(t=>{const z=tb.insertRow();[t.name,t.nummer,t.original,t.text].forEach(x=>z.insertCell().textContent=x);
  z.insertCell().appendChild(el('span','marke '+(t.fest?'fest':t.geaendert?'eigen':'vor'),t.fest?'zum Laufen':t.geaendert?'von dir belegt':'Vorgabe'));
  const k=el('button','',KURZ[t.teil]||t.teil);k.setAttribute('aria-pressed','false');k.dataset.teil=t.teil;k.onclick=()=>waehlen(t.teil);$('teile').appendChild(k);
  const s=el('button','kt'),i=document.createElement('i');i.innerHTML=zeichen(t.teil);s.appendChild(i);const sp=el('span');sp.appendChild(el('b','',KURZ[t.teil]||t.name.split(' (')[0]));sp.appendChild(el('small','',t.text));s.appendChild(sp);
  s.setAttribute('aria-pressed','false');s.setAttribute('aria-label',t.name+': '+t.text);s.title=t.name+': '+t.text;s.onclick=()=>waehlen(t.teil);s.onmouseenter=()=>heben(t.teil,true);s.onmouseleave=()=>heben(t.teil,false);kacheln[t.teil]=s;});
 ['li','re','ob','un'].forEach(s=>SPALTE[s].forEach(t=>{if(kacheln[t]){if(s==='ob'||s==='un')kacheln[t].classList.add(s);$('sp-'+s).appendChild(kacheln[t]);}}));
 achsenBauen();waehlen(wahl||'A',true);}
function waehlen(teil,still){wahl=teil;const t=L.teile.find(x=>x.teil===teil);if(!t)return;lern=null;
 document.querySelectorAll('[data-teil],.kt').forEach(x=>x.setAttribute('aria-pressed','false'));if(kacheln[teil])kacheln[teil].setAttribute('aria-pressed','true');
 const k=document.querySelector('[data-teil="'+teil+'"]');if(k)k.setAttribute('aria-pressed','true');
 const T=$('teil');T.textContent='';const h=el('h3','',t.name);h.appendChild(el('span','marke '+(t.fest?'fest':t.geaendert?'eigen':'vor'),t.fest?'zum Laufen':t.geaendert?'von dir belegt':'Vorgabe'));T.appendChild(h);
 const p1=el('p');p1.appendChild(el('small','t','Im Original'));p1.appendChild(document.createTextNode(t.original));
 const nr=el('p');nr.style.marginTop='8px';nr.appendChild(el('small','t','Meldet der Controller als'));nr.appendChild(document.createTextNode(t.nummer+' '));
 const li=el('div');li.appendChild(p1);li.appendChild(nr);T.appendChild(li);
 const re=el('div','wahl');re.appendChild(el('small','t','Bei Momo'));
 if(t.fest){re.appendChild(el('p','',t.fest));T.appendChild(re);}
 else{const sel=document.createElement('select');sel.setAttribute('aria-label','Belegung für '+t.name);const opt=(g,name,b)=>{const o=document.createElement('option');o.textContent=name;o.value=JSON.stringify(b);g.appendChild(o);return o;};
  const g1=document.createElement('optgroup');g1.label='Vorschläge';if(t.art==='zug')opt(g1,'Antenne kippt mit (wie im Original)',{art:'antenne',wert:''});
  L.vorschlaege.forEach(v=>opt(g1,v[0],{art:v[1],wert:v[2]}));sel.appendChild(g1);
  const g2=document.createElement('optgroup');g2.label='Antennen-Geste';L.gesten.forEach(n=>opt(g2,n,{art:'geste',wert:n}));if(L.gesten.length)sel.appendChild(g2);
  const g3=document.createElement('optgroup');g3.label='Ganze Geste (Kopf, Arme, Antennen, Gesicht)';(L.gestik||[]).forEach(n=>opt(g3,n,{art:'gestik',wert:n}));if((L.gestik||[]).length)sel.appendChild(g3);
  const eigen=document.createElement('option');eigen.textContent='Eigener Satz …';eigen.value='eigen';sel.appendChild(eigen);
  const jetzt=JSON.stringify({art:t.belegung.art,wert:t.belegung.wert});sel.value=[...sel.options].some(o=>o.value===jetzt)?jetzt:'eigen';
  const f=document.createElement('input');f.type='text';f.maxLength=120;f.placeholder='Satz, den Momo hören soll, zum Beispiel „Momo, wie spät ist es?“';f.setAttribute('aria-label','Eigener Satz für '+t.name);
  f.value=sel.value==='eigen'&&t.belegung.art==='satz'?t.belegung.wert:'';f.hidden=sel.value!=='eigen';sel.onchange=()=>{f.hidden=sel.value!=='eigen';if(!f.hidden)f.focus();};
  const z=el('div','zeile'),s=el('button','haupt','Speichern'),v=el('button','','Vorgabe'),a=el('button','','Nummer anlernen'),m=el('span','meld');m.id='teil-m';
  s.onclick=()=>{const b=sel.value==='eigen'?{art:'satz',wert:f.value.trim()}:JSON.parse(sel.value);belegen(teil,b);};v.onclick=()=>belegen(teil,null);v.disabled=!t.geaendert;
  a.onclick=()=>{if(!L.stand.verbunden){meld('teil-m','Erst einen Controller verbinden.',false);return;}const ax=ACHSE_ZU[teil];lern=ax?{achse:ax,z:L.stand.bewegt}:{teil,z:L.stand.gedrueckt};
   $('teil-m').className='meld';$('teil-m').textContent=ax?'Jetzt am Controller: '+(t.art==='zug'?'die Schultertaste ganz durchziehen':'das Steuerkreuz in diese Richtung drücken')+' …':'Jetzt diese Taste am Controller drücken …';};
  re.appendChild(sel);re.appendChild(f);z.appendChild(s);z.appendChild(v);z.appendChild(a);re.appendChild(z);re.appendChild(m);T.appendChild(re);}
 if(!still&&window.momoPad)window.momoPad.zeige(teil);}
function belegen(teil,b){const alle={};L.teile.forEach(t=>{if(t.geaendert)alle[t.teil]=t.belegung;});if(b)alle[teil]=b;else delete alle[teil];
 return post('werte',{belegung:alle}).then(r=>{if(r.fehler){meld('teil-m',r.fehler,false);return;}laden(true,()=>meld('teil-m',b?'Gespeichert, gilt sofort.':'Wieder die Vorgabe.',true));});}
function nummerSpeichern(art,name,nr){const n={tasten:Object.assign({},L.angelernt.tasten),achsen:Object.assign({},L.angelernt.achsen)};n[art][name]=nr;
 post('werte',{nummern:n}).then(r=>laden(true,()=>meld(art==='tasten'?'teil-m':'achs-m',r.fehler||(name+' ist jetzt '+(art==='tasten'?'Taste ':'Achse ')+nr+'.'),!r.fehler)));}
function heben(teil,an){if(kacheln[teil])kacheln[teil].classList.toggle('an',an);if(window.momoPad)window.momoPad.heben(teil,an);}
$('alle-vor').onclick=()=>{if($('alle-vor').dataset.sicher!=='1'){$('alle-vor').dataset.sicher='1';$('alle-vor').textContent='Wirklich alle Tasten zurücksetzen?';setTimeout(()=>{$('alle-vor').dataset.sicher='';$('alle-vor').textContent='Auf Vorgabe zurücksetzen';},4000);return;}
 $('alle-vor').dataset.sicher='';$('alle-vor').textContent='Auf Vorgabe zurücksetzen';post('werte',{belegung:{}}).then(r=>laden(true,()=>meld('live-m',r.fehler||'Alle Tasten haben wieder die Vorgabe.',!r.fehler)));};
/* ---- Knüppel und Schultertasten (live) ---- */
const ACHS=[['LX','Linker Knüppel, waagerecht','nach rechts'],['LY','Linker Knüppel, senkrecht','nach unten'],['RX','Rechter Knüppel, waagerecht','nach rechts'],['RY','Rechter Knüppel, senkrecht','nach unten'],
 ['LT','LT (Schultertaste links unten)','ganz durchziehen'],['RT','RT (Schultertaste rechts unten)','ganz durchziehen'],['KX','Steuerkreuz, waagerecht','nach rechts'],['KY','Steuerkreuz, senkrecht','nach unten']];
function achsenBauen(){const A=$('achsen');A.textContent='';const NS='http://www.w3.org/2000/svg';
 [['LX','LY','Linker Knüppel'],['RX','RY','Rechter Knüppel']].forEach(([x,y,name])=>{const d=el('div','kn'),sv=document.createElementNS(NS,'svg');sv.setAttribute('viewBox','0 0 120 120');
  sv.innerHTML='<circle class="ring" cx="60" cy="60" r="52"/><path class="kreuz" d="M60 8v104M8 60h104"/><circle class="punkt" id="p-'+x+'" cx="60" cy="60" r="9"/>';d.appendChild(sv);
  const r=el('div');r.style.flex='1';r.appendChild(el('b','',name));[x,y].forEach(k=>{const a=ACHS.find(q=>q[0]===k),z=el('div','az');z.appendChild(el('span','',(k[1]==='X'?'waagerecht':'senkrecht')+': Achse '+L.achsen[k]));
   const w=document.createElement('code');w.id='w-'+k;w.textContent='0,00';z.appendChild(w);const b=el('button','','anlernen');b.onclick=()=>anlernA(k,a[2]);z.appendChild(b);r.appendChild(z);});d.appendChild(r);A.appendChild(d);});
 const d=el('div');['LT','RT','KX','KY'].forEach(k=>{const a=ACHS.find(q=>q[0]===k),z=el('div','az');z.appendChild(el('span','',a[1]+': Achse '+L.achsen[k]));const w=document.createElement('code');w.id='w-'+k;w.textContent='0,00';z.appendChild(w);
  const b=el('button','','anlernen');b.onclick=()=>anlernA(k,a[2]);z.appendChild(b);d.appendChild(z);const bk=el('div','balken'),i=document.createElement('i');i.id='b-'+k;bk.appendChild(i);d.appendChild(bk);});A.appendChild(d);
 const m=el('p','meld');m.id='achs-m';A.appendChild(m);}
function anlernA(k,wie){if(!L.stand.verbunden){meld('achs-m','Erst einen Controller verbinden.',false);return;}lern={achse:k,z:L.stand.bewegt};$('achs-m').className='meld';$('achs-m').textContent='Jetzt am Controller: '+ACHS.find(q=>q[0]===k)[1]+' '+wie+' …';}
function achsenZeigen(s){const a=s.achsen||[],w=k=>a[L.achsen[k]]||0,zahl=x=>x.toFixed(2).replace('.',',');
 [['LX','LY'],['RX','RY']].forEach(([x,y])=>{const p=$('p-'+x);if(p){p.setAttribute('cx',60+w(x)*43);p.setAttribute('cy',60+w(y)*43);}});
 ACHS.forEach(([k])=>{const c=$('w-'+k);if(c)c.textContent=zahl(w(k));const b=$('b-'+k);if(b)b.style.width=(k==='LT'||k==='RT'?(s.verbunden&&a.length>L.achsen[k]?(w(k)+1)/2:0):Math.abs(w(k)))*100+'%';});}
/* Akkustand des Controllers: Zahl in Prozent, wenn er eine meldet, sonst die Stufe; nie nur Farbe */
function akkuZeigen(s){const A=$('akku'),a=s.akku;A.hidden=!s.verbunden;if(!s.verbunden)return;const p=a?a.prozent:null;
 A.className='akku'+(p!=null?(p<=15?' leer':p<=35?' mittel':''):(a&&(a.stufe==='niedrig'||a.stufe==='fast leer')?' leer':''));
 $('akku-f').setAttribute('width',p!=null?Math.max(1.5,20*p/100):a&&a.stufe?{voll:20,hoch:15,mittel:10,niedrig:5,'fast leer':2}[a.stufe]||0:0);
 const t=$('akku-t');t.textContent='';if(!a){t.appendChild(el('small','','Akkustand: meldet der Controller nicht'));A.title='Der Jetson bekommt vom Controller keinen Akkustand (weder vom Kernel noch über Bluetooth).';return;}
 t.appendChild(document.createTextNode('Akku '+(p!=null?p+' %':a.stufe)+(a.laedt?' · lädt':'')));if(p!=null&&p<=15)t.appendChild(el('small','',' schwach'));A.title='Quelle: '+a.quelle;}
/* ---- Daten: Aufbau einmal, Stand laufend (schnell nur, wenn ein Controller verbunden ist) ---- */
let takt=null;
function laden(neu,danach){fetch('/controller.json').then(r=>{if(r.status===401){location.href='/anmelden';throw 0;}return r.json();}).then(d=>{const erst=!L||neu;L=d;if(erst)aufbauen();if(danach)danach();
  const s=d.stand;akkuZeigen(s);$('lage').textContent=s.verbunden?'verbunden: '+s.verbunden+(s.akku&&s.akku.prozent!=null?' · Akku '+s.akku.prozent+' %':''):(s.abbrueche>=3?'Funkverbindung bricht ständig ab ('+s.abbrueche+'× in der letzten Minute), Tasten kommen nicht durch. Siehe Diagnose.':'kein Controller verbunden');
  $('bt-taste').textContent=s.taste!=null?'Taste '+s.taste+' um '+s.taste_zeit:'noch keine';
  if(!$('live-m').textContent||$('live-m').dataset.auto==='1'){$('live-m').textContent=s.verbunden?'':'Kein Controller verbunden: das Modell zeigt die Belegung.';$('live-m').className='meld';$('live-m').dataset.auto='1';}
  for(const t in kacheln)kacheln[t].classList.toggle('live',(s.teile||[]).includes(t));
  achsenZeigen(s);if(window.momoPad)window.momoPad.stand(s,d);
  if(lern){if(lern.teil&&s.gedrueckt>lern.z&&s.taste!=null){const l=lern;lern=null;nummerSpeichern('tasten',l.teil,s.taste);}
   else if(lern.achse&&s.bewegt>lern.z&&s.achse_bewegt!=null){const l=lern;lern=null;nummerSpeichern('achsen',l.achse,s.achse_bewegt);}}
  const soll=s.verbunden?160:2500;if(takt!==soll){takt=soll;clearInterval(laden.t);laden.t=setInterval(()=>{if(!document.hidden)laden();},soll);}}).catch(()=>{});}
laden();
/* ---- Reiter ---- */
function reiter(r){document.querySelectorAll('[data-tafel]').forEach(x=>x.hidden=x.dataset.tafel!==r);document.querySelectorAll('[data-r]').forEach(b=>b.setAttribute('aria-selected',b.dataset.r===r));
 if(r==='belegung'&&window.momoPad)window.momoPad.groesse();if(r==='verbinden')post('bt_stand',{alle}).then(btListe).catch(()=>{});}
document.querySelectorAll('[data-r]').forEach(b=>b.addEventListener('click',()=>reiter(b.dataset.r)));
/* ---- Bluetooth ---- */
let alle=false;
function btListe(r){const B=$('bt');B.textContent='';const a=r.adapter;
 if(a)$('bt-jetzt').textContent=!a.da?(a.fehler||'Kein Bluetooth gefunden.'):'Bluetooth am Jetson ist '+(a.an?'an':'aus')+(a.name?' ('+a.name+')':'')+'.';
 const G=r.geraete||[];
 if(!alle&&!G.length&&(r.andere||r.ohne_namen)){alle=true;$('bt-alle').setAttribute('aria-pressed',true);$('bt-alle').textContent='Nur Controller zeigen';      /* kein Controller erkannt: gleich alles zeigen, er steht dann vielleicht noch ohne Namen in der Liste */
  meld('bt-m','Kein Gerät als Controller erkannt. Unten stehen alle gefundenen Geräte; der Controller kann dabei sein, solange sein Name noch nicht empfangen ist.',true);post('bt_stand',{alle}).then(btListe).catch(()=>{});return;}
 if(!G.length)B.appendChild(el('div','',alle?'Kein Gerät gefunden.':'Kein Controller gefunden. Blinkt die Leuchte am Controller schnell? Dann noch einmal suchen.'));
 G.forEach(g=>{const z=el('div'),n=el('span','n');n.appendChild(el('b','',g.name));
  n.appendChild(el('small','',[g.art,g.rssi!=null?'Empfang '+g.rssi+' dBm':'',g.mac].filter(Boolean).join(' · ')));z.appendChild(n);
  if(g.verbunden&&g.gekoppelt)z.appendChild(g.pad&&!r.eingabe?el('span','marke vor','Funkverbindung, Tasten kommen noch nicht an'):el('span','marke geht','verbunden'));else if(g.gekoppelt)z.appendChild(el('span','marke vor','gekoppelt'));else if(g.verbunden)z.appendChild(el('span','marke vor','Funkverbindung, nicht gekoppelt'));
  const tu=(text,aktion,klasse)=>{const b=el('button',klasse||'',text);b.onclick=()=>{b.disabled=true;meld('bt-m',text+': '+g.name+(aktion==='bt_koppeln'?' … das kann bis zu einer Minute dauern. Die Leuchte am Controller muss schnell blinken.':' …'),true);post(aktion,{mac:g.mac}).then(x=>{meld('bt-m',x.fehler||'Erledigt.',!x.fehler);post('bt_stand',{alle}).then(btListe);}).catch(()=>{b.disabled=false;});};z.appendChild(b);};
  if(!g.gekoppelt)tu('Koppeln','bt_koppeln','haupt');else if(g.verbunden)tu('Trennen','bt_trennen');else tu('Verbinden','bt_verbinden');
  tu('Entfernen','bt_vergessen','rot');      /* für jedes Gerät: löscht Kopplung und Funkverbindung, auch eine halbe */
  B.appendChild(z);});
 const teile=[];if(!alle&&r.andere)teile.push(r.andere+' andere Geräte mit Namen ausgeblendet');if(r.ohne_namen)teile.push(r.ohne_namen+' Geräte ohne Namen '+(alle?'in der Nähe':'ausgeblendet')+' (Telefone, Uhren und Kopfhörer senden wechselnde Adressen ohne Namen)');
 $('bt-rest').textContent=teile.join(' · ');}
$('bt-suchen').onclick=()=>{$('bt-suchen').disabled=true;meld('bt-m','Suche läuft, etwa zwölf Sekunden …',true);post('bt_suchen',{alle}).then(r=>{$('bt-suchen').disabled=false;meld('bt-m',r.fehler||((r.geraete||[]).length+(alle?' Geräte':' Controller')+' gefunden.'),!r.fehler);btListe(r);}).catch(()=>{$('bt-suchen').disabled=false;});};
$('bt-alle').onclick=()=>{alle=!alle;$('bt-alle').setAttribute('aria-pressed',alle);$('bt-alle').textContent=alle?'Nur Controller zeigen':'Andere Geräte zeigen';post('bt_stand',{alle}).then(btListe);};
$('bt-diag').onclick=()=>{const D=$('diag');D.hidden=false;D.textContent='Prüfe …';post('bt_diagnose').then(r=>{D.textContent='';(r.punkte||[]).forEach(p=>{const z=el('div');z.appendChild(el('b','',p.name));
  z.appendChild(el('span',p.ok===true?'ok':p.ok===false?'nein':'',(p.ok===true?'in Ordnung: ':p.ok===false?'fehlt: ':'')+p.text));D.appendChild(z);});});};
if(location.hash==='#verbinden')reiter('verbinden');
/* ---- 3D-Modell: eigenes Gamepad ---- */
function pad(){const cv=$('c3'),B=$('buehne');let R;try{R=new THREE.WebGLRenderer({canvas:cv,antialias:true,alpha:true});}catch(e){cv.style.display='none';$('ohne3d').style.display='block';return;}
 R.setPixelRatio(Math.min(devicePixelRatio||1,2));R.outputEncoding=THREE.sRGBEncoding;R.toneMapping=THREE.ACESFilmicToneMapping;R.toneMappingExposure=0.82;
 const szene=new THREE.Scene(),kam=new THREE.PerspectiveCamera(26,1,0.1,400);
 /* Studio aus Leuchtflächen: daraus rechnet three.js die Spiegelungen auf Lack und Metall */
 const studio=new THREE.Scene();studio.background=new THREE.Color(0x07080a);
 const flaeche=(b,h,x,y,z,farbe,st)=>{const m=new THREE.Mesh(new THREE.PlaneGeometry(b,h),new THREE.MeshBasicMaterial({color:farbe,side:THREE.DoubleSide}));m.material.color.multiplyScalar(st);m.position.set(x,y,z);m.lookAt(0,0,0);studio.add(m);};
 flaeche(40,9,0,30,16,0xffffff,2.6);flaeche(9,26,-34,6,10,0xcfefff,1.5);flaeche(9,26,34,2,8,0xffffff,1.0);flaeche(50,5,0,-26,18,0x5fe3df,0.7);
 const pm=new THREE.PMREMGenerator(R);szene.environment=pm.fromScene(studio,0.035).texture;pm.dispose();
 const licht=new THREE.DirectionalLight(0xffffff,0.75);licht.position.set(-10,18,24);szene.add(licht);
 [-1,1].forEach(s=>{const kante=new THREE.DirectionalLight(0xbfefff,1.25);kante.position.set(s*22,10,-9);szene.add(kante);});      /* Streiflicht von hinten: der Umriss bleibt auch auf dunklem Grund sichtbar */
 const css=n=>getComputedStyle(document.documentElement).getPropertyValue(n).trim()||'#12a8a1';
 /* Stoffe */
 const lack=(farbe,rau,klar)=>new THREE.MeshPhysicalMaterial({color:farbe,roughness:rau,metalness:0,clearcoat:klar==null?0.4:klar,clearcoatRoughness:0.3,envMapIntensity:0.75});
 const metall=()=>new THREE.MeshStandardMaterial({color:0x7d848e,metalness:1,roughness:0.3,envMapIntensity:1.0});
 const korn=(()=>{const c=document.createElement('canvas');c.width=c.height=128;const x=c.getContext('2d');x.fillStyle='#808080';x.fillRect(0,0,128,128);for(let i=0;i<2600;i++){const g=90+Math.random()*110|0;x.fillStyle='rgb('+g+','+g+','+g+')';x.beginPath();x.arc(Math.random()*128,Math.random()*128,0.9+Math.random()*1.3,0,7);x.fill();}
  const t=new THREE.CanvasTexture(c);t.wrapS=t.wrapT=THREE.RepeatWrapping;t.repeat.set(5,7);return t;})();
 const raster=(mal,gr,wx,wy)=>{const c=document.createElement('canvas');c.width=c.height=gr;const x=c.getContext('2d');x.fillStyle='#808080';x.fillRect(0,0,gr,gr);mal(x,gr);const t=new THREE.CanvasTexture(c);t.wrapS=t.wrapT=THREE.RepeatWrapping;t.repeat.set(wx,wy);return t;};
 const hauch=raster((x,g)=>{for(let i=0;i<5200;i++){const v=104+Math.random()*48|0;x.fillStyle='rgb('+v+','+v+','+v+')';x.fillRect(Math.random()*g,Math.random()*g,1.3,1.3);}},256,2.4,2.4);      /* feines Korn: matte, weiche Oberfläche */
 const noppen=raster((x,g)=>{x.fillStyle='#585858';x.fillRect(0,0,g,g);[[0.25,0.25],[0.75,0.75]].forEach(([a,b])=>{const v=x.createRadialGradient(a*g,b*g,0,a*g,b*g,g*0.2);v.addColorStop(0,'#f0f0f0');v.addColorStop(0.7,'#b0b0b0');v.addColorStop(1,'#585858');x.fillStyle=v;x.beginPath();x.arc(a*g,b*g,g*0.2,0,7);x.fill();});},64,3.4,3.4);
 const rillen=raster((x,g)=>{x.fillStyle='#e0e0e0';x.fillRect(g*0.2,0,g*0.6,g);},32,96,1);      /* Rändel: 96 Rippen um die Kappe */
 const G=new THREE.Group();szene.add(G);
 /* Körper: eigene Form. Breite Griffe, die nach unten außen laufen (liegen in der Handfläche), Gehäuse mit weich gerundeter Kante,
    hinten an den Griffen dicker. Maße in Einheiten: Umriss 18,2 breit, 1,9 dick, an den Griffen bis 3,2. */
 const umriss=(k)=>{const f=new THREE.Shape(),p=(x,y)=>[x*k,y*k];f.moveTo(...p(-5.4,3.25));f.quadraticCurveTo(...p(0,3.6),...p(5.4,3.25));f.bezierCurveTo(...p(7.4,3.05),...p(8.35,1.7),...p(8.7,0.0));
  f.bezierCurveTo(...p(9.1,-2.2),...p(9.3,-5.0),...p(8.25,-6.35));f.bezierCurveTo(...p(7.55,-7.2),...p(6.3,-6.95),...p(5.75,-5.75));f.bezierCurveTo(...p(5.15,-4.4),...p(4.5,-2.5),...p(2.9,-2.15));f.quadraticCurveTo(...p(0,-1.9),...p(-2.9,-2.15));
  f.bezierCurveTo(...p(-4.5,-2.5),...p(-5.15,-4.4),...p(-5.75,-5.75));f.bezierCurveTo(...p(-6.3,-6.95),...p(-7.55,-7.2),...p(-8.25,-6.35));f.bezierCurveTo(...p(-9.3,-5.0),...p(-9.1,-2.2),...p(-8.7,0.0));
  f.bezierCurveTo(...p(-8.35,1.7),...p(-7.4,3.05),...p(-5.4,3.25));return f;};
 const HOCH=1.75,DICK=0.7,RAND=0.6,VORN_Z=DICK/2+RAND;      /* Versatz nach oben; Dicke der geraden Wand; Radius der Kante; z der Vorderseite */
 const kg=new THREE.ExtrudeGeometry(umriss(1),{depth:DICK,bevelEnabled:true,bevelThickness:RAND,bevelSize:RAND,bevelSegments:20,curveSegments:72});kg.translate(0,HOCH,-DICK/2);
 G.add(new THREE.Mesh(kg,new THREE.MeshPhysicalMaterial({color:0x15171b,roughness:0.6,metalness:0,clearcoat:0.1,clearcoatRoughness:0.5,bumpMap:hauch,bumpScale:0.0035,envMapIntensity:0.75})));
 /* Umriss als Punktfolge mit Außen-Normalen: daraus entstehen Fuge, Deck, Griffflächen und die Schultertasten */
 const rund=(()=>{let P=umriss(1).getPoints(36);P=P.filter((p,i)=>!i||p.distanceTo(P[i-1])>1e-3);if(P[0].distanceTo(P[P.length-1])<1e-3)P.pop();const n=P.length;
  return P.map((p,i)=>{const a=P[(i+n-1)%n],b=P[(i+1)%n],l=Math.hypot(b.x-a.x,b.y-a.y)||1;return {x:p.x,y:p.y,nx:-(b.y-a.y)/l,ny:(b.x-a.x)/l};});})();
 const versatz=(ab,z)=>rund.map(p=>new THREE.Vector3(p.x+p.nx*ab,p.y+p.ny*ab+HOCH,z));
 const bahn=(ab,z)=>new THREE.CatmullRomCurve3(versatz(ab,z),true);
 const parallel=(ab,z,dick,stoff)=>new THREE.Mesh(new THREE.TubeGeometry(bahn(ab,z),520,dick,8,true),stoff);
 const fuge=bahn(RAND+0.004,0);
 G.add(parallel(RAND+0.004,0,0.024,metall()));
 /* Deck: Einlage aus dunklem Metall, auf der alle Bedienteile sitzen; darunter die genoppten Griffflächen. Beide enden an derselben Schräge. */
 const schraeg=x=>Math.abs(x)>3.3?-1.8+0.17*(Math.abs(x)-3.3):-99;
 {const Q=versatz(-0.52,0).filter(p=>p.y-HOCH>schraeg(p.x)),f=new THREE.Shape();Q.forEach((p,i)=>i?f.lineTo(p.x,p.y):f.moveTo(p.x,p.y));
  const m=new THREE.Mesh(new THREE.ShapeGeometry(f,8),new THREE.MeshStandardMaterial({color:0x343a43,metalness:0.9,roughness:0.34,envMapIntensity:1.0}));m.position.z=VORN_Z+0.004;G.add(m);
  G.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(Q.map(p=>new THREE.Vector3(p.x,p.y,VORN_Z+0.008)),true,'catmullrom',0),640,0.014,6,true),metall()));}
 [-1,1].forEach(s=>{const Q=versatz(-0.52,0).filter(p=>s*p.x>3.4&&p.y-HOCH<schraeg(p.x)-0.4);if(Q.length<4)return;const f=new THREE.Shape();Q.forEach((p,i)=>i?f.lineTo(p.x,p.y):f.moveTo(p.x,p.y));
  const m=new THREE.Mesh(new THREE.ShapeGeometry(f,8),new THREE.MeshPhysicalMaterial({color:0x0f1114,roughness:0.92,clearcoat:0,bumpMap:noppen,bumpScale:0.022,envMapIntensity:0.5}));m.position.z=VORN_Z+0.004;G.add(m);});
 /* Griffe hinten: liegen in der Hand, darum hier am dicksten */
 [-1,1].forEach(s=>{const griff=new THREE.MeshPhysicalMaterial({color:0x101114,roughness:0.82,clearcoat:0.04,bumpMap:korn,bumpScale:0.02,envMapIntensity:0.55});
  const m=new THREE.Mesh(new THREE.SphereGeometry(1,48,32),griff);m.scale.set(1.9,3.35,1.5);m.position.set(s*7.2,-3.45+HOCH,-0.72);m.rotation.z=s*0.1;G.add(m);});
 const Z=VORN_Z+0.012,teile={},treffer=[];
 const teil=(name,netz,anker)=>{netz.traverse(o=>{if(!o.userData.teil)o.userData.teil=name;if(o.isMesh)treffer.push(o);});G.add(netz);teile[name]={netz,anker:anker||netz.position.clone(),grund:netz.position.clone(),drauf:0,licht:0};return netz;};
 const zyl=(r,h,stoff,r2)=>{const m=new THREE.Mesh(new THREE.CylinderGeometry(r,r2||r,h,64),stoff);m.rotation.x=Math.PI/2;return m;};
 const ring=(r,d,stoff)=>new THREE.Mesh(new THREE.TorusGeometry(r,d,14,96),stoff);
 const kuppel=(r,flach,stoff)=>{const m=new THREE.Mesh(new THREE.SphereGeometry(r,40,14,0,Math.PI*2,0,Math.PI/2),stoff);m.rotation.x=Math.PI/2;m.scale.set(1,flach,1);return m;};
 const schrift=(mal,b,h)=>{const c=document.createElement('canvas');c.width=160;c.height=Math.round(160*(h||b)/b);const x=c.getContext('2d');mal(x,c);const t=new THREE.CanvasTexture(c);t.encoding=THREE.sRGBEncoding;
  return new THREE.Mesh(new THREE.PlaneGeometry(b,h||b),new THREE.MeshBasicMaterial({map:t,transparent:true,depthWrite:false}));};
 const buchstabe=n=>schrift(x=>{x.font='500 96px system-ui,sans-serif';x.textAlign='center';x.textBaseline='middle';x.fillStyle='#e6ebef';x.fillText(n,80,87);},0.74);
 const wort=n=>schrift((x,c)=>{x.font='600 60px system-ui,sans-serif';x.textAlign='center';x.textBaseline='middle';x.fillStyle='rgba(230,235,239,.86)';x.fillText(n,80,c.height/2+3);},0.8,0.35);
 const glanz=()=>lack(0x0b0c0f,0.14,1),fein=()=>metall(),leuchtringe=[];
 /* Knüppel: flache Mulde mit feinem Ring und Lichtring, dünner Schaft, flache Kappe mit geriffeltem Rand. Die Kappe ist ein eigenes Teil (L3/R3 = Knüppel drücken) */
 const knueppel=(name,klick,x,y)=>{const g=new THREE.Group();g.position.set(x,y+HOCH,Z);const mulde=zyl(1.1,0.04,lack(0x08090b,0.22,0.9));g.add(mulde);const r=ring(1.12,0.03,fein());r.position.z=0.025;g.add(r);
  const lr=ring(1.0,0.016,new THREE.MeshBasicMaterial({color:0x5fe3df}));lr.position.z=0.03;g.add(lr);leuchtringe.push(lr);
  const k=new THREE.Group();k.add(kuppel(0.6,0.42,lack(0x101114,0.6,0.1)));const st=zyl(0.25,0.56,lack(0x16181c,0.5,0.2));st.position.z=0.42;k.add(st);const kappe=new THREE.Group();kappe.position.z=0.74;{const hut=new THREE.Mesh(new THREE.CylinderGeometry(0.9,0.8,0.17,96),[new THREE.MeshPhysicalMaterial({color:0x1a1d22,roughness:0.55,clearcoat:0.15,bumpMap:rillen,bumpScale:0.02,envMapIntensity:0.75}),lack(0x1a1d22,0.42,0.3),lack(0x1a1d22,0.42,0.3)]);hut.rotation.x=Math.PI/2;kappe.add(hut);}
  const rand=ring(0.872,0.028,fein());rand.position.z=0.078;kappe.add(rand);const delle=zyl(0.68,0.02,new THREE.MeshStandardMaterial({color:0x0b0c0e,roughness:0.95,bumpMap:korn,bumpScale:0.03}));delle.position.z=0.08;kappe.add(delle);
  kappe.traverse(o=>o.userData.teil=klick);k.add(kappe);g.add(k);g.userData.kipp=k;teil(name,g,new THREE.Vector3(x-0.9,y+HOCH+0.38,Z+0.1));
  teile[klick]={netz:kappe,anker:new THREE.Vector3(x,y+HOCH,Z+0.84),grund:kappe.position.clone(),drauf:0,licht:0};};
 knueppel('LS','L3',-4.85,1.05);knueppel('RS','R3',2.65,-0.6);
 /* A B X Y: kleine glänzende Tasten mit flacher Kuppe und feinem Ring, Buchstabe darauf */
 [['A',4.85,-0.05],['B',5.92,1.02],['X',3.78,1.02],['Y',4.85,2.09]].forEach(([n,x,y])=>{const g=new THREE.Group();g.position.set(x,y+HOCH,Z);const fassung=ring(0.57,0.022,fein());fassung.position.z=0.012;g.add(fassung);
  const k=zyl(0.51,0.15,glanz());k.position.z=0.075;g.add(k);const ku=kuppel(0.51,0.15,glanz());ku.position.z=0.15;g.add(ku);
  const s=buchstabe(n);s.position.z=0.236;g.add(s);teil(n,g,new THREE.Vector3(x,y+HOCH,Z+0.24));});
 /* Steuerkreuz: schlankes Kreuz aus vier einzelnen Armen in einer flachen Mulde */
 {const cx=-2.65,cy=-0.6+HOCH;const schale=zyl(1.14,0.04,lack(0x08090b,0.22,0.9));schale.position.set(cx,cy,Z);G.add(schale);const r=ring(1.16,0.028,fein());r.position.set(cx,cy,Z+0.025);G.add(r);
  const arm=()=>lack(0x1b1e23,0.36,0.5);const mitte=new THREE.Mesh(new THREE.BoxGeometry(0.58,0.58,0.2),arm());mitte.position.set(cx,cy,Z+0.1);G.add(mitte);
  [['DU',0,1],['DD',0,-1],['DL',-1,0],['DR',1,0]].forEach(([n,dx,dy])=>{const m=new THREE.Mesh(new THREE.BoxGeometry(dx?0.62:0.58,dy?0.62:0.58,0.2),arm());m.position.set(cx+dx*0.6,cy+dy*0.6,Z+0.1);teil(n,m,new THREE.Vector3(cx+dx*0.66,cy+dy*0.66,Z+0.2));});}
 /* Ansicht, Menü und Teilen (kleine Tasten mit ihrem Zeichen), mittlere Taste mit Momos Gesicht, Lichtlinie */
 const zeichenAuf={VW:x=>{x.strokeStyle='#e6ebef';x.lineWidth=9;x.strokeRect(36,62,60,60);x.strokeRect(64,36,60,60);},MN:x=>{x.strokeStyle='#e6ebef';x.lineWidth=10;x.lineCap='round';[52,80,108].forEach(y=>{x.beginPath();x.moveTo(40,y);x.lineTo(120,y);x.stroke();});},
  SH:x=>{x.strokeStyle='#e6ebef';x.lineWidth=10;x.lineCap='round';x.lineJoin='round';x.beginPath();x.moveTo(80,110);x.lineTo(80,46);x.moveTo(56,68);x.lineTo(80,44);x.lineTo(104,68);x.moveTo(42,100);x.lineTo(42,124);x.lineTo(118,124);x.lineTo(118,100);x.stroke();}};
 [['VW',-1.3,1.4],['MN',1.3,1.4]].forEach(([n,x,y])=>{const g=new THREE.Group();g.position.set(x,y+HOCH,Z);const k=zyl(0.28,0.1,glanz());k.position.z=0.05;g.add(k);const f=ring(0.335,0.018,fein());f.position.z=0.01;g.add(f);
  const s=schrift(zeichenAuf[n],0.34);s.position.z=0.104;g.add(s);teil(n,g,new THREE.Vector3(x,y+HOCH,Z+0.11));});
 {const g=new THREE.Group();g.position.set(0,2.3+HOCH,Z);const k=zyl(0.5,0.12,glanz());k.position.z=0.06;g.add(k);const f=ring(0.56,0.024,fein());f.position.z=0.012;g.add(f);
  const s=schrift(x=>{x.fillStyle='#5fe3df';const rr=(a,b,w,h,r)=>{x.beginPath();x.moveTo(a+r,b);x.arcTo(a+w,b,a+w,b+h,r);x.arcTo(a+w,b+h,a,b+h,r);x.arcTo(a,b+h,a,b,r);x.arcTo(a,b,a+w,b,r);x.fill();};rr(38,56,32,44,12);rr(90,56,32,44,12);},0.78);s.position.z=0.124;g.add(s);teil('HM',g,new THREE.Vector3(0,2.3+HOCH,Z+0.13));
  const leiste=new THREE.Mesh(new THREE.BoxGeometry(1.8,0.04,0.02),new THREE.MeshBasicMaterial({color:0x5fe3df}));leiste.position.set(0,-0.6+HOCH,Z+0.005);G.add(leiste);teile.HM.leiste=leiste;}
 /* Schultertasten: Teile der Gehäuseform, nicht aufgesetzt. Ein Querschnitt wird an der Oberkante des Umrisses entlanggeführt (fegen):
    LB/RB liegen wie eine Schale um die obere Ecke, von der Vorderseite über die runde Kante bis zur Mitte der Wand, 0,04 über dem
    Gehäuse. LT/RT schließen dahinter an und laufen als gewölbte Abzüge nach hinten unten aus. */
 const kette=bed=>{const n=rund.length;let st=0;for(let i=0;i<n;i++)if(bed(rund[i])&&!bed(rund[(i+n-1)%n])){st=i;break;}const r=[];for(let k=0;k<n;k++){const q=rund[(st+k)%n];if(!bed(q))break;r.push(q);}return r;};
 const fegen=(pts,profil,stoff)=>{const pos=[],idx=[];let m=0;pts.forEach((q,i)=>{const pr=profil(pts.length>1?i/(pts.length-1):0);m=pr.length;pr.forEach(([n,z])=>pos.push(q.x+q.nx*n,q.y+q.ny*n+HOCH,z));});
  for(let i=0;i<pts.length-1;i++)for(let j=0;j<m-1;j++){const a=i*m+j,c=a+m;idx.push(a,c,a+1,a+1,c,c+1);}
  const g=new THREE.BufferGeometry();g.setAttribute('position',new THREE.Float32BufferAttribute(pos,3));g.setIndex(idx);g.computeVertexNormals();return new THREE.Mesh(g,stoff);};
 const naechster=(pts,s,x)=>pts.reduce((a,q)=>Math.abs(s*q.x-x)<Math.abs(s*a.x-x)?q:a,pts[0]);
 const LIPPE=0.04,BAND=0.46;
 const schaleProfil=()=>{const pr=[[-BAND,VORN_Z-0.02],[-BAND,VORN_Z+LIPPE]];for(let k=0;k<=12;k++){const w=k/12*Math.PI/2;pr.push([(RAND+LIPPE)*Math.sin(w),DICK/2+(RAND+LIPPE)*Math.cos(w)]);}pr.push([RAND+LIPPE,0.05],[RAND-0.08,0.05]);return pr;};
 const zugProfil=u=>{const h=Math.pow(Math.max(0,Math.sin(Math.PI*u)),0.55),K=[[RAND-0.15,0.02],[RAND+0.05,-0.01],[RAND+0.06+0.1*h,-0.25-0.22*h],[RAND+0.03+0.1*h,-0.55-0.55*h],[RAND-0.18,-0.75-0.9*h],[RAND-0.55,-0.85-1.0*h],[RAND-0.95,-0.8-0.85*h],[RAND-1.1,-0.5-0.4*h]];
  return new THREE.CatmullRomCurve3(K.map(([n,z])=>new THREE.Vector3(n,z,0))).getPoints(22).map(v=>[v.x,v.y]);};
 [['LB',-1],['RB',1]].forEach(([n,s])=>{const pts=kette(q=>s*q.x>=2.55&&q.y>=1.1),g=new THREE.Group();const m=fegen(pts,schaleProfil,new THREE.MeshPhysicalMaterial({color:0x2a2e36,roughness:0.2,metalness:0.1,clearcoat:0.9,clearcoatRoughness:0.2,envMapIntensity:0.9,side:THREE.DoubleSide}));g.add(m);
  const q=naechster(pts,s,5.0),w=wort(n);w.position.set(q.x-q.nx*BAND*0.52,q.y-q.ny*BAND*0.52+HOCH,VORN_Z+LIPPE+0.006);w.rotation.z=Math.atan2(-q.nx,q.ny);g.add(w);      /* Bezeichnung vorn auf dem Band */
  const a=naechster(pts,s,3.3);teil(n,g,new THREE.Vector3(a.x-a.nx*BAND*0.5,a.y-a.ny*BAND*0.5+HOCH,VORN_Z+LIPPE+0.02));});
 [['LT',-1],['RT',1]].forEach(([n,s])=>{const pts=kette(q=>s*q.x>=3.0&&q.y>=1.75),g=new THREE.Group(),mi=pts[pts.length>>1],dreh=new THREE.Vector3(mi.x+mi.nx*RAND*0.4,mi.y+mi.ny*RAND*0.4+HOCH,-0.1);
  const m=fegen(pts,zugProfil,new THREE.MeshPhysicalMaterial({color:0x1f2329,roughness:0.34,clearcoat:0.5,clearcoatRoughness:0.3,bumpMap:hauch,bumpScale:0.003,envMapIntensity:0.8,side:THREE.DoubleSide}));
  g.position.copy(dreh);m.position.sub(dreh);g.add(m);
  const q=naechster(pts,s,5.2),u=pts.indexOf(q)/(pts.length-1),h=Math.pow(Math.sin(Math.PI*u),0.55),w=wort(n),nn=RAND+0.075+0.1*h,zz=-0.4-0.38*h;
  w.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(new THREE.Vector3(q.ny,-q.nx,0),new THREE.Vector3(0,0,-1),new THREE.Vector3(q.nx,q.ny,0)));w.position.set(q.x+q.nx*nn,q.y+q.ny*nn+HOCH,zz).sub(dreh);g.add(w);
  const a=naechster(pts,s,3.7),ua=pts.indexOf(a)/(pts.length-1),ha=Math.pow(Math.sin(Math.PI*ua),0.55);teil(n,g,new THREE.Vector3(a.x+a.nx*(RAND+0.08+0.1*ha),a.y+a.ny*(RAND+0.08+0.1*ha)+HOCH,-0.4-0.38*ha));});
 /* Effekte (nicht bei „weniger Bewegung“): Welle um eine gedrückte oder gewählte Taste, Lichtpunkt, der die Fuge entlangläuft */
 const wellen=[];const welle=n=>{const p=teile[n];if(ruhig||!p)return;let w=wellen.find(w=>!w.an);if(!w){if(wellen.length>=6)return;const m=new THREE.Mesh(new THREE.RingGeometry(0.93,1,72),new THREE.MeshBasicMaterial({color:0x5fe3df,transparent:true,opacity:0,depthWrite:false,side:THREE.DoubleSide}));G.add(m);w={m};wellen.push(w);}
  w.an=true;w.t=performance.now();w.m.position.copy(p.anker);w.m.position.z+=0.03;w.m.visible=true;};
 const funken=[];if(!ruhig){const c=document.createElement('canvas');c.width=c.height=64;const x=c.getContext('2d'),v=x.createRadialGradient(32,32,0,32,32,32);v.addColorStop(0,'rgba(255,255,255,1)');v.addColorStop(0.35,'rgba(255,255,255,.35)');v.addColorStop(1,'rgba(255,255,255,0)');x.fillStyle=v;x.fillRect(0,0,64,64);const glut=new THREE.CanvasTexture(c);
  for(let i=0;i<7;i++){const f=new THREE.Sprite(new THREE.SpriteMaterial({map:glut,color:0x5fe3df,transparent:true,opacity:0.9*(1-i/7),blending:THREE.AdditiveBlending,depthWrite:false}));f.scale.setScalar(0.42*(1-i/9));G.add(f);funken.push(f);}}
 /* weicher Schatten hinter dem Gamepad */
 {const c=document.createElement('canvas');c.width=c.height=256;const x=c.getContext('2d'),gr=x.createRadialGradient(128,128,10,128,128,128);gr.addColorStop(0,'rgba(0,0,0,.42)');gr.addColorStop(1,'rgba(0,0,0,0)');x.fillStyle=gr;x.fillRect(0,0,256,256);
  const sch=new THREE.Mesh(new THREE.PlaneGeometry(30,20),new THREE.MeshBasicMaterial({map:new THREE.CanvasTexture(c),transparent:true,depthWrite:false}));sch.position.set(0,-1.2,-4.5);szene.add(sch);}
 /* Blick und Bewegung */
 const VORN=[0.2,0],OBEN=[1.12,0];let ziel=VORN.slice(),ist=ruhig?VORN.slice():[0.9,-1.1],zieh=null,t0=performance.now(),gross=ruhig?1:0.55,hover=null;
 /* Abstand so, dass das Gamepad den Platz zwischen den Kacheln füllt (schmal: fast die ganze Breite) und in der Höhe ganz zu sehen ist */
 function groesse(){const w=B.clientWidth,h=B.clientHeight;if(!w||!h)return;const sicht=2*Math.tan(13*Math.PI/180),sp=$('sp-li'),frei=getComputedStyle(sp).display==='none'?0.9:Math.max(0.3,1-2*(sp.offsetWidth+34)/w);
  R.setSize(w,h,false);kam.aspect=w/h;kam.position.set(0,0.5,Math.max(20.6/(frei*sicht*kam.aspect),15.4/(0.8*sicht)));kam.lookAt(0,0.25,0);kam.updateProjectionMatrix();}
 new ResizeObserver(groesse).observe(B);groesse();
 const strahl=new THREE.Raycaster(),maus=new THREE.Vector2();
 function unter(e){const r=cv.getBoundingClientRect();maus.set((e.clientX-r.left)/r.width*2-1,-(e.clientY-r.top)/r.height*2+1);strahl.setFromCamera(maus,kam);const h=strahl.intersectObjects(treffer,false)[0];return h?h.object.userData.teil:null;}
 cv.addEventListener('pointerdown',e=>{zieh=[e.clientX,e.clientY,ziel[0],ziel[1],false];cv.setPointerCapture(e.pointerId);cv.classList.add('zieht');});
 cv.addEventListener('pointermove',e=>{if(zieh){const dx=e.clientX-zieh[0],dy=e.clientY-zieh[1];if(Math.abs(dx)+Math.abs(dy)>4)zieh[4]=true;ziel=[Math.max(-0.9,Math.min(1.5,zieh[2]+dy*0.008)),Math.max(-1.6,Math.min(1.6,zieh[3]+dx*0.008))];return;}
  const t=unter(e);if(t!==hover){if(hover)heben(hover,false);hover=t;if(t)heben(t,true);cv.style.cursor=t?'pointer':'';}});
 cv.addEventListener('pointerup',e=>{cv.classList.remove('zieht');if(zieh&&!zieh[4]){const t=unter(e);if(t)waehlen(t);}zieh=null;});
 cv.addEventListener('pointerleave',()=>{if(hover){heben(hover,false);hover=null;}});
 const sicht=v=>{ziel=(v==='s'?OBEN:VORN).slice();$('sicht-v').setAttribute('aria-pressed',v!=='s');$('sicht-s').setAttribute('aria-pressed',v==='s');};
 $('sicht-v').onclick=()=>sicht('v');$('sicht-s').onclick=()=>sicht('s');
 const akzent=new THREE.Color(),tmp=new THREE.Vector3();
 function linien(){const sv=$('linien'),r=B.getBoundingClientRect();if(getComputedStyle(sv).display==='none')return;let h='';
  for(const n in kacheln){const t=teile[n],q=kacheln[n].querySelector('i').getBoundingClientRect();if(!t||!q.width)continue;tmp.copy(t.anker);G.localToWorld(tmp);tmp.project(kam);
   const x=(tmp.x+1)/2*r.width,y=(1-tmp.y)/2*r.height,un=kacheln[n].classList.contains('un'),ob=un||kacheln[n].classList.contains('ob'),li=q.left<r.left+r.width/2,an=(t.licht>0.3||n===wahl)?' class="an"':'';
   const sx=ob?q.left+q.width/2-r.left:(li?q.right:q.left)-r.left,sy=un?q.top-r.top:ob?q.bottom-r.top:q.top+q.height/2-r.top,kx=ob?sx:sx+(li?26:-26),ky=un?sy-10:ob?sy+10:sy;
   h+='<polyline'+an+' points="'+sx.toFixed(1)+','+sy.toFixed(1)+' '+kx.toFixed(1)+','+ky.toFixed(1)+' '+x.toFixed(1)+','+y.toFixed(1)+'"/><circle'+an+' cx="'+x.toFixed(1)+'" cy="'+y.toFixed(1)+'" r="3"/>';}
  sv.innerHTML=h;}
 function bild(){requestAnimationFrame(bild);if(!B.clientWidth)return;const t=(performance.now()-t0)/1000;akzent.set(css('--momo'));
  ist[0]+=(ziel[0]-ist[0])*0.085;ist[1]+=(ziel[1]-ist[1])*0.085;gross+=(1-gross)*0.07;
  G.rotation.x=ist[0]+(ruhig?0:Math.sin(t*0.8)*0.02);G.rotation.y=ist[1]+(ruhig?0:Math.sin(t*0.55)*0.045);G.position.y=ruhig?0:Math.sin(t*1.1)*0.18;G.scale.setScalar(gross);
  const jetzt=performance.now();
  for(const n in teile){const p=teile[n],soll=(p.gedrueckt||jetzt<(p.tipp||0)?1:0),hell=Math.max(soll,p.hover||n===wahl?0.7:0,p.zug||0);if(ruhig)p.drauf+=(soll-p.drauf)*0.35;else{p.v=((p.v||0)+(soll-p.drauf)*0.3)*0.58;p.drauf+=p.v;}      /* Feder: die Taste schwingt kurz nach */
   p.licht+=(hell-p.licht)*0.2;
   if(!p.fest)p.netz.position.z=p.grund.z-p.drauf*(n==='L3'||n==='R3'?0.14:0.07);
   p.netz.traverse(o=>{if(o.isMesh&&(n==='LS'||n==='RS'?o.userData.teil===n:true))(Array.isArray(o.material)?o.material:[o.material]).forEach(m=>{if(m.emissive)m.emissive.copy(akzent).multiplyScalar(p.licht*0.4);});});}
  wellen.forEach(w=>{if(!w.an)return;const k=(jetzt-w.t)/560;if(k>=1){w.an=false;w.m.visible=false;return;}w.m.scale.setScalar(0.4+(1-Math.pow(1-k,3))*1.15);w.m.material.opacity=0.65*(1-k);w.m.material.color.copy(akzent);});
  funken.forEach((f,i)=>{const u=((t/11-i*0.0045)%1+1)%1;fuge.getPointAt(u,f.position);f.material.color.copy(akzent);});
  teile.HM.leiste.material.color.copy(akzent).multiplyScalar((0.55+0.45*Math.max(0,...Object.values(teile).map(p=>p.licht)))*(ruhig?1:0.86+0.14*Math.sin(t*1.7)));
  leuchtringe.forEach((r,i)=>{const p=teile[i?'RS':'LS'];r.material.color.copy(akzent).multiplyScalar(0.32+0.68*Math.max(p.licht,p.zug||0));});      /* Lichtring unter dem Knüppel: hell, wenn er bewegt wird */
  R.render(szene,kam);linien();}
 requestAnimationFrame(bild);
 window.momoPad={groesse,heben(n,an){if(teile[n])teile[n].hover=an;},zeige(n){sicht(n==='LT'||n==='RT'||n==='LB'||n==='RB'?'s':'v');if(teile[n]){teile[n].tipp=performance.now()+150;welle(n);}try{if(navigator.vibrate)navigator.vibrate(8);}catch(e){}},      /* gewählt: Taste tippt einmal, Welle; am Handy ein kurzer Stoß */
  stand(s,d){const unten=new Set(s.teile||[]),a=s.achsen||[],A=d.achsen,w=i=>a[i]||0;
   for(const n in teile){const u=unten.has(n);if(u&&!teile[n].gedrueckt)welle(n);teile[n].gedrueckt=u;}
   const kipp=(n,x,y)=>{const k=teile[n].netz.userData.kipp;k.rotation.y=w(x)*0.4;k.rotation.x=w(y)*0.4;teile[n].zug=Math.min(1,Math.hypot(w(x),w(y)));};kipp('LS',A.LX,A.LY);kipp('RS',A.RX,A.RY);
   ['LT','RT'].forEach(n=>{const z=s.verbunden&&a.length>A[n]?Math.max(0,(w(A[n])+1)/2):0;teile[n].zug=z;teile[n].fest=true;teile[n].netz.rotation.x=z*0.26;});      /* der Abzug schwenkt nach hinten unten */}};
 if(L)window.momoPad.stand(L.stand,L);}
function mitThree(f){if(window.THREE)return f();let s=document.querySelector('script[src*="three.min.js"]');
 if(!s){s=document.createElement('script');s.src='/web/three.min.js';document.head.appendChild(s);}
 s.addEventListener('load',f);s.addEventListener('error',()=>{$('c3').style.display='none';$('ohne3d').style.display='block';});}
addEventListener('load',()=>setTimeout(()=>mitThree(pad),0));
</script></body></html>""".encode()
