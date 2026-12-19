#!/usr/bin/env python3
"""Live-Anzeige der Gelenke (gelenke_live.py) und Knopf „Arme in Grundstellung“ ohne echten Momo.

Aufruf (Ordner 09_code/inbetriebnahme):  python3 tests/test_gelenke_live.py
"""
import json, os, sys, tempfile, types

HIER = os.path.dirname(os.path.abspath(__file__))
IB = os.path.dirname(HIER)
sys.path[:0] = [IB]

import arme as A                 # noqa: E402
import bewegung_werkstatt as BW  # noqa: E402
import gelenke as G              # noqa: E402
import gelenke_live as GL        # noqa: E402
import hals as H                 # noqa: E402

FEHLER = []


def check(name, ok, info=""):
    print(("  ok    " if ok else "  FEHLT ") + name + ("" if ok else f"\n        {info}"))
    if not ok: FEHLER.append(name)


tmp = tempfile.mkdtemp()
datei = os.path.join(tmp, "g.json")
json.dump({"art": G.ART, "gelenke": {"left_knee": {"richtung": -1, "versatz_grad": 10.0}}}, open(datei, "w"))
A.GELENKE_DATEI = datei

fragen = []
class W:
    def _frage(self, m, s=2.0):
        fragen.append(m)
        return {"ok": True, "servo_grad": {"left_knee": -70.0, "right_knee": 80.0}, "temp": {"left_knee": 31}, "strom": True}
BW._W[:] = [W()]
H.AKTIV = types.SimpleNamespace(an=True, ist={n: 1.234 for n in G.HALS})
A.AKTIV = types.SimpleNamespace(an=False, ist={n: -44.96 for n in A.ARME}, ziel={n: -45.0 for n in A.ARME})

print("Live-Anzeige")
GL._BEINE["t"] = 0.0
s = GL.stand({"mode": "stand"})
g = {x["name"]: x for x in s["gruppen"]}
knie = next(j for j in g["Beine"]["gelenke"] if j["name"] == "left_knee")
check("Beine in Gelenkgrad (richtung · servo − versatz)", knie["grad"] == 60.0 and knie["titel"] == "Knie links" and knie["temp"] == 31, knie)
check("Beine: Strom aus der Antwort", g["Beine"]["strom"] is True)
check("Kopf aus hals.AKTIV, gerundet", all(j["grad"] == 1.2 for j in g["Kopf"]["gelenke"]) and g["Kopf"]["strom"] is True)
check("Arme mit Ist und Soll, stromlos erkannt", g["Arme"]["strom"] is False and g["Arme"]["gelenke"][2]["grad"] == -45.0 and g["Arme"]["gelenke"][2]["ziel"] == -45.0)
GL.stand({"mode": "stand"})
check("höchstens einmal je Sekunde gelesen", len(fragen) == 1, fragen)
GL._BEINE["t"] = 0.0; fragen.clear()
GL.stand({"mode": "walk"})
check("beim Laufen keine Lesung am Rückenmark", fragen == [] and GL._BEINE["grund"] == "beim Laufen nicht gelesen")

print("Arme in Grundstellung")
w = BW.BewegungWerkstatt(lambda: None)
A.AKTIV = None
check("ohne Arme abgelehnt", w.a_arme({})["ok"] is False)
gerufen = []
A.AKTIV = types.SimpleNamespace(werk=True, eingerichtet=True, starten=lambda: True, ruhe=lambda: gerufen.append(1))
check("Arme noch im Einrichten ohne laufende Einrichtung: abgelehnt, nichts bewegt", w.a_arme({})["ok"] is False and not gerufen)
A.AKTIV.werk = False
check("sonst: einschalten und Grundstellung", w.a_arme({})["ok"] is True and gerufen == [1])
check("Grundstellung Ellbogen 45° gebeugt", A.RUHE["arm_l_3"] == -45.0 and A.RUHE["arm_r_3"] == -45.0)

print("Einrichtung abgeschlossen (17.12.)")
import gelenke_werkstatt as GW
beendet = []
st = types.SimpleNamespace(beenden=lambda: beendet.append(1), _melden=lambda t: None)
alle = [n for w_ in GW.BEREICHE.values() for n in w_[1]]
voll = {"gelenke": {n: {"geprueft": {s: True for s in G.SCHRITTE}} for n in alle}}
check("alle Gelenke geprüft: Einrichtung endet von selbst", GW.Werkstatt._abschluss(st, voll) is True and beendet == [1])
halb = {"gelenke": dict(voll["gelenke"], **{alle[0]: {"geprueft": {}}})}
beendet.clear()
check("ein Gelenk offen: Einrichtung läuft weiter", GW.Werkstatt._abschluss(st, halb) is False and not beendet)
GW._W[:] = [types.SimpleNamespace(laeuft=True, beenden=lambda: (beendet.append("w"), setattr(A.AKTIV, "werk", False)))]
A.AKTIV = types.SimpleNamespace(werk=True, eingerichtet=True, starten=lambda: True, ruhe=lambda: gerufen.append(2))
check("Arme-Knopf während der Einrichtung: beendet sie und fährt in die Grundstellung", w.a_arme({})["ok"] is True and "w" in beendet and gerufen[-1] == 2)
GW._W.clear()

print("Controller: LT/RT heben die Arme wie im Studio, RB doppelt = beide hoch (17.12.)")
import controller as C
class Ev:
    def __init__(s, n): s.n = n
    def is_set(s): s.n -= 1; return s.n >= 0
gesetzt = []
A.AKTIV = types.SimpleNamespace(an=True, werk=False, ablauf_laeuft=lambda: False, ziel_setzen=lambda z, flink=False: gesetzt.append((z, flink)), ruhe=lambda: gesetzt.append("ruhe"))
ach = [0.0] * 8; ach[C.ACHSEN_NR["LT"]] = 1.0; ach[C.ACHSEN_NR["RT"]] = -1.0
C.STAND.update(achsen=ach, zug_bewegt=True); C.einstellen({})
C._arme_lauf(Ev(1))
z, fl = gesetzt[-1]
check("LT ganz gedrückt: linker Arm ganz hoch, rechter bleibt in Ruhe, flink", fl and z["arm_l_1"] == -120.0 and z["arm_l_3"] == -15.0 and z["arm_r_1"] == A.RUHE["arm_r_1"], z)
ach[C.ACHSEN_NR["LT"]] = -1.0; C.STAND.update(achsen=ach)
gesetzt.clear(); C._arme_lauf(Ev(1))
check("losgelassen ohne vorheriges Heben: nichts", gesetzt == [], gesetzt)
ach[C.ACHSEN_NR["LT"]] = 0.0; ach[C.ACHSEN_NR["RT"]] = 0.0; C.STAND.update(achsen=ach)
gesetzt.clear(); C._arme_lauf(Ev(1))
z, _ = gesetzt[-1]
check("beide halb gedrückt: beide Arme halb hoch", abs(z["arm_l_1"] + 60) < 1e-9 and abs(z["arm_r_1"] + 60) < 1e-9, z)
gest = []; C.GESTIK = lambda n: gest.append(n) or (True, None); C.LAUFEN = None
C._RB[0] = 0.0; C.ausloesen("RB"); C.ausloesen("RB"); import time as _t; _t.sleep(0.2)
check("RB zweimal schnell: Winken rechts, dann Arme hoch", gest == ["Winken rechts", "Arme hoch"], gest)

print("\nALLES GRÜN" if not FEHLER else f"\n{len(FEHLER)} FEHLT: " + "; ".join(FEHLER))
sys.exit(1 if FEHLER else 0)
