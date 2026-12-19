#!/usr/bin/env python3
"""gesten_dirigent.py – eine Stelle für alle Gesten: Kopf, Arme, Antennen und Display zusammen, egal wer sie auslöst.

Plan:  Auslöser: Sprache („nick mal“, „wink mal“, „gib mir die Hand“ …),
Dashboard (Knopf), Controller (Taste mit Belegung „gestik“) und das Gehirn selbst (Werkzeug „geste“). Alle gehen durch befehl()
und dieselben Prüfungen:
  1. Not-Aus oder Sturz (Zustand des Rückenmarks) → nichts.
  2. Momo schläft → nur Sprache/Dashboard/Controller wecken nichts hier; das Gehirn darf im Schlaf keine Gesten auslösen.
  3. Geste mit Armen, aber Arme nicht eingerichtet/eingeschaltet → Arm-Gesten gehen nicht (Kopf-/Antennen-Gesten schon).
     Arm-Gesten außerdem nur, wenn das Rückenmark frisch „stand“ meldet. Liegt er,
     wird er getragen (torque_off) oder fehlt der Zustand, bleiben die Arme in Ruhe; Werkstatt: MOMO_ARME_OHNE_RUECKENMARK=1.
  4. Beim Gehen: nur Gesten mit beim_gehen (Kopf-Gesten; Winken mit einem Arm erst, wenn WINKEN_BEIM_GEHEN freigegeben ist).
     Alles andere: Menschen-Befehle (Sprache, Dashboard, Controller) lassen Momo erst anhalten (anhalten()) und warten, bis er
     steht; das Gehirn bekommt „erst anhalten“ zurück und hält ihn nicht selbst an (Aufstehen, Hinsetzen und
     Losgehen nur auf Auslöser; im Stand darf er Kopf und Arme selbst bewegen).
  5. Läuft schon eine Geste: Menschen-Befehle brechen sie sanft ab (Rampe) und starten die neue; das Gehirn wartet nicht und
     bekommt „beschäftigt“ zurück.
Die Bewegung selbst und jede Grenze machen hals.py, arme.py und antennen.py (vier Schranken: gesten_echt-Prüfung, Begrenzen in
hals/arme/antennen, EEPROM im Servo). Hier wird nur entschieden und gleichzeitig gestartet.

Die Gesten kommen aus gesten_echt.json (umgerechnet aus gesten.py, siehe gesten_echt.py): Kopf höchstens 30 °/s, Beine nie.

Ein laufender Tanz-Abschnitt wird vom nächsten abgelöst; eine andere Geste unterbricht ein Tanz nie (Gehirn: „beschäftigt“). Beim
Gehen hält ein Tanz Momo nie an, dann tanzt nur der Kopf.
"""
import os, re, threading, time

import gesten_echt

QUELLEN = ("sprache", "dashboard", "controller", "gehirn")
MENSCH = ("sprache", "dashboard", "controller")
# Winken mit einem Arm beim Gehen. Training geprüft 07.12. (Runde 14,
# 0 von 14 Läufen gestürzt); die Prüfung im Studio beim Gehen steht noch aus → bis dahin aus.
WINKEN_BEIM_GEHEN = False
ANHALTEN_WARTEN_S = 3.0            # so lange warten Menschen-Befehle, bis Momo nach anhalten() steht
FRISCH_S = 1.0                     # eigener Laufbefehl so lange gültig (falls der Zustand des Rückenmarks fehlt)
# Werkstatt (Momo im Ständer, ohne Rückenmark): Arm-Gesten auch ohne Zustand des Rückenmarks. Im Betrieb nie setzen.
ARME_OHNE_RUECKENMARK = os.environ.get("MOMO_ARME_OHNE_RUECKENMARK", "0") == "1"
# Schalter „Im Ständer“ (
# müssen einen Neustart überleben“): hängt Momo im Ständer, dürfen Arme auch bei stromlosen Beinen. Gespeichert in einstellungen.json
# („im_staender“), gestik_anschluss setzt ihn beim Start und bei jeder Änderung. Not-Aus und Sturz sperren weiter.
IM_STAENDER = [False]
STEHT_FRISCH_S = 0.5               # „stand“ gilt nur so lange (Zustand kommt 20-mal je Sekunde); danach keine Arm-Gesten
WALK_VERGESSEN_S = 10.0            # so lange gilt ein zuletzt gemeldetes „walk“ noch als Gehen, wenn die Leitung schweigt
TANZ_RUHE_S = 120.0                # nach „hör auf“/Ruhe von einem Menschen tanzt er so lange nicht von selbst weiter
SPRACHE_MAX_WOERTER = 8            # längere Sätze sind Gespräch, keine Bitte um eine Geste (das Gehirn entscheidet dann selbst)

