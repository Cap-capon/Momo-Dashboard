#!/usr/bin/env python3
"""Leitung vom Jetson zum Rückenmark (Raspberry Pi) über UART D6 (/dev/ttyTHS1 ↔ /dev/serial0, 115200 Bd, JSON-Zeilen).

seinen Zustand ({"t":"state", "bat":{"v","a"}, "akku_pct", "mode", "fall", "stop", …}); bisher las niemand mit. Strom und Spannung kommen
vom INA226 am Akku: Strom positiv = Verbrauch, negativ = der Akku wird geladen (ina226_test.py, Vorzeichen in rueckenmark.json).

Von sich aus schickt die Leitung nichts. Was über senden() geht, bekommt beim Vorwärtslaufen den Lenk-Ausgleich
(lenk_trimm.py); sonst geht alles unverändert durch. Laufen und Reflexe hängen nie am Jetson (das Rückenmark läuft ohne Jetson weiter).
Die Seite „Gelenke einrichten“ (gelenke_werkstatt.py, Momo - Tools) teilt sich die Leitung über abo(): zwei Leser am selben Port würden
sich die Zeilen gegenseitig wegnehmen.

Aufruf von Hand (Momo vorher anhalten): python3 rueckenmark_leitung.py   → zeigt Zustand und Akku jede Sekunde
"""
import json
import os
import queue
import threading
import time

import lenk_trimm

PORT = os.environ.get("MOMO_RM_PORT", "/dev/ttyTHS1")
BAUD = 115200
FRISCH_S = 3.0                     # älter: kein Zustand mehr (Pi aus, Leitung ab)
LAEDT_AB_A = -0.15                 # MESSEN: Strom darunter = Akku wird geladen (Rauschen des INA226 im Leerlauf liegt darunter)
ZUSTAND = {}                       # letzter Zustand des Rückenmarks, "_t" = Empfangszeit (time.monotonic())


def akku_aus_zustand(z=None, jetzt=None):
    """Akku aus dem Zustand des Rückenmarks. → {"volt", "strom", "prozent", "laedt", "quelle"} oder None (kein frischer Zustand)."""
    z = ZUSTAND if z is None else z
    jetzt = time.monotonic() if jetzt is None else jetzt
    if not z or jetzt - z.get("_t", -1e9) > FRISCH_S: return None
    b = z.get("bat") or {}
    if b.get("v") is None: return None
    a = b.get("a")
    return {"volt": round(float(b["v"]), 2), "strom": None if a is None else round(float(a), 2), "prozent": z.get("akku_pct"),
            "laedt": None if a is None else float(a) < LAEDT_AB_A, "quelle": "Rückenmark (INA226)", "zeit": time.strftime("%H:%M:%S")}


class Leitung:
    """Ein Lesefaden am Port; jede Meldung geht an ZUSTAND (nur "state") und an alle Abos."""

    def __init__(self, port=PORT, baud=BAUD, geraet=None, melden=print, trimm=None):
        self.port, self.baud, self.g, self.melden = port, baud, geraet, melden
        self.sperre, self.abos, self.laeuft = threading.Lock(), [], False
        self.fehler, self.n = None, 0
        self.vor_senden = []                   # f(m) vor jeder Nachricht: laufsteuerung.py merkt so, wenn jemand torque_off schickt
        self.trimm = trimm if trimm is not None else lenk_trimm.LenkTrimm()

    def starten(self):
        if self.g is None:
            import serial
            self.g = serial.Serial(self.port, self.baud, timeout=0.1)
        self.laeuft = True
        threading.Thread(target=self._lauf, daemon=True).start()
        return self

    def _lauf(self):
        puffer = b""
        while self.laeuft:
            try: d = self.g.read(4096)
            except Exception as e:
                if self.fehler is None: self.melden(f"  Rückenmark-Leitung: Lesefehler ({type(e).__name__}), versuche weiter")
                self.fehler = type(e).__name__; time.sleep(1.0); continue
            puffer += d or b""
            while b"\n" in puffer:
                z, puffer = puffer.split(b"\n", 1)
                try: m = json.loads(z.decode("utf-8"))
                except Exception: continue
                if not isinstance(m, dict): continue
                self.n += 1
                if m.get("t") == "state":
                    alt = akku_aus_zustand()
                    ZUSTAND.update(m, _t=time.monotonic())        # ohne clear(): ein gleichzeitiger Leser sieht nie ein leeres Dict
                    neu = akku_aus_zustand()
                    if neu and neu["laedt"] is not None and (alt is None or alt["laedt"] != neu["laedt"]):
                        self.melden(f"  Akku: {'wird geladen' if neu['laedt'] else 'wird nicht geladen'} ({neu['strom']:+.2f} A, {neu['volt']:.2f} V)")
                with self.sperre: abos = list(self.abos)
                for q in abos:
                    try: q.put_nowait(m)
                    except queue.Full: pass
            if len(puffer) > 8192: puffer = b""

    def senden(self, m):
        for f in list(self.vor_senden): f(m)
        m = self.trimm.anwenden(m)
        with self.sperre: self.g.write((json.dumps(m, separators=(",", ":"), ensure_ascii=False) + "\n").encode())

    def abo(self):
        """Für gelenke_werkstatt.Werkstatt(leitung_fabrik=…): Objekt mit senden/lesen/schliessen wie dessen Leitung."""
        q = queue.Queue(maxsize=2000)
        with self.sperre: self.abos.append(q)
        leitung = self

        class Abo:
            def __init__(self): self.q = q
            def senden(self, m): leitung.senden(m)
            def lesen(self):
                aus = []
                try:
                    aus.append(q.get(timeout=0.05))
                    while True: aus.append(q.get_nowait())
                except queue.Empty: pass
                return aus
            def schliessen(self):
                with leitung.sperre:
                    if q in leitung.abos: leitung.abos.remove(q)
        return Abo()


if __name__ == "__main__":
    l = Leitung().starten()
    while True:
        time.sleep(1.0)
        a = akku_aus_zustand()
        print(f"Meldungen {l.n:5d} | Modus {ZUSTAND.get('mode')} | Akku {a}" if a else f"Meldungen {l.n:5d} | kein frischer Zustand", flush=True)
