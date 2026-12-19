#!/usr/bin/env python3
"""kamera_live.py – zeigt live, was Momos Kamera sieht: im Browser am Mac über Tailscale.

Aufruf auf dem Jetson:  python3 ~/inbetriebnahme/kamera_live.py            (Strg+C beendet)
                        python3 kamera_live.py --groesse 1920x1080 --port 8080 --geraet /dev/video0
Am Mac im Browser:      http://momo.local:8080        (Tailscale-IP von momo)

Ohne OpenCV und ohne ffmpeg: v4l2-ctl liefert die MJPG-Bilder der Kamera direkt, das Skript reicht sie als
MJPEG-Strom weiter. Braucht nur v4l-utils (sudo apt install -y v4l-utils).
Erreichbar nur über Tailscale (ufw lässt im Heimnetz nur SSH durch). Es wird nichts gespeichert.
"""
import argparse, os, socket, struct, subprocess, threading, time
import anmeldung                 # Benutzer momo + SSH-Passwort (PAM), ohne Anmeldung kein Bild
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LETZTES = {"bild": None, "nr": 0, "t": 0.0}
NEU = threading.Condition()
# Latenz des Stroms: Bisher ging jedes Bild der Kamera (30/s, je rund 150 kB)
# in den Strom. Reichte die Leitung nicht, stauten sich die Bilder in den Puffern des Netzes; der Browser zeigte Sekunden alte Bilder
# (Simulation sim_kamera: 8 Mbit/s → 3,9 s, 20 Mbit/s → 1,6 s). Jetzt geht ein Bild erst raus, wenn das vorige fast angekommen ist
# (höchstens STROM_UNTERWEGS Bytes noch nicht bestätigt), und dann immer das neueste; höchstens STROM_FPS Bilder je Sekunde.
STROM_FPS = float(os.environ.get("MOMO_STROM_FPS", "15"))       # MESSEN
STROM_UNTERWEGS = 64 * 1024                                     # MESSEN
STROM_WARTEN_S = 3.0                                            # länger nichts bestätigt: Verbindung gilt als tot


def unterwegs(sock):
    """Bytes, die der Gegenseite noch nicht bestätigt sind (Linux: SIOCOUTQ). Anderes System oder Fehler: 0 (dann nur STROM_FPS)."""
    try:
        import fcntl, termios
        return struct.unpack("i", fcntl.ioctl(sock.fileno(), termios.TIOCOUTQ, b"\0\0\0\0"))[0]
    except Exception:
        return 0