_F = r"(?:\s+(?:mal|bitte|doch|einmal|jetzt|schnell|kurz|nochmal|please|now))*"
SPRACHE = [
    (r"(stopp?|halt|hör auf|hoer auf|aufhören|aufhoeren|lass das|lass es|genug)(\s+(zu\s+)?(winken|nicken|wackeln|tanzen|damit|jetzt))?|stop( (waving|dancing|it|that))?", "Ruhe"),
    (rf"(gib|reich|reiche)(\s+(mir|uns|mal|bitte|doch|jetzt))*\s+(die\s+|deine\s+)?(hand|pfote|flosse)|shake hands|let'?s shake hands|give me your hand", "Hand geben"),
    (rf"(sag|sage){_F}\s+(hallo|hi|servus|moin)(\s+zu\s+\w+)?|begrü(ß|ss)e?(\s+\w+){{1,2}}|say (hello|hi)( to \w+)?", "Hallo"),
    (rf"(wink|winke){_F}\s+(mit\s+)?(links|der linken( hand)?|dem linken arm){_F}|wave( with your)? left( hand)?", "Winken links"),
    (r"(wink|winke)(?:\s+(?:mal|bitte|doch|einmal|jetzt|schnell|kurz|nochmal|uns|mir|zu|zum abschied|zurück|mit rechts|mit der rechten hand|mit der rechten))*|winken|wave( (to|at) (me|us)| hello| goodbye| back)?", "Winken rechts"),
    # am Gerät: „Beide Arme hoch“ und „Kannst du bitte beide Arme heben“ trafen nicht (beide, Wortstellung, Whisper „Armen“)
    (rf"((beide|deine|die)\s+)?(arme|armen|hände|haende)\s+(hoch|rauf|nach oben|heben|hochheben){_F}|(heb|hebe){_F}\s+(die\s+|deine\s+)?(beide\s+)?(arme|armen|hände|haende)(\s+(hoch|an))?|(hands|arms) up", "Arme hoch"),
    (rf"((beide|deine|die|den|deinen)\s+)?((rechte|linke)\w*\s+)?(arm|arme|armen|hände|haende)\s+(runter|herunter|nach unten|senken|sinken lassen|runter nehmen|runternehmen){_F}|(senk|senke|nimm){_F}\s+(die\s+|deine\s+|den\s+|deinen\s+)?(beide\s+)?((rechte|linke)\w*\s+)?(arm|arme|armen|hände|haende)(\s+(runter|herunter))?|lass{_F}\s+(die\s+|deine\s+)?(arme|armen)\s+(sinken|hängen|haengen|runter)|(hands|arms) down", "Ruhe"),
    (rf"(schüttel|schüttle|schuettel|schuettle){_F}\s+(den|deinen)\s+kopf|kopf\s+(schütteln|schuetteln)|shake your head", "Ablehnen"),
    (r"nick(?:\s+(?:mal|bitte|doch|einmal|jetzt|nochmal))+|nicke(?:\s+(?:mal|bitte|doch|einmal|jetzt|nochmal|mit dem kopf))*|nicken|nod( your head)?", "Zustimmen"),
    (rf"(schau|guck|sieh){_F}\s+dich{_F}\s+um|look around", "Umschauen"),
    (rf"(zeig|zeige){_F}\s+(dahin|dorthin|da hin|dort hin|hin)|point (there|over there)", "Zeigen"),
    (rf"(zuck|zucke){_F}\s+(mit den\s+)?schultern|shrug( your shoulders)?", "Schulterzucken"),
    (rf"freu dich{_F}|(jubel|jubele|juble){_F}|cheer", "Freuen"),
]
SPRACHE_RE = [(re.compile(m, re.I), g) for m, g in SPRACHE]
_VERNEINT = re.compile(r"\b(nicht|kein\w*|nie|niemals|nein|don'?t|do not|not|never|no)\b", re.I)
_AUSSAGE = re.compile(r"^(ich|wir|er|sie|es|ihr|man|die|der|das|den|dem|i|we|he|she|they|it|you)\b", re.I)
_MEHRTEILIG = re.compile(r",|;|\b(und|dann|danach|oder|aber|and|then|or|but)\b", re.I)

