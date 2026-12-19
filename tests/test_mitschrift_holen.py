#!/usr/bin/env python3
"""Mitschriften vom Rückenmark zum Jetson: echter vital.py-Dienst in einem eigenen Prozess (Pi), abgeholt wie auf dem Jetson.
Aufruf: python3 09_code/inbetriebnahme/tests/test_mitschrift_holen.py"""
import os, socket, subprocess, sys, tempfile, time, urllib.error, urllib.request

IB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, IB)
pi, jetson = tempfile.mkdtemp(), os.path.join(tempfile.mkdtemp(), "mitschriften")
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
os.environ.update(MOMO_RUECKENMARK=f"http://127.0.0.1:{port}", MOMO_MITSCHRIFTEN=jetson)
import vital as V
schlecht = 0
def check(n, ok, x=""):
    global schlecht; schlecht += not ok; print("  ok   " if ok else "  ✗    ", n, "" if ok else x, flush=True)
def schreibe(name, inhalt):
    with open(os.path.join(pi, name), "wb") as f: f.write(inhalt)
def holen(pfad, schluessel):
    try:
        with urllib.request.urlopen(urllib.request.Request(V.RUECKENMARK + pfad, headers={V.KOPF: schluessel}), timeout=3) as r: return r.status
    except urllib.error.HTTPError as e: return e.code

schluessel = os.path.join(pi, "vital_schluessel")
p = subprocess.Popen([sys.executable, os.path.join(IB, "vital.py"), "--dienst", str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     env=dict(os.environ, MOMO_MITSCHRIFTEN=pi, MOMO_VITAL_SCHLUESSEL=schluessel))
try:
    for _ in range(100):
        try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
        except OSError: time.sleep(0.05)
    a, b = "lauf_20261218_190000_001.npz", "lauf_20261218_190100_002.npz"
    inhalt = os.urandom(900_000); schreibe(a, inhalt); schreibe(b, b"zwei"); schreibe(b + ".tmp", b"halb"); schreibe("momo_einstellungen.json", b"{}")
    V._VS[0] = "falsch"; check("ohne richtigen Schlüssel: nichts", V.mitschriften_holen() == 0 and holen("/mitschriften.json", "falsch") == 401 and holen("/mitschriften/" + a, "") == 401)
    V._VS[0] = k = open(schluessel).read().strip()
    check("holt beide fertigen Dateien, sonst nichts", V.mitschriften_holen() == 2 and sorted(os.listdir(jetson)) == [a, b], os.listdir(jetson) if os.path.isdir(jetson) else None)
    check("Inhalt gleich", open(os.path.join(jetson, a), "rb").read() == inhalt)
    check("beim zweiten Mal nichts Neues", V.mitschriften_holen() == 0)
    check("andere Dateien und Pfade gibt er nicht heraus", [holen(x, k) for x in ("/mitschriften/vital_schluessel", "/mitschriften/../vital_schluessel", "/mitschriften/%2e%2e/vital_schluessel", "/mitschriften/")] == [404] * 4)
    check("Vitalwerte gehen weiter", holen("/vital.json", k) == 200)
    V.MITSCHRIFTEN_MAX = 1; schreibe("lauf_20261218_190200_003.npz", b"drei"); V.mitschriften_holen()
    check("alte werden auf dem Jetson gelöscht", os.listdir(jetson) == ["lauf_20261218_190200_003.npz"], os.listdir(jetson))
finally: p.terminate(); p.wait(5)
check("Pi nicht erreichbar: 0, keine Ausnahme", V.mitschriften_holen() == 0)
print("ALLES GRÜN" if not schlecht else f"{schlecht} FEHLER"); sys.exit(bool(schlecht))
