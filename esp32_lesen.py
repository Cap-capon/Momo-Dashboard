#!/usr/bin/env python3
"""Prüft:      Kommt der ESP32-S3-Zero (Front-Sensorik) am Jetson an und liefert er Sensorzeilen.
Verkabelung: ESP32 USB-C → Jetson USB-A 4 (Karte D9). Die Sensoren hängen am ESP32 (esp32_front/esp32_front.ino).
Erwartet:    Beim Start Zeilen {"init":…,"ok":1} für alle fünf Sensoren, dann 10 Zeilen/s mit Abständen in mm.
             Hand vor einen Sensor: Wert sinkt, unter 150 mm wird "stop":1 und Pi GPIO 17 geht auf low.

Aufruf auf dem Jetson: python3 esp32_lesen.py [/dev/ttyACM0]
Der ESP32 meldet sich als /dev/ttyACM* (USB-CDC). Welcher: ls -l /dev/serial/by-id/
"""
import json
import sys

try:
    import serial
except ImportError:
    sys.exit("pyserial fehlt:  pip3 install pyserial")


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
    try:
        s = serial.Serial(port, 115200, timeout=1.0)
    except serial.SerialException as e:
        sys.exit(f"Port {port}: {e}\n  ls -l /dev/serial/by-id/  zeigt, welcher ttyACM der ESP32 ist (Bus-Adapter sind CH343).")
    print(f"Lese {port}, Strg-C beendet.")
    leer = 0
    try:
        while True:
            z = s.readline().decode(errors="replace").strip()
            if not z:
                leer += 1
                if leer == 5:
                    print("5 s nichts: Sketch geflasht? Reset-Taste am ESP32 drücken. Richtiger Port?")
                continue
            leer = 0
            try:
                d = json.loads(z)
            except json.JSONDecodeError:
                print("  roh:", z); continue
            if "init" in d:
                print(f"  {d['init']:12} {'OK' if d['ok'] else 'FEHLT: Verkabelung/XSHUT prüfen'}  Adresse {d.get('adr')}")
            else:
                print(f"  links {d['links']:5} rechts {d['rechts']:5} Kante L {d['kl']:5} R {d['kr']:5} "
                      f"Mitte min {d['mitte_min']:5} mm  US {d['us_cm']:6.1f} cm  STOP {d['stop']}", end="\r")
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
