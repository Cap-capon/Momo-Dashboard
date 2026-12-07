#!/usr/bin/env python3
"""ort.py – woran Momo merkt, ob er zuhause ist oder woanders.

Anlass: „Er sollte auch wissen, wo er gerade ist. Er wohnt in der Musterstraße 1. Ggf. Standortdaten
speichern, dann merkt er auch, wenn er mal woanders ist, und kann sich dann orientieren, falls er gefragt wird.“

Momo hat kein GPS. Er merkt sich darum das Netz, in dem er zuhause hängt: beim WLAN den Namen und die Funkzelle (BSSID), am Kabel die
Hardware-Adresse des Routers. Hängt er später in einem anderen Netz, ist er nicht zuhause. Ein fremdes Netz kann einen Namen bekommen
(„Momo, wir sind bei Oma“), dann erkennt er den Ort wieder. Ohne Netz weiß er es nicht und richtet sich nach den Einstellungen.

Datenschutz: Die Netz-Kennungen bleiben auf dem Roboter (ORTE). Nichts davon geht an einen Ortungsdienst.
MESSEN: Die Befehle (nmcli, iw, ip) sind am Jetson noch nicht gelaufen; die Auswertung ihrer Ausgabe ist mit Beispielen geprüft.
"""
import json, os, re, subprocess, threading, time

ORTE = os.environ.get("MOMO_ORTE", "/opt/momo/gedaechtnis/orte.json")
ALTER_S = 120.0                    # s: so lange gilt die letzte Messung
STAND = {"t": 0.0, "netz": None, "ort": None, "name": ""}     # ort: "zuhause" | "bekannt" | "fremd" | None (kein Netz, unbekannt)
_SPERRE = threading.Lock()
MAC = r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}"


def _lauf(befehl):
    try: return subprocess.run(befehl, capture_output=True, text=True, timeout=4).stdout
    except Exception: return ""


def wlan_aus_nmcli(text):
    """Ausgabe von `nmcli -t -f ACTIVE,BSSID,SSID dev wifi` → (BSSID, Name) des verbundenen Netzes oder None.
    nmcli trennt mit Doppelpunkt und schreibt Doppelpunkte im Wert als „\\:“."""
    for z in (text or "").splitlines():
        f = [x.replace("\\:", ":") for x in re.split(r"(?<!\\):", z.strip())]
        if len(f) >= 3 and f[0].lower() in ("yes", "ja") and re.fullmatch(MAC, f[1]): return f[1].lower(), ":".join(f[2:])
    return None


def wlan_aus_iw(text):
    """Ausgabe von `iw dev <wlan> link` → (BSSID, Name) oder None."""
    m = re.search(r"Connected to (%s)" % MAC, text or "")
    if not m: return None
    n = re.search(r"^\s*SSID:\s*(.*)$", text, re.M)
    return m.group(1).lower(), (n.group(1).strip() if n else "")


def router_aus_ip(route, nachbarn):
    """`ip route show default` und `ip neigh` → Hardware-Adresse des Routers oder None. Tunnel (Tailscale, VPN) zählen nicht."""
    for z in (route or "").splitlines():
        m = re.match(r"default via (\S+) dev (\S+)", z.strip())
        if not m or re.match(r"(tailscale|tun|wg|docker|veth|lo)", m.group(2)): continue
        for n in (nachbarn or "").splitlines():
            k = re.match(r"%s\s.*\blladdr (%s)" % (re.escape(m.group(1)), MAC), n.strip())
            if k: return k.group(1).lower()
    return None


def netz():
    """Das Netz, in dem Momo gerade hängt → {"art": "wlan"|"kabel", "kennung": Adresse, "name": WLAN-Name oder ""} oder None."""
    w = wlan_aus_nmcli(_lauf(["nmcli", "-t", "-f", "ACTIVE,BSSID,SSID", "dev", "wifi"]))
    if not w:
        for m in re.finditer(r"Interface (\S+)", _lauf(["iw", "dev"])):
            w = wlan_aus_iw(_lauf(["iw", "dev", m.group(1), "link"]))
            if w: break
    if w: return {"art": "wlan", "kennung": w[0], "name": w[1]}
    r = router_aus_ip(_lauf(["ip", "route", "show", "default"]), _lauf(["ip", "neigh"]))
    return {"art": "kabel", "kennung": r, "name": ""} if r else None


def laden():
    try:
        with open(ORTE, encoding="utf-8") as f: d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("orte"), list) else {"orte": []}
    except Exception:
        return {"orte": []}


