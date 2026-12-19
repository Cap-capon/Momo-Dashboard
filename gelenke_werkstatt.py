#!/usr/bin/env python3
"""gelenke_werkstatt.py – Ablauf hinter der Dashboard-Seite „Gelenke einrichten“ (gelenke_seite.py).

Angelernt wird im Dashboard, das Studio
Antennen an den Bussen des Jetson (gelenke_jetson.py).

Weg: Jetson → UART → Rückenmark (`{"t":"werkstatt",…}`, Protokoll 1.1.0 in 06_dev_handoff/05_Schnittstellen_Protokoll.md).
Die Bein-Servos hängen am Bus des Pi; der Jetson bewegt sie nie selbst. Während der Assistent offen ist, schickt er alle 0,3 s
`torque_off` (die Servos bleiben stromlos, außer dem einen Gelenk, das gerade langsam wackelt) und liest die Winkel mit 4 Hz (Temperatur alle 2 s).

Schritte je Gelenk (Datei-Eintrag wie gelenke.py): richtung (wackeln, Frage), null (Bezugshaltung, stromlos), grenzen (von Hand
bis zu den Anschlägen, stromlos, Dashboard schreibt Min/Max mit). Dann speichern: der Entwurf geht Gelenk für Gelenk an das
Rückenmark, das prüft und schreibt `momo_gelenke.json`; die Hauptfassung liegt auf dem Jetson (/opt/momo/momo_gelenke.json).
Der Entwurf überlebt einen Neustart (/opt/momo/momo_gelenke_entwurf.json).
"""
import copy
import json
import os
import re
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
ARME = tuple(f"arm_{s}_{i}" for s in "lr" for i in range(1, 6))
ANTENNEN = ("antenne_l", "antenne_r")
MITTE_SETZBAR = {"arme": "Arme", "antennen": "Antennen"}      # Bereiche, deren Mitte der Servo selbst speichert
# Was man sieht, wenn sich der Servo dreht (für die Grafik; je Seite gleich, darum ohne links und rechts)
SICHTBAR = {"hip_yaw": "dreht das ganze Bein, die Fußspitze zeigt nach innen oder außen", "hip_roll": "schwenkt das Bein zur Seite",
            "hip_pitch": "schwingt den Oberschenkel nach vorn und hinten", "knee": "beugt und streckt das Knie", "ankle": "kippt den Fuß, Spitze hoch oder runter",
            "neck_pitch": "kippt den ganzen Hals nach vorn und hinten", "head_pitch": "lässt den Kopf nicken", "head_yaw": "dreht den Kopf nach links und rechts",
            "head_roll": "neigt den Kopf zur Schulter", "1": "schwingt den ganzen Arm nach vorn und hinten", "2": "hebt den Arm zur Seite",
            "3": "beugt den Ellbogen, Unterarm hoch oder runter", "4": "dreht das Handgelenk nach links oder rechts", "5": "macht die Hand auf oder zu", "antenne": "kippt die Antenne nach außen und wieder hoch"}
NAMEN = G.RUECKENMARK + ARME + ANTENNEN
# Bereiche: Name → (Titel, Gelenke, Hinweis vor dem Öffnen, Satz nach dem Speichern)
BEREICHE = {
    "beine": ("Beine", G.BEINE, None, "Das Rückenmark hat die neuen Werte. Momo darf jetzt stehen, beim ersten Mal im Ständer."),
    "kopf": ("Hals und Kopf", G.HALS, "Der Kopf wird jetzt stromlos und kann nach vorn fallen. Halte ihn fest.",
             "Das gilt nach dem nächsten Neustart von Momo."),
    "arme": ("Arme", ARME, "Die Arme sind stromlos. Sie müssen frei hängen und dürfen nirgends anstoßen.", "Das gilt nach dem nächsten Neustart von Momo."),
    "antennen": ("Antennen", ANTENNEN, "Die Antennen werden jetzt stromlos und können zur Seite kippen. Es darf nichts im Weg sein.", "Das gilt sofort."),
}
# Gruppen für den Assistenten: Reihenfolge, Name, Bezugshaltung (stromlos von Hand, gilt als 0° je Gelenk)
GRUPPEN = [
    ("bein_r", "Rechtes Bein", ("right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle"),
     "Rechtes Bein ganz gerade nach unten, Fußspitze nach vorn, Fuß rechtwinklig zum Bein (wie ein „L“)."),
    ("bein_l", "Linkes Bein", ("left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle"),
     "Linkes Bein ganz gerade nach unten, Fußspitze nach vorn, Fuß rechtwinklig zum Bein (wie ein „L“)."),
    ("kopf", "Hals und Kopf", ("neck_pitch", "head_pitch", "head_yaw", "head_roll"),
     "Hals senkrecht, Kopf schaut gerade nach vorn, nicht geneigt und nicht gedreht."),
    ("arm_l", "Linker Arm", ARME[:5], "Linker Arm ganz gerade nach unten, dicht am Körper, Hand nach vorn, Greifer zu."),
    ("arm_r", "Rechter Arm", ARME[5:], "Rechter Arm ganz gerade nach unten, dicht am Körper, Hand nach vorn, Greifer zu."),
    ("antennen", "Antennen", ANTENNEN, "Beide Antennen gerade nach oben, genau senkrecht zum Kopf."),
]
# Die Mitte (0°) je Gelenk: in welcher Ansicht man sie erkennt (Bilder aus web/gen_mitte.py) und woran. Passt zur Bezugshaltung der Gruppe.
MITTE = {"hip_yaw": ("vorn", "Die Fußspitze zeigt genau nach vorn, weder nach innen noch nach außen."),
         "hip_roll": ("vorn", "Von vorn gesehen hängt das Bein senkrecht, weder zur Mitte noch nach außen gespreizt."),
         "hip_pitch": ("seite", "Von der Seite gesehen zeigt der Oberschenkel senkrecht nach unten, weder nach vorn noch nach hinten."),
         "knee": ("seite", "Das Knie ist ganz gestreckt: Oberschenkel und Unterschenkel bilden eine gerade Linie."),
         "ankle": ("seite", "Die Fußsohle steht rechtwinklig zum Unterschenkel, die Spitze weder hoch noch runter."),
         "neck_pitch": ("seite", "Der Hals steht senkrecht, weder nach vorn noch nach hinten gekippt."),
         "head_pitch": ("seite", "Das Gesicht schaut waagerecht nach vorn, weder nach oben noch nach unten."),
         "head_yaw": ("vorn", "Das Gesicht schaut genau nach vorn, weder nach links noch nach rechts gedreht."),
         "head_roll": ("vorn", "Der Kopf steht gerade, keine Seite hängt tiefer."),
         "1": ("seite", "Von der Seite gesehen hängt der Arm senkrecht nach unten, weder nach vorn noch nach hinten."),
         "2": ("vorn", "Von vorn gesehen hängt der Arm senkrecht nach unten, nicht zur Seite abgespreizt."),
         "3": ("seite", "Der Ellbogen ist gestreckt: Oberarm und Unterarm bilden eine gerade Linie."),
         "4": ("seite", "Von der Seite siehst du beide Finger des Greifers nebeneinander, einen vorn und einen hinten."),
         "5": ("seite", "Der Greifer ist zu, die Fingerspitzen berühren sich fast."),
         "antenne": ("vorn", "Von vorn gesehen steht die Antenne senkrecht nach oben, weder nach innen noch nach außen gekippt.")}
