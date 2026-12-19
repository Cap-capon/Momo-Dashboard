#!/usr/bin/env python3
"""Witze."""
import os, sys, tempfile, types, io, contextlib
HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HIER, ".."))
os.environ["MOMO_WISSEN"] = tempfile.mkdtemp()
import gespraech as g
fehler = []
def ok(b, was):
    print(("OK   " if b else "FEHLER ") + was)
    if not b: fehler.append(was)
g.WITZE_DATEI = os.path.join(os.environ["MOMO_WISSEN"], "witze_erzaehlt.json")
ok(len(g.WITZE) >= 60 and len({x[0] for x in g.WITZE}) == len(g.WITZE), f"Sammlung {len(g.WITZE)} Witze, keine Frage doppelt")
alt = (g.E, g.time.sleep); g.E = lambda *a, **k: None; g.time.sleep = lambda s: None
def momo(abbruch=False):
    m = types.SimpleNamespace(gesagt=[]); m.stimme = types.SimpleNamespace(abgebrochen=False)
    def sp(t, **k):
        m.gesagt.append(t)
        if abbruch and len(m.gesagt) == 1: m.stimme.abgebrochen = True
    m.sprechen = sp; return m
def erz(m, **k):
    with contextlib.redirect_stdout(io.StringIO()): g.Momo.witz_erzaehlen(m, "Erzähl einen Witz", None, **k)
# 1 abgebrochene Frage: keine Pointe, zählt nicht, kommt beim nächsten Mal
m = momo(abbruch=True); erz(m)
ok(len(m.gesagt) == 1 and m.witz_offen is not None and m.witze_erzaehlt == [], "Frage abgebrochen: keine Pointe, nicht als erzählt gemerkt")
i = m.witz_offen; m.stimme.abgebrochen = False; erz(m)
ok(len(m.gesagt) == 3 and m.gesagt[1].endswith(g.WITZE[i][0]) and m.gesagt[2] == g.WITZE[i][1] and m.witze_erzaehlt == [i], "nächstes Mal derselbe Witz, jetzt ganz")
# 2 „nichts gehört“ → nochmal derselbe
ok(g.witz_nicht_gehoert("Das sind Witzerschutt, ich hab nichts gehört.") and g.witz_nicht_gehoert("Wie bitte?") and not g.witz_nicht_gehoert("Der war gut"), "„ich hab nichts gehört“ erkannt")
erz(m, nochmal=True); ok(m.gesagt[-1] == g.WITZE[i][1] and m.witze_erzaehlt == [i], "nochmal: derselbe Witz, nicht doppelt gezählt")
# 3 über Neustart gemerkt
m2 = momo(); erz(m2); ok(len(m2.witze_erzaehlt) == 2 and i in m2.witze_erzaehlt, "nach Neustart: schon erzählte bleiben gemerkt, neuer Witz")
ok(set(g.witze_laden()) == set(m2.witze_erzaehlt), "Datei witze_erzaehlt.json")
# 4 Dazwischenreden: später Satz macht einen Treffer nicht zum echten Einwurf
d = g.unterbrechen_laden("/gibt/es/nicht.json"); d["mess_offen"] = [100.0]; d["rede_ende"] = 102.0
e, f = g.dazwischen_pruefen(d, 102.0 + g.UNTERBRECHEN_FOLGE_S + 5, sprache_t=102.0 + 12, spricht=False)
ok((e, f) == (0, 1), "Satz 12 s nach der Rede: Treffer zählt als Fehlalarm (Protokoll 18.12. 20:38)")
g.E, g.time.sleep = alt
print("ALLES GRÜN" if not fehler else f"{len(fehler)} FEHLER"); sys.exit(1 if fehler else 0)
