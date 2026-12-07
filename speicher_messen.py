#!/usr/bin/env python3
"""speicher_messen.py – wie viel Arbeitsspeicher die Stimme wirklich belegt, Schritt für Schritt.

Anlass: Im Dienst belegte die schnelle Stimme (faster-qwen3-tts) ≈ 4,3 GB (frei 6067 → 1697 MB), obwohl ihre Gewichte
nach int8 ≈ 1,4 GB sind. Am 10.11. passte die langsame Stimme (qwen-tts) neben Qwen3-4B und Whisper.

Misst nacheinander, jeweils in einem frischen Prozess (nichts bleibt hängen):
  1 kontext            nur PyTorch + CUDA + cuBLAS (Grundlast jedes PyTorch-Prozesses)
  2 langsam            qwen-tts, ein Satz
  3 schnell            faster-qwen3-tts mit CUDA-Graphen, ein Satz (so läuft Momo)
  4 schnell_ohne_exp   wie 3, aber ohne expandable_segments
Je Schritt: belegter Speicher gegenüber vorher (MemAvailable), Spitze während des Ladens, PyTorch belegt/reserviert,
Rechenzeit je Satz (RTF < 1 = schneller als gesprochen).

Aufruf (Momo vorher anhalten, dauert etwa 3 Minuten, kein Ton):
  sudo systemctl stop momo; /opt/momo/venv/bin/python /opt/momo/app/speicher_messen.py; sudo systemctl start momo
"""
import os, re, subprocess, sys, threading, time

HIER = os.path.dirname(os.path.abspath(__file__))
SATZ = "Hallo, ich bin Momo. Schön, dass du da bist, ich habe dich schon vermisst."
VARIANTEN = [
    ("kontext", "PyTorch + CUDA + cuBLAS", {}),
    ("langsam", "langsame Stimme (qwen-tts)", {}),
    ("schnell", "schnelle Stimme (CUDA-Graphen)", {}),
    ("schnell_ohne_exp", "schnell, ohne expandable_segments", {"PYTORCH_CUDA_ALLOC_CONF": ""}),
]


