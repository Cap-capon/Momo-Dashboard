#!/usr/bin/env python3
"""momo_blick.py – Live-Ansicht im Browser: was Momo sieht (Kamera) und was er denkt (Hören, Antwort, Gesicht, Werkzeuge).

Wird von gespraech.py gestartet (Standard an, Port 8080). Am Mac im Browser:  http://momo.local:8080
Erreichbar nur über Tailscale (ufw lässt im Heimnetz nur SSH durch) und nur nach Anmeldung (Benutzer momo,
Passwort wie SSH, anmeldung.py). Gespeichert wird nichts: das Kamerabild
und die letzten 200 Ereignisse liegen nur im Arbeitsspeicher, solange gespraech.py läuft.
Kamera über kamera_live.py (v4l2-ctl, MJPG, ohne OpenCV/ffmpeg).
Konsole unten rechts: Momo etwas schreiben (wie gesprochen, ohne Weckwort) oder eine Internet-Recherche anstoßen;
Suchbegriffe und Treffer erscheinen in den Gedanken. Ohne Zugang von außen (nur Tailscale), Text höchstens 500 Zeichen.
"""
import html, json, os, threading, time
from http.server import ThreadingHTTPServer
import kamera_live as kam
import anmeldung                    # Anmeldung: Benutzer momo, Passwort wie SSH (PAM)
import statistik                    # Seite /statistik: Aktivitäten und Token je Stunde (nur Zahlen)
import vital                        # Seite /vital: Strom, Speicher, Auslastung, Prozesse (Jetson und Rückenmark)
import kommunikation_seite          # Seite /kommunikation: was er hört und sagt, Internet, Protokoll
import einstellungen                # Seite /einstellungen: Konto, zweiter Faktor, Sprachmodelle, Verhalten, WLAN
import live_seite                   # Seite /: Kamera, Gespräch, Ablauf einer Antwort, Kurzwerte
import controller, controller_seite # Seite /controller: Xbox-Controller koppeln, Belegung in 3D
import gelenke_seite                # Seite /gelenke: Servos anlernen (Richtung, Nullstellung, Grenzen), Ablauf in gelenke_werkstatt.py
import lage_seite                   # Seite /lage: Lagesensor live, kalibrieren, Einbaulage, Fußschalter; Ablauf in lage_werkstatt.py
import bewegung_seite               # Seite /bewegung: Einstellungen fürs Laufen, Zustand des Rückenmarks; Ablauf in bewegung_werkstatt.py
import gesten_seite                 # Seite /gesten: Gesten per Knopf (Kopf, Arme, Antennen, Gesicht), Ablauf in gestik_anschluss.py
import internet                     # Reiter „Internet“ der Statistik: Netz jetzt und im Verlauf
import sys, collections, re

# Gemeinsames Aussehen und Bewegung (web/momo.css, web/momo.js, GSAP lokal): wird in jede Seite vor </head> gesetzt.
_V = anmeldung.WEB_VERSION.encode()
START_ID = f"{time.time():.3f}"      # neu nach jedem Start: offene Seiten laden sich dann selbst neu
RAHMEN = (anmeldung.KOPF_MOBIL.encode() + b'<script src="/web/verdecken.js?v=' + _V + b'"></script><link rel="stylesheet" href="/web/momo.css?v=' + _V + b'"><script src="/web/gsap.min.js?v=' + _V + b'" defer></script>'
          b'<script src="/web/icons.js?v=' + _V + b'" defer></script><script src="/web/kopf.js?v=' + _V + b'" defer></script><script src="/web/momo.js?v=' + _V + b'" defer></script>')


_vorfuehr = {"an": False, "ereignis": 0, "zeile": 0}


def vorfuehr():
    """Steht der Vorführ-Modus an? Beim Einschalten merkt er sich den Stand: Was vorher gesagt wurde, zeigt keine Seite mehr."""
    an = bool(einstellungen.wert("vorfuehr", False))
    if an and not _vorfuehr["an"]: _vorfuehr.update(ereignis=_nr[0], zeile=_log["nr"])
    _vorfuehr["an"] = an
    return an


