#!/usr/bin/env python3
"""unterricht.py – Momo unterrichtet: Englisch, Spanisch, Vietnamesisch, Deutsch, Rechnen und Lesen.

„Vietnamesisch, Spanisch und Englisch. Muss er aber auch langsam sprechen, wenn er das unterrichtet.
Also hier muss er auf das jeweilige Level eingehen und seinen Unterrichtsablauf anpassen. Je nach Skill. Native Speaker kann er

Hier steht alles, was sich ohne Roboter prüfen lässt: Fach und Niveau aus einem Satz lesen, das Sprechtempo je Niveau, der
Lernstand je Mensch (Datei auf dem Roboter), die Anweisung an das große Gehirn für eine Sprach- oder Lese-Stunde, das Zerlegen
seiner Antwort in deutsche Teile und Teile in der Zielsprache, und die Rechen-Aufgaben (die rechnet Momo selbst, ohne Sprachmodell).

Gespeichert wird je Mensch und Fach: Niveau, eigenes Tempo, Zahl der Stunden, Datum der letzten Stunde und die zuletzt gelernten
er mit der jeweiligen Person im Unterrichtsstoff war und was wer wann gelernt hat“): Zeitpunkt der letzten Stunde, die laufende Stunde
(nach jedem Schritt gespeichert, damit ein Neustart nichts verliert), die Liste der Stunden (Beginn, Ende, neue Wörter, Wiederholungen,
richtig/falsch), eine Karteikarte je Wort mit Lern- und Fälligkeitsdatum (Abstände ABSTAENDE_TAGE) und das Kapitel im Lehrplan. Nur für Menschen, die Momo beim Namen kennt; im Gäste-Modus nichts. Wer gelöscht werden will
(„Momo, vergiss mich“), verliert auch seinen Lernstand.
"""
import json
import os
import random
import re
import threading
import time

# alle Sprachen, für die Momo eine Stimme hat.
FAECHER = {"en": "Englisch", "es": "Spanisch", "fr": "Französisch", "it": "Italienisch", "pt": "Portugiesisch", "nl": "Niederländisch",
           "vi": "Vietnamesisch", "de": "Deutsch", "rechnen": "Rechnen", "lesen": "Lesen"}
SPRACHEN = ("en", "es", "fr", "it", "pt", "nl", "vi", "de")
NIVEAUS = ("anfaenger", "mittel", "fortgeschritten", "muttersprache")
NIVEAU_NAME = {"anfaenger": "Anfänger", "mittel": "mit Grundkenntnissen", "fortgeschritten": "fortgeschritten", "muttersprache": "Muttersprache"}
# Sprechtempo der Zielsprache je Niveau (1.0 = Momos normales Tempo). MESSEN am Gerät nach Gehör.
TEMPO = {"anfaenger": 0.80, "mittel": 0.90, "fortgeschritten": 1.0, "muttersprache": 1.0}
TEMPO_MIN, TEMPO_MAX, TEMPO_SCHRITT = 0.65, 1.10, 0.08
GELERNT_MAX = 80                   # so viele gelernte Wörter bleiben je Mensch und Fach stehen (die ältesten fallen heraus)
PAUSE_AUS_S = 600.0                # s ohne Satz: die Stunde endet von selbst
VERLAUF_MAX = 60                   # so viele Stunden bleiben je Mensch und Fach in der Liste
# Wiederholen in wachsenden Abständen (Karteikasten): richtig → eine Stufe weiter, falsch → zurück auf Stufe 0 (morgen wieder).
# Abstände in Tagen je Stufe; Stufe 0 = neu gelernt.
ABSTAENDE_TAGE = (1, 2, 4, 7, 15, 30)
KAPITEL_WOERTER = 8                # so viele neue Wörter je Kapitel, dann geht es ins nächste
# Lehrplan je Sprache: Themen in dieser Reihenfolge (Anfänger beginnen vorn; das Gehirn bleibt beim aktuellen Thema)
LEHRPLAN = {
    "en": ["Begrüßen und Vorstellen", "Zahlen von eins bis zwanzig", "Familie", "Essen und Trinken", "Farben und Dinge im Haus", "Uhrzeit und Wochentage",
           "Wetter", "Einkaufen", "Weg und Richtung", "Hobbys und Freizeit", "Schule und Arbeit", "Reisen"],
    "es": ["Begrüßen und Vorstellen", "Zahlen von eins bis zwanzig", "Familie", "Essen und Trinken", "Farben und Dinge im Haus", "Uhrzeit und Wochentage",
           "Wetter", "Einkaufen", "Weg und Richtung", "Hobbys und Freizeit", "Schule und Arbeit", "Reisen"],
    "fr": ["Begrüßen und Vorstellen", "Zahlen von eins bis zwanzig", "Familie", "Essen und Trinken", "Farben und Dinge im Haus", "Uhrzeit und Wochentage",
           "Wetter", "Einkaufen", "Weg und Richtung", "Hobbys und Freizeit", "Schule und Arbeit", "Reisen"],
    "it": ["Begrüßen und Vorstellen", "Zahlen von eins bis zwanzig", "Familie", "Essen und Trinken", "Farben und Dinge im Haus", "Uhrzeit und Wochentage",
           "Wetter", "Einkaufen", "Weg und Richtung", "Hobbys und Freizeit", "Schule und Arbeit", "Reisen"],
    "pt": ["Begrüßen und Vorstellen", "Zahlen von eins bis zwanzig", "Familie", "Essen und Trinken", "Farben und Dinge im Haus", "Uhrzeit und Wochentage",
           "Wetter", "Einkaufen", "Weg und Richtung", "Hobbys und Freizeit", "Schule und Arbeit", "Reisen"],
    "nl": ["Begrüßen und Vorstellen", "Zahlen von eins bis zwanzig", "Familie", "Essen und Trinken", "Farben und Dinge im Haus", "Uhrzeit und Wochentage",
           "Wetter", "Einkaufen", "Weg und Richtung", "Hobbys und Freizeit", "Schule und Arbeit", "Reisen"],
    "vi": ["Begrüßen, Danke und Bitte", "Zahlen von eins bis zehn", "Familie und Anrede", "Essen und Trinken", "Farben und Dinge im Haus", "Uhrzeit und Tage",
           "Wetter", "Einkaufen und Preise", "Weg und Richtung", "Hobbys und Freizeit", "Hà Nội und Reisen"],
    "de": ["Begrüßen und Vorstellen", "Zahlen", "Familie", "Essen und Trinken", "Dinge im Haus", "Uhrzeit und Wochentage", "Wetter", "Einkaufen",
           "Weg und Richtung", "Arzt und Gesundheit", "Arbeit", "Behörden und Formulare"],
}
DATEI = os.path.join(os.environ.get("MOMO_WISSEN", "/opt/momo/wissen"), "lernstand.json")

