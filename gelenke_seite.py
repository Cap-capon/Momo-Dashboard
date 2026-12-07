#!/usr/bin/env python3
"""gelenke_seite.py – Dashboard-Seite „Gelenke einrichten“: Momos Servos anlernen (Richtung, Nullstellung, Grenzen).

Angelernt wird im Dashboard, das Studio zeigt mit .
Ablauf und Sicherheit stehen in gelenke_werkstatt.py. Grundsätze der Seite: eine Frage auf einmal, große Knöpfe, Alltagsworte,
nichts bewegt sich ohne Knopfdruck, und bewegt wird immer nur ein Gelenk, langsam und mit wenig Kraft. Grenzen misst der Mensch:
Gelenk stromlos von Hand bis zum Anschlag, die Seite schreibt mit.

Eingebunden in momo_blick.py: Seite /gelenke, Daten /gelenke.json, Aktionen POST /gelenke/<aktion> (JSON). Nur über Tailscale,
nur nach Anmeldung (wie alle Seiten des Dashboards).
"""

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
main{max-width:860px;margin:0 auto;padding:16px;display:grid;gap:16px}
.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;padding:14px 16px}.karte h2{font-size:16px;margin:0 0 6px}
.leise{color:var(--leise);font-size:14px}
.schritte{display:flex;gap:6px;flex-wrap:wrap}.schritte button{border-radius:99px;padding:6px 12px;font-size:13px}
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
<header><h1>Gelenke einrichten</h1><span class="chip" id="chip">nicht verbunden</span><span style="flex:1"></span>
<button id="b_ende" hidden>Fertig für heute</button></header>
<main>
<nav class="schritte" id="schritte" aria-label="Schritte"></nav>

<section class="karte" data-s="0">
 <h2>1 · Vorbereiten</h2>
 <p class="leise">Hier lernt Momo, wo seine Gelenke gerade sind und wie weit sie gehen dürfen. Das machst du einmal nach dem Bauen und nach jedem Umbau. Bewegen wird sich immer nur ein Gelenk, langsam und mit wenig Kraft, und nur wenn du auf einen Knopf drückst.</p>
 <label class="check"><input type="checkbox" class="vor"> Momo liegt auf dem Rücken oder hängt im Ständer. Die Füße berühren nichts.</label>
 <label class="check"><input type="checkbox" class="vor"> Er hängt am Netzteil, nicht am Akku.</label>
 <label class="check"><input type="checkbox" class="vor"> Eine Hand ist am Not-Aus (XT60-Brücke). Wenn etwas klemmt oder komisch klingt: sofort ziehen.</label>
 <label class="check"><input type="checkbox" class="vor"> Ein Erwachsener ist dabei.</label>
 <div class="knoepfe"><button class="gross haupt" id="b_start" disabled>Los geht's</button></div>
 <p class="meld" id="m_start"></p>
</section>

<section class="karte" data-s="1" hidden>
 <h2>2 · Welches Gelenk ist welches?</h2>
 <p class="leise">Ich bewege ein Gelenk ein kleines Stück hin und zurück. Schau genau hin und sag mir, was passiert ist.</p>
 <div id="r_frage"></div>
 <div class="liste" id="r_liste"></div>
</section>

<section class="karte" data-s="2" hidden>
 <h2>3 · Nullstellung</h2>
 <p class="leise">Jetzt sind alle Servos stromlos. Bring die Gelenke von Hand in die gezeigte Haltung und drück auf „So steht es“.</p>
 <div id="n_inhalt"></div>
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
</section>

<section class="karte" data-s="5" hidden>
 <h2>6 · Speichern</h2>
 <div id="s_inhalt"></div>
 <div class="knoepfe"><button class="gross haupt" id="b_speichern">Speichern</button></div>
 <p class="meld" id="m_speichern"></p>
</section>

