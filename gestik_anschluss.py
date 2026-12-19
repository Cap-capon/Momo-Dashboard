#!/usr/bin/env python3
"""gestik_anschluss.py – hängt den Gesten-Dirigenten (gesten_dirigent.py) in Momos Gehirn ein: gespraech.py, Dashboard
(momo_blick.py, Seite /gesten) und Controller (Belegung „gestik“).

. Alle vier Auslöser
(Sprache, Dashboard, Controller, Gehirn) gehen durch Dirigent.befehl() und damit durch dieselben Prüfungen (Not-Aus, Schlaf,
Arme eingerichtet, Arm-Gesten nur im Stand, beim Gehen nur Kopf). Hier steht nur die Verdrahtung, damit gespraech.py (11 000 Zeilen)
an wenigen Stellen je eine Zeile bekommt:
  Körper.__init__          koerper.arme = gestik_anschluss.arme_finden(ausser=(Antennen-Port, Hals-Port))
  Start (nach dem Hals)    gestik_anschluss.einrichten(koerper, wach=…, ereignis=E, werkzeuge_fern=WERKZEUGE_FERN, controller=…, blick=…)
  _hoere                   if gestik_anschluss.sprache(self, text, t_ende): return
  werkzeug("geste")        return gestik_anschluss.gehirn(self, args)
  _auftakt                 gestik_anschluss.auftakt(self) (Geste des Gehirns startet mit dem ersten Ton)
  einschlafen/aus_haltung  gestik_anschluss.stopp() / gestik_anschluss.aus()

Am echten Momo bewegt sich dadurch erst etwas, wenn Kopf bzw. Arme im Dashboard angelernt sind (momo_gelenke.json): Arme ohne
Einrichtung bleiben stromlos, eingeschaltete Arme halten beim Start nur ihre gelesene Stellung (kein Sprung, keine eigene Bewegung).
"""
import os, random, re, threading, time

import gesten_dirigent as GD

ARME_AN = os.environ.get("MOMO_ARME", "1") != "0"     # MOMO_ARME=0: Arme gar nicht ansprechen
DIRIGENT = [None]
_E = [None]                                          # ereignis(art, text) der Live-Ansicht


def _ereignis(art, text):
    if _E[0] is not None:
        try: _E[0](art, text)
        except Exception: pass


def arme_finden(ausser=()):
    """Arm-Bus suchen und die Arme lesen (nur ping und Stellung lesen, kein Drehmoment). → arme.Arme oder None."""
    if not ARME_AN: return None
    try:
        import arme as A
        p = None
        for _ in range(3):                             # beim Hochfahren antwortet ein Bus manchmal erst beim zweiten Mal
            p = A.port_finden(ausser=[x for x in ausser if x])
            if p: break
            time.sleep(0.5)
        if not p:
            print("  Arme: kein Bus-Adapter mit den IDs 50–54/60–64 gefunden, keine Arm-Gesten", flush=True); return None
        a = A.Arme(p)
        print(f"  Arme: Adapter {p}, antworten {len(a.da)}/10, " + ("eingerichtet" if a.eingerichtet else "nicht eingerichtet, bleiben stromlos"), flush=True)
        return a
    except (SystemExit, Exception) as e:              # feetech.Bus beendet bei einem Port-Fehler mit SystemExit
        print("  Arme nicht verfügbar:", repr(e)[:100], flush=True); return None


