"""Eigenlärm: unsicherer Satz wird bei Servo-/Lüfterlärm gefiltert noch einmal gehört."""
import os, sys, types
from unittest.mock import MagicMock
for n in ("cv2", "onnxruntime", "soundfile", "serial"):
    try: __import__(n)
    except ImportError: sys.modules[n] = MagicMock()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sprachbefehl_test as h
f = 0
def check(n, ok, i=""):
    global f; f += not ok; print(("ok    " if ok else "FEHLT ") + n, "" if ok else i)
roh, gef = b"\x01" * 32000, b"\x02" * 32000
aufrufe = []
def anfrage(pcm, sprache, **k):
    aufrufe.append(pcm); h.LETZTE.clear()
    if pcm == gef: h.LETZTE.update(text="Hallo Momo, wie geht's?", logprob=-0.5); return "Hallo Momo, wie geht's?"
    h.LETZTE.update(text="Halo mo wi", logprob=-1.43, verworfen="unsicher (logprob -1.43)"); return ""
h._anfrage = anfrage; h.entrauschen = lambda p, immer=False: gef if immer else p; h.MEHRSPRACHIG = False; h.AKTIV = "de"
h.EIGENLAERM = lambda: False
check("ohne Eigenlärm: bleibt verworfen, kein zweiter Durchgang", h.erkennen(roh) == "" and aufrufe == [roh], aufrufe)
aufrufe.clear(); h.EIGENLAERM = lambda: True
t = h.erkennen(roh)
check("mit Eigenlärm: gleich gefiltert verstanden, nur EIN Durchgang (19.12.2026)", t.startswith("Hallo Momo") and aufrufe == [gef] and h.LETZTE.get("gefiltert") == "Eigenlärm", (t, aufrufe, h.LETZTE))
# gefiltert unsicher, ungefiltert klar: zweiter Versuch ungefiltert
def anfrage3(pcm, sprache, **k):
    aufrufe.append(pcm); h.LETZTE.clear()
    if pcm == roh: h.LETZTE.update(text="Komm her.", logprob=-0.3); return "Komm her."
    h.LETZTE.update(text="Kom", logprob=-1.3, verworfen="unsicher (logprob -1.30)"); return ""
h._anfrage = anfrage3; aufrufe.clear()
t = h.erkennen(roh)
check("gefiltert unsicher → ungefiltert verstanden", t == "Komm her." and aufrufe == [gef, roh] and "gefiltert" not in h.LETZTE, (t, aufrufe, h.LETZTE))
# alter Weg abschaltbar
h.GEFILTERT_ZUERST = False; h._anfrage = anfrage; aufrufe.clear()
t = h.erkennen(roh)
check("Schalter aus: alter Weg (erst roh, dann gefiltert)", t.startswith("Hallo Momo") and aufrufe == [roh, gef], aufrufe)
h.GEFILTERT_ZUERST = True
# Fremdsprachen-Durchgang nicht bei Schleife
zw = []
h.MEHRSPRACHIG = True; h._zweitsprache = lambda *a, **k: (zw.append(1), ("", "de"))[1]
def schleife(pcm, sprache, **k):
    h.LETZTE.clear(); h.LETZTE.update(text="kết quả " * 9, logprob=-0.4, verworfen="Wiederholungs-Schleife"); return ""
h._anfrage = schleife; h.EIGENLAERM = lambda: False
check("Schleife: kein Fremdsprachen-Durchgang", h.erkennen(roh) == "" and not zw, zw)
h._anfrage = anfrage
h.erkennen(roh)
check("unsicher: Fremdsprachen-Durchgang wie bisher", zw == [1], zw)
h.MEHRSPRACHIG = False
check("„Beide armen hin.“ / „Komm nicht so.“ sehen deutsch aus", h.fremd_verdacht("Beide armen hin.") is None and h.fremd_verdacht("Komm nicht so.") is None)
check("englischer Satz bleibt verdächtig", h.fremd_verdacht("What are you doing now?") == "?")
# „spricht jemand“: erst nach 3 Blöcken am Stück
class V:
    def __init__(s, w): s.w = list(w)
    def fenster(s, b): return s.w.pop(0)
import types as _t
h.JETZT.update(t=-1e9, n=0, vad=V([0.9, 0.1, 0.9, 0.9, 0.1]))
sys.modules.setdefault("vad", _t.SimpleNamespace(_S=object()))
import vad as _vad
if getattr(_vad, "_S", None) is None: _vad._S = object()
for _ in range(5): h.jetzt_pruefen(b"\0" * 1024, False)
check("einzelne Lüfter-Blöcke: niemand spricht", not h.spricht_jemand(0.5), h.JETZT)
h.JETZT.update(vad=V([0.9, 0.9, 0.9]))
for _ in range(3): h.jetzt_pruefen(b"\0" * 1024, False)
check("Sprache am Stück: jemand spricht", h.spricht_jemand(0.5), h.JETZT)
def anfrage2(pcm, sprache, **k):
    h.LETZTE.clear(); h.LETZTE.update(text="x", logprob=-1.2, verworfen="unsicher (logprob -1.20)"); return ""
h._anfrage = anfrage2
check("gefiltert weiter unsicher: bleibt verworfen", h.erkennen(roh) == "" and h.LETZTE.get("verworfen", "").startswith("unsicher"))
print("ALLES GRÜN" if not f else f"{f} FEHLER"); sys.exit(1 if f else 0)
