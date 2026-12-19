#!/usr/bin/env python3
"""stimmerkennung.py – Momo erkennt Menschen an der Stimme (Briefing M5: „Gesicht + Stimme“).

Modell: WeSpeaker ResNet34-LM (VoxCeleb2, 6,6 M Parameter, ONNX 26,5 MB, Lizenz CC BY 4.0,
huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM). Läuft mit onnxruntime auf der CPU, parallel zu Whisper
auf der GPU – kostet keinen GPU-Speicher und keine Wartezeit im Gespräch.
Merkmale: Kaldi-Fbank (80 Mel, 25/10 ms, Hamming, ohne Dither) wie wespeaker extract_embedding, danach
Mittelwert je Kanal abziehen → Stimmabdruck (256 Zahlen).
Gespeichert wird nur der Stimmabdruck (keine Aufnahme) in /opt/momo/gedaechtnis/momo.db, Tabelle stimmen,
nur zusammen mit kennenlernen (Einwilligung). Gäste-Modus: aus.
"""
import os, sqlite3, threading, time, urllib.request
import numpy as np

MODELL = "/opt/momo/modelle/wespeaker_resnet34_LM.onnx"
URL = "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx"
# Wählbares Modell. Vergleich im Container
# (MLS Deutsch, 30 Sprecher × 8 Sätze, 2,5 s, Raumhall und Raumrauschen wie am ReSpeaker): ResNet34 EER 10,5 %, erkannt 72 % bei höchstens
# 1 % falsch, 44 ms je Satz; ResNet293 (WeSpeaker, VoxCeleb, Lizenz CC BY 4.0) EER 7,2 %, erkannt 81 %, 255 ms je Satz (2 Fäden). Die
# Abdrücke beider Modelle sind nicht vergleichbar: Jeder Abdruck trägt sein Modell (Spalte modell; ohne Angabe = resnet34), geladen wird
# nur, was zum gewählten Modell gehört. Beim Umschalten bleiben die alten Abdrücke gespeichert (ein Update fasst das Gedächtnis nicht an)
# und gelten wieder, wenn man zurückschaltet; mit dem neuen Modell muss jeder seine Stimme neu einlernen. Gewählt in den Einstellungen
# („stimm_modell“), Standard bleibt resnet34.
MODELLE = {"resnet34": ("/opt/momo/modelle/wespeaker_resnet34_LM.onnx",
                        "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet34-LM/resolve/main/voxceleb_resnet34_LM.onnx", 20_000_000),
           "resnet293": ("/opt/momo/modelle/wespeaker_resnet293_LM.onnx",
                         "https://huggingface.co/Wespeaker/wespeaker-voxceleb-resnet293-LM/resolve/main/voxceleb_resnet293_LM.onnx", 100_000_000)}
MODELL_NAME = "resnet34"
_MIN_GROESSE = 20_000_000


def modell_waehlen(name):
    """Stimm-Modell vor laden() wählen. Unbekannte Namen ändern nichts. → gewählter Name."""
    global MODELL_NAME, MODELL, URL, _MIN_GROESSE
    if name in MODELLE and _SITZUNG is None:
        MODELL_NAME = name; MODELL, URL, _MIN_GROESSE = MODELLE[name]
    return MODELL_NAME
