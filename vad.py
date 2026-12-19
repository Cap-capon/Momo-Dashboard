#!/usr/bin/env python3
"""vad.py – erkennt, ob in einer Aufnahme wirklich jemand spricht (Silero VAD v5, ONNX, CPU, ≈ 1 ms je 32 ms Ton).

Anlass: Momo „hörte“ alle paar Sekunden Sätze, die niemand gesagt hat („Hecht!“, „So, ich
habe ihn gebaut.“). Die Pegel-Schwelle springt auch bei Lüfter, Servos, Tippen und Fernseher an, und Whisper macht aus
Geräuschen flüssige Sätze. Darum prüft dieses kleine Netz vor Whisper, ob überhaupt Sprache in der Aufnahme ist.
Modell: onnx-community/silero-vad (MIT), 2,2 MB, lädt dienst_einrichten.sh nach /opt/momo/modelle/silero_vad.onnx.
"""
import os
import numpy as np

MODELL = "/opt/momo/modelle/silero_vad.onnx"
# Wahrscheinlichkeit „Sprache“ je 32-ms-Fenster.
SCHWELLE = float(os.environ.get("MOMO_VAD_AN", "0.3"))
MIN_SPRACHE = 0.16
_S = None


def laden(pfad=None):
    """→ True, wenn das Netz bereit ist. Fehlt es, läuft Momo ohne diese Prüfung weiter."""
    global _S
    pfad = pfad or MODELL
    if not os.path.exists(pfad): return False
    import onnxruntime as ort
    o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.inter_op_num_threads = 1
    _S = ort.InferenceSession(pfad, sess_options=o, providers=["CPUExecutionProvider"])
    return True


class Strom:
    """Laufende Prüfung für die Satz-Erkennung: je 512 Abtastwerte (32 ms) die Wahrscheinlichkeit „Sprache“."""
    def __init__(self, rate=16000):
        self.z = np.zeros((2, 1, 128), np.float32); self.k = np.zeros(64, np.float32); self.sr = np.array(rate, np.int64)

    def fenster(self, block):
        f = np.frombuffer(block, np.int16).astype(np.float32) / 32768 if isinstance(block, (bytes, bytearray)) else np.asarray(block, np.float32)
        if len(f) != 512: return 0.0
        p, self.z = _S.run(None, {"input": np.concatenate([self.k, f])[None, :], "state": self.z, "sr": self.sr})
        self.k = f[-64:]
        return float(p[0][0])

    def neu(self):
        self.z[:] = 0; self.k[:] = 0


def sprache_s(pcm, rate=16000):
    """Sekunden mit Sprache in einer Aufnahme (16 kHz, mono, S16-Bytes oder float32-Feld). −1, wenn nicht geladen."""
    if _S is None: return -1.0
    x = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768 if isinstance(pcm, (bytes, bytearray)) else np.asarray(pcm, np.float32)
    zustand = np.zeros((2, 1, 128), np.float32)
    kontext = np.zeros(64, np.float32)                      # v5: 64 Abtastwerte Vorlauf vor jedem 512er-Fenster
    sr = np.array(rate, np.int64)
    n = 0
    for i in range(0, len(x) - 511, 512):
        f = x[i:i + 512]
        p, zustand = _S.run(None, {"input": np.concatenate([kontext, f])[None, :], "state": zustand, "sr": sr})
        kontext = f[-64:]
        if float(p[0][0]) >= SCHWELLE: n += 1
    return n * 512 / rate
