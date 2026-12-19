#!/usr/bin/env python3
"""stimme.py – Momos Stimme für gespraech.py und stimme_test.py: Qwen3-TTS-12Hz-0.6B-Base, geklont aus momo_de_ref_v3.wav.

Schnell (Standard, wenn installiert): faster-qwen3-tts (CUDA-Graphen + Streaming). Laut Projekt-Benchmark auf
Jetson AGX Orin pro Rechenschritt 330 → 54 ms; auf dem Orin Nano Super wird gemessen (Echtzeitfaktor im Protokoll).
Er spricht, während er noch rechnet: Audio kommt in Stücken (chunk_size Codec-Schritte ≈ chunk_size/12 s).
Langsam (Ausweichweg): qwen-tts, ganzer Satz wird erst gerechnet, dann gespielt.

Wiedergabe: ein aplay-Strom je Antwort (Rohdaten float32) über den ReSpeaker Lite, Mund im 30-Hz-Takt,
Antennen wippen mit (Rückruf pegel). Vorpuffer passt sich an: hakt es, puffert er beim nächsten Mal mehr.
"""
import collections, os, queue, re, signal, subprocess, sys, threading, time, warnings
import numpy as np

warnings.filterwarnings("ignore")
os.environ.setdefault("CUDA_MODULE_LOADING", "LAZY")    # CUDA-Kernel erst bei Gebrauch laden (vor dem torch-Import setzen)
MODELL = "/opt/momo/modelle/Qwen3-TTS-12Hz-0.6B-Base"
REF = "/opt/momo/modelle/momo_de_ref_v3.wav"
REF_TEXT = "Ich habe achtzehn Gesichter. Das hier ist Freude. Und das ist verliebt. Wütend. Aber nur gespielt."
CACHE = "/opt/momo/stimme_cache"
# Welche Stimme: „pocket“ = Pocket TTS (Kyutai, etwa 100 Mio. Parameter, läuft auf der CPU schneller als Echtzeit,
# belegt etwa 1,1–1,4 GB statt 4,1 GB → Platz für Qwen3-4B). „qwen“ = Qwen3-TTS wie bisher.
# Ohne Angabe: pocket, wenn installiert. MOMO_POCKET_GERAET=cuda rechnet auf der GPU.
ART = os.environ.get("MOMO_STIMME", "")
POCKET_SPRACHE = "german"
POCKET_STIMME = os.environ.get("MOMO_POCKET_STIMME", "juergen")   # eingebaute deutsche Stimme (
                                            # nur minimal höher“); „klon“ = aus momo_de_ref_v3.wav klonen (braucht Hugging-Face-Freigabe)
TONHOEHE = float(os.environ.get("MOMO_TONHOEHE", "1.0"))        # Halbtöne höher (MESSEN nach Gehör); 1 Halbton = 6 % höher und schneller
TEMPO = float(os.environ.get("MOMO_TEMPO", "0.97"))             # Sprechtempo ohne Tonhöhenänderung; MESSEN
VI_TEMPO = float(os.environ.get("MOMO_VI_TEMPO", "0.92"))        # Vietnamesisch langsamer; MESSEN
POCKET_ERSATZ = "juergen"


# Mundbilder, die älter als MUND_ALT_S sind, werden nicht mehr geschickt (Mund hinkt nach
# und passt nicht zum Gesagten). Stockt die serielle Leitung zum Display, standen bis zu 120 Mundbilder (4 s) in der Schlange und kamen verspätet
# an; lief sie über, fielen die ältesten weg. MUND_VORLAUF_S schickt jedes Mundbild so viel vor seinem Ton (Leitung und Zeichnen im Display).
MUND_ALT_S = 0.12                                         # MESSEN
MUND_VORLAUF_S = float(os.environ.get("MOMO_MUND_VORLAUF", "0.06"))   # MESSEN: Mund zu spät → größer, zu früh → kleiner
MUND_JE_S = 15                                            # Mundbilder je Sekunde (vorher 30; das Display zeichnet nicht schneller). MESSEN


class Nebenher:
    """Ruft f(x) in einem eigenen Faden auf. Die Abspielschleife schickt je Bild Mund und Antennen los; blockiert die
    Sätzen), stand bisher auch der Ton. Ist die Schlange voll, fällt das älteste Mundbild weg; Mundbilder älter als MUND_ALT_S
    fallen ebenfalls weg."""
    def __init__(self, f):
        self.f, self.q = f, queue.Queue(maxsize=120)
        self.veraltet = 0                                 # verworfene Mundbilder (zu alt)
        threading.Thread(target=self._lauf, daemon=True).start()

    def _lauf(self):
        while True:
            t, x = self.q.get()
            if isinstance(x, dict) and x.get("t") == "mouth" and time.monotonic() - t > MUND_ALT_S:
                self.veraltet += 1; continue
            try: self.f(x)
            except Exception as e: print("  Nebenher:", repr(e)[:80])

    def __call__(self, x):
        x = (time.monotonic(), x)
        try: self.q.put_nowait(x)
        except queue.Full:
            try: self.q.get_nowait()
            except queue.Empty: pass
            try: self.q.put_nowait(x)
            except queue.Full: pass


class Tempo:
    """Schneller oder langsamer sprechen bei gleicher Tonhöhe (WSOLA): Fenster von 30 ms werden überlappend neu
    zusammengesetzt; die Lesestelle sucht je Fenster ±5 ms die Stelle, die am besten an das Bisherige anschließt.
    Arbeitet stückweise (füttern/ende), damit die Stimme weiter sprechen kann, während sie rechnet."""
    def __init__(self, tempo, sr=24000):
        self.t, self.n, self.h, self.such = tempo, int(sr * 0.03), int(sr * 0.015), int(sr * 0.005)
        self.fenster = np.hanning(self.n + 1)[:-1].astype(np.float32)
        # Vor dem Ton liegen „such“ Nullen: so beginnt das erste Fenster genau beim ersten Abtastwert. Vorher begann es 5 ms
        # später, und das erste Fenster wurde über 15 ms eingeblendet: der Anlaut jedes Satzes („T“, „K“, „D“) kam zu leise
        # oder gar nicht.
        self.ein = np.zeros(self.such, np.float32); self.pos = float(self.such); self.schwanz = np.zeros(self.n - self.h, np.float32)
        self.erst = True

    def fuettern(self, x, ende=False):
        self.ein = np.concatenate([self.ein, np.asarray(x, np.float32)])
        if ende: self.ein = np.concatenate([self.ein, np.zeros(self.n + 2 * self.such, np.float32)])
        raus = []
        while int(self.pos) + self.such + self.n <= len(self.ein):
            p = int(self.pos)
            if self.erst: best = p
            else:                                    # beste Anschlussstelle: größte Ähnlichkeit zum Ende des Bisherigen
                kand = self.ein[p - self.such:p + self.such + len(self.schwanz)]
                k = np.correlate(kand, self.schwanz, "valid")
                best = p - self.such + int(np.argmax(k))
            stueck = self.ein[best:best + self.n] * self.fenster
            if self.erst: stueck[:self.h] = self.ein[best:best + self.h]        # Satzanfang: nicht einblenden, der Anlaut bleibt ganz
            stueck[:len(self.schwanz)] += self.schwanz
            raus.append(stueck[:self.h].copy()); self.schwanz = stueck[self.h:].copy()
            self.erst = False
            self.pos += self.h * self.t
            weg = int(self.pos) - self.such - 1      # Eingelesenes, das nicht mehr gebraucht wird, abwerfen
            if weg > 0: self.ein = self.ein[weg:]; self.pos -= weg
        return np.concatenate(raus) if raus else np.zeros(0, np.float32)
