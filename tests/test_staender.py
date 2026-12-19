#!/usr/bin/env python3
"""Schalter „Im Ständer“: Arme auch bei stromlosen Beinen, ein/aus, übersteht Neustart."""
import os, sys, tempfile, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["MOMO_WISSEN"] = tempfile.mkdtemp()
import einstellungen, gesten_dirigent as GD, koerpergefuehl as K
fehler = []
def ok(b, was):
    print(("OK   " if b else "FEHLER ") + was)
    if not b: fehler.append(was)
t = [100.0]
Z = {"mode": "torque_off", "_t": 100.0}
lz = GD.Laufzustand(Z, uhr=lambda: t[0])
GD.IM_STAENDER[0] = False
ok(not lz.steht(), "aus: stromlose Beine = Arme gesperrt (wie bisher)")
GD.IM_STAENDER[0] = True
ok(lz.steht(), "an: stromlose Beine = Arme frei")
Z["fall"] = True; ok(not lz.steht(), "an, aber Sturz: gesperrt"); Z["fall"] = False
Z["stop"] = True; ok(not lz.steht(), "an, aber Not-Aus: gesperrt"); Z["stop"] = False
t[0] = 102.0; ok(lz.steht() == GD.ARME_OHNE_RUECKENMARK, "an, Zustand veraltet: gesperrt"); t[0] = 100.0
Z["mode"] = "walk"; ok(not lz.steht(), "an, Beine laufen: kein Stand"); Z["mode"] = "torque_off"
# speichern und nach „Neustart“ wieder lesen
ok(einstellungen.setzen({"im_staender": True}) in ("", None), "speichern")
d = json.load(open(einstellungen.DATEI)); ok(d.get("im_staender") is True, "steht in einstellungen.json")
ok(einstellungen.wert("im_staender", False) is True, "nach Neustart wieder an")
einstellungen.setzen({"im_staender": False}); ok(einstellungen.wert("im_staender", False) is False, "ausschalten gespeichert")
# Lage für das Gehirn
GD.IM_STAENDER[0] = True
s = K.zustand_text(None, None, {"mode": "torque_off", "_t": 0.0}, None, jetzt=0.0)
ok("Ständer" in s, "Lage: er weiß, dass er im Ständer hängt")
GD.IM_STAENDER[0] = False
ok("hängst im Ständer" not in K.zustand_text(None, None, {"mode": "torque_off", "_t": 0.0}, None, jetzt=0.0), "Lage ohne Schalter unverändert")
print("ALLES GRÜN" if not fehler else f"{len(fehler)} FEHLER"); sys.exit(1 if fehler else 0)
