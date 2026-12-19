#!/usr/bin/env python3
"""alltag.py – Momo als Hilfe im Alltag: Timer, Wecker, Erinnerungen (auch für andere), Nachrichten zwischen Menschen,
Einkaufs- und Aufgabenliste, Tagesüberblick.

Zwei Teile:
  befehl(text)   feste Satzmuster → was der Mensch will (läuft auch ohne großes Gehirn und ohne Netz)
  Alltag         der Merkzettel: Termine, Nachrichten, Listen; eine JSON-Datei auf dem Roboter

Datenschutz: Die Datei bleibt auf dem Roboter (/opt/momo/gedaechtnis/alltag.json). Im Gäste-Modus wird nichts geschrieben;
Timer laufen dann nur im Arbeitsspeicher. Nachrichten gibt es nur zwischen Menschen, die Momo kennt (prüft gespraech.py)."""
import json, os, re, threading, time

DATEI = os.environ.get("MOMO_ALLTAG", "/opt/momo/gedaechtnis/alltag.json")
LISTEN = {"einkauf": "Einkaufsliste", "aufgaben": "Aufgabenliste"}

# ------------------------------------------------------------------ Zahlen, Dauern, Uhrzeiten aus gesprochenem Deutsch
_EINER = {"null": 0, "ein": 1, "eins": 1, "eine": 1, "einer": 1, "einem": 1, "einen": 1, "zwei": 2, "zwo": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6,
          "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "dreizehn": 13, "vierzehn": 14, "fünfzehn": 15, "sechzehn": 16,
          "siebzehn": 17, "achtzehn": 18, "neunzehn": 19}