GERAET = "plughw:CARD=Lite,DEV=0"
CHUNK = 12                                  # ≈ 1 s Audio je Stück: weniger Decoder-Aufrufe, mehr Durchsatz
# Tonausgabe: aplay -B 200 ms beginnt zu spielen, sobald sein Puffer voll ist. VORAUS s Ton liegen immer geschrieben vor der
# Hörstelle (Puffer 0,2 s + 0,1 s in der Leitung): die ersten VORAUS − TON_START s gehen sofort raus (aplay fängt gleich an),
# danach im Takt. Größer = sicherer gegen Aussetzer, aber der nächste Satz beginnt um so viel später.
VORAUS = float(os.environ.get("MOMO_TON_VORAUS", "0.3"))
TON_START = 0.05                            # s vom Schreiben bis zum ersten Ton am Lautsprecher (aplay liest, USB startet). MESSEN
VORLAUF_STILLE = 0.08                       # s Stille vor dem ersten Ton einer Antwort: der USB-Lautsprecher ist dann wach, der erste Laut geht nicht verloren. MESSEN
ANFANG_S = 1.0                              # s: lebt aplay danach noch, hat es das Tongerät sicher bekommen
APLAY_AUF = 0.12                            # s, bis aplay das Gerät geöffnet hat (nur bei festen Sätzen spürbar). MESSEN
# Pause zwischen zwei Sätzen einer Antwort. Bisher entstand sie zufällig (Aussetzer + Puffer neu füllen ≈ 0,2–0,4 s); ohne sie
# kleben die Sätze aneinander, denn jeder wird einzeln gerechnet und endet kurz nach dem letzten Laut. MESSEN nach Gehör
SATZ_PAUSE = float(os.environ.get("MOMO_SATZ_PAUSE", "0.15"))
LAUT_START = float(os.environ.get("MOMO_LAUT", "2.0"))  # MESSEN: Verstärkung
# Lautheit über den Sprachpegel (RMS), nicht über die Spitze: 11.11. lag die Spitze schon bei 0,95 → Verstärkung 1,0,
# trotzdem leise. Ziel −14 dBFS RMS; was darüber hinausragt, drückt ein weicher Begrenzer (ab 0,6, Decke 0,98).
# Simulation mit der echten Stimme (15 Sätze, 70 s): Ziel 0,2
# ergab Verstärkung 4,0×, Spitzen vor dem Begrenzer bis 1,53, 2,2 % der Sprache im Begrenzer, Verzerrung nur 28 dB unter dem Signal.
# Jetzt gilt das Ziel bisher (0,2) minus LAUT_DB; ab Werk −5 dB (≈ 0,11): Verstärkung 2,2×, Spitzen 0,84 (Ruf), 0,03 % im Begrenzer, Verzerrung 71 dB unter dem Signal.
# Einstellbar im Dashboard (Einstellungen → „Lautstärke der Stimme“, −15 bis 0 dB, gilt sofort). Leiser hilft auch dem Hören:
# was der Lautsprecher verzerrt, kann die Echo-Unterdrückung des ReSpeaker nicht herausrechnen. MESSEN am Gerät (Eigenecho-Zeilen).
LAUT_ZIEL_BISHER = 0.2
LAUT_DB = float(os.environ.get("MOMO_LAUT_DB", "-5"))
LAUT_ZIEL_RMS = float(os.environ.get("MOMO_LAUT_RMS", "0") or 0) or LAUT_ZIEL_BISHER * 10 ** (LAUT_DB / 20)
LAUT_MAX = 6.0
LAUT_MIN = 0.3                              # bisher 1,0 – damit ließ sich die Stimme nicht unter ihren Rohpegel (−26 dBFS) senken
AUSSPRACHE = [(re.compile(r"Roboter"), "Robbotter"), (re.compile(r"roboter"), "robbotter"), (re.compile(r"ROBOTER"), "ROBBOTTER"),
              (re.compile(r"\bonline\b"), "onlein"), (re.compile(r"\bOnline\b"), "Onlein"), (re.compile(r"\bONLINE\b"), "ONLEIN")]


# Gelernte Aussprachen. Liste auf dem Roboter, kein Name im
# Programm: „Momo, sprich <Wort> wie <Klang> aus“, nur getippt in der Live-Ansicht (gespraech.py). Geschrieben bleibt das richtige Wort.
AUSSPRACHE_DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "aussprache.json")
_AUSSPRACHE_EIGEN = {"d": None, "m": None}


