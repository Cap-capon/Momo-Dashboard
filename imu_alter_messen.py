#!/usr/bin/env python3
"""Misst auf dem Pi zwei Dinge, bevor Momo läuft: wie alt die Werte des Lagesensors sind, wenn die Policy sie benutzt, und wie lange
die Policy rechnet. Liest nur: kein Schreiben auf den Servo-Bus, keine Einstellung am Lagesensor, keine Datei.

Gemessen wird mit dem Code, der auf dem Pi liegt: Lese-Faden des Lagesensors (imu_mit_sperre), Beobachtung, Laeufer.rechnen und
Rechner aus rueckenmark.py, im selben 50-Hz-Takt. Das Ergebnis der Policy wird verworfen.

Der Dienst muss vorher aus sein, sonst ist der Servo-Bus belegt (beim Stoppen werden die Servos stromlos, Momo halten oder aufbocken):
  sudo systemctl stop momo-rueckenmark
  ~/duck-venv/bin/python imu_alter_messen.py [--policy weitere.onnx]
  sudo systemctl start momo-rueckenmark

Nicht enthalten: die Verzögerung im BNO055 selbst, das Schreiben an die Servos, Leitung zum Jetson, Akku- und Temperaturmessung.
"""
import argparse
import importlib
import json
import os
import queue
import subprocess
import sys
import threading
import time

NDOF, ADRESSE = 0x0C, 0x28
ANLAUF_S = 3.0                       # so lange wird gerechnet, aber nicht gewertet


class NurLesen(Exception):
    """Etwas wollte schreiben."""


class I2CNurLesen:
    """I2C-Gerät, das nur „Registeradresse senden, dann lesen“ durchlässt."""

    def __init__(self, geraet): self.geraet = geraet
    def __enter__(self): self.geraet.__enter__(); return self
    def __exit__(self, *a): return self.geraet.__exit__(*a)
    def write(self, *a, **k): raise NurLesen("Schreiben an den Lagesensor verhindert")

    def write_then_readinto(self, aus, ein, *, out_start=0, out_end=None, in_start=0, in_end=None):
        if (len(aus) if out_end is None else out_end) - out_start != 1: raise NurLesen("Schreiben an den Lagesensor verhindert")
        self.geraet.write_then_readinto(aus, ein, out_start=out_start, out_end=out_end, in_start=in_start, in_end=in_end)


class BusNurLesen:
    """Servo-Bus (rustypot), an dem nur die Lesebefehle erreichbar sind."""

    def __init__(self, io): self._io = io

    def __getattr__(self, n):
        if not n.startswith("read_"): raise NurLesen(f"{n} am Servo-Bus verhindert")
        return getattr(self._io, n)


class MitZeit(queue.Queue):
    """Übergabe vom Lese-Faden: merkt sich zu jeder Messung, wann der Kreisel gelesen wurde. Gestempelt wird vor dem Warten auf den
    freien Platz, sonst fehlte genau die Zeit, um die es geht."""

    def __init__(self, chip): super().__init__(maxsize=1); self.chip = chip
    def put(self, d, *a, **k): d["gelesen"] = self.chip.gelesen; super().put(d, *a, **k)


def chip_bauen():
    """BNO055 der Adafruit-Bibliothek ohne deren __init__: das setzte den Chip zurück und löschte Einbaulage und Kalibrierung."""
    import adafruit_bno055 as B
    import board, busio
    from adafruit_bus_device.i2c_device import I2CDevice

    class Chip(B.BNO055_I2C):
        gelesen = None
        def __init__(self, i2c):
            self.buffer = bytearray(2)
            self.i2c_device = I2CNurLesen(I2CDevice(i2c, ADRESSE, probe=False))
        @property
        def gyro(self):
            t = time.monotonic(); w = super().gyro; self.gelesen = t
            return w

    return Chip(busio.I2C(board.SCL, board.SDA))


