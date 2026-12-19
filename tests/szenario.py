#!/usr/bin/env python3
"""szenario.py – ein Tag mit Momo im Zeitraffer (wird von pruefen.py in einem Arbeitsordner gestartet).

Echte Module: gespraech.py, sehen.py (YuNet + SFace auf echten Fotos), antennen.py (Gesten, Vorrang).
Attrappen: Mikrofon/Whisper, Gesicht-Display (seriell), Stimme, Kamera, llama-server, Workstation, SearXNG,
Stimmerkennung. Live-Ansicht (momo_blick.py) echt auf Port 18080, Konsole wird per HTTP benutzt.
Zeiten verkürzt: einschlafen nach 6 s, müde nach 3 s, halb wach 3 s, Schlaf auffrischen 1 s.
Ergebnis: ergebnis.json (Zeitleiste, Anfragen an llama-server und Workstation, Datenbank, Messwerte).
"""
import json, os, sqlite3, sys, threading, time, traceback

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
CACHE = os.environ["MOMO_TEST_CACHE"]
import steuer, server
server.starten(18179, 18001)

import gespraech, sehen, antennen, wissen, momo_blick, anmeldung, einstellungen, http.client, io, re, wave
import vital; vital.rueckenmark = lambda: {"fehlt": "kein Pi in der Prüfung"}      # momo-pi.local im Netz zu suchen dauert sonst je 5 s
anmeldung.PRUEFEN = lambda n, p: n == "momo" and p == "Richtig#123"     # statt PAM (das prüft pruefen.py einzeln)
gespraech.L_PORT = 18179
gespraech.LLM_KLEIN = os.path.join(HIER, "gibt-es-nicht.gguf")   # kein Wechsel im Test (würde llama-server beenden)
gespraech.DB = sehen.DB = os.path.join(HIER, "momo.db")
gespraech.MESSWERTE = os.path.join(HIER, "messwerte.jsonl")
wissen.ORDNER, wissen.ALT = os.path.join(HIER, "wissen"), os.path.join(HIER, "fehlt.env")
os.makedirs(wissen.ORDNER, exist_ok=True)
open(os.path.join(wissen.ORDNER, "llm_workstation.env"), "w").write(
    "NAME=workstation\nTYP=openai\nURL=http://127.0.0.1:18001\nMODELL=test-modell\nTOKEN=geheim123\nPRIO=10\n")
open(os.path.join(wissen.ORDNER, "suche.env"), "w").write("TYP=searxng\nURL=http://127.0.0.1:18001\n")
gespraech.S_WACH = ["Hallo! Ich bin wach und ganz Ohr."]; gespraech.S_WACH_ZEIT = {k_: ["Hallo! Ich bin wach und ganz Ohr."] for k_ in getattr(gespraech, "S_WACH_ZEIT", {})}; gespraech.S_WER = ["Oh, hallo! Dich kenne ich noch nicht. Wer bist du?"]
gespraech.S_BEKANNT = ["Hallo {n}! Schön, dich zu sehen."]; gespraech.S_BEKANNT_WACH = ["Oh, {n}! Du hast mich geweckt."]
gespraech.S_GEMERKT = ["Super, {n}! Jetzt erkenne ich dich wieder."]      # feste Sätze: je eine Fassung, damit der Test eindeutig ist
gespraech.SCHLAF_NACH, gespraech.MUEDE_NACH, gespraech.HALBWACH, gespraech.SCHLAF_AUFFRISCHEN = 6.0, 3.0, 3.0, 1.0
sehen.DINGE_AN = False                                  # Gegenstände prüft pruefen.py getrennt (echte Fotos)
sehen.HALTEN = 1.0                                        # Zeitraffer: Person gilt nach 1 s als weg (sonst 15 s)
sehen.YUNET = os.path.join(CACHE, "face_detection_yunet_2023mar.onnx")
sehen.SFACE = os.path.join(CACHE, "face_recognition_sface_2021dec.onnx")
sehen.MIN_GROESSE = {sehen.YUNET: 1, sehen.SFACE: 1}
sehen.URLS = {sehen.YUNET: [], sehen.SFACE: []}