PLUS = {
    "left_hip_yaw": ("Fußspitze dreht nach außen", "Fußspitze dreht nach innen"), "right_hip_yaw": ("Fußspitze dreht nach innen", "Fußspitze dreht nach außen"),
    "left_hip_roll": ("Bein geht nach innen zur Mitte", "Bein geht nach außen"), "right_hip_roll": ("Bein geht nach außen", "Bein geht nach innen zur Mitte"),
    "left_hip_pitch": ("Oberschenkel geht nach vorn", "Oberschenkel geht nach hinten"), "right_hip_pitch": ("Oberschenkel geht nach hinten", "Oberschenkel geht nach vorn"),
    **{f"{s}_knee": ("Unterschenkel geht nach vorn", "Unterschenkel geht nach hinten") for s in ("left", "right")},
    **{f"{s}_ankle": ("Fußspitze geht hoch", "Fußspitze geht runter") for s in ("left", "right")},
    "neck_pitch": ("Hals kippt nach hinten", "Hals kippt nach vorn"), "head_pitch": ("Kopf schaut nach oben", "Kopf schaut nach unten"),
    "head_yaw": ("Kopf dreht nach links (von Momo aus)", "Kopf dreht nach rechts (von Momo aus)"),
    "head_roll": ("Kopf neigt nach links (von Momo aus)", "Kopf neigt nach rechts (von Momo aus)"),
    # Arme: Achsen aus momo.xml (Arm hängt; Minus an Schulter und Ellbogen = nach vorn, Schulter seitlich Plus = weg vom Körper)
    # Wörter nach Schulter hoch/runter, Handgelenk links/rechts, Hand auf/zu
    **{f"arm_{s}_1": ("Arm geht nach hinten", "Arm geht nach vorn hoch") for s in "lr"},
    **{f"arm_{s}_2": ("Arm geht seitlich hoch", "Arm geht runter zum Körper") for s in "lr"},
    **{f"arm_{s}_3": ("Unterarm geht runter nach hinten", "Unterarm geht hoch") for s in "lr"},
    "arm_l_4": ("Handgelenk dreht nach rechts (von Momo aus)", "Handgelenk dreht nach links (von Momo aus)"),
    "arm_r_4": ("Handgelenk dreht nach links (von Momo aus)", "Handgelenk dreht nach rechts (von Momo aus)"),
    **{f"arm_{s}_5": ("Hand geht zu", "Hand geht auf") for s in "lr"},
    **{n: ("Antenne geht nach außen runter", "Antenne geht nach innen hoch") for n in ANTENNEN},
}
# Knöpfe der Probefahrt: (Plus-Ende, Minus-Ende) in Worten wie PLUS
KURZ = {
    "left_hip_yaw": ("Fußspitze außen", "Fußspitze innen"), "right_hip_yaw": ("Fußspitze innen", "Fußspitze außen"),
    "left_hip_roll": ("Bein innen", "Bein außen"), "right_hip_roll": ("Bein außen", "Bein innen"),
    "left_hip_pitch": ("Oberschenkel vor", "Oberschenkel zurück"), "right_hip_pitch": ("Oberschenkel zurück", "Oberschenkel vor"),
    **{f"{s}_knee": ("Unterschenkel vor", "Unterschenkel zurück") for s in ("left", "right")},
    **{f"{s}_ankle": ("Fußspitze hoch", "Fußspitze runter") for s in ("left", "right")},
    "neck_pitch": ("Hals zurück", "Hals vor"), "head_pitch": ("Kopf hoch", "Kopf runter"),
    "head_yaw": ("Kopf nach links", "Kopf nach rechts"), "head_roll": ("Kopf links neigen", "Kopf rechts neigen"),
    **{f"arm_{s}_1": ("Arm hinten", "Arm vorn hoch") for s in "lr"},
    **{f"arm_{s}_2": ("Arm seitlich hoch", "Arm runter") for s in "lr"},
    **{f"arm_{s}_3": ("Unterarm runter", "Unterarm hoch") for s in "lr"},
    "arm_l_4": ("Handgelenk rechts", "Handgelenk links"), "arm_r_4": ("Handgelenk links", "Handgelenk rechts"),
    **{f"arm_{s}_5": ("Hand zu", "Hand auf") for s in "lr"},
    **{n: ("Antenne hängt", "Antenne hoch") for n in ANTENNEN},
}
MITTE_PROBE_GRAD, MITTE_SPRUNG_GRAD = 12.0, 90.0   # nach „Mitte setzen“: so weit von Hand vor und zurück, ohne dass der Winkel springt
MITTE_GRUND = "Erst den Arm von Hand vor und zurück schwenken, damit die neue Mitte geprüft ist."
PLUS_STAND = 2                               # 2: Beschriftung am Modell geprüft. Ältere Entwürfe rechnet _plus_umrechnen um
ANTENNE_FREI_GRAD = 20.0                     # Richtung noch unbekannt: Antenne steht erst so weit außen, damit das Wackeln die andere nicht trifft
ANTENNE_INNEN_GRAD = 10.0                    # Probefahrt nach innen: nicht weiter, die zweite Antenne steht stromlos daneben (antennen.SUMME_MIN)
ANTENNE_MAX_GRAD = 200.0                     # Antennen haben keinen Anschlag nach außen: mehr Weg heißt, sie wurde über unten herumgedreht
WACKEL_GRAD, WACKEL_KLEIN = 10.0, 6.0
# Stehpose: Grundstellung der Runtime v2 (HWI.init_pos), in Grad. Wird in die gemessenen Grenzen geholt.
STEHPOSE = {"left_hip_yaw": 0.11, "left_hip_roll": 3.04, "left_hip_pitch": -36.1, "left_knee": 78.38, "left_ankle": -44.92,
            "neck_pitch": 0.0, "head_pitch": 0.0, "head_yaw": 0.0, "head_roll": 0.0, "right_hip_yaw": -0.17,
            "right_hip_roll": -3.72, "right_hip_pitch": 36.38, "right_knee": 79.01, "right_ankle": -45.61}


def _art(n): return "antenne" if n in ANTENNEN else n.split("_")[-1] if n.startswith("arm_") else n.replace("left_", "").replace("right_", "")


ANDERSHERUM = "Dreht andersherum als im Bauplan. Das gleicht Momo aus, du musst nichts umbauen. Nach „4 Grenzen“ prüft die Seite, ob die Richtung zu den Anschlägen passt."
RICHTUNG_FALSCH = "Die Richtung passt nicht zu den Anschlägen. Bitte bei „2 Gelenke zuordnen“ noch einmal „Bewegen“ und genau hinschauen, wohin es zuerst geht."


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


def jetson_geraet(bereich):
    """Die laufende Steuerung am Jetson: hals.Hals, arme.Arme oder antennen.Antennen. None, wenn ihr Adapter beim Start nicht gefunden wurde."""
    m = sys.modules.get({"kopf": "hals", "arme": "arme", "antennen": "antennen"}[bereich])
    return getattr(m, "AKTIV", None)


