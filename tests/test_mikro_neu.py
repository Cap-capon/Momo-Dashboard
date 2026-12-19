#!/usr/bin/env python3
"""Mikrofon beim Start belegt oder mittendrin abgerissen: saetze() öffnet es neu. arecord ist hier ein Attrappen-Skript."""
import os, signal, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
t = tempfile.mkdtemp(); z = os.path.join(t, "n")
with open(os.path.join(t, "arecord"), "w") as f:
    f.write(f"""#!{sys.executable}
import os, sys, time
p = {z!r}; n = int(open(p).read()) if os.path.exists(p) else 0; open(p, "w").write(str(n + 1))
weg = int(os.environ["BELEGT"])
if n < weg: sys.stderr.write("arecord: audio open error: Device or resource busy\\n"); sys.exit(1)
while True: sys.stdout.buffer.write(bytes(4096)); sys.stdout.buffer.flush(); time.sleep(0.01)
""")
os.chmod(f.name, 0o755); os.environ["PATH"] = t + ":" + os.environ["PATH"]
import sprachbefehl_test as H
H.MIKRO_PAUSE_S = 0.05; schlecht = 0
def lauf(belegt, versuche, s):
    if os.path.exists(z): os.remove(z)
    os.environ["BELEGT"] = str(belegt); H.MIKRO_VERSUCHE = versuche; ende = threading.Event()
    def f():
        try:
            for _ in H.saetze("Lite", -30.0): pass
        except Exception as e: print("   ", repr(e)[:120])
        ende.set()
    threading.Thread(target=f, daemon=True).start(); time.sleep(s)
    return ende.is_set(), int(open(z).read())
def check(n, ok, x):
    global schlecht; schlecht += not ok; print("  ok   " if ok else "  ✗    ", n, "" if ok else x, flush=True)
r = lauf(3, 60, 2.0); check("dreimal belegt: danach hört er weiter, die Schleife endet nicht", r == (False, 4), r)
os.remove(z); os.environ["BELEGT"] = "0"; H.MIKRO_VERSUCHE = 60
import subprocess
echt, proz = subprocess.Popen, []
H.subprocess.Popen = lambda *a, **w: proz.append(echt(*a, **w)) or proz[-1]
class Schluss(Exception): pass
def schluss(*_): raise Schluss                         # beendet die Schleife von außen, wie Strg+C
signal.signal(signal.SIGALRM, schluss); signal.alarm(2)
try:
    for _ in H.saetze("Lite", -30.0): pass
except Schluss: pass
time.sleep(0.6); check("Schleife zu Ende: Mikrofon wird nicht wieder geöffnet", len(proz) == 1 and proz[0].poll() is not None, (len(proz), proz and proz[0].poll()))
H.subprocess.Popen = echt
r = lauf(999, 4, 2.5); check("dauerhaft weg: gibt nach den Versuchen auf", r == (True, 5), r)
print("ALLES GRÜN" if not schlecht else f"{schlecht} FEHLER", flush=True); os._exit(bool(schlecht))
