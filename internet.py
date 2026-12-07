#!/usr/bin/env python3
"""internet.py – was Momo über sein Netz weiß und wie gut es über die Zeit war.

„Standort kann auch leer sein, er muss den über den Jetson bekommen. Auch alle anderen Infos, wie
öffentliche IP, Anbieter, alles, was man auslesen kann. Statistik: eigener Reiter Internet, der die relevanten Infos zum
aktuellen Netzwerk ausliest und anzeigt. WLAN mit Status: grüne Balken, wie gut das Netz ist, grau der Gesamtbalken.
24 h, 7 Tage, 14 Tage, Datum filterbar und alle.“

Vom Jetson selbst gelesen (lokal): WLAN-Name, Funkzelle, Band und Kanal, Empfang, Verbindungsrate, Adressen, Router, DNS,
Tailscale-Adresse (vital.py, ip, iw, /etc/resolv.conf).
Von außen (DIENST): öffentliche Adresse, Anbieter, ungefährer Ort. Das kann der Jetson nicht selbst wissen. Der Dienst sieht
dabei nur Momos öffentliche Adresse, wie jede Gegenstelle im Internet; sonst wird nichts geschickt. Er wird beim Start, bei
einem Netzwechsel und sonst alle sechs Stunden gefragt (ipinfo.io ohne Konto: 1000 Anfragen am Tag je Adresse,
MOMO_NETZ_AUSKUNFT=0. Der Ort aus der Adresse stimmt auf die Stadt genau, nicht immer: er zeigt, wo der Anbieter die Adresse
führt.

Verlauf: jede Minute eine Zeile in netz.db (Empfang, Rate, Antwortzeit, erreichbar, Durchsatz), unbegrenzt aufgehoben
Nur Zahlen und Netznamen, keine Inhalte.

MESSEN am Gerät: Ausgabe von `ip route`, `iw dev … link` und die Antwort des Dienstes sind mit Beispielen geprüft, am
Jetson noch nicht gelaufen.
"""
import json, os, re, socket, sqlite3, subprocess, threading, time, urllib.request

DB = os.environ.get("MOMO_NETZ_DB", os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "netz.db"))
DIENST = os.environ.get("MOMO_IP_DIENST", "https://ipinfo.io/json")
AN = os.environ.get("MOMO_NETZ_AUSKUNFT", "1") != "0"       # öffentliche Adresse abfragen (Einstellung netz_auskunft geht vor)
PROBE = os.environ.get("MOMO_NETZ_PROBE", "1.1.1.1:443")     # Gegenstelle für die Antwortzeit (nur Verbindungsaufbau), wie verbindung.py
TAKT = float(os.environ.get("MOMO_NETZ_VERLAUF_TAKT", "60"))
OEFF_ALTER = 6 * 3600.0
RASTER = (60, 300, 600, 1800, 3600, 3 * 3600, 6 * 3600, 12 * 3600, 86400, 7 * 86400, 30 * 86400)
BALKEN = 72                     # höchstens so viele Zeitabschnitte je Diagramm
ORT_HAKEN = None                # gespraech.py setzt: ORT_HAKEN(stadt) – Standort von selbst, wenn er in den Einstellungen leer ist
STAND = {"oeffentlich": None, "oeffentlich_t": 0.0, "fehler": "", "kennung": None, "ms": None, "online": None}
_L = threading.Lock()
_stand = {"faden": None}


def _aus(befehl, timeout=4):
    try: return subprocess.run(befehl, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError): return ""


def kanal(freq):
    """Frequenz in MHz → Kanalnummer (2,4 / 5 / 6 GHz) oder None."""
    try: f = int(freq)
    except (TypeError, ValueError): return None
    if f == 2484: return 14
    if 2412 <= f <= 2472: return (f - 2407) // 5
    if 5160 <= f <= 5885: return (f - 5000) // 5
    if 5955 <= f <= 7115: return (f - 5950) // 5
    return None


def router_aus_route(text):
    """`ip route show default` → (Adresse des Routers, Schnittstelle) oder (None, None). Tunnel zählen nicht."""
    for z in (text or "").splitlines():
        m = re.match(r"default via (\S+) dev (\S+)", z.strip())
        if m and not re.match(r"(tailscale|tun|wg|docker|veth|lo)", m.group(2)): return m.group(1), m.group(2)
    return None, None


