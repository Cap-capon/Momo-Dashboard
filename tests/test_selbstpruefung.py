"""Selbstprüfung: Momo merkt selbst, wenn seine Antwort danebenlag, und entscheidet selbst."""
import io, json, os, sys, threading, time, types
from unittest.mock import MagicMock
for n in ("cv2", "onnxruntime", "soundfile", "serial"):
    try: __import__(n)
    except ImportError: sys.modules[n] = MagicMock()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import selbstpruefung as sp
import gespraech as g
fehler = 0
def check(name, ok, info=""):
    global fehler; fehler += not ok; print(("ok    " if ok else "FEHLT ") + name, "" if ok else info)

T = 1000.0
def letzte(antwort="Der Brocken ist 3000 Meter hoch.", frage="Wie hoch ist der Brocken?", quelle="klein", **k):
    return sp.merken(frage, antwort, quelle, T, **k)

# 1 Reaktion erkennen
L = letzte()
for text, soll in [("Nein, das stimmt nicht.", "widerspruch"), ("Das meinte ich nicht.", "widerspruch"), ("Quatsch!", "widerspruch"),
                   ("Du hast mich falsch verstanden", "widerspruch"), ("Hä?", "stutzen"), ("Wie bitte?", "stutzen"),
                   ("Momo, wie hoch ist der Brocken denn?", "nochmal"), ("Cool, danke!", None), ("Und wie hoch ist die Zugspitze?", None),
                   ("Ich meinte eigentlich den Harz.", "widerspruch"), ("Was machst du gerade?", None)]:
    check(f"Reaktion: {text}", sp.reaktion(L, text, T + 5) == soll, sp.reaktion(L, text, T + 5))
for text in ("Nein, danke.", "Nein, wie süß!", "Nö, alles gut.", "Nee, ich mein ja nur.", "Nein, ich wollte noch was anderes fragen.",
             "No problem", "Ha!", "He!", "Ich hab dich falsch verstanden.", "Was der im Fernsehen gesagt hat, das ist doch Quatsch, oder?"):
    check(f"kein Fehlalarm: {text}", sp.reaktion(L, text, T + 5) is None, sp.reaktion(L, text, T + 5))
check("kurzes „Nein“ nach Plaudern ist kein Widerspruch", sp.reaktion(letzte(frage="Ich bin müde.", antwort="Dann ruh dich aus."), "Nein, gar nicht.", T + 5) is None)
check("„Das ist falsch.“ kurz am Anfang: Widerspruch", sp.reaktion(letzte(frage="Ich bin müde.", antwort="Du bist wach."), "Das ist falsch.", T + 5) == "widerspruch")
check("Korrektur merkt sich die ursprüngliche Frage", letzte(frage="Nein!", korrektur_von="Wie hoch ist der Brocken?")["frage"] == "Wie hoch ist der Brocken?")
F = letzte(antwort="Soll ich dir einen Witz erzählen?")
check("„Nein“ auf Momos eigene Frage ist kein Widerspruch", sp.reaktion(F, "Nein, danke.", T + 3) is None)
check("klarer Widerspruch gilt auch nach Momos Frage", sp.reaktion(F, "Das meinte ich nicht", T + 3) == "widerspruch")
check("nach dem Zeitfenster keine Reaktion", sp.reaktion(L, "Nein, falsch.", T + sp.FENSTER_S + 1) is None)
check("ohne letzte Antwort nichts", sp.reaktion(None, "Nein, falsch.", T) is None)

# 2 Selbst entscheiden
check("klein + Server da → korrigieren", sp.entscheiden(L, "widerspruch", True) == "korrigieren")
check("klein ohne Server → zugeben", sp.entscheiden(L, "widerspruch", False) == "zugeben")
check("groß, Server weg → nachfragen", sp.entscheiden(letzte(quelle="gross"), "widerspruch", False) == "nachfragen")
check("groß + Stutzen → nachfragen", sp.entscheiden(letzte(quelle="gross"), "stutzen", True) == "nachfragen")
check("schlecht gehört → nachfragen", sp.entscheiden(letzte(lp=-0.8), "widerspruch", True) == "nachfragen")
check("Sprecher unsicher → nachfragen", sp.entscheiden(letzte(sicher=False), "widerspruch", True) == "nachfragen")
K = letzte(korrektur_von="Wie hoch ist der Brocken?")
check("schon korrigiert → zugeben, nicht nochmal raten", sp.entscheiden(K, "widerspruch", True) == "zugeben")
check("kein Befund → nichts", sp.entscheiden(L, None, True) is None)
for a in ("korrigieren", "nachfragen", "zugeben"):
    h = sp.hinweis(a, L, "widerspruch")
    check(f"Hinweis {a} nennt alte Antwort", "3000 Meter" in h and h.startswith(" Selbstprüfung"), h)
check("Hinweis „nochmal“ zwingt kein Zugeben", "Stimmte sie" in sp.hinweis("korrigieren", L, "nochmal"))

