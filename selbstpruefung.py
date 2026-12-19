#!/usr/bin/env python3
"""selbstpruefung.py – Momo merkt selbst, wenn seine Antwort danebenlag, und entscheidet selbst, was er dann tut.

Auftrag (LinkedIn-Frage „Merkt Momo selbst, wenn eine schnelle Antwort danebengeht?“, Karte „Merken und
selbst entscheiden“). Plan:

Zwei Wege, beide ohne Wartezeit vor der Antwort:
1. Reaktion des Menschen: Im nächsten Satz widerspricht er („nein, das meinte ich nicht“), stutzt („hä?“) oder stellt dieselbe
   Frage noch einmal. Dann entscheidet `entscheiden`, ob Momo sich mit dem großen Gehirn korrigiert, nachfragt oder zugibt,
   dass er es nicht sicher weiß. `hinweis` liefert den Satz dafür an das Sprachmodell (Wortlaut kommt vom Modell).
2. Eigene Nachprüfung: Hat das kleine Modell eine Wissensfrage beantwortet, weil der Server zu langsam war, fragt Momo das
   große Gehirn danach im Hintergrund, ob die Antwort stimmt (`pruef_nachrichten`/`pruef_ergebnis`). Liegt sie falsch und hat
   noch niemand weitergeredet, korrigiert er sich von selbst.

Alles hier ist feste Regel im Programm, ohne Sprachmodell, damit es prüfbar bleibt. Höchstens eine Korrektur je Frage.
"""
import difflib
import re

FENSTER_S = 90.0             # so lange nach einer Antwort gilt der nächste Satz als Reaktion darauf (MESSEN)
GLEICHE_FRAGE = 0.78         # Ähnlichkeit, ab der „dieselbe Frage noch einmal“ gilt (MESSEN)
NACHPRUEF_S = 20.0           # so lange darf die eigene Nachprüfung beim großen Gehirn dauern; danach lohnt die Korrektur nicht mehr
NACHPRUEF_TIMEOUT = 15       # s: Wartezeit auf den Server für die Nachprüfung (läuft im Hintergrund)
UNSICHER_LP = -0.3           # Hör-Sicherheit darunter: lieber nachfragen als korrigieren (wie LERN_LOGPROB in gespraech.py)

# Klarer Widerspruch: gilt immer, auch wenn Momo zuletzt selbst etwas gefragt hat.
_KLAR = re.compile(
    r"\b(?:das\s+(?:meinte|meine)\s+ich\s+(?:doch\s+)?(?:gar\s+)?nicht|(?:hab|habe)\s+ich\s+(?:doch\s+)?(?:gar\s+)?nicht\s+gefragt|"
    r"du\s+hast\s+mich\s+(?:wohl\s+|da\s+)?(?:falsch|nicht\s+richtig)\s+verstanden|du\s+hast\s+(?:das\s+)?falsch\s+verstanden|"
    r"das\s+stimmt\s+(?:doch\s+|so\s+|gar\s+)?nicht|stimmt\s+doch\s+gar\s+nicht|"
    r"that'?s\s+(?:not\s+what\s+i\s+(?:meant|asked)|wrong)|you\s+misunderstood|ich\s+meinte\s+(?:eigentlich|doch|aber))\b", re.I)
# „Das ist falsch/Quatsch“: nur als kurzer Satz am Anfang (sonst oft über Dritte: „Was der im Fernsehen sagt, das ist doch Quatsch“).
_KLAR_KURZ = re.compile(r"^\W*(?:nein\W+)?das\s+ist\s+(?:doch\s+|v[öo]llig\s+|total\s+|aber\s+)?(?:falsch|quatsch|unsinn|bl[öo]dsinn)\b", re.I)
# Kurzer Widerspruch am Satzanfang: nur, wenn Momos letzte Antwort keine Frage war (sonst ist „nein“ einfach die Antwort).
_KURZ = re.compile(r"^\W*(?:nein|nee|n[öo]|falsch|quatsch|unsinn|stimmt\s+nicht)\b|^\W*(?:no|wrong)\W*$", re.I)
# „Nein, danke“, „Nö, alles gut“, „Nee, ich wollte noch was fragen“: höflich ablehnen oder Themenwechsel, kein Widerspruch.
_HOEFLICH = re.compile(r"\b(?:danke|alles\s+gut|schon\s+gut|passt|wie\s+s[üu](?:ß|ss)|s[üu](?:ß|ss)|ich\s+wollte|ich\s+mein(?:e)?\s+ja\s+nur|egal|lass\s+mal|"
                       r"kein\s+problem|nicht\s+schlimm|macht\s+nichts|gerade\s+nicht|jetzt\s+nicht|sp[äa]ter|no\s+problem|thanks)\b", re.I)
