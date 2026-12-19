#!/usr/bin/env python3
"""Laufen mit dem Controller ohne echten Momo: laufsteuerung.py über die echte Leitung in die echte Steuerung des Rückenmarks.

Aufruf (Ordner 09_code/inbetriebnahme):  python3 tests/test_laufen.py
"""
import os as _os, sys as _sys
if not _os.path.isdir(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "rueckenmark")):
    print("übersprungen: braucht Momo-Spine als Ordner „rueckenmark“ daneben (README, Installation)"); _sys.exit(0)
import contextlib, io, json, time, math, os, sys, tempfile, types

HIER = os.path.dirname(os.path.abspath(__file__))
IB = os.path.dirname(HIER)
RM = os.path.normpath(os.path.join(IB, "..", "rueckenmark"))
sys.path[:0] = [IB, RM]
sys.modules.setdefault("serial", types.SimpleNamespace(Serial=None, SerialException=Exception))

import einstellungen                  # noqa: E402
einstellungen.DATEI = os.path.join(tempfile.mkdtemp(), "einstellungen.json")
import controller as C                # noqa: E402
import gesten_dirigent as GD          # noqa: E402
import laufsteuerung as LS            # noqa: E402
import lenk_trimm                     # noqa: E402
import rueckenmark as R               # noqa: E402
import rueckenmark_leitung as RL      # noqa: E402

FEHLER = []


def check(name, ok, info=""):
    print(("  ok    " if ok else "  FEHLT ") + name + ("" if ok else f"\n        {info}"))
    if not ok: FEHLER.append(name)


class Welt:
    """Jetson 20 Hz, Rückenmark 50 Hz, Zustand 20 Hz, gemeinsame Uhr."""

    def __init__(self, laufen_frei=True, hals=None):
        self.t, self.raus, self.Z, self.funk, self.lage, self.stop, self.pi_stumm = 100.0, [], {}, True, (0, 0, 0), False, False
        self.fw, self.fuesse = R.FW, [1, 1]
        self.k = dict(dict(R.lade_konfig(os.path.join(RM, "rueckenmark.json")), policy_nur_stehen=False), laufen_frei=laufen_frei)
        self.st = R.Steuerung(self.k)
        self.trimm = lenk_trimm.LenkTrimm("/gibt/es/nicht")
        self.lt = RL.Leitung(geraet=types.SimpleNamespace(write=self._write), trimm=self.trimm)
        self.halten = set(); self.achsen = [0.0] * 8
        self.c = types.SimpleNamespace(ACHSEN_NR=C.ACHSEN_NR, LAUFEN=None, stand=lambda: {
            "verbunden": "Xbox" if self.funk else None, "achsen": list(self.achsen) if self.funk else [], "teile": sorted(self.halten) if self.funk else []})
        self.ls = LS.Laufsteuerung(self.lt, self.Z, self.c, uhr=lambda: self.t, faden=False)
        self.lz = GD.Laufzustand(self.Z, uhr=lambda: self.t)
        self.ls.geht, self.ls.hals = self.lz.befehl_gesendet, hals
        self.n, self.modi = 0, []
        self.lauf(0.2)

    def _write(self, z):
        m = json.loads(z)
        if m.get("op") == "gesundheit":
            for a in self.lt.abos if self.fw else (): a.put_nowait({"t": "werkstatt", "op": "gesundheit", "fw": self.fw})
            return
        self.raus.append(m); self.st.befehl(m, self.t)

    def lauf(self, s):
        for _ in range(round(s / 0.01)):
            self.t += 0.01; self.n += 1
            if self.n % 2 == 0:
                modus, ev = self.st.schritt(self.t, self.stop, self.lage, 80, True, fuesse=self.fuesse)
                self.modi.append(modus)
                if not self.pi_stumm:
                    for a in self.lt.abos:
                        for e in ev: a.put_nowait(e)
            if self.n % 5 == 0:
                if not self.pi_stumm:
                    self.Z.update(feet=list(self.fuesse), mode=self.st.modus, stop=self.st.stop_aktiv, fall=self.st.sturz, _t=self.t)
                self.ls.schritt()

    def bremszeit(self):
        """So lange bremst die Anfahrrampe aus rueckenmark.json von der ersten Stufe auf 0."""
        r = (self.k.get("anfahr_rampe") or {}).get("vx") or 0
        return LS.STUFEN[0] / r + 0.04 if r > 0 else 0.0

    def knueppel(self, ly=0.0, lx=0.0, rx=0.0):
        nr = C.ACHSEN_NR; self.achsen[nr["LX"]], self.achsen[nr["LY"]], self.achsen[nr["RX"]] = lx, ly, rx

    def stehen(self):
        f = self.ls.einschalten(); self.lauf(0.3); assert f is None and self.ls.art == "bereit", (f, self.ls.zustand())
        return self

    def menue(self):
        return self.ls.taste("MN")

    def gehen(self, ly=-1.0):
        self.stehen(); self.lauf(0.2); self.knueppel(ly); self.lauf(0.5)
        assert self.st.modus == "walk", self.ls.zustand()
        return self


