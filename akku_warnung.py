"""Akku-Ansagen.

Das Rückenmark schätzt den Ladestand (akku_pct im Zustand, rueckenmark.py Akku). Bisher sagte Momo ihn nur auf Nachfrage.
Jetzt sagt er es selbst, einmal je Stufe: bei 30 % „Mein Akku wird schwach“, bei 15 % „Ich muss gleich an die Steckdose“.
Wird er geladen, sagt er nichts. Eine Stufe gilt wieder als neu, sobald der Akku 5 % darüber liegt (Messrauschen beim Laufen
löst so keine zweite Ansage aus). Nur lesen und reden: Laufen sperrt das Rückenmark selbst (laufen_ab_prozent, 20 %).
"""

STUFEN = ((30, "schwach"), (15, "leer"))         # Prozent, Name; von oben nach unten
ERHOLT = 5                                       # so viele Prozent über der Stufe, dann darf sie wieder kommen

SAETZE = {
    "schwach": "Mein Akku wird schwach, noch etwa {p} Prozent.",
    "leer": "Ich muss gleich an die Steckdose. Mein Akku hat nur noch {p} Prozent.",
}
INFO = {"schwach": "Akku schwach: {p} %", "leer": "Akku fast leer: {p} %, bitte laden"}


class AkkuWarnung:
    def __init__(self):
        self.gesagt = set()                      # Stufen (Prozent), die schon angesagt sind

    def takt(self, prozent, laedt=False):
        """prozent: akku_pct vom Rückenmark (None = kein Wert). laedt: True, wenn er gerade geladen wird.
        → "schwach" / "leer" einmal beim Unterschreiten, sonst None. Fängt er tief an (z. B. 12 %), kommt nur „leer“."""
        if prozent is None: return None
        p = float(prozent)
        for g, _ in STUFEN:
            if p > g + ERHOLT: self.gesagt.discard(g)
        if laedt: return None
        for g, name in sorted(STUFEN):           # tiefste zuerst
            if p <= g and g not in self.gesagt:
                self.gesagt.update(x for x, _ in STUFEN if x >= g)
                return name
        return None


def satz(name, prozent):
    return SAETZE[name].format(p=int(round(float(prozent))))


def info(name, prozent):
    return INFO[name].format(p=int(round(float(prozent))))