def imu_bauen(R, takt_hz):
    """Lagesensor wie im Rückenmark (dessen Lese-Faden, dessen Schutz gegen Bitfehler), aber ohne den Chip einzustellen."""
    from mini_bdx_runtime import raw_imu

    def nur_anschliessen(self, sampling_freq, **_):
        self.sampling_freq, self.x_offset, self.imu = sampling_freq, 0, chip_bauen()
        if self.imu.mode != NDOF: raise RuntimeError("Lagesensor misst nicht. Den Dienst momo-rueckenmark einmal starten, er stellt ihn ein")
        self.last_imu_data = {"gyro": [0, 0, 0], "accelero": [0, 0, 0]}
        self.imu_queue = MitZeit(self.imu)
        threading.Thread(target=self.imu_worker, daemon=True).start()

    original, raw_imu.Imu.__init__ = raw_imu.Imu.__init__, nur_anschliessen
    try: return R.imu_mit_sperre(int(takt_hz))
    finally: raw_imu.Imu.__init__ = original


def bus_bauen(R, k):
    """→ PiHardware mit offenem Servo-Bus, an dem Schreiben nicht geht."""
    import rustypot
    original = rustypot.feetech
    rustypot.feetech = lambda *a, **b: BusNurLesen(original(*a, **b))
    try:
        hw = R.PiHardware(k); hw.gelenke_laden(); hw._bus_oeffnen()
    finally: rustypot.feetech = original
    return hw


class Uhr:
    """Policy mit Stoppuhr."""

    def __init__(self, policy): self.policy, self.ms = policy, []

    def infer(self, obs):
        t = time.perf_counter(); a = self.policy.infer(obs); self.ms.append((time.perf_counter() - t) * 1000)
        return a


def laeufer_bauen(R, k, hw, imu, fuesse, modell):
    """Wie PiHardware.verbinden, nur mit Stoppuhr um die Policy."""
    from mini_bdx_runtime.onnx_infer import OnnxInfer
    from mini_bdx_runtime.poly_reference_motion import PolyReferenceMotion
    from v2_rl_walk_mujoco import RLWalk
    uhr = Uhr(OnnxInfer(modell, awd=True))
    versatz = hw.hwi.duck_config.phase_frequency_factor_offset if k.get("phase_versatz") is None else k["phase_versatz"]
    l = R.Laeufer(RLWalk, hw.hwi, imu, fuesse, uhr, PolyReferenceMotion(R.pfad(k["polynom"])), k["action_scale"], versatz, None,
                  begrenzen=hw._begrenzen, max_rad_s=k.get("max_motor_rad_s"), takt_hz=k["takt_hz"],
                  kopf_aktion_null=k.get("kopf_aktion_null", False), frist=k.get("policy_frist_s", R.POLICY_FRIST_S), gleich_s=0.0)
    l.vorrechnen()
    return l, uhr


def messen(R, k, hw, imu, fuesse, modell, sekunden):
    import numpy as np
    l, uhr = laeufer_bauen(R, k, hw, imu, fuesse, modell)
    dt = 1.0 / k["takt_hz"]; alter, bis_ziel, arbeit, takte, ohne, alt, gleich = [], [], [], [], 0, None, 0
    hw.imu, hw.war, hw.laeufer = imu, "walk", l        # „walk“: die Prüfung im Stand läse den Sensor zusätzlich
    start, vorher = time.monotonic(), None
    while True:
        t = time.monotonic()                               # Schleife wie Rueckenmark.laufen
        if t - start >= ANLAUF_S + sekunden: break
        werten = t - start >= ANLAUF_S
        hw.lage(t)
        geholt = {}
        hole = imu.get_data
        def get_data():
            geholt["d"], geholt["t"] = hole(), time.monotonic(); return geholt["d"]
        imu.get_data = get_data
        try: d = l.rechnen([0.0] * 7)
        finally: del imu.get_data
        fertig = time.monotonic(); gelesen = geholt["d"].get("gelesen")
        if d is not None: l.rl.motor_targets = np.array([d[n] for n in l.rl.hwi.joints], dtype=float)
        if werten:
            if d is None: ohne += 1
            if gelesen is not None: alter.append((geholt["t"] - gelesen) / dt); bis_ziel.append((fertig - gelesen) / dt)
            if geholt["d"] is alt: gleich += 1
            if vorher is not None: takte.append((t - vorher) * 1000)
            arbeit.append((fertig - t) * 1000)
        else: uhr.ms.clear()
        alt, vorher = geholt["d"], t
        time.sleep(max(0.0, dt - (time.monotonic() - t)))
    l.policy.beenden()
    if not alter: raise RuntimeError("Keine Zeitstempel vom Lagesensor: Dieses Rückenmark übergibt die Messwerte anders, das Messprogramm muss angepasst werden")
    def z(x): return {"median": round(float(np.median(x)), 2), "p95": round(float(np.percentile(x, 95)), 2), "p99": round(float(np.percentile(x, 99)), 2), "max": round(float(max(x)), 2)}
    return {"policy": os.path.basename(modell), "takte": len(arbeit), "ohne_ziel": ohne, "derselbe_wert_nochmal": gleich, "imu_alter_takte": z(alter),
            "gelesen_bis_ziel_takte": z(bis_ziel), "rechenzeit_ms": z(uhr.ms), "aufrufe": len(uhr.ms), "arbeit_je_takt_ms": z(arbeit), "takt_ms": z(takte),
            "takte_zu_spaet": sum(x > 1.5 * dt * 1000 for x in takte)}


