"""Nachbildung: Musik aus dem Lautsprecher (Verzug, Nachhall, Klangfärbung, schwankende Verstärkung) plus Stimme im Mikrofon."""
import os, sys, numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import echo
rng = np.random.default_rng(3)

def musik(sek, fs=24000):
    t = np.arange(int(sek * fs)) / fs; x = np.zeros_like(t)
    for takt in range(int(sek * 2)):                       # Akkorde, alle 0,5 s ein neuer
        a = takt * fs // 2; b = min(len(t), a + fs // 2); tt = t[a:b] - t[a]
        grund = 110 * 2 ** (rng.integers(0, 12) / 12)
        for o in (1, 1.26, 1.5, 2, 3, 4.02):
            x[a:b] += 0.12 * np.sign(np.sin(2 * np.pi * grund * o * tt)) * np.exp(-tt * 2) / o
        r = rng.standard_normal(b - a) * np.exp(-tt * 30) * 0.5       # Schlag
        x[a:b] += r
    x += 0.02 * rng.standard_normal(len(t))
    return (0.05 * x / (np.sqrt(np.mean(x ** 2)) + 1e-9)).astype(np.float32)

def stimme(sek, fs=16000):
    """Sprachähnlich: Grundton mit Obertönen und Formanten, in Silben an- und abschwellend."""
    t = np.arange(int(sek * fs)) / fs
    f0 = 120 + 20 * np.sin(2 * np.pi * 0.7 * t); ph = 2 * np.pi * np.cumsum(f0) / fs
    x = sum(np.sin(k * ph) / k for k in range(1, 25))
    huell = np.clip(np.sin(2 * np.pi * 3.1 * t), 0, 1) ** 0.5
    x = x * huell + 0.2 * rng.standard_normal(len(t)) * huell
    return (x / (np.sqrt(np.mean(x ** 2)) + 1e-9)).astype(np.float32)

def weg(fs=16000):
    """Lautsprecher → Mikrofon: Hauptweg, frühe Rückwürfe, 80 ms Nachhall, Bandpass."""
    h = np.zeros(int(0.09 * fs)); h[0] = 1.0; h[23] = -0.5; h[61] = 0.35; h[140] = 0.2
    n = np.arange(len(h)); h += 0.08 * rng.standard_normal(len(h)) * np.exp(-n / (0.02 * fs))
    f = np.fft.rfftfreq(1024, 1 / fs); g = 1 / (1 + (300 / np.maximum(f, 1)) ** 4) / (1 + (f / 6000) ** 4)
    k = np.fft.irfft(g * np.exp(-1j * np.pi * f / fs * 40), 1024)[:80]
    return np.convolve(h, k)

