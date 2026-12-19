#!/usr/bin/env python3
"""Akku-Ansagen bei 30 % und 15 %."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import akku_warnung as A

fehler = []
def ok(b, was):
    print(("OK   " if b else "FEHLER ") + was)
    if not b: fehler.append(was)

w = A.AkkuWarnung()
ok(w.takt(None) is None, "ohne Wert nichts")
ok(w.takt(80) is None and w.takt(31) is None, "über 30 % nichts")
ok(w.takt(30) == "schwach", "30 %: schwach")
ok(w.takt(29) is None and w.takt(31) is None and w.takt(30) is None, "schwach nur einmal, auch bei Schwanken um 30")
ok(w.takt(16) is None, "zwischen den Stufen nichts")
ok(w.takt(15) == "leer", "15 %: leer")
ok(w.takt(10) is None and w.takt(5) is None, "leer nur einmal")
ok(w.takt(18, laedt=True) is None and w.takt(36, laedt=True) is None, "beim Laden nichts")
ok(w.takt(30) == "schwach", "nach dem Laden wieder neu")
w2 = A.AkkuWarnung()
ok(w2.takt(12) == "leer" and w2.takt(12) is None and w2.takt(25) is None, "tief eingeschaltet: nur leer, danach nicht noch schwach")
w3 = A.AkkuWarnung()
ok(w3.takt(14, laedt=True) is None and w3.takt(14) == "leer", "Laden beendet: Ansage kommt")
ok("schwach" in A.satz("schwach", 29.6) and "30 Prozent" in A.satz("schwach", 29.6), "Satz schwach mit Prozent")
ok("Steckdose" in A.satz("leer", 15), "Satz leer nennt die Steckdose")
ok(A.info("leer", 14.2) == "Akku fast leer: 14 %, bitte laden", "Text für die Live-Ansicht")

print(f"\n{'Alles bestanden' if not fehler else str(len(fehler)) + ' Fehler'}")
sys.exit(1 if fehler else 0)
