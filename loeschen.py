"""loeschen.py – Momos komplettes Gedächtnis restlos löschen (DSGVO Art. 17), Einstellungen → Erweitert.

Ablauf: Haken setzen, Knopf drücken, LÖSCHEN oder ERASE eintippen. auftrag() legt nur einen Auftrag an und startet Momo neu.
Gelöscht wird beim nächsten Start in beim_start(), ganz oben in gespraech.py, bevor ein Baustein sein Wissen einliest; sonst
schriebe der laufende Momo Geladenes beim Beenden wieder zurück.

Gelöscht: Gedächtnis (Wissen, Gesichter, Stimmen, Orte, Alltag), alle Sicherungen auf dem Jetson, alles Gelernte in
/opt/momo/wissen (Menschen, Beziehungen, Lernstand, Routinen, Namen und Schreibweisen, zuletzt gesehen, Netzverlauf,
Statistik), gesprochene Sätze im Stimm-Zwischenspeicher, privat/ neben dem Programm, Standort und Zuhause in den Einstellungen,
dazu das Systemprotokoll (dort steht, was Momo gehört hat). Es bleiben: Anmeldung, Zugänge zu Sprachmodellen, Mail und
Kalender, übrige Einstellungen, Modelle, Programm.

Verfahren nach NIST SP 800-88 Rev. 1, Stufe „Clear“: jede Datei einmal mit Zufallsdaten überschreiben, auf den Datenträger
schreiben (fsync), umbenennen, löschen; danach TRIM für die freien Blöcke und das Systemprotokoll leeren. Eine SSD verteilt
Schreibzugriffe selbst um, darum ist „Clear“ auf Dateiebene das Erreichbare. „Purge“ ginge nur für den ganzen Datenträger
(Sanitize-Befehl der NVMe oder Löschen des Schlüssels einer Vollverschlüsselung). Was geschah, steht ohne Inhalte in
wissen/loeschprotokoll.json.
"""
import json, os, secrets, subprocess, time, unicodedata