_ZEHNER = {"zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90}
_ZW = r"(?:\d+(?:[.,]\d+)?|[a-zäöüß]+)"


def zahl(wort):
    """„20“, „zwanzig“, „fünfundvierzig“, „anderthalb“, „halbe“ → Zahl oder None."""
    w = (wort or "").strip().lower()
    if re.fullmatch(r"\d+(?:[.,]\d+)?", w): return float(w.replace(",", "."))
    if w in ("halbe", "halben", "halb"): return 0.5
    if w in ("anderthalb", "eineinhalb"): return 1.5
    if w in ("zweieinhalb",): return 2.5
    if w in _EINER: return float(_EINER[w])
    if w in _ZEHNER: return float(_ZEHNER[w])
    m = re.fullmatch(r"(\w+?)und(\w+)", w)
    if m and m.group(1) in _EINER and m.group(2) in _ZEHNER: return float(_EINER[m.group(1)] + _ZEHNER[m.group(2)])
    return None


_EINHEIT = {"sek": 1, "sekunde": 1, "sekunden": 1, "min": 60, "minute": 60, "minuten": 60, "std": 3600, "stunde": 3600, "stunden": 3600}
_DAUER = re.compile(rf"\b({_ZW})\s*(sekunden?|sek|minuten?|min|stunden?|std)\b", re.I)


def dauer(text):
    """„20 Minuten“, „eine halbe Stunde“, „anderthalb Stunden“, „eine Stunde und zehn Minuten“, „Viertelstunde“ → (Sekunden, Fundstelle) oder None."""
    t = (text or "").lower()
    m = re.search(r"\b(?:(drei)\s*)?viertel\s*stunde\b", t)
    if m: return (2700 if m.group(1) else 900), m.span()
    m = re.search(r"\b(?:einer?\s+)?halben?\s+(stunde|minute)\b", t)
    if m: return (1800 if m.group(1) == "stunde" else 30), m.span()
    s, von, bis = 0.0, None, None
    for m in _DAUER.finditer(t):
        n = zahl(m.group(1))
        if n is None: continue
        if von is not None and m.start() - bis > 6: break          # nur zusammenhängende Angaben („eine Stunde und zehn Minuten“)
        s += n * _EINHEIT[m.group(2).lower()]
        von, bis = (m.start() if von is None else von), m.end()
    return (int(round(s)), (von, bis)) if von is not None and s > 0 else None


_UHR = re.compile(rf"\b(?:um|gegen|auf|für)\s+(?:(halb|viertel nach|viertel vor|dreiviertel)\s+)?(\d{{1,2}}|[a-zäöüß]+)(?:\s*(?:uhr|[:.])\s*(\d{{1,2}}|[a-zäöüß]+)?)?(?!\s*(?:sekunden?|sek|minuten?|min|stunden?|std|grad|euro|prozent)\b)", re.I)
_TAGESZEIT = re.compile(r"\b(früh|morgens|vormittags?|mittags?|nachmittags?|abends?|nachts?|heute abend|heute nacht)\b", re.I)


def uhrzeit(text, jetzt=None, frueh=False):
    """„um 7“, „um sieben Uhr dreißig“, „um halb acht“, „morgen um 15 Uhr“, „um drei“ → (Zeitpunkt, Fundstelle) oder None.
    Ohne „morgens/abends“ gilt bei 1 bis 12 Uhr der nächste Zeitpunkt, der noch kommt.
    frueh=True (Wecker): die Stunde gilt wie gesagt, nie plus zwölf."""
    jetzt = time.time() if jetzt is None else jetzt
    t = (text or "").lower()
    for m in _UHR.finditer(t):
        h = zahl(m.group(2))
        if h is None or h != int(h) or not 0 <= h <= 24: continue
        h, mi, ende = int(h), 0, m.end()
        x = zahl(m.group(3)) if m.group(3) else None
        if x is not None and x == int(x) and 0 <= x < 60: mi = int(x)
        elif m.group(3): ende = m.start(3)                          # „um 18 Uhr ans Kochen“: das Wort danach ist keine Minute
        if m.group(3) or re.search(r"uhr|[:.]", m.group(0)): pass
        elif not re.search(r"uhr|[:.]", m.group(0)) and not m.group(1) and not re.fullmatch(r"\d+", m.group(2)) and m.group(2) not in _EINER:
            continue                                               # „um Hilfe“, „auf Wiedersehen“: kein Zahlwort
        art = (m.group(1) or "").lower()
        if art == "halb": h, mi = h - 1, 30
        elif art == "viertel nach": mi = 15
        elif art == "viertel vor": h, mi = h - 1, 45
        elif art == "dreiviertel": h, mi = h - 1, 45
        tz = _TAGESZEIT.search(t)
        spaet = bool(tz and re.match(r"nachmittag|abend|nacht|heute abend|heute nacht", tz.group(1))) and h < 12
        if spaet and not (tz.group(1).startswith("nacht") and h < 6): h += 12
        lt = time.localtime(jetzt)
        tage = 2 if re.search(r"\bübermorgen\b", t) else 1 if re.search(r"\bmorgen\b(?!s)", t) else 0
        def stempel(stunde, plus): return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + plus, stunde % 24, mi, 0, 0, 0, -1)) + (86400 if stunde >= 24 else 0)
        fest = bool(tz) or h > 12 or h == 0 or frueh
        if tage:
            # „morgen um drei“ ohne Tageszeit: eine Erinnerung meint eher 15 Uhr, ein Wecker 3 Uhr bleibt die Ausnahme
            z = stempel(h + (12 if not fest and 1 <= h <= 5 else 0), tage)
        elif fest:
            z = stempel(h, 0)
            if z <= jetzt: z = stempel(h, 1)
        else:
            z = next((x for x in (stempel(h, 0), stempel(h + 12, 0), stempel(h, 1)) if x > jetzt), stempel(h, 1))
        return z, (m.start(), ende)
    return None


def zeit_wort(t, jetzt=None):
    """Zeitpunkt zum Vorlesen: „um 15 Uhr 30“, „morgen um 7 Uhr“, „am 16.11. um 9 Uhr“."""
    jetzt = time.time() if jetzt is None else jetzt
    a, b = time.localtime(t), time.localtime(jetzt)
    tage = (time.mktime((a.tm_year, a.tm_mon, a.tm_mday, 12, 0, 0, 0, 0, -1)) - time.mktime((b.tm_year, b.tm_mon, b.tm_mday, 12, 0, 0, 0, 0, -1))) / 86400
    uhr = f"um {a.tm_hour} Uhr" + (f" {a.tm_min}" if a.tm_min else "")
    tage = int(round(tage))
    return uhr if tage == 0 else f"morgen {uhr}" if tage == 1 else f"übermorgen {uhr}" if tage == 2 else f"am {a.tm_mday}.{a.tm_mon}. {uhr}"