_FACH_WORT = {
    "en": r"englisch\w*|english|inglés|ingles|tiếng anh",
    "es": r"spanisch\w*|spanish|español|espanol|tiếng tây ban nha",
    "fr": r"französisch\w*|franzoesisch\w*|french|français|francais|tiếng pháp",
    "it": r"italienisch\w*|italian|italiano|tiếng ý",
    "pt": r"portugiesisch\w*|portuguese|português|portugues|tiếng bồ đào nha",
    "nl": r"niederländisch\w*|niederlaendisch\w*|holländisch\w*|dutch|nederlands|tiếng hà lan",
    "vi": r"vietnamesisch\w*|vietnamisch\w*|wietnamesisch\w*|\w*(?:nam|lam)esisch\w*|diagnesisch\w*|vietnamese|tiếng việt|vietnamita",
    "de": r"deutsch\w*|german|alemán|aleman|tiếng đức",
    "rechnen": r"rechnen|rechne\w*|mathe\w*|kopfrechnen|einmaleins|plus und minus|malnehmen|zahlen üben|math|maths|arithmetic",
    "lesen": r"lesen|buchstaben|lautieren|abc|alphabet|silben|reading",
}
# Wer eine Stunde will, sagt das so. Ohne erkennbares Fach ist es keine Bitte um Unterricht („Ich möchte kochen lernen“).
# „Spanisch kann er auch und unterrichten kann er übrigens auch“ (Tom erzählte jemandem von Momo) startete
# eine Spanisch-Stunde – „unterricht“ allein reichte. Jetzt nur noch als Bitte („unterrichte mich“, „gib mir Unterricht“).
START = re.compile(r"\b(bring\w* (mir|uns|ihm|ihr|dem|der) .{0,40}\bbei\b|kannst du (mir|uns) .{0,40}\bbeibringen\b|nachhilfe"
                   r"|unterrichte\w* (mich|uns)\b|(gib|gibst|mach\w*) (mir|uns) .{0,30}unterricht\w*|unterricht (für|fuer|mit) (mich|uns)\b|\w+unterricht (bitte|machen|haben)\b"
                   r"|(ich|wir) (will|wollen|wollte\w*|möchte\w*|moechte\w*|würde\w* gern\w*|muss|müssen) .{0,40}\b(lernen|üben|ueben|unterricht\w*)\b"
                   r"|(lass|lasst) uns .{0,40}\b(lernen|üben|ueben|machen)\b|(können|koennen|wollen|sollen) wir .{0,40}\b(lernen|üben|ueben)\b"
                   r"|(üb|ueb|übe|lern|lerne)\w* (bitte )?mit (mir|uns)\b|\w+stunde\b|frag mich .{0,30}\bab\b|\w*vokabeln\b"
                   r"|teach me|let'?s (learn|practi[cs]e|study)|i want to (learn|practi[cs]e)|enséñame|ensename|quiero aprender|dạy (tôi|em|anh|chị|con))", re.I)
KEIN_START = re.compile(r"\b(in der schule|im kurs|an der uni|früher|damals|hat\w* .{0,30}\bgelernt|keine lust|will nicht|nicht (lernen|üben)"
                        r"|kann (er|sie|momo)|(er|sie|momo) kann)\b", re.I)      # „Spanisch kann er auch“: über Momo erzählt, keine Bitte
ENDE = re.compile(r"\b(genug (gelernt|geübt|geuebt|für heute|fuer heute)|unterricht (ist )?(aus|beend\w*|vorbei|ende|fertig)"
                  r"|(schluss|ende|fertig|aufhören|aufhoeren) (mit|für|fuer) (dem |den |der |die )?(unterricht|lernen|üben|ueben|heute|stunde)"
                  r"|(hör\w*|hoer\w*) (bitte )?auf\b|(wir |ich )?(mach\w*) schluss|das reicht( für heute| fuer heute)?|keine lust mehr|ich mag nicht mehr"
                  r"|ich telefonier\w*|bin (gerade |grad )?am telefon|nicht jetzt|(machen wir|mach) später weiter|später weiter"      # 18.11.: „ich telefoniere gerade“ ging weiter
                  r"|stop the lesson|that'?s enough|enough for today|basta por hoy|es suficiente|đủ rồi)\b|^\W*(stopp?|genug|fertig|schluss|ende|pause)\W*$", re.I)
LANGSAMER = re.compile(r"\b(langsamer|nicht so schnell|zu schnell|slower|too fast|más despacio|mas despacio|chậm (lại|hơn))\b", re.I)
SCHNELLER = re.compile(r"\b(schneller|zu langsam|normales? tempo|faster|too slow|más rápido|mas rapido|nhanh hơn)\b", re.I)
NOCHMAL = re.compile(r"\b(nochmal|noch ?einmal|wiederhol\w*|wie bitte|again|repeat|otra vez|repite|lặp lại|nói lại)\b", re.I)
WEISS_NICHT = re.compile(r"\b(weiß (ich )?nicht|weiss (ich )?nicht|keine ahnung|sag (es|du)( mir)?|verrat\w*|lösung|loesung|weiter|nächste|naechste|i don'?t know|no sé|no se)\b", re.I)


def fach_aus(text):
    """Welches Fach nennt der Satz? → Kürzel aus FAECHER oder None. Bei mehreren gewinnt das zuerst genannte."""
    t = (text or "").lower()
    funde = [(m.start(), f) for f, muster in _FACH_WORT.items() for m in [re.search(r"\b(%s)\b" % muster, t)] if m]
    return min(funde)[1] if funde else None


def will_unterricht(text):
    """Bittet der Satz um eine Stunde? → Fach oder None."""
    if not text or not START.search(text) or KEIN_START.search(text): return None
    return fach_aus(text)


_NIVEAU = (
    ("anfaenger", r"gar nicht|gar nichts|überhaupt nicht|ueberhaupt nicht|nichts|kein wort|anfänger\w*|anfaenger\w*|ganz neu|von vorn\w*|bei null|noch nie"
                  r"|a1|beginner|nothing|not at all|nada|vorschule|kindergarten|erste\w* klasse|1\. klasse"),
    ("muttersprache", r"muttersprach\w*|native|fließend|fliessend|perfekt|aufgewachsen|lengua materna|nativo|tiếng mẹ đẻ"),
    ("mittel", r"nicht (so |sehr |besonders )?gut|ein bisschen|bisschen|bissel|etwas|ein wenig|geht so|mittel\w*|grundlagen|grundkenntnis\w*|schul\w+|a2|b1"
               r"|intermediate|a little|a bit|un poco|zweite\w* klasse|dritte\w* klasse|2\. klasse|3\. klasse"),
    ("fortgeschritten", r"gut|sehr gut|ziemlich gut|fortgeschritten\w*|schon viel|recht gut|b2|c1|c2|advanced|good|well|bien|vierte\w* klasse|fünfte\w* klasse"
                        r"|sechste\w* klasse|4\. klasse|5\. klasse|6\. klasse"),
)


def niveau_aus(text):
    """Niveau aus einer Antwort wie „gar nicht“, „ein bisschen“, „ziemlich gut“, „das ist meine Muttersprache“. → Niveau oder None."""
    t = (text or "").lower()
    for niveau, muster in _NIVEAU:
        if re.search(r"\b(%s)\b" % muster, t): return niveau
    return None


# Niveau während der Stunde (
# höher“). Er sagte „I am Stephen. Can you speak English to me?“, Momo blieb beim Wort „I“: das Niveau stand nach der ersten Antwort fest.
ZU_LEICHT = re.compile(r"\b(zu (einfach|leicht|langweilig)|schwerer|schwieriger|(kann|kenne|weiß|weiss) ich (doch |ja )?(alles )?schon|too easy|harder|more difficult"
                       r"|demasiado fácil|más difícil|trop facile|troppo facile|muito fácil|te makkelijk|dễ quá|khó hơn)\b", re.I)
ZU_SCHWER = re.compile(r"\b(zu (schwer|schwierig)|(versteh\w*|verstanden) (ich )?(das )?(gar |überhaupt )?(nicht|nichts|kein wort)|(nicht|nichts|kein wort) verstanden|leichter|einfacher"
                       r"|too (hard|difficult)|(do not|don'?t|can'?t) understand|demasiado difícil|no entiendo|khó quá|không hiểu)\b", re.I)
