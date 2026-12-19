#!/usr/bin/env python3
"""bewegung_werkstatt.py – Ablauf hinter der Dashboard-Seite „Bewegung“ (bewegung_seite.py): Einstellungen fürs Laufen und
Zustand des Rückenmarks.

xbox_controller.py) und Microduck (robotd.toml, `robotctl configure`, `robotctl monitor`) einstellbar bzw. sichtbar machen, im
Dashboard. Weg: Jetson → UART → Rückenmark 1.3.0 (`einstellungen`, `einstellungen_setzen`, `neustart`, `gesundheit`).

Das Rückenmark prüft jeden Wert gegen seine Grenzen und speichert in momo_einstellungen.json (über rueckenmark.json). Wirksam
werden sie nach einem Neustart des Rückenmarks, und den gibt es nur bei stromlosen Servos: Speichern schickt deshalb zuerst
`torque_off`. Nach dem Neustart bleiben die Servos stromlos, bis wieder ein Befehl kommt.

Neustart, er bleibt dabei stehen. „Im Ständer / Auf dem Boden“ (a_ort) stellt alles, was davon abhängt, mit einem Griff.

Der Lenk-Ausgleich (lenk_trimm.py) liegt auf dem Jetson und gilt sofort, ohne Neustart und ohne die Servos stromlos zu machen:
sonst ließe er sich nicht zwischen zwei Probeläufen einmessen.
"""
import threading
import os
import time

