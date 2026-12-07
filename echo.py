#!/usr/bin/env python3
"""echo.py – Momos eigene Musik aus dem Mikrofon herausrechnen (Echo-Unterdrückung im Programm).

Namens-Erkennung, Sprach-Erkennung höchstens 0,02 bis 0,49 bei −10 bis −16 dB am Mikrofon. Der Lautsprecher sitzt neben dem
Name nicht mehr durchkommt. Die Echo-Unterdrückung des ReSpeaker Lite selbst wirkt hier nicht hörbar (im Forum des Herstellers
melden mehrere dasselbe für die USB-Firmware 2.0.6/2.0.7).

Weg: Momo weiß, was er spielt. musik.py gibt jeden Block, den es an den Lautsprecher schreibt, hierher (BEZUG.fuettern). Der
Lese-Faden des Mikrofons (sprachbefehl_test.saetze) schickt jeden Block durch abziehen(). Dazwischen:
  1. Abtaster: 24 kHz → 16 kHz (Mehrphasen-Filter, ohne Sprünge an Blockgrenzen).
  2. Bezug: der gespielte Ton auf einer Zeitleiste. Blöcke hängen lückenlos aneinander (der Puffer des Tongeräts gleicht aus,
     wann sie geschrieben wurden); kommt ein Block zu spät, ist der Puffer leergelaufen: dann springt die Zeitleiste.
  3. Verzug: wie viel später der gespielte Ton im Mikrofon ankommt (Kreuzkorrelation mit Phasen-Gewichtung über 2 s), alle 3 s
     neu und nach jedem Sprung.
  4. Filter: lernt laufend, wie der Lautsprecher im Mikrofon klingt (160 ms, in fünf Teilen im Frequenzbereich), und zieht
     diese Schätzung ab. Spricht ein Mensch dazwischen, lernt er langsamer, damit er die Stimme nicht mit abzieht.
Sicherung: Der bereinigte Ton wird nur benutzt, solange er nachweislich leiser ist als der rohe (mindestens WIRKT_DB über 2 s);
sonst bleibt alles wie vorher. Je Block gilt: wird es durch den Abzug lauter, geht der rohe Block durch. Ein Fehler hier schaltet
die Echo-Unterdrückung ab, das Hören läuft weiter. Alle 30 s steht im Protokoll, um wie viel dB die Musik gesenkt wird.

Gespeichert wird davon nichts; der Ton bleibt im Arbeitsspeicher. MOMO_ECHO=0 schaltet es ab.
MESSEN am Gerät: ob und wie stark es wirkt (die AGC und die Störunterdrückung des ReSpeaker ändern den Weg vom Lautsprecher
zum Mikrofon laufend; im Container nur gegen eine Nachbildung geprüft).
"""
import os, threading
import numpy as np

RATE = 16000
N = 512                         # Block: 32 ms, so liefert das Mikrofon
TEILE = 5                       # Filterlänge TEILE × N = 160 ms
VOR = 128                       # der Hauptweg soll hier im Filter liegen (8 ms Luft nach vorn)
LUECKE_S = 0.03                 # kommt ein Block so viel zu spät, ist der Puffer leergelaufen
VERZUG_MIN_S, VERZUG_MAX_S = -0.7, 1.8      # Suchbereich für den Verzug (Puffer von aplay: bis 0,9 s; dazu Luft, falls ein Zeitstempel hängt)
VERZUG_FENSTER_S = 2.0
VERZUG_ALLE_S = 3.0
WIRKT_DB, WIRKT_AUS_DB = 6.0, 1.5           # ab so viel dB weniger gilt der bereinigte Ton; darunter (8 s lang) nicht mehr
MELDEN_S = 30.0
AN = os.environ.get("MOMO_ECHO", "1") != "0"


