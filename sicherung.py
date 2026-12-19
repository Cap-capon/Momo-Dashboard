#!/usr/bin/env python3
"""sicherung.py – Sicherungskopie von allem, was Momo gelernt hat.

Anlass: „Sicherheitskopien sollten machbar sein, über Dashboard triggerbar, in den Einstellungen, aber
auch auf dem Jetson selbst.“ Davor: „immer Gelerntes behalten, extrem wichtig“.

Gesichert wird in eine Datei momo_sicherung_<Datum>_<Uhrzeit>.tar.gz:
  - das Gedächtnis /opt/momo/gedaechtnis/momo.db (Wissen, Gesichter, Stimmen), als sauberer Abzug der laufenden Datenbank,
  - die Orte (orte.json),
  - der Ordner /opt/momo/wissen (Einstellungen, Zugänge, Listen, Timer, Statistik, Verlauf des Netzes).
Die Sicherungen liegen auf dem Jetson (ORDNER), nur für den Benutzer lesbar, weil Zugänge darin stehen. Es bleiben die neuesten
BEHALTEN. Einmal am Tag sichert Momo von selbst (taeglich).

Auslösen:  Dashboard → Einstellungen → Sicherung → „Jetzt sichern“
           am Jetson:  python3 ~/inbetriebnahme/sicherung.py            (sichern)
                       python3 ~/inbetriebnahme/sicherung.py --liste
                       python3 ~/inbetriebnahme/sicherung.py --zurueck <Datei>   (nur bei angehaltenem Momo: sudo systemctl stop momo)

Grenze: Die Sicherungen liegen auf demselben Datenträger wie das Gedächtnis. Gegen einen Fehlgriff oder eine kaputte Datei helfen
sie, gegen einen kaputten Datenträger nicht. Dafür muss eine Sicherung auf einen zweiten Datenträger (USB-Stick: MOMO_SICHERUNGEN).
"""
import io, json, os, shutil, sqlite3, subprocess, sys, tarfile, tempfile, threading, time

DB = os.environ.get("MOMO_DB", "/opt/momo/gedaechtnis/momo.db")
ORTE = os.environ.get("MOMO_ORTE", "/opt/momo/gedaechtnis/orte.json")
WISSEN = os.environ.get("MOMO_WISSEN", "/opt/momo/wissen")
ORDNER = os.environ.get("MOMO_SICHERUNGEN", "/opt/momo/sicherungen")
BEHALTEN = int(os.environ.get("MOMO_SICHERUNGEN_BEHALTEN", "14"))
TAEGLICH_S = 24 * 3600
_SPERRE = threading.Lock()


def ordner():
    """Wohin gesichert wird. Lässt sich ORDNER nicht anlegen, liegt die Sicherung neben dem Gedächtnis."""
    for o in (ORDNER, os.path.join(os.path.dirname(DB), "sicherungen")):
        try:
            os.makedirs(o, mode=0o700, exist_ok=True)
            if os.access(o, os.W_OK): return o
        except OSError:
            continue
    return None


def liste():
    """Vorhandene Sicherungen, neueste zuerst → [{"name", "mb", "zeit", "t"}]"""
    o = ordner()
    if not o: return []
    raus = []
    for n in os.listdir(o):
        if not (n.startswith("momo_sicherung_") and n.endswith(".tar.gz")): continue
        try: st = os.stat(os.path.join(o, n))
        except OSError: continue
        raus.append({"name": n, "mb": round(st.st_size / 1e6, 2), "zeit": time.strftime("%d.%m.%Y %H:%M", time.localtime(st.st_mtime)), "t": st.st_mtime})
    return sorted(raus, key=lambda x: (-x["t"], x["name"]))


def _db_abzug(quelle, ziel):
    """Sauberer Abzug einer laufenden Datenbank (sqlite backup): auch richtig, wenn Momo gerade hineinschreibt."""
    q = sqlite3.connect(f"file:{quelle}?mode=ro", uri=True, timeout=10)
    try:
        z = sqlite3.connect(ziel)
        try: q.backup(z)
        finally: z.close()
    finally:
        q.close()


