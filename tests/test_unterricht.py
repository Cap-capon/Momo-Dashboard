#!/usr/bin/env python3
"""Unterricht: Niveau wächst mit, eigene Sätze sind keine Fehlversuche, schnelleres Hören. Nachgebildetes Gehirn.
Aufruf: python3 tests/test_unterricht.py"""
import contextlib, functools, io, json, os, sys, tempfile, threading, time, types
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HIER))
for n in ("serial", "cv2", "onnxruntime", "soundfile"):
    try: __import__(n)
    except ImportError: sys.modules[n] = types.ModuleType(n)
T = tempfile.mkdtemp(); os.environ.update(MOMO_WISSEN=T, MOMO_NETZ_DB=T + "/n.db", MOMO_NETZ_AUSKUNFT="0", MOMO_ORTE=T + "/o.json", MOMO_SICHERUNGEN=T)
import sprachbefehl_test as H, unterricht as U
with contextlib.redirect_stdout(io.StringIO()): import gespraech as g
FEHLT = []


def check(name, ok, detail=""):
    print(("  ok    " if ok else "  FEHLT ") + name + ("" if ok else f"\n        {str(detail)[:700]}"))
    if not ok: FEHLT.append(name)


class Stimme:
    vi = None
    def __init__(s): s.rede_sprache, s.lehr_tempo, s.raus = "de", 1.0, []
    def sprich(s, saetze, *a): s.raus.append((s.rede_sprache, s.lehr_tempo, " ".join(saetze)))


class Antwort:
    def __init__(s, t): s.t = t
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def read(s): return json.dumps({"choices": [{"message": {"content": s.t}}], "usage": {}}).encode()


ANFRAGEN, ANTWORTEN = [], []
g.fern_gehirn = lambda *a, **k: {"NAME": "x", "MODELL": "y"}
g._fern_anfrage = lambda q, body, timeout=8: (ANFRAGEN.append(body), Antwort(ANTWORTEN.pop(0) if ANTWORTEN else "Gut. <en>Hello</en>\n[neu: ]"))[1]
g.UNTERRICHT_AN = True; g.SEHEN = types.SimpleNamespace(SICHT={"person": "Steffen", "gesicht": True})


def momo(stand=None):
    ANFRAGEN.clear(); ANTWORTEN.clear(); H.AKTIV, H.ZIEL = "de", ""; H.LETZTE.clear()
    g.LERNSTAND = U.Lernstand(os.path.join(tempfile.mkdtemp(), "l.json"))
    for k, v in (stand or {}).items(): g.LERNSTAND.setzen("Steffen", "en", **{k: v})
    m = types.SimpleNamespace(gast=False, lektion=None, dialog=None, stimme=Stimme(), denkt=threading.Lock(), g=types.SimpleNamespace(zeige=lambda *a, **k: None), erlebnis=lambda *a, **k: False,
                              spricht=None, _auftakt=None, nur_text=lambda: False, stimme_satz=("Steffen", time.time()), stimme_person=("Steffen", .9, time.time()), kann_vi=lambda: True,
                              rede_sprache="de", sprache_fest=False, in_antwort=False, bockig_seit=None, gesagt=[])
    m.sprechen = lambda t, **k: m.gesagt.append(t)
    for n in dir(g.Momo):
        if n.startswith(("lektion", "lern_", "wdh_")) or n == "unterrichten": setattr(m, n, functools.partial(getattr(g.Momo, n), m))
    return m


def sag(m, text, sprache="de"):
    H.LETZTE.clear(); H.LETZTE.update(sprache=sprache)
    with contextlib.redirect_stdout(io.StringIO()): m.unterrichten(text)
    return m.lektion and m.lektion["niveau"]


