#!/usr/bin/env python3
"""gelenke_jetson.py – Einrichten der Gelenke, deren Servos am Jetson hängen (Hals und Kopf, Arme), für gelenke_werkstatt.py.

Die Beine bewegt beim Einrichten das Rückenmark (op wackeln, anfahren). Hier gelten dieselben Regeln für die Busse am Jetson:
immer nur ein Gelenk, langsam, wenig Kraft, nie über den Bereich aus dem Modell (ohne Nullstellung 15° Abstand), Abbruch, wenn es
0,3 s lang mehr als 4° zurückbleibt, danach stromlos. Der Bus gehört weiter hals.Hals bzw. arme.Arme: deren Takt ruht so lange
(werkstatt(True)), gelesen und geschrieben wird unter deren Sperre."""
import math
import threading
import time

import gelenke as G
from feetech import R_DREHMOMENT, R_EPROM, R_IST, R_SOLL, R_TEMP

R_KP, R_VERSATZ = 0x15, 0x1F          # R_VERSATZ: Korrektur der Mitte im Servo, Betrag bis 2047, Bit 11 = Minus
KP = 10                             # MESSEN: Kraft beim Einrichten (Kopf und Arme fahren sonst mit 16, ab Werk 32)
KP_FAHRT = 16
TAKT_S = 0.02
ZURUECK_GRAD, ZURUECK_S = 4.0, 0.3  # so weit und so lange darf das Gelenk hinter dem Ziel bleiben (wie rueckenmark.werkstatt_takt)
ENDE_GRUND = "Gelenk steht zu nah am Ende seines Bereichs, bitte von Hand zur Mitte drehen"


def _zahl(v, sonst):
    if v is None: return sonst
    try: v = float(v)
    except (TypeError, ValueError): return None
    return v if math.isfinite(v) else None


