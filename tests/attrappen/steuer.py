"""Gemeinsamer Zustand der Attrappen: Zeitleiste (Log), was die Kamera zeigt, was Momo hört, Touch-Meldungen."""
import queue, threading, time
T0 = time.monotonic()
LOG = []
_l = threading.Lock()
BILD = {"art": "leer"}                 # leer | bewegung | fremd | steffen2
HOEREN = queue.Queue()                 # Sätze, die Momo „hört“ (None beendet)
SERIELL_EIN = queue.Queue()            # Zeilen, die das Gesicht an den Jetson schickt (touch, ready)


def log(*a):
    with _l: LOG.append([round(time.monotonic() - T0, 2)] + [str(x) for x in a])


def warte_auf(bedingung, timeout):
    t = time.monotonic()
    while time.monotonic() - t < timeout:
        if bedingung(): return True
        time.sleep(0.05)
    return False


def finde(*teile, ab=0.0):
    with _l:
        return [e for e in LOG if e[0] >= ab and all(any(t in f for f in e[1:]) for t in teile)]
