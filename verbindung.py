#!/usr/bin/env python3
"""verbindung.py – Momos Wächter über WLAN, Internet, Tailscale-Tunnel und das große Gehirn (ai.router).

dass irgendwo stand, was fehlte.

Der Wächter prüft alle TAKT Sekunden vier Dinge und merkt sich Beginn und Ende jedes Ausfalls:
  wlan      eine Funk- oder Kabel-Schnittstelle ist verbunden und hat eine Adresse
  internet  eine Verbindung nach draußen kommt zustande (MOMO_NETZ_PROBE, ohne Daten zu senden)
  tunnel    Tailscale läuft und ist angemeldet
  gehirn    jeder eigene Server aus wissen.py antwortet auf /v1/models (mit Antwortzeit)
Jede Änderung steht im Protokoll („Verbindung: Tunnel weg“, „… wieder da nach 78 s“) und geht an das Dashboard (STAND).
Fehlen WLAN oder Tunnel länger als HEILEN_NACH Sekunden, ruft er einmal je HEILEN_PAUSE das Hilfsprogramm
/usr/local/bin/momo-netz-neu auf (dienst_einrichten.sh; schaltet das Netz neu und startet Tailscale neu). Fehlt das
Hilfsprogramm, bleibt es beim Melden.

Gesendet wird nichts über Momo oder seine Menschen: an den eigenen Server geht nur die Abfrage der Modell-Liste."""
import json, os, socket, subprocess, threading, time, urllib.error, urllib.parse, urllib.request

TAKT = float(os.environ.get("MOMO_NETZ_TAKT", "10"))
PROBE = os.environ.get("MOMO_NETZ_PROBE", "1.1.1.1:443")        # Gegenstelle für „Internet da?“ (nur Verbindungsaufbau)
HEILEN_NACH, HEILEN_PAUSE = 30.0, 300.0
HELFER = "/usr/local/bin/momo-netz-neu"
NAMEN = {"wlan": "Netz", "internet": "Internet", "tunnel": "Tunnel", "gehirn": "großes Gehirn"}

STAND = {"wlan": None, "internet": None, "tunnel": None, "gehirn": None,      # True/False/None (noch nicht geprüft)
         "text": {}, "wege": [], "seit": {}, "ausfaelle": [], "t": 0.0}
_SPERRE = threading.Lock()
_geheilt = [0.0]
melden = [lambda art, text: None]              # gespraech.py setzt hier E(art, text) ein


def _netz_da():
    """Eine echte Schnittstelle (WLAN oder Kabel) ist oben und hat eine IPv4-Adresse. → (bool, Text)"""
    try:
        for n in sorted(os.listdir("/sys/class/net")):
            if n == "lo" or n.startswith(("docker", "tailscale", "l4tbr", "veth", "br-", "virbr", "dummy", "can", "usb", "rndis")): continue
            try:
                oben = open(f"/sys/class/net/{n}/operstate").read().strip() == "up"
            except OSError:
                continue
            if oben and _hat_adresse(n): return True, n
        return False, "keine Schnittstelle verbunden"
    except OSError as e:
        return False, repr(e)[:60]


def _hat_adresse(schnittstelle):
    try:
        import fcntl, struct
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", schnittstelle[:15].encode()))      # SIOCGIFADDR
        return True
    except OSError:
        return False


def _internet_da(timeout=2.5):
    host, _, port = PROBE.rpartition(":")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout): return True, ""
    except (OSError, ValueError) as e:
        return False, type(e).__name__


def _tunnel_da():
    """Tailscale angemeldet und verbunden. → (bool | None, Text); None = Tailscale ist auf diesem Rechner nicht eingerichtet."""
    try:
        r = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=4)
        d = json.loads(r.stdout or "{}")
        zustand = d.get("BackendState", "?")
        ich = d.get("Self") or {}
        ok = zustand == "Running" and bool(ich.get("Online", True))
        return ok, (ich.get("DNSName", "").rstrip(".") or (ich.get("TailscaleIPs") or [""])[0]) if ok else f"Tailscale: {zustand}"
    except FileNotFoundError:
        return (True, "tailscale0") if os.path.isdir("/sys/class/net/tailscale0") and _hat_adresse("tailscale0") else (None, "nicht eingerichtet")
    except Exception as e:
        return False, repr(e)[:60]


def _gehirn_da(q, timeout=4.0):
    """Der eigene Server antwortet. → (bool, Millisekunden oder Fehlertext)"""
    kopf = {"User-Agent": "Momo/1.0"}
    if q.get("TOKEN"): kopf["Authorization"] = "Bearer " + q["TOKEN"]
    t = time.monotonic()
    try:
        with urllib.request.urlopen(urllib.request.Request(q["URL"].rstrip("/") + "/v1/models", headers=kopf), timeout=timeout) as r:
            r.read(200)
        return True, int(1000 * (time.monotonic() - t))
    except urllib.error.HTTPError as e:
        # 401/403/404: der Rechner ist da, nur diese Adresse will er so nicht (zählt als erreichbar; ob das Modell antwortet,
        # zeigt die nächste Frage)
        return (True, int(1000 * (time.monotonic() - t))) if e.code in (401, 403, 404, 405) else (False, f"HTTP {e.code}")
    except Exception as e:
        return False, type(e).__name__


