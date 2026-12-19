#!/usr/bin/env python3
"""sprachbefehl_test.py – erster Sprachbefehl am Jetson: „Momo, wackel mit den Antennen“ → Antennen wackeln, Gesicht freut sich.

Kette: ReSpeaker (arecord, 16 kHz, durchgehend) → Sprach-Erkennung per Pegel (VAD) → whisper-server (Modell bleibt
       geladen, large-v3-turbo, Deutsch, GPU) → Schlüsselwörter → Antennen (Feetech-Bus, IDs 40/41) und Gesicht
       (CH340 an CrowPanel J12, JSON-Zeilen, 921600 Bd).
Gesicht zeigt den Zustand: zuhoeren (du sprichst) → denkt (Whisper rechnet) → freude (Befehl) / neugierig (wartet).
Verstehen hier noch über Schlüsselwörter, nicht über das Sprachmodell (nächster Schritt: Werkzeug `antennen` im LLM).

Stufen (jede einzeln prüfbar):
  python3 sprachbefehl_test.py --nur-antennen                    1) Antennen wackeln, ohne Mikro und Whisper
  python3 sprachbefehl_test.py --text "wackel mit den Antennen"  2) ganze Kette ohne Mikro
  python3 sprachbefehl_test.py                                   3) mit Mikro (Strg+C beendet)
  python3 sprachbefehl_test.py --pegel                           Pegel anzeigen (Schwelle einstellen)
"""
import argparse, array, io, json, math, os, re, subprocess, sys, threading, time, unicodedata, urllib.request, uuid, wave

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)

W_SERVER = "/opt/momo/whisper.cpp/build/bin/whisper-server"
# Whisper quantisiert (q5_0, ≈0,6 GB statt 1,6 GB), sonst reicht der Speicher nicht neben Qwen3 und der Stimme. Fällt auf das volle Modell zurück, wenn q5_0 fehlt.
MODELL = next((m for m in ("/opt/momo/modelle/ggml-large-v3-turbo-q5_0.bin", "/opt/momo/modelle/ggml-large-v3-turbo.bin")
               if os.path.exists(m)), "/opt/momo/modelle/ggml-large-v3-turbo.bin")
W_PORT = 8178
ANT_IDS = (40, 41)                  # 40 = antenne_l, 41 = antenne_r (servos_momo.json)
GRAD = 10.0                         # Ausschlag um die Mitte
VID_GESICHT = (0x1A86, 0x7523)      # CH340 am Kopf-Hub → CrowPanel J12
VID_ANTENNEN = (0x1A86, 0x55D3)     # CH343 im Bus-Adapter (A)
RUECK_MAX = 20.0
RATE, BLOCK = 16000, 512            # 32-ms-Blöcke (Fenstergröße von Silero VAD)
# Sprache beginnt über VAD_AN und endet unter VAD_AUS (Hysterese).
VAD_AN = float(os.environ.get("MOMO_VAD_AN", "0.3"))
VAD_AUS = float(os.environ.get("MOMO_VAD_AUS", "0.18"))
STILLE_ENDE = 0.6                   # s Stille = Satz zu Ende
MAX_SATZ = float(os.environ.get("MOMO_MAX_SATZ", "20"))   # s, ohne „Momo“ im Satz (MESSEN: Rechenzeit von Whisper für 20 s am Jetson)
MAX_SATZ_RUF = 8.0                  # s, wenn im Satz „Momo“ im Ton erkannt wurde
WAECHTER_S = 60.0                   # s: so oft prüft der Wächter, ob die Satz-Erkennung noch Sätze liefert

BEFEHLE = [  # (Name, Wortgruppe A, Wortgruppe B) – Treffer, wenn aus A und aus B je ein Wort vorkommt
    ("antennen_wackeln", ("antenne", "fuhler", "ohren"), ("wackel", "wackl", "wedel", "beweg", "schuttel", "wink")),
]
UNSINN = re.compile(r"^\W*(\*.*\*|\[.*\]|\(.*\)|untertitel.*|.*im auftrag des.*|vielen dank.*|danke( schön| sehr)?|"
                    r"okay|ok|so|hm+|ähm+|äh+|mhm|tschüss|bis zum nächsten mal.*|das war'?s( für heute)?.*|"
                    r"bis bald|amen|musik|applaus|lachen)\W*$", re.I)
NICHT_SPRACHE = 0.5                 # Whisper: Wahrscheinlichkeit „keine Sprache“ darüber → verwerfen
MIN_LOGPROB = -0.7                  # mittlere Token-Sicherheit darunter → geraten, verwerfen
LETZTE = {}                         # Werte der letzten Erkennung (für das Protokoll)


PROMPT = "Momo."                  # Wortliste für Whisper (nur Namen); gespraech.wortliste_setzen ergänzt gelernte Schreibweisen


def norm(t):
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def befehl(text):
    t = norm(text)
    for name, a, b in BEFEHLE:
        if any(w in t for w in a) and any(w in t for w in b):
            return name
    return None


def ports():
    from serial.tools import list_ports
    g = a = None
    for p in list_ports.comports():
        if (p.vid, p.pid) == VID_GESICHT: g = p.device
        if (p.vid, p.pid) == VID_ANTENNEN: a = p.device
    if a:                                   # mehrere gleiche Bus-Adapter (Antennen, Arme): den mit ID 40/41 nehmen
        try:
            import antennen
            a = antennen.port_finden() or a
        except Exception as e:
            print("  Antennen: Adapter-Suche:", repr(e)[:80])
    return g, a


class Gesicht:
    def __init__(self, port):
        import serial
        self.s = serial.Serial(port, 921600, timeout=0) if port else None
        self.zuletzt = ""
        self.t = 0.0
        self.fw = None                              # Firmware des Displays (ab 3.6.0 nennt pong sie; davor None)
        if not port:
            print("  Gesicht: CH340 (1a86:7523) nicht gefunden – weiter ohne Gesicht"); return
        time.sleep(0.3); self.s.reset_input_buffer()     # nach dem Öffnen kurz warten, sonst geht die erste Zeile verloren
        rx = b""
        for _ in range(3):
            self.s.write(b'{"t":"ping"}\n'); t0 = time.time()
            while time.time() - t0 < 0.5 and b"pong" not in rx:
                rx += self.s.read(256); time.sleep(0.02)
            if b"pong" in rx: break
        self.antwortet = b"pong" in rx            # hat beim Start geantwortet (für die Überwachung „Display aus“ in gespraech.py)
        m_fw = re.search(rb'"fw"\s*:\s*"(\d+\.\d+\.\d+)"', rx)
        if m_fw: self.fw = m_fw.group(1).decode()
        print("  Gesicht antwortet (ping → pong)" if b"pong" in rx else
              "  Gesicht antwortet NICHT auf ping – Kabel J12 / Funktionsschalter 0 1 prüfen, kopf_check.py laufen lassen")

    def zeige(self, ausdruck, fade=250, immer=False):
        if self.s and (immer or ausdruck != self.zuletzt or time.time() - self.t > 20):   # alle 20 s auffrischen: hält es wach
            self.s.write((json.dumps({"t": "face", "expr": ausdruck, "fade": fade}, separators=(",", ":")) + "\n").encode())
            self.zuletzt, self.t = ausdruck, time.time()

    def lies(self):
        if self.s:
            d = self.s.read(4096)
            for z in d.decode(errors="replace").splitlines():
                if z.strip(): print("  Gesicht meldet:", z.strip())


def antennen_wackeln(port, runden=3):
    from feetech import Bus, R_DREHMOMENT, R_SOLL
    if not port:
        print("  Antennen: Bus-Adapter (1a86:55d3) nicht gefunden – lsusb | grep 55d3"); return False
    bus = Bus(port)
    da = [i for i in ANT_IDS if bus.ping(i)]
    if not da:
        print("  Antennen: keine Antwort von 40/41 – 5 V an der grünen Klemme? Jumper auf B?"); return False
    s = int(GRAD * 4096 / 360)
    for i in da: bus.schreiben(i, R_DREHMOMENT, [1])
    try:
        for _ in range(runden):
            for vz in (1, -1):
                for k, i in enumerate(da):
                    bus.schreiben_u16(i, R_SOLL, 2048 + vz * s * (1 if k == 0 else -1))   # gegengleich
                time.sleep(0.25)
    finally:
        for i in da: bus.schreiben_u16(i, R_SOLL, 2048)
        time.sleep(0.5)
        for i in da: bus.schreiben(i, R_DREHMOMENT, [0])
    print(f"  Antennen {da} gewackelt, wieder auf Mitte, Drehmoment aus")
    return True


def ausfuehren(name, gesicht, ant_port):
    if name == "antennen_wackeln":
        gesicht.zeige("freude", immer=True)
        t0 = time.time()
        antennen_wackeln(ant_port)
        time.sleep(max(0, 1.5 - (time.time() - t0)))    # Freude mindestens 1,5 s sichtbar
        gesicht.zeige("neugierig", 400, immer=True)


# ------------------------------------------------------------------ Hören
def respeaker_karte():
    try:
        for z in open("/proc/asound/cards"):
            m = re.match(r"\s*(\d+)\s+\[(\S+)\s*\]", z)
            if m and re.search(r"respeaker|xvf|lite|seeed|xmos", z, re.I):
                return m.group(2)
    except OSError:
        pass
    return None


