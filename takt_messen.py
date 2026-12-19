#!/usr/bin/env python3
"""takt_messen.py – misst am Jetson je GPU-Takt, wie lange das Hören (Whisper) dauert und was es kostet (Watt, Wärme, Lüfterstufe).

. Im 25-W-Modus begrenzt die GPU-Grenze das Hören: 408 MHz → 3,1 s je Satz,
816 MHz → 1,6–2,1 s (gemessen im Gespräch), dafür mehr Watt und Wärme, der Lüfter dreht höher. Dieses Skript geht die Takte der
Hardware von unten nach oben durch, lässt je Takt denselben Satz mehrmals von Whisper schreiben und liest dabei Leistung, wärmste
Stelle und Lüfterstufe. Am Ende stellt es den eingestellten Takt wieder her (/opt/momo/takt_setzen.sh).

Aufruf (Momo läuft weiter, bitte in der Zeit nicht mit ihm reden; fragt nach dem sudo-Passwort):
    ssh -t momo@<jetson> "sudo python3 ~/inbetriebnahme/takt_messen.py"
Wahl:  --laeufe 6 (Sätze je Takt)   --ab 408 --bis 1173 (MHz)   --ruhe 6 (s Pause vor jedem Takt)
Nur lesen und den GPU-Takt setzen; nichts wird gespeichert. Wärme nach wenigen Sekunden Last ist nicht die Dauerwärme: Die Werte
vergleichen die Takte untereinander, die Dauerwärme zeigt erst das Dashboard nach einigen Minuten Gespräch.
"""
import argparse, glob, os, statistics, subprocess, sys, threading, time, wave

SYS = os.environ.get("MOMO_TAKT_SYS", "/sys")                       # für die Prüfung ohne Jetson
SATZ = ["/opt/momo/modelle/momo_de_ref_v3.wav"]                     # ein gesprochener Satz (Vorlage der Stimme), sonst ein Satz aus dem Satz-Speicher


def _lies(p, typ=str):
    try: return typ(open(p).read().strip())
    except (OSError, ValueError): return None


def gpu_ordner():
    return (glob.glob(SYS + "/class/devfreq/*gpu*") or [None])[0]