NUR_ZIEL = re.compile(r"\b(speak|talk|sprich|sprech\w*|red\w*|unterhalt\w*)\b.{0,30}\b(english|englisch|spanish|spanisch|french|französisch|italienisch|portugiesisch"
                      r"|niederländisch|vietnamesisch|deutsch|german)\b.{0,12}\b(to|with|mit) (me|mir)\b|\b(mit mir|nur|only)\b.{0,15}\b(englisch|english|spanisch|französisch"
                      r"|italienisch|portugiesisch|niederländisch|vietnamesisch)\b.{0,12}\b(sprechen|reden|unterhalten|speak|talk)\b", re.I)
KANN_SCHON = re.compile(r"\b(ich|i)\b.{0,20}\b(kann|can|spreche|speak|verstehe|understand|bin|am)\b", re.I)
FREI_MITTEL, FREI_GUT = 4, 8        # MESSEN: so viele eigene Wörter in der Zielsprache am Stück zeigen Grundkenntnisse bzw. mehr


def _worte(t): return re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", (t or "").lower())


def ist_versuch(text, ziel):
    """Wollte der Mensch das Übungswort nachsprechen? Ein eigener Satz ist kein misslungener Versuch."""
    return bool(ziel) and len(_worte(text)) <= len(_worte(ziel)) + 2


def eigene_worte(text, fach, ziel, gehoert):
    """Wie viele Wörter der Mensch selbst in der Zielsprache gesagt hat, ohne das Nachgesprochene. gehoert: Sprache laut Spracherkennung."""
    a = aussprache([text], ziel) if ziel else None
    if gehoert != fach or (a and a["naehe"] >= 0.6): return 0
    vor = set(_worte(ziel)) | {"momo"}
    return sum(1 for w in _worte(text) if w not in vor)


def niveau_neu(niveau, text, worte, reihe=0):
    """Passt das Niveau noch? worte: eigene_worte(); reihe: so viele eigene Sätze ab drei Wörtern kamen hintereinander, dieser mitgezählt.
    Nach oben auch mehrere Stufen auf einmal, nach unten nur auf Wunsch und nur eine. „Muttersprache“ nur, wenn der Mensch es sagt: dort
    verbessert Momo nichts mehr. Das Gehirn schätzt hier nicht mit: in der Probe vom 13.12. hielt es fehlerfreie lange Sätze für „mittel“. → Niveau."""
    i = NIVEAUS.index(niveau) if niveau in NIVEAUS else 0
    if ZU_SCHWER.search(text or ""): return NIVEAUS[max(0, i - 1)]
    ziel = max(i, 2 if worte >= FREI_GUT else 1 if worte >= FREI_MITTEL or reihe >= 2 else 0)
    if ZU_LEICHT.search(text or ""): ziel = max(ziel, min(2, i + 1))
    if NUR_ZIEL.search(text or ""): ziel = max(ziel, 2)
    if KANN_SCHON.search(text or "") and niveau_aus(text) not in (None, "anfaenger"): ziel = max(ziel, NIVEAUS.index(niveau_aus(text)))
    return NIVEAUS[ziel]


# Probe vor dem Aufstieg
PROBE_WORTE = {"mittel": 3, "fortgeschritten": 6, "muttersprache": 6}     # MESSEN: so viele eigene Wörter braucht eine Antwort auf dieser Stufe mindestens
PROBE_PAUSE = 5                     # so viele Sätze nach einer nicht bestandenen Probe beginnt von selbst keine neue
PROBE_START = "Das klingt, als könntest du schon mehr. Ich teste dich kurz."
PROBE_GESCHAFFT = {"mittel": "Geschafft! Ab jetzt üben wir ganze Sätze.", "fortgeschritten": "Geschafft! Ab jetzt unterhalten wir uns auf {fach}.",
                   "muttersprache": "Geschafft! Ab jetzt reden wir ganz normal auf {fach}."}
PROBE_NOCH_NICHT = "Das üben wir noch ein bisschen, dann probieren wir es wieder."


def probe_fragen(alt, ziel): return 1 if NIVEAUS.index(ziel) - NIVEAUS.index(alt) <= 1 else 2


def probe_hinweis(nr):
    return (f"[Kurze Probe, Frage {nr}: Stell jetzt genau eine offene Frage in der Zielsprache, so schwer wie die Stufe oben, auf die man mit einem eigenen Satz antworten muss. "
            "Davor höchstens ein kurzer Satz zu dem, was der Mensch gesagt hat. Übersetze die Frage nicht, sprich nichts vor, erkläre und verbessere jetzt nichts, erwähne die Probe nicht.]")


def probe_worte(text, fach, frage, gehoert):
    """Wörter der Antwort in der Zielsprache; wer nur die Frage nachspricht, hat keine."""
    a = aussprache([text], frage) if frage else None
    return 0 if gehoert != fach or (a and a["naehe"] >= 0.6) else len([w for w in _worte(text) if w != "momo"])


def probe_urteil(fach, frage, antwort):
    """Auftrag an das große Gehirn: passt die Antwort zur Frage? Nur ja oder nein, keine Stufe (Stufen schätzte es am 13.12. falsch)."""
    return [{"role": "system", "content": f"Du prüfst eine gesprochene Antwort im Fach {FAECHER[fach]}. Antworte nur mit dem Wort ja oder nein. ja: Die Antwort ist in der Sprache {FAECHER[fach]}, "
             "zeigt, dass der Mensch die Frage verstanden hat, und ist trotz kleiner Fehler gut verständlich. nein: Sie passt nicht zur Frage, ist nur nachgesprochen oder ergibt keinen Sinn. "
             "Grammatikfehler, falsche Zeitformen, ein anderer Tag als gefragt, fehlende Satzzeichen und Hörfehler der Spracherkennung sind kein Grund für nein."},
            {"role": "user", "content": f"Frage: {frage}\nAntwort: {antwort}"}]


def tempo_fuer(niveau, eigen=None):
    """Sprechtempo der Zielsprache: das eigene des Menschen („sprich langsamer“), sonst nach Niveau."""
    t = eigen if eigen else TEMPO.get(niveau, TEMPO["anfaenger"])
    return round(max(TEMPO_MIN, min(TEMPO_MAX, float(t))), 2)


def tempo_aendern(jetzt, richtung):
    """Einen Schritt langsamer (−1) oder schneller (+1), in den Grenzen. → neues Tempo."""
    return round(max(TEMPO_MIN, min(TEMPO_MAX, jetzt + richtung * TEMPO_SCHRITT)), 2)


