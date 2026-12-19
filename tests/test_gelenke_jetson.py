import shutil
#!/usr/bin/env python3
"""Einrichten von Hals, Kopf und Armen am Jetson (gelenke_jetson.py, gelenke_werkstatt.py, Pausen in hals.py/arme.py) gegen nachgebildete
Servos. Aufruf: python3 tests/test_gelenke_jetson.py"""
import re, json, os, sys, tempfile, threading, time, types

HIER = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HIER, ".."))
try: import serial  # noqa: F401
except ImportError: sys.modules["serial"] = types.ModuleType("serial")
import gelenke as G, hals as H, arme as A, gelenke_werkstatt as W, gelenke_jetson as J   # noqa: E402
FEHLER = []


def check(name, ok, info=""):
    print(("  ok    " if ok else "  FEHLT ") + name + ("" if ok else f"\n        {str(info)[:600]}"))
    if not ok: FEHLER.append(name)


def warte(bed, s=6.0):
    ende = time.time() + s
    while time.time() < ende:
        if bed(): return True
        time.sleep(0.02)
    return False


class Bus:
    """STS-Servos: folgt dem Ziel mit Rest durch Reibung, nur mit Drehmoment. log: jede Schreibung."""
    def __init__(self, ids, stumm=(), klemmt=()):
        self.pos, self.ziel, self.an, self.log = {i: 2048.0 for i in ids if i not in stumm}, {}, {}, []
        self.vers, self.zu, self.klemmt, self.spur, self.gleich, self.sperre = {}, {}, set(klemmt), {}, 0, threading.Lock(); self.nachlauf, self.t_ziel = set(), {}; self.kraft_fest = set()      # kraft_fest: bestätigt das Abschalten, behält aber Kraft
    def ping(self, i): return i in self.pos
    def lesen_u16(self, i, r):
        if i not in self.pos: return None
        if r == J.R_VERSATZ: return self.vers.get(i, 0)
        if self.an.get(i) and i not in self.klemmt:
            d = self.ziel.get(i, self.pos[i]) - self.pos[i]
            if abs(d) > 15: self.pos[i] += d - (15 if d > 0 else -15)
        self.spur.setdefault(i, []).append(self.pos[i]); return int(round(self.pos[i]))
    def lesen_u8(self, i, r): return None if i not in self.pos else self.an.get(i, 0) if r == J.R_DREHMOMENT else 30
    def schreiben(self, i, r, w):
        self.log.append((i, r, w[0]))
        if r == J.R_EPROM: self.zu[i] = w[0]
        if r == J.R_DREHMOMENT:
            if w[0] == 0 and i in self.nachlauf and time.time() - self.t_ziel.get(i, 0) < 0.02: threading.Timer(0.01, self.an.__setitem__, (i, 1)).start()      # Kraft kommt kurz nach dem Abschalten zurück
            self.an[i] = w[0] or int(i in self.kraft_fest); self.gleich = max(self.gleich, sum(map(bool, self.an.values())))
        return i in self.pos
    def id_setzen(self, alt, neu):
        if alt not in self.pos or (neu in self.pos and neu != alt): return False, "belegt oder stumm"
        for d in (self.pos, self.vers, self.zu, self.an):
            if alt in d: d[neu] = d.pop(alt)
        self.log.append((alt, "id", neu)); return True, "ok"
    def schreiben_u16(self, i, r, w):
        if r == J.R_VERSATZ:
            f = lambda x: -(x & 2047) if x & 2048 else x
            if self.zu.get(i) == 0: self.pos[i] = (self.pos[i] + f(self.vers.get(i, 0)) - f(w)) % 4096; self.vers[i] = w
            self.log.append((i, r, w)); return True
        self.ziel[i] = w; self.t_ziel[i] = time.time(); self.log.append((i, r, w)); return i in self.pos


class Leitung:
    def __init__(self): self.raus, self.alle = [], []
    def senden(self, m):
        self.alle.append(m)
        if m.get("op") == "lesen": self.raus.append({"t": "werkstatt", "op": "lesen", "ok": True, "servo_grad": {n: 1.5 for n in G.BEINE}})
    def lesen(self): r, self.raus = self.raus, []; return r
    def schliessen(self): pass


