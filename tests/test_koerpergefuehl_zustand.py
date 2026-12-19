"""Was ist an, was ist aus."""
import os, sys, types, time
from unittest.mock import MagicMock
for n in ("cv2", "onnxruntime", "soundfile", "serial"):
    try: __import__(n)
    except ImportError: sys.modules[n] = MagicMock()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import koerpergefuehl as K
f = 0
def check(n, ok, i=""):
    global f; f += not ok; print(("ok    " if ok else "FEHLT ") + n, "" if ok else i)
arme = types.SimpleNamespace(da=list(range(10)), an=True, werk=False, eingerichtet=True)
hals = types.SimpleNamespace(da=[1, 2, 3, 4], an=False, werk=False, eingerichtet=True)
t = K.zustand_text(hals, arme, {"mode": "torque_off", "_t": 100.0}, None, 100.5)
check("Arme mit Kraft", "Arme: Servos unter Strom, mit Kraft (10" in t, t)
check("Hals ohne Kraft", "Hals und Kopf: dran, 4 Servos antworten, gerade ohne Kraft" in t, t)
check("Beine stromlos", "Beine: ohne Kraft" in t, t)
check("weiß: zwei Arme", "zwei Arme mit Greifern" in t)
t = K.zustand_text(hals, None, None, types.SimpleNamespace(bereich="arme"), 0)
check("Arme fehlen / Assistent scharf / Pi still", "Arme: nicht gefunden" in t and "scharf geschaltet (Bereich Arme)" in t and "meldet sich gerade nicht" in t, t)
arme.werk = True; check("beim Einrichten", "werden gerade im Dashboard eingerichtet" in K.zustand_text(hals, arme))
print("ALLES GRÜN" if not f else f"{f} FEHLER"); sys.exit(1 if f else 0)
