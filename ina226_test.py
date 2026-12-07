#!/usr/bin/env python3
"""Prüft:      Antwortet der INA226 und misst er Akkuspannung und Strom.
Verkabelung: Logik: VCC/GND/SDA/SCL über das zweite QT-Kabel vom BNO055 (Karte D5), Adresse 0x40 (A0, A1 auf GND).
             Leistung: Akku → Hauptsicherung 15 A → IN+, IN− → Werkstatt-XT60 , 12 AWG.
             Shunt 2 mΩ auf der Platine.
Erwartet:    Manufacturer-ID 0x5449, Die-ID 0x226x (letzte Stelle = Chip-Revision; Datenblatt nennt 0x2260).
             Busspannung = Akkuspannung (10,5–12,6 V). Strom ≈ 0 ohne Last, positiv bei Verbrauch.
             Negativ = IN+/IN− vertauscht (Messung geht trotzdem, Vorzeichen in Software drehen).

Aufruf auf dem Pi: python3 ina226_test.py
"""
import struct
import sys
import time

try:
    from smbus2 import SMBus
except ImportError:
    sys.exit("smbus2 fehlt:  pip3 install smbus2")

ADR, BUS = 0x40, 1
R_CONFIG, R_SHUNT, R_BUS, R_POWER, R_CURRENT, R_CAL, R_MAN, R_DIE = 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0xFE, 0xFF
SHUNT_OHM, STROM_LSB = 0.002, 0.001            # 1 mA/Bit → bis ±32 A


def lese16(b, reg, signed=False):
    v = b.read_word_data(ADR, reg)
    v = ((v & 0xFF) << 8) | (v >> 8)          # INA226 ist Big-Endian, smbus liefert Little-Endian
    return struct.unpack(">h", struct.pack(">H", v))[0] if signed else v


def main():
    try:
        b = SMBus(BUS)
        man, die = lese16(b, R_MAN), lese16(b, R_DIE)
    except OSError as e:
        sys.exit(f"Kein Gerät auf 0x{ADR:02X}: {e}\n  Prüfen: i2cdetect -y 1 · VCC 3,3 V · QT-Kabel vom BNO055 (zweite Buchse) · A0/A1 auf GND?")
    print(f"Manufacturer 0x{man:04X} (Soll 0x5449 = TI), Die 0x{die:04X} (Soll 0x226x, letzte Stelle = Revision)")
    if man != 0x5449 or die >> 4 != 0x226:
        sys.exit("Das ist kein INA226. Adresse prüfen.")
    cal = int(0.00512 / (STROM_LSB * SHUNT_OHM))
    b.write_word_data(ADR, R_CONFIG, ((0x4527 & 0xFF) << 8) | (0x4527 >> 8))   # 16 Mittelungen, 1,1 ms, kontinuierlich
    b.write_word_data(ADR, R_CAL, ((cal & 0xFF) << 8) | (cal >> 8))
    print(f"Kalibrierung {cal} für Shunt {SHUNT_OHM * 1000:.0f} mΩ, 1 mA/Bit. Strg-C beendet.")
    try:
        while True:
            vbus = lese16(b, R_BUS) * 1.25e-3
            vsh = lese16(b, R_SHUNT, True) * 2.5e-6
            i = lese16(b, R_CURRENT, True) * STROM_LSB
            print(f"  Bus {vbus:6.2f} V   Shunt {vsh * 1000:+7.3f} mV   Strom {i:+7.3f} A   Leistung {vbus * i:6.2f} W", end="\r")
            if vbus < 1.0:
                print("\n  Busspannung ~0: Leistungsklemmen nicht am Akku, oder Hauptsicherung am Akku offen? INA sitzt VOR Werkstatt-XT60 und Not-Aus.")
                break
            time.sleep(0.5)
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
