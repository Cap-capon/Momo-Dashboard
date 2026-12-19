#!/usr/bin/env python3
"""Tests . Ohne echten Momo.

Aufruf (Mac oder Jetson, Ordner 09_code/inbetriebnahme):  python3 tests/test_tanzen_beine.py
  1. Tanzfiguren mit Armen: auf jeden Takt gestreckt bleiben Tempo und Beschleunigung von Kopf und Armen in den Grenzen am Gerät,
     Antennen bleiben in Ruhe, ohne Arme bleiben die Arme in der Grundstellung.
  2. Dirigent und gestik_anschluss.tanz_schlag: im Stand Kopf und Arme, beim Gehen nur Kopf (hält nie an), im Sitzen tanzt er nicht
     von selbst, ein Abschnitt löst den nächsten ab, eine andere Geste wird nie unterbrochen, „hör auf zu tanzen“ hält ihn an.
  3. Hand anbieten: nur im Stand mit Armen, sonst nicht.
  4. Beine spüren (koerpergefuehl.Anfassen mit dem Zustand des Rückenmarks 1.3.18).
"""
import os, sys, types

HIER = os.path.dirname(os.path.abspath(__file__))
IB = os.path.dirname(HIER)
sys.path.insert(0, IB)
if "serial" not in sys.modules:
    sys.modules["serial"] = types.SimpleNamespace(Serial=None, SerialException=Exception)

import gesten_echt as GE          # noqa: E402
import gesten_dirigent as D       # noqa: E402
import gestik_anschluss as GA     # noqa: E402
import koerpergefuehl as K        # noqa: E402

FEHLER = []


def pruefe(bed, text):
    print(("  ok    " if bed else "  FEHLER ") + text)
    if not bed: FEHLER.append(text)


class Uhr:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t
    def weiter(self, dt): self.t += dt


class Teil:
    def __init__(self, an=True, eingerichtet=True):
        self.an, self.eingerichtet, self.starts, self.stopps, self.ist, self.ablauf = an, eingerichtet, [], 0, {}, None
    def ablauf_starten(self, g): self.starts.append(g); self.ablauf = g; return True
    def ablauf_stoppen(self): self.stopps += 1; self.ablauf = None
    def ablauf_laeuft(self): return self.ablauf is not None
    def ruhe(self): pass
    def ablauf(self, g, vorrang=True): return True
    def in_ruhe(self, toleranz=2.0): return True


def tempo_ok(g, name):
    """Wie test_gestik: Tempo und Beschleunigung aus den Bildern (Abstand 1/fps)."""
    b, fps = g["bilder"], g["fps"]
    vk = va = ak = aa = 0.0
    for i in range(1, len(b)):
        for k in GE.KOPF: vk = max(vk, abs(b[i][k] - b[i - 1][k]) * fps)
        for k in GE.ARME: va = max(va, abs(b[i][k] - b[i - 1][k]) * fps)
    for i in range(2, len(b)):
        for k in GE.KOPF: ak = max(ak, abs(b[i][k] - 2 * b[i - 1][k] + b[i - 2][k]) * fps * fps)
        for k in GE.ARME: aa = max(aa, abs(b[i][k] - 2 * b[i - 1][k] + b[i - 2][k]) * fps * fps)
    ok = vk <= GE.KOPF_TEMPO + 0.6 and va <= GE.ARM_TEMPO + 1.0 and ak <= GE.KOPF_BESCHL * 1.15 + 20 and aa <= GE.ARM_BESCHL * 1.15 + 20      # Rundung der Bilder auf 0,01°: wie test_gestik
    return ok, f"{name}: Kopf {vk:.0f} °/s {ak:.0f} °/s², Arme {va:.0f} °/s {aa:.0f} °/s²"


