#!/usr/bin/env python3
"""gesicht_fw.py – Firmware des Gesichts (CrowPanel) beim Start von Momo aufspielen, wenn im Programmordner eine neuere liegt.

Firmware 3.5.0, 06_dev_handoff/05_Schnittstellen_Protokoll.md Abschnitt 2) braucht den Port, den sonst Momo belegt. Darum läuft
das Update hier, beim Start des Programms, bevor Momo den Port öffnet: `./momo_update.sh` bringt die Datei mit, kein Passwort,
kein Kopf öffnen.

Ablauf: Liegt in gesicht_firmware/ eine Datei momo_gesicht_<Version>_app.bin und meldet das Display eine ältere Version (oder
keine: vor 3.6.0 nennt pong keine Version), wird sie aufgespielt. Das Display startet neu; läuft die neue Firmware 15 s sauber,
gilt sie, sonst startet der Bootloader wieder die alte (Rücksprung-Schutz in gesicht.h). Je Version höchstens VERSUCHE_MAX
Versuche (Merkdatei), damit ein Display, das die neue Firmware nicht annimmt, Momo nicht bei jedem Start aufhält.
Die Datei entsteht am Mac: bash 09_code/gesicht/flash_mac.sh bauen. Abschalten: MOMO_GESICHT_FW=0.
"""
import glob, hashlib, json, os, re, time

HIER = os.path.dirname(os.path.abspath(__file__))
ORDNER = os.path.join(HIER, "gesicht_firmware")
MERK = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "gesicht_firmware.json")
VERSUCHE_MAX = 2
AN = os.environ.get("MOMO_GESICHT_FW", "1") != "0"


def zahl(version):
    """„3.6.0“ → (3, 6, 0); None oder Unlesbares → None."""
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(int(x) for x in m.groups()) if m else None


def neueste(ordner=None):
    """Die Firmware-Datei mit der höchsten Version im Ordner. → (Pfad, „3.6.0“) oder (None, None)."""
    best = (None, None)
    for p in glob.glob(os.path.join(ordner or ORDNER, "momo_gesicht_*_app.bin")):
        m = re.search(r"momo_gesicht_(\d+\.\d+\.\d+)_app\.bin$", p)
        if m and (best[1] is None or zahl(m.group(1)) > zahl(best[1])): best = (p, m.group(1))
    return best


def noetig(ist, soll, merk):
    """Soll aufgespielt werden? ist: Version am Display (None: älter als 3.6.0), soll: Version der Datei, merk: Inhalt der Merkdatei.
    → (ja/nein, Grund)."""
    if not zahl(soll): return False, "keine Firmware-Datei"
    if zahl(ist) and zahl(ist) >= zahl(soll): return False, f"Display hat {ist}"
    if merk.get("version") == soll and merk.get("versuche", 0) >= VERSUCHE_MAX:
        return False, f"{soll} wurde schon {merk['versuche']}-mal aufgespielt, das Display meldet weiter {ist or 'eine ältere Version'}: kein weiterer Versuch"
    return True, f"Display hat {ist or 'eine Version vor 3.6.0'}, Datei ist {soll}"


class Leitung:
    """Zeilen und Blöcke über die serielle Leitung (pyserial-Objekt mit timeout=0)."""
    def __init__(self, s): self.s, self.puf = s, b""

    def zeile(self, timeout):
        ende = time.monotonic() + timeout
        while time.monotonic() < ende:
            if b"\n" in self.puf:
                z, self.puf = self.puf.split(b"\n", 1)
                return z.decode(errors="replace").strip()
            d = self.s.read(4096)
            if d: self.puf += d
            else: time.sleep(0.002)
        return None

    def warte(self, typ, timeout):
        """Wartet auf eine JSON-Zeile mit t == typ. → dict, None (Zeit um) oder {"t": "ota_err", …}."""
        ende = time.monotonic() + timeout
        while time.monotonic() < ende:
            z = self.zeile(ende - time.monotonic())
            if z is None: break
            if not z.startswith("{"): continue
            try: j = json.loads(z)
            except ValueError: continue
            if j.get("t") in (typ, "ota_err"): return j
        return None

    def version(self, versuche=8):
        """ping → (antwortet, Version oder None)."""
        for _ in range(versuche):
            self.s.write(b'{"t":"ping"}\n')
            j = self.warte("pong", 1.0)
            if j and j.get("t") == "pong": return True, j.get("fw")
        return False, None


