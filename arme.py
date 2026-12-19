#!/usr/bin/env python3
"""arme.py – Momos Arme am Jetson: Gesten fahren, halten, nie über die Grenzen.

Aufbau wie hals.py. Die zehn Arm-Servos (Schulter vor/zurück, Schulter seitlich, Ellbogen, Handgelenk, Greifer je Seite; IDs 50–54
links, 60–64 rechts, gelenke.BAUPLAN) hängen am Arm-Bus des Jetson. Winkel sind Gelenkgrad wie gelenke.py und gesten.py.

Sicherheit (oberste Regel: Servos dürfen nie überdrehen):
  - Ohne eingerichtete Arme (momo_gelenke.json: Richtung, Null, Grenzen bestätigt) bleiben die Arme stromlos und bewegen sich nicht.
    Anders als der Kopf gibt es hier keinen „halben Bereich“: Arme schlagen sonst an Rumpf, Kopf oder Antennen an.
  - Jedes Ziel geht durch begrenzen(): Grenzen aus der Gelenk-Datei (nie weiter als der Bauplan), dazu die Kopplungsregeln aus
    gesten.regelverstoesse (Ellbogen bei Arm vorn/oben, Greifer am Körper).
  - Tempo und Beschleunigung je Takt begrenzt (TEMPO_GRAD_S, BESCHL_GRAD_S2), Anfahren aus der gelesenen Ist-Stellung (kein Sprung).
  - Ein haltender Arm bleibt im Griff: halten(seite) sperrt ihn für Gesten
    und Grundstellung. Den Greifer einer freien Seite dürfen Gesten bewegen (z. B. „Hand geben“: halb offen).
  - Not-Aus, Sturz oder Losgehen (abbrechen(), vom Dirigenten gesetzt) brechen eine laufende Geste in jedem Takt ab.

Grundstellung: Ellbogen 45° gebeugt, Unterarm nach vorn, Schulter unverändert
(gesten.py RUHE: arm_x_2 = 8, arm_x_3 = −45). Jede Geste startet und endet dort. Die Lauf-Policy erwartet die Arme in dieser Stellung.

Aufruf auf dem Jetson (Momo vorher anhalten: sudo systemctl stop momo):
  python3 arme.py                 Adapter suchen, Stellung lesen, sagen, ob die Arme eingerichtet sind
  python3 arme.py --ruhe          langsam in die Grundstellung (nur eingerichtet)
  python3 arme.py --geste "Winken rechts"   eine Geste aus gesten_echt.json abspielen (nur eingerichtet)
"""
import argparse, math, os, sys, threading, time

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path: sys.path.insert(0, HIER)
import gelenke as G                                    # noqa: E402

ARME = tuple(f"arm_{s}_{i}" for s in "lr" for i in range(1, 6))
SEITE = {"l": ARME[:5], "r": ARME[5:]}
IDS = {n: G.BAUPLAN[n][0] for n in ARME}
GELENKE_DATEI = os.environ.get("MOMO_GELENKE", "/opt/momo/momo_gelenke.json")
RUHE = {"arm_l_1": 0.0, "arm_l_2": 8.0, "arm_l_3": -45.0, "arm_l_4": 0.0, "arm_l_5": 0.0,
        "arm_r_1": 0.0, "arm_r_2": 8.0, "arm_r_3": -45.0, "arm_r_4": 0.0, "arm_r_5": 0.0}     # wie gesten.py RUHE
TAKT_HZ = 30.0
TEMPO_GRAD_S = 120.0               # MESSEN: wie gesten_echt.ARM_TEMPO (die Bilder sind darauf gerechnet)
BESCHL_GRAD_S2 = 480.0             # MESSEN: wie gesten_echt.ARM_BESCHL
RUHE_GRAD_S = 30.0                 # Tempo beim Fahren in die Grundstellung
KP = 16                            # MESSEN: Kraft der Arm-Servos (ab Werk 32)
AKTIV_PORT = None
AKTIV = None                       # laufende Arme (vital.py liest die Akkuspannung über deren Bus, nicht dazwischen)