def einrichten(koerper, wach=lambda: True, ereignis=None, werkzeuge_fern=None, controller=None, blick=None, zustand=None, uhr=time.monotonic):
    """Dirigent bauen und überall einhängen. → Dirigent oder None (weder Kopf noch Arme noch Antennen da).
    zustand/uhr nur für Tests (sonst rueckenmark_leitung.ZUSTAND und time.monotonic)."""
    _E[0] = ereignis
    hals, arme, ant = getattr(koerper, "hals", None), getattr(koerper, "arme", None), getattr(koerper, "ant", None)
    if hals is None and arme is None and ant is None:
        print("  Gesten: weder Kopf noch Arme noch Antennen da, keine Gesten", flush=True); return None
    if zustand is None and blick is None:            # ohne Dashboard liest niemand das Rückenmark mit: Not-Aus/Sturz wären unsichtbar
        try:
            import momo_blick
            momo_blick.rueckenmark_mithoeren()
        except Exception as e: print("  Gesten: Rückenmark-Leitung nicht gestartet:", repr(e)[:100], flush=True)
    lz = GD.Laufzustand(zustand, uhr=uhr)
    try:                                             # Schalter „Im Ständer“, übersteht den Neustart
        import einstellungen
        GD.IM_STAENDER[0] = bool(einstellungen.wert("im_staender", False))
        einstellungen.HAKEN["im_staender"] = lambda v: GD.IM_STAENDER.__setitem__(0, bool(v))
        if GD.IM_STAENDER[0]: print("  Gesten: Schalter „Im Ständer“ an (Arme auch bei stromlosen Beinen)", flush=True)
    except Exception as e: print("  Gesten: Ständer-Schalter nicht gelesen:", repr(e)[:80], flush=True)
    import bewegung_werkstatt as BW
    lauf = BW._W[0].lauf if BW._W else None        # ohne Leitung zum Rückenmark: None
    if lauf:
        lauf.hals, lauf.geht = hals, lz.befehl_gesendet
        if hals is not None: hals.lauf_art = lambda: lauf.art     # Balancieren ≠ Gehen für die Kopfhaltung
        if hals is not None: hals.melden = lauf.kopf_melden
    if hals is not None: hals.laeuft = lz            # Geh-Regel des Kopfes (Hals 0°, Rollen ±15°), sobald das Rückenmark „walk“ meldet
    if arme is not None and arme.eingerichtet:
        try:
            if arme.starten(): print("  Arme: eingeschaltet, halten ihre Stellung", flush=True)
        except Exception as e: print("  Arme: nicht eingeschaltet:", repr(e)[:100], flush=True)

    def gesicht(ausdruck):
        roh = getattr(koerper, "roh", None)
        if roh is None: return
        roh(ausdruck, immer=True); _ereignis("gesicht", ausdruck)

    def melden(s):
        print(s, flush=True); _ereignis("info", s.strip())

    d = GD.Dirigent(hals=hals, arme=arme, antennen=ant, gesicht=gesicht, laeuft=lz, notaus=lz.notaus, kopf_halt=lz.kopf_halt, steht=lz.steht,
                    wach=wach, anhalten=lauf.anhalten if lauf else None, melden=melden, uhr=uhr,
                    lauf_art=(lambda: lauf.art) if lauf else (lambda: None))
    DIRIGENT[0] = d
    if werkzeuge_fern is not None and not any(w["function"]["name"] == "geste" for w in werkzeuge_fern):
        werkzeuge_fern.append(GD.gehirn_werkzeug(d.namen()))
    if werkzeuge_fern is not None and not any(w["function"]["name"] == "bewegen" for w in werkzeuge_fern):
        import gelenk_bewegen
        werkzeuge_fern.append(gelenk_bewegen.werkzeug())       # einzelne Gelenke
    if controller is not None: controller.GESTIK = _controller
    if blick is not None: blick.GESTIK = d
    teile = [n for n, x in (("Kopf", hals), ("Arme", arme if (arme and arme.an) else None), ("Antennen", ant)) if x is not None]
    print(f"  Gesten: {len(d.gesten)} bereit ({', '.join(teile) or 'nur Gesicht'})", flush=True)
    return d


def _controller(name):
    d = DIRIGENT[0]
    return d.befehl(name, "controller") if d is not None else (False, "keine Gesten")


# „Hör auf zu tanzen“, „nicht mehr tanzen“: Ruhe, auch wenn der Satz verneint ist (gleiches Muster wie musik.TANZ_AUS)
TANZ_AUS = re.compile(r"\b(hör|hoer|hören|hoeren)\w*\s+(doch\s+|mal\s+|bitte\s+|jetzt\s+)*auf\b.{0,15}\btanz|\b(nicht|kein\w*|nie)\b(\s+mehr)?\s+(\w+\s+)?tanz|\btanz\w*\s+(nicht|mehr nicht|aufhören|aufhoeren)\b|\bgenug getanzt\b|\bstop+\w*\s+danc|\bno more danc|\bdon'?t danc", re.I)
MIT_WORTEN = ("Hallo",)              # bei diesen Bitten spricht Momo auch (Gruß an Oma): Geste starten, Satz geht weiter ans Gehirn