# Für die Seite: Gruppe, Name, Titel, Erklärung, Einheit. Was hier fehlt, zeigt die Seite nicht.
FELDER = [
    ("Tempo", "geschw_grenzen.vx", "Tempo vor und zurück", "Wie schnell Momo höchstens geht, zurück (links) und vor (rechts).", "m/s"),
    ("Tempo", "geschw_grenzen.vy", "Tempo seitwärts", "Höchstes Tempo beim Seitwärtsgehen, nach rechts und nach links.", "m/s"),
    ("Tempo", "geschw_grenzen.wz", "Drehen", "Wie schnell er sich höchstens dreht (1 rad/s ≈ 57° je Sekunde).", "rad/s"),
    ("Tempo", "stick_glaetten", "Knüppel weich machen", "1 = aus, kleiner = weicher. Ein ruckartiger Knüppel wird zu einer sanften Kurve (Microduck: 0,2).", ""),
    ("Tempo", "anfahr_rampe.vx", "Sanft anfahren und bremsen", "Wie schnell sich das Tempo vor/zurück ändern darf. 0 = aus.", "m/s²"),
    ("Tempo", "anfahr_rampe.vy", "Sanft seitwärts", "Dasselbe seitwärts. 0 = aus.", "m/s²"),
    ("Tempo", "anfahr_rampe.wz", "Sanft drehen", "Dasselbe beim Drehen. 0 = aus.", "rad/s²"),
    ("Tempo", "stand_ruhig", "Im Stand ruhig stehen", "Gegen das Wackeln der Beine beim Balancieren: Ohne Knüppel macht Momo keine Schrittbewegung. Noch in Erprobung, ab Werk aus. Umstellen nur bei ausgeschalteten Beinen.", ""),
    ("Sicherheit", "laufen_frei", "Laufen erlauben", "Für Balancieren und Laufen. Aus: Er steht nur, die Beine machen keine Schritte.", ""),
    ("Sicherheit", "stop_leitung", "Hindernis-Sensor vorn", "An: Momo hält vor Hindernissen an. Aus, wenn kein Sensor eingebaut ist.", ""),
    ("Sicherheit", "hochgehoben_halt", "Hochheben stoppt das Laufen", "Haben beide Füße keinen Boden mehr, hält er an. Stehen beide Füße wieder 1 Sekunde auf dem Boden, ist das Laufen wieder an; dafür den Knüppel kurz loslassen. Balancieren startest du neu. Im Ständer ausschalten.", ""),
    ("Sicherheit", "hochgehoben_s", "Gilt als hochgehoben nach", "So lange müssen beide Füße ohne Boden sein, bis er anhält.", "s"),
    ("Sicherheit", "sturz_grad", "Gilt als gestürzt ab", "Kippt er weiter, werden alle Servos stromlos.", "°"),
    ("Sicherheit", "aufrecht_grad", "Gilt wieder als aufrecht unter", "Muss kleiner sein als der Sturzwinkel.", "°"),
    ("Sicherheit", "sturz_halte_s", "So lange gekippt, bis es ein Sturz ist", "Kürzer reagiert schneller, länger verwechselt einen festen Schritt nicht mit einem Sturz.", "s"),
    ("Sicherheit", "herzschlag_s", "Bleibt stehen, wenn das Gehirn schweigt", "So lange ohne Befehl vom Jetson, dann hört er auf zu laufen.", "s"),
    ("Akku", "akku.warnungen", "Akku-Warnungen bei", "Drei Stufen in Prozent.", "%"),
    ("Akku", "akku.laufen_ab_prozent", "Läuft nur über", "Darunter bleibt er stehen.", "%"),
    ("Sicherheit", "mitschrift", "Läufe mitschreiben", "Hält beim Balancieren und Laufen die letzten 30 Sekunden Messwerte fest, ohne Ton und Bild. Damit lässt sich ein Sturz nachträglich untersuchen.", ""),
    ("Für Fortgeschrittene", "phase_versatz", "Schrittfrequenz feinabgleichen", "Open Duck phase_frequency_factor_offset. Leer = Wert aus duck_config.json.", ""),
    ("Für Fortgeschrittene", "action_scale", "Aktionsstärke der Policy", "Muss zum Training passen (0,25).", ""),
    ("Für Fortgeschrittene", "kp", "Kraft der Bein-Servos (kp)", "Runtime v2: 30.", ""),
    ("Für Fortgeschrittene", "kd", "Dämpfung der Bein-Servos (kd)", "", ""),
    ("Für Fortgeschrittene", "filter_hz", "Glättfilter der Policy", "Leer = aus, wie trainiert.", "Hz"),
    ("Für Fortgeschrittene", "max_motor_rad_s", "Tempogrenze der Motoren", "Wie im Training (5,24 rad/s).", "rad/s"),
    ("Für Fortgeschrittene", "einschalt_max_rad_s", "Tempo beim Einschalten in die Stehpose", "", "rad/s"),
    ("Für Fortgeschrittene", "werkstatt_kp", "Kraft beim Wackeln unter „Gelenke einrichten“", "Wenig, damit das Gelenk am Anschlag nachgibt.", ""),
    ("Für Fortgeschrittene", "bno055_achsen", "Einbaulage des Lagesensors", "Wird auf der Seite „Lagesensor“ gemessen und übernommen.", ""),
]