class Lernstand:
    """Niveau, Tempo, Stunden und Gelerntes je Mensch und Fach (lernstand.json auf dem Roboter)."""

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

    def holen(self, person, fach):
        if not person: return {}
        return dict(self._lesen().get(person, {}).get(fach, {}))

    def setzen(self, person, fach, **felder):
        """Felder setzen (niveau, tempo …). Ohne Namen wird nichts gespeichert. → Stand danach."""
        if not person or fach not in FAECHER: return {}
        with self.l:
            d = self._lesen()
            s = d.setdefault(person, {}).setdefault(fach, {})
            s.update({k: v for k, v in felder.items() if v is not None})
            self._schreiben(d)
            return dict(s)

    def gelernt(self, person, fach, neu):
        """Neu gelernte Wörter anhängen (ohne Doppelte, höchstens GELERNT_MAX). → Zahl der wirklich neuen."""
        neu = [" ".join(str(x).split())[:80] for x in neu or [] if str(x).strip()]
        if not person or fach not in FAECHER or not neu: return 0
        with self.l:
            d = self._lesen()
            s = d.setdefault(person, {}).setdefault(fach, {})
            alt = s.get("gelernt", [])
            kern = {x.split("=")[0].strip().lower() for x in alt}
            dazu = []
            for x in neu:
                k = x.split("=")[0].strip().lower()
                if k and k not in kern: kern.add(k); dazu.append(x)
            s["gelernt"] = (alt + dazu)[-GELERNT_MAX:]
            jetzt = time.time()
            karten = s.setdefault("karten", {})
            for x in dazu:                                             # Karteikarte: heute gelernt, morgen das erste Mal fällig
                w_, _, b_ = x.partition("=")
                karten.setdefault(w_.strip(), {"bedeutung": b_.strip(), "gelernt": jetzt, "stufe": 0, "faellig": jetzt + ABSTAENDE_TAGE[0] * 86400,
                                               "richtig": 0, "falsch": 0})
            if dazu and fach in LEHRPLAN:
                s["kapitel"] = int(s.get("kapitel", 0)); s["kapitel_neu"] = int(s.get("kapitel_neu", 0)) + len(dazu)
                while s["kapitel_neu"] >= KAPITEL_WOERTER and s["kapitel"] < len(LEHRPLAN[fach]) - 1:
                    s["kapitel"] += 1; s["kapitel_neu"] -= KAPITEL_WOERTER
            if dazu:
                lf = s.setdefault("laufend", {"beginn": jetzt, "t": jetzt, "neu": [], "wdh": 0, "richtig": 0, "falsch": 0})
                lf["neu"] = (lf.get("neu", []) + dazu)[-GELERNT_MAX:]; lf["t"] = jetzt
            self._schreiben(d)
            return len(dazu)

    @staticmethod
    def _abschliessen(s, ende):
        """Die laufende Stunde in s in die Liste übernehmen, zählen und den Zeitpunkt merken."""
        lf = s.pop("laufend", None) or {"beginn": ende, "t": ende, "neu": [], "wdh": 0, "richtig": 0, "falsch": 0}
        lf.pop("t", None); lf["ende"] = ende
        s["verlauf"] = (s.get("verlauf", []) + [lf])[-VERLAUF_MAX:]
        s["stunden"] = int(s.get("stunden", 0)) + 1
        s["zuletzt"] = time.strftime("%d.%m.%Y", time.localtime(ende)); s["zuletzt_ts"] = ende
        return s["stunden"]

    def stunde_beginn(self, person, fach):
        """Eine Stunde beginnt: sofort gespeichert (Beginn). Eine alte, nie beendete Stunde wird vorher abgeschlossen."""
        if not person or fach not in FAECHER: return
        with self.l:
            d = self._lesen(); jetzt = time.time()
            s = d.setdefault(person, {}).setdefault(fach, {})
            if s.get("laufend"): self._abschliessen(s, float(s["laufend"].get("t", jetzt)))
            s["laufend"] = {"beginn": jetzt, "t": jetzt, "neu": [], "wdh": 0, "richtig": 0, "falsch": 0}
            self._schreiben(d)

    def stunde_merken(self, person, fach, **zahlen):
        """Zwischenstand der laufenden Stunde speichern (wdh, richtig, falsch als Gesamtzahl der Stunde)."""
        if not person or fach not in FAECHER: return
        with self.l:
            d = self._lesen(); jetzt = time.time()
            s = d.setdefault(person, {}).setdefault(fach, {})
            lf = s.setdefault("laufend", {"beginn": jetzt, "t": jetzt, "neu": [], "wdh": 0, "richtig": 0, "falsch": 0})
            lf.update({k: int(v) for k, v in zahlen.items() if k in ("wdh", "richtig", "falsch") and v is not None}); lf["t"] = jetzt
            self._schreiben(d)

    def stunde_verwerfen(self, person, fach):
        """Die Stunde hat nicht wirklich stattgefunden (nichts geübt): laufend entfernen, nichts zählen."""
        if not person or fach not in FAECHER: return
        with self.l:
            d = self._lesen(); s = d.get(person, {}).get(fach)
            if s and s.pop("laufend", None) is not None: self._schreiben(d)

    def stunde(self, person, fach):
        """Eine Stunde ist zu Ende: in die Liste, zählen, Datum und Zeitpunkt merken. → Zahl der Stunden."""
        if not person or fach not in FAECHER: return 0
        with self.l:
            d = self._lesen()
            n = self._abschliessen(d.setdefault(person, {}).setdefault(fach, {}), time.time())
            self._schreiben(d)
            return n

    def offene_abschliessen(self, max_alt=PAUSE_AUS_S):
        """Stunden, die nie beendet wurden (Neustart, Strom weg), mit ihrem letzten Schritt abschließen. → [(Person, Fach)]."""
        with self.l:
            d = self._lesen(); jetzt, zu = time.time(), []
            for person, faecher in d.items():
                for fach, s in (faecher.items() if isinstance(faecher, dict) else []):
                    lf = s.get("laufend") if isinstance(s, dict) else None
                    if lf and jetzt - float(lf.get("t", 0)) > max_alt:
                        if lf.get("neu") or lf.get("wdh") or lf.get("richtig") or lf.get("falsch"): self._abschliessen(s, float(lf.get("t", jetzt)))
                        else: s.pop("laufend", None)
                        zu.append((person, fach))
            if zu: self._schreiben(d)
            return zu

    def karte(self, person, fach, wort, richtig):
        """Ergebnis einer Wiederholung: richtig → nächste Stufe, später wieder fällig; falsch → Stufe 0, morgen wieder. → Karte."""
        if not person or fach not in FAECHER or not wort: return {}
        with self.l:
            d = self._lesen(); jetzt = time.time()
            s = d.setdefault(person, {}).setdefault(fach, {})
            k = s.setdefault("karten", {}).setdefault(wort, {"bedeutung": "", "gelernt": None, "stufe": 0, "faellig": jetzt, "richtig": 0, "falsch": 0})
            if richtig: k["stufe"] = min(len(ABSTAENDE_TAGE) - 1, int(k.get("stufe", 0)) + 1); k["richtig"] = int(k.get("richtig", 0)) + 1
            else: k["stufe"] = 0; k["falsch"] = int(k.get("falsch", 0)) + 1
            k["faellig"] = jetzt + ABSTAENDE_TAGE[k["stufe"]] * 86400; k["zuletzt"] = jetzt
            self._schreiben(d)
            return dict(k)

    def alle(self, person):
        """Alles über einen Menschen: {Fach: Stand}."""
        if not person: return {}
        d = self._lesen()
        key = next((k for k in d if k.lower() == person.strip().lower()), None)
        return dict(d.get(key, {})) if key else {}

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
        """Alles über einen Menschen löschen. → True, wenn es etwas gab."""
        with self.l:
            d = self._lesen()
            key = next((k for k in d if k.lower() == (person or "").strip().lower()), None)
            if key is None: return False
            del d[key]; self._schreiben(d)
            return True


# ------------------------------------------------------------------ Lernstand in Worten
def karten(stand):
    """Karteikarten des Stands; Wörter aus der alten Liste ohne Karte gelten als fällig."""
    k = dict(stand.get("karten") or {})
    for x in stand.get("gelernt", []):
        w_, _, b_ = x.partition("=")
        if w_.strip() and w_.strip() not in k: k[w_.strip()] = {"bedeutung": b_.strip(), "gelernt": None, "stufe": 0, "faellig": 0.0}
    return k