def sprache(momo, text, t_ende=None):
    """Schneller Weg für kurze Befehle („nick mal“, „wink mal“, „gib mir die Hand“, „hör auf“) ohne Sprachmodell.
    → True, wenn der Satz damit erledigt ist (sonst geht er normal weiter, z. B. „sag hallo zu Oma“)."""
    d = DIRIGENT[0]
    if d is None: return False
    tanz_aus = tanz_aus_bitte(text, d)
    try:                                               # einzelne Gelenke
        import gelenk_bewegen as B
        w_ = None if tanz_aus else B.aus_text(text)
    except Exception as e: w_ = None; print("  Gelenke:", repr(e)[:80], flush=True)
    try: bein_ = None if tanz_aus else B.bein_aus_text(text)
    except Exception: bein_ = None
    if bein_:                                          # Beingelenk nur über „wackeln“ des Rückenmarks
        ok, grund = bein_wackeln(bein_)
        _ereignis("werkzeug", f"Bein {bein_}" + ("" if ok else f": {grund}"))
        momo.aktiv = time.monotonic()
        satz = f"Okay, ich bewege {grund} ein bisschen." if ok else grund.rstrip(".") + "."
        try: momo.sprechen(satz, auftakt="neugierig" if ok else "verlegen", mensch=text, t_ende=t_ende, woertlich=True)
        except Exception as e: print("  Bein: Antwort nicht gesprochen:", repr(e)[:80], flush=True)
        return True
    if w_:
        ok, grund = d.bewegung(B.geste(w_), "sprache")
        _ereignis("werkzeug", "Gelenke bewegen" + ("" if ok else f": {grund}"))
        momo.aktiv = time.monotonic()
        if not ok:
            try: momo.sprechen(grund.rstrip(".") + ".", auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True)
            except Exception as e: print("  Gelenke: Antwort nicht gesprochen:", repr(e)[:80], flush=True)
        return True
    name = "Ruhe" if tanz_aus else GD.befehl_aus_text(text)
    if not name: return False
    if tanz_aus:                                       # immer: Tanz-Abschnitt endet, er tanzt TANZ_RUHE_S nicht von selbst weiter
        ok, grund = d.befehl("Ruhe", "sprache")
        _ereignis("werkzeug", "Tanzen aus" + ("" if ok else f": {grund}"))
        momo.aktiv = time.monotonic()
        return True
    if name == "Ruhe" and not d.beschaeftigt() and not (d.arme_bereit() and not d.arme.in_ruhe()):
        return False                                   # „hör auf“ ohne laufende Geste: gilt etwas anderem (Musik, Reden …)
    if name in MIT_WORTEN:
        ok, grund = d.befehl(name, "sprache")
        if not ok and not grund.startswith(("Not-Aus", "Momo schläft")):
            ok, grund = d.befehl("Begrüßen", "sprache")                      # ohne Arme oder beim Gehen: Gruß mit Kopf und Antennen
        _ereignis("werkzeug", f"Geste {name}" + ("" if ok else f": {grund}"))
        return False
    ok, grund = d.befehl(name, "sprache")
    _ereignis("werkzeug", f"Geste {name}" + ("" if ok else f": {grund}"))
    momo.aktiv = time.monotonic()
    if not ok:
        try: momo.sprechen(grund.rstrip(".") + ".", auftakt="verlegen", mensch=text, t_ende=t_ende, woertlich=True)
        except Exception as e: print("  Geste: Antwort nicht gesprochen:", repr(e)[:80], flush=True)
    return True


def bein_wackeln(n, uhr=time.monotonic):
    """Ein Beingelenk ein Stück hin und zurück über das Rückenmark (op wackeln). Nur auf Zuruf. → (ok, Grund/Name)."""
    import gelenk_bewegen as B, sys as _s
    try:
        import rueckenmark_leitung as RL
        z = RL.ZUSTAND
    except Exception: z = None
    bw_ = _s.modules.get("bewegung_werkstatt")
    lauf = bw_._W[0].lauf if bw_ is not None and getattr(bw_, "_W", None) else None
    try:
        import koerpergefuehl as K
        werk = K.werkstatt_laufend()
    except Exception: werk = None
    ok, grund = B.bein_pruefen(n, z, uhr(), bool(GD.IM_STAENDER[0]), getattr(lauf, "art", None), werk)
    if not ok: print(f"  Bein {n} nicht bewegt: {grund}", flush=True); return False, grund
    if lauf is None or getattr(lauf, "leitung", None) is None: return False, "Keine Leitung zum Rückenmark"
    lauf.leitung.senden({"t": "werkstatt", "op": "wackeln", "gelenk": n, "grad": B.BEIN_GRAD, "tempo_grad_s": B.BEIN_TEMPO_GRAD_S})
    print(f"  Bein: {n} wackelt ({B.BEIN_GRAD:g}°, {B.BEIN_TEMPO_GRAD_S:g} °/s, auf Zuruf)", flush=True)
    return True, grund


