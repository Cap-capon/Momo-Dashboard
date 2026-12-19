#!/usr/bin/env python3
"""momo_schalter.py – Einschalt-Dienst: läuft immer mit, auch wenn Momo aus ist.

„also richtiges Shutdown. Netzwerk muss aktiv bleiben, sonst kann ich den Bot nicht mehr anmachen. Also über
sein Dashboard muss er eingeschaltet werden können.“ Nach „Momo, schalt dich aus“ und Ja beendet Momo sein Programm
(gespraech.programm_beenden → systemctl stop momo). Das Dashboard lief in diesem Programm und ist dann weg. Dieser kleine Dienst belegt
dann den Port des Dashboards (8080, auch über Tailscale Serve) und zeigt nach der gewohnten Anmeldung nur „Momo ist aus – Einschalten“.
Der Knopf gibt den Port frei und startet Momo (sudo systemctl start momo, Regel aus dienst_einrichten.sh).

Den Port belegt er nur, wenn Momo seit WARTE_S aus ist (inactive/failed). Startet Momo – beim Hochfahren, nach einem Absturz
(Restart=always zeigt dann „activating“), über momo_update.sh oder den Knopf –, gibt er ihn sofort frei. Nur Standardbibliothek und
anmeldung.py (gleiche Sitzungen wie das Dashboard, gleiche Datei). Gesagtes, Gedächtnis oder Bilder liest er nicht.
"""
import html, json, os, socket, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import anmeldung                                          # noqa: E402  (liegt daneben)
import netzschutz                                         # noqa: E402

PORT = int(os.environ.get("MOMO_BLICK_PORT", "8080"))
WARTE_S = 5.0                     # so lange muss Momo aus sein, bevor der Dienst den Port belegt (kein Gerangel beim Neustart)
TAKT_S = 1.0
START_FRIST_S = 90.0              # nach „Einschalten“ so lange den Port nicht wieder belegen (Momo startet: ExecStartPre 5 s, dann Laden)
AUS_DATEI = os.environ.get("MOMO_AUS_DATEI", "/opt/momo/wissen/aus.json")
WIE = {"sprachbefehl": "per Sprachbefehl", "dashboard": "über das Dashboard"}
_S = {"srv": None, "start_bis": 0.0, "fehler": ""}
_L = threading.Lock()


def zustand():
    """Zustand von momo.service: active, activating, deactivating, inactive, failed … (unknown bei Fehlern)."""
    try: return subprocess.run(["systemctl", "is-active", "momo"], capture_output=True, text=True, timeout=5).stdout.strip() or "unknown"
    except Exception: return "unknown"


def dienen_soll(z, seit_aus_s):
    """Soll der Dienst den Port belegen? Nur wenn Momo wirklich aus ist, und das seit WARTE_S."""
    return z in ("inactive", "failed") and seit_aus_s >= WARTE_S