def verdeckt():
    """Vorführ-Modus: Wörter, die web/verdecken.js neben Adressen und Gerätenamen ausblendet (WLAN, Ort, Straße). Sonst None."""
    if not vorfuehr(): return None
    wlan, o = (vital.STAND.get("netz") or {}).get("wlan") or {}, internet.STAND.get("oeffentlich") or {}
    worte = {wlan.get("ssid")} | {o.get(k) for k in ("stadt", "plz", "region", "name")} | {einstellungen.wert(k, "") for k in ("standort", "zuhause", "zuhause_adresse")}
    return sorted(str(w) for w in worte if w and str(w).lower() != "momo")


def gerahmt(seite):
    w = verdeckt()
    if w is not None: seite = seite.replace(b"<html", b'<html data-vorfuehr="' + html.escape(json.dumps(w, ensure_ascii=False)).encode() + b'"', 1)
    return seite.replace(b"</head>", RAHMEN + b"</head>", 1)


# Protokoll des Programms mitschneiden (für die Seite „Kommunikation“): die letzten 1500 Zeilen dessen, was gespraech.py
# ausgibt, nur im Arbeitsspeicher. Dieselben Zeilen stehen im Journal (journalctl -u momo).
LOG = collections.deque(maxlen=1500)
_log = {"nr": 0, "rest": ""}


# Vorführ- und Gäste-Modus: Das Hinweisschild sagt, was Momo hört
# und sieht, werde sofort verworfen. Steht STILL an, schreibt der Mitschnitt keinen Wortlaut mehr – weder ins Journal noch in die
# Live-Ansicht: gehörte und gesagte Sätze werden zu „[n Wörter, nicht protokolliert]“, Beschreibungen des Raums zu „[nicht
# protokolliert]“, alles in Anführungszeichen zu „…“. Zeiten, Zähler und technische Meldungen bleiben.
STILL = [False]
_SPRECHER = re.compile(r"^(\s*(?:Du \([^)]*\)|Du|Momo(?: \([^)]*\))?)):\s*(.*)$")
_FREITEXT = re.compile(r"^(\s*(?:Zugeschaut|Raum angesehen|Vorlesen|Zeig-Blick|Blick|Suche|Nachgeschlagen|Recherche|Unterricht|Tier|Gezeigt|Übersetzt|Dolmetschen|Wo ist)\b[^:(]{0,40}(?:\([^)]*\))?[^:(]{0,20}):\s*(.+)$")
_ZITAT = re.compile(r"„[^“”\"]{0,600}[“”\"]|\"[^\"]{3,600}\"")
_MUSIK_WUNSCH = re.compile(r"(Musik gesucht) \([^)]*\)|\b(zu|Richtung) '[^']*'")      # wonach gesucht wurde, ist Gesagtes
STILL_ARTEN = ("hoert", "sagt", "antwort", "verworfen", "sieht", "web", "werkzeug")      # Ereignisse der Live-Ansicht, die Wortlaut oder Gesehenes tragen


def schwaerzen(zeile):
    """Eine Protokollzeile ohne Wortlaut (für den Vorführ- und Gäste-Modus)."""
    m = _SPRECHER.match(zeile)
    if m: return f"{m.group(1)}: [{len(m.group(2).split())} Wörter, nicht protokolliert]"
    m = _FREITEXT.match(zeile)
    if m: return f"{m.group(1)}: [nicht protokolliert]"
    zeile = _MUSIK_WUNSCH.sub(lambda m_: f"{m_.group(1)} (…)" if m_.group(1) else f"{m_.group(2)} '…'", zeile)
    return _ZITAT.sub("„…“", zeile)