class BewegungWerkstatt:
    def __init__(self, leitung_fabrik, zustand_rm=None, trimm=None, lauf=None):
        self.fabrik, self.leitung = leitung_fabrik, None
        self.zustand_rm = zustand_rm if zustand_rm is not None else {}
        self.trimm, self.lauf = trimm, lauf
        self.sperre = threading.Lock()
        self.letzte, self.faden, self.laeuft = {}, None, False
        self.bereit_t = None                 # wann das Rückenmark zuletzt „ready“ gemeldet hat (nach dem Neustart)

    def _offen(self):
        if self.leitung is None:
            self.leitung = self.fabrik()
            self.laeuft = True
            self.faden = threading.Thread(target=self._schleife, daemon=True); self.faden.start()

    def _schleife(self):
        while self.laeuft:
            try:
                for m in self.leitung.lesen():
                    if m.get("t") == "ready":
                        with self.sperre: self.bereit_t = time.time()
                    if m.get("t") == "werkstatt" and m.get("op") in ("einstellungen", "einstellungen_setzen", "neustart", "gesundheit", "lesen", "vital_schluessel"):
                        with self.sperre: self.letzte[m["op"]] = dict(m, _t=time.time())
            except Exception:
                time.sleep(0.2)
            time.sleep(0.02)

    def _frage(self, msg, sekunden=2.0):
        self._offen()
        seit = time.time(); self.leitung.senden(msg)
        ende = seit + sekunden
        while time.time() < ende:
            with self.sperre: a = self.letzte.get(msg["op"])
            if a and a["_t"] >= seit: return a
            time.sleep(0.02)
        return None

    # ------------------------------------------------------------------ Für die Seite

    def zustand(self, teil="alles"):
        """teil: "gesundheit" (alle 2 s) oder "alles" (beim Öffnen und nach dem Speichern; liest die Dateien auf dem Pi)."""
        if teil == "laufen": return {"laufen": self.lauf.zustand() if self.lauf else None}
        if teil == "gelenke":
            import gelenke_live
            return gelenke_live.stand(self.zustand_rm)
        g = self._frage({"t": "werkstatt", "op": "gesundheit"})
        z = self.zustand_rm or {}
        if teil == "gesundheit": return {"verbunden": g is not None, "gesundheit": g, "modus": z.get("mode"), "akku": self._akku()}
        t = self.trimm.zustand() if self.trimm else None
        import gelenke
        e = self._frage({"t": "werkstatt", "op": "einstellungen"})
        if e is None: return {"verbunden": False, "trimm": t, "fehler": "Rückenmark antwortet nicht (aus, Leitung ab oder älter als 1.3.0)"}
        felder = []
        for gruppe, n, titel, hilfe, einheit in FELDER:
            if n not in (e.get("schema") or {}): continue
            felder.append({"gruppe": gruppe, "name": n, "titel": titel, "hilfe": hilfe, "einheit": einheit, "schema": e["schema"][n],
                           "vorgabe": e["vorgabe"].get(n), "eigen": n in e.get("eigen", {}), "wert": e.get("eigen", {}).get(n, e["vorgabe"].get(n)),
                           "wirksam": e["wirksam"].get(n)})
        return {"verbunden": True, "fw": e.get("fw"), "felder": felder, "neu_starten": e.get("neu_starten"), "fehler_datei": e.get("fehler"),
                "gesundheit": g, "modus": z.get("mode"), "trimm": t, "stufen": self._stufen(g), "akku": self._akku(),
                "sofort": e.get("sofort") or [], "ort": self._ort(e["wirksam"]), "gelenke_namen": {n: b[2] for n, b in gelenke.BAUPLAN.items()}}

    def _ort(self, wirksam):
        """„staender“, „boden“ oder None, wenn die beiden Werte nicht zusammenpassen (dann auf der Seite neu wählen)."""
        import einstellungen
        s, h = bool(einstellungen.wert("im_staender", False)), bool(wirksam.get("hochgehoben_halt"))
        return "staender" if s and not h else "boden" if h and not s else None

    def _akku(self):
        """Für die Kachel „Akku“: Ladestand, Spannung, Laden aus dem Zustand des Rückenmarks. → dict oder None."""
        try:
            import rueckenmark_leitung
            a = rueckenmark_leitung.akku_aus_zustand(self.zustand_rm) if self.zustand_rm else None
        except Exception:
            a = None
        return {"prozent": a.get("prozent"), "volt": a.get("volt"), "laedt": a.get("laedt")} if a else None

    def _stufen(self, g):
        """Für die Teststufen oben auf der Seite („jeder kann den Bot nachbauen, er muss alles einstellen und
        einschalten können“): offene Gelenk-Bereiche, laufende Einrichtung, was das Paket kann."""
        offen, laeuft, beine_offen = [], False, True
        try:
            import gelenke as G, gelenke_werkstatt as GW
            datei = G.lesen(os.path.join(GW.ORDNER, "momo_gelenke.json")) or {}
            gl = datei.get("gelenke") or {}
            offen = [w[0] for w in GW.BEREICHE.values() if any(not all(((gl.get(n) or {}).get("geprueft") or {}).get(s) for s in G.SCHRITTE) for n in w[1])]
            laeuft = bool(GW._W and GW._W[0].laeuft)
            beine_offen = GW.BEREICHE["beine"][0] in offen          # fürs Stehen nötig sind nur die Beine
        except Exception as e_: offen = [f"nicht lesbar ({type(e_).__name__})"]
        g = g or {}
        return {"gelenke_offen": offen, "beine_offen": beine_offen,
                "einrichtung_laeuft": laeuft, "nur_stehen": g.get("nur_stehen"), "modell": g.get("modell"), "stop_meldet": bool((self.zustand_rm or {}).get("stop")),
                "fw_stufen": "1.3.20"}

    def aktion(self, name, d):
        try:
            f = getattr(self, "a_" + name, None)
            if f is None: return {"ok": False, "fehler": f"unbekannte Aktion {name}"}
            return f(d if isinstance(d, dict) else {})
        except Exception as e:
            return {"ok": False, "fehler": f"{type(e).__name__}: {e}"[:200]}

    def _stromlos(self):
        for i in range(3):
            self.leitung.senden({"t": "cmd", "seq": i, "mode": "torque_off"}); time.sleep(0.1)

    def a_speichern(self, d):
        """Werte prüfen und speichern lassen, dann das Rückenmark neu starten. d: {"werte": {name: Wert | {"vorgabe": true}}}."""
        werte = d.get("werte")
        if not isinstance(werte, dict) or not werte: return {"ok": False, "fehler": "nichts geändert"}
        sofort = self._sofort(werte)
        if sofort is None: return {"ok": False, "fehler": "Rückenmark antwortet nicht"}
        if not sofort: self._stromlos()
        a = self._frage({"t": "werkstatt", "op": "einstellungen_setzen", "werte": werte})
        if a is None: return {"ok": False, "fehler": "Rückenmark antwortet nicht"}
        if not a.get("ok"): return {"ok": False, "fehler": "; ".join(a.get("fehler") or [a.get("grund") or "abgelehnt"])}
        if not sofort: return self.a_neustart({})
        return {"ok": True, "sofort": True, "hinweis": "Gespeichert. Zum Laufen die Beine einmal aus- und wieder einschalten." if a.get("policy_fehlt") else "Gespeichert, gilt sofort."}

    def _sofort(self, werte):
        """Gelten diese Werte ohne Neustart? Ältere Rückenmarke nennen keine (→ False). None: keine Antwort."""
        e = self._frage({"t": "werkstatt", "op": "einstellungen"})
        return None if e is None else set(werte) <= set(e.get("sofort") or ())

    def a_ort(self, d):
        """Wo Momo gerade ist. d: {"ort": "staender" | "boden"}. Ständer: Füße ohne
        Boden sind normal, Arme gehen auch bei stromlosen Beinen. Boden: Hochheben hält ihn an, Arme nur, wenn er steht."""
        import einstellungen
        if d.get("ort") not in ("staender", "boden"): return {"ok": False, "fehler": "unbekannt"}
        staender = d["ort"] == "staender"
        werte = {"hochgehoben_halt": not staender}
        sofort = self._sofort(werte)
        if sofort is None: return {"ok": False, "fehler": "Rückenmark antwortet nicht"}
        if not sofort and self.zustand_rm.get("mode") != "torque_off": return {"ok": False, "fehler": "Dieses Rückenmark ist zu alt: erst die Beine aus, oder auf 1.3.20 aktualisieren"}
        r = self.a_speichern({"werte": werte})
        if not r.get("ok"): return r
        f = einstellungen.setzen({"im_staender": staender})
        if f: return {"ok": False, "fehler": f}
        return {"ok": True, "hinweis": "Im Ständer: Er darf ohne Boden unter den Füßen üben." if staender else "Auf dem Boden: Hebt ihn jemand hoch, hält er an."}

    def a_laufen(self, d):
        """Laufen mit dem Controller (laufsteuerung.py). d: {"tun": "stehen" | "balancieren" | "scharf" | "ablauf" | "vermessen" | "anhalten" | "stromlos" | "einstellen", "stufe", "alle_richtungen", "name", "teil"}."""
        l = self.lauf
        if l is None: return {"ok": False, "fehler": "Leitung zum Rückenmark fehlt"}
        if d.get("tun") in ("stehen", "balancieren", "scharf", "ablauf", "vermessen"):
            # Die Seite „Gelenke“ schickt scharf geschaltet alle 0,3 s torque_off: Momo würde sofort wieder stromlos
            try:
                import gelenke_werkstatt as GW
                # Wer hier einschaltet, ist mit dem Einrichten fertig: Einrichtung beenden statt ablehnen.
                # Gespeichertes bleibt, beenden verwirft nur die Live-Anzeige.
                if GW._W and GW._W[0].laeuft: GW._W[0].beenden()
            except ImportError: pass
        tun = {"stehen": lambda: l.einschalten(nur_stehen=True), "balancieren": l.balancieren, "scharf": l.scharf_schalten, "ablauf": lambda: l.pruefablauf(d.get("name")), "vermessen": lambda: l.vermessen(d.get("teil", "beine")), "anhalten": l.pause, "stromlos": l.stromlos, "einstellen": lambda: l.einstellen(d.get("stufe"), d.get("alle_richtungen"))}.get(d.get("tun"))
        if tun is None: return {"ok": False, "fehler": "unbekannt"}
        f = tun()
        if f: print(f"  Laufen ({d.get('tun')}) abgelehnt – {f}", flush=True)
        return {"ok": not f, "fehler": f, "laufen": l.zustand()}

    def a_arme(self, d):
        """Arme in die Grundstellung (Ellbogen 45° gebeugt) und dort halten. Nur auf Knopfdruck, langsam (arme.RUHE_GRAD_S)."""
        import arme as A
        a = A.AKTIV
        if a is None: return {"ok": False, "fehler": "Arme nicht verbunden"}
        if a.werk:
            try:
                import gelenke_werkstatt as GW
                if GW._W and GW._W[0].laeuft: GW._W[0].beenden()
            except ImportError: pass
        if a.werk: return {"ok": False, "fehler": "Erst auf der Seite Gelenke „Servos scharf schalten“ ausschalten"}
        if not a.eingerichtet: return {"ok": False, "fehler": "Arme sind nicht eingerichtet"}
        if not a.starten(): return {"ok": False, "fehler": "Arme lassen sich nicht einschalten (nicht alle zehn Servos melden ihre Stellung)"}
        try:
            if a.notaus(): return {"ok": False, "fehler": "Arme halten an: Das Rückenmark meldet Sturz oder Hindernis vorn (STOP). Ohne Sensor vorn: Sicherheit › „Hindernis-Sensor vorn“ ausschalten."}
        except Exception: pass
        a.ruhe()
        return {"ok": True}

    def a_trimm(self, d):
        """Lenk-Ausgleich übernehmen. d: {"wz": [je Tempo ein Wert]}. Schickt nichts ans Rückenmark."""
        if self.trimm is None: return {"ok": False, "fehler": "Lenk-Ausgleich nicht verfügbar"}
        f = self.trimm.setzen(d.get("wz"))
        return {"ok": False, "fehler": f} if f else {"ok": True, "trimm": self.trimm.zustand()}

    def a_neustart(self, d):
        self._offen(); self._stromlos()
        with self.sperre: vorher = self.bereit_t
        a = self._frage({"t": "werkstatt", "op": "neustart"})
        if a is None or not a.get("ok"): return {"ok": False, "fehler": (a or {}).get("grund") or "Rückenmark antwortet nicht"}
        ende = time.time() + 15
        while time.time() < ende:                  # systemd startet nach 2 s neu, das Laden der Runtime dauert auf dem Pi Zero
            with self.sperre:
                if self.bereit_t and self.bereit_t != vorher: return {"ok": True, "neu_gestartet": True}
            time.sleep(0.2)
        return {"ok": True, "neu_gestartet": False, "hinweis": "Gespeichert. Das Rückenmark hat sich nach 15 s noch nicht zurückgemeldet."}


_W = []


def werkstatt():
    if not _W: raise RuntimeError("Leitung zum Rückenmark fehlt (Port nicht gefunden)")
    return _W[0]
