"""Laufen mit dem Controller: macht aus den Knüppeln die Fahrbefehle ans Rückenmark.

Belegung 1:1 wie im Momo Studio: Menü-Taste schaltet scharf (Beine an, er
stellt sich hin), danach läuft er mit dem linken Knüppel und dreht mit dem rechten; Menü noch einmal ist Pause, noch einmal weiter.
Ansicht-Taste 1 s halten: Beine stromlos (das Studio hat dafür keine Taste). Von selbst geht nichts los: Scharf wird er erst, wenn
die Knüppel nach dem Druck einmal in der Mitte stehen, sonst liefe er mit einem Ruck los.
Nach jedem Neustart ist alles aus und das Tempo wieder klein. Nur „Alle Richtungen“ bleibt, wie es war (Schalter
überleben den Neustart); losgehen kann er damit nicht.

Scharf sein muss man merken: Jeder Wechsel legt eine Ansage ab
(ansage_holen), gespraech.py spricht sie, jede Seite des Dashboards zeigt „Scharf“. Wer den Knüppel bewegt, ohne dass Laufen an ist,
bekommt gesagt, welche Taste fehlt.

Anhalten (Menü, Controller weg) heißt AUSLAUF_S lang „walk“ mit Befehl 0 und erst dann Stehpose. Sofort in die starre

Schickt eine andere Seite torque_off (Gelenke, Lagesensor, Speichern), ist hier sofort aus. Ebenso nach Sturz, Neustart des Pi oder
allem, was die Servos stromlos macht: sonst schaltete der nächste „stand“-Befehl sie wieder ein, sobald ihn jemand aufrichtet.
"""
import queue
import threading
import time

import einstellungen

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
HINWEIS_AUSSCHLAG, HINWEIS_S, HINWEIS_PAUSE_S = 0.5, 0.4, 25.0      # Knüppel so weit, so lange bewegt ohne „scharf“: sagen, was fehlt
ANSAGE_FRISCH_S = 8.0                # ältere Ansagen verfallen: Der Zustand kann sich geändert haben
WIEDER_BODEN_S, WIEDER_S = 1.0, 30.0      # nach dem Hochheben: beide Füße so lange am Boden, dann weiter; nach 30 s in der Luft nicht mehr
WEITER_BALANCIEREN = False
ABLAUF_S = 5.0                       # je Abschnitt: null, hin, null, zurück, null. Feste Befehle für den Vergleich mit dem Zwilling
ABLAEUFE = {"A": (0.05, 0.0, 0.0), "B": (0.0, 0.04, 0.0), "C": (0.0, 0.0, 0.3)}
BUS_WEG_S = 2.0                      # so lange darf das Rückenmark die Servoleitung neu öffnen, bevor Momo es meldet
MESS_FW, MESS_STUMM_S = (1, 3, 24), 4.0      # Beinservos vermessen (servotest.py im Rückenmark); so lange darf es dazu schweigen
KOPF_REGISTER = ((16, 8), (41, 9), (62, 2), (80, 7))      # (Adresse, Bytes), nur lesen; gleich servotest.REGISTER
PAUSE_S = 1.0                        # scharf, Knüppel so lange in der Mitte: feste Stehpose statt Policy; None = nie


KLARTEXT = (("hochgehoben", "Meine Füße haben keinen Boden, darum halte ich an."),
            ("laufen_frei", "Laufen ist im Dashboard noch nicht erlaubt."), ("Hindernis", "Mein Sensor vorn meldet ein Hindernis, darum laufe ich nicht."),
            ("STOP", "Mein Sensor vorn meldet ein Hindernis, darum laufe ich nicht."), ("Akku", "Mein Akku ist zu leer zum Laufen."),
            ("Servo-Bus", "Ich erreiche meine Beinservos gerade nicht."), ("Lagesensor", "Mein Lagesensor liefert gerade nichts, darum laufe ich nicht."),
            ("Laufpolicy", "Mein Laufprogramm ist noch nicht geladen. Mach meine Beine einmal aus und wieder an."),
            ("fehlen", "Mein Laufprogramm ist noch nicht geladen. Mach meine Beine einmal aus und wieder an."))