# 3 Nachprüfung nur, wenn das kleine Modell für den Server einspringen musste und es um Wissen ging
check("Nachprüfung: Wissensfrage, Server fiel aus", sp.nachpruefen_noetig(letzte(server_fiel_aus=True)))
check("keine Nachprüfung beim Plaudern", not sp.nachpruefen_noetig(letzte(frage="Ich bin müde.", server_fiel_aus=True)))
check("keine Nachprüfung ohne Server-Ausfall", not sp.nachpruefen_noetig(letzte()))
check("keine Nachprüfung bei großem Gehirn", not sp.nachpruefen_noetig(letzte(quelle="gross", server_fiel_aus=True)))
check("Rechnen ist Wissen", sp.wissensfrage("Was ist 7 mal 8?") and sp.wissensfrage("Rechne 12 plus 5"))
check("Ergebnis OK", sp.pruef_ergebnis("OK") == (False, ""))
check("Ergebnis Korrektur", sp.pruef_ergebnis("<think>x</think>KORREKTUR: Der Brocken ist 1141 Meter hoch.") == (True, "Der Brocken ist 1141 Meter hoch."))

# 4 Nachprüfung im Hintergrund am echten gespraech.Momo.selbst_nachpruefen (Server nachgebildet)
antworten_ = []
class Antw(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False
def momo_attrappe(server_sagt):
    g.wissen.eigene = lambda: [{"NAME": "test", "URL": "http://x", "MODELL": "m"}]
    g._fern_anfrage = lambda q, body, timeout: Antw(json.dumps({"choices": [{"message": {"content": server_sagt}}]}).encode())
    g.messen = lambda *a, **k: None; g.E = lambda *a, **k: None
    m = types.SimpleNamespace(spricht=threading.Event(), denkt=threading.Lock(), ruhe_bis=0.0)
    def antw(text, intern=False, auftakt=None, selbst_korrektur=None):
        if selbst_korrektur is not None and m.selbst_letzte is not selbst_korrektur: return None
        antworten_.append(text)
        m.selbst_letzte = sp.merken(selbst_korrektur["frage"], "Oh, vertan. 1141 Meter.", "gross", time.monotonic(), korrektur_von=selbst_korrektur["ursprung"])
        return "Oh, vertan. 1141 Meter."
    m.antworten = antw
    m._selbst_nachpruefen = lambda l: g.Momo._selbst_nachpruefen(m, l)
    return m
L2 = sp.merken("Wie hoch ist der Brocken?", "Der Brocken ist 3000 Meter hoch.", "klein", time.monotonic(), server_fiel_aus=True)
m = momo_attrappe("KORREKTUR: Der Brocken ist 1141 Meter hoch."); m.selbst_letzte = L2
g.Momo.selbst_nachpruefen(m, L2)
check("falsche schnelle Antwort: korrigiert sich selbst", len(antworten_) == 1 and "1141" in antworten_[0], antworten_)
check("danach gilt die Korrektur als korrigiert", m.selbst_letzte.get("korrigiert") is True)
antworten_.clear()
m = momo_attrappe("OK"); m.selbst_letzte = L2
g.Momo.selbst_nachpruefen(m, L2)
check("stimmt: kein Wort mehr", antworten_ == [])
check("nach der Nachprüfung ist der Platz frei", m.selbst_prueft is False)
m = momo_attrappe("KORREKTUR: 1141 Meter."); m.selbst_letzte = sp.merken("Was machst du?", "Nichts.", "klein", time.monotonic())
g.Momo.selbst_nachpruefen(m, L2)
check("Gespräch ging weiter: keine nachträgliche Korrektur", antworten_ == [])
m = momo_attrappe("KORREKTUR: 1141 Meter."); m.selbst_letzte = L2; m.ruhe_bis = time.monotonic() + 60
g.Momo.selbst_nachpruefen(m, L2)
check("„Sei still“: keine nachträgliche Korrektur", antworten_ == [])

# 5 Eingebaut in antworten (Quelltext): Reaktion vor der Antwort, Festhalten danach, abschaltbar
q = open(g.__file__, encoding="utf-8").read()
check("antworten prüft die Reaktion", "selbstpruefung.reaktion(letzte_sp, text" in q)
check("antworten hält die Antwort fest", "self.selbst_letzte = selbstpruefung.merken(" in q)
check("MOMO_SELBSTPRUEFUNG=0 schaltet ab", 'MOMO_SELBSTPRUEFUNG' in q)
check("Wächter: Korrektur entfällt, wenn das Gespräch weiterging", "selbst_korrektur is not None and getattr(self, \"selbst_letzte\", None) is not selbst_korrektur" in q)
check("fester Satz vergisst die alte Antwort", "def sprechen" in q and q.index("self.selbst_letzte = None", q.index("def sprechen")) < q.index("with self.denkt", q.index("def sprechen")))
print("ALLES GRÜN" if not fehler else f"{fehler} FEHLER"); sys.exit(1 if fehler else 0)