DB = "/opt/momo/gedaechtnis/momo.db"
GLEICH = float(os.environ.get("MOMO_STIMME_GLEICH", "0.55"))    # MESSEN: Kosinus ab hier dieselbe Stimme (am Gerät mit der Familie einstellen)
# Nachlernen mit dem Gesicht. Beim
# Kennenlernen werden die letzten drei gehörten Sätze gespeichert, egal wer sie sprach und wie weit weg; mit so wenigen,
# zufälligen Abdrücken trifft der Vergleich später selten. Steht ein bekannter Mensch allein vor der Kamera, schaut Momo an
# und spricht ihn klar an, kommt der Abdruck dieses Satzes zu seinen dazu. Nur für Menschen, die das Speichern von Gesicht
# und Stimme schon erlaubt haben; gespeichert wird weiter nur der Abdruck, nie eine Aufnahme. MOMO_STIMME_NACHLERNEN=0 schaltet es ab.
NACHLERNEN = os.environ.get("MOMO_STIMME_NACHLERNEN", "1") != "0"
# Dazulernen nur ab der Erkennungsgrenze.
NACHLERN_MIN = GLEICH  # darunter: nur vorgemerkt (NEU_NACH passende Sätze mit Gesicht ersetzen die gespeicherten)
NEU_NACH = 3           # so viele Sätze mit Gesicht, die untereinander passen, aber nicht zu den gespeicherten: gespeicherte ersetzen
LETZTER = {"v": None, "name": None, "wert": 0.0, "t": 0.0}     # letzter Satz: Abdruck, ähnlichste bekannte Stimme, Ähnlichkeit
_KANDIDATEN = {}       # name → [(zeit, abdruck)]: Sätze mit Gesicht, die (noch) nicht zur gespeicherten Stimme passen
MIN_SEKUNDEN = 1.0     # kürzere Sätze geben keinen sicheren Abdruck
JE_PERSON = 8
# Nur Sprache zählt. Bisher ging der ganze Abschnitt ins Modell, auch Stille, Musik und Servo-Geräusch, und beim
# Kennenlernen wurden die Abdrücke der letzten drei Abschnitte gespeichert, gleich was darin war.
NUR_SPRACHE = os.environ.get("MOMO_STIMME_NUR_SPRACHE", "1") != "0"
KENNENLERN_S = 90      # s: nur Sätze aus dieser Zeit vor dem „Ja“ kommen beim Kennenlernen als Abdruck dazu
EINLERN_SAETZE = 3     # „Momo, lern meine Stimme“: so viele Sätze
EINLERN_MIN = 0.35     # MESSEN: so ähnlich müssen diese Sätze einander mindestens sein (sonst sprachen verschiedene Menschen)
# Tonhöhe.
F0_ANDERS = 1.6        # MESSEN: Tonhöhen, die sich um mehr als diesen Faktor unterscheiden, sind nicht dieselbe Stimme
EINLERN_MITTEL = 0.25  # MESSEN: so ähnlich müssen die Einlern-Sätze einander im Mittel sein (am Gerät passen kurze Sätze derselben Stimme oft nur 0,3)
VERMISCHT = 0.45       # MESSEN: sind die Stimmen zweier Menschen einander so ähnlich, sind die Abdrücke wohl vermischt
_F0 = {}               # name → mittlere Tonhöhe der gespeicherten Abdrücke (Hz)

_SITZUNG = None
_BEKANNT = []          # [(name, vektor)]
_SPERRE = threading.Lock()
_LETZTE = []           # Abdrücke der letzten Sätze (für kennenlernen)
GAST = False


# ------------------------------------------------------------------ Kaldi-Fbank in numpy
def _mel(f):
    return 1127.0 * np.log(1.0 + f / 700.0)


