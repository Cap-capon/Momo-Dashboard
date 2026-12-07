#!/usr/bin/env python3
"""gelenke_werkstatt.py – Ablauf hinter der Dashboard-Seite „Gelenke einrichten“ (gelenke_seite.py).

Angelernt wird im Dashboard, das Studio
zeigt mit. Fassung 1 richtet die 14 Gelenke des Rückenmarks ein (Beine, Hals, Kopf) – genau die, die vor dem ersten „stehen“
eingerichtet sein müssen. Arme und Antennen folgen, sobald die Armsteuerung läuft (Antennen bis dahin: antennen.py --richtung).

Weg: Jetson → UART → Rückenmark (`{"t":"werkstatt",…}`, Protokoll 1.1.0 in 06_dev_handoff/05_Schnittstellen_Protokoll.md).
Die Servos hängen am Bus des Pi; der Jetson bewegt sie nie selbst. Während der Assistent offen ist, schickt er alle 0,3 s
`torque_off` (die Servos bleiben stromlos, außer dem einen Gelenk, das gerade langsam wackelt) und liest die Winkel mit 4 Hz (Temperatur alle 2 s).

Schritte je Gelenk (Datei-Eintrag wie gelenke.py): richtung (wackeln, Frage), null (Bezugshaltung, stromlos), grenzen (von Hand
bis zu den Anschlägen, stromlos, Dashboard schreibt Min/Max mit). Dann speichern: der Entwurf geht Gelenk für Gelenk an das
Rückenmark, das prüft und schreibt `momo_gelenke.json`; die Hauptfassung liegt auf dem Jetson (/opt/momo/momo_gelenke.json).
Der Entwurf überlebt einen Neustart (/opt/momo/momo_gelenke_entwurf.json).
"""
import copy
import json
import os
import sys
import threading
import time

HIER = os.path.dirname(os.path.abspath(__file__))
for _p in (HIER, os.path.join(HIER, "..", "rueckenmark")):
    if os.path.isfile(os.path.join(_p, "gelenke.py")) and _p not in sys.path: sys.path.insert(0, _p)
import gelenke as G                                  # noqa: E402

ORDNER = os.environ.get("MOMO_GELENKE_ORDNER", "/opt/momo")
# Spiegel fürs Studio (liest per SSH, /gelenke.json braucht eine Anmeldung): eine JSON-Zeile mit 4 Hz, solange der
# Assistent offen ist, atomar (tmp + rename), lesbar für alle, beim Schließen gelöscht. /run/momo legt systemd an
# (RuntimeDirectory=momo im Dienst momo).
LIVE = os.environ.get("MOMO_GELENKE_LIVE", "/run/momo/gelenke_live.json")
NAMEN = G.RUECKENMARK
# Gruppen für den Assistenten: Reihenfolge, Name, Bezugshaltung (stromlos von Hand, gilt als 0° je Gelenk)
GRUPPEN = [
    ("bein_r", "Rechtes Bein", ("right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle"),
     "Rechtes Bein ganz gerade nach unten, Fußspitze nach vorn, Fuß rechtwinklig zum Bein (wie ein „L“)."),
    ("bein_l", "Linkes Bein", ("left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle"),
     "Linkes Bein ganz gerade nach unten, Fußspitze nach vorn, Fuß rechtwinklig zum Bein (wie ein „L“)."),
    ("kopf", "Hals und Kopf", ("neck_pitch", "head_pitch", "head_yaw", "head_roll"),
     "Hals senkrecht, Kopf schaut gerade nach vorn, nicht geneigt und nicht gedreht."),
]
# Was ein Plus an diesem Gelenk bedeutet (Vorzeichen wie gesten.py / Protokoll: nicken + = oben, gieren und rollen + = links,
# Knie + = beugen; Hüfte nicken: Grundstellung der Runtime rechts +36°, links −36° = Oberschenkel nach vorn).
# None: Bedeutung nicht sicher bekannt, dann fragt der Assistent nur, ob sich das richtige Gelenk bewegt hat.
PLUS = {
    "right_knee": ("beugt sich", "streckt sich"), "left_knee": ("beugt sich", "streckt sich"),
    "right_hip_pitch": ("Oberschenkel geht nach vorn", "Oberschenkel geht nach hinten"),
    "left_hip_pitch": ("Oberschenkel geht nach hinten", "Oberschenkel geht nach vorn"),
    "neck_pitch": ("Hals kippt nach oben", "Hals kippt nach unten"), "head_pitch": ("Kopf schaut nach oben", "Kopf schaut nach unten"),
    "head_yaw": ("Kopf dreht nach links (von Momo aus)", "Kopf dreht nach rechts (von Momo aus)"),
    "head_roll": ("Kopf neigt nach links (von Momo aus)", "Kopf neigt nach rechts (von Momo aus)"),
}
WACKEL_GRAD = 6.0
# Stehpose: Grundstellung der Runtime v2 (HWI.init_pos), in Grad. Wird in die gemessenen Grenzen geholt.
STEHPOSE = {"left_hip_yaw": 0.11, "left_hip_roll": 3.04, "left_hip_pitch": -36.1, "left_knee": 78.38, "left_ankle": -44.92,
            "neck_pitch": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "head_roll": 0.0, "right_hip_yaw": -0.17,
            "right_hip_roll": -3.72, "right_hip_pitch": 36.38, "right_knee": 79.01, "right_ankle": -45.61}