def dauer_wort(s):
    """Sekunden zum Vorlesen: „20 Minuten“, „eine Stunde und 10 Minuten“, „45 Sekunden“."""
    s = int(round(s))
    if s < 120 and s % 60: return f"{s} Sekunden"
    h, m = s // 3600, (s % 3600 + 30) // 60 if s >= 90 else s // 60
    if m == 60: h, m = h + 1, 0
    teile = ([("eine Stunde" if h == 1 else f"{h} Stunden")] if h else []) + ([("eine Minute" if m == 1 else f"{m} Minuten")] if m else [])
    return " und ".join(teile) or "0 Sekunden"


# ------------------------------------------------------------------ Satzmuster
_NAME = r"[A-ZÄÖÜ][\wäöüß-]+"
_LISTE = r"(einkaufs?\s?(?:liste|zettel)|einkäufe|aufgaben\s?(?:liste|zettel)?|to-?do[- ]?(?:liste)?|todo\s?liste|merkzettel)"
TIMER = re.compile(r"\b(timer|stoppuhr|eieruhr|kurzzeitwecker|countdown)\b", re.I)
WECKEN = re.compile(r"\bweck\w*\s+(mich|uns)\b|\b(stell\w*|mach\w*|setz\w*)\b.{0,25}\bwecker\b|\bwecker\b.{0,12}\b(auf|für|um)\b", re.I)
# Nur der Auftrag, nicht „Ich erinnere mich“ oder „Erinnerst du dich?“
ERINNERN = re.compile(rf"(?<![Ii]ch )(?<![Ee]r )(?<![Ss]ie )(?<![Ww]ir )(?<![Mm]an )\b[Ee]rinnere?\s+(?:(mich|uns)|({_NAME}))\b"
                      rf"|\b(?:[Kk]annst|[Kk]önntest|[Ww]ürdest|[Mm]agst|[Ss]ollst)\s+du\s+(?:(mich|uns)|({_NAME}))\b.{{0,90}}\berinnern\b")
BESCHEID_IN = re.compile(r"\b(sag\w*|gib\w*|meld\w*)\b.{0,30}\bbescheid\b|\bmeld\w* dich\b", re.I)
TERMIN_WEG = re.compile(r"\b(lösch\w*|stopp\w*|beend\w*|vergiss|abbrech\w*|brich\w*|streich\w*)\b.{0,25}\b(timer|wecker|erinnerung\w*)\b"
                        r"|\b(timer|wecker)\b.{0,12}\b(aus|stopp?|abbrechen|löschen|weg|ab)\b|\b(mach\w*|schalt\w*|stell\w*)\b.{0,15}\b(timer|wecker)\b.{0,6}\b(aus|ab)\b", re.I)
TERMIN_LESEN = re.compile(r"\b(welche|was für|hab\w* ich|haben wir|gibt es|laufen|läuft|steh\w*)\b.{0,30}\b(erinnerung\w*|wecker|timer)\b"
                          r"|\bwie lange\b.{0,25}\b(timer|wecker)\b|\bwann\b.{0,20}\b(klingelt|weckst)\b", re.I)
NACHRICHT = re.compile(rf"\b(?:sag\w*|richte?\w*|bestell\w*|gib\w*)\s+({_NAME})\b\s*,?\s*(?:bitte\s*,?\s*)?"
                       rf"(?:wenn\s+(?:er|sie|es)\s+(?:kommt|da ist|wieder da ist|wiederkommt|nach hause kommt|heimkommt|zurück ist|zurückkommt)\s*,?\s*)?"
                       rf"(?:bescheid\s*,?\s*|aus\s*,?\s*)?(dass|er soll|sie soll|es soll)\s+(.{{3,}})", re.I)
LISTE_DAZU = re.compile(rf"\b(?:setz\w*|schreib\w*|pack\w*|nimm|tu\w*|füg\w*|notier\w*)\s+(.+?)\s+(?:auf|zu|in|zur|auf'n)\s*(?:die|der|den|meine[rn]?|unsere[rn]?)?\s*{_LISTE}", re.I)
LISTE_WEG = re.compile(rf"\b(?:streich\w*|lösch\w*|entfern\w*|nimm)\s+(.+?)\s+(?:von|aus)\s+(?:der|dem|meine[rm]|unsere[rm])\s*{_LISTE}", re.I)
LISTE_LEEREN = re.compile(rf"\b(?:lösch\w*|leer\w*|räum\w*)\s+(?:die|den|meine[n]?|unsere[n]?)\s+(?:ganze[n]?\s+)?{_LISTE}", re.I)
LISTE_LESEN = re.compile(rf"\bwas\b.{{0,25}}\b(?:auf|in)\s+(?:der|dem|meine[rm]|unsere[rm])\s+{_LISTE}|\b(?:lies|lese|sag|zeig|nenn)\w*\b.{{0,20}}\b{_LISTE}"
                         rf"|\bwas (?:muss|soll|müssen|sollen) (?:ich|wir) (?:noch )?(einkaufen|besorgen|kaufen|erledigen|machen)\b", re.I)
