"""Musik-Ratespiel: Momo spielt ein Stück an, der Mensch rät.

Zwei Arten: „titel“ nimmt ein Lied aus den eigenen Musikdateien (/opt/momo/musik) und fragt nach Titel oder Künstler – der Name
steht im Dateinamen. „richtung“ nimmt freie Musik aus dem Internet Archive (nur wenn diese Quelle in den Einstellungen gewählt
ist) und fragt nach der Musikrichtung; solche Stücke kennt niemand beim Namen. Über yt-dlp wird für das Spiel nichts geladen.
"""
import difflib
import random
import re

NAME = "musikraten"
BESCHREIBUNG = ("Musik-Ratespiel. aktion start spielt ein Stück an, ohne es anzusagen: art titel = ein Lied aus den eigenen Musikdateien, der Mensch rät Titel "
                "oder Künstler; art richtung = freie Musik, der Mensch rät die Musikrichtung. aktion tipp prüft, was der Mensch geraten hat (tipp = seine Worte). "
                "aktion aufloesen verrät die Lösung, aktion ende hört auf. Die Lösung kennt nur das Werkzeug: Verrate und rate nichts selbst.")
PARAMETER = {"aktion": {"type": "string", "enum": ["start", "tipp", "aufloesen", "ende"]}, "art": {"type": "string", "enum": ["titel", "richtung"]},
             "tipp": {"type": "string", "description": "was der Mensch geraten hat, in seinen Worten"}}
NOETIG = ["aktion"]
VERSUCHE = 3
RICHTUNGEN = {"Jazz": ("jazz", r"jazz"), "Rock": ("rock", r"rock"), "Klassik": ("classical", r"klassi\w*|classical"), "Techno": ("techno", r"techno|elektro\w*|electro\w*"),
              "Reggae": ("reggae", r"reggae"), "Hip-Hop": ("hip hop", r"hip.?hop|rap"), "Ambient": ("ambient", r"ambient|chill\w*"), "Folk": ("folk", r"folk\w*")}


def titel_passt(loesung, tipp):
    """Trifft der Tipp den Namen des Stücks („Queen Bohemian Rhapsody“)? Ein kennzeichnendes Wort (ab vier Buchstaben) oder große Ähnlichkeit reicht."""
    l, t = re.sub(r"[^\wäöüß ]", " ", loesung.lower()), re.sub(r"[^\wäöüß ]", " ", (tipp or "").lower())
    worte = [w for w in l.split() if len(w) >= 4 and w not in ("feat", "live", "remix", "version", "official", "audio", "video", "track")]
    if any(re.search(r"\b%s\b" % re.escape(w), t) for w in worte): return True
    return bool(t.strip()) and difflib.SequenceMatcher(None, l.strip(), t.strip()).ratio() >= 0.6


def _aus(momo):
    try:
        if getattr(momo, "musik", None) is not None and momo.musik.laeuft: momo.musik.stopp(still=True)
    except Exception: pass
    momo.ratespiel = None


def ausfuehren(momo, aktion="start", art="", tipp=""):
    import musik
    z = momo.baustein[NAME]
    if aktion == "start":
        _aus(momo); z.clear()
        eigene = musik.lokal("")
        frei_an = "archiv" in [x.strip() for x in musik.QUELLE.split(",")]
        if art not in ("titel", "richtung"): art = "titel" if eigene else "richtung"
        if art == "titel":
            if not eigene: return ("Für das Titel-Raten braucht es eigene Musikdateien im Ordner /opt/momo/musik; dort liegt nichts. Sag das ehrlich"
                                   + (" und biete an, stattdessen die Musikrichtung zu raten." if frei_an else "."))
            name, pfad = eigene[0]
            stueck, z_neu, frage = (name, pfad, "lokal"), {"art": "titel", "loesung": name}, "Frag, wie das Lied heißt oder von wem es ist."
        else:
            if not frei_an: return "Für das Richtungs-Raten muss in den Einstellungen die Musikquelle „freie Musik (Internet Archive)“ gewählt sein. Sag das ehrlich."
            wort = random.choice(list(RICHTUNGEN))
            funde = musik.archiv(RICHTUNGEN[wort][0], 3)
            if not funde: return "Die freie Musik ist gerade nicht erreichbar. Sag das ehrlich."
            name, url = random.choice(funde)
            stueck, z_neu = (name, url, "titel"), {"art": "richtung", "loesung": wort}
            frage = "Frag, welche Musikrichtung das ist. Zur Wahl stehen: " + ", ".join(RICHTUNGEN) + "."
        momo._musik_obj()
        if getattr(momo, "musik", None) is None: return "Musik kann gerade nicht abgespielt werden. Sag das ehrlich."
        momo.ratespiel = True                                # dieses Stück wird nicht angesagt
        momo.musik.start([stueck])
        z.update(z_neu, versuche=0)
        return "Ein Stück läuft an. " + frage + " Nenne die Lösung nicht und gib keinen Hinweis."
    if "loesung" not in z: return "Es läuft kein Ratespiel. Frag, ob ihr eines anfangen wollt."
    loesung = z["loesung"]
    if aktion == "ende":
        _aus(momo); z.clear(); return "Das Ratespiel ist beendet."
    if aktion == "aufloesen":
        _aus(momo); z.clear(); return f"Aufgelöst: Das war {loesung}."
    richtig = titel_passt(loesung, tipp) if z["art"] == "titel" else bool(re.search(r"\b(%s)\b" % RICHTUNGEN[loesung][1], (tipp or "").lower()))
    z["versuche"] += 1
    if richtig:
        n = z["versuche"]; _aus(momo); z.clear()
        return f"Richtig! Das war {loesung}. Gebraucht: {n} Versuch{'e' if n != 1 else ''}."
    if z["versuche"] >= VERSUCHE:
        _aus(momo); z.clear(); return f"Leider nicht, und das war der letzte Versuch. Aufgelöst: Das war {loesung}."
    return f"Leider nicht. Das war Versuch {z['versuche']} von {VERSUCHE}. Gib keinen Hinweis auf die Lösung."
