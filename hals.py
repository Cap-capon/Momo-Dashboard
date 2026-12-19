#!/usr/bin/env python3
"""hals.py – Hals und Kopf am Jetson: der Kopf folgt mit der Kamera dem Menschen.

Hals und Kopf (STS3215, IDs 30–33) hängen an einem eigenen
Bus-Adapter mit USB am Jetson, „kopf muss ja mit kamera personen folgen, macht also nur sinn wenn das am jetson passiert“.
Das Rückenmark (1.2.0, hals_am_jetson) stellt nur die Beine.

Winkel sind Gelenkgrad wie gelenke.py und gesten.py: 0 = Bauplan-Nullhaltung; nicken + = nach oben, gieren + = nach links
(von Momo aus). Servo = 2048 + richtung · (Gelenk + Versatz) · 4096/360 (gelenke.servo_aus_gelenk).
Ist Hals/Kopf in /opt/momo/momo_gelenke.json eingerichtet (Richtung, Nullstellung, Grenzen), gelten diese Werte. Sonst
Bauplan mit Richtung +1 und Versatz 0, aber nur der halbe Bereich (SICHER), weil der Versatz bis ±15° falsch sein kann.
Jede Stellung besteht die Kopplungsregeln wie rueckenmark.kopf_begrenzen / gesten.regelverstoesse.

Verhalten: „es muss immer so aussehen, als würde er die person ansehen mit der er spricht“.
  - Steht er: Der Kopf folgt dem Gesicht (sehen.py bleibt bei der Person, die er schon ansieht). Ohne Gesicht schaut er auf
    einen Menschen oder ein Tier in Kopfhöhe (Gegenstands-Erkennung): „große Personen oder Tiere Kopf nach oben“. Liegt das Ziel
    nicht in der Bildmitte, dreht der Kopf in kleinen Schritten dorthin (Totzone, höchstens TEMPO_GRAD_S). Ohne Ziel bleibt er
    VERLOREN_S stehen und fährt dann langsam in die Grundhaltung.
  - Läuft er: „er muss dort hinschauen, wo er hinläuft“ → Kopf gerade, beim Drehen etwas in die Drehrichtung (LAUF_BLICK).
    Den Laufzustand meldet `laeuft` (heute immer None: der Jetson schickt dem Rückenmark noch keine Laufbefehle).
  - Steht die Person seitlich hinter der Kopfgrenze oder hinter ihm: „muss er sich mit den Füßen drehen“. Der Kopf bleibt
    an der Grenze und `drehen_noetig()` sagt, wie weit der Körper sich drehen müsste. Drehen auf der Stelle braucht das
    Rückenmark mit Laufen; solange Laufen aus ist, dreht nur der Kopf. Wer ganz hinter ihm steht, ist nicht im Bild: die
    Richtung aus dem Ton gibt es noch nicht (richtung.py liefert am ReSpeaker Lite keine).
  - Nach oben geht es höchstens so weit, wie gesten.regelverstoesse erlaubt: Hals + Kopf nicken zusammen bis +20°.
  - Umschauen („er muss halt immer sehen wo er ist, da er noch keine anderen Sensoren hat und das auch
    menschlicher wirkt“): Ist UMSCHAUEN_NACH lang niemand zu sehen, schaut er sich ab und zu um – ein Blick zur Seite, mal
    etwas nach unten (Boden), mal etwas nach oben, hält kurz, dann der nächste oder zurück. Taucht ein Gesicht auf, folgt er
    sofort. Beim Laufen schaut er geradeaus und etwas nach unten (LAUF_NICK), damit er sieht, wohin er tritt. Im Schlaf
    (folgen_an() falsch) steht der Kopf gerade und still.

Aufruf auf dem Jetson (Momo vorher anhalten: sudo systemctl stop momo):
  python3 hals.py                 Adapter suchen, Stellung lesen
  python3 hals.py --mitte         langsam in die Grundhaltung (0/0/0/0)
  python3 hals.py --wackeln       jedes Gelenk ±5° (Richtung am echten Teil ansehen)
  python3 hals.py --richtung      jedes Gelenk 12° kippen, du sagst wohin → Drehrichtung je Servo (HALS_DATEI)
  python3 hals.py --gerade        Kopf mit h/t (höher/tiefer) gerade stellen → Mitte für Kopf nicken (HALS_DATEI)
: Richtung und Mitte der Kopf-Servos sind ohne Einrichtung unbekannt. Bis die Seite „Gelenke einrichten“
Hals und Kopf am Jetson einrichtet, gelten Richtung und Mitte aus HALS_DATEI (von --richtung / --gerade geschrieben).
"""
import argparse, math, os, random, sys, threading, time

HIER = os.path.dirname(os.path.abspath(__file__))
if HIER not in sys.path: sys.path.insert(0, HIER)
import gelenke as G                                    # noqa: E402

