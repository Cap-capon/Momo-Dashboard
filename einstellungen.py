#!/usr/bin/env python3
"""einstellungen.py – Seite „Einstellungen“ der Live-Ansicht und die Werte dahinter.

kann“, „es gibt nur einen User, sein eigener Name“, „2-Faktor über Authenticator-App … nur alle 2 Wochen nötig“.

Was hier eingestellt wird und wo es liegt (alles unter /opt/momo/wissen, nur für momo lesbar):
  einstellungen.json   Verhalten: großes Gehirn an/aus, Wartezeit, eigene Worte, Musikquellen, Lautstärke der Musik,
                       Fernsehen merken, Adresse des Rückenmarks, Standort (für Wetter und Lage)
                       (Kamerabilder bleiben immer auf dem Roboter, kein Schalter dafür)
  llm_<name>.env       Zugänge zu Sprachmodellen (Adresse, Modell, Token, eigener Server ja/nein). Der Token wird nur
                       geschrieben, nie wieder angezeigt und nie an den Browser zurückgegeben.
  anmeldung.json       Anmeldename, zweiter Faktor, Sitzungen (anmeldung.py)
WLAN: zeigt die sichtbaren Netze (nmcli) und verbindet über die sudo-Regel aus dienst_einrichten.sh
  (momo darf ohne Passwort genau „nmcli device wifi connect …“).
Änderungen am Verhalten gelten nach einem Neustart von Momo (Knopf auf der Seite).

Nur über Tailscale und nach Anmeldung erreichbar (momo_blick.py). Jede Änderung steht im Protokoll, ohne Geheimnisse.
"""
import glob, json, os, re, subprocess, threading, time, urllib.request, urllib.error
import wissen

ORDNER = os.environ.get("MOMO_WISSEN", "/opt/momo/wissen")
DATEI = os.path.join(ORDNER, "einstellungen.json")
STANDARD = {"fern_modus": "alles", "fern_start": 4.0, "eigene_worte": True, "musik_quelle": "soundcloud,youtube", "musik_pegel": 0.5, "stimm_db": -5.0,
            "tv_merken": True, "rueckenmark": "http://momo-pi.local:8081", "standort": "", "zuhause": "", "zuhause_adresse": "", "mikro_kanal": "mittel", "stimm_modell": "resnet34",
            "netz_auskunft": True, "beruehrung": True, "echo_abzug": True, "blick_lausch": True, "raum_musik": True, "zuschauen": True, "koerper_melden": True, "unterbrechen": True, "geraeusche": True, "unterricht": True, "wer_spricht": True, "vorfuehr": False, "gesten": True, "vertrautheit": True, "im_staender": False, "alle_richtungen": False,
            "belegung": {}, "nummern": {"tasten": {}, "achsen": {}}}   # Xbox-Controller: was von der Vorgabe abweicht (controller.py: TEILE, TASTEN_VORGABE)
ERLAUBT = {"mikro_kanal": ("mittel", "0", "1"), "stimm_modell": ("resnet34", "resnet293"), "fern_modus": ("alles", "lernen", "aus"), "musik_quelle": ("soundcloud,youtube", "soundcloud", "youtube", "soundcloud,youtube,archiv", "archiv", "aus")}
_W = dict(STANDARD)
HAKEN = {}                       # name → Funktion(wert): Werte, die sofort gelten (gespraech.py trägt sie ein, z. B. mikro_kanal)
_L = threading.Lock()
START = time.time()


def _datei():
    try:
        with open(DATEI, encoding="utf-8") as f: d = json.load(f)
        return {k: v for k, v in d.items() if k in STANDARD} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def laden():
    """Werte für die Seite: was in der Datei steht, sonst das, was das Programm gerade benutzt (wirksam())."""
    d = _datei()
    with _L: _W.update(d)
    return dict(_W)


def wert(name, sonst=None):
    """Eingestellter Wert; steht keiner in der Datei, gilt `sonst` (der Wert aus dem Programm bzw. der Umgebung)."""
    d = _datei()
    if name in d: return d[name]
    return STANDARD.get(name) if sonst is None else sonst


def wirksam(werte):
    """gespraech.py meldet beim Start, womit es wirklich läuft (Datei, sonst Umgebung): das zeigt die Seite an."""
    with _L: _W.update({k: v for k, v in werte.items() if k in STANDARD})


def setzen(neu):
    """Werte prüfen und speichern. → Fehlertext oder ""."""
    sauber = {}
    for k, v in (neu or {}).items():
        if k not in STANDARD: continue
        if k in ERLAUBT:
            if v not in ERLAUBT[k]: return f"Ungültiger Wert für {k}."
        elif isinstance(STANDARD[k], bool): v = bool(v)
        elif isinstance(STANDARD[k], float):
            try: v = float(v)
            except (TypeError, ValueError): return f"{k} muss eine Zahl sein."
            lo, hi = {"fern_start": (1.0, 20.0), "musik_pegel": (0.05, 1.0), "stimm_db": (-15.0, 0.0)}[k]
            if not lo <= v <= hi: return f"{k} muss zwischen {lo} und {hi} liegen."
        elif k in ("standort", "zuhause", "zuhause_adresse"):
            v = " ".join(str(v).split())[:60]
            if v and not re.fullmatch(r"[\w .,'()/-]+", v):
                return "Adresse zuhause: bitte nur Straße und Hausnummer." if k == "zuhause_adresse" else ("Standort" if k == "standort" else "Zuhause") + ": bitte nur den Ortsnamen, zum Beispiel „Leipzig“."
        elif k in ("belegung", "nummern"):
            import controller
            try: v = controller.belegung_pruefen(v) if k == "belegung" else controller.nummern_pruefen(v)
            except ValueError as e: return str(e)
        elif k == "rueckenmark":
            v = str(v).strip().rstrip("/")
            if v and not re.fullmatch(r"https?://[\w.\-]+(:\d{1,5})?", v): return "Adresse des Rückenmarks: http://rechner:port"
        sauber[k] = v
    with _L:
        _W.update(sauber)
        try:
            tmp = DATEI + ".neu"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(_W, f, ensure_ascii=False, indent=1)
            os.replace(tmp, DATEI)
        except OSError as e:
            return f"Nicht gespeichert: {e.strerror or e}"
    print("  Einstellungen geändert:", ", ".join(f"{k}={v}" for k, v in sauber.items())[:300])
    for k, v in sauber.items():
        if k in HAKEN:
            try: HAKEN[k](v)
            except Exception as e: print("  Einstellung", k, "nicht sofort wirksam:", repr(e)[:80])
    return ""


# ---------------------------------------------------------------- Zugänge zu Sprachmodellen (llm_<name>.env)
def _env(pfad):
    d = {}
    try:
        with open(pfad, encoding="utf-8") as f:
            for z in f:
                if "=" in z and not z.lstrip().startswith("#"):
                    k, v = z.strip().split("=", 1); d[k.strip()] = v.strip()
    except OSError:
        pass
    return d


def gehirne():
    """Liste der Zugänge ohne Token (nur ob einer gesetzt ist)."""
    raus = []
    for p in sorted(glob.glob(os.path.join(ORDNER, "llm_*.env"))):
        d = _env(p)
        raus.append({"name": os.path.basename(p)[4:-4], "url": d.get("URL", ""), "modell": d.get("MODELL", ""), "typ": d.get("TYP", "openai"),
                     "eigen": d.get("EIGEN") == "1", "token": bool(d.get("TOKEN")),
                     "token_ende": d.get("TOKEN", "")[-4:] if len(d.get("TOKEN", "")) >= 12 else ""})
    return raus


