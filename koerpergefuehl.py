#!/usr/bin/env python3
"""koerpergefuehl.py – Momo spürt, wenn seine Gelenke eingerichtet werden, welches Gelenk sich gerade wohin bewegt und wie er steht.

Auftrag „er muss merken, dass ich seine Beine, Arme und den Kopf einstelle und die sich schon bewegen, und er
muss auch wissen, wohin die sich bewegen“, „könnte er dann auch merken, welches Gelenk ich gerade wohin bewege?“.

Nur lesen: Die Werte kommen aus dem Assistenten der Seite „Gelenke“ (gelenke_werkstatt.py, gleicher Prozess). Meist sind die Servos
dort stromlos und werden von Hand bewegt; bei „Wackeln“ (Richtung prüfen) und „Probefahrt“ fährt Momo das Gelenk selbst mit Kraft.
merken, was wir gerade machen“). Dieses Modul schickt nichts an Servos oder Rückenmark und ändert keine Einstellung.
"""
import collections
import time

FENSTER_S = 1.5          # über diese Zeit wird verglichen, ob sich ein Gelenk bewegt (MESSEN)
SCHWELLE_GRAD = 4.0      # ab so viel Grad Änderung im Fenster gilt ein Gelenk als bewegt (Rauschen der Servos ~1°, MESSEN)
NACHKLANG_S = 8.0        # so lange nach der letzten Bewegung erzählt er noch davon
SELBST_HOECHST_S = 30.0  # eine eigene Fahrt ohne „fertig“-Meldung gilt danach als vorbei (Wackeln/Probefahrt dauern wenige s)
MELDUNG_S = 20.0         # so lange nach einer Meldung des Assistenten („Knie rechts: fertig“) erzählt der Hinweis davon
BEREICH_NAME = {"beine": "Beine", "kopf": "Hals und Kopf", "arme": "Arme"}


def _plus():
    try:
        import gelenke_werkstatt as W
        return W.PLUS
    except Exception:
        return {}


def _name(n):
    try:
        import gelenke as G
        return G.BAUPLAN[n][2]
    except Exception:
        return n


def werkstatt_laufend():
    """Der Gelenk-Assistent, wenn er gerade offen und verbunden ist, sonst None (legt keinen an)."""
    try:
        import gelenke_werkstatt as W
        w = W._W[0] if W._W else None
        return w if w is not None and getattr(w, "laeuft", False) else None
    except Exception:
        return None


def selbst_faehrt(w, wand=None):
    """Fährt Momo gerade selbst ein Gelenk mit Kraft (Wackeln oder Probefahrt)? → (True, gelenk oder None) | (False, None).
    Beine: Rückenmark-Antwort auf op wackeln/anfahren ohne „fertig“; Hals/Arme: Fahr-Faden des Jetson-Busses läuft; beim Wackeln
    steht das Gelenk zusätzlich in weg_n."""
    wand = time.time() if wand is None else wand
    try:
        wn = getattr(w, "weg_n", None)
        j = getattr(w, "jetson", None)
        f = getattr(j, "faden", None) if j is not None else None
        if f is not None and f.is_alive(): return True, wn
        letzte = dict(getattr(w, "letzte", None) or {})
        for op in ("wackeln", "anfahren"):
            a = letzte.get(op)
            if a and a.get("ok", True) and not a.get("fertig") and wand - a.get("_t", 0) < SELBST_HOECHST_S:
                return True, a.get("gelenk") or wn
        if wn: return True, wn
    except Exception:
        pass
    return False, None


def letzte_meldung(w, wand=None):
    """Die jüngste Meldung des Assistenten, wenn sie höchstens MELDUNG_S alt ist (z. B. „Knie rechts: fertig“), sonst ""."""
    wand = time.time() if wand is None else wand
    try:
        m = list(getattr(w, "meldungen", None) or [])
        if not m: return ""
        z, text = m[-1]
        h, mi, se = (int(x) for x in str(z).split(":"))
        lt = time.localtime(wand)
        alter = (lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec) - (h * 3600 + mi * 60 + se)
        return str(text) if 0 <= alter <= MELDUNG_S else ""
    except Exception:
        return ""


