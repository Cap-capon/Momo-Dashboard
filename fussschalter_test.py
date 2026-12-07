#!/usr/bin/env python3
"""Prüft:      Beide Fußschalter-Leitungen am Pi.
Verkabelung: Fuß links: gemeinsamer Kontakt (C) beider Schalter → Pi Pin 15 (GPIO 22); Fuß rechts: C → Pin 13 (GPIO 27);
             Schließer (NO) beider Füße → Pin 14 (GND, Lötstelle Z3, Doc 6.19). Karten D7/D8. Interner Pull-up, gedrückt = low.
Erwartet:    Fuß in der Luft: 1 (offen). Fuß auf dem Boden oder Schalter mit dem Finger gedrückt: 0.
             Zeigt ein Fuß dauernd 0, ist am Schalter NC statt NO angeschlossen (C/NO/NC vorher durchmessen).

Aufruf auf dem Pi: python3 fussschalter_test.py     (pip3 install gpiozero, oder RPi.GPIO ist schon da)
"""
import sys
import time

try:
    from gpiozero import Button
except ImportError:
    sys.exit("gpiozero fehlt:  sudo apt install python3-gpiozero")

PINS = {"links (GPIO 22, Pin 15)": 22, "rechts (GPIO 27, Pin 13)": 27}


def main():
    taster = {n: Button(p, pull_up=True, bounce_time=0.02) for n, p in PINS.items()}
    print("Fußschalter live, Strg-C beendet. 0 = gedrückt (Boden), 1 = frei.")
    try:
        while True:
            print("   ".join(f"{n}: {0 if t.is_pressed else 1}" for n, t in taster.items()), end="\r")
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
