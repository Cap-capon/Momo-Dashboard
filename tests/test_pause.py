"""Feste Stehpose, solange er scharf ist und die Knüppel in der Mitte stehen."""
import os as _os, sys as _sys
if not _os.path.isdir(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "rueckenmark")):
    print("übersprungen: braucht Momo-Spine als Ordner „rueckenmark“ daneben (README, Installation)"); _sys.exit(0)
import types
from test_laufen import *
import test_laufen as TL
def pausiert():
    w = Welt().gehen(); w.knueppel(0); w.lauf(LS.PAUSE_S + w.bremszeit() + .3); return w
w = Welt().gehen(); w.knueppel(0); w.lauf(LS.PAUSE_S - .2); check("vor Ablauf hält die Policy", w.st.modus == "walk")
w.lauf(.4); check("danach feste Stehpose", w.st.modus == "stand" and w.ls.pausiert)
w.lauf(10); check("bleibt so, solange scharf", w.st.modus == "stand" and w.ls.art == "laufen")
w.modi.clear(); w.knueppel(-1); w.lauf(1); check("Knüppel vor: läuft wieder", w.st.modus == "walk" and w.ls.art == "laufen", w.ls.zustand())
w.lauf(5); check("und läuft weiter", w.st.modus == "walk")
w = Welt().gehen()
for _ in range(6): w.knueppel(0); w.lauf(.5); w.knueppel(-1); w.lauf(.3)
check("kurz durch die Mitte: keine Pause", "stand" not in w.modi[-200:])
w = pausiert(); w.modi.clear(); w.menue(); w.lauf(1); check("Menü in der Pause: steht, ohne Auslauf", w.ls.art == "bereit" and "walk" not in w.modi, w.ls.zustand())
w.knueppel(-1); w.menue(); w.lauf(1); check("Menü mit schon ausgelenktem Knüppel: steht", "walk" not in w.modi)
w = pausiert(); w.modi.clear(); w.ls.ausschalten(); w.lauf(1); check("Anhalten im Dashboard in der Pause: aus, steht", w.ls.art == "aus" and set(w.modi) == {"stand"}, (w.ls.zustand(), set(w.modi)))
w.knueppel(-1); w.lauf(1); check("danach bewegt der Knüppel nichts", "walk" not in w.modi)
w = pausiert(); w.modi.clear(); w.funk = False; w.knueppel(-1); w.lauf(1); check("Controller weg in der Pause: steht", "walk" not in w.modi and w.ls.art == "bereit", w.ls.zustand())
w.funk = True; w.lauf(2); check("Controller wieder da, Knüppel vorn: läuft nicht von selbst", "walk" not in w.modi or w.ls.art == "bereit", w.ls.zustand())
w = pausiert(); w.pi_stumm = True; w.lauf(1.5); check("Pi stumm in der Pause: aus", w.ls.art == "aus", w.ls.zustand())
w.pi_stumm = False; w.modi.clear(); w.knueppel(-1); w.lauf(2); check("Pi wieder da: läuft nicht von selbst", "walk" not in w.modi)
w = pausiert(); w.lage = (1.2, 0, 0); w.lauf(1); check("umgefallen in der Pause: stromlos und aus", w.st.modus == "torque_off" and w.ls.art == "aus", w.ls.zustand())
w = pausiert(); w.stop = True; w.lauf(.2); w.modi.clear(); w.knueppel(-1); w.lauf(2); check("Hindernis vorn: geht nicht los", "walk" not in w.modi and w.ls.art == "bereit", w.ls.zustand())
h = types.SimpleNamespace(an=True, laufbereit=lambda: h.ok, ok=True); w = Welt(hals=h).gehen(); w.knueppel(0); w.lauf(1.5); h.ok = False; w.modi.clear(); w.knueppel(-1); w.lauf(1)
check("Kopf hat sich bewegt: wartet, bis der Hals gerade steht", "walk" not in w.modi and w.ls.art == "vorbereiten", w.ls.zustand()); h.ok = True; w.lauf(.5); check("dann läuft er", w.st.modus == "walk")
for n in ("picked_up", "stop_reflex", "walk_abgebrochen"):
    w = pausiert(); w.ls.abo.q.put({"t": "event", "name": n, "grund": "Ausfall" if n == "walk_abgebrochen" else None}); w.lauf(.2); w.modi.clear(); w.knueppel(-1); w.lauf(1)
    check(f"{n} beim Übergang in die Pause: geht nicht ohne Menü los", "walk" not in w.modi and w.ls.art == "bereit", w.ls.zustand())
    w.knueppel(0); w.menue(); w.lauf(.2); w.knueppel(-1); w.lauf(1.5); check(f"{n}: mit Menü läuft er wieder", w.st.modus == "walk", w.ls.zustand())
print("ALLES GRÜN" if not TL.FEHLER else f"{len(TL.FEHLER)} FEHLER")
