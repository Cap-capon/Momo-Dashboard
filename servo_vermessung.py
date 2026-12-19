#!/usr/bin/env python3
"""servo_vermessung.py – Servos am Jetson einzeln vermessen: Kopf, Arme, Antennen. Momo hängt im Ständer.

Testbewegung, Prüfungen und Abschnitte kommen aus servotest.py (gleiche Datei wie im Rückenmark, das damit die Beine misst), die Aufnahmen
haben dasselbe Format. Es bewegt sich nur ein Gelenk, die anderen des Bereichs halten die Grundstellung. Der Takt von hals.py, arme.py und
antennen.py ruht so lange (werk), ihr Bus und ihre Sperre werden mitbenutzt. Geschrieben werden nur Zielposition (42) und Drehmoment (40),
Register sonst nur gelesen."""
import json
import math
import os
import threading
import time

import gelenke as G
import servotest as S

TAKT_HZ = 50
TEMPO_MAX = math.degrees(5.24)                             # Grad/s, wie max_motor_rad_s im Rückenmark: gleiche Sprünge wie bei den Beinen
ANFAHRT = S.TEMPO_FAHRT                                    # Grad/s in die Grundstellung
ABWEICHUNG_START = 8.0
FOLGT_IN = ("gross", "langsam", "fahrt")                   # nur hier zählt „folgt dem Ziel nicht“: 3°-Sprünge und kleiner Sinus bleiben bei KP 16 womöglich in der Haftreibung
VOLT_ANTEIL = 0.8                                          # ein Servo unter 80 % seiner Spannung vom Start: Abbruch
WARTEN_S = 8.0                                             # so lange dürfen die Arme in die Grundstellung brauchen
TEILE = {"kopf": ("den Kopf", G.HALS), "arme": ("die Arme", tuple(f"arm_{s}_{i}" for s in "lr" for i in range(1, 6))), "antennen": ("die Antennen", ("antenne_l", "antenne_r"))}
AKTIV = None                                               # laufende JetsonVermessung


class Bus(S.ServoBus):
    """ServoBus auf der offenen Schnittstelle von hals, arme oder antennen, jedes Telegramm unter deren Sperre (vital.py liest dort mit)."""

    def __init__(self, geraet):
        self.g, self.s = geraet, geraet.bus.s; self.vorher, self.s.timeout = self.s.timeout, 0.012

    def lesen(self, *a):
        with self.g.bl: return super().lesen(*a)

    def lesen_alle(self, ids):
        with self.g.bl: return super().lesen_alle(ids)

    def _alle_schreiben(self, *a):
        with self.g.bl: super()._alle_schreiben(*a)

    def schliessen(self): self.s.timeout = self.vorher


def _geraet(teil):
    import sys
    return getattr(sys.modules.get({"kopf": "hals"}.get(teil, teil)), "AKTIV", None)


def grundstellung(teil, g):
    """→ {Gelenk: Grad}. Kopf gerade, Arme wie arme.RUHE (Ellbogen 45°), Antennen in ihrer Ruhestellung."""
    if teil == "kopf": return dict.fromkeys(G.HALS, 0.0)
    if teil == "antennen": return dict(zip(TEILE[teil][1], map(float, g.ruhe)))
    import arme as A
    return A.begrenzen(A.RUHE, g.grenzen)


def erlaubt(teil, q, g):
    """Hält die Stellung die Kopplungsregeln (Hals und Kopf zusammen, Ellbogen und Greifer, Antennen gegeneinander) ein?"""
    if teil == "kopf":
        import hals as H
        z = H.kopf_begrenzen(q["head_pitch"], q["head_yaw"], q["head_roll"], q["neck_pitch"], g.grenzen)
        return all(abs(a - q[n]) < 0.01 for a, n in zip(z, G.HALS))
    if teil == "arme":
        import arme as A
        return all(abs(w - q[n]) < 0.01 for n, w in A.begrenzen(q, g.grenzen).items())
    import antennen as AN
    return sum(q.values()) >= AN.SUMME_MIN


