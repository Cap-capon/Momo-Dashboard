#!/usr/bin/env python3
"""Antennen hängen lassen und aufstellen."""
import os, sys, tempfile, types, json, threading, time, io, contextlib
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HIER); sys.path.insert(0, os.path.join(HIER, ".."))
os.environ["MOMO_WISSEN"] = tempfile.mkdtemp()
import antennen as A
fehler = []
def ok(b, was):
    print(("OK   " if b else "FEHLER ") + was)
    if not b: fehler.append(was)
a = A.Antennen.__new__(A.Antennen)
a.g = json.load(open(A.GESTEN)); a.ruhe = a.g["ruhe"]; a.richtung = {"l": -1, "r": 1}; a.bestaetigt = True; a.eingerichtet = False
a.da, a.bl, a.lauf, a.abbruch, a.werk, a.gehalten = ["l", "r"], threading.Lock(), threading.Lock(), threading.Event(), False, None
a.notaus, a.arm_grenze, a.ist = (lambda: False), None, tuple(a.ruhe)
geschrieben = []
a.bus = types.SimpleNamespace(schreiben=lambda *x: None, schreiben_u16=lambda sid, reg, w: geschrieben.append((sid, w)))
A.time.sleep = lambda s: None
a.halten(125, 125)
ok(a.gehalten == (125, 125) and a.ist == (125, 125), f"hängen lassen: unten (ist {a.ist})")
ok(geschrieben[-1] == (40, a._pos("l", 125)) or geschrieben[-2] == (40, a._pos("l", 125)), "Servo bekommt 125° (voller Bereich bei bestätigter Richtung)")
geschrieben.clear()
a.haltung(10, 10); a.haltung(25, 0, vorrang=True); a.wippen(0.8); r1 = a.geste("Freuen"); r2 = a.tanzschritt("Tanzen Wippen", 0, 0.5)
ok(not geschrieben and r1 is False and r2 is False, "bleiben unten: Ruhe, Lauschen, Wippen, Geste, Tanz bewegen sie nicht")
a.loslassen(); ok(a.gehalten is None and a.ist == tuple(a.ruhe), "aufstellen: zurück in die Ruhe")
# Werkzeug fürs Gehirn und Zuruf
import gespraech as g
g.E = lambda *x, **k: None
m = types.SimpleNamespace(ant=a, in_antwort=False, stimme=None)
with contextlib.redirect_stdout(io.StringIO()):
    r = g.Momo.werkzeug(m, "antennen", {"bewegung": "haengen"}); time.sleep(0.05)
ok(r.startswith("ok") and a.gehalten == g.ANT_AUS, f"Werkzeug haengen → {r}, gehalten {a.gehalten}")
with contextlib.redirect_stdout(io.StringIO()):
    r = g.Momo.werkzeug(m, "antennen", {"bewegung": "aufstellen"}); time.sleep(0.05)
ok(r.startswith("ok") and a.gehalten is None, "Werkzeug aufstellen")
w = next(x for x in g.WERKZEUGE if x["function"]["name"] == "antennen") if hasattr(g, "WERKZEUGE") else None
src = open(os.path.join(HIER, "..", "gespraech.py"), encoding="utf-8").read()
ok('"enum": ["wackeln", "haengen", "aufstellen"]' in src and "nicht starr" in src, "Werkzeug kennt haengen/aufstellen, Beschreibung: nicht starr")
ok("nicht starr" in open(os.path.join(HIER, "..", "momo_seele.md"), encoding="utf-8").read(), "Seele: Antennen beweglich (nur ergänzt)")
m2 = types.SimpleNamespace(ant=None, in_antwort=False, stimme=None)
ok(g.Momo.werkzeug(m2, "antennen", {"bewegung": "haengen"}).startswith("NICHT"), "ohne Antennen: ehrlich nicht gemacht")
# Tempo
k = a.g["gesten"]["Freuen"]["keys"]; a.ist = tuple(a.ruhe)
ok(a._anfahren(k) == k, "aus der Ruhe: Geste läuft unverändert (volles Tempo, kein Anfahren)")
a.ist = (125.0, 125.0); k2 = a._anfahren(k)
ok(k2[1][0] <= 0.35, f"aus 125° (hängt): in {k2[1][0]:.2f} s beim ersten Bild")
ok(A.ANFAHR_GRAD_S >= 350 and A.WIPPEN_MAX_GRAD * 30 >= 350, "Anfahr-/Wipp-Grenze nicht langsamer als die schnellste Geste (~350 °/s)")
print("ALLES GRÜN" if not fehler else f"{len(fehler)} FEHLER"); sys.exit(1 if fehler else 0)