def _speichern(d):
    try:
        os.makedirs(os.path.dirname(ORTE), exist_ok=True)
        with open(ORTE + ".neu", "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(ORTE + ".neu", ORTE)
        return True
    except Exception as e:
        print("  Ort: konnte die Orte nicht speichern:", repr(e)[:100]); return False


def passt(ort, n):
    """Gehört das Netz n zu diesem Ort? Dieselbe Funkzelle oder derselbe Router, oder ein WLAN mit demselben Namen (mehrere Funkzellen)."""
    return bool(n and (n["kennung"] in ort.get("kennungen", []) or (n.get("name") and n["name"] in ort.get("netze", []))))


def einordnen(n, d=None):
    """→ ("zuhause"|"bekannt"|"fremd"|None, Name des Ortes). None: kein Netz, oder es gibt noch kein Zuhause zum Vergleichen."""
    d = d or laden()
    if not n: return None, ""
    for o in d["orte"]:
        if passt(o, n): return ("zuhause" if o.get("name") == "zuhause" else "bekannt"), o.get("name", "")
    return ("fremd" if any(o.get("name") == "zuhause" for o in d["orte"]) else None), ""


def merken(name, n=None):
    """Das Netz, in dem Momo gerade hängt, gehört ab jetzt zum Ort name („zuhause“ oder ein Name wie „Oma“). → Satz fürs Protokoll oder "" (kein Netz)."""
    n = n or netz()
    if not n: return ""
    name = " ".join(str(name).split())[:40] or "zuhause"
    with _SPERRE:
        d = laden()
        for o in d["orte"]:                                   # dasselbe Netz gehört nur zu einem Ort
            if o.get("name") != name:
                o["kennungen"] = [k for k in o.get("kennungen", []) if k != n["kennung"]]
                o["netze"] = [x for x in o.get("netze", []) if not (n.get("name") and x == n["name"])]
        o = next((o for o in d["orte"] if o.get("name") == name), None)
        if o is None: o = {"name": name, "kennungen": [], "netze": [], "seit": time.strftime("%d.%m.%Y")}; d["orte"].append(o)
        if n["kennung"] not in o["kennungen"]: o["kennungen"].append(n["kennung"])
        if n.get("name") and n["name"] not in o["netze"]: o["netze"].append(n["name"])
        d["orte"] = [o for o in d["orte"] if o.get("kennungen") or o.get("netze")]
        if not _speichern(d): return ""
    STAND.update(t=0.0)
    return f"Ort gemerkt: {'WLAN „' + n['name'] + '“' if n['art'] == 'wlan' else 'das Netz am Kabel'} gehört zu „{name}“"


def pruefen(zuhause_laut_einstellung=False):
    """Netz messen und einordnen. Gibt es noch kein Zuhause und sagen die Einstellungen, dass Momo zuhause steht, gilt dieses Netz
    ab jetzt als Zuhause. → STAND"""
    n = netz()
    art, name = einordnen(n)
    if n and art is None and zuhause_laut_einstellung:
        r = merken("zuhause", n)
        if r: print("  " + r + " (erstes Mal: Standort und Zuhause sind in den Einstellungen gleich)"); art, name = "zuhause", "zuhause"
    elif n and art == "zuhause":                              # neue Funkzelle im selben WLAN: dazulernen
        d = laden(); o = next(o for o in d["orte"] if o.get("name") == "zuhause")
        if n["kennung"] not in o.get("kennungen", []): merken("zuhause", n)
    alt = STAND.get("ort")
    STAND.update(t=time.monotonic(), netz=n, ort=art, name=name)
    if art != alt:
        print("  Ort: " + {"zuhause": "zuhause (Heimnetz)", "bekannt": f"unterwegs, bekannter Ort „{name}“", "fremd": "unterwegs, in einem fremden Netz",
                           None: "kein Netz oder noch kein Zuhause gemerkt: es gelten die Einstellungen"}[art])
    return STAND


def stand(zuhause_laut_einstellung=False):
    """Letzter Stand; ist er älter als ALTER_S, misst ein Hintergrund-Faden neu (die Befehle dauern bis zu einigen Sekunden)."""
    if time.monotonic() - STAND["t"] > ALTER_S and _SPERRE.acquire(blocking=False):
        _SPERRE.release()
        if not STAND.get("laeuft"):
            STAND["laeuft"] = True
            def lauf():
                try: pruefen(zuhause_laut_einstellung)
                finally: STAND["laeuft"] = False
            threading.Thread(target=lauf, daemon=True).start()
    return STAND


if __name__ == "__main__":
    print(netz()); print(pruefen()); print(laden())