# Stutzen: Der Mensch versteht die Antwort nicht. Nur als ganzer, kurzer Satz.
_STUTZEN = re.compile(r"^\W*(?:h[äa]+\s*\?|hä+h?|hm+\s*\?|wie\s+bitte|was\s*\?|wie\s+jetzt|h[äa]\s*was|was\s+redest\s+du\s+da|wovon\s+redest\s+du|"
                      r"was\s+soll\s+das\s+(?:denn\s+)?(?:hei(?:ß|ss)en|bedeuten)|what\s*\?|huh)\W*$", re.I)
# Fragen nach Wissen, Rechnen, Erklärung: dort lohnt die eigene Nachprüfung, bei Plaudern nicht.
_WISSEN = re.compile(r"\b(?:wie\s+(?:viel|viele|hoch|weit|lang|alt|gro(?:ß|ss)|schwer|schnell|funktioniert|macht\s+man|hei(?:ß|ss)t)|warum|wieso|weshalb|"
                     r"wann|wo(?:her|hin)?|wer\s+(?:war|ist|hat)|was\s+(?:ist|sind|war|bedeutet|hei(?:ß|ss)t)|welche[rsnm]?|erkl[äa]r|rechne|"
                     r"wie\s+spät|hauptstadt|unterschied|how\s+(?:many|much|far|old|tall|does)|why|when|where|who\s+(?:is|was)|what\s+(?:is|are|was))\b"
                     r"|\d+\s*(?:mal|plus|minus|durch|geteilt|[x×*/+-])\s*\d+", re.I)


def _norm(t):
    t = re.sub(r"\bmomo\b", "", (t or "").lower())
    return " ".join(re.sub(r"[^\wäöüß ]", " ", t).split())


def wissensfrage(text):
    """True, wenn der Satz nach Wissen, einer Erklärung oder einer Rechnung fragt."""
    return bool(_WISSEN.search(text or ""))


def merken(frage, antwort, quelle, jetzt, lp=None, sicher=True, verworfen=0, server_fiel_aus=False, korrektur_von=None):
    """Was Momo zu seiner letzten Antwort festhält. quelle: "gross" (Server) oder "klein" (Jetson).
    korrektur_von: die ursprüngliche Frage, wenn diese Antwort schon eine Korrektur war (dann gilt sie als Frage)."""
    if korrektur_von is not None: frage = korrektur_von
    return {"frage": frage or "", "antwort": antwort or "", "quelle": quelle, "t": jetzt, "lp": lp, "sicher": bool(sicher),
            "verworfen": int(verworfen or 0), "server_fiel_aus": bool(server_fiel_aus), "korrigiert": korrektur_von is not None,
            "frage_von_momo": (antwort or "").rstrip().endswith("?"),
            "ursprung": korrektur_von if korrektur_von is not None else (frage or "")}


def reaktion(letzte, text, jetzt):
    """Ist `text` eine Reaktion des Menschen, die zeigt, dass Momos letzte Antwort danebenlag?
    → "widerspruch" | "stutzen" | "nochmal" | None.
    Ein kurzes „Nein“ zählt nur nach einer Wissensfrage (sonst ist es meist Ablehnen oder Antworten) und nicht bei „Nein, danke“."""
    if not letzte or not text or jetzt - letzte["t"] > FENSTER_S: return None
    if _KLAR.search(text) or (_KLAR_KURZ.search(text) and len(text.split()) <= 7): return "widerspruch"
    if _KURZ.search(text) and not letzte.get("frage_von_momo") and wissensfrage(letzte["frage"]) and not _HOEFLICH.search(text):
        return "widerspruch"
    if _STUTZEN.search(text) and not letzte.get("frage_von_momo"): return "stutzen"
    a, b = _norm(letzte["frage"]), _norm(text)
    if len(b.split()) >= 3 and difflib.SequenceMatcher(None, a, b).ratio() >= GLEICHE_FRAGE: return "nochmal"
    return None


def entscheiden(letzte, befund, gross_da):
    """Was Momo selbst tut, wenn er merkt, dass er danebenlag.
    → "korrigieren" (neu überlegen, mit dem großen Gehirn, wenn da), "nachfragen" (er hat wohl falsch gehört),
      "zugeben" (nichts Besseres da: ehrlich sagen, dass er es nicht sicher weiß), None (nichts tun)."""
    if not befund: return None
    if letzte.get("korrigiert"): return "zugeben"                     # schon einmal korrigiert: nicht noch einmal raten
    hoer_unsicher = (not letzte.get("sicher", True)) or (letzte.get("lp") is not None and letzte["lp"] < UNSICHER_LP)
    if hoer_unsicher or (befund == "stutzen" and letzte.get("quelle") == "gross"): return "nachfragen"
    if gross_da: return "korrigieren"
    return "zugeben" if letzte.get("quelle") == "klein" else "nachfragen"


