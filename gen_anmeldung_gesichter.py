#!/usr/bin/env python3
"""gen_anmeldung_gesichter.py – Momos Gesichter für die Anmeldeseite der Live-Ansicht (anmeldung.py).

Quelle: 05_mockups/ausdruecke/gesicht_*.svg (erzeugt von 05_mockups/quelle/gen_faces.py, dieselben Formen wie die
Firmware). Übernimmt je Ausdruck den Inhalt ohne schwarzen Hintergrund → anmeldung_gesichter.json (erzeugt, nicht von
Hand ändern). Nach Änderungen an gen_faces.py: erst gen_faces.py, dann dieses Skript.
Aufruf (Projektordner):  python3 09_code/inbetriebnahme/gen_anmeldung_gesichter.py
"""
import json, os, re

HIER = os.path.dirname(os.path.abspath(__file__))
QUELLE = os.path.join(HIER, "..", "..", "05_mockups", "ausdruecke")
AUSDRUECKE = ["freude", "neugierig", "verlegen", "traurig", "muede", "begeistert"]

aus = {}
for n in AUSDRUECKE:
    s = open(os.path.join(QUELLE, f"gesicht_{n}.svg"), encoding="utf-8").read()
    innen = re.search(r"<svg[^>]*>(.*)</svg>", s, re.S).group(1)
    innen = re.sub(r'<rect x="0" y="0" width="800" height="480" fill="#000000"></rect>', "", innen, count=1)
    aus[n] = innen.strip()
json.dump(aus, open(os.path.join(HIER, "anmeldung_gesichter.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(f"anmeldung_gesichter.json: {', '.join(aus)} ({sum(map(len, aus.values()))} Zeichen)")