def dns_aus(resolv, resolvectl=""):
    """Namens-Server: aus /etc/resolv.conf; steht dort nur der lokale Vermittler (127.0.0.53), aus `resolvectl dns`."""
    d = [m.group(1) for m in re.finditer(r"^\s*nameserver\s+(\S+)", resolv or "", re.M)]
    if d and all(x.startswith("127.") for x in d):
        echt = []
        for z in (resolvectl or "").splitlines():
            if ":" in z: echt += [x for x in z.split(":", 1)[1].split() if re.fullmatch(r"[0-9a-fA-F:.]+", x)]
        d = list(dict.fromkeys(echt)) or d
    return d[:4]


def funk_aus_iw(text):
    """`iw dev <wlan> link` → {"bssid", "freq", "kanal"} (fehlende Werte None)."""
    b = re.search(r"Connected to ((?:[0-9a-f]{2}:){5}[0-9a-f]{2})", text or "", re.I)
    f = re.search(r"freq: (\d+)", text or "")
    return {"bssid": b.group(1).lower() if b else None, "freq": int(f.group(1)) if f else None, "kanal": kanal(f.group(1)) if f else None}


def lokal():
    """Was der Jetson selbst über sein Netz lesen kann. → dict für die Seite."""
    try:
        import vital
        n = vital.STAND.get("netz") or vital.netz()
    except Exception:
        n = {}
    w = dict(n.get("wlan") or {})
    if w.get("name"): w.update(funk_aus_iw(_aus(["iw", "dev", w["name"], "link"])))
    router, ueber = router_aus_route(_aus(["ip", "route", "show", "default"]))
    try:
        with open("/etc/resolv.conf") as f: resolv = f.read()
    except OSError:
        resolv = ""
    dns = dns_aus(resolv, _aus(["resolvectl", "dns"]) if "127.0.0.53" in resolv else "")
    schn = n.get("schnittstellen") or []
    return {"wlan": w or None, "router": router, "ueber": ueber, "dns": dns, "rechner": socket.gethostname(),
            "adressen": [{"art": s["art"], "name": s["name"], "ip": s["ip"]} for s in schn if s.get("ip") and s["ip"] != "–"],
            "rx_kbs": n.get("rx_kbs"), "tx_kbs": n.get("tx_kbs")}


def oeffentlich_aus(d):
    """Antwort des Dienstes (ipinfo.io; auch ipapi.co und ifconfig.co haben diese Felder unter anderen Namen) → dict für die Seite."""
    if not isinstance(d, dict) or not d.get("ip"): return None
    org = str(d.get("org") or d.get("asn_org") or "")
    asn = re.match(r"(AS\d+)\s*(.*)", org)
    lat, lon = d.get("latitude"), d.get("longitude")
    if isinstance(d.get("loc"), str) and "," in d["loc"]: lat, lon = d["loc"].split(",", 1)
    try: lage = [round(float(lat), 2), round(float(lon), 2)]
    except (TypeError, ValueError): lage = None
    kurz = lambda k: str(d.get(k) or "")[:80]
    return {"ip": kurz("ip"), "anbieter": (asn.group(2) if asn else org)[:80], "asn": asn.group(1) if asn else str(d.get("asn") or "")[:16],
            "stadt": kurz("city"), "region": kurz("region"), "land": str(d.get("country_name") or d.get("country") or "")[:40], "plz": kurz("postal"),
            "zeitzone": str(d.get("timezone") or d.get("time_zone") or "")[:40], "name": kurz("hostname"), "lage": lage}