class Mitschnitt:
    def __init__(self, strom): self.strom = strom
    def write(self, text):
        still = STILL[0]
        if not still:
            try: n = self.strom.write(text)
            except Exception: n = len(text)
        else: n = len(text)                                  # still: erst die fertige, geschwärzte Zeile geht ins Journal
        _log["rest"] += text
        while "\n" in _log["rest"]:
            zeile, _log["rest"] = _log["rest"].split("\n", 1)
            if still:
                zeile = schwaerzen(zeile)
                try: self.strom.write(zeile + "\n")
                except Exception: pass
            if zeile.strip():
                _log["nr"] += 1; LOG.append((_log["nr"], time.strftime("%H:%M:%S"), zeile.rstrip()[:600]))
        return n
    def flush(self):
        try: self.strom.flush()
        except Exception: pass
    def __getattr__(self, name): return getattr(self.strom, name)


def log_ab(ab=0):
    if vorfuehr(): ab = max(ab, _vorfuehr["zeile"])
    z = [list(x) for x in list(LOG) if x[0] > ab]
    return {"zeilen": z[-600:], "bis": _log["nr"]}

try:
    import sehen
except Exception:
    sehen = None

EREIGNISSE = []                 # (nr, zeit, art, text)
EINGABE = None                  # gespraech.py setzt: EINGABE(text, art) mit art = "sagen" | "recherche" | "stumm" (text "an"/"aus") | "musik" (zurueck/stopp/weiter)
STUMM = [False]                 # Stumm-Modus (gespraech.py setzt ihn): Momo antwortet nur als Text; die Seiten zeigen den Schalter danach
SPRACHE = None                  # gespraech.py setzt: SPRACHE(aufnahme, typ) → (text, fehler): Spracheingabe aus dem Browser
MUSIK_LAEUFT = None             # gespraech.py setzt: MUSIK_LAEUFT() → bool (Momos Kopf in der Leiste tanzt mit)
MUSIK_STAND = None              # gespraech.py setzt: MUSIK_STAND() → {"laeuft", "titel", "art", "pos", "n", "liste"} für die Musik-Zeile
ALLTAG = None                   # gespraech.py setzt: ALLTAG() → Merkzettel (Termine, wartende Nachrichten ohne Wortlaut, Listen)
STOERUNGEN = None               # gespraech.py setzt: STOERUNGEN() → [{was, seit, s}] (Ton, Musik-Programm), kommt zur Zeile „… fehlt seit …“
IST_AUS = None                  # gespraech.py setzt: IST_AUS() → bool (auf Zuruf oder per Knopf ausgeschaltet)
MERKEN_FRAGE = None             # gespraech.py setzt: MERKEN_FRAGE() → Name, für den Momo gerade um Erlaubnis fragt, oder None
ZUSTAND = {"zustand": "startet", "ausdruck": "–"}
WIKI = None                     # gespraech.py setzt: wiki.Wiki (Gedächtnis); Seite /wiki zeigt es als Netz und Liste
GESTIK = None                   # gestik_anschluss.einrichten setzt: gesten_dirigent.Dirigent (Seite /gesten)
NEU = threading.Condition()
_nr = [0]
MODELLE = {}                    # Aufgabe → {"modell", "ort", "n", "zuletzt"}: wer macht was


def modell(aufgabe, name, ort="Jetson", zaehlen=True):
    """Merkt, welches Modell eine Aufgabe gerade erledigt hat (für die Übersicht „Wer macht was“). ort: „Jetson“ = Momo selbst,
    sonst der Name des Servers bzw. „Internet“."""
    with NEU:
        m = MODELLE.setdefault(aufgabe, {"modell": name, "ort": ort, "n": 0, "zuletzt": "–"})
        m["modell"], m["ort"] = name, ort
        if zaehlen: m["n"] += 1; m["zuletzt"] = time.strftime("%H:%M:%S")
        NEU.notify_all()


def bereit(aufgabe, name, ort="Jetson"):
    """Wer diese Aufgabe als Nächstes erledigen würde (Denken: großes Gehirn oder das Modell auf dem Jetson). Ändert sich das
    (Server nicht erreichbar, anderes Modell geladen, Einstellung geändert), zeigt die Live-Ansicht es sofort, nicht erst
    bei der nächsten Antwort."""
    with NEU:
        m = MODELLE.setdefault(aufgabe, {"modell": name, "ort": ort, "n": 0, "zuletzt": "–"})
        if m.get("bereit") != [name, ort]:
            m["bereit"] = [name, ort]; NEU.notify_all()