# Werkzeug für das Gehirn: als Tool-Definition (OpenAI-Format) einhängen,
# Aufruf → Dirigent.befehl(name, "gehirn"). Die Namen kommen beim Start aus gesten_echt.json (enum).
def gehirn_werkzeug(namen):
    return {"type": "function", "function": {
        "name": "geste",
        "description": "Eine Geste mit Kopf, Armen, Antennen und Gesicht machen (z. B. winken, nicken, Hand geben). Nur im Stand mit Armen; "
                       "beim Gehen nur Kopf-Gesten. Benutze sie, wenn sie zum Gespräch passt, nicht ständig.",
        "parameters": {"type": "object", "properties": {"name": {"type": "string", "enum": sorted(namen) + ["Ruhe"]}},
                       "required": ["name"]}}}


def befehl_aus_text(text):
    """Sprachbefehl → Name der Geste („Ruhe“ für „Arme runter“ oder „hör auf“) oder None. Nur kurze, ausdrückliche Befehle,
    kein Raten (siehe SPRACHE)."""
    if not text: return None
    t = str(text).strip()
    # „Kannst du bitte beide Arme heben?“ ist eine Bitte; andere Fragen nicht
    if re.match(r"^\W*(((hey|hallo|hi|ok|okay)\s+)?momo\W+)?(kannst|könntest|koenntest|würdest|wuerdest)\s+du\s+(bitte|mal)\b[^?]*\?\s*$", t, re.I):
        t = t.rstrip(" ?")
    if "?" in t: return None
    t = re.sub(r"^\W*((hey|hallo|hi|ok|okay)\s+)?momo\W+", "", t, flags=re.I)             # Anrede vorn weg
    t = re.sub(r"[\s.!]*(\b(bitte|momo|please)\b)?[\s,.!]*$", "", t, flags=re.I).strip()   # Anrede/„bitte“ hinten weg
    t = re.sub(r"[.!]+", "", t).strip()
    if not t or len(re.findall(r"\w+", t)) > SPRACHE_MAX_WOERTER or _MEHRTEILIG.search(t): return None
    if re.match(r"(kannst|könntest|koenntest|willst|magst|würdest|wuerdest|can|could|would|will)\b", t, re.I):
        if not re.search(r"\b(mal|bitte|please)\b", t, re.I): return None                  # „Kannst du winken“ ist eine Frage
        t = re.sub(r"^\w+\s+(du|you)\s+", "", t, flags=re.I)
    t = re.sub(r"^((mal|bitte|doch|jetzt|ok|okay|so|please)\s+)+", "", t, flags=re.I)
    if _AUSSAGE.match(t): return None
    for r, g in SPRACHE_RE[:1]:                                                            # „hör auf“, „stopp“ vor der Verneinungs-Prüfung
        if r.fullmatch(t): return g
    if _VERNEINT.search(t): return None
    for r, g in SPRACHE_RE[1:]:
        if r.fullmatch(t): return g
    return None