UEBERBLICK = re.compile(r"\bwas (steht|liegt|gibt es|gibt's|ist) (denn )?heute (so )?(an|los|auf dem plan)\b|\btages(über|ue)blick\b|\bwas (habe?|hab) ich heute vor\b"
                        r"|\bwie sieht (mein|der|unser) tag aus\b|\bwas steht (heute )?an\b", re.I)


def _liste(wort):
    w = (wort or "").lower()
    return "aufgaben" if re.search(r"aufgabe|to-?do|todo|erledigen|machen", w) else "einkauf"


def _eintraege(t):
    t = re.sub(r"^\s*(bitte|noch|mal|auch|uns|mir)\s+", "", t.strip(" .,!?„“\""), flags=re.I)
    teile = [x.strip(" .,!?„“\"") for x in re.split(r"\s*,\s*|\s+und\s+|\s+sowie\s+", t)]
    return [x[0].upper() + x[1:] for x in teile if len(x) >= 2 and not re.fullmatch(r"(bitte|noch|mal|auch|das|es|die|der|den)", x, re.I)][:12]


def _erinner_text(text, stellen):
    """Der Inhalt der Erinnerung: der Satz ohne Anrede, ohne „erinner mich“ und ohne die Zeitangabe."""
    zeichen = list(text)
    for a, b in sorted(stellen, reverse=True): zeichen[a:b] = " "
    t = "".join(zeichen)
    t = re.sub(r"^\W*(hey\s+|hallo\s+)?momo\W+", "", t, flags=re.I)
    t = re.sub(rf"\b(bitte|mal|heute|morgen|übermorgen|früh|morgens|vormittags?|mittags?|nachmittags?|abends?|nachts?)\b", " ", t, flags=re.I)
    t = re.sub(rf"^.*?\b(?:kannst|könntest|würdest|magst|sollst)\s+du\s+(?:mich|uns|{_NAME})\b(.*?)\berinnern\b", r"\1", t, count=1, flags=re.I | re.S)
    t = re.sub(rf"^.*?\berinnere?\s+(?:mich|uns|{_NAME})\b", " ", t, count=1, flags=re.I | re.S)
    t = re.sub(r"\b(sag\w*|gib\w*|meld\w*)\b.{0,30}\bbescheid\b|\bmeld\w* dich\b", " ", t, flags=re.I)
    t = re.sub(r"^\W*(und\s+)?(daran|dran)\b\W*", "", " ".join(t.split()), flags=re.I)
    t = " ".join(t.split()).strip(" ,.!?")
    return "" if re.fullmatch(r"(in|um|an|dass|daran|dran|bitte|mal)?", t, re.I) else t


