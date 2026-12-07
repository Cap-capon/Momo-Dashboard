#!/usr/bin/env python3
"""Fährt EINEN eingebauten Servo langsam auf die Mitte (Position 2048) und hält ihn dort, z. B. um ein Horn oder einen Finger in
Nullstellung aufzusetzen („rechter arm servo hand schließen muss auf 0 gestellt werden, dann kann ich den
Finger ranschrauben“). Sucht den Bus-Adapter selbst (alle CH343-Adapter 1a86:55d3, der erste, an dem die ID antwortet).
Momo muss nicht angehalten werden; Hals (30–33) und Antennen (40/41) lehnt es ab, die steuert das laufende Programm.

Aufruf auf dem Jetson:  python3 servo_mitte.py 64            Greifer rechts (gelenke.py: arm_r_5)
                        python3 servo_mitte.py 64 --aus      danach Kraft wieder aus
Erwartet: „jetzt bei 2048 ± 10“. Weicht es mehr ab, steht der Servo an einer Winkelgrenze (servo_konfig.py --zeigen).
"""
import argparse
import sys
import time

from feetech import Bus, R_SOLL, R_IST, R_DREHMOMENT

R_TEMPO = 0x2E                     # Soll-Tempo (2 Bytes, Schritte/s), Feetech STS-Speichertabelle
TEMPO = 300                        # langsam: 2048 Schritte in knapp 7 s
GESPERRT = set(range(30, 34)) | {40, 41}


def adapter_finden(sid):
    from serial.tools import list_ports
    for p in sorted(x.device for x in list_ports.comports() if (x.vid, x.pid) == (0x1A86, 0x55D3)):
        try: b = Bus(p)
        except (SystemExit, Exception): continue
        for _ in range(3):
            try:
                if b.ping(sid): return p, b
            except Exception: pass
            time.sleep(0.1)
    return None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id", type=int)
    ap.add_argument("--aus", action="store_true", help="Kraft aus (nach dem Schrauben)")
    a = ap.parse_args()
    if a.id in GESPERRT: sys.exit(f"Servo {a.id} gehört zu Hals oder Antennen: die steuert das laufende Programm (hals.py --mitte für den Hals)")
    p, b = adapter_finden(a.id)
    if not b: sys.exit(f"Servo {a.id} antwortet an keinem Bus-Adapter")
    if a.aus:
        b.schreiben(a.id, R_DREHMOMENT, [0]); print(f"{p}: Servo {a.id} Kraft aus"); return
    ist = b.lesen_u16(a.id, R_IST)
    if ist is None: sys.exit(f"{p}: Servo {a.id} antwortet, Stellung nicht lesbar")
    print(f"{p}: Servo {a.id} steht bei {ist}")
    b.schreiben_u16(a.id, R_SOLL, ist)               # erst halten, wo er steht (kein Sprung beim Einschalten)
    b.schreiben_u16(a.id, R_TEMPO, TEMPO)
    b.schreiben(a.id, R_DREHMOMENT, [1])
    b.schreiben_u16(a.id, R_SOLL, 2048)
    time.sleep(abs(2048 - ist) / TEMPO + 1.0)
    neu = b.lesen_u16(a.id, R_IST)
    print(f"jetzt bei {neu} (Soll 2048), Kraft bleibt an" + ("" if neu is not None and abs(neu - 2048) <= 10 else
          " – mehr als 10 daneben: Winkelgrenze? python3 servo_konfig.py <PORT> --id %d --zeigen" % a.id))


if __name__ == "__main__":
    main()