def aussprachen():
    """{Wort: Klang}, wie gelernt."""
    if _AUSSPRACHE_EIGEN["d"] is None:
        try:
            import json
            d = json.load(open(AUSSPRACHE_DATEI, encoding="utf-8"))
            _AUSSPRACHE_EIGEN["d"] = {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except Exception: _AUSSPRACHE_EIGEN["d"] = {}
        _AUSSPRACHE_EIGEN["m"] = None
    return _AUSSPRACHE_EIGEN["d"]


def _aussprache_sichern():
    import json
    d = aussprachen(); _AUSSPRACHE_EIGEN["m"] = None
    try:
        os.makedirs(os.path.dirname(AUSSPRACHE_DATEI), exist_ok=True)
        json.dump(d, open(AUSSPRACHE_DATEI + ".neu", "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(AUSSPRACHE_DATEI + ".neu", AUSSPRACHE_DATEI)
    except Exception as e: print("  Aussprache:", repr(e)[:100])


def aussprache_lernen(wort, klang):
    """„<Wort>“ ab jetzt wie „<Klang>“ sprechen. → True, wenn gespeichert."""
    a, b = (wort or "").strip(" .,!?\"„“"), (klang or "").strip(" .,!?\"„“")
    if len(a) < 2 or len(b) < 2 or a.lower() == b.lower() or not re.fullmatch(r"[\wäöüßÄÖÜ' -]{2,30}", a) or not re.fullmatch(r"[\wäöüßÄÖÜ' -]{2,30}", b): return False
    d = aussprachen()
    for k in [k for k in d if k.lower() == a.lower()]: d.pop(k)
    d[a] = b; _aussprache_sichern()
    return True


def aussprache_vergessen(wort):
    w = (wort or "").strip(" .,!?\"„“").lower()
    d = aussprachen(); weg = [k for k in d if k.lower() == w]
    for k in weg: d.pop(k)
    if weg: _aussprache_sichern()
    return len(weg)


def aussprache(satz):
    """Text so umschreiben, dass die deutsche Stimme ihn richtig spricht (AUSSPRACHE und gelernte Aussprachen)."""
    for muster, neu in AUSSPRACHE: satz = muster.sub(neu, satz)
    d = aussprachen()
    if d and satz:
        if _AUSSPRACHE_EIGEN["m"] is None:
            _AUSSPRACHE_EIGEN["m"] = re.compile(r"(?<![\wäöüß])(" + "|".join(re.escape(k) for k in sorted(d, key=len, reverse=True)) + r")(?![\wäöüß])", re.I)
        klein = {k.lower(): v for k, v in d.items()}
        satz = _AUSSPRACHE_EIGEN["m"].sub(lambda m: klein.get(m.group(1).lower(), m.group(1)), satz)
    return satz


SPRACH_MODELL = {"en": "english", "es": "spanish", "fr": "french", "it": "italian", "pt": "portuguese", "nl": "dutch"}


def satz_sprache(satz, rede, en_bereit):
    """In welcher Sprache wird dieser Satz vorgelesen? rede = Sprache des Gesprächs; en_bereit = englische Stimme vorgeladen."""
    try: from sprachbefehl_test import DE_WOERTER, AUCH_ENGLISCH, EN_WOERTER
    except Exception: return rede
    w = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", (satz or "").lower())
    de = sum(1 for x in w if x in DE_WOERTER and x not in AUCH_ENGLISCH); en = sum(1 for x in w if x in EN_WOERTER)
    if rede in SPRACH_MODELL and (de >= 2 and de > 2 * en or de >= 1 and en == 0 and de / len(w) >= 0.2): return "de"
    if rede == "de" and en_bereit and en >= 2 and en >= 3 * de and len(w) >= 3: return "en"      # „Im“ (I'm ohne Apostroph) ist auch deutsch
    return rede
FREMD_HALTEN = 600
FEST_SPRACHEN = [x.strip() for x in os.environ.get("MOMO_SPRACHEN_FEST", "en").split(",") if x.strip() in SPRACH_MODELL]
FEST_MIN_FREI = int(os.environ.get("MOMO_SPRACHEN_FEST_MB", "900"))     # MB frei, die nach dem Vorladen bleiben müssen (MESSEN)
FREMD_PROBE = {"en": "Hello, this is a short test sentence.", "es": "Hola, esta es una frase corta de prueba.",
               "fr": "Bonjour, ceci est une courte phrase de test.", "it": "Ciao, questa è una breve frase di prova.",
               "pt": "Olá, esta é uma frase curta de teste.", "nl": "Hallo, dit is een korte testzin."}
VI_PEGEL = float(os.environ.get("MOMO_VI_PEGEL", "0.85"))    # vietnamesische Stimme: Sprachpegel relativ zur deutschen (1 = gleich); MESSEN
KNIE, DECKE = 0.7, 0.98                     # Knie 0,6 → 0,7, der Begrenzer greift nur noch bei echten Ausreißern
NACHHALL = 0.7                              # s nach dem letzten Ton taub (11.11.: 0,3 s → Servo-/Raumgeräusch als „Danke.“)
EIGEN_NAME_NACH = 1.2                       # s nach dem Satz (Nachhall + Verzug der Namens-Erkennung; MESSEN)
_EIGEN_NAME = re.compile(r"\bmomos?\b", re.I)                # auch „Momos Gehirn“


def eigen_name(satz):
    """Sagt Momo in diesem Satz seinen eigenen Namen?"""
    return bool(_EIGEN_NAME.search(satz or ""))


def _pegel_rms(x, sr=24000):
    """RMS nur über Stellen mit Sprache (20-ms-Fenster über −40 dBFS), Pausen zählen nicht mit."""
    x = np.asarray(x, np.float32).ravel()
    n = max(1, sr // 50)
    if len(x) < n: return float(np.sqrt(np.mean(x ** 2))) if len(x) else 0.0
    f = x[:len(x) // n * n].reshape(-1, n)
    e = np.mean(f ** 2, axis=1)
    e = e[e > 1e-4]
    return float(np.sqrt(np.mean(e))) if len(e) else 0.0


def speicher_stand(torch=None):
    """MemAvailable, eigener Prozess (CPU-Seite, VmRSS) und PyTorch belegt/reserviert, alles in MB."""
    def zeile(datei, schluessel):
        try:
            return next(int(z.split()[1]) // 1024 for z in open(datei) if z.startswith(schluessel))
        except (OSError, StopIteration, ValueError):
            return -1
    d = {"frei": zeile("/proc/meminfo", "MemAvailable"), "prozess": zeile("/proc/self/status", "VmRSS")}
    try:
        if torch is not None and torch.cuda.is_initialized():
            d["belegt"] = round(torch.cuda.memory_allocated() / 2**20)
            d["reserviert"] = round(torch.cuda.memory_reserved() / 2**20)
    except Exception:
        pass
    return d


def _malloc_trim():
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)          # freien Heap an das System zurückgeben (glibc behält ihn sonst)
    except Exception:
        pass


def _frei_mb():
    try:
        return next(int(z.split()[1]) // 1024 for z in open("/proc/meminfo") if z.startswith("MemAvailable"))
    except (OSError, StopIteration):
        return None


def _ram_mb():
    try:
        return next(int(z.split()[1]) // 1024 for z in open("/proc/meminfo") if z.startswith("MemTotal"))
    except (OSError, StopIteration):
        return 0


# Text-Embedding int8 (spart 311 MB): an beim 8-GB-Modul, aus beim 16-GB-Modul; MOMO_INT8=0/1 erzwingt
INT8_EMBEDDING = os.environ.get("MOMO_INT8", "1" if _ram_mb() < 12000 else "0") != "0"


def _int8_embedding(torch, emb, block=8192):
    """nn.Embedding (bf16) → gleichwertiges Modul mit int8-Gewichten und einer Skala je Zeile. Umgerechnet wird in
    Blöcken, damit kein zusätzlicher float32-Puffer der ganzen Tabelle (1,2 GB) entsteht."""
    class Int8Embedding(torch.nn.Module):
        def __init__(self, w):
            super().__init__()
            q = torch.empty(w.shape, dtype=torch.int8, device=w.device)
            s = torch.empty((w.shape[0], 1), dtype=w.dtype, device=w.device)
            for i in range(0, w.shape[0], block):
                b = w[i:i + block].float()
                sk = b.abs().amax(dim=1, keepdim=True).clamp_min(1e-8) / 127.0
                q[i:i + block] = (b / sk).round_().clamp_(-127, 127).to(torch.int8)
                s[i:i + block] = sk.to(w.dtype)
            self.register_buffer("q", q, persistent=False)
            self.register_buffer("s", s, persistent=False)
            self.num_embeddings, self.embedding_dim = w.shape
            self.dt = w.dtype

        def forward(self, ids):
            return self.q[ids].to(self.dt) * self.s[ids]

    with torch.no_grad():
        return Int8Embedding(emb.weight.data)


class Stimme:
    def __init__(self, senden=None, pegel=None, ereignis=None, langsam=False, spricht=None):
        """senden(dict) → Display (Mund), pegel(l|None) → Antennen, ereignis(art, text) → Live-Ansicht.
        spricht: Event, das genau während jeder Wiedergabe (+NACHHALL s) gesetzt ist – auch bei Füllwörtern und
        festen Sätzen –, damit das Mikrofon Momos eigene Stimme nicht als Ansprache nimmt."""
        self.spricht_ev, self._spielt, self._zl = spricht, 0, threading.Lock()
        self.zuletzt = {}                           # letzte Messung (RTF, erster Ton) für messwerte
        self.gain, self._spitze, self._qs, self._qn = LAUT_START, 0.0, 0.0, 0
        self.speicher = {}                          # Speicher je Ladeschritt (frei in MB) für Protokoll und messwerte
        self.torch = None
        self._start = speicher_stand()
        self._mess("vor dem Laden")
        self.pocket = None
        if ART != "qwen" and not langsam:
            try:
                self._pocket_laden(senden, pegel, ereignis); return
            except ImportError:
                if ART == "pocket": raise
                print("  Pocket TTS nicht installiert (dienst_einrichten.sh installiert es) → Qwen3-TTS")
        import torch
        self.torch = torch
        torch.zeros(1, device="cuda")
        a_ = torch.ones(64, 64, device="cuda", dtype=torch.bfloat16); (a_ @ a_).sum().item(); del a_
        self._mess("CUDA + cuBLAS")
        self.senden = Nebenher(senden) if senden else (lambda d: None)
        self.pegel = Nebenher(pegel) if pegel else None
        self.E = ereignis or (lambda *a: None)
        self.ausgabe = threading.Lock(); self.bitte = threading.Event()             # ein aplay zur Zeit (ReSpeaker-hw lässt sich nur einmal öffnen)
        t = time.monotonic()
        self.schnell = False
        if not langsam:
            try:
                from faster_qwen3_tts import FasterQwen3TTS
                self.m = FasterQwen3TTS.from_pretrained(MODELL, device="cuda", dtype=torch.bfloat16, max_seq_len=1024,
                                                        local_files_only=True)
                self._mess("Modell geladen")
                self.vorlage = self.m.model.create_voice_clone_prompt(ref_audio=REF, ref_text=REF_TEXT)
                self._mess("Stimmvorlage")
                self._sparen()
                self._mess("Encoder frei, int8")
                self.m.warmup(prefill_len=100)
                self._mess("CUDA-Graphen")
                self.sr = self.m.sample_rate
                self.schnell = True
            except ImportError:
                print("  faster-qwen3-tts nicht installiert → langsame Stimme (stimme_installieren.sh erneut ausführen)")
        if not self.schnell:
            from qwen_tts import Qwen3TTSModel
            self.m = Qwen3TTSModel.from_pretrained(MODELL, device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa")
            self._mess("Modell geladen")
            self.vorlage = self.m.create_voice_clone_prompt(ref_audio=REF, ref_text=REF_TEXT)
            w, self.sr = self.m.generate_voice_clone(text="Hallo.", language="German", voice_clone_prompt=self.vorlage)
            self._mess("erster Satz")
        self.aufraeumen("aufgeräumt")
        self.laden_s = time.monotonic() - t
        print(f"Stimme geladen ({self.laden_s:.0f} s, {'schnell: CUDA-Graphen + Streaming' if self.schnell else 'langsam'}), "
              f"belegt {self._start['frei'] - self.speicher['aufgeräumt']} MB")

    # ---------------------------------------------------------------- Pocket TTS
    def _pocket_laden(self, senden, pegel, ereignis):
        global CACHE
        from pocket_tts import TTSModel
        import torch
        t = time.monotonic()
        self.senden = Nebenher(senden) if senden else (lambda d: None)
        self.pegel = Nebenher(pegel) if pegel else None
        self.E = ereignis or (lambda *a: None)
        self.ausgabe = threading.Lock(); self.bitte = threading.Event()
        torch.set_num_threads(int(os.environ.get("MOMO_POCKET_FAEDEN", "3")))    # 3 von 6 Kernen, Rest für Sehen und Whisper
        self.pocket = TTSModel.load_model(language=POCKET_SPRACHE)
        geraet = os.environ.get("MOMO_POCKET_GERAET", "cpu")
        if geraet != "cpu": self.pocket.to(geraet)
        self._mess("Modell geladen")
        geklont = False
        if POCKET_STIMME != "klon":
            self.vorlage = self.pocket.get_state_for_audio_prompt(POCKET_STIMME)
        else:
          try:
            self.vorlage = self.pocket.get_state_for_audio_prompt(REF); geklont = True
          except ValueError:                         # Klon-Gewichte sind bei Hugging Face erst nach Zustimmung zu haben
            self.vorlage = self.pocket.get_state_for_audio_prompt(POCKET_ERSATZ)
            print("  !! Momos eigene Stimme ist noch nicht freigeschaltet: Ersatzstimme „" + POCKET_ERSATZ + "“. Einmalig nötig:\n"
                  "     1. https://huggingface.co/kyutai/pocket-tts öffnen, anmelden, Bedingungen annehmen\n"
                  "     2. am Jetson: /opt/momo/venv/bin/hf auth login   (Token von huggingface.co/settings/tokens, Art „Read“)\n"
                  "     3. sudo systemctl restart momo")
        self._mess("Stimmvorlage")
        self.int8 = False
        if geraet == "cpu" and os.environ.get("MOMO_POCKET_INT8", "1") == "1":
            try:
                import platform
                if platform.machine() in ("aarch64", "arm64") and "qnnpack" in torch.backends.quantized.supported_engines:
                    torch.backends.quantized.engine = "qnnpack"
                # Nur der Sprachteil (flow_lm, 85 Mio. Linear-Parameter). Der Tonteil (mimi, 13 Mio.) bleibt in 32 Bit: 8 Bit dort
                # bringt kein Tempo (Container RTF 0,31 → 0,30), kostet aber Deutlichkeit.
                for name, teil in list(self.pocket.named_children()):
                    if name != "flow_lm": continue
                    setattr(self.pocket, name, torch.ao.quantization.quantize_dynamic(teil, {torch.nn.Linear}, dtype=torch.qint8))
                self.int8 = True
                self._mess("8-Bit-Gewichte")
            except Exception as e:
                print("  Stimme: 8-Bit-Gewichte nicht möglich, rechne mit 32 Bit:", repr(e)[:120])
        self.sr = self.pocket.sample_rate
        try:                                               # Vietnamesisch in derselben Stimme (lädt erst, wenn es gebraucht wird)
            import stimme_vi
            self.vi = stimme_vi.Vietnamesisch(self._deutsch_ganz, self.sr, kennung=f"{POCKET_STIMME}_{TONHOEHE:g}")
            print("  Stimme: Vietnamesisch " + ("bereit (VieNeu, lädt beim ersten vietnamesischen Satz)" if self.vi.verfuegbar()
                                                else "nicht eingerichtet (/opt/momo/venv_vi fehlt)"), flush=True)
        except Exception as e:
            self.vi = None; print("  Stimme: Vietnamesisch aus:", repr(e)[:100])
        self.schnell, self.geklont = True, geklont
        # eigene vorgerechnete Sätze je Stimme und Tonhöhe
        CACHE = CACHE.rstrip("/") + f"_pocket_{'klon' if geklont else POCKET_STIMME}_{TONHOEHE:g}_{TEMPO:g}"
        for _ in self.stuecke("Hallo."): pass        # einmal warmlaufen
        # Am Jetson gemessen: RTF 2,18 im Gespräch, im Container 0,5. Darum beim Start ausmessen, mit wie
        # vielen Fäden die Stimme auf diesem Gerät am schnellsten rechnet (ein Satz je Einstellung, in Ruhe), und das nehmen.
        if "MOMO_POCKET_FAEDEN" not in os.environ:
            probe, werte = "Ich bin Momo und probiere kurz aus, wie schnell ich sprechen kann.", {}
            for n in (2, 3, 4, 6):
                if n > (os.cpu_count() or 2): continue
                torch.set_num_threads(n)
                t1 = time.monotonic(); laenge = sum(len(x) for x in self.stuecke(probe))
                werte[n] = (time.monotonic() - t1) / max(0.1, laenge / self.sr)
            if werte:
                bester = min(werte, key=werte.get)
                if 3 in werte and werte[3] <= werte[bester] * 1.12: bester = 3    # Unterschiede unter 12 % sind Rauschen: 3 Fäden lassen Platz für Gehirn und Sehen
                torch.set_num_threads(bester)
                self.faeden, self.rtf_ruhe = bester, werte[bester]
                # Im Gespräch rechnet sie langsamer als in Ruhe (Gehirn und Sehen laufen mit: 12.11. Ruhe 1,53, Gespräch 2,18).
                self.rtf = max(self.rtf, werte[bester] * 1.3)
                # Langsamer als gesprochen: nur fertig gerechnete Sätze abspielen. Dann gibt es Pausen zwischen den Sätzen,
                # aber keine Aussetzer mitten im Wort.
                self.ganze_saetze = os.environ.get("MOMO_GANZE_SAETZE", "1" if werte[bester] >= 0.85 else "0") == "1"
                print("  Stimme: Rechentempo in Ruhe " + ", ".join(f"{n} Fäden RTF {r:.2f}" for n, r in werte.items())
                      + f" → {bester} Fäden ({'8-Bit' if self.int8 else '32-Bit'}-Gewichte)" + ("" if not self.ganze_saetze else "  !! langsamer als gesprochen: spiele nur fertig gerechnete Sätze (Pausen statt Aussetzer)"), flush=True)
                try:                                      # für die Fehlersuche: wie ist dieses PyTorch für die CPU gebaut?
                    bau = torch.__config__.show()
                    teile = [z.strip() for z in bau.splitlines() if any(k in z for k in ("BLAS_INFO", "USE_MKLDNN", "USE_OPENMP", "CPU capability", "LAPACK"))]
                    merk = re.findall(r"(BLAS_INFO=\w+|USE_MKLDNN=\w+|USE_OPENMP=\w+|USE_XNNPACK=\w+|USE_NNPACK=\w+)", bau)
                    print(f"  Stimme: PyTorch {torch.__version__}, " + ", ".join(dict.fromkeys(merk)) + f", mkldnn {'an' if torch.backends.mkldnn.is_available() else 'aus'}", flush=True)
                except Exception as e:
                    print("  Stimme: PyTorch-Bauart nicht lesbar:", repr(e)[:80])
        _malloc_trim(); self._mess("aufgeräumt")
        self.laden_s = time.monotonic() - t
        print(f"Stimme geladen ({self.laden_s:.0f} s, Pocket TTS auf {geraet}, {'Momos Stimme (geklont)' if geklont else 'Stimme ' + POCKET_STIMME}, {TONHOEHE:+g} Halbtöne), "
              f"belegt {self._start['frei'] - self.speicher['aufgeräumt']} MB")

    # ---------------------------------------------------------------- Speicher
    def _mess(self, schritt):
        """Eine Protokollzeile je Ladeschritt: wie viel Speicher die Stimme bis hierhin belegt (gegenüber vor dem Laden)."""
        d = speicher_stand(self.torch)
        self.speicher[schritt] = d["frei"]
        txt = (f"  Speicher {schritt:<18} frei {d['frei']:5d} MB  (Stimme bisher {self._start['frei'] - d['frei']:5d} MB, "
               f"davon Prozess/CPU {d['prozess']:5d} MB")
        if "belegt" in d: txt += f", PyTorch belegt {d['belegt']:5d} / reserviert {d['reserviert']:5d} MB"
        print(txt + ")", flush=True)

    def aufraeumen(self, schritt=None):
        """Reservierten, aber freien PyTorch-Speicher und freien Heap zurückgeben (CUDA-Graphen behalten ihren Speicher)."""
        import gc; gc.collect()
        if self.torch is not None:
            try:
                self.torch.cuda.synchronize(); self.torch.cuda.empty_cache()
            except Exception:
                pass
        _malloc_trim()
        if schritt: self._mess(schritt)

    def freigeben(self):
        """Stimme ganz entladen (z. B. damit Whisper Platz bekommt und die Stimme danach langsam neu lädt)."""
        for n in ("m", "vorlage", "pocket"):
            if hasattr(self, n): setattr(self, n, None)
        self.aufraeumen()
        print(f"  Stimme entladen, frei {speicher_stand()['frei']} MB")

    # ---------------------------------------------------------------- Speicher (8 GB teilen sich Qwen3, Whisper, Stimme)
    def _sparen(self):
        """Nach dem Anlegen der Stimmvorlage Teile freigeben, die nur dafür gebraucht wurden, und das große Text-Embedding
        - Encoder des Sprach-Tokenizers und Sprecher-Encoder: nur für create_voice_clone_prompt, beim Sprechen
          (voice_clone_prompt übergeben) nicht mehr benutzt; gesprochen wird nur über den Decoder.
        - Text-Embedding des Talkers (151 936 × 2048, bf16 = 622 MB): int8 je Zeile mit eigener Skala = 311 MB.
          Wird nur außerhalb der CUDA-Graphen als get_text_embeddings()(ids) aufgerufen; nicht mit anderen Gewichten
          geteilt. Abweichung je Wert ≤ 1/254 des Zeilenmaximums. Hörvergleich: MOMO_INT8=0 stimme_test.py …"""
        torch = self.torch
        vorher = torch.cuda.memory_allocated() / 2**20
        kern = self.m.model.model
        try:
            kern.speech_tokenizer.model.encoder = None
            kern.speaker_encoder = None
        except Exception as e:
            print("  Stimme: Encoder nicht freigegeben:", e)
        if INT8_EMBEDDING:
            try:
                t = kern.talker.model
                alt = t.text_embedding
                neu = _int8_embedding(torch, alt)
                with torch.no_grad():                     # Probe auf dem Gerät, bevor das Original freigegeben wird
                    ids = torch.tensor([[0, 1, 1000, 50000, alt.num_embeddings - 1]], device=alt.weight.device)
                    a_, n_ = alt(ids), neu(ids)
                    fehler = (n_.float() - a_.float()).abs().max().item() / (a_.float().abs().max().item() + 1e-9)
                if n_.shape == a_.shape and n_.dtype == a_.dtype and fehler < 0.02:
                    t.text_embedding = neu
                    print(f"  Stimme: Text-Embedding int8 (größte Abweichung {fehler:.4f} des Maximums)")
                else:
                    print(f"  Stimme: Text-Embedding bleibt bf16 (Probe {n_.shape}/{n_.dtype}, Abweichung {fehler:.4f})")
                del alt, neu, a_, n_
            except Exception as e:
                print("  Stimme: Text-Embedding bleibt bf16:", e)
        import gc; gc.collect(); torch.cuda.empty_cache()
        print(f"  Stimme: {vorher - torch.cuda.memory_allocated() / 2**20:.0f} MB GPU-Speicher eingespart")

    # ---------------------------------------------------------------- weitere Sprachen
    def fremd_laden(self, sprache):
        """Modell und Stimmvorlage für eine weitere Sprache (lädt beim ersten Mal, 8-Bit wie die deutsche Stimme).
        → (modell, vorlage, pegelfaktor) oder None, wenn es die Sprache nicht gibt oder das Laden scheitert."""
        if self.pocket is None or sprache not in SPRACH_MODELL: return None
        fest = getattr(self, "fest", {})
        if sprache in fest: return fest[sprache]             # feste Sprache: schon geladen, kein Warten
        f = getattr(self, "fremd", None)
        if f and f[0] == sprache:
            self.fremd_t = time.monotonic(); return f[1:]
        try:
            from pocket_tts import TTSModel
            import torch
            t = time.monotonic()
            if not getattr(self, "_fest_laden", False): self.fremd = None    # das vorige Fremdsprachen-Modell freigeben
            m = TTSModel.load_model(language=SPRACH_MODELL[sprache])
            v = m.get_state_for_audio_prompt(POCKET_STIMME if POCKET_STIMME != "klon" else REF if getattr(self, "geklont", False) else POCKET_ERSATZ)
            if getattr(self, "int8", False):
                for name, teil in list(m.named_children()):
                    if name == "flow_lm": setattr(m, name, torch.ao.quantization.quantize_dynamic(teil, {torch.nn.Linear}, dtype=torch.qint8))
            # Pegel an die deutsche Stimme angleichen: einen Probesatz rechnen und vergleichen
            x = m.generate_audio(v, FREMD_PROBE[sprache])
            x = np.asarray(x.detach().cpu().numpy(), dtype=np.float32).ravel()
            rms, ziel = _pegel_rms(x, self.sr), getattr(self, "rms_de", 0.0)
            faktor = min(3.0, max(0.3, ziel / rms)) if rms > 1e-3 and ziel > 0 else 1.0
            if getattr(self, "_fest_laden", False):
                self.fest = dict(getattr(self, "fest", {}), **{sprache: (m, v, faktor)})
            else:
                self.fremd, self.fremd_t = (sprache, m, v, faktor), time.monotonic()
            print(f"  Stimme: {SPRACH_MODELL[sprache]} geladen in {time.monotonic() - t:.0f} s (Pegel × {faktor:.2f}, "
                  f"{'8 Bit' if getattr(self, 'int8', False) else '32 Bit'}{', bleibt geladen' if getattr(self, '_fest_laden', False) else ''})", flush=True)
            return (m, v, faktor)
        except Exception as e:
            print(f"  Stimme: {sprache} nicht verfügbar:", repr(e)[:160], flush=True)
            self.fremd = None; return None

    def fest_laden(self, sprachen=None):
        """Die festen Sprachen vorladen (beim Start, vor dem Auslagern). Lädt nur, wenn danach genug Speicher frei bleibt.
        → Liste der geladenen Sprachen. Jede Zeile hier ist eine Messung für Soll S-L3."""
        raus = []
        for sp in (FEST_SPRACHEN if sprachen is None else sprachen):
            if self.pocket is None or sp not in SPRACH_MODELL or sp in getattr(self, "fest", {}): continue
            frei = _frei_mb()
            if frei is not None and frei < FEST_MIN_FREI + 400:
                print(f"  Stimme: {SPRACH_MODELL[sp]} nicht vorgeladen, nur {frei} MB frei (lädt dann beim ersten Satz, mit „Moment.“)", flush=True); continue
            t = time.monotonic()
            self._fest_laden = True
            try: ok = self.fremd_laden(sp) is not None
            finally: self._fest_laden = False
            nach = _frei_mb()
            if ok:
                raus.append(sp)
                print(f"  Stimme: feste Sprache {SPRACH_MODELL[sp]} vorgeladen in {time.monotonic() - t:.1f} s, frei {frei} → {nach} MB", flush=True)
                self.E("info", f"Stimme: {SPRACH_MODELL[sp]} vorgeladen ({time.monotonic() - t:.0f} s)")
        return raus

    def _neue_antwort(self):
        """Beginn einer neuen Antwort: ein Abbruch der vorigen gilt nicht mehr. Bis löschte erst `_abspielen_frei` die
        Abbruch-Marke, nach dem Warten auf Ruhe und auf das Tongerät. In dieser Zeit sah der Erzeuger der neuen Antwort noch die Marke
        stumm)."""
        ev = getattr(self, "_abbruch", None)
        if ev is None: ev = self._abbruch = threading.Event()
        ev.clear(); self.abgebrochen = False
        self.alle_saetze = []                                # alle Sätze dieser Antwort (rest_nach_abbruch)

    def rest_nach_abbruch(self):
        """Nach einem Abbruch: der unterbrochene Satz und alle danach (gespraech.Momo.fortsetzen). Ohne Abbruch: []."""
        if not getattr(self, "abgebrochen", False): return []
        alle, n = list(getattr(self, "alle_saetze", []) or []), len(getattr(self, "gespielt", []) or [])
        return alle[n - 1:] if n else alle

    def abbrechen(self):
        """Was Momo gerade sagt, sofort beenden (jemand hat „Momo“ dazwischengerufen, Soll S-X1). Der laufende Satz bricht ab,
        die noch nicht gesprochenen Sätze der Antwort entfallen."""
        self.abbruch_t = time.monotonic()
        ev = getattr(self, "_abbruch", None)
        if ev is None: ev = self._abbruch = threading.Event()
        ev.set()

    def fremd_aufraeumen(self):
        """Fremdsprachen-Modell entladen, wenn es länger nicht gebraucht wurde (Speicher für Gehirn und Sehen)."""
        f = getattr(self, "fremd", None)
        if f and time.monotonic() - getattr(self, "fremd_t", 0) > FREMD_HALTEN:
            self.fremd = None
            import gc; gc.collect()
            print(f"  Stimme: {SPRACH_MODELL[f[0]]} entladen ({FREMD_HALTEN // 60} min nicht gebraucht)", flush=True)

    # ---------------------------------------------------------------- Rechnen
    def stuecke(self, satz):
        """Liefert Audio-Stücke (float32, self.sr) für einen Satz."""
        vi = getattr(self, "vi", None)
        # . Im Unterricht lief „xin chào“ über die
        # deutsche Stimme: Erkannt wurde Vietnamesisch nur an Sonderzeichen, „xin chào“ hat nur ein à (zählt erst ab zwei), und der
        # Unterricht setzte rede_sprache nie auf „vi“. Jetzt gilt rede_sprache == "vi" (Unterricht, vietnamesisches Gespräch) immer.
        vi_satz = getattr(self, "rede_sprache", "de") == "vi" and not getattr(self, "_vi_ansage", False)   # die deutsche Ansage „Moment, ich hole …“ nicht auf Vietnamesisch
        if self.pocket is not None and (vi is None or not vi.verfuegbar()):
            import stimme_vi
            if vi_satz or stimme_vi.ist_vietnamesisch(satz):           # ohne vietnamesische Stimme nichts Vietnamesisches vorlesen lassen
                if time.monotonic() - getattr(self, "_vi_abgesagt", -99) < 30: return     # (die deutsche Stimme macht daraus Kauderwelsch)
                self._vi_abgesagt = time.monotonic()
                satz = "Das kann ich auf Vietnamesisch noch nicht aussprechen."
        if vi is not None and vi.verfuegbar():              # vietnamesischer Satz: eigene Stimme (stimme_vi.py), sonst Deutsch
            import stimme_vi
            if vi_satz or stimme_vi.ist_vietnamesisch(satz):
                if not vi.geladen() and self.pocket is not None and not getattr(self, "_vi_ansage", False):
                    # Die vietnamesische Stimme lädt einige Sekunden: so lange nicht stumm bleiben
                    self._vi_ansage = True
                    try: yield from self.stuecke("Moment, ich hole kurz meine vietnamesische Stimme.")
                    finally: self._vi_ansage = False
                teile = list(vi.stuecke(satz))
                if not teile: return
                x = np.concatenate(teile)
                vt = VI_TEMPO * float(getattr(self, "lehr_tempo", 1.0) or 1.0)      # im Unterricht langsamer, je nach Niveau (gespraech.lektion_sagen)
                if abs(vt - 1.0) > 0.02:
                    x = Tempo(vt, self.sr).fuettern(x, ende=True)
                # Lautstärke an die deutsche Stimme angleichen (
                # Deutsch, leicht übersteuert“). Die Verstärkung ist auf den Pegel der deutschen Stimme eingemessen; die
                # vietnamesische Stimme kommt lauter aus dem Modell und wurde gleich hoch verstärkt.
                # war sie nach der ersten Fassung immer noch lauter: Die deutsche Stimme erreicht das Ziel
                # nicht immer (Verstärkung ist bei LAUT_MAX gedeckelt), die vietnamesische wurde aber aufs Ziel gebracht.
                # Jetzt gilt der gemessene Pegel der deutschen Stimme selbst als Maß.
                rms = _pegel_rms(x, self.sr)
                ziel = getattr(self, "rms_de", 0.0) or (LAUT_ZIEL_RMS / self.gain if self.gain > 0 else 0.0)
                if rms > 1e-3 and ziel > 0:
                    x = x * (VI_PEGEL * ziel / rms)
                    print(f"  Vietnamesisch: Pegel {rms:.3f} → {VI_PEGEL * ziel:.3f} (deutsche Stimme {ziel:.3f})", flush=True)
                yield x.astype(np.float32); return
        if self.pocket is not None:
            # Tonhöhe: um den Faktor 2^(Halbtöne/12) dichter abtasten (höher und entsprechend etwas schneller). Die
            # Leseposition läuft über die Stücke weiter, damit an den Grenzen nichts knackt.
            f, pos, rest = 2 ** (TONHOEHE / 12.0), 0.0, np.zeros(0, np.float32)
            # Tempo: die Tonhöhen-Verschiebung macht schon um f schneller; den Rest erledigt WSOLA ohne Tonhöhenänderung
            lt = float(getattr(self, "lehr_tempo", 1.0) or 1.0)                  # im Unterricht langsamer, je nach Niveau (gespraech.lektion_sagen)
            dehner = Tempo(TEMPO * lt / f, self.sr) if abs(TEMPO * lt / f - 1.0) > 0.02 else None
            modell, vorlage, faktor = self.pocket, self.vorlage, 1.0
            sp = satz_sprache(satz, getattr(self, "rede_sprache", "de"), "en" in getattr(self, "fest", {}))
            if sp not in SPRACH_MODELL: self._sp_zuletzt = "de"
            if sp in SPRACH_MODELL:                          # Antwort in einer anderen Sprache: deren Modell, gleiche Stimme
                if sp != getattr(self, "_sp_zuletzt", "de"):
                    print(f"  Sprachwechsel der Stimme: → {SPRACH_MODELL[sp]} ({'vorgeladen, kein Warten' if sp in getattr(self, 'fest', {}) else 'schon geladen' if getattr(self, 'fremd', None) and self.fremd[0] == sp else 'wird jetzt geladen'})", flush=True)
                self._sp_zuletzt = sp
                if sp not in getattr(self, "fest", {}) and not (getattr(self, "fremd", None) and self.fremd[0] == sp) and not getattr(self, "_fremd_ansage", False):
                    alt_rs = getattr(self, "rede_sprache", "de")
                    self._fremd_ansage, self.rede_sprache = True, "de"
                    try: yield from self.stuecke("Moment.")          # Laden dauert einige Sekunden: nicht stumm bleiben
                    finally: self._fremd_ansage, self.rede_sprache = False, alt_rs
                f3 = self.fremd_laden(sp)
                if f3: modell, vorlage, faktor = f3
            if modell is self.pocket: satz = aussprache(satz)      # nur die deutsche Stimme
            quelle = modell.generate_audio_stream(vorlage, satz)
            if faktor != 1.0:
                quelle = (c * faktor for c in quelle)
            if dehner:
                def gedehnt(q=quelle):
                    for c in q:
                        y = dehner.fuettern(np.asarray(c.detach().cpu().numpy(), dtype=np.float32).ravel())
                        if len(y): yield y
                    y = dehner.fuettern(np.zeros(0, np.float32), ende=True)
                    if len(y): yield y
                quelle = gedehnt()
            for c in quelle:
                x = np.asarray(c.detach().cpu().numpy() if hasattr(c, "detach") else c, dtype=np.float32).ravel()
                if abs(f - 1.0) < 1e-3: yield x; continue
                x = np.concatenate([rest, x])
                stellen = np.arange(pos, len(x) - 1, f)
                if len(stellen): yield np.interp(stellen, np.arange(len(x)), x).astype(np.float32)
                naechste = (stellen[-1] + f) if len(stellen) else pos
                behalten = int(naechste)
                rest, pos = x[behalten:], naechste - behalten
            return
        self.torch.manual_seed(7)
        if self.schnell:
            for a, sr, _ in self.m.generate_voice_clone_streaming(text=satz, language="German", ref_text=REF_TEXT,
                                                                    voice_clone_prompt=self.vorlage, chunk_size=CHUNK):
                yield np.asarray(a, dtype=np.float32).ravel()
        else:
            w, sr = self.m.generate_voice_clone(text=satz, language="German", voice_clone_prompt=self.vorlage)
            yield np.asarray(w[0], dtype=np.float32).ravel()

    def _deutsch_ganz(self, satz):
        """Ein deutscher Satz in Momos Stimme, in Originaltempo (Vorlage für die vietnamesische Stimme)."""
        return np.concatenate([np.zeros(1, np.float32)] + list(self.stuecke(satz)))

    def ganz(self, satz):
        return np.concatenate(list(self.stuecke(satz)) or [np.zeros(1, np.float32)])

    # ---------------------------------------------------------------- Abspielen
    # Gegen Stocken: Ein Satz beginnt erst, wenn so viel vorgerechnet ist, dass er bis zum Ende durchläuft.
    # Nötiger Vorlauf = Satzlänge × (1 − 1/RTF). RTF und Sekunden je Zeichen lernt er aus den letzten Sätzen.
    rtf = 1.3                     # Rechenzeit / Audiolänge (gleitend gemessen)
    s_je_zeichen = 1 / 14.0       # gesprochene Sekunden je Zeichen (gleitend gemessen)

    def sprich(self, saetze, spricht=None, beim_start=None):
        """saetze: Liste oder Queue (None beendet). Rechnen und Abspielen laufen gleichzeitig.
        beim_start(): wird genau beim ersten Ton aufgerufen (Mimik und Antennen starten mit der Stimme)."""
        q = queue.Queue()
        stats = {"audio": 0.0, "rechnen": 0.0, "erster": None}
        t_start = time.monotonic()
        self._neue_antwort()
        ab, alle = self._abbruch, self.alle_saetze

        def erzeuger():
            quelle = iter(saetze) if isinstance(saetze, (list, tuple)) else iter(saetze.get, None)
            for satz in quelle:
                if not satz.strip(): continue
                alle.append(satz)
                if ab.is_set(): continue                     # abgebrochen: die restlichen Sätze dieser Antwort nicht mehr rechnen
                q.put(("satz", len(satz) * self.s_je_zeichen, eigen_name(satz), satz))
                t, n = time.monotonic(), 0.0
                for a in self.stuecke(satz):
                    if ab is not None and ab.is_set(): break
                    q.put(a); n += len(a) / self.sr
                dt = time.monotonic() - t
                q.put(("ende",))
                stats["audio"] += n; stats["rechnen"] += dt
                if n > 0.3:
                    self.rtf = 0.7 * self.rtf + 0.3 * (dt / n)
                    self.s_je_zeichen = 0.8 * self.s_je_zeichen + 0.2 * (n / max(1, len(satz)))
            q.put(None)

        threading.Thread(target=erzeuger, daemon=True).start()
        spricht = None if self.spricht_ev else spricht      # mit spricht_ev setzt _abspielen das Signal selbst
        if spricht: spricht.set()
        try:
            hakt, erster = self._abspielen(q, t_start, beim_start)
        finally:
            if spricht:
                time.sleep(0.3); spricht.clear()
        if stats["audio"] > 0:
            r = stats["rechnen"] / stats["audio"]
            self.zuletzt = {"rtf": round(r, 2), "erster_ton_s": round(erster or 0, 2), "hakt": hakt,
                            "audio_s": round(stats["audio"], 1)}
            txt = (f"Stimme: {stats['audio']:.1f} s Sprache in {stats['rechnen']:.1f} s gerechnet (RTF {r:.2f}, "
                   f"< 1 = schneller als gesprochen), erster Ton nach {erster or 0:.1f} s{', hat gehakt' if hakt else ''}")
            print("    " + txt); self.E("info", txt)

    def _vorlauf(self, d):
        if getattr(self, "ganze_saetze", False): return 1e9         # erst spielen, wenn der Satz fertig gerechnet ist
        r = self.rtf * 1.25
        return 0.3 if r <= 1 else max(0.3, d * (1 - 1 / r) * 1.15 + 0.3)

    def _abspielen(self, q, t_start=None, beim_start=None):
        if getattr(self, "stumm", False):               # Stumm-Modus: nichts geht an den Lautsprecher, das Gesicht reagiert trotzdem
            if beim_start: _sicher(beim_start)
            while q.get() is not None: pass
            return False, 0.0
        if not hasattr(self, "bitte"): self.bitte = threading.Event()
        w = getattr(self, "warten_auf_ruhe", None)
        if w:
            try: w()
            except Exception as e: print("  Stimme: Warten auf Ruhe:", repr(e)[:80])
        self.bitte.set()                            # läuft Musik (musik.py), gibt sie das Tongerät jetzt frei
        with self.ausgabe:                          # Füllwort zu Ende spielen lassen, statt dass der Satz ausfällt
            self.bitte.clear()
            self._signal(True)
            try:
                return self._abspielen_frei(q, t_start, beim_start)
            finally:
                self._signal(False)

    def _signal(self, an):
        if not self.spricht_ev: return
        with self._zl:
            self._spielt += 1 if an else -1
            if an: self.spricht_ev.set()
        if not an: threading.Timer(NACHHALL, self._vielleicht_aus).start()   # Nachhall + Antennen-Servos abwarten

    def _vielleicht_aus(self):
        with self._zl:
            if self._spielt == 0: self.spricht_ev.clear()

    def _abspielen_frei(self, q, t_start=None, beim_start=None):
        """Ein aplay-Strom für die ganze Antwort, mit einem durchgehenden Zeitplan: n_raus Abtastwerte sind geschrieben,
        zu hören ist Abtastwert n ab t_ton + n / sr. Geschrieben wird immer so, dass VORAUS s Ton auf Vorrat liegen;
        ist gerade nichts zu sagen (nächster Satz wird noch gerechnet), ist der Vorrat Stille. So läuft der ALSA-Puffer nie
        leer. Jedes Mundbild geht genau dann raus, wenn sein Stück zu hören ist.
        des ALSA-Puffers. Folge im Protokoll der Nacht 14.11.: 78 „underrun“ von aplay, immer an einer Satzgrenze (aplay
        meldet über plughw die Zeit seit Start des Stroms: 1001 ms und 2003 ms = Länge von „Ja?“ und „Ich hab dich nicht
        ganz verstanden.“); nach jedem füllt aplay den Puffer neu, also 0,2–0,4 s Extra-Pause je Satzgrenze, und der Mund
        lief dem Ton davon. Derselbe Verzug hielt auch den ersten Ton 0,33 s zurück."""
        sr = self.sr
        t_auf = time.monotonic()
        auf = lambda: subprocess.Popen(["aplay", "-q", "-D", GERAET, "-B", "200000", "-t", "raw", "-f", "FLOAT_LE", "-r", str(sr), "-c", "1"],
                                       stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        p = auf()
        # Bis feststeht, dass aplay das Tongerät bekommen hat (ANFANG_S), merkt sich Momo, was er geschrieben hat: scheitert das
        # Öffnen („Device or resource busy“), räumt er das Gerät frei, öffnet neu und spielt den Anfang noch einmal.
        anfang = []
        sl = sr // 30
        saetze = []                     # je Satz: {"buf", "d", "fertig"}
        alles, hakt, spielt, i, spitze, erster = False, False, False, 0, 0.05, None
        t_ton, n_raus, luecke = None, 0, 0.0
        mund = collections.deque()      # (Zeitpunkt, Pegel, Nummer): Mundbild und Antennen, wenn das Stück zu hören ist

        def holen(warten):
            nonlocal alles
            try:
                x = q.get(timeout=warten) if warten else q.get_nowait()
            except queue.Empty:
                return False
            while True:
                if x is None: alles = True
                elif isinstance(x, tuple) and x[0] == "satz": saetze.append({"buf": np.zeros(0, np.float32), "d": x[1], "fertig": False,
                                                                              "name": len(x) > 2 and bool(x[2]), "text": x[3] if len(x) > 3 else ""})
                elif isinstance(x, tuple) and x[0] == "ende": saetze[-1]["fertig"] = True
                elif saetze: saetze[-1]["buf"] = np.concatenate([saetze[-1]["buf"], x])
                try: x = q.get_nowait()
                except queue.Empty: return True

        def raus(x):
            nonlocal n_raus, p, anfang, t_ton, t_auf
            if anfang is not None:
                if time.monotonic() - t_auf > ANFANG_S and _lebt(p): anfang = None
                else: anfang.append(x)
            try:
                p.stdin.write(x.tobytes())
            except BrokenPipeError:
                if anfang is None: raise                          # mitten in der Antwort abgerissen: nicht von vorn anfangen
                t_f = time.monotonic()
                grund = _fehlertext(p)
                weg = aplay_reste(ausser=())                     # hängen gebliebene eigene aplay (hielten das Gerät fest)
                print(f"  Ton: Tongerät ließ sich nicht öffnen ({grund or 'aplay beendet'}); {weg} hängende Wiedergabe(n) beendet, zweiter Versuch", flush=True)
                _zu(p); time.sleep(0.15)
                p = auf(); t_auf = time.monotonic(); time.sleep(APLAY_AUF)
                if not _lebt(p): raise
                alt, anfang = anfang, None
                for y in alt: p.stdin.write(y.tobytes())
                if t_ton is not None:                             # Zeitplan und Mundbilder um die verlorene Zeit schieben
                    dt = time.monotonic() - t_f
                    t_ton += dt
                    for k_ in range(len(mund)): mund[k_] = (mund[k_][0] + dt,) + mund[k_][1:]
                self.ton_fehler = None
            n_raus += len(x)

        def voraus():                   # s Ton, die geschrieben, aber noch nicht zu hören sind
            return n_raus / sr - (time.monotonic() - t_ton)

        def stille():                   # nichts zu sagen: Vorrat mit Stille halten. → geschriebene Sekunden
            if t_ton is None: return 0.0
            fehlt = int(sr * (VORAUS - voraus()))
            if fehlt <= 0: return 0.0
            raus(np.zeros(fehlt, np.float32)); return fehlt / sr

        def mund_zeigen():
            jetzt = time.monotonic() + MUND_VORLAUF_S
            letzt = None
            while mund and mund[0][0] <= jetzt:
                letzt = mund.popleft()
                _, lvl, k = letzt
                if k % 3 == 0 and self.pegel: self.pegel(lvl)
            if letzt is None: return
            t_, lvl, k = letzt
            if t_ - mund_t[0] >= 1.0 / MUND_JE_S - 0.01 or lvl == 0.0:   # höchstens MUND_JE_S je Sekunde (10 ms Spiel: Stücke à 33 ms), immer das neueste Bild
                mund_t[0] = t_; self.senden({"t": "mouth", "lvl": round(lvl, 2), "v": "a"})

        mund_t = [-1e9]                                  # Zeit des zuletzt geschickten Mundbilds
        abbruch = getattr(self, "_abbruch", None)
        if abbruch is None: abbruch = self._abbruch = threading.Event()       # gelöscht wird zu Beginn der Antwort (_neue_antwort)
        self.gespielt = []              # Sätze dieser Antwort, die zu hören waren (gespraech.dazwischen_gehoert: was war schon gesagt?)
        bei_ton = getattr(self, "bei_ton", None)     # dazwischen.Dazwischen.gespielt: jedes Stück mit seiner Hörbar-Zeit
        try:
            while True:
                if abbruch.is_set():                             # „Momo“ dazwischengerufen: sofort still (aplay hart beenden, Rest verwerfen)
                    self.abgebrochen = True
                    try: p.terminate()
                    except Exception: pass
                    _zu(p); mund.clear()
                    while not alles and time.monotonic() - self.abbruch_t < 2.0: holen(0.05)   # der Erzeuger hört gleich auf
                    print("  Ton: Antwort abgebrochen (dazwischengerufen)", flush=True)
                    return hakt, erster
                mund_zeigen()
                if not saetze:
                    if alles: break
                    holen(0.03); stille()                        # auf den nächsten Satz warten
                    continue
                s0 = saetze[0]
                if not spielt:                                   # Satzanfang: warten, bis genug vorgerechnet ist
                    if not s0["fertig"] and len(s0["buf"]) / sr < self._vorlauf(s0["d"]):
                        holen(0.03); stille()
                        continue
                    spielt, i, luecke = True, 0, 0.0
                    if erster is None:                           # erster Ton: Gesicht (+ Antennen) jetzt, nicht vorher
                        jetzt = time.monotonic()
                        erster = jetzt - t_start if t_start else 0.0
                        t_ton = max(jetzt, t_auf + APLAY_AUF) + TON_START
                        if VORLAUF_STILLE > 0: raus(np.zeros(int(sr * VORLAUF_STILLE), np.float32))
                        if beim_start: threading.Timer(t_ton - jetzt, _sicher, (beim_start,)).start()
                        else: self.senden({"t": "face", "expr": "spricht", "fade": 150})
                    self.senden({"t": "say", "ms": int(1000 * max(1.0, s0["d"]))})
                    if s0.get("text"): self.gespielt.append(s0["text"])
                    if s0.get("name"):                           # eigener Name: ab jetzt hörbar, Ende geschätzt (genau beim Satzende)
                        s0["ab"] = t_ton + n_raus / sr
                        self.eigen_name = (s0["ab"], s0["ab"] + s0["d"] * 1.3 + EIGEN_NAME_NACH)
                if len(s0["buf"]) < sl:
                    if s0["fertig"]:                             # Satz zu Ende
                        if len(s0["buf"]):
                            y_, h_ = self._laut(s0["buf"]), t_ton + n_raus / sr
                            raus(y_)
                            if bei_ton:
                                try: bei_ton(y_, h_)
                                except Exception: bei_ton = None
                        if s0.get("ab") is not None: self.eigen_name = (s0["ab"], t_ton + n_raus / sr + EIGEN_NAME_NACH)
                        saetze.pop(0); spielt = False; holen(0)
                        if saetze or not alles: raus(np.zeros(int(sr * SATZ_PAUSE), np.float32))    # es folgt noch ein Satz
                        continue
                    holen(0.03); luecke += stille()              # mitten im Satz leer gelaufen: Stille nachschieben, nicht abreißen lassen
                    if luecke > 0.05: hakt = True
                    continue
                if voraus() >= VORAUS:                           # genug auf Vorrat: kurz warten, weiter rechnen lassen
                    time.sleep(0.004); holen(0); continue
                holen(0)
                stueck, s0["buf"] = s0["buf"][:sl], s0["buf"][sl:]
                hoerbar = t_ton + n_raus / sr
                y_ = self._laut(stueck); raus(y_)
                if bei_ton:
                    try: bei_ton(y_, hoerbar)
                    except Exception: bei_ton = None        # ein Fehler dort darf das Sprechen nicht stören
                r = float(np.sqrt(np.mean(stueck ** 2)))
                spitze = max(spitze * 0.995, r)
                mund.append((hoerbar, min(1.0, (r / spitze) ** 0.7) if spitze > 1e-4 else 0.0, i))
                i += 1
            p.stdin.close()                                      # sofort: aplay spielt den Rest (auch das letzte angebrochene Stück) aus
            while mund:                                          # die letzten Mundbilder: ihr Ton liegt noch im Puffer
                mund_zeigen(); time.sleep(0.004)
            p.wait(timeout=10)
            if getattr(self, "ton_fehler", None) and getattr(p, "returncode", 0) == 0:
                print("  Ton: Ausgabe geht wieder", flush=True); self.E("info", "Ton: Ausgabe geht wieder"); self.ton_fehler = None
        except (BrokenPipeError, subprocess.TimeoutExpired) as e:
            if isinstance(e, subprocess.TimeoutExpired):
                try: p.kill()
                except Exception: pass
            _zu(p)
            grund = _fehlertext(p) or ("aplay hängt" if isinstance(e, subprocess.TimeoutExpired) else "aplay beendet")
            txt = f"Ton: KEINE Ausgabe – {grund}. Lautsprecher (ReSpeaker Lite) am USB prüfen; hilft das nicht: Momo neu starten."
            print("  " + txt, flush=True)
            if not getattr(self, "ton_fehler", None): self.E("fehler", txt)
            self.ton_fehler = (grund, time.time())
        finally:
            _fehlertext(p, zeigen=True)                          # was aplay gemeldet hat (underrun …) wie bisher ins Protokoll
            self.senden({"t": "say_end"})
            if self.pegel: self.pegel(None)
        if hakt: self.rtf *= 1.15                                # nächstes Mal vorsichtiger
        if self._qn and "MOMO_LAUT" not in os.environ:           # Verstärkung nachführen: Sprachpegel → LAUT_ZIEL_RMS
            rms = float(np.sqrt(self._qs / self._qn))
            if rms > 1e-3: self.gain = 0.6 * self.gain + 0.4 * min(LAUT_MAX, max(LAUT_MIN, LAUT_ZIEL_RMS / rms))
        self._spitze, self._qs, self._qn = 0.0, 0.0, 0
        return hakt, erster

    def _laut(self, x):
        """Verstärken, darüber weicher Begrenzer: bis KNIE linear, darüber tanh-Bogen bis höchstens DECKE (kein Knacksen,
        Sprache wird dichter und lauter). Sprachpegel (ohne Pausen) für die Nachführung merken."""
        x = np.asarray(x, np.float32)
        if len(x):
            self._spitze = max(self._spitze, float(np.abs(x).max()))
            n = max(1, getattr(self, "sr", 24000) // 50)
            f = x[:len(x) // n * n].reshape(-1, n) if len(x) >= n else x.reshape(1, -1)
            e = np.mean(f ** 2, axis=1); e = e[e > 1e-4]
            self._qs += float(e.sum()); self._qn += len(e)
        y = x * self.gain
        a = np.abs(y)
        ueber = a > KNIE
        if ueber.any():
            a[ueber] = KNIE + (DECKE - KNIE) * np.tanh((a[ueber] - KNIE) / (DECKE - KNIE))
            y = np.sign(y) * a
        # „Sprich leise“ (volumen, bleibt bis zur nächsten Bitte) mal Lautstärke dieser Antwort (dynamik: ruft er, ist er lauter,
        # redet man leise mit ihm, antwortet er leise; gespraech.sprech_dynamik). Nach dem Begrenzer: der Klang bleibt gleich.
        v = getattr(self, "volumen", 1.0) * getattr(self, "dynamik", 1.0)
        if v != 1.0: y = y * v
        return y.astype(np.float32)

    # ---------------------------------------------------------------- feste Sätze ohne Wartezeit
    def aus_cache(self, satz):
        import hashlib, soundfile as sf
        os.makedirs(CACHE, exist_ok=True)
        # Schlüssel aus dem Text, wie die Stimme ihn bekommt: ändert sich die Aussprache eines Wortes, wird der Satz neu gerechnet
        f = os.path.join(CACHE, hashlib.sha1(aussprache(satz).encode()).hexdigest()[:12] + ".wav")
        if not os.path.exists(f):
            sf.write(f, self.ganz(satz), self.sr)
        x, _ = sf.read(f, dtype="float32")
        return x

    def pegel_db(self, db, start=False):
        """Lautstärke der Stimme in dB gegenüber dem Stand (−15 … 0) setzen. Beim Start vor dem Einmessen; danach
        (Dashboard) gilt der neue Wert sofort: die laufende Verstärkung wird im selben Verhältnis mitgeführt."""
        global LAUT_ZIEL_RMS, LAUT_DB
        try: db = min(0.0, max(-15.0, float(db)))
        except (TypeError, ValueError): return
        if "MOMO_LAUT_RMS" in os.environ: return               # fest eingestelltes Ziel gewinnt
        alt, LAUT_DB = LAUT_ZIEL_RMS, db
        LAUT_ZIEL_RMS = LAUT_ZIEL_BISHER * 10 ** (db / 20)
        if not start and "MOMO_LAUT" not in os.environ and alt > 0:
            self.gain = min(LAUT_MAX, max(LAUT_MIN, self.gain * LAUT_ZIEL_RMS / alt))
        print(f"  Stimme: Lautstärke {db:+.0f} dB (Sprachpegel-Ziel {LAUT_ZIEL_RMS:.3f}" + ("" if start else f", Verstärkung {self.gain:.1f}×") + ")", flush=True)

    def einmessen(self, saetze):
        """Feste Sätze vorrechnen (sofort abspielbar) und die Verstärkung einmessen: mittlerer Sprachpegel → LAUT_ZIEL_RMS."""
        import hashlib
        fehlt = [s for s in saetze if not os.path.exists(os.path.join(CACHE, hashlib.sha1(s.encode()).hexdigest()[:12] + ".wav"))]
        if len(fehlt) > 3:
            print(f"  Stimme rechnet {len(fehlt)} feste Sätze vor (einmalig, etwa {len(fehlt) * 4} s) …", flush=True)
        stuecke = [self.aus_cache(s) for s in saetze]
        if getattr(self, "torch", None) is not None: self.aufraeumen("eingemessen")
        sr = getattr(self, "sr", 24000)
        alle = np.concatenate(stuecke) if stuecke else np.zeros(1, np.float32)
        rms, spitze = _pegel_rms(alle, sr), float(np.abs(alle).max())
        if rms > 1e-3: self.rms_de = rms                # Sprachpegel der deutschen Stimme: Maß für alle anderen Sprachen
        if "MOMO_LAUT" in os.environ: return self.gain
        if rms > 1e-3:
            self.gain = min(LAUT_MAX, max(LAUT_MIN, LAUT_ZIEL_RMS / rms))
        print(f"  Stimme: Verstärkung {self.gain:.1f}× (Sprachpegel {rms:.3f} → Ziel {LAUT_ZIEL_RMS:.3f} = {LAUT_DB:+.0f} dB, Spitze {spitze:.2f}, "
              f"danach {min(DECKE, spitze * self.gain):.2f}, weicher Begrenzer ab {KNIE})")
        return self.gain

    def eigener_name_jetzt(self):
        """True, solange Momo gerade einen Satz mit seinem eigenen Namen spricht (und EIGEN_NAME_NACH s danach)."""
        en = getattr(self, "eigen_name", None)
        return bool(en and en[0] - 0.2 <= time.monotonic() <= en[1])

    def sprich_fest(self, saetze, spricht=None, beim_start=None):
        """Feste Sätze: jeder Satz kommt aus dem Zwischenspeicher (beim ersten Mal wird er gerechnet und abgelegt).
        Vorgerechnete Sätze (einmessen) starten damit ohne Wartezeit."""
        q = queue.Queue()
        t_start = time.monotonic()
        self._neue_antwort()
        alle = self.alle_saetze
        def erzeuger():
            for satz in saetze:
                if not satz.strip(): continue
                alle.append(satz)
                try:
                    x = self.aus_cache(satz)
                except Exception as e:
                    print("  fester Satz:", e); continue
                q.put(("satz", len(x) / self.sr, eigen_name(satz), satz)); q.put(x); q.put(("ende",))
            q.put(None)
        threading.Thread(target=erzeuger, daemon=True).start()
        spricht = None if self.spricht_ev else spricht
        if spricht: spricht.set()
        try:
            hakt, erster = self._abspielen(q, t_start, beim_start)
        finally:
            if spricht: spricht.clear()
        self.zuletzt = {"rtf": 0.0, "erster_ton_s": round(erster or 0, 2), "hakt": hakt, "audio_s": 0.0, "fest": True}

    def sag(self, satz, spricht=None, beim_start=None):
        x = self.aus_cache(satz)
        self._neue_antwort(); self.alle_saetze.append(satz)
        q = queue.Queue(); q.put(("satz", len(x) / self.sr, eigen_name(satz), satz)); q.put(x); q.put(("ende",)); q.put(None)
        spricht = None if self.spricht_ev else spricht
        if spricht: spricht.set()
        try: self._abspielen(q, beim_start=beim_start)
        finally:
            if spricht: spricht.clear()


def _lebt(p):
    f = getattr(p, "poll", None)
    return f is None or f() is None


def _zu(p):
    """Leitung zu einem beendeten aplay schließen (was noch im Schreibpuffer liegt, ist verloren; ohne Meldung)."""
    try: p.stdin.close()
    except Exception: pass


def _fehlertext(p, zeigen=False):
    """Was ein beendetes aplay auf stderr gemeldet hat (letzte Zeile, ohne „aplay: main:831:“). Läuft es noch: ''."""
    if _lebt(p) or getattr(p, "stderr", None) is None: return ""
    try:
        t = p.stderr.read().decode("utf-8", "replace").strip(); p.stderr.close()
    except Exception:
        return ""
    if zeigen and t: sys.stderr.write(t + "\n"); sys.stderr.flush()
    z = t.splitlines()[-1] if t else ""
    return re.sub(r"^aplay: \w+:\d+: ", "", z)[:160]


def aplay_reste(ausser=()):
    """Beendet eigene aplay-Kindprozesse, die noch leben, und gibt ihre Zahl zurück. Aufruf nur mit der Sperre „ausgabe“ in
    aplay wartet dabei auf Daten von der Leitung und beendet sich erst mit dem nächsten Stück oder dem Ende der Leitung.
    Beides kam nie. Es hielt das Tongerät fest, jeder Satz danach scheiterte mit „Device or resource busy“."""
    n, ich = 0, os.getpid()
    try: liste = os.listdir("/proc")
    except OSError: return 0
    for d in liste:
        if not d.isdigit() or int(d) in ausser: continue
        try:
            with open(f"/proc/{d}/stat") as f: st = f.read()
            name, rest = st[st.index("(") + 1:st.rindex(")")], st[st.rindex(")") + 2:].split()
            if name == "aplay" and rest[0] != "Z" and int(rest[1]) == ich:
                os.kill(int(d), signal.SIGKILL); n += 1
        except (OSError, ValueError, IndexError):
            pass
    return n


def _sicher(f):
    try: f()
    except Exception as e: print("  beim_start:", e)


def saetze_teilen(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
