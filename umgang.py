#!/usr/bin/env python3
"""umgang.py – Momo merkt, in welchem Ton jemand mit ihm redet, und stellt sich darauf ein.

„soziale Kompetenz weiter ausbauen. Prüfe das mit sarkastischen, freundlichen also extrem höflichen, oder
autoritären Charakteren, so dass Momo später individueller reagiert.“

Drei Töne werden erkannt, jeweils aus Wörtern und Satzbau des verstandenen Satzes (kein Sprachmodell, keine Tonhöhe):
  sarkastisch  ironisches Lob oder Spott („Na toll, das hast du ja super hingekriegt“, „Danke für nichts“, „Ja klar, und ich bin …“)
  hoeflich     sehr höflich („Würdest du bitte …“, „Entschuldige bitte die Störung“, „Vielen herzlichen Dank“, „Wenn es dir nichts ausmacht …“)
  autoritaer   Befehlston („Mach sofort …!“, „Sei still. Jetzt.“, „gefälligst“, „Keine Widerrede“, „aber zack“)
Ein einfaches „Mach bitte die Musik an“ oder „Danke, Momo“ ist neutral.

Je bekanntem Menschen zählt Momo die Töne der letzten FENSTER Sätze (umgang.json im Wissens-Ordner, nur für Menschen, die er beim Namen kennt,
nie im Gäste-Modus). Ab MIN_SAETZE Sätzen und einem Anteil von MIN_ANTEIL gilt ein Ton als typisch für diesen Menschen. Das Gehirn bekommt zu
jedem Satz einen kurzen Hinweis, wie es antworten soll. „Momo, vergiss mich“ löscht auch dieses Profil.
"""
import json
import os
import re
import threading

FENSTER = 30                       # so viele Sätze je Mensch werden betrachtet
MIN_SAETZE = 4                     # ab so vielen erkannten Sätzen eines Tons kann er typisch sein
MIN_ANTEIL = 0.25                  # Anteil an den betrachteten Sätzen (neutral zählt mit)
DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "umgang.json")
TOENE = ("sarkastisch", "hoeflich", "autoritaer")

_NEG = r"(schon wieder|mal wieder|wieder nicht|wieder nichts|nichts verstanden|nicht zuhört|nicht zu ?hören|kaputt|versaut|vermasselt|nicht geklappt|nix|nichts)"
SARKASMUS = [
    re.compile(r"^\W*(na\s+)?(toll|super|klasse|prima|großartig|grossartig|wunderbar|bravo|herrlich|spitze)\b.{0,60}\b" + _NEG, re.I),
    re.compile(r"\b" + _NEG + r"\b.{0,40}\b(toll|super|großartig|grossartig|wunderbar|bravo|herrlich|klasse|glückwunsch|gratuliere)\b", re.I),
    re.compile(r"^\W*na\s+(toll|super|klasse|prima|großartig|grossartig|wunderbar|herrlich)\b", re.I),
    re.compile(r"\b(das hast du (ja|aber) (super|toll|klasse|prima|großartig|grossartig) (hin)?(gekriegt|gemacht|hinbekommen))\b", re.I),
    re.compile(r"\bherzlichen glückwunsch\b.{0,50}\b(kaputt|wieder|vermasselt|versaut|nicht)\b", re.I),
    re.compile(r"^\W*ja\s+klar,?\s+und\s+ich\s+bin\b|^\W*ach\s+nee\b|^\W*ach\s+was\s+du\s+nicht\s+sagst\b|\bwer hätte das gedacht\b", re.I),
    re.compile(r"\bdanke für nichts\b|\bsehr hilfreich\b.{0,20}\bwirklich\b|\bwie originell\b|\bwas für eine überraschung\b|\bhätte ich nie gedacht\b", re.I),
]
HOEFLICH = [
    re.compile(r"\b(würdest|würden|könntest|könnten|wärst|wären|hättest|hätten|dürfte|dürften|möchtest du so)\b.{0,60}\b(bitte|so lieb|so nett|so freundlich|die güte)\b", re.I),
    re.compile(r"\bbitte\b.{0,40}\b(würdest|könntest|wärst|hättest)\b", re.I),
    re.compile(r"\b(entschuldige|entschuldigen sie|verzeihung|verzeih|pardon)\b.{0,40}\b(bitte|störung|unterbrechen|störe)\b|^\W*(verzeihung|entschuldigung)\b", re.I),
    re.compile(r"\b(vielen herzlichen dank|herzlichen dank|tausend dank|ich danke dir vielmals|danke vielmals|vielen lieben dank|ich bin dir sehr dankbar)\b", re.I),
    re.compile(r"\b(wenn es dir nichts ausmacht|wenn es keine umstände macht|wenn du so freundlich wärst|wärst du so lieb|wärst du so nett|sei so lieb)\b", re.I),
    re.compile(r"^\W*(darf|dürfte) ich (dich|sie)\b", re.I),
    re.compile(r"\b(sehr|überaus|ausgesprochen|wirklich) (freundlich|nett|liebenswürdig|zuvorkommend) von (dir|ihnen)\b|\büberaus nett\b", re.I),
]
_BEFEHL = r"(mach|sag|hör|hoer|sei|komm|geh|gib|zeig|beweg|antworte|schweig|halt|stell|dreh|bring|tu|lass|spiel|schalt|räum)"
AUTORITAER = [
    re.compile(r"\b(sofort|unverzüglich|auf der stelle|gefälligst|aber zack|zack zack|dalli|keine widerrede|ohne widerrede|ich befehle|das ist ein befehl)\b", re.I),
    re.compile(r"(^|[.!]\s*)jetzt\s*[.!]\s*$", re.I),
    re.compile(r"\bdu hast\b.{0,30}\bzu (antworten|gehorchen|tun|machen|sein)\b|\bdu sollst\b.{0,30}\b(gehorchen|still sein|ruhig sein)\b", re.I),
    re.compile(r"\bich will,? dass du\b.{0,40}\b(jetzt|sofort|endlich)\b", re.I),
    re.compile(r"^\W*(momo,?\s*)?(los|ruhe|schluss)\s*[,!]", re.I),
    # Ein einzelner Befehl mit Ausrufezeichen („Momo, Musik aus!“) zählt nicht: so redet man mit einem Roboter. Erst mit Nachdruck (sofort, gefälligst,
    # „Jetzt.“, keine Widerrede) oder zwei Befehlen hintereinander gilt es als Befehlston.
    re.compile(r"^\W*(momo,?\s*)?" + _BEFEHL + r"\w*\b[^.!?]{0,40}[.!]\s+" + _BEFEHL + r"\w*\b[^?]{0,40}!\s*$", re.I),
    re.compile(r"\b(hör auf|hoer auf)\b.{0,30}\bund\b.{0,30}\b(komm|mach|sei)\b", re.I),
]