def einrichten(w, bus, namen, gruppen):
    """Ganzer Weg über die Seite: Richtung, Null, Grenzen, Probefahrt, Speichern."""
    aus = {}
    for n in namen:
        bus.pos[G.BAUPLAN[n][0]] = 2048 + sum(G.MODELL_GRAD[n]) / 2 * G.SCHRITTE_JE_GRAD
        time.sleep(0.02); r = w.aktion("wackeln", {"gelenk": n})
        if not r["ok"]: aus[n] = r; continue
        warte(lambda: w.weg_n is None); w.aktion("richtung", {"gelenk": n, "bewegt": True, "plus": r["grad"] > 0})
    for n in namen: bus.pos[G.BAUPLAN[n][0]] = 2048 + 20
    time.sleep(0.6)
    for g in gruppen: aus[g] = w.aktion("null", {"gruppe": g})
    for n in namen:
        w.aktion("messen_start", {"gelenk": n}); lo, hi = G.MODELL_GRAD[n]
        for v in (lo - 6, hi + 6): bus.pos[G.BAUPLAN[n][0]] = 2068 + v * G.SCHRITTE_JE_GRAD; time.sleep(0.6)
        r = w.aktion("messen_fertig", {"gelenk": n}); aus[n + "_m"] = r
        bus.pos[G.BAUPLAN[n][0]] = 2068 + (lo + hi) / 2 * G.SCHRITTE_JE_GRAD
    return aus


def scharf(tmp):
    print("Schalter und Grafik")
    k, ar = Bus(range(30, 34)), Bus(list(range(50, 55)) + list(range(60, 65)), stumm=(50, 60))
    geraete = {"kopf": types.SimpleNamespace(bus=k, bl=threading.Lock(), werkstatt=lambda an: None), "arme": types.SimpleNamespace(bus=ar, bl=threading.Lock(), werkstatt=lambda an: None),
               "antennen": types.SimpleNamespace(bus=Bus((40, 41)), bl=threading.Lock(), werkstatt=lambda an: None)}
    lt = Leitung(); stumm = ["left_knee"]
    lt.senden = lambda m: lt.raus.append({"t": "werkstatt", "op": "lesen", "ok": True, "servo_grad": {n: 1.5 for n in G.BEINE if n not in stumm}, "stumm": stumm}) if m.get("op") == "lesen" else None
    w = W.Werkstatt(ordner=tempfile.mkdtemp(dir=tmp), leitung_fabrik=lambda: lt, live=None, geraet=geraete.get)
    z = w.zustand(); check("aus: alle 26 Servos in der Grafik, keiner geprüft", len(z["alle"]) == 26 and {g["da"] for g in z["alle"]} == {None} and all(g["sichtbar"] for g in z["alle"]))
    check("jede Nummer genau einmal", len({g["id"] for g in z["alle"]}) == 26)
    check("aus: Suchen und Bewegen gehen nicht", not w.aktion("suchen", {})["ok"] and not w.aktion("wackeln", {"gelenk": "left_ankle"})["ok"])
    check("scharf schalten", w.aktion("starten", {})["ok"]); warte(lambda: w.da.get("left_knee") is False)
    z = w.zustand(); weg = {g["id"] for g in z["alle"] if g["da"] is False}
    check("stumme Servos einzeln erkannt, die anderen 23 sind da", weg == {23, 50, 60} and sum(g["da"] is True for g in z["alle"]) == 23, weg)
    check("scharf schalten bewegt nichts", not k.log and not ar.log and not k.an and not ar.an, (k.log, ar.log))
    check("kein falscher Grund bei einem stummen Knie", z["gruende"] == [], z["gruende"])
    check("stummes Knie wird nicht bewegt", "Nummer 23" in w.aktion("wackeln", {"gelenk": "left_knee"})["fehler"])
    stumm.clear(); ar.pos.update({50: 2048.0, 60: 2048.0}); w.aktion("suchen", {}); warte(lambda: w.da.get("left_knee"))
    check("nach dem Kabelstecken: alle 26 da", all(g["da"] for g in w.zustand()["alle"]))
    lt.senden = lambda m: lt.raus.append({"t": "werkstatt", "op": "lesen", "ok": False, "grund": "Servo-Bus fehlt"}) if m.get("op") == "lesen" else None
    check("Bein-Bus weg: Seite nennt den Grund", warte(lambda: any("Servo-Bus fehlt" in g for g in w.zustand()["gruende"])), w.zustand()["gruende"])
    w.beenden(); check("Schalter aus: nicht mehr verbunden", not w.zustand()["verbunden"])
    lt.senden = lambda m: None; w.aktion("starten", {}); w.gestartet -= 5
    check("Pi still: Seite nennt den Pi", any("Pi" in g for g in w.zustand()["gruende"]), w.zustand()["gruende"]); w.beenden()