def takte(g, ab, bis):
    """Takte der Hardware in MHz zwischen ab und bis."""
    f = [int(x) // 1000000 for x in (_lies(g + "/available_frequencies") or "").split()]
    return [x for x in sorted(set(f)) if ab <= x <= bis]


def lage():
    """→ (Watt gesamt, wärmste Stelle °C, Lüfterstufe 0–255); je None, wenn nicht lesbar."""
    watt = None
    try:
        import vital
        l = vital.leistung(); watt = l[0]["watt"] if l else None
    except Exception: pass
    grad = [t / 1000 for t in (_lies(z + "/temp", int) for z in glob.glob(SYS + "/class/thermal/thermal_zone*")) if t and 0 < t < 150000]
    pwm = next((v for v in (_lies(p, int) for p in glob.glob(SYS + "/class/hwmon/*/pwm1")) if v is not None), None)
    return watt, (max(grad) if grad else None), pwm


def satz_laden():
    """Einen gesprochenen Satz als 16-kHz-Mono-PCM (höchstens 5 s). → bytes oder None."""
    kandidaten = SATZ + sorted(glob.glob("/opt/momo/stimme_cache/*.wav") + glob.glob(os.path.expanduser("~/.cache/momo/**/*.wav"), recursive=True))[:20]
    for p in kandidaten:
        try:
            with wave.open(p) as w:
                if w.getsampwidth() != 2: continue
                import numpy as np
                x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
                if w.getnchannels() > 1: x = x.reshape(-1, w.getnchannels()).mean(axis=1)
                r = w.getframerate()
                if r != 16000: x = np.interp(np.arange(0, len(x), r / 16000.0), np.arange(len(x)), x)
                if len(x) < 16000: continue
                return x[:16000 * 5].astype(np.int16).tobytes(), p
        except Exception: continue
    return None, None


def messen(g, mhz, pcm, hoeren, laeufe, ruhe, setzen):
    setzen(g, mhz); time.sleep(ruhe)
    w0, g0, p0 = lage()
    proben, halt = [], threading.Event()
    def faden():
        while not halt.is_set(): proben.append(lage()); halt.wait(0.5)
    th = threading.Thread(target=faden, daemon=True); th.start()
    zeiten = []
    for _ in range(laeufe):
        t0 = time.monotonic(); hoeren(pcm); zeiten.append(time.monotonic() - t0)
    halt.set(); th.join(2)
    ws = [p[0] for p in proben if p[0] is not None]; gs = [p[1] for p in proben if p[1] is not None]; ps = [p[2] for p in proben if p[2] is not None]
    return {"mhz": mhz, "ist_mhz": (_lies(g + "/max_freq", int) or 0) // 1000000, "s": statistics.median(zeiten), "s_max": max(zeiten),
            "watt_ruhe": w0, "watt": (statistics.mean(ws) if ws else None), "watt_max": (max(ws) if ws else None),
            "grad": (max(gs) if gs else g0), "pwm": (max(ps) if ps else p0)}


def tabelle(zeilen):
    z = lambda v, f: "   –" if v is None else f.format(v)
    aus = ["GPU bis MHz | Hören je Satz (Median / längster) | Watt Ruhe → Last (Spitze) | wärmste Stelle | Lüfter 0–255"]
    for e in zeilen:
        aus.append(f"{e['mhz']:11d} | {e['s']:5.2f} s / {e['s_max']:5.2f} s{'':13s} | {z(e['watt_ruhe'], '{:4.1f}')} → {z(e['watt'], '{:4.1f}')} ({z(e['watt_max'], '{:4.1f}')}) W{'':4s} | "
                   f"{z(e['grad'], '{:5.1f}')} °C{'':5s} | {z(e['pwm'], '{:3d}')}" + ("" if e["ist_mhz"] == e["mhz"] else f"   !! gesetzt blieb {e['ist_mhz']} MHz"))
    return "\n".join(aus)


def _setzen(g, mhz):
    with open(g + "/max_freq", "w") as f: f.write(str(mhz * 1000000))


def main(argv=None, hoeren=None, setzen=_setzen, pcm=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--laeufe", type=int, default=6); ap.add_argument("--ab", type=int, default=408); ap.add_argument("--bis", type=int, default=1173)
    ap.add_argument("--ruhe", type=float, default=6.0)
    a = ap.parse_args(argv)
    g = gpu_ordner()
    if not g: print("Kein GPU-Takt gefunden (kein Jetson?)."); return 1
    if hoeren is None:
        if os.geteuid() != 0: print("Bitte mit sudo starten: sudo python3 takt_messen.py"); return 1
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import sprachbefehl_test as hoer
        hoeren = lambda pcm: hoer._anfrage(pcm, "de", still=True)
    pcm, woher = (pcm, "übergeben") if pcm else satz_laden()
    if not pcm: print("Keinen gesprochenen Satz gefunden (/opt/momo/modelle/momo_de_ref_v3.wav fehlt)."); return 1
    vorher = _lies(g + "/max_freq", int)
    stufen = takte(g, a.ab, a.bis)
    print(f"Satz: {woher} ({len(pcm) / 32000:.1f} s); Takte: {stufen}; je Takt {a.laeufe} Läufe. Bitte nicht mit Momo reden.", flush=True)
    try:
        try: hoeren(pcm)                                             # ein Lauf zum Aufwärmen, zählt nicht
        except OSError as e:                                         # Whisper läuft nur, solange Momo an ist
            print(f"Whisper antwortet nicht ({type(e).__name__}): Momo ist aus oder startet noch. Erst einschalten, warten bis er zuhört, dann noch einmal.")
            return 1
        zeilen = []
        for mhz in stufen:
            e = messen(g, mhz, pcm, hoeren, a.laeufe, a.ruhe, setzen); zeilen.append(e)
            print(f"  {mhz} MHz: {e['s']:.2f} s", flush=True)
    finally:
        if os.path.exists("/opt/momo/takt_setzen.sh") and os.path.exists("/opt/momo/gpu_max_mhz"): subprocess.run(["sh", "/opt/momo/takt_setzen.sh"])
        elif vorher: setzen(g, vorher // 1000000)
        print(f"GPU-Grenze wieder {(_lies(g + '/max_freq', int) or 0) // 1000000} MHz")
    print("\n" + tabelle(zeilen)); print("\nDiese Tabelle für die Fehlersuche aufheben.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