def bewegen_gehirn(momo, args):
    """Werkzeug „bewegen“ des Gehirns: einzelne Gelenke (gelenk_bewegen). → "ok" oder ehrlicher Grund fürs Modell."""
    import gelenk_bewegen as B
    d = DIRIGENT[0]
    if d is None: return "NICHT gemacht: Kopf und Arme sind nicht verbunden. Sag das ehrlich."
    w = (args or {}).get("stufen") or (args or {}).get("gelenke") or {}
    if isinstance(w, dict): w = [w]
    if not isinstance(w, list) or not all(isinstance(x, dict) for x in w):
        return "NICHT gemacht: gelenke muss {gelenk: Grad} sein, stufen eine Liste davon."
    stufen, fehler = [], []
    for x in w[:8]:
        sauber, f = B.wunsch_pruefen(x); fehler += f
        if sauber: stufen.append(sauber)
    g = B.geste(stufen, (args or {}).get("halten_s"))
    if g is None: return "NICHT gemacht: " + ("; ".join(fehler) or "kein Gelenk angegeben") + ". Sag ehrlich, dass du es nicht machst."
    ok, grund = d.bewegung(g, "gehirn")
    _ereignis("werkzeug", "Gelenke bewegen" + ("" if ok else f": {grund}"))
    if not ok:
        print(f"  Gelenke (Gehirn) nicht bewegt: {grund}", flush=True)
        return f"NICHT gemacht: {grund}. Sag ehrlich, dass du es gerade nicht machst und warum. Behaupte nie, du tust es."
    return "ok" + (f" (nicht verstanden: {'; '.join(fehler)})" if fehler else "") + f", fährt hin, hält {g['dauer']:.0f} s insgesamt, dann Grundstellung"


VORMERKEN_S = 8.0                  # so lange wartet eine Geste des Gehirns auf den ersten Ton, danach verfällt sie


def gehirn(momo, args):
    """Werkzeug „geste“ des Gehirns. Erst prüfen (der Grund geht ans Modell zurück). Kommt der erste Ton der Antwort noch,
    startet die Geste mit ihm (auftakt); ist er schon da oder spricht Momo nicht, sofort."""
    d = DIRIGENT[0]
    if d is None: return "Du kannst gerade keine Gesten machen (Kopf, Arme und Antennen sind nicht verbunden)."
    name = str((args or {}).get("name", "") or "").strip()
    if name != "Ruhe" and name not in d.gesten: return f"Die Geste {name} gibt es nicht."
    ok, grund = d.pruefen(name, "gehirn")
    if not ok:
        _ereignis("werkzeug", f"Geste {name} (Gehirn): {grund}")
        print(f"  Geste {name} (Gehirn) nicht gemacht: {grund}", flush=True)
        # am Gerät: „Hebe deinen rechten Arm“ → Geste abgelehnt, Momo sagte trotzdem „Ich hebe ihn jetzt“. Darum deutlich:
        return f"NICHT gemacht: {grund}. Sag ehrlich, dass du es gerade nicht machst und warum. Behaupte nie, du tust es."
    _ereignis("werkzeug", f"Geste {name} (Gehirn)")
    spricht = getattr(momo, "in_antwort", False) and getattr(momo, "stimme", None) is not None
    if spricht and getattr(momo, "t_ton", None) is None:
        vor = (name, time.monotonic())
        momo.rede_gestik = vor
        def spaet():                                   # kam kein Ton (nur Werkzeug, Stumm-Modus): dann eben ohne Stimme
            if getattr(momo, "rede_gestik", None) is vor:
                momo.rede_gestik = None
                try: d.befehl(name, "gehirn", gesicht=not getattr(momo, "in_antwort", False))
                except Exception as e: print("  Geste:", repr(e)[:80], flush=True)
        t_ = threading.Timer(VORMERKEN_S / 2, spaet); t_.daemon = True; t_.start()
        return "ok"
    ok, grund = d.befehl(name, "gehirn", gesicht=not spricht)
    if not ok: print(f"  Geste {name} (Gehirn) nicht gemacht: {grund}", flush=True)
    return "ok" if ok else f"NICHT gemacht: {grund}. Sag ehrlich, dass du es gerade nicht machst und warum. Behaupte nie, du tust es."


