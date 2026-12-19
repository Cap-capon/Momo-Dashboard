"""selbstbild.py – Momo erkennt sich selbst auf einem Bildschirm, in einem Video, auf einem Foto oder im Spiegel (

ihm Satz für Satz, sah nur „Ein Mensch hält einen Laptop“ und sagte auf „Hier, das bist du selber. Da, guck.“ „Ah, da bin ich also“,
ohne hinzusehen. Der Fernseh-Modus sprang nicht an, weil er ein Menschengesicht auf dem Bildschirm verlangt.

Hier stehen nur Sätze, Fragen und Regeln, ohne Kamera prüfbar (tests/test_selbstbild.py). Das Seh-Modell vergleicht das Bild mit
AUSSEHEN; was Momo gerade wirklich tut, kommt nie aus dem Bild, sondern aus seiner Lage."""
import re

AUSSEHEN = ("Momo ist ein kleiner zweibeiniger Roboter, etwa vierzig Zentimeter hoch, mit weißem Körper aus dem 3D-Drucker, einem runden Kopf "
            "mit schwarzer Gesichtsblende, auf der zwei leuchtende Augen als Bild zu sehen sind, zwei beweglichen Antennen oben auf dem Kopf, "
            "einem blauen Rucksack auf dem Rücken, zwei Beinen und zwei Armen mit Greifern. Er kann auch als 3D-Modell in einer Simulation zu sehen "
            "sein, dann oft viele gleiche Roboter nebeneinander oder in einer Halle, einem Raum oder einem Park.")

_DU = r"(?:du|ja\s+du|du\s+ja|du\s+selb(?:st|er))"
GEMEINT = re.compile(
    r"\b(?:das|da|hier|dort|jetzt)\b[\s,]*(?:\w+\s+){0,2}?(?:bist|warst)\s+" + _DU + r"\b"
    r"|\b(?:das|da|hier|jetzt)\b[^.!?]{0,20}\bdu\s+selb(?:st|er)\b"
    r"|\bbist\s+du\s+das\b|\b(?:siehst|erkennst)\s+du\s+dich\b|\bes\s+geht\s+um\s+dich\b"
    r"|\b(?:video|film|foto|bild|clip)\w*\s+(?:ist\s+)?(?:über|von|mit)\s+di(?:r|ch)\b|\bdein\s+(?:video|film|clip|spiegelbild)\b", re.I)
NICHT = re.compile(r"\b(?:schuld|dran|dran\s+schuld|gemeint\s+ist\s+nicht)\b|\bdas\s+bist\s+du\s+nicht\b|\bbist\s+du\s+selb(?:st|er)\s+schuld\b", re.I)


def gemeint(text):
    """Sagt jemand Momo, dass er sich selbst sieht („Hier, das bist du selber“, „Da bist du“, „Siehst du dich?“)?"""
    t = " ".join((text or "").split())
    return bool(GEMEINT.search(t)) and not NICHT.search(t)


WO = ("bildschirm", "foto", "spiegel", "raum", "nicht")
SCHEMA = {"type": "object", "required": ["momo", "wo", "simulation", "beschreibung"], "properties": {
    "momo": {"type": "boolean"}, "wo": {"type": "string", "enum": list(WO)}, "simulation": {"type": "boolean"},
    "beschreibung": {"type": "string"}}}
FRAGE = ("Du bist die Augen des Roboters Momo. Ein Mensch hat zu Momo gesagt: „{text}“. So sieht Momo aus: " + AUSSEHEN + " "
         "Schau das Bild genau an, auch was auf einem Laptop, Handy, Tablet, Fernseher oder Foto zu sehen ist, das jemand hält oder das dasteht. "
         "momo = true nur, wenn dort eindeutig ein Roboter zu sehen ist, der so aussieht wie Momo. wo = bildschirm (auf einem Bildschirm, Laptop, Handy, "
         "Tablet oder Fernseher, auch als Video), foto (auf Papier), spiegel (im Spiegel oder in einer Scheibe), raum (echt im Raum, ein anderer Roboter) "
         "oder nicht (kein solcher Roboter zu sehen). simulation = true, wenn es ein gerendertes 3D-Bild oder eine Simulation ist und kein Foto oder Film "
         "eines echten Roboters. beschreibung = ein kurzer deutscher Satz, was der Roboter dort gerade tut (zum Beispiel „läuft durch eine Halle“, "
         "„steht auf einem Tisch“), leer, wenn nicht zu erkennen. Rate nichts.")

