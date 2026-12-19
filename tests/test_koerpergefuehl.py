"""Körpergefühl: Momo spürt, wenn seine Gelenke eingerichtet werden, und welches Gelenk sich wohin bewegt."""
import os, sys, threading, time, types
from unittest.mock import MagicMock
for n in ("cv2", "onnxruntime", "soundfile", "serial"):
    try: __import__(n)
    except ImportError: sys.modules[n] = MagicMock()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import koerpergefuehl as K
import gespraech as g
fehler = 0
def check(name, ok, info=""):
    global fehler; fehler += not ok; print(("ok    " if ok else "FEHLT ") + name, "" if ok else info)

class W:                       # nachgebildeter Gelenk-Assistent (nur was gelesen wird)
    def __init__(self, bereich="arme"):
        self.laeuft, self.bereich, self.winkel = True, bereich, {"arm_l_3": -45.0, "arm_r_3": -45.0, "arm_l_1": 0.0}
        self.entwurf = {"gelenke": {"arm_l_3": {"geprueft": {"richtung": True}}, "arm_l_1": {"geprueft": {"richtung": False}}}}
        self.geschickt = []
    def gelenk_grad(self): return dict(self.winkel)
    def aktion(self, *a): self.geschickt.append(a)

kg, w, t = K.Koerpergefuehl(), W(), 100.0
ev = kg.takt(w, t); check("Assistent offen: Start erkannt", ("start", "arme") in ev, ev)
check("ohne Bewegung nichts bewegt", kg.jetzt_bewegt(t) == [])
w.winkel["arm_l_3"] = -60.0
ev = kg.takt(w, t + 0.5)
check("Ellbogen links bewegt erkannt", ev and ev[-1][:2] == ("bewegt", "arm_l_3"), ev)
s = kg.satz("arm_l_3", -15.0)
check("Richtung: Unterarm geht hoch", "Ellbogen links" in s and "Unterarm geht hoch" in s and "15°" in s, s)
check("nicht geprüfte Richtung wird so gesagt", "soweit die Richtung" in kg.richtung_text("arm_l_1", 10))
w.winkel["arm_l_3"] = -61.0
check("dieselbe Bewegung meldet nicht doppelt", not [e for e in kg.takt(w, t + 1.0) if e[0] == "bewegt"])
la = kg.lage(t + 1.0)
check("Lage: wird eingerichtet, Hand oder selbst erklärt, spürt aber", "richtet jemand im Dashboard deine Gelenke ein" in la and "Probefahrt fährst du das Gelenk selbst" in la and "nie, dass du nichts spürst" in la, la)
check("Lage: keine Gradzahlen, aber bewegtes Gelenk mit Richtung", "°" not in la and "Ellbogen links: Unterarm geht hoch" in la, la)
check("Lage: von Hand bewegt", "Gerade von Hand bewegt: Ellbogen links" in la and "fährst du selbst mit Kraft:" not in la, la)
check("nach dem Nachklang nicht mehr „gerade bewegt“", kg.jetzt_bewegt(t + 1.0 + K.NACHKLANG_S + 1) == [])
ev = kg.takt(None, t + 20); check("Assistent zu: Ende, keine Lage mehr", ("ende", "arme") in ev and kg.lage(t + 20) == "", ev)
check("liest nur: nichts an den Assistenten geschickt", w.geschickt == [])
check("Bemerkung kurz", kg.bemerkung(("bewegt", "arm_l_3", -15.0)) == "Oh, ich spür das: Ellbogen links. Unterarm geht hoch.")
kg2, wk = K.Koerpergefuehl(), W("kopf"); wk.winkel = {"head_yaw": 0.0}
kg2.takt(wk, 0.0); wk.winkel["head_yaw"] = 20.0; ev = kg2.takt(wk, 0.5)
check("Kopf drehen erkannt, nach links von Momo aus", ev and "Kopf dreht nach links" in kg2.satz("head_yaw", ev[-1][2]), ev)
check("werkstatt_laufend legt keinen Assistenten an", K.werkstatt_laufend() is None)
# Wackeln / Probefahrt: Momo fährt selbst
kg3, wb = K.Koerpergefuehl(), W("beine"); wb.winkel = {"right_knee": 0.0}; wb.entwurf = {"gelenke": {}}
kg3.takt(wb, 0.0)
wb.letzte = {"anfahren": {"ok": True, "gelenk": "right_knee", "_t": time.time()}}
wb.winkel["right_knee"] = 12.0; ev = kg3.takt(wb, 0.5)
check("Probefahrt am Rückenmark: selbst erkannt", kg3.selbst == (True, "right_knee") and kg3.von_selbst("right_knee", 0.5), (kg3.selbst, ev))
la = kg3.lage(0.5)
check("Lage: fährt selbst, nicht von Hand", "Gerade fährst du selbst mit Kraft: Knie rechts" in la and "Eben selbst bewegt: Knie rechts" in la and "Gerade von Hand bewegt" not in la, la)
check("Bemerkung bei eigener Fahrt", kg3.bemerkung(("bewegt", "right_knee", 12.0), 0.5).startswith("Jetzt beweg ich selbst: Knie rechts"), kg3.bemerkung(("bewegt", "right_knee", 12.0), 0.5))
wb.letzte = {"anfahren": {"ok": True, "fertig": True, "gelenk": "right_knee", "_t": time.time()}}
wb.meldungen = [(time.strftime("%H:%M:%S"), "Knie rechts: fertig")]
kg3.takt(wb, 1.0); la = kg3.lage(1.0)
check("nach „fertig“: fährt nicht mehr, Meldung steht im Hinweis", kg3.selbst == (False, None) and "Assistent meldet eben: „Knie rechts: fertig“" in la, la)
wb.letzte = {"wackeln": {"ok": True, "gelenk": "right_knee", "_t": time.time() - 60}}
check("alte Antwort ohne fertig gilt nicht ewig", K.selbst_faehrt(wb) == (False, None))
class F:
    def is_alive(self): return True