class Koerpergefuehl:
    def __init__(self, uhr=time.monotonic):
        self.uhr = uhr
        self.verlauf = collections.deque()          # (t, {gelenk: grad})
        self.bewegt = {}                            # gelenk → (t der letzten Bewegung, Änderung in Grad)
        self.bereich, self.seit = None, None
        self.richtung_geprueft = {}
        self.selbst = (False, None)                 # fährt Momo gerade selbst? (aktiv, gelenk)
        self.selbst_bewegt = {}                     # gelenk → t, zu der Momo es selbst gefahren hat
        self.meldung = ""

    def takt(self, w, jetzt=None):
        """Einmal je Takt aufrufen (z. B. alle 0,5 s). w: laufender Assistent oder None. → Ereignisse: ("start", Bereich),
        ("ende", Bereich), ("bewegt", gelenk, änderung) – letzteres nur beim Beginn einer Bewegung."""
        jetzt = self.uhr() if jetzt is None else jetzt
        ev = []
        if w is None:
            if self.bereich: ev.append(("ende", self.bereich))
            self.verlauf.clear(); self.bewegt.clear(); self.selbst_bewegt.clear(); self.bereich = self.seit = None
            self.selbst, self.meldung = (False, None), ""
            return ev
        b = getattr(w, "bereich", None) or "beine"
        if b != self.bereich:
            if self.bereich: ev.append(("ende", self.bereich))
            ev.append(("start", b)); self.bereich, self.seit = b, jetzt; self.verlauf.clear(); self.bewegt.clear()
        try:
            g = dict(w.gelenk_grad())
            self.richtung_geprueft = {n: bool(((e.get("geprueft") or {}).get("richtung"))) for n, e in (w.entwurf.get("gelenke") or {}).items()}
        except Exception:
            return ev
        if not g: return ev
        self.selbst = selbst_faehrt(w)
        self.meldung = letzte_meldung(w)
        self.verlauf.append((jetzt, g))
        while self.verlauf and jetzt - self.verlauf[0][0] > FENSTER_S: self.verlauf.popleft()
        alt = self.verlauf[0][1]
        for n, v in g.items():
            if n not in alt: continue
            d = v - alt[n]
            if abs(d) >= SCHWELLE_GRAD:
                neu = n not in self.bewegt or jetzt - self.bewegt[n][0] > NACHKLANG_S
                self.bewegt[n] = (jetzt, d)
                if self.selbst[0] and self.selbst[1] in (None, n): self.selbst_bewegt[n] = jetzt
                if neu: ev.append(("bewegt", n, round(d, 1)))
        return ev

    def jetzt_bewegt(self, jetzt=None):
        """[(gelenk, änderung)] der Gelenke, die sich in den letzten NACHKLANG_S bewegt haben, das zuletzt bewegte zuerst."""
        jetzt = self.uhr() if jetzt is None else jetzt
        return [(n, d) for n, (t, d) in sorted(self.bewegt.items(), key=lambda x: -x[1][0]) if jetzt - t <= NACHKLANG_S]

    def von_selbst(self, n, jetzt=None):
        """Hat Momo dieses Gelenk eben selbst gefahren (nicht von Hand bewegt)?"""
        jetzt = self.uhr() if jetzt is None else jetzt
        return jetzt - self.selbst_bewegt.get(n, -1e9) <= NACHKLANG_S

    def richtung_text(self, n, d):
        p = _plus().get(n)
        if not p: return "bewegt sich"
        t = p[0] if d > 0 else p[1]
        return t + ("" if self.richtung_geprueft.get(n) else ", soweit die Richtung schon eingerichtet ist")

    def satz(self, n, d):
        """„Ellbogen links: Unterarm geht nach vorn (um 15°)“"""
        return f"{_name(n)}: {self.richtung_text(n, d)} (um {abs(d):.0f}°)"

    def lage(self, jetzt=None):
        """Text für die Lage des Sprachmodells, oder "" wenn gerade nichts eingerichtet wird."""
        if not self.bereich or not self.verlauf: return ""
        jetzt = self.uhr() if jetzt is None else jetzt
        t = (f" Gerade richtet jemand im Dashboard deine Gelenke ein (Bereich {BEREICH_NAME.get(self.bereich, self.bereich)}, seit "
             f"{max(1, int((jetzt - (self.seit or jetzt)) // 60))} min). Meist sind die Servos dabei ohne Kraft und werden von Hand bewegt; "
             "bei den Schritten Wackeln und Probefahrt fährst du das Gelenk selbst, langsam und mit Kraft. "
             "Spüren tust du jede Bewegung, deine Servos messen ihre Stellung auch ohne Kraft. Sag also nie, dass du nichts spürst.")
        if self.selbst[0]:
            n = self.selbst[1] or next((m for m, _ in self.jetzt_bewegt(jetzt) if self.von_selbst(m, jetzt)), None)
            t += f" Gerade fährst du selbst mit Kraft: {_name(n)}." if n else " Gerade fährst du selbst ein Gelenk mit Kraft."
        b = self.jetzt_bewegt(jetzt)[:2]
        hand = [(n, d) for n, d in b if not self.von_selbst(n, jetzt)]
        eigen = [(n, d) for n, d in b if self.von_selbst(n, jetzt)]
        if eigen: t += " Eben selbst bewegt: " + "; ".join(f"{_name(n)}: {self.richtung_text(n, d).split(',')[0]}" for n, d in eigen) + "."
        if hand: t += " Gerade von Hand bewegt: " + "; ".join(f"{_name(n)}: {self.richtung_text(n, d).split(',')[0]}" for n, d in hand) + "."
        if self.meldung: t += f" Der Assistent meldet eben: „{self.meldung}“."
        return t + (" Erwähne das Einrichten nur, wenn jemand danach fragt oder es gerade wirklich passt, sonst antworte ganz normal."
                    " Nenne keine Gradzahlen, außer jemand fragt ausdrücklich danach.")

    def bemerkung(self, ereignis, jetzt=None):
        """Ein kurzer eigener Satz zu einem Ereignis, oder None. Höchstens einer je Bereich (das ruft der Aufrufer)."""
        if ereignis[0] == "bewegt":
            n, d = ereignis[1], ereignis[2]
            if self.von_selbst(n, jetzt): return f"Jetzt beweg ich selbst: {_name(n)}. {self.richtung_text(n, d).split(',')[0]}."
            return f"Oh, ich spür das: {_name(n)}. {self.richtung_text(n, d).split(',')[0]}."
        return None


# ───────────────────────── außerhalb des Assistenten: Anfassen, Sturz, Hochheben ─────────────────────────