print("Die Stunde von 19:05 noch einmal")
m = momo(); sag(m, "Sollen wir Englisch lernen?"); n1 = sag(m, "Nee, das bist du.")
check("unklare Antwort aufs Niveau: Momo rät nicht Anfänger, er lässt erzählen", n1 is None and "Erzähl mir etwas auf Englisch" in m.gesagt[-1], (n1, m.gesagt))
check("danach: gar nichts → Anfänger, Stunde beginnt", sag(m, "Gar nichts.") == "anfaenger" and "Die Stunde beginnt" in ANFRAGEN[-1]["messages"][-1]["content"])
check("„Ich kann das ein bisschen“: erst die Probe, Stufe bleibt", sag(m, "Ich kann das, glaube ich, ein bisschen.") == "anfaenger" and m.lektion["pruefung"]["ziel"] == "mittel")
def frage(t="What do you like to do?"): ANTWORTEN.append(f"Schön. <en>{t}</en>\n[neu: ]")
def stunde(niveau="anfaenger"): m = momo({"niveau": niveau}); sag(m, "Lass uns Englisch lernen"); return m
m = stunde(); H.ZIEL = "I"
check("„Hi, Momo.“ und Nachsprechen lösen keine Probe aus", sag(m, "Hi, Momo.", "en") == "anfaenger" and (setattr(H, "ZIEL", "How are you?"), sag(m, "How are you?", "en"))[1] == "anfaenger" and not m.lektion.get("pruefung")); H.ZIEL = "I"
print("Probe vor dem Aufstieg")
frage("What did you do today?"); n = sag(m, "I am Stephen. Can you speak English to me?", "en"); a = ANFRAGEN[-1]["messages"]
check("ganzer eigener Satz: Stufe bleibt, zwei Fragen auf der höheren Stufe", n == "anfaenger" and m.lektion["pruefung"]["von"] == 2 and "Fortgeschritten" in a[0]["content"] and "Kurze Probe, Frage 1" in a[-1]["content"], a[-1])
check("er sagt an, dass er kurz testet; kein Übungswort zum Nachsprechen", U.PROBE_START in [x[2] for x in m.stimme.raus] and H.ZIEL == "" and g.LERNSTAND.holen("Steffen", "en")["niveau"] == "anfaenger", m.stimme.raus)
ANTWORTEN.append("ja"); frage("Why do you build robots?"); n = sag(m, "Today I was working on my robot Momo", "en")
check("erste Antwort gut: zweite Frage, noch kein Aufstieg", n == "anfaenger" and "Frage 2" in ANFRAGEN[-1]["messages"][-1]["content"], m.lektion)
ANTWORTEN.append("ja"); frage(); n = sag(m, "Because I think robots are great for kids", "en")
check("beide gut: zwei Stufen auf einmal, Tempo normal, gespeichert, angesagt", n == "fortgeschritten" and m.lektion["tempo"] == 1.0 and g.LERNSTAND.holen("Steffen", "en")["niveau"] == n and not m.lektion["pruefung"]
      and "Geschafft! Ab jetzt unterhalten wir uns auf Englisch." in [x[2] for x in m.stimme.raus], m.stimme.raus)
sag(m, "Yes of course", "en"); check("die Ansage kommt nur einmal", len([x for x in m.stimme.raus if "Geschafft" in x[2]]) == 1)
def probe(a1, u1="ja", a2=None, u2="ja", sp="en"):
    m = stunde(); frage(); sag(m, "I am Stephen. Can you speak English to me?", "en")
    ANTWORTEN.append(u1) if len(a1.split()) >= 3 and sp == "en" else None; frage(); n = sag(m, a1, sp)
    if a2: ANTWORTEN.append(u2); frage(); n = sag(m, a2, "en")
    return n, m