wb.letzte, wb.jetson, wb.weg_n = {}, types.SimpleNamespace(faden=F()), None
check("Hals/Arme: Fahr-Faden des Jetson läuft = selbst", K.selbst_faehrt(wb) == (True, None))
wb.jetson, wb.weg_n = None, "right_knee"
check("Wackeln: weg_n = selbst", K.selbst_faehrt(wb) == (True, "right_knee"))

# in gespraech: einmal je Bereich etwas sagen, nur wenn ein Mensch da ist
gesagt = []
m = types.SimpleNamespace(kg=None, spricht=threading.Event(), denkt=threading.Lock(), ruhe_bis=0.0, zustand="wach", gast=False,
                          mensch_in_der_naehe=lambda: True, sprechen=lambda s, **k: gesagt.append(s))
m.hals, m.k = None, types.SimpleNamespace(arme=None); m.anfassen_takt = lambda: g.Momo.anfassen_takt(m)
m.steuer_takt, m.letzte_mensch = (lambda: g.Momo.steuer_takt(m)), -1e9
wl = W(); K.werkstatt_laufend = lambda: wl
g.Momo.koerper_takt(m); wl.winkel["arm_r_3"] = -70.0; g.Momo.koerper_takt(m); time.sleep(0.2)
wl.winkel["arm_l_1"] = 30.0; g.Momo.koerper_takt(m); time.sleep(0.2)
check("einmal je Bereich etwas gesagt", len(gesagt) == 1 and "Ellbogen rechts" in gesagt[0], gesagt)

# ── außerhalb des Assistenten: Anfassen, Sturz, Hochheben ──
class Geraet:
    def __init__(self, ist, an=False):
        self.da, self.an, self.werk, self.wert, self.ist, self.gelesen = list(ist), an, False, dict(ist), dict(ist), 0
    def _lesen(self): self.gelesen += 1; return dict(self.wert)
