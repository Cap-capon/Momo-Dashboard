"""Lautstärke nur auf Wunsch, „skeptisch“ und „zwinkern“ enden von selbst. Start: python3 tests/test_laut_gesicht.py"""
import ast, os, re, sys, threading, time, types
q = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "gespraech.py"), encoding="utf-8").read()
baum, ns = ast.parse(q), {"re": re, "threading": threading, "E": lambda *a: None}
for k in baum.body:
    name = k.name if isinstance(k, ast.FunctionDef) else getattr(k.targets[0], "id", "") if isinstance(k, ast.Assign) else ""
    if name in ("LAUT_THEMA", "laut_erlaubt", "AUSDRUCK_AB", "ausdruck_fuer", "KURZ_ZEIGEN", "_TITEL_WORT", "titel_sprache", "wahl_index",
                "_SPRECH", "LAUT_SATZ", "laut_wunsch", "RUHE", "ruhe_bitte", "SICHER_LOGPROB", "FOLGE_FRAGE_LOGPROB", "MEHRERE_LOGPROB", "vage_ohne_namen", "AUS", "_AUS_FUELL",
                "_AUS_WEITER", "_AUS_VERHOERT", "_AUS_NAME_WORT", "aus_deuten", "_AUS_ANDERES", "aus_gemeint"): exec(ast.get_source_segment(q, k), ns)
roh_q = [f for f in ast.walk(baum) if isinstance(f, ast.FunctionDef) and f.name == "roh" and "KURZ_ZEIGEN" in ast.get_source_segment(q, f)]
schlecht = 0
def check(n, ok, x=""):
    global schlecht; schlecht += not ok; print("  ok   " if ok else "  ✗    ", n, "" if ok else x)
for t, soll in (("Tööööööööö", False), ("Erzähl mal einen Witz", False), ("Das ist der Tour.", False), ("Kannst du bitte leiser sein", True),
                ("Pscht, Benny schläft", True), ("Ich verstehe dich kaum", True), ("Can you speak louder", True)):
    check(f"Lautstärke ändern bei „{t}“: {soll}", ns["laut_erlaubt"](t) == soll)
check("Titel mit „Yőrk“ nicht spanisch", ns["titel_sprache"]("Club Anthems 2016 (Mixed by Yőrk )Edm, trap,chill,dub step,electro mix") == "de")
check("spanischer Titel bleibt spanisch", ns["titel_sprache"]("Bailando con la noche") == "es")
check("englischer Titel bleibt englisch", ns["titel_sprache"]("Don't stop the love") == "en")
mixe = ["EDM Vs Trap - Chill Mix", "Club Anthems 2016 (Mixed by Yőrk )Edm, trap,chill,dub step,electro mix", "Car Music Mix 2021"]
for t, soll in (("edm", 0), ("edm starten", 0), ("2 starten", 1), ("wie spät ist es", None)): check(f"Auswahl „{t}“: {soll}", ns["wahl_index"](t, mixe) == soll, ns["wahl_index"](t, mixe))
jazz = ["Jazz Classics - Best of Jazz", "Smooth Jazz Lounge", "Coffee Shop Jazz 2026"]
check("Wort in allen Vorschlägen ist keine Auswahl", ns["wahl_index"]("jazz", jazz) is None and ns["wahl_index"]("coffee", jazz) == 2)
for t, soll in (("Momo spricht laut.", "laut"), ("Momo, sprich leise", "leise"), ("Er spricht laut", None)): check(f"Lautstärke „{t}“: {soll}", ns["laut_wunsch"](t) == soll, ns["laut_wunsch"](t))
for t, soll in (("Schweig!", True), ("Momo, sei jetzt bitte endlich still, wir wollen hier einen Film schauen", True),
                ("Ich kann die Siedelscheibe machen, wie die Souverän in die erste Scheibe. Gar nicht Siedelscheibe. Schweig!", False)): check(f"Ruhe „{t[:30]}“: {soll}", ns["ruhe_bitte"](t) == soll)
aus = lambda t: ns["aus_gemeint"](ns["aus_deuten"](t))
for t in ("Fahre dich runter", "Momo, fahre dich bitte runter", "Schalte dich aus", "schalkte dich aus", "Bitte ausschalten", "Momo, bitte ausschalten!", "Shut down.", "Shutdown", "Power off, Momo.", "Power of Momo",
          "Momo, power off", "Momo, turn yourself off", "Switch off, Momo", "Momo, schlafen. Schalte ich aus.", "Momo, schalte mich aus.", "Momo, herunterfahren", "Hey Momo, mach dich bitte aus"): check(f"Ausschalten: „{t}“", aus(t))
for t in ("Schalte den Fernseher aus", "Kannst du das Licht ausschalten?", "Momo, schalte das Licht aus", "Momo, mach die Musik aus", "Ich schalte aus.", "Den Computer bitte ausschalten", "Das ist der Power of Love",
          "Momo, schalte noch nicht aus", "Wie kann man dich ausschalten?", "Wir müssen die Firma herunterfahren", "Das sieht gut aus, Momo", "Schlaf ich schlaf."): check(f"kein Ausschalten: „{t}“", not aus(t), ns["aus_deuten"](t))
check("„Momo, schlafen.“ legt ihn schlafen", ns["aus_deuten"]("Momo, schlafen.") == "Momo, geh schlafen.")
v = ns["vage_ohne_namen"]
check("zu zweit: −0,43 nicht beantworten, −0,38 schon", v(-.43, False, True) and not v(-.38, False, True))
check("allein und nach einer Frage wie bisher", not v(-.43, False) and v(-.6, False) and not v(-.7, True, True) and not v(None, False, True))
check("belegter Partner im laufenden Gespräch: −0,69 beantworten, −0,9 nicht, zu zweit bleibt streng", not v(-.69, False, partner=True) and v(-.9, False, partner=True) and v(-.43, False, True, partner=True))
ns["KURZ_ZEIGEN"] = {k: (v[0] / 10, v[1]) for k, v in ns["KURZ_ZEIGEN"].items()}
log, g = [], types.SimpleNamespace(zuletzt="", t=0.0, fw="3.6.0")
def roh0(a, *k, **kw): g.zuletzt, g.t = a, time.time(); log.append(a)
ns.update(self=types.SimpleNamespace(g=g), roh0=roh0); exec(ast.unparse(roh_q[0]), ns); roh = ns["roh"]
roh("skeptisch"); time.sleep(.5); check("skeptisch endet", log == ["skeptisch", "neutral"], log)
log.clear(); roh("skeptisch"); roh("denkt"); time.sleep(.5); check("neues Gesicht bleibt stehen", log == ["skeptisch", "denkt"], log)
for a_, d_ in (("frech", "freude"), ("verwirrt", "neutral")): log.clear(); roh(a_); time.sleep(.6); check(f"{a_} endet", log == [a_, d_], log)
log.clear(); roh("zwinkern"); time.sleep(.4); check("zwinkern endet", log == ["zwinkern", "freude"], log)
print("ALLES GRÜN" if not schlecht else f"{schlecht} FEHLER"); sys.exit(bool(schlecht))
