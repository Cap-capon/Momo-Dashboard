"""Mehrere Menschen gleichzeitig (leute.py): python3 tests/test_leute.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from leute import Leute, satz
fehler = 0
def check(n, ok, info=""):
    global fehler; fehler += not ok; print(("✓ " if ok else "✗ ") + n, "" if ok else info)
A, B, C = (0.1, 0.3, 0.12, 0.16), (0.45, 0.3, 0.12, 0.16), (0.8, 0.3, 0.05, 0.07)
def lauf(l, t, faces, wer, haupt=0, haupt_name="Steffen", n=12):
    neu = []
    for _ in range(n):
        t += 0.25; l.takt(faces, t, haupt, haupt_name); s = l.faellig(t)
        if s: neu.append(l.merkmal(s, wer(s), t))
    return t, [x for x in neu if x]
l = Leute(); wer = lambda s: "Ben" if s["x"] < 0.7 else "fremd"
t, neu = lauf(l, 100.0, [A, B, C], wer, n=30)
namen = [x["name"] for x in l.liste()]
check("drei Gesichter, jedes mit eigenem Namen; kleines fremdes bleibt offen", namen == ["Steffen", "Ben", None], namen)
check("Neuer Name wird genau einmal gemeldet", neu == ["Ben"], neu)
a = l.andere(t); check("andere: Name und unklar getrennt", a["namen"] == ["Ben"] and a["unklar"] == 1 and a["fremd"] == 0, a)
l.takt([B, A], t + 0.1, 1, "Steffen")
check("Reihenfolge der Funde egal: Namen bleiben am Platz", [x["name"] for x in l.liste()][:2] == ["Steffen", "Ben"], l.liste())
l.takt([A], t + 3, 0, "Steffen"); check("Wer weg ist, verschwindet aus der Liste", len(l.liste()) == 1 and l.andere(t) is None, l.liste())
l = Leute(); t, neu = lauf(l, 0.0, [A, B], lambda s: "Steffen", n=30)
check("Derselbe Name nie zweimal im Bild", [x["name"] for x in l.liste()] == ["Steffen", None] and not neu, l.liste())
l = Leute(); folge = iter(["Ben", "Mia"] * 50); t, neu = lauf(l, 0.0, [A, B], lambda s: next(folge), n=30)
check("Wechselnde Urteile ergeben keinen Namen", not neu, neu)
l = Leute(); t, _ = lauf(l, 0.0, [A, B], lambda s: "fremd", n=30)
check("Großes fremdes Gesicht: unbekannt", l.andere(t)["fremd"] == 1, l.andere(t))
l.takt([B], t + .1, 0, "Mia"); l.takt([B], t + .2, 0, "Mia"); l.takt([], t + .3)
check("Keine Gesichter: kein Fehler", True)
check("Satz: Zahl und Namen", satz({"namen": ["Ben"], "fremd": 1, "unklar": 0}) == " Du siehst 3 Menschen gleichzeitig. Außerdem im Bild: Ben, jemand, den du nicht kennst.", satz({"namen": ["Ben"], "fremd": 1, "unklar": 0}))
check("Satz: allein bleibt leer", satz(None, 1) == "" and "nur ein Gesicht" in satz(None, 2))
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(bool(fehler))