def pegel_db(block):
    a = array.array("h", block)
    if not a: return -120.0
    rms = math.sqrt(sum(x * x for x in a) / len(a)) or 1e-9
    return 20 * math.log10(rms / 32768)


def whisper_starten():
    for p in (W_SERVER, MODELL):
        if not os.path.exists(p): sys.exit(f"Fehlt: {p} – erst gehirn_installieren.sh durchlaufen lassen")
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{W_PORT}/", timeout=1); print("whisper-server läuft schon"); return None
    except Exception:
        pass
    logpfad = os.path.join(os.path.expanduser("~"), "whisper_server.log")
    log = open(logpfad, "w")
    befehl = [W_SERVER, "-m", MODELL, "-l", "de", "--host", "127.0.0.1", "--port", str(W_PORT)]
    try:                                    # Flash-Attention spart Rechenpuffer; ältere Fassungen: Schalter -fa, neuere: an
        hilfe = subprocess.run([W_SERVER, "-h"], capture_output=True, text=True, timeout=10)
        hilfe = hilfe.stdout + hilfe.stderr
        if "--flash-attn" in hilfe and "--no-flash-attn" not in hilfe: befehl.append("-fa")
    except Exception:
        pass
    p = subprocess.Popen(befehl, stdout=log, stderr=subprocess.STDOUT)
    print("whisper-server lädt das Modell …", end="", flush=True)
    for _ in range(120):
        time.sleep(0.5)
        if p.poll() is not None:
            log.close()
            try: rest = [z.rstrip() for z in open(logpfad, errors="replace")][-4:]
            except OSError: rest = []
            sys.exit("\nwhisper-server beendet sich. Letzte Zeilen aus ~/whisper_server.log:\n    " + "\n    ".join(rest))
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{W_PORT}/", timeout=1); print(" bereit"); return p
        except Exception:
            print(".", end="", flush=True)
    sys.exit("\nwhisper-server antwortet nicht")


SPRACHEN = {"de": "de", "german": "de", "deutsch": "de", "vi": "vi", "vietnamese": "vi"}
VORHER_VI = False                  # war der letzte verstandene Satz Vietnamesisch?
MEHRSPRACHIG = os.environ.get("MOMO_SPRACHEN", "de,vi") != "de"


# Whisper schreibt „Momo“ oft anders. Diese Schreibweisen gelten als „Momo“.
# „Momi“ ist ein Kosename für Momo. Im Text wird daraus „Momo“, damit Rufen, Ansprache und Gedächtnis gleich laufen;
# LETZTE["kosename"] sagt dem Gespräch, dass er liebevoll so genannt wurde.
KOSENAME = re.compile(r"\b(?:Momi|Mommi|Momie|Momii)\b", re.I)


def name_glatt(text):
    """Kosename und Hörfehler des Namens → „Momo“ (setzt LETZTE["kosename"])."""
    if text and KOSENAME.search(text): LETZTE["kosename"] = "Momi"; text = KOSENAME.sub("Momo", text)
    return RUF.sub("Momo", text or "") if text else text