def aufspielen(L, daten, melde=lambda t: None):
    """Die App-Datei über die Leitung schicken (Protokoll wie 09_code/gesicht/ota_update.py). → (ok, Text)."""
    if daten[:1] != b"\xe9": return False, "keine ESP32-App-Datei (erstes Byte nicht 0xE9)"
    L.s.write((json.dumps({"t": "ota", "size": len(daten), "md5": hashlib.md5(daten).hexdigest()}) + "\n").encode())
    ok = L.warte("ota_ok", 10)
    if not ok: return False, "keine Antwort auf ota"
    if ok.get("t") == "ota_err": return False, f"Display lehnt ab: {ok.get('msg')}"
    block, gesendet, t0, gemeldet = int(ok.get("chunk", 1024)), 0, time.monotonic(), -1
    while gesendet < len(daten):
        L.s.write(daten[gesendet:gesendet + block])
        ack = L.warte("ota_ack", 10)
        if not ack: return False, f"keine Bestätigung bei {gesendet} Byte"
        if ack.get("t") == "ota_err": return False, f"Display meldet Fehler: {ack.get('msg')}"
        gesendet = int(ack["n"])
        p = gesendet * 10 // len(daten)
        if p != gemeldet: gemeldet = p; melde(f"{p * 10} %")
    ende = L.warte("ota_done", 30)
    if not ende or ende.get("t") != "ota_done": return False, "Ende nicht bestätigt (MD5 falsch oder Schreibfehler)" + (f": {ende.get('msg')}" if ende else "")
    return True, f"{len(daten)} Byte in {time.monotonic() - t0:.0f} s"


def _merk_lesen():
    try: return json.load(open(MERK, encoding="utf-8"))
    except Exception: return {}


def _merk_schreiben(d):
    try:
        os.makedirs(os.path.dirname(MERK), exist_ok=True)
        json.dump(d, open(MERK, "w", encoding="utf-8"))
    except Exception as e: print("  Gesicht-Firmware: Merkdatei nicht schreibbar:", repr(e)[:80])


def pruefen(port, baud=921600, oeffnen=None, ordner=None):
    """Beim Start aufrufen, bevor Momo den Port öffnet. → Version am Display danach (oder None). Fehler halten den Start nicht auf."""
    datei, soll = neueste(ordner)
    if not (AN and port and datei): return None
    try:
        if oeffnen is None:
            import serial
            oeffnen = lambda: serial.Serial(port, baud, timeout=0)
        s = oeffnen()
    except Exception as e:
        print("  Gesicht-Firmware: Port nicht zu öffnen:", repr(e)[:100]); return None
    try:
        time.sleep(0.3); L = Leitung(s)
        da, ist = L.version()
        if not da:
            print("  Gesicht-Firmware: Display antwortet nicht auf ping, kein Update"); return None
        merk = _merk_lesen()
        ja, grund = noetig(ist, soll, merk)
        if not ja:
            if "kein weiterer Versuch" in grund: print("  Gesicht-Firmware: " + grund)
            return ist
        print(f"  Gesicht-Firmware: {grund}. Spiele {os.path.basename(datei)} auf (Display zeigt den Fortschritt) …", flush=True)
        _merk_schreiben({"version": soll, "versuche": (merk.get("versuche", 0) if merk.get("version") == soll else 0) + 1, "zeit": time.strftime("%d.%m.%Y %H:%M")})
        ok, text = aufspielen(L, open(datei, "rb").read(), lambda t: print(f"    {t}", flush=True))
        if not ok:
            print(f"  Gesicht-Firmware: nicht aufgespielt ({text}); das Display läuft mit der bisherigen weiter", flush=True); return ist
        time.sleep(3.0); L.puf = b""                           # das Display startet neu
        da, neu = L.version(12)
        if da and zahl(neu) and zahl(neu) >= zahl(soll):
            print(f"  Gesicht-Firmware: {neu} läuft ({text}). Nach 15 s sauberem Lauf gilt sie als gut.", flush=True)
        else:
            print(f"  Gesicht-Firmware: aufgespielt ({text}), das Display meldet aber {neu or 'keine Version'}: die alte ist zurück oder es startet noch", flush=True)
        return neu
    except Exception as e:
        print("  Gesicht-Firmware: Fehler:", repr(e)[:120]); return None
    finally:
        try: s.close()
        except Exception: pass