def befehl(text, jetzt=None):
    """Was will der Mensch? → dict mit „was“ (timer | wecker | erinnerung | termin_weg | termine_lesen | nachricht |
    liste_dazu | liste_weg | liste_leeren | liste_lesen | ueberblick) oder None, wenn der Satz nichts davon ist.
    Fehlt bei Timer, Wecker, Erinnerung die Zeit, kommt {"was": …, "fehlt": "zeit"} (dann fragt Momo nach)."""
    if not text: return None
    jetzt = time.time() if jetzt is None else jetzt
    t = text.strip()
    if TERMIN_WEG.search(t) and not re.search(r"\b(stell\w*|setz\w*)\b.{0,20}\b(auf|für|um)\b", t, re.I):
        m = re.search(r"timer|wecker|erinnerung", t, re.I)
        return {"was": "termin_weg", "art": m.group(0).lower() if m else None, "alle": bool(re.search(r"\balle\b", t, re.I))}
    if TERMIN_LESEN.search(t):
        m = re.search(r"timer|wecker|erinnerung", t, re.I)
        return {"was": "termine_lesen", "art": m.group(0).lower() if m else None}
    m = LISTE_LEEREN.search(t)
    if m: return {"was": "liste_leeren", "liste": _liste(m.group(1))}
    m = LISTE_WEG.search(t)
    if m and _eintraege(m.group(1)): return {"was": "liste_weg", "liste": _liste(m.group(2)), "eintraege": _eintraege(m.group(1))}
    m = LISTE_DAZU.search(t)
    if m and _eintraege(m.group(1)): return {"was": "liste_dazu", "liste": _liste(m.group(2)), "eintraege": _eintraege(m.group(1))}
    m = LISTE_LESEN.search(t)
    if m: return {"was": "liste_lesen", "liste": _liste(next((x for x in m.groups() if x), ""))}
    if UEBERBLICK.search(t): return {"was": "ueberblick"}
    d, u = dauer(t), None
    if TIMER.search(t):
        if not d: return {"was": "timer", "fehlt": "zeit"}
        wofuer = re.search(r"\b(?:für|fürs|für die|für den|für das)\s+(?:die |den |das )?([a-zäöüß][\wäöüß-]{2,})\s*$", t.strip(" .!?"), re.I)
        return {"was": "timer", "s": d[0], "text": wofuer.group(1) if wofuer and not re.search(r"minute|stunde|sekunde", wofuer.group(1), re.I) else ""}
    me, mw = ERINNERN.search(t), WECKEN.search(t)
    if mw and not me:
        if d and re.search(r"\bin\b", t, re.I): return {"was": "wecker", "t": jetzt + d[0]}
        u = uhrzeit(t, jetzt, frueh=True)
        return {"was": "wecker", "t": u[0]} if u else {"was": "wecker", "fehlt": "zeit"}
    if me or (BESCHEID_IN.search(t) and d and re.search(r"\bin\b", t, re.I)):
        fuer = (me.group(2) or me.group(4)) if me else None
        if fuer and fuer.lower() in ("mich", "uns", "dich", "daran", "bitte", "mal", "momo", "du", "ich", "sie", "er"): fuer = None
        u = uhrzeit(t, jetzt)
        if d and re.search(r"\bin\s+" + re.escape(t[d[1][0]:d[1][1]].split()[0]), t, re.I) and not u:
            ein = re.search(r"\bin\s+$", t[:d[1][0]], re.I)
            return {"was": "erinnerung", "t": jetzt + d[0], "text": _erinner_text(t, [(ein.start() if ein else d[1][0], d[1][1])]), "fuer": fuer}
        if u: return {"was": "erinnerung", "t": u[0], "text": _erinner_text(t, [u[1]]), "fuer": fuer}
        return {"was": "erinnerung", "fehlt": "zeit", "text": _erinner_text(t, []), "fuer": fuer}
    m = NACHRICHT.search(t)
    if m and m.group(1).lower() not in ("mir", "uns", "mal", "bitte", "momo", "bescheid", "ihm", "ihr", "ihnen", "dem", "der", "den"):
        return {"was": "nachricht", "an": m.group(1), "text": (m.group(2) + " " + m.group(3)).strip(" .!?"), "satz": re.sub(r"^\W*(hey\s+|hallo\s+)?momo\W+", "", t, flags=re.I)}
    return None