def faellig(stand, jetzt=None, n=None):
    """Heute fällige Wörter („Wort = Bedeutung“), die am längsten fälligen zuerst."""
    jetzt = time.time() if jetzt is None else jetzt
    f = sorted(((float(k.get("faellig") or 0), i, w, k.get("bedeutung", "")) for i, (w, k) in enumerate(karten(stand).items()) if float(k.get("faellig") or 0) <= jetzt))
    raus = [f"{w} = {b}" if b else w for _, _, w, b in f]          # gleich fällig: in der Reihenfolge, in der sie gelernt wurden
    return raus[:n] if n else raus


def kapitel(fach, stand):
    """(Nummer ab 1, Thema, Wörter im Kapitel) oder None."""
    if fach not in LEHRPLAN: return None
    i = max(0, min(len(LEHRPLAN[fach]) - 1, int(stand.get("kapitel", 0))))
    return i + 1, LEHRPLAN[fach][i], int(stand.get("kapitel_neu", 0))


def anzahl(n, einzahl, mehrzahl, art="ein"):
    """4 → „vier neue Wörter“, 1 → „ein neues Wort“ (art: ein/eine/einen)."""
    n = int(n)
    return f"{art} {einzahl}" if n == 1 else f"{'keine' if n == 0 else zahlwort(n)} {mehrzahl}"


def tage_her(ts, jetzt=None):
    """Kalendertage zwischen ts und jetzt (0 = heute, 1 = gestern)."""
    jetzt = time.time() if jetzt is None else jetzt
    a, b = time.localtime(ts), time.localtime(jetzt)
    return (time.mktime((b.tm_year, b.tm_mon, b.tm_mday, 12, 0, 0, 0, 0, -1)) - time.mktime((a.tm_year, a.tm_mon, a.tm_mday, 12, 0, 0, 0, 0, -1))) // 86400


def wann(ts, jetzt=None, uhr=True):
    """„heute um 19:40 Uhr“, „gestern um …“, „vorgestern um …“, „am 9.11. um …“; bei Zukunft „morgen“, „übermorgen“, „am 23.11.“."""
    jetzt = time.time() if jetzt is None else jetzt
    d = int(tage_her(ts, jetzt)); lt = time.localtime(ts)
    tag = {0: "heute", 1: "gestern", 2: "vorgestern", -1: "morgen", -2: "übermorgen"}.get(d, f"am {lt.tm_mday}.{lt.tm_mon}.")
    return tag + (f" um {time.strftime('%H:%M', lt)} Uhr" if uhr else "")


def gedaechtnis_hinweis(tage):
    """Rückmeldung, was regelmäßiges Wiederholen für das Langzeitgedächtnis tut, je nach Abstand zur letzten Stunde."""
    if tage <= 0: return "Noch einmal am selben Tag festigt es."
    if tage <= 2: return "Gut, dass wir so bald wiederholen: Wer nach einem Tag wiederholt, bringt die Wörter ins Langzeitgedächtnis."
    if tage <= 6: return f"Seit dem letzten Mal sind {zahlwort(tage)} Tage vergangen. Jetzt zu wiederholen hält die Wörter im Langzeitgedächtnis."
    return (f"Das ist schon {zahlwort(tage) if tage < 100 else tage} Tage her, einiges ist vielleicht verblasst. "
            "Kurz und regelmäßig üben bringt mehr fürs Langzeitgedächtnis als selten und lange.")


def rueckblick(fach, stand, jetzt=None):
    """Was Momo zu Beginn einer weiteren Stunde sagt: letzte Stunde (wann, was dazukam), Stand, Kapitel, Fälliges, Gedächtnis-Hinweis."""
    jetzt = time.time() if jetzt is None else jetzt
    teile_ = []
    zts = stand.get("zuletzt_ts")
    v = (stand.get("verlauf") or [None])[-1]
    if zts:
        neu_ = len((v or {}).get("neu", []))
        teile_.append(f"Unsere letzte Stunde war {wann(zts, jetzt)}" + (f", da {'kam ' + anzahl(neu_, 'neues Wort', '') if neu_ == 1 else 'kamen ' + anzahl(neu_, '', 'neue Wörter')} dazu" if neu_ else "") + ".")
    elif stand.get("zuletzt"):
        teile_.append(f"Unsere letzte Stunde war am {stand['zuletzt'][:5]}.")
    k_ = karten(stand)
    if k_ and fach in SPRACHEN:
        kp = kapitel(fach, stand)
        teile_.append(f"Du kennst jetzt {anzahl(len(k_), 'Wort', 'Wörter')}" + (f", wir sind in Kapitel {zahlwort(kp[0])}: {kp[1]}" if kp else "") + ".")
        f_ = len(faellig(stand, jetzt))
        if f_:
            w_ = anzahl(f_, 'Wort ist', 'Wörter sind', art='Ein')
            teile_.append(f"{w_[0].upper() + w_[1:]} heute zum Wiederholen fällig.")
    if zts: teile_.append(gedaechtnis_hinweis(int(tage_her(zts, jetzt))))
    return " ".join(teile_)


def zusammenfassung(fach, neu_n, wdh_n, richtig, stand_danach, jetzt=None):
    """Abschluss-Satz einer Sprach- oder Lese-Stunde: neue Wörter, Wiederholtes, wann die nächste Wiederholung fällig ist."""
    jetzt = time.time() if jetzt is None else jetzt
    s = "Schön geübt."
    if neu_n: s += f" Heute {'ist ein neues Wort' if neu_n == 1 else 'sind ' + zahlwort(neu_n) + ' neue Wörter'} dazugekommen."
    if wdh_n:
        w_ = anzahl(wdh_n, 'Wort', 'Wörter', art='Ein')
        s += f" {w_[0].upper() + w_[1:]} hast du wiederholt, davon {zahlwort(richtig) if richtig != 1 else 'eins'} richtig."
    k_ = [float(k.get("faellig") or 0) for k in karten(stand_danach).values()]
    if k_ and fach in SPRACHEN:
        naechst = max(min(k_), jetzt)
        s += (" Wiederholen lohnt sich noch heute." if tage_her(naechst, jetzt) == 0 else f" Die nächste Wiederholung ist {wann(naechst, jetzt, uhr=False)} dran.")
        s += " Regelmäßig wiederholen bringt es ins Langzeitgedächtnis."
    return s + " Bis zum nächsten Mal."


LERN_FRAGE = re.compile(r"\bwann (war|hatten|haben) (wir|unser\w*|ich|\w+) (\w+ ){0,2}(unterricht|stunde|gelernt|geübt|geuebt|vokabeln)\b"
                        r"|\bwas (habe|hab|hat|haben|hast) (ich|wir|du mit mir|\w+) (\w+ ){0,3}(gelernt|geübt|geuebt)\b"
                        r"|\bwie weit (bin|sind|ist) (ich|wir|\w+) (\w+ ){0,3}(englisch|spanisch|vietnamesisch|deutsch|rechnen|lesen|unterricht|lernen|stoff)\b"
                        r"|\b(wie viele|wieviele) (wörter|vokabeln) (kann|kenne|kennt|habe|hat) (ich|\w+)\b", re.I)