class Laufzustand:
    """Läuft Momo gerade? Für hals.laeuft und den Dirigenten. → wz (rad/s) beim Gehen, sonst None.
    Vorsichtig: Gehen gilt, wenn das Rückenmark "walk" meldet ODER der Jetson eben selbst einen Laufbefehl geschickt hat
    (der Zustand kommt 20-mal je Sekunde; fehlt er, zählt der eigene Befehl)."""

    def __init__(self, zustand=None, uhr=time.monotonic):
        import rueckenmark_leitung as RL
        self.Z = RL.ZUSTAND if zustand is None else zustand
        self.frisch_s = RL.FRISCH_S
        self.uhr = uhr
        self.cmd = None                                # (mode, wz, Uhr) des letzten eigenen Laufbefehls

    def befehl_gesendet(self, m):
        """Vom Jetson ans Rückenmark geschickten cmd hier mitteilen ({"t":"cmd","mode":…,"wz":…})."""
        if isinstance(m, dict) and m.get("t") == "cmd": self.cmd = (m.get("mode"), float(m.get("wz") or 0.0), self.uhr())

    def __call__(self):
        jetzt = self.uhr()
        eigen = self.cmd is not None and self.cmd[0] == "walk" and jetzt - self.cmd[2] <= FRISCH_S
        # Zustand veraltet und zuletzt „walk“ gemeldet: vorsichtig noch WALK_VERGESSEN_S als Gehen werten (Leitung weg, Momo läuft
        # vielleicht noch); danach nicht mehr (sonst bliebe der Kopf nach einem Neustart des Pi für immer im Laufblick)
        meldet = bool(self.Z) and self.Z.get("mode") == "walk" and jetzt - self.Z.get("_t", -1e9) <= WALK_VERGESSEN_S
        if eigen: return self.cmd[1]
        if meldet: return 0.0
        return None

    def steht(self):
        """Steht er sicher (Rückenmark meldet frisch „stand“, kein Not-Aus, kein Sturz)? Nur dann dürfen die Arme Gesten machen.
        Ohne frischen Zustand: nein (außer Werkstatt, ARME_OHNE_RUECKENMARK)."""
        z = self.Z
        if not z or self.uhr() - z.get("_t", -1e9) > STEHT_FRISCH_S: return ARME_OHNE_RUECKENMARK
        if IM_STAENDER[0] and z.get("mode") == "torque_off" and not z.get("stop") and not z.get("fall"): return True
        return z.get("mode") == "stand" and not z.get("stop") and not z.get("fall")

    def notaus(self):
        """Not-Aus (STOP-Leitung) oder Sturz laut Rückenmark (auch zuletzt gemeldet, wenn der Zustand veraltet ist)."""
        return bool(self.Z) and (bool(self.Z.get("stop")) or bool(self.Z.get("fall")))

    def kopf_halt(self):
        """Müssen Kopf und Antennen stehen bleiben? Bei einem Sturz immer, bei der STOP-Leitung nur beim Gehen: Sie meldet „etwas ist näher als 15 cm“
        (esp32_front.ino) und hält das Laufen an. Im Sitzen fror dadurch der Blick ein."""
        return bool(self.Z) and (bool(self.Z.get("fall")) or (bool(self.Z.get("stop")) and self() is not None))


LAUF_SCHARF = ("vorbereiten", "laufen", "auslaufen", "aufstehen", "vermessen")


