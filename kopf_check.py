#!/usr/bin/env python3
"""kopf_check.py – prüft den ganzen Kopf am Jetson in einem Lauf: System, USB, Gesicht, Antennen, Kamera,
Mikrofon, Lautsprecher, Whisper, Sprachmodell. Am Ende ein Bericht ✓/✗ mit dem nächsten Schritt je Fehler.

Aufruf auf dem Jetson:  cd ~/inbetriebnahme && python3 kopf_check.py
                        python3 kopf_check.py --ohne-fragen     (nichts abfragen, nur messen)
                        python3 kopf_check.py --ohne-gehirn     (Sprachmodell-Test auslassen, spart ~30 s)
Ergebnisse:  ~/momo_check/bericht.txt, kamera.jpg, mikro.wav, ton.wav
             zum Ansehen am Mac: scp -r momo@momo.example.ts.net:~/momo_check <Projekt>/09_code/inbetriebnahme/ergebnisse/

Kabel und Ports: Jetson USB-A 1 → D5 → Kopf-Hub (FE1.1s).
  Hub USB1 D19 Bus-Adapter Antennen (CH343 1a86:55d3, IDs 40/41, 5 V Mini560 an der grünen Klemme, Jumper B)
  Hub USB2 D16 CH340-Stick (1a86:7523) → CrowPanel J12, 921600 Bd, JSON-Zeilen (Firmware 3.5.0: ping → pong)
  Hub USB3 D18 Kamera Svpro (UVC)          Hub USB4 D17 ReSpeaker Lite (USB-Audio) → D20 Lautsprecher
Sicherheit: Antennen nur ±10° um 2048, Drehmoment danach aus. Lautstärke des Testtons −12 dBFS.
Braucht: python3-serial, alsa-utils, ffmpeg; Gruppen dialout und audio.
"""
import argparse, array, glob, json, math, os, re, shutil, subprocess, sys, time, wave

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
AUS = os.path.expanduser("~/momo_check")
MOMO = "/opt/momo"
WHISPER = f"{MOMO}/whisper.cpp/build/bin/whisper-cli"
W_MODELL = f"{MOMO}/modelle/ggml-large-v3-turbo.bin"
LLAMA_DIR = f"{MOMO}/llama.cpp/build/bin"
L_MODELL = f"{MOMO}/modelle/Qwen3-4B-Q4_K_M.gguf"
USB_BEKANNT = {
    "1a40:0101": "Kopf-Hub FE1.1s",
    "1a86:7523": "CH340-Stick → Gesicht",
    "1a86:55d3": "Bus-Adapter Antennen (CH343)",
}
ANT_IDS = (40, 41)

ERG = []          # (Bereich, ok: True/False/None, Text, nächster Schritt)
LOG = []


def p(*a):
    s = " ".join(str(x) for x in a)
    print(s); LOG.append(s)


def kopf(t):
    p(f"\n\033[1;36m=== {t}\033[0m")


def ergebnis(bereich, ok, text, weiter=""):
    zeichen = {True: "\033[32m✓\033[0m", False: "\033[31m✗\033[0m", None: "\033[33m?\033[0m"}[ok]
    p(f"  {zeichen} {text}" + (f"\n      → {weiter}" if weiter and ok is not True else ""))
    ERG.append((bereich, ok, text, weiter))


