#!/usr/bin/env python3
"""Gibt dem einen Arm-Servo mit Werksnummer 1 seine Nummer (50 = linke Schulter, 60 = rechte Schulter), ohne ihn zu bewegen.
Anders als servo_konfig.py dürfen die übrigen Arm-Servos angeschlossen bleiben, und es fährt nichts auf Mitte: für eingebaute Servos.
Verkabelung: nur EIN Servo mit Nummer 1 darf stecken. Antworten zwei, überlagern sie sich; das wird erkannt und abgelehnt.

Aufruf:  python3 servo_nummer.py PORT 50            nur prüfen
         python3 servo_nummer.py PORT 50 --schreiben
"""
import sys, time
from feetech import Bus, R_DREHMOMENT, R_EPROM
from servo_konfig import R_D, R_DREH_MAX, R_I, R_MAX, R_MIN, R_MODUS, R_P, R_TEMP_MAX

WERTE = {"Min-Winkel": (R_MIN, 2, 0), "Max-Winkel": (R_MAX, 2, 4095), "Max-Temperatur": (R_TEMP_MAX, 1, 70), "Max-Drehmoment": (R_DREH_MAX, 2, 1000),
         "P": (R_P, 1, 32), "D": (R_D, 1, 0), "I": (R_I, 1, 0), "Betriebsart": (R_MODUS, 1, 0)}


def pruefen(bus, neu):
    """Grund, warum die Nummer nicht vergeben werden darf, oder None."""
    if neu not in (50, 60): return "nur 50 (links) oder 60 (rechts)"
    if any(bus.ping(neu) for _ in range(3)): return f"Nummer {neu} gibt es schon"
    pos = [bus.lesen_u16(1, 56) for _ in range(20)]
    da = [p for p in pos if p is not None]
    if not da and not any(bus.ping(1) for _ in range(20)): return "kein Servo mit Nummer 1 am Bus"
    if len(da) < 19 or max(da) - min(da) > 20: return f"zwei Servos mit Nummer 1 (nur {len(da)} von 20 Antworten sauber), einen abstecken"
    s = bus.status(1)
    if s["modell"] != "STS3215" or not 9.0 <= s["spannung"] <= 12.8: return f"falscher Servo oder falsche Spannung: {s}"


def vergeben(bus, neu):
    lies = lambda i, r, n: bus.lesen_u8(i, r) if n == 1 else bus.lesen_u16(i, r)
    bus.schreiben(1, R_DREHMOMENT, [0])
    if bus.lesen_u8(1, R_DREHMOMENT) != 0: return False, "Servo wird nicht stromlos"
    ok, text = bus.id_setzen(1, neu)
    if not ok: return False, text
    bus.schreiben(neu, R_EPROM, [0]); time.sleep(0.02)
    for r, n, w in WERTE.values():
        if lies(neu, r, n) != w: bus.schreiben(neu, r, [w]) if n == 1 else bus.schreiben_u16(neu, r, w); time.sleep(0.01)
    bus.schreiben(neu, R_EPROM, [1]); time.sleep(0.05)
    falsch = [k for k, (r, n, w) in WERTE.items() if lies(neu, r, n) != w]
    return not falsch, text + (f", aber abweichend: {', '.join(falsch)}" if falsch else ", alle Einstellungen stimmen")


if __name__ == "__main__":
    bus, neu = Bus(sys.argv[1]), int(sys.argv[2]); grund = pruefen(bus, neu)
    if grund: sys.exit("Abgelehnt: " + grund)
    print(f"Bereit: ein Servo mit Nummer 1, {bus.status(1)}")
    if "--schreiben" in sys.argv: ok, text = vergeben(bus, neu); print(text); sys.exit(0 if ok else 1)
