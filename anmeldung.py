#!/usr/bin/env python3
"""anmeldung.py – Anmeldung für die Live-Ansicht (momo_blick.py) und das Kamerabild (kamera_live.py).

Benutzer momo, Passwort = SSH-Passwort des Kontos momo. Geprüft wird über PAM mit dem Dienst
„momo-blick“ (/etc/pam.d/momo-blick → common-auth, derselbe Weg wie SSH mit Passwort; legt dienst_einrichten.sh an).
Der Dienst läuft als momo und darf über unix_chkpwd nur das eigene Passwort prüfen – kein Root nötig, kein zweites
Passwort, Passwortwechsel mit `passwd` gilt sofort auch hier. Gespeichert wird kein Passwort.

Ohne Anmeldung gibt es nichts: keine Seite, kein Kamerabild, keine Ereignisse, keine Konsole.
Sitzung: Zufallsschlüssel im Cookie (HttpOnly, SameSite=Strict), gilt 14 Tage und übersteht einen Neustart von Momo
(gespeichert wird nur der SHA-256 des Schlüssels, in /opt/momo/wissen/anmeldung.json, nur für momo lesbar).
Zweiter Faktor: Authenticator-App (TOTP, RFC 6238), in den Einstellungen einzuschalten. Nach dem
Code gilt das Gerät 14 Tage als bekannt (eigenes Cookie); in der Zeit reicht dort das Passwort, und wegen der 14-Tage-Sitzung
muss man sich auf einem bekannten Gerät praktisch nur alle zwei Wochen anmelden. Ein Code gilt nur einmal.
Anmeldename: „momo“ oder der in den Einstellungen gewählte eigene Name; geprüft wird immer das Passwort des Kontos momo.
Gegen Durchprobieren: je Fehlversuch 1 s Pause, nach 5 Fehlversuchen von einer Adresse 60 s Sperre (danach doppelt).
Verbindung: nur über Tailscale erreichbar (ufw), Tailscale verschlüsselt die Strecke (WireGuard).
"""
import base64, hashlib, hmac, html, json, os, re, secrets, struct, threading, time, urllib.parse

NUTZER = "momo"
PAM_DIENST = "momo-blick"
DAUER = 14 * 86400              # Sitzung: 14 Tage
GERAET_DAUER = 14 * 86400       # so lange gilt ein Gerät nach dem zweiten Faktor als bekannt
COOKIE, COOKIE_GERAET, COOKIE_VOR = "momo_sitzung", "momo_geraet", "momo_vor"
DATEI = os.environ.get("MOMO_ANMELDUNG_DATEI", "/opt/momo/wissen/anmeldung.json")
_SITZUNGEN = {}                 # SHA-256 des Schlüssels → Ablaufzeit
_GERAETE = {}                   # SHA-256 des Geräte-Schlüssels → Ablaufzeit
_VOR = {}                       # Passwort stimmte, Code fehlt noch: Schlüssel → Ablaufzeit (5 min, nur im Arbeitsspeicher)
_K = {"name": "", "totp": {"geheim": "", "aktiv": False, "wartet": "", "schritt": 0}}
_FEHLER = {}                    # Adresse → [Fehlversuche, gesperrt bis]
_ALLE_FEHLER = []               # Zeitpunkte aller Fehlversuche (alle Adressen): Gesamtsperre gegen wechselnde Adressen
GESAMT_GRENZE, GESAMT_FENSTER, GESAMT_SPERRE = 20, 60.0, 120.0
_GESAMT = [0.0]                 # Gesamtsperre bis
_L = threading.Lock()


def _pam(nutzer, passwort):
    try:
        import pam
    except ImportError:
        print("  Anmeldung: python-pam fehlt (dienst_einrichten.sh installiert es) – niemand kommt rein")
        return False
    # Nur Passwort prüfen (pam_authenticate + pam_acct_mgmt). Ohne pam_setcred: das braucht die Anmeldung nicht und
    # schlägt für einen Dienst ohne root je nach PAM-Stapel fehl.
    p = pam.pam()
    ok = bool(p.authenticate(nutzer, passwort, service=PAM_DIENST, resetcreds=False))
    if not ok: print(f"  Anmeldung: PAM sagt nein (Code {p.code}: {p.reason})")   # Grund, nie das Passwort
    return ok