def main():
    print("Nichts geht von selbst los (Belegung wie im Studio, 17.12.2026)")
    w = Welt(); w.knueppel(-1); w.lauf(2)
    check("ausgeschaltet: Knüppel senden nichts", w.raus == [] and w.st.modus == "torque_off")
    w = Welt(); w.knueppel(-1); w.menue(); w.lauf(3)
    check("Menü mit ausgelenktem Knüppel: stellt sich hin, läuft nicht los", w.st.modus == "stand" and "walk" not in w.modi, w.ls.zustand())
    w.knueppel(0); w.lauf(0.2); w.knueppel(-1); w.lauf(0.5)
    check("…Knüppel einmal in der Mitte, dann läuft er", w.st.modus == "walk", w.ls.zustand())
    w = Welt(); w.menue(); w.lauf(3)
    check("Menü: Beine an, steht, scharf", w.ls.art == "bereit" and w.ls.scharf and w.st.modus == "stand", w.ls.zustand())
    w.lauf(2)
    check("scharf, Knüppel in der Mitte: steht nur", "walk" not in w.modi)
    w.menue(); w.knueppel(-1); w.lauf(1)
    check("Menü noch einmal: Pause, Knüppel bewegt nichts", "walk" not in w.modi and not w.ls.scharf, w.ls.zustand())
    w.knueppel(0); w.menue(); w.lauf(0.2); w.knueppel(-1); w.lauf(0.5)
    check("Menü: weiter, läuft", w.st.modus == "walk", w.ls.zustand())
    w = Welt().gehen(); w.halten.add("VW"); w.lauf(0.5)
    check("Ansicht kurz: nichts", w.ls.art == "laufen" and w.st.modus == "walk")
    w.lauf(0.7)
    check("Ansicht 1 s gehalten: Beine stromlos", w.ls.art == "aus" and w.st.modus == "torque_off", w.ls.zustand())
    w = Welt().stehen()
    check("andere Tasten gehören im Stand ihrer Geste", not w.ls.taste("A") and not w.ls.taste("LB"))
    w = Welt(); w.funk = False
    check("ohne Controller kein Einschalten", w.ls.einschalten() and w.raus == [])
    f = w.ls.einschalten(nur_stehen=True); w.lauf(3)
    check("ohne Controller: nur hinstellen geht", f is None and w.ls.art == "bereit", (f, w.ls.zustand()))
    w.knueppel(-1); w.lauf(1)
    check("ohne Controller nur hingestellt: läuft nicht", "walk" not in w.modi)
    w = Welt(); w.stop = True; w.lauf(0.5)
    f1 = w.ls.einschalten()
    f2 = w.ls.einschalten(nur_stehen=True); w.lauf(3)
    check("STOP aktiv: Einschalten zum Laufen abgelehnt, nur hinstellen geht (16.12.2026)", f1 and "Hindernis" in f1 and f2 is None and w.ls.art == "bereit", (f1, f2, w.ls.zustand()))
    w.funk = True; w.menue(); w.lauf(0.2); w.knueppel(-1); w.lauf(1)
    check("STOP aktiv und hingestellt: läuft trotz Menü nicht", "walk" not in w.modi)
    w = Welt(); w.pi_stumm = True; w.lauf(1.5)
    check("ohne Rückenmark kein Einschalten", w.ls.einschalten() and w.raus == [])

    print("Balancieren üben, ohne Schritte (17.12.2026)")
    w = Welt(); w.funk = False
    check("balancieren erst nach dem Hinstellen", w.ls.balancieren() and w.raus == [])
    w.ls.einschalten(nur_stehen=True); w.lauf(3); w.modi.clear()
    f = w.ls.balancieren(); w.lauf(5)
    check("ohne Controller: Policy läuft mit Befehl 0 und bleibt dabei (kein Sprung in die Stehpose nach 1 s)",
          f is None and w.ls.art == "balancieren" and w.modi[-50:] == ["walk"] * 50 and w.st.geschw == (0, 0, 0)
          and all(m["vx"] == m["vy"] == m["wz"] == 0 for m in w.raus[-50:] if m.get("mode") == "walk"), (f, w.ls.zustand(), w.modi[-3:]))
    w.ls.ausschalten(); w.lauf(1.0)
    check("Aus: läuft erst aus (walk mit 0)", w.st.modus == "walk" and w.ls.art == "auslaufen")
    w.lauf(LS.AUSLAUF_S + 0.5)
    check("…dann Stehpose und aus", w.st.modus == "stand" and w.ls.art == "aus", w.ls.zustand())
    w = Welt(laufen_frei=False); w.funk = False; w.ls.einschalten(nur_stehen=True); w.lauf(3); w.modi.clear()
    w.ls.balancieren(); w.lauf(2)
    check("Laufen nicht freigegeben: bleibt in der Stehpose, Grund wird gemeldet", "walk" not in w.modi and w.ls.art == "bereit" and "laufen_frei" in (w.ls.meldung or ""), w.ls.zustand())

    print("Scharf: Momo sagt es, und er sagt, welche Taste fehlt (18.12.2026)")
    art = lambda w: (w.ls.ansage_holen() or (None, ""))[0]
    w = Welt(); w.ls.einschalten(nur_stehen=True); w.lauf(1)
    check("hingestellt: sagt, dass die Beine Strom haben", art(w) == "beine")
    check("jede Ansage nur einmal", w.ls.ansage_holen() is None)
    w.knueppel(-1); w.lauf(1); a = w.ls.ansage_holen()
    check("Knüppel ohne Menü: nennt die Menü-Taste, bewegt nichts", a and a[0] == "hinweis" and "Menü-Taste" in a[1] and "walk" not in w.modi, a)
    w.lauf(5); check("nicht dauernd", w.ls.ansage_holen() is None)
    w.menue(); w.lauf(0.3); check("Knüppel noch ausgelenkt: noch nicht scharf", not w.ls.scharf and w.ls.zustand()["wartet_mitte"])
    w.knueppel(0); w.lauf(0.2)
    check("scharf: sagt es und zeigt es", art(w) == "scharf" and w.ls.zustand()["scharf"] is True)
    w.menue(); w.lauf(0.2); check("Menü noch einmal: sagt, dass Laufen aus ist", art(w) == "aus" and w.st.modus == "stand")
    w.menue(); w.lauf(0.2); w.menue(); w.ls.schritt()
    check("schnell hin und her: meldet nie scharf, wenn er es nicht mehr ist", art(w) != "scharf")
    w = Welt(); w.knueppel(-1); w.lauf(1); a = w.ls.ansage_holen()
    check("Beine aus und Knüppel bewegt: sagt, dass die Beine aus sind", a and "Beine sind noch aus" in a[1] and w.raus == [], a)
    w = Welt(); w.ls.einschalten(nur_stehen=True); w.lauf(1); w.ls.balancieren(); w.lauf(1)
    check("Balancieren: RB, LB und A gehören dem Balancieren, es läuft weiter", all(w.ls.taste(t) for t in ("RB", "LB", "A")) and w.ls.art == "balancieren")
    w.menue(); w.lauf(LS.AUSLAUF_S + 0.5)
    check("Menü beim Balancieren: hält an und ist laufbereit, läuft nicht los", w.ls.art == "bereit" and w.ls.scharf and w.st.modus == "stand", w.ls.zustand())
    w.knueppel(-1); w.lauf(0.5); check("…dann läuft er mit dem Knüppel", w.st.modus == "walk")
    w.ls.pause(); w.lauf(3); check("Anhalten im Dashboard: steht, Beine behalten Strom, nicht mehr scharf", w.st.modus == "stand" and w.ls.art == "bereit" and not w.ls.scharf)
    w = Welt(laufen_frei=False).stehen(); w.lauf(0.2); w.ls.ansage_holen(); w.knueppel(-1); w.lauf(2); a = w.ls.ansage_holen()
    check("vom Rückenmark angehalten: sagt den Grund in Alltagssprache", a and a[0] == "halt" and "noch nicht erlaubt" in a[1], a)
    w = Welt(); check("Knopf im Dashboard wie Menü", w.ls.scharf_schalten() is None); w.lauf(3); check("…steht und ist scharf", w.ls.scharf and w.st.modus == "stand")
    w.ls.scharf_schalten(); w.lauf(0.1); check("…noch einmal: aus", not w.ls.scharf)
    w.funk = False; check("Knopf ohne Controller: abgelehnt", "Controller" in w.ls.scharf_schalten())

    print("Gesperrte Richtungen (18.12.2026)")
    for name, kn in (("rückwärts", {"ly": 1}), ("seitwärts", {"lx": 1}), ("drehen", {"rx": -1})):
        w = Welt().gehen(); w.knueppel(0); w.lauf(2)
        while w.ls.ansage_holen(): pass
        w.ls.hinweis_t = -1e9; w.modi.clear(); w.raus.clear(); w.knueppel(**kn); w.lauf(1); a = w.ls.ansage_holen()
        check(f"nur vorwärts erlaubt, Knüppel {name}: sagt, welcher Schalter fehlt, geht nicht", a and a[0] == "hinweis" and "Alle Richtungen" in a[1]
              and not any(m.get("vx") or m.get("vy") or m.get("wz") for m in w.raus if m.get("t") == "cmd"), a)
    w = Welt().gehen(); w.lauf(1)
    while w.ls.ansage_holen(): pass
    w.ls.hinweis_t = -1e9; w.knueppel(ly=-1, rx=1); w.lauf(1); check("vorwärts mit etwas Drehung: kein Hinweis, er geht", w.ls.ansage_holen() is None and w.st.modus == "walk")
    puffer = io.StringIO()
    with contextlib.redirect_stdout(puffer): w = Welt().gehen(); w.lauf(2)
    check("Protokoll nennt den Fahrbefehl einmal, mit Vorzeichen", puffer.getvalue().count("Befehl vor +0.05") == 1, puffer.getvalue()[-200:])

    print("Hochgehoben und wieder abgesetzt (18.12.2026)")
    def hoch(w, s=1.0): w.k["hochgehoben_halt"] = True; w.fuesse = [0, 0]; w.lauf(s)
    w = Welt().gehen(); hoch(w)
    check("hochgehoben: hält an", w.st.modus == "stand" and not w.ls.scharf and "Hochgehoben" in w.ls.meldung, w.ls.zustand())
    w.fuesse = [1, 1]; w.modi.clear(); w.lauf(4)
    check("abgesetzt mit gehaltenem Knüppel: läuft nicht los", "walk" not in w.modi and not w.ls.scharf, w.ls.zustand())
    w.knueppel(0); w.lauf(0.2); check("Knüppel losgelassen: wieder scharf, ohne Menü, steht", w.ls.scharf and w.st.modus == "stand" and (w.ls.ansage_holen() or ("",))[0] == "scharf", w.ls.zustand())
    w.knueppel(-1); w.lauf(0.5); check("…und läuft mit dem Knüppel", w.st.modus == "walk")
    w = Welt().gehen(); hoch(w); w.knueppel(0)
    for _ in range(6): w.fuesse = [1, 1]; w.lauf(0.6); w.fuesse = [1, 0]; w.lauf(0.2)
    check("Füße wackeln noch: nicht scharf", not w.ls.scharf); w.fuesse = [1, 1]; w.lauf(1.2); check("…ruhig am Boden: scharf", w.ls.scharf)
    w = Welt().gehen(); hoch(w, 35); w.knueppel(0); w.fuesse = [1, 1]; w.lauf(3); check("über 30 s in der Luft: bleibt aus", not w.ls.scharf and "lange" in w.ls.meldung, w.ls.zustand())
    w = Welt().gehen(); hoch(w); w.knueppel(0); w.ls.pause(); w.fuesse = [1, 1]; w.lauf(3); check("in der Luft angehalten: bleibt aus", not w.ls.scharf)
    w = Welt().gehen(); hoch(w); w.funk = False; w.lauf(0.2); w.funk = True; w.knueppel(0); w.fuesse = [1, 1]; w.lauf(3); check("Controller war weg: bleibt aus", not w.ls.scharf)
    w = Welt().gehen(); hoch(w); w.ls.stromlos(); w.fuesse = [1, 1]; w.lauf(3); check("Beine aus in der Luft: bleibt aus", w.st.modus == "torque_off" and w.ls.art == "aus")
    w = Welt(); w.ls.einschalten(nur_stehen=True); w.lauf(1); w.ls.balancieren(); w.lauf(1); hoch(w)
    check("Balancieren: hochgehoben hält an", w.st.modus == "stand" and w.ls.art == "bereit"); w.fuesse = [1, 1]; w.lauf(0.8); check("…nicht sofort beim Aufsetzen", w.ls.art == "bereit")
    w.lauf(1); check("…und wartet dann in der Stehpose auf den Knopf", w.ls.art == "bereit" and w.st.modus == "stand" and "Balancieren üben" in w.ls.meldung, w.ls.zustand())
    LS.WEITER_BALANCIEREN = True; w = Welt(); w.ls.einschalten(nur_stehen=True); w.lauf(1); w.ls.balancieren(); w.lauf(1); hoch(w); w.fuesse = [1, 1]; w.lauf(1.8); LS.WEITER_BALANCIEREN = False
    check("Mit Schalter: nach 1 s Boden balanciert er weiter", w.ls.art == "balancieren" and w.st.modus == "walk" and w.st.geschw == (0, 0, 0), w.ls.zustand())

    print("Laufen und anhalten")
    w = Welt().gehen()
    check("voller Ausschlag, erste Stufe: 0,05 m/s", w.raus[-1]["vx"] == 0.05 and w.st.geschw == (0.05, 0, 0), w.raus[-1])
    w.knueppel(-0.5); w.lauf(0.1); halb = w.raus[-1]["vx"]
    check("halber Ausschlag: langsamer, stufenlos", 0.015 < halb < 0.03, halb)
    w.knueppel(1, 1, 1); w.lauf(0.1)
    check("…der Sender schickt sofort 0", [w.raus[-1][n] for n in ("vx", "vy", "wz")] == [0, 0, 0], w.raus[-1]); w.lauf(w.bremszeit())
    check("nur vorwärts: rückwärts, seitwärts und drehen ergeben 0", w.st.geschw == (0, 0, 0))
    w.knueppel(-1); w.lauf(0.2); w.menue(); n = len(w.modi); w.lauf(0.1); sofort = w.raus[-1]; w.lauf(w.bremszeit())
    check("Menü (Pause): sofort Fahrbefehl 0, Policy läuft weiter und bremst auf 0", sofort["mode"] == "walk" and sofort["vx"] == 0 and w.st.modus == "walk" and w.st.geschw == (0, 0, 0), (sofort, w.st.geschw))
    w.lauf(3); geh = w.modi[n:].count("walk") * 0.02
    check("danach steht er (nach rund 2 s)", w.st.modus == "stand" and 1.9 < geh < 2.2 and w.ls.art == "bereit", geh)
    w.knueppel(0); w.menue(); w.lauf(0.2); w.knueppel(-1); w.lauf(0.5)
    check("Menü: läuft wieder", w.st.modus == "walk")
    w = Welt().gehen(); w.funk = False; w.lauf(0.1); sofort = w.raus[-1]; w.lauf(w.bremszeit())
    check("Controller weg: sofort Fahrbefehl 0", sofort["vx"] == 0 and w.st.geschw == (0, 0, 0)); w.lauf(3)
    check("Controller weg: steht", w.st.modus == "stand")
    w.funk = True; w.lauf(1)
    check("Controller kommt mit ausgelenktem Knüppel zurück: läuft nicht los", w.st.modus == "stand")
    w = Welt().gehen()
    check("beim Laufen ruhen die Gesten-Tasten", w.ls.taste("B") and w.ls.taste("A"))
    w.ls.ausschalten(); w.lauf(3)
    check("Anhalten im Dashboard: steht, ausgeschaltet, Servos behalten Strom", w.st.modus == "stand" and w.ls.art == "aus")
    n = len(w.raus); w.lauf(2)
    check("danach kommt nichts mehr, Tasten haben wieder ihre Belegung", len(w.raus) == n and not w.ls.taste("B"))
    w = Welt().gehen(); w.trimm.werte = lenk_trimm.START; w.lauf(0.1)
    check("Lenk-Ausgleich kommt dazu", w.raus[-1]["wz"] == 0.04 and w.st.geschw[2] == 0.04)

    print("Rückenmark und andere Seiten haben Vorrang")
    for name, tun in (("Sturz", lambda w: setattr(w, "lage", (1.4, 0, 0))), ("Lagesensor-Seite schickt torque_off", lambda w: w.lt.senden({"t": "cmd", "mode": "torque_off"})),
                      ("Servos-stromlos-Knopf", lambda w: w.ls.stromlos())):
        w = Welt().gehen(); tun(w); w.lauf(1)
        check(f"{name}: stromlos und aus", w.st.modus == "torque_off" and w.ls.art == "aus", w.ls.zustand())
        w.lage = (0, 0, 0); w.lauf(3)
        check(f"{name}: bleibt aufgerichtet stromlos", w.st.modus == "torque_off")
    w = Welt().gehen(); w.st = R.Steuerung(w.k)
    for a in w.lt.abos: a.put_nowait({"t": "ready"})
    w.lauf(3)
    check("Pi startet neu: bleibt stromlos", w.st.modus == "torque_off" and w.ls.art == "aus")
    w = Welt().gehen(); w.stop = True; w.lauf(0.5); w.stop = False; w.lauf(3)
    check("STOP vorn: steht, geht nicht von selbst weiter", w.st.modus == "stand" and w.ls.art == "bereit", w.ls.zustand())
    w = Welt().gehen(); w.pi_stumm = True; w.lauf(4)
    check("Rückmeldung fehlt: läuft aus, steht, ist aus", w.st.modus == "stand" and w.ls.art == "aus")
    w = Welt(laufen_frei=False).stehen(); w.lauf(0.2); w.knueppel(-1); w.lauf(2)
    check("Laufen nicht freigegeben: steht, Grund angezeigt", w.st.modus == "stand" and "laufen_frei" in w.ls.zustand()["meldung"], w.ls.zustand())
    w = Welt(); w.lage = (1.4, 0, 0); w.lauf(0.1); w.ls.einschalten(); w.lauf(6); w.lage = (0, 0, 0); w.lauf(3)
    check("liegt beim Einschalten: gibt auf und schaltet später nicht von selbst ein", w.st.modus == "torque_off" and w.ls.art == "aus", w.ls.zustand())

    for fw in ("1.3.2", None):
        w = Welt(); w.fw = fw; w.ls.einschalten(); w.lauf(3)
        check(f"Rückenmark {fw}: schaltet nicht ein, kein Fahrbefehl geht raus", w.ls.art == "aus" and w.raus == [] and "zu alt" in w.ls.meldung, w.ls.zustand())
    w = Welt().gehen()
    for a in w.lt.abos: a.put_nowait({"t": "event", "name": "walk_abgebrochen", "grund": "Lagesensor ohne neue Werte"})
    w.st.sperre = "ausfall"; w.lauf(1)
    check("walk_abgebrochen: steht, Grund angezeigt, geht nicht von selbst weiter", w.st.modus == "stand" and "Lagesensor" in w.ls.meldung, w.ls.zustand())

    print("Hals und Gesten")
    h = types.SimpleNamespace(da=False, an=True); h.laufbereit = lambda: h.da
    w = Welt(hals=h).stehen(); w.lauf(0.2); w.knueppel(-1); w.lauf(1)
    check("Hals noch nicht gerade: wartet im Stand, Kopf bekommt den Laufzustand", w.st.modus == "stand" and w.lz() == 0.0)
    h.da = True; w.lauf(0.3); check("Hals gerade: läuft", w.st.modus == "walk")
    w.ls.anhalten(); w.lauf(2.5)
    check("Geste hält an (in unter 3 s), kein Weiterlaufen ohne Menü", w.st.modus == "stand" and w.lz() is None and w.ls.art == "bereit")
    h.da = False; w.knueppel(0); w.menue(); w.lauf(0.2); w.knueppel(-1); w.lauf(5)
    check("Hals kommt nie: läuft nicht", w.st.modus == "stand" and "Hals" in w.ls.zustand()["meldung"])

    h.da, h.an = True, False; w.knueppel(0); w.lauf(0.2); w.menue(); w.lauf(0.2); w.knueppel(-1); w.lauf(1)
    check("Hals stromlos: läuft nicht", w.st.modus == "stand" and "stromlos" in w.ls.zustand()["meldung"], w.ls.zustand())
    w = Welt(); kopf = R.KopfVomJetson()
    w.ls.kopf_melden({"neck_pitch": 0.0, "head_pitch": math.radians(-10), "head_yaw": 0.2, "head_roll": 0.0}); m = w.raus[-1]
    check("Kopf-Meldung: das Rückenmark nimmt sie an", kopf.melden(m, 1.0) == [] and abs(kopf.ist["head_pitch"] + 0.1745) < 1e-3 and kopf.ist["head_yaw"] == 0.2, (m, kopf.ist))
    w.lt.g.write = lambda z: 1 / 0; w.ls.kopf_melden({"neck_pitch": 0.0})
    check("Kopf-Meldung: Fehler der Leitung hält den Kopf nicht an", w.ls.kopf_fehler == "ZeroDivisionError")

    print("Tempo")
    f = LS.fahrbefehl
    check("Vorzeichen: vorn, links, linksherum sind +", [f(*k, 0.15, True) for k in ((0, -1, 0), (-1, 0, 0), (0, 0, -1), (0, 1, 0), (1, 0, 0), (0, 0, 1))]
          == [(0.15, 0, 0), (0, 0.11, 0), (0, 0, 1.0), (-0.15, 0, 0), (0, -0.11, 0), (0, 0, -1.0)])
    check("rückwärts weniger Drehung: 0,67 bis −0,10, 0,4 bei −0,15, dazwischen linear; vorwärts und auf der Stelle voll",
          [round(LS.drehgrenze(v), 3) for v in (0.15, 0, -0.01, -0.10, -0.125, -0.15)] == [1.0, 1.0, 0.67, 0.67, 0.535, 0.4]
          and f(0, 0, -1, 0.15, True)[2] == 1.0 and f(0, -1, 1, 0.15, True) == (0.075, 0, -0.5))
    for stufe in LS.STUFEN:
        alle = [f(x / 10, y / 10, r / 10, stufe, True) for x in range(-10, 11) for y in range(-10, 11) for r in range(-10, 11)]
        check(f"Stufe {stufe}: kein Knüppelstand über den Grenzen", all(abs(a) <= stufe and abs(b) <= 0.11 and abs(c) <= LS.drehgrenze(a) + 3e-4 for a, b, c in alle))
    check("Totzone und NaN ergeben 0", LS.knueppel(float("nan")) == 0 and f(0.15, 0.1, -0.1, 0.15, True) == (0, 0, 0))
    w = Welt().stehen()
    check("höchstens 0,15", w.ls.einstellen(0.2, False) and w.ls.einstellen(True, False) and w.ls.einstellen(0.15, False) is None)
    w = Welt().gehen(); check("Stufe nicht im Laufen ändern", w.ls.einstellen(0.15, True) and w.ls.stufe == 0.05)

    print("Prüfablauf und Servoleitung (18.12.2026)")
    def ablauf(name):
        w = Welt(); w.ls.einschalten(nur_stehen=True); w.lauf(0.5); ab = len(w.raus); f = w.ls.pruefablauf(name); return w, ab, f
    for name, v in (("A", (0.05, 0, 0)), ("B", (0, 0.04, 0)), ("C", (0, 0, 0.3))):
        w, ab, f = ablauf(name); w.lauf(27); walk = [(m["vx"], m["vy"], m["wz"]) for m in w.raus[ab:] if m["mode"] == "walk"]
        folge = [x for i, x in enumerate(walk) if i == 0 or x != walk[i - 1]]
        check(f"Ablauf {name}: null, hin, null, zurück, null, dann stand", f is None and folge == [(0, 0, 0), v, (0, 0, 0), tuple(-x for x in v), (0, 0, 0)] and 24.8 < len(walk) * 0.05 < 25.4
              and w.ls.art == "bereit" and w.st.modus == "stand" and not w.ls.scharf, (f, folge, len(walk), w.ls.zustand()))
    w, _, _ = ablauf("A"); w.lauf(7); w.knueppel(-1); w.lauf(0.2)
    check("Knüppel bricht ab und fährt nicht", w.ls.art == "auslaufen" and not w.ls.ablauf and w.raus[-1]["vx"] == 0, w.ls.zustand())
    w.lauf(2.5); check("…danach steht er, nicht scharf", w.ls.art == "bereit" and w.st.modus == "stand" and not w.ls.scharf, w.ls.zustand())
    w, _, _ = ablauf("A"); w.lauf(7); w.ls.taste("A"); w.lauf(0.1); check("jede Taste bricht ab", w.ls.art == "auslaufen" and not w.ls.ablauf)
    w, _, _ = ablauf("A"); w.lauf(7); w.ls.pause(); w.lauf(0.1); check("„Anhalten“ bricht ab", w.ls.art == "auslaufen" and not w.ls.ablauf)
    w, _, _ = ablauf("A"); w.lauf(7); w.stop = True; w.lauf(0.3); w.stop = False; w.lauf(3)
    check("STOP: steht sofort und geht nicht von selbst weiter", w.ls.art == "bereit" and w.st.modus == "stand" and not w.ls.ablauf, w.ls.zustand())
    w = Welt(); check("aus dem stromlosen Zustand abgelehnt", w.ls.pruefablauf("A") and w.ls.pruefablauf("X") and w.raus == [])
    w = Welt().stehen(); w.lauf(0.2); check("scharf am Controller: abgelehnt", w.ls.scharf and bool(w.ls.pruefablauf("A")))
    w = Welt(); w.ls.einstellen(0.10, True); n = Welt()
    check("Alle Richtungen überlebt den Neustart, Tempo fängt klein an, nichts geht los", n.ls.alle_richtungen and n.ls.stufe == 0.05 and n.ls.art == "aus" and n.raus == [])
    w.ls.einstellen(0.05, False); check("…auch ausgeschaltet", not Welt().ls.alle_richtungen)
    w = Welt(); w.ls.einschalten(nur_stehen=True); w.pi_stumm = True; w.lauf(1.5)
    check("keine Antwort beim Aufstehen: torque_off, nicht nur „aus“", w.ls.art == "aus" and w.st.modus == "torque_off" and w.raus[-1]["mode"] == "torque_off", w.ls.zustand())
    check("…ohne Verbindung kein Modus", w.ls.zustand()["modus"] is None); w.pi_stumm = False; w.lauf(0.2)
    check("…wieder da: alte Meldung weg", w.ls.zustand()["meldung"] == "" and w.ls.zustand()["modus"] == "torque_off", w.ls.zustand())
    w = Welt(); w.ls.einschalten(nur_stehen=True); w.Z["bus"] = False; w.lauf(2); art = w.ls.art; w.lauf(4)
    check("ohne Servoleitung nie „Steht“, nach 5 s stromlos", art == "aufstehen" and w.ls.art == "aus" and w.st.modus == "torque_off" and "Beinservos" in w.ls.meldung, (art, w.ls.zustand()))
    check("…Hinstellen mit Grund abgelehnt", "Beinservos" in (w.ls.einschalten(nur_stehen=True) or ""))
    w = Welt(); w.ls.einschalten(nur_stehen=True); w.lauf(0.5); w.ls.ansage_holen(); w.Z["bus"] = False; w.lauf(1); kurz = w.ls.ansage_holen(); w.lauf(2)
    check("Leitung reißt im Stehen: erst nach 2 s gemeldet, kein torque_off", kurz is None and "Beinservos" in (w.ls.ansage_holen() or ("", ""))[1] and w.st.modus == "stand" and w.ls.zustand()["bus"] is False)
    check("Klartext nennt den fehlenden Teil", "Beinservos" in LS.klartext("Servo-Bus fehlt: x") and "Lagesensor" in LS.klartext("Lagesensor liefert nichts") and "Laufprogramm" in LS.klartext("Laufpolicy nicht geladen"))

    print("Echte Ereignisse des Controllers")
    w = Welt(); gesendet = []
    C.LAUFEN, C.AKTION = w.ls.taste, gesendet.append; w.c.stand = C.stand
    C.STAND.update(verbunden="Xbox", teile=[], achsen=[0.0] * 8)
    gesten = []; C.GESTIK = lambda n: gesten.append(n) or (True, None)
    C.ausloesen("MN"); w.lauf(3)
    check("Menü über controller.ausloesen: steht und ist scharf, kein Satz", w.ls.art == "bereit" and w.ls.scharf and gesendet == [], w.ls.zustand())
    C.ausloesen("X"); time.sleep(0.2)
    check("X im Stand: Geste „Begrüßen“ wie im Studio", gesten == ["Begrüßen"], gesten)
    C.STAND.update(teile=["VW"]); w.lauf(1.2)
    check("Ansicht gehalten über den echten Controller-Stand: stromlos", w.ls.art == "aus" and w.st.modus == "torque_off", w.ls.zustand())
    C.STAND.update(teile=[])

    print("\n" + ("ALLES GRÜN" if not FEHLER else f"{len(FEHLER)} FEHLT: " + "; ".join(FEHLER)))
    return 1 if FEHLER else 0


if __name__ == "__main__": sys.exit(main())