def _start_befehl():
    """Momo starten. Läuft im Hintergrund weiter (systemctl wartet auf ExecStartPre). → True, wenn der Befehl abgesetzt wurde."""
    try:
        subprocess.Popen(["sudo", "-n", "/usr/bin/systemctl", "start", "momo"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        return True
    except Exception as e:
        _S["fehler"] = repr(e)[:120]; return False


SYSTEMCTL_START = _start_befehl                            # Simulation ersetzt das


def frei(port, host="127.0.0.1"):
    """Ist der Port frei (lässt er sich belegen)?"""
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try: s.bind((host, port)); return True
    except OSError: return False
    finally: s.close()


def aus_info():
    try:
        with open(AUS_DATEI, encoding="utf-8") as f: d = json.load(f)
        return str(d.get("zeit", ""))[:16], WIE.get(d.get("wie"), "")
    except (OSError, ValueError):
        return "", ""


SEITE = """<title>__TITEL__</title>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>
:root { --bg: #f4f5f2; --fg: #1d2420; --leise: #5d6862; --knopf: #1f6f54; --knopf-fg: #ffffff; --rand: #d5dad6; color-scheme: light }
@media (prefers-color-scheme: dark) { :root { --bg: #121614; --fg: #e8ece9; --leise: #9aa59f; --knopf: #3fa47e; --knopf-fg: #0d1210; --rand: #2c3430; color-scheme: dark } }
body { margin: 0; background: var(--bg); color: var(--fg); font: 16px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif;
       min-height: 100vh; display: grid; place-items: center; padding: 24px max(16px, env(safe-area-inset-right, 0px)) 24px max(16px, env(safe-area-inset-left, 0px)) }
main { max-width: 26rem; width: 100% }
h1 { font-size: 1.6rem; margin: 0 0 .4rem }
p { margin: 0 0 1rem; color: var(--leise) }
button { font: inherit; font-weight: 600; background: var(--knopf); color: var(--knopf-fg); border: 0; border-radius: 10px; padding: .8rem 1.4rem; cursor: pointer; width: 100% }
button:focus-visible { outline: 3px solid var(--fg); outline-offset: 2px }
.fehler { color: #b3261e } .fuss { font-size: .85rem; border-top: 1px solid var(--rand); padding-top: .8rem; margin-top: 1.4rem }
a { color: inherit }
</style></head><body>
<main>
__INHALT__
<p class="fuss">Jetson und Netz laufen weiter. Die Beine hält das Rückenmark im Stand. <a href="/abmelden">Abmelden</a></p>
</main></body>"""

AUS = """<h1>Momo ist aus</h1>
<p>__WANN__</p>
__FEHLER__
<form method="post" action="/einschalten"><button type="submit">Einschalten</button></form>"""

STARTET = """<h1>Momo startet</h1>
<p>Das dauert eine bis drei Minuten. Die Seite wechselt von selbst zum Dashboard, sobald er da ist.</p>
<script>
(function warte() {
  setTimeout(async function () {
    try {
      const r = await fetch("/", {cache: "no-store"});
      const t = await r.text();
      if (r.ok && t.indexOf("Momo ist aus") < 0) { location.href = "/"; return; }
    } catch (e) {}
    warte();
  }, 5000);
})();
</script>"""


def seite(inhalt, titel="Momo ist aus"):
    return ("<!doctype html><html lang=\"de\"><head><meta charset=\"utf-8\">" + SEITE.replace("__TITEL__", titel).replace("__INHALT__", inhalt) + "</html>").encode()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _senden(self, code, daten, typ="text/html; charset=utf-8"):
        self.send_response(code); self.send_header("Content-Type", typ); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(daten))); self.end_headers(); self.wfile.write(daten)

    def _erst_anmelden(self):
        anmeldung.laden()                                  # Sitzungen aus derselben Datei wie das Dashboard
        return anmeldung.behandeln(self)

    def do_GET(self):
        if self._erst_anmelden(): return
        pfad = self.path.split("?", 1)[0]
        if pfad.endswith(".json") or pfad.startswith("/studio/") or "text/html" not in self.headers.get("Accept", "text/html"):
            zeit, wie = aus_info()
            return self._senden(503, json.dumps({"aus": True, "seit": zeit, "wie": wie}).encode(), "application/json")
        zeit, wie = aus_info()
        wann = f"Ausgeschaltet {wie} am {zeit.replace(' ', ' um ')} Uhr." if zeit else "Das Programm läuft gerade nicht."
        f_ = f'<p class="fehler" role="alert">Der letzte Start hat nicht geklappt: {html.escape(_S["fehler"])}</p>' if _S["fehler"] else ""
        self._senden(200, seite(AUS.replace("__WANN__", html.escape(wann)).replace("__FEHLER__", f_)))

    def do_POST(self):
        if self._erst_anmelden(): return
        if self.path.split("?", 1)[0] != "/einschalten": return self._senden(404, b"")
        laenge = min(int(self.headers.get("Content-Length", 0) or 0), 1024)
        if laenge: self.rfile.read(laenge)
        self._senden(200, seite(STARTET, "Momo startet"))
        print("Einschalt-Dienst: Einschalten über das Dashboard", flush=True)
        threading.Thread(target=einschalten, daemon=True).start()


def server_starten(port=PORT, host="0.0.0.0"):
    with _L:
        if _S["srv"] is None:
            _S["srv"] = netzschutz.server(port, Handler, host=host)          # wie das Dashboard: im WLAN nur HTTPS
            print(f"Einschalt-Dienst: Momo ist aus, Seite „Einschalten“ auf Port {port}", flush=True)
        return _S["srv"]


def server_stoppen():
    with _L:
        srv, _S["srv"] = _S["srv"], None
    if srv is not None:
        netzschutz.stoppen(srv)
        print("Einschalt-Dienst: Port freigegeben", flush=True)


def einschalten():
    """Port freigeben, dann Momo starten. Danach START_FRIST_S lang nicht wieder belegen."""
    time.sleep(0.2)                                        # die Antwort-Seite erst ganz ausliefern
    _S["start_bis"] = time.monotonic() + START_FRIST_S
    server_stoppen()
    _S["fehler"] = "" if SYSTEMCTL_START() else (_S["fehler"] or "Start-Befehl nicht abgesetzt")


def main():
    print(f"Einschalt-Dienst läuft (Port {PORT}, belegt ihn nur, wenn Momo aus ist)", flush=True)
    aus_seit = None
    while True:
        z = zustand()
        jetzt = time.monotonic()
        if z in ("inactive", "failed"):
            aus_seit = aus_seit if aus_seit is not None else jetzt
            if jetzt > _S["start_bis"] and _S["start_bis"]:          # Start angefordert, Momo blieb aus
                _S["fehler"], _S["start_bis"] = _S["fehler"] or "Momo ist nach dem Start nicht angelaufen (Protokoll: journalctl -u momo)", 0.0
            if dienen_soll(z, jetzt - aus_seit) and _S["srv"] is None and jetzt > _S["start_bis"]:
                try: server_starten()
                except OSError as e: print("Einschalt-Dienst: Port belegt –", repr(e)[:80], flush=True)
        else:
            aus_seit = None
            if z == "active": _S["fehler"], _S["start_bis"] = "", 0.0
            if _S["srv"] is not None: server_stoppen()
        time.sleep(TAKT_S)


if __name__ == "__main__":
    main()