def frei():
    try:
        return next(int(z.split()[1]) // 1024 for z in open("/proc/meminfo") if z.startswith("MemAvailable"))
    except (OSError, StopIteration):
        return -1


def kind(art):
    """Läuft im eigenen Prozess; druckt Zeilen „  Speicher <Schritt> frei N MB …“ (aus stimme.py) und „ERGEBNIS …“."""
    sys.path.insert(0, HIER)
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")   # wie gespraech.py
    if os.environ.get("PYTORCH_CUDA_ALLOC_CONF") == "":
        del os.environ["PYTORCH_CUDA_ALLOC_CONF"]
    import stimme
    if art == "kontext":
        s0 = stimme.speicher_stand()
        print(f"  Speicher vor dem Laden       frei {s0['frei']:5d} MB", flush=True)
        import torch
        torch.zeros(1, device="cuda")
        print(f"  Speicher CUDA-Kontext        frei {stimme.speicher_stand(torch)['frei']:5d} MB", flush=True)
        a = torch.ones(64, 64, device="cuda", dtype=torch.bfloat16); (a @ a).sum().item()
        print(f"  Speicher CUDA + cuBLAS       frei {stimme.speicher_stand(torch)['frei']:5d} MB", flush=True)
        x = torch.ones(1, 64, 2400, device="cuda", dtype=torch.bfloat16)
        torch.nn.functional.conv1d(x, torch.ones(64, 64, 7, device="cuda", dtype=torch.bfloat16)).sum().item()
        print(f"  Speicher + cuDNN (conv1d)    frei {stimme.speicher_stand(torch)['frei']:5d} MB", flush=True)
        return
    s = stimme.Stimme(langsam=(art == "langsam"))
    t = time.monotonic(); x = s.ganz(SATZ); dt = time.monotonic() - t
    s._mess("nach einem Satz")
    s.aufraeumen("Satz, aufgeräumt")
    print(f"ERGEBNIS rtf={dt / max(0.1, len(x) / s.sr):.2f} audio={len(x) / s.sr:.1f}", flush=True)


def messen(art, name, env):
    subprocess.run(["sudo", "-n", "/usr/local/bin/momo-cache-frei"], capture_output=True, timeout=60)
    time.sleep(2)
    basis = frei()
    tiefst = [basis]
    laeuft = [True]

    def wache():
        while laeuft[0]:
            tiefst[0] = min(tiefst[0], frei()); time.sleep(0.2)
    threading.Thread(target=wache, daemon=True).start()
    umgebung = dict(os.environ, **env, MOMO_LAUT="1")        # MOMO_LAUT: nichts einmessen
    t = time.monotonic()
    try:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--kind", art], env=umgebung,
                           capture_output=True, text=True, timeout=600)
        aus = r.stdout + r.stderr
    except subprocess.TimeoutExpired as e:
        aus = (e.stdout or b"").decode(errors="replace") + "\nZEITÜBERSCHREITUNG"
    laeuft[0] = False
    schritte = []
    for z in aus.splitlines():
        m = re.match(r"\s*Speicher (.+?)\s+frei\s+(-?\d+) MB(.*)", z)
        if m:
            pt = re.search(r"PyTorch belegt\s+(\d+) / reserviert\s+(\d+)", m.group(3))
            schritte.append((m.group(1).strip(), basis - int(m.group(2)), pt.groups() if pt else None))
    erg = re.search(r"ERGEBNIS rtf=([\d.]+) audio=([\d.]+)", aus)
    fehler = [z for z in aus.splitlines() if re.search(r"Error|Traceback|ZEITÜBERSCHREITUNG|out of memory", z)]
    print(f"\n{name}  ({time.monotonic() - t:.0f} s, frei vorher {basis} MB)")
    for schritt, belegt, pt in schritte:
        zusatz = f"   PyTorch belegt {pt[0]:>5} / reserviert {pt[1]:>5} MB" if pt else ""
        print(f"   {schritt:<22} belegt {belegt:5d} MB{zusatz}")
    print(f"   {'Spitze beim Laden':<22} belegt {basis - tiefst[0]:5d} MB")
    if erg: print(f"   Satz: {erg.group(2)} s Sprache, RTF {erg.group(1)} (< 1 = schneller als gesprochen)")
    for z in fehler[-3:]: print("   !!", z.strip()[:200])
    return {"variante": art, "basis": basis, "spitze": basis - tiefst[0],
            "schritte": {s: b for s, b, _ in schritte}, "rtf": float(erg.group(1)) if erg else None}


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--kind":
        return kind(sys.argv[2])
    laufend = subprocess.run(["pgrep", "-fa", "gespraech.py|llama-server|whisper-server|stimme_test"],
                             capture_output=True, text=True).stdout.strip()
    if laufend:
        sys.exit("Erst Momo anhalten (sudo systemctl stop momo), es läuft noch:\n" + laufend)
    print("Speicher der Stimme messen – vier Durchläufe, je ein frischer Prozess, kein Ton (etwa 3 Minuten)")
    alle = [messen(*v) for v in VARIANTEN]
    import json
    try:
        with open("/opt/momo/speicher_stimme.json", "w") as f:
            json.dump({"zeit": time.strftime("%Y-%m-%d %H:%M"), "ergebnisse": alle}, f, ensure_ascii=False, indent=1)
        print("\nGespeichert: /opt/momo/speicher_stimme.json  – alles ab „Speicher der Stimme messen“ für die Fehlersuche aufheben.")
    except OSError as e:
        print("\nNicht gespeichert:", e, " – Ausgabe für die Fehlersuche aufheben.")


if __name__ == "__main__":
    main()
