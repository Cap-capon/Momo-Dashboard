"""Lenk-Ausgleich beim Geradeauslaufen: fester wz-Wert je Tempo, auf den Fahrbefehl addiert, bevor er zum Rückenmark geht.

(Stelllatenz), darum gibt es keine Vorgabe ungleich 0: eingemessen wird auf der Seite „Bewegung“, Anleitung in
, Abschnitt 4.

Nur im Modus walk und nur vorwärts: rückwärts ist die Drift nicht gemessen, im Stand und beim Drehen auf der Stelle gibt es
keine. Unter dem kleinsten Tempo läuft der Wert linear auf 0, damit er beim Anfahren nicht springt; über dem größten bleibt er.
"""
import json
import math
import os
import threading

ORDNER = os.environ.get("MOMO_GELENKE_ORDNER", "/opt/momo")
DATEI = "momo_lenk_trimm.json"
TEMPI = (0.05, 0.10, 0.15)            # m/s
START = (0.04, 0.05, 0.06)            # rad/s, + = nach links; Zwilling, knie31d 7,2M, nur Ausgangspunkt zum Einmessen
GRENZE = 0.10                         # rad/s; mehr nötig = etwas anderes stimmt nicht, dann abbrechen


def _zahl(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def pruefen(werte):
    """→ (Tupel, None) oder (None, Fehlertext)."""
    if not isinstance(werte, (list, tuple)) or len(werte) != len(TEMPI) or not all(_zahl(v) for v in werte):
        return None, f"{len(TEMPI)} Zahlen erwartet"
    if any(abs(v) > GRENZE for v in werte): return None, f"höchstens ±{GRENZE:.2f} rad/s".replace(".", ",")
    return tuple(float(v) for v in werte), None


def ausgleich(werte, vx):
    """wz-Zuschlag für das Vorwärtstempo vx."""
    if vx <= 0: return 0.0
    x0, y0 = 0.0, 0.0
    for x, y in zip(TEMPI, werte):
        if vx <= x: return y0 + (y - y0) * (vx - x0) / (x - x0)
        x0, y0 = x, y
    return y0


class LenkTrimm:
    def __init__(self, ordner=None):
        self.pfad = os.path.join(ordner or ORDNER, DATEI)
        self.sperre = threading.Lock()
        self.werte, self.fehler = (0.0,) * len(TEMPI), None
        try:
            with open(self.pfad, encoding="utf-8") as f: w, fehler = pruefen(json.load(f).get("wz"))
            if w: self.werte = w
            else: self.fehler = f"{DATEI}: {fehler}, Ausgleich ist aus"
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as e:
            self.fehler = f"{DATEI} nicht lesbar ({type(e).__name__}), Ausgleich ist aus"

    def setzen(self, werte):
        """Gilt ab dem nächsten Fahrbefehl. → Fehlertext oder None."""
        w, f = pruefen(werte)
        if f: return f
        with self.sperre:
            tmp = self.pfad + ".tmp"
            with open(tmp, "w", encoding="utf-8") as d: json.dump({"vx": TEMPI, "wz": w}, d)
            os.replace(tmp, self.pfad)
            self.werte, self.fehler = w, None
        return None

    def anwenden(self, m):
        """Fahrbefehl mit Ausgleich (Kopie) oder unverändert m. Ungültige Zahlen bleiben stehen, das Rückenmark verwirft sie."""
        if m.get("t") != "cmd" or m.get("mode") != "walk": return m
        vx, wz = m.get("vx", 0.0), m.get("wz", 0.0)
        if not _zahl(vx) or not _zahl(wz): return m
        a = ausgleich(self.werte, vx)
        return dict(m, wz=round(wz + a, 4)) if a else m

    def zustand(self):
        return {"vx": TEMPI, "wz": self.werte, "start": START, "grenze": GRENZE, "an": any(self.werte), "fehler": self.fehler}
