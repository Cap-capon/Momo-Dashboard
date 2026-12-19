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
check("mit Eigenlärm: gefiltert verstanden", t.startswith("Hallo Momo") and aufrufe == [roh, gef] and h.LETZTE.get("gefiltert") == "Eigenlärm", (t, h.LETZTE))
def anfrage2(pcm, sprache, **k):
    h.LETZTE.clear(); h.LETZTE.update(text="x", logprob=-1.2, verworfen="unsicher (logprob -1.20)"); return ""
h._anfrage = anfrage2
check("gefiltert weiter unsicher: bleibt verworfen", h.erkennen(roh) == "" and h.LETZTE.get("verworfen", "").startswith("unsicher"))
print("ALLES GRÜN" if not f else f"{f} FEHLER"); sys.exit(1 if f else 0)