def ereignis(art, text=""):
    """art: hoert | sagt | denkt | antwort | gesicht | werkzeug | merken | zustand | info"""
    if STILL[0]:                                             # Vorführ- und Gäste-Modus: kein Wortlaut in der Live-Ansicht
        if art in STILL_ARTEN and not (art == "antwort" and STUMM[0]):      # im Stumm-Modus IST die Anzeige die Antwort
            text = f"[{len(str(text).split())} Wörter, nicht gezeigt]"
        else: text = schwaerzen(str(text))
    with NEU:
        _nr[0] += 1
        EREIGNISSE.append((_nr[0], time.strftime("%H:%M:%S"), art, str(text)))
        del EREIGNISSE[:-600]
        statistik.aktivitaet(art)
        if art == "zustand": ZUSTAND["zustand"] = text
        if art == "gesicht": ZUSTAND["ausdruck"] = text
        NEU.notify_all()


SEITE = live_seite.SEITE          # Seite „Live“: eigenes Modul wie die anderen Seiten


class Handler(kam.Handler):
    def do_GET(self):
        if anmeldung.behandeln(self):
            return
        if self.path == "/":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(SEITE))
        elif self.path.startswith("/puls.json"):         # für Seiten ohne Ereignis-Strom: Zustand, Ausdruck, neue Ereignis-Arten
            try: ab = int(self.path.split("ab=")[1].split("&")[0]) if "ab=" in self.path else 0
            except ValueError: ab = 0
            with NEU:
                neu = [e[2] for e in EREIGNISSE if e[0] > ab][-30:] if ab else []
                d_ = {"zustand": ZUSTAND["zustand"], "ausdruck": ZUSTAND["ausdruck"], "bis": _nr[0], "neu": neu}
            w_ = (vital.STAND.get("netz") or {}).get("wlan")                    # Lage im Kopf jeder Seite: Momos Uhr und sein WLAN
            d_["start"] = START_ID; d_["zeit"] = time.strftime("%d.%m.%Y, %H:%M"); d_["wlan"] = {"ssid": w_.get("ssid"), "signal_dbm": w_.get("signal_dbm")} if w_ else {}
            d_["musik"] = bool(MUSIK_LAEUFT and MUSIK_LAEUFT()); d_["aus"] = bool(IST_AUS and IST_AUS())
            vb = sys.modules.get("verbindung")              # Wächter (verbindung.py): was da ist, was fehlt, seit wann
            if vb is not None: d_["verbindung"] = vb.kurz()
            try:
                mehr = STOERUNGEN() if STOERUNGEN else []
                if mehr: d_.setdefault("verbindung", {}).setdefault("fehlt", []).extend(mehr)
            except Exception: pass
            bw_ = sys.modules.get("bewegung_werkstatt")     # scharf: auf jeder Seite sichtbar
            d_["scharf"] = bool(bw_ and bw_._W and bw_._W[0].lauf and bw_._W[0].lauf.scharf)
            d_["stumm"] = STUMM[0]; d_["vorfuehr"] = verdeckt()
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/alltag.json":                # Merkzettel: Timer, Wecker, Erinnerungen, wartende Nachrichten (ohne Wortlaut), Listen
            try: d_ = ALLTAG() if ALLTAG and not vorfuehr() else {"fehlt": True}          # Termine, Listen und Nachrichten nennen Namen
            except Exception as e: d_ = {"fehler": repr(e)[:80]}
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/gesichter.json":             # Momos Ausdrücke für das kleine Gesicht im Seitenkopf
            b = json.dumps(anmeldung.GESICHTER, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "max-age=3600"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/vital":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(vital.SEITE))
        elif self.path == "/kommunikation":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(kommunikation_seite.SEITE))
        elif self.path.startswith("/vital.json") or self.path.startswith("/log.json"):
            if self.path.startswith("/vital"): d_ = vital.alles()
            else:
                try: d_ = log_ab(int(self.path.split("ab=")[1].split("&")[0]) if "ab=" in self.path else 0)
                except ValueError: d_ = log_ab(0)
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/statistik":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(statistik.SEITE))
        elif self.path == "/einstellungen":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(einstellungen.SEITE))
        elif self.path == "/einstellungen.json":
            b = json.dumps(einstellungen.daten(self), ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/gelenke":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(gelenke_seite.SEITE))
        elif self.path.startswith("/gelenke.json"):
            try:
                import gelenke_werkstatt
                d_ = gelenke_werkstatt.werkstatt().zustand()
            except Exception as e: d_ = {"fehler": f"Fehler: {type(e).__name__}: {e}"[:160], "gelenke": [], "gruppen": [], "verbunden": False}
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/bewegung":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(bewegung_seite.SEITE))
        elif self.path.startswith("/bewegung.json"):
            try:
                import bewegung_werkstatt
                d_ = bewegung_werkstatt.werkstatt().zustand(next((t for t in ("gesundheit", "laufen", "gelenke") if "teil=" + t in self.path), "alles"))
            except Exception as e: d_ = {"verbunden": False, "fehler": f"{type(e).__name__}: {e}"[:160]}
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/lage":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(lage_seite.SEITE))
        elif self.path.startswith("/lage.json"):
            try:
                import lage_werkstatt
                d_ = lage_werkstatt.werkstatt().zustand()
            except Exception as e: d_ = {"fehler": f"{type(e).__name__}: {e}"[:160], "verbunden": False, "art": None, "messung": {}}
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/controller":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(controller_seite.SEITE))
        elif self.path == "/gesten":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(gesten_seite.SEITE))
        elif self.path.startswith("/gesten.json"):
            try:
                import gestik_anschluss
                d_ = gestik_anschluss.dashboard_daten()
            except Exception as e: d_ = {"fehlt": True, "gesten": [], "lage": None, "fehler": f"Fehler: {type(e).__name__}"}
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path.startswith("/controller.json") or self.path.startswith("/internet.json"):
            try:
                if self.path.startswith("/controller"): d_ = controller.lage()
                else:
                    if "neu=1" in self.path: internet.oeffentlich(erzwingen=True)       # Knopf „Öffentliche Adresse neu abfragen“
                    d_ = internet.lage(*statistik.sekunden(statistik.zeitraum(self.path)))
            except Exception as e: d_ = {"fehler": f"Fehler: {type(e).__name__}"}
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path.startswith("/statistik.json"):
            try:
                if "gitter=" in self.path: d_ = statistik.gitter(int(self.path.split("gitter=")[1].split("&")[0]))      # 3D-Ansicht
                else:
                    z_ = statistik.zeitraum(self.path); d_ = statistik.daten(z_["tage"], z_["von"], z_["bis"], z_["alle"])
            except ValueError: d_ = statistik.daten(1)
            b = json.dumps(d_, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/wiki":
            import wiki_seite
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(gerahmt(wiki_seite.SEITE))
        elif self.path == "/wiki.json":
            if vorfuehr():
                import wiki_vorfuehr
                d = wiki_vorfuehr.daten()
            elif WIKI:
                gesichter = list(sehen.namen()) if sehen else []
                st_ = sys.modules.get("stimmerkennung")           # bekannte Stimmen: nur die Namen, kein Stimmabdruck
                stimmen = [x[0] for x in getattr(st_, "_BEKANNT", [])] if st_ else []
                d = {"graph": WIKI.graph(personen=gesichter), "eintraege": WIKI.alle(), "steckbriefe": WIKI.steckbriefe(gesichter, stimmen)}
                try:                                              # Personenprofil (profil.py): Alter, Kind, er/sie, Rolle, Eigenheiten
                    import profil as _pr
                    pf_ = _pr.Profil()
                    for sb_ in d["steckbriefe"]: sb_["profil"] = pf_.zeilen(sb_.get("name", ""))
                except Exception as e_: print("  Profil für die Gedächtnis-Seite:", repr(e_)[:80])
            else:
                d = {"graph": {"knoten": [{"id": "momo", "art": "momo", "name": "Momo"}], "kanten": [], "zahlen": {"eintraege": 0, "ueberholt": 0, "gespraeche": 0}},
                     "eintraege": [], "steckbriefe": []}
            b = json.dumps(d, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        elif self.path == "/ereignisse":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream"); self.send_header("Cache-Control", "no-cache"); self.end_headers()
            gesehen, zst = 0, None
            try:
                with NEU:
                    alt = [e for e in EREIGNISSE if not vorfuehr() or e[0] > _vorfuehr["ereignis"]]
                for nr, zeit, art, text in alt:
                    self.wfile.write(f"data: {json.dumps({'zeit': zeit, 'art': art, 'text': text})}\n\n".encode()); gesehen = nr
                zst = dict(ZUSTAND); zst["rahmen"] = None; zst["modelle"] = {k: dict(v) for k, v in MODELLE.items()}
                self.wfile.write(f"data: {json.dumps(zst)}\n\n".encode()); self.wfile.flush()
                while True:
                    with NEU:
                        NEU.wait(timeout=0.3)
                        neu = [e for e in EREIGNISSE if e[0] > gesehen]
                        z = dict(ZUSTAND); z["modelle"] = {k: dict(v) for k, v in MODELLE.items()}
                    z["rahmen"] = sehen.SICHT["rahmen"] if sehen else None
                    z["person"] = sehen.SICHT.get("person") if sehen else None
                    z["leute"] = [{"name": x["name"], "rahmen": x["rahmen"]} for x in sehen.SICHT.get("leute") or [] if not x["haupt"]] if sehen else []
                    z["tv"] = (sehen.SICHT.get("schirm_rahmen") or []) if sehen else []          # Gesichter im Fernseher (wahrgenommen, keine Besucher)
                    z["stumm"] = STUMM[0]
                    try: z["musik"] = MUSIK_STAND() if MUSIK_STAND else None                       # Musik-Zeile der Live-Seite
                    except Exception: z["musik"] = None
                    z["merken"] = MERKEN_FRAGE() if MERKEN_FRAGE else None                        # offene Frage „Darf ich mir dein Gesicht merken, X?“
                    for nr, zeit, art, text in neu:
                        self.wfile.write(f"data: {json.dumps({'zeit': zeit, 'art': art, 'text': text})}\n\n".encode()); gesehen = nr
                    if z != zst:
                        self.wfile.write(f"data: {json.dumps(z)}\n\n".encode()); zst = z
                    if not neu:
                        self.wfile.write(b": wach\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            super().do_GET()           # /strom, /bild.jpg aus kamera_live

    def do_HEAD(self):                     # Seite prüft damit, ob die Sitzung noch gilt
        self.send_response(200 if anmeldung.angemeldet(self) else 401); self.end_headers()

    def do_POST(self):
        if anmeldung.behandeln(self):
            return
        if self.path == "/wiki/loeschen":
            try:
                eid = int(json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 200)) or b"{}").get("id"))
                n = WIKI.loeschen(eid) if WIKI and not vorfuehr() else 0
            except (ValueError, TypeError):
                n = 0
            if n: ereignis("merken", f"Wiki-Eintrag {eid} in der Live-Ansicht gelöscht")
            self.send_response(200 if n else 400); self.send_header("Content-Type", "application/json"); self.end_headers()
            self.wfile.write(b'{"ok":true}' if n else b'{"ok":false}'); return
        if self.path == "/sprache":                           # Spracheingabe: Aufnahme aus dem Browser, verstanden wird auf dem Jetson
            try: n = int(self.headers.get("Content-Length", 0))
            except ValueError: n = 0
            typ = self.headers.get("Content-Type", "")
            if not typ.startswith(("audio/", "video/webm", "video/mp4")) or not 800 <= n <= 4_000_000:
                r = {"text": "", "fehler": "Das war keine Aufnahme oder sie ist zu lang (höchstens rund eine Minute)."}; self.rfile.read(min(max(n, 0), 4_000_000))
            elif not SPRACHE: r = {"text": "", "fehler": "Momo ist noch nicht so weit. Bitte gleich noch einmal."}; self.rfile.read(n)
            else:
                try: text, fehler = SPRACHE(self.rfile.read(n), typ)
                except Exception as e: text, fehler = "", f"Fehler: {type(e).__name__}"
                r = {"text": text, "fehler": fehler}
            b = json.dumps(r, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if self.path.startswith("/einstellungen/"):          # Aktionen der Seite Einstellungen (nur angemeldet, nur JSON)
            if "json" not in self.headers.get("Content-Type", ""):                # kein Formular von fremden Seiten (zusätzlich zu SameSite=Strict)
                self.send_response(415); self.end_headers(); return
            try: d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)) or b"{}")
            except (ValueError, TypeError): d = {}
            name = self.path.split("/", 2)[2].split("?")[0]
            try: r = einstellungen.aktion(name, d, self)
            except Exception as e: r = {"fehler": f"Fehler: {type(e).__name__}"}
            if name not in ("wlan_liste", "gehirn_test", "gehirn_modelle", "2fa_neu", "ort_pruefen", "bt_stand", "bt_diagnose"): ereignis("info", f"Einstellungen: {name}" + (f" – {r['fehler']}" if r.get("fehler") else ""))
            b = json.dumps(r, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if self.path.startswith("/gelenke/"):               # Aktionen der Seite „Gelenke einrichten“ (nur angemeldet, nur JSON)
            if "json" not in self.headers.get("Content-Type", ""):
                self.send_response(415); self.end_headers(); return
            try: d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)) or b"{}")
            except (ValueError, TypeError): d = {}
            name = self.path.split("/", 2)[2].split("?")[0]
            try:
                import gelenke_werkstatt
                r = gelenke_werkstatt.werkstatt().aktion(name, d)
            except Exception as e: r = {"ok": False, "fehler": f"Fehler: {type(e).__name__}"}
            if name in ("starten", "beenden", "speichern"): ereignis("info", f"Gelenke einrichten: {name}" + ("" if r.get("ok") else f" – {r.get('fehler')}"))
            b = json.dumps(r, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if self.path.startswith("/bewegung/"):              # Aktionen der Seite „Bewegung“ (nur angemeldet, nur JSON)
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                self.send_response(415); self.end_headers(); return
            try: d = json.loads(self.rfile.read(max(0, min(int(self.headers.get("Content-Length", 0)), 8192))) or b"{}")
            except (ValueError, TypeError): d = {}
            name = self.path.split("/", 2)[2].split("?")[0]
            try:
                import bewegung_werkstatt
                r = bewegung_werkstatt.werkstatt().aktion(name, d)
            except Exception as e: r = {"ok": False, "fehler": f"{type(e).__name__}: {e}"[:160]}
            ereignis("info", f"Bewegung: {name}" + ("" if r.get("ok") else f" – {r.get('fehler')}"))
            b = json.dumps(r, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if self.path.startswith("/lage/"):                  # Aktionen der Seite „Lagesensor“ (nur angemeldet, nur JSON)
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                self.send_response(415); self.end_headers(); return
            try: d = json.loads(self.rfile.read(max(0, min(int(self.headers.get("Content-Length", 0)), 4096))) or b"{}")
            except (ValueError, TypeError): d = {}
            name = self.path.split("/", 2)[2].split("?")[0]
            try:
                import lage_werkstatt
                r = lage_werkstatt.werkstatt().aktion(name, d)
            except Exception as e: r = {"ok": False, "fehler": f"{type(e).__name__}: {e}"[:160]}
            if name in ("einrichten", "kalib_speichern", "kalib_zurueck", "achsen_uebernehmen"):
                ereignis("info", f"Lagesensor: {name}" + ("" if r.get("ok") else f" – {r.get('fehler')}"))
            b = json.dumps(r, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if self.path.startswith("/gesten/"):                # Knöpfe der Seite „Gesten“ (nur angemeldet, nur JSON, Servos bewegen sich)
            if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
                self.send_response(415); self.end_headers(); return            # kein „einfaches“ Formular fremder Seiten (dazu SameSite=Strict)
            try: d = json.loads(self.rfile.read(max(0, min(int(self.headers.get("Content-Length", 0)), 1024))) or b"{}")
            except (ValueError, TypeError): d = {}
            if not isinstance(d, dict): d = {}
            name = self.path.split("/", 2)[2].split("?")[0]
            try:
                import gestik_anschluss
                r = gestik_anschluss.dashboard_aktion(name, d)
            except Exception as e: r = {"ok": False, "grund": f"Fehler: {type(e).__name__}"}
            b = json.dumps(r, ensure_ascii=False).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b); return
        if self.path != "/frage":
            self.send_response(404); self.end_headers(); return
        try:
            d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 4096)) or b"{}")
            text, art = str(d.get("text", ""))[:500].strip(), d.get("art", "sagen")
        except (ValueError, TypeError, AttributeError):
            text, art = "", ""
        ok = bool(text and EINGABE and (art in ("sagen", "recherche") or (art == "stumm" and text in ("an", "aus"))
                                        or (art == "musik" and text in ("zurueck", "stopp", "weiter"))))
        if ok: threading.Thread(target=EINGABE, args=(text, art), daemon=True).start()
        self.send_response(200 if ok else 400); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b'{"ok":true}' if ok else b'{"ok":false}')