def oeffentlich(erzwingen=False):
    """Öffentliche Adresse, Anbieter, ungefährer Ort. Fragt den Dienst höchstens alle OEFF_ALTER (oder wenn erzwungen). → dict oder None"""
    with _L:
        alt, t = STAND["oeffentlich"], STAND["oeffentlich_t"]
    if not AN: return None
    if not erzwingen and time.time() - t < OEFF_ALTER: return alt        # auch nach einem Fehlversuch: erst nach der Wartezeit wieder fragen
    try:
        anfrage = urllib.request.Request(DIENST, headers={"Accept": "application/json", "User-Agent": "momo"})
        with urllib.request.urlopen(anfrage, timeout=6) as r: neu = oeffentlich_aus(json.loads(r.read(20000).decode("utf-8", "replace")))
        fehler = "" if neu else "Die Antwort des Dienstes war nicht lesbar."
    except Exception as e:
        neu, fehler = None, f"Keine Antwort von {DIENST.split('/')[2]} ({type(e).__name__})"
    with _L:
        STAND["fehler"] = fehler
        if neu:
            neu["stand"] = time.strftime("%d.%m.%Y %H:%M")
            wechsel = not alt or alt.get("ip") != neu["ip"]
            STAND.update(oeffentlich=neu, oeffentlich_t=time.time())
        else:
            STAND["oeffentlich_t"] = time.time() - OEFF_ALTER + 600     # in zehn Minuten wieder versuchen
            return alt
    if wechsel:
        print(f"  Internet: öffentliche Adresse über {neu['anbieter'] or 'unbekannten Anbieter'}, Ort laut Adresse: {neu['stadt'] or 'unbekannt'}", flush=True)
        _schreiben("INSERT OR REPLACE INTO adresse (t, ip, anbieter, ort, netz) VALUES (?, ?, ?, ?, ?)",
                   (int(time.time()), neu["ip"], neu["anbieter"], ", ".join(x for x in (neu["stadt"], neu["land"]) if x), ((lokal().get("wlan") or {}).get("ssid") or "Kabel")))
    return neu


def antwortzeit(timeout=2.5):
    """Zeit für den Verbindungsaufbau zur Gegenstelle in ms, None = nicht erreichbar."""
    try:
        host, port = PROBE.rsplit(":", 1); t = time.monotonic()
        with socket.create_connection((host, int(port)), timeout=timeout): pass
        return round((time.monotonic() - t) * 1000, 1)
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- Verlauf
def _db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.execute("CREATE TABLE IF NOT EXISTS messung (t INTEGER PRIMARY KEY, netz TEXT, dbm INTEGER, rate REAL, ms REAL, online INTEGER, rx REAL, tx REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS adresse (t INTEGER PRIMARY KEY, ip TEXT, anbieter TEXT, ort TEXT, netz TEXT)")
    return c


def _schreiben(sql, werte):
    try:
        c = _db()
        try:
            with c: c.execute(sql, werte)
        finally: c.close()
        return True
    except (sqlite3.Error, OSError) as e:
        print("  Internet: Verlauf nicht geschrieben –", repr(e)[:100]); return False


def messen(jetzt=None):
    """Eine Messung in den Verlauf schreiben. → die Messung als dict"""
    lo = lokal(); w = lo.get("wlan") or {}
    ms = antwortzeit()
    kennung = (w.get("bssid") or lo.get("router"), w.get("ssid"))
    with _L:
        gewechselt = STAND["kennung"] not in (None, kennung)
        STAND.update(kennung=kennung, ms=ms, online=ms is not None)
    m = {"t": int(jetzt or time.time()), "netz": w.get("ssid") or ("Kabel" if lo.get("router") else ""), "dbm": w.get("signal_dbm"), "rate": w.get("rate_mbit"),
         "ms": ms, "online": 1 if ms is not None else 0, "rx": lo.get("rx_kbs"), "tx": lo.get("tx_kbs")}
    _schreiben("INSERT OR REPLACE INTO messung (t, netz, dbm, rate, ms, online, rx, tx) VALUES (:t, :netz, :dbm, :rate, :ms, :online, :rx, :tx)", m)
    if ms is not None: oeffentlich(erzwingen=gewechselt)
    if ORT_HAKEN:
        try: ORT_HAKEN((STAND["oeffentlich"] or {}).get("stadt") or "")
        except Exception as e: print("  Internet: Standort –", repr(e)[:80])
    return m


def raster(von, bis):
    """Länge eines Zeitabschnitts in s, so dass höchstens BALKEN Abschnitte entstehen."""
    return next((r for r in RASTER if (bis - von) / r <= BALKEN), RASTER[-1])


