#!/usr/bin/env python3
"""stimme_test.py – Momo spricht einen Satz mit seiner Stimme, der Mund im Display bewegt sich mit.

Stimme: Qwen3-TTS-12Hz-0.6B-Base, geklont aus momo_de_ref_v3.wav (04_Software_Gehirn.md, „Momos Stimme“).
Aufruf (mit der Python-Umgebung aus stimme_installieren.sh):
  /opt/momo/venv/bin/python ~/inbetriebnahme/stimme_test.py                     Standardsätze
  /opt/momo/venv/bin/python ~/inbetriebnahme/stimme_test.py "Hallo, ich bin Momo."
  … --kein-gesicht      ohne Display    … --cpu    zum Vergleich auf der CPU
Misst: Laden, Klon-Vorlage, Rechenzeit je Satz und Echtzeitfaktor (RTF = Rechenzeit / Satzlänge; < 1 = schneller als gesprochen).
Ausgabe über den ReSpeaker Lite (Karte „Lite“), Mund: {"t":"say"} / {"t":"mouth","lvl":…} / {"t":"say_end"} an das CrowPanel.
"""
import argparse, json, os, subprocess, sys, tempfile, threading, time, warnings
warnings.filterwarnings("ignore", message=".*compute capability.*")
warnings.filterwarnings("ignore", category=UserWarning)

MODELL = "/opt/momo/modelle/Qwen3-TTS-12Hz-0.6B-Base"
REF = "/opt/momo/modelle/momo_de_ref_v3.wav"
REF_TEXT = "Ich habe achtzehn Gesichter. Das hier ist Freude. Und das ist verliebt. Wütend. Aber nur gespielt."
SAETZE = ["Hallo! Ich bin Momo.",
          "Ich bin ein kleiner Roboter aus Magdeburg. Steffen hat mich gebaut, für Koreva und elbe3D.",
          "Wackel ich jetzt mit den Antennen? Noch nicht. Aber bald!"]


def gesicht_port():
    try:
        from serial.tools import list_ports
        import serial
        for p in list_ports.comports():
            if (p.vid, p.pid) == (0x1A86, 0x7523):
                s = serial.Serial(p.device, 921600, timeout=0)
                time.sleep(0.3)
                return s
    except Exception as e:
        print("  Gesicht nicht verfügbar:", e)
    return None


def senden(s, d):
    if s:
        s.write((json.dumps(d, separators=(",", ":")) + "\n").encode())


def huelle(x, sr, hz=30):
    import numpy as np
    n = max(1, int(sr / hz))
    k = len(x) // n
    rms = np.sqrt(np.mean(x[:k * n].reshape(k, n) ** 2, axis=1)) if k else np.zeros(1)
    ref = np.percentile(rms, 95) or 1e-6
    return np.clip(rms / ref, 0, 1) ** 0.7


def abspielen(x, sr, s, pegel=None, ende_ausdruck="freude"):
    """Spielt x über den ReSpeaker, Mund im 30-Hz-Takt. pegel(l) bekommt die Lautstärke 0…1 (z. B. Antennen wippen)."""
    import numpy as np, soundfile as sf
    fd, wav = tempfile.mkstemp(prefix="momo_spricht_", suffix=".wav"); os.close(fd)    # eigene Datei je Satz
    sf.write(wav, x.astype(np.float32), sr)
    dauer = len(x) / sr
    lv = huelle(x, sr)
    senden(s, {"t": "face", "expr": "spricht", "fade": 150})
    senden(s, {"t": "say", "ms": int(dauer * 1000)})
    p = subprocess.Popen(["aplay", "-q", "-D", "plughw:CARD=Lite,DEV=0", wav])
    t0 = time.monotonic()
    for i, l in enumerate(lv):                       # Mund im 30-Hz-Takt zur Wiedergabe
        ziel = t0 + i / 30.0
        while time.monotonic() < ziel: time.sleep(0.002)
        senden(s, {"t": "mouth", "lvl": round(float(l), 2), "v": "a"})
        if pegel and i % 3 == 0: pegel(float(l))     # 10 Hz reicht für die Antennen
    p.wait()
    try: os.remove(wav)
    except OSError: pass
    senden(s, {"t": "say_end"})
    if pegel: pegel(None)
    if ende_ausdruck: senden(s, {"t": "face", "expr": ende_ausdruck, "fade": 300})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="*")
    ap.add_argument("--kein-gesicht", action="store_true")
    ap.add_argument("--langsam", action="store_true", help="ohne faster-qwen3-tts (zum Vergleich)")
    a = ap.parse_args()
    for f in (MODELL, REF):
        if not os.path.exists(f): sys.exit(f"Fehlt: {f} – erst stimme_installieren.sh")
    import torch, stimme
    s = None if a.kein_gesicht else gesicht_port()
    st = stimme.Stimme(senden=lambda d: senden(s, d), langsam=a.langsam)
    for satz in ([" ".join(a.text)] if a.text else SAETZE):
        print(f"„{satz}“")
        st.sprich([satz])
    print(f"GPU-Speicher höchstens belegt: {torch.cuda.max_memory_allocated() / 1e9:.2f} GB")


if __name__ == "__main__":
    main()
