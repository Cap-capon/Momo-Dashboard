#!/usr/bin/env python3
"""antennen.py – Momos Antennen zeigen Gefühle: Gesten aus antennen_gesten.json (erzeugt aus gesten.py) abspielen.

Winkel wie in gesten.py: 0 = senkrecht, + = nach außen kippen (120 = hängt), − = nach innen; Grenzen −15 … 130.
Servo: STS3032, ID 40 links, 41 rechts, 2048 = senkrecht (Horn bei Mitte aufgesetzt, servo_konfig.py).
Richtung (welches Vorzeichen „nach außen“ am Servo hat) steht in servos_momo.json → „richtung“, solange null in
/opt/momo/antennen_richtung.json (mit --richtung ermitteln). Ohne bestätigte Richtung nur −15 … +30° (sicher).

Aufruf auf dem Jetson:
  python3 antennen.py --richtung          Richtung einmal ermitteln (Antenne kippt 20°, du sagst innen/außen)
  python3 antennen.py --geste Freuen      eine Geste abspielen      python3 antennen.py --alle   alle nacheinander
"""
import argparse, json, os, sys, threading, time

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
GESTEN = os.path.join(HIER, "antennen_gesten.json")
RICHTUNG_DATEI = "/opt/momo/antennen_richtung.json"
# Antennen „wie alle anderen Gelenke“ im Dashboard einrichten. Sind antenne_l/antenne_r in momo_gelenke.json
# vollständig eingerichtet (gelenke.pruefen: Richtung, Null, Grenzen), gelten deren Richtung, Versatz und Grenzen. Sonst wie bisher
# (antennen_richtung.json, ohne Richtung nur SICHER).
GELENKE_DATEI = os.environ.get("MOMO_GELENKE", "/opt/momo/momo_gelenke.json")
NAMEN = {"l": "antenne_l", "r": "antenne_r"}
IDS = {"l": 40, "r": 41}
# Linke Antenne zittert im Stand. Ab Werk/servo_konfig P 32;
# zu viel Kraft für die leichte Antenne lässt den STS3032 um die Sollstellung pendeln. Halb so viel P dämpft das. MESSEN: zittert sie
# mit 16 noch, 12 versuchen; hält sie die Stellung nicht mehr (sackt ab), wieder höher. 0 = Register nicht anfassen.
KP_HALTEN = 16
ANFAHR_GRAD_S = 360.0              # Tempo vom Ist zum ersten Bild, nur wenn sie weit weg stehen (aus 125°). Schnellste Geste „Freuen“ ~350 °/s;
AKTIV_PORT = None                  # Port, den die laufende Antennen-Steuerung benutzt (vital.py lässt ihn in Ruhe)
AKTIV = None                       # laufende Antennen-Steuerung (Seite Gelenke, gelenke_jetson.py), wie hals.AKTIV
WIPPEN_MAX_GRAD = 12.0             # höchstens so viel je Wipp-Schritt (~360 °/s bei 30 Hz; nur aus weit außen spürbar, normales Wippen ±12° bleibt gleich)
SICHER = (-15, 30)                 # solange die Richtung nicht bestätigt ist

# Gesichtsausdruck (gesicht.h / gen_faces.py) → Antennen-Geste (gesten.py)
ZU_AUSDRUCK = {
    "freude": "Freuen", "lachen": "Freuen", "begeistert": "Freuen", "kichern": "Freuen",
    "traurig": "Traurig", "weint": "Traurig", "schmollen": "Traurig", "mitfuehlend": "Traurig", "enttaeuscht": "Traurig",
    "ueberrascht": "Erschrecken", "staunend": "Erschrecken", "wachsam": "Erschrecken",
    "wuetend": "Wütend (gespielt)", "aengstlich": "Angst",
    "verlegen": "Verlegen", "schuechtern": "Verlegen", "verliebt": "Verliebt", "geruehrt": "Verliebt", "bittend": "Verlegen",
    "neugierig": "Fragen", "verwirrt": "Fragen", "skeptisch": "Fragen", "suchend": "Fragen", "besorgt": "Fragen", "genervt": "Fragen",
    "geblendet": "Erschrecken", "schwindelig": "Fragen", "geniesst": "Freuen",
    "vorsichtig": "Fragen", "aufgeregt": "Freuen", "veraergert": "Wütend (gespielt)", "erschrocken": "Erschrecken",
    "nachdenklich": "Nachdenken", "denkt": "Nachdenken", "lernt": "Nachdenken", "konzentriert": "Nachdenken",
    "stolz": "Stolz", "entschlossen": "Stolz",
    "zwinkern": "Zwinkern", "frech": "Zwinkern", "verschmitzt": "Zwinkern",
    "muede": "Gähnen", "gelangweilt": "Gähnen", "schwitzt": "Gähnen", "schlafend": "Einschlafen",
}


