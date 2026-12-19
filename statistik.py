#!/usr/bin/env python3
"""statistik.py – Seite „Statistik“ der Live-Ansicht: was Momo wie oft tut und wie viele Token welches Modell verbraucht.

Gezählt wird je Stunde, ohne Inhalte: Anzahl je Aktivität (gehört, geantwortet, gesucht …) und je Modell die Aufrufe, die
Eingabe-Token (Prompt) und Ausgabe-Token (Antwort, beim großen Gehirn einschließlich Nachdenken). Es steht kein Satz, kein
Name und kein Suchbegriff in den Zahlen. Die Zähler liegen im Arbeitsspeicher und werden jede Minute nach
/opt/momo/wissen/statistik.json geschrieben, damit die Kurven einen Neustart überstehen.

Zweiter Reiter „Internet“: Netz jetzt und im Verlauf (Daten aus internet.py, /internet.json).

Eingebunden in momo_blick.py: Seite /statistik, Daten /statistik.json?tage=1|7|14, ?alle=1 oder ?von=JJJJ-MM-TT&bis=JJJJ-MM-TT.
Nur über Tailscale, nur nach Anmeldung. Kein Fremdcode: die Diagramme zeichnet die Seite selbst (SVG).
"""
import datetime, json, os, re, threading, time, urllib.parse

DATEI = os.environ.get("MOMO_STATISTIK", "/opt/momo/wissen/statistik.json")
TAGE = 14                       # längster Zeitraum der Knöpfe („14 Tage“) und der 3D-Ansicht
BEHALTEN_TAGE = int(os.environ.get("MOMO_STATISTIK_TAGE", "0"))    # 0 = alles behalten; sonst so viele Tage
TAGE_RASTER = 92                # bis zu so vielen Tagen ein Balken je Tag, darüber je Monat
SPERRE = threading.Lock()
STUNDEN = {}                    # "JJJJ-MM-TT hh" → {"akt": {art: n}, "tok": {modell: {"ort", "n", "ein", "aus", "gesch"}}}
_stand = {"geaendert": False, "faden": None}

# Ereignis-Arten der Live-Ansicht → Aktivität in der Statistik (Reihenfolge = feste Farbfolge in der Seite)
AKTIVITAET = {"sagt": "Gehört (Satz verstanden)", "antwort": "Geantwortet", "suche": "Im Internet gesucht", "musik": "Musik",
              "sieht": "Bild angesehen", "merken": "Gemerkt"}


def _stunde(t=None):
    return time.strftime("%Y-%m-%d %H", time.localtime(t))


def _eimer():
    return STUNDEN.setdefault(_stunde(), {"akt": {}, "tok": {}})


def aktivitaet(art):
    """Ein Ereignis der Live-Ansicht zählen (nur die Arten aus AKTIVITAET)."""
    name = AKTIVITAET.get(art)
    if not name: return
    with SPERRE:
        a = _eimer()["akt"]; a[name] = a.get(name, 0) + 1; _stand["geaendert"] = True


def tokens(modell, ort, ein, aus, geschaetzt=False):
    """Einen Modell-Aufruf zählen. ort: „Jetson“ oder Name des Servers. ein/aus: Token; geschaetzt=True, wenn der Server
    keine Zahlen geliefert hat und aus der Textlänge gerechnet wurde (rund 3,5 Zeichen je Token)."""
    try: ein, aus = max(0, int(ein or 0)), max(0, int(aus or 0))
    except (TypeError, ValueError): return
    with SPERRE:
        m = _eimer()["tok"].setdefault(str(modell), {"ort": str(ort), "n": 0, "ein": 0, "aus": 0, "gesch": 0})
        m["ort"] = str(ort); m["n"] += 1; m["ein"] += ein; m["aus"] += aus
        if geschaetzt: m["gesch"] += 1
        _stand["geaendert"] = True


def schaetzen(text):
    return int(len(text or "") / 3.5 + 0.5)


def _datum(text):
    """„JJJJ-MM-TT“ → datetime.date oder None."""
    try: return datetime.date.fromisoformat(str(text)) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(text or "")) else None
    except ValueError: return None


def zeitraum(pfad):
    """Zeitraum aus der Adresse (?tage=7, ?alle=1, ?von=…&bis=…). → {"tage", "von", "bis", "alle"} (von/bis als datetime.date oder None)"""
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(pfad).query)
    erst = lambda k: (q.get(k) or [""])[0]
    try: tage = max(1, min(366, int(erst("tage") or 1)))
    except ValueError: tage = 1
    return {"tage": tage, "von": _datum(erst("von")), "bis": _datum(erst("bis")), "alle": erst("alle") == "1"}


def sekunden(z, jetzt=None):
    """Zeitraum (aus zeitraum()) als Sekunden seit 1970 → (von, bis); von None = von Anfang an. Für den Reiter „Internet“."""
    jetzt = jetzt or time.time()
    if z["alle"]: return None, jetzt
    if z["von"] or z["bis"]:
        bis = z["bis"] or datetime.date.fromtimestamp(jetzt); von = z["von"] or bis - datetime.timedelta(days=TAGE - 1)
        if von > bis: von, bis = bis, von
        return time.mktime(von.timetuple()), min(jetzt, time.mktime((bis + datetime.timedelta(days=1)).timetuple()) - 1)
    return jetzt - 86400 * z["tage"], jetzt


def daten(tage=1, von=None, bis=None, alle=False):
    """Zahlen für die Seite, älteste zuerst, Lücken als leere Einträge: je Stunde (tage = 1), je Tag (bis TAGE_RASTER Tage) oder je
    Monat. von/bis (datetime.date) oder alle=True (vom ersten gezählten Tag an) gehen vor tage."""
    jetzt = time.time()
    with SPERRE:
        roh = json.loads(json.dumps(STUNDEN))
    heute = datetime.date.fromtimestamp(jetzt)
    if alle: von, bis = (_datum(min(roh)[:10]) if roh else heute), heute
    if von or bis:
        bis = bis or heute; von = von or bis - datetime.timedelta(days=TAGE - 1)
        if von > bis: von, bis = bis, von
        tage = (bis - von).days + 1
        if tage <= TAGE_RASTER:
            schluessel = [(von + datetime.timedelta(days=i)).isoformat() for i in range(tage)]
            name = lambda k: k[8:10] + "." + k[5:7] + "."
        else:
            schluessel = sorted({(von + datetime.timedelta(days=i)).isoformat()[:7] for i in range(tage)})
            name = lambda k: k[5:7] + "/" + k[:4]
        teile = {k: [v for s, v in roh.items() if s.startswith(k) and von.isoformat() <= s[:10] <= bis.isoformat()] for k in schluessel}
    elif int(tage) == 1:
        tage = 1
        schluessel = [_stunde(jetzt - 3600 * i) for i in range(23, -1, -1)]
        name = lambda k: k[11:13] + " Uhr"
        teile = {k: [roh[k]] if k in roh else [] for k in schluessel}
    else:
        tage = max(1, min(366, int(tage)))
        schluessel = [time.strftime("%Y-%m-%d", time.localtime(jetzt - 86400 * i)) for i in range(tage - 1, -1, -1)]
        name = lambda k: k[8:10] + "." + k[5:7] + "."
        teile = {k: [v for s, v in roh.items() if s.startswith(k)] for k in schluessel}
    reihe = []
    for k in schluessel:
        akt, tok = {}, {}
        for e in teile[k]:
            for a, n in e.get("akt", {}).items(): akt[a] = akt.get(a, 0) + n
            for m, v in e.get("tok", {}).items():
                z = tok.setdefault(m, {"ort": v.get("ort", "?"), "n": 0, "ein": 0, "aus": 0, "gesch": 0})
                for f in ("n", "ein", "aus", "gesch"): z[f] += v.get(f, 0)
        reihe.append({"t": name(k), "akt": akt, "tok": tok})
    return {"tage": tage, "raster": "Stunde" if tage == 1 else "Tag" if len(schluessel[0]) == 10 else "Monat", "reihe": reihe, "aktivitaeten": list(AKTIVITAET.values()),
            "von": von.isoformat() if von else None, "bis": bis.isoformat() if bis else None, "stand": time.strftime("%d.%m.%Y %H:%M:%S")}