def auskunft(person, faecher, du=True, jetzt=None):
    """Antwort auf eine Frage nach dem Lernstand von person. faecher: {Fach: Stand} (Lernstand.alle). du: der Fragende ist person."""
    jetzt = time.time() if jetzt is None else jetzt
    wer, hat = ("du", "hast") if du else (person, "hat")
    gute = [(float(s.get("zuletzt_ts") or 0), f, s) for f, s in faecher.items() if f in FAECHER and isinstance(s, dict) and (s.get("stunden") or s.get("gelernt") or s.get("laufend"))]
    if not gute: return f"{'Wir haben' if du else person + ' hat mit mir'} noch keinen Unterricht gemacht." if du else f"{person} hat mit mir noch keinen Unterricht gemacht."
    gute.sort(key=lambda x: x[0], reverse=True)
    raus = []
    for zts, f, s in gute[:2]:
        v = (s.get("verlauf") or [None])[-1] or {}
        st_ = anzahl(int(s.get('stunden', 0)), 'Stunde', 'Stunden', art='eine')
        z = (f"In {FAECHER[f]} hatten wir {st_}" if du else f"{person} hatte in {FAECHER[f]} {st_}") + \
            (f", die letzte {wann(zts, jetzt)}" if zts else (f", zuletzt am {s['zuletzt'][:5]}" if s.get("zuletzt") else ""))
        if v.get("neu"): z += f", da kam{'' if len(v['neu']) == 1 else 'en'} {anzahl(len(v['neu']), 'neues Wort', 'neue Wörter')} dazu"
        k_ = karten(s)
        if k_ and f in SPRACHEN:
            z += f". Insgesamt {anzahl(len(k_), 'Wort', 'Wörter')}"
            letzte = [f"{w} heißt {k.get('bedeutung')}" for w, k in list(k_.items())[-3:] if k.get("bedeutung")]
            if letzte: z += ", zuletzt " + ", ".join(letzte)
            kp = kapitel(f, s)
            if kp: z += f"; Kapitel {zahlwort(kp[0])}, {kp[1]}"
        raus.append(z + ".")
    return " ".join(raus)


# ------------------------------------------------------------------ Sprach- und Lese-Stunde: Anweisung an das große Gehirn
_NIVEAU_REGEL = {
    "anfaenger": "Anfänger: einzelne Wörter und sehr kurze Sätze, viel Wiederholung, alles auf Deutsch erklärt.",
    "mittel": "Grundkenntnisse: ganze Sätze und kleine Dialoge aus dem Alltag; eine einfache Grammatik-Regel nebenbei, wenn sie gerade passt.",
    "fortgeschritten": "Fortgeschritten: führe ein Gespräch in der Zielsprache über ein Thema; Deutsch nur für eine kurze Erklärung, wenn etwas falsch war.",
    "muttersprache": "Muttersprache: sprich nur in der Zielsprache, in normaler Länge; rede über Themen, Redewendungen und Feinheiten, verbessere nichts von dir aus.",
}


_SCHRITT_REGEL = {
    "anfaenger": "Ein kleiner Schritt je Antwort: höchstens ein neues Wort oder ein neuer kurzer Satz. Sprich es einmal vor, nenne die Bedeutung auf Deutsch und lass es nachsprechen. Stimmt es, geh sofort weiter. Stimmt es nicht ganz, sprich es noch einmal vor. Nach drei neuen Wörtern bilde damit einen kleinen Satz.",
    "mittel": "Ein Schritt je Antwort: ein ganzer Satz oder eine Frage aus dem Alltag, auf die der Mensch selbst antwortet. Nachsprechen nur, wenn etwas falsch war. Greif früher Gelerntes wieder auf.",
    "fortgeschritten": "Reagiere auf das, was der Mensch gesagt hat, und stell eine offene Frage dazu. Verbessere höchstens einen Fehler, indem du den Satz richtig wiederholst. Nichts nachsprechen lassen.",
    "muttersprache": "Reagiere wie in einem echten Gespräch und stell eine offene Frage. Nichts nachsprechen lassen.",
}
_LAENGE = {"anfaenger": "Höchstens zwei kurze Sätze auf Deutsch und dazu das Wort in der Zielsprache.", "mittel": "Höchstens drei kurze Sätze.",
           "fortgeschritten": "Höchstens drei Sätze.", "muttersprache": "Höchstens vier Sätze."}


def system(fach, person, niveau, stand=None):
    """Systemtext für eine Stunde in fach (Sprache oder Lesen). stand: Eintrag aus dem Lernstand (gelernt, stunden)."""
    stand = stand or {}
    wer = person or "einem Menschen, dessen Namen du nicht kennst"
    frueher = "; ".join(stand.get("gelernt", [])[-25:])
    kopf = (f"Du bist Momo, ein kleiner, freundlicher Roboter, und gibst gerade {wer} Unterricht: {FAECHER[fach]}. Alles, was du schreibst, wird laut gesprochen. "
            f"Bisherige Stunden: {int(stand.get('stunden', 0))}." + (f" Früher schon gelernt: {frueher}." if frueher else ""))
    kp = kapitel(fach, stand)
    if kp and niveau in ("anfaenger", "mittel"):      # wer mehr kann, braucht das Kapitel „Begrüßen“ nicht
        naechstes = LEHRPLAN[fach][kp[0]] if kp[0] < len(LEHRPLAN[fach]) else None
        kopf += (f" Lehrplan: Kapitel {kp[0]} von {len(LEHRPLAN[fach])}, Thema „{kp[1]}“; davon schon {kp[2]} von {KAPITEL_WOERTER} neuen Wörtern. "
                 "Neue Wörter kommen aus diesem Thema" + (f"; danach folgt „{naechstes}“." if naechstes else "."))
    if fach == "lesen":
        return kopf + """
Regeln:
- Lesen lernen über das Ohr: Laute statt Buchstabennamen (m wie in Mama, nicht „em“), Anlaute heraushören, Silben klatschen, Reimwörter finden, zwei bis vier Laute zu einem Wort zusammenziehen.
- Ein kleiner Schritt je Antwort. Stell genau eine Aufgabe und warte auf die Antwort.
- Du bekommst, was die Spracherkennung verstanden hat. Stimmt die Antwort, lob kurz und geh weiter. Stimmt sie nicht, hilf mit einem Hinweis und lass es noch einmal versuchen.
- Hält das Kind ein Wort vor deine Kamera, kann es „Momo, lies das vor“ sagen; dann liest du es vor. Daran darfst du einmal erinnern.
- """ + {"anfaenger": "Stufe: einzelne Laute und Anlaute, Wörter mit zwei Silben.", "mittel": "Stufe: Silben und kurze Wörter zusammenziehen, Reime.",
         "fortgeschritten": "Stufe: lange Wörter in Silben zerlegen, kleine Rätsel mit Wörtern.", "muttersprache": "Stufe: Wortspiele und Rätsel."}[niveau] + """
- Zwei bis vier kurze Sätze, auf Deutsch. Zahlen ausgeschrieben. Keine Listen, keine Emojis.
- Letzte Zeile jeder Antwort, sie wird nicht vorgelesen: [neu: …] mit dem Laut oder Wort, das in dieser Antwort neu dazukam, sonst [neu: ]."""
    ziel = FAECHER[fach]
    regeln = f"""
Regeln:
- Alles in der Zielsprache {ziel} steht zwischen <{fach}> und </{fach}>, zum Beispiel <{fach}>…</{fach}>. Kein Wort der Zielsprache steht außerhalb, und in den Marken steht nichts Deutsches.
- {_NIVEAU_REGEL[niveau]}
- {_SCHRITT_REGEL[niveau]}
- Der Mensch antwortet gesprochen; du bekommst, was die Spracherkennung verstanden hat. Über die Aussprache urteilst du nur, soweit der erkannte Text es zeigt.
- Sagt der Mensch etwas Eigenes statt des Übungsworts, ist das kein Fehler: Geh auf den Inhalt ein. Verlange nie, zu einem Wort zurückzukehren, das er offensichtlich schon kann. Kann er mehr als die jetzige Stufe, antworte sofort auf der passenden, auch wenn das mehrere Stufen höher ist.
- {_LAENGE[niveau]} Keine Begrüßung und keine Erklärung, was du gerade tust. Zahlen ausgeschrieben. Keine Listen, keine Emojis, keine Umschrift in Klammern.
- Letzte Zeile jeder Antwort, sie wird nicht vorgelesen: [neu: Wort = Bedeutung; …] mit dem, was in dieser Antwort neu dazukam, sonst [neu: ]."""
    if fach == "vi":       # das Gehirn nannte „xin“ steigend (richtig: gleichbleibend). Die Töne sagt Momo selbst (toene()).
        regeln += "\n- Vietnamesisch: Nenne keine Töne und beschreibe die Aussprache nicht; die Töne sagt Momo selbst dazu. Schreib vietnamesische Wörter immer mit allen Tonzeichen."

        regeln += ("\n- Unterrichte das Vietnamesisch aus Hà Nội (Norden): Wörter und Formen des Nordens, zum Beispiel bố, mẹ, vâng, không, gì, thế nào, "
                   "bây giờ, ở đâu – nicht die des Südens (ba, má, dạ, hông, chi, sao, giờ, đâu nè). Gibt es Unterschiede, nenne die Hà-Nội-Form.")
    if fach == "de":
        regeln += "\n- Deutsch als Fremdsprache: erkläre in sehr einfachem Deutsch; die Marken umschließen die Wörter und Sätze, die geübt werden."
    return kopf + regeln


