#!/usr/bin/env python3
"""Gesteuert werden: Momo merkt Controller-Steuerung, nur lesen."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import koerpergefuehl as K

fehler = []
def ok(b, was):
    print(("OK   " if b else "FEHLER ") + was)
    if not b: fehler.append(was)

t = [0.0]
g = K.Gesteuert(uhr=lambda: t[0])
ruhe = {"verbunden": "Xbox", "achsen": [0, 0, 0, 0, -1, -1], "gedrueckt": 0, "bewegt": 0, "zug_bewegt": False}
ok(g.takt(None) == [], "ohne Controller nichts")
ok(g.takt(dict(ruhe)) == [], "Controller in Ruhe: nicht gesteuert")
# einzelner Tastendruck = Befehl, kein Steuern
t[0] = 1; ok(g.takt(dict(ruhe, gedrueckt=1)) == [], "Tastendruck allein ist kein Steuern")
# Knüppel
t[0] = 2; ev = g.takt(dict(ruhe, achsen=[0, -0.9, 0, 0, -1, -1]))
ok(ev and ev[0][0] == "start", "Knüppel: Start")
ok("Controller" in g.lage("du übst gerade Laufen") and "Not-Aus" in g.lage(), "Lage nennt Controller und Not-Aus")
ok("du übst gerade Laufen" in g.lage("du übst gerade Laufen"), "Lage nennt den Prozess")
t[0] = 3; ok(g.takt(dict(ruhe, achsen=[0, -0.9, 0, 0, -1, -1])) == [], "gehaltener Knüppel: läuft weiter, kein neuer Start")
t[0] = 4; ok(g.takt(dict(ruhe)) == [], "losgelassen: noch Nachlauf")
t[0] = 11; ev = g.takt(dict(ruhe)); ok(ev and ev[0][0] == "ende", "nach Ruhezeit: Ende")
ok("Bis vor" in g.lage(), "danach: bis eben gesteuert")
t[0] = 80; ok(g.lage() == "", "nach einer Minute vergessen")
# Arme per Schultertaste
t[0] = 90; ev = g.takt(dict(ruhe, achsen=[0, 0, 0, 0, 0.5, -1], zug_bewegt=True))
ok(ev and ev[0][0] == "start" and "Arme" in ev[0][1], "Schultertaste: Arme gesteuert")
# hektisch
n = 0
for i in range(12):
    t[0] = 91 + i * 0.3; n += 1
    ev = g.takt(dict(ruhe, achsen=[0, 0, 0, 0, 0.5 if i % 2 else 0.9, -1], zug_bewegt=True, bewegt=n))
    if ("hektisch",) in ev: break
ok(g.hektisch, "viele volle Ausschläge: hektisch")
# Laufen über Laufsteuerung, auch ohne Knüppel
g2 = K.Gesteuert(uhr=lambda: t[0]); t[0] = 200
ev = g2.takt(dict(ruhe), "laufen"); ok(ev and "Laufen" in ev[0][1], "Laufsteuerung läuft: gesteuert (Laufen)")
t[0] = 201; ok(g2.takt(None, "aus") and not g2.aktiv, "Controller weg und Laufen aus: Ende")
# Einschätzung
ok(K.steuer_vorschlag(gespraech=True) == "stoert", "im Gespräch: stört")
ok(K.steuer_vorschlag(eigene_geste=True) == "stoert", "bei eigener Geste: stört")
ok(K.steuer_vorschlag() == "hilft", "sonst: hilft (Üben)")
ok("Stehen" in K.prozess_text(lauf_art="balancieren"), "Prozess: Balancieren")
a = K.steuer_aufgabe("du läufst", "du übst gerade Laufen", ["X"])
ok("Entscheide selbst" in a and "Not-Aus" in a and "„X“" in a, "Aufgabe ans große Gehirn")
# Seele: neue Zeile, die 4 privaten Zeilen unberührt
s = open(os.path.join(os.path.dirname(__file__), "..", "momo_seele.md")).read()
ok("Steuert dich jemand mit dem Controller" in s, "Seele kennt Gesteuertwerden")
print("ALLES GRÜN" if not fehler else f"{len(fehler)} FEHLER")
sys.exit(1 if fehler else 0)