def verlauf(von=None, bis=None):
    """Messungen zwischen von und bis (Sekunden seit 1970; von None = von Anfang an), in Zeitabschnitten gemittelt.
    → {"von", "bis", "raster_s", "reihe": [{"t", "name", "n", "dbm", "dbm_min", "guete", "ms", "ms_max", "online", "kbs"}], "netze": [...], "adressen": [...]}"""
    bis = int(bis or time.time())
    try:
        c = _db()
    except (sqlite3.Error, OSError):
        return {"von": von, "bis": bis, "raster_s": 60, "reihe": [], "netze": [], "adressen": [], "erste": None}
    try:
        erste = c.execute("SELECT MIN(t) FROM messung").fetchone()[0]
        von = int(von if von is not None else (erste or bis - 86400))
        r = raster(von, bis)
        ab = -time.timezone if not time.localtime(bis).tm_isdst else -time.altzone      # Abschnitte beginnen zur vollen Ortszeit (Tage um Mitternacht)
        zeilen = c.execute("SELECT ((t + ?) / ?) * ? - ? AS k, COUNT(*), AVG(dbm), MIN(dbm), AVG(ms), MAX(ms), AVG(online), AVG(COALESCE(rx, 0) + COALESCE(tx, 0)) "
                           "FROM messung WHERE t >= ? AND t <= ? GROUP BY k ORDER BY k", (ab, r, r, ab, von, bis)).fetchall()
        netze = [x[0] for x in c.execute("SELECT netz, COUNT(*) AS n FROM messung WHERE t >= ? AND t <= ? AND netz != '' GROUP BY netz ORDER BY n DESC LIMIT 6", (von, bis))]
        adressen = [{"zeit": time.strftime("%d.%m.%Y %H:%M", time.localtime(t)), "ip": ip, "anbieter": a, "ort": o, "netz": n}
                    for t, ip, a, o, n in c.execute("SELECT t, ip, anbieter, ort, netz FROM adresse WHERE t <= ? ORDER BY t DESC LIMIT 12", (bis,))]
    finally:
        c.close()
    muster = "%d.%m. %H:%M" if r < 86400 else "%d.%m.%Y"
    reihe = [{"t": k, "name": time.strftime(muster, time.localtime(k)), "n": n, "dbm": None if dbm is None else round(dbm, 1), "dbm_min": dmin,
              "guete": None if dbm is None else max(0, min(100, round(2 * (dbm + 100)))), "ms": None if ms is None else round(ms, 1),
              "ms_max": None if mmax is None else round(mmax, 1), "online": round(100 * on, 1), "kbs": round(kbs or 0, 1)}
             for k, n, dbm, dmin, ms, mmax, on, kbs in zeilen]
    return {"von": von, "bis": bis, "raster_s": r, "reihe": reihe, "netze": netze, "adressen": adressen, "erste": erste}


def lage(von=None, bis=None):
    """Alles für den Reiter „Internet“ der Statistik."""
    with _L:
        o, fehler, ms, online = STAND["oeffentlich"], STAND["fehler"], STAND["ms"], STAND["online"]
    return {"lokal": lokal(), "oeffentlich": o, "auskunft": AN, "fehler": fehler, "dienst": DIENST.split("/")[2] if "//" in DIENST else DIENST,
            "ms": ms, "online": online, "verlauf": verlauf(von, bis), "stand": time.strftime("%d.%m.%Y %H:%M:%S")}


def satz():
    """Ein Satz für Momos Lage: über welchen Anbieter er im Internet ist (für Fragen wie „Über wen bist du online?“). Leer, wenn unbekannt."""
    with _L: o = STAND["oeffentlich"]
    if not o: return ""
    return "Ins Internet gehst du über " + (o["anbieter"] or "einen unbekannten Anbieter") + (f"; laut deiner öffentlichen Adresse ist das in {o['stadt']}" if o["stadt"] else "") + "."


def _lauf():
    while True:
        try: messen()
        except Exception as e: print("  Internet:", repr(e)[:120])
        time.sleep(TAKT)


def starten():
    if _stand["faden"] is None:
        _stand["faden"] = threading.Thread(target=_lauf, daemon=True); _stand["faden"].start()


if __name__ == "__main__":
    print(json.dumps({"lokal": lokal(), "oeffentlich": oeffentlich(True), "ms": antwortzeit()}, ensure_ascii=False, indent=1))
