#!/usr/bin/env python3
"""stimme_vi.py – Momo spricht Vietnamesisch mit seiner eigenen Stimme, auf der CPU.

Modell: VieNeu-TTS v3 Turbo (Phạm Nguyễn Ngọc Bảo, Apache 2.0), 131 Mio. Parameter, läuft ohne PyTorch über ONNX Runtime.
Es klont eine Stimme aus 3–8 s Vorlage: die Vorlage ist ein deutscher Satz in Momos Stimme (Pocket TTS „juergen“ mit
Momos Tonhöhe). Damit klingt Vietnamesisch wie Deutsch nach derselben Stimme.
Gemessen im Container (2 x86-Kerne, 8-Bit-Gewichte): 1,1 GB, RTF 0,6–0,9, erster Ton 0,3–0,6 s, Grundton 100 Hz
(Vorlage 105 Hz); Whisper versteht die Sätze fast wörtlich. Am Jetson: MESSEN (steht beim ersten Satz im Protokoll).

Aufbau: eigener Prozess in eigener Python-Umgebung (/opt/momo/venv_vi, nur „pip install vieneu“), damit dessen Pakete
die Umgebung von Momo nicht anfassen und der Speicher wieder frei wird, wenn niemand Vietnamesisch spricht.
  dieses Skript mit dem Python aus venv_vi  = Sprach-Prozess (liest Sätze als JSON-Zeilen, schreibt Ton als float32, 48 kHz)
  Klasse Vietnamesisch (in stimme.py benutzt) = startet den Prozess beim ersten vietnamesischen Satz, beendet ihn nach
                                                 10 Minuten ohne Vietnamesisch
Verworfen: Piper (vi_VN-vais1000) + Klangfarben-Wandler OpenVoice: nach 15 Halbtönen Tonhöhen-Verschiebung verstand
Whisper nichts mehr; OmniVoice: 5 GB auf der CPU, Tom will die Stimme nicht auf der GPU.
"""
import json, os, re, struct, subprocess, sys, threading, time

VENV_PY = os.environ.get("MOMO_VI_PYTHON", "/opt/momo/venv_vi/bin/python")
ORDNER = os.environ.get("MOMO_VI_ORDNER", "/opt/momo/modelle/vi")
STIMME_NAME = "Momo"
REF_SATZ = "Ich bin Momo, ein kleiner Roboter aus Magdeburg. Ich lerne gern neue Menschen kennen."   # ≈ 6 s Vorlage
PAUSE_ENDE = 600                    # s ohne Vietnamesisch, dann Prozess beenden (Speicher frei) – nur, wenn nicht vorgeladen (FEST)
# Immer mit dabei. Beim Start, nach Gehirn, Whisper und
# dem Auslagern, wird die Stimme geladen und bleibt geladen, wenn danach genug frei bleibt. Am Gerät waren nach dem Laden 4076–4189 MB
# frei. Den Prozess lagert momo-auslagern mit aus (gleiche cgroup), der erste Satz holt ihn zurück.
FEST = os.environ.get("MOMO_VI_FEST", "1") == "1"                 # MOMO_VI_FEST=0: wie bisher erst beim ersten vietnamesischen Satz
FEST_MB = int(os.environ.get("MOMO_VI_FEST_MB", "1100"))           # Bedarf des Sprach-Prozesses (Container 1,1 GB; Jetson MESSEN)
FEST_REST_MB = int(os.environ.get("MOMO_VI_REST_MB", "900"))       # so viel muss danach frei bleiben (wie stimme.FEST_MIN_FREI; MESSEN)


