#!/usr/bin/env python3
"""dazwischen.py – merken, dass jemand Momo ins Wort fällt, während er spricht.

„wenn er spricht muss er verstehen was andere sagen, wenn sie ihm ins wort fallen. dann muss er auch das thema
verstehen und darauf eingehen“. Bis dahin hörte Momo während des Sprechens nur auf seinen Namen (Unterbrechen, weckwort.py).

Hindernis am Gerät: Das Mikrofon hört Momos eigene Stimme mit −12 bis −15 dB (Zeilen „Eigenecho“), ein naher Mensch kommt auf −8 bis −13 dB.
Die Echo-Unterdrückung des ReSpeaker wirkt nicht (beide Kanäle gleich, „Gleichlauf 1,00“), die eigene in echo.py kam für Musik nie über
−1 dB (nötig 6 dB). Am Pegel allein ist ein Mensch also nicht von Momo zu unterscheiden.

Weg: Momo weiß, was er gerade abspielt (stimme.py gibt jedes Stück mit seiner Hörbar-Zeit her: gespielt()). Zwei Belege, je 32-ms-Block:
  1. Tonhöhe: Im Mikrofon ist eine stimmhafte Stimme, deren Grundton weder zu Momos eigenem (gespielt, Verzug und Hall berücksichtigt)
  2. Pegel in Momos Pausen: Das Mikrofon ist deutlich lauter, als Momos eigener Ton samt Hall es erklärt.
Ausgelöst wird, wenn einer der Belege in einem kurzen Fenster mehrmals vorkommt. Verzug zwischen Hörbar-Zeit und Mikrofon-Zeit wird aus
der Hüllkurve geschätzt und über die Antworten gemerkt.

Kinder), Raumhall 0,25–0,7 s, Verzug 40–250 ms, AGC wie ReSpeaker, Mensch −16 bis −9 dB: Fehlalarm 0 von 108 Antworten, erkannt 109 von 120,
im Mittel 1,4 s nach dem Sprachbeginn des Menschen (Werte unten; schnellere Einstellungen brachten 5–9 Fehlalarme). Am Gerät nicht gemessen (MESSEN): gespraech.py misst darum zuerst still
mit (Selbst-Einstellung wie beim Unterbrechen) und schaltet erst ein, wenn Momo dabei nicht grundlos abbrechen würde.
Gespeichert wird nichts; Ton und Werte bleiben im Arbeitsspeicher.
"""
import collections
import numpy as np
try:
    import vad as _vad
except Exception:
    _vad = None

R = 16000
B = 512                                  # 32 ms, wie das Mikrofon liefert
FEN = 1024                               # 64 ms Fenster für den Grundton
F_MIN, F_MAX = 70.0, 400.0
# Tonhöhe (Nachbildung: per 0,7, Abstand 0,15 Oktaven, Oktave ±0,1, Hall 6 Blöcke, 4 von 10)
PER_MIK = 0.7                            # so periodisch muss der Mikrofon-Block sein (Stimme)
PER_SPIEL = 0.45                         # ab hier gilt Momos gespielter Block als stimmhaft
ABSTAND_OKT = 0.15                       # so weit (Oktaven) muss der Grundton von Momos eigenem entfernt sein
OKTAVE_TOL = 0.1                         # Momos Oktave (Fehlgriff der Grundton-Suche) zählt nicht als fremd
HALL_BLOECKE = 6                         # Momos Grundton der letzten 6 Blöcke klingt im Raum nach
TON_NOETIG, TON_FENSTER = 4, 10
# Pegel (Nachbildung: Rest über 12 dB, 6 von 12, Hall 5 dB je Block)
REST_DB, PEGEL_NOETIG, PEGEL_FENSTER, HALL_DB = 12.0, 6, 12, 5.0
UEBER_BODEN_DB = 15.0
# (Protokolle 18./19.12.): Fast alle Fehlalarme kamen über den Pegel, mit „61–115 dB über Momos eigenem Ton“ – in Momos Pausen
# zwischen zwei Stücken ist sein Ton −120 dB, und Lüfter und Servos (stärkste Frequenz um 3,6 kHz) reichten für den Treffer. Jetzt zählt
# ein Pegel-Block nur, wenn die Sprach-Erkennung (Silero, wie beim Satz-Erkennen) darin auch Sprache hört. Ohne Modell: wie bisher.
VAD_PEGEL = 0.5
LERN = 30                                # Blöcke (1 s) für Verzug und Verstärkung zu Beginn einer Antwort
VERZUG_MIN, VERZUG_MAX = -3, 15          # Blöcke (−0,1 bis 0,5 s): Weg im Raum, Puffer von arecord, Ungenauigkeit der Hörbar-Zeit
ENDE_S = 0.1                             # nach dem letzten gespielten Ton (plus Verzug) wird nicht mehr gewertet (Nachhall)


