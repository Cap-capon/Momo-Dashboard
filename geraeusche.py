#!/usr/bin/env python3
"""geraeusche.py – Momo lernt gleichmäßige Geräusche und erkennt sie wieder (Staubsaugroboter, Dunstabzug, Waschmaschine).

„es wäre auch cool, wenn er unseren Staubsaugroboter sehen und darauf reagieren könnte. Hören wird er
ihn sicher. Das Geräusch kann er sich auch speichern.“ Am Gerät stand an dem Abend zehn Minuten lang „lauter Ton, aber keine
Sprache darin … Das ist ein Geräusch oder Musik“ – Momo hörte ihn also, wusste aber nicht, was es war.

So geht es: Die Hör-Schleife (sprachbefehl_test.py) reicht jeden Tonblock herein, zusammen mit dem Wert der Sprach-Erkennung.
Blöcke mit Sprache und leise Blöcke zählen nicht. Aus den übrigen entsteht ein Klangbild: die Lautstärke in 32 Tonhöhen-Bändern,
gemittelt über die letzten Sekunden, ohne die Gesamtlautstärke (ein Staubsauger klingt nah und fern gleich, nur lauter oder
leiser). Zwei Klangbilder werden über ihre Ähnlichkeit verglichen (1 = gleich).

Gespeichert wird je Geräusch nur dieses Klangbild (32 Zahlen) und der Name, den ein Mensch dafür gesagt hat – kein Ton, keine
Sprache, nichts, woraus sich ein Gespräch zurückgewinnen ließe. Die Datei liegt auf dem Roboter (geraeusche.json) und verlässt
ihn nicht. Im Gäste-Modus wird nichts gelernt.
"""
import collections
import json
import os
import re
import threading
import time

import numpy as np

RATE, BLOCK = 16000, 512
BAENDER = 32
FENSTER_S = 6.0                    # so viel Geräusch braucht ein Klangbild
FUELLUNG = 0.7                     # Anteil des Fensters, der Geräusch sein muss (ohne Sprache, über dem Grundrauschen)
UEBER_BODEN_DB = 8.0               # so viel lauter als das Grundrauschen muss ein Block sein. MESSEN am Gerät
SPRACHE_AB = 0.2                   # ab diesem Wert der Sprach-Erkennung zählt ein Block als Sprache
GLEICH = 0.92                      # ab dieser Ähnlichkeit gilt ein Geräusch als wiedererkannt. MESSEN am Gerät
JE_NAME = 5                        # höchstens so viele Klangbilder je Geräusch (nah, fern, anderer Raum)
DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "geraeusche.json")
_L = threading.Lock()
KEIN_NAME = re.compile(r"(?:uh+[-\s]?huh+|u+h+|ä+h+m*|hm+|mh+m*|mhm|ok(?:ay|ey)?|ja+|nein|doch|ne+|genau|stimmt|richtig|falsch|egal|nichts|nix|"
                       r"keine?\s+ahnung|weiß\s+(?:ich\s+)?nicht|weiss\s+(?:ich\s+)?nicht|quatsch|danke|bitte|sorry|super|gut|cool|krass|"
                       r"(?:(?:ein|das|kein)\s+)?probleme?|ach\s+so|achso|momo|was|wie|wer|warum|wieso|hallo|hey|"
                       # „Das klingt nach Yeah.“ – englische Füllwörter und Ausrufe zählen auch nicht als Name
                       r"yeah|yes|yep|yup|no+|nope|wow|oh+|aha+|a+h+|e+h+|huh|okay\s+ja|na\s+und|na\s+gut|nö|nee)", re.I)


def kein_name(name):
    """True: name ist kein Geräusch-Name (Ausruf, Füllwort, Ja/Nein, ohne Buchstaben)."""
    n = " ".join((name or "").split()).strip(" .,!?;:-–\"'„“")
    return not n or not re.search(r"[^\W\d_]", n) or bool(KEIN_NAME.fullmatch(n))