def test_figuren(d):
    print("Tanzfiguren")
    ruhe = d["ruhe"]
    for n in GA.TANZ_FIGUREN:
        pruefe(n in d["gesten"] and d["gesten"][n]["arme"] and not d["gesten"][n]["beim_gehen"], f"{n} in gesten_echt.json, mit Armen, nur im Stand")
        for periode in (0.33, 0.42, 0.5, 0.6, 0.84, 1.2):
            g = GA.tanz_figur(d["gesten"][n], periode, ruhe, mit_armen=True, name=n)
            ok, txt = tempo_ok(g, f"{n} bei {60 / periode:.0f} je Minute")
            pruefe(ok, txt)
        g = GA.tanz_figur(d["gesten"][n], 0.6, ruhe, mit_armen=True, name=n)
        pruefe(abs(g["dauer"] - d["gesten"][n]["dauer"] * 1.2) < 1e-9 and abs(g["fps"] - d["fps"] / 1.2) < 1e-9, f"{n}: Zeit auf den Takt gestreckt")
        pruefe(all(q["antenne_l"] == ruhe["antenne_l"] and q["antenne_r"] == ruhe["antenne_r"] for q in g["bilder"]), f"{n}: Antennen bleiben in Ruhe")
        pruefe(g["bilder"][0] == {k: ruhe[k] for k in g["bilder"][0]} or max(abs(g["bilder"][0][k] - ruhe[k]) for k in g["bilder"][0]) < 0.01
               and max(abs(g["bilder"][-1][k] - ruhe[k]) for k in g["bilder"][-1]) < 0.01, f"{n}: beginnt und endet in der Grundstellung")
        k = GA.tanz_figur(d["gesten"][n], 0.5, ruhe, mit_armen=False, name=n)
        pruefe(not k["arme"] and k["beim_gehen"] and all(q[a] == ruhe[a] for q in k["bilder"] for a in GE.ARME), f"{n} ohne Arme: Arme in Ruhe, beim Gehen erlaubt")
        pruefe(all(abs(q["neck_pitch"]) < 0.01 for q in g["bilder"]), f"{n}: Hals bleibt 0")


def dirigent(d, uhr, lauf, arme_an=True):
    h, ar = Teil(), Teil(eingerichtet=arme_an)
    di = D.Dirigent(hals=h, arme=ar if arme_an else None, gesten=d, uhr=uhr, laeuft=lambda: lauf["wz"], melden=lambda *_: None,
                    steht=lambda: lauf["wz"] is None and not lauf.get("sitzt"), wach=lambda: not lauf.get("schlaeft"),
                    anhalten=lambda: (_ for _ in ()).throw(AssertionError("Tanzen darf nie anhalten")))
    return di, h, ar


