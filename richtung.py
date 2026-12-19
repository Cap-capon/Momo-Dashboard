#!/usr/bin/env python3
"""richtung.py – woher ein Satz kam (aus dem Zeitversatz der zwei Mikrofone) und ob das zum Gesicht im Bild passt.

Soll O-16: „Richtung, aus der gesprochen wird: Blick und Antennen zum Sprecher drehen; als weiterer
Beleg, wer spricht.“ Das Programm misst den Versatz zwischen den beiden Mikrofonen je Satz schon (gespraech.kanal_werte). Welche
Seite ein positiver Versatz bedeutet und wie stark er mit dem Ort zusammenhängt, ist am Gerät nicht gemessen. Darum eicht Momo
sich selbst: Immer wenn die Stimmerkennung einen Satz dem Menschen zuordnet, der allein im Bild ist, merkt er sich das Paar
(Versatz, Ort des Gesichts im Bild). Hängen beide nach PAARE_MIN Paaren deutlich zusammen (|r| ≥ R_MIN), gilt die Richtung als
geeicht und wird genutzt. Hängen sie nicht zusammen (die Mikrofone liefern z. B. zweimal dasselbe Signal), bleibt sie ungenutzt,
und im Protokoll steht warum.

Gespeichert wird nur die Eichung (zwei Zahlen, Zusammenhang, Zahl der Paare) in richtung.json auf dem Roboter.
"""
import json
import os
import threading
import time

PAARE_MIN = 15                     # so viele Paare braucht die erste Eichung
PAARE_MAX = 80                     # die neuesten bleiben
R_MIN = 0.6                        # ab diesem Zusammenhang gilt die Richtung als brauchbar. MESSEN
PASSUNG_MIN = 0.5                  # Übereinstimmung der Kanäle, ab der ein Versatz zählt
TOLERANZ = 0.35                    # Bildbreiten: so weit darf die geschätzte Stelle vom Gesicht abweichen. MESSEN
DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "richtung.json")


class Richtung:
    def __init__(self, pfad=None):
        self.pfad, self.l, self.paare, self.eich = pfad or DATEI, threading.Lock(), [], None
        try:
            d = json.load(open(self.pfad, encoding="utf-8"))
            if isinstance(d, dict) and all(k in d for k in ("a", "b", "r", "n")) and abs(d["r"]) >= R_MIN: self.eich = d
        except Exception:
            pass

    def geeicht(self):
        return self.eich is not None

    def paar(self, versatz_ms, gesicht_x, passung=1.0):
        """Ein Beleg: Versatz des Satzes und Ort (0 = links im Bild, 1 = rechts) des Menschen, dem die Stimme gehört.
        → "geeicht" (eben zum ersten Mal brauchbar), "verworfen" (Zusammenhang zu schwach, nach PAARE_MIN Paaren), sonst None."""
        if versatz_ms is None or gesicht_x is None or passung < PASSUNG_MIN: return None
        with self.l:
            self.paare = (self.paare + [(float(versatz_ms), float(gesicht_x))])[-PAARE_MAX:]
            n = len(self.paare)
            if n < PAARE_MIN or n % 5: return None
            xs, ys = [p[0] for p in self.paare], [p[1] for p in self.paare]
            mx, my = sum(xs) / n, sum(ys) / n
            sxx = sum((x - mx) ** 2 for x in xs); syy = sum((y - my) ** 2 for y in ys); sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
            if sxx < 1e-9 or syy < 1e-9:
                self.letzter = {"r": 0.0, "n": n}; return "verworfen" if n == PAARE_MIN else None
            r = sxy / (sxx * syy) ** 0.5
            self.letzter = {"r": round(r, 2), "n": n}
            if abs(r) < R_MIN: return "verworfen" if n == PAARE_MIN else None
            war = self.eich is not None
            self.eich = {"a": round(sxy / sxx, 4), "b": round(my - sxy / sxx * mx, 4), "r": round(r, 3), "n": n, "zeit": time.strftime("%d.%m.%Y %H:%M")}
            try:
                os.makedirs(os.path.dirname(self.pfad) or ".", exist_ok=True)
                json.dump(self.eich, open(self.pfad, "w", encoding="utf-8"))
            except OSError:
                pass
            return None if war else "geeicht"

    def ort(self, versatz_ms, passung=1.0):
        """Geschätzte Stelle im Bild (0 = links, 1 = rechts; kann außerhalb liegen), None ohne Eichung oder bei schwacher Übereinstimmung."""
        if self.eich is None or versatz_ms is None or passung < PASSUNG_MIN: return None
        return max(-1.0, min(2.0, self.eich["a"] * float(versatz_ms) + self.eich["b"]))

    def seite(self, versatz_ms, passung=1.0):
        """„links“, „mitte“ oder „rechts“ (aus Momos Kamera gesehen), None ohne Eichung."""
        o = self.ort(versatz_ms, passung)
        return None if o is None else "links" if o < 0.35 else "rechts" if o > 0.65 else "mitte"

    def passt(self, versatz_ms, gesicht_x, passung=1.0):
        """Kam der Satz von dort, wo das Gesicht ist? True, False oder None (keine Aussage)."""
        o = self.ort(versatz_ms, passung)
        if o is None or gesicht_x is None: return None
        return abs(o - float(gesicht_x)) <= TOLERANZ
