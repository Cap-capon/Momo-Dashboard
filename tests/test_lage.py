#!/usr/bin/env python3
"""Tests für die Seite „Lagesensor“ ohne echten Momo: Einbaulage aus drei Messungen (alle 24 Einbaulagen × verschiedene
eingestellte), Neigung, und der ganze Weg Dashboard → Leitung → Rückenmark 1.3.0 (echter Werkstatt-Code, nachgestellter BNO055).

Aufruf (Mac oder Jetson, Ordner 09_code/inbetriebnahme):  python3 tests/test_lage.py
"""
import os as _os, sys as _sys
if not _os.path.isdir(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "rueckenmark")):
    print("übersprungen: braucht Momo-Spine als Ordner „rueckenmark“ daneben (README, Installation)"); _sys.exit(0)
import itertools, math, os, sys, tempfile, threading, time, types

HIER = os.path.dirname(os.path.abspath(__file__))
IB = os.path.dirname(HIER)
RM = os.path.normpath(os.path.join(IB, "..", "rueckenmark"))
sys.path[:0] = [IB, RM]
if "serial" not in sys.modules:
    sys.modules["serial"] = types.SimpleNamespace(Serial=None, SerialException=Exception)

import lage_werkstatt as LW    # noqa: E402
import rueckenmark as R        # noqa: E402

FEHLER = []


def check(name, ok, info=""):
    print(("  ok    " if ok else "  FEHLT ") + name + ("" if ok else f"\n        {info}"))
    if not ok: FEHLER.append(name)


def remap(achsen, chip):
    """adafruit axis_remap auf einen Chip-Vektor anwenden: Momo-Achse b = Vorzeichen × Chip-Achse achsen[b]."""
    return [(-1 if achsen[3 + b] else 1) * chip[achsen[b]] for b in range(3)]


def drehungen():
    """Alle 24 rechtshändigen Lagen des Chips im Körper: Matrix Chip → Momo als (Quelle, Vorzeichen) je Momo-Achse."""
    for perm in itertools.permutations(range(3)):
        for vz in itertools.product((1, -1), repeat=3):
            m = [[0] * 3 for _ in range(3)]
            for b in range(3): m[b][perm[b]] = vz[b]
            if round(LW._det(m)) == 1: yield perm, vz


def schwerkraft(vorn_grad, links_grad, g=9.81):
    """Was der Beschleunigungsmesser in Momos Achsen zeigt (x vorn, y links, z oben), gekippt nach vorn bzw. links."""
    a, b = math.radians(vorn_grad), math.radians(links_grad)
    return [-g * math.sin(a), -g * math.sin(b) * math.cos(a), g * math.cos(a) * math.cos(b)]


def chip_aus_koerper(perm, vz, k):
    """Momo-Vektor → Chip-Vektor, wenn Momo-Achse b = vz[b] × Chip-Achse perm[b]."""
    c = [0.0] * 3
    for b in range(3): c[perm[b]] = vz[b] * k[b]
    return c