PRUEFEN = _pam                  # Prüfsuite ersetzt das durch eine Attrappe


def _h(schluessel):
    return hashlib.sha256(schluessel.encode()).hexdigest()


def laden():
    """Gespeicherte Sitzungen, bekannte Geräte, Anmeldename und zweiten Faktor lesen."""
    try:
        with open(DATEI, encoding="utf-8") as f: d = json.load(f)
    except (OSError, ValueError):
        return
    jetzt = time.time()
    with _L:
        _K["name"] = str(d.get("name", ""))[:32]
        _K["totp"].update({k: d.get("totp", {}).get(k, v) for k, v in _K["totp"].items()})
        _SITZUNGEN.update({k: v for k, v in d.get("sitzungen", {}).items() if v > jetzt})
        _GERAETE.update({k: v for k, v in d.get("geraete", {}).items() if v > jetzt})


def _sichern():
    """Unter _L aufrufen. Schreibt nur Hashes, nie einen Schlüssel; das TOTP-Geheimnis steht in derselben Datei (0600)."""
    jetzt = time.time()
    d = {"name": _K["name"], "totp": dict(_K["totp"]), "sitzungen": {k: v for k, v in _SITZUNGEN.items() if v > jetzt},
         "geraete": {k: v for k, v in _GERAETE.items() if v > jetzt}}
    try:
        tmp = DATEI + ".neu"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(d, f)
        os.replace(tmp, DATEI)
    except OSError as e:
        print("  Anmeldung: Sitzungen nicht gespeichert –", repr(e)[:80])