<section class="karte"><h2 style="font-size:14px">Was gerade passiert</h2><div id="meldungen" class="leise">–</div></section>
</main>
<script>
const NAMEN_S=['Vorbereiten','Gelenke zuordnen','Nullstellung','Grenzen','Probefahrt','Speichern'];
let Z=null, nErg={}, gErg={}, schritt=0, rWahl=null, rGewackelt=false, gWahl=null, gruppeN=0, beschaeftigt=false;
const $=s=>document.querySelector(s), esc=t=>String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function post(a,d){const r=await fetch('/gelenke/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d||{})});return r.json();}
function erledigt(s){if(!Z)return false;const g=Z.gelenke;
 if(s===0)return Z.verbunden; if(s===1)return g.every(x=>x.geprueft&&x.geprueft.richtung); if(s===2)return g.every(x=>x.geprueft&&x.geprueft.null);
 if(s===3)return g.every(x=>x.geprueft&&x.geprueft.grenzen); if(s===4)return g.every(x=>x.probe); return Z.fertig;}
function schritteZeichnen(){$('#schritte').innerHTML=NAMEN_S.map((n,i)=>`<button data-i="${i}" ${i===schritt?'aria-current="step"':''} class="${erledigt(i)?'erledigt':''}" ${(!Z||!Z.verbunden)&&i>0?'disabled':''}>${i+1} ${n}</button>`).join('');
 document.querySelectorAll('[data-s]').forEach(e=>e.hidden=+e.dataset.s!==schritt);}
$('#schritte').onclick=e=>{const b=e.target.closest('button');if(!b||b.disabled)return;schritt=+b.dataset.i;zeichnen();};
document.querySelectorAll('.vor').forEach(c=>c.onchange=()=>{$('#b_start').disabled=![...document.querySelectorAll('.vor')].every(x=>x.checked);});
$('#b_start').onclick=async()=>{$('#m_start').textContent='Verbinde …';const r=await post('starten');$('#m_start').textContent=r.ok?'':r.fehler;if(r.ok){schritt=1;}await holen();};
$('#b_ende').onclick=async()=>{await post('beenden');schritt=0;await holen();};
function gelenk(n){return Z.gelenke.find(x=>x.name===n);}
function marke(ok,f){return ok?'<span class="marke ok">erledigt</span>':(f?'<span class="marke f">prüfen</span>':'<span class="marke">offen</span>');}
// ---- 2 Zuordnen
function richtungZeichnen(){const offen=Z.gelenke.filter(x=>!(x.geprueft&&x.geprueft.richtung));if(!rWahl||!gelenk(rWahl))rWahl=(offen[0]||Z.gelenke[0]).name;
 const g=gelenk(rWahl);let h=`<p class="frage">${esc(g.titel)}</p>`;
 if(!rGewackelt)h+=`<div class="knoepfe"><button class="gross haupt" id="b_wackeln" ${beschaeftigt?'disabled':''}>Bewegen</button></div>`;
 else if(g.plus)h+=`<p>Was ist passiert?</p><div class="knoepfe"><button class="gross" data-a="plus">${esc(g.plus[0])}</button><button class="gross" data-a="minus">${esc(g.plus[1])}</button><button class="gross" data-a="nichts">Ein anderes Gelenk / nichts</button><button data-a="nochmal">Noch einmal</button></div>`;
 else h+=`<p>Hat sich ${esc(g.titel)} bewegt?</p><div class="knoepfe"><button class="gross" data-a="plus">Ja, genau das</button><button class="gross" data-a="nichts">Nein, ein anderes / nichts</button><button data-a="nochmal">Noch einmal</button></div>`;
 if(g.hinweis)h+=`<div class="hinweis">${esc(g.hinweis)}</div>`;
 $('#r_frage').innerHTML=h;
 $('#r_liste').innerHTML=Z.gelenke.map(x=>`<div class="zeile ${x.name===rWahl?'aktiv':''}" data-n="${x.name}"><span>${esc(x.titel)}</span>${marke(x.geprueft&&x.geprueft.richtung,x.hinweis)}</div>`).join('');
 const bw=$('#b_wackeln');if(bw)bw.onclick=async()=>{beschaeftigt=true;richtungZeichnen();const r=await post('wackeln',{gelenk:rWahl});
  setTimeout(()=>{beschaeftigt=false;rGewackelt=r.ok;if(!r.ok)meld(r.fehler);zeichnen();},((r.dauer_s||1.5)+0.3)*1000);};
 $('#r_frage').querySelectorAll('[data-a]').forEach(b=>b.onclick=async()=>{const a=b.dataset.a;if(a==='nochmal'){rGewackelt=false;return zeichnen();}
  const r=await post('richtung',{gelenk:rWahl,bewegt:a!=='nichts',plus:a==='plus'});rGewackelt=false;if(r.ok){const n=Z.gelenke.find(x=>!(x.geprueft&&x.geprueft.richtung)&&x.name!==rWahl);if(n)rWahl=n.name;}await holen();});}
$('#r_liste').onclick=e=>{const z=e.target.closest('.zeile');if(z){rWahl=z.dataset.n;rGewackelt=false;zeichnen();}};
// ---- 3 Nullstellung
function nullZeichnen(){const gr=Z.gruppen[gruppeN];const fertig=gr.gelenke.every(n=>gelenk(n).geprueft.null);
 let h=`<div class="knoepfe">${Z.gruppen.map((g,i)=>`<button ${i===gruppeN?'class="haupt"':''} data-g="${i}">${esc(g.titel)}${g.gelenke.every(n=>gelenk(n).geprueft.null)?' ✓':''}</button>`).join('')}</div>`;
 h+=`<p class="frage">${esc(gr.haltung)}</p><div class="liste werte">${gr.gelenke.map(n=>{const g=gelenk(n),w=Z.roh[n];return `<div class="zeile"><span>${esc(g.titel)}</span><span class="marke">${w==null?'–':(Z.gelenk[n]??0).toFixed(1)+'°'}</span></div>`;}).join('')}</div>`;
 const ne=nErg[gr.id];h+=`<div class="knoepfe"><button class="gross haupt" id="b_null">So steht es</button></div><div>${ne?ne:(fertig?'<div class="ok-box">Gemerkt. Die Zahlen oben sollten jetzt nahe 0° sein.</div>':'')}</div>`;
 $('#n_inhalt').innerHTML=h;
 $('#n_inhalt').querySelectorAll('[data-g]').forEach(b=>b.onclick=()=>{gruppeN=+b.dataset.g;zeichnen();});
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
 let h=`<p class="frage">${esc(g.titel)} <span class="leise werte">${Z.gelenk[gWahl]!=null?Z.gelenk[gWahl].toFixed(1)+'°':''}</span></p>`+balken(g);
 if(misst)h+=`<p class="leise werte">Bisher geschafft: ${Z.messen.von==null?'–':Z.messen.von.toFixed(0)+'° bis '+Z.messen.bis.toFixed(0)+'°'}</p>`;
 h+=`<div class="knoepfe">${misst?'<button class="gross haupt" id="b_mfertig">Fertig</button>':'<button class="gross haupt" id="b_mstart">Messen</button>'}</div>`;
 if(g.geprueft.grenzen)h+=`<div class="ok-box">Momo darf ${g.grenze[0]}° bis ${g.grenze[1]}° (Anschläge ${g.anschlag[0]}° und ${g.anschlag[1]}°).</div>`;
 if(gErg[gWahl])h+=gErg[gWahl];
 $('#g_inhalt').innerHTML=h;
 $('#g_liste').innerHTML=Z.gelenke.map(x=>`<div class="zeile ${x.name===gWahl?'aktiv':''}" data-n="${x.name}"><span>${esc(x.titel)}</span>${marke(x.geprueft.grenzen)}</div>`).join('');
 const s=$('#b_mstart'),f=$('#b_mfertig');
 if(s)s.onclick=async()=>{if(!gelenk(gWahl).geprueft.null)return meld('Erst die Nullstellung für dieses Gelenk.');await post('messen_start',{gelenk:gWahl});await holen();};
 if(f)f.onclick=async()=>{const r=await post('messen_fertig',{gelenk:gWahl});await holen();
  gErg[gWahl]=(r.hinweise||[]).map(t=>`<div class="hinweis">${esc(t)}</div>`).join('')+(r.ok?'':`<div class="hinweis">${esc(r.fehler||'')}</div>`);zeichnen();
  if(r.ok){const n=Z.gelenke.find(x=>!x.geprueft.grenzen);if(n)setTimeout(()=>{gWahl=n.name;zeichnen();},1500);}};}
$('#g_liste').onclick=e=>{const z=e.target.closest('.zeile');if(z&&!(Z.messen)){gWahl=z.dataset.n;zeichnen();}};
// ---- 5 Probefahrt
const PROBE={};
function probeZeichnen(){Z.gelenke.forEach(g=>g.probe=PROBE[g.name]==='ok');
 $('#p_liste').innerHTML=Z.gelenke.map(g=>{const bereit=g.geprueft.richtung&&g.geprueft.null&&g.geprueft.grenzen;
  return `<div class="zeile" style="cursor:default"><span>${esc(g.titel)} <span class="marke ${PROBE[g.name]==='ok'?'ok':PROBE[g.name]?'f':''}">${PROBE[g.name]==='ok'?'gut':PROBE[g.name]||''}</span></span><span><button data-p="${g.name}" data-seite="unten" ${bereit&&!beschaeftigt?'':'disabled'}>unten</button> <button data-p="${g.name}" data-seite="oben" ${bereit&&!beschaeftigt?'':'disabled'}>oben</button></span></div>`;}).join('');
 $('#p_liste').querySelectorAll('[data-p]').forEach(b=>b.onclick=async()=>{beschaeftigt=true;const n=b.dataset.p,r=await post('probefahrt',{gelenk:n,seite:b.dataset.seite});
  if(!r.ok){beschaeftigt=false;PROBE[n]=r.fehler||'ging nicht';return zeichnen();}
  setTimeout(async()=>{beschaeftigt=false;await holen();const m=(Z.meldungen||[]).slice(-1)[0];PROBE[n]=m&&/abgebrochen/.test(m[1])?'klemmt':'ok';zeichnen();},((r.dauer_s||2)+0.5)*1000);zeichnen();});}
// ---- 6 Speichern
function speichernZeichnen(){$('#s_inhalt').innerHTML=Z.fertig?'<div class="ok-box">Alle 14 Gelenke sind eingerichtet. Beim Speichern bekommt das Rückenmark die neuen Werte. Danach darf Momo stehen.</div>':
 '<p>Noch offen:</p><ul>'+Z.fehler.slice(0,10).map(f=>`<li>${esc(f)}</li>`).join('')+'</ul>';$('#b_speichern').disabled=!Z.fertig||!Z.verbunden;}
$('#b_speichern').onclick=async()=>{$('#m_speichern').textContent='Speichere …';const r=await post('speichern');
 $('#m_speichern').textContent=r.ok?`Gespeichert (${r.stand}). Momo darf jetzt stehen – beim ersten Mal im Ständer.`:(r.fehler+': '+(r.liste||[]).join('; '));await holen();};
function meld(t){if(t){const d=document.createElement('div');d.className='hinweis';d.textContent=t;document.querySelector('[data-s="'+schritt+'"]').append(d);setTimeout(()=>d.remove(),6000);}}
function zeichnen(){if(!Z)return;$('#chip').textContent=Z.verbunden?(Z.lage_alter_s!=null&&Z.lage_alter_s<1.5?'verbunden':'verbunden, keine Winkel'):'nicht verbunden';
 $('#chip').classList.toggle('an',Z.verbunden);$('#b_ende').hidden=!Z.verbunden;if(!Z.verbunden&&schritt>0)schritt=0;
 schritteZeichnen();if(schritt===1)richtungZeichnen();if(schritt===2)nullZeichnen();if(schritt===3)grenzenZeichnen();if(schritt===4)probeZeichnen();if(schritt===5)speichernZeichnen();
 $('#meldungen').innerHTML=(Z.meldungen||[]).slice().reverse().map(m=>`<div class="meld">${esc(m[0])} · ${esc(m[1])}</div>`).join('')||'–';}
async function holen(){try{const r=await fetch('/gelenke.json',{cache:'no-store'});if(r.status===401){location.reload();return;}Z=await r.json();Z.gelenke.forEach(g=>g.probe=PROBE[g.name]==='ok');}catch(e){return;}
 if(!beschaeftigt||schritt!==1)zeichnen();}
holen();setInterval(()=>{if(Z&&Z.verbunden&&(schritt===2||schritt===3))holen();},300);setInterval(()=>{if(!Z||!Z.verbunden||schritt===1||schritt>=4)holen();},2000);
</script></body></html>""".encode()