def vorbereiten(teil, uhr=time.monotonic, schlafen=time.sleep):
    """Eingerichtet, alle Servos da, unter Strom und in der Grundstellung? → Grund, warum es nicht geht, oder None. Kann einige Sekunden dauern."""
    if teil not in TEILE: return "Unbekannter Bereich"
    if AKTIV is not None: return "Die letzte Messung endet gerade, bitte gleich noch einmal"
    g, (_, namen), wer = _geraet(teil), TEILE[teil], {"kopf": "Der Kopf", "arme": "Die Arme", "antennen": "Die Antennen"}[teil]
    mehrere = teil != "kopf"
    if g is None or not g.bus: return f"{wer} {'sind' if mehrere else 'ist'} nicht verbunden"
    if g.werk: return "Auf der Seite Gelenke läuft noch die Einrichtung"
    if not g.eingerichtet: return f"{wer} {'sind' if mehrere else 'ist'} auf der Seite Gelenke noch nicht eingerichtet"
    if len(g.da) < len(namen): return f"{wer}: Nicht alle Servos antworten"
    if teil == "antennen":
        g.haltung(*g.ruhe, dauer=1.0, vorrang=True, trotz_halten=True); return None
    if teil == "arme" and g.gehalten: return "Momo hält gerade etwas fest"
    if not g.an and not g.einschalten(): return f"{wer} {'lassen' if mehrere else 'lässt'} sich nicht einschalten"
    if g.lauf is None or not g.lauf.is_alive(): return f"{wer} {'sind' if mehrere else 'ist'} nicht eingeschaltet"
    if teil == "arme":
        g.ablauf_stoppen(); ende = uhr() + WARTEN_S
        while not g.in_ruhe(4.0):                          # arme.RUHE liegt am Greifer 3,5 bis 5° hinter der eingestellten Grenze
            if all(abs(g.ist[n] - w) <= 0.5 for n, w in grundstellung(teil, g).items()): break
            if uhr() > ende: return "Die Arme kommen nicht in die Grundstellung"
            schlafen(0.05)
    return None