def mathe():
    print("Einbaulage rechnen")
    eingestellt = [(0, 1, 2, 0, 0, 0), (0, 2, 1, 1, 0, 0), (1, 0, 2, 1, 1, 0), (2, 1, 0, 0, 1, 1)]
    falsch, n = [], 0
    for perm, vz in drehungen():
        for akt in eingestellt:
            mess = {s: remap(akt, chip_aus_koerper(perm, vz, schwerkraft(*w))) for s, w in (("auf", (0, 0)), ("vor", (30, 0)), ("links", (0, 30)))}
            v = LW.achsen_vorschlag(akt, mess["auf"], mess["vor"], mess["links"]); n += 1
            if not v["ok"]: falsch.append((perm, vz, akt, v)); continue
            k = remap(v["achsen"], chip_aus_koerper(perm, vz, schwerkraft(10, -20)))
            soll = schwerkraft(10, -20)
            if any(abs(x - y) > 1e-6 for x, y in zip(k, soll)): falsch.append((perm, vz, akt, v["achsen"]))
            if v["stimmt"] != (remap(akt, chip_aus_koerper(perm, vz, [1, 2, 3])) == [1, 2, 3]): falsch.append(("stimmt", perm, vz, akt))
    check(f"alle 24 Einbaulagen × {len(eingestellt)} Einstellungen: Vorschlag macht x vorn, y links, z oben ({n} Fälle)", not falsch, falsch[:3])

    akt = (0, 2, 1, 1, 0, 0)
    auf, vor, li = schwerkraft(0, 0), schwerkraft(30, 0), schwerkraft(0, 30)
    v = LW.achsen_vorschlag([0, 1, 2, 0, 0, 0], auf, vor, li)
    check("passt schon: stimmt=True, keine Änderung", v["ok"] and v["stimmt"] and v["achsen"] == [0, 1, 2, 0, 0, 0], v)
    v = LW.achsen_vorschlag(akt, auf, vor, schwerkraft(0, -30))
    check("nach rechts statt links gekippt: Spiegelbild erkannt, kein Vorschlag", not v["ok"] and "passen nicht zusammen" in v["grund"], v)
    v = LW.achsen_vorschlag(akt, schwerkraft(40, 0), vor, li)
    check("aufrecht schief gemessen: abgelehnt", not v["ok"] and "nicht gerade" in v["grund"], v)
    v = LW.achsen_vorschlag(akt, auf, schwerkraft(5, 0), li)
    check("zu wenig nach vorn gekippt: abgelehnt", not v["ok"] and "Bauch" in v["grund"], v)
    v = LW.achsen_vorschlag(akt, auf, vor, vor)
    check("zweimal nach vorn gekippt: abgelehnt", not v["ok"], v)
    hi, re_ = schwerkraft(-30, 0), schwerkraft(0, -30)
    v = LW.achsen_vorschlag(akt, auf, vor, li, hi, re_); check("Gegenprobe hinten und rechts passt", v["ok"], v)
    v = LW.achsen_vorschlag(akt, auf, vor, li, vor, re_); check("hinten wie vorn gekippt wird bemerkt", not v["ok"] and "Rücken" in v["grund"], v)
    v = LW.achsen_vorschlag(akt, auf, vor, li, hi, li); check("rechts wie links gekippt wird bemerkt", not v["ok"] and "Rechte Seite" in v["grund"], v)
    v = LW.achsen_vorschlag(akt, auf, vor, li, hi, schwerkraft(0, -4)); check("rechts zu wenig gekippt wird bemerkt", not v["ok"] and "Rechte Seite" in v["grund"], v)

    print("Neigung")
    n = LW.neigung(schwerkraft(20, 0))
    check("20° nach vorn → vorn +20, links 0", abs(n["vorn"] - 20) < 0.2 and abs(n["links"]) < 0.2, n)
    n = LW.neigung(schwerkraft(0, -15))
    check("15° nach rechts → links −15", abs(n["links"] + 15) < 0.2 and abs(n["vorn"]) < 0.2, n)
    check("ohne Schwerkraft (Sensor liefert 0) → keine Neigung", LW.neigung([0, 0, 0]) is None)


class Chip:
    """BNO055 mit Einbaulage: liefert die Schwerkraft der aktuellen Haltung, durch den eingestellten axis_remap."""
    def __init__(self, perm, vz):
        self.perm, self.vz, self.haltung = perm, vz, (0, 0)
        self.axis_remap = (0, 1, 2, 0, 0, 0)
        self.calibration_status = (0, 3, 1, 0)
        self.offsets_accelerometer, self.offsets_gyroscope, self.offsets_magnetometer = (-12, 30, -5), (1, -2, 0), (200, -150, 80)
        self.euler = (0.0, 0.0, 0.0)

    def acc(self): return remap(self.axis_remap, chip_aus_koerper(self.perm, self.vz, schwerkraft(*self.haltung)))


class Imu:
    def __init__(self, chip): self.imu = chip
    null = None
    def get_data(self): return {"accelero": R.L.drehen(self.null, self.imu.acc()), "accelero_roh": self.imu.acc(), "gyro": [0.0, 0.0, 0.0]}


class Leitung:
    """Leitung Jetson ↔ Rückenmark ohne UART: jede Nachricht geht sofort durch den echten Rückenmark-Code."""
    def __init__(self, hw):
        self.hw, self.modus, self.ein = hw, "stand", []
    def senden(self, m):
        if m.get("t") == "cmd": self.modus = m["mode"]
        elif m.get("t") == "werkstatt": self.ein += self.hw.werkstatt(m, time.monotonic(), self.modus)
    def lesen(self):
        aus, self.ein = self.ein, []
        return aus
    def schliessen(self): pass


def warte(bed, s=4.0):
    ende = time.time() + s
    while time.time() < ende:
        if bed(): return True
        time.sleep(0.02)
    return False