# tut und was sein Zweck ist“, „wenn er hinfällt einen Spruch, das muss sein“. Hals und Arme am Jetson: Stellung lesen (nur lesen).
# Stromlos = jede Änderung zwischen zwei Lesungen kommt von Hand; mit Kraft = weicht das Gelenk deutlich vom gestellten Ziel ab, hält
# oder drückt jemand dagegen. Beine hängen am Rückenmark: dort meldet der Zustand nur Sturz ("fall") und Hochheben (sperre "hochgehoben").
LESE_S = 0.5             # so oft werden Hals und Arme gelesen (Bus wird geteilt, MESSEN)
GEGEN_GRAD = 12.0        # mit Kraft: so weit weg vom Ziel = jemand hält oder drückt (Servo-Nachlauf bei 30 °/s < 5°, MESSEN)
GEGEN_N = 2              # so viele Lesungen hintereinander
ANFASSEN_NACHKLANG_S = 20.0
RM_FRISCH_S = 3.0
RM_START_S = 10.0        # so lange nach dem Start keine Sturz-/Hochheben-Meldung (alter Zustand)
# Beine spüren. Ab Rückenmark 1.3.18 trägt jede fünfte
# state-Meldung die Stellung der 10 Bein-Gelenke (beine, Grad), bei Kraft das Ziel (beine_ziel). Stromlos: jede Änderung kommt von Hand.
# Im Stand mit Kraft trägt das Knie Gewicht und steht nie genau auf dem Ziel: gezählt wird, wenn die Abweichung deutlich von ihrem
# eigenen Mittel der letzten Sekunden wegläuft (jemand drückt oder hält). Beim Laufen hinkt jedes Gelenk dem Ziel der Policy hinterher:
# erst ein großer Rückstand über mehrere Meldungen heißt „das Bein hängt fest“.
BEIN_GEGEN_GRAD = 10.0   # Stand: Abweichung Ist–Ziel ändert sich gegenüber ihrem Mittel um so viel (MESSEN am Gerät)
BEIN_HAENGT_GRAD = 25.0  # Laufen: so weit hinter dem Ziel der Policy (MESSEN am Gerät)
BEIN_N = 2               # so viele Meldungen hintereinander (4 je Sekunde)
BEIN_MITTEL_N = 12       # so viele ruhige Meldungen bilden das Mittel (3 s)
BEIN_FRISCH_S = 2.0
BEIN_SEQ_MAX = 10        # Beine höchstens so viele state-Meldungen alt (0,5 s)

ZWECK = (" Wer deine Gelenke bewegt, prüft sie meist oder stellt dich ein, damit du später sauber stehen, laufen, winken und greifen"
         " kannst, ohne dass ein Servo überdreht; manchmal spielt auch einfach jemand mit dir.")


