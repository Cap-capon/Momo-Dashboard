#!/usr/bin/env python3
"""wetter.py – Wetter für Momo, für den Ort, an dem er steht, oder einen genannten Ort.

„Wetter-Info nicht nur Magdeburg, er muss seinen Standort kennen und dann auch immer das korrekte

Quelle: Deutscher Wetterdienst (DWD), abgerufen über Bright Sky (api.brightsky.dev): ohne Konto, ohne Schlüssel, laut Anbieter
„free-to-use for all purposes“, es gelten die Nutzungsbedingungen des DWD (Quelle nennen: macht Momo). Verworfen: Open-Meteo
(ohne Abo nur für nicht-gewerbliche Nutzung frei; Momo ist ein Vorführmodell einer Firma).
Ort → Koordinaten: OpenStreetMap Nominatim, einmal je Ort, danach aus der Datei orte.json (Nutzungsregel: wenig Anfragen,
Ergebnisse merken, Programm im User-Agent nennen).
An die Dienste geht nur der Ortsname bzw. die Koordinaten, nichts aus dem Gespräch.

Bisher lief jede Wetterfrage über die Internetsuche (SearXNG): langsam, und das Sprachmodell las Zahlen aus Trefferzeilen.
Jetzt bekommt es Messwert und Vorhersage als fertige Angaben. Klappt der Abruf nicht (kein Netz, Ort nicht gefunden,
keine DWD-Station in der Nähe, z. B. im Ausland), gilt wie vorher die Internetsuche.

  frage(text)      → None (keine Wetterfrage) oder der im Satz genannte Ort ("" = hier)
  auskunft(ort)    → Text für das Sprachmodell oder None
  ort(name)        → {"name", "lat", "lon"} oder None
MESSEN am Gerät: beide Dienste sind im Container nicht erreichbar; Aufbau der Antworten laut Beschreibung der Anbieter
"""
import json, os, re, threading, time, urllib.parse, urllib.request

ORDNER = os.environ.get("MOMO_WISSEN", "/opt/momo/wissen")
WETTER_URL = os.environ.get("MOMO_WETTER_URL", "https://api.brightsky.dev")
ORT_URL = os.environ.get("MOMO_ORT_URL", "https://nominatim.openstreetmap.org")
KOPF = {"User-Agent": "Momo-Roboter/1.0 (Open Duck Mini, Wetterabfrage)", "Accept": "application/json"}
TAGE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
BILD = {"clear-day": "sonnig", "clear-night": "klar", "partly-cloudy-day": "teils bewölkt", "partly-cloudy-night": "teils bewölkt", "cloudy": "bedeckt",
        "fog": "Nebel", "wind": "windig", "rain": "Regen", "sleet": "Schneeregen", "snow": "Schnee", "hail": "Hagel", "thunderstorm": "Gewitter"}
# Wetterfrage: deutlich nach dem Wetter gefragt, nicht jedes „Regen“ im Gespräch
FRAGE = re.compile(r"\b(wetter\w*|regnet es|schneit es|gibt es (heute |morgen )?(regen|schnee|gewitter|sturm)|wird es (heute |morgen )?(regnen|schneien|warm|kalt|sonnig)|"
                   r"wie (warm|kalt) (ist|wird)|wie viel grad|wieviel grad|brauch\w* ich (heute |morgen )?(einen |'?nen )?(regenschirm|schirm|eine jacke)|temperatur draußen|"
                   r"scheint (heute |morgen )?die sonne|weather|forecast|thời tiết|tiempo hace|clima)\b", re.I)
KEIN_ORT = {"Ordnung", "Ruhe", "Zukunft", "Deutschland", "Echt", "Moment", "Wirklichkeit", "Momo"}
_L = threading.Lock()
_cache = {"t": 0.0, "k": None, "text": None}


def frage(text):
    """→ None, wenn nicht nach dem Wetter gefragt wird; sonst der genannte Ort („in Berlin“ → „Berlin“) oder "" für hier."""
    if not text or not FRAGE.search(text): return None
    m = re.search(r"\b(?:in|für|bei|von)\s+((?:Bad |Sankt |St\. )?[A-ZÄÖÜ][\wäöüßé-]+(?:\s+(?:am|an der|im|ob der)\s+[A-ZÄÖÜ][\wäöüß-]+)?)", text)
    o = m.group(1).strip() if m else ""
    return "" if o in KEIN_ORT or o in TAGE else o


def _hol(url, timeout=6):
    with urllib.request.urlopen(urllib.request.Request(url, headers=KOPF), timeout=timeout) as r:
        return json.loads(r.read().decode())


def ort(name):
    """Ortsname → Koordinaten. Einmal je Ort bei OpenStreetMap gefragt, dann aus orte.json."""
    name = " ".join((name or "").split())[:60]
    if not name: return None
    datei = os.path.join(ORDNER, "orte.json")
    with _L:
        try:
            with open(datei, encoding="utf-8") as f: bekannt = json.load(f)
        except (OSError, ValueError): bekannt = {}
    if name.lower() in bekannt: return bekannt[name.lower()]
    try:
        d = _hol(ORT_URL + "/search?" + urllib.parse.urlencode({"q": name, "format": "jsonv2", "limit": 1, "accept-language": "de"}))
        if not d: return None
        e = {"name": str(d[0].get("name") or name), "lat": round(float(d[0]["lat"]), 4), "lon": round(float(d[0]["lon"]), 4),
             "voll": str(d[0].get("display_name", ""))[:120]}
    except Exception:
        return None
    with _L:
        bekannt[name.lower()] = e
        try:
            with open(datei + ".neu", "w", encoding="utf-8") as f: json.dump(bekannt, f, ensure_ascii=False, indent=1)
            os.replace(datei + ".neu", datei)
        except OSError: pass
    return e