class Abtaster:
    """24 kHz → 16 kHz (3 zu 2) mit einem Tiefpass bei 7 kHz, fortlaufend über Blockgrenzen."""
    C = 24

    def __init__(self, fc=7000.0, fs=24000.0):
        c, f = self.C, fc / fs
        kern = lambda t: 2 * f * np.sinc(2 * f * t) * (0.54 + 0.46 * np.cos(np.pi * t / (c + 1)))
        self.g0 = kern(np.arange(-c, c + 1)).astype(np.float32); self.g0 /= self.g0.sum()          # Ausgabe auf einem Eingangs-Abtastwert
        self.g1 = kern(np.arange(-c, c) + 0.5).astype(np.float32); self.g1 /= self.g1.sum()        # Ausgabe mitten zwischen zweien
        self.puf = np.zeros(c, np.float32)          # Eingang ab Index a0
        self.a0, self.m = -c, 0                     # a0: Eingangs-Index von puf[0]; m: nächster Ausgabe-Index

    def rein(self, x):
        c = self.C
        self.puf = np.concatenate([self.puf, np.asarray(x, np.float32)])
        ende = self.a0 + len(self.puf) - 1          # letzter vorhandener Eingangs-Index
        # letzter Ausgabe-Index, dessen Fenster ganz da ist: gerade m → p = 1,5 m, braucht p + c; ungerade m → q = (3 m − 1) / 2, braucht q + c
        m1 = self.m
        while True:
            oben = (3 * m1 // 2) + c
            if oben > ende: break
            m1 += 1
        if m1 == self.m: return np.zeros(0, np.float32)
        ms = np.arange(self.m, m1)
        f0 = np.lib.stride_tricks.sliding_window_view(self.puf, 2 * c + 1) @ self.g0      # f0[i]: Mitte bei puf-Index i + c
        f1 = np.lib.stride_tricks.sliding_window_view(self.puf, 2 * c) @ self.g1          # f1[i]: zwischen puf-Index i + c − 1 und i + c
        aus = np.empty(len(ms), np.float32)
        g = ms % 2 == 0
        aus[g] = f0[(3 * ms[g] // 2) - self.a0 - c]
        aus[~g] = f1[((3 * ms[~g] - 1) // 2) - self.a0 - c + 1]
        self.m = m1
        behalten = (3 * m1 // 2) - c - 1            # ab hier braucht die nächste Ausgabe den Eingang
        if behalten > self.a0:
            self.puf = self.puf[behalten - self.a0:]; self.a0 = behalten
        return aus


class Bezug:
    """Der gespielte Ton (16 kHz) auf einer Zeitleiste. Raster-Index = (Zeit − Epoche) × RATE."""

    def __init__(self, sekunden=8.0):
        self.gr = int(sekunden * RATE)
        self.ring = np.zeros(self.gr, np.float32)
        self.epoche, self.ende, self.spruenge = None, 0, 0
        self.ab = Abtaster()
        self.sperre = threading.Lock()

    def fuettern(self, y24, t):
        """y24: der Block, wie er an den Lautsprecher geht (float32, 24 kHz, mono); t: Zeit kurz vor dem Schreiben."""
        with self.sperre:
            if self.epoche is None: self.epoche, self.ende = t, 0
            soll = int(round((t - self.epoche) * RATE))
            if soll > self.ende + int(LUECKE_S * RATE):          # zu spät: der Puffer war leer, es gab eine Pause
                self._null(self.ende, soll); self.ende = soll; self.spruenge += 1
                self.ab = Abtaster()
            x = self.ab.rein(y24)
            if len(x):
                i = np.arange(self.ende, self.ende + len(x)) % self.gr
                self.ring[i] = x[-self.gr:] if len(x) > self.gr else x
                self.ende += len(x)

    def _null(self, a, b):
        if b - a >= self.gr: self.ring[:] = 0
        elif b > a: self.ring[np.arange(a, b) % self.gr] = 0

    def lesen(self, g0, n):
        """Bezugston im Raster [g0, g0 + n); wo nichts (mehr) liegt: Null."""
        with self.sperre:
            aus = np.zeros(n, np.float32)
            a, b = max(g0, self.ende - self.gr, 0), min(g0 + n, self.ende)
            if b > a: aus[a - g0:b - g0] = self.ring[np.arange(a, b) % self.gr]
            return aus

    def raster(self, t):
        return None if self.epoche is None else int(round((t - self.epoche) * RATE))

    def spielt(self, t):
        """Läuft gerade Musik (liegt für die Zeit t Bezugston vor)?"""
        with self.sperre:
            return self.epoche is not None and self.epoche + self.ende / RATE > t - 0.25


def verzug_schaetzen(mik, bez, d_min, d_max):
    """Um wie viele Abtastwerte kommt der Bezugston im Mikrofon später an? mik: L Werte ab Raster g0; bez: Bezug ab Raster
    g0 − d_max (L + d_max − d_min Werte). → (verzug, güte); güte = Höhe der Spitze gegen das Umfeld (ab etwa 6 verlässlich)."""
    L = len(mik); gr = 1 << int(np.ceil(np.log2(L + d_max - d_min + 1)))
    M = np.fft.rfft(mik, gr); B = np.fft.rfft(bez, gr)
    k = np.conj(M) * B                          # c[s] = Σ mik[n] · bez[n + s]
    f = np.fft.rfftfreq(gr, 1.0 / RATE)
    k = k / (np.abs(k) + 1e-9 * (np.abs(k).max() + 1e-12)); k[(f < 200) | (f > 6000)] = 0
    c = np.fft.irfft(k, gr)
    # mik[n] ≈ bez_zeit[n − D]; bez beginnt d_max vor mik: Spitze bei Verschiebung s = d_max − D, s in [0, d_max − d_min]
    bereich = np.abs(c[:d_max - d_min + 1])
    s = int(np.argmax(bereich)); spitze = float(bereich[s])
    rest = np.delete(bereich, np.arange(max(0, s - 8), min(len(bereich), s + 9)))
    guete = spitze / (float(np.median(rest)) * 3 + 1e-9) if len(rest) else 0.0
    return d_max - s, guete


class Filter:
    """Lernender Abzug im Frequenzbereich, in TEILE Abschnitten von je N Werten (zusammen 160 ms)."""

    def __init__(self, n=N, teile=TEILE, mu=0.45):
        self.n, self.p, self.mu = n, teile, mu
        self.W = np.zeros((teile, n + 1), np.complex64)
        self.X = np.zeros((teile, n + 1), np.complex64)
        self.x_alt = np.zeros(n, np.float32)
        self.Px = None
        self.k = 0

    def leeren(self):
        self.W[:] = 0; self.k = 0

    def schritt(self, d, x):
        """d: Mikrofon-Block, x: Bezug dazu (schon um den Verzug verschoben). → (rest, schätzung). Gelernt wird in lernen()."""
        n = self.n
        self.X = np.roll(self.X, 1, axis=0)
        self.X[0] = np.fft.rfft(np.concatenate([self.x_alt, x])); self.x_alt = x.astype(np.float32, copy=True)
        y = np.fft.irfft((self.W * self.X).sum(0), 2 * n)[n:].astype(np.float32)
        return d - y, y

    def lernen(self, e, gang=1.0):
        """Den Filter nach dem Rest e dieses Blocks nachführen. gang: 0…1, wie schnell (klein, wenn ein Mensch dazwischenspricht)."""
        if gang <= 0: return
        n = self.n
        E = np.fft.rfft(np.concatenate([np.zeros(n, np.float32), e]))
        px = (self.X.real ** 2 + self.X.imag ** 2).sum(0)
        self.Px = px if self.Px is None else 0.7 * self.Px + 0.3 * px
        self.W += np.conj(self.X) * ((self.mu * gang / (self.Px + 1e-3 * float(self.Px.mean()) + 1e-8)) * E)
        j = self.k % self.p                             # Zwang: je Block ein Abschnitt zurück auf N Werte (hält den Filter kausal)
        w = np.fft.irfft(self.W[j], 2 * n); w[n:] = 0; self.W[j] = np.fft.rfft(w)
        self.k += 1


class Echo:
    """Verbindet Bezug, Verzug und Filter. mikro(block, t) je Mikrofon-Block; gibt den Block bereinigt oder unverändert zurück."""

    def __init__(self, bezug=None, melden=print):
        self.bez = bezug or Bezug()
        self.fil = Filter()
        self.melden = melden
        self.g = None                   # Raster-Index des nächsten Mikrofon-Blocks
        self.hist = np.zeros(int((VERZUG_FENSTER_S + 0.5) * RATE), np.float32); self.hist_ende = 0
        self.verzug, self.guete, self.verzug_t, self.spruenge = None, 0.0, -1e9, 0
        self.guete_letzt, self.spielt_seit = 0.0, None
        self.ed = self.ee = 1e-9
        self.wirkt, self.gut_seit, self.schlecht_seit = False, None, None
        self.bloecke = 0                # Blöcke mit Bezug, seit der Filter (neu) lernt
        self.lauter = 0
        self.q = self.boden = None      # Rest / Schätzung: geglättet, und der tiefste Wert der letzten Zeit
        self.melde_t = -1e9
        self.stand = {"an": False, "verzug_ms": None, "db": 0.0, "wirkt": False}

    def _verzug(self, t):
        L = int(VERZUG_FENSTER_S * RATE)
        if self.hist_ende < L: return
        d_min, d_max = int(VERZUG_MIN_S * RATE), int(VERZUG_MAX_S * RATE)
        g0 = self.g - L
        mik = self.hist[-L:]
        bez = self.bez.lesen(g0 - d_max, L + d_max - d_min)
        if float(np.abs(bez).max()) < 1e-4 or float(np.abs(mik).max()) < 1e-5: return
        v, gu = verzug_schaetzen(mik, bez, d_min, d_max)
        self.verzug_t = t; self.guete_letzt = gu
        if gu < 5.0: return
        if self.verzug is None or abs(v - self.verzug) > 8:
            if self.verzug is not None and abs(v - self.verzug) > self.fil.n: self.bloecke = 0      # weit daneben: neu einlernen
            self.verzug = v
        self.guete = gu

    def mikro(self, d16, t):
        """d16: Mikrofon-Block (bytes S16_LE, N Werte, mono); t: Zeit, zu der er gelesen war. → bytes gleicher Länge."""
        d = np.frombuffer(d16, np.int16).astype(np.float32) / 32768.0
        n = len(d)
        if self.bez.epoche is None: return d16
        soll = self.bez.raster(t) - n
        if self.g is None or abs(soll - self.g) > int(0.6 * RATE): self.g = soll; self.verzug_t = -1e9      # (neu) einhängen: der Lese-Faden hing oder es fehlt Ton
        g0 = self.g; self.g += n
        self.hist = np.concatenate([self.hist[n:], d]); self.hist_ende = min(self.hist_ende + n, len(self.hist))
        if not self.bez.spielt(t):                              # keine Musik: nichts abziehen
            if self.stand["an"]: self.stand.update(an=False, wirkt=False)
            self.wirkt, self.gut_seit, self.schlecht_seit, self.spielt_seit = False, None, None, None
            return d16
        if self.bez.spruenge != self.spruenge: self.spruenge = self.bez.spruenge; self.verzug_t = -1e9      # Pause in der Musik: Verzug neu messen
        if t - self.verzug_t > (VERZUG_ALLE_S if self.verzug is not None else 0.5): self._verzug(t)
        if self.spielt_seit is None: self.spielt_seit = t
        if self.verzug is None:                                            # die gespielte Musik ist im Mikrofon (noch) nicht wiederzufinden
            if t - self.spielt_seit >= 6.0 and t - self.melde_t >= MELDEN_S:
                self.melde_t = t
                self.melden(f"  Echo-Unterdrückung: gespielte Musik im Mikrofon nicht wiederzufinden (Güte {self.guete_letzt:.1f}, nötig 5), nicht in Betrieb, Mikrofon unverändert")
            return d16
        if n != self.fil.n: return d16
        vor = min(VOR, max(0, self.verzug))
        x = self.bez.lesen(g0 - self.verzug + vor, n)
        ex = float(np.dot(x, x))
        yd = float(np.dot(d, d))
        e, y = self.fil.schritt(d, x)
        ee = float(np.dot(e, e))
        ton = ex > 1e-7 * n
        if ton:                                                            # gelernt wird nur, wenn gerade Ton aus dem Lautsprecher kommt
            # Anlernen (rund 3 s) oder noch nicht wirksam: volle Fahrt. Danach nach dem Verhältnis Schätzung zu Rest: spricht ein Mensch
            # dazwischen, ist der Rest groß gegen die Schätzung, und der Filter lernt langsam, damit er die Stimme nicht mit abzieht.
            # Maß: Rest geteilt durch Schätzung. Ohne Stimme liegt es beim eingelernten Filter tief (boden, der kleinste geglättete Wert der
            # letzten Zeit); mit Stimme steigt es auf ein Vielfaches.
            q = ee / (float(np.dot(y, y)) + 1e-12)
            self.q = q if self.q is None else 0.8 * self.q + 0.2 * q
            self.boden = self.q if self.boden is None else min(self.boden * 1.01, self.q)
            gang = 1.0 if (self.bloecke < 90 or not self.wirkt) else min(1.0, max(0.03, 4.0 * self.boden / (q + 1e-12)))
            self.fil.lernen(e, gang)
        if ton:                                                  # nur zählen, wenn gerade Ton aus dem Lautsprecher kommt
            self.bloecke += 1
            self.ed = 0.985 * self.ed + 0.015 * yd; self.ee = 0.985 * self.ee + 0.015 * ee
        db = 10 * np.log10((self.ed + 1e-12) / (self.ee + 1e-12))
        if db >= WIRKT_DB and self.bloecke >= 60:
            self.schlecht_seit = None
            if self.gut_seit is None: self.gut_seit = t
            if not self.wirkt and t - self.gut_seit >= 2.0:
                self.wirkt = True; self.melden(f"  Echo-Unterdrückung in Betrieb: Musik im Mikrofon {db:.0f} dB leiser (Verzug {self.verzug * 1000 / RATE:.0f} ms)"); self.melde_t = t
        else:
            self.gut_seit = None
            if db < WIRKT_AUS_DB and self.wirkt:
                if self.schlecht_seit is None: self.schlecht_seit = t
                if t - self.schlecht_seit >= 8.0:
                    self.wirkt = False; self.fil.leeren(); self.bloecke = 0; self.schlecht_seit = None; self.q = self.boden = None
                    self.melden(f"  Echo-Unterdrückung außer Betrieb: senkt die Musik nur noch um {db:.0f} dB, Mikrofon wieder unverändert, lernt neu")
            else: self.schlecht_seit = None
        self.stand.update(an=True, verzug_ms=round(self.verzug * 1000 / RATE), db=round(float(db), 1), wirkt=self.wirkt)
        if t - self.melde_t >= MELDEN_S:
            self.melde_t = t
            self.melden(f"  Echo-Unterdrückung: Musik im Mikrofon {db:.0f} dB leiser, Verzug {self.verzug * 1000 / RATE:.0f} ms, "
                        + ("in Betrieb" if self.wirkt else f"nicht in Betrieb (nötig {WIRKT_DB:.0f} dB), Mikrofon unverändert"))
        if not self.wirkt: return d16
        if ee > 1.5 * yd + 1e-9:                                           # der Abzug macht diesen Block lauter: roh durchlassen
            self.lauter += 1
            if self.lauter >= 12: self.fil.leeren(); self.bloecke = 0; self.lauter = 0; self.q = self.boden = None
            return d16
        self.lauter = 0
        return (np.clip(e, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes()


BEZUG = Bezug()
_ECHO = None
_FEHLER = [0]


def fuettern(y24, t):
    """Aufruf aus musik.py für jeden Block, der an den Lautsprecher geht. Fehler bleiben hier."""
    if not AN: return
    try: BEZUG.fuettern(y24, t)
    except Exception as e:
        _aus(e)


def abziehen(d16, t):
    """Aufruf aus dem Lese-Faden des Mikrofons für jeden Block. → der Block, bereinigt oder unverändert."""
    global _ECHO
    if not AN: return d16
    try:
        if _ECHO is None: _ECHO = Echo(BEZUG)
        return _ECHO.mikro(d16, t)
    except Exception as e:
        _aus(e); return d16


def _aus(e):
    global AN
    _FEHLER[0] += 1
    if _FEHLER[0] >= 3 and AN:
        AN = False
        print(f"  Echo-Unterdrückung abgeschaltet nach Fehler ({type(e).__name__}: {str(e)[:80]}); das Hören läuft unverändert weiter", flush=True)


def stand():
    return dict(_ECHO.stand) if _ECHO is not None else {"an": False, "verzug_ms": None, "db": 0.0, "wirkt": False}