IDS = {n: G.BAUPLAN[n][0] for n in G.HALS}             # neck_pitch 30, head_pitch 31, head_yaw 32, head_roll 33
GELENKE_DATEI = os.environ.get("MOMO_GELENKE", "/opt/momo/momo_gelenke.json")
HALS_DATEI = os.environ.get("MOMO_HALS", "/opt/momo/hals_richtung.json")   # Richtung und Mitte ohne Gelenk-Datei (--richtung, --gerade)
POSITIV = {"neck_pitch": "oben", "head_pitch": "oben", "head_yaw": "links", "head_roll": "links"}   # + je Gelenk (gesten.py), von Momo aus
AKTIV = None                       # laufende Hals-Steuerung (gelenke_jetson.py)
AKTIV_PORT = None                  # Port, den die laufende Hals-Steuerung benutzt (vital.py lässt ihn in Ruhe)
SICHER = 0.5                       # ohne eingerichtete Gelenke nur dieser Anteil des Bauplan-Bereichs (um 0)
TAKT_HZ = 30.0
# Langsamer und mit sanftem Anfahren und Bremsen (
# kaputt“). Vorher 60 °/s ohne Rampe: jeder neue Schritt sprang sofort auf volles Tempo.
TEMPO_GRAD_S = 30.0                # MESSEN: schnellste Kopfbewegung beim Folgen (vorher 60)
MITTE_GRAD_S = 15.0                # Tempo beim Fahren in die Grundhaltung (vorher 20)
IST_LESEN_S = 1.0
IST_WARN_GRAD, IST_WARN_S = 4.0, 10.0   # weicht ein Gelenk mehr ab (Durchhängen unter Last, falsche Null), ins Protokoll, höchstens alle 10 s
LAUF_FAHRT_GRAD_S = 30.0           # Hals hinten → Laufstellung beim Vorbereiten/Laufen ( 20:57, vorher 15)
# Balancieren (Laufsteuerung art „balancieren“ und das „auslaufen“ danach): Hals wie im Stand (hinten, Nicken gleicht aus), keine
# Halsfahrt beim Losbalancieren (Zwilling knie31l, +25 mm Schwerpunkt vorn: 0/12 Stürze; mit Fahrt 15° → 0° 10/12). Gehen: Hals 0°.
BESCHL_GRAD_S2 = 120.0             # MESSEN: Anfahren/Bremsen; volles Tempo nach 0,25 s
# Nicken und Kopfschütteln nur als Antwort:
# Gelenk, Ausschlag (°), Dauer je Mal (s), wie oft. Spitzentempo π·A/T bzw. 2π·A/T bleibt unter TEMPO_GRAD_S. MESSEN
GESTEN = {"nicken": ("head_pitch", -6.0, 1.0, 2), "schuetteln": ("head_yaw", 6.0, 1.4, 2)}
KP = 16                            # MESSEN: Kraft der Kopf-Servos (Runtime: kp_kopf 8 im Laufen, Servo ab Werk 32)
# Kamera Svpro 105° diagonal (Abnahme 04.11.); waagrecht/senkrecht bei 4:3 gerechnet: 2·atan(tan(52,5°)·0,8) bzw. ·0,6. MESSEN
SICHT_X_GRAD, SICHT_Y_GRAD = 92.0, 75.0
VERSTAERKUNG = 0.6                 # Anteil des Bildfehlers je Schritt (unter 1: kein Überschwingen, auch wenn der Sichtwinkel kleiner ist). MESSEN
TOTZONE = 0.08                     # Gesicht so weit (Bildanteil) aus der Mitte: nicht nachdrehen
# Erst hinfahren, dann wieder hinsehen. Das Bild kommt mit Verzug an
# (Kamera, Übertragung, Gesichtssuche). Vorher rechnete jedes neue Bild (bis 15 je Sekunde) noch einmal 35 % des alten Fehlers dazu,
# obwohl der Kopf schon unterwegs war: nachgestellt schwang er bei 0,3 s Verzug 12° über, bei 0,5 s pendelte er dauernd ±18°.
# Jetzt: nach jedem Schritt Bilder auslassen, bis der Kopf angekommen ist und ein Bild von danach da sein kann.
# Mit dem Alter des Bildes (sehen.py merkt sich, wann es von der Kamera kam) zählt ein Bild erst, wenn es nach der Ankunft
# aufgenommen ist; ohne Alter wird VERZUG_S angenommen.
VERZUG_S = 0.35                    # MESSEN: Zeit von der Aufnahme bis zur Gesichtsposition in sehen.SICHT (wenn das Alter fehlt)
KAMERA_VERZUG_S = 0.1              # MESSEN: Belichtung bis das Bild beim Jetson ankommt (vor dem Zeitstempel von kamera_live)
VERLOREN_S = 4.0                   # so lange ohne Gesicht stehen bleiben, dann in die Grundhaltung
SPIEGELN = False                   # wie sehen.SPIEGELN: Bild links = Momos linke Seite. MESSEN am echten Kopf
BEWEGT_GRAD_S = 15.0               # schneller als das gilt „Kopf bewegt sich“ (sehen.py wertet dann keine Bewegung im Bild aus)
NUR_GIER_NICK = True               # Folgen dreht nur Kopf drehen und Kopf nicken; Hals und Rollen bleiben, wo sie sind
ZIEL_OHNE_GESICHT_S = 3.0          # so alt darf ein Mensch/Tier aus der Gegenstands-Erkennung sein (sucht seltener als Gesichter)
LAUF_BLICK = 15.0                  # Grad Kopf drehen je rad/s Drehen beim Laufen (schaut in die Kurve). MESSEN
LAUF_BLICK_MAX = 15.0
GRENZE_NAH = 1.0                   # Grad: so nah an der Grenze gilt der Kopf als „ganz gedreht“
LAUF_NICK = 0.0
UMSCHAUEN_NACH = 8.0               # s ohne Mensch/Tier, dann umschauen
UMSCHAUEN_PAUSE = (4.0, 10.0)      # s zwischen zwei Blicken (zufällig)
UMSCHAUEN_HALTEN = (1.2, 2.5)      # s, die er auf eine Stelle schaut
UMSCHAUEN_GIER = (10.0, 30.0)      # Grad zur Seite (beide Seiten)
UMSCHAUEN_NICK = (-15.0, 8.0)      # Grad nach unten/oben
UMSCHAUEN_GRAD_S = 15.0            # ruhiges Tempo beim Umschauen (vorher 25)
RICHTUNG_LERNEN = True
LERN_GRAD = 4.0                    # Kopfbewegung je Fenster (Summe zwischen ausgewerteten Bildern)
LERN_ANTEIL = 0.5
LERN_FENSTER = 1                   # ein falsches Fenster reicht: ein Irrtum zeigt sich sofort wieder und wird zurückgedreht
LERN_RUHE_GRAD_S = 3.0             # so langsam darf das Gesicht vor der Bewegung (Kopf still) wandern, sonst geht der Mensch gerade

HALS_VORN_MAX = 10.0
# Hals hinten: „sein Kopf hängt beim Stehen zu weit vorn, weil der so schwer ist“ – „Das untere Servo
# sollte immer hinten stehen, so weit wie es geht“ – „Kopf neigen geht auch so, hoch und runter gucken auch“. Der Hals (neck_pitch, plus =
# Kopf in den Nacken, Notiz 17.12.) steht darum in der Grundhaltung hinten: kalibrierte Obergrenze minus HALS_HINTEN_ABSTAND, höchstens
# HALS_HINTEN_MAX (Messung 17.12.: 20° harte Grenze, 25° kippt ihn rückwärts; genauen Wert gibt der).
# Nicken gleicht aus (nick − hals), damit er geradeaus schaut; Gucken, Drehen, Neigen laufen über die Kopfservos.
# VOR DEM ERSTEN EINSATZ am Gerät prüfen: Hals plus muss den Kopf nach HINTEN nehmen (python3 hals.py --richtung).
HALS_HINTEN = True
HALS_HINTEN_ABSTAND = 3.0          # Grad Abstand zum kalibrierten Anschlag
HALS_HINTEN_MAX = 15.0             # Grad höchstens (Hals_Ausgleich_Jetson_2026-12-17.md)
LAUF_HALS_HINTEN = False           # beim Gehen auch hinten: erst, wenn der die Lauf-Policy darauf umgestellt hat
LAUF_HALS = 0.0                    # Grad: beim Gehen steht der Hals fest hier
LAUF_ROLL_MAX = 15.0               # Grad: beim Gehen höchstens so viel rollen
LAUFBEREIT_GRAD = 1.0              # so nah muss der Hals an LAUF_HALS sein (und Rollen in LAUF_ROLL_MAX), bevor er losgehen darf

KOPF_GRENZEN = {n: (G.BAUPLAN[n][3], G.BAUPLAN[n][4]) for n in G.HALS}
KOPF_SUMME = (-30, 20)                     # Hals + Kopf nicken zusammen (wie rueckenmark.py)
KOPF_SUMME_ROLL = (-20, 15)                # unter −20° Summe höchstens ±15° rollen