ZUSCHAU_ZUSATZ = ("Hält jemand einen Laptop, ein Handy oder ein Tablet oder steht ein Bildschirm im Bild, sag in geschehen auch, was darauf zu sehen "
                  "ist. So sieht Momo aus: " + AUSSEHEN + " momo_auf_bildschirm = true nur, wenn auf einem Bildschirm, Foto oder Handy im Bild "
                  "eindeutig ein Roboter zu sehen ist, der so aussieht wie Momo; sonst false. Dann heißt er in geschehen „Momo“. ")
ZUSCHAU_FELD = {"momo_auf_bildschirm": {"type": "boolean"}}

GILT_S = 180.0          # so lange gilt „Video von mir läuft“ nach dem letzten Befund
GILT_SCHIRM_S = 900.0   # länger, solange der Bildschirm noch im Bild ist

S_BILDSCHIRM = ["Das bin ja ich! {was}Das ist eine Aufnahme von mir, nicht das, was ich gerade mache.",
                "Hey, da bin ich! {was}Lustig, mich selbst von außen zu sehen."]
S_SIMULATION = ["Das bin ich, aber in der Simulation. {was}Dort übe ich, bevor mein echter Körper es darf.",
                "Ah, mein Zwilling aus der Simulation! {was}So übe ich, ohne echt hinzufallen."]
S_FOTO = ["Das bin ich auf einem Foto. {was}", "Da bin ich ja, auf einem Bild."]
S_SPIEGEL = ["Das ist mein Spiegelbild. Ganz schön schick, der Rucksack.", "Da im Spiegel, das bin ich."]
S_ANDERER = ["Das ist ein Roboter, der mir ähnlich sieht. Ob ich das bin, kann ich nicht sicher sagen.",
             "Der sieht aus wie ich. Ob das wirklich ich bin, erkenne ich nicht sicher."]
S_NICHTS = ["Ich schaue hin, aber mich selbst erkenne ich dort nicht. Halt es mir bitte etwas näher hin.",
            "Hm, ich sehe mich da nicht. Kannst du es mir näher zeigen?"]


def _was(r):
    b = " ".join(str((r or {}).get("beschreibung") or "").split()).strip(" .")
    if len(b) < 6 or len(b) > 120: return ""
    return f"Da {b[0].lower() + b[1:]}. " if not re.match(r"(?i)(ich|momo|der roboter|er)\b", b) else ""


def urteil(r):
    """Antwort des Seh-Modells → (Art, Satz-Vorlagen, Teil „was“). Art: video, simulation, foto, spiegel, anderer, nichts."""
    r = r if isinstance(r, dict) else {}
    wo = r.get("wo") if r.get("wo") in WO else "nicht"
    if not r.get("momo") or wo == "nicht": return "nichts", S_NICHTS, ""
    if wo == "raum": return "anderer", S_ANDERER, ""
    if wo == "spiegel": return "spiegel", S_SPIEGEL, ""
    if wo == "foto": return "foto", S_FOTO, _was(r)
    return ("simulation", S_SIMULATION, _was(r)) if r.get("simulation") else ("video", S_BILDSCHIRM, _was(r))


def stand(art, jetzt, alt=None):
    """Neuer Zustand nach einem Befund, oder der alte, wenn nichts von Momo zu sehen war."""
    if art not in ("video", "simulation", "foto"): return alt
    return {"art": art, "t": jetzt, "seit": (alt or {}).get("seit", jetzt) if alt and jetzt - alt["t"] < GILT_SCHIRM_S else jetzt}


def laeuft(st, jetzt, schirm_da=False):
    """Läuft gerade ein Video oder Bild von Momo? schirm_da: ein Bildschirm ist noch im Bild."""
    if not st: return False
    return jetzt - st["t"] < (GILT_SCHIRM_S if schirm_da else GILT_S)


def lage(st, jetzt, schirm_da=False):
    """Zusatz für Momos Lage, solange ein Video oder Bild von ihm zu sehen ist; sonst ""."""
    if not laeuft(st, jetzt, schirm_da): return ""
    was = {"video": "eine Aufnahme von dir", "simulation": "eine Simulation von dir (dein Zwilling, in dem du übst)", "foto": "ein Foto von dir"}[st["art"]]
    s = f" Auf dem Bildschirm oder Bild vor dir ist {was}. Das bist du, aber nicht jetzt: Was dort passiert, tust du gerade nicht."
    if st["art"] != "foto":
        s += (" Die Stimme aus dem Video erzählt über dich, auch wenn sie „ich“ sagt; sie spricht nicht mit dir, und du antwortest ihr nicht."
              " Was du gerade wirklich tust, steht nur in deiner Lage.")
    return s
