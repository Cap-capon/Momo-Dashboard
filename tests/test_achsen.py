"""Nicht alle Achsen zugleich voll: |vx|/0,15 + |vy|/0,11 + |wz|/1,0 bleibt unter ACHSEN_SUMME."""
import os as _os, sys as _sys
if not _os.path.isdir(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "rueckenmark")):
    print("übersprungen: braucht Momo-Spine als Ordner „rueckenmark“ daneben (README, Installation)"); _sys.exit(0)
import itertools
from test_laufen import *
import test_laufen as TL
anteil = lambda v: abs(v[0]) / LS.STUFEN[-1] + abs(v[1]) / LS.VOLL_VY + abs(v[2]) / LS.VOLL_WZ
def frei(*a):
    S = LS.ACHSEN_SUMME; LS.ACHSEN_SUMME = None
    try: return LS.fahrbefehl(*a)
    finally: LS.ACHSEN_SUMME = S
G = [i / 10 for i in range(-10, 11)]; RAUM = list(itertools.product(G, G, G))
for st in LS.STUFEN:
    paare = [(LS.fahrbefehl(lx, ly, rx, st, True), frei(lx, ly, rx, st, True)) for lx, ly, rx in RAUM]
    check(f"Stufe {st}: Summe nie über {LS.ACHSEN_SUMME}", max(anteil(a) for a, _ in paare) <= LS.ACHSEN_SUMME + 2e-3, max(anteil(a) for a, _ in paare))
    check(f"Stufe {st}: darunter unverändert", all(a == b for a, b in paare if anteil(b) <= LS.ACHSEN_SUMME - 1e-3))
    check(f"Stufe {st}: Richtung bleibt, nur kürzer", all(abs(a[i] * anteil(b) - b[i] * anteil(a)) < 2e-3 and a[i] * b[i] >= 0 for a, b in paare for i in range(3)))
    check(f"Stufe {st}: rückwärts bleibt die Drehgrenze", all(abs(a[2]) <= LS.drehgrenze(a[0]) + 5e-4 for a, _ in paare))
for n, k, soll in (("vor", (0, -1, 0), (.15, 0, 0)), ("seitwärts", (-1, 0, 0), (0, .11, 0)), ("drehen", (0, 0, -1), (0, 0, 1.0))):
    check(f"eine Achse allein bleibt voll: {n}", LS.fahrbefehl(*k, .15, True) == soll, LS.fahrbefehl(*k, .15, True))
v = LS.fahrbefehl(-1, -1, -1, .15, True); check("alle drei voll: je ein Drittel der Summe", all(abs(x - LS.ACHSEN_SUMME / 3) < 1e-3 for x in (v[0] / .15, v[1] / .11, v[2])), v)
check("NaN bleibt 0", LS.fahrbefehl(float("nan"), float("nan"), float("nan"), .15, True) == (0, 0, 0))
w = Welt(); w.ls.einstellen(.15, True); w.stehen(); w.lauf(.2); w.knueppel(-1, -1, -1); w.lauf(3)
b = [m for m in w.raus if m.get("mode") == "walk"]; check("auf der Leitung: kein Befehl über der Summe", b and max(anteil((m["vx"], m["vy"], m["wz"])) for m in b) <= LS.ACHSEN_SUMME + 2e-3 and w.st.modus == "walk", b[-1:])
print("ALLES GRÜN" if not TL.FEHLER else f"{len(TL.FEHLER)} FEHLER")