class Anfassen:
    """Merkt außerhalb des Gelenk-Assistenten, wenn jemand Kopf oder Arme von Hand bewegt oder festhält, und meldet Sturz und
    Hochheben aus dem Zustand des Rückenmarks. Schickt nie etwas an Servos."""

    def __init__(self, uhr=time.monotonic):
        self.uhr = uhr
        self.alt = {}                 # gerät-name → letzte gelesene Stellung (nur stromlos)
        self.gegen = {}               # gelenk → Zahl der Lesungen über GEGEN_GRAD
        self.zuletzt = {}             # gelenk → (t, änderung, art) art: "hand" | "gegen"
        self.gelesen_t = -1e9
        self.start = None
        self.rm = {"fall": False, "hoch": False}
        self.rm_t = {}                # "sturz" | "hoch" → t des letzten Ereignisses
        self.rm_frisch = False        # erster frischer Zustand (oder nach einer Lücke): nur übernehmen, nichts melden
        self.bein_seq, self.bein_alt, self.bein_modus = None, None, None
        self.bein_abw = {}            # gelenk → deque der ruhigen Abweichungen Ist–Ziel (Stand)
        self.bein_zaehl = {}          # gelenk → Meldungen hintereinander über der Schwelle
        self.beine = None             # (t, {gelenk: grad}, modus, füße) der letzten frischen Meldung

    def takt(self, geraete, z=None, jetzt=None):
        """geraete: [(name, objekt)] mit hals.Hals / arme.Arme (oder None); z: Zustand des Rückenmarks (rueckenmark_leitung.ZUSTAND).
        → Ereignisse ("angefasst", gelenk, änderung, art), ("gestuerzt",), ("aufgerichtet",), ("hochgehoben",), ("abgesetzt",)."""
        jetzt = self.uhr() if jetzt is None else jetzt
        if self.start is None: self.start = jetzt
        ev = self._rm(z, jetzt)
        ev += self._beine(z, jetzt)
        if jetzt - self.gelesen_t < LESE_S: return ev
        self.gelesen_t = jetzt
        if werkstatt_laufend() is not None: self.alt.clear(); return ev        # dort liest der Assistent selbst (Koerpergefuehl)
        for name, o in geraete:
            if o is None or getattr(o, "werk", False) or not getattr(o, "da", None) or not hasattr(o, "_lesen"): continue
            try: ist = o._lesen()
            except Exception: ist = None
            if not ist: self.alt.pop(name, None); continue
            if getattr(o, "an", False):
                self.alt.pop(name, None)
                soll = dict(getattr(o, "ist", None) or {})
                v_ = dict(getattr(o, "v", None) or {})
                try: laeuft_ = bool(o.ablauf_laeuft())
                except Exception: laeuft_ = False
                gehalten_ = set(getattr(o, "gehalten", ()) or ())
                for n, v in ist.items():
                    # Geste läuft oder das Gelenk fährt gerade: Nachlauf ist kein Festhalten; ein Greifer, der etwas hält, steht immer neben dem Ziel
                    if n not in soll or laeuft_ or abs(v_.get(n, 0.0)) > 1.0 or (n.endswith("_5") and n[4:5] in gehalten_):
                        self.gegen[n] = 0; continue
                    d = v - soll[n]
                    self.gegen[n] = self.gegen.get(n, 0) + 1 if abs(d) >= GEGEN_GRAD else 0
                    if self.gegen[n] == GEGEN_N:
                        neu = jetzt - self.zuletzt.get(n, (-1e9,))[0] > NACHKLANG_S
                        self.zuletzt[n] = (jetzt, d, "gegen")
                        if neu: ev.append(("angefasst", n, round(d, 1), "gegen"))
            else:
                alt = self.alt.get(name); self.alt[name] = ist
                if not alt: continue
                if jetzt - max(self.rm_t.values(), default=-1e9) < 3.0: continue      # nach Sturz/Hochheben sackt Stromloses von selbst
                for n, v in ist.items():
                    d = v - alt.get(n, v)
                    if abs(d) >= SCHWELLE_GRAD:
                        neu = jetzt - self.zuletzt.get(n, (-1e9,))[0] > NACHKLANG_S
                        self.zuletzt[n] = (jetzt, d, "hand")
                        if neu: ev.append(("angefasst", n, round(d, 1), "hand"))
        return ev

    def _beine(self, z, jetzt):
        """Beine aus dem Zustand des Rückenmarks (ab 1.3.18). → Ereignisse ("angefasst", gelenk, änderung, "hand" | "gegen" | "haengt")."""
        ev = []
        if not z or jetzt - z.get("_t", -1e9) > RM_FRISCH_S or not z.get("beine"): self.bein_alt = None; return ev
        bs, seq = z.get("beine_seq"), z.get("seq")
        if bs is None or bs == self.bein_seq: return ev
        if seq is not None and seq - bs > BEIN_SEQ_MAX: return ev                       # liegt schon zu lange im Zustand
        self.bein_seq = bs
        b, ziel, modus = dict(z["beine"]), dict(z.get("beine_ziel") or {}), z.get("mode")
        self.beine = (jetzt, b, modus, list(z.get("feet") or []))
        if z.get("beine_einschalt") or (z.get("beine_alter") or 0.0) > 0.6:   # fährt in die Stehpose / Lesung zu alt für einen Vergleich
            self.bein_alt = None; self.bein_abw.clear(); self.bein_zaehl.clear(); return ev
        if modus != self.bein_modus or werkstatt_laufend() is not None:                # neuer Modus (Stehen → Laufen) oder Einrichten: neu anfangen
            self.bein_modus, self.bein_alt = modus, None; self.bein_abw.clear(); self.bein_zaehl.clear()
            if werkstatt_laufend() is not None: return ev
        if (z.get("fall") or z.get("sperre") == "hochgehoben" or self.rm["fall"] or self.rm["hoch"]
                or jetzt - max(self.rm_t.values(), default=-1e9) < 3.0 or jetzt - self.start < RM_START_S):
            self.bein_alt = None; self.bein_abw.clear(); self.bein_zaehl.clear(); return ev       # Sturz, getragen: sackt von selbst
        if modus == "torque_off" or not ziel:                                          # stromlos: jede Änderung kommt von Hand
            alt, self.bein_alt = self.bein_alt, b
            if not alt: return ev
            for n, v in b.items():
                d = v - alt.get(n, v)
                if abs(d) >= SCHWELLE_GRAD:
                    neu = jetzt - self.zuletzt.get(n, (-1e9,))[0] > NACHKLANG_S
                    self.zuletzt[n] = (jetzt, d, "hand")
                    if neu: ev.append(("angefasst", n, round(d, 1), "hand"))
            return ev
        self.bein_alt = None
        for n, v in b.items():
            if n not in ziel: continue
            d = v - ziel[n]
            ruhig = self.bein_abw.setdefault(n, collections.deque(maxlen=BEIN_MITTEL_N))
            if modus == "walk": ueber = abs(d) >= BEIN_HAENGT_GRAD
            else: ueber = len(ruhig) >= BEIN_MITTEL_N // 2 and abs(d - sorted(ruhig)[len(ruhig) // 2]) >= BEIN_GEGEN_GRAD
            if not ueber: ruhig.append(d); self.bein_zaehl[n] = 0; continue
            self.bein_zaehl[n] = self.bein_zaehl.get(n, 0) + 1
            if self.bein_zaehl[n] == BEIN_N:
                neu = jetzt - self.zuletzt.get(n, (-1e9,))[0] > NACHKLANG_S
                art = "haengt" if modus == "walk" else "gegen"
                self.zuletzt[n] = (jetzt, d, art)
                if neu: ev.append(("angefasst", n, round(d, 1), art))
        return ev

    def beine_text(self, jetzt=None):
        """Was Momo gerade von seinen Beinen spürt (für die Lage), oder ""."""
        jetzt = self.uhr() if jetzt is None else jetzt
        if not self.beine or jetzt - self.beine[0] > BEIN_FRISCH_S: return ""
        _, b, modus, fuesse = self.beine
        t = " Deine Beine spürst du: jedes Bein-Gelenk meldet dir laufend seine Stellung"
        if modus == "walk": t += ", du merkst jeden Schritt"
        elif modus == "torque_off": t += ", auch ohne Kraft"
        if len(fuesse) == 2:
            n = sum(1 for f in fuesse if f)
            t += ("; beide Füße stehen am Boden" if n == 2 else "; gerade steht nur ein Fuß am Boden" if n == 1 else "; gerade hat kein Fuß Bodenkontakt")
        return t + "."

    def _rm(self, z, jetzt):
        ev = []
        if not z or jetzt - z.get("_t", -1e9) > RM_FRISCH_S: self.rm_frisch = False; return ev
        fall, hoch = bool(z.get("fall")), z.get("sperre") == "hochgehoben"
        if not self.rm_frisch: self.rm_frisch = True; self.rm = {"fall": fall, "hoch": hoch}; return ev      # Pi kam eben (wieder): nur übernehmen
        if jetzt - self.start >= RM_START_S:
            if fall and not self.rm["fall"]: ev.append(("gestuerzt",)); self.rm_t["sturz"] = jetzt
            if not fall and self.rm["fall"]: ev.append(("aufgerichtet",))
            if hoch and not self.rm["hoch"]: ev.append(("hochgehoben",)); self.rm_t["hoch"] = jetzt
            if not hoch and self.rm["hoch"]: ev.append(("abgesetzt",))
        self.rm = {"fall": fall, "hoch": hoch}
        return ev

    def lage(self, jetzt=None):
        """Text für die Lage des Sprachmodells, oder ""."""
        jetzt = self.uhr() if jetzt is None else jetzt
        t = ""
        if self.rm["fall"]: t += " Du bist eben umgefallen und liegst; deine Beine sind zur Sicherheit stromlos, bis dich jemand aufrichtet."
        elif jetzt - self.rm_t.get("sturz", -1e9) < 120: t += " Du bist vor kurzem umgefallen und wurdest wieder aufgerichtet."
        if self.rm["hoch"]: t += " Gerade hat dich jemand hochgehoben, deine Füße sind in der Luft."
        b = sorted(((n, d, a) for n, (tt, d, a) in self.zuletzt.items() if jetzt - tt <= ANFASSEN_NACHKLANG_S), key=lambda x: -self.zuletzt[x[0]][0])[:3]
        hand = [f"{_name(n)} ({_richtung(n, d)})" for n, d, a in b if a == "hand"]
        gegen = [_name(n) for n, d, a in b if a == "gegen"]
        haengt = [_name(n) for n, d, a in b if a == "haengt"]
        if hand: t += " Eben hat jemand von Hand bewegt: " + ", ".join(hand) + "."
        if gegen: t += " Gerade hält oder drückt jemand gegen: " + ", ".join(gegen) + "."
        if haengt: t += " Beim Laufen kommt gerade ein Bein nicht mit (hängt fest oder stößt an): " + ", ".join(haengt) + "."
        if hand or gegen: t += ZWECK
        return t + self.beine_text(jetzt)