# Töne aus den Tonzeichen (Unicode zerlegt): eindeutig, statt das Gehirn raten zu lassen
TON_ZEICHEN = {"\u0300": "tief fallend", "\u0301": "steigend", "\u0309": "fallend und wieder steigend", "\u0303": "steigend mit kurzem Bruch",
               "\u0323": "tief und kurz abgebrochen"}
TON_LEER = "gleichbleibend"
_ORDNUNG = ["erste", "zweite", "dritte", "vierte"]


def toene(text):
    """Vietnamesischer Text → [(Silbe, Ton)]. Ohne Tonzeichen: gleichbleibend (ngang). ă â ê ô ơ ư und đ sind keine Töne."""
    import unicodedata
    raus = []
    for s in re.findall(r"[^\W\d_]+", text or ""):
        z = unicodedata.normalize("NFD", s)
        raus.append((s, next((TON_ZEICHEN[c] for c in z if c in TON_ZEICHEN), TON_LEER)))
    return raus


def toene_einfuegen(stuecke, neu):
    """Vietnamesisch-Stunde: Tonangaben des Gehirns herausnehmen (18.11.: „xin“ hieß dort steigend) und zu jedem neuen Wort den Ton-Satz
    aus den Tonzeichen einfügen – nach dem deutschen Satz, in dem das Wort steht, und vor „sprich nach“ (19.11.: „Xin chào Die Töne:
    … heißt Hallo.“). stuecke: [(sprache, text, ziel)]."""
    stuecke = [(sp, ohne_tonangabe(s) if not z else s, z) for sp, s, z in stuecke]
    stuecke = [x for x in stuecke if re.search(r"\w", x[1])]
    for w_ in [x.split("=")[0].strip() for x in neu or []]:
        ts_ = ton_satz(w_)
        if not ts_: continue
        i_ = next((i for i, x in enumerate(stuecke) if x[2] and w_.lower() in x[1].lower()), None)
        if i_ is None: stuecke.append(("de", ts_, False)); continue
        nach_ = re.compile(r"\bnach\s*:?\s*$|nachsprechen|nachsagen|wiederhol", re.I)
        for j in range(i_ + 1, len(stuecke) + 1):
            if j == len(stuecke): stuecke.insert(i_ + 1, ("de", ts_, False)); break
            sp_, t_, z_ = stuecke[j]
            if z_: continue
            m_ = re.search(r"[.!?](\s|$)", t_)
            if not m_: continue
            kopf_, rest_ = t_[:m_.end()].strip(), t_[m_.end():].strip()
            if nach_.search(kopf_): stuecke.insert(j, ("de", ts_, False)); break        # der erste Satz ist schon „sprich nach“: davor
            stuecke[j:j + 1] = [(sp_, kopf_, False), ("de", ts_, False)] + ([(sp_, rest_, False)] if rest_ else [])
            break
    return stuecke


def ohne_zeichen(text):
    """Nur Buchstaben, klein, ohne Ton- und Sonderzeichen (đ → d): „bạn của tôi“ → „bancuatoi“."""
    import unicodedata
    z = unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
    return "".join(c for c in z if c.isalpha() and not unicodedata.combining(c))


def aussprache(gehoert, ziel):
    """Wie nah kommt ein Versuch dem Übungswort? gehoert: Whisper-Texte desselben Tons (vietnamesisch und deutsch gehört).
    Für Anfänger zählen die Buchstaben (ohne Töne); die Töne werden nur verglichen, wenn die Silben zusammenpassen.
    → {"naehe": 0..1, "text": bester Text, "toene": (richtig, von) oder None, "ton_falsch": [Silben]} oder None.
    Anlass Tom sprach „bạn của tôi“ nach, Whisper schrieb „Dank u toi“ (deutsch gehört) – Momo sagte „falsch“."""
    import difflib
    z = ohne_zeichen(ziel)
    if not z: return None
    beste = max(((difflib.SequenceMatcher(None, ohne_zeichen(t), z).ratio(), t) for t in gehoert if t and ohne_zeichen(t)), default=None)
    if not beste: return None
    naehe, text = beste
    zs, gs = toene(ziel), toene(text)
    toene_, falsch = None, []
    import unicodedata                 # Töne nur aus einer vietnamesisch gehörten Fassung (mit Zeichen), nicht aus „Dank u toi“
    vi_ = "đ" in text.lower() or any(unicodedata.combining(c) for c in unicodedata.normalize("NFD", text))
    if vi_ and zs and len(zs) == len(gs) and all(difflib.SequenceMatcher(None, ohne_zeichen(a[0]), ohne_zeichen(b[0])).ratio() >= 0.5 for a, b in zip(zs, gs)):
        falsch = [a[0] for a, b in zip(zs, gs) if a[1] != b[1]]
        toene_ = (len(zs) - len(falsch), len(zs))
    return {"naehe": round(naehe, 2), "text": text, "toene": toene_, "ton_falsch": falsch}


AUSSPRACHE_RICHTIG = 0.7          # ab hier gilt ein Versuch für Anfänger als richtig (Buchstaben ohne Töne); # MESSEN am Gerät


def aussprache_hinweis(a, ziel):
    """Deutscher Hinweis für das Gehirn: was Momo gehört hat und wie nah es dem Wort kommt."""
    if not a: return ""
    t = f"[Momo hat gehört: „{a['text']}“. Vergleich mit „{ziel}“: Buchstaben {round(a['naehe'] * 100)} % gleich"
    if a["toene"]: t += f", Töne {a['toene'][0]} von {a['toene'][1]} richtig" + (f" (nicht passend: {', '.join(a['ton_falsch'])})" if a["ton_falsch"] else "")
    t += (f". Ab {round(AUSSPRACHE_RICHTIG * 100)} % zählt es als richtig: dann loben und höchstens eine Silbe nennen, die noch besser geht." if a["naehe"] >= AUSSPRACHE_RICHTIG
          else ". Unter 70 %: freundlich das Wort noch einmal langsam vorsprechen.") + "]"
    return t


