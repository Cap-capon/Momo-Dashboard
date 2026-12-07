"""Schere, Stein, Papier."""
import random

NAME = "schere_stein_papier"
BESCHREIBUNG = ("Spiel Schere, Stein, Papier: Der Mensch nennt seine Wahl, das Werkzeug wählt für dich und sagt, wer gewinnt. Wähle nie selbst im Kopf.")
PARAMETER = {"mensch": {"type": "string", "enum": ["schere", "stein", "papier"]}}
NOETIG = ["mensch"]
_SCHLAEGT = {"schere": "papier", "stein": "schere", "papier": "stein"}


def ausfuehren(momo, mensch="stein"):
    mensch = str(mensch).lower()
    if mensch not in _SCHLAEGT: return "Die Wahl habe ich nicht verstanden: Schere, Stein oder Papier?"
    ich = random.choice(list(_SCHLAEGT))
    z = momo.baustein[NAME]; z.setdefault("momo", 0); z.setdefault("mensch", 0)
    if ich == mensch: erg = "Unentschieden."
    elif _SCHLAEGT[ich] == mensch: z["momo"] += 1; erg = "Du (Momo) gewinnst die Runde."
    else: z["mensch"] += 1; erg = "Der Mensch gewinnt die Runde."
    return f"Du hast {ich.capitalize()}, der Mensch {mensch.capitalize()}. {erg} Stand: Momo {z['momo']}, Mensch {z['mensch']}."
