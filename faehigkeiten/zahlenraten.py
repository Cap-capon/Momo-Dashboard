"""Zahlenraten: Momo denkt sich eine Zahl, der Mensch rät."""
import random

NAME = "zahlenraten"
BESCHREIBUNG = ("Spiel Zahlenraten: Du denkst dir eine Zahl, der Mensch rät. aktion start beginnt ein Spiel (bis = größte Zahl, Standard 100); "
                "aktion tipp prüft einen Tipp. Die Zahl merkt sich das Werkzeug, du kennst sie nicht und verrätst sie nicht. Sag nach jedem Tipp nur, was das Werkzeug meldet.")
PARAMETER = {"aktion": {"type": "string", "enum": ["start", "tipp", "aufgeben"]}, "bis": {"type": "integer", "description": "größte Zahl, 10 bis 1000"},
             "zahl": {"type": "integer", "description": "der Tipp des Menschen"}}
NOETIG = ["aktion"]


def ausfuehren(momo, aktion="start", bis=100, zahl=None):
    z = momo.baustein[NAME]
    if aktion == "start":
        bis = max(10, min(1000, int(bis or 100)))
        z.clear(); z.update(zahl=random.randint(1, bis), bis=bis, versuche=0)
        return f"Neues Spiel: Du hast dir eine Zahl zwischen 1 und {bis} gedacht. Bitte den Menschen um den ersten Tipp."
    if "zahl" not in z: return "Es läuft kein Spiel. Frag, ob ihr eines anfangen wollt."
    if aktion == "aufgeben":
        loesung = z["zahl"]; z.clear()
        return f"Aufgelöst: Die Zahl war {loesung}."
    if zahl is None: return "Der Tipp fehlt. Frag nach einer Zahl."
    z["versuche"] += 1
    if int(zahl) == z["zahl"]:
        n = z["versuche"]; z.clear()
        return f"Richtig! Die Zahl war {zahl}. Gebraucht: {n} Versuch{'e' if n != 1 else ''}."
    return f"{zahl} ist zu {'hoch' if int(zahl) > z['zahl'] else 'niedrig'}. Das war Versuch {z['versuche']}."