def begrenzen(ziel, grenzen):
    """Armziele (Grad) in Grenzen und Kopplungsregeln holen. ziel: {gelenk: grad} (auch nur ein Teil). → neues dict.
    Regeln wie gesten.regelverstoesse: Ellbogen höchstens −90° bei Arm vorn/oben (−45°), Greifer weiter als −45° nur mit Arm
    seitlich ≥ 25° oder vorn ≤ −30° (sonst stößt er an den Körper). Keine Zahl → Gelenk fällt heraus (hält sein altes Ziel)."""
    aus, _ = G.begrenzen(ziel, grenzen)
    for s in "lr":
        a1, a2, a3, a5 = (aus.get(f"arm_{s}_{i}") for i in (1, 2, 3, 5))
        if a3 is not None and a1 is not None and a1 < -45 and a3 < -90: aus[f"arm_{s}_3"] = -90.0
        if a5 is not None and a5 < -45:
            a2_ = a2 if a2 is not None else RUHE[f"arm_{s}_2"]
            if not (a2_ >= 25 or (a1 is not None and a1 <= -30)): aus[f"arm_{s}_5"] = -45.0
    return aus


def kopplung_ok(q, seite, spiel=0.01):
    """Hält die Stellung q (alle Gelenke einer Seite) die Kopplungsregeln von begrenzen() ein? spiel (Grad): Toleranz, damit
    die Rampe beim Einlaufen an eine Regelgrenze (Überschwingen < 1°) kein Gelenk festhält. Ziele hält begrenzen() exakt."""
    a1, a2, a3, a5 = (q[f"arm_{seite}_{i}"] for i in (1, 2, 3, 5))
    if a1 < -45 + spiel and a3 < -90 - spiel: return False
    if a5 < -45 - spiel and not (a2 >= 25 - spiel or a1 <= -30 + spiel): return False
    return True


def antenne_erlaubt(arme):
    """Kopplung mit den Antennen (gesten.regelverstoesse): Arm über Schulterhöhe (Gelenk 1 < −80°) → Antenne dieser Seite höchstens
    45°. → {"antenne_l": max, "antenne_r": max} (130 = frei)."""
    return {f"antenne_{s}": 45.0 if arme.get(f"arm_{s}_1", 0.0) < -80 else 130.0 for s in "lr"}


