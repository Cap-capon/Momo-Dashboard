"""Attrappe für Mikrofon, Whisper und Gesicht (serielle Leitung)."""
import json, re, time
import steuer
UNSINN = re.compile(r"^\s*$")
STILLE_ENDE = 0.6
LETZTE = {}


def ports(): return "/dev/gesicht", "/dev/antennen"


class _Seriell:
    def write(self, b):
        for z in b.decode().splitlines():
            d = json.loads(z)
            if d["t"] in ("face", "say_end"): steuer.log("display", d["t"], d.get("expr", ""))
            elif d["t"] == "gaze": steuer.log("gaze", d["x"], d["y"])
    def read(self, n):
        try: return (steuer.SERIELL_EIN.get_nowait() + "\n").encode()
        except Exception: return b""


class Gesicht:
    def __init__(self, port):
        self.s = _Seriell(); self.zuletzt = ""; self.t = 0.0
        print("  Gesicht antwortet (Attrappe)")
    def zeige(self, ausdruck, fade=250, immer=False):
        if immer or ausdruck != self.zuletzt or time.time() - self.t > 20:
            self.s.write((json.dumps({"t": "face", "expr": ausdruck, "fade": fade}) + "\n").encode())
            self.zuletzt, self.t = ausdruck, time.time()


def respeaker_karte(): return "Lite"
def whisper_starten(): print("whisper-server (Attrappe) bereit"); return None


def saetze(karte, schwelle, stumm=None):
    while True:
        s = steuer.HOEREN.get()
        if s is None: raise KeyboardInterrupt
        steuer.log("mensch sagt", s)
        yield "start", None
        time.sleep(0.3)
        yield "satz", s.encode()


def erkennen(pcm, sprache=None): time.sleep(0.2); return pcm.decode()
def norm(t): return t.lower()
def antennen_wackeln(port, runden=3): pass


# Spracheingabe aus der Live-Ansicht (gespraech.vom_handy): ffmpeg läuft echt, Whisper ist diese Attrappe
import re as _re
RUF = _re.compile(r"\bMomo\b")
def _anfrage(pcm, sprache, still=False): return "Momo, wie spät ist es?" if len(pcm) >= 16000 else ""
