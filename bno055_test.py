#!/usr/bin/env python3
"""Prüft:      Antwortet der BNO055 am I²C des Pi und liefert er Lagewinkel.
Verkabelung: Pi Pin 1 (3,3 V) → QT rot, Pin 3 (SDA) → QT blau, Pin 5 (SCL) → QT gelb, Pin 9 (GND) → QT schwarz
             (Karte D4, STEMMA-QT-Kabel). ADR offen → Adresse 0x28.
Erwartet:    Chip-ID 0xA0, Temperatur Raumwert, Euler-Winkel ändern sich beim Kippen der Platine.

Aufruf auf dem Pi: python3 bno055_test.py            (raspi-config: I2C an; pip3 install smbus2)
Vorher: i2cdetect -y 1 muss 0x28 zeigen (und 0x40 für den INA226).
Achsen: Die Platine sitzt an der Mittelrippe des Trägers (Bauch v2): Platinen-u → −x (nach hinten),
Platinen-v → +z (nach oben), Normale → +y (nach links). Im Rückenmark deshalb AXIS_MAP_CONFIG/SIGN setzen,
bevor Winkel verwendet werden. Dieses Skript zeigt die Rohachsen des Chips.
"""
import struct
import sys
import time

try:
    from smbus2 import SMBus
except ImportError:
    sys.exit("smbus2 fehlt:  pip3 install smbus2")

ADR, BUS = 0x28, 1
R_CHIP_ID, R_OPR_MODE, R_PWR_MODE, R_TEMP, R_EULER, R_CALIB = 0x00, 0x3D, 0x3E, 0x34, 0x1A, 0x35
MODE_CONFIG, MODE_NDOF = 0x00, 0x0C


def main():
    try:
        b = SMBus(BUS)
        chip = b.read_byte_data(ADR, R_CHIP_ID)
    except OSError as e:
        sys.exit(f"Kein Gerät auf 0x{ADR:02X}: {e}\n  Prüfen: i2cdetect -y 1 · QT-Kabel in der Buchse eingerastet? · 3,3 V an VIN? · SDA/SCL vertauscht?")
    if chip != 0xA0:
        sys.exit(f"Chip-ID 0x{chip:02X}, erwartet 0xA0: das ist kein BNO055 (Adresse belegt von etwas anderem?)")
    print("BNO055 antwortet, Chip-ID 0xA0")
    b.write_byte_data(ADR, R_OPR_MODE, MODE_CONFIG); time.sleep(0.03)
    b.write_byte_data(ADR, R_PWR_MODE, 0x00); time.sleep(0.01)
    b.write_byte_data(ADR, R_OPR_MODE, MODE_NDOF); time.sleep(0.03)
    print(f"Temperatur {b.read_byte_data(ADR, R_TEMP)} °C (Soll: Raumtemperatur ±3)")
    print("Euler-Winkel (Heading/Roll/Pitch) und Kalibrierstatus (sys gyr acc mag, je 0–3). Platine kippen, Strg-C beendet.")
    try:
        while True:
            raw = b.read_i2c_block_data(ADR, R_EULER, 6)
            h, r, p = (v / 16.0 for v in struct.unpack("<hhh", bytes(raw)))
            c = b.read_byte_data(ADR, R_CALIB)
            print(f"  H {h:7.1f}°  R {r:7.1f}°  P {p:7.1f}°   cal {(c >> 6) & 3}{(c >> 4) & 3}{(c >> 2) & 3}{c & 3}", end="\r")
            time.sleep(0.2)
    except KeyboardInterrupt:
        print()
    except OSError as e:
        sys.exit(f"\nLesefehler: {e}. Bekanntes Clock-Stretching-Problem des Pi: in /boot/config.txt dtparam=i2c_arm_baudrate=10000, neu starten.")


if __name__ == "__main__":
    main()