def _zahl(x, n=0):
    return ("%.*f" % (n, x)).replace(".", ",").replace("-", "minus ") if x is not None else "?"


def tage(stunden, heute):
    """Stundenwerte (Bright Sky /weather) → je Kalendertag: Tiefst, Höchst, Regenmenge, Regenwahrscheinlichkeit, Himmel am Tag."""
    je = {}
    for s in stunden:
        d = str(s.get("timestamp", ""))[:10]
        if len(d) == 10: je.setdefault(d, []).append(s)
    raus = []
    for d in sorted(je)[:4]:
        w = je[d]
        t = [x["temperature"] for x in w if x.get("temperature") is not None]
        if len(w) < 6 or not t: continue                      # angebrochener Rest-Tag am Ende: zu wenig für eine Aussage
        am_tag = [x for x in w if 8 <= int(str(x["timestamp"])[11:13] or 0) <= 20] or w
        bilder = [x.get("icon") for x in am_tag if x.get("icon")]
        wahr = [x["precipitation_probability"] for x in w if x.get("precipitation_probability") is not None]
        wt = TAGE[time.strptime(d, "%Y-%m-%d").tm_wday]
        raus.append({"datum": d, "name": "Heute" if d == heute else wt, "wochentag": wt, "min": min(t), "max": max(t),
                     "regen": round(sum(x.get("precipitation") or 0 for x in w), 1), "wahrscheinlich": max(wahr) if wahr else None,
                     "himmel": BILD.get(max(set(bilder), key=bilder.count), "") if bilder else ""})
    return raus


def text(o, jetzt, liste):
    """Fertige Angaben für das Sprachmodell (und fürs Protokoll)."""
    teile = [f"Wetter für {o['name']}, Quelle Deutscher Wetterdienst, abgerufen {time.strftime('%H:%M')} Uhr."]
    if jetzt and jetzt.get("temperature") is not None:
        wind = jetzt.get("wind_speed_10") if jetzt.get("wind_speed_10") is not None else jetzt.get("wind_speed_30")
        teile.append(f"Jetzt: {_zahl(jetzt['temperature'])} Grad" + (f", {BILD[jetzt['icon']]}" if jetzt.get("icon") in BILD else "")
                     + (f", Wind {_zahl(wind)} Kilometer pro Stunde" if wind is not None else "") + ".")
    for i, t in enumerate(liste):
        name = t["name"] if t["name"] == "Heute" else ("Morgen, " if i == 1 and liste[0]["name"] == "Heute" else "Übermorgen, " if i == 2 and liste[0]["name"] == "Heute" else "") + t["wochentag"]
        regen = "kein Regen" if t["regen"] < 0.1 else f"{_zahl(t['regen'], 1)} Millimeter Niederschlag"
        if t["wahrscheinlich"] is not None: regen += f", Regenwahrscheinlichkeit bis {_zahl(t['wahrscheinlich'])} Prozent"
        teile.append(f"{name}: {_zahl(t['min'])} bis {_zahl(t['max'])} Grad" + (f", {t['himmel']}" if t["himmel"] else "") + f", {regen}.")
    return " ".join(teile) if len(teile) > 1 else None


def auskunft(name):
    """Wetter für den Ort als Text oder None (dann nimmt Momo die Internetsuche). 10 Minuten je Ort gemerkt."""
    o = ort(name)
    if not o: return None
    with _L:
        if _cache["k"] == (o["lat"], o["lon"]) and time.time() - _cache["t"] < 600: return _cache["text"]
    z = time.strftime("%z"); versatz = z[:3] + ":" + z[3:]
    heute = time.strftime("%Y-%m-%d")
    bis = time.strftime("%Y-%m-%d", time.localtime(time.time() + 4 * 86400))
    q = {"lat": o["lat"], "lon": o["lon"]}
    erg = {}

    def hol(was, url):
        try: erg[was] = _hol(url)
        except Exception as e: erg[was] = None; erg[was + "_fehler"] = type(e).__name__

    f = [threading.Thread(target=hol, args=("jetzt", WETTER_URL + "/current_weather?" + urllib.parse.urlencode(q)), daemon=True),
         threading.Thread(target=hol, args=("tage", WETTER_URL + "/weather?" + urllib.parse.urlencode(dict(q, date=heute + "T00:00" + versatz, last_date=bis + "T00:00" + versatz))), daemon=True)]
    for x in f: x.start()
    for x in f: x.join(8)
    liste = tage((erg.get("tage") or {}).get("weather") or [], heute)
    t = text(o, (erg.get("jetzt") or {}).get("weather") or {}, liste)
    if t:
        with _L: _cache.update(t=time.time(), k=(o["lat"], o["lon"]), text=t)
    else:
        print(f"  Wetter: kein Ergebnis für {o['name']} ({erg.get('jetzt_fehler') or ''} {erg.get('tage_fehler') or ''})".rstrip())
    return t


if __name__ == "__main__":
    import sys
    print(auskunft(" ".join(sys.argv[1:]) or "Magdeburg") or "kein Wetter bekommen")
