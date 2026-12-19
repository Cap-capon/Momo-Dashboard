#!/usr/bin/env python3
"""Vermessung von Kopf, Armen und Antennen (servo_vermessung.py): echte Hals, Arme, Antennen und Laufsteuerung an nachgebildeten
Servos, Byte für Byte über feetech.Bus. Die Uhr ist gestellt, ein Durchgang dauert Sekunden.

Aufruf (Ordner 09_code/inbetriebnahme):  python3 tests/test_servo_vermessung.py"""
import collections, glob, json, math, os, sys, tempfile, threading, types

HIER = os.path.dirname(os.path.abspath(__file__)); IB = os.path.dirname(HIER); sys.path.insert(0, IB)
sys.modules.setdefault("serial", types.SimpleNamespace(Serial=None, SerialException=Exception))
import numpy as np                                                        # noqa: E402
import einstellungen                                                      # noqa: E402
TMP = tempfile.mkdtemp(); einstellungen.DATEI = os.path.join(TMP, "einstellungen.json")
import antennen as AN, arme as A, bewegung_werkstatt as BW, controller as C, feetech, gelenke as G, hals as H   # noqa: E402
import laufsteuerung as LS, rueckenmark_leitung as RL, servo_vermessung as SV, servotest as S, vital            # noqa: E402
vital.MITSCHRIFTEN = os.path.join(TMP, "mit")
FEHLER = []


def check(name, ok, info=""):
    print(("  ok    " if ok else "  FEHLT ") + name + ("" if ok else f"\n        {str(info)[:600]}"))
    if not ok: FEHLER.append(name)