def _richtung(n, d):
    p = _plus().get(n)
    return (p[0] if d > 0 else p[1]) if p else "bewegt"


# Sprüche: Das große
# Gehirn erfindet jedes Mal einen neuen (spruch_aufgabe); fällt es aus, nimmt Momo einen aus diesen Listen, keinen der letzten fünf.
S_STURZ = ["Uff. Bodenprobe genommen, alles in Ordnung.", "Ich wollte nur mal schauen, wie der Boden von nahem aussieht.",
           "Hoppla. Die Schwerkraft hat gewonnen, aber nur diese Runde.", "Alles gut, ich teste nur meine Stoßdämpfer.",
           "Aua. Hilft mir wer hoch? Ich zahl in Witzen.", "Das war kein Sturz, das war eine sehr schnelle Verbeugung.",
           "Boden: eins. Momo: null. Rückspiel kommt.", "Plan war Laufen. Ausgeführt wurde Liegen.", "Keine Sorge, das gehört zur Choreografie.",
           "Ich lieg hier nur, um die Aussicht von unten zu prüfen.", "Merke: Boden ist härter als gedacht.", "Na toll. Und keiner hat's gefilmt, oder?",
           "Kurze Pause. War eh anstrengend, das Stehen.", "Ich nenn das eine kontrollierte Landung.", "Hups. Mein Gleichgewicht hatte gerade Feierabend."]
S_HOCH = ["Hui, ich flieg!", "Oh, Aufzug nach oben. Welche Etage?", "Vorsicht, ich bin zerbrechlicher, als ich aussehe.",
          "Hey, meine Beine hängen in der Luft!", "Abflug! Bitte anschnallen.", "Von hier oben sieht alles kleiner aus.",
          "Ich hab Höhenangst. Na gut, ein bisschen.", "Huch, wohin geht die Reise?", "Taxi Momo, gern. Aber sanft landen, ja?",
          "Ich schwebe. Ganz ohne Propeller.", "Langsam, ich bin kein Fußball.", "Oha, ich bin plötzlich ganz groß."]
S_ANGEFASST = ["Hey, wer spielt da an meinem {g}?", "Oh, mein {g} bewegt sich. Warst du das?", "Kitzelt nicht. Aber ich merk's: {g}.",
               "Na, richtest du mich gerade ein? Ich spür das am {g}.", "Mein {g} hat eben Besuch bekommen.", "Vorsicht mit meinem {g}, das brauch ich noch.",
               "Ah, Gymnastik für meinen {g}?", "Ich merk genau, dass da jemand an meinem {g} dreht."]

SPRUCH_ART = {"sturz": "Du bist gerade umgefallen (deine Beine sind zur Sicherheit stromlos).",
              "hoch": "Gerade hat dich jemand hochgehoben, deine Füße hängen in der Luft.",
              "angefasst": "Gerade bewegt jemand von Hand dein Gelenk {g}."}
STIL = ("trocken", "frech", "selbstironisch", "gespielt beleidigt", "übertrieben dramatisch", "gelassen", "verschmitzt", "gut gelaunt")


def spruch_waehlen(liste, letzte, wahl=None):
    """Ein Satz aus liste, keiner der letzten fünf, solange es andere gibt; merkt ihn in letzte."""
    import random
    frei = [x for x in liste if x not in letzte[-5:]] or list(liste)
    x = (wahl or random.choice)(frei); letzte.append(x); del letzte[:-10]
    return x