def auftakt(momo):
    """Beim ersten Ton: vorgemerkte Geste des Gehirns starten (das Gesicht zeigt dabei weiter Gefühl und Mund).
    → True, wenn sie läuft (dann lässt _auftakt die eigene Antennen-Geste und das Kopfnicken weg)."""
    vor, momo.rede_gestik = getattr(momo, "rede_gestik", None), None
    if not vor: vor, momo.gestik_vor = getattr(momo, "gestik_vor", None), None   # Hand anbieten (Begegnung)
    d = DIRIGENT[0]
    if not vor or d is None: return False
    name, t = vor if isinstance(vor, tuple) else (vor, time.monotonic())
    if time.monotonic() - t > VORMERKEN_S: return False
    try: return d.befehl(name, "gehirn", gesicht=False)[0]
    except Exception as e: print("  Geste:", repr(e)[:80], flush=True); return False


def stopp():
    """Einschlafen: laufende Geste sanft beenden (Kopf und Arme mit Rampe in die Grundstellung)."""
    d = DIRIGENT[0]
    if d is not None:
        try: d.stopp()
        except Exception as e: print("  Geste: stopp", repr(e)[:80], flush=True)


def aus(koerper=None):
    """Ausschalten: Geste beenden, Arme langsam in die Grundstellung (Drehmoment bleibt, sonst fallen sie)."""
    stopp()
    d = DIRIGENT[0]
    arme = (d.arme if d is not None else None) or getattr(koerper, "arme", None)
    if arme is not None and getattr(arme, "an", False):
        try: arme.aus()
        except Exception as e: print("  Arme: aus", repr(e)[:80], flush=True)


def dashboard_daten():
    d = DIRIGENT[0]
    if d is None: return {"fehlt": True, "gesten": [], "lage": None}
    return {"fehlt": False, "gesten": d.liste(), "lage": d.lage()}


def dashboard_aktion(aktion, daten):
    """POST /gesten/<aktion>: ausloesen {name} oder ruhe. → {"ok", "grund"}."""
    d = DIRIGENT[0]
    if d is None: return {"ok": False, "grund": "Gesten sind gerade nicht da (Kopf, Arme und Antennen nicht verbunden)."}
    if aktion == "ruhe":
        ok, grund = d.befehl("Ruhe", "dashboard"); return {"ok": ok, "grund": grund}
    if aktion == "staender":                           # Schalter „Im Ständer“: speichern (übersteht Neustart), HAKEN setzt ihn sofort
        import einstellungen, bewegung_werkstatt as BW
        an = bool((daten or {}).get("an"))
        if BW._W:                                      # derselbe Schalter wie „Im Ständer / Auf dem Boden“ auf der Seite Bewegung
            r = BW._W[0].a_ort({"ort": "staender" if an else "boden"})
            if not r["ok"]: return {"ok": False, "grund": r["fehler"]}
        f = einstellungen.setzen({"im_staender": an})
        if f: return {"ok": False, "grund": f}
        GD.IM_STAENDER[0] = an
        return {"ok": True, "grund": "Im Ständer: an. Arme gehen jetzt auch bei stromlosen Beinen." if an else "Im Ständer: aus. Arme gehen nur, wenn Momo steht."}
    if aktion == "ausloesen":
        name = str((daten or {}).get("name", "") or "")[:60]
        if name not in d.gesten: return {"ok": False, "grund": "Diese Geste gibt es nicht."}
        ok, grund = d.befehl(name, "dashboard")
        return {"ok": ok, "grund": grund}
    return {"ok": False, "grund": "unbekannte Aktion"}