class Werkstatt:
    def __init__(self, port="/dev/ttyTHS1", ordner=ORDNER, leitung_fabrik=None, uhr=time.monotonic, live=LIVE, geraet=jetson_geraet):
        self.port, self.ordner, self.fabrik, self.uhr, self.live = port, ordner, leitung_fabrik, uhr, live
        self.geraet, self.bereich, self.jetson, self.roh_jt = geraet, "beine", None, None
        self.gefahren = set()                  # Antennen, die seit dem letzten Messen einmal langsam ohne Klemmen gefahren sind
        self.live_fehler = False; self.weg, self.weg_n = {}, None      # beim Wackeln gemessener Weg je Gelenk
        self.leitung, self.faden, self.laeuft = None, None, False
        self.sperre = threading.Lock()
        self.roh, self.roh_t, self.temp, self.rm_stand, self.rm_fehler, self.rm_t = {}, None, None, None, None, None
        self.letzte = {}                       # op → letzte Antwort des Rückenmarks
        self.meldungen = []                    # für die Seite: (zeit, text)
        self.messen = None                     # {"gelenk", "min", "max"} beim Grenzen-Messen (roh)
        self.wackel_vz = {}                    # Gelenk → Vorzeichen des letzten Wackelns (Rückenmark kann umdrehen)
        self.entwurf = self._entwurf_laden()
        self.neustart_fuer = set()             # am Jetson gespeicherte Bereiche, die erst nach einem Neustart gelten
        self.da = {}                           # Gelenk → antwortet der Servo? (fehlt: noch nicht geprüft)
        self.mitte_ab = 0.0                    # gleich nach dem Setzen kann noch ein alter Winkel unterwegs sein
        self.mitte = {}                        # Gelenk → Schwenkprobe nach „Mitte setzen“ {"von", "bis", "letzt", "sprung"}
        self.gestartet, self.bus_grund = 0.0, {}       # Bereich → warum dort gerade gar nichts antwortet

    # ------------------------------------------------------------------ Dateien

    def _pfad(self, name): return os.path.join(self.ordner, name)

    def _aktiv(self, bereich):
        """Gilt, was eingemessen ist? Der Entwurf sichert sich selbst, aber erst „Speichern“ schreibt momo_gelenke.json. Tom
        Hals fertig eingemessen und als eingerichtet angezeigt, gelaufen ist er mit den alten Werten."""
        g = (G.lesen(self._pfad("momo_gelenke.json")) or {}).get("gelenke") or {}
        w = lambda e: [(e or {}).get(k) for k in ("richtung", "versatz_grad", "referenz_grad", "anschlag_grad", "grenze_grad", "geprueft")]
        return all(w(g.get(n)) == w(self.entwurf["gelenke"][n]) for n in BEREICHE[bereich][1])

    def _entwurf_laden(self):
        d = G.lesen(self._pfad("momo_gelenke_entwurf.json")) or G.lesen(self._pfad("momo_gelenke.json"))
        if d is None: d = dict(G.leer(), plus_stand=PLUS_STAND)
        leer = G.leer()["gelenke"]
        d["gelenke"] = {n: d["gelenke"].get(n) or leer[n] for n in NAMEN}      # ältere Entwürfe kennen die Arme noch nicht
        for e in d["gelenke"].values():
            if str(e.get("hinweis") or "").startswith("Falsches Gelenk bewegt"): e["hinweis"] = None
        for n in G.BEINE:                            # alter Hinweis „sitzt verkehrt herum“: seit 1.3.13 gleicht das Rückenmark es aus
            e = d["gelenke"][n]; passt = G.anschlag_passt(n, e.get("anschlag_grad"))
            if str(e.get("hinweis") or "").startswith("Dreht andersherum"): e["hinweis"] = {True: None, False: RICHTUNG_FALSCH, None: ANDERSHERUM}[passt]
        self._antennen_richtung(d)
        d.setdefault("stehpose_grad", None)
        if d.get("plus_stand", 1) < PLUS_STAND: self._plus_umrechnen(d)
        return d

    def _antennen_richtung(self, d):
        """Richtung der Antennen war schon vor dieser Seite bestätigt (antennen.py --richtung): übernehmen, nicht noch einmal fragen."""
        try:
            with open(self._pfad("antennen_richtung.json"), encoding="utf-8") as f: r = json.load(f)
            werte = {n: r.get(n[-1]) for n in ANTENNEN}
        except (OSError, ValueError, AttributeError): return
        for n, w in werte.items():
            e = d["gelenke"][n]
            if w in (1, -1) and e.get("richtung") is None: e["richtung"] = w; e["geprueft"]["richtung"] = True

    @staticmethod
    def _plus_umrechnen(d):
        """Entwurf von vor dem Am Oberschenkel waren vorn und hinten vertauscht, die Antwort zählt also umgekehrt. Bei den
        übrigen Bein-Gelenken war die Frage nach der Richtung nicht eindeutig oder fehlte: neu fragen. Grenzen neu messen."""
        for n in G.BEINE:
            e = d["gelenke"][n]; r = e.get("richtung")
            neu = -r if n.endswith("hip_pitch") and r in (1, -1) else 1 if r in (1, -1) else r
            if r in (1, -1) and neu != r: e["versatz_grad"] = -float(e.get("versatz_grad") or 0.0)      # Bezug 0°: Versatz dreht mit
            e["richtung"], e["anschlag_grad"], e["geprueft"]["grenzen"] = neu, None, False
            if not n.endswith("hip_pitch"): e["geprueft"]["richtung"] = False
            e["hinweis"] = ANDERSHERUM if neu == -1 else None
        d["plus_stand"] = PLUS_STAND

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
        print(f"  Gelenke einrichten: {text}", flush=True)

    # ------------------------------------------------------------------ Verbindung

    def starten(self):
        if self.laeuft: return {"ok": True}
        try:
            self.leitung = self.fabrik() if self.fabrik else Leitung(self.port)
        except Exception as e:
            return {"ok": False, "fehler": f"Leitung zum Rückenmark ({self.port}) geht nicht auf: {type(e).__name__}: {e}"[:200]}
        self.laeuft, self.da, self.bus_grund, self.gestartet = True, {}, {}, time.time()
        self.roh, self.roh_t = {}, None
        self.leitung.senden({"t": "cmd", "seq": 0, "mode": "torque_off"})
        self.leitung.senden({"t": "werkstatt", "op": "stand"})
        self.faden = threading.Thread(target=self._schleife, daemon=True); self.faden.start()
        self._melden("Verbunden mit dem Rückenmark, alle Servos stromlos")
        return {"ok": True}

    def beenden(self):
        if not self.laeuft: return {"ok": True}
        self._jetson_zu(); self.bereich = "beine"
        try: self.leitung.senden({"t": "werkstatt", "op": "stromlos"})
        except Exception: pass
        self.laeuft = False
        if self.faden: self.faden.join(timeout=1.0)
        self.leitung.schliessen(); self.leitung = None
        self._live_loeschen()
        self._melden("Assistent beendet, Servos stromlos")
        return {"ok": True}

    def _schleife(self):
        t_cmd = t_lesen = t_live = t_j = 0.0; seq = n_lesen = 1; n_j = 0
        while self.laeuft:
            jetzt = self.uhr()
            try:
                if jetzt - t_cmd >= 0.3:
                    self.leitung.senden({"t": "cmd", "seq": seq, "mode": "torque_off"}); seq += 1; t_cmd = jetzt
                if jetzt - t_lesen >= 0.25:              # 4 Hz Winkel, alle 2 s mit Temperatur (Leitung 115200 Bd)
                    self.leitung.senden({"t": "werkstatt", "op": "lesen", "temp": n_lesen % 8 == 1}); t_lesen = jetzt; n_lesen += 1
                for m in self.leitung.lesen(): self._antwort(m)
                j = self.jetson
                if j and jetzt - t_j >= 0.25:
                    n_j += 1; t_j = jetzt; t = j.lesen(temp=n_j % 8 == 1)
                    if t: self.temp = dict(self.temp or {}, **t)
                    if n_j % 4 == 2:                 # einmal je Sekunde: von Hand drehen geht nur, wenn wirklich alle stromlos sind
                        for n, text in j.wache(): self._melden(f"{G.BAUPLAN[n][2]}: hatte wieder Kraft, {text}")
                    self._mitte_fertig()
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
                neu = m.get("servo_grad") or {}
                self.roh, self.roh_t = {n: v for n, v in self.roh.items() if n not in G.BEINE}, time.time()
                if m.get("temp"): self.temp = dict(self.temp or {}, **m["temp"])
                self._winkel(neu); self.bus_grund.pop("beine", None)
                stumm = [n for n in m.get("stumm") or [] if n in G.BEINE]
                for n in stumm:
                    if self.da.get(n) is not False: self._melden(f"{G.BAUPLAN[n][2]} (Nummer {G.BAUPLAN[n][0]}) antwortet nicht")
                self.da.update({n: True for n in neu if n in G.BEINE}); self.da.update({n: False for n in stumm})
            elif op == "lesen":
                if "beine" not in self.bus_grund: self._melden(f"Beine: {m.get('grund')}")
                self.bus_grund["beine"] = m.get("grund") or "unbekannter Fehler"
            elif op == "stand":
                self.rm_stand, self.rm_fehler, self.rm_t = m.get("stand"), m.get("fehler"), time.time()
            elif op in ("wackeln", "anfahren") and m.get("fertig"):
                self._fertig(m["gelenk"], m.get("ok"), m.get("grund"))
            elif not m.get("ok"):
                self._melden(f"Rückenmark: {op} ging nicht – {m.get('grund') or '; '.join(m.get('fehler') or [])}")

    def _winkel(self, neu):
        """Neue Rohwinkel (Servo-Grad) übernehmen, Weg beim Wackeln und Anschläge mitschreiben. Nur unter self.sperre."""
        self.roh = dict(self.roh, **neu)
        for n, v in neu.items():
            if not self.entwurf["gelenke"][n].get("mitte_offen") or time.time() < self.mitte_ab: continue
            p = self.mitte.setdefault(n, {"von": v, "bis": v, "letzt": v, "sprung": False})
            if abs(v - p["letzt"]) > MITTE_SPRUNG_GRAD: p["sprung"] = True
            p["von"], p["bis"], p["letzt"] = min(p["von"], v), max(p["bis"], v), v
        wg, me = self.weg.get(self.weg_n), self.messen
        for n, ziel in ((self.weg_n, wg), ((me or {}).get("gelenk"), me)):
            if ziel is None or n not in neu: continue
            v = neu[n]
            ziel["min"], ziel["max"] = (v, v) if ziel["min"] is None else (min(ziel["min"], v), max(ziel["max"], v))

    def _mitte_stand(self, n):
        """Arm-Servo, dessen Mitte nicht passt: „setzen“, danach „probe“. Sonst None. Antennen: nur über „alle auf 0“ (a_mitte_alle)."""
        if not n.startswith("arm_") or self.da.get(n) is False: return None
        if self.entwurf["gelenke"][n].get("mitte_offen"):
            p = self.mitte.get(n) or {}
            return {"stand": "probe", "von": p.get("von", 0.0), "bis": p.get("bis", 0.0), "sprung": p.get("sprung", False), "soll": MITTE_PROBE_GRAD}
        v, (lo, hi) = self.roh.get(n), G.MODELL_GRAD[n]
        if v is None: return None
        e = self.entwurf["gelenke"][n]
        g = (e.get("richtung") or G.richtung_vermutet(n, v, self.entwurf)) * v - float(e.get("versatz_grad") or 0.0)
        return {"stand": "setzen"} if not lo - 20 <= g <= hi + 20 else None      # so weit kommt der Arm nicht: die Mitte im Servo ist verdreht

    def _mitte_fertig(self):
        for n, p in list(self.mitte.items()):
            if p["sprung"] or p["von"] > -MITTE_PROBE_GRAD or p["bis"] < MITTE_PROBE_GRAD: continue
            self.mitte.pop(n); self.entwurf["gelenke"][n].pop("mitte_offen", None); self._entwurf_sichern()
            self._melden(f"{G.BAUPLAN[n][2]}: neue Mitte geprüft")

    def a_mitte(self, d):
        """Arm hängt gerade, Tom drückt den Knopf: Diese Stellung wird die Mitte im Servo. Nichts bewegt sich."""
        n = self._gelenk(d)
        if not n.startswith("arm_"): return {"ok": False, "fehler": "Die Mitte lässt sich nur bei den Armen setzen."}
        if not self.jetson or n not in self.jetson.ids: return {"ok": False, "fehler": "erst den Bereich öffnen"}
        st = self._mitte_stand(n)
        if st is None: return {"ok": False, "fehler": "Die Mitte passt schon."}
        fest = ((G.lesen(self._pfad("momo_gelenke.json")) or {}).get("gelenke") or {}).get(n) or {}
        if (fest.get("geprueft") or {}).get("null"): return {"ok": False, "fehler": "Dieses Gelenk ist schon eingerichtet und gespeichert. Die Mitte bleibt."}
        grund = self.jetson.mitte(n)
        if grund: self._melden(f"{G.BAUPLAN[n][2]}: Mitte nicht gesetzt – {grund}"); return {"ok": False, "fehler": grund}
        e = self.entwurf["gelenke"][n]
        with self.sperre:
            self.mitte_ab = time.time() + 0.7
            self.mitte.pop(n, None); self.roh = {k: v for k, v in self.roh.items() if k != n}
            e["versatz_grad"], e["mitte_offen"] = 0.0, True
            e["geprueft"].update({"null": False, "grenzen": False})
        self._entwurf_sichern(); self._melden(f"{G.BAUPLAN[n][2]}: Mitte gesetzt")
        return {"ok": True}

    def a_tauschen(self, d):
        """Arm links und rechts vertauscht: Nummern des Gelenks und seines Gegenstücks auf der anderen Seite tauschen. Nichts bewegt sich."""
        n = self._gelenk(d)
        if not re.fullmatch(r"arm_[lr]_[1-5]", n): return {"ok": False, "fehler": "Tauschen geht nur bei den Armen."}
        if not self.jetson or n not in self.jetson.ids: return {"ok": False, "fehler": "erst den Bereich öffnen"}
        m = n.replace("_l_", "_X_").replace("_r_", "_l_").replace("_X_", "_r_")
        fest = ((G.lesen(self._pfad("momo_gelenke.json")) or {}).get("gelenke") or {})
        if any(((fest.get(x) or {}).get("geprueft") or {}).get("null") for x in (n, m)):
            return {"ok": False, "fehler": "Eines der beiden Gelenke ist schon gespeichert. Tauschen nur vor dem Speichern."}
        grund = self.jetson.tauschen(n, m)
        if grund: self._melden(f"Nummern {G.BAUPLAN[n][0]} und {G.BAUPLAN[m][0]}: nicht getauscht – {grund}"); return {"ok": False, "fehler": grund}
        with self.sperre:
            for x in (n, m):
                e = self.entwurf["gelenke"][x]
                e.update({"richtung": None, "versatz_grad": 0.0, "anschlag_grad": None, "hinweis": None})
                e.pop("mitte_offen", None); e["geprueft"] = {"richtung": False, "null": False, "grenzen": False}
                self.mitte.pop(x, None); self.wackel_vz.pop(x, None)
            self.roh = {k: v for k, v in self.roh.items() if k not in (n, m)}
        self._entwurf_sichern(); self._melden(f"Nummern {G.BAUPLAN[n][0]} und {G.BAUPLAN[m][0]} getauscht, beide Gelenke noch einmal zuordnen")
        return {"ok": True}

    def _winkel_jetson(self, neu):
        with self.sperre:
            if neu: self._winkel(neu); self.roh_jt = time.time()

    def _fertig(self, n, ok, grund, op=None):
        if n is None: return self._melden("Antennen im Gesten-Tempo: " + (grund if ok else f"abgebrochen – {grund}"))
        if ok and op == "anfahren": self.gefahren.add(n)
        self.weg_n = None                                               # ab jetzt dreht nur noch der Mensch
        self._melden(f"{G.BAUPLAN[n][2]}: " + ("fertig" if ok else f"abgebrochen – {grund}"))

    def _jetson_zu(self):
        j, self.jetson = self.jetson, None
        if j is not None:
            try: j.schliessen()
            except Exception as e: self._melden(f"Bus am Jetson: {type(e).__name__}: {e}"[:120])

    def a_bereich(self, d):
        """Beine, Hals und Kopf, Arme oder Antennen: Nur der gewählte Bereich ist offen."""
        b = d.get("bereich")
        if b not in BEREICHE: return {"ok": False, "fehler": "unbekannter Bereich"}
        if not self.laeuft: return {"ok": False, "fehler": "erst scharf schalten"}
        if b == self.bereich and (b == "beine" or self.jetson): return {"ok": True}
        with self.sperre: self.messen = None
        self._jetson_zu(); self.bereich = b
        if b == "beine": return {"ok": True}
        g = self.geraet(b)
        if g is None: return {"ok": False, "fehler": f"{BEREICHE[b][0]}: Adapter nicht gefunden. Kabel prüfen und Momo neu starten."}
        from gelenke_jetson import JetsonGelenke
        with self.sperre: self.roh = {n: v for n, v in self.roh.items() if n in G.BEINE}; self.roh_jt = None
        self.jetson = JetsonGelenke(g, BEREICHE[b][1], self._winkel_jetson, self._fertig)
        self.da.update({n: n in self.jetson.da for n in BEREICHE[b][1]}); self.bus_grund.pop(b, None)
        stumm = [G.BAUPLAN[n][2] for n in BEREICHE[b][1] if n not in self.jetson.da]
        self._melden(f"{BEREICHE[b][0]}: stromlos, " + (f"antworten nicht: {', '.join(stumm)}" if stumm else "alle Servos antworten"))
        return {"ok": True}

    def suchen(self):
        """Welche Servos antworten? Hals, Kopf, Arme und Antennen fragt der Jetson selbst (nur Ping, nichts bewegt sich), die Beine meldet das Rückenmark."""
        for b in ("kopf", "arme", "antennen"):
            titel, namen = BEREICHE[b][:2]; g = self.geraet(b)
            if g is None: self.bus_grund[b] = "Adapter nicht gefunden"; self._melden(f"{titel}: Adapter nicht gefunden"); continue
            da = {}
            for n in namen:
                with g.bl: da[n] = bool(g.bus.ping(G.BAUPLAN[n][0]) or g.bus.ping(G.BAUPLAN[n][0]))
            with self.sperre: self.da.update(da); self.bus_grund.pop(b, None)
            if b == self.bereich and self.jetson: self.jetson.da = [n for n in namen if da[n]]
            stumm = [n for n in namen if not da[n]]
            self._melden(f"{titel}: {len(namen) - len(stumm)} von {len(namen)} Servos antworten" + (f", stumm: {', '.join(str(G.BAUPLAN[n][0]) for n in stumm)}" if stumm else ""))
            if stumm:
                with g.bl: neu = g.bus.ping(1)
                if neu: self._melden(f"{titel}: Es antwortet ein Servo mit der Werksnummer 1. Dort wurde die Nummer noch nicht vergeben.")

    def _beine_grund(self):
        """Warum die Bein-Servos nicht zu sehen sind, in einem Satz. None, wenn Winkel kommen."""
        if not self.laeuft or (self.roh_t and time.time() - self.roh_t < 3.0 and any(self.da.get(n) for n in G.BEINE)): return None
        if "beine" in self.bus_grund: return f"Das Rückenmark erreicht die Bein-Servos nicht ({self.bus_grund['beine']}). Haben die Servos Strom, und steckt das USB-Kabel am Pi?"
        if all(self.da.get(n) is False for n in G.BEINE): return "Kein Bein-Servo antwortet. Haben die Servos Strom? Not-Aus-Brücke, Netzteil und das USB-Kabel vom Servo-Adapter zum Pi prüfen."
        if time.time() - self.gestartet < 4.0: return None
        if self.rm_t is None or self.rm_t < self.gestartet: return "Das Rückenmark (Pi) antwortet nicht. Ist der Pi an?"
        if self.roh_t and time.time() - self.roh_t < 3.0: return None      # es prüft gerade jeden Servo einzeln
        return "Das Rückenmark antwortet, kann die Bein-Servos aber nicht lesen. Mindestens einer antwortet nicht. Servo-Strom und Kabel prüfen."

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
        titel, namen, _, danach = BEREICHE[self.bereich]
        fehler, j = G.pruefen(self._datei(), namen), self.jetson
        t = self.roh_t if self.bereich == "beine" else self.roh_jt
        aktiv = {i: self._aktiv(i) for i in BEREICHE}; datei = self._datei()
        gelenke = []
        for n in namen:
            b, e = G.BAUPLAN[n], g[n]
            gelenke.append({"name": n, "titel": b[2], "bauplan": [b[3], b[4]], "grenze": e.get("grenze_grad"), "anschlag": e.get("anschlag_grad"),
                            "richtung": e.get("richtung"), "versatz": e.get("versatz_grad"), "geprueft": e.get("geprueft"),
                            "frei": self._frei(n), "mitte": self._mitte_stand(n), "null": dict(zip(("blick", "text"), MITTE[_art(n)])), "gruppe": next(x[0] for x in GRUPPEN if n in x[2]), "plus": PLUS.get(n), "kurz": KURZ.get(n, ("oben", "unten")), "hinweis": e.get("hinweis"), "stumm": self.da.get(n) is False or bool(j and n not in j.da)})
        alle = [{"name": n, "id": G.BAUPLAN[n][0], "titel": G.BAUPLAN[n][2], "bereich": i, "da": self.da.get(n),
                 "sichtbar": SICHTBAR[_art(n)],
                 "fertig": aktiv[i] and all((g[n].get("geprueft") or {}).get(s) for s in G.SCHRITTE)} for i, w in BEREICHE.items() for n in w[1]]
        gruende = [x for x in (self._beine_grund(), *(f"{BEREICHE[b][0]}: {t_}. Kabel prüfen und Momo neu starten." for b, t_ in self.bus_grund.items() if b != "beine")) if x]
        return {"verbunden": self.laeuft, "lage_alter_s": None if t is None else round(time.time() - t, 1), "bereich": self.bereich, "titel": titel, "danach": danach, "alle": alle, "gruende": gruende,
                "bereiche": [{"id": i, "titel": w[0], "warnung": w[2], "aktiv": aktiv[i], "tempo": i == "antennen" and self.bereich == i and bool(j) and not G.pruefen(datei, w[1]) and self.tempo_frei(), "speicherbar": not aktiv[i] and not G.pruefen(datei, w[1]), "neustart": i in self.neustart_fuer, "offen": len([n for n in w[1] if not all((g[n].get("geprueft") or {}).get(s) for s in G.SCHRITTE)]),
                              "anzahl": len(w[1])} for i, w in BEREICHE.items()],
                "roh": roh, "gelenk": self.gelenk_grad(), "temp": temp, "messen": me, "gelenke": gelenke,
                "gruppen": [{"id": i, "titel": t, "gelenke": list(ns), "haltung": h} for i, t, ns, h in GRUPPEN if ns[0] in namen],
                "fehler": fehler, "fertig": not fehler, "rueckenmark": {"stand": self.rm_stand, "fehler": self.rm_fehler},
                "meldungen": self.meldungen[-8:], "weg": {n: round(w["max"] - w["min"], 1) for n, w in list(self.weg.items()) if w["min"] is not None}, "wackel_grad": WACKEL_GRAD}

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

    def a_starten(self, d):
        """Schalter „Ich weiß, was ich tue“ an: verbinden und nachsehen, welche Servos da sind. Bewegt wird erst mit „Bewegen“."""
        war = self.laeuft; r = self.starten()
        if r["ok"] and not war: self.suchen()
        return r

    def a_beenden(self, d): return self.beenden()

    def a_suchen(self, d):
        if not self.laeuft: return {"ok": False, "fehler": "erst scharf schalten"}
        self.suchen(); return {"ok": True}

    def _gelenk(self, d):
        n = d.get("gelenk")
        if n not in NAMEN: raise ValueError(f"unbekanntes Gelenk {n}")
        return n

    def _bewegen(self, msg):
        if not self.laeuft: return {"ok": False, "fehler": "erst scharf schalten"}
        seit = time.time(); self.leitung.senden(msg)
        a = self._warte(msg["op"], seit)
        if a is None: return {"ok": False, "fehler": "Rückenmark antwortet nicht"}
        return {"ok": bool(a.get("ok")), "fehler": a.get("grund"), "dauer_s": a.get("dauer_s"), "grad": a.get("grad")}

    def _frei(self, n):
        """In welchem Bereich (Grad) das Gelenk stehen muss, damit „Bewegen“ geht: wie im Rückenmark, ohne Nullstellung 15° Abstand vom Ende."""
        e = self.entwurf["gelenke"][n]; lo, hi = G.MODELL_GRAD[n]
        rand = 0.0 if (e.get("geprueft") or {}).get("null") and e.get("richtung") in (1, -1) else G.UNGEEICHT_RAND_GRAD
        v = self.roh.get(n)
        if n in ANTENNEN and e.get("richtung") not in (1, -1):
            lo += ANTENNE_FREI_GRAD - rand + G.UNGEEICHT_RAND_GRAD
        if e.get("richtung") not in (1, -1) and v is not None and G.richtung_vermutet(n, v, self.entwurf) == -1:
            return [-(hi - rand), -(lo + rand)]           # Anzeige rechnet mit Richtung 1: Grün gespiegelt
        return [lo + rand, hi - rand]

    def a_mitte_alle(self, d):
        """Arme wie im Bild ausrichten, dann alle auf einmal auf 0 – wie die Beine. Nichts bewegt sich.
        Die Stellung im Bild ist die Nullstellung, darum gilt sie danach auch als geprüft. Antennen genauso."""
        if self.bereich not in MITTE_SETZBAR or not self.jetson: return {"ok": False, "fehler": "erst den Bereich Arme oder Antennen öffnen"}
        titel = MITTE_SETZBAR[self.bereich]
        fest = ((G.lesen(self._pfad("momo_gelenke.json")) or {}).get("gelenke") or {})
        namen = [n for n in self.jetson.ids if n in self.jetson.da and not ((fest.get(n) or {}).get("geprueft") or {}).get("null")]
        if not namen: return {"ok": False, "fehler": f"{titel}: kein Servo zum Setzen (alle gespeichert oder keiner antwortet)."}
        fehler = {}
        for n in namen:
            grund = self.jetson.mitte(n)
            if grund: fehler[G.BAUPLAN[n][2]] = grund; continue
            e = self.entwurf["gelenke"][n]
            with self.sperre:
                self.mitte.pop(n, None); self.roh = {k: v for k, v in self.roh.items() if k != n}
                e.pop("mitte_offen", None); e.update({"versatz_grad": 0.0, "referenz_grad": 0.0, "anschlag_grad": None})
                e["geprueft"].update({"null": True, "grenzen": False})
        with self.sperre: self.mitte_ab = time.time() + 0.7
        self._entwurf_sichern()
        self._melden(f"{titel}: {len(namen) - len(fehler)} von {len(namen)} auf 0 gesetzt" + (f", nicht: {', '.join(fehler)}" if fehler else ""))
        return {"ok": not fehler, "fehler": "; ".join(f"{k}: {v}" for k, v in fehler.items()) or None}

    def a_wackeln(self, d):
        """Ein Gelenk langsam ein Stück in Plus-Richtung und zurück (Rohwinkel, unabhängig vom Entwurf)."""
        n = self._gelenk(d)
        if self.da.get(n) is False and n in G.BEINE: return {"ok": False, "fehler": f"Servo Nummer {G.BAUPLAN[n][0]} antwortet nicht. Strom und Kabel prüfen."}
        if n in ANTENNEN and not self.entwurf["gelenke"][n]["geprueft"].get("null"):      # ohne Mitte ist nicht bekannt, wo innen die andere Antenne steht
            return {"ok": False, "fehler": "Erst beide Antennen senkrecht stellen und „Alle Antennen auf 0 setzen“ drücken."}
        if self._mitte_stand(n): return {"ok": False, "fehler": MITTE_GRUND if self.entwurf["gelenke"][n].get("mitte_offen") else "Erst die Mitte setzen."}
        r_ = self.entwurf["gelenke"][n].get("richtung")
        if n in ANTENNEN and r_ not in (1, -1) and abs(self.roh.get(n) or 0.0) < ANTENNE_FREI_GRAD:
            return {"ok": False, "fehler": "Die Antenne erst von Hand ein Stück nach außen kippen, etwa halb herunter."}
        vz = r_ if n in ANTENNEN and r_ in (1, -1) else 1                    # Antennen immer zuerst nach außen
        with self.sperre:
            vorher, alt = self.weg_n, self.weg.get(n)
            self.weg[n] = {"min": self.roh.get(n), "max": self.roh.get(n)}; self.weg_n = n
        for grad in (WACKEL_GRAD, WACKEL_KLEIN):
            if n not in G.BEINE:
                r = self.jetson.wackeln(n, self.entwurf, vz * grad, 8) if self.jetson and n in self.jetson.ids else {"ok": False, "fehler": "erst den Bereich öffnen"}
            else: r = self._bewegen({"t": "werkstatt", "op": "wackeln", "gelenk": n, "grad": grad, "tempo_grad_s": 8})
            if r["ok"] or "Ende seines Bereichs" not in (r["fehler"] or ""): break
        # Das Rückenmark dreht in die Gegenrichtung, wenn das Gelenk am Ende seines Bereichs steht (nie überdrehen):
        # merken, damit die Antwort „in welche Richtung“ richtig ausgewertet wird.
        if r["ok"]: self.wackel_vz[n] = -1 if (r.get("grad") or WACKEL_GRAD) < 0 else 1
        else:                                          # abgelehnt: das Gelenk, das sich gerade bewegt, weiter mitmessen
            with self.sperre:
                if self.weg_n == n: self.weg_n = vorher
                if alt: self.weg[n] = alt
                else: self.weg.pop(n, None)
            if "Ende seines Bereichs" in (r.get("fehler") or "") and self.roh.get(n) is not None:
                g0, (lo, hi) = G.gelenk_aus_servo(n, self.roh[n], self.entwurf), self._frei(n)
                r = dict(r, fehler=f"{G.BAUPLAN[n][2]} steht bei {g0:.0f}°. Bewegen geht nur zwischen {lo:.0f}° und {hi:.0f}°, bitte von Hand zur Mitte drehen.")
                self._melden(f"Nummer {G.BAUPLAN[n][0]}: {r['fehler']}")
        return r

    def _nicht_bewegt(self, n):
        """Hinweis nach „Nein, ein anderes / nichts“: was das Gelenk wirklich gemacht hat (gemessen beim Wackeln)."""
        w = (self.weg.get(n) or {}); weg = None if w.get("min") is None else w["max"] - w["min"]
        if weg is None: return "Nicht gemessen, ob sich das Gelenk bewegt hat. Bitte noch einmal auf „Bewegen“ drücken."
        if weg >= 1.5: return (f"Gemessen: Dieses Gelenk hat sich um {weg:.0f}° bewegt. Schau noch einmal genau hin, die Bewegung ist klein. "
                               "Bewegt sich sichtbar ein anderes, sind Servo-Nummern oder Kabel vertauscht.")
        return "Gemessen: Dieses Gelenk hat sich nicht bewegt. Dreh es von Hand ein Stück zur Mitte und versuch es noch einmal."

    def a_richtung(self, d):
        """Antwort auf die Frage nach dem Wackeln. bewegt: false = falsches Gelenk; plus: true/false = in welche Richtung."""
        n = self._gelenk(d); e = self.entwurf["gelenke"][n]
        if not d.get("bewegt"):
            e["geprueft"]["richtung"] = False; e["hinweis"] = self._nicht_bewegt(n)
            self._entwurf_sichern(); return {"ok": False, "fehler": e["hinweis"]}
        r = 1 if PLUS.get(n) is None or d.get("plus", True) else -1
        r *= self.wackel_vz.pop(n, 1)                 # gewackelt wurde in Minus-Richtung: Beobachtung umdrehen
        if e["geprueft"].get("null") and e.get("richtung") in (1, -1) and r != e["richtung"]:      # Nullstellung bleibt, ihr Vorzeichen dreht mit
            ref, alt = float(e.get("referenz_grad") or 0.0), e.get("anschlag_grad")
            e["versatz_grad"] = round(-float(e.get("versatz_grad") or 0.0) - 2 * ref, 2)
            if alt and e["geprueft"].get("grenzen"):      # gemessene Anschläge drehen mit, nicht neu messen
                e["anschlag_grad"] = [round(2 * ref - alt[1], 1), round(2 * ref - alt[0], 1)]
                e["grenze_grad"], _ = G.grenze_aus_anschlag(n, *e["anschlag_grad"], self.entwurf.get("rand_grad", G.RAND_GRAD))
                e["geprueft"]["grenzen"] = e["grenze_grad"][1] - e["grenze_grad"][0] >= 5
            else: e["anschlag_grad"], e["geprueft"]["grenzen"] = None, False
        e["richtung"], e["geprueft"]["richtung"], e["hinweis"] = r, True, None
        if G.anschlag_passt(n, e.get("anschlag_grad")) is False: e["hinweis"] = RICHTUNG_FALSCH
        elif r == -1 and n in G.BEINE and not G.anschlag_passt(n, e.get("anschlag_grad")): e["hinweis"] = ANDERSHERUM
        self._entwurf_sichern()
        return {"ok": e["hinweis"] != RICHTUNG_FALSCH, "fehler": e["hinweis"]}

    def a_null(self, d):
        """Gruppe steht in der Bezugshaltung (stromlos, von Hand): Versatz je Gelenk aus den Rohwinkeln."""
        grp = next((g for g in GRUPPEN if g[0] == d.get("gruppe")), None)
        if grp is None: return {"ok": False, "fehler": "unbekannte Gruppe"}
        t = self.roh_t if grp[2][0] in G.BEINE else self.roh_jt
        if t is None or time.time() - t > 1.0: return {"ok": False, "fehler": "keine frischen Winkel von den Servos"}
        hinweise, ok = [], True
        for n in grp[2]:
            e = self.entwurf["gelenke"][n]
            if e.get("richtung") not in (1, -1): hinweise.append(f"{G.BAUPLAN[n][2]}: erst die Richtung prüfen"); ok = False; continue
            if e.get("mitte_offen"): hinweise.append(f"{G.BAUPLAN[n][2]}: {MITTE_GRUND}"); ok = False; continue
            if n not in self.roh: hinweise.append(f"{G.BAUPLAN[n][2]}: Servo antwortet nicht"); ok = False; continue
            v, h = G.versatz_aus_messung(n, self.roh[n], e["richtung"], e.get("referenz_grad") or 0.0)
            alt_v, alt = float(e.get("versatz_grad") or 0.0), e.get("anschlag_grad")
            if abs(v) > G.VERSATZ_MAX_GRAD: ok = False; e["geprueft"]["null"] = False; e["geprueft"]["grenzen"] = False
            else:
                e["versatz_grad"], e["geprueft"]["null"] = round(v, 2), True
                if alt and e["geprueft"].get("grenzen"):      # gemessene Anschläge rechnen um, nicht löschen
                    d_ = round(v, 2) - alt_v
                    e["anschlag_grad"] = [round(alt[0] - d_, 1), round(alt[1] - d_, 1)]
                    e["grenze_grad"], _ = G.grenze_aus_anschlag(n, *e["anschlag_grad"], self.entwurf.get("rand_grad", G.RAND_GRAD))
                    e["geprueft"]["grenzen"] = e["grenze_grad"][1] - e["grenze_grad"][0] >= 5
                else: e["geprueft"]["grenzen"] = False
            if h: hinweise.append(h)
        self._entwurf_sichern()
        return {"ok": ok, "hinweise": hinweise}

    def a_messen_start(self, d):
        n = self._gelenk(d)
        if n not in G.BEINE and self.jetson and n in self.jetson.ids:      # Antenne war beim Messen fest
            grund, vorher = self.jetson.stromlos(n)
            if grund: self._melden(f"{G.BAUPLAN[n][2]}: {grund}"); return {"ok": False, "fehler": grund}
            self._melden(f"{G.BAUPLAN[n][2]}: " + ("stromlos, geprüft" if vorher == 0 else f"war noch unter Kraft (Wert {vorher}), jetzt stromlos, geprüft"))
        self.gefahren.discard(n)                       # neue Grenzen: erst wieder langsam fahren
        with self.sperre: self.messen = {"gelenk": n, "min": None, "max": None}
        return {"ok": True}

    def a_messen_fertig(self, d):
        n = self._gelenk(d); e = self.entwurf["gelenke"][n]
        with self.sperre: me, self.messen = self.messen, None
        if not me or me["gelenk"] != n or me["min"] is None: return {"ok": False, "fehler": "nichts gemessen"}
        if not e["geprueft"].get("null"): return {"ok": False, "fehler": "erst die Nullstellung"}
        a, b = sorted((G.gelenk_aus_servo(n, me["min"], self.entwurf), G.gelenk_aus_servo(n, me["max"], self.entwurf)))
        if b - a < 10: return {"ok": False, "fehler": f"nur {b - a:.0f}° bewegt – bitte ganz bis zu beiden Anschlägen"}
        if n in ANTENNEN and b - a > ANTENNE_MAX_GRAD: return {"ok": False, "fehler": f"{b - a:.0f}° gedreht, das ist zu weit. Die Antenne nur von innen bis ganz nach unten führen, nicht herumdrehen."}
        gr, h = G.grenze_aus_anschlag(n, a, b, self.entwurf.get("rand_grad", G.RAND_GRAD))
        if n in ANTENNEN: h = [x for x in h if "Klemmt" not in x]        # ohne Anschlag misst der Mensch, so weit er will: kein Zeichen für Klemmen
        e["anschlag_grad"], e["grenze_grad"] = [round(a, 1), round(b, 1)], gr
        e["geprueft"]["grenzen"] = gr[1] - gr[0] >= 5
        passt = G.anschlag_passt(n, e["anschlag_grad"])
        if passt is False: e["hinweis"] = RICHTUNG_FALSCH; h = [RICHTUNG_FALSCH] + h
        elif passt and e.get("hinweis") in (ANDERSHERUM, RICHTUNG_FALSCH): e["hinweis"] = None
        self._entwurf_sichern()
        return {"ok": e["geprueft"]["grenzen"] and passt is not False, "grenze": gr, "anschlag": e["anschlag_grad"], "hinweise": h}

    def a_probefahrt(self, d):
        """Gelenk fährt langsam auf 80 % seines Bereichs (Seite unten/oben) und zurück."""
        n = self._gelenk(d); e = self.entwurf["gelenke"][n]
        if not all(e["geprueft"].get(s) for s in G.SCHRITTE): return {"ok": False, "fehler": "erst Richtung, Nullstellung und Grenzen"}
        lo, hi = G.grenzen_grad(self.entwurf, [n])[n]; mitte = (lo + hi) / 2
        ziel = mitte + 0.8 * ((hi if d.get("seite") == "oben" else lo) - mitte)
        if n in ANTENNEN: ziel = max(ziel, ANTENNE_INNEN_GRAD)
        self.gefahren.discard(n)
        if n not in G.BEINE:
            return self.jetson.anfahren(n, self.entwurf, round(ziel, 1), 20 if n in ANTENNEN else 10) if self.jetson and n in self.jetson.ids else {"ok": False, "fehler": "erst den Bereich öffnen"}
        self.leitung.senden({"t": "werkstatt", "op": "gelenk", "name": n, "werte": self._eintrag(n)})
        return self._bewegen({"t": "werkstatt", "op": "anfahren", "gelenk": n, "ziel_grad": round(ziel, 1), "tempo_grad_s": 10})

    def a_gesten_tempo(self, d):
        """Antennen „müssen mit Gestiken real funktionieren, also schnell laufen, also auch im Test“. Erst nach einer
        langsamen Probefahrt je Antenne (Klemmen fällt dort ohne Schaden auf) oder wenn die Werte schon gespeichert sind."""
        if self.bereich != "antennen" or not self.jetson: return {"ok": False, "fehler": "erst den Bereich Antennen öffnen"}
        if G.pruefen(self._datei(), ANTENNEN): return {"ok": False, "fehler": "erst Richtung, Nullstellung und Grenzen für beide Antennen"}
        if not self.tempo_frei(): return {"ok": False, "fehler": "Erst jede Antenne einmal langsam fahren lassen."}
        self._entwurf_sichern()
        return self.jetson.gesten_tempo(self._pfad("momo_gelenke_entwurf.json"))

    def tempo_frei(self): return self._aktiv("antennen") or all(n in self.gefahren for n in ANTENNEN)

    def _eintrag(self, n):
        e = self.entwurf["gelenke"][n]
        return {k: e.get(k) for k in ("id", "richtung", "versatz_grad", "referenz_grad", "anschlag_grad", "grenze_grad", "geprueft")}

    def a_zuruecksetzen(self, d):
        n = d.get("gelenk")
        leer = G.leer()["gelenke"]
        for m in ([n] if n in NAMEN else BEREICHE[self.bereich][1]): self.entwurf["gelenke"][m] = leer[m]
        self._entwurf_sichern(); return {"ok": True}

    def a_speichern(self, d):
        bereich = d.get("bereich") or self.bereich
        if bereich not in BEREICHE: return {"ok": False, "fehler": "unbekannter Bereich"}
        datei, (titel, namen, _, danach) = self._datei(), BEREICHE[bereich]
        f = G.pruefen(datei, namen)
        if f: return {"ok": False, "fehler": "Noch nicht fertig", "liste": f[:8]}
        if bereich == "beine" and not self.laeuft: return {"ok": False, "fehler": "erst scharf schalten"}      # geht über das Rückenmark
        # Nur dieser Bereich kommt in die Datei, die anderen behalten, was zuletzt für sie gespeichert wurde.
        ziel = G.lesen(self._pfad("momo_gelenke.json")) or G.leer()
        ziel["gelenke"] = {**G.leer()["gelenke"], **(ziel.get("gelenke") or {}), **{n: copy.deepcopy(datei["gelenke"][n]) for n in namen}}
        ziel["plus_stand"] = PLUS_STAND
        ziel["stehpose_grad"], ziel["rand_grad"] = datei["stehpose_grad"], datei.get("rand_grad", G.RAND_GRAD)
        if bereich != "beine":
            os.makedirs(self.ordner, exist_ok=True)
            stand = G.speichern(self._pfad("momo_gelenke.json"), ziel)["stand"]
            if bereich == "antennen" and self._antennen_neu(): self.neustart_fuer.discard(bereich)
            else: self.neustart_fuer.add(bereich); danach = "Das gilt nach dem nächsten Neustart von Momo."
            self._melden(f"{titel} gespeichert: {self._pfad('momo_gelenke.json')}")
            return {"ok": True, "stand": stand, "danach": danach, "abgeschlossen": self._abschluss(ziel)}
        for n in namen: self.leitung.senden({"t": "werkstatt", "op": "gelenk", "name": n, "werte": self._eintrag(n)}); time.sleep(0.03)
        seit = time.time()
        self.leitung.senden({"t": "werkstatt", "op": "speichern", "stehpose_grad": datei["stehpose_grad"], "rand_grad": datei.get("rand_grad")})
        a = self._warte("speichern", seit, 3.0)
        if a is None or not a.get("ok"):
            return {"ok": False, "fehler": "Rückenmark hat nicht gespeichert", "liste": (a or {}).get("fehler") or [(a or {}).get("grund") or "keine Antwort"]}
        os.makedirs(self.ordner, exist_ok=True)
        G.speichern(self._pfad("momo_gelenke.json"), ziel)
        self.leitung.senden({"t": "werkstatt", "op": "stand"})
        self._melden(f"Gespeichert: Rückenmark {a.get('stand')}, Jetson {self._pfad('momo_gelenke.json')}")
        return {"ok": True, "stand": a.get("stand"), "abgeschlossen": self._abschluss(ziel)}

    def _antennen_neu(self):
        """Antennen lesen ihre Werte sofort neu, kein Neustart nötig. → False, wenn die Steuerung nicht läuft."""
        g = self.geraet("antennen")
        try: return bool(g is not None and g.gelenke_laden(self._pfad("momo_gelenke.json")))
        except Exception as e: self._melden(f"Antennen: {type(e).__name__}: {e}"[:120]); return False

    def _abschluss(self, ziel):
        """Ist nach dem Speichern jedes Gelenk aller Bereiche geprüft, ist die Einrichtung abgeschlossen und
        endet von selbst, sonst blieben die Beine stromlos, bis jemand oben „Servos scharf schalten“ ausstellt. Gespeichert ist sie
        in momo_gelenke.json und im Rückenmark, gilt also auch nach einem Neustart."""
        g = ziel.get("gelenke") or {}
        if not all(all(((g.get(n) or {}).get("geprueft") or {}).get(s) for s in G.SCHRITTE) for w in BEREICHE.values() for n in w[1]): return False
        self.beenden(); self._melden("Einrichtung abgeschlossen. Momo kann auf der Seite Bewegung eingeschaltet werden.")
        return True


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
