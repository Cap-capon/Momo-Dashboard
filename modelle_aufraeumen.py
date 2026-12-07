#!/usr/bin/env python3
"""modelle_aufraeumen.py – am Jetson ausführen: zeigt, welche Modell-Dateien in /opt/momo/modelle das Programm nicht mehr braucht.


    python3 /opt/momo/app/modelle_aufraeumen.py              # nur zeigen, nichts löschen
    python3 /opt/momo/app/modelle_aufraeumen.py --loeschen   # zeigen, nachfragen, dann löschen

„Gebraucht“ ist jede Datei, deren Name in einem Programmteil (*.py, *.sh im Programmordner) steht – auch die Ersatz-Modelle, die
Momo nur nimmt, wenn das eigentliche fehlt. Alles andere im Modell-Ordner gilt als nicht mehr gebraucht. Gelöscht wird nur mit
--loeschen und erst nach einem getippten „ja“; Löschen lässt sich nicht rückgängig machen.
"""
import os
import re
import sys

ORDNER = os.environ.get("MOMO_MODELLE", "/opt/momo/modelle")
HIER = os.path.dirname(os.path.abspath(__file__))


def genannte(programm=HIER):
    """Alle Dateinamen mit Modell-Endung, die im Programm vorkommen."""
    namen = set()
    for datei in sorted(os.listdir(programm)):
        if not datei.endswith((".py", ".sh")) or datei == os.path.basename(__file__): continue
        try: text = open(os.path.join(programm, datei), encoding="utf-8", errors="ignore").read()
        except OSError: continue
        namen |= set(re.findall(r"[\w.\-]+\.(?:gguf|onnx|bin|pt|pth|safetensors|tflite)", text))
    return namen


def uebersicht(ordner=ORDNER, programm=HIER):
    """→ (gebraucht, uebrig): Listen von (Name, Bytes), größte zuerst. Unterordner bleiben unberührt."""
    gen = genannte(programm)
    gebraucht, uebrig = [], []
    for n in sorted(os.listdir(ordner)) if os.path.isdir(ordner) else []:
        p = os.path.join(ordner, n)
        if not os.path.isfile(p): continue
        (gebraucht if n in gen else uebrig).append((n, os.path.getsize(p)))
    return sorted(gebraucht, key=lambda x: -x[1]), sorted(uebrig, key=lambda x: -x[1])


def gb(b): return f"{b / 1e9:.2f} GB"


def main():
    gebraucht, uebrig = uebersicht()
    print(f"Modell-Ordner {ORDNER}: {len(gebraucht)} Dateien braucht das Programm ({gb(sum(b for _, b in gebraucht))}), "
          f"{len(uebrig)} nicht ({gb(sum(b for _, b in uebrig))}).")
    for n, b in uebrig: print(f"  nicht gebraucht: {n}  ({gb(b)})")
    if not uebrig or "--loeschen" not in sys.argv:
        if uebrig: print("Nichts gelöscht. Zum Löschen: python3 " + os.path.abspath(__file__) + " --loeschen")
        return
    if input(f"{len(uebrig)} Dateien endgültig löschen? Tippe ja: ").strip().lower() != "ja":
        print("Abgebrochen, nichts gelöscht."); return
    for n, b in uebrig:
        try: os.remove(os.path.join(ORDNER, n)); print(f"  gelöscht: {n}")
        except OSError as e: print(f"  nicht gelöscht: {n} ({e})")


if __name__ == "__main__":
    main()