def kopf_begrenzen(nick, gier, roll, hals=0.0, grenzen=None):
    """Wie rueckenmark.kopf_begrenzen, dazu engere Grenzen je Gelenk (Grad). → (hals, nick, gier, roll)."""
    g = dict(KOPF_GRENZEN)
    for n, (lo, hi) in (grenzen or {}).items(): g[n] = (max(g[n][0], lo), min(g[n][1], hi))
    c = lambda v, b: max(b[0], min(b[1], v))
    hals, nick, gier, roll = (float(v) if isinstance(v, (int, float)) and math.isfinite(v) else 0.0 for v in (hals, nick, gier, roll))
    hals, nick = c(hals, g["neck_pitch"]), c(nick, g["head_pitch"])
    gier, roll = c(gier, g["head_yaw"]), c(roll, g["head_roll"])
    s = hals + nick
    if s > KOPF_SUMME[1]: nick -= s - KOPF_SUMME[1]
    elif s < KOPF_SUMME[0]: nick += KOPF_SUMME[0] - s
    nick = c(nick, g["head_pitch"])
    if hals + nick < KOPF_SUMME_ROLL[0]: roll = c(roll, (-KOPF_SUMME_ROLL[1], KOPF_SUMME_ROLL[1]))
    if hals > 35 and abs(roll) > 15: roll = math.copysign(15, roll)
    return hals, nick, gier, roll


def folge_ziel(ziel, gesicht):
    """Ein Schritt zum Gesicht. ziel: (hals, nick, gier, roll) in Grad, gesicht: (x, y[, t]) im Bild 0…1. → neues Ziel."""
    hals, nick, gier, roll = ziel
    x, y = gesicht[0], gesicht[1]
    fx, fy = 0.5 - x, 0.5 - y                           # Gesicht links/oben im Bild → positiv
    if SPIEGELN: fx = -fx
    if abs(fx) > TOTZONE: gier += VERSTAERKUNG * fx * SICHT_X_GRAD
    if abs(fy) > TOTZONE: nick += VERSTAERKUNG * fy * SICHT_Y_GRAD
    return hals, nick, gier, roll


def rampe(ist, v, ziel, dt, tempo, beschl):
    """Ein Takt zum Ziel: Tempo höchstens tempo, Tempo ändert sich höchstens um beschl·dt, rechtzeitig bremsen. → (neu, v).
    Gleich in arme.py und gesten_echt.py. Vorher rastete er am Ziel mit v = 0 ein, auch aus voller Fahrt: kam das Ziel entgegen
    (Schütteln), war das ein harter Stopp mit bis zu 7-facher Beschleunigung."""
    rest = ziel - ist
    k = beschl * dt
    if dt <= 0: return ist, v
    if abs(rest) <= 0.5 * k * dt and abs(v) <= 0.5 * k: return ziel, 0.0   # kann in diesem Takt anhalten: einrasten (Sprung ≤ beschl)
    v_brems = k * (math.sqrt(0.25 + 2 * abs(rest) / (k * dt)) - 0.5)
    v_soll = math.copysign(min(tempo, v_brems), rest)
    v_neu = max(v - k, min(v + k, v_soll))                              # Tempo ändert sich höchstens um beschl·dt; kommt das Ziel
    return ist + v_neu * dt, v_neu                                      # entgegen, fährt er kurz darüber hinaus statt hart zu stoppen


def _ablauf_stellung(geste_, t):
    """Stellung einer Geste aus gesten_echt.json zur Zeit t (wie gesten_echt.stellung, hier ohne Import)."""
    b, fps = geste_["bilder"], geste_.get("fps", 30)
    x = max(0.0, t * fps); i = int(x)
    if i >= len(b) - 1: return dict(b[-1])
    u = x - i
    return {g: b[i][g] + (b[i + 1][g] - b[i][g]) * u for g in b[i]}


def port_finden(ausser=None, runden=3, pause=1.0):
    """Bus-Adapter mit Hals und Kopf: auf jedem Adapter 1a86:55d3 nachfragen (ping, bewegt nichts), wo 30–33 antworten.
    Antennen-Suche, und das war der Hals-Adapter → „kein Bus-Adapter mit den IDs 30–33“). Fehler je Adapter werden übersprungen,
    die Suche läuft mehrere Runden (beim Start fragen auch die Antennen ihre Adapter ab)."""
    from serial.tools import list_ports
    from feetech import Bus
    for runde in range(runden):
        for dev in sorted(p.device for p in list_ports.comports() if (p.vid, p.pid) == (0x1A86, 0x55D3)):
            if dev == ausser: continue
            try: b = Bus(dev)
            except (SystemExit, Exception): continue
            try:
                if any(b.ping(i) for i in IDS.values() for _ in range(2)): return dev
            except Exception:
                continue
            finally:
                try: b.s.close()
                except Exception: pass
        if runde < runden - 1: time.sleep(pause)
    return None