def urteil(p95):
    """Im Zwilling geprüft sind genau 1 Takt (trägt) und 2 Takte (stürzt zu oft)."""
    if p95 <= 1.0: return "passt", "höchstens 1 Takt, im Zwilling geprüft"
    if p95 < 1.5: return "unklar", "zwischen 1 und 1,5 Takten: nicht laufen, erst im Zwilling nachrechnen lassen"
    return "nicht laufen", "näher an 2 Takten als an 1, im Zwilling stürzt er damit zu oft"


def dienst_laeuft():
    try: return subprocess.run(["systemctl", "is-active", "--quiet", "momo-rueckenmark"], timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired): return False


def main():
    p = argparse.ArgumentParser(description="Alter der Lagesensor-Werte und Rechenzeit der Policy, nur lesend")
    p.add_argument("--rueckenmark", default="~/momo/rueckenmark", help="Ordner mit rueckenmark.py")
    p.add_argument("--policy", action="append", default=[], help="weitere Policy (.onnx), mehrfach möglich")
    p.add_argument("--sekunden", type=float, default=120.0, help="je Policy")
    a = p.parse_args()
    if dienst_laeuft(): sys.exit("Der Dienst momo-rueckenmark läuft und belegt den Servo-Bus. Momo halten oder aufbocken, dann: sudo systemctl stop momo-rueckenmark")
    sys.path.insert(0, os.path.abspath(os.path.expanduser(a.rueckenmark)))
    R = importlib.import_module("rueckenmark")
    k = R.lade_konfig()
    modelle = [R.pfad(k["modell"])] + [os.path.abspath(os.path.expanduser(m)) for m in a.policy]
    for m in modelle:
        if not os.path.exists(m): sys.exit(f"Policy fehlt: {m}")
    hw = bus_bauen(R, k)
    from mini_bdx_runtime.feet_contacts import FeetContacts
    fuesse, imu = FeetContacts(), imu_bauen(R, k["takt_hz"])
    if hw.hwi.get_present_positions() is None: sys.exit("Servos nicht lesbar: Akku an? Bus-Adapter gesteckt?")
    print(f"Rückenmark {R.FW}. Nur lesen, die Servos bleiben, wie sie sind. Je Policy {a.sekunden:.0f} s.\n", flush=True)
    aus = []
    for m in modelle:
        e = messen(R, k, hw, imu, fuesse, m, a.sekunden); e["urteil"], warum = urteil(e["imu_alter_takte"]["p95"]); aus.append(e)
        i, r, t = e["imu_alter_takte"], e["rechenzeit_ms"], e["takt_ms"]
        print(f"{e['policy']}\n  IMU-Alter    Median {i['median']:.2f} Takte, 95 % unter {i['p95']:.2f}, höchstens {i['max']:.2f}\n  Urteil       {e['urteil'].upper()}: {warum}\n"
              f"  Rechenzeit   Median {r['median']:.2f} ms, 99 % unter {r['p99']:.2f} ms ({e['aufrufe']} Aufrufe)\n"
              f"  Takt         Median {t['median']:.1f} ms, {e['takte_zu_spaet']} von {e['takte']} zu spät, Arbeit je Takt 95 % unter {e['arbeit_je_takt_ms']['p95']:.1f} ms\n", flush=True)
    print("Die Verzögerung im Lagesensor selbst kommt dazu, sie ist hier nicht messbar.\n")
    print(json.dumps({"fw": R.FW, "ergebnisse": aus}, ensure_ascii=False))


if __name__ == "__main__":
    main()
    sys.stdout.flush(); os._exit(0)                        # der Lese-Faden hält sonst den I2C-Bus beim Beenden fest
