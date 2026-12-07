#!/usr/bin/env python3
"""profil.py – Personenprofil: Alter, Kind, er/sie, Rolle und beobachtete Eigenheiten je bekanntem Menschen oder Tier.

„Er muss sich auch Alter und Geschlecht von Personen oder Tieren merken, oder nachfragen, damit er das weiß.
mit einem Kind spricht Momo in einfacheren, kürzeren Sätzen; als Eigenheit beobachtet er „Handy in der Hand“; ansprechen darf er sie
selten und freundlich (höchstens einmal am Tag, nie belehrend), bei Kindern nie.

gefragt (gespraech.py, einmal, nur bei Bekannten). Aus dem Gesicht schätzt er nichts. Das Alter wird mit dem Tag gespeichert, an dem
es gesagt wurde, und wächst mit.

Datenschutz: nur für Menschen, die Momo beim Namen kennt (Gesicht oder Stimme mit Einwilligung) und für vorgestellte Tiere; nie im
Gäste-Modus (prüft gespraech.py). Die Datei profil.json liegt im Wissens-Ordner auf dem Roboter; „Momo, vergiss mich“ löscht das
Profil mit. Die Gedächtnis-Seite zeigt es im Steckbrief.
"""
import datetime
import json
import os
import re
import threading

DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "profil.json")
KIND_BIS = 12                      # unter 12 Jahren gilt jemand als Kind
FRAGE_PAUSE_TAGE = 7               # dieselbe Frage an denselben Menschen frühestens nach so vielen Tagen wieder (wenn keine Antwort kam)
EIGEN_TAGE, EIGEN_FENSTER = 3, 14  # an so vielen verschiedenen Tagen in so vielen Tagen beobachtet → Eigenheit (MESSEN)
EIGEN_BEHALTEN = 30                # Tage, die eine Beobachtung behalten wird

try:
    from alltag import zahl as _zahl
except Exception:                  # alltag.py liegt daneben; ohne ihn nur Ziffern
    def _zahl(w):
        return float(w) if re.fullmatch(r"\d+", w or "") else None

_ROLLE_G = {"sohn": "m", "tochter": "w", "bruder": "m", "schwester": "w", "frau": "w", "mann": "m", "freund": "m", "freundin": "w",
            "mutter": "w", "vater": "m", "mama": "w", "papa": "m", "oma": "w", "opa": "m", "neffe": "m", "nichte": "w", "enkel": "m",
            "enkelin": "w", "cousin": "m", "cousine": "w", "partner": "m", "partnerin": "w", "onkel": "m", "tante": "w"}
_MENSCH_G = {"junge": "m", "mädchen": "w", "mann": "m", "frau": "w"}
_TIER_G = {"männchen": "m", "weibchen": "w", "hündin": "w", "rüde": "m", "kater": "m", "kätzin": "w", "henne": "w", "hahn": "m",
           "stute": "w", "hengst": "m"}
_FUELL = r"(?:jetzt |schon |erst |gerade |inzwischen |noch |doch |ungefähr |etwa |fast )*"
_ZAHL = r"(?P<z>\d{1,3}|[a-zäöüß]+)"
_ENDE = r"(?P<j>\s+jahre?(?:\s+alt)?)?(?=\s*(?:[.!,;?]|$|\bund\b|\baber\b))"
ICH_ALTER = re.compile(r"\bich bin " + _FUELL + _ZAHL + _ENDE, re.I)
NAME_ALTER = re.compile(r"\b(?P<n>[\wäöüß]+) ist " + _FUELL + _ZAHL + _ENDE, re.I)
KIND = re.compile(r"\b(?P<n>[\wäöüß]+) (?:ist|bin) " + _FUELL + r"(?:ein|unser|mein) kind\b", re.I)
ROLLE = re.compile(r"\b(?P<n>[\wäöüß]+) ist (?:mein|meine|unser|unsere) (?P<r>" + "|".join(_ROLLE_G) + r")\b", re.I)
ROLLE_VON = re.compile(r"\b(?P<n>[\wäöüß]+) ist (?:(?:der|die|ein|eine) )?(?P<r>" + "|".join(_ROLLE_G) + r") von (?P<p>[\wäöüß]+)\b"
                       r"|\b(?P<n2>[\wäöüß]+) ist (?P<p2>[\wäöüß]+?)(?:'s|s|') (?P<r2>" + "|".join(_ROLLE_G) + r")\b", re.I)
