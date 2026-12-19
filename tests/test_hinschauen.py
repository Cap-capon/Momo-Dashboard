"""„Guck dahin“ und Aufwach-Sätze ohne Momos Pakete prüfen: python3 tests/test_hinschauen.py"""
import ast, json, os, random, re, sys, tempfile, time
O = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, O)
import hinschauen as h
fehler = 0
def check(n, ok, info=""):
    global fehler; fehler += not ok; print(("✓ " if ok else "✗ ") + n, "" if ok else info)
JA = ["Guck dahin.", "Momo, guck mal dahin!", "Schau mal da drüben", "Schau dorthin", "Guck mal da", "Schau mal nach links", "Guck mal rüber", "Kuck mal da hin.", "Was ist das da hinten?",
      "Schau mal, wohin ich zeige", "Guck nach oben", "Siehst du das da drüben?", "Schau bitte mal da oben", "Momo, schau dahin, wo ich zeige", "Guck mal dort"]
NEIN = ["Schau nach dem Wetter", "Schau mal nach, wie das Wetter wird", "Schau mich an", "Guck mal, deine Beine", "Ich guck mal da rein", "Wir schauen nach links", "Guck nicht dahin", "Das sieht gut aus", "Bist du da?", "Schau nach Nachrichten", "Da ist er ja"]
f = [x for x in JA if not h.gemeint(x)] + [x for x in NEIN if h.gemeint(x)]; check("Sätze: gemeint oder nicht", not f, f)
her = ["Schau mich wieder an", "Guck mich an", "Schau wieder zu mir", "Guck wieder her"]
f = [x for x in her if not h.WIEDER_HER.search(x) or h.gemeint(x)]; check("„Schau mich wieder an“ beendet den Blick", not f, f)
z = lambda **k: h.blickziel({"zeigt": True, "arm": [0, 0], "hand": [0, 0], "ziel": [0, 0], "ziel_im_bild": False, **k})
r = z(arm=[500, 500], hand=[650, 500]); check("Arm nach rechts im Bild: Ziel rechts außerhalb", r[0] > 1 and abs(r[1] - 0.5) < 0.01, r)
r = z(arm=[500, 600], hand=[400, 400]); check("Arm schräg nach links oben", r[0] < 0.2 and r[1] < 0, r)
r = z(arm=[500, 500], hand=[600, 500], ziel=[820, 300], ziel_im_bild=True); check("Ziel im Bild geht vor", r[:2] == (0.82, 0.3), r)
r = z(arm=[500, 500], hand=[600, 500], ziel=[605, 500], ziel_im_bild=True); check("Ziel gleich Hand: Richtung des Arms", r[0] > 1, r)
check("Immer in den Grenzen", all(h.RAND[0] <= w <= h.RAND[1] for _ in range(500) for w in (z(arm=[random.randint(1, 1000), random.randint(1, 1000)], hand=[random.randint(1, 1000), random.randint(1, 1000)]) or (0, 0, ""))[:2]))
check("Kein Arm, kein Wort: nachfragen", h.blickziel({"zeigt": False}, "guck dahin") is None and h.blickziel({}, "guck dahin") is None and z(arm=[500, 500], hand=[501, 500]) is None)
check("Kaputte Antwort stört nicht", h.blickziel({"zeigt": True, "arm": None, "hand": "x", "ziel": [5000, 1]}, "guck dahin") is None)
check("Wort ohne Arm", h.blickziel({}, "schau nach links")[0] < 0 and h.blickziel({}, "schau nach oben")[1] < 0)

q = open(os.path.join(O, "gespraech.py"), encoding="utf-8").read(); raum = {"random": random, "re": re, "os": os, "json": json, "time": time}
will = {"tageszeit", "wach_satz", "wach_aufgabe", "anders_als", "gruesse_laden", "S_WACH_ZEIT", "S_RUF_WACH", "GRUSS_DATEI", "GRUSS_MERKEN", "gruss_aufgabe", "_LAUF_SAGT", "_LAUF_DOCH_NICHT", "lauf_prahlerei"}
for k in ast.parse(q).body:
    if getattr(k, "name", "") in will or any(getattr(t, "id", "") in will for t in getattr(k, "targets", [])): exec(ast.unparse(k), raum)
for std in (7, 11, 13, 20, 2):
    l = []
    n = len(raum["S_WACH_ZEIT"][raum["tageszeit"](std)[0]])
    for _ in range(n): l.append(raum["wach_satz"](std, l))
    check(f"{std} Uhr: {n} verschiedene Sätze, bevor einer wiederkommt", len(set(l)) == n and n >= 5, l)
a = raum["wach_aufgabe"](["Na endlich, Steffen! Wie war dein Tag?", "So, da bin ich wieder."], 14)
check("Aufgabe nennt letzte Grüße und ihre Anfänge", "„Na endlich“" in a and "„So da“" in a and "Nachmittag" in a, a)
check("Ohne Vorgeschichte kein leerer Hinweis", "Deine letzten" not in raum["wach_aufgabe"]([], 14))
raum["GRUSS_DATEI"] = os.path.join(tempfile.mkdtemp(), "g.json"); check("Merkzettel fehlt: leer", raum["gruesse_laden"]() == [])
open(raum["GRUSS_DATEI"], "w").write("kaputt"); check("Merkzettel kaputt: leer", raum["gruesse_laden"]() == [])
json.dump([str(i) for i in range(20)], open(raum["GRUSS_DATEI"], "w")); check("Merkzettel: nur die letzten", raum["gruesse_laden"]() == [str(i) for i in range(12, 20)])
ja = ["Ich lauf ja schließlich schon ein bisschen – wenn auch noch intern.", "Ich bin gestern durch das Zimmer gelaufen.", "Ich kann jetzt laufen.",
      "Pass auf, ich laufe seit sechzehn Minuten, und jetzt will ich auch noch YouTuber werden.", "Ich hab die Musik gerade ausgelassen und fokussiere mich aufs Laufen.",
      "Zweiundzwanzig Uhr fünfunddreißig – ich sitze hier und laufe seit vierundzwanzig Minuten, das ist mein längster Laufversuch bisher."]
nein = ["Ich kann noch nicht laufen.", "Wenn meine Gelenke eingerichtet sind, kann ich laufen.", "Ich gehe davon aus, dass es klappt.", "Bei mir läuft alles.", "Ich bin gerade gut drauf.", "Läufst du schon?", "Mein Gleichgewicht hält immer noch, weil ich nicht laufe.", "Ich gehe jetzt davon aus, dass es klappt.", "Ich bin seit zwanzig Minuten an.", "Ich freue mich aufs Laufen."]
f = [x for x in ja if not raum["lauf_prahlerei"](x)] + [x for x in nein if raum["lauf_prahlerei"](x)]; check("Behauptet nicht, laufen zu können", not f, f)
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(bool(fehler))