def test_tanzen(d):
    print("Tanzen im Takt")
    uhr, lauf = Uhr(), {"wz": None}
    di, h, ar = dirigent(d, uhr, lauf)
    GA._TANZ.update(bis=-1, figur=None, i_alt=None)
    r = GA.tanz_schlag(0, 0.5, "gehirn", d=di, wahl=lambda xs: xs[0])
    pruefe(r and r[0] and ar.starts and ar.starts[-1]["arme"] and h.starts, "Stand: Kopf und Arme tanzen von selbst")
    n0 = len(h.starts)
    for i in range(1, 7): uhr.weiter(0.5); GA.tanz_schlag(i, 0.5, "gehirn", d=di)
    pruefe(len(h.starts) == n0, "innerhalb eines Abschnitts kein neuer Start")
    uhr.weiter(0.5); r = GA.tanz_schlag(7, 0.5, "gehirn", d=di)
    pruefe(r and r[0] and len(h.starts) == n0 + 1 and di.aktuell[0].startswith("Tanzen"), "nächster Abschnitt löst den alten ab (gleich langer Tanz)")
    pruefe(h.starts[-1]["name"] != h.starts[-2]["name"], "neue Figur, nicht zweimal dieselbe hintereinander")
    ok, grund = di.befehl("Zustimmen", "gehirn"); pruefe(ok, "Gehirn-Geste löst einen Tanz-Abschnitt ab")
    ok, grund = di.befehl("Ablehnen", "gehirn"); pruefe(not ok and grund == "beschäftigt", "… eine laufende Gehirn-Geste aber nicht")
    uhr.weiter(10); GA._TANZ.update(bis=-1, i_alt=None); GA.tanz_schlag(0, 0.5, "gehirn", d=di)
    ok, _ = di.befehl("Winken rechts", "sprache"); pruefe(ok, "Mensch: Winken geht auch mitten im Tanz")
    r = GA.tanz_schlag(20, 0.5, "gehirn", d=di); pruefe(r and not r[0] and r[1] == "beschäftigt", "Tanz unterbricht das Winken nicht")
    uhr.weiter(20); GA._TANZ.update(bis=-1, i_alt=None)
    # Gehen: von selbst gar nicht (er schaut, wohin er läuft), auf Bitte nur Kopf, hält nie an
    r = GA.tanz_schlag(0, 0.5, "gehirn", d=di)
    lauf["wz"] = 0.2; uhr.weiter(4.6); r = GA.tanz_schlag(9, 0.5, "gehirn", d=di)
    pruefe(r and not r[0], "Gehen: tanzt nicht von selbst (Laufblick bleibt)")
    uhr.weiter(20); GA._TANZ.update(bis=-1, i_alt=None); r = GA.tanz_schlag(0, 0.5, "sprache", d=di)
    pruefe(r and r[0] and not h.starts[-1]["arme"] and h.starts[-1]["name"].endswith("(Kopf)"), "Gehen und „tanz mal“: nur der Kopf tanzt")
    pruefe(di._abbrechen_noetig() is False, "Kopf-Abschnitt beim Gehen bricht nichts ab")
    lauf["wz"] = None; uhr.weiter(20); GA._TANZ.update(bis=-1, i_alt=None)
    r = GA.tanz_schlag(0, 0.5, "gehirn", d=di); lauf["wz"] = 0.2
    pruefe(di._abbrechen_noetig() is True, "Arm-Abschnitt läuft, er geht los: Arme brechen ab (Rampe in die Grundstellung)")
    lauf["wz"] = None; lauf["sitzt"] = True; uhr.weiter(20); GA._TANZ.update(bis=-1, i_alt=None)
    r = GA.tanz_schlag(0, 0.5, "gehirn", d=di); pruefe(r and not r[0], "Sitzen: tanzt nicht von selbst")
    r = GA.tanz_schlag(4, 0.5, "sprache", d=di); pruefe(r and r[0] and not h.starts[-1]["arme"], "Sitzen und „tanz mal“: nur Kopf, keine Arme")
    lauf["sitzt"] = False; lauf["schlaeft"] = True; uhr.weiter(20); GA._TANZ.update(bis=-1, i_alt=None)
    r = GA.tanz_schlag(0, 0.5, "gehirn", d=di); pruefe(r and not r[0], "schläft: tanzt nicht")
    lauf["schlaeft"] = False
    # „hör auf zu tanzen“
    uhr.weiter(20); GA._TANZ.update(bis=-1, i_alt=None)
    GA.tanz_schlag(0, 0.5, "gehirn", d=di)
    alt = GA.DIRIGENT[0]; GA.DIRIGENT[0] = di
    try:
        momo = types.SimpleNamespace(aktiv=0.0, sprechen=lambda *a, **k: None)
        pruefe(GA.sprache(momo, "Momo, hör auf zu tanzen") is True and di.aktuell is None, "„hör auf zu tanzen“ beendet den Tanz")
        pruefe(GA.tanz_pausiert(), "danach Pause (auch die Antennen)")
        uhr.weiter(5); r = GA.tanz_schlag(8, 0.5, "gehirn", d=di); pruefe(r and not r[0], "in der Pause tanzt er nicht von selbst")
        r = GA.tanz_schlag(12, 0.5, "sprache", d=di); pruefe(r and not r[0], "Pause gilt auch für einen laufenden „tanz mal“")
        GA.tanz_wieder(); r = GA.tanz_schlag(16, 0.5, "sprache", d=di); pruefe(r and r[0] and not GA.tanz_pausiert(), "neues „tanz mal“ hebt die Pause auf")
        pruefe(GA.sprache(momo, "ich kann nicht tanzen") is False and GA.sprache(momo, "du tanzt nicht schlecht") is False, "Aussagen über Tanzen gehen ins Gespräch")
        ok, _ = di.befehl("Tanzen Wippen", "dashboard"); r = GA.tanz_schlag(30, 0.5, "gehirn", d=di)
        pruefe(ok and r and not r[0], "Bibliotheksgeste „Tanzen …“ eines Menschen wird vom Musik-Tanz nicht abgelöst")
        uhr.weiter(20); GA.tanz_ende(); pruefe(di.aktuell is None or not di.beschaeftigt(), "Musik aus: Tanz endet")
    finally:
        GA.DIRIGENT[0] = alt
    # ohne Arme
    uhr2, lauf2 = Uhr(), {"wz": None}
    di2, h2, _ = dirigent(d, uhr2, lauf2, arme_an=False); GA._TANZ.update(bis=-1, figur=None, i_alt=None)
    r = GA.tanz_schlag(0, 0.5, "gehirn", d=di2); pruefe(r and r[0] and not h2.starts[-1]["arme"], "ohne Arme: Kopf tanzt allein")


