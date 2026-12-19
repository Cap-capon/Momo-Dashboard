"""leute.py – alle Menschen im Bild gleichzeitig verfolgen (, „er muss mehrere Leute gleichzeitig erkennen,
aktuell sieht er immer nur einen“).

Momo schaut weiter einen Menschen an (sehen.SICHT["gesicht"]). Diese Liste führt daneben jedes Gesicht als eigene Spur: wo es ist
und wer es ist. Ein Name gilt erst nach TREFFER eindeutigen Merkmalen derselben Spur und höchstens einmal im Bild. Kein cv2 hier,
darum ohne Kamera prüfbar (tests/test_leute.py)."""
SPRUNG = 0.18            # Bildanteil: so weit wandert dasselbe Gesicht zwischen zwei Bildern höchstens (wie sehen.SPRUNG)
WEG_S = 1.5              # s ohne Fund, dann ist die Spur zu Ende (YuNet verliert Gesichter beim Kopfdrehen kurz)
TAKT = 0.7               # s zwischen zwei Merkmalen derselben Spur
TREFFER = 3              # Merkmale hintereinander, bevor ein Name gilt
FREMD_GROESSE = 0.10     # Gesichtsbreite / Bildbreite: erst ab hier wird „kenne ich nicht“ entschieden


class Leute:
    def __init__(self): self.spuren, self.nr = [], 0

    def takt(self, gesichter, jetzt, haupt=None, haupt_name=None):
        """gesichter: [(x, y, breite, hoehe)] als Bildanteil, x/y = linke obere Ecke. haupt: Index des angeschauten Gesichts, dessen
        Namen sehen.py bestimmt. → Spuren in der Reihenfolge der Gesichter."""
        mitten = [(x + b / 2, y + h / 2) for x, y, b, h in gesichter]
        paare = sorted((abs(mx - s["x"]) + abs(my - s["y"]), i, s["nr"]) for i, (mx, my) in enumerate(mitten) for s in self.spuren)
        zu, vergeben = {}, set()
        for ab, i, nr in paare:
            if ab > SPRUNG: break
            if i not in zu and nr not in vergeben: zu[i] = nr; vergeben.add(nr)
        aus = []
        for i, (x, y, b, h) in enumerate(gesichter):
            s = next((s for s in self.spuren if s["nr"] == zu.get(i)), None)
            if s is None:
                self.nr += 1
                s = {"nr": self.nr, "name": None, "kandidat": None, "treffer": 0, "fremd": 0, "merkmal_t": 0.0, "seit": jetzt}
                self.spuren.append(s)
            s.update(x=mitten[i][0], y=mitten[i][1], groesse=b, rahmen=[x, y, b, h], t=jetzt, haupt=i == haupt)
            aus.append(s)
        self.spuren = [s for s in self.spuren if jetzt - s["t"] <= WEG_S]
        for s in self.spuren:
            if s["t"] < jetzt: s["haupt"] = False
        if haupt is not None and aus[haupt]["name"] != haupt_name:
            aus[haupt].update(name=haupt_name, kandidat=haupt_name, treffer=0, fremd=0)
        if haupt_name not in (None, "?"):
            for s in self.spuren:                          # derselbe Mensch steht nicht zweimal im Bild
                if not s["haupt"] and s["name"] == haupt_name: s.update(name=None, kandidat=None, treffer=0)
        return aus

    def faellig(self, jetzt, klein=0.0):
        """Die Nebenspur, deren Merkmal am längsten her ist, oder None. Höchstens eine je Bild: der Blick soll nicht stocken."""
        f = [s for s in self.spuren if not s["haupt"] and s["t"] == jetzt and s["groesse"] >= klein and jetzt - s["merkmal_t"] >= TAKT]
        return min(f, key=lambda s: s["merkmal_t"]) if f else None

    def merkmal(self, s, urteil, jetzt):
        """urteil: Name, "fremd" oder None (unsicher). → Name, wenn diese Spur damit neu erkannt ist, sonst None."""
        s["merkmal_t"] = jetzt
        if urteil == "fremd":
            s["treffer"], s["kandidat"] = 0, None
            if s["groesse"] >= FREMD_GROESSE:
                s["fremd"] += 1
                if s["fremd"] >= TREFFER: s["name"] = "?"
            return None
        if not urteil or any(o is not s and o["name"] == urteil for o in self.spuren):
            s["treffer"] = 0; return None
        s["treffer"] = s["treffer"] + 1 if s["kandidat"] == urteil else 1
        s["kandidat"], s["fremd"] = urteil, 0
        if s["treffer"] < TREFFER or s["name"] == urteil: return None
        s["name"] = urteil
        return urteil

    def liste(self):
        """Für Anzeige und Lage, von links nach rechts im Bild."""
        return [{"name": s["name"], "rahmen": s["rahmen"], "x": s["x"], "y": s["y"], "groesse": s["groesse"], "haupt": s["haupt"]}
                for s in sorted(self.spuren, key=lambda s: s["x"])]

    def andere(self, jetzt):
        """Alle außer dem, den Momo anschaut: {"namen", "fremd", "unklar", "t"} oder None."""
        r = [s for s in self.spuren if not s["haupt"]]
        if not r: return None
        return {"namen": sorted(s["name"] for s in r if s["name"] not in (None, "?")), "fremd": sum(s["name"] == "?" for s in r),
                "unklar": sum(s["name"] is None for s in r), "t": jetzt}


def satz(andere, menschen=0):
    """Wer noch da ist, für Momos Lage. menschen: Zahl aus der Gegenstands-Suche (zählt auch abgewandte)."""
    a = andere or {"namen": [], "fremd": 0, "unklar": 0}
    n = 1 + len(a["namen"]) + a["fremd"] + a.get("unklar", 0)
    teile = list(a["namen"])
    if a["fremd"]: teile.append("jemand, den du nicht kennst" if a["fremd"] == 1 else f"{a['fremd']} Menschen, die du nicht kennst")
    if a.get("unklar"): teile.append("jemand, den du noch nicht sicher erkennst" if a["unklar"] == 1 else f"{a['unklar']} Menschen, die du noch nicht sicher erkennst")
    if n == 1: return f" Im Raum sind wohl {menschen} Menschen, aber du siehst nur ein Gesicht." if menschen > 1 else ""
    return f" Du siehst {n} Menschen gleichzeitig. Außerdem im Bild: " + ", ".join(teile) + "." + \
        (f" Im Raum sind wohl {menschen}, nicht alle schauen her." if menschen > n else "")