def sichern(grund="von Hand", schuetzen=None):
    """Eine Sicherung anlegen. → {"fehler": Text oder "", "name", "mb", "inhalt": [...]}
    schuetzen: Name einer Sicherung, die beim Aufräumen nicht gelöscht wird (die, die gerade zurückgespielt wird)."""
    with _SPERRE:
        o = ordner()
        if not o: return {"fehler": f"Der Ordner für Sicherungen lässt sich nicht anlegen ({ORDNER})."}
        stamm = "momo_sicherung_" + time.strftime("%Y-%m-%d_%H%M%S")
        name, nr = stamm + ".tar.gz", 1
        while os.path.exists(os.path.join(o, name)):            # zwei Sicherungen in derselben Sekunde: die erste nie überschreiben
            nr += 1; name = f"{stamm}_{nr}.tar.gz"
        pfad, inhalt = os.path.join(o, name), []
        try:
            with tempfile.TemporaryDirectory(dir=o) as tmp:
                with tarfile.open(pfad + ".neu", "w:gz") as tar:
                    if os.path.exists(DB):
                        _db_abzug(DB, os.path.join(tmp, "momo.db")); tar.add(os.path.join(tmp, "momo.db"), "gedaechtnis/momo.db"); inhalt.append("Gedächtnis")
                    if os.path.exists(ORTE): tar.add(ORTE, "gedaechtnis/orte.json"); inhalt.append("Orte")
                    if os.path.isdir(WISSEN):
                        for n in sorted(os.listdir(WISSEN)):
                            p = os.path.join(WISSEN, n)
                            if not os.path.isfile(p) or n.endswith((".neu", ".tmp", ".lock", "-wal", "-shm", "-journal")): continue
                            if n.endswith(".db"):                 # Verlauf des Netzes (netz.db): wie das Gedächtnis als Abzug, nicht als halb geschriebene Datei
                                _db_abzug(p, os.path.join(tmp, n)); tar.add(os.path.join(tmp, n), "wissen/" + n)
                            else: tar.add(p, "wissen/" + n)
                        inhalt.append("Einstellungen und Listen")
                    info = json.dumps({"zeit": time.strftime("%d.%m.%Y %H:%M:%S"), "grund": grund, "inhalt": inhalt}, ensure_ascii=False).encode()
                    ti = tarfile.TarInfo("sicherung.json"); ti.size = len(info); ti.mtime = int(time.time()); tar.addfile(ti, io.BytesIO(info))
            if not inhalt:
                os.remove(pfad + ".neu"); return {"fehler": "Es gibt noch nichts zu sichern (kein Gedächtnis gefunden)."}
            os.chmod(pfad + ".neu", 0o600); os.replace(pfad + ".neu", pfad)
        except Exception as e:
            try: os.remove(pfad + ".neu")
            except OSError: pass
            return {"fehler": f"Sicherung fehlgeschlagen: {type(e).__name__}: {str(e)[:120]}"}
        for alt in [x for x in liste() if x["name"] not in (name, schuetzen)][max(0, BEHALTEN - 1):]:
            try: os.remove(os.path.join(o, alt["name"]))
            except OSError: pass
        mb = round(os.path.getsize(pfad) / 1e6, 2)
        print(f"  Sicherung angelegt ({grund}): {pfad} ({mb} MB; {', '.join(inhalt)})", flush=True)
        return {"fehler": "", "name": name, "mb": mb, "inhalt": inhalt, "ordner": o}


def taeglich():
    """Einmal am Tag von selbst sichern (wenn die neueste Sicherung älter als 24 h ist). → Ergebnis von sichern oder None."""
    l = liste()
    if l and time.time() - l[0]["t"] < TAEGLICH_S: return None
    return sichern("täglich")


def pruefen(name):
    """Lässt sich die Sicherung lesen, und ist das Gedächtnis darin heil? → (ok, Text)"""
    o = ordner(); pfad = os.path.join(o or "", os.path.basename(name))
    if not o or not os.path.exists(pfad): return False, "Die Sicherung gibt es nicht."
    try:
        with tempfile.TemporaryDirectory() as tmp, tarfile.open(pfad, "r:gz") as tar:
            namen = tar.getnames()
            if "gedaechtnis/momo.db" in namen:
                tar.extract("gedaechtnis/momo.db", tmp)
                c = sqlite3.connect(os.path.join(tmp, "gedaechtnis", "momo.db"))
                try: ok = c.execute("PRAGMA integrity_check").fetchone()[0]
                finally: c.close()
                if ok != "ok": return False, f"Das Gedächtnis in der Sicherung ist beschädigt ({ok})."
            return True, f"{len(namen)} Dateien, Gedächtnis heil."
    except Exception as e:
        return False, f"Die Sicherung lässt sich nicht lesen: {type(e).__name__}"


def zurueck(name):
    """Eine Sicherung zurückspielen (nur am Jetson, Momo muss angehalten sein). Der jetzige Stand wird vorher gesichert. → Text"""
    try:
        if subprocess.run(["systemctl", "is-active", "--quiet", "momo"], capture_output=True, timeout=5).returncode == 0:
            return "Momo läuft noch. Erst anhalten: sudo systemctl stop momo"
    except Exception:
        pass
    ok, text = pruefen(name)
    if not ok: return text
    vorher = sichern("vor dem Zurückspielen", schuetzen=os.path.basename(name))
    if vorher.get("fehler"): return "Abgebrochen, der jetzige Stand ließ sich nicht sichern: " + vorher["fehler"]
    pfad = os.path.join(ordner(), os.path.basename(name))
    ziele = {"gedaechtnis/momo.db": DB, "gedaechtnis/orte.json": ORTE}
    n = 0
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(pfad, "r:gz") as tar:
        for m in tar.getmembers():
            if not m.isfile() or m.name.startswith(("/", "..")) or ".." in m.name.split("/"): continue
            ziel = ziele.get(m.name) or (os.path.join(WISSEN, os.path.basename(m.name)) if m.name.startswith("wissen/") else None)
            if not ziel: continue
            tar.extract(m, tmp)
            os.makedirs(os.path.dirname(ziel), exist_ok=True)
            shutil.copy2(os.path.join(tmp, m.name), ziel + ".zurueck"); os.replace(ziel + ".zurueck", ziel); n += 1
    for rest in (DB + "-wal", DB + "-shm"):                     # gehören zum alten Stand
        try: os.remove(rest)
        except OSError: pass
    return f"Zurückgespielt: {n} Dateien aus {os.path.basename(name)}. Der Stand davor liegt in {vorher['name']}. Momo starten: sudo systemctl start momo"


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--liste"]:
        for s in liste(): print(f"{s['zeit']}  {s['mb']:8.2f} MB  {s['name']}")
        print("Ordner:", ordner())
    elif a[:1] == ["--zurueck"] and len(a) == 2:
        print(zurueck(a[1]))
    elif a[:1] == ["--pruefen"] and len(a) == 2:
        print(pruefen(a[1])[1])
    elif not a:
        r = sichern("am Jetson von Hand"); print(r["fehler"] or f"Gesichert: {os.path.join(r['ordner'], r['name'])} ({r['mb']} MB)")
    else:
        print(__doc__)