def _frei_mb():
    try: return next(int(z.split()[1]) // 1024 for z in open("/proc/meminfo") if z.startswith("MemAvailable"))
    except Exception: return None


def vorladen_erlaubt(frei_mb):
    """Darf die vietnamesische Stimme beim Start vorgeladen werden? Nur mit FEST und genug freiem Speicher (FEST_MB + FEST_REST_MB)."""
    return bool(FEST and frei_mb is not None and frei_mb >= FEST_MB + FEST_REST_MB)
# Buchstaben, die es nur im Vietnamesischen gibt (ă â đ ê ô ơ ư und Tonzeichen darauf). ä ö ü ß á é à è stehen bewusst nicht drin.
VI_ZEICHEN = re.compile("[ăằắẳẵặâầấẩẫậđêềếểễệôồốổỗộơờớởỡợưừứửữựạảãẹẻẽịỉĩọỏõụủũỳỵỷỹ"
                        "ĂẰẮẲẴẶÂẦẤẨẪẬĐÊỀẾỂỄỆÔỒỐỔỖỘƠỜỚỞỠỢƯỪỨỬỮỰẠẢÃẸẺẼỊỈĨỌỎÕỤỦŨỲỴỶỸ]")


VI_LOCKER = re.compile("[àáìíòóùúýÀÁÌÍÒÓÙÚÝ]")       # kommen auch in Fremdwörtern vor („à la carte“): erst ab zwei zählen sie


def ist_vietnamesisch(text):
    text = text or ""
    return bool(VI_ZEICHEN.search(text)) or len(VI_LOCKER.findall(text)) >= 2


# ------------------------------------------------------------------ Sprach-Prozess (läuft in venv_vi)
def _prozess():
    aus = os.fdopen(os.dup(1), "wb", buffering=0)          # eigener Kanal für den Ton
    os.dup2(2, 1)                                          # alles, was Bibliotheken „drucken“, geht ins Protokoll
    import numpy as np
    from vieneu import Vieneu
    praezision = os.environ.get("MOMO_VI_PRAEZISION", "int8")
    faeden = int(os.environ.get("MOMO_VI_FAEDEN", "4"))
    t = time.monotonic()
    # Die Modelle als echte Dateien in einen eigenen Ordner legen und von dort laden. Aus dem Hugging-Face-Zwischenspeicher
    # (Verknüpfungen) verweigert ONNX Runtime ab 1.29 die Gewichte-Datei.
    from pathlib import Path
    from huggingface_hub import snapshot_download
    unter = {"int8": "onnx_int8", "fp32": "onnx_update"}.get(praezision, "onnx_int8")
    lokal = Path(ORDNER) / "vieneu"
    snapshot_download("pnnbao-ump/VieNeu-TTS-v3-Turbo", allow_patterns=[f"{unter}/*"], local_dir=str(lokal))
    codec = Path(ORDNER) / "codec"
    snapshot_download("OpenMOSS-Team/MOSS-Audio-Tokenizer-Nano-ONNX", local_dir=str(codec))
    from vieneu._v3_turbo_engine.onnx_runtime_lite import OnnxV3LiteEngine
    holen_alt = OnnxV3LiteEngine._fetch
    OnnxV3LiteEngine._fetch = lambda self, repo, dateien, sub: codec if "MOSS" in str(repo) else holen_alt(self, repo, dateien, sub)
    tts = Vieneu(precision=praezision, threads=faeden, onnx_dir=str(lokal / unter))
    bekannt = {x for paar in tts.list_preset_voices() for x in paar}
    if "--anlegen" in sys.argv:
        tts.add_voice(STIMME_NAME, os.path.join(ORDNER, "ref_momo.wav"), save=True)
        aus.write(b"ANGELEGT\n"); return
    if STIMME_NAME not in bekannt:
        aus.write(b"FEHLT\n"); return
    for _ in tts.infer_stream("Xin chào.", voice=STIMME_NAME): pass          # einmal warmlaufen
    aus.write(f"BEREIT {praezision} {time.monotonic() - t:.1f}\n".encode())
    for zeile in sys.stdin:
        try:
            text = json.loads(zeile).get("text", "")
        except ValueError:
            continue
        if not text: break
        try:
            for c in tts.infer_stream(text, voice=STIMME_NAME, temperature=0.8):
                b = np.asarray(c, dtype=np.float32).ravel().tobytes()
                if b: aus.write(struct.pack("<I", len(b)) + b)
        except Exception as e:
            print("stimme_vi: Fehler beim Satz:", repr(e), file=sys.stderr, flush=True)
        aus.write(struct.pack("<I", 0))


# ------------------------------------------------------------------ Anschluss in Momos Prozess
class Vietnamesisch:
    def __init__(self, deutsch_ganz, sr=24000, kennung=""):
        """deutsch_ganz(satz) → float32-Ton in Momos deutscher Stimme (für die Vorlage); kennung: Tonhöhe o. Ä.,
        bei Änderung wird die Stimme neu angelegt."""
        self.deutsch_ganz, self.sr, self.kennung = deutsch_ganz, sr, kennung
        self.p, self.l, self.zuletzt, self.praezision = None, threading.Lock(), 0.0, None
        self.fehler = None
        self.rtf = None
        self.fest = False                               # vorgeladen: bleibt geladen (kein Entladen nach PAUSE_ENDE)

    def verfuegbar(self):
        return os.path.exists(VENV_PY) and self.fehler is None

    def _lies_zeile(self, p, wartezeit):
        ergebnis = []
        t = threading.Thread(target=lambda: ergebnis.append(p.stdout.readline()), daemon=True); t.start(); t.join(wartezeit)
        return ergebnis[0].decode(errors="replace").strip() if ergebnis else ""

    def _starten(self):
        os.makedirs(ORDNER, exist_ok=True)
        marke = os.path.join(ORDNER, f"angelegt_{self.kennung}.txt")
        umg = dict(os.environ, PYTHONUNBUFFERED="1")
        wahl = os.path.join(ORDNER, "praezision.txt")
        if os.path.exists(wahl): umg["MOMO_VI_PRAEZISION"] = open(wahl).read().strip() or "int8"
        hier = os.path.abspath(__file__)
        if not os.path.exists(marke):                       # einmalig: Momos Stimme aus einem deutschen Satz anlegen
            import numpy as np, wave
            x = np.asarray(self.deutsch_ganz(REF_SATZ), np.float32)[: int(7.5 * self.sr)]
            with wave.open(os.path.join(ORDNER, "ref_momo.wav"), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(self.sr)
                w.writeframes((np.clip(x / max(1e-6, float(np.abs(x).max())) * 0.9, -1, 1) * 32767).astype("<i2").tobytes())
            a = subprocess.Popen([VENV_PY, hier, "--anlegen"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, env=umg)
            antwort = self._lies_zeile(a, 600); a.wait(timeout=30)
            if antwort != "ANGELEGT": raise RuntimeError(f"Stimme anlegen fehlgeschlagen ({antwort or 'keine Antwort'})")
            open(marke, "w").write(time.strftime("%Y-%m-%d %H:%M"))
            print("  Vietnamesisch: Momos Stimme angelegt (aus einem deutschen Satz)", flush=True)
        t = time.monotonic()
        p = subprocess.Popen([VENV_PY, hier], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=umg)
        antwort = self._lies_zeile(p, 600)
        if not antwort.startswith("BEREIT"):
            p.kill()
            if antwort == "FEHLT" and os.path.exists(marke): os.remove(marke)
            raise RuntimeError(f"Sprach-Prozess startet nicht ({antwort or 'keine Antwort'})")
        self.p, self.praezision = p, antwort.split()[1]
        print(f"  Vietnamesisch: Stimme geladen in {time.monotonic() - t:.0f} s (VieNeu v3 Turbo, {self.praezision}, CPU)", flush=True)
        threading.Thread(target=self._wache, args=(p,), daemon=True).start()

    def _wache(self, p):
        while p.poll() is None:
            time.sleep(30)
            if not self.fest and time.monotonic() - self.zuletzt > PAUSE_ENDE and self.l.acquire(blocking=False):
                try:
                    if self.p is p:
                        self.beenden_ohne_sperre(); print("  Vietnamesisch: Stimme entladen (10 min nicht gebraucht)", flush=True)
                finally:
                    self.l.release()
                return

    def beenden_ohne_sperre(self):
        p, self.p = self.p, None
        if p and p.poll() is None:
            try: p.stdin.close(); p.wait(timeout=5)
            except Exception: p.kill()

    def geladen(self):
        return self.p is not None and self.p.poll() is None

    def einrichten(self):
        """Einmalig nach der Installation, im Hintergrund: Modelle laden (≈ 270 MB aus dem Netz) und Momos Stimme anlegen,
        damit der erste vietnamesische Satz nicht darauf warten muss. Danach wird
        der Prozess wieder beendet; geladen wird erst, wenn jemand Vietnamesisch spricht."""
        if not self.verfuegbar() or os.path.exists(os.path.join(ORDNER, f"angelegt_{self.kennung}.txt")): return
        with self.l:
            if self.p is not None: return                   # schon vorgeladen (fest_laden): dabei wurde die Stimme angelegt
            try:
                t = time.monotonic(); self._starten(); self.beenden_ohne_sperre()
                print(f"  Vietnamesisch: eingerichtet in {time.monotonic() - t:.0f} s (Modelle geladen, Stimme angelegt)", flush=True)
            except Exception as e:
                print("  Vietnamesisch: Einrichten fehlgeschlagen:", repr(e)[:200], flush=True)

    def fest_laden(self, warten=False):
        """Beim Start laden und geladen lassen (FEST), wenn danach genug Speicher frei bleibt; sonst wie bisher beim ersten Satz.
        warten=False: im Hintergrund (das Laden dauert einige Sekunden). → True, wenn geladen wird."""
        if not self.verfuegbar() or self.p is not None: return False
        frei = _frei_mb()
        if not vorladen_erlaubt(frei):
            print(f"  Vietnamesisch: nicht vorgeladen ({frei} MB frei, braucht {FEST_MB} + {FEST_REST_MB} MB" + ("" if FEST else ", MOMO_VI_FEST=0")
                  + ") – lädt beim ersten vietnamesischen Satz", flush=True)
            return False
        def los():
            with self.l:
                try:
                    if self.p is None:
                        self.fest = True; t = time.monotonic(); self._starten()
                        print(f"  Vietnamesisch: vorgeladen in {time.monotonic() - t:.0f} s, bleibt geladen; frei {frei} → {_frei_mb()} MB", flush=True)
                except Exception as e:
                    self.fest = False; self.fehler = repr(e); print("  Vietnamesisch: Vorladen fehlgeschlagen:", self.fehler[:200], flush=True)
        if warten: los()
        else: threading.Thread(target=los, daemon=True).start()
        return True

    def vorwaermen(self):
        """Schon laden, sobald jemand Vietnamesisch spricht (dauert einige Sekunden), nicht erst beim Antworten."""
        if not self.verfuegbar() or self.p is not None: return
        def los():
            with self.l:
                try:
                    if self.p is None: self._starten()
                except Exception as e:
                    self.fehler = repr(e); print("  Vietnamesisch: nicht verfügbar:", self.fehler[:200], flush=True)
        self.zuletzt = time.monotonic()
        threading.Thread(target=los, daemon=True).start()

    def stuecke(self, satz):
        """Ton-Stücke (float32, self.sr) für einen vietnamesischen Satz. Leer, wenn die Stimme nicht verfügbar ist."""
        import numpy as np
        with self.l:
            try:
                if self.p is None or self.p.poll() is not None: self._starten()
                p = self.p
                self.zuletzt = time.monotonic()
                p.stdin.write((json.dumps({"text": satz}, ensure_ascii=False) + "\n").encode()); p.stdin.flush()
                t, n, rest = time.monotonic(), 0, np.zeros(0, np.float32)
                while True:
                    kopf = p.stdout.read(4)
                    if len(kopf) < 4: raise RuntimeError("Sprach-Prozess ist beendet")
                    laenge = struct.unpack("<I", kopf)[0]
                    if laenge == 0: break
                    x = np.concatenate([rest, np.frombuffer(p.stdout.read(laenge), np.float32)])
                    gerade = len(x) // 2 * 2                     # 48 kHz → 24 kHz: je zwei Werte mitteln
                    rest = x[gerade:]
                    y = (x[0:gerade:2] + x[1:gerade:2]) * 0.5
                    n += len(y)
                    if len(y): yield y.astype(np.float32)
                self.zuletzt = time.monotonic()
                if n > self.sr * 0.5:
                    self.rtf = (time.monotonic() - t) / (n / self.sr)
                    print(f"  Vietnamesisch: {n / self.sr:.1f} s Sprache in {time.monotonic() - t:.1f} s gerechnet (RTF {self.rtf:.2f})", flush=True)
            except Exception as e:
                self.fehler = repr(e); print("  Vietnamesisch: Fehler:", self.fehler[:200], flush=True)
                self.beenden_ohne_sperre()

    def selbsttest(self, verstehen):
        """8-Bit-Gewichte können auf manchen Prozessoren verzerren. Probe: einen Satz sprechen, Whisper zuhören lassen
        (verstehen(pcm_16k_s16) → Text). Versteht Whisper ihn nicht, auf 32-Bit-Gewichte umschalten. → Text fürs Protokoll."""
        import difflib, numpy as np
        wahl = os.path.join(ORDNER, "praezision.txt")
        if os.path.exists(wahl): return f"schon geprüft ({open(wahl).read().strip()})"
        soll = "Xin chào, mình là Momo. Rất vui được gặp bạn."
        x = np.concatenate(list(self.stuecke(soll)) or [np.zeros(1, np.float32)])
        stellen = np.arange(0, len(x) - 1, self.sr / 16000.0)
        pcm = (np.clip(np.interp(stellen, np.arange(len(x)), x) / max(1e-6, float(np.abs(x).max())) * 0.8, -1, 1) * 32767).astype("<i2").tobytes()
        ist = verstehen(pcm) or ""
        kern = lambda s: re.sub(r"[^\w ]", "", s.lower())
        aehnlich = difflib.SequenceMatcher(None, kern(soll), kern(ist)).ratio()
        gut = aehnlich >= 0.6
        neu = self.praezision if gut else "fp32"
        os.makedirs(ORDNER, exist_ok=True); open(wahl, "w").write(neu or "int8")
        if not gut and self.praezision != "fp32":
            with self.l: self.beenden_ohne_sperre()
        return (f"Probe „{soll}“ → Whisper versteht „{ist}“ (Ähnlichkeit {aehnlich:.2f}): "
                + (f"{self.praezision} bleibt" if gut else "8-Bit verzerrt, ab jetzt 32-Bit-Gewichte")
                + (f", Rechentempo RTF {self.rtf:.2f}" if self.rtf else ""))


if __name__ == "__main__":
    _prozess()
