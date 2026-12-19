#!/usr/bin/env python3
"""lage_werkstatt.py – Ablauf hinter der Dashboard-Seite „Lagesensor“ (lage_seite.py).

kalibriert und seine Einbaulage geprüft, wie die Servos unter „Gelenke einrichten“. Weg: Jetson → UART → Rückenmark
(`{"t":"werkstatt","op":"lage…"}`, Rückenmark 1.3.0).

Zwei Arten:
  anschauen  nur lesen (5 Hz). Schickt keinen Fahrbefehl, ändert nichts an den Servos; geht auch, wenn Momo steht.
  einrichten schickt alle 0,3 s `torque_off`: alle Servos stromlos, damit Momo von Hand gedreht und gekippt werden kann und
             kein Reflex dazwischenfährt. Nur so nimmt das Rückenmark Kalibrierung und Einbaulage an. Bewegt wird nichts.

Kalibrierung wie Open_Duck_Mini_Runtime `scripts/calibrate_imu.py`: drehen, bis Kreisel, Beschleunigung und Kompass 3 zeigen,
dann schreibt der Pi `imu_calib_data.pkl`. Eine Kopie liegt auf dem Jetson (/opt/momo/momo_lage_kalibrierung.json) und lässt
sich zurückspielen (neue SD-Karte im Pi, Rückenmark neu eingerichtet).

Einbaulage: Momo aufrecht, auf dem Bauch, auf dem Rücken, auf der linken und auf der rechten Seite (hinlegen, freihändig gehalten
wackelt er zu sehr). Aus der gemessenen Schwerkraft folgt, wie
die Chip-Achsen zu Momos Achsen liegen (x vorn, y links, z oben, aufrecht Beschleunigung ≈ (0, 0, +9,8) wie die Policy sie
erwartet). Stimmt sie nicht, schlägt die Seite die richtige vor; übernommen wird sie nur auf Knopfdruck.
"""
import json
import math
import os
import threading
import time

ORDNER = os.environ.get("MOMO_GELENKE_ORDNER", "/opt/momo")
KOPIE = "momo_lage_kalibrierung.json"
EINBAU = "momo_lage_einbau.json"          # die fünf Messungen zur übernommenen Einbaulage, damit die Seite sie nach einem Neustart noch zeigt
SCHRITTE = ("aufrecht", "vorn", "hinten", "links", "rechts")
PROBEN = 8                     # je Messung bei 5 Hz: 1,6 s still halten
RUHIG_STD = 0.35               # m/s², darüber war Momo nicht still
G_MIN = 7.0                    # aufrecht: so viel Schwerkraft muss auf einer Achse liegen
KIPP_MIN = 2.5                 # m/s² Änderung beim Kippen, etwa 15°
VERGESSEN_S = 60.0             # so lange ohne Abruf der Seite, dann hört die Werkstatt auf zu lesen


# ---------------------------------------------------------------------------------------------------- Rechnen (ohne Leitung)

def neigung(acc):
    """Neigung aus der Schwerkraft in Momos Achsen. → {"vorn": Grad, "links": Grad} oder None.
    vorn + = Nase nach unten, links + = linke Seite nach unten."""
    if not acc or None in acc: return None
    ax, ay, az = acc
    if math.hypot(ax, ay, az) < 3.0: return None
    return {"vorn": round(math.degrees(math.atan2(-ax, math.hypot(ay, az))), 1),
            "links": round(math.degrees(math.atan2(-ay, math.hypot(ax, az))), 1)}