n, m = probe("Das weiß ich nicht", sp="de")
check("Antwort auf Deutsch: bleibt Anfänger, freundlich, ohne Tadel", n == "anfaenger" and not m.lektion["pruefung"] and U.PROBE_NOCH_NICHT in [x[2] for x in m.stimme.raus] and "Anfänger" in ANFRAGEN[-1]["messages"][0]["content"], m.stimme.raus)
check("danach nicht gleich wieder eine Probe", sag(m, "My brother has a red car outside", "en") == "anfaenger" and not m.lektion["pruefung"])
sag(m, "Das ist zu einfach"); check("auf Wunsch aber sofort", m.lektion["pruefung"] and m.lektion["pruefung"]["ziel"] == "mittel")
n, m = probe("The green banana is never working on sunday", "nein"); check("viele Wörter, aber passt nicht zur Frage: nicht bestanden", n == "anfaenger" and not m.lektion["pruefung"])
n, m = probe("I like robots", "ja", "I play with my robot every single day"); check("nur kurze Sätze: eine Stufe statt zwei", n == "mittel", n)
n, m = probe("What do you like to do?"); check("nur die Frage nachgesprochen: nicht bestanden", n == "anfaenger")
n, m = probe("I don't understand that question", "ja"); check("„I don't understand“ stuft nicht hoch und nicht zurück", n == "anfaenger")
print("Regeln")
m = stunde("fortgeschritten"); ANTWORTEN += ["That's amazing, Steffen! <en>What kind of robot is it?</en> Das ist gut.\n[neu: ]"]
e1 = sag(m, "I have been building a robot for many months and it is finally about to walk", "en")
check("Muttersprache nie von allein (Momo verbessert weiter)", e1 == "fortgeschritten" and not m.lektion.get("pruefung"), e1)
check("Englisch ohne Marke spricht die englische Stimme, Deutsch die deutsche", [x[0] for x in m.stimme.raus[-3:]] == ["en", "en", "de"], m.stimme.raus)
check("„zu schwer“ geht sofort eine Stufe zurück", sag(m, "Das ist zu schwer") == "mittel")
m = stunde(); sag(m, "I am tired", "en"); check("ein kurzer Satz reicht nicht", not m.lektion.get("pruefung")); frage(); sag(m, "I like dogs", "en")
check("zwei kurze eigene Sätze: Probe mit einer Frage", m.lektion["pruefung"] and m.lektion["pruefung"]["von"] == 1)
ANTWORTEN.append("ja"); check("eine gute Antwort genügt für Grundkenntnisse", sag(m, "I like my dog", "en") == "mittel")
check("Deutsch zwischendurch stuft nicht zurück", sag(m, "Was heißt das auf Deutsch?") == "mittel")
check("[neu: …] wird nie gesprochen", not any("neu:" in x[2] for x in m.stimme.raus), m.stimme.raus)
m = momo({"niveau": "anfaenger"}); g.LERNSTAND.gelernt("Steffen", "en", ["hello = hallo", "hi = hallo"]); sag(m, "Lass uns Englisch lernen"); w0 = list(m.lektion["wdh"]); sag(m, "I already know these words, can we talk?", "en")
check("mitten im Wörter-Wiederholen: Probe statt weiterer Wörter", w0 and m.lektion["pruefung"] and not m.lektion["wdh"], w0)
check("beim Deutschlernen und auf Spanisch geht es auch", U.niveau_neu("anfaenger", "", U.eigene_worte("Me llamo Steffen y trabajo con robots", "es", "Hola", "es")) == "mittel")
m.spricht = types.SimpleNamespace(is_set=lambda: False); m.regt = lambda *a: None; m.bereit = threading.Event(); m.bereit.set(); m.ruhe_bis = m.frisch_wach = 0; m.gegruesst = {}; v = len(m.gesagt)
g.Momo.begegnung(m, "Steffen"); check("keine neue Begrüßung mitten im Unterricht", len(m.gesagt) == v)
print("Hören")
rufe = []


class Netz:
    def __init__(s, t, lp=-0.1): s.t, s.lp = t, lp
    def __enter__(s): return s
    def __exit__(s, *a): return False
    def read(s): return json.dumps({"text": s.t, "segments": [{"avg_logprob": s.lp, "no_speech_prob": 0.01, "text": s.t}]}).encode()


def netz(texte):
    rufe.clear(); t = list(texte)
    def auf(req, timeout=0): rufe.append(b'audio_ctx"\r\n\r\n768' in req.data); return Netz(*t.pop(0))
    H.urllib.request.urlopen = auf


alt = H.urllib.request.urlopen; pcm = b"\x10\x00" * 16000 * 2
try:
    H.AKTIV, H.ZIEL = "de", ""; netz([("Ich mag Roboter.",)]); t = H.erkennen(pcm); check("Deutsch: ein Durchgang mit kleinem Fenster", t == "Ich mag Roboter." and rufe == [True], (t, rufe))
    netz([("Nein. Nein. Nein. Nein.",), ("Nein.",)]); t = H.erkennen(pcm); check("verfangen: noch einmal mit vollem Fenster", t == "Nein." and rufe == [True, False], (t, rufe))
    H.AKTIV, H.ZIEL = "en", "Hello"; netz([("Hello.",)]); t = H.erkennen(pcm); check("Übungswort klar getroffen: ein Durchgang", t == "Hello." and len(rufe) == 1 and H.LETZTE["sprache"] == "en", (t, rufe))
    netz([("Hello.", -0.7), ("Das war ich nicht.", -0.1)]); t = H.erkennen(pcm); check("unsicher: weiter mit Vergleich", len(rufe) == 2 and t, (t, rufe))
finally: H.urllib.request.urlopen = alt
print("\n" + ("ALLES GRÜN" if not FEHLT else f"{len(FEHLT)} FEHLT")); sys.exit(1 if FEHLT else 0)