GESCHLECHT = re.compile(r"\b(?P<n>[\wäöüß]+) (?:ist|bin) (?:ein|eine) (?P<g>" + "|".join(list(_MENSCH_G) + list(_TIER_G)) + r")\b", re.I)


def _alter_wert(z, jahre):
    """Zahlwort oder Ziffern → Alter (0–120) oder None. „ein“/„eine“ zählt nur mit „Jahr“ dahinter."""
    w = (z or "").lower()
    if w in ("ein", "eine", "einen", "einer") and not jahre: return None
    v = _zahl(w)
    if v is None or v != int(v) or not 0 <= v <= 120: return None
    return int(v)


def aussagen(text, sprecher, bekannte=(), tiere=()):
    """Was sagt dieser Satz über das Profil eines bekannten Menschen oder Tieres? → Liste (Name, Feld, Wert), Felder: alter, kind,
    geschlecht ("m"/"w"), rolle. sprecher: wer den Satz gesagt hat (gilt für „ich“ und „mein“). Unbekannte Namen zählen nicht."""
    if not text or not sprecher: return []
    t = re.sub(r"^\W*(?:hey\s+|hallo\s+)?momo\W+", "", " ".join(text.split()), flags=re.I)
    namen = {n.lower(): n for n in list(bekannte) + list(tiere) if n and n != "?"}
    tier_kl = {n.lower() for n in tiere}
    namen.setdefault(sprecher.lower(), sprecher)
    wer = lambda n: sprecher if n.lower() in ("ich",) else namen.get(n.lower())
    r = []
    for m in ICH_ALTER.finditer(t):
        a = _alter_wert(m.group("z"), m.group("j"))
        if a is not None: r.append((sprecher, "alter", a))
    for m in NAME_ALTER.finditer(t):
        n = namen.get(m.group("n").lower())
        a = _alter_wert(m.group("z"), m.group("j"))
        if n and a is not None: r.append((n, "alter", a))
    for m in KIND.finditer(t):
        n = wer(m.group("n"))
        if n and n.lower() not in tier_kl: r.append((n, "kind", True))
    for m in ROLLE.finditer(t):
        n = namen.get(m.group("n").lower()); ro = m.group("r").lower()
        if n and n != sprecher and n.lower() not in tier_kl:
            r += [(n, "rolle", f"{ro.capitalize()} von {sprecher}"), (n, "geschlecht", _ROLLE_G[ro])]
    for m in ROLLE_VON.finditer(t):
        n = namen.get((m.group("n") or m.group("n2")).lower()); ro = (m.group("r") or m.group("r2")).lower()
        p_ = m.group("p") or m.group("p2")
        p = namen.get(p_.lower()) or (namen.get((p_ + "s").lower()) if m.group("p2") else None)
        if n and p and n != p and n.lower() not in tier_kl and p.lower() not in tier_kl:
            r += [(n, "rolle", f"{ro.capitalize()} von {p}"), (n, "geschlecht", _ROLLE_G[ro])]
    for m in GESCHLECHT.finditer(t):
        n = wer(m.group("n")); g = m.group("g").lower()
        if not n: continue
        if n.lower() in tier_kl and g in _TIER_G: r.append((n, "geschlecht", _TIER_G[g]))
        elif n.lower() not in tier_kl and g in _MENSCH_G: r.append((n, "geschlecht", _MENSCH_G[g]))
    aus = []
    for x in r:
        if x not in aus: aus.append(x)
    return aus


def frage(name, feld, art="mensch"):
    """Momos Frage nach einer Lücke im Profil."""
    if art == "tier":
        return f"Wie alt ist {name} eigentlich?" if feld == "alter" else f"Ist {name} ein Männchen oder ein Weibchen?"
    return "Darf ich fragen, wie alt du bist?" if feld == "alter" else "Wenn ich anderen von dir erzähle: Sage ich dann er oder sie?"