SEITE = b"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo Kamera</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{margin:0;background:#111;color:#ddd;font:14px system-ui;text-align:center}
img{max-width:100%;max-height:92vh;display:block;margin:0 auto}p{margin:8px}</style></head>
<body><img src="/strom" alt="Kamera"><p>Momo Kamera live &middot; <a href="/bild.jpg" style="color:#9cf">Einzelbild</a></p></body></html>"""


# Belichtung nachführen.
BELICHTUNG_AN = os.environ.get("MOMO_BELICHTUNG", "1") == "1"
HELL_UNTER, HELL_UEBER = 70.0, 140.0
BILD_HELL_GENUG, BILD_ZU_HELL, BILD_ZU_DUNKEL = 115.0, 150.0, 55.0
GAIN_SCHRITT, GAIN_MAX, BELICHTUNG_TAKT = 10, int(os.environ.get("MOMO_GAIN_MAX", "50")), 3.0
SAETTIGUNG, SAETTIGUNG_MAX = 64, 110
REGLER = {"geraet": None, "gain": None, "t": 0.0, "fehler": 0}


def gain_stufe(hell, gain, bild=None):
    """Nächster Wert der Verstärkung. hell: Helligkeit des Gesichts (0–255) oder None; bild: Helligkeit des ganzen Bildes.
    Ohne bild gilt hell für beides."""
    if bild is None: bild = hell
    if hell is None:                                   # kein Gesicht: nur bei klar zu hellem oder klar zu dunklem Bild ändern
        if bild > BILD_ZU_HELL: return max(0, gain - GAIN_SCHRITT)
        if bild < BILD_ZU_DUNKEL: return min(GAIN_MAX, gain + GAIN_SCHRITT)
        return min(gain, GAIN_MAX)
    if hell < HELL_UNTER and bild < BILD_HELL_GENUG: return min(GAIN_MAX, gain + GAIN_SCHRITT)
    if hell > HELL_UEBER or bild > BILD_ZU_HELL + 30: return max(0, gain - GAIN_SCHRITT)
    return min(gain, GAIN_MAX)


def saettigung_fuer(gain):
    """Farbsättigung der Kamera passend zur Verstärkung (mehr Verstärkung = blassere Farben)."""
    return int(round(SAETTIGUNG + (SAETTIGUNG_MAX - SAETTIGUNG) * min(gain, GAIN_MAX) / max(1, GAIN_MAX)))


def _regler(geraet, name, wert=None):
    """Regler der Kamera lesen (wert None) oder setzen. → Zahl oder None."""
    if wert is None:
        r = subprocess.run(["v4l2-ctl", "-d", geraet, "-C", name], capture_output=True, text=True, timeout=3)
        return int(r.stdout.split(":")[-1]) if r.returncode == 0 and ":" in r.stdout else None
    r = subprocess.run(["v4l2-ctl", "-d", geraet, "-c", f"{name}={int(wert)}"], capture_output=True, text=True, timeout=3)
    return int(wert) if r.returncode == 0 else None


def belichtung_takt(hell, jetzt=None, regler=_regler, bild=None):
    """Von der Seh-Schleife je Bild gerufen: hell = Helligkeit des Gesichts (None ohne Gesicht), bild = Helligkeit des ganzen Bildes.
    → neuer gain, wenn geändert, sonst None."""
    jetzt = time.time() if jetzt is None else jetzt
    if not BELICHTUNG_AN or (hell is None and bild is None) or not REGLER["geraet"] or REGLER["fehler"] >= 3 or jetzt - REGLER["t"] < BELICHTUNG_TAKT: return None
    REGLER["t"] = jetzt
    try:
        if REGLER["gain"] is None:
            REGLER["gain"] = regler(REGLER["geraet"], "gain")
            if REGLER["gain"] is None:
                REGLER["fehler"] = 3; print("  Kamera: Verstärkung (gain) nicht lesbar, Belichtung bleibt bei der Automatik der Kamera", flush=True); return None
        neu = gain_stufe(hell, REGLER["gain"], bild)
        if neu == REGLER["gain"]: return None
        if regler(REGLER["geraet"], "gain", neu) is None:
            REGLER["fehler"] += 1; return None
        hoch = neu > REGLER["gain"]; REGLER["gain"] = neu
        regler(REGLER["geraet"], "saturation", saettigung_fuer(neu))          # Fehler hier zählt nicht: nicht jede Kamera hat den Regler
        if neu in (0, GAIN_MAX) or neu % 30 == 0:
            print(f"  Kamera: {'dunkel' if hoch else 'hell'} (Gesicht {'–' if hell is None else format(hell, '.0f')}, Bild {'–' if bild is None else format(bild, '.0f')}), "
                  f"Verstärkung jetzt {neu} von {GAIN_MAX}, Farbsättigung {saettigung_fuer(neu)}", flush=True)
        return neu
    except Exception as e:
        REGLER["fehler"] += 1; print("  Kamera: Belichtung nachführen:", repr(e)[:80], flush=True); return None


def lesen(geraet, b, h):
    REGLER["geraet"] = geraet
    cmd = ["v4l2-ctl", "-d", geraet, f"--set-fmt-video=width={b},height={h},pixelformat=MJPG",
           "--stream-mmap", "--stream-to=-"]
    while True:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        puffer = b""
        while True:
            d = p.stdout.read(65536)
            if not d:
                break
            puffer += d
            while True:
                a = puffer.find(b"\xff\xd8")
                e = puffer.find(b"\xff\xd9", a + 2) if a >= 0 else -1
                if a < 0 or e < 0:
                    if a > 0: puffer = puffer[a:]
                    break
                with NEU:
                    LETZTES.update(bild=puffer[a:e + 2], nr=LETZTES["nr"] + 1, t=time.time())
                    NEU.notify_all()
                puffer = puffer[e + 2:]
        p.wait()
        print("Kamera-Strom abgebrochen, neuer Versuch in 2 s …")
        time.sleep(2)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        anmeldung.behandeln(self) or self.send_error(404)

    def do_GET(self):
        if anmeldung.behandeln(self):
            return
        if self.path == "/":
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
            self.wfile.write(SEITE)
        elif self.path == "/bild.jpg":
            with NEU:
                NEU.wait_for(lambda: LETZTES["bild"] is not None, timeout=5)
                bild = LETZTES["bild"]
            if not bild:
                self.send_error(503, "kein Bild von der Kamera"); return
            self.send_response(200); self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(bild))); self.end_headers(); self.wfile.write(bild)
        elif self.path == "/strom":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=momo")
            self.send_header("Cache-Control", "no-cache"); self.end_headers()
            try: self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError: pass
            nr, letzt = -1, 0.0
            try:
                while True:
                    t_ = time.monotonic()                   # warten, bis das vorige Bild (fast) angekommen ist
                    while unterwegs(self.connection) > STROM_UNTERWEGS:
                        if time.monotonic() - t_ > STROM_WARTEN_S: return
                        time.sleep(0.01)
                    pause = letzt + 1.0 / STROM_FPS - time.monotonic()
                    if pause > 0: time.sleep(pause)
                    with NEU:
                        NEU.wait_for(lambda: LETZTES["nr"] != nr, timeout=5)
                        bild, nr = LETZTES["bild"], LETZTES["nr"]
                    if bild is None:
                        continue
                    letzt = time.monotonic()
                    self.wfile.write(b"--momo\r\nContent-Type: image/jpeg\r\nContent-Length: " +
                                     str(len(bild)).encode() + b"\r\n\r\n" + bild + b"\r\n")
            except (BrokenPipeError, ConnectionResetError):
                pass
        else:
            self.send_error(404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--geraet", default="/dev/video0")
    ap.add_argument("--groesse", default="1280x720")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args()
    b, h = a.groesse.lower().split("x")
    threading.Thread(target=lesen, args=(a.geraet, b, h), daemon=True).start()
    t0 = time.time()
    while LETZTES["bild"] is None and time.time() - t0 < 8:
        time.sleep(0.2)
    if LETZTES["bild"] is None:
        print(f"Noch kein Bild von {a.geraet}. Prüfen: v4l2-ctl -d {a.geraet} --list-formats-ext")
    else:
        print(f"Kamera läuft ({len(LETZTES['bild']) // 1024} kB je Bild).")
    try:
        ip = subprocess.run(["tailscale", "ip", "-4"], capture_output=True, text=True).stdout.split()[0]
    except Exception:
        ip = "<tailscale-ip>"
    print(f"Am Mac im Browser öffnen:  http://{ip}:{a.port}     (Strg+C beendet)")
    ThreadingHTTPServer(("0.0.0.0", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
