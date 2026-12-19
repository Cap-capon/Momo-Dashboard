"""Attrappe Stimmerkennung im Gesamtablauf (die echte wird in pruefen.py einzeln mit Sprachaufnahmen geprüft)."""
_BEKANNT = []
GAST = False
def laden(): return True
def hoeren(pcm): return None, 0.0
def kennenlernen(name, saetze=3): _BEKANNT.append((name, None)); return f" Stimme von {name} gespeichert (2 Sätze)."
def vergessen(name): return ""
