"""Laufen mit dem Controller: macht aus den Knüppeln die Fahrbefehle ans Rückenmark.

Belegung 1:1 wie im Momo Studio: Menü-Taste schaltet scharf (Beine an, er
stellt sich hin), danach läuft er mit dem linken Knüppel und dreht mit dem rechten; Menü noch einmal ist Pause, noch einmal weiter.
Ansicht-Taste 1 s halten: Beine stromlos (das Studio hat dafür keine Taste). Von selbst geht nichts los: Scharf wird er erst, wenn
die Knüppel nach dem Druck einmal in der Mitte stehen, sonst liefe er mit einem Ruck los.
Nach jedem Neustart ist alles aus und das Tempo wieder klein: gespeichert wird bewusst nichts.

Anhalten (Menü, Controller weg) heißt AUSLAUF_S lang „walk“ mit Befehl 0 und erst dann Stehpose. Sofort in die starre

Schickt eine andere Seite torque_off (Gelenke, Lagesensor, Speichern), ist hier sofort aus. Ebenso nach Sturz, Neustart des Pi oder
allem, was die Servos stromlos macht: sonst schaltete der nächste „stand“-Befehl sie wieder ein, sobald ihn jemand aufrichtet.
"""
import queue
import threading
import time

TAKT_S = 0.05                        # 20 Befehle je Sekunde; das Rückenmark hält nach herzschlag_s (0,5 s) ohne Befehl an
SCHARF, AUS_TASTE, AUS_HALTEN_S = "MN", "VW", 1.0
TOTZONE = 0.15
STUFEN = (0.05, 0.10, 0.15)          # m/s; mehr als 0,15 ist nicht trainiert
VOLL_VY, VOLL_WZ = 0.11, 1.0         # bei Stufe 0,15; kleinere Stufen im selben Verhältnis
ACHSEN_SUMME = 1.0                   # |vx|/0,15 + |vy|/0,11 + |wz|/1,0 höchstens; mehr fiel im Zwilling bei 2 Takten IMU-Alter in bis zu 23 von 80 Läufen
AUSLAUF_S = 2.0                      # nie unter 1,0: darunter kippt er im Zwilling nach dem Loslassen
FW_MIN = (1, 3, 3)                   # ältere Rückenmarke laufen nach einem Funkabriss von selbst wieder los
AUFSTEHEN_S, HALS_S, ANLAUF_S = 5.0, 4.0, 1.0      # so lange darf es dauern: Stehpose, Hals auf 0°, Rückenmark meldet walk
FW_S = 2.0                           # so lange wartet das Einschalten auf die Version des Rückenmarks
FRISCH_S = 1.0                       # älterer Zustand: Leitung oder Pi weg
LAEUFT = ("laufen", "auslaufen", "balancieren")      # balancieren: Policy mit Befehl 0 aus dem Dashboard, ohne Controller
PAUSE_S = 1.0                        # scharf, Knüppel so lange in der Mitte: feste Stehpose statt Policy; None = nie


def knueppel(v):
    """Ausschlag ohne Totzone, wieder stufenlos von 0 bis 1."""
    if not abs(v) > TOTZONE: return 0.0             # auch NaN
    return (1 if v > 0 else -1) * (min(1.0, abs(v)) - TOTZONE) / (1 - TOTZONE)


def drehgrenze(vx):
    """Höchstes |wz| beim Rückwärtsgehen. Mit voller Drehung bei −0,15 m/s fiel er im Zwilling nach dem Loslassen in 11 von 160 Läufen,
    mit 0,5 nach einem Funkabriss noch einmal in 128 (ohne anfahr_rampe), deshalb dort 0,4."""
    if vx >= 0: return VOLL_WZ
    return 0.67 - 0.27 * max(0.0, min(1.0, (-vx - 0.10) / 0.05))