# ------------------------------------------------------------------ der Merkzettel
class Alltag:
    def __init__(self, datei=None, gast=False):
        self.datei, self.gast, self.sperre = (datei or DATEI), gast, threading.RLock()
        self.d = {"nr": 0, "termine": [], "nachrichten": [], "listen": {k: [] for k in LISTEN}, "musik": {}}
        if not gast:
            try:
                with open(self.datei, encoding="utf-8") as f: alt = json.load(f)
                for k in ("nr", "termine", "nachrichten"): self.d[k] = alt.get(k, self.d[k])
                for k in LISTEN: self.d["listen"][k] = (alt.get("listen") or {}).get(k, [])
                self.d["musik"] = alt.get("musik") or {}
            except (OSError, ValueError):
                pass

    def _sichern(self):
        if self.gast: return
        try:
            os.makedirs(os.path.dirname(self.datei) or ".", exist_ok=True)
            tmp = self.datei + ".neu"
            with open(tmp, "w", encoding="utf-8") as f: json.dump(self.d, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.datei)
        except OSError as e:
            print("  Alltag: Merkzettel nicht gespeichert:", repr(e)[:100], flush=True)

    def _nr(self):
        self.d["nr"] += 1; return self.d["nr"]

    # Termine: Timer, Wecker, Erinnerung
    def termin(self, art, t, text="", fuer=None, von=None, dauer_s=None):
        with self.sperre:
            e = {"id": self._nr(), "art": art, "t": float(t), "text": (text or "").strip()[:200], "fuer": fuer, "von": von, "angelegt": time.time(),
                 "dauer_s": dauer_s, "gemeldet": None, "erledigt": None}
            self.d["termine"].append(e); self._sichern(); return e

    def offene(self, art=None, jetzt=None):
        with self.sperre:
            return sorted((dict(e) for e in self.d["termine"] if not e["erledigt"] and (art is None or e["art"].startswith(art[:5]))), key=lambda e: e["t"])

    def faellig(self, jetzt=None):
        """Termine, deren Zeit gekommen ist und die noch nicht gemeldet wurden. Markiert sie als gemeldet.
        Liegt ein Termin mehr als zwölf Stunden zurück (Momo war aus), gilt er als verpasst: gemeldet wird er trotzdem einmal."""
        jetzt = time.time() if jetzt is None else jetzt
        with self.sperre:
            raus = [e for e in self.d["termine"] if not e["erledigt"] and not e["gemeldet"] and e["t"] <= jetzt]
            for e in raus: e["gemeldet"] = jetzt
            if raus: self._sichern()
            return [dict(e, verpasst=jetzt - e["t"] > 120) for e in raus]

    def erledigt(self, eid, jetzt=None):
        with self.sperre:
            for e in self.d["termine"]:
                if e["id"] == eid: e["erledigt"] = time.time() if jetzt is None else jetzt
            self.d["termine"] = [e for e in self.d["termine"] if not e["erledigt"] or time.time() - e["erledigt"] < 7 * 86400][-200:]
            self._sichern()

    def wartet_auf(self, name):
        """Gemeldete Erinnerungen für einen Menschen, der beim Melden nicht da war: sagt Momo, sobald er ihn erkennt."""
        with self.sperre:
            return [dict(e) for e in self.d["termine"] if not e["erledigt"] and e["gemeldet"] and e.get("fuer") and e["fuer"].lower() == (name or "").lower()]

    def termin_weg(self, art=None, alle=False):
        """Löscht den nächsten offenen Termin dieser Art (oder alle). → gelöschte Termine"""
        with self.sperre:
            off = self.offene(art)
            weg = off if alle else off[:1]
            ids = {e["id"] for e in weg}
            self.d["termine"] = [e for e in self.d["termine"] if e["id"] not in ids]
            if weg: self._sichern()
            return weg

    # Nachrichten zwischen Menschen
    def nachricht(self, an, von, text, satz=""):
        with self.sperre:
            e = {"id": self._nr(), "an": an, "von": von, "text": text.strip()[:300], "satz": (satz or "").strip()[:300], "t": time.time(), "ausgerichtet": None}
            self.d["nachrichten"].append(e); self._sichern(); return e

    def nachrichten_fuer(self, name, abholen=True):
        with self.sperre:
            raus = [e for e in self.d["nachrichten"] if not e["ausgerichtet"] and e["an"].lower() == (name or "").lower()]
            if abholen and raus:
                for e in raus: e["ausgerichtet"] = time.time()
                self.d["nachrichten"] = [e for e in self.d["nachrichten"] if not e["ausgerichtet"] or time.time() - e["ausgerichtet"] < 7 * 86400][-100:]
                self._sichern()
            return [dict(e) for e in raus]

    # Listen
    def liste_dazu(self, liste, eintraege, von=None):
        with self.sperre:
            da = {e["text"].lower() for e in self.d["listen"][liste] if not e["erledigt"]}
            neu = [x for x in eintraege if x.lower() not in da]
            self.d["listen"][liste] += [{"text": x[:80], "t": time.time(), "von": von, "erledigt": None} for x in neu]
            if neu: self._sichern()
            return neu

    def liste_weg(self, liste, eintraege):
        with self.sperre:
            weg = []
            for x in eintraege:
                k = x.lower()
                for e in self.d["listen"][liste]:
                    if not e["erledigt"] and (e["text"].lower() == k or k in e["text"].lower() or e["text"].lower() in k):
                        e["erledigt"] = time.time(); weg.append(e["text"]); break
            self.d["listen"][liste] = [e for e in self.d["listen"][liste] if not e["erledigt"] or time.time() - e["erledigt"] < 2 * 86400]
            if weg: self._sichern()
            return weg

    def liste_leeren(self, liste):
        with self.sperre:
            n = len([e for e in self.d["listen"][liste] if not e["erledigt"]])
            self.d["listen"][liste] = []; self._sichern(); return n

    def liste(self, liste):
        with self.sperre:
            return [e["text"] for e in self.d["listen"][liste] if not e["erledigt"]]

    # Musikgeschmack je Mensch. Nur für Menschen, die Momo kennt; nie im Gäste-Modus.
    def musik_merken(self, person, art, name, dienst="", adresse="", gut=0):
        """Ein Wunsch (zählt) oder ein Urteil (gut = +1 gefällt, −1 gefällt nicht) zu einer Richtung, einem Titel, einer
        Playlist oder einem Sender. art: richtung | titel | liste | radio."""
        name = " ".join((name or "").split())[:120]
        if self.gast or not person or person == "?" or not name: return None
        with self.sperre:
            l = self.d["musik"].setdefault(person, [])
            e = next((x for x in l if x["art"] == art and x["name"].lower() == name.lower()), None)
            if e is None:
                e = {"art": art, "name": name, "dienst": dienst or "", "adresse": adresse or "", "n": 0, "gut": 0, "t": 0.0}; l.append(e)
            if gut: e["gut"] = max(-3, min(5, e["gut"] + gut))
            else: e["n"] += 1
            if dienst: e["dienst"] = dienst
            if adresse: e["adresse"] = adresse
            e["t"] = time.time()
            self.d["musik"][person] = sorted(l, key=lambda x: -x["t"])[:60]
            self._sichern(); return dict(e)

    def musik_von(self, person, n=5):
        """Was dieser Mensch gern hört, das Liebste zuerst (Wünsche zählen einfach, „gefällt mir“ dreifach). Abgelehntes fehlt."""
        with self.sperre:
            l = [dict(x) for x in self.d["musik"].get(person, []) if x["gut"] >= 0 and x["n"] + 3 * x["gut"] > 0]
        return sorted(l, key=lambda x: (-(x["n"] + 3 * x["gut"]), -x["t"]))[:n]

    def musik_abgelehnt(self, person):
        with self.sperre:
            return {x["name"].lower() for x in self.d["musik"].get(person, []) if x["gut"] < 0}

    def heute(self, jetzt=None):
        jetzt = time.time() if jetzt is None else jetzt
        lt = time.localtime(jetzt)
        ende = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + 1, 0, 0, 0, 0, 0, -1))
        return [e for e in self.offene() if e["t"] < ende]

    def kurz(self, jetzt=None):
        """Für das Dashboard: offene Termine, wartende Nachrichten (ohne Wortlaut: nur wer für wen), Listen."""
        jetzt = time.time() if jetzt is None else jetzt
        with self.sperre:
            return {"termine": [{"id": e["id"], "art": e["art"], "wann": time.strftime("%d.%m. %H:%M", time.localtime(e["t"])), "in_s": int(e["t"] - jetzt), "text": e["text"],
                                 "fuer": e.get("fuer"), "gemeldet": bool(e["gemeldet"])} for e in self.offene()],
                    "nachrichten": [{"an": e["an"], "von": e["von"], "seit": time.strftime("%d.%m. %H:%M", time.localtime(e["t"]))} for e in self.d["nachrichten"] if not e["ausgerichtet"]],
                    "listen": {k: self.liste(k) for k in LISTEN},
                    "musik": {p_: [{"name": x["name"], "art": x["art"], "n": x["n"], "gut": x["gut"]} for x in self.musik_von(p_, 4)] for p_ in sorted(self.d["musik"]) if self.musik_von(p_, 1)}}


if __name__ == "__main__":
    import sys
    for satz in sys.argv[1:] or ["Momo, weck mich in 20 Minuten", "Erinner mich um drei an den Anruf", "Erinner Lea um sechs ans Essen", "Stell einen Timer auf zehn Minuten",
                                 "Setz Milch und Eier auf die Einkaufsliste", "Sag Paul, wenn er kommt, dass das Essen im Kühlschrank steht", "Was steht heute an?"]:
        b = befehl(satz)
        if b and b.get("t"): b["wann"] = zeit_wort(b["t"])
        print(f"{satz!r}\n   → {b}")