_GRUND = {"widerspruch": "Der Mensch hat deiner letzten Antwort widersprochen.",
          "stutzen": "Der Mensch hat deine letzte Antwort nicht verstanden.",
          "nochmal": "Der Mensch hat dieselbe Frage noch einmal gestellt, deine letzte Antwort hat also nicht gepasst."}


def hinweis(aktion, letzte, befund):
    """Satz für die Lage des Sprachmodells: was Momo jetzt tun soll. Nicht vorlesen."""
    if not aktion: return ""
    alt = f" Deine letzte Antwort war: „{letzte['antwort'][:200]}“ auf „{letzte['frage'][:200]}“."
    g = _GRUND.get(befund, "")
    if aktion == "korrigieren" and befund == "nochmal":
        return (f" Selbstprüfung: {g}{alt} Prüf selbst, ob deine Antwort gepasst hat. Lag sie daneben, gib das in einem kurzen Halbsatz zu "
                "und antworte richtig. Stimmte sie, sag sie noch einmal kurz mit anderen Worten.")
    if aktion == "korrigieren":
        return (f" Selbstprüfung: {g}{alt} Gib in einem kurzen Halbsatz zu, dass du danebenlagst, ohne dich lang zu entschuldigen, "
                "und beantworte dann richtig, was der Mensch wirklich wissen will. Bist du dir auch jetzt nicht sicher, sag das ehrlich.")
    if aktion == "nachfragen":
        return (f" Selbstprüfung: {g}{alt} Wahrscheinlich hast du ihn falsch verstanden. Rate nicht noch einmal: "
                "frag in einem kurzen Satz nach, was er genau meint.")
    return (f" Selbstprüfung: {g}{alt} Du hast schon einmal neu überlegt oder hast gerade kein besseres Wissen. Sag ehrlich in einem kurzen Satz, "
            "dass du es nicht sicher weißt, und erfinde nichts. Du kannst anbieten, im Internet nachzusehen oder es später nachzuschlagen.")


def nachpruefen_noetig(letzte):
    """Eigene Nachprüfung im Hintergrund: nur wenn das kleine Modell einspringen musste und es um Wissen ging."""
    return bool(letzte and letzte.get("quelle") == "klein" and letzte.get("server_fiel_aus") and not letzte.get("korrigiert")
                and letzte.get("sicher", True) and wissensfrage(letzte["frage"]) and letzte["antwort"].strip())


def pruef_nachrichten(letzte):
    """Nachrichten für das große Gehirn: Stimmt Momos schnelle Antwort?"""
    return [{"role": "system", "content": "Du prüfst kurze gesprochene Antworten eines kleinen Roboters auf sachliche Fehler. "
             "Antworte nur mit OK, wenn die Antwort im Kern stimmt oder eine Meinung, ein Gefühl oder Plaudern ist. "
             "Ist sie sachlich falsch, antworte mit KORREKTUR: und danach der richtigen Antwort in höchstens zwei kurzen Sätzen."},
            {"role": "user", "content": f"Frage: {letzte['frage'][:400]}\nAntwort des Roboters: {letzte['antwort'][:600]}"}]


def pruef_ergebnis(roh):
    """→ (falsch: bool, richtige Antwort oder "")."""
    roh = re.sub(r"<think>.*?</think>", "", roh or "", flags=re.S).strip()
    m = re.match(r"^\W*KORREKTUR\s*:\s*(.+)", roh, re.I | re.S)
    if m and m.group(1).strip(): return True, " ".join(m.group(1).split())[:400]
    return False, ""


def korrektur_anstoss(letzte, richtig):
    """Anstoß (intern) für Momos eigene Korrektur, wenn niemand weitergeredet hat."""
    return (f"(Selbstprüfung, nicht vorlesen: Du hast eben auf „{letzte['frage'][:200]}“ geantwortet: „{letzte['antwort'][:200]}“. "
            f"Dein großes Gehirn sagt, das stimmt nicht. Richtig ist: {richtig} Sag von dir aus in ein bis zwei kurzen Sätzen, "
            "dass du dich eben vertan hast, und dann das Richtige. Keine lange Entschuldigung.)")