def klartext(grund):
    """Sperrgrund des Rückenmarks als Satz, den Momo sagen kann."""
    return next((satz for wort, satz in KLARTEXT if wort in grund), "Mein Rückenmark hält mich gerade an. Der Grund steht im Dashboard.")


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
        self.stufe, self.alle_richtungen = STUFEN[0], einstellungen.wert("alle_richtungen") is True
        self.scharf = self.scharf_wunsch = self.gelaufen = self.danach_aus = False
        self.aus_seit = None
        self.seq, self.cmd = 0, (0.0, 0.0, 0.0)
        self.mitte_seit, self.pausiert = None, False
        self.ablauf, self.bus_seit, self.bus_gesagt = None, None, False      # ablauf: [Name, Beginn oder None]
        self.ansage = None                          # (Art, Satz, Zeit): nur die jüngste zählt
        self.alt = ("aus", False)                   # (art, scharf) beim letzten Takt
        self.knueppel_seit, self.hinweis_t, self.richtung = None, -1e9, None
        self.wieder, self.boden_seit = None, None   # nach dem Hochheben: ("laufen" | "balancieren", Zeit)
        self.mess, self.mess_t, self.mess_frage = None, 0.0, 0.0      # letzte Meldung der Servo-Vermessung, wann, wann zuletzt gefragt
        self.mess_j = None                          # servo_vermessung.JetsonVermessung: Kopf, Arme oder Antennen; None = Beine im Rückenmark
        leitung.vor_senden.append(self._mitgehoert)
        controller.LAUFEN = self.taste
        if faden: threading.Thread(target=self._lauf, daemon=True).start()

    # ------------------------------------------------------------------ Hilfen

    def _wechsel(self, art, meldung=None):
        self.art, self.seit = art, self.uhr()
        self.mitte_seit, self.pausiert, self.wieder, self.boden_seit = None, False, None, None
        if meldung is not None: self.meldung = meldung
        print(f"  Laufen: {art}" + (f" – {self.meldung}" if self.meldung else ""), flush=True)      # Diagnose aus dem Protokoll
        if art not in LAEUFT: self.gelaufen, self.cmd = False, (0.0, 0.0, 0.0)
        if art in ("aus", "aufstehen"): self.danach_aus = False
        if art == "aus": self.scharf_wunsch = False
        if art != "vorbereiten" and art not in LAEUFT: self.scharf = False
        if art not in ("vorbereiten", "laufen"): self.ablauf = None

    def _sagen(self, art, satz):
        self.ansage = (art, satz, self.uhr())

    def ansage_holen(self):
        """Für gespraech.py: die jüngste Ansage genau einmal → (Art, Satz) oder None, wenn nichts ansteht oder sie nicht mehr stimmt."""
        with self.l:
            a, self.ansage = self.ansage, None
            if a is None or self.uhr() - a[2] > ANSAGE_FRISCH_S or (a[0] == "scharf" and not self.scharf): return None
            return a[:2]

    def _wechsel_ansagen(self):
        """Vergleicht mit dem letzten Takt: scharf geworden, nicht mehr scharf, vom Rückenmark angehalten, Beine an."""
        (art, scharf), self.alt = self.alt, (self.art, self.scharf)
        if self.scharf and not scharf: self._sagen("scharf", "Achtung, ich bin scharf! Mit dem linken Knüppel laufe ich los.")
        elif art != self.art and self.art == "bereit" and art != "aufstehen" and self.grund:
            self._sagen("halt", klartext(self.grund)); self.hinweis_t = self.uhr()      # der Grund zählt, nicht gleich danach die Menü-Taste
        elif scharf and not self.scharf:
            self._sagen("aus", "Laufen ist aus, meine Beine haben keinen Strom mehr." if self.art == "aus" and self.Z.get("mode") == "torque_off" else "Laufen ist aus, ich bleibe stehen.")
        elif art == "aufstehen" and self.art == "bereit" and not self.scharf_wunsch: self._sagen("beine", "Achtung, meine Beine haben jetzt Strom. Ich stehe.")

    def _wieder_am_boden(self, mitte):
        """Hochheben soll bei Bodenkontakt von selbst wieder freigeben. Erst wenn beide Füße WIEDER_BODEN_S lang
        Boden haben. Laufen wird dabei nur wieder scharf, und das nur mit Knüppeln in der Mitte: Beim Absetzen läuft er nicht los."""
        was, seit = self.wieder
        jetzt, fuesse = self.uhr(), self.Z.get("feet")
        if jetzt - seit > WIEDER_S: self.wieder = None; self.meldung = "Steht. War lange hochgehoben, darum bitte neu einschalten"; return
        if not (fuesse and all(fuesse) and self._frisch()): self.boden_seit = None; return
        if self.boden_seit is None: self.boden_seit = jetzt
        if jetzt - self.boden_seit < WIEDER_BODEN_S: return
        if was == "balancieren":
            self.wieder = self.grund = None
            if WEITER_BALANCIEREN: self._wechsel("balancieren", "Steht wieder, balanciert weiter")
            else: self.meldung = "Steht wieder. Zum Weitermachen „Balancieren üben“ drücken"
        elif mitte: self.wieder, self.grund, self.scharf = None, None, True; self.meldung = "Steht wieder und ist scharf. Linker Knüppel: laufen, Menü: aus"

    def _knueppel_hinweis(self):
        """Knüppel bewegt, aber Laufen ist nicht an: Am suchte Tom die Taste, und nichts sagte ihm, welche es ist."""
        if self.scharf: return self._richtung_hinweis()
        if self.wieder or self.art not in ("aus", "bereit", "balancieren"): self.knueppel_seit = None; return
        if max(abs(v) if abs(v) <= 1 else 0.0 for v in self._eingabe()[1]) < HINWEIS_AUSSCHLAG: self.knueppel_seit = None; return
        jetzt = self.uhr()
        if self.knueppel_seit is None: self.knueppel_seit = jetzt
        if jetzt - self.knueppel_seit < HINWEIS_S or jetzt - self.hinweis_t < HINWEIS_PAUSE_S: return
        self.hinweis_t = jetzt
        satz = ("Lass die Knüppel kurz los, dann bin ich bereit zum Laufen." if self.scharf_wunsch
                else {"aus": "Meine Beine sind noch aus. Drück am Controller die Menü-Taste, die mit den drei Strichen.",
                      "bereit": "Zum Laufen erst die Menü-Taste drücken, die mit den drei Strichen.",
                      "balancieren": "Ich balanciere gerade nur. Zum Laufen drück die Menü-Taste, die mit den drei Strichen."}[self.art])
        print(f"  Laufen: Knüppel bewegt, aber nicht scharf ({self.art})", flush=True)
        self._sagen("hinweis", satz)

    def _richtung_hinweis(self):
        """Scharf, aber der Knüppel zeigt nur in eine gesperrte Richtung: Am hielt Tom das für einen Fehler."""
        lx, ly, rx = self._eingabe()[1]
        gesperrt = not self.alle_richtungen and not any(fahrbefehl(lx, ly, rx, self.stufe, False))
        if not gesperrt or max(abs(v) if abs(v) <= 1 else 0.0 for v in (lx, ly, rx)) < HINWEIS_AUSSCHLAG: self.knueppel_seit = None; return
        jetzt = self.uhr()
        if self.knueppel_seit is None: self.knueppel_seit = jetzt
        if jetzt - self.knueppel_seit < HINWEIS_S or jetzt - self.hinweis_t < HINWEIS_PAUSE_S: return
        self.hinweis_t = jetzt
        print("  Laufen: Knüppel in gesperrte Richtung (Alle Richtungen ist aus)", flush=True)
        self._sagen("hinweis", "Ich gehe gerade nur vorwärts. Rückwärts, seitwärts und drehen schaltest du im Dashboard unter Bewegung ein, bei Alle Richtungen.")

    def _senden(self, mode, v=(0.0, 0.0, 0.0)):
        self.seq += 1; self.cmd = v
        richtung = tuple((x > 0) - (x < 0) for x in v) if mode == "walk" else None
        if richtung != self.richtung:
            self.richtung = richtung
            if richtung and any(richtung): print(f"  Laufen: Befehl vor {v[0]:+.2f} m/s, links {v[1]:+.2f} m/s, drehen {v[2]:+.2f} rad/s", flush=True)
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
            if self.art == "vermessen": self._messung_ab("Taste am Controller"); return True
            if teil == AUS_TASTE: return True                  # gehalten auswerten (schritt), kurz gedrückt: nichts
            if self.ablauf: self._pause(); return True
            if teil != SCHARF:
                if self.art == "balancieren": self.meldung = "Balanciert. Gesten gehen danach wieder, Menü: zum Laufen"
                return self.art == "vorbereiten" or self.art in LAEUFT
            print(f"  Laufen: Menü gedrückt ({self.art}{', scharf' if self.scharf else ''})", flush=True)
            if self.art == "aus":
                f = self.einschalten()
                if f: self.meldung = f; print(f"  Laufen: Menü abgelehnt – {f}", flush=True); self._sagen("hinweis", f + ".")
            elif self.art == "aufstehen": self.scharf_wunsch = True
            elif self.scharf or self.scharf_wunsch: self._pause()
            elif self.art == "balancieren": self._wechsel("auslaufen", "Hält an, danach laufbereit"); self.scharf_wunsch = True
            else: self.wieder, self.scharf_wunsch = None, True; self.meldung = "Weiter: Knüppel kurz loslassen, dann laufen"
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
            self._wechsel_ansagen(); self._knueppel_hinweis()
            for m in self._ereignisse():
                if m.get("t") == "event" and m.get("name") in ("walk_unavailable", "not_upright", "not_calibrated", "fall", "stop_reflex", "picked_up", "walk_abgebrochen"):
                    if m["name"] != "walk_unavailable" or not self.grund:      # folgt auf die Ursache und nennt nur die Sperre
                        self.grund = m.get("grund") or {"fall": "gestürzt", "stop_reflex": "Hindernis vorn", "picked_up": "hochgehoben"}.get(m["name"])
                    if m["name"] == "fall" and self.art != "aus": self._stromlos("Gestürzt, Servos stromlos. Aufrichten und neu einschalten")
                elif m.get("t") == "werkstatt" and m.get("op") == "gesundheit":
                    try: self.fw = tuple(int(x) for x in m["fw"].split("."))
                    except (KeyError, ValueError, AttributeError): pass
                elif m.get("t") == "werkstatt" and m.get("op") == "vermessen" and not (self.art == "vermessen" and self.mess_j): self._messung_meldet(m)
                elif m.get("t") == "ready" and self.art != "aus": self._stromlos("Rückenmark hat neu gestartet, Laufen ist aus")
            if self.mess_j and self.art != "vermessen" and (self.mess or {}).get("laeuft"): self._messung_meldet(self.mess_j.stand())      # Beine aus, Leitung weg: Der Faden hört gerade auf
            if self.art == "aus": return
            teile, (lx, ly, rx) = self._eingabe()
            mitte = all(knueppel(v) == 0 for v in (lx, ly, rx))
            if AUS_TASTE in teile:
                if self.aus_seit is None: self.aus_seit = self.uhr()
                elif self.uhr() - self.aus_seit >= AUS_HALTEN_S: self.aus_seit = None; return self._stromlos("Ansicht-Taste gehalten: Beine stromlos")
            else: self.aus_seit = None
            if self.art == "vermessen" and not mitte: self._messung_ab("Knüppel bewegt")
            if self.scharf_wunsch and mitte and self.art == "bereit": self.scharf, self.scharf_wunsch = True, False; self.meldung = "Scharf. Linker Knüppel: laufen, Menü: Pause"
            if not self.c.stand().get("verbunden"):
                self.scharf = self.scharf_wunsch = False
                if self.wieder and self.wieder[0] == "laufen": self.wieder = None
            if self.wieder and self.art == "bereit": self._wieder_am_boden(mitte)
            dauer, frisch = self.uhr() - self.seit, self._frisch()
            modus = self.Z.get("mode") if frisch else None

            if not frisch and self.art not in LAEUFT:
                # Beim Aufstehen kann „stand“ noch angekommen sein: ohne torque_off hätten die Beine Strom, während hier „aus“ steht
                return (self._stromlos if self.art == "aufstehen" else lambda t: self._wechsel("aus", t))("Rückenmark antwortet nicht, Laufen ist aus")
            self._bus_pruefen(frisch)
            if modus == "torque_off" and self.art != "aufstehen":
                return self._stromlos("Servos sind stromlos geworden, Laufen ist aus" + (f" ({self.grund})" if self.grund else ""))

            if self.art == "vermessen":
                jetzt = self.uhr()
                if self.mess_j: self._messung_meldet(self.mess_j.stand())
                elif jetzt - self.mess_t > MESS_STUMM_S: self._messung_ab("Das Rückenmark meldet sich nicht")
                elif jetzt - self.mess_frage >= 1.0: self.mess_frage = jetzt; self.leitung.senden({"t": "werkstatt", "op": "vermessen", "tun": "stand"})
            if self.art == "aufstehen":
                if self.fw is None or self.fw < FW_MIN:
                    if self.fw is None and dauer <= FW_S: return
                    return self._wechsel("aus", "Rückenmark ist zu alt zum Laufen, erst aktualisieren")
                if modus == "stand" and self.Z.get("bus") is not False: self._wechsel("bereit", "Steht. Zum Laufen: Menü-Taste (drei Striche), dann linker Knüppel")
                elif dauer > AUFSTEHEN_S: return self._stromlos("Beinservos nicht erreichbar, Rückenmark neu starten" if self.Z.get("bus") is False else "Kommt nicht in die Stehpose" + (f": {self.grund}" if self.grund else ""))
            if self.art == "bereit" and modus == "stand" and self.scharf and any(fahrbefehl(lx, ly, rx, self.stufe, self.alle_richtungen)):
                self._wechsel("vorbereiten", "Stellt den Hals gerade")
            fahrt = fahrbefehl(lx, ly, rx, self.stufe, self.alle_richtungen)
            if self.ablauf and not mitte: self._pause()
            if self.ablauf and self.art == "laufen": fahrt = self._ablauf_befehl(modus)
            if self.pausiert:
                if not frisch: return self._wechsel("aus", "Rückenmark antwortet nicht, Laufen ist aus")
                if self.grund: self.scharf = False; self._wechsel("bereit", f"Rückenmark lässt ihn stehen: {self.grund}")      # Reflex beim Übergang: weiter erst nach Menü
                elif not self.scharf: self._wechsel("bereit", "Steht")
                elif any(fahrt): self._wechsel("vorbereiten", "Stellt den Hals gerade")      # der Kopf durfte sich inzwischen bewegen
            elif self.art == "laufen":
                self.mitte_seit = None if any(fahrt) else self.uhr() if self.mitte_seit is None else self.mitte_seit
                if PAUSE_S is not None and not self.ablauf and self.mitte_seit is not None and modus == "walk" and self.uhr() - self.mitte_seit >= PAUSE_S: self.pausiert = True
            if self.art == "vorbereiten":
                if not self.scharf and not self.ablauf: self._wechsel("bereit", "Steht")
                elif self.hals is not None and not self.hals.an: self._wechsel("bereit", "Nicht losgelaufen: Hals ist stromlos")
                elif self.hals is None or self.hals.laufbereit(): self.grund = None; self._wechsel("laufen", "Läuft")
                elif self.uhr() - self.seit > HALS_S: self._wechsel("bereit", "Nicht losgelaufen: Hals steht nicht gerade")
            if self.art in LAEUFT and not self.pausiert:
                dauer = self.uhr() - self.seit
                if modus == "walk": self.gelaufen = True
                if modus == "stand" and (self.gelaufen or dauer > ANLAUF_S):      # Reflex oder Sperre: erst wieder nach Menü
                    aus, war = self.danach_aus, "balancieren" if self.art == "balancieren" else "laufen" if self.scharf else None
                    self._wechsel("aus" if aus else "bereit", self.meldung if aus else "Rückenmark lässt ihn stehen" + (f": {self.grund}" if self.grund else ""))
                    if war and not aus and "hochgehoben" in (self.grund or ""):
                        self.wieder = (war, self.uhr()); self.meldung = "Hochgehoben, angehalten. Stell ihn mit beiden Füßen wieder auf den Boden"
                elif not frisch and self.art == "laufen": self._halt("Rückenmark antwortet nicht, Laufen ist aus")
                elif not self.scharf and not self.ablauf and self.art == "laufen": self._wechsel("auslaufen", "Hält an")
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
            elif self.art == "vermessen": self._messung_ab("Geste")
            self.wieder = None

    def einschalten(self, nur_stehen=False):
        """nur_stehen: aus dem Dashboard ohne Controller, Gelenke prüfen. Laufen braucht danach Menü am Controller."""
        with self.l:
            if self.art != "aus": return "Läuft schon"
            if not nur_stehen and not self.c.stand().get("verbunden"): return "Kein Controller verbunden"
            if not self._frisch(): return "Rückenmark antwortet nicht"
            if self.Z.get("bus") is False: return "Das Rückenmark erreicht die Beinservos nicht. Rückenmark neu starten"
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

    def pruefablauf(self, name):
        """Feste Fahrbefehle statt Knüppel, für den Vergleich mit dem Zwilling: fünfmal ABLAUF_S, danach „stand“, damit das Rückenmark
        die Mitschrift schreibt. Nur aus „Steht“. Knüppel, jede Taste, Anhalten und die Reflexe des Rückenmarks beenden ihn."""
        with self.l:
            if name not in ABLAEUFE: return "Ungültiger Prüfablauf"
            if self.art != "bereit" or self.scharf or self.scharf_wunsch: return "Erst „Hinstellen“, Laufen am Controller aus"
            if not self._frisch() or self.Z.get("mode") != "stand" or self.Z.get("bus") is False: return "Steht noch nicht in der Stehpose"
            if any(knueppel(v) for v in self._eingabe()[1]): return "Erst die Knüppel loslassen"
            self.grund = None
            self._wechsel("vorbereiten", f"Prüfablauf {name}: stellt den Hals gerade"); self.ablauf = [name, None]; return None

    def vermessen(self, teil="beine"):
        """Beinservos einzeln vermessen (servotest.py im Rückenmark), etwa drei Minuten, Momo hängt im Ständer. Nur aus „Steht“.
        Knüppel, jede Taste, „Anhalten“ und ein zweiter Druck brechen ab; geprüft und angehalten wird im Rückenmark.
        teil "kopf", "arme", "antennen": dasselbe am Jetson (servo_vermessung.py), die Beine halten dabei die Stehpose."""
        import servo_vermessung as SV
        with self.l:
            if self.art == "vermessen": self._messung_ab("abgebrochen"); return None
            if teil != "beine" and self.art != "bereit": return "Erst „Hinstellen“"
        if teil != "beine":
            if einstellungen.wert("im_staender", False) is not True: return "Erst Momo in den Ständer hängen und „Im Ständer“ wählen"
            f = SV.vorbereiten(teil)                       # außerhalb der Sperre: Die Arme fahren erst in die Grundstellung
            if f: return f
        kopf = self._kopf_register() if teil == "beine" else None      # außerhalb der Sperre: Ein stummer Servo kostet Zeit, „stand“ muss weiterlaufen
        with self.l:
            if self.art != "bereit" or self.scharf or self.scharf_wunsch: return "Erst „Hinstellen“, Laufen am Controller aus"
            if teil == "beine" and (self.fw is None or self.fw < MESS_FW): return "Das Rückenmark ist zu alt dafür, nötig ist " + ".".join(map(str, MESS_FW))
            if not self._frisch() or self.Z.get("mode") != "stand" or self.Z.get("bus") is False: return "Steht noch nicht in der Stehpose"
            if any(knueppel(v) for v in self._eingabe()[1]): return "Erst die Knüppel loslassen"
            self.grund, self.mess, self.mess_t, self.mess_j = None, None, self.uhr(), None
            if teil != "beine":
                bat = lambda: (self.Z.get("bat") or {}) if self._frisch() else {}
                m = self.mess_j = SV.JetsonVermessung(teil, darf=lambda: self.art == "vermessen" and self.mess_j is m,
                                                      akku=lambda: (bat()["v"], bat()["a"]) if bat() else None, notfall=lambda: bool(self.Z.get("fall")))
                self._wechsel("vermessen", f"Vermisst {SV.TEILE[teil][0]}"); m.start(); return None
            self._wechsel("vermessen", "Vermisst die Beinservos")
            self.leitung.senden({"t": "werkstatt", "op": "vermessen", "tun": "start", "kopf": kopf}); return None

    def _kopf_register(self):
        """Register der Kopfservos am Jetson, nur gelesen: {ID: {Adresse: [Bytes]}}. Fehlt der Kopf, bleibt es leer."""
        try:
            import hals as H
            h, aus = H.AKTIV, {}
            if h is None: return aus
            for n in h.da:
                with h.bl: w = {str(a): h.bus.lesen(H.IDS[n], a, z) for a, z in KOPF_REGISTER}
                if all(x is not None for x in w.values()): aus[str(H.IDS[n])] = {a: list(x) for a, x in w.items()}
            return aus
        except Exception as e:
            print(f"  Register der Kopfservos: {type(e).__name__}: {str(e)[:80]}", flush=True); return {}

    def _messung_ab(self, grund):
        if self.mess_j:
            self.mess_j.abbrechen(grund); self.mess = dict(self.mess_j.stand(), laeuft=False, grund=grund, teil=self.mess_j.teil)
        else: self.leitung.senden({"t": "werkstatt", "op": "vermessen", "tun": "abbruch"})
        self._wechsel("bereit", f"Vermessung beendet: {grund}")

    def _messung_meldet(self, m):
        self.mess, self.mess_t = {x: m.get(x) for x in ("laeuft", "gelenk", "nr", "von", "ergebnis", "grund")}, self.uhr()
        self.mess["teil"] = self.mess_j.teil if self.mess_j else "beine"
        if self.art != "vermessen": return
        if m.get("abgelehnt"): self._wechsel("bereit", f"Nicht vermessen: {m['abgelehnt']}")
        elif m.get("laeuft"): self.meldung = f"{self.meldung.split(',')[0]}, Gelenk {m.get('nr')} von {m.get('von')}"
        elif m.get("grund"): self.grund = m["grund"]; self._wechsel("bereit", f"Vermessung beendet: {m['grund']}")
        else: self._wechsel("bereit", "Vermessung fertig")

    def _ablauf_befehl(self, modus):
        """Die Zeit zählt ab dem ersten gemeldeten „walk“, sonst fehlte dem ersten Abschnitt der Anlauf."""
        name, seit = self.ablauf
        if seit is None:
            if modus != "walk": return (0.0, 0.0, 0.0)
            seit = self.ablauf[1] = self.uhr(); self.meldung = f"Prüfablauf {name} läuft"
        n = int((self.uhr() - seit) / ABLAUF_S)
        if n >= 5: self._wechsel("bereit", f"Prüfablauf {name} fertig"); return (0.0, 0.0, 0.0)      # die letzten 5 s waren schon null, kein Auslauf nötig
        v = {1: 1, 3: -1}.get(n, 0)
        return tuple(v * x + 0.0 for x in ABLAEUFE[name])

    def _bus_pruefen(self, frisch):
        """Ohne Servoleitung meldet das Rückenmark weiter „stand“, die Beine folgen aber nicht. Nicht stromlos schicken: Nach einem
        kurzen Abriss öffnet es die Leitung selbst neu, bis dahin halten die Servos."""
        if not frisch or self.Z.get("bus") is not False: self.bus_seit, self.bus_gesagt = None, False; return
        if self.bus_seit is None: self.bus_seit = self.uhr()
        if not self.bus_gesagt and self.uhr() - self.bus_seit >= BUS_WEG_S:
            self.bus_gesagt = True; self._sagen("halt", klartext("Servo-Bus"))
            print("  Laufen: Beinservos nicht erreichbar", flush=True)

    def scharf_schalten(self):
        """Knopf im Dashboard, dasselbe wie Menü am Controller: Laufen an, noch einmal Pause. Losgehen kann er nur mit dem Knüppel."""
        with self.l:
            if not self.c.stand().get("verbunden"): return "Kein Controller verbunden"
            if self.art == "aus": return self.einschalten()
            self.taste(SCHARF); return None

    def pause(self):
        """Knopf „Anhalten“ im Dashboard: läuft aus und bleibt stehen, die Beine behalten Strom."""
        with self.l:
            self.wieder = None
            if self.art == "vermessen": self._messung_ab("abgebrochen")
            elif self.art == "vorbereiten" or self.art in LAEUFT or self.scharf or self.scharf_wunsch: self._pause()
            return None

    def ausschalten(self):
        with self.l: self._halt("Ausgeschaltet, er bleibt stehen")

    def stromlos(self):
        with self.l: self._stromlos("Servos stromlos")

    def einstellen(self, stufe, alle_richtungen):
        if stufe not in STUFEN or not isinstance(alle_richtungen, bool): return "Ungültiger Wert"
        with self.l:
            if self.art in ("vorbereiten", "vermessen") or self.art in LAEUFT: return "Erst anhalten"
            neu = alle_richtungen != self.alle_richtungen
            self.stufe, self.alle_richtungen = stufe, alle_richtungen
        return einstellungen.setzen({"alle_richtungen": alle_richtungen}) if neu else None

    def zustand(self):
        with self.l:
            frisch = self._frisch()
            if frisch and self.art == "aus" and self.meldung.startswith("Rückenmark antwortet nicht"): self.meldung = ""
            return {"bus": self.Z.get("bus") if frisch else None, "ablauf": self.ablauf and self.ablauf[0], "art": self.art, "scharf": self.scharf, "wartet_mitte": self.scharf_wunsch, "wieder": bool(self.wieder), "meldung": self.meldung, "messung": self.mess, "stufe": self.stufe, "stufen": STUFEN, "alle_richtungen": self.alle_richtungen,
                    "cmd": self.cmd, "controller": self.c.stand().get("verbunden"), "modus": self.Z.get("mode") if self._frisch() else None,
                    "fuesse": self.Z.get("feet") if frisch else None}
