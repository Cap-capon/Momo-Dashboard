"""boden.py: freier Boden, Hindernisse, Ziele aus einem Kamerabild."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import boden as B
f = 0
def check(n, ok, i=""):
    global f; f += not ok; print(("ok    " if ok else "FEHLT ") + n, "" if ok else i)
check("Abstand: Bildmitte bei waagrechter Kamera = Horizont", B.abstand(B.HOEHE / 2 - 0.5) is None)
d_unten = B.abstand(B.HOEHE - 1)
check("Abstand: unterste Zeile ~0,6–0,7 m", 0.55 < d_unten < 0.75, d_unten)
check("Abstand: höher im Bild = weiter", B.abstand(60) > B.abstand(80))
check("Kopf nach unten geneigt: näher", B.abstand(60, neigung_grad=10) < B.abstand(60))
check("Richtung: links negativ", B.richtung(0.0) < 0 < B.richtung(1.0) and B.richtung(0.5) == 0)
# Bild: grauer Boden, rote Kiste rechts vorn
img = np.full((360, 640, 3), (120, 120, 120), np.uint8)
img[:150] = (200, 170, 140)                                     # Wand
img[200:300, 450:560] = (0, 0, 200)                             # Kiste rechts
e = B.auswerten(img)
s = {n: m for n, _, m in e["sektoren"]}
check("vorn frei bis zur Wand (weit)", s["vorn"] is None or s["vorn"] > 1.0, s)
check("halbrechts Hindernis näher als vorn", s["halbrechts"] is not None and (s["vorn"] is None or s["halbrechts"] < s["vorn"]), s)
e = B.auswerten(img, dinge=[{"name": "ein Stuhl", "x": 0.25, "y": 0.6, "h": 0.3}])
check("Ziel Stuhl links mit Abstand", e["ziele"][0][0] == "ein Stuhl" and e["ziele"][0][1] < 0 and e["ziele"][0][2] is not None, e["ziele"])
t = B.satz(e)
check("Satz für die Lage", "Hindernis in etwa" in t and "ein Stuhl links" in t, t)
print("ALLES GRÜN" if not f else f"{f} FEHLER"); sys.exit(1 if f else 0)