def sh(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return -1, "Zeitüberschreitung"
    except FileNotFoundError as e:
        return -2, str(e)


def frage(text, fragen):
    if not fragen:
        return None
    try:
        a = input(f"  ▶ {text} [j/n] ").strip().lower()
    except EOFError:
        return None
    return a.startswith("j") or a.startswith("y")


# ------------------------------------------------------------------ 1 System
def system():
    kopf("1 System")
    _, o = sh("sudo -n nvpmodel -q 2>/dev/null || nvpmodel -q")
    m = re.search(r"NV Power Mode:\s*(\S+)", o)
    ergebnis("System", None if not m else True, f"Leistungsmodus: {m.group(1) if m else 'unbekannt'}")
    _, o = sh("findmnt -no SOURCE,FSTYPE /opt/momo")
    ergebnis("System", bool(o.strip()), f"/opt/momo eingehängt: {o.strip() or 'nein'}",
             "Zweite NVMe nicht eingehängt: lsblk; sudo mount -a")
    try:
        fs = [z for z in open("/etc/fstab") if "/opt/momo" in z and not z.lstrip().startswith("#")]
    except OSError:
        fs = []
    nf = any("nofail" in z for z in fs)
    ergebnis("System", nf, "fstab /opt/momo mit nofail" if nf else "fstab /opt/momo ohne nofail",
             "sudo sed -i 's|/opt/momo ext4 noatime|/opt/momo ext4 noatime,nofail,x-systemd.device-timeout=10|' /etc/fstab")
    _, o = sh("df -h --output=avail,target / /opt/momo | tail -n +2")
    p("  Freier Platz:", " | ".join(" ".join(z.split()) for z in o.strip().splitlines()))
    _, o = sh("free -m | awk '/Mem:/{print $2\" MB RAM, frei \"$7\" MB\"} /Swap:/{print \"Swap \"$2\" MB\"}'")
    p("  Speicher:", " / ".join(o.strip().splitlines()))
    _, o = sh("tailscale ip -4")
    ergebnis("System", bool(re.match(r"100\.", o.strip())), f"Tailscale: {o.strip() or 'aus'}", "sudo tailscale up")
    _, o = sh("id -nG")
    g = o.split()
    fehlt = [x for x in ("dialout", "audio") if x not in g]
    ergebnis("System", not fehlt, "Gruppen dialout und audio" if not fehlt else f"Gruppe fehlt: {', '.join(fehlt)}",
             "sudo usermod -aG dialout,audio $USER, dann ab- und neu anmelden")


# ------------------------------------------------------------------ 2 USB
def usb():
    kopf("2 USB (Jetson USB-A 1 → D5 → Kopf-Hub)")
    _, o = sh("lsusb")
    ids = {}
    for z in o.splitlines():
        m = re.search(r"ID ([0-9a-f]{4}:[0-9a-f]{4})\s*(.*)", z)
        if m: ids.setdefault(m.group(1), m.group(2))
    for vp, name in USB_BEKANNT.items():
        ergebnis("USB", vp in ids, f"{name} ({vp})" + ("" if vp in ids else " fehlt"),
                 {"1a40:0101": "D5 steckt? Micro-USB am Hub ganz drin? Datenkabel (nicht Ladekabel)?",
                  "1a86:7523": "CH340-Stick in Hub USB2? LED am Stick an?",
                  "1a86:55d3": "Bus-Adapter in Hub USB1? Gewinkelter Stecker ganz drin?"}[vp])
    andere = {k: v for k, v in ids.items() if k not in USB_BEKANNT and not k.startswith("1d6b:") and not k.startswith("0bda:")}
    for k, v in andere.items():
        p(f"  · {k} {v}")
    _, t = sh("lsusb -t")
    p("  Baum:\n    " + "\n    ".join(t.strip().splitlines()))
    return ids


# ------------------------------------------------------------------ 3 Gesicht
def gesicht(fragen):
    kopf("3 Gesicht (CH340 → CrowPanel J12, 921600 Bd)")
    try:
        import serial
        from serial.tools import list_ports
    except ImportError:
        ergebnis("Gesicht", False, "pyserial fehlt", "sudo apt install -y python3-serial"); return
    port = next((x.device for x in list_ports.comports() if (x.vid, x.pid) == (0x1A86, 0x7523)), None)
    if not port:
        ergebnis("Gesicht", False, "CH340 nicht gefunden", "siehe USB"); return
    try:
        s = serial.Serial(port, 921600, timeout=0.1)
    except Exception as e:
        ergebnis("Gesicht", False, f"{port} lässt sich nicht öffnen: {e}", "Gruppe dialout? Anderes Programm am Port?"); return
    time.sleep(0.2); s.reset_input_buffer()
    rx = b""
    for _ in range(3):
        s.write(b'{"t":"ping"}\n')
        t0 = time.time()
        while time.time() - t0 < 0.6:
            rx += s.read(256)
            if b"pong" in rx: break
        if b"pong" in rx: break
    if b"pong" in rx:
        ergebnis("Gesicht", True, f"Jetson ↔ Gesicht: ping → pong ({port})")
    else:
        hin = rx.decode(errors="replace").strip()
        ergebnis("Gesicht", False, f"keine Antwort auf ping ({port})" + (f", empfangen: {hin[:80]!r}" if hin else ", nichts empfangen"),
                 "Reihenfolge prüfen: Funktionsschalter 0 1 (UART1 an J12)? Jumper am CH340 auf 3V3–S1? "
                 "gelb TXD → J12 Kontakt 1 (IO19 RX), weiß RXD → Kontakt 2 (IO20 TX), schwarz GND. "
                 "Kommt bei vertauschtem Gelb/Weiß gar nichts, beide tauschen.")
    p("  Schau aufs Display: neugierig → freude → überrascht → traurig → neutral (je 1,2 s)")
    for e in ("neugierig", "freude", "ueberrascht", "traurig", "neutral"):
        s.write((json.dumps({"t": "face", "expr": e, "fade": 250}, separators=(",", ":")) + "\n").encode())
        time.sleep(1.2)
    ok = frage("Hat das Gesicht die Ausdrücke gewechselt?", fragen)
    if ok is not None:
        ergebnis("Gesicht", ok, "Ausdrücke vom Jetson sichtbar" if ok else "Ausdrücke vom Jetson nicht sichtbar",
                 "Jetson → Gesicht kommt nicht an: weiße/gelbe Ader tauschen, Funktionsschalter 0 1, Jumper 3V3–S1")
    if fragen:
        p("  Tippe jetzt 5 s lang ein paar Mal aufs Display …")
        s.reset_input_buffer(); rx = b""; t0 = time.time()
        while time.time() - t0 < 5:
            rx += s.read(512)
        n = rx.count(b'"touch"')
        ergebnis("Gesicht", n > 0, f"Touch-Meldungen am Jetson: {n}",
                 "Gesicht → Jetson kommt nicht an: Ader an J12 Kontakt 2 (IO20 TX) → CH340 RXD prüfen")
    s.close()


# ------------------------------------------------------------------ 4 Antennen
def antennen(fragen):
    kopf("4 Antennen (Bus-Adapter, IDs 40/41)")
    try:
        from serial.tools import list_ports
        from feetech import Bus, R_DREHMOMENT, R_SOLL
    except ImportError as e:
        ergebnis("Antennen", False, f"fehlt: {e}", "feetech.py liegt im selben Ordner? python3-serial?"); return
    port = next((x.device for x in list_ports.comports() if (x.vid, x.pid) == (0x1A86, 0x55D3)), None)
    if not port:
        ergebnis("Antennen", False, "Bus-Adapter nicht gefunden", "siehe USB"); return
    bus = Bus(port)
    da = []
    for i in ANT_IDS:
        st = bus.status(i) if bus.ping(i) else None
        if st:
            da.append(i)
            ok_u = 4.6 <= st["spannung"] <= 5.4
            ergebnis("Antennen", ok_u, f"ID {i}: Position {st['position']}, {st['spannung']:.1f} V, {st['temperatur']} °C",
                     "Spannung an der grünen Klemme messen: 5 V vom Mini560 (S22)")
        else:
            ergebnis("Antennen", False, f"ID {i} antwortet nicht",
                     "5 V an der grünen Klemme? Jumper auf B? Servo-Kabel richtig herum eingesteckt?")
    if not da:
        return
    s = int(10 * 4096 / 360)
    for i in da: bus.schreiben(i, R_DREHMOMENT, [1])
    try:
        for _ in range(3):
            for vz in (1, -1):
                for k, i in enumerate(da):
                    bus.schreiben_u16(i, R_SOLL, 2048 + vz * s * (1 if k == 0 else -1))
                time.sleep(0.3)
    finally:
        for i in da: bus.schreiben_u16(i, R_SOLL, 2048)
        time.sleep(0.6)
        for i in da: bus.schreiben(i, R_DREHMOMENT, [0])
    ok = frage("Haben die Antennen gewackelt?", fragen)
    if ok is not None:
        ergebnis("Antennen", ok, "Antennen wackeln" if ok else "Antennen antworten, bewegen sich aber nicht",
                 "Versorgung bricht unter Last ein? Spannung an der Klemme beim Wackeln messen")


# ------------------------------------------------------------------ 5 Kamera
def kamera():
    kopf("5 Kamera (Svpro, UVC)")
    knoten = sorted(glob.glob("/dev/video*"))
    if not knoten:
        ergebnis("Kamera", False, "kein /dev/video*", "Kamera in Hub USB3? Kabel D18 4-polig richtig herum?"); return
    for k in knoten:
        try:
            name = open(f"/sys/class/video4linux/{os.path.basename(k)}/name").read().strip()
        except OSError:
            name = "?"
        p(f"  · {k}: {name}")
    if not shutil.which("ffmpeg"):
        ergebnis("Kamera", None, "ffmpeg fehlt, kein Testbild", "sudo apt install -y ffmpeg"); return
    jpg = os.path.join(AUS, "kamera.jpg")
    for k in knoten:
        if os.path.exists(jpg): os.remove(jpg)
        rc, o = sh(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "v4l2", "-i", k,
                    "-vf", "select=gte(n\\,15)", "-frames:v", "1", "-y", jpg], timeout=20)
        if rc == 0 and os.path.exists(jpg) and os.path.getsize(jpg) > 1000:
            rc2, raw = 0, b""
            try:
                raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", jpg, "-vf", "scale=32:18,format=gray",
                                      "-f", "rawvideo", "-"], capture_output=True, timeout=10).stdout
            except Exception:
                pass
            hell = sum(raw) / len(raw) if raw else -1
            _, info = sh(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                          "-of", "csv=p=0", jpg])
            ok = hell > 15
            ergebnis("Kamera", ok, f"Bild von {k}: {info.strip().replace(',', '×')} px, Helligkeit {hell:.0f}/255 → {jpg}",
                     "Bild fast schwarz: Schutzfolie/Deckel vor der Linse? Licht an?")
            return
    ergebnis("Kamera", False, "kein Bild aus " + ", ".join(knoten), f"ffmpeg meldet: {o.strip()[:160]}")