class Hals:
    def __init__(self, port=None, bus=None, gelenke_datei=GELENKE_DATEI, uhr=time.monotonic, hals_datei=HALS_DATEI):
        global AKTIV_PORT, AKTIV
        from feetech import Bus
        self.bus = bus or Bus(port)
        AKTIV_PORT = port
        self.uhr = uhr
        self.bl = threading.Lock()                     # Bus: Pakete verschiedener Fäden nicht ineinander schreiben
        self.daten = G.lesen(gelenke_datei)
        fehler = G.pruefen(self.daten, list(G.HALS))
        self.eingerichtet = not fehler
        self.hals_datei = None
        self.richtung_bekannt = set()                  # Gelenke mit gemessener Richtung (--richtung): dort lernt er nichts selbst
        if self.eingerichtet:
            self.grenzen = G.grenzen_grad(self.daten, list(G.HALS))
        else:
            self.daten, self.hals_datei = hals_daten_lesen(hals_datei), hals_datei
            self.richtung_bekannt = hals_richtung_gemessen(hals_datei)
            self.grenzen = {n: (lo * SICHER, hi * SICHER) for n, (lo, hi) in G.grenzen_grad(None, list(G.HALS)).items()}
            print(f"  Hals: Gelenke nicht eingerichtet ({fehler[0]}) → nur {int(SICHER * 100)} % des Bereichs"
                  + (f"; Richtung/Mitte aus {hals_datei}" if self.daten else "; Richtung unbekannt (python3 hals.py --richtung)"), flush=True)
        g_ = ((self.daten or {}).get("gelenke") or {}).get("neck_pitch") or {}
        a_ = g_.get("anschlag_grad")
        self.hals_hinten_ok = bool(HALS_HINTEN and not G.pruefen(self.daten, ["neck_pitch"]) and isinstance(a_, list) and len(a_) == 2
                                   and all(isinstance(x, (int, float)) for x in a_) and isinstance(g_.get("grenze_grad"), list))
        lo, hi = self.grenzen["neck_pitch"]
        if self.hals_hinten_ok: hi = min(hi, G.grenzen_grad(self.daten, ["neck_pitch"])["neck_pitch"][1])   # gemessene Grenze
        self.grenzen["neck_pitch"] = (lo, min(hi - HALS_HINTEN_ABSTAND, HALS_HINTEN_MAX) if self.hals_hinten_ok else min(hi, HALS_VORN_MAX))
        if HALS_HINTEN and not self.hals_hinten_ok:
            print("  Hals: nicht eingerichtet (Richtung/Anschläge fehlen) → Hals bleibt in der Grundhaltung auf 0°, nicht hinten", flush=True)
        with self.bl: self.da = [n for n in G.HALS if self.bus.ping(IDS[n])]
        if len(self.da) < 4: print(f"  Hals: antwortet nicht: {', '.join(n for n in G.HALS if n not in self.da)}", flush=True)
        self.ist = self._lesen() or {n: 0.0 for n in G.HALS}       # zuletzt gestellt (Grad)
        self.ziel = tuple(self.ist[n] for n in G.HALS)
        self.gesicht_t = None                          # Uhr (uhr) des letzten Gesichts
        self.gesicht_bild = None                       # Zeitstempel des zuletzt ausgewerteten Bildes (nur neue Bilder zählen)
        self.an = False
        self.bewegt_t = -1e9
        self.lauf = None
        self.stopp = threading.Event()
        self.start_t = uhr()
        self.melden = None                             # f(Stellung in rad) nach jedem Schritt: gestik_anschluss meldet sie dem Rückenmark
        self.laeuft = lambda: None                    # beim Laufen: Drehrate wz (rad/s), sonst None (gespraech setzt das, sobald es Laufbefehle gibt)
        self.lauf_art = lambda: None                  # Laufsteuerung.art (gestik_anschluss): unterscheidet Balancieren vom Gehen
        self._bal = False                             # zuletzt balanciert (gilt fürs „auslaufen“ danach weiter)
        self.ist_echt, self.echt_t, self.echt_warn_t = None, -1e9, -1e9   # zuletzt gelesene echte Stellung (Grad) und wann
        self.drehen = 0.0                              # so weit (Grad, + = links) müsste sich der Körper drehen, damit er die Person ansieht
        self.drehen_gemeldet = False
        self.zufall = random.Random()
        self.blick = None                              # Umschauen: (Ziel, bis wann halten) oder None
        self.naechster_blick = None                    # Uhrzeit (uhr) des nächsten Blicks
        self.lern_alt = None                           # (fx, fy, gier, nick, Uhr) beim zuletzt ausgewerteten Bild
        self.lern = {"head_yaw": [0.0, 0.0, 0], "head_pitch": [0.0, 0.0, 0]}   # Bildweg, Kopfweg/Sicht, Fenster mit falscher Richtung
        self.lern_ruhig = {"head_yaw": None, "head_pitch": None}             # stand der Mensch still, als der Kopf zuletzt stand? None = nicht gesehen
        self.umgedreht = []                            # Gelenke, deren Richtung er selbst umgedreht hat
        self.ankunft = -1e9                            # Uhr (uhr): dann ist der Kopf am letzten Ziel; Bilder von vorher zählen nicht
        self.v = {n: 0.0 for n in G.HALS}              # Tempo je Gelenk (°/s), für Anfahren und Bremsen
        self.geste_l = None                            # laufende Geste: (Name, Beginn (uhr), Ziel davor)
        self.ablauf = None                             # laufende Geste der Bibliothek: (Geste aus gesten_echt.json, Beginn (uhr))
        self.abbrechen = lambda: False                 # gesten_dirigent setzt: True → laufende Geste abbrechen (Not-Aus, Sturz)
        self.wl, self.werk, self.war_an = threading.Lock(), False, False     # Takt und Einrichten schließen sich aus
        AKTIV = self

    def _lesen(self):
        """Ist-Stellung in Gelenkgrad. → dict oder None, wenn ein Gelenk nicht antwortet."""
        from feetech import R_IST
        aus = {}
        with self.bl:
            for n in self.da:
                s = self.bus.lesen_u16(IDS[n], R_IST)
                if s is None: return None
                aus[n] = G.gelenk_aus_servo(n, G.servo_grad(s), self.daten)
        return aus if len(aus) == 4 else None

    def einschalten(self):
        """Ist-Stellung halten, dann Drehmoment an (kein Sprung)."""
        from feetech import R_DREHMOMENT
        ist = self._lesen()
        if not ist:                                    # ohne gelesene Stellung nie Drehmoment: er spränge von der unbekannten Stellung auf 0°
            print("  Hals: Stellung nicht vollständig gelesen → bleibt stromlos", flush=True); return False
        self.ist = ist; self.ziel = tuple(ist[n] for n in G.HALS)
        self._schreiben(self.ist)
        with self.bl:
            for n in self.da:
                self.bus.schreiben(IDS[n], 0x15, [KP])     # Register 21: P-Anteil (STS3215, Feetech-Speicherplan)
                self.bus.schreiben(IDS[n], R_DREHMOMENT, [1])
        self.an = True
        return True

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
            if self.war_an: self.ablauf = self.geste_l = None; self.einschalten()

    def _schreiben(self, stellung):
        from feetech import R_SOLL
        with self.bl:
            for n in self.da:
                s = G.servo_aus_gelenk(n, stellung[n], self.daten)
                self.bus.schreiben_u16(IDS[n], R_SOLL, max(0, min(4095, s)))

    def ziel_setzen(self, hals, nick, gier, roll):
        """Jedes Kopfziel geht hier durch: Grenzen, Kopplung, Hals vorn, beim Gehen Hals fest und Rollen höchstens LAUF_ROLL_MAX."""
        self.ziel = kopf_begrenzen(nick, gier, roll, hals, self.grenzen_jetzt())

    def grenzen_jetzt(self):
        """Grenzen je Gelenk jetzt: eingerichtet bzw. halber Bereich, Hals vorn, beim Gehen Hals fest und Rollen ±LAUF_ROLL_MAX."""
        g = self.grenzen
        if self.laeuft() is not None:
            lh_ = self.hals_grund()                    # Gehen: Laufstellung; Balancieren: Hals wie im Stand
            g = dict(g, neck_pitch=(lh_, lh_), head_roll=(max(g["head_roll"][0], -LAUF_ROLL_MAX), min(g["head_roll"][1], LAUF_ROLL_MAX)))
        return g

    def balanciert(self):
        """Laufsteuerung balanciert (oder läuft danach aus): Kopf wie im Stand. Über laeuft() allein ist das vom Gehen mit Knüppel in
        der Mitte nicht zu unterscheiden, darum fragt der Hals die Laufsteuerung."""
        try: a = self.lauf_art()
        except Exception: a = None
        if a == "balancieren": self._bal = True
        elif a != "auslaufen": self._bal = False
        return self._bal

    def gehen_jetzt(self):
        """Gehen im Sinne der Kopfhaltung: Rückenmark/Laufbefehl „walk“ und nicht Balancieren."""
        return self.laeuft() is not None and not self.balanciert()

    def hals_grund(self, gehen=None):
        """Halswinkel der Grundhaltung jetzt: im Stand und beim Balancieren hinten (HALS_HINTEN), beim Gehen LAUF_HALS (bis LAUF_HALS_HINTEN)."""
        gehen = self.gehen_jetzt() if gehen is None else gehen
        hinten = max(0.0, self.grenzen["neck_pitch"][1]) if getattr(self, "hals_hinten_ok", False) else 0.0
        if gehen: return hinten if LAUF_HALS_HINTEN else LAUF_HALS
        return hinten

    def lauf_nick(self):
        """Nicken beim Gehen relativ zur Grundhaltung. Mit LAUF_HALS_HINTEN dieselbe Haltung wie im Stand (Hals hinten, Nicken
        = −Hals, geradeaus), 19:37: Gehen und Balancieren mit Hals +15°/Nicken −15°."""
        return 0.0 if LAUF_HALS_HINTEN else LAUF_NICK

    def _mitte(self, nick=0.0, gier=0.0, roll=0.0, hals=0.0):
        """Ziel relativ zur Grundhaltung: hals/nick wie früher um 0 gedacht; der Hals steht hinten, Nicken gleicht ihn aus."""
        h = self.hals_grund()
        self.ziel_setzen(h + hals, nick - h, gier, roll)

    def laufbereit(self):
        """Darf er losgehen? Erst wenn der Hals in der Laufstellung steht und Rollen klein ist (sonst kippt er beim ersten Schritt).
        Wer losgehen will, setzt vorher laeuft (Laufblick fährt den Hals dorthin) oder ruft ziel_setzen mit Hals 0."""
        return abs(self.ist["neck_pitch"] - self.hals_grund(True)) <= LAUFBEREIT_GRAD and abs(self.ist["head_roll"]) <= LAUF_ROLL_MAX + 0.5

    def schritt(self, dt, tempo=TEMPO_GRAD_S):
        """Ein Takt zum Ziel: höchstens tempo, Tempo ändert sich höchstens um BESCHL_GRAD_S2·dt, rechtzeitig bremsen. → Stellung (Grad)."""
        roh, schnell = {}, 0.0
        for n, z in zip(G.HALS, self.ziel):
            roh[n], self.v[n] = rampe(self.ist[n], self.v[n], z, dt, tempo, BESCHL_GRAD_S2)
            schnell = max(schnell, abs(roh[n] - self.ist[n]) / dt if dt > 0 else 0.0)
        neu, gj = {}, self.grenzen_jetzt()
        for n in G.HALS:                               # Bremsweg bei Richtungswechsel: nicht aus den Grenzen hinaus (wer draußen steht, fährt rein)
            lo, hi = max(KOPF_GRENZEN[n][0], gj.get(n, KOPF_GRENZEN[n])[0]), min(KOPF_GRENZEN[n][1], gj.get(n, KOPF_GRENZEN[n])[1])
            neu[n] = roh[n]
            if lo <= self.ist[n] <= hi and not lo <= roh[n] <= hi: neu[n] = max(lo, min(hi, roh[n])); self.v[n] = 0.0
        su, su_alt = neu["neck_pitch"] + neu["head_pitch"], self.ist["neck_pitch"] + self.ist["head_pitch"]
        if KOPF_SUMME[0] <= su_alt <= KOPF_SUMME[1] and not KOPF_SUMME[0] <= su <= KOPF_SUMME[1]:   # Summe Hals + Kopf auch auf dem Weg
            neu["head_pitch"] -= su - max(KOPF_SUMME[0], min(KOPF_SUMME[1], su)); self.v["head_pitch"] = 0.0
        if schnell > BEWEGT_GRAD_S: self.bewegt_t = self.uhr()
        if self.an and neu != self.ist: self._schreiben(neu)
        self.ist = neu
        if self.an and self.melden: self.melden(self.meldung())       # nur mit Drehmoment: sonst weiß niemand, wo der Kopf hängt
        return neu

    def folgen(self, gesicht, jetzt, umschauen=True):
        """gesicht: (x, y, Bildzeit) im Bild 0…1 oder None. Setzt das Ziel nur bei einem neuen Bild (sonst dreht er mehrmals auf
        denselben Fehler und schwingt über); ohne Gesicht nach VERLOREN_S zur Grundhaltung, nach UMSCHAUEN_NACH schaut er sich
        um (umschauen=False: Kopf bleibt gerade, z. B. im Schlaf). → Tempo."""
        wz = self.laeuft()
        ab = self.ablauf                               # eigene Kopie: der Dirigent kann ablauf aus einem anderen Faden auf None setzen
        if self.abbrechen():                           # Not-Aus oder Sturz: jede Geste weg, Kopf bleibt stehen (kein Folgen, kein Nicken)
            self.ablauf, self.geste_l = None, None
            self.ziel_setzen(*(self.ist[k] for k in G.HALS))
            return MITTE_GRAD_S
        if ab is not None:                             # Geste der Bibliothek (gesten_echt.json, vom Gesten-Dirigenten): Folgen pausiert
            geste_, t0 = ab
            self.ankunft = jetzt + 0.5                 # Bilder aus der Geste zählen nicht
            if jetzt - t0 <= geste_["dauer"]:
                q = _ablauf_stellung(geste_, jetzt - t0)
                self._mitte(q.get("head_pitch", 0.0), q.get("head_yaw", 0.0), q.get("head_roll", 0.0), q.get("neck_pitch", 0.0))   # Hals hinten bleibt
                return TEMPO_GRAD_S
            self.ablauf = None
        gl = self.geste_l
        if gl is not None:                             # Nicken/Kopfschütteln: Folgen pausiert, danach zurück
            art, t0, basis = gl
            n_, a_, T, k_ = GESTEN[art]; tt = jetzt - t0
            self.ankunft = jetzt + 0.5                 # Bilder aus der Geste zählen nicht
            if tt < T * k_:
                z = list(basis); i = G.HALS.index(n_)
                z[i] += a_ * (1 - math.cos(2 * math.pi * tt / T)) / 2 if art == "nicken" else a_ * math.sin(2 * math.pi * tt / T)
                self.ziel_setzen(*z)
                return TEMPO_GRAD_S
            self.geste_l = None; self.ziel_setzen(*basis)
        if wz is not None:                             # beim Laufen: dorthin schauen, wohin er läuft, etwas zum Boden
            self.drehen, self.blick, self.lern_alt = 0.0, None, None
            self._mitte(self.lauf_nick(), max(-LAUF_BLICK_MAX, min(LAUF_BLICK_MAX, LAUF_BLICK * float(wz))), 0.0)
            return MITTE_GRAD_S if self.balanciert() else LAUF_FAHRT_GRAD_S
        if gesicht is not None:
            self.blick, self.naechster_blick = None, None
            self.gesicht_t = jetzt
            bild = gesicht[2] if len(gesicht) > 2 else None
            alter = gesicht[3] if len(gesicht) > 3 and gesicht[3] is not None else None
            aufnahme = jetzt - (alter + KAMERA_VERZUG_S if alter is not None else VERZUG_S)     # wann das Bild belichtet wurde (ungefähr)
            if (bild is None or bild != self.gesicht_bild) and aufnahme >= self.ankunft:
                self.gesicht_bild = bild
                self._richtung_lernen(gesicht, jetzt)
                h, n, g, r = folge_ziel(tuple(self.ist[k] for k in G.HALS), gesicht)
                if NUR_GIER_NICK: h, r = self.hals_grund(), self.ziel[3]
                self.ziel_setzen(h, n, g, r)
                self._drehen_pruefen(g)
                weg = max(abs(z - self.ist[k]) for k, z in zip(G.HALS, self.ziel))
                if weg > 0.2: self.ankunft = jetzt + weg / TEMPO_GRAD_S
            return TEMPO_GRAD_S
        self.drehen, self.lern_alt = 0.0, None
        self.lern_ruhig = dict.fromkeys(self.lern_ruhig)          # neues Gesicht: ob es still steht, ist noch unbekannt
        if self.gesicht_t is not None and jetzt - self.gesicht_t <= VERLOREN_S:
            return TEMPO_GRAD_S                        # eben noch jemand da: kurz stehen bleiben
        if not umschauen:
            self.blick, self.naechster_blick = None, None
            self._mitte()
            return MITTE_GRAD_S
        return self._umschauen(jetzt)

    def _umschauen(self, jetzt):
        """Niemand zu sehen: zur Grundhaltung, nach UMSCHAUEN_NACH ab und zu ein Blick in den Raum. → Tempo."""
        seit = jetzt - (self.gesicht_t if self.gesicht_t is not None else self.start_t)
        if self.blick is not None:
            if jetzt < self.blick[1]: self._mitte(self.blick[0][1], self.blick[0][2]); return UMSCHAUEN_GRAD_S
            self.blick = None
            self.naechster_blick = jetzt + self.zufall.uniform(*UMSCHAUEN_PAUSE)
            if self.zufall.random() < 0.5: self._mitte(); return UMSCHAUEN_GRAD_S   # zurück zur Mitte
            self.naechster_blick = jetzt                                                                     # oder gleich weiter
        if seit < UMSCHAUEN_NACH:
            self._mitte(); return MITTE_GRAD_S
        if self.naechster_blick is None: self.naechster_blick = jetzt
        if jetzt >= self.naechster_blick:
            gier = self.zufall.uniform(*UMSCHAUEN_GIER) * self.zufall.choice((-1, 1))
            nick = self.zufall.uniform(*UMSCHAUEN_NICK)
            self.blick = ((0.0, nick, gier, 0.0), jetzt + self.zufall.uniform(*UMSCHAUEN_HALTEN) + abs(gier) / UMSCHAUEN_GRAD_S)
            self._mitte(self.blick[0][1], self.blick[0][2])
        return UMSCHAUEN_GRAD_S

    def geste(self, art):
        """„nicken“ (Ja) oder „schuetteln“ (Nein), je zweimal klein und ruhig. Auch beim Gehen (Kopf-Gesten beim
        Laufen ja). → True, wenn sie startet."""
        if art not in GESTEN or not self.da or not self.an or self.geste_l is not None or self.ablauf is not None: return False
        self.geste_l = (art, self.uhr(), tuple(self.ziel))
        return True

    def ablauf_starten(self, geste_):
        """Kopfteil einer Geste aus gesten_echt.json abspielen (dict mit "bilder", "dauer"). → True, wenn er startet."""
        if not self.da or not self.an or not geste_ or "bilder" not in geste_: return False
        self.geste_l = None
        self.ablauf = (geste_, self.uhr())
        return True

    def ablauf_stoppen(self):
        """Laufende Geste abbrechen: der Kopf fährt mit Rampe in die Grundhaltung (beim Gehen in den Laufblick)."""
        if self.ablauf is not None or self.geste_l is not None:
            self.ablauf, self.geste_l = None, None
            self._mitte()

    def ablauf_laeuft(self):
        return self.ablauf is not None or self.geste_l is not None

    def _richtung_lernen(self, gesicht, jetzt):
        """Bei jedem neuen Bild: passt die Bewegung des Gesichts im Bild zur Kopfbewegung seit dem letzten Bild?"""
        if not RICHTUNG_LERNEN or self.eingerichtet: return
        bekannt = self.richtung_bekannt
        fx, fy = 0.5 - gesicht[0], 0.5 - gesicht[1]
        if SPIEGELN: fx = -fx
        neu = (fx, fy, self.ist["head_yaw"], self.ist["head_pitch"], jetzt)
        alt, self.lern_alt = self.lern_alt, neu
        if alt is None: return
        for i, n, sicht in ((0, "head_yaw", SICHT_X_GRAD), (1, "head_pitch", SICHT_Y_GRAD)):
            if n in bekannt: continue                  # mit --richtung gemessen: gilt
            dkopf = neu[2 + i] - alt[2 + i]
            a = self.lern[n]
            if abs(dkopf) < 0.5:                       # Kopf stand: was sich im Bild bewegt, war der Mensch
                self.lern_ruhig[n] = abs(neu[i] - alt[i]) * sicht < LERN_RUHE_GRAD_S * max(neu[4] - alt[4], 1e-3)
                continue
            if self.lern_ruhig[n] is False: a[0] = a[1] = 0.0; continue   # der Mensch ging gerade: keine Aussage über die Richtung
            a[0] += neu[i] - alt[i]; a[1] += dkopf / sicht
            if abs(a[1]) * sicht < LERN_GRAD: continue
            falsch = a[0] * a[1] > 0 and abs(a[0]) >= LERN_ANTEIL * abs(a[1])    # richtig wäre: Bildweg ≈ −Kopfweg/Sicht
            a[0] = a[1] = 0.0; a[2] = a[2] + 1 if falsch else 0
            if a[2] >= LERN_FENSTER: a[2] = 0; self._umdrehen(n)

    def _umdrehen(self, n):
        """Richtung eines Gelenks umkehren; der Servo bleibt stehen, nur das Vorzeichen in Gelenkgrad dreht sich. Mitte bleibt."""
        if self.daten is None: self.daten = {"gelenke": {}}
        e = self.daten.setdefault("gelenke", {}).setdefault(n, {})
        e["richtung"] = -(e.get("richtung") or 1)
        e["versatz_grad"] = -float(e.get("versatz_grad") or 0.0)
        self.ist[n], self.v[n] = -self.ist[n], -self.v[n]
        self.ziel_setzen(*(self.ist[k] for k in G.HALS))
        self.lern_alt = None
        self.umgedreht.append(n)                       # selbst gemerkt ist nicht gemessen: ein Irrtum darf sich wieder umdrehen
        gemerkt = ""
        if self.hals_datei:
            try: hals_daten_schreiben(self.hals_datei, richtung={n: e["richtung"]}, versatz={n: e["versatz_grad"]}, selbst=True); gemerkt = f", gemerkt in {self.hals_datei}"
            except Exception as ex: gemerkt = f", nicht gemerkt ({type(ex).__name__})"
        print(f"  Hals: {G.BAUPLAN[n][2]} ({n}) lief vom Gesicht weg – Richtung umgedreht{gemerkt}. Prüfen mit python3 hals.py --richtung", flush=True)

    def _drehen_pruefen(self, gier_wunsch):
        """Wollte der Kopf weiter drehen, als die Grenze erlaubt, und steht er schon an der Grenze: Rest = Körper drehen."""
        lo, hi = self.grenzen["head_yaw"]
        ist = self.ist["head_yaw"]
        rest = gier_wunsch - hi if gier_wunsch > hi and ist >= hi - GRENZE_NAH else gier_wunsch - lo if gier_wunsch < lo and ist <= lo + GRENZE_NAH else 0.0
        self.drehen = rest
        if rest and not self.drehen_gemeldet:
            self.drehen_gemeldet = True
            print(f"  Hals: Person steht seitlich hinter der Kopfgrenze ({'links' if rest > 0 else 'rechts'}), der Körper müsste sich drehen "
                  "(Drehen auf der Stelle kommt mit dem Laufen)", flush=True)
        elif not rest: self.drehen_gemeldet = False

    def drehen_noetig(self):
        """Grad (+ = links), um die sich der Körper drehen müsste; 0 = Kopf reicht."""
        return self.drehen

    def bewegt(self):
        """Hat sich der Kopf eben schnell bewegt? (sehen.py: Bild ändert sich dann durch Momo selbst)."""
        return self.uhr() - self.bewegt_t < 0.4

    def echt_lesen(self, jetzt=None):
        """Echte Stellung der Servos lesen (nur zum Anzeigen und Melden, das Soll bleibt). Kopf ging beim
        Balancieren nicht nach oben, das Ist war unsichtbar (gelesen wurde nur beim Einschalten). → dict oder None."""
        jetzt = self.uhr() if jetzt is None else jetzt
        try: e = self._lesen()
        except Exception as x: e = None; print("  Hals: Ist lesen:", repr(x)[:80], flush=True)
        self.echt_t = jetzt
        if e is None: self.ist_echt = None; return None
        self.ist_echt = e
        ab = {n: e[n] - self.ist[n] for n in G.HALS}
        n_ = max(ab, key=lambda k: abs(ab[k]))
        if abs(ab[n_]) > IST_WARN_GRAD and jetzt - self.echt_warn_t >= IST_WARN_S:
            self.echt_warn_t = jetzt
            print("  Hals: Ist weicht vom Soll ab: " + ", ".join(f"{G.BAUPLAN[n][2] if n in G.BAUPLAN else n} Soll {self.ist[n]:+.1f}° Ist {e[n]:+.1f}°"
                                                              for n in G.HALS if abs(ab[n]) > 1.0), flush=True)
        return e

    def soll_ist(self):
        """Für das Dashboard: je Gelenk Soll (was der Takt schreibt) und Ist (zuletzt gelesen), Grad, und wie alt das Ist ist (s)."""
        e = self.ist_echt or {}
        return {"gelenke": {n: {"soll": round(self.ist[n], 1), "ist": None if n not in e else round(e[n], 1)} for n in G.HALS},
                "alter_s": None if self.ist_echt is None else round(self.uhr() - self.echt_t, 1)}

    def stellung(self):
        """Gelenkwinkel in rad (echte Winkel)."""
        return {n: math.radians(self.ist[n]) for n in G.HALS}

    def meldung(self):
        """Kopf-Meldung ans Rückenmark (rad): Hals hinten als Null (Lauf-Policy knie31l). h = max(0, Hals);
        gemeldet Hals − h und Nicken + h, Drehen und Rollen unverändert. Steht der Hals hinten und der Kopf schaut geradeaus, meldet er 0/0.
        Servos und Grenzen rechnen weiter mit den echten Winkeln (stellung)."""
        h = max(0.0, self.ist["neck_pitch"])
        w = dict(self.ist, neck_pitch=self.ist["neck_pitch"] - h, head_pitch=self.ist["head_pitch"] + h)
        return {n: math.radians(w[n]) for n in G.HALS}

    def starten(self, gesicht_quelle, folgen_an=lambda: True):
        """Faden: TAKT_HZ-mal je Sekunde Gesicht holen, Ziel setzen, einen Schritt fahren."""
        if not self.da: return
        if not self.an and not self.einschalten(): return
        def lauf():
            t_alt = self.uhr()
            while not self.stopp.is_set():
                jetzt = self.uhr(); dt = max(1e-3, min(0.2, jetzt - t_alt)); t_alt = jetzt
                try:
                    an_ = folgen_an()
                    with self.wl:
                        if not self.werk:
                            tempo = self.folgen(gesicht_quelle() if an_ else None, jetzt, umschauen=an_)
                            self.schritt(dt, tempo)
                            if self.an and jetzt - self.echt_t >= IST_LESEN_S: self.echt_lesen(jetzt)
                except Exception as e:
                    print("  Hals:", repr(e)[:100], flush=True); time.sleep(1.0)
                time.sleep(max(0.0, 1.0 / TAKT_HZ - (self.uhr() - jetzt)))
        self.lauf = threading.Thread(target=lauf, daemon=True); self.lauf.start()

    def aus(self, warten=3.0):
        """Folgen beenden und langsam in die Grundhaltung. Drehmoment bleibt an: ohne hält der Hals den Kopf nicht."""
        self.stopp.set()
        if self.lauf: self.lauf.join(timeout=1.0)
        if self.werk: return                           # beim Einrichten stromlos: keine Ziele schreiben, es bewegt sich nichts
        self.ziel_setzen(0.0, 0.0, 0.0, 0.0)
        ende = self.uhr() + warten
        while self.uhr() < ende and any(abs(self.ist[n]) > 0.5 for n in G.HALS):
            self.schritt(1.0 / TAKT_HZ, MITTE_GRAD_S); time.sleep(1.0 / TAKT_HZ)