_g = antennen.Antennen.geste
def geste(self, n, vorrang=False, zurueck=True):
    steuer.log("ANTENNE-START", n, "vorrang" if vorrang else "")
    r = _g(self, n, vorrang, zurueck)
    steuer.log("ANTENNE-ENDE", n, "gespielt" if r else "abgebrochen/ausgelassen")
    return r
antennen.Antennen.geste = geste


def zustand(z):
    return lambda: gespraech.MOMO is not None and gespraech.MOMO.zustand == z


def phase(name):
    steuer.log("PHASE", name); print(f"\n===== Phase: {name}")


def sage(text, warten=8):
    """Mensch sagt etwas; wartet, bis Momo geantwortet hat (Antwort fertig)."""
    n = len(steuer.finde("display", "say_end"))
    steuer.HOEREN.put(text)
    steuer.warte_auf(lambda: len(steuer.finde("display", "say_end")) > n, warten)
    time.sleep(0.8)


def anfrage(art, pfad, daten=None, h=None):
    c = http.client.HTTPConnection("127.0.0.1", 18080, timeout=10)
    c.request(art, pfad, body=daten, headers=h or {})
    r = c.getresponse(); kopf = dict(r.getheaders())
    body = r.read(60000) if pfad != "/ereignisse" or r.status != 200 else b""
    c.close()
    return r.status, kopf, body


def anmeldung_pruefen():
    """Ohne Anmeldung nichts; falsches Passwort abgewiesen; richtiges gibt eine Sitzung."""
    for pfad in ("/", "/ereignisse", "/strom", "/bild.jpg"):
        st, kopf, _ = anfrage("GET", pfad)
        steuer.log("ANMELDUNG", "ohne", pfad, st, kopf.get("Location", ""))
    st, _, _ = anfrage("POST", "/frage", json.dumps({"text": "hallo", "art": "sagen"}), {"Content-Type": "application/json"})
    steuer.log("ANMELDUNG", "ohne", "/frage", st, "")
    st, kopf, _ = anfrage("POST", "/anmelden", "nutzer=momo&passwort=falsch", {"Content-Type": "application/x-www-form-urlencoded"})
    steuer.log("ANMELDUNG", "falsch", st, "Set-Cookie" in kopf)
    st, kopf, _ = anfrage("POST", "/anmelden", "nutzer=root&passwort=Richtig%23123", {"Content-Type": "application/x-www-form-urlencoded"})
    steuer.log("ANMELDUNG", "anderer Nutzer", st, "Set-Cookie" in kopf)
    st, kopf, _ = anfrage("POST", "/anmelden", "nutzer=momo&passwort=Richtig%23123", {"Content-Type": "application/x-www-form-urlencoded"})
    cookie = kopf.get("Set-Cookie", "").split(";")[0]
    steuer.log("ANMELDUNG", "richtig", st, kopf.get("Location", ""), "HttpOnly" in kopf.get("Set-Cookie", ""), "SameSite=Strict" in kopf.get("Set-Cookie", ""))
    st, _, body = anfrage("GET", "/", h={"Cookie": cookie})
    steuer.log("ANMELDUNG", "mit Sitzung", "/", st, "So entsteht eine Antwort".encode() in body)
    for pfad, merkmal in (("/vital", b"Vitalwerte"), ("/vital.json", b'"jetson"'), ("/kommunikation", b"Protokoll des Programms"), ("/log.json?ab=0", b'"zeilen"')):
        st0, _, _ = anfrage("GET", pfad)
        st1, _, body1 = anfrage("GET", pfad, h={"Cookie": cookie})
        steuer.log("SEITEN", pfad, st0, st1, merkmal in body1)
    st2, kopf2, body2 = anfrage("GET", "/web/momo.css")                 # Aussehen: ohne Anmeldung, aber nur Dateien aus web/
    st3, _, _ = anfrage("GET", "/web/../gespraech.py")
    st4, _, _ = anfrage("GET", "/web/geheim.env")
    steuer.log("WEB", st2, b"Unbounded" in body2, st3, st4)
    for pfad in ("/statistik", "/statistik.json?tage=7"):            # Statistik-Seite: ohne Sitzung zu, mit Sitzung da
        st0, _, _ = anfrage("GET", pfad)
        st1, _, body1 = anfrage("GET", pfad, h={"Cookie": cookie})
        steuer.log("STATISTIK", pfad, st0, st1, (b"Token je Modell" in body1) or (b'"reihe"' in body1 and b'"aktivitaeten"' in body1))
    return cookie