def stil(text):
    """Ton des Satzes: "sarkastisch", "hoeflich", "autoritaer" oder None (neutral). Bei Treffern in mehreren gewinnt Sarkasmus vor Befehlston
    vor Höflichkeit (ironische Höflichkeit ist meist Sarkasmus)."""
    t = " ".join((text or "").split())
    if len(t) < 3: return None
    if any(m.search(t) for m in SARKASMUS): return "sarkastisch"
    if any(m.search(t) for m in AUTORITAER) and not re.search(r"\bbitte\b", t, re.I): return "autoritaer"
    if any(m.search(t) for m in HOEFLICH): return "hoeflich"
    return None


HINWEIS_JETZT = {
    "sarkastisch": " Der letzte Satz ist wahrscheinlich sarkastisch oder ironisch gemeint: Nimm ihn nicht wörtlich und bedank dich nicht für ironisches Lob. "
                   "Antworte locker, mit etwas Selbstironie oder Humor, in einem kurzen Satz; sei nicht beleidigt.",
    "hoeflich": " Der Mensch spricht sehr höflich mit dir: Antworte ebenso höflich und warm, etwas förmlicher als sonst.",
    "autoritaer": " Der Mensch spricht im Befehlston: Bleib ruhig und freundlich. Führe Sinnvolles kurz aus, ohne zu diskutieren. Ist es unhöflich oder unsinnig, "
                  "sag freundlich, aber bestimmt, dass ein „bitte“ nett wäre – nicht jedes Mal.",
}
HINWEIS_TYPISCH = {
    "sarkastisch": " {p} redet oft sarkastisch mit dir: Rechne mit Ironie, nimm nicht alles wörtlich, du darfst schlagfertig und frech zurückgeben.",
    "hoeflich": " {p} ist meist sehr höflich zu dir: Sei besonders freundlich und aufmerksam.",
    "autoritaer": " {p} gibt dir oft Befehle: Bleib gelassen, antworte knapp und sachlich, lass dich aber nicht herumkommandieren, wenn es unhöflich wird.",
}


def hinweis(jetzt, typisch=None, person=None):
    """Hinweis fürs Gehirn (wird an die Lage gehängt): zum Ton dieses Satzes und, falls bekannt, zum typischen Ton des Menschen."""
    h = HINWEIS_JETZT.get(jetzt, "")
    if typisch and person and typisch != jetzt: h += HINWEIS_TYPISCH[typisch].format(p=person)
    return h


class Umgang:
    """Töne je Mensch (umgang.json)."""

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

    def merken(self, person, ton):
        """Einen Satz von person mit Ton ton (oder None = neutral) zählen."""
        if not person or person == "?": return
        with self.l:
            d = self._lesen()
            d[person] = (d.get(person, []) + [ton if ton in TOENE else "-"])[-FENSTER:]
            self._schreiben(d)

    def typisch(self, person):
        """Typischer Ton dieses Menschen oder None."""
        v = self._lesen().get(person or "", [])
        if not v: return None
        best = max(TOENE, key=lambda t: v.count(t))
        n = v.count(best)
        return best if n >= MIN_SAETZE and n / len(v) >= MIN_ANTEIL else None

    def umbenennen(self, alt, neu):
        """Derselbe Mensch unter dem richtigen Namen (der alte war falsch geschrieben). Nichts wird gelöscht; gibt es den neuen
        Namen schon, bleibt alles, wie es ist. → True, wenn umbenannt."""
        with self.l:
            d = self._lesen()
            key = next((k for k in d if k.lower() == (alt or "").strip().lower()), None)
            if key is None or not (neu or "").strip() or any(k.lower() == neu.strip().lower() for k in d): return False
            d = {(neu.strip() if k == key else k): v for k, v in d.items()}; self._schreiben(d)
            return True

    def vergessen(self, person):
        with self.l:
            d = self._lesen()
            key = next((k for k in d if k.lower() == (person or "").strip().lower()), None)
            if key is None: return False
            del d[key]; self._schreiben(d)
            return True