def test_hand(d):
    print("Hand anbieten")
    uhr, lauf = Uhr(), {"wz": None}
    di, h, ar = dirigent(d, uhr, lauf)
    alt = GA.DIRIGENT[0]; GA.DIRIGENT[0] = di
    try:
        momo = types.SimpleNamespace(rede_gestik=None, gestik_vor=None)
        pruefe(GA.hand_anbieten(momo) and momo.gestik_vor[0] == "Hand geben", "Stand, Arme an: Hand wird zum ersten Ton vorgemerkt")
        momo.rede_gestik = None                          # das macht sprechen() vor dem Sprechen
        pruefe(GA.auftakt(momo) and ar.starts and ar.starts[-1].get("text", "").startswith("rechte Hand"), "erster Ton: Hand geht wirklich los")
        uhr.weiter(20); lauf["wz"] = 0.2; momo.gestik_vor = None
        pruefe(not GA.hand_anbieten(momo) and momo.gestik_vor is None, "beim Gehen: keine Hand (er hält dafür nicht an)")
        lauf["wz"] = None; lauf["sitzt"] = True
        pruefe(not GA.hand_anbieten(momo), "im Sitzen: keine Hand")
        lauf["sitzt"] = False; di.befehl("Winken rechts", "sprache")
        pruefe(not GA.hand_anbieten(momo), "mitten in einer Geste: keine zweite")
    finally:
        GA.DIRIGENT[0] = alt
    di3, _, _ = dirigent(d, Uhr(), {"wz": None}, arme_an=False); GA.DIRIGENT[0] = di3
    try: pruefe(not GA.hand_anbieten(types.SimpleNamespace(rede_gestik=None, gestik_vor=None)), "Arme nicht eingerichtet: keine Hand")
    finally: GA.DIRIGENT[0] = alt


def zustand(t, seq, mode, beine, ziel=None, **mehr):
    z = {"_t": t, "seq": seq, "mode": mode, "fall": False, "sperre": None, "beine": beine, "beine_seq": seq, "feet": [1, 1],
         "beine_ziel": ziel, "beine_alter": 0.1, "beine_einschalt": False}
    z.update(mehr); return z