def rueckenmark_mithoeren():
    """Zustand des Rückenmarks über den UART mitlesen. Die Seite „Gelenke einrichten“ bekommt dieselbe
    Leitung (Werkstatt mit leitung_fabrik), sonst nähmen sich zwei Leser am selben Port die Zeilen weg. Ohne Port: nichts."""
    try:
        import rueckenmark_leitung as RL, gelenke_werkstatt as GW, lage_werkstatt as LW, bewegung_werkstatt as BW, laufsteuerung
        port = RL.PORT
        try: port = str(einstellungen.wert("rueckenmark_uart", port))
        except Exception: pass
        if not os.path.exists(port): print(f"  Rückenmark-Leitung: {port} fehlt, kein Akku vom Rückenmark"); return None
        lt = RL.Leitung(port).starten()
        if not GW._W: GW._W.append(GW.Werkstatt(port, leitung_fabrik=lt.abo))
        if not LW._W: LW._W.append(LW.LageWerkstatt(lt.abo, zustand_rm=RL.ZUSTAND))
        if not BW._W: BW._W.append(BW.BewegungWerkstatt(lt.abo, zustand_rm=RL.ZUSTAND, trimm=lt.trimm, lauf=laufsteuerung.Laufsteuerung(lt, RL.ZUSTAND, controller)))
        print(f"  Rückenmark-Leitung: lese mit an {port}"); return lt
    except Exception as e:
        print(f"  Rückenmark-Leitung: {type(e).__name__}: {str(e)[:100]}"); return None


def starten(port=8080, geraet="/dev/video0", groesse=("1280", "720")):
    statistik.laden(); vital.starten(); rueckenmark_mithoeren()
    internet.AN = internet.AN and bool(einstellungen.wert("netz_auskunft", True))
    einstellungen.HAKEN["netz_auskunft"] = lambda v: setattr(internet, "AN", bool(v))
    internet.starten()
    if not isinstance(sys.stdout, Mitschnitt): sys.stdout = Mitschnitt(sys.stdout)
    threading.Thread(target=kam.lesen, args=(geraet, *groesse), daemon=True).start()
    import netzschutz                                  # im WLAN nur HTTPS, über Tailscale wie bisher
    alle = netzschutz.server(port, Handler)
    ereignis("info", f"Blick läuft auf Port {port}" + (f", verschlüsselt auf {netzschutz.HTTPS_PORT}" if len(alle) > 1 else ""))
    return alle[0]
