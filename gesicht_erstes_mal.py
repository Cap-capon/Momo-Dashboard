#!/usr/bin/env python3
"""gesicht_erstes_mal.py – Momos Gesicht zum ersten Mal auf ein fabrikneues Display (CrowPanel Advance 5.0) spielen, vom Jetson aus.

Aufruf auf dem Jetson über  bash ~/inbetriebnahme/gesicht_aufspielen.sh  (holt esptool und startet dieses Programm).
Wozu: Ein fabrikneues Display versteht die Leitung im Kopf (J12) noch nicht. Es muss darum einmal per USB-C am Jetson stecken.
Spätere Fassungen spielt Momo beim Start selbst auf (gesicht_fw.py).

Damit nie ein anderes Gerät beschrieben wird:
  1. Das Display wird erst nach Aufforderung eingesteckt. Nur der Anschluss, der dabei neu erscheint, kommt in Frage. Der CH340-Stick
     im Kopf hat dieselbe USB-Kennung, steckt aber schon vorher.
  2. Der Chip dahinter muss ein ESP32-S3 mit 16 MB Speicher sein. Das wird nur gelesen; stimmt es nicht, wird nichts geschrieben.
  3. Meldet sich dort schon Momos Gesicht, ist nichts zu tun.
Rückgabe: 0 Gesicht ist drauf, 2 übersprungen, 1 Fehler.
"""
import argparse, glob, os, re, subprocess, sys, time

import gesicht_fw

ORDNER = gesicht_fw.ORDNER
CH340 = {(0x1A86, 0x7523), (0x1A86, 0x7522)}      # CH340 und CH340K: USB-C-Buchse des Displays, aber auch der Stick im Kopf
BAUD_USB = 115200                                 # so spricht Momos Firmware an der USB-C-Buchse
FLASH_MB = 16
BAUD_FLASH = (460800, 115200)                     # zweiter Versuch langsamer
STECKEN_S = 120


class Abbruch(Exception): pass


def abbild(ordner=None):
    """Das ganze Abbild (ab Adresse 0) mit der höchsten Version. → (Pfad, „3.6.0“) oder Abbruch."""
    best = None
    for p in glob.glob(os.path.join(ordner or ORDNER, "momo_gesicht_*_ab_0x0.bin")):
        m = re.search(r"momo_gesicht_(\d+\.\d+\.\d+)_ab_0x0\.bin$", p)
        if m and (best is None or gesicht_fw.zahl(m.group(1)) > gesicht_fw.zahl(best[1])): best = (p, m.group(1))
    if not best: raise Abbruch(f"In {ordner or ORDNER} liegt kein momo_gesicht_<Version>_ab_0x0.bin.")
    d = open(best[0], "rb").read()
    if len(d) <= 0x10000 or d[0] != 0xE9 or d[0x10000] != 0xE9 or best[1].encode() not in d:
        raise Abbruch(f"{os.path.basename(best[0])} ist beschädigt oder keine Gesicht-Firmware. Repo neu holen.")
    return best


def anschluesse():
    """Alle CH340 am Jetson. → {(Port, USB-Buchse)}"""
    from serial.tools import list_ports
    return {(p.device, p.location) for p in list_ports.comports() if (p.vid, p.pid) in CH340}


def warte_auf_neu(vorher, sekunden=STECKEN_S, lesen=anschluesse):
    """Wartet, bis genau ein CH340 dazukommt. → Port"""
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if lesen() - vorher:
            time.sleep(1.5)                       # kommt gleichzeitig noch etwas dazu? Und der Port braucht einen Moment
            neu = lesen() - vorher
            if len(neu) > 1: raise Abbruch("Es sind mehrere Anschlüsse gleichzeitig dazugekommen: " + ", ".join(sorted(p for p, _ in neu))
                                           + ". Nur das Display einstecken und neu starten.")
            if neu: return next(iter(neu))[0]
        time.sleep(0.3)
    raise Abbruch("Kein neues Gerät erschienen. Meist ist es ein reines Ladekabel: ein USB-C-Datenkabel nehmen. "
                  "Sonst fehlt der Treiber: sudo bash ~/inbetriebnahme/ch341_bauen.sh")


def version_usb(port, versuche=4):
    """Fragt an der USB-C-Buchse nach Momos Gesicht. → (antwortet, Version oder None)"""
    import serial
    s = serial.Serial(None, BAUD_USB, timeout=0, exclusive=True)
    s.port, s.dtr, s.rts = port, False, False     # sonst kann das Öffnen den ESP32 im Reset halten
    s.open()
    try:
        time.sleep(0.3)
        return gesicht_fw.Leitung(s).version(versuche)
    finally: s.close()


BOOT_HILFE = ("Am Display BOOT gedrückt halten, RESET kurz drücken, BOOT loslassen. Dann das Kabel stecken lassen und "
              "neu starten mit:  bash ~/inbetriebnahme/gesicht_aufspielen.sh --port {port}")