def hals_daten_lesen(pfad):
    """Richtung und Mitte aus HALS_DATEI als Gelenk-Daten (Form wie gelenke.py) für servo_aus_gelenk. → dict oder None."""
    try:
        import json
        with open(pfad, encoding="utf-8") as f: d = json.load(f)
    except Exception:
        return None
    g = {}
    for n in G.HALS:
        r = (d.get("richtung") or {}).get(n)
        v = (d.get("versatz_grad") or {}).get(n, 0.0)
        g[n] = {"richtung": r if r in (1, -1) else 1, "versatz_grad": float(v) if G._zahl(v) and abs(v) <= G.VERSATZ_MAX_GRAD else 0.0}
    return {"gelenke": g}


def hals_richtung_gemessen(pfad):
    """Gelenke, deren Richtung mit --richtung gemessen in HALS_DATEI steht (nicht die selbst gemerkten). → set"""
    try:
        import json
        with open(pfad, encoding="utf-8") as f: d = json.load(f)
        return {n for n, r in (d.get("richtung") or {}).items() if n in G.HALS and r in (1, -1) and n not in (d.get("selbst") or [])}
    except Exception:
        return set()


def hals_daten_schreiben(pfad, richtung=None, versatz=None, selbst=False):
    """Richtung/Mitte in HALS_DATEI ergänzen (vorhandene Werte bleiben, wenn nicht neu angegeben). selbst: die Richtung hat Momo selbst
    gemerkt (Liste "selbst"); ohne selbst gilt sie als gemessen und die Gelenke fallen aus der Liste."""
    import json
    try:
        with open(pfad, encoding="utf-8") as f: d = json.load(f)
    except Exception:
        d = {}
    d.setdefault("richtung", {}).update(richtung or {})
    d.setdefault("versatz_grad", {}).update(versatz or {})
    sl = set(d.get("selbst") or [])
    sl = sl | set(richtung or {}) if selbst else sl - set(richtung or {})
    if sl: d["selbst"] = sorted(sl)
    else: d.pop("selbst", None)
    d["stand"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    tmp = pfad + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, pfad)
    return d