def lauf(sek=24.0, verzug_s=0.31, schwankung_db=0.0, stimme_db=None, pause=None, voraus_s=0.0, echo_db=-10.0, zerrt=0.0, schwank_hz=0.15, fremd_db=None):
    """→ (roh, aus, nur_echo, nur_stimme, E). voraus_s: so viel früher als gespielt schreibt musik.py (voller Puffer)."""
    B = echo.Bezug(); meld = []; E = echo.Echo(B, melden=meld.append)
    m24 = musik(sek)
    # was am Lautsprecher zu hören ist, auf 16 kHz (unabhängig vom Abtaster des Programms: über die FFT)
    n16 = int(len(m24) * 2 / 3); F = np.fft.rfft(m24); m16 = np.fft.irfft(F[:n16 // 2 + 1], n16) * (2 / 3)
    spiel = np.zeros(int((sek + 5) * 16000), np.float32)       # Zeitleiste dessen, was der Lautsprecher abgibt
    bl24 = 2400; t_schreib = []; zeit = 0.5; pos16 = int(0.5 * 16000); i = 0
    while i < len(m24):                                          # musik.py: 100-ms-Blöcke, lückenlos; optional eine Pause
        if pause and abs(i / 24000 - pause[0]) < 0.05 and not getattr(lauf, "_p", False): lauf._p = True; zeit += pause[1]; pos16 = int(zeit * 16000)
        t_schreib.append((max(0.5, zeit - voraus_s) if not pause else zeit, i))
        a16 = int(round(i * 2 / 3)); b16 = int(round(min(len(m24), i + bl24) * 2 / 3))
        spiel[pos16:pos16 + (b16 - a16)] = m16[a16:b16]; pos16 += b16 - a16
        zeit += bl24 / 24000; i += bl24
    lauf._p = False
    laut = spiel / (np.abs(spiel).max() + 1e-9)
    if zerrt: laut = np.tanh(laut * zerrt) / np.tanh(zerrt)      # kleiner Lautsprecher: verzerrt bei Lautstärke
    echo_sig = np.convolve(laut, weg())[:len(spiel)]
    D = int(verzug_s * 16000); echo_sig = np.concatenate([np.zeros(D, np.float32), echo_sig])[:len(spiel)]
    tt = np.arange(len(spiel)) / 16000
    echo_sig = echo_sig * 10 ** ((schwankung_db * np.sin(2 * np.pi * schwank_hz * tt)) / 20)        # AGC des Mikrofons: Verstärkung wandert
    echo_sig *= 10 ** (echo_db / 20) / (np.sqrt(np.mean(echo_sig[16000 * 2:16000 * 6] ** 2)) + 1e-9)
    st = np.zeros(len(spiel), np.float32)
    if stimme_db is not None:
        s = stimme(4.0); a = int(14.0 * 16000); st[a:a + len(s)] = s * 10 ** (stimme_db / 20)
    if fremd_db is not None:                                     # der Lautsprecher ist im Mikrofon nicht zu hören, dort ist nur fremder Ton
        echo_sig = echo_sig * 0; st = (10 ** (fremd_db / 20) * rng.standard_normal(len(spiel))).astype(np.float32)
    mik = (echo_sig + st + 0.0005 * rng.standard_normal(len(spiel))).astype(np.float32)
    aus = np.zeros_like(mik); k = 0; j = 0
    for b in range(0, len(mik) - 512, 512):                     # zeitrichtig verschränkt: erst schreiben, was bis dahin geschrieben war
        t_les = (b + 512) / 16000 + 0.02
        while j < len(t_schreib) and t_schreib[j][0] <= t_les:
            B.fuettern(m24[t_schreib[j][1]:t_schreib[j][1] + bl24], t_schreib[j][0]); j += 1
        d16 = (np.clip(mik[b:b + 512], -1, 1) * 32767).astype(np.int16).tobytes()
        o = E.mikro(d16, t_les)
        aus[b:b + 512] = np.frombuffer(o, np.int16).astype(np.float32) / 32768
    return mik, aus, echo_sig, st, E, meld

def db(x): return 10 * np.log10(np.mean(x ** 2) + 1e-12)

if __name__ == "__main__":
    import time
    for name, kw in (("ruhig", {}), ("AGC ±3 dB", dict(schwankung_db=3.0)), ("AGC ±6 dB, schnell", dict(schwankung_db=6.0, schwank_hz=0.5)), ("Lautsprecher zerrt", dict(zerrt=2.0)),
                     ("voller Puffer 0,8 s", dict(voraus_s=0.8, verzug_s=0.15)), ("Stimme −13 dB", dict(stimme_db=-13.0, schwankung_db=2.0)),
                     ("Stimme −20 dB", dict(stimme_db=-20.0, schwankung_db=2.0)), ("Pause 3 s", dict(pause=(9.0, 3.0)))):
        t0 = time.time(); mik, aus, es, st, E, meld = lauf(**kw)
        a, b = 8 * 16000, 13 * 16000
        print(f"{name:22s} Musik roh {db(mik[a:b]):6.1f} dB → {db(aus[a:b]):6.1f} dB  (−{db(mik[a:b]) - db(aus[a:b]):.1f} dB)  Verzug {E.verzug}  Ende: −{db(mik[-9*16000:-6*16000]) - db(aus[-9*16000:-6*16000]):.1f} dB  [{time.time() - t0:.0f} s]")
        if kw.get("stimme_db") is not None:
            a, b = int(14.2 * 16000), int(17.8 * 16000)
            rest = aus[a:b] - st[a:b]
            print(f"{'':22s} bei Stimme: Musik-Rest {db(rest):.1f} dB gegen Stimme {db(st[a:b]):.1f} dB (roh: Musik {db(es[a:b]):.1f} dB); Stimme erhalten: Gleichlauf {np.corrcoef(aus[a:b], st[a:b])[0,1]:.3f}; danach −{db(mik[19*16000:22*16000]) - db(aus[19*16000:22*16000]):.1f} dB")