# ------------------------------------------------------------------ 6/7 Audio
def respeaker_karte():
    try:
        for z in open("/proc/asound/cards"):
            m = re.match(r"\s*(\d+)\s+\[(\S+)\s*\]\s*:\s*(.*)", z)
            if m and re.search(r"respeaker|xvf|lite|seeed|xmos", z, re.I):
                return m.group(2)
    except OSError:
        pass
    return None


def wav_pegel(pfad):
    with wave.open(pfad) as w:
        n, kan = w.getnframes(), w.getnchannels()
        a = array.array("h", w.readframes(n))
    if not a:
        return -120.0, -120.0
    rms = math.sqrt(sum(x * x for x in a) / len(a)) or 1e-9
    spitze = max(abs(x) for x in a) or 1
    return 20 * math.log10(rms / 32768), 20 * math.log10(spitze / 32768)


def audio(fragen):
    kopf("6 Mikrofon und 7 Lautsprecher (ReSpeaker Lite)")
    _, o = sh("cat /proc/asound/cards")
    p("  " + "\n  ".join(o.strip().splitlines()))
    karte = respeaker_karte()
    if not karte:
        ergebnis("Audio", False, "ReSpeaker Lite nicht als Soundkarte gefunden",
                 "In Hub USB4? Kabel an der Type-C-Buchse des ReSpeaker (XMOS), NICHT an der des XIAO. "
                 "Sonst XMOS-Firmware auf USB umstellen (06_dev_handoff/12, 6.17d)"); return None
    ergebnis("Audio", True, f"Soundkarte: {karte}")
    # Mixer: alle Regler auf 80 %, Stummschaltung aus
    _, ctl = sh(["amixer", "-c", karte, "scontrols"])
    for name in re.findall(r"'([^']+)'", ctl):
        sh(["amixer", "-q", "-c", karte, "sset", name, "80%", "unmute"])
        sh(["amixer", "-q", "-c", karte, "sset", name, "cap"])
    if ctl.strip(): p("  Mixer auf 80 %, nicht stumm:", ", ".join(re.findall(r"'([^']+)'", ctl)))
    # Mikrofon
    wav = os.path.join(AUS, "mikro.wav")
    if fragen: input("  ▶ Gleich 4 s Aufnahme. Enter drücken und dann laut sagen: „Momo, wackel mit den Antennen“ ")
    else: p("  Aufnahme 4 s …")
    rc, o = sh(["arecord", "-q", "-D", f"plughw:CARD={karte},DEV=0", "-f", "S16_LE", "-r", "16000", "-c", "1", "-d", "4", wav], timeout=15)
    if rc != 0:
        ergebnis("Audio", False, f"Aufnahme fehlgeschlagen: {o.strip()[:160]}", "arecord -l; Gruppe audio?")
    else:
        rms, sp = wav_pegel(wav)
        ok = sp > -30
        ergebnis("Audio", ok, f"Mikrofon: Spitze {sp:.0f} dBFS, Mittel {rms:.0f} dBFS → {wav}",
                 "Pegel zu klein: ReSpeaker-Firmware (USB) prüfen, Mikrofone frei (Kopfdeckel)?")
    # Lautsprecher
    ton = os.path.join(AUS, "ton.wav")
    with wave.open(ton, "w") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
        fr = array.array("h")
        for i in range(int(48000 * 1.5)):
            hz = 660 if (i // 12000) % 2 == 0 else 880
            v = int(0.25 * 32767 * math.sin(2 * math.pi * hz * i / 48000))
            fr.extend((v, v))
        w.writeframes(fr.tobytes())
    p("  Testton 1,5 s (Zweiklang) über den ReSpeaker …")
    rc, o = sh(["aplay", "-q", "-D", f"plughw:CARD={karte},DEV=0", ton], timeout=10)
    if rc != 0:
        ergebnis("Audio", False, f"Wiedergabe fehlgeschlagen: {o.strip()[:160]}", "aplay -l zeigt den ReSpeaker als Wiedergabegerät?")
    else:
        ok = frage("Hast du den Ton gehört?", fragen)
        if ok is not None:
            ergebnis("Audio", ok, "Lautsprecher spielt" if ok else "Wiedergabe läuft, aber kein Ton",
                     "Stecker D20 in SPK des ReSpeaker? Reihenschaltung A schwarz → B rot? Mit Kopfhörer an der 3,5-mm-Buchse gegenprüfen")
        else:
            ergebnis("Audio", None, "Wiedergabe ohne Fehler (gehört? nicht gefragt)")
    return wav if rc == 0 or os.path.exists(wav) else None


# ------------------------------------------------------------------ 8 Whisper
def whisper(wav):
    kopf("8 Spracherkennung (whisper.cpp large-v3-turbo, CUDA)")
    if not (os.path.exists(WHISPER) and os.path.exists(W_MODELL)):
        ergebnis("Gehirn", False, "whisper-cli oder Modell fehlt", "bash ~/gehirn_installieren.sh"); return
    if not wav or not os.path.exists(wav):
        ergebnis("Gehirn", None, "keine Aufnahme zum Erkennen"); return
    t0 = time.monotonic()
    r = subprocess.run([WHISPER, "-m", W_MODELL, "-l", "de", "-nt", "-f", wav], capture_output=True, text=True,
                       timeout=180, stdin=subprocess.DEVNULL)
    dt = time.monotonic() - t0
    text = " ".join(r.stdout.split()) if r.returncode == 0 else ""
    cuda = "GPU" if re.search(r"CUDA0|ggml_cuda_init|use gpu\s*=\s*1", r.stderr) else "CPU?"
    ergebnis("Gehirn", r.returncode == 0 and bool(text), f"Whisper ({dt:.1f} s inkl. Laden, {cuda}): „{text}“",
             f"whisper-cli Fehler: {r.stderr.strip()[-200:]}" if r.returncode != 0 else "Nichts erkannt: Mikrofonpegel prüfen")


# ------------------------------------------------------------------ 9 Sprachmodell
def gehirn():
    kopf("9 Sprachmodell (llama.cpp, Qwen3 4B Q4, CUDA)")
    if not os.path.exists(L_MODELL):
        ergebnis("Gehirn", False, "Qwen3-Modell fehlt", "bash ~/gehirn_installieren.sh"); return
    exe = next((os.path.join(LLAMA_DIR, n) for n in ("llama-completion", "llama-simple", "llama-cli")
                if os.path.exists(os.path.join(LLAMA_DIR, n))), None)
    if not exe:
        ergebnis("Gehirn", False, "llama.cpp nicht gebaut", "bash ~/gehirn_installieren.sh"); return
    prompt = "Antworte in einem kurzen deutschen Satz: Wer bist du? /no_think"
    name = os.path.basename(exe)
    if name == "llama-simple":
        cmd = [exe, "-m", L_MODELL, "-ngl", "99", "-n", "48", prompt]
    else:
        cmd = [exe, "-m", L_MODELL, "-ngl", "99", "-n", "48", "-p", prompt, "--temp", "0.7"]
        if name == "llama-cli": cmd.append("-no-cnv")
    t0 = time.monotonic()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        ergebnis("Gehirn", False, f"{name}: keine Antwort in 300 s", "Läuft er auf der CPU? sudo tegrastats beobachten"); return
    dt = time.monotonic() - t0
    log = r.stderr + r.stdout
    tps = re.findall(r"eval time.*?([\d.]+) tokens per second", log)
    gpu = "GPU" if re.search(r"offloaded (\d+)/\1 layers to GPU|CUDA0", log) else "CPU?"
    p("  Antwort:", " ".join(r.stdout.replace(prompt, "").split())[-300:])
    ergebnis("Gehirn", r.returncode == 0 and bool(tps), f"{name}: {dt:.0f} s gesamt inkl. Laden, "
             f"{tps[-1] if tps else '?'} Token/s, {gpu}", f"Fehler: {r.stderr.strip()[-200:]}")


# ------------------------------------------------------------------ Bericht
def bericht():
    kopf("Bericht")
    for b in ("System", "USB", "Gesicht", "Antennen", "Kamera", "Audio", "Gehirn"):
        z = [e for e in ERG if e[0] == b]
        if not z: continue
        schlecht = [e for e in z if e[1] is False]
        p(f"  {'✗' if schlecht else '✓'} {b:9s} {len(z) - len(schlecht)}/{len(z)} ok")
        for e in schlecht:
            p(f"      ✗ {e[2]}\n        → {e[3]}")
    with open(os.path.join(AUS, "bericht.txt"), "w") as f:
        f.write(time.strftime("kopf_check %Y-%m-%d %H:%M\n"))
        f.write(re.sub(r"\033\[[0-9;]*m", "", "\n".join(LOG)) + "\n")
    print(f"\nBericht und Dateien: {AUS}/")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ohne-fragen", action="store_true")
    ap.add_argument("--ohne-gehirn", action="store_true")
    a = ap.parse_args()
    fragen = not a.ohne_fragen and sys.stdin.isatty()
    os.makedirs(AUS, exist_ok=True)
    for schritt in (system, usb, lambda: gesicht(fragen), lambda: antennen(fragen), kamera):
        try: schritt()
        except Exception as e: ergebnis("System", False, f"Abbruch in {getattr(schritt, '__name__', 'Schritt')}: {e}")
    wav = None
    try: wav = audio(fragen)
    except Exception as e: ergebnis("Audio", False, f"Abbruch: {e}")
    try: whisper(wav)
    except Exception as e: ergebnis("Gehirn", False, f"Abbruch Whisper: {e}")
    if not a.ohne_gehirn:
        try: gehirn()
        except Exception as e: ergebnis("Gehirn", False, f"Abbruch Sprachmodell: {e}")
    bericht()


if __name__ == "__main__":
    main()