def test_beine():
    print("Beine spüren")
    import gelenke as G
    ruhe = {n: 0.0 for n in G.BEINE}
    af = K.Anfassen(uhr=lambda: 0.0); t, seq = 0.0, 0
    def schritt(mode, beine, ziel=None, **m):
        nonlocal t, seq
        t += 0.25; seq += 5
        return af.takt([], zustand(t, seq, mode, beine, ziel, **m), t)
    for _ in range(50): ev = schritt("torque_off", ruhe)            # erst nach RM_START_S
    pruefe(ev == [], "stromlos, still: nichts")
    ev = schritt("torque_off", dict(ruhe, left_knee=12.0))
    pruefe(ev and ev[0][:2] == ("angefasst", "left_knee") and ev[0][3] == "hand", f"stromlos: Knie von Hand bewegt erkannt {ev}")
    pruefe("Knie links" in af.lage(t) and "Beine spürst du" in af.lage(t), "Lage nennt das Knie und das Spüren")
    # Stand mit Kraft: Knie trägt (Abweichung 4° fest), Rauschen ±1°: nichts; jemand drückt (+12° mehr): gemeldet
    ziel = dict(ruhe); last = dict(ruhe, left_knee=-4.0, right_knee=-4.0)
    for i in range(20): ev = schritt("stand", {n: v + (0.8 if i % 2 else -0.8) for n, v in last.items()}, ziel)
    pruefe(ev == [], "Stand: Last und Rauschen sind kein Anfassen")
    t += 30
    ev1 = schritt("stand", dict(last, right_knee=-16.5), ziel); ev2 = schritt("stand", dict(last, right_knee=-17.0), ziel)
    pruefe(ev1 == [] and ev2 and ev2[0][1] == "right_knee" and ev2[0][3] == "gegen", f"Stand: Knie wird gedrückt (2 Meldungen) {ev1} {ev2}")
    # Laufen: Rückstand bis 15° ist normal, 30° über 2 Meldungen = hängt fest
    for i in range(12): ev = schritt("walk", dict(ruhe, left_ankle=15.0 if i % 2 else -15.0), ziel)
    pruefe(ev == [], "Laufen: normaler Rückstand hinter der Policy ist nichts")
    t += 30
    ev1 = schritt("walk", dict(ruhe, left_ankle=30.0), ziel); ev2 = schritt("walk", dict(ruhe, left_ankle=31.0), ziel)
    pruefe(ev2 and ev2[0][3] == "haengt", f"Laufen: Bein hängt fest erkannt {ev2}")
    pruefe("kommt gerade ein Bein nicht mit" in af.lage(t) and "jeden Schritt" in af.lage(t), "Lage beim Laufen")
    # veraltet / Sturz
    t += 30; z = zustand(t, seq + 20, "torque_off", dict(ruhe, right_knee=40.0)); z["beine_seq"] = seq - 50
    pruefe(af.takt([], z, t) == [], "alte Bein-Meldung im Zustand wird nicht noch einmal ausgewertet")
    for _ in range(3): schritt("torque_off", ruhe, fall=True)
    pruefe(schritt("torque_off", dict(ruhe, left_hip_pitch=30.0), fall=True) == [], "nach Sturz: Nachsacken ist kein Anfassen")
    t += 30
    for _ in range(4): schritt("stand", ruhe, ziel)
    pruefe(schritt("stand", dict(ruhe, left_knee=-20.0), ziel, beine_einschalt=True) == [], "fährt in die Stehpose: kein Anfassen")
    zt = K.zustand_text(None, None, zustand(t, seq, "stand", ruhe), jetzt=t)
    pruefe("du spürst ihre Stellung" in zt, "Körper-Satz: Beine werden gespürt")


def test_musik_befehl():
    print("Sprache")
    try: import musik
    except Exception as e: print("  (musik.py nicht ladbar:", e, ")"); return
    for t_ in ("hör auf zu tanzen", "nicht mehr tanzen", "stop dancing"):
        pruefe(musik.befehl(t_, True) is None and GA.TANZ_AUS.search(t_), f"„{t_}“: kein Tanzwunsch, Ruhe für die Gesten")
    pruefe(musik.befehl("tanz mal", True) == "tanz", "„tanz mal“ bleibt Tanzwunsch")


if __name__ == "__main__":
    d = GE.laden()
    test_figuren(d); test_tanzen(d); test_hand(d); test_beine(); test_musik_befehl()
    print(f"\n{'ALLES GRÜN' if not FEHLER else str(len(FEHLER)) + ' FEHLGESCHLAGEN'}")
    sys.exit(1 if FEHLER else 0)