def antwort(feld, text):
    """Antwort auf Momos Frage auswerten: Alter (Zahl) oder Geschlecht ("m"/"w"). → None, wenn der Satz es nicht sagt."""
    t = " ".join((text or "").lower().split())
    if feld == "alter":
        w = re.findall(r"[\wäöüß]+", t)
        if len(w) > 8: return None
        for i, x in enumerate(w):
            a = _alter_wert(x, i + 1 < len(w) and w[i + 1].startswith("jahr"))
            if a is not None: return a
        return None
    if feld == "geschlecht":
        w_ = bool(re.search(r"\b(sie|frau|mädchen|weiblich|weibchen|hündin|kätzin|henne|stute)\b", t))
        m_ = bool(re.search(r"\b(er|mann|junge|männlich|männchen|rüde|kater|hahn|hengst)\b", t))
        return "w" if w_ and not m_ else "m" if m_ and not w_ else None
    return None


def _tag(heute=None):
    return heute or datetime.date.today()


class Profil:
    """Profile je Mensch oder Tier (profil.json)."""

    def __init__(self, pfad=None):
        self.pfad, self.l = pfad or DATEI, threading.Lock()

    def _lesen(self):
        try:
            d = json.load(open(self.pfad, encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def _schreiben(self, d):
        os.makedirs(os.path.dirname(self.pfad) or ".", exist_ok=True)
        tmp = self.pfad + ".neu"
        json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(tmp, self.pfad)

    @staticmethod
    def _schluessel(d, name):
        return next((k for k in d if k.lower() == (name or "").strip().lower()), None)

    def daten(self, name):
        d = self._lesen(); k = self._schluessel(d, name)
        return dict(d[k]) if k else {}

    def _aendern(self, name, f, art=None):
        if not name or name == "?": return False
        with self.l:
            d = self._lesen(); k = self._schluessel(d, name) or name.strip()
            e = d.get(k, {})
            if art and not e.get("art"): e["art"] = art
            neu = f(e)
            d[k] = e; self._schreiben(d)
            return neu

    def setzen(self, name, feld, wert, art="mensch", heute=None):
        """Feld setzen: alter (Zahl; mit dem heutigen Tag gespeichert), kind (bool), geschlecht ("m"/"w"), rolle (Text)."""
        def f(e):
            alt = dict(e)
            if feld == "alter":
                e["alter"], e["alter_am"] = int(wert), _tag(heute).isoformat(); e.pop("kind", None)
            elif feld in ("kind", "geschlecht", "rolle"):
                e[feld] = wert
            e.get("gefragt", {}).pop(feld, None)
            return e != alt
        return self._aendern(name, f, art)

    def alter(self, name, heute=None):
        e = self.daten(name)
        if "alter" not in e: return None
        try: tage = (_tag(heute) - datetime.date.fromisoformat(e["alter_am"])).days
        except Exception: tage = 0
        return int(e["alter"]) + max(0, int(tage // 365.25))

    def ist_kind(self, name, heute=None):
        """True / False, oder None, wenn Momo es nicht weiß."""
        a = self.alter(name, heute)
        if a is not None: return a < KIND_BIS
        return True if self.daten(name).get("kind") else None

    def pronomen(self, name):
        return {"m": "er", "w": "sie"}.get(self.daten(name).get("geschlecht"))

    def luecke(self, name, art="mensch", heute=None):
        """Was fehlt im Profil und darf jetzt gefragt werden? → "alter", "geschlecht" oder None."""
        e = self.daten(name); h = _tag(heute)
        for feld in ("alter", "geschlecht"):
            if feld == "alter" and "alter" in e: continue
            if feld == "geschlecht" and e.get("geschlecht"): continue
            g = e.get("gefragt", {}).get(feld)
            try:
                if g and (h - datetime.date.fromisoformat(g)).days < FRAGE_PAUSE_TAGE: continue
            except Exception: pass
            return feld
        return None

    def gefragt(self, name, feld, heute=None):
        def f(e):
            e.setdefault("gefragt", {})[feld] = _tag(heute).isoformat(); return True
        return self._aendern(name, f)

    def handy(self, name, heute=None):
        """Handy bei diesem Menschen gesehen (je Tag einmal gezählt)."""
        h = _tag(heute)
        def f(e):
            tage = {t for t in e.get("handy", []) if self._alter_tage(t, h) <= EIGEN_BEHALTEN} | {h.isoformat()}
            e["handy"] = sorted(tage); return True
        return self._aendern(name, f)

    @staticmethod
    def _alter_tage(t, h):
        try: return (h - datetime.date.fromisoformat(t)).days
        except Exception: return 10 ** 6

    def eigenheiten(self, name, heute=None):
        h = _tag(heute)
        tage = [t for t in self.daten(name).get("handy", []) if 0 <= self._alter_tage(t, h) < EIGEN_FENSTER]
        return ["hat oft das Handy in der Hand"] if len(tage) >= EIGEN_TAGE else []

    def erwaehnen_darf(self, name, heute=None):
        """Darf Momo eine Eigenheit heute von sich aus ansprechen? Höchstens einmal am Tag, nie bei Kindern. Merkt sich die Erlaubnis."""
        if self.ist_kind(name, heute) or not self.eigenheiten(name, heute): return False
        h = _tag(heute).isoformat()
        if self.daten(name).get("erwaehnt") == h: return False
        def f(e):
            e["erwaehnt"] = h; return True
        return self._aendern(name, f)

    def hinweis(self, name, heute=None, eigenheit=False, gegenueber=True):
        """Hinweis fürs Gehirn (an die Lage gehängt). gegenueber: Momo spricht gerade mit diesem Menschen."""
        e = self.daten(name)
        if not e: return ""
        a, kind, pr, ro = self.alter(name, heute), self.ist_kind(name, heute), self.pronomen(name), e.get("rolle")
        info = [x for x in ((f"{a} Jahre" if a is not None else ""), ro or "", (f"„{pr}“" if pr else "")) if x]
        h = ""
        if gegenueber and kind and e.get("art", "mensch") == "mensch":
            h = (f" Du sprichst mit {name}, einem Kind" + (f" ({', '.join(info)})" if info else "") + ": Antworte in einfachen, kurzen Sätzen "
                 "und erkläre Schwieriges mit einfachen Beispielen.")
        elif info or kind:
            h = f" Über {name}: " + ", ".join((["Kind"] if kind else []) + info) + "."
        if eigenheit and gegenueber and self.erwaehnen_darf(name, heute):
            h += (f" {name} {self.eigenheiten(name, heute)[0]}; wenn es passt, darfst du das heute einmal locker und freundlich ansprechen, "
                  "nie belehrend.")
        return h

    def zeilen(self, name, heute=None):
        """Kurze Zeilen für den Steckbrief der Gedächtnis-Seite."""
        e = self.daten(name)
        if not e: return []
        a, kind, pr = self.alter(name, heute), self.ist_kind(name, heute), self.pronomen(name)
        z = ([f"{a} Jahre"] if a is not None else []) + (["Kind"] if kind else []) + ([pr] if pr else []) + ([e["rolle"]] if e.get("rolle") else [])
        return z + self.eigenheiten(name, heute)

    def umbenennen(self, alt, neu):
        """Derselbe Mensch unter dem richtigen Namen (der alte war falsch geschrieben). Nichts wird gelöscht; gibt es den neuen
        Namen schon, bleibt alles, wie es ist. → True, wenn umbenannt."""
        with self.l:
            d = self._lesen()
            key = next((k for k in d if k.lower() == (alt or "").strip().lower()), None)
            if key is None or not (neu or "").strip() or any(k.lower() == neu.strip().lower() for k in d): return False
            d = {(neu.strip() if k == key else k): v for k, v in d.items()}; self._schreiben(d)
            return True

    def vergessen(self, name):
        with self.l:
            d = self._lesen(); k = self._schluessel(d, name)
            if k is None: return False
            del d[k]; self._schreiben(d)
            return True