def tauschen(tmp):
    """Schulter 50 saß rechts, 60 links. Nummern tauschen über die Seite, ohne Bewegung."""
    print("Arme seitenverkehrt"); ar = Bus(list(range(50, 55)) + list(range(60, 65))); ar.pos.update({50: 1000.0, 60: 3000.0}); ar.vers.update({50: 85, 60: 7})
    lt = Leitung(); w = W.Werkstatt(ordner=tempfile.mkdtemp(dir=tmp), leitung_fabrik=lambda: lt, live=None,
                                    geraet={"arme": types.SimpleNamespace(bus=ar, bl=threading.Lock(), werkstatt=lambda an: None)}.get)
    w.aktion("starten", {}); w.aktion("bereich", {"bereich": "arme"}); time.sleep(0.4)
    w.entwurf["gelenke"]["arm_l_1"].update({"richtung": -1}); w.entwurf["gelenke"]["arm_l_1"]["geprueft"]["richtung"] = True
    check("Beine lassen sich nicht tauschen", not w.aktion("tauschen", {"gelenk": "left_knee"})["ok"])
    r = w.aktion("tauschen", {"gelenk": "arm_l_1"})
    check("50 und 60 getauscht, Mitte wandert mit", r["ok"] and ar.pos[50] == 3000.0 and ar.pos[60] == 1000.0 and ar.vers[50] == 7 and ar.vers[60] == 85, (r, ar.pos, ar.vers))
    check("keine Zwischennummer bleibt übrig, nichts bewegt", sorted(ar.pos) == list(range(50, 55)) + list(range(60, 65)) and not any(ar.an.values()) and not ar.ziel)
    e = w.entwurf["gelenke"]
    check("beide Schultern wieder offen, Richtung vergessen", all(e[n]["richtung"] is None and not any(e[n]["geprueft"].values()) for n in ("arm_l_1", "arm_r_1")))
    check("Ellbogen bleibt unberührt", 52 in ar.pos and 62 in ar.pos)
    del ar.pos[61]; check("stummes Gegenstück: abgelehnt, nichts geändert", not w.aktion("tauschen", {"gelenk": "arm_l_2"})["ok"] and 51 in ar.pos and 250 not in ar.pos)
    ar.pos[61] = 2048.0; echt = ar.id_setzen; n0 = [0]
    def bricht(alt, neu): n0[0] += 1; return (False, "keine Antwort") if n0[0] == 2 else echt(alt, neu)
    ar.id_setzen = bricht; r = w.aktion("tauschen", {"gelenk": "arm_l_3"})
    check("Abbruch mitten im Tausch: alles zurück", not r["ok"] and 52 in ar.pos and 62 in ar.pos and not any(250 >= i > 200 for i in ar.pos), (r, sorted(ar.pos)))
    w.beenden()


def alle_null(tmp):
    """Arme wie im Bild, alle auf einmal auf 0; Greifer zu am Ende des Bereichs, Schulter andersherum eingebaut."""
    print("Alle Arme auf 0"); ar = Bus(list(range(50, 55)) + list(range(60, 65)))
    ar.pos.update({50: 27.0, 60: 3988.0, 54: 2100.0, 64: 1990.0}); ar.vers.update({50: 85, 60: 85})
    lt = Leitung(); w = W.Werkstatt(ordner=tempfile.mkdtemp(dir=tmp), leitung_fabrik=lambda: lt, live=None,
                                    geraet={"arme": types.SimpleNamespace(bus=ar, bl=threading.Lock(), werkstatt=lambda an: None)}.get)
    w.aktion("starten", {}); w.aktion("bereich", {"bereich": "arme"}); time.sleep(0.4)
    r = w.aktion("mitte_alle", {}); time.sleep(0.9); z = w.zustand(); g = {x["name"]: x for x in z["gelenke"]}
    check("alle zehn auf 2048, nichts bewegt", r["ok"] and all(abs(ar.pos[i] - 2048) < 1 for i in ar.pos) and not any(ar.an.values()) and not ar.ziel, (r, ar.pos))
    check("Nullstellung gilt als geprüft, keine Schwenkprobe", all(g[n]["geprueft"]["null"] and not g[n]["mitte"] for n in A.ARME), g["arm_l_1"])
    check("Greifer zu: Bewegen erst nach dem Öffnen", "Mitte drehen" in (w.aktion("wackeln", {"gelenk": "arm_r_5"})["fehler"] or ""))
    ar.pos[64] = 2048 + 40 * G.SCHRITTE_JE_GRAD; time.sleep(0.6); g = {x["name"]: x for x in w.zustand()["gelenke"]}
    check("andersherum eingebauter Greifer: Grün gespiegelt", g["arm_r_5"]["frei"] == [15.0, 75.0], g["arm_r_5"]["frei"])
    r = w.aktion("wackeln", {"gelenk": "arm_r_5"}); warte(lambda: w.weg_n is None)
    mx = max(ar.spur[64]); check("Greifer wackelt im Bereich, nicht ins Zu", r["ok"] and (mx - 2048) / G.SCHRITTE_JE_GRAD <= 75 + 1, (r, mx))
    w.aktion("richtung", {"gelenk": "arm_r_5", "bewegt": True, "plus": r["grad"] < 0})
    check("Antwort ergibt andersherum", w.entwurf["gelenke"]["arm_r_5"]["richtung"] == -1)
    check("Schulter danach frei beweglich", w.aktion("wackeln", {"gelenk": "arm_l_1"})["ok"]); warte(lambda: w.weg_n is None)
    w.beenden()