class JetsonVermessung:
    """Ein Durchgang durch einen Bereich in einem eigenen Faden. darf(): False beendet ihn, notfall(): danach nichts mehr bewegen."""

    def __init__(self, teil, darf, akku=lambda: None, notfall=lambda: False, ordner=None, uhr=time.monotonic, schlafen=time.sleep):
        global AKTIV
        self.teil, self.g, self.namen = teil, _geraet(teil), list(TEILE[teil][1])
        self.darf, self.akku, self.notfall, self.ordner, self.uhr, self.schlafen = darf, akku, notfall, ordner, uhr, schlafen
        self.daten, self.steh = self.g.daten, grundstellung(teil, self.g)
        gr = self.g.gr if teil == "antennen" else self.g.grenzen
        self.grenzen = {n: tuple(map(float, gr[n])) for n in self.namen}
        self.v = S.Vermessung(None, {n: G.BAUPLAN[n][0] for n in self.namen}, self.steh, self.grenzen, TAKT_HZ)
        self.halt, self.fertig, self.laeuft, self.zeilen, self.dateien = None, False, True, [], []
        self.faden = threading.Thread(target=self._lauf, daemon=True); AKTIV = self

    def start(self): self.faden.start()

    def abbrechen(self, grund): self.halt = self.halt or grund

    def stand(self): return self.v.stand(not self.fertig)

    # ------------------------------------------------------------------ Ablauf

    def _lauf(self):
        global AKTIV
        stromlos, bus = False, None
        try:
            self._uebernehmen(); bus = self.v.bus = Bus(self.g)
            self._anfahren(); self._messen()
        except S.Halt as e: self.v.grund, stromlos = str(e), e.stromlos
        except Exception as e: self.v.grund, stromlos = f"Servoleitung: {type(e).__name__}: {e}"[:160], True
        try:
            if stromlos and bus: bus.disable_torque(list(self.v.ids.values()))
        except Exception as e: print("  Vermessung, Abschalten:", repr(e)[:120], flush=True)
        if self.v.grund and self.v.gelenk: self.v.ergebnis[self.v.gelenk] = self.v.grund
        self._sichern(self.v.grund); self.v.gelenk = None
        if bus: bus.schliessen()
        self.fertig = True
        print(f"  Vermessung {self.teil}: {self.v.grund or 'fertig'}", flush=True)
        ende = self.uhr() + 1.5
        while self.darf() and self.uhr() < ende: self.schlafen(0.02)      # solange die Laufsteuerung „vermessen“ meldet, halten Arme und Antennen still
        try: self._zurueckgeben(stromlos)
        except Exception as e: print("  Vermessung, Rückgabe:", repr(e)[:120], flush=True)
        self.laeuft, AKTIV = False, None

    def _uebernehmen(self):
        g = self.g
        if self.teil == "antennen":
            g.werk = True; g.abbruch.set()
            if g.lauf.acquire(timeout=1.0): g.lauf.release()
            g.abbruch.clear(); self.soll = dict(zip(self.namen, map(float, g.ist))); return
        with g.wl:
            if g.werk: raise S.Halt("Auf der Seite Gelenke läuft die Einrichtung")
            g.werk, g.ablauf = True, None
            if self.teil == "kopf": g.geste_l = None
            self.soll = dict(g.ist)

    def _zurueckgeben(self, stromlos):
        """Der Takt des Bereichs fährt von hier in seine eigene Grundstellung weiter, außer ohne Strom."""
        g = self.g
        if self.teil == "antennen":
            g.ist = tuple(self.soll[n] for n in self.namen); g.werk = False
            if not stromlos and not self.notfall(): g.haltung(*(g.gehalten or g.ruhe), dauer=1.0, vorrang=True, trotz_halten=True)
            return
        with g.wl:
            if stromlos: g.stromlos()
            g.ist, g.v = dict(self.soll), dict.fromkeys(self.namen, 0.0)
            g.ziel = tuple(self.soll[n] for n in self.namen) if self.teil == "kopf" else dict(self.soll)
            g.werk = False
        if self.teil == "arme" and not stromlos: g.ruhe()

    def _pruefen(self):
        if self.notfall(): raise S.Halt("Momo gilt als gestürzt")
        if self.halt or not self.darf(): raise S.Halt(self.halt or "angehalten")

    def _lesen(self):
        """→ (Werte je ID, {Gelenk: Grad}) oder (None, {}), wenn ein Servo in diesem Takt fehlt."""
        w = self.v.messen()
        return w, {n: G.gelenk_aus_servo(n, math.degrees(w[i]["pos"]), self.daten) for n, i in self.v.ids.items()} if w else {}

    def _schreiben(self, ziel, tempo):
        """Ein Schritt zum Ziel, jedes Gelenk höchstens tempo. Grenzen gelten auch hier; wer noch draußen steht, fährt hinein."""
        d, neu = tempo / TAKT_HZ, {}
        for n, z in ziel.items():
            lo, hi = self.grenzen[n]; z = max(lo, min(hi, z)); neu[n] = self.soll[n] + max(-d, min(d, z - self.soll[n]))
        s = {self.v.ids[n]: max(0, min(4095, G.servo_aus_gelenk(n, w, self.daten))) for n, w in neu.items()}
        self.v.bus._alle_schreiben(S.R_ZIEL, {i: (x & 0xFF, x >> 8) for i, x in s.items()}); self.soll = neu

    def _takte(self):
        """Gibt je Takt die Uhrzeit. Verspätet er sich, wird nichts nachgeholt."""
        naechster = self.uhr()
        while True:
            self._pruefen(); yield self.uhr()
            naechster = max(naechster + 1 / TAKT_HZ, self.uhr()); self.schlafen(max(0.0, naechster - self.uhr()))

    def _anfahren(self):
        while self.v.register_takt(): self._pruefen()
        ruhig = 0
        for _ in self._takte():
            w, ist = self._lesen(); self._schreiben(self.steh, ANFAHRT)
            ruhig = ruhig + 1 if w and self.soll == self.steh else 0
            if ruhig >= TAKT_HZ // 2: break
        n = max(ist, key=lambda n: abs(ist[n] - self.steh[n]))
        if abs(ist[n] - self.steh[n]) > ABWEICHUNG_START: raise S.Halt(f"{n} steht {abs(ist[n] - self.steh[n]):.1f}° neben der Grundstellung")
        self.ruhe_ab = {n: ist[n] - self.steh[n] for n in self.namen}
        self.volt0 = {i: x["volt"] for i, x in w.items()}
        for n in list(self.v.offen):                       # Kopplung vorab über die ganze Bewegung: dann wird unterwegs nie etwas verbogen
            try: gut = all(erlaubt(self.teil, q, self.g) for _, _, q in S.ziele(self.steh, self.grenzen, [n], TAKT_HZ))
            except ValueError: continue                    # zu wenig Platz: meldet naechstes()
            if not gut: self.v.offen.remove(n); self.v.ergebnis[n] = "zu wenig Platz neben den anderen Gelenken"

    def _messen(self):
        v, nan = self.v, math.nan
        for jetzt in self._takte():
            t0 = time.monotonic(); w, ist = self._lesen(); t1 = time.monotonic(); ak = self.akku()
            if w:
                for i, x in w.items():
                    if x["volt"] < VOLT_ANTEIL * self.volt0[i]: raise S.Halt(f"Servo {i} hat nur noch {x['volt']:.1f} V")
                if v.abschnitt not in FOLGT_IN: v.spur = []
                erwartet = {n: self.soll[n] + self.ruhe_ab[n] for n in self.namen}
                v.volt = v.pruefen(jetzt, w, ist, erwartet, ak[0] if ak else math.inf)      # Servos laufen hier mit verschiedenen Spannungen
                if v.volt_vorher is None: v.volt_vorher = v.volt
                z = v.naechstes()
                if z is None:
                    if v.gelenk is None: return
                    v.ergebnis[v.gelenk] = "gemessen"; self._sichern(); v.gelenk = None; continue
                _, v.abschnitt, ziel = z; self._schreiben(ziel, TEMPO_MAX)
            if v.plan is None: continue
            je = lambda f: [w[v.ids[n]][f] if w else nan for n in self.namen]
            self.zeilen.append(dict(t=[t0, t1, nan, time.monotonic(), nan], ziel=[math.radians(self.soll[n]) for n in self.namen], ist=[math.radians(ist[n]) if w else nan for n in self.namen],
                                    test_gelenk=self.namen.index(v.gelenk), test_abschnitt=S.ABSCHNITTE.index(v.abschnitt), servo_strom=je("strom"), servo_last=je("last"),
                                    servo_volt=je("volt"), servo_temp=je("temp"), akku=list(ak) if ak else [nan, nan]))

    # ------------------------------------------------------------------ Aufnahme

    def _sichern(self, abbruch=None):
        """Eine Datei je Gelenk, gleiche Felder wie rueckenmark.Mitschrift (obs, aktion, phase und Lage sind hier leer)."""
        z, self.zeilen, v = self.zeilen, [], self.v
        if not z: return
        try:
            import numpy as np
            import vital
            ordner, m = self.ordner or vital.MITSCHRIFTEN, len(z)
            endlich = lambda x: x if x is not None and math.isfinite(x) else None
            meta = dict(art="servotest", teil=self.teil, fw="jetson", abbruch=abbruch, danach="stand", gelenk=v.gelenk, gelenke=self.namen, ids=dict(v.ids), register=v.register,
                        abschnitte=list(S.ABSCHNITTE), akku_volt=[endlich(v.volt_vorher), endlich(v.volt)], temperatur=dict(v.temps),
                        grundstellung=[math.radians(self.steh[n]) for n in self.namen], ruhe_abweichung_rad={n: math.radians(x) for n, x in self.ruhe_ab.items()}, grenzen_rad={n: list(map(math.radians, w)) for n, w in self.grenzen.items()},
                        versatz_rad=G.versatz_rad(self.daten, self.namen), richtung={n: self.daten["gelenke"][n]["richtung"] for n in self.namen},
                        einstellungen={"takt_hz": TAKT_HZ, "max_motor_rad_s": math.radians(TEMPO_MAX)}, uhr=time.time(), monotonic=time.monotonic(), takte=m, zeilen=m)
            reihe = {s: np.array([x[s] for x in z], dtype=np.float64 if s == "t" else np.float32) for s in z[0]}
            leer = lambda *n: np.full((m, *n), np.nan, dtype=np.float32)
            reihe.update(obs=leer(101), aktion=leer(14), acc_roh=leer(3), lage=leer(3), phase=leer(), stand=np.full(m, 4, dtype=np.float32))
            os.makedirs(ordner, exist_ok=True); ms, ziel = int(meta["uhr"] * 1000), None
            while ziel is None or os.path.exists(ziel):
                ziel = os.path.join(ordner, time.strftime("lauf_%Y%m%d_%H%M%S", time.localtime(ms // 1000)) + f"_{ms % 1000:03d}.npz"); ms += 1
            with open(ziel + ".tmp", "wb") as f: np.savez(f, meta=np.array(json.dumps(meta, ensure_ascii=False)), **reihe)
            os.replace(ziel + ".tmp", ziel); self.dateien.append(ziel)
            print(f"  Mitschrift: {os.path.basename(ziel)}, {m} Takte", flush=True)
        except Exception as e:
            print(f"  Mitschrift nicht gesichert: {type(e).__name__}: {e}"[:200], flush=True)
            if v.gelenk and not abbruch: v.ergebnis[v.gelenk] = "gemessen, aber nicht gespeichert"
