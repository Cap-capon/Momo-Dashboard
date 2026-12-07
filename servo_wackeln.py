#!/usr/bin/env python3
"""Prüft:      Drehrichtung und Freigängigkeit eines Gelenks: Servo fährt ±10° um die Mitte, dreimal.
Verkabelung: wie servo_ping.py (Bus-Adapter am Rechner, Servo am Bus).
Erwartet:    Das Gelenk bewegt sich sichtbar in beide Richtungen und kommt bei 2048 ±10 an.
             Position steigt = Drehung gegen den Uhrzeigersinn auf die Welle gesehen (Feetech-Konvention).

Aufruf: python3 servo_wackeln.py /dev/ttyACM0 12 [--grad 10] [--runden 3]
Vorher sicherstellen, dass nichts im Weg ist. Bei Widerstand sofort Strom weg.
"""
import argparse
import time
from feetech import Bus, R_DREHMOMENT, R_SOLL, R_IST, R_LAST


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port"); ap.add_argument("id", type=int)
    ap.add_argument("--grad", type=float, default=10.0); ap.add_argument("--runden", type=int, default=3)
    a = ap.parse_args()
    bus = Bus(a.port)
    if not bus.ping(a.id):
        raise SystemExit(f"ID {a.id} antwortet nicht.")
    schritte = int(a.grad * 4096 / 360)
    bus.schreiben(a.id, R_DREHMOMENT, [1])
    try:
        for r in range(a.runden):
            for ziel, name in ((2048 + schritte, f"+{a.grad:.0f}°"), (2048 - schritte, f"-{a.grad:.0f}°"), (2048, "Mitte")):
                bus.schreiben_u16(a.id, R_SOLL, ziel)
                time.sleep(0.8)
                ist, last = bus.lesen_u16(a.id, R_IST), bus.lesen_u16(a.id, R_LAST)
                last = (last & 0x3FF) if last is not None else None
                print(f"Runde {r + 1}: Ziel {name:6} ({ziel})  ist {ist}  Last {last}")
                if last is not None and last > 600:
                    print("  ACHTUNG: hohe Last. Gelenk klemmt oder stößt an. Strom weg, prüfen.")
    finally:
        bus.schreiben_u16(a.id, R_SOLL, 2048)
        time.sleep(0.8)
        bus.schreiben(a.id, R_DREHMOMENT, [0])
        print("Drehmoment aus, Servo steht auf Mitte.")


if __name__ == "__main__":
    main()
