#!/usr/bin/env python3
"""weckwort_gegenbeispiele.py – Gegenbeispiele ohne „Momo“ für das Training der Namens-Erkennung (weckwort_training.py).

Wert 1,00. Hier entstehen die Beispiele, an denen es lernt, was kein Ruf ist:
  musik(sek, rg)   künstliche Musik: Schlagzeug, Bass, Akkorde, Melodie, 70 bis 175 Schläge je Minute
  servo(sek, rg)   künstliche Servo-Fahrten: Getriebe-Heulen mit An- und Auslauf, Rattern, Klicks
Dazu echte Geräusche aus MUSAN, Teil „noise“ (Free Sound, Sound Bible; Creative Commons und gemeinfrei, Snyder/Chen/Povey 2015,
arXiv 1510.08484), und nur zum Prüfen gesungene Musik aus JamALT (Jamendo, Lizenz je Titel; wird nie zum Lernen benutzt).

Merkmale rechnen (wie im Betrieb: weckwort.Merkmale, dazu die Sprach-Wahrscheinlichkeit aus vad.py):
  python3 weckwort_gegenbeispiele.py <gruppe> <modelle> <ziel> [<quelle>] [<teil> <von>]
  gruppe: musan (quelle = …/musan/noise) | jamalt (quelle = …/jam-alt/subsets) | musik_lern | musik_pruef | servo_lern | servo_pruef
  modelle: Ordner mit melspectrogram.onnx, embedding_model.onnx und silero_vad.onnx
Die künstlichen Geräusche sind eine Annahme, wie die Servos klingen. Aufnahmen vom echten Gerät gibt es nicht. MESSEN
"""
import numpy as np
SR = 16000


def _huell(n, an=0.005, ab=0.2):
    t = np.arange(n) / SR
    return np.minimum(1.0, t / max(an, 1e-4)) * np.exp(-t / max(ab, 1e-3))


def _ton(f, n, art, rg):
    t = np.arange(n) / SR
    ph = 2 * np.pi * f * t
    if art == "sinus": return np.sin(ph)
    if art == "saege": return 2 * ((f * t) % 1.0) - 1.0
    if art == "rechteck": return np.sign(np.sin(ph))
    if art == "fm": return np.sin(ph + rg.uniform(1, 5) * np.sin(ph * rg.choice([0.5, 1, 2, 3])))
    return np.sin(ph) + 0.5 * np.sin(2 * ph) + 0.25 * np.sin(3 * ph)          # orgel