# ───────────────────────── Tanzen zur Musik ─────────────────────────
# „kann Momo dann auch selbstständig die Arme heben und auch tanzen, wenn er Musik hört?“ Auf jedem Schlag (musik.py findet den Takt,
# gespraech.tanz_schlag/raum_schlag) startet hier zu Beginn eines Abschnitts eine Tanzfigur aus gesten_echt.json (Gruppe „Tanzen“, in
# gesten.py mit 0,5 s je Schlag notiert), auf den gefundenen Takt gestreckt. Antennen und Display tanzen wie bisher über gespraech.py.
#   Im Stand und mit eingerichteten Armen: Kopf und Arme. Beim Gehen, ohne Arme oder wenn er nicht sicher steht: nur der Kopf (dieselbe
#   Figur ohne Arme). Die Beine tanzen nicht: Stehen und Laufen gehören der Policy auf dem Rückenmark (Losgehen nur auf Auslöser).
#   Eigene Musik und Musik im Raum = Momo entscheidet selbst (Quelle „gehirn“: nur wach und im Stand, beim Gehen nur Kopf); „tanz mal“ =
#   Sprache. Nach „hör auf“ tanzt er TANZ_RUHE_S nicht von selbst weiter (gesten_dirigent).
# Schnellere Musik als 120 je Minute macht die Figur kleiner (Ausschlag × f², f = Schlag / 0,5 s), damit Tempo und Beschleunigung nicht
# steigen; die Grenzen von hals.py/arme.py gelten am Gerät ohnehin in jedem Takt.
TANZ_BASIS_S = 0.5
TANZ_FIGUREN = ("Tanzen Arme Schwingen", "Tanzen Arme Pumpen", "Tanzen Arme Seite", "Tanzen Arme Jubel")
TANZ_SCHLAG_MIN_S = 0.33               # noch schnellere Schläge (über 180 je Minute) kommen von musik.py nicht; zur Sicherheit
_TANZ = {"bis": -1, "figur": None, "i_alt": None}
_TANZ_L = threading.Lock()


def tanz_figur(g, periode, ruhe, mit_armen=True, name=None):
    """Tanzfigur g (aus gesten_echt.json) auf den Schlag periode (s) strecken. mit_armen=False: Arme bleiben in der Grundstellung.
    Antennen bleiben immer in Ruhe (die tanzen über antennen.tanzschritt). → neue Geste (dict) mit name, bilder, fps, dauer."""
    f = max(TANZ_SCHLAG_MIN_S, float(periode)) / TANZ_BASIS_S
    amp = min(1.0, f * f)
    bilder = []
    for q in g["bilder"]:
        b = {}
        for n, v in q.items():
            r = ruhe.get(n, 0.0)
            b[n] = r if (n.startswith("antenne") or (n.startswith("arm_") and not mit_armen)) else r + (v - r) * amp
        bilder.append(b)
    mit = bool(mit_armen and g.get("arme"))
    return dict(g, name=(name or "Tanzen") + ("" if mit else " (Kopf)"), bilder=bilder, fps=g.get("fps", 30) / f, dauer=g["dauer"] * f,
                arme=mit, beim_gehen=not mit, display=None)


def tanz_schlag(i, periode, quelle="gehirn", d=None, wahl=random.choice):
    """Auf Schlag i (bei schneller Musik schon jeder zweite, periode verdoppelt): am Anfang eines Abschnitts die nächste Figur starten.
    → (ok, Grund) wenn ein Abschnitt gestartet wurde, sonst None."""
    d = d if d is not None else DIRIGENT[0]
    if d is None or periode is None or periode <= 0: return None
    with _TANZ_L: return _tanz_schlag(i, periode, quelle, d, wahl)


def _tanz_schlag(i, periode, quelle, d, wahl):
    _TANZ["t"] = d.uhr()
    if _TANZ["i_alt"] is not None and i < _TANZ["i_alt"]: _TANZ["bis"] = -1       # neues Lied/neuer Takt: Zählung beginnt neu
    _TANZ["i_alt"] = i
    if i < _TANZ["bis"]: return None
    figuren = [n for n in TANZ_FIGUREN if n in d.gesten]
    if not figuren: return None
    andere = [n for n in figuren if n != _TANZ["figur"]] or figuren
    name = wahl(andere)
    g, ruhe = d.gesten[name], getattr(d, "ruhe", None) or _ruhe(d)
    arme = d.arme_bereit() and d.laeuft() is None and bool(d.steht())
    ok, grund = d.tanzen(tanz_figur(g, periode, ruhe, mit_armen=arme, name=name), quelle)
    if ok:
        _TANZ["figur"] = name
        _TANZ["bis"] = i + max(1, int(round(g["dauer"] / TANZ_BASIS_S)) - 1)  # die Figur endet in Ruhe auf dem letzten Schlag: dort die nächste
    else:
        _TANZ["bis"] = i + 4                   # geht gerade nicht (spricht, beschäftigt, Not-Aus): in vier Schlägen wieder fragen
    return ok, grund