# Haltungen für Zustände ohne eigene Geste (eine Stellung, weich angefahren). Grenzen wie gesten.py.
HALTUNG = {"zuhoeren": (0, 12), "spricht": (5, 5), "neutral": (10, 10)}
# Tom am echten Teil: „er haut seine Antennen immer aneinander“. Beide nach innen (Zuhören −8/−8, Erschrecken
# −15/−15) geht nicht. Kleinste erlaubte Summe beider Winkel wie gesten.ANT_SUMME_MIN; _setzen() hält sie immer ein.
SUMME_MIN = 10                     # MESSEN: ab welcher Stellung sich die Antennen berühren


def richtung_laden():
    r = {}
    try:
        d = json.load(open(os.path.join(HIER, "servos_momo.json")))
        liste = d.get("servos", list(d.values())) if isinstance(d, dict) else d
        for s in [x for x in liste if isinstance(x, dict)]:
            if s.get("id") == 40 and s.get("richtung") in (1, -1): r["l"] = s["richtung"]
            if s.get("id") == 41 and s.get("richtung") in (1, -1): r["r"] = s["richtung"]
    except Exception:
        pass
    try:
        r = {**json.load(open(RICHTUNG_DATEI)), **r}
    except Exception:
        pass
    return r


class Antennen:
    def __init__(self, port):
        self.arm_grenze = None                        # gesten_dirigent setzt: () → {antenne_l: max, antenne_r: max} aus der Armstellung
        self.notaus = lambda: False                   # gesten_dirigent setzt: Not-Aus/Sturz → laufende Geste hört sofort auf (bleibt stehen)
        from feetech import Bus
        self.bus = Bus(port) if port else None
        global AKTIV_PORT, AKTIV; AKTIV_PORT = port; AKTIV = self
        self.werk = False                             # Einrichten auf der Seite Gelenke: stromlos, keine eigene Bewegung
        self.gehalten = None                          # (l, r): auf Wunsch gehalten (hängen lassen), bis „aufstellen“
        self.g = json.load(open(GESTEN))
        self.ruhe = self.g["ruhe"]
        self.richtung = richtung_laden()
        self.bestaetigt = "l" in self.richtung and "r" in self.richtung
        self.gelenke_laden()
        self.lauf = threading.Lock()          # eine Geste/Haltung zur Zeit
        self.abbruch = threading.Event()      # Geste mit Vorrang (zum ersten Ton) bricht die laufende ab
        self.bl = threading.Lock()            # Bus: Pakete verschiedener Fäden nicht ineinander schreiben
        self.da = []
        self._suchen(versuche=6)
        if len(self.da) < 2 and self.bus:
            fehlt = [f"{s} (ID {IDS[s]})" for s in "lr" if s not in self.da]
            print(f"  Antennen: Servo antwortet nicht: {', '.join(fehlt)}. Adapter ist da, also Strom am Servo-Bus und Buskabel prüfen. "
                  f"Ich frage alle 20 s wieder.", flush=True)
            threading.Thread(target=self._nachsuchen, daemon=True).start()
        self.ist_lesen()
        if self.eingerichtet:
            print(f"  Antennen: eingerichtet (Seite Gelenke) → Grenzen {self.gr}", flush=True)
        elif not self.bestaetigt:
            print(f"  Antennen: Richtung nicht bestätigt → nur {SICHER[0]} … {SICHER[1]}° (python3 antennen.py --richtung)")

    def ist_lesen(self):
        """Wo stehen die Antennen wirklich (Grad)? Anfang für die erste Bewegung, sonst spränge der Sollwert z. B. von der
        Ausschalt-Stellung (125°) auf die Ruhe (10°). Fehlt eine Seite, bleibt deren letzter Wert."""
        from feetech import R_IST
        l, r = getattr(self, "ist", None) or self.ruhe
        for s in list(self.da):
            try:
                with self.bl: w = self.bus.lesen_u16(IDS[s], R_IST)
            except Exception: w = None
            if w is None: continue
            if getattr(self, "eingerichtet", False):
                import gelenke as G
                g = G.gelenk_aus_servo(NAMEN[s], G.servo_grad(w), self.daten)
            else: g = (w - 2048) * 360 / 4096 * self.richtung.get(s, 1 if s == "l" else -1)
            if s == "l": l = g
            else: r = g
        self.ist = (l, r)
        return self.ist

    def werkstatt(self, an):
        """Einrichten im Dashboard: True bricht eine laufende Geste ab, schaltet beide Servos stromlos und
        sperrt jede eigene Bewegung (Gesten, Haltungen, Wippen, Nachsuchen). False: Einrichtung neu laden, Ist lesen, nicht bewegen."""
        from feetech import R_DREHMOMENT
        if an:
            self.werk = True
            self.abbruch.set()
            if self.lauf.acquire(timeout=1.0): self.lauf.release()
            self.abbruch.clear()
            with self.bl:
                for s in list(self.da):
                    try: self.bus.schreiben(IDS[s], R_DREHMOMENT, [0])
                    except Exception as e: print("  Antennen: stromlos:", repr(e)[:80], flush=True)
            return
        self.werk = False
        self.gelenke_laden()
        try: self.ist_lesen()
        except Exception: pass

    def halten(self, l, r):
        """Auf Wunsch in eine Stellung und dort bleiben. Gesten, Ausdrücke, Wippen und
        Tanz bewegen sie dann nicht, bis loslassen() kommt."""
        self.gehalten = (l, r)
        self.haltung(l, r, dauer=1.0, vorrang=True, trotz_halten=True)

    def loslassen(self):
        """Wieder aufstellen: Ruhestellung, Gesten und Ausdrücke bewegen sie wieder."""
        self.gehalten = None
        self.haltung(*self.ruhe, dauer=1.0, vorrang=True, trotz_halten=True)

    def _anfahren(self, keys):
        """Aus der echten Stellung weich zum ersten Bild (höchstens ANFAHR_GRAD_S), statt mit vollem Servotempo zu springen."""
        il, ir = getattr(self, "ist", None) or self.ruhe
        weg = max(abs(il - keys[0][1]), abs(ir - keys[0][2]))
        if weg <= 2.0: return keys
        vor = weg / ANFAHR_GRAD_S
        return [(0.0, il, ir)] + [(t + vor, l, r) for t, l, r in keys]

    def gelenke_laden(self, datei=None):
        """Einrichtung aus momo_gelenke.json (Seite Gelenke). → True, wenn beide Antennen vollständig eingerichtet sind."""
        import gelenke as G
        self.daten = G.lesen(datei or GELENKE_DATEI)
        f = G.pruefen(self.daten, list(NAMEN.values())) if self.daten else ["keine Gelenk-Datei"]
        self.eingerichtet = not f
        self.gr = G.grenzen_grad(self.daten, list(NAMEN.values())) if self.eingerichtet else None
        if self.eingerichtet: self.bestaetigt = True
        return self.eingerichtet

    def _suchen(self, versuche=1):
        for n in range(versuche):
            with self.bl:
                for seite in "lr":
                    if seite not in self.da and self.bus and self.bus.ping(IDS[seite]): self.da.append(seite)
            if len(self.da) == 2: break
            time.sleep(0.2)
        self.da.sort()
        return self.da

    def _nachsuchen(self):
        while len(self.da) < 2:
            time.sleep(20)
            vorher = list(self.da)
            if not self.da:                       # vielleicht der falsche Adapter (drei gleiche am Jetson): neu suchen
                try:
                    neu = port_finden(ausser=[getattr(sys.modules.get(m), "AKTIV_PORT", None) for m in ("hals", "arme")])
                    if neu and self.bus and neu != self.bus.s.port:
                        from feetech import Bus
                        with self.bl:
                            try: self.bus.s.close()
                            except Exception: pass
                            self.bus = Bus(neu)
                            global AKTIV_PORT; AKTIV_PORT = neu
                        print(f"  Antennen: anderer Bus-Adapter {neu}", flush=True)
                except (SystemExit, Exception) as e: print("  Antennen: Adapter-Suche:", repr(e)[:80])
            try: self._suchen(versuche=2)
            except Exception as e: print("  Antennen: Suche:", repr(e)[:80]); continue
            if self.da != vorher:
                print(f"  Antennen: jetzt da: {self.da}", flush=True)
                try: self.ist_lesen()
                except Exception: pass
                try: self.haltung(*HALTUNG["neutral"])
                except Exception: pass

    def _pos(self, seite, grad):
        if getattr(self, "eingerichtet", False):
            import gelenke as G
            lo, hi = self.gr[NAMEN[seite]]
            return max(0, min(4095, G.servo_aus_gelenk(NAMEN[seite], max(lo, min(hi, grad)), self.daten)))
        lo, hi = self.g["grenzen"] if self.bestaetigt else SICHER
        grad = max(lo, min(hi, grad))
        r = self.richtung.get(seite, 1 if seite == "l" else -1)          # MESSEN: Vermutung gespiegelt, bis --richtung gelaufen ist
        return int(round(2048 + r * grad * 4096 / 360))

    def _setzen(self, l, r):
        from feetech import R_SOLL
        if getattr(self, "notaus", None) and self.notaus(): return      # Not-Aus oder Sturz: Antennen bleiben, wo sie sind
        if getattr(self, "werk", False): return                          # Einrichten im Dashboard: nichts bewegen
        d = max(0.0, (SUMME_MIN - (l + r)) / 2)              # beide zu weit innen: gemeinsam nach außen schieben
        l, r = l + d, r + d
        if self.arm_grenze is not None:                      # Arm über Schulterhöhe → Antenne dieser Seite höchstens 45° (gesten.regelverstoesse)
            try:
                g = self.arm_grenze()
                l, r = min(l, g.get("antenne_l", 130)), min(r, g.get("antenne_r", 130))
            except Exception: pass
        self.bewegt_t = time.monotonic()                     # für das Hören: die Servos sitzen neben dem Mikrofon (gespraech.py, WECK["eigen"])
        with self.bl:
            for s, w in (("l", l), ("r", r)):
                if s in self.da: self.bus.schreiben_u16(IDS[s], R_SOLL, self._pos(s, w))
        self.ist = (l, r)                                    # wo sie jetzt hinfahren: Anfang für die nächste Bewegung (auch nach Abbruch)

    def _drehmoment(self, an):
        from feetech import R_DREHMOMENT
        if an and getattr(self, "werk", False): return
        with self.bl:
            for s in self.da:
                if an and KP_HALTEN: self.bus.schreiben(IDS[s], 0x15, [KP_HALTEN])     # Register 21 P (RAM, gilt bis zum Stromausfall)
                self.bus.schreiben(IDS[s], R_DREHMOMENT, [1 if an else 0])

    def geste(self, name, vorrang=False, zurueck=True):
        """Spielt eine Geste ab (blockiert). Läuft schon eine, wird die neue ausgelassen – außer mit vorrang
        (Geste startet mit dem ersten Ton der Stimme): dann wird die laufende abgebrochen.
        zurueck=False: bleibt am Ende stehen (Einschlafen: Antennen bleiben unten)."""
        if not self.da or name not in self.g["gesten"] or getattr(self, "werk", False) or getattr(self, "gehalten", None):
            return False
        return self._abspielen(self._anfahren(self.g["gesten"][name]["keys"]), vorrang, zurueck)

    def ablauf(self, geste_, vorrang=True, zurueck=True):
        """Antennen-Teil einer Geste aus gesten_echt.json (Gesten-Dirigent): dieselben Bilder wie Kopf und Arme, damit alles
        im selben Takt läuft. → True, wenn sie ganz durchlief."""
        if not self.da or not geste_ or "bilder" not in geste_ or getattr(self, "werk", False) or getattr(self, "gehalten", None): return False
        fps = geste_.get("fps", 30)
        keys = [(i / fps, q.get("antenne_l", self.ruhe[0]), q.get("antenne_r", self.ruhe[1])) for i, q in enumerate(geste_["bilder"])]
        return self._abspielen(self._anfahren(keys), vorrang, zurueck)    # aus der echten Stellung anfahren, nicht springen (z. B. aus ANT_AUS)

    def _abspielen(self, keys, vorrang, zurueck):
        if vorrang:
            self.abbruch.set()
            if not self.lauf.acquire(timeout=0.5):
                self.abbruch.clear(); return False
            self.abbruch.clear()
        elif not self.lauf.acquire(blocking=False):
            return False
        try:
            self._drehmoment(True)
            t0 = time.monotonic()
            ende = keys[-1][0]
            notaus = getattr(self, "notaus", None) or (lambda: False)
            while (t := time.monotonic() - t0) <= ende:
                if self.abbruch.is_set():
                    return False                                             # neue Geste übernimmt ab hier
                if notaus() or getattr(self, "werk", False): return False                      # Not-Aus, Sturz, Einrichten: stehen bleiben, nicht zurückfahren
                for (ta, la, ra), (tb, lb, rb) in zip(keys, keys[1:]):
                    if ta <= t <= tb:
                        u = 0 if tb == ta else (t - ta) / (tb - ta)
                        u = u * u * (3 - 2 * u)                              # weich ein- und auslaufen
                        self._setzen(la + (lb - la) * u, ra + (rb - ra) * u); break
                time.sleep(1 / 30)
            if zurueck: self._setzen(*self.ruhe); self.ist = tuple(self.ruhe)
            else: self._setzen(keys[-1][1], keys[-1][2]); self.ist = (keys[-1][1], keys[-1][2])
            time.sleep(0.4)
            return True
        finally:
            self.lauf.release()

    def haltung(self, l, r, dauer=0.3, vorrang=False, trotz_halten=False):
        """Weich in eine Stellung fahren und dort halten (Drehmoment bleibt an, bis die nächste Geste kommt).
        vorrang: bricht eine laufende Geste ab (z. B. Einschlafen, wenn er halb aufwacht)."""
        if not self.da or getattr(self, "werk", False): return
        if getattr(self, "gehalten", None) and not trotz_halten: return  # hängt auf Wunsch: Ruhe nach dem Sprechen, Lauschen u. Ä. holt sie nicht hoch
        if vorrang:
            self.abbruch.set()
            ok = self.lauf.acquire(timeout=0.5); self.abbruch.clear()
            if not ok: return
        elif not self.lauf.acquire(blocking=False):
            return
        try:
            self._drehmoment(True)
            al, ar = getattr(self, "ist", self.ruhe)
            dauer = max(dauer, max(abs(l - al), abs(r - ar)) / ANFAHR_GRAD_S)     # aus 125° nicht mit Servotempo zurück
            n = max(1, int(dauer * 30))
            for i in range(1, n + 1):
                u = i / n; u = u * u * (3 - 2 * u)
                self._setzen(al + (l - al) * u, ar + (r - ar) * u); time.sleep(1 / 30)
                if self.abbruch.is_set(): return
            self.ist = (l, r)
        finally:
            self.lauf.release()

    def tanzschritt(self, figur, i, periode):
        """Ein Schritt der Tanzfigur (Geste „Tanzen …“ aus gesten.py) auf Schlag i: fährt weich in die nächste Stellung.
        Die Stellungen kommen aus der Gestenbibliothek (dort gegen die Gelenkgrenzen geprüft); schnellere Musik als die
        Figur vorsieht, wird nicht schneller gefahren, als ein halber Schlag dauert."""
        g = self.g["gesten"].get(figur)
        if not self.da or not g or self.lauf.locked() or getattr(self, "werk", False) or getattr(self, "gehalten", None): return False
        posen = [(l, r) for _, l, r in g["keys"][1:-1]] or [tuple(self.ruhe)]
        l, r = posen[i % len(posen)]
        self.haltung(l, r, dauer=max(0.12, min(0.3, periode * 0.5)))
        return True

    def wippen(self, pegel):
        """Beim Sprechen: Antennen wippen mit der Lautstärke (pegel 0…1, None = fertig)."""
        if not self.da or self.lauf.locked() or getattr(self, "werk", False) or getattr(self, "gehalten", None):
            return
        if pegel is None:
            threading.Thread(target=self.haltung, args=tuple(self.ruhe), daemon=True).start(); return
        b = HALTUNG["spricht"]
        il, ir = getattr(self, "ist", None) or self.ruhe
        schritt = lambda a, z: a + max(-WIPPEN_MAX_GRAD, min(WIPPEN_MAX_GRAD, z - a))      # kein Sprung aus 125°
        l, r = schritt(il, b[0] + 12 * pegel), schritt(ir, b[1] + 12 * pegel)
        self._setzen(l, r); self.ist = (l, r)

    def zu_ausdruck(self, ausdruck, vorrang=False):
        """Jeder Gesichtsausdruck bewegt die Antennen: Geste aus gesten.py oder Haltung für Zustände."""
        n = ZU_AUSDRUCK.get(ausdruck)
        if n: threading.Thread(target=self.geste, args=(n, vorrang), daemon=True).start()
        elif ausdruck in HALTUNG: threading.Thread(target=self.haltung, args=HALTUNG[ausdruck], daemon=True).start()