def antennen(tmp):
    """Antennen „ins Dashboard einbauen und wie alle anderen Gelenke behandeln“, mit der echten antennen.py."""
    print("Antennen"); import antennen as AN
    sys.modules.setdefault("serial.tools", types.ModuleType("serial.tools"))
    ordner = tempfile.mkdtemp(dir=tmp); AN.GELENKE_DATEI = os.path.join(ordner, "momo_gelenke.json"); AN.RICHTUNG_DATEI = os.path.join(ordner, "antennen_richtung.json")
    b = Bus((40, 41)); b.pos.update({40: 2048 - 8.0, 41: 2048 + 12.0})
    import feetech; echt = feetech.Bus; feetech.Bus = lambda port: b
    try: a = AN.Antennen("probe")
    finally: feetech.Bus = echt
    lt = Leitung(); neu = lambda: W.Werkstatt(ordner=ordner, leitung_fabrik=lambda: lt, live=None)
    w = neu(); check("ohne alte Datei ist die Richtung offen", w.entwurf["gelenke"]["antenne_l"]["richtung"] is None)
    w.aktion("starten", {}); n0 = len(b.log); r = w.aktion("bereich", {"bereich": "antennen"}); time.sleep(0.4); z = w.zustand()
    check("Bereich Antennen geht auf, stromlos, zwei Gelenke mit Winkel", r["ok"] and len(z["gelenke"]) == 2 and not any(b.an.values()) and all(n in z["roh"] for n in W.ANTENNEN), (r, z["roh"]))
    n0 = len(b.log); a.haltung(125, 125, vorrang=True); a.geste("Traurig", True); a.wippen(1.0)
    check("Gesten ruhen während des Einrichtens", len(b.log) == n0, b.log[n0:])
    check("vor der Mitte kein Bewegen", "senkrecht" in w.aktion("wackeln", {"gelenk": "antenne_l"})["fehler"] and len(b.log) == n0)
    r = w.aktion("mitte_alle", {}); time.sleep(0.9)
    check("beide auf 0, nichts bewegt", r["ok"] and all(abs(b.pos[i] - 2048) < 1 for i in (40, 41)) and not b.ziel, (r, b.pos, b.ziel))
    check("senkrecht und Richtung unbekannt: erst nach außen kippen", "nach außen" in w.aktion("wackeln", {"gelenk": "antenne_l"})["fehler"] and not b.ziel)
    for n, vz in (("antenne_l", -1), ("antenne_r", 1)):                # links zählt andersherum, wie auf Toms Momo
        sid = G.BAUPLAN[n][0]; b.pos[sid] = 2048 + vz * 45 * G.SCHRITTE_JE_GRAD; time.sleep(0.6); fr = next(x for x in w.zustand()["gelenke"] if x["name"] == n)["frei"]
        check(f"{n}: Grün liegt außen auf der richtigen Seite", fr == ([-115.0, -20.0] if vz < 0 else [20.0, 115.0]), fr)
        b.spur[sid] = []; r = w.aktion("wackeln", {"gelenk": n}); warte(lambda: w.weg_n is None)
        zuerst = max(b.spur[sid], key=lambda x: abs(x - b.spur[sid][0])) - b.spur[sid][0]
        w.aktion("richtung", {"gelenk": n, "bewegt": True, "plus": zuerst * vz > 0})
        check(f"{n}: Richtung erkannt", r["ok"] and w.entwurf["gelenke"][n]["richtung"] == vz, (r, w.entwurf["gelenke"][n]))
        b.pos[sid] = 2048; time.sleep(0.6); b.spur[sid] = []; r = w.aktion("wackeln", {"gelenk": n}); warte(lambda: w.weg_n is None)
        check(f"{n}: senkrecht kippt sie nach außen, nie nach innen", r["ok"] and all((x - 2048) * vz > -3 for x in b.spur[sid]) and max((x - 2048) * vz for x in b.spur[sid]) > 70, (r, min(b.spur[sid]), max(b.spur[sid])))
        def von_bis(v1, v2):
            w.aktion("messen_start", {"gelenk": n})
            for v in (v1, v2): b.pos[sid] = 2048 + vz * v * G.SCHRITTE_JE_GRAD; time.sleep(0.6)
            return w.aktion("messen_fertig", {"gelenk": n})
        r = von_bis(-170, 170); check(f"{n}: herumgedreht wird abgelehnt", not r["ok"] and "zu weit" in r["fehler"], r)
        r = von_bis(-12, 133); check(f"{n}: Grenzen gemessen, weit genug zum Hängen", r["ok"] and r["grenze"][1] >= 125 and r["grenze"][0] >= -15, r)
        b.pos[sid] = 2048 + vz * 60 * G.SCHRITTE_JE_GRAD; time.sleep(0.4); b.spur[sid] = []
        r = w.aktion("probefahrt", {"gelenk": n, "seite": "unten"}); warte(lambda: w.weg_n is None and not w.jetson.faden.is_alive(), 20)
        check(f"{n}: Probefahrt nach innen bleibt vor der anderen Antenne stehen", r["ok"] and 8 < min((x - 2048) * vz for x in b.spur[sid]) / G.SCHRITTE_JE_GRAD < 14, (r, w.meldungen[-2:]))
    for art in ("Ende der Fahrt", "später von selbst"):
        if art[0] == "E": b.nachlauf.add(41); b.pos[41] = 2048; time.sleep(0.6); w.aktion("wackeln", {"gelenk": "antenne_r"}); warte(lambda: w.weg_n is None); b.nachlauf.clear()
        else: b.an[41] = 1
        check(f"Kraft kommt zurück ({art}): nach höchstens 2 s wieder stromlos", warte(lambda: not b.an[41], 2) and not time.sleep(0.2) and not b.an[41], b.an)
    b.an[41] = 1; r = w.aktion("messen_start", {"gelenk": "antenne_r"})
    check("Servo hatte beim Messen noch Kraft: abgeschaltet, steht im Protokoll", r["ok"] and not b.an[41] and any("noch unter Kraft (Wert 1)" in str(m) for m in w.meldungen), (r, w.meldungen[-2:]))
    w.messen = None; b.kraft_fest.add(41); b.an[41] = 1; r = w.aktion("messen_start", {"gelenk": "antenne_r"})
    check("Servo bestätigt, behält aber Kraft: Messen beginnt nicht, Grund steht da", not r["ok"] and "stromlos" in r["fehler"] and w.messen is None, r)
    b.kraft_fest.clear(); b.an[41] = 0
    w.messen = None; r = w.aktion("gesten_tempo", {}); check("Gesten-Tempo erst nach langsamer Probefahrt", not r["ok"] and "langsam" in r["fehler"], r)
    for n in W.ANTENNEN: w.aktion("probefahrt", {"gelenk": n, "seite": "oben"}); warte(lambda: not w.jetson.faden.is_alive(), 30)
    tempo = lambda: next(x for x in w.zustand()["bereiche"] if x["id"] == "antennen")["tempo"]
    check("danach frei", tempo() and w.gefahren == set(W.ANTENNEN), w.gefahren)
    for x in b.spur.values(): x.clear()
    n0 = len(b.log); r = w.aktion("gesten_tempo", {}); warte(lambda: not w.jetson.faden.is_alive(), 12); grad = {n: [(x - 2048) * vz / G.SCHRITTE_JE_GRAD for x in b.spur[i]] for n, i, vz in (("l", 40, -1), ("r", 41, 1))}
    check("Gesten-Tempo: beide hängen, schnellen hoch, danach stromlos und gesperrt", r["ok"] and all(max(g) > 115 and min(g) < 10 for g in grad.values()) and not any(b.an.values()) and a.werk, ({k: (min(g), max(g)) for k, g in grad.items()}, b.an, a.werk))
    v = [float(x) for x in re.findall(r"bis (\d+)°", str(w.meldungen[-1]))]; check("gemessenes Tempo über 200° je Sekunde steht im Protokoll", len(v) == 2 and min(v) > 200, w.meldungen[-1])
    soll = [((x[2] - 2048) * vz / G.SCHRITTE_JE_GRAD, w.entwurf["gelenke"][n]["grenze_grad"]) for n, i, vz in (("antenne_l", 40, -1), ("antenne_r", 41, 1)) for x in b.log[n0:] if x[0] == i and x[1] == J.R_SOLL]
    check("nie über die gemessenen Grenzen", soll and all(lo - 0.2 <= s <= hi + 0.2 for s, (lo, hi) in soll), (min(soll), max(soll)))
    w.aktion("gesten_tempo", {}); time.sleep(0.5); t0 = time.time(); w.aktion("bereich", {"bereich": "beine"})
    check("Bereich wechseln hält sie sofort an", time.time() - t0 < 2.5 and not w.weg_n and not a.werk and not any(b.an.values()), (time.time() - t0, a.werk, b.an))
    w.aktion("bereich", {"bereich": "antennen"}); time.sleep(0.3)
    w.aktion("messen_start", {"gelenk": "antenne_l"}); check("neu messen sperrt das Gesten-Tempo wieder", not tempo()); w.messen = None
    check("eingerichtet, aber noch nicht gespeichert: alte Werte gelten", not a.eingerichtet)
    r = w.aktion("speichern", {}); z = {x["id"]: x for x in w.zustand()["bereiche"]}["antennen"]
    check("gespeichert: gilt sofort, kein Neustart", r["ok"] and r["danach"] == "Das gilt sofort." and a.eingerichtet and z["aktiv"] and not z["neustart"], (r, z))
    n0 = len(b.log); w.beenden(); check("nach dem Schließen keine eigene Bewegung", not any(x[1] == J.R_SOLL for x in b.log[n0:]) and not a.werk)
    a.haltung(125, 125, dauer=0.3); check("danach hängen sie wirklich: links und rechts über 120°", all(abs((b.ziel[G.BAUPLAN[n][0]] - 2048) / G.SCHRITTE_JE_GRAD - vz * 125) < 1 for n, vz in (("antenne_l", -1), ("antenne_r", 1))), b.ziel)
    alt = tempfile.mkdtemp(dir=tmp); json.dump({"l": -1, "r": 1}, open(os.path.join(alt, "antennen_richtung.json"), "w")); e = W.Werkstatt(ordner=alt, leitung_fabrik=lambda: lt, live=None).entwurf["gelenke"]
    check("schon bestätigte Richtung wird übernommen, Rest bleibt offen", [e[n]["richtung"] for n in W.ANTENNEN] == [-1, 1] and all(e[n]["geprueft"] == {"richtung": True, "null": False, "grenzen": False} for n in W.ANTENNEN), e["antenne_l"])