def ganzer_weg():
    print("Ganzer Weg Dashboard → Rückenmark (nachgestellter Sensor, falsch eingebaut)")
    tmp = tempfile.mkdtemp()
    k = R.lade_konfig(os.path.join(RM, "rueckenmark.json"))
    k["imu_kalibrierung"] = os.path.join(tmp, "imu_calib_data.pkl")
    R.HIER = tmp
    hw = R.PiHardware(k)
    chip = Chip((1, 2, 0), (1, -1, -1))
    hw.imu = Imu(chip)
    lt = Leitung(hw)
    w = LW.LageWerkstatt(lambda: lt, ordner=tmp, zustand_rm={"feet": [1, 0], "mode": "stand"})

    check("ohne Start: Kalibrieren verlangt Einrichten", "Einrichten" in w.aktion("kalib_speichern", {})["fehler"])
    check("anschauen startet", w.aktion("anschauen", {})["ok"])
    check("anschauen schickt keinen Fahrbefehl", lt.modus == "stand")
    check("Messwerte kommen an", warte(lambda: w.zustand()["acc"] is not None), w.zustand())
    z = w.zustand()
    check("Kalibrierstand in Alltagsworten", [s["name"] for s in z["kalib"]] == ["System", "Kreisel", "Beschleunigung", "Kompass"], z["kalib"])
    check("Fußschalter aus dem Zustand des Rückenmarks", z["fuesse"] == [1, 0], z["fuesse"])
    check("im Anschauen: Messen abgelehnt", w.aktion("messen", {"schritt": "aufrecht"})["ok"] is False)

    check("einrichten startet", w.aktion("einrichten", {})["ok"])
    check("einrichten schickt torque_off", warte(lambda: lt.modus == "torque_off"))
    r = w.aktion("kalib_speichern", {})
    check("Speichern vor fertiger Kalibrierung abgelehnt (Grund vom Rückenmark)", not r["ok"] and "noch nicht fertig" in r["fehler"], r)
    chip.calibration_status = (3, 3, 3, 3)
    r = w.aktion("kalib_speichern", {})
    check("Speichern bei 3/3/3", r["ok"], r)
    check("Datei auf dem Pi und Kopie auf dem Jetson", os.path.exists(k["imu_kalibrierung"]) and w.kopie()["werte"]["offsets_gyroscope"] == [1, -2, 0], w.kopie())
    chip.offsets_gyroscope = (0, 0, 0)
    r = w.aktion("kalib_zurueck", {})
    check("Kopie zurückspielen schreibt den Chip", r["ok"] and chip.offsets_gyroscope == (1, -2, 0), r)

    for schritt, haltung in (("aufrecht", (0, 0)), ("vorn", (85, 0)), ("hinten", (-80, 5)), ("links", (0, 85)), ("rechts", (5, -80))):
        chip.haltung = haltung
        w.aktion("messen", {"schritt": schritt})
        check(f"Messung {schritt} fertig und ruhig", warte(lambda: (w.zustand()["messung"].get(schritt) or {}).get("ruhig")), w.zustand()["messung"])
    v = w.zustand()["vorschlag"]
    check("falsche Einbaulage erkannt", v and v["ok"] and not v["stimmt"], v)
    r = w.aktion("achsen_uebernehmen", {})
    check("Übernehmen geht an Chip und Rückenmark", r["ok"], r)
    z = w.zustand()
    check("nach dem Übernehmen bleiben alle fünf Lagen gemessen, Einbaulage stimmt", len(z["messung"]) == 5 and z["vorschlag"]["stimmt"] and z["einbau_stand"], z)
    w2 = LW.LageWerkstatt(lambda: lt, ordner=tmp, zustand_rm={}); w2.aktion("anschauen", {})
    check("nach einem Neustart steht es noch da", warte(lambda: w2.zustand()["einbau_stand"] and len(w2.zustand()["messung"]) == 5), w2.zustand())
    w2.aktion("beenden", {})
    chip.haltung = (12, -8)
    check("danach zeigt die Neigung die echte Haltung", warte(lambda: (lambda n: n and abs(n["vorn"] - 12) < 0.5 and abs(n["links"] + 8) < 0.5)(w.zustand()["neigung"])), w.zustand()["neigung"])
    for schritt, haltung in (("aufrecht", (0, 0)), ("vorn", (85, 0)), ("hinten", (-80, 5)), ("links", (0, 85)), ("rechts", (5, -80))):
        chip.haltung = haltung; w.aktion("messen", {"schritt": schritt})
        warte(lambda: (w.zustand()["messung"].get(schritt) or {}).get("ruhig"))
    v = w.zustand()["vorschlag"]
    check("Probe danach: Einbaulage stimmt", v and v["ok"] and v["stimmt"], v)
    chip.haltung = (3.7, 2.5)
    check("schiefer Sensor im Ständer zeigt 3,7° und 2,5°", warte(lambda: abs(w.zustand()["neigung"]["vorn"] - 3.7) < 0.1), w.zustand()["neigung"])
    r = w.aktion("null", {})
    check("Auf 0 stellen: danach steht 0/0 da", r["ok"] and warte(lambda: w.zustand()["neigung"] == {"vorn": 0.0, "links": 0.0}), (r, w.zustand()["neigung"]))
    check("die Seite nennt, was ausgeglichen ist", abs(w.zustand()["null"]["vorn"] - 3.7) < 0.1 and abs(w.zustand()["null"]["links"] - 2.5) < 0.1, w.zustand()["null"])
    check("zweimal drücken verdoppelt nichts", w.aktion("null", {})["ok"] and abs(hw.k["lage_null"][0] + 0.0645) < 0.001, hw.k["lage_null"])
    chip.haltung = (25, 0); r = w.aktion("null", {})
    check("viel zu schief: abgelehnt, alter Abgleich bleibt", not r["ok"] and "zu schief" in r["fehler"] and abs(hw.k["lage_null"][0] + 0.0645) < 0.001, r)
    chip.haltung = (3.7, 2.5)
    check("zurücknehmen zeigt wieder den rohen Wert", w.aktion("null", {"aus": True})["ok"] and warte(lambda: w.zustand()["null"] is None and abs(w.zustand()["neigung"]["vorn"] - 3.7) < 0.1), w.zustand())
    w.aktion("anschauen", {}); check("nur beim Einrichten", "Einrichten" in w.aktion("null", {})["fehler"]); w.aktion("einrichten", {})
    alt = LW.LageWerkstatt(lambda: lt, ordner=tmp); alt.leitung, alt.art, alt.lage = lt, "einrichten", {"ok": True, "acc": [0, 0, 9.8]}
    check("altes Rückenmark: klare Ansage", "erst den Pi aktualisieren" in alt.aktion("null", {})["fehler"])
    check("beenden", w.aktion("beenden", {})["ok"] and w.zustand()["art"] is None)