def _ruhe(d):
    """Grundstellung aus gesten_echt.json (einmal gelesen)."""
    if _TANZ.get("ruhe") is None:
        try:
            import gesten_echt
            _TANZ["ruhe"] = (gesten_echt.laden() or {}).get("ruhe") or {}
        except Exception:
            return {}
    return _TANZ["ruhe"]


def tanz_aus_bitte(text, d=None):
    """„Hör auf zu tanzen“ als Bitte: kurz (höchstens SPRACHE_MAX_WOERTER Wörter), keine Aussage („ich kann nicht tanzen“) und nur,
    wenn Momo gerade tanzt oder eben noch getanzt hat. Sonst geht der Satz normal ins Gespräch."""
    d = d if d is not None else DIRIGENT[0]
    t = (text or "").strip()
    if d is None or not TANZ_AUS.search(t): return False
    rein = GD.re.sub(r"^\W*(hey\s+)?momo\W+", "", t, flags=GD.re.I).strip(" .,!?")
    if len(rein.split()) > GD.SPRACHE_MAX_WOERTER or not re.match(r"(h[öo]e?r\w*|nicht|kein\w*|tanz\w*|stop\w*|genug|no|don'?t|bitte|lass)\b", rein, re.I):
        return False                                  # „ich kann nicht tanzen“, „du tanzt nicht schlecht“: Aussagen, keine Bitte
    return d.tanzt() or d.uhr() - _TANZ.get("t", -1e9) <= TANZ_NOCH_S


def tanz_pausiert(d=None):
    """Hat ein Mensch eben „hör auf (zu tanzen)“ gesagt? Dann wippen auch die Antennen nicht mit (gespraech.tanz_schlag)."""
    d = d if d is not None else DIRIGENT[0]
    return d is not None and d.uhr() < getattr(d, "tanz_ruhe_bis", -1e9)


def tanz_wieder():
    """„Tanz mal“ während Musik läuft: eine Pause nach „hör auf“ ist damit vorbei."""
    d = DIRIGENT[0]
    if d is not None: d.tanz_ruhe_bis = -1e9


def tanz_ende():
    """Musik ist aus: einen laufenden Tanz-Abschnitt sanft beenden (Kopf und Arme mit Rampe in die Grundstellung)."""
    d = DIRIGENT[0]
    _TANZ["bis"], _TANZ["i_alt"] = -1, None
    if d is None: return
    try:
        with d.l:
            if d.tanzt(): d._stoppen()                 # nur einen Tanz-Abschnitt, nie eine Geste, die ein Mensch eben gestartet hat
    except Exception as e: print("  Tanzen: stopp", repr(e)[:80], flush=True)


# ───────────────────────── Hand anbieten bei neuen Menschen ─────────────────────────
# „Hand geben muss bei neuen Menschen auf jeden Fall auch angeboten werden.“ Sieht Momo ein Gesicht, das er nicht kennt, und fragt, wer
# das ist, reicht er dabei die rechte Hand (Geste „Hand geben“, startet mit dem ersten Ton der Frage). Es gelten die Regeln des
# Gehirns: nur wach und im Stand mit eingerichteten Armen, nie beim Gehen. Geht das nicht, bleibt es beim Gruß mit Kopf und Antennen.
HAND_GESTE = "Hand geben"
TANZ_NOCH_S = 10.0                     # so lange nach dem letzten Schlag gilt „hör auf zu tanzen“ noch dem Tanz


def hand_moeglich(d=None):
    d = d if d is not None else DIRIGENT[0]
    if d is None or HAND_GESTE not in d.gesten: return False
    try: return bool(d.pruefen(HAND_GESTE, "gehirn")[0]) and not d.beschaeftigt()
    except Exception: return False


def hand_anbieten(momo):
    """Vor dem Satz an einen neuen Menschen aufrufen: merkt „Hand geben“ für den ersten Ton vor (wie das Werkzeug „geste“).
    → True, wenn Momo die Hand reicht (dann passt ein Satz wie „Hier, meine Hand.“), sonst False."""
    if not hand_moeglich(): return False
    momo.gestik_vor = (HAND_GESTE, time.monotonic())   # nicht rede_gestik: das setzt sprechen() vor dem Sprechen zurück
    _ereignis("werkzeug", "Geste Hand geben (neuer Mensch)")
    return True