def mitte(tmp):
    """Neue Schulter-Servos, beide rund 180° neben der Mitte."""
    print("Mitte der Schultern"); ar = Bus(list(range(50, 55)) + list(range(60, 65))); ar.pos.update({50: 27.0, 60: 3988.0}); ar.vers.update({50: 85, 60: 85})
    lt = Leitung(); w = W.Werkstatt(ordner=tempfile.mkdtemp(dir=tmp), leitung_fabrik=lambda: lt, live=None,
                                    geraet={"arme": types.SimpleNamespace(bus=ar, bl=threading.Lock(), werkstatt=lambda an: None)}.get)
    g = lambda n: next(x for x in w.zustand()["gelenke"] if x["name"] == n)
    w.aktion("starten", {}); check("ohne offenen Bereich: abgelehnt", not w.aktion("mitte", {"gelenk": "arm_l_1"})["ok"]); w.aktion("bereich", {"bereich": "arme"}); time.sleep(0.5)
    check("beide Schultern wollen eine Mitte, die anderen nicht", [x["name"] for x in w.zustand()["gelenke"] if x["mitte"]] == ["arm_l_1", "arm_r_1"])
    check("vorher kein Bewegen", "Mitte" in w.aktion("wackeln", {"gelenk": "arm_l_1"})["fehler"])
    check("richtig stehender Servo: abgelehnt", not w.aktion("mitte", {"gelenk": "arm_l_2"})["ok"] and not w.aktion("mitte", {"gelenk": "left_knee"})["ok"])
    r = [w.aktion("mitte", {"gelenk": n}) for n in ("arm_l_1", "arm_r_1")]
    check("Mitte gesetzt, beide stehen auf 2048", all(x["ok"] for x in r) and ar.pos[50] == ar.pos[60] == 2048, (r, ar.pos, ar.vers))
    check("nichts bewegt, kein Drehmoment, Servo wieder gesperrt", not any(ar.an.values()) and not ar.ziel and ar.zu[50] == ar.zu[60] == 1 and not any(x[1] == J.R_SOLL for x in ar.log))
    time.sleep(1.1); check("erst schwenken, dann bewegen", g("arm_l_1")["mitte"]["stand"] == "probe" and "schwenken" in w.aktion("wackeln", {"gelenk": "arm_l_1"})["fehler"], g("arm_l_1"))
    for v in (-14, 14, 0): ar.pos[50] = 2048 + v * G.SCHRITTE_JE_GRAD; time.sleep(0.6)
    check("nach dem Schwenken frei", g("arm_l_1")["mitte"] is None and w.aktion("wackeln", {"gelenk": "arm_l_1"})["ok"], g("arm_l_1")); warte(lambda: w.weg_n is None)
    for v in (-14, 150, 14, 0): ar.pos[60] = 2048 + v * G.SCHRITTE_JE_GRAD; time.sleep(0.6)
    check("Winkel springt: bleibt gesperrt", g("arm_r_1")["mitte"]["sprung"] and not w.aktion("wackeln", {"gelenk": "arm_r_1"})["ok"], g("arm_r_1"))
    check("neu setzen geht", w.aktion("mitte", {"gelenk": "arm_r_1"})["ok"] and not g("arm_r_1")["mitte"]["sprung"])
    w2 = W.Werkstatt(ordner=w.ordner, leitung_fabrik=lambda: lt, live=None); check("offene Schwenkprobe überlebt einen Neustart", w2.entwurf["gelenke"]["arm_r_1"].get("mitte_offen") is True)
    ar.pos[60] = 3000.0; alt = ar.vers[60]; echt = ar.schreiben_u16; n0 = [0]
    def stur(i, r, v): n0[0] += 1; return True if n0[0] == 1 else echt(i, r, v)
    ar.schreiben_u16 = stur; r = w.aktion("mitte", {"gelenk": "arm_r_1"}); check("Servo nimmt nicht an: alter Wert, Grund", not r["ok"] and "nicht übernommen" in r["fehler"] and ar.vers[60] == alt and ar.zu[60] == 1, r)
    w.beenden()


