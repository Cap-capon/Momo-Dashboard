"""hinschauen.py – „Guck dahin“: in die gezeigte Richtung schauen (, „wenn man irgendwo hinzeigt und ihm sagt
guck dahin, muss er auch hinschauen, aktuell sieht er immer nur mich an“).

Das eigene Seh-Modell auf dem Jetson sucht im Kamerabild Arm und Hand des Menschen. Daraus wird ein Punkt im Bild (0…1) oder knapp
daneben; den Kopf dreht hals.py mit seinen üblichen Grenzen. Nur Rechnung und Texte hier (tests/test_hinschauen.py)."""
import math, re

_V = r"\b(?:schau|guck|kuck|sieh|blick)(?:e|st|t|en)?\b(?:\s+(?:doch|mal|bitte|jetzt|einfach|kurz|dir|das|auch|momo|du|selbst))*[\s,]+"
DAHIN = re.compile(_V + r"(?:dahin|dorthin|hierhin|da\s*hin|da\s*(?:drüben|hinten|vorne|oben|unten|rüber|hinüber|lang)|dort(?:\s+(?:drüben|hinten|vorne|oben|unten))?"
                   r"|rüber|hinüber|nach\s+(?:links|rechts|oben|unten|hinten|drüben|da|dort)|(?:links|rechts|hoch|runter)\b"
                   r"|wo(?:hin)?\s+ich\s+(?:hin)?zeige?|da\s*[.!?]*$)"
                   r"|\b(?:siehst du|was ist|kennst du)\s+(?:das\s+)?(?:da|dort)\s+(?:drüben|hinten|oben|unten|vorne)\b"
                   r"|\bich\s+zeige?\s+(?:da|dort)(?:hin|\s+(?:drüben|hinten|oben|unten))?\b", re.I)
WIEDER_HER = re.compile(_V + r"(?:wieder\s+)?(?:mich\s+(?:wieder\s+)?an|(?:wieder\s+)?(?:zu mir|hierher|her))\b", re.I)
NICHT = re.compile(r"\b(?:ich|wir|er|sie)\s+(?:schau|guck|kuck|blick)|\b(?:schau|guck|kuck|sieh)\w*\s+nicht\b", re.I)

SCHEMA = {"type": "object", "required": ["zeigt", "arm", "hand", "ziel_im_bild", "ziel"], "properties": {
    "zeigt": {"type": "boolean"}, "ziel_im_bild": {"type": "boolean"},
    **{k: {"type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "integer"}} for k in ("arm", "hand", "ziel")}}}
FRAGE = ("Du bist die Augen des Roboters Momo. Ein Mensch hat gesagt: „{text}“. Zeigt er mit Arm, Hand oder Finger in eine Richtung? "
         "Punkte sind [x, y] im Bild, beide von 0 bis 1000, [0, 0] ist oben links. zeigt = true nur, wenn ein ausgestreckter Arm oder Finger zu sehen ist. "
         "arm = der Ellenbogen oder Unterarm des zeigenden Arms (bei einer Hand allein: das Handgelenk), hand = die Spitze des Fingers oder der Hand. "
         "ziel_im_bild = true nur, wenn das, worauf er zeigt, selbst im Bild zu sehen ist; ziel = dessen Mitte, sonst [0, 0]. "
         "Ist zeigt false, sind alle Punkte [0, 0].")
BESCHREIB_SCHEMA = {"type": "object", "required": ["beschreibung"], "properties": {"beschreibung": {"type": "string"}}}
BESCHREIB = ("Du bist die Augen des Roboters Momo. Ein Mensch hat gesagt: „{text}“, und Momo hat den Kopf dorthin gedreht. Was ist dort, nahe der Bildmitte, zu sehen? "
             "beschreibung = ein bis zwei kurze deutsche Sätze, die Momo so sagen kann, beginnend mit „Ich sehe“. Nenne nur, was eindeutig zu sehen ist, und rate nichts dazu.")
S_WOHIN = ["Wohin genau? Zeig bitte mit ausgestrecktem Arm, sodass ich ihn sehe.", "Ich sehe deinen Arm nicht. Zeig nochmal deutlich in die Richtung."]
S_NICHTS = ["Ich schaue hin, erkenne dort aber nichts Bestimmtes.", "Da schaue ich gerade hin. Ich kann aber nichts sicher erkennen."]

WEIT = 0.75              # so weit hinter der Handspitze liegt das Ziel, wenn es nicht im Bild ist (Bildanteil)
RAND = (-0.4, 1.4)       # weiter außerhalb des Bildes nicht: ein Schritt des Kopfes, kein Rundumblick
BLICK_S = 20.0           # höchstens so lange schaut er dorthin, dann wieder zum Menschen
WORT = {"links": (-0.25, 0.5), "rechts": (1.25, 0.5), "oben": (0.5, -0.2), "hoch": (0.5, -0.2), "unten": (0.5, 1.2), "runter": (0.5, 1.2)}


def gemeint(text):
    """Soll Momo irgendwohin schauen? → True/False."""
    return bool(DAHIN.search(text or "")) and not NICHT.search(text or "")


def _punkt(p):
    try: x, y = float(p[0]) / 1000, float(p[1]) / 1000
    except (TypeError, ValueError, IndexError): return None
    return (x, y) if 0 <= x <= 1 and 0 <= y <= 1 and (x or y) else None


def blickziel(r, text=""):
    """Antwort des Seh-Modells → (x, y, Grund) im Bild (darf knapp daneben liegen) oder None. Der Arm zählt vor dem Wort:
    „links“ ist bei zwei, die sich gegenüberstehen, nicht eindeutig. Ohne Arm gilt das Wort aus Momos Sicht."""
    if isinstance(r, dict) and r.get("zeigt"):
        arm, hand, ziel = (_punkt(r.get(k)) for k in ("arm", "hand", "ziel"))
        if r.get("ziel_im_bild") and ziel and not (hand and math.dist(ziel, hand) < 0.06): return ziel[0], ziel[1], "das Gezeigte im Bild"
        if arm and hand and math.dist(arm, hand) >= 0.03:
            l = math.dist(arm, hand); ux, uy = (hand[0] - arm[0]) / l, (hand[1] - arm[1]) / l
            k = lambda v: max(RAND[0], min(RAND[1], v))
            return k(hand[0] + WEIT * ux), k(hand[1] + WEIT * uy), "in Richtung des Arms"
    for wort, (x, y) in WORT.items():
        if re.search(rf"\b{wort}\b", text or "", re.I): return x, y, f"„{wort}“ aus Momos Sicht"
    return None
