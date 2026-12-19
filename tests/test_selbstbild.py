"""Momo erkennt sich auf Bildschirm, Video, Foto: python3 tests/test_selbstbild.py"""
import ast, os, re, sys
O = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, O)
import selbstbild as s
fehler = 0
def check(n, ok, info=""):
    global fehler; fehler += not ok; print(("✓ " if ok else "✗ ") + n, "" if ok else info)

JA = ["Hier, das bist du selber. Da, guck.", "Jetzt bist du selber.", "Momo, es geht um dich.", "Das bist du!", "Guck mal, das bist du",
      "Da bist du.", "Hier bist du ja", "Siehst du dich?", "Erkennst du dich?", "Bist du das?", "Das bist ja du", "Das Video ist über dich",
      "Das ist dein Video", "Schau mal, da bist du selbst", "Das warst du", "Da, das bist du in der Simulation"]
NEIN = ["Wo bist du?", "Bist du da?", "Wie geht es dir?", "Das bin ich", "Hier siehst du mich", "Du bist selber schuld", "Das bist du nicht",
        "Bist du müde?", "Was machst du da?", "Ich bin hier", "Da bist du selber schuld", "Hast du Hunger?", "Du bist toll"]
f = [x for x in JA if not s.gemeint(x)] + [x for x in NEIN if s.gemeint(x)]
check("Sätze: gemeint oder nicht", not f, f)

a, _, w = s.urteil({"momo": True, "wo": "bildschirm", "simulation": False, "beschreibung": "läuft durch eine Halle"})
check("Video auf dem Laptop", a == "video" and w == "Da läuft durch eine Halle. ", (a, w))
check("Simulation", s.urteil({"momo": True, "wo": "bildschirm", "simulation": True, "beschreibung": ""})[0] == "simulation")
check("Foto, Spiegel", s.urteil({"momo": True, "wo": "foto"})[0] == "foto" and s.urteil({"momo": True, "wo": "spiegel"})[0] == "spiegel")
check("Echter Roboter im Raum: nicht sicher er", s.urteil({"momo": True, "wo": "raum"})[0] == "anderer")
check("Nichts zu sehen, kaputte Antwort", s.urteil({"momo": False, "wo": "bildschirm"})[0] == "nichts" and s.urteil(None)[0] == "nichts"
      and s.urteil({"momo": True, "wo": "quatsch"})[0] == "nichts")
check("Beschreibung in Ich-Form wird nicht vorgelesen", s.urteil({"momo": True, "wo": "bildschirm", "beschreibung": "Ich laufe"})[2] == "")
for art in ("video", "simulation", "foto", "spiegel", "anderer", "nichts"):
    for v in {"video": s.S_BILDSCHIRM, "simulation": s.S_SIMULATION, "foto": s.S_FOTO, "spiegel": s.S_SPIEGEL, "anderer": s.S_ANDERER, "nichts": s.S_NICHTS}[art]:
        t = v.format(was="Da steht er. ")
        if "–" in t or "—" in t or "{" in t: check(f"Satz sauber ({art})", False, t)

st = s.stand("video", 1000.0)
check("Zustand gesetzt", st and st["art"] == "video" and s.laeuft(st, 1100.0))
check("Ohne Bildschirm endet er nach GILT_S", not s.laeuft(st, 1000.0 + s.GILT_S + 1) and s.laeuft(st, 1000.0 + s.GILT_S + 1, schirm_da=True))
check("Kein Befund ändert nichts", s.stand("nichts", 1200.0, st) is st and s.stand("anderer", 1200.0, None) is None)
check("seit bleibt beim gleichen Video", s.stand("video", 1300.0, st)["seit"] == 1000.0)
l = s.lage(st, 1010.0)
check("Lage: Aufnahme, nicht jetzt, Stimme nicht an ihn", "Aufnahme" in l and "nicht jetzt" in l and "antwortest ihr nicht" in l and "Lage" in l, l)
check("Lage leer, wenn nichts läuft", s.lage(None, 1.0) == "" and s.lage(st, 1e9) == "")
check("Foto: keine Stimme erwähnt", "Stimme" not in s.lage(s.stand("foto", 0.0), 1.0))
check("Aussehen ohne Menschendaten", not re.search(r"Steffen|Huntscha", s.AUSSEHEN + s.FRAGE + s.ZUSCHAU_ZUSATZ))
check("Frage formatierbar", "„Das bist du“" in s.FRAGE.format(text="Das bist du"))

q = open(os.path.join(O, "gespraech.py"), encoding="utf-8").read(); ast.parse(q)
check("gespraech.py: Auslöser vor „Guck dahin“", q.find("selbstbild.gemeint(text) and self.selbst_sehen") < q.find("hinschauen.gemeint(text) and self.dahin_schauen"))
check("gespraech.py: Zuschauen fragt nach Momo auf dem Bildschirm", "**selbstbild.ZUSCHAU_FELD" in q and "selbstbild.ZUSCHAU_ZUSATZ" in q and 'r.get("momo_auf_bildschirm") is True' in q)
check("gespraech.py: Video von Momo zählt als laufender Film", "film_ = selbstbild.laeuft(momo.selbst_bild" in q)
check("gespraech.py: Lage bekommt den Hinweis", "ueber += selbstbild.lage(self.selbst_bild" in q)
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(1 if fehler else 0)