K.werkstatt_laufend = lambda: None
af = K.Anfassen(); arme_ = Geraet({"arm_l_3": -45.0, "arm_r_3": -45.0})
check("erste Lesung: nichts", af.takt([("arme", arme_)], None, 0.0) == [])
arme_.wert["arm_l_3"] = -60.0; ev = af.takt([("arme", arme_)], None, 0.6)
check("stromlos von Hand bewegt erkannt", ev == [("angefasst", "arm_l_3", -15.0, "hand")], ev)
la = af.lage(0.7); check("Lage: von Hand bewegt mit Zweck", "Eben hat jemand von Hand bewegt: Ellbogen links (Unterarm geht hoch)" in la and "ohne dass ein Servo überdreht" in la, la)
check("nicht öfter lesen als alle 0,5 s", (af.takt([("arme", arme_)], None, 0.8), arme_.gelesen)[1] == 2)
hals_ = Geraet({"head_yaw": 0.0}, an=True); af2 = K.Anfassen()
hals_.wert["head_yaw"] = 20.0
ev1 = af2.takt([("hals", hals_)], None, 0.0); ev2 = af2.takt([("hals", hals_)], None, 0.6)
check("mit Kraft festgehalten erst nach 2 Lesungen", ev1 == [] and ev2 == [("angefasst", "head_yaw", 20.0, "gegen")], (ev1, ev2))
hals_.werk = True; hals_.gelesen = 0; af2.takt([("hals", hals_)], None, 1.2); check("beim Einrichten (werk) nicht lesen", hals_.gelesen == 0)
af3 = K.Anfassen(); z = {"fall": False, "_t": 0.0}
af3.takt([], z, 0.0); z.update(fall=True, _t=5.0); check("Sturz in den ersten 10 s nicht melden", af3.takt([], z, 5.0) == [])
z.update(fall=False, _t=11.0); af3.takt([], z, 11.0)
z.update(fall=True, _t=12.0); check("Sturz gemeldet", af3.takt([], z, 12.0) == [("gestuerzt",)])
check("Lage: umgefallen", "umgefallen und liegst" in af3.lage(12.0))
z.update(fall=False, sperre="hochgehoben", _t=13.0); ev = af3.takt([], z, 13.0)
check("aufgerichtet und hochgehoben", ("aufgerichtet",) in ev and ("hochgehoben",) in ev, ev)
z.update(_t=0.0); check("alter Zustand zählt nicht", af3.takt([], z, 30.0) == [])
# in gespraech: Sturz → Spruch
import rueckenmark_leitung as RL
gesagt.clear(); m.af = K.Anfassen(); m.af.start = time.monotonic() - 60
RL.ZUSTAND.update(fall=False, _t=time.monotonic()); g.Momo.anfassen_takt(m)
RL.ZUSTAND.update(fall=True, _t=time.monotonic()); g.Momo.anfassen_takt(m); time.sleep(0.2)
check("gespraech: Sturz → ein Spruch", len(gesagt) == 1 and gesagt[0] in K.S_STURZ, gesagt)
RL.ZUSTAND.clear()
af4 = K.Anfassen(); af4.takt([], None, 0.0)
check("Pi kommt spät und Momo liegt schon: kein Sturz-Spruch", af4.takt([], {"fall": True, "_t": 30.0}, 30.0) == [])
hals2 = Geraet({"head_yaw": 0.0}, an=True); hals2.wert["head_yaw"] = 20.0; hals2.v = {"head_yaw": 30.0}; af5 = K.Anfassen()
af5.takt([("hals", hals2)], None, 0.0); check("fährt gerade (v ≠ 0): Nachlauf ist kein Festhalten", af5.takt([("hals", hals2)], None, 0.6) == [])
arme2 = Geraet({"arm_l_5": 0.0}, an=True); arme2.wert["arm_l_5"] = 25.0; arme2.gehalten = {"l"}; af6 = K.Anfassen()
af6.takt([("arme", arme2)], None, 0.0); check("Greifer hält etwas: kein Festhalten", af6.takt([("arme", arme2)], None, 0.6) == [])
l_ = []; ss = [K.spruch_waehlen(K.S_STURZ, l_) for _ in range(6)]
check("Sprüche: viele, keine Wiederholung in Folge", len(K.S_STURZ) >= 12 and len(K.S_HOCH) >= 10 and len(set(ss)) == 6, ss)
af_ = K.spruch_aufgabe("sturz", l_)
check("Aufgabe ans große Gehirn: spontan, nicht wie die letzten", "umgefallen" in af_ and ss[-1] in af_ and "Höchstens zwölf Wörter" in af_, af_)
# gesteuert werden: Controller-Knüppel → Momo merkt es und sagt einmal etwas, ohne etwas zu senden
fc = types.SimpleNamespace(_L=threading.Lock(), ACHSEN_NR={"LX": 0, "LY": 1, "RX": 2, "RY": 3, "RT": 4, "LT": 5},
                           STAND={"verbunden": "Xbox", "achsen": [0, 0, 0, 0, -1, -1], "gedrueckt": 0, "bewegt": 0, "zug_bewegt": False})
sys.modules["controller"] = fc; gesagt.clear(); m.ruhe_bis = 0.0
g.Momo.steuer_takt(m); fc.STAND["achsen"] = [0, -0.9, 0, 0, -1, -1]; g.Momo.steuer_takt(m); time.sleep(0.2)
check("gespraech: gesteuert gemerkt und einmal etwas gesagt", m.gs.aktiv and len(gesagt) == 1 and gesagt[0] in K.S_GESTEUERT_HILFT, gesagt)
check("gespraech: Lage nennt den Controller", "Controller" in m.gs.lage(m.gs_prozess))
g.Momo.steuer_takt(m); time.sleep(0.1); check("kein zweiter Satz beim Weitersteuern", len(gesagt) == 1, gesagt)
del sys.modules["controller"]
check("Sprüche da", K.S_STURZ and K.S_HOCH and "{g}" in K.S_ANGEFASST[0])
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(1 if fehler else 0)
