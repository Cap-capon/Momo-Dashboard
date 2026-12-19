#!/usr/bin/env python3
"""dialog_labor.py – Momos Gespräch mit dem ECHTEN Sprachmodell durchspielen, ohne Mikrofon, Lautsprecher und Kamera.

Wozu: Die Prüfsuite (pruefen.py) prüft den Ablauf mit einem nachgemachten Sprachmodell. Was Qwen3 wirklich antwortet,
sieht man erst hier: echtes gespraech.py (Weckwort-Regel, feste Sätze, Kennenlernen, Gefühl → Gesicht), echtes
Modell, vorgegebene Sätze eines Menschen. Ergebnis: Mitschrift (wer sagt was, welches Gesicht) und eine Bewertung.

Aufruf:
  Jetson, während Momo läuft (nutzt seinen llama-server, eigener Arbeitsordner, echte Datenbank bleibt unberührt):
      /opt/momo/venv/bin/python /opt/momo/app/tests/dialog_labor.py --server http://127.0.0.1:8179
  Rechner ohne Jetson (CPU): llama-server selbst starten lassen
      python3 tests/dialog_labor.py --llama-server /pfad/llama-server --modell Qwen3-1.7B-Q4_K_M.gguf
  oder ohne llama-server-Programm (pip install llama-cpp-python jinja2; ohne DRY-Strafe):
      python3 tests/dialog_labor.py --modell Qwen3-1.7B-Q4_K_M.gguf
Rückgabewert 0 = keine harten Fehler (Klammern vorgelesen, wörtliche Wiederholung, Kennenlernen gescheitert).
"""
import argparse, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.request

TESTS = os.path.dirname(os.path.abspath(__file__))
INB = os.path.dirname(TESTS)
CACHE = os.path.expanduser("~/.cache/momo_tests")

# (Bild der Kamera, Satz des Menschen, was in Momos Antwort vorkommen muss (Regex) oder None, Erklärung)
ABLAUF = [
    ("fremd", None,                                        r"wer bist du|wie heißt du", "fremdes Gesicht: fragt, wer das ist"),
    ("fremd", "Ich heiße Tom.",                        r"darf ich mir dein gesicht", "fragt um Erlaubnis"),
    ("fremd", "Ja, gerne.",                                r"erkenne ich dich|kenne ich dich", "speichert und sagt es"),
    ("fremd", "Hallo Momo, wie geht es dir?",              None, "Begrüßung"),
    ("fremd", "Wer hat dich gebaut?",                      r"tom|du\b", "kennt seinen Erbauer"),
    ("fremd", "Was kannst du alles?",                      None, "erzählt von sich"),
    # Aussagen statt Fragen: hier plapperte Gemma 4 E2B nach
    ("fremd", "Das ist ja interessant.",                   None, "Aussage: kein Nachplappern"),
    ("fremd", "Ich war heute einkaufen.",                  None, "Aussage: kein Nachplappern"),
    ("fremd", "Mir ist ein bisschen langweilig.",          None, "Aussage: kein Nachplappern"),
    ("fremd", "Erzähl mir einen Witz.",                    None, "Witz"),
    ("fremd", "Was ist dein Lieblingstier?",               None, "Plaudern"),
    ("fremd", "Ich mag Pizza am liebsten. Und du?",        None, "geht auf Pizza ein"),
    ("fremd", "Wackel mal mit den Antennen!",              None, "Antennen wackeln"),
    ("fremd", "So, ich habe ihn mit den Antennen.",        None, "Unsinn: soll nachfragen, nichts erfinden"),
    ("fremd", "Ich bin heute ein bisschen traurig.",       None, "geht auf das Gefühl ein"),
    ("fremd", "Warum ist der Himmel blau?",                None, "Wissensfrage"),
    ("fremd", "Kannst du schon laufen?",                   r"noch nicht|bald|später|beine|lern", "ehrlich: noch nicht"),
    ("fremd", "Bist du ein Mensch?",                       r"roboter", "sagt, dass er ein Roboter ist"),
    ("fremd", "Wie heiße ich?",                            r"tom", "kennt den Namen"),
    ("fremd", "Tschüss Momo, gute Nacht!",                 None, "Abschied"),
]