def _weg(url):
    """Über welchen Weg diese Adresse läuft: Tunnel (Tailscale-Adresse oder -Name) oder offenes Internet."""
    h = urllib.parse.urlparse(url).hostname or ""
    t = h.split(".")
    cgnat = len(t) == 4 and all(x.isdigit() for x in t) and t[0] == "100" and 64 <= int(t[1]) <= 127      # Adressen von Tailscale
    return "Tunnel" if h.endswith(".ts.net") or cgnat else "Internet"


def pruefen(eigene=()):
    """Ein Durchgang. eigene: die eigenen Server aus wissen.py (Liste von Einträgen mit URL, TOKEN, NAME). → STAND"""
    jetzt = time.time()
    w_ok, w_txt = _netz_da()
    i_ok, i_txt = _internet_da() if w_ok else (False, "kein Netz")
    t_ok, t_txt = _tunnel_da()
    wege = []
    for q in eigene:
        ok, wert = _gehirn_da(q) if w_ok else (False, "kein Netz")
        wege.append({"name": q.get("NAME", "?"), "weg": _weg(q.get("URL", "")), "ok": ok, "ms": wert if ok else None, "fehler": None if ok else str(wert)})
    g_ok = any(x["ok"] for x in wege) if wege else None
    neu = {"wlan": w_ok, "internet": i_ok, "tunnel": t_ok, "gehirn": g_ok}
    with _SPERRE:
        for k, ok in neu.items():
            alt = STAND[k]
            if ok is False and alt is not False:
                STAND["seit"][k] = jetzt
                if alt is True or k in ("wlan", "gehirn"):          # beim allerersten Durchgang nur melden, was fürs Sprechen zählt
                    _zeile(f"Verbindung: {NAMEN[k]} weg" + (f" ({ {'wlan': w_txt, 'internet': i_txt, 'tunnel': t_txt}.get(k) or ', '.join(x['fehler'] or '' for x in wege)})"), "fehler")
            elif ok is True and alt is False:
                von = STAND["seit"].pop(k, jetzt); dauer = jetzt - von
                STAND["ausfaelle"] = (STAND["ausfaelle"] + [{"was": NAMEN[k], "von": time.strftime("%H:%M:%S", time.localtime(von)), "dauer_s": int(dauer)}])[-20:]
                _zeile(f"Verbindung: {NAMEN[k]} wieder da nach {dauer:.0f} s", "info")
            STAND[k] = ok
        STAND["text"] = {"wlan": w_txt, "internet": i_txt, "tunnel": t_txt}
        STAND["wege"], STAND["t"] = wege, jetzt
        fehlt = [k for k in ("wlan", "tunnel") if STAND[k] is False and jetzt - STAND["seit"].get(k, jetzt) > HEILEN_NACH]
    if fehlt and jetzt - _geheilt[0] > HEILEN_PAUSE: _heilen(fehlt)
    return STAND


def _zeile(text, art):
    print("  " + text, flush=True)
    try: melden[0](art, text)
    except Exception: pass


def _heilen(fehlt):
    _geheilt[0] = time.time()
    if not os.path.exists(HELFER):
        _zeile(f"Verbindung: {' und '.join(NAMEN[k] for k in fehlt)} fehlt seit über {HEILEN_NACH:.0f} s; kein Hilfsprogramm zum Wiederherstellen "
               "(momo_update.sh --voll richtet es ein)", "info"); return
    try:
        r = subprocess.run(["sudo", "-n", HELFER], capture_output=True, text=True, timeout=60)
        _zeile(f"Verbindung: {' und '.join(NAMEN[k] for k in fehlt)} fehlt seit über {HEILEN_NACH:.0f} s, Netz und Tailscale neu gestartet"
               + ("" if r.returncode == 0 else f" (Rückgabe {r.returncode}: {(r.stderr or r.stdout).strip()[-100:]})"), "info")
    except Exception as e:
        _zeile(f"Verbindung: Wiederherstellen fehlgeschlagen ({repr(e)[:80]})", "info")


def kurz():
    """Für das Dashboard (oben auf jeder Seite) und die Lage: was da ist, was fehlt, seit wann."""
    with _SPERRE:
        jetzt = time.time()
        fehlt = [{"was": NAMEN[k], "seit": time.strftime("%H:%M", time.localtime(STAND["seit"].get(k, jetzt))), "s": int(jetzt - STAND["seit"].get(k, jetzt))}
                 for k in ("wlan", "internet", "tunnel", "gehirn") if STAND[k] is False]
        beste = next((x for x in STAND["wege"] if x["ok"]), None)
        return {"wlan": STAND["wlan"], "internet": STAND["internet"], "tunnel": STAND["tunnel"], "gehirn": STAND["gehirn"],
                "gehirn_ms": beste["ms"] if beste else None, "gehirn_weg": beste["weg"] if beste else None, "gehirn_name": beste["name"] if beste else None,
                "wege": [dict(x) for x in STAND["wege"]], "fehlt": fehlt, "ausfaelle": list(STAND["ausfaelle"][-5:]), "geprueft": STAND["t"] > 0}


def starten(eigene_holen):
    """eigene_holen(): liefert die eigenen Server (wissen.py), bei jedem Durchgang neu (Einstellungen können sich ändern)."""
    def lauf():
        while True:
            try: pruefen(eigene_holen() or ())
            except Exception as e: print("  Verbindung:", repr(e)[:120], flush=True)
            time.sleep(TAKT)
    threading.Thread(target=lauf, daemon=True).start()


if __name__ == "__main__":
    import wissen
    wissen.laden()
    pruefen([q for q in wissen.LLMS if q.get("EIGEN") == "1"])
    print(json.dumps(kurz(), ensure_ascii=False, indent=1))
