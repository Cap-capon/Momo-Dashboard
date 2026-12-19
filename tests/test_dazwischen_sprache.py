#!/usr/bin/env python3
"""Dazwischenreden Pegel- und Tonhöhen-Treffer zählen nur mit Sprache im Mikrofon (Lüfter/Servos in Momos Pausen lösten aus).
Nachbildung mit echtem Silero-Modell: Mac 09_code/inbetriebnahme (Projektdateien jetson_arbeit/sim_dazwischen.py): alt 40/40 Fehlalarme
bei Servo-/Lüfterlärm während der Antwort, neu 0/40; Einwurf erkannt 37/40 (−10 dB), 23/24 (−14 dB, Echo −12 dB)."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import dazwischen as D

F = []
def ok(b, was):
    print(("ok   " if b else "FEHL ") + was)
    if not b: F.append(was)

R, B = D.R, D.B
rng = np.random.default_rng(3)

def lauf(sprache_wert):
    """Momo spielt 0,6 s, Pause 0,6 s, wieder 0,6 s; im Mikrofon in der Pause lautes Rauschen (Servos). sprache_wert: was die
    Sprach-Erkennung je Block meldet (None = kein Modell)."""
    d = D.Dazwischen()
    d._sprache = lambda x: sprache_wert
    t0 = 10.0
    stueck = (0.2 * np.sin(2 * np.pi * 95 * np.arange(int(0.6 * 24000)) / 24000)).astype(np.float32)
    d.gespielt(stueck, t0); d.gespielt(stueck, t0 + 1.2)
    for k in range(60):                                    # Raum vorher leise
        d.block((rng.standard_normal(B) * 30).astype(np.int16).tobytes(), t0 - 2 + k * B / R, False)
    t, hit = t0, False
    while t < t0 + 1.9:
        t += B / R
        in_pause = t0 + 0.7 < t < t0 + 1.2
        x = rng.standard_normal(B) * (3000 if in_pause else 60)
        if not in_pause: x += 0.05 * 32767 * np.sin(2 * np.pi * 95 * np.arange(B) / R)
        hit = d.block(x.astype(np.int16).tobytes(), t, True) or hit
    return hit, d.grund

h, g = lauf(None)
ok(h and g.startswith("Pegel"), f"ohne Modell: wie bisher, Lärm in der Pause löst aus ({g})")
h, g = lauf(0.05)
ok(not h, "Lärm ohne Sprache: kein Treffer")
h, g = lauf(0.95)
ok(h and g.startswith("Pegel"), f"Sprache in der Pause: Treffer ({g})")
ok(D.VAD_PEGEL == 0.5, "Grenze 0,5 wie beim Satz-Erkennen")
# Zählstand des alten Erkenners wird verworfen (gespraech.unterbrechen_laden)
import json, re, tempfile, types
src = open(os.path.join(os.path.dirname(D.__file__), "gespraech.py"), encoding="utf-8").read()
i, j = src.index("def unterbrechen_laden("), src.index("def waerme_takt(")
with tempfile.TemporaryDirectory() as tmp:
    datei = os.path.join(tmp, "dazwischen.json")
    ns = {"json": json, "os": os, "time": __import__("time"), "DAZWISCHEN_DATEI": datei, "DAZW_ERKENNER": "sprache2", "UNTERBRECHEN_DATEI": os.path.join(tmp, "u.json")}
    exec(src[i:j], ns)
    json.dump({"modus": "messen", "antworten": 12, "treffer": 4}, open(datei, "w"))
    d = ns["unterbrechen_laden"](datei)
    ok(d["antworten"] == 0 and d["treffer"] == 0 and d["erkenner"] == "sprache2", "alter Zählstand (ohne Erkenner) verworfen")
    d["antworten"] = 5; ns["unterbrechen_merken"](d, datei)
    d2 = ns["unterbrechen_laden"](datei)
    ok(d2["antworten"] == 5, "neuer Zählstand übersteht Neustart")
    u = ns["unterbrechen_laden"](ns["UNTERBRECHEN_DATEI"])
    ok("erkenner" not in u, "Unterbrechen mit „Momo“ unberührt")
print("\n" + ("ALLES GRÜN" if not F else f"{len(F)} FEHLER")); sys.exit(1 if F else 0)