def _melbank(n_mel=80, n_fft=512, sr=16000, f_lo=20.0, f_hi=None):
    f_hi = f_hi or sr / 2
    lo, hi = _mel(f_lo), _mel(f_hi)
    d = (hi - lo) / (n_mel + 1)
    m = _mel(np.arange(n_fft // 2) * sr / n_fft)
    W = np.zeros((n_mel, n_fft // 2), np.float32)
    for b in range(n_mel):
        l, c, r = lo + b * d, lo + (b + 1) * d, lo + (b + 2) * d
        W[b] = np.maximum(0, np.minimum((m - l) / (c - l), (r - m) / (r - c)))
    return W


_W = _melbank()
_FENSTER = (0.54 - 0.46 * np.cos(2 * np.pi * np.arange(400) / 399)).astype(np.float32)


def fbank(x, sr=16000):
    """x: float32 −1…1, 16 kHz → (Frames, 80) log-Mel, Mittelwert abgezogen."""
    x = np.asarray(x, np.float32) * 32768.0
    n = 1 + (len(x) - 400) // 160
    if n < 10: return None
    idx = np.arange(400)[None, :] + 160 * np.arange(n)[:, None]
    f = x[idx]
    f = f - f.mean(axis=1, keepdims=True)                         # Gleichanteil weg
    f = np.concatenate([f[:, :1] * (1 - 0.97), f[:, 1:] - 0.97 * f[:, :-1]], axis=1)   # Preemphase
    f = f * _FENSTER
    p = np.abs(np.fft.rfft(f, n=512, axis=1)) ** 2
    e = np.log(np.maximum(p[:, :256] @ _W.T, np.finfo(np.float32).eps))
    return (e - e.mean(axis=0, keepdims=True)).astype(np.float32)


# ------------------------------------------------------------------ Modell, Abdruck
def laden():
    global _SITZUNG
    if _SITZUNG is not None: return True
    if not (os.path.exists(MODELL) and os.path.getsize(MODELL) > _MIN_GROESSE):
        try:
            os.makedirs(os.path.dirname(MODELL), exist_ok=True)
            urllib.request.urlretrieve(URL, MODELL + ".tmp"); os.replace(MODELL + ".tmp", MODELL)
        except Exception as e:
            print("  Stimmerkennung: Modell fehlt und Download fehlgeschlagen:", e); return False
    import onnxruntime as ort
    o = ort.SessionOptions(); o.intra_op_num_threads = 2; o.inter_op_num_threads = 1   # 2 von 6 Kernen
    _SITZUNG = ort.InferenceSession(MODELL, o, providers=["CPUExecutionProvider"])
    bekannte_laden()
    return True


def nur_sprache(x):
    """Die Teile mit Sprache (Silero VAD, Fenster 32 ms, je ein Fenster Rand davor und danach), aneinandergehängt. Ohne VAD-Modell: x.
    → float32-Feld, oder None, wenn keine Sprache darin ist."""
    if not NUR_SPRACHE: return x
    try:
        import vad
        if vad._S is None: return x
        zustand, kontext, sr = np.zeros((2, 1, 128), np.float32), np.zeros(64, np.float32), np.array(16000, np.int64)
        an = []
        for i in range(0, len(x) - 511, 512):
            f = np.asarray(x[i:i + 512], np.float32)
            p, zustand = vad._S.run(None, {"input": np.concatenate([kontext, f])[None, :], "state": zustand, "sr": sr})
            kontext = f[-64:]; an.append(float(p[0][0]) >= vad.SCHWELLE)
        if not any(an): return None
        an = np.array(an); breit = an.copy(); breit[1:] |= an[:-1]; breit[:-1] |= an[1:]
        return np.concatenate([x[i * 512:(i + 1) * 512] for i in np.where(breit)[0]]).astype(np.float32)
    except Exception:
        return x


def tonhoehe(x, sr=16000):
    """Mittlere Grundfrequenz (Hz) der stimmhaften Teile, None wenn zu wenig Stimmhaftes darin ist. Autokorrelation je 40 ms,
    gesucht zwischen 70 und 400 Hz; ein Fenster zählt, wenn die Periode deutlich ist. Gespeichert wird nur diese eine Zahl."""
    x = np.asarray(x, np.float32); n, h = 640, 320
    lo, hi = sr // 400, sr // 70
    f = []
    for i in range(0, len(x) - n, h):
        st = x[i:i + n] - x[i:i + n].mean()
        e = float(np.dot(st, st))
        if e < 1e-4: continue
        a = np.fft.irfft(np.abs(np.fft.rfft(st, 2 * n)) ** 2)[:hi + 1] / e
        k = lo + int(np.argmax(a[lo:hi + 1]))
        if a[k] >= 0.55: f.append(sr / k)
    return float(np.median(f)) if len(f) >= 12 else None


def anders_hoch(a, b):
    """Liegen zwei Tonhöhen so weit auseinander, dass es nicht dieselbe Stimme sein kann? Fehlt eine: nein."""
    return bool(a and b and max(a / b, b / a) > F0_ANDERS)


def _sprache(pcm16):
    """Der Satz als float-Feld, nur die Teile mit Sprache. None: zu kurz oder keine Sprache."""
    if _SITZUNG is None: return None
    x = np.frombuffer(pcm16, np.int16).astype(np.float32) / 32768.0 if isinstance(pcm16, (bytes, bytearray)) else pcm16
    if len(x) < MIN_SEKUNDEN * 16000: return None
    x = nur_sprache(x)
    if x is None or len(x) < MIN_SEKUNDEN * 16000: return None
    return x


def _abdruck_x(x):
    if x is None: return None
    f = fbank(x)
    if f is None: return None
    ein = _SITZUNG.get_inputs()[0].name
    v = _SITZUNG.run(None, {ein: f[None]})[0].ravel().astype(np.float32)
    return v / (np.linalg.norm(v) + 1e-9)


def abdruck(pcm16):
    """pcm16: bytes (S16_LE, 16 kHz, mono) oder float-Array → normierter 256er-Vektor oder None."""
    return _abdruck_x(_sprache(pcm16))


def hoeren(pcm16):
    """Für jeden gehörten Satz: Abdruck und Tonhöhe merken (für kennenlernen) und vergleichen. → (name | None, ähnlichkeit)."""
    if GAST: return None, 0.0
    x = _sprache(pcm16)
    v = _abdruck_x(x)
    if v is None: return None, 0.0
    f0 = tonhoehe(x)
    with _SPERRE:
        _LETZTE.append((time.time(), v, f0)); del _LETZTE[:-JE_PERSON]
    n, s = vergleichen(v, f0, len(x) / 16000.0)
    return n, s


def aehnlich(v, name=None):
    """Ähnlichkeit je bekannter Stimme: das Bessere aus dem besten einzelnen Abdruck und dem Mittel aller Abdrücke der Person
    (das Mittel ist bei kurzen Sätzen ruhiger). → {name: wert} oder der Wert für name."""
    with _SPERRE:
        je = {}
        for n, m in _BEKANNT: je.setdefault(n, []).append(m)
    best = {}
    for n, ms in je.items():
        mitte = np.mean(ms, axis=0); mitte = mitte / (np.linalg.norm(mitte) + 1e-9)
        best[n] = max(max(float(np.dot(v, m)) for m in ms), float(np.dot(v, mitte)))
    return best if name is None else best.get(name)


def vergleichen(v, f0=None, sek=None):
    """Wessen Stimme ist das? Wer eine deutlich andere Tonhöhe hat (anders_hoch), scheidet aus, wie ähnlich der Abdruck auch ist.
    LETZTER hält fürs Protokoll fest: ähnlichste Stimme, zweitähnlichste, Tonhöhe, Länge der Sprache, wer wegen der Tonhöhe ausschied."""
    best = aehnlich(v)
    if not best:
        LETZTER.update(v=v, name=None, wert=0.0, t=time.time(), f0=f0, sek=sek, zweit=None, veto=[], gesperrt=[]); return None, 0.0
    veto = sorted(n for n in best if anders_hoch(f0, _F0.get(n)))
    gesp = sorted(n for n in best if n in _GESPERRT and n not in veto)
    frei = {n: w for n, w in best.items() if n not in veto and n not in gesp}
    rang = sorted(frei or best, key=(frei or best).get, reverse=True)
    n = rang[0]; wert = (frei or best)[n]
    zweit = (rang[1], (frei or best)[rang[1]]) if len(rang) > 1 else None
    LETZTER.update(v=v, name=n, wert=wert, t=time.time(), f0=f0, sek=sek, zweit=zweit, veto=veto, gesperrt=gesp)
    return (n, wert) if frei and wert >= GLEICH else (None, wert)


def stand():
    """Zeilen fürs Protokoll beim Start: je Mensch die Zahl der Abdrücke, wie gut sie zueinander passen und die Tonhöhe; dazu, wie
    ähnlich die Stimmen verschiedener Menschen einander sind. Daran sieht man am Gerät, ob Abdrücke vermischt sind."""
    with _SPERRE:
        je = {}
        for n, m in _BEKANNT: je.setdefault(n, []).append(m)
    z, mitte = [], {}
    for n in sorted(je):
        ms = je[n]
        p = [float(np.dot(a, b)) for i, a in enumerate(ms) for b in ms[i + 1:]]
        mi = np.mean(ms, axis=0); mitte[n] = mi / (np.linalg.norm(mi) + 1e-9)
        z.append(f"{n}: {len(ms)} Abdrücke" + (f", untereinander im Mittel {np.mean(p):.2f} (kleinste {min(p):.2f})" if p else "")
                 + (f", Tonhöhe {_F0[n]:.0f} Hz" if _F0.get(n) else ", Tonhöhe noch nicht gemessen")
                 + (" – passen schlecht zueinander: bitte neu einlernen" if p and np.mean(p) < EINLERN_MITTEL else "")
                 + (" – zählt nicht, bis neu eingelernt („Momo, lern meine Stimme neu“)" if n in _GESPERRT else ""))
    try:
        c = _db(); andere = c.execute(f"SELECT coalesce(modell, 'resnet34'), count(*) FROM stimmen WHERE NOT {_DIESES} GROUP BY 1", (MODELL_NAME,)).fetchall(); c.close()
    except sqlite3.Error:
        andere = []
    z.insert(0, f"Modell {MODELL_NAME}" + "".join(f"; gespeichert, aber ungenutzt: {n} Abdrücke von {m} (gelten wieder, wenn man zurückschaltet)" for m, n in andere))
    namen = sorted(mitte)
    for i, a in enumerate(namen):
        for b in namen[i + 1:]:
            w = float(np.dot(mitte[a], mitte[b]))
            z.append(f"{a} und {b}: Stimmen einander {w:.2f} ähnlich" + (" – zu ähnlich für zwei Menschen: die Abdrücke sind wohl vermischt, beide bitte neu einlernen" if w >= VERMISCHT else ""))
    return z


def nachlernen(name):
    """Den Abdruck des letzten Satzes zu name dazunehmen (Aufruf nur, wenn name allein vor der Kamera steht, Momo ansieht und
    der Satz klar an Momo ging). → Text fürs Protokoll oder ''.
    Passt der Satz zu den gespeicherten Abdrücken (≥ NACHLERN_MIN): dazu. Passt er nicht, wird er nur vorgemerkt; passen
    NEU_NACH vorgemerkte Sätze untereinander (≥ GLEICH), waren die gespeicherten Abdrücke falsch und werden ersetzt."""
    if GAST or not NACHLERNEN or _SITZUNG is None or not name or name == "?": return ""
    v, t = LETZTER.get("v"), LETZTER.get("t", 0.0)
    if v is None or time.time() - t > 8: return ""
    LETZTER["v"] = None                                # jeder Satz höchstens einmal
    f0 = LETZTER.get("f0")
    if anders_hoch(f0, _F0.get(name)):                 # ein Kind spricht, während der Vater im Bild ist: nie zu dessen Stimme dazulernen
        return (f"Stimme: Satz mit Gesicht von {name} hat eine andere Tonhöhe ({f0:.0f} Hz, gespeichert {_F0[name]:.0f} Hz): nicht dazugelernt, "
                "es sprach wohl jemand anderes")
    s = aehnlich(v, name)
    if s is None:                                      # Gesicht bekannt, Stimme noch gar nicht gespeichert
        neu, grund = [v], "erster Abdruck mit Gesicht"
    elif s >= 0.97: return ""                          # praktisch derselbe Abdruck: bringt nichts
    elif s >= NACHLERN_MIN and name not in _GESPERRT:  # gesperrtes Profil: nur über passende Sätze mit Gesicht neu aufbauen
        neu, grund = [v], f"Ähnlichkeit {s:.2f}"
        _KANDIDATEN.pop(name, None)
    else:
        k = [(t_, v_) for t_, v_ in _KANDIDATEN.get(name, []) if time.time() - t_ < 900] + [(time.time(), v)]
        k = k[-5:]; _KANDIDATEN[name] = k
        passend = [v_ for _, v_ in k if float(np.dot(v_, v)) >= GLEICH]
        if len(passend) < NEU_NACH:
            if name in _GESPERRT:
                return f"Stimme: Profil von {name} zählt nicht (Abdrücke passen nicht zueinander); Satz mit Gesicht vorgemerkt ({len(passend)}/{NEU_NACH})"
            return f"Stimme: Satz mit Gesicht von {name} passt nicht zu den gespeicherten Abdrücken ({s:.2f} < {NACHLERN_MIN:.2f}); vorgemerkt ({len(passend)}/{NEU_NACH})"
        c = _db()
        try:
            with c: c.execute(f"DELETE FROM stimmen WHERE name=? AND {_DIESES}", (name, MODELL_NAME))
        finally:
            c.close()
        neu, grund = passend, f"die gespeicherten passten nicht ({s:.2f}), {len(passend)} Sätze mit Gesicht passen untereinander: ersetzt"
        _KANDIDATEN.pop(name, None)
    c = _db()
    try:
        with c:
            c.executemany("INSERT INTO stimmen (name, merkmal, zeit, f0, modell) VALUES (?,?,datetime('now','localtime'),?,?)",
                          [(name, x.tobytes(), f0 if x is v else None, MODELL_NAME) for x in neu])
            c.execute(f"DELETE FROM stimmen WHERE name=? AND {_DIESES} AND id NOT IN (SELECT id FROM stimmen WHERE name=? AND {_DIESES} ORDER BY id DESC LIMIT ?)",
                      (name, MODELL_NAME, name, MODELL_NAME, 3 * JE_PERSON))
            n = c.execute(f"SELECT count(*) FROM stimmen WHERE name=? AND {_DIESES}", (name, MODELL_NAME)).fetchone()[0]
    finally:
        c.close()
    bekannte_laden()
    return f"Stimme von {name} nachgelernt ({grund}; jetzt {n} Abdrücke)"


# ------------------------------------------------------------------ Speicher (nur Abdrücke, nie Aufnahmen)
def _db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB)
    c.execute("CREATE TABLE IF NOT EXISTS stimmen (id INTEGER PRIMARY KEY, name TEXT, merkmal BLOB, zeit TEXT, f0 REAL)")
    spalten = {r[1] for r in c.execute("PRAGMA table_info(stimmen)")}
    if "f0" not in spalten:
        c.execute("ALTER TABLE stimmen ADD COLUMN f0 REAL"); c.commit()
    if "modell" not in spalten:
        c.execute("ALTER TABLE stimmen ADD COLUMN modell TEXT"); c.commit()
    return c


_DIESES = "coalesce(modell, 'resnet34') = ?"                     # SQL: nur Abdrücke des gewählten Modells


_GESPERRT = set()      # Profile, deren Abdrücke nicht zueinander passen: zählen nicht, bis neu eingelernt (nichts wird gelöscht)


def gesperrt(name):
    """Zählt das Stimmprofil dieses Menschen nicht (Abdrücke im Mittel unter EINLERN_MITTEL oder einzelne gegensätzlich)?"""
    return name in _GESPERRT


def _sperren_pruefen():
    je = {}
    for n, m in _BEKANNT: je.setdefault(n, []).append(m)
    neu = set()
    for n, ms in je.items():
        if len(ms) < 3: continue
        p = [float(np.dot(a, b)) for i, a in enumerate(ms) for b in ms[i + 1:]]
        if np.mean(p) < EINLERN_MITTEL or min(p) < 0.0: neu.add(n)
    _GESPERRT.clear(); _GESPERRT.update(neu)


def bekannte_laden():
    c = _db()
    try:
        z = c.execute(f"SELECT name, merkmal, f0 FROM stimmen WHERE {_DIESES}", (MODELL_NAME,)).fetchall()
    finally:
        c.close()
    with _SPERRE:
        _BEKANNT[:] = [(n, np.frombuffer(m, np.float32)) for n, m, _ in z]
        hoehen = {}
        for n, _, f in z:
            if f: hoehen.setdefault(n, []).append(float(f))
        _F0.clear(); _F0.update({n: float(np.median(fs)) for n, fs in hoehen.items()})
        _sperren_pruefen()


def kennenlernen(name, saetze=3):
    """Die letzten Sätze (Abdrücke) unter name speichern – nur zusammen mit dem Gesicht nach Einwilligung."""
    if GAST or _SITZUNG is None: return ""
    with _SPERRE:
        neu = [(e[1], e[2] if len(e) > 2 else None) for e in _LETZTE if time.time() - e[0] < KENNENLERN_S][-saetze:]      # nur Sätze aus dem Kennenlern-Gespräch, nur mit Sprache
        _LETZTE.clear()
    if not neu: return ""
    hoch = [f for _, f in neu if f]
    if len(hoch) >= 2 and max(hoch) / min(hoch) > F0_ANDERS:      # ein Erwachsener und ein Kind haben abwechselnd gesprochen: nicht unter einem Namen speichern
        return f" Stimme von {name} noch nicht gespeichert: in den letzten Sätzen sprachen verschiedene Stimmen ({min(hoch):.0f} und {max(hoch):.0f} Hz)."
    c = _db()
    try:
        with c:
            c.executemany("INSERT INTO stimmen (name, merkmal, zeit, f0, modell) VALUES (?,?,datetime('now','localtime'),?,?)",
                          [(name, v.tobytes(), f, MODELL_NAME) for v, f in neu])
            c.execute(f"DELETE FROM stimmen WHERE name=? AND {_DIESES} AND id NOT IN (SELECT id FROM stimmen WHERE name=? AND {_DIESES} "
                      "ORDER BY id DESC LIMIT ?)", (name, MODELL_NAME, name, MODELL_NAME, 3 * JE_PERSON))
    finally:
        c.close()
    bekannte_laden()
    return f" Stimme von {name} gespeichert ({len(neu)} Sätze)."


def einlernen(name, abdruecke, hoehen=None):
    """„Momo, lern meine Stimme“: Die Abdrücke von EINLERN_SAETZE Sätzen ersetzen alles, was unter name gespeichert war. Aufruf nur für
    einen Menschen, den Momo am Gesicht erkennt (gespraech.py). Passen die Sätze nicht zueinander, wird nichts geändert.
    hoehen: Tonhöhe je Satz (LETZTER["f0"]). Damit gilt: die Tonhöhen müssen zusammenpassen, und die Sätze müssen einander im Mittel
    EINLERN_MITTEL ähnlich sein (statt jeder jedem EINLERN_MIN – das schaffen kurze Sätze am Gerät oft nicht).
    → (ok, Text fürs Protokoll)."""
    if GAST or _SITZUNG is None or not name or name == "?": return False, "Stimmerkennung ist aus."
    paar = [(v, (hoehen[i] if hoehen and i < len(hoehen) else None)) for i, v in enumerate(abdruecke) if v is not None]
    vs, fs = [v for v, _ in paar], [f for _, f in paar if f]
    if len(vs) < EINLERN_SAETZE: return False, f"zu wenige Sätze ({len(vs)} von {EINLERN_SAETZE})"
    paare = [float(np.dot(a, b)) for i, a in enumerate(vs) for b in vs[i + 1:]]
    if hoehen is None:
        if min(paare) < EINLERN_MIN:
            return False, f"Stimme von {name} nicht gespeichert: die Sätze passen nicht zueinander (Ähnlichkeit {min(paare):.2f} bis {max(paare):.2f}, nötig {EINLERN_MIN})"
    else:
        if len(fs) >= 2 and max(fs) / min(fs) > F0_ANDERS:
            return False, f"Stimme von {name} nicht gespeichert: die Sätze haben verschiedene Tonhöhen ({min(fs):.0f} bis {max(fs):.0f} Hz), es sprachen wohl verschiedene Menschen"
        if float(np.mean(paare)) < EINLERN_MITTEL or min(paare) < 0.05:
            return False, (f"Stimme von {name} nicht gespeichert: die Sätze passen nicht zueinander (Ähnlichkeit {min(paare):.2f} bis {max(paare):.2f}, "
                           f"im Mittel {np.mean(paare):.2f}, nötig im Mittel {EINLERN_MITTEL})")
    c = _db()
    try:
        with c:
            alt_n = c.execute(f"DELETE FROM stimmen WHERE name=? AND {_DIESES}", (name, MODELL_NAME)).rowcount     # Abdrücke anderer Modelle bleiben
            c.executemany("INSERT INTO stimmen (name, merkmal, zeit, f0, modell) VALUES (?,?,datetime('now','localtime'),?,?)",
                          [(name, v.tobytes(), f, MODELL_NAME) for v, f in paar])
    finally:
        c.close()
    _KANDIDATEN.pop(name, None)
    bekannte_laden()
    return True, (f"Stimme von {name} neu gelernt ({len(vs)} Sätze, untereinander {min(paare):.2f} bis {max(paare):.2f}"
                  + (f", Tonhöhe {np.median(fs):.0f} Hz" if fs else "") + f"; {alt_n} alte Abdrücke ersetzt)")


def umbenennen(alt, neu):
    """Die Stimm-Abdrücke unter dem richtigen Namen führen (der alte war falsch geschrieben). → Zahl der Abdrücke."""
    if not alt or not neu or alt == neu: return 0
    c = _db()
    try:
        with c:
            n = c.execute("UPDATE stimmen SET name=? WHERE name=?", (neu, alt)).rowcount
    finally:
        c.close()
    if alt in _KANDIDATEN: _KANDIDATEN[neu] = _KANDIDATEN.pop(alt)
    bekannte_laden()
    return n


def vergessen(name):
    c = _db()
    try:
        with c:
            n = c.execute("DELETE FROM stimmen WHERE name=?", (name,)).rowcount
    finally:
        c.close()
    bekannte_laden()
    return f" Stimme von {name} gelöscht ({n})." if n else ""


if __name__ == "__main__":                       # Probe: zwei Dateien vergleichen
    import sys, soundfile as sf
    laden()
    def lies(p):
        x, sr = sf.read(p, dtype="float32")
        if x.ndim > 1: x = x.mean(axis=1)
        if sr != 16000:
            import librosa; x = librosa.resample(x, orig_sr=sr, target_sr=16000)
        return x
    a, b = abdruck(lies(sys.argv[1])), abdruck(lies(sys.argv[2]))
    print(f"Ähnlichkeit {float(np.dot(a, b)):.3f} (gleich ab {GLEICH})")