class LeitungRM(Leitung):
    """Wie Leitung, dazu gesundheit (beantwortet das Rückenmark selbst) und ein nachgestellter Neustart mit „ready“."""
    def __init__(self, hw, rm):
        super().__init__(hw); self.rm = rm; self.neustarts = 0
    def senden(self, m):
        if m.get("op") == "gesundheit": self.ein.append(self.rm.gesundheit()); return
        super().senden(m)
        if m.get("op") == "neustart" and self.ein and self.ein[-1].get("ok"):
            self.neustarts += 1; self.modus = "torque_off"
            threading.Timer(0.3, lambda: self.ein.append({"t": "ready", "fw": R.FW})).start()


def lesefehler():
    print("Falsch gelesene Werte und Gelenk-Hinweis")
    m, s = LW.mittel([(-1.0, -0.4, 9.95)] * 6 + [(-2.28, -0.4, 9.95)] * 2)
    check("zwei Sprünge um 1,28 m/s² stören die Messung nicht", abs(m[0] + 1.0) < 0.01 and s < 0.1, (m, s))
    check("echtes Wackeln bleibt unruhig", LW.mittel([((-1) ** i * 1.0, 0, 9.8) for i in range(8)])[1] > LW.RUHIG_STD)
    import gelenke_werkstatt as GW
    g = GW.Werkstatt(ordner=tempfile.mkdtemp(), leitung_fabrik=lambda: None); g.weg = {"left_hip_roll": {"min": -7.7, "max": -2.3}, "left_hip_yaw": {"min": -4.0, "max": -4.0}}
    h = lambda n: g.aktion("richtung", {"gelenk": n, "bewegt": False})["fehler"]
    check("Hinweis nennt die gemessene Bewegung", "5° bewegt" in h("left_hip_roll"), h("left_hip_roll"))
    check("Hinweis: gemessen, nicht bewegt", "nicht bewegt" in h("left_hip_yaw") and "Kabel" not in h("left_hip_yaw"), h("left_hip_yaw"))
    check("Hinweis ohne Messung", "Nicht gemessen" in h("left_knee"), h("left_knee"))


