"""Floskel nur, wenn das Gehirn wirklich auf sich warten lässt, und beim Nachsehen mit Thema."""
import os, sys, threading, time, types
from unittest.mock import MagicMock
for n in ("cv2", "onnxruntime", "soundfile", "serial"):
    try: __import__(n)
    except ImportError: sys.modules[n] = MagicMock()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gespraech as g
fehler = 0
def check(name, ok, info=""):
    global fehler; fehler += not ok; print(("ok    " if ok else "FEHLT ") + name, "" if ok else info)

for text, soll in [("Momo, wie macht man eigentlich Sülze?", "Sülze"), ("Wie hoch ist der Brocken?", "Brocken"), ("Was ist das?", None),
                   ("Was weißt du über Steffen?", None), ("Kannst du mal nachschauen, Momo?", None), ("Wann fährt der letzte Zug nach Magdeburg?", "Magdeburg")]:
    check(f"Thema: {text}", g.thema_aus(text, ["Steffen", None]) == soll, g.thema_aus(text, ["Steffen", None]))
check("Nachsehen nennt das Thema", g.nachschau_satz("Wie macht man Sülze?", True) == "Sülze? Moment, ich schau mal nach.")
check("ohne Thema der alte Satz", g.nachschau_satz("Was ist das?", False) == "Moment, da denk ich mal genauer nach.")

g.FLOSKEL_NACH = 0.15
def lauf(satz_nach):
    raus = []
    m = types.SimpleNamespace(aktiv=0.0, letzte=0.0, spricht=threading.Event(), in_hoere=1, satz_t=0.0, stimme=types.SimpleNamespace(sag=lambda s, e=None: raus.append(s)))
    g.Momo.floskel_planen(m, "Wie hoch ist der Brocken?")
    if satz_nach is not None: time.sleep(satz_nach); m.satz_t = time.monotonic()
    time.sleep(0.3); return raus
check("Antwort schon da, Stimme rechnet noch: keine Floskel", lauf(0.05) == [])
r = lauf(None); check("Gehirn braucht lange: genau eine Floskel", len(r) == 1 and r[0] in g.FLOSKEL_FRAGE, r)
g.filmt_wohl = lambda m: True
def film(seit):
    n = []
    m = types.SimpleNamespace(ruhe_bis=0, dialog=None, spricht=threading.Event(), denkt=threading.Lock(), gespraechspartner="Steffen", antworten=lambda *a, **k: n.append(1))
    g.hoer.spricht_jemand = lambda ruhe=0.5: seit < ruhe
    g.Momo.filmen_reagieren(m); time.sleep(0.05); return len(n)
check("Gefilmt: redet jemand, wartet die Bemerkung; bei Ruhe kommt sie", (film(1.0), film(20.0)) == (0, 1), (film(1.0), film(20.0)))
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(bool(fehler))