def port_finden(ausser=()):
    """Bus-Adapter mit den Antennen finden. Seit hängen am Jetson drei gleiche Adapter (1a86:55d3: Antennen,
    Arme 12 V, Arme 6 V); vorher nahm diese Stelle den ersten, oft den falschen („Servo antwortet nicht: l (ID 40)…“).
    Jetzt: auf jedem Adapter nur nachfragen (ping, bewegt nichts), wo ID 40 oder 41 antwortet."""
    from serial.tools import list_ports
    kand = sorted(p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x1A86, 0x55D3) and p.device not in set(ausser or ()))
    if len(kand) <= 1: return kand[0] if kand else None
    from feetech import Bus
    for runde in range(3):                 # ein Fehler beim Nachfragen (Port kurz belegt) brach die ganze Suche ab
        for dev in kand:
            try:
                b = Bus(dev)
            except (SystemExit, Exception):
                continue
            try:
                if any(b.ping(i) for i in IDS.values() for _ in range(2)): return dev
            except Exception:
                continue
            finally:
                try: b.s.close()
                except Exception: pass
        time.sleep(0.5)
    return kand[0]


def richtung_ermitteln(a):
    from feetech import R_SOLL, R_DREHMOMENT
    erg = {}
    for s in "lr":
        if s not in a.da:
            print(f"Antenne {s}: antwortet nicht"); continue
        a.bus.schreiben(IDS[s], R_DREHMOMENT, [1])
        a.bus.schreiben_u16(IDS[s], R_SOLL, 2048); time.sleep(0.6)
        a.bus.schreiben_u16(IDS[s], R_SOLL, 2048 + int(20 * 4096 / 360)); time.sleep(0.8)   # Servo +20° (Zählrichtung steigt)
        w = input(f"Antenne {'links' if s == 'l' else 'rechts'} (von Momo aus): nach AUSSEN oder INNEN gekippt? [a/i] ").strip().lower()
        a.bus.schreiben_u16(IDS[s], R_SOLL, 2048); time.sleep(0.6)
        a.bus.schreiben(IDS[s], R_DREHMOMENT, [0])
        if w.startswith("a"): erg[s] = 1
        elif w.startswith("i"): erg[s] = -1
    if len(erg) == 2:
        json.dump(erg, open(RICHTUNG_DATEI, "w"))
        print(f"gespeichert in {RICHTUNG_DATEI}: {erg}  (in servos_momo.json „richtung“ eintragen)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--richtung", action="store_true")
    ap.add_argument("--geste")
    ap.add_argument("--alle", action="store_true")
    o = ap.parse_args()
    port = port_finden()
    if not port: sys.exit("Bus-Adapter (1a86:55d3) nicht gefunden")
    a = Antennen(port)
    print(f"Antennen da: {a.da}, Richtung: {a.richtung or 'unbekannt'}")
    if o.richtung: richtung_ermitteln(a); return
    namen = list(a.g["gesten"]) if o.alle else [o.geste or "Freuen"]
    for n in namen:
        print(" ", n, "–", a.g["gesten"][n]["text"]); a.geste(n); time.sleep(0.5)


if __name__ == "__main__":
    main()