class Arme:
    def __init__(self, port=None, bus=None, gelenke_datei=GELENKE_DATEI, uhr=time.monotonic):
        global AKTIV_PORT, AKTIV
        from feetech import Bus
        self.bus = bus or Bus(port)
        AKTIV_PORT = port
        self.uhr = uhr
        self.bl = threading.Lock()
        self.daten = G.lesen(gelenke_datei)
        self.fehler = G.pruefen(self.daten, list(ARME))
        self.eingerichtet = not self.fehler
        self.grenzen = G.grenzen_grad(self.daten, list(ARME))
        if not self.eingerichtet:
            print(f"  Arme: nicht eingerichtet ({self.fehler[0]}) → bleiben stromlos", flush=True)
        with self.bl: self.da = [n for n in ARME if self.bus.ping(IDS[n])]
        self.an = False
        if not self.eingerichtet and self.da:          # ohne Einrichtung stromlos, auch wenn ein früherer Lauf das Drehmoment anließ
            self.stromlos()
        if len(self.da) < len(ARME): print(f"  Arme: antworten nicht: {', '.join(n for n in ARME if n not in self.da)}", flush=True)
        self.ist = self._lesen() or dict(RUHE)         # nur Anzeige; einschalten() liest noch einmal und verlangt alle zehn
        self.ziel = dict(self.ist)
        self.v = dict.fromkeys(ARME, 0.0)
        self.gehalten = set()                          # Seiten ("l"/"r"), die gerade etwas halten: Gesten lassen sie in Ruhe
        self.ablauf = None                             # (Geste aus gesten_echt.json, Beginn (uhr))
        self.flink = False                             # Controller LT/RT: Gesten-Tempo
        self.stopp = threading.Event()
        self.lauf = None
        self.sl = threading.Lock()                     # Ziel und Ablauf zwischen Takt-Faden und Aufrufern
        self.abbrechen = lambda: False                 # gesten_dirigent setzt: True → laufende Geste sofort abbrechen (Losgehen, Hinlegen …)
        self.notaus = lambda: False                    # gesten_dirigent setzt: Not-Aus oder Sturz → stehen bleiben (halten), nicht zur Ruhe fahren
        self.wl, self.werk, self.war_an = threading.Lock(), False, False     # Takt und Einrichten schließen sich aus
        AKTIV = self                                   # erst jetzt: vital.py liest die Akkuspannung über self.bl

    # ------------------------------------------------------------------ Bus
    def _lesen(self):
        from feetech import R_IST
        aus = {}
        with self.bl:
            for n in self.da:
                s = self.bus.lesen_u16(IDS[n], R_IST)
                if s is None: return None
                aus[n] = G.gelenk_aus_servo(n, G.servo_grad(s), self.daten)
        return aus if len(aus) == len(ARME) else None        # nur vollständig: sonst wüsste er nicht, wo ein Arm steht

    def _schreiben(self, stellung):
        from feetech import R_SOLL
        with self.bl:
            for n in self.da:
                s = G.servo_aus_gelenk(n, stellung[n], self.daten)
                self.bus.schreiben_u16(IDS[n], R_SOLL, max(0, min(4095, s)))

    def einschalten(self):
        """Nur eingerichtet und nur, wenn alle zehn Servos ihre Stellung melden: Ist-Stellung halten, dann Drehmoment an (kein Sprung).
        Fehlt eine Stellung, bleibt alles stromlos (sonst spränge der Arm aus der unbekannten Stellung zum Ersatzwert). → True, wenn an."""
        if not self.eingerichtet or len(self.da) < len(ARME): return False
        from feetech import R_DREHMOMENT
        ist = self._lesen()
        if not ist: print("  Arme: Stellung nicht vollständig gelesen → bleiben stromlos", flush=True); return False
        self.ist = ist
        # Ziel = Ist, in Grenzen und Kopplung geholt. Steht ein Gelenk draußen (stromlos hängender Arm), fährt schritt() es
        # langsam (RUHE_GRAD_S) hinein, statt es im ersten Takt an die Grenze springen zu lassen.
        with self.sl: self.ziel = begrenzen(G.begrenzen(dict(self.ist), self.grenzen)[0], self.grenzen); self.v = dict.fromkeys(ARME, 0.0)
        self._schreiben(self.ist)
        with self.bl:
            for n in self.da:
                self.bus.schreiben(IDS[n], 0x15, [KP])
                self.bus.schreiben(IDS[n], R_DREHMOMENT, [1])
        self.an = True
        return True

    def spannungen(self, ids):
        """Für vital.py: Spannung (V) der Servos ids über diesen Bus, unter derselben Sperre wie die Sollwerte. → {id: volt}"""
        from feetech import R_SPANNUNG
        aus = {}
        da = {IDS[n] for n in self.da}
        with self.bl:
            for i in [i for i in ids if i in da][:1]:              # ein antwortender Servo reicht (jede fehlende ID kostet eine Wartezeit)
                v = self.bus.lesen_u8(i, R_SPANNUNG)
                if v: aus[i] = v / 10.0
        return aus

    def stromlos(self):
        from feetech import R_DREHMOMENT
        self.an = False
        with self.bl:
            for n in self.da: self.bus.schreiben(IDS[n], R_DREHMOMENT, [0])

    def werkstatt(self, an):
        """Einrichten im Dashboard (gelenke_jetson.py): Takt ruht, Servos stromlos. Danach wieder an, wenn sie es vorher waren; neu
        eingerichtete Werte gelten ab dem nächsten Start."""
        with self.wl:
            if an == self.werk: return
            if an: self.war_an = self.an; self.werk = True; self.stromlos(); return
            self.werk = False
            if self.war_an: self.ablauf = None; self.einschalten()

    # ------------------------------------------------------------------ Ziele
    def ziel_setzen(self, ziel, flink=False):
        """Neue Ziele (Grad) für einige oder alle Gelenke. Gehaltene Seiten bleiben, wo sie sind. flink: mit Gesten-Tempo statt
        Ruhe-Tempo hinfahren, bis das nächste Ziel ohne flink kommt."""
        with self.sl:
            frei = {n: v for n, v in ziel.items() if n in ARME and n[4] not in self.gehalten}
            self.ziel = self._neu(frei); self.flink = flink

    def _neu(self, frei):
        """Ziel mit neuen Werten: ungültige Zahlen fallen heraus (das Gelenk behält sein Ziel), dann Grenzen und Kopplung."""
        gut, _ = G.begrenzen(frei, self.grenzen)
        return begrenzen(dict(self.ziel, **gut), self.grenzen)

    def ruhe(self):
        self.ziel_setzen(RUHE)

    def halten(self, seite, an=True):
        """Gehirn: diese Seite hält etwas (Greifer zu) → Gesten bewegen sie nicht. an=False gibt sie wieder frei."""
        if seite not in SEITE: return
        with self.sl:
            if an: self.gehalten.add(seite)
            else: self.gehalten.discard(seite)

    def greifer(self, seite, grad):
        """Nur das Gehirn: Greifer stellen (−90 offen, 0 zu), auch an einer gehaltenen Seite."""
        n = f"arm_{seite}_5"
        with self.sl: self.ziel = self._neu({n: grad})

    def ablauf_starten(self, geste_):
        """Arm-Teil einer Geste aus gesten_echt.json. → True, wenn er startet (nur eingerichtet und eingeschaltet)."""
        if not self.an or not geste_ or "bilder" not in geste_: return False
        with self.sl: self.ablauf = (geste_, self.uhr())
        return True

    def ablauf_stoppen(self):
        with self.sl: self.ablauf = None
        self.ruhe()

    def ablauf_laeuft(self):
        return self.ablauf is not None

    def in_ruhe(self, toleranz=2.0):
        """Freie Seiten in der Grundstellung? (Eine haltende Seite zählt nicht, sie bleibt im Griff.)"""
        return all(abs(self.ist[n] - RUHE[n]) <= toleranz for n in ARME if n[4] not in self.gehalten)

    # ------------------------------------------------------------------ Takt
    def schritt(self, dt):
        """Ein Takt: laufende Geste → Ziel, dann mit Rampe hinfahren. → Stellung (Grad).
        Gesten fahren mit TEMPO_GRAD_S, alles andere (Grundstellung, Abbruch, Greifer) mit RUHE_GRAD_S. Not-Aus/Sturz: halten.
        Nie ein Sprung: Grenzen und Kopplung werden nicht durch Klemmen im Takt erzwungen, sondern dadurch, dass Gelenke warten,
        bis die anderen Platz gemacht haben (z. B. Greifer erst nach innen, dann der Arm an den Körper)."""
        with self.sl:
            if self.notaus():                          # Not-Aus oder Sturz: Geste weg, Ziel = hier (mit Bremsrampe stehen bleiben)
                self.ablauf = None
                self.ziel = dict(self.ist)
            if self.ablauf is not None:
                g, t0 = self.ablauf
                t = self.uhr() - t0
                if t <= g["dauer"]:
                    q = _stellung(g, t)
                    self.ziel = self._neu({n: q[n] for n in ARME if n in q and n[4] not in self.gehalten})
                else:
                    self.ablauf = None
                    self.ziel = self._neu({n: RUHE[n] for n in ARME if n[4] not in self.gehalten})
            if self.ablauf is not None and self.abbrechen():          # er geht los, legt sich hin …: Geste abbrechen, langsam zur Ruhe
                self.ablauf = None
                self.ziel = self._neu({n: RUHE[n] for n in ARME if n[4] not in self.gehalten})
            tempo = TEMPO_GRAD_S if self.ablauf is not None or getattr(self, "flink", False) else RUHE_GRAD_S
            ziel = dict(self.ziel)
            ist, v = dict(self.ist), dict(self.v)
        neu, vn = {}, {}
        drin = {s_: kopplung_ok(ist, s_, 1.0) for s_ in "lr"}
        for n in ARME:
            lo, hi = self.grenzen[n]                    # wer draußen steht (Grenze oder Kopplung), fährt langsam hinein, auch in einer Geste
            t_ = tempo if (lo <= ist[n] <= hi and drin[n[4]]) else RUHE_GRAD_S
            neu[n], vn[n] = _rampe(ist[n], v[n], ziel[n], dt, t_, BESCHL_GRAD_S2)
            if lo <= ist[n] <= hi and not lo <= neu[n] <= hi: neu[n] = max(lo, min(hi, neu[n])); vn[n] = 0.0
            elif not lo <= ist[n] <= hi and abs(neu[n] - (lo if ist[n] < lo else hi)) > abs(ist[n] - (lo if ist[n] < lo else hi)):
                neu[n], vn[n] = ist[n], 0.0             # draußen: nie weiter hinaus
        for s_ in "lr":                                 # Kopplung auch auf dem Weg: wer sie brechen würde, wartet diesen Takt
            if kopplung_ok(neu, s_, 1.0) or not kopplung_ok(ist, s_, 1.0): continue   # schon draußen: Ziel ist gekoppelt, Rampe führt hinein
            for warten in ((5,), (3,), (1,), (2,), (1, 2), (3, 5), (1, 2, 3, 5)):          # erst einzelne Gelenke, dann Gruppen
                q = dict(neu)
                for i in warten: q[f"arm_{s_}_{i}"] = ist[f"arm_{s_}_{i}"]
                if kopplung_ok(q, s_, 1.0):
                    for i in warten:
                        n = f"arm_{s_}_{i}"; neu[n], vn[n] = ist[n], 0.0
                    break
        if self.an and neu != ist: self._schreiben(neu)
        with self.sl: self.ist, self.v = neu, vn
        return neu

    def starten(self):
        if self.lauf is not None and self.lauf.is_alive(): return True      # läuft schon (kein zweiter Takt-Faden)
        if not self.da or not self.eingerichtet: return False
        self.stopp.clear()                             # nach aus() wieder startbar
        if not self.an and not self.einschalten(): return False
        def lauf():
            t_alt = self.uhr()
            while not self.stopp.is_set():
                jetzt = self.uhr(); dt = max(1e-3, min(0.2, jetzt - t_alt)); t_alt = jetzt
                try:
                    with self.wl:
                        if not self.werk: self.schritt(dt)
                except Exception as e: print("  Arme:", repr(e)[:100], flush=True); time.sleep(1.0)
                time.sleep(max(0.0, 1.0 / TAKT_HZ - (self.uhr() - jetzt)))
        self.lauf = threading.Thread(target=lauf, daemon=True); self.lauf.start()
        return True

    def aus(self, warten=4.0):
        """Gesten beenden, langsam in die Grundstellung. Drehmoment bleibt an (sonst fallen die Arme)."""
        if self.werk: return                           # beim Einrichten stromlos: keine Ziele schreiben, es bewegt sich nichts
        with self.sl: self.ablauf = None
        self.ruhe()
        if self.lauf is None:
            ende = self.uhr() + warten
            while self.uhr() < ende and not self.in_ruhe(0.5):
                self.schritt(1.0 / TAKT_HZ); time.sleep(1.0 / TAKT_HZ)
        else:
            ende = self.uhr() + warten
            while self.uhr() < ende and not self.in_ruhe(0.5): time.sleep(0.05)
            self.stopp.set(); self.lauf.join(timeout=1.0)