class JetsonGelenke:
    """Ein Bus am Jetson. geraet: hals.Hals oder arme.Arme; winkel(dict): Servo-Grad weitergeben; fertig(n, ok, grund, op)."""

    def __init__(self, geraet, namen, winkel, fertig, uhr=time.monotonic, schlafen=time.sleep):
        self.g, self.winkel, self.fertig, self.uhr, self.schlafen = geraet, winkel, fertig, uhr, schlafen
        self.ids = {n: G.BAUPLAN[n][0] for n in namen}
        self.stopp, self.faden, self.frei = threading.Event(), None, threading.Lock()
        geraet.werkstatt(True)                         # Takt ruht, alle Servos an diesem Bus stromlos
        with geraet.bl: self.da = [n for n in namen if geraet.bus.ping(self.ids[n])]

    def schliessen(self):
        self.stopp.set()
        if self.faden: self.faden.join(timeout=2.0)
        self.g.werkstatt(False)

    def _ist(self, n):
        with self.g.bl: s = self.g.bus.lesen_u16(self.ids[n], R_IST)
        return s if s is not None and 0 <= s <= 4095 else None

    def lesen(self, temp=False):
        """→ Temperaturen oder None. Die Winkel gehen an winkel()."""
        aus, t = {}, {}
        for n in self.da:
            s = self._ist(n)
            if s is not None: aus[n] = round(G.servo_grad(s), 2)
            if temp:
                with self.g.bl: w = self.g.bus.lesen_u8(self.ids[n], R_TEMP)
                if w is not None: t[n] = w
        self.winkel(aus)
        return t if temp else None

    def mitte(self, n):
        """Die jetzige Stellung wird im Servo zur Mitte (2048). Nur der Korrekturwert ändert sich, der Servo bleibt stromlos. → Grund oder None."""
        if n not in self.da: return "Servo antwortet nicht. Kabel prüfen."
        if not self.frei.acquire(blocking=False): return "Es bewegt sich gerade ein Gelenk."
        try:
            sid, b = self.ids[n], self.g.bus
            with self.g.bl: b.schreiben(sid, R_DREHMOMENT, [0]); kraft = b.lesen_u8(sid, R_DREHMOMENT)
            if kraft != 0: return "Servo wird nicht stromlos"
            s = []
            for _ in range(8): s.append(self._ist(n)); self.schlafen(0.05)
            if None in s: return "Winkel nicht sicher lesbar, bitte noch einmal"
            if max(s) - min(s) > 8: return "Der Arm bewegt sich noch. Ruhig hängen lassen und noch einmal drücken."
            with self.g.bl: alt = b.lesen_u16(sid, R_VERSATZ)
            if alt is None or alt > 4095: return "Korrekturwert nicht lesbar, bitte noch einmal"
            neu = (s[-1] + (-(alt & 2047) if alt & 2048 else alt)) % 4096 - 2048      # Servo meldet: Rohwert minus Korrektur
            neu = max(-2047, neu)
            self._versatz(sid, -neu | 2048 if neu < 0 else neu)
            ist = self._ist(n)
            if ist is not None and abs(ist - 2048) <= 12: return None
            self._versatz(sid, alt)
            return "Servo hat die Mitte nicht übernommen. Der alte Wert steht wieder drin."
        finally: self.frei.release()

    def tauschen(self, a, b):
        """Servo-Nummern zweier Gelenke tauschen. Über eine freie Zwischennummer,
        sonst gäbe es kurz zwei Servos mit derselben Nummer. Korrekturwert (Mitte) bleibt im Servo und wandert mit ihm. → Grund oder None."""
        if a not in self.da or b not in self.da: return "Beide Servos müssen antworten."
        if not self.frei.acquire(blocking=False): return "Es bewegt sich gerade ein Gelenk."
        try:
            bus, ia, ib = self.g.bus, self.ids[a], self.ids[b]
            with self.g.bl:
                for sid in (ia, ib): bus.schreiben(sid, R_DREHMOMENT, [0])
                if not (bus.ping(ia) and bus.ping(ib)): return "Beide Servos müssen antworten."
                tmp = next((t for t in range(250, 200, -1) if not bus.ping(t)), None)
                if tmp is None: return "Keine freie Zwischennummer gefunden"
                schritte, fertig = ((ia, tmp), (ib, ia), (tmp, ib)), []
                for alt, neu in schritte:
                    ok, text = bus.id_setzen(alt, neu)
                    if not ok:
                        for a_, n_ in reversed(fertig): bus.id_setzen(n_, a_)      # zurück, damit keine Nummer verloren geht
                        return f"Nummer {alt} → {neu}: {text}. Nichts getauscht."
                    fertig.append((alt, neu))
            return None
        finally: self.frei.release()

    def _versatz(self, sid, wert):
        b = self.g.bus
        with self.g.bl:
            try: b.schreiben(sid, R_EPROM, [0]); self.schlafen(0.03); b.schreiben_u16(sid, R_VERSATZ, wert); self.schlafen(0.05)
            finally: b.schreiben(sid, R_EPROM, [1])
        self.schlafen(0.05)

    def wackeln(self, n, daten, grad, tempo):
        if n not in self.da: return {"ok": False, "fehler": "Servo antwortet nicht. Kabel prüfen."}
        grad, tempo = _zahl(grad, None), _zahl(tempo, 8.0)
        if grad is None or tempo is None: return {"ok": False, "fehler": "ungültige Zahl"}
        grad = max(1.0, min(10.0, abs(grad))) * (1 if grad >= 0 else -1); tempo = max(2.0, min(20.0, tempo))
        s = self._ist(n)
        if s is None: return {"ok": False, "fehler": "Winkel nicht lesbar"}
        e = (daten.get("gelenke") or {}).get(n) or {}
        r = e.get("richtung") if e.get("richtung") in (1, -1) else G.richtung_vermutet(n, G.servo_grad(s), daten)
        rand = 0.0 if (e.get("geprueft") or {}).get("null") and e.get("richtung") in (1, -1) else G.UNGEEICHT_RAND_GRAD
        lo, hi = G.MODELL_GRAD[n]; lo, hi = lo + rand, hi - rand
        g0 = r * G.servo_grad(s) - float(e.get("versatz_grad") or 0.0)
        if not lo <= g0 + r * grad <= hi: grad = -grad
        if not (lo <= g0 <= hi and lo <= g0 + r * grad <= hi): return {"ok": False, "fehler": ENDE_GRUND}
        return self._los(n, s, grad, 2 * abs(grad) / tempo, "wackeln", grad=grad)

    def anfahren(self, n, daten, ziel, tempo):
        if n not in self.da: return {"ok": False, "fehler": "Servo antwortet nicht. Kabel prüfen."}
        f = G.pruefen(dict(daten, stehpose_grad=None), [n])
        if f: return {"ok": False, "fehler": f[0]}
        ziel, tempo = _zahl(ziel, None), _zahl(tempo, 10.0)
        if ziel is None or tempo is None: return {"ok": False, "fehler": "ungültige Zahl"}
        lo, hi = G.grenzen_grad(daten, [n])[n]; mlo, mhi = G.MODELL_GRAD[n]; lo, hi = max(lo, mlo), min(hi, mhi)
        ziel = max(lo, min(hi, ziel)); tempo = max(2.0, min(20.0, tempo))
        s = self._ist(n)
        if s is None: return {"ok": False, "fehler": "Winkel nicht lesbar"}
        g0 = G.gelenk_aus_servo(n, G.servo_grad(s), daten)
        slo, shi = G.start_bereich(n, daten)
        if not slo <= g0 <= shi: return {"ok": False, "fehler": "Gelenk steht hinter seinem gemessenen Anschlag, bitte von Hand zurückdrehen"}
        weg = daten["gelenke"][n]["richtung"] * (ziel - g0)
        if abs(weg) < 0.5: self.fertig(n, True, None, "anfahren"); return {"ok": True, "fehler": None, "dauer_s": 0.0}
        return self._los(n, s, weg, 2 * abs(weg) / tempo, "anfahren")

    def _los(self, n, start, weg, dauer, op, **mehr):
        ende = start + weg * G.SCHRITTE_JE_GRAD
        if not 0 <= ende <= 4095: return {"ok": False, "fehler": ENDE_GRUND}
        if not self.frei.acquire(blocking=False): return {"ok": False, "fehler": "Es bewegt sich schon ein Gelenk."}
        self.stopp.clear()
        self.faden = threading.Thread(target=self._fahren, args=(n, start, weg, dauer, op), daemon=True); self.faden.start()
        return dict({"ok": True, "fehler": None, "dauer_s": round(dauer, 2)}, **mehr)

    def _fahren(self, n, start, weg, dauer, op):
        sid, b, grund, spaet = self.ids[n], self.g.bus, None, None
        try:
            with self.g.bl:                            # Ziel = Ist, dann erst Kraft: kein Sprung
                if not (b.schreiben(sid, R_KP, [KP_FAHRT if op == "anfahren" else KP]) and b.schreiben_u16(sid, R_SOLL, start) and b.schreiben(sid, R_DREHMOMENT, [1])):
                    raise OSError("Servo nimmt den Befehl nicht an")
            t0 = self.uhr()
            while not self.stopp.is_set():
                jetzt = self.uhr(); t = (jetzt - t0) / dauer
                soll = start + weg * G.SCHRITTE_JE_GRAD * (2 * t if t < 0.5 else max(0.0, 2 - 2 * t))
                with self.g.bl: b.schreiben_u16(sid, R_SOLL, int(round(soll)))
                s = self._ist(n)
                if s is None: grund = "Winkel nicht lesbar"; break
                self.winkel({n: round(G.servo_grad(s), 2)})
                spaet = (jetzt if spaet is None else spaet) if abs(s - soll) / G.SCHRITTE_JE_GRAD > ZURUECK_GRAD else None
                if spaet is not None and jetzt - spaet > ZURUECK_S: grund = "Gelenk folgt nicht (Anschlag oder klemmt)"; break
                if t >= 1.0: break
                self.schlafen(TAKT_S)
            else: grund = "angehalten"
        except Exception as e:
            grund = f"{type(e).__name__}: {e}"[:120]
        finally:
            for _ in range(5):                         # stromlos muss gelingen, sonst bliebe Kraft auf dem Gelenk
                try:
                    with self.g.bl:
                        if b.schreiben(sid, R_DREHMOMENT, [0]): break
                except Exception: pass
                self.schlafen(0.05)
            else: grund = "Servo lässt sich nicht stromlos schalten, bitte Not-Aus ziehen"
            self.frei.release()
            self.fertig(n, grund is None, grund, op)
