#!/usr/bin/env python3
"""Prüft:      Die UART-Leitung Pi ↔ Jetson in beide Richtungen.
Verkabelung: Pi Pin 8 (TXD) → Jetson J12 Pin 10 (RXD); Pi Pin 10 (RXD) ← Jetson Pin 8 (TXD); Pi Pin 20 (GND) ↔ Jetson Pin 6.
             Karte D6. 3,3 V, 115200 8N1. TX und RX sind GEKREUZT: TX des einen an RX des anderen.
Erwartet:    Jede Seite sieht die Zeilen der anderen. Nichts kommt an = TX/RX vertauscht oder Masse fehlt.

Aufruf:  Jetson:  python3 uart_pi_jetson.py /dev/ttyTHS1 jetson
         Pi:      python3 uart_pi_jetson.py /dev/serial0 pi
Erst eine Seite starten, dann die andere. Auf dem Pi vorher: raspi-config → Serial: Konsole AUS, Port AN.
Auf dem Jetson: sudo usermod -aG dialout $USER; falls getty auf ttyTHS1 läuft: sudo systemctl stop nvgetty.
Einzeltest ohne Gegenstelle: Pin 8 und 10 am selben Rechner mit einer Drahtbrücke verbinden → Echo der eigenen Zeilen.
"""
import sys
import time

try:
    import serial
except ImportError:
    sys.exit("pyserial fehlt:  pip3 install pyserial")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    port, name = sys.argv[1], sys.argv[2]
    try:
        s = serial.Serial(port, 115200, timeout=0.2)
    except serial.SerialException as e:
        sys.exit(f"Port {port}: {e}")
    n, empfangen = 0, 0
    print(f"{name}: sende jede Sekunde 'hallo von {name} #n', zeige alles, was ankommt. Strg-C beendet.")
    try:
        while True:
            n += 1
            s.write(f"hallo von {name} #{n}\n".encode())
            t0 = time.time()
            while time.time() - t0 < 1.0:
                z = s.readline()
                if z:
                    empfangen += 1
                    print(f"  empfangen: {z.decode(errors='replace').strip()}")
            if n % 5 == 0 and empfangen == 0:
                print(f"  nach {n} s nichts empfangen: Gegenseite läuft? TX↔RX gekreuzt? GND verbunden? Konsole auf dem Port aus?")
    except KeyboardInterrupt:
        print(f"\n{empfangen} Zeilen empfangen, {n} gesendet.")


if __name__ == "__main__":
    main()