# Bänder gleichmäßig auf einer Tonhöhen-Skala (mel) von 100 Hz bis 7,5 kHz
_mel = lambda f: 2595.0 * np.log10(1.0 + f / 700.0)
_hz = lambda m: 700.0 * (10.0 ** (m / 2595.0) - 1.0)
_KANTEN = np.clip(np.round(_hz(np.linspace(_mel(100.0), _mel(7500.0), BAENDER + 1)) / (RATE / BLOCK)).astype(int), 1, BLOCK // 2)
_FENSTER = np.hanning(BLOCK).astype(np.float32)


def baender(block):
    """Ein Tonblock (512 Werte, 16 Bit) → Lautstärke in dB je Band (32 Werte)."""
    x = np.frombuffer(block, dtype=np.int16).astype(np.float32) / 32768.0
    if len(x) != BLOCK: return None
    p = np.abs(np.fft.rfft(x * _FENSTER)) ** 2
    e = np.array([p[_KANTEN[i]:max(_KANTEN[i] + 1, _KANTEN[i + 1])].mean() for i in range(BAENDER)])
    return 10.0 * np.log10(e + 1e-12)


DAUERTON_STREUUNG_DB = 1.5


def dauerton(pcm, rate=16000):
    """Ist der Abschnitt ein gleichmäßiger Dauerton ohne Sprache? → {"ja", "streuung_db", "hz", "linie"} (hz: stärkste Frequenz,
    linie: Anteil der Leistung in dieser Linie; hoch = Summen/Surren, niedrig = Rauschen) oder None (kürzer als 0,6 s)."""
    x = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0 if isinstance(pcm, (bytes, bytearray)) else np.asarray(pcm, np.float32)
    n = len(x) // 512
    if n < 18: return None
    db = 10.0 * np.log10((x[:n * 512].reshape(n, 512) ** 2).mean(axis=1) + 1e-10)
    if db.max() < -55.0: return None                                   # digitale Stille (Prüfungen, stummes Mikrofon): kein Urteil
    st = float(np.std(db[db > db.max() - 25.0]))
    m = len(x) // 2048
    p = (np.abs(np.fft.rfft(x[:m * 2048].reshape(m, 2048) * np.hanning(2048), axis=1)) ** 2).mean(axis=0)
    i = int(np.argmax(p[4:])) + 4
    return {"ja": st < DAUERTON_STREUUNG_DB, "streuung_db": round(st, 1), "hz": int(round(i * rate / 2048)), "linie": round(float(p[max(0, i - 2):i + 3].sum() / (p.sum() + 1e-12)), 2)}


class Ohr:
    """Sammelt die letzten FENSTER_S Sekunden. block() ruft die Hör-Schleife je Tonblock auf."""

    def __init__(self):
        self.n = int(FENSTER_S * RATE / BLOCK)
        self.b = collections.deque(maxlen=self.n)          # je Block: Bänder oder None (Sprache, leise)
        self.l = threading.Lock()
        self.seit = 0.0                                    # seit wann ohne Lücke ein Geräusch läuft (time.monotonic), 0 = keins

    def block(self, ton, sprache=0.0, db=0.0, boden=-60.0):
        zaehlt = sprache < SPRACHE_AB and db >= boden + UEBER_BODEN_DB
        v = baender(ton) if zaehlt else None
        with self.l:
            self.b.append(v)
            voll = sum(1 for x in self.b if x is not None)
            if len(self.b) == self.n and voll >= FUELLUNG * self.n:
                if not self.seit: self.seit = time.monotonic() - FENSTER_S
            elif voll < 0.3 * self.n: self.seit = 0.0

    def dauer(self):
        """Wie lange läuft schon ein gleichmäßiges Geräusch (s)? 0 = keins."""
        return time.monotonic() - self.seit if self.seit else 0.0

    def klangbild(self):
        """Klangbild der letzten Sekunden oder None, wenn gerade kein gleichmäßiges Geräusch läuft."""
        with self.l:
            vs = [x for x in self.b if x is not None]
            if len(self.b) < self.n or len(vs) < FUELLUNG * self.n: return None
        return klangbild(vs)


def klangbild(vs):
    """Mehrere Band-Messungen → ein Klangbild: Mittel je Band, ohne Gesamtlautstärke, auf Länge 1."""
    m = np.mean(np.array(vs), axis=0)
    m = m - m.mean()
    n = float(np.linalg.norm(m))
    return (m / n) if n > 1e-6 else None


def aehnlich(a, b):
    return float(np.dot(np.asarray(a, dtype=np.float64), np.asarray(b, dtype=np.float64)))


def laden():
    try:
        d = json.load(open(DATEI, encoding="utf-8"))
        return {k: [list(map(float, v)) for v in vs if len(v) == BAENDER] for k, vs in d.items() if isinstance(vs, list)}
    except Exception:
        return {}


def _schreiben(d):
    os.makedirs(os.path.dirname(DATEI), exist_ok=True)
    tmp = DATEI + ".neu"
    json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(tmp, DATEI)


def lernen(name, bild):
    """Klangbild unter name ablegen (höchstens JE_NAME je Name, das älteste fällt heraus). → Zahl der Klangbilder für name."""
    name = " ".join((name or "").split())[:60]
    if not name or bild is None or kein_name(name): return 0
    with _L:
        d = laden()
        key = next((k for k in d if k.lower() == name.lower()), name)
        d[key] = (d.get(key, []) + [[round(float(x), 5) for x in bild]])[-JE_NAME:]
        _schreiben(d)
        return len(d[key])


def erkennen(bild, bekannt=None):
    """→ (Name, Ähnlichkeit), wenn ein gespeichertes Geräusch passt, sonst (None, beste Ähnlichkeit)."""
    if bild is None: return None, 0.0
    best, wert = None, -1.0
    for name, vs in (laden() if bekannt is None else bekannt).items():
        if kein_name(name): continue
        for v in vs:
            a = aehnlich(bild, v)
            if a > wert: best, wert = name, a
    return (best, wert) if wert >= GLEICH else (None, max(wert, 0.0))


def vergessen(name):
    with _L:
        d = laden()
        key = next((k for k in d if k.lower() == (name or "").strip().lower()), None)
        if key is None: return False
        del d[key]; _schreiben(d)
        return True


def umbenennen(alt, neu):
    """Gespeichertes Geräusch umbenennen. Die Klangbilder bleiben, nur der Name ändert sich;
    gibt es den neuen Namen schon, kommen die Klangbilder dazu. → True, wenn es alt gab."""
    neu = " ".join((neu or "").split())[:60]
    if not neu or kein_name(neu): return False
    with _L:
        d = laden()
        key = next((k for k in d if k.lower() == (alt or "").strip().lower()), None)
        if key is None: return False
        bilder = d.pop(key)
        ziel = next((k for k in d if k.lower() == neu.lower()), neu)
        d[ziel] = (d.get(ziel, []) + bilder)[-JE_NAME:]
        _schreiben(d)
        return True


def namen():
    return sorted(laden())