def richtung_fragen(h, eingabe=input, warten=time.sleep):
    """Jedes Gelenk 12° in Servo-Zählrichtung kippen, fragen, wohin es ging. → {Gelenk: +1/−1}."""
    from feetech import R_SOLL
    erg = {}
    for n in h.da:
        sid = IDS[n]
        s0 = G.servo_aus_gelenk(n, h.ist[n], h.daten)
        for s in (s0 + int(12 * G.SCHRITTE_JE_GRAD), s0):
            with h.bl: h.bus.schreiben_u16(sid, R_SOLL, max(0, min(4095, s)))
            warten(1.0)
            if s != s0:
                w = eingabe(f"{G.BAUPLAN[n][2]} ({n}): wohin ging es, von Momo aus? "
                            + ("[o]ben / [u]nten" if POSITIV[n] == "oben" else "[l]inks / [r]echts") + " ").strip().lower()
                if w[:1] in ("o", "l"): erg[n] = 1
                elif w[:1] in ("u", "r"): erg[n] = -1
    return erg


def gerade_stellen(h, eingabe=input):
    """Kopf nicken mit h/t in 1°-Schritten gerade stellen, Enter = fertig. → Versatz (Grad) für head_pitch."""
    from feetech import R_SOLL
    n = "head_pitch"; sid = IDS[n]
    r = ((h.daten or {}).get("gelenke", {}).get(n) or {}).get("richtung", 1)
    v = ((h.daten or {}).get("gelenke", {}).get(n) or {}).get("versatz_grad", 0.0)
    while True:
        s = int(round(2048 + r * v * G.SCHRITTE_JE_GRAD))
        with h.bl: h.bus.schreiben_u16(sid, R_SOLL, max(0, min(4095, s)))
        w = eingabe(f"Kopf nicken: Mitte {v:+.0f}°. [h]öher, [t]iefer, Enter = so ist er gerade: ").strip().lower()
        if not w: return v
        v += w.count("h") - w.count("t")
        v = max(-G.UNGEEICHT_RAND_GRAD, min(G.UNGEEICHT_RAND_GRAD, v))     # von Hand Grad für Grad: nicht weiter als bisher


