#!/usr/bin/env python3
"""gelenke_seite.py – Dashboard-Seite „Gelenke einrichten“: Momos Servos anlernen (Richtung, Nullstellung, Grenzen).

Angelernt wird im Dashboard, das Studio zeigt mit .
Ablauf und Sicherheit stehen in gelenke_werkstatt.py. Grundsätze der Seite: eine Frage auf einmal, große Knöpfe, Alltagsworte,
nichts bewegt sich ohne Knopfdruck, und bewegt wird immer nur ein Gelenk, langsam und mit wenig Kraft. Grenzen misst der Mensch:
Gelenk stromlos von Hand bis zum Anschlag, die Seite schreibt mit.

Eingebunden in momo_blick.py: Seite /gelenke, Daten /gelenke.json, Aktionen POST /gelenke/<aktion> (JSON). Nur über Tailscale,
nur nach Anmeldung (wie alle Seiten des Dashboards).
"""

import json
import os

SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Gelenke einrichten</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#f2f1ec;--karte:#fff;--mulde:#f1f3f6;--rand:#e4e2db;--text:#1d1d1f;--leise:#6e6e73;--akzent:#138f8b;--momo:#12a8a1;--gut:#2b8a4a;--warn:#b1621a;--krit:#c4472d;--linie:#c9c7bf}
@media (prefers-color-scheme:dark){:root:not([data-design=hell]){--bg:#141516;--karte:#1d1f21;--mulde:#25282b;--rand:#2e3134;--text:#ecebe6;--leise:#a3a29c;--linie:#45484c}}
:root[data-design=dunkel]{--bg:#141516;--karte:#1d1f21;--mulde:#25282b;--rand:#2e3134;--text:#ecebe6;--leise:#a3a29c;--linie:#45484c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--rand)}h1{font-size:17px;margin:0;font-weight:600}
.chip{padding:3px 10px;border-radius:99px;background:var(--karte);border:1px solid var(--rand);font-size:13px;color:var(--leise)}.chip.an{color:var(--gut);border-color:var(--gut)}
main{max-width:1280px;margin:0 auto;padding:16px;display:grid;gap:16px;grid-template-columns:minmax(0,1fr)}
main>*{min-width:0}.arbeit{display:grid;gap:16px;align-content:start}
@media (min-width:860px){.zwei{display:grid;grid-template-columns:minmax(360px,460px) minmax(0,1fr);gap:16px;align-items:start}.figur{position:sticky;top:12px}}
@media (max-width:859px){.zwei{display:grid;gap:16px}.figur svg{max-height:64vh}}
.scharf{display:flex;gap:14px;align-items:center;cursor:pointer}.scharf b{display:block;font-size:17px}
.scharf input{appearance:none;-webkit-appearance:none;flex:none;margin:0;width:64px;height:36px;border-radius:99px;background:var(--linie);position:relative;cursor:pointer;transition:background .15s}
.scharf input::after{content:"";position:absolute;left:4px;top:4px;width:28px;height:28px;border-radius:50%;background:#fff;transition:left .15s}
.scharf input:checked{background:var(--warn)}.scharf input:checked::after{left:32px}.scharf input:focus-visible{outline:2px solid var(--akzent);outline-offset:3px}
.karte.an{border-color:var(--warn)}
.figur svg{display:block;width:100%;height:auto}.figur .auge{fill:#84e1df}.figur image{filter:drop-shadow(0 0 3px rgba(128,128,128,.55))}
.figur text{font:700 46px system-ui,sans-serif;fill:var(--text);text-anchor:middle;pointer-events:none}.figur text.seite{font-size:44px;fill:var(--leise)}
.servo{cursor:pointer;outline:none}.servo circle.flaeche{fill:var(--karte);stroke:var(--leise);stroke-width:8;stroke-dasharray:12 10}
.servo.da circle.flaeche{stroke:var(--gut);stroke-width:12;stroke-dasharray:none}.servo.weg circle.flaeche{stroke:var(--krit);stroke-width:12;stroke-dasharray:none;fill:color-mix(in srgb,var(--krit) 18%,var(--karte))}
.servo.fertig circle.flaeche{fill:color-mix(in srgb,var(--gut) 30%,var(--karte))}
.servo.wahl circle.flaeche{fill:var(--akzent)}.servo.wahl text{fill:#fff}.servo circle.ring{fill:none;stroke:none}.servo.wahl circle.ring,.servo:focus-visible circle.ring{stroke:var(--akzent);stroke-width:10}
.servo.laeuft circle.ring{stroke:var(--warn);stroke-width:16}@media (prefers-reduced-motion:no-preference){.servo.laeuft circle.ring{animation:puls .7s infinite alternate}}@keyframes puls{to{opacity:.25}}
.legende{display:flex;gap:4px 14px;flex-wrap:wrap;font-size:13px;color:var(--leise);margin-top:8px}.legende i{display:inline-block;width:11px;height:11px;border-radius:50%;border:2px dashed var(--leise);margin-right:5px;vertical-align:-1px}
.legende .da{border:3px solid var(--gut)}.legende .weg{border:3px solid var(--krit)}.legende .fertig{border:3px solid var(--gut);background:color-mix(in srgb,var(--gut) 30%,var(--karte))}
.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;padding:14px 16px}.karte h2{font-size:16px;margin:0 0 6px}
.leise{color:var(--leise);font-size:14px}
.schritte{display:flex;gap:6px;flex-wrap:wrap}.schritte button{padding:8px 12px;font-size:13px}
.schritte button[aria-current=step]{background:var(--akzent);border-color:var(--akzent);color:#fff}
.schritte button.erledigt::before{content:"✓ ";color:var(--gut)}.schritte button[aria-current=step].erledigt::before{color:#fff}
button{background:transparent;color:var(--text);border:1px solid var(--linie);border-radius:8px;padding:10px 16px;font:inherit;cursor:pointer}
button.gross{font-size:17px;padding:14px 20px;min-width:180px}button.haupt{background:var(--akzent);border-color:var(--akzent);color:#fff;font-weight:600}
button:disabled{opacity:.45;cursor:default}button:focus-visible{outline:2px solid var(--akzent);outline-offset:2px}
.knoepfe{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}
.liste{display:grid;gap:6px;margin-top:10px}
.zeile{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;align-items:center;padding:8px 10px;border:1px solid var(--rand);border-radius:8px;cursor:pointer}
.zeile.aktiv{border-color:var(--akzent);box-shadow:0 0 0 1px var(--akzent)}.zeile .marke{font-size:13px;color:var(--leise)}.zeile .marke.ok{color:var(--gut)}.zeile .marke.f{color:var(--krit)}
.frage{font-size:18px;font-weight:600;margin:6px 0}
.anleitung{list-style:none;margin:14px 0 0;padding:0;display:grid;gap:8px}
.anleitung li{display:grid;grid-template-columns:34px minmax(0,1fr);gap:12px;padding:12px;border-radius:12px;border:1px solid var(--linie)}
.anleitung li>i{font-style:normal;font-weight:700;width:32px;height:32px;border-radius:50%;display:grid;place-items:center;background:var(--mulde);color:var(--leise)}
.anleitung li>div>:first-child{margin:4px 0 0}.anleitung p{margin:6px 0 0}.anleitung li:not(.dran,.ok){opacity:.55}
.anleitung li.dran{border:2px solid var(--akzent)}.anleitung li.dran>i{background:var(--akzent);color:#fff}.anleitung li.ok>i{background:var(--gut);color:#fff}
.mass{position:relative;height:118px;margin:10px 4px 0;overflow:hidden}.mass .bahn{position:absolute;left:0;right:0;top:52px;height:26px;border-radius:8px;background:color-mix(in srgb,var(--krit) 22%,var(--mulde))}
.mass .gruen{position:absolute;top:52px;height:26px;background:color-mix(in srgb,var(--gut) 45%,var(--mulde))}
.mass .spur{position:absolute;top:57px;height:16px;border-radius:4px;background:var(--warn);opacity:.85}
.mass .strich{position:absolute;top:78px;width:1px;height:8px;background:var(--leise)}.mass .zahl{position:absolute;top:88px;transform:translateX(-50%);font-size:12px;color:var(--leise)}
.mass .zeiger{position:absolute;top:34px;height:48px;width:4px;margin-left:-2px;background:var(--text);border-radius:2px;transition:left .28s linear}
.mass .zeiger b{position:absolute;bottom:50px;left:50%;transform:translateX(-50%);background:var(--text);color:var(--karte);border-radius:8px;padding:3px 9px;font-size:16px;white-space:nowrap}
.mass_text{display:flex;justify-content:space-between;gap:8px 16px;flex-wrap:wrap;font-size:14px}
.mbox{display:grid;grid-template-columns:210px minmax(0,1fr);gap:14px;align-items:center;margin-top:12px;padding:12px;border-radius:12px;background:var(--mulde)}.mbox p{margin:4px 0 0}
.mbild{display:block;width:100%;height:auto}.mbild .lot{stroke:var(--akzent);stroke-width:3.5;stroke-dasharray:9 7}.mbild .ring{fill:none;stroke:var(--akzent);stroke-width:5}.mbild image{filter:drop-shadow(0 0 2.5px rgba(0,0,0,.55))}.mbild text{font-size:22px;font-weight:600;fill:var(--text)}
.mzwei{display:grid;grid-template-columns:1fr 1fr;gap:10px;max-width:560px}.mzwei>div{background:var(--mulde);border-radius:12px;padding:8px}.mzwei p{margin:0;text-align:center;font-size:14px}
@media(max-width:520px){.mbox{grid-template-columns:1fr}.mbox .mbild{max-width:230px;margin:0 auto}}
.balken{position:relative;height:34px;background:var(--mulde);border-radius:6px;margin:14px 0 22px}
.balken .bau{position:absolute;top:0;bottom:0;background:color-mix(in srgb,var(--momo) 18%,transparent);border-left:2px dashed var(--momo);border-right:2px dashed var(--momo)}
.balken .gem{position:absolute;top:8px;bottom:8px;background:var(--akzent);opacity:.55;border-radius:3px}
.balken .ist{position:absolute;top:-4px;bottom:-4px;width:3px;background:var(--text);border-radius:2px}
.balken .skala{position:absolute;top:38px;font-size:12px;color:var(--leise);transform:translateX(-50%)}
.hinweis{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--warn) 12%,transparent);color:var(--text);margin-top:10px;font-size:14px}
.ok-box{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--gut) 12%,transparent);margin-top:10px;font-size:14px}
label.check{display:flex;gap:10px;align-items:flex-start;margin:8px 0;font-size:15px}label.check input{width:22px;height:22px;flex:none}
.meld{font-size:13px;color:var(--leise);margin:2px 0}
.werte{font-variant-numeric:tabular-nums}
[hidden]{display:none!important}
@media (max-width:520px){button.gross{min-width:0;width:100%}}
</style></head><body>
<header><h1>Gelenke einrichten</h1><span class="chip" id="chip">aus</span><span style="flex:1"></span>
</header>
<main>
<section class="karte" id="k_scharf">
 <label class="scharf"><input type="checkbox" role="switch" id="scharf"><span><b>Ich weiß, was ich tue: Servos scharf schalten</b>
 <span class="leise" id="t_scharf">Schaltet Beine, Arme, Hals, Kopf und Antennen zum Einrichten frei.</span></span></label>
 <p class="meld" id="m_start"></p>
</section>
<section class="karte" id="k_aktiv" hidden aria-live="polite"></section>
<div class="zwei">
<section class="karte figur"><h2>Welcher Servo ist das?</h2>
 <div id="figur"></div>
 <div class="legende"><span><i class="da"></i>antwortet</span><span><i class="weg"></i>antwortet nicht</span><span><i></i>noch nicht geprüft</span><span><i class="fertig"></i>eingerichtet</span></div>
 <p class="leise">So wie hier steht Momo in der Mittelstellung: Beine gestreckt, Arme gerade runter, Kopf gerade, Antennen senkrecht.</p>
 <div id="f_info" aria-live="polite"></div>
 <div class="knoepfe"><button id="b_suchen" hidden>Servos neu suchen</button></div>
</section>
<div class="arbeit">
<nav class="schritte" id="bereiche" aria-label="Was richtest du ein?" hidden></nav>
<nav class="schritte" id="schritte" aria-label="Schritte"></nav>
<div id="h_bereich" hidden></div>

<section class="karte" data-s="0">
 <h2>1 · Vorbereiten</h2>
 <p class="leise">Hier lernt Momo, wo seine Gelenke gerade sind und wie weit sie gehen dürfen. Das machst du einmal nach dem Bauen und nach jedem Umbau.</p>
 <p>Bevor du oben scharf schaltest:</p>
 <ul><li>Momo liegt auf dem Rücken oder hängt im Ständer. Die Füße berühren nichts, die Arme hängen frei. Neben dem Kopf ist Platz für die Antennen.</li>
 <li>Er hängt am Netzteil, nicht am Akku.</li>
 <li>Eine Hand ist am Not-Aus (XT60-Brücke). Wenn etwas klemmt oder komisch klingt: sofort ziehen.</li>
 <li>Ein Erwachsener ist dabei.</li></ul>
 <p class="leise">Auch scharf geschaltet bewegt sich nichts von selbst. Erst „Bewegen“ gibt genau einem Servo kurz Kraft, langsam und nur in seinem erlaubten Bereich. Alle anderen bleiben weich, damit du sie von Hand stellen kannst.</p>
</section>

<section class="karte" data-s="1" hidden>
 <h2>2 · Welches Gelenk ist welches?</h2>
 <p class="leise">Bei jedem Gelenk dasselbe: Stellung prüfen, Momo bewegen lassen, sagen, was du gesehen hast. Danach kommt von selbst das nächste.</p>
 <div id="r_kopf"></div>
 <div id="r_skala"></div>
 <div id="r_mitte"></div>
 <ol class="anleitung" id="r_frage"></ol>
 <p class="frage" style="font-size:16px;margin-top:18px">Alle Gelenke</p>
 <div class="liste" id="r_liste"></div>
</section>

<section class="karte" data-s="2" hidden>
 <h2>3 · Nullstellung</h2>
 <p class="leise">Jetzt sind alle Servos stromlos. Bring die Gelenke von Hand in die gezeigte Haltung und drück auf „So steht es“.</p>
 <div id="n_wahl"></div><div id="n_bild"></div><div id="n_inhalt"></div>
</section>

<section class="karte" data-s="3" hidden>
 <h2>4 · Wie weit darf es gehen?</h2>
 <p class="leise">Wähle ein Gelenk und drück auf „Messen“. Beweg es dann von Hand langsam bis es nicht weiter geht, in beide Richtungen. Momo merkt sich die Anschläge und bleibt später 5° davor. Weiter als der Bauplan erlaubt (gestrichelt) geht es nie.</p>
 <div id="g_inhalt"></div>
 <div class="liste" id="g_liste"></div>
</section>

<section class="karte" data-s="4" hidden>
 <h2>5 · Probefahrt</h2>
 <p class="leise">Jedes Gelenk fährt langsam fast bis an seine neue Grenze und zurück. Klemmt es, hört es von selbst auf.</p>
 <div class="liste" id="p_liste"></div>
 <div id="p_tempo" hidden><h3>So schnell wie bei einer Geste</h3>
  <p>Beide Antennen hängen kurz herunter, schnellen hoch und spielen „Freuen“ mit vollem Tempo. Hände und Kabel weg.</p>
  <div class="knoepfe"><button class="gross haupt" id="b_tempo">Beide im Gesten-Tempo</button></div><p class="leise" id="p_tempo_t"></p></div>
</section>

<section class="karte" data-s="5" hidden>
 <h2>6 · Speichern</h2>
 <div id="s_inhalt"></div>
 <div class="knoepfe"><button class="gross haupt" id="b_speichern">Speichern</button></div>
 <p>Nach dem Speichern prüfen, ob es passt: Unter <a href="/bewegung">Bewegung</a> „Nur hinstellen, ohne Controller“. Die Beine bekommen Strom, Momo stellt sich in die Stehpose. „Servos stromlos“ schaltet sie wieder ab. Nach einem Neustart sind die Beine aus.</p>
 <p class="meld" id="m_speichern"></p>
</section>

<section class="karte"><h2 style="font-size:14px">Was gerade passiert</h2><div id="meldungen" class="leise">–</div></section>
</div></div>
</main>
<script>
const NAMEN_S=['Vorbereiten','Gelenke zuordnen','Nullstellung','Grenzen','Probefahrt','Speichern'];
let Z=null, nErg={}, gErg={}, schritt=0, rWahl=null, rGewackelt=false, gWahl=null, gruppeN=0, beschaeftigt=false;
const $=s=>document.querySelector(s), esc=t=>String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function post(a,d){const r=await fetch('/gelenke/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d||{})});return r.json();}
function erledigt(s){if(!Z)return false;const g=Z.gelenke;
 if(s===0)return Z.verbunden; if(s===1)return g.every(x=>x.geprueft&&x.geprueft.richtung); if(s===2)return g.every(x=>x.geprueft&&x.geprueft.null);
 if(s===3)return g.every(x=>x.geprueft&&x.geprueft.grenzen); if(s===4)return g.every(x=>x.probe); return gespeichert();}
function gespeichert(){return !!(Z.bereiche.find(b=>b.id===Z.bereich)||{}).aktiv;}
function schritteZeichnen(){$('#schritte').innerHTML=NAMEN_S.map((n,i)=>`<button data-i="${i}" ${i===schritt?'aria-current="step"':''} class="${erledigt(i)?'erledigt':''}" ${(!Z||!Z.verbunden)&&i>0?'disabled':''}>${i+1} ${n}${i===5&&Z&&Z.fertig&&!gespeichert()?' (noch offen)':''}</button>`).join('');
 document.querySelectorAll('[data-s]').forEach(e=>e.hidden=+e.dataset.s!==schritt);}
$('#schritte').onclick=e=>{const b=e.target.closest('button');if(!b||b.disabled)return;schritt=+b.dataset.i;zeichnen();};
// ---- Schalter: verbinden und Servos suchen; aus = alles stromlos, Verbindung zu
let schaltet=false;
$('#scharf').onchange=async e=>{const an=e.target.checked;schaltet=true;e.target.disabled=true;$('#m_start').textContent=an?'Suche die Servos …':'Schalte ab …';let r;
 try{r=await post(an?'starten':'beenden');}catch(x){r={ok:false,fehler:'Momo ist nicht erreichbar.'};}
 $('#m_start').textContent=r.ok?'':r.fehler;schritt=an&&r.ok?1:0;rGewackelt=beschaeftigt=false;laeuft=null;schaltet=false;e.target.disabled=false;await holen();};
$('#b_suchen').onclick=async()=>{const b=$('#b_suchen');b.disabled=true;b.textContent='Suche …';const r=await post('suchen');b.disabled=false;b.textContent='Servos neu suchen';await holen();if(!r.ok)meld(r.fehler);};
// ---- Grafik: Momo von vorn, seine rechte Seite ist links im Bild
let laeuft=null, fSig='';
const ORT={antenne_r:[700,255],antenne_l:[900,255],head_roll:[735,650],head_yaw:[865,650],head_pitch:[800,766],neck_pitch:[800,880]};   // Bildpunkte wie in web/gen_gelenke.py
[[1,'left','l'],[-1,'right','r']].forEach(([v,s,k])=>{const x=d=>800+v*d;
 Object.assign(ORT,{[s+'_hip_yaw']:[x(88),1028],[s+'_hip_roll']:[x(88),1143],[s+'_hip_pitch']:[x(262),1140],[s+'_knee']:[x(227),1325],[s+'_ankle']:[x(227),1512],
  ['arm_'+k+'_1']:[x(280),872],['arm_'+k+'_2']:[x(400),855],['arm_'+k+'_3']:[x(400),1030],['arm_'+k+'_4']:[x(400),1165],['arm_'+k+'_5']:[x(400),1300]});});
function gewaehlt(){return schritt===3?gWahl:schritt===1?rWahl:fWahl;}
let fWahl=null;
function figurZeichnen(){const w=gewaehlt(),sig=JSON.stringify([Z.alle,w,laeuft,Z.verbunden]);if(sig===fSig)return;fSig=sig;
 const fokus=document.activeElement&&document.activeElement.dataset?document.activeElement.dataset.f:null;
 let h=`<svg viewBox="120 110 1360 1625" role="group" aria-label="Momo von vorn mit allen Servos"><image href="/web/gelenke.png" x="120" y="110" width="1360" height="1560"/>
 <rect class="auge" x="704" y="478" width="66" height="72" rx="20"/><rect class="auge" x="830" y="478" width="66" height="72" rx="20"/>
 <text class="seite" x="330" y="1716">Momos rechte Seite</text><text class="seite" x="1270" y="1716">Momos linke Seite</text>`;
 h+=Z.alle.map(g=>{const[x,y]=ORT[g.name],k=[g.da===true?'da':g.da===false?'weg':'',g.fertig?'fertig':'',g.name===w?'wahl':'',g.name===laeuft?'laeuft':''].join(' ');
  return `<g class="servo ${k}" data-f="${g.name}" role="button" tabindex="0" aria-pressed="${g.name===w}" aria-label="Nummer ${g.id}, ${esc(g.titel)}${g.da===false?', antwortet nicht':''}"><title>${g.id} · ${esc(g.titel)}</title><circle class="ring" cx="${x}" cy="${y}" r="66"/><circle class="flaeche" cx="${x}" cy="${y}" r="50"/><text x="${x}" y="${y+16}">${g.id}</text></g>`;}).join('');
 $('#figur').innerHTML=h+'</svg>';if(fokus){const f=$(`[data-f="${fokus}"]`);if(f)f.focus();}
 const g=Z.alle.find(x=>x.name===w);$('#f_info').innerHTML=g?`<p class="frage">Nummer ${g.id}: ${esc(g.titel)}</p><p style="margin:0">Dieser Servo ${esc(g.sichtbar)}.${g.da===false?' <b style="color:var(--krit)">Er antwortet nicht.</b>':''}</p>`:'<p class="leise">Tipp auf einen Servo, dann steht hier, was er macht.</p>';
 $('#b_suchen').hidden=!Z.verbunden;}
async function figurWahl(n){const g=Z.alle.find(x=>x.name===n);if(!g||beschaeftigt)return;fWahl=n;
 if(Z.verbunden&&g.bereich!==Z.bereich&&!(await bereichWechseln(g.bereich)))return;
 if(Z.verbunden){rGewackelt=false;rWahl=n;if(!Z.messen)gWahl=n;const i=Z.gruppen.findIndex(x=>x.gelenke.includes(n));if(i>=0)gruppeN=i;}zeichnen();}
$('#figur').onclick=e=>{const s=e.target.closest('.servo');if(s)figurWahl(s.dataset.f);};
$('#figur').onkeydown=e=>{const s=e.target.closest('.servo');if(s&&(e.key==='Enter'||e.key===' ')){e.preventDefault();figurWahl(s.dataset.f);}};
const nr=n=>{const g=Z.alle.find(x=>x.name===n);return g?`<span class="marke werte">Nr. ${g.id}</span> `:'';};
function gelenk(n){return Z.gelenke.find(x=>x.name===n);}
function marke(ok,f){return ok?'<span class="marke ok">erledigt</span>':(f?'<span class="marke f">prüfen</span>':'<span class="marke">offen</span>');}
// ---- Bereich: Beine, Hals und Kopf, Arme, Antennen
function bereicheZeichnen(){const e=$('#bereiche');e.hidden=!Z.verbunden;
 e.innerHTML=(Z.bereiche||[]).map(b=>`<button data-b="${b.id}" ${b.id===Z.bereich?'aria-current="step"':''} class="${b.offen||!b.aktiv?'':'erledigt'}">${esc(b.titel)} ${b.offen?`(${b.anzahl-b.offen} von ${b.anzahl})`:b.aktiv?'':'(noch nicht aktiv)'}</button>`).join('');
 const st=Z.gelenke.filter(g=>g.stumm).map(g=>g.titel),t=Z.verbunden?[...Z.gruende]:[];
 if(Z.verbunden&&st.length&&st.length<Z.gelenke.length)t.push(`Antworten nicht: ${st.join(', ')}. Strom aus, Kabel prüfen, wieder einschalten und „Servos neu suchen“ drücken. Die übrigen kannst du schon einrichten.`);
 $('#h_bereich').hidden=!t.length;$('#h_bereich').innerHTML=t.map(x=>`<p class="hinweis" style="margin-top:0">${esc(x)}</p>`).join('');}
async function bereichWechseln(id){const w=Z.bereiche.find(x=>x.id===id);if(beschaeftigt||w.warnung&&!confirm(w.warnung))return false;
 const r=await post('bereich',{bereich:id});rWahl=gWahl=fWahl=null;rGewackelt=false;gruppeN=0;if(schritt<1)schritt=1;await holen();if(!r.ok)meld(r.fehler);return r.ok;}
$('#bereiche').onclick=e=>{const b=e.target.closest('button');if(b&&b.dataset.b!==Z.bereich)bereichWechseln(b.dataset.b);};
// ---- 2 Zuordnen
// Skala: zeigt die Stellung live. Im grünen Bereich nah heran (10° sind dann gut zu sehen), außerhalb der ganze Weg.
const grad=v=>String(Math.round(v)).replace('-','−')+'°',setze=(el,h)=>{if(el._h!==h){el._h=h;el.innerHTML=h;return true;}};
let mass=null,spur=null;
function massFenster(g,w,raus){const [a,b]=g.frei;if(raus)return [Math.min(a,w)-28,Math.max(b,w)+28];return [w-25,w+25];}
function skalaZeichnen(){const g=gelenk(rWahl),w=Z.gelenk[rWahl],el=$('#r_skala');if(!g||w==null||g.stumm){mass=null;el.innerHTML='';return;}
 const raus=w<g.frei[0]||w>g.frei[1],f=mass&&mass.f;
 if(!mass||mass.n!==rWahl||(!laeuft&&!rGewackelt&&mass.raus!==raus)||w<f[0]+2||w>f[1]-2){const n=massFenster(g,w,raus),p=v=>Math.max(0,Math.min(100,(v-n[0])/(n[1]-n[0])*100)),s=n[1]-n[0]>120?30:10;
  let h='<div class="mass"><div class="bahn"></div>'+`<div class="gruen" style="left:${p(g.frei[0])}%;width:${p(g.frei[1])-p(g.frei[0])}%"></div><div class="spur" hidden></div>`;
  for(let v=Math.ceil((n[0]+1)/s)*s;v<n[1]-1;v+=s)h+=`<span class="strich" style="left:${p(v)}%"></span><span class="zahl werte">${grad(v)}</span>`.replace('class="zahl werte"',`class="zahl werte" style="left:${p(v)}%"`);
  el.innerHTML=h+'<div class="zeiger"><b class="werte"></b></div></div><div class="mass_text"><span id="m_links"></span><b class="werte" id="m_weg"></b></div>';mass={n:rWahl,f:n,raus};}
 const p=v=>Math.max(1,Math.min(99,(v-mass.f[0])/(mass.f[1]-mass.f[0])*100)),z=el.querySelector('.zeiger');z.style.left=p(w)+'%';z.firstChild.textContent=grad(w);
 if(laeuft===rWahl){spur=spur&&spur.n===rWahl?spur:{n:rWahl,a:w,b:w};spur.a=Math.min(spur.a,w);spur.b=Math.max(spur.b,w);}
 const sp=el.querySelector('.spur'),da=spur&&spur.n===rWahl&&(laeuft||rGewackelt);sp.hidden=!da;if(da){sp.style.left=p(spur.a)+'%';sp.style.width=Math.max(.6,p(spur.b)-p(spur.a))+'%';}
 $('#m_links').textContent=da?'Orange: so weit hat es sich bewegt':g.mitte&&g.mitte.stand==='setzen'?'Die Zahl stimmt erst, wenn die Mitte gesetzt ist.':raus?'Der Strich: hier steht es. Er muss ins Grüne.':'Der Strich: hier steht das Gelenk gerade';
 $('#m_weg').textContent=da?`bewegt: ${grad(spur.b-spur.a)}`:'';}
// Bild der Mittelstellung: Lot = so muss die Linie laufen, Ring = dieser Servo
const MITTE_ORTE=/*ORTE*/;
function mitteBild(gr,blick,wer){const o=MITTE_ORTE[gr][blick],lote=[].concat(wer&&Array.isArray(o.lot)?o[wer][0]:o.lot),links=gr.endsWith('_l');
 return `<svg class="mbild" viewBox="50 10 300 380" role="img" aria-label="Mittelstellung, Ansicht von ${blick==='vorn'?'vorn':'der Seite'}"><image href="/web/mitte_${gr}_${blick}.png" width="400" height="400"/>${lote.map(x=>`<line class="lot" x1="${x}" x2="${x}" y1="24" y2="352"/>`).join('')}`
  +(wer?`<circle class="ring" cx="${o[wer][0]}" cy="${o[wer][1]}" r="17"/>`:'')
  +(blick==='seite'?`<text x="${links?58:342}" y="380" text-anchor="${links?'start':'end'}">${links?'← vorn':'vorn →'}</text>`:'')+'</svg>';}
let alle0Bereit=false;
const ALLE0={arme:{wer:'Alle Arme',text:'Beide Arme gerade nach unten hängen lassen wie im Bild, Ellbogen gestreckt, Greifer zu.',bereit:'Arme hängen wie im Bild? Noch einmal drücken'},
 antennen:{wer:'Alle Antennen',text:'Beide Antennen gerade nach oben stellen wie im Bild. Kippen sie weg, halte sie fest, bis die Meldung kommt.',bereit:'Antennen stehen senkrecht? Noch einmal drücken'}};
function richtungZeichnen(){const offen=Z.gelenke.filter(x=>!(x.geprueft&&x.geprueft.richtung));if(!rWahl||!gelenk(rWahl))rWahl=(offen.find(g=>!g.stumm)||offen[0]||Z.gelenke[0]).name;
 const g=gelenk(rWahl),w=Z.gelenk[rWahl],[a,b]=g.frei,raus=w!=null&&(w<a||w>b),lauf=laeuft===rWahl,s=(Z.alle.find(x=>x.name===rWahl)||{}).sichtbar||'',k=Z.gelenke.indexOf(g)+1;
 setze($('#r_kopf'),`<p class="frage">${nr(rWahl)}${esc(g.titel)} <span class="marke">${k} von ${Z.gelenke.length}</span></p><p style="margin:0">Dieser Servo ${esc(s)}.</p>${g.hinweis?`<div class="hinweis">${esc(g.hinweis)}</div>`:''}${ALLE0[Z.bereich]&&Z.gelenke.some(x=>!x.stumm&&!(x.geprueft&&x.geprueft.null))?`<div class="hinweis"><b>Zuerst ${ALLE0[Z.bereich].wer.toLowerCase().replace(/ ./,x=>x.toUpperCase())} auf 0.</b> ${ALLE0[Z.bereich].text} Dann einmal drücken. Nichts bewegt sich dabei.<div class="knoepfe"><button class="gross haupt" id="b_alle0" ${beschaeftigt?'disabled':''}>${alle0Bereit?ALLE0[Z.bereich].bereit:ALLE0[Z.bereich].wer+' auf 0 setzen'}</button></div></div>`:''}`);
 const b0=$('#b_alle0');if(b0)b0.onclick=async()=>{if(!alle0Bereit){alle0Bereit=true;setTimeout(()=>{alle0Bereit=false;zeichnen();},6000);return zeichnen();}
  alle0Bereit=false;beschaeftigt=true;zeichnen();const r=await post('mitte_alle',{});beschaeftigt=false;spur=null;rGewackelt=false;await holen();meld(r.ok?ALLE0[Z.bereich].wer+' stehen auf 0. Jetzt Gelenk für Gelenk „Bewegen“.':r.fehler);};
 skalaZeichnen();
 setze($('#r_mitte'),`<div class="mbox">${mitteBild(g.gruppe,g.null.blick,g.name)}<div><b>So steht es in der Mitte (0°)</b><p>${esc(g.null.text)}</p><p class="leise">Ansicht von ${g.null.blick==='vorn'?'vorn':'der Seite'}. Der Ring zeigt den Servo, die gestrichelte Linie ist senkrecht.</p></div></div>`);
 const weg=spur&&spur.n===rWahl?Math.max(spur.b-spur.a,Z.weg&&Z.weg[rWahl]||0):(Z.weg&&Z.weg[rWahl]||0),m=g.mitte,dran=g.stumm?0:m?1:rGewackelt?3:lauf?2:raus?1:2;
 const li=(n,t,x)=>`<li class="${dran===n?'dran':dran>n?'ok':''}"><i>${dran>n?'✓':n}</i><div><b>${t}</b>${dran===n?x:''}</div></li>`;
 const knopf=g.plus?`<button class="gross" data-a="plus">${esc(g.plus[0])}</button><button class="gross" data-a="minus">${esc(g.plus[1])}</button>`:'<button class="gross haupt" data-a="plus">Ja, genau dieses Gelenk</button>';
 const neu=setze($('#r_frage'),g.stumm?'<li class="dran"><i>!</i><div><b>Dieser Servo antwortet nicht</b><p>Strom und Kabel prüfen, dann links „Servos neu suchen“ drücken. Die anderen kannst du schon machen.</p></div></li>':
  (m&&m.stand==='setzen'?li(1,'Mitte setzen: Arm so hängen lassen wie im Bild',`<p>Dieser Servo ist neu und kennt seine Mitte noch nicht, darum zeigt er ${grad(w??0)}. Stell den Arm so hin wie im Bild oben, das wird seine 0°. Dann drück den Knopf. Der Arm bewegt sich dabei nicht.</p><div class="knoepfe"><button class="gross haupt" id="b_mitte" ${beschaeftigt?'disabled':''}>Arm hängt: Mitte setzen</button></div>`)
  :m?li(1,m.sprung?'Stopp: Die Zahl ist gesprungen':'Mitte prüfen: Arm von Hand schwenken',m.sprung?'<p>So darf Momo den Arm nicht bewegen. Lass ihn hängen und setz die Mitte noch einmal. Springt die Zahl wieder, bitte nicht weitermachen.</p><div class="knoepfe"><button class="gross haupt" id="b_mitte">Arm hängt: Mitte setzen</button></div>'
   :`<p>Die Mitte ist gesetzt. Schwenk den Arm jetzt langsam von Hand, erst ein Stück nach vorn, dann ein Stück nach hinten. Die Zahl muss einmal unter ${grad(-m.soll)} und einmal über ${grad(m.soll)} gehen.</p><p>${m.von<=-m.soll?'✓':'○'} unter ${grad(-m.soll)} &nbsp; ${m.bis>=m.soll?'✓':'○'} über ${grad(m.soll)}</p>`)
  :li(1,raus&&dran===1?'Dreh das Gelenk mit der Hand ins Grüne':'Stellung passt',`<p>Es steht zu weit am Rand, darum bewegt Momo es nicht. Dreh langsam und schau auf die Skala: Die Zahl muss ${w>b?`kleiner werden, bis unter ${grad(b)}`:`größer werden, bis über ${grad(a)}`}.</p><p class="leise">Geht es nicht weiter, nichts erzwingen. Dann sitzt der Servo-Arm versetzt.</p>`))
  +li(2,lauf?'Momo bewegt es gerade, schau hin':'Hand weg und „Bewegen“ drücken',lauf?'<p>Langsam ein Stück hin und wieder zurück. Auf der Skala wird der Weg orange.</p>':`<p>Den Rest macht Momo selbst: Er dreht das Gelenk etwa 10° und wieder zurück, das dauert rund 3 Sekunden.</p><div class="knoepfe"><button class="gross haupt" id="b_wackeln" ${beschaeftigt?'disabled':''}>Bewegen</button></div>`)
  +li(3,'Sag, was du gesehen hast',`<p>${weg>=1.5?`Gemessen: Es hat sich um <b>${grad(weg)}</b> bewegt. ${g.plus?'Wohin ging es zuerst? Vorn ist da, wo Momos Gesicht ist.':'War es dieses Gelenk?'}`:'Gemessen: <b>Es hat sich nicht bewegt.</b> Hast du trotzdem etwas gesehen?'}</p><div class="knoepfe">${knopf}<button class="gross" data-a="nichts">Nichts oder ein anderes</button><button data-a="nochmal">Noch einmal</button></div>`));
 setze($('#r_liste'),Z.gelenke.map(x=>`<div class="zeile ${x.name===rWahl?'aktiv':''}" data-n="${x.name}"><span>${nr(x.name)}${esc(x.titel)}</span>${x.stumm?'<span class="marke f">antwortet nicht</span>':marke(x.geprueft&&x.geprueft.richtung,x.hinweis)}</div>`).join(''));
 if(!neu)return;
 const bm=$('#b_mitte');if(bm)bm.onclick=async()=>{beschaeftigt=true;bm.disabled=true;const r=await post('mitte',{gelenk:rWahl});beschaeftigt=false;spur=null;mass=null;await holen();if(!r.ok)meld(r.fehler);};
 const bw=$('#b_wackeln');if(bw)bw.onclick=async()=>{const n=rWahl;beschaeftigt=true;spur=null;laeuft=n;zeichnen();const r=await post('wackeln',{gelenk:n});
  setTimeout(()=>{beschaeftigt=false;laeuft=null;rGewackelt=r.ok&&rWahl===n;if(!r.ok)meld(r.fehler);zeichnen();},(r.ok?(r.dauer_s||1.5)+0.6:0)*1000);};
 $('#r_frage').querySelectorAll('[data-a]').forEach(b=>b.onclick=async()=>{const a=b.dataset.a;if(a==='nochmal'){rGewackelt=false;spur=null;return zeichnen();}
  const r=await post('richtung',{gelenk:rWahl,bewegt:a!=='nichts',plus:a==='plus'});rGewackelt=false;spur=null;
  if(r.ok&&a!=='nichts'){const i=Z.gelenke.findIndex(x=>x.name===rWahl),rest=[...Z.gelenke.slice(i+1),...Z.gelenke.slice(0,i)],n=rest.find(x=>!x.stumm&&!(x.geprueft&&x.geprueft.richtung));if(n)rWahl=n.name;}await holen();if(!r.ok)meld(r.fehler);});}
$('#r_liste').onclick=e=>{const z=e.target.closest('.zeile');if(z&&!beschaeftigt){spur=null;rWahl=z.dataset.n;rGewackelt=false;zeichnen();}};
// ---- 3 Nullstellung
function nullZeichnen(){const gr=Z.gruppen[gruppeN];const fertig=gr.gelenke.every(n=>gelenk(n).geprueft.null);
 const wahl=`<div class="knoepfe">${Z.gruppen.map((g,i)=>`<button ${i===gruppeN?'class="haupt"':''} data-g="${i}">${esc(g.titel)}${g.gelenke.every(n=>gelenk(n).geprueft.null)?' ✓':''}</button>`).join('')}</div>`;
 const wahl2=`<p class="frage">${esc(gr.haltung)}</p><p>Stell alles von Hand so hin wie auf den Bildern. Diese Stellung merkt sich Momo als Mitte, also als 0°. Die gestrichelte Linie ist senkrecht.</p>`;
 let h=`<div class="liste werte">${gr.gelenke.map(n=>{const g=gelenk(n),w=Z.roh[n];return `<div class="zeile"><span>${nr(n)}${esc(g.titel)}<br><span class="leise">${esc(g.null.text)}</span></span><span class="marke">${w==null?'–':(Z.gelenk[n]??0).toFixed(1)+'°'}</span></div>`;}).join('')}</div>`;
 const ne=nErg[gr.id];h+=`<div class="knoepfe"><button class="gross haupt" id="b_null">So steht es</button></div><div>${ne?ne:(fertig?'<div class="ok-box">Gemerkt. Die Zahlen oben sollten jetzt nahe 0° sein.</div>':'')}</div>`;
 setze($('#n_bild'),`<div class="mzwei">${['vorn','seite'].map(b=>`<div>${mitteBild(gr.id,b)}<p>${b==='vorn'?'von vorn':'von der Seite'}</p></div>`).join('')}</div>`);
 setze($('#n_wahl'),wahl+wahl2);$('#n_wahl').querySelectorAll('[data-g]').forEach(b=>b.onclick=()=>{gruppeN=+b.dataset.g;zeichnen();});
 if(!setze($('#n_inhalt'),h))return;
 $('#b_null').onclick=async()=>{const r=await post('null',{gruppe:gr.id});await holen();
  nErg[gr.id]=(r.hinweise||[]).map(t=>`<div class="hinweis">${esc(t)}</div>`).join('')+(r.ok?'<div class="ok-box">Gemerkt. Die Zahlen oben sollten jetzt nahe 0° sein.</div>':(r.fehler?`<div class="hinweis">${esc(r.fehler)}</div>`:''));zeichnen();
  if(r.ok&&gruppeN<Z.gruppen.length-1)setTimeout(()=>{gruppeN++;zeichnen();},1200);};}
// ---- 4 Grenzen
function balken(g){const me=Z.messen&&Z.messen.gelenk===g.name&&Z.messen.von!=null?Z.messen:null,an=me?[me.von,me.bis]:(g.anschlag||g.bauplan);
 const lo=Math.min(g.bauplan[0],an[0])-15,hi=Math.max(g.bauplan[1],an[1])+15,p=v=>((v-lo)/(hi-lo)*100).toFixed(2)+'%';
 let h=`<div class="balken"><div class="bau" style="left:${p(g.bauplan[0])};right:calc(100% - ${p(g.bauplan[1])})"></div>`;
 const gr=me?[me.von,me.bis]:(g.geprueft.grenzen?g.grenze:null); if(gr)h+=`<div class="gem" style="left:${p(gr[0])};right:calc(100% - ${p(gr[1])})"></div>`;
 const ist=Z.gelenk[g.name];if(ist!=null)h+=`<div class="ist" style="left:${p(Math.max(lo,Math.min(hi,ist)))}"></div>`;
 h+=`<span class="skala" style="left:${p(g.bauplan[0])}">${g.bauplan[0]}°</span><span class="skala" style="left:${p(g.bauplan[1])}">${g.bauplan[1]}°</span></div>`;return h;}
function grenzenZeichnen(){if(!gWahl||!gelenk(gWahl))gWahl=(Z.gelenke.find(x=>!x.geprueft.grenzen)||Z.gelenke[0]).name;const g=gelenk(gWahl);
 const misst=Z.messen&&Z.messen.gelenk===gWahl;
 let h=`<p class="frage">${nr(gWahl)}${esc(g.titel)} <span class="leise werte">${Z.gelenk[gWahl]!=null?Z.gelenk[gWahl].toFixed(1)+'°':''}</span></p>`+balken(g)+(Z.bereich==='antennen'?'<p>Nach innen nur so weit, bis sie die andere Antenne fast berührt. Nach außen, bis sie ganz herunterhängt. Nicht weiter herumdrehen, hier gibt es keinen Anschlag.</p>':'');
 if(misst)h+=`<p class="leise werte">Bisher geschafft: ${Z.messen.von==null?'–':Z.messen.von.toFixed(0)+'° bis '+Z.messen.bis.toFixed(0)+'°'}</p>`;
 h+=`<div class="knoepfe">${misst?'<button class="gross haupt" id="b_mfertig">Fertig</button>':'<button class="gross haupt" id="b_mstart">Messen</button>'}</div>`;
 if(g.geprueft.grenzen)h+=`<div class="ok-box">Momo darf ${g.grenze[0]}° bis ${g.grenze[1]}° (Anschläge ${g.anschlag[0]}° und ${g.anschlag[1]}°).</div>`;
 if(gErg[gWahl])h+=gErg[gWahl];
 $('#g_inhalt').innerHTML=h;
 $('#g_liste').innerHTML=Z.gelenke.map(x=>`<div class="zeile ${x.name===gWahl?'aktiv':''}" data-n="${x.name}"><span>${nr(x.name)}${esc(x.titel)}</span>${marke(x.geprueft.grenzen)}</div>`).join('');
 const s=$('#b_mstart'),f=$('#b_mfertig');
 if(s)s.onclick=async()=>{if(!gelenk(gWahl).geprueft.null)return meld('Erst die Nullstellung für dieses Gelenk.');const r=await post('messen_start',{gelenk:gWahl});if(!r.ok)meld(r.fehler);await holen();};
 if(f)f.onclick=async()=>{const r=await post('messen_fertig',{gelenk:gWahl});await holen();
  gErg[gWahl]=(r.hinweise||[]).map(t=>`<div class="hinweis">${esc(t)}</div>`).join('')+(r.ok?'':`<div class="hinweis">${esc(r.fehler||'')}</div>`);zeichnen();
  if(r.ok){const n=Z.gelenke.find(x=>!x.geprueft.grenzen);if(n)setTimeout(()=>{gWahl=n.name;zeichnen();},1500);}};}
$('#g_liste').onclick=e=>{const z=e.target.closest('.zeile');if(z&&!(Z.messen)){gWahl=z.dataset.n;zeichnen();}};
// ---- 5 Probefahrt
const PROBE={};let TEMPO='';
function tempoZeichnen(){const b=Z.bereiche.find(x=>x.id===Z.bereich)||{};$('#p_tempo').hidden=Z.bereich!=='antennen';
 $('#b_tempo').disabled=!b.tempo||beschaeftigt;$('#p_tempo_t').textContent=TEMPO||(b.tempo?'':'Erst jede Antenne einmal langsam fahren lassen.');}
$('#b_tempo').onclick=async()=>{beschaeftigt=true;TEMPO='Läuft …';zeichnen();const r=await post('gesten_tempo');
 if(!r.ok){beschaeftigt=false;TEMPO=r.fehler;return zeichnen();}
 setTimeout(async()=>{beschaeftigt=false;await holen();const m=(Z.meldungen||[]).filter(x=>/Gesten-Tempo/.test(x[1])).slice(-1)[0];TEMPO=m?m[1]:'keine Rückmeldung';zeichnen();},r.dauer_s*1000);};
function probeZeichnen(){Z.gelenke.forEach(g=>g.probe=PROBE[g.name]==='ok');tempoZeichnen();
 $('#p_liste').innerHTML=Z.gelenke.map(g=>{const bereit=g.geprueft.richtung&&g.geprueft.null&&g.geprueft.grenzen;
  return `<div class="zeile" style="cursor:default;display:flex;justify-content:space-between;flex-wrap:wrap"><span>${nr(g.name)}${esc(g.titel)} <span class="marke ${PROBE[g.name]==='ok'?'ok':PROBE[g.name]?'f':''}">${PROBE[g.name]==='ok'?'gut':PROBE[g.name]||''}</span></span><span style="display:flex;flex-wrap:wrap;gap:8px"><button data-p="${g.name}" data-seite="unten" ${bereit&&!beschaeftigt?'':'disabled'}>${esc((g.kurz||[])[1]||'unten')}</button> <button data-p="${g.name}" data-seite="oben" ${bereit&&!beschaeftigt?'':'disabled'}>${esc((g.kurz||[])[0]||'oben')}</button></span></div>`;}).join('');
 $('#p_liste').querySelectorAll('[data-p]').forEach(b=>b.onclick=async()=>{beschaeftigt=true;const n=b.dataset.p,alt=JSON.stringify((Z.meldungen||[]).slice(-1)[0]),r=await post('probefahrt',{gelenk:n,seite:b.dataset.seite});
  if(!r.ok){beschaeftigt=false;PROBE[n]=r.fehler||'ging nicht';return zeichnen();}
  setTimeout(async()=>{beschaeftigt=false;await holen();const m=(Z.meldungen||[]).slice(-1)[0],neu=m&&JSON.stringify(m)!==alt;PROBE[n]=!neu?'keine Rückmeldung':/abgebrochen/.test(m[1])?'klemmt':'ok';zeichnen();},((r.dauer_s||2)+0.5)*1000);zeichnen();});}
// ---- Eingemessen, aber noch nicht aktiv
let aSig='',aMeld='';
function aktivZeichnen(){const l=(Z.bereiche||[]).filter(b=>b.speicherbar),n=(Z.bereiche||[]).filter(b=>b.neustart&&!b.speicherbar),sig=JSON.stringify([l,n,Z.verbunden,aMeld]);
 if(sig===aSig)return;aSig=sig;const e=$('#k_aktiv');e.hidden=!l.length&&!n.length;
 e.innerHTML=l.map(b=>`<h2>${esc(b.titel)}: eingemessen, aber noch nicht aktiv</h2><p>Momo bewegt sich noch mit den alten Werten.${b.id==='beine'&&!Z.verbunden?' Für die Beine zuerst oben „Servos scharf schalten“ einschalten, Momo dabei im Ständer.':' Neu einmessen musst du nichts.'}</p>
 <div class="knoepfe"><button class="gross haupt" data-aktiv="${b.id}" ${b.id==='beine'&&!Z.verbunden?'disabled':''}>Jetzt speichern</button></div>`).join('')+
 (n.length?`<h2>Gespeichert: ${n.map(b=>esc(b.titel)).join(', ')}</h2><p>Die neuen Werte gelten nach einem Neustart: <a href="/einstellungen">Einstellungen</a>, „Momo neu starten“.</p>`:'')+(aMeld?`<p class="meld">${esc(aMeld)}</p>`:'');}
$('#k_aktiv').onclick=async e=>{const b=e.target.closest('[data-aktiv]');if(!b||b.disabled)return;b.disabled=true;b.textContent='Speichere …';let r;
 try{r=await post('speichern',{bereich:b.dataset.aktiv});}catch(x){r={fehler:'Momo ist nicht erreichbar.'};}
 aMeld=r.ok?'':'Nicht gespeichert: '+r.fehler+(r.liste?': '+r.liste.join('; '):'');aSig='';await holen();};
// ---- 6 Speichern
function speichernZeichnen(){$('#s_inhalt').innerHTML=Z.fertig?`<div class="ok-box">${esc(Z.titel)}: alle ${Z.gelenke.length} Gelenke sind eingemessen. ${gespeichert()?'Die Werte sind gespeichert.':'Noch nicht aktiv, jetzt speichern.'}</div>`:
 '<p>Dein Stand bleibt gemerkt, auch wenn du später weitermachst. Noch offen:</p><ul>'+Z.fehler.slice(0,10).map(f=>`<li>${esc(f)}</li>`).join('')+'</ul>';$('#b_speichern').disabled=!Z.fertig||!Z.verbunden;}
$('#b_speichern').onclick=async()=>{$('#m_speichern').textContent='Speichere …';const r=await post('speichern');
 $('#m_speichern').textContent=r.ok?(r.abgeschlossen?'Gespeichert. Die Einrichtung ist abgeschlossen und beendet. Einschalten jetzt auf der Seite Bewegung.':`Gespeichert. ${r.danach||Z.danach}`):(r.fehler+': '+(r.liste||[]).join('; '));await holen();};
function meld(t){if(t){const d=document.createElement('div');d.className='hinweis';d.textContent=t;document.querySelector('[data-s="'+schritt+'"]').append(d);setTimeout(()=>d.remove(),6000);}}
function zeichnen(){if(!Z)return;const n_=Z.alle.filter(g=>g.da===true).length;$('#chip').textContent=Z.verbunden?`scharf, ${n_} von ${Z.alle.length} Servos antworten`:'aus';
 if(!schaltet)$('#scharf').checked=Z.verbunden;$('#k_scharf').classList.toggle('an',Z.verbunden);
 $('#t_scharf').textContent=Z.verbunden?'Scharf. Bewegt wird nur auf Knopfdruck. Zum Abschalten den Schalter wieder ausstellen.':'Schaltet Beine, Arme, Hals, Kopf und Antennen zum Einrichten frei.';
 $('#chip').classList.toggle('an',Z.verbunden);if(!Z.verbunden&&schritt>0)schritt=0;
 aktivZeichnen();schritteZeichnen();bereicheZeichnen();if(schritt===1)richtungZeichnen();if(schritt===2)nullZeichnen();if(schritt===3)grenzenZeichnen();if(schritt===4)probeZeichnen();if(schritt===5)speichernZeichnen();figurZeichnen();
 $('#meldungen').innerHTML=(Z.meldungen||[]).slice().reverse().map(m=>`<div class="meld">${esc(m[0])} · ${esc(m[1])}</div>`).join('')||'–';}
async function holen(){try{const r=await fetch('/gelenke.json',{cache:'no-store'});if(r.status===401){location.reload();return;}Z=await r.json();Z.gelenke.forEach(g=>g.probe=PROBE[g.name]==='ok');}catch(e){return;}
 if(!gedrueckt)zeichnen();}
// Neu zeichnen zwischen Drücken und Loslassen verschluckt den Klick
let gedrueckt=false;addEventListener('pointerdown',()=>gedrueckt=true,true);['pointerup','pointercancel'].forEach(t=>addEventListener(t,()=>setTimeout(()=>gedrueckt=false,60),true));
holen();setInterval(()=>{if(Z&&Z.verbunden&&schritt>=1&&schritt<=3)holen();},300);setInterval(()=>{if(!Z||!Z.verbunden||schritt>=4)holen();},2000);
</script></body></html>""".replace("/*ORTE*/", json.dumps(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "web/mitte.json"))), separators=(",", ":"))).encode()
