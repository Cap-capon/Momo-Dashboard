"""Würfeln und Münze werfen."""
import random

NAME = "wuerfel"
BESCHREIBUNG = ("Würfelt oder wirft eine Münze, wenn jemand darum bittet oder ein Spiel es braucht. Du würfelst nie im Kopf: benutze dieses Werkzeug "
                "und nenne das Ergebnis genau so.")
PARAMETER = {"art": {"type": "string", "enum": ["wuerfel", "muenze"]},
             "anzahl": {"type": "integer", "description": "Zahl der Würfel, 1 bis 6 (Standard 1)"},
             "seiten": {"type": "integer", "description": "Seiten je Würfel, 2 bis 100 (Standard 6)"}}
NOETIG = ["art"]


def ausfuehren(momo, art="wuerfel", anzahl=1, seiten=6):
    if art == "muenze": return "Die Münze zeigt: " + random.choice(("Kopf", "Zahl")) + "."
    anzahl, seiten = max(1, min(6, int(anzahl or 1))), max(2, min(100, int(seiten or 6)))
    w = [random.randint(1, seiten) for _ in range(anzahl)]
    return f"Gewürfelt: {w[0]}." if anzahl == 1 else "Gewürfelt: " + ", ".join(map(str, w)) + f". Zusammen {sum(w)}."