def daten():
    """Eingerichtete Gelenk-Datei mit gemischten Richtungen und Versatz; Grenzen wie am Gerät."""
    eng = {"neck_pitch": (-20, 22.4), "head_pitch": (-40, 27.8), "antenne_l": (-8.7, 124.2), "antenne_r": (-1.8, 125.9), "arm_l_5": (-90, -3.5), "arm_r_5": (-90, -5.1)}
    g = {}
    for i, n in enumerate(n for n in G.BAUPLAN if n not in G.BEINE):
        lo, hi = eng.get(n, G.BAUPLAN[n][3:5])
        g[n] = {"richtung": (-1) ** i, "versatz_grad": 4.0 * (-1) ** (i // 2), "grenze_grad": [lo, hi], "anschlag_grad": [lo - 3, hi + 3], "geprueft": {s: "2026-12-19" for s in G.SCHRITTE}}
    return {"art": G.ART, "version": 1, "gelenke": g}


DATEI = os.path.join(TMP, "gelenke.json"); json.dump(daten(), open(DATEI, "w"))


class Uhr:
    t = 100.0
    def __call__(s): return s.t
    def schlafen(s, d): s.t += max(d, 0.0)


class Kabel:
    """Serielle Leitung mit STS-Servos: PING, READ, WRITE, SYNC READ, SYNC WRITE. Folgt mit 300 °/s und bleibendem Fehler (haengt)."""
    port = "/dev/test"
    def __init__(s, namen, uhr):
        s.uhr, s.timeout, s.puffer, s.log, s.weg = uhr, 0.05, b"", [], collections.defaultdict(list)
        s.r = {}
        for n in namen:
            r = s.r[G.BAUPLAN[n][0]] = bytearray(100); r[21] = 32; r[62], r[63] = 121, 38
            z = G.servo_aus_gelenk(n, sum(SV_START[n]) / 2 if n in SV_START else 0.0, daten()); r[42:44] = r[56:58] = z.to_bytes(2, "little")
        s.t = {i: uhr.t for i in s.r}; s.stumm, s.klemmt, s.heiss, s.volt, s.haengt, s.unfug = set(), set(), {}, {}, {}, 0
    def reset_input_buffer(s): s.puffer = b""
    def read(s, n): a, s.puffer = s.puffer[:n], s.puffer[n:]; return a
    def _antwort(s, i, d=b""): k = bytes([i, len(d) + 2, 0]) + bytes(d); s.puffer += b"\xff\xff" + k + bytes([~sum(k) & 255])
    def _bewegen(s, i):
        r, dt = s.r[i], s.uhr.t - s.t[i]; s.t[i] = s.uhr.t
        ist, ziel = int.from_bytes(r[56:58], "little"), int.from_bytes(r[42:44], "little") + s.haengt.get(i, 0)
        if r[40] and i not in s.klemmt: ist += max(-3413 * dt, min(3413 * dt, ziel - ist))
        r[56:58] = int(round(ist)).to_bytes(2, "little"); r[63] = s.heiss.get(i, 38); r[62] = s.volt.get(i, 121)
        s.unfug += i == s.falsch
        if i == s.falsch and s.unfug % 91 == 0: r[63] = 150
    falsch = None
    def _lesen(s, i, a, n):
        if i in s.r and i not in s.stumm: s._bewegen(i); s._antwort(i, s.r[i][a:a + n])
    def _schreiben(s, i, a, w):
        if i not in s.r or i in s.stumm: return
        s._bewegen(i); s.r[i][a:a + len(w)] = bytes(w); s.log.append((i, a, list(w)))
        if a == 42: s.weg[i].append((s.uhr.t, int.from_bytes(bytes(w), "little")))
    def write(s, p):
        assert p[:2] == b"\xff\xff" and p[-1] == ~sum(p[2:-1]) & 255 and p[3] == len(p) - 4, p
        i, b, d = p[2], p[4], p[5:-1]
        if b == 1 and i in s.r and i not in s.stumm: s._antwort(i)
        elif b == 2: s._lesen(i, d[0], d[1])
        elif b == 3:
            s._schreiben(i, d[0], d[1:])
            if i not in s.stumm: s._antwort(i)
        elif b == 0x82: [s._lesen(j, d[0], d[1]) for j in d[2:]]
        elif b == 0x83: [s._schreiben(d[k], d[0], d[k + 1:k + 1 + d[1]]) for k in range(2, len(d), d[1] + 1)]


SV_START = {"arm_l_5": (-20, -10), "arm_r_5": (-20, -10), "arm_l_2": (6, 10), "arm_r_2": (6, 10)}


class Welt:
    def __init__(s, teil, ort=True):
        s.uhr, s.teil = Uhr(), teil; namen = SV.TEILE[teil][1]
        s.k = Kabel(namen, s.uhr); bus = object.__new__(feetech.Bus); bus.s = s.k
        H.AKTIV = A.AKTIV = AN.AKTIV = SV.AKTIV = None
        AN.time = types.SimpleNamespace(sleep=s.uhr.schlafen, monotonic=s.uhr)
        if teil == "kopf": s.g = H.Hals(bus=bus, gelenke_datei=DATEI, uhr=s.uhr); s.g.einschalten()
        elif teil == "arme": s.g = A.Arme(bus=bus, gelenke_datei=DATEI, uhr=s.uhr); s.g.einschalten()
        else:
            AN.GELENKE_DATEI = DATEI; alt, feetech.Bus = feetech.Bus, lambda p: bus
            s.g = AN.Antennen("/dev/test"); feetech.Bus = alt
        if teil != "antennen": s.g.lauf = types.SimpleNamespace(is_alive=lambda: True)
        einstellungen.setzen({"im_staender": ort})
        s.raus, s.achsen = [], [0.0] * 8
        lt = RL.Leitung(geraet=types.SimpleNamespace(write=lambda z: s.raus.append(json.loads(z))), trimm=types.SimpleNamespace(anwenden=lambda m: m, ausgleichen=lambda m: m))
        c = types.SimpleNamespace(ACHSEN_NR=C.ACHSEN_NR, LAUFEN=None, stand=lambda: {"verbunden": "Xbox", "achsen": list(s.achsen), "teile": []})
        s.Z = {}; s.ls = LS.Laufsteuerung(lt, s.Z, c, uhr=s.uhr, faden=False); s.zustand(); s.ls._wechsel("bereit", "Steht")
        s.bw = BW.BewegungWerkstatt(lt.abo, s.Z, None, s.ls); s.n, s.bei = 0, {}
        s.k.log.clear()

    def zustand(s, **m): s.Z.update({"mode": "stand", "bus": True, "fall": False, "bat": {"v": 12.2, "a": 1.5}, "_t": s.uhr.t}, **m)

    def schlafen(s, d):
        """Uhr weiter, dabei die Laufsteuerung mit 25 Hz und im Takt des Bereichs dessen eigener Regler."""
        s.uhr.t += max(d, 0.001); s.n += 1
        if s.n % 2 == 0:
            s.zustand(**({"mode": s.Z["mode"], "fall": s.Z["fall"]})); s.ls.schritt()
            if s.teil != "antennen" and not s.g.werk: s.g.schritt(0.04)
        for (gelenk, abschnitt), f in list(s.bei.items()):
            v = SV.AKTIV and SV.AKTIV.v
            if v and v.gelenk == gelenk and v.abschnitt == abschnitt: s.bei.pop((gelenk, abschnitt)); f()

    def los(s):
        """Knopf drücken, der Faden läuft hier im Aufrufer ab."""
        alt, s.j = SV.JetsonVermessung, None
        def bauen(*a, **k): s.j = alt(*a, uhr=s.uhr, schlafen=s.schlafen, **k); s.j.start = lambda: None; return s.j
        vor, SV.vorbereiten = SV.vorbereiten, lambda t: vor(t, s.uhr, s.schlafen)
        SV.JetsonVermessung = bauen
        try: r = s.bw.a_laufen({"tun": "vermessen", "teil": s.teil})
        finally: SV.JetsonVermessung, SV.vorbereiten = alt, vor
        if s.j: s.j._lauf()
        for _ in range(60): s.schlafen(0.02)
        return r

    def grad(s, n): return G.gelenk_aus_servo(n, G.servo_grad(int.from_bytes(s.k.r[G.BAUPLAN[n][0]][56:58], "little")), daten())
    def kraft(s): return {bool(r[40]) for r in s.k.r.values()}


def ganz(teil):
    print(f"Ganzer Durchgang: {teil}"); w = Welt(teil); namen = list(SV.TEILE[teil][1]); erst = namen[0]
    w.k.falsch = G.BAUPLAN[erst][0]; t0 = w.uhr.t
    if teil == "kopf": w.k.haengt[31] = 60                                # 5,3°, wie am Gerät
    r = w.los(); z = w.ls.zustand()
    check("fertig, jedes Gelenk gemessen", r["ok"] and z["art"] == "bereit" and z["meldung"] == "Vermessung fertig" and z["messung"]["ergebnis"] == dict.fromkeys(namen, "gemessen") and z["messung"]["teil"] == teil, (r, z))
    print(f"        Dauer {w.uhr.t - t0:.0f} s"); check("eine Datei je Gelenk", len(w.j.dateien) == len(namen), w.j.dateien)
    check("geschrieben nur Ziel, Drehmoment und KP der eigenen Regler", {a for _, a, _ in w.k.log} <= {42, 40, 21}, {a for _, a, _ in w.k.log})
    ende = w.uhr.t; raus, sprung = [], 0
    for n in namen:
        lo, hi = w.j.grenzen[n]; v = w.k.weg[G.BAUPLAN[n][0]]; g = [(t, G.gelenk_aus_servo(n, G.servo_grad(x), daten())) for t, x in v]
        draussen = [x for t, x in g if not lo - 0.1 <= x <= hi + 0.1]; raus += [(n, max(draussen, key=abs))] if draussen and teil != "arme" else []
        sprung = max([sprung] + [abs(b - a) for (_, a), (_, b) in zip(g, g[1:])])
    check("kein Ziel hinter einer Grenze", not raus, raus); check("kein Schritt über 6,1° je Takt", sprung <= 6.1, sprung)
    for n, d in zip(namen, w.j.dateien):
        f = np.load(d); m = json.loads(str(f["meta"])); i = namen.index(n); ist, ziel = np.degrees(f["ist"]), np.degrees(f["ziel"])
        andere = [k for k in range(len(namen)) if k != i]
        gut = (m["gelenk"] == n and m["gelenke"] == namen and m["abbruch"] is None and set(f["test_gelenk"]) == {i} and len(set(f["test_abschnitt"])) == 6 and m["register"][str(G.BAUPLAN[n][0])]["62"] == 121
               and np.ptp(ist[:, i]) > 12 and (not andere or np.ptp(ziel[:, andere], axis=0).max() < 0.02) and np.allclose(f["akku"][0], (12.2, 1.5)) and m["temperatur"][n] == 38
               and m["richtung"][n] == daten()["gelenke"][n]["richtung"] and abs(np.diff(f["ziel"][:, i]).max()) < 0.11)
        if not gut: check(f"Aufnahme {n}", False, (m, np.ptp(ist, axis=0), np.ptp(ziel, axis=0)))
    f = np.load(w.j.dateien[0]); check("Felder wie beim Rückenmark", {"t", "obs", "aktion", "ziel", "ist", "acc_roh", "lage", "phase", "stand", "test_gelenk", "test_abschnitt", "servo_strom", "servo_last", "servo_volt", "servo_temp", "akku", "meta"} == set(f.files), f.files)
    check("falsche 150 °C sind aufgezeichnet, haben aber nicht abgebrochen", f["servo_temp"].max() == 150)
    check("Takt 50 Hz", w.j.dateien and len(f["ist"]) > 600, len(f["ist"]))
    check("danach hält der eigene Regler wieder, mit Strom", not w.g.werk and w.kraft() == {True} and SV.AKTIV is None and w.k.timeout == 0.05)
    check("Name wie die Dateien vom Pi", all(vital.MITSCHRIFT_NAME.fullmatch(os.path.basename(d)) for d in w.j.dateien))
    check("zweiter Durchgang möglich", w.los()["ok"] and w.ls.zustand()["meldung"] == "Vermessung fertig", w.ls.zustand())


def abbrueche():
    for teil, gelenk in (("kopf", "head_yaw"), ("arme", "arm_l_2"), ("antennen", "antenne_r")):
        print(f"Abbruch: {teil}"); nr = G.BAUPLAN[gelenk][0]
        def ab(name, tun, strom, wort, abschnitt="gross"):
            w = Welt(teil); w.bei[(gelenk, abschnitt)] = lambda: tun(w); w.los(); z = w.ls.zustand()
            check(f"{name}", not w.bei and wort in z["meldung"] and z["art"] != "vermessen" and w.kraft() == {strom} and not w.g.werk and SV.AKTIV is None and (z["messung"] or {}).get("laeuft") is False, (z, w.kraft(), w.bei)); return w
        ab("„Anhalten“: hält weiter", lambda w: w.bw.a_laufen({"tun": "anhalten"}), True, "abgebrochen")
        ab("zweiter Druck", lambda w: w.bw.a_laufen({"tun": "vermessen", "teil": teil}), True, "abgebrochen")
        ab("Taste", lambda w: w.ls.taste("A"), True, "Taste"); ab("Knüppel", lambda w: w.achsen.__setitem__(C.ACHSEN_NR["LY"], -0.8), True, "Knüppel")
        ab("Geste", lambda w: w.ls.anhalten(), True, "Geste"); ab("„Beine aus“", lambda w: w.bw.a_laufen({"tun": "stromlos"}), True, "stromlos")
        w = ab("klemmt: stromlos", lambda w: w.k.klemmt.add(nr), False, "klemmt"); d = w.j.dateien[-1]; m = json.loads(str(np.load(d)["meta"])); check("Aufnahme bis dahin mit Grund", "klemmt" in m["abbruch"] and m["gelenk"] == gelenk, m)
        ab("klemmt beim langsamen Fahren", lambda w: w.k.klemmt.add(nr), False, "klemmt", "langsam"); ab("wirklich heiß", lambda w: w.k.heiss.__setitem__(nr, 63), True, "zu warm"); ab("Spannung bricht ein", lambda w: w.k.volt.__setitem__(nr, 60), True, "6.0 V")
        w = ab2 = Welt(teil); w.bei[(gelenk, "sinus")] = lambda: w.k.stumm.add(nr); w.los(); z = w.ls.zustand()
        check("Servo verstummt: die anderen stromlos", "antwortet nicht" in z["meldung"] and not any(r[40] for i, r in w.k.r.items() if i != nr), z)
        w = Welt(teil); w.bei[(gelenk, "sinus")] = lambda: w.zustand(fall=True); w.los(); check("Sturz beendet", "gestürzt" in w.ls.meldung and w.ls.art == "bereit" and SV.AKTIV is None, w.ls.zustand())


def ablehnen():
    print("Start abgelehnt")
    def nein(name, w, wort): r = w.los(); check(name, not r["ok"] and wort in r["fehler"] and w.j is None and w.ls.art != "vermessen" and not w.k.log, (r, w.k.log[:5]))
    nein("nicht im Ständer", Welt("kopf", ort=False), "Ständer")
    w = Welt("kopf"); w.ls._wechsel("aus", ""); nein("Beine aus", w, "Hinstellen"); w = Welt("kopf"); H.AKTIV = None; nein("Kopf fehlt", w, "nicht verbunden")
    w = Welt("arme"); w.g.werk = True; nein("Einrichtung läuft", w, "Einrichtung"); w = Welt("arme"); w.g.gehalten.add("l"); nein("hält etwas fest", w, "hält")
    w = Welt("antennen"); w.g.eingerichtet = False; nein("nicht eingerichtet", w, "eingerichtet"); w = Welt("arme"); w.g.da = w.g.da[:-1]; nein("Servo fehlt", w, "antworten")
    w = Welt("kopf"); w.teil = "nase"; nein("unbekannter Bereich", w, "Unbekannt")
    w = Welt("kopf"); w.k.haengt[31] = 120; w.los(); check("10° neben der Grundstellung: kein Start, behält Strom", "neben der Grundstellung" in w.ls.meldung and w.kraft() == {True} and not w.j.dateien, w.ls.meldung)
    w = Welt("kopf"); w.k.heiss[30] = 55; w.los(); check("schon warm: kein Start", "zu warm" in w.ls.meldung, w.ls.meldung)


if __name__ == "__main__":
    check("servotest.py gleich der im Rückenmark", open(os.path.join(IB, "servotest.py")).read() == open(os.path.join(IB, "..", "rueckenmark", "servotest.py")).read())
    for t in ("kopf", "arme", "antennen"): ganz(t)
    abbrueche(); ablehnen()
    print(f"\n{'ALLES GRÜN' if not FEHLER else str(len(FEHLER)) + ' FEHLT'}"); sys.exit(bool(FEHLER))
