#!/usr/bin/env python3
"""beziehung.py – Persönlichkeit, die wächst (Soll N-2): Wie gut Momo einen Menschen kennt und was sie zusammen erlebt haben.

Soll: „Vorlieben, Eigenheiten und gemeinsame Erlebnisse je Mensch prägen Ton und Verhalten über
Wochen (heute: Laune des Tages). Abnahme: Nach zwei Wochen nennt Momo von sich aus etwas Gemeinsames, das stimmt.“

Je Mensch, den Momo beim Namen kennt, hält er fest: seit wann sie sich kennen, an wie vielen Tagen sie geredet haben, wie viele
Wortwechsel es waren und was sie zusammen gemacht haben (eine Unterrichts-Stunde, ein Spiel, ein Rezept, ein Tier vorgestellt).
Daraus entstehen zwei Dinge:
  - eine Stufe der Vertrautheit (neu, bekannt, vertraut, eng), die als Hinweis in Momos Lage steht und seinen Ton prägt;
  - höchstens einmal am Tag bei der Begrüßung ein Satz über etwas Gemeinsames. Er wird aus dem festgehaltenen Erlebnis gebaut,
    nicht von einem Sprachmodell erfunden, und stimmt deshalb.
Vorlieben und Eigenheiten stehen wie bisher im Gedächtnis (wiki.py). Die Datei beziehung.json liegt auf dem Roboter; im Gäste-
und im Vorführ-Modus wird nichts festgehalten; „Momo, vergiss mich“ löscht auch das hier.
"""
import json
import os
import threading
import time

DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "beziehung.json")
ERLEBNISSE_MAX = 60
STUFEN = ("neu", "bekannt", "vertraut", "eng")
# Schwellen: (Tage mit Gespräch, Wortwechsel). Wer eine davon erreicht, steigt auf. MESSEN: nach den ersten Wochen nachstellen.
AB = {"bekannt": (3, 40), "vertraut": (10, 250), "eng": (30, 1000)}
TON = {"neu": "Ihr kennt euch erst seit Kurzem: sei freundlich und neugierig, frag nach, was {n} mag.",
       "bekannt": "Ihr kennt euch seit {tage} Tagen mit Gesprächen: du darfst lockerer sein und auf Früheres zurückkommen.",
       "vertraut": "Ihr seid vertraut ({tage} Tage mit Gesprächen seit {seit}): sprich wie mit einem guten Freund, du darfst necken und auf Gemeinsames anspielen.",
       "eng": "Ihr kennt euch lange und gut ({tage} Tage mit Gesprächen seit {seit}): sehr vertraut, kurze Sätze reichen, eure eigenen Witze sind erlaubt."}
ERINNERN_AB_S = 20 * 3600          # so alt muss ein Erlebnis sein, bevor Momo daran erinnert
ERINNERN_PAUSE_TAGE = 14           # an dasselbe Erlebnis erinnert er frühestens nach so vielen Tagen wieder