def grundton(w):
    """Grundton (Hz, 0 = keiner) und Periodizität 0..1 eines 64-ms-Fensters (YIN, Differenzfunktion über FFT)."""
    w = np.asarray(w, np.float64)
    if len(w) < FEN or float(np.mean(w ** 2)) < 1e-7: return 0.0, 0.0
    w = w[-FEN:] - w[-FEN:].mean()
    lmin, lmax = int(R / F_MAX), int(R / F_MIN)
    W = np.fft.rfft(w, 2 * FEN); ac = np.fft.irfft(W * np.conj(W))[: lmax + 1]
    e = np.cumsum(w ** 2); e0 = e[-1]
    el = e0 - np.concatenate([[0.0], e[:lmax]])
    er = np.concatenate([[e0], e[FEN - 1 - np.arange(1, lmax + 1)]])
    d = (el + er - 2 * ac)[1:]
    cm = d * np.arange(1, lmax + 1) / (np.cumsum(d) + 1e-12)
    unter = np.nonzero(cm[lmin - 1:] < 0.15)[0]
    if len(unter):
        l = lmin - 1 + int(unter[0])
        while l + 1 < lmax and cm[l + 1] < cm[l]: l += 1
    else:
        l = lmin - 1 + int(np.argmin(cm[lmin - 1:]))
    return R / (l + 1), 1.0 - min(1.0, float(cm[l]))


def _db(x):
    return 10.0 * np.log10(float(np.mean(np.asarray(x, np.float64) ** 2)) + 1e-12)


