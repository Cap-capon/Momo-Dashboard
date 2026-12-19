"""„Momi“ ist ein Kosename für Momo, kein neuer Name."""
import os, sys
from unittest.mock import MagicMock
for n in ("cv2", "onnxruntime", "soundfile", "serial"):
    try: __import__(n)
    except ImportError: sys.modules[n] = MagicMock()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sprachbefehl_test as h
import gespraech as g
fehler = 0
def check(name, ok, info=""):
    global fehler; fehler += not ok; print(("ok    " if ok else "FEHLT ") + name, "" if ok else info)

for roh, soll in [("Momi, wie geht's dir?", "Momo, wie geht's dir?"), ("Hey momi!", "Hey Momo!"), ("Na, Mommi?", "Na, Momo?"),
                  ("Momo, was machst du?", "Momo, was machst du?"), ("Ich war bei Mami.", "Ich war bei Mami.")]:
    h.LETZTE.clear(); t = h.name_glatt(roh)
    check(f"gehört „{roh}“ → „{soll}“", t == soll, t)
h.LETZTE.clear(); h.name_glatt("Momi, hallo"); check("Kosename wird gemeldet", h.LETZTE.get("kosename") == "Momi")
h.LETZTE.clear(); h.name_glatt("Momo, hallo"); check("bei Momo kein Kosename", "kosename" not in h.LETZTE)
check("„Momi, hallo“ weckt ihn (Text)", bool(g.WECKWORT.search(h.norm(h.name_glatt("Momi, hallo")))))
check("Hinweis sagt: Name bleibt Momo", "heißt weiter Momo" in g.HINWEIS_KOSENAME and "nicht als neuen Namen" in g.HINWEIS_KOSENAME)
check("getippt erkannt", bool(g.KOSENAME_TEXT.search("Na Momi, alles gut?")))
import mein_momo
seele = open(os.path.join(os.path.dirname(g.__file__), "momo_seele.md"), encoding="utf-8").read()
check("Ausgelieferte Seele: Kosename erlaubt, Name bleibt Momo, kein „Momi“", "Kosenamen" in seele and "dein Name bleibt Momo" in seele and "Momi" not in seele)
privat = os.path.join(mein_momo.ORDNER, "mein_momo.json")
if os.path.isfile(privat) and mein_momo.wert("besitzer") == "Steffen":
    st = g.seele_laden()[0]
    eigen, rest = [], seele
    for a_, e in mein_momo.DATEN.get("seele_ersatz", []):
        if a_ in rest:
            rest = rest.replace(a_, e); eigen += [z.strip() for z in e.splitlines() if z.strip()]
    check("Steffens Momo: Seele kennt den Kosenamen wörtlich wie vorher",
          "Momi ist nie dein neuer Name." in st and eigen and all(e in st for e in eigen))
    fehlt = [a_[:50] for a_, _ in mein_momo.DATEN.get("seele_ersatz", []) if a_ not in seele and a_ not in g.SEELE_FEST]
    check("Jede eigene Zeile findet ihre Stelle in der Seele (sonst nach einer Änderung an momo_seele.md „seele_ersatz“ in privat/ nachziehen)", not fehlt, str(fehlt))
q = open(g.__file__, encoding="utf-8").read()
check("Gedächtnis: Werkzeug merken lehnt Momi ab", "Momi ist nur ein Kosename für dich, dein Name bleibt Momo." in q)
check("Gedächtnis: Lernen lehnt Momi ab", "Nicht gelernt (Momi ist nur ein Kosename" in q)
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(1 if fehler else 0)
