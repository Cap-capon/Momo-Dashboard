#!/usr/bin/env python3
"""weckwort.py – hört im Tonsignal direkt auf „Momo“, ohne die Spracherkennung.

Warum: Whisper schreibt kurze Rufe falsch und verwirft sie; neben dem Fernseher
kommt „Momo“ fast nie an. Dieser Erkenner kennt nur ein Wort und läuft dauernd mit.

Aufbau (wie openWakeWord, Apache 2.0): Ton 16 kHz → Mel-Spektrum (melspectrogram.onnx) → Sprach-Merkmale
(embedding_model.onnx, Googles speech_embedding, 96 Werte je 80 ms) → kleines Netz über die letzten 16 Schritte (1,28 s),
trainiert mit künstlich erzeugten Stimmen (momo_weckwort.npz, erzeugt von weckwort_training.py). Ergebnis je 80 ms:
Wahrscheinlichkeit 0…1, dass gerade „Momo“ gesagt wurde.

Dateien in /opt/momo/modelle (oder neben dieser Datei): melspectrogram.onnx, embedding_model.onnx, momo_weckwort.npz.
Fehlt eine, ist die Namens-Erkennung aus und Momo hört wie bisher nur über die Spracherkennung auf seinen Namen.
"""
import os
import numpy as np

RATE, SCHRITT = 16000, 1280                 # 80 ms je Schritt
FENSTER = 16                                # Schritte, die das Netz sieht (1,28 s)
SCHWELLE = float(os.environ.get("MOMO_WECK_SCHWELLE", "0.8"))     # ab dieser Wahrscheinlichkeit gilt „Momo“ (MESSEN am Gerät)
ORTE = ["/opt/momo/modelle", os.path.dirname(os.path.abspath(__file__))]

_MEL = _EMB = _NETZ = None


def _finde(name):
    for o in ORTE:
        p = os.path.join(o, name)
        if os.path.exists(p): return p
    return None


def laden(ordner=None):
    """Modelle laden. → True, wenn die Namens-Erkennung bereit ist."""
    global _MEL, _EMB, _NETZ
    if ordner: ORTE.insert(0, ordner)
    pm, pe, pn = _finde("melspectrogram.onnx"), _finde("embedding_model.onnx"), _finde("momo_weckwort.npz")
    if not (pm and pe): return False
    import onnxruntime as ort
    o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.inter_op_num_threads = 1
    _MEL = ort.InferenceSession(pm, sess_options=o, providers=["CPUExecutionProvider"])
    _EMB = ort.InferenceSession(pe, sess_options=o, providers=["CPUExecutionProvider"])
    _NETZ = dict(np.load(pn)) if pn else None
    return _NETZ is not None


class Merkmale:
    """Fortlaufende Sprach-Merkmale: füttern(int16-Ton) → Liste neuer Merkmal-Vektoren (je 80 ms einer, 96 Werte)."""
    def __init__(self):
        self.rest = np.zeros(0, np.int16)
        self.ton = np.zeros(480, np.int16)                 # 30 ms Vorlauf für das Mel-Spektrum
        self.mel = np.ones((76, 32), np.float32)

    def fuettern(self, pcm):
        x = np.frombuffer(pcm, np.int16) if isinstance(pcm, (bytes, bytearray)) else np.asarray(pcm, np.int16)
        self.rest = np.concatenate([self.rest, x])
        aus = []
        while len(self.rest) >= SCHRITT:
            block, self.rest = self.rest[:SCHRITT], self.rest[SCHRITT:]
            stueck = np.concatenate([self.ton, block]).astype(np.float32)[None, :]
            self.ton = block[-480:]
            spec = np.squeeze(_MEL.run(None, {"input": stueck})[0]) / 10 + 2
            if spec.ndim == 1: spec = spec[None, :]
            self.mel = np.concatenate([self.mel, spec.astype(np.float32)])[-76:]
            aus.append(_EMB.run(None, {"input_1": self.mel[None, :, :, None]})[0].reshape(-1))
        return aus


def _netz(v, n=None):
    """Kleines Netz (eine verdeckte Schicht) in numpy. v: (FENSTER*96,) → Wahrscheinlichkeit."""
    n = n or _NETZ
    h = np.maximum(0.0, ((v - n["mittel"]) / n["streu"]) @ n["w1"] + n["b1"])
    z = float(h @ n["w2"] + n["b2"])
    return 1.0 / (1.0 + np.exp(-z))


class Strom:
    """Namens-Erkennung im laufenden Ton. fuettern(pcm) → höchste Wahrscheinlichkeit in diesem Stück (0…1).
    gehoert(pcm) → True genau einmal je Ruf (danach SPERRE Sekunden Ruhe, damit ein Ruf nicht mehrfach zählt)."""
    SPERRE = 1.5
    FOLGE = 2

    def __init__(self, schwelle=None):
        self.m = Merkmale()
        self.f = [np.zeros(96, np.float32)] * FENSTER
        self.schwelle = SCHWELLE if schwelle is None else schwelle
        self.t, self.zuletzt, self.folge = 0.0, -1e9, 0

    def fuettern(self, pcm):
        beste = 0.0
        for e in self.m.fuettern(pcm):
            self.f = self.f[1:] + [e]
            self.t += SCHRITT / RATE
            beste = max(beste, _netz(np.concatenate(self.f)))
        return beste

    def gehoert(self, pcm):
        """True, wenn „Momo“ erkannt wurde: FOLGE Schritte hintereinander (je 80 ms) über der Schwelle. Ein einzelner
        Ausreißer zählt nicht; das senkt die Fehlalarme bei ähnlich klingenden Wörtern."""
        da = False
        for e in self.m.fuettern(pcm):
            self.f = self.f[1:] + [e]
            self.t += SCHRITT / RATE
            p = _netz(np.concatenate(self.f)); self.p = p
            self.folge = self.folge + 1 if p >= self.schwelle else 0
            if self.folge >= self.FOLGE and self.t - self.zuletzt > self.SPERRE:
                self.zuletzt = self.t; da = True
        return da


if __name__ == "__main__":                  # python3 weckwort.py datei.wav  → Verlauf der Wahrscheinlichkeit
    import sys, wave
    if not laden(): sys.exit("Modelle fehlen (melspectrogram.onnx, embedding_model.onnx, momo_weckwort.npz)")
    w = wave.open(sys.argv[1]); assert w.getframerate() == RATE and w.getnchannels() == 1, "16 kHz mono erwartet"
    s, pcm = Strom(), w.readframes(w.getnframes())
    for i in range(0, len(pcm), SCHRITT * 2):
        p = s.fuettern(pcm[i:i + SCHRITT * 2])
        if p > 0.2: print(f"{i / 2 / RATE:6.2f} s  {p:.2f} {'█' * int(p * 20)}")
