#!/usr/bin/env python3
"""gesten_seite.py – Dashboard-Seite „Gesten“: Momo per Knopf nicken, winken, Hallo sagen oder die Hand geben lassen.

nichts selbst: jeder Knopf geht an gesten_dirigent.Dirigent.befehl(name, "dashboard") und damit durch dieselben Prüfungen wie
Sprache, Controller und Gehirn (Not-Aus, Arme eingerichtet, Arm-Gesten nur im Stand, beim Gehen nur Kopf). Sagt der Dirigent
nein, steht der Grund unter den Knöpfen.

Eingebunden in momo_blick.py: Seite /gesten, Daten /gesten.json, Aktionen POST /gesten/ausloesen {name} und /gesten/ruhe (JSON).
Nur über Tailscale, nur nach Anmeldung (wie alle Seiten des Dashboards).
"""

SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Gesten</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#f2f1ec;--karte:#fff;--mulde:#f1f3f6;--rand:#e4e2db;--text:#1d1d1f;--leise:#6e6e73;--akzent:#138f8b;--gut:#2b8a4a;--warn:#b1621a;--krit:#c4472d;--linie:#c9c7bf}
@media (prefers-color-scheme:dark){:root:not([data-design=hell]){--bg:#141516;--karte:#1d1f21;--mulde:#25282b;--rand:#2e3134;--text:#ecebe6;--leise:#a3a29c;--linie:#45484c}}
:root[data-design=dunkel]{--bg:#141516;--karte:#1d1f21;--mulde:#25282b;--rand:#2e3134;--text:#ecebe6;--leise:#a3a29c;--linie:#45484c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}
header{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--rand)}h1{font-size:17px;margin:0 8px 0 0;font-weight:600}
.chip{padding:3px 10px;border-radius:99px;background:var(--karte);border:1px solid var(--rand);font-size:13px;color:var(--leise)}
.chip.gut{color:var(--gut);border-color:var(--gut)}.chip.warn{color:var(--warn);border-color:var(--warn)}.chip.krit{color:var(--krit);border-color:var(--krit)}
main{max-width:900px;margin:0 auto;padding:16px;display:grid;gap:16px}
.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;padding:14px 16px}.karte h2{font-size:16px;margin:0 0 4px}
.leise{color:var(--leise);font-size:14px;margin:0 0 10px}
.raster{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
button{background:transparent;color:var(--text);border:1px solid var(--linie);border-radius:10px;padding:12px 12px;font:inherit;cursor:pointer;text-align:left}
button b{display:block;font-size:15px}button small{display:block;color:var(--leise);font-size:12px;line-height:1.3;margin-top:2px}
button.laeuft{border-color:var(--akzent);box-shadow:0 0 0 2px var(--akzent)}
button.haupt{background:var(--akzent);border-color:var(--akzent);color:#fff;font-weight:600;text-align:center}
button:disabled{opacity:.45;cursor:default}button:focus-visible{outline:2px solid var(--akzent);outline-offset:2px}
.meld{min-height:1.5em;font-size:14px;margin:0}.meld.nein{color:var(--krit)}.meld.ja{color:var(--gut)}
.hinweis{padding:10px 12px;border-radius:8px;background:color-mix(in srgb,var(--warn) 12%,transparent);font-size:14px;margin:0}
[hidden]{display:none!important}
</style></head><body>
<header><h1>Gesten</h1><span id="chips"></span></header>
<main>
<section class="karte">
 <h2>Was soll Momo zeigen?</h2>
 <p class="leise">Tipp auf eine Geste. Momo macht sie mit Kopf, Antennen, Gesicht und, wenn er steht, auch mit den Armen. Dasselbe geht mit der Stimme („Momo, wink mal“, „gib mir die Hand“) oder einer Taste am Controller.</p>
 <p class="hinweis" id="hinweis" hidden></p>
 <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin:4px 0 8px"><button class="haupt" id="b_ruhe">Alles in Ruhe</button><p class="meld" id="meld" aria-live="polite"></p></div>
</section>
<section class="karte"><h2>Mit den Armen</h2><p class="leise" id="arme_text">Nur wenn Momo sicher steht. Beim Gehen erst anhalten.</p><label style="display:flex;gap:8px;align-items:center;margin:0 0 8px"><input type="checkbox" id="staender"> Momo hängt im Ständer (Arme auch bei stromlosen Beinen; derselbe Schalter wie auf der Seite Bewegung)</label><div class="raster" id="g_arme"></div></section>
<section class="karte"><h2>Kopf, Antennen und Gesicht</h2><p class="leise">Geht auch beim Gehen.</p><p class="leise" id="kopf_ist"></p><div class="raster" id="g_kopf"></div></section>
</main>
<script>
const $=s=>document.querySelector(s), esc=t=>String(t??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
let D=null, sperre=false, nr=0, postNr=0;
async function holen(){const meins=++nr;try{const r=await fetch('/gesten.json',{cache:'no-store'});if(r.status===401){location.href='/';return;}const j=await r.json();
 if(meins<postNr)return;D=j;zeichnen();}catch(e){$('#chips').innerHTML='<span class="chip krit">keine Verbindung</span>';}}
function chip(t,k){return `<span class="chip ${k||''}">${esc(t)}</span>`;}
function zeichnen(){
 if(!D||D.fehlt){$('#chips').innerHTML=chip('nicht verbunden','krit');$('#hinweis').hidden=false;$('#hinweis').textContent='Kopf, Arme und Antennen sind gerade nicht verbunden. Gesten gehen erst, wenn Momo läuft und seine Teile gefunden hat.';
  $('#g_arme').innerHTML='';$('#g_kopf').innerHTML='';$('#b_ruhe').disabled=true;return;}
 const L=D.lage;let c='';
 c+=L.notaus?chip('Not-Aus oder Sturz','krit'):'';
 c+=L.geht?chip('geht','warn'):(L.steht?chip('steht','gut'):chip('Stand unbekannt'));
 c+=chip(L.kopf?'Kopf da':'Kopf fehlt',L.kopf?'gut':'warn')+chip(L.antennen?'Antennen da':'Antennen fehlen',L.antennen?'gut':'warn');
 c+=L.arme_bereit?chip('Arme bereit','gut'):chip(L.arme_da?(L.arme_eingerichtet?'Arme aus':'Arme nicht angelernt'):'Arme fehlen','warn');
 if(!L.wach)c+=chip('schläft');
 $('#chips').innerHTML=c;
 const K=L.kopf_soll_ist, nm={neck_pitch:'Hals',head_pitch:'Nicken',head_yaw:'Drehen',head_roll:'Neigen'};
 $('#kopf_ist').textContent=K?Object.entries(K.gelenke).map(([n,v])=>`${nm[n]||n} Soll ${v.soll}° · Ist ${v.ist===null?'?':v.ist+'°'}`).join('   ')+(K.alter_s===null?'  (Ist nicht gelesen)':''):'';
 let h='';
 if(L.notaus)h='Not-Aus oder Sturz: Momo bewegt sich gerade gar nicht.';
 else if(!L.arme_bereit)h=L.arme_da&&!L.arme_eingerichtet?'Die Arme sind noch nicht angelernt. Das geht auf der Seite „Gelenke“. Bis dahin bleiben sie stromlos.':(L.arme_da?'Die Arme sind gerade ausgeschaltet.':'Momo findet seine Arme gerade nicht.');
 else if(L.geht)h='Momo geht gerade. Arm-Gesten gehen erst, wenn er steht.';
 else if(!L.arme_in_ruhe&&!L.laeuft)h='Die Arme stehen nicht in der Grundstellung. Bitte „Alles in Ruhe“ drücken, bevor Momo losgeht.';
 else if(!L.steht)h='Für Arm-Gesten muss Momo sicher stehen (oder im Ständer hängen: Schalter unten).';
 $('#staender').checked=!!L.im_staender;
 $('#hinweis').hidden=!h;$('#hinweis').textContent=h;
 $('#b_ruhe').disabled=sperre||L.notaus;
 const knopf=g=>{const aus=sperre||L.notaus||(g.arme&&!(L.arme_bereit&&L.steht&&!L.geht));
  return `<button data-n="${esc(g.name)}" class="${L.laeuft===g.name?'laeuft':''}" ${aus?'disabled':''} ${g.arme&&aus?'title="Nur wenn Momo sicher steht und die Arme angelernt sind"':''}><b>${esc(g.name)}</b><small>${esc(g.text)}${L.laeuft===g.name?' · läuft noch '+L.rest_s+' s':''}</small></button>`;};
 $('#g_arme').innerHTML=D.gesten.filter(g=>g.arme).map(knopf).join('');
 $('#g_kopf').innerHTML=D.gesten.filter(g=>!g.arme).map(knopf).join('');
 if(L.letzte&&!sperre){const m=$('#meld');m.className='meld '+(L.letzte.ok?'ja':'nein');
  m.textContent=L.letzte.ok?`${L.letzte.zeit}: ${L.letzte.name} (${quelle(L.letzte.quelle)})`:`${L.letzte.zeit}: ${L.letzte.name} geht nicht – ${L.letzte.grund}`;}
}
function quelle(q){return {sprache:'auf Zuruf',dashboard:'per Knopf',controller:'vom Controller',gehirn:'selbst entschieden'}[q]||q;}
async function post(a,d){sperre=true;postNr=nr+1;zeichnen();$('#meld').className='meld';$('#meld').textContent='…';
 try{const r=await fetch('/gesten/'+a,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d||{})});const j=await r.json();
  $('#meld').className='meld '+(j.ok?'ja':'nein');$('#meld').textContent=j.ok?(a==='ruhe'?'Alles in Ruhe.':(a==='staender'?j.grund:(d.name+' läuft.'))):(j.grund||'Das ging nicht.');}
 catch(e){$('#meld').className='meld nein';$('#meld').textContent='Keine Verbindung zu Momo.';}
 sperre=false;setTimeout(holen,300);}
document.addEventListener('click',e=>{const b=e.target.closest('button[data-n]');if(b&&!b.disabled)post('ausloesen',{name:b.dataset.n});});
$('#b_ruhe').onclick=()=>post('ruhe');
$('#staender').onchange=e=>post('staender',{an:e.target.checked});
holen();setInterval(()=>{if(!document.hidden&&!sperre)holen();},1000);
</script></body></html>""".encode()