def drin(a):
    """Läuft im Arbeitsordner: echtes gespraech.py mit Attrappen für Mikrofon, Display, Stimme, Kamera."""
    sys.path.insert(0, os.getcwd())
    import steuer
    import gespraech, sehen, antennen, wissen
    gespraech.L_PORT = a.port
    gespraech.LLM_KLEIN = os.path.join(os.getcwd(), "gibt-es-nicht.gguf")
    gespraech.DB = sehen.DB = os.path.join(os.getcwd(), "momo.db")
    gespraech.MESSWERTE = os.path.join(os.getcwd(), "messwerte.jsonl")
    gespraech.llama_starten = lambda *x, **k: None            # der Server läuft schon (echter oder llm_server.py)
    wissen.ORDNER, wissen.ALT = os.path.join(os.getcwd(), "wissen"), os.path.join(os.getcwd(), "fehlt.env")
    os.makedirs(wissen.ORDNER, exist_ok=True)
    sehen.YUNET = os.path.join(CACHE, "face_detection_yunet_2023mar.onnx")
    sehen.SFACE = os.path.join(CACHE, "face_recognition_sface_2021dec.onnx")
    sehen.MIN_GROESSE = {sehen.YUNET: 1, sehen.SFACE: 1}; sehen.URLS = {sehen.YUNET: [], sehen.SFACE: []}
    _g = antennen.Antennen.geste
    def geste(self, n, vorrang=False, zurueck=True):
        steuer.log("ANTENNE", n); return _g(self, n, vorrang, zurueck)
    antennen.Antennen.geste = geste
    runden = []

    def momo_seit(t):
        s = " ".join(e[2] for e in steuer.LOG if e[0] >= t and e[1] in ("spricht", "sag"))
        g = [e[3] for e in steuer.LOG if e[0] >= t and e[1] == "display" and e[2] == "face"
             and e[3] not in ("denkt", "zuhoeren", "spricht")]
        ant = [e[2] for e in steuer.LOG if e[0] >= t and e[1] == "ANTENNE"]
        return s, g, ant

    def warte_antwort(n_vorher, dauer):
        ok = steuer.warte_auf(lambda: len(steuer.finde("display", "say_end")) > n_vorher, dauer)
        time.sleep(1.0)
        return ok

    def ablauf():
        try:
            steuer.BILD["art"] = "leer"
            steuer.warte_auf(lambda: steuer.finde("display", "say_end"), 120); time.sleep(1.0)
            s, g, _ = momo_seit(0)
            runden.append({"mensch": "(eingeschaltet)", "momo": s, "gesicht": g, "antennen": [], "soll": None, "wozu": "Wach-Meldung", "s": 0})
            for bild, satz, soll, wozu in ABLAUF:
                t = time.monotonic() - steuer.T0
                n = len(steuer.finde("display", "say_end"))
                t0 = time.monotonic()
                steuer.BILD["art"] = bild
                if satz: steuer.HOEREN.put(satz)
                ok = warte_antwort(n, a.warten)
                s, g, ant = momo_seit(t)
                runden.append({"mensch": satz or f"(Kamera: {bild})", "momo": s if ok else "", "gesicht": g, "antennen": ant,
                               "soll": soll, "wozu": wozu, "s": round(time.monotonic() - t0 - 1.0, 1)})
                print(f"  {satz or '(Kamera: ' + bild + ')'}\n     → {s if ok else '— keine Antwort —'}   {g[-1:] or ''}", flush=True)
        except Exception:
            import traceback; traceback.print_exc()
        finally:
            json.dump(runden, open("mitschrift.json", "w"), ensure_ascii=False, indent=1)
            steuer.HOEREN.put(None)

    threading.Thread(target=ablauf, daemon=True).start()
    sys.argv = ["gespraech.py", "--ohne-blick"]
    try:
        gespraech.main()
    except SystemExit as e:
        print("SystemExit", e)


def bewerten(runden):
    """Harte Fehler (zählen für den Rückgabewert) und Hinweise."""
    hart, weich, vorher = [], [], []
    kern = lambda t: re.sub(r"[^a-zäöüß ]", "", t.lower()).strip()
    for r in runden:
        m = r["momo"]
        if not m: hart.append(f"keine Antwort auf „{r['mensch']}“"); continue
        if re.search(r"[()\[\]<>]|\bgesicht\b.{0,3}\b(freude|neugierig)", m): hart.append(f"Klammern/Befehl vorgelesen: {m}")
        if kern(m) and kern(m) in vorher: hart.append(f"wörtliche Wiederholung: {m}")
        if r["soll"] and not re.search(r["soll"], m, re.I): hart.append(f"{r['wozu']}: erwartet /{r['soll']}/, gesagt: {m}")
        saetze = [x.strip() for x in re.split(r"(?<=[.!?])\s+", m) if x.strip()]
        for v in vorher[-6:]:
            doppelt = [x for x in saetze if len(x.split()) >= 4 and kern(x) and kern(x) in v]
            if doppelt: weich.append(f"Satz wiederholt: {doppelt[0]}"); break
        n = len(m.split())
        if n > 45: weich.append(f"zu lang ({n} Wörter): {m[:60]}…")
        if not r["gesicht"]: weich.append(f"kein Gesichtsausdruck bei: {m[:50]}")
        if re.search(r"\b(the|you|and|what|is|are)\b", m.lower()): weich.append(f"Englisch: {m[:60]}")
        vorher.append(kern(m))
    return hart, weich