def chip_pruefen(name, groesse, port):
    """Ist es das Display? Alles andere → Abbruch, bevor etwas geschrieben wird."""
    if name != "ESP32-S3":
        raise Abbruch(f"An {port} hängt ein anderer Chip ({name}), nicht das Display. Es wurde nichts geschrieben.")
    if groesse != f"{FLASH_MB}MB":
        raise Abbruch(f"Der ESP32-S3 an {port} hat {groesse or 'unbekannt viel'} Speicher, das Display hat {FLASH_MB}MB. "
                      "Das ist nicht das Display. Es wurde nichts geschrieben.")


def aufspielen(port, datei, einmal=None):
    """Prüfen und Schreiben in einer Verbindung, bei einem Fehler ein zweites Mal langsamer."""
    fehler = None
    for baud in BAUD_FLASH:
        if fehler: print(f"  Hat nicht geklappt ({fehler}), noch einmal langsamer …", flush=True)
        try: return (einmal or einmal_aufspielen)(port, datei, baud)
        except Abbruch: raise
        except Exception as e: fehler = str(e).strip().split("\n")[0][:160] or repr(e)[:160]
    raise Abbruch(f"Das Aufspielen hat nicht geklappt ({fehler}). Das Display ist nicht kaputt, es braucht nur einen neuen Versuch.\n" + BOOT_HILFE.format(port=port))


def einmal_aufspielen(port, datei, baud, modus="default-reset"):
    from esptool import cmds                      # die Prüfsumme vergleicht write_flash selbst und meldet Abweichungen als Fehler
    esp = cmds.detect_chip(port, connect_mode=modus)
    try:
        if esp.CHIP_NAME != "ESP32-S3": chip_pruefen(esp.CHIP_NAME, None, port)
        esp = cmds.run_stub(esp)
        cmds.attach_flash(esp)
        chip_pruefen(esp.CHIP_NAME, cmds.detect_flash_size(esp), port)
        print("Es ist ein ESP32-S3 mit 16 MB, passt. Spiele auf, Kabel nicht abziehen …", flush=True)
        if baud > 115200: esp.change_baud(baud)
        cmds.write_flash(esp, [(0, datei)])
        cmds.reset_chip(esp, "hard-reset")
    finally: esp._port.close()


def momo_laeuft():
    try: return subprocess.run(["systemctl", "is-active", "--quiet", "momo"]).returncode == 0
    except OSError: return False


def ablauf(port=None, frage=input):
    if momo_laeuft(): raise Abbruch("Momo läuft gerade und benutzt die Anschlüsse. Erst anhalten: sudo systemctl stop momo")
    datei, soll = abbild()
    print(f"Gesicht {soll} aufs Display spielen (einmalig, etwa eine Minute).\n"
          "Das Display liegt dabei auf dem Tisch, noch nicht im Kopf: Dort ist die USB-C-Buchse nicht mehr erreichbar.\n"
          "Am Display steckt nur das USB-C-Kabel, sonst nichts.")
    if port is None:
        if frage("\nUSB-C-Kabel jetzt vom Display ABZIEHEN, falls es steckt, dann Enter (s = überspringen): ").strip().lower() == "s": return 2
        vorher = anschluesse()
        print("Jetzt das Display mit einem USB-C-Datenkabel an eine USB-Buchse des Jetson stecken …", flush=True)
        port = warte_auf_neu(vorher)
    print(f"Display gefunden an {port}, prüfe …", flush=True)
    da, ist = version_usb(port)
    if da and gesicht_fw.zahl(ist) and gesicht_fw.zahl(ist) >= gesicht_fw.zahl(soll):
        print(f"Momos Gesicht {ist} ist schon drauf, nichts zu tun."); fertig(); return 0
    aufspielen(port, datei)
    time.sleep(3)
    da, ist = version_usb(port, 12)
    if not da or ist != soll:
        raise Abbruch(f"Aufgespielt und geprüft, aber das Display meldet {ist or 'sich noch nicht'}. RESET am Display drücken. "
                      "Zeigt es Momos Augen, ist alles gut.")
    print(f"\nFertig: Das Display läuft mit Gesicht {ist} und zeigt Momos Augen."); fertig()
    return 0


def fertig():
    print("Jetzt das USB-C-Kabel abziehen und das Display in den Kopf bauen (Aufbauanleitung Schritt 34, Schalter S1 S0 auf 0 1).\n"
          "Neuere Gesichter spielt Momo ab jetzt beim Start selbst auf.")


def main():
    ap = argparse.ArgumentParser(description="Momos Gesicht zum ersten Mal auf das Display spielen")
    ap.add_argument("--port", help="Anschluss des Displays fest angeben, z. B. /dev/ttyUSB0 (Chip wird trotzdem geprüft)")
    a = ap.parse_args()
    try: return ablauf(a.port)
    except Abbruch as e: print(f"\n!! {e}", file=sys.stderr); return 1
    except (KeyboardInterrupt, EOFError): print("\nAbgebrochen.", file=sys.stderr); return 1
    except OSError as e: print(f"\n!! Anschluss nicht zu öffnen: {e}", file=sys.stderr); return 1      # auch serial.SerialException


if __name__ == "__main__":
    sys.exit(main())