def gitter(tage=7):
    """Für die 3D-Ansicht: je Tag (älteste zuerst) 24 Stundenwerte. → {"tage": [Namen], "tok": [[24 Zahlen] …], "akt": [[24] …]}"""
    tage = max(2, min(31, int(tage)))
    jetzt = time.time()
    with SPERRE:
        roh = json.loads(json.dumps(STUNDEN))
    wt = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    namen, tok, akt = [], [], []
    for i in range(tage - 1, -1, -1):
        lt = time.localtime(jetzt - 86400 * i); tag = time.strftime("%Y-%m-%d", lt)
        namen.append(f"{wt[lt.tm_wday]} {tag[8:10]}.{tag[5:7]}.")
        zt, za = [], []
        for h in range(24):
            e = roh.get(f"{tag} {h:02d}", {})
            zt.append(sum(v.get("ein", 0) + v.get("aus", 0) for v in e.get("tok", {}).values()))
            za.append(sum(e.get("akt", {}).values()))
        tok.append(zt); akt.append(za)
    return {"tage": namen, "tok": tok, "akt": akt}


def laden():
    """Gespeicherte Zähler lesen und den Faden starten, der sie jede Minute sichert."""
    try:
        with open(DATEI, encoding="utf-8") as f: alt = json.load(f)
        grenze = _stunde(time.time() - BEHALTEN_TAGE * 86400) if BEHALTEN_TAGE else ""
        with SPERRE:
            for k, v in alt.items():
                if k >= grenze and k not in STUNDEN: STUNDEN[k] = v
    except (OSError, ValueError):
        pass
    if _stand["faden"] is None:
        _stand["faden"] = threading.Thread(target=_sichern, daemon=True); _stand["faden"].start()


def sichern():
    grenze = _stunde(time.time() - BEHALTEN_TAGE * 86400) if BEHALTEN_TAGE else ""
    with SPERRE:
        for k in [k for k in STUNDEN if k < grenze]: del STUNDEN[k]
        text = json.dumps(STUNDEN, ensure_ascii=False); _stand["geaendert"] = False
    try:
        tmp = DATEI + ".neu"
        with open(tmp, "w", encoding="utf-8") as f: f.write(text)
        os.replace(tmp, DATEI)
    except OSError as e:
        print("  Statistik: nicht gesichert –", repr(e)[:80])


def _sichern():
    while True:
        time.sleep(60)
        if _stand["geaendert"]: sichern()


SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Statistik</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#f2f1ec;--karte:#fcfcfb;--rand:#e4e2db;--text:#0b0b0b;--leise:#52514e;--stumm:#898781;--gitter:#e1e0d9;--achse:#c3c2b7;--akzent:#138f8b;
--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;--s5:#e87ba4;--s6:#6250d6;--gut:#2b8a4a;--krit:#c4472d}
@media (prefers-color-scheme:dark){:root:not([data-design=hell]){--bg:#0e1116;--karte:#1a1a19;--rand:#2a303a;--text:#f0efec;--leise:#c3c2b7;--stumm:#898781;--gitter:#2c2c2a;--achse:#383835;--akzent:#4cc9f0;
--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--s6:#9085e9;--gut:#58d17c;--krit:#f2715c}}
:root[data-design=dunkel]{--bg:#0e1116;--karte:#1a1a19;--rand:#2a303a;--text:#f0efec;--leise:#c3c2b7;--stumm:#898781;--gitter:#2c2c2a;--achse:#383835;--akzent:#4cc9f0;
--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--s6:#9085e9;--gut:#58d17c;--krit:#f2715c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.45 system-ui,-apple-system,sans-serif}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--rand)}
h1{font-size:17px;margin:0;font-weight:600}a{color:var(--akzent);text-decoration:none}
.chip{padding:3px 10px;border-radius:99px;background:var(--karte);border:1px solid var(--rand);font-size:13px;color:var(--leise)}
.filter{display:flex;gap:6px;margin-left:auto}.filter button{background:var(--karte);color:var(--leise);border:1px solid var(--rand);border-radius:8px;padding:5px 12px;font:inherit;font-size:13px;cursor:pointer}
.filter button[aria-pressed=true]{color:var(--text);border-color:var(--akzent)}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;padding:16px}@media(max-width:900px){main{grid-template-columns:1fr}}
.breit{grid-column:1/-1}.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;min-width:0;position:relative}
.karte h2{font-size:14px;font-weight:600;margin:0;padding:12px 14px 0}.karte p{margin:0 var(--pk,14px) 4px;color:var(--leise);font-size:14px}.karte>div[id^=c]{padding:0 var(--pk,14px)}
.kacheln{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:var(--luecke,16px)}@media(max-width:900px){.kacheln{grid-template-columns:repeat(2,minmax(0,1fr))}}
.kachel{background:var(--karte);border:1px solid var(--rand);border-radius:10px;padding:12px 14px}.kachel b{display:block;font-size:26px;font-weight:600;font-variant-numeric:tabular-nums}
.kachel span{color:var(--leise);font-size:13px}.kachel small{display:block;color:var(--stumm);font-size:12px;margin-top:2px}
svg{display:block;width:100%;height:auto;margin-top:6px}svg text{font:12px system-ui,sans-serif;fill:var(--stumm)}
.leg{display:flex;gap:6px 16px;flex-wrap:wrap;padding:10px var(--pk,14px) 14px;font-size:13.5px;color:var(--leise)}.leg i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
#tip{position:fixed;pointer-events:none;background:var(--karte);border:1px solid var(--rand);border-radius:8px;padding:8px 10px;font-size:13px;box-shadow:0 4px 14px rgba(0,0,0,.18);display:none;z-index:5;max-width:280px}
#tip b{display:block;margin-bottom:4px}#tip div{display:flex;gap:8px;justify-content:space-between;color:var(--leise)}#tip div span:last-child{color:var(--text);font-variant-numeric:tabular-nums;white-space:nowrap}
#tip i{display:inline-block;width:9px;height:9px;border-radius:2px;margin-right:6px}
details{margin:0 var(--pk,14px) 16px;font-size:13.5px}summary{cursor:pointer;color:var(--leise)}details.zu{margin:0;font-size:inherit}details.zu>summary{padding:12px var(--pk,14px);color:var(--text)}details.zu>summary h2{display:inline;padding:0 0 0 4px}details.zu[open]>summary{padding-bottom:4px}details.zu>div[id^=c]{padding:0 var(--pk,14px)}details.zu>summary:focus-visible{outline:2px solid var(--akzent,#138f8b);outline-offset:-2px;border-radius:8px}table{width:100%;border-collapse:collapse;margin-top:6px;font-size:12.5px}
th,td{text-align:right;padding:3px 6px;border-bottom:1px solid var(--gitter);font-variant-numeric:tabular-nums}th:first-child,td:first-child{text-align:left}th{color:var(--stumm);font-weight:500}
.leer{padding:26px 0;color:var(--stumm);font-size:14px}
.filter{flex-wrap:wrap;align-items:center}.filter label{font-size:13px;color:var(--leise);display:flex;gap:6px;align-items:center}
.filter input[type=date]{background:var(--karte);color:var(--text);border:1px solid var(--rand);border-radius:8px;padding:4px 8px;font:inherit;font-size:13px}
.reiter{display:flex;gap:4px;border-bottom:1px solid var(--rand)}.reiter button{background:none;border:0;border-bottom:3px solid transparent;color:var(--leise);font:inherit;font-size:15px;font-weight:600;padding:10px 16px;cursor:pointer;margin-bottom:-1px}
.reiter button[aria-selected=true]{color:var(--text);border-bottom-color:var(--akzent)}.reiter button:focus-visible{outline:2px solid var(--akzent);outline-offset:-2px}
[hidden]{display:none!important}
.njetzt{display:grid;grid-template-columns:minmax(0,300px) minmax(0,1fr);gap:18px 28px;padding:10px var(--pk,14px) 0}@media(max-width:760px){.njetzt{grid-template-columns:1fr}}
.wl{display:flex;gap:16px;align-items:center}.wl svg{width:92px;height:64px;flex:none;margin:0}.wl b{display:block;font-size:19px;overflow-wrap:anywhere}.wl span{display:block;color:var(--text);font-size:14px}.wl small{display:block;color:var(--leise);font-size:13px}
.nliste{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 28px;margin:0}@media(max-width:760px){.nliste{grid-template-columns:1fr}}
.nliste div{display:flex;gap:12px;justify-content:space-between;padding:6px 0;border-bottom:1px solid var(--gitter);font-size:14px}.nliste dt{color:var(--leise);flex:none}.nliste dd{margin:0;text-align:right;overflow-wrap:anywhere;user-select:text}
#n-m{font-size:13px;color:var(--leise)}#n-neu{background:var(--karte);color:var(--text);border:1px solid var(--rand);border-radius:8px;padding:5px 12px;font:inherit;font-size:13px;cursor:pointer}
</style></head><body>
<header><h1>Momo – Statistik</h1><span class="chip" id="stand">–</span>
<div class="filter" role="group" aria-label="Zeitraum"><button data-t="1" aria-pressed="true">24 Stunden</button><button data-t="7" aria-pressed="false">7 Tage</button><button data-t="14" aria-pressed="false">14 Tage</button><button data-t="alle" aria-pressed="false">Alles</button>
<label>von <input type="date" id="z-von"></label><label>bis <input type="date" id="z-bis"></label></div>
<a class="chip" href="/">Live-Ansicht</a><a class="chip" href="/wiki">Gedächtnis</a></header>
<main>
<div class="reiter breit" role="tablist" aria-label="Was die Statistik zeigt"><button role="tab" id="r-momo" data-r="momo" aria-selected="true">Momo</button><button role="tab" id="r-netz" data-r="netz" aria-selected="false">Internet</button></div>
<section class="karte breit" data-tafel="netz" hidden><h2>Netz jetzt</h2>
 <div class="njetzt"><div class="wl"><svg id="n-balken" viewBox="0 0 92 64" role="img" aria-label="Empfang"></svg><div><b id="n-ssid">–</b><span id="n-empfang"></span><small id="n-funk"></small></div></div>
 <dl class="nliste" id="n-liste"></dl></div>
 <div class="leg"><button id="n-neu">Öffentliche Adresse neu abfragen</button><span id="n-m"></span></div></section>
<div class="kacheln breit" id="n-kacheln" data-tafel="netz" hidden></div>
<section class="karte breit" data-tafel="netz" hidden><h2>WLAN-Güte</h2><p>Grün: wie gut der Empfang im Mittel war. Grau: der ganze Balken (100 %). Fehlt ein Balken, war Momo aus oder hatte kein WLAN. <span id="n-raster"></span></p><div id="cn1"></div><details><summary>Als Tabelle</summary><div id="tn1"></div></details></section>
<section class="karte" data-tafel="netz" hidden><h2>Antwortzeit</h2><p>Zeit für einen Verbindungsaufbau ins Internet, Mittel je Abschnitt in Millisekunden.</p><div id="cn2"></div></section>
<section class="karte" data-tafel="netz" hidden><h2>Erreichbarkeit</h2><p>Grün: Anteil der Messungen, bei denen das Internet erreichbar war. Grau: der ganze Balken (100 %).</p><div id="cn3"></div></section>
<section class="karte breit" data-tafel="netz" hidden><h2>Öffentliche Adresse im Verlauf</h2><p>Jede Zeile ist ein Wechsel der Adresse oder des Netzes.</p><div id="n-adr" style="padding:0 var(--pk,14px) 14px;overflow-x:auto"></div></section>
<div class="kacheln breit" id="kacheln" data-tafel="momo"></div>
<section class="karte breit" data-tafel="momo"><h2>Token je Modell</h2><p id="u1"></p><div id="c1"></div><div class="leg" id="l1"></div><details><summary>Als Tabelle</summary><div id="t1"></div></details></section>
<section class="karte" data-tafel="momo"><details class="zu"><summary><h2>Eingabe und Ausgabe</h2></summary><p>Eingabe = was Momo dem Modell schickt (Seele, Lage, Gedächtnis, Gespräch). Ausgabe = was das Modell schreibt, beim großen Gehirn mit Nachdenken.</p><div id="c2"></div><div class="leg" id="l2"></div><details><summary>Als Tabelle</summary><div id="t2"></div></details></details></section>
<section class="karte" data-tafel="momo"><details class="zu"><summary><h2>Aufrufe je Modell</h2></summary><p>Wie oft welches Modell gefragt wurde.</p><div id="c3"></div><div class="leg" id="l3"></div><details><summary>Als Tabelle</summary><div id="t3"></div></details></details></section>
<section class="karte breit" data-tafel="momo"><h2>Aktivitäten</h2><p>Was Momo getan hat, gezählt je <span id="raster">Stunde</span>. Es werden nur Zahlen gespeichert, keine Inhalte.</p><div id="c4"></div><div class="leg" id="l4"></div><details><summary>Als Tabelle</summary><div id="t4"></div></details></section>
<section class="karte breit" data-tafel="momo"><details class="zu"><summary><h2>Tagesverlauf in 3D</h2></summary><p>Jede Säule ist eine Stunde eines Tages: nach rechts die Uhrzeit, nach hinten die Tage, die Höhe ist der Wert. Ziehen dreht die Ansicht.</p>
<div class="filter" style="margin:8px var(--pk,14px) 0;justify-content:flex-start" role="group" aria-label="Wert"><button data-m="tok" aria-pressed="true">Token</button><button data-m="akt" aria-pressed="false">Aktivitäten</button></div>
<canvas id="d3" style="display:block;width:100%;height:min(440px,62vh);cursor:grab;touch-action:none"></canvas>
<div class="leg"><span>wenig</span><span id="rampe" style="display:inline-block;width:160px;height:10px;border-radius:3px"></span><span>viel</span><span id="d3max" style="margin-left:auto"></span></div></details></section>
</main><div id="tip"></div>
<script>
const F=['--s1','--s2','--s3','--s4','--s5','--s6'],NS='http://www.w3.org/2000/svg';
let tage=1,von='',bis='',tafel='momo',D=null,N=null;const MODELLE=[];
function qs(){return von||bis?'von='+von+'&bis='+bis:tage==='alle'?'alle=1':'tage='+tage;}
function spanne(){return von||bis?'im gewählten Zeitraum':tage==='alle'?'seit Beginn der Zählung':tage===1?'in den letzten 24 Stunden':'in den letzten '+tage+' Tagen';}           // Modelle in der Reihenfolge, in der sie zuerst auftauchen: feste Farbe je Modell
const zahl=n=>n.toLocaleString('de-DE');
function el(n,a,t){const e=document.createElementNS(NS,n);for(const k in a)e.setAttribute(k,a[k]);if(t!=null)e.textContent=t;return e;}
function schoen(max){if(max<=5)return 5;const p=Math.pow(10,Math.floor(Math.log10(max))),m=max/p;return (m<=1?1:m<=2?2:m<=5?5:10)*p;}
function kurz(n){return n>=1e6?(n/1e6).toLocaleString('de-DE',{maximumFractionDigits:1})+' Mio.':n>=1e4?Math.round(n/1e3)+' Tsd.':zahl(n);}
function tip(e,titel,zeilen){const t=document.getElementById('tip');t.textContent='';const b=document.createElement('b');b.textContent=titel;t.appendChild(b);
 zeilen.forEach(z=>{const d=document.createElement('div'),l=document.createElement('span'),r=document.createElement('span');
  if(z.f){const i=document.createElement('i');i.style.background='var('+z.f+')';l.appendChild(i);}l.appendChild(document.createTextNode(z.n));r.textContent=z.w;d.appendChild(l);d.appendChild(r);t.appendChild(d);});
 t.style.display='block';const w=t.offsetWidth,h=t.offsetHeight;t.style.left=Math.min(innerWidth-w-8,e.clientX+14)+'px';t.style.top=Math.max(8,e.clientY-h-10)+'px';}
function tipAus(){document.getElementById('tip').style.display='none';}
/* Gestapelte Balken: reihe = [{t, w:[…]}], serien = [{name, farbe}] */
function balken(ziel,leg,tab,reihe,serien,einheit){
 const Z=document.getElementById(ziel);Z.textContent='';const summe=reihe.map(r=>r.w.reduce((a,b)=>a+b,0)),max=Math.max(...summe,0);
 const L=document.getElementById(leg);L.textContent='';
 if(serien.length>1)serien.forEach(s=>{const sp=document.createElement('span'),i=document.createElement('i');i.style.background='var('+s.farbe+')';sp.appendChild(i);sp.appendChild(document.createTextNode(s.name));L.appendChild(sp);});
 const T=document.getElementById(tab);T.textContent='';const tb=document.createElement('table'),k=tb.insertRow();
 [D.raster].concat(serien.map(s=>s.name)).forEach(x=>{const th=document.createElement('th');th.textContent=x;k.appendChild(th);});
 reihe.forEach(r=>{const z=tb.insertRow();z.insertCell().textContent=r.t;r.w.forEach(w=>z.insertCell().textContent=zahl(w));});T.appendChild(tb);
 if(!max){const d=document.createElement('div');d.className='leer';d.textContent='In diesem Zeitraum noch nichts gezählt.';Z.appendChild(d);return;}
 /* Breite = echte Breite des Feldes (vorher mindestens 560: am Handy wurde das Bild verkleinert und die Schrift unlesbar) */
 const cs=getComputedStyle(Z),W=Math.max(280,(Z.clientWidth||900)-parseFloat(cs.paddingLeft)-parseFloat(cs.paddingRight)),H=W<520?200:230,l=W<520?60:64,r=4,o=12,u=26,pw=W-l-r,ph=H-o-u,oben=schoen(max),n=reihe.length,bw=Math.max(2,Math.min(28,pw/n-(pw/n>10?4:1))),sv=el('svg',{viewBox:`0 0 ${W} ${H}`,role:'img'});
 for(let i=0;i<=4;i++){const v=oben*i/4,y=o+ph-ph*i/4;sv.appendChild(el('line',{x1:l,x2:W-r,y1:y,y2:y,stroke:i?'var(--gitter)':'var(--achse)','stroke-width':1}));
  sv.appendChild(el('text',{x:l-8,y:y+4,'text-anchor':'end'},kurz(v)));}
 const jede=Math.max(1,Math.ceil(n/Math.max(2,Math.floor(pw/64))));       /* so viele Beschriftungen, wie nebeneinander passen */
 reihe.forEach((d,i)=>{const cx=l+pw*(i+.5)/n;let y=o+ph;const g=el('g',{});
  d.w.forEach((w,j)=>{if(!w)return;const h=Math.max(1,ph*w/oben),letzte=d.w.slice(j+1).every(x=>!x),hh=Math.max(1,h-(letzte?0:2));
   y-=h;const rr=letzte?Math.min(4,bw/2,hh):0;
   g.appendChild(el('path',{d:`M${cx-bw/2},${y+hh} V${y+rr} Q${cx-bw/2},${y} ${cx-bw/2+rr},${y} H${cx+bw/2-rr} Q${cx+bw/2},${y} ${cx+bw/2},${y+rr} V${y+hh} Z`,fill:'var('+serien[j].farbe+')'}));});
  const f=el('rect',{x:l+pw*i/n,y:o,width:pw/n,height:ph,fill:'transparent'});
  f.addEventListener('mousemove',e=>tip(e,d.t,serien.map((s,j)=>({n:s.name,w:zahl(d.w[j])+(einheit?' '+einheit:''),f:s.farbe})).filter((z,j)=>d.w[j]).concat(serien.length>1?[{n:'Summe',w:zahl(summe[i])+(einheit?' '+einheit:'')}]:[])));
  f.addEventListener('mouseleave',tipAus);g.appendChild(f);sv.appendChild(g);
  if(i%jede===0)sv.appendChild(el('text',{x:cx,y:H-8,'text-anchor':'middle'},d.t));});
 Z.appendChild(sv);}
function zeichnen(){if(!D)return;document.getElementById('stand').textContent='Stand '+D.stand;document.getElementById('raster').textContent=D.raster;
 D.reihe.forEach(r=>Object.keys(r.tok).forEach(m=>{if(!MODELLE.includes(m))MODELLE.push(m);}));
 const mod=MODELLE.filter(m=>D.reihe.some(r=>r.tok[m])).slice(0,6),ms=mod.map(m=>({name:m,farbe:F[MODELLE.indexOf(m)%6]}));
 const ort={};D.reihe.forEach(r=>mod.forEach(m=>{if(r.tok[m])ort[m]=r.tok[m].ort;}));
 let ein=0,aus=0,n=0,fern=0,gesch=0,antw=0;D.reihe.forEach(r=>{Object.entries(r.tok).forEach(([m,v])=>{ein+=v.ein;aus+=v.aus;n+=v.n;gesch+=v.gesch;if(v.ort!=='Jetson')fern+=v.ein+v.aus;});antw+=r.akt['Geantwortet']||0;});
 const K=document.getElementById('kacheln');K.textContent='';
 [[zahl(ein+aus),'Token gesamt',zahl(ein)+' Eingabe, '+zahl(aus)+' Ausgabe'],[zahl(n),'Modell-Aufrufe',gesch?gesch+' davon mit geschätzten Token':'alle mit gemessenen Token'],
  [ein+aus?Math.round(100*fern/(ein+aus))+' %':'–','Token außerhalb des Jetson','der Rest rechnet Momo selbst'],[zahl(antw),'Antworten',spanne()]]
  .forEach(k=>{const d=document.createElement('div');d.className='kachel';const b=document.createElement('b'),s=document.createElement('span'),sm=document.createElement('small');b.textContent=k[0];s.textContent=k[1];sm.textContent=k[2];d.appendChild(b);d.appendChild(s);d.appendChild(sm);K.appendChild(d);});
 document.getElementById('u1').textContent='Eingabe plus Ausgabe je '+D.raster+'. '+mod.map(m=>m+': '+(ort[m]==='Jetson'?'Momo selbst':ort[m])).join(' · ');
 balken('c1','l1','t1',D.reihe.map(r=>({t:r.t,w:mod.map(m=>r.tok[m]?r.tok[m].ein+r.tok[m].aus:0)})),ms,'Token');
 balken('c2','l2','t2',D.reihe.map(r=>({t:r.t,w:[Object.values(r.tok).reduce((a,v)=>a+v.ein,0),Object.values(r.tok).reduce((a,v)=>a+v.aus,0)]})),[{name:'Eingabe',farbe:'--s1'},{name:'Ausgabe',farbe:'--s2'}],'Token');
 balken('c3','l3','t3',D.reihe.map(r=>({t:r.t,w:mod.map(m=>r.tok[m]?r.tok[m].n:0)})),ms,'Aufrufe');
 balken('c4','l4','t4',D.reihe.map(r=>({t:r.t,w:D.aktivitaeten.map(a=>r.akt[a]||0)})),D.aktivitaeten.map((a,i)=>({name:a,farbe:F[i%6]})),'');}
/* ---------- 3D: Stunde × Tag × Wert, ohne Bibliothek. Farbe = Größe (ein Farbton, hell → dunkel bzw. im Dunkeln dunkel → hell) */
let G=null,mass='tok',gier=-0.62,neig=0.92,zieh=null,treffer=[];
function dunkel(){return document.documentElement.dataset.design==='dunkel'||(document.documentElement.dataset.design!=='hell'&&matchMedia('(prefers-color-scheme: dark)').matches);}
function rampe(t){const a=dunkel()?[0x0e,0x4a,0x47]:[0x9f,0xe3,0xdf],b=dunkel()?[0xc9,0xf7,0xf5]:[0x06,0x4b,0x47];   /* eine Farbe, hell nach dunkel: Momos Türkis */return a.map((x,i)=>Math.round(x+(b[i]-x)*t));}
function rgb(c,f){return 'rgb('+c.map(x=>Math.round(x*f)).join(',')+')';}
function drei(){const cv=document.getElementById('d3');if(!G||!cv)return;const dpr=devicePixelRatio||1,W=cv.clientWidth,H=cv.clientHeight;cv.width=W*dpr;cv.height=H*dpr;
 const c=cv.getContext('2d');c.setTransform(dpr,0,0,dpr,0,0);c.clearRect(0,0,W,H);const st=getComputedStyle(document.documentElement),M=G[mass],n=M.length;
 const max=Math.max(1,...M.flat()),s=Math.min(W/34,H/22),zs=H*0.42/max,cg=Math.cos(gier),sg=Math.sin(gier),sn=Math.sin(neig),cn=Math.cos(neig);
 const P=(x,y,z)=>[W/2+(x*cg-y*sg)*s,H*0.60+(x*sg+y*cg)*s*cn-z*zs*sn],T=(x,y)=>x*sg+y*cg;
 document.getElementById('rampe').style.background='linear-gradient(90deg,'+rgb(rampe(0),1)+','+rgb(rampe(1),1)+')';
 document.getElementById('d3max').textContent='höchster Wert: '+zahl(max)+(mass==='tok'?' Token':' Aktivitäten')+' in einer Stunde';
 const b=0.38,alle=[];for(let j=0;j<n;j++)for(let i=0;i<24;i++)alle.push({i,j,v:M[j][i],x:i-11.5,y:(j-(n-1)/2)*1.25,t:T(i-11.5,(j-(n-1)/2)*1.25)});
 alle.sort((p,q)=>p.t-q.t);treffer=[];c.lineJoin='round';
 alle.forEach(q=>{const E=[[q.x-b,q.y-b],[q.x+b,q.y-b],[q.x+b,q.y+b],[q.x-b,q.y+b]];
  if(!q.v){c.beginPath();E.forEach((e,k)=>{const p=P(e[0],e[1],0);k?c.lineTo(p[0],p[1]):c.moveTo(p[0],p[1]);});c.closePath();c.strokeStyle=st.getPropertyValue('--gitter');c.lineWidth=1;c.stroke();return;}
  const f=rampe(Math.sqrt(q.v/max)),seiten=[0,1,2,3].map(k=>({k,t:T((E[k][0]+E[(k+1)%4][0])/2,(E[k][1]+E[(k+1)%4][1])/2)})).sort((a,d)=>a.t-d.t);
  seiten.forEach((sd,nr)=>{const a=E[sd.k],d=E[(sd.k+1)%4],p=[P(a[0],a[1],0),P(d[0],d[1],0),P(d[0],d[1],q.v),P(a[0],a[1],q.v)];
   c.beginPath();p.forEach((u,k)=>k?c.lineTo(u[0],u[1]):c.moveTo(u[0],u[1]));c.closePath();c.fillStyle=rgb(f,sd.k%2?0.78:0.62);c.fill();});
  const o=E.map(e=>P(e[0],e[1],q.v));c.beginPath();o.forEach((u,k)=>k?c.lineTo(u[0],u[1]):c.moveTo(u[0],u[1]));c.closePath();c.fillStyle=rgb(f,1);c.fill();
  c.strokeStyle=st.getPropertyValue('--karte');c.lineWidth=1;c.stroke();treffer.push({q,o,u:E.map(e=>P(e[0],e[1],0))});});
 /* Beschriftung zuletzt und an den vorderen Kanten, damit keine Säule sie verdeckt; zu enge Namen werden ausgelassen */
 c.font='12px system-ui,sans-serif';c.fillStyle=st.getPropertyValue('--stumm');
 const yv=(((n-1)/2)*1.25+1.3)*(cg>0?1:-1),xv=13.2*(sg>0?1:-1);
 const setze=(liste)=>{let vor=null;liste.forEach(l=>{if(vor&&Math.hypot(l.p[0]-vor[0],l.p[1]-vor[1])<(l.eng||30))return;c.fillText(l.t,l.p[0],l.p[1]);vor=l.p;});};
 c.textAlign='center';c.textBaseline='top';setze([...Array(8)].map((_,k)=>({t:(k*3<10?'0':'')+k*3+' Uhr',p:P(k*3-11.5,yv,0),eng:44})));
 const li=P(xv,0,0)[0]>W/2;c.textAlign=li?'left':'right';c.textBaseline='middle';
 setze(G.tage.map((t,j)=>{const p=P(xv,(j-(n-1)/2)*1.25,0);return {t,p:[p[0]+(li?6:-6),p[1]],eng:17};}));}
function drin(p,x,y){let r=false;for(let i=0,j=p.length-1;i<p.length;j=i++){const a=p[i],b=p[j];if((a[1]>y)!==(b[1]>y)&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])r=!r;}return r;}
(function(){const cv=document.getElementById('d3');
 cv.addEventListener('pointerdown',e=>{zieh=[e.clientX,e.clientY,gier,neig];cv.setPointerCapture(e.pointerId);cv.style.cursor='grabbing';tipAus();});
 cv.addEventListener('pointerup',()=>{zieh=null;cv.style.cursor='grab';});
 cv.addEventListener('pointermove',e=>{if(zieh){gier=zieh[2]+(e.clientX-zieh[0])*0.008;neig=Math.min(1.45,Math.max(0.25,zieh[3]-(e.clientY-zieh[1])*0.006));drei();return;}
  const r=cv.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;let h=null;
  for(let k=treffer.length-1;k>=0&&!h;k--){const t=treffer[k],minx=Math.min(...t.o.map(p=>p[0]),...t.u.map(p=>p[0])),maxx=Math.max(...t.o.map(p=>p[0]),...t.u.map(p=>p[0])),miny=Math.min(...t.o.map(p=>p[1])),maxy=Math.max(...t.u.map(p=>p[1]));
   if(drin(t.o,x,y)||(x>=minx&&x<=maxx&&y>=miny&&y<=maxy))h=t;}
  if(h)tip(e,G.tage[h.q.j]+', '+(h.q.i<10?'0':'')+h.q.i+' Uhr',[{n:mass==='tok'?'Token':'Aktivitäten',w:zahl(h.q.v)}]);else tipAus();});
 cv.addEventListener('pointerleave',tipAus);
 document.querySelectorAll('button[data-m]').forEach(b=>b.addEventListener('click',()=>{mass=b.dataset.m;document.querySelectorAll('button[data-m]').forEach(x=>x.setAttribute('aria-pressed',x===b));drei();}));
 addEventListener('resize',drei);matchMedia('(prefers-color-scheme: dark)').addEventListener('change',drei);})();
function laden3(){fetch('/statistik.json?gitter='+(tage==='alle'||von||bis?14:Math.max(7,tage))).then(r=>r.ok?r.json():null).then(d=>{if(d){G=d;drei();}}).catch(()=>{});}
/* ---------- Reiter „Internet“ ---------- */
const $=i=>document.getElementById(i);
function knoten(t,k,x){const d=document.createElement(t);if(k)d.className=k;if(x!=null)d.textContent=x;return d;}
function guete(g){return g==null?'kein Messwert':g>=70?'sehr gut':g>=50?'gut':g>=30?'mäßig':'schwach';}
/* Empfang als fünf Balken: alle grau, so viele grün, wie der Empfang hergibt */
function empfangsbalken(g){const sv=$('n-balken');sv.textContent='';const n=g==null?0:Math.max(1,Math.min(5,Math.ceil(g/20)));
 for(let i=0;i<5;i++){const h=14+i*11;sv.appendChild(el('rect',{x:4+i*17,y:62-h,width:12,height:h,rx:3,fill:i<n?'var(--gut)':'var(--gitter)'}));}
 sv.setAttribute('aria-label',g==null?'Empfang: kein Messwert':'Empfang: '+n+' von 5 Balken, '+guete(g));}
/* Säulen mit grauem Gesamtbalken: reihe = [{name, w (0…100 oder null), zeilen}] */
function saeulen(ziel,reihe,einheit){const Z=$(ziel);Z.textContent='';
 if(!reihe.some(r=>r.w!=null)){Z.appendChild(knoten('div','leer','In diesem Zeitraum noch keine Messung.'));return;}
 const cs=getComputedStyle(Z),W=Math.max(280,(Z.clientWidth||900)-parseFloat(cs.paddingLeft)-parseFloat(cs.paddingRight)),H=W<520?190:210,l=44,r=4,o=12,u=26,pw=W-l-r,ph=H-o-u,n=reihe.length,bw=Math.max(2,Math.min(26,pw/n-(pw/n>10?4:1))),sv=el('svg',{viewBox:`0 0 ${W} ${H}`,role:'img'});
 [0,50,100].forEach(v=>{const y=o+ph-ph*v/100;sv.appendChild(el('line',{x1:l,x2:W-r,y1:y,y2:y,stroke:v?'var(--gitter)':'var(--achse)','stroke-width':1}));sv.appendChild(el('text',{x:l-8,y:y+4,'text-anchor':'end'},v+' '+einheit));});
 const jede=Math.max(1,Math.ceil(n/Math.max(2,Math.floor(pw/92))));
 reihe.forEach((d,i)=>{const cx=l+pw*(i+.5)/n,g=el('g',{});
  if(d.w!=null){g.appendChild(el('rect',{x:cx-bw/2,y:o,width:bw,height:ph,rx:Math.min(4,bw/2),fill:'var(--gitter)'}));
   const h=Math.max(2,ph*d.w/100);g.appendChild(el('rect',{x:cx-bw/2,y:o+ph-h,width:bw,height:h,rx:Math.min(4,bw/2),fill:'var(--gut)'}));}
  const f=el('rect',{x:l+pw*i/n,y:o,width:pw/n,height:ph,fill:'transparent'});
  f.addEventListener('mousemove',e=>tip(e,d.name,d.zeilen));f.addEventListener('mouseleave',tipAus);g.appendChild(f);sv.appendChild(g);
  if(i%jede===0)sv.appendChild(el('text',{x:cx,y:H-8,'text-anchor':'middle'},d.name));});
 Z.appendChild(sv);}
/* Linie mit Lücken: reihe = [{name, w (Zahl oder null), zeilen}] */
function linie(ziel,reihe,einheit){const Z=$(ziel);Z.textContent='';const werte=reihe.map(r=>r.w).filter(w=>w!=null);
 if(!werte.length){Z.appendChild(knoten('div','leer','In diesem Zeitraum noch keine Messung.'));return;}
 const cs=getComputedStyle(Z),W=Math.max(280,(Z.clientWidth||900)-parseFloat(cs.paddingLeft)-parseFloat(cs.paddingRight)),H=W<520?190:210,l=52,r=8,o=12,u=26,pw=W-l-r,ph=H-o-u,n=reihe.length,oben=schoen(Math.max(...werte)),sv=el('svg',{viewBox:`0 0 ${W} ${H}`,role:'img'});
 for(let i=0;i<=4;i++){const v=oben*i/4,y=o+ph-ph*i/4;sv.appendChild(el('line',{x1:l,x2:W-r,y1:y,y2:y,stroke:i?'var(--gitter)':'var(--achse)','stroke-width':1}));sv.appendChild(el('text',{x:l-8,y:y+4,'text-anchor':'end'},kurz(v)+' '+einheit));}
 const X=i=>l+pw*(n>1?i/(n-1):.5),Y=w=>o+ph-ph*w/oben;let d='',offen=false;
 reihe.forEach((p,i)=>{if(p.w==null){offen=false;return;}d+=(offen?'L':'M')+X(i).toFixed(1)+','+Y(p.w).toFixed(1);offen=true;});
 sv.appendChild(el('path',{d,fill:'none',stroke:'var(--s1)','stroke-width':2,'stroke-linejoin':'round','stroke-linecap':'round'}));
 reihe.forEach((p,i)=>{if(p.w!=null&&(reihe[i-1]||{}).w==null&&(reihe[i+1]||{}).w==null)sv.appendChild(el('circle',{cx:X(i),cy:Y(p.w),r:3,fill:'var(--s1)'}));});      /* einzelne Messung zwischen zwei Lücken */
 const jede=Math.max(1,Math.ceil(n/Math.max(2,Math.floor(pw/92))));reihe.forEach((p,i)=>{if(i%jede===0)sv.appendChild(el('text',{x:X(i),y:H-8,'text-anchor':i?'middle':'start'},p.name));});
 const faden=el('line',{y1:o,y2:o+ph,stroke:'var(--achse)','stroke-width':1,visibility:'hidden'}),punkt=el('circle',{r:4,fill:'var(--s1)',stroke:'var(--karte)','stroke-width':2,visibility:'hidden'});sv.appendChild(faden);sv.appendChild(punkt);
 const f=el('rect',{x:l,y:o,width:pw,height:ph,fill:'transparent'});
 f.addEventListener('mousemove',e=>{const b=sv.getBoundingClientRect(),x=(e.clientX-b.left)/b.width*W,i=Math.max(0,Math.min(n-1,Math.round((x-l)/pw*(n-1)))),p=reihe[i];
  faden.setAttribute('x1',X(i));faden.setAttribute('x2',X(i));faden.setAttribute('visibility','visible');
  if(p.w!=null){punkt.setAttribute('cx',X(i));punkt.setAttribute('cy',Y(p.w));punkt.setAttribute('visibility','visible');}else punkt.setAttribute('visibility','hidden');tip(e,p.name,p.zeilen);});
 f.addEventListener('mouseleave',()=>{faden.setAttribute('visibility','hidden');punkt.setAttribute('visibility','hidden');tipAus();});sv.appendChild(f);Z.appendChild(sv);}
function dez(n,st){return n==null?'–':n.toLocaleString('de-DE',{maximumFractionDigits:st==null?0:st});}
function netzZeichnen(){if(!N)return;const lo=N.lokal||{},w=lo.wlan,o=N.oeffentlich,V=N.verlauf||{reihe:[]};
 empfangsbalken(w?w.guete:null);$('n-ssid').textContent=w&&w.ssid?w.ssid:(lo.router?'Kabel':'kein Netz');
 $('n-empfang').textContent=w&&w.signal_dbm!=null?'Empfang '+guete(w.guete)+' ('+w.signal_dbm+' dBm, '+w.guete+' %)':(w?'kein Messwert':'');
 $('n-funk').textContent=w?[w.band,w.kanal?'Kanal '+w.kanal:'',w.rate_mbit?dez(w.rate_mbit,1)+' Mbit/s':'',w.bssid?'Funkzelle '+w.bssid:''].filter(Boolean).join(' · '):'';
 const Lz=$('n-liste');Lz.textContent='';const zeile=(k,v)=>{if(!v)return;const d=knoten('div');d.appendChild(knoten('dt','',k));d.appendChild(knoten('dd','',v));Lz.appendChild(d);};
 zeile('Internet',N.online==null?'noch nicht gemessen':N.online?'erreichbar'+(N.ms!=null?' ('+dez(N.ms,1)+' ms)':''):'nicht erreichbar');
 if(o){zeile('Öffentliche Adresse',o.ip);zeile('Anbieter',[o.anbieter,o.asn].filter(Boolean).join(' · '));zeile('Ort laut Adresse',[o.plz,o.stadt,o.region,o.land].filter(Boolean).join(', ')+' (ungefähr)');
  zeile('Name der Adresse',o.name);zeile('Zeitzone',o.zeitzone);zeile('Auskunft von',N.dienst+', '+o.stand);}
 else zeile('Öffentliche Adresse',N.auskunft?(N.fehler||'noch nicht abgefragt'):'Abfrage ist in den Einstellungen ausgeschaltet');
 (lo.adressen||[]).forEach(a=>zeile('Adresse '+a.art+' ('+a.name+')',a.ip));zeile('Router',lo.router?lo.router+(lo.ueber?' über '+lo.ueber:''):'');zeile('Namens-Server',(lo.dns||[]).join(', '));zeile('Rechnername',lo.rechner);
 $('n-neu').hidden=!N.auskunft;
 const R=V.reihe,gem=R.filter(r=>r.n),sum=(f)=>gem.reduce((a,r)=>a+(r[f]==null?0:r[f]*r.n),0),nn=(f)=>gem.reduce((a,r)=>a+(r[f]==null?0:r.n),0),mit=f=>nn(f)?sum(f)/nn(f):null;
 const K=$('n-kacheln');K.textContent='';const alle=gem.reduce((a,r)=>a+r.n,0);
 [[mit('online')==null?'–':dez(mit('online'),1)+' %','Internet erreichbar',spanne()],[mit('ms')==null?'–':dez(mit('ms'),0)+' ms','Antwortzeit im Mittel',gem.length?'längste: '+dez(Math.max(...gem.map(r=>r.ms_max||0)),0)+' ms':''],
  [mit('dbm')==null?'–':dez(mit('dbm'),0)+' dBm','Empfang im Mittel',mit('guete')==null?'':guete(mit('guete'))+' ('+dez(mit('guete'),0)+' %)'],[zahl(alle),'Messungen',(V.netze||[]).length?'Netze: '+V.netze.join(', '):'eine je Minute']]
  .forEach(k=>{const d=knoten('div','kachel');d.appendChild(knoten('b','',k[0]));d.appendChild(knoten('span','',k[1]));d.appendChild(knoten('small','',k[2]));K.appendChild(d);});
 const rs=V.raster_s||60;$('n-raster').textContent='Ein Balken = '+(rs<3600?rs/60+' Minuten':rs<86400?rs/3600+' Stunde'+(rs>3600?'n':''):rs/86400+' Tag'+(rs>86400?'e':''))+'.';
 /* Lücken (Momo war aus) als leere Abschnitte einsetzen, damit die Zeitachse gleichmäßig läuft */
 const voll=[];if(R.length){const t1=R[R.length-1].t,nach={};R.forEach(r=>nach[r.t]=r);for(let t=R[0].t,i=0;t<=t1&&i<400;t+=rs,i++){const d=new Date(t*1000),p=x=>String(x).padStart(2,'0');
   voll.push(nach[t]||{t,n:0,name:p(d.getDate())+'.'+p(d.getMonth()+1)+'.'+(rs<86400?' '+p(d.getHours())+':'+p(d.getMinutes()):d.getFullYear())});}}
 saeulen('cn1',voll.map(r=>({name:r.name,w:r.n&&r.guete!=null?r.guete:null,zeilen:r.n?[{n:'Güte',w:r.guete==null?'kein WLAN':r.guete+' %'},{n:'Empfang im Mittel',w:dez(r.dbm,0)+' dBm'},{n:'schwächster Wert',w:dez(r.dbm_min,0)+' dBm'},{n:'Messungen',w:zahl(r.n)}]:[{n:'keine Messung',w:'Momo war aus'}]})),'%');
 linie('cn2',voll.map(r=>({name:r.name,w:r.n?r.ms:null,zeilen:r.n?[{n:'Mittel',w:dez(r.ms,1)+' ms',f:'--s1'},{n:'längste',w:dez(r.ms_max,1)+' ms'},{n:'Messungen',w:zahl(r.n)}]:[{n:'keine Messung',w:'Momo war aus'}]})),'ms');
 saeulen('cn3',voll.map(r=>({name:r.name,w:r.n?r.online:null,zeilen:r.n?[{n:'erreichbar',w:dez(r.online,1)+' %'},{n:'Messungen',w:zahl(r.n)}]:[{n:'keine Messung',w:'Momo war aus'}]})),'%');
 const tabelle=(ziel,kopf,zeilen,leer)=>{const T=$(ziel);T.textContent='';if(!zeilen.length){T.appendChild(knoten('div','leer',leer));return;}const tb=document.createElement('table'),k=tb.insertRow();kopf.forEach(x=>k.appendChild(knoten('th','',x)));
  zeilen.forEach(z=>{const r=tb.insertRow();z.forEach(x=>r.insertCell().textContent=x);});T.appendChild(tb);};
 tabelle('tn1',['Abschnitt','Güte','Empfang','Antwortzeit','erreichbar','Messungen'],gem.map(r=>[r.name,r.guete==null?'–':r.guete+' %',dez(r.dbm,0)+' dBm',dez(r.ms,1)+' ms',dez(r.online,1)+' %',zahl(r.n)]),'In diesem Zeitraum noch keine Messung.');
 tabelle('n-adr',['Seit','Öffentliche Adresse','Anbieter','Ort laut Adresse','Netz'],(V.adressen||[]).map(a=>[a.zeit,a.ip,a.anbieter,a.ort,a.netz]),'Noch keine öffentliche Adresse abgefragt.');}
function ladenNetz(){fetch('/internet.json?'+qs()).then(r=>{if(r.status===401){location.href='/anmelden';throw 0;}return r.json();}).then(d=>{N=d;document.getElementById('stand').textContent='Stand '+d.stand;netzZeichnen();}).catch(()=>{});}
$('n-neu').onclick=()=>{$('n-m').textContent='Frage …';fetch('/internet.json?neu=1&'+qs()).then(r=>r.json()).then(d=>{N=d;$('n-m').textContent=d.fehler||'Abgefragt.';netzZeichnen();}).catch(()=>{$('n-m').textContent='Keine Antwort.';});};
function zeigeTafel(t,still){tafel=t;document.querySelectorAll('[data-tafel]').forEach(x=>x.hidden=x.dataset.tafel!==t);document.querySelectorAll('[data-r]').forEach(b=>b.setAttribute('aria-selected',b.dataset.r===t));
 try{localStorage.setItem('momo_statistik_reiter',t);}catch(e){}
 if(!still&&window.gsap&&!matchMedia('(prefers-reduced-motion: reduce)').matches)gsap.from('[data-tafel="'+t+'"]',{y:18,opacity:0,scale:.985,duration:.4,stagger:.05,ease:'power2.out',clearProps:'all'});
 laden();}
document.querySelectorAll('[data-r]').forEach(b=>b.addEventListener('click',()=>zeigeTafel(b.dataset.r)));
function laden(){if(tafel==='netz'){ladenNetz();return;}laden3();fetch('/statistik.json?'+qs()).then(r=>{if(r.status===401){location.href='/anmelden';throw 0;}return r.json();}).then(d=>{D=d;zeichnen();}).catch(()=>{});}
function knopf(b){document.querySelectorAll('button[data-t]').forEach(x=>x.setAttribute('aria-pressed',x===b));}
document.querySelectorAll('button[data-t]').forEach(b=>b.addEventListener('click',()=>{tage=b.dataset.t==='alle'?'alle':+b.dataset.t;von=bis='';$('z-von').value=$('z-bis').value='';knopf(b);laden();}));
['z-von','z-bis'].forEach(i=>$(i).addEventListener('change',()=>{von=$('z-von').value;bis=$('z-bis').value;if(von||bis){knopf(null);laden();}}));
addEventListener('resize',()=>{zeichnen();netzZeichnen();});
document.querySelectorAll('details.zu').forEach(d=>d.addEventListener('toggle',()=>{if(d.open)dispatchEvent(new Event('resize'));}));
let start='momo';try{if(location.hash==='#internet'||localStorage.getItem('momo_statistik_reiter')==='netz')start='netz';}catch(e){}
zeigeTafel(start,true);setInterval(laden,15000);
</script></body></html>""".encode()


if __name__ == "__main__":      # Vorschau ohne Roboter:  python3 statistik.py  → http://127.0.0.1:8099/statistik (Beispielzahlen)
    import random
    from http.server import BaseHTTPRequestHandler, HTTPServer
    jetzt = time.time()
    for h in range(0, 24 * 9):
        if random.random() < 0.45: continue
        e = STUNDEN.setdefault(_stunde(jetzt - 3600 * h), {"akt": {}, "tok": {}})
        for a, m in zip(AKTIVITAET.values(), (30, 18, 3, 2, 4, 5)): e["akt"][a] = random.randint(0, m)
        e["tok"]["qwen3.8-27b-long"] = {"ort": "Server rtx6000", "n": random.randint(2, 20), "ein": random.randint(2000, 60000), "aus": random.randint(300, 4000), "gesch": 0}
        e["tok"]["gemma-4-E2B_q4_0-it"] = {"ort": "Jetson", "n": random.randint(0, 6), "ein": random.randint(0, 8000), "aus": random.randint(0, 600), "gesch": 0}
        if random.random() < 0.3: e["tok"]["Qwen3VL-4B-Instruct-Q4_K_M"] = {"ort": "Jetson", "n": 1, "ein": 1400, "aus": 120, "gesch": 0}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            if self.path.startswith("/statistik.json"):
                z = zeitraum(self.path)
                b = json.dumps(gitter(int(self.path.split("gitter=")[-1])) if "gitter=" in self.path else
                               daten(z["tage"], z["von"], z["bis"], z["alle"]), ensure_ascii=False).encode()
                self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8"); self.end_headers(); self.wfile.write(b)
            else:
                self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(SEITE)
    HTTPServer(("127.0.0.1", 8099), H).serve_forever()