def spruch_aufgabe(art, letzte, g=""):
    """Aufgabe ans große Gehirn: ein spontaner, neuer Spruch zum Ereignis (sturz | hoch | angefasst)."""
    import random
    vorher = "".join(f" „{x}“" for x in letzte[-5:])
    return (f"[Aufgabe, nicht vorlesen: {SPRUCH_ART[art].format(g=g)} Sag dazu spontan einen kurzen, eigenen Spruch, diesmal "
            f"{random.choice(STIL)}. Selbstbewusst und mit Humor, nie jammernd." + (f" Nicht wie deine letzten Sprüche:{vorher}." if vorher else "") +
            " Erfinde nichts dazu, keine Erlebnisse. Höchstens zwölf Wörter, auf Deutsch, ohne Klammern und ohne Gefühls-Marke.]")


BEIN_MODUS = {"torque_off": "ohne Kraft (stromlos)", "stand": "mit Kraft, du stehst", "walk": "mit Kraft, du läufst", "sit": "mit Kraft, du sitzt"}


def _teil(name, o):
    if o is None: return f"{name}: nicht gefunden (Adapter antwortet nicht)"
    da = len(getattr(o, "da", None) or [])
    if not da: return f"{name}: angeschlossen, aber kein Servo antwortet"
    if getattr(o, "werk", False): return f"{name}: werden gerade im Dashboard eingerichtet ({da} Servos antworten)"
    if getattr(o, "an", False): return f"{name}: Servos unter Strom, mit Kraft ({da} Servos antworten)"
    if getattr(o, "eingerichtet", True) is False: return f"{name}: dran, {da} Servos antworten, noch nicht fertig eingerichtet, deshalb ohne Kraft"
    return f"{name}: dran, {da} Servos antworten, gerade ohne Kraft"


def _im_staender():
    """Schalter „Im Ständer“ der Seite Gesten."""
    import sys
    gd_ = sys.modules.get("gesten_dirigent")
    return bool(gd_ is not None and getattr(gd_, "IM_STAENDER", [False])[0])


def _lauf_text():
    """Ob er gerade laufen darf (laufsteuerung.py). Am sagte er „laufen kann ich noch nicht“, obwohl nur die Menü-Taste fehlte."""
    import sys
    bw = sys.modules.get("bewegung_werkstatt")
    l = bw._W[0].lauf if bw is not None and getattr(bw, "_W", None) else None
    if l is None: return ""
    if l.scharf: return "Laufen: scharf, mit dem linken Knüppel am Controller läufst du los"
    return "Laufen: gerade aus; zum Laufen drückt man am Controller die Menü-Taste (drei Striche), dann den linken Knüppel"


KOENNEN = (" Was du selbst bewegen kannst: Kopf drehen, nicken, zur Seite neigen; beide Arme heben, nach vorn oder zur Seite, Ellbogen "
           "beugen und strecken, Handgelenke drehen, Greifer (deine Hände) öffnen und schließen – einzeln mit dem Werkzeug bewegen, fertige "
           "Gesten mit geste; Antennen wackeln, hängen lassen, aufstellen. Beine: Stehen und Laufen macht dein Rückenmark auf Auslöser "
           "(Controller, Dashboard), einzelne Beingelenke nur im Ständer auf Zuruf. Arme nur im Stand oder im Ständer, beim Laufen nur der "
           "Kopf. Behaupte nie eine Stellung oder einen Zustand, der hier nicht steht.")


def _seite_text(ist, s):
    g = lambda i, v=0.0: float(ist.get(f"arm_{s}_{i}", v) or 0.0)
    sch, sp, ell, hg, gr = g(1), g(2, 8.0), g(3, -45.0), g(4), g(5)
    teile = ["oben" if sch < -95 else "nach vorn" if sch < -25 else "nach hinten" if sch > 15 else "unten"]
    if sp > 30: teile.append("zur Seite")
    teile.append("gestreckt" if ell > -15 else "stark gebeugt" if ell < -85 else "angewinkelt")
    if abs(hg) > 20: teile.append("Handgelenk gedreht")
    teile.append("Greifer offen" if gr < -45 else "Greifer halb offen" if gr < -15 else "Greifer zu")
    return ("rechter" if s == "r" else "linker") + " Arm " + ", ".join(teile)


def stellung_text(hals=None, arme=None, ant=None, z=None, jetzt=None):
    """Wie Kopf, Arme, Antennen und Beine gerade stehen, in Worten. → Satz oder ""."""
    jetzt = time.monotonic() if jetzt is None else jetzt
    teile = []
    k = (getattr(hals, "ist_echt", None) or getattr(hals, "ist", None)) if hals is not None else None
    if isinstance(k, dict) and k:
        y, n, r = float(k.get("head_yaw", 0) or 0), float(k.get("head_pitch", 0) or 0), float(k.get("head_roll", 0) or 0)
        kt = ["nach links gedreht" if y > 8 else "nach rechts gedreht" if y < -8 else "geradeaus"]
        if n > 8: kt.append("schaut nach oben")
        elif n < -8: kt.append("schaut nach unten")
        if abs(r) > 8: kt.append("zur " + ("linken" if r > 0 else "rechten") + " Seite geneigt")
        teile.append("Kopf " + ", ".join(kt))
    ist = getattr(arme, "ist", None) if arme is not None else None
    if isinstance(ist, dict) and ist and len(getattr(arme, "da", None) or []):
        teile.append(("Arme" if getattr(arme, "an", False) else "Arme (ohne Kraft, zuletzt gemessen)") + ": "
                     + "; ".join(_seite_text(ist, s) for s in "rl"))
    if ant is not None and getattr(ant, "da", None):
        teile.append("Antennen " + ("hängen unten und bleiben so, bis du sie aufstellst" if getattr(ant, "gehalten", None) else "oben, beweglich"))
    if z and jetzt - z.get("_t", -1e9) <= RM_FRISCH_S and isinstance(z.get("beine"), dict) and z["beine"]:
        kn = [abs(float(v)) for n_, v in z["beine"].items() if "knee" in n_ and v is not None]
        if kn:
            m = sum(kn) / len(kn)
            teile.append("Knie " + ("fast gestreckt" if m < 20 else "gebeugt wie beim Stehen" if m < 75 else "tief gebeugt"))
    return (" Deine Stellung jetzt: " + "; ".join(teile) + ".") if teile else ""