def musik(sek, rg):
    n = int(sek * SR); x = np.zeros(n + SR, np.float32)
    bpm = rg.uniform(70, 175); schlag = 60 / bpm
    grund = 55 * 2 ** (rg.integers(0, 12) / 12)
    leiter = np.array([0, 2, 3, 5, 7, 8, 10] if rg.random() < 0.5 else [0, 2, 4, 5, 7, 9, 11])
    mit = {k: rg.random() < p for k, p in (("kick", .8), ("snare", .7), ("hihat", .7), ("bass", .8), ("akkord", .7), ("melodie", .7))}
    art_b, art_a, art_m = rg.choice(["sinus", "saege", "fm"]), rg.choice(["saege", "orgel", "rechteck", "fm"]), rg.choice(["sinus", "saege", "rechteck", "fm", "orgel"])
    folge = rg.choice(leiter, 4)
    def dazu(pos, s):
        i = int(pos * SR)
        if i < n: x[i:i + len(s)] += s[:len(x) - i].astype(np.float32)
    k = 0
    while k * schlag / 4 < sek:
        t = k * schlag / 4; im = k % 16
        if mit["kick"] and im in (0, 8) or (mit["kick"] and bpm > 115 and im in (4, 12)):
            m = int(0.18 * SR); tt = np.arange(m) / SR
            dazu(t, 0.9 * np.sin(2 * np.pi * (45 * tt + 60 * (1 - np.exp(-tt * 30)) / 30)) * np.exp(-tt * 18))
        if mit["snare"] and im in (4, 12):
            m = int(0.15 * SR); dazu(t, 0.5 * rg.standard_normal(m) * _huell(m, 0.001, 0.05) + 0.3 * np.sin(2 * np.pi * 190 * np.arange(m) / SR) * _huell(m, 0.001, 0.04))
        if mit["hihat"] and (im % 2 == 0 or rg.random() < 0.3):
            m = int(0.05 * SR); h = rg.standard_normal(m); h = np.diff(h, prepend=0); dazu(t, 0.25 * h * _huell(m, 0.001, 0.015))
        if mit["bass"] and im % 4 in (0, 2) and rg.random() < 0.85:
            f = grund * 2 ** (folge[(k // 16) % 4] / 12); m = int(schlag * 0.45 * SR); dazu(t, 0.45 * _ton(f, m, art_b, rg) * _huell(m, 0.01, schlag * 0.3))
        if mit["akkord"] and im == 0:
            m = int(schlag * 3.8 * SR); st = folge[(k // 16) % 4]
            a = sum(_ton(grund * 4 * 2 ** ((st + d) / 12), m, art_a, rg) for d in (0, 3 if leiter[2] == 3 else 4, 7))
            dazu(t, 0.12 * a * np.minimum(1, np.arange(m) / (0.05 * SR)) * np.exp(-np.arange(m) / (schlag * 3 * SR)))
        if mit["melodie"] and rg.random() < 0.45:
            f = grund * 8 * 2 ** (rg.choice(leiter) / 12) * rg.choice([0.5, 1, 1, 2]); m = int(schlag * rg.choice([0.25, 0.5, 1.0]) * SR)
            vib = 1 + 0.01 * np.sin(2 * np.pi * rg.uniform(4, 7) * np.arange(m) / SR)
            dazu(t, 0.25 * _ton(f, m, art_m, rg) * vib * _huell(m, 0.02, schlag * 0.6))
        k += 1
    x = x[:n]
    if rg.random() < 0.5:                                    # dumpfer (Lautsprecher im Nebenraum) oder heller
        x = np.convolve(x, np.ones(rg.integers(2, 6)) / 4, "same")
    return (x / (np.abs(x).max() + 1e-6) * 0.5).astype(np.float32)


def servo(sek, rg):
    """Kleine Getriebe-Servos direkt am Mikrofon: kurze Fahrten (0,1–1,2 s) mit Heulen (Getriebe, Drehzahl rauf und runter),
    Rauschen und Rattern, dazwischen Stille; dazu einzelne Klicks."""
    n = int(sek * SR); x = np.zeros(n, np.float32); t = rg.uniform(0.1, 0.8)
    while t < sek - 0.2:
        d = rg.uniform(0.1, 1.2); m = int(d * SR); tt = np.arange(m) / SR
        f0 = rg.uniform(250, 2600); prof = np.sin(np.pi * np.clip(tt / d, 0, 1)) ** rg.uniform(0.3, 1.5)      # Drehzahl: anfahren, bremsen
        if rg.random() < 0.4: prof = prof * (1 + 0.3 * np.sin(2 * np.pi * rg.uniform(2, 9) * tt))            # ruckeln
        ph = 2 * np.pi * np.cumsum(f0 * (0.35 + 0.65 * prof)) / SR
        s = sum(rg.uniform(0.2, 1.0) / h * np.sin(h * ph + rg.uniform(0, 6)) for h in range(1, rg.integers(3, 9)))
        r = rg.standard_normal(m); r = np.convolve(r, np.ones(rg.integers(1, 5)), "same")
        zahn = 0.5 + 0.5 * np.sign(np.sin(2 * np.pi * np.cumsum(rg.uniform(40, 220) * (0.3 + prof)) / SR))     # Zahneingriff
        s = s * rg.uniform(0.2, 1.0) + r / (np.abs(r).max() + 1e-6) * rg.uniform(0.1, 0.9) * zahn
        s = s * np.minimum(1, tt / 0.01) * np.minimum(1, (d - tt) / 0.02) * (0.3 + 0.7 * prof)
        i = int(t * SR); x[i:i + m] += (s[:n - i] * rg.uniform(0.3, 1.0)).astype(np.float32)
        if rg.random() < 0.3:                                # Anschlag/Klick
            j = int((t + d) * SR); c = int(0.01 * SR)
            if j + c < n: x[j:j + c] += (rg.standard_normal(c) * np.exp(-np.arange(c) / (0.002 * SR))).astype(np.float32)
        t += d + rg.choice([rg.uniform(0.05, 0.4), rg.uniform(0.4, 2.0)])
    if rg.random() < 0.6:                                    # Gehäuse-Resonanz
        f = rg.uniform(300, 1500); k = np.exp(-np.arange(200) / rg.uniform(15, 60)) * np.sin(2 * np.pi * f * np.arange(200) / SR)
        x = x + 0.3 * np.convolve(x, k, "same") / (np.abs(k).sum() + 1e-6) * 10
    x = x + 0.003 * rg.standard_normal(n)
    return (x / (np.abs(x).max() + 1e-6) * 0.5).astype(np.float32)


def _rechnen(x, W, vad):
    """x float32 16 kHz → (Merkmale (n,96), Sprach-Wahrscheinlichkeit je 32 ms)"""
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    e = np.array(W.Merkmale().fuettern(pcm), np.float32).reshape(-1, 96)
    st = vad.Strom(16000); v = np.array([st.fenster(pcm[i:i + 512].tobytes()) for i in range(0, len(pcm) - 511, 512)], np.float32)
    return e, v


def _quellen(gruppe, quelle):
    import glob, os, subprocess, soundfile as sf
    if gruppe == "musan":
        for f in sorted(glob.glob(os.path.join(quelle, "*", "*.wav"))):
            x, sr = sf.read(f, dtype="float32")
            if sr == SR: yield os.path.basename(f)[:-4], (x.mean(1) if x.ndim > 1 else x)[:90 * SR]
    elif gruppe == "jamalt":
        for f in sorted(glob.glob(os.path.join(quelle, "*", "audio", "*.mp3"))):
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", "40", "-t", "70", "-i", f, "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
            x = np.frombuffer(r.stdout, np.float32)
            if len(x) > SR * 10: yield os.path.basename(f)[:-4], x
    else:
        art = gruppe.split("_")[0]; rg = np.random.default_rng({"musik_lern": 11, "musik_pruef": 12, "servo_lern": 13, "servo_pruef": 14}[gruppe])
        for i in range({"musik_lern": 100, "musik_pruef": 30, "servo_lern": 80, "servo_pruef": 30}[gruppe]):
            yield f"{gruppe}_{i}", (musik(24, rg) if art == "musik" else servo(24, rg))


if __name__ == "__main__":
    import os, sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import weckwort as W, vad
    gruppe, modelle, ziel = sys.argv[1:4]
    rest = sys.argv[4:]
    quelle = rest.pop(0) if rest and not rest[0].isdigit() else ""
    teil, von = (int(rest[0]), int(rest[1])) if len(rest) >= 2 else (0, 1)
    if not (W.laden(modelle) or W._EMB is not None): sys.exit("Merkmal-Modelle fehlen in " + modelle)
    if not vad.laden(os.path.join(modelle, "silero_vad.onnx")): sys.exit("silero_vad.onnx fehlt in " + modelle)
    os.makedirs(ziel, exist_ok=True)
    E, V, namen = [], [], []
    for i, (name, x) in enumerate(_quellen(gruppe, quelle)):
        if i % von != teil or len(x) < SR: continue
        e, v = _rechnen(x / (np.abs(x).max() + 1e-6) * 0.5, W, vad)
        E.append(e); V.append(v); namen.append((name, len(e), len(v)))
    np.savez(os.path.join(ziel, f"{gruppe}_{teil}.npz"), e=np.concatenate(E), v=np.concatenate(V), namen=np.array(namen, dtype=object))
    print(gruppe, teil, len(namen), "Dateien", round(sum(n[1] for n in namen) * 0.08 / 60, 1), "min", flush=True)