def bewegung():
    print("Seite Bewegung → Rückenmark (Einstellungen, Neustart, Zustand)")
    import bewegung_werkstatt as BW, shutil
    tmp = tempfile.mkdtemp()
    shutil.copy(os.path.join(RM, "rueckenmark.json"), tmp)
    R.HIER = tmp
    k = R.lade_konfig(os.path.join(RM, "rueckenmark.json"))
    hw = R.PiHardware(k)
    rm = R.Rueckenmark(k, hw, None)
    lt = LeitungRM(hw, rm)
    w = BW.BewegungWerkstatt(lambda: lt, zustand_rm={"mode": "stand"})
    z = w.zustand()
    check("verbunden, alle Felder der Seite kennt das Rückenmark", z["verbunden"] and len(z["felder"]) == len(BW.FELDER), (z.get("fehler"), len(z.get("felder", []))))
    f = {x["name"]: x for x in z["felder"]}
    check("Feld zeigt Vorgabe und Wert", f["herzschlag_s"]["vorgabe"] == 0.5 and f["herzschlag_s"]["wert"] == 0.5 and not f["herzschlag_s"]["eigen"], f["herzschlag_s"])
    check("Trainingswerte nur zur Ansicht", all(f[n]["schema"]["art"] == "fest" for n in ("kp", "kd", "action_scale", "filter_hz", "max_motor_rad_s", "phase_versatz")) and f["kp"]["wert"] == 30)
    check("Laufen freigeben ist Schalter auf der Seite, ab Werk aus (17.12.)", f["laufen_frei"]["schema"]["art"] == "schalter" and f["laufen_frei"]["vorgabe"] is False, f.get("laufen_frei"))
    g = w.zustand("gesundheit")
    check("Zustand liefert Takt und Temperaturen", g["verbunden"] and "takt_soll_hz" in g["gesundheit"], g)
    r = w.aktion("speichern", {"werte": {"kp": 24}})
    check("fester Wert: abgelehnt mit Grund, kein Neustart", not r["ok"] and "kp" in r["fehler"] and lt.neustarts == 0, r)
    r = w.aktion("speichern", {"werte": {"herzschlag_s": 0.6, "hochgehoben_halt": True}})
    check("gültig: gespeichert, stromlos, neu gestartet", r["ok"] and r.get("neu_gestartet") and lt.neustarts == 1 and lt.modus == "torque_off", r)
    f = {x["name"]: x for x in w.zustand()["felder"]}
    check("danach als geändert markiert", f["herzschlag_s"]["eigen"] and f["herzschlag_s"]["wert"] == 0.6 and f["hochgehoben_halt"]["wert"] is True, f["herzschlag_s"])
    r = w.aktion("speichern", {"werte": {"herzschlag_s": {"vorgabe": True}}})
    f = {x["name"]: x for x in w.zustand()["felder"]}
    check("Vorgabe zurück", r["ok"] and not f["herzschlag_s"]["eigen"] and f["herzschlag_s"]["wert"] == 0.5 and f["hochgehoben_halt"]["eigen"], f["herzschlag_s"])
    print("Schutzschalter gelten sofort, er bleibt stehen (18.12.2026)")
    import einstellungen
    einstellungen.DATEI, alt = os.path.join(tmp, "einstellungen.json"), einstellungen.DATEI
    lt.modus, n = "stand", lt.neustarts; w.zustand_rm = {"mode": "stand"}
    r = w.aktion("speichern", {"werte": {"laufen_frei": True}})
    check("Laufen erlauben im Stehen: gilt sofort, kein Neustart, nicht stromlos", r["ok"] and r.get("sofort") and hw.k["laufen_frei"] is True and lt.neustarts == n and lt.modus == "stand", r)
    r = w.aktion("ort", {"ort": "staender"}); z = w.zustand()
    check("Im Ständer: Hochheben hält nicht an, Arme frei, steht weiter", r["ok"] and z["ort"] == "staender" and hw.k["hochgehoben_halt"] is False and einstellungen.wert("im_staender") is True and lt.modus == "stand", (r, z["ort"]))
    r = w.aktion("ort", {"ort": "boden"}); z = w.zustand()
    check("Auf dem Boden: umgekehrt, ebenfalls ohne Neustart", r["ok"] and z["ort"] == "boden" and hw.k["hochgehoben_halt"] is True and einstellungen.wert("im_staender") is False and lt.neustarts == n, (r, z["ort"]))
    r = w.aktion("speichern", {"werte": {"mitschrift": True}}); f = {x["name"]: x for x in w.zustand()["felder"]}["mitschrift"]
    check("Läufe mitschreiben: ab Werk aus, gilt sofort, ohne Neustart", f["vorgabe"] is False and r.get("sofort") and hw.k["mitschrift"] is True and lt.neustarts == n, (r, f))
    lt.modus = "walk"; r = w.aktion("ort", {"ort": "staender"})
    check("beim Laufen abgelehnt, nichts halb umgestellt", not r["ok"] and einstellungen.wert("im_staender") is False and hw.k["hochgehoben_halt"] is True, r)
    R.E.SOFORT, sofort = (), R.E.SOFORT; lt.modus = "stand"; r = w.aktion("ort", {"ort": "staender"})
    check("altes Rückenmark, Beine an: abgelehnt statt stromlos", not r["ok"] and "zu alt" in r["fehler"] and lt.modus == "stand", r)
    R.E.SOFORT = sofort; einstellungen.DATEI = alt



