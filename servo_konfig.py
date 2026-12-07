#!/usr/bin/env python3
"""Prüft und schreibt: die dauerhaften Einstellungen (EEPROM) EINES Servos nach servos_momo.json.
Verkabelung: genau EIN Servo am Bus-Adapter (A), Adapter per USB am Rechner, Jumper H4 auf B,
             Versorgung an der Schraubklemme: 12 V für STS3215, 5 V für STS3032 (Arme und Antennen).
Erwartet:    „alle Werte zurückgelesen = Soll“ und am Ende der Servo auf Mitte 2048.

Ablauf je Servo (neu aus der Packung, ab Werk ID 1):
  1. python3 servo_konfig.py PORT --id 12            ID setzen (1 → 12), Einstellungen schreiben, prüfen, auf Mitte fahren
  2. Horn in Mittelstellung aufsetzen, Servo mit „12“ beschriften.
Nach dem Einbau, wenn die Drehrichtung bekannt ist („richtung“ in servos_momo.json eingetragen):
  3. python3 servo_konfig.py PORT --id 52 --nur-grenzen   schreibt nur die Winkelgrenzen in den schon eingebauten Servo
Weitere Aufrufe:
  python3 servo_konfig.py PORT --id 12 --zeigen       nur lesen und Soll/Ist vergleichen, nichts schreiben

PORT: Mac /dev/cu.usbmodem… oder /dev/cu.wchusbserial…, Windows COM5 (Geräte-Manager), Pi/Jetson /dev/ttyACM0.

Register (Feetech SMS/STS-Speichertabelle; Adresse dezimal, Bytes, Werkswert):
   5 ID (1, Werk 1)            9 Min-Winkel (2, 0)          11 Max-Winkel (2, 4095)     13 Max-Temperatur °C (1, 70)
  16 Max-Drehmoment 0,1 % (2, 1000)   21 P (1)   22 D (1)   23 I (1, 0)   31 Offset (2, 0)   33 Betriebsart (1, 0 = Position)
  55 Sperre (1, Werk 1): vor dem Schreiben 0 (sonst werden die Werte nicht dauerhaft gespeichert), danach wieder 1 = gesperrt.
Quelle Adressen: Feetech STS-Speichertabelle (aifitlab-Wiki, feetech-sts-servo-memory-table-analysis),
Werte P/I/D: Open_Duck_Mini_Runtime scripts/configure_motor.py.
Nur pyserial nötig; benutzt feetech.py aus diesem Ordner.
"""
import argparse
import json
import os
import sys
import time

from feetech import Bus, R_EPROM, R_ID

R_MIN, R_MAX, R_TEMP_MAX, R_DREH_MAX, R_P, R_D, R_I, R_OFFSET, R_MODUS = 9, 11, 13, 16, 21, 22, 23, 31, 33
SCHRITTE_JE_GRAD = 4096 / 360.0
WERK_ID = 1


def lade(pfad):
    with open(pfad, encoding="utf-8") as f:
        return {s["id"]: s for s in json.load(f)["servos"]}


def grenzen_schritte(s):
    """Hardware-Grenzen in Schritten. (0, 4095) wenn keine Grenze oder Richtung noch unbekannt."""
    hw, r = s.get("grenzen_hardware_grad"), s.get("richtung")
    if not hw or r not in (1, -1):
        return 0, 4095, ("keine Hardware-Grenze vorgesehen" if not hw else "Richtung noch nicht eingetragen → keine Grenze geschrieben")
    def pos(grad, offen):                            # offen = Wert, wenn diese Seite keine Grenze hat
        return offen if grad is None else round(2048 + r * grad * SCHRITTE_JE_GRAD)
    # Richtung +1: untere Gradgrenze = kleine Position. Richtung −1: untere Gradgrenze = große Position.
    a = pos(hw[0], 0 if r == 1 else 4095)
    b = pos(hw[1], 4095 if r == 1 else 0)
    lo, hi = min(a, b), max(a, b)
    return max(0, min(lo, 4094)), max(1, min(hi, 4095)), f"{hw[0]} … {hw[1]} Grad, Richtung {r:+d}"


def soll(s, nur_grenzen):
    lo, hi, text = grenzen_schritte(s)
    w = {"Min-Winkel": (R_MIN, 2, lo), "Max-Winkel": (R_MAX, 2, hi)}
    if not nur_grenzen:
        w.update({"Max-Temperatur": (R_TEMP_MAX, 1, s["max_temperatur_c"]),
                  "Max-Drehmoment": (R_DREH_MAX, 2, s["max_drehmoment_promille"]),
                  "P": (R_P, 1, s["kp"]), "D": (R_D, 1, s["kd"]), "I": (R_I, 1, s["ki"]),
                  "Offset": (R_OFFSET, 2, 0), "Betriebsart": (R_MODUS, 1, 0)})
    return w, text


