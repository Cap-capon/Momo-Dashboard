#!/usr/bin/env python3
"""test_gesicht_erstes_mal.py – erstes Aufspielen des Gesichts ohne Gerät: Anschluss-Erkennung, Schutz vor falschen Geräten, Ablauf.
Aufruf: python3 tests/test_gesicht_erstes_mal.py"""
import contextlib, io, os, sys, tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HIER, ".."))
import gesicht_erstes_mal as M

M.time.sleep = lambda s: None
STICK, DISPLAY, FREMD = ("/dev/ttyUSB0", "1-2.2"), ("/dev/ttyUSB1", "1-3"), ("/dev/ttyUSB2", "1-4")
GUT = ("ESP32-S3", "16MB")
fehler = 0


def check(name, ok, mehr=""):
    global fehler
    print(("✓ " if ok else "✗ ") + name + ("" if ok else f"   {mehr}")); fehler += not ok


def lauf(vorher, danach, chip=GUT, fehler_verbinden=None, fehler_schreiben=None, pongs=((False, None), (True, "3.6.0")), eingabe="", port=None, laeuft=False):
    """→ (Rückgabe oder Abbruch-Text, was am Anschluss geschah)"""
    folge, pong, rufe = [vorher], list(pongs), []
    def lesen(): return folge.pop(0) if folge else danach
    def einmal(p, datei, baud):
        rufe.append((p, "verbinden", baud))
        if fehler_verbinden: raise RuntimeError(fehler_verbinden)
        M.chip_pruefen(*chip, p)
        rufe.append((p, "schreiben", baud))
        if fehler_schreiben: raise RuntimeError(fehler_schreiben)
    alt = (M.anschluesse, M.version_usb, M.einmal_aufspielen, M.momo_laeuft, M.warte_auf_neu.__defaults__, M.abbild)
    M.anschluesse, M.einmal_aufspielen, M.momo_laeuft = lesen, einmal, lambda: laeuft
    M.version_usb = lambda p, n=4: pong.pop(0); M.abbild = lambda *a: ("x_ab_0x0.bin", "3.6.0")
    M.warte_auf_neu.__defaults__ = (0.05, lesen)
    try:
        with contextlib.redirect_stdout(io.StringIO()): r = M.ablauf(port, frage=lambda t: eingabe)
    except M.Abbruch as e: r = str(e)
    finally: M.anschluesse, M.version_usb, M.einmal_aufspielen, M.momo_laeuft, M.warte_auf_neu.__defaults__, M.abbild = alt
    return r, rufe


def geschrieben(rufe): return [r[0] for r in rufe if r[1] == "schreiben"]


r, w = lauf({STICK}, {STICK, DISPLAY})
check("Fabrikneues Display neben dem Stick: beschrieben wird nur der neu dazugekommene Anschluss", r == 0 and geschrieben(w) == [DISPLAY[0]], (r, w))
r, w = lauf({STICK}, {STICK})
check("Nichts Neues eingesteckt (Ladekabel): Abbruch, nichts geschrieben", "Ladekabel" in str(r) and w == [], (r, w))
r, w = lauf(set(), {DISPLAY, FREMD})
check("Zwei Geräte gleichzeitig: Abbruch, nichts geschrieben", "mehrere" in str(r) and w == [], (r, w))
r, w = lauf(set(), {FREMD}, chip=("ESP32", None))
check("Anderer Chip: Abbruch, nichts geschrieben", "anderer Chip" in str(r) and not geschrieben(w), (r, w))
r, w = lauf(set(), {FREMD}, chip=("ESP32-S3", "4MB"))
check("ESP32-S3 mit 4 MB (nicht das Display): Abbruch, nichts geschrieben", "4MB" in str(r) and not geschrieben(w), (r, w))
r, w = lauf(set(), {FREMD}, chip=("ESP32-S3", None))
check("Speichergröße unbekannt: Abbruch, nichts geschrieben", "nicht das Display" in str(r) and not geschrieben(w), (r, w))
r, w = lauf(set(), {DISPLAY}, fehler_verbinden="Failed to connect")
check("Keine Antwort: Abbruch mit BOOT/RESET-Hilfe, nichts geschrieben", "BOOT" in str(r) and not geschrieben(w), (r, w))
r, w = lauf(set(), {DISPLAY}, pongs=((True, "3.6.0"),))
check("Momos Gesicht ist schon drauf: nichts zu tun", r == 0 and w == [], (r, w))
r, w = lauf(set(), {DISPLAY}, fehler_schreiben="MD5 mismatch")
check("Schreiben scheitert: zweiter Versuch langsamer, dann Abbruch mit Hilfe", "nicht geklappt" in str(r) and [x[2] for x in w if x[1] == "schreiben"] == [460800, 115200], (r, w))
r, w = lauf(set(), {DISPLAY}, pongs=((False, None), (False, None)))
check("Aufgespielt, meldet sich aber nicht: wird nicht als fertig gemeldet", "meldet" in str(r), r)
r, w = lauf(set(), {DISPLAY}, eingabe="s")
check("Überspringen: Rückgabe 2, nichts geschrieben", r == 2 and w == [], (r, w))
r, w = lauf(set(), {DISPLAY}, laeuft=True)
check("Momo läuft: Abbruch, nichts angefasst", "systemctl stop momo" in str(r) and w == [], (r, w))
r, w = lauf(set(), set(), port="/dev/ttyUSB7", chip=("ESP32-S3", "4MB"))
check("Fester Anschluss: der Chip wird trotzdem geprüft", "4MB" in str(r) and not geschrieben(w), (r, w))

d = tempfile.mkdtemp()
def bin_(name, inhalt): open(os.path.join(d, name), "wb").write(inhalt)
def gib():
    try: return M.abbild(d)
    except M.Abbruch as e: return str(e)
check("Kein Abbild im Ordner: Abbruch", "liegt kein" in gib())
gut = lambda v: b"\xe9" + b"\0" * 0xFFFF + b"\xe9" + v
bin_("momo_gesicht_3.6.0_ab_0x0.bin", gut(b"3.6.0")); bin_("momo_gesicht_3.10.0_ab_0x0.bin", gut(b"3.10.0")); bin_("momo_gesicht_9.0.0_app.bin", b"\xe9")
check("Die höchste Version zählt, die App-Datei nicht", gib()[1] == "3.10.0", gib())
bin_("momo_gesicht_4.0.0_ab_0x0.bin", b"<html>404")
check("Beschädigte Datei: Abbruch", "beschädigt" in gib(), gib())
if os.path.isdir(M.ORDNER) and any(n.endswith("_ab_0x0.bin") for n in os.listdir(M.ORDNER)): check("Das mitgelieferte Abbild ist lesbar", bool(M.abbild()[0]))

print("alles gut" if not fehler else f"{fehler} Fehler"); sys.exit(bool(fehler))