def gehirn_speichern(name, url, modell, token="", eigen=False):
    name, url, modell, token = (name or "").strip().lower(), (url or "").strip().rstrip("/"), (modell or "").strip(), (token or "").strip()
    url = wissen.basis(url)
    if not re.fullmatch(r"[a-z0-9_]{2,24}", name): return "Kurzname: 2 bis 24 Zeichen, nur Kleinbuchstaben, Ziffern, Unterstrich."
    if not re.fullmatch(r"https?://[^\s/]+(/[^\s]*)?", url): return "Adresse: http://… oder https://…"
    if not modell or len(modell) > 120 or re.search(r"\s", modell): return "Modellname fehlt oder enthält Leerzeichen."
    if len(token) > 600 or re.search(r"\s", token): return "Der Token enthält Leerzeichen oder ist zu lang."
    pfad = os.path.join(ORDNER, f"llm_{name}.env")
    alt = _env(pfad)
    fremd, gleich = wissen.anbieter(url), alt.get("URL", "") == url
    if fremd and eigen: return f"{fremd} ist ein fremder Anbieter. Bitte „eigener Server“ ausschalten, sonst gingen Gedächtnis und Namen dorthin."
    if fremd and not url.startswith("https://"): return f"{fremd} nur über https://, sonst ginge der Schlüssel offen durchs Netz."
    if not token and alt.get("TOKEN") and not gleich: return "Neue Adresse: bitte den Schlüssel dafür eingeben. Der gespeicherte gehört zur bisherigen Adresse."
    token = token or alt.get("TOKEN", "")
    typ = wissen.typ_fuer(url, alt.get("TYP", "openai") if gleich else "openai")
    text = f"NAME={name}\nTYP={typ}\nURL={url}\nMODELL={modell}\nTOKEN={token}\nPRIO={alt.get('PRIO', '50' if fremd else '10')}\nTIMEOUT={alt.get('TIMEOUT', '25')}\nEIGEN={'1' if eigen else '0'}\n"
    try:
        fd = os.open(pfad + ".neu", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(text)
        os.replace(pfad + ".neu", pfad)
    except OSError as e:
        return f"Nicht gespeichert: {e.strerror or e}"
    print(f"  Einstellungen: Zugang {name} gespeichert ({url}, {modell}, eigener Server: {'ja' if eigen else 'nein'}, Token {'gesetzt' if token else 'leer'})")
    return ""


def gehirn_modelle(url, token="", name=""):
    """Fragt die Adresse nach ihren Modellen (/v1/models). Ohne Token gilt der gespeicherte des Zugangs `name`.
    → {"modelle": [...], "fehler": ""}"""
    url = wissen.basis(url)
    if not re.fullmatch(r"https?://[^\s/]+(/[^\s]*)?", url): return {"modelle": [], "fehler": "Adresse: http://… oder https://…"}
    token = (token or "").strip()
    alt = _env(os.path.join(ORDNER, f"llm_{name}.env")) if re.fullmatch(r"[a-z0-9_]{2,24}", name or "") else {}
    gleich = alt.get("URL", "") == url
    if not token and gleich: token = alt.get("TOKEN", "")          # nie den Schlüssel eines Zugangs an eine andere Adresse schicken
    try:
        return {"modelle": sorted(wissen.modelle(url, wissen.typ_fuer(url, alt.get("TYP", "openai") if gleich else "openai"), token))[:1000], "fehler": ""}
    except urllib.error.HTTPError as e:
        return {"modelle": [], "fehler": {401: "Der Server lehnt den Token ab (401).", 403: "Kein Zugriff mit diesem Token (403).", 404: "Unter dieser Adresse gibt es kein /v1/models (404)."}.get(e.code, f"Der Server antwortet mit Fehler {e.code}.")}
    except Exception as e:
        return {"modelle": [], "fehler": f"Keine Antwort von {url} ({type(e).__name__}). Adresse und Netz prüfen."}


HF_DATEI = os.path.join(ORDNER, "huggingface.env")


def hf_stand():
    """Ist ein Token hinterlegt? → {"gesetzt", "ende"} (die letzten vier Zeichen, wie bei den Sprachmodellen)."""
    t = _env(HF_DATEI).get("TOKEN", "")
    return {"gesetzt": bool(t), "ende": t[-4:] if len(t) >= 12 else ""}


def hf_anwenden():
    """Den hinterlegten Token in die Umgebung dieses Programms setzen (beim Start und nach dem Speichern). → gesetzt?"""
    t = _env(HF_DATEI).get("TOKEN", "")
    for k in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"):
        if t: os.environ[k] = t
        elif os.environ.get(k) and os.environ.get("MOMO_HF_VON_DATEI") == "1": os.environ.pop(k, None)
    if t: os.environ["MOMO_HF_VON_DATEI"] = "1"
    return bool(t)


def hf_speichern(token):
    """Token speichern (leer = entfernen). → Fehlertext oder leer."""
    token = (token or "").strip()
    if token and not re.fullmatch(r"hf_[A-Za-z0-9]{20,200}", token): return "Das sieht nicht nach einem Hugging-Face-Token aus (beginnt mit hf_, nur Buchstaben und Ziffern)."
    try:
        if not token:
            if os.path.exists(HF_DATEI): os.remove(HF_DATEI)
        else:
            os.makedirs(ORDNER, exist_ok=True)
            fd = os.open(HF_DATEI + ".neu", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(f"TOKEN={token}\n")
            os.replace(HF_DATEI + ".neu", HF_DATEI)
    except OSError as e:
        return f"Nicht gespeichert: {e.strerror or e}"
    hf_anwenden()
    print(f"  Einstellungen: Hugging-Face-Token {'gespeichert' if token else 'entfernt'}")
    return ""


def gehirn_token(name):
    """Der gespeicherte Token eines Zugangs: nur auf ausdrücklichen Klick in den Einstellungen (angemeldet, zweiter Faktor)."""
    if not re.fullmatch(r"[a-z0-9_]{2,24}", name or ""): return {"token": "", "fehler": "Unbekannter Zugang."}
    print(f"  Einstellungen: Token von {name} angezeigt")
    return {"token": _env(os.path.join(ORDNER, f"llm_{name}.env")).get("TOKEN", ""), "fehler": ""}


def gehirn_weg(name):
    if not re.fullmatch(r"[a-z0-9_]{2,24}", name or ""): return "Unbekannter Zugang."
    try: os.remove(os.path.join(ORDNER, f"llm_{name}.env"))
    except OSError as e: return f"Nicht entfernt: {e.strerror or e}"
    print(f"  Einstellungen: Zugang {name} entfernt")
    return ""


# ------------------------------------------------------------------ Konten für Mail und Kalender

# Dashboard hinterlegen, oder Google-Account und Outlook möglich machen.“ Hier liegen nur die Zugänge (Datei konto_<name>.env,
# nur für den Benutzer momo lesbar). Das Passwort gibt Tom selbst ein; es wird nie wieder angezeigt, steht in keiner Antwort
# an den Browser und in keiner Protokollzeile. Momo liest damit noch nichts: Termine und Mails folgen in einer späteren Runde.
KONTO_ART = {"imap": ("Mail (IMAP)", "", 993), "caldav": ("Kalender (CalDAV)", "", 443), "google": ("Google (Mail über IMAP)", "imap.gmail.com", 993),
             "outlook": ("Outlook / Microsoft 365 (IMAP)", "outlook.office365.com", 993)}


def konten():
    """Liste der hinterlegten Konten, ohne Passwort (nur ob eines gesetzt ist)."""
    raus = []
    for p in sorted(glob.glob(os.path.join(ORDNER, "konto_*.env"))):
        d = _env(p)
        raus.append({"name": os.path.basename(p)[6:-4], "art": d.get("ART", "imap"), "art_name": KONTO_ART.get(d.get("ART", "imap"), ("?",))[0], "server": d.get("SERVER", ""),
                     "port": d.get("PORT", ""), "benutzer": d.get("BENUTZER", ""), "passwort": bool(d.get("PASSWORT"))})
    return raus


def konto_speichern(name, art, server, port, benutzer, passwort=""):
    name, art, server, benutzer = (name or "").strip().lower(), (art or "").strip().lower(), (server or "").strip(), (benutzer or "").strip()
    passwort = passwort or ""
    if not re.fullmatch(r"[a-z0-9_]{2,24}", name): return "Kurzname: 2 bis 24 Zeichen, nur Kleinbuchstaben, Ziffern, Unterstrich."
    if art not in KONTO_ART: return "Unbekannte Art."
    server = server or KONTO_ART[art][1]
    if art == "caldav":
        if not re.fullmatch(r"https://[^\s/]+(/[^\s]*)?", server): return "Kalender-Adresse: https://… (verschlüsselt, sonst ginge das Passwort offen durchs Netz)."
    elif not re.fullmatch(r"[A-Za-z0-9.-]{3,200}", server): return "Server: nur der Name, z. B. imap.example.de"
    try: port = int(port or KONTO_ART[art][2])
    except (TypeError, ValueError): return "Port: eine Zahl."
    if not 1 <= port <= 65535: return "Port: 1 bis 65535."
    if not benutzer or len(benutzer) > 200 or re.search(r"[\s\n]", benutzer): return "Benutzer fehlt oder enthält Leerzeichen."
    if len(passwort) > 400 or "\n" in passwort or "\r" in passwort: return "Das Passwort ist zu lang oder enthält einen Zeilenumbruch."
    pfad = os.path.join(ORDNER, f"konto_{name}.env")
    passwort = passwort or _env(pfad).get("PASSWORT", "")
    if not passwort: return "Passwort fehlt."
    text = f"NAME={name}\nART={art}\nSERVER={server}\nPORT={port}\nBENUTZER={benutzer}\nPASSWORT={passwort}\n"
    try:
        os.makedirs(ORDNER, exist_ok=True)
        fd = os.open(pfad + ".neu", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f: f.write(text)
        os.replace(pfad + ".neu", pfad)
    except OSError as e:
        return f"Nicht gespeichert: {e.strerror or e}"
    print(f"  Einstellungen: Konto {name} gespeichert ({KONTO_ART[art][0]}, Passwort gesetzt)")
    return ""


def konto_weg(name):
    if not re.fullmatch(r"[a-z0-9_]{2,24}", name or ""): return "Unbekanntes Konto."
    try: os.remove(os.path.join(ORDNER, f"konto_{name}.env"))
    except OSError as e: return f"Nicht entfernt: {e.strerror or e}"
    print(f"  Einstellungen: Konto {name} entfernt")
    return ""


def konto_test(name):
    """Anmelden und sofort wieder abmelden: stimmt der Zugang? Es wird nichts gelesen. → {"ok", "fehler", "sekunden"}"""
    if not re.fullmatch(r"[a-z0-9_]{2,24}", name or ""): return {"ok": False, "fehler": "Unbekanntes Konto."}
    d = _env(os.path.join(ORDNER, f"konto_{name}.env"))
    if not d.get("PASSWORT"): return {"ok": False, "fehler": "Für dieses Konto ist kein Passwort hinterlegt."}
    t = time.monotonic()
    sauber_ = lambda x: " ".join(str(x).replace(d["PASSWORT"], "…").split())[:200]
    try:
        if d.get("ART") == "caldav":
            import base64, urllib.request, urllib.error
            req = urllib.request.Request(d["SERVER"], method="PROPFIND", data=b'<?xml version="1.0"?><d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/></d:prop></d:propfind>',
                                         headers={"Depth": "0", "Content-Type": "application/xml", "User-Agent": "Momo/1.0",
                                                  "Authorization": "Basic " + base64.b64encode(f"{d['BENUTZER']}:{d['PASSWORT']}".encode()).decode()})
            try:
                with urllib.request.urlopen(req, timeout=8) as r: code = r.status
            except urllib.error.HTTPError as e: code = e.code
            if code not in (200, 207): return {"ok": False, "fehler": {401: "Der Server lehnt Benutzer oder Passwort ab (401).", 403: "Zugriff verweigert (403).", 404: "Unter dieser Adresse gibt es keinen Kalender (404)."}.get(code, f"Antwort des Servers: {code}")}
        else:
            import imaplib
            m = imaplib.IMAP4_SSL(d["SERVER"], int(d.get("PORT") or 993), timeout=8)
            try: m.login(d["BENUTZER"], d["PASSWORT"])
            finally:
                try: m.logout()
                except Exception: pass
    except Exception as e:
        txt = sauber_(e.args[0].decode("utf-8", "replace") if e.args and isinstance(e.args[0], bytes) else e)
        return {"ok": False, "fehler": f"Anmeldung nicht möglich: {txt or type(e).__name__}"}
    return {"ok": True, "fehler": "", "sekunden": round(time.monotonic() - t, 1)}


def gehirn_test(name):
    """Fragt den Zugang nach seinen Modellen und stellt eine kurze Frage. → {"ok", "modelle", "antwort", "sekunden", "fehler"}"""
    d = _env(os.path.join(ORDNER, f"llm_{name}.env")) if re.fullmatch(r"[a-z0-9_]{2,24}", name or "") else {}
    if not d.get("URL"): return {"ok": False, "fehler": "Unbekannter Zugang."}
    raus = {"ok": False, "modelle": [], "antwort": "", "sekunden": None, "fehler": ""}
    try:
        raus["modelle"] = wissen.modelle(d["URL"], d.get("TYP", "openai"), d.get("TOKEN", ""))
        t = time.monotonic()
        raus["antwort"] = wissen._llm(d, "Antworte nur mit dem Wort: bereit", wissen.SYSTEM_FRAGE)[:80]      # derselbe Weg wie im Gespräch
        raus["sekunden"] = round(time.monotonic() - t, 2); raus["ok"] = bool(raus["antwort"])
        if not raus["ok"]: raus["fehler"] = "Der Zugang antwortet, aber ohne Text. Bitte ein anderes Modell wählen."
    except Exception as e:
        raus["fehler"] = wissen.fehlertext(e)
    return raus


# ---------------------------------------------------------------- WLAN
def wlan_liste():
    try:
        r = subprocess.run(["nmcli", "-t", "-f", "IN-USE,SSID,SIGNAL,SECURITY", "device", "wifi", "list"], capture_output=True, text=True, timeout=12)
    except Exception as e:
        return {"netze": [], "fehler": f"nmcli nicht verfügbar ({type(e).__name__})"}
    netze, gesehen = [], set()
    for z in r.stdout.splitlines():
        t = re.split(r"(?<!\\):", z)
        if len(t) < 4 or not t[1] or t[1] in gesehen: continue
        gesehen.add(t[1])
        netze.append({"ssid": t[1].replace("\\:", ":"), "verbunden": t[0].strip() == "*", "signal": int(t[2] or 0), "schutz": t[3] or "offen"})
    netze.sort(key=lambda n: (-n["verbunden"], -n["signal"]))
    return {"netze": netze[:25], "fehler": "" if r.returncode == 0 else (r.stderr.strip()[:120] or "nmcli meldet einen Fehler")}


def wlan_verbinden(ssid, passwort=""):
    ssid, passwort = (ssid or "").strip(), passwort or ""
    if not 1 <= len(ssid.encode()) <= 32 or ssid.startswith("-"): return "Name des Netzes fehlt oder ist ungültig."
    if passwort and not 8 <= len(passwort) <= 63: return "Das WLAN-Passwort hat 8 bis 63 Zeichen."
    cmd = ["sudo", "-n", "/usr/local/sbin/momo-wlan-verbinden", ssid]       # prüft selbst, Passwort über stdin
    try:
        r = subprocess.run(cmd, input=passwort + "\n", capture_output=True, text=True, timeout=45)
    except Exception as e:
        return f"Nicht verbunden ({type(e).__name__})."
    print(f"  Einstellungen: WLAN „{ssid}“ – {'verbunden' if r.returncode == 0 else 'nicht verbunden'}")
    if r.returncode == 0: return ""
    f = (r.stderr or r.stdout).strip().splitlines()[-1][:160] if (r.stderr or r.stdout).strip() else "unbekannter Fehler"
    return "Dafür fehlt die Berechtigung. Bitte einmal momo_update.sh --voll ausführen." if "password is required" in f or "sudo:" in f else f"Nicht verbunden: {f}"


def neustart():
    """Momo neu starten (nach einer Antwort an den Browser): über die sudo-Regel, sonst beendet sich das Programm und systemd
    startet es neu (Restart=always)."""
    def los():
        time.sleep(0.8)
        try:
            if subprocess.run(["sudo", "-n", "/usr/bin/systemctl", "restart", "momo"], timeout=20).returncode == 0: return
        except Exception:
            pass
        os._exit(0)
    print("  Einstellungen: Neustart angefordert")
    threading.Thread(target=los, daemon=True).start()


_https = {"t": 0.0, "adresse": ""}


def https_adresse():
    """Sichere Adresse über Tailscale Serve, falls eingerichtet (https://<name>.<tailnet>.ts.net). Alle 5 min neu gelesen."""
    if time.time() - _https["t"] > 300:
        _https["t"] = time.time()
        try:
            aus = subprocess.run(["tailscale", "serve", "status"], capture_output=True, text=True, timeout=5).stdout
            m = re.search(r"https://[\w.-]+\.ts\.net", aus)
            _https["adresse"] = m.group(0) if m else ""
        except Exception:
            _https["adresse"] = ""
    return _https["adresse"]


def stand():
    import hashlib
    hier = os.path.dirname(os.path.abspath(__file__))
    try: md5 = hashlib.md5(open(os.path.join(hier, "gespraech.py"), "rb").read()).hexdigest()[:8]
    except OSError: md5 = "?"
    return {"programm": md5, "seit": time.strftime("%d.%m.%Y %H:%M", time.localtime(START))}


SEITE = r"""<!doctype html><html lang="de"><head><meta charset="utf-8"><title>Momo – Einstellungen</title>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script>(function(){var w=null;try{w=localStorage.getItem('momo_design')}catch(e){}if(w==='hell'||w==='dunkel')document.documentElement.dataset.design=w;})();</script>
<style>
:root{--bg:#f2f1ec;--karte:#fff;--rand:#e4e2db;--text:#1d1d1f;--leise:#6e6e73;--stumm:#898781;--gitter:#e1e0d9;--akzent:#138f8b;--gut:#2b8a4a;--warn:#b1621a;--krit:#c4472d;--linie:#c9c7bf}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,sans-serif}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:12px 16px;border-bottom:1px solid var(--rand)}h1{font-size:17px;margin:0;font-weight:600}
.chip{padding:3px 10px;border-radius:99px;background:var(--karte);border:1px solid var(--rand);font-size:13px;color:var(--leise)}.chip b{color:var(--text)}
/* Zwei Spalten, in die die Flächen der Reihe nach einfließen (keine Lücken unter kurzen Flächen); schmal: eine Spalte */
main{display:block;columns:2;column-gap:var(--luecke,16px);padding:16px}@media(max-width:1100px){main{columns:1}}
.karte{background:var(--karte);border:1px solid var(--rand);border-radius:10px;min-width:0;padding:0 var(--pk,14px) var(--pk,14px);break-inside:avoid;margin:0 0 var(--luecke,16px);display:block}.karte>h2{font-size:13px;margin:0 calc(-1*var(--pk,14px)) 4px!important;color:var(--leise)}
.z{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);gap:8px 18px;align-items:start;padding:14px 0;border-bottom:1px solid var(--rand)}.z:first-of-type{padding-top:4px}
.z:last-of-type{border-bottom:0}.z>label:first-child,.z>.l{font-weight:600;font-size:14.5px;padding-top:8px}.z small{display:block;font-weight:400;color:var(--leise);font-size:13px;line-height:1.4;margin-top:3px}
@media(max-width:620px){.z{grid-template-columns:1fr}.z>label:first-child,.z>.l{padding-top:0}.knoepfe button,.reihe button{flex:1 1 auto}}
input[type=text],input[type=password],input[type=number],select{width:100%;min-width:0;background:transparent;color:var(--text);border:1px solid var(--linie);padding:8px 10px;font:inherit;font-size:14px}
input:focus,select:focus,button:focus-visible{outline:2px solid var(--akzent);outline-offset:1px}
button{background:transparent;color:var(--text);border:1px solid var(--linie);padding:8px 14px;font:inherit;font-size:14px;cursor:pointer}
button.haupt{background:var(--akzent);border-color:var(--akzent);color:var(--karte);font-weight:600}button.rot{color:var(--krit);border-color:var(--krit)}
button:disabled{opacity:.5;cursor:default}.knoepfe{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px;align-items:center}
.schalter{display:inline-flex;align-items:center;gap:10px;cursor:pointer}.schalter input{appearance:none;width:44px;height:24px;border:1px solid var(--linie);background:var(--gitter);position:relative;cursor:pointer;margin:0;transition:background-color .2s}
.schalter input::after{content:"";position:absolute;left:2px;top:2px;width:18px;height:18px;background:var(--text);transition:transform .25s cubic-bezier(.2,.8,.2,1)}
.schalter input:checked{background:var(--akzent);border-color:var(--akzent)}.schalter input:checked::after{transform:translateX(20px);background:var(--karte)}
.meld{font-size:13px;min-height:1.3em}.meld.ok{color:var(--gut)}.meld.fehler{color:var(--krit)}
.liste{border:1px solid var(--rand);border-radius:12px;margin-top:4px;overflow:hidden}.liste:empty{display:none}.liste>div{display:flex;flex-wrap:wrap;gap:8px 10px;align-items:center;padding:8px 10px;border-bottom:1px solid var(--gitter);font-size:14px}.liste>div:last-child{border-bottom:0}
.liste .n{flex:1 1 120px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.liste small{color:var(--leise)}.liste button{padding:4px 10px;font-size:13px}
.marke{font:400 11px ui-monospace,monospace;letter-spacing:.06em;text-transform:uppercase;padding:1px 7px;border:1px solid currentColor}.marke.an{color:var(--gut)}.marke.aus{color:var(--stumm)}
#qr{display:flex;gap:16px;align-items:center;flex-wrap:wrap;margin-top:10px}#zf-geheim{white-space:normal;word-break:break-word;display:inline-block;margin-top:4px}#qr svg,#qr img{width:168px;height:168px;background:#fff;padding:8px;border:1px solid var(--linie)}
code{font:13px ui-monospace,monospace;white-space:nowrap;background:color-mix(in srgb,var(--text) 6%,transparent);padding:2px 6px}
.hinweis{font-size:13.5px;line-height:1.45;color:var(--leise);margin:8px 0 0}
.reihe{display:flex;gap:8px;flex-wrap:wrap}.reihe input{flex:1 1 140px}.reihe button{flex:none;white-space:nowrap}
.wahl{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.wahl button{padding:5px 10px;font-size:13px}.wahl button[aria-pressed=true]{background:var(--akzent);border-color:var(--akzent);color:var(--karte)}
details.klapp>summary{display:flex;gap:10px 14px;align-items:baseline;flex-wrap:wrap;cursor:pointer;min-height:48px;padding:12px 0 10px;list-style-position:outside}details.klapp>summary h2{margin:0;padding:0;display:inline}
details.klapp>summary small{color:var(--leise);font-size:13px;font-weight:400;flex:1 1 200px;min-width:0}details.klapp:not([open]){padding-bottom:0}details.klapp>summary:focus-visible{outline:2px solid var(--akzent);outline-offset:2px;border-radius:6px}
</style></head><body>
<header><h1>Momo – Einstellungen</h1><span class="chip">Programm <b id="prog">–</b></span><span class="chip">läuft seit <b id="seit">–</b></span><span class="chip">Verbindung <b id="verb">–</b></span></header>
<main>
<details class="karte klapp" id="k-konto"><summary><h2>Konto und Sicherheit</h2><small id="kz-konto"></small></summary>
 <div class="z"><label for="name">Anmeldename<small>Es gibt genau ein Konto. Das Passwort ist das von „momo“ auf dem Roboter (ändern mit <code>passwd</code>).</small></label>
  <div><input type="text" id="name" maxlength="32" autocomplete="username" spellcheck="false"><div class="knoepfe"><button id="name-s">Namen speichern</button><span class="meld" id="name-m"></span></div></div></div>
 <div class="z"><div class="l">Zweiter Faktor <span class="marke aus" id="zf-marke">aus</span><small>Code aus einer Authenticator-App (z. B. Aegis, Google Authenticator, 1Password). Ein Gerät gilt danach <b id="gt">14</b> Tage als bekannt und fragt in der Zeit nicht wieder nach dem Code.</small></div>
  <div><div class="knoepfe" style="margin-top:0"><button id="zf-neu" class="haupt">Einrichten</button><button id="zf-aus" class="rot" hidden>Ausschalten</button></div>
   <div id="zf-box" hidden><div id="qr"><div id="qr-bild"></div><div style="flex:1;min-width:200px"><div class="hinweis" style="margin-top:0">1. QR-Code mit der App scannen (oder den Schlüssel eintippen):</div><code id="zf-geheim"></code>
    <div class="hinweis">2. Den sechsstelligen Code aus der App eingeben:</div><input type="text" id="zf-code" inputmode="numeric" maxlength="7" autocomplete="one-time-code" style="margin-top:6px;letter-spacing:.3em;font-size:18px;text-align:center;max-width:180px">
    <div class="knoepfe"><button id="zf-an" class="haupt">Einschalten</button></div></div></div></div>
   <div id="zf-aus-box" hidden><div class="hinweis">Zum Ausschalten einen aktuellen Code eingeben:</div><input type="text" id="zf-aus-code" inputmode="numeric" maxlength="7" style="margin-top:6px;letter-spacing:.3em;font-size:18px;text-align:center;max-width:180px"><div class="knoepfe"><button id="zf-aus-ok" class="rot">Wirklich ausschalten</button></div></div>
   <div class="meld" id="zf-m"></div></div></div>
 <div class="z"><div class="l">Sitzungen<small>Angemeldet bleibt man <b id="st">14</b> Tage, auch über einen Neustart von Momo. <span id="sz"></span></small></div>
  <div><button id="abm">Überall sonst abmelden und Geräte vergessen</button><div class="meld" id="abm-m"></div></div></div>
</details>
<details class="karte klapp" id="k-gehirn"><summary><h2>Großes Gehirn und andere Sprachmodelle</h2><small id="kz-gehirn"></small></summary>
 <div class="liste" id="gl"></div>
 <div class="z" style="margin-top:8px"><label for="g-name">Kurzname</label><input type="text" id="g-name" placeholder="z. B. rtx6000" maxlength="24" spellcheck="false"></div>
 <div class="z"><label for="g-anb">Anbieter<small>Trägt die Adresse ein. Den Schlüssel bekommst du beim Anbieter; die Nutzung kostet dort meist Geld.</small></label>
  <select id="g-anb"><option value="">eigener Server oder anderer Anbieter</option><option value="https://api.anthropic.com">Claude (Anthropic)</option><option value="https://api.openai.com">OpenAI</option><option value="https://openai.inference.de-txl.ionos.com">IONOS</option><option value="https://openrouter.ai/api">OpenRouter</option></select></div>
 <div class="z"><label for="g-url">Adresse<small>Claude oder OpenAI-kompatibel, ohne /v1</small></label><input type="text" id="g-url" placeholder="https://ai.example.de" spellcheck="false"></div>
 <div class="z"><label for="g-token">Token<small>Der Schlüssel für diese Adresse. Leer lassen = den gespeicherten behalten.</small></label>
  <div><div class="reihe"><input type="password" id="g-token" autocomplete="off" spellcheck="false"><button type="button" id="g-zeig" aria-pressed="false" title="Token anzeigen oder verbergen">Anzeigen</button></div></div></div>
 <div class="z"><label for="g-modell">Modell<small>„Modelle abrufen“ fragt die Adresse, welche Modelle es dort gibt. Eines anklicken oder den Namen eintippen; beim Tippen wird die Liste kürzer.</small></label>
  <div><div class="reihe"><input type="text" id="g-modell" placeholder="qwen3.8-27b-long" spellcheck="false"><button type="button" id="g-holen">Modelle abrufen</button></div><div class="wahl" id="g-wahl"></div></div></div>
 <div class="z"><div class="l">Eigener Server<small>Nur dann denkt Momo darüber und schickt Lage, Gedächtnis und Namen mit. Fremde Anbieter bekommen nur die Sachfrage.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="g-eigen"><span>ja, eigener Server</span></label></div>
 <div class="knoepfe"><button id="g-s" class="haupt">Zugang speichern</button><span class="meld" id="g-m"></span></div>
 <h3 style="font-size:14px;margin:18px 0 0">Hugging Face</h3>
 <p class="hinweis" style="margin-top:4px">Von dort lädt Momo Stimmen und Modelle (zum Beispiel eine neue Sprache). Mit einem Token gelten die Grenzen für angemeldete Abrufe, und die Warnung im Protokoll entfällt. Ein Token mit Leserecht reicht (huggingface.co, Settings, Access Tokens). Er liegt nur auf dem Roboter und wird nach dem Speichern nicht mehr angezeigt.</p>
 <div class="z"><label for="hf-token">Token<small id="hf-stand">kein Token hinterlegt</small></label>
  <div class="reihe"><input type="password" id="hf-token" autocomplete="off" spellcheck="false" placeholder="hf_…"><button type="button" id="hf-s" class="haupt">Speichern</button><button type="button" id="hf-weg" class="rot">Entfernen</button></div></div>
 <div class="knoepfe"><span class="meld" id="hf-m"></span></div>
</details>
<details class="karte klapp" id="k-konten"><summary><h2>Konten für Mail und Kalender</h2><small id="kz-konten"></small></summary>
 <p class="hinweis" style="margin-top:0">Hier hinterlegst du die Zugänge. Momo liest damit noch nichts; Termine und Mails folgen später. Das Passwort liegt nur auf dem Roboter und wird nach dem Speichern nicht mehr angezeigt.</p>
 <div class="liste" id="kl"></div>
 <div class="z" style="margin-top:8px"><label for="k-name">Kurzname</label><input type="text" id="k-name" placeholder="z. B. koreva_mail" maxlength="24" spellcheck="false"></div>
 <div class="z"><label for="k-art">Art<small id="k-art-h"></small></label><select id="k-art"><option value="imap">Mail (IMAP)</option><option value="caldav">Kalender (CalDAV, z. B. Nextcloud)</option><option value="google">Google (Mail über IMAP)</option><option value="outlook">Outlook / Microsoft 365 (IMAP)</option></select></div>
 <div class="z"><label for="k-server" id="k-server-l">Server</label><div class="reihe"><input type="text" id="k-server" placeholder="imap.example.de" spellcheck="false"><input type="number" id="k-port" min="1" max="65535" placeholder="993" aria-label="Port" style="flex:0 1 96px"></div></div>
 <div class="z"><label for="k-benutzer">Benutzer<small>meist die Mail-Adresse</small></label><input type="text" id="k-benutzer" autocomplete="off" spellcheck="false"></div>
 <div class="z"><label for="k-passwort">Passwort<small>Leer lassen = das gespeicherte behalten.</small></label><input type="password" id="k-passwort" autocomplete="new-password" spellcheck="false"></div>
 <div class="knoepfe"><button id="k-s" class="haupt">Konto speichern</button><span class="meld" id="k-m"></span></div>
</details>
<details class="karte klapp" id="k-verhalten"><summary><h2>Verhalten</h2><small id="kz-verhalten"></small></summary>
 <div class="z"><label for="w-standort">Standort<small>Wo Momo gerade steht. Dafür holt er das Wetter (Deutscher Wetterdienst), und der Ort steht in dem, was er über seine Lage weiß. Leer lassen: Momo stellt ihn selbst fest – im Heimnetz ist es sein Zuhause, sonst der Ort seiner öffentlichen Adresse (auf die Stadt genau, nicht immer richtig).</small></label><input type="text" id="w-standort" maxlength="60" placeholder="leer = selbst feststellen" spellcheck="false"></div>
 <div class="z"><label for="w-zuhause">Zuhause<small>Der Ort, an dem Momo wohnt. Ist er gleich dem Standort, weiß Momo, dass er zuhause ist und der Raum um ihn sein Zuhause; sonst weiß er, dass er unterwegs ist (Vorführung, Besuch).</small></label><input type="text" id="w-zuhause" maxlength="60" placeholder="Magdeburg" spellcheck="false"></div>
 <div class="z"><label for="w-zuhause_adresse">Adresse zuhause<small>Die Straße, in der Momo wohnt. Er nennt sie, wenn ihn jemand fragt, wo er wohnt. Ob er gerade zuhause ist, merkt er außerdem selbst am Netz: Das WLAN (oder der Router), in dem er beim ersten Start zuhause hängt, gilt als Heimnetz; in einem anderen Netz weiß er, dass er unterwegs ist. Die Netz-Kennung bleibt auf dem Roboter.</small></label><input type="text" id="w-zuhause_adresse" maxlength="60" placeholder="Musterstraße 1" spellcheck="false"></div>
 <div class="z"><label for="w-mikro_kanal">Mikrofon-Kanal<small>Das Mikrofon liefert zwei Kanäle. „beide gemischt“ ist der bisherige Weg. Welcher besser versteht, misst der Hörtest: auf der Seite Live „Hörtest“ eintippen und den Satz nachsprechen; ist ein Kanal klar besser, stellt Momo ihn selbst ein. Gilt sofort.</small></label>
  <select id="w-mikro_kanal"><option value="mittel">beide gemischt</option><option value="0">Kanal 0</option><option value="1">Kanal 1</option></select></div>
 <div class="z"><label for="w-stimm_modell">Stimmen erkennen: Modell<small>„genauer“ (ResNet293) erkannte in der Simulation 81 statt 72 von 100 Sätzen, rechnet je Satz etwa 0,25 s statt 0,05 s. Nach dem Umschalten muss jeder seine Stimme neu einlernen („Momo, lern meine Stimme neu“); die alten Abdrücke bleiben gespeichert und gelten wieder, wenn man zurückschaltet. Gilt nach dem Neustart.</small></label>
  <select id="w-stimm_modell"><option value="resnet34">bisher (ResNet34)</option><option value="resnet293">genauer (ResNet293)</option></select></div>
 <div class="z"><label for="w-fern_modus">Denken über das große Gehirn<small>„immer“: jede Antwort; „nur merken“: nur das Auswerten fürs Gedächtnis; „aus“: alles lokal auf dem Jetson.</small></label>
  <select id="w-fern_modus"><option value="alles">immer</option><option value="lernen">nur merken</option><option value="aus">aus</option></select></div>
 <div class="z"><label for="w-fern_start">Wartezeit auf das große Gehirn<small>Kommt in dieser Zeit kein erstes Wort, antwortet das lokale Modell. Sekunden.</small></label><input type="number" id="w-fern_start" min="1" max="20" step="0.5"></div>
 <div class="z"><div class="l">Feste Sätze in eigenen Worten<small>Begrüßungen und eigene Fragen formuliert das große Gehirn passend zur Lage.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-eigene_worte"><span>an</span></label></div>
 <div class="z"><div class="l">Auf Berührung am Gesicht reagieren<small>Streicheln und Tippen auf das Display. Meldet das Display viele Berührungen, während niemand im Bild ist, übergeht Momo sie von selbst. Aus: Momo reagiert gar nicht darauf (das Gesicht selbst blinzelt weiter, das macht das Display allein).</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-beruehrung"><span>an</span></label></div>
 <div class="z"><div class="l">Eigene Musik aus dem Mikrofon herausrechnen<small>Damit Momo auch hört, wenn er selbst Musik oder Radio spielt. Er zieht ab, was er gerade spielt, und benutzt das Ergebnis nur, wenn die Musik dadurch am Mikrofon deutlich leiser wird; im Protokoll steht alle 30 Sekunden, um wie viel. Aus: Mikrofon unverändert.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-echo_abzug"><span>an</span></label></div>
 <div class="z"><div class="l">Auf Musik im Raum reagieren<small>Läuft Musik, die nicht von Momo kommt, und ist jemand da: Antennen wippen im Takt mit, höchstens alle 30 Minuten ein kurzer Satz zur Musik. Ohne Menschen, bei Fernseher oder Telefonat bleibt er still. Aus: er nimmt sie nur als lauten Ton wahr.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-raum_musik"><span>an</span></label></div>
 <div class="z"><div class="l">Musik leiser, wenn mich jemand ansieht<small>Wer nah vor Momo steht und ihn ansieht, während er Musik spielt, bekommt die Musik für ein paar Sekunden fast aus: dann versteht er „Stopp“, „Musik aus“ oder „leiser“ auch ohne „Momo“. Kommt kein Befehl, wartet er jedes Mal doppelt so lange bis zum nächsten Mal. Aus: Musik bleibt, wie sie ist.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-blick_lausch"><span>an</span></label></div>
 <div class="z"><div class="l">Zuschauen und verstehen, was passiert<small>Ist jemand vor Momo oder läuft ein Bildschirm, sieht er sich etwa alle anderthalb Minuten das Kamerabild an (Fernseher: alle drei Minuten): was passiert, worum es geht, welche Stimmung herrscht. Er zeigt das passende Gefühl, weiß im Gespräch, wovon die Rede ist, und merkt sich, was länger andauert, zusammen mit den Menschen, die er kennt. Wen er nicht kennt, beschreibt und speichert er nicht. Das Bild bleibt auf dem Roboter. Aus: er sieht nur hin, wenn er gefragt wird.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-zuschauen"><span>an</span></label></div>
 <div class="z"><div class="l">Sagen, wenn ihm warm wird oder er nichts mehr sieht<small>Wird der Rechner heißer als 75 °C, zeigt Momo das Gesicht „schwitzt“ und sagt es (höchstens alle zehn Minuten). Wird das Kamerabild plötzlich schwarz, etwa durch eine Hand vor der Kamera, kneift er die Augen zu und sagt „Ich seh nichts mehr“. Wird es langsam dunkel, sagt er nichts. Gespeichert wird dabei nichts.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-koerper_melden"><span>an</span></label></div>
 <div class="z"><div class="l">Ins Wort fallen lassen<small>Ruft jemand „Momo“ oder redet jemand dazwischen, während Momo spricht, hört er auf, hört zu und geht darauf ein. Momo schaltet das selbst ein, sobald er in 20 Antworten geprüft hat, dass ihn seine eigene Stimme nicht auslöst; bei Fehlalarmen schaltet er es wieder ab und misst neu. Aus: Er redet immer zu Ende.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-unterbrechen"><span>an</span></label></div>
 <div class="z"><div class="l">Vertrautheit wächst<small>Je Mensch, den Momo kennt, zählt er die Tage mit Gesprächen und hält fest, was sie zusammen gemacht haben (Unterricht, Spiele, Kochen, ein vorgestelltes Tier). Daraus wird sein Ton vertrauter (neu, bekannt, vertraut, eng), und höchstens einmal am Tag erinnert er bei der Begrüßung an etwas Gemeinsames. Liegt nur auf dem Roboter; nicht im Gäste- und Vorführ-Modus; „Momo, vergiss mich“ löscht es.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-vertrautheit"><span>an</span></label></div>
 <div class="z"><div class="l">Nicken und Daumen als Antwort<small>Fragt Momo „Darf ich mir dich merken?“ oder vor dem Löschen „Wirklich?“, gilt Nicken oder Daumen hoch als Ja, Kopfschütteln oder Daumen runter als Nein. Nur wenn der Mensch nah vor ihm steht und erst nachdem Momo ausgesprochen hat. Den Daumen sieht das Seh-Modell auf dem Jetson; das Bild verlässt den Roboter dafür nicht. Ein gesprochenes Nein gilt immer.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-gesten"><span>an</span></label></div>
 <div class="z"><div class="l">Vorführ-Modus<small>Für Vorführungen vor Gästen: Momo speichert nichts (kein Gedächtnis, keine Gesichter, keine Stimmen), sagt nichts aus seinem Gedächtnis, denkt nur mit dem Rechner im Rucksack und spielt keine Musik über yt-dlp (Radio bleibt). Im Dashboard sind Adressen, WLAN-Name, Gerätenamen, Ort und Textfelder verdeckt; die Adresszeile des Browsers nicht, dafür Vollbild benutzen. „Momo, stell dich vor“ spricht den Text aus momo_vorfuehrung.md. Auch per Satz: „Momo, Vorführ-Modus“. Beenden per Satz geht nur, wenn Momo dabei einen Menschen sieht, den er kennt, sonst hier. Bleibt über den Neustart an.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-vorfuehr"><span>an</span></label></div>
 <div class="z"><div class="l">Wer spricht: Lippen und Richtung<small>Zusätzlich zur Stimme achtet Momo darauf, ob der Mensch im Bild beim Satz die Lippen bewegt hat und aus welcher Richtung der Satz kam (Versatz der zwei Mikrofone). Beides nutzt er erst, wenn es sich an Sätzen mit erkannter Stimme bewährt hat (steht dann im Protokoll: „Wer spricht: …“). Spricht ein Beleg dagegen, rechnet er den Satz dem Menschen im Bild nicht zu. Gespeichert werden nur zwei Eich-Zahlen, kein Bild und kein Ton.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-wer_spricht"><span>an</span></label></div>
 <div class="z"><div class="l">Unterricht<small>„Momo, bring mir Spanisch bei“, „Lass uns rechnen üben“, „Übe mit mir Lesen“: Momo unterrichtet Englisch, Spanisch, Vietnamesisch, Deutsch, Rechnen und Lesen. Er fragt nach dem Niveau, spricht die Fremdsprache für Anfänger langsamer und merkt sich je Mensch Niveau, Tempo und gelernte Wörter (nur für Menschen, die er kennt; nicht im Gäste-Modus). Ende: „Genug gelernt“.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-unterricht"><span>an</span></label></div>
 <div class="z"><div class="l">Geräusche lernen und wiedererkennen<small>Läuft ein gleichmäßiges Geräusch (Staubsauger, Dunstabzug), das Momo nicht kennt, und ist jemand da, fragt er einmal, was das ist, und merkt es sich unter diesem Namen; später erkennt er es wieder. Gespeichert wird je Geräusch nur ein Klangbild aus 32 Zahlen, kein Ton und keine Sprache; es bleibt auf dem Roboter. Auch: „Momo, merk dir das Geräusch“ und „Momo, was hörst du?“.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-geraeusche"><span>an</span></label></div>
 <div class="z"><div class="l">Öffentliche Adresse abfragen<small>Öffentliche Adresse, Anbieter und ungefährer Ort für die Statistik (Reiter Internet) und den Standort. Dafür fragt Momo ipinfo.io; der Dienst sieht dabei nur Momos öffentliche Adresse. Aus: keine Abfrage.</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-netz_auskunft"><span>an</span></label></div>
 <div class="z"><div class="l">Fernsehen und Videos merken<small>Wichtiges aus mitgehörten Sendungen ins Gedächtnis schreiben. Ab Werk an, aber nur sehr klar Verstandenes, als Thema statt Wortlaut und als „aus dem Fernsehen“ markiert (20.11.2026; vom 16.11. bis 20.11. aus, weil er sich Verhörtes merkte). Aus: Er schaut und hört weiter mit und reagiert mit dem Gesicht, speichert aber nichts. Gemerktes zurücknehmen: „Momo, vergiss alles aus dem Fernsehen“ (getippt).</small></div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="w-tv_merken"><span>an</span></label></div>
 <div class="z"><label for="w-musik_quelle">Musik nach Titel suchen bei<small>Radio und eigene Dateien gehen immer. Für Vorführungen „aus“ oder „nur freie Musik“.</small></label>
  <select id="w-musik_quelle"><option value="soundcloud,youtube">SoundCloud, dann YouTube</option><option value="soundcloud">nur SoundCloud</option><option value="youtube">nur YouTube</option><option value="soundcloud,youtube,archiv">SoundCloud, YouTube, dann freie Musik (Internet Archive)</option><option value="archiv">nur freie Musik (Internet Archive, Creative Commons, ohne yt-dlp)</option><option value="aus">aus</option></select></div>
 <div class="z"><label for="w-stimm_db">Lautstärke der Stimme<small>dB gegenüber dem Stand bis 21.11.2026: 0 = so laut wie bisher (leicht übersteuert), −5 = ab Werk, −15 = sehr leise. Gilt sofort.</small></label><input type="number" id="w-stimm_db" min="-15" max="0" step="1"></div>
 <div class="z"><label for="w-musik_pegel">Lautstärke der Musik<small>gegenüber Momos Stimme, 0,05 bis 1</small></label><input type="number" id="w-musik_pegel" min="0.05" max="1" step="0.05"></div>
 <div class="z"><label for="w-rueckenmark">Adresse des Rückenmarks<small>Raspberry Pi mit <code>vital.py --dienst 8081</code>, für die Vitalwerte.</small></label><input type="text" id="w-rueckenmark" placeholder="http://100.x.y.z:8081" spellcheck="false"></div>
 <div class="knoepfe"><button id="w-s" class="haupt">Speichern</button><button id="neu">Momo neu starten</button><span class="meld" id="w-m"></span></div>
 <p class="hinweis">Änderungen am Verhalten gelten nach dem Neustart (rund zwei Minuten, bis er wieder zuhört).</p>
</details>
<details class="karte klapp" id="k-sicherung"><summary><h2>Sicherung</h2><small id="kz-sicherung"></small></summary>
 <p class="hinweis" style="margin-top:0">Sichert alles, was Momo gelernt hat: Gedächtnis mit Gesichtern und Stimmen, Orte, Einstellungen, Listen. Die Sicherung liegt auf dem Jetson (<span id="si-ordner">–</span>); Momo legt außerdem jeden Tag eine an und behält die neuesten <span id="si-behalten">–</span>. Zurückspielen geht nur am Jetson: <code>python3 ~/inbetriebnahme/sicherung.py --zurueck &lt;Datei&gt;</code>.</p>
 <div id="si-liste" class="hinweis">–</div>
 <div class="knoepfe"><button id="si-jetzt" class="haupt">Jetzt sichern</button><span class="meld" id="si-m"></span></div>
</details>
<details class="karte klapp" id="k-netz"><summary><h2>Netz</h2><small id="kz-netz"></small></summary>
 <div class="hinweis" style="margin-top:0" id="netz-jetzt">–</div>
 <div class="knoepfe"><button id="wl-suchen">WLAN-Netze suchen</button><span class="meld" id="wl-m"></span></div>
 <div class="liste" id="wl" hidden></div>
 <div id="wl-box" hidden><div class="z"><label for="wl-pw">Passwort für <b id="wl-name"></b></label><input type="password" id="wl-pw" autocomplete="off"></div>
  <div class="knoepfe"><button id="wl-ok" class="haupt">Verbinden</button></div>
  <p class="hinweis">Achtung: Wechselt Momo das Netz, kann diese Seite kurz weg sein. Über Tailscale ist er wieder da, sobald das neue Netz Internet hat.</p></div>
</details>
<details class="karte klapp" id="k-bt"><summary><h2>Xbox-Controller</h2><small id="kz-bt"></small></summary>
 <p class="hinweis" style="margin-top:0">Koppeln, Belegung und was welche Taste tut, stehen auf der Seite <a href="/controller">Controller</a>.</p>
</details>
<details class="karte klapp" id="k-https"><summary><h2>Sichere Adresse und Spracheingabe am Handy</h2><small id="kz-https"></small></summary>
 <div class="hinweis" style="margin-top:0" id="https-jetzt">–</div>
 <p class="hinweis">Mit der sicheren Adresse (https) kannst du Momo am Handy über das Mikrofon-Symbol auf der Seite Live ansprechen. Die Aufnahme geht nur an Momo und wird dort verstanden.</p>
 <p class="hinweis">Einschalten, einmalig: 1. In der Tailscale-Verwaltung unter DNS „HTTPS Certificates“ einschalten (das kannst nur du). 2. Am Mac <code>./momo_update.sh --voll</code> ausführen. Danach steht die Adresse hier.</p>
</details>
<details class="karte klapp" id="k-erweitert"><summary><h2>Erweitert</h2><small>Datenschutz: Gedächtnis löschen</small></summary>
 <h3 style="font-size:14px;margin:4px 0 0">Gedächtnis restlos löschen (DSGVO)</h3>
 <p class="hinweis">Löscht alles, was Momo gelernt hat: Menschen, Namen, Gesichter, Stimmen, Beziehungen, Orte und Zuhause, Erinnerungen, Gewohnheiten, Lernstände, alle Sicherungen auf dem Jetson und das Systemprotokoll. Jede Datei wird vorher mit Zufallsdaten überschrieben (NIST SP 800-88, Stufe „Clear“). Es bleiben Anmeldung, Zugänge (Sprachmodelle, Mail, Kalender), die übrigen Einstellungen und die Modelle. Danach startet Momo neu und kennt niemanden mehr. Das lässt sich nicht rückgängig machen.</p>
 <p class="hinweis">Nicht auf dem Roboter und darum nicht erfasst: Sicherungen, die schon auf einen anderen Rechner geholt wurden (z. B. mit <code>momo_sicherung_holen.sh</code>), und der Ordner <code>privat/</code> neben dem Programm auf dem Rechner, von dem aus du Momo aktualisierst. Die musst du dort selbst löschen.</p>
 <div class="z"><div class="l">1. Bestätigen</div><label class="schalter" style="padding-top:5px"><input type="checkbox" id="lo-haken"><span>Ich will Momos komplettes Gedächtnis restlos löschen.</span></label></div>
 <div class="knoepfe"><button id="lo-knopf" class="rot" disabled>2. Gedächtnis löschen …</button></div>
 <div id="lo-box" hidden><div class="z"><label for="lo-wort">3. Zum Löschen <b>LÖSCHEN</b> oder <b>ERASE</b> eintippen</label><input type="text" id="lo-wort" autocomplete="off" spellcheck="false" autocapitalize="characters"></div>
  <div class="knoepfe"><button id="lo-los" class="rot" disabled>Endgültig löschen und neu starten</button></div></div>
 <div class="meld" id="lo-m"></div>
 <p class="hinweis" id="lo-zuletzt"></p>
</details>
</main>
<script src="/web/qrcode.js"></script>
<script>
const $=i=>document.getElementById(i);
function meld(i,t,ok){const m=$(i);m.textContent=t;m.className='meld '+(ok?'ok':'fehler');if(ok)setTimeout(()=>{if(m.textContent===t)m.textContent='';},4000);}
function post(aktion,daten){return fetch('/einstellungen/'+aktion,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(daten||{})}).then(r=>{if(r.status===401){location.href='/anmelden';throw 0;}return r.json();});}
function el(t,k,x){const d=document.createElement(t);if(k)d.className=k;if(x!=null)d.textContent=x;return d;}
let D=null;
function sichZeigen(d){const s=d.sicherung||{liste:[]},L=$('si-liste');$('si-ordner').textContent=s.ordner||'–';$('si-behalten').textContent=s.behalten||'–';L.textContent='';
 if(!s.liste.length){L.textContent='Noch keine Sicherung.';}else s.liste.forEach(x=>{const z=document.createElement('div');z.textContent=x.zeit+' · '+x.mb.toFixed(2).replace('.',',')+' MB · '+x.name;L.appendChild(z);});
 const k=$('kz-sicherung');if(k)k.textContent=s.liste.length?'zuletzt '+s.liste[0].zeit:'noch keine';}
function zeigen(d){D=d;try{kurzZeilen(d);kontenZeigen(d);}catch(e){}try{sichZeigen(d);}catch(e){}$('prog').textContent=d.stand.programm;$('seit').textContent=d.stand.seit;$('verb').textContent=d.https?'HTTPS':'HTTP im Tailnet';
 if(document.activeElement!==$('name'))$('name').value=d.konto.name;$('gt').textContent=d.konto.geraet_tage;$('st').textContent=d.konto.sitzung_tage;
 $('sz').textContent='Gerade '+d.konto.sitzungen+' Sitzung(en), '+d.konto.geraete+' bekannte(s) Gerät(e).';
 const an=d.konto.zwei_faktor;$('zf-marke').textContent=an?'an':'aus';$('zf-marke').className='marke '+(an?'an':'aus');$('zf-neu').textContent=an?'Neuen Schlüssel einrichten':'Einrichten';$('zf-aus').hidden=!an;
 if(d.hf)$('hf-stand').textContent=d.hf.gesetzt?('Token hinterlegt'+(d.hf.ende?' (endet auf …'+d.hf.ende+')':'')):'kein Token hinterlegt';
 const gl=$('gl');gl.textContent='';if(!d.gehirne.length)gl.appendChild(el('div','', 'Noch kein Zugang eingerichtet.'));
 d.gehirne.forEach(g=>{const z=el('div'),n=el('span','n');n.appendChild(el('b','',g.name));n.appendChild(el('small','','  '+g.modell+' · '+g.url+' · Token '+(g.token?(g.token_ende?'endet auf …'+g.token_ende:'gesetzt'):'leer')));z.appendChild(n);
  z.appendChild(el('span','marke '+(g.eigen?'an':'aus'),g.eigen?'eigener Server':'fremd'));
  const t=el('button','','Testen');t.onclick=()=>{t.disabled=true;meld('g-m','Teste '+g.name+' …',true);post('gehirn_test',{name:g.name}).then(r=>{t.disabled=false;meld('g-m',r.ok?g.name+': „'+r.antwort+'“ in '+String(r.sekunden).replace('.',',')+' s · '+r.modelle.length+' Modelle':g.name+': '+r.fehler,r.ok);});};z.appendChild(t);
  const b=el('button','','Bearbeiten');b.onclick=()=>{$('g-name').value=g.name;$('g-url').value=g.url;$('g-modell').value=g.modell;$('g-eigen').checked=g.eigen;anbieterZeigen();$('g-token').value='';$('g-token').type='password';$('g-zeig').textContent='Anzeigen';$('g-zeig').setAttribute('aria-pressed','false');$('g-token').placeholder=g.token?'gespeichert'+(g.token_ende?' (endet auf …'+g.token_ende+')':''):'';$('g-wahl').textContent='';$('g-url').focus();};z.appendChild(b);
  const w=el('button','rot','Entfernen');w.onclick=()=>{if(confirm('Zugang '+g.name+' entfernen?'))post('gehirn_weg',{name:g.name}).then(r=>{meld('g-m',r.fehler||'Entfernt. Gilt nach dem Neustart.',!r.fehler);laden();});};z.appendChild(w);gl.appendChild(z);});
 for(const k in d.werte){const f=$('w-'+k);if(!f||document.activeElement===f)continue;if(f.type==='checkbox')f.checked=!!d.werte[k];else f.value=d.werte[k];}
 const n=d.netz||{},w=n.wlan,ips=(n.schnittstellen||[]).filter(x=>x.ip&&x.ip!=='–').map(x=>x.art+' '+x.ip).join(' · ');
 $('netz-jetzt').textContent=(w&&w.ssid?'Verbunden mit „'+w.ssid+'“'+(w.signal_dbm!=null?' ('+w.signal_dbm+' dBm)':''):'Kein WLAN verbunden')+(ips?' · '+ips:'');}
/* Klappkarten: zu Beginn geschlossen; was offen war, merkt sich der Browser (nur Bequemlichkeit) */
document.querySelectorAll('details.klapp').forEach(k=>{try{if(localStorage.getItem('momo_'+k.id)==='1')k.open=true;}catch(e){}
 k.addEventListener('toggle',()=>{try{localStorage.setItem('momo_'+k.id,k.open?'1':'0');}catch(e){}});});
if(location.hash&&document.querySelector('details'+location.hash))document.querySelector('details'+location.hash).open=true;
function kurzZeilen(d){const s=(i,t)=>{const e=$('kz-'+i);if(e)e.textContent=t;},w=d.werte||{},wl=(d.netz||{}).wlan;
 s('konto',d.konto.name+' · zweiter Faktor '+(d.konto.zwei_faktor?'an':'aus')+' · '+d.konto.sitzungen+' Sitzung(en)');
 s('gehirn',d.gehirne.length?d.gehirne.map(g=>g.name+' ('+g.modell+(g.eigen?', eigener Server':'')+')').join(' · '):'kein Zugang eingerichtet');
 s('konten',(d.konten||[]).length?d.konten.map(k=>k.name+' ('+k.art_name+')').join(' · '):'kein Konto hinterlegt');
 s('verhalten','Standort '+(w.standort||'–')+(w.zuhause&&w.standort&&w.zuhause.toLowerCase()===w.standort.toLowerCase()?' (zuhause)':w.zuhause?' (unterwegs, Zuhause '+w.zuhause+')':'')+' · großes Gehirn '+({alles:'immer',lernen:'nur merken',aus:'aus'}[w.fern_modus]||w.fern_modus)+' · Musik '+(w.musik_quelle==='aus'?'nur Radio und eigene Dateien':w.musik_quelle));
 s('netz',wl&&wl.ssid?'WLAN '+wl.ssid+(wl.signal_dbm!=null?' ('+wl.signal_dbm+' dBm)':''):'kein WLAN');
 s('bt',(d.controller&&d.controller.verbunden)?'verbunden: '+d.controller.verbunden:'kein Controller verbunden');
 s('https',d.https?'diese Seite läuft über https':(d.https_adresse?'eingerichtet: '+d.https_adresse:'noch nicht eingeschaltet'));}
const K_ART={imap:['','993','Server','imap.example.de','Für die meisten Anbieter: Servername, Port 993, Mail-Adresse und Passwort.'],
 caldav:['','443','Kalender-Adresse','https://cloud.example.de/remote.php/dav','Nextcloud und andere: die CalDAV-Adresse des Kontos, Benutzer und (App-)Passwort.'],
 google:['imap.gmail.com','993','Server','imap.gmail.com','Google nimmt hier nur ein App-Passwort (Google-Konto → Sicherheit → App-Passwörter), nicht das normale. Der Google-Kalender braucht eine bei Google angemeldete Anwendung; das kommt mit der Kalender-Funktion.'],
 outlook:['outlook.office365.com','993','Server','outlook.office365.com','Microsoft lehnt die Anmeldung nur mit Passwort für Outlook.com ab und verlangt eine bei Microsoft angemeldete Anwendung. „Testen“ zeigt, was der Server antwortet.']};
function kArt(fuellen){const a=K_ART[$('k-art').value];$('k-art-h').textContent=a[4];$('k-server-l').firstChild.textContent=a[2];$('k-server').placeholder=a[3];$('k-port').placeholder=a[1];$('k-port').hidden=$('k-art').value==='caldav';
 if(fuellen){$('k-server').value=a[0];$('k-port').value=a[0]?a[1]:'';}}
$('k-art').addEventListener('change',()=>kArt(true));kArt(false);
function kontenZeigen(d){const kl=$('kl');kl.textContent='';(d.konten||[]).forEach(k=>{const z=el('div'),n=el('span','n');n.appendChild(el('b','',k.name));n.appendChild(el('small','','  '+k.art_name+' · '+k.server+' · '+k.benutzer+' · Passwort '+(k.passwort?'gesetzt':'fehlt')));z.appendChild(n);
  const t=el('button','','Testen');t.onclick=()=>{t.disabled=true;meld('k-m','Teste '+k.name+' …',true);post('konto_test',{name:k.name}).then(r=>{t.disabled=false;meld('k-m',r.ok?k.name+': Anmeldung klappt ('+String(r.sekunden).replace('.',',')+' s).':k.name+': '+r.fehler,!!r.ok);}).catch(()=>{t.disabled=false;});};z.appendChild(t);
  const b=el('button','','Bearbeiten');b.onclick=()=>{$('k-name').value=k.name;$('k-art').value=k.art;kArt(false);$('k-server').value=k.server;$('k-port').value=k.port;$('k-benutzer').value=k.benutzer;$('k-passwort').value='';$('k-name').focus();};z.appendChild(b);
  const w=el('button','rot','Entfernen');w.onclick=()=>{if(w.dataset.sicher!=='1'){w.dataset.sicher='1';w.textContent='Wirklich entfernen?';setTimeout(()=>{w.dataset.sicher='';w.textContent='Entfernen';},4000);return;}
   post('konto_weg',{name:k.name}).then(r=>{meld('k-m',r.fehler||'Entfernt.',!r.fehler);laden();});};z.appendChild(w);kl.appendChild(z);});}
$('k-s').onclick=()=>post('konto',{name:$('k-name').value,art:$('k-art').value,server:$('k-server').value,port:$('k-port').value,benutzer:$('k-benutzer').value,passwort:$('k-passwort').value}).then(r=>{meld('k-m',r.fehler||'Gespeichert. Mit „Testen“ prüfst du die Anmeldung.',!r.fehler);if(!r.fehler){$('k-passwort').value='';laden();}});
function laden(){return fetch('/einstellungen.json').then(r=>{if(r.status===401){location.href='/anmelden';throw 0;}return r.json();}).then(zeigen).catch(()=>{});}
$('name-s').onclick=()=>post('name',{name:$('name').value}).then(r=>{meld('name-m',r.fehler||'Gespeichert. Ab der nächsten Anmeldung.',!r.fehler);laden();});
$('zf-neu').onclick=()=>post('2fa_neu').then(r=>{$('zf-box').hidden=false;$('zf-aus-box').hidden=true;$('zf-geheim').textContent=r.geheim.replace(/(.{4})/g,'$1 ').trim();const b=$('qr-bild');b.textContent='';
 try{const q=qrcode(0,'M');q.addData(r.adresse);q.make();b.innerHTML=q.createSvgTag({cellSize:4,margin:0,scalable:true});}catch(e){b.textContent='(QR-Code nicht verfügbar, bitte den Schlüssel eintippen)';}$('zf-code').value='';$('zf-code').focus();});
$('zf-an').onclick=()=>post('2fa_an',{code:$('zf-code').value}).then(r=>{meld('zf-m',r.fehler||'Zweiter Faktor ist an. Bei der nächsten Anmeldung fragt Momo einmal nach dem Code.',!r.fehler);if(!r.fehler){$('zf-box').hidden=true;laden();}});
$('zf-aus').onclick=()=>{$('zf-aus-box').hidden=false;$('zf-box').hidden=true;$('zf-aus-code').focus();};
$('zf-aus-ok').onclick=()=>post('2fa_aus',{code:$('zf-aus-code').value}).then(r=>{meld('zf-m',r.fehler||'Zweiter Faktor ist aus.',!r.fehler);if(!r.fehler){$('zf-aus-box').hidden=true;laden();}});
$('abm').onclick=()=>post('abmelden_andere').then(r=>{meld('abm-m','Erledigt. Nur diese Sitzung ist noch angemeldet.',true);laden();});
$('g-s').onclick=()=>post('gehirn',{name:$('g-name').value,url:$('g-url').value,modell:$('g-modell').value,token:$('g-token').value,eigen:$('g-eigen').checked}).then(r=>{meld('g-m',r.fehler||'Gespeichert. Gilt nach dem Neustart.',!r.fehler);if(!r.fehler){$('g-token').value='';laden();}});
$('hf-s').onclick=()=>{const f=$('hf-token');if(!f.value.trim()){meld('hf-m','Erst den Token einfügen.',false);return;}post('hf_token',{token:f.value.trim()}).then(r=>{meld('hf-m',r.fehler||'Gespeichert. Gilt sofort.',!r.fehler);if(!r.fehler)f.value='';laden();});};
$('hf-weg').onclick=()=>{const k=$('hf-weg');if(k.dataset.sicher!=='1'){k.dataset.sicher='1';k.textContent='Wirklich entfernen?';setTimeout(()=>{k.dataset.sicher='';k.textContent='Entfernen';},4000);return;}
 k.dataset.sicher='';k.textContent='Entfernen';post('hf_token',{token:''}).then(r=>{meld('hf-m',r.fehler||'Entfernt.',!r.fehler);laden();});};
$('g-zeig').onclick=()=>{const f=$('g-token'),k=$('g-zeig'),an=f.type==='password';
 const um=()=>{f.type=an?'text':'password';k.textContent=an?'Verbergen':'Anzeigen';k.setAttribute('aria-pressed',an?'true':'false');};
 if(an&&!f.value&&$('g-name').value.trim())post('gehirn_token',{name:$('g-name').value.trim().toLowerCase()}).then(r=>{if(r.token)f.value=r.token;else meld('g-m',r.fehler||'Für diesen Zugang ist kein Token gespeichert.',false);um();});else um();};
let MODELLE=[];
function modellwahl(liste){if(liste)MODELLE=liste;const w=$('g-wahl'),t=$('g-modell').value.trim().toLowerCase();w.textContent='';
 const genau=MODELLE.some(m=>m.toLowerCase()===t),pass=MODELLE.filter(m=>!t||genau||m.toLowerCase().includes(t));
 pass.slice(0,60).forEach(m=>{const k=el('button','',m);k.type='button';k.setAttribute('aria-pressed',m===$('g-modell').value?'true':'false');
 k.onclick=()=>{$('g-modell').value=m;[...w.children].forEach(x=>x.setAttribute('aria-pressed',x===k?'true':'false'));};w.appendChild(k);});
 if(pass.length>60)w.appendChild(el('small','','… und '+(pass.length-60)+' weitere. Einen Teil des Namens eintippen.'));}
function anbieterZeigen(){const u=$('g-url').value.trim().replace(/\/+$/,'').replace(/\/v1$/,''),a=$('g-anb');a.value=[...a.options].some(o=>o.value===u)?u:'';$('g-eigen').disabled=!!a.value;if(a.value)$('g-eigen').checked=false;}
$('g-modell').oninput=()=>modellwahl();
$('g-url').oninput=()=>{MODELLE=[];modellwahl();anbieterZeigen();};
$('g-anb').onchange=()=>{const a=$('g-anb');$('g-url').value=a.value;$('g-modell').value='';MODELLE=[];modellwahl();anbieterZeigen();
 if(a.value&&!$('g-name').value.trim())$('g-name').value={'https://api.anthropic.com':'claude','https://api.openai.com':'openai','https://openrouter.ai/api':'openrouter'}[a.value]||'ionos';$('g-token').focus();};
$('g-holen').onclick=()=>{meld('g-m','Frage '+($('g-url').value||'die Adresse')+' …',true);post('gehirn_modelle',{url:$('g-url').value,token:$('g-token').value,name:$('g-name').value.trim().toLowerCase()}).then(r=>{
 meld('g-m',r.fehler||r.modelle.length+' Modelle gefunden. Eines anklicken.',!r.fehler);modellwahl(r.modelle||[]);});};
$('w-s').onclick=()=>{const w={};for(const k in D.werte){const f=$('w-'+k);if(f)w[k]=f.type==='checkbox'?f.checked:f.type==='number'?parseFloat(f.value):f.value;}post('werte',w).then(r=>{meld('w-m',r.fehler||'Gespeichert. Gilt nach dem Neustart.',!r.fehler);laden();
  if(!r.fehler&&w.standort)post('ort_pruefen',{ort:w.standort}).then(o=>meld('w-m',o.fehler?'Gespeichert. '+o.fehler:'Gespeichert, gilt nach dem Neustart. Standort gefunden: '+o.ort,!o.fehler));});};
const loWort=()=>['LÖSCHEN','ERASE'].includes($('lo-wort').value.trim().normalize('NFC'));
$('lo-haken').onchange=()=>{const an=$('lo-haken').checked;$('lo-knopf').disabled=!an;if(!an){$('lo-box').hidden=true;$('lo-wort').value='';$('lo-los').disabled=true;}};
$('lo-knopf').onclick=()=>{if(!$('lo-haken').checked)return;$('lo-box').hidden=false;$('lo-wort').focus();};
$('lo-wort').oninput=()=>{$('lo-los').disabled=!($('lo-haken').checked&&loWort());};
$('lo-los').onclick=()=>{if(!($('lo-haken').checked&&loWort()))return;$('lo-los').disabled=true;post('gedaechtnis_loeschen',{bestaetigt:true,wort:$('lo-wort').value.trim()}).then(r=>{
 if(r.fehler){meld('lo-m',r.fehler,false);$('lo-los').disabled=false;return;}$('lo-haken').checked=false;$('lo-knopf').disabled=true;$('lo-box').hidden=true;$('lo-wort').value='';
 meld('lo-m','Momo startet neu und löscht dabei sein Gedächtnis. Das dauert rund zwei Minuten.',true);});};
$('si-jetzt').onclick=()=>{meld('si-m','Sichere …',true);post('sichern').then(r=>{meld('si-m',r.fehler||('Gesichert: '+r.name+' ('+String(r.mb).replace('.',',')+' MB)'),!r.fehler);laden();});};
$('neu').onclick=()=>{if(!confirm('Momo jetzt neu starten? Er ist rund zwei Minuten nicht ansprechbar.'))return;post('neustart').then(()=>{meld('w-m','Momo startet neu …',true);let n=0;const t=setInterval(()=>{fetch('/einstellungen.json').then(r=>{if(r.ok&&++n>2){clearInterval(t);meld('w-m','Momo ist wieder da.',true);laden();}}).catch(()=>{n=0;});},3000);});};
$('wl-suchen').onclick=()=>{meld('wl-m','Suche …',true);post('wlan_liste').then(r=>{const L=$('wl');L.hidden=false;L.textContent='';meld('wl-m',r.fehler||r.netze.length+' Netze gefunden.',!r.fehler);
 r.netze.forEach(n=>{const z=el('div'),s=el('span','n');s.appendChild(el('b','',n.ssid));s.appendChild(el('small','','  '+n.signal+' % · '+n.schutz));z.appendChild(s);
  if(n.verbunden)z.appendChild(el('span','marke an','verbunden'));else{const b=el('button','','Verbinden');b.onclick=()=>{$('wl-box').hidden=false;$('wl-name').textContent=n.ssid;$('wl-pw').value='';$('wl-pw').focus();};z.appendChild(b);}L.appendChild(z);});});};
$('wl-ok').onclick=()=>{meld('wl-m','Verbinde mit '+$('wl-name').textContent+' …',true);post('wlan_verbinden',{ssid:$('wl-name').textContent,passwort:$('wl-pw').value}).then(r=>{meld('wl-m',r.fehler||'Verbunden.',!r.fehler);$('wl-pw').value='';if(!r.fehler){$('wl-box').hidden=true;laden();}}).catch(()=>meld('wl-m','Keine Antwort – Momo hat vermutlich gerade das Netz gewechselt.',false));};
const _zeigen=zeigen;zeigen=function(d){_zeigen(d);$('https-jetzt').textContent=d.https?'Diese Seite läuft über die sichere Adresse. Die Spracheingabe am Handy geht.':(d.https_adresse?'Die sichere Adresse ist eingerichtet: '+d.https_adresse+' – öffne Momo darüber, dann geht die Spracheingabe.':'Gerade läuft die Seite ohne https (die Strecke ist trotzdem über Tailscale verschlüsselt). Der Browser gibt das Mikrofon so nicht frei.');};
const _zeigen2=zeigen;zeigen=function(d){_zeigen2(d);const l=d.loeschen||{},z=l.zuletzt;$('lo-zuletzt').textContent=l.wartet?'Löschen ist angefordert und läuft beim Neustart.':(z?'Zuletzt gelöscht: '+z.geloescht+' ('+z.dateien+' Dateien überschrieben'+(z.systemprotokoll?', Systemprotokoll geleert':', Systemprotokoll nicht geleert: einmal momo_update.sh --voll')+').':'');};
laden();setInterval(laden,4000);
</script></body></html>""".encode()


def _loesch_stand():
    try:
        import loeschen
        return loeschen.stand()
    except Exception:
        return {}


def daten(handler=None):
    import anmeldung
    try:
        import vital
        netz = (vital.STAND.get("netz") or {})
    except Exception:
        netz = {}
    try:
        import controller
        ctl = controller.stand()
    except Exception:
        ctl = {}
    try:
        import sicherung
        sich = {"liste": [{k: x[k] for k in ("name", "mb", "zeit")} for x in sicherung.liste()[:8]], "ordner": sicherung.ordner() or "", "behalten": sicherung.BEHALTEN}
    except Exception:
        sich = {"liste": [], "ordner": "", "behalten": 0}
    return {"konto": anmeldung.konto(), "werte": laden(), "gehirne": gehirne(), "hf": hf_stand(), "konten": konten(), "netz": netz, "stand": stand(), "controller": ctl, "sicherung": sich, "loeschen": _loesch_stand(),
            "https": bool(handler is not None and handler.headers.get("X-Forwarded-Proto", "") == "https"), "https_adresse": https_adresse()}


def aktion(name, d, handler=None):
    """POST /einstellungen/<name>. → Antwort als dict (immer mit "fehler": Text oder "")."""
    import anmeldung
    d = d if isinstance(d, dict) else {}
    if name == "werte": return {"fehler": setzen(d)}
    if name == "name": return {"fehler": anmeldung.name_setzen(d.get("name"))}
    if name == "2fa_neu":
        g, adresse = anmeldung.totp_neu(); return {"fehler": "", "geheim": g, "adresse": adresse}
    if name == "2fa_an": return {"fehler": anmeldung.totp_an(str(d.get("code", "")))}
    if name == "2fa_aus": return {"fehler": anmeldung.totp_aus(str(d.get("code", "")))}
    if name == "abmelden_andere":
        anmeldung.andere_abmelden(handler); return {"fehler": ""}
    if name == "gehirn": return {"fehler": gehirn_speichern(d.get("name"), d.get("url"), d.get("modell"), d.get("token"), bool(d.get("eigen")))}
    if name == "gehirn_weg": return {"fehler": gehirn_weg(d.get("name"))}
    if name == "gehirn_test": return gehirn_test(d.get("name"))
    if name == "gehirn_modelle": return gehirn_modelle(d.get("url"), d.get("token"), d.get("name"))
    if name == "gehirn_token": return gehirn_token(d.get("name"))
    if name == "hf_token": return {"fehler": hf_speichern(d.get("token"))}
    if name == "konto": return {"fehler": konto_speichern(d.get("name"), d.get("art"), d.get("server"), d.get("port"), d.get("benutzer"), d.get("passwort"))}
    if name == "konto_weg": return {"fehler": konto_weg(d.get("name"))}
    if name == "konto_test": return konto_test(d.get("name"))
    if name.startswith("bt_"):
        import controller
        if name == "bt_stand": return dict(controller.uebersicht(bool(d.get("alle"))), adapter=controller.adapter(), fehler="")
        if name == "bt_suchen": return dict(controller.suchen(alle=bool(d.get("alle"))), adapter=controller.adapter())
        if name == "bt_diagnose": return {"punkte": controller.diagnose(), "fehler": ""}
        f = {"bt_koppeln": controller.koppeln, "bt_verbinden": controller.verbinden, "bt_trennen": controller.trennen, "bt_vergessen": controller.vergessen}.get(name)
        return {"fehler": f(str(d.get("mac", ""))) if f else "Unbekannte Aktion."}
    if name == "ort_pruefen":                           # Standort beim Speichern nachschlagen: zeigt, welcher Ort gemeint ist
        try:
            import wetter
            o = wetter.ort(str(d.get("ort", "")))
        except Exception: o = None
        return {"fehler": "" if o else "Den Ort habe ich nicht gefunden (oder Momo hat gerade kein Internet).", "ort": (o or {}).get("voll") or (o or {}).get("name", "")}
    if name == "wlan_liste": return wlan_liste()
    if name == "wlan_verbinden": return {"fehler": wlan_verbinden(d.get("ssid"), d.get("passwort"))}
    if name == "sichern":                               # Sicherung des Gelernten auf dem Jetson anlegen (sicherung.py)
        try:
            import sicherung
            return sicherung.sichern("Dashboard")
        except Exception as e:
            return {"fehler": f"Sicherung fehlgeschlagen: {type(e).__name__}"}
    if name == "neustart":
        neustart(); return {"fehler": ""}
    if name == "gedaechtnis_loeschen":                  # Erweitert → Gedächtnis restlos löschen (loeschen.py); gelöscht wird beim Neustart
        import loeschen
        f = loeschen.auftrag(d.get("bestaetigt"), d.get("wort"))
        if not f: neustart()
        return {"fehler": f}
    return {"fehler": "Unbekannte Aktion."}