def fahrbefehl(lx, ly, rx, stufe, alle_richtungen):
    """Knüppel (rechts und unten = +) → (vx, vy, wz) mit vorn und links = +."""
    f = stufe / STUFEN[-1]
    vx, vy, wz = -knueppel(ly) * stufe, -knueppel(lx) * VOLL_VY * f, -knueppel(rx) * VOLL_WZ * f
    if not alle_richtungen: vx, vy, wz = max(0.0, vx), 0.0, 0.0
    g = drehgrenze(vx)
    wz = max(-g, min(g, wz))
    k = min(1.0, ACHSEN_SUMME / max(1e-9, abs(vx) / STUFEN[-1] + abs(vy) / VOLL_VY + abs(wz) / VOLL_WZ)) if ACHSEN_SUMME else 1.0
    return tuple(round(v * k, 4) + 0.0 for v in (vx, vy, wz))


class Laufsteuerung:
    def __init__(self, leitung, zustand_rm, controller, uhr=time.monotonic, faden=True):
        """leitung: rueckenmark_leitung.Leitung. controller: Modul controller (stand(), ACHSEN_NR)."""
        self.leitung, self.abo, self.Z, self.c, self.uhr = leitung, leitung.abo(), zustand_rm, controller, uhr
        self.l = threading.RLock()
        self.kopf_fehler = None
        self.fw = None                              # (1, 3, 4), beim Einschalten abgefragt
        self.hals, self.geht = None, None           # gestik_anschluss: Kopf und Laufzustand.befehl_gesendet
        self.art, self.seit, self.meldung, self.grund = "aus", 0.0, "", None
        self.stufe, self.alle_richtungen = STUFEN[0], False
        self.scharf = self.scharf_wunsch = self.gelaufen = self.danach_aus = False
        self.aus_seit = None
        self.seq, self.cmd = 0, (0.0, 0.0, 0.0)
        self.mitte_seit, self.pausiert = None, False
        leitung.vor_senden.append(self._mitgehoert)
        controller.LAUFEN = self.taste
        if faden: threading.Thread(target=self._lauf, daemon=True).start()

    # ------------------------------------------------------------------ Hilfen

    def _wechsel(self, art, meldung=None):
        self.art, self.seit = art, self.uhr()
        self.mitte_seit, self.pausiert = None, False
        if meldung is not None: self.meldung = meldung
        print(f"  Laufen: {art}" + (f" – {self.meldung}" if self.meldung else ""), flush=True)      # Diagnose aus dem Protokoll
        if art not in LAEUFT: self.gelaufen, self.cmd = False, (0.0, 0.0, 0.0)
        if art in ("aus", "aufstehen"): self.danach_aus = False
        if art == "aus": self.scharf_wunsch = False
        if art != "vorbereiten" and art not in LAEUFT: self.scharf = False

    def _senden(self, mode, v=(0.0, 0.0, 0.0)):
        self.seq += 1; self.cmd = v
        self.leitung.senden({"t": "cmd", "seq": self.seq, "mode": mode, "vx": v[0], "vy": v[1], "wz": v[2]})

    def _stromlos(self, meldung):
        self._wechsel("aus", meldung)
        for _ in range(3): self._senden("torque_off")

    def _mitgehoert(self, m):
        """Vor jeder Nachricht auf der Leitung, auch fremden."""
        if m.get("t") != "cmd": return
        if m.get("mode") == "torque_off":
            with self.l:
                if self.art != "aus": self._wechsel("aus", "Servos wurden stromlos gemacht, Laufen ist aus")
        if self.geht and not (self.art == "vorbereiten" and m.get("mode") == "stand"): self.geht(m)

    def _frisch(self):
        return bool(self.Z) and self.uhr() - self.Z.get("_t", -1e9) <= FRISCH_S

    def _eingabe(self):
        """→ (gehaltene Teile, (lx, ly, rx)). Ohne Controller: nichts gehalten, Mitte."""
        s = self.c.stand(); a, nr = s.get("achsen") or [], self.c.ACHSEN_NR
        if not s.get("verbunden"): return (), (0.0, 0.0, 0.0)
        return tuple(s.get("teile") or ()), tuple(a[nr[n]] if nr[n] < len(a) else 0.0 for n in ("LX", "LY", "RX"))

    def taste(self, teil):
        """Von controller.ausloesen bei jedem Druck. → True: Taste gehört gerade dem Laufen, ihre Belegung ruht."""
        with self.l:
            if teil == AUS_TASTE: return True                  # gehalten auswerten (schritt), kurz gedrückt: nichts
            if teil != SCHARF: return self.art == "vorbereiten" or self.art in ("laufen", "auslaufen")
            if self.art == "aus":
                f = self.einschalten()
                if f: self.meldung = f; print(f"  Laufen: Menü abgelehnt – {f}", flush=True)
            elif self.art == "aufstehen": self.scharf_wunsch = True
            elif self.scharf or self.scharf_wunsch: self._pause()
            elif self.art == "balancieren": self._wechsel("auslaufen", "Hält an")
            else: self.scharf_wunsch = True; self.meldung = "Weiter: Knüppel kurz loslassen, dann laufen"
            return True

    def _pause(self):
        """Menü wie im Studio: Pause. Läuft er, läuft er aus und steht; weiter mit Menü."""
        self.scharf = self.scharf_wunsch = False
        if self.art in ("laufen", "balancieren"): self._wechsel("auslaufen", "Pause. Menü: weiter")
        elif self.art == "vorbereiten" or self.pausiert: self._wechsel("bereit", "Pause. Menü: weiter")
        else: self.meldung = "Pause. Menü: weiter"

    def _halt(self, meldung):
        """Anhalten und ausschalten. Er bleibt stehen, die Servos behalten Strom."""
        if self.pausiert: self._wechsel("aus", meldung); self._senden("stand")      # steht schon, kein Auslauf nötig
        elif self.art in LAEUFT:
            if self.art in ("laufen", "balancieren"): self._wechsel("auslaufen")
            self.danach_aus, self.meldung = True, meldung
        elif self.art == "aufstehen": self._stromlos(meldung)
        elif self.art != "aus": self._wechsel("aus", meldung)

    # ------------------------------------------------------------------ Takt

    def schritt(self):
        with self.l:
            for m in self._ereignisse():
                if m.get("t") == "event" and m.get("name") in ("walk_unavailable", "not_upright", "not_calibrated", "fall", "stop_reflex", "picked_up", "walk_abgebrochen"):
                    if m["name"] != "walk_unavailable" or not self.grund:      # folgt auf die Ursache und nennt nur die Sperre
                        self.grund = m.get("grund") or {"fall": "gestürzt", "stop_reflex": "Hindernis vorn", "picked_up": "hochgehoben"}.get(m["name"])
                    if m["name"] == "fall" and self.art != "aus": self._stromlos("Gestürzt, Servos stromlos. Aufrichten und neu einschalten")
                elif m.get("t") == "werkstatt" and m.get("op") == "gesundheit":
                    try: self.fw = tuple(int(x) for x in m["fw"].split("."))
                    except (KeyError, ValueError, AttributeError): pass
                elif m.get("t") == "ready" and self.art != "aus": self._stromlos("Rückenmark hat neu gestartet, Laufen ist aus")
            if self.art == "aus": return
            teile, (lx, ly, rx) = self._eingabe()
            mitte = all(knueppel(v) == 0 for v in (lx, ly, rx))
            if AUS_TASTE in teile:
                if self.aus_seit is None: self.aus_seit = self.uhr()
                elif self.uhr() - self.aus_seit >= AUS_HALTEN_S: self.aus_seit = None; return self._stromlos("Ansicht-Taste gehalten: Beine stromlos")
            else: self.aus_seit = None
            if self.scharf_wunsch and mitte and self.art == "bereit": self.scharf, self.scharf_wunsch = True, False; self.meldung = "Scharf. Linker Knüppel: laufen, Menü: Pause"
            if not self.c.stand().get("verbunden"): self.scharf = self.scharf_wunsch = False
            dauer, frisch = self.uhr() - self.seit, self._frisch()
            modus = self.Z.get("mode") if frisch else None

            if not frisch and self.art not in LAEUFT:
                return self._wechsel("aus", "Rückenmark antwortet nicht, Laufen ist aus")
            if modus == "torque_off" and self.art != "aufstehen":
                return self._stromlos("Servos sind stromlos geworden, Laufen ist aus" + (f" ({self.grund})" if self.grund else ""))

            if self.art == "aufstehen":
                if self.fw is None or self.fw < FW_MIN:
                    if self.fw is None and dauer <= FW_S: return
                    return self._wechsel("aus", "Rückenmark ist zu alt zum Laufen, erst aktualisieren")
                if modus == "stand": self._wechsel("bereit", "Steht. Menü: scharf schalten, dann linker Knüppel")
                elif dauer > AUFSTEHEN_S: return self._stromlos("Kommt nicht in die Stehpose" + (f": {self.grund}" if self.grund else ""))
            if self.art == "bereit" and modus == "stand" and self.scharf and any(fahrbefehl(lx, ly, rx, self.stufe, self.alle_richtungen)):
                self._wechsel("vorbereiten", "Stellt den Hals gerade")
            fahrt = fahrbefehl(lx, ly, rx, self.stufe, self.alle_richtungen)
            if self.pausiert:
                if not frisch: return self._wechsel("aus", "Rückenmark antwortet nicht, Laufen ist aus")
                if self.grund: self.scharf = False; self._wechsel("bereit", f"Rückenmark lässt ihn stehen: {self.grund}")      # Reflex beim Übergang: weiter erst nach Menü
                elif not self.scharf: self._wechsel("bereit", "Steht")
                elif any(fahrt): self._wechsel("vorbereiten", "Stellt den Hals gerade")      # der Kopf durfte sich inzwischen bewegen
            elif self.art == "laufen":
                self.mitte_seit = None if any(fahrt) else self.uhr() if self.mitte_seit is None else self.mitte_seit
                if PAUSE_S is not None and self.mitte_seit is not None and modus == "walk" and self.uhr() - self.mitte_seit >= PAUSE_S: self.pausiert = True
            if self.art == "vorbereiten":
                if not self.scharf: self._wechsel("bereit", "Steht")
                elif self.hals is not None and not self.hals.an: self._wechsel("bereit", "Nicht losgelaufen: Hals ist stromlos")
                elif self.hals is None or self.hals.laufbereit(): self.grund = None; self._wechsel("laufen", "Läuft")
                elif self.uhr() - self.seit > HALS_S: self._wechsel("bereit", "Nicht losgelaufen: Hals steht nicht gerade")
            if self.art in LAEUFT and not self.pausiert:
                dauer = self.uhr() - self.seit
                if modus == "walk": self.gelaufen = True
                if modus == "stand" and (self.gelaufen or dauer > ANLAUF_S):      # Reflex oder Sperre: erst wieder nach Menü
                    aus = self.danach_aus
                    self._wechsel("aus" if aus else "bereit", self.meldung if aus else "Rückenmark lässt ihn stehen" + (f": {self.grund}" if self.grund else ""))
                elif not frisch and self.art == "laufen": self._halt("Rückenmark antwortet nicht, Laufen ist aus")
                elif not self.scharf and self.art == "laufen": self._wechsel("auslaufen", "Hält an")
                if self.art == "auslaufen" and self.uhr() - self.seit >= AUSLAUF_S:
                    if self.danach_aus: self._wechsel("aus"); self._senden("stand"); return
                    self._wechsel("bereit", "Steht")
            if self.art == "aus": return
            if self.art == "vorbereiten" and self.geht: self.geht({"t": "cmd", "mode": "walk", "wz": 0.0})     # fährt den Hals auf 0° und hält Gesten an
            if self.pausiert: self._senden("stand")
            elif self.art == "laufen": self._senden("walk", fahrt)
            elif self.art in ("auslaufen", "balancieren"): self._senden("walk")
            else: self._senden("stand")

    def _ereignisse(self):
        aus = []
        while True:
            try: aus.append(self.abo.q.get_nowait())
            except queue.Empty: return aus

    def _lauf(self):
        while True:
            t = time.monotonic()
            try: self.schritt()
            except Exception as e:
                print(f"  Laufen: {type(e).__name__}: {str(e)[:100]}", flush=True)
                with self.l: self._wechsel("aus", f"Fehler, Laufen ist aus ({type(e).__name__})")
            time.sleep(max(0.005, TAKT_S - (time.monotonic() - t)))

    # ------------------------------------------------------------------ Dashboard und Gesten

    def kopf_melden(self, stellung):
        """Kopfstellung (rad) ans Rückenmark: Die Policy rechnet damit, die Servos stellt der Jetson. Ein Fehler der Leitung hält den Kopf nicht an."""
        try: self.leitung.senden({"t": "kopf", "ist": {n: round(w, 4) for n, w in stellung.items()}})
        except Exception as e:
            if self.kopf_fehler is None: print(f"  Kopf-Meldung ans Rückenmark: {type(e).__name__}", flush=True)
            self.kopf_fehler = type(e).__name__
        else: self.kopf_fehler = None

    def anhalten(self):
        """Für Gesten auf Wunsch eines Menschen: auslaufen, eingeschaltet bleiben; weiter erst nach Menü."""
        with self.l:
            if self.art in ("laufen", "balancieren"): self._wechsel("auslaufen", "Hält für eine Geste an"); self.scharf = False
            elif self.art == "vorbereiten": self._wechsel("bereit", "Steht")

    def einschalten(self, nur_stehen=False):
        """nur_stehen: aus dem Dashboard ohne Controller, Gelenke prüfen. Laufen braucht danach Menü am Controller."""
        with self.l:
            if self.art != "aus": return "Läuft schon"
            if not nur_stehen and not self.c.stand().get("verbunden"): return "Kein Controller verbunden"
            if not self._frisch(): return "Rückenmark antwortet nicht"
            if self.Z.get("fall"): return "Geht nicht: Momo gilt als gestürzt. Aufrecht hinstellen und noch einmal"
            # STOP (Front-Sensor) sperrt im Rückenmark nur das Laufen; Hinstellen bleibt erlaubt
            if self.Z.get("stop") and not nur_stehen: return "Geht nicht: Hindernis vorn (STOP-Leitung vom Front-Sensor ist aktiv)"
            self.grund, self.scharf, self.scharf_wunsch = None, False, not nur_stehen      # scharf erst, wenn er steht und die Knüppel in der Mitte sind
            self.fw = None
            self._wechsel("aufstehen", "Stellt sich hin")
            self.leitung.senden({"t": "werkstatt", "op": "gesundheit"}); return None

    def balancieren(self):
        """im Stand mit der Policy ausgleichen üben, ohne Schritte und ohne Controller. Nur aus „Steht“;
        die Policy bekommt Befehl 0, Sperren und Reflexe des Rückenmarks gelten wie beim Laufen. Ende mit Aus (läuft 2 s aus)."""
        with self.l:
            if self.art != "bereit": return "Erst „Nur hinstellen“, dann balancieren"
            if self.Z.get("mode") != "stand": return "Steht noch nicht in der Stehpose"
            self.grund = None
            self._wechsel("balancieren", "Balanciert mit der Policy, ohne Schritte"); return None

    def ausschalten(self):
        with self.l: self._halt("Ausgeschaltet, er bleibt stehen")

    def stromlos(self):
        with self.l: self._stromlos("Servos stromlos")

    def einstellen(self, stufe, alle_richtungen):
        if stufe not in STUFEN or not isinstance(alle_richtungen, bool): return "Ungültiger Wert"
        with self.l:
            if self.art == "vorbereiten" or self.art in LAEUFT: return "Erst anhalten"
            self.stufe, self.alle_richtungen = stufe, alle_richtungen
        return None

    def zustand(self):
        with self.l:
            return {"art": self.art, "meldung": self.meldung, "stufe": self.stufe, "stufen": STUFEN, "alle_richtungen": self.alle_richtungen,
                    "cmd": self.cmd, "controller": self.c.stand().get("verbunden"), "modus": self.Z.get("mode") if self._frisch() else None}