class Dirigent:
    def __init__(self, hals=None, arme=None, antennen=None, gesicht=None, laeuft=lambda: None, notaus=lambda: False,
                 wach=lambda: True, anhalten=None, gesten=None, uhr=time.monotonic, warten=time.sleep, melden=print,
                 steht=lambda: ARME_OHNE_RUECKENMARK, kopf_halt=None, lauf_art=lambda: None):
        """hals/arme/antennen: die Steuerungen (oder None, wenn nicht da). gesicht(expr): Display-Ausdruck setzen.
        laeuft(): wz oder None. anhalten(): Rückenmark auf "stand" setzen (nur Menschen-Befehle). gesten: gesten_echt.laden().
        steht(): True, wenn das Rückenmark frisch „stand“ meldet (Laufzustand.steht) – Bedingung für Arm-Gesten."""
        self.hals, self.arme, self.ant, self.gesicht = hals, arme, antennen, gesicht
        self.laeuft, self.notaus, self.wach, self.anhalten, self.steht = laeuft, notaus, wach, anhalten, steht
        self.lauf_art = lauf_art                       # Laufsteuerung.art: ist Laufen scharf, keine Arm-Gesten
        self.abbruch_gemeldet = None                   # Arm-Abbruch nur einmal je Geste ins Protokoll
        halt = kopf_halt or notaus                     # hält Kopf und Antennen an (Laufzustand.kopf_halt); ohne Angabe wie notaus
        self.kopf_halt = lambda: lauf_art() == "vermessen" or halt()      # Servo-Vermessung: nur das Testgelenk darf sich bewegen
        self.letzte = None                             # (Name, Quelle, ok, Grund, time.time()) des letzten Befehls (Dashboard)
        d = gesten if gesten is not None else gesten_echt.laden()
        self.fps = (d or {}).get("fps", 30)
        self.gesten = {n: dict(g, fps=self.fps) for n, g in ((d or {}).get("gesten") or {}).items()}
        self.uhr, self.warten, self.melden = uhr, warten, melden
        self.l = threading.Lock()
        self.aktuell = None                            # (Name, Quelle, Ende (uhr))
        self.aktuell_g = None                          # die laufende Geste selbst (Tanz-Abschnitte stehen nicht in self.gesten)
        self.tanz_ruhe_bis = -1e9                      # bis dahin kein Tanz von selbst (ein Mensch hat „hör auf“ gesagt)
        if self.ant is not None and self.arme is not None:
            import arme as A                           # Arm über Schulter: Antenne ≤ 45°, schon wenn das Ziel dorthin geht (nicht erst am Ist)
            self.ant.arm_grenze = lambda: A.antenne_erlaubt({n: min(self.arme.ist.get(n, 0.0), self.arme.ziel.get(n, 0.0))
                                                             for n in ("arm_l_1", "arm_r_1")})
        if self.arme is not None:                      # in jedem Takt: Not-Aus, Sturz oder Losgehen mit einer Geste, die nur im Stand geht
            self.arme.abbrechen = self._abbrechen_noetig
            self.arme.notaus = self.kopf_halt          # Sturz immer, STOP nur beim Gehen: Arme halten an. Im Stand fror eine lose STOP-Leitung die Arme ein, auch die Grundstellung
        if self.hals is not None:
            self.hals.abbrechen = self.kopf_halt
        if self.ant is not None:
            self.ant.notaus = self.kopf_halt           # Sturz, STOP beim Gehen: Antennen-Geste hört sofort auf. Im Stand zeigen sie Berührungen weiter an

    def namen(self):
        return sorted(self.gesten)

    def liste(self):
        """Für Dashboard und Controller-Belegung: [{name, text, gruppe, arme, beim_gehen, dauer}]."""
        return [dict(name=n, text=g.get("text", ""), gruppe=g.get("gruppe"), arme=g.get("arme", False),
                     beim_gehen=self._beim_gehen(g, n), dauer=g.get("dauer")) for n, g in sorted(self.gesten.items())]

    def _abbrechen_noetig(self):
        if self.notaus(): return True
        a = self.aktuell
        if a is None: return False
        g = self.aktuell_g if self.aktuell_g is not None else self.gesten.get(a[0])
        if g is None or self._arme_duerfen(g, a[0]): return False
        if self.abbruch_gemeldet is not a:
            self.abbruch_gemeldet = a
            self.melden(f"  Arme: {a[0]} ({a[1]}) abgebrochen: " + ("Laufen ist scharf" if self._lauf_scharf() else "nicht mehr sicher im Stand"))
        return True

    def _arme_duerfen(self, g, name):
        """Arm-Teil darf (weiter)laufen: im Stand, oder beim Gehen, wenn die Geste dafür freigegeben ist."""
        if self.laeuft() is not None or self._lauf_scharf(): return self._beim_gehen(g, name)
        return bool(self.steht())

    def _lauf_scharf(self):
        """Laufsteuerung tritt gerade (vorbereiten, laufen, auslaufen, aufstehen)? Dann zählt sie als Gehen, auch wenn
        das Rückenmark kurz „stand“ meldet. Balancieren im Stand zählt nicht."""
        try: return self.lauf_art() in LAUF_SCHARF
        except Exception: return False

    def _beim_gehen(self, g, name):
        if not g.get("beim_gehen"): return False
        if g.get("arme") and not WINKEN_BEIM_GEHEN: return False
        return True

    def arme_bereit(self):
        return bool(self.arme) and getattr(self.arme, "an", False) and getattr(self.arme, "eingerichtet", False)

    def beschaeftigt(self):
        a = self.aktuell
        return a is not None and self.uhr() < a[2]

    def befehl(self, name, quelle="dashboard", gesicht=True):
        """Geste auslösen. → (ok, Grund). Grund ist ein kurzer deutscher Satz (für Stimme/Dashboard), bei ok die Geste.
        gesicht=False: Display-Ausdruck nicht setzen (spricht Momo dazu, zeigt das Gesicht sein Gefühl und den Mund)."""
        ok, grund = self._befehl(name, quelle, gesicht)
        self.letzte = (name, quelle, ok, grund, time.time())
        if not ok: self.melden(f"  Geste {name} ({quelle}) nicht: {grund}")
        return ok, grund

    def pruefen(self, name, quelle, g=None):
        """Darf die Geste jetzt laufen? Ohne etwas zu starten oder anzuhalten. g: Geste selbst (Tanz-Abschnitt), sonst aus
        gesten_echt.json. → (ok, Grund)."""
        if quelle not in QUELLEN: return False, f"unbekannte Quelle {quelle}"
        if self.notaus(): return False, "Not-Aus oder Sturz: keine Bewegung"
        if quelle == "gehirn":
            if not self.wach(): return False, "Momo schläft"
            # Selbst entscheiden darf er nur im Stand und wach; beim Gehen nur, was beim Gehen erlaubt ist.
            # Sitzt oder liegt er, wird er getragen oder fehlt der Zustand des Rückenmarks: keine eigenen Gesten.
            if self.laeuft() is None and not self.steht(): return False, "Selbst bewege ich mich nur, wenn ich sicher stehe"
        if name == "Ruhe": return True, "Ruhe"
        g = g if g is not None else self.gesten.get(name)
        if g is None: return False, f"Die Geste {name} kenne ich nicht"
        if g.get("arme") and not self.arme_bereit():
            if self.arme is not None and getattr(self.arme, "eingerichtet", False): return False, "Meine Arme sind gerade ausgeschaltet"
            return False, "Meine Arme sind noch nicht eingerichtet"
        if not self._kann(g): return False, "Kopf und Antennen laufen gerade nicht"
        if g.get("arme") and self._lauf_scharf() and not self._beim_gehen(g, name):
            return False, "Beim Laufen bewege ich die Arme nicht. Erst Laufen ausschalten, dann geht es"
        if self.laeuft() is not None and not self._beim_gehen(g, name):
            if quelle not in MENSCH or self.anhalten is None: return False, "Dafür muss ich erst stehen bleiben"
            return True, "anhalten"
        if g.get("arme") and not self._arme_duerfen(g, name):
            return False, "Mit den Armen geht das nur, wenn ich sicher stehe"
        return True, name

    def _kopf_an(self):
        return self.hals is not None and getattr(self.hals, "an", True)

    def _ant_bewegt(self, g):
        """Antennen da und bewegen sich in dieser Geste wirklich (nicht nur flach in Ruhe)?"""
        if self.ant is None or not getattr(self.ant, "da", True): return False
        b = g.get("bilder") or []
        return any(max(q.get(k, 0.0) for q in b) - min(q.get(k, 0.0) for q in b) > 1.0 for k in ("antenne_l", "antenne_r")) if b else False

    def _kann(self, g):
        """Bewegt sich bei dieser Geste überhaupt etwas (Kopfschleife läuft, Antennen bewegen sich, Arme bereit)?"""
        return self._kopf_an() or self._ant_bewegt(g) or bool(g.get("arme") and self.arme_bereit())

    def _befehl(self, name, quelle, gesicht=True):
        ok, grund = self.pruefen(name, quelle)
        if not ok: return False, grund
        if name == "Ruhe": return self._ruhe(quelle)
        g = self.gesten[name]
        if grund == "anhalten":                        # nur Menschen-Befehle mit anhalten(): erst stehen bleiben
            self.anhalten()
            ende = self.uhr() + ANHALTEN_WARTEN_S
            while self.laeuft() is not None and self.uhr() < ende: self.warten(0.05)
            if self.laeuft() is not None: return False, "Ich bin nicht stehen geblieben"
            ok, grund = self.pruefen(name, quelle)
            if not ok: return False, grund
        with self.l:
            if self.beschaeftigt():
                if quelle not in MENSCH and not self.tanzt(): return False, "beschäftigt"   # eine Geste des Gehirns löst einen Tanz-Abschnitt ab
                self._stoppen()
            if not self._starten(name, g, gesicht): return False, "Kopf, Arme und Antennen laufen gerade nicht"
            self.aktuell, self.aktuell_g = (name, quelle, self.uhr() + g["dauer"]), g
        self.melden(f"  Geste: {name} ({quelle})")
        return True, name

    def tanzen(self, g, quelle="gehirn"):
        """Einen Tanz-Abschnitt spielen (g aus gestik_anschluss.tanz_figur, mit "name"). Dieselben Prüfungen wie befehl(): Not-Aus,
        Schlaf, Arme nur eingerichtet und im Stand. Beim Gehen nie anhalten (Arm-Abschnitt → nein, der Aufrufer nimmt dann einen
        Kopf-Abschnitt). Ein laufender Tanz-Abschnitt wird abgelöst, eine andere laufende Geste nie unterbrochen. → (ok, Grund)."""
        name = str(g.get("name") or "Tanzen")
        if self.uhr() < self.tanz_ruhe_bis: return False, "Ich soll gerade nicht tanzen"   # aufheben nur tanz_wieder() („tanz mal“)
        if quelle == "gehirn" and self.laeuft() is not None: return False, "Beim Gehen schaue ich, wohin ich laufe"
        g = dict(g, tanz=True)
        ok, grund = self.pruefen(name, quelle, g)
        if ok and grund == "anhalten": ok, grund = False, "Beim Gehen tanze ich nur mit dem Kopf"
        if not ok: return False, grund
        with self.l:
            if self.beschaeftigt() and not self.tanzt(): return False, "beschäftigt"
            if not g.get("arme") and self.arme is not None and getattr(self.arme, "ablauf_laeuft", lambda: False)():
                self.arme.ablauf_stoppen()             # vom Arm- zum Kopf-Abschnitt (er geht los): Arme mit Rampe in die Grundstellung
            if not self._starten(name, g, gesicht=False): return False, "Kopf, Arme und Antennen laufen gerade nicht"
            neu = not self.tanzt()
            self.aktuell, self.aktuell_g = (name, quelle, self.uhr() + g["dauer"]), g
        self.letzte = (name, quelle, True, name, time.time())
        if neu: self.melden(f"  Tanzen: {name} ({quelle})")
        return True, name

    def bewegung(self, g, quelle="gehirn"):
        """Einzelne Gelenke: dieselben Prüfungen wie befehl mit der Geste g selbst.
        Beim Gehen: Arme nein (Menschen-Bitte hält vorher an wie bei Gesten), Kopf ja. → (ok, Grund)."""
        name = str(g.get("text") or "Gelenke bewegen")
        ok, grund = self.pruefen(name, quelle, g)
        if not ok: self.letzte = (name, quelle, False, grund, time.time()); return False, grund
        if grund == "anhalten":
            self.anhalten()
            ende = self.uhr() + ANHALTEN_WARTEN_S
            while self.laeuft() is not None and self.uhr() < ende: self.warten(0.05)
            if self.laeuft() is not None: return False, "Ich bin nicht stehen geblieben"
            ok, grund = self.pruefen(name, quelle, g)
            if not ok: return False, grund
        with self.l:
            if self.beschaeftigt():
                if quelle not in MENSCH and not self.tanzt(): return False, "Ich mache gerade schon eine Bewegung"
                self._stoppen()
            if not self._starten(name, g, gesicht=False): return False, "Kopf und Arme laufen gerade nicht"
            self.aktuell, self.aktuell_g = (name, quelle, self.uhr() + g["dauer"]), g
        self.letzte = (name, quelle, True, name, time.time())
        self.melden(f"  Gelenke: {', '.join(f'{n} {w:.0f}°' for n, w in (g.get('ziel') or {}).items())} ({quelle})")
        return True, name

    def tanzt(self):
        """Läuft gerade ein Tanz-Abschnitt (aus tanzen(), nicht eine Bibliotheksgeste „Tanzen …“ eines Menschen)?"""
        return self.beschaeftigt() and bool((self.aktuell_g or {}).get("tanz"))

    def _starten(self, name, g, gesicht=True):
        """→ True, wenn sich etwas bewegt (Kopf, Arme oder Antennen)."""
        lief = False
        if self.hals is not None and self._kopf_an(): lief = bool(self.hals.ablauf_starten(g)) or lief
        if g.get("arme") and self.arme_bereit(): lief = bool(self.arme.ablauf_starten(g)) or lief
        if self.ant is not None and getattr(self.ant, "da", True) and not (g.get("tanz") and not self._ant_bewegt(g)):   # Tanz: Antennen tanzen selbst
            threading.Thread(target=self.ant.ablauf, args=(g, True), daemon=True).start(); lief = lief or self._ant_bewegt(g)
        if lief and gesicht and self.gesicht is not None and g.get("display"):
            try: self.gesicht(g["display"])
            except Exception as e: self.melden(f"  Geste: Display {repr(e)[:60]}")
        return lief

    def _stoppen(self):
        if self.hals is not None: self.hals.ablauf_stoppen()
        if self.arme is not None: self.arme.ablauf_stoppen()
        if self.ant is not None and getattr(self.ant, "lauf", None) is not None and self.ant.lauf.locked():
            self.ant.abbruch.set()                     # laufende Antennen-Geste endet; danach wieder frei für die nächste
            def frei(a=self.ant):
                if a.lauf.acquire(timeout=1.0): a.abbruch.clear(); a.lauf.release()
            threading.Thread(target=frei, daemon=True).start()
        self.aktuell, self.aktuell_g = None, None

    def _ruhe(self, quelle):
        with self.l:
            if self.beschaeftigt() and quelle not in MENSCH: return False, "beschäftigt"
            if quelle in MENSCH: self.tanz_ruhe_bis = self.uhr() + TANZ_RUHE_S
            self._stoppen()
            if self.arme_bereit(): self.arme.ruhe()
            if self.ant is not None and getattr(self.ant, "da", None) and hasattr(self.ant, "haltung"):
                threading.Thread(target=self.ant.haltung, args=tuple(self.ant.ruhe), kwargs={"dauer": 0.8, "vorrang": True}, daemon=True).start()
        return True, "Ruhe"

    def stopp(self):
        """Alles abbrechen (Not-Aus, Einschlafen): Kopf und Arme fahren mit Rampe in die Grundstellung."""
        with self.l: self._stoppen()

    def lage(self):
        """Für das Dashboard: was geht gerade, was läuft, was war zuletzt."""
        a = self.aktuell if self.beschaeftigt() else None
        l_ = self.letzte
        wz = self.laeuft()
        return {"laeuft": a[0] if a else None, "quelle": a[1] if a else None,
                "rest_s": round(max(0.0, a[2] - self.uhr()), 1) if a else 0.0,
                "geht": wz is not None, "steht": bool(self.steht()), "notaus": bool(self.notaus()), "wach": bool(self.wach()),
                "kopf": self._kopf_an(), "antennen": bool(self.ant is not None and getattr(self.ant, "da", True)),
                "arme_da": self.arme is not None, "arme_bereit": self.arme_bereit(),
                "arme_eingerichtet": bool(self.arme is not None and getattr(self.arme, "eingerichtet", False)),
                "arme_in_ruhe": bool(not self.arme_bereit() or self.arme.in_ruhe(3.0)),     # Lauf-Policy erwartet die Grundstellung
                "winken_beim_gehen": WINKEN_BEIM_GEHEN, "im_staender": bool(IM_STAENDER[0]),
                "kopf_soll_ist": self.hals.soll_ist() if self.hals is not None and hasattr(self.hals, "soll_ist") else None,
                "letzte": None if l_ is None else {"name": l_[0], "quelle": l_[1], "ok": l_[2], "grund": l_[3],
                                                   "zeit": time.strftime("%H:%M:%S", time.localtime(l_[4]))}}
