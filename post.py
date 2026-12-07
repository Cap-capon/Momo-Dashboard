#!/usr/bin/env python3
"""post.py – Mail und Kalender lesen.

Die Zugänge hinterlegt der Mensch selbst in den Einstellungen (einstellungen.py: konto_<name>.env, Passwort nur dort, Rechte 600).
Dieses Modul meldet sich damit an und liest:
  - Mail (IMAP über TLS): Zahl der ungelesenen Mails im Posteingang und von den neuesten Absender und Betreff. Der Posteingang wird nur
    lesend geöffnet, die Mails bleiben ungelesen, der Text einer Mail wird nicht abgerufen.
  - Kalender (CalDAV über https): die Termine eines Tages (Uhrzeit und Titel).
Wem gehört ein Konto? Dem Menschen, dessen Name am Anfang des Kurznamens steht („steffen“, „steffen_arbeit“). Nur ihm sagt Momo etwas
daraus. Nichts davon wird gespeichert; Passwörter erscheinen in keiner Meldung.
"""
import base64
import datetime
import email.header
import email.utils
import glob
import os
import re
import urllib.error
import urllib.request

ORDNER = os.environ.get("MOMO_WISSEN", "/opt/momo/wissen")          # derselbe Ordner wie einstellungen.py (konto_<name>.env)
MAIL_ARTEN = ("imap", "google", "outlook")
ZEIT_S = 10


def _env(pfad):
    d = {}
    try:
        for z in open(pfad, encoding="utf-8"):
            if "=" in z and not z.lstrip().startswith("#"):
                k, v = z.rstrip("\n").split("=", 1); d[k.strip()] = v
    except OSError: pass
    return d


def konten_fuer(person, art, ordner=None):
    """Konten dieses Menschen (Kurzname beginnt mit seinem Namen). art: "mail" oder "kalender". → [Zugang als dict]"""
    p = re.sub(r"[^a-z0-9]", "", (person or "").lower())
    if not p: return []
    raus = []
    for pf in sorted(glob.glob(os.path.join(ordner or ORDNER, "konto_*.env"))):
        name = os.path.basename(pf)[6:-4]
        d = _env(pf)
        ist_mail = d.get("ART", "imap") in MAIL_ARTEN
        if (name == p or name.startswith(p + "_")) and d.get("PASSWORT") and ((art == "mail") == ist_mail): raus.append(dict(d, NAME=name))
    return raus


def kopf_text(roh):
    """Kopfzeile einer Mail lesbar machen (=?utf-8?…?= entschlüsseln)."""
    try:
        teile = email.header.decode_header(roh or "")
        t = "".join(x.decode(c or "utf-8", "replace") if isinstance(x, bytes) else x for x, c in teile)
    except Exception:
        t = str(roh or "")
    return " ".join(t.split())


def absender(roh):
    """„Anna Beispiel <anna@example.org>“ → „Anna Beispiel“; ohne Namen der Teil vor dem @."""
    name, adr = email.utils.parseaddr(kopf_text(roh))
    return (name or adr.split("@")[0] or "unbekannt").strip(" \"'")


def _sauber(e, k):
    t = e.args[0].decode("utf-8", "replace") if getattr(e, "args", None) and isinstance(e.args[0], bytes) else str(e)
    return " ".join(t.replace(k.get("PASSWORT") or "\0", "…").split())[:160] or type(e).__name__