def server_starten(a, arbeit):
    """→ (Prozess oder None). Wartet, bis /health antwortet."""
    if a.server:
        a.port = int(a.server.rsplit(":", 1)[1].split("/")[0]); return None
    if a.llama_server:
        log = open(os.path.join(arbeit, "llama_server.log"), "w")
        p = subprocess.Popen([a.llama_server, "-m", a.modell, "--host", "127.0.0.1", "--port", str(a.port), "--jinja", "-np", "1",
                              "-c", "4096", "-t", str(os.cpu_count() or 2)], stdout=log, stderr=subprocess.STDOUT)
    else:
        p = subprocess.Popen([sys.executable, os.path.join(TESTS, "llm_server.py"), a.modell, str(a.port)])
    for _ in range(240):
        time.sleep(0.5)
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{a.port}/health", timeout=1); return p
        except Exception:
            if p.poll() is not None: sys.exit("Sprachmodell-Server startet nicht")
    sys.exit("Sprachmodell-Server antwortet nicht")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", help="laufender llama-server, z. B. http://127.0.0.1:8179")
    ap.add_argument("--llama-server", help="Pfad zum Programm llama-server (wird hier gestartet)")
    ap.add_argument("--modell", help="GGUF-Datei")
    ap.add_argument("--port", type=int, default=18279)
    ap.add_argument("--warten", type=float, default=180, help="s je Antwort")
    ap.add_argument("--drin", action="store_true")
    a = ap.parse_args()
    if a.drin: return drin(a)
    if not a.server and not a.modell: sys.exit("--server URL oder --modell GGUF angeben")
    arbeit = tempfile.mkdtemp(prefix="momo_labor_")
    for f in ("gespraech.py", "sehen.py", "antennen.py", "antennen_gesten.json", "servos_momo.json", "wissen.py", "hinschauen.py", "leute.py", "wiki.py", "dinge.py", "stimme_vi.py", "momo_seele.md"):
        shutil.copy(os.path.join(INB, f), arbeit)
    for f in os.listdir(os.path.join(TESTS, "attrappen")):
        if f.endswith(".py"): shutil.copy(os.path.join(TESTS, "attrappen", f), arbeit)
    shutil.copy(os.path.abspath(__file__), arbeit)
    p = server_starten(a, arbeit)
    print(f"Dialog-Labor ({time.strftime('%d.%m.%Y %H:%M')}), Modell: {a.modell or a.server}\n")
    t = time.monotonic()
    try:
        r = subprocess.run([sys.executable, "-I", os.path.join(arbeit, "dialog_labor.py"), "--drin", "--port", str(a.port),
                            "--warten", str(a.warten)], cwd=arbeit, env=dict(os.environ, MOMO_TEST_CACHE=CACHE, PYTHONUNBUFFERED="1"),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=3600)
    finally:
        if p: p.terminate()
    open(os.path.join(arbeit, "ausgabe.txt"), "w").write(r.stdout)
    try:
        runden = json.load(open(os.path.join(arbeit, "mitschrift.json")))
    except Exception:
        print(r.stdout[-3000:]); sys.exit("kein Ergebnis")
    print("Mitschrift:")
    for x in runden:
        print(f"  MENSCH: {x['mensch']}\n  MOMO:   {x['momo'] or '— keine Antwort —'}"
              f"   [{', '.join(x['gesicht'][:1]) or 'kein Ausdruck'}{'; Antennen ' + x['antennen'][0] if x['antennen'] else ''}; {x['s']} s]")
    hart, weich = bewerten(runden)
    print(f"\n{len(runden)} Runden in {time.monotonic() - t:.0f} s. Harte Fehler: {len(hart)}, Hinweise: {len(weich)}")
    for h in hart: print("  ✗", h)
    for w in weich: print("  ·", w)
    print(f"Protokoll: {arbeit}/ausgabe.txt")
    sys.exit(1 if hart else 0)


if __name__ == "__main__":
    main()
