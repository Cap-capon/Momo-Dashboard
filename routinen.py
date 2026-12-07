#!/usr/bin/env python3
"""routinen.py – Tagesroutinen von sich aus (Soll N-3): morgens sagen, was ansteht, abends kurz zusammenfassen.

Nur für Menschen, die es wollen („Momo, Morgenroutine an“, „Momo, fass mir abends den Tag zusammen“, „Momo, Tagesroutine aus“),
höchstens einmal am Morgen und einmal am Abend, und nur, wenn Momo den Menschen dabei begrüßt (er also da ist). Gespeichert wird
je Mensch: welche Routine er will und an welchem Tag sie zuletzt lief (routinen.json auf dem Roboter).
"""
import json
import os
import re
import threading
import time

DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "routinen.json")
MORGEN, ABEND = (5, 11), (18, 23)       # Stunden: von (einschließlich) bis (ausschließlich)
_WORT = re.compile(r"\b(morgen|abend|tages)[- ]?routinen?\b|\broutinen?\b"
                   r"|\b(morgens|jeden morgen|abends|jeden abend)\b.{0,50}\b(überblick|ueberblick|was ansteht|was anliegt|ansteht|begrüß\w*|begruess\w*|zusammen\w*|sag\w* mir)\b"
                   r"|\b(sag|erzähl|erzaehl|fass)\w* mir\b.{0,30}\b(morgens|jeden morgen|abends|jeden abend)\b", re.I)
_AUS = re.compile(r"\b(aus|ausschalten|nicht mehr|keine|kein|stopp?|abschalten|lass das|hör auf|hoer auf|beend\w*)\b", re.I)


def befehl(text):
    """„Momo, Morgenroutine an“ → ("an", "morgen"). Teile: "morgen", "abend", "beide". None, wenn es kein Routinen-Satz ist."""
    if not text or not _WORT.search(text): return None
    t = text.lower()
    # Das Wort „Routine“ allein reicht nicht („Meine Routine am Morgen ist Kaffee“): es braucht an oder aus dazu
    if re.search(r"routine", t) and not re.search(r"\b(an|ein|anschalten|einschalten|aktivier\w*|start\w*|möchte|moechte|will|bitte)\b", t) and not _AUS.search(t): return None
    morgen = bool(re.search(r"\bmorgen[- ]?routine|\bmorgens\b|\bjeden morgen\b", t)); abend = bool(re.search(r"\babend[- ]?routine|\babends\b|\bjeden abend\b", t))
    teil = "morgen" if morgen and not abend else "abend" if abend and not morgen else "beide"
    return ("aus" if _AUS.search(t) else "an"), teil


class Routinen:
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
        json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        os.replace(tmp, self.pfad)

    def setzen(self, person, teil, an):
        if not person: return {}
        with self.l:
            d = self._lesen(); p = d.setdefault(person, {})
            for k in (("morgen", "abend") if teil == "beide" else (teil,)): p[k] = bool(an)
            self._schreiben(d)
            return {k: bool(p.get(k)) for k in ("morgen", "abend")}

    def will(self, person):
        p = self._lesen().get(person or "", {})
        return {k: bool(p.get(k)) for k in ("morgen", "abend")}

    def faellig(self, person, jetzt=None):
        """Welche Routine ist jetzt für diesen Menschen dran? → "morgen", "abend" oder None (will er nicht, falsche Tageszeit, heute schon gelaufen)."""
        if not person: return None
        lt = time.localtime(jetzt)
        teil = "morgen" if MORGEN[0] <= lt.tm_hour < MORGEN[1] else "abend" if ABEND[0] <= lt.tm_hour < ABEND[1] else None
        p = self._lesen().get(person, {})
        if not teil or not p.get(teil): return None
        return None if p.get("zuletzt_" + teil) == time.strftime("%d.%m.%Y", lt) else teil

    def erledigt(self, person, teil, jetzt=None):
        with self.l:
            d = self._lesen()
            if person in d:
                d[person]["zuletzt_" + teil] = time.strftime("%d.%m.%Y", time.localtime(jetzt)); self._schreiben(d)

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