class Dazwischen:
    def __init__(self):
        self.stuecke = collections.deque(maxlen=600)         # (Hörbar-Zeit, Ton 16 kHz): etwa 20 s
        self.verzug = 3                                     # Blöcke; gemerkt über die Antworten
        self.verzug_gelernt = False
        self.boden = collections.deque(maxlen=150)          # Pegel der Blöcke ohne Momos Stimme (Raum)
        self.vs = None                                      # Sprach-Erkennung für die Pegel-Blöcke (eigener Zustand)
        self.neu()

    def neu(self):
        self.aktiv, self.ausgeloest, self.mik = False, False, np.zeros(FEN, np.float32)
        self.M, self.T, self.Fm, self.V = [], [], [], []    # je Mikrofon-Block: Pegel, Zeit, (Grundton, Periodizität), Sprache 0..1
        self.Pe, self.g, self.gesch = -120.0, None, False
        self.fremd_t, self.fremd_p = collections.deque(maxlen=TON_FENSTER), collections.deque(maxlen=PEGEL_FENSTER)
        self.spiel_ref = []                                 # Grundton der gespielten Blöcke (stimmhaft) der letzten Blöcke
        self.spiel_alle = []                                # alle stimmhaften Grundtöne dieser Antwort (Momos Stimmlage)
        self.grund = ""

    # ── was Momo spielt ──
    def gespielt(self, y24, t):
        """Ein gespieltes Stück (24 kHz float) und die Zeit, zu der sein Anfang zu hören ist."""
        y = np.asarray(y24, np.float32)
        if not len(y): return
        n = int(len(y) * 2 / 3)
        y16 = np.interp(np.arange(n) * 1.5, np.arange(len(y)), y).astype(np.float32)
        self.stuecke.append((float(t), y16))

    def _spiel(self, ta, tb):
        """Gespielter Ton im Zeitraum [ta, tb) (16 kHz), Stille, wo nichts gespielt wurde."""
        n = max(1, int(round((tb - ta) * R))); out = np.zeros(n, np.float32)
        for t0, y in tuple(self.stuecke):
            t1 = t0 + len(y) / R
            if t1 <= ta or t0 >= tb: continue
            a, b = int(round((t0 - ta) * R)), int(round((t0 - ta) * R)) + len(y)
            i0, i1 = max(0, a), min(n, b)
            if i1 > i0: out[i0:i1] = y[i0 - a:i1 - a]
        return out

    def _spiel_ende(self):
        return max((t0 + len(y) / R for t0, y in tuple(self.stuecke)), default=-1e9)

    # ── was das Mikrofon hört ──
    def block(self, d16, t, spricht):
        """Ein Mikrofon-Block (S16 mono, 32 ms) mit seiner Lesezeit (monotonic, Ende des Blocks); spricht: Momo spricht gerade.
        → True genau einmal je Antwort, wenn jemand dazwischenredet."""
        x = np.frombuffer(d16, np.int16).astype(np.float32) / 32768.0
        m_db = _db(x)
        if not spricht:
            if self.aktiv: self.neu()
            self.boden.append(m_db)
            return False
        if self.ausgeloest: return False
        if not self.aktiv: self.aktiv = True
        self.mik = np.concatenate([self.mik, x])[-FEN:]
        self.M.append(m_db); self.T.append(float(t)); self.Fm.append(grundton(self.mik)); self.V.append(self._sprache(x))
        i = len(self.M) - 1
        if not self.gesch and i + 1 >= LERN: self._schaetzen()
        if not self.gesch and not self.verzug_gelernt: return False
        return self._werten(i)

    def _sprache(self, x):
        """Wahrscheinlichkeit „Sprache“ dieses Mikrofon-Blocks (Silero); None ohne Modell."""
        if _vad is None or getattr(_vad, "_S", None) is None or len(x) != B: return None
        try:
            if self.vs is None: self.vs = _vad.Strom(R)
            return self.vs.fenster(x)
        except Exception:
            return None

    def _p(self, t_mik, lag):
        """Gespielter Block, der zur Mikrofon-Zeit t_mik (Ende des Blocks) mit Verzug lag (Blöcke) gehört: (Pegel, Grundton, Periodizität)."""
        tb = t_mik - lag * B / R; ta = tb - B / R
        y = self._spiel(tb - FEN / R, tb)
        p = _db(y[-B:]) if np.any(y[-B:]) else -120.0
        f, per = grundton(y) if p > -60 else (0.0, 0.0)
        return p, f, per, ta

    def _schaetzen(self):
        """Verzug (Hüllkurven-Korrelation der ersten LERN Blöcke) und Verstärkung (Mikrofon gegen gespielt, stimmhafte Blöcke)."""
        M = np.array(self.M[:LERN]); best, lag = -9.0, self.verzug
        for k in range(VERZUG_MIN, VERZUG_MAX + 1):
            P = np.array([self._p(t, k)[0] for t in self.T[:LERN]])
            if np.std(P) < 1e-6 or np.std(M) < 1e-6: continue
            c = float(np.corrcoef(P, M)[0, 1])
            if c > best: best, lag = c, k
        if best > 0.3 and VERZUG_MIN < lag < VERZUG_MAX:    # am Rand des Suchbereichs: nicht verlässlich, alter Wert bleibt
            self.verzug = lag if not self.verzug_gelernt else int(round(0.7 * self.verzug + 0.3 * lag))
            self.verzug_gelernt = True
        P = np.array([self._p(t, self.verzug)[0] for t in self.T[:LERN]])
        laut = P > np.max(P) - 15
        self.g = float(np.median(M[laut] - P[laut])) if laut.any() else 0.0
        self.gesch = True

    def _werten(self, i):
        t = self.T[i]
        if t - self.verzug * B / R - B / R > self._spiel_ende() + ENDE_S: return False      # Momo spielt nichts mehr: Nachhall
        p, f_s, per_s, _ = self._p(t, self.verzug)
        if per_s >= PER_SPIEL and f_s > 0: self.spiel_ref.append((i, f_s)); self.spiel_alle.append(f_s)
        self.spiel_ref = [(j, f) for j, f in self.spiel_ref if i - j <= HALL_BLOECKE + 1]
        # 1. Tonhöhe
        fm, pm = self.Fm[i]
        fremd_t = False
        if pm >= PER_MIK and 0 < fm < 0.95 * F_MAX:          # am Rand des Suchbereichs ist der Grundton unsicher
            ref = [f for _, f in self.spiel_ref] or ([float(np.median(self.spiel_alle))] if self.spiel_alle else [])
            if ref:                                           # ohne eigenen Grundton gerade: Momos Stimmlage (Nachhall in Pausen)
                r = [abs(np.log2(fm / f)) for f in ref]
                fremd_t = not any(v < ABSTAND_OKT or abs(v - 1) < OKTAVE_TOL for v in r)
        if fremd_t and self.V[i] is not None and self.V[i] < VAD_PEGEL: fremd_t = False      # Servo-Pfeifen ist periodisch, aber keine Sprache
        self.fremd_t.append(fremd_t)
        # 2. Pegel in Momos Pausen
        self.Pe = max(p, self.Pe - HALL_DB)
        boden = float(np.percentile(self.boden, 5)) if self.boden else -60.0
        g = self.g if self.g is not None else 0.0
        fremd_p = (self.M[i] - (self.Pe + g)) > REST_DB and self.M[i] > boden + UEBER_BODEN_DB
        if fremd_p and self.V[i] is not None and self.V[i] < VAD_PEGEL: fremd_p = False      # Lüfter, Servos, Klopfen: keine Sprache
        self.fremd_p.append(fremd_p)
        if i < LERN // 2: return False
        if sum(self.fremd_t) >= TON_NOETIG: self.grund = f"Tonhöhe {fm:.0f} Hz (Momo {np.median([f for _, f in self.spiel_ref]) if self.spiel_ref else 0:.0f} Hz)"
        elif sum(self.fremd_p) >= PEGEL_NOETIG: self.grund = f"Pegel {self.M[i] - (self.Pe + g):.0f} dB über Momos eigenem Ton"
        else: return False
        self.ausgeloest = True
        return True