def post_neu(k, hoechstens=5, imap=None):
    """Ungelesene Mails im Posteingang. → {"n": Zahl, "mails": [{"von", "betreff"}] (die neuesten zuerst), "fehler": Text}
    imap: Klasse wie imaplib.IMAP4_SSL (für die Prüfung)."""
    import imaplib
    m = None
    try:
        m = (imap or imaplib.IMAP4_SSL)(k["SERVER"], int(k.get("PORT") or 993), timeout=ZEIT_S)
        m.login(k["BENUTZER"], k["PASSWORT"])
        m.select("INBOX", readonly=True)                       # nur lesen: nichts wird als gelesen markiert
        typ, daten = m.search(None, "UNSEEN")
        nummern = (daten[0] or b"").split() if typ == "OK" else []
        mails = []
        for nr in reversed(nummern[-hoechstens:]):
            typ, d = m.fetch(nr, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
            if typ != "OK" or not d or not isinstance(d[0], tuple): continue
            kopf = d[0][1].decode("utf-8", "replace")
            kopf = re.sub(r"\r?\n[ \t]+", " ", kopf)            # umbrochene Kopfzeilen zusammenziehen
            von = re.search(r"^From:(.*)$", kopf, re.I | re.M); betr = re.search(r"^Subject:(.*)$", kopf, re.I | re.M)
            mails.append({"von": absender(von.group(1) if von else ""), "betreff": kopf_text(betr.group(1) if betr else "")[:120] or "ohne Betreff"})
        return {"n": len(nummern), "mails": mails, "fehler": ""}
    except Exception as e:
        return {"n": 0, "mails": [], "fehler": _sauber(e, k)}
    finally:
        try:
            if m is not None: m.logout()
        except Exception: pass


def post_satz(erg, wer=""):
    """Ergebnis von post_neu als Satz zum Vorlesen."""
    if erg.get("fehler"): return "Ich komme gerade nicht an dein Postfach."
    n, mails = erg["n"], erg["mails"]
    if n == 0: return "Du hast keine neue Post."
    kopf = "Du hast eine neue Mail" if n == 1 else f"Du hast {n} neue Mails"
    teile = [f"von {x['von']}: {x['betreff']}" for x in mails]
    if n == 1: return f"{kopf}, {teile[0]}." if teile else kopf + "."
    return kopf + (". Die neuesten: " + "; ".join(teile) + "." if teile else ".")


# ------------------------------------------------------------------ Kalender
_ANFRAGE = """<?xml version="1.0" encoding="utf-8"?>
<c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">
 <d:prop><c:calendar-data><c:expand start="{von}" end="{bis}"/></c:calendar-data></d:prop>
 <c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT"><c:time-range start="{von}" end="{bis}"/></c:comp-filter></c:comp-filter></c:filter>
</c:calendar-query>"""


def _ics_zeit(wert, param=""):
    """DTSTART → (datetime in Ortszeit oder date, ganztägig?)."""
    wert = wert.strip()
    if "VALUE=DATE" in param.upper() and "T" not in wert or re.fullmatch(r"\d{8}", wert):
        return datetime.date(int(wert[:4]), int(wert[4:6]), int(wert[6:8])), True
    m = re.fullmatch(r"(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)?(Z)?", wert)
    if not m: return None, False
    dt = datetime.datetime(*(int(x) for x in m.groups()[:5]))
    if m.group(7): dt = dt.replace(tzinfo=datetime.timezone.utc).astimezone().replace(tzinfo=None)      # Weltzeit → Ortszeit des Roboters
    return dt, False


def ics_termine(text, tag):
    """Termine eines Tages aus Kalender-Daten (iCalendar). → [{"zeit": "09:30" oder "", "titel"}], nach Uhrzeit sortiert, ohne Doppelte."""
    import html
    text = html.unescape(text or "")
    text = re.sub(r"\r?\n[ \t]", "", text)                      # umbrochene Zeilen zusammenziehen
    raus = []
    for ev in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, re.S):
        if re.search(r"^STATUS:CANCELLED", ev, re.M): continue
        s = re.search(r"^DTSTART([^:\n]*):(.+)$", ev, re.M); t = re.search(r"^SUMMARY[^:\n]*:(.*)$", ev, re.M)
        if not s: continue
        zeit, ganz = _ics_zeit(s.group(2), s.group(1))
        if zeit is None: continue
        d = zeit if ganz else zeit.date()
        if d != tag and not ganz: continue
        if ganz:
            e = re.search(r"^DTEND[^:\n]*:(\d{8})", ev, re.M)
            ende = datetime.date(int(e.group(1)[:4]), int(e.group(1)[4:6]), int(e.group(1)[6:8])) if e else d + datetime.timedelta(days=1)
            if not d <= tag < ende: continue
        titel = " ".join((t.group(1) if t else "").replace("\\,", ",").replace("\\;", ";").replace("\\n", " ").replace("\\N", " ").split())[:100] or "Termin ohne Titel"
        raus.append({"zeit": "" if ganz else zeit.strftime("%H:%M"), "titel": titel})
    eind = []
    for x in sorted(raus, key=lambda x: (x["zeit"] or "00:00", x["titel"])):
        if x not in eind: eind.append(x)
    return eind


def termine(k, tag=None, oeffnen=None):
    """Termine eines Tages aus einem CalDAV-Kalender. k["SERVER"] ist die Adresse des Kalenders. → {"termine": [...], "fehler": Text}"""
    tag = tag or datetime.date.today()
    von = datetime.datetime.combine(tag, datetime.time.min).astimezone().astimezone(datetime.timezone.utc)
    bis = von + datetime.timedelta(days=1)
    f = "%Y%m%dT%H%M%SZ"
    if not str(k.get("SERVER", "")).startswith("https://"): return {"termine": [], "fehler": "Die Kalender-Adresse ist nicht verschlüsselt (https)."}
    req = urllib.request.Request(k["SERVER"], method="REPORT", data=_ANFRAGE.format(von=von.strftime(f), bis=bis.strftime(f)).encode(),
                                 headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8", "User-Agent": "Momo/1.0",
                                          "Authorization": "Basic " + base64.b64encode(f"{k['BENUTZER']}:{k['PASSWORT']}".encode()).decode()})
    try:
        with (oeffnen or urllib.request.urlopen)(req, timeout=ZEIT_S) as r: roh = r.read().decode("utf-8", "replace")
        return {"termine": ics_termine(roh, tag), "fehler": ""}
    except Exception as e:
        return {"termine": [], "fehler": _sauber(e, k)}


def termin_satz(liste, tag_wort="heute"):
    """Termine als Satz: „Im Kalender steht heute: um 09:30 Zahnarzt; ganztägig Urlaub.“"""
    if not liste: return f"Im Kalender steht {tag_wort} nichts."
    return f"Im Kalender steht {tag_wort}: " + "; ".join((f"um {x['zeit']} Uhr {x['titel']}" if x["zeit"] else f"ganztägig {x['titel']}") for x in liste[:8]) + "."
