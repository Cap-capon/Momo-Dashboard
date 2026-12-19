#!/usr/bin/env python3
"""boden.py – Momo sieht, wo vor ihm Boden frei ist, wo ein Hindernis steht und wie weit Ziele weg sind (nur Kamera).

Auftrag
„er soll sich frei im Raum bewegen können“. Plan: , Schritt 1. Nur sehen: dieses Modul
bewegt nichts und schickt nichts an Servos oder Rückenmark.

Verfahren (Boden nach Aussehen, Ulrich & Nourbakhsh 2000): Momo hat nur eine Kamera, keine Tiefe. Das Stück Boden direkt vor ihm
(unten in der Bildmitte) gilt als Bodenmuster. Von unten nach oben wird je Bildspalte gesucht, wo der Boden aufhört; die Bildzeile
dort ergibt über Kamerahöhe und Neigung den Abstand. Ziele (Gegenstände, Menschen, Tiere aus dinge.py): Abstand aus der Unterkante
ihres Rahmens (dort stehen sie auf dem Boden), Richtung aus der Bildmitte.
Grenzen: Teppich mit Muster, Schatten und Bodenwechsel sehen wie Hindernisse aus; flache Kanten (Treppe runter) sieht er so nicht.
"""
import math

import numpy as np

KAMERA_HOEHE_M = 0.40      # MESSEN: Linse über dem Boden im Stand (Momo 49 cm hoch)
SICHT_H_GRAD = 97.0        # Svpro IMX179, 105° diagonal, 16:9 → etwa 97° waagrecht, 65° senkrecht (MESSEN, Weitwinkel verzerrt)
SICHT_V_GRAD = 65.0
BREITE, HOEHE = 160, 90    # Auswertung auf kleinem Bild (schnell auf dem Jetson)
MUSTER_ZEILEN = 0.12       # unterster Bildanteil als Bodenmuster …
MUSTER_BREITE = 0.40       # … in der Mitte
SCHWELLE = 0.002           # Anteil im Bodenmuster, unter dem eine Farbe „nicht Boden“ ist (MESSEN)
LAUF = 3                   # so viele Nicht-Boden-Punkte übereinander = Hindernis (gegen Rauschen)
WEIT_M = 4.0               # weiter weg zählt als „frei“
SEKTOREN = (("links", -40), ("halblinks", -20), ("vorn", 0), ("halbrechts", 20), ("rechts", 40))
SEKTOR_BREITE = 20.0


def abstand(zeile, hoehe=HOEHE, neigung_grad=0.0, kam_hoehe=KAMERA_HOEHE_M):
    """Bodenabstand (m) zur Bildzeile (0 = oben). neigung_grad: Kamera nach unten geneigt = positiv. None, wenn über dem Horizont."""
    winkel = neigung_grad + (zeile + 0.5 - hoehe / 2) / hoehe * SICHT_V_GRAD     # Grad unter der Waagrechten
    if winkel <= 0.5: return None
    return kam_hoehe / math.tan(math.radians(winkel))


def richtung(x01):
    """Bildposition 0…1 (links … rechts) → Grad (links negativ)."""
    return (x01 - 0.5) * SICHT_H_GRAD


def _hist(hsv):
    h, _ = np.histogramdd(hsv.reshape(-1, 3)[:, :2].astype(np.float32), bins=(18, 16), range=((0, 180), (0, 256)))
    return h / max(1.0, h.sum())


def boden_maske(bgr):
    """→ bool-Feld HOEHE × BREITE: True = sieht aus wie der Boden direkt vor Momo."""
    import cv2
    klein = cv2.resize(bgr, (BREITE, HOEHE), interpolation=cv2.INTER_AREA)
    klein = cv2.GaussianBlur(klein, (3, 3), 0)
    hsv = cv2.cvtColor(klein, cv2.COLOR_BGR2HSV)
    y0 = int(HOEHE * (1 - MUSTER_ZEILEN)); x0 = int(BREITE * (0.5 - MUSTER_BREITE / 2)); x1 = int(BREITE * (0.5 + MUSTER_BREITE / 2))
    ref = _hist(hsv[y0:, x0:x1])
    hi = np.clip((hsv[..., 0].astype(int) * 18) // 180, 0, 17); si = np.clip((hsv[..., 1].astype(int) * 16) // 256, 0, 15)
    return ref[hi, si] >= SCHWELLE


def frei_zeilen(maske):
    """Je Spalte die oberste Zeile, bis zu der von unten durchgehend Boden ist (kleiner = weiter frei)."""
    h, w = maske.shape
    grenze = np.zeros(w, int)
    for x in range(w):
        lauf = 0
        for y in range(h - 1, -1, -1):
            if maske[y, x]: lauf = 0; continue
            lauf += 1
            if lauf >= LAUF: grenze[x] = y + LAUF; break
    return grenze


def auswerten(bgr, neigung_grad=0.0, dinge=None, kam_hoehe=KAMERA_HOEHE_M):
    """Ein Kamerabild → {"sektoren": [(name, grad, frei_m)], "ziele": [(name, grad, abstand_m)]}. dinge: SICHT["dinge"]-Einträge
    (x, y Mitte, h Höhe als Bildanteil). frei_m None = Boden bis über WEIT_M frei oder bis zum Horizont."""
    g = frei_zeilen(boden_maske(bgr))
    sek = []
    for name, mitte in SEKTOREN:
        a = int(BREITE * (0.5 + (mitte - SEKTOR_BREITE / 2) / SICHT_H_GRAD)); b = int(BREITE * (0.5 + (mitte + SEKTOR_BREITE / 2) / SICHT_H_GRAD))
        a, b = max(0, a), min(BREITE, b)
        if b <= a: continue
        z = int(np.max(g[a:b]))                                # nächstes Hindernis im Sektor = tiefste Grenze
        d = abstand(z, HOEHE, neigung_grad, kam_hoehe) if z > 0 else None
        sek.append((name, mitte, None if d is None or d > WEIT_M else round(d, 1)))
    ziele = []
    for d in dinge or []:
        unten = d.get("y", 0.5) + d.get("h", 0.0) / 2
        m = abstand(unten * HOEHE, HOEHE, neigung_grad, kam_hoehe)
        ziele.append((d.get("name", "etwas"), round(richtung(d.get("x", 0.5))), None if m is None or m > 8 else round(m, 1)))
    return {"sektoren": sek, "ziele": ziele}


def _m(x): return f"{x:.1f}".replace(".", ",") + " m"


def satz(e):
    """Text für die Lage des Sprachmodells."""
    if not e: return ""
    vorn = {n: f for n, _, f in e["sektoren"]}
    teile = [f"{n} frei" if f is None else f"{n} Hindernis in etwa {_m(f)}" for n, f in vorn.items()]
    t = " Was deine Kamera vom Boden vor dir sieht (grob geschätzt): " + ", ".join(teile) + "."
    z = [f"{n} {'vorn' if abs(g) < 10 else ('links' if g < 0 else 'rechts')}" + (f" in etwa {_m(m)}" if m else "") for n, g, m in e["ziele"][:5]]
    if z: t += " Mögliche Ziele: " + ", ".join(z) + "."
    return t
