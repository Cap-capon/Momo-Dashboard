#!/usr/bin/env python3
"""lage_seite.py – Dashboard-Seite „Lagesensor“: Momos BNO055 live sehen, kalibrieren, Einbaulage prüfen, Fußschalter prüfen.

Ablauf und Sicherheit in lage_werkstatt.py. Anschauen ändert nichts. Einrichten macht alle Servos stromlos und bewegt nichts:
gedreht und gekippt wird Momo von Hand.

Eingebunden in momo_blick.py: Seite /lage, Daten /lage.json, Aktionen POST /lage/<aktion> (JSON), nur nach Anmeldung.
"""

SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Lagesensor</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#f2f1ec;--karte:#fff;--mulde:#f1f3f6;--rand:#e4e2db;--text:#1d1d1f;--leise:#6e6e73;--akzent:#138f8b;--momo:#12a8a1;--gut:#2b8a4a;--warn:#b1621a;--krit:#c4472d;--linie:#c9c7bf}
@media (prefers-color-scheme:dark){:root:not([data-design=hell]){--bg:#141516;--karte:#1d1f21;--mulde:#25282b;--rand:#2e3134;--text:#ecebe6;--leise:#a3a29c;--linie:#45484c}}
:root[data-design=dunkel]{--bg:#141516;--karte:#1d1f21;--mulde:#25282b;--rand:#2e3134;--text:#ecebe6;--leise:#a3a29c;--linie:#45484c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--rand)}h1{font-size:17px;margin:0;font-weight:600}
.chip{padding:3px 10px;border-radius:99px;background:var(--karte);border:1px solid var(--rand);font-size:13px;color:var(--leise)}
.chip.an{color:var(--gut);border-color:var(--gut)}.chip.warn{color:var(--warn);border-color:var(--warn)}
main{max-width:980px;margin:0 auto;padding:16px;display:grid;gap:16px}
.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;padding:14px 16px}.karte h2{font-size:16px;margin:0 0 6px}
.leise{color:var(--leise);font-size:14px}
button{background:transparent;color:var(--text);border:1px solid var(--linie);border-radius:8px;padding:10px 16px;font:inherit;cursor:pointer}
button.haupt{background:var(--akzent);border-color:var(--akzent);color:#fff;font-weight:600}
button:disabled{opacity:.45;cursor:default}button:focus-visible{outline:2px solid var(--akzent);outline-offset:2px}
.knoepfe{display:flex;gap:10px;flex-wrap:wrap;margin-top:12px}
.jetzt{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:16px;align-items:center}
#figur{width:100%;aspect-ratio:1/1;background:radial-gradient(circle at 50% 38%,var(--karte),var(--mulde) 72%);border-radius:10px;overflow:hidden;position:relative}
#figur .ohne{position:absolute;inset:0;display:grid;place-items:center;color:var(--leise);font-size:14px;text-align:center;padding:20px}
.gross{font-size:34px;font-weight:600;font-variant-numeric:tabular-nums;line-height:1.1}
.zahl{font-variant-numeric:tabular-nums}
.paar{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:8px 0}
.wert{background:var(--mulde);border-radius:8px;padding:10px 12px}.wert .leise{font-size:13px}
.stufen{display:grid;gap:8px;margin-top:10px}
.stufe{display:grid;grid-template-columns:130px 1fr 28px;gap:10px;align-items:center;font-size:14px}
.stufe .bahn{height:10px;background:var(--mulde);border-radius:99px;overflow:hidden}.stufe .bahn i{display:block;height:100%;background:var(--warn);border-radius:99px;transition:width .3s}
.stufe.fertig .bahn i{background:var(--gut)}
.anleitung{margin:8px 0 0;padding-left:20px}.anleitung li{margin:4px 0}.anleitung li.fertig{color:var(--leise)}.anleitung li.fertig::marker{content:"✓  ";color:var(--gut)}
.lagen{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px;margin-top:10px}
.lage{border:1px solid var(--rand);border-radius:10px;padding:12px;display:grid;gap:8px;align-content:start}
.lage svg{width:100%;height:84px}.lage img{display:block;width:100%;height:auto;aspect-ratio:10/7;object-fit:contain;background:var(--mulde);border-radius:8px}.lage button{justify-self:start;width:auto;min-height:0;padding:6px 14px;font-size:14px}.lage .marke{font-size:13px;color:var(--leise)}.lage .marke.ok{color:var(--gut)}.lage .marke.f{color:var(--krit)}
.fuesse{display:flex;gap:12px;margin-top:10px}.fuss{flex:1;border:1px solid var(--rand);border-radius:10px;padding:14px;text-align:center;transition:background .15s}
.fuss.an{background:color-mix(in srgb,var(--gut) 18%,transparent);border-color:var(--gut)}.fuss b{display:block;font-size:17px}
.hinweis{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--warn) 12%,transparent);margin-top:10px;font-size:14px}
.ok-box{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--gut) 12%,transparent);margin-top:10px;font-size:14px}
.fehler-box{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--krit) 12%,transparent);margin-top:10px;font-size:14px}
details summary{cursor:pointer;font-weight:600}table{border-collapse:collapse;font-size:13px;margin-top:8px}td{padding:3px 12px 3px 0;font-variant-numeric:tabular-nums}
.meld{font-size:13px;color:var(--leise);margin:2px 0}
[hidden]{display:none!important}
@media (max-width:720px){.jetzt{grid-template-columns:1fr}.lagen{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (min-width:721px) and (max-width:1100px){.lagen{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media (prefers-reduced-motion:reduce){.stufe .bahn i,.fuss{transition:none}}
</style></head><body>
<header><h1>Lagesensor</h1><span class="chip" id="chip">nicht verbunden</span><span style="flex:1"></span>
<button id="b_einrichten" class="haupt">Neu einrichten</button><button id="b_ende" hidden>Fertig</button></header>
<main>
<p class="hinweis" id="h_einrichten" hidden><b>Alle Servos sind stromlos.</b> Momo kann umfallen: festhalten oder hinlegen. Bewegt wird hier nichts, du drehst und kippst ihn selbst.</p>

<section class="karte">
 <h2>Wie Momo gerade liegt</h2>
 <div class="jetzt">
  <div id="figur"><div class="ohne" id="figur_ohne">Momo wird geladen …</div></div>
  <div>
   <div class="paar">
    <div class="wert"><div class="leise">nach vorn</div><div class="gross" id="w_vorn">–</div></div>
    <div class="wert"><div class="leise">zur Seite</div><div class="gross" id="w_seite">–</div></div>
   </div>
   <p class="leise" id="w_satz">Steht Momo gerade, sind beide Werte nahe 0°.</p>
 <p id="zum_null" hidden>Steht Momo in Wirklichkeit gerade? <a href="#null">Dann hier auf 0 stellen</a></p>
 <p id="zum_einbau" hidden>Sitzt Momo in Wirklichkeit gerade? Dann fehlt die Einbaulage. <a href="#einbau">Hier in fünf Lagen messen</a></p>
   <div class="stufen" id="stufen"></div>
   <p class="meld" id="m_datei"></p>
  </div>
 </div>
</section>

<section class="karte">
 <h2 id="null">Auf 0 stellen</h2>
 <p class="leise">Der Sensor sitzt nie ganz genau gerade im Rumpf. Das gleichst du hier aus.</p>
 <ol class="anleitung">
  <li>Momo in den Ständer stellen.</li>
  <li>Eine Wasserwaage oder das Handy flach oben auf den Rumpf legen und Momo ausrichten, bis beide Richtungen 0° zeigen.</li>
  <li>Loslassen und „Auf 0 stellen“ drücken. Die Messung dauert 2 Sekunden.</li>
 </ol>
 <div class="ok-box" id="null_stand" hidden></div>
 <div class="knoepfe"><button class="haupt" id="b_null">Auf 0 stellen</button><button id="b_null_aus" hidden>Abgleich zurücknehmen</button></div>
 <p class="meld" id="m_null"></p>
</section>

<section class="karte">
 <h2>Kalibrieren</h2>
 <div class="ok-box" id="kal_box">Momo gleicht den Sensor selbst ab und speichert das Ergebnis. Du musst nichts tun.</div>
 <details><summary>Von Hand kalibrieren (nur nach einem Umbau am Rumpf)</summary>
 <ol class="anleitung" id="anleitung">
  <li data-k="1"><b>Kreisel:</b> Momo 3 Sekunden ganz still hinlegen.</li>
  <li data-k="2"><b>Beschleunigung:</b> langsam in sechs Lagen bringen und je 3 Sekunden still halten: aufrecht, kopfüber, auf dem Bauch, auf dem Rücken, auf der linken und auf der rechten Seite. Eine weiche Unterlage hilft.</li>
  <li data-k="3"><b>Kompass (freiwillig):</b> Momo in der Luft langsam eine liegende Acht fahren lassen, weg von Lautsprechern und Metall. Er braucht ihn weder zum Laufen noch, um einen Sturz zu erkennen. Der Kompass darf auf 0 stehen.</li>
 </ol>
 <div class="knoepfe"><button class="haupt" id="b_kal_speichern" disabled>Kalibrierung speichern</button><button id="b_kal_zurueck" disabled>Gespeicherte zurückspielen</button></div>
 <p class="meld" id="m_kal"></p></details>
</section>

<section class="karte">
 <h2 id="einbau">Einbaulage prüfen</h2>
 <p class="leise" id="einbau_text">Prüft, ob Momo vorn, hinten, links und rechts richtig versteht. Leg ihn für jede Lage auf eine weiche Unterlage, lass los und drück „Messen“ (dauert 2 Sekunden). Ganz gerade muss er nicht liegen.</p>
 <div class="lagen" id="lagen"></div>
 <div id="vorschlag"></div>
 <p class="meld" id="m_achsen"></p>
</section>

<section class="karte">
 <h2>Fußschalter</h2>
 <p class="leise">Drück den Schalter unter dem linken Fuß, dann den unter dem rechten. Es muss jeweils das richtige Feld grün werden.</p>
 <div class="fuesse"><div class="fuss" id="f_l"><b>Links</b><span class="leise">von Momo aus</span></div><div class="fuss" id="f_r"><b>Rechts</b><span class="leise">von Momo aus</span></div></div>
</section>

<section class="karte"><details><summary>Für Fortgeschrittene</summary>
 <table id="roh"></table>
 <p class="leise">Achsen: x vorn, y links, z oben. Aufrecht muss die Beschleunigung etwa (0, 0, +9,8) m/s² zeigen. Kalibrierdatei auf dem Pi: imu_calib_data.pkl (Format von Open Duck calibrate_imu.py), Einbaulage in momo_einstellungen.json, Kopie auf dem Jetson in /opt/momo/momo_lage_kalibrierung.json.</p>
 <div id="meldungen" class="leise">–</div>
</details></section>
</main>
<script>
const $=s=>document.querySelector(s), esc=t=>String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let versuch=0, neuMessen=false;
let Z=null, ziel={vorn:0,links:0};
const FOTO={};
async function post(a,d){const r=await fetch('/lage/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d||{})});return r.json();}
const LAGEN=[['aufrecht','Aufrecht','Auf den Ständer stellen oder gerade hinsetzen.',0,0],['vorn','Bauch','Auf den Bauch legen. Brust weich unterlegen, damit nichts auf Display und Antennen drückt.',90,0],['hinten','Rücken','Auf den Rücken legen, Gesicht nach oben.',-90,0],['links','Linke Seite','Auf seine linke Seite legen (von Momo aus).',0,90],['rechts','Rechte Seite','Auf seine rechte Seite legen (von Momo aus).',0,-90]];
function bild(id,v,l){if(FOTO[id])return `<img src="${FOTO[id]}" width="180" height="126" alt="">`; /* Momo von der Seite bzw. von vorn, gekippt */
 const s=v?`<g transform="rotate(${v} 60 70)"><rect x="48" y="22" width="24" height="44" rx="8" fill="var(--momo)"/><rect x="50" y="6" width="22" height="18" rx="6" fill="var(--text)"/><path d="M72 14 l9 0" stroke="var(--text)" stroke-width="3"/></g><text x="90" y="80" font-size="11" fill="var(--leise)"></text>`
  :l?`<g transform="rotate(${-l} 60 70)"><rect x="44" y="22" width="32" height="44" rx="8" fill="var(--momo)"/><rect x="47" y="6" width="26" height="18" rx="6" fill="var(--text)"/></g><text x="4" y="80" font-size="11" fill="var(--leise)"></text><text x="74" y="80" font-size="10" fill="var(--leise)">von hinten</text>`
  :`<rect x="44" y="22" width="32" height="44" rx="8" fill="var(--momo)"/><rect x="47" y="6" width="26" height="18" rx="6" fill="var(--text)"/>`;
 return `<svg viewBox="0 0 120 84" aria-hidden="true"><line x1="10" y1="72" x2="110" y2="72" stroke="var(--linie)"/>${s}</svg>`;}
/* nur bei Änderung neu aufbauen: sonst verschwindet der Knopf zwischen Drücken und Loslassen, und der Klick geht verloren */
function setzen(s,h){const e=$(s);if(e._h!==h){e._h=h;e.innerHTML=h;}}
function lagenZeichnen(){
 const fest=!!(Z&&Z.einbau_fest)&&!neuMessen&&!Z.sammeln&&!(Z.vorschlag&&!Z.vorschlag.stimmt)&&!(Object.keys(Z.messung||{}).length%5);
 $('#lagen').hidden=$('#einbau_text').hidden=fest||!Z||Z.achsen==null;
 setzen('#lagen',LAGEN.map(([id,t,h,v,l])=>{const m=Z&&Z.messung[id], lauf=Z&&Z.sammeln===id;
  const mk=lauf?'<span class="marke">misst … nicht anfassen</span>':m?(m.ruhig?'<span class="marke ok">gemessen</span>':'<span class="marke f">zu unruhig, noch einmal</span>'):'<span class="marke">offen</span>';
  return `<div class="lage">${bild(id,v,l)}<b>${t}</b><span class="leise">${h}</span>${mk}<button data-m="${id}" ${lauf?'disabled':''}>${m?'Noch einmal messen':'Messen'}</button></div>`;}).join(''));
 const v=Z&&Z.vorschlag; let h='';
 if(fest){setzen('#vorschlag',`<div class="ok-box"><b>Die Einbaulage ist gespeichert.</b> Sie gilt auch nach Neustarts und Updates.${Z.einbau_stand?' Gemessen am '+esc(Z.einbau_stand)+'.':''}<div class="knoepfe"><button id="b_neu">Neu einmessen (nur nach einem Umbau)</button></div></div>`);return;}
 if(v&&v.ok&&v.stimmt)h=`<div class="ok-box"><b>Die Einbaulage stimmt.</b> Momo versteht vorn, hinten, links und rechts richtig.${Z.einbau_stand?' Gemessen am '+esc(Z.einbau_stand)+'.':''}<div class="knoepfe"><button id="b_neu">Alles neu messen</button></div></div>`;
 else if(v&&v.ok)h=`<div class="hinweis"><b>Die Einbaulage stimmt nicht.</b> So wäre sie richtig: <span class="zahl">${esc(v.achsen.join(', '))}</span> (bisher <span class="zahl">${esc((Z.achsen||[]).join(', '))}</span>).<div class="knoepfe"><button class="haupt" id="b_achsen">Richtige Einbaulage übernehmen</button><button id="b_neu">Alles neu messen</button></div></div>`;
 else if(v)h=`<div class="fehler-box">${esc(v.grund)}<div class="knoepfe"><button id="b_neu">Alles neu messen</button></div></div>`;
 else{const offen=LAGEN.filter(([id])=>!(Z&&Z.messung[id]&&Z.messung[id].ruhig)).map(l=>l[1]);if(offen.length&&offen.length<5)h=`<div class="hinweis"><b>Noch offen: ${offen.join(', ')}.</b> Erst wenn alle fünf gemessen sind, richtet sich die Figur auf.</div>`;}
 setzen('#vorschlag',h);}
$('#lagen').onclick=async e=>{const b=e.target.closest('button[data-m]');if(!b||b.disabled)return;if(!(Z&&Z.art==='einrichten')&&!await einrichten())return;b.disabled=true;const r=await post('messen',{schritt:b.dataset.m});$('#m_achsen').textContent=r.ok?'':r.fehler;b.disabled=false;holen();};
$('#vorschlag').onclick=async e=>{if(e.target.id==='b_neu'){neuMessen=true;await post('neu_messen');holen();}
 if(e.target.id==='b_achsen'){e.target.disabled=true;const r=await post('achsen_uebernehmen');e.target.disabled=false;$('#m_achsen').textContent=r.ok?(r.hinweis||'Übernommen.'):r.fehler;holen();}};
async function einrichten(){if(!confirm('Alle Servos werden stromlos. Momo kann umfallen. Hältst du ihn fest oder liegt er?'))return false;
 const r=await post('einrichten');await holen();if(r.ok===false)$('#m_achsen').textContent=r.fehler||'Einrichten hat nicht geklappt.';return r.ok!==false;}
$('#b_einrichten').onclick=einrichten;
$('#b_ende').onclick=async()=>{await post('anschauen');neuMessen=false;holen();};
$('#b_kal_speichern').onclick=async()=>{$('#m_kal').textContent='Speichere …';const r=await post('kalib_speichern');$('#m_kal').textContent=r.ok?'Gespeichert auf dem Pi, Kopie auf dem Jetson.':r.fehler;holen();};
$('#b_kal_zurueck').onclick=async()=>{if(!confirm('Gespeicherte Kalibrierung vom Jetson in den Sensor schreiben?'))return;const r=await post('kalib_zurueck');$('#m_kal').textContent=r.ok?'Zurückgespielt.':r.fehler;holen();};
async function nullen(d){const vorher=Z&&Z.art==='einrichten';if(!vorher&&!await einrichten())return;
 $('#b_null').disabled=$('#b_null_aus').disabled=true;$('#m_null').textContent=d.aus?'Nehme zurück …':'Messe … nicht anfassen';
 let r;try{r=await post('null',d);}catch(e){r={ok:false,fehler:'Keine Verbindung zum Dashboard.'};}
 if(!vorher)await post('anschauen').catch(()=>{});
 $('#b_null').disabled=$('#b_null_aus').disabled=false;$('#m_null').textContent=r.ok?(d.aus?'Zurückgenommen.':'Fertig. Das gilt auch nach einem Neustart.'):r.fehler;holen();}
$('#b_null').onclick=()=>nullen({});$('#b_null_aus').onclick=()=>nullen({aus:true});
const grad=(x,plus,minus)=>{if(x==null)return '–';const t=Math.abs(x).toFixed(1).replace('.',',');return t==='0,0'?'0,0°':`${t}° ${x>0?plus:minus}`;};
function zeichnen(){if(!Z)return;const ein=Z.art==='einrichten', da=!!Z.art;
 $('#chip').textContent=!Z.verbunden?'verbinde …':ein?'Einrichten · Servos stromlos':'live';$('#chip').className='chip'+(ein?' warn':da?' an':'');
 $('#h_einrichten').hidden=!ein;$('#b_ende').hidden=!ein;$('#b_einrichten').hidden=ein;
 const n=Z.neigung;if(n){ziel={vorn:n.vorn,links:n.links};if(M3)M3.lage(n.vorn,n.links);}
 $('#w_vorn').textContent=n?grad(n.vorn,'vor','zurück'):'–';$('#w_seite').textContent=n?grad(n.links,'links','rechts'):'–';
 $('#w_satz').textContent=Z.fehler?Z.fehler.replace(/^RuntimeError: /,''):!da?'Verbinde mit dem Sensor …':!n?'Warte auf den Sensor …':(Math.abs(n.vorn)<3&&Math.abs(n.links)<3?'Momo steht gerade.':'Steht Momo gerade, sind beide Werte nahe 0°.');
 $('#zum_null').hidden=!(n&&Math.max(Math.abs(n.vorn),Math.abs(n.links))>=1.5&&Math.max(Math.abs(n.vorn),Math.abs(n.links))<=10);
 $('#null_stand').hidden=$('#b_null_aus').hidden=!Z.null;
 if(Z.null)$('#null_stand').textContent=`Ausgeglichen: ${grad(Z.null.vorn,'vor','zurück')} und ${grad(Z.null.links,'links','rechts')}.`;
 $('#zum_einbau').hidden=!(n&&(Math.abs(n.vorn)>45||Math.abs(n.links)>45)&&!Z.einbau_fest&&!(Z.vorschlag&&Z.vorschlag.stimmt));
 if(!n){ziel={vorn:0,links:0};if(M3)M3.lage(0,0);}      /* ohne Messwert keine alte Schräglage stehen lassen */
 const k=Z.kalib;      /* „System“ ist nur die Gesamtnote des Chips samt Kompass: Momo nutzt sie nicht */
 $('#stufen').innerHTML=k?k.filter(s=>s.name!=='System').map(s=>`<div class="stufe${s.fertig?' fertig':''}"><span>${esc(s.name)}${s.name==='Kompass'?' (nicht nötig)':''}</span><span class="bahn"><i style="width:${s.wert/3*100}%"></i></span><span class="zahl">${s.wert}/3</span></div>`).join(''):'';
 document.querySelectorAll('#anleitung li').forEach(li=>li.classList.toggle('fertig',!!(k&&k[+li.dataset.k]&&k[+li.dataset.k].fertig)));
 const alle=!!(k&&k.slice(1,3).every(s=>s.fertig));      /* Kreisel und Beschleunigung; den Kompass braucht Momo nicht */
 $('#b_kal_speichern').disabled=!(ein&&alle);$('#b_kal_zurueck').disabled=!(ein&&Z.kopie);
 $('#m_datei').textContent=Z.datei==null?'':Z.datei?`Kalibrierung gespeichert am ${Z.datei_stand}. Sie gilt, auch wenn die Balken nach dem Einschalten auf 0 stehen.`:'Noch keine Kalibrierung gespeichert. Das macht Momo selbst, sobald der Sensor fertig ist.';
 const f=Z.fuesse||[];$('#f_l').classList.toggle('an',f[0]===1);$('#f_r').classList.toggle('an',f[1]===1);
 const r=(v,e)=>v?v.map(x=>x==null?'–':x.toFixed(2)).join(' · ')+' '+e:'–';
 $('#roh').innerHTML=`<tr><td>Beschleunigung (x, y, z)</td><td>${r(Z.acc,'m/s²')}</td></tr><tr><td>Drehrate</td><td>${r(Z.gyro,'rad/s')}</td></tr><tr><td>Euler des Chips (Kurs, Rollen, Nicken)</td><td>${r(Z.euler,'°')}</td></tr><tr><td>Einbaulage (axis_remap)</td><td>${esc((Z.achsen||[]).join(', ')||'–')}</td></tr><tr><td>Kopie auf dem Jetson</td><td>${Z.kopie?esc(Z.kopie.stand):'keine'}</td></tr><tr><td>Alter der Messung</td><td>${Z.alter_s==null?'–':Z.alter_s+' s'}</td></tr>`;
 $('#meldungen').innerHTML=(Z.meldungen||[]).length?Z.meldungen.map(m=>`<div class="meld">${esc(m[0])} ${esc(m[1])}</div>`).join(''):'–';
 lagenZeichnen();}
async function holen(){try{Z=await (await fetch('/lage.json',{cache:'no-store'})).json();}catch(e){}
 if(Z&&!Z.art&&Date.now()-versuch>3000){versuch=Date.now();post('anschauen').catch(()=>{});}      /* Werte immer zeigen, ohne Knopf */
 zeichnen();}
/* der echte Momo in 3D (web/momo3d.js), kippt mit der gemessenen Neigung; aus ihm kommen auch die Bilder der fünf Lagen */
let M3=null;
function figur(){const h=$('#figur');if(h.dataset.an)return;h.dataset.an='1';
 const aus=()=>{$('#figur_ohne').textContent='3D-Ansicht geht in diesem Browser nicht. Die Werte daneben stimmen trotzdem.';};
 M3=momo3d(h,{fehler:aus,bereit(){$('#figur_ohne').hidden=true;for(const [id,,,v,l] of LAGEN)FOTO[id]=M3.foto(v,l,360,252,v?'seite':'vorn');lagenZeichnen();M3.lage(ziel.vorn,ziel.links);}});}
function laden(u,f){const s=document.createElement('script');s.src=u;s.onload=f;s.onerror=()=>{$('#figur_ohne').textContent='3D-Ansicht nicht geladen.';};document.head.appendChild(s);}
function mitThree(f){const g=()=>window.momo3d?f():laden('/web/momo3d.js',f);if(window.THREE)return g();
 const s=document.querySelector('script[src*="three.min.js"]');if(s)s.addEventListener('load',g);else laden('/web/three.min.js',g);}
document.readyState==='complete'?mitThree(figur):addEventListener('load',()=>mitThree(figur));      /* nach kopf.js, sonst käme three.js doppelt */
holen();setInterval(()=>{if(!document.hidden)holen();},250);
</script></body></html>""".encode()
