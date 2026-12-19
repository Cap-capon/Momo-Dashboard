"""gelenke_live.py – wie Momos Gelenke gerade stehen, für die Seite „Körper“.

„das muss auch Livedaten im Dashboard anzeigen, wie seine Arme, Beine oder Kopf gerade stehen … dann kann man
immer nachvollziehen, wie sein Status ist“.

Kopf und Arme: was hals.py und arme.py ohnehin jeden Takt lesen (kein zusätzlicher Buszugriff). Beine: Werkstatt-Befehl „lesen“ an
das Rückenmark, höchstens einmal je LESEN_S und nie im Modus walk (dort zählt jede Millisekunde des 50-Hz-Takts).
Winkel in Gelenkgrad wie auf der Seite „Gelenke“ (gelenk = richtung · servo − versatz).
"""
import sys, threading, time

import gelenke as G

LESEN_S = 1.0
_L = threading.Lock()
_BEINE = {"t": 0.0, "grad": {}, "temp": {}, "strom": None, "grund": "noch nicht gelesen"}


def _daten():
    import arme as A
    return G.lesen(A.GELENKE_DATEI)


def _beine(modus):
    import bewegung_werkstatt as BW
    with _L:
        if time.time() - _BEINE["t"] < LESEN_S: return dict(_BEINE)
        _BEINE["t"] = time.time()
    if modus == "walk":
        with _L: _BEINE.update(grund="beim Laufen nicht gelesen"); return dict(_BEINE)
    w = BW._W[0] if BW._W else None
    a = w._frage({"t": "werkstatt", "op": "lesen"}, 1.0) if w else None
    with _L:
        if not a or not a.get("ok"):
            _BEINE.update(grad={}, grund=(a or {}).get("grund") or "Rückenmark antwortet nicht")
        else:
            d = _daten()
            _BEINE.update(grad={n: round(G.gelenk_aus_servo(n, v, d), 1) for n, v in (a.get("servo_grad") or {}).items()},
                          temp=a.get("temp") or {}, strom=a.get("strom"), grund=None)
        return dict(_BEINE)


def stand(zustand_rm=None):
    """→ {"gruppen": [{"name", "strom", "grund", "gelenke": [{"name", "titel", "grad", "temp"}]}]}"""
    import arme as A
    import hals as H
    z = zustand_rm or {}
    modus = z.get("mode")
    b = _beine(modus)
    gruppen = [{"name": "Beine", "strom": modus not in (None, "torque_off") if b["strom"] is None else b["strom"], "grund": b["grund"],
                "gelenke": [{"name": n, "titel": G.BAUPLAN[n][2], "grad": b["grad"].get(n), "temp": b["temp"].get(n)} for n in G.BEINE]}]
    h = H.AKTIV
    gruppen.append({"name": "Kopf", "strom": bool(h and h.an), "grund": None if h else "Hals nicht verbunden",
                    "gelenke": [{"name": n, "titel": G.BAUPLAN[n][2], "grad": round(h.ist[n], 1) if h and n in h.ist else None, "temp": None}
                                for n in G.HALS]})
    a = A.AKTIV
    gruppen.append({"name": "Arme", "strom": bool(a and a.an), "grund": None if a else "Arme nicht verbunden",
                    "gelenke": [{"name": n, "titel": G.BAUPLAN[n][2], "grad": round(a.ist[n], 1) if a and n in a.ist else None,
                                 "ziel": round(a.ziel[n], 1) if a and n in a.ziel else None, "temp": None} for n in A.ARME]})
    an = getattr(sys.modules.get("antennen"), "AKTIV", None)
    ist = dict(zip(("antenne_l", "antenne_r"), an.ist or ())) if an and an.da else {}
    gruppen.append({"name": "Antennen", "strom": bool(an and an.da and not getattr(an, "werk", False)), "grund": None if an else "Antennen nicht verbunden",
                    "gelenke": [{"name": n, "titel": G.BAUPLAN[n][2], "grad": round(ist[n], 1) if n[-1] in (an.da if an else ()) and n in ist else None,
                                 "temp": None} for n in ("antenne_l", "antenne_r")]})
    return {"gruppen": gruppen, "modus": modus}