# ---- zweiter Faktor (TOTP, RFC 6238: HMAC-SHA1, 30 s, 6 Stellen; so arbeiten die üblichen Authenticator-Apps)
def totp_code(geheim, schritt):
    k = base64.b32decode(geheim.upper() + "=" * (-len(geheim) % 8))
    h = hmac.new(k, struct.pack(">Q", int(schritt)), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def _totp_passt(geheim, code, einmal=True):
    """Code prüfen: jetziger Schritt und je einer davor/danach (Uhren gehen nie ganz gleich). Jeder Code gilt nur einmal."""
    code = re.sub(r"\D", "", code or "")
    if len(code) != 6 or not geheim: return False
    jetzt = int(time.time() // 30)
    for z in (jetzt, jetzt - 1, jetzt + 1):
        if z > _K["totp"]["schritt"] or not einmal:
            if hmac.compare_digest(totp_code(geheim, z), code):
                if einmal: _K["totp"]["schritt"] = z
                return True
    return False


def konto(handler=None):
    """Für die Einstellungen: Anmeldename, zweiter Faktor an/aus, Zahl der Sitzungen und bekannten Geräte."""
    jetzt = time.time()
    with _L:
        return {"name": _K["name"] or NUTZER, "konto": NUTZER, "zwei_faktor": bool(_K["totp"]["aktiv"]),
                "sitzungen": sum(1 for v in _SITZUNGEN.values() if v > jetzt), "geraete": sum(1 for v in _GERAETE.values() if v > jetzt),
                "sitzung_tage": DAUER // 86400, "geraet_tage": GERAET_DAUER // 86400}


def name_setzen(name):
    name = (name or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{2,32}", name): return "Der Name darf nur Buchstaben, Ziffern, Punkt, Strich enthalten (2 bis 32 Zeichen)."
    with _L:
        _K["name"] = "" if name == NUTZER else name; _sichern()
    return ""


def totp_neu(name=None):
    """Neues Geheimnis erzeugen (noch nicht aktiv). → (Geheimnis, otpauth-Adresse für den QR-Code)"""
    g = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    with _L:
        _K["totp"]["wartet"] = g; _sichern()
        wer = _K["name"] or NUTZER
    return g, f"otpauth://totp/Momo:{urllib.parse.quote(wer)}?secret={g}&issuer=Momo&algorithm=SHA1&digits=6&period=30"


def totp_an(code):
    with _L:
        g = _K["totp"]["wartet"]
        if not g: return "Erst einen neuen Schlüssel erzeugen."
        if not _totp_passt(g, code, einmal=False): return "Der Code stimmt nicht. Stimmt die Uhrzeit auf dem Handy?"   # verbraucht den Code nicht: die erste Anmeldung darf ihn noch nehmen
        _K["totp"].update(geheim=g, aktiv=True, wartet=""); _sichern()
    print("  Anmeldung: zweiter Faktor eingeschaltet")
    return ""


def totp_aus(code):
    with _L:
        if not _K["totp"]["aktiv"]: return ""
        if not _totp_passt(_K["totp"]["geheim"], code): return "Der Code stimmt nicht."
        _K["totp"].update(geheim="", aktiv=False, wartet=""); _GERAETE.clear(); _sichern()
    print("  Anmeldung: zweiter Faktor ausgeschaltet")
    return ""


def andere_abmelden(handler):
    """Alle anderen Sitzungen beenden und alle bekannten Geräte vergessen (z. B. Handy verloren)."""
    eigene = _sitzung(handler)
    with _L:
        for k in [k for k in _SITZUNGEN if k != (_h(eigene) if eigene else None)]: _SITZUNGEN.pop(k)
        _GERAETE.clear(); _sichern()


def _keks(handler, name):
    for teil in handler.headers.get("Cookie", "").split(";"):
        k, _, v = teil.strip().partition("=")
        if k == name: return v
    return ""


def _ip(handler):
    """Adresse des Browsers. Kommt die Anfrage über Tailscale Serve (HTTPS), ist der Absender 127.0.0.1 und die echte
    Adresse steht in X-Forwarded-For; nur dann wird dieser Kopf benutzt (von außen wäre er frei wählbar). Genommen wird der
    letzte Eintrag: den hängt Tailscale an, alles davor kann der Browser selbst mitschicken."""
    ip = handler.client_address[0]
    if ip in ("127.0.0.1", "::1"):
        w = handler.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
        if re.fullmatch(r"[0-9a-fA-F.:]{3,45}", w): return w
    return ip


def _sicher(handler):
    """Cookie-Zusatz „Secure“, wenn die Seite über HTTPS kommt (Tailscale Serve setzt X-Forwarded-Proto)."""
    import ssl
    return "; Secure" if handler.headers.get("X-Forwarded-Proto", "") == "https" or isinstance(handler.connection, ssl.SSLSocket) else ""

HIER = os.path.dirname(os.path.abspath(__file__))
try:                                            # Momos Gesichter (aus gen_faces.py, über gen_anmeldung_gesichter.py)
    GESICHTER = json.load(open(os.path.join(HIER, "anmeldung_gesichter.json"), encoding="utf-8"))
except (OSError, ValueError):
    GESICHTER = {}

SEITE = """<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Anmeldung</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="robots" content="noindex">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
/* Anmeldung im Aussehen der Live-Ansicht: dieselbe Aufteilung
   wie innen. Links Momos schwarze Leiste mit demselben 3D-Kopf (web/kopf.js), rechts die helle Seite mit einer Fläche.
   Farben, Schriften, Felder und Knöpfe kommen aus web/momo.css; hier steht nur die Anordnung. Ohne momo.css bleibt die
   Seite benutzbar (Grundfarben unten). */
:root{--bg:#eef0f3;--karte:#fff;--mulde:#f1f3f6;--rand:#dde1e7;--text:#0f1114;--leise:#555c68;--krit:#c2341d;--momo:#12a8a1;--v:#000;--v-text:#f3f5f7;--v-momo:#5fe3df;--v-leise:#9aa2ae}
*{box-sizing:border-box}html,body{min-height:100%}
body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;display:grid;grid-template-columns:minmax(320px,42%) minmax(0,1fr);min-height:100vh;min-height:100dvh}
.buehne{background:var(--v);color:var(--v-text);display:flex;flex-direction:column;justify-content:center;padding:32px 40px;min-width:0;position:relative}
.buehne #momo-kopf{width:min(100%,460px);aspect-ratio:1/.94;margin:0 auto;max-height:52vh}
.wer{width:min(100%,460px);margin:0 auto;padding:0 12px}
.wer b{display:block;font:700 44px/1.05 var(--kopf,inherit);letter-spacing:-.02em}
.wer span{display:block;color:var(--v-momo);font-size:16px;margin-top:6px;min-height:24px}
.koreva{position:absolute;left:40px;right:40px;bottom:calc(20px + env(safe-area-inset-bottom,0px));font-size:13px;color:var(--v-leise);text-align:center}
main{display:grid!important;place-items:center;padding:32px!important;max-width:none!important;min-width:0}
form{width:min(100%,440px);background:var(--karte);border-radius:22px;padding:36px 34px 30px;display:flex;flex-direction:column;gap:16px;margin:0}
h1{font:700 34px/1.1 var(--kopf,inherit);letter-spacing:-.02em;margin:0}
.unter{margin:-6px 0 6px;color:var(--leise)}
label{display:grid;gap:6px;font-size:14px;font-weight:600}
label em{font-style:normal;font-weight:400;color:var(--leise)}
input{width:100%;padding:12px 14px;font:inherit;font-size:16px;min-height:48px!important}
button[type=submit]{min-height:50px;font:600 16px var(--lese,inherit);cursor:pointer;margin-top:2px;border-radius:12px}
.fehler{margin:0;color:var(--krit);font-size:14px;font-weight:600}.fehler:empty{display:none}
.fuss{margin:0;font-size:13px;color:var(--leise)}.fuss a{color:inherit}
.design{position:absolute;top:calc(16px + env(safe-area-inset-top,0px));right:16px;width:44px;height:44px;display:grid;place-items:center;border-radius:12px;border:1px solid var(--rand);background:var(--karte);color:var(--leise);cursor:pointer;padding:0;z-index:2}
@media (max-width:860px){
 body{grid-template-columns:minmax(0,1fr);grid-template-rows:auto 1fr}
 .buehne{flex-direction:row;align-items:center;justify-content:flex-start;gap:6px;padding:calc(10px + env(safe-area-inset-top,0px)) 16px 10px}
 .buehne #momo-kopf{width:112px;height:104px;aspect-ratio:auto;margin:0;flex:none;max-height:none}
 .wer{width:auto;margin:0;padding:0;min-width:0}.wer b{font-size:28px}.wer span{font-size:14px;margin-top:2px;min-height:21px}
 .koreva{position:static;display:none}
 main{padding:16px 16px calc(24px + env(safe-area-inset-bottom,0px))!important;place-items:start center}
 form{padding:26px 20px 24px;border-radius:18px}h1{font-size:28px}
 .design{top:calc(10px + env(safe-area-inset-top,0px));background:none;border-color:#22262d;color:var(--v-leise)}}
</style>
__KOPF_MOBIL__<link rel="stylesheet" href="/web/momo.css?v=__V__"><script src="/web/icons.js?v=__V__"></script></head><body>
<aside class="buehne" id="momo" data-zustand="__ZUSTAND__" aria-label="Momo"><div id="momo-kopf"></div>
<div class="wer"><b>Momo</b><span id="momo-zustand" aria-live="polite">&nbsp;</span></div>
<div class="koreva">Lokale KI von Koreva eG, gedruckt von elbe3D</div></aside>
<main>
<button type="button" class="design" id="design" aria-label="Hell oder dunkel" title="Hell / dunkel"></button>
<form method="post" action="/anmelden" autocomplete="on">
<h1>Anmelden</h1>
<p class="unter">Dann zeigt Momo dir, was er sieht, hört und denkt.</p>
<label><span>Benutzer</span><input id="nutzer" name="nutzer" value="__NAME__" autocomplete="username" autocapitalize="none" spellcheck="false" required></label>
<label><span>Passwort <em>– wie bei SSH</em></span><input id="passwort" name="passwort" type="password" autocomplete="current-password" autofocus required></label>
<p class="fehler" role="alert">__FEHLER__</p>
<button type="submit" class="haupt">Anmelden</button>
<p class="fuss">Nur im eigenen Tailnet erreichbar. Nach 5 Fehlversuchen kurz gesperrt.</p>
</form>
</main>
<script src="/web/gsap.min.js?v=__V__"></script><script src="/web/kopf.js?v=__V__"></script>
<script>
(function(){const r=document.documentElement,m=matchMedia('(prefers-color-scheme: dark)'),ic=window.momoIcon||(()=>''),kn=document.getElementById('design');
 const dunkel=()=>r.dataset.design?r.dataset.design==='dunkel':m.matches;
 const zeig=()=>{kn.innerHTML=ic(dunkel()?'sun':'moon',20)||(dunkel()?'☀':'☾');};zeig();m.addEventListener('change',zeig);
 kn.addEventListener('click',()=>{const n=dunkel()?'hell':'dunkel';r.dataset.design=n;try{localStorage.setItem('momo_design',n)}catch(e){}zeig();});
 /* Momo reagiert: wartet, schaut beim Passwort weg, lässt nach einem Fehler die Antennen hängen, freut sich beim Absenden */
 const buehne=document.getElementById('momo'),grund=buehne.dataset.zustand,zst=document.getElementById('momo-zustand');
 const SATZ={freude:'wartet auf dich',traurig:'das hat nicht gestimmt',muede:'macht kurz Pause',neugierig:'braucht noch den Code'};
 const k=window.momoKopf?window.momoKopf(document.getElementById('momo-kopf')):null;
 const lage=(text,z)=>{zst.textContent=text;if(k)k.zustand(z);};
 const ruhe=()=>lage(SATZ[grund]||SATZ.freude,grund==='muede'?'schläft':grund==='traurig'?'müde':'hört zu');ruhe();
 const n=document.getElementById('nutzer'),p=document.getElementById('passwort');let bereit=false;
 const weg=()=>{if(grund==='muede'||!k)return;k.schau(-.95,-.5);zst.textContent='schaut weg';};
 p.addEventListener('focus',()=>{if(bereit&&p.type==='password')weg();});p.addEventListener('input',()=>{if(p.type==='password')weg();});
 [n,p].forEach(e=>e.addEventListener('blur',()=>setTimeout(()=>{if(document.activeElement!==p){if(k)k.schau();ruhe();}},60)));
 document.querySelector('form').addEventListener('submit',()=>{if(k)k.schau();lage('prüft …','denkt');});
 setTimeout(()=>{bereit=true;},1200);
 if(window.gsap&&!matchMedia('(prefers-reduced-motion: reduce)').matches)gsap.from('form > *',{y:14,opacity:0,duration:.5,ease:'power2.out',stagger:.06,delay:.15,clearProps:'transform,opacity'});
})();
</script></body></html>"""


def _sitzung(handler):
    roh = handler.headers.get("Cookie", "")
    for teil in roh.split(";"):
        k, _, v = teil.strip().partition("=")
        if k == COOKIE:
            with _L:
                ab = _SITZUNGEN.get(_h(v))
                if ab and ab > time.time(): return v
                _SITZUNGEN.pop(_h(v), None)
    return None


CODE_FORM = """<form method="post" action="/anmelden/code" autocomplete="off">
<h1>Noch der Code</h1>
<p class="unter">Die sechs Ziffern aus deiner Authenticator-App. Danach kennt Momo dieses Gerät 14 Tage lang.</p>
<input id="nutzer" type="hidden" value="">
<label><span>Code <em>– sechs Ziffern</em></span><input id="passwort" name="passwort" type="text" inputmode="numeric" pattern="[0-9 ]*" maxlength="7" autocomplete="one-time-code" autofocus required style="font-size:26px!important;letter-spacing:.35em;text-align:center"></label>
<p class="fehler" role="alert">__FEHLER__</p>
<button type="submit" class="haupt">Bestätigen</button>
<p class="fuss"><a href="/anmelden">Zurück zur Anmeldung</a></p>
</form>"""


def _seite(handler, fehler="", code=200, zustand=None, schritt="passwort"):
    zustand = zustand or ("muede" if code == 429 else "traurig" if fehler else "freude")
    vorlage = SEITE if schritt != "code" else re.sub(r"<form method=\"post\" action=\"/anmelden\".*?</form>", lambda m: CODE_FORM, SEITE, count=1, flags=re.S)
    b = (vorlage.replace("__KOPF_MOBIL__", KOPF_MOBIL).replace("__V__", WEB_VERSION).replace("__ZUSTAND__", zustand).replace("__FEHLER__", html.escape(fehler))
         .replace("__NAME__", html.escape(_K["name"] or NUTZER)).replace("__GESICHT__", GESICHTER.get(zustand, "")).replace("__GESICHTER__", json.dumps(GESICHTER).replace("</", "<\\/"))).encode()
    handler.send_response(code); handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Cache-Control", "no-store"); handler.send_header("Content-Length", str(len(b))); handler.end_headers()
    handler.wfile.write(b)


def _weiter(handler, ziel, cookie=None):
    handler.send_response(303); handler.send_header("Location", ziel); handler.send_header("Cache-Control", "no-store")
    if cookie: handler.send_header("Set-Cookie", cookie)
    handler.send_header("Content-Length", "0"); handler.end_headers()


def _fehlversuch_gesamt():
    """Unter _L aufrufen: einen Fehlversuch zählen; mehr als GESAMT_GRENZE in GESAMT_FENSTER s → alle kurz gesperrt."""
    jetzt = time.time()
    _ALLE_FEHLER.append(jetzt)
    del _ALLE_FEHLER[:-(GESAMT_GRENZE + 1)]
    if len(_ALLE_FEHLER) > GESAMT_GRENZE and jetzt - _ALLE_FEHLER[0] <= GESAMT_FENSTER:
        _GESAMT[0] = jetzt + GESAMT_SPERRE; _ALLE_FEHLER.clear()
        print(f"  Anmeldung: mehr als {GESAMT_GRENZE} Fehlversuche in {GESAMT_FENSTER:.0f} s – {GESAMT_SPERRE:.0f} s für alle gesperrt")


def _anmelden(handler):
    ip = _ip(handler)
    with _L:
        n, bis = _FEHLER.get(ip, [0, 0.0])
        bis = max(bis, _GESAMT[0])
    if bis > time.time():
        return _seite(handler, f"Zu viele Fehlversuche – noch {int(bis - time.time()) + 1} s gesperrt.", 429)
    try:
        laenge = min(int(handler.headers.get("Content-Length", 0)), 2048)
        f = urllib.parse.parse_qs(handler.rfile.read(laenge).decode(errors="replace"))
    except (ValueError, TypeError):
        f = {}
    nutzer, passwort = f.get("nutzer", [""])[0].strip().lower(), f.get("passwort", [""])[0]
    ok = nutzer in (NUTZER, _K["name"] or NUTZER) and bool(passwort) and PRUEFEN(NUTZER, passwort)
    if ok:
        with _L:
            g = _GERAETE.get(_h(_keks(handler, COOKIE_GERAET)), 0)
            braucht_code = bool(_K["totp"]["aktiv"]) and g < time.time()
        if braucht_code:                                  # Passwort stimmt, Gerät unbekannt: jetzt den Code der App
            v = secrets.token_urlsafe(24)
            with _L:
                _VOR[v] = time.time() + 300
                for k in [k for k, t in _VOR.items() if t < time.time()]: _VOR.pop(k)
            return _weiter(handler, "/anmelden/code", f"{COOKIE_VOR}={v}; Path=/; HttpOnly; SameSite=Strict; Max-Age=300{_sicher(handler)}")
        return _einlassen(handler, ip)
    time.sleep(1.0)
    with _L:
        n += 1
        bis = time.time() + 60 * 2 ** min(n // 5 - 1, 5) if n % 5 == 0 else 0.0
        _FEHLER[ip] = [n, bis]; _fehlversuch_gesamt()
    print(f"  Live-Ansicht: Anmeldung fehlgeschlagen von {ip} ({n}. Versuch)")
    _seite(handler, "Benutzer oder Passwort falsch.", 401)


WEB = os.path.join(HIER, "web")                 # Schriften, GSAP, Vanta, momo.css/js: nichts Geheimes, auch für die Anmeldeseite
WEB_TYP = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".png": "image/png",
           ".svg": "image/svg+xml", ".ico": "image/x-icon", ".bin": "application/octet-stream"}


def _web_version():
    """Kurze Marke aus dem Inhalt von Stil und Skripten. Sie hängt als ?v=… an jeder Adresse: nach einem Update holt der
    Browser die neuen Dateien sofort (vorher bis zu einer Stunde alte momo.css zu neuer Seite, am Handy oft länger)."""
    h = hashlib.sha256()
    try:
        for n in sorted(os.listdir(WEB)):
            if n.endswith((".js", ".css", ".png", ".svg", ".ico", ".bin")):
                with open(os.path.join(WEB, n), "rb") as f: h.update(n.encode()); h.update(f.read())
    except OSError: pass
    return h.hexdigest()[:10]


WEB_VERSION = _web_version()
# iPhone und iPad: schwarze Statusleiste passend zu Momos Leiste, Symbol für „Zum Home-Bildschirm“ (öffnet dann ohne Adresszeile)
KOPF_MOBIL = ('<meta name="theme-color" content="#000000"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">'
              '<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent"><meta name="apple-mobile-web-app-title" content="Momo">'
              '<meta name="format-detection" content="telephone=no"><link rel="apple-touch-icon" href="/web/momo-180.png?v=' + WEB_VERSION + '">'
              # Favicon: SVG für aktuelle Browser, PNG als Rückfall; erzeugt von web/gen_favicon.py
              '<link rel="icon" type="image/svg+xml" href="/web/momo.svg?v=' + WEB_VERSION + '"><link rel="icon" type="image/png" sizes="32x32" href="/web/momo-32.png?v=' + WEB_VERSION + '">')


def _web(handler, pfad):
    """Datei aus dem Ordner web/ ausliefern. Nur Dateinamen (kein Unterordner, kein ..), nur bekannte Endungen."""
    name = os.path.basename(pfad)
    typ = WEB_TYP.get(os.path.splitext(name)[1])
    ziel = os.path.join(WEB, name)
    if not typ or not re.fullmatch(r"[\w.-]+", name) or not os.path.isfile(ziel):
        handler.send_response(404); handler.send_header("Content-Length", "0"); handler.end_headers(); return
    with open(ziel, "rb") as f: b = f.read()
    # Mit Versionsmarke (?v=…) oder Schrift: lange merken, der Inhalt ändert sich unter dieser Adresse nicht. Ohne Marke: jedes Mal nachfragen.
    lang = "v=" in handler.path.partition("?")[2] or name.endswith(".woff2")
    handler.send_response(200); handler.send_header("Content-Type", typ); handler.send_header("Cache-Control", "max-age=2592000, immutable" if lang else "no-cache")
    handler.send_header("Content-Length", str(len(b))); handler.end_headers()
    if handler.command != "HEAD": handler.wfile.write(b)


def _einlassen(handler, ip, geraet_merken=False):
    s = secrets.token_urlsafe(32)
    kekse = [f"{COOKIE}={s}; Path=/; HttpOnly; SameSite=Strict; Max-Age={DAUER}{_sicher(handler)}"]
    with _L:
        _SITZUNGEN[_h(s)] = time.time() + DAUER; _FEHLER.pop(ip, None)
        for k in [k for k, v in _SITZUNGEN.items() if v < time.time()]: _SITZUNGEN.pop(k)
        if geraet_merken:
            g = secrets.token_urlsafe(32); _GERAETE[_h(g)] = time.time() + GERAET_DAUER
            kekse.append(f"{COOKIE_GERAET}={g}; Path=/; HttpOnly; SameSite=Strict; Max-Age={GERAET_DAUER}{_sicher(handler)}")
            kekse.append(f"{COOKIE_VOR}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
        _sichern()
    print(f"  Live-Ansicht: angemeldet von {ip}" + (" (mit zweitem Faktor, Gerät 14 Tage bekannt)" if geraet_merken else ""))
    handler.send_response(303); handler.send_header("Location", "/"); handler.send_header("Cache-Control", "no-store")
    for k in kekse: handler.send_header("Set-Cookie", k)
    handler.send_header("Content-Length", "0"); handler.end_headers()


def _code(handler):
    """Zweiter Schritt: Code aus der Authenticator-App. Nur mit gültigem Zwischen-Cookie (Passwort war richtig)."""
    ip, v = _ip(handler), _keks(handler, COOKIE_VOR)
    with _L:
        gueltig = _VOR.get(v, 0) > time.time()
        n, bis = _FEHLER.get(ip, [0, 0.0])
        bis = max(bis, _GESAMT[0])
    if not gueltig: return _weiter(handler, "/anmelden")
    if handler.command != "POST": return _seite(handler, schritt="code", zustand="neugierig")
    if bis > time.time(): return _seite(handler, f"Zu viele Fehlversuche – noch {int(bis - time.time()) + 1} s gesperrt.", 429, schritt="code")
    try:
        f = urllib.parse.parse_qs(handler.rfile.read(min(int(handler.headers.get("Content-Length", 0)), 512)).decode(errors="replace"))
    except (ValueError, TypeError):
        f = {}
    with _L:
        ok = _totp_passt(_K["totp"]["geheim"], f.get("passwort", [""])[0])
        if ok: _VOR.pop(v, None)
    if ok: return _einlassen(handler, ip, geraet_merken=True)
    time.sleep(1.0)
    with _L:
        n += 1; bis = time.time() + 60 * 2 ** min(n // 5 - 1, 5) if n % 5 == 0 else 0.0; _FEHLER[ip] = [n, bis]; _fehlversuch_gesamt()
    print(f"  Live-Ansicht: falscher Code von {ip} ({n}. Versuch)")
    _seite(handler, "Der Code stimmt nicht.", 401, schritt="code")


def angemeldet(handler):
    return bool(_sitzung(handler))


def behandeln(handler):
    """Am Anfang von do_GET/do_POST aufrufen. True = Anfrage ist erledigt (Anmeldeseite, Weiterleitung, 401),
    False = angemeldet, normal weitermachen."""
    pfad = handler.path.split("?", 1)[0]
    if pfad.startswith("/web/") and handler.command in ("GET", "HEAD"):
        _web(handler, pfad); return True
    if pfad == "/favicon.ico" and handler.command in ("GET", "HEAD"):       # fragen Browser von selbst ab, auch vor der Anmeldung
        _web(handler, "/web/favicon.ico"); return True
    if pfad == "/anmelden/code":
        _code(handler); return True
    if pfad == "/anmelden":
        if handler.command == "POST": _anmelden(handler)
        else: _seite(handler)
        return True
    if pfad == "/abmelden":
        s = _sitzung(handler)
        if s:
            with _L: _SITZUNGEN.pop(_h(s), None); _sichern()
        _weiter(handler, "/anmelden", f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
        return True
    if _sitzung(handler):
        return False
    if handler.command == "GET" and pfad in ("/", "/kommunikation", "/vital", "/statistik", "/wiki", "/controller", "/gelenke", "/lage", "/bewegung", "/einstellungen"):
        _weiter(handler, "/anmelden")
    else:
        handler.send_response(401); handler.send_header("Content-Type", "text/plain; charset=utf-8")
        handler.send_header("Content-Length", "16"); handler.end_headers(); handler.wfile.write(b"Bitte anmelden.\n")
    return True


laden()
