#!/usr/bin/env python3
"""Prüft:      Welche Servos hängen am Bus, mit welcher ID, Spannung, Temperatur, Position.
             Arme 50–64, Antennen 40/41, je ein eigener Adapter. Jumper H4 auf B.
Erwartet:    Jede ID genau einmal. Spannung je Modell: STS3215 9,0–12,8 V (Akku 3S, voll 12,6 V, leer 9,0 V),
             STS3032 4,6–6,0 V (Mini560 5 V). Auf einem Bus dürfen beide Modelle hängen (Arme), jedes mit eigener
             Versorgung. Temperatur < 50 °C.

Aufruf:
  python3 servo_ping.py /dev/ttyACM0                 alle IDs 1–253 suchen
  python3 servo_ping.py /dev/ttyACM0 --set-id 1 12   EINEN Servo (ab Werk ID 1) auf ID 12 setzen
  python3 servo_ping.py /dev/ttyACM0 --mitte 12      Servo 12 auf Mitte (2048) fahren, Horn danach aufsetzen
IDs laut Kabelplan: Bein rechts 10 Hüfte drehen, 11 Hüfte rollen, 12 Hüfte nicken, 13 Knie, 14 Knöchel;
Bein links 20–24 gleiche Reihenfolge; Hals 30–33; Antennen 40 links, 41 rechts;
Arm links A 50, B 51, C 52, D 53, E 54; Arm rechts 60–64.
"""
import argparse
from feetech import Bus

# Spannungsfenster je Modell in Volt (Register 0x3E). Unbekanntes Modell: weites Fenster, damit nichts falsch warnt.
SPANNUNG = {"STS3215": (9.0, 12.8), "STS3032": (4.6, 6.0)}
SPANNUNG_SONST = (4.6, 12.8)

SOLL = {"Bein rechts": range(10, 15), "Bein links": range(20, 25), "Hals/Kopf": range(30, 34),
        "Antennen": (40, 41), "Arm links": range(50, 55), "Arm rechts": range(60, 65)}


def spannung_falsch(status):
    """Liste (ID, Modell, Volt, Fenster) für Servos, deren Spannung außerhalb des Fensters ihres Modells liegt."""
    raus = []
    for s in status:
        lo, hi = SPANNUNG.get(s["modell"], SPANNUNG_SONST)
        if not lo <= s["spannung"] <= hi:
            raus.append((s["id"], s["modell"], s["spannung"], (lo, hi)))
    return raus


def gruppe(sid):
    for name, ids in SOLL.items():
        if sid in ids:
            return name
    return "keine Gruppe (ID nicht im Plan)"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("port")
    ap.add_argument("--set-id", nargs=2, type=int, metavar=("ALT", "NEU"))
    ap.add_argument("--mitte", type=int, metavar="ID")
    ap.add_argument("--bis", type=int, default=253, help="höchste ID beim Suchen (Standard 253)")
    a = ap.parse_args()
    bus = Bus(a.port)

    if a.set_id:
        alt, neu = a.set_id
        if not 1 <= neu <= 253:
            raise SystemExit("ID muss 1…253 sein")
        ok, text = bus.id_setzen(alt, neu)
        print(("OK: " if ok else "FEHLER: ") + text)
        if ok:
            print(f"  → Servo mit Etikett '{neu}' beschriften. Gruppe: {gruppe(neu)}")
        return

    if a.mitte:
        if not bus.ping(a.mitte):
            raise SystemExit(f"ID {a.mitte} antwortet nicht. Erst ohne Optionen suchen.")
        pos = bus.mitte(a.mitte)
        print(f"ID {a.mitte}: Position jetzt {pos} ({bus.grad(pos):+.1f}°). Soll 2048 ±10.")
        print("  Horn jetzt so aufsetzen, dass das Teil in Nullstellung steht. Servo nicht mehr von Hand drehen.")
        return

    print(f"Suche IDs 1…{a.bis} auf {a.port} …")
    gefunden = []
    for sid in range(1, a.bis + 1):
        if bus.ping(sid):
            gefunden.append(sid)
    if not gefunden:
        print("Kein Servo antwortet. Prüfen: Versorgung an der Schraubklemme des Adapters (LED an?),"
              " Servostecker richtig herum (Nase), Jumper H4 auf B, richtiger Port.")
        return
    print(f"{'ID':>4} {'Modell':10} {'Pos':>5} {'Grad':>7} {'Volt':>5} {'°C':>3}  Gruppe")
    status = [bus.status(sid) for sid in gefunden]
    for s in status:
        sid = s["id"]
        g = bus.grad(s["position"])
        print(f"{sid:>4} {s['modell']:10} {s['position'] if s['position'] is not None else '-':>5} "
              f"{(f'{g:+.1f}' if g is not None else '-'):>7} {s['spannung']:>5.1f} {s['temperatur'] or '-':>3}  {gruppe(sid)}")
    if len(gefunden) == 1 and gefunden[0] == 1:
        print("\nEin Servo mit Werks-ID 1: jetzt  --set-id 1 <neue ID>  (siehe Tabelle im Kopf des Skripts).")
    if 1 in gefunden and len(gefunden) > 1:
        print("\nACHTUNG: ID 1 neben anderen IDs = ein Servo wurde noch nicht umbenannt.")
    falsch = spannung_falsch(status)
    for sid, modell, volt, (lo, hi) in falsch:
        print(f"\nACHTUNG: ID {sid} ({modell}) hat {volt:.1f} V, Soll {lo:.1f}…{hi:.1f} V. Versorgung dieses Servos prüfen.")
    if falsch and any(m == "STS3032" and v > 6.0 for _, m, v, _ in falsch):
        print("  STS3032 über 6 V: hängt an 12 V statt am 5-V-Wandler. Sofort Strom aus, sonst geht der Servo kaputt.")


if __name__ == "__main__":
    main()