class Leitung:
    """UART zum Rückenmark (JSON-Zeilen). Ein Faden liest, Antworten landen in einer Liste."""

    def __init__(self, port, baud=115200, geraet=None):
        if geraet is None:
            import serial
            geraet = serial.Serial(port, baud, timeout=0.05)
        self.g, self.puffer, self.sperre = geraet, b"", threading.Lock()

    def senden(self, m):
        with self.sperre: self.g.write((json.dumps(m, separators=(",", ":"), ensure_ascii=False) + "\n").encode())

    def lesen(self):
        try:
            d = self.g.read(4096)
        except Exception:
            return []
        self.puffer += d or b""
        aus = []
        while b"\n" in self.puffer:
            z, self.puffer = self.puffer.split(b"\n", 1)
            try:
                m = json.loads(z.decode("utf-8"))
                if isinstance(m, dict): aus.append(m)
            except Exception: pass
        if len(self.puffer) > 8192: self.puffer = b""
        return aus

    def schliessen(self):
        try: self.g.close()
        except Exception: pass


class Werkstatt:
    def __init__(self, port="/dev/ttyTHS1", ordner=ORDNER, leitung_fabrik=None, uhr=time.monotonic, live=LIVE):
        self.port, self.ordner, self.fabrik, self.uhr, self.live = port, ordner, leitung_fabrik, uhr, live
        self.live_fehler = False
        self.leitung, self.faden, self.laeuft = None, None, False
        self.sperre = threading.Lock()
        self.roh, self.roh_t, self.temp, self.rm_stand, self.rm_fehler, self.rm_t = {}, None, None, None, None, None
        self.letzte = {}                       # op → letzte Antwort des Rückenmarks
        self.meldungen = []                    # für die Seite: (zeit, text)
        self.messen = None                     # {"gelenk", "min", "max"} beim Grenzen-Messen (roh)
        self.wackel_vz = {}                    # Gelenk → Vorzeichen des letzten Wackelns (Rückenmark kann umdrehen)
        self.entwurf = self._entwurf_laden()

    # ------------------------------------------------------------------ Dateien

    def _pfad(self, name): return os.path.join(self.ordner, name)

    def _entwurf_laden(self):
        d = G.lesen(self._pfad("momo_gelenke_entwurf.json")) or G.lesen(self._pfad("momo_gelenke.json"))
        if d is None:
            d = G.leer()
            d["gelenke"] = {n: d["gelenke"][n] for n in NAMEN}
        d.setdefault("stehpose_grad", None)
        return d

    def _entwurf_sichern(self):
        try:
            os.makedirs(self.ordner, exist_ok=True)
            tmp = self._pfad("momo_gelenke_entwurf.json.tmp")
            with open(tmp, "w", encoding="utf-8") as f: json.dump(self.entwurf, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self._pfad("momo_gelenke_entwurf.json"))
        except OSError as e:
            self._melden(f"Entwurf nicht gespeichert: {e}")

    def _live_schreiben(self):
        if not self.live or not self.roh: return
        try:
            os.makedirs(os.path.dirname(self.live) or ".", exist_ok=True)
            zeile = json.dumps({"t": round(time.time(), 3), "gelenk": self.gelenk_grad()}, ensure_ascii=False) + "\n"
            tmp = self.live + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f: f.write(zeile)
            os.chmod(tmp, 0o644)
            os.replace(tmp, self.live)
            self.live_fehler = False
        except OSError as e:
            if not self.live_fehler: self._melden(f"Spiegel fürs Studio geht nicht ({self.live}): {e}")
            self.live_fehler = True

    def _live_loeschen(self):
        for p in (self.live, self.live + ".tmp") if self.live else ():
            try: os.remove(p)
            except OSError: pass

    def _melden(self, text):
        self.meldungen = (self.meldungen + [(time.strftime("%H:%M:%S"), text)])[-30:]

    # ------------------------------------------------------------------ Verbindung

    def starten(self):
        if self.laeuft: return {"ok": True}
        try:
            self.leitung = self.fabrik() if self.fabrik else Leitung(self.port)
        except Exception as e:
            return {"ok": False, "fehler": f"Leitung zum Rückenmark ({self.port}) geht nicht auf: {type(e).__name__}: {e}"[:200]}
        self.laeuft = True
        self.leitung.senden({"t": "cmd", "seq": 0, "mode": "torque_off"})
        self.leitung.senden({"t": "werkstatt", "op": "stand"})
        self.faden = threading.Thread(target=self._schleife, daemon=True); self.faden.start()
        self._melden("Verbunden mit dem Rückenmark, alle Servos stromlos")
        return {"ok": True}

    def beenden(self):
        if not self.laeuft: return {"ok": True}
        try: self.leitung.senden({"t": "werkstatt", "op": "stromlos"})
        except Exception: pass
        self.laeuft = False
        if self.faden: self.faden.join(timeout=1.0)
        self.leitung.schliessen(); self.leitung = None
        self._live_loeschen()
        self._melden("Assistent beendet, Servos stromlos")
        return {"ok": True}

    def _schleife(self):
        t_cmd = t_lesen = t_live = 0.0; seq = n_lesen = 1
        while self.laeuft:
            jetzt = self.uhr()
            try:
                if jetzt - t_cmd >= 0.3:
                    self.leitung.senden({"t": "cmd", "seq": seq, "mode": "torque_off"}); seq += 1; t_cmd = jetzt
                if jetzt - t_lesen >= 0.25:              # 4 Hz Winkel, alle 2 s mit Temperatur (Leitung 115200 Bd)
                    self.leitung.senden({"t": "werkstatt", "op": "lesen", "temp": n_lesen % 8 == 1}); t_lesen = jetzt; n_lesen += 1
                for m in self.leitung.lesen(): self._antwort(m)
                if jetzt - t_live >= 0.25 and self.roh_t:    # Spiegel fürs Studio, 4 Hz
                    self._live_schreiben(); t_live = jetzt
            except Exception as e:
                self._melden(f"Leitung: {type(e).__name__}"); time.sleep(0.2)
            time.sleep(0.02)

    def _antwort(self, m):
        if m.get("t") == "event" and m.get("name") in ("not_calibrated", "error", "fall", "not_upright"):
            self._melden(f"Rückenmark meldet {m.get('name')}: {m.get('grund') or m.get('text') or ''}".strip())
        if m.get("t") != "werkstatt": return
        op = m.get("op")
        with self.sperre:
            self.letzte[op] = dict(m, _t=time.time())
            if op == "lesen" and m.get("ok"):
                self.roh, self.roh_t = m.get("servo_grad") or {}, time.time()
                if m.get("temp"): self.temp = m["temp"]
                me = self.messen
                if me and me["gelenk"] in self.roh:
                    v = self.roh[me["gelenk"]]
                    me["min"] = v if me["min"] is None else min(me["min"], v)
                    me["max"] = v if me["max"] is None else max(me["max"], v)
            elif op == "stand":
                self.rm_stand, self.rm_fehler, self.rm_t = m.get("stand"), m.get("fehler"), time.time()
            elif op in ("wackeln", "anfahren") and m.get("fertig"):
                self._melden(f"{G.BAUPLAN[m['gelenk']][2]}: " + ("fertig" if m.get("ok") else f"abgebrochen – {m.get('grund')}"))
            elif not m.get("ok"):
                self._melden(f"Rückenmark: {op} ging nicht – {m.get('grund') or '; '.join(m.get('fehler') or [])}")

    def _warte(self, op, seit, sekunden=1.5):
        ende = time.time() + sekunden
        while time.time() < ende:
            with self.sperre:
                a = self.letzte.get(op)
            if a and a["_t"] >= seit: return a
            time.sleep(0.02)
        return None

    # ------------------------------------------------------------------ Lage für die Seite

    def gelenk_grad(self):
        """Gelenkwinkel nach Entwurf (Versatz und Richtung) aus den Rohwinkeln."""
        return {n: round(G.gelenk_aus_servo(n, v, self.entwurf), 1) for n, v in self.roh.items() if n in NAMEN}

    def zustand(self):
        with self.sperre:
            roh, temp, me = dict(self.roh), self.temp, copy.deepcopy(self.messen)
        g = self.entwurf["gelenke"]
        if me and me["min"] is not None:          # gemessener Bereich in Gelenkgrad (für den Balken)
            me["von"], me["bis"] = sorted(round(G.gelenk_aus_servo(me["gelenk"], v, self.entwurf), 1) for v in (me["min"], me["max"]))
        fehler = G.pruefen(self._datei(), NAMEN)
        gelenke = []
        for n in NAMEN:
            b, e = G.BAUPLAN[n], g[n]
            gelenke.append({"name": n, "titel": b[2], "bauplan": [b[3], b[4]], "grenze": e.get("grenze_grad"), "anschlag": e.get("anschlag_grad"),
                            "richtung": e.get("richtung"), "versatz": e.get("versatz_grad"), "geprueft": e.get("geprueft"),
                            "plus": PLUS.get(n), "hinweis": e.get("hinweis")})
        return {"verbunden": self.laeuft, "lage_alter_s": None if self.roh_t is None else round(time.time() - self.roh_t, 1),
                "roh": roh, "gelenk": self.gelenk_grad(), "temp": temp, "messen": me, "gelenke": gelenke,
                "gruppen": [{"id": i, "titel": t, "gelenke": list(ns), "haltung": h} for i, t, ns, h in GRUPPEN],
                "fehler": fehler, "fertig": not fehler, "rueckenmark": {"stand": self.rm_stand, "fehler": self.rm_fehler},
                "meldungen": self.meldungen[-8:], "wackel_grad": WACKEL_GRAD}

    def _datei(self):
        d = copy.deepcopy(self.entwurf)
        sp = {n: min(max(w, G.grenzen_grad(d, [n])[n][0]), G.grenzen_grad(d, [n])[n][1]) for n, w in STEHPOSE.items()}
        d["stehpose_grad"] = sp
        return d

    # ------------------------------------------------------------------ Aktionen der Seite

    def aktion(self, name, d):
        try:
            f = getattr(self, "a_" + name, None)
            if f is None: return {"ok": False, "fehler": f"unbekannte Aktion {name}"}
            return f(d or {})
        except Exception as e:
            return {"ok": False, "fehler": f"{type(e).__name__}: {e}"[:200]}

    def a_starten(self, d): return self.starten()
    def a_beenden(self, d): return self.beenden()

    def _gelenk(self, d):
        n = d.get("gelenk")
        if n not in NAMEN: raise ValueError(f"unbekanntes Gelenk {n}")
        return n

    def _bewegen(self, msg):
        if not self.laeuft: return {"ok": False, "fehler": "erst verbinden"}
        seit = time.time(); self.leitung.senden(msg)
        a = self._warte(msg["op"], seit)
        if a is None: return {"ok": False, "fehler": "Rückenmark antwortet nicht"}
        return {"ok": bool(a.get("ok")), "fehler": a.get("grund"), "dauer_s": a.get("dauer_s"), "grad": a.get("grad")}

    def a_wackeln(self, d):
        """Ein Gelenk langsam ein Stück in Plus-Richtung und zurück (Rohwinkel, unabhängig vom Entwurf)."""
        n = self._gelenk(d)
        r = self._bewegen({"t": "werkstatt", "op": "wackeln", "gelenk": n, "grad": WACKEL_GRAD, "tempo_grad_s": 8})
        # Das Rückenmark dreht in die Gegenrichtung, wenn das Gelenk am Ende seines Bereichs steht (nie überdrehen):
        # merken, damit die Antwort „in welche Richtung“ richtig ausgewertet wird.
        if r["ok"]: self.wackel_vz[n] = -1 if (r.get("grad") or WACKEL_GRAD) < 0 else 1
        return r

    def a_richtung(self, d):
        """Antwort auf die Frage nach dem Wackeln. bewegt: false = falsches Gelenk; plus: true/false = in welche Richtung."""
        n = self._gelenk(d); e = self.entwurf["gelenke"][n]
        if not d.get("bewegt"):
            e["geprueft"]["richtung"] = False; e["hinweis"] = "Falsches Gelenk bewegt: Servo-Kabel oder ID vertauscht (servo_ping.py)."
            self._entwurf_sichern(); return {"ok": False, "fehler": e["hinweis"]}
        r = 1 if PLUS.get(n) is None or d.get("plus", True) else -1
        r *= self.wackel_vz.pop(n, 1)                 # gewackelt wurde in Minus-Richtung: Beobachtung umdrehen
        e["richtung"], e["geprueft"]["richtung"], e["hinweis"] = r, True, None
        if r == -1: e["hinweis"] = "Dreht andersherum als im Bauplan: Servo verkehrt eingebaut. So kann Momo nicht stehen."
        self._entwurf_sichern()
        return {"ok": r == 1, "fehler": e["hinweis"]}

    def a_null(self, d):
        """Gruppe steht in der Bezugshaltung (stromlos, von Hand): Versatz je Gelenk aus den Rohwinkeln."""
        grp = next((g for g in GRUPPEN if g[0] == d.get("gruppe")), None)
        if grp is None: return {"ok": False, "fehler": "unbekannte Gruppe"}
        if self.roh_t is None or time.time() - self.roh_t > 1.0: return {"ok": False, "fehler": "keine frischen Winkel vom Rückenmark"}
        hinweise, ok = [], True
        for n in grp[2]:
            e = self.entwurf["gelenke"][n]
            if e.get("richtung") not in (1, -1): hinweise.append(f"{G.BAUPLAN[n][2]}: erst die Richtung prüfen"); ok = False; continue
            v, h = G.versatz_aus_messung(n, self.roh[n], e["richtung"], e.get("referenz_grad") or 0.0)
            if abs(v) > G.VERSATZ_MAX_GRAD: ok = False; e["geprueft"]["null"] = False
            else: e["versatz_grad"], e["geprueft"]["null"] = round(v, 2), True
            if h: hinweise.append(h)
            e["geprueft"]["grenzen"] = False          # Grenzen hängen am Versatz: neu messen
        self._entwurf_sichern()
        return {"ok": ok, "hinweise": hinweise}

    def a_messen_start(self, d):
        n = self._gelenk(d)
        with self.sperre: self.messen = {"gelenk": n, "min": None, "max": None}
        return {"ok": True}

    def a_messen_fertig(self, d):
        n = self._gelenk(d); e = self.entwurf["gelenke"][n]
        with self.sperre: me, self.messen = self.messen, None
        if not me or me["gelenk"] != n or me["min"] is None: return {"ok": False, "fehler": "nichts gemessen"}
        if not e["geprueft"].get("null"): return {"ok": False, "fehler": "erst die Nullstellung"}
        a, b = sorted((G.gelenk_aus_servo(n, me["min"], self.entwurf), G.gelenk_aus_servo(n, me["max"], self.entwurf)))
        if b - a < 10: return {"ok": False, "fehler": f"nur {b - a:.0f}° bewegt – bitte ganz bis zu beiden Anschlägen"}
        gr, h = G.grenze_aus_anschlag(n, a, b, self.entwurf.get("rand_grad", G.RAND_GRAD))
        e["anschlag_grad"], e["grenze_grad"] = [round(a, 1), round(b, 1)], gr
        e["geprueft"]["grenzen"] = gr[1] - gr[0] >= 5
        self._entwurf_sichern()
        return {"ok": e["geprueft"]["grenzen"], "grenze": gr, "anschlag": e["anschlag_grad"], "hinweise": h}

    def a_probefahrt(self, d):
        """Gelenk fährt langsam auf 80 % seines Bereichs (Seite unten/oben) und zurück."""
        n = self._gelenk(d); e = self.entwurf["gelenke"][n]
        if not all(e["geprueft"].get(s) for s in G.SCHRITTE): return {"ok": False, "fehler": "erst Richtung, Nullstellung und Grenzen"}
        lo, hi = G.grenzen_grad(self.entwurf, [n])[n]; mitte = (lo + hi) / 2
        ziel = mitte + 0.8 * ((hi if d.get("seite") == "oben" else lo) - mitte)
        self.leitung.senden({"t": "werkstatt", "op": "gelenk", "name": n, "werte": self._eintrag(n)})
        return self._bewegen({"t": "werkstatt", "op": "anfahren", "gelenk": n, "ziel_grad": round(ziel, 1), "tempo_grad_s": 10})

    def _eintrag(self, n):
        e = self.entwurf["gelenke"][n]
        return {k: e.get(k) for k in ("id", "richtung", "versatz_grad", "referenz_grad", "anschlag_grad", "grenze_grad", "geprueft")}

    def a_zuruecksetzen(self, d):
        n = d.get("gelenk")
        leer = G.leer()["gelenke"]
        for m in ([n] if n in NAMEN else NAMEN): self.entwurf["gelenke"][m] = leer[m]
        self._entwurf_sichern(); return {"ok": True}

    def a_speichern(self, d):
        datei = self._datei()
        f = G.pruefen(datei, NAMEN)
        if f: return {"ok": False, "fehler": "Noch nicht fertig", "liste": f[:8]}
        if not self.laeuft: return {"ok": False, "fehler": "erst verbinden"}
        for n in NAMEN: self.leitung.senden({"t": "werkstatt", "op": "gelenk", "name": n, "werte": self._eintrag(n)}); time.sleep(0.03)
        seit = time.time()
        self.leitung.senden({"t": "werkstatt", "op": "speichern", "stehpose_grad": datei["stehpose_grad"], "rand_grad": datei.get("rand_grad")})
        a = self._warte("speichern", seit, 3.0)
        if a is None or not a.get("ok"):
            return {"ok": False, "fehler": "Rückenmark hat nicht gespeichert", "liste": (a or {}).get("fehler") or [(a or {}).get("grund") or "keine Antwort"]}
        os.makedirs(self.ordner, exist_ok=True)
        G.speichern(self._pfad("momo_gelenke.json"), datei)
        self.leitung.senden({"t": "werkstatt", "op": "stand"})
        self._melden(f"Gespeichert: Rückenmark {a.get('stand')}, Jetson {self._pfad('momo_gelenke.json')}")
        return {"ok": True, "stand": a.get("stand")}


_W = []


def werkstatt():
    """Eine Werkstatt je Prozess (momo_blick.py). Port aus den Einstellungen (rueckenmark_uart), sonst /dev/ttyTHS1."""
    if not _W:
        port = "/dev/ttyTHS1"
        try:
            import einstellungen
            port = str(einstellungen.wert("rueckenmark_uart", port))
        except Exception: pass
        _W.append(Werkstatt(port))
    return _W[0]