def _rampe(ist, v, ziel, dt, tempo, beschl):
    """Wie hals.Hals.schritt je Gelenk (und gesten_echt.rampe)."""
    rest = ziel - ist
    k = beschl * dt
    if dt <= 0: return ist, v
    if abs(rest) <= 0.5 * k * dt and abs(v) <= 0.5 * k: return ziel, 0.0   # kann in diesem Takt anhalten: einrasten (Sprung ≤ beschl)
    v_brems = k * (math.sqrt(0.25 + 2 * abs(rest) / (k * dt)) - 0.5)
    v_soll = math.copysign(min(tempo, v_brems), rest)
    v_neu = max(v - k, min(v + k, v_soll))                              # Tempo ändert sich höchstens um beschl·dt; kommt das Ziel
    return ist + v_neu * dt, v_neu                                      # entgegen, fährt er kurz darüber hinaus statt hart zu stoppen


def _stellung(geste_, t):
    b, fps = geste_["bilder"], geste_.get("fps", 30)
    x = max(0.0, t * fps); i = int(x)
    if i >= len(b) - 1: return dict(b[-1])
    u = x - i
    return {g: b[i][g] + (b[i + 1][g] - b[i][g]) * u for g in b[i]}


def port_finden(ausser=None):
    """Bus-Adapter mit den Arm-Servos: wo eine der IDs 50–54/60–64 antwortet (ping bewegt nichts). ausser: ein Port oder mehrere,
    die schon belegt sind (Antennen, Hals) – dort nicht dazwischenfunken."""
    from serial.tools import list_ports
    from feetech import Bus
    belegt = {ausser} if isinstance(ausser, str) else set(ausser or ())
    for dev in sorted(p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x1A86, 0x55D3)):
        if dev in belegt: continue
        try: b = Bus(dev)
        except (SystemExit, Exception): continue
        try:
            if any(b.ping(i) for i in IDS.values()): return dev
        except Exception: continue
        finally:
            try: b.s.close()
            except Exception: pass
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ruhe", action="store_true")
    ap.add_argument("--geste")
    a = ap.parse_args()
    port = port_finden()
    if not port: sys.exit("Kein Bus-Adapter mit den Arm-IDs 50–54/60–64 gefunden.")
    arme = Arme(port)
    print(f"Port {port}, antworten: {len(arme.da)}/10, eingerichtet: {'ja' if arme.eingerichtet else 'nein (' + arme.fehler[0] + ')'}")
    print("Stellung:", {n: round(v, 1) for n, v in arme.ist.items()})
    if not (a.ruhe or a.geste): return
    if not arme.eingerichtet: sys.exit("Arme nicht eingerichtet: erst im Dashboard „Gelenke einrichten“.")
    arme.starten(); arme.ruhe(); time.sleep(3.0)
    if a.geste:
        import gesten_echt
        d = gesten_echt.laden()
        g = (d or {}).get("gesten", {}).get(a.geste)
        if not g: sys.exit(f"Geste {a.geste!r} nicht in gesten_echt.json")
        arme.ablauf_starten(dict(g, fps=d.get("fps", 30))); time.sleep(g["dauer"] + 1.0)
    arme.aus()


if __name__ == "__main__":
    main()