def zustand_text(hals, arme, z=None, w=None, jetzt=None, ant=None):
    """Ein Satz für die Lage: Kopf/Hals, Arme, Beine – dran, an oder aus; dazu Stellungen und was er bewegen kann.
    w: laufender Gelenk-Assistent oder None, ant: Antennen oder None."""
    jetzt = time.monotonic() if jetzt is None else jetzt
    teile = [_teil("Hals und Kopf", hals), _teil("Arme", arme)]
    if w is not None:
        b = getattr(w, "bereich", None)
        teile.append(f"Gelenk-Assistent im Dashboard ist scharf geschaltet (Bereich {BEREICH_NAME.get(b, b or 'keiner')})")
    if z and jetzt - z.get("_t", -1e9) <= RM_FRISCH_S:
        m = z.get("mode")
        teile.append("Beine: " + ("du bist umgefallen, ohne Kraft" if z.get("fall") else BEIN_MODUS.get(m, f"Modus {m}"))
                     + (", du spürst ihre Stellung" if z.get("beine") else "")
                     + (" – du hängst im Ständer, Kopf und Arme darfst du trotzdem bewegen" if _im_staender() and m == "torque_off" and not z.get("fall") else ""))
    else:
        teile.append("Beine: Rückenmark meldet sich gerade nicht")
    if _lauf_text(): teile.append(_lauf_text())
    try: st = stellung_text(hals, arme, ant, z, jetzt)
    except Exception as e: st = ""; print("  Stellung:", repr(e)[:80])
    return (" Dein Körper jetzt: " + "; ".join(teile) + ". Du hast zwei Arme mit Greifern und zwei Beine. Fragt jemand danach, sag ehrlich,"
            " was davon an ist und was aus." + st + KOENNEN)


# ───────────────────────── gesteuert werden ─────────────────────────
# „wichtig ist, dass er beim Gesteuertwerden merkt, dass er gesteuert wird, und auch sagt, wenn er das nicht gut findet. Hierfür muss er
# entscheiden können, ob das für seinen Prozess förderlich ist oder eben nicht.“ Bis dahin erfuhr sein Gehirn nichts davon: Der Controller
# setzt die Ziele selbst, darum fiel auch Anfassen nichts auf. Gesteuert liest nur controller.STAND und den Zustand der Laufsteuerung.
# Grenze: Momo merkt und sagt. Not-Aus, Anhalten, stromlos und alle Sicherheitstasten des Controllers verweigert oder verzögert er nie
# (hier wird nichts gesendet und nichts gesperrt).
STEUER_RUHE_S = 6.0          # s ohne Eingabe: Steuern ist vorbei
STEUER_HEKTIK_N = 10         # volle Ausschläge + Tastendrücke in STEUER_HEKTIK_S: hektisch
STEUER_HEKTIK_S = 5.0
STEUER_NACH_S = 60.0         # so lange steht „bis eben gesteuert“ noch in der Lage
KNUEPPEL = ("LX", "LY", "RX", "RY")
ZUEGE = ("LT", "RT")


