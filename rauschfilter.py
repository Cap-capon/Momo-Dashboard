#!/usr/bin/env python3
"""rauschfilter.py – nimmt gleichmäßiges Rauschen aus einem gehörten Satz, bevor Whisper ihn bekommt (
„wir müssen eventuell Nebengeräusche rausfiltern“).

Verfahren (nur numpy, je Satz wenige Millisekunden): Kurzzeit-Spektrum (32 ms Fenster, 8 ms Schritt) → Rausch-Spektrum aus den
Teilen ohne Sprache (laut vad.py; ohne VAD das leiseste Fünftel je Frequenz) → je Zeit und Frequenz abschwächen, was nicht über
dem Rauschen liegt (höchstens um ABSENKEN_DB) → zurück in Ton. Unter TIEF_HZ wird alles weggenommen (Brummen, Tritt, Lüfter).

Servo-Fahrten und andere Stimmen hilft er nicht; die ändern sich schneller als das Rausch-Spektrum.
MOMO_RAUSCHFILTER: 0 = aus, 1 = an, messen = jeder Satz geht roh an Whisper, der gefilterte zusätzlich nur zum Vergleich ins Protokoll.
"""
import os
import numpy as np

RATE, N, SCHRITT = 16000, 512, 128
ABSENKEN_DB = float(os.environ.get("MOMO_RAUSCHFILTER_DB", "12"))      # höchstens so viel wird Rauschen leiser. MESSEN
UEBER = 1.5                                                            # Rausch-Leistung wird 1,5-fach abgezogen
TIEF_HZ = 90
MODUS = os.environ.get("MOMO_RAUSCHFILTER", "0").strip().lower()       # "0" | "1" | "messen"
_FENSTER = np.hanning(N + 1)[:-1].astype(np.float32)


def filtern(pcm16, sprache=None):
    """pcm16: bytes (S16_LE, 16 kHz, mono) → bytes gleicher Länge. sprache: Sprach-Wahrscheinlichkeit je 512 Abtastwerte (vad.py),
    sonst wird sie hier gerechnet, wenn das VAD-Modell geladen ist. Zu kurze Stücke (< 0,3 s) kommen unverändert zurück."""
    x = np.frombuffer(pcm16, np.int16).astype(np.float32) / 32768.0
    if len(x) < RATE * 0.3: return pcm16
    pad = np.concatenate([np.zeros(N, np.float32), x, np.zeros(N, np.float32)])
    n = 1 + (len(pad) - N) // SCHRITT
    idx = np.arange(N)[None, :] + SCHRITT * np.arange(n)[:, None]
    S = np.fft.rfft(pad[idx] * _FENSTER, axis=1)
    P = (S.real ** 2 + S.imag ** 2).astype(np.float32)
    if sprache is None: sprache = _sprache(x)
    ruhig = None
    if sprache is not None and len(sprache):
        je = np.repeat(np.asarray(sprache, np.float32), N // SCHRITT)       # je VAD-Fenster vier Spektrum-Schritte
        je = np.concatenate([np.full(N // SCHRITT, je[0]), je, np.full(n, je[-1])])[:n]
        ruhig = je < 0.2
        if ruhig.sum() < 12: ruhig = None                                   # weniger als 0,1 s ohne Sprache: nicht verlässlich
    R = P[ruhig].mean(axis=0) if ruhig is not None else np.percentile(P, 20, axis=0) * 1.5
    G = np.sqrt(np.maximum(1.0 - UEBER * R[None, :] / (P + 1e-12), 0.0))
    boden = 10 ** (-ABSENKEN_DB / 20)
    G = np.maximum(G, boden)
    G = (G + np.roll(G, 1, axis=0) + np.roll(G, -1, axis=0)) / 3            # glätten über die Zeit …
    G = (G + np.roll(G, 1, axis=1) + np.roll(G, -1, axis=1)) / 3            # … und über die Frequenz (sonst zirpt der Rest)
    G[:, :int(TIEF_HZ * N / RATE) + 1] = 0.0
    y = np.fft.irfft(S * G, n=N, axis=1).astype(np.float32) * _FENSTER
    aus, norm = np.zeros(len(pad), np.float32), np.zeros(len(pad), np.float32)
    np.add.at(aus, idx, y); np.add.at(norm, idx, np.broadcast_to(_FENSTER ** 2, idx.shape))
    aus = (aus / np.maximum(norm, 1e-6))[N:N + len(x)]
    return (np.clip(aus, -1, 1) * 32767).astype(np.int16).tobytes()


def _sprache(x):
    try:
        import vad
        if vad._S is None: return None
        zustand, kontext, sr, p = np.zeros((2, 1, 128), np.float32), np.zeros(64, np.float32), np.array(RATE, np.int64), []
        for i in range(0, len(x) - 511, 512):
            f = x[i:i + 512]
            w, zustand = vad._S.run(None, {"input": np.concatenate([kontext, f])[None, :], "state": zustand, "sr": sr})
            kontext = f[-64:]; p.append(float(w[0][0]))
        return np.array(p, np.float32)
    except Exception:
        return None
