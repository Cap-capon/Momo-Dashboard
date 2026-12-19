"""Ist der „Bildschirm“ der Gegenstands-Suche wirklich einer? Die Suche (YOLOX) kennt keine Fenster und meldet sie als Bildschirm
. Bewegt sich darin etwas, hält Momo das Gesicht davor
für einen Film und hört nur noch mit. Darum sieht sich das Seh-Modell auf dem Jetson den Ausschnitt einmal an. Das Bild verlässt Momo nicht.
Hier nur Merken und Entscheiden, ohne Kamera und Modell (tests/test_schirm.py)."""
import threading, time

GILT_S = 1800.0                    # so lange gilt ein Urteil, wenn der Ausschnitt noch so aussieht
PLATZ_S = 120.0                    # so lange gilt es am selben Platz im Bild, auch wenn der Ausschnitt anders aussieht (Film läuft)
PAUSE_S = 45.0                     # Abstand zweier Fragen: eine belegt das Seh-Modell einige Sekunden
GLEICH = 0.85                      # Ähnlichkeit zweier Ausschnitte, ab der es derselbe Gegenstand ist (MESSEN)
KEIN_SCHIRM = ("fenster", "tuer", "spiegel", "wandbild")
SCHEMA = {"type": "object", "required": ["ist"], "properties": {"ist": {"type": "string", "enum": ["bildschirm", *KEIN_SCHIRM, "unklar"]}}}
FRAGE = ("Was ist die große Fläche in der Mitte dieses Bildausschnitts aus einem Zimmer? bildschirm = Fernseher, Monitor, Laptop, Tablet oder "
         "Projektion. fenster = Fensterscheibe, auch mit Vorhang, Jalousie oder Spiegelung, dahinter ist draußen oder Dunkelheit. tuer = Tür oder "
         "Balkontür. spiegel, wandbild = gerahmtes Bild. Bist du nicht sicher, antworte unklar.")


def ueberlappung(a, b):
    """Gemeinsame Fläche durch Gesamtfläche zweier Rahmen (Mitte x/y, Breite b, Höhe h)."""
    dx = min(a["x"] + a["b"] / 2, b["x"] + b["b"] / 2) - max(a["x"] - a["b"] / 2, b["x"] - b["b"] / 2)
    dy = min(a["y"] + a["h"] / 2, b["y"] + b["h"] / 2) - max(a["y"] - a["h"] / 2, b["y"] - b["h"] / 2)
    if dx <= 0 or dy <= 0: return 0.0
    return dx * dy / (a["b"] * a["h"] + b["b"] * b["h"] - dx * dy)


def aehnlich(a, b):
    """Korrelation zweier kleiner Graubilder (−1…1). Gleichmäßige Flächen haben keine, dann 0."""
    if a is None or b is None: return 0.0
    a, b = a.astype("float32").ravel(), b.astype("float32").ravel()
    a, b = a - a.mean(), b - b.mean()
    n = float((a @ a) * (b @ b)) ** 0.5
    return float(a @ b) / n if n > 1e-6 else 0.0


class Pruefer:
    def __init__(self, uhr=time.time): self.uhr, self.liste, self.gefragt_t, self.laeuft, self.neu = uhr, [], -1e9, False, False

    def urteil(self, rahmen, klein):
        """→ "bildschirm", "fenster" … oder None (noch nicht angesehen)."""
        t = self.uhr()
        self.liste = [u for u in self.liste if t - u["t"] < GILT_S]
        passt = [(aehnlich(klein, u["klein"]), u) for u in self.liste]
        s, u = max(passt, key=lambda p: p[0], default=(0.0, None))
        if s >= GLEICH: u["rahmen"] = dict(rahmen); return u["ist"]
        for _, u in reversed(passt):
            if t - u["t"] < PLATZ_S and ueberlappung(rahmen, u["rahmen"]) >= 0.6: return u["ist"]
        return None

    def merken(self, rahmen, klein, ist):
        if ist in SCHEMA["properties"]["ist"]["enum"]:
            self.liste = self.liste[-7:] + [{"rahmen": dict(rahmen), "klein": klein, "ist": ist, "t": self.uhr()}]

    def echte(self, rahmen, ausschnitt, fragen):
        """Die Rahmen, die als Bildschirm gelten: alle außer denen, die das Seh-Modell als etwas anderes erkannt hat. Ist einer noch
        nicht angesehen, wird im Hintergrund gefragt. ausschnitt(r) → (kleines Graubild, Bild für das Modell); fragen(bild) → Wort oder None."""
        aus = []
        for r in rahmen:
            klein, bild = ausschnitt(r)
            ist = self.urteil(r, klein)
            if ist is None and fragen and not self.laeuft and self.uhr() - self.gefragt_t >= PAUSE_S:
                self.gefragt_t, self.laeuft = self.uhr(), True
                threading.Thread(target=self._fragen, args=(dict(r), klein, bild, fragen), daemon=True).start()
            if ist not in KEIN_SCHIRM: aus.append(r)
        return aus

    def _fragen(self, rahmen, klein, bild, fragen):
        try:
            ist = fragen(bild)
            if ist: self.merken(rahmen, klein, ist); self.neu = True; print(f"  Sehen: „{rahmen.get('name', 'Bildschirm')}“ nachgesehen: {ist}", flush=True)
        except Exception as e: print("  Sehen: Bildschirm nachsehen ging nicht:", repr(e)[:120], flush=True)
        finally: self.laeuft = False