def ton_satz(text):
    """Deutscher Satz zu den Tönen eines Worts mit höchstens vier Silben, sonst None („Die Töne: erste Silbe gleichbleibend, zweite tief fallend.“)."""
    t = toene(text)
    if not t or len(t) > 4: return None
    if len(t) == 1: return f"Der Ton: {t[0][1]}."
    return "Die Töne: " + ", ".join(f"{_ORDNUNG[i]} Silbe {ton}" if i == 0 else f"{_ORDNUNG[i]} {ton}" for i, (_, ton) in enumerate(t)) + "."


_TON_DEUTSCH = re.compile(r"[^.!?]*\b(ton|töne|tönen|steigend\w*|fallend\w*|gleichbleibend\w*)\b[^.!?]*[.!?]?", re.I)


def ohne_tonangabe(satz):
    """Sätze, in denen das Gehirn trotz Anweisung Töne beschreibt, herausnehmen (sie waren am 18.11. falsch)."""
    return " ".join(_TON_DEUTSCH.sub(" ", satz or "").split())


_MARKE = re.compile(r"<(en|es|fr|it|pt|nl|vi|de)>(.*?)</\1>", re.S | re.I)
_NEU = re.compile(r"\[\s*neu\s*:(.*?)\]", re.S | re.I)


def teile(antwort, fach):
    """Antwort des Gehirns zerlegen. → ([(Sprache, Text, ist Zielsprache)], [neu Gelerntes]). Erklärtes ist Deutsch und nicht Ziel; was in
    den Marken steht, ist Zielsprache. Die Zeile [neu: …] wird herausgenommen, übrige eckige Klammern fallen weg; fehlt einer Marke das
    Ende, gilt sie bis zum Schluss."""
    t = re.sub(r"<think>.*?</think>", "", antwort or "", flags=re.S)
    neu = []
    for m in _NEU.finditer(t):
        neu += [" ".join(x.split()) for x in re.split(r"[;\n]", m.group(1)) if x.strip()]
    t = _NEU.sub(" ", t)
    t = re.sub(r"\[[^\]]{0,200}\]", " ", t).strip()
    offen = re.search(r"<(en|es|fr|it|pt|nl|vi|de)>(?!.*</\1>)", t, flags=re.S | re.I)
    if offen: t += f"</{offen.group(1)}>"
    raus, pos = [], 0
    def dazu(sp, s, ziel):
        s = " ".join(re.sub(r"</?(en|es|fr|it|pt|nl|vi|de)>", " ", s, flags=re.I).replace("*", "").split())
        s = s.strip(" „“\"«»")
        if not re.search(r"\w", s): return
        if raus and raus[-1][0] == sp and raus[-1][2] == ziel: raus[-1] = (sp, raus[-1][1] + " " + s, ziel)
        else: raus.append((sp, s, ziel))
    for m in _MARKE.finditer(t):
        dazu("de", t[pos:m.start()], False)
        dazu(fach if fach in SPRACHEN else m.group(1).lower(), m.group(2), True)
        pos = m.end()
    dazu("de", t[pos:], False)
    return raus, neu


def klartext(stuecke):
    """Die Teile als ein Text (für Protokoll und Verlauf)."""
    return " ".join(x[1] for x in stuecke)


# ------------------------------------------------------------------ Rechnen: Aufgaben stellt und prüft Momo selbst
_EINER = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf", "dreizehn", "vierzehn",
          "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
_ZEHNER = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]


def zahlwort(n):
    """0 bis 9999 als deutsches Zahlwort („einundzwanzig“, „dreihundertfünf“)."""
    n = int(n)
    if n < 0: return "minus " + zahlwort(-n)
    if n < 20: return _EINER[n]
    if n < 100:
        z, e = divmod(n, 10)
        return _ZEHNER[z] if e == 0 else ("ein" if e == 1 else _EINER[e]) + "und" + _ZEHNER[z]
    if n < 1000:
        h, r = divmod(n, 100)
        return ("ein" if h == 1 else _EINER[h]) + "hundert" + (zahlwort(r) if r else "")
    t, r = divmod(n, 1000)
    return ("ein" if t == 1 else zahlwort(t)) + "tausend" + (zahlwort(r) if r else "")


_WORT_ZAHL = None


def zahl_aus(text):
    """Die zuletzt genannte Zahl in einem Satz: Ziffern („12“) oder Zahlwort („zwölf“, „ein und zwanzig“). → Zahl oder None."""
    global _WORT_ZAHL
    if _WORT_ZAHL is None:
        _WORT_ZAHL = {zahlwort(i): i for i in range(0, 2001)}
        _WORT_ZAHL.update({zahlwort(i)[3:]: i for i in list(range(100, 200)) + list(range(1000, 2000))})      # „hundertfünf“, „tausend“
        _WORT_ZAHL.update({"ein": 1, "eine": 1, "einen": 1, "zwo": 2})
        _WORT_ZAHL.update({k.replace("ß", "ss"): v for k, v in list(_WORT_ZAHL.items())})
    t = (text or "").lower()
    t = re.sub(r"(\d)\.(\d{3})\b", r"\1\2", t)
    funde = [(m.start(), int(m.group(0))) for m in re.finditer(r"\d+", t)]
    woerter = [(m.start(), m.group(0)) for m in re.finditer(r"[a-zäöüß]+", t)]
    i = 0
    while i < len(woerter):
        best = None
        for j in range(min(len(woerter), i + 5), i, -1):          # „ein und zwanzig“, „drei hundert fünf“: bis zu fünf Wörter zusammenziehen
            k = "".join(w for _, w in woerter[i:j])
            if k in _WORT_ZAHL and not (j - i == 1 and k in ("ein", "eine", "einen")):
                best = (woerter[i][0], _WORT_ZAHL[k], j); break
        if best: funde.append(best[:2]); i = best[2]
        else: i += 1
    return max(funde)[1] if funde else None


def aufgabe(niveau, rng=random):
    """Eine Rechen-Aufgabe zum Niveau. → (Frage als Satz, Ergebnis, Lösungssatz)."""
    if niveau == "anfaenger":
        if rng.random() < 0.6: a = rng.randint(1, 9); b = rng.randint(1, 10 - a); art = "plus"
        else: a = rng.randint(2, 10); b = rng.randint(1, a); art = "minus"
    elif niveau == "mittel":
        w = rng.random()
        if w < 0.35: a = rng.randint(5, 80); b = rng.randint(3, 100 - a); art = "plus"
        elif w < 0.7: a = rng.randint(10, 100); b = rng.randint(2, a); art = "minus"
        else: a = rng.choice((2, 3, 4, 5, 10)); b = rng.randint(2, 10); art = "mal"
    else:
        w = rng.random()
        if w < 0.3: a = rng.randint(2, 10); b = rng.randint(2, 10); art = "mal"
        elif w < 0.55: b = rng.randint(2, 10); a = b * rng.randint(2, 10); art = "geteilt durch"
        elif w < 0.8: a = rng.randint(100, 800); b = rng.randint(11, 199); art = "plus"
        else: a = rng.randint(200, 999); b = rng.randint(11, 199); art = "minus"
    erg = {"plus": a + b, "minus": a - b, "mal": a * b, "geteilt durch": a // b if b else 0}[art]
    kern = f"{zahlwort(a)} {art} {zahlwort(b)}"
    return f"Wie viel ist {kern}?", erg, f"{kern[0].upper() + kern[1:]} ist {zahlwort(erg)}."


def niveau_schritt(niveau, richtung):
    """Ein Niveau höher (+1) oder tiefer (−1); beim Rechnen ohne „Muttersprache“."""
    stufen = NIVEAUS[:3]
    i = max(0, min(len(stufen) - 1, (stufen.index(niveau) if niveau in stufen else 0) + richtung))
    return stufen[i]