def gesicht_aus_sicht(sicht, jetzt=None, max_alter=0.5):
    """Wohin schauen, aus sehen.SICHT (Zeiten time.time()): das Gesicht, wenn frisch; sonst ein Mensch oder Tier in Kopfhöhe aus
    der Gegenstands-Erkennung (bis ZIEL_OHNE_GESICHT_S alt). → (x, y, Bildzeit, Alter des Bildes in s oder None) oder None."""
    if not isinstance(sicht, dict): return None
    jetzt = time.time() if jetzt is None else jetzt
    # Etwas Gezeigtes ansehen: solange
    # „blick_ding“ gilt, dorthin. Die Bildzeit bleibt gleich, also fährt der Kopf einmal hin und bleibt dort (folgen() nimmt jedes Bild nur einmal).
    d = sicht.get("blick_ding")
    if d and d.get("x") is not None and jetzt < d.get("bis", 0): return d["x"], d["y"], d.get("t"), None
    g = sicht.get("gesicht")
    if g and jetzt - g.get("t", -1e9) <= max_alter: return g["x"], g["y"], g.get("t"), (jetzt - g["t_bild"]) if g.get("t_bild") else None
    z = sicht.get("ziel_ohne_gesicht")
    if z and z.get("x") is not None and jetzt - z.get("t", -1e9) <= ZIEL_OHNE_GESICHT_S: return z["x"], z["y"], z.get("t"), None
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mitte", action="store_true")
    ap.add_argument("--wackeln", action="store_true")
    ap.add_argument("--richtung", action="store_true")
    ap.add_argument("--gerade", action="store_true")
    o = ap.parse_args()
    port = port_finden()
    if not port: sys.exit("Kein Bus-Adapter mit Hals und Kopf (IDs 30–33) gefunden. Strom am Adapter? Momo angehalten?")
    h = Hals(port)
    print(f"Hals-Adapter {port}, antworten: {h.da}, eingerichtet: {h.eingerichtet}")
    print("Stellung (Grad): " + ", ".join(f"{n} {h.ist[n]:+.1f}" for n in G.HALS))
    if o.mitte or o.wackeln:
        h.einschalten(); h.aus(warten=6.0)
        print("Grundhaltung: " + ", ".join(f"{n} {h.ist[n]:+.1f}" for n in G.HALS))
    if o.wackeln:
        for n in h.da:
            for w in (5.0, -5.0, 0.0):
                z = [0.0] * 4; z[G.HALS.index(n)] = w; h.ziel_setzen(*z)
                for _ in range(int(TAKT_HZ)): h.schritt(1.0 / TAKT_HZ, MITTE_GRAD_S); time.sleep(1.0 / TAKT_HZ)
            print(f"  {n}: ±5° gefahren ({G.BAUPLAN[n][2]})")
    if o.richtung:
        if not h.an: h.einschalten(); h.aus(warten=6.0)
        print("Jedes Gelenk kippt 12° und wieder zurück. Sag, wohin es ging (von Momo aus gesehen).")
        erg = richtung_fragen(h)
        if erg:
            hals_daten_schreiben(HALS_DATEI, richtung=erg)
            print(f"Gespeichert in {HALS_DATEI}: Richtung {erg}")
    if o.gerade:
        h = Hals(port)                                 # Richtung neu gelesen
        if not h.an: h.einschalten()
        v = gerade_stellen(h)
        hals_daten_schreiben(HALS_DATEI, versatz={"head_pitch": v})
        print(f"Gespeichert in {HALS_DATEI}: Kopf nicken Mitte {v:+.0f}°")
    print("Drehmoment bleibt an (Kopf würde sonst fallen). Momo wieder starten: sudo systemctl start momo")


if __name__ == "__main__":
    main()
