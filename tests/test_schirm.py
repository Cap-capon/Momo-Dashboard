"""Fenster oder Fernseher (schirm.py): python3 tests/test_schirm.py"""
import os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import numpy as np
from schirm import Pruefer, aehnlich, ueberlappung, PAUSE_S, PLATZ_S
fehler = 0
def check(n, ok, info=""):
    global fehler; fehler += not ok; print(("✓ " if ok else "✗ ") + n, "" if ok else info)
z = np.random.default_rng(1); F, T, T2 = (z.integers(0, 255, (32, 32)).astype("uint8") for _ in range(3))
R, S = {"name": "ein Bildschirm", "x": .3, "y": .4, "b": .3, "h": .4}, {"name": "ein Bildschirm", "x": .75, "y": .4, "b": .3, "h": .3}
uhr = [1000.0]; p = Pruefer(lambda: uhr[0]); gefragt = []
def fragen(ist):
    def f(bild): gefragt.append(bild); return ist
    return f
def lauf(rahmen, bilder, ist):
    a = p.echte(rahmen, lambda r: (bilder[r["x"]], r["x"]), fragen(ist) if ist else None)
    for _ in range(200):
        if not p.laeuft: break
        time.sleep(0.005)
    return a
check("vor dem Nachsehen gilt er wie bisher als Bildschirm", lauf([R], {.3: F}, "fenster") == [R] and p.neu)
check("Fenster zählt danach nicht mehr", lauf([R], {.3: F}, "bildschirm") == [] and len(gefragt) == 1, gefragt)
weg = dict(R, x=.6); uhr[0] += 600
check("Kopf gedreht, Fenster an anderer Stelle: weiter ein Fenster", lauf([weg], {.6: F}, "bildschirm") == [] and len(gefragt) == 1)
check("echter Fernseher daneben bleibt", lauf([weg, S], {.6: F, .75: T}, "bildschirm") == [S] and len(gefragt) == 2)
uhr[0] += PLATZ_S - 1
check("anderes Filmbild am selben Platz fragt nicht neu", lauf([S], {.75: T2}, "fenster") == [S] and len(gefragt) == 2)
uhr[0] += PAUSE_S; n = len(gefragt); lauf([S], {.75: T2}, "bildschirm"); uhr[0] += 1; p.liste = []
check("höchstens eine Frage je Pause", lauf([S], {.75: T2}, "bildschirm") == [S] and len(gefragt) <= n + 1, gefragt)
uhr[0] += PAUSE_S; lauf([R], {.3: F}, "unklar")
check("unklar heißt: weiter Bildschirm", lauf([R], {.3: F}, None) == [R])
p.liste = []; uhr[0] += PAUSE_S
check("Modell belegt: kein Urteil, kein Fehler", lauf([R], {.3: F}, None) == [R] and not p.liste)
check("gleichmäßige Fläche ist nichts ähnlich", aehnlich(np.zeros((32, 32)), F) == 0.0 and ueberlappung(R, S) == 0.0)
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(bool(fehler))
