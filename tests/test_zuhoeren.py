"""Merken, ob jemand mit ihm spricht."""
import os, sys, tempfile, time, types
from unittest.mock import MagicMock
for n in ("cv2", "onnxruntime", "soundfile", "serial"):
    try: __import__(n)
    except ImportError: sys.modules[n] = MagicMock()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gespraech as g
fehler = 0
def check(name, ok, info=""):
    global fehler; fehler += not ok; print(("ok    " if ok else "FEHLT ") + name, "" if ok else info)

# 1 Echter Einwurf zählt in der Messung nicht als Fehlalarm, ein Treffer ohne folgenden Satz schon
F = g.UNTERBRECHEN_FOLGE_S
d = g.unterbrechen_laden("/gibt/es/nicht.json")
d["mess_offen"] = [100.0, 110.0]
check("während Momo spricht: noch nichts ausgewertet", g.dazwischen_pruefen(d, 150.0, sprache_t=0.0, spricht=True) == (0, 0))
d["rede_ende"] = 125.0      # lange Antwort, Einwurf 25 s vor dem Ende: Satz kommt erst nach der Rede an
check("kurz nach dem Redeende: noch warten", g.dazwischen_pruefen(d, 125.0 + F - 1, sprache_t=0.0, spricht=False) == (0, 0))
e, f = g.dazwischen_pruefen(d, 125.0 + F + 1, sprache_t=128.0, spricht=False)
check("Mensch sprach nach der Rede: beide echt, kein Fehlalarm", (e, f, d["treffer"]) == (2, 0, 0), (e, f, d))
d["mess_offen"] = [200.0]; d["rede_ende"] = 205.0
e, f = g.dazwischen_pruefen(d, 205.0 + F + 1, sprache_t=128.0, spricht=False)
check("niemand sprach danach: Fehlalarm", (e, f, d["treffer"]) == (0, 1, 1), (e, f, d))
d["mess_offen"] = [300.0]; d["rede_ende"] = 205.0
check("Treffer der nächsten Rede bleibt offen", g.dazwischen_pruefen(d, 400.0, sprache_t=0.0, spricht=False) == (0, 0) and d["mess_offen"] == [300.0])
# Probe besteht trotz vieler echter Einwürfe
d = g.unterbrechen_laden("/gibt/es/nicht.json")
for i in range(g.UNTERBRECHEN_PROBE):
    t = 1000.0 + i * 30
    d["mess_offen"].append(t); d["rede_ende"] = t + 5
    g.dazwischen_pruefen(d, t + 5 + F + 1, sprache_t=t + 7, spricht=False)
    r = g.unterbrechen_takt(d, "antwort")
check("20 Antworten mit echten Einwürfen: Dazwischenreden geht an", d["modus"] == "an" and r == "an", d)
d = g.unterbrechen_laden("/gibt/es/nicht.json")
for i in range(g.UNTERBRECHEN_PROBE):
    t = 1000.0 + i * 30
    d["mess_offen"].append(t); d["rede_ende"] = t + 5
    g.dazwischen_pruefen(d, t + 5 + F + 1, sprache_t=0.0, spricht=False)
    r = g.unterbrechen_takt(d, "antwort")
check("Treffer bei eigener Stimme ohne Menschen: bleibt aus", d["modus"] == "messen", d)

# 2 Zählstand überlebt einen Neustart
p = os.path.join(tempfile.mkdtemp(), "dazwischen.json")
d = g.unterbrechen_laden(p); d["antworten"], d["treffer"] = 7, 1; g.unterbrechen_merken(d, p)
d2 = g.unterbrechen_laden(p)
check("Neustart: 7 Antworten und 1 Treffer bleiben", (d2["modus"], d2["antworten"], d2["treffer"]) == ("messen", 7, 1), d2)
open(p, "w").write('{"modus": "an", "zeit": "x"}')
check("alte Datei ohne Zählstand geht weiter", g.unterbrechen_laden(p)["modus"] == "an" and g.unterbrechen_laden(p)["antworten"] == 0)

# 3 „Das klingt nach …“ nicht, wenn ein Mensch im Bild ist oder eben gesprochen hat
jetzt = time.monotonic()
m = types.SimpleNamespace(letzte_mensch=-1e9)
g.HOER["sprache_t"] = -1e9
g.SEHEN = types.SimpleNamespace(SICHT={"gesicht": None})
check("niemand da: Geräusch darf er nennen", not g.geraeusch_wohl_sprache(m, jetzt))
g.SEHEN.SICHT["gesicht"] = {"t": time.time() - 2}
check("Gesicht im Bild: wohl leise Sprache", g.geraeusch_wohl_sprache(m, jetzt))
g.SEHEN.SICHT["gesicht"] = None; g.HOER["sprache_t"] = jetzt - 5
check("eben gesprochen: wohl leise Sprache", g.geraeusch_wohl_sprache(m, jetzt))
g.HOER["sprache_t"] = -1e9; g.SEHEN = None
check("ohne Kamera und ohne Satz: Geräusch darf er nennen", not g.geraeusch_wohl_sprache(m, jetzt))

# 4 Eingebaut (Quelltext)
q = open(g.__file__, encoding="utf-8").read()
check("Schmollen: erst nachfragen, wenn jemand hineingeredet hat", "S_UEBERTOENT" in q and "hinein_ and" in q)
check("kein Anknüpfen, wenn nach dem Gruß schon jemand sprach", "kein Anknüpfen, Momo hört zu" in q)
check("Gruß zählt als Gespräch für „Wie bitte?“", "an_mensch_t" in q and "or gr_)" in q)
check("Floskeln bleiben an", g.FLOSKEL_AN is True or os.environ.get("MOMO_FLOSKEL") == "0")
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(1 if fehler else 0)