def lenk_trimm():
    print("Lenk-Ausgleich (Jetson, vor der Leitung)")
    import json, bewegung_werkstatt as BW, lenk_trimm as LT, rueckenmark_leitung as RL
    tmp = tempfile.mkdtemp()
    raus = []
    neu = lambda: LT.LenkTrimm(tmp)
    t = neu()
    lt = RL.Leitung(geraet=types.SimpleNamespace(write=lambda z: raus.append(json.loads(z))), trimm=t)
    def wz(vx, w=0.0, mode="walk"):
        lt.abo().senden({"t": "cmd", "mode": mode, "vx": vx, "vy": 0.0, "wz": w}); return raus[-1]["wz"]
    check("ohne Datei aus: alles unverändert", [wz(v) for v in (0.05, 0.1, 0.15)] == [0, 0, 0] and not t.zustand()["an"])
    w = BW.BewegungWerkstatt(lambda: None, trimm=t)
    n = len(raus); r = w.aktion("trimm", {"wz": list(LT.START)})
    check("Übernehmen schickt nichts ans Rückenmark (kein torque_off)", r["ok"] and len(raus) == n, r)
    check("Startwerte an den drei Tempi", [wz(v) for v in (0.05, 0.1, 0.15)] == [0.04, 0.05, 0.06])
    check("dazwischen linear, darunter gegen 0, darüber gehalten", [wz(v) for v in (0.075, 0.125, 0.025, 0.3)] == [0.045, 0.055, 0.02, 0.06])
    check("Stand, Drehen auf der Stelle und rückwärts ohne Ausgleich", [wz(0.0), wz(0.0, 0.5), wz(-0.1)] == [0, 0.5, 0])
    check("Kurve: addiert zum Befehl", wz(0.1, -0.3) == -0.25)
    check("nur im Modus walk", wz(0.1, 0.0, "stand") == 0)
    m = {"t": "cmd", "mode": "walk", "vx": 0.1, "wz": 0.0}; lt.senden(m)
    check("die Nachricht des Absenders bleibt unverändert", m["wz"] == 0.0)
    check("ungültige Zahl geht unverändert ans Rückenmark (verwirft sie)", t.anwenden({"t": "cmd", "mode": "walk", "vx": float("nan"), "wz": 0.0})["wz"] == 0.0)
    lt.senden({"t": "werkstatt", "op": "lage"}); check("andere Nachrichten unverändert", raus[-1] == {"t": "werkstatt", "op": "lage"})
    for falsch in ([0.11, 0, 0], [0, 0], [0, 0, float("nan")], [0, 0, True], None, "0"):
        check(f"abgelehnt: {falsch}", not w.aktion("trimm", {"wz": falsch})["ok"] and t.werte == LT.START)
    check("bleibt nach dem Neustart des Jetson", neu().werte == LT.START)
    for inhalt in ('{"wz": [0.5, 0, 0]}', "[1]", "kaputt"):
        with open(t.pfad, "w") as f: f.write(inhalt)
        k = neu(); check(f"kaputte Datei {inhalt}: aus und gemeldet", k.werte == (0, 0, 0) and k.fehler, k.fehler)


if __name__ == "__main__":
    mathe()
    ganzer_weg()
    lesefehler()
    bewegung()
    lenk_trimm()
    print("\n" + ("ALLES GRÜN" if not FEHLER else f"{len(FEHLER)} FEHLT: " + "; ".join(FEHLER)))
    sys.exit(1 if FEHLER else 0)