def wann_wort(t, jetzt=None):
    """Zeitpunkt als Wort aus heutiger Sicht: „heute“, „gestern“, „vorgestern“, „vor vier Tagen“, „letzte Woche“, „vor drei Wochen“."""
    jetzt = jetzt or time.time()
    tage = (time.mktime(time.localtime(jetzt)[:3] + (0, 0, 0, 0, 0, -1)) - time.mktime(time.localtime(t)[:3] + (0, 0, 0, 0, 0, -1))) / 86400
    tage = int(round(tage))
    zahl = ["null", "einem", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf"]
    if tage <= 0: return "heute"
    if tage == 1: return "gestern"
    if tage == 2: return "vorgestern"
    if tage < 7: return f"vor {zahl[tage]} Tagen"
    if tage < 14: return "letzte Woche"
    w = tage // 7
    if w <= 12: return f"vor {zahl[w]} Wochen"
    return "vor ein paar Monaten"


class Beziehung:
    def __init__(self, pfad=None):
        self.pfad, self.l, self.d, self.schmutzig = pfad or DATEI, threading.Lock(), None, 0

    def _laden(self):
        if self.d is None:
            try:
                d = json.load(open(self.pfad, encoding="utf-8"))
                self.d = d if isinstance(d, dict) else {}
            except Exception:
                self.d = {}
        return self.d

    def sichern(self, sofort=True):
        with self.l:
            if self.d is None or (not sofort and self.schmutzig < 10): return
            self.schmutzig = 0
            try:
                os.makedirs(os.path.dirname(self.pfad) or ".", exist_ok=True)
                tmp = self.pfad + ".neu"
                json.dump(self.d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                os.replace(tmp, self.pfad)
            except OSError as e:
                print("  Beziehung: Sichern nicht möglich:", repr(e)[:80])

    def _p(self, person, jetzt):
        return self._laden().setdefault(person, {"seit": time.strftime("%d.%m.%Y", time.localtime(jetzt)), "tage": [], "saetze": 0, "erlebnisse": [], "erinnert": ""})

    def kontakt(self, person, jetzt=None):
        """Ein Wortwechsel mit diesem Menschen. Gesichert wird beim ersten des Tages und dann alle zehn."""
        if not person or person == "?": return
        jetzt = jetzt or time.time()
        with self.l:
            p = self._p(person, jetzt)
            tag = time.strftime("%Y-%m-%d", time.localtime(jetzt))
            neu_tag = tag not in p["tage"]
            if neu_tag: p["tage"] = (p["tage"] + [tag])[-400:]
            p["saetze"] += 1; self.schmutzig += 1
        self.sichern(sofort=neu_tag)

    def erlebnis(self, person, text, jetzt=None):
        """Etwas Gemeinsames festhalten. text ist ein Halbsatz, der hinter eine Zeitangabe passt: „haben wir Spanisch geübt“,
        „hast du mir Coco vorgestellt“. Dasselbe am selben Tag zählt einmal. → True, wenn neu."""
        text = " ".join((text or "").split())[:120]
        if not person or person == "?" or not text: return False
        jetzt = jetzt or time.time()
        with self.l:
            p = self._p(person, jetzt)
            tag = time.strftime("%Y-%m-%d", time.localtime(jetzt))
            if any(e["text"] == text and time.strftime("%Y-%m-%d", time.localtime(e["t"])) == tag for e in p["erlebnisse"]): return False
            p["erlebnisse"] = (p["erlebnisse"] + [{"t": int(jetzt), "text": text, "genannt": 0}])[-ERLEBNISSE_MAX:]
        self.sichern()
        return True

    def stand(self, person):
        """→ {"seit", "tage", "saetze", "stufe", "erlebnisse"} oder None, wenn Momo den Menschen hier nicht kennt."""
        p = self._laden().get(person or "")
        if not p: return None
        tage, saetze, stufe = len(p["tage"]), int(p["saetze"]), "neu"
        for s in STUFEN[1:]:
            if tage >= AB[s][0] or saetze >= AB[s][1]: stufe = s
        return {"seit": p["seit"], "tage": tage, "saetze": saetze, "stufe": stufe, "erlebnisse": list(p["erlebnisse"])}

    def hinweis(self, person, jetzt=None):
        """Zeile für Momos Lage: wie vertraut er mit dem Menschen ist und was sie zuletzt zusammen gemacht haben. "" ohne Stand."""
        st = self.stand(person)
        if not st: return ""
        jetzt = jetzt or time.time()
        t = TON[st["stufe"]].format(n=person, tage=st["tage"], seit=st["seit"])
        letzte = st["erlebnisse"][-3:]
        if letzte: t += f" Gemeinsam erlebt (so würdest du es {person} sagen): " + "; ".join(f"„{wann_wort(e['t'], jetzt)} {e['text']}“" for e in reversed(letzte)) + "."
        return t

    def erinnerung(self, person, jetzt=None):
        """Bei der Begrüßung, höchstens einmal am Tag und erst ab Stufe „bekannt“: ein Satz über etwas Gemeinsames, das mindestens einen
        knappen Tag her ist und an das er zuletzt vor über zwei Wochen erinnert hat. → Satz oder None."""
        jetzt = jetzt or time.time()
        st = self.stand(person)
        if not st or st["stufe"] == "neu": return None
        with self.l:
            p = self.d[person]
            heute = time.strftime("%Y-%m-%d", time.localtime(jetzt))
            if p.get("erinnert") == heute: return None
            kand = [e for e in p["erlebnisse"] if jetzt - e["t"] >= ERINNERN_AB_S and jetzt - e.get("genannt", 0) >= ERINNERN_PAUSE_TAGE * 86400]
            if not kand: return None
            e = kand[-1]                                     # das jüngste, das passt
            e["genannt"] = int(jetzt); p["erinnert"] = heute
            wann = wann_wort(e["t"], jetzt)
            satz = f"Weißt du noch? {wann[0].upper() + wann[1:]} {e['text']}."
        self.sichern()
        return satz

    def umbenennen(self, alt, neu):
        """Derselbe Mensch unter dem richtigen Namen; nichts wird gelöscht. → True, wenn umbenannt."""
        with self.l:
            d = self._laden()
            key = next((k for k in d if k.lower() == (alt or "").strip().lower()), None)
            if key is None or not (neu or "").strip() or any(k.lower() == neu.strip().lower() for k in d): return False
            neu_d = {(neu.strip() if k == key else k): v for k, v in d.items()}
            d.clear(); d.update(neu_d)
        self.sichern()
        return True

    def vergessen(self, person):
        with self.l:
            d = self._laden()
            key = next((k for k in d if k.lower() == (person or "").strip().lower()), None)
            if key is None: return False
            del d[key]
        self.sichern()
        return True