def einstellungen_pruefen(cookie):
    """Seite Einstellungen: Schutz, Werte, Sprachmodelle (Modelle erkennen, Token), zweiter Faktor mit Geräte-Merker,
    Sitzung über einen Neustart, Puls im Seitenkopf, Spracheingabe vom Handy."""
    J, F = {"Content-Type": "application/json", "Cookie": cookie}, {"Content-Type": "application/x-www-form-urlencoded"}
    def akt(name, d=None, h=None):
        st, _, body = anfrage("POST", "/einstellungen/" + name, json.dumps(d or {}), h or J)
        try: return st, json.loads(body)
        except ValueError: return st, {}
    st0, _, _ = anfrage("GET", "/einstellungen"); st1, _, b1 = anfrage("GET", "/einstellungen", h={"Cookie": cookie})
    steuer.log("EINST", "seite", st0, st1, b"Zweiter Faktor" in b1)
    st0, _, _ = anfrage("GET", "/einstellungen.json"); st1, _, b1 = anfrage("GET", "/einstellungen.json", h={"Cookie": cookie})
    steuer.log("EINST", "json", st0, st1, b'"workstation"' in b1, b"geheim123" in b1)
    st0, _ = akt("werte", {"fern_start": 6}, {"Content-Type": "application/json"})
    st1, _, _ = anfrage("POST", "/einstellungen/werte", "fern_start=6", dict(F, Cookie=cookie))
    steuer.log("EINST", "schutz", st0, st1)
    _, r1 = akt("werte", {"fern_start": "viel"}); _, r2 = akt("werte", {"fern_start": 6})
    d = json.load(open(einstellungen.DATEI))
    steuer.log("EINST", "werte", bool(r1.get("fehler")), r2.get("fehler"), d.get("fern_start"), oct(os.stat(einstellungen.DATEI).st_mode)[-3:])
    _, r = akt("gehirn_modelle", {"url": "http://127.0.0.1:18001/v1", "name": "workstation"})
    steuer.log("EINST", "modelle", ",".join(r.get("modelle", [])), r.get("fehler"))
    _, r = akt("gehirn_token", {"name": "workstation"}); steuer.log("EINST", "token", r.get("token"))
    _, r1 = akt("gehirn", {"name": "probe_1", "url": "http://127.0.0.1:18001", "modell": "test-modell", "token": "abc", "eigen": False})
    pf = os.path.join(einstellungen.ORDNER, "llm_probe_1.env"); da = os.path.exists(pf); modus = oct(os.stat(pf).st_mode)[-3:] if da else ""
    _, r2 = akt("gehirn_weg", {"name": "probe_1"})
    steuer.log("EINST", "zugang", r1.get("fehler"), da, modus, r2.get("fehler"), os.path.exists(pf))
    # zweiter Faktor
    _, r = akt("2fa_neu"); g = r.get("geheim", "")
    _, r1 = akt("2fa_an", {"code": "000000"}); _, r2 = akt("2fa_an", {"code": anmeldung.totp_code(g, int(time.time() // 30))})
    steuer.log("EINST", "2fa_an", bool(r1.get("fehler")), r2.get("fehler"))
    st, kopf, _ = anfrage("POST", "/anmelden", "nutzer=momo&passwort=Richtig%23123", F); vor = kopf.get("Set-Cookie", "").split(";")[0]
    st2, _, _ = anfrage("GET", "/einstellungen.json", h={"Cookie": vor})
    steuer.log("EINST", "2fa_login", st, kopf.get("Location", ""), vor.startswith(anmeldung.COOKIE + "="), st2)
    c = http.client.HTTPConnection("127.0.0.1", 18080, timeout=10)
    c.request("POST", "/anmelden/code", "passwort=" + anmeldung.totp_code(g, int(time.time() // 30)), dict(F, Cookie=vor))
    r = c.getresponse(); kekse = [v for k, v in r.getheaders() if k.lower() == "set-cookie"]; r.read(); c.close()
    sitz = next((k.split(";")[0] for k in kekse if k.startswith(anmeldung.COOKIE + "=")), "")
    ger = next((k for k in kekse if k.startswith(anmeldung.COOKIE_GERAET + "=")), "")
    steuer.log("EINST", "2fa_code", r.status, r.getheader("Location", ""), bool(sitz), bool(ger), (re.search(r"Max-Age=(\d+)", ger) or [0, ""])[1])
    st, kopf, _ = anfrage("POST", "/anmelden", "nutzer=momo&passwort=Richtig%23123", dict(F, Cookie=ger.split(";")[0]))
    steuer.log("EINST", "2fa_geraet", st, kopf.get("Location", ""))
    with anmeldung._L: anmeldung._SITZUNGEN.clear(); anmeldung._GERAETE.clear()          # „Neustart“: nur die Datei bleibt
    anmeldung.laden(); st, _, b = anfrage("GET", "/einstellungen.json", h={"Cookie": sitz})
    steuer.log("EINST", "neustart", st, b'"zwei_faktor": true' in b)
    with anmeldung._L: anmeldung._K["totp"]["schritt"] = 0
    _, r1 = akt("2fa_aus", {"code": "000000"}); _, r2 = akt("2fa_aus", {"code": anmeldung.totp_code(g, int(time.time() // 30))})
    steuer.log("EINST", "2fa_aus", bool(r1.get("fehler")), r2.get("fehler"))
    st0, _, _ = anfrage("GET", "/puls.json"); st1, _, b = anfrage("GET", "/puls.json?ab=0", h={"Cookie": cookie})
    try: d = json.loads(b)
    except ValueError: d = {}
    steuer.log("EINST", "puls", st0, st1, all(k in d for k in ("zustand", "zeit", "wlan", "bis", "neu")))
    # Spracheingabe: eine Sekunde Ton als WAV (ffmpeg wandelt echt, Whisper ist die Attrappe)
    buf = io.BytesIO(); w = wave.open(buf, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000); w.close()
    st0, _, _ = anfrage("POST", "/sprache", buf.getvalue(), {"Content-Type": "audio/wav"})
    _, _, b1 = anfrage("POST", "/sprache", "x" * 900, {"Content-Type": "text/plain", "Cookie": cookie})
    n = len(steuer.finde("display", "say_end"))
    _, _, b2 = anfrage("POST", "/sprache", buf.getvalue(), {"Content-Type": "audio/wav", "Cookie": cookie})
    try: d1, d2 = json.loads(b1), json.loads(b2)
    except ValueError: d1, d2 = {}, {}
    steuer.log("EINST", "sprache", st0, bool(d1.get("fehler")), d2.get("text"), d2.get("fehler"))
    steuer.warte_auf(lambda: len(steuer.finde("display", "say_end")) > n, 12); time.sleep(0.8)


def ablauf():
    W = steuer.warte_auf
    try:
        phase("start"); steuer.BILD["art"] = "leer"
        W(lambda: steuer.finde("TON-START"), 30); time.sleep(2)
        phase("einschlafen"); W(zustand("schlaeft"), 20)
        W(lambda: steuer.finde("ANTENNE-ENDE", "Einschlafen"), 12); time.sleep(2.6)
        phase("bewegung im schlaf"); steuer.BILD["art"] = "bewegung"; W(zustand("wach"), 6); time.sleep(1)
        steuer.BILD["art"] = "leer"; W(zustand("schlaeft"), 15); time.sleep(1)
        phase("fremdes gesicht weckt"); steuer.BILD["art"] = "fremd"
        W(lambda: steuer.finde("spricht", "Wer bist du"), 20); time.sleep(1.5)
        phase("gesicht flackert"); steuer.BILD["art"] = "leer"; time.sleep(2.5)     # Kopf gedreht: Gesicht kurz weg
        steuer.BILD["art"] = "fremd"; time.sleep(4.5)
        phase("kennenlernen"); sage("Momo, ich bin Steffen."); sage("Nein.")
        n_nein = sqlite3.connect(gespraech.DB).execute("SELECT COUNT(*) FROM personen").fetchone()[0]
        steuer.log("DB nach Nein", n_nein)
        sage("Ich heiße Steffen."); sage("Ja, gerne.")
        phase("geht weg, schläft"); steuer.BILD["art"] = "leer"; W(zustand("schlaeft"), 25); time.sleep(1.5)
        phase("steffen weckt"); steuer.BILD["art"] = "steffen2"
        W(lambda: steuer.finde("spricht", "geweckt"), 25)
        W(lambda: steuer.finde("display", "say_end", ab=steuer.finde("spricht", "geweckt")[0][0]), 5); time.sleep(1.0)
        phase("streicheln"); steuer.SERIELL_EIN.put('{"t":"touch","zone":"face","gesture":"stroke","dir":"right"}'); time.sleep(2.5)
        phase("grosshirn"); sage("Momo, wie weit ist der Mond entfernt?", 12)
        phase("anmeldung")
        cookie = anmeldung_pruefen()
        phase("einstellungen")
        try: einstellungen_pruefen(cookie)
        except Exception: traceback.print_exc()
        phase("konsole recherche")
        n = len(steuer.finde("display", "say_end"))
        anfrage("POST", "/frage", json.dumps({"text": "Wann ist der nächste Vollmond?", "art": "recherche"}),
                {"Content-Type": "application/json", "Cookie": cookie})
        W(lambda: len(steuer.finde("display", "say_end")) > n, 12); time.sleep(0.8)
        phase("sperre")
        for i in range(5): anfrage("POST", "/anmelden", "nutzer=momo&passwort=falsch", {"Content-Type": "application/x-www-form-urlencoded"})
        st, _, _ = anfrage("POST", "/anmelden", "nutzer=momo&passwort=Richtig%23123", {"Content-Type": "application/x-www-form-urlencoded"})
        steuer.log("ANMELDUNG", "nach 5 Fehlversuchen, richtiges Passwort", st)
        st, kopf, _ = anfrage("GET", "/abmelden", h={"Cookie": cookie}); st2, _, _ = anfrage("GET", "/ereignisse", h={"Cookie": cookie})
        steuer.log("ANMELDUNG", "nach Abmelden", st2)
        phase("ende")
    except Exception:
        traceback.print_exc()
    finally:
        steuer.HOEREN.put(None)


threading.Thread(target=ablauf, daemon=True).start()
sys.argv = ["gespraech.py", "--port", "18080"]
try:
    gespraech.main()
except SystemExit as e:
    print("SystemExit", e)
time.sleep(0.5)
db = sqlite3.connect(gespraech.DB)
erg = {"log": steuer.LOG, "llama": server.ANFRAGEN["llama"], "ws": server.ANFRAGEN["ws"],
       "personen": db.execute("SELECT name, COUNT(*) FROM personen GROUP BY name").fetchall(),
       "suche": server.ANFRAGEN.get("suche", []), "blick": [[a, t] for _, _, a, t in momo_blick.EREIGNISSE],
       "messwerte": [json.loads(l) for l in open(gespraech.MESSWERTE)] if os.path.exists(gespraech.MESSWERTE) else []}
json.dump(erg, open(os.path.join(HIER, "ergebnis.json"), "w"), ensure_ascii=False, indent=1)
print("fertig")