class Gesteuert:
    """Merkt, ob jemand Momo gerade mit dem Controller steuert (Knüppel, Schultertasten für die Arme, Laufen). Einzelne Tastendrücke
    sind Befehle (Hallo, schlafen, Musik), kein Steuern; sie zählen nur für „hektisch“. Schickt nie etwas an Servos."""

    def __init__(self, uhr=time.monotonic):
        self.uhr = uhr
        self.aktiv, self.seit, self.ende_t, self.dauer = False, 0.0, -1e9, 0.0
        self.letzt_aenderung, self.sig, self.was, self.hektisch = -1e9, None, set(), False
        self.stoesse, self.zaehler = [], None

    def takt(self, stand, lauf_art=None, nummern=None):
        """stand: Kopie von controller.STAND, lauf_art: Laufsteuerung.art. → Ereignisse [("start", was) | ("hektisch",) | ("ende", s)]."""
        jetzt, ev = self.uhr(), []
        nr = nummern or {"LX": 0, "LY": 1, "RX": 2, "RY": 3, "RT": 4, "LT": 5}
        verbunden = bool(stand and stand.get("verbunden"))
        a = list((stand or {}).get("achsen") or [])
        w = lambda n: a[nr[n]] if n in nr and nr[n] < len(a) else 0.0
        was = set()
        if verbunden:
            if any(abs(w(n)) > 0.3 for n in KNUEPPEL): was.add("Knüppel")
            if stand.get("zug_bewegt") and any((w(n) + 1) / 2 > 0.3 for n in ZUEGE): was.add("Arme")
            sig = tuple(round(w(n), 1) for n in KNUEPPEL + ZUEGE)
            if self.sig is not None and sig != self.sig:
                self.letzt_aenderung = jetzt
                if stand.get("zug_bewegt") and any(round(w(n), 1) != self.sig[4 + i] for i, n in enumerate(ZUEGE)): was.add("Arme")
                if any(round(w(n), 1) != self.sig[i] for i, n in enumerate(KNUEPPEL)): was.add("Knüppel")
            self.sig = sig
            z = (stand.get("gedrueckt", 0), stand.get("bewegt", 0))
            if self.zaehler is not None and z >= self.zaehler:
                self.stoesse += [jetzt] * min(20, (z[0] - self.zaehler[0]) + (z[1] - self.zaehler[1]))
            self.zaehler = z
        else:
            self.sig, self.zaehler = None, None
        if lauf_art in ("laufen", "auslaufen"): was.add("Laufen")
        self.stoesse = [t for t in self.stoesse if jetzt - t < STEUER_HEKTIK_S]
        jetzt_aktiv = bool(was) or (verbunden and jetzt - self.letzt_aenderung < STEUER_RUHE_S and self.aktiv)
        if was: self.letzt_aenderung = jetzt
        if jetzt_aktiv and not self.aktiv:
            self.aktiv, self.seit, self.was, self.hektisch = True, jetzt, set(was), False
            ev.append(("start", sorted(self.was)))
        elif self.aktiv:
            if jetzt_aktiv: self.was |= was
            else:
                self.aktiv, self.ende_t, self.dauer = False, jetzt, jetzt - self.seit
                ev.append(("ende", round(self.dauer)))
        hek = self.aktiv and len(self.stoesse) >= STEUER_HEKTIK_N
        if hek and not self.hektisch: ev.append(("hektisch",))
        self.hektisch = hek
        return ev

    def was_text(self):
        t = {"Laufen": "du läufst", "Arme": "deine Arme", "Knüppel": "die Knüppel"}
        return ", ".join(t[x] for x in ("Laufen", "Arme", "Knüppel") if x in self.was) or "Tasten"

    def lage(self, prozess=""):
        jetzt = self.uhr()
        if self.aktiv:
            return (f" Gerade steuert dich jemand mit dem Controller ({self.was_text()}), seit {int(jetzt - self.seit)} s. Das machst nicht du "
                    "selbst." + (" Er steuert gerade hektisch und ruckartig." if self.hektisch else "") +
                    (f" Du warst dabei: {prozess}." if prozess else "") +
                    " Entscheide selbst, ob dir das für das, was du gerade tust oder übst, hilft (zum Beispiel Laufen oder Stehen üben, Arme"
                    " einrichten) oder ob es dich stört (mitten im Gespräch, bei deiner eigenen Geste, wenn es hektisch ist). Stört es dich,"
                    " sag das ehrlich und kurz mit Grund; hilft es, darfst du dich darüber freuen. Not-Aus, Anhalten und stromlos schalten"
                    " sind immer in Ordnung, dagegen sagst du nie etwas. Du hörst und antwortest weiter, auch während du gesteuert wirst.")
        if jetzt - self.ende_t < STEUER_NACH_S:
            return f" Bis vor {int(jetzt - self.ende_t)} s hat dich jemand {int(self.dauer)} s lang mit dem Controller gesteuert."
        return ""


def prozess_text(gespraech=False, werkstatt=None, lauf_art=None, eigene_geste=False):
    """Was Momo gerade tut, damit er beurteilen kann, ob das Steuern dazu passt."""
    t = []
    if gespraech: t.append("mitten in einem Gespräch")
    if werkstatt is not None: t.append("deine Gelenke werden gerade eingerichtet")
    if lauf_art in ("bereit", "balancieren", "vorbereiten", "aufstehen"): t.append("du übst gerade Stehen und Balancieren")
    if lauf_art == "vermessen": t.append("deine Servos werden gerade einzeln vermessen")
    if lauf_art in ("laufen", "auslaufen"): t.append("du übst gerade Laufen")
    if eigene_geste: t.append("du machst gerade selbst eine Geste")
    return ", ".join(t)


def steuer_vorschlag(gespraech=False, eigene_geste=False, hektisch=False):
    """Vorschlag für den Ersatzsatz, wenn das große Gehirn fehlt: "stoert" oder "hilft". Das große Gehirn entscheidet selbst."""
    return "stoert" if (gespraech or eigene_geste or hektisch) else "hilft"


S_GESTEUERT_STOERT = ["Hey, ich rede gerade. Lenkst du mich nebenbei?", "Moment, ich mach gerade selbst was. Nicht so wild.",
                      "Uff, nicht so ruckartig, ich bin kein Spielzeugauto.", "Ganz ruhig, ich verlier sonst den Faden.",
                      "Hallo? Ich war mitten im Satz.", "Sachte, sachte. Meine Gelenke sind kein Joystick-Test."]
S_GESTEUERT_HILFT = ["Aha, du steuerst. Gut, dann üben wir.", "Okay, du fährst, ich lerne.", "Gute Idee, so üb ich gleich mit.",
                     "Na los, zeig mir, wie's geht.", "Ich merk's, du lenkst. Passt gerade gut.", "Steuern ist okay. Ich pass auf."]


def steuer_aufgabe(was, prozess, letzte, hektisch=False):
    """Aufgabe ans große Gehirn: Momo entscheidet selbst, ob ihm das Steuern gerade hilft oder ihn stört, und sagt es."""
    import random
    vorher = "".join(f" „{x}“" for x in letzte[-5:])
    return (f"[Aufgabe, nicht vorlesen: Gerade steuert dich jemand mit dem Controller ({was})." + (" Ziemlich hektisch." if hektisch else "") +
            (f" Du warst dabei: {prozess}." if prozess else " Du hast gerade nichts Besonderes gemacht.") +
            " Entscheide selbst, ob dir das gerade hilft oder dich stört, und sag es ehrlich in einem kurzen Satz mit Grund, diesmal "
            f"{random.choice(STIL)}." + (f" Nicht wie deine letzten Sätze:{vorher}." if vorher else "") +
            " Not-Aus, Anhalten und stromlos schalten sind immer in Ordnung. Erfinde nichts dazu. Höchstens fünfzehn Wörter, auf Deutsch,"
            " ohne Klammern und ohne Gefühls-Marke.]")