RUF = re.compile(r"\b(Mom|Mumu|Moumou|Mumou|Momou|Momu|Mumo|Bumu|Nomo|Mohmo|Moomo|Womof?|Momof|Momoh|Mommo|Mo-?Mo|Mo, ?Mo|Mo Mo)\b|(?<=\bhey, )no more\b|(?<=\bhey )no more\b|(?<=\bhey )Mam[ai]\b|(?<=\bhallo )Mam[ai]\b|(?<=\bso, )Mam[ai]\b|(?<=\bbis )Mam[ai]\b", re.I)
VI_UNSINN = re.compile(r"subscribe|ghiền mì gõ|đăng ký kênh|cảm ơn các bạn đã (theo dõi|xem)|hẹn gặp lại|không bỏ lỡ|video hấp dẫn|like và share", re.I)
VI_BUCHSTABEN = re.compile("[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)   # ohne sie ist es kein Vietnamesisch („Bom, vamos lá.“)
RUF_LOGPROB = -1.5                 # ein Satz mit dem Rufnamen darf unsicherer sein als andere (MIN_LOGPROB)


# Namens-Erkennung im Tonsignal (weckwort.py). WECK["im_satz"]: im laufenden/letzten Satz wurde „Momo“ gehört;
# WECK["t"]: wann zuletzt (time.monotonic); WECK["p"]: mit welcher Wahrscheinlichkeit; WECK["cb"]: wird sofort aufgerufen.
# Mikrofon: Der ReSpeaker Lite liefert zwei Kanäle. Bisher mischte ALSA sie zu einem (arecord -c 1); ob beide dasselbe
# tragen, ist nicht belegt (der Hersteller beschreibt die Kanäle der USB-Firmware nicht). Jetzt nimmt Momo beide auf und bildet den einen
# Kanal selbst: "mittel" (wie bisher), "0" oder "1" (Einstellungen „Mikrofon-Kanal“; der Hörtest in gespraech.py misst, welcher besser ist).
# RING hält die letzten Sekunden beider Kanäle für den Hörtest. Es wird nichts davon gespeichert.
KANAELE = int(os.environ.get("MOMO_MIKRO_KANAELE", "2"))
MIKRO = {"kanal": os.environ.get("MOMO_MIKRO_KANAL", "mittel"), "ring": None}
RING_S = 40.0


def ein_kanal(d, kanal=None):
    """Zwei Kanäle (S16_LE, abwechselnd) → einer. kanal: "0", "1" oder "mittel"."""
    a = array.array("h", d[:len(d) // 4 * 4]); kanal = kanal or MIKRO["kanal"]
    if kanal == "0": return a[0::2].tobytes()
    if kanal == "1": return a[1::2].tobytes()
    return array.array("h", [(a[i] + a[i + 1]) >> 1 for i in range(0, len(a), 2)]).tobytes()


WECK = {"an": False, "im_satz": False, "t": -1e9, "p": 0.0, "cb": None, "t_roh": -1e9, "sprache_t": -1e9, "vad": False, "leer": 0}
# Dazwischenreden: det wertet im Lese-Faden jeden Block, während Momo spricht; cb(grund) entscheidet
# (gespraech.dazwischen_gehoert). Hat Momo aufgehört, um zuzuhören, gilt Ton bis offen_bis nicht mehr als „Momo spricht“, und die
# letzten DAZW_VORLAUF Blöcke davor kommen noch einmal in die Warteschlange (der Anfang des Satzes, der ihn unterbrach).
DAZW = {"det": None, "cb": None, "offen_bis": 0.0, "vorlauf_jetzt": False, "fehler": False}
DAZW_VORLAUF = 25                        # Blöcke = 0,8 s vor der Auslösung (der Detektor braucht etwa so lange)


def dazwischen_flag(stumm, t):
    """Gilt dieser Block als „Momo spricht“ (wird beim Hören übergangen)? Nicht mehr, wenn Momo eben aufgehört hat, um zuzuhören."""
    return bool(stumm) and not (t < DAZW.get("offen_bis", 0.0))
GERAEUSCH = None                    # geraeusche.Ohr: bekommt jeden Tonblock ohne Momos eigene Stimme (gesetzt von gespraech.geraeusch_faden)
WECK_SPRACHE_S = 2.0                # s: ein Treffer der Namens-Erkennung zählt nur, wenn die Sprach-Erkennung in dieser Zeit Sprache gehört hat
WECK_VAD = 0.2                      # ab dieser Wahrscheinlichkeit gilt ein Fenster dafür als Sprache (unter der Satz-Grenze VAD_AN). MESSEN
SPRACHEN = {"de": "german", "en": "english", "es": "spanish", "fr": "french", "it": "italian", "pt": "portuguese", "nl": "dutch", "vi": "vietnamese"}
_NAME_ZU_CODE = {v: k for k, v in SPRACHEN.items()}
AKTIV = "de"                       # Sprache des laufenden Gesprächs (setzt gespraech.py): wird dann zuerst versucht
ZIEL_SICHER = -0.3                 # MESSEN: so sicher muss Whisper beim Übungswort sein, damit der deutsche Vergleich entfällt
ZIEL = ""                          # im Sprach-Unterricht: das Wort, das nachgesprochen werden soll (setzt gespraech.lektion_sagen)
# Sätze, die Whisper bei Musik und Geräusch erfindet (Abspann-Texte aus Videos), je Sprache
FREMD_UNSINN = re.compile(r"thanks? (you )?for watching|subscribe|see you (next time|in the next)|subt[ií]tulos|amara\.org|gracias por ver|"
                          r"sous-titres|merci d'avoir regard|sottotitoli|grazie per (la visione|aver guardato)|legendas|obrigad[oa] por assistir", re.I)


# Fremdsprache am Text erkennen. Gemessen im Rechner mit echten Sätzen
# (FLEURS, je 8 in Vietnamesisch, Englisch, Spanisch, Französisch): Der Deutsch-Durchgang schreibt den fremden Satz selbst hin, in der
# fremden Sprache und mit hoher Sicherheit (−0,01 bis −0,56). Er wurde darum nie verworfen, der zweite Durchgang lief nie, und der Satz
# galt als Deutsch: Momo antwortete deutsch mit deutscher Stimme. Jetzt: Steht im Text des Deutsch-Durchgangs kein einziges deutsches
# Wort (oder stehen vietnamesische Zeichen darin), ist das ein Verdacht. Vietnamesisch gilt dann sofort; sonst erkennt Whisper die
# Sprache in einem zweiten Durchgang selbst (≈ 1,5 s mehr). Geprüft an den Texten von FLEURS: von 147 deutschen Sätzen kein Verdacht,
# von 149 vietnamesischen, 150 englischen, 150 spanischen und 137 französischen bei jedem. Kurze deutsche Sätze ohne ein solches Wort
# („Momo, Licht an!“) kosten einen zweiten Durchgang, bleiben aber deutsch.
DE_WOERTER = frozenset(("der das den dem ein eine einen einem einer und oder aber ist sind bin bist habe hast haben wird ich du er sie wir ihr mir mich dir dich "
                        "nicht kein keine wie wer wo wann warum auf mit von zu zum zur für im auch noch schon mal doch ja nein bitte heute kann kannst sich nur sehr "
                        "mehr dann wenn dass weil gibt mach sag spiel dieser diese dieses jetzt hier dort immer wieder etwas alles viele gegen ohne bis nach über "
                        "unter vor zwischen wurde wurden waren hatte hatten können müssen soll sollte will wollen machen gehen kommen sehen wissen sagen gut neu "
                        "groß klein jahr jahre zeit uhr geht läuft sieht weiß gerade einmal zwei drei vier fünf als werden durch bei aus um seine ihre sein mein "
                        "dein unser euch uns ihm ihn ihnen wäre hätte würde könnte "
                        "danke dankeschön hallo tschüss genau gerne gern klar schön prima stimmt richtig natürlich morgen nee").split())   # 23.11.: kurze Antworten
VI_EIGEN = re.compile("[ăđơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)      # ohne â, ê, ô, à, é: die gibt es auch französisch


def fremd_verdacht(text):
    """Sieht der Text des Deutsch-Durchgangs nach einer anderen Sprache aus? → "vi" (vietnamesische Zeichen), "?" (kein deutsches Wort) oder None."""
    t = (text or "").lower(); w = re.findall(r"[^\W\d_]+", t)
    if len(w) >= 2 and len(VI_EIGEN.findall(t)) >= 2: return "vi"
    if len(w) < 3: return None
    n = sum(1 for x in w if x in DE_WOERTER)
    if n == 0 and len(w) <= 6 and not englisch_belegt(t) and sum(1 for x in w if DE_FORM.search(x)) * 2 >= len(w): return None
    return "?" if n == 0 or (len(w) >= 8 and n / len(w) < 0.1) else None


DE_FORM = re.compile(r"[äöüß]|sch|ch|tz|pf|ei|ie|eu|au|(en|er|el|st|ung|ig|lich|heit|keit|chen)$")


AUCH_ENGLISCH = frozenset(("will", "um", "er", "bin"))


def deutsch_belegt(text):
    w = re.findall(r"[^\W\d_]+", (text or "").lower())
    n = sum(1 for x in w if x in DE_WOERTER and x not in AUCH_ENGLISCH)
    return n >= 2 or (n >= 1 and n / len(w) >= 0.2)


# Umgekehrt: Einen englischen Satz schreibt der Deutsch-Durchgang englisch hin, fast genauso sicher wie der englische. Mit der Regel „Englisch nur mit 0,1 Vorsprung“ galt er dann als deutsch, und
# Momo schaltete mitten im englischen Gespräch zurück. Stehen darin englische Wörter, war er englisch. Auch für die Stimme (stimme.py).
EN_WOERTER = frozenset(("the and is are you your i i'm it's it what how why who where when to of that this with for have has had not don't "
                        "do does did can can't my we they he she me our their be were just about there here would could should "
                        "let's let think know really yes yeah thank thanks please doing going like already tell give show want need play look "
                        "lets whats thats dont cant didnt isnt youre theyre ive").split())       # ohne Apostroph: so kamen sie bis 23.11. aus gespraech.sauber


def englisch_belegt(text):
    w = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", (text or "").lower())
    n = sum(1 for x in w if x in EN_WOERTER)
    return n >= 2 or (n >= 1 and n / len(w) >= 0.25)


# Diagnose „er ghostet“.
SCHWACH_HOEREN = int(os.environ.get("MOMO_SCHWACH_HOEREN", "0"))
_sw = {"n": 0}


def schwach_hoeren(ton, p):
    try: tx, lp = _anfrage(bytes(ton), "de", still="werte")
    except Exception as e: tx, lp = f"(Fehler {type(e).__name__})", None
    print(f"  Hören: schwach erkannter Ton ({len(ton) / 2 / RATE:.1f} s, Sprach-Erkennung höchstens {p:.2f}): Whisper versteht darin "
          + (f"„{tx}“ (Sicherheit {lp})" if tx else "nichts"), flush=True)


def _zweitsprache(pcm, lp_de, vergleichen=True):
    """Deutsch ging nicht (oder der Text sieht nicht deutsch aus: vergleichen=False): Whisper die Sprache selbst erkennen lassen.
    Gilt nur, wenn es klar passt. → (text, code) oder ("", "de")."""
    t = _anfrage(pcm, "auto"); z = dict(LETZTE)
    lp = z.get("logprob") if z.get("logprob") is not None else -9.0
    code = str(z.get("roh_sprache") or "").lower()
    code = _NAME_ZU_CODE.get(code, code)
    LETZTE["vergleich"] = f"de {lp_de:.2f} / {code or '?'} {lp:.2f}"
    if not t or code not in SPRACHEN or code == "de": return "", "de"
    if lp < -0.5 or (vergleichen and lp <= lp_de + 0.2) or len(t.split()) < (2 if code == AKTIV else 3): return "", "de"
    if code == "vi" and (VI_UNSINN.search(t) or len(VI_BUCHSTABEN.findall(t)) < 2): return "", "de"
    if code != "vi" and FREMD_UNSINN.search(t): return "", "de"
    return t, code


def entrauschen(pcm, immer=False):
    """Gleichmäßiges Rauschen aus dem Satz nehmen (rauschfilter.py), wenn MOMO_RAUSCHFILTER=1 (oder immer=True für den Vergleich).
    Fehlt das Modul oder geht etwas schief, kommt der Ton unverändert zurück."""
    try:
        import rauschfilter
        if immer or rauschfilter.MODUS == "1": return rauschfilter.filtern(pcm)
    except Exception as e:
        if not LETZTE.get("filter_fehler"): LETZTE["filter_fehler"] = True; print("  Rauschfilter aus:", repr(e)[:100], flush=True)
    return pcm


# Eigenlärm.
GEFILTERT_ZUERST = os.environ.get("MOMO_GEFILTERT_ZUERST", "1") == "1"    # bei Eigenlärm gleich gefiltert hören
EIGENLAERM = lambda: False          # gespraech.py setzt das: Servos unter Strom, Kopf bewegt, Momo steht/läuft, Lüfter hoch


def erkennen(pcm, sprache=None):
    """Satz verstehen. Zuerst immer als Deutsch. Nur wenn Deutsch nicht passt (verworfen) und MOMO_SPRACHEN es erlaubt, erkennt
    Whisper die Sprache selbst (Englisch, Spanisch, Französisch, Italienisch, Portugiesisch, Niederländisch, Vietnamesisch);
    das gilt nur, wenn es klar passt (logprob ≥ −0,5, mindestens 3 Wörter). Läuft das Gespräch schon in einer anderen Sprache
    (AKTIV), wird diese zuerst versucht und mit Deutsch verglichen."""
    global VORHER_VI
    pcm = entrauschen(pcm)
    if sprache:
        text = _anfrage(pcm, sprache); LETZTE["sprache"] = sprache; return name_glatt(text)
    erkannt = "de"
    if MEHRSPRACHIG and AKTIV != "de" and AKTIV in SPRACHEN:
        # Im Unterricht hört Whisper die Zielsprache mit dem Übungswort als Vorgabe.
        t_a = _anfrage(pcm, AKTIV, **({"prompt": ZIEL} if ZIEL else {})); a = dict(LETZTE)
        lp_a = a.get("logprob") if a.get("logprob") is not None else -9.0
        if ZIEL and t_a and lp_a >= ZIEL_SICHER and ziel_naehe(t_a, ZIEL) >= 0.9:      # klar nachgesprochen: der deutsche Durchgang (≈ 0,9 s) bringt nichts
            VORHER_VI = AKTIV == "vi"
            LETZTE.update(sprache=AKTIV, versuche=[t_a], vergleich=f"nur {AKTIV} {lp_a:.2f}, Übungswort getroffen")
            return name_glatt(t_a)
        text = _anfrage(pcm, "de"); de = dict(LETZTE)
        lp_de = de.get("logprob") if de.get("logprob") is not None else -9.0
        n_a, n_de = (ziel_naehe(t_a, ZIEL), ziel_naehe(text, ZIEL)) if ZIEL and t_a else (0.0, 0.0)
        # die Zielsprache trifft das Übungswort besser als der deutsche Durchgang; Whisper kann die Vorgabe bei unklarem Ton auch einfach
        # wiederholen, darum nur mit brauchbarer Sicherheit (am Gerät lagen vietnamesische Versuche bei −0,65 bis −0,82; # MESSEN)
        nah_ = n_a >= 0.5 and n_a > n_de and lp_a >= -1.0
        de_ = not nah_ and deutsch_belegt(text)
        en_ = not nah_ and not de_ and AKTIV == "en" and englisch_belegt(text)
        if t_a and (nah_ or (not de_ and (en_ or not text or lp_a >= lp_de + 0.1) and not (AKTIV == "vi" and VI_UNSINN.search(t_a)) and not FREMD_UNSINN.search(t_a))):
            text, erkannt = t_a, AKTIV; LETZTE.clear(); LETZTE.update(a)
        LETZTE["vergleich"] = f"de {lp_de:.2f} / {AKTIV} {lp_a:.2f}" + (", nah am Übungswort" if nah_ else "") + (", deutsche Wörter gehört" if de_ else ", englische Wörter gehört" if en_ else "")
        if ZIEL: LETZTE["versuche"] = [t_a, de.get("text") or ""]
    else:
        try: laerm_ = bool(EIGENLAERM()) and GEFILTERT_ZUERST
        except Exception: laerm_ = False
        gef0 = entrauschen(pcm, immer=True) if laerm_ else pcm
        if gef0 is not pcm:
            text = _anfrage(gef0, "de"); de = dict(LETZTE, gefiltert="Eigenlärm") if text else dict(LETZTE)
            if text: LETZTE.clear(); LETZTE.update(de)
            elif str(de.get("verworfen", "")).startswith("unsicher"):
                t_u = _anfrage(pcm, "de"); u_ = dict(LETZTE)
                print(f"  Eigenlärm: Satz ungefiltert noch einmal gehört: „{t_u or u_.get('text', '')}“ ({u_.get('logprob')}, gefiltert {de.get('logprob')})"
                      + ("" if t_u else " – weiter unsicher"), flush=True)
                if t_u: text, de = t_u, u_
                LETZTE.clear(); LETZTE.update(de)
            laerm_ = False                               # der alte Weg unten nicht noch einmal
        else:
            text = _anfrage(pcm, "de")
            de = dict(LETZTE)
        if not text and str(de.get("verworfen", "")).startswith("unsicher") and not GEFILTERT_ZUERST:
            try: laerm_ = bool(EIGENLAERM())
            except Exception: laerm_ = False
            if laerm_:
                gef_ = entrauschen(pcm, immer=True)
                if gef_ is not pcm:
                    t_f = _anfrage(gef_, "de"); f_ = dict(LETZTE)
                    print(f"  Eigenlärm: Satz gefiltert noch einmal gehört: „{t_f or f_.get('text', '')}“ ({f_.get('logprob')}, vorher {de.get('logprob')})"
                          + ("" if t_f else " – weiter unsicher"), flush=True)
                    if t_f: text, de = t_f, dict(f_, gefiltert="Eigenlärm"); LETZTE.clear(); LETZTE.update(de)
                    else: LETZTE.clear(); LETZTE.update(de)
        lp_de = de.get("logprob") if de.get("logprob") is not None else -9.0
        # Eine andere Sprache nur versuchen, wenn Deutsch gar nicht ging (verworfen): der zweite Durchgang kostet ≈ 1,5 s.
        geraeusch_ = str(de.get("verworfen", "")).startswith(("Wiederholungs-Schleife", "keine Sprache"))
        if MEHRSPRACHIG and not text and geraeusch_:
            pass
        elif MEHRSPRACHIG and not text:
            t2, code = _zweitsprache(pcm, lp_de); vergleich = LETZTE.get("vergleich")
            if t2: text, erkannt = t2, code
            else: LETZTE.clear(); LETZTE.update(de)
            LETZTE["vergleich"] = vergleich
        elif MEHRSPRACHIG:                                  # Deutsch „ging“, aber der Text ist nicht deutsch (siehe fremd_verdacht)
            v = fremd_verdacht(text)
            if v == "vi" and not VI_UNSINN.search(text): erkannt = "vi"
            elif v == "?":
                t2, code = _zweitsprache(pcm, lp_de, vergleichen=False); vergleich = LETZTE.get("vergleich")
                if t2: text, erkannt = t2, code
                else: LETZTE.clear(); LETZTE.update(de)
                LETZTE["vergleich"] = vergleich
    if VI_UNSINN.search(text or ""): text, erkannt = "", "de"      # Whisper erfindet das bei Geräusch, auch im deutschen Durchgang
    VORHER_VI = erkannt == "vi"
    LETZTE["sprache"] = erkannt
    return name_glatt(text)


def ziel_naehe(text, ziel):
    """Buchstaben-Ähnlichkeit 0..1 ohne Ton- und Sonderzeichen (für die Wahl zwischen Ziel- und deutscher Fassung im Unterricht)."""
    import difflib, unicodedata
    f = lambda s: "".join(c for c in unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d")) if c.isalpha() and not unicodedata.combining(c))
    a, b = f(text), f(ziel)
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


# Hörfenster passend zur Satzlänge. Whisper rechnet sonst immer
# 30 s (1500 Schritte), egal wie kurz der Satz ist: 1,3 s bei vollem GPU-Takt, 3,1 s im 25-W-Modus (408 MHz).
HOER_FENSTER_AN = os.environ.get("MOMO_HOER_FENSTER", "1") == "1"
HOER_FENSTER_MIN = 768


def hoer_fenster(sekunden):
    """Schritte (50 je Sekunde) für einen Satz dieser Länge; 0 = volles Fenster (lange Sätze)."""
    n = max(HOER_FENSTER_MIN, int(sekunden * 50) + 64)
    return 0 if n >= 1400 else n


def schleife(text):
    """Steht derselbe Satz dreimal hintereinander da? So sieht es aus, wenn Whisper sich im kleinen Hörfenster verfängt."""
    s = [norm(x) for x in re.split(r"[.!?]+", text or "") if x.strip()]
    return any(s[i] == s[i + 1] == s[i + 2] for i in range(len(s) - 2))


def _anfrage(pcm, sprache, still=False, audio_ctx=0, prompt=None, voll=False):
    selbst = HOER_FENSTER_AN and not audio_ctx and not voll and sprache != "vi"      # Vietnamesisch im kleinen Fenster ist nicht gemessen
    if selbst: audio_ctx = hoer_fenster(len(pcm) / 2 / RATE)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm)
    grenze = uuid.uuid4().hex
    teile = []
    for k, v in (("response_format", "verbose_json"), ("temperature", "0.0"), ("language", sprache), ("suppress_nst", "true"),
                 ("no_context", "true"), ("temperature_inc", "0.0"),
                 # Nur Namen als Wortliste. Der frühere Satz-Prompt („Momo ist ein kleiner Roboter … Antennen“) kam bei
                 # Geräuschen als Halluzination zurück („Er ist ein kleiner Roboter“, „So, ich habe ihn gebaut“).
                 ("prompt", prompt or PROMPT)) + ((("audio_ctx", str(int(audio_ctx))),) if audio_ctx else ()):
        # audio_ctx (nur zum Messen, gespraech.hoer_vergleich): kleineres Hörfenster als die vollen 30 s (1500) rechnet schneller
        teile.append(f"--{grenze}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    teile.append(f"--{grenze}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"satz.wav\"\r\n"
                 f"Content-Type: audio/wav\r\n\r\n".encode() + buf.getvalue() + b"\r\n")
    teile.append(f"--{grenze}--\r\n".encode())
    req = urllib.request.Request(f"http://127.0.0.1:{W_PORT}/inference", data=b"".join(teile),
                                 headers={"Content-Type": f"multipart/form-data; boundary={grenze}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        antwort = json.loads(r.read().decode())
    if selbst and audio_ctx and schleife(antwort.get("text")): return _anfrage(pcm, sprache, still, 0, prompt, voll=True)
    if still:                                                       # nur der Text, LETZTE bleibt unberührt (Selbsttest der Stimme)
        tx = " ".join(antwort.get("text", "").split())
        if still == "werte":                                        # dazu Whispers Sicherheit (Kanal-Vergleich in gespraech.py)
            lp_ = [x["avg_logprob"] for x in antwort.get("segments", []) if isinstance(x, dict) and isinstance(x.get("avg_logprob"), (int, float))]
            return tx, (round(sum(lp_) / len(lp_), 2) if lp_ else None)
        return tx
    text = pruefen_text(antwort)
    LETZTE["roh_sprache"] = antwort.get("detected_language") or antwort.get("language") or sprache
    return text


def pruefen_text(antwort):
    """Text aus der Whisper-Antwort; leer, wenn Whisper selbst unsicher ist (keine Sprache / geraten)."""
    import unicodedata                      # ä als ein Zeichen (NFC), sonst greift die Liste oben nicht
    text = unicodedata.normalize("NFC", " ".join(antwort.get("text", "").split()))
    seg = [x for x in antwort.get("segments", []) if isinstance(x, dict)]
    ns = [x["no_speech_prob"] for x in seg if isinstance(x.get("no_speech_prob"), (int, float))]
    lp = [x["avg_logprob"] for x in seg if isinstance(x.get("avg_logprob"), (int, float))]
    LETZTE.clear(); LETZTE.update(text=text, nicht_sprache=round(min(ns), 2) if ns else None,
                                  logprob=round(sum(lp) / len(lp), 2) if lp else None)
    if ns and min(ns) > NICHT_SPRACHE: LETZTE["verworfen"] = f"keine Sprache ({min(ns):.2f})"; return ""
    w = re.findall(r"\w+", text.lower())
    if len(w) >= 8 and len(set(w)) / len(w) < 0.4:           # „Du, du, du, du …“, „Vamos lá. Vamos lá. …“: Whisper hängt in einer Schleife
        LETZTE["verworfen"] = "Wiederholungs-Schleife"; return ""
    grenze_lp = RUF_LOGPROB if (RUF.search(text) or re.search(r"\bmomo\b", text, re.I) or WECK["im_satz"] or time.monotonic() < WECK.get("ruf_bis", -1e9)) else MIN_LOGPROB    # wer „Momo“ ruft, wird eher gehört
    if lp and sum(lp) / len(lp) < grenze_lp: LETZTE["verworfen"] = f"unsicher (logprob {sum(lp) / len(lp):.2f})"; return ""
    return text


# Spricht gerade jemand?. Die Satz-Erkennung unten läuft nur, wenn die
# Hör-Schleife den nächsten Satz abholt – während Momo denkt, steht sie. Darum prüft der Lese-Faden jeden Block selbst mit einer eigenen Silero-Instanz
# (≈ 1 ms je 32 ms Ton); Blöcke, während Momo selbst spricht, zählen nicht. spricht_jemand() sagt Momo, ob er mit dem Reden warten soll.
JETZT = {"t": -1e9, "vad": None}
JETZT_VAD = 0.5                       # Wahrscheinlichkeit „Sprache“, ab der ein Block als „spricht gerade“ zählt (über der Satz-Grenze 0,3; MESSEN)
JETZT_BLOECKE = 3


# Eigenecho messen. Während Momo spricht,
# wertet die Satz-Erkennung das Mikrofon nicht aus – wie laut er sich selbst hört, stand bisher nirgends. Je Satz von Momo: Pegel im Mikrofon während
# er spricht, Pegel des Raums in den 3 s davor, Anteil der Blöcke, in denen die Sprach-Erkennung Sprache hört. Hört er sich kaum (Echo-Unterdrückung
# des ReSpeaker wirkt), liegt der Pegel nah am Raum und der Anteil nahe 0. Alle ECHO_ZUSAMMEN Sätze eine Zusammenfassung. Nur Zahlen, kein Ton.
ECHO_MESS = {"vor": __import__("collections").deque(maxlen=int(3.0 * RATE / BLOCK)), "an": [], "vad": None, "war": False, "liste": [],
             "vor_k": __import__("collections").deque(maxlen=int(3.0 * RATE / BLOCK)), "an_k": [], "liste_k": []}
# Eigenecho je Kanal. Laut XMOS liegt auf Kanal 0 das Signal für
# die Spracherkennung (ASR) und auf Kanal 1 das für Telefonate; Seeed nennt im Forum für Kanal 1 einmal die Referenz der Echo-Unterdrückung,
# einmal ein rohes Mikrofon. Momo mischt beide („mittel“). Ist Kanal 1 Referenz oder roh, hört Momo sich über diesen Kanal in voller Lautstärke.
# Je Satz von Momo stehen darum die Werte beider Kanäle einzeln im Protokoll, dazu der Gleichlauf der Kanäle (1 = gleich).
ECHO_ZUSAMMEN = 20
ECHO_MIN_S = 0.8                      # kürzere Sätze zählen nicht (zu wenig Blöcke)


def _block_db(block):
    import numpy as _np
    a = _np.frombuffer(block, _np.int16).astype(_np.float32) / 32768
    return float(20 * _np.log10(_np.sqrt((a * a).mean()) + 1e-9)) if len(a) else -120.0


def eigenecho_auswerten(an, vor):
    """an: [(dB, Sprache-Wahrscheinlichkeit)] während Momo sprach; vor: [dB] davor. → dict oder None."""
    import statistics as _st
    if len(an) * BLOCK / RATE < ECHO_MIN_S or len(vor) < 10: return None
    import math as _m
    mic = 10 * _m.log10(sum(10 ** (d / 10) for d, _ in an) / len(an)); raum = _st.median(vor)      # Mikrofon: mittlere Leistung (Sprechpausen zählen mit), Raum: Median
    sprache = sum(1 for _, p in an if p >= JETZT_VAD) / len(an)
    return {"mikro_db": round(mic, 1), "raum_db": round(raum, 1), "abstand_db": round(mic - raum, 1), "sprache": round(sprache, 2), "s": round(len(an) * BLOCK / RATE, 1)}


def _kanal_db(stereo):
    """Beide Kanäle (S16_LE, abwechselnd) → (dB Kanal 0, dB Kanal 1, Produktsumme, Energie 0, Energie 1) für den Gleichlauf."""
    import numpy as _np
    a = _np.frombuffer(stereo[:len(stereo) // 4 * 4], _np.int16).reshape(-1, 2).astype(_np.float64) / 32768
    e0, e1 = float((a[:, 0] ** 2).sum()), float((a[:, 1] ** 2).sum())
    n = max(1, len(a))
    return 10 * _np.log10(e0 / n + 1e-12), 10 * _np.log10(e1 / n + 1e-12), float((a[:, 0] * a[:, 1]).sum()), e0, e1


def eigenecho_kanaele(an_k, vor_k):
    """an_k: [(dB0, dB1, Σxy, Σx², Σy²)] während Momo sprach, vor_k: dasselbe davor. → dict oder None."""
    import statistics as _st, math as _m
    if len(an_k) * BLOCK / RATE < ECHO_MIN_S or len(vor_k) < 10: return None
    w = {}
    for i, k in ((0, "0"), (1, "1")):
        mic = 10 * _m.log10(sum(10 ** (x[i] / 10) for x in an_k) / len(an_k)); raum = _st.median(x[i] for x in vor_k)
        w["abstand_" + k] = round(mic - raum, 1); w["mikro_" + k] = round(mic, 1)
    sxy, sxx, syy = sum(x[2] for x in an_k), sum(x[3] for x in an_k), sum(x[4] for x in an_k)
    w["gleichlauf"] = round(sxy / _m.sqrt(sxx * syy), 2) if sxx > 0 and syy > 0 else 0.0
    return w


def eigenecho_block(block, momo_spricht, stereo=None):
    m = ECHO_MESS
    try:
        if stereo is not None:
            if momo_spricht: m["an_k"].append(_kanal_db(stereo))
            elif not m["war"]: m["vor_k"].append(_kanal_db(stereo))
        if momo_spricht:
            p = 0.0
            import vad
            if vad._S is not None:
                if m["vad"] is None: m["vad"] = vad.Strom(RATE)
                p = m["vad"].fenster(block)
            m["an"].append((_block_db(block), p)); m["war"] = True
            return
        if m["war"]:                                            # Momo hat eben aufgehört: diesen Satz auswerten
            m["war"] = False
            w = eigenecho_auswerten(m["an"], list(m["vor"])); m["an"] = []
            if not w: m["an_k"] = []
            if m["vad"] is not None: m["vad"].neu()
            if w:
                m["liste"].append(w)
                print(f"  Eigenecho: Mikrofon {w['mikro_db']} dB, während Momo {w['s']} s sprach (Raum davor {w['raum_db']} dB, Abstand {w['abstand_db']} dB); "
                      f"Sprach-Erkennung hört ihn in {round(100 * w['sprache'])} % der Blöcke", flush=True)
                wk = eigenecho_kanaele(m["an_k"], list(m["vor_k"]))
                if wk:
                    m["liste_k"].append(wk)
                    print(f"  Eigenecho je Kanal: Kanal 0 {wk['mikro_0']} dB (Abstand {wk['abstand_0']} dB), Kanal 1 {wk['mikro_1']} dB (Abstand {wk['abstand_1']} dB), "
                          f"Gleichlauf {wk['gleichlauf']:.2f}; eingestellt: {MIKRO.get('kanal')}", flush=True)
                    if len(m["liste_k"]) % ECHO_ZUSAMMEN == 0:
                        import statistics as _st2
                        l = m["liste_k"][-ECHO_ZUSAMMEN:]; a0, a1 = _st2.median(x["abstand_0"] for x in l), _st2.median(x["abstand_1"] for x in l)
                        rat = ("Kanal 0 hört Momo deutlich leiser: Mikrofon-Kanal 0 einstellen und Hörtest machen" if a1 - a0 >= 10 else
                               "Kanal 1 hört Momo deutlich leiser: Mikrofon-Kanal 1 einstellen und Hörtest machen" if a0 - a1 >= 10 else
                               "beide Kanäle hören Momo etwa gleich laut: Echo-Unterdrückung der Firmware wirkt auf keinem Kanal besser")
                        print(f"  Eigenecho je Kanal, letzte {len(l)} Sätze: Abstand Kanal 0 {a0:.1f} dB, Kanal 1 {a1:.1f} dB, Gleichlauf "
                              f"{_st2.median(x['gleichlauf'] for x in l):.2f} – {rat}", flush=True)
                m["an_k"] = []
                if len(m["liste"]) % ECHO_ZUSAMMEN == 0:
                    import statistics as _st
                    l = m["liste"][-ECHO_ZUSAMMEN:]
                    print(f"  Eigenecho, letzte {len(l)} Sätze: Abstand zum Raum im Mittel {_st.median(x['abstand_db'] for x in l):.1f} dB, "
                          f"Sprache im Mikrofon in {round(100 * _st.median(x['sprache'] for x in l))} % der Blöcke "
                          f"(unter 6 dB und unter 10 %: Echo-Unterdrückung wirkt; über 15 dB und über 50 %: Momo hört sich laut)", flush=True)
            return
        m["vor"].append(_block_db(block))
    except Exception:
        m["vad"] = None


def jetzt_pruefen(block, momo_spricht, stereo=None):
    eigenecho_block(block, momo_spricht, stereo)
    if momo_spricht: return
    try:
        import vad
        if vad._S is None: return
        if JETZT["vad"] is None: JETZT["vad"] = vad.Strom(RATE)
        if JETZT["vad"].fenster(block) >= JETZT_VAD:
            JETZT["n"] = JETZT.get("n", 0) + 1
            if JETZT["n"] >= JETZT_BLOECKE: JETZT["t"] = time.monotonic()
        else: JETZT["n"] = 0
    except Exception:
        JETZT["vad"] = None


def spricht_jemand(ruhe=0.5):
    """Hat in den letzten ruhe s jemand gesprochen (nicht Momo)?"""
    return time.monotonic() - JETZT["t"] < ruhe


def rueckstand_s():
    """Wie viele Sekunden Ton ohne Momos Stimme warten gerade im Lese-Puffer (gespraech: Fernsehsätze auslassen, wenn das Hören hinterherhängt)?"""
    q = MIKRO.get("q")
    if q is None: return 0.0
    with q.mutex: n = sum(1 for x in q.queue if x is not None and not x[1])
    return n * BLOCK / RATE


def weck_nachgezogen(max_s=0.5):
    """Wartet höchstens max_s, bis die Namens-Erkennung (eigener Faden) jeden bisher gelesenen Block geprüft hat. Wird der Rückstand schnell
    abgearbeitet, liest diese Schleife schneller, als die Namens-Erkennung rechnet (2,7 ms je Block); ohne Warten wäre „Momo“ am Satzende
    womöglich noch nicht gemeldet. → True, wenn sie fertig ist."""
    if not WECK.get("an"): return True                  # keine Namens-Erkennung (oder ihr Faden ist ausgefallen): nichts zu warten
    t0 = time.monotonic()
    while WECK.get("fertig", 0) < WECK.get("rein", 0) and time.monotonic() - t0 < max_s: time.sleep(0.005)
    return WECK.get("fertig", 0) >= WECK.get("rein", 0)


def rueckstand_kuerzen(q, grenze_s=None):
    """Kürzt den aufgestauten Ton im Lese-Puffer, nachdem Momo gedacht und gesprochen hat. → (Rückstand, weg_momo, weg_mensch) in Blöcken."""
    grenze = int((RUECK_MAX if grenze_s is None else grenze_s) * RATE / BLOCK)
    with q.mutex:
        d_ = q.queue; vorher = len(d_)
        neu, weg_m, vor_st = [], 0, False
        for x in d_:
            st = x is not None and x[1]
            if st and vor_st: weg_m += 1; continue
            vor_st = st; neu.append(x)
        weg_e = max(0, sum(1 for x in neu if x is not None and not x[1]) - grenze)
        if weg_e:
            raus, neu2 = 0, []
            for x in neu:
                if raus < weg_e and x is not None and not x[1]: raus += 1; continue
                neu2.append(x)
            neu = neu2
        if weg_m or weg_e:
            d_.clear(); d_.extend(neu); q.not_full.notify_all()
    return vorher, weg_m, weg_e


MIKRO_VERSUCHE, MIKRO_PAUSE_S = 60, 0.5             # so oft und in diesem Abstand das Mikrofon neu öffnen (zusammen 30 s)


def saetze(karte, schwelle, nur_pegel=False, stumm=None):
    """Liefert ('start', None) beim Sprechbeginn und ('satz', pcm) am Satzende (16 kHz mono, S16)."""
    def oeffnen():
        return subprocess.Popen(["arecord", "-q", "-D", f"plughw:CARD={karte},DEV=0", "-f", "S16_LE", "-r", str(RATE),
                                 "-c", str(KANAELE), "-t", "raw"], stdout=subprocess.PIPE, bufsize=0)
    rec, zu = oeffnen(), threading.Event()             # zu: die Hörschleife ist zu Ende, nichts mehr neu öffnen
    import collections as _c, time as _tr
    try: import echo as _echo
    except Exception: _echo = None
    MIKRO["ring"] = _c.deque(maxlen=int(RING_S * RATE / BLOCK))
    # Eigener Lesefaden: arecord wird ständig geleert, auch während Momo denkt oder spricht (sonst „overrun!!!“).
    import queue
    q = queue.Queue(maxsize=2000)
    MIKRO["q"] = q                                      # für rueckstand_s
    zuletzt = _c.deque(maxlen=DAZW_VORLAUF)
    def lesen():
        nonlocal rec
        fehl = 0
        while True:
            d = rec.stdout.read(BLOCK * 2 * KANAELE)
            if not d:
                # Mikrofon belegt oder kurz weg: Bisher endete damit die
                # Hörschleife und mit ihr Whisper und das Gehirn. Jetzt neu öffnen, erst nach MIKRO_VERSUCHE aufgeben.
                rec.wait(); fehl += 1
                if zu.is_set() or fehl > MIKRO_VERSUCHE: q.put(None); return
                if fehl == 1: print("  Mikrofon: Aufnahme abgerissen oder belegt, öffne sie neu", flush=True)
                time.sleep(MIKRO_PAUSE_S)
                if not zu.is_set(): rec = oeffnen()
                continue
            if fehl: print(f"  Mikrofon: wieder da nach {fehl} Versuch(en)", flush=True); fehl = 0
            st_ = None
            if KANAELE == 2:
                MIKRO["ring"].append((_tr.monotonic(), d))       # beide Kanäle, nur für den Hörtest
                st_ = d; d = ein_kanal(d)
            if _echo is not None: d = _echo.abziehen(d, _tr.monotonic())      # Momos eigene Musik herausrechnen (echo.py); ohne Musik unverändert
            st_jetzt = bool(stumm is not None and stumm.is_set()); t_jetzt = _tr.monotonic()
            jetzt_pruefen(d, st_jetzt, st_)
            if DAZW.get("det") is not None:              # redet jemand dazwischen? (dazwischen.py)
                try:
                    if DAZW["det"].block(d, t_jetzt, st_jetzt) and DAZW.get("cb"): DAZW["cb"](getattr(DAZW["det"], "grund", ""))
                except Exception as e:
                    if not DAZW["fehler"]: DAZW["fehler"] = True; print("  Dazwischenreden aus:", repr(e)[:100], flush=True)
                    DAZW["det"] = None
            if DAZW.get("vorlauf_jetzt"):                 # Momo hört auf: der Anfang des unterbrechenden Satzes kommt noch einmal
                DAZW["vorlauf_jetzt"] = False
                for d_ in list(zuletzt):
                    try: q.put_nowait((d_, False))
                    except queue.Full: pass
            zuletzt.append(d)
            # Jeder Block merkt sich, ob Momo bei der Aufnahme gerade sprach. So muss am Satzende nicht mehr alles
            # verworfen werden, was während Hören, Denken und Sprechen aufgenommen wurde (siehe unten).
            try: q.put_nowait((d, dazwischen_flag(st_jetzt, t_jetzt)))
            except queue.Full: pass
    threading.Thread(target=lesen, daemon=True).start()
    vorlauf, satz, aktiv, still, laut = [], [], False, 0, 0
    boden = -60.0
    import time as _wz
    wd = {"t": _wz.monotonic(), "rufe": 0, "ruf_t": max(WECK.get("t", 0.0), WECK.get("t_roh", 0.0)), "laut": 0, "starts": 0, "pmax": 0.0, "ungueltig": 0, "mal": 0,
          "proben": [], "leer": 0, "dbmax": -120.0, "satz_p": 0.0, "satz_db": -120.0}
    import collections
    ring = collections.deque(maxlen=int(3.0 * RATE / BLOCK))   # die letzten 3 s Ton für die Gegenprobe des Wächters
    # Satzgrenzen über Silero VAD statt über den Pegel: Die AGC des ReSpeaker Lite verstärkt Stille bis 1000-fach
    # (XMOS-Profil „ASR“), jede feste Pegel-Schwelle löst dann bei Lüfter, Servos und Tippen aus. Ohne VAD-Modell bleibt die Pegel-Schwelle.
    netz = None
    try:
        import vad
        if vad._S is not None or vad.laden(): netz = vad.Strom(RATE)
    except Exception as e:
        print("  Satz-Erkennung ohne VAD:", e)
    weck = None
    try:
        import weckwort
        if weckwort.laden():
            weck = weckwort.Strom(); WECK["an"] = True
            print(f"  Namens-Erkennung „Momo“ im Ton: an (Schwelle {weck.schwelle})", flush=True)
        else:
            print("  Namens-Erkennung „Momo“ im Ton: aus (Modelle fehlen) – Name nur über die Spracherkennung", flush=True)
    except Exception as e:
        print("  Namens-Erkennung „Momo“ im Ton: aus –", repr(e)[:100], flush=True)
    # Unterbrechen (Soll S-X1): „Momo“ erkennen, während er selbst spricht. 0 = aus; messen = die Erkennung läuft mit und
    # zählt nur, wie oft sie bei Momos eigener Stimme anschlägt (Zeile „Unterbrechen (Messung)“), nichts wird abgebrochen;
    # 1 = an, ein Zuruf bricht den Satz ab. Erst messen (20 Antworten ohne Zuruf, kein Treffer), dann einschalten.
    weck_modus = os.environ.get("MOMO_WECK_BEIM_SPRECHEN", "0").strip().lower()
    weck_beim_sprechen = weck_modus in ("1", "messen", "an")
    WECK["beim_sprechen"] = "an" if weck_modus in ("1", "an") else "messen" if weck_modus == "messen" else "aus"
    # Die Namens-Erkennung läuft in einem eigenen Faden mit eigener Warteschlange. Vorher rechnete sie
    # in dieser Schleife mit; seit sie am Gerät läuft, kamen statt 40–60 nur noch 3–8 gehörte Sätze je 10 Minuten
    # an. Verdacht: Die Schleife kam dem Ton nicht mehr hinterher, und der Rückstand wurde am Satzende verworfen. So kann
    # die Namens-Erkennung das Hören nicht mehr bremsen; ist sie selbst zu langsam, lässt sie Ton aus und meldet es.
    weck_q = queue.Queue(maxsize=150) if weck else None           # 150 Blöcke ≈ 4,5 s
    weck_stand = {"aus": 0, "ms": 0.0, "n": 0}

    def weck_lauf():
        import time as _t
        while True:
            x = weck_q.get()
            if x is None: return
            try:
              try:
                t0 = _t.perf_counter()
                da = weck.gehoert(x)
                weck_stand["ms"] += (_t.perf_counter() - t0) * 1000; weck_stand["n"] += 1
                if weck_stand["n"] == 1000:              # nach 32 s Ton einmal melden, wie schnell sie am Gerät ist
                    print(f"  Namens-Erkennung: {weck_stand['ms'] / 1000:.1f} ms je 32 ms Ton, ausgelassen {weck_stand['aus']} Blöcke", flush=True)
                if da:
                    eigen = WECK.get("eigen")
                    if eigen and not WECK.get("spricht") and eigen():
                        WECK["eigen_n"] = WECK.get("eigen_n", 0) + 1
                        if WECK["eigen_n"] in (1, 10, 100, 1000): print(f"  Namens-Erkennung: Treffer, während die Antennen fahren ({WECK['eigen_n']}. Mal seit dem Start): zählt nicht", flush=True)
                        continue
                    WECK["t_roh"] = _t.monotonic()
                    if WECK.get("vad") and not WECK.get("spricht") and _t.monotonic() - WECK.get("sprache_t", -1e9) > WECK_SPRACHE_S:
                        WECK["leer"] = WECK.get("leer", 0) + 1
                        continue
                    WECK.update(im_satz=True, t=_t.monotonic(), p=float(getattr(weck, "p", 1.0)))
                    if WECK["cb"]: WECK["cb"]()
              finally: WECK["fertig"] = WECK.get("fertig", 0) + 1     # geprüft (für weck_nachgezogen)
            except Exception as e:
                WECK["an"] = False
                print("  Namens-Erkennung:", repr(e)[:100], flush=True); return
    if weck: threading.Thread(target=weck_lauf, daemon=True).start()
    try:
        while True:
            b = q.get()
            if b is None: break
            b, war_stumm = b                                    # Ton, und ob Momo dabei sprach
            if WECK.pop("neu_satz", None):                      # „Momo“ mitten in laufender Musik: was davor im Satz lag, war Musik
                satz, vorlauf, still = [], [], 0
            db = pegel_db(b)
            if weck and len(b) == BLOCK * 2 and (weck_beim_sprechen or not war_stumm):
                WECK["spricht"] = bool(war_stumm)               # für den Rückruf: kam der Treffer, während Momo sprach?
                try: weck_q.put_nowait(b); WECK["rein"] = WECK.get("rein", 0) + 1
                except queue.Full: weck_stand["aus"] += 1
            if netz and len(b) != BLOCK * 2: continue          # unvollständiger Block am Ende
            if war_stumm:
                if netz: netz.neu()
                # Momo spricht: nichts sammeln. Sonst klebt seine eigene Stimme mit dem ersten Wort danach zusammen. Die letzten 300 ms bleiben als Vorlauf, damit ein Wort direkt nach
                # seinem Satz vollständig ankommt.
                if aktiv and len(satz) * BLOCK / RATE > 0.5:
                    aktiv, still, laut = False, 0, 0
                    yield ("satz", b"".join(satz))
                aktiv, satz, still, laut = False, [], 0, 0
                vorlauf = (vorlauf + [b])[-10:]
                continue
            ring.append(b)
            WECK["vad"] = bool(netz and not nur_pegel)
            if not aktiv and db < boden + 10:
                boden = 0.98 * boden + 0.02 * db               # Grundrauschen nachführen
            s = max(schwelle, boden + 12)
            if netz and not nur_pegel:                          # „laut“ = Sprache laut VAD (mit Hysterese)
                pv = netz.fenster(b)
                if not (0.0 <= pv <= 1.0):                      # kein gültiger Wert (NaN): Zustand ist kaputt, neu anfangen
                    netz.neu(); pv = 0.0; wd["ungueltig"] += 1
                if GERAEUSCH is not None:                       # gleichmäßige Geräusche lernen und wiedererkennen (geraeusche.py)
                    try: GERAEUSCH.block(b, pv, db, boden)
                    except Exception: pass
                # Wächter über die Satz-Erkennung.
                # Je WAECHTER_S: Kam „Momo“ mindestens dreimal im Ton oder war es lange laut, aber kein Satz begann, steht das
                # im Protokoll mit den Werten; die Sprach-Erkennung wird zurückgesetzt und beim zweiten Mal durch die
                # Pegel-Schwelle ersetzt (dann prüft weiter vad.sprache_s in gespraech.py, ob es Sprache war).
                if not aktiv and pv > wd["pmax"] and pv >= 0.12: wd["ton"], wd["nach"] = bytearray(b"".join(ring)), int(2.0 * RATE / BLOCK)
                elif wd.get("nach", 0) > 0 and wd.get("ton") is not None: wd["ton"] += b; wd["nach"] -= 1
                wd["pmax"] = max(wd["pmax"], pv); wd["laut"] += 1 if db > boden + 12 else 0
                wd["dbmax"] = max(wd["dbmax"], db)
                if aktiv: wd["satz_p"] = max(wd["satz_p"], pv); wd["satz_db"] = max(wd["satz_db"], db)
                if pv >= WECK_VAD: WECK["sprache_t"] = _wz.monotonic()
                ruf_neu = max(WECK["t"], WECK.get("t_roh", -1e9))
                if ruf_neu > wd["ruf_t"]:
                    wd["ruf_t"] = ruf_neu; wd["rufe"] += 1
                    if len(wd["proben"]) < 3: wd["proben"].append(b"".join(ring))      # der Ton, in dem „Momo“ gemeldet wurde
                if _wz.monotonic() - wd["t"] > WAECHTER_S:
                    laut_s = wd["laut"] * BLOCK / RATE
                    # Gegenprobe: Der Wächter hielt die Sprach-Erkennung für ausgefallen, weil die
                    # Namens-Erkennung dreimal je Minute auf Musik im Raum anschlug, und schaltete auf die Pegel-Schwelle. Danach
                    # ging jedes Geräusch an Whisper (235 Abschnitte in 30 min), und Momo fragte 30-mal „Ja? Ich hab dich nicht ganz
                    # verstanden.“ Jetzt hört eine frische Sprach-Erkennung denselben Ton noch einmal: Findet auch sie keine Sprache,
                    # war es ein Geräusch, und es bleibt alles, wie es ist.
                    verdacht = wd["starts"] == 0 and not aktiv and (wd["rufe"] >= 3 or laut_s > WAECHTER_S / 4 or wd["ungueltig"])
                    frisch = -1.0
                    if verdacht and not wd["ungueltig"]:
                        try: frisch = max([vad.sprache_s(p_) for p_ in (wd["proben"] or [b"".join(ring)])] or [0.0])
                        except Exception: frisch = -1.0
                    if verdacht and 0 <= frisch < 0.3:
                        wd["leer"] += 1
                        if wd["leer"] == 1 or wd["leer"] % 10 == 0:      # einmal, danach alle 10 Minuten
                            print(f"  Hören: in {WAECHTER_S:.0f} s {wd['rufe']}-mal „Momo“ im Ton und {laut_s:.0f} s lauter Ton, aber keine Sprache darin "
                                  f"(Gegenprobe: {frisch:.1f} s Sprache; laufend höchstens {wd['pmax']:.2f}, Grenze {VAD_AN}; Pegel {db:.0f} dB, Rauschen {boden:.0f} dB). "
                                  f"Das ist ein Geräusch oder Musik: Die Treffer zählen nicht, die Sprach-Erkennung bleibt an ({wd['leer']}. Minute in Folge).", flush=True)
                    elif verdacht:
                        wd["mal"] += 1; wd["leer"] = 0
                        um = wd["mal"] >= 2 and wd["rufe"] >= 3
                        print(f"  Hören: in {WAECHTER_S:.0f} s {wd['rufe']}-mal „Momo“ im Ton und {laut_s:.0f} s lauter Ton, aber kein Satz erkannt "
                              f"(Sprach-Erkennung höchstens {wd['pmax']:.2f}, Grenze {VAD_AN}; Pegel {db:.0f} dB, Rauschen {boden:.0f} dB"
                              + (f"; {wd['ungueltig']} ungültige Werte" if wd["ungueltig"] else "") + "). "
                              + ("Sprach-Erkennung ausgefallen: weiter mit der Pegel-Schwelle." if um else "Setze die Sprach-Erkennung zurück."), flush=True)
                        if um: netz = None; WECK["vad"] = False
                        else: netz.neu()
                    elif wd["starts"]: wd["mal"] = 0; wd["leer"] = 0
                    # Leise oder entfernte Sprache, die keinen Satz ausgelöst hat: mit Werten ins Protokoll (daran lässt sich die Grenze einstellen)
                    if wd["starts"] == 0 and not verdacht and 0.12 <= wd["pmax"]:
                        print(f"  Hören: in {WAECHTER_S:.0f} s Sprache nur schwach erkannt, kein Satz begonnen (Sprach-Erkennung höchstens {wd['pmax']:.2f}, "
                              f"Grenze {VAD_AN}; lautester Ton {wd['dbmax']:.0f} dB, Rauschen {boden:.0f} dB)", flush=True)
                        if wd.get("ton") and _sw["n"] < SCHWACH_HOEREN:
                            _sw["n"] += 1
                            import threading as _th_
                            _th_.Thread(target=schwach_hoeren, args=(bytes(wd["ton"]), wd["pmax"]), daemon=True).start()
                    wd.update(t=_wz.monotonic(), rufe=0, laut=0, starts=0, pmax=0.0, ungueltig=0, proben=[], dbmax=-120.0, ton=None, nach=0)
            if netz and not nur_pegel:
                db, s = (0.0, -1.0) if pv >= (VAD_AUS if aktiv else VAD_AN) else (-120.0, -1.0)
            if nur_pegel:
                print(f"\r  Pegel {db:6.1f} dBFS   Rauschen {boden:6.1f}   Schwelle {s:6.1f}  " + "█" * int(max(0, db + 70) / 2) + " " * 10,
                      end="", flush=True)
                continue
            if not aktiv:
                vorlauf = (vorlauf + [b])[-10:]                 # 300 ms vor dem Sprechbeginn behalten
                laut = laut + 1 if db > s else 0
                if laut >= 3:
                    aktiv, satz, still = True, list(vorlauf), 0
                    wd["starts"] += 1; wd["satz_p"], wd["satz_db"] = 0.0, -120.0
                    import time as _t
                    if _t.monotonic() - WECK["t"] > 1.0: WECK["im_satz"] = False     # neuer Satz: ein älterer Ruf zählt nicht mehr
                    import time as _t0
                    WECK["satz_t"] = _t0.monotonic()             # Beginn dieses Satzes (für „Name am Satzanfang“)
                    yield "start", None
            else:
                satz.append(b)
                still = still + 1 if db < s else 0
                if still * BLOCK / RATE >= STILLE_ENDE or len(satz) * BLOCK / RATE >= (MAX_SATZ_RUF if WECK.get("im_satz") else MAX_SATZ):
                    aktiv, laut = False, 0
                    if netz and not nur_pegel and 0 < wd["satz_p"] < 0.6:      # knapp über der Grenze: Werte fürs Einstellen
                        print(f"  (Satz knapp erkannt: Sprach-Erkennung höchstens {wd['satz_p']:.2f}, Grenze {VAD_AN}; lautester Ton {wd['satz_db']:.0f} dB, Rauschen {boden:.0f} dB)", flush=True)
                    # Zu kurz für einen Satz, aber sein Name war dabei: als Ruf melden („Momo!“ dauert oft unter 0,5 s)
                    # Läuft Musik (WECK["nur_ruf"]), hört das Mikrofon sie mit: dann geht nur ein Satz mit „Momo“ an Whisper,
                    # sonst würde er pausenlos Liedtexte verstehen wollen.
                    # WECK["ruf_bis"]: eben kam „Momo“ in die laufende Musik, sie ist kurz fast aus; was jetzt kommt („stopp“), geht an Whisper,
                    # auch wenn der Name nicht noch einmal fällt.
                    if WECK.get("nur_ruf") and not WECK["im_satz"] and time.monotonic() >= WECK.get("ruf_bis", -1e9): yield ("kurz", None)
                    else: yield ("satz", b"".join(satz)) if len(satz) * BLOCK / RATE > 0.5 else ("ruf", b"".join(satz)) if WECK["im_satz"] else ("kurz", None)
                    DAZW["offen_bis"] = 0.0                      # der unterbrechende Satz ist zu Ende: Momos Stimme gilt wieder als seine
                    vorher_, weg_m_, weg_e_ = rueckstand_kuerzen(q)
                    if weg_e_ > 0:
                        print(f"  (Hören: {vorher_ * BLOCK / RATE:.1f} s Rückstand, davon {weg_m_ * BLOCK / RATE:.1f} s mit Momos Stimme übersprungen; "
                              f"die ältesten {weg_e_ * BLOCK / RATE:.1f} s ohne Momo fallen weg)", flush=True)
                        if netz: netz.neu()
                    elif vorher_ * BLOCK / RATE > 12:
                        print(f"  (Hören: {vorher_ * BLOCK / RATE:.1f} s Rückstand, davon {weg_m_ * BLOCK / RATE:.1f} s mit Momos Stimme übersprungen, "
                              f"der Rest wird nachgehört)", flush=True)
                    vorlauf = []
    finally:
        zu.set(); rec.terminate()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nur-antennen", action="store_true")
    ap.add_argument("--text")
    ap.add_argument("--karte", help="ALSA-Kartenname, sonst automatisch (ReSpeaker)")
    ap.add_argument("--schwelle", type=float, default=-42.0, help="Mindestpegel Sprache in dBFS (Standard −42)")
    ap.add_argument("--pegel", action="store_true", help="nur Pegel anzeigen")
    a = ap.parse_args()

    karte = a.karte or respeaker_karte()
    if a.pegel:
        if not karte: sys.exit("ReSpeaker nicht gefunden")
        try:
            for _ in saetze(karte, a.schwelle, nur_pegel=True): pass
        except KeyboardInterrupt:
            print()
        return

    g_port, a_port = ports()
    print(f"Gesicht: {g_port or '–'}   Antennen: {a_port or '– (Bus-Adapter fehlt: lsusb | grep 55d3)'}")
    gesicht = Gesicht(g_port)

    if a.nur_antennen:
        antennen_wackeln(a_port); return
    if a.text is not None:
        n = befehl(a.text); print(f"  Text „{a.text}“ → {n or 'kein Befehl'}")
        if n: ausfuehren(n, gesicht, a_port)
        gesicht.lies(); return

    if not karte: sys.exit("ReSpeaker nicht als Soundkarte gefunden (cat /proc/asound/cards). Mit --karte NAME angeben.")
    server = whisper_starten()
    print(f"Mikrofon: {karte}. Sag z. B. „Momo, wackel mit den Antennen“. Strg+C beendet.")
    gesicht.zeige("neugierig", immer=True)
    letzte = time.time()
    try:
        for art, pcm in saetze(karte, a.schwelle):
            if art == "start":
                gesicht.zeige("zuhoeren", 200); continue
            if art == "kurz":
                gesicht.zeige("neugierig"); continue
            t_ende = time.monotonic()
            gesicht.zeige("denkt", 200)
            text = erkennen(pcm)
            dt = time.monotonic() - t_ende
            if not text or UNSINN.match(text):
                print(f"  ({dt:.1f} s) –"); gesicht.zeige("neugierig"); continue
            n = befehl(text)
            print(f"  ({dt:.1f} s nach Satzende) „{text}“" + (f"  → {n}" if n else ""))
            if n: ausfuehren(n, gesicht, a_port)
            else: gesicht.zeige("neugierig")
            gesicht.lies()
    except KeyboardInterrupt:
        gesicht.zeige("neutral", 400, immer=True); print("\nEnde.")
    finally:
        if server: server.terminate()


if __name__ == "__main__":
    main()