def lesen(bus, sid, reg, n):
    return bus.lesen_u8(sid, reg) if n == 1 else bus.lesen_u16(sid, reg)


def vergleichen(bus, sid, werte):
    ok = True
    print(f"  {'Einstellung':16} {'Soll':>6} {'Ist':>6}")
    for name, (reg, n, wert) in werte.items():
        ist = lesen(bus, sid, reg, n)
        gleich = ist == wert
        ok &= gleich
        print(f"  {name:16} {wert:>6} {str(ist):>6}  {'ok' if gleich else 'ABWEICHUNG'}")
    return ok


def einzeln_pruefen(bus):
    """Sicherheitsprüfung: es darf nur EIN Servo am Bus hängen, sonst bekommen alle dieselbe ID."""
    gefunden = [i for i in range(0, 254) if bus.ping(i)]
    if len(gefunden) != 1:
        sys.exit(f"Am Bus antworten {len(gefunden)} Servos ({gefunden}). Genau EINEN anschließen, dann neu starten.")
    return gefunden[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("port")
    ap.add_argument("--id", type=int, required=True, help="Ziel-ID laut servos_momo.json")
    ap.add_argument("--nur-grenzen", action="store_true", help="nur Min/Max-Winkel schreiben (eingebauter Servo)")
    ap.add_argument("--zeigen", action="store_true", help="nur lesen, nichts schreiben")
    ap.add_argument("--json", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "servos_momo.json"))
    a = ap.parse_args()

    servos = lade(a.json)
    if a.id not in servos:
        sys.exit(f"ID {a.id} steht nicht in {a.json}. Gültig: {sorted(servos)}")
    s = servos[a.id]
    print(f"Servo {a.id}: {s['gelenk']} ({s['seite']}), {s['typ']}, {s['spannung_v']} V, {s['bus']}")
    bus = Bus(a.port)

    if a.nur_grenzen or a.zeigen:
        if not bus.ping(a.id):
            sys.exit(f"ID {a.id} antwortet nicht. Port, Versorgung, Stecker prüfen.")
        sid = a.id
    else:
        sid = einzeln_pruefen(bus)
        st = bus.status(sid)
        print(f"Gefunden: ID {sid}, Modell {st['modell']}, {st['spannung']:.1f} V, {st['temperatur']} °C")
        if abs(st["spannung"] - s["spannung_v"]) > 1.0:
            sys.exit(f"Spannung {st['spannung']:.1f} V passt nicht zu {s['spannung_v']} V laut Plan. Netzteil prüfen, dann neu.")
        if sid != a.id:
            ok, text = bus.id_setzen(sid, a.id)
            print(text)
            if not ok:
                sys.exit("ID setzen fehlgeschlagen.")
            sid = a.id

    werte, text = soll(s, a.nur_grenzen)
    print(f"Winkelgrenzen: {text}")
    if a.zeigen:
        sys.exit(0 if vergleichen(bus, sid, werte) else 1)

    bus.schreiben(sid, R_EPROM, [0])                      # Sperre auf
    time.sleep(0.02)
    fehler = []
    for name, (reg, n, wert) in werte.items():
        ok = bus.schreiben(sid, reg, [wert]) if n == 1 else bus.schreiben_u16(sid, reg, wert)
        if not ok:
            fehler.append(name)
        time.sleep(0.01)
    bus.schreiben(sid, R_EPROM, [1])                      # Sperre zu: Werte bleiben nach dem Ausschalten
    time.sleep(0.05)
    if fehler:
        print("Schreiben ohne Bestätigung:", ", ".join(fehler))

    print("Zurückgelesen:")
    alles_ok = vergleichen(bus, sid, werte)
    if not a.nur_grenzen:
        pos = bus.mitte(sid)
        print(f"Auf Mitte gefahren: Position {pos} (Soll 2048 ± 2). Jetzt Horn aufsetzen und Servo mit „{sid}“ beschriften.")
    print("FERTIG, alle Werte stimmen." if alles_ok else "ACHTUNG: Abweichungen, Servo nicht einbauen. Einmal neu starten, Versorgung prüfen.")
    sys.exit(0 if alles_ok else 1)


if __name__ == "__main__":
    main()