def main():
    tmp = tempfile.mkdtemp(); print("Kopf")
    bh = Bus(range(30, 34)); h = H.Hals(bus=bh, gelenke_datei=os.path.join(tmp, "x"), hals_datei=os.path.join(tmp, "y"))
    h.starten(lambda: None, lambda: False); time.sleep(0.2)
    ba = Bus(list(range(50, 55)) + list(range(60, 65)), stumm=(50, 60)); a = A.Arme(bus=ba, gelenke_datei=os.path.join(tmp, "x"))
    check("laufende Steuerungen werden gefunden", W.jetson_geraet("kopf") is h and W.jetson_geraet("arme") is a)
    lt = Leitung(); w = W.Werkstatt(ordner=tmp, leitung_fabrik=lambda: lt, live=None)
    check("ohne Verbindung geht kein Bereich auf", not w.aktion("bereich", {"bereich": "kopf"})["ok"])
    w.starten(); check("Beine zuerst, Kopf hält weiter", w.zustand()["bereich"] == "beine" and len(w.zustand()["gelenke"]) == 10 and all(bh.an.values()))
    check("Kopf öffnen", w.aktion("bereich", {"bereich": "kopf"})["ok"]); time.sleep(0.3)
    check("Kopf stromlos, Takt schreibt nicht mehr", not any(bh.an.values())); n0 = len(bh.log); time.sleep(0.3); check("Ruhe auf dem Bus", len(bh.log) == n0)
    z = w.zustand(); check("Seite zeigt vier Kopf-Gelenke mit Winkeln", len(z["gelenke"]) == 4 and all(n in z["roh"] for n in G.HALS) and z["lage_alter_s"] < 1, z)

    h2 = H.Hals(bus=Bus(range(30, 34)), gelenke_datei=os.path.join(tmp, "x"), hals_datei=os.path.join(tmp, "y")); h2.werkstatt(True); n2 = len(h2.bus.log); h2.aus()
    a.werkstatt(True); n3 = len(ba.log); a.aus(); a.werkstatt(False); H.AKTIV = h
    check("Ausschalten während des Einrichtens bewegt weder Kopf noch Arme", len(h2.bus.log) == n2 and len(ba.log) == n3)
    bh.gleich, bh.spur = 0, {}; r = w.aktion("wackeln", {"gelenk": "head_yaw"}); r2 = w.aktion("wackeln", {"gelenk": "head_roll"})
    check("ein Gelenk wackelt 10°, kein zweites gleichzeitig", r["ok"] and abs(r["grad"]) == 10 and not r2["ok"], (r, r2))
    warte(lambda: w.weg_n is None); s = bh.spur[32]
    check("nie weiter als 10°, danach stromlos", max(s) - min(s) <= 10 * G.SCHRITTE_JE_GRAD + 1 and max(s) - min(s) > 60 and not any(bh.an.values()) and bh.gleich == 1, (min(s), max(s)))
    check("gemessener Weg auf der Seite", 7 < w.zustand()["weg"]["head_yaw"] <= 10.1, w.zustand()["weg"])
    bh.klemmt = {32}; w.aktion("wackeln", {"gelenk": "head_yaw"}); warte(lambda: w.weg_n is None)
    check("klemmt: Abbruch, stromlos", "abgebrochen" in w.meldungen[-1][1] and not any(bh.an.values()), w.meldungen[-2:]); bh.klemmt = set()
    bh.pos[32] = 2048 + 33 * G.SCHRITTE_JE_GRAD; time.sleep(0.3); n0 = len(bh.log); r = w.aktion("wackeln", {"gelenk": "head_yaw"})
    check("am Ende des Bereichs: keine Bewegung, Grund", not r["ok"] and "Mitte" in r["fehler"] and "33°" in r["fehler"] and len(bh.log) == n0, r)
    check("Probefahrt ohne Einrichtung abgelehnt", not w.aktion("probefahrt", {"gelenk": "head_yaw"})["ok"])

    aus = einrichten(w, bh, list(G.HALS), ["kopf"]); z = w.zustand()
    check("Kopf ganz eingerichtet", z["fertig"], (z["fehler"], aus))
    time.sleep(0.4); bh.spur = {}; r = w.aktion("probefahrt", {"gelenk": "head_yaw", "seite": "oben"}); warte(lambda: w.weg_n is None and not w.jetson.faden.is_alive(), 15)
    hi = w.entwurf["gelenke"]["head_yaw"]["grenze_grad"][1]; mx = max(G.gelenk_aus_servo("head_yaw", G.servo_grad(x), w.entwurf) for x in bh.spur[32])
    check("Probefahrt bleibt in der Grenze", r["ok"] and 15 < mx <= hi, (r, mx, hi))
    b = {x["id"]: x for x in w.zustand()["bereiche"]}
    check("eingemessen, nicht gespeichert: noch nicht aktiv, nicht als eingerichtet gezeigt", b["kopf"]["offen"] == 0 and b["kopf"]["speicherbar"] and not b["kopf"]["aktiv"]
          and not b["arme"]["speicherbar"] and not any(x["fertig"] for x in w.zustand()["alle"] if x["bereich"] == "kopf"), b)
    nach = tempfile.mkdtemp(dir=tmp); shutil.copy(os.path.join(tmp, "momo_gelenke_entwurf.json"), nach)
    wn = W.Werkstatt(ordner=nach, leitung_fabrik=lambda: lt, live=None); n_ = len(lt.alle); rn = wn.aktion("speichern", {"bereich": "kopf"}); bn = {x["id"]: x for x in wn.zustand()["bereiche"]}["kopf"]
    check("Kopf speichern ohne Scharfschalten: aktiv, Neustart nötig, nichts ans Rückenmark", rn["ok"] and bn["aktiv"] and bn["neustart"] and not bn["speicherbar"] and len(lt.alle) == n_
          and not G.pruefen(G.lesen(os.path.join(nach, "momo_gelenke.json")), list(G.HALS)), (rn, bn))
    check("Beine und Unbekanntes ohne Scharfschalten abgelehnt", not wn.aktion("speichern", {"bereich": "beine"})["ok"] and not wn.aktion("speichern", {"bereich": "x"})["ok"])
    r = w.aktion("speichern", {}); d = G.lesen(os.path.join(tmp, "momo_gelenke.json"))
    check("gespeichert: aktiv und als eingerichtet gezeigt", {x["id"]: x["aktiv"] for x in w.zustand()["bereiche"]}["kopf"] and all(x["fertig"] for x in w.zustand()["alle"] if x["bereich"] == "kopf"))
    check("Kopf allein gespeichert, Beine und Arme bleiben offen", r["ok"] and not G.pruefen(d, list(G.HALS)) and G.pruefen(d, list(G.BEINE)) and G.pruefen(d, list(A.ARME)), r)
    check("Rückenmark bekommt vom Kopf nichts", not any(m.get("op") in ("gelenk", "speichern") for m in lt.alle))

    print("Arme")
    r = w.aktion("bereich", {"bereich": "arme"}); z = w.zustand()
    check("Kopf hält wieder", warte(lambda: len(bh.an) == 4 and all(bh.an.values())), bh.an)
    check("stumme Schultern stehen auf der Seite", [g["name"] for g in z["gelenke"] if g["stumm"]] == ["arm_l_1", "arm_r_1"], z["gelenke"])
    check("stummes Gelenk bewegt sich nicht", "antwortet nicht" in w.aktion("wackeln", {"gelenk": "arm_l_1"})["fehler"])
    time.sleep(0.4); r = w.aktion("null", {"gruppe": "arm_l"}); check("Null mit stummem Servo: Hinweis statt Absturz", not r["ok"] and r["hinweise"], r)
    da = [n for n in A.ARME if n[-1] != "1"]; aus = einrichten(w, ba, da, ["arm_l", "arm_r"])
    check("die acht anderen lassen sich einrichten", not G.pruefen(w._datei(), da), (G.pruefen(w._datei(), da), aus))
    check("Speichern erst, wenn alle zehn fertig sind", not w.aktion("speichern", {})["ok"])
    w2 = W.Werkstatt(ordner=tmp, leitung_fabrik=lambda: lt, live=None); check("Stand überlebt einen Neustart", not G.pruefen(w2._datei(), da))
    g = w.entwurf["gelenke"]["arm_l_3"]; g["richtung"] = -1; check("Arm darf andersherum sitzen", not G.pruefen(w._datei(), ["arm_l_3"]))
    w.beenden(); check("nach dem Beenden: Arme stromlos, Kopf hält", not any(ba.an.values()) and all(bh.an.values()))
    h.stopp.set(); neu = H.Hals(bus=bh, gelenke_datei=os.path.join(tmp, "momo_gelenke.json"), hals_datei=os.path.join(tmp, "y")); check("beim nächsten Start gilt der Kopf als eingerichtet", neu.eingerichtet)
    scharf(tmp); mitte(tmp); tauschen(tmp); alle_null(tmp); antennen(tmp)
    import gelenke_seite; check("Seite baut", b"bereicheZeichnen" in gelenke_seite.SEITE)


if __name__ == "__main__":
    main(); print("\n" + ("ALLES GRÜN" if not FEHLER else f"{len(FEHLER)} FEHLT: " + "; ".join(FEHLER))); sys.exit(1 if FEHLER else 0)