WISSEN = os.environ.get("MOMO_WISSEN", "/opt/momo/wissen")
DB = os.environ.get("MOMO_DB", "/opt/momo/gedaechtnis/momo.db")
ORTE = os.environ.get("MOMO_ORTE", "/opt/momo/gedaechtnis/orte.json")
SICHERUNGEN = os.environ.get("MOMO_SICHERUNGEN", "/opt/momo/sicherungen")
STIMM_CACHE = os.environ.get("MOMO_STIMM_CACHE", "/opt/momo/stimme_cache")
PRIVAT = os.environ.get("MOMO_PRIVAT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "privat"))
AUFTRAG = os.environ.get("MOMO_LOESCHAUFTRAG", os.path.join(WISSEN, "loeschauftrag.json"))
PROTOKOLL = os.path.join(WISSEN, "loeschprotokoll.json")
WORTE = ("LÖSCHEN", "ERASE")
BLEIBT = ("anmeldung.json", "einstellungen.json", "huggingface.env", "suche.env", "aus.json", "gesicht_firmware.json",
          "ref_momo.wav", "praezision.txt", "loeschprotokoll.json", "loeschauftrag.json")
BLEIBT_ANFANG = ("llm_", "konto_")
ORT_FELDER = ("standort", "zuhause", "zuhause_adresse")
HILFE = "/usr/local/bin/momo-spuren-leeren"


def auftrag(bestaetigt, wort):
    """→ Fehlertext oder "". Prüft die drei Schritte noch einmal auf dem Server."""
    if bestaetigt is not True: return "Erst den Haken setzen."
    if unicodedata.normalize("NFC", str(wort or "").strip()) not in WORTE: return "Zum Bestätigen genau LÖSCHEN oder ERASE eintippen (Großbuchstaben)."
    try:
        os.makedirs(os.path.dirname(AUFTRAG), exist_ok=True)
        with open(AUFTRAG, "w", encoding="utf-8") as f: json.dump({"angefordert": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
    except OSError as e:
        return f"Auftrag nicht angelegt: {e.strerror or e}"
    print("  Gedächtnis: restloses Löschen angefordert, gilt beim Neustart", flush=True)
    return ""


def _ueberschreiben(pfad):
    groesse = os.path.getsize(pfad)
    with open(pfad, "r+b", buffering=0) as f:
        rest = groesse
        while rest > 0:
            n = min(rest, 1 << 20)
            f.write(secrets.token_bytes(n)); rest -= n
        f.flush(); os.fsync(f.fileno())
    neu = os.path.join(os.path.dirname(pfad), "." + secrets.token_hex(8))
    os.replace(pfad, neu)
    os.remove(neu)
    return groesse


def _datei(pfad, z):
    try:
        if os.path.islink(pfad): os.remove(pfad)
        else: z["bytes"] += _ueberschreiben(pfad)
        z["dateien"] += 1
    except OSError:
        z["fehler"] += 1
        try: os.remove(pfad)
        except OSError: pass


def _ordner(pfad, z, behalten=lambda n: False):
    if not os.path.isdir(pfad): return
    for wurzel, ordner, dateien in os.walk(pfad, topdown=False):
        for n in dateien:
            if wurzel == pfad and behalten(n): continue
            _datei(os.path.join(wurzel, n), z)
        for n in ordner:
            try: os.rmdir(os.path.join(wurzel, n))
            except OSError: pass


def _orte_leeren():
    p = os.path.join(WISSEN, "einstellungen.json")
    try:
        with open(p, encoding="utf-8") as f: d = json.load(f)
    except (OSError, ValueError):
        return
    if not isinstance(d, dict) or not any(d.get(k) for k in ORT_FELDER): return
    d.update({k: "" for k in ORT_FELDER})
    neu = p + ".neu"
    fd = os.open(neu, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False, indent=1); f.flush(); os.fsync(f.fileno())
    _ueberschreiben(p)
    os.replace(neu, p)


def _spuren():
    """Systemprotokoll leeren und TRIM, über die sudo-Regel aus dienst_einrichten.sh. → True, wenn es ging."""
    try:
        return subprocess.run(["sudo", "-n", HILFE], capture_output=True, timeout=600).returncode == 0
    except Exception:
        return False


def loeschen():
    z = {"dateien": 0, "bytes": 0, "fehler": 0}
    gedaechtnis = os.path.dirname(DB)
    _ordner(gedaechtnis, z)
    if os.path.isfile(ORTE): _datei(ORTE, z)
    _ordner(SICHERUNGEN, z)
    _ordner(STIMM_CACHE, z)
    _ordner(PRIVAT, z)
    _ordner(WISSEN, z, behalten=lambda n: n in BLEIBT or n.startswith(BLEIBT_ANFANG))
    try: _orte_leeren()
    except OSError: z["fehler"] += 1
    for p in (gedaechtnis, SICHERUNGEN, STIMM_CACHE):
        try: os.makedirs(p, mode=0o700, exist_ok=True)
        except OSError: pass
    z["systemprotokoll"] = _spuren()
    return z


def beim_start():
    """Liegt ein Auftrag, wird jetzt gelöscht. → Ergebnis oder None."""
    if not os.path.isfile(AUFTRAG): return None
    try:
        with open(AUFTRAG, encoding="utf-8") as f: a = json.load(f)
    except (OSError, ValueError):
        a = {}
    print("Gedächtnis wird restlos gelöscht (Auftrag aus den Einstellungen) …", flush=True)
    z = loeschen()
    eintrag = dict(z, angefordert=a.get("angefordert", ""), geloescht=time.strftime("%Y-%m-%d %H:%M:%S"),
                   verfahren="NIST SP 800-88 Rev. 1 Clear: einmal Zufallsdaten, fsync, umbenennen, löschen; TRIM")
    try:
        with open(PROTOKOLL, encoding="utf-8") as f: alt = json.load(f)
        alt = alt if isinstance(alt, list) else []
    except (OSError, ValueError):
        alt = []
    try:
        with open(PROTOKOLL, "w", encoding="utf-8") as f: json.dump(alt + [eintrag], f, ensure_ascii=False, indent=1)
    except OSError:
        pass
    try: os.remove(AUFTRAG)
    except OSError: pass
    print(f"Gedächtnis gelöscht: {z['dateien']} Dateien, {z['bytes'] / 1e6:.1f} MB überschrieben, {z['fehler']} Fehler, "
          f"Systemprotokoll {'geleert' if z['systemprotokoll'] else 'NICHT geleert (einmal momo_update.sh --voll)'}", flush=True)
    return eintrag


def stand():
    try:
        with open(PROTOKOLL, encoding="utf-8") as f: alt = json.load(f)
        letzt = alt[-1] if isinstance(alt, list) and alt else None
    except (OSError, ValueError):
        letzt = None
    return {"wartet": os.path.isfile(AUFTRAG), "zuletzt": letzt}