def mittel(proben):
    """→ (Mittelwert[3], größte Streuung) aus Beschleunigungen. Einzelne falsch gelesene Werte (der Sensor springt um 1,28 m/s²) zählen
    nicht: je Achse fliegt das Viertel heraus, das am weitesten vom Median liegt."""
    n = max(1, len(proben) - len(proben) // 4); achsen = []
    for i in range(3):
        w = sorted(p[i] for p in proben); med = w[len(w) // 2]
        achsen.append(sorted(w, key=lambda x: abs(x - med))[:n])
    proben = list(zip(*achsen))
    m = [sum(p[i] for p in proben) / n for i in range(3)]
    s = max(math.sqrt(sum((p[i] - m[i]) ** 2 for p in proben) / n) for i in range(3))
    return m, s


def _det(z):
    return (z[0][0] * (z[1][1] * z[2][2] - z[1][2] * z[2][1]) - z[0][1] * (z[1][0] * z[2][2] - z[1][2] * z[2][0])
            + z[0][2] * (z[1][0] * z[2][1] - z[1][1] * z[2][0]))


def achsen_vorschlag(aktuell, auf, vor, links, hinten=None, rechts=None):
    """Einbaulage aus stillen Messungen (Beschleunigung in den Achsen, wie der Chip sie jetzt ausgibt). Aufrecht, vorn und links
    legen sie fest, hinten und rechts sind die Gegenprobe: dieselbe Achse, andere Richtung.
    aktuell: axis_remap im Chip (x, y, z, x_vz, y_vz, z_vz). → {"ok", "achsen", "stimmt", "grund"}."""
    def dominant(v, ohne=()):
        i = max((j for j in range(3) if j not in ohne), key=lambda j: abs(v[j]))
        return i, (1 if v[i] > 0 else -1)
    iz, sz = dominant(auf)
    if abs(auf[iz]) < G_MIN or any(abs(auf[j]) > 3.0 for j in range(3) if j != iz):
        return {"ok": False, "grund": "Beim Aufrecht-Messen stand Momo nicht gerade. Bitte gerade hinstellen und noch einmal messen."}
    dv = [vor[i] - auf[i] for i in range(3)]
    dl = [links[i] - auf[i] for i in range(3)]
    ix, vx = dominant(dv, (iz,))
    iy, vy = dominant(dl, (iz,))
    if abs(dv[ix]) < KIPP_MIN: return {"ok": False, "grund": "Bauch: Momo lag nicht weit genug nach vorn. Bitte auf den Bauch legen und noch einmal messen."}
    if abs(dl[iy]) < KIPP_MIN: return {"ok": False, "grund": "Linke Seite: Momo lag nicht weit genug auf der Seite. Bitte auf seine linke Seite legen und noch einmal messen."}
    if ix == iy:
        return {"ok": False, "grund": "Bauch und linke Seite sahen gleich aus. Bitte beide noch einmal messen."}
    for mess, i, v, name, gegen in ((hinten, ix, vx, "Rücken", "Bauch"), (rechts, iy, vy, "Rechte Seite", "Linke Seite")):
        if mess is None: continue
        d = [mess[j] - auf[j] for j in range(3)]
        if abs(d[i]) < KIPP_MIN or dominant(d, (iz,))[0] != i:
            return {"ok": False, "grund": f"{name}: Momo lag zu schräg. Bitte gerade hinlegen und noch einmal messen."}
        if d[i] * v > 0:
            return {"ok": False, "grund": f"„{name}“ und „{gegen}“ sahen gleich aus. Bitte beide noch einmal messen."}
    # Momo-Achse = Vorzeichen × jetzige Achse. Kippen nach vorn bzw. links senkt die Schwerkraft auf x bzw. y.
    k = {0: (ix, -vx), 1: (iy, -vy), 2: (iz, sz)}
    quelle, vz = list(aktuell[:3]), [1 if s == 0 else -1 for s in aktuell[3:]]
    neu = [0] * 6
    for b, (i, v) in k.items():
        neu[b] = quelle[i]
        neu[3 + b] = 0 if v * vz[i] > 0 else 1
    # Ein Chip lässt sich nur drehen, nicht spiegeln: Chip → Momo muss rechtshändig sein (geprüft am Ergebnis, nicht an der
    # Korrektur, denn die eingestellte Lage kann selbst gespiegelt sein).
    zeilen = [[0, 0, 0] for _ in range(3)]
    for b in range(3): zeilen[b][neu[b]] = -1 if neu[3 + b] else 1
    if _det(zeilen) < 0:
        return {"ok": False, "grund": "Die Messungen passen nicht zusammen. Vermutlich sind links und rechts oder Bauch und Rücken "
                                      "vertauscht (gemeint ist seine Seite, nicht deine). Bitte alle Lagen noch einmal messen."}
    return {"ok": True, "achsen": neu, "stimmt": neu == list(aktuell), "grund": None}


def umrechnen(acc, alt, neu):
    """Beschleunigung, gemessen mit Einbaulage alt, so wie der Chip sie mit Einbaulage neu ausgibt."""
    vz = lambda a, b: -1 if a[3 + b] else 1
    chip = {alt[b]: acc[b] * vz(alt, b) for b in range(3)}
    return [round(chip[neu[b]] * vz(neu, b), 2) for b in range(3)]


def kalib_text(st):
    """Kalibrierstand (System, Kreisel, Beschleunigung, Kompass) in Alltagsworten."""
    if not st: return None
    namen = ("System", "Kreisel", "Beschleunigung", "Kompass")
    return [{"name": n, "wert": int(w), "fertig": int(w) == 3} for n, w in zip(namen, st)]


# ---------------------------------------------------------------------------------------------------- Werkstatt

class LageWerkstatt:
    def __init__(self, leitung_fabrik, ordner=ORDNER, uhr=time.monotonic, zustand_rm=None):
        self.fabrik, self.ordner, self.uhr = leitung_fabrik, ordner, uhr
        self.zustand_rm = zustand_rm if zustand_rm is not None else {}
        self.leitung, self.faden, self.art = None, None, None
        self.sperre = threading.Lock()
        self.lage, self.lage_t, self.letzte, self.meldungen = None, None, {}, []
        self.sammeln, self.messung, self.vorschlag, self.neu = None, {}, None, False      # neu: „Alles neu messen“ gedrückt
        self.null_proben = None       # Nullabgleich: Liste, solange gemessen wird
        self.gefragt_t = time.monotonic(); self.einbau = self._einbau_lesen()

    # ------------------------------------------------------------------ Dateien und Meldungen

    def _kopie_pfad(self): return os.path.join(self.ordner, KOPIE)

    def kopie(self):
        try:
            with open(self._kopie_pfad(), encoding="utf-8") as f: d = json.load(f)
            return d if isinstance(d, dict) and isinstance(d.get("werte"), dict) else None
        except (OSError, ValueError):
            return None

    def _kopie_schreiben(self, werte, achsen):
        try:
            os.makedirs(self.ordner, exist_ok=True)
            tmp = self._kopie_pfad() + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"stand": time.strftime("%Y-%m-%d %H:%M"), "werte": werte, "achsen": achsen}, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self._kopie_pfad())
        except OSError as e:
            self._melden(f"Kopie auf dem Jetson nicht gespeichert: {e}")

    def _einbau_lesen(self):
        try:
            with open(os.path.join(self.ordner, EINBAU), encoding="utf-8") as f: d = json.load(f)
            return d if len(d["achsen"]) == 6 and all(len(d["messung"][s]["acc"]) == 3 for s in SCHRITTE) else None
        except (OSError, ValueError, KeyError, TypeError): return None

    def _einbau_merken(self):
        """Alle fünf Lagen passen zur Einbaulage im Chip: merken, sonst steht die Seite nach jedem Neustart wieder auf „offen“."""
        self.einbau = {"stand": time.strftime("%d.%m.%Y, %H:%M"), "achsen": list(self.messung["aufrecht"]["achsen"]), "messung": {s: dict(self.messung[s]) for s in SCHRITTE}}
        try:
            ziel = os.path.join(self.ordner, EINBAU)
            with open(ziel + ".tmp", "w", encoding="utf-8") as f: json.dump(self.einbau, f, ensure_ascii=False, indent=1)
            os.replace(ziel + ".tmp", ziel)
        except OSError as e: self._melden(f"Einbaulage nicht auf dem Jetson gemerkt: {e}")

    def _melden(self, text):
        self.meldungen = (self.meldungen + [(time.strftime("%H:%M:%S"), text)])[-20:]

    # ------------------------------------------------------------------ Verbindung

    def starten(self, art="anschauen"):
        if art not in ("anschauen", "einrichten"): return {"ok": False, "fehler": "unbekannte Art"}
        self.gefragt_t = time.monotonic()
        if self.leitung is not None and (self.faden is None or not self.faden.is_alive()): self.beenden()
        if self.leitung is None:
            try: self.leitung = self.fabrik()
            except Exception as e: return {"ok": False, "fehler": f"Leitung zum Rückenmark geht nicht auf: {type(e).__name__}: {e}"[:200]}
            self.faden = threading.Thread(target=self._schleife, daemon=True); self.art = art; self.faden.start()
        if art == "einrichten" and self.art != "einrichten":
            self._melden("Einrichten: alle Servos stromlos, Momo festhalten")
        self.art = art
        if art == "einrichten": self.leitung.senden({"t": "cmd", "seq": 0, "mode": "torque_off"})
        return {"ok": True}

    def beenden(self):
        if self.leitung is None: return {"ok": True}
        self.art = None
        if self.faden: self.faden.join(timeout=1.0)
        try: self.leitung.schliessen()
        except Exception: pass
        self.leitung, self.sammeln = None, None
        return {"ok": True}

    def _schleife(self):
        t_cmd = t_lesen = 0.0; seq, n_lesen = 1, 0
        while self.art:
            jetzt = self.uhr()
            if time.monotonic() - self.gefragt_t > VERGESSEN_S:       # Seite zu: nicht ewig die Leitung belegen
                self._melden("Seite seit einer Minute zu, Lagesensor beendet"); self.art = None; break
            try:
                if self.art == "einrichten" and jetzt - t_cmd >= 0.3:
                    self.leitung.senden({"t": "cmd", "seq": seq, "mode": "torque_off"}); seq += 1; t_cmd = jetzt
                if jetzt - t_lesen >= 0.2:
                    self.leitung.senden({"t": "werkstatt", "op": "lage", **({"werte": 1} if n_lesen % 50 == 0 else {})}); t_lesen = jetzt; n_lesen += 1
                for m in self.leitung.lesen(): self._antwort(m)
            except Exception as e:
                self._melden(f"Leitung: {type(e).__name__}"); time.sleep(0.2)
            time.sleep(0.02)

    def _antwort(self, m):
        if m.get("t") != "werkstatt" or not str(m.get("op", "")).startswith("lage"): return
        with self.sperre:
            self.letzte[m["op"]] = dict(m, _t=time.time())
            if m["op"] != "lage": return
            if not m.get("ok"):
                self.lage = {"fehler": m.get("grund")}; self.lage_t = time.time(); return
            self.lage, self.lage_t = m, time.time()
            if m.get("werte") and m["werte"] != (self.kopie() or {}).get("werte"): self._kopie_schreiben(m["werte"], m.get("achsen"))
            if self.einbau and not self.messung and not self.sammeln and not self.neu and m.get("achsen") == self.einbau["achsen"]:
                self.messung = {s: dict(w) for s, w in self.einbau["messung"].items()}; self._auswerten(merken=False)
            if self.null_proben is not None and m.get("acc_roh") and None not in m["acc_roh"]: self.null_proben.append(m["acc_roh"])
            s = self.sammeln
            if s and m.get("acc") and None not in m["acc"]:
                s["proben"].append(m["acc"])
                if len(s["proben"]) >= PROBEN:
                    mw, streu = mittel(s["proben"])
                    self.messung[s["schritt"]] = {"acc": [round(x, 2) for x in mw], "streuung": round(streu, 2), "ruhig": streu <= RUHIG_STD,
                                                  "achsen": m.get("achsen")}
                    self.sammeln = None
                    self._auswerten()

    def _auswerten(self, merken=True):
        """Nach jeder Messung: sind alle da und ruhig, Vorschlag rechnen (alle mit derselben Einbaulage gemessen)."""
        ms = [self.messung.get(s) for s in SCHRITTE]
        if not all(ms) or not all(x["ruhig"] for x in ms): self.vorschlag = None; return
        if len({json.dumps(x["achsen"]) for x in ms}) != 1 or not ms[0]["achsen"]:
            self.vorschlag = {"ok": False, "grund": "Die Einbaulage hat sich zwischen den Messungen geändert. Bitte alle Lagen neu messen."}; return
        self.vorschlag = achsen_vorschlag(ms[0]["achsen"], *(self.messung[s]["acc"] for s in ("aufrecht", "vorn", "links", "hinten", "rechts")))
        if merken and self.vorschlag["ok"] and self.vorschlag["stimmt"]: self._einbau_merken(); self.neu = False

    def _warte(self, op, seit, sekunden=2.0):
        ende = time.time() + sekunden
        while time.time() < ende:
            with self.sperre: a = self.letzte.get(op)
            if a and a["_t"] >= seit: return a
            time.sleep(0.02)
        return None

    def _befehl(self, msg):
        if self.leitung is None or self.art != "einrichten": return None, "Erst „Einrichten“ starten (Servos stromlos)."
        seit = time.time(); self.leitung.senden(msg)
        a = self._warte(msg["op"], seit)
        if a is None: return None, "Rückenmark antwortet nicht"
        return a, (None if a.get("ok") else a.get("grund") or "abgelehnt")

    # ------------------------------------------------------------------ Für die Seite

    def zustand(self):
        self.gefragt_t = time.monotonic()
        with self.sperre: l, lt = (dict(self.lage) if self.lage else None), self.lage_t
        alter = None if lt is None else round(time.time() - lt, 1)
        frisch = l is not None and alter is not None and alter < 2.0 and not l.get("fehler")
        z = self.zustand_rm or {}
        return {"art": self.art, "verbunden": self.leitung is not None, "alter_s": alter, "fehler": (l or {}).get("fehler"),
                "acc": l.get("acc") if frisch else None, "gyro": l.get("gyro") if frisch else None,
                "euler": l.get("euler") if frisch else None, "neigung": neigung(l.get("acc")) if frisch else None,
                "kalib": kalib_text(l.get("kalib")) if frisch else None, "achsen": (l or {}).get("achsen"),
                "einbau_fest": bool(l and "bno055_achsen" in (l.get("eigene") or ())), "datei": (l or {}).get("datei"), "datei_stand": (l or {}).get("datei_stand"),
                "null_geht": bool(l and "null" in l), "null": neigung([x * 9.81 for x in l["null"]]) if l and l.get("null") else None,
                "kopie": self.kopie(), "fuesse": z.get("feet"), "modus": z.get("mode"),
                "messung": self.messung, "einbau_stand": self.einbau["stand"] if self.einbau and self.vorschlag and self.vorschlag.get("stimmt") else None, "sammeln": self.sammeln["schritt"] if self.sammeln else None,
                "vorschlag": self.vorschlag, "meldungen": self.meldungen[-8:]}

    def aktion(self, name, d):
        try:
            f = getattr(self, "a_" + name, None)
            if f is None: return {"ok": False, "fehler": f"unbekannte Aktion {name}"}
            return f(d if isinstance(d, dict) else {})
        except Exception as e:
            return {"ok": False, "fehler": f"{type(e).__name__}: {e}"[:200]}

    def a_anschauen(self, d): return self.starten("anschauen")
    def a_einrichten(self, d): return self.starten("einrichten")
    def a_beenden(self, d): return self.beenden()

    def a_kalib_speichern(self, d):
        a, f = self._befehl({"t": "werkstatt", "op": "lage_kalib_speichern"})
        if f: return {"ok": False, "fehler": f}
        self._kopie_schreiben(a.get("werte"), (self.lage or {}).get("achsen"))
        self._melden("Kalibrierung gespeichert (Pi und Kopie auf dem Jetson)")
        return {"ok": True}

    def a_kalib_zurueck(self, d):
        k = self.kopie()
        if not k: return {"ok": False, "fehler": "Auf dem Jetson liegt noch keine Kalibrierung."}
        a, f = self._befehl({"t": "werkstatt", "op": "lage_kalib_laden", "werte": k["werte"]})
        if f: return {"ok": False, "fehler": f}
        self._melden(f"Kalibrierung vom {k.get('stand')} zurückgespielt")
        return {"ok": True}

    def a_messen(self, d):
        s = d.get("schritt")
        if s not in SCHRITTE: return {"ok": False, "fehler": "unbekannter Schritt"}
        if self.leitung is None or self.art != "einrichten": return {"ok": False, "fehler": "Erst „Einrichten“ starten (Servos stromlos)."}
        with self.sperre:
            self.messung.pop(s, None); self.vorschlag = None
            self.sammeln = {"schritt": s, "proben": []}
        return {"ok": True}

    def a_neu_messen(self, d):
        with self.sperre: self.messung, self.vorschlag, self.sammeln, self.neu = {}, None, None, True
        return {"ok": True}

    def a_null(self, d):
        """Auf 0 stellen: der Rumpf ist gerade, die jetzt gemessene Neigung gilt ab sofort als 0. {"aus": true} nimmt es zurück."""
        if self.leitung is None or self.art != "einrichten": return {"ok": False, "fehler": "Erst „Einrichten“ starten (Servos stromlos)."}
        if "null" not in (self.lage or {}): return {"ok": False, "fehler": "Das Rückenmark im Pi ist dafür zu alt. Bitte erst den Pi aktualisieren."}
        if d.get("aus") is True:
            _, f = self._befehl({"t": "werkstatt", "op": "lage_null", "aus": True})
            if not f: self._melden("Nullabgleich zurückgenommen")
            return {"ok": False, "fehler": f} if f else {"ok": True}
        with self.sperre: proben = self.null_proben = []
        ende = time.time() + 5.0
        while len(proben) < PROBEN and time.time() < ende: time.sleep(0.05)
        with self.sperre: self.null_proben = None
        if len(proben) < PROBEN: return {"ok": False, "fehler": "Der Sensor liefert gerade keine Werte. Bitte noch einmal versuchen."}
        acc, streu = mittel(proben)
        if streu > RUHIG_STD: return {"ok": False, "fehler": "Momo hat gewackelt. Bitte still stehen lassen und noch einmal drücken."}
        _, f = self._befehl({"t": "werkstatt", "op": "lage_null", "acc": [round(x, 4) for x in acc]})
        if f: return {"ok": False, "fehler": f}
        n = neigung(acc)
        self._melden(f"Auf 0 gestellt, ausgeglichen: vorn {n['vorn']}°, links {n['links']}°")
        return {"ok": True}

    def a_achsen_uebernehmen(self, d):
        v = self.vorschlag
        if not v or not v.get("ok"): return {"ok": False, "fehler": "Kein gültiger Vorschlag. Erst alle Lagen messen."}
        if v["stimmt"]: return {"ok": True, "hinweis": "Die Einbaulage stimmt schon, nichts zu ändern."}
        a, f = self._befehl({"t": "werkstatt", "op": "lage_achsen", "achsen": v["achsen"]})
        if f: return {"ok": False, "fehler": f}
        with self.sperre:
            for s in SCHRITTE: self.messung[s].update(acc=umrechnen(self.messung[s]["acc"], self.messung[s]["achsen"], v["achsen"]), achsen=list(v["achsen"]))
            self._auswerten()
        self._melden(f"Einbaulage übernommen: {a.get('achsen')}")
        return {"ok": True}


_W = []


def werkstatt():
    """Eine Werkstatt je Prozess (momo_blick.py meldet sie mit der gemeinsamen Leitung an)."""
    if not _W: raise RuntimeError("Leitung zum Rückenmark fehlt (Port nicht gefunden)")
    return _W[0]
